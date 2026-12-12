"""
pcbx.run - the run folder of one pcbx command (swarm/INTERFACES.md 5.6), and the only way a result gets out.

    run = Run.start("route", "x.kicad_pro", out=None, options={...})   # input checked, project COPIED to <out>/work
    ... the engine works on run.work (a Project) and reports through run ...
    run.candidate(board_path, new_items=..., moved_parts=..., classes=..., currents=...)
    run.connections(total, open_count, nets_open)
    result = run.finish()        # judge -> publish or refuse -> CSVs, run.json, report.md -> RunResult

What this module guarantees whatever the engine does (the hard rules judged on `process`):

  HR-OUT-01  the input project is never written: the out folder is never the project folder, the result is a COPY,
             and the hashes of the input files are compared again before the run reports.
  gate       a board reaches <out>/<stem>.kicad_pcb only through finish(), which asks the judge (pcbx.gate, the
             CHECKER's gate when it is there) first. A refused candidate goes to <out>/refused/ with REFUSED.md
             and exit code 3; no result board is written. A stage may ask the same judge earlier (run.judge) and
             take copper off a refused board; finish() takes that verdict over only for the very bytes it judged.
  HR-OUT-04  a run that ends with open connections has an open_nets.csv row with the blocker and two fixes for
             every open net - otherwise finish() fails (exit code 4: a bug of the engine, not a result).
             The count is KiCad's, taken from the judge - except where KiCad's report is cut at 499 items: then the
             count the stage made of the copper itself stands (ACCEPTANCE_NOTES N-018).

Exit codes (INTERFACES 3): 0 done, nothing open, gate passed; 1 done with open connections or failed checks;
2 the input cannot be used; 3 refused by the hard-rule gate; 4 internal error; 5 (`place`, `all`) the board has
no ONE closed outline on Edge.Cuts: nothing is placed, the run's record alone is written (task B-372).
"""
from __future__ import annotations

import csv
import hashlib
import itertools
import json
import os
import shutil
import time
import traceback
import weakref
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Callable, Dict, Iterable, List, Optional, Sequence

from . import ROOT, __version__, holdout, kicad
from .board import BoardError
from .project import Project, ProjectError
from .sexpr import SexprError

EXIT_OK, EXIT_OPEN, EXIT_INPUT, EXIT_REFUSED, EXIT_BUG = 0, 1, 2, 3, 4
EXIT_NO_OUTLINE = 5                     # `place` / `all` on a board without ONE closed outline on Edge.Cuts (task B-372)
NO_OUTLINE_SENTENCE = "draw a closed board outline on Edge.Cuts first"      # the owner's sentence, word for word (D-427)
EXIT_MEANING = {
    EXIT_OK: "done: nothing open, gate passed",
    EXIT_OPEN: "done with open connections or failed checks (see open_nets.csv / check.json)",
    EXIT_INPUT: "the input cannot be used",
    EXIT_REFUSED: "refused by the hard-rule gate: no result board (see REFUSED.md)",
    EXIT_BUG: "internal error",
    EXIT_NO_OUTLINE: "no closed board outline on Edge.Cuts: nothing was placed, no result board "
                     "(see `no_outline` in run.json)",
}

DEVIATION_COLUMNS = ("time", "stage", "net_or_part", "kind", "item", "other", "value", "limit", "reason",
                     "recovery_step")
DEVIATION_KINDS = ("neck", "nudge", "part_move", "part_rotate", "via_in_pad", "layer", "reference",
                   "rule_suggestion", "other")
OPEN_COLUMNS = ("net", "class", "gap_mm", "end_a", "end_b", "layer_a", "layer_b", "blocker_class", "blocker",
                "fix_1", "fix_1_cost", "fix_2", "fix_2_cost", "tries")
OUT_FOLDER_NAME = "pcbx_out"            # default: <project folder>/pcbx_out/<command>_<yyyymmdd_hhmmss>/
KICAD_LIST_LIMIT = 499                  # KiCad's DRC report lists no more unconnected items than this (ruling N-018)


class InputError(Exception):
    """The input cannot be used (exit code 2): one line for the user, no traceback."""


class RunError(RuntimeError):
    """A process rule was about to be bypassed, or the run folder is inconsistent: a bug of the engine (exit 4)."""


class NoOutline(Exception):
    """The board has no ONE closed outline on Edge.Cuts and the command places parts (exit code 5, task B-372).
    `found` is what `Board.outline_found()` said. Raised by `need_outline`, ended by `Run.stop_for_no_outline`."""

    def __init__(self, found: dict):
        super().__init__(f"{NO_OUTLINE_SENTENCE} - {found.get('detail', '')}")
        self.found = dict(found)


NO_OUTLINE = ("no_item", "not_closed", "no_area")      # what `Board.outline_found()` finds where there is NO closed outline
_RUNS = weakref.WeakSet()                               # the runs that stand: `need_outline` speaks through the one it is asked for
_MADE = itertools.count(1)                              # the order the runs were made in (`standing`)


def standing() -> Optional["Run"]:
    """The run this process works on: the one made LAST that has not ended (`finish`, `abort`, the stop for no
    outline), or None. One command makes one run (pcbx.cli); the tests make many, one after the other - a run that
    has ended, or that nobody holds any more, is never the answer, so nothing of one run is inherited by the next.
    Nothing is kept for this beside the runs themselves (task B-010: the router's grid reads the time limit of the
    run through it - pcbx.route.grid.run_limit)."""
    runs = [run for run in list(_RUNS) if not run._finished]
    return max(runs, key=lambda run: run._made) if runs else None


def need_outline(board) -> None:
    """The ONE place where a command that places parts asks for the board's outline (task B-372; called by
    pcbx.place.run before its first step): raises NoOutline where the board has NO closed outline on Edge.Cuts -
    nothing is drawn, no loop closes, or what closes holds no area.
    Several closed loops beside each other are NO stop (task B-376): such a board has its outline, the largest loop
    is the board as `Board.outline` has always read it, and the run whose working copy the board is says so in one
    line of its log.txt and report.md. Nothing is read but the Edge.Cuts lines of the board, nothing is changed.
    An outline that closes with what footprints draw on Edge.Cuts (task C-001, switch V2-OUTLINE-FP: "carried_by"
    in what `Board.outline_found()` says) is an outline: the same run names in one line the parts that carry it."""
    found = board.outline_found()
    if found.get("found") in NO_OUTLINE:
        raise NoOutline(found)
    several, carried = found.get("found") == "several_loops", bool(found.get("carried_by"))
    if (several or carried) and getattr(board, "path", None) is not None:
        asked_for = [run for run in list(_RUNS) if run.work is not None and Path(run.work.pcb_path) == Path(board.path)]
        if asked_for:
            run = max(asked_for, key=lambda run: run._t0)
            if several:
                run.say_several_loops(found)
            else:
                run.say_outline_carried(found)


class RunResult:
    """What a command returns: .exit_code, .out (the run folder), .run (the dict written to run.json)."""

    def __init__(self, exit_code: int, out: Path, run: dict):
        self.exit_code = exit_code
        self.out = Path(out)
        self.run = run

    def __repr__(self) -> str:
        return f"RunResult(exit_code={self.exit_code}, out={str(self.out)!r})"


# --------------------------------------------------------------------------------------------- small helpers
def now_iso() -> str:
    """Local time, ISO-8601 with offset (INTERFACES 11)."""
    return datetime.now().astimezone().isoformat(timespec="seconds")


def sha256_of(path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def rel_path(path, base) -> str:
    """A path as it is written into a file: relative to ES when inside ES, else relative to the file's folder
    `base`, else (another drive) absolute. Forward slashes."""
    path = Path(path).resolve()
    try:
        return path.relative_to(ROOT.resolve()).as_posix()
    except ValueError:
        pass
    try:
        return Path(os.path.relpath(path, Path(base).resolve())).as_posix()
    except ValueError:
        return path.as_posix()


def write_json(path, data) -> Path:
    """UTF-8, 1-blank indentation, keys in the order given (INTERFACES 5)."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=1, ensure_ascii=False, default=_json_default) + "\n", encoding="utf-8")
    return path


def _json_default(value):
    if isinstance(value, Path):
        return value.as_posix()
    if isinstance(value, (set, frozenset, tuple)):
        return sorted(value) if isinstance(value, (set, frozenset)) else list(value)
    if hasattr(value, "item"):                      # numpy scalars
        return value.item()
    raise TypeError(f"not JSON: {type(value).__name__}")


def write_csv(path, columns: Sequence[str], rows: Iterable[dict]) -> Path:
    """UTF-8, comma, header row (INTERFACES 5)."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(columns), lineterminator="\n", extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow({key: _cell(row.get(key, "")) for key in columns})
    return path


def _cell(value) -> str:
    if value is None:
        return ""
    if isinstance(value, float):
        return f"{value:.4f}".rstrip("0").rstrip(".")
    if isinstance(value, (list, tuple)):
        return " ".join(_cell(v) for v in value)
    return str(value)


def _open_by_net(gate_detail: Optional[dict]) -> Optional[Dict[str, int]]:
    """Unconnected items per net of the judged result, as KiCad counted them - None when the judge did not say."""
    drc = (gate_detail or {}).get("drc") or {}
    for holder in (drc.get("after"), drc):
        if isinstance(holder, dict) and isinstance(holder.get("unconnected_by_net"), dict):
            return {str(net): int(count) for net, count in holder["unconnected_by_net"].items() if count}
    return None


def _improvements() -> dict:
    """The switches of the improvement loop this process ran with (INTERFACES 5.6 and 10.1):
    {"kept": [...], "trying": [...], "used": [...]} - `used` are the switches the engine really asked for."""
    try:
        from . import improve
        state = improve.active()
        return {"kept": list(state.get("kept", [])), "trying": list(state.get("trying", [])),
                "used": list(improve.used())}
    except Exception as error:                      # a broken improvements.yaml must not hide the result of a run
        return {"kept": [], "trying": [], "used": [], "error": f"{type(error).__name__}: {error}"}


def _short_drc(drc: dict) -> dict:
    """The judge's DRC numbers without paths and per-net lists (those are in nets_open and open_nets.csv)."""
    def short(entry):
        return {key: entry[key] for key in ("errors", "errors_by_type", "warnings", "unconnected", "parity")
                if key in entry}
    if not isinstance(drc, dict):
        return {}
    if isinstance(drc.get("before"), dict) or isinstance(drc.get("after"), dict):
        return {key: short(drc[key]) for key in ("before", "after") if isinstance(drc.get(key), dict)}
    return short(drc)


def _project_files(project: Project) -> List[Path]:
    """The files of the input that belong to the project (board, project, rules, schematic sheets)."""
    files = [project.pcb_path]
    for path in (project.pro_path, project.dru_path):
        if path.is_file():
            files.append(path)
    for path in kicad._context_files(project.dir):
        if path.suffix.lower() == ".kicad_sch" and "_holdout" not in path.parts:
            files.append(path)
    user = user_file_of(project)
    if user.is_file():
        files.append(user)
    return files


def user_file_of(project: Project) -> Path:
    """<project folder>/<stem>.pcbx.yaml: what the owner tells pcbx about this board (currents, classes, layer plan)."""
    return project.dir / f"{project.name}.pcbx.yaml"


# --------------------------------------------------------------------------------------------- the run
class Run:
    """One pcbx command on one project. Made by `Run.start`; ended by `finish` (or `abort` after an exception)."""

    def __init__(self, command: str, project: Project, out: Path, options: Optional[dict] = None):
        self.command = command
        self.project = project                    # the INPUT: read only
        self.out = Path(out)
        self.options = dict(options or {})
        self.stem = project.name
        self.started = now_iso()
        self._t0 = time.time()
        self.work: Optional[Project] = None       # the working COPY in <out>/work
        self.input_sha256 = ""
        self._input_hashes: Dict[Path, str] = {}
        self.deviations: List[dict] = []
        self.open_nets: List[dict] = []
        self.facts: Dict[str, object] = {}
        self.times: Dict[str, float] = {}
        self.files: List[str] = []                # what this run wrote into <out> (relative), for a later clean-up
        self.report = None                        # pcbx.report.Report, set by start()
        self._candidate: Optional[dict] = None
        self._connections = {"total": None, "open": None, "nets_open": []}
        self._checks_failed = 0
        self._judged: Optional[dict] = None       # the last verdict of judge(): {"sha256", "arguments", "verdict"}
        self._verdicts: Dict[tuple, dict] = {}    # (sha256 of the judged bytes, the judge's arguments) -> verdict, every one of this run
        self._judged_in: Dict[str, str] = {}      # a scratch folder of the judge -> sha256 of the board judged in it LAST
        self.rows_for_open: Optional[Callable[[Sequence[str]], None]] = None   # set by a stage: write the rows of these nets
        self._finished = False
        self.verbose = bool(self.options.get("verbose"))
        self._made = next(_MADE)                  # the order the runs were made in (`standing`)
        _RUNS.add(self)

    # ------------------------------------------------------------------------------------- start
    @classmethod
    def start(cls, command: str, project_path, out=None, options: Optional[dict] = None,
              images: bool = True) -> "Run":
        """Check the input, make the run folder, copy the project into <out>/work. Raises InputError (exit 2)."""
        from . import report as report_module
        project_path = Path(project_path)
        if not project_path.exists():
            board_beside = project_path.with_suffix(".kicad_pcb")
            if project_path.suffix.lower() in (".kicad_pro", ".kicad_sch") and board_beside.is_file():
                project_path = board_beside               # a board without a project file is a project too
            else:
                raise InputError(f"no such file or folder: {project_path}")
        try:
            kicad.find()
        except kicad.KiCadError as error:
            raise InputError(str(error)) from error
        try:
            project = Project.open(project_path)
            board = project.board()
        except holdout.HoldoutError as error:
            raise InputError(str(error)) from error
        except (ProjectError, BoardError, SexprError, UnicodeDecodeError, OSError) as error:
            raise InputError(f"{project_path.name}: {error}") from error
        if not board.copper_layers:
            raise InputError(f"{project.pcb_path.name}: the board has no copper layer")
        out_path = cls._out_folder(command, project, out)
        run = cls(command, project, out_path, options)
        run._prepare_folder()
        for path in _project_files(project):
            run._input_hashes[path] = sha256_of(path)
        run.input_sha256 = run._input_hashes[project.pcb_path]
        try:
            run.work = project.copy_to(run.out / "work")
            user = user_file_of(project)                   # the stages read it beside the copy they work on
            if user.is_file():
                shutil.copyfile(user, user_file_of(run.work))
        except (ProjectError, OSError) as error:
            raise InputError(f"the project could not be copied to {run.out / 'work'}: {error}") from error
        run.report = report_module.Report()
        run.log(f"pcbx {__version__} {command}: {project.pcb_path} -> {run.out}")
        if images:
            with run.stage("before image"):
                try:
                    report_module.board_image(board, run.out / "before.png",
                                              title=f"{run.stem} - input ({command})")
                    run.files.append("before.png")
                except Exception as error:                     # a picture never stops a run
                    run.log(f"before.png not written: {type(error).__name__}: {error}")
        return run

    @staticmethod
    def _out_folder(command: str, project: Project, out) -> Path:
        if out:
            path = Path(out).resolve()
            if path == project.dir.resolve():
                raise InputError("--out may not be the project folder itself: the result board would overwrite "
                                 "the input (HR-OUT-01)")
            if path.is_file():
                raise InputError(f"--out is a file, not a folder: {path}")
            return path
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        base = project.dir.resolve() / OUT_FOLDER_NAME / f"{command}_{stamp}"
        path, n = base, 1
        while path.exists():
            n += 1
            path = base.with_name(f"{base.name}_{n}")
        return path

    def _prepare_folder(self) -> None:
        """An existing --out folder is used when it is empty or holds an earlier pcbx run (which is replaced:
        only the files that run listed in its run.json, and its work/ and refused/ folders, are removed)."""
        if self.out.exists():
            entries = list(self.out.iterdir())
            if entries:
                old = self.out / "run.json"
                if not old.is_file():
                    if [entry.name for entry in entries] != [kicad.RUN_MARKER]:
                        raise InputError(f"--out folder is not empty and holds no earlier pcbx run: {self.out}")
                try:
                    listed = json.loads(old.read_text(encoding="utf-8")).get("files", []) if old.is_file() else []
                except (OSError, ValueError):
                    listed = []
                for name in list(listed) + ["run.json", "log.txt", "error.txt"]:
                    target = (self.out / name).resolve()
                    if self.out in target.parents and target.is_file():
                        target.unlink()
                for name in ("work", "refused"):
                    shutil.rmtree(self.out / name, ignore_errors=True)
        try:
            self.out.mkdir(parents=True, exist_ok=True)
            (self.out / kicad.RUN_MARKER).write_text("a run folder of pcbx: results and scratch, not project context\n",
                                                     encoding="utf-8")
        except OSError as error:
            raise InputError(f"the output folder cannot be made: {self.out} ({error})") from error

    # ------------------------------------------------------------------------------------- while running
    def seconds(self) -> float:
        return time.time() - self._t0

    def time_left(self) -> Optional[float]:
        """Seconds left of --time-limit (None = no limit). The engine stops cleanly when this reaches 0."""
        limit = self.options.get("time_limit")
        if limit is None:
            return None
        return float(limit) - self.seconds()

    def out_of_time(self, reserve: float = 0.0) -> bool:
        left = self.time_left()
        return left is not None and left <= reserve

    def log(self, text: str) -> None:
        """One line into <out>/log.txt (one line per net or block - never geometry dumps)."""
        line = f"{datetime.now().strftime('%H:%M:%S')} {self.seconds():8.1f}s  {text}"
        with open(self.out / "log.txt", "a", encoding="utf-8") as handle:
            handle.write(line + "\n")
        if self.verbose:
            print(line, flush=True)

    @contextmanager
    def stage(self, name: str):
        """Time a stage of the run (shown in report.md and run.json)."""
        started = time.time()
        try:
            yield
        finally:
            self.times[name] = round(self.times.get(name, 0.0) + time.time() - started, 3)

    def scratch(self, name: str) -> Path:
        """A scratch folder of the run: <out>/work/pcbx_out/<name>/. Folders named pcbx_out are never taken
        for project context, so scratch files do not travel into the result."""
        path = self.out / "work" / OUT_FOLDER_NAME / name
        path.mkdir(parents=True, exist_ok=True)
        return path

    def fact(self, **facts) -> None:
        """Extra keys of run.json (backend, seed, ...)."""
        self.facts.update(facts)

    def wrote(self, path) -> Path:
        """Register a file the engine wrote into <out> (so that a later run into the same folder can clean up)."""
        path = Path(path)
        try:
            name = path.resolve().relative_to(self.out.resolve()).as_posix()
        except ValueError as error:
            raise RunError(f"{path} is not inside the run folder") from error
        if name not in self.files:
            self.files.append(name)
        return path

    def deviation(self, stage: str, net_or_part: str, kind: str, item: str = "", other: str = "", value="",
                  limit="", reason: str = "", recovery_step: str = "") -> dict:
        """One row of deviations.csv: everything that changes something outside the net itself."""
        if kind not in DEVIATION_KINDS:
            raise RunError(f"deviation kind '{kind}' is not one of {DEVIATION_KINDS}")
        row = {"time": now_iso(), "stage": stage, "net_or_part": net_or_part, "kind": kind, "item": item,
               "other": other, "value": value, "limit": limit, "reason": reason, "recovery_step": recovery_step}
        self.deviations.append(row)
        self.log(f"deviation {kind}: {net_or_part} {item} {reason}".rstrip())
        return row

    def open_net(self, net: str, net_class: str, gap_mm, end_a: str, end_b: str, layer_a: str, layer_b: str,
                 blocker_class: str, blocker: str, fix_1: str, fix_1_cost, fix_2: str, fix_2_cost,
                 tries: int = 1) -> dict:
        """One row of open_nets.csv: a connection that could not be closed, its blocker and the two cheapest
        fixes (HR-OUT-04). A second call for the same pair of ends replaces the first (the retry at the end)."""
        if not blocker_class or not blocker or not fix_1 or not fix_2:
            raise RunError(f"open net {net}: blocker class, blocker and two fixes are required (HR-OUT-04)")
        row = {"net": net, "class": net_class, "gap_mm": gap_mm, "end_a": end_a, "end_b": end_b,
               "layer_a": layer_a, "layer_b": layer_b, "blocker_class": blocker_class, "blocker": blocker,
               "fix_1": fix_1, "fix_1_cost": fix_1_cost, "fix_2": fix_2, "fix_2_cost": fix_2_cost, "tries": tries}
        for index, old in enumerate(self.open_nets):
            if old["net"] == net and {old["end_a"], old["end_b"]} == {end_a, end_b}:
                self.open_nets[index] = row
                break
        else:
            self.open_nets.append(row)
        return row

    def closed_net(self, net: str, end_a: Optional[str] = None, end_b: Optional[str] = None) -> None:
        """A connection logged as open was closed after all (retry at the end): its row is taken out."""
        def same(row):
            if row["net"] != net:
                return False
            return end_a is None or {row["end_a"], row["end_b"]} == {end_a, end_b}
        self.open_nets = [row for row in self.open_nets if not same(row)]

    def connections(self, total: int, open_count: int, nets_open: Sequence[str] = ()) -> None:
        """What KiCad counts after the last fill: connections the netlist needs, how many are open, on which nets."""
        self._connections = {"total": int(total), "open": int(open_count), "nets_open": sorted(set(nets_open))}

    def checks_failed(self, count: int) -> None:
        """Failed checks of the stage (exit code 1 when above 0)."""
        self._checks_failed = int(count)

    def candidate(self, board_path, new_items: Optional[dict] = None, moved_parts: Sequence[str] = (),
                  classes=None, currents=None, declared_regions: Sequence[str] = (), profile=None,
                  unchanged: bool = False, planes: Optional[dict] = None) -> None:
        """Name the board that is to become the result. It is judged and published by finish().
        `unchanged=True`: the board is the input, byte for byte (pcbx rules) - checked, then no judge is needed.
        `planes`: the ground plane layers the run promised, {"plane_layers": [...], "frees": False} (pcbx.gate.judge)."""
        board_path = Path(board_path)
        if not board_path.is_file():
            raise RunError(f"candidate board does not exist: {board_path}")
        if board_path.resolve() == self.project.pcb_path.resolve():
            raise RunError("the candidate is the input file itself (HR-OUT-01): work on the copy in run.work")
        items = {"tracks": [], "vias": [], "zones": []}
        for key, values in (new_items or {}).items():
            items[key] = sorted(values)
        self._candidate = {"board": board_path, "new_items": items, "moved_parts": sorted(moved_parts),
                           "classes": classes, "currents": currents, "declared_regions": list(declared_regions),
                           "profile": profile, "unchanged": bool(unchanged), "planes": planes}

    @staticmethod
    def _judge_arguments(new_items, moved_parts, declared_regions, profile, planes=None) -> str:
        items = {key: sorted(values) for key, values in (new_items or {}).items()}
        promised = None if planes is None else json.dumps(planes, sort_keys=True, default=str)
        return json.dumps([items, sorted(moved_parts or ()), sorted(str(entry) for entry in declared_regions or ()),
                           str(profile), promised], sort_keys=True)

    def judge(self, board_path, new_items: Optional[dict] = None, moved_parts: Sequence[str] = (), classes=None,
              currents=None, declared_regions: Sequence[str] = (), profile=None, planes: Optional[dict] = None, *,
              work: Optional[str] = None, checked: Optional[dict] = None) -> dict:
        """Ask the judge about a board BEFORE it is named the candidate - the same judge, the same input, the same
        scratch folder as finish() uses. A stage can take copper off a refused board and ask again instead of ending
        with exit code 3. The verdict is kept: when the candidate that is named afterwards is this very file (same
        bytes, same new items, same promised planes) finish() does not pay for a second judgement of it.
        `work` (keyword only; None: the folder every judgement of a run has always been written into): the name of the
        scratch folder of THIS judgement. KiCad's fill of the judged board and its report are written there and the
        verdict names them by path ("after_filled_board", "after_report") - judgements that share a folder leave every
        earlier verdict with the files of the latest one (`holds_the_files_of`). A caller that judges a board BESIDE
        the one the run goes on with (pcbx.route.run: the copy of the checkpoint with its spokes, B-325) names a
        folder of its own. The folder is no part of what a verdict is kept under, and KiCad's reading of the input is
        not paid a second time for it (pcbx.gate keeps that by the input file, whatever the folder).
        `checked` (keyword only; B-318R): KiCad's fill and check of this very board that the caller has made already -
        the round of the adoption gate of an external router. pcbx.gate.judge uses it instead of its own where its
        inputs are the board's as it stands (`pcbx.gate.checked_already`); the folder of this judgement then keeps
        the files it had. Used or not, the folder of the handed-in report is known from then on to hold what the
        caller checked last (`holds_the_files_of`).
        -> the verdict of pcbx.gate.judge"""
        from . import gate as gate_module
        board_path = Path(board_path)
        folder = self.scratch("gate" if work is None else work)
        with self.stage("gate"):
            verdict = gate_module.judge(self.project.pcb_path, board_path, classes=classes, currents=currents,
                                        new_items=new_items, moved_parts=tuple(moved_parts), profile=profile,
                                        declared_regions=tuple(declared_regions), work_dir=folder,
                                        planes=planes, **({} if checked is None else {"after_checked": checked}))
        self._judged = {"sha256": sha256_of(board_path), "verdict": verdict,
                        "arguments": self._judge_arguments(new_items, moved_parts, declared_regions, profile, planes)}
        # every verdict of this run stays known by the bytes it judged: a stage may fall back to a board the judge
        # accepted earlier (pcbx.route.run: the state after the critical nets) without paying for it a second time
        self._verdicts[(self._judged["sha256"], self._judged["arguments"])] = verdict
        # B-318R (BUILDER-A's statements, 2026-12-04): whose files a folder holds. Where the judge filled and checked
        # here itself, this judgement's folder holds this board's. A check that was HANDED IN lies in the caller's
        # folder (the round of the adoption gate): whatever that folder held before, it holds what the caller checked
        # LAST now - this board's files or, where the check was not used, other bytes': no older verdict's files any
        # more (holds_the_files_of). Where the check was used the verdict names the files there.
        used = (verdict.get("after_checked") or {}).get("used")
        if not used:
            self._judged_in[str(folder)] = self._judged["sha256"]
        if checked is not None and checked.get("report"):
            self._judged_in[str(Path(str(checked["report"])).parent)] = self._judged["sha256"]
        self.log(f"gate asked ({verdict.get('by')}): {'ok' if verdict['ok'] else 'refused'}, "
                 f"{len(verdict.get('breaks', []))} breaks")
        return verdict

    def holds_the_files_of(self, board_path, verdict: dict) -> bool:
        """Are the files `verdict` names - KiCad's fill of the judged board and its report ("after_filled_board",
        "after_report") - still those of `board_path`, the board that verdict was given for?
        A verdict is kept longer than its files: the next judgement in the same scratch folder writes its own over
        them. Who reads them LATER than the judgement that made them (pcbx.route.run: the spokes for a board the judge
        accepted some judgements ago) asks here first, and does not read another board's report as this one's.
        -> False where another board was judged in that folder since (by the sha256 of the judged bytes), or the board
        cannot be read; True where this board was the last one judged there - and where the files lie in no folder
        judge() has written into: nothing is known against them."""
        try:
            report = Path(str(verdict.get("after_report") or "")).resolve()
            for folder, judged_last in self._judged_in.items():
                if Path(folder).resolve() in report.parents:
                    return judged_last == sha256_of(board_path)
        except (OSError, TypeError):
            return False
        return True

    # ------------------------------------------------------------------------------------- finish
    def finish(self) -> RunResult:
        """Judge the candidate, publish or refuse it, write the files of the run folder. -> RunResult.

        Order: judge -> the checks that make a run valid (input untouched, every open net KiCad reports has its
        row) -> only then is the board copied into the run folder. A failed check raises RunError: nothing is
        published and the command ends with exit code 4."""
        from . import gate as gate_module, report as report_module
        if self._finished:
            raise RunError("finish() was called twice")
        self._finished = True
        gate_entry: object = None
        gate_detail: Optional[dict] = None
        result_name: Optional[str] = None
        exit_code = EXIT_OK
        candidate = self._candidate
        if candidate is not None and candidate["unchanged"]:
            if sha256_of(candidate["board"]) != self.input_sha256:
                raise RunError("the candidate was declared unchanged but differs from the input board")
            gate_entry = "not needed: the board is byte-identical to the input"
        elif candidate is not None:
            arguments = self._judge_arguments(candidate["new_items"], candidate["moved_parts"],
                                              candidate["declared_regions"], candidate["profile"], candidate.get("planes"))
            judged = self._verdicts.get((sha256_of(candidate["board"]), arguments))
            if judged is not None:
                gate_detail = judged                       # these very bytes were judged before, in this run (Run.judge)
            else:
                with self.stage("gate"):
                    gate_detail = gate_module.judge(
                        self.project.pcb_path, candidate["board"], classes=candidate["classes"],
                        currents=candidate["currents"], new_items=candidate["new_items"],
                        moved_parts=candidate["moved_parts"], profile=candidate["profile"],
                        declared_regions=candidate["declared_regions"], work_dir=self.scratch("gate"),
                        planes=candidate.get("planes"))
            gate_entry = ({"ok": bool(gate_detail["ok"]), "breaks": gate_detail.get("breaks", [])}
                          if gate_detail.get("kind") == "gate" else "drc only")
            self.log(f"gate ({gate_detail.get('by')}): {'ok' if gate_detail['ok'] else 'REFUSED'}, "
                     f"{len(gate_detail.get('breaks', []))} breaks")
            if not gate_detail["ok"]:
                exit_code = EXIT_REFUSED
            else:
                self._take_kicads_count(_open_by_net(gate_detail))
        self._check_input_unchanged()
        if exit_code != EXIT_REFUSED:
            self._check_open_rows(self._connections["nets_open"])
        if candidate is not None:
            if exit_code == EXIT_REFUSED:
                self._refuse(candidate, gate_detail)
            else:
                result_name = self._publish(candidate)
                if self.options.get("images", True) and not candidate["unchanged"]:
                    with self.stage("after image"):
                        try:
                            from .board import Board
                            highlight = [u for values in candidate["new_items"].values() for u in values]
                            report_module.board_image(Board.load(self.out / result_name), self.out / "after.png",
                                                      highlight={"uuids": highlight},
                                                      title=f"{self.stem} - result ({self.command})")
                            self.files.append("after.png")
                        except Exception as error:
                            self.log(f"after.png not written: {type(error).__name__}: {error}")
        open_count = self._connections["open"] or 0
        if exit_code == EXIT_OK and (open_count > 0 or self._connections["nets_open"] or self._checks_failed > 0):
            exit_code = EXIT_OPEN
        write_csv(self.out / "deviations.csv", DEVIATION_COLUMNS, self.deviations)
        write_csv(self.out / "open_nets.csv", OPEN_COLUMNS, self.open_nets)
        self.files += ["deviations.csv", "open_nets.csv", "report.md"]
        run = self._run_dict(exit_code, result_name, gate_entry, gate_detail)
        report_module.write_report(self, run, gate_detail)
        write_json(self.out / "run.json", run)
        self.log(f"exit code {exit_code}: {EXIT_MEANING[exit_code]}")
        return RunResult(exit_code, self.out, run)

    def abort(self, error: BaseException, exit_code: int = EXIT_BUG) -> RunResult:
        """After an exception in the engine: write what is known. Exit code 4 (a bug: error.txt holds the
        traceback) or 2 (the stage found that the input cannot be used). No result board is written."""
        self._finished = True
        try:
            if exit_code == EXIT_BUG:
                text = "".join(traceback.format_exception(type(error), error, error.__traceback__))
                (self.out / "error.txt").write_text(text, encoding="utf-8")
                self.files.append("error.txt")
                self.log(f"internal error: {type(error).__name__}: {error}")
            else:
                self.log(f"stopped: {error}")
        except OSError:
            pass
        run = self._run_dict(exit_code, None, None, None)
        run["error"] = f"{type(error).__name__}: {error}"
        try:
            write_json(self.out / "run.json", run)
        except OSError:
            pass
        return RunResult(exit_code, self.out, run)

    def stop_for_no_outline(self, found: dict) -> RunResult:
        """A command that places parts met a board without ONE closed outline on Edge.Cuts (task B-372; `found` is
        NoOutline's). Nothing was placed. The run's own record is written - the owner's sentence and what was found
        in log.txt, report.md and run.json (key `no_outline`) -, no result board. Exit code 5."""
        from . import report as report_module
        self._finished = True
        self._check_input_unchanged()
        found = dict(found)
        detail = str(found.get("detail") or "")
        self.log(NO_OUTLINE_SENTENCE)
        self.log(f"Edge.Cuts: {detail}. Nothing was placed, no result board is written")
        self.files.append("report.md")
        run = self._run_dict(EXIT_NO_OUTLINE, None, None, None)
        run["no_outline"] = {"message": NO_OUTLINE_SENTENCE, **found}
        run["error"] = f"NoOutline: {NO_OUTLINE_SENTENCE}"
        facts = [
            ("Input", f"`{run['input']}` (sha256 `{run['input_sha256'][:16]}...`), never written"),
            ("Result", "no result board: nothing was placed"),
            ("Exit code", f"{EXIT_NO_OUTLINE} - {EXIT_MEANING[EXIT_NO_OUTLINE]}"),
            ("Started", f"{run['started']}, {run['seconds']} s"),
            ("Versions", f"pcbx {run['versions']['pcbx']}, KiCad {run['versions']['kicad']}"),
            ("Items on Edge.Cuts", str(found.get("items", ""))),
            ("Closed loops that lie in no other", str(found.get("loops", ""))),
        ]
        gap = found.get("gap_mm")
        if isinstance(gap, dict):
            facts.append(("The outline is open", f"from ({gap['from'][0]}, {gap['from'][1]}) to "
                                                 f"({gap['to'][0]}, {gap['to'][1]}) mm, a gap of {gap['length']} mm"))
        lines = [f"# pcbx {self.command} - {self.stem}\n",
                 NO_OUTLINE_SENTENCE + "\n",
                 f"What was found on Edge.Cuts: {detail}.\n",
                 f"`pcbx {self.command}` places no part on a board without a closed outline. Nothing was placed and no "
                 f"result board was written; this folder holds the record of the run alone (`log.txt`, `run.json`, this "
                 f"file). Draw the outline in KiCad on the layer Edge.Cuts - one closed loop; loops inside it are cut-outs "
                 f"- and run the command again.\n",
                 report_module.table(("What", "Value"), facts),
                 f"\n---\nWritten by pcbx {__version__}.\n"]
        (self.out / "report.md").write_text("\n".join(lines), encoding="utf-8")
        write_json(self.out / "run.json", run)
        self.log(f"exit code {EXIT_NO_OUTLINE}: {EXIT_MEANING[EXIT_NO_OUTLINE]}")
        return RunResult(EXIT_NO_OUTLINE, self.out, run)

    def say_several_loops(self, found: dict) -> None:
        """Task B-376: several closed loops beside each other on Edge.Cuts are no stop - ONE line of log.txt and of
        report.md says that the largest is taken as the board, as before (`found` is `Board.outline_found()`'s)."""
        named = str(found.get("detail") or "").partition(": ")[2]
        line = (f"{found.get('loops')} closed loops beside each other on Edge.Cuts - the largest is taken as the board, as before"
                + (f" ({named})" if named else ""))
        self.log(line)
        if self.report is not None:
            self.report.text(line + ".")

    def say_outline_carried(self, found: dict) -> None:
        """Task C-001 (switch V2-OUTLINE-FP): the board's outline closes with what footprints draw on Edge.Cuts -
        ONE line of log.txt and of report.md says so and names the parts that carry it: they keep their place
        (`found` is `Board.outline_found()`'s, with "carried_by")."""
        line = f"Edge.Cuts: {found.get('detail')}"
        self.log(line)
        if self.report is not None:
            self.report.text(line + ".")

    # ------------------------------------------------------------------------------------- inside finish
    def _publish(self, candidate: dict) -> str:
        """<out>/<stem>.kicad_pcb with the project file, the rules file and the schematic beside it."""
        name = f"{self.stem}.kicad_pcb"
        target = self.out / name
        source_dir = candidate["board"].parent
        context_stem = candidate["board"].stem
        if not (source_dir / f"{context_stem}.kicad_pro").is_file() and self.work is not None:
            source_dir, context_stem = self.work.dir, self.work.name     # a candidate outside the work copy
        copied = kicad.copy_project_context(source_dir, self.out, context_stem, self.stem)
        shutil.copyfile(candidate["board"], target)
        for path in copied:
            self.files.append(path.resolve().relative_to(self.out.resolve()).as_posix())
        self.files.append(name)
        return name

    def _refuse(self, candidate: dict, gate_detail: dict) -> None:
        from . import report as report_module
        folder = self.out / "refused"
        folder.mkdir(parents=True, exist_ok=True)
        source_dir, context_stem = candidate["board"].parent, candidate["board"].stem
        if not (source_dir / f"{context_stem}.kicad_pro").is_file() and self.work is not None:
            source_dir, context_stem = self.work.dir, self.work.name
        kicad.copy_project_context(source_dir, folder, context_stem, self.stem)
        shutil.copyfile(candidate["board"], folder / f"{self.stem}.kicad_pcb")
        report_module.write_refused(self, gate_detail)
        self.files.append("REFUSED.md")

    def _check_input_unchanged(self) -> None:
        changed = [path.name for path, digest in self._input_hashes.items()
                   if not path.is_file() or sha256_of(path) != digest]
        if changed:
            raise RunError("input files changed during the run (HR-OUT-01): " + ", ".join(changed))

    def _take_kicads_count(self, kicad_open: Optional[Dict[str, int]]) -> None:
        """KiCad's count of the open connections is the one that is reported - unless its report is cut: KiCad's DRC
        lists at most 499 unconnected items (N-018; video_4layer unrouted: 499 in the report, 1345 open by KiCad's
        own connectivity). Then the count the stage made of the copper itself (pcbx.route.connectivity) stands."""
        if kicad_open is None:
            return
        listed = sum(kicad_open.values())
        own = self._connections["open"]
        if listed >= KICAD_LIST_LIMIT and own is not None and own >= listed:
            self._connections["nets_open"] = sorted(set(self._connections["nets_open"]) | set(kicad_open))
            self.facts["open_count_by"] = (f"pcbx.route.connectivity: KiCad's report ends at {KICAD_LIST_LIMIT} "
                                           f"unconnected items and lists {listed}")
            self.log(f"KiCad's report lists {listed} unconnected items, its limit: the count of the copper "
                     f"({own}) is reported (N-018)")
            return
        self._connections["open"] = listed
        self._connections["nets_open"] = sorted(kicad_open)

    def _check_open_rows(self, nets_open: Sequence[str]) -> None:
        logged = {row["net"] for row in self.open_nets}
        missing = [net for net in nets_open if net not in logged]
        if missing and self.rows_for_open is not None:      # nets only KiCad's report names: the stage writes their rows
            self.rows_for_open(list(missing))
            logged = {row["net"] for row in self.open_nets}
            missing = [net for net in nets_open if net not in logged]
        if missing:
            raise RunError(f"{len(missing)} open nets have no row in open_nets.csv (HR-OUT-04): "
                           + ", ".join(missing[:8]))

    def _run_dict(self, exit_code: int, result_name: Optional[str], gate_entry, gate_detail) -> dict:
        try:
            kicad_version = kicad.find().version
        except kicad.KiCadError:
            kicad_version = ""
        candidate = self._candidate or {}
        run = {
            "schema": 1,
            "command": self.command,
            "input": rel_path(self.project.pcb_path, self.out),
            "input_sha256": self.input_sha256,
            "result": result_name,
            "started": self.started,
            "seconds": round(self.seconds(), 1),
            "backend": self.facts.get("backend"),
            "seed": self.facts.get("seed", self.options.get("seed", 0)),
            "connections_total": self._connections["total"],
            "connections_open": self._connections["open"],
            "nets_open": list(self._connections["nets_open"]),
            "new_items": candidate.get("new_items", {"tracks": [], "vias": [], "zones": []}),
            "moved_parts": candidate.get("moved_parts", []),
            "deviations": len(self.deviations),
            "gate": gate_entry,
            "improvements": _improvements(),
            "versions": {"pcbx": __version__, "kicad": kicad_version},
            "exit_code": exit_code,
        }
        if gate_detail is not None:
            run["gate_detail"] = {"ok": bool(gate_detail["ok"]), "by": gate_detail.get("by"),
                                  "covers": gate_detail.get("covers"), "complete": gate_detail.get("complete"),
                                  "breaks": gate_detail.get("breaks", []),
                                  "inherited": len(gate_detail.get("inherited", [])),
                                  "new_open_nets": gate_detail.get("new_open_nets", []),
                                  "planes_handed_in": gate_detail.get("planes_handed_in"),      # D-194: what the run promised
                                  "drc": _short_drc(gate_detail.get("drc", {}))}
        for key, value in self.facts.items():
            if key not in run:
                run[key] = value
        run["input_unchanged"] = True if self._finished and exit_code != EXIT_BUG else None
        run["times"] = dict(self.times)
        run["options"] = {key: value for key, value in self.options.items()
                          if isinstance(value, (str, int, float, bool, type(None), list))}
        run["files"] = sorted(set(self.files))
        return run
