"""
bench/run_benchmark.py - the benchmark runner of the CHECKER (pcbx v2; made in v1 by CHECKER-B, INTERFACES 5.9).

    python bench/run_benchmark.py baseline [--rows a,b] [--force] [--jobs N] [--live]
        the human original of every row, judged by the frozen bench/score.py:  results/baseline/<row>/score.json
        (with results/baseline/<row>/check.json when the checker and the judge inputs of the board exist)
    python bench/run_benchmark.py verify-baseline [--rows a,b] [--jobs N] [--live]
        judge the human originals again in a scratch folder and compare every number with the stored baseline
        (nothing in results/ is written): is the judge still the judge the baseline was made with?
    python bench/run_benchmark.py human-gate [--rows a,b] [--jobs N] [--live]
        the human original of every board judged AS A RUN from the frozen route input of the board by the hard-rule
        gate that judges pcbx (ACCEPTANCE_NOTES N-023d): results/baseline/<row>/gate.json for every row of the
        board, gate_check.json beside the route row. The stored references and their scores are not touched.
    python bench/run_benchmark.py run --label TEXT [--run-id ID] [--rows a,b] [--set NAME] [--stage route|place]
                                      [--tier N] [--quick] [--backend NAME] [--kind run|baseline|kept|reverted]
                                      [--jobs N] [--dry-run] [--keep-work] [--resume] [--live] [--try V2-NAME]
                                      [--no-rebaseline] [--engine DIR]
        one benchmark run: results/runs/<run_id>/<row>/{out/, score.json, log.txt} and summary.json;
        a FULL run (every row of both manifests) also writes results/latest.json and a line in results/history.jsonl.
        THE ROWS (pcbx v2, K-001): v1's 39 rows of bench/manifest.json and, behind them, the rows of
        bench/manifest_v2.json (v1's two holdout boards, seen now, and the new boards). `--set NAME` takes the rows
        of a set of bench/sets.json: REGRESSION, NEW, FEATURE, QUICK
    python bench/run_benchmark.py queue [--jobs N] [--resume]
        take the oldest request of swarm/BENCH_QUEUE.json, run it (run id = BQ id), bench-finish, compare with the
        last full run that was not reverted, and send the numbers to the coordinator and to who asked.
        --resume continues a request that is marked running although its runner process is gone
    python bench/run_benchmark.py mark RUN_ID kept|reverted|run|baseline       the coordinator's decision, in history.jsonl
    python bench/run_benchmark.py rejudge RUN_ID [--jobs N] [--live]
        judge the result boards of a run again with the checker and the judge inputs of today (steps 3 and 4 only)
        -> results/runs/<RUN_ID>.rejudged/. The queue does it by itself for the BEFORE of a comparison when the
        judge, a judge input or a human reference changed since BEFORE was judged.
    python bench/run_benchmark.py clean [--dry-run]       disk: keep the folders of the best and the latest run per row
    python bench/run_benchmark.py status                  runs, scores, queue, disk use
    python bench/run_benchmark.py --final-holdout --go "the coordinator's words"
        FINAL EVALUATION, once: the two holdout boards (task K-105). Refuses unless the coordinator has written
        swarm/HOLDOUT_GO.txt and K-105 is claimed by the CHECKER; refuses to run a second time
        (bench/results/holdout_final.json); can be started only from this command line, never by an import.
        In ONE state (a snapshot that alone carries the release): tools/make_benchmark.py --holdout, then the judge
        inputs of each board by CHECKER-V's one command (python -m pcbx.checker.judge make <human original> --name
        <board> --out results/holdout/judge/<board>), the human originals judged, the rows run (task K-214; the
        whole sequence is rehearsed in bench/tests/test_runner.py::FinalRehearsal with every step replaced).

How one row is run - the same for every engine version and every backend:
    1. the row's frozen stage folder is copied to results/runs/<run>/<row>/in/
    2. python -m pcbx route|all <in>/<stem>.kicad_pro --out <row>/out --time-limit <limit of the row> [--backend ...]
       (stage route -> `route`, stage place -> `all`; a stage folder without a project file gets the board file);
       wall clock measured; the process tree is ended at the limit + 60 s.
       Afterwards the copy in in/ is compared with the frozen hashes: an engine that changed its input (HR-OUT-01)
       is recorded in row.json and the copy is restored, so that `--before` is always the frozen input
    3. python -m pcbx check <out>/<stem>.kicad_pcb --classes results/judge/<board>/classes.json
           --currents results/judge/<board>/currents.json --reference results/baseline/<row>/check.json
           --before <in>/<stem>.kicad_pcb --out <out>          (only with frozen judge inputs: never the engine's own)
    4. python bench/score.py row <row> --board <out>/<stem>.kicad_pcb --check <out>/check.json --seconds <t>
           --out <row>/score.json
    afterwards: python bench/score.py total <the score files> --label ... --out summary.json [--latest results/latest.json]
A row whose run wrote no board has no score.json and counts 0.

`--dry-run` replaces step 2 by "the stripped input is the result": it tests the judge's pipeline without an engine.

What a run records beside the scores (run.json): `jobs` (rows run side by side - the time limits are wall clock,
so two runs are comparable only with the same value), and a fingerprint (SHA-256 over the files) of the engine
(pcbx/ without pcbx/checker/), of the judge (pcbx/checker/), of knowledge/ and of the judge inputs (results/judge/)
at the start and at the end. While a run or a baseline is going a runner's beat of the CHECKER is sent every
5 minutes (`tools/swarm.py heartbeat CHECKER <text> --runner`: it never makes a silent chat look alive), and a run
prints `PROGRESS <done>/<total> rows` after every row (the job's log; `swarm.py jobs` and the dashboard read it).

One run judges ONE state of the engine and of the judge (INTERFACES 5.9): at its start pcbx/ (without __pycache__,
_runs, tests), knowledge/, bench/reference_calc.py, bench/frozen/ and boards/holdout_hashes.json are copied to
work/CHECKER/bench/engine_<run>/ and every `python -m pcbx route | all | check` of the run is started with that folder
as its working directory, so pcbx.ROOT is the snapshot and what the other chats write meanwhile cannot reach the
run. The snapshot must compile and import before the first row starts; it is deleted when the run ends.
`--live` runs from the working tree instead (then files that changed while the run was going are listed and the
summary says NOT ONE STATE). `--engine DIR` takes the snapshot from DIR instead of the tree: a frozen copy of an
engine with its judge and its knowledge (DIR/pcbx, DIR/knowledge, DIR/bench/frozen ...) - v1.0.0 as tagged, for the
floor and for the floor of rows built later (swarm/DECISIONS.md D-009). The rows, their inputs, the judge inputs and
the results stay those of the tree; run.json says which engine ran (`state.engine_source`). A change is tried with `--try V2-NAME` (PCBX_TRY, the switch of pcbx.improve; several
with commas); a request of the queue whose label begins with a switch (`V2-NAME: ...`, v1: `L-7xx: ...`) runs with it. After a run the weakness
report results/runs/<run>/weakness.md (+ .json) is written by `python -m pcbx.checker.batch weakness`.

Memory is MEASURED AND NEVER ACTED ON (pcbx v2: the owner's order "no memory rules at all", swarm/DECISIONS.md
D-004, task K-006). While the rows of a run are going, one thread measures every 2 s the process tree of every step
of every row (the row's python, its KiCad jobs, an external router: working sets added up) and the free physical
memory of the PC. row.json gets `peak_memory_mb` and `peak_memory_step`; run.json the block `memory` (the peak and
its row, the peak of every row, the least free memory seen); summary.json `run.memory`; weakness.md its section 11.
These are numbers for the report. The runner starts, delays and ends NOTHING because of memory: there is no gate,
no cap, no limit and no emergency stop (the stop of v1's task K-216 is gone, with its three limits). A row is
bounded by its time limit alone.
A row's tree is the step's process and what it STARTED: Windows lists a program whose starter has ended below
whichever new process is given the starter's id, so a process counts as below another only when it was created at
or after it, and a step is named by its id and its creation time (tree_processes).

The runner never changes a frozen file and never reads anything under boards/_holdout outside the final evaluation.
"""
from __future__ import annotations

import argparse
import concurrent.futures
import contextlib
import csv
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import uuid
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Tuple

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
PYTHON = sys.executable
ROLE = "CHECKER"                 # the role that runs benchmarks: its heartbeat, its claim of the final task, its messages
FINAL_TASK = "K-105"             # the final evaluation on the holdout runs only while the CHECKER has claimed this task
RESULTS = ROOT / "results"
RUNS = RESULTS / "runs"
BASELINE = RESULTS / "baseline"
JUDGE = RESULTS / "judge"
LATEST = RESULTS / "latest.json"
HISTORY = RESULTS / "history.jsonl"
MANIFEST = HERE / "manifest.json"                              # v1's 39 rows (the engine's tests walk this file)
MANIFEST_V2 = HERE / "manifest_v2.json"                        # the rows pcbx v2 adds behind them (K-001)
SETS = HERE / "sets.json"                                      # {REGRESSION, NEW, FEATURE, QUICK: [row ids], HOLDOUT: text}
LOCK = RUNS / "RUNNING.json"
TASKS = ROOT / "swarm" / "TASKS.json"                          # read only (who has claimed FINAL_TASK)
QUEUE = ROOT / "swarm" / "BENCH_QUEUE.json"                    # read only; changed through tools/swarm.py alone
SCRATCH = ROOT / "work" / "CHECKER" / "bench"                  # snapshots of runs, the list of started processes
ENGINE_SOURCE = ROOT             # where the snapshot of a run is copied from: the tree, or (`--engine DIR`) a frozen copy
#                                  of an engine with its judge and its knowledge - v1.0.0 as tagged, for the floor (D-009)
HOLDOUT_MARKER = HERE / "results" / "holdout_final.json"       # HOLDOUT.md "Guard in the code"
HOLDOUT_MANIFEST = HERE / "holdout" / "manifest.json"
HOLDOUT_GO = ROOT / "swarm" / "HOLDOUT_GO.txt"                 # written by the coordinator alone, once, when K-105
#                                                               is released (decision D-080, HOLDOUT_LOG.md)
HOLDOUT_RESULTS = RESULTS / "holdout"
GRACE_S = 60                     # the process is ended at the time limit + 60 s (INTERFACES 5.9)
HEARTBEAT_S = 300                # the runner's beat while a run is going (rule: at least every 10 minutes)
LOG_TAIL = 4000                  # characters of a tool's output kept in log.txt per step
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
NO_INPUT = subprocess.DEVNULL    # the stdin of everything the runner starts: closed (without it v1's engine can hang
#                                  for ever on an inherited handle - seen on day 0 of v2; swarm rule 2.5)
NEW_GROUP = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
KINDS = ("run", "baseline", "kept", "reverted")
# memory of a row: the process tree of every step of a row is MEASURED for the report. Nothing is started, delayed or
# ended because of it (v2: no memory rule at all - swarm/DECISIONS.md D-004, task K-006); there is no limit here
MEMORY_SAMPLE_S = 2.0            # seconds between two measurements
# what a fingerprint covers: source and data files by content, anything else (programs of pcbx/ext) by its size
FINGERPRINT_TEXT = {".py", ".yaml", ".yml", ".json", ".toml", ".cfg", ".ini", ".txt", ".md", ".dru", ".csv"}
FINGERPRINT_SKIP = {"__pycache__", "_runs", "tests", "fixtures"}
# the snapshot a run is executed from (INTERFACES 5.9): what pcbx may read through pcbx.ROOT at run time
SNAPSHOT_TREES = ("pcbx", "knowledge", "bench/frozen")
SNAPSHOT_FILES = ("bench/reference_calc.py", "bench/__init__.py", "boards/holdout_hashes.json")
SNAPSHOT_SKIP = ("__pycache__", "_runs", "tests", "*.pyc")
SNAPSHOT_TRIES = 3               # a snapshot that does not import: wait, copy again - three times, then the run fails
SNAPSHOT_WAIT_S = 60
SNAPSHOT_COPIES = 5              # a tree that changed while it was copied is copied again at once, up to five times
SWITCH = r"(?:V2-[A-Z0-9][A-Z0-9-]{1,30}|L-\d+)"   # a switch as pcbx.improve and the swarm tool take it: v2's
#                                                   `V2-NAME` (capitals, digits, hyphens), v1's loop id `L-7xx`
LOOP_LABEL = re.compile(r"^\s*(" + SWITCH + r")\s*:")      # a request that tries a change: "V2-OUTLINE: what it tries"
TRY_SET = re.compile(SWITCH + r"(?:," + SWITCH + r")*")    # --try: one switch, or several with commas (no blanks) for
#                                                   a run with a set of changes switched on together
TRY_ENV = "PCBX_TRY"             # pcbx.improve: the change(s) a run tries on top of the kept state
PIDS_ENV = "PCBX_PIDS_FILE"      # the owner's rule of 2026-12-02 09:13: every process a chat starts is written down -
                                 # the file this variable names gets one line per process (pcbx.kicad.note_pid writes
                                 # the KiCad and router children of the engine and the judge, the runner its own steps)
# KiCad's DRC report is cut off (CASE-048, ACCEPTANCE_NOTES N-018): at most 499 unconnected items and 499 clearance
# violations, at most 199 violations of any other type. A count at the cap means "at least"; the tables show KiCad's
# own count of open connections beside it, not scored (pcbx.checker.batch.opens).
CAP_OPEN, CAP_CLEARANCE, CAP_TYPE = 499, 499, 199
# the judge inputs of a board nobody looks at (the holdout boards, K-214): CHECKER-V's one command per board needs
# 1 to 3 minutes (K-203); it is ended after 30, and a board whose files were not made is tried once more
JUDGE_FILES = ("classes.json", "currents.json", "planes.json", "pins.json", "profile.json")
JUDGE_MAKE_S = 1800
JUDGE_MAKE_TRIES = 2
TASK = ""                        # what a long job of this process works for - a claimed task (--task K-301) or a
#                                  queue request (BQ-00n): every heartbeat it sends begins with this id (owner's
#                                  rule of 2026-12-01 06:00)
_STARTED_AS_SCRIPT = False       # True only when this file is run as `python bench/run_benchmark.py ...`


def now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def relative(path) -> str:
    try:
        return Path(path).resolve().relative_to(ROOT).as_posix()
    except ValueError:
        return str(path)


def read_json(path, default=None):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


REPLACE_TRIES = 50                # a replace / unlink that a reader blocks is tried again this often ...
REPLACE_WAIT_S = 0.1              # ... this many seconds apart (as tools/swarm.py write_json does)


def replace_file(source, target) -> None:
    """os.replace that waits for a reader. On Windows a file cannot be replaced at the instant another process has
    it open or merely asks os.stat / os.path.exists of it - the dashboard, a chat that polls run.json, the virus
    scanner (measured by the coordinator 2026-12-01 22:25: of 2500 replaces under a reader in a loop 1848 failed
    with open(), 1100 with os.stat, 698 with os.path.exists). run.json is written in the main flow of a run: one
    such instant must not end a judged run. The replace is tried again; when it never goes through, the last
    PermissionError is raised."""
    for attempt in range(REPLACE_TRIES):
        try:
            os.replace(source, target)
            return
        except PermissionError:
            if attempt == REPLACE_TRIES - 1:
                raise
            time.sleep(REPLACE_WAIT_S)


def remove_file(path) -> bool:
    """unlink with the same patience. -> True when the file is gone (also when it was not there)."""
    path = Path(path)
    for _attempt in range(REPLACE_TRIES):
        try:
            path.unlink()
            return True
        except FileNotFoundError:
            return True
        except PermissionError:
            time.sleep(REPLACE_WAIT_S)
        except OSError:
            return False
    return not path.exists()


def remove_tree(path) -> None:
    """shutil.rmtree with the same patience. A row that is run again in the same run folder (a resumed run, a second
    try) first removes the folder of its earlier result; when a chat, the dashboard or the virus scanner has one of
    its files open at that instant, Windows refuses the delete and the row would 'break the runner' (the
    coordinator's measurement of 2026-12-01 23:03). The removal is tried again until the folder is gone; when it
    never goes, the last error is raised - a row must not write into what is left of an older result."""
    path = Path(path)
    last: Optional[BaseException] = None
    for _attempt in range(REPLACE_TRIES):
        try:
            shutil.rmtree(path)
        except OSError as error:                  # PermissionError: a file of it is open; also a late 'not empty'
            last = error
        if not path.exists():
            return
        time.sleep(REPLACE_WAIT_S)
    raise last or OSError(f"{path} is still there after {REPLACE_TRIES} tries")


def write_json(path, data) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")
    replace_file(temporary, path)


def folder_bytes(folder: Path) -> int:
    return sum(p.stat().st_size for p in Path(folder).rglob("*") if p.is_file()) if Path(folder).is_dir() else 0


def sha256_of(path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


# --------------------------------------------------------------------------------------------- what was measured
def tree_files(folder: Path, exclude: Tuple[str, ...] = (), base: Optional[Path] = None) -> Dict[str, str]:
    """{path relative to `base` (default ES): SHA-256 of the content, or "size N" for a file that is not text} of a
    folder. Caches, run outputs and tests are left out; `exclude` names sub-folders (relative to `folder`) to leave
    out. With `base` = the folder of a snapshot the names are those of the working tree: the two can be compared."""
    folder = Path(folder)
    base = ROOT if base is None else Path(base)
    found: Dict[str, str] = {}
    if not folder.is_dir():
        return found
    for path in sorted(folder.rglob("*")):
        try:
            inner = path.relative_to(folder)
            if not path.is_file() or FINGERPRINT_SKIP.intersection(inner.parts[:-1]):
                continue
            if any(inner.as_posix().startswith(name.rstrip("/") + "/") for name in exclude):
                continue
            try:
                name = path.resolve().relative_to(base.resolve()).as_posix()
            except ValueError:
                name = str(path)
            if path.suffix.lower() in FINGERPRINT_TEXT:
                found[name] = sha256_of(path)
            elif path.suffix.lower() != ".pyc":
                found[name] = f"size {path.stat().st_size}"
        except OSError:                                   # a file that went away while the tree was read
            continue
    return found


def fingerprint_parts(root: Optional[Path] = None, judge: Optional[Path] = None) -> Dict[str, Dict[str, str]]:
    """The files behind a benchmark number, per part: the engine, the judge, the knowledge base, the judge inputs.
    `root`: the folder the run is executed from - the engine's source (default: the working tree, or the frozen
    engine of `--engine`) or a snapshot of it. The judge inputs
    are never in a snapshot: they reach the run as absolute paths - those of results/judge, or of `judge` (the
    final evaluation has its own folder, results/holdout/judge).
    The judge is what judges ONE board: pcbx/checker without pcbx/checker/batch. The batch helpers (CHECKER-B's:
    tables, the weakness report, the count of open connections for the tables) run the judge over many boards and
    judge nothing themselves - an edit there must not make every human reference stale and every earlier run be
    judged again (seen 2026-12-01: the 39 references and the 21 gate verdicts of one afternoon carried two
    fingerprints although only batch/weakness.py had been edited between them)."""
    root = ENGINE_SOURCE if root is None else Path(root)        # the tree - or the frozen engine of `--engine`
    return {"engine": tree_files(root / "pcbx", exclude=("checker",), base=root),
            "judge": tree_files(root / "pcbx" / "checker", exclude=("batch",), base=root),
            "knowledge": tree_files(root / "knowledge", base=root),
            "judge_inputs": tree_files(JUDGE if judge is None else judge)}


def fingerprint(parts: Optional[Dict[str, Dict[str, str]]] = None) -> Dict[str, dict]:
    """{part: {"sha256": one hash over its files, "files": count}} - what run.json and the summaries carry."""
    parts = fingerprint_parts() if parts is None else parts
    result = {}
    for name, files in parts.items():
        digest = hashlib.sha256()
        for path in sorted(files):
            digest.update(f"{path}\0{files[path]}\n".encode("utf-8"))
        result[name] = {"sha256": digest.hexdigest(), "files": len(files)}
    return result


def fingerprint_changes(before: Dict[str, Dict[str, str]], after: Dict[str, Dict[str, str]]) -> Dict[str, List[str]]:
    """{part: [files that were added, removed or changed between two readings]} - only parts that changed."""
    changed: Dict[str, List[str]] = {}
    for name in sorted(set(before) | set(after)):
        old, new = before.get(name, {}), after.get(name, {})
        paths = sorted(path for path in set(old) | set(new) if old.get(path) != new.get(path))
        if paths:
            changed[name] = paths
    return changed


# --------------------------------------------------------------------------------------------- one state per run
class SnapshotError(RuntimeError):
    """The engine as it is on disk cannot be benchmarked now (it does not compile or import)."""


# run inside the snapshot folder: every file compiles, the entry modules import, and what Python imports there IS
# the snapshot (pcbx.ROOT). A stage that does not exist yet is not a defect; a stage that exists and breaks is.
_SNAPSHOT_CHECK = r"""
import compileall, importlib, pathlib, sys, traceback
problems = []
if not compileall.compile_dir("pcbx", quiet=1, force=True):
    problems.append("a file of pcbx/ does not compile")
try:
    import pcbx
    print("ROOT=" + str(pathlib.Path(pcbx.ROOT).resolve()))
except Exception:
    problems.append("pcbx: " + traceback.format_exc(limit=4))
for name in ("pcbx.cli", "pcbx.checker", "pcbx.checker.batch", "pcbx.rules", "pcbx.route.run", "pcbx.place.run"):
    try:
        importlib.import_module(name)
    except ModuleNotFoundError as error:
        missing = str(error.name or "")
        if not (name == missing or name.startswith(missing + ".")):
            problems.append(name + ": " + traceback.format_exc(limit=4))
    except Exception:
        problems.append(name + ": " + traceback.format_exc(limit=4))
for problem in problems:
    print("PROBLEM " + problem)
sys.exit(3 if problems else 0)
"""


def copy_snapshot(target: Path, final: bool = False) -> None:
    """What a run may read through pcbx.ROOT, copied to `target` (INTERFACES 5.9). External programs in pcbx/ext
    are copied with the rest: a program replaced during the run cannot reach it either.

    `final` (the final evaluation, task K-105, and nothing else): the coordinator's release swarm/HOLDOUT_GO.txt is
    copied too, because pcbx.holdout looks for it at pcbx.ROOT/swarm/. It is copied when it exists; it is never
    created here, and no other snapshot ever carries it."""
    target = Path(target)
    if target.exists():
        remove_tree(target)
    ignore = shutil.ignore_patterns(*SNAPSHOT_SKIP)
    for name in SNAPSHOT_TREES:                              # from the tree, or from the frozen engine of `--engine`
        if (ENGINE_SOURCE / name).is_dir():
            shutil.copytree(ENGINE_SOURCE / name, target / name, ignore=ignore)
    for name in SNAPSHOT_FILES:
        if (ENGINE_SOURCE / name).is_file():
            (target / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ENGINE_SOURCE / name, target / name)
    (target / "boards").mkdir(parents=True, exist_ok=True)      # pcbx.ROOT: the first parent with knowledge/ and boards/
    if final and HOLDOUT_GO.is_file():
        (target / "swarm").mkdir(parents=True, exist_ok=True)
        shutil.copyfile(HOLDOUT_GO, target / "swarm" / "HOLDOUT_GO.txt")


def snapshot_problem(target: Path, env: dict) -> Optional[str]:
    """Why a snapshot cannot be used - or None."""
    try:
        done = subprocess.run([PYTHON, "-c", _SNAPSHOT_CHECK], cwd=str(target), stdin=NO_INPUT, capture_output=True,
                              text=True, env=env, timeout=600, creationflags=NO_WINDOW, encoding="utf-8",
                              errors="replace")
    except (OSError, subprocess.TimeoutExpired) as error:
        return f"the import check could not run: {type(error).__name__}: {error}"
    output = ((done.stdout or "") + (done.stderr or "")).strip()
    roots = [line[5:] for line in output.splitlines() if line.startswith("ROOT=")]
    if done.returncode == 0 and roots and Path(roots[0]) != Path(target).resolve():
        return f"Python imports pcbx from {roots[0]}, not from the snapshot"
    if done.returncode != 0 or not roots:
        named = "; ".join(line[8:] for line in output.splitlines() if line.startswith("PROBLEM "))
        return ("the snapshot does not import: " + (named[:300] or f"exit {done.returncode}") + " | "
                + " | ".join(output.splitlines()[-12:])[-900:])
    return None


def make_snapshot(target: Path, env: dict, final: bool = False) -> dict:
    """Copy the engine and the judge as they are now and make sure the copy can run. A tree that changed while it
    was copied is copied again at once; a copy that does not compile or import (a file caught half-written) is made
    again after a minute, three times - then SnapshotError. Returns {"path", "files", "megabytes", "copies",
    "stable", "parts": the files of the snapshot per part}."""
    problem, copies = None, 0
    for attempt in range(1, SNAPSHOT_TRIES + 1):
        stable = False
        for _copy in range(SNAPSHOT_COPIES):
            before = fingerprint_parts(ENGINE_SOURCE)
            copy_snapshot(target, final)
            copies += 1
            parts = fingerprint_parts(target)
            stable = all(before[name] == parts[name] for name in ("engine", "judge", "knowledge"))
            if stable:
                break
            time.sleep(2)
        problem = snapshot_problem(target, env)
        if problem is None:
            return {"path": relative(target), "files": sum(1 for path in target.rglob("*") if path.is_file()),
                    "megabytes": round(folder_bytes(target) / 1e6, 1), "copies": copies, "stable": stable,
                    "taken": now(), "parts": parts}
        if attempt < SNAPSHOT_TRIES:
            print(f"snapshot {attempt} of {SNAPSHOT_TRIES} cannot be used ({problem[:200]}); waiting "
                  f"{SNAPSHOT_WAIT_S} s", flush=True)
            time.sleep(SNAPSHOT_WAIT_S)
    shutil.rmtree(target, ignore_errors=True)
    raise SnapshotError(f"no usable snapshot of pcbx/ after {SNAPSHOT_TRIES} tries: {problem}")


def scorer_print() -> str:
    """The first 12 digits of the SHA-256 of bench/score.py as it stands: the scorer is the tree's own file, never
    a snapshot's (it is started as `python bench/score.py`), so run.json says which one judged the run (K-007: the
    rows at KiCad's list cap are counted by another means since then; bench/floor.py reads it)."""
    try:
        return sha256_of(HERE / "score.py")[:12]
    except OSError:
        return ""


@contextlib.contextmanager
def engine_state(bench: "Bench", name: str, snapshot: bool = True):
    """Everything inside runs ONE state of the engine and of the judge: `python -m pcbx ...` is started in a
    snapshot (bench.engine_root) that is deleted afterwards. Yields (what was made, the files of that state per
    part). `snapshot=False`: the working tree, as it is and as it changes."""
    if not snapshot:
        if ENGINE_SOURCE != ROOT:
            raise SystemExit("--engine DIR is executed from a snapshot of DIR: it does not go with --live")
        parts = fingerprint_parts(judge=bench.judge)
        bench.judging = short_fingerprint(fingerprint(parts))
        yield {"snapshot": False, "root": ".", "scorer": scorer_print()}, parts
        return
    target = SCRATCH / ("engine_" + re.sub(r"[^A-Za-z0-9_.-]", "_", name))
    made = make_snapshot(target, bench.env, final=bench.final)
    parts = made.pop("parts")
    parts["judge_inputs"] = tree_files(bench.judge)      # of the benchmark that is run (the final one has its own)
    bench.judging = short_fingerprint(fingerprint(parts))
    write_json(target / "OWNER.json", {"pid": os.getpid(), "run": name, "time": now()})     # `clean` leaves it alone
    bench.engine_root = target
    try:
        yield dict(made, snapshot=True, root=relative(target), scorer=scorer_print(),
                   engine_source="." if ENGINE_SOURCE == ROOT else relative(ENGINE_SOURCE)), parts
    finally:
        bench.engine_root = ROOT
        shutil.rmtree(target, ignore_errors=True)


def short_fingerprint(parts: Optional[dict]) -> Dict[str, str]:
    """{part: the first twelve digits of its hash} of a fingerprint as run.json carries it."""
    return {name: str((entry or {}).get("sha256", ""))[:12] for name, entry in (parts or {}).items()}


END_FACTS: Dict[str, object] = {}    # what the last line of a judging command says (filled where the command knows it)


def end_line(log: Path, facts: dict) -> None:
    """ONE line `END {...}` as the last line of a log (the owner's guard rule 1 of 2026-12-02, D-223): what ended,
    its exit code, when, and the hashes of the state that judged it. A log without it is the log of something that
    was cut - nothing rests on it."""
    with open(log, "a", encoding="utf-8") as handle:
        handle.write("END " + json.dumps(dict(facts, finished=now()), ensure_ascii=False, sort_keys=True) + "\n")


class Beat:
    """The runner's beat of the CHECKER while a long job runs: at once, then every HEARTBEAT_S seconds, in a thread of
    its own - a single row may run for two hours. It is sent with `--runner`: the dashboard shows it beside the
    chat's own heartbeat, and it never makes a silent chat look alive.
    The text begins with the id of what the job works for (TASK, else `prefix`): `BQ-003: ...`, `K-301: ...`."""

    def __init__(self, text, enabled: bool = True, prefix: str = ""):
        self.text = text if callable(text) else (lambda: text)
        self.enabled = enabled
        self.prefix = prefix
        self.stop = threading.Event()
        self.thread: Optional[threading.Thread] = None
        self.count = 0

    def beat(self) -> None:
        try:
            text, prefix = str(self.text()), TASK or self.prefix
            if prefix and not text.startswith(prefix):
                text = f"{prefix}: {text}"
            _swarm("heartbeat", ROLE, text[:160], "--runner")     # a runner's beat, not the chat's own (D-223)
            self.count += 1
        except Exception:                                 # a heartbeat that fails never ends a benchmark
            pass

    def _loop(self) -> None:
        while not self.stop.wait(HEARTBEAT_S):
            self.beat()

    def __enter__(self) -> "Beat":
        if self.enabled:
            self.beat()
            self.thread = threading.Thread(target=self._loop, name="heartbeat", daemon=True)
            self.thread.start()
        return self

    def __exit__(self, *_exc) -> None:
        self.stop.set()
        if self.thread is not None:
            self.thread.join(timeout=30)


# --------------------------------------------------------------------------------------------- rows
class Bench:
    """Where a benchmark lives: the normal one, or the holdout one of the final evaluation."""

    def __init__(self, final_holdout: bool = False):
        self.final = final_holdout
        self.manifest_path = HOLDOUT_MANIFEST if final_holdout else MANIFEST
        self.baseline = (HOLDOUT_RESULTS / "baseline") if final_holdout else BASELINE
        self.runs = (HOLDOUT_RESULTS / "runs") if final_holdout else RUNS
        self.judge = (HOLDOUT_RESULTS / "judge") if final_holdout else JUDGE
        self.engine_root = ROOT              # where `python -m pcbx ...` is started: the tree, or a snapshot of it
        self.env = dict(os.environ)
        self.env["PYTHONIOENCODING"] = "utf-8"
        # a row that dies in native code (exit code 0xC0000005, seen by BUILDER-A on 2026-12-01 with an empty stderr)
        # leaves the Python stack of every thread in its output: the same as `python -X faulthandler`, without
        # changing the command line of INTERFACES 5.9
        self.env["PYTHONFAULTHANDLER"] = "1"
        # every step of a row, and through it the engine and the judge, names the file the processes it starts are
        # written into: the one the caller named (PCBX_PIDS_FILE), else the runner's own in its scratch folder
        self.env[PIDS_ENV] = os.environ.get(PIDS_ENV) or str(SCRATCH / "pids.txt")
        for key in (TRY_ENV, "PCBX_IMPROVEMENTS_FILE"):        # a loop run sets PCBX_TRY itself (benchmark(try_id=...));
            self.env.pop(key, None)                             # nothing of the caller's shell leaks into a run
        if final_holdout:
            self.env.update(PCBX_FINAL_HOLDOUT="1", PCBX_BENCH_MANIFEST=str(self.manifest_path),
                            PCBX_BASELINE_DIR=str(self.baseline))
        else:
            for key in ("PCBX_FINAL_HOLDOUT", "PCBX_BENCH_MANIFEST", "PCBX_BASELINE_DIR"):
                self.env.pop(key, None)

    def rows(self) -> List[dict]:
        """Every row of the benchmark: v1's manifest and, behind its rows, bench/manifest_v2.json - the order
        bench/score.py reads them in. The final evaluation has its one manifest."""
        data = read_json(self.manifest_path)
        if not data:
            raise SystemExit(f"no benchmark manifest {relative(self.manifest_path)}")
        rows = list(data["rows"])
        if not self.final:
            rows += (read_json(MANIFEST_V2) or {}).get("rows", [])
        return rows

    def row_set(self, name: str) -> List[dict]:
        """The rows of a set of bench/sets.json, in the SET's OWN ORDER (K-003): a run starts its rows in the order
        it is given them, and the quick set is written longest first so that four rows side by side end together.
        A set written in the manifests' order runs in it."""
        sets = read_json(SETS) or {}
        wanted = sets.get(name)
        if not isinstance(wanted, list) or not wanted:
            known = ", ".join(sorted(key for key, value in sets.items() if isinstance(value, list) and value))
            raise SystemExit(f"no set {name!r} with rows in {relative(SETS)} (sets with rows: {known or 'none'})")
        by_id = {row["id"]: row for row in self.select(rows=",".join(wanted))}      # an unknown row is an error there
        return [by_id[row_id] for row_id in dict.fromkeys(wanted)]

    def select(self, rows: Optional[str] = None, stage: Optional[str] = None, tier: Optional[int] = None,
               boards: Optional[List[str]] = None) -> List[dict]:
        chosen = self.rows()
        if rows:
            wanted = [name.strip() for name in rows.split(",") if name.strip()]
            known = {row["id"] for row in chosen}
            unknown = [name for name in wanted if name not in known]
            if unknown:
                raise SystemExit(f"no benchmark row {unknown[0]!r} ({relative(self.manifest_path)})")
            chosen = [row for row in chosen if row["id"] in wanted]
        if boards:
            chosen = [row for row in chosen if row["board"] in boards or row["id"] in boards]
        if stage:
            chosen = [row for row in chosen if row["stage"] == stage]
        if tier:
            chosen = [row for row in chosen if row["tier"] == tier]
        return chosen


def is_full(bench: Bench, rows: List[dict]) -> bool:
    return {row["id"] for row in rows} == {row["id"] for row in bench.rows()}


# --------------------------------------------------------------------------------------------- processes
def note_pid(pid: int, what: str, command, env: Optional[dict]) -> None:
    """One line for a process the runner starts, into the file `env[PCBX_PIDS_FILE]` names: the time, the id of the
    new process, the id of this process, what it is, its command line - tab-separated, the format of
    pcbx.kicad.note_pid (the owner's rule of 2026-12-02 09:13). Without the variable nothing is written, and a file
    that cannot be written stops no run."""
    target = (env or {}).get(PIDS_ENV)
    if not target:
        return
    try:
        line = "\t".join([time.strftime("%Y-%m-%dT%H:%M:%S"), str(int(pid)), str(os.getpid()),
                          " ".join(str(what).split()), " ".join(" ".join(str(part) for part in command).split())[:300]])
        with open(target, "a", encoding="utf-8") as handle:
            handle.write(line + "\n")
    except (OSError, ValueError):
        pass


# A step and what it started (DECISIONS.md D-209, the owner's rule of 2026-12-02 09:13): a process is ended only by
# the job that started it, through a handle that job holds. What a step STARTED is not looked up through parent ids
# (Windows gives process ids out again): the step is put into a Windows job object of its own when it is started, and
# ending the job ends exactly the step and its descendants. `_job_kernel`, `job_for_child`, `end_child` and `close_job`
# are COPIES of the four functions of pcbx/kicad.py (80258855d932): the runner does not import the engine it measures.
_JOB_KERNEL = None
CREATE_SUSPENDED = 0x00000004


def _job_kernel():
    """kernel32 with the four job calls declared (Windows only)."""
    global _JOB_KERNEL
    if _JOB_KERNEL is None:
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
        _JOB_KERNEL = kernel
    return _JOB_KERNEL


def job_for_child(process: subprocess.Popen) -> Optional[int]:
    """Put a child this process has JUST started into a Windows job object of its own. Returns the job's handle, or
    None where there is none (not Windows, the child has ended already, the system refused). Everything the child
    starts from then on is in that job."""
    if os.name != "nt":
        return None
    try:
        kernel = _job_kernel()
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
    """End a child of this process: with a job (job_for_child) the child and everything it started, without one the
    child alone. Always through a handle this process holds - never through a name, a window title or a parent id,
    and no process is looked up. True when the whole job was ended."""
    if job:
        try:
            if _job_kernel().TerminateJobObject(job, 1):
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
            _job_kernel().CloseHandle(job)
        except OSError:
            pass


def _let_run(process: subprocess.Popen) -> bool:
    """Let a process run that was created suspended (every thread of it; ntdll's NtResumeProcess on the handle the
    runner holds)."""
    try:
        import ctypes
        from ctypes import wintypes
        ntdll = ctypes.WinDLL("ntdll")
        ntdll.NtResumeProcess.restype = ctypes.c_long
        ntdll.NtResumeProcess.argtypes = [wintypes.HANDLE]
        return ntdll.NtResumeProcess(int(process._handle)) == 0
    except (OSError, AttributeError, TypeError, ValueError):
        return False


def start_in_job(command, creationflags: int = 0, **popen) -> Tuple[subprocess.Popen, Optional[int]]:
    """Start a step of the runner in a job object of its own -> (the process, the job's handle or None).

    The step is created SUSPENDED, put into the new job, and only then let run. A job taken right after an ordinary
    start would come too late for the rows: `.venv\\Scripts\\python.exe` is a small launcher that starts the real
    interpreter within milliseconds, and a child started before the job was made is not in it - the row's own
    python would then outlive the end of its job. Where the suspended start does not work (not Windows; the system
    refuses) the step is started the ordinary way and the job is taken directly afterwards, as pcbx.kicad does."""
    if os.name == "nt":
        process = subprocess.Popen(command, creationflags=creationflags | CREATE_SUSPENDED, **popen)
        job = job_for_child(process)
        if _let_run(process):
            return process, job
        end_child(process, job)                              # it never ran: nothing of it is left
        close_job(job)
        try:
            process.wait(timeout=30)
        except subprocess.TimeoutExpired:
            pass
    process = subprocess.Popen(command, creationflags=creationflags, **popen)
    return process, job_for_child(process)


def end_process_tree(process: subprocess.Popen, job: Optional[int] = None) -> None:
    """End a step the runner started, with everything it started (KiCad, Java ...): through the job object the step
    was put into when it was started (start_in_job), else the step alone through its own handle. No process is
    looked up and nothing but the runner's own step is ever ended (D-209)."""
    if process.poll() is not None:
        return
    end_child(process, job)
    try:
        process.wait(timeout=30)
    except subprocess.TimeoutExpired:
        process.kill()


def process_tree(pid: int) -> List[str]:
    """The names of the processes below `pid` (its children and theirs), asked just before a run is ended at its
    limit: what was still working - KiCad's Python, kicad-cli, java - is the first clue to a row that hangs.
    Only what the process started (tree_processes): never a program that merely carries its id as a parent id."""
    return sorted(entry["name"] for entry in tree_processes(pid)[1:])


# --------------------------------------------------------------------------------------------- memory of a row (K-216)
def _windows_memory_api():
    """The calls of kernel32 / psapi the memory watch needs, with their argument types (64-bit handles)."""
    import ctypes
    from ctypes import wintypes

    class ProcessEntry(ctypes.Structure):
        _fields_ = [("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD), ("th32ProcessID", wintypes.DWORD),
                    ("th32DefaultHeapID", ctypes.c_size_t), ("th32ModuleID", wintypes.DWORD),
                    ("cntThreads", wintypes.DWORD), ("th32ParentProcessID", wintypes.DWORD),
                    ("pcPriClassBase", ctypes.c_long), ("dwFlags", wintypes.DWORD), ("szExeFile", ctypes.c_char * 260)]

    class MemoryCounters(ctypes.Structure):
        _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD), ("PeakWorkingSetSize", ctypes.c_size_t),
                    ("WorkingSetSize", ctypes.c_size_t), ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaPagedPoolUsage", ctypes.c_size_t), ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaNonPagedPoolUsage", ctypes.c_size_t), ("PagefileUsage", ctypes.c_size_t),
                    ("PeakPagefileUsage", ctypes.c_size_t)]

    class MemoryStatus(ctypes.Structure):
        _fields_ = [("dwLength", wintypes.DWORD), ("dwMemoryLoad", wintypes.DWORD),
                    ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                    ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                    ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                    ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    kernel.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
    kernel.Process32First.argtypes = [wintypes.HANDLE, ctypes.POINTER(ProcessEntry)]
    kernel.Process32Next.argtypes = [wintypes.HANDLE, ctypes.POINTER(ProcessEntry)]
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel.K32GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(MemoryCounters), wintypes.DWORD]
    kernel.GlobalMemoryStatusEx.argtypes = [ctypes.POINTER(MemoryStatus)]
    kernel.GetProcessTimes.argtypes = [wintypes.HANDLE] + [ctypes.POINTER(wintypes.FILETIME)] * 4
    return ctypes, kernel, ProcessEntry, MemoryCounters, MemoryStatus


_MEMORY_API = None


def _memory_api():
    global _MEMORY_API
    if _MEMORY_API is None:
        _MEMORY_API = _windows_memory_api()
    return _MEMORY_API


def process_table() -> Dict[int, Tuple[int, str]]:
    """{process id: (the id Windows keeps as its parent, the name of its program)} of every process of the PC, from
    one snapshot of the system. The parent id is the id the STARTER had - see tree_processes for what it is worth."""
    if os.name != "nt":
        return {}
    ctypes, kernel, ProcessEntry, _counters, _status = _memory_api()
    snapshot = kernel.CreateToolhelp32Snapshot(0x00000002, 0)                 # TH32CS_SNAPPROCESS
    if not snapshot or snapshot == ctypes.c_void_p(-1).value:
        return {}
    table: Dict[int, Tuple[int, str]] = {}
    try:
        entry = ProcessEntry()
        entry.dwSize = ctypes.sizeof(ProcessEntry)
        found = kernel.Process32First(snapshot, ctypes.byref(entry))
        while found:
            table[int(entry.th32ProcessID)] = (int(entry.th32ParentProcessID),
                                               entry.szExeFile.decode("mbcs", errors="replace"))
            found = kernel.Process32Next(snapshot, ctypes.byref(entry))
    finally:
        kernel.CloseHandle(snapshot)
    return table


def process_created(pid: int) -> Optional[int]:
    """When a process was created, as Windows counts it (100 ns steps since 1601); None when the process is gone or
    cannot be asked. Together with the id this names ONE process: an id alone is given to a new process as soon as
    its owner has ended."""
    if os.name != "nt":
        return None
    from ctypes import wintypes
    ctypes, kernel, _entry, _counters, _status = _memory_api()
    handle = kernel.OpenProcess(0x1000, False, int(pid))                     # QUERY_LIMITED_INFORMATION
    if not handle:
        return None
    try:
        times = [wintypes.FILETIME() for _ in range(4)]
        if not kernel.GetProcessTimes(handle, *[ctypes.byref(moment) for moment in times]):
            return None
        return (int(times[0].dwHighDateTime) << 32) | int(times[0].dwLowDateTime)
    finally:
        kernel.CloseHandle(handle)


def working_set_mb(pid: int) -> float:
    """The working set (physical memory in use) of one process in MB; 0.0 when it is gone or cannot be asked."""
    if os.name != "nt":
        return 0.0
    ctypes, kernel, _entry, MemoryCounters, _status = _memory_api()
    handle = kernel.OpenProcess(0x1000 | 0x0010, False, int(pid))            # QUERY_LIMITED_INFORMATION | VM_READ
    if not handle:
        handle = kernel.OpenProcess(0x1000, False, int(pid))
    if not handle:
        return 0.0
    try:
        counters = MemoryCounters()
        counters.cb = ctypes.sizeof(MemoryCounters)
        if not kernel.K32GetProcessMemoryInfo(handle, ctypes.byref(counters), counters.cb):
            return 0.0
        return counters.WorkingSetSize / (1024.0 * 1024.0)
    finally:
        kernel.CloseHandle(handle)


def free_memory_mb() -> Optional[float]:
    """The free physical memory of the PC in MB (what Windows calls available); None when it cannot be asked."""
    if os.name != "nt":
        return None
    ctypes, kernel, _entry, _counters, MemoryStatus = _memory_api()
    status = MemoryStatus()
    status.dwLength = ctypes.sizeof(MemoryStatus)
    if not kernel.GlobalMemoryStatusEx(ctypes.byref(status)):
        return None
    return status.ullAvailPhys / (1024.0 * 1024.0)


def tree_processes(pid: int, table: Optional[Dict[int, Tuple[int, str]]] = None,
                   created: Optional[int] = None) -> List[dict]:
    """The process `pid` and everything it started (its children and theirs): [{"pid", "name", "mb"}], the process
    itself first. Empty when the process is gone.

    Windows keeps for a process only the ID its starter had, and gives the id of an ended process to a new one. A
    program whose starter has ended - every background job on this PC: the shell that started it is gone - is
    therefore listed "below" whichever new process gets that id, although that process never started it (measured
    2026-12-01 with processes of my own, tmp/checker-b/k216_pid_reuse.py: one new process in 54 got such an id and
    its tree read 48 MB where it held 5 MB). A program that was running BEFORE the process existed cannot have
    been started by it: a process counts as below another only when it was created at or after it. A process
    whose creation time cannot be read is not counted (it could not be measured either).
    `created`: the creation time of `pid` taken earlier (when a step was registered) - if the id has passed to
    another process since, the tree is empty.
    A process whose own starter has ended is not found below its starter's starter (Windows keeps only the id)."""
    table = process_table() if table is None else table
    born = process_created(pid)
    if born is None or (created is not None and born != created):
        return []
    below: Dict[int, List[int]] = {}
    for child, (parent, _name) in table.items():
        below.setdefault(parent, []).append(child)
    found, stack, seen = [], [(int(pid), born)], {int(pid)}
    while stack:
        current, current_born = stack.pop()
        found.append({"pid": current, "name": (table.get(current) or (0, "?"))[1],
                      "mb": round(working_set_mb(current), 1)})
        for child in below.get(current, []):
            if child in seen:
                continue
            child_born = process_created(child)
            if child_born is None or child_born < current_born:      # gone, not readable, or older than its "parent"
                continue
            seen.add(child)
            stack.append((child, child_born))
    return found


def tree_memory_mb(pid: int, table: Optional[Dict[int, Tuple[int, str]]] = None,
                   created: Optional[int] = None) -> float:
    """The working sets of a process and of everything it started (tree_processes), added up, in MB."""
    return sum(entry["mb"] for entry in tree_processes(pid, table, created))


class RowMemory:
    """What the memory watch learnt about one row: the largest process tree of any of its steps. A number for the
    report - nothing is done with it (v2: no memory rule)."""

    def __init__(self, row_id: str):
        self.row = row_id
        self.peak_mb: Optional[float] = None
        self.peak_step: Optional[str] = None

    def note(self, title: str, info: dict) -> None:
        peak = info.get("peak_mb")
        if peak is not None and (self.peak_mb is None or peak > self.peak_mb):
            self.peak_mb, self.peak_step = peak, title


_ROW = threading.local()                 # the row whose steps the current thread is running (run_row sets it)
MEMORY: Optional["MemoryWatch"] = None    # the watch of the run that is going in this process


@contextlib.contextmanager
def row_memory(row_id: str):
    """Everything `run_logged` starts in this thread inside the block belongs to the row `row_id`."""
    previous = getattr(_ROW, "current", None)
    _ROW.current = RowMemory(row_id)
    try:
        yield _ROW.current
    finally:
        _ROW.current = previous


class MemoryWatch:
    """One thread per run. Every MEMORY_SAMPLE_S seconds it measures the process tree of every step that is running
    for a row of the run - the row's python, its KiCad jobs, an external router - and the free physical memory of
    the PC.

    IT MEASURES AND DOES NOTHING ELSE (pcbx v2, task K-006; the owner's order: no memory gate, no cap, no low-memory
    end). The peak of every row goes to row.json (`peak_memory_mb`, `peak_memory_step`) and to run.json; the least
    free memory of the PC seen during the run goes to run.json. Whatever the readings say, no step is ended, delayed
    or refused: the watch has no limit, holds no handle of a step and has no way to end one.

    WHAT COUNTS AS A ROW'S TREE: the step's process and what it started (tree_processes) - the process is named by
    its id AND its creation time, taken when the step is registered, so that neither a program that only carries
    an old parent id nor a later owner of the id is ever counted to a row.
    THE READINGS come from four functions of this module - process_table(), tree_processes(), free_memory_mb(),
    process_created(); a test hands the watch its readings by replacing them (bench/tests)."""

    def __init__(self):
        self.lock = threading.Lock()
        self.steps: Dict[int, dict] = {}
        self.rows: Dict[str, dict] = {}
        self.free_min_mb: Optional[float] = None
        self.samples = 0
        self.started = now()
        self._next_key = 0
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None

    def __enter__(self) -> "MemoryWatch":
        global MEMORY
        MEMORY = self
        if MEMORY_SAMPLE_S > 0 and os.name == "nt":
            self._thread = threading.Thread(target=self._loop, name="memory watch", daemon=True)
            self._thread.start()
        return self

    def __exit__(self, *_exc) -> None:
        global MEMORY
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=30)
        if MEMORY is self:
            MEMORY = None

    def _loop(self) -> None:
        while not self._stop.wait(MEMORY_SAMPLE_S):
            try:
                self.sample()
            except Exception:                                # a measurement that fails must never end a run
                pass

    def register(self, row_id: str, title: str, pid: int) -> int:
        """A step of a row has been started: its process tree is measured from now on. The watch is given the id of
        the step and nothing it could end the step through."""
        created = process_created(pid)       # the caller still holds the process: the id is the step's own
        with self.lock:
            self._next_key += 1
            self.steps[self._next_key] = {"row": row_id, "title": title, "pid": int(pid), "created": created,
                                          "peak_mb": None, "now_mb": 0.0}
            return self._next_key

    def unregister(self, key: int) -> dict:
        """The step is over: one last measurement is not possible (the process is gone); what was seen is returned."""
        with self.lock:
            step = self.steps.pop(key, None) or {}
            row = self.rows.setdefault(step.get("row", "?"), {"peak_mb": None, "step": None})
            if step.get("peak_mb") is not None and (row["peak_mb"] is None or step["peak_mb"] > row["peak_mb"]):
                row.update(peak_mb=step["peak_mb"], step=step.get("title"))
        return {"peak_mb": step.get("peak_mb")}

    def sample(self) -> None:
        """One measurement: the tree of every step that is running, and the free memory of the PC. Nothing follows
        from either number."""
        table = process_table()
        free = free_memory_mb()
        with self.lock:
            steps = list(self.steps.values())
        for step in steps:
            processes = tree_processes(step["pid"], table, step["created"])
            size = round(sum(entry["mb"] for entry in processes), 1)
            with self.lock:
                step["now_mb"] = size
                if step["peak_mb"] is None or size > step["peak_mb"]:
                    step["peak_mb"] = size
        self.samples += 1
        if free is not None and (self.free_min_mb is None or free < self.free_min_mb):
            self.free_min_mb = round(free, 1)

    def summary(self) -> dict:
        """The block `memory` of run.json: what was measured. There is no limit in it, because nothing is acted on."""
        with self.lock:
            peaks = {row: entry["peak_mb"] for row, entry in sorted(self.rows.items()) if entry["peak_mb"] is not None}
        top = max(peaks, key=lambda row: peaks[row]) if peaks else None
        return {"sample_s": MEMORY_SAMPLE_S, "samples": self.samples,
                "peak_memory_mb": peaks[top] if top is not None else None, "peak_row": top, "rows_peak_mb": peaks,
                "free_min_mb": self.free_min_mb, "measured": os.name == "nt" and MEMORY_SAMPLE_S > 0,
                "acts": "none: measured for the report only - no gate, no cap, no limit, no emergency stop"}


def run_logged(command: List[str], log_path: Path, title: str, timeout: Optional[float], env: dict,
               cwd: Optional[Path] = None, facts: Optional[dict] = None) -> Tuple[Optional[int], float, bool]:
    """Run a command from the ES folder (or from `cwd`: the snapshot a run is executed from); its output goes to
    a file beside the log and its tail into the log.
    Returns (exit code or None when ended, wall-clock seconds, ended at the time limit). When the command is ended
    at its limit, `facts["alive_at_limit"]` gets the names of the processes that were still running below it.
    Inside `row_memory(row)` of a run with a memory watch the process tree of the command is measured (for the
    report: nothing is ended because of it). The command's stdin is closed."""
    log_path.parent.mkdir(parents=True, exist_ok=True)
    output_path = log_path.with_name(log_path.stem + f".{title.split()[0]}.out")
    folder = Path(cwd) if cwd is not None else ROOT
    started = time.time()
    timed_out = False
    alive: List[str] = []
    watch, of_row, memory = MEMORY, getattr(_ROW, "current", None), {}
    with open(output_path, "w", encoding="utf-8", errors="replace") as output:
        process, job = start_in_job(command, cwd=str(folder), stdin=NO_INPUT, stdout=output,
                                    stderr=subprocess.STDOUT, env=env, creationflags=NO_WINDOW | NEW_GROUP)
        note_pid(process.pid, f"{of_row.row}: {title}" if of_row is not None else title, command, env)
        key = (watch.register(of_row.row, title, process.pid)
               if watch is not None and of_row is not None else None)
        try:
            code: Optional[int] = process.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            timed_out = True
            alive = process_tree(process.pid)
            if facts is not None:
                facts["alive_at_limit"] = alive
            end_process_tree(process, job)
            code = None
        finally:
            if key is not None:
                memory = watch.unregister(key)
                of_row.note(title, memory)
            close_job(job)                       # the handle goes back; a step that ended by itself is not touched
    seconds = time.time() - started
    try:
        text = output_path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        text = ""
    with open(log_path, "a", encoding="utf-8") as log:
        log.write(f"--- {now()} {title}" + (f"  (in {relative(folder)})" if folder != ROOT else "") + "\n"
                  f"$ {' '.join(relative(part) if os.sep in part else part for part in command)}\n")
        log.write(text[-LOG_TAIL:].rstrip() + "\n")
        log.write(f"--- exit {code if not timed_out else 'ENDED at the time limit + grace'}, {seconds:.1f} s"
                  + (f"; still running below it: {', '.join(alive) or 'nothing'}" if timed_out else "")
                  + (f"; process tree at most {memory['peak_mb']:.0f} MB" if memory.get("peak_mb") is not None else "")
                  + "\n")
    try:
        output_path.unlink()
    except OSError:
        pass
    return code, seconds, timed_out


# --------------------------------------------------------------------------------------------- one row
def copy_stage(row: dict, target: Path) -> Path:
    """Step 1: the frozen stage folder of the row as a working copy. Returns the board path of the copy."""
    source = (ROOT / row["input"]).parent
    if target.exists():
        remove_tree(target)
    shutil.copytree(source, target)
    return target / Path(row["input"]).name


def input_changes(row: dict, in_dir: Path) -> List[str]:
    """Files of the working copy in in/ that are not the frozen files of the row any more ("changed: x",
    "removed: x"), and files that were written beside them ("added: x"). The engine works on a copy of its own
    (HR-OUT-01): anything listed here is a finding, reported with the row."""
    stage = (ROOT / row["input"]).parent
    expected = {}
    for item in row.get("files", []):
        try:
            expected[(ROOT / item["path"]).relative_to(stage).as_posix()] = item["sha256"]
        except ValueError:
            continue
    in_dir = Path(in_dir)
    present = {path.relative_to(in_dir).as_posix(): path for path in in_dir.rglob("*") if path.is_file()}
    found = []
    for name, digest in sorted(expected.items()):
        path = present.get(name)
        if path is None:
            found.append(f"removed: {name}")
        elif sha256_of(path) != digest:
            found.append(f"changed: {name}")
    found += [f"added: {name}" for name in sorted(set(present) - set(expected))]
    return found


def engine_command(row: dict, in_dir: Path, out_dir: Path, backend: Optional[str], seed: Optional[int]) -> List[str]:
    stem = Path(row["input"]).stem
    project = in_dir / f"{stem}.kicad_pro"
    target = project if project.is_file() else in_dir / f"{stem}.kicad_pcb"
    command = [PYTHON, "-m", "pcbx", "route" if row["stage"] == "route" else "all", str(target),
               "--out", str(out_dir), "--time-limit", str(int(row["time_limit_s"]))]
    if backend and row["stage"] == "route":
        command += ["--backend", backend]
    if seed is not None and row["stage"] == "route":
        command += ["--seed", str(seed)]
    return command


def judge_inputs(bench: Bench, row: dict) -> Optional[Tuple[Path, Path]]:
    classes = bench.judge / row["board"] / "classes.json"
    currents = bench.judge / row["board"] / "currents.json"
    return (classes, currents) if classes.is_file() and currents.is_file() else None


def judge_make_command(row: dict, out_dir: Path) -> List[str]:
    """CHECKER-V's ONE command that makes the judge inputs of a board from its human original (task K-203):
    classes.json, currents.json, planes.json, pins.json, profile.json and judge.json in `out_dir`. Exit code 0 made,
    1 made with findings (they are in judge.json), 2 not made. It prints counts and hashes only."""
    return [PYTHON, "-m", "pcbx.checker.judge", "make", str(ROOT / row["reference"]), "--name", row["board"],
            "--out", str(out_dir)]


def make_judge_inputs(bench: Bench, rows: List[dict], run_dir: Path, heartbeat: bool = True) -> dict:
    """The judge inputs of every board of `rows`, each made by `judge_make_command` from the human original of the
    board, in the state the run executes (the command is started in bench.engine_root with the environment of the
    run). This is what the final evaluation does for its two boards, which nobody has looked at (task K-214,
    ACCEPTANCE 5): results/holdout/judge/<board>/.

    Nothing is asked of anybody and nothing is repaired: a board whose files were not made (exit code 2, or a file
    missing) is tried once more and then left without judge inputs - its rows are scored without a check.json
    (E = 0, C = 0), and that is said here, in run.json ("prepared") and in the marker of the final evaluation.
    Returns {"boards": {board: what happened}, "made": [...], "with_findings": [...], "not_made": [...],
    "seconds"}."""
    first: Dict[str, dict] = {}
    for row in rows:
        first.setdefault(row["board"], row)
    boards: Dict[str, dict] = {}
    started = time.time()
    with Beat(lambda: f"judge inputs made for {len(boards)}/{len(first)} boards", enabled=heartbeat,
              prefix=run_dir.name):
        for board, row in first.items():
            out_dir = bench.judge / board
            log = run_dir / "judge_inputs" / f"{board}.log.txt"
            record: dict = {"exit_code": None, "seconds": 0.0, "tries": 0, "made": False, "ended_at_limit": False}
            files: Dict[str, str] = {}
            for attempt in range(1, JUDGE_MAKE_TRIES + 1):
                code, seconds, ended = run_logged(judge_make_command(row, out_dir), log, f"judge inputs of {board}",
                                                  JUDGE_MAKE_S, bench.env, cwd=bench.engine_root)
                files = {name: sha256_of(out_dir / name) for name in JUDGE_FILES if (out_dir / name).is_file()}
                record.update(exit_code=code, seconds=round(record["seconds"] + seconds, 1), tries=attempt,
                              ended_at_limit=bool(ended),
                              made=code in (0, 1) and all(name in files for name in JUDGE_FILES))
                if record["made"]:
                    break
            how = read_json(out_dir / "judge.json") or {}
            problems = [str(problem)[:240] for problem in (how.get("problems") or [])]
            record.update(files=files, findings=bool(record["made"] and (record["exit_code"] == 1 or problems)),
                          problems=len(problems), first_problems=problems[:5],
                          pad_differences=how.get("pad_differences"), log=relative(log))
            boards[board] = record
            if not record["made"]:
                said = (f"NOT MADE (exit code {record['exit_code']}"
                        + (", ended at its time limit" if record["ended_at_limit"] else "")
                        + f", {record['tries']} tries): its rows are scored without a check.json (E = 0, C = 0)")
            elif record["findings"]:
                said = (f"made WITH FINDINGS (exit code {record['exit_code']}, {len(problems)} problems in "
                        f"{relative(out_dir / 'judge.json')})")
            else:
                said = f"made ({len(files)} files)"
            print(f"  judge inputs of {board:28s} {said}  {record['seconds']} s", flush=True)
    return {"boards": boards, "made": [name for name, record in boards.items() if record["made"]],
            "with_findings": [name for name, record in boards.items() if record["findings"]],
            "not_made": [name for name, record in boards.items() if not record["made"]],
            "seconds": round(time.time() - started, 1), "command": "python -m pcbx.checker.judge make "
            "<human original> --name <board> --out <judge folder of the run>/<board>"}


def check_command(bench: Bench, row: dict, board: Path, out_dir: Path, before: Optional[Path], module: str) -> Optional[List[str]]:
    inputs = judge_inputs(bench, row)
    if inputs is None:
        return None
    command = [PYTHON, "-m"] + (["pcbx", "check"] if module == "pcbx" else ["pcbx.checker"])
    command += [str(board), "--classes", str(inputs[0]), "--currents", str(inputs[1]), "--out", str(out_dir)]
    reference = bench.baseline / row["id"] / "check.json"
    if reference.is_file() and before is not None:
        command += ["--reference", str(reference)]
    if before is not None:
        command += ["--before", str(before)]
    return command


def run_check(bench: Bench, row: dict, board: Path, out_dir: Path, before: Optional[Path], log: Path) -> Optional[Path]:
    """Step 3. Returns the path of check.json, or None when there are no judge inputs or the checker did not run."""
    check_path = out_dir / "check.json"
    if check_path.exists():
        remove_file(check_path)                  # never score with a check.json the engine left behind
    if judge_inputs(bench, row) is None:
        with open(log, "a", encoding="utf-8") as handle:
            handle.write(f"--- {now()} check skipped: no judge inputs in {relative(bench.judge / row['board'])}\n")
        return None
    for module in ("pcbx", "pcbx.checker"):
        command = check_command(bench, row, board, out_dir, before, module)
        code, _seconds, _ended = run_logged(command, log, f"check ({module})", 3600, bench.env, cwd=bench.engine_root)
        if code in (0, 1) and check_path.is_file():
            return check_path
        if check_path.exists():
            remove_file(check_path)
    return None


def csv_counts(path: Path, columns: Tuple[str, ...], names: Optional[str] = None) -> Optional[dict]:
    """{"rows": n, "by_<column>": {value: count}} of a CSV of a run folder (and under "names" the values of the
    column `names`, at most 300); None when the file is not there."""
    if not Path(path).is_file():
        return None
    counts: dict = {"rows": 0}
    counts.update({f"by_{column}": {} for column in columns})
    if names:
        counts["names"] = []
    try:
        with open(path, newline="", encoding="utf-8-sig", errors="replace") as handle:
            for line in csv.DictReader(handle):
                counts["rows"] += 1
                for column in columns:
                    value = (line.get(column) or "").strip() or "(empty)"
                    counts[f"by_{column}"][value] = counts[f"by_{column}"].get(value, 0) + 1
                if names and len(counts["names"]) < 300:
                    counts["names"].append((line.get(names) or "").strip())
    except (OSError, csv.Error, UnicodeError) as error:
        counts["error"] = f"{type(error).__name__}: {str(error)[:120]}"
    return counts


def engine_facts(out_dir: Path) -> dict:
    """What the engine says about its own run - run.json, open_nets.csv, deviations.csv of the run folder
    (INTERFACES 5.6) - in the form row.json keeps, so that it outlives the cleaning of out/. Nothing here is a
    judgement: the weakness report counts it, the score never reads it."""
    facts: dict = {}
    run = read_json(Path(out_dir) / "run.json")
    if isinstance(run, dict):
        engine = {key: run.get(key) for key in ("command", "backend", "seed", "seconds", "exit_code", "connections_total",
                                                "connections_open", "deviations", "improvements", "versions")
                  if key in run}
        engine["nets_open"] = len(run.get("nets_open") or [])
        gate = run.get("gate")
        if isinstance(gate, dict):
            engine["gate"] = {"ok": gate.get("ok"), "breaks": [str((entry or {}).get("rule")) for entry in
                                                               (gate.get("breaks") or [])][:10]}
        elif gate is not None:
            engine["gate"] = str(gate)[:60]
        failed = run.get("backend_failed")
        if isinstance(failed, list) and failed:
            # K-039 (B-335): a backend whose PROGRAM CRASHED - the row was measured without it. The key stands only
            # where one crashed; compare_runs names such a row in its cautions
            engine["backend_failed"] = [{"name": str((entry or {}).get("name")), "exit": (entry or {}).get("exit"),
                                         "last": str((entry or {}).get("last") or "")[:200]}
                                        for entry in failed[:8] if isinstance(entry, dict)]
        facts["engine"] = engine
    open_nets = csv_counts(Path(out_dir) / "open_nets.csv", ("blocker_class", "class"), names="net")
    if open_nets is not None:
        facts["open_nets"] = open_nets
    deviations = csv_counts(Path(out_dir) / "deviations.csv", ("kind", "stage", "recovery_step"))
    if deviations is not None:
        facts["deviations"] = deviations
    return facts


def rows_without_a_backend(folder: Path, rows: List[dict]) -> Dict[str, List[str]]:
    """K-039 (B-335): the rows of a run folder that were MEASURED WITHOUT A BACKEND whose program crashed - run.json's
    `backend_failed`, as row.json keeps it (`engine_facts`) - {row id: [the backends' names]}; {} where none did."""
    found: Dict[str, List[str]] = {}
    for row in rows:
        failed = ((read_json(Path(folder) / row["id"] / "row.json") or {}).get("engine") or {}).get("backend_failed") or []
        names = sorted({str(entry.get("name")) for entry in failed if isinstance(entry, dict)})
        if names:
            found[row["id"]] = names
    return found


def score_command(row: dict, board: Path, check: Optional[Path], seconds: Optional[float], out: Path, human: bool) -> List[str]:
    if human:
        command = [PYTHON, str(HERE / "score.py"), "human", row["id"]]
    else:
        command = [PYTHON, str(HERE / "score.py"), "row", row["id"], "--board", str(board)]
        if seconds is not None:
            command += ["--seconds", f"{seconds:.1f}"]
    if check is not None:
        command += ["--check", str(check)]
    return command + ["--out", str(out)]


def cap_of_score(score: Optional[dict]) -> Optional[dict]:
    """{"unconnected_full", "open_true": None, "errors_at_cap": [types]} for a score.json whose lists are at a cap of
    KiCad's report (ACCEPTANCE_NOTES N-018) - None when nothing is at a cap."""
    score = score or {}
    counts = dict(score.get("drc_errors_not_scored") or {})
    counts.update(score.get("drc_errors_by_type") or {})
    kinds = sorted(kind for kind, count in counts.items() if isinstance(count, (int, float))
                   and count >= (CAP_CLEARANCE if kind == "clearance" else CAP_TYPE))
    full = (isinstance(score.get("unconnected"), (int, float)) and score["unconnected"] >= CAP_OPEN
            and score.get("unconnected_listed") is None)      # a row counted by KiCad's connectivity has no cap (K-007)
    if not full and not kinds:
        return None
    return {"unconnected_full": full, "open_true": None, "errors_at_cap": kinds}


def cap_facts(bench: Bench, score_path: Path, log: Optional[Path] = None) -> Optional[dict]:
    """cap_of_score() of a judged row; where the list of unconnected items is full, KiCad's own count of the open
    connections is made once (`python -m pcbx.checker.batch open-count` writes open_true.json beside the score) and
    read. That number is shown in the tables and messages; it is never scored."""
    cap = cap_of_score(read_json(score_path))
    if cap is None:
        return None
    if cap["unconnected_full"]:
        kept_path = Path(score_path).with_name("open_true.json")
        score = read_json(score_path) or {}
        kept = read_json(kept_path) or {}
        if kept.get("board_sha256") != score.get("board_sha256") or "open" not in kept:
            command = [PYTHON, "-m", "pcbx.checker.batch", "open-count", str(score_path)]
            if log is not None:
                run_logged(command, log, "open connections counted by KiCad's connectivity (the DRC list is full; "
                           "not scored)", 1800, bench.env, cwd=bench.engine_root)
            else:
                subprocess.run(command, cwd=str(bench.engine_root), env=bench.env, stdin=NO_INPUT, capture_output=True,
                               timeout=1800, creationflags=NO_WINDOW)
            kept = read_json(kept_path) or {}
        cap["open_true"] = kept.get("open")
    return cap


def run_caps(bench: Bench, run_dir: Path, rows: List[dict]) -> Dict[str, dict]:
    """{row id: cap facts} of the rows of a run whose lists are at a cap - what the summary carries under run.caps."""
    found: Dict[str, dict] = {}
    for row in rows:
        score_path = Path(run_dir) / row["id"] / "score.json"
        if score_path.is_file():
            cap = cap_facts(bench, score_path)
            if cap:
                found[row["id"]] = cap
    return found


def cap_text(row_id: str, cap: dict) -> str:
    """One row at a cap in words, for a message: what is full and what KiCad's connectivity counts."""
    parts = []
    if cap.get("unconnected_full"):
        parts.append(f"list of unconnected items full ({CAP_OPEN}); KiCad's connectivity counts "
                     + (str(cap["open_true"]) if cap.get("open_true") is not None else "? (not counted)")
                     + ", not scored")
    if cap.get("errors_at_cap"):
        parts.append("at least " + ", ".join(f"{CAP_CLEARANCE if kind == 'clearance' else CAP_TYPE} {kind}"
                                              for kind in cap["errors_at_cap"]))
    return f"{row_id}: " + "; ".join(parts)


def run_row(bench: Bench, run_dir: Path, row: dict, backend: Optional[str] = None, dry_run: bool = False,
            keep_work: bool = False, seed: Optional[int] = None) -> dict:
    """Steps 1 to 4 for one row. Returns a small record (the numbers are in score.json). The process tree of every
    step is measured by the memory watch of the run: `peak_memory_mb` and `peak_memory_step` in the record - numbers
    for the report; no row is ended, delayed or refused because of memory."""
    with row_memory(row["id"]) as memory:
        return _run_row(bench, run_dir, row, memory, backend, dry_run, keep_work, seed)


def _run_row(bench: Bench, run_dir: Path, row: dict, memory: RowMemory, backend: Optional[str], dry_run: bool,
             keep_work: bool, seed: Optional[int]) -> dict:
    row_dir = run_dir / row["id"]
    if row_dir.exists():
        remove_tree(row_dir)                  # a row run again in its folder: waits for a reader of the old files
    row_dir.mkdir(parents=True)
    log = row_dir / "log.txt"
    log.write_text(f"row {row['id']}  run {run_dir.name}  started {now()}\n", encoding="utf-8")
    in_dir, out_dir = row_dir / "in", row_dir / "out"
    input_board = copy_stage(row, in_dir)
    stem = input_board.stem
    result_board = out_dir / f"{stem}.kicad_pcb"
    record = {"row": row["id"], "exit_code": None, "seconds": None, "ended_at_limit": False, "board": False,
              "check": False, "scored": False}
    if dry_run:
        shutil.copytree(in_dir, out_dir)
        record.update(exit_code=0, seconds=0.0)
        with open(log, "a", encoding="utf-8") as handle:
            handle.write("--- dry run: the stripped input is taken as the result, no engine was started\n")
    else:
        command = engine_command(row, in_dir, out_dir, backend, seed)
        facts: dict = {}
        code, seconds, ended = run_logged(command, log, "pcbx " + ("route" if row["stage"] == "route" else "all"),
                                          row["time_limit_s"] + GRACE_S, bench.env, cwd=bench.engine_root, facts=facts)
        record.update(exit_code=code, seconds=round(seconds, 1), ended_at_limit=ended,
                      time_limit_s=row["time_limit_s"], over_limit=seconds > row["time_limit_s"])
        if ended:
            record["alive_at_limit"] = facts.get("alive_at_limit", [])   # what was still working when it was ended
        record.update(engine_facts(out_dir))
        changes = input_changes(row, in_dir)
        if changes:
            record["input_changed"] = changes[:20]
            with open(log, "a", encoding="utf-8") as handle:
                handle.write(f"--- FINDING (HR-OUT-01): the run touched its input folder: {len(changes)} files, "
                             f"{'; '.join(changes[:8])}\n--- in/ restored from the frozen stage folder\n")
            input_board = copy_stage(row, in_dir)             # `--before` is always the frozen input
        refused = out_dir / "REFUSED.md"
        if refused.is_file():                                 # exit code 3: the hard-rule gate refused the result
            try:
                record["refused"] = " ".join(refused.read_text(encoding="utf-8", errors="replace").split())[:300]
            except OSError:
                record["refused"] = "REFUSED.md could not be read"
    record["board"] = result_board.is_file()
    if record["board"]:
        check_path = run_check(bench, row, result_board, out_dir, input_board, log)
        record["check"] = check_path is not None
        score_path = row_dir / "score.json"
        command = score_command(row, result_board, check_path, record["seconds"], score_path, human=False)
        code, _seconds, _ended = run_logged(command, log, "score", 3600, bench.env)
        record["scored"] = code == 0 and score_path.is_file()
        if not record["scored"] and score_path.exists():
            remove_file(score_path)
        if record["scored"]:
            cap = cap_facts(bench, score_path, log)       # KiCad's lists are cut off: say so, count the open ones
            if cap:
                record["cap"] = cap
    else:
        with open(log, "a", encoding="utf-8") as handle:
            handle.write("--- no result board: the row has no score.json and counts 0\n")
    record["peak_memory_mb"] = None if memory.peak_mb is None else round(memory.peak_mb, 1)
    record["peak_memory_step"] = memory.peak_step
    if not keep_work:
        shutil.rmtree(in_dir, ignore_errors=True)            # a copy of the frozen input
        shutil.rmtree(out_dir / "work", ignore_errors=True)  # scratch of the run (INTERFACES 5.6)
        shutil.rmtree(out_dir / "check_work", ignore_errors=True)
    end_line(log, {"row": row["id"], "run": run_dir.name, "exit": record.get("exit_code"), "scored": bool(record.get("scored")),
                   "ended": "at its limit" if record.get("ended_at_limit") else None,
                   "fingerprint": getattr(bench, "judging", {})})
    write_json(row_dir / "row.json", record)                 # the row's end record: the LAST file it writes
    return record


# --------------------------------------------------------------------------------------------- a run
def acquire_lock(run_id: str) -> None:
    current = read_json(LOCK)
    if current and _alive(current.get("pid")):
        raise SystemExit(f"benchmark {current.get('run_id')} is running (pid {current.get('pid')}): one at a time")
    write_json(LOCK, {"run_id": run_id, "pid": os.getpid(), "started": now()})


def release_lock() -> None:
    remove_file(LOCK)


def _alive(pid) -> bool:
    """Is the process that wrote a lock still running? Asked of Windows for that ONE id - the process is opened for a
    question and its exit code read (STILL_ACTIVE); no list of processes is looked at and no other program is run."""
    if not pid:
        return False
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes
        _ctypes, kernel, _entry, _counters, _status = _memory_api()
        kernel.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
        handle = kernel.OpenProcess(0x1000, False, int(pid))                 # QUERY_LIMITED_INFORMATION
        if not handle:
            return False
        try:
            code = wintypes.DWORD()
            return bool(kernel.GetExitCodeProcess(handle, ctypes.byref(code))) and code.value == 259
        finally:
            kernel.CloseHandle(handle)
    try:
        os.kill(int(pid), 0)
    except OSError:
        return False
    return True


def total(bench: Bench, run_dir: Path, label: str, note: str, latest: bool) -> Optional[dict]:
    """`bench/score.py total` over the score files of a run -> summary.json (and results/latest.json)."""
    files = sorted(str(path) for path in run_dir.glob("*/score.json"))
    summary_path = run_dir / "summary.json"
    command = [PYTHON, str(HERE / "score.py"), "total", *(files or [str(run_dir)]), "--label", label,
               "--note", note, "--out", str(summary_path)]
    if latest:
        command += ["--latest", str(LATEST)]
    done = subprocess.run(command, cwd=str(ROOT), stdin=NO_INPUT, capture_output=True, text=True, env=bench.env,
                          creationflags=NO_WINDOW)
    print((done.stdout or done.stderr).strip()[-400:])
    return read_json(summary_path)


def append_history(summary: dict, run_id: str, kind: str, label: str, extra: Optional[dict] = None) -> dict:
    line = {"time": summary.get("time", now()), "label": label, "total_score": summary.get("total_score"),
            "kind": kind, "run_id": run_id, "human_total_score": summary.get("human_total_score"),
            "rows_scored": summary.get("rows_scored"), "stage_scores": summary.get("stage_scores"),
            "kept": kind != "reverted"}
    line.update(extra or {})
    HISTORY.parent.mkdir(parents=True, exist_ok=True)
    with open(HISTORY, "a", encoding="utf-8") as handle:
        handle.write(json.dumps(line, ensure_ascii=False) + "\n")
    return line


def read_history() -> List[dict]:
    lines = []
    if HISTORY.is_file():
        for text in HISTORY.read_text(encoding="utf-8").splitlines():
            try:
                lines.append(json.loads(text))
            except ValueError:
                continue
    return lines


def mark(run_id: str, kind: str) -> int:
    """Write the coordinator's decision for a run into results/history.jsonl."""
    lines, found = read_history(), False
    for line in lines:
        if line.get("run_id") == run_id:
            line["kind"], line["kept"], found = kind, kind != "reverted", True
    if not found:
        print(f"no run {run_id} in {relative(HISTORY)}")
        return 1
    temporary = HISTORY.with_suffix(".jsonl.tmp")
    temporary.write_text("".join(json.dumps(line, ensure_ascii=False) + "\n" for line in lines), encoding="utf-8")
    replace_file(temporary, HISTORY)
    print(f"{run_id}: {kind}")
    return 0


def benchmark(bench: Bench, rows: List[dict], run_id: str, label: str, kind: str = "run", backend: Optional[str] = None,
              jobs: int = 1, dry_run: bool = False, keep_work: bool = False, note: str = "", seed: Optional[int] = None,
              heartbeat: bool = True, resume: bool = False, snapshot: bool = False,
              try_id: Optional[str] = None, rebaseline: bool = False, baseline_first: bool = False,
              inside=None, prepare=None) -> Optional[dict]:
    """A benchmark run over `rows`. Returns the summary (the content of summary.json).

    `resume`: rows of an interrupted run that already have their row.json are kept as they are (scored or not);
    only the others are run. `snapshot`: the run executes a copy of pcbx/ and knowledge/ taken now (the command line
    and the queue always ask for it; False = the working tree as it changes). `try_id`: the switch (or the
    switches, with commas) of pcbx.improve this run tries (PCBX_TRY). `rebaseline`: human references that were judged by another checker
    or with other judge inputs than this run uses are judged again first (ACCEPTANCE 5); without it they are only
    counted and named. `baseline_first`: the human reference of EVERY row is judged first, in the state of the run
    (the final evaluation: reference and result of a holdout board are judged by the same checker). `inside`:
    called with (summary, the files of the state) while the state of the run still exists - the queue compares
    there, so that an earlier run can be judged again by the very checker of this one. `prepare`: called with
    (bench, rows, run_dir, heartbeat) inside the state of the run before any human reference is judged - the final
    evaluation makes the judge inputs of its boards there (`make_judge_inputs`); what it returns is kept in run.json
    under "prepared". What the run measured - jobs, state, fingerprints - goes to run.json and, under the key
    "run", into summary.json."""
    run_dir = bench.runs / run_id
    full = is_full(bench, rows)
    acquire_lock(run_id)
    if try_id:
        bench.env[TRY_ENV] = try_id
    else:
        bench.env.pop(TRY_ENV, None)
    try:
        run_dir.mkdir(parents=True, exist_ok=True)
        started = time.time()
        earlier = (read_json(run_dir / "run.json") or {}) if resume else {}
        records: Dict[str, dict] = {}
        if resume:
            for row in rows:
                record = read_json(run_dir / row["id"] / "row.json")
                if record:
                    records[row["id"]] = record
        todo = [row for row in rows if row["id"] not in records]
        with engine_state(bench, run_id, snapshot) as (state, parts_start):
            info = {"run_id": run_id, "label": label, "kind": kind, "backend": backend, "seed": seed,
                    "dry_run": dry_run, "try": try_id, "jobs": jobs, "rows": [row["id"] for row in rows], "full": full,
                    "role": ROLE, "python": PYTHON, "state": state, "started": earlier.get("started") or now(),
                    "fingerprint_start": earlier.get("fingerprint_start") or fingerprint(parts_start)}
            if earlier:
                info["resumed"] = list(earlier.get("resumed", [])) + [
                    {"time": now(), "rows_kept": sorted(records), "fingerprint": fingerprint(parts_start)}]
            write_json(run_dir / "run.json", info)
            print(f"benchmark {run_id}: {len(rows)} rows, jobs {jobs}" + (", dry run" if dry_run else "")
                  + (f", {TRY_ENV}={try_id}" if try_id else "")
                  + (f", the frozen engine {relative(ENGINE_SOURCE)}" if ENGINE_SOURCE != ROOT else "")
                  + (f", snapshot {state['root']} ({state['files']} files, {state['megabytes']} MB)" if snapshot
                     else ", the working tree (no snapshot)")
                  + (f", resumed: {len(records)} rows kept, {len(todo)} to run" if resume else ""), flush=True)
            print(f"PROGRESS {len(records)}/{len(rows)} rows", flush=True)      # the job's log: the dashboard reads it
            if prepare is not None:
                info["prepared"] = prepare(bench, rows, run_dir, heartbeat)
                parts_start = dict(parts_start, judge_inputs=tree_files(bench.judge))    # as the rows will see them
                info["fingerprint_start"] = fingerprint(parts_start)
                write_json(run_dir / "run.json", info)
            if baseline_first:
                info["baseline_exit"] = baseline(bench, rows, force=True, jobs=jobs, heartbeat=heartbeat,
                                                 parts=parts_start)
            stale = stale_baseline_rows(bench, rows, parts_start)
            if stale and rebaseline:
                print(f"the human reference of {len(stale)} rows was judged by another checker or with other judge "
                      f"inputs: judging them again first (ACCEPTANCE 5)", flush=True)
                baseline(bench, [row for row in rows if row["id"] in stale], force=True, jobs=jobs,
                         heartbeat=heartbeat, parts=parts_start)
                info["baseline_judged_again"] = stale
                stale = stale_baseline_rows(bench, rows, parts_start)      # what could not be judged stays stale
            info["baseline_stale"] = stale
            stamps = (read_json(bench.baseline / "baseline.json") or {}).get("rows", {})
            info["baseline"] = fingerprint({"baseline": {
                row["id"]: json.dumps({key: (stamps.get(row["id"]) or {}).get(key) for key in ("judge", "judge_inputs")})
                for row in rows}})["baseline"]["sha256"][:12]         # what the references of these rows were judged with
            write_json(run_dir / "run.json", info)
            active: set = set()

            def one(row: dict) -> dict:
                active.add(row["id"])
                try:
                    return run_row(bench, run_dir, row, backend=backend, dry_run=dry_run, keep_work=keep_work,
                                   seed=seed)
                finally:
                    active.discard(row["id"])

            def beat_text() -> str:
                return (f"benchmark {len(records)}/{len(rows)} rows done"
                        + (f" (run {run_id})" if TASK and TASK != run_id else "")
                        + (", running " + ", ".join(sorted(active)[:3]) if active else ""))

            with MemoryWatch() as watch, Beat(beat_text, enabled=heartbeat, prefix=run_id), \
                    concurrent.futures.ThreadPoolExecutor(max_workers=max(1, jobs)) as pool:
                pending = {pool.submit(one, row): row for row in todo}
                for future in concurrent.futures.as_completed(pending):
                    row = pending[future]
                    try:
                        record = future.result()
                    except Exception as error:            # a row that breaks the runner is reported, not hidden
                        record = {"row": row["id"], "error": f"{type(error).__name__}: {str(error)[:300]}",
                                  "scored": False}
                        (run_dir / row["id"]).mkdir(parents=True, exist_ok=True)
                        end_line(run_dir / row["id"] / "log.txt", {"row": row["id"], "run": run_id, "exit": None,
                                                                   "scored": False, "ended": record["error"],
                                                                   "fingerprint": getattr(bench, "judging", {})})
                        write_json(run_dir / row["id"] / "row.json", record)
                    records[row["id"]] = record
                    score = read_json(run_dir / row["id"] / "score.json") or {}
                    print(f"  {row['id']:34s} " + (
                        f"score {score.get('score'):7.3f}  routed {score.get('routed_pct')} %  "
                        f"DRC {score.get('drc_errors')}  vias {score.get('vias')}  {record.get('seconds')} s"
                        if record.get("scored")
                        else f"NO SCORE ({record.get('error') or 'exit ' + str(record.get('exit_code'))})"),
                        flush=True)
                    print(f"PROGRESS {len(records)}/{len(rows)} rows", flush=True)
            memory = watch.summary()                          # what the rows held: measured, never acted on (K-006)
            peaks = {row_id: record["peak_memory_mb"] for row_id, record in sorted(records.items())
                     if record.get("peak_memory_mb") is not None}          # of every row, also those a resumed run kept
            top = max(peaks, key=lambda row_id: peaks[row_id]) if peaks else None
            memory.update(peak_memory_mb=peaks[top] if top is not None else None, peak_row=top, rows_peak_mb=peaks)
            earlier_memory = earlier.get("memory") if isinstance(earlier.get("memory"), dict) else {}
            least = [value for value in (memory["free_min_mb"], earlier_memory.get("free_min_mb"))
                     if isinstance(value, (int, float))]              # a resumed run keeps what its first part saw
            memory["free_min_mb"] = min(least) if least else None
            info["memory"] = memory
            # what was executed: the snapshot cannot change (only the judge inputs, which arrive as paths, can);
            # the working tree can, and then the run did not measure one state
            tree_now = fingerprint_parts(ENGINE_SOURCE, judge=bench.judge)      # the tree - or the frozen engine
            parts_end = dict(parts_start, judge_inputs=tree_now["judge_inputs"]) if snapshot else tree_now
            changed = fingerprint_changes(parts_start, parts_end)
            first, last = info["fingerprint_start"], fingerprint(parts_end)
            moved = sorted(set(changed) | {name for name in last
                                           if first.get(name, {}).get("sha256") != last[name]["sha256"]})
            touched = sorted(row_id for row_id, record in records.items() if record.get("input_changed"))
            scope = "full benchmark" if full else f"{len(rows)} of {len(bench.rows())} rows - not a full benchmark"
            flags = ([f"jobs {jobs}"] + ([f"backend {backend}"] if backend else []) + (["dry run"] if dry_run else [])
                     + ([f"{TRY_ENV}={try_id}"] if try_id else [])
                     + [f"engine {last['engine']['sha256'][:12]} ("
                        + ("working tree" if not snapshot else "snapshot" if ENGINE_SOURCE == ROOT
                           else f"snapshot of the frozen engine {relative(ENGINE_SOURCE)}") + ")"])
            if moved:
                flags.append("NOT ONE STATE: " + ", ".join(moved) + " changed while the run was going")
            if stale:
                flags.append(f"BASELINE NOT OF THIS JUDGE: the human reference of {len(stale)} rows was judged by "
                             f"another checker or with other judge inputs")
            if touched:
                flags.append(f"HR-OUT-01 finding: {len(touched)} rows touched their input folder")
            summary = total(bench, run_dir, label, "; ".join(([note] if note else []) + [scope] + flags)[:600],
                            latest=full and not bench.final)
            if summary is None:
                return None
            seconds = round(float(earlier.get("seconds") or 0.0) + time.time() - started, 1)
            caps = run_caps(bench, run_dir, rows)             # rows at a cap of KiCad's lists (N-018), for the tables
            summary["run"] = {"run_id": run_id, "kind": kind, "jobs": jobs, "backend": backend, "seed": seed,
                              "dry_run": dry_run, "try": try_id, "snapshot": bool(snapshot), "one_state": not moved,
                              "parts_changed": moved, "fingerprint": last, "baseline": info["baseline"],
                              "baseline_stale": len(stale), "seconds": seconds, "role": ROLE, "caps": caps,
                              "memory": {"peak_memory_mb": memory["peak_memory_mb"], "peak_row": memory["peak_row"],
                                         "free_min_mb": memory["free_min_mb"], "measured": memory["measured"]}}
            write_json(run_dir / "summary.json", summary)      # the frozen script's summary plus the key "run"
            if full and not bench.final:
                write_json(LATEST, summary)
            info.update({"seconds": seconds, "finished": now(), "total_score": summary.get("total_score"),
                         "fingerprint_end": last,
                         "changed_during_run": {name: paths[:30] for name, paths in changed.items()},
                         "tree_moved_on": sorted(fingerprint_changes(parts_end, tree_now)) if snapshot else [],
                         "parts_changed": moved, "input_touched": touched, "records": records})
            write_json(run_dir / "run.json", info)
            if not bench.final:                               # the holdout is reported as it comes out, not studied
                info["weakness"] = write_weakness(bench, run_dir) or "written"
                write_json(run_dir / "run.json", info)
            if inside is not None:
                try:
                    inside(summary, parts_start)
                except Exception as error:                    # the run itself is done and stays; say what broke
                    info["inside_error"] = f"{type(error).__name__}: {str(error)[:300]}"
                    write_json(run_dir / "run.json", info)
                    print(f"after the rows: {info['inside_error']}", flush=True)
            END_FACTS.update(run=run_id, rows=len(rows), scored=summary.get("rows_scored"),
                             total=summary.get("total_score"), one_state=not moved, resumed=bool(earlier),
                             fingerprint=short_fingerprint(last))
            if full and not bench.final:
                append_history(summary, run_id, kind, label, {"jobs": jobs, "backend": backend, "dry_run": dry_run,
                                                              "try": try_id, "snapshot": bool(snapshot),
                                                              "one_state": not moved,
                                                              "engine": last["engine"]["sha256"][:12],
                                                              "judge": last["judge"]["sha256"][:12]})
            return summary
    finally:
        bench.env.pop(TRY_ENV, None)
        release_lock()


def write_weakness(bench: Bench, run_dir: Path) -> Optional[str]:
    """results/runs/<run>/weakness.md and weakness.json: where the score of the run is lost. Made by
    `python -m pcbx.checker.batch weakness` in a process of its own, from the state the run executed. Returns None,
    or why it could not be written - a run never fails because of its report (it can be made again by hand).
    The report is told every row of the benchmark in ONE file, <run>/rows.json: v1's manifest names only its 39
    rows, and the batch code of a frozen engine (v1.0.0's) knows no second manifest."""
    rows_file = run_dir / "rows.json"
    write_json(rows_file, {"schema": 1, "what": "every row of the benchmark when this run was made", "rows": bench.rows()})
    command = [PYTHON, "-m", "pcbx.checker.batch", "weakness", str(run_dir), "--manifest", str(rows_file),
               "--baseline", str(bench.baseline), "--score-py", str(HERE / "score.py")]
    try:
        done = subprocess.run(command, cwd=str(bench.engine_root), stdin=NO_INPUT, capture_output=True, text=True,
                              env=bench.env, timeout=900, creationflags=NO_WINDOW, encoding="utf-8", errors="replace")
    except (OSError, subprocess.TimeoutExpired) as error:
        return f"not written: {type(error).__name__}: {str(error)[:200]}"
    if done.returncode != 0 or not (run_dir / "weakness.md").is_file():
        return "not written: " + (((done.stdout or "") + (done.stderr or "")).strip()[-400:] or f"exit {done.returncode}")
    return None


# --------------------------------------------------------------------------------------------- human baseline
def judge_human(bench: Bench, row: dict, row_dir: Path) -> Tuple[bool, str]:
    """The human original of one row judged into `row_dir`: check.json (with judge inputs) and score.json.
    Returns (judged completely, what was done).

    The judgement is made in <row_dir>/_judging and moved over the stored files only when it is complete: with
    judge inputs for the board that means a check.json AND a score.json. A judgement that fails leaves the stored
    reference as it was (its log is kept as log_failed.txt) - a row never loses its human reference half-way."""
    work = row_dir / "_judging"
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)
    score_path, log = work / "score.json", work / "log.txt"
    reference_board = ROOT / row["reference"]
    log.write_text(f"human reference of {row['id']}  started {now()}\n", encoding="utf-8")
    check_path: Optional[Path] = None
    wanted_check = judge_inputs(bench, row) is not None
    ok, what = True, "scored"
    if wanted_check:
        check_path = run_check(bench, row, reference_board, work, None, log)
        shutil.rmtree(work / "check_work", ignore_errors=True)
        if check_path is None:
            ok, what = False, "the checker wrote no check.json"
        else:
            what = "scored with check.json"
    if ok:
        command = score_command(row, reference_board, check_path, None, score_path, human=True)
        code, _seconds, _ended = run_logged(command, log, "score human", 3600, bench.env)
        if code != 0 or not score_path.is_file():
            ok, what = False, "bench/score.py human gave no score"
    if ok:
        end_line(log, {"row": row["id"], "what": "human reference", "exit": 0, "scored": True,
                       "fingerprint": getattr(bench, "judging", {})})
        for name in ("score.json", "check.json", "log.txt", "log_failed.txt"):
            remove_file(row_dir / name)
        for path in sorted(work.iterdir()):
            if path.is_file():
                replace_file(path, row_dir / path.name)
    else:
        with open(log, "a", encoding="utf-8") as handle:
            handle.write(f"--- {now()} FAILED: {what}; the stored reference of the row was left as it was\n")
        end_line(log, {"row": row["id"], "what": "human reference", "exit": 1, "scored": False, "ended": what,
                       "fingerprint": getattr(bench, "judging", {})})
        replace_file(log, row_dir / "log_failed.txt")
    shutil.rmtree(work, ignore_errors=True)
    return ok, what


def judged_with(bench: Bench, row: dict, parts: Dict[str, Dict[str, str]]) -> dict:
    """What the engineering part of a human reference depends on beside the board itself: the judge (pcbx/checker of
    the state that is executed) and the judge inputs of the board. KiCad's part depends on neither."""
    inputs = tree_files(bench.judge / row["board"])
    return {"judge": fingerprint({"judge": parts.get("judge", {})})["judge"]["sha256"],
            "judge_inputs": fingerprint({"inputs": inputs})["inputs"]["sha256"], "input_files": len(inputs)}


def stale_baseline_rows(bench: Bench, rows: List[dict], parts: Dict[str, Dict[str, str]]) -> List[str]:
    """Rows whose stored human reference was judged by another checker or with other judge inputs than a run would
    use now (ACCEPTANCE 5: the reference is judged again before any comparison). A board without judge inputs has a
    KiCad-only reference: nothing of the judge is in it, so it cannot be stale."""
    stamps = (read_json(bench.baseline / "baseline.json") or {}).get("rows", {})
    stale = []
    for row in rows:
        expected = judged_with(bench, row, parts)
        if not expected["input_files"]:
            continue
        stamp = stamps.get(row["id"]) or {}
        if (stamp.get("judge"), stamp.get("judge_inputs")) != (expected["judge"], expected["judge_inputs"]):
            stale.append(row["id"])
    return stale


def baseline(bench: Bench, rows: List[dict], force: bool = False, jobs: int = 1, heartbeat: bool = True,
             snapshot: bool = False, parts: Optional[Dict[str, Dict[str, str]]] = None) -> int:
    """The human original of every row judged by the frozen scoring script: results/baseline/<row>/score.json.
    With judge inputs for the board the checker runs first and its check.json is scored with it.

    `snapshot`: judge every row with ONE state of the checker (a copy taken now). `parts`: the files of the state
    that is already being executed (a benchmark that judges its stale references first). What each reference was
    judged with is kept in results/baseline/baseline.json."""
    bench.baseline.mkdir(parents=True, exist_ok=True)
    failed = 0
    done: List[str] = []

    def one(row: dict) -> Tuple[dict, bool, str]:
        row_dir = bench.baseline / row["id"]
        score_path = row_dir / "score.json"
        wanted_check = judge_inputs(bench, row) is not None
        try:
            if score_path.is_file() and not force:
                existing = read_json(score_path) or {}
                if bool(existing.get("check_present")) == wanted_check:
                    return row, True, "kept"
            ok, what = judge_human(bench, row, row_dir)
            return row, ok, what
        finally:
            done.append(row["id"])

    with contextlib.ExitStack() as stack:
        if parts is None:                                     # not inside a run: this call has its own state
            _state, parts = stack.enter_context(engine_state(bench, f"baseline_{os.getpid()}", snapshot))
        stack.enter_context(Beat(lambda: f"human baseline: {len(done)}/{len(rows)} rows judged", enabled=heartbeat))
        pool = stack.enter_context(concurrent.futures.ThreadPoolExecutor(max_workers=max(1, jobs)))
        stamp_path = bench.baseline / "baseline.json"
        stamps = read_json(stamp_path) or {"schema": 1, "rows": {}}
        for row, ok, what in pool.map(one, rows):
            score = read_json(bench.baseline / row["id"] / "score.json") or {}
            if ok:
                if what != "kept":
                    stamps["rows"][row["id"]] = dict(judged_with(bench, row, parts), time=now(),
                                                     check=bool(score.get("check_present")))
                print(f"  {row['id']:34s} {what:24s} score {score.get('score')}  routed {score.get('routed_pct')} %  "
                      f"unconnected {score.get('unconnected')}  DRC {score.get('drc_errors')}  vias {score.get('vias')}  "
                      f"eng {score.get('engineering_score')}", flush=True)
            else:
                failed += 1
                print(f"  {row['id']:34s} FAILED ({what}) - see {relative(bench.baseline / row['id'] / 'log_failed.txt')}",
                      flush=True)
        stamps["updated"] = now()
        write_json(stamp_path, stamps)
    print(f"baseline: {len(rows) - failed} of {len(rows)} rows scored in {relative(bench.baseline)}")
    return 1 if failed else 0


# what must be the same when the same board is judged twice (the time and the paths of a judgement are not)
SAME_KEYS = ("row", "board", "stage", "tier", "is_human", "board_sha256", "score", "score_parts", "invalid",
             "routed_pct", "placed_pct", "unconnected", "connections_total", "drc_errors", "drc_errors_by_type",
             "drc_errors_not_scored", "drc_errors_all", "parity", "vias", "tracks", "track_mm", "copper_zones",
             "engineering_score", "critical_passed", "critical_total", "per_check", "hard_rule_breaks",
             "check_present", "integrity", "kicad_version")


def score_differences(stored: dict, again: dict) -> List[str]:
    """["key: stored -> again"] for every number of a score.json that must be repeatable."""
    return [f"{key}: {json.dumps(stored.get(key))[:80]} -> {json.dumps(again.get(key))[:80]}"
            for key in SAME_KEYS if stored.get(key) != again.get(key)]


def verify_baseline(bench: Bench, rows: List[dict], jobs: int = 1, heartbeat: bool = True, snapshot: bool = False) -> int:
    """Judge the human originals again - in a scratch folder, nothing in results/ is written - and compare every
    number with the stored baseline. Exit code 1 when a row differs, cannot be judged or has no stored score.
    `snapshot`: with ONE state of the checker (a copy taken now)."""
    scratch = SCRATCH / f"verify_baseline_{uuid.uuid4().hex[:8]}"
    different = 0
    done: List[str] = []

    def one(row: dict) -> Tuple[dict, List[str]]:
        try:
            stored = read_json(bench.baseline / row["id"] / "score.json")
            if stored is None:
                return row, ["no stored score.json"]
            ok, _what = judge_human(bench, row, scratch / row["id"])
            if not ok:
                return row, ["could not be judged again"]
            return row, score_differences(stored, read_json(scratch / row["id"] / "score.json") or {})
        finally:
            done.append(row["id"])

    try:
        with engine_state(bench, f"verify_baseline_{os.getpid()}", snapshot), \
                Beat(lambda: f"verify-baseline: {len(done)}/{len(rows)} rows judged again", enabled=heartbeat), \
                concurrent.futures.ThreadPoolExecutor(max_workers=max(1, jobs)) as pool:
            for row, differences in pool.map(one, rows):
                stored = read_json(bench.baseline / row["id"] / "score.json") or {}
                if differences:
                    different += 1
                    print(f"  {row['id']:34s} DIFFERENT: " + "; ".join(differences[:6]), flush=True)
                else:
                    print(f"  {row['id']:34s} same: score {stored.get('score')}  routed {stored.get('routed_pct')} %  "
                          f"DRC {stored.get('drc_errors')}  vias {stored.get('vias')}  eng {stored.get('engineering_score')}",
                          flush=True)
    finally:
        shutil.rmtree(scratch, ignore_errors=True)
    print(f"verify-baseline: {len(rows) - different} of {len(rows)} rows give the stored human scores again")
    return 1 if different else 0


# --------------------------------------------------------------------------------------------- the human original as a run
GATE_DETAIL = 600          # characters of a detail text that gate.json keeps


def gate_extract(check: dict) -> dict:
    """What gate.json keeps of a check.json made with --before: the verdict of the hard-rule gate (CHECKER-V's
    `gate` block and the list `hard_rules`), never the check items. Nothing is computed here; a key the gate does
    not write is None."""
    gate = check.get("gate") or {}
    rules = [{"id": rule.get("id"), "status": rule.get("status"), "detail": str(rule.get("detail") or "")[:GATE_DETAIL]}
             for rule in check.get("hard_rules") or [] if isinstance(rule, dict)]
    literal = gate.get("literal_rule") if isinstance(gate.get("literal_rule"), dict) else None
    cuts = gate.get("zone_cuts") if isinstance(gate.get("zone_cuts"), dict) else None
    necks = gate.get("region_necks") if isinstance(gate.get("region_necks"), dict) else None
    planes = gate.get("ground_planes") if isinstance(gate.get("ground_planes"), dict) else None
    drc = gate.get("drc") if isinstance(gate.get("drc"), dict) else None

    def brief(entries) -> List[dict]:
        kept = []
        for entry in entries or []:
            if isinstance(entry, dict):
                kept.append({"rule": entry.get("rule"), "findings": entry.get("findings"),
                             "detail": str(entry.get("detail") or "")[:GATE_DETAIL]})
            else:
                kept.append({"rule": None, "findings": None, "detail": str(entry)[:GATE_DETAIL]})
        return kept

    return {
        "ok": gate.get("ok"), "breaks": brief(gate.get("breaks")), "not_judged": brief(gate.get("not_judged")),
        "inherited_total": gate.get("inherited_total", len(gate.get("inherited") or [])),
        "broken": [rule["id"] for rule in rules if rule["status"] == "fail"],
        "rules_applicable": sum(1 for rule in rules if rule["status"] != "not_applicable"),
        "hard_rules": rules, "changes": gate.get("changes"), "profile": gate.get("profile"),
        "new_open_nets": [str(net) for net in (gate.get("new_open_nets") or [])][:20],
        "regions_changed": len(gate.get("regions_changed") or []),
        "vias_through_zones": gate.get("vias_through_zones"),
        "literal_rule": None if literal is None else {
            "vias": literal.get("vias"), "tracks": literal.get("tracks"), "by_region": literal.get("by_region"),
            "areas_changed": len(literal.get("area_changed") or []),
            "area_changed": list(literal.get("area_changed") or [])[:20], "would_refuse": literal.get("would_refuse")},
        "zone_cuts": None if cuts is None else {key: cuts.get(key) for key in ("zones_compared", "cut", "tolerance_mm2")},
        "region_necks": None if necks is None else {key: necks.get(key) for key in (
            "nets_judged", "below_width", "as_narrow_in_the_input", "not_by_vias_of_this_run", "broken")},
        "ground_planes": None if planes is None else {key: planes.get(key) for key in ("plane_layers", "kept", "lost")},
        "drc": None if drc is None else {side: {key: (drc.get(side) or {}).get(key) for key in ("errors", "unconnected")}
                                         for side in ("before", "after")},
    }


def human_gate(bench: Bench, rows: List[dict], jobs: int = 1, heartbeat: bool = True, snapshot: bool = False) -> int:
    """The human original of every chosen board judged AS A RUN from the frozen route input of the board, by the
    same hard-rule gate that judges a result of pcbx (the owner's condition of 2026-12-01 10:27: "the same rule
    judges the human boards"; ACCEPTANCE_NOTES N-023d): step 3 of a row with the designer's board as the result -

        python -m pcbx check <human original> --classes .. --currents .. --reference <its own check.json>
                             --before <copy of the frozen route input> --out <scratch>

    One judgement per board. Its verdict is written beside the human reference of every row of the board as
    results/baseline/<row>/gate.json; the whole check.json of the judgement is kept as gate_check.json beside the
    route row. The stored reference of a row (check.json, score.json) is not touched: no score changes.
    A board without judge inputs has no verdict. Exit code 1 when a board could not be judged - what the gate
    says about a board that was judged is a result, not a failure of this command."""
    every = bench.rows()
    routes = {row["board"]: row for row in every if row["stage"] == "route"}
    boards: List[str] = []
    for row in rows:
        if row["board"] not in boards:
            boards.append(row["board"])
    done: List[str] = []

    def one(board: str) -> Tuple[str, bool, str, Optional[dict]]:
        route_row = routes.get(board)
        if route_row is None:
            done.append(board)
            return board, False, "the board has no route row: no route input to judge it from", None
        row_dir = bench.baseline / route_row["id"]
        work = row_dir / "_gate_judging"
        shutil.rmtree(work, ignore_errors=True)
        work.mkdir(parents=True)
        log = work / "log.txt"
        log.write_text(f"human original of {board} judged as a run from its route input  started {now()}\n",
                       encoding="utf-8")
        try:
            if judge_inputs(bench, route_row) is None:
                return board, False, "no judge inputs: no verdict", None
            before = copy_stage(route_row, work / "in")          # `--before` is a copy of the frozen input
            reference_board = ROOT / route_row["reference"]
            started = time.time()
            check_path = run_check(bench, route_row, reference_board, work, before, log)
            seconds = round(time.time() - started, 1)
            touched = [change for change in input_changes(route_row, work / "in") if not change.startswith("added: ")]
            check = read_json(check_path) if check_path else None
            if not isinstance(check, dict) or not isinstance(check.get("gate"), dict) or not check.get("hard_rules"):
                what = ("the checker wrote no check.json" if not isinstance(check, dict)
                        else "the check.json has no gate block and no hard_rules")
                with open(log, "a", encoding="utf-8") as handle:
                    handle.write(f"--- {now()} FAILED: {what}; a stored verdict of the board was left as it was\n")
                end_line(log, {"board": board, "what": "human original through the gate", "exit": 1, "ended": what,
                               "fingerprint": getattr(bench, "judging", {})})
                replace_file(log, row_dir / "gate_log_failed.txt")
                return board, False, what, None
            verdict = dict(gate_extract(check), schema=1, board=board, time=now(), seconds=seconds,
                           judged_as="the human original as a run from the frozen route input of its board "
                                     "(ACCEPTANCE_NOTES N-023d)",
                           result=route_row["reference"], result_sha256=sha256_of(reference_board),
                           input=route_row["input"], input_sha256=route_row.get("input_sha256"),
                           input_touched=touched[:20], check="gate_check.json beside the route row",
                           checker_version=check.get("checker_version"))
            for row in every:
                if row["board"] == board:
                    (bench.baseline / row["id"]).mkdir(parents=True, exist_ok=True)
                    write_json(bench.baseline / row["id"] / "gate.json", dict(verdict, row=row["id"]))
            replace_file(check_path, row_dir / "gate_check.json")
            end_line(log, {"board": board, "what": "human original through the gate", "exit": 0, "ok": verdict.get("ok"),
                           "fingerprint": getattr(bench, "judging", {})})
            replace_file(log, row_dir / "gate_log.txt")
            remove_file(row_dir / "gate_log_failed.txt")
            return board, True, "judged", verdict
        finally:
            done.append(board)
            shutil.rmtree(work, ignore_errors=True)

    failed = 0
    with engine_state(bench, f"human_gate_{os.getpid()}", snapshot) as (_state, parts), \
            Beat(lambda: f"human originals through the gate: {len(done)}/{len(boards)} boards judged", enabled=heartbeat), \
            concurrent.futures.ThreadPoolExecutor(max_workers=max(1, jobs)) as pool:
        stamp_path = bench.baseline / "baseline.json"
        for board, ok, what, verdict in pool.map(one, boards):
            if not ok:
                failed += 1
                print(f"  {board:26s} NOT JUDGED ({what})", flush=True)
                continue
            stamps = read_json(stamp_path) or {"schema": 1, "rows": {}}
            stamps.setdefault("gate", {})[board] = dict(judged_with(bench, routes[board], parts), time=verdict["time"],
                                                        ok=verdict["ok"], broken=verdict["broken"])
            stamps["updated"] = now()
            write_json(stamp_path, stamps)
            literal = verdict.get("literal_rule") or {}
            if verdict["ok"]:
                word = "ok"
            elif verdict["broken"]:
                word = "BROKEN: " + ", ".join(verdict["broken"])
            else:
                word = "NOT OK (no rule named as broken)"
            print(f"  {board:26s} gate {word}"
                  f"  rules that apply {verdict['rules_applicable']}  not judged {len(verdict['not_judged'])}  inherited "
                  f"{verdict['inherited_total']}  literal rule: vias {literal.get('vias')} tracks {literal.get('tracks')}"
                  f" areas {literal.get('areas_changed')}  {verdict['seconds']} s", flush=True)
    print(f"human-gate: {len(boards) - failed} of {len(boards)} boards judged as a run in {relative(bench.baseline)}")
    return 1 if failed else 0


# --------------------------------------------------------------------------------------------- disk hygiene
def run_scores() -> Dict[str, List[dict]]:
    """{row id: [{"run", "score", "time", "dir"}]} over every run folder that still has a score.json."""
    found: Dict[str, List[dict]] = {}
    if not RUNS.is_dir():
        return found
    for score_path in sorted(RUNS.glob("*/*/score.json")):
        data = read_json(score_path) or {}
        if "row" not in data or score_path.parent.parent.name.endswith(".rejudged"):
            continue                                  # a run judged again has scores but no boards of its own
        found.setdefault(data["row"], []).append({"run": score_path.parent.parent.name, "score": data.get("score", 0.0),
                                                  "time": data.get("time", ""), "dir": score_path.parent})
    return found


def floor_runs() -> set:
    """The runs results/floor.json is made of (K-003): the floor's own runs, the repeats behind its bands, every
    row's `from_run`. Their boards are what every later run is compared with and judged again from (a new scorer, a
    new judge print): `clean` never takes them."""
    floor = read_json(RESULTS / "floor.json") or {}
    names = set()
    for key in ("runs", "repeats"):
        for entry in floor.get(key) or []:
            names.add(entry.get("run") if isinstance(entry, dict) else entry)
    names.add(floor.get("run"))
    for row in (floor.get("rows") or {}).values():
        if isinstance(row, dict):
            names.add(row.get("from_run"))
            names.update((row.get("band") or {}).get("runs") or [])
    return {str(name) for name in names if name}


def clean(dry_run: bool = False) -> int:
    """Keep the run folders (out/) of the best and the latest run per row, of the run that is in force (the
    BEFORE of the next comparison) and of every run the floor is made of (results/floor.json, `floor_runs`); delete
    the others' outputs. score.json, log.txt, row.json and the summaries are always kept (docs/TASK_BRIEF.md
    "Disk"). Snapshots of runs that are over are removed from the scratch."""
    freed = 0
    current = (read_json(LOCK) or {}).get("run_id")
    force = in_force()
    floor = floor_runs()
    for row_id, entries in sorted(run_scores().items()):
        latest = max(entries, key=lambda e: e["time"])
        best = max(entries, key=lambda e: (e["score"], e["time"]))
        for entry in entries:
            if entry is latest or entry is best or entry["run"] in (current, force) or entry["run"] in floor:
                continue
            for name in ("out", "in"):
                folder = entry["dir"] / name
                if folder.is_dir():
                    freed += folder_bytes(folder)
                    if not dry_run:
                        shutil.rmtree(folder, ignore_errors=True)
    # rows of a run without a score: nothing to compare, the output is of no use once the run is over
    if RUNS.is_dir():
        for row_dir in RUNS.glob("*/*"):
            if (row_dir.is_dir() and row_dir.parent.name != current and row_dir.parent.name not in floor
                    and not (row_dir / "score.json").exists() and (row_dir / "row.json").exists()):
                for name in ("out", "in"):
                    folder = row_dir / name
                    if folder.is_dir():
                        freed += folder_bytes(folder)
                        if not dry_run:
                            shutil.rmtree(folder, ignore_errors=True)
    if SCRATCH.is_dir():                              # snapshots whose process is gone (a run that was killed)
        for folder in SCRATCH.glob("engine_*"):
            owner = (read_json(folder / "OWNER.json") or {}).get("pid")
            if folder.is_dir() and not _alive(owner) and (owner or time.time() - folder.stat().st_mtime > 600):
                freed += folder_bytes(folder)
                if not dry_run:
                    shutil.rmtree(folder, ignore_errors=True)
    print(f"{'would free' if dry_run else 'freed'} {freed / 1e6:.1f} MB; results/ now {folder_bytes(RESULTS) / 1e6:.1f} MB")
    return 0


def es_bytes() -> int:
    """Disk use of ES (limit 15 GB). The holdout folders are not looked into: nothing below them is listed
    before the final evaluation."""
    size = 0
    for folder, names, files in os.walk(ROOT):
        names[:] = [name for name in names if name not in ("_holdout", "holdout")]
        for name in files:
            try:
                size += os.path.getsize(os.path.join(folder, name))
            except OSError:
                continue
    return size


def status() -> int:
    print(f"results/: {folder_bytes(RESULTS) / 1e6:.1f} MB;  baseline rows: "
          f"{len(list(BASELINE.glob('*/score.json'))) if BASELINE.is_dir() else 0} "
          f"({len(list(BASELINE.glob('*/check.json'))) if BASELINE.is_dir() else 0} with check.json);  judge inputs: "
          f"{len(list(JUDGE.glob('*/classes.json'))) if JUDGE.is_dir() else 0} boards;  "
          f"ES: {es_bytes() / 1e9:.2f} GB of 15 GB (holdout folders not counted)")
    running = read_json(LOCK)
    if running:
        print(f"running: {running.get('run_id')} since {running.get('started')} (pid {running.get('pid')}, "
              f"{'alive' if _alive(running.get('pid')) else 'NOT alive - stale lock'})")
    for request in queue_requests():
        if request.get("status") in ("queued", "running"):
            print(f"queue: {request.get('id')} {request.get('status')} since "
                  f"{str(request.get('started') or request.get('time'))[:19]}  {request.get('requested_by')}: "
                  f"{str(request.get('label'))[:60]}")
    for line in read_history()[-10:]:
        print(f"  {line.get('time', '')[:19]}  {str(line.get('run_id')):12s} {str(line.get('kind')):9s} "
              f"total {line.get('total_score')}  {str(line.get('label'))[:60]}")
    latest = read_json(LATEST)
    if latest:
        print(f"latest.json: {latest.get('label')}: total {latest.get('total_score')}, human {latest.get('human_total_score')}, "
              f"{latest.get('rows_scored')}/{latest.get('rows_total')} rows scored")
    return 0


# --------------------------------------------------------------------------------------------- queue
def _swarm(*arguments: str) -> str:
    """One call of the swarm tool (pcbx v2: tools/swarm.py serves `heartbeat ROLE text --runner`, `send TO FROM text`,
    `bench-next`, `bench-finish ID done|failed result [--score X]`). Hidden, stdin closed. -> what it printed."""
    done = subprocess.run([PYTHON, str(ROOT / "tools" / "swarm.py"), *arguments], cwd=str(ROOT), stdin=NO_INPUT,
                          capture_output=True, text=True, creationflags=NO_WINDOW)
    return (done.stdout or "").strip()


def queue_requests() -> List[dict]:
    """The requests of swarm/BENCH_QUEUE.json. Read only: the file is changed through tools/swarm.py alone."""
    return (read_json(QUEUE) or {}).get("requests", [])


def loop_id(request_or_label) -> Optional[str]:
    """The change a request of the improvement loop tries: its label starts with `L-7xx:` (INTERFACES 10.1)."""
    label = request_or_label.get("label") if isinstance(request_or_label, dict) else request_or_label
    match = LOOP_LABEL.match(str(label or ""))
    return match.group(1) if match else None


def loop_verdicts() -> Dict[str, Optional[str]]:
    """{loop task: "kept" | "reverted" | "withdrawn" | None (no verdict yet)} - the coordinator's verdicts, read
    from swarm/TASKS.json (read only). These are v1's loop tasks; pcbx v2 has none - then nobody waits for one."""
    return {str(task.get("id")): (task.get("verdict") or {}).get("result")
            for task in (read_json(TASKS) or {}).get("tasks", []) if str(task.get("id", "")).startswith("L-")}


def waiting_for_verdict(request: dict) -> Optional[str]:
    """A loop request is run only when every loop request that was run before it has its verdict, so that every
    run starts from the state that is in force. Returns the earlier request that still waits for one, or None."""
    verdicts = loop_verdicts()
    for earlier in queue_requests():
        if earlier.get("id") == request.get("id"):
            break
        change = loop_id(earlier)
        if change and earlier.get("status") == "done" and change in verdicts and verdicts[change] is None:
            return f"{earlier.get('id')} ({change})"
    return None


def sync_verdicts() -> List[str]:
    """Write the coordinator's verdicts on loop runs into results/history.jsonl (kept -> kept; reverted or
    withdrawn -> reverted), so that the next comparison takes the right BEFORE. Returns what changed."""
    lines, verdicts, changed = read_history(), loop_verdicts(), []
    for line in lines:
        verdict = verdicts.get(loop_id(line.get("label")) or "")
        kind = {"kept": "kept", "reverted": "reverted", "withdrawn": "reverted"}.get(verdict or "")
        if kind and line.get("kind") != kind:
            line["kind"], line["kept"] = kind, kind != "reverted"
            changed.append(f"{line.get('run_id')}: {kind}")
    if changed:
        temporary = HISTORY.with_suffix(".jsonl.tmp")
        temporary.write_text("".join(json.dumps(line, ensure_ascii=False) + "\n" for line in lines), encoding="utf-8")
        replace_file(temporary, HISTORY)
    return changed


def in_force(lines: Optional[List[dict]] = None, other_than: str = "") -> Optional[str]:
    """The run id of the state in force: the newest full run that counts as a BEFORE - a loop run only when it was
    kept, any other run when it was not reverted and was not a dry run."""
    for line in reversed(read_history() if lines is None else lines):
        run_id = str(line.get("run_id"))
        if run_id == other_than or line.get("kind") == "reverted":
            continue
        if loop_id(line.get("label")) and line.get("kind") != "kept":
            continue                                          # a loop run without its verdict decides nothing yet
        if line.get("dry_run") or (read_json(RUNS / run_id / "run.json") or {}).get("dry_run"):
            continue
        if (RUNS / run_id / "summary.json").is_file():
            return run_id
    return None


def previous_full_summary(before_run: str) -> Optional[Path]:
    """summary.json of the state in force before `before_run`: the newest full run that was kept (a loop run), or
    was not reverted (any other run); never a dry run, never a loop run without its verdict."""
    sync_verdicts()
    run_id = in_force(other_than=before_run)
    return RUNS / run_id / "summary.json" if run_id else None


def rejudge(bench: Bench, source: str, parts: Dict[str, Dict[str, str]], jobs: int = 1,
            heartbeat: bool = True) -> Tuple[Optional[Path], List[str]]:
    """Judge the result boards of an earlier run again - steps 3 and 4 of INTERFACES 5.9, with the checker and the
    judge inputs of the state that is executed NOW - into results/runs/<source>.rejudged/. A comparison of two runs
    is only fair when one judge judged both (ACCEPTANCE 5 says it for the human reference; it holds for BEFORE too).

    Rows that had no result have none again. Returns (summary.json of the rejudged run, rows that could not be
    judged again: a score without its board, or a check that gave nothing where there was one)."""
    source_dir, target_dir = bench.runs / source, bench.runs / f"{source}.rejudged"
    old = read_json(source_dir / "run.json") or {}
    named = set(old.get("rows") or [path.name for path in source_dir.iterdir() if path.is_dir()])
    rows = [row for row in bench.rows() if row["id"] in named]
    if target_dir.exists():
        remove_tree(target_dir)
    target_dir.mkdir(parents=True)
    done: List[str] = []

    def one(row: dict) -> Tuple[str, bool]:
        source_row, target_row = source_dir / row["id"], target_dir / row["id"]
        record = read_json(source_row / "row.json") or {}
        try:
            target_row.mkdir(parents=True)
            if not (source_row / "score.json").is_file():                 # no result then: no result now
                write_json(target_row / "row.json", dict(record, rejudged="no result"))
                return row["id"], True
            board = source_row / "out" / Path(row["input"]).name
            if not board.is_file():
                write_json(target_row / "row.json", dict(record, rejudged="the board is gone", scored=False))
                return row["id"], False
            log = target_row / "log.txt"
            log.write_text(f"row {row['id']}  run {source}: its result judged again {now()}\n", encoding="utf-8")
            input_board = copy_stage(row, target_row / "in")
            (target_row / "out").mkdir()
            check_path = run_check(bench, row, board, target_row / "out", input_board, log)
            score_path = target_row / "score.json"
            ok = not (record.get("check") and check_path is None)         # it was checked then: it must be now
            if ok:
                command = score_command(row, board, check_path, record.get("seconds"), score_path, human=False)
                code, _seconds, _ended = run_logged(command, log, "score", 3600, bench.env)
                ok = code == 0 and score_path.is_file()
            shutil.rmtree(target_row / "in", ignore_errors=True)
            shutil.rmtree(target_row / "out" / "check_work", ignore_errors=True)
            write_json(target_row / "row.json", dict(record, rejudged=True, check=check_path is not None, scored=ok))
            return row["id"], ok
        finally:
            done.append(row["id"])

    with Beat(lambda: f"judging run {source} again: {len(done)}/{len(rows)} rows", enabled=heartbeat), \
            concurrent.futures.ThreadPoolExecutor(max_workers=max(1, jobs)) as pool:
        lost = [row_id for row_id, ok in pool.map(one, rows) if not ok]
    label = f"{old.get('label') or source} - judged again"
    summary = total(bench, target_dir, label, f"the boards of run {source}, judged again {now()}", latest=False)
    stamps = (read_json(bench.baseline / "baseline.json") or {}).get("rows", {})
    write_json(target_dir / "run.json", {
        "run_id": target_dir.name, "rejudged_from": source, "scorer": scorer_print(), "label": label, "jobs": old.get("jobs"),
        "backend": old.get("backend"), "dry_run": old.get("dry_run"), "try": old.get("try"), "state": old.get("state"),
        "rows": [row["id"] for row in rows], "seconds": old.get("seconds"), "fingerprint_end": fingerprint(parts),
        "baseline": fingerprint({"baseline": {
            row["id"]: json.dumps({key: (stamps.get(row["id"]) or {}).get(key) for key in ("judge", "judge_inputs")})
            for row in rows}})["baseline"]["sha256"][:12],
        "records": {row["id"]: read_json(target_dir / row["id"] / "row.json") or {} for row in rows}, "lost": lost})
    return (target_dir / "summary.json" if summary is not None else None), lost


def compare_runs(before: Path, run_id: str, bench: Optional[Bench] = None,
                 parts: Optional[Dict[str, Dict[str, str]]] = None, jobs: int = 1) -> dict:
    """`bench/score.py compare BEFORE AFTER` (ACCEPTANCE 9) written to results/runs/<run>/compare.json, with what
    makes the two runs comparable or not: the decision is the frozen script's, the cautions are the runner's.

    With `bench` and `parts` (the state AFTER was run in, still there): when the judge, a judge input or a human
    reference is not what BEFORE was judged with, the boards of BEFORE are judged again first and the comparison is
    made with that - one judge for both runs."""
    after = RUNS / run_id / "summary.json"
    old, new = read_json(before.parent / "run.json") or {}, read_json(after.parent / "run.json") or {}
    cautions = []
    original, judged_again = before, None

    def differing(first: dict, second: dict) -> List[str]:
        parts_named = [part for part in ("judge", "judge_inputs")
                       if (first.get("fingerprint_end") or {}).get(part, {}).get("sha256")
                       != (second.get("fingerprint_end") or {}).get(part, {}).get("sha256")]
        return parts_named + (["human references"] if first.get("baseline") != second.get("baseline") else [])

    because = differing(old, new)
    if because and bench is not None and parts is not None and not old.get("dry_run"):
        path, lost = rejudge(bench, before.parent.name, parts, jobs=jobs)
        if path is not None and not lost:
            judged_again = {"because": because, "original": relative(original),
                            "original_total": (read_json(original) or {}).get("total_score"),
                            "total": (read_json(path) or {}).get("total_score")}
            before, old = path, read_json(path.parent / "run.json") or {}
        else:
            cautions.append(f"BEFORE could not be judged again with the judge of AFTER ({len(lost)} rows: "
                            f"{', '.join(lost[:4])})")
    done = subprocess.run([PYTHON, str(HERE / "score.py"), "compare", str(before), str(after)], cwd=str(ROOT),
                          stdin=NO_INPUT, capture_output=True, text=True, creationflags=NO_WINDOW)
    if old.get("dry_run"):
        cautions.append("BEFORE is a dry run (stripped inputs, no engine)")
    for key in ("jobs", "backend"):
        if old.get(key) != new.get(key):
            cautions.append(f"{key} differs: {old.get(key)} -> {new.get(key)}")
    for part, what in (("judge", "the judge (pcbx/checker)"), ("judge_inputs", "the judge inputs (results/judge)")):
        first = (old.get("fingerprint_end") or {}).get(part, {}).get("sha256")
        second = (new.get("fingerprint_end") or {}).get(part, {}).get("sha256")
        if first != second:
            cautions.append(f"{what} of BEFORE {'is not recorded' if first is None else 'is not that of AFTER'}")
    if old.get("baseline") != new.get("baseline"):
        cautions.append("the human references were judged again between the two runs (limits 'the human reference' "
                        "and the human numbers differ)")
    for name, run in (("BEFORE", old), ("AFTER", new)):
        if run.get("baseline_stale"):
            cautions.append(f"{name}: the human reference of {len(run['baseline_stale'])} rows was not judged by the "
                            f"checker of the run")
        if run.get("state", {}).get("snapshot") is False and not run.get("dry_run"):
            cautions.append(f"{name} ran from the working tree, not from a snapshot")
    for name, run in (("BEFORE", old), ("AFTER", new)):
        if run.get("parts_changed") and not run.get("dry_run"):
            cautions.append(f"{name} did not measure one state: {', '.join(run['parts_changed'])} changed during the run")
    # KiCad's lists are cut off (N-018): a row at the cap is named, with what KiCad's connectivity counts in both
    # runs - "no change" of such a row may only mean that the list stayed full
    judge = bench if bench is not None else Bench()
    every = judge.rows()
    caps_before, caps_after = run_caps(judge, before.parent, every), run_caps(judge, after.parent, every)
    for row_id in sorted(set(caps_before) | set(caps_after)):
        first, second = caps_before.get(row_id) or {}, caps_after.get(row_id) or {}
        if first.get("unconnected_full") or second.get("unconnected_full"):
            counts = []
            for cap, folder in ((first, before.parent), (second, after.parent)):
                if cap.get("unconnected_full"):
                    counts.append(str(cap["open_true"]) if cap.get("open_true") is not None else "? (not counted)")
                else:
                    listed = (read_json(folder / row_id / "score.json") or {}).get("unconnected")
                    counts.append("no result" if listed is None else str(listed))
            where = ("both runs" if first.get("unconnected_full") and second.get("unconnected_full")
                     else "BEFORE" if first.get("unconnected_full") else "AFTER")
            cautions.append(f"{row_id}: KiCad's list of unconnected items is full ({CAP_OPEN}) in {where}; open "
                            f"connections by KiCad's connectivity {counts[0]} -> {counts[1]} (not scored: the score of "
                            f"this row cannot show such a change)")
        kinds = sorted(set(first.get("errors_at_cap") or []) | set(second.get("errors_at_cap") or []))
        if kinds:
            cautions.append(f"{row_id}: error counts at the cap of KiCad's list ({', '.join(kinds)}) mean 'at least'")
    # K-039 (B-335): a row that was measured WITHOUT a backend whose program crashed is named - the engine fell to its
    # next router there, and the row's figures are not those of a healthy run (read from the RUNS' own rows: what an
    # engine reported does not change when BEFORE is judged again)
    failed_before = rows_without_a_backend(original.parent, every)
    failed_after = rows_without_a_backend(after.parent, every)
    for row_id in sorted(set(failed_before) | set(failed_after)):
        where = ("both runs" if row_id in failed_before and row_id in failed_after
                 else "BEFORE" if row_id in failed_before else "AFTER")
        names = sorted(set(failed_before.get(row_id, [])) | set(failed_after.get(row_id, [])))
        cautions.append(f"{row_id}: measured WITHOUT {', '.join(names)} in {where} - the backend's program crashed "
                        f"(run.json `backend_failed`); the row's figures are not those of a healthy run")
    document = {"before": relative(before), "before_run": original.parent.name, "after": relative(after),
                "after_run": run_id, "result": read_json_text(done.stdout), "cautions": cautions,
                "before_judged_again": judged_again, "at_cap": {"before": caps_before, "after": caps_after}}
    if failed_before or failed_after:                         # (the key stands only where a backend crashed)
        document["backend_failed"] = {"before": failed_before, "after": failed_after}
    write_json(RUNS / run_id / "compare.json", document)
    return document


def run_report(run_id: str, request: dict, summary: dict, rows: List[dict], full: bool,
               comparison: Optional[dict]) -> str:
    """The numbers of a finished request in one message (for the coordinator and for who asked)."""
    run = read_json(RUNS / run_id / "run.json") or {}
    chosen = {row["id"] for row in rows}
    lines = [row for row in summary.get("rows", []) if row.get("row") in chosen]
    stages = summary.get("stage_scores") or {}
    text = f"{run_id} '{str(request.get('label'))[:80]}' (asked by {request.get('requested_by')}): "
    if full:
        text += (f"total {summary.get('total_score')} (route {stages.get('route')}, place {stages.get('place')}), "
                 f"human {summary.get('human_total_score')}, ")
    else:
        mean = sum(row.get("score") or 0.0 for row in lines) / max(1, len(lines))
        text += (f"NOT a full benchmark - {len(rows)} of {summary.get('rows_total')} rows, it decides nothing; "
                 f"mean of these rows {mean:.3f}, ")
    scored = [row for row in lines if not row.get("missing")]
    text += (f"{len(scored)}/{len(rows)} rows scored, {sum(1 for row in scored if row.get('routed_pct') == 100.0)} at "
             f"100 % routed, {sum(1 for row in scored if row.get('drc_errors') == 0)} with 0 DRC errors, "
             f"jobs {run.get('jobs')}, {float(run.get('seconds') or 0.0) / 60.0:.0f} min.")
    records = run.get("records") or {}
    problems = []
    for row in lines:
        record = records.get(row["row"], {})
        if row.get("missing"):
            why = record.get("error") or (f"refused by the gate: {record['refused'][:80]}" if record.get("refused") else
                                          ("ended at the limit + 60 s" if record.get("ended_at_limit") else
                                           f"exit {record.get('exit_code')}, " + ("no board" if not record.get("board")
                                                                                 else "not scored")))
            problems.append(f"{row['row']} NO SCORE ({why})")
        elif row.get("invalid"):
            problems.append(f"{row['row']} INVALID ({str(row['invalid'][0])[:80]})")
        elif row.get("over_time") or row.get("hard_rule_breaks"):
            problems.append(f"{row['row']}" + (" over its time limit" if row.get("over_time") else "")
                            + (f" {row['hard_rule_breaks']} hard-rule breaks" if row.get("hard_rule_breaks") else ""))
    if problems:
        text += f" Failures ({len(problems)}): " + "; ".join(problems[:8]) + (" ..." if len(problems) > 8 else "") + "."
    at_limit = sorted(row_id for row_id, record in records.items()
                      if row_id in chosen and (record.get("ended_at_limit") or record.get("over_limit")))
    if at_limit:
        text += (f" Hit the time limit ({len(at_limit)}): " + ", ".join(at_limit[:6])
                 + (" ..." if len(at_limit) > 6 else "") + ".")
    memory = run.get("memory") if isinstance(run.get("memory"), dict) else {}
    if memory.get("peak_memory_mb") is not None:                # measured for the report; nothing was acted on (K-006)
        text += f" Peak memory of a row {float(memory['peak_memory_mb']):.0f} MB ({memory.get('peak_row')})."
    change = run.get("try")
    if change:
        told = [record for row_id, record in records.items() if row_id in chosen
                and isinstance((record.get("engine") or {}).get("improvements"), dict)]
        used = sum(1 for record in told if change in (record["engine"]["improvements"].get("used") or []))
        text += (f" {TRY_ENV}={change}: the switch was asked in {used} of {len(told)} rows whose run.json reports "
                 f"`improvements`" + ("" if told else " (no row reports it: whether the switch was met is unknown)") + ".")
    caps = {row_id: cap for row_id, cap in ((summary.get("run") or {}).get("caps") or {}).items() if row_id in chosen}
    if caps:
        text += (f" At a cap of KiCad's DRC list (N-018, {len(caps)}): "
                 + "; ".join(cap_text(row_id, cap) for row_id, cap in sorted(caps.items())[:4])
                 + (" ..." if len(caps) > 4 else "") + ".")
    if run.get("parts_changed") and not run.get("dry_run"):
        text += f" CAUTION: {', '.join(run['parts_changed'])} changed while the run was going - not one engine state."
    if run.get("input_touched"):
        text += f" FINDING HR-OUT-01: {len(run['input_touched'])} rows touched their input folder ({', '.join(run['input_touched'][:4])})."
    if comparison is not None:
        result = comparison.get("result") or {}
        text += (f" compare with {comparison.get('before_run')} (total {result.get('total_before')} -> "
                 f"{result.get('total_after')}): {result.get('decision')} - {str(result.get('reason'))[:300]}.")
        again = comparison.get("before_judged_again")
        if again:
            text += (f" BEFORE was judged again with the judge of this run ({', '.join(again['because'])} had changed): "
                     f"its total {again['original_total']} -> {again['total']}.")
        if comparison.get("cautions"):
            text += " Cautions: " + "; ".join(comparison["cautions"]) + "."
    elif full:
        text += " No earlier full run to compare with."
    text += f" Files: {relative(RUNS / run_id / 'summary.json')}" + (", compare.json" if comparison else "") + "."
    return text


def tell(run_id: str, requester: str, text: str) -> None:
    """One message to the coordinator and to who asked for the run."""
    print(text, flush=True)
    for to in sorted({"COORDINATOR", str(requester)} - {ROLE, "?", "None", ""}):
        _swarm("send", to, ROLE, text[:1450])


def queue(jobs: int = 1, resume: bool = False) -> int:
    """Take the oldest queued request, run it, finish it, report it. One at a time.

    `resume`: a request that is marked running although no runner process is alive (the PC or the process went
    down) is continued - the rows that were judged are kept - instead of being refused."""
    lock = read_json(LOCK) or {}
    if _alive(lock.get("pid")):                       # asked before the queue is touched: the request stays queued
        print(f"benchmark queue: run {lock.get('run_id')} is going (pid {lock.get('pid')}): one at a time")
        return 1
    for line in sync_verdicts():
        print(f"history: {line} (the coordinator's verdict)")
    upcoming = next((entry for entry in queue_requests() if entry.get("status") == "queued"), None)
    if upcoming and loop_id(upcoming) and not any(entry.get("status") == "running" for entry in queue_requests()):
        blocker = waiting_for_verdict(upcoming)
        if blocker:                                   # not taken: it must start from the state that is in force
            print(f"benchmark queue: {upcoming.get('id')} ({loop_id(upcoming)}) waits for the coordinator's verdict "
                  f"on {blocker}")
            return 0
    request = json.loads(_swarm("bench-next") or "null")
    if not request:
        print("benchmark queue: nothing queued")
        return 0
    resumed = False
    if "busy" in request:
        busy = request["busy"]
        request = next((entry for entry in queue_requests() if entry.get("id") == busy), None)
        if not resume or request is None:
            print(f"benchmark queue: {busy} is marked running but no runner process is alive. "
                  f"`python bench/run_benchmark.py queue --resume` continues it (rows already judged are kept); "
                  f"`python tools/swarm.py bench-finish {busy} failed \"why\"` gives it up.")
            return 1
        resumed = True
    bench = Bench()
    run_id = request["id"]
    requester = str(request.get("requested_by") or "?")
    global TASK
    TASK = run_id                                     # every heartbeat of this process begins with the request's id
    quick = request.get("scope") == "quick"
    rows = bench.select(tier=1 if quick else None, boards=request.get("boards") or None)
    if not rows:
        reason = f"no benchmark row matches the request (scope {request.get('scope')}, boards {request.get('boards')})"
        _swarm("bench-finish", run_id, "failed", reason)
        tell(run_id, requester, f"{run_id} FAILED: {reason}")
        return 1
    full = is_full(bench, rows)
    compared: Dict[str, dict] = {}

    def inside(_summary: dict, parts: Dict[str, Dict[str, str]]) -> None:
        """Still in the state of the run: compare with the state in force - whose boards are judged again by the
        checker of this run when the judge, a judge input or a human reference changed in between."""
        before = previous_full_summary(run_id)
        if before is not None:
            compared["document"] = compare_runs(before, run_id, bench=bench, parts=parts, jobs=jobs)

    try:
        summary = benchmark(bench, rows, run_id, request.get("label", run_id), jobs=jobs,
                            note=f"{requester}: {request.get('what', '')}"[:200], resume=resumed, snapshot=True,
                            try_id=loop_id(request), rebaseline=True, inside=inside if full else None)
    except BaseException as error:
        reason = f"the runner stopped: {type(error).__name__}: {str(error)[:200]}"
        _swarm("bench-finish", run_id, "failed", reason)
        tell(run_id, requester, f"{run_id} FAILED: {reason}. Rows judged so far are kept in {relative(RUNS / run_id)}.")
        raise
    if summary is None:
        _swarm("bench-finish", run_id, "failed", "bench/score.py total wrote no summary")
        tell(run_id, requester, f"{run_id} FAILED: bench/score.py total wrote no summary ({relative(RUNS / run_id)})")
        return 1
    result = relative(RUNS / run_id / "summary.json")
    _swarm("bench-finish", run_id, "done", result, "--score", str(summary["total_score"]))
    comparison = compared.get("document")
    tell(run_id, requester, run_report(run_id, request, summary, rows, full, comparison))
    clean()                                           # disk: the best and the latest run per row are kept
    return 0


def read_json_text(text: str):
    try:
        return json.loads(text)
    except ValueError:
        return {"raw": (text or "")[-500:]}


# --------------------------------------------------------------------------------------------- final evaluation
def final_task_claimed() -> bool:
    """The task of the final evaluation (FINAL_TASK) is claimed, now, by the CHECKER (swarm/TASKS.json, read when
    asked)."""
    tasks = (read_json(TASKS) or {}).get("tasks", [])
    return any(task.get("id") == FINAL_TASK and task.get("status") == "claimed" and task.get("owner") == ROLE
               for task in tasks)


def final_refusal(go: str, marker: Optional[Path] = None, claimed: Optional[bool] = None,
                  go_file: Optional[Path] = None) -> Optional[str]:
    """Why the final evaluation may NOT start now - or None. It starts nothing and writes nothing.

    In this order: it ran already (marker file); the coordinator has not released it (swarm/HOLDOUT_GO.txt, which
    only the coordinator writes); no `--go` words; the task FINAL_TASK is not claimed by the CHECKER.
    `marker`, `claimed` and `go_file` exist for the tests; by default the real files are read, at call time."""
    marker = HOLDOUT_MARKER if marker is None else Path(marker)     # looked up now, not when the module was loaded
    go_file = HOLDOUT_GO if go_file is None else Path(go_file)
    if marker.exists():
        return (f"the final evaluation was run already ({relative(marker)}: "
                f"{(read_json(marker) or {}).get('started')}). It runs once.")
    if not go_file.is_file():
        return (f"the final evaluation is not released: {relative(go_file)} does not exist. Only the coordinator "
                f"writes that file, once, when task {FINAL_TASK} is released.")
    if not go or not go.strip():
        return 'the final evaluation needs the coordinator\'s go: --go "the words of the inbox message"'
    if not (final_task_claimed() if claimed is None else claimed):
        return f"the final evaluation runs only while task {FINAL_TASK} is claimed by {ROLE} (swarm/TASKS.json)"
    return None


def final_holdout(go: str, jobs: int = 1) -> int:
    """The final evaluation on the two holdout boards. ONCE. (HOLDOUT.md; v2's task K-105, v1's K-701.)

    It can be started only from the command line of this script (`python bench/run_benchmark.py --final-holdout
    --go "..."`): a process that merely imported this module - a test, a notebook - is refused whatever else
    holds. (On 2026-12-01, in v1, a test with a patched task check started it by accident.)"""
    reason = final_refusal(go)
    if reason is None and not _STARTED_AS_SCRIPT:
        reason = ("the final evaluation is started only from the command line of bench/run_benchmark.py, "
                  "never from a process that imported it")
    if reason is not None:
        print(reason)
        return 2
    return _final_execute(go, jobs)


def _real_holdout_paths() -> Dict[str, Path]:
    """Where the final evaluation reads and writes when it is the real one. Nothing is opened or listed here."""
    return {"HOLDOUT_MARKER": HERE / "results" / "holdout_final.json",
            "HOLDOUT_MANIFEST": HERE / "holdout" / "manifest.json",
            "HOLDOUT_GO": ROOT / "swarm" / "HOLDOUT_GO.txt", "HOLDOUT_RESULTS": ROOT / "results" / "holdout",
            "SCRATCH": ROOT / "work" / "CHECKER" / "bench", "RUNS": ROOT / "results" / "runs"}


def rehearsal_refusal() -> Optional[str]:
    """Why `_final_execute` may NOT run in a process that merely imported this module - or None (task K-214).

    A rehearsal is allowed only where nothing real can be reached: every path of the final evaluation is redirected
    away from the real one (and from the real holdout folders), this module cannot start a process (its name
    `subprocess` is a stand-in, `run_logged` and `make_snapshot` are replaced), and the variable PCBX_FINAL_HOLDOUT
    is not in the environment of the process. It asks and compares only: nothing is opened, listed or written."""
    if os.environ.get("PCBX_FINAL_HOLDOUT") is not None:
        return "the variable PCBX_FINAL_HOLDOUT is set in this process"
    forbidden = [ROOT / "boards", HERE / "holdout", ROOT / "results" / "holdout", ROOT / "swarm"]
    current = {"HOLDOUT_MARKER": HOLDOUT_MARKER, "HOLDOUT_MANIFEST": HOLDOUT_MANIFEST, "HOLDOUT_GO": HOLDOUT_GO,
               "HOLDOUT_RESULTS": HOLDOUT_RESULTS, "SCRATCH": SCRATCH, "RUNS": RUNS}
    for name, real in _real_holdout_paths().items():
        path = Path(current[name]).resolve()
        if path == real.resolve():
            return f"{name} is the real path ({relative(real)})"
        if any(folder.resolve() == path or folder.resolve() in path.parents for folder in forbidden):
            return f"{name} lies in a real folder of the final evaluation ({path})"
    if subprocess is _REAL_SUBPROCESS:
        return "this module can start processes (its `subprocess` was not replaced)"
    if run_logged is _REAL_RUN_LOGGED or make_snapshot is _REAL_MAKE_SNAPSHOT:
        return "run_logged / make_snapshot of this module were not replaced"
    return None


def _final_build_inputs(bench: Bench) -> Tuple[bool, str]:
    """`tools/make_benchmark.py --holdout`: the stage inputs of the two holdout boards and their manifest.
    Returns (built, the last lines the tool printed)."""
    done = subprocess.run([PYTHON, str(ROOT / "tools" / "make_benchmark.py"), "--holdout"], cwd=str(ROOT), env=bench.env,
                          stdin=NO_INPUT, capture_output=True, text=True, creationflags=NO_WINDOW)
    said = ((done.stdout or "")[-1500:] + " " + (done.stderr or "")[-600:]).strip()
    return done.returncode == 0 and bench.manifest_path.is_file(), said


def _final_execute(go: str, jobs: int) -> int:
    """Build the holdout inputs, make the judge inputs of the two boards, judge the human originals, run `route`
    and `all` once per holdout board.

    Like every full run it executes ONE state: a snapshot, which for this run alone also carries the coordinator's
    release (pcbx.holdout looks for it at pcbx.ROOT/swarm/). Inside that state, in this order: (1) the judge inputs
    of each board are made by CHECKER-V's one command from the human original (`make_judge_inputs` ->
    results/holdout/judge/<board>/; nobody looks at them), (2) the human originals are judged, (3) the rows run.
    A board whose judge inputs could not be made keeps its rows: they are scored without a check.json and the
    marker says so. Every heartbeat names the task (FINAL_TASK).

    A process that merely imported this module gets here only as a rehearsal (`rehearsal_refusal`)."""
    global TASK
    if not _STARTED_AS_SCRIPT:
        reason = rehearsal_refusal()
        if reason is not None:
            raise RuntimeError("the final evaluation is not rehearsed here: " + reason)
    saved_task, TASK = TASK, (TASK or FINAL_TASK)
    try:
        marker = HOLDOUT_MARKER
        write_json(marker, {"started": now(), "go": go.strip(), "pid": os.getpid(), "finished": None, "result": None})
        bench = Bench(final_holdout=True)
        built, said = _final_build_inputs(bench)
        print(said)
        if not built:
            write_json(marker, {**(read_json(marker) or {}), "finished": now(),
                                "result": "tools/make_benchmark.py --holdout failed: no inputs were built"})
            return 1
        rows = bench.rows()
        summary = benchmark(bench, rows, "final", "FINAL holdout evaluation", kind="run", jobs=jobs,
                            note="holdout, run once", snapshot=True, baseline_first=True, prepare=make_judge_inputs)
        run = read_json(bench.runs / "final" / "run.json") or {}
        prepared = run.get("prepared") or {}
        write_json(marker, {**(read_json(marker) or {}), "finished": now(), "baseline_exit": run.get("baseline_exit"),
                            "judge_inputs": {"made": prepared.get("made"), "with_findings": prepared.get("with_findings"),
                                             "not_made": prepared.get("not_made"),
                                             "seconds": prepared.get("seconds")},
                            "result": relative(bench.runs / "final" / "summary.json"),
                            "total_score": None if summary is None else summary.get("total_score"),
                            "rows": None if summary is None else [
                                {key: row.get(key) for key in ("row", "score", "routed_pct", "placed_pct", "unconnected",
                                                               "drc_errors", "vias", "eng_score", "critical", "time_s",
                                                               "invalid", "missing", "human")} for row in summary["rows"]
                                if row["row"] in {r["id"] for r in rows}]})
        if prepared.get("not_made"):
            print("NO JUDGE INPUTS for " + ", ".join(prepared["not_made"]) + ": their rows were scored without a "
                  "check.json (E = 0, C = 0)", flush=True)
        return 0 if summary is not None else 1
    finally:
        TASK = saved_task


_REAL_SUBPROCESS, _REAL_RUN_LOGGED, _REAL_MAKE_SNAPSHOT = subprocess, run_logged, make_snapshot


# --------------------------------------------------------------------------------------------- command line
JUDGING_COMMANDS = ("run", "baseline", "verify-baseline", "human-gate", "queue", "rejudge")


def main(argv=None) -> int:
    """The command line. A command that judges ends its output with ONE line `END {...}` - the command, its exit
    code, when, the hashes of the state that judged (guard rule 1, D-223). No END line = the command was cut."""
    END_FACTS.clear()
    code = _main(argv)
    if END_FACTS.get("command"):
        facts = dict(END_FACTS, exit=code, finished=now())
        facts.setdefault("fingerprint", short_fingerprint(fingerprint()))
        print("END " + json.dumps(facts, ensure_ascii=False, sort_keys=True), flush=True)
    return code


def _main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if "--final-holdout" in argv:
        parser = argparse.ArgumentParser(prog="run_benchmark.py --final-holdout")
        parser.add_argument("--final-holdout", action="store_true")
        parser.add_argument("--go", default="")
        parser.add_argument("--jobs", type=int, default=1)
        args = parser.parse_args(argv)
        return final_holdout(args.go, jobs=args.jobs)
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("baseline")
    p.add_argument("--rows")
    p.add_argument("--force", action="store_true")
    p.add_argument("--jobs", type=int, default=1)
    p.add_argument("--live", action="store_true", help="judge with the working tree, not with a snapshot of it")
    p = sub.add_parser("verify-baseline")
    p.add_argument("--rows")
    p.add_argument("--jobs", type=int, default=1)
    p.add_argument("--live", action="store_true", help="judge with the working tree, not with a snapshot of it")
    p = sub.add_parser("human-gate", help="the human originals judged as a run from their route input by the gate")
    p.add_argument("--rows")
    p.add_argument("--jobs", type=int, default=1)
    p.add_argument("--live", action="store_true", help="judge with the working tree, not with a snapshot of it")
    p = sub.add_parser("run")
    p.add_argument("--label", required=True)
    p.add_argument("--run-id")
    p.add_argument("--rows")
    p.add_argument("--set", dest="row_set", metavar="NAME",
                   help="the rows of a set of bench/sets.json: REGRESSION, NEW, FEATURE, QUICK")
    p.add_argument("--stage", choices=("route", "place"))
    p.add_argument("--tier", type=int, choices=(1, 2, 3))
    p.add_argument("--quick", action="store_true", help="the tier 1 rows (decides nothing)")
    p.add_argument("--backend")
    p.add_argument("--seed", type=int)
    p.add_argument("--kind", choices=KINDS, default="run")
    p.add_argument("--jobs", type=int, default=1)
    p.add_argument("--note", default="")
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--keep-work", action="store_true")
    p.add_argument("--resume", action="store_true", help="continue the interrupted run --run-id: judged rows are kept")
    p.add_argument("--live", action="store_true", help="run the working tree, not a snapshot of it (not one state)")
    p.add_argument("--try", dest="try_id", metavar="V2-NAME",
                   help="the switch of a change that is tried (PCBX_TRY, pcbx.improve): V2-NAME, or v1's L-7xx; "
                        "several with commas between them, no blanks (V2-AREA,V2-NUDGE)")
    p.add_argument("--no-rebaseline", action="store_true",
                   help="do not judge stale human references again first (they are only counted)")
    p = sub.add_parser("queue")
    p.add_argument("--jobs", type=int, default=1)
    p.add_argument("--resume", action="store_true", help="continue a request whose runner process is gone")
    p = sub.add_parser("mark")
    p.add_argument("run_id")
    p.add_argument("kind", choices=KINDS)
    p = sub.add_parser("rejudge")
    p.add_argument("run_id")
    p.add_argument("--jobs", type=int, default=1)
    p.add_argument("--live", action="store_true", help="judge with the working tree, not with a snapshot of it")
    p = sub.add_parser("clean")
    p.add_argument("--dry-run", action="store_true")
    sub.add_parser("status")
    for name in ("baseline", "verify-baseline", "human-gate", "run", "rejudge"):   # a long job names its claimed task
        sub.choices[name].add_argument("--task", default="", metavar="K-002",
                                       help="the claimed task this job works for: its heartbeats begin with this id")
        sub.choices[name].add_argument("--engine", default="", metavar="DIR",
                                       help="execute a snapshot of the frozen engine in DIR (DIR/pcbx, DIR/knowledge ...) "
                                            "instead of the tree: v1.0.0 as tagged, for the floor")
    args = parser.parse_args(argv)
    global TASK, ENGINE_SOURCE
    TASK = getattr(args, "task", "") or ""
    ENGINE_SOURCE = ROOT
    if getattr(args, "engine", ""):
        chosen = Path(args.engine).resolve()
        if not (chosen / "pcbx" / "__init__.py").is_file() or not (chosen / "knowledge").is_dir():
            print(f"--engine {args.engine}: no engine there (it needs pcbx/__init__.py and knowledge/)")
            return 2
        if getattr(args, "live", False):
            print("--engine DIR is executed from a snapshot of DIR: it does not go with --live")
            return 2
        ENGINE_SOURCE = chosen
        END_FACTS["engine_source"] = relative(chosen)
    if args.command in JUDGING_COMMANDS:
        END_FACTS["command"] = args.command
        if TASK:
            END_FACTS["task"] = TASK
    if args.command == "baseline":
        bench = Bench()
        return baseline(bench, bench.select(rows=args.rows), force=args.force, jobs=args.jobs, snapshot=not args.live)
    if args.command == "verify-baseline":
        bench = Bench()
        return verify_baseline(bench, bench.select(rows=args.rows), jobs=args.jobs, snapshot=not args.live)
    if args.command == "human-gate":
        bench = Bench()
        return human_gate(bench, bench.select(rows=args.rows), jobs=args.jobs, snapshot=not args.live)
    if args.command == "run":
        bench = Bench()
        if args.row_set and args.rows:
            print("--set NAME and --rows a,b exclude each other")
            return 2
        rows = bench.select(rows=args.rows, stage=args.stage, tier=1 if args.quick else args.tier)
        if args.row_set:
            chosen = {row["id"] for row in rows}                         # what --stage / --tier left
            rows = [row for row in bench.row_set(args.row_set) if row["id"] in chosen]      # in the set's own order
        if not rows:
            print("no row selected")
            return 2
        if args.resume and not args.run_id:
            print("--resume needs --run-id (the run to continue)")
            return 2
        if args.try_id and not TRY_SET.fullmatch(args.try_id):
            print("--try takes the switch of a change, like V2-AREA (v1: L-703) - or several with commas between "
                  "them and no blanks (V2-AREA,V2-NUDGE)")
            return 2
        run_id = args.run_id or datetime.now().strftime("%Y%m%d_%H%M%S")
        summary = benchmark(bench, rows, run_id, args.label, kind=args.kind, backend=args.backend, jobs=args.jobs,
                            dry_run=args.dry_run, keep_work=args.keep_work, note=args.note, seed=args.seed,
                            resume=args.resume, snapshot=not args.live, try_id=args.try_id,
                            rebaseline=not args.no_rebaseline)
        return 0 if summary is not None else 1
    if args.command == "queue":
        return queue(jobs=args.jobs, resume=args.resume)
    if args.command == "mark":
        return mark(args.run_id, args.kind)
    if args.command == "rejudge":
        bench = Bench()
        before = read_json(RUNS / args.run_id / "summary.json")
        if before is None:
            print(f"no run {args.run_id} with a summary in {relative(RUNS)}")
            return 2
        acquire_lock(f"{args.run_id}.rejudged")
        try:
            with engine_state(bench, f"rejudge_{os.getpid()}", not args.live) as (_state, parts):
                path, lost = rejudge(bench, args.run_id, parts, jobs=args.jobs)
        finally:
            release_lock()
        again = read_json(path) if path else None
        print(f"{args.run_id}: total {before.get('total_score')} -> {None if again is None else again.get('total_score')} "
              f"judged again ({relative(RUNS / (args.run_id + '.rejudged'))})"
              + (f"; {len(lost)} rows could NOT be judged again: {', '.join(lost[:6])}" if lost else ""))
        return 1 if lost or again is None else 0
    if args.command == "clean":
        return clean(dry_run=args.dry_run)
    if args.command == "status":
        return status()
    return 2


if __name__ == "__main__":
    _STARTED_AS_SCRIPT = True          # the only place this is set: see final_holdout()
    sys.exit(main())
