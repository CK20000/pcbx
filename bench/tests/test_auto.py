r"""
Tests of bench/auto.py (K-031): the reading of a record, the bytes of a copy, the PC-alone windows, the clock, the
ladder, part 1 and part 2, and whole passes on a PLANTED benchmark.

Everything lies in a scratch folder under work/CHECKER-2/bench_tests; the tree's results/ and swarm/ are never touched.
tools/swarm.py is stood in for by a function (Box.ask): its `job` WRITES what the benchmark runner or run_tests.py
would have written - a run's folder with boards made by a planted rule, a judgement, a results file. No engine, no
KiCad, no benchmark run. bench/floor.py and the runner's fingerprints are the real ones.

THE PLANTED ENGINE is one file, pcbx/route/run.py. A board is: the row, the file's lines that are no comment, and for
every switch tried a line of the file that names it - `ON V2-X: lower a.route` makes the board of a.route one DRC error
worse with V2-X on, `ON V2-X: raise a.route` gives it more routed %, `ON V2-X: touch a.route` other bytes with the
floor's counts. A comment more changes no board; any other new line changes every board. A row named in `Box.ids` gets
a `(uuid "...")` line of its own in every run, as KiCad gives its items ids: the same board with other ids.
"""
from __future__ import annotations

import hashlib
import json
import shutil
import sys
import unittest
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from bench import auto, floor                                     # noqa: E402

ROWS = ["a.route", "a.place", "b.route", "b.place"]
QUICK = ["a.route", "b.place"]
ZONE = timezone(timedelta(hours=5, minutes=30))
BASE = b"one\ntwo\nthree\nfour\nfive\n"
FLOOR_NUMBERS = {"routed_pct": 90.0, "placed_pct": 100.0, "unconnected": 3, "drc_errors": 0, "hard_breaks": 0,
                 "score": 50.0, "time_s": 10.0}


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class Box:
    """A scratch tree, benchmark, floor and swarm - see the module's text."""

    def __enter__(self) -> "Box":
        self.root = ROOT / "work" / "CHECKER-2" / "bench_tests" / f"auto_{uuid.uuid4().hex[:8]}"
        self.write("pcbx/__init__.py", b"ROOT = None\n")
        self.write("pcbx/route/run.py", BASE)
        self.write("pcbx/tests/test_route_run.py", b"# the test of run.py\n")
        self.write("pcbx/tests/test_other.py", b"# another test\n")
        self.write("knowledge/improvements.yaml", b"kept: [V2-KEPT]\n")
        auto.write_json(self.root / "bench" / "manifest.json", {"rows": [
            {"id": row, "input": f"boards/{row.split('.')[0]}/{row.split('.')[0]}.kicad_pcb", "stage": row.split(".")[1],
             "time_limit_s": 600} for row in ROWS]})
        auto.write_json(self.root / "bench" / "manifest_v2.json", {"rows": []})
        auto.write_json(self.root / "bench" / "sets.json", {"QUICK": QUICK})
        auto.write_json(self.root / "results" / "floor.json", {
            "schema": 1, "engine": "v1.0.0", "jobs": 4, "runs": [{"run": "floor_a", "scorer": "s1"}],
            "scorer_of": {"floor_a": "s1"}, "scorers_equal": [],
            "rows": {row: dict(FLOOR_NUMBERS, result=True, why=None, from_run="floor_a",
                               band={"routed_pct": 0.0, "score": 0.0, "measured": False}) for row in ROWS}})
        (self.root / "swarm").mkdir(parents=True)
        self.records, self.sent, self.jobs_started, self.logs = {}, [], [], {}
        self.at = datetime(2026, 12, 9, 10, 0, 0, tzinfo=ZONE)        # the box's own clock: a minute a stamp
        self.red = set()                                              # test modules that fail
        self.red_tried = set()                                        # ... that fail only with a switch in PCBX_TRY
        self.clock_words = {}                                         # {row: a line for its log}
        self.ids = set()                                              # rows whose board gets another uuid in every run
        self.place = auto.Place(root=self.root, role="CHECKER-2", ask=self.ask)
        self.place.probe = False
        self.lines = []
        return self

    def __exit__(self, *_exc) -> None:
        shutil.rmtree(self.root, ignore_errors=True)

    # ---- files and times
    def write(self, path: str, data: bytes, under: Path = None) -> None:
        target = (under or self.root) / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)

    def stamp(self) -> str:
        self.at += timedelta(minutes=1)
        return self.at.isoformat(timespec="seconds")

    def window(self, begins: str, ends: str = "", label: str = "a window") -> None:
        """A pair run_start / run_end in swarm/EVENTS.jsonl (times HH:MM of the box's day); no `ends`: still on."""
        day = self.at.strftime("%Y-%m-%d")
        with open(self.root / "swarm" / "EVENTS.jsonl", "a", encoding="utf-8") as handle:
            handle.write(json.dumps({"time": f"{day}T{begins}:00+05:30", "event": "run_start", "role": "CHECKER", "text": label}) + "\n")
            if ends:
                handle.write(json.dumps({"time": f"{day}T{ends}:00+05:30", "event": "run_end", "role": "CHECKER", "text": label}) + "\n")

    def close(self, ends: str, label: str = "a window") -> None:
        """The run_end of a window that was still on."""
        day = self.at.strftime("%Y-%m-%d")
        with open(self.root / "swarm" / "EVENTS.jsonl", "a", encoding="utf-8") as handle:
            handle.write(json.dumps({"time": f"{day}T{ends}:00+05:30", "event": "run_end", "role": "CHECKER", "text": label}) + "\n")

    def later(self, clock: str) -> None:
        """The box's clock set on to HH:MM of its day."""
        hour, minute = (int(word) for word in clock.split(":"))
        self.at = self.at.replace(hour=hour, minute=minute, second=0)

    def say(self, text: str) -> None:
        self.lines.append(text)

    # ---- the records
    def candidate(self, task: str, files: dict, switch: str = "", text: str = "", status: str = "done",
                  builder: str = "BUILDER-A", finished: str = "", deletes=(), built_on: str = "") -> dict:
        """A `done` record of `task`: its files (path: bytes) lie in a source folder; base = the tree's file now.
        `built_on`: the task whose bytes it was developed from (the tool's `done --built-on`)."""
        source = self.root / "work" / builder / task.lower()
        listed = []
        for path, data in files.items():
            self.write(path, data, under=source)
            base = auto.read_bytes(self.root / path)
            listed.append({"path": path, "sha256": sha(data), "base": None if base is None else sha(base), "delete": False})
        for path in deletes:
            listed.append({"path": path, "sha256": None, "base": sha(auto.read_bytes(self.root / path)), "delete": True})
        self.records[task] = {"id": task, "status": status, "role": builder, "owner": builder,
                              "checker": "CHECKER",           # the field of the days before the one queue: it says nothing
                              "verifying": {"by": "CHECKER-2", "since": "2026-12-09T09:00:00+05:30"},     # who TOOK it
                              "switch": switch, "source": str(source), "files": listed, "result": text,
                              "finished_at": finished or self.stamp()}
        if built_on:
            self.records[task]["built_on"] = built_on
        return self.records[task]

    # ---- the planted engine
    @staticmethod
    def board(engine: Path, row: str, tries) -> bytes:
        lines = (auto.read_bytes(Path(engine) / "pcbx" / "route" / "run.py") or b"").decode("utf-8").splitlines()
        code = [line for line in lines if not line.startswith(("#", "ON "))]
        named = [line for line in lines if any(line.startswith(f"ON {switch}:") and line.endswith(" " + row) for switch in tries)]
        return ("\n".join([row] + code + named) + "\n").encode("utf-8")

    @staticmethod
    def numbers(board: bytes) -> dict:
        text = board.decode("utf-8")
        numbers = {"routed_pct": 90.0, "placed_pct": 100.0, "unconnected": 3, "drc_errors": 0, "hard_rule_breaks": 0,
                   "score": 50.0, "time_s": 10.0}
        if ": lower " in text:
            numbers["drc_errors"] = 1
        if ": raise " in text:
            numbers["routed_pct"] = 95.0
        return numbers

    def write_run(self, run_id: str, engine: Path, rows, tries=(), jobs: int = 2, started: str = "", finished: str = "",
                  runs: Path = None) -> None:
        """A finished run as bench/run_benchmark.py leaves it: run.json, summary.json and per row the board, the
        engine's log, row.json and score.json. `runs`: the runs folder of the root the runner was started from
        (default: the tree's results/runs)."""
        runner = auto.beside("run_benchmark")
        prints = runner.fingerprint(auto.runner_parts(Path(engine)))
        manifest = auto.manifest_rows(self.place)
        run_dir = (runs or self.root / "results" / "runs") / run_id
        started = started or self.stamp()
        for row in rows:
            data = self.board(engine, row, tries)
            if row in self.ids:                                       # KiCad's own item ids: others in every run
                data += f'(uuid "{uuid.uuid4()}")\n'.encode("ascii")
            out = run_dir / row / "out"
            out.mkdir(parents=True, exist_ok=True)
            (out / Path(manifest[row]["input"]).name).write_bytes(data)
            (out / "log.txt").write_text("routed\n" + self.clock_words.get(row, "") + "\n", encoding="utf-8")
            auto.write_json(run_dir / row / "score.json", dict(self.numbers(data), board_sha256=sha(data), invalid=[],
                                                               check_present=True))
            auto.write_json(run_dir / row / "row.json", {"row": row, "exit_code": 0, "seconds": 10.0, "ended_at_limit": False,
                                                         "time_limit_s": 600, "over_limit": False, "board": True,
                                                         "check": True, "scored": True})
        auto.write_json(run_dir / "run.json", {"run_id": run_id, "label": run_id, "try": ",".join(sorted(tries)) or None,
                                               "jobs": jobs, "rows": list(rows), "started": started,
                                               "finished": finished or self.stamp(), "fingerprint_end": prints,
                                               "state": {"scorer": "s1"}})
        auto.write_json(run_dir / "summary.json", {"total_score": 1.0})

    def write_rejudged(self, run_id: str, runs: Path = None) -> None:
        runs = runs or self.root / "results" / "runs"
        source = runs / run_id
        target = runs / f"{run_id}.rejudged"
        run = auto.read_json(source / "run.json")
        manifest = auto.manifest_rows(self.place)
        for row in run["rows"]:
            data = (source / row / "out" / Path(manifest[row]["input"]).name).read_bytes()
            auto.write_json(target / row / "score.json", dict(self.numbers(data), board_sha256=sha(data), invalid=[],
                                                              check_present=True))
            auto.write_json(target / row / "row.json", dict(auto.read_json(source / row / "row.json"), rejudged=True))
        auto.write_json(target / "run.json", {"run_id": target.name, "rejudged_from": run_id, "scorer": "s1",
                                              "rows": run["rows"], "jobs": run["jobs"], "try": run["try"]})
        auto.write_json(target / "summary.json", {"total_score": 1.0})

    # ---- what stands for tools/swarm.py
    def ask(self, *words):
        words = [str(word) for word in words]
        verb = words[0]
        if verb == "tasks" and "--id" in words:
            record = self.records.get(words[words.index("--id") + 1])
            return (0, json.dumps(record)) if record else (1, "no such task")
        if verb == "tasks":
            return 0, "\n".join(f"{task}   {record['status']}   {record['role']}   F1   fix" for task, record in self.records.items()
                                if record["status"] == "done")
        if verb == "send":
            self.sent.append((words[1], words[3]))
            return 0, f"sent to {words[1]}"
        if verb == "workcopy":
            name = words[words.index("--name") + 1]
            copy = self.root / "work" / words[1] / name
            if "--delete" in words:
                shutil.rmtree(copy, ignore_errors=True)
                return 0, "{}"
            for top in ("pcbx", "knowledge"):
                shutil.copytree(self.root / top, copy / top)
            auto.write_json(copy / ".base.json", {"made": self.stamp(), "commit": "abc1234", "role": words[1], "files": {}})
            return 0, "{}"
        if verb == "job":
            name, command = words[2], words[words.index("--") + 1:]
            cwd = Path(words[words.index("--cwd") + 1])
            job_id = f"{words[1]}_{name}_{len(self.jobs_started):03d}"
            head = words[:words.index("--")]                           # the tool's own words, `--env K=V ...` among them
            env = dict(word.split("=", 1) for word in head[head.index("--env") + 1:] if "=" in word) if "--env" in head else {}
            self.jobs_started.append({"job": job_id, "name": name, "command": command, "timed": "--timed" in words, "cwd": str(cwd),
                                      "env": env})
            log = self.root / "work" / words[1] / "jobs" / job_id / "log.txt"
            log.parent.mkdir(parents=True, exist_ok=True)
            code = self.do(command, cwd, env)
            log.write_text(f"=== START {job_id} {self.stamp()} | {' '.join(command)[:80]} ===\nPROGRESS 1/1 rows\n"
                           f"=== END {job_id} {self.stamp()} | exit {code} | 1.0 s | ended by itself ===\n", encoding="utf-8")
            return 0, f"started hidden: {job_id}\nlog: {log}"
        return 1, f"the box knows no `{verb}`"

    def do(self, command, cwd: Path, env: dict = None) -> int:
        """What the job's command would have left behind. `env`: the job's environment as the tool was asked for it."""
        tried = bool((env or {}).get("PCBX_TRY"))
        value = lambda flag: command[command.index(flag) + 1]
        runs = None
        if command[1].endswith("run_benchmark.py"):                 # the runner keeps its runs under the root it lies in
            runs = Path(command[1]).parents[1] / "results" / "runs"
        if command[1].endswith("run_benchmark.py") and command[2] == "run":
            rows = auto.read_json(self.root / "bench" / "sets.json")[value("--set")] if "--set" in command else value("--rows").split(",")
            tries = value("--try").split(",") if "--try" in command else []
            self.write_run(value("--run-id"), Path(value("--engine")), rows, tries, jobs=int(value("--jobs")), runs=runs)
            return 0
        if command[1].endswith("run_benchmark.py") and command[2] == "rejudge":
            self.write_rejudged(command[3], runs=runs)
            return 0
        if command[1] == "run_tests.py":
            modules = [command[index + 1] for index, word in enumerate(command) if word == "--only"]
            with open(value("--results"), "a", encoding="utf-8") as handle:
                for module in modules:
                    bad = module in self.red or (tried and module in self.red_tried)
                    handle.write(json.dumps({"module": module, "exit": 1 if bad else 0, "run": 3, "ok": 2 if bad else 3,
                                             "failed": 1 if bad else 0, "errors": 0, "skipped": 0, "why": ""}) + "\n")
            return 1 if any(module in self.red or (tried and module in self.red_tried) for module in modules) else 0
        return 2


class TheRecord(unittest.TestCase):
    def test_the_rows_a_done_text_names(self):
        # rule 2.12 as the tool reads it (12-09): a line that BEGINS with `ROWS:` names rows, a sentence names nothing
        record = {"result": "B-9: the fix; ROWS: no_such.route in a sentence names nothing.\nROWS: h743_fc.route, esc_rev1.route and more "
                            "words\n  ROWS: aioc.place.\nTESTS: none"}
        self.assertEqual(auto.rows_named(record), ["h743_fc.route", "esc_rev1.route", "aioc.place"])
        self.assertEqual(auto.rows_named({"result": "no row is named here, test_route_run is"}), [])
        self.assertTrue(auto.rows_none({"result": "what it does\nROWS: none (no row can reach it)\nTESTS: pcbx/tests/test_x.py"}))
        self.assertFalse(auto.rows_none({"result": "its ROWS: none - said in a sentence"}))
        self.assertFalse(auto.rows_none({"result": "ROWS: a.route, none other"}))
        self.assertFalse(auto.rows_none(record))

    def test_the_tests_a_record_changes_and_names(self):
        with Box() as box:
            record = box.candidate("B-1", {"pcbx/route/run.py": BASE + b"# c\n", "pcbx/tests/test_route_new.py": b"# new\n"},
                                   text="the tests: test_other in a sentence names nothing, nor does run_tests.py there\n"
                                        "TESTS: pcbx/tests/test_route_new.py, pcbx/tests/test_other.py pcbx/tests/test_not_there.py; 5 green")
            known = auto.test_files_of(box.root)
            known["test_route_new"] = "pcbx/tests/test_route_new.py"
            self.assertEqual(auto.tests_named(record, known), {"changed": ["pcbx/tests/test_route_new.py"],
                                                               "named": ["pcbx/tests/test_other.py"],
                                                               "missing": ["pcbx/tests/test_not_there.py"]})
            self.assertEqual(auto.tests_named(dict(record, result="tests: test_other 2"), known)["named"], [])    # a sentence
            self.assertTrue(auto.never_not_quick("pcbx/tests/test_kicad_no_window.py"))

    def test_a_second_record_of_a_task_has_another_key(self):
        with Box() as box:
            first = auto.record_key(box.candidate("B-1", {"pcbx/route/run.py": BASE + b"# c\n"}))
            again = auto.record_key(box.candidate("B-1", {"pcbx/route/run.py": BASE + b"# d\n"}))
            self.assertNotEqual(first, again)
            self.assertEqual(auto.waiting_tasks(box.place), ["B-1"])

    def test_which_part_a_file_counts_in_is_asked_of_the_runner(self):
        with Box() as box:
            record = box.candidate("B-1", {"pcbx/route/run.py": BASE + b"# c\n", "pcbx/tests/test_route_run.py": b"# t\n",
                                           "pcbx/checker/gate.py": b"# judge\n", "knowledge/rules.yaml": b"a: 1\n",
                                           "bench/floor.py": b"# the instrument\n"})
            parts = auto.parts_named(box.place, record)
            self.assertEqual(parts, {"pcbx/route/run.py": "engine", "pcbx/tests/test_route_run.py": "none",
                                     "pcbx/checker/gate.py": "judge", "knowledge/rules.yaml": "knowledge",
                                     "bench/floor.py": "none"})
            self.assertEqual(auto.kind_of(parts), "judge")
            self.assertEqual(auto.kind_of({"a": "engine", "b": "none"}), "rows")
            self.assertEqual(auto.kind_of({"a": "none"}), "tests")


class DoesItStand(unittest.TestCase):
    def test_as_recorded(self):
        with Box() as box:
            one = auto.stands(box.place, box.candidate("B-1", {"pcbx/route/run.py": BASE + b"# c\n"}))
            self.assertTrue(one["ok"])
            self.assertEqual(one["files"]["pcbx/route/run.py"]["how"], "as recorded")
            self.assertEqual(one["merged_onto_tree"], {})

    def test_not_done_and_changed_after_done(self):
        with Box() as box:
            record = box.candidate("B-1", {"pcbx/route/run.py": BASE + b"# c\n"}, status="claimed")
            self.assertIn("not `done`", auto.stands(box.place, record)["why"])
            record = box.candidate("B-2", {"pcbx/route/run.py": BASE + b"# c\n"})
            box.write("pcbx/route/run.py", BASE + b"# c, and one more\n", under=Path(record["source"]))
            one = auto.stands(box.place, record)
            self.assertFalse(one["ok"])
            self.assertIn("its source changed after `done`: pcbx/route/run.py", one["why"])

    def test_the_tree_moved_under_it_and_it_merges(self):
        with Box() as box:
            record = box.candidate("B-1", {"pcbx/route/run.py": BASE.replace(b"five", b"FIVE")})
            auto.save_record(box.place, record)                       # at first sight: the base is kept
            box.write("pcbx/route/run.py", BASE.replace(b"two", b"TWO"))     # another record moved
            one = auto.stands(box.place, record, blobs=lambda *_: [])
            self.assertTrue(one["ok"])
            entry = one["files"]["pcbx/route/run.py"]
            self.assertEqual(entry["how"], "merged onto the tree")
            self.assertEqual(entry["final"], b"one\nTWO\nthree\nfour\nFIVE\n")
            self.assertEqual(one["merged_onto_tree"], {"pcbx/route/run.py": sha(b"one\nTWO\nthree\nfour\nFIVE\n")})

    def test_the_tree_moved_under_it_and_it_does_not_merge(self):
        with Box() as box:
            record = box.candidate("B-1", {"pcbx/route/run.py": BASE.replace(b"two", b"2")})
            auto.save_record(box.place, record)
            box.write("pcbx/route/run.py", BASE.replace(b"two", b"TWO"))
            one = auto.stands(box.place, record, blobs=lambda *_: [])
            self.assertFalse(one["ok"])
            self.assertIn("no longer merges onto the tree: pcbx/route/run.py (1 conflict", one["why"])

    def test_the_base_is_found_nowhere_or_in_the_trees_history_with_its_line_ends(self):
        with Box() as box:
            crlf = BASE.replace(b"\n", b"\r\n")
            box.write("pcbx/route/run.py", crlf)
            record = box.candidate("B-1", {"pcbx/route/run.py": crlf.replace(b"five", b"FIVE")})
            box.write("pcbx/route/run.py", crlf.replace(b"two", b"TWO"))
            self.assertIn("found nowhere", auto.stands(box.place, record, blobs=lambda *_: [])["why"])
            as_git_keeps_it = lambda *_: [BASE, BASE.replace(b"\n", b"\r\n")]      # the blob has LF, the tree CRLF
            one = auto.stands(box.place, record, blobs=as_git_keeps_it)
            self.assertTrue(one["ok"])
            self.assertEqual(one["files"]["pcbx/route/run.py"]["final"], crlf.replace(b"two", b"TWO").replace(b"five", b"FIVE"))

    def test_the_bytes_are_in_the_tree_already_and_a_new_file_that_came_otherwise(self):
        with Box() as box:
            record = box.candidate("B-1", {"pcbx/route/run.py": BASE + b"# c\n", "pcbx/route/new.py": b"new\n"})
            box.write("pcbx/route/run.py", BASE + b"# c\n")
            box.write("pcbx/route/new.py", b"new\n")
            one = auto.stands(box.place, record)
            self.assertTrue(one["ok"])
            self.assertEqual({entry["how"] for entry in one["files"].values()}, {"in the tree already"})
            box.write("pcbx/route/new.py", b"somebody else's\n")
            self.assertIn("came new into the tree with other bytes", auto.stands(box.place, record)["why"])

    def test_built_on_a_record_that_has_moved_the_merge_goes_over_that_records_bytes(self):
        with Box() as box:
            parent_bytes = BASE.replace(b"two", b"TWO")                       # the parent changes a line ...
            child_bytes = parent_bytes.replace(b"TWO", b"TWO and more")       # ... and the child changes THAT line again
            parent = box.candidate("B-1", {"pcbx/route/run.py": parent_bytes})
            child = box.candidate("B-2", {"pcbx/route/run.py": child_bytes}, built_on="B-1")
            auto.save_record(box.place, child)
            box.write("pcbx/route/run.py", parent_bytes.replace(b"five", b"FIVE"))   # the parent moved, another record after it
            nothing = lambda *_: []
            self.assertIn("no longer merges onto the tree", auto.stands(box.place, child, blobs=nothing)["why"])
            waiting = auto.stands(box.place, child, blobs=nothing, parent=parent)     # the parent stands `done`: not in the tree
            self.assertFalse(waiting["ok"])
            self.assertEqual(waiting["built_on"], "B-1")
            one = auto.stands(box.place, child, blobs=nothing, parent=dict(parent, status="complete"))
            self.assertTrue(one["ok"])
            entry = one["files"]["pcbx/route/run.py"]
            self.assertEqual(entry["final"], b"one\nTWO and more\nthree\nfour\nFIVE\n")
            self.assertEqual(entry["how"], "merged onto the tree over B-1's bytes")
            self.assertEqual(one["merged_onto_tree"], {"pcbx/route/run.py": sha(b"one\nTWO and more\nthree\nfour\nFIVE\n")})

    def test_the_bytes_of_the_record_it_was_built_on_are_found_where_its_source_has_moved_on(self):
        with Box() as box:
            parent = box.candidate("B-1", {"pcbx/route/run.py": BASE.replace(b"two", b"TWO")})
            auto.save_record(box.place, parent)                       # at first sight: the candidate's bytes are kept
            self.assertEqual(auto.lineage_bytes(box.place, parent, "pcbx/route/run.py"), BASE.replace(b"two", b"TWO"))
            box.write("pcbx/route/run.py", b"the builder went on\n", under=Path(parent["source"]))
            self.assertEqual(auto.lineage_bytes(box.place, parent, "pcbx/route/run.py", blobs=lambda *_: []),
                             BASE.replace(b"two", b"TWO"))
            self.assertIsNone(auto.lineage_bytes(box.place, parent, "pcbx/route/other.py", blobs=lambda *_: []))
            self.assertIsNone(auto.lineage_bytes(box.place, None, "pcbx/route/run.py"))

    def test_a_record_that_is_stamped_and_waits_for_its_move_is_laid_like_one_said_done(self):
        """12-09 22:54: B-415 stood `verified` (stamped, not yet moved) and was left out - and B-416, built on it, with it."""
        with Box() as box:
            record = box.candidate("B-1", {"pcbx/route/run.py": BASE + b"# c\n"}, status="verified")
            one = auto.stands(box.place, record)
            self.assertTrue(one["ok"], one["why"])
            self.assertEqual(one["files"]["pcbx/route/run.py"]["how"], "as recorded")
            for status in ("complete", "failed", "claimed"):
                again = auto.stands(box.place, dict(record, status=status))
                self.assertFalse(again["ok"])
                self.assertIn(f"its status is `{status}`", again["why"])

    def test_the_lineage_goes_up_the_line_to_the_nearest_record_that_has_moved(self):
        """12-09 22:56: B-418 (on B-416, on B-415, on B-414) carries B-414's meander.py - two records up; and B-416
        while B-415 stood `verified`: the merge goes over the bytes of the nearest record of the line that HAS MOVED
        and names the file; a record of the line that has not moved is carried by the child's own bytes."""
        with Box() as box:
            first_bytes = BASE.replace(b"two", b"TWO")                          # the record two up changes a line ...
            middle_bytes = first_bytes.replace(b"three", b"THREE")              # ... the one between another line (not one
            #                                                                     beside the tree's later change: git's merge
            #                                                                     takes neighbouring lines for a conflict) ...
            child_bytes = middle_bytes.replace(b"TWO", b"TWO and more")         # ... and the child the first one's AGAIN
            box.candidate("B-1", {"pcbx/route/run.py": first_bytes})
            middle = box.candidate("B-2", {"pcbx/route/run.py": middle_bytes}, built_on="B-1", status="verified")
            child = box.candidate("B-3", {"pcbx/route/run.py": child_bytes}, built_on="B-2")
            auto.save_record(box.place, child)
            box.write("pcbx/route/run.py", first_bytes.replace(b"five", b"FIVE"))   # B-1 moved, another record after it
            nothing = lambda *_: []
            # while B-1 itself has not moved nothing of the line is in the tree: the child's own base is the base
            self.assertIn("no longer merges onto the tree", auto.stands(box.place, child, blobs=nothing, parent=middle)["why"])
            box.records["B-1"]["status"] = "complete"
            one = auto.stands(box.place, child, blobs=nothing, parent=middle)
            self.assertTrue(one["ok"], one["why"])
            entry = one["files"]["pcbx/route/run.py"]
            self.assertEqual(entry["final"], b"one\nTWO and more\nTHREE\nfour\nFIVE\n")     # B-2's line is carried
            self.assertEqual(entry["how"], "merged onto the tree over B-1's bytes")
            self.assertEqual(one["built_on"], "B-2")
            self.assertEqual(auto.moved_ancestor_bytes(box.place, middle, "pcbx/route/run.py", nothing), (first_bytes, "B-1"))
            self.assertEqual(auto.moved_ancestor_bytes(box.place, middle, "pcbx/route/other.py", nothing), (None, ""))
            self.assertEqual(auto.moved_ancestor_bytes(box.place, None, "pcbx/route/run.py", nothing), (None, ""))
            # a line that names itself again ends (no endless walk)
            box.records["B-1"]["status"], box.records["B-1"]["built_on"] = "done", "B-2"
            self.assertEqual(auto.moved_ancestor_bytes(box.place, middle, "pcbx/route/run.py", nothing), (None, ""))

    def test_none_named_is_what_the_text_says_and_a_stamped_record_can_be_named(self):
        """12-09: gather(place, None) raised (its text says `None named`); a `verified` record named by hand was left out."""
        with Box() as box:
            box.candidate("B-1", {"pcbx/route/run.py": BASE + b"# c\n"})
            engine = lambda folder: {"engine": {"pcbx/route/run.py": "x"}}
            by_itself = auto.gather(box.place, None, save=False, parts=engine)
            self.assertEqual([one["task"] for one in by_itself["stood"]], ["B-1"])
            self.assertEqual(by_itself["left_out"], {})
            self.assertEqual([one["task"] for one in auto.gather(box.place, [], save=False, parts=engine)["stood"]], ["B-1"])
            box.records["B-1"]["status"] = "verified"
            named = auto.gather(box.place, ["B-1"], save=False, parts=engine)
            self.assertEqual([one["task"] for one in named["stood"]], ["B-1"])
            self.assertEqual(auto.gather(box.place, None, save=False, parts=engine)["stood"], [])    # by itself: what waits `done`
            box.records["B-1"]["status"] = "claimed"
            self.assertIn("not `done`", auto.gather(box.place, ["B-1"], save=False, parts=engine)["left_out"]["B-1"]["why"])


class OneCopyForSeveral(unittest.TestCase):
    def test_a_shared_file_is_merged_three_ways_and_a_real_conflict_leaves_the_later_one_out_whole(self):
        with Box() as box:
            stood = [auto.stands(box.place, box.candidate("B-1", {"pcbx/route/run.py": BASE.replace(b"two", b"TWO")})),
                     auto.stands(box.place, box.candidate("B-2", {"pcbx/route/run.py": BASE.replace(b"five", b"FIVE"),
                                                                  "pcbx/route/two.py": b"its own\n"})),
                     auto.stands(box.place, box.candidate("B-3", {"pcbx/route/run.py": BASE.replace(b"two", b"2"),
                                                                  "pcbx/route/three.py": b"its own\n"}))]
            plan = auto.together(box.place, stood)
            self.assertEqual(plan["laid"], ["B-1", "B-2"])
            self.assertEqual(plan["files"]["pcbx/route/run.py"]["bytes"], b"one\nTWO\nthree\nfour\nFIVE\n")
            self.assertEqual(plan["files"]["pcbx/route/run.py"]["tasks"], ["B-1", "B-2"])
            self.assertNotIn("pcbx/route/three.py", plan["files"])      # nothing of the one left out is in the plan
            self.assertEqual(plan["conflicts"][0]["task"], "B-3")
            self.assertEqual(plan["conflicts"][0]["with"], ["B-1", "B-2"])
            self.assertIn("a real conflict on pcbx/route/run.py", plan["left_out"]["B-3"])

    def test_a_file_new_in_two_records(self):
        with Box() as box:
            first = auto.stands(box.place, box.candidate("B-1", {"pcbx/fanout/first.py": b"a\nb\n"}))
            carries = auto.stands(box.place, box.candidate("B-2", {"pcbx/fanout/first.py": b"a\nb\nc\n"}))
            differs = auto.stands(box.place, box.candidate("B-3", {"pcbx/fanout/first.py": b"a\nx\n"}))
            plan = auto.together(box.place, [first, carries, differs])
            self.assertEqual(plan["laid"], ["B-1", "B-2"])
            self.assertEqual(plan["files"]["pcbx/fanout/first.py"]["bytes"], b"a\nb\nc\n")
            self.assertIn("new in both records", plan["left_out"]["B-3"])

    def test_a_record_built_on_another_is_laid_over_that_records_bytes(self):
        with Box() as box:
            parent_bytes = BASE.replace(b"two", b"TWO")
            child_bytes = parent_bytes.replace(b"TWO", b"TWO and more")       # the child changes its parent's line
            parent = auto.stands(box.place, box.candidate("B-1", {"pcbx/route/run.py": parent_bytes}))
            other = auto.stands(box.place, box.candidate("B-2", {"pcbx/route/run.py": BASE.replace(b"five", b"FIVE")}))
            child = auto.stands(box.place, box.candidate("B-3", {"pcbx/route/run.py": child_bytes}))
            self.assertEqual(auto.together(box.place, [parent, child])["laid"], ["B-1"])     # no lineage said: a conflict
            child["built_on"] = "B-1"
            plan = auto.together(box.place, [parent, child])
            self.assertEqual(plan["laid"], ["B-1", "B-3"])
            self.assertEqual(plan["files"]["pcbx/route/run.py"]["bytes"], child_bytes)       # only its parent lay there
            self.assertIn("built on B-1", plan["files"]["pcbx/route/run.py"]["how"])
            self.assertEqual(plan["carries"], {})
            plan = auto.together(box.place, [parent, other, child])     # a third candidate between them keeps its lines
            self.assertEqual(plan["laid"], ["B-1", "B-2", "B-3"])
            self.assertEqual(plan["files"]["pcbx/route/run.py"]["bytes"], b"one\nTWO and more\nthree\nfour\nFIVE\n")
            self.assertEqual(plan["files"]["pcbx/route/run.py"]["tasks"], ["B-1", "B-2", "B-3"])
            self.assertEqual(auto.together(box.place, [child, parent])["laid"], ["B-1", "B-3"])      # the parent first
            alone = auto.together(box.place, [child])                   # its parent is not laid: the child carries it
            self.assertEqual(alone["carries"], {"B-3": "B-1"})
            self.assertEqual(alone["files"]["pcbx/route/run.py"]["bytes"], child_bytes)

    def test_the_planned_bytes_are_what_lies_in_the_copy(self):
        with Box() as box:
            one = auto.stands(box.place, box.candidate("B-1", {"pcbx/route/run.py": BASE + b"# c\n"},
                                                       deletes=["pcbx/tests/test_other.py"]))
            copy = auto.lay_copy(box.place, "auto_x_all", auto.together(box.place, [one])["files"])
            self.assertEqual(auto.read_bytes(Path(copy["root"]) / "pcbx/route/run.py"), BASE + b"# c\n")
            self.assertFalse((Path(copy["root"]) / "pcbx/tests/test_other.py").exists())
            self.assertTrue(all(line["agree"] for line in copy["files"]))
            self.assertEqual(copy["tree_key"], auto.copy_key(box.root))          # the key BEFORE the laying is the tree's
            self.assertNotEqual(copy["key"], copy["tree_key"])


class ThePcAlone(unittest.TestCase):
    def test_a_run_is_alone_when_its_start_and_its_end_lie_in_one_window(self):
        with Box() as box:
            box.window("02:00", "06:00", "the night")
            box.window("09:00", "", "a window that is still on")
            windows = auto.alone_windows(box.place)
            day = box.at.strftime("%Y-%m-%d")
            inside = lambda first, last: auto.window_of(windows, f"{day}T{first}:00+05:30", f"{day}T{last}:00+05:30")
            self.assertEqual(inside("02:10", "05:00"), "the night")
            self.assertIsNone(inside("05:00", "06:30"))                 # it ended after the window
            self.assertIsNone(inside("07:00", "07:30"))
            self.assertEqual(inside("09:30", "11:00"), "a window that is still on")

    def test_the_boards_of_the_runs_alone_by_tree_and_switches(self):
        with Box() as box:
            box.window("02:00", "06:00", "the night")
            day = box.at.strftime("%Y-%m-%d")
            box.write_run("m1", box.root, ROWS, started=f"{day}T02:10:00+05:30", finished=f"{day}T05:00:00+05:30", jobs=4)
            box.write_run("by_day", box.root, ROWS)
            box.write_run("m1_on", box.root, ROWS, tries=["V2-X"], started=f"{day}T05:10:00+05:30", finished=f"{day}T05:30:00+05:30")
            runs = auto.alone_runs(box.place)
            self.assertEqual(sorted(runs), ["m1", "m1_on"])
            key = auto.copy_key(box.root)
            self.assertEqual(runs["m1"]["key"], key)
            reference = auto.reference_boards(runs, key)
            self.assertEqual(reference["a.route"], {sha(Box.board(box.root, "a.route", [])): ["m1"]})
            self.assertEqual(auto.reference_boards(runs, dict(key, **{"try": ["V2-X"]}))["a.route"],
                             {sha(Box.board(box.root, "a.route", ["V2-X"])): ["m1_on"]})
            self.assertEqual(auto.alone_runs(box.place), runs)          # read once, kept


class TheClock(unittest.TestCase):
    def test_a_row_ends_by_itself_by_its_own_log_and_by_the_list(self):
        with Box() as box:
            box.clock_words = {"a.route": "second router: not asked - 40 s of the time limit are left"}
            box.write_run("r", box.root, ROWS)
            auto.write_json(box.place.auto / "load_rows.json", {"clock_rows": [{"row": "b.route", "why": "differs"}]})
            listed = auto.listed_clock_rows(box.place)
            read = {row: auto.ends_by_itself(auto.read_row(box.place.runs / "r" / row), listed) for row in ROWS}
            self.assertFalse(read["a.route"]["ends_by_itself"])
            self.assertEqual(read["a.route"]["own_log"], ["second_router_for_time x1"])
            self.assertFalse(read["b.route"]["ends_by_itself"])           # its log is clean - the list holds it
            self.assertEqual(read["b.route"]["listed"], "K-032's list")
            self.assertTrue(read["a.place"]["ends_by_itself"])


class TheLadder(unittest.TestCase):
    FLOOR = dict(FLOOR_NUMBERS, result=True, why=None, band={"routed_pct": 0.5, "score": 1.0, "measured": True})

    def step(self, alone=False, board="x", reference=None, floor_row="the floor", **changed):
        judged = None if changed.pop("not_judged", False) else dict(self.FLOOR, **changed)
        return auto.ladder("a.route", board, reference, self.FLOOR if floor_row == "the floor" else floor_row, judged, alone)["step"]

    def test_every_step(self):
        self.assertEqual(self.step(board="abc", reference={"abc": ["m1"]}, not_judged=True), "same")
        self.assertEqual(self.step(), "at floor")
        self.assertEqual(self.step(routed_pct=90.4), "at floor")              # inside the row's band
        self.assertEqual(self.step(routed_pct=91.0), "above")
        self.assertEqual(self.step(drc_errors=1), "repeat alone")
        self.assertEqual(self.step(drc_errors=1, alone=True), "BELOW FLOOR")
        self.assertEqual(self.step(drc_errors=1, routed_pct=99.0, alone=True), "BELOW FLOOR")   # a gain buys nothing back
        self.assertEqual(self.step(board="abc", reference={"other": ["m1"]}, not_judged=True), "not compared")
        self.assertEqual(self.step(floor_row=None), "not compared")

    def test_a_scorer_that_is_not_proven_equal_says_nothing(self):
        read = auto.ladder("a.route", "x", None, self.FLOOR, dict(self.FLOOR), alone=True, scorer_proven=False)
        self.assertEqual(read["step"], "not compared")

    def test_step_one_b_the_same_board_with_its_ids_apart(self):
        first = (b'(segment (start 1 2) (end 3 4)\n\t(uuid "11111111-2222-3333-4444-555555555555")\n)\n'
                 b'(via (at 1 2) (tstamp aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee))\n')
        second = first.replace(b"11111111", b"99999999").replace(b"aaaaaaaa", b"ffffffff")
        self.assertNotEqual(sha(first), sha(second))
        self.assertEqual(auto.ids_apart(first), auto.ids_apart(second))           # other ids, nothing else
        self.assertNotEqual(auto.ids_apart(first), auto.ids_apart(first.replace(b"(start 1 2)", b"(start 1 2.5)")))
        named = first + b'(group (members "11111111-2222-3333-4444-555555555555"))\n'     # an id that is NAMED stays
        self.assertNotEqual(auto.ids_apart(named), auto.ids_apart(named.replace(b"11111111", b"99999999")))
        self.assertIsNone(auto.ids_apart(None))
        read = auto.ladder("a.route", "abc", {"other": ["m1"]}, self.FLOOR, None, False, apart="k", reference_apart={"k": ["m1"]})
        self.assertEqual(read["step"], "same with ids apart")
        self.assertIn("m1", read["why"])
        self.assertIn("same with ids apart", auto.STANDS)
        judged = auto.ladder("a.route", "abc", {"other": ["m1"]}, self.FLOOR, dict(self.FLOOR), False, apart="k",
                             reference_apart={"z": ["m1"]})              # more than ids: the judge is asked
        self.assertEqual(judged["step"], "at floor")


class PartOneAndPartTwo(unittest.TestCase):
    ROW = {"row": "a.route", "step": "at floor", "why": "", "board_sha256": "x", "run": "off",
           "clock": {"ends_by_itself": True, "own_log": [], "no_log": False, "listed": ""}}

    def test_is_a_quick_board_the_trees(self):
        row = dict(self.ROW)
        self.assertEqual(auto.off_bytes(dict(row, step="same"), None)[0], "same")
        self.assertEqual(auto.off_bytes(row, None)[0], "waits")
        self.assertEqual(auto.off_bytes(row, dict(row, run="tree"))[0], "the tree's beside it")
        self.assertEqual(auto.off_bytes(row, dict(row, run="tree", board_sha256="y"))[0], "differs")
        clocked = dict(row, clock={"ends_by_itself": False, "own_log": ["ended at its limit"], "no_log": False, "listed": ""})
        self.assertEqual(auto.off_bytes(clocked, dict(row, run="tree", board_sha256="y"))[0], "waits")
        # step one-b: the same board with other ids is the same board
        self.assertEqual(auto.off_bytes(dict(row, step="same with ids apart"), None)[0], "same")
        ids = dict(row, board_ids_apart="k")
        read = auto.off_bytes(ids, dict(row, run="tree", board_sha256="y", board_ids_apart="k"))
        self.assertEqual(read[0], "the tree's beside it")
        self.assertIn("but for its ids", read[1])
        self.assertEqual(auto.off_bytes(ids, dict(row, run="tree", board_sha256="y", board_ids_apart="z"))[0], "differs")

    def test_part_one(self):
        green = {"modules": {"t": {"exit": 0, "failed": 0, "errors": 0, "run": 3}}}
        red = {"modules": {"t": {"exit": 1, "failed": 1, "errors": 0, "run": 3}}}
        rows = lambda *kinds: [dict(self.ROW, row=f"r{index}", bytes=kind) for index, kind in enumerate(kinds)]
        self.assertEqual(auto.part_one("rows", [green], rows("same", "the tree's beside it"), False)[0], True)
        self.assertEqual(auto.part_one("rows", [green], rows("same", "differs"), False)[0], False)
        self.assertEqual(auto.part_one("rows", [green], rows("same", "differs"), False, has_switch=False)[0], "waits whole for its rows")
        self.assertEqual(auto.part_one("rows", [green], rows("same", "same"), False, has_switch=False)[0], True)
        self.assertEqual(auto.part_one("rows", [red], rows("same"), True)[0], False)
        self.assertTrue(str(auto.part_one("rows", [red], rows("same"), False)[0]).startswith("waits for the tests run alone"))
        self.assertEqual(auto.part_one("rows", [green], rows("same", "waits"), False)[0], "waits for the rows r1 run with the PC alone")
        self.assertEqual(auto.part_one("tests", [], [], False), (True, "no test file changed or named; none of its files is "
                                                                       "in a part that can change a board"))

    def test_part_two(self):
        rows = lambda *steps: [dict(self.ROW, row=f"r{index}", step=step) for index, step in enumerate(steps)]
        self.assertEqual(auto.part_two(rows("same", "at floor", "above")), (True, "above the floor: r2"))
        self.assertIs(auto.part_two(rows("same with ids apart", "at floor"))[0], True)
        self.assertEqual(auto.part_two(rows("same", "repeat alone"))[0], "waits for r1")
        self.assertEqual(auto.part_two(rows("repeat alone", "BELOW FLOOR"))[0], False)
        self.assertEqual(auto.part_two([])[0], "waits for its rows")


class TheSteps(unittest.TestCase):
    def test_one_run_is_one_command_of_the_runner(self):
        with Box() as box:
            command = auto.bench_command(box.place, "auto_x_on", box.root, "QUICK", ["V2-B", "V2-A"], 2, "B-1", "a label")
            self.assertEqual(command[2:], ["run", "--label", "a label", "--run-id", "auto_x_on", "--set", "QUICK", "--jobs", "2",
                                           "--engine", str(box.root), "--task", "B-1", "--no-rebaseline", "--try", "V2-A,V2-B"])
            rows = auto.bench_command(box.place, "auto_x_off", box.root, ["a.route", "b.place"], [], 2, "B-1", "l")
            self.assertEqual(rows[rows.index("--rows") + 1], "a.route,b.place")
            self.assertNotIn("--try", rows)

    def test_the_end_of_a_job_is_read_from_its_own_log(self):
        with Box() as box:
            log = box.root / "log.txt"
            log.write_text("=== START CHECKER-2_x_1 2026 | python ===\nPROGRESS 3/17 rows\n", encoding="utf-8")
            job = {"job": "CHECKER-2_x_1", "log": str(log)}
            auto.write_json(box.root / "swarm" / "JOBS.json", {"jobs": {"CHECKER-2_x_1": {"owner": "CHECKER-2", "name": "x"},
                                                                         "BUILDER-A_t_1": {"owner": "BUILDER-A", "name": "t", "task": "A-1"}}})
            self.assertIsNone(auto.job_end(box.place, job))
            self.assertEqual(auto.last_progress(str(log)), "3/17 rows")
            self.assertEqual(auto.jobs_beside(box.place, "CHECKER-2_x_1"), ["BUILDER-A:t (A-1)"])
            with open(log, "a", encoding="utf-8") as handle:
                handle.write("=== END CHECKER-2_x_1 2026-12-09T10:00:00+05:30 | exit 0 | 612.5 s | ended by itself ===\n")
            self.assertEqual(auto.job_end(box.place, job), {"exit": 0, "seconds": 612.5, "why": "ended by itself"})

    def test_a_refusal_for_now_is_waited_out_and_the_job_is_started_then(self):
        with Box() as box:
            refused = []
            plain = box.ask

            def ask(*words):
                if words[0] == "job" and len(refused) < 2:
                    refused.append(1)
                    return 1, "a quiet slot is announced for 12:00 (the PC alone): no new job starts"
                return plain(*words)

            box.place._ask = ask
            done = auto.run_job(box.place, "a-step", ["python", "run_tests.py", "--only", "x", "--results", str(box.root / "r.jsonl")],
                                "B-1", 5.0, box.say, sleep=lambda _seconds: None)
            self.assertEqual((len(refused), done["exit"], len(box.jobs_started)), (2, 0, 1))
            self.assertIn("a-step waits", box.lines[0])
            with self.assertRaises(auto.Problem) as caught:
                box.place._ask = lambda *words: (1, "a job's name is letters, digits, _ . - (60 at most)")
                auto.run_job(box.place, "a step", ["python"], "B-1", 5.0, box.say, sleep=lambda _seconds: None)
            self.assertNotIsInstance(caught.exception, auto.Busy)

    def test_the_speed_probe_goes_round_a_step_and_the_jobs_beside_it_are_still_named(self):
        with Box() as box:                                              # (the set of jobs beside a step once hid the
            auto.write_json(box.root / "swarm" / "JOBS.json", {"jobs": {  # module's `beside`: a TypeError at the probe)
                "BUILDER-A_t_1": {"owner": "BUILDER-A", "name": "t", "task": "A-1"}}})
            asked = []

            class Probe:
                @staticmethod
                def around(run_id, body, say=print, parallel=4, record_to=None):
                    asked.append((run_id, parallel))
                    done = body()
                    auto.write_json(record_to, {"run": run_id, "parallel": parallel, "before": {"unit_s_median": 1.5}})
                    return done

            real = auto.beside
            auto.beside = lambda name: Probe if name == "speed_probe" else real(name)
            try:
                done = auto.run_job(box.place, "a-step", ["python", "run_tests.py", "--only", "x", "--results", str(box.root / "r.jsonl")],
                                    "B-1", 5.0, box.say, probe_parallel=2, probe_name="auto_x_off", sleep=lambda _seconds: None)
            finally:
                auto.beside = real
            self.assertEqual(asked, [("auto_x_off", 2)])
            self.assertEqual((done["exit"], done["beside"], done["speed"]["before"]["unit_s_median"]),
                             (0, ["BUILDER-A:t (A-1)"], 1.5))
            told = auto.read_json(box.place.auto / "beat_CHECKER-2.json")            # the program's own beat
            self.assertEqual((told["doing"], told["name"], told["exit"]), ("between steps", "a-step", 0))

    def test_no_step_starts_under_stop_and_a_timed_run_is_waited_out(self):
        with Box() as box:
            (box.root / "swarm" / "STOP.txt").write_text("the PC goes down", encoding="utf-8")
            with self.assertRaises(auto.Stopped):
                auto.wait_until_free(box.place, False, box.say, sleep=lambda _s: None)
            (box.root / "swarm" / "STOP.txt").unlink()
            auto.write_json(box.root / "swarm" / "RUNNING.json", {"label": "a window", "by": "CHECKER"})
            waited = []

            def sleep(_seconds):
                waited.append(1)
                (box.root / "swarm" / "RUNNING.json").unlink()            # the window ends while the program waits

            auto.wait_until_free(box.place, False, box.say, sleep=sleep)
            self.assertEqual(len(waited), 1)
            self.assertIn("a timed run has the PC alone", box.lines[0])


class TheTimeAStepMayTake(unittest.TestCase):
    def test_the_trees_own_time_alone_and_the_limit_where_it_has_none(self):
        manifest = {"a.route": {"time_limit_s": 3600}, "b.place": {"time_limit_s": 600}, "c.place": {"time_limit_s": 7200}}
        self.assertEqual(auto.expect_minutes(["a.route", "b.place"], manifest, 2), 35.0)      # the limits: 4200 s / 2
        seconds = {"a.route": 300.0, "b.place": 590.0}
        # a.route 300 s alone -> 660 s beside other work; b.place 590 s -> its limit of 600 s: 1260 s / 2 = 10.5 min
        self.assertEqual(auto.expect_minutes(["a.route", "b.place"], manifest, 2, seconds=seconds), 15.0)
        self.assertEqual(auto.expect_minutes(["a.route", "c.place"], manifest, 1, seconds=seconds), 131.0)   # 660 s + 7200 s
        self.assertEqual(auto.expect_minutes("QUICK", manifest, 1, {"QUICK": ["a.route", "c.place"]}, seconds), 131.0)

    def test_the_trees_time_is_read_from_its_latest_run_alone_and_never_from_the_floors(self):
        with Box() as box:
            box.window("02:00", "06:00", "the night")
            day = box.at.strftime("%Y-%m-%d")
            took = lambda run, row, seconds: auto.write_json(box.place.runs / run / row / "row.json", dict(
                auto.read_json(box.place.runs / run / row / "row.json"), seconds=seconds))
            box.write_run("m1", box.root, ROWS, started=f"{day}T02:10:00+05:30", finished=f"{day}T03:00:00+05:30", jobs=4)
            box.write_run("m2", box.root, ["a.route"], started=f"{day}T03:10:00+05:30", finished=f"{day}T03:30:00+05:30", jobs=4)
            box.write_run("floor_a", box.root, ROWS, started=f"{day}T04:00:00+05:30", finished=f"{day}T05:00:00+05:30", jobs=4)
            box.write_run("by_day", box.root, ROWS)
            took("m2", "a.route", 3180.0)
            took("floor_a", "a.route", 7.0)                             # the floor's engine: seven seconds say nothing
            took("by_day", "b.place", 999.0)                            # beside other work: not the time alone
            read = auto.tree_seconds(box.place, auto.alone_runs(box.place), auto.read_json(box.place.floor_file))
            self.assertEqual(read, {"a.route": 3180.0, "a.place": 10.0, "b.route": 10.0, "b.place": 10.0})


class APlantedPass(unittest.TestCase):
    """Whole passes on the planted benchmark: what the card asks to be proven with planted cases, as tests."""

    @staticmethod
    def night(box: Box) -> None:
        """M1: the tree as it stands, run on every row with the PC alone."""
        box.window("02:00", "06:00", "the night")
        day = box.at.strftime("%Y-%m-%d")
        box.write_run("m1", box.root, ROWS, started=f"{day}T02:10:00+05:30", finished=f"{day}T05:00:00+05:30", jobs=4)

    @staticmethod
    def go(box: Box, *tasks, rows=(), timed=False, plan_only=False) -> int:
        return auto.run_pass(box.place, list(tasks), list(rows), plan_only, 2, timed, box.say, sleep=lambda _seconds: None)

    @staticmethod
    def result(box: Box, task: str) -> dict:
        return auto.read_json(box.place.auto / task / "result.json")

    def test_a_candidate_that_changes_nothing_reads_same_on_every_quick_row(self):
        with Box() as box:
            self.night(box)
            box.candidate("B-1", {"pcbx/route/run.py": BASE + b"# a comment more\n", "pcbx/tests/test_route_run.py": b"# more\n"},
                          switch="V2-X", text="what it does, in a sentence.\nROWS: b.route\nTESTS: pcbx/tests/test_other.py")
            self.assertEqual(self.go(box, "B-1"), 0)
            result = self.result(box, "B-1")
            self.assertEqual([row["step"] for row in result["rows"]["off"]], ["same", "same"])
            self.assertEqual([row["row"] for row in result["rows"]["off"]], QUICK)
            self.assertEqual([row["bytes"] for row in result["rows"]["off"]], ["same", "same"])
            self.assertEqual([row["step"] for row in result["rows"]["on"]], ["at floor", "at floor"])
            self.assertEqual([(row["row"], row["step"]) for row in result["rows"]["own"]], [("b.route", "at floor")])
            self.assertIs(result["part1"], True)
            self.assertIs(result["part2"], True)
            self.assertEqual(result["tree"], auto.copy_key(box.root))
            self.assertEqual(result["commit"], "abc1234")
            self.assertEqual(sorted(result["tests"][0]["modules"]), ["pcbx/tests/test_other.py", "pcbx/tests/test_route_run.py"])
            names = [job["name"] for job in box.jobs_started]
            self.assertEqual(len([name for name in names if name.endswith("_off")]), 1)
            self.assertFalse([name for name in names if name.endswith("_tree")])       # the boards were M1's: no tree run
            self.assertFalse([name for name in names if name.endswith("_off.rejudge")])  # and nothing of them was judged
            self.assertTrue(all("PCBX_TRY" not in " ".join(job["command"]) for job in box.jobs_started))    # never in a command:
            self.assertEqual([job["env"] for job in box.jobs_started if job["command"][1] == "run_tests.py"],   # its tests get the
                             [{}, {"PCBX_TRY": "V2-X"}])                                                    # switch by the job's
            self.assertEqual([step["try"] for step in result["tests"]], [[], ["V2-X"]])                     # environment, the 2nd way
            self.assertEqual([to for to, _line in box.sent], ["CHECKER-2"])
            self.assertIn("AUTO B-1", box.sent[0][1])
            self.assertFalse([path for path in (box.root / "work" / "CHECKER-2").glob("auto_*")])   # its copies are gone
            self.assertFalse((box.place.auto / "alone.json").exists())

    def test_a_candidate_that_lowers_a_quick_row_is_repeat_alone_and_alone_below_floor(self):
        with Box() as box:
            self.night(box)
            box.candidate("B-2", {"pcbx/route/run.py": BASE + b"ON V2-X: lower a.route\n"}, switch="V2-X")
            self.assertEqual(self.go(box, "B-2"), 0)
            result = self.result(box, "B-2")
            self.assertEqual({row["row"]: row["step"] for row in result["rows"]["on"]}, {"a.route": "repeat alone", "b.place": "at floor"})
            self.assertEqual(result["part2"], "waits for a.route")
            self.assertIs(result["part1"], True)                        # with its switch off every quick board is M1's
            waiting = auto.read_json(box.place.auto / "alone.json")
            self.assertEqual([(entry["task"], entry["what"], entry["row"]) for entry in waiting["rows"]], [("B-2", "on", "a.route")])
            # ... and with the PC alone: a window this role holds, later that day
            box.later("11:00")
            box.window("11:00", "", "a quiet slot")
            auto.write_json(box.root / "swarm" / "RUNNING.json", {"label": "a quiet slot", "by": "CHECKER-2"})
            before = len(box.jobs_started)
            self.assertEqual(self.go(box, "B-2", timed=True), 0)
            result = self.result(box, "B-2")
            self.assertEqual({row["row"]: row["step"] for row in result["rows"]["on"]}, {"a.route": "BELOW FLOOR", "b.place": "at floor"})
            self.assertEqual({row["alone"] for row in result["rows"]["on"]}, {"a quiet slot"})
            self.assertIs(result["part2"], False)
            self.assertIn("a.route", result["part2_why"])
            self.assertEqual(len(box.jobs_started) - before, 3)          # off, on, and the judgement of on - all anew
            self.assertTrue(all(job["timed"] for job in box.jobs_started[before:]))
            # ... and afterwards, beside other work again: the board is the one the PC alone gave - BELOW FLOOR by its bytes
            box.close("11:30", "a quiet slot")
            (box.root / "swarm" / "RUNNING.json").unlink()
            box.later("12:00")
            before = len(box.jobs_started)
            self.assertEqual(self.go(box, "B-2"), 0)
            self.assertEqual(len(box.jobs_started), before)              # the pass of the morning: its runs are there
            result = self.result(box, "B-2")
            lowered = next(row for row in result["rows"]["on"] if row["row"] == "a.route")
            self.assertEqual((lowered["step"], lowered["alone"]), ("BELOW FLOOR", ""))
            self.assertEqual(len(lowered["alone_by_bytes"]), 1)
            self.assertIs(result["part2"], False)

    def test_with_a_switch_on_the_same_bytes_as_an_earlier_run_alone_are_no_pass_by_themselves(self):
        with Box() as box:
            self.night(box)
            box.candidate("B-2", {"pcbx/route/run.py": BASE + b"ON V2-X: lower a.route\n"}, switch="V2-X")
            box.later("11:00")
            box.window("11:00", "", "a quiet slot")
            auto.write_json(box.root / "swarm" / "RUNNING.json", {"label": "a quiet slot", "by": "CHECKER-2"})
            self.assertEqual(self.go(box, "B-2", timed=True), 0)         # its first pass is one with the PC alone
            box.close("11:30", "a quiet slot")
            (box.root / "swarm" / "RUNNING.json").unlink()
            box.later("12:00")
            self.assertEqual(self.go(box, "B-2"), 0)                     # then beside other work: the same boards
            result = self.result(box, "B-2")
            self.assertEqual({row["row"]: row["step"] for row in result["rows"]["on"]}, {"a.route": "BELOW FLOOR", "b.place": "at floor"})
            self.assertEqual({row["row"]: row["step"] for row in result["rows"]["off"]}, {"a.route": "same", "b.place": "same"})

    def test_a_candidate_whose_file_changed_after_done_is_left_out_and_said_once(self):
        with Box() as box:
            record = box.candidate("B-3", {"pcbx/route/run.py": BASE + b"# c\n"})
            box.write("pcbx/route/run.py", BASE + b"# c, mended after done\n", under=Path(record["source"]))
            self.assertEqual(self.go(box, "B-3"), 2)
            self.assertEqual(len(box.sent), 1)
            self.assertEqual(box.sent[0][0], "BUILDER-A")
            self.assertIn("B-3 is LEFT OUT", box.sent[0][1])
            self.assertIn("its source changed after `done`: pcbx/route/run.py", box.sent[0][1])
            self.assertEqual(self.go(box, "B-3"), 2)
            self.assertEqual(len(box.sent), 1)                          # said once
            self.assertFalse(box.jobs_started)
            self.assertIsNone(self.result(box, "B-3"))

    def test_two_candidates_with_a_real_conflict_are_said_to_both_builders(self):
        with Box() as box:
            self.night(box)
            box.candidate("B-4", {"pcbx/route/run.py": BASE.replace(b"two", b"TWO")}, builder="BUILDER-A")
            box.candidate("B-5", {"pcbx/route/run.py": BASE.replace(b"two", b"2")}, builder="BUILDER-B")
            self.assertEqual(self.go(box, "B-4", "B-5"), 0)
            told = [(to, line) for to, line in box.sent if "conflict" in line]
            self.assertEqual(sorted(to for to, _line in told), ["BUILDER-A", "BUILDER-B"])
            self.assertIn("B-5 and B-4: a real conflict on pcbx/route/run.py", told[0][1])
            self.assertIsNone(self.result(box, "B-5"))
            result = self.result(box, "B-4")
            self.assertIn("B-5", result["left_out"])
            self.assertEqual(result["laid_with"], [])
            self.assertEqual(result["part1"], "waits whole for its rows")     # no switch, and its boards are not the tree's
            self.assertIs(result["part2"], True)                         # ... which the ladder reads: at the floor

    def test_a_board_that_changes_with_the_switch_off_fails_part_one(self):
        with Box() as box:
            self.night(box)
            box.candidate("B-6", {"pcbx/route/run.py": BASE + b"a line of code more\n"}, switch="V2-X")
            self.assertEqual(self.go(box, "B-6"), 0)
            result = self.result(box, "B-6")
            self.assertEqual([row["bytes"] for row in result["rows"]["off"]], ["differs", "differs"])
            self.assertEqual([row["step"] for row in result["rows"]["off"]], ["at floor", "at floor"])
            self.assertIs(result["part1"], False)
            self.assertIn("a.route, b.place", result["part1_why"])
            self.assertTrue([job for job in box.jobs_started if job["name"].endswith("_tree")])

    def test_which_of_two_changes_the_board_is_found_candidate_by_candidate(self):
        with Box() as box:
            self.night(box)
            box.candidate("B-7", {"pcbx/route/run.py": BASE + b"a line of code more\n"}, switch="V2-X")
            box.candidate("B-8", {"pcbx/route/other.py": b"# nothing a board depends on\n"}, switch="V2-Y")
            self.assertEqual(self.go(box, "B-7", "B-8"), 0)
            self.assertIs(self.result(box, "B-7")["part1"], False)
            self.assertIs(self.result(box, "B-8")["part1"], True)
            self.assertEqual([row["bytes"] for row in self.result(box, "B-8")["rows"]["off"]], ["same", "same"])
            self.assertEqual(self.result(box, "B-8")["laid_with"], ["B-7"])

    def test_rows_named_for_one_candidate_are_run_for_that_one_alone(self):
        with Box() as box:
            self.night(box)
            box.candidate("B-50", {"pcbx/route/run.py": BASE + b"# a comment more\n"}, switch="V2-X")
            box.candidate("B-51", {"pcbx/route/other.py": b"# nothing a board depends on\n"}, switch="V2-Y")
            code = auto.run_pass(box.place, ["B-50", "B-51"], [], False, 2, False, box.say, sleep=lambda _seconds: None,
                                 rows_for={"B-50": ["b.route", "no_such.route"], "B-77": ["a.place"]})
            self.assertEqual(code, 0)
            self.assertEqual([(row["row"], row["step"]) for row in self.result(box, "B-50")["rows"]["own"]], [("b.route", "at floor")])
            self.assertEqual(self.result(box, "B-51")["rows"]["own"], [])         # the other candidate runs no row for it
            self.assertEqual(len([job["name"] for job in box.jobs_started if job["name"].endswith("_own")]), 1)
            self.assertTrue([line for line in box.lines if "B-77" in line and "not laid in this pass" in line])
            told = auto.read_json(next((box.place.auto / "passes").glob("*.json")))
            self.assertEqual((told["unknown_rows"], told["rows_of_no_candidate"]), (["no_such.route"], ["B-77"]))

    def test_without_a_run_alone_of_this_tree_the_tree_is_run_beside_it(self):
        with Box() as box:
            box.candidate("B-9", {"pcbx/route/run.py": BASE + b"# a comment more\n"})
            self.assertEqual(self.go(box, "B-9"), 0)
            result = self.result(box, "B-9")
            self.assertEqual([row["bytes"] for row in result["rows"]["off"]], ["the tree's beside it"] * 2)
            self.assertEqual([row["step"] for row in result["rows"]["off"]], ["at floor", "at floor"])
            self.assertIs(result["part1"], True)
            self.assertIs(result["part2"], True)                         # no switch: its quick rows as they are

    def test_a_row_whose_ids_alone_differ_from_the_run_alone_is_the_same_board(self):
        with Box() as box:
            box.ids = {"a.route"}                                       # KiCad's own item ids: others in every run
            self.night(box)
            box.candidate("B-16", {"pcbx/route/run.py": BASE + b"# a comment more\n"}, switch="V2-X")
            self.assertEqual(self.go(box, "B-16"), 0)
            result = self.result(box, "B-16")
            self.assertEqual({row["row"]: row["step"] for row in result["rows"]["off"]},
                             {"a.route": "same with ids apart", "b.place": "same"})
            self.assertEqual({row["row"]: row["bytes"] for row in result["rows"]["off"]}, {"a.route": "same", "b.place": "same"})
            self.assertIs(result["part1"], True)
            names = [job["name"] for job in box.jobs_started]
            self.assertFalse([name for name in names if name.endswith("_tree")])        # no tree run beside it for ids
            self.assertFalse([name for name in names if name.endswith("_off.rejudge")])   # and nothing of it was judged

    def test_without_a_run_alone_the_trees_board_beside_it_is_compared_with_its_ids_apart(self):
        with Box() as box:
            box.ids = {"a.route"}
            box.candidate("B-17", {"pcbx/route/run.py": BASE + b"# a comment more\n"})
            self.assertEqual(self.go(box, "B-17"), 0)
            result = self.result(box, "B-17")
            self.assertEqual([row["bytes"] for row in result["rows"]["off"]], ["the tree's beside it"] * 2)
            self.assertIn("but for its ids", next(row for row in result["rows"]["off"] if row["row"] == "a.route")["bytes_why"])
            self.assertIs(result["part1"], True)

    def test_a_record_built_on_another_is_laid_after_it_and_its_result_says_so(self):
        with Box() as box:
            self.night(box)
            box.candidate("B-18", {"pcbx/route/run.py": BASE + b"# the parent's line\n"})
            box.candidate("B-19", {"pcbx/route/run.py": BASE + b"# the parent's line, and the child's word\n"}, built_on="B-18")
            self.assertEqual(self.go(box), 0)                           # none named: both wait
            child = self.result(box, "B-19")
            self.assertEqual((child["built_on"], child["laid_with"], child["left_out"]), ("B-18", ["B-18"], {}))
            self.assertIn("laid after B-18", child["built_on_note"])
            self.assertIs(child["part1"], True)
            told = auto.read_json(next((box.place.auto / "passes").glob("*.json")))
            self.assertEqual(told["together"]["laid"], ["B-18", "B-19"])
            self.assertEqual(told["together"]["files"]["pcbx/route/run.py"]["sha256"],
                             sha(BASE + b"# the parent's line, and the child's word\n"))
            self.assertEqual(told["together"]["carries"], {})
            self.assertIn("built on B-18", [line for to, line in box.sent if "AUTO B-19" in line][0])
            self.assertEqual(self.result(box, "B-18")["built_on"], "")

    def test_the_lineage_said_on_the_command_line_and_a_parent_that_is_not_laid_is_carried(self):
        with Box() as box:
            self.night(box)
            box.candidate("B-20", {"pcbx/route/run.py": BASE + b"# the parent's line\n"})
            box.candidate("B-21", {"pcbx/route/run.py": BASE + b"# the parent's line, and the child's word\n"})
            code = auto.run_pass(box.place, ["B-20", "B-21"], [], False, 2, False, box.say, sleep=lambda _seconds: None,
                                 parents={"B-21": "B-20"})
            self.assertEqual(code, 0)
            self.assertEqual(self.result(box, "B-21")["left_out"], {})                  # no conflict with its own parent
            self.assertIn("laid after B-20", self.result(box, "B-21")["built_on_note"])
        with Box() as box:
            self.night(box)
            box.candidate("B-20", {"pcbx/route/run.py": BASE + b"# the parent's line\n"}, status="verified")
            box.candidate("B-21", {"pcbx/route/run.py": BASE + b"# the parent's line, and the child's word\n"}, built_on="B-20")
            self.assertEqual(self.go(box, "B-21"), 0)
            child = self.result(box, "B-21")
            self.assertEqual(child["laid_with"], [])
            self.assertIn("B-20 is not laid with it", child["built_on_note"])
            self.assertEqual(child["files"][0]["how"], "as recorded")

    def test_a_candidate_nobody_has_taken_yet_is_said_to_every_checker(self):
        with Box() as box:
            self.night(box)
            box.candidate("B-22", {"pcbx/route/run.py": BASE + b"# c\n"}).pop("verifying")       # it waits in the one queue
            self.assertEqual(self.go(box, "B-22"), 0)
            self.assertEqual(sorted(to for to, line in box.sent if "AUTO B-22" in line), ["CHECKER", "CHECKER-2"])
            self.assertEqual(auto.checkers_of({"verifying": {"by": "CHECKER"}, "checker": "CHECKER-2"}), ["CHECKER"])

    def test_a_red_test_beside_other_work_waits_for_the_pc_alone(self):
        with Box() as box:
            self.night(box)
            box.candidate("B-10", {"pcbx/route/run.py": BASE + b"# c\n", "pcbx/tests/test_route_run.py": b"# more\n"})
            box.red = {"pcbx/tests/test_route_run.py"}
            self.assertEqual(self.go(box, "B-10"), 0)
            result = self.result(box, "B-10")
            self.assertTrue(str(result["part1"]).startswith("waits for the tests run alone"))
            self.assertEqual([entry["module"] for entry in auto.read_json(box.place.auto / "alone.json")["tests"]],
                             ["pcbx/tests/test_route_run.py"])

    def test_the_tree_moved_under_it_the_result_says_merged_and_for_which_bytes_it_counts(self):
        with Box() as box:
            record = box.candidate("B-11", {"pcbx/route/run.py": BASE.replace(b"five", b"FIVE")})
            auto.save_record(box.place, record)
            box.write("pcbx/route/run.py", BASE.replace(b"two", b"TWO"))       # another record moved into the tree
            self.assertEqual(self.go(box, "B-11"), 0)
            result = self.result(box, "B-11")
            self.assertEqual(result["merged_onto_tree"], {"pcbx/route/run.py": sha(b"one\nTWO\nthree\nfour\nFIVE\n")})
            self.assertIs(result["counts_for_the_record"], False)
            self.assertEqual(result["files"][0]["how"], "merged onto the tree")

    def test_plan_only_writes_nothing_and_starts_nothing(self):
        with Box() as box:
            box.candidate("B-12", {"pcbx/route/run.py": BASE + b"# c\n"}, switch="V2-X")
            self.assertEqual(self.go(box, "B-12", plan_only=True), 0)
            self.assertFalse(box.place.auto.exists())
            self.assertFalse(box.jobs_started)
            self.assertFalse(box.sent)
            self.assertFalse((box.root / "work" / "CHECKER-2").exists())

    def test_by_itself_a_pass_takes_what_can_change_a_board_and_has_no_result_yet(self):
        with Box() as box:
            self.night(box)
            box.candidate("B-13", {"pcbx/route/run.py": BASE + b"# c\n"})
            box.candidate("B-14", {"pcbx/tests/test_other.py": b"# a test only\n"})
            box.candidate("B-15", {"pcbx/checker/gate.py": b"# the judge\n"})
            self.assertEqual(self.go(box), 0)
            self.assertIsNotNone(self.result(box, "B-13"))
            self.assertIsNone(self.result(box, "B-14"))
            self.assertIsNone(self.result(box, "B-15"))
            started = len(box.jobs_started)
            self.assertEqual(self.go(box), 2)                           # it has its result: nothing to do
            self.assertEqual(len(box.jobs_started), started)

    def test_named_a_candidate_of_tests_only_has_its_tests_run_and_one_that_changes_the_judge_is_never_passed(self):
        with Box() as box:
            box.candidate("B-14", {"pcbx/tests/test_other.py": b"# a test only\n"})
            box.candidate("B-15", {"pcbx/checker/gate.py": b"# the judge\n"})
            self.assertEqual(self.go(box, "B-14", "B-15"), 0)
            result = self.result(box, "B-14")
            self.assertEqual((result["kind"], result["part1"], result["part2"]), ("tests", True, True))
            self.assertEqual(result["rows"], {"off": [], "on": [], "own": []})
            self.assertIsNone(self.result(box, "B-15"))
            self.assertTrue([line for to, line in box.sent if to == "CHECKER-2" and "B-15 is LEFT OUT" in line and "judge" in line])


class TheReferenceCarried(unittest.TestCase):
    """The coordinator, 12-08 23:15: where the tree as it stands has no run alone of its own, the quick boards of the
    latest run alone stand for it - carried over every move since that left them as they were."""

    @staticmethod
    def then(box: Box, moved: bytes = b"# moved since\n", stamped: bool = True) -> Path:
        """M1 = the tree as it stands NOW, run alone from a work copy of the tool's making (v_m1: .base.json with its
        commit and the hash of every file); then ONE MOVE into the tree (pcbx/route/run.py gets `moved`), B-90 - with
        its part-1 stamp on record (`stamped`), or with nothing that says its quick boards stayed the tree's."""
        copy = box.root / "work" / "CHECKER" / "v_m1"
        for top in ("pcbx", "knowledge"):
            shutil.copytree(box.root / top, copy / top)
        made_with = {path.relative_to(copy).as_posix(): sha(path.read_bytes()) for path in copy.rglob("*") if path.is_file()}
        auto.write_json(copy / ".base.json", {"made": box.stamp(), "commit": "old1111", "role": "CHECKER", "files": made_with})
        box.window("02:00", "06:00", "the night")
        day = box.at.strftime("%Y-%m-%d")
        box.write_run("m1", copy, ROWS, started=f"{day}T02:10:00+05:30", finished=f"{day}T05:00:00+05:30", jobs=4)
        run_file = box.root / "results" / "runs" / "m1" / "run.json"
        run = auto.read_json(run_file)
        run["state"] = {"scorer": "s1", "engine_source": "work/CHECKER/v_m1"}
        auto.write_json(run_file, run)
        box.write("pcbx/route/run.py", BASE + moved)                    # the move: the tree is another tree now
        box.records["B-90"] = {"id": "B-90", "status": "complete", "role": "BUILDER-B", "owner": "BUILDER-B", "switch": "V2-Z",
                               "result": "ROWS: a.route", "files": [{"path": "pcbx/route/run.py"}]}
        if stamped:
            box.records["B-90"]["switch_waits"] = {"switch": "V2-Z", "since": box.stamp(), "for": "its rows", "checker": "CHECKER"}
        box.place.history = lambda _place, older, _newer: [
            {"commit": "c0ffee1", "subject": "B-90: a move (verified by CHECKER)", "files": ["pcbx/route/run.py"]}] \
            if older == "old1111" else None                           # (a plan asks with the real tree's commit)
        return copy

    @staticmethod
    def go(box: Box, *tasks, interim: bool = False) -> int:
        return auto.run_pass(box.place, list(tasks), [], False, 2, False, box.say, sleep=lambda _seconds: None, interim=interim)

    def test_a_run_alone_is_the_tree_of_a_commit_only_while_its_copy_holds_what_it_was_made_with(self):
        with Box() as box:
            copy = self.then(box)
            run = auto.read_json(box.root / "results" / "runs" / "m1" / "run.json")
            self.assertEqual(auto.tree_commit_of(box.place, run), "old1111")
            self.assertEqual(auto.tree_commit_of(box.place, dict(run, state={"scorer": "s1"})), "")       # no copy named
            box.write("pcbx/route/other.py", b"# laid into the copy after the run\n", under=copy)
            self.assertEqual(auto.tree_commit_of(box.place, run), "")                                     # not what the run executed
            (copy / "pcbx" / "route" / "other.py").unlink()
            self.assertEqual(auto.tree_commit_of(box.place, run), "old1111")
            (copy / ".base.json").unlink()
            self.assertEqual(auto.tree_commit_of(box.place, run), "")                                     # no copy of the tool's making
        # a file the tool's copy does not record (a router's executable: git does not hold it) - the tree's own file decides
        with Box() as box:
            box.write("pcbx/ext/router.exe", b"MZ a router")
            copy = self.then(box)
            base = auto.read_json(copy / ".base.json")
            del base["files"]["pcbx/ext/router.exe"]
            auto.write_json(copy / ".base.json", base)
            run = auto.read_json(box.root / "results" / "runs" / "m1" / "run.json")
            self.assertEqual(auto.tree_commit_of(box.place, run), "old1111")
            box.write("pcbx/ext/router.exe", b"MZ b router")            # another executable in the tree now, of the same size
            self.assertEqual(auto.tree_commit_of(box.place, run), "")

    def test_the_quick_boards_of_the_run_alone_stand_for_the_tree_as_it_is_now(self):
        with Box() as box:
            self.then(box)
            box.candidate("B-60", {"pcbx/route/other.py": b"# nothing a board depends on\n"}, switch="V2-X")
            self.assertEqual(self.go(box, "B-60"), 0)
            result = APlantedPass.result(box, "B-60")
            self.assertEqual([(row["row"], row["step"], row["bytes"], row["carried_from"]) for row in result["rows"]["off"]],
                             [("a.route", "same", "same", "m1"), ("b.place", "same", "same", "m1")])
            self.assertIn("CARRIED to the tree as it stands over 1 move(s)", result["rows"]["off"][0]["why"])
            self.assertIn("B-90", result["rows"]["off"][0]["why"])
            carried = result["reference"]["carried"]
            self.assertEqual((result["reference"]["own"], carried["run"], carried["commit"], carried["rows"]), (False, "m1", "old1111", QUICK))
            self.assertEqual([(move["commit"], move["task"]) for move in carried["over"]], [("c0ffee1", "B-90")])
            self.assertIn("its part-1 stamp: with V2-Z off", carried["over"][0]["how"])
            self.assertFalse([job["name"] for job in box.jobs_started if job["name"].endswith("_tree")])  # the tree is not run
            self.assertIs(result["part1"], True)
            self.assertEqual([row["step"] for row in result["rows"]["on"]], ["at floor", "at floor"])    # a switch on: judged
            self.assertEqual([row.get("carried_from") for row in result["rows"]["on"]], ["", ""])

    def test_a_move_with_nothing_on_record_ends_the_carry_and_the_tree_is_run(self):
        with Box() as box:
            self.then(box, stamped=False)
            box.candidate("B-61", {"pcbx/route/other.py": b"# nothing a board depends on\n"})
            self.assertEqual(self.go(box, "B-61"), 0)
            result = APlantedPass.result(box, "B-61")
            carried = result["reference"]["carried"]
            self.assertEqual((carried["run"], carried["over"]), ("", []))
            self.assertIn("B-90 moved (c0ffee1) and nothing on record says its quick boards stayed the tree's", carried["why"])
            self.assertEqual([row["bytes"] for row in result["rows"]["off"]], ["the tree's beside it"] * 2)
            self.assertEqual(len([job["name"] for job in box.jobs_started if job["name"].endswith("_tree")]), 1)

    def test_a_move_is_carried_by_its_records_own_word_or_by_a_checkers(self):
        with Box() as box:
            self.then(box, stamped=False)
            runs, key = auto.alone_runs(box.place), auto.copy_key(box.root)
            ask = lambda: auto.carry(box.place, runs, "abc1234", key, ["V2-KEPT"])
            self.assertEqual(ask()["run"], "")
            box.records["B-90"]["result"] = "ROWS: none (a fix of a command no row runs)"
            self.assertEqual((ask()["run"], ask()["over"][0]["how"]), ("m1", "its record's own word: `ROWS: none` - no row can reach it"))
            box.records["B-90"]["status"] = "done"                      # ... of a record that has MOVED, not of a claim
            self.assertEqual(ask()["run"], "")
            auto.write_json(box.place.auto / "tree" / "carried.json", {"moves": {"B-90": {
                "by": "CHECKER", "how": "quick9_off, the PC alone: the tree + B-90, its 17 boards are m1's"}}})
            self.assertEqual(ask()["over"][0]["how"], "a checker's word (CHECKER): quick9_off, the PC alone: the tree + B-90, its 17 boards are m1's")
            # a commit that names no task, a history git does not have, a switch the tree keeps now and did not then
            box.place.history = lambda _place, _older, _newer: [{"commit": "feed123", "subject": "a hand's commit", "files": ["pcbx/x.py"]}]
            self.assertIn("commit feed123 names no task", ask()["why"])
            box.place.history = lambda _place, _older, _newer: None
            self.assertIn("its commit old1111 is not in the history of abc1234", ask()["why"])
            box.place.history = lambda _place, _older, _newer: []
            self.assertEqual((ask()["run"], ask()["over"]), ("m1", []))                                   # nothing moved since
            self.assertIn("keeps other switches now", auto.carry(box.place, runs, "abc1234", key, ["V2-KEPT", "V2-NEW"])["why"])
            # a run alone of the tree as it stands: its own boards, no carry
            day = box.at.strftime("%Y-%m-%d")
            box.write_run("m2", box.root, ROWS, started=f"{day}T03:10:00+05:30", finished=f"{day}T03:40:00+05:30", jobs=4)
            self.assertIn("has a run with the PC alone of its own", auto.carry(box.place, auto.alone_runs(box.place), "abc1234", key, ["V2-KEPT"])["why"])

    def test_a_candidate_that_changes_a_quick_board_with_its_switch_off_is_seen_against_the_carried_board(self):
        with Box() as box:
            self.then(box)
            box.candidate("B-62", {"pcbx/route/run.py": BASE + b"# moved since\n" + b"a line of code more\n"}, switch="V2-X")
            self.assertEqual(self.go(box, "B-62"), 0)
            result = APlantedPass.result(box, "B-62")
            self.assertEqual([row["bytes"] for row in result["rows"]["off"]], ["differs", "differs"])
            self.assertIs(result["part1"], False)
            self.assertEqual(len([job["name"] for job in box.jobs_started if job["name"].endswith("_tree")]), 1)   # to tell which
            self.assertNotIn("broke_at", result["reference"])                                           # the tree's board IS m1's
            self.assertFalse([line for to, line in box.sent if to == "COORDINATOR"])

    def test_a_tree_board_that_is_not_the_carried_one_is_said_to_the_coordinator(self):
        with Box() as box:
            self.then(box, moved=b"a line the move brought\n")            # B-90 changed the boards, whatever its stamp says
            box.candidate("B-63", {"pcbx/route/other.py": b"# nothing a board depends on\n"}, switch="V2-X")
            self.assertEqual(self.go(box, "B-63"), 0)
            result = APlantedPass.result(box, "B-63")
            self.assertEqual([row["bytes"] for row in result["rows"]["off"]], ["the tree's beside it"] * 2)
            self.assertIs(result["part1"], True)                        # the candidate changes nothing: the tree's own board
            self.assertEqual(result["reference"]["broke_at"], QUICK)
            told = [line for to, line in box.sent if to == "COORDINATOR"]
            self.assertEqual(len(told), 1)
            self.assertIn("THE CARRIED REFERENCE MAY BE BROKEN at a.route, b.place", told[0])
            self.assertIn("B-90", told[0])

    def test_a_plan_names_what_same_will_stand_on_and_writes_nothing(self):
        import contextlib
        import io
        with Box() as box:
            self.then(box)
            box.candidate("B-64", {"pcbx/route/other.py": b"# nothing a board depends on\n"}, switch="V2-X")
            said = io.StringIO()
            with contextlib.redirect_stdout(said):
                self.assertEqual(auto.run_pass(box.place, ["B-64"], [], True, 2, False, box.say, sleep=lambda _seconds: None), 0)
            plan = json.loads(said.getvalue())
            self.assertEqual((plan["reference"]["own"], plan["reference"]["carried"]["run"]), (False, "m1"))
            self.assertFalse(box.place.auto.exists())
            self.assertFalse(box.jobs_started)

    def test_part_one_is_said_before_the_rows_with_a_switch_on_are_run(self):
        with Box() as box:
            APlantedPass.night(box)
            box.candidate("B-65", {"pcbx/route/run.py": BASE + b"# a comment more\n", "pcbx/tests/test_route_run.py": b"# more\n"},
                          switch="V2-X", text="ROWS: b.route")
            box.candidate("B-66", {"pcbx/route/other.py": b"# nothing a board depends on\n"})        # no switch, no row of its own
            self.assertEqual(self.go(box, "B-65", "B-66", interim=True), 0)
            lines = [line for to, line in box.sent if "AUTO B-65" in line]
            self.assertEqual(len(lines), 2)
            self.assertIn("AUTO B-65 - PART 1 SO FAR, its rows with the switch on follow", lines[0])
            self.assertIn("part1 True", lines[0])
            self.assertIn("part2 not run yet", lines[0])
            self.assertNotIn("PART 1 SO FAR", lines[1])
            self.assertIn("part2 True", lines[1])
            result = APlantedPass.result(box, "B-65")
            self.assertEqual((result["interim"], bool(result["finished"]), result["part1"], result["part2"]), (False, True, True, True))
            names = [job["name"] for job in box.jobs_started]
            first_on = min(index for index, name in enumerate(names) if name.endswith("_on"))
            self.assertTrue(all(index < first_on for index, name in enumerate(names) if name.endswith("_tests")))   # the tests first
            # the candidate without a switch and without rows of its own has BOTH parts at once: its quick rows as they are
            both = [line for to, line in box.sent if "AUTO B-66" in line]
            self.assertIn("part2 True", both[0])
            # ... and it is said BEFORE the other one's tests have run: the short tests first, each candidate when ITS are read
            said = [line for to, line in box.sent]
            self.assertLess(said.index(both[0]), said.index(lines[0]))
            self.assertEqual(auto.tests_guess(box.place, ["pcbx/tests/test_route_run.py", "pcbx/tests/test_other.py"]), 3720.0)
            results_file = box.place.auto / "runs" / "an_earlier_pass.tests.jsonl"
            results_file.write_text(json.dumps({"module": "pcbx/tests/test_route_run.py", "seconds": 61.5, "exit": 0}) + "\nnot json\n",
                                    encoding="utf-8")
            self.assertEqual(auto.tests_guess(box.place, ["pcbx/tests/test_route_run.py", "pcbx/tests/test_other.py"]), 181.5)
            # without `interim` (a pass by hand of the tests above) one line a candidate, as before
        with Box() as box:
            APlantedPass.night(box)
            box.candidate("B-65", {"pcbx/route/run.py": BASE + b"# a comment more\n"}, switch="V2-X")
            self.assertEqual(self.go(box, "B-65"), 0)
            self.assertEqual(len([line for to, line in box.sent if "AUTO B-65" in line]), 1)


class TheTestsBothWays(unittest.TestCase):
    """The card: a candidate's tests run `with its switch on`. The CHECKER, 12-10: the program ran them as the copy is and
    said part 1 on that - A-107 of 12-09 was green so and red with its switch in the environment. A candidate with a
    switch the tree does not keep gets BOTH steps, and part 1 needs both green."""

    def test_a_candidate_with_a_switch_has_its_tests_run_as_the_copy_is_and_with_its_switch_in_the_environment(self):
        with Box() as box:
            APlantedPass.night(box)
            box.candidate("B-70", {"pcbx/route/run.py": BASE + b"# a comment more\n", "pcbx/tests/test_route_run.py": b"# more\n"},
                          switch="V2-X")
            self.assertEqual(APlantedPass.go(box, "B-70"), 0)
            tests = [job for job in box.jobs_started if job["command"][1] == "run_tests.py"]
            self.assertEqual([(job["name"].rsplit("_tests", 1)[1], job["env"]) for job in tests], [("", {}), ("_tried", {"PCBX_TRY": "V2-X"})])
            self.assertEqual([job["command"] [-1] == tests[0]["command"][-1] for job in tests], [True, False])   # a results file each
            result = APlantedPass.result(box, "B-70")
            self.assertEqual([(step["try"], step["green"], sorted(step["modules"])) for step in result["tests"]],
                             [([], True, ["pcbx/tests/test_route_run.py"]), (["V2-X"], True, ["pcbx/tests/test_route_run.py"])])
            self.assertIs(result["part1"], True)
            self.assertIn("its tests green both ways", result["part1_why"])
            self.assertEqual([step["what"] for step in result["steps"] if step["what"].startswith("tests")],
                             ["tests", "tests with V2-X in PCBX_TRY"])

    def test_green_as_the_copy_is_and_red_with_the_switch_on_is_no_part_one(self):
        with Box() as box:
            APlantedPass.night(box)
            box.red_tried = {"pcbx/tests/test_route_run.py"}
            box.candidate("B-71", {"pcbx/route/run.py": BASE + b"# a comment more\n", "pcbx/tests/test_route_run.py": b"# more\n"},
                          switch="V2-X")
            self.assertEqual(APlantedPass.go(box, "B-71"), 0)
            result = APlantedPass.result(box, "B-71")
            self.assertEqual([(step["try"], step["green"]) for step in result["tests"]], [([], True), (["V2-X"], False)])
            self.assertEqual(result["part1"], "waits for the tests run alone (red beside other work: pcbx/tests/test_route_run.py "
                                              "(with V2-X in PCBX_TRY))")
            waiting = auto.read_json(box.place.auto / "alone.json")
            self.assertEqual([(entry["task"], entry["module"], entry["try"]) for entry in waiting["tests"]],
                             [("B-71", "pcbx/tests/test_route_run.py", ["V2-X"])])
            # ... and with the PC alone that red is the verdict
            off_rows = [dict(row) for row in result["rows"]["off"]]
            self.assertEqual(auto.part_one("rows", result["tests"], off_rows, True),
                             (False, "red with the PC alone: pcbx/tests/test_route_run.py (with V2-X in PCBX_TRY)"))

    def test_a_candidate_without_a_switch_or_with_one_the_tree_keeps_has_one_step(self):
        for switch in ("", "V2-KEPT"):
            with Box() as box:
                APlantedPass.night(box)
                box.candidate("B-72", {"pcbx/route/run.py": BASE + b"# a comment more\n", "pcbx/tests/test_route_run.py": b"# more\n"},
                              switch=switch)
                self.assertEqual(APlantedPass.go(box, "B-72"), 0)
                tests = [job for job in box.jobs_started if job["command"][1] == "run_tests.py"]
                self.assertEqual([(job["name"].rsplit("_tests", 1)[1], job["env"]) for job in tests], [("", {})], switch)
                result = APlantedPass.result(box, "B-72")
                self.assertEqual([step["try"] for step in result["tests"]], [[]], switch)
                self.assertNotIn("both ways", result["part1_why"])


class TheCarryRowByRow(unittest.TestCase):
    """The CHECKER's finding on the real tree (12-10): the latest plain run alone was a night's run of ONE row that is no
    quick row, and the form before took that one run for the whole carry - nothing was carried, and all seventeen quick
    rows would have got the tree's own run beside them. A row is carried from the latest run alone that HOLDS it."""

    @staticmethod
    def run_of_a_copy(box: Box, run_id: str, copy_name: str, commit: str, rows, begins: str, ends: str) -> Path:
        """A run with the PC alone from a work copy of the tool's making - of the tree AS IT STANDS when this is called.
        The copy is made once; a second run named from it is a second run of the same tree."""
        copy = box.root / "work" / "CHECKER" / copy_name
        if not copy.exists():
            for top in ("pcbx", "knowledge"):
                shutil.copytree(box.root / top, copy / top)
            made_with = {path.relative_to(copy).as_posix(): sha(path.read_bytes()) for path in copy.rglob("*") if path.is_file()}
            auto.write_json(copy / ".base.json", {"made": box.stamp(), "commit": commit, "role": "CHECKER", "files": made_with})
        day = box.at.strftime("%Y-%m-%d")
        box.write_run(run_id, copy, rows, started=f"{day}T{begins}:00+05:30", finished=f"{day}T{ends}:00+05:30", jobs=4)
        run_file = box.root / "results" / "runs" / run_id / "run.json"
        run = auto.read_json(run_file)
        run["state"] = {"scorer": "s1", "engine_source": f"work/CHECKER/{copy_name}"}
        auto.write_json(run_file, run)
        return copy

    @staticmethod
    def one_more_move(box: Box) -> None:
        """B-91 moves into the tree after B-90 (a comment: no board changes), with its part-1 stamp; the history knows the
        tree of M1 (old1111: both moves since), the tree between the two moves (mid2222: one) and no other commit."""
        box.write("pcbx/route/run.py", BASE + b"# moved since\n# moved again\n")
        box.records["B-91"] = {"id": "B-91", "status": "complete", "role": "BUILDER-B", "owner": "BUILDER-B", "switch": "V2-Y",
                               "result": "ROWS: b.route", "files": [{"path": "pcbx/route/run.py"}],
                               "switch_waits": {"switch": "V2-Y", "since": box.stamp(), "for": "its rows", "checker": "CHECKER"}}
        first = {"commit": "c0ffee1", "subject": "B-90: a move (verified by CHECKER)", "files": ["pcbx/route/run.py"]}
        second = {"commit": "c0ffee2", "subject": "B-91: a move (verified by CHECKER)", "files": ["pcbx/route/run.py"]}
        box.place.history = lambda _place, older, _newer: {"old1111": [first, second], "mid2222": [second]}.get(older)

    def test_a_later_run_alone_of_one_row_that_is_no_quick_row_does_not_take_the_carry_away(self):
        with Box() as box:
            TheReferenceCarried.then(box)                               # M1 (all four rows, the tree of old1111), then B-90 moves
            for number in range(13):                                    # a night's runs of ONE other row, each newer than M1 -
                self.run_of_a_copy(box, f"n3_off_b_route_{number:02d}", "v_n3", "mid2222", ["b.route"],     # more than CARRY_LOOKS_AT
                                   f"05:{10 + number}", f"05:{11 + number}")
            self.one_more_move(box)                                     # the tree as it stands is neither M1's nor the night's
            box.candidate("B-73", {"pcbx/route/other.py": b"# nothing a board depends on\n"}, switch="V2-X")
            self.assertEqual(TheReferenceCarried.go(box, "B-73"), 0)
            result = APlantedPass.result(box, "B-73")
            self.assertEqual([(row["row"], row["step"], row["bytes"], row["carried_from"]) for row in result["rows"]["off"]],
                             [("a.route", "same", "same", "m1"), ("b.place", "same", "same", "m1")])
            carried = result["reference"]["carried"]
            self.assertEqual((carried["run"], carried["by_row"], carried["rows"], carried["rows_without"]),
                             ("m1", {"a.route": "m1", "b.place": "m1"}, QUICK, []))
            self.assertEqual(sorted(carried["runs"]), ["m1"])           # the one-row runs were not even looked at ...
            self.assertEqual(carried["tried"], [])
            self.assertEqual((carried["passed_over"]["runs"], carried["passed_over"]["newest"][0]), (13, "n3_off_b_route_12"))   # ... and are NAMED
            self.assertEqual([move["task"] for move in carried["runs"]["m1"]["over"]], ["B-90", "B-91"])
            self.assertIn("CARRIED to the tree as it stands over 2 move(s)", result["rows"]["off"][0]["why"])
            self.assertFalse([job["name"] for job in box.jobs_started if job["name"].endswith("_tree")])   # the tree is not run
            self.assertIs(result["part1"], True)

    def test_a_run_alone_of_the_tree_as_it_stands_with_one_other_row_leaves_the_quick_rows_carried(self):
        with Box() as box:
            TheReferenceCarried.then(box)
            self.run_of_a_copy(box, "n3_off_b_route", "v_now", "now3333", ["b.route"], "05:10", "05:20")   # the tree as it stands
            box.candidate("B-74", {"pcbx/route/other.py": b"# nothing a board depends on\n"}, switch="V2-X")
            self.assertEqual(TheReferenceCarried.go(box, "B-74"), 0)
            result = APlantedPass.result(box, "B-74")
            self.assertIs(result["reference"]["own"], True)             # it HAS a run alone of its own - of another row
            self.assertEqual([(row["row"], row["step"], row["carried_from"]) for row in result["rows"]["off"]],
                             [("a.route", "same", "m1"), ("b.place", "same", "m1")])
            self.assertFalse([job["name"] for job in box.jobs_started if job["name"].endswith("_tree")])

    def test_each_row_is_carried_from_the_latest_run_alone_that_holds_it(self):
        with Box() as box:
            TheReferenceCarried.then(box)
            self.run_of_a_copy(box, "m2_one_quick_row", "v_m2", "mid2222", ["a.route"], "05:10", "05:20")
            self.one_more_move(box)
            box.candidate("B-75", {"pcbx/route/other.py": b"# nothing a board depends on\n"}, switch="V2-X")
            self.assertEqual(TheReferenceCarried.go(box, "B-75"), 0)
            result = APlantedPass.result(box, "B-75")
            self.assertEqual([(row["row"], row["step"], row["carried_from"]) for row in result["rows"]["off"]],
                             [("a.route", "same", "m2_one_quick_row"), ("b.place", "same", "m1")])
            carried = result["reference"]["carried"]
            self.assertEqual((carried["run"], carried["commit"], carried["by_row"]),
                             ("m2_one_quick_row", "mid2222", {"a.route": "m2_one_quick_row", "b.place": "m1"}))
            self.assertEqual({run: [move["task"] for move in facts["over"]] for run, facts in carried["runs"].items()},
                             {"m2_one_quick_row": ["B-91"], "m1": ["B-90", "B-91"]})
            whys = {row["row"]: row["why"] for row in result["rows"]["off"]}
            self.assertIn("the board is that of m2_one_quick_row (the PC alone, the tree of mid2222)", whys["a.route"])
            self.assertIn("over 1 move(s)", whys["a.route"])
            self.assertIn("the board is that of m1 (the PC alone, the tree of old1111)", whys["b.place"])
            self.assertIn("over 2 move(s)", whys["b.place"])

    def test_a_row_no_run_alone_holds_is_named_and_the_form_without_rows_is_the_one_before(self):
        with Box() as box:
            TheReferenceCarried.then(box)
            self.run_of_a_copy(box, "n3_off_b_route", "v_n3", "mid2222", ["b.route"], "05:10", "05:20")
            self.one_more_move(box)
            runs, key = auto.alone_runs(box.place), auto.copy_key(box.root)
            asked = auto.carry(box.place, runs, "abc1234", key, ["V2-KEPT"], rows=QUICK + ["zz.route"])
            self.assertEqual((asked["by_row"], asked["rows_without"]), ({"a.route": "m1", "b.place": "m1"}, ["zz.route"]))
            self.assertIn("no run alone that can be carried holds zz.route", asked["why"])
            before = auto.carry(box.place, runs, "abc1234", key, ["V2-KEPT"])           # no rows: the latest run that can be carried
            self.assertEqual((before["run"], before["by_row"], before["rows_without"]), ("n3_off_b_route", {}, []))
            # a run that cannot be carried is tried and said, and the older one that can stands in
            box.records["B-91"].pop("switch_waits")
            asked = auto.carry(box.place, runs, "abc1234", key, ["V2-KEPT"], rows=["b.route"])
            self.assertEqual((asked["run"], asked["by_row"], asked["rows_without"]), ("", {}, ["b.route"]))
            self.assertEqual([entry["run"] for entry in asked["tried"]], ["n3_off_b_route", "m1"])
            self.assertIn("B-91 moved (c0ffee2) and nothing on record says", asked["why"])


class TheRemarksOfTheChecker(unittest.TestCase):
    """12-10, K-031's verdict, `remarks, no conditions` - the three that were a line each to mend."""

    def test_the_kept_switches_are_read_in_every_form_a_list_has_and_a_kept_that_cannot_be_read_is_said(self):
        with Box() as box:
            at = box.root / "knowledge" / "improvements.yaml"
            self.assertEqual(auto.kept_switches(box.root), ["V2-KEPT"])                                   # the one line
            at.write_text("# what the tree keeps\nkept: [V2-A,\n       V2-B,   # a note\n       'V2-C']\nother: 1\n", encoding="utf-8")
            self.assertEqual(auto.kept_switches(box.root), ["V2-A", "V2-B", "V2-C"])
            at.write_text("kept:\n  - V2-A\n  - \"V2-B\"   # a note\n\n  # a comment between\n  - V2-C\nother:\n  - not kept\n", encoding="utf-8")
            self.assertEqual(auto.kept_switches(box.root), ["V2-A", "V2-B", "V2-C"])
            at.write_text("kept:\n- V2-A\n- V2-B\nother: 1\n", encoding="utf-8")
            self.assertEqual(auto.kept_switches(box.root), ["V2-A", "V2-B"])
            at.write_text("kept: []\n", encoding="utf-8")
            self.assertEqual(auto.kept_switches(box.root), [])
            at.write_text("kept: [V2-A,\n  V2-B\nother: 1\n", encoding="utf-8")                           # never closed
            with self.assertRaises(auto.Problem):
                auto.kept_switches(box.root)
            at.write_text("kept: V2-A\n", encoding="utf-8")                                               # no list
            with self.assertRaises(auto.Problem):
                auto.kept_switches(box.root)
            at.write_text("something: else\n", encoding="utf-8")                                          # no `kept:` at all
            self.assertEqual(auto.kept_switches(box.root), [])

    def test_a_task_with_more_letters_than_one_is_a_task(self):
        with Box() as box:
            box.candidate("BQ-7", {"pcbx/route/other.py": b"# nothing\n"})
            box.candidate("B-8", {"pcbx/route/third.py": b"# nothing\n"})
            self.assertEqual(sorted(auto.waiting_tasks(box.place)), ["B-8", "BQ-7"])
            self.assertEqual(auto.TASK_OF_COMMIT.match("BQ-7: a move (verified by CHECKER)").group(1), "BQ-7")

    def test_the_ids_apart_of_a_board_are_remembered_by_where_its_run_lies(self):
        with Box() as box:
            APlantedPass.night(box)
            manifest = auto.manifest_rows(box.place)
            first = auto.apart_of(box.place, "m1", "a.route", manifest)
            self.assertIn((str(auto.run_dir(box.place, "m1")), "m1", "a.route"), auto._APART)
            self.assertEqual(auto._APART[(str(auto.run_dir(box.place, "m1")), "m1", "a.route")], first)


class TheCommandLine(unittest.TestCase):
    def test_the_words_of_the_commands_are_taken_and_a_wrong_one_starts_nothing(self):
        import contextlib
        import io
        with Box() as box:
            said = io.StringIO()
            with contextlib.redirect_stdout(said):
                self.assertEqual(auto.main(["show", "b-99", "--root", str(box.root)]), 2)
                self.assertEqual(auto.main(["pass", "B-1", "--root", str(box.root), "--runner-root", str(box.root), "--jobs", "2",
                                            "--rows", "a.route", "--parent", "no child and no parent"]), 2)
                self.assertEqual(auto.main(["tree", "--root", str(box.root), "--engine", str(box.root), "--against", "m1",
                                            "--runner-root", str(box.root)]), 2)
            self.assertIn("no result of B-99", said.getvalue())
            self.assertIn("--parent takes CHILD=PARENT", said.getvalue())
            self.assertIn("name the rows", said.getvalue())
            with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                auto.main(["switch"])                                   # no task named: the parser's own refusal
        # --rows of a pass: a row for every candidate laid, or TASK=row,row for that candidate alone
        self.assertEqual(auto.rows_asked(["a.route", "b.place,a.place", "b-1=a.route,b.route", "B-2=a.place", "B-1=b.place"]),
                         (["a.route", "b.place", "a.place"], {"B-1": ["a.route", "b.route", "b.place"], "B-2": ["a.place"]}))
        self.assertEqual(auto.rows_asked([]), ([], {}))


class ASecondRunner(unittest.TestCase):
    """`--runner-root`: the program's runs under another root than the tree's, with a lock of their own."""

    @staticmethod
    def second(box: Box) -> Path:
        root = box.root / "work" / "CHECKER-2" / "runner2"             # a work copy of the tool's own making
        for path in ("bench/run_benchmark.py", "bench/manifest.json"):
            box.write(path, b"# what the runner reads lies here\n", under=root)
        (root / "results" / "baseline").mkdir(parents=True)
        (root / "results" / "judge").mkdir(parents=True)                # what the frozen judge is given: the copy's own
        return root

    def test_its_runs_lie_under_its_root_and_the_runs_alone_are_read_from_the_trees(self):
        with Box() as box:
            APlantedPass.night(box)                                     # M1 lies in the TREE's results/runs
            second = self.second(box)
            place = auto.Place(root=box.root, role="CHECKER-2", ask=box.ask, runner_root=second)
            place.probe = False
            box.candidate("B-40", {"pcbx/route/run.py": BASE + b"# a comment more\n"}, switch="V2-X")
            code = auto.run_pass(place, ["B-40"], [], False, 2, False, box.say, sleep=lambda _seconds: None)
            self.assertEqual(code, 0)
            result = APlantedPass.result(box, "B-40")
            self.assertEqual(result["runner_root"], str(second))
            self.assertEqual([row["step"] for row in result["rows"]["off"]], ["same", "same"])      # against M1, in the tree
            self.assertEqual([row["step"] for row in result["rows"]["on"]], ["at floor", "at floor"])
            mine = sorted(path.name for path in (second / "results" / "runs").iterdir())
            self.assertEqual(len([name for name in mine if name.endswith("_off")]), 1)
            self.assertTrue([name for name in mine if name.endswith("_on.rejudged")])            # judged where the run lies
            self.assertEqual(sorted(path.name for path in (box.root / "results" / "runs").iterdir()), ["m1"])
            commands = [job["command"][1] for job in box.jobs_started if job["command"][1].endswith("run_benchmark.py")]
            self.assertEqual(set(commands), {str(second / "bench" / "run_benchmark.py")})
            auto.write_json(second / "results" / "runs" / "RUNNING.json", {"run_id": "x", "pid": 0})
            self.assertEqual(auto.runner_busy(place), "")               # the lock is this root's own (and nobody's now)
            self.assertEqual(auto.run_dir(place, "m1"), box.root / "results" / "runs" / "m1")

    def test_a_root_that_lacks_what_the_runner_reads_starts_nothing(self):
        with Box() as box:
            place = auto.Place(root=box.root, role="CHECKER-2", ask=box.ask, runner_root=box.root / "work" / "nothing_here")
            box.candidate("B-41", {"pcbx/route/run.py": BASE + b"# c\n"})
            self.assertEqual(auto.run_pass(place, ["B-41"], [], False, 2, False, box.say, sleep=lambda _seconds: None), 3)
            self.assertIn("lacks bench/run_benchmark.py", box.lines[-1])
            self.assertFalse(box.jobs_started)


class TheSwitchOfATaskThatHasMoved(unittest.TestCase):
    """`auto.py switch <TASK>`: part 2 of a task that moved with its switch off (rule 2.12)."""

    @staticmethod
    def moved(box: Box, lines: bytes, text: str = "", later: str = "the quick set with V2-X on", switch: str = "V2-X") -> None:
        """B-30 is IN THE TREE: its lines stand in the engine's file, its switch is off and waits."""
        box.write("pcbx/route/run.py", BASE + lines)
        box.records["B-30"] = {"id": "B-30", "status": "complete", "role": "BUILDER-B", "owner": "BUILDER-B",
                               "checker": "CHECKER", "switch": switch, "source": "", "result": text,
                               "files": [{"path": "pcbx/route/run.py", "sha256": sha(BASE + lines), "base": sha(BASE), "delete": False}],
                               "finished_at": box.stamp(),
                               "switch_waits": {"switch": switch, "since": box.stamp(), "for": later, "checker": "CHECKER-2"}}

    @staticmethod
    def go(box: Box, rows=(), timed=False, plan_only=False) -> int:
        return auto.run_switch(box.place, "B-30", list(rows), 2, timed, box.say, sleep=lambda _seconds: None, plan_only=plan_only)

    def test_its_rows_with_the_switch_on_are_laid_on_the_ladder(self):
        with Box() as box:
            self.moved(box, b"ON V2-X: raise b.route\n", text="the fan-out first.\nROWS: b.route",
                       later="the quick set with V2-X on, and a.place")
            self.assertEqual(self.go(box), 0)
            told = auto.read_json(box.place.auto / "B-30" / "switch.json")
            self.assertEqual((told["switch"], told["own_rows"]), ("V2-X", ["b.route", "a.place"]))
            self.assertEqual({row["row"]: row["step"] for row in told["rows"]["quick"]}, {"a.route": "at floor", "b.place": "at floor"})
            self.assertEqual({row["row"]: row["step"] for row in told["rows"]["own"]}, {"b.route": "above", "a.place": "at floor"})
            self.assertEqual((told["part2"], told["part2_why"]), (True, "above the floor: b.route"))
            self.assertEqual(told["tree"]["try"], ["V2-X"])
            runs = [job["command"] for job in box.jobs_started if job["command"][2] == "run"]
            self.assertEqual(len(runs), 2)
            self.assertTrue(all(command[command.index("--try") + 1] == "V2-X" for command in runs))
            self.assertEqual(box.sent[-1][0], "CHECKER-2")              # the checker who gave part 1 says `keep`
            self.assertIn("AUTO SWITCH B-30: V2-X ON", box.sent[-1][1])
            self.assertIn("keep B-30", box.sent[-1][1])
            self.assertFalse([path for path in (box.root / "work" / "CHECKER-2").glob("auto_*")])   # its copy is gone
            self.assertFalse((box.place.auto / "alone.json").exists())
            self.assertFalse((box.place.auto / "B-30" / "result.json").exists())

    def test_a_row_below_the_floor_waits_for_the_pc_alone_and_is_said_there(self):
        with Box() as box:
            self.moved(box, b"ON V2-X: lower a.route\n")
            self.assertEqual(self.go(box), 0)
            told = auto.read_json(box.place.auto / "B-30" / "switch.json")
            self.assertEqual({row["row"]: row["step"] for row in told["rows"]["quick"]}, {"a.route": "repeat alone", "b.place": "at floor"})
            self.assertEqual(told["part2"], "waits for a.route")
            waiting = auto.read_json(box.place.auto / "alone.json")
            self.assertEqual([(entry["task"], entry["what"], entry["row"]) for entry in waiting["rows"]], [("B-30", "switch", "a.route")])
            box.later("11:00")                                          # ... and with the PC alone, in a window this role holds
            box.window("11:00", "", "a quiet slot")
            auto.write_json(box.root / "swarm" / "RUNNING.json", {"label": "a quiet slot", "by": "CHECKER-2"})
            self.assertEqual(self.go(box, timed=True), 0)
            told = auto.read_json(box.place.auto / "B-30" / "switch.json")
            self.assertEqual({row["row"]: row["step"] for row in told["rows"]["quick"]}, {"a.route": "BELOW FLOOR", "b.place": "at floor"})
            self.assertIs(told["part2"], False)

    def test_nothing_starts_where_no_switch_waits_or_the_tree_keeps_it(self):
        with Box() as box:
            box.candidate("B-30", {"pcbx/route/run.py": BASE + b"# c\n"}, switch="V2-X")      # `done`, not moved
            self.assertEqual(self.go(box), 2)
            self.assertIn("has no switch that waits", box.lines[-1])
            self.moved(box, b"# nothing\n", switch="V2-KEPT")
            self.assertEqual(self.go(box), 2)
            self.assertIn("in `kept` already", box.lines[-1])
            self.assertFalse(box.jobs_started)
            self.assertFalse(box.sent)

    def test_plan_only_says_what_would_run(self):
        with Box() as box:
            self.moved(box, b"ON V2-X: raise b.route\n", text="ROWS: b.route, no_such.route")
            self.assertEqual(self.go(box, plan_only=True), 0)
            self.assertFalse(box.jobs_started)
            self.assertFalse(box.place.auto.exists())


class AnEngineCopyAsItStands(unittest.TestCase):
    def test_every_board_against_the_run_alone_of_the_same_tree(self):
        with Box() as box:
            APlantedPass.night(box)
            box.clock_words = {"b.route": "second router: not asked - 40 s of the time limit are left"}
            late = lambda engine, row, tries: Box.board(engine, row, tries) + (b"late\n" if row == "a.route" else b"")
            box.board = late                                            # beside the day's work a.route comes out otherwise
            out = box.place.auto / "load_rows.json"
            code = auto.run_tree(box.place, box.root, ["a.route", "a.place", "b.route"], "m1", out, 2, False, "K-032", box.say,
                                 sleep=lambda _seconds: None)
            self.assertEqual(code, 0)
            told = auto.read_json(out)
            self.assertEqual({entry["row"]: entry["bytes"] for entry in told["rows"]},
                             {"a.route": "differs", "a.place": "same bytes", "b.route": "same bytes"})
            self.assertEqual(told["differs"], ["a.route"])
            self.assertEqual(sorted(entry["row"] for entry in told["clock_rows"]), ["a.route", "b.route"])
            differing = next(entry for entry in told["rows"] if entry["row"] == "a.route")
            self.assertEqual(differing["counts"]["drc_errors"], 0)
            self.assertEqual(differing["counts_alone"]["drc_errors"], 0)
            self.assertEqual(told["quick_rows_untouched"], [])
            self.assertEqual(sorted(auto.listed_clock_rows(box.place)), ["a.route", "b.route"])   # the list the passes read

    def test_a_board_with_other_ids_than_the_run_alones_is_no_difference(self):
        with Box() as box:
            box.ids = {"a.route"}                                       # KiCad's own item ids: others in every run
            APlantedPass.night(box)
            out = box.place.auto / "load_rows.json"
            code = auto.run_tree(box.place, box.root, ["a.route", "b.place"], "m1", out, 2, False, "K-032", box.say,
                                 sleep=lambda _seconds: None)
            self.assertEqual(code, 0)
            told = auto.read_json(out)
            self.assertEqual({entry["row"]: entry["bytes"] for entry in told["rows"]},
                             {"a.route": "same with ids apart", "b.place": "same bytes"})
            self.assertEqual((told["same_bytes"], told["same_ids_apart"], told["differs"]), (1, ["a.route"], []))
            self.assertEqual(told["clock_rows"], [])
            self.assertEqual(told["quick_rows_untouched"], ["a.route", "b.place"])
            self.assertNotIn("counts", next(entry for entry in told["rows"] if entry["row"] == "a.route"))
            self.assertFalse([job for job in box.jobs_started if job["name"].endswith(".rejudge")])   # nothing to judge

    def test_the_rows_may_come_in_parts_and_one_document_holds_them_all(self):
        with Box() as box:
            APlantedPass.night(box)
            out = box.place.auto / "load_rows.json"
            go = lambda rows: auto.run_tree(box.place, box.root, rows, "m1", out, 2, False, "K-032", box.say,
                                            sleep=lambda _seconds: None)
            self.assertEqual(go(["a.route", "b.place"]), 0)             # the quick rows first
            first = auto.read_json(out)
            self.assertEqual((first["rows_run"], first["quick_rows_not_run"], len(first["parts"])), (2, [], 1))
            self.assertEqual(go(["a.place", "b.route"]), 0)             # ... the others when the runner is free again
            told = auto.read_json(out)
            self.assertEqual(sorted(entry["row"] for entry in told["rows"]), sorted(ROWS))
            self.assertEqual((told["rows_run"], told["same_bytes"], len(told["parts"]), len(set(told["runs"]))), (4, 4, 2, 2))
            self.assertEqual(told["clock_rows"], [])
            started = len(box.jobs_started)
            self.assertEqual(go(["a.place", "b.route"]), 0)             # the same part again: its run is there
            self.assertEqual(len(box.jobs_started), started)
            self.assertEqual(len(auto.read_json(out)["parts"]), 2)

    def test_another_tree_than_the_run_alone_is_refused(self):
        with Box() as box:
            APlantedPass.night(box)
            box.write("pcbx/route/run.py", BASE + b"a line of code more\n")
            code = auto.run_tree(box.place, box.root, ["a.route"], "m1", box.place.auto / "x.json", 2, False, "K-032", box.say,
                                 sleep=lambda _seconds: None)
            self.assertEqual(code, 2)
            self.assertIn("not the same tree and switches", box.lines[-1])
            self.assertFalse(box.jobs_started)


if __name__ == "__main__":
    unittest.main()
