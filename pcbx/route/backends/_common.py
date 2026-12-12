"""
pcbx.route.backends._common - what the external routing backends share (BUILDER-B; a helper, not a backend).

    EXT                                   pcbx/ext: the folder of the external programs and their licences
    options(NAME, DEFAULTS, rules)        the settings of one call: defaults, overridden by rules["backend_options"][NAME]
    work_folder(out_path, NAME)           scratch of one call, beside the result
    Log(log_path, NAME)                   one line per step into the caller's log file
    sandbox_env(folder)                   an environment whose temp and profile folders lie inside ES
    run_program(command, cwd, env, output_path, limit_s)   an external program with a hard wall-clock limit; what
                                          it started ends with it, and none of them opens a fault window
    routing_copy(board_path, work, protected, lock_existing)   the copy the router gets: protected copper locked
    snapshot(board, ...) / compare(...)   the lock list before the run, compared afterwards (CASE-011)
    wanted_nets(board, nets, protected)   which nets the router may lay copper for

Rules every backend keeps (swarm/INTERFACES.md section 7, knowledge/hard_rules.yaml):
  * it works on a COPY: `board_path` is only read, the result is a new file at `out_path` (HR-OUT-01);
  * the copper of the protected nets is locked in the file the router gets, and the lock list is compared
    afterwards; a result that changed it is discarded (HR-METHOD-08, CASE-011);
  * the external program's own verdict is never the gate: `_adopt.judge` asks KiCad (CASE-035);
  * nothing is written outside ES: temp, profile and settings folders of the program are redirected into the
    scratch folder of the call; no program is given the network.
"""
from __future__ import annotations

import contextlib
import hashlib
import math
import os
import re
import shutil
import subprocess
import time
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

from shapely.geometry import LineString

from ... import ROOT, kicad
from ...board import Board

EXT = ROOT / "pcbx" / "ext"
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
KEEP_WORK = "PCBX_KEEP_BACKEND_WORK"          # environment variable: "1" keeps the scratch folder of every call
SEM_QUIET = 0x0001 | 0x0002 | 0x8000          # SEM_FAILCRITICALERRORS | SEM_NOGPFAULTERRORBOX | SEM_NOOPENFILEERRORBOX
JOB_KILL_ON_CLOSE = 0x2000                    # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
JOB_EXTENDED_LIMITS = 9                       # JobObjectExtendedLimitInformation


class BackendError(RuntimeError):
    """A backend call that could not be carried out (the message says which step and why)."""


# --------------------------------------------------------------------------------------------- settings and scratch
def options(name: str, defaults: dict, rules: Optional[dict]) -> dict:
    """The settings of one call. `rules` is the rules.json dict (or None); a caller that wants other settings
    for a backend puts them under rules["backend_options"][<backend name>]. Unknown keys are refused, so a
    misspelt option cannot be silently ignored."""
    merged = dict(defaults)
    given = ((rules or {}).get("backend_options") or {}).get(name) or {}
    unknown = sorted(set(given) - set(defaults))
    if unknown:
        raise BackendError(f"backend {name}: unknown option(s) {', '.join(unknown)}; "
                           f"known: {', '.join(sorted(defaults))}")
    merged.update(given)
    return merged


def gate_reserve(settings: dict, time_limit_s: float, judge_s: float = 0.0) -> float:
    """Seconds of a call that are kept back for reading the router's result and for the adoption gate.
    `reserve_s` of the settings wins. Else: 20 % of the limit (30 ... 240 s), and at least EIGHT times what the
    check of the input took (`judge_s`) - but never more than half the limit. The gate needs one round to adopt a
    clean result and one more for every round in which it takes copper off, and a round is far more than
    KiCad's check: measured 2026-12-01 on the twelve raw boards of external_k300_v2 (tmp/builder-b/time_parts.py,
    three jobs side by side), KiCad's own fill and check of the candidate takes about as long as that of the
    input in every round (2 ... 18 s), the gate's own work on top of it 2 ... 65 s in the first round (h743_fc
    60 s, video_4layer 65 s) and 1 ... 54 s after; the first two rounds together took 4 to 8.5 times the check of
    the input, all the rounds of a board 4 to 11 times. With four times (as it was) a call of 108 s on
    public_rp2040_minimal kept 33 s: the gate's first round ended with 13 s left where one more check needed 17 s,
    and the whole result was thrown away.
    (Before that: with 15 % of 600 s the gate ran out of time after its second check on h743_fc.)"""
    if settings.get("reserve_s") is not None:
        return float(settings["reserve_s"])
    usual = min(240.0, max(30.0, 0.20 * float(time_limit_s)))
    return min(max(usual, 8.0 * float(judge_s) + 10.0), max(usual, 0.5 * float(time_limit_s)))


def hard_stop(time_limit_s: float, started: float, judge_s: float = 0.0) -> float:
    """Seconds from now after which an external program is ended whatever it says about its own budget: what is
    left of the call's limit less the time of ONE check of its result by KiCad - a result that came later could
    not be judged any more, and the call would overrun its limit (Trouting on public_devobordo, limit 150 s: told
    to stop after 58 s, it was still in its first set-up after 145 s)."""
    one_check = max(15.0, 1.5 * float(judge_s) + 5.0)
    return float(time_limit_s) - (time.time() - started) - one_check


def net_sizes(board_path, rules: Optional[dict], nets: Iterable[str]) -> Dict[str, dict]:
    """{net: {"width", "clearance", "via", "drill"}} in mm: what KiCad's DRC will enforce for the net - its net
    class AND the custom rules of the .kicad_dru (pcbx.project.Rules.for_net) - with the widths and vias of
    rules.json where they ask for more (HR-PWR-01: never narrower than the current needs). 0.0 = not known."""
    sizes: Dict[str, dict] = {}
    try:
        from ...project import Project
        in_force = Project.open(board_path).rules()
    except Exception:
        in_force = None
    per_net = (rules or {}).get("nets") or {}
    for net in nets:
        width = via = drill = clearance = 0.0
        if in_force is not None:
            try:
                entry = in_force.for_net(net)
                width = max(float(entry.track_width or 0.0), float(getattr(entry, "track_width_min", 0.0) or 0.0))
                via = float(entry.via_diameter or 0.0)
                drill = float(entry.via_drill or 0.0)
                clearance = float(entry.clearance or 0.0)
            except Exception:
                pass
        asked = per_net.get(net) or {}
        widths = [float(value) for value in (asked.get("width_mm") or {}).values() if value]
        if widths:
            width = max(width, max(widths))
        asked_via = asked.get("via") or {}
        via = max(via, float(asked_via.get("diameter") or 0.0))
        drill = max(drill, float(asked_via.get("drill") or 0.0))
        sizes[net] = {"width": round(width, 4), "clearance": round(clearance, 4), "via": round(via, 4),
                      "drill": round(drill, 4)}
    return sizes


WORK_PATH_MOST = 150        # ASSUMED: a scratch folder whose own path is longer lies in a short one instead (B-335)
SHORT_WORK = ROOT / "tmp" / "w"


def work_folder(out_path, name: str) -> Path:
    """`<result folder>/<result stem>.<backend>_work/`, emptied. Lies beside the result, never beside the input -
    UNLESS ITS PATH IS LONG (B-335): an external program is given the paths of its files, and Freerouting's native
    program fails where one passes Windows' 260 characters. Found 2026-12-10: the second router nests its scratch
    under the row's out folder; from an out folder of 118 characters (a runner's `results/runs/<name>/<row>/out` in a
    work folder) the program wrote no session file and left a Java stack trace, from one of 60 characters it won the
    row - the same bytes, the same minute. So a scratch folder whose own path is longer than WORK_PATH_MOST characters
    is `<ES>/tmp/w/<12 hex of that path>` instead: inside ES, the same folder for the same call, emptied here and
    dropped by `drop_work` like the other."""
    out_path = Path(out_path)
    folder = out_path.parent / f"{out_path.stem}.{name}_work"
    try:
        long_name = str(folder.resolve())
    except OSError:
        long_name = str(folder)
    if len(long_name) > WORK_PATH_MOST:
        folder = SHORT_WORK / hashlib.sha1(long_name.lower().encode("utf-8")).hexdigest()[:12]
    if folder.exists():
        shutil.rmtree(folder, ignore_errors=True)
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def drop_work(folder: Path, keep: bool = False) -> None:
    if keep or os.environ.get(KEEP_WORK) == "1":
        return
    shutil.rmtree(folder, ignore_errors=True)


def close_work(result: dict, folder: Path, keep: bool) -> None:
    """The end of every backend call: drop the scratch folder unless it must stay, and leave in `result` only
    paths that still exist - `work_dir` when the folder was kept; `raw` (the board as the router returned it,
    saved by _adopt.conclude inside the folder) becomes None when the folder is gone."""
    kept = bool(keep) or os.environ.get(KEEP_WORK) == "1"
    drop_work(folder, keep=keep)
    if kept and Path(folder).is_dir():
        result["work_dir"] = str(folder)
    else:
        result["raw"] = None


class Log:
    """Lines for the caller's log file: `HH:MM:SS  backend  text`. One line per step, never geometry."""

    def __init__(self, log_path, name: str):
        self.path = Path(log_path) if log_path else None
        self.name = name
        self.started = time.time()
        if self.path is not None:
            self.path.parent.mkdir(parents=True, exist_ok=True)

    def __call__(self, text: str) -> None:
        if self.path is None:
            return
        line = f"{time.strftime('%H:%M:%S')}  {self.name:<18s} +{time.time() - self.started:6.1f}s  {text}\n"
        with open(self.path, "a", encoding="utf-8") as handle:
            handle.write(line)

    @property
    def elapsed(self) -> float:
        return time.time() - self.started


def sandbox_env(folder: Path, extra: Optional[Dict[str, str]] = None) -> Dict[str, str]:
    """The environment of an external program: temp, profile and application-data folders inside `folder`
    (which lies in ES), so that settings files, caches and logs of the program never land in the user's
    profile. Proxy variables are removed: no backend needs the network at run time."""
    folder = Path(folder)
    env = dict(os.environ)
    for name, sub in (("TEMP", "temp"), ("TMP", "temp"), ("TMPDIR", "temp"), ("USERPROFILE", "home"),
                      ("HOME", "home"), ("APPDATA", "appdata"), ("LOCALAPPDATA", "localappdata"),
                      ("XDG_CONFIG_HOME", "config"), ("XDG_CACHE_HOME", "cache"), ("XDG_STATE_HOME", "state")):
        path = folder / sub
        path.mkdir(parents=True, exist_ok=True)
        env[name] = str(path)
    for name in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy", "ALL_PROXY", "all_proxy"):
        env.pop(name, None)
    env["PYTHONNOUSERSITE"] = "1"
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    if extra:
        env.update({key: str(value) for key, value in extra.items()})
    return env


@contextlib.contextmanager
def quiet_errors():
    """While this holds, the process shows no fault window - and neither does a program started meanwhile: Windows
    hands the error mode of a process on to every child it creates, and so to their children. Elsewhere: nothing.

    Why: K-301, 2026-12-02 04:13 - a pool worker of trouting died while starting, just as trouting itself ended,
    and left 'python.exe - Application Error' on the owner's desktop until somebody clicked."""
    kernel32, before = None, None
    if os.name == "nt":
        try:
            import ctypes
            kernel32 = ctypes.windll.kernel32
            before = kernel32.SetErrorMode(SEM_QUIET)
            kernel32.SetErrorMode(before | SEM_QUIET)
        except Exception:                                    # no such call: the program runs as it did before
            kernel32, before = None, None
    try:
        yield
    finally:
        if kernel32 is not None and before is not None:
            kernel32.SetErrorMode(before)


def job_for(process) -> Optional[int]:
    """A Windows job that holds `process` and everything it starts from now on: closing its handle (`end_job`) ends
    what is left of them. The job is the kernel's own list of what the program started - nothing has to be looked
    up by a parent id. None where it cannot be had (not Windows, the program is gone already): `run_program` then
    ends the program alone at its limit."""
    if os.name != "nt":
        return None
    try:
        import ctypes
        from ctypes import wintypes

        class Basic(ctypes.Structure):
            _fields_ = [("PerProcessUserTimeLimit", ctypes.c_int64), ("PerJobUserTimeLimit", ctypes.c_int64),
                        ("LimitFlags", wintypes.DWORD), ("MinimumWorkingSetSize", ctypes.c_size_t),
                        ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", wintypes.DWORD),
                        ("Affinity", ctypes.c_size_t), ("PriorityClass", wintypes.DWORD),
                        ("SchedulingClass", wintypes.DWORD)]

        class Counters(ctypes.Structure):
            _fields_ = [(name, ctypes.c_uint64) for name in ("ReadOperationCount", "WriteOperationCount",
                                                             "OtherOperationCount", "ReadTransferCount",
                                                             "WriteTransferCount", "OtherTransferCount")]

        class Extended(ctypes.Structure):
            _fields_ = [("BasicLimitInformation", Basic), ("IoInfo", Counters), ("ProcessMemoryLimit", ctypes.c_size_t),
                        ("JobMemoryLimit", ctypes.c_size_t), ("PeakProcessMemoryUsed", ctypes.c_size_t),
                        ("PeakJobMemoryUsed", ctypes.c_size_t)]

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.CreateJobObjectW.restype = wintypes.HANDLE
        kernel32.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
        kernel32.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
        kernel32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        job = kernel32.CreateJobObjectW(None, None)
        if not job:
            return None
        limits = Extended()
        limits.BasicLimitInformation.LimitFlags = JOB_KILL_ON_CLOSE
        if not kernel32.SetInformationJobObject(job, JOB_EXTENDED_LIMITS, ctypes.byref(limits), ctypes.sizeof(limits)) \
                or not kernel32.AssignProcessToJobObject(job, int(process._handle)):
            kernel32.CloseHandle(job)
            return None
        return int(job)
    except Exception:
        return None


def end_job(job: Optional[int]) -> None:
    """Close the job of `job_for`: every process still in it is ended."""
    if job:
        try:
            import ctypes
            from ctypes import wintypes
            kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
            kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
            kernel32.CloseHandle(job)
        except Exception:
            pass


def run_program(command: Sequence[str], cwd: Path, env: Dict[str, str], output_path: Path, limit_s: float,
                poll_s: float = 0.5) -> dict:
    """Run `command` with stdout and stderr appended to `output_path`; end it, with everything it started, when it
    is still running after `limit_s` seconds of wall clock. The program is put into a Windows job of its own at its
    start (`job_for`) and ended THROUGH THAT JOB: the job holds what the program started and nothing else, so no
    process is ever looked up by a parent id (Windows uses id numbers again - an older process of somebody else
    could be taken for a child; the owner's rule of 2026-12-02: a chat ends only what it started). Where no job
    could be made, the program alone is ended through its handle and its output says so. When the program has
    ended by itself, what it left behind ends with it; neither it nor a child of it opens a fault window
    (`quiet_errors`).

    -> {"exit_code": int | None, "seconds": float, "timed_out": bool, "started": bool, "error": str}
    """
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    started = time.time()
    with open(output_path, "a", encoding="utf-8", errors="replace") as handle:
        handle.write("$ " + " ".join(str(part) for part in command) + "\n")
        handle.flush()
        flags = NO_WINDOW | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        try:
            with quiet_errors():
                process = subprocess.Popen([str(part) for part in command], cwd=str(cwd), env=env, stdout=handle,
                                           stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, creationflags=flags)
        except OSError as error:
            return {"exit_code": None, "seconds": 0.0, "timed_out": False, "started": False,
                    "error": f"{type(error).__name__}: {error}"}
        note = getattr(kicad, "note_pid", None)              # the owner's rule of 2026-12-02 09:13: every program a
        if note is not None:                                 # chat starts is written down at its start (PCBX_PIDS_FILE)
            note(process.pid, Path(str(command[0])).name, command)
        job = job_for(process)
        timed_out = False
        try:
            while True:
                try:
                    process.wait(timeout=poll_s)
                    break
                except subprocess.TimeoutExpired:
                    if time.time() - started > limit_s:
                        timed_out = True
                        if job:                              # the job is the kernel's own list of what this program
                            end_job(job)                     # started: all of it ends here, and nothing else on the PC
                            job = None
                        else:                                # no job could be made: the program alone, by its handle
                            handle.write("pcbx: no job object could be made for this program - at its limit only the "
                                         "program itself is ended; what it may have started is not looked for\n")
                            handle.flush()
                            process.kill()
                        try:
                            process.wait(timeout=20)
                        except subprocess.TimeoutExpired:
                            process.kill()
                        break
        finally:
            end_job(job)                                     # a child the program left behind ends with it
    return {"exit_code": process.returncode, "seconds": round(time.time() - started, 2), "timed_out": timed_out,
            "started": True, "error": ""}


def tail(path: Path, lines: int = 12, width: int = 200) -> List[str]:
    """The last lines of a program's output, cut to `width` characters (for notes and logs)."""
    try:
        content = Path(path).read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return []
    return [line[:width] for line in content[-lines:]]


def hhmmss(seconds: float) -> str:
    seconds = max(1, int(seconds))
    return f"{seconds // 3600:02d}:{seconds % 3600 // 60:02d}:{seconds % 60:02d}"


# --------------------------------------------------------------------------------------------- nets and copper
def wanted_nets(board: Board, nets: Optional[Iterable[str]], protected: Optional[Iterable[str]]) -> List[str]:
    """The nets a router may lay copper for: the given ones (None: every net) that have at least two pads and
    are not protected. Names as the board has them."""
    guarded = set(protected or ())
    pads = board.net_pads()
    candidates = list(pads) if nets is None else list(nets)
    return sorted(net for net in set(candidates) if net and net not in guarded and len(pads.get(net, ())) >= 2)


def _round(value: float) -> float:
    return round(float(value), 4)


def signature(item) -> tuple:
    """What makes a track or via the same piece of copper: kind, net, layers, geometry, lock flag."""
    if hasattr(item, "start"):                               # Track
        mid = (_round(item.mid[0]), _round(item.mid[1])) if getattr(item, "mid", None) else None
        return (item.kind, item.net, item.layer, (_round(item.start[0]), _round(item.start[1])),
                (_round(item.end[0]), _round(item.end[1])), mid, _round(item.width), bool(item.locked))
    return ("via", item.net, tuple(item.layer_pair), (_round(item.x), _round(item.y)), _round(item.size),
            _round(item.drill), bool(item.locked))


def snapshot(board: Board, protected: Optional[Iterable[str]] = None, everything: bool = False) -> Dict[str, tuple]:
    """{uuid: signature} of the copper that must come back identical: every locked track and via, every track
    and via of a protected net, or (everything=True) all copper of the board."""
    guarded = set(protected or ())
    found: Dict[str, tuple] = {}
    for item in list(board.tracks) + list(board.vias):
        if everything or item.locked or item.net in guarded:
            found[item.uuid] = signature(item)
    return found


def compare(before: Dict[str, tuple], after_board: Board, limit: int = 8) -> dict:
    """The lock list of before against the board after the run.
    -> {"ok", "checked", "missing": n, "changed": n, "examples": ["via GND at (..) missing", ...]}"""
    now = {item.uuid: signature(item) for item in list(after_board.tracks) + list(after_board.vias)}
    missing, changed, examples = 0, 0, []
    for uuid, wanted in before.items():
        got = now.get(uuid)
        if got is None:
            missing += 1
            if len(examples) < limit:
                examples.append(f"{wanted[0]} of {wanted[1]} at {wanted[3]} is gone")
        elif got != wanted:
            changed += 1
            if len(examples) < limit:
                examples.append(f"{wanted[0]} of {wanted[1]} at {wanted[3]} changed")
    return {"ok": not missing and not changed, "checked": len(before), "missing": missing, "changed": changed,
            "examples": examples}


def footprint_poses(board: Board) -> Dict[str, tuple]:
    """{ref: (x, y, rot, side, locked, pad nets)} - the placement and the netlist a router may never change."""
    poses = {}
    for fp in board.footprints:
        pads = tuple(sorted((pad.number, pad.net) for pad in fp.pads))
        poses[fp.ref] = (_round(fp.x), _round(fp.y), _round(fp.rot), fp.side, bool(fp.locked), pads)
    return poses


def zone_outlines(board: Board) -> Dict[str, tuple]:
    """{uuid: (net, layers, rule area?, keepout settings, outline bounds and area)} of every zone and rule area."""
    found = {}
    for zone in board.zones:
        outline = zone.outline
        bounds = tuple(_round(v) for v in outline.bounds) if outline is not None and not outline.is_empty else ()
        area = _round(outline.area) if outline is not None else 0.0
        keepout = tuple(sorted((zone.keepout or {}).items())) if zone.keepout else ()
        found[zone.uuid] = (zone.net, tuple(zone.all_layers), bool(zone.is_rule_area), keepout, bounds, area)
    return found


def routing_copy(board_path, work: Path, protected: Optional[Iterable[str]], lock_existing: bool = True,
                 guards: Sequence[dict] = ()) -> Tuple[Path, dict]:
    """Write the copy an external router works on into `work`: the board with the copper of the protected nets
    locked - and, with `lock_existing`, every track and via that is already there (the owner's run C on the
    H743: "all existing copper locked"). The project's rules files are copied beside it, because KiCad takes the
    net classes for the DSN from the .kicad_pro beside the board.

    guards   [{"net", "layer", "start", "end", "width"}] from _thermals.guards(): locked tracks that exist ONLY in
             this copy and hold the thermal spokes of the pads in the pours while the router works.

    -> (path of the copy, {"locked_before": n, "locked_now": n, "tracks": n, "vias": n, "guards": n})
    """
    board_path = Path(board_path)
    board = Board.load(board_path)
    guarded = set(protected or ())
    locked_before = sum(1 for item in list(board.tracks) + list(board.vias) if item.locked)
    for item in list(board.tracks) + list(board.vias):
        if not item.locked and (lock_existing or item.net in guarded):
            board.set_locked(item, True)
    locked_now = sum(1 for item in list(board.tracks) + list(board.vias) if item.locked)
    tracks, vias = len(board.tracks), len(board.vias)
    for guard in guards:
        board.add_track(guard["net"], guard["layer"], guard["start"], guard["end"], guard["width"], locked=True)
    work.mkdir(parents=True, exist_ok=True)
    copy = work / board_path.name
    board.save(copy)
    kicad.copy_project_context(board_path.parent, work, board_path.stem, with_schematic=False)
    return copy, {"locked_before": locked_before, "locked_now": locked_now, "tracks": tracks, "vias": vias,
                  "guards": len(guards)}


GUARD_MATCH_MM = 0.002          # a track of a router's answer within this of a guard's line IS that guard


def without_guards(board: Board, new_items: dict, guards: Sequence[dict]) -> int:
    """B-318 (3): a guard track exists ONLY in the copy a router works on. A router that writes the fixed copper
    of the board into its answer hands the guards back with it; a track of the answer that lies on a guard -
    its net, its layer, within its line - is taken off the model again and out of `new_items`.
    guards: [{"net", "layer", "start", "end", ...}] as they went into `routing_copy`.
    -> the number of tracks taken off (0: no guard came back)"""
    if not guards:
        return 0
    lines: Dict[tuple, list] = {}
    for guard in guards:
        lines.setdefault((guard["net"], guard["layer"]), []).append(
            LineString([guard["start"], guard["end"]]).buffer(GUARD_MATCH_MM))
    fresh = set(new_items.get("tracks", ()))
    back = []
    for track in board.tracks:
        if track.uuid not in fresh or (track.net, track.layer) not in lines:
            continue
        own = LineString(list(track.points))
        if any(body.covers(own) for body in lines[(track.net, track.layer)]):
            back.append(track)
    for track in back:
        board.remove(track)
    gone = {track.uuid for track in back}
    new_items["tracks"] = [uuid for uuid in new_items.get("tracks", ()) if uuid not in gone]
    return len(back)


def own_references(copy) -> int:
    """Give every footprint of a routing copy a reference of its own - in the file `copy`, which is rewritten.

    KiCad writes no Specctra DSN for a board on which two parts share a reference: `ExportSpecctraDSN` returns
    False and says nothing (pw_foc_drive: four mounting holes called `REF**`; in K-300 v2 neither Freerouting nor
    fastroute ever ran on the row - "KiCad wrote no Specctra DSN for the board"). The copy is only what the router
    reads: its session comes back by net, layer and coordinate onto the model of the INPUT, so the names in the
    copy are free. The first footprint of a name keeps it; the others get `<name>_2`, `<name>_3` ... (a name that
    is taken already is skipped). -> the number of references changed"""
    copy = Path(copy)
    counts: Dict[str, int] = {}
    for footprint in Board.load(copy).footprints:
        counts[footprint.ref] = counts.get(footprint.ref, 0) + 1
    shared = sorted(ref for ref, count in counts.items() if count > 1)
    if not shared:
        return 0
    with open(copy, encoding="utf-8", newline="") as handle:
        text = handle.read()
    taken = set(counts)
    changed = 0
    for ref in shared:
        state = {"seen": 0, "number": 1}

        def rename(match, ref=ref, state=state):
            state["seen"] += 1
            if state["seen"] == 1:
                return match.group(0)
            state["number"] += 1
            while f"{ref}_{state['number']}" in taken:
                state["number"] += 1
            taken.add(f"{ref}_{state['number']}")
            return f'{match.group(1)}"{ref}_{state["number"]}"'

        pattern = re.compile(r'(\((?:property "Reference"|fp_text reference)\s+)"' + re.escape(ref) + '"')
        text, hits = pattern.subn(rename, text)
        changed += max(0, hits - 1)
    with open(copy, "w", encoding="utf-8", newline="") as handle:
        handle.write(text)
    return changed


def spoke_guards(filled_board_path, keep: int, board_path, nets: Iterable[str],
                 existing: Optional[Sequence[object]] = None) -> List[dict]:
    """The guard tracks for a routing copy (see _thermals.guards): spokes read from the board as KiCad filled it
    before the run, clearance from the rules in force for the nets to route. [] when `keep` is 0.
    `existing`: the tracks and vias a guard must stay clear of (default: those of the filled board)."""
    if not keep:
        return []
    from . import _thermals
    filled = Board.load(filled_board_path)
    clearance = 0.2
    try:
        from ...project import Project
        in_force = Project.open(board_path).rules()
        values = [float(in_force.for_net(net).clearance) for net in nets]
        values = [value for value in values if value > 0.0]
        if values:
            clearance = min(values)
    except Exception:
        pass
    if existing is None:
        existing = list(filled.tracks) + list(filled.vias)
    return _thermals.guards(_thermals.spoke_regions(filled), keep=int(keep), class_clearance=clearance,
                            existing=existing)


def take_new_copper(board: Board, produced: Board, input_copper: Dict[str, tuple], nets: Iterable[str]) -> dict:
    """For routers that write a board file: lay on `board` (pcbx's model of the input) the tracks and vias that
    `produced` (the file the tool wrote) has more than its input, for the nets that were asked for. Nothing else
    of the tool's file is used. `input_copper` is snapshot(input board, everything=True).
    -> {"tracks": [uuid], "vias": [uuid], "foreign_nets": [...], "arcs": n}, or {"discard": why} when the tool's
       file lacks or changes a piece of the input's copper, or has another placement or netlist."""
    comparison = compare(input_copper, produced)
    if not comparison["ok"]:
        return {"discard": f"{comparison['missing']} piece(s) of the input copper missing and {comparison['changed']} "
                           f"changed in the tool's output: " + "; ".join(comparison["examples"][:2])}
    if footprint_poses(board) != footprint_poses(produced):
        return {"discard": "the tool's output has another placement or another netlist than its input"}
    allowed = set(nets)
    tracks, vias, foreign, arcs = [], [], set(), 0
    for track in produced.tracks:
        if track.uuid in input_copper:
            continue
        if track.net not in allowed:
            foreign.add(track.net)
            continue
        points = track.points
        if track.kind == "arc":
            arcs += 1
        for start, end in zip(points, points[1:]):
            if math.hypot(end[0] - start[0], end[1] - start[1]) < 1e-4:
                continue
            tracks.append(board.add_track(track.net, track.layer, (round(start[0], 4), round(start[1], 4)),
                                          (round(end[0], 4), round(end[1], 4)), round(track.width, 4)).uuid)
    for via in produced.vias:
        if via.uuid in input_copper:
            continue
        if via.net not in allowed:
            foreign.add(via.net)
            continue
        vias.append(board.add_via(via.net, (round(via.x, 4), round(via.y, 4)), round(via.size, 4),
                                  round(via.drill, 4), layers=tuple(via.layer_pair)).uuid)
    return {"tracks": tracks, "vias": vias, "foreign_nets": sorted(foreign), "arcs": arcs}


def project_files(board_copy: Path) -> Dict[str, Path]:
    """The rules files beside a board copy that exist: {".kicad_pro": path, ".kicad_dru": path}."""
    found = {}
    for suffix in (".kicad_pro", ".kicad_dru"):
        path = board_copy.with_suffix(suffix)
        if path.is_file():
            found[suffix] = path
    return found
