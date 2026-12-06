"""
pcbx.kicad - every call into KiCad itself, in one place.

pcbx reads and writes KiCad files with its own lossless reader (pcbx.sexpr, pcbx.board). KiCad is called only
for what only KiCad can do, each time in a process of its own (one board per process: sources/FC/H743_FC/
FAILURE_LOG.md:26):

    kicad-cli            version, DRC with schematic parity (JSON), netlist export, plots
    KiCad's own Python   zone fill, footprint moves / flips, Specctra DSN export and SES import,
                         pad polygons for the verification of pcbx's own geometry

KiCad is found by `find()`: environment variable PCBX_KICAD_CLI, then kicad-cli on PATH, then the usual
install folders. Its Python is the python.exe beside kicad-cli. The version is read from `kicad-cli version`.
Supported: KiCad 9 (tested with 9.0.6). KiCad 10 uses the same commands; the calls that differ are guarded by
`KiCad.major`.

No function here writes to the path it was given as input: results go to `out` paths the caller names.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import textwrap
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Sequence

from . import ROOT

TMP = ROOT / "tmp"
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


class KiCadError(RuntimeError):
    """KiCad could not be found or a KiCad call failed (the message holds the command and its output)."""


@dataclass
class KiCad:
    cli: Path
    python: Optional[Path]
    version: str

    @property
    def major(self) -> int:
        try:
            return int(self.version.split(".")[0])
        except ValueError:
            return 0

    def __str__(self) -> str:
        return f"KiCad {self.version} ({self.cli})"


_found: Optional[KiCad] = None
last_stderr = ""          # what KiCad's Python wrote to stderr in the last run_python call (warnings of KiCad)

# Every KiCad Python job starts with this: messages KiCad would show in a window go to stderr instead, so a
# batch run never waits for somebody to click (a "Message" window appeared once while a board was loaded).
# Asserts of wxWidgets are switched off as well: on 2026-12-01 a "wxWidgets Debug Alert" window of a job of
# BUILDER-B's fastroute test stood on the owner's screen and held that job until its time limit.
_PREAMBLE = """
try:
    import wx
    wx.Log.SetActiveTarget(wx.LogStderr())
    try:
        wx.DisableAsserts()
    except Exception:
        pass
except Exception:
    pass
"""


def _candidates() -> List[Path]:
    out: List[Path] = []
    env = os.environ.get("PCBX_KICAD_CLI")
    if env:
        out.append(Path(env))
    which = shutil.which("kicad-cli")
    if which:
        out.append(Path(which))
    cache = ROOT / "tools" / "local_tools.json"
    try:
        out.append(Path(json.loads(cache.read_text(encoding="utf-8"))["kicad_cli"]))
    except (OSError, ValueError, KeyError):
        pass
    for base in (Path(r"C:\Program Files\KiCad"), Path(r"D:\KiCad"), Path(r"D:\kicad"), Path(r"C:\KiCad")):
        if base.is_dir():
            out.append(base / "bin" / "kicad-cli.exe")
            for sub in sorted(base.iterdir(), reverse=True):
                out.append(sub / "bin" / "kicad-cli.exe")
    for unix in ("/usr/bin/kicad-cli", "/usr/local/bin/kicad-cli",
                 "/Applications/KiCad/KiCad.app/Contents/MacOS/kicad-cli"):
        out.append(Path(unix))
    return out


def find(refresh: bool = False) -> KiCad:
    """The KiCad installation pcbx uses. Raises KiCadError with the places that were tried."""
    global _found
    if _found is not None and not refresh:
        return _found
    tried = []
    for cli in _candidates():
        tried.append(str(cli))
        if not cli.is_file():
            continue
        try:
            done = subprocess.run([str(cli), "version"], capture_output=True, text=True, timeout=60,
                                  creationflags=NO_WINDOW)
        except (OSError, subprocess.TimeoutExpired):
            continue
        version = (done.stdout or "").strip().splitlines()[-1].strip() if done.stdout.strip() else ""
        if done.returncode != 0 or not version:
            continue
        python = None
        for name in ("python.exe", "python3", "python"):
            if (cli.parent / name).is_file():
                python = cli.parent / name
                break
        _found = KiCad(cli=cli, python=python, version=version)
        return _found
    raise KiCadError("kicad-cli was not found. Set PCBX_KICAD_CLI to its full path. Tried: " + "; ".join(tried))


# ------------------------------------------------------------------------------- a child and what it started
# The owner's rule of 2026-12-02 09:13: a process is ended only by the job that started it, through the handle that
# job holds. What a child STARTED cannot be found safely through parent ids: Windows gives process ids out again, so
# "every process whose parent id is my child's id" can name an older process of somebody else (found by BUILDER-B,
# 2026-12-02 09:31). A Windows job object is the system's own list of what a child started: nothing gets into it but
# the child and its descendants, and ending the job ends exactly those (DECISIONS.md D-209).
_KERNEL = None


def _kernel():
    """kernel32 with the four job calls declared (Windows only)."""
    global _KERNEL
    if _KERNEL is None:
        import ctypes
        from ctypes import wintypes
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.CreateJobObjectW.restype = wintypes.HANDLE
        kernel.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
        kernel.AssignProcessToJobObject.restype = wintypes.BOOL
        kernel.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
        kernel.TerminateJobObject.restype = wintypes.BOOL
        kernel.TerminateJobObject.argtypes = [wintypes.HANDLE, wintypes.UINT]
        kernel.CloseHandle.restype = wintypes.BOOL
        kernel.CloseHandle.argtypes = [wintypes.HANDLE]
        _KERNEL = kernel
    return _KERNEL


def job_for_child(process: subprocess.Popen) -> Optional[int]:
    """Put a child this process has JUST started into a Windows job object of its own. Returns the job's handle, or
    None where there is none (not Windows, the child has ended already, the system refused). Everything the child
    starts from then on is in that job. Call it directly after Popen; give the result to end_child() at a time
    limit and to close_job() when the child is done."""
    if os.name != "nt":
        return None
    try:
        kernel = _kernel()
        job = kernel.CreateJobObjectW(None, None)
        if not job:
            return None
        if not kernel.AssignProcessToJobObject(job, int(process._handle)):
            kernel.CloseHandle(job)
            return None
        return int(job)
    except (OSError, AttributeError, TypeError, ValueError):
        return None


def end_child(process: subprocess.Popen, job: Optional[int]) -> bool:
    """End a child of this process at its time limit: with a job (job_for_child) the child and everything it
    started, without one the child alone. Always through a handle this process holds - never through a name, a
    window title or a parent id, and no process is looked up. True when the whole job was ended."""
    if job:
        try:
            if _kernel().TerminateJobObject(job, 1):
                return True
        except OSError:
            pass
    try:
        process.kill()
    except OSError:
        pass
    return False


def close_job(job: Optional[int]) -> None:
    """Give the job's handle back. Nothing is ended by this: what is in the job goes on."""
    if job:
        try:
            _kernel().CloseHandle(job)
        except OSError:
            pass


PIDS_ENV = "PCBX_PIDS_FILE"


def note_pid(pid: int, what: str, command: Sequence[str] = ()) -> None:
    """The owner's rule of 2026-12-02 09:13: every KiCad, kicad-cli or router process a chat starts is written
    down when it starts. If the environment variable PCBX_PIDS_FILE names a file, one line is appended to it,
    tab-separated: the time, the id of the new process, the id of the process that started it, what it is, its
    command line. Without the variable nothing is written, and a file that cannot be written never stops a job.
    `pcbx.kicad` calls it for every job of its own; a module that starts another program (a router) calls it too."""
    target = os.environ.get(PIDS_ENV)
    if not target:
        return
    try:
        import time
        line = "\t".join([time.strftime("%Y-%m-%dT%H:%M:%S"), str(int(pid)), str(os.getpid()),
                          " ".join(str(what).split()),
                          " ".join(" ".join(str(part) for part in command).split())[:300]])
        with open(target, "a", encoding="utf-8") as handle:
            handle.write(line + "\n")
    except (OSError, ValueError):
        pass


def _run_captured(command: Sequence[str], timeout: float, cwd=None) -> subprocess.CompletedProcess:
    """Like subprocess.run with captured text output and no window - but at the timeout the child is ended WITH
    EVERYTHING IT STARTED before subprocess.TimeoutExpired is raised (a job that waits for a click, or one that
    left a helper running, must not outlive its caller and hold a benchmark row until the row's own limit).
    The child sits in a job object of its own (job_for_child): what is ended is what Windows itself lists as
    started by this child. No process is looked up and none is found through a parent id."""
    process = subprocess.Popen([str(part) for part in command], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                               text=True, cwd=str(cwd) if cwd else None, creationflags=NO_WINDOW,
                               encoding="utf-8", errors="replace")
    job = job_for_child(process)
    note_pid(process.pid, Path(str(command[0])).name, command)
    try:
        try:
            out, err = process.communicate(timeout=timeout)
        except subprocess.TimeoutExpired:
            end_child(process, job)
            try:
                out, err = process.communicate(timeout=15)
            except (subprocess.SubprocessError, OSError, ValueError):
                process.kill()
                out, err = "", ""
            raise subprocess.TimeoutExpired(list(command), timeout, output=out, stderr=err)
    finally:
        close_job(job)
    return subprocess.CompletedProcess(list(command), process.returncode, out, err)


def run_cli(args: Sequence[str], timeout: float = 600.0, cwd=None, check: bool = False) -> subprocess.CompletedProcess:
    """kicad-cli with the given arguments, no window, output captured. At the timeout the process is ended with
    everything it started (its own job object) and subprocess.TimeoutExpired is raised."""
    kicad = find()
    done = _run_captured([str(kicad.cli), *map(str, args)], timeout, cwd)
    if check and done.returncode != 0:
        raise KiCadError(f"kicad-cli {' '.join(map(str, args))} exited {done.returncode}: "
                         f"{(done.stderr or done.stdout)[-800:]}")
    return done


def run_python(script: str, args: Sequence[str] = (), timeout: float = 600.0) -> str:
    """A script in KiCad's own Python (it has `pcbnew`). Returns stdout; raises KiCadError on a non-zero exit.
    The script file is written to ES/tmp and removed afterwards. The job cannot open a window (see _PREAMBLE); at
    the timeout it is ended with everything it started (its own job object) and subprocess.TimeoutExpired is raised."""
    kicad = find()
    if kicad.python is None:
        raise KiCadError(f"{kicad} has no Python beside kicad-cli; zone fill and footprint moves need it")
    TMP.mkdir(parents=True, exist_ok=True)
    path = TMP / f"kpy_{uuid.uuid4().hex[:10]}.py"
    path.write_text(_PREAMBLE + textwrap.dedent(script), encoding="utf-8")
    try:
        done = _run_captured([str(kicad.python), str(path), *map(str, args)], timeout)
    finally:
        try:
            path.unlink()
        except OSError:
            pass
    global last_stderr
    last_stderr = done.stderr or ""
    if done.returncode != 0:
        raise KiCadError(f"KiCad Python exited {done.returncode} (0x{done.returncode & 0xFFFFFFFF:X}): "
                         f"{(done.stderr or '')[-1200:]}\n{(done.stdout or '')[-400:]}")
    return done.stdout


# --------------------------------------------------------------------------------------------- DRC
def drc(board: Path, out_json: Optional[Path] = None, parity: bool = True, all_track_errors: bool = True,
        timeout: float = 900.0) -> dict:
    """KiCad's design rules check on a SAVED board file, as a dict (kicad-cli pcb drc --format json).

    The .kicad_pro and .kicad_dru beside the board are the rules KiCad applies (without them KiCad falls back to
    its defaults: sources/FC/H743_FC/analysis/FINDINGS.md:360). Zones are NOT refilled by KiCad 9's command line:
    call refill_zones() first when copper changed. `parity` needs the schematic beside the board.

    Keys of the result: 'violations', 'unconnected_items', 'schematic_parity' (lists), 'kicad_version', 'source'.
    """
    board = Path(board)
    own_file = out_json is None
    if own_file:
        TMP.mkdir(parents=True, exist_ok=True)
        out_json = TMP / f"drc_{uuid.uuid4().hex[:10]}.json"
    args = ["pcb", "drc", "--format", "json", "--severity-all", "--units", "mm", "--output", str(out_json)]
    if all_track_errors:
        args.append("--all-track-errors")
    if parity:
        args.append("--schematic-parity")
    args.append(str(board))
    done = run_cli(args, timeout=timeout)
    try:
        report = json.loads(Path(out_json).read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise KiCadError(f"kicad-cli pcb drc wrote no readable report for {board.name} (exit {done.returncode}): "
                         f"{(done.stderr or done.stdout)[-600:]}") from error
    finally:
        if own_file:
            try:
                Path(out_json).unlink()
            except OSError:
                pass
    report.setdefault("violations", [])
    report.setdefault("unconnected_items", [])
    report.setdefault("schematic_parity", [])
    return report


def drc_summary(report: dict) -> dict:
    """Counts of a DRC report: errors and warnings by type (excluded findings left out), unconnected, parity."""
    errors: Dict[str, int] = {}
    warnings: Dict[str, int] = {}
    for violation in report.get("violations", []):
        if violation.get("excluded"):
            continue
        bucket = errors if violation.get("severity") == "error" else warnings
        bucket[violation.get("type", "?")] = bucket.get(violation.get("type", "?"), 0) + 1
    parity_errors = sum(1 for p in report.get("schematic_parity", [])
                        if p.get("severity") == "error" and not p.get("excluded"))
    return {"errors": sum(errors.values()), "errors_by_type": errors,
            "warnings": sum(warnings.values()), "warnings_by_type": warnings,
            "unconnected": len([u for u in report.get("unconnected_items", []) if not u.get("excluded")]),
            "parity": len(report.get("schematic_parity", [])), "parity_errors": parity_errors,
            "kicad_version": report.get("kicad_version", "")}


# --------------------------------------------------------------------------------------------- KiCad Python jobs
_FILL = r'''
import sys, json, pcbnew
src, dst = sys.argv[1], sys.argv[2]
board = pcbnew.LoadBoard(src)
if board is None:
    print(json.dumps({"error": "KiCad could not load the board"})); sys.exit(3)
zones = board.Zones()
filler = pcbnew.ZONE_FILLER(board)
filler.Fill(zones)
filled = sum(1 for z in zones if z.IsFilled())
pcbnew.SaveBoard(dst, board, True)            # True: the project file is left alone
print(json.dumps({"zones": len(zones), "filled": filled, "version": pcbnew.GetBuildVersion()}))
'''


def refill_zones(board: Path, out: Path, timeout: float = 900.0) -> dict:
    """Have KiCad fill every zone of `board` and save the result as `out` (a different file).

    KiCad rewrites the whole file in its own format, so `out` is not byte-comparable with `board`. The project
    file beside `out` is not touched; copy the .kicad_pro / .kicad_dru beside `board` first if `out` is in
    another folder, because the fill uses the project's clearances.
    """
    board, out = Path(board), Path(out)
    if board.resolve() == out.resolve():
        raise KiCadError("refill_zones never writes over its input: give another output path")
    out.parent.mkdir(parents=True, exist_ok=True)
    result = json.loads(run_python(_FILL, [board, out], timeout=timeout).strip().splitlines()[-1])
    if "error" in result:
        raise KiCadError(f"{result['error']}: {board}")
    return result


_PLACE = r'''
import sys, json, pcbnew
src, dst, job = sys.argv[1], sys.argv[2], json.load(open(sys.argv[3], encoding="utf-8"))
board = pcbnew.LoadBoard(src)
if board is None:
    print(json.dumps({"error": "KiCad could not load the board"})); sys.exit(3)
done, missing = [], []
for move in job["moves"]:
    fp = board.FindFootprintByReference(move["ref"])
    if fp is None:
        missing.append(move["ref"]); continue
    want_back = move.get("side") == "B"
    if move.get("side") in ("F", "B") and want_back != fp.IsFlipped():
        # flip about the footprint's own position, left-right, so the result does not depend on a user setting
        try:
            fp.Flip(fp.GetPosition(), pcbnew.FLIP_DIRECTION_LEFT_RIGHT)
        except (AttributeError, TypeError):
            fp.Flip(fp.GetPosition(), True)
    if "rot" in move and move["rot"] is not None:
        fp.SetOrientationDegrees(float(move["rot"]))
    if "x" in move and move["x"] is not None:
        fp.SetPosition(pcbnew.VECTOR2I(pcbnew.FromMM(float(move["x"])), pcbnew.FromMM(float(move["y"]))))
    if "locked" in move:
        fp.SetLocked(bool(move["locked"]))
    done.append(move["ref"])
if job.get("fill"):
    # the footprints were moved in this job: without a fresh connectivity KiCad's island removal drops every pour
    # that only pads of MOVED parts join (esc_rev1: B.Cu 0 polygons round eleven ground pads - BUILDER-C, CASE-081)
    board.BuildConnectivity()
    pcbnew.ZONE_FILLER(board).Fill(board.Zones())
pcbnew.SaveBoard(dst, board, True)
print(json.dumps({"moved": len(done), "missing": missing}))
'''


def apply_placement(board: Path, out: Path, moves: List[dict], fill: bool = False, timeout: float = 900.0) -> dict:
    """Move footprints with KiCad's own code and save as `out`.

    moves: [{"ref": "C12", "x": 101.5, "y": 80.25, "rot": 90.0, "side": "F" | "B", "locked": bool}, ...] -
    x / y in mm (board coordinates), rot in degrees as KiCad shows it, every key but `ref` optional.
    The order of operations per part is: side, then rotation, then position - the same order pcbx.board uses
    for its in-memory prediction. Footprints are never changed through the live editor API (HR-TOOL-03).
    """
    board, out = Path(board), Path(out)
    if board.resolve() == out.resolve():
        raise KiCadError("apply_placement never writes over its input: give another output path")
    TMP.mkdir(parents=True, exist_ok=True)
    job = TMP / f"place_{uuid.uuid4().hex[:10]}.json"
    job.write_text(json.dumps({"moves": moves, "fill": fill}), encoding="utf-8")
    try:
        result = json.loads(run_python(_PLACE, [board, out, job], timeout=timeout).strip().splitlines()[-1])
    finally:
        try:
            job.unlink()
        except OSError:
            pass
    if "error" in result:
        raise KiCadError(f"{result['error']}: {board}")
    return result


_DSN = r'''
import sys, json, pcbnew
board = pcbnew.LoadBoard(sys.argv[1])
ok = pcbnew.ExportSpecctraDSN(board, sys.argv[2])
print(json.dumps({"ok": bool(ok)}))
'''

_SES = r'''
import sys, json, pcbnew
board = pcbnew.LoadBoard(sys.argv[1])
ok = pcbnew.ImportSpecctraSES(board, sys.argv[2])
if len(sys.argv) > 4 and sys.argv[4] == "fill":
    pcbnew.ZONE_FILLER(board).Fill(board.Zones())
pcbnew.SaveBoard(sys.argv[3], board, True)
print(json.dumps({"ok": bool(ok), "tracks": len(board.GetTracks())}))
'''


def export_dsn(board: Path, dsn: Path, timeout: float = 600.0) -> bool:
    """Specctra DSN of a saved board (the input format of Freerouting and other external routers)."""
    Path(dsn).parent.mkdir(parents=True, exist_ok=True)
    return bool(json.loads(run_python(_DSN, [board, dsn], timeout=timeout).strip().splitlines()[-1])["ok"])


def import_ses(board: Path, ses: Path, out: Path, fill: bool = True, timeout: float = 900.0) -> dict:
    """Bring a Specctra session file back onto `board` and save as `out`."""
    if Path(board).resolve() == Path(out).resolve():
        raise KiCadError("import_ses never writes over its input: give another output path")
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    return json.loads(run_python(_SES, [board, ses, out, "fill" if fill else "nofill"], timeout=timeout)
                      .strip().splitlines()[-1])


_PADS = r'''
import sys, json, pcbnew
board = pcbnew.LoadBoard(sys.argv[1])
ERR = pcbnew.FromMM(0.002)
layer_ids = [l for l in board.GetEnabledLayers().CuStack()]
out = {"version": pcbnew.GetBuildVersion(), "footprints": {}}
for fp in board.GetFootprints():
    ref = fp.GetReference()
    pos = fp.GetPosition()
    entry = {"x": pcbnew.ToMM(pos.x), "y": pcbnew.ToMM(pos.y), "rot": fp.GetOrientationDegrees(),
             "side": "B" if fp.IsFlipped() else "F", "pads": []}
    for pad in fp.Pads():
        p = pad.GetPosition()
        polys = {}
        for lid in layer_ids:
            if not pad.IsOnLayer(lid):
                continue
            poly = pcbnew.SHAPE_POLY_SET()
            try:
                pad.TransformShapeToPolygon(poly, lid, 0, ERR, pcbnew.ERROR_INSIDE)
            except Exception as e:
                continue
            if poly.OutlineCount() == 0:
                continue
            line = poly.Outline(0)
            pts = [(pcbnew.ToMM(line.CPoint(i).x), pcbnew.ToMM(line.CPoint(i).y)) for i in range(line.PointCount())]
            polys[pcbnew.LayerName(lid)] = {"area": pcbnew.ToMM(pcbnew.ToMM(poly.Area())), "pts": pts if len(sys.argv) > 3 else None,
                                              "bbox": [pcbnew.ToMM(poly.BBox().GetLeft()), pcbnew.ToMM(poly.BBox().GetTop()),
                                                       pcbnew.ToMM(poly.BBox().GetRight()), pcbnew.ToMM(poly.BBox().GetBottom())]}
        entry["pads"].append({"number": pad.GetNumber(), "x": pcbnew.ToMM(p.x), "y": pcbnew.ToMM(p.y),
                              "net": pad.GetNetname(), "drill": pcbnew.ToMM(pad.GetDrillSize().x),
                              "polys": polys})
    out["footprints"].setdefault(ref, []).append(entry)
json.dump(out, open(sys.argv[2], "w", encoding="utf-8"))
print(json.dumps({"footprints": len(out["footprints"])}))
'''


def pad_dump(board: Path, out_json: Path, with_points: bool = False, timeout: float = 900.0) -> dict:
    """Pad positions, nets and copper polygons (area, bounding box per layer) as KiCad itself computes them.
    Used by the tests that check pcbx's own geometry against KiCad's (CASE-018)."""
    args = [board, out_json] + (["points"] if with_points else [])
    run_python(_PADS, args, timeout=timeout)
    return json.loads(Path(out_json).read_text(encoding="utf-8"))


# --------------------------------------------------------------------------------------------- schematic
_TEXT_OUTLINES = """
    import sys, json
    import pcbnew
    board = pcbnew.LoadBoard(sys.argv[1])
    rows = {}
    def take(item, owner):
        if not pcbnew.IsCopperLayer(item.GetLayer()) or not item.IsVisible():
            return
        poly = pcbnew.SHAPE_POLY_SET()
        item.TransformTextToPolySet(poly, 0, 5000, pcbnew.ERROR_INSIDE)
        rings = []
        for index in range(poly.OutlineCount()):
            line = poly.Outline(index)
            rings.append([[line.CPoint(i).x / 1e6, line.CPoint(i).y / 1e6] for i in range(line.PointCount())])
        rows[item.m_Uuid.AsString()] = {"owner": owner, "layer": pcbnew.BOARD.GetStandardLayerName(item.GetLayer()),
                                        "text": item.GetText()[:40], "rings": rings}
    for drawing in board.GetDrawings():
        if drawing.GetClass() == "PCB_TEXT":
            take(drawing, None)
    for fp in board.GetFootprints():
        for item in list(fp.GraphicalItems()) + list(fp.GetFields()):
            if item.GetClass() in ("PCB_TEXT", "PCB_FIELD"):
                take(item, fp.GetReference())
    print("TEXTS" + json.dumps(rows))
"""


def text_outlines(board: Path, timeout: float = 300.0) -> Dict[str, dict]:
    """The letters of every visible text on a copper layer as KiCad draws them - the one thing about a text that only
    KiCad knows (its stroke font). -> {uuid of the text: {"owner": footprint reference | None for a text of the
    board, "layer": standard layer name, "text": its first 40 characters, "rings": [[[x, y], ...], ...]}}; the rings
    are the outer outlines of `TransformTextToPolySet` in mm, board coordinates, arcs cut into chords that lie at most
    0.005 mm inside the true outline. The uuids are those of the board file.

    One KiCad job per board FILE: the answer is kept in ES/tmp/text_outlines/<sha256 of the file>.json and read from
    there afterwards. KiCad loads a COPY of the board in a scratch folder - never the file where it lies (a frozen
    benchmark folder gets no project file from this). Used by `pcbx.board.Board.use_text_outlines` (task C-702)."""
    import hashlib
    board = Path(board)
    digest = hashlib.sha256(board.read_bytes()).hexdigest()
    cache = TMP / "text_outlines" / f"{digest}.json"
    if cache.is_file():
        try:
            return json.loads(cache.read_text(encoding="utf-8"))
        except ValueError:
            pass                                               # a damaged cache file: ask KiCad again
    work = TMP / "text_outlines" / f"work_{uuid.uuid4().hex[:10]}"
    work.mkdir(parents=True, exist_ok=True)
    try:
        copy = work / board.name
        shutil.copyfile(str(board), str(copy))
        out = run_python(_TEXT_OUTLINES, args=[copy], timeout=timeout)
    finally:
        shutil.rmtree(work, ignore_errors=True)
    if "TEXTS" not in out:
        raise KiCadError(f"KiCad gave no text outlines for {board.name}: {out[-300:]}")
    rows = json.loads(out[out.index("TEXTS") + 5:])
    temporary = cache.with_name(f"{cache.name}.{uuid.uuid4().hex[:6]}.tmp")
    temporary.write_text(json.dumps(rows), encoding="utf-8")
    os.replace(temporary, cache)
    return rows


def export_netlist(schematic: Path, out: Path, fmt: str = "kicadsexpr", timeout: float = 300.0) -> Path:
    """The netlist of a root schematic (all sheets), written by KiCad: kicad-cli sch export netlist."""
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    run_cli(["sch", "export", "netlist", "--format", fmt, "--output", str(out), str(schematic)], timeout=timeout,
            check=True)
    if not Path(out).is_file():
        raise KiCadError(f"kicad-cli wrote no netlist for {schematic}")
    return Path(out)


def erc(schematic: Path, timeout: float = 300.0) -> dict:
    """KiCad's electrical rules check of a root schematic as a dict (kicad-cli sch erc --format json)."""
    TMP.mkdir(parents=True, exist_ok=True)
    out = TMP / f"erc_{uuid.uuid4().hex[:10]}.json"
    run_cli(["sch", "erc", "--format", "json", "--severity-all", "--output", str(out), str(schematic)], timeout=timeout)
    try:
        return json.loads(out.read_text(encoding="utf-8"))
    finally:
        try:
            out.unlink()
        except OSError:
            pass


def export_svg(board: Path, out_dir: Path, layers: Sequence[str], timeout: float = 300.0, black_and_white: bool = False,
               page_size_mode: int = 2) -> subprocess.CompletedProcess:
    """Plot layers of a saved board to SVG (one file, layers overlaid): the before / after images of a run."""
    Path(out_dir).mkdir(parents=True, exist_ok=True)
    args = ["pcb", "export", "svg", "--output", str(out_dir), "--layers", ",".join(layers),
            "--page-size-mode", str(page_size_mode), "--exclude-drawing-sheet"]
    if black_and_white:
        args.append("--black-and-white")
    args.append(str(board))
    return run_cli(args, timeout=timeout)


# --------------------------------------------------------------------------------------------- project copies
PROJECT_SUFFIXES = (".kicad_pro", ".kicad_dru", ".kicad_sch", ".kicad_sym", ".kicad_wks")
PROJECT_NAMES = ("fp-lib-table", "sym-lib-table")
USER_FILE_SUFFIX = ".pcbx.yaml"      # <stem>.pcbx.yaml beside the project: the owner's values for this board


RUN_FOLDER_NAME = "pcbx_out"        # default run folders of pcbx inside a project folder
RUN_MARKER = ".pcbx_run"            # written into every run folder when a run starts


def _context_files(source_dir: Path) -> List[Path]:
    """Every file below `source_dir`, sorted - without the run folders of pcbx (folders named pcbx_out or
    holding the marker file): they are results and scratch, never the context of the project they lie in.
    (Repair by the BUILDER, 2026-12-01: with the default --out a run copied all earlier runs into its work copy.)"""
    found: List[Path] = []
    for folder, dirnames, filenames in os.walk(source_dir):
        dirnames[:] = [name for name in dirnames
                       if name != RUN_FOLDER_NAME and not os.path.isfile(os.path.join(folder, name, RUN_MARKER))]
        found.extend(Path(folder) / name for name in filenames)
    return sorted(found)


def copy_project_context(source_dir: Path, target_dir: Path, source_stem: str, target_stem: Optional[str] = None,
                         with_schematic: bool = True) -> List[Path]:
    """Copy what KiCad needs beside a board to judge it: <stem>.kicad_pro, <stem>.kicad_dru, the schematic
    sheets (all .kicad_sch of the folder tree), library tables and local libraries - and what pcbx needs: the
    owner's <stem>.pcbx.yaml (his currents, classes and layer plan; found missing by CHECKER-V's verification of
    B-105: a run on the working copy did not see the owner's values). The board itself is not copied. With
    `target_stem` the project, rules and owner's files are renamed to match a renamed board; the root schematic
    too (KiCad pairs board and schematic by name)."""
    source_dir, target_dir = Path(source_dir), Path(target_dir)
    target_stem = target_stem or source_stem
    copied: List[Path] = []
    target_dir.mkdir(parents=True, exist_ok=True)
    for path in _context_files(source_dir):
        if "_holdout" in path.parts:
            continue
        relative = path.relative_to(source_dir)
        suffix = path.suffix.lower()
        # the owner's own values for this board (currents, classes, layer plan: "my overrides win") travel with it
        user_file = len(relative.parts) == 1 and path.name == source_stem + USER_FILE_SUFFIX
        wanted = path.name in PROJECT_NAMES or suffix in PROJECT_SUFFIXES or suffix == ".kicad_mod" or user_file
        if not wanted:
            continue
        if suffix in (".kicad_pro", ".kicad_dru") and path.stem != source_stem:
            continue
        if suffix == ".kicad_sch" and not with_schematic:
            continue
        name = relative
        if user_file:
            name = Path(target_stem + USER_FILE_SUFFIX)
        elif len(relative.parts) == 1 and path.stem == source_stem and suffix in (".kicad_pro", ".kicad_dru", ".kicad_sch"):
            name = Path(target_stem + path.suffix)
        destination = target_dir / name
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, destination)
        copied.append(destination)
    return copied
