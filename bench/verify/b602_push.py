"""
bench/verify/b602_push.py - CHECKER-B's own measurement for the verification of task B-602 (the plugin's push when
KiCad answers and refuses a call; the push button of the result window), together with the look again at B-600.

    python bench/verify/b602_push.py all <board> [<board> ...]   route (when the run is not there), both sides, static,
                                                                  window, compare -> results/verify_data/B-602/*.json
    python bench/verify/b602_push.py route <board>                one `pcbx route` of the TREE's engine on a copy of a benchmark
                                                                  route input (the fixture: a finished run folder)
    python bench/verify/b602_push.py side tree|candidate <board>..   ONE process with that side's pcbx first on its path: its
                                                                  pcbx.plugin.push on stand-ins of KiCad
    python bench/verify/b602_push.py static                       the sources of both sides read with `ast`, the README, the
                                                                  launcher's lines for the push's exit codes
    python bench/verify/b602_push.py window <board>               the result window of both sides in KiCad's own Python, built
                                                                  and NEVER SHOWN: the push button after a push that ended
                                                                  with each exit code
    python bench/verify/b602_push.py compare <board>..            the judgement of everything above against B-602's accept
    python bench/verify/b602_push.py suites candidate|red         the candidate's two test modules, on the candidate or on MY
                                                                  red copy (the candidate's tests over the tree's push.py,
                                                                  action.py and launcher.py)
    python bench/verify/b602_push.py b600                         bench/verify/b600_plugin.py's measurement on the candidate's
                                                                  plugin (scratch and data of its own)
    python bench/verify/b602_push.py report --verdict .. --summary ..   -> results/verify/B-602.md

NOTHING HERE TALKS TO A RUNNING KICAD AND NOTHING HERE SHOWS A WINDOW (the owner's order of 2026-12-04 20:24). The push is
only ever given a stand-in: `kipy.KiCad` is replaced in the measuring process and KICAD_API_SOCKET names a pipe that does
not exist. ONE case uses the client library's real class - told to dial exactly that missing pipe - to see what the push
says when no KiCad answers. The wx window is built in KiCad's own Python (pcbx.kicad.run_python, no console window) and
never shown; `wx.MessageBox` is replaced by a stand-in that answers, so no box can appear.

What is measured, none of it with the BUILDER's tests (those run in `suites`, as a second thing):
  * accept (2): on the stand-in of B-601's verification (results/verify/scripts/verify_b601.py: Recorder, StandIn) the
    candidate's push and the tree's push make the same calls in the same order, create the same items, one commit; the five
    refusals of B-601 and exit 3 answer the same on both sides;
  * accept (1), (1a): my own stand-in that keeps what KiCad would keep (items of an open commit are pending, a drop
    forgets them, a commit puts them into the board) fails ONE call - the first request or one of the eight after it -
    with the client library's own ApiError (busy, not ready, unhandled, unpack), its ConnectionError, a built-in
    TimeoutError or a RuntimeError: exit code, the printed line, the traceback, what is left in the board, the calls;
  * accept (4), (5): the sources and the README; accept (7): the window.
"""
from __future__ import annotations

import argparse
import ast
import contextlib
import difflib
import hashlib
import importlib
import importlib.util
import io
import json
import os
import re
import shutil
import subprocess
import sys
import time
import traceback
import unittest
from pathlib import Path
from typing import Dict, List, Optional

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
VENV_PYTHON = ROOT / ".venv" / "Scripts" / "python.exe"
CANDIDATE = ROOT / "tmp" / "builder-c" / "engine_b602b"
WORK = ROOT / "tmp" / "checker-b" / "b602"                   # the route runs (the fixtures) lie here, one folder a board
DATA_BASE = ROOT / "results" / "verify_data" / "B-602"
DATA = DATA_BASE / CANDIDATE.name                             # the data of one candidate
SCRATCH = WORK / CANDIDATE.name                               # the scratch of one candidate
REPORT = ROOT / "results" / "verify" / "B-602.md"
V_SCRIPT = ROOT / "results" / "verify" / "scripts" / "verify_b601.py"
RED = SCRATCH / "red_copy"
RED8 = SCRATCH / "red8_copy"
RED_TREE = SCRATCH / "red_tree_copy"
BEFORE_8 = ROOT / "tmp" / "builder-c" / "engine_b602b"         # the candidate before accept point (8): push.py 092129fd5c29
BASE = ROOT                                                   # the side every comparison calls "the tree": the tree itself,
#                                                               or - since B-602 is IN the tree - a kept state of it before
#                                                               B-602 (`make_base`, option --base), so that a red side stays red
KEPT_BEFORE_THE_MOVE = WORK / "tree_before_move"              # the tree's eight files as they were at 21:42:50 on 2026-12-04
NOWHERE = "ipc://" + str(WORK / "no_kicad_here.sock")
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

SIX = ("pcbx/plugin/push.py", "pcbx/plugin/README.md", "pcbx/tests/test_plugin_engine.py",
       "pcbx/plugin/pcbx_kicad/action.py", "pcbx/plugin/pcbx_kicad/launcher.py", "pcbx/tests/test_plugin_shell.py")
RED_FILES = ("pcbx/plugin/push.py", "pcbx/plugin/pcbx_kicad/action.py", "pcbx/plugin/pcbx_kicad/launcher.py")
CALLS = ("get_board", "get_project", "name", "get_tracks", "get_vias", "get_nets", "begin_commit", "create_items",
         "push_commit")
KINDS = ("busy", "not_ready", "unhandled", "unpack", "lost", "timeout", "other")
WORDS = {"busy": "KiCad is busy and cannot respond to API requests right now",
         "not_ready": "KiCad is not ready to reply",
         "unhandled": "no handler available for request of type kiapi.board.commands.GetNets",
         "unpack": "Failed to unpack NetsResponse from the response to GetNets",
         "no_board": "Expected to be able to retrieve at least one board",
         "lost": "Error receiving reply from KiCad: Timed out",
         "no_dial": "Failed to connect to KiCad: Connection refused",
         "timeout": "timed out",
         "other": "an answer this code does not know"}
BUSY_LEAD = "not pushed: KiCad is busy - end the tool or close the box, then press the button again"
ALLOWED_ON_THE_BOARD = {"name", "get_project", "get_nets", "get_tracks", "get_vias", "begin_commit", "create_items",
                        "push_commit", "drop_commit"}
FORBIDDEN_NAMES = ("update_items", "remove_items", "get_footprints", "FootprintInstance", "get_pads", "get_zones",
                   "refill_zones", "get_shapes", "get_text", "save_as", "revert", "interactive_move", "flip_items",
                   "set_origin", "add_to_selection", "remove_from_selection", "SaveBoard", "SetPosition",
                   "SetOrientation", "Flip", "SetLocked", "BOARD_COMMIT", "GetFootprints", "Footprints")
WINDOW_CODES = (5, 3, 2, 4, 7, 0)
WINDOW_SAID = {
    "5": BUSY_LEAD + " (KiCad said at the nets of the open board: 'KiCad is busy and cannot respond to API requests right "
         "now'; nothing was created in the board)",
    "3": "not pushed: KiCad's API cannot be reached (ConnectionError: Failed to connect to KiCad: Connection refused) - is "
         "KiCad running with the board open, and is Preferences > Plugins > 'Enable KiCad API' on?",
    "2": "not pushed: the board open in KiCad is another.kicad_pcb, the run was made from this one: open that board",
    "4": "not pushed (or not pushed whole): RuntimeError: an answer this code does not know - look at the board in KiCad; "
         "one Undo takes back what a push created",
    "7": "a push that ended with a code nobody has given a meaning",
    "0": "pcbx route: the new tracks and vias - one Undo in KiCad takes them back; press B to refill the zones",
}


# ------------------------------------------------------------------------------------------------------- small helpers
def set_candidate(path: Path, data_name: Optional[str] = None) -> None:
    """The copy that is judged: its data and its scratch go by its folder name (or by `data_name`)."""
    global CANDIDATE, DATA, SCRATCH, RED, RED8, RED_TREE
    CANDIDATE = Path(path).resolve()
    DATA = DATA_BASE / (data_name or CANDIDATE.name)
    SCRATCH = WORK / (data_name or CANDIDATE.name)
    RED = SCRATCH / "red_copy"
    RED8 = SCRATCH / "red8_copy"
    RED_TREE = SCRATCH / "red_tree_copy"


def set_base(path: Path) -> None:
    global BASE
    BASE = Path(path).resolve()


def nearly(old, new) -> bool:
    """Equal - but numbers may differ by 1 nm (the unit is the millimetre)."""
    if isinstance(old, (list, tuple)) and isinstance(new, (list, tuple)):
        return len(old) == len(new) and all(nearly(first, second) for first, second in zip(old, new))
    if isinstance(old, bool) or isinstance(new, bool) or not isinstance(old, (int, float)) or not isinstance(new, (int, float)):
        return old == new
    return abs(old - new) <= 1.5e-6


def stamp() -> str:
    return time.strftime("%H:%M:%S")


def sha(path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def rel(path) -> str:
    try:
        return Path(path).resolve().relative_to(ROOT.resolve()).as_posix()
    except ValueError:
        return str(path)


def write(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=1, ensure_ascii=False, default=str) + "\n", encoding="utf-8", newline="\n")


def read(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def clean_env(**more) -> Dict[str, str]:
    """The environment of a child of this instrument: no switch of the improvement loop, no Python path of another
    interpreter, and KiCad's API socket named as a pipe that does not exist."""
    env = dict(os.environ)
    for name in ("PCBX_TRY", "PCBX_QUICK", "PCBX_IMPROVEMENTS_FILE", "PYTHONPATH", "PYTHONHOME", "PYTHONSTARTUP",
                 "PCBX_VERIFY_TREE", "PCBX_HOME"):
        env.pop(name, None)
    env.update({"PYTHONIOENCODING": "utf-8", "PYTHONDONTWRITEBYTECODE": "1", "KICAD_API_SOCKET": NOWHERE,
                "KICAD_API_TOKEN": ""})
    env.update(more)
    return env


def six_hashes(root: Path) -> Dict[str, str]:
    return {name: sha(root / name)[:12] for name in SIX if (root / name).is_file()}


def manifest_row(board_name: str) -> dict:
    rows = read(ROOT / "bench" / "manifest.json")["rows"]
    return next(row for row in rows if row["board"] == board_name and row["stage"] == "route")


# ------------------------------------------------------------------------------------------------------- the fixture
def route(board_name: str, seconds: int = 300) -> dict:
    """One `pcbx route` of the tree's engine (B-602 touches no file of the engine) on a copy of the benchmark's route
    input -> WORK/<board>/in (the project) and WORK/<board>/out (the run folder)."""
    work = WORK / board_name
    if work.exists():
        shutil.rmtree(work)
    source = ROOT / manifest_row(board_name)["input"]
    (work / "in").mkdir(parents=True)
    for path in source.parent.iterdir():
        if path.is_file():
            shutil.copyfile(path, work / "in" / path.name)
        elif path.is_dir() and not path.name.startswith("pcbx_out"):
            shutil.copytree(path, work / "in" / path.name)
    board = work / "in" / source.name
    before = sha(board)
    started = time.time()
    done = subprocess.run([str(VENV_PYTHON), "-m", "pcbx", "route", str(board), "--out", str(work / "out"),
                           "--time-limit", str(seconds)], cwd=str(ROOT), env=clean_env(), capture_output=True, text=True,
                          encoding="utf-8", errors="replace", timeout=seconds + 900, creationflags=NO_WINDOW)
    out = {"board": board_name, "input": rel(board), "input_sha256": before, "input_unchanged": sha(board) == before,
           "exit_code": done.returncode, "seconds": round(time.time() - started, 1), "run_folder": rel(work / "out")}
    record_path = work / "out" / "run.json"
    if record_path.is_file():
        record = read(record_path)
        new = record.get("new_items") or {}
        out.update({"run_exit_code": record.get("exit_code"), "result": record.get("result"),
                    "new_tracks": len(new.get("tracks") or []), "new_vias": len(new.get("vias") or []),
                    "moved_parts": record.get("moved_parts"), "run_input": record.get("input"),
                    "run_input_sha256_is_the_copy": record.get("input_sha256") == before})
    else:
        out["problem"] = ((done.stdout or "") + (done.stderr or ""))[-600:]
    write(DATA / f"route_{board_name}.json", out)
    print(f"{stamp()} route {board_name}: exit {out['exit_code']}, {out['seconds']} s, new tracks {out.get('new_tracks')}, "
          f"new vias {out.get('new_vias')}, result {out.get('result')}", flush=True)
    return out


def make_base() -> Path:
    """A kept state of the tree BEFORE B-602 as a folder of its own: the candidate's pcbx/ with B-602's six files as the
    tree had them before the move of 2026-12-04 21:45 (my copies of 21:42:50 in tmp/checker-b/b602/tree_before_move).
    Since that move the tree itself holds B-602; a red side that must be 'the tree before B-602' is read from here."""
    base = WORK / "base_before_b602"
    kept = read(KEPT_BEFORE_THE_MOVE / "kept.json")
    if base.exists():
        shutil.rmtree(base)
    shutil.copytree(CANDIDATE / "pcbx", base / "pcbx", ignore=shutil.ignore_patterns("__pycache__", "_runs"))
    for name in SIX:
        shutil.copyfile(KEPT_BEFORE_THE_MOVE / name, base / name)
    record = {"made": time.strftime("%Y-%m-%dT%H:%M:%S"), "folder": rel(base), "made_from": rel(CANDIDATE),
              "the_six_before_the_move": {name: sha(base / name)[:12] for name in SIX},
              "as_kept": all(sha(base / name) == kept["files"][name] for name in SIX), "kept_at": kept.get("taken"),
              "unlike_the_candidate": sorted(path.relative_to(base).as_posix() for path in sorted((base / "pcbx").rglob("*"))
                                             if path.is_file() and sha(path) != sha(CANDIDATE / path.relative_to(base)))}
    write(DATA / "base.json", record)
    print(f"{stamp()} the kept state of the tree before B-602: {record['folder']} (from {record['made_from']}); its six files "
          f"{record['the_six_before_the_move']} are the ones kept at {record['kept_at']}: {record['as_kept']}; unlike the "
          f"candidate: {len(record['unlike_the_candidate'])} files", flush=True)
    return base


# ------------------------------------------------------------------------------------------------------- the stand-ins
def error_of(kind: str) -> BaseException:
    """A new exception of that kind, as the client library raises it (kicad-python 0.9.2, kipy/client.py and
    kipy/kicad.py: an answer whose status is not AS_OK is ApiError(message, raw_message, code); a failed dial, send
    or receive is its ConnectionError; no board open is ApiError without a status of KiCad)."""
    from kipy.errors import ApiError
    from kipy.errors import ConnectionError as NoAnswer
    from kipy.proto.common import ApiStatusCode
    words = WORDS[kind]
    if kind == "busy":
        return ApiError("KiCad returned error: " + words, raw_message=words, code=ApiStatusCode.AS_BUSY)
    if kind == "not_ready":
        return ApiError("KiCad returned error: " + words, raw_message=words, code=ApiStatusCode.AS_NOT_READY)
    if kind == "unhandled":
        return ApiError("KiCad returned error: " + words, raw_message=words, code=ApiStatusCode.AS_UNHANDLED)
    if kind in ("unpack", "no_board"):
        return ApiError(words)
    if kind in ("lost", "no_dial"):
        return NoAnswer(words)
    if kind == "timeout":
        return TimeoutError(words)
    if kind == "other":
        return RuntimeError(words)
    raise ValueError(kind)


class OpenBoard(object):
    """My stand-in of the board KiCad has open. It keeps what KiCad would keep: items created while a commit is open
    are PENDING, a commit puts them into the board, a drop forgets them; items created with no commit open are in the
    board at once. ONE call can be made to fail (`fail_at`, `kind`); the drop of a commit can be made to fail too
    (`drop_kind`); `taken` = the commit is taken and only its answer is lost."""

    def __init__(self, path, nets, tracks, vias, fail_at=None, kind=None, drop_kind=None, taken=False):
        self._path, self._nets, self._tracks, self._vias = Path(path), list(nets), int(tracks), int(vias)
        self._fail_at, self._kind, self._drop_kind, self._taken = fail_at, kind, drop_kind, taken
        self._count = 0
        self.calls, self.in_board, self.pending, self.commits, self.dropped, self.other = [], [], {}, [], 0, []

    def _reach(self, call):
        if call == self._fail_at:
            self.calls.append(call + " FAILED")
            raise error_of(self._kind)
        self.calls.append(call)

    @property
    def name(self):
        self._reach("name")
        return self._path.name

    def get_project(self):
        self._reach("get_project")
        folder = str(self._path.parent)

        class Project(object):
            path = folder
        return Project()

    def get_nets(self):
        self._reach("get_nets")
        from kipy.board_types import Net
        nets = []
        for name in self._nets:
            net = Net()
            net.name = name
            nets.append(net)
        return nets

    def get_tracks(self):
        self._reach("get_tracks")
        return [object()] * self._tracks

    def get_vias(self):
        self._reach("get_vias")
        return [object()] * self._vias

    def begin_commit(self):
        self._reach("begin_commit")
        self._count += 1
        commit = "commit-%d" % self._count
        self.pending[commit] = []
        return commit

    def create_items(self, items):
        self._reach("create_items")
        items = list(items)
        if self.pending:
            self.pending[sorted(self.pending)[-1]].extend(items)
        else:
            self.in_board.extend(items)
        return list(items)

    def push_commit(self, commit, message=""):
        if self._fail_at == "push_commit" and self._taken:              # KiCad takes the commit; its answer is lost
            self.in_board.extend(self.pending.pop(commit, []))
            self.commits.append(str(message))
        self._reach("push_commit")
        self.in_board.extend(self.pending.pop(commit, []))
        self.commits.append(str(message))

    def drop_commit(self, commit):
        if self._drop_kind:
            self.calls.append("drop_commit FAILED")
            raise error_of(self._drop_kind)
        self.calls.append("drop_commit")
        self.pending.pop(commit, None)
        self.dropped += 1

    def __getattr__(self, name):
        if name.startswith("_"):
            raise AttributeError(name)
        self.other.append(name)
        raise AttributeError(f"the stand-in has no {name}: the push asked for something it may not use")


class OpenKiCad(object):
    """My stand-in of kipy.KiCad: get_board answers the board, or fails as the FIRST request (`kind`)."""

    def __init__(self, board, kind=None):
        self.board, self._kind, self.calls = board, kind, []

    def get_board(self):
        if self._kind:
            self.calls.append("get_board FAILED")
            raise error_of(self._kind)
        self.calls.append("get_board")
        return self.board

    def __getattr__(self, name):
        if name.startswith("_"):
            raise AttributeError(name)
        self.calls.append(name)
        raise AttributeError(f"the stand-in of KiCad has no {name}")


def state_of(board, kicad=None) -> dict:
    """What a stand-in holds after the push: its calls and what is left in the board."""
    calls = list(getattr(board, "calls", []))
    names = [call.replace(" FAILED", "") for call in calls]
    out = {"calls": calls, "repeated": sorted({name for name in names if names.count(name) > 1}),
           "asked_for_something_else": list(getattr(board, "other", [])),
           "push_commit_attempts": names.count("push_commit"), "drop_attempts": names.count("drop_commit"),
           "dropped": int(getattr(board, "dropped", 0)), "commits": list(getattr(board, "commits", []))}
    if isinstance(board, OpenBoard):
        out.update({"in_board": len(board.in_board), "pending": sum(len(items) for items in board.pending.values()),
                    "open_commits": len(board.pending)})
    else:                                                       # CHECKER-V's Recorder: created = handed to create_items
        out.update({"created": len(getattr(board, "created", []))})
    if kicad is not None:
        out["kicad_calls"] = list(kicad.calls)
    return out


# ------------------------------------------------------------------------------------------------------- one side
def side(side_name: str, boards: List[str]) -> int:
    """ONE process: this side's pcbx first on the path (the tree's or the candidate's), its pcbx.plugin.push on
    stand-ins. -> DATA/side_<side>_<board>.json"""
    root = (BASE if side_name == "tree" else CANDIDATE).resolve()
    others = {ROOT.resolve(), BASE.resolve(), CANDIDATE.resolve()} - {root}
    sys.path[:] = [str(root)] + [entry for entry in sys.path if entry and Path(entry).resolve() not in others | {root}]
    os.environ["PCBX_VERIFY_TREE"] = str(root)
    os.environ["KICAD_API_SOCKET"] = NOWHERE
    os.environ["KICAD_API_TOKEN"] = ""
    import kipy
    import kipy.kicad
    from kipy.proto.common import ApiStatusCode
    real_kicad = kipy.KiCad

    def forbidden(*_arguments, **_named):
        raise AssertionError("this measurement never connects to a running KiCad")

    kipy.KiCad = forbidden
    kipy.kicad.KiCad = forbidden
    spec = importlib.util.spec_from_file_location("verify_b601_of_checker_v", V_SCRIPT)
    v = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(v)
    v.SCRATCH = SCRATCH / f"v_scratch_{side_name}"              # nothing is written into CHECKER-V's folder
    import pcbx
    from pcbx.plugin import push as push_module
    for module in (pcbx, push_module):
        if root not in Path(module.__file__).resolve().parents:
            print(f"WRONG SIDE: {module.__name__} came from {module.__file__}, not from {root}", flush=True)
            return 2
    try:
        from importlib import metadata
        kipy_version = metadata.version("kicad-python")
    except Exception:                                            # noqa: BLE001
        kipy_version = "?"
    write(DATA / f"v_sources_{side_name}.json", v.step_sources())

    def through_main(run, factory) -> dict:
        """`python -m pcbx.plugin.push <run folder>` as the button runs it (push_module.main), with `factory` in the
        place of the class the push connects with."""
        constructed = []

        def construct(*arguments, **named):
            constructed.append([[str(value) for value in arguments], {key: named[key] for key in sorted(named)}])
            return factory(*arguments, **named)

        kipy.KiCad = construct
        printed, errors = io.StringIO(), io.StringIO()
        raised = None
        code = None
        try:
            with contextlib.redirect_stdout(printed), contextlib.redirect_stderr(errors):
                code = push_module.main([str(run)])
        except BaseException as error:                           # noqa: BLE001  (main() let something through)
            raised = f"{type(error).__name__}: {str(error)[:200]}"
        finally:
            kipy.KiCad = forbidden
        said, wrong = printed.getvalue(), errors.getvalue()
        return {"exit": code, "main_raised": raised, "stdout": said.strip()[:1100],
                "stdout_lines": len([line for line in said.splitlines() if line.strip()]),
                "stderr": wrong.strip()[-300:], "traceback": "Traceback" in wrong, "constructed": constructed}

    for board_name in boards:
        work = WORK / board_name
        run_folder = work / "out"
        record = read(run_folder / "run.json")
        input_board = work / "in" / Path(str(record["input"])).name
        result = run_folder / str(record["result"])
        wanted = v.new_copper(input_board, result)
        old_tracks, old_vias = v._count_old(input_board)
        out = {"side": side_name, "root": rel(root) or ".", "board": board_name, "made": time.strftime("%Y-%m-%dT%H:%M:%S"),
               "push_py": sha(root / "pcbx/plugin/push.py")[:12], "push_module_file": rel(push_module.__file__),
               "kicad_python": kipy_version, "status_codes_of_the_library": list(ApiStatusCode.keys()),
               "run_folder": rel(run_folder), "input": rel(input_board),
               "new_copper_read_from_the_files": {"tracks": len(wanted["tracks"]), "vias": len(wanted["vias"]),
                                                  "arcs": wanted["arcs"], "copper_of_the_input": wanted["old_copper"]}}
        try:
            plan = push_module.plan(run_folder)
            out["plan"] = {"tracks": len(plan["tracks"]), "vias": len(plan["vias"]), "old_copper": plan["old_copper"]}
        except Exception as error:                               # noqa: BLE001
            out["plan"] = {"problem": f"{type(error).__name__}: {str(error)[:300]}"}
            write(DATA / f"side_{side_name}_{board_name}.json", out)
            print(f"{stamp()} {side_name} {board_name}: plan() refuses - {out['plan']['problem']}", flush=True)
            continue

        # millimetres -> nanometres: the client library's from_mm() is int(value * 1_000_000); which values of the plan
        # does it cut by 1 nm where rounding gives the value of the file?
        values = [value for entry in plan["tracks"] for value in entry["start"] + entry["end"] + [entry["width"]]] \
            + [value for entry in plan["vias"] for value in entry["at"] + [entry["size"], entry["drill"]]]
        cut = sorted({value for value in values if int(value * 1_000_000) != round(value * 1_000_000)})
        out["one_nanometre"] = {"values_of_the_plan": len(values), "values_cut_by_1_nm": len([value for value in values
                                                                                         if int(value * 1_000_000) != round(value * 1_000_000)]),
                                "which": cut[:8]}

        def recorder(path=None, nets=None, tracks=None):
            return v.Recorder(path or input_board, wanted["nets"] if nets is None else nets,
                              old_tracks if tracks is None else tracks, old_vias)

        def items_of(created) -> dict:
            raw = hashlib.sha256()
            for item in created:
                proto = getattr(item, "proto", None)
                raw.update(proto.SerializeToString(deterministic=True) if proto is not None else repr(item).encode())
            made = v.created_copper(list(created))
            normal = json.dumps(made, sort_keys=True, default=str)
            unlike = {"created_but_not_in_the_result_file": sorted(set(made["tracks"]) - set(wanted["tracks"]))[:6]
                      + sorted(set(made["vias"]) - set(wanted["vias"]))[:6],
                      "in_the_result_file_but_not_created": sorted(set(wanted["tracks"]) - set(made["tracks"]))[:6]
                      + sorted(set(wanted["vias"]) - set(made["vias"]))[:6]}
            return {"count": len(created), "tracks": len(made["tracks"]), "vias": len(made["vias"]), "other": made["other"],
                    "in_order_sha256": raw.hexdigest()[:16], "normalised_sha256": hashlib.sha256(normal.encode()).hexdigest()[:16],
                    "tracks_equal_the_new_tracks_of_the_result": sorted(made["tracks"]) == sorted(wanted["tracks"]),
                    "vias_equal_the_new_vias_of_the_result": sorted(made["vias"]) == sorted(wanted["vias"]),
                    "items_unlike_the_result_file": len(set(made["tracks"]) - set(wanted["tracks"]))
                    + len(set(made["vias"]) - set(wanted["vias"])), **unlike,
                    "normalised": list(made["tracks"]) + list(made["vias"])}

        # ---- accept (2): the push that goes through, on the stand-in of B-601's verification
        board = recorder()
        kicad = v.StandIn(board)
        entry = {}
        try:
            entry["answer"] = push_module.push(run_folder, kicad=kicad)
        except Exception as error:                               # noqa: BLE001
            entry["error"] = f"{type(error).__name__}: {str(error)[:300]}"
        entry.update(state_of(board, kicad))
        entry["items"] = items_of(board.created)
        out["success_push"] = entry
        board = recorder()
        kicad = v.StandIn(board)
        entry = through_main(run_folder, lambda *a, **k: kicad)
        entry.update(state_of(board, kicad))
        entry["items"] = items_of(board.created)
        out["success_main"] = entry

        # ---- accept (2): the five refusals of B-601, through main()
        refusals = {}
        used = sorted({item[0] for item in wanted["tracks"]} | {item[0] for item in wanted["vias"]})

        def refusal(label, run, board):
            kicad = v.StandIn(board)
            entry = through_main(run, lambda *a, **k: kicad)
            entry.update(state_of(board, kicad))
            refusals[label] = entry

        refusal("another board is open in KiCad", run_folder, recorder(path=input_board.parent / "another.kicad_pcb"))
        refusal("the open board holds one track more than the saved file", run_folder, recorder(tracks=old_tracks + 1))
        refusal("a net of the new copper is missing in the open board", run_folder,
                recorder(nets=[name for name in wanted["nets"] if name != (used[0] if used else None)]))
        moved = work / f"moved_{side_name}"
        if moved.exists():
            shutil.rmtree(moved)
        shutil.copytree(run_folder, moved)
        changed = read(moved / "run.json")
        changed["moved_parts"] = ["R1"]
        (moved / "run.json").write_text(json.dumps(changed), encoding="utf-8")
        refusal("the run moved a part", moved, recorder())
        kept = input_board.read_bytes()
        try:
            input_board.write_bytes(kept + b"\n")
            refusal("the board was saved again since the run", run_folder, recorder())
        finally:
            input_board.write_bytes(kept)
        out["input_restored"] = sha(input_board) == record.get("input_sha256")
        out["refusals"] = refusals

        # ---- accept (2): exit 3 as before
        exit3 = {}
        for label, kind in (("no answer to the first request (the library's ConnectionError)", "no_dial"),
                            ("no board is open (the library's ApiError without a status of KiCad)", "no_board")):
            board = OpenBoard(input_board, wanted["nets"], old_tracks, old_vias)
            kicad = OpenKiCad(board, kind=kind)
            entry = through_main(run_folder, lambda *a, **k: kicad)
            entry.update(state_of(board, kicad))
            exit3[label] = entry

        def no_class(*_a, **_k):
            raise RuntimeError("no KiCad here")

        exit3["the class of the client library cannot be made"] = through_main(run_folder, no_class)
        began = time.time()
        entry = through_main(run_folder, lambda *a, **k: real_kicad(*a, **dict(k, socket_path=NOWHERE)))
        entry["seconds"] = round(time.time() - began, 2)
        exit3["the client library's own class dials a pipe that is not there"] = entry
        out["exit3"] = exit3

        # ---- accept (1), (1a): ONE call fails - the first request or one of the eight after it
        matrix = {}
        for at in CALLS:
            for kind in KINDS:
                board = OpenBoard(input_board, wanted["nets"], old_tracks, old_vias,
                                  fail_at=None if at == "get_board" else at, kind=kind)
                kicad = OpenKiCad(board, kind=kind if at == "get_board" else None)
                entry = through_main(run_folder, lambda *a, **k: kicad)
                entry.update(state_of(board, kicad))
                matrix[f"{at}|{kind}"] = entry
        out["matrix"] = matrix
        drops = {}
        for at in ("create_items", "push_commit"):
            for kind in ("busy", "lost", "other"):
                for drop_kind in ("busy", "lost", "other"):
                    board = OpenBoard(input_board, wanted["nets"], old_tracks, old_vias, fail_at=at, kind=kind,
                                      drop_kind=drop_kind)
                    kicad = OpenKiCad(board)
                    entry = through_main(run_folder, lambda *a, **k: kicad)
                    entry.update(state_of(board, kicad))
                    drops[f"{at}|{kind}|{drop_kind}"] = entry
        out["drops"] = drops
        board = OpenBoard(input_board, wanted["nets"], old_tracks, old_vias, fail_at="push_commit", kind="lost", taken=True)
        kicad = OpenKiCad(board)
        entry = through_main(run_folder, lambda *a, **k: kicad)
        entry.update(state_of(board, kicad))
        out["commit_taken_answer_lost"] = entry
        out["push_py_after"] = sha(root / "pcbx/plugin/push.py")[:12]
        write(DATA / f"side_{side_name}_{board_name}.json", out)
        codes = sorted({str(case["exit"]) for case in matrix.values()})
        print(f"{stamp()} {side_name} {board_name}: push.py {out['push_py']}; goes through: exit {out['success_main']['exit']}, "
              f"{out['success_main']['items']['count']} items; refusals {[case['exit'] for case in refusals.values()]}; "
              f"exit 3 cases {[case['exit'] for case in exit3.values()]}; {len(matrix)} failing calls, exit codes seen {codes}",
              flush=True)
    return 0


# ------------------------------------------------------------------------------------------------------- the sources
def code_names(path: Path) -> dict:
    """What a source file names, read with `ast` (texts and comments do not count)."""
    parsed = ast.parse(path.read_text(encoding="utf-8"))
    imports, names, on_board, on_kicad, pcbnew_names = set(), set(), set(), set(), set()
    for node in ast.walk(parsed):
        if isinstance(node, ast.Import):
            imports.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            imports.add(("." * node.level) + (node.module or ""))
        elif isinstance(node, ast.Attribute):
            names.add(node.attr)
            if isinstance(node.value, ast.Name):
                if node.value.id == "board":
                    on_board.add(node.attr)
                elif node.value.id == "kicad":
                    on_kicad.add(node.attr)
                elif node.value.id == "pcbnew":
                    pcbnew_names.add(node.attr)
        elif isinstance(node, ast.Name):
            names.add(node.id)
    return {"imports": sorted(imports), "kipy": sorted(name for name in imports if name.lstrip(".").split(".")[0] == "kipy"),
            "names_kipy": "kipy" in names, "on_board": sorted(on_board), "on_kicad": sorted(on_kicad),
            "pcbnew": sorted(pcbnew_names), "forbidden": sorted(name for name in FORBIDDEN_NAMES if name in names),
            "lines": len(path.read_text(encoding="utf-8").splitlines())}


def load_launcher(root: Path):
    path = root / "pcbx" / "plugin" / "pcbx_kicad" / "launcher.py"
    spec = importlib.util.spec_from_file_location(f"launcher_{hashlib.sha256(str(path).encode()).hexdigest()[:8]}", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def static() -> dict:
    out = {"made": time.strftime("%Y-%m-%dT%H:%M:%S"), "candidate": rel(CANDIDATE), "files": {}, "sides": {}}
    for name in SIX:
        old = (BASE / name).read_text(encoding="utf-8").splitlines()
        new = (CANDIDATE / name).read_text(encoding="utf-8").splitlines()
        diff = list(difflib.unified_diff(old, new, lineterm="", n=0))
        out["files"][name] = {"tree": sha(BASE / name)[:12], "candidate": sha(CANDIDATE / name)[:12],
                              "added": len([line for line in diff if line.startswith("+") and not line.startswith("+++")]),
                              "removed": len([line for line in diff if line.startswith("-") and not line.startswith("---")]),
                              "crlf_only": b"\n" not in (CANDIDATE / name).read_bytes().replace(b"\r\n", b"")}
    # the whole pcbx/ of both sides
    def listing(root: Path) -> Dict[str, str]:
        return {path.relative_to(root).as_posix(): sha(path) for path in sorted((root / "pcbx").rglob("*"))
                if path.is_file() and "__pycache__" not in path.parts and "_runs" not in path.parts}
    tree_files, candidate_files = listing(BASE), listing(CANDIDATE)
    out["pcbx_files"] = {"tree": len(tree_files), "candidate": len(candidate_files),
                         "differ": sorted(name for name in tree_files if name in candidate_files and tree_files[name] != candidate_files[name]),
                         "only_in_the_candidate": sorted(set(candidate_files) - set(tree_files)),
                         "only_in_the_tree": sorted(set(tree_files) - set(candidate_files))}
    for label, root in (("tree", BASE), ("candidate", CANDIDATE)):
        plugin = root / "pcbx" / "plugin"
        per_file = {path.relative_to(plugin).as_posix(): code_names(path) for path in sorted(plugin.rglob("*.py"))
                    if "__pycache__" not in path.parts}
        launcher = load_launcher(root)
        log = SCRATCH / f"static_push_{label}.log"
        log.parent.mkdir(parents=True, exist_ok=True)
        log.write_text(WINDOW_SAID["5"] + "\n", encoding="utf-8")

        class Ended(object):
            def poll(self):
                return 5
        shown = launcher.PushJob(Ended(), str(log), ["push"]).text()
        readme = (plugin / "README.md").read_text(encoding="utf-8").splitlines()
        start = next((index for index, line in enumerate(readme) if line.startswith("## Tested, and not tested")), None)
        tested = readme[start:] if start is not None else []
        out["sides"][label] = {
            "files": per_file,
            "files_that_import_kipy": sorted(name for name, facts in per_file.items() if facts["kipy"] or facts["names_kipy"]),
            "on_the_board_in_push": per_file.get("push.py", {}).get("on_board"),
            "on_kicad_in_push": per_file.get("push.py", {}).get("on_kicad"),
            "forbidden_names": {name: facts["forbidden"] for name, facts in per_file.items() if facts["forbidden"]},
            "pcbnew_names_of_the_package": sorted({name for file, facts in per_file.items() if file.startswith("pcbx_kicad/")
                                                   for name in facts["pcbnew"]}),
            "push_meaning": {str(code): text for code, text in launcher.PUSH_MEANING.items()},
            "text_of_a_push_that_ended_with_5": shown,
            "readme_lines": len(readme),
            "readme_tested_section_sha256": hashlib.sha256("\n".join(tested).encode("utf-8")).hexdigest()[:16],
            "readme_tested_section_lines": len(tested),
            "readme_says_busy": [line for line in readme if "KiCad is busy" in line or "end the" in line and "tool" in line][:4],
            "readme_says_fresh": [line for line in readme if "fresh KiCad" in line or "Enable KiCad API" in line][:4],
        }
    old = (BASE / "pcbx/plugin/README.md").read_text(encoding="utf-8").splitlines()
    new = (CANDIDATE / "pcbx/plugin/README.md").read_text(encoding="utf-8").splitlines()
    out["readme_diff"] = [line for line in difflib.unified_diff(old, new, lineterm="", n=0)][2:]
    for name in ("pcbx/plugin/pcbx_kicad/action.py", "pcbx/plugin/pcbx_kicad/launcher.py"):
        old = (BASE / name).read_text(encoding="utf-8").splitlines()
        new = (CANDIDATE / name).read_text(encoding="utf-8").splitlines()
        out[f"diff {name}"] = [line for line in difflib.unified_diff(old, new, lineterm="", n=0)][2:]
    write(DATA / "static.json", out)
    candidate = out["sides"]["candidate"]
    print(f"{stamp()} static: kipy is imported in {candidate['files_that_import_kipy']}; on the board in push.py: "
          f"{candidate['on_the_board_in_push']}; forbidden names: {candidate['forbidden_names'] or 'none'}; pcbx files that "
          f"differ from the tree: {len(out['pcbx_files']['differ'])}", flush=True)
    return out


# ------------------------------------------------------------------------------------------------------- the window
_WINDOW = r'''
import json, os, subprocess, sys
plugin_dir, run_folder, board_path, home, scratch, run_exit, said_file = sys.argv[1:8]
sys.path.insert(0, plugin_dir)
import wx
app = wx.App(False)
import pcbx_kicad
from pcbx_kicad import action, launcher
with open(said_file, "r", encoding="utf-8") as handle:
    SAID = json.load(handle)
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
questions = []
def box(*args, **named):                       # the question of on_push is answered YES here: no box is ever shown
    questions.append(str(args[0])[:160] if args else "")
    return wx.YES
wx.MessageBox = box

class Ended(object):                            # the process of the route run: it has ended
    pid = 0
    def __init__(self, code):
        self.code = code
    def poll(self):
        return self.code
    def wait(self, timeout=None):
        return self.code

def windows_shown():
    return [str(window.GetTitle()) for window in wx.GetTopLevelWindows() if window.IsShown()]

out = {"action_file": os.path.abspath(action.__file__), "launcher_file": os.path.abspath(launcher.__file__),
       "python": sys.version.split()[0], "executable": sys.executable,
       "push_meaning": dict((str(key), value) for key, value in launcher.PUSH_MEANING.items()), "codes": {}, "error": None}
program = "import sys; sys.stdout.write(open(sys.argv[1], encoding='utf-8').read()); sys.exit(int(sys.argv[2]))"
try:
    for code in SAID["order"]:
        job = launcher.Job("route", board_path, home, run_folder, Ended(int(run_exit)), run_folder + ".log", ["pcbx", "route"])
        window = action.RunWindow(None, job)            # built, never shown
        window.on_timer(None)                           # the route run has ended
        entry = {"can_push": bool(job.can_push()), "offered": bool(window.push_button.IsEnabled())}
        log_path = os.path.join(scratch, "push_%s.log" % code)
        said_path = os.path.join(scratch, "said_%s.txt" % code)
        with open(said_path, "w", encoding="utf-8") as handle:
            handle.write(SAID["said"][str(code)] + "\n")
        def start_push(dry_run=False, code=code, log_path=log_path, said_path=said_path):
            # a REAL process in the place of pcbx.plugin.push: it says the sentence and ends with the exit code
            with open(log_path, "w", encoding="utf-8") as log:
                process = subprocess.Popen([sys.executable, "-c", program, said_path, str(code)], stdout=log,
                                           stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, creationflags=NO_WINDOW)
            return launcher.PushJob(process, log_path, ["the stand-in of pcbx.plugin.push", str(code)])
        job.push = start_push
        before = len(questions)
        window.on_push(None)                            # the press: the question, the start, the button greyed
        entry["asked"] = len(questions) - before
        entry["while_the_push_runs"] = bool(window.push_button.IsEnabled())
        entry["a_push_runs"] = window.push_job is not None
        if window.push_job is not None:
            entry["exit_code"] = window.push_job.wait(120)
            window.on_timer(None)                       # the timer's tick after the push has ended
        entry["after"] = bool(window.push_button.IsEnabled())
        entry["push_job_cleared"] = window.push_job is None
        entry["status"] = window.status.GetLabel()
        entry["text"] = window.text.GetValue()[:1300]
        entry["timer_running"] = bool(window.timer.IsRunning())
        entry["shown"] = bool(window.IsShown())
        entry["windows_shown"] = windows_shown()
        window.timer.Stop()
        window.Destroy()
        out["codes"][str(code)] = entry
except Exception:
    import traceback
    out["error"] = traceback.format_exc()[-1500:]
out["questions"] = questions[:1]
out["questions_asked"] = len(questions)
print("RESULT " + json.dumps(out))
'''


def window(board_name: str) -> dict:
    """The result window of both sides in KiCad's own Python - built, never shown - after a finished route run: the
    press of the push button (the question answered by a stand-in), a real process that says a sentence and ends with
    an exit code, the timer's tick; is the button live again?"""
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    from pcbx import kicad
    work = WORK / board_name
    record = read(work / "out" / "run.json")
    board = work / "in" / Path(str(record["input"])).name
    scratch = SCRATCH / "window"
    scratch.mkdir(parents=True, exist_ok=True)
    said = scratch / "said.json"
    write(said, {"order": list(WINDOW_CODES), "said": WINDOW_SAID})
    out = {"made": time.strftime("%Y-%m-%dT%H:%M:%S"), "board": board_name, "run_folder": rel(work / "out"),
           "run_exit_code": record.get("exit_code"), "sides": {}}
    for label, root in (("candidate", CANDIDATE), ("tree", BASE)):
        side_scratch = scratch / label
        side_scratch.mkdir(parents=True, exist_ok=True)
        try:
            output = kicad.run_python(_WINDOW, [str(root / "pcbx" / "plugin"), str(work / "out"), str(board), str(ROOT),
                                                str(side_scratch), str(record.get("exit_code")), str(said)], timeout=600)
            line = next((text for text in output.splitlines() if text.startswith("RESULT ")), None)
            answer = json.loads(line[7:]) if line else {"error": "no result line: " + output[-600:]}
        except Exception as error:                               # noqa: BLE001
            answer = {"error": f"{type(error).__name__}: {str(error)[-900:]}"}
        answer["files"] = {name: sha(root / name)[:12] for name in ("pcbx/plugin/pcbx_kicad/action.py",
                                                                    "pcbx/plugin/pcbx_kicad/launcher.py")}
        out["sides"][label] = answer
        codes = answer.get("codes") or {}
        print(f"{stamp()} window {label}: error {answer.get('error')}; offered "
              f"{[entry.get('offered') for entry in codes.values()]}; after a push that ended with "
              + ", ".join(f"{code}: {'LIVE' if entry.get('after') else 'grey'}" for code, entry in codes.items())
              + f"; any window shown: {any(entry.get('shown') or entry.get('windows_shown') for entry in codes.values())}",
              flush=True)
    write(DATA / "window.json", out)
    return out


# ------------------------------------------------------------------------------------------------------- the judgement
def judge_case(at: str, kind: str, case: dict) -> List[str]:
    """What B-602's accept asks of a push whose call `at` failed with `kind` -> what is wrong ([] = as asked)."""
    wrong: List[str] = []

    def need(condition, text):
        if not condition:
            wrong.append(text)

    said = case.get("stdout") or ""
    one_line = case.get("stdout_lines") == 1
    need(case.get("main_raised") is None, f"main() let {case.get('main_raised')} through")
    need(not case.get("repeated"), f"a call was made twice: {case.get('repeated')}")
    need(not case.get("asked_for_something_else"), f"another call: {case.get('asked_for_something_else')}")
    need(case.get("in_board") == 0, f"{case.get('in_board')} items are in the board")
    need(not case.get("commits"), "a commit was taken")
    if at == "get_board":
        need(case.get("calls") == [], f"calls on the board after the first request failed: {case.get('calls')}")
        if kind in ("busy", "not_ready"):
            need(case.get("exit") == 5, f"exit {case.get('exit')}, not 5")
            need(one_line and said.startswith(BUSY_LEAD), "not the one sentence 'KiCad is busy ...'")
            need("(KiCad said at the open board: '" + WORDS[kind] + "'" in said, "KiCad's own words are not in brackets")
            need(not case.get("stderr"), "something on stderr")
        else:
            need(case.get("exit") == 3, f"exit {case.get('exit')}, not 3")
            need(one_line and said.startswith("not pushed: KiCad's API cannot be reached ("), "not the sentence of exit 3")
            need(not case.get("stderr"), "something on stderr")
        return wrong
    commit_open = at in ("create_items", "push_commit")
    made = [call for call in case.get("calls", []) if not call.startswith("drop_commit")]
    if kind == "other" and at == "get_project":                 # as before B-602: the project is not needed, the push goes on
        return [] if case.get("exit") == 0 and len(case.get("commits") or []) == 1 and case.get("in_board") else \
            [f"exit {case.get('exit')}: an unknown error at the project no longer lets the push go on"]
    need(made == list(CALLS[1:CALLS.index(at)]) + [at + " FAILED"], f"the calls are {made}")
    need(case.get("push_commit_attempts") == (1 if at == "push_commit" else 0), "push_commit was (not) called")
    if kind in ("busy", "not_ready", "unhandled", "unpack"):
        need(case.get("exit") == 5, f"exit {case.get('exit')}, not 5")
        need(one_line and said.startswith("not pushed: "), "not ONE line 'not pushed: ...'")
        if kind in ("busy", "not_ready"):
            need(said.startswith(BUSY_LEAD), "not the sentence 'KiCad is busy - end the tool or close the box, then press the button again'")
        need("(KiCad said at " in said and WORDS[kind] in said, "KiCad's own words are not in brackets")
        need(not case.get("stderr"), "something on stderr (a traceback)")
        need("not pushed (or not pushed whole)" not in said, "'not pushed (or not pushed whole)'")
        need(case.get("open_commits") == 0, "a commit is left open")
        need(case.get("dropped") == (1 if commit_open else 0), f"dropped {case.get('dropped')} times")
    elif kind in ("lost", "timeout"):
        need(case.get("exit") == 3, f"exit {case.get('exit')}, not 3")
        need(one_line, "not ONE line")
        need(not case.get("stderr"), "something on stderr (a traceback)")
        if at == "push_commit":
            need(said.startswith("KiCad stopped answering while it took the commit") and "LOOK AT THE BOARD" in said,
                 "not the sentence 'LOOK AT THE BOARD'")
            need(case.get("drop_attempts") == 0, "a drop was sent after a lost answer to the commit")
        else:
            need(said.startswith("not pushed: KiCad stopped answering at "), "not the sentence 'KiCad stopped answering at ...'")
            need(case.get("open_commits") == 0, "a commit is left open")
            need(case.get("dropped") == (1 if commit_open else 0), f"dropped {case.get('dropped')} times")
    else:
        need(case.get("exit") == 4, f"exit {case.get('exit')}, not 4")
        need(bool(case.get("traceback")), "no traceback")
        need("not pushed (or not pushed whole): RuntimeError" in said, "not the sentence of exit 4")
        need(case.get("open_commits") == 0, "a commit is left open")
        need(case.get("dropped") == (1 if commit_open else 0), f"dropped {case.get('dropped')} times")
    return wrong


def judge_drop(key: str, case: dict) -> List[str]:
    """A failing call with a commit open, and KiCad does not take the drop either."""
    at, kind, _drop_kind = key.split("|")
    wrong: List[str] = []

    def need(condition, text):
        if not condition:
            wrong.append(text)

    said = case.get("stdout") or ""
    need(case.get("in_board") == 0, f"{case.get('in_board')} items are in the board")
    need(not case.get("commits"), "a commit was taken")
    need(not case.get("repeated"), f"a call was made twice: {case.get('repeated')}")
    if kind == "busy":
        need(case.get("exit") == 5 and case.get("stdout_lines") == 1 and not case.get("stderr"), f"exit {case.get('exit')}")
        need("KiCad did not take the drop of the open commit either" in said, "the refused drop is not said")
        need(case.get("drop_attempts") == 1, f"{case.get('drop_attempts')} drops were sent")
    elif kind == "lost":
        need(case.get("exit") == 3 and case.get("stdout_lines") == 1 and not case.get("stderr"), f"exit {case.get('exit')}")
        if at == "push_commit":
            need("LOOK AT THE BOARD" in said and case.get("drop_attempts") == 0, "a drop after a lost answer to the commit")
        else:
            need("KiCad did not take the drop of the open commit either" in said, "the refused drop is not said")
            need(case.get("drop_attempts") == 1, f"{case.get('drop_attempts')} drops were sent")
    else:
        need(case.get("exit") == 4 and bool(case.get("traceback")), f"exit {case.get('exit')}")
        need(case.get("drop_attempts") == 1, f"{case.get('drop_attempts')} drops were sent")
        need("look at the board" in said, "the sentence does not say to look at the board")
    return wrong


def compare(boards: List[str]) -> dict:
    checks: List[dict] = []

    def check(point: str, what: str, ok, detail: str = "", counts: bool = True) -> None:
        """`counts` False: an observation beside B-602's accept (it is written down, it does not decide)."""
        checks.append({"point": point, "what": what, "ok": bool(ok), "detail": detail, "counts": counts})

    out = {"made": time.strftime("%Y-%m-%dT%H:%M:%S"), "candidate": rel(CANDIDATE), "boards": {}, "checks": checks}
    for board_name in boards:
        tree = read(DATA / f"side_tree_{board_name}.json")
        cand = read(DATA / f"side_candidate_{board_name}.json")
        summary = {"push_py": {"tree": tree.get("push_py"), "candidate": cand.get("push_py")}}
        if "problem" in (cand.get("plan") or {}) or "problem" in (tree.get("plan") or {}):
            check("(2)", f"{board_name}: the run can be pushed at all", False, str(cand.get("plan")))
            out["boards"][board_name] = summary
            continue
        # ---- (2) the push that goes through
        for key, label in (("success_push", "push() on the stand-in of B-601's verification"),
                           ("success_main", "main() with that stand-in in the place of kipy.KiCad")):
            old, new = tree[key], cand[key]
            check("(2)", f"{board_name}: {label} - the same calls in the same order", old["calls"] == new["calls"] and
                  old.get("kicad_calls") == new.get("kicad_calls"), f"{new.get('kicad_calls')} + {new['calls']}")
            old_items, new_items = old["items"], new["items"]
            old_list, new_list = old_items.get("normalised") or [], new_items.get("normalised") or []
            byte_for_byte = old_items["in_order_sha256"] == new_items["in_order_sha256"]
            unlike = [index for index, (first, second) in enumerate(zip(old_list, new_list)) if first != second]
            mended_only = (len(old_list) == len(new_list) and all(nearly(first, second) for first, second in zip(old_list, new_list))
                           and len(unlike) == old_items.get("items_unlike_the_result_file") and new_items.get("items_unlike_the_result_file") == 0)
            check("(2)", f"{board_name}: {label} - the same items in the same order (byte for byte, or unlike the tree's ONLY in the "
                         f"values the tree cut by 1 nm, which point (8) mends)", new_items["count"] > 0 and (byte_for_byte or mended_only),
                  f"{new_items['tracks']} tracks, {new_items['vias']} vias; byte for byte the tree's: {byte_for_byte}; items that differ "
                  f"from the tree's: {len(unlike)}, each by at most 1 nm: {mended_only}")
            check("(8)", f"{board_name}: {label} - the created items are EXACTLY the new copper of the result board, read from the "
                         f"files, to the nanometre",
                  new_items["tracks_equal_the_new_tracks_of_the_result"] and new_items["vias_equal_the_new_vias_of_the_result"]
                  and not new_items["other"],
                  f"{new_items.get('items_unlike_the_result_file')} items unlike the file, e.g. "
                  f"{new_items.get('created_but_not_in_the_result_file', [])[:1]} for {new_items.get('in_the_result_file_but_not_created', [])[:1]}; "
                  f"values of the plan that from_mm() cuts by 1 nm: {cand.get('one_nanometre')}")
            if key == "success_push":
                cut_values = (tree.get("one_nanometre") or {}).get("values_cut_by_1_nm", 0)
                check("(8)", f"{board_name}: the tree's push.py - where the plan holds a value that from_mm() cuts ({cut_values} "
                             f"here) its items are unlike the file (my own red side), where it holds none they are the file's",
                      (old_items.get("items_unlike_the_result_file", 0) > 0) == (cut_values > 0),
                      f"the tree: {old_items.get('items_unlike_the_result_file')} items unlike the file, e.g. "
                      f"{old_items.get('created_but_not_in_the_result_file', [])[:1]}")
                before_file = DATA_BASE / BEFORE_8.name / f"side_candidate_{board_name}.json"
                if before_file.is_file() and CANDIDATE.name != BEFORE_8.name:
                    before = read(before_file)
                    check("(8)", f"{board_name}: push.py {before.get('push_py')} (the candidate before point (8), measured "
                                 f"{before.get('made')}) - the same: unlike the file where a value is cut",
                          (before["success_push"]["items"].get("items_unlike_the_result_file", 0) > 0) == (cut_values > 0),
                          f"{before['success_push']['items'].get('items_unlike_the_result_file')} items unlike the file")
            check("(2)", f"{board_name}: {label} - one commit, no drop, the same message", new["calls"].count("begin_commit") == 1
                  and len(new["commits"]) == 1 and new["dropped"] == 0 and old["commits"] == new["commits"], str(new["commits"]))
            check("(2)", f"{board_name}: {label} - nothing else was asked of the board", not new["asked_for_something_else"]
                  and "error" not in new, str(new.get("error") or new["asked_for_something_else"]))
        old, new = tree["success_main"], cand["success_main"]
        check("(2)", f"{board_name}: main() - exit 0 and the same line on both sides, nothing on stderr",
              (old["exit"], new["exit"]) == (0, 0) and old["stdout"] == new["stdout"] and not new["stderr"] and new["stdout_lines"] == 1,
              new["stdout"][:200])
        check("(2)", f"{board_name}: main() - the client library's class is made the same way", old["constructed"] == new["constructed"],
              str(new["constructed"]))
        # ---- (2) the five refusals, exit 3
        for label, new in cand["refusals"].items():
            old = tree["refusals"][label]
            check("(2)", f"{board_name}: refusal '{label}' - exit 2 on both sides with the same sentence",
                  (old["exit"], new["exit"]) == (2, 2) and old["stdout"] == new["stdout"] and not new["stderr"], new["stdout"][:160])
            check("(2)", f"{board_name}: refusal '{label}' - nothing created, no commit begun",
                  new.get("created") == 0 and "begin_commit" not in new["calls"] and not new["commits"], str(new["calls"]))
        for label, new in cand["exit3"].items():
            old = tree["exit3"][label]
            check("(2)", f"{board_name}: exit 3 '{label}' - exit 3 on both sides with the same sentence",
                  (old["exit"], new["exit"]) == (3, 3) and old["stdout"] == new["stdout"] and not new["stderr"], new["stdout"][:200])
        check("(2)", f"{board_name}: the input board is again what it was after the measurement", cand.get("input_restored") and
              tree.get("input_restored"))
        # ---- (1), (1a) the failing calls
        wrong_candidate = {key: judge_case(*key.split("|"), case) for key, case in cand["matrix"].items()}
        wrong_tree = {key: judge_case(*key.split("|"), case) for key, case in tree["matrix"].items()}
        for at in CALLS:
            bad = {key: found for key, found in wrong_candidate.items() if key.startswith(at + "|") and found}
            check("(1)/(1a)", f"{board_name}: the call {at} fails with each of {len(KINDS)} kinds of error - exit code, ONE "
                              f"sentence, nothing left in the board, no call after it, no second try", not bad,
                  "; ".join(f"{key}: {', '.join(found)}" for key, found in bad.items())[:600])
        wrong_drops = {key: judge_drop(key, case) for key, case in cand["drops"].items()}
        bad = {key: found for key, found in wrong_drops.items() if found}
        check("(1a)", f"{board_name}: KiCad does not take the drop of the open commit either ({len(wrong_drops)} cases) - it is "
                      f"said, nothing is committed, one drop is sent", not bad,
              "; ".join(f"{key}: {', '.join(found)}" for key, found in bad.items())[:600])
        taken = cand["commit_taken_answer_lost"]
        check("(1a)", f"{board_name}: the commit is taken and only its answer is lost - exit 3, 'LOOK AT THE BOARD', no drop",
              taken["exit"] == 3 and "LOOK AT THE BOARD" in taken["stdout"] and taken["drop_attempts"] == 0 and taken["stdout_lines"] == 1,
              taken["stdout"][:200])
        summary["cases"] = len(cand["matrix"])
        summary["cases_as_asked_on_the_candidate"] = len([key for key, found in wrong_candidate.items() if not found])
        summary["cases_not_as_asked_on_the_tree"] = sorted(key for key, found in wrong_tree.items() if found)
        summary["cases_as_asked_on_the_tree_too"] = sorted(key for key, found in wrong_tree.items() if not found)
        summary["exit_codes"] = {side_name: {at: {kind: data["matrix"][f"{at}|{kind}"]["exit"] for kind in KINDS} for at in CALLS}
                                 for side_name, data in (("tree", tree), ("candidate", cand))}
        check("(3)", f"{board_name}: the tree's push.py does NOT do what is asked in the cases B-602 repairs (my own red side)",
              len(summary["cases_not_as_asked_on_the_tree"]) >= 8 * 4, f"{len(summary['cases_not_as_asked_on_the_tree'])} of {len(wrong_tree)} cases")
        check("files", f"{board_name}: push.py stood still while it was measured", cand.get("push_py") == cand.get("push_py_after")
              and tree.get("push_py") == tree.get("push_py_after"))
        out["boards"][board_name] = summary
    cut_somewhere = [name for name in boards if (DATA / f"side_tree_{name}.json").is_file()
                     and (read(DATA / f"side_tree_{name}.json").get("one_nanometre") or {}).get("values_cut_by_1_nm", 0) > 0]
    check("(8)", "at least one of the boards holds a value that the client library's from_mm() cuts by 1 nm (else point (8) is "
                 "not measured)", bool(cut_somewhere), str(cut_somewhere))
    # ---- (4), (5), PUSH_MEANING: the sources
    if (DATA / "static.json").is_file():
        facts = read(DATA / "static.json")
        cand, tree = facts["sides"]["candidate"], facts["sides"]["tree"]
        check("(4)", "kipy is imported in push.py only", cand["files_that_import_kipy"] == ["push.py"], str(cand["files_that_import_kipy"]))
        check("(4)", "on the board push.py calls only the nine names of B-601, on KiCad only get_board",
              set(cand["on_the_board_in_push"]) <= ALLOWED_ON_THE_BOARD and cand["on_kicad_in_push"] == ["get_board"]
              and set(cand["on_the_board_in_push"]) == set(tree["on_the_board_in_push"]),
              f"{cand['on_the_board_in_push']} / {cand['on_kicad_in_push']}")
        hits = {name: found for name, found in cand["forbidden_names"].items()}
        check("(4)", "no update_items, no remove_items, no footprint, pad or zone, no save in the plugin's code", not hits, str(hits))
        check("(4)", "the package KiCad loads takes of pcbnew only ActionPlugin and GetBoard",
              cand["pcbnew_names_of_the_package"] == ["ActionPlugin", "GetBoard"], str(cand["pcbnew_names_of_the_package"]))
        check("(5)", "the README has the sentence of a busy KiCad", any("KiCad is busy - end the" in line for line in cand["readme_says_busy"])
              and not any("KiCad is busy" in line for line in tree["readme_says_busy"]), str(cand["readme_says_busy"][:2])[:300])
        check("(5)", "the README says 'Enable KiCad API' is off in a fresh KiCad and that exit 3 says so",
              any("in a fresh KiCad it is off" in line for line in cand["readme_says_fresh"]), str(cand["readme_says_fresh"][:2])[:300])
        check("(5)", "the list 'Tested, and not tested' is not rewritten (the same lines as the tree's)",
              cand["readme_tested_section_sha256"] == tree["readme_tested_section_sha256"] and cand["readme_tested_section_lines"] > 10,
              f"{cand['readme_tested_section_lines']} lines, {cand['readme_tested_section_sha256']}")
        check("(7)", "PUSH_MEANING has its line for 5; a push that ended with 5 is shown with its sentence and that line",
              "5" in cand["push_meaning"] and "KiCad is busy" in cand["push_meaning"]["5"] and "ended with exit code" not in
              cand["text_of_a_push_that_ended_with_5"] and "(" + cand["push_meaning"]["5"] + ")" in cand["text_of_a_push_that_ended_with_5"]
              and "ended with exit code 5" in tree["text_of_a_push_that_ended_with_5"], cand["push_meaning"].get("5", ""))
        check("files", "of the files the copy holds it differs from the tree in B-602's six and B-339's two, and holds no file "
                       "the tree has not",
              sorted(facts["pcbx_files"]["differ"]) in (sorted(list(SIX) + ["pcbx/place/thermal.py", "pcbx/tests/test_place_thermal.py"]),
                                                        sorted(SIX))
              and not facts["pcbx_files"]["only_in_the_candidate"],
              f"{facts['pcbx_files']['candidate']} files in the copy's pcbx/, {facts['pcbx_files']['tree']} in the tree's "
              f"({len(facts['pcbx_files']['only_in_the_tree'])} the copy does not hold: pcbx/ext/ and the like)")
    else:
        check("(4)", "the sources were read", False, "static.json is not there")
    # ---- (7) the window
    if (DATA / "window.json").is_file():
        seen = read(DATA / "window.json")["sides"]
        cand, tree = seen["candidate"], seen["tree"]
        codes = cand.get("codes") or {}
        check("(7)", "the candidate's window was built in KiCad's Python without an error, from the candidate's files",
              not cand.get("error") and rel(CANDIDATE) in rel(cand.get("action_file", "")).replace("\\", "/") and len(codes) == len(WINDOW_CODES),
              str(cand.get("error") or cand.get("action_file")))
        check("(7)", "after a route run the push is offered; the press asks once, greys the button and starts the push",
              bool(codes) and all(entry.get("offered") and entry.get("asked") == 1 and entry.get("a_push_runs")
                                  and not entry.get("while_the_push_runs") for entry in codes.values()))
        check("(7)", "after a push that ended with 5, 3, 2, 4 (and a code without a meaning) the button is live again",
              bool(codes) and all(codes[str(code)].get("after") and codes[str(code)].get("exit_code") == code and codes[str(code)].get("push_job_cleared")
                                  for code in WINDOW_CODES if code != 0), str({code: entry.get("after") for code, entry in codes.items()}))
        check("(7)", "after a push that went through (0) the button stays grey", bool(codes) and codes["0"].get("after") is False
              and codes["0"].get("exit_code") == 0)
        five = (codes.get("5") or {}).get("text", "")
        check("(7)", "the window shows the push's sentence and the launcher's line for 5, no bare 'ended with exit code 5'",
              WINDOW_SAID["5"] in five and "(" + cand.get("push_meaning", {}).get("5", "?") + ")" in five and "ended with exit code" not in five,
              five[:200])
        check("(7)", "no window and no box was shown (IsShown of the window and of every top-level window)",
              bool(codes) and not any(entry.get("shown") or entry.get("windows_shown") for entry in codes.values())
              and not any(entry.get("shown") or entry.get("windows_shown") for entry in (tree.get("codes") or {}).values()))
        tree_codes = tree.get("codes") or {}
        check("(7)", "on the tree's action.py and launcher.py the button stays grey after every code (my own red side)",
              bool(tree_codes) and not any(entry.get("after") for entry in tree_codes.values()) and not tree.get("error")
              and "ended with exit code 5" in (tree_codes.get("5") or {}).get("text", ""),
              str({code: entry.get("after") for code, entry in tree_codes.items()}) + " " + str(tree.get("error") or ""))
    else:
        check("(7)", "the window was measured", False, "window.json is not there")
    out["ok"] = all(entry["ok"] for entry in checks if entry["counts"])
    out["not_ok"] = [entry for entry in checks if not entry["ok"] and entry["counts"]]
    out["observations"] = [entry for entry in checks if not entry["ok"] and not entry["counts"]]
    write(DATA / "compare.json", out)
    print(f"{stamp()} compare: {len([entry for entry in checks if entry['counts']])} checks of B-602's accept, "
          f"{len(out['not_ok'])} NOT as asked; beside the accept: {len(out['observations'])} observations", flush=True)
    for entry in out["not_ok"]:
        print(f"   NOT OK {entry['point']} {entry['what']}: {entry['detail'][:400]}", flush=True)
    for entry in out["observations"]:
        print(f"   OBSERVED (beside the accept) {entry['point']} {entry['what']}: {entry['detail'][:400]}", flush=True)
    return out


def everything(boards: List[str]) -> int:
    WORK.mkdir(parents=True, exist_ok=True)
    DATA.mkdir(parents=True, exist_ok=True)
    before = {"candidate": six_hashes(CANDIDATE), "tree": six_hashes(BASE)}
    print(f"{stamp()} the candidate {rel(CANDIDATE)}: {before['candidate']}", flush=True)
    for board_name in boards:
        if not (WORK / board_name / "out" / "run.json").is_file():
            made = route(board_name)
            if made.get("run_exit_code") not in (0, 1) or not made.get("result"):
                print(f"{stamp()} the route run of {board_name} gave no result: {made}", flush=True)
                return 2
        elif not (DATA / f"route_{board_name}.json").is_file():       # the run was made for an earlier candidate: its record
            earlier = sorted(DATA_BASE.glob(f"*/route_{board_name}.json"))
            if earlier:
                record = read(earlier[0])
                record["made_for"] = earlier[0].parent.name
                write(DATA / f"route_{board_name}.json", record)
    for side_name in ("tree", "candidate"):
        done = subprocess.run([str(VENV_PYTHON), "-B", "-u", str(Path(__file__).resolve()), "--candidate", str(CANDIDATE),
                               "--base", str(BASE), "--data", DATA.name, "side", side_name, *boards],
                              cwd=str(ROOT), env=clean_env(), capture_output=True, text=True, encoding="utf-8", errors="replace",
                              timeout=900, creationflags=NO_WINDOW)
        print((done.stdout or "").rstrip(), flush=True)
        if done.returncode != 0:
            print(f"{stamp()} side {side_name} ended with exit {done.returncode}: {(done.stderr or '')[-1500:]}", flush=True)
            return 2
    static()
    window(boards[0])
    result = compare(boards)
    after = {"candidate": six_hashes(CANDIDATE), "tree": six_hashes(BASE)}
    stood = after == before
    write(DATA / "files.json", {"before": before, "after": after, "stood_still": stood})
    print(f"{stamp()} the six files of both sides stood still: {stood}", flush=True)
    print(f"{stamp()} END OF THE MEASUREMENT: {'everything as asked' if result['ok'] and stood else 'NOT everything as asked'}", flush=True)
    return 0 if result["ok"] and stood else 1


# ------------------------------------------------------------------------------------------------------- the suites
PLANS = {
    # label, module, the module's ROOT, PCBX_HOME, test name patterns
    "candidate": (
        ("engine", "pcbx.tests.test_plugin_engine", "es", "es", ()),
        ("shell", "pcbx.tests.test_plugin_shell", "es", "es", ()),
        ("shell_copied_plugin", "pcbx.tests.test_plugin_shell", "es", "none",
         ("test_a_copied_plugin_finds_es_through_its_note_or_the_environment",)),
        ("shell_install_prints", "pcbx.tests.test_plugin_shell", "copy", "none", ("test_it_prints_the_commands",)),
    ),
    "red": (
        ("engine", "pcbx.tests.test_plugin_engine", "es", "es", ()),
        ("shell", "pcbx.tests.test_plugin_shell", "es", "es", ()),
    ),
    "red8": (
        ("engine", "pcbx.tests.test_plugin_engine", "es", "es", ()),
    ),
    "redtree": (
        ("shell", "pcbx.tests.test_plugin_shell", "es", "es", ()),
    ),
}
WINDOW_FILES = ("pcbx/plugin/pcbx_kicad/action.py", "pcbx/plugin/pcbx_kicad/launcher.py")


def test_names(path: Path) -> List[str]:
    parsed = ast.parse(path.read_text(encoding="utf-8"))
    return sorted(f"{node.name}.{item.name}" for node in parsed.body if isinstance(node, ast.ClassDef)
                  for item in node.body if isinstance(item, ast.FunctionDef) and item.name.startswith("test"))


def red_copy() -> dict:
    """MY red copy: the candidate's pcbx/ (its two test files with it) over the TREE's push.py, action.py, launcher.py."""
    if RED.exists():
        shutil.rmtree(RED)
    shutil.copytree(CANDIDATE / "pcbx", RED / "pcbx", ignore=shutil.ignore_patterns("__pycache__", "_runs"))
    for board_name in ("synth_led_2layer", "synth_led_6layer"):          # the boards the candidate's tests read
        if (CANDIDATE / "bench" / "boards" / board_name).is_dir():
            shutil.copytree(CANDIDATE / "bench" / "boards" / board_name, RED / "bench" / "boards" / board_name)
    for name in RED_FILES:
        shutil.copyfile(BASE / name, RED / name)
    files = [path.relative_to(RED).as_posix() for path in sorted((RED / "pcbx").rglob("*")) if path.is_file()]
    unlike_candidate = sorted(name for name in files if sha(RED / name) != sha(CANDIDATE / name))
    out = {"made": time.strftime("%Y-%m-%dT%H:%M:%S"), "folder": rel(RED), "files": len(files),
           "unlike_the_candidate": unlike_candidate,
           "the_trees": {name: [sha(RED / name)[:12], sha(BASE / name)[:12]] for name in RED_FILES},
           "the_candidates_tests": {name: [sha(RED / name)[:12], sha(CANDIDATE / name)[:12]] for name in SIX if "/tests/" in name},
           "as_meant": unlike_candidate == sorted(RED_FILES) and all(sha(RED / name) == sha(BASE / name) for name in RED_FILES)}
    write(DATA / "red_copy.json", out)
    print(f"{stamp()} my red copy {out['folder']}: {out['files']} files of pcbx/, unlike the candidate: {unlike_candidate}; "
          f"as meant: {out['as_meant']}", flush=True)
    return out


def red8_copy() -> dict:
    """MY second red copy, for accept point (8): the candidate's pcbx/ over the push.py of the candidate BEFORE point (8)
    (tmp/builder-c/engine_b602b, 092129fd5c29) - there only the new test of point (8) may fail."""
    if RED8.exists():
        shutil.rmtree(RED8)
    shutil.copytree(CANDIDATE / "pcbx", RED8 / "pcbx", ignore=shutil.ignore_patterns("__pycache__", "_runs"))
    for board_name in ("synth_led_2layer", "synth_led_6layer"):          # the boards the candidate's tests read
        if (CANDIDATE / "bench" / "boards" / board_name).is_dir():
            shutil.copytree(CANDIDATE / "bench" / "boards" / board_name, RED8 / "bench" / "boards" / board_name)
    shutil.copyfile(BEFORE_8 / "pcbx/plugin/push.py", RED8 / "pcbx/plugin/push.py")
    files = [path.relative_to(RED8).as_posix() for path in sorted((RED8 / "pcbx").rglob("*")) if path.is_file()]
    unlike_candidate = sorted(name for name in files if sha(RED8 / name) != sha(CANDIDATE / name))
    out = {"made": time.strftime("%Y-%m-%dT%H:%M:%S"), "folder": rel(RED8), "files": len(files),
           "unlike_the_candidate": unlike_candidate, "push_py": sha(RED8 / "pcbx/plugin/push.py")[:12],
           "push_py_of": rel(BEFORE_8), "as_meant": unlike_candidate == ["pcbx/plugin/push.py"]}
    write(DATA / "red8_copy.json", out)
    print(f"{stamp()} my second red copy {out['folder']}: push.py {out['push_py']} of {out['push_py_of']}; unlike the candidate: "
          f"{unlike_candidate}; as meant: {out['as_meant']}", flush=True)
    return out


def red_tree_copy() -> dict:
    """MY third red copy, for a task that changes the window AFTER B-602 (B-603): the candidate's pcbx/ over the TREE's
    action.py and launcher.py as they stand today - there only the tests that are new against the tree may fail."""
    if RED_TREE.exists():
        shutil.rmtree(RED_TREE)
    shutil.copytree(CANDIDATE / "pcbx", RED_TREE / "pcbx", ignore=shutil.ignore_patterns("__pycache__", "_runs"))
    for board_name in ("synth_led_2layer", "synth_led_6layer"):
        if (CANDIDATE / "bench" / "boards" / board_name).is_dir():
            shutil.copytree(CANDIDATE / "bench" / "boards" / board_name, RED_TREE / "bench" / "boards" / board_name)
    for name in WINDOW_FILES:
        shutil.copyfile(ROOT / name, RED_TREE / name)
    files = [path.relative_to(RED_TREE).as_posix() for path in sorted((RED_TREE / "pcbx").rglob("*")) if path.is_file()]
    unlike_candidate = sorted(name for name in files if sha(RED_TREE / name) != sha(CANDIDATE / name))
    out = {"made": time.strftime("%Y-%m-%dT%H:%M:%S"), "folder": rel(RED_TREE), "files": len(files),
           "unlike_the_candidate": unlike_candidate, "the_trees": {name: sha(ROOT / name)[:12] for name in WINDOW_FILES},
           "as_meant": bool(unlike_candidate) and set(unlike_candidate) <= set(WINDOW_FILES)}
    write(DATA / "red_tree_copy.json", out)
    print(f"{stamp()} my third red copy {out['folder']}: the tree's {out['the_trees']}; unlike the candidate: {unlike_candidate}; "
          f"as meant: {out['as_meant']}", flush=True)
    return out


def one_suite(copy: str, module_name: str, root_mode: str, home_mode: str, label: str, patterns: List[str]) -> int:
    """In a process of its own: one test module of a copy, the copy's pcbx first on the path. The module's ROOT is set
    to ES where the test needs the Python environment and the scratch folder of ES (a plain copy has none); its own
    plugin, package and fixtures stay the copy's (they were named when the module was imported)."""
    folder = Path(copy).resolve()
    sys.path[:] = [str(folder)] + [entry for entry in sys.path if entry and Path(entry).resolve() not in (ROOT.resolve(), folder)]
    if home_mode == "es":
        os.environ["PCBX_HOME"] = str(ROOT)
    else:
        os.environ.pop("PCBX_HOME", None)
    import pcbx
    module = importlib.import_module(module_name)
    where = {"pcbx": rel(pcbx.__file__), "test_file": rel(module.__file__)}
    if folder not in Path(pcbx.__file__).resolve().parents or folder not in Path(module.__file__).resolve().parents:
        print("SUITE " + json.dumps({"problem": "not the copy's code", **where}), flush=True)
        return 2
    if root_mode == "es":
        module.ROOT = ROOT
    if hasattr(module, "OUT"):
        module.OUT = SCRATCH / "tests_out" / label
    redirected = {}
    for name, value in list(vars(module).items()):               # a benchmark board the plain copy does not hold: the tree's
        if isinstance(value, Path) and name not in ("ROOT", "OUT") and folder in value.parents and not value.exists():
            elsewhere = ROOT / value.relative_to(folder)
            if elsewhere.exists():
                setattr(module, name, elsewhere)
                redirected[name] = rel(elsewhere)
    loader = unittest.TestLoader()
    if patterns:
        loader.testNamePatterns = [f"*{pattern}*" for pattern in patterns]
    result = unittest.TextTestRunner(stream=sys.stdout, verbosity=2).run(loader.loadTestsFromModule(module))

    def last(text: str) -> str:
        lines = [line for line in str(text).strip().splitlines() if line.strip()]
        return lines[-1][:300] if lines else ""

    def named(test) -> List[str]:
        """'Class.test_name' and, for a sub-test, what it is called."""
        whole = test.id().split(".", 3)[-1] if hasattr(test, "id") else str(test)
        name, _space, part = whole.partition(" ")
        return [name, part]

    summary = {"ran": result.testsRun, "ok": result.wasSuccessful(),
               "failures": [named(test) + [last(text)] for test, text in result.failures],
               "errors": [named(test) + [last(text)] for test, text in result.errors],
               "skipped": [named(test) + [str(reason)[:200]] for test, reason in result.skipped],
               "module_paths": {name: rel(getattr(module, name)) for name in ("ROOT", "PLUGIN", "PACKAGE", "BOARD", "BOARD6", "OUT",
                                                                              "FIXTURE", "ENGINE_ROOT") if hasattr(module, name)},
               "taken_from_the_tree_because_the_copy_does_not_hold_it": redirected,
               **where}
    print("SUITE " + json.dumps(summary), flush=True)
    return 0 if result.wasSuccessful() else 1


def suites(which: str) -> int:
    DATA.mkdir(parents=True, exist_ok=True)
    WORK.mkdir(parents=True, exist_ok=True)
    copy = CANDIDATE
    if which == "red":
        if not red_copy()["as_meant"]:
            return 2
        copy = RED
    if which == "red8":
        if not red8_copy()["as_meant"]:
            return 2
        copy = RED8
    if which == "redtree":
        if not red_tree_copy()["as_meant"]:
            return 2
        copy = RED_TREE
    before = six_hashes(copy)
    out = {"made": time.strftime("%Y-%m-%dT%H:%M:%S"), "which": which, "copy": rel(copy), "files": before, "suites": {},
           "new_tests_of_b602": {name: sorted(set(test_names(CANDIDATE / name)) - set(test_names(BASE / name)))
                                 for name in SIX if "/tests/" in name},
           "tests_of_the_tree": {name: len(test_names(BASE / name)) for name in SIX if "/tests/" in name},
           "base": rel(BASE) or "."}
    for label, module_name, root_mode, home_mode, patterns in PLANS[which]:
        print(f"{stamp()} --- {which}: {module_name} ({label}; the module's ROOT: {root_mode}; PCBX_HOME: {home_mode}"
              + (f"; only {', '.join(patterns)}" if patterns else "") + ")", flush=True)
        started = time.time()
        done = subprocess.run([str(VENV_PYTHON), "-B", "-u", str(Path(__file__).resolve()), "--candidate", str(CANDIDATE),
                               "--base", str(BASE), "--data", DATA.name,
                               "one_suite", str(copy), module_name, root_mode, home_mode, f"{which}_{label}", *patterns],
                              cwd=str(ROOT), env=clean_env(),
                              capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=1500,
                              creationflags=NO_WINDOW)
        text = (done.stdout or "") + (done.stderr or "")
        (DATA / f"tests_{which}_{label}.txt").write_text(text, encoding="utf-8", newline="\n")
        line = next((entry for entry in reversed(text.splitlines()) if entry.startswith("SUITE ")), None)
        entry = json.loads(line[6:]) if line else {"problem": text[-800:]}
        entry.update({"exit": done.returncode, "seconds": round(time.time() - started, 1), "module": module_name,
                      "root_mode": root_mode, "home_mode": home_mode, "patterns": list(patterns)})
        out["suites"][label] = entry
        write(DATA / f"suites_{which}.json", out)
        print(f"{stamp()} {which} {label}: exit {entry['exit']}, ran {entry.get('ran')}, failures "
              f"{sorted({found[0] for found in entry.get('failures', [])})}, errors {sorted({found[0] for found in entry.get('errors', [])})}, "
              f"skipped {len(entry.get('skipped', []))}, {entry['seconds']} s", flush=True)
    out["files_after"] = six_hashes(copy)
    out["stood_still"] = out["files_after"] == before
    write(DATA / f"suites_{which}.json", out)
    print(f"{stamp()} written: {rel(DATA / f'suites_{which}.json')}; the copy's six files stood still: {out['stood_still']}", flush=True)
    return 0


# ------------------------------------------------------------------------------------------------------- B-600 again
def b600() -> int:
    """bench/verify/b600_plugin.py's measurement (its instrument of 2026-12-01, unchanged) on the CANDIDATE's plugin:
    scratch and data of its own; PCBX_HOME names ES, because a plain copy has no Python environment (the plugin under
    test is the copy's, the engine it starts is the tree's)."""
    if str(HERE) not in sys.path:
        sys.path.insert(0, str(HERE))
    import b600_plugin as look
    if sha(CANDIDATE / "pcbx/plugin/install.py") != sha(ROOT / "pcbx/plugin/install.py"):
        print("the candidate's install.py is not the tree's: the audit of the install script would run the tree's file", flush=True)
        return 2
    os.environ["PCBX_HOME"] = str(ROOT)
    os.environ["KICAD_API_SOCKET"] = NOWHERE
    look.PLUGIN = CANDIDATE / "pcbx" / "plugin"
    look.SCRATCH = SCRATCH / "b600_scratch"
    look.DATA = DATA / "b600"
    before = {name: sha(path)[:12] for name, path in ((path.relative_to(CANDIDATE).as_posix(), path)
                                                     for path in sorted((CANDIDATE / "pcbx" / "plugin").rglob("*"))
                                                     if path.is_file() and "__pycache__" not in path.parts)}
    print(f"{stamp()} b600_plugin.py measure on {rel(look.PLUGIN)} (scratch {rel(look.SCRATCH)}, data {rel(look.DATA)})", flush=True)
    code = look.measure()
    after = {name: sha(CANDIDATE / name)[:12] for name in before}
    data = read(look.DATA / "data.json")
    data["measured_on"] = {"plugin": rel(look.PLUGIN), "files": before, "stood_still": after == before,
                           "instrument": sha(HERE / "b600_plugin.py")[:12],
                           "install_py_is_the_trees": True}
    write(look.DATA / "data.json", data)
    print(f"{stamp()} written: {rel(look.DATA / 'data.json')} (the line above names the instrument's usual place; it was not "
          f"written there); the plugin's files stood still: {after == before}", flush=True)
    return code


# ------------------------------------------------------------------------------------------------------- the second job
MODE_TESTS = ("TestLauncher.test_a_copied_plugin_finds_es_through_its_note_or_the_environment", "TestInstall.test_it_prints_the_commands")
WINDOW_TEST = "TestInKiCad.test_the_push_button_is_live_again_after_a_push_that_did_not_go_through"


GREEN_ON_BOTH = ("TestLauncher.test_a_run_that_ends_by_itself_reads_as_before",)     # B-603's accept (2): green on the tree's files too


def added_lines(old_file: Path, new_file: Path) -> set:
    """The line numbers of `new_file` (counted from 1) that `old_file` does not hold: inserted or replaced lines."""
    old = Path(old_file).read_text(encoding="utf-8").splitlines() if Path(old_file).is_file() else []
    new = Path(new_file).read_text(encoding="utf-8").splitlines()
    added: set = set()
    for tag, _i1, _i2, j1, j2 in difflib.SequenceMatcher(None, old, new, autojunk=False).get_opcodes():
        if tag in ("insert", "replace"):
            added.update(range(j1 + 1, j2 + 1))
    return added


def failing_lines(text_file: Path, test_file_name: str) -> dict:
    """From the kept output of a test run: 'Class.test_name' -> the line of the test file at which it failed (the last
    line of the traceback that lies in the test's own function)."""
    out: dict = {}
    if not Path(text_file).is_file():
        return out
    for block in re.split(r"\n={60,}\n", Path(text_file).read_text(encoding="utf-8", errors="replace")):
        head = re.match(r"\s*(?:FAIL|ERROR): (\w+) \(([\w.]+)\)", block)
        if not head:
            continue
        name = ".".join(head.group(2).split(".")[-2:])
        found = re.findall(r'File "[^"]*' + re.escape(test_file_name) + r'", line (\d+), in ' + re.escape(head.group(1)) + r"\b", block)
        if found:
            out[name] = int(found[-1])
    return out


def readme_not_held(readme_file: Path) -> dict:
    """The README's list of what its tests do not hold: the bullets under the heading '**Not tested' (the tree's wording
    until B-603) or '**Not held by the tests' (B-603's wording)."""
    lines = Path(readme_file).read_text(encoding="utf-8").splitlines()
    start = next((index for index, line in enumerate(lines) if line.startswith(("**Not tested", "**Not held by the tests"))), None)
    items: List[str] = []
    for line in (lines[start + 1:] if start is not None else []):
        if line.startswith(("#", "**")):
            break
        if line.startswith("- "):
            items.append(line[2:].strip())
        elif line.startswith("  ") and items:
            items[-1] += " " + line.strip()
    return {"heading": lines[start] if start is not None else None, "items": items}


def judge_second() -> dict:
    """The builder's two test modules on the candidate and on my red copy, and B-600's look on the candidate's plugin."""
    checks: List[dict] = []

    def check(point: str, what: str, ok, detail: str = "") -> None:
        checks.append({"point": point, "what": what, "ok": bool(ok), "detail": str(detail)[:700], "counts": True})

    def not_green(entry: dict) -> List[str]:
        return sorted({found[0] for found in (entry.get("failures") or []) + (entry.get("errors") or [])})

    cand, red = read(DATA / "suites_candidate.json"), read(DATA / "suites_red.json")
    engine_file, shell_file = "pcbx/tests/test_plugin_engine.py", "pcbx/tests/test_plugin_shell.py"
    new_engine, new_shell = set(cand["new_tests_of_b602"][engine_file]), set(cand["new_tests_of_b602"][shell_file])
    all_engine, all_shell = test_names(CANDIDATE / engine_file), test_names(CANDIDATE / shell_file)
    engine, shell = cand["suites"]["engine"], cand["suites"]["shell"]
    check("(3)", f"test_plugin_engine.py on the candidate: all {len(all_engine)} tests green, none skipped ({len(new_engine)} are new with B-602)",
          engine.get("ok") and engine.get("ran") == len(all_engine) and not engine.get("skipped"),
          f"ran {engine.get('ran')}, not green {not_green(engine)}, skipped {engine.get('skipped')}, {engine.get('problem', '')}")
    check("(3)", f"test_plugin_shell.py on the candidate, the module's ROOT = ES and PCBX_HOME = ES: {len(all_shell)} tests run, "
                 f"green but the two a plain copy cannot pass in that mode",
          shell.get("ran") == len(all_shell) and not_green(shell) == sorted(MODE_TESTS) and not shell.get("skipped"),
          f"ran {shell.get('ran')}, not green {not_green(shell)}, skipped {shell.get('skipped')}, {shell.get('problem', '')}")
    for label, name in (("shell_copied_plugin", MODE_TESTS[0]), ("shell_install_prints", MODE_TESTS[1])):
        entry = cand["suites"][label]
        check("(3)", f"{name} on the candidate in the mode it needs (the module's ROOT: {entry.get('root_mode')}, PCBX_HOME: "
                     f"{entry.get('home_mode')}): green", entry.get("ok") and entry.get("ran") == 1,
              f"ran {entry.get('ran')}, not green {not_green(entry)}")
    check("(3)", "the candidate's test files ran from the candidate, on the candidate's pcbx",
          all(rel(CANDIDATE) in str(entry.get("test_file", "")) and rel(CANDIDATE) in str(entry.get("pcbx", ""))
              for entry in cand["suites"].values()) and cand.get("stood_still"),
          str({label: entry.get("test_file") for label, entry in cand["suites"].items()}))
    red_engine, red_shell = red["suites"]["engine"], red["suites"]["shell"]
    failed = set(not_green(red_engine))
    check("(3)", f"RED on the tree's push.py: of the {len(new_engine)} new tests of test_plugin_engine.py {len(failed & new_engine)} "
                 f"fail on my red copy; no test the tree has fails",
          len(failed) >= 8 and failed <= new_engine and red_engine.get("ran") == len(all_engine),
          f"failed: {sorted(failed)}; new tests that pass there: {sorted(new_engine - failed)}")
    failed_shell = set(not_green(red_shell))
    # a test the older state has by NAME may fail on a red copy only at a line that was ADDED to it since (an old test
    # that was given new asserts): its failing line is read from the kept output of the run
    lines_red = failing_lines(DATA / "tests_red_shell.txt", "test_plugin_shell.py")
    added_since_base = added_lines(BASE / shell_file, CANDIDATE / shell_file)
    old_named = sorted(failed_shell - set(MODE_TESTS) - new_shell)
    old_at_new_lines = {name: lines_red.get(name) for name in old_named}
    check("(7)", "RED on the action.py and launcher.py of before B-602: the window test fails on my red copy, and beside the two "
                 "tests of the mode no test that is not new - or it fails at a line added to it since",
          WINDOW_TEST in failed_shell and WINDOW_TEST in new_shell
          and all(line in added_since_base for line in old_at_new_lines.values()),
          f"failed: {sorted(failed_shell)}; new against the state before B-602: {sorted(new_shell)}; tests that state has by "
          f"name, with the line they fail at (an added line: {[line in added_since_base for line in old_at_new_lines.values()]}): "
          f"{old_at_new_lines}")
    if (DATA / "suites_redtree.json").is_file():
        red_tree = read(DATA / "suites_redtree.json")
        new_now = set(test_names(CANDIDATE / shell_file)) - set(test_names(ROOT / shell_file))
        failed_now = set(not_green(red_tree["suites"]["shell"])) - set(MODE_TESTS)
        lines_tree = failing_lines(DATA / "tests_redtree_shell.txt", "test_plugin_shell.py")
        added_since_tree = added_lines(ROOT / shell_file, CANDIDATE / shell_file)
        old_failing = {name: lines_tree.get(name) for name in sorted(failed_now - new_now)}
        green_there = sorted(new_now - failed_now)
        check("the tree", f"RED on the tree's action.py and launcher.py as they stand today ({red_tree.get('files', {}).get(WINDOW_FILES[0])}, "
                          f"{red_tree.get('files', {}).get(WINDOW_FILES[1])}): of the candidate's shell tests ONLY those fail that are "
                          f"new against the tree, or that fail at a line added against the tree; a window test (KiCad's Python) "
                          f"and a launcher test are among them",
              bool(new_now) and all(line in added_since_tree for line in old_failing.values())
              and any(name.startswith("TestInKiCad.") for name in failed_now & new_now)
              and any(name.startswith("TestLauncher.") for name in failed_now & new_now),
              f"new against the tree: {sorted(new_now)}; failed: {sorted(failed_now)}; of them the tree has by name, with the line "
              f"they fail at (an added line: {[line in added_since_tree for line in old_failing.values()]}): {old_failing}")
        check("the tree", "the new tests that are GREEN on the tree's two files are those of runs that end by themselves "
                          "(they read as today on both sides), no other",
              set(green_there) <= set(GREEN_ON_BOTH), f"green on the tree's two files: {green_there}")
    copy = read(DATA / "red_copy.json")
    check("(3)", "my red copy is the candidate with the tree's push.py, action.py and launcher.py, nothing else unlike", copy.get("as_meant"),
          str(copy.get("unlike_the_candidate")))
    if (DATA / "suites_red8.json").is_file():
        red8 = read(DATA / "suites_red8.json")
        point8 = set(test_names(CANDIDATE / engine_file)) - set(test_names(BEFORE_8 / engine_file))
        failed8 = set(not_green(red8["suites"]["engine"]))
        check("(8)", f"the candidate's engine tests over push.py {red8.get('files', {}).get('pcbx/plugin/push.py')} (the candidate "
                     f"before point (8)): ONLY the new test(s) of point (8) fail", bool(point8) and failed8 == point8
              and red8["suites"]["engine"].get("ran") == len(all_engine),
              f"new with point (8): {sorted(point8)}; failed: {sorted(failed8)}")
        check("(8)", "the new test(s) of point (8) fail on the tree's push.py too (my red copy)", bool(point8) and point8 <= failed,
              f"{sorted(point8 & failed)}")
    # ---- B-600 again, on the candidate's plugin
    data = read(DATA / "b600" / "data.json")
    load, install, sources, no_file = data["load"], data["install"], data["sources"], data.get("no_file") or {}
    check("B-600", "the candidate's plugin loads in KiCad 9's Python without an error and registers its action",
          not load.get("error") and load.get("is_action_plugin") and "PcbxAction" in (load.get("registered_with_kicad") or [])
          and rel(CANDIDATE) in rel(load.get("module_file", "")) and load.get("toolbar_button") and load.get("icon_exists"),
          f"{load.get('kicad')} / Python {load.get('python')}; {load.get('module_file')}; error {load.get('error')}")
    check("B-600", "the launcher uses neither wx nor pcbnew; the package pcbx is not imported into KiCad's Python",
          load.get("launcher_imports") == [] and load.get("pcbx_package_in_this_python") == [])
    for command, wanted_exit in (("rules", 0), ("check", 1)):
        run = data["runs"].get(command) or {}
        started, job, opened = run.get("started") or [], run.get("job") or {}, run.get("open_board") or {}
        first = started[0] if started else {}
        check("B-600", f"{command}: the button's own code path starts exactly ONE process - the Python of ES/.venv with -m pcbx "
                       f"{command} on the saved board, a process of its own",
              not run.get("error") and len(started) == 1 and Path(first.get("args", ["?"])[0]) == VENV_PYTHON
              and first.get("args", [])[1:4] == ["-m", "pcbx", command] and first.get("pid") != run.get("own_pid")
              and first.get("env_without_kicads_python") and job.get("exit_code") == wanted_exit,
              f"error {run.get('error')}; {len(started)} started; {first.get('args', [])[:4]}; exit {job.get('exit_code')}")
        check("B-600", f"{command}: the open board is never edited - only GetFileName is called on it, KiCad saves it the same "
                       f"before and after, the project's files are unchanged, only pcbx_out is new",
              run.get("board_calls") == ["GetFileName"] and opened.get("saved_before_sha256") and
              opened.get("saved_before_sha256") == opened.get("saved_after_sha256") and
              opened.get("counts_before") == opened.get("counts_after") and run.get("project_changes") == [] and
              run.get("board_sha256_before") == run.get("board_sha256_after") and run.get("new_beside_the_board") == ["pcbx_out"]
              and run.get("pcbx_package_in_this_python") == [] and (run.get("window") or {}).get("shown") is False,
              f"calls {run.get('board_calls')}; changes {run.get('project_changes')}; new {run.get('new_beside_the_board')}; "
              f"window {run.get('window')}")
    check("B-600", "a board without a usable file: a message, no process", bool(no_file) and all(
        entry.get("processes_started") == 0 and entry.get("messages") and not entry.get("error") for entry in no_file.values()), str(no_file)[:300])
    events = install.get("audit_events")
    check("B-600", "the install script only prints: under an audit hook it writes nothing; it starts `kicad-cli version` only, and "
                   "nothing at all with --kicad 9.0",
          install.get("exit_code") == 0 and events is not None and all(event[0] == "subprocess.Popen" and "kicad-cli" in event[1]
                                                                       and event[1].rstrip().endswith("version") for event in events)
          and data.get("install_with_series_given", {}).get("audit_events") == [] and not install.get("plugin_folder_changed")
          and install.get("stand_in_profile_entries_after") == [] and install.get("says_nothing_was_run") and install.get("names_mklink"),
          f"events {events}; with the series given {data.get('install_with_series_given')}")
    check("B-600", "the package KiCad loads takes of pcbnew only ActionPlugin and GetBoard, calls only GetFileName on the board, "
                   "never keeps the board, imports no kipy and no pcbx",
          sources.get("pcbnew_names") == ["ActionPlugin", "GetBoard"] and sources.get("on_the_board") == ["GetFileName"]
          and sources.get("board_kept_in_a_name") == [] and sources.get("other_api_modules") == [], str({key: sources.get(key) for key in
                                                                                                         ("pcbnew_names", "on_the_board", "other_api_modules")}))
    readme = readme_not_held(CANDIDATE / "pcbx/plugin/README.md")
    stated = " | ".join(readme["items"])
    check("B-600", "what could not be tested without the KiCad window is stated in the README: the windows as a person sees "
                   "them, and that KiCad shows the button in its toolbar",
          bool(readme["heading"]) and len(readme["items"]) >= 4 and "the windows as a person sees them" in stated
          and "toolbar" in stated,
          f"{readme['heading']}: {len(readme['items'])} items")
    check("B-600", "the plugin's files stood still while they were measured", (data.get("measured_on") or {}).get("stood_still"))
    out = {"made": time.strftime("%Y-%m-%dT%H:%M:%S"), "checks": checks, "ok": all(entry["ok"] for entry in checks),
           "not_ok": [entry for entry in checks if not entry["ok"]]}
    write(DATA / "second.json", out)
    print(f"{stamp()} the second job: {len(checks)} checks, {len(out['not_ok'])} NOT as asked", flush=True)
    for entry in out["not_ok"]:
        print(f"   NOT OK {entry['point']} {entry['what']}: {entry['detail'][:500]}", flush=True)
    return out


def second() -> int:
    """The builder's tests on the candidate, on my red copy, then B-600's look; exit 0 when everything is as asked."""
    steps = [lambda: suites("candidate"), lambda: suites("red")]
    if sha(CANDIDATE / "pcbx/plugin/push.py") != sha(BEFORE_8 / "pcbx/plugin/push.py"):      # the candidate holds point (8)
        steps.append(lambda: suites("red8"))
    if any(sha(CANDIDATE / name) != sha(ROOT / name) for name in WINDOW_FILES) and BASE.resolve() != ROOT.resolve():
        steps.append(lambda: suites("redtree"))               # a change of the window after B-602: red on the tree as it stands
    for step in steps + [b600]:
        code = step()
        if code not in (0, 1):
            print(f"{stamp()} a step of the second job ended with {code}: my instrument failed", flush=True)
            return 2
    result = judge_second()
    print(f"{stamp()} END OF THE SECOND JOB: {'everything as asked' if result['ok'] else 'NOT everything as asked'}", flush=True)
    return 0 if result["ok"] else 1


# ------------------------------------------------------------------------------------------------------- after the move
def tree_suites() -> int:
    """AFTER THE MOVE: the tree's six files are the stamped bytes of the candidate, and the plugin's two test modules run
    in the TREE itself, each as ONE run (`python -m unittest -v <module>`, cwd = ES, no PCBX_HOME) - the thirteen shell
    tests as one run are possible only there."""
    # the record of B-602's own move (engine_b602c) keeps its folder; a later move writes beside it, by its copy's name
    folder = DATA_BASE / ("tree_after_move" if CANDIDATE.name == "engine_b602c" else f"tree_after_move_{CANDIDATE.name}")
    folder.mkdir(parents=True, exist_ok=True)
    same = {name: [sha(ROOT / name)[:12], sha(CANDIDATE / name)[:12]] for name in SIX}
    moved = all(first == second for first, second in same.values())
    record = {"made": time.strftime("%Y-%m-%dT%H:%M:%S"), "candidate": rel(CANDIDATE), "files_tree_and_candidate": same,
              "the_tree_holds_the_candidates_bytes": moved, "suites": {}}
    print(f"{stamp()} the tree's six files are the candidate's ({rel(CANDIDATE)}): {moved} {same}", flush=True)
    for module_name in ("pcbx.tests.test_plugin_shell", "pcbx.tests.test_plugin_engine"):
        started = time.time()
        done = subprocess.run([str(VENV_PYTHON), "-B", "-m", "unittest", "-v", module_name], cwd=str(ROOT), env=clean_env(),
                              capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=1500,
                              creationflags=NO_WINDOW)
        text = (done.stdout or "") + (done.stderr or "")
        short = module_name.rsplit(".", 1)[-1]
        (folder / f"tests_tree_{short}.txt").write_text(text, encoding="utf-8", newline="\n")
        ran = re.search(r"^Ran (\d+) tests? in ([0-9.]+)s", text, re.M)
        last = [line for line in text.strip().splitlines() if line.strip()][-1:] or [""]
        entry = {"exit": done.returncode, "ran": int(ran.group(1)) if ran else None, "last_line": last[0],
                 "tests_in_the_file": len(test_names(ROOT / "pcbx" / "tests" / f"{short}.py")),
                 "not_green": re.findall(r"^(?:FAIL|ERROR): (\w+) \(([\w.]+)\)", text, re.M)[:30],
                 "skipped": re.findall(r"^(\w+) \([\w.]+\).*? \.\.\. skipped (.*)$", text, re.M)[:10],
                 "seconds": round(time.time() - started, 1)}
        entry["ok"] = done.returncode == 0 and last[0].startswith("OK") and entry["ran"] == entry["tests_in_the_file"] \
            and not entry["skipped"] and "skipped" not in last[0]
        record["suites"][short] = entry
        write(folder / "suites_tree.json", record)
        print(f"{stamp()} the tree, {module_name} as ONE run: exit {entry['exit']}, ran {entry['ran']} of {entry['tests_in_the_file']}, "
              f"{entry['last_line']}, {entry['seconds']} s" + ("" if entry["ok"] else f"  NOT GREEN: {entry['not_green']} {entry['skipped']}"),
              flush=True)
    after = {name: sha(ROOT / name)[:12] for name in SIX}
    record["stood_still"] = after == {name: pair[0] for name, pair in same.items()}
    record["ok"] = moved and record["stood_still"] and all(entry["ok"] for entry in record["suites"].values())
    write(folder / "suites_tree.json", record)
    print(f"{stamp()} END OF THE TREE'S SUITES: {'everything as asked' if record['ok'] else 'NOT everything as asked'}", flush=True)
    return 0 if record["ok"] else 1


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--candidate", default=None)
    parser.add_argument("--base", default=None, help="a kept state of the tree as the side every comparison calls 'the tree'")
    parser.add_argument("--data", default=None, help="the name of the data and scratch folder (default: the candidate's folder name)")
    parser.add_argument("command")
    parser.add_argument("rest", nargs="*")
    parser.add_argument("--verdict", default="not decided")
    parser.add_argument("--summary", default="")
    args = parser.parse_args(argv)
    if args.candidate or args.data:
        named = args.candidate or str(CANDIDATE)
        set_candidate((ROOT / named) if not Path(named).is_absolute() else Path(named), args.data)
    if args.base == "before_b602":                             # the kept state of the tree before B-602, made here
        set_base(make_base() if args.command in ("all", "second", "make_base") else WORK / "base_before_b602")
    elif args.base:
        set_base((ROOT / args.base) if not Path(args.base).is_absolute() else Path(args.base))
    if args.command == "make_base":
        return 0
    # every process this instrument starts inherits it: the socket of KiCad's API is a pipe that does not exist
    os.environ["KICAD_API_SOCKET"] = NOWHERE
    os.environ["KICAD_API_TOKEN"] = ""
    if args.command == "all":
        return everything(args.rest)
    if args.command == "route":
        return 0 if route(args.rest[0]).get("result") else 1
    if args.command == "side":
        return side(args.rest[0], args.rest[1:])
    if args.command == "static":
        static()
        return 0
    if args.command == "window":
        window(args.rest[0])
        return 0
    if args.command == "compare":
        return 0 if compare(args.rest)["ok"] else 1
    if args.command == "suites":
        return suites(args.rest[0])
    if args.command == "one_suite":
        return one_suite(args.rest[0], args.rest[1], args.rest[2], args.rest[3], args.rest[4], args.rest[5:])
    if args.command == "b600":
        return b600()
    if args.command == "second":
        return second()
    if args.command == "tree_suites":
        return tree_suites()
    if args.command == "judge_second":
        return 0 if judge_second()["ok"] else 1
    if args.command == "report":
        import b602_report                                         # the evidence file's writer (bench/verify/b602_report.py)
        b602_report.m.set_candidate(CANDIDATE)                     # it imports this module by its name: that copy is told too
        return b602_report.report(args.verdict, args.summary)
    parser.error(f"unknown command {args.command}")
    return 2


if __name__ == "__main__":
    sys.exit(main())
