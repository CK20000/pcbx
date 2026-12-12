r"""
bench/auto.py - the automatic benchmark, step 1: ONE COMMAND PER CANDIDATE (CHECKER-2; K-031, swarm/DECISIONS.md D-080).

    python bench\auto.py pass [<TASK> ...] [--rows ROW ... TASK=ROW,ROW ...] [--parent CHILD=PARENT ...] [--plan-only]
                              [--jobs 2] [--role CHECKER-2] [--timed]
        no task named: every `done` candidate that can change a board (engine or knowledge files) and has no result yet
        --rows a.route: a row more for EVERY candidate laid; --rows B-1=a.route,b.place: for that candidate alone
    python bench\auto.py switch <TASK> [--rows ROW ...] [--plan-only] [--jobs 2] [--role CHECKER-2] [--timed]
        PART 2 of a task that has MOVED with its switch off (`switch_waits`): the tree as it stands, that switch on
    python bench\auto.py tree --engine DIR (--rows a,b | --set NAME) [--out FILE] [--jobs 2] [--role CHECKER-2]
        an engine copy as it stands, no candidate: its boards against the boards of a run with the PC alone (K-032)
    python bench\auto.py show <TASK>
        the result of a task in a few lines (reads results\auto\<TASK>\result.json and switch.json; starts nothing)
    every command: [--root DIR] the tree it works for, where the program itself is run out of a work copy

IT IS NOT ENGINE CODE: no file a pcbx command loads is changed or written by it. IT NEVER STAMPS: it writes under
results\auto\ and into its own work copies (work\<ROLE>\auto_*) only - never swarm\TASKS.json, never a verdict. What it
starts, it starts through the benchmark runner (bench/run_benchmark.py: results\runs\auto_*, the runner's snapshot
work\CHECKER\bench\engine_auto_*) and the test command (run_tests.py), each as an ordinary job of tools/swarm.py.

JOINED from the CHECKER's scripts, whose proven parts are taken and not written again:
    work\CHECKER\prepare_night.py, prepare_night2.py, prepare_quick.py   the record: stands / left out and said, the fresh
                                                                        copy, the laying by hashes, the three-way merge
    work\CHECKER\run_window.py, run_tonight.py                           one run = one `run_benchmark.py run ...` command
    work\CHECKER\morning.py, milestone.py                                judged again by the frozen judge, row by row
    work\CHECKER\verify\clock_read.py                                    did the clock decide anything in a row (read_row)
    work\CHECKER\verify\restamp.py                                       the saved bytes of a record, the clean merge
    work\CHECKER\speed_probe.py -> bench/speed_probe.py                  the machine's speed, a number in the result
    bench/floor.py (imported)                                           row_of_run, compare_row: the four counts
and their pitfalls (work\CHECKER\verify\pitfalls_for_checker2.md, 2026-12-08) are the rules written beside the code.

(1) THE RECORD. A candidate that is not `done`, whose source changed after `done`, or that no longer merges onto the
    tree is SAID to its builder in one line, at once, and left out; the others go on. The candidate's and the base's
    bytes are SAVED at first sight (results\auto\<TASK>\record_<key>\). Where the tree moved under a candidate its files
    are merged three ways (the tree now / the saved base / the candidate, `git merge-file`): the result says
    `merged_onto_tree` and the sha256 of every merged file, and such a pass counts for a record only when the record's
    hashes ARE those bytes (the builder's second `done`) or the tool's own merged move writes them (D-083). Two
    candidates on one file are merged three ways on the tree's file; a real conflict is said to BOTH builders and the
    later one is left out. THE LINEAGE (D-082): a record developed from another record's bytes (`built_on`, or
    --parent) is laid after it and merged over THAT RECORD'S bytes; where its parent has moved already, the merge
    onto the tree goes over the parent's bytes too, as the tool's move does. The copy stands on the tree's COMMIT,
    which the result names: no hold on moves is needed for a pass.
(2) WHAT RUNS - the machine's arithmetic first. ONE OFF-RUN for all waiting candidates laid together on the quick rows;
    THE ON-RUN on the quick rows with all waiting switches on together; a candidate's own rows (`ROWS: a.route, b.place`
    in its `done` text, or --rows) with its switch on, on a copy of its own; a row that differs is run again candidate
    by candidate (and by the tree alone, beside the same load). THE TESTS: the test files a candidate changes or adds
    and the modules its text names - BOTH WAYS where it has a switch the tree does not keep: as the copy is (no
    PCBX_TRY in the environment) and with its switch in PCBX_TRY (the card's `with its switch on`; rule 2.12: green
    both ways - A-107 of 12-09 was green the first way and red the second). Part 1 needs every such step green.
    Everything is an ordinary job, one at a time, `--jobs 2` by day; the program starts NO timed run and nothing
    while one has the PC alone; the runner allows one run at a time (results\runs\RUNNING.json) - the program waits.
    `--runner-root DIR`: A SECOND RUNNER beside the tree's, with no change of the runner - bench/run_benchmark.py keeps
    runs, lock and history under the root it is started from, and a work copy of the tool's own making holds all it
    reads; the program's runs then lie under DIR\results\runs (every result names the root), the runs with the PC
    alone are read where the tree's own runner left them, and the program's own beat is results\auto\beat_<ROLE>.json.
(3) THE LADDER, row by row: the board's sha256 is the board of a run with the PC alone of THE SAME TREE (the runner's
    fingerprints of engine and knowledge) and THE SAME SWITCHES -> `same`, nothing is judged. Where the tree as it
    stands has no run alone of its own, the quick boards of the latest run alone are CARRIED to it over every move
    since that left them as they were (its part-1 stamp, its record's `ROWS: none`, a checker's word: `carry`) - the
    result names the run and each move; only a row that is not the carried board gets the tree's own run beside it.
    STEP ONE-B: not those
    bytes, but that board with every uuid token taken out -> `same with ids apart`, nothing is judged either (KiCad's
    own item ids are no difference: a row is never called `differs` for ids alone); else the frozen judge
    (work\CHECKER\v1.0.0) and bench/floor.py's four counts -> `at floor` or `above`, and that stands; below the floor ->
    `repeat alone` (results\auto\alone.json): only a run with the PC alone says `BELOW FLOOR`. Whether a row ends by
    itself is read from its OWN LOG in that run and from K-032's list (results\auto\load_rows.json).
(4) THE RESULT: results\auto\<TASK>\result.json, one JSON document, and one line to the checker that TOOK the task
    (D-086: one shared queue) - to every checker where nobody has taken it yet.
"""
from __future__ import annotations

import argparse
import collections
import csv
import difflib
import hashlib
import json
import re
import subprocess
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path
from typing import Callable, Dict, Iterable, List, Optional, Tuple

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
SCHEMA = 1
QUICK_SET = "QUICK"
DAY_JOBS = 2                              # rows side by side beside the builders (the floor's runs have 4, the PC alone)
TEST_DIRS = ("tests", "pcbx/tests", "pcbx/checker/tests", "bench/tests")       # run_tests.py's own list
NEVER_NOT_QUICK = ("test_kicad_no_window",)     # D-058: opens KiCad's windows; in an automatic pass only with --quick
BOARD_PARTS = ("engine", "knowledge")     # the runner's parts that can change a board: a pass takes them
JUDGE_PART = "judge"                      # changes verdicts: never an automatic pass
STEP_SAME, STEP_AT_FLOOR, STEP_ABOVE = "same", "at floor", "above"
STEP_SAME_IDS = "same with ids apart"     # step one-b: the board of a run alone but for KiCad's own item ids
STEP_REPEAT, STEP_BELOW, STEP_NOT_COMPARED = "repeat alone", "BELOW FLOOR", "not compared"
SAME_BOARD = (STEP_SAME, STEP_SAME_IDS)   # the board IS a board of the PC alone: nothing is judged
SAME_IDS_APART = "same with ids apart"    # ... and the word for it where two boards are compared (the `tree` command)
MOVED = "complete"                        # the status of a task whose files are in the tree (tools/swarm.py move)
LAYABLE = ("done", "verified")            # a record whose files are NOT in the tree yet: said `done`, or stamped and
#                                           waiting for its move (`verified`) - 12-09: B-415 stood so, and with it B-416,
#                                           which is built on it, was left out of a copy of the tree-to-be
STANDS = SAME_BOARD + (STEP_AT_FLOOR, STEP_ABOVE)      # a row with one of these needs nothing more


def beside(name: str):
    """A module that lies beside this file (floor, run_benchmark, speed_probe) - the SAME module object whether this
    file runs as a script (python bench/auto.py) or is imported as bench.auto (the tests)."""
    import importlib
    return importlib.import_module(f"{__package__}.{name}" if __package__ else name)


def now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def sha_of(data: Optional[bytes]) -> Optional[str]:
    return None if data is None else hashlib.sha256(data).hexdigest()


def read_bytes(path) -> Optional[bytes]:
    try:
        return Path(path).read_bytes()
    except OSError:
        return None


def read_json(path, default=None):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return default


def write_json(path, data) -> None:
    """Written beside the target and moved over it: a reader never sees half a document."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    temporary.replace(path)


def moment(stamp) -> Optional[datetime]:
    """An ISO time of a run.json, a task record or swarm/EVENTS.jsonl as a moment that can be compared; a time without
    a zone is this PC's."""
    try:
        read = datetime.fromisoformat(str(stamp))
    except (TypeError, ValueError):
        return None
    return read.astimezone() if read.tzinfo is None else read


class Place:
    """Where everything is: the tree, its results, the swarm's files, the role's own folders. A test gives a folder of
    its own and its own `ask` (what stands for tools/swarm.py) - no function below reads a path of its own."""

    def __init__(self, root: Path = ROOT, role: str = "CHECKER-2", ask: Optional[Callable] = None,
                 runner_root: Optional[Path] = None):
        self.root = Path(root)
        self.role = role
        self.results = self.root / "results"
        self.auto = self.results / "auto"
        # A SECOND RUNNER BESIDE THE TREE's (the coordinator, 12-08 22:28; no change of the runner): bench/run_benchmark.py
        # keeps its runs, its lock and its history under the root IT IS STARTED FROM, and a work copy of the tool's own
        # making holds all it reads (bench/, the boards, results/baseline, results/judge). `runner_root`: such a copy -
        # this program's runs then live under <it>/results/runs with a lock of their own, while the runs with the PC
        # alone (M1, the floor's) are read where the tree's own runner left them
        self.runner_root = Path(runner_root) if runner_root else self.root
        self.runs = self.runner_root / "results" / "runs"
        self.reference_runs = self.results / "runs"
        self.floor_file = self.results / "floor.json"
        self.swarm_dir = self.root / "swarm"
        self.work = self.root / "work" / role
        self.frozen = self.root / "work" / "CHECKER" / "v1.0.0"
        self.saved_by_checker = self.root / "work" / "CHECKER" / "verify" / "restamp"
        self.python = self.root / ".venv" / "Scripts" / "python.exe"
        self.probe = True                 # the speed probe round every benchmark step (a test has no use for it)
        self.history: Optional[Callable] = None       # what stands for the tree's git history in a test (moves_since)
        self._ask = ask

    def ask(self, *words: str, timeout: float = 900.0) -> Tuple[int, str]:
        """tools/swarm.py with these words -> (exit code, what it printed). The ONE way this program touches the
        swarm's files for writing (a message, a job, a work copy)."""
        if self._ask is not None:
            return self._ask(*words)
        done = subprocess.run([str(self.python), str(self.root / "tools" / "swarm.py"), *[str(word) for word in words]],
                              cwd=str(self.root), capture_output=True, text=True, encoding="utf-8", errors="replace",
                              stdin=subprocess.DEVNULL, creationflags=NO_WINDOW, timeout=timeout)
        return done.returncode, (done.stdout or "") + (done.stderr or "")

    def tree_bytes(self, path: str) -> Optional[bytes]:
        return read_bytes(self.root / path)


# --------------------------------------------------------------------------------------------- the record
def task_record(place: Place, task_id: str) -> dict:
    """`swarm.py tasks --id` as a document; the JSON begins at the first brace of what the tool printed."""
    _code, said = place.ask("tasks", "--id", task_id)
    try:
        return json.loads(said[said.index("{"):])
    except ValueError:
        return {"id": task_id, "status": "no record"}


def waiting_tasks(place: Place) -> List[str]:
    """The ids of every task that stands `done` (one line a task: the id is its first word)."""
    _code, said = place.ask("tasks", "--status", "done")
    found = []
    for line in said.splitlines():
        words = line.split()
        if len(words) > 1 and words[1] == "done" and re.fullmatch(r"[A-Z]{1,3}-\d+[a-z]?", words[0]):
            found.append(words[0])
    return found


def record_key(record: dict) -> str:
    """Twelve digits that name ONE record of a task: the task, the moment of its `done` and its files' hashes. A second
    record of a task is another candidate and gets a result of its own."""
    files = sorted((str(item.get("path")), str(item.get("sha256")), bool(item.get("delete"))) for item in record.get("files") or [])
    text = json.dumps([record.get("id"), record.get("finished_at"), files], sort_keys=True)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]


def switches_of(record: dict) -> List[str]:
    return [word for word in str(record.get("switch") or "").replace(" ", "").split(",") if word]


CHECKERS = ("CHECKER", "CHECKER-2")       # who gives a verdict (tools/swarm.py CHECKERS)


def checkers_of(record: dict) -> List[str]:
    """WHO READS A RESULT (D-086, the owner's order no. 19: ONE verification queue, oldest first, no checker by phase):
    the checker that TOOK the task (`verifying.by`). A task nobody has taken yet waits for every checker: its line
    goes to each of them, and whoever takes it finds the result under the task's name. (A record's old `checker`
    field says nothing any more.)"""
    held = str((record.get("verifying") or {}).get("by") or "")
    return [held] if held else list(CHECKERS)


ROW_ID = r"[A-Za-z0-9_]+\.(?:route|place)"
# RULE 2.12 AS tools/swarm.py READS IT (12-09, commit 1019a2a - BUILDER-C's finding; its TESTS_LINE / ROWS_LINE and
# named_tests): only a line that BEGINS with the word, as written, names rows or tests - a sentence that merely holds
# 'tests:' or 'ROWS:' names nothing
ROWS_LINE = re.compile(r"(?m)^[ \t]*ROWS:[ \t]*(.*)$")
TESTS_LINE = re.compile(r"(?m)^[ \t]*TESTS:[ \t]*(.*)$")


def rows_named(record: dict) -> List[str]:
    """The rows a candidate's switch can reach, as its `done` text says them on a line that begins with `ROWS:`
    (`ROWS: a.route, b.place`; every such line counts)."""
    rows: List[str] = []
    for line in ROWS_LINE.findall(str(record.get("result") or "")):
        for row in re.findall(ROW_ID, line):
            if row not in rows:
                rows.append(row)
    return rows


def rows_none(record: dict) -> bool:
    """Does the record say `ROWS: none` on a line that begins so - no row can reach the change?"""
    return any(re.match(r"none\b", line.strip(), re.IGNORECASE) for line in ROWS_LINE.findall(str(record.get("result") or "")))


def rows_asked(words: Iterable[str]) -> Tuple[List[str], Dict[str, List[str]]]:
    """`--rows` of a pass, as written: `a.route b.place` (or `a.route,b.place`) are rows more for EVERY candidate that
    is laid; `B-1=a.route,b.place` are rows for that candidate ALONE (a long row of one candidate's switch is not run
    in the copy of every other one). -> (the rows for all, {task: its rows})"""
    for_all: List[str] = []
    for_one: Dict[str, List[str]] = {}
    for word in words:
        task, equals, names = str(word).partition("=")
        rows = [row.strip() for row in (names if equals else task).split(",") if row.strip()]
        if equals:
            for_one.setdefault(task.strip().upper(), []).extend(rows)
        else:
            for_all.extend(rows)
    return for_all, for_one


def test_files_of(root: Path) -> Dict[str, str]:
    """{module name: its path from the root} of every test module run_tests.py would find under `root`."""
    found: Dict[str, str] = {}
    for folder in TEST_DIRS:
        start = Path(root) / folder
        if start.is_dir():
            for path in sorted(start.rglob("test_*.py")):
                found.setdefault(path.stem, path.relative_to(root).as_posix())
    return found


def tests_named(record: dict, known: Dict[str, str]) -> Dict[str, List[str]]:
    """{"changed": the test files the candidate changes or adds, "named": the further test files its `done` text names
    on a line that BEGINS with `TESTS:` - every word there that ends in .py, as tools/swarm.py `named_tests` reads it -
    and that the copy holds, "missing": named there and not in the copy (said, not run)} - each as the path run_tests.py
    takes with --only. `known`: test_files_of(the copy the candidate is laid in)."""
    changed, named, missing = [], [], []
    for item in record.get("files") or []:
        path = str(item.get("path"))
        if not item.get("delete") and re.search(r"(^|/)tests/test_[^/]+\.py$", path) and path not in changed:
            changed.append(path)
    there = set(known.values())
    for line in TESTS_LINE.findall(str(record.get("result") or "")):
        for word in re.split(r"[\s,;]+", line):
            word = word.strip(" ,;`'\"().")
            if not word.endswith(".py"):
                continue
            path = Path(word).as_posix()
            if path not in changed and path not in named and path not in missing:
                (named if path in there else missing).append(path)
    return {"changed": changed, "named": named, "missing": missing}


def never_not_quick(path: str) -> bool:
    return any(name in path for name in NEVER_NOT_QUICK)


ASSUMED_TEST_S = {"test_route_run": 3600.0, "test_route_critical": 900.0}    # ASSUMED, by day: the CHECKER's pitfall (50 to
#                                                 64 minutes) and my own runs of 12-08 (5 to 26 minutes). For an order only.


def tests_guess(place: Place, modules: Iterable[str]) -> float:
    """The seconds these test modules may take beside other work - FOR THE ORDER of the candidates' tests alone (the short
    first: a candidate's part 1 is said when ITS tests are read): a module's last time in this program's own results
    (results/auto/runs/*.tests.jsonl, run_tests.py's `seconds`), else the assumed figure of a long one, else two minutes."""
    known: Dict[str, float] = {}
    folder = place.auto / "runs"
    for path in sorted(folder.glob("*.tests.jsonl"), key=lambda path: path.stat().st_mtime) if folder.is_dir() else []:
        try:
            lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            continue
        for line in lines:
            try:
                entry = json.loads(line)
            except ValueError:
                continue
            if isinstance(entry, dict) and isinstance(entry.get("seconds"), (int, float)):
                known[Path(str(entry.get("module"))).stem] = float(entry["seconds"])
    return sum(known.get(Path(module).stem, ASSUMED_TEST_S.get(Path(module).stem, 120.0)) for module in modules)


# --------------------------------------------------------------------------------------------- the bytes of a record
def merge3(current: bytes, base: bytes, other: bytes) -> Tuple[bytes, int]:
    """`git merge-file -p current base other` -> (the merged bytes, the number of conflicts; -1: git said no).
    BYTES all the way: the files' own line ends stay (prepare_night.py's merge_shared, restamp.py's merged)."""
    with tempfile.TemporaryDirectory() as scratch:
        names = []
        for name, data in (("current", current), ("base", base), ("other", other)):
            path = Path(scratch) / name
            path.write_bytes(data)
            names.append(str(path))
        done = subprocess.run(["git", "merge-file", "-p", *names], capture_output=True, stdin=subprocess.DEVNULL,
                              creationflags=NO_WINDOW, timeout=120)
    return done.stdout, (done.returncode if 0 <= done.returncode < 127 else -1)


def only_adds(short: bytes, long: bytes) -> bool:
    """Is `long` the lines of `short` with further lines put in, nothing taken away and nothing changed? (a file that
    is NEW in two records has no base to merge on: where one carries the other whole, it is the two together)"""
    first, second = short.splitlines(keepends=True), long.splitlines(keepends=True)
    codes = difflib.SequenceMatcher(None, first, second, autojunk=False).get_opcodes()
    return all(code[0] in ("equal", "insert") for code in codes)


def record_folder(place: Place, record: dict) -> Path:
    return place.auto / str(record.get("id")) / f"record_{record_key(record)}"


def save_record(place: Place, record: dict) -> dict:
    """AT FIRST SIGHT of a `done`: the candidate's bytes (from the record's source, where they are the record's) and
    the base's bytes (the tree's file, where it is still the record's base) are kept in results/auto/<task>/
    record_<key>/ - a later three-way merge needs the base, and the tree will have moved by then. Done once."""
    folder = record_folder(place, record)
    told = read_json(folder / "saved.json")
    if told is not None:
        return told
    told = {"task": record.get("id"), "key": record_key(record), "saved_at": now(), "source": record.get("source"), "files": {}}
    for item in record.get("files") or []:
        path = str(item["path"])
        candidate = None if item.get("delete") else read_bytes(Path(str(record.get("source") or "")) / path)
        base = place.tree_bytes(path)
        entry = {"candidate": sha_of(candidate) == item.get("sha256") and candidate is not None,
                 "base": sha_of(base) == item.get("base") and base is not None}
        for name, data in (("candidate", candidate), ("base", base)):
            if entry[name]:
                target = folder / name / path
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(data)
        told["files"][path] = entry
    write_json(folder / "saved.json", told)
    return told


def blobs_of(place: Place, path: str, most: int = 40) -> Iterable[bytes]:
    """The bytes the tree's file had at its last commits - as the blob has them and with CRLF line ends (git keeps LF
    where the tree's file has CRLF: core.autocrlf=input). Whoever asks must know the sha256 it looks for."""
    log = subprocess.run(["git", "log", f"-{most}", "--format=%H", "--", path], cwd=str(place.root), capture_output=True,
                         text=True, stdin=subprocess.DEVNULL, creationflags=NO_WINDOW, timeout=120)
    for commit in log.stdout.split():
        shown = subprocess.run(["git", "show", f"{commit}:{path}"], cwd=str(place.root), capture_output=True,
                               stdin=subprocess.DEVNULL, creationflags=NO_WINDOW, timeout=120)
        if shown.returncode == 0:
            yield shown.stdout
            yield shown.stdout.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")


def find_base(place: Place, record: dict, path: str, wanted: str, blobs: Optional[Callable] = None) -> Optional[bytes]:
    """The bytes whose sha256 is the record's `base` of a file: saved by this program at first sight, saved by the
    CHECKER (verify/restamp/<task>/base), or a state of the tree's file in its history. None: found nowhere."""
    for folder in (record_folder(place, record) / "base", place.saved_by_checker / str(record.get("id")) / "base"):
        data = read_bytes(folder / path)
        if data is not None and sha_of(data) == wanted:
            return data
    for data in (blobs or blobs_of)(place, path):
        if sha_of(data) == wanted:
            return data
    return None


def lineage_bytes(place: Place, parent: Optional[dict], path: str, blobs: Optional[Callable] = None) -> Optional[bytes]:
    """THE LINEAGE (D-082; the tool's `done --built-on`): the bytes of the record this one was DEVELOPED FROM, for one
    file - what a three-way merge of the child takes as its base, as the tool's own merged move does (tools/swarm.py
    lineage_base). From the parent's source where that still holds the recorded bytes, else what was saved of it at
    first sight (results/auto/<parent>/record_*/candidate), else the CHECKER's save (verify/restamp/<parent>/candidate),
    else a state of the tree's file in its history. None: no parent, the parent does not name the file, or its bytes
    are found nowhere - then the record's own base is the base, as without a lineage."""
    if not parent:
        return None
    wanted = next((item.get("sha256") for item in parent.get("files") or []
                   if str(item.get("path")) == path and not item.get("delete")), None)
    if not wanted:
        return None
    held = read_bytes(Path(str(parent.get("source") or "")) / path) if parent.get("source") else None
    if held is not None and sha_of(held) == wanted:
        return held
    for folder in (record_folder(place, parent) / "candidate", place.saved_by_checker / str(parent.get("id")) / "candidate"):
        data = read_bytes(folder / path)
        if data is not None and sha_of(data) == wanted:
            return data
    for data in (blobs or blobs_of)(place, path):
        if sha_of(data) == wanted:
            return data
    return None


def moved_ancestor_bytes(place: Place, parent: Optional[dict], path: str,
                         blobs: Optional[Callable] = None) -> Tuple[Optional[bytes], str]:
    """THE LINEAGE UP THE LINE: (the bytes, the task) of the NEAREST record up the line `parent`, its `built_on`, ...
    that HAS MOVED and names `path` - what the tree's file carries of that record is no change of the child's, so the
    child's three-way merge goes over those bytes (the tool since 12-09 23:09: `merged over the nearest record up its
    line that holds the file`). A record of the line that has NOT moved (said `done`, or `verified` and waiting) is
    passed over: the child's own bytes carry its lines. (None, ""): no such record - the child's own base is the base."""
    seen: set = set()
    record = parent
    while record and str(record.get("id")) not in seen:
        seen.add(str(record.get("id")))
        if record.get("status") == MOVED:
            held = lineage_bytes(place, record, path, blobs)
            if held is not None:
                return held, str(record.get("id"))
        above = str(record.get("built_on") or "")
        record = task_record(place, above) if above else None
        if record is not None and not record.get("files"):
            record = None
    return None, ""


def stands(place: Place, record: dict, blobs: Optional[Callable] = None, parent: Optional[dict] = None) -> dict:
    """Can this record be laid on the tree as it is NOW, and with which bytes?
    -> {"task", "key", "ok", "why" (one line for the builder when not ok), "builder", "checker", "switches", "built_on",
        "files": {path: {"recorded", "base", "tree_now", "delete", "final" (bytes | None), "final_sha256", "how"}},
        "merged_onto_tree": {path: sha256 of the merged bytes}}
    `how` of a file: as recorded | in the tree already | merged onto the tree [over <PARENT>'s bytes] | deleted.
    `parent`: the record this one was built on (its `built_on`, or `pass --parent CHILD=PARENT`), or None - where the
    tree moved under a file of the child, the merge goes over the bytes of the NEAREST record up that line that has
    moved and names the file (moved_ancestor_bytes); a record of the line that has not moved is carried by the
    child's own bytes. A record that is `verified` (stamped, waiting for its move) is laid like one said `done`."""
    out = {"task": record.get("id"), "key": record_key(record), "ok": False, "why": "", "status": record.get("status"),
           "builder": record.get("owner") or record.get("role"), "checker": ", ".join(checkers_of(record)),
           "checkers": checkers_of(record),
           "switches": switches_of(record), "finished_at": record.get("finished_at"), "files": {}, "merged_onto_tree": {},
           "built_on": str((parent or {}).get("id") or record.get("built_on") or "")}
    if record.get("status") not in LAYABLE:
        out["why"] = f"its status is `{record.get('status')}`, not `done` (nor `verified`: stamped and waiting for its move)"
        return out
    if not record.get("source") or not record.get("files"):
        out["why"] = "its record names no source or no file"
        return out
    for item in record["files"]:
        path, recorded, base = str(item["path"]), item.get("sha256"), item.get("base")
        tree_now = place.tree_bytes(path)
        entry = {"recorded": recorded, "base": base, "tree_now": sha_of(tree_now), "delete": bool(item.get("delete")),
                 "final": None, "final_sha256": None, "how": ""}
        out["files"][path] = entry
        if entry["delete"]:
            if tree_now is not None and sha_of(tree_now) != base:
                out["why"] = f"the tree changed under it: {path}, which it deletes, is no longer its base"
                return out
            entry["how"] = "deleted"
            continue
        candidate = read_bytes(Path(record["source"]) / path)
        if sha_of(candidate) != recorded:
            out["why"] = f"its source changed after `done`: {path}"
            return out
        if sha_of(tree_now) == base:
            entry.update(final=candidate, how="as recorded")
        elif sha_of(tree_now) == recorded:
            entry.update(final=candidate, how="in the tree already")
        elif base is None or tree_now is None:
            out["why"] = (f"it no longer merges onto the tree: {path} " + ("came new into the tree with other bytes"
                          if base is None else "is gone from the tree") + " - sync, and `done` again")
            return out
        else:
            # built on a record that IS IN THE TREE by now (moved: `complete`): what the tree's file carries of the parent
            # is no change of the child's - the merge goes over the parent's bytes, as the tool's merged move does. A
            # parent that has not moved is not in the tree: the child carries its lines, and its own base is the base
            # UP THE LINE (12-09, B-418 on B-416 on B-415 on B-414: meander.py is B-414's, two records up; and B-416
            # while B-415 stood `verified`): the nearest record of the line that HAS MOVED and names the file - a
            # record of the line that has not moved is carried by the child's own bytes and is passed over
            over, over_id = moved_ancestor_bytes(place, parent, path, blobs)
            was = over if over is not None else find_base(place, record, path, base, blobs)
            if was is None:
                out["why"] = (f"the tree changed under it ({path}) and the bytes of its base {str(base)[:12]} are found "
                              f"nowhere (saved bytes, the tree's history) - sync, and `done` again")
                return out
            merged, conflicts = merge3(tree_now, was, candidate)
            if conflicts != 0:
                out["why"] = (f"it no longer merges onto the tree: {path} ({conflicts} conflict(s) with what moved since "
                              f"its `done`) - sync, merge, and `done` again")
                return out
            entry.update(final=merged, how="merged onto the tree" + (f" over {over_id}'s bytes" if over is not None else ""))
            out["merged_onto_tree"][path] = sha_of(merged)
        entry["final_sha256"] = sha_of(entry["final"])
    out["ok"] = True
    return out


def together(place: Place, stood: List[dict]) -> dict:
    """THE BYTES OF ONE COPY FOR SEVERAL CANDIDATES, planned in memory before any file is written: candidate after
    candidate in the order given (longest waiting first; a record BUILT ON another after that one); a file two of them
    name is merged three ways on the tree's file (`git merge-file -p <kept> <tree's> <theirs>`). THE LINEAGE (D-082): a
    record developed from another record's bytes (`built_on`: B-311 from B-317) carries that record's lines - laid
    after its parent it is merged over THE PARENT'S OWN bytes (as that record stands on the tree), not over the
    tree's: where only the parent lies there, the child's own bytes are the result; where a third candidate was merged
    into the file between them, its lines stay. A parent that is not laid (stamped and waiting for its move, or left
    out) is CARRIED: the child's bytes hold its lines, and the plan says so. A candidate with a real conflict is left out WHOLE -
    nothing of it is in the plan - and both builders are named.
    -> {"laid": [task], "files": {path: {"bytes", "sha256", "delete", "tasks", "how"}}, "left_out": {task: why},
        "conflicts": [{"task", "with", "file", "why"}], "carries": {child: its parent, where that one is not laid}}"""
    files: Dict[str, dict] = {}
    laid: List[str] = []
    left_out: Dict[str, str] = {}
    conflicts: List[dict] = []
    carries: Dict[str, str] = {}
    waiting = list(stood)
    ordered: List[dict] = []
    while waiting:                                            # a parent before its child, the given order otherwise
        ready = next((one for one in waiting
                      if not any(other["task"] == one.get("built_on") for other in waiting if other is not one)), waiting[0])
        ordered.append(ready)
        waiting.remove(ready)
    finals: Dict[str, Dict[str, Optional[bytes]]] = {}        # {a task laid: {path: ITS OWN bytes (stands), not the plan's}}
    for one in ordered:
        task, trial, why, against, where = one["task"], {}, "", [], ""
        parent = str(one.get("built_on") or "")
        over = finals.get(parent)                             # its parent lies in this plan: {path: the parent's bytes}
        if parent and over is None:
            carries[task] = parent
        for path, item in one["files"].items():
            mine, kept = item["final"], files.get(path)
            if kept is None:
                trial[path] = {"bytes": mine, "delete": item["delete"], "tasks": [task], "how": item["how"]}
                continue
            against, where = list(kept["tasks"]), path
            if kept["delete"] != item["delete"]:
                why = f"{path}: one of the two deletes it"
            elif kept["bytes"] == mine:
                trial[path] = dict(kept, tasks=kept["tasks"] + [task])
            elif over is not None and over.get(path) is not None:
                if kept["bytes"] == over[path]:               # only its parent lies there: the child's bytes carry it
                    trial[path] = {"bytes": mine, "delete": False, "tasks": kept["tasks"] + [task],
                                   "how": f"its own bytes: built on {parent}, whose bytes lay there"}
                else:
                    merged, count = merge3(kept["bytes"], over[path], mine)
                    if count != 0:
                        why = (f"a real conflict on {path} ({count} conflict(s) in the three-way merge over the bytes of "
                               f"{parent}, which it was built on)")
                    else:
                        trial[path] = {"bytes": merged, "delete": False, "tasks": kept["tasks"] + [task],
                                       "how": f"merged three ways over the bytes of {parent}, which it was built on"}
            else:
                tree = place.tree_bytes(path)
                if tree is None:                              # new in both records: no base to merge on
                    if only_adds(kept["bytes"], mine):
                        trial[path] = {"bytes": mine, "delete": False, "tasks": kept["tasks"] + [task],
                                       "how": f"new in both records: {task}'s bytes carry every line of the other's"}
                    elif only_adds(mine, kept["bytes"]):
                        trial[path] = dict(kept, tasks=kept["tasks"] + [task],
                                           how=f"new in both records: the bytes laid before carry every line of {task}'s")
                    else:
                        why = f"{path} is new in both records, with lines of their own on each side"
                else:
                    merged, count = merge3(kept["bytes"], tree, mine)
                    if count != 0:
                        why = f"a real conflict on {path} ({count} conflict(s) in the three-way merge on the tree's file)"
                    else:
                        trial[path] = {"bytes": merged, "delete": False, "tasks": kept["tasks"] + [task],
                                       "how": "merged three ways on the tree's file"}
            if why:
                break
        if why:
            left_out[task] = f"{why} with {', '.join(against)}"
            conflicts.append({"task": task, "with": against, "file": where, "why": why})
            carries.pop(task, None)
            continue
        files.update(trial)
        laid.append(task)
        finals[task] = {path: item["final"] for path, item in one["files"].items() if not item["delete"]}
    for entry in files.values():
        entry["sha256"] = sha_of(entry["bytes"])
    return {"laid": laid, "files": files, "left_out": left_out, "conflicts": conflicts, "carries": carries}


def runner_parts(root: Path) -> Dict[str, Dict[str, str]]:
    """bench/run_benchmark.py's own reading of a folder: {part: {file: hash}} for engine, judge, knowledge."""
    return beside("run_benchmark").fingerprint_parts(Path(root), judge=Path(root) / "no_judge_inputs_here")


def parts_named(place: Place, record: dict, parts: Optional[Callable] = None) -> Dict[str, str]:
    """{path: engine | judge | knowledge | none} for the files of a record - ASKED OF THE RUNNER, not matched by path
    here: the record's files are laid alone into a scratch folder (a deleted file with the tree's bytes) and the
    runner's fingerprint says in which part each of them counts. `none`: tests, tools, documents, bench/."""
    with tempfile.TemporaryDirectory() as scratch:
        for item in record.get("files") or []:
            path = str(item["path"])
            data = place.tree_bytes(path) if item.get("delete") else read_bytes(Path(str(record.get("source") or "")) / path)
            target = Path(scratch) / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data or b"")
        read = (parts or runner_parts)(Path(scratch))
    found = {str(item["path"]): "none" for item in record.get("files") or []}
    for part in ("engine", JUDGE_PART, "knowledge"):
        for name in read.get(part) or {}:
            if name in found:
                found[name] = part
    return found


def kind_of(parts: Dict[str, str]) -> str:
    """What a pass does with a candidate: `rows` (it can change a board), `judge` (never an automatic pass), `tests`
    (no board can change: its tests only)."""
    named = set(parts.values())
    if JUDGE_PART in named:
        return "judge"
    return "rows" if named & set(BOARD_PARTS) else "tests"


# --------------------------------------------------------------------------------------------- copies
class Problem(RuntimeError):
    """Something this program cannot go on from: said in one line; nothing rests on a half-made step."""


def fresh_copy(place: Place, name: str) -> dict:
    """A FRESH copy of the tree as it stands (`swarm.py workcopy <ROLE> --name <name>`; an older copy of that name is
    deleted first by the same tool - the only way a copy goes). A candidate is laid into a fresh copy only.
    -> {"name", "root", "commit"}"""
    root = place.work / name
    if root.exists():
        code, said = place.ask("workcopy", place.role, "--name", name, "--delete")
        if code != 0 or root.exists():
            raise Problem(f"the copy {root} could not be deleted: {said.strip()[-200:]}")
    code, said = place.ask("workcopy", place.role, "--name", name)
    base = read_json(root / ".base.json") or {}
    if code != 0 or not base:
        raise Problem(f"no fresh copy {root}: {said.strip()[-200:]}")
    return {"name": name, "root": str(root), "commit": base.get("commit") or "", "made": base.get("made")}


def write_plan(copy_root: Path, files: Dict[str, dict]) -> List[dict]:
    """The planned bytes of together() into a copy; every file is read back: `agree` = what lies there is what was
    planned. -> one line a file."""
    lines = []
    for path, entry in sorted(files.items()):
        target = Path(copy_root) / path
        if entry["delete"]:
            if target.exists():
                target.unlink()
            laid = sha_of(read_bytes(target))
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(entry["bytes"])
            laid = sha_of(read_bytes(target))
        lines.append({"path": path, "sha256": laid, "planned": entry["sha256"], "agree": laid == entry["sha256"],
                      "delete": entry["delete"], "tasks": list(entry["tasks"]), "how": entry["how"]})
    return lines


# --------------------------------------------------------------------------------------------- the same tree, the same switches
def tries_of(text) -> List[str]:
    return sorted(word for word in str(text or "").replace(" ", "").split(",") if word)


def copy_key(root: Path, tries: Iterable[str] = (), parts: Optional[Callable] = None) -> dict:
    """WHAT A BOARD CAN DEPEND ON, of a folder with an engine in it: the runner's own fingerprints of the engine
    (pcbx/ without checker/, tests left out) and of the knowledge (the kept switches are in it), twelve digits each,
    and the switches tried. The commit says nothing here: a moved tool or test changes the commit and no board."""
    prints = beside("run_benchmark").fingerprint((parts or runner_parts)(Path(root)))
    return {"engine": prints["engine"]["sha256"][:12], "knowledge": prints["knowledge"]["sha256"][:12],
            "try": sorted(tries)}


def run_key(run: dict) -> Optional[dict]:
    """The same key, read from a run.json (the state the run executed)."""
    prints = run.get("fingerprint_end") or run.get("fingerprint_start") or {}
    engine = str((prints.get("engine") or {}).get("sha256") or "")[:12]
    knowledge = str((prints.get("knowledge") or {}).get("sha256") or "")[:12]
    if not engine or not knowledge:
        return None
    return {"engine": engine, "knowledge": knowledge, "try": tries_of(run.get("try"))}


def key_text(key: dict) -> str:
    return f"{key['engine']}_{key['knowledge']}_{'+'.join(key['try']) or 'plain'}"


def alone_windows(place: Place) -> List[Tuple[datetime, Optional[datetime], str]]:
    """THE PC ALONE: the pairs run_start / run_end of swarm/EVENTS.jsonl as (from, to, label); a window that is still
    on has no `to`. Only the CHECKER and the coordinator open one - this program never does."""
    pairs: List[Tuple[datetime, Optional[datetime], str]] = []
    opened = None
    try:
        lines = (place.swarm_dir / "EVENTS.jsonl").read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return pairs
    for line in lines:
        if '"run_start"' not in line and '"run_end"' not in line:
            continue
        try:
            entry = json.loads(line)
        except ValueError:
            continue
        at = moment(entry.get("time"))
        if at is None:
            continue
        if entry.get("event") == "run_start":
            if opened is not None:                           # a start without its end: closed by the next start
                pairs.append((opened[0], at, opened[1]))
            opened = (at, str(entry.get("text") or "a timed window"))
        elif entry.get("event") == "run_end" and opened is not None:
            pairs.append((opened[0], at, opened[1]))
            opened = None
    if opened is not None:
        pairs.append((opened[0], None, opened[1]))
    return pairs


def window_of(windows: List[Tuple[datetime, Optional[datetime], str]], started, finished) -> Optional[str]:
    """The label of the ONE window both moments lie in - a run is ALONE when its start and its end do; else None."""
    first, last = moment(started), moment(finished)
    if first is None or last is None:
        return None
    for begins, ends, label in windows:
        if begins <= first and (ends is None or last <= ends):
            return label
    return None


def manifest_rows(place: Place) -> Dict[str, dict]:
    rows: Dict[str, dict] = {}
    for name in ("manifest.json", "manifest_v2.json"):
        for row in (read_json(place.root / "bench" / name) or {}).get("rows", []):
            rows.setdefault(str(row.get("id")), row)
    return rows


def run_dir(place: Place, run_id: str) -> Path:
    """The folder of a run: among this program's own runs (the runner's root), else - a run of the tree's own runner: M1,
    the floor's - under the tree's results/runs. One folder where the program has no runner root of its own."""
    own = place.runs / run_id
    if own.is_dir() or place.reference_runs == place.runs:
        return own
    other = place.reference_runs / run_id
    return other if other.is_dir() else own


def board_file(place: Place, run_id: str, row_id: str, manifest: Dict[str, dict]) -> Optional[bytes]:
    """The bytes of a row's result board where the file still lies (out/<the input's name>, as the runner's rejudge
    reads it); None where the runner's `clean` took it away."""
    name = Path(str((manifest.get(row_id) or {}).get("input") or "")).name
    return read_bytes(run_dir(place, run_id) / row_id / "out" / name) if name else None


def board_sha(place: Place, run_id: str, row_id: str, manifest: Dict[str, dict], written_down: bool = False) -> Optional[str]:
    """The sha256 of a row's result board: of the file itself where it lies, else what bench/score.py wrote down
    (`board_sha256`: the runner's `clean` takes boards away - a result keeps the hash, never a path). `written_down`:
    take the written hash first and read no board (the index of the old runs: hundreds of boards)."""
    noted = (read_json(run_dir(place, run_id) / row_id / "score.json") or {}).get("board_sha256")
    if written_down and noted:
        return noted
    data = board_file(place, run_id, row_id, manifest)
    return sha_of(data) if data is not None else noted


# THE SAME WITH IDS APART (the coordinator, 2026-12-08 20:57; until A-120 gives the tree a helper of its own): KiCad
# gives every item it writes an id, and two runs of ONE engine on ONE input can differ in those ids and in nothing else
# (the RP2040_minimal scenes, 12-08: every uuid of the segments, the vias and 68 footprint properties, no other byte).
IDS = re.compile(rb'\((uuid|tstamp)\s+"?[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}"?\)')
_APART: Dict[Tuple[str, str, str], Optional[str]] = {}       # (the runs' folder, run, row) -> ids_apart of its board


def ids_apart(data: Optional[bytes]) -> Optional[str]:
    """The sha256 of a board with its ids taken out: every `(uuid "...")` and `(tstamp ...)` token is emptied and no
    other byte is touched. Two boards with this hash in common have the same copper, parts and zones. An id that is
    NAMED somewhere else (the `members` of a group) stays where it is: such boards are not the same here either, and
    the judge is asked - a row is never called `differs` for ids alone, and never `same` for more than ids."""
    return None if data is None else sha_of(IDS.sub(rb"(\1)", data))


def apart_of(place: Place, run_id: str, row_id: str, manifest: Dict[str, dict]) -> Optional[str]:
    """ids_apart of a finished run's board, read once a program run (a finished run's board does not change); None
    where the board's file is gone - then nothing is known, and nothing is remembered."""
    mark = (str(run_dir(place, run_id)), run_id, row_id)      # WHERE THE RUN LIES: the program's own runs or the tree's
    if mark not in _APART:
        read = ids_apart(board_file(place, run_id, row_id, manifest))
        if read is None:
            return None
        _APART[mark] = read
    return _APART[mark]


def speed_of(place: Place, run_id: str) -> Optional[float]:
    """The speed probe's number of a run that can be compared: the median of the units at once BEFORE it (D-074)."""
    probe = read_json(run_dir(place, run_id) / "speed_probe.json") or read_json(place.auto / "runs" / f"{run_id}.speed.json") or {}
    return (probe.get("before") or {}).get("unit_s_median")


def alone_runs(place: Place, windows: Optional[list] = None, save: bool = True) -> Dict[str, dict]:
    """Every finished run that had the PC alone: {run id: {"key", "jobs", "started", "finished", "window", "speed",
    "boards": {row: sha256}}}. Kept in results/auto/tree/alone_runs.json - a finished run does not change, so each is
    read once; a run that was not alone is remembered as such. `save` False (a plan): nothing is written."""
    kept_at = place.auto / "tree" / "alone_runs.json"
    kept = read_json(kept_at) or {}
    known, not_alone = dict(kept.get("runs") or {}), list(kept.get("not_alone") or [])
    windows = alone_windows(place) if windows is None else windows
    manifest = manifest_rows(place)
    changed = False
    folders: List[Path] = []
    for home in dict.fromkeys([place.reference_runs, place.runs]):       # the tree's runs, then a second runner's own
        folders += sorted(home.iterdir()) if home.is_dir() else []
    for folder in folders:
        run_id = folder.name
        if not folder.is_dir() or run_id.endswith(".rejudged") or run_id in known or run_id in not_alone:
            continue
        run = read_json(folder / "run.json")
        if not run or not run.get("finished"):
            continue                                          # still going, or cut: looked at again next time
        window, key = window_of(windows, run.get("started"), run.get("finished")), run_key(run)
        changed = True
        if window is None or key is None:
            not_alone.append(run_id)
            continue
        boards = {row: board_sha(place, run_id, row, manifest, written_down=True) for row in run.get("rows") or []}
        known[run_id] = {"key": key, "jobs": run.get("jobs"), "started": run.get("started"), "finished": run.get("finished"),
                         "window": window[:160], "speed": speed_of(place, run_id),
                         "boards": {row: sha for row, sha in boards.items() if sha}}
    if changed and save:
        write_json(kept_at, {"schema": SCHEMA, "written": now(), "runs": known, "not_alone": not_alone,
                             "what": "runs whose start and end lie inside ONE pair run_start / run_end of "
                                     "swarm/EVENTS.jsonl: the PC alone. key = the runner's fingerprints + the try set"})
    return known


def reference_boards(runs: Dict[str, dict], key: dict) -> Dict[str, Dict[str, List[str]]]:
    """{row: {sha256: [the runs alone that made this board]}} for THE SAME TREE and THE SAME SWITCHES (`key`). A row
    with two hashes is a row that does not give one board even with the PC alone: either of them is `same`."""
    found: Dict[str, Dict[str, List[str]]] = {}
    for run_id, facts in sorted(runs.items()):
        if facts.get("key") != key:
            continue
        for row, sha in (facts.get("boards") or {}).items():
            found.setdefault(row, {}).setdefault(sha, []).append(run_id)
    return found


# --------------------------------------------------------------------------------------------- the reference carried
# THE COORDINATOR, 12-08 23:15: the tree's reference boards need not be run again while they can be CARRIED. A run with
# the PC alone is a run of the tree AS IT STOOD THEN; every move since then that was stamped with `its switch off, the
# quick boards are the tree's` (part 1, `switch_waits`), or whose record says no row can reach it (`ROWS: none`), left
# the quick boards as they were - so the quick boards of the tree as it stands ARE that run's boards, and an off-run is
# compared with them directly. Only a row whose off-board is NOT the carried board gets the tree's own run beside it.
# WHAT A `same` BY CARRY IS WORTH (said to the coordinator 23:23): a board that differs never reads `same`; the one wrong
# verdict it can give is a candidate that, switched off, puts the old board BACK in a row where the tree had left it.
# Moves proven together in one off-run are proven as a set; a merged move's bytes were never run on a row; `ROWS: none`
# is the record's word, not bytes. Each move is named in the result with HOW it is carried. THE QUICK ROWS ONLY.
TASK_OF_COMMIT = re.compile(r"([A-Z]{1,3}-\d+[a-z]?)\b")
CARRY_LOOKS_AT = 12                       # the latest runs alone without a switch that are looked at for a carry (a night
#                                           leaves several: the floor's engine, a candidate's rows - each is read once);
#                                           with `rows`, only runs that HOLD a row still wanted count (carry, 12-10)


def tree_commit_of(place: Place, run: dict, parts: Optional[Callable] = None) -> str:
    """THE COMMIT A RUN'S ENGINE IS THE TREE OF - '' unless it can be shown: the run names the copy its engine was taken
    from (run.json `state.engine_source`); that copy is a work copy of the tool's own making (`.base.json`: the commit
    it was made at and the hash of every file then); it still holds what the run executed (the runner's fingerprints of
    the copy now are the run's); and every engine and knowledge file in it has the hash it was made with - nothing
    laid, nothing added (a file the copy does not record, because git does not hold it - a router's executable - must
    be the tree's own file as it lies now). Then the run is a run of the tree as it stood at that commit, with what
    was kept then."""
    source = str((run.get("state") or {}).get("engine_source") or "")
    if not source:
        return ""
    root = Path(source) if Path(source).is_absolute() else place.root / source
    base = read_json(root / ".base.json") or {}
    made_with = base.get("files") or {}
    if not base.get("commit") or not made_with:
        return ""
    read = (parts or runner_parts)(root)
    if copy_key(root, tries_of(run.get("try")), parts=lambda _root: read) != run_key(run):
        return ""
    for part in BOARD_PARTS:
        for name, value in (read.get(part) or {}).items():
            digest = value if re.fullmatch(r"[0-9a-f]{64}", str(value)) else sha_of(read_bytes(root / name))
            wanted = made_with.get(name)
            if wanted is None:                                # a file the tool's copy does not record - it is not in git
                wanted = sha_of(place.tree_bytes(name))       # (the routers' executables under pcbx/ext): the tree's own
            if wanted != digest:                              # file decides, as it lies now
                return ""
    return str(base["commit"])


def moves_since(place: Place, older: str, newer: str) -> Optional[List[dict]]:
    """[{"commit", "subject", "files"}] of the tree's history after `older` up to `newer`, oldest first: the commits
    that touch a file a board can depend on - pcbx/ and knowledge/, a folder of tests left out (the judge, pcbx/checker,
    is NOT left out: a commit there needs its word like any other). None: git said no (`older` is no ancestor)."""
    asked = subprocess.run(["git", "merge-base", "--is-ancestor", older, newer], cwd=str(place.root), capture_output=True,
                           stdin=subprocess.DEVNULL, creationflags=NO_WINDOW, timeout=60)
    if asked.returncode != 0:
        return None
    log = subprocess.run(["git", "log", "--reverse", "--name-only", "--format=%x01%h%x09%s", f"{older}..{newer}", "--",
                          "pcbx", "knowledge"], cwd=str(place.root), capture_output=True, text=True, encoding="utf-8",
                         errors="replace", stdin=subprocess.DEVNULL, creationflags=NO_WINDOW, timeout=120)
    if log.returncode != 0:
        return None
    found = []
    for block in log.stdout.split("\x01")[1:]:
        lines = [line.strip() for line in block.splitlines() if line.strip()]
        commit, _, subject = lines[0].partition("\t")
        files = [line for line in lines[1:] if "tests" not in line.split("/")[:-1]]
        if files:
            found.append({"commit": commit, "subject": subject, "files": files})
    return found


def carry(place: Place, runs: Dict[str, dict], commit: str, tree_key: dict, kept: List[str], parts: Optional[Callable] = None,
          history: Optional[Callable] = None, save: bool = True, rows: Optional[Iterable[str]] = None) -> dict:
    """THE RUNS WITH THE PC ALONE WHOSE QUICK BOARDS STAND FOR THE TREE AT `commit` (see the text above) - ROW BY ROW.
    `rows`: the rows a carry is wanted for (the quick set). Each row is carried from the LATEST run alone without a
    switch that HOLDS it and can be carried to this tree; a run that holds no row still wanted is not looked at at all.
    (The CHECKER's finding on the real tree, 12-10: the latest plain run alone was n3_off_lumenpnp_mobo_route - one row,
    no quick board in it - and the form before took that ONE run: nothing was carried and all seventeen quick rows
    would have got the tree's own run beside them.) A row the tree's own run alone holds needs no carry.
    No `rows`: the latest run that can be carried, whatever it holds (the form before 12-10; a plan by hand).
    -> {"run": the newest run something is carried from or '', "commit" / "key" / "over": of THAT run,
        "by_row": {row: the run its board is carried from}, "runs": {run: {"commit", "key", "over": [{"commit",
        "task", "how"}]}} - each run with the moves IT is carried over, "rows_without": the rows wanted and not
        carried, "passed_over": {"runs": how many runs alone held no row still wanted, "newest": the first six of
        them}, "why": '' or why nothing (or not every row) is carried, "tried": [{"run", "why"}]}
    A move is carried by (1) its part-1 stamp - `switch_waits` with a switch the tree does not keep; (2) a checker's word
    in results/auto/tree/carried.json ({"moves": {task: {"by", "how"}}} - written by a checker with what was measured:
    a move whose record does not say it); (3) its record's own word `ROWS: none`. Anything else ends the carry of
    that run: a commit without a task, a move with rows of its own, a switch the tree keeps now and did not keep then.
    `save` False (a plan): what was read of a run is not written down."""
    out = {"run": "", "commit": "", "key": None, "over": [], "why": "", "tried": [], "by_row": {}, "runs": {}, "rows_without": []}
    own = reference_boards(runs, tree_key)
    wanted = None if rows is None else [row for row in dict.fromkeys(rows) if row not in own]
    if (own and rows is None) or (rows is not None and not wanted):
        out["why"] = "the tree as it stands has a run with the PC alone of its own"
        return out
    word = (read_json(place.auto / "tree" / "carried.json") or {}).get("moves") or {}
    known_at = place.auto / "tree" / "commits.json"
    known = read_json(known_at) or {}
    plain = [(run_id, facts) for run_id, facts in runs.items() if not (facts.get("key") or {}).get("try")]
    plain.sort(key=lambda item: str(item[1].get("finished") or ""), reverse=True)
    looked = 0
    passed_over: List[str] = []
    for run_id, facts in plain:
        holds: List[str] = []
        if wanted is not None:
            holds = [row for row in wanted if row not in out["by_row"] and row in (facts.get("boards") or {})]
            if not holds:
                passed_over.append(run_id)                    # it holds no row still wanted: passed over and NAMED,
                continue                                      # not looked at, not counted
        if looked >= CARRY_LOOKS_AT:
            break
        looked += 1
        run = read_json(run_dir(place, run_id) / "run.json") or {}
        if run_id not in known:
            known[run_id] = tree_commit_of(place, run, parts)
            if save:                                          # a finished run and its copy are read once
                write_json(known_at, known)
        then = known[run_id]
        if not then:
            out["tried"].append({"run": run_id, "why": "its engine is not shown to be the tree of a commit"})
            continue
        source = str((run.get("state") or {}).get("engine_source") or "")
        kept_then = kept_switches(Path(source) if Path(source).is_absolute() else place.root / source)
        if sorted(kept_then) != sorted(kept):
            out["tried"].append({"run": run_id, "why": "the tree keeps other switches now than it did then: "
                                 + ", ".join(sorted(set(kept) ^ set(kept_then)))[:200]})
            continue
        moves = (history or place.history or moves_since)(place, then, commit)
        if moves is None:
            out["tried"].append({"run": run_id, "why": f"its commit {then} is not in the history of {commit}"})
            continue
        over, broken = [], ""
        for move in moves:
            named = TASK_OF_COMMIT.match(str(move.get("subject") or ""))
            if not named:
                broken = f"commit {move.get('commit')} names no task ({str(move.get('subject'))[:60]})"
                break
            task = named.group(1)
            record = task_record(place, task)
            waits = str((record.get("switch_waits") or {}).get("switch") or "")
            if waits and waits not in kept:
                how = f"its part-1 stamp: with {waits} off the quick boards are the tree's"
            elif isinstance(word.get(task), dict) and word[task].get("by") and word[task].get("how"):
                how = f"a checker's word ({word[task]['by']}): {str(word[task]['how'])[:200]}"
            elif record.get("status") == MOVED and rows_none(record):
                how = "its record's own word: `ROWS: none` - no row can reach it"
            else:
                broken = (f"{task} moved ({move.get('commit')}) and nothing on record says its quick boards stayed the "
                          f"tree's (no part-1 stamp, no `ROWS: none`, no checker's word in results/auto/tree/carried.json)")
                break
            over.append({"commit": move.get("commit"), "task": task, "how": how})
        if broken:
            out["tried"].append({"run": run_id, "commit": then, "why": broken})
            continue
        out["runs"][run_id] = {"commit": then, "key": facts.get("key"), "over": over}
        if not out["run"]:                                    # the newest run something is carried from
            out.update(run=run_id, commit=then, key=facts.get("key"), over=over)
        if wanted is None:
            return out
        for row in holds:
            out["by_row"][row] = run_id
        if all(row in out["by_row"] for row in wanted):
            break
    if wanted is not None:
        out["rows_without"] = [row for row in wanted if row not in out["by_row"]]
        out["passed_over"] = {"runs": len(passed_over), "newest": passed_over[:6],
                              "why": "a run alone that holds none of the rows a carry was still wanted for carries nothing"}
    if not out["run"]:
        out["why"] = out["tried"][-1]["why"] if out["tried"] else "no run with the PC alone and no switch tried is on record"
    elif out["rows_without"]:
        out["why"] = ("no run alone that can be carried holds " + ", ".join(out["rows_without"])
                      + (f" (the last one looked at: {out['tried'][-1]['why']})" if out["tried"] else ""))
    return out


# --------------------------------------------------------------------------------------------- did the clock decide?
# work/CHECKER/verify/clock_read.py (D-074), taken as it is: a row is a CLOCK ROW where it ended at its limit, a block
# was `placed in a hurry`, there was `no time left to fill and route`, `the block's time for routing ran out`, the
# judge refused with too little of the time limit left, the second router was not asked for want of time, or an open
# row was `not tried`. A row without a log reads as `no clock`: asked of finished rows only.
DECISIONS = {
    "hurry_blocks": re.compile(r"\(([1-9]\d*) placed in a hurry"),
    "hurry_block_line": re.compile(r"NOT LOCKED - placed in a hurry"),
    "no_time_left": re.compile(r"no time left", re.IGNORECASE),
    "block_time_ran_out": re.compile(r"time for routing ran out", re.IGNORECASE),
    "judge_refused_time_left": re.compile(r"refused by the judge and .* of the time limit left", re.IGNORECASE),
    "result_is_checkpoint": re.compile(r"the result is the board of judgement", re.IGNORECASE),
    "second_router_for_time": re.compile(r"second router: not asked - \d+ s of the time limit are left", re.IGNORECASE),
    "left_for_time": re.compile(r"of the time limit are left and .* take about", re.IGNORECASE),
    "no_judgement_fits": re.compile(r"no judgement .* fits the time limit", re.IGNORECASE),
}
OTHER = re.compile(r"time limit|out of time|ran out|no time", re.IGNORECASE)
HARMLESS = ("(0 placed in a hurry", "no open connection and no via")


def read_row(row_dir: Path) -> dict:
    facts = {"row": row_dir.name}
    row_file = row_dir / "row.json"
    if row_file.is_file():
        row = json.loads(row_file.read_text(encoding="utf-8"))
        for key in ("seconds", "time_limit_s", "ended_at_limit", "over_limit", "exit_code", "board"):
            facts[key] = row.get(key)
    counts, other = collections.Counter(), []
    log = row_dir / "out" / "log.txt"
    if log.is_file():
        for line in log.read_text(encoding="utf-8", errors="replace").splitlines():
            hit = False
            for name, pattern in DECISIONS.items():
                if pattern.search(line):
                    counts[name] += 1
                    hit = True
            if not hit and OTHER.search(line) and not any(word in line for word in HARMLESS):
                other.append(line[:240])
    not_tried = 0
    table = row_dir / "out" / "open_nets.csv"
    if table.is_file():
        with open(table, "r", encoding="utf-8-sig", newline="") as handle:
            for entry in csv.DictReader(handle):
                if (entry.get("blocker_class") or "") == "not_tried" or re.search(r"time limit|out of time|not tried",
                                                                                   entry.get("blocker") or "", re.IGNORECASE):
                    not_tried += 1
    at_limit = bool(facts.get("ended_at_limit") or facts.get("over_limit"))
    facts.update(at_limit=at_limit, decisions=dict(counts), open_not_tried=not_tried, other_time_words=other[:6],
                 clock_row=at_limit or bool(counts) or not_tried > 0, log=log.is_file())
    return facts


def listed_clock_rows(place: Place) -> Dict[str, str]:
    """{row: where it is listed} - the rows on record as rows in which the clock decides: K-032's own list
    (results/auto/load_rows.json, `clock_rows`) and the floor's (work/CHECKER/verify/clock_rows.json, D-074). One pass by
    day can clear an edge row by luck: its own log alone does not take a row off this list."""
    found: Dict[str, str] = {}
    for path, name in ((place.auto / "load_rows.json", "K-032's list"),
                       (place.root / "work" / "CHECKER" / "verify" / "clock_rows.json", "the floor's clock rows")):
        for entry in (read_json(path) or {}).get("clock_rows") or []:
            row = entry.get("row") if isinstance(entry, dict) else entry
            if row:
                found.setdefault(str(row), name)
    return found


def ends_by_itself(clock: dict, listed: Dict[str, str]) -> dict:
    """{"ends_by_itself": bool, "own_log": what the clock decided by the row's own log of THIS run, "no_log": the row
    has no log to read (then nothing is known and it does not count as ending by itself), "listed": where it is listed}."""
    own = []
    if clock.get("at_limit"):
        own.append("ended at its limit")
    own += [f"{name} x{count}" for name, count in sorted((clock.get("decisions") or {}).items())]
    if clock.get("open_not_tried"):
        own.append(f"{clock['open_not_tried']} open rows not tried")
    where = listed.get(str(clock.get("row")), "")
    return {"ends_by_itself": not clock.get("clock_row") and bool(clock.get("log")) and not where, "own_log": own,
            "no_log": not clock.get("log"), "listed": where}


# --------------------------------------------------------------------------------------------- the ladder
def ladder(row_id: str, board: Optional[str], reference: Optional[Dict[str, List[str]]], floor_row: Optional[dict],
           judged: Optional[dict], alone: bool, stage: Optional[str] = None, scorer_proven: bool = True,
           apart: Optional[str] = None, reference_apart: Optional[Dict[str, List[str]]] = None) -> dict:
    """ONE ROW, one step:
        same           its board's sha256 is a board of a run with the PC alone, the same tree, the same switches
        same with ids apart   (step one-b) not those bytes, but that board with its ids taken out (ids_apart): KiCad's
                       own item ids differ and nothing else - `apart`: this board's hash without ids, `reference_apart`:
                       {such a hash: [runs]} of the reference boards whose files still lie there
        at floor       judged by the frozen judge: none of bench/floor.py's counts worse, none better
        above          none worse, one better
        repeat alone   a count is worse - in a run beside other work, which can only lose: said by nobody yet
        BELOW FLOOR    a count is worse in a run with the PC alone
        not compared   no floor for the row, no judgement, or a scorer not proven equal to the floor's
    `reference`: {sha256: [runs]} of the row for the run's key; `judged`: bench/floor.py's row_of_run of the run judged
    again by the frozen judge (None: not judged). -> {"step", "why", "state", "by", "worse", "better", "score"}"""
    out = {"step": STEP_NOT_COMPARED, "why": "", "state": None, "by": None, "worse": [], "better": [], "score": None}
    if board and reference and board in reference:
        out.update(step=STEP_SAME, why=f"the board's bytes are those of {', '.join(reference[board][:3])} (the PC alone, the "
                                       f"same tree, the same switches): nothing is judged")
        return out
    if apart and reference_apart and apart in reference_apart:
        out.update(step=STEP_SAME_IDS, why=f"the board is that of {', '.join(reference_apart[apart][:3])} (the PC alone, the same "
                                           f"tree, the same switches) but for its ids - every uuid token taken out, the "
                                           f"bytes are the same: nothing is judged")
        return out
    if judged is None:
        out["why"] = "its board is no board of a run with the PC alone and it is not judged by the frozen judge"
        return out
    compared = beside("floor").compare_row(row_id, floor_row, judged, stage=stage)      # bench/floor.py: the four counts
    out.update(state=compared.get("state"), by=compared.get("by"), worse=list(compared.get("worse") or []),
               better=list(compared.get("better") or []), score=compared.get("score"), why=str(compared.get("why") or ""))
    if compared.get("state") == "not_compared":
        return out
    if not scorer_proven:
        out.update(step=STEP_NOT_COMPARED, why="judged by a bench/score.py that is not on record as equal to its floor's "
                                               "(floor.py same-scorer): " + out["why"])
        return out
    if compared["state"] == "same":
        out["step"] = STEP_AT_FLOOR
    elif compared["state"] == "above":
        out["step"] = STEP_ABOVE
    elif alone:
        out["step"] = STEP_BELOW
    else:
        out.update(step=STEP_REPEAT, why="worse beside other work, where a row can only lose - only a run with the PC "
                                         "alone says BELOW FLOOR: " + out["why"])
    return out


# --------------------------------------------------------------------------------------------- one step at a time
class Stopped(Problem):
    """swarm/STOP.txt stands: the pass ends where it is; what is finished stays and a later pass goes on from it."""


class Busy(Problem):
    """tools/swarm.py refused to start a job FOR NOW (a timed run began, a quiet slot is announced): waited out."""


def stop_stands(place: Place) -> str:
    try:
        return (place.swarm_dir / "STOP.txt").read_text(encoding="utf-8").strip() or "STOP"
    except OSError:
        return ""


def timed_run(place: Place) -> dict:
    return read_json(place.swarm_dir / "RUNNING.json") or {}


def runner_busy(place: Place) -> str:
    """The run that holds the benchmark runner's lock (results/runs/RUNNING.json; one run or rejudge at a time, K-026)
    while the process that wrote it lives - '' when the runner is free."""
    held = read_json(place.runs / "RUNNING.json") or {}
    if not held:
        return ""
    return str(held.get("run_id") or "a run") if beside("run_benchmark")._alive(held.get("pid")) else ""


def wait_until_free(place: Place, timed: bool, say: Callable, lock: bool = True, poll_s: float = 20.0,
                    sleep: Callable = time.sleep) -> None:
    """Before a step starts. STOP.txt -> Stopped. A timed run has the PC alone -> wait (with --timed: a window this
    role opened is the place to run in, anybody else's is waited out). The runner's lock is held -> wait."""
    told = 0.0
    while True:
        if stop_stands(place):
            raise Stopped(f"swarm/STOP.txt stands ({stop_stands(place)[:100]}): no step starts")
        going = timed_run(place)
        why = ""
        if going and not (timed and going.get("by") == place.role):
            why = f"a timed run has the PC alone ({str(going.get('label'))[:70]}, by {going.get('by')})"
        elif lock and runner_busy(place):
            why = f"benchmark {runner_busy(place)} is running: one at a time"
        if not why:
            return
        if time.time() - told >= 300.0:
            told = time.time()
            say(f"waiting {time.strftime('%H:%M')}: {why}")
        sleep(poll_s)


def runner_ready(place: Place) -> str:
    """'' where the runner's root holds what the runner reads; else what is missing (one line: nothing starts)."""
    missing = [name for name, path in (("bench/run_benchmark.py", place.runner_root / "bench" / "run_benchmark.py"),
                                       ("bench/manifest.json", place.runner_root / "bench" / "manifest.json"),
                                       ("results/baseline", place.runner_root / "results" / "baseline"),
                                       ("results/judge", place.runner_root / "results" / "judge"))
               if not path.exists()]
    return "" if not missing else (f"the runner's root {place.runner_root} lacks {', '.join(missing)}: a work copy of the "
                                   f"tool's own making has them (swarm.py workcopy)")


def beat(place: Place, **facts) -> None:
    """THE PROGRAM'S OWN BEAT, results/auto/beat_<ROLE>.json: what it runs now, since when, the job's last PROGRESS line,
    the jobs beside it. A runner started from a second root beats through THAT root's swarm tool - the real swarm sees
    no runner's beat from it; this file is what shows (the coordinator, 12-08 22:28; K-033's loop.json will carry it)."""
    try:
        write_json(place.auto / f"beat_{place.role}.json", dict(
            {"schema": SCHEMA, "written": now(), "role": place.role, "runner_root": str(place.runner_root)}, **facts))
    except OSError:
        pass                                                  # a beat that cannot be written stops nothing


def jobs_beside(place: Place, own: str = "") -> List[str]:
    """The jobs running on the PC now beside `own`, as `OWNER:name (task)` - read from swarm/JOBS.json."""
    running = (read_json(place.swarm_dir / "JOBS.json") or {}).get("jobs") or {}
    return sorted(f"{job.get('owner')}:{job.get('name')}" + (f" ({job.get('task')})" if job.get("task") else "")
                  for job_id, job in running.items() if job_id != own)


STARTED = re.compile(r"started hidden:\s*(\S+)\s+log:\s*(.+)")
ENDED = re.compile(r"=== END (\S+) \S+ \| exit (\S+) \| ([\d.]+) s \| (.*?) ===")


def start_job(place: Place, name: str, command: List[str], task: str, expect_min: float, cwd: Optional[Path] = None,
              timed: bool = False, env: Optional[Dict[str, str]] = None) -> dict:
    """An ordinary job of tools/swarm.py (hidden; its log has a START and an END line). -> {"job", "log"}. A refusal
    is the tool's sentence as Stopped (STOP.txt), Busy (a timed run began, a quiet slot is announced: for now) or a
    plain Problem."""
    words = ["job", place.role, name[:60], "--task", task, "--expect-min", f"{expect_min:g}", "--cwd", str(cwd or place.root)]
    if timed:
        words.append("--timed")
    if env:                                               # the tool's own `--env K=V ...`: the job's environment
        words += ["--env"] + [f"{key}={value}" for key, value in sorted(env.items())]
    code, said = place.ask(*words, "--", *[str(word) for word in command])
    found = STARTED.search(said)
    if code != 0 or not found:
        why = f"the job {name} was not started: {said.strip()[-240:]}"
        if stop_stands(place):
            raise Stopped(why)
        if "a job's name is" in said or "no command behind" in said:      # the tool's own two refusals that never pass
            raise Problem(why)
        raise Busy(why)
    return {"job": found.group(1), "log": found.group(2).strip()}


def job_end(place: Place, job: dict) -> Optional[dict]:
    """{"exit", "seconds", "why"} once the job has ended - from the END line of its own log, or from swarm/JOBS.json
    where its runner is gone without one (LOST). None: it still runs."""
    try:
        with open(job["log"], "rb") as handle:
            handle.seek(0, 2)
            handle.seek(max(0, handle.tell() - 6000))
            tail = handle.read().decode("utf-8", errors="replace")
    except OSError:
        tail = ""
    for found in ENDED.finditer(tail):
        if found.group(1) == job["job"]:
            code = found.group(2)
            return {"exit": int(code) if re.fullmatch(r"-?\d+", code) else None, "seconds": float(found.group(3)),
                    "why": found.group(4)}
    data = read_json(place.swarm_dir / "JOBS.json") or {}
    if job["job"] not in (data.get("jobs") or {}):
        for entry in data.get("ended") or []:
            if entry.get("job") == job["job"]:
                return {"exit": entry.get("exit"), "seconds": entry.get("seconds"), "why": str(entry.get("why"))}
    return None


def log_tail(log, most: int = 6000) -> str:
    try:
        with open(str(log), "rb") as handle:
            handle.seek(0, 2)
            handle.seek(max(0, handle.tell() - most))
            return handle.read().decode("utf-8", errors="replace")
    except OSError:
        return ""


def last_progress(log: str) -> str:
    try:
        text = Path(log).read_text(encoding="utf-8", errors="replace")[-20000:]
    except OSError:
        return ""
    found = re.findall(r"(?m)^PROGRESS\s+(\d+\s*/\s*\d+[^\r\n]*)", text)
    return found[-1].strip() if found else ""


def run_job(place: Place, name: str, command: List[str], task: str, expect_min: float, say: Callable,
            cwd: Optional[Path] = None, timed: bool = False, probe_parallel: int = 0, probe_name: str = "",
            poll_s: float = 15.0, sleep: Callable = time.sleep, env: Optional[Dict[str, str]] = None) -> dict:
    """Start one job and wait for its END line. While it runs: every five minutes one line (its last PROGRESS) and a
    look at the jobs beside it; with `probe_parallel` the speed probe before it, every ten minutes beside it and after
    it (bench/speed_probe.py; a probe that fails is said and never stops the step).
    -> {"job", "log", "exit", "seconds", "why", "beside": [...], "looked": n, "speed": {...} | None}"""
    seen: set = set()                                     # the jobs seen beside this one (NOT `beside`: that is the
    looked = [0]                                          # module's own function, asked for the speed probe below)

    def look(own: str = "") -> None:
        looked[0] += 1
        seen.update(jobs_beside(place, own))

    def body() -> dict:
        look()
        job = None
        for attempt in range(180):                            # a refusal for now is waited out: three hours at most
            try:
                job = start_job(place, name, command, task, expect_min, cwd=cwd, timed=timed, env=env)
                break
            except Busy as error:
                if attempt % 5 == 0:
                    say(f"{name} waits {time.strftime('%H:%M')}: {str(error)[:200]}")
                sleep(60.0)
                wait_until_free(place, timed, say, lock=False, sleep=sleep)
        if job is None:
            raise Problem(f"the job {name} was refused for three hours: nothing was started")
        say(f"started {job['job']} ({task}); log {job['log']}")
        began_at = now()
        beat(place, doing="runs", name=name, task=task, job=job["job"], log=job["log"], since=began_at, progress="",
             beside=sorted(seen))
        told = time.time()
        while True:
            ended = job_end(place, job)
            if ended is not None:
                look(job["job"])
                beat(place, doing="between steps", name=name, task=task, job=job["job"], log=job["log"], since=began_at,
                     ended=now(), exit=ended.get("exit"), beside=sorted(seen))
                return dict(job, **ended)
            if time.time() - told >= 300.0:
                told = time.time()
                look(job["job"])
                progress = last_progress(job["log"])
                beat(place, doing="runs", name=name, task=task, job=job["job"], log=job["log"], since=began_at,
                     progress=progress, beside=sorted(seen))
                say(f"{name} at {time.strftime('%H:%M')}: {progress or 'no PROGRESS line yet'}")
            sleep(poll_s)

    speed, probe = None, None
    if probe_parallel:
        try:
            probe = beside("speed_probe")                     # bench/speed_probe.py
        except ImportError as error:                          # no probe: the step runs without its number
            say(f"no speed probe ({error}): the step runs without it")
    if probe is not None:
        probe.RECORDS = place.auto                            # its history beside the program's results, whatever root
        record = place.auto / "runs" / f"{probe_name or name}.speed.json"        # the program's own bytes lie in (--root)
        done = probe.around(probe_name or name, body, say=say, parallel=probe_parallel, record_to=record)
        speed = read_json(record)
    else:
        done = body()
    return dict(done, beside=sorted(seen), looked=looked[0], speed=speed)


# --------------------------------------------------------------------------------------------- a run, a judgement, tests
def bench_command(place: Place, run_id: str, engine: Path, rows, tries: Iterable[str], jobs: int, task: str,
                  label: str) -> List[str]:
    """ONE run = one `bench/run_benchmark.py run` (run_window.py's and run_tonight.py's command): `rows` is a list of
    rows (the runner runs them in the manifests' order) or the NAME of a set (run in the set's own order, K-003);
    --no-rebaseline always - the floor's references stay; --try only where a switch is tried."""
    which = ["--set", rows] if isinstance(rows, str) else ["--rows", ",".join(rows)]
    command = [str(place.python), str(place.runner_root / "bench" / "run_benchmark.py"), "run", "--label", label, "--run-id", run_id,
               *which, "--jobs", str(jobs), "--engine", str(engine), "--task", task, "--no-rebaseline"]
    tries = sorted(tries)
    return command + (["--try", ",".join(tries)] if tries else [])


def run_state(place: Place, run_id: str) -> str:
    """none | cut (a run.json and no summary: it can be continued with --resume) | done"""
    folder = place.runs / run_id
    if (folder / "summary.json").is_file():
        return "done"
    return "cut" if (folder / "run.json").is_file() else "none"


def bench_step(place: Place, run_id: str, engine: Path, rows, tries: Iterable[str], jobs: int, task: str, label: str,
               expect_min: float, say: Callable, timed: bool = False, sleep: Callable = time.sleep) -> dict:
    """A benchmark run as a job, waited for. A run that is finished already (a pass started again) is not run again;
    a cut one is continued (`--resume`: the rows with a row.json are kept). The runner refuses a second run while one
    is going (`one at a time`): that is waited out and tried again, six times at most."""
    facts = {"run": run_id, "label": label, "try": sorted(tries), "jobs": jobs, "engine": str(engine), "task": task,
             "rows": rows, "reused": False}
    if run_state(place, run_id) == "done":
        return dict(facts, reused=True)
    done: dict = {}
    cut = 0
    for _attempt in range(8):
        wait_until_free(place, timed, say, sleep=sleep)
        command = bench_command(place, run_id, engine, rows, tries, jobs, task, label)
        if run_state(place, run_id) == "cut":
            command.append("--resume")
        done = run_job(place, run_id, command, task, expect_min, say, timed=timed,
                       probe_parallel=jobs if place.probe else 0, probe_name=run_id, sleep=sleep)
        if run_state(place, run_id) == "done":
            return dict(facts, **{key: done.get(key) for key in ("job", "log", "exit", "seconds", "why", "beside", "looked", "speed")})
        if "one at a time" in log_tail(done.get("log")):       # another run took the runner's lock first: wait, again
            sleep(30.0)
            continue
        cut += 1
        if run_state(place, run_id) != "cut" or cut > 2:      # it never began (a copy that does not import), or cut thrice
            break
    raise Problem(f"run {run_id} has no summary (last exit {done.get('exit')}, {done.get('why')}): "
                  f"{' | '.join(log_tail(done.get('log')).splitlines()[-4:])[-400:]} - its log {done.get('log')}")


def rejudge_step(place: Place, run_id: str, jobs: int, task: str, say: Callable, timed: bool = False,
                 sleep: Callable = time.sleep) -> dict:
    """The boards of a run judged again by THE FROZEN JUDGE (work/CHECKER/v1.0.0) -> results/runs/<run>.rejudged: one
    judge for both sides of every comparison with the floor (morning.py's `rejudge`). Not timed; the same lock."""
    target = place.runs / f"{run_id}.rejudged"
    if (target / "summary.json").is_file() and (read_json(target / "run.json") or {}).get("rejudged_from") == run_id:
        return {"run": target.name, "reused": True}
    done: dict = {}
    for _attempt in range(6):
        wait_until_free(place, timed, say, sleep=sleep)
        command = [str(place.python), str(place.runner_root / "bench" / "run_benchmark.py"), "rejudge", run_id, "--engine",
                   str(place.frozen), "--jobs", str(jobs), "--task", task]
        done = run_job(place, f"{run_id}.rejudge", command, task, 15.0, say, timed=timed, sleep=sleep)
        if (target / "run.json").is_file():
            return {"run": target.name, "reused": False, "job": done.get("job"), "exit": done.get("exit"),
                    "seconds": done.get("seconds"), "beside": done.get("beside")}
        sleep(30.0)
    raise Problem(f"run {run_id} could not be judged again (last exit {done.get('exit')}): its log {done.get('log')}")


def tests_step(place: Place, name: str, copy_root: Path, modules: List[str], quick: bool, task: str, say: Callable,
               timed: bool = False, sleep: Callable = time.sleep, tries: Iterable[str] = ()) -> dict:
    """`run_tests.py -v --only <module> ... --results <file>` in a copy. No `tries`: AS THE COPY IS - no PCBX_TRY in
    the job's environment (a module turns on what it tests). `tries`: the same modules WITH THESE SWITCHES in PCBX_TRY -
    the card's `with its switch on`. A candidate with a switch gets both steps and needs both green (rule 2.12; a test
    that pins the default by the environment is red the second way, and that is a finding about the test).
    -> {"modules": {path: its line of the results file}, "green": bool, "try": [...], ...}; a module without a line
    is red."""
    tries = sorted(tries)
    results = place.auto / "runs" / f"{name}.tests.jsonl"
    results.parent.mkdir(parents=True, exist_ok=True)
    if results.exists():
        results.unlink()                                      # run_tests.py appends: this step's lines only
    command = [str(place.python), "run_tests.py", "-v"] + (["--quick"] if quick else [])
    for module in modules:
        command += ["--only", module]
    command += ["--results", str(results)]
    wait_until_free(place, timed, say, lock=False, sleep=sleep)
    done = run_job(place, name, command, task, 20.0, say, cwd=copy_root, timed=timed, sleep=sleep,
                   env={"PCBX_TRY": ",".join(tries)} if tries else None)
    lines: Dict[str, dict] = {}
    try:
        for line in results.read_text(encoding="utf-8", errors="replace").splitlines():
            if line.strip():
                entry = json.loads(line)
                lines[str(entry.get("module"))] = entry
    except (OSError, ValueError):
        pass
    read = {}
    for module in modules:
        entry = next((value for key, value in lines.items() if key.replace("\\", "/").endswith(module)), None)
        read[module] = entry or {"module": module, "exit": None, "why": "no line in the results file: the module did not end"}
    green = all(entry.get("exit") == 0 and not entry.get("failed") and not entry.get("errors") and (entry.get("run") or 0) > 0
                for entry in read.values())
    return {"name": name, "quick": quick, "try": tries, "copy": str(copy_root), "modules": read, "green": green,
            "job": done.get("job"), "log": done.get("log"), "exit": done.get("exit"), "seconds": done.get("seconds"),
            "beside": done.get("beside")}


def read_run(place: Place, run_id: str, key: dict, runs: Dict[str, dict], listed: Dict[str, str], floor: dict,
             manifest: Dict[str, dict], alone: Optional[str], same_stands: bool = True,
             carried: Optional[dict] = None) -> List[dict]:
    """EVERY ROW OF A RUN WITH ITS READING AND ITS STEP OF THE LADDER. `key`: whose boards it is compared with (an
    off-run: the tree's key; else the run's own); `runs`: alone_runs(); `alone`: the window the run lay in, or None.
    The judged numbers are those of results/runs/<run>.rejudged where it exists (the frozen judge).
    `same_stands`: a board that is the board of a run with the PC alone is `same` and nothing is judged - right where
    the run carries NO change that is switched on (the candidates' switches off against the tree's board; an engine
    copy as it stands). With a candidate's switch ON the equal board is only the candidate's own earlier board: it
    says nothing about the floor. There (`same_stands` False) the row is judged all the same, and the equal bytes
    make it a reading with the PC alone - the board IS what the PC alone gives (`alone_by_bytes` names the runs;
    `alone_by_ids`: the same but for its ids). STEP ONE-B: a board with other bytes than every reference board is read
    once more with its ids taken out (ids_apart) and compared with the reference boards whose files still lie there.
    `carried`: carry()'s answer with `rows` (the quick rows) - where the key itself has no board of a run alone for a
    row, the board of the run that is CARRIED to this tree stands for it (`carried_from` in the row; the why says so)."""
    floor_py = beside("floor")
    run = read_json(run_dir(place, run_id) / "run.json") or {}
    reference = reference_boards(runs, key)
    carried_boards: Dict[str, Dict[str, List[str]]] = {}
    carried_of: Dict[str, dict] = {}                          # {row: {"run", "commit", "over"}} - the run ITS board is carried from
    if same_stands and carried and carried.get("run"):
        by_row = carried.get("by_row") or {row: carried["run"] for row in carried.get("rows") or []}    # (the form before 12-10)
        for row, from_run in by_row.items():
            sha = ((runs.get(from_run) or {}).get("boards") or {}).get(row)
            if sha and row in (carried.get("rows") or []):
                carried_boards[row] = {sha: [from_run]}
                carried_of[row] = dict((carried.get("runs") or {}).get(from_run) or carried, run=from_run)
    judged_dir = run_dir(place, f"{run_id}.rejudged")
    judged_run = read_json(judged_dir / "run.json") or {}
    scorer_of = floor.get("scorer_of") or {}
    rows = []
    for row_id in run.get("rows") or []:
        row_dir = run_dir(place, run_id) / row_id
        board = board_sha(place, run_id, row_id, manifest)
        clock = read_row(row_dir) if row_dir.is_dir() else {"row": row_id, "clock_row": False, "log": False}
        floor_row = (floor.get("rows") or {}).get(row_id)
        judged = floor_py.row_of_run(judged_dir, row_id) if judged_run else None
        proven = True
        if judged is not None and floor_row is not None:
            proven = bool(judged_run.get("scorer")) and floor_py.scorers_equal(
                floor, scorer_of.get(floor_row.get("from_run"), ""), judged_run.get("scorer"))
        stage = str((manifest.get(row_id) or {}).get("stage") or row_id.rsplit(".", 1)[-1])
        reference_row = reference.get(row_id) or {}
        by_carry = not reference_row and row_id in carried_boards
        if by_carry:                                          # no run alone of THIS tree has the row: the carried one's board
            reference_row = carried_boards[row_id]
        apart, apart_reference = None, {}
        if board and board not in reference_row:              # step one-b: other bytes - other ids alone?
            apart = ids_apart(board_file(place, run_id, row_id, manifest))
            for names in reference_row.values():
                for name in names:                            # one run a board is enough: equal bytes, equal without ids
                    theirs = apart_of(place, name, row_id, manifest)
                    if theirs:
                        apart_reference.setdefault(theirs, []).append(name)
                        break
        by_bytes = sorted(reference_row.get(board) or []) if board and not same_stands else []
        by_ids = sorted(apart_reference.get(apart) or []) if apart and not same_stands else []
        step = ladder(row_id, board, reference_row if same_stands else None, floor_row, judged,
                      alone=bool(alone) or bool(by_bytes) or bool(by_ids), stage=stage, scorer_proven=proven,
                      apart=apart if same_stands else None, reference_apart=apart_reference if same_stands else None)
        if by_carry and step["step"] in SAME_BOARD:
            from_ = carried_of[row_id]
            step["why"] = (f"the board is that of {from_['run']} (the PC alone, the tree of {from_.get('commit')})"
                           + (" but for its ids" if step["step"] == STEP_SAME_IDS else "")
                           + f" - CARRIED to the tree as it stands over {len(from_.get('over') or [])} move(s) that each left "
                           f"the quick boards as they were ({', '.join(str(entry.get('task')) for entry in from_.get('over') or [])[:200]}"
                           f"): nothing is judged")
        own = floor_py.row_of_run(run_dir(place, run_id), row_id) or {}
        numbers = judged if judged is not None else own
        brief = lambda entry: None if not entry else {name: entry.get(name) for name in
                                                      ("routed_pct", "placed_pct", "unconnected", "drc_errors",
                                                       "hard_breaks", "score", "time_s", "result", "why")}
        rows.append({"row": row_id, "run": run_id, "stage": stage, "board_sha256": board, "board_ids_apart": apart,
                     "reference": sorted(reference_row), "reference_runs": sorted(
                         {name for names in reference_row.values() for name in names}),
                     "carried_from": carried_of[row_id]["run"] if by_carry else "",
                     "step": step["step"], "why": step["why"], "state": step["state"], "by": step["by"],
                     "worse": step["worse"], "better": step["better"], "score": step["score"],
                     "reading": brief(numbers), "judged_by": "the frozen judge" if judged is not None else "the run's own judge",
                     "floor": brief(floor_row), "band": (floor_row or {}).get("band") and {
                         name: floor_row["band"].get(name) for name in ("routed_pct", "score", "measured")},
                     "clock": ends_by_itself(clock, listed), "seconds": clock.get("seconds"),
                     "time_limit_s": clock.get("time_limit_s"), "exit_code": clock.get("exit_code"), "alone": alone or "",
                     "alone_by_bytes": by_bytes, "alone_by_ids": by_ids})
    return rows


# --------------------------------------------------------------------------------------------- what is said, and to whom
def say_once(place: Place, to: str, line: str, really: bool = True) -> bool:
    """One line to a role, ONCE: results/auto/said.json remembers it (a waiting record is looked at again and again)."""
    if not really or not to:
        return False
    memory_at = place.auto / "said.json"
    memory = read_json(memory_at) or {}
    mark = hashlib.sha256(f"{to}|{line}".encode("utf-8")).hexdigest()[:16]
    if mark in memory:
        return False
    place.ask("send", to, place.role, line)
    memory[mark] = {"time": now(), "to": to, "line": line[:300]}
    write_json(memory_at, memory)
    return True


def commit_of(place: Place) -> str:
    done = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=str(place.root), capture_output=True, text=True,
                          stdin=subprocess.DEVNULL, creationflags=NO_WINDOW, timeout=60)
    return done.stdout.strip()


def short_name(task_id: str) -> str:
    return re.sub(r"[^a-z0-9]", "", str(task_id).lower())


def has_result(place: Place, record: dict) -> bool:
    result = read_json(place.auto / str(record.get("id")) / "result.json") or {}
    return result.get("record_key") == record_key(record) and bool(result.get("finished"))


def gather(place: Place, tasks: List[str], save: bool = True, parts: Optional[Callable] = None,
           blobs: Optional[Callable] = None, parents: Optional[Dict[str, str]] = None) -> dict:
    """THE RECORDS. Tasks named: each of them. None named: every `done` task that can change a board (the runner's
    parts engine / knowledge) and has no result for this record yet. `parents`: {child: the task it was built on} said
    on the command line - beside what the records say themselves (`built_on`, the tool's `done --built-on`).
    -> {"records": {task: record}, "stood": [stands() of each candidate that can be laid, longest waiting first, with
        "kind", "parts", "rows_named"], "left_out": {task: {"why", "to": the role that is told}}}"""
    named = list(tasks or [])                             # (None is `none named`, as the text says - 12-09: it raised)
    chosen = named or waiting_tasks(place)
    records, stood, left_out = {}, [], {}
    for task in chosen:
        record = task_record(place, task)
        records[task] = record
        if record.get("status") not in LAYABLE:
            if named:
                left_out[task] = {"why": f"its status is `{record.get('status')}`, not `done` (nor `verified`)",
                                  "to": record.get("owner") or record.get("role") or ""}
            continue
        if not record.get("files"):
            if named:
                left_out[task] = {"why": "its record names no file: nothing to lay", "to": ""}
            continue
        named_parts = parts_named(place, record, parts)
        kind = kind_of(named_parts)
        if not named and (kind != "rows" or has_result(place, record)):
            continue                                          # by itself a pass takes what can change a board, once
        if save:
            save_record(place, record)
        if kind == "judge":
            left_out[task] = {"why": "it changes the judge (pcbx/checker): never an automatic pass - both sides and the "
                                     "floor's boards are judged again first, by its checker",
                              "to": ", ".join(checkers_of(record))}
            continue
        parent_id = str((parents or {}).get(task) or record.get("built_on") or "")
        parent = task_record(place, parent_id) if parent_id else None
        if parent is not None and not parent.get("files"):
            parent = None                                     # no such record: the lineage is said, nothing rests on it
        one = stands(place, record, blobs, parent=parent)
        one["built_on"] = parent_id
        if not one["ok"]:
            left_out[task] = {"why": one["why"], "to": one["builder"] or ""}
            continue
        one.update(kind=kind, parts=named_parts, rows_named=rows_named(record))
        stood.append(one)
    stood.sort(key=lambda one: (str(one.get("finished_at") or ""), str(one["task"])))
    return {"records": records, "stood": stood, "left_out": left_out}


def pass_name(commit: str, stood: List[dict], timed: bool = False) -> str:
    """Eight digits for ONE pass: the tree's commit, the records laid, and whether it has the PC alone. The same
    candidates on the same tree give the same runs - a pass started again goes on where it stopped; a pass inside a
    window (`--timed`) is another pass and runs everything anew, alone."""
    text = json.dumps([commit, sorted(one["key"] for one in stood), "alone" if timed else "beside other work"])
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:8]


LOAD_FACTOR = 2.0                         # ASSUMED: a row beside the builders' jobs takes at most twice its time alone
#                                           (the CHECKER, 12-08 18:10: the quick set is ten minutes of the PC alone at
#                                           four rows side by side and about half an hour at two beside the day's work)


def tree_seconds(place: Place, runs: Dict[str, dict], floor: Optional[dict] = None) -> Dict[str, float]:
    """{row: the seconds it took in the LATEST run with the PC alone that has it and is no run of the floor's engine}
    - THE TREE'S OWN time, from that run's row.json. The floor's time says nothing of a row on the tree (the CHECKER's
    pitfall: tinytapeout_rp2040.place - 7 s on v1.0.0, 53 minutes on the tree)."""
    floor_runs = [entry for entry in (floor or {}).get("runs") or [] if isinstance(entry, dict)]
    of_the_floor = {str(entry.get("run")) for entry in floor_runs}
    floor_engines = {str(entry.get("engine")) for entry in floor_runs if entry.get("engine")}     # v1.0.0's fingerprint
    found: Dict[str, float] = {}
    for run_id, facts in sorted(runs.items(), key=lambda item: str(item[1].get("finished") or ""), reverse=True):
        if run_id in of_the_floor or str((facts.get("key") or {}).get("engine")) in floor_engines:
            continue                                          # a run of the floor's engine: not the tree's time
        for name in facts.get("boards") or {}:
            if name not in found:
                seconds = (read_json(run_dir(place, run_id) / name / "row.json") or {}).get("seconds")
                if isinstance(seconds, (int, float)) and seconds > 0:
                    found[name] = float(seconds)
    return found


def expect_minutes(rows, manifest: Dict[str, dict], jobs: int, sets: Optional[dict] = None,
                   seconds: Optional[Dict[str, float]] = None) -> float:
    """An honest upper figure for a job's `--expect-min` (a slot and the jobs' list read it): row by row the tree's own
    time alone (`seconds`: tree_seconds) times LOAD_FACTOR and a minute to begin with, never more than the row's time
    limit - and the limit itself where the tree has no time for the row; side by side, a quarter of an hour at least."""
    names = (sets or {}).get(rows, []) if isinstance(rows, str) else list(rows)
    total = 0.0
    for name in names:
        limit = float((manifest.get(name) or {}).get("time_limit_s") or 600.0)
        own = (seconds or {}).get(name)
        total += limit if own is None else min(limit, own * LOAD_FACTOR + 60.0)
    return max(15.0, round(total / max(1, jobs) / 60.0))


# --------------------------------------------------------------------------------------------- part 1, part 2
def off_bytes(row: dict, beside: Optional[dict]) -> Tuple[str, str]:
    """IS A QUICK BOARD, MADE WITH EVERY SWITCH OF THE CANDIDATES OFF, THE TREE'S BOARD?
        same                    it is the board of a run with the PC alone (the ladder's first step, or step
                                one-b: that board but for its ids)
        the tree's beside it    it is the board the tree itself made in this pass, beside the same work (its bytes, or
                                its bytes with the ids taken out)
        differs                 other bytes than the tree's - more than ids - in a row that ends by itself in both runs
        waits                   no board of the tree to compare with, or the clock decides in the row
    `beside`: the row of the tree's own run in this pass (read_run), or None."""
    if row["step"] in SAME_BOARD:
        return "same", row["why"]
    if beside is None:
        return "waits", "no board of the tree to compare with: no run with the PC alone of this tree, none beside it"
    if row.get("board_sha256") and row["board_sha256"] == beside.get("board_sha256"):
        return "the tree's beside it", f"the bytes of the tree's own board in run {beside.get('run')}, made beside the same work"
    if row.get("board_ids_apart") and row["board_ids_apart"] == beside.get("board_ids_apart"):
        return "the tree's beside it", (f"the tree's own board in run {beside.get('run')}, made beside the same work, but for "
                                        f"its ids (every uuid token taken out, the bytes are the same)")
    if row["clock"]["ends_by_itself"] and beside["clock"]["ends_by_itself"]:
        return "differs", (f"other bytes than the tree's board of run {beside.get('run')}, and the row ends by itself in "
                           f"both runs: the candidate's files change it with every switch off")
    decided = row["clock"]["own_log"] + beside["clock"]["own_log"] + [row["clock"]["listed"] or beside["clock"]["listed"]] \
        + (["a row without a log"] if row["clock"].get("no_log") or beside["clock"].get("no_log") else [])
    return "waits", ("other bytes than the tree's board in a row the clock decides in ("
                     + ", ".join(word for word in decided if word)[:160] + "): no reading beside other work")


def part_one(kind: str, tests: List[dict], off_rows: List[dict], alone: bool, has_switch: bool = True) -> Tuple[object, str]:
    """PART 1 - the code: the tests green AND every quick board byte-identical with the switch off.
    -> (True | False | "waits ...", why). `tests`: the test steps of the candidate; `off_rows`: its quick rows with
    "bytes" (off_bytes); a candidate of kind `tests` has no row - no board can change. `has_switch` False: the change
    cannot be switched off (no switch, or one the tree keeps already) - where its boards are not the tree's there is
    no part 1 to give: it waits whole for its rows (rule 2.12), which part 2 reads."""
    red = sorted(module + (f" (with {', '.join(step['try'])} in PCBX_TRY)" if step.get("try") else "")
                 for step in tests for module, entry in step["modules"].items()
                 if not (entry.get("exit") == 0 and not entry.get("failed") and not entry.get("errors") and (entry.get("run") or 0) > 0))
    differs = sorted(row["row"] for row in off_rows if row.get("bytes") == "differs")
    waits = sorted(row["row"] for row in off_rows if row.get("bytes") == "waits")
    if differs and not has_switch:
        return "waits whole for its rows", ("its change cannot be switched off (no switch, or one the tree keeps) and these "
                                            "quick boards are not the tree's: " + ", ".join(differs) + " - read under part 2")
    if differs:
        return False, "with its switch off these quick boards are not the tree's: " + ", ".join(differs)
    if red and alone:
        return False, "red with the PC alone: " + ", ".join(red)
    said = []
    if red:
        said.append("the tests run alone (red beside other work: " + ", ".join(red) + ")")
    if waits:
        said.append("the rows " + ", ".join(waits) + " run with the PC alone")
    if said:
        return "waits for " + " and ".join(said), ""
    notes = [] if tests else ["no test file changed or named"]
    if any(step.get("try") for step in tests):
        notes.append("its tests green both ways: as the copy is, and with its switch in PCBX_TRY")
    if kind == "tests":
        notes.append("none of its files is in a part that can change a board")
    return True, "; ".join(notes)


def part_two(rows: List[dict]) -> Tuple[object, str]:
    """PART 2 - the switch: its rows at the floor. `rows`: every row read with the switch ON (the quick rows and its
    own; for a candidate without a switch: its quick rows as they are). -> (True | False | "waits for <rows>", why)"""
    if not rows:
        return "waits for its rows", "no row was run with the switch on"
    below = sorted({row["row"] for row in rows if row["step"] == STEP_BELOW})
    waits = sorted({row["row"] for row in rows if row["step"] not in STANDS and row["step"] != STEP_BELOW})
    if below:
        return False, "BELOW FLOOR with the PC alone: " + ", ".join(below)
    if waits:
        return "waits for " + ", ".join(waits), "to be run again with the PC alone, or not compared: see each row"
    above = sorted({row["row"] for row in rows if row["step"] == STEP_ABOVE})
    return True, ("above the floor: " + ", ".join(above)) if above else "every row the same board or at its floor"


def note_alone(place: Place, rows: List[dict], tests: List[dict]) -> None:
    """results/auto/alone.json - what waits for the PC alone: rows that read `repeat alone` (and rows whose bytes wait)
    and test modules red beside other work. One entry a (task, run kind, row) - a later pass replaces its own."""
    at = place.auto / "alone.json"
    kept = read_json(at) or {"schema": SCHEMA, "rows": [], "tests": []}
    for name, new, mark in (("rows", rows, ("task", "what", "row")), ("tests", tests, ("task", "module"))):
        latest = {tuple(entry.get(key) for key in mark): entry for entry in new}        # one entry a mark
        kept[name] = [entry for entry in kept.get(name) or [] if tuple(entry.get(key) for key in mark) not in latest] \
            + list(latest.values())
    kept["written"] = now()
    write_json(at, kept)


# --------------------------------------------------------------------------------------------- the pass
def kept_switches(root: Path) -> List[str]:
    """The switches the tree keeps: `kept:` of knowledge/improvements.yaml (milestone.py's kept_of) - on its one line
    (`kept: [A, B]`), as a list in brackets over several lines, or as a block of `- A` lines (the CHECKER's remark,
    12-10: only the one-line form was read and any other gave NO switch, silently). A `kept:` that is there and
    cannot be read is a Problem: a pass that took the kept switches for none would try them all again."""
    try:
        lines = (Path(root) / "knowledge" / "improvements.yaml").read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    plain = lambda word: word.split(" #")[0].strip().strip("'\"").strip()
    for index, line in enumerate(lines):
        if not line.startswith("kept:"):
            continue
        rest = line[len("kept:"):].split(" #")[0].strip()
        if rest.startswith("["):
            for following in lines[index + 1:]:
                if "]" in rest:
                    break
                rest += " " + following.split(" #")[0].strip()
            if "]" not in rest:
                raise Problem("knowledge/improvements.yaml: the list of `kept:` is not closed - the kept switches cannot be read")
            return [plain(word) for word in rest[1:rest.index("]")].split(",") if plain(word)]
        if rest:
            raise Problem(f"knowledge/improvements.yaml: `kept: {rest[:60]}` is no list - the kept switches cannot be read")
        found = []
        for following in lines[index + 1:]:
            if not following.strip() or following.lstrip().startswith("#"):
                continue
            if following.strip().startswith("- "):             # (YAML lets the items stand under the key or indented)
                found.append(plain(following.strip()[2:]))
            else:
                break
        return [word for word in found if word]
    return []


def lay_copy(place: Place, name: str, files: Dict[str, dict]) -> dict:
    """A fresh copy with the planned bytes in it. -> fresh_copy() + {"tree_key": the key of the copy BEFORE anything
    was laid (the tree's own: what an off-run is compared with), "key": the key after, "files": write_plan()}"""
    copy = fresh_copy(place, name)
    root = Path(copy["root"])
    tree_key = copy_key(root)
    lines = write_plan(root, files)
    wrong = [line["path"] for line in lines if not line["agree"]]
    if wrong:
        raise Problem(f"the copy {name} does not hold the planned bytes: {', '.join(wrong[:4])}")
    return dict(copy, tree_key=tree_key, key=copy_key(root), files=lines)


def read_judged(place: Place, run_id: str, key: dict, ctx: dict, task: str, jobs: int, say: Callable, timed: bool,
                sleep: Callable, judge: bool = True, same_stands: bool = True,
                carried: Optional[dict] = None) -> Tuple[List[dict], str, Optional[dict]]:
    """The rows of a run, read; where a row is not `same` and is not judged by the frozen judge, the run is judged
    again first. `same_stands`, `carried`: see read_run. -> (rows, the window it lay in or '', the rejudge step or None)"""
    run = read_json(run_dir(place, run_id) / "run.json") or {}
    alone = window_of(alone_windows(place), run.get("started"), run.get("finished")) or ""
    read = lambda: read_run(place, run_id, key, ctx["runs"], ctx["listed"], ctx["floor"], ctx["manifest"], alone,
                            same_stands=same_stands, carried=carried)
    rows = read()
    judged = None
    if judge and any(row["step"] == STEP_NOT_COMPARED and row["judged_by"] != "the frozen judge" for row in rows):
        judged = rejudge_step(place, run_id, jobs, task, say, timed=timed, sleep=sleep)
        rows = read()
    return rows, alone, judged


def step_facts(step: Optional[dict], what: str) -> Optional[dict]:
    """What a step leaves in a result: its run or job, how long, the jobs beside it, the speed probe's numbers."""
    if not step:
        return None
    speed = step.get("speed") or {}
    return {"what": what, "run": step.get("run") or step.get("name"), "job": step.get("job"), "reused": bool(step.get("reused")),
            "exit": step.get("exit"), "seconds": step.get("seconds"), "jobs": step.get("jobs"), "try": step.get("try"),
            "beside": step.get("beside") or [], "looked": step.get("looked"),
            "speed": {"parallel": (speed.get("before") or {}).get("parallel"),
                      "before_unit_s": (speed.get("before") or {}).get("unit_s_median"),
                      "after_unit_s": (speed.get("after") or {}).get("unit_s_median"),
                      "during_unit_s": [entry.get("unit_s_median") for entry in speed.get("during") or []]} if speed else None}


def run_pass(place: Place, tasks: List[str], rows_cli: List[str], plan_only: bool, jobs: int, timed: bool, say: Callable,
             sleep: Callable = time.sleep, keep_copies: bool = False, parents: Optional[Dict[str, str]] = None,
             rows_for: Optional[Dict[str, List[str]]] = None, interim: bool = False) -> int:
    """ONE PASS (the module's text says what it is). Exit 0: every candidate that stood has its result; 2: nothing to
    do; 3: a step could not be done (said; what is finished stays, the pass can be started again).
    `rows_cli`: rows more for every candidate laid; `rows_for`: {task: rows for that candidate alone} (rows_asked).
    THE ORDER: the off-run (with the tree's own run beside it where no run alone stands for a row), the tests candidate
    by candidate, the short first (tests_guess) - with `interim`, PART 1 of a candidate is written and said as soon as
    ITS tests are read - then the rows with a switch on (the quick set, each one's own rows)."""
    started = now()
    if timed and timed_run(place).get("by") != place.role:
        say(f"--timed is for a pass inside a window that {place.role} has opened (run-start): none is open - nothing starts")
        return 3
    if place.runner_root != place.root and runner_ready(place):
        say(f"{runner_ready(place)} - nothing starts")
        return 3
    gathered = gather(place, tasks, save=not plan_only, parents=parents)
    records, stood, left_out = gathered["records"], gathered["stood"], dict(gathered["left_out"])
    commit = commit_of(place)
    said = []
    for task, entry in left_out.items():
        line = f"{place.role} (bench/auto.py) to {entry['to'] or '?'} - {task} is LEFT OUT of the automatic pass: {entry['why']}."
        for to in [word.strip() for word in str(entry["to"]).split(",") if word.strip()] or [""]:
            said.append({"to": to, "line": line, "sent": say_once(place, to, line, really=not plan_only)})
    builders = {one["task"]: one["builder"] for one in stood}
    rowers = [one for one in stood if one["kind"] == "rows"]
    plan = together(place, rowers)
    for conflict in plan["conflicts"]:
        line = (f"{place.role} (bench/auto.py) - {conflict['task']} and {', '.join(conflict['with'])}: {conflict['why']}. "
                f"{conflict['task']} is left out of this pass; whichever of them moves second is synced onto the other first.")
        for to in sorted({builders.get(conflict["task"]) or ""} | {builders.get(other) or "" for other in conflict["with"]}):
            said.append({"to": to, "line": line, "sent": say_once(place, to, line, really=not plan_only)})
        left_out[conflict["task"]] = {"why": plan["left_out"][conflict["task"]], "to": builders.get(conflict["task"]) or ""}
    laid = [one for one in rowers if one["task"] in plan["laid"]]
    testers = [one for one in stood if one["kind"] == "tests"]
    if not laid and not testers:
        for entry in said:
            say(("SAID  " if entry["sent"] else "said before / not sent  ") + entry["line"])
        say("no candidate to pass: nothing starts")
        return 2
    name = pass_name(commit, laid + testers, timed)
    manifest = manifest_rows(place)
    sets = read_json(place.root / "bench" / "sets.json") or {}
    kept = kept_switches(place.root)
    tried = sorted({switch for one in laid for switch in one["switches"] if switch not in kept})
    asked = {one["task"]: one["rows_named"] + list(rows_cli) + list((rows_for or {}).get(one["task"]) or []) for one in laid}
    own_wanted = {task: [row for row in dict.fromkeys(rows) if row in manifest] for task, rows in asked.items()}
    unknown_rows = sorted({row for rows in asked.values() for row in rows if row not in manifest})
    rows_of_nobody = sorted(task for task in rows_for or {} if task not in asked)       # named with rows, and not laid
    told = {"schema": SCHEMA, "pass": name, "started": started, "commit": commit, "role": place.role, "jobs": jobs,
            "timed": timed, "kept": kept, "tried": tried, "runner_root": str(place.runner_root),
            "candidates": {one["task"]: {"key": one["key"], "kind": one["kind"], "builder": one["builder"],
                                          "checker": one["checker"], "switches": one["switches"],
                                          "finished_at": one["finished_at"], "rows_named": one["rows_named"],
                                          "merged_onto_tree": one["merged_onto_tree"], "built_on": one.get("built_on") or "",
                                          "files": {path: {"how": item["how"], "sha256": item["final_sha256"],
                                                           "recorded": item["recorded"], "part": one["parts"].get(path)}
                                                    for path, item in one["files"].items()}} for one in stood},
            "left_out": {task: entry["why"] for task, entry in left_out.items()}, "said": said,
            "together": {"laid": plan["laid"], "conflicts": plan["conflicts"], "carries": plan["carries"],
                         "files": {path: {"sha256": entry["sha256"], "tasks": entry["tasks"], "how": entry["how"],
                                          "delete": entry["delete"]} for path, entry in plan["files"].items()}},
            "unknown_rows": unknown_rows, "rows_of_no_candidate": rows_of_nobody,
            "would_run": ([f"auto_{name}_off: the quick set, every switch of the candidates off"] if laid else [])
                         + ([f"auto_{name}_on: the quick set, {','.join(tried)} on together"] if laid and tried else [])
                         + [f"auto_{name}_{short_name(task)}_own: {', '.join(rows)}" for task, rows in own_wanted.items() if rows]
                         + [f"the tests {one['task']} changes, adds or names, in a copy of its own" for one in laid + testers]}
    if plan_only:
        if laid:                                              # what `same` will stand on - read, nothing written, no copy
            tree_now, runs_now = copy_key(place.root), alone_runs(place, save=False)
            told["reference"] = {"own": bool(reference_boards(runs_now, tree_now)),
                                 "carried": carry(place, runs_now, commit, tree_now, kept, save=False,
                                                  rows=list(sets.get(QUICK_SET) or [])),
                                 "read_from": "the tree's own folder as it lies (a plan makes no copy)"}
        print(json.dumps(told, indent=1, ensure_ascii=False))
        return 0
    passes = place.auto / "passes" / f"{name}.json"
    write_json(passes, told)
    if rows_of_nobody:
        say(f"--rows names {', '.join(rows_of_nobody)}: not laid in this pass - no row is run for it")
    ctx = {"runs": alone_runs(place), "listed": listed_clock_rows(place), "floor": read_json(place.floor_file) or {},
           "manifest": manifest}
    own_seconds = tree_seconds(place, ctx["runs"], ctx["floor"])
    expect = lambda rows_: expect_minutes(rows_, manifest, jobs, sets, own_seconds)
    copies: Dict[str, dict] = {}
    steps: Dict[str, List[dict]] = {one["task"]: [] for one in laid + testers}
    off_of: Dict[str, List[dict]] = {}
    on_of: Dict[str, List[dict]] = {}
    own_of: Dict[str, List[dict]] = {}
    tests_of: Dict[str, List[dict]] = {}
    tests_missing: Dict[str, List[str]] = {}
    tree_key: dict = {}
    problem = ""

    def note(tasks_: Iterable[str], step: Optional[dict], what: str) -> None:
        facts = step_facts(step, what)
        if facts:
            for task_ in tasks_:
                steps[task_].append(facts)

    def copy_of(one: dict) -> dict:
        """The copy with this candidate ALONE in it (the together copy where it is the only one laid)."""
        if len(laid) == 1 and laid[0]["task"] == one["task"] and "all" in copies:
            return copies["all"]
        if one["task"] not in copies:
            copies[one["task"]] = lay_copy(place, f"auto_{name}_{short_name(one['task'])}", together(place, [one])["files"])
            if tree_key and copies[one["task"]]["tree_key"] != tree_key:
                raise Problem("the tree's engine or knowledge moved while the pass ran: its copies do not stand on one "
                              "tree - start the pass again")
        return copies[one["task"]]

    def results(final: bool) -> None:
        """What is known of every candidate, written and said: results/auto/<TASK>/result.json and its one line.
        `final` False: PART 1 SO FAR - after the off-run and the tests OF THE CANDIDATE (a candidate whose tests are
        still to run is passed over), while the rows with the switch on are still to run (a part-1 stamp need not wait
        for them: the coordinator, 12-08 23:15). Such a result is `interim`, has no `finished`, and puts nothing on the
        list of what waits for the PC alone."""
        alone_now = bool(timed)
        waiting_rows, waiting_tests = [], []
        for one in laid + testers:
            task = one["task"]
            if not final and task not in tests_of:            # its tests are still to run: nothing of it is said yet
                continue
            record = records[task]
            has_switch = any(switch in tried for switch in one["switches"])
            off_rows = off_of.get(task, [])
            switch_rows = (on_of.get(task, []) + own_of.get(task, [])) if has_switch else (off_rows + own_of.get(task, []))
            every_row = off_rows + [row for row in switch_rows if row.get("what") != "off"]
            first_value, first_why = part_one(one["kind"], tests_of.get(task, []), off_rows, alone_now, has_switch)
            second_value, second_why = part_two(switch_rows) if one["kind"] == "rows" else (True, "no board can change")
            if not final and one["kind"] == "rows" and (has_switch or own_wanted.get(task)):
                second_value, second_why = "not run yet", "its rows with the switch on follow in this pass"
            if problem:
                first_value, first_why = (first_value if first_value is False else "not said"), f"the pass stopped: {problem}"
                second_value, second_why = (second_value if second_value is False else "not said"), f"the pass stopped: {problem}"
            merged = one["merged_onto_tree"]
            parent_id = one.get("built_on") or ""
            built_note = ("" if not parent_id else
                          f"laid after {parent_id}, over that record's own bytes" if one["kind"] == "rows" and parent_id in plan["laid"]
                          else f"{parent_id} is not laid with it: its copy holds {parent_id}'s lines as this record carries them")
            result = {
                "schema": SCHEMA, "task": task, "record_key": one["key"], "pass": name, "started": started,
                "finished": now() if final and not problem else "", "interim": not final,
                "problem": problem, "program": {"file": "bench/auto.py", "sha256": sha_of(read_bytes(Path(__file__)))},
                "record": {"status": record.get("status"), "finished_at": record.get("finished_at"), "builder": one["builder"],
                           "checker": one["checker"], "switch": record.get("switch") or "", "source": record.get("source")},
                "commit": told.get("copy_commit") or commit, "tree": tree_key, "kept": kept,
                "reference": told.get("reference"),               # what `same` stands on: a run alone of this tree, or one carried
                "runner_root": str(place.runner_root),            # where its runs lie: <it>/results/runs (the tree, or a second root)
                "switches": {"its": one["switches"], "on_together": tried if has_switch else []},
                "kind": one["kind"], "parts": one["parts"],
                "files": [{"path": path, "recorded": item["recorded"], "laid": item["final_sha256"], "base": item["base"],
                           "delete": item["delete"], "how": item["how"]} for path, item in one["files"].items()],
                "merged_onto_tree": merged, "built_on": parent_id, "built_on_note": built_note,
                "counts_for_the_record": not merged,
                "counts_when": ("" if not merged else "the tree moved under it: these rows and tests are of the MERGED bytes "
                                "(`merged_onto_tree`: the sha256 of every merged file). They count where the tool's own merged "
                                "move writes these very bytes (D-083: `swarm.py move <ID> <ROLE> --dry --merged-into <folder>` "
                                "shows them; the builder's `move --tests` may name this pass) - or for a second `done` whose "
                                "hashes they are"),
                "laid_with": [other["task"] for other in laid if other["task"] != task] if one["kind"] == "rows" else [],
                "copies": {key: {"name": value.get("name"), "commit": value.get("commit"), "key": value.get("key")}
                           for key, value in copies.items() if key in ("all", "tree", task)},
                "rows": {"off": off_rows, "on": on_of.get(task, []), "own": own_of.get(task, [])},
                "tests": tests_of.get(task, []), "tests_named_and_not_there": tests_missing.get(task, []),
                "steps": steps.get(task, []),
                "left_out": {name_: entry["why"] for name_, entry in left_out.items()},
                "part1": first_value, "part1_why": first_why, "part2": second_value, "part2_why": second_why,
            }
            write_json(place.auto / task / "result.json", result)
            for row in every_row if final else []:
                if row["step"] == STEP_REPEAT or row.get("bytes") == "waits":
                    waiting_rows.append({"task": task, "what": row.get("what"), "row": row["row"], "run": row["run"],
                                         "why": row.get("bytes_why") if row.get("bytes") == "waits" else row["why"],
                                         "pass": name, "since": now()})
            if final and not alone_now:
                for step in tests_of.get(task, []):
                    for module, entry in step["modules"].items():
                        if not (entry.get("exit") == 0 and not entry.get("failed") and not entry.get("errors") and (entry.get("run") or 0) > 0):
                            waiting_tests.append({"task": task, "module": module, "quick": step["quick"],
                                                  "try": step.get("try") or [], "pass": name,
                                                  "why": str(entry.get("why") or f"failed {entry.get('failed')}, errors {entry.get('errors')}"),
                                                  "since": now()})
            count = collections.Counter(row["step"] for row in every_row)
            so_far = "" if final else (" - PART 1 SO FAR, its rows with the switch on follow" if second_value == "not run yet"
                                       else " - SAID EARLY: nothing of its own follows in this pass")
            line = (f"{place.role} (bench/auto.py) to {one['checker'] or '?'} - AUTO {task}{so_far} (record {one['key']}, tree "
                    f"{result['commit']}): part1 {first_value}" + (f" ({first_why})" if first_why else "") + f"; part2 {second_value}"
                    + (f" ({second_why})" if second_why else "") + "; rows "
                    + (", ".join(f"{step} {number}" for step, number in sorted(count.items())) or "none")
                    + (f"; laid with {', '.join(result['laid_with'])}" if result["laid_with"] else "")
                    + (f"; built on {parent_id} ({built_note})" if parent_id else "")
                    + ("; MERGED ONTO THE TREE - see counts_when" if merged else "") + f"; {place.auto / task / 'result.json'}")
            for to in one["checkers"]:                            # who took it - or every checker, where nobody has yet
                say_once(place, to, line[:900])
            say(line)
        if final and (waiting_rows or waiting_tests):
            note_alone(place, waiting_rows, waiting_tests)

    try:
        if laid:
            everyone = [one["task"] for one in laid]
            first = everyone[0]
            copies["all"] = lay_copy(place, f"auto_{name}_all", plan["files"])
            root = Path(copies["all"]["root"])
            tree_key = copies["all"]["tree_key"]
            told["tree_key"], told["copy_commit"] = tree_key, copies["all"]["commit"]
            # EVERY COPY THE PASS WILL NEED IS MADE NOW: a stamp moves by itself (D-083), the tree may move while the pass
            # runs for hours, and a pass stands on ONE commit - a copy made later would be another tree's
            tree_copy = fresh_copy(place, f"auto_{name}_tree")
            copies["tree"] = dict(tree_copy, key=copy_key(Path(tree_copy["root"])))
            if copies["tree"]["key"] != tree_key:
                raise Problem("the tree's engine or knowledge moved while the pass made its copies: start the pass again")
            for one in laid + testers:
                copy_of(one)
            carried = carry(place, ctx["runs"], str(copies["all"]["commit"]), tree_key, kept,
                            rows=list(sets.get(QUICK_SET) or []))     # a carry is of the quick boards, and of no other row
            if carried["run"]:                                    # ROW BY ROW: each from the latest run alone that holds it
                carried["rows"] = [row for row in sets.get(QUICK_SET) or [] if row in carried["by_row"]]
            told["reference"] = {"own": bool(reference_boards(ctx["runs"], tree_key)), "carried": carried}
            write_json(passes, told)
            base_label = f"auto {name}: the tree ({copies['all']['commit']}) + {' + '.join(everyone)}"
            off = bench_step(place, f"auto_{name}_off", root, QUICK_SET, [], jobs, first,
                             f"{base_label}, every switch of theirs OFF; the quick set, jobs {jobs}"[:400],
                             expect(QUICK_SET), say, timed=timed, sleep=sleep)
            off_rows, _alone, judged = read_judged(place, off["run"], tree_key, ctx, first, jobs, say, timed, sleep,
                                                   carried=carried)
            note(everyone, off, "off: the quick rows, every switch of the candidates off")
            note(everyone, judged, "off, judged again by the frozen judge")
            beside: Dict[str, dict] = {}
            open_rows = [row["row"] for row in off_rows if row["step"] not in SAME_BOARD]
            if open_rows:                                     # no board of a run alone to be equal to: the tree beside it
                tree_run = bench_step(place, f"auto_{name}_tree", Path(tree_copy["root"]), open_rows, [], jobs, first,
                                      f"auto {name}: the tree alone ({tree_copy['commit']}) on the rows whose boards are "
                                      f"compared, beside the same work, jobs {jobs}"[:400],
                                      expect(open_rows), say, timed=timed, sleep=sleep)
                tree_rows, _alone, _none = read_judged(place, tree_run["run"], tree_key, ctx, first, jobs, say, timed, sleep,
                                                       judge=False, carried=carried)
                beside = {row["row"]: row for row in tree_rows}
                broke = sorted(row["row"] for row in tree_rows if row["row"] in (carried.get("rows") or [])
                               and row["step"] not in SAME_BOARD and row["clock"]["ends_by_itself"])
                if broke:                                     # a finding for the coordinator: said once
                    told["reference"]["broke_at"] = broke
                    from_runs = sorted({carried["by_row"].get(row, carried["run"]) for row in broke})
                    of_them = [dict((carried.get("runs") or {}).get(run_) or carried, run=run_) for run_ in from_runs]
                    line = (f"{place.role} (bench/auto.py) to COORDINATOR - THE CARRIED REFERENCE MAY BE BROKEN at "
                            f"{', '.join(broke)}: the tree's own board ({tree_copy['commit']}, run {tree_run['run']}, made beside "
                            f"the day's work) is not "
                            + " / ".join(f"{one_['run']}'s (the PC alone, the tree of {one_.get('commit')})" for one_ in of_them)
                            + " in a row whose log shows no clock - a move since then changed it with its switch off, or the "
                            f"day's load does (K-032's list says which rows a load changes). Carried over: "
                            + ", ".join(dict.fromkeys(str(entry.get("task")) for one_ in of_them
                                                      for entry in one_.get("over") or []))[:300] + ".")
                    said.append({"to": "COORDINATOR", "line": line, "sent": say_once(place, "COORDINATOR", line[:900])})
                note(everyone, tree_run, "the tree alone on the rows that are no board of a run with the PC alone")
            for row in off_rows:
                row["what"] = "off"
                row["bytes"], row["bytes_why"] = off_bytes(row, beside.get(row["row"]))
            off_of = {task: [dict(row) for row in off_rows] for task in everyone}
            differs = [row["row"] for row in off_rows if row["bytes"] == "differs"]
            if differs and len(laid) > 1:                     # whose files change the board? each candidate alone
                for one in laid:
                    own = bench_step(place, f"auto_{name}_{short_name(one['task'])}_off", Path(copy_of(one)["root"]), differs,
                                     [], jobs, one["task"],
                                     f"auto {name}: the tree + {one['task']} ALONE, its switch off, on the rows that "
                                     f"differ, jobs {jobs}"[:400], expect(differs), say,
                                     timed=timed, sleep=sleep)
                    rows_, _alone, judged = read_judged(place, own["run"], tree_key, ctx, one["task"], jobs, say, timed, sleep,
                                                        carried=carried)
                    note([one["task"]], own, "off, this candidate alone, on the rows that differ")
                    note([one["task"]], judged, "off alone, judged again by the frozen judge")
                    by_row = {}
                    for row in rows_:
                        row["what"] = "off"
                        row["bytes"], row["bytes_why"] = off_bytes(row, beside.get(row["row"]))
                        by_row[row["row"]] = row
                    off_of[one["task"]] = [by_row.get(row["row"], row) for row in off_of[one["task"]]]
        follows = any(one["kind"] == "rows" and (own_wanted.get(one["task"]) or any(switch in tried for switch in one["switches"]))
                      for one in laid)
        in_the_tree = test_files_of(place.root)
        guess = {}
        for one in laid + testers:                            # (a guess for the order only: the tree's test files stand for
            found = tests_named(records[one["task"]], in_the_tree)      # the copy's - a file the candidate adds is `changed`)
            guess[one["task"]] = tests_guess(place, found["changed"] + found["named"] + found["missing"])
        for one in sorted(laid + testers, key=lambda one: guess[one["task"]]):     # its tests, as its copy is - THE SHORT FIRST
            copy = copy_of(one)
            named = tests_named(records[one["task"]], test_files_of(Path(copy["root"])))
            modules = named["changed"] + named["named"]
            if named["missing"]:                              # named on its TESTS line and not in its copy: said, not run
                tests_missing[one["task"]] = named["missing"]
                say(f"{one['task']}: its `TESTS:` line names {', '.join(named['missing'])} - not in its copy: not run")
            steps_of_tests = []
            its_own = [switch for switch in one["switches"] if switch not in kept]     # (a kept switch is on as the copy is)
            for quick, chosen in ((False, [module for module in modules if not never_not_quick(module)]),
                                  (True, [module for module in modules if never_not_quick(module)])):
                for tries_ in ([], its_own) if its_own else ([],):       # BOTH WAYS: as the copy is, then with its switch on
                    if chosen:
                        step = tests_step(place, f"auto_{name}_{short_name(one['task'])}_tests" + ("_tried" if tries_ else "")
                                          + ("_quick" if quick else ""), Path(copy["root"]), chosen, quick, one["task"], say,
                                          timed=timed, sleep=sleep, tries=tries_)
                        steps_of_tests.append(step)
                        note([one["task"]], step, "tests" + (f" with {', '.join(tries_)} in PCBX_TRY" if tries_ else "")
                             + (" (--quick: D-058)" if quick else ""))
            tests_of[one["task"]] = steps_of_tests            # (set when they are READ: results() knows whose tests are in)
            if interim and follows:                           # PART 1 OF THIS CANDIDATE CAN BE SAID NOW: the off-run and its
                results(final=False)                          # tests are read - the others' follow, each when its own are
        if laid:
            owners = [one for one in laid if any(switch in tried for switch in one["switches"])]
            if tried:
                on = bench_step(place, f"auto_{name}_on", root, QUICK_SET, tried, jobs, first,
                                f"{base_label}; ON together: {', '.join(tried)}; the quick set, jobs {jobs}"[:400],
                                expect(QUICK_SET), say, timed=timed, sleep=sleep)
                on_rows, _alone, judged = read_judged(place, on["run"], dict(copies["all"]["key"], **{"try": tried}), ctx,
                                                      first, jobs, say, timed, sleep, same_stands=False)
                note([one["task"] for one in owners], on, "on: the quick rows, all waiting switches on together")
                note([one["task"] for one in owners], judged, "on, judged again by the frozen judge")
                for row in on_rows:
                    row["what"] = "on"
                on_of = {one["task"]: [dict(row) for row in on_rows] for one in owners}
                moved = [row["row"] for row in on_rows if row["step"] not in SAME_BOARD + (STEP_AT_FLOOR,)]
                if moved and len(owners) > 1:                 # split only where a row differs from the floor's counts
                    for one in owners:
                        mine = sorted(switch for switch in one["switches"] if switch in tried)
                        alone_on = bench_step(place, f"auto_{name}_{short_name(one['task'])}_on", root, moved, mine, jobs,
                                              one["task"], f"{base_label}; ON: {', '.join(mine)} only, on the rows that "
                                              f"moved with all together, jobs {jobs}"[:400],
                                              expect(moved), say, timed=timed, sleep=sleep)
                        rows_, _alone, judged = read_judged(place, alone_on["run"], dict(copies["all"]["key"], **{"try": mine}),
                                                            ctx, one["task"], jobs, say, timed, sleep, same_stands=False)
                        note([one["task"]], alone_on, "on: this candidate's switch alone, on the rows that moved")
                        note([one["task"]], judged, "on alone, judged again by the frozen judge")
                        by_row = {row["row"]: dict(row, what="on") for row in rows_}
                        on_of[one["task"]] = [by_row.get(row["row"], row) for row in on_of[one["task"]]]
            for one in laid:                                  # its own rows, its switch on, in a copy of its own
                wanted = own_wanted[one["task"]]
                if not wanted:
                    continue
                mine = sorted(switch for switch in one["switches"] if switch not in kept)
                copy = copy_of(one)
                own = bench_step(place, f"auto_{name}_{short_name(one['task'])}_own", Path(copy["root"]), wanted, mine, jobs,
                                 one["task"], f"auto {name}: the tree + {one['task']} alone, "
                                 f"{('ON: ' + ', '.join(mine)) if mine else 'no switch'}; its own rows, jobs {jobs}"[:400],
                                 expect(wanted), say, timed=timed, sleep=sleep)
                rows_, _alone, judged = read_judged(place, own["run"], dict(copy["key"], **{"try": mine}), ctx, one["task"],
                                                    jobs, say, timed, sleep, same_stands=False)
                note([one["task"]], own, "own: its rows, its switch on")
                note([one["task"]], judged, "own, judged again by the frozen judge")
                own_of[one["task"]] = [dict(row, what="own") for row in rows_]
    except Problem as error:
        problem = str(error)
        say(f"THE PASS STOPS: {problem}")
    results(final=True)
    told.update(finished=now(), problem=problem,
                copies={key: {"name": value.get("name"), "root": value.get("root"), "commit": value.get("commit"),
                              "key": value.get("key")} for key, value in copies.items()})
    write_json(passes, told)
    if not problem and not keep_copies:
        for value in copies.values():                         # the copies go; what was laid is in the results by hash
            place.ask("workcopy", place.role, "--name", str(value.get("name")), "--delete")
    return 3 if problem else 0


# --------------------------------------------------------------------------------------------- an engine copy as it stands (K-032)
def run_tree(place: Place, engine: Path, rows, against: str, out: Path, jobs: int, timed: bool, task: str, say: Callable,
             sleep: Callable = time.sleep) -> int:
    """NO CANDIDATE: an engine copy as it stands, run on the named rows as an ordinary job, and every board compared
    byte for byte with the board of `against` - a run of THE SAME TREE AND SWITCHES with the PC alone (K-032: tonight's
    M1 run again by day). -> `out`, ONE JSON document: each row `same bytes`, `same with ids apart` (KiCad's own item
    ids differ and nothing else - no difference) or `differs` (then the four counts of both, by the frozen judge, and
    what the clock decided in each), the jobs beside it, both speed-probe readings,
    the pass's length, and `clock_rows` - the list this program reads (listed_clock_rows). No verdict on anything.
    THE ROWS MAY COME IN PARTS: each call runs the rows it names as a run of its own and `out` gathers the parts
    (`parts`, `runs`) - a row run again replaces its entry; a part started again finds its run and repeats nothing."""
    began = time.time()
    if place.runner_root != place.root and runner_ready(place):
        say(f"{runner_ready(place)} - nothing starts")
        return 3
    engine = Path(engine).resolve()
    key = copy_key(engine)
    manifest = manifest_rows(place)
    sets = read_json(place.root / "bench" / "sets.json") or {}
    names = list(sets.get(rows) or []) if isinstance(rows, str) else list(rows)
    unknown = [row for row in names if row not in manifest]
    if unknown or not names:
        say(f"no such row: {', '.join(unknown) or '(none named)'} - nothing starts")
        return 2
    runs = alone_runs(place)
    reference_run = read_json(run_dir(place, against) / "run.json") or {}
    if against not in runs:
        say(f"{against} is no finished run with the PC alone (swarm/EVENTS.jsonl: start and end inside one window) - nothing starts")
        return 2
    if runs[against]["key"] != key:
        say(f"{against} is not the same tree and switches as {engine} ({key_text(runs[against]['key'])} against "
            f"{key_text(key)}) - nothing starts")
        return 2
    # THE ROWS MAY COME IN PARTS (the machine's arithmetic: 37 rows beside the builders are five hours of the ONE run
    # the runner allows at a time - in parts, the candidates' passes run between them): a part is a run of its own,
    # named by its rows, and `out` gathers the parts of one engine copy against one reference
    mark = hashlib.sha256(",".join(sorted(names)).encode("utf-8")).hexdigest()[:6]
    run_id = f"auto_tree_{key['engine']}_{time.strftime('%m%d')}_{mark}"
    ctx = {"runs": runs, "listed": listed_clock_rows(place), "floor": read_json(place.floor_file) or {}, "manifest": manifest}
    try:
        step = bench_step(place, run_id, engine, rows if isinstance(rows, str) else names, [], jobs, task,
                          f"auto tree: {engine.name} as it stands ({key_text(key)}) again beside the day's work, "
                          f"{len(names)} rows, jobs {jobs}; its boards against {against}'s"[:400],
                          expect_minutes(names, manifest, jobs, seconds=tree_seconds(place, runs, ctx["floor"])), say,
                          timed=timed, sleep=sleep)
        read, alone, judged = read_judged(place, run_id, key, ctx, task, jobs, say, timed, sleep)
    except Problem as error:
        say(f"THE PASS STOPS: {error}")
        return 3
    floor_py = beside("floor")
    theirs_dir = run_dir(place, f"{against}.rejudged")
    if not (theirs_dir / "run.json").is_file():
        theirs_dir = run_dir(place, against)
    listed: List[dict] = []
    for row in read:
        theirs_board = runs[against]["boards"].get(row["row"])
        theirs_clock = ends_by_itself(read_row(run_dir(place, against) / row["row"]), {})
        same = bool(row["board_sha256"]) and row["board_sha256"] == theirs_board
        ids = (not same and bool(row.get("board_ids_apart"))
               and row["board_ids_apart"] == apart_of(place, against, row["row"], manifest))
        entry = {"row": row["row"], "bytes": "same bytes" if same else SAME_IDS_APART if ids else "differs",
                 "board_sha256": row["board_sha256"], "board_sha256_alone": theirs_board, "seconds": row["seconds"],
                 "time_limit_s": row["time_limit_s"], "clock": row["clock"], "clock_alone": theirs_clock}
        same = same or ids                                    # the same board: KiCad's ids are no difference (step one-b)
        if not same:
            brief = lambda numbers: None if not numbers else {name: numbers.get(name) for name in
                                                              ("routed_pct", "placed_pct", "drc_errors", "hard_breaks",
                                                               "unconnected", "score", "time_s", "result", "why")}
            entry.update(counts=row["reading"], counts_judged_by=row["judged_by"],
                         counts_alone=brief(floor_py.row_of_run(theirs_dir, row["row"])), counts_alone_from=theirs_dir.name,
                         step=row["step"], why=row["why"])
        decided = row["clock"]["own_log"] or theirs_clock["own_log"]
        entry["clock_row"] = "" if same and not decided else (
            ("other bytes beside the day's work than with the PC alone" if not same
             else "the same bytes this time, and the clock decides in its own log") + (": " + ", ".join(decided) if decided else ""))
        listed.append(entry)
    earlier = read_json(out) or {}
    if not (earlier.get("key") == key and earlier.get("against") == against and earlier.get("engine") == str(engine)):
        earlier = {}                                          # another tree or another reference: a document of its own
    here = {entry["row"] for entry in listed}
    every = [entry for entry in earlier.get("rows") or [] if entry.get("row") not in here] + listed
    part = {"run": run_id, "written": now(), "rows": sorted(here), "jobs": jobs, "alone": alone,
            "beside": step.get("beside") or [], "looked": step.get("looked"), "speed": step.get("speed") or {},
            "seconds": step.get("seconds"), "pass_seconds": round(time.time() - began, 1), "reused": step.get("reused"),
            "rejudged": bool(judged)}
    before = next((entry for entry in earlier.get("parts") or [] if entry.get("run") == run_id), None)
    if step.get("reused") and before:                         # started again: its run was there - its times are the first's
        part = dict(before, reused=True)
    parts = [entry for entry in earlier.get("parts") or [] if entry.get("run") != run_id] + [part]
    clock_rows = [{"row": entry["row"], "why": entry["clock_row"]} for entry in every if entry.get("clock_row")]
    document = {"schema": SCHEMA, "written": now(), "what": "which rows does a day's load change? (K-032) - an engine copy "
                "run again beside the builders' jobs, every board against the board of the same tree with the PC alone",
                "engine": str(engine), "key": key, "run": run_id, "runs": [entry["run"] for entry in parts], "against": against,
                "runner_root": str(place.runner_root),
                "jobs": jobs, "jobs_alone": runs[against]["jobs"],
                "alone": alone, "rows_run": len(every), "same_bytes": sum(1 for entry in every if entry["bytes"] == "same bytes"),
                "same_ids_apart": [entry["row"] for entry in every if entry["bytes"] == SAME_IDS_APART],
                "differs": [entry["row"] for entry in every if entry["bytes"] == "differs"],
                "quick_rows_untouched": sorted(set(sets.get(QUICK_SET) or []) & {entry["row"] for entry in every
                                                                                 if entry["bytes"] != "differs"}),
                "quick_rows_not_run": sorted(set(sets.get(QUICK_SET) or []) - {entry["row"] for entry in every}),
                "beside": sorted({name for entry in parts for name in entry.get("beside") or []}),
                "looked": sum(entry.get("looked") or 0 for entry in parts),
                "speed": {"this_run": part["speed"], "alone_before_unit_s": runs[against].get("speed")},
                "seconds": round(sum(float(entry.get("seconds") or 0.0) for entry in parts), 1),
                "pass_seconds": round(sum(float(entry.get("pass_seconds") or 0.0) for entry in parts), 1),
                "reused": step.get("reused"), "rejudged": any(entry.get("rejudged") for entry in parts),
                "parts": parts, "clock_rows": clock_rows, "rows": every}
    write_json(out, document)
    say(f"{out}: {document['same_bytes']} of {document['rows_run']} rows the same bytes as {against}'s"
        + (f", {len(document['same_ids_apart'])} the same with ids apart" if document["same_ids_apart"] else "")
        + f", differs: {', '.join(document['differs']) or 'none'}; clock rows listed: {len(clock_rows)}")
    return 0


# --------------------------------------------------------------------------------------------- part 2 of a task that has moved
def run_switch(place: Place, task: str, rows_cli: List[str], jobs: int, timed: bool, say: Callable,
               sleep: Callable = time.sleep, keep_copies: bool = False, plan_only: bool = False) -> int:
    """PART 2 FOR A TASK THAT MOVED WITH ITS SWITCH OFF (D-080, rule 2.12): its record carries `switch_waits`
    ({"switch", "since", "for": the rows it waits for, "checker"}). A FRESH COPY of the tree as it stands - the task's
    files are in it - and the quick set, then the rows named beside it (the `ROWS:` line of its `done` text, the rows
    its `--switch-later` names, --rows), run WITH THAT SWITCH ON; every row is judged by the frozen judge and laid on
    the ladder against the floor. The same bytes as an earlier run alone of this tree and this switch are no pass by
    themselves: they make the reading one with the PC alone (read_run, `same_stands` False).
    -> results/auto/<TASK>/switch.json, ONE JSON document with `part2` (true / false / `waits for <rows>`), the rows
    that wait on results/auto/alone.json, and one line to the checker, who says `keep <TASK> <ROLE> yes|no` - this
    program keeps no switch. Exit 0: read; 2: nothing to do, said; 3: a step could not be done."""
    started = now()
    if timed and timed_run(place).get("by") != place.role:
        say(f"--timed is for a pass inside a window that {place.role} has opened (run-start): none is open - nothing starts")
        return 3
    if place.runner_root != place.root and runner_ready(place):
        say(f"{runner_ready(place)} - nothing starts")
        return 3
    record = task_record(place, task)
    waits = record.get("switch_waits") or {}
    switch = str(waits.get("switch") or "")
    if not switch:
        say(f"{task} has no switch that waits (status `{record.get('status')}`): only a task moved after a stamp with "
            f"--switch-later has one - nothing starts")
        return 2
    kept = kept_switches(place.root)
    if switch in kept:
        say(f"{switch} of {task} is in `kept` already - nothing starts")
        return 2
    commit = commit_of(place)
    mark = json.dumps([commit, task, switch, "alone" if timed else "beside other work"])
    name = hashlib.sha256(mark.encode("utf-8")).hexdigest()[:8]
    manifest = manifest_rows(place)
    sets = read_json(place.root / "bench" / "sets.json") or {}
    quick = list(sets.get(QUICK_SET) or [])
    said_rows = rows_named(record) + re.findall(ROW_ID, str(waits.get("for") or "")) + list(rows_cli)
    own = [row for row in dict.fromkeys(said_rows) if row in manifest and row not in quick]
    unknown = sorted({row for row in said_rows if row not in manifest})
    checker = str(waits.get("checker") or ", ".join(checkers_of(record)))      # part 1's checker says `keep`
    told = {"schema": SCHEMA, "task": task, "switch": switch, "waits": waits, "pass": name, "started": started, "commit": commit,
            "role": place.role, "jobs": jobs, "timed": timed, "kept": kept, "checker": checker, "own_rows": own,
            "runner_root": str(place.runner_root),
            "unknown_rows": unknown,
            "would_run": [f"auto_{name}_sw: the quick set, {switch} on"]
                         + ([f"auto_{name}_sw_own: {', '.join(own)}, {switch} on"] if own else [])}
    if plan_only:
        print(json.dumps(told, indent=1, ensure_ascii=False))
        return 0
    ctx = {"runs": alone_runs(place), "listed": listed_clock_rows(place), "floor": read_json(place.floor_file) or {},
           "manifest": manifest}
    own_seconds = tree_seconds(place, ctx["runs"], ctx["floor"])
    steps: List[dict] = []
    rows: Dict[str, List[dict]] = {"quick": [], "own": []}
    copy: dict = {}
    problem = ""
    try:
        copy = fresh_copy(place, f"auto_{name}_switch")
        root = Path(copy["root"])
        key = dict(copy_key(root), **{"try": [switch]})
        copy["key"] = key
        label = f"auto switch {name}: the tree ({copy['commit']}) with {switch} ON ({task}, part 2)"
        for what, run_id, wanted in (("quick", f"auto_{name}_sw", QUICK_SET), ("own", f"auto_{name}_sw_own", own)):
            if not wanted:
                continue
            step = bench_step(place, run_id, root, wanted, [switch], jobs, task,
                              f"{label}; {'the quick set' if what == 'quick' else 'its own rows'}, jobs {jobs}"[:400],
                              expect_minutes(wanted, manifest, jobs, sets, own_seconds), say, timed=timed, sleep=sleep)
            read, _alone, judged = read_judged(place, step["run"], key, ctx, task, jobs, say, timed, sleep, same_stands=False)
            rows[what] = [dict(row, what="switch") for row in read]
            for facts in (step_facts(step, f"switch on: {'the quick rows' if what == 'quick' else 'its own rows'}"),
                          step_facts(judged, "judged again by the frozen judge")):
                if facts:
                    steps.append(facts)
    except Problem as error:
        problem = str(error)
        say(f"THE PASS STOPS: {problem}")
    every_row = rows["quick"] + rows["own"]
    value, why = part_two(every_row)
    if problem:
        value, why = (value if value is False else "not said"), f"the pass stopped: {problem}"
    document = dict(told, finished="" if problem else now(), problem=problem,
                    program={"file": "bench/auto.py", "sha256": sha_of(read_bytes(Path(__file__)))},
                    record={"status": record.get("status"), "builder": record.get("owner") or record.get("role"),
                            "finished_at": record.get("finished_at")},
                    commit=copy.get("commit") or commit, tree=copy.get("key"),
                    copy={"name": copy.get("name"), "commit": copy.get("commit")}, rows=rows, steps=steps,
                    part2=value, part2_why=why)
    document.pop("would_run", None)
    at = place.auto / task / "switch.json"
    write_json(at, document)
    waiting = [{"task": task, "what": "switch", "row": row["row"], "run": row["run"], "why": row["why"], "pass": name,
                "since": now()} for row in every_row if row["step"] == STEP_REPEAT]
    if waiting:
        note_alone(place, waiting, [])
    count = collections.Counter(row["step"] for row in every_row)
    line = (f"{place.role} (bench/auto.py) to {checker or '?'} - AUTO SWITCH {task}: {switch} ON, on the tree "
            f"{document['commit']}: part2 {value}" + (f" ({why})" if why else "") + "; rows "
            + (", ".join(f"{step} {number}" for step, number in sorted(count.items())) or "none")
            + f"; {at} - the word is yours: `keep {task} <ROLE> yes|no`")
    for to in [word.strip() for word in checker.split(",") if word.strip()]:
        say_once(place, to, line[:900])
    say(line)
    if copy and not problem and not keep_copies:
        place.ask("workcopy", place.role, "--name", str(copy.get("name")), "--delete")
    return 3 if problem else 0


def show(place: Place, task: str) -> int:
    result = read_json(place.auto / task / "result.json")
    switched = read_json(place.auto / task / "switch.json")
    if switched:
        print(f"{task}, its switch {switched.get('switch')} ON (pass {switched.get('pass')}, tree {switched.get('commit')}): "
              f"part2 {switched.get('part2')} {switched.get('part2_why') or ''}")
        for what in ("quick", "own"):
            for row in (switched.get("rows") or {}).get(what) or []:
                print(f"  sw  {row['row']:34s} {row['step']:13s} {str(row.get('why'))[:130]}")
    if not result:
        if switched:
            return 0
        print(f"no result of {task} in {place.auto / task}")
        return 2
    print(f"{task} (record {result.get('record_key')}, pass {result.get('pass')}, tree {result.get('commit')}): "
          f"part1 {result.get('part1')} {result.get('part1_why') or ''} | part2 {result.get('part2')} {result.get('part2_why') or ''}")
    for what in ("off", "on", "own"):
        for row in (result.get("rows") or {}).get(what) or []:
            print(f"  {what:3s} {row['row']:34s} {row['step']:13s} {row.get('bytes') or '':20s} {str(row.get('why'))[:110]}")
    for step in result.get("tests") or []:
        for module, entry in step["modules"].items():
            print(f"  test {module}: run {entry.get('run')}, failed {entry.get('failed')}, errors {entry.get('errors')}, "
                  f"exit {entry.get('exit')}" + (" (--quick)" if step.get("quick") else ""))
    for name, why in (result.get("left_out") or {}).items():
        print(f"  left out of the pass: {name} - {why}")
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    one = sub.add_parser("pass", help="one pass over the named tasks (none named: every waiting candidate)")
    one.add_argument("tasks", nargs="*")
    one.add_argument("--rows", nargs="*", default=[], metavar="ROW | TASK=ROW,ROW",
                     help="rows beside those a candidate's `done` text names: for every candidate laid, or (TASK=...) for "
                          "that candidate alone")
    one.add_argument("--plan-only", action="store_true", help="read the records, print what WOULD be laid and run: no copy, no file")
    one.add_argument("--keep-copies", action="store_true", help="leave the pass's work copies where they are")
    one.add_argument("--parent", action="append", default=[], metavar="CHILD=PARENT",
                     help="a record developed from another record's bytes (D-082's lineage), where its record does not "
                          "say so itself (`done --built-on`): it is merged over that record's bytes")
    two = sub.add_parser("tree", help="an engine copy as it stands against a run of it with the PC alone (K-032)")
    two.add_argument("--engine", required=True)
    two.add_argument("--rows", default="", help="a,b,c")
    two.add_argument("--set", dest="row_set", default="", help="the name of a set of bench/sets.json")
    two.add_argument("--against", required=True, help="the run with the PC alone whose boards are the reference")
    two.add_argument("--out", default="")
    two.add_argument("--task", default="K-032")
    three = sub.add_parser("show", help="a task's result in a few lines")
    three.add_argument("task")
    four = sub.add_parser("switch", help="part 2 of a task that moved with its switch off: its rows with the switch on")
    four.add_argument("task")
    four.add_argument("--rows", nargs="*", default=[], help="rows beside the quick set and those its record names")
    four.add_argument("--plan-only", action="store_true", help="print what WOULD run: no copy, no file")
    four.add_argument("--keep-copies", action="store_true", help="leave the work copy where it is")
    for command in (one, two, three, four):
        command.add_argument("--role", default="CHECKER-2", help="whose jobs, copies and messages these are")
        command.add_argument("--root", default="", metavar="DIR",
                             help="the tree this program works for (default: the folder its own bench/ lies in) - for a "
                                  "run of the program out of a work copy, before it is in the tree: records, results, "
                                  "the swarm's files and the runner are DIR's, the program's bytes are the copy's")
    for command in (one, two, four):
        command.add_argument("--runner-root", default="", metavar="DIR",
                             help="a SECOND RUNNER beside the tree's: a work copy of the tool's own making - the program's "
                                  "runs, their lock and their history then live under DIR\\results (the runner is started "
                                  "from DIR\\bench); the runs with the PC alone are read from the tree's results\\runs")
        command.add_argument("--jobs", type=int, default=DAY_JOBS, help="rows side by side (2 by day; the floor has 4)")
        command.add_argument("--timed", action="store_true",
                             help="inside a window this role has opened with run-start: the steps start as jobs of that "
                                  "window. The program itself opens none")
    args = parser.parse_args(argv)
    place = Place(root=Path(args.root).resolve() if args.root else ROOT, role=args.role,
                  runner_root=Path(args.runner_root).resolve() if getattr(args, "runner_root", "") else None)
    say = lambda text: print(text, flush=True)
    if args.command == "show":
        return show(place, args.task.upper())
    if args.command == "switch":
        rows = [row.strip() for word in args.rows for row in word.split(",") if row.strip()]
        return run_switch(place, args.task.upper(), rows, args.jobs, args.timed, say, keep_copies=args.keep_copies,
                          plan_only=args.plan_only)
    if args.command == "tree":
        if bool(args.rows) == bool(args.row_set):
            print("name the rows: --rows a,b or --set NAME (one of the two)")
            return 2
        rows = args.row_set or [row.strip() for row in args.rows.split(",") if row.strip()]
        out = Path(args.out) if args.out else place.auto / "load_rows.json"
        return run_tree(place, Path(args.engine), rows, args.against, out, args.jobs, args.timed, args.task, say)
    rows, rows_for = rows_asked(args.rows)
    parents = {}
    for word in args.parent:
        child, _, parent = word.partition("=")
        if not child.strip() or not parent.strip():
            print(f"--parent takes CHILD=PARENT, not `{word}`")
            return 2
        parents[child.strip().upper()] = parent.strip().upper()
    return run_pass(place, [task.upper() for task in args.tasks], rows, args.plan_only, args.jobs, args.timed, say,
                    keep_copies=args.keep_copies, parents=parents, rows_for=rows_for, interim=True)


if __name__ == "__main__":
    sys.path.insert(0, str(HERE))
    sys.exit(main())
