"""
Tests of the benchmark runner bench/run_benchmark.py (v1's tasks K-202 and K-211, INTERFACES 5.9; pcbx v2: K-006 -
the runner is the CHECKER's, talks to tools/swarm.py v2 and acts on memory in no way).

The tests work in a scratch folder under work/CHECKER/bench/tests: results/, the swarm files and the frozen files are
never touched - inside a `Sandbox` every path the runner writes is redirected and its calls of tools/swarm.py go
to a recorder (`FakeSwarm`), so no test sends a heartbeat, takes a queue entry or writes an inbox.
Tests that start KiCad are skipped with `run_tests.py --quick`.
"""
from __future__ import annotations

import contextlib
import hashlib
import importlib.util
import io
import json
import os
import shutil
import subprocess
import sys
import time
import types
import unittest
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from bench import run_benchmark as runner                         # noqa: E402

QUICK = os.environ.get("PCBX_QUICK") == "1"
ALL_ROWS = len(runner.Bench().rows())      # v1's 39 rows and the rows of bench/manifest_v2.json (pcbx v2, K-001)


class FakeSwarm:
    """Stands in for `python tools/swarm.py ...` inside a sandbox: records every call and keeps a benchmark queue
    of its own (written to the sandbox copy of BENCH_QUEUE.json, which the runner reads)."""

    def __init__(self, queue_path: Path):
        self.calls = []
        self.requests = []
        self.queue_path = queue_path

    def add(self, request_id, requested_by="BUILDER-A", label="one change", scope="full", boards=(), status="queued"):
        self.requests.append({"id": request_id, "requested_by": requested_by, "time": "2026-12-01T05:00:00+05:30",
                              "label": label, "what": "what changed", "scope": scope, "boards": list(boards),
                              "status": status, "started": "", "finished": "", "result": "", "total_score": None})
        self._write()

    def _write(self):
        self.queue_path.parent.mkdir(parents=True, exist_ok=True)
        self.queue_path.write_text(json.dumps({"schema": 1, "requests": self.requests}), encoding="utf-8")

    def named(self, command):
        return [call for call in self.calls if call[0] == command]

    def __call__(self, *arguments):
        self.calls.append(tuple(arguments))
        command = arguments[0]
        if command == "bench-next":
            running = [request for request in self.requests if request["status"] == "running"]
            if running:
                return json.dumps({"busy": running[0]["id"]})
            for request in self.requests:
                if request["status"] == "queued":
                    request["status"] = "running"
                    self._write()
                    return json.dumps(request)
            return "null"
        if command == "bench-finish":
            for request in self.requests:
                if request["id"] == arguments[1]:
                    request.update(status=arguments[2], result=arguments[3])
            self._write()
            return "ok"
        return ""


class Sandbox:
    """Redirect every output path of the runner into a scratch folder and its swarm calls to a recorder; restore
    afterwards. A new path constant of the runner must be added to NAMES."""
    NAMES = ("RESULTS", "RUNS", "BASELINE", "JUDGE", "LATEST", "HISTORY", "LOCK", "HOLDOUT_MARKER", "HOLDOUT_RESULTS",
             "HOLDOUT_GO", "HOLDOUT_MANIFEST", "TASKS", "QUEUE", "SCRATCH", "_swarm", "TASK", "ENGINE_SOURCE")

    def __enter__(self) -> Path:
        self.path = ROOT / "work" / "CHECKER" / "bench" / "tests" / f"runner_{uuid.uuid4().hex[:8]}"
        self.saved = {name: getattr(runner, name) for name in self.NAMES}
        results = self.path / "results"
        runner.RESULTS, runner.RUNS = results, results / "runs"
        runner.BASELINE, runner.JUDGE = results / "baseline", results / "judge"
        runner.LATEST, runner.HISTORY = results / "latest.json", results / "history.jsonl"
        runner.LOCK = results / "runs" / "RUNNING.json"
        runner.HOLDOUT_MARKER = self.path / "holdout_final.json"
        runner.HOLDOUT_RESULTS = results / "holdout"
        runner.HOLDOUT_GO = self.path / "HOLDOUT_GO.txt"          # never the real swarm/HOLDOUT_GO.txt
        runner.HOLDOUT_MANIFEST = self.path / "bench" / "holdout" / "manifest.json"      # never the real manifest
        runner.TASKS = self.path / "swarm" / "TASKS.json"          # never the real task list
        runner.QUEUE = self.path / "swarm" / "BENCH_QUEUE.json"    # never the real queue
        runner.SCRATCH = self.path / "scratch"
        runner.TASK = ""                                           # no task id of an earlier test in a heartbeat
        self.swarm = FakeSwarm(runner.QUEUE)
        runner._swarm = self.swarm                                 # never the real tools/swarm.py
        results.mkdir(parents=True)
        return self.path

    def __exit__(self, *_exc):
        for name, value in self.saved.items():
            setattr(runner, name, value)
        shutil.rmtree(self.path, ignore_errors=True)


def quiet(function, *args, **kwargs):
    with contextlib.redirect_stdout(io.StringIO()) as out:
        result = function(*args, **kwargs)
    return result, out.getvalue()


class Selection(unittest.TestCase):
    def test_the_benchmark_is_v1s_39_rows_and_behind_them_the_rows_of_v2(self):
        bench = runner.Bench()
        rows = bench.rows()
        v1 = runner.read_json(runner.MANIFEST)["rows"]
        self.assertEqual((len(v1), sum(1 for row in v1 if row["stage"] == "route"),
                          sum(1 for row in v1 if row["stage"] == "place")), (39, 21, 18))      # v1's manifest stays v1's
        self.assertEqual([row["id"] for row in rows[:39]], [row["id"] for row in v1])          # ... and comes first
        added = runner.read_json(runner.MANIFEST_V2)["rows"]
        self.assertEqual([row["id"] for row in rows[39:]], [row["id"] for row in added])
        self.assertEqual(len({row["id"] for row in rows}), len(rows))                           # no row twice
        for board in ("sensor_board", "tinytapeout_rp2040", "aioc", "cynthion"):                # v1's holdout, seen; new
            self.assertEqual([row["stage"] for row in added if row["board"] == board], ["route", "place"], board)
        self.assertEqual(len(bench.select(stage="route")) + len(bench.select(stage="place")), len(rows))
        self.assertTrue(runner.is_full(bench, rows))
        self.assertFalse(runner.is_full(bench, v1))                       # v1's 39 alone are not the full benchmark
        self.assertFalse(runner.is_full(bench, bench.select(tier=1)))
        self.assertTrue(all(row["tier"] == 1 for row in bench.select(tier=1)))
        with Sandbox():                                                   # the final evaluation has its one manifest
            final = runner.Bench(final_holdout=True)                      # (in a sandbox: never the real holdout paths)
            runner.write_json(final.manifest_path, {"schema": 1, "rows": [{"id": "hold_a.route"}]})
            self.assertEqual([row["id"] for row in final.rows()], ["hold_a.route"])

    def test_the_weakness_report_of_a_run_is_told_the_rows_of_both_manifests(self):
        with Sandbox():
            bench = runner.Bench()
            rows = bench.select(rows="synth_unknown_parts.route,aioc.route")        # one of v1's rows, one of v2's
            original = runner.engine_command
            runner.engine_command = lambda *_args, **_kwargs: [sys.executable, "-c", "print('engine: nothing written')"]
            try:
                summary, text = quiet(runner.benchmark, bench, rows, "t_rows", "two rows", heartbeat=False)
            finally:
                runner.engine_command = original
            self.assertIsNotNone(summary, text)
            run_dir = runner.RUNS / "t_rows"
            self.assertEqual([row["id"] for row in runner.read_json(run_dir / "rows.json")["rows"]],
                             [row["id"] for row in bench.rows()])
            report = runner.read_json(run_dir / "weakness.json")
            self.assertEqual((report["rows_run"], report["rows_total"]), (2, ALL_ROWS))
            self.assertEqual(sorted(entry["row"] for entry in report["rows"]), ["aioc.route", "synth_unknown_parts.route"])

    def test_the_sets_name_every_row_once_and_a_run_can_take_a_set(self):
        bench = runner.Bench()
        sets = runner.read_json(runner.SETS)
        ids = [row["id"] for row in bench.rows()]
        self.assertEqual(sorted(sets["REGRESSION"] + sets["NEW"]), sorted(ids))            # every row is in one of the two
        self.assertFalse(set(sets["REGRESSION"]) & set(sets["NEW"]))
        v1 = [row["id"] for row in runner.read_json(runner.MANIFEST)["rows"]]
        self.assertEqual(sets["REGRESSION"][:39], v1)                                       # v1's rows, then v1's holdout
        self.assertEqual(sets["REGRESSION"][39:], ["sensor_board.route", "sensor_board.place",
                                                   "tinytapeout_rp2040.route", "tinytapeout_rp2040.place"])
        self.assertTrue(set(sets["QUICK"]) <= set(ids))
        self.assertTrue(set(sets["FEATURE"]) <= set(ids) or not sets["FEATURE"])
        self.assertIn("HOLDOUT.md", sets["HOLDOUT"])
        self.assertFalse(any("librevna" in row_id or "bitaxe" in row_id for row_id in ids))
        self.assertEqual([row["id"] for row in bench.row_set("NEW")], sets["NEW"])
        with self.assertRaises(SystemExit):
            bench.row_set("NO_SUCH_SET")
        with self.assertRaises(SystemExit):
            bench.row_set("HOLDOUT")                                      # a text, not rows: nothing to run

    def test_k_108_finals_set_is_every_row_once_and_the_rows_without_a_floor_come_last(self):
        bench = runner.Bench()
        sets = runner.read_json(runner.SETS)
        ids = [row["id"] for row in bench.rows()]
        final = sets["FINAL"]
        self.assertEqual(sorted(final), sorted(ids))                                    # every row of both manifests ...
        self.assertEqual(len(final), len(set(final)))                                   # ... once
        pairs = sets["FINAL_same_night_v1"]                                             # K-108: the rows whose only reference is
        self.assertEqual(len(pairs), 24)                                                # v1.0.0's side of the same night
        self.assertEqual(final[-len(pairs):], pairs)                                    # ... ordered LAST (D-109)
        self.assertTrue(set(pairs) <= set(sets["NEW"]))
        minutes = sets["FINAL_minutes"]
        self.assertEqual(sorted(minutes), sorted(ids))
        for part in (final[:-len(pairs)], pairs):                                       # each part the longest pair first
            self.assertEqual(part, sorted(part, key=lambda row_id: (-minutes[row_id], row_id)))
        self.assertEqual([row["id"] for row in bench.row_set("FINAL")], final)          # `--set FINAL` keeps the set's order
        self.assertFalse(any("librevna" in row_id or "bitaxe" in row_id for row_id in final))

    def test_rows_are_chosen_by_name_and_an_unknown_name_is_an_error(self):
        bench = runner.Bench()
        chosen = bench.select(rows="h743_fc.route, esc_rev1.place")
        self.assertEqual([row["id"] for row in chosen], ["h743_fc.route", "esc_rev1.place"])
        with self.assertRaises(SystemExit):
            bench.select(rows="no_such_board.route")
        self.assertEqual({row["board"] for row in bench.select(boards=["esc_rev1"])}, {"esc_rev1"})

    def test_the_normal_benchmark_never_gets_the_holdout_switches(self):
        os.environ["PCBX_FINAL_HOLDOUT"] = "1"
        try:
            env = runner.Bench().env
        finally:
            del os.environ["PCBX_FINAL_HOLDOUT"]
        self.assertNotIn("PCBX_FINAL_HOLDOUT", env)
        self.assertNotIn("PCBX_BENCH_MANIFEST", env)
        final = runner.Bench(final_holdout=True)
        self.assertEqual(final.env["PCBX_FINAL_HOLDOUT"], "1")
        self.assertTrue(final.env["PCBX_BENCH_MANIFEST"].endswith(os.path.join("bench", "holdout", "manifest.json")))
        self.assertTrue(final.env["PCBX_BASELINE_DIR"].endswith(os.path.join("holdout", "baseline")))


class Commands(unittest.TestCase):
    def row(self, row_id):
        return runner.Bench().select(rows=row_id)[0]

    def test_try_takes_a_switch_or_a_set_of_them_with_commas_and_nothing_else(self):
        with Sandbox():
            seen = []
            original = runner.benchmark

            def recorded(bench, rows, run_id, label, **kwargs):
                seen.append((kwargs.get("try_id"), [row["id"] for row in rows]))
                return {"total_score": 0.0}

            runner.benchmark = recorded
            try:
                for value, expected in (("L-722", 0), ("L-722,L-701", 0), ("L-722, L-701", 2), ("K-501", 2),
                                        ("L-722,", 2), ("L-722;L-701", 2),
                                        ("V2-OUTLINE", 0), ("V2-AREA-PROOF,V2-NUDGE", 0), ("V2-F4-TUNE2,L-722", 0),
                                        ("V2-", 2), ("V2-AREA, V2-NUDGE", 2), ("V3-AREA", 2), ("AREA", 2), ("V2-A", 2),
                                        ("V2-area", 2), ("V2-F4_TUNE", 2), ("V2--AREA", 2)):
                    code, _text = quiet(runner.main, ["run", "--rows", "synth_unknown_parts.route", "--label", "a set",
                                                      "--try", value])
                    self.assertEqual(code, expected, value)
            finally:
                runner.benchmark = original
            self.assertEqual(seen, [(value, ["synth_unknown_parts.route"]) for value in (
                "L-722", "L-722,L-701", "V2-OUTLINE", "V2-AREA-PROOF,V2-NUDGE", "V2-F4-TUNE2,L-722")])
            self.assertEqual(runner.loop_id({"label": "V2-OUTLINE-FP: footprint drawings on Edge.Cuts"}), "V2-OUTLINE-FP")
            self.assertIsNone(runner.loop_id({"label": "about V2-OUTLINE-FP: x"}))      # the switch must lead the label

    def test_a_run_takes_the_rows_of_a_set_and_not_a_set_and_rows_at_once(self):
        with Sandbox():
            seen = []
            original = runner.benchmark
            runner.benchmark = lambda bench, rows, run_id, label, **kwargs: seen.append([row["id"] for row in rows]) or {}
            try:
                sets = runner.read_json(runner.SETS)
                code, _text = quiet(runner.main, ["run", "--label", "the quick set", "--set", "QUICK"])
                self.assertEqual(code, 0)
                code, _text = quiet(runner.main, ["run", "--label", "its route rows", "--set", "QUICK", "--stage", "route"])
                self.assertEqual(code, 0)
                code, text = quiet(runner.main, ["run", "--label", "both", "--set", "QUICK", "--rows", "pw_test1.route"])
                self.assertEqual(code, 2)
                self.assertIn("exclude each other", text)
            finally:
                runner.benchmark = original
            in_order = list(sets["QUICK"])                                 # K-003: the SET's own order, not the manifests'
            self.assertEqual(seen, [in_order, [row_id for row_id in in_order if row_id.endswith(".route")]])
            self.assertEqual(sorted(in_order), sorted(row["id"] for row in runner.Bench().rows() if row["id"] in sets["QUICK"]))

    def test_a_set_runs_in_its_own_order_and_rows_by_name_in_the_manifests(self):
        with Sandbox():
            seen = []
            original, sets_file = runner.benchmark, runner.SETS
            runner.benchmark = lambda bench, rows, run_id, label, **kwargs: seen.append([row["id"] for row in rows]) or {}
            manifest = [row["id"] for row in runner.Bench().rows()]
            turned = [manifest[5], manifest[0], manifest[3], manifest[0]]      # out of order, one row named twice
            runner.SETS = sets_file.parent / "sets_of_a_test.json"
            try:
                runner.write_json(runner.SETS, {"TURNED": turned})
                self.assertEqual([row["id"] for row in runner.Bench().row_set("TURNED")], [manifest[5], manifest[0], manifest[3]])
                code, _text = quiet(runner.main, ["run", "--label", "a set in its own order", "--set", "TURNED"])
                self.assertEqual(code, 0)
                code, _text = quiet(runner.main, ["run", "--label", "the same rows by name", "--rows", ",".join(turned)])
                self.assertEqual(code, 0)
                runner.write_json(runner.SETS, {"TURNED": turned + ["no_such_board.route"]})
                with self.assertRaises(SystemExit):
                    runner.Bench().row_set("TURNED")
            finally:
                runner.benchmark = original
                runner.SETS.unlink()
                runner.SETS = sets_file
            self.assertEqual(seen, [[manifest[5], manifest[0], manifest[3]], [manifest[0], manifest[3], manifest[5]]])

    def test_route_rows_run_route_and_place_rows_run_all_with_the_limit_of_the_row(self):
        with Sandbox() as box:
            route = self.row("public_devobordo.route")
            in_dir = box / "in"
            runner.copy_stage(route, in_dir)
            command = runner.engine_command(route, in_dir, box / "out", "freerouting", 7)
            self.assertEqual(command[1:4], ["-m", "pcbx", "route"])
            self.assertTrue(command[4].endswith("devboard.kicad_pro"))
            self.assertEqual(command[command.index("--time-limit") + 1], "600")
            self.assertEqual(command[command.index("--backend") + 1], "freerouting")
            self.assertEqual(command[command.index("--seed") + 1], "7")
            place = self.row("public_devobordo.place")
            command = runner.engine_command(place, in_dir, box / "out", "freerouting", None)
            self.assertEqual(command[1:4], ["-m", "pcbx", "all"])
            self.assertEqual(command[command.index("--time-limit") + 1], "1200")
            self.assertNotIn("--backend", command)

    def test_a_stage_folder_without_a_project_file_gets_the_board_file(self):
        with Sandbox() as box:
            row = self.row("synth_unknown_parts.route")
            board = runner.copy_stage(row, box / "in")
            self.assertTrue(board.is_file())
            command = runner.engine_command(row, box / "in", box / "out", None, None)
            self.assertTrue(command[4].endswith("synth_unknown_parts.kicad_pcb"))

    def test_the_copy_of_the_stage_folder_is_complete_and_the_frozen_folder_is_untouched(self):
        with Sandbox() as box:
            row = self.row("h743_fc.route")
            source = (ROOT / row["input"]).parent
            before = sorted((p.relative_to(source).as_posix(), p.stat().st_size, p.stat().st_mtime_ns)
                            for p in source.rglob("*") if p.is_file())
            runner.copy_stage(row, box / "in")
            copied = sorted(p.relative_to(box / "in").as_posix() for p in (box / "in").rglob("*") if p.is_file())
            self.assertEqual(copied, [name for name, _size, _time in before])
            after = sorted((p.relative_to(source).as_posix(), p.stat().st_size, p.stat().st_mtime_ns)
                           for p in source.rglob("*") if p.is_file())
            self.assertEqual(before, after)

    def test_the_check_runs_only_with_frozen_judge_inputs(self):
        with Sandbox() as box:
            bench, row = runner.Bench(), self.row("esc_rev1.route")
            board, out = box / "out" / "x.kicad_pcb", box / "out"
            self.assertIsNone(runner.check_command(bench, row, board, out, box / "in.kicad_pcb", "pcbx"))
            judge = runner.JUDGE / "esc_rev1"
            judge.mkdir(parents=True)
            (judge / "classes.json").write_text("{}", encoding="utf-8")
            self.assertIsNone(runner.check_command(bench, row, board, out, None, "pcbx"))       # currents missing
            (judge / "currents.json").write_text("{}", encoding="utf-8")
            command = runner.check_command(bench, row, board, out, box / "in.kicad_pcb", "pcbx")
            self.assertEqual(command[1:4], ["-m", "pcbx", "check"])
            self.assertEqual(command[command.index("--classes") + 1], str(judge / "classes.json"))
            self.assertEqual(command[command.index("--currents") + 1], str(judge / "currents.json"))
            self.assertEqual(command[command.index("--before") + 1], str(box / "in.kicad_pcb"))
            self.assertNotIn("--reference", command)                     # no human check.json yet
            reference = runner.BASELINE / "esc_rev1.route" / "check.json"
            reference.parent.mkdir(parents=True)
            reference.write_text("{}", encoding="utf-8")
            command = runner.check_command(bench, row, board, out, box / "in.kicad_pcb", "pcbx.checker")
            self.assertEqual(command[1:3], ["-m", "pcbx.checker"])
            self.assertEqual(command[command.index("--reference") + 1], str(reference))
            human = runner.check_command(bench, row, board, out, None, "pcbx")
            self.assertNotIn("--reference", human)                       # the human original is its own reference
            self.assertNotIn("--before", human)

    def test_the_score_commands_are_those_of_the_frozen_script(self):
        row = self.row("esc_rev1.route")
        command = runner.score_command(row, Path("b.kicad_pcb"), Path("c.json"), 12.34, Path("s.json"), human=False)
        self.assertEqual(command[2:], ["row", "esc_rev1.route", "--board", "b.kicad_pcb", "--seconds", "12.3",
                                       "--check", "c.json", "--out", "s.json"])
        command = runner.score_command(row, Path("b.kicad_pcb"), None, None, Path("s.json"), human=True)
        self.assertEqual(command[2:], ["human", "esc_rev1.route", "--out", "s.json"])
        self.assertTrue(command[1].endswith("score.py"))


class Processes(unittest.TestCase):
    def test_a_process_is_ended_at_its_limit_with_its_children(self):
        with Sandbox() as box:
            log = box / "log.txt"
            child = "import subprocess, sys, time; subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)']); time.sleep(60)"
            started = time.time()
            facts = {}
            code, seconds, ended = runner.run_logged([sys.executable, "-c", child], log, "sleeper", 2.0, dict(os.environ),
                                                     facts=facts)
            self.assertTrue(ended)
            self.assertIsNone(code)
            self.assertLess(time.time() - started, 30)
            self.assertIn("ENDED at the time limit", log.read_text(encoding="utf-8"))
            # what was still running below it is named: the first clue to a row that hangs in a child (CASE-046)
            self.assertIn("python.exe", facts["alive_at_limit"])
            self.assertRegex(log.read_text(encoding="utf-8"), r"still running below it: .*python\.exe")

    @unittest.skipUnless(os.name == "nt", "the crash of native code as Windows reports it")
    def test_a_step_that_dies_in_native_code_leaves_its_python_stack_in_the_log(self):
        with Sandbox() as box:
            bench, log = runner.Bench(), box / "log.txt"
            self.assertEqual(bench.env["PYTHONFAULTHANDLER"], "1")        # every step of a row is started with it
            crash = "import ctypes\ndef search_kernel():\n    ctypes.string_at(0)\nsearch_kernel()"
            code, _seconds, ended = runner.run_logged([sys.executable, "-c", crash], log, "pcbx route", 60.0, bench.env)
            text = log.read_text(encoding="utf-8")
            self.assertFalse(ended)
            self.assertNotEqual(code, 0)                                  # 0xC0000005: an access violation
            self.assertIn("access violation", text)                      # faulthandler says what it was ...
            self.assertIn("search_kernel", text)                         # ... and where the Python code stood

    def test_a_row_that_is_ended_at_its_limit_says_what_was_still_running(self):
        with Sandbox():
            bench, row = runner.Bench(), one_row("synth_unknown_parts.route")
            saved = (runner.engine_command, runner.GRACE_S)
            runner.engine_command = lambda *_args, **_kwargs: [sys.executable, "-c", "import time; time.sleep(60)"]
            runner.GRACE_S = 3 - row["time_limit_s"]                      # the row is ended after 3 s instead of 660 s
            try:
                record = runner.run_row(bench, runner.RUNS / "t12", row)
            finally:
                runner.engine_command, runner.GRACE_S = saved
            self.assertEqual((record["exit_code"], record["ended_at_limit"], record["board"]), (None, True, False))
            self.assertIsInstance(record["alive_at_limit"], list)
            self.assertFalse(record["over_limit"])                        # 3 s is not over the row's 600 s

    def test_output_is_logged_by_its_tail_only(self):
        with Sandbox() as box:
            log = box / "log.txt"
            code, _seconds, ended = runner.run_logged(
                [sys.executable, "-c", "print('x' * 100000); print('the end')"], log, "talker", 60, dict(os.environ))
            self.assertEqual((code, ended), (0, False))
            text = log.read_text(encoding="utf-8")
            self.assertIn("the end", text)
            self.assertLess(len(text), runner.LOG_TAIL + 600)

    def test_every_step_the_runner_starts_is_written_down(self):
        # the owner's rule of 2026-12-02 09:13: one line per process at its start - the time, its id, the id of the
        # process that started it, what it is, its command line (the format of pcbx.kicad.note_pid) - and the step
        # itself gets the name of the file, so that the engine and the judge write their KiCad jobs into it too
        with Sandbox() as box:
            log, pids = box / "log.txt", box / "pids.txt"
            env = dict(os.environ)
            env[runner.PIDS_ENV] = str(pids)
            child = "import os; print('FILE=' + os.environ.get('PCBX_PIDS_FILE', 'not set'))"
            code, _seconds, ended = runner.run_logged([sys.executable, "-c", child], log, "pcbx route", 60.0, env)
            self.assertEqual((code, ended), (0, False))
            lines = pids.read_text(encoding="utf-8").splitlines()
            self.assertEqual(len(lines), 1)
            stamp, pid, parent, what, command = lines[0].split("\t")
            self.assertRegex(stamp, r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d$")
            self.assertGreater(int(pid), 0)
            self.assertEqual(int(parent), os.getpid())
            self.assertEqual(what, "pcbx route")
            self.assertIn("import os", command)
            self.assertIn(f"FILE={pids}", log.read_text(encoding="utf-8"))

    def test_a_step_of_a_row_is_written_down_with_its_row(self):
        with Sandbox() as box:
            bench, row = runner.Bench(), one_row("synth_unknown_parts.route")
            # no name from outside: the runner names its own file (in a sandbox: the sandbox's scratch folder)
            self.assertTrue(bench.env[runner.PIDS_ENV].endswith("pids.txt"))
            pids = box / "pids.txt"
            bench.env[runner.PIDS_ENV] = str(pids)
            saved = runner.engine_command
            runner.engine_command = lambda *_args, **_kwargs: [sys.executable, "-c", "print('nothing routed')"]
            try:
                runner.run_row(bench, runner.RUNS / "t13", row)
            finally:
                runner.engine_command = saved
            lines = [line.split("\t") for line in pids.read_text(encoding="utf-8").splitlines()]
            self.assertTrue(lines)
            self.assertTrue(all(len(line) == 5 and int(line[2]) == os.getpid() for line in lines))
            self.assertTrue(all(line[3].startswith("synth_unknown_parts.route: ") for line in lines), lines)

    def test_a_pids_file_that_cannot_be_written_stops_no_step(self):
        with Sandbox() as box:
            log = box / "log.txt"
            env = dict(os.environ)
            env[runner.PIDS_ENV] = str(box / "no such folder" / "pids.txt")
            code, _seconds, ended = runner.run_logged([sys.executable, "-c", "print('fine')"], log, "talker", 60, env)
            self.assertEqual((code, ended), (0, False))
            env.pop(runner.PIDS_ENV)                                       # and without the name nothing is written
            code, _seconds, ended = runner.run_logged([sys.executable, "-c", "print('fine')"], log, "talker", 60, env)
            self.assertEqual((code, ended), (0, False))
            self.assertFalse((box / "pids.txt").exists())

    @unittest.skipUnless(os.name == "nt", "a Windows job object")
    def test_what_a_step_started_ends_with_it_at_the_limit(self):
        # D-209: a step sits in a job object of its own from before its first instruction (start_in_job), so the real
        # interpreter the venv's launcher starts and everything below it end with the step - nothing is looked up.
        # The grandchild says that it lives by writing; after the end of the step it writes no more.
        with Sandbox() as box:
            log, beat = box / "log.txt", box / "beat.txt"
            grandchild = ("import sys, time\n"
                          "while True:\n"
                          "    open(sys.argv[1], 'a').write('x')\n"
                          "    time.sleep(0.1)\n")
            child = ("import subprocess, sys, time\n"
                     f"subprocess.Popen([sys.executable, '-c', {grandchild!r}, sys.argv[1]])\n"
                     "time.sleep(60)\n")
            code, _seconds, ended = runner.run_logged([sys.executable, "-c", child, str(beat)], log, "sleeper", 4.0,
                                                     dict(os.environ))
            self.assertTrue(ended)
            self.assertIsNone(code)
            time.sleep(1.0)
            written = beat.stat().st_size
            self.assertGreater(written, 0)                                # the grandchild did run ...
            time.sleep(1.5)
            self.assertEqual(beat.stat().st_size, written)                # ... and ended with the step

    @unittest.skipUnless(os.name == "nt", "a Windows job object")
    def test_a_step_is_started_in_a_job_of_its_own_and_runs(self):
        process, job = runner.start_in_job([sys.executable, "-c", "print('ran')"], stdout=subprocess.PIPE, text=True)
        try:
            output, _ = process.communicate(timeout=60)
            self.assertIsNotNone(job)
            self.assertEqual((process.returncode, output.strip()), (0, "ran"))
            self.assertFalse(runner.end_child(process, None))             # no job: only the child itself, long gone
        finally:
            runner.close_job(job)

    def test_only_one_benchmark_at_a_time(self):
        with Sandbox():
            runner.acquire_lock("first")
            with self.assertRaises(SystemExit):
                runner.acquire_lock("second")                 # this very process holds the lock and is alive
            runner.release_lock()
            runner.write_json(runner.LOCK, {"run_id": "dead", "pid": 999999, "started": "x"})
            runner.acquire_lock("third")                      # a lock of a process that is gone is taken over
            self.assertEqual(runner.read_json(runner.LOCK)["run_id"], "third")
            runner.release_lock()


class HistoryAndDisk(unittest.TestCase):
    def test_history_lines_and_the_coordinators_decision(self):
        with Sandbox():
            summary = {"time": "2026-12-01T05:00:00+05:30", "total_score": 41.5, "human_total_score": 78.0,
                       "rows_scored": 39, "stage_scores": {"route": 50.0, "place": 31.6}}
            runner.append_history(summary, "BQ-001", "run", "first full run")
            runner.append_history(dict(summary, total_score=43.0), "BQ-002", "run", "one change")
            lines = runner.read_history()
            self.assertEqual([line["run_id"] for line in lines], ["BQ-001", "BQ-002"])
            self.assertEqual(set(lines[0]) >= {"time", "label", "total_score", "kind", "run_id"}, True)
            self.assertEqual(quiet(runner.mark, "BQ-002", "reverted")[0], 0)
            self.assertEqual(quiet(runner.mark, "BQ-404", "kept")[0], 1)
            lines = runner.read_history()
            self.assertEqual((lines[1]["kind"], lines[1]["kept"]), ("reverted", False))
            self.assertEqual(lines[0]["kind"], "run")

    def fake_run(self, run_id, row_id, score, stamp, megabyte=False):
        row_dir = runner.RUNS / run_id / row_id
        (row_dir / "out").mkdir(parents=True)
        (row_dir / "out" / "board.kicad_pcb").write_text("x" * (1000000 if megabyte else 10), encoding="utf-8")
        runner.write_json(row_dir / "score.json", {"row": row_id, "score": score, "time": stamp})
        runner.write_json(row_dir / "row.json", {"row": row_id})
        (row_dir / "log.txt").write_text("log", encoding="utf-8")
        runner.write_json(runner.RUNS / run_id / "summary.json", {"total_score": score})

    def test_clean_keeps_the_best_and_the_latest_run_per_row(self):
        with Sandbox():
            self.fake_run("r1", "a.route", 40.0, "2026-12-01T01:00:00+05:30", megabyte=True)
            self.fake_run("r2", "a.route", 70.0, "2026-12-01T02:00:00+05:30")      # the best
            self.fake_run("r3", "a.route", 55.0, "2026-12-01T03:00:00+05:30", megabyte=True)
            self.fake_run("r4", "a.route", 60.0, "2026-12-01T04:00:00+05:30")      # the latest
            self.fake_run("r1", "b.place", 10.0, "2026-12-01T01:00:00+05:30")      # best and latest of its row
            no_score = runner.RUNS / "r3" / "c.route"
            (no_score / "out").mkdir(parents=True)
            runner.write_json(no_score / "row.json", {"row": "c.route", "scored": False})
            _code, text = quiet(runner.clean, dry_run=True)
            self.assertIn("would free 2.0 MB", text)
            self.assertTrue((runner.RUNS / "r1" / "a.route" / "out").is_dir())
            quiet(runner.clean)
            kept = sorted(p.parent.parent.name + "/" + p.parent.name for p in runner.RUNS.glob("*/*/out"))
            self.assertEqual(kept, ["r1/b.place", "r2/a.route", "r4/a.route"])
            for run_id in ("r1", "r2", "r3", "r4"):                                # the numbers are always kept
                self.assertTrue((runner.RUNS / run_id / "a.route" / "score.json").is_file())
                self.assertTrue((runner.RUNS / run_id / "a.route" / "log.txt").is_file())
                self.assertTrue((runner.RUNS / run_id / "summary.json").is_file())

    def test_clean_never_takes_the_boards_of_the_runs_the_floor_is_made_of(self):
        with Sandbox():
            self.fake_run("floor_x", "a.route", 40.0, "2026-12-01T01:00:00+05:30", megabyte=True)     # neither best nor latest
            self.fake_run("band_1", "a.route", 41.0, "2026-12-01T02:00:00+05:30", megabyte=True)      # a repeat behind a band
            self.fake_run("r2", "a.route", 70.0, "2026-12-01T03:00:00+05:30")                         # the best
            self.fake_run("r3", "a.route", 55.0, "2026-12-01T04:00:00+05:30", megabyte=True)          # neither: goes
            self.fake_run("r4", "a.route", 60.0, "2026-12-01T05:00:00+05:30")                         # the latest
            no_board = runner.RUNS / "floor_x" / "c.place"                           # v1.0.0 left no board: no score
            (no_board / "out").mkdir(parents=True)
            (no_board / "in").mkdir(parents=True)
            runner.write_json(no_board / "row.json", {"row": "c.place", "scored": False})
            runner.write_json(runner.RESULTS / "floor.json", {
                "run": "floor_x", "runs": [{"run": "floor_x"}], "repeats": [{"run": "band_1"}],
                "rows": {"a.route": {"from_run": "floor_x", "band": {"runs": ["floor_x", "band_1"]}},
                         "c.place": {"from_run": "floor_x", "result": False}}})
            self.assertEqual(runner.floor_runs(), {"floor_x", "band_1"})
            _code, text = quiet(runner.clean, dry_run=True)
            self.assertIn("would free 1.0 MB", text)                                 # r3 alone
            quiet(runner.clean)
            kept = sorted(p.parent.parent.name + "/" + p.parent.name for p in runner.RUNS.glob("*/*/out"))
            self.assertEqual(kept, ["band_1/a.route", "floor_x/a.route", "floor_x/c.place", "r2/a.route", "r4/a.route"])
            self.assertTrue((no_board / "in").is_dir())
            (runner.RESULTS / "floor.json").unlink()                                 # without a floor: v1's rule alone
            self.assertEqual(runner.floor_runs(), set())
            quiet(runner.clean)
            kept = sorted(p.parent.parent.name + "/" + p.parent.name for p in runner.RUNS.glob("*/*/out"))
            self.assertEqual(kept, ["r2/a.route", "r4/a.route"])


class FinalHoldout(unittest.TestCase):
    """--final-holdout exists, refuses to run twice - and can NOT be started from a test.

    On 2026-12-01 (v1) an earlier version of these tests patched the task check and thereby started the final
    evaluation by accident (the marker path was a default argument bound at import, so the sandbox did not
    redirect it). Since then: the refusal logic is a pure function that starts nothing (`final_refusal`), the
    work is a separate function that every test here replaces by a recorder, and `final_holdout` refuses any
    process that merely imported the module."""

    def setUp(self):
        self.started = []
        self.execute = runner._final_execute
        runner._final_execute = lambda go, jobs: self.started.append((go, jobs)) or 0
        self.sandbox = Sandbox()
        self.box = self.sandbox.__enter__()

    def tearDown(self):
        runner._final_execute = self.execute
        self.sandbox.__exit__(None, None, None)
        self.assertEqual(self.started, [], "a test must never start the final evaluation")

    def released(self) -> Path:
        """A release file in the sandbox (the real swarm/HOLDOUT_GO.txt is the coordinator's and is never made here)."""
        path = self.box / "released" / "HOLDOUT_GO.txt"
        path.parent.mkdir(exist_ok=True)
        path.write_text("test", encoding="utf-8")
        return path

    def test_the_reasons_to_refuse_in_their_order(self):
        marker, missing, go_file = self.box / "marker.json", self.box / "no_go.txt", self.released()
        words = "go for the final evaluation"
        # 1. not released by the coordinator: nothing else matters
        reason = runner.final_refusal(words, marker=marker, claimed=True, go_file=missing)
        self.assertIn("not released", reason)
        self.assertIn("coordinator", reason)
        self.assertIn("no_go.txt", reason)
        # 2. released, but no words of the go
        self.assertIn("--go", runner.final_refusal("", marker=marker, claimed=True, go_file=go_file))
        self.assertIn("--go", runner.final_refusal("   ", marker=marker, claimed=True, go_file=go_file))
        # 3. released, words given, task not claimed
        self.assertIn("K-105", runner.final_refusal(words, marker=marker, claimed=False, go_file=go_file))
        # everything in place
        self.assertIsNone(runner.final_refusal(words, marker=marker, claimed=True, go_file=go_file))
        self.assertFalse(marker.exists())                                 # asking writes nothing
        self.assertFalse(missing.exists())

    def test_it_refuses_to_run_a_second_time(self):
        marker = self.box / "marker.json"
        runner.write_json(marker, {"started": "2026-12-07T10:00:00+05:30", "go": "go"})
        reason = runner.final_refusal("go again", marker=marker, claimed=True, go_file=self.released())
        self.assertIn("run already", reason)
        self.assertIn("once", reason)
        self.assertIn("2026-12-07T10:00:00+05:30", reason)

    def test_the_paths_are_read_when_called_not_when_imported(self):
        # the sandbox redirected runner.HOLDOUT_MARKER and runner.HOLDOUT_GO: the defaults must follow it
        self.assertIn("not released", runner.final_refusal("go", claimed=True))
        runner.HOLDOUT_GO.write_text("test", encoding="utf-8")
        self.assertIsNone(runner.final_refusal("go", claimed=True))
        runner.write_json(runner.HOLDOUT_MARKER, {"started": "sandbox"})
        self.assertIn("sandbox", runner.final_refusal("go", claimed=True))

    def test_the_real_release_file_and_task_list_are_asked(self):
        real_go, real_tasks = ROOT / "swarm" / "HOLDOUT_GO.txt", ROOT / "swarm" / "TASKS.json"
        self.assertEqual(self.sandbox.saved["HOLDOUT_GO"], real_go)       # what the runner reads outside a test
        self.assertEqual(self.sandbox.saved["TASKS"], real_tasks)
        tasks = (runner.read_json(real_tasks) or {}).get("tasks", [])
        if real_go.exists() or any(task.get("id") == "K-105" and task.get("status") == "claimed" for task in tasks):
            self.skipTest("the final evaluation is released: this test describes the time before it")
        self.assertIn("not released", runner.final_refusal("go", go_file=real_go))
        reason = runner.final_refusal("go", go_file=self.released())      # released (sandbox), task not claimed
        self.assertIn("K-105", reason)
        self.assertIn("claimed by CHECKER ", reason)

    def test_only_a_claim_of_the_final_task_by_the_checker_counts(self):
        def tasks(owner, status, task_id="K-105"):
            runner.write_json(runner.TASKS, {"schema": 2, "tasks": [
                {"id": "K-104", "role": "CHECKER", "status": "claimed", "owner": "CHECKER"},
                {"id": task_id, "role": "CHECKER", "status": status, "owner": owner}]})

        self.assertEqual((runner.ROLE, runner.FINAL_TASK), ("CHECKER", "K-105"))
        self.assertFalse(runner.final_task_claimed())                     # no task list at all
        for owner, status, expected in (("CHECKER-B", "claimed", False),  # v1's name of the role
                                        ("BUILDER-C", "claimed", False),
                                        ("COORDINATOR", "claimed", False),
                                        ("", "todo", False),
                                        ("CHECKER", "done", False),       # finished: it ran already
                                        ("CHECKER", "claimed", True)):
            tasks(owner, status)
            self.assertEqual(runner.final_task_claimed(), expected, (owner, status))
        tasks("CHECKER", "claimed", task_id="K-701")                      # v1's task of the final evaluation
        self.assertFalse(runner.final_task_claimed())
        tasks("CHECKER", "claimed")
        # claimed by the CHECKER, released in the sandbox: nothing refuses - and still nothing may start (tearDown)
        self.assertIsNone(runner.final_refusal("go", go_file=self.released()))
        code, text = quiet(runner.final_holdout, "go")
        self.assertEqual(code, 2)
        self.assertIn("not released", text)                               # the sandbox release file is not there

    def test_a_process_that_imported_the_module_cannot_start_it(self):
        self.assertFalse(runner._STARTED_AS_SCRIPT)
        runner.HOLDOUT_GO.write_text("test", encoding="utf-8")     # the sandbox copy: released ...
        claimed = runner.final_task_claimed
        runner.final_task_claimed = lambda: True                     # ... and the task check out of the way ...
        try:
            code, text = quiet(runner.final_holdout, "go for the final evaluation")
        finally:
            runner.final_task_claimed = claimed
        self.assertEqual(code, 2)                                    # ... it is still refused
        self.assertIn("command line", text)
        self.assertFalse(runner.HOLDOUT_MARKER.exists())

    def test_the_command_line_switch_exists_and_refuses(self):
        code, text = quiet(runner.main, ["--final-holdout", "--go", "go"])
        self.assertEqual(code, 2)
        self.assertIn("not released", text)
        self.assertFalse(runner.HOLDOUT_MARKER.exists())


class FinalRehearsal(unittest.TestCase):
    """K-214: `_final_execute` from its first line to its last, in the sandbox, with every step replaced.

    Nothing real can be reached. The paths of the final evaluation are sandbox paths; the runner's `subprocess` is a
    stand-in that records `run` and refuses `Popen`; `run_logged` and `make_snapshot` are recorders; the two
    'holdout boards' are text files made here. The variable PCBX_FINAL_HOLDOUT is never in the environment of this
    process - every recorder looks - and no process is started at all: the dictionary a real process would be given
    carries the switch, and nobody is given it. `_final_execute` itself refuses an importing process in which one
    of these replacements is missing (`rehearsal_refusal`)."""

    BOARDS = ("hold_a", "hold_b")
    REAL = (ROOT / "boards", ROOT / "bench" / "holdout", ROOT / "results", ROOT / "swarm")

    def setUp(self):
        self.real_files = {"marker": ROOT / "bench" / "results" / "holdout_final.json",
                           "release": ROOT / "swarm" / "HOLDOUT_GO.txt"}
        self.existed = {name: path.exists() for name, path in self.real_files.items()}
        self.sandbox = Sandbox()
        self.box = self.sandbox.__enter__()
        self.saved = {name: getattr(runner, name) for name in ("subprocess", "run_logged", "make_snapshot")}
        self.stand_in = types.SimpleNamespace(run=self.fake_run, Popen=self.no_process,
                                              TimeoutExpired=subprocess.TimeoutExpired, STDOUT=subprocess.STDOUT)
        runner.subprocess = self.stand_in
        runner.run_logged = self.fake_logged
        runner.make_snapshot = self.fake_snapshot
        runner.HOLDOUT_GO.write_text("released in the sandbox", encoding="utf-8")
        self.steps = []               # (what, command, folder it would run in) in the order it happened
        self.judge_exit = {}          # board -> the exit codes of its judge-inputs command, one per try
        self.build_exit = 0
        self.snapshot = None

    def tearDown(self):
        for name, value in self.saved.items():
            setattr(runner, name, value)
        self.sandbox.__exit__(None, None, None)
        self.assertNotIn("PCBX_FINAL_HOLDOUT", os.environ)
        self.assertEqual({name: path.exists() for name, path in self.real_files.items()}, self.existed,
                         "a rehearsal made or removed a real file of the final evaluation")

    # ------------------------------------------------------------------------------------------- the stand-ins
    def no_process(self, *args, **_kwargs):
        raise AssertionError(f"a rehearsal starts no process: {args[:1]}")

    def look(self, what, command, env, folder):
        """Every replaced step: the variable is not in this process, the real process would have got the switch,
        and no argument names a real folder of the benchmark, of the results or of the swarm."""
        self.assertNotIn("PCBX_FINAL_HOLDOUT", os.environ)
        self.assertEqual(env.get("PCBX_FINAL_HOLDOUT"), "1", what)
        self.assertTrue(str(env.get("PCBX_BENCH_MANIFEST")).startswith(str(self.box)), what)
        self.assertTrue(str(env.get("PCBX_BASELINE_DIR")).startswith(str(self.box)), what)
        for part in command:
            if Path(part).is_absolute():
                path = Path(part).resolve()
                for real in self.REAL:
                    self.assertFalse(path == real or real in path.parents, f"{what}: the real path {part}")
        self.steps.append((what, list(command), str(folder) if folder is not None else ""))

    def write_manifest(self):
        rows = []
        for board in self.BOARDS:
            human = self.box / "originals" / board / f"{board}.kicad_pcb"
            human.parent.mkdir(parents=True, exist_ok=True)
            human.write_text(f"(kicad_pcb (human {board}))", encoding="utf-8")
            for stage in ("route", "place"):
                board_file = self.box / "stages" / board / stage / f"{board}.kicad_pcb"
                board_file.parent.mkdir(parents=True, exist_ok=True)
                board_file.write_text(f"(kicad_pcb ({stage} input of {board}))", encoding="utf-8")
                rows.append({"id": f"{board}.{stage}", "board": board, "stage": stage, "tier": 3, "time_limit_s": 600,
                             "input": str(board_file), "reference": str(human),
                             "files": [{"path": str(board_file), "sha256": runner.sha256_of(board_file)}]})
        runner.write_json(runner.HOLDOUT_MANIFEST, {"schema": 1, "rows": rows})

    def fake_run(self, command, **kwargs):
        command = [str(part) for part in command]
        env = kwargs.get("env") or {}
        done = types.SimpleNamespace(returncode=0, stdout="", stderr="")
        if command[1].endswith("make_benchmark.py"):
            self.look("build", command, env, kwargs.get("cwd"))
            self.assertEqual(command[2:], ["--holdout"])
            if self.build_exit == 0:
                self.write_manifest()
            done.returncode, done.stdout = self.build_exit, "2 boards, 4 rows (the sandbox stand-in)"
            return done
        if command[1].endswith("score.py") and command[2] == "total":
            self.look("total", command, env, kwargs.get("cwd"))
            files = [Path(part) for part in command[3:command.index("--label")] if part.endswith("score.json")]
            scores = [runner.read_json(path) for path in files]
            runner.write_json(Path(command[command.index("--out") + 1]), {
                "label": command[command.index("--label") + 1], "note": command[command.index("--note") + 1],
                "total_score": round(sum(score["score"] for score in scores) / max(1, len(scores)), 3),
                "rows": [{"row": score["row"], "score": score["score"], "routed_pct": score["routed_pct"],
                          "drc_errors": score["drc_errors"], "vias": score["vias"]} for score in scores]})
            return done
        raise AssertionError(f"a step of the final evaluation the rehearsal does not replace: {command[:4]}")

    def fake_snapshot(self, target, env, final=False):
        self.look("snapshot", [str(target)], env, target)
        self.assertTrue(final)                         # this run's snapshot - and no other - carries the release
        self.snapshot = Path(target)
        self.snapshot.mkdir(parents=True)
        return {"path": str(target), "files": 3, "megabytes": 0.1, "copies": 1, "stable": True, "taken": runner.now(),
                "parts": {"engine": {"pcbx/engine.py": "e"}, "judge": {"pcbx/checker/judge.py": "j"},
                          "knowledge": {"knowledge/rules.yaml": "k"}, "judge_inputs": {"of/results/judge": "never"}}}

    def fake_logged(self, command, log_path, title, timeout, env, cwd=None, facts=None):
        command = [str(part) for part in command]
        what = "judge inputs" if title.startswith("judge inputs of ") else title
        self.look(what, command, env, cwd)
        Path(log_path).parent.mkdir(parents=True, exist_ok=True)
        with open(log_path, "a", encoding="utf-8") as handle:
            handle.write(f"--- rehearsal: {title}\n")

        def option(name):
            return Path(command[command.index(name) + 1])

        if what == "judge inputs":
            board = title[len("judge inputs of "):]
            self.assertEqual(command[1:5], ["-m", "pcbx.checker.judge", "make",
                                            str(self.box / "originals" / board / f"{board}.kicad_pcb")])
            self.assertEqual(command[5:], ["--name", board, "--out", str(runner.HOLDOUT_RESULTS / "judge" / board)])
            self.assertEqual(Path(cwd), self.snapshot)                  # made by the state the run executes
            self.assertEqual(timeout, runner.JUDGE_MAKE_S)
            codes = self.judge_exit.setdefault(board, [0])
            code = codes.pop(0) if len(codes) > 1 else codes[0]
            if code in (0, 1):
                for name in runner.JUDGE_FILES:
                    runner.write_json(option("--out") / name, {"board": board, "file": name})
                runner.write_json(option("--out") / "judge.json", {
                    "board": board, "pad_differences": 3,
                    "problems": ["net X has none of the eleven classes"] if code == 1 else []})
            return code, 1.5, False
        if title.startswith("check ("):
            self.assertEqual(Path(cwd), self.snapshot)
            runner.write_json(option("--out") / "check.json", {"complete": True})
            return 0, 2.0, False
        if title in ("score human", "score"):
            self.assertIn(command[2], ("human", "row"))
            runner.write_json(option("--out"), fake_score(command[3], score=61.0 if title == "score human" else 43.0,
                                                          check_present="--check" in command))
            return 0, 0.5, False
        if title in ("pcbx route", "pcbx all"):
            self.assertEqual(Path(cwd), self.snapshot)
            self.assertEqual(command[1:4], ["-m", "pcbx", title.split()[1]])
            option("--out").mkdir(parents=True, exist_ok=True)
            (option("--out") / f"{Path(command[4]).stem}.kicad_pcb").write_text("(kicad_pcb (result))", encoding="utf-8")
            return 0, 12.0, False
        raise AssertionError(f"a step of the final evaluation the rehearsal does not replace: {title}")

    def kinds(self):
        return [step[0] for step in self.steps]

    def commands(self, *names):
        return [step[1] for step in self.steps if step[0] in names or step[0].split(" (")[0] in names]

    # ------------------------------------------------------------------------------------------- the rehearsals
    def test_the_whole_final_evaluation_in_its_order(self):
        self.assertIsNone(runner.rehearsal_refusal())
        code, said = quiet(runner._final_execute, "the words of the release", 2)
        self.assertEqual(code, 0, said)
        kinds = self.kinds()
        # inputs built -> ONE state -> the judge inputs of both boards -> the human references -> the rows -> the total
        self.assertEqual(kinds[:4], ["build", "snapshot", "judge inputs", "judge inputs"])
        self.assertEqual(kinds[-1], "total")
        last_human = max(index for index, kind in enumerate(kinds) if kind == "score human")
        first_row = min(index for index, kind in enumerate(kinds) if kind.startswith("pcbx "))
        self.assertLess(last_human, first_row)
        self.assertEqual({kind: kinds.count(kind) for kind in sorted(set(kinds))},
                         {"build": 1, "snapshot": 1, "judge inputs": 2, "check (pcbx)": 8, "score human": 4,
                          "pcbx route": 2, "pcbx all": 2, "score": 4, "total": 1})
        # every judgement used the judge inputs made inside this run; a row is judged against its input and its
        # human reference, a human reference against nothing
        judge_folder, baseline_folder = runner.HOLDOUT_RESULTS / "judge", runner.HOLDOUT_RESULTS / "baseline"
        checks = self.commands("check")
        for command in checks:
            board = Path(command[command.index("--classes") + 1]).parent
            self.assertEqual(board.parent, judge_folder)
            self.assertEqual(Path(command[command.index("--currents") + 1]), board / "currents.json")
        of_rows = [command for command in checks if "--before" in command]
        self.assertEqual(len(of_rows), 4)
        for command in of_rows:
            reference = Path(command[command.index("--reference") + 1])
            self.assertEqual((reference.name, reference.parent.parent), ("check.json", baseline_folder))
        self.assertTrue(all("--check" in command for command in self.commands("score human", "score")))
        # what is kept: the marker, run.json with what was made, the fingerprint of THIS run's judge inputs
        marker = runner.read_json(runner.HOLDOUT_MARKER)
        self.assertEqual(marker["go"], "the words of the release")
        self.assertTrue(marker["started"] and marker["finished"])
        self.assertEqual(marker["baseline_exit"], 0)
        self.assertEqual(marker["judge_inputs"]["made"], list(self.BOARDS))
        self.assertEqual((marker["judge_inputs"]["with_findings"], marker["judge_inputs"]["not_made"]), ([], []))
        self.assertEqual(sorted(row["row"] for row in marker["rows"]),
                         sorted(f"{board}.{stage}" for board in self.BOARDS for stage in ("route", "place")))
        self.assertEqual(marker["total_score"], 43.0)
        run = runner.read_json(runner.HOLDOUT_RESULTS / "runs" / "final" / "run.json")
        self.assertEqual(sorted(run["prepared"]["boards"]), list(self.BOARDS))
        self.assertEqual(run["prepared"]["boards"]["hold_a"]["tries"], 1)
        self.assertEqual(sorted(run["prepared"]["boards"]["hold_a"]["files"]), sorted(runner.JUDGE_FILES))
        self.assertEqual(run["baseline_stale"], [])
        self.assertEqual(run["fingerprint_start"]["judge_inputs"]["files"], 12)       # six files per board, made here
        self.assertEqual(run["fingerprint_end"]["judge_inputs"], run["fingerprint_start"]["judge_inputs"])
        self.assertEqual(run["parts_changed"], [])
        stamps = runner.read_json(baseline_folder / "baseline.json")["rows"]
        self.assertEqual(len(stamps), 4)
        self.assertTrue(all(stamp["check"] and stamp["input_files"] == 6 for stamp in stamps.values()))
        # the heartbeats name the task; the final run is neither "latest" nor a line of the history
        beats = self.sandbox.swarm.named("heartbeat")
        self.assertTrue(beats)
        self.assertTrue(all(call[2].startswith("K-105: ") for call in beats), beats)
        self.assertEqual(runner.TASK, "")
        self.assertFalse(runner.LATEST.exists() or runner.HISTORY.exists() or runner.LOCK.exists())
        self.assertFalse(self.snapshot.exists())                         # the state of the run is deleted
        self.assertFalse((runner.HOLDOUT_RESULTS / "runs" / "final" / "weakness.md").exists())

    def test_a_board_whose_judge_inputs_cannot_be_made_keeps_its_rows_and_is_named(self):
        self.judge_exit["hold_b"] = [2]
        code, said = quiet(runner._final_execute, "go", 1)
        self.assertEqual(code, 0, said)
        self.assertIn("NO JUDGE INPUTS for hold_b", said)
        self.assertIn("NOT MADE (exit code 2, 2 tries)", said)
        made = [command[command.index("--name") + 1] for command in self.commands("judge inputs")]
        self.assertEqual(made, ["hold_a", "hold_b", "hold_b"])            # tried once more, then left
        marker = runner.read_json(runner.HOLDOUT_MARKER)
        self.assertEqual((marker["judge_inputs"]["made"], marker["judge_inputs"]["not_made"]), (["hold_a"], ["hold_b"]))
        self.assertEqual(len(marker["rows"]), 4)                          # its rows ran and were scored
        checks = self.commands("check")
        self.assertEqual(len(checks), 4)                                  # hold_a: two references, two rows
        self.assertTrue(all(Path(command[command.index("--classes") + 1]).parent.name == "hold_a" for command in checks))
        with_check = {command[3]: "--check" in command for command in self.commands("score human", "score")}
        self.assertEqual(with_check, {"hold_a.route": True, "hold_a.place": True,
                                      "hold_b.route": False, "hold_b.place": False})
        self.assertFalse((runner.HOLDOUT_RESULTS / "judge" / "hold_b").exists())

    def test_judge_inputs_with_findings_are_used_and_a_second_try_counts(self):
        self.judge_exit["hold_a"] = [1]                                   # made, with findings in judge.json
        self.judge_exit["hold_b"] = [2, 0]                                # not made, then made
        code, said = quiet(runner._final_execute, "go", 1)
        self.assertEqual(code, 0, said)
        self.assertIn("made WITH FINDINGS (exit code 1, 1 problems", said)
        marker = runner.read_json(runner.HOLDOUT_MARKER)
        self.assertEqual(marker["judge_inputs"]["made"], ["hold_a", "hold_b"])
        self.assertEqual((marker["judge_inputs"]["with_findings"], marker["judge_inputs"]["not_made"]), (["hold_a"], []))
        prepared = runner.read_json(runner.HOLDOUT_RESULTS / "runs" / "final" / "run.json")["prepared"]["boards"]
        self.assertEqual(prepared["hold_a"]["first_problems"], ["net X has none of the eleven classes"])
        self.assertEqual((prepared["hold_b"]["tries"], prepared["hold_b"]["exit_code"]), (2, 0))
        self.assertEqual(len(self.commands("check")), 8)                  # both boards are judged with a check.json

    def test_no_inputs_built_ends_it_before_any_state_is_made(self):
        self.build_exit = 1
        code, _said = quiet(runner._final_execute, "go", 1)
        self.assertEqual(code, 1)
        self.assertEqual(self.kinds(), ["build"])
        marker = runner.read_json(runner.HOLDOUT_MARKER)
        self.assertIn("no inputs were built", marker["result"])
        self.assertTrue(marker["finished"])
        self.assertIn("run already", runner.final_refusal("go", claimed=True))      # and it does not start again

    def test_an_importing_process_without_every_replacement_is_refused_before_anything_is_written(self):
        cases = (("subprocess", self.saved["subprocess"], "can start processes"),
                 ("run_logged", self.saved["run_logged"], "were not replaced"),
                 ("make_snapshot", self.saved["make_snapshot"], "were not replaced"),
                 ("HOLDOUT_MARKER", self.sandbox.saved["HOLDOUT_MARKER"], "HOLDOUT_MARKER is the real path"),
                 ("HOLDOUT_MANIFEST", self.sandbox.saved["HOLDOUT_MANIFEST"], "HOLDOUT_MANIFEST is the real path"),
                 ("HOLDOUT_GO", self.sandbox.saved["HOLDOUT_GO"], "HOLDOUT_GO is the real path"),
                 ("HOLDOUT_RESULTS", self.sandbox.saved["HOLDOUT_RESULTS"], "HOLDOUT_RESULTS is the real path"),
                 ("HOLDOUT_RESULTS", ROOT / "results" / "holdout" / "x", "lies in a real folder"),
                 ("SCRATCH", self.sandbox.saved["SCRATCH"], "SCRATCH is the real path"),
                 ("RUNS", self.sandbox.saved["RUNS"], "RUNS is the real path"))
        for name, real, words in cases:
            sandboxed = getattr(runner, name)
            setattr(runner, name, real)
            try:
                reason = runner.rehearsal_refusal()                       # asks and compares: starts and writes nothing
            finally:
                setattr(runner, name, sandboxed)
            self.assertIn(words, str(reason), name)
        runner.subprocess = self.saved["subprocess"]                     # one replacement missing, the paths sandboxed:
        try:
            with self.assertRaises(RuntimeError) as refused:
                runner._final_execute("go", 1)
        finally:
            runner.subprocess = self.stand_in
        self.assertIn("not rehearsed here", str(refused.exception))
        self.assertEqual(self.steps, [])
        self.assertFalse(runner.HOLDOUT_MARKER.exists())                  # not even the marker was written
        self.assertIsNone(runner.rehearsal_refusal())                     # with everything replaced it may run



class NoRehearsalOutsideASandbox(unittest.TestCase):
    def test_the_runner_as_a_test_process_imports_it_may_not_rehearse(self):
        # asks and compares only; `_final_execute` is NOT called here - outside a sandbox it is never called at all
        self.assertIn("HOLDOUT_MARKER is the real path", runner.rehearsal_refusal())


def one_row(row_id):
    return runner.Bench().select(rows=row_id)[0]


def fake_score(row_id, score=50.0, routed=100.0, drc=0, **more):
    """A score.json with the fields `bench/score.py total` and `compare` read."""
    data = {"row": row_id, "score": score, "routed_pct": routed, "placed_pct": 100.0, "unconnected": 0,
            "drc_errors": drc, "vias": 10, "engineering_score": None, "critical_total": 0, "critical_passed": 0,
            "time_s": 5.0, "invalid": [], "hard_rule_breaks": 0, "over_time": False, "per_check": {},
            "human": {"score": 70.0, "routed_pct": 100.0, "drc_errors": 0, "vias": 8, "engineering_score": None}}
    data.update(more)
    return data


def write_fake_run(run_id, scores, jobs=1, records=None, label="a run", extra=None):
    """A run folder as the runner leaves it: the given score.json files, the frozen script's summary of them, and a
    run.json. Returns the summary."""
    bench = runner.Bench()
    run_dir = runner.RUNS / run_id
    run_dir.mkdir(parents=True, exist_ok=True)                            # as benchmark() does, also with no score
    for row_id, data in scores.items():
        runner.write_json(run_dir / row_id / "score.json", data)
    summary, _text = quiet(runner.total, bench, run_dir, label, "", False)
    runner.write_json(run_dir / "run.json", dict({"run_id": run_id, "jobs": jobs, "backend": None, "dry_run": False,
                                                  "seconds": 600.0, "records": records or {}}, **(extra or {})))
    return summary


class Role(unittest.TestCase):
    """pcbx v2 (K-006): the runner belongs to the CHECKER - in its heartbeat, in its messages, in the check of the
    final task - and it talks to tools/swarm.py v2 (v1's task K-211 said the same of CHECKER-B and v1's tool)."""

    def swarm_tool(self):
        spec = importlib.util.spec_from_file_location("swarm_tool", ROOT / "tools" / "swarm.py")
        swarm = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(swarm)                                    # constants and its parser; it writes nothing
        return swarm

    def test_the_runner_is_the_checker_as_the_swarm_knows_it(self):
        swarm = self.swarm_tool()
        self.assertEqual(runner.ROLE, "CHECKER")
        self.assertEqual(swarm.BENCH_ROLE, runner.ROLE)                   # whose timed runs and whose queue it is
        self.assertIn(runner.ROLE, swarm.ROLES)
        source = (ROOT / "bench" / "run_benchmark.py").read_text(encoding="utf-8")
        self.assertNotIn('"CHECKER-B"', source)                           # no call under v1's name is left
        self.assertNotIn("checker-b" + '"', source)                       # ... and no scratch folder of v1
        self.assertEqual(runner.SCRATCH, ROOT / "work" / "CHECKER" / "bench")
        self.assertNotIn("tools/job.py", source)                          # v1's job tool is gone: jobs are `swarm.py job`
        self.assertNotIn('"job.py"', source)

    def test_the_four_calls_of_the_runner_are_commands_the_v2_swarm_tool_takes(self):
        """What the runner sends - `heartbeat ROLE text --runner`, `send TO FROM text`, `bench-next`,
        `bench-finish ID done|failed result [--score X]` - against the v2 tool's own description: its help text
        names each of them. (Its parser is exercised with the real tool by tests/test_swarm_v2.py.)"""
        swarm = self.swarm_tool()
        text = swarm.__doc__
        for words in ("heartbeat ROLE", "[--runner]", "send TO FROM", "bench-next [ROLE]",
                      'bench-finish ID done|failed "result" [--score X]'):
            self.assertIn(words, text)
        source = (ROOT / "bench" / "run_benchmark.py").read_text(encoding="utf-8")
        calls = sorted(set(__import__("re").findall(r'_swarm\("([a-z-]+)"', source)))
        self.assertEqual(calls, ["bench-finish", "bench-next", "heartbeat", "send"])       # these four and no other
        self.assertIn('_swarm("heartbeat", ROLE, text[:160], "--runner")', source)
        self.assertIn('_swarm("send", to, ROLE, text[:1450])', source)

    def test_every_process_the_runner_starts_has_its_stdin_closed(self):
        """Swarm rule 2.5: hidden AND stdin closed - without the second v1's engine can hang for ever."""
        source = (ROOT / "bench" / "run_benchmark.py").read_text(encoding="utf-8")
        self.assertIs(runner.NO_INPUT, subprocess.DEVNULL)
        starts = source.count("subprocess.run(") + source.count("start_in_job(command, cwd=")
        self.assertEqual(starts, 8)                                        # 7 short calls and the steps of the rows
        self.assertEqual(source.count("stdin=NO_INPUT"), starts)
        with Sandbox() as box:                                             # a step that reads its stdin gets its end
            log = box / "log.txt"
            code, _seconds, ended = runner.run_logged(
                [sys.executable, "-c", "import sys; print('read %d characters' % len(sys.stdin.read()))"], log, "reader",
                60.0, dict(os.environ))
            self.assertEqual((code, ended), (0, False))
            self.assertIn("read 0 characters", log.read_text(encoding="utf-8"))

    def test_the_heartbeat_names_the_checker_and_keeps_beating_while_a_job_runs(self):
        sandbox = Sandbox()
        with sandbox:
            saved, runner.HEARTBEAT_S = runner.HEARTBEAT_S, 0.05
            try:
                with runner.Beat(lambda: "benchmark BQ-001: 1/39 rows done, running h743_fc.place"):
                    time.sleep(0.6)                                       # one row that takes "long"
            finally:
                runner.HEARTBEAT_S = saved
            beats = sandbox.swarm.named("heartbeat")
            self.assertGreaterEqual(len(beats), 3)                        # at once, and again and again
            self.assertEqual({call[1] for call in beats}, {"CHECKER"})
            self.assertEqual({call[3] for call in beats}, {"--runner"})   # a runner's beat, never the chat's own
            self.assertEqual(beats[0][2], "benchmark BQ-001: 1/39 rows done, running h743_fc.place")
            time.sleep(0.2)
            self.assertEqual(len(sandbox.swarm.named("heartbeat")), len(beats))      # it stops with the job

    def test_the_default_interval_is_inside_the_ten_minute_rule(self):
        self.assertLessEqual(runner.HEARTBEAT_S, 600)
        self.assertGreaterEqual(runner.HEARTBEAT_S, 60)

    def test_a_heartbeat_begins_with_the_task_or_the_request_the_job_works_for(self):
        sandbox = Sandbox()
        with sandbox:                                                     # owner's rule of 2026-12-01 06:00
            with runner.Beat("human baseline: 1/39 rows judged"):
                pass
            with runner.Beat("benchmark 4/39 rows done", prefix="BQ-007"):
                pass
            with runner.Beat("BQ-007: benchmark 5/39 rows done", prefix="BQ-007"):
                pass
            runner.TASK = "K-301"                                         # `run --task K-301`: a run of my own
            with runner.Beat("benchmark 3/21 rows done (run route_own)", prefix="route_own"):
                pass
            self.assertEqual([call[2] for call in sandbox.swarm.named("heartbeat")],
                             ["human baseline: 1/39 rows judged", "BQ-007: benchmark 4/39 rows done",
                              "BQ-007: benchmark 5/39 rows done", "K-301: benchmark 3/21 rows done (run route_own)"])
            code, text = quiet(runner.main, ["rejudge", "no_such_run", "--task", "K-213"])
            self.assertEqual((code, runner.TASK), (2, "K-213"))
            self.assertIn("no run no_such_run", text)
        self.assertEqual(runner.TASK, "")                                 # restored with the sandbox

    def test_a_heartbeat_that_fails_never_ends_a_job_and_a_disabled_one_is_silent(self):
        sandbox = Sandbox()
        with sandbox:
            def broken(*_arguments):
                raise OSError("swarm/HEARTBEAT.json is locked")
            runner._swarm = broken
            with runner.Beat("a job") as beat:
                pass
            self.assertEqual(beat.count, 0)
            runner._swarm = sandbox.swarm
            with runner.Beat("a job", enabled=False):
                pass
            self.assertEqual(sandbox.swarm.calls, [])

    def test_a_benchmark_run_sends_its_heartbeat_as_the_checker(self):
        sandbox = Sandbox()
        with sandbox:
            bench = runner.Bench()
            rows = bench.select(rows="synth_unknown_parts.route")
            original = runner.engine_command
            runner.engine_command = lambda *_args, **_kwargs: [sys.executable, "-c", "print('engine: nothing written')"]
            try:
                summary, text = quiet(runner.benchmark, bench, rows, "t3", "an engine that writes nothing")
            finally:
                runner.engine_command = original
            self.assertIsNotNone(summary, text)
            beats = sandbox.swarm.named("heartbeat")
            self.assertGreaterEqual(len(beats), 1)
            self.assertEqual(beats[0][1], "CHECKER")
            self.assertTrue(beats[0][2].startswith("t3: benchmark 0/1 rows done"), beats[0][2])    # the id comes first
            run = runner.read_json(runner.RUNS / "t3" / "run.json")
            self.assertEqual((run["role"], run["jobs"]), ("CHECKER", 1))
            self.assertEqual([line for line in text.splitlines() if line.startswith("PROGRESS ")],
                             ["PROGRESS 0/1 rows", "PROGRESS 1/1 rows"])   # the job's log: where the run stands
            self.assertIn("jobs 1", summary["note"])                      # what the run was measured with
            self.assertEqual(set(run["fingerprint_start"]), {"engine", "judge", "knowledge", "judge_inputs"})
            self.assertEqual(run["fingerprint_end"]["engine"]["sha256"][:12] in summary["note"], True)


class Inputs(unittest.TestCase):
    """The engine works on a copy of its own (HR-OUT-01); the judge compares with the frozen input, always."""

    def test_changed_removed_and_added_files_of_the_input_copy_are_found(self):
        with Sandbox() as box:
            row = one_row("synth_led_2layer.route")
            board = runner.copy_stage(row, box / "in")
            self.assertEqual(runner.input_changes(row, box / "in"), [])
            with open(board, "ab") as handle:
                handle.write(b"\n")
            (box / "in" / "beside.txt").write_text("x", encoding="utf-8")
            self.assertEqual(runner.input_changes(row, box / "in"),
                             ["changed: synth_led_2layer.kicad_pcb", "added: beside.txt"])
            board.unlink()
            self.assertEqual(runner.input_changes(row, box / "in"),
                             ["removed: synth_led_2layer.kicad_pcb", "added: beside.txt"])

    def test_every_row_lists_every_file_of_its_stage_folder(self):
        for row in runner.Bench().rows():                                 # else an untouched copy would "change"
            stage = (ROOT / row["input"]).parent
            listed = sorted(Path(item["path"]).as_posix() for item in row["files"])
            present = sorted(path.relative_to(ROOT).as_posix() for path in stage.rglob("*") if path.is_file())
            self.assertEqual(listed, present, row["id"])

    def test_an_engine_that_touches_its_input_is_recorded_and_the_input_is_restored(self):
        with Sandbox():
            bench, row = runner.Bench(), one_row("synth_unknown_parts.route")
            meddle = ("import pathlib, sys; board = pathlib.Path(sys.argv[1]); "
                      "board.write_bytes(board.read_bytes() + b'\\n'); (board.parent / 'beside.txt').write_text('x')")
            original = runner.engine_command
            runner.engine_command = lambda row, in_dir, out_dir, backend, seed: [
                sys.executable, "-c", meddle, str(in_dir / Path(row["input"]).name)]
            try:
                record = runner.run_row(bench, runner.RUNS / "t4", row, keep_work=True)
            finally:
                runner.engine_command = original
            self.assertEqual(record["input_changed"], ["changed: synth_unknown_parts.kicad_pcb", "added: beside.txt"])
            self.assertEqual((record["board"], record["scored"]), (False, False))
            row_dir = runner.RUNS / "t4" / row["id"]
            restored = row_dir / "in" / "synth_unknown_parts.kicad_pcb"
            self.assertEqual(hashlib.sha256(restored.read_bytes()).hexdigest(), row["input_sha256"])
            self.assertFalse((row_dir / "in" / "beside.txt").exists())
            self.assertIn("HR-OUT-01", (row_dir / "log.txt").read_text(encoding="utf-8"))
            self.assertEqual(runner.read_json(row_dir / "row.json")["input_changed"], record["input_changed"])

    def test_a_result_refused_by_the_gate_is_recorded_with_its_reason(self):
        with Sandbox():
            bench, row = runner.Bench(), one_row("synth_unknown_parts.route")
            refuse = ("import pathlib, sys; out = pathlib.Path(sys.argv[1]); out.mkdir(parents=True, exist_ok=True); "
                      "(out / 'REFUSED.md').write_text('# REFUSED\\n\\nHR-MFG-01: a via of 0.30 mm on /SDA'); sys.exit(3)")
            original = runner.engine_command
            runner.engine_command = lambda row, in_dir, out_dir, backend, seed: [
                sys.executable, "-c", refuse, str(out_dir)]
            try:
                record = runner.run_row(bench, runner.RUNS / "t5", row)
            finally:
                runner.engine_command = original
            self.assertEqual((record["exit_code"], record["board"], record["scored"]), (3, False, False))
            self.assertEqual(record["refused"], "# REFUSED HR-MFG-01: a via of 0.30 mm on /SDA")
            self.assertNotIn("input_changed", record)
            self.assertFalse((runner.RUNS / "t5" / row["id"] / "score.json").exists())      # no board: counts 0


class Fingerprints(unittest.TestCase):
    """What a run measured: the files of the engine, the judge, the knowledge base and the judge inputs."""

    def tree(self, box: Path) -> Path:
        tree = box / "pcbx"
        for name, content in (("a.py", "print(1)"), ("rules/b.yaml", "x: 1"), ("ext/tool.jar", "JARJAR"),
                              ("__pycache__/a.cpython-312.pyc", "c"), ("tests/test_a.py", "t"),
                              ("_runs/a/x.json", "{}"), ("checker/drc.py", "d")):
            path = tree / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")
        return tree

    def test_sources_by_content_programs_by_size_caches_tests_and_run_outputs_not_at_all(self):
        with Sandbox() as box:
            tree = self.tree(box)
            files = runner.tree_files(tree, exclude=("checker",))
            names = {key.split("/pcbx/")[1]: value for key, value in files.items()}
            self.assertEqual(sorted(names), ["a.py", "ext/tool.jar", "rules/b.yaml"])
            self.assertEqual(names["a.py"], hashlib.sha256(b"print(1)").hexdigest())
            self.assertEqual(names["ext/tool.jar"], "size 6")
            self.assertEqual([key.split("/pcbx/")[1] for key in runner.tree_files(tree / "checker")], ["checker/drc.py"])
            self.assertEqual(len(runner.tree_files(tree)), 4)             # with checker/drc.py
            self.assertEqual(runner.tree_files(box / "no such folder"), {})

    def test_a_change_an_added_and_a_removed_file_are_named(self):
        with Sandbox() as box:
            tree = self.tree(box)
            before = {"engine": runner.tree_files(tree, exclude=("checker",)), "judge": runner.tree_files(tree / "checker")}
            self.assertEqual(runner.fingerprint_changes(before, before), {})
            (tree / "a.py").write_text("print(2)", encoding="utf-8")
            (tree / "c.py").write_text("new", encoding="utf-8")
            (tree / "rules" / "b.yaml").unlink()
            after = {"engine": runner.tree_files(tree, exclude=("checker",)), "judge": runner.tree_files(tree / "checker")}
            changed = runner.fingerprint_changes(before, after)
            self.assertEqual(list(changed), ["engine"])                   # the judge did not change
            self.assertEqual([path.split("/pcbx/")[1] for path in changed["engine"]], ["a.py", "c.py", "rules/b.yaml"])
            first, second = runner.fingerprint(before), runner.fingerprint(after)
            self.assertEqual(first["engine"]["files"], 3)
            self.assertNotEqual(first["engine"]["sha256"], second["engine"]["sha256"])
            self.assertEqual(first["judge"], second["judge"])
            self.assertEqual(runner.fingerprint(before), first)           # the same files give the same hash

    def test_the_four_parts_of_the_real_tree(self):
        parts = runner.fingerprint_parts()
        self.assertEqual(sorted(parts), ["engine", "judge", "judge_inputs", "knowledge"])
        self.assertIn("pcbx/board.py", parts["engine"])
        self.assertFalse([path for path in parts["engine"] if path.startswith("pcbx/checker/") or "/tests/" in path])
        self.assertIn("pcbx/checker/drc.py", parts["judge"])
        self.assertTrue(all(path.startswith("pcbx/checker/") for path in parts["judge"]))
        # the judge is what judges ONE board: the batch helpers (tables, the weakness report) are not part of it -
        # an edit there must not make the human references stale (they are in no part: they produce no number)
        self.assertIn("pcbx/checker/gate.py", parts["judge"])
        self.assertFalse([path for path in parts["judge"] if path.startswith("pcbx/checker/batch/")])
        self.assertFalse([path for part in parts.values() for path in part if path.startswith("pcbx/checker/batch/")])
        self.assertIn("knowledge/hard_rules.yaml", parts["knowledge"])
        self.assertFalse([path for part in parts.values() for path in part if "holdout" in path.split("/")[:-1]])


class Resume(unittest.TestCase):
    def test_a_resumed_run_keeps_the_rows_that_were_judged_and_says_what_it_mixed(self):
        with Sandbox():
            bench = runner.Bench()
            rows = bench.select(rows="synth_led_2layer.route,synth_unknown_parts.route")
            run_dir = runner.RUNS / "BQ-009"
            runner.write_json(run_dir / "run.json", {"run_id": "BQ-009", "started": "2026-12-01T05:00:00+05:30",
                                                     "fingerprint_start": {"engine": {"sha256": "old", "files": 1}}})
            runner.write_json(run_dir / "synth_led_2layer.route" / "row.json",
                              {"row": "synth_led_2layer.route", "scored": False, "exit_code": 1, "board": False})
            (run_dir / "synth_unknown_parts.route").mkdir()               # interrupted here: no row.json
            started = []

            def fake_row(_bench, target, row, **_kwargs):
                started.append(row["id"])
                record = {"row": row["id"], "scored": False, "exit_code": 1, "board": False}
                runner.write_json(target / row["id"] / "row.json", record)
                return record

            original, runner.run_row = runner.run_row, fake_row
            try:
                summary, text = quiet(runner.benchmark, bench, rows, "BQ-009", "resumed", resume=True, heartbeat=False)
                self.assertEqual(started, ["synth_unknown_parts.route"])
                run = runner.read_json(run_dir / "run.json")
                self.assertEqual(run["started"], "2026-12-01T05:00:00+05:30")
                self.assertEqual(run["fingerprint_start"]["engine"]["sha256"], "old")
                self.assertEqual(run["resumed"][0]["rows_kept"], ["synth_led_2layer.route"])
                self.assertEqual(sorted(run["records"]), ["synth_led_2layer.route", "synth_unknown_parts.route"])
                self.assertIn("engine", run["parts_changed"])             # the first part ran with another engine
                self.assertIn("NOT ONE STATE", summary["note"])
                self.assertIn("resumed: 1 rows kept, 1 to run", text)
                self.assertFalse(runner.LOCK.exists())
                # without --resume the same call runs every row again
                del started[:]
                quiet(runner.benchmark, bench, rows, "BQ-009", "again", heartbeat=False)
                self.assertEqual(sorted(started), ["synth_led_2layer.route", "synth_unknown_parts.route"])
                self.assertNotIn("resumed", runner.read_json(run_dir / "run.json"))
            finally:
                runner.run_row = original


class QueueService(unittest.TestCase):
    """`queue`: bench-next -> run (run id = BQ id) -> bench-finish -> compare -> the numbers to the coordinator and
    to who asked. The swarm is the sandbox recorder; the run itself is replaced by score files with known numbers."""

    def setUp(self):
        self.sandbox = Sandbox()
        self.box = self.sandbox.__enter__()
        self.swarm = self.sandbox.swarm
        self.benchmark = runner.benchmark
        self.runs = []
        self.scores = {}              # row id -> score.json content; a row that is not here has no result
        self.records = {}
        runner.benchmark = self.fake_benchmark

    def tearDown(self):
        runner.benchmark = self.benchmark
        self.sandbox.__exit__(None, None, None)

    def write_run(self, run_id, scores, jobs=1, records=None, label="a run", extra=None):
        return write_fake_run(run_id, scores, jobs, records, label, extra)

    def fake_benchmark(self, bench, rows, run_id, label, **kwargs):
        self.runs.append({"run_id": run_id, "rows": [row["id"] for row in rows], "label": label, **kwargs})
        chosen = {row["id"] for row in rows}
        scores = {row_id: data for row_id, data in self.scores.items() if row_id in chosen}
        summary = self.write_run(run_id, scores, jobs=kwargs.get("jobs", 1), records=self.records, label=label,
                                 extra={"try": kwargs.get("try_id")})
        if kwargs.get("inside"):                                          # as benchmark() does: while its state exists
            kwargs["inside"](summary, {"engine": {}, "judge": {}, "knowledge": {}, "judge_inputs": {}})
        return summary

    def verdicts(self, **results):
        """The sandbox copy of swarm/TASKS.json: loop tasks with the coordinator's verdicts (None = none yet)."""
        runner.write_json(runner.TASKS, {"schema": 1, "tasks": [
            dict({"id": task_id.replace("_", "-"), "role": "BUILDER-A", "status": "claimed"},
                 **({"verdict": {"result": result}} if result else {})) for task_id, result in results.items()]})

    def sent(self):
        return {call[1]: call[3] for call in self.swarm.named("send")}

    def test_nothing_queued(self):
        code, text = quiet(runner.queue)
        self.assertEqual(code, 0)
        self.assertIn("nothing queued", text)
        self.assertEqual(self.swarm.calls, [("bench-next",)])
        self.assertEqual(self.runs, [])

    def test_a_request_is_taken_run_finished_and_reported(self):
        self.swarm.add("BQ-001", requested_by="BUILDER-A", label="neck-down in the escape", boards=["synth_led_2layer"])
        self.scores = {"synth_led_2layer.route": fake_score("synth_led_2layer.route", score=80.0)}
        self.records = {"synth_led_2layer.place": {"row": "synth_led_2layer.place", "exit_code": 3, "board": False,
                                                   "refused": "# REFUSED HR-SI-08: rail +5V in two pieces"}}
        code, text = quiet(runner.queue, jobs=2)
        self.assertEqual(code, 0, text)
        run = self.runs[0]
        self.assertEqual((run["run_id"], run["jobs"], run["resume"]), ("BQ-001", 2, False))
        self.assertEqual(run["rows"], ["synth_led_2layer.route", "synth_led_2layer.place"])
        self.assertEqual(runner.TASK, "BQ-001")                           # what every heartbeat of the run begins with
        finish = self.swarm.named("bench-finish")
        self.assertEqual(len(finish), 1)
        self.assertEqual(finish[0][1:3], ("BQ-001", "done"))
        self.assertTrue(finish[0][3].endswith("results/runs/BQ-001/summary.json"))
        self.assertEqual(finish[0][4], "--score")
        self.assertEqual(self.swarm.requests[0]["status"], "done")
        sent = self.sent()
        self.assertEqual(sorted(sent), ["BUILDER-A", "COORDINATOR"])
        self.assertEqual({call[2] for call in self.swarm.named("send")}, {"CHECKER"})
        message = sent["COORDINATOR"]
        self.assertEqual(message, sent["BUILDER-A"])
        self.assertIn("BQ-001 'neck-down in the escape' (asked by BUILDER-A)", message)
        self.assertIn(f"NOT a full benchmark - 2 of {ALL_ROWS} rows, it decides nothing", message)
        self.assertIn("mean of these rows 40.000", message)               # (80 + 0) / 2: no result counts 0
        self.assertIn("1/2 rows scored", message)
        self.assertIn("synth_led_2layer.place NO SCORE (refused by the gate: # REFUSED HR-SI-08", message)
        self.assertNotIn("compare with", message)
        self.assertFalse((runner.RUNS / "BQ-001" / "compare.json").exists())

    def test_a_quick_request_runs_the_tier_1_rows(self):
        self.swarm.add("BQ-002", requested_by="BUILDER-C", scope="quick")
        code, _text = quiet(runner.queue)
        self.assertEqual(code, 0)
        tier_1 = [row["id"] for row in runner.Bench().select(tier=1)]
        self.assertEqual(self.runs[0]["rows"], tier_1)
        self.assertIn(f"{len(tier_1)} of {ALL_ROWS} rows, it decides nothing", self.sent()["BUILDER-C"])

    def test_a_full_run_is_compared_with_the_last_full_run_that_was_not_reverted(self):
        rows = [row["id"] for row in runner.Bench().rows()]
        old = self.write_run("BQ-001", {row_id: fake_score(row_id, score=50.0) for row_id in rows}, jobs=1)
        runner.append_history(old, "BQ-001", "kept", "the state before")
        bad = self.write_run("BQ-002", {row_id: fake_score(row_id, score=90.0) for row_id in rows}, jobs=1)
        runner.append_history(bad, "BQ-002", "reverted", "a change that was taken back")
        self.swarm.add("BQ-003", requested_by="BUILDER-A", label="via cost 25")
        self.scores = {row_id: fake_score(row_id, score=60.0) for row_id in rows}
        self.scores["esc_rev1.route"] = fake_score("esc_rev1.route", score=58.0, drc=2)       # one board got worse
        code, text = quiet(runner.queue, jobs=3)
        self.assertEqual(code, 0, text)
        comparison = runner.read_json(runner.RUNS / "BQ-003" / "compare.json")
        self.assertEqual((comparison["before_run"], comparison["after_run"]), ("BQ-001", "BQ-003"))
        self.assertEqual(comparison["result"]["decision"], "REVERT")      # the frozen script's rule (ACCEPTANCE 9)
        self.assertEqual((comparison["result"]["total_before"], comparison["result"]["improved"]), (50.0, True))
        self.assertEqual(comparison["result"]["worse"], ["esc_rev1.route: DRC errors 0 -> 2"])
        self.assertIn("jobs differs: 1 -> 3", comparison["cautions"])
        message = self.sent()["COORDINATOR"]
        total = round((60.0 * (ALL_ROWS - 1) + 58.0) / ALL_ROWS, 3)       # every row 60.0 but the one at 58.0
        self.assertIn(f"total {total} (route", message)
        self.assertIn(f"{ALL_ROWS}/{ALL_ROWS} rows scored", message)
        self.assertIn(f"compare with BQ-001 (total 50.0 -> {total}): REVERT - a board got worse: esc_rev1.route", message)
        self.assertIn("Cautions: jobs differs: 1 -> 3", message)
        self.assertLess(len(message), 1450)

    def test_the_first_full_run_has_nothing_to_compare_with(self):
        rows = [row["id"] for row in runner.Bench().rows()]
        self.swarm.add("BQ-001", requested_by="COORDINATOR", label="first full run")
        self.scores = {row_id: fake_score(row_id, score=40.0) for row_id in rows}
        code, _text = quiet(runner.queue)
        self.assertEqual(code, 0)
        self.assertEqual(sorted(self.sent()), ["COORDINATOR"])            # one message when the coordinator asked
        self.assertIn("No earlier full run to compare with", self.sent()["COORDINATOR"])

    def test_a_request_marked_running_is_continued_only_with_resume(self):
        self.swarm.add("BQ-004", requested_by="BUILDER-B", status="running", boards=["synth_unknown_parts"])
        code, text = quiet(runner.queue)
        self.assertEqual(code, 1)
        self.assertIn("queue --resume", text)
        self.assertEqual((self.runs, self.swarm.named("bench-finish"), self.swarm.named("send")), ([], [], []))
        code, _text = quiet(runner.queue, resume=True)
        self.assertEqual(code, 0)
        self.assertEqual((self.runs[0]["run_id"], self.runs[0]["resume"]), ("BQ-004", True))
        self.assertEqual(self.swarm.requests[0]["status"], "done")

    def test_while_a_benchmark_is_going_the_queue_is_not_touched(self):
        self.swarm.add("BQ-005")
        runner.acquire_lock("a run of my own")                            # this very process: alive
        try:
            code, text = quiet(runner.queue)
        finally:
            runner.release_lock()
        self.assertEqual(code, 1)
        self.assertIn("one at a time", text)
        self.assertEqual(self.swarm.calls, [])                            # bench-next was not even asked
        self.assertEqual(self.swarm.requests[0]["status"], "queued")

    def test_a_request_that_matches_no_row_fails_and_says_so(self):
        self.swarm.add("BQ-006", requested_by="BUILDER-A", boards=["no_such_board"])
        code, _text = quiet(runner.queue)
        self.assertEqual(code, 1)
        self.assertEqual(self.runs, [])
        self.assertEqual(self.swarm.named("bench-finish")[0][1:3], ("BQ-006", "failed"))
        self.assertIn("BQ-006 FAILED: no benchmark row matches", self.sent()["BUILDER-A"])
        self.assertIn("BQ-006 FAILED", self.sent()["COORDINATOR"])

    def test_a_runner_that_breaks_marks_the_request_failed_and_says_so(self):
        self.swarm.add("BQ-007", requested_by="BUILDER-A")

        def broken(*_args, **_kwargs):
            raise RuntimeError("the disk is full")

        runner.benchmark = broken
        with self.assertRaises(RuntimeError):
            quiet(runner.queue)
        finish = self.swarm.named("bench-finish")[0]
        self.assertEqual(finish[1:3], ("BQ-007", "failed"))
        self.assertIn("RuntimeError: the disk is full", finish[3])
        self.assertIn("BQ-007 FAILED", self.sent()["COORDINATOR"])

    def test_the_status_shows_the_open_requests_and_the_disk(self):
        self.swarm.add("BQ-008", requested_by="BUILDER-C", label="placer weights")
        code, text = quiet(runner.status)
        self.assertEqual(code, 0)
        self.assertIn("queue: BQ-008 queued", text)
        self.assertIn("BUILDER-C: placer weights", text)
        self.assertIn("GB of 15 GB", text)

    # ---- the improvement loop (INTERFACES 10.1): PCBX_TRY, one run per verdict, BEFORE = the state in force
    def test_every_queued_run_is_a_snapshot_and_a_loop_request_runs_with_its_switch(self):
        self.swarm.add("BQ-010", requested_by="BUILDER-A", label="L-704: via cost 25", boards=["synth_unknown_parts"])
        self.swarm.add("BQ-011", requested_by="BUILDER-B", label="freerouting 2.6 adopted", boards=["synth_unknown_parts"])
        self.verdicts(L_704="kept")
        self.records = {"synth_unknown_parts.route": {
            "row": "synth_unknown_parts.route", "exit_code": 1, "board": True, "scored": False, "over_limit": True,
            "engine": {"improvements": {"kept": [], "trying": ["L-704"], "used": ["L-704"]}}}}
        self.assertEqual(quiet(runner.queue)[0], 0)
        self.assertEqual(quiet(runner.queue)[0], 0)
        first, second = self.runs
        self.assertEqual((first["run_id"], first["try_id"], first["snapshot"], first["rebaseline"]),
                         ("BQ-010", "L-704", True, True))
        self.assertEqual((second["run_id"], second["try_id"], second["snapshot"]), ("BQ-011", None, True))
        message = self.swarm.named("send")[0][3]
        self.assertIn("PCBX_TRY=L-704: the switch was asked in 1 of 1 rows whose run.json reports `improvements`", message)
        self.assertIn("Hit the time limit (1): synth_unknown_parts.route.", message)

    def test_a_loop_request_waits_for_the_verdict_on_the_loop_run_before_it(self):
        self.swarm.add("BQ-010", label="L-701: neck-down", status="done")
        self.swarm.add("BQ-011", requested_by="BUILDER-B", label="L-702: backend order", boards=["synth_unknown_parts"])
        self.verdicts(L_701=None, L_702=None)
        code, text = quiet(runner.queue)
        self.assertEqual(code, 0)
        self.assertIn("BQ-011 (L-702) waits for the coordinator's verdict on BQ-010 (L-701)", text)
        self.assertEqual((self.runs, self.swarm.calls), ([], []))         # not taken: it stays queued
        self.assertEqual(self.swarm.requests[1]["status"], "queued")
        self.verdicts(L_701="reverted", L_702=None)                       # the verdict is there: the state is in force
        code, _text = quiet(runner.queue)
        self.assertEqual(code, 0)
        self.assertEqual((self.runs[0]["run_id"], self.runs[0]["try_id"]), ("BQ-011", "L-702"))

    def test_a_request_that_is_no_loop_run_does_not_wait_for_a_verdict(self):
        self.swarm.add("BQ-010", label="L-701: neck-down", status="done")
        self.swarm.add("BQ-011", requested_by="CHECKER-V", label="phase 5 again", boards=["synth_unknown_parts"])
        self.verdicts(L_701=None)
        self.assertEqual(quiet(runner.queue)[0], 0)
        self.assertEqual(self.runs[0]["run_id"], "BQ-011")
        self.assertEqual(runner.waiting_for_verdict({"id": "BQ-011", "label": "phase 5 again"}), "BQ-010 (L-701)")
        self.assertIsNone(runner.loop_id({"label": "phase 5 again"}))
        self.assertEqual(runner.loop_id({"label": " L-712: x"}), "L-712")
        self.assertIsNone(runner.loop_id("about L-712: x"))               # the id must lead the label

    def test_the_verdicts_go_into_the_history_and_decide_which_run_is_the_before(self):
        rows = [row["id"] for row in runner.Bench().rows()]
        labels = {"BQ-001": "full run of pcbx all", "BQ-002": "L-701: neck-down", "BQ-003": "L-702: backend order",
                  "BQ-004": "L-703: placer weights", "dry_1": "a dry run"}
        for number, (run_id, label) in enumerate(labels.items()):
            summary = self.write_run(run_id, {row_id: fake_score(row_id, score=40.0 + number) for row_id in rows},
                                     label=label, extra={"dry_run": run_id == "dry_1"})
            runner.append_history(summary, run_id, "run", label)
        self.verdicts(L_701="kept", L_702="reverted", L_703=None)
        self.assertEqual(runner.sync_verdicts(), ["BQ-002: kept", "BQ-003: reverted"])
        self.assertEqual(runner.sync_verdicts(), [])                      # nothing new the second time
        kinds = {line["run_id"]: (line["kind"], line["kept"]) for line in runner.read_history()}
        self.assertEqual(kinds, {"BQ-001": ("run", True), "BQ-002": ("kept", True), "BQ-003": ("reverted", False),
                                 "BQ-004": ("run", True), "dry_1": ("run", True)})
        self.assertEqual(runner.in_force(), "BQ-002")                     # not the undecided BQ-004, not the dry run
        self.assertEqual(runner.in_force(other_than="BQ-002"), "BQ-001")  # before the loop: the full run of phase 5
        self.assertEqual(runner.previous_full_summary("BQ-005"), runner.RUNS / "BQ-002" / "summary.json")
        self.verdicts(L_701="kept", L_702="reverted", L_703="withdrawn")  # withdrawn counts as not kept
        self.assertEqual(runner.sync_verdicts(), ["BQ-004: reverted"])
        self.assertEqual(runner.in_force(), "BQ-002")

    def test_clean_keeps_the_run_in_force_and_removes_snapshots_whose_run_is_gone(self):
        for run_id, value, stamp in (("BQ-001", 50.0, "01"), ("BQ-002", 70.0, "02"), ("BQ-003", 60.0, "03")):
            row_dir = runner.RUNS / run_id / "a.route"
            (row_dir / "out").mkdir(parents=True)
            (row_dir / "out" / "a.kicad_pcb").write_text("board", encoding="utf-8")
            runner.write_json(row_dir / "score.json", {"row": "a.route", "score": value, "time": f"2026-12-02T{stamp}:00:00+05:30"})
            runner.write_json(row_dir / "row.json", {"row": "a.route"})
            runner.write_json(runner.RUNS / run_id / "summary.json", {"total_score": value})
        for run_id, kind in (("BQ-001", "kept"), ("BQ-002", "reverted"), ("BQ-003", "reverted")):
            runner.append_history({"total_score": 1.0}, run_id, kind, "a full run")
        dead, mine = runner.SCRATCH / "engine_BQ-000", runner.SCRATCH / "engine_BQ-004"
        for folder, pid in ((dead, 999999), (mine, os.getpid())):
            folder.mkdir(parents=True)
            runner.write_json(folder / "OWNER.json", {"pid": pid})
        quiet(runner.clean)
        kept = sorted(path.parent.parent.name for path in runner.RUNS.glob("*/*/out"))
        self.assertEqual(kept, ["BQ-001", "BQ-002", "BQ-003"])            # in force, the best, the latest
        runner.write_json(runner.RUNS / "BQ-003" / "a.route" / "score.json",
                          {"row": "a.route", "score": 80.0, "time": "2026-12-02T03:00:00+05:30"})
        quiet(runner.clean)                                               # BQ-002 is neither best nor latest any more
        kept = sorted(path.parent.parent.name for path in runner.RUNS.glob("*/*/out"))
        self.assertEqual(kept, ["BQ-001", "BQ-003"])                      # BQ-001 stays: the next BEFORE needs its boards
        self.assertEqual((dead.exists(), mine.exists()), (False, True))   # a snapshot in use is never removed


class JudgedAgain(unittest.TestCase):
    """One judge for both runs of a comparison: when the checker, a judge input or a human reference changed since
    BEFORE was judged, the boards of BEFORE are judged again by the checker of AFTER."""

    PARTS = {"engine": {}, "judge": {"pcbx/checker/drc.py": "new"}, "knowledge": {}, "judge_inputs": {}}

    def setUp(self):
        self.sandbox = Sandbox()
        self.box = self.sandbox.__enter__()
        self.bench = runner.Bench()
        self.saved = (runner.run_check, runner.score_command)
        self.checked, self.scored = [], []
        self.check_gives = None

        def fake_check(bench, row, board, out_dir, before, log):
            self.checked.append((row["id"], board, before.is_file()))
            if self.check_gives is None:
                return None
            runner.write_json(out_dir / "check.json", self.check_gives)
            return out_dir / "check.json"

        def score_stub(row, board, check, seconds, out, human):
            self.scored.append((row["id"], seconds, check is not None))
            write = "import sys; open(sys.argv[1], 'w').write(sys.argv[2])"      # what `score.py total` can read
            return [sys.executable, "-c", write, str(out), json.dumps(fake_score(row["id"], score=60.0))]

        runner.run_check, runner.score_command = fake_check, score_stub

    def tearDown(self):
        runner.run_check, runner.score_command = self.saved
        self.sandbox.__exit__(None, None, None)

    def source(self, rows, **records):
        """A run BQ-001: every row named in `records` with what the runner left of it."""
        run_dir = runner.RUNS / "BQ-001"
        for row_id, (has_score, has_board, record) in records.items():
            row_dir = run_dir / row_id
            row_dir.mkdir(parents=True)
            runner.write_json(row_dir / "row.json", dict({"row": row_id}, **record))
            if has_score:
                runner.write_json(row_dir / "score.json", {"row": row_id, "score": 50.0})
            if has_board:
                (row_dir / "out").mkdir()
                (row_dir / "out" / Path(one_row(row_id)["input"]).name).write_text("(a result board)", encoding="utf-8")
        runner.write_json(run_dir / "run.json", {"run_id": "BQ-001", "rows": rows, "label": "the state in force",
                                                 "jobs": 3, "seconds": 900.0})

    def test_the_boards_are_judged_again_and_a_row_without_a_result_stays_without(self):
        rows = ["synth_led_2layer.route", "synth_unknown_parts.route"]
        self.source(rows, **{"synth_led_2layer.route": (True, True, {"seconds": 12.0, "check": False, "scored": True}),
                             "synth_unknown_parts.route": (False, False, {"exit_code": 4, "scored": False})})
        (path, lost), _text = quiet(runner.rejudge, self.bench, "BQ-001", self.PARTS, heartbeat=False)
        self.assertEqual(lost, [])
        target = runner.RUNS / "BQ-001.rejudged"
        self.assertEqual(path, target / "summary.json")
        board = runner.RUNS / "BQ-001" / "synth_led_2layer.route" / "out" / "synth_led_2layer.kicad_pcb"
        self.assertEqual(self.checked, [("synth_led_2layer.route", board, True)])       # the board of then, the frozen input
        self.assertEqual(self.scored, [("synth_led_2layer.route", 12.0, False)])        # with the run time of then
        self.assertEqual(runner.read_json(target / "synth_led_2layer.route" / "score.json")["score"], 60.0)
        self.assertFalse((target / "synth_unknown_parts.route" / "score.json").exists())
        self.assertFalse((target / "synth_led_2layer.route" / "in").exists())
        summary = runner.read_json(path)
        self.assertEqual((summary["rows_scored"], summary["label"]), (1, "the state in force - judged again"))
        run = runner.read_json(target / "run.json")
        self.assertEqual((run["rejudged_from"], run["jobs"], run["seconds"], run["lost"]), ("BQ-001", 3, 900.0, []))
        self.assertEqual(run["fingerprint_end"]["judge"], runner.fingerprint(self.PARTS)["judge"])
        self.assertEqual(runner.read_json(runner.RUNS / "BQ-001" / "synth_led_2layer.route" / "score.json")["score"], 50.0)
        runs = {entry["run"] for entries in runner.run_scores().values() for entry in entries}
        self.assertEqual(runs, {"BQ-001"})                    # a run judged again never decides what `clean` keeps

    def test_a_score_without_its_board_or_a_check_that_gives_nothing_cannot_be_judged_again(self):
        rows = ["synth_led_2layer.route", "synth_led_2layer.place"]
        self.source(rows, **{"synth_led_2layer.route": (True, True, {"seconds": 12.0, "check": True, "scored": True}),
                             "synth_led_2layer.place": (True, False, {"seconds": 30.0, "check": True, "scored": True})})
        (_path, lost), _text = quiet(runner.rejudge, self.bench, "BQ-001", self.PARTS, heartbeat=False)
        self.assertEqual(lost, ["synth_led_2layer.route", "synth_led_2layer.place"])    # checked then, no check now; no board
        self.assertEqual(self.scored, [])
        self.check_gives = {"checks": []}
        (_path, lost), _text = quiet(runner.rejudge, self.bench, "BQ-001", self.PARTS, heartbeat=False)
        self.assertEqual(lost, ["synth_led_2layer.place"])
        self.assertEqual(self.scored, [("synth_led_2layer.route", 12.0, True)])

    def comparison(self, old_judge, lost=()):
        rows = [row["id"] for row in runner.Bench().rows()]
        prints = {"judge": {"sha256": old_judge, "files": 9}, "judge_inputs": {"sha256": "inputs", "files": 42}}
        write_fake_run("BQ-001", {row_id: fake_score(row_id, score=50.0) for row_id in rows},
                       extra={"fingerprint_end": prints, "baseline": "aaaa"})
        new = dict(prints, judge={"sha256": "new", "files": 9})
        write_fake_run("BQ-002", {row_id: fake_score(row_id, score=52.0) for row_id in rows},
                       extra={"fingerprint_end": new, "baseline": "aaaa"})
        asked = []

        def fake_rejudge(bench, source, parts, jobs=1, heartbeat=True):
            asked.append((source, jobs))
            write_fake_run("BQ-001.rejudged", {row_id: fake_score(row_id, score=55.0) for row_id in rows},
                           extra={"fingerprint_end": new, "baseline": "aaaa", "rejudged_from": source})
            return runner.RUNS / "BQ-001.rejudged" / "summary.json", list(lost)

        saved, runner.rejudge = runner.rejudge, fake_rejudge
        try:
            document = runner.compare_runs(runner.RUNS / "BQ-001" / "summary.json", "BQ-002", bench=self.bench,
                                           parts=self.PARTS, jobs=3)
        finally:
            runner.rejudge = saved
        return asked, document

    def test_before_is_judged_again_when_the_judge_changed_and_the_comparison_is_made_with_that(self):
        asked, document = self.comparison(old_judge="old")
        self.assertEqual(asked, [("BQ-001", 3)])
        self.assertEqual(document["before_judged_again"]["because"], ["judge"])
        self.assertEqual((document["before_judged_again"]["original_total"], document["before_judged_again"]["total"]),
                         (50.0, 55.0))
        self.assertEqual((document["before_run"], document["result"]["total_before"], document["result"]["total_after"]),
                         ("BQ-001", 55.0, 52.0))
        self.assertEqual(document["result"]["decision"], "REVERT")        # 52 beat the 50 of the old judge, not the 55
        self.assertEqual(document["cautions"], [])
        self.assertTrue(document["before"].endswith("BQ-001.rejudged/summary.json"))
        request = {"label": "L-705: x", "requested_by": "BUILDER-A"}
        text = runner.run_report("BQ-002", request, runner.read_json(runner.RUNS / "BQ-002" / "summary.json"),
                                 runner.Bench().rows(), True, document)
        self.assertIn("compare with BQ-001 (total 55.0 -> 52.0): REVERT", text)
        self.assertIn("BEFORE was judged again with the judge of this run (judge had changed): its total 50.0 -> 55.0.", text)

    def test_the_same_judge_needs_no_second_judgement_and_lost_boards_are_said(self):
        asked, document = self.comparison(old_judge="new")
        self.assertEqual((asked, document["before_judged_again"], document["result"]["total_before"]), ([], None, 50.0))
        self.assertEqual(document["result"]["decision"], "KEEP")
        asked, document = self.comparison(old_judge="old", lost=["h743_fc.route"])
        self.assertEqual(asked, [("BQ-001", 3)])
        self.assertIsNone(document["before_judged_again"])
        self.assertEqual(document["result"]["total_before"], 50.0)        # the comparison falls back to what there is ...
        self.assertIn("BEFORE could not be judged again with the judge of AFTER (1 rows: h743_fc.route)", document["cautions"])
        self.assertIn("the judge (pcbx/checker) of BEFORE is not that of AFTER", document["cautions"])      # ... and says so


class ListsAtTheirCap(unittest.TestCase):
    """KiCad's DRC lists are cut off (ACCEPTANCE_NOTES N-018): at most 499 unconnected items, 499 clearance
    violations, 199 of any other type. The runner says which rows are at a cap and shows KiCad's own count of the
    open connections (open_true.json beside the score, never scored)."""

    def setUp(self):
        self.sandbox = Sandbox()
        self.box = self.sandbox.__enter__()
        self.bench = runner.Bench()

    def tearDown(self):
        self.sandbox.__exit__(None, None, None)

    def run_with(self, run_id, opens, true, score=20.0, extra=None, **more):
        """A full run whose video_4layer.route lists `opens` unconnected items; `true`: KiCad's own count, kept."""
        rows = [row["id"] for row in self.bench.rows()]
        scores = {row_id: fake_score(row_id, score=50.0, board_sha256="s-" + row_id) for row_id in rows}
        scores["video_4layer.route"] = fake_score("video_4layer.route", score=score, routed=0.0, unconnected=opens,
                                                  board_sha256=f"{run_id}-video", **more)
        summary = write_fake_run(run_id, scores, extra=extra)
        if true is not None:
            runner.write_json(runner.RUNS / run_id / "video_4layer.route" / "open_true.json",
                              {"open": true, "listed": opens, "board_sha256": f"{run_id}-video"})
        return summary

    def test_which_scores_are_at_a_cap(self):
        self.assertIsNone(runner.cap_of_score({"unconnected": 498, "drc_errors_by_type": {"track_width": 198}}))
        self.assertIsNone(runner.cap_of_score(None))
        self.assertEqual(runner.cap_of_score({"unconnected": 499}),
                         {"unconnected_full": True, "open_true": None, "errors_at_cap": []})
        self.assertEqual(runner.cap_of_score({"unconnected": 3, "drc_errors_by_type": {"track_width": 199, "clearance": 199},
                                              "drc_errors_not_scored": {"lib_footprint_mismatch": 240}}),
                         {"unconnected_full": False, "open_true": None,
                          "errors_at_cap": ["lib_footprint_mismatch", "track_width"]})
        self.assertEqual(runner.cap_of_score({"unconnected": 0, "drc_errors_by_type": {"clearance": 499}})["errors_at_cap"],
                         ["clearance"])
        # pcbx v2 (K-007): a row counted by KiCad's connectivity has no cap - 1200 open connections are 1200, not "at least 499"
        self.assertIsNone(runner.cap_of_score({"unconnected": 1200, "unconnected_listed": 499, "connections_total": 1500}))
        self.assertEqual(runner.cap_of_score({"unconnected": 1200, "unconnected_listed": 499,
                                              "drc_errors_by_type": {"clearance": 499}})["unconnected_full"], False)

    def test_the_kept_count_is_read_and_no_program_is_started_for_it(self):
        self.run_with("BQ-001", 499, 1345)
        started = []
        saved, runner.run_logged = runner.run_logged, lambda *args, **kwargs: started.append(args) or (0, 0.0, False)
        try:
            cap = runner.cap_facts(self.bench, runner.RUNS / "BQ-001" / "video_4layer.route" / "score.json",
                                   self.box / "log.txt")
            caps = runner.run_caps(self.bench, runner.RUNS / "BQ-001", self.bench.rows())
        finally:
            runner.run_logged = saved
        self.assertEqual(cap, {"unconnected_full": True, "open_true": 1345, "errors_at_cap": []})
        self.assertEqual(caps, {"video_4layer.route": cap})
        self.assertEqual(started, [])
        self.assertEqual(runner.cap_text("video_4layer.route", cap),
                         "video_4layer.route: list of unconnected items full (499); KiCad's connectivity counts 1345, "
                         "not scored")
        self.assertEqual(runner.cap_text("x.route", {"unconnected_full": False, "errors_at_cap": ["clearance", "track_width"]}),
                         "x.route: at least 499 clearance, 199 track_width")

    def test_a_full_list_without_a_kept_count_asks_kicad_once_through_the_batch_package(self):
        self.run_with("BQ-001", 499, None)
        score_path = runner.RUNS / "BQ-001" / "video_4layer.route" / "score.json"
        asked = []

        def fake_logged(command, log, title, timeout, env, cwd=None, facts=None):
            asked.append((command[1:4], Path(command[4]), title.split()[0], cwd))
            runner.write_json(score_path.with_name("open_true.json"),
                              {"open": 1210, "listed": 499, "board_sha256": "BQ-001-video"})
            return 0, 1.0, False

        saved, runner.run_logged = runner.run_logged, fake_logged
        try:
            first = runner.cap_facts(self.bench, score_path, self.box / "log.txt")
            second = runner.cap_facts(self.bench, score_path, self.box / "log.txt")
        finally:
            runner.run_logged = saved
        self.assertEqual((first["open_true"], second["open_true"]), (1210, 1210))
        self.assertEqual(asked, [(["-m", "pcbx.checker.batch", "open-count"], score_path, "open", self.bench.engine_root)])

    def test_a_comparison_names_the_row_at_the_cap_with_kicads_counts(self):
        prints = {"judge": {"sha256": "j", "files": 9}, "judge_inputs": {"sha256": "i", "files": 42}}
        extra = {"fingerprint_end": prints, "baseline": "aaaa"}
        self.run_with("BQ-001", 499, 1345, extra=extra)
        self.run_with("BQ-002", 499, 1210, extra=extra, drc=199, drc_errors_by_type={"track_width": 199})
        document = runner.compare_runs(runner.RUNS / "BQ-001" / "summary.json", "BQ-002")
        self.assertEqual(document["at_cap"]["before"]["video_4layer.route"]["open_true"], 1345)
        self.assertEqual(document["at_cap"]["after"]["video_4layer.route"],
                         {"unconnected_full": True, "open_true": 1210, "errors_at_cap": ["track_width"]})
        self.assertIn("video_4layer.route: KiCad's list of unconnected items is full (499) in both runs; open connections "
                      "by KiCad's connectivity 1345 -> 1210 (not scored: the score of this row cannot show such a change)",
                      document["cautions"])
        self.assertIn("video_4layer.route: error counts at the cap of KiCad's list (track_width) mean 'at least'",
                      document["cautions"])
        self.assertEqual(runner.read_json(runner.RUNS / "BQ-002" / "compare.json")["at_cap"], document["at_cap"])

    def test_a_comparison_names_a_row_that_was_measured_without_a_backend(self):
        """K-039 (B-335): a row whose engine reported `backend_failed` - a backend's program crashed and the run fell to
        the next router - is named in the comparison's cautions with the run it happened in; two healthy runs have no
        such caution and compare.json no such key."""
        prints = {"judge": {"sha256": "j", "files": 9}, "judge_inputs": {"sha256": "i", "files": 42}}
        extra = {"fingerprint_end": prints, "baseline": "aaaa"}
        self.run_with("BQ-001", 420, None, extra=extra)
        self.run_with("BQ-002", 420, None, extra=extra)
        healthy = runner.compare_runs(runner.RUNS / "BQ-001" / "summary.json", "BQ-002")
        self.assertFalse([line for line in healthy["cautions"] if "crashed" in line])
        self.assertNotIn("backend_failed", healthy)
        self.assertEqual(runner.rows_without_a_backend(runner.RUNS / "BQ-002", self.bench.rows()), {})

        def crashed(run_id, row_id, names):
            path = runner.RUNS / run_id / row_id / "row.json"
            record = runner.read_json(path) or {"row": row_id}
            record.setdefault("engine", {})["backend_failed"] = [{"name": name, "exit": 1, "last": "no session file"} for name in names]
            runner.write_json(path, record)

        crashed("BQ-002", "video_4layer.route", ["freerouting"])
        crashed("BQ-001", "h743_fc.route", ["freerouting", "fastroute"])
        crashed("BQ-002", "h743_fc.route", ["freerouting"])
        document = runner.compare_runs(runner.RUNS / "BQ-001" / "summary.json", "BQ-002")
        self.assertIn("video_4layer.route: measured WITHOUT freerouting in AFTER - the backend's program crashed (run.json "
                      "`backend_failed`); the row's figures are not those of a healthy run", document["cautions"])
        self.assertIn("h743_fc.route: measured WITHOUT fastroute, freerouting in both runs - the backend's program crashed "
                      "(run.json `backend_failed`); the row's figures are not those of a healthy run", document["cautions"])
        self.assertEqual(document["backend_failed"], {"before": {"h743_fc.route": ["fastroute", "freerouting"]},
                                                      "after": {"h743_fc.route": ["freerouting"], "video_4layer.route": ["freerouting"]}})
        self.assertEqual(runner.read_json(runner.RUNS / "BQ-002" / "compare.json")["backend_failed"], document["backend_failed"])

    def test_a_row_that_left_the_cap_is_named_too(self):
        prints = {"judge": {"sha256": "j", "files": 9}, "judge_inputs": {"sha256": "i", "files": 42}}
        extra = {"fingerprint_end": prints, "baseline": "aaaa"}
        self.run_with("BQ-001", 499, 1345, extra=extra)
        self.run_with("BQ-002", 420, None, extra=extra, score=25.0)
        document = runner.compare_runs(runner.RUNS / "BQ-001" / "summary.json", "BQ-002")
        self.assertIn("video_4layer.route: KiCad's list of unconnected items is full (499) in BEFORE; open connections by "
                      "KiCad's connectivity 1345 -> 420 (not scored: the score of this row cannot show such a change)",
                      document["cautions"])
        self.assertEqual(document["at_cap"]["after"], {})

    def test_the_message_of_a_run_names_the_rows_at_a_cap(self):
        summary = self.run_with("BQ-001", 499, 1345)
        summary["run"] = {"caps": runner.run_caps(self.bench, runner.RUNS / "BQ-001", self.bench.rows())}
        text = runner.run_report("BQ-001", {"label": "full", "requested_by": "BUILDER-A"}, summary, self.bench.rows(),
                                 True, None)
        self.assertIn("At a cap of KiCad's DRC list (N-018, 1): video_4layer.route: list of unconnected items full (499); "
                      "KiCad's connectivity counts 1345, not scored.", text)
        other = self.run_with("BQ-003", 12, None)
        other["run"] = {"caps": {}}
        self.assertNotIn("N-018", runner.run_report("BQ-003", {"label": "full", "requested_by": "BUILDER-A"}, other,
                                                    self.bench.rows(), True, None))


class HumanReference(unittest.TestCase):
    """results/baseline/<row>: a judgement replaces the stored reference only when it is complete."""

    def test_a_judgement_that_fails_leaves_the_stored_reference_as_it_was(self):
        with Sandbox():
            bench, row = runner.Bench(), one_row("synth_unknown_parts.route")
            row_dir = runner.BASELINE / row["id"]
            runner.write_json(row_dir / "score.json", {"row": row["id"], "score": 23.625, "check_present": False})
            (row_dir / "log.txt").write_text("the log of the stored judgement", encoding="utf-8")
            original = runner.score_command
            runner.score_command = lambda *_args, **_kwargs: [sys.executable, "-c",
                                                              "import sys; print('the judge broke'); sys.exit(1)"]
            try:
                ok, what = runner.judge_human(bench, row, row_dir)
                code, text = quiet(runner.baseline, bench, [row], force=True, heartbeat=False)
            finally:
                runner.score_command = original
            self.assertEqual((ok, what), (False, "bench/score.py human gave no score"))
            self.assertEqual(runner.read_json(row_dir / "score.json")["score"], 23.625)
            self.assertEqual((row_dir / "log.txt").read_text(encoding="utf-8"), "the log of the stored judgement")
            self.assertIn("the judge broke", (row_dir / "log_failed.txt").read_text(encoding="utf-8"))
            self.assertFalse((row_dir / "_judging").exists())
            self.assertEqual(code, 1)                                     # and `baseline` reports it as a failure
            self.assertIn("FAILED", text)

    def test_with_judge_inputs_a_reference_without_check_json_is_a_failure(self):
        with Sandbox():
            bench, row = runner.Bench(), one_row("synth_unknown_parts.route")
            judge = runner.JUDGE / row["board"]
            judge.mkdir(parents=True)
            (judge / "classes.json").write_text("{}", encoding="utf-8")
            (judge / "currents.json").write_text("{}", encoding="utf-8")
            scored = []
            original_check, original_score = runner.run_check, runner.score_command
            runner.run_check = lambda *_args, **_kwargs: None             # the checker ran and wrote nothing
            runner.score_command = lambda *_args, **_kwargs: scored.append(1) or [sys.executable, "-c", "pass"]
            try:
                ok, what = runner.judge_human(bench, row, runner.BASELINE / row["id"])
            finally:
                runner.run_check, runner.score_command = original_check, original_score
            self.assertEqual((ok, what), (False, "the checker wrote no check.json"))
            self.assertEqual(scored, [])          # never scored without it: the human would lose E and C (30 points)
            self.assertFalse((runner.BASELINE / row["id"] / "score.json").exists())

    def test_a_complete_judgement_replaces_every_file_of_the_stored_one(self):
        with Sandbox():
            bench, row = runner.Bench(), one_row("synth_unknown_parts.route")
            row_dir = runner.BASELINE / row["id"]
            runner.write_json(row_dir / "score.json", {"row": row["id"], "score": 1.0})
            runner.write_json(row_dir / "check.json", {"checks": ["of a judgement with other judge inputs"]})
            (row_dir / "log_failed.txt").write_text("an earlier failure", encoding="utf-8")
            write = "import json, sys; open(sys.argv[1], 'w').write(json.dumps({'row': sys.argv[2], 'score': 2.0}))"
            original = runner.score_command
            runner.score_command = lambda row, board, check, seconds, out, human: [
                sys.executable, "-c", write, str(out), row["id"]]
            try:
                ok, what = runner.judge_human(bench, row, row_dir)
            finally:
                runner.score_command = original
            self.assertEqual((ok, what), (True, "scored"))
            self.assertEqual(runner.read_json(row_dir / "score.json")["score"], 2.0)
            self.assertEqual(sorted(path.name for path in row_dir.iterdir()), ["log.txt", "score.json"])

    def test_what_must_repeat_when_a_board_is_judged_twice(self):
        stored = {"row": "a.route", "score": 70.0, "vias": 12, "time": "2026-12-01T04:12:53+05:30",
                  "board_file": "C:/x/a.kicad_pcb", "per_check": {"E1": {"passed": 3, "total": 3}}}
        again = dict(stored, time="2026-12-02T10:00:00+05:30", board_file="D:/y/a.kicad_pcb")
        self.assertEqual(runner.score_differences(stored, again), [])     # when and where do not matter
        again = dict(again, vias=13, per_check={"E1": {"passed": 2, "total": 3}})
        differences = runner.score_differences(stored, again)
        self.assertEqual(len(differences), 2)
        self.assertIn("vias: 12 -> 13", differences)


class HumanAsARun(unittest.TestCase):
    """`human-gate` (K-210, ACCEPTANCE_NOTES N-023d): the human original judged as a run from the frozen route input
    of its board by the gate that judges pcbx - a verdict beside every row, no stored reference touched."""

    CHECK = {"schema": 1, "checker_version": "t", "complete": True,
             "checks": [{"id": "E1", "items": [{"item": "/A", "pass": True}] * 400}],
             "gate": {"ok": False,
                      "breaks": [{"rule": "HR-OUT-03", "detail": "x" * 2000, "findings": 3, "items": ["a"] * 50}],
                      "not_judged": [], "inherited": [{"rule": "HR-SI-03"}], "inherited_total": 1,
                      "changes": {"tracks": 25, "vias": 13, "zones": 0}, "profile": "jlcpcb", "new_open_nets": [],
                      "regions_changed": [{"region": "+9V @ In2.Cu"}], "vias_through_zones": {"plane +9V @ In2.Cu": 7},
                      "literal_rule": {"vias": 7, "tracks": 0, "by_region": {"+9V @ In2.Cu": 7},
                                       "area_changed": ["+9V @ In2.Cu"], "would_refuse": True, "what": "long text"},
                      "zone_cuts": {"zones_compared": 1, "cut": 0, "tolerance_mm2": 0.1, "listed": [{"zone": "z"}] * 30},
                      "region_necks": {"nets_judged": 0, "below_width": 0, "broken": 0, "listed": []},
                      "ground_planes": {"plane_layers": ["In1.Cu"], "kept": ["In1.Cu"], "lost": [], "cuts": [1, 2]},
                      "drc": {"before": {"errors": 0, "unconnected": 9, "errors_by_type": {}},
                              "after": {"errors": 3, "unconnected": 0, "errors_by_type": {"shorting_items": 1}}}},
             "hard_rules": [{"id": "HR-OUT-02", "status": "pass", "detail": "open connections 9 -> 0"},
                            {"id": "HR-OUT-03", "status": "fail", "detail": "3 violation type(s) with more errors"},
                            {"id": "HR-SI-01", "status": "not_applicable", "detail": "no fast net"}]}

    def setUp(self):
        self.sandbox = Sandbox()
        self.box = self.sandbox.__enter__()
        self.bench = runner.Bench()
        self.rows = [one_row("synth_led_2layer.route"), one_row("synth_led_2layer.place")]
        judge = runner.JUDGE / "synth_led_2layer"
        judge.mkdir(parents=True)
        (judge / "classes.json").write_text("{}", encoding="utf-8")
        (judge / "currents.json").write_text("{}", encoding="utf-8")
        for row in self.rows:                                  # the stored references: they must not be touched
            runner.write_json(runner.BASELINE / row["id"] / "score.json", {"row": row["id"], "score": 87.143})
            runner.write_json(runner.BASELINE / row["id"] / "check.json", {"checks": ["the stored reference"]})
        self.saved = runner.run_check
        self.checked = []
        self.gives = self.CHECK

        def fake_check(bench, row, board, out_dir, before, log):
            self.checked.append({"row": row["id"], "board": board, "before": before,
                                 "before_is_a_copy": before.is_file() and self.box in before.parents,
                                 "before_sha256": runner.sha256_of(before)})
            if self.gives is None:
                return None
            runner.write_json(out_dir / "check.json", self.gives)
            return out_dir / "check.json"

        runner.run_check = fake_check

    def tearDown(self):
        runner.run_check = self.saved
        self.sandbox.__exit__(None, None, None)

    def stored(self):
        return {row["id"]: ((runner.BASELINE / row["id"] / "score.json").read_bytes(),
                            (runner.BASELINE / row["id"] / "check.json").read_bytes()) for row in self.rows}

    def test_one_judgement_per_board_and_its_verdict_beside_every_row_of_the_board(self):
        before = self.stored()
        code, text = quiet(runner.human_gate, self.bench, self.rows, heartbeat=False)
        self.assertEqual(code, 0)                              # a broken rule is a result, not a failure of the command
        self.assertEqual(len(self.checked), 1)                 # two rows, one board, one judgement
        call = self.checked[0]
        self.assertEqual(call["row"], "synth_led_2layer.route")
        self.assertEqual(call["board"], runner.ROOT / self.rows[0]["reference"])     # the designer's board is the result
        self.assertTrue(call["before_is_a_copy"])              # --before is a copy of the frozen route input ...
        self.assertEqual(call["before_sha256"], self.rows[0]["input_sha256"])        # ... with its bytes
        verdicts = [runner.read_json(runner.BASELINE / row["id"] / "gate.json") for row in self.rows]
        self.assertEqual([verdict["row"] for verdict in verdicts], [row["id"] for row in self.rows])
        for verdict in verdicts:
            self.assertEqual((verdict["ok"], verdict["broken"], verdict["rules_applicable"]), (False, ["HR-OUT-03"], 2))
            self.assertEqual(verdict["input"], self.rows[0]["input"])                # also for the place row
            self.assertEqual(verdict["input_touched"], [])
            self.assertEqual(verdict["literal_rule"]["vias"], 7)
        self.assertEqual(self.stored(), before)                # no stored reference and no score was touched
        route_dir = runner.BASELINE / "synth_led_2layer.route"
        self.assertEqual(runner.read_json(route_dir / "gate_check.json")["gate"]["ok"], False)
        self.assertTrue((route_dir / "gate_log.txt").is_file())
        self.assertFalse((route_dir / "_gate_judging").exists())
        stamp = runner.read_json(runner.BASELINE / "baseline.json")["gate"]["synth_led_2layer"]
        self.assertEqual((stamp["ok"], stamp["broken"]), (False, ["HR-OUT-03"]))
        self.assertIn("BROKEN: HR-OUT-03", text)
        self.assertIn("1 of 1 boards judged", text)

    def test_the_gate_s_log_ends_with_one_end_line_also_when_the_checker_wrote_nothing(self):
        quiet(runner.human_gate, self.bench, self.rows, heartbeat=False)
        route_dir = runner.BASELINE / "synth_led_2layer.route"
        text = (route_dir / "gate_log.txt").read_text(encoding="utf-8")
        lines = [line for line in text.splitlines() if line.startswith("END ")]
        self.assertEqual(len(lines), 1)
        self.assertEqual(text.rstrip("\n").splitlines()[-1], lines[0])       # the LAST line of the log
        end = json.loads(lines[0][4:])
        self.assertEqual((end["board"], end["exit"], end["ok"]), ("synth_led_2layer", 0, False))
        self.assertEqual(sorted(end["fingerprint"]), ["engine", "judge", "judge_inputs", "knowledge"])
        self.gives = None                                      # the checker runs and writes nothing
        quiet(runner.human_gate, self.bench, self.rows, heartbeat=False)
        text = (route_dir / "gate_log_failed.txt").read_text(encoding="utf-8")
        lines = [line for line in text.splitlines() if line.startswith("END ")]
        self.assertEqual(len(lines), 1)
        self.assertEqual(json.loads(lines[0][4:])["exit"], 1)

    def test_the_verdict_keeps_what_the_gate_said_and_never_the_items(self):
        verdict = runner.gate_extract(self.CHECK)
        self.assertNotIn("checks", verdict)
        self.assertEqual(len(verdict["breaks"][0]["detail"]), runner.GATE_DETAIL)    # a long text is cut
        self.assertEqual(sorted(verdict["breaks"][0]), ["detail", "findings", "rule"])
        self.assertEqual([rule["status"] for rule in verdict["hard_rules"]], ["pass", "fail", "not_applicable"])
        self.assertEqual(verdict["inherited_total"], 1)
        self.assertEqual(verdict["regions_changed"], 1)
        self.assertEqual(verdict["literal_rule"], {"vias": 7, "tracks": 0, "by_region": {"+9V @ In2.Cu": 7},
                                                   "areas_changed": 1, "area_changed": ["+9V @ In2.Cu"],
                                                   "would_refuse": True})
        self.assertEqual(verdict["zone_cuts"], {"zones_compared": 1, "cut": 0, "tolerance_mm2": 0.1})
        self.assertEqual(verdict["ground_planes"], {"plane_layers": ["In1.Cu"], "kept": ["In1.Cu"], "lost": []})
        self.assertEqual(verdict["drc"], {"before": {"errors": 0, "unconnected": 9},
                                          "after": {"errors": 3, "unconnected": 0}})
        older = runner.gate_extract({"gate": {"ok": True, "breaks": []}, "hard_rules": []})     # a gate without the
        self.assertEqual((older["ok"], older["literal_rule"], older["zone_cuts"], older["region_necks"]),
                         (True, None, None, None))                                           # newer blocks: None, no guess

    def test_a_board_that_cannot_be_judged_keeps_the_verdict_it_had(self):
        for row in self.rows:
            runner.write_json(runner.BASELINE / row["id"] / "gate.json", {"row": row["id"], "ok": True, "of": "before"})
        self.gives = None                                      # the checker ran and wrote nothing
        code, text = quiet(runner.human_gate, self.bench, self.rows, heartbeat=False)
        self.assertEqual(code, 1)
        self.assertIn("NOT JUDGED", text)
        for row in self.rows:
            self.assertEqual(runner.read_json(runner.BASELINE / row["id"] / "gate.json")["of"], "before")
        route_dir = runner.BASELINE / "synth_led_2layer.route"
        self.assertIn("FAILED", (route_dir / "gate_log_failed.txt").read_text(encoding="utf-8"))
        self.assertFalse((route_dir / "gate_check.json").exists())
        self.assertFalse((route_dir / "_gate_judging").exists())

    def test_a_check_json_without_a_gate_is_no_verdict(self):
        self.gives = {"schema": 1, "checks": [], "complete": True}          # as `pcbx check` writes it without --before
        code, _text = quiet(runner.human_gate, self.bench, self.rows[:1], heartbeat=False)
        self.assertEqual(code, 1)
        self.assertFalse((runner.BASELINE / "synth_led_2layer.route" / "gate.json").exists())

    def test_a_board_without_judge_inputs_has_no_verdict(self):
        row = one_row("synth_unknown_parts.route")             # no folder of it in the sandbox's judge inputs
        code, text = quiet(runner.human_gate, self.bench, [row], heartbeat=False)
        self.assertEqual((code, self.checked), (1, []))
        self.assertIn("no judge inputs", text)
        self.assertFalse((runner.BASELINE / row["id"] / "gate.json").exists())


class Disk(unittest.TestCase):
    def test_the_disk_use_is_measured_without_going_into_the_holdout_folders(self):
        with Sandbox() as box:
            tree = box / "es"
            for name, size in (("a.txt", 10), ("boards/x/b.txt", 20), ("boards/_holdout/y/board.txt", 1000),
                               ("results/holdout/c.json", 500), ("bench/holdout/d.json", 300)):
                path = tree / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(b"x" * size)
            saved, runner.ROOT = runner.ROOT, tree
            try:
                self.assertEqual(runner.es_bytes(), 30)
            finally:
                runner.ROOT = saved


def tiny_tree(target: Path, broken: str = "", root: str = "") -> None:
    """A stand-in for the copy of pcbx/ in a snapshot: importable in a second, with one defect on request."""
    package = target / "pcbx"
    (package / "checker" / "batch").mkdir(parents=True)
    (target / "knowledge").mkdir()
    (target / "boards").mkdir()
    root_line = f"ROOT = Path({root!r})" if root else "ROOT = Path(__file__).resolve().parent.parent"
    (package / "__init__.py").write_text(f"from pathlib import Path\n{root_line}\n", encoding="utf-8")
    (package / "cli.py").write_text("def main(:\n" if broken == "syntax" else "def main():\n    return 0\n", encoding="utf-8")
    (package / "checker" / "__init__.py").write_text("", encoding="utf-8")
    (package / "checker" / "batch" / "__init__.py").write_text("", encoding="utf-8")
    if broken == "stage":
        (package / "route").mkdir()
        (package / "route" / "__init__.py").write_text("", encoding="utf-8")
        (package / "route" / "run.py").write_text("import a_module_that_is_not_there\n", encoding="utf-8")


class Snapshot(unittest.TestCase):
    """One run = one state (INTERFACES 5.9): the run executes a copy of pcbx/ and knowledge/ taken at its start."""

    def patched(self, copies):
        """make_snapshot() on stand-in trees: `copies` is the list of defects, one per copy that is made."""
        made = []

        def copy(target, final=False):
            shutil.rmtree(target, ignore_errors=True)
            defect = copies[min(len(made), len(copies) - 1)]
            made.append(defect)
            tiny_tree(Path(target), broken=defect if defect != "elsewhere" else "",
                      root=str(ROOT) if defect == "elsewhere" else "")

        return made, copy

    def run_patched(self, copies):
        made, copy = self.patched(copies)
        saved = (runner.copy_snapshot, runner.SNAPSHOT_WAIT_S, runner.fingerprint_parts)
        runner.copy_snapshot, runner.SNAPSHOT_WAIT_S = copy, 0
        runner.fingerprint_parts = lambda root=None, judge=None: {
            "engine": {}, "judge": {}, "knowledge": {}, "judge_inputs": {}}
        try:
            return made, quiet(runner.make_snapshot, runner.SCRATCH / "engine_t", dict(os.environ))
        finally:
            runner.copy_snapshot, runner.SNAPSHOT_WAIT_S, runner.fingerprint_parts = saved

    def test_a_copy_that_compiles_and_imports_is_taken_at_once(self):
        with Sandbox():
            made, (info, _text) = self.run_patched([""])
            self.assertEqual((made, info["copies"], info["stable"]), ([""], 1, True))
            self.assertTrue(info["path"].endswith("scratch/engine_t"))
            self.assertIsNone(runner.snapshot_problem(runner.SCRATCH / "engine_t", dict(os.environ)))

    def test_a_file_caught_half_written_is_copied_again_and_three_failures_end_the_run(self):
        with Sandbox():
            made, (info, text) = self.run_patched(["syntax", "syntax", ""])       # the third copy is whole
            self.assertEqual((made, info["copies"]), (["syntax", "syntax", ""], 3))
            self.assertIn("snapshot 1 of 3 cannot be used", text)
            self.assertIn("does not compile", text)
            with self.assertRaises(runner.SnapshotError) as caught:
                self.run_patched(["syntax"])
            self.assertIn("no usable snapshot of pcbx/ after 3 tries", str(caught.exception))
            self.assertFalse((runner.SCRATCH / "engine_t").exists())      # nothing is left behind

    def test_a_stage_that_breaks_is_a_defect_and_a_stage_that_is_not_built_is_none(self):
        with Sandbox() as box:
            tiny_tree(box / "whole")                                      # no pcbx.rules, pcbx.route, pcbx.place at all
            self.assertIsNone(runner.snapshot_problem(box / "whole", dict(os.environ)))
            tiny_tree(box / "stage", broken="stage")                      # pcbx.route.run exists and cannot import
            problem = runner.snapshot_problem(box / "stage", dict(os.environ))
            self.assertIn("the snapshot does not import", problem)
            self.assertIn("pcbx.route.run", problem)
            self.assertIn("a_module_that_is_not_there", problem)

    def test_what_python_would_import_from_elsewhere_is_refused(self):
        with Sandbox() as box:
            tiny_tree(box / "elsewhere", root=str(ROOT))                  # a pcbx that thinks it lives in ES
            problem = runner.snapshot_problem(box / "elsewhere", dict(os.environ))
            self.assertIn("not from the snapshot", problem)

    def test_the_state_of_a_run_is_set_for_its_time_only(self):
        with Sandbox():
            bench = runner.Bench()
            with runner.engine_state(bench, "t", False) as (state, parts):
                self.assertEqual((state["snapshot"], bench.engine_root), (False, runner.ROOT))
                self.assertEqual(sorted(parts), ["engine", "judge", "judge_inputs", "knowledge"])
            made, copy = self.patched([""])
            saved = (runner.copy_snapshot, runner.fingerprint_parts)
            runner.copy_snapshot = copy
            runner.fingerprint_parts = lambda root=None, judge=None: {
                "engine": {}, "judge": {}, "knowledge": {}, "judge_inputs": {}}
            try:
                with self.assertRaises(RuntimeError):
                    with runner.engine_state(bench, "BQ 7/x", True) as (state, _parts):
                        folder = runner.SCRATCH / "engine_BQ_7_x"         # a run id never leaves the scratch folder
                        self.assertEqual((bench.engine_root, state["snapshot"]), (folder, True))
                        self.assertEqual(runner.read_json(folder / "OWNER.json")["pid"], os.getpid())
                        raise RuntimeError("the run broke")
            finally:
                runner.copy_snapshot, runner.fingerprint_parts = saved
            self.assertEqual(bench.engine_root, runner.ROOT)              # also after a run that broke
            self.assertFalse(folder.exists())

    def test_a_normal_benchmark_never_inherits_a_switch_of_the_callers_shell(self):
        os.environ["PCBX_TRY"], os.environ["PCBX_IMPROVEMENTS_FILE"] = "L-799", "somewhere.yaml"
        try:
            env = runner.Bench().env
        finally:
            del os.environ["PCBX_TRY"], os.environ["PCBX_IMPROVEMENTS_FILE"]
        self.assertNotIn("PCBX_TRY", env)
        self.assertNotIn("PCBX_IMPROVEMENTS_FILE", env)

    def test_only_the_snapshot_of_the_final_evaluation_carries_the_release_and_only_when_it_exists(self):
        with Sandbox() as box:
            self.assertNotEqual(runner.HOLDOUT_GO, ROOT / "swarm" / "HOLDOUT_GO.txt")    # the sandbox path, never the real one
            self.assertTrue(str(runner.HOLDOUT_GO).startswith(str(box)))
            saved = (runner.SNAPSHOT_TREES, runner.SNAPSHOT_FILES)
            runner.SNAPSHOT_TREES, runner.SNAPSHOT_FILES = (), ()         # the copy of pcbx/ is not what is tested here
            try:
                runner.copy_snapshot(box / "normal", final=False)
                runner.copy_snapshot(box / "final_not_released", final=True)
                self.assertFalse((box / "final_not_released" / "swarm").exists())    # never created
                self.assertFalse(runner.HOLDOUT_GO.exists())
                runner.HOLDOUT_GO.write_text("released by the coordinator (sandbox copy)", encoding="utf-8")
                runner.copy_snapshot(box / "normal", final=False)
                runner.copy_snapshot(box / "final", final=True)
            finally:
                runner.SNAPSHOT_TREES, runner.SNAPSHOT_FILES = saved
            self.assertFalse((box / "normal" / "swarm").exists())         # a benchmark run never carries it
            self.assertEqual((box / "final" / "swarm" / "HOLDOUT_GO.txt").read_text(encoding="utf-8"),
                             "released by the coordinator (sandbox copy)")

    @unittest.skipIf(QUICK, "copies the real pcbx/ (about 60 MB) and compiles it")
    def test_a_real_run_executes_the_snapshot_with_its_switch_and_writes_its_weakness_report(self):
        sandbox = Sandbox()
        with sandbox:
            bench = runner.Bench()
            rows = bench.select(rows="synth_unknown_parts.route")
            seen = ("import json, os, pathlib, sys; out = pathlib.Path(sys.argv[1]); out.mkdir(parents=True, exist_ok=True); "
                    "import pcbx; (out / 'seen.json').write_text(json.dumps({'cwd': os.getcwd(), 'root': str(pcbx.ROOT), "
                    "'try': os.environ.get('PCBX_TRY')})); sys.exit(1)")
            original = runner.engine_command
            runner.engine_command = lambda row, in_dir, out_dir, backend, seed: [sys.executable, "-c", seen, str(out_dir)]
            try:
                summary, text = quiet(runner.benchmark, bench, rows, "t7", "L-704: a loop run", snapshot=True,
                                      try_id="L-704", heartbeat=False)
            finally:
                runner.engine_command = original
            self.assertIsNotNone(summary, text)
            folder = runner.SCRATCH / "engine_t7"
            row_dir = runner.RUNS / "t7" / "synth_unknown_parts.route"
            seen = runner.read_json(row_dir / "out" / "seen.json")
            self.assertEqual(Path(seen["cwd"]), folder)                   # the engine ran IN the snapshot ...
            self.assertEqual(Path(seen["root"]), folder)                  # ... and its pcbx.ROOT was the snapshot
            self.assertEqual(seen["try"], "L-704")
            self.assertFalse(folder.exists())                             # deleted when the run ended
            self.assertNotIn("PCBX_TRY", bench.env)
            run = runner.read_json(runner.RUNS / "t7" / "run.json")
            state = run["state"]
            self.assertEqual((state["snapshot"], run["try"], run["parts_changed"]), (True, "L-704", []))
            self.assertGreater(state["files"], 100)
            self.assertEqual(run["weakness"], "written")                  # made by a process started in the snapshot
            self.assertIn("# Weakness report of run t7", (runner.RUNS / "t7" / "weakness.md").read_text(encoding="utf-8"))
            weak = runner.read_json(runner.RUNS / "t7" / "weakness.json")
            self.assertEqual((weak["rows_run"], weak["full"], weak["try"], weak["lost"]["per_metric"]),
                             (1, False, "L-704", {"no_result": 100.0}))
            stored = runner.read_json(runner.RUNS / "t7" / "summary.json")
            self.assertEqual(stored["run"]["snapshot"], True)
            self.assertEqual((stored["run"]["try"], stored["run"]["one_state"], stored["run"]["jobs"]), ("L-704", True, 1))
            self.assertEqual(sorted(stored["run"]["fingerprint"]), ["engine", "judge", "judge_inputs", "knowledge"])
            self.assertIn("PCBX_TRY=L-704", stored["note"])
            self.assertIn("(snapshot)", stored["note"])
            self.assertIn("(in work/CHECKER/bench/tests/", (row_dir / "log.txt").read_text(encoding="utf-8"))
            self.assertEqual((stored["total_score"], stored["rows_scored"]), (0.0, 0))     # the frozen script's own keys

    @unittest.skipIf(QUICK, "copies the real pcbx/ (about 60 MB) and compiles it")
    def test_the_real_snapshot_holds_what_the_interface_names_and_nothing_of_the_holdout(self):
        with Sandbox():
            bench = runner.Bench()
            with runner.engine_state(bench, "real", True) as (state, parts):
                folder = bench.engine_root
                for name in ("pcbx/__init__.py", "pcbx/cli.py", "pcbx/checker/batch/weakness.py", "pcbx/improve.py",
                             "knowledge/hard_rules.yaml", "knowledge/preferences.yaml", "bench/reference_calc.py",
                             "bench/frozen/knowledge_snapshot/hard_rules.yaml", "boards/holdout_hashes.json"):
                    self.assertTrue((folder / name).is_file(), name)
                names = {path.relative_to(folder).parts[0] for path in folder.iterdir()}
                self.assertEqual(names, {"pcbx", "knowledge", "bench", "boards", "OWNER.json"})
                self.assertEqual([path.name for path in (folder / "boards").iterdir()], ["holdout_hashes.json"])
                self.assertFalse([path for path in folder.rglob("*") if path.is_dir() and path.name in ("tests", "_runs")])
                self.assertFalse((folder / "bench" / "score.py").exists())       # the judge's script stays where it is
                self.assertEqual(sorted(parts), ["engine", "judge", "judge_inputs", "knowledge"])
                self.assertIn("pcbx/board.py", parts["engine"])           # named as in the working tree
                self.assertIn("pcbx/checker/drc.py", parts["judge"])
                if state["stable"]:                                       # nobody saved a file during the copy
                    self.assertEqual(set(parts["engine"]), set(runner.fingerprint_parts()["engine"]))
                # the guard round the holdout boards works in the snapshot as in the tree: the list of hashes is
                # there, a benchmark input passes, nothing says "final evaluation" (no release in a normal snapshot);
                # and without the list the guard refuses every board instead of opening (coordinator, 2026-12-01)
                self.assertFalse((folder / "swarm").exists())
                board = ROOT / "bench" / "boards" / "synth_led_2layer" / "route" / "synth_led_2layer.kicad_pcb"
                ask = ("import sys; from pcbx import holdout; print(len(holdout.hashes())); holdout.guard(sys.argv[1]); "
                       "print('passes'); print(holdout.final_evaluation())")
                done = subprocess.run([sys.executable, "-c", ask, str(board)], cwd=str(folder), capture_output=True,
                                      text=True, env=bench.env)
                answers = done.stdout.split()
                self.assertEqual(done.returncode, 0, done.stderr[-400:])
                self.assertGreaterEqual(int(answers[0]), 2)
                self.assertEqual(answers[1:], ["passes", "False"])
                (folder / "boards" / "holdout_hashes.json").unlink()      # in the scratch copy only
                done = subprocess.run([sys.executable, "-c", ask, str(board)], cwd=str(folder), capture_output=True,
                                      text=True, env=bench.env)
                self.assertNotEqual(done.returncode, 0)
                self.assertNotIn("passes", done.stdout)
            self.assertFalse(folder.exists())


class FrozenEngine(unittest.TestCase):
    """pcbx v2 (K-006, swarm/DECISIONS.md D-009): `--engine DIR` - a run executes a snapshot of a frozen engine with
    its judge and its knowledge (v1.0.0 as tagged, for the floor) instead of a snapshot of the tree."""

    def frozen(self, box: Path) -> Path:
        folder = box / "v1.0.0"
        (folder / "pcbx" / "checker").mkdir(parents=True)
        (folder / "knowledge").mkdir()
        (folder / "pcbx" / "__init__.py").write_text(
            "from pathlib import Path\nROOT = Path(__file__).resolve().parents[1]\nFROZEN = 'v1.0.0'\n", encoding="utf-8")
        (folder / "pcbx" / "checker" / "__init__.py").write_text("JUDGE = 'v1.0.0'\n", encoding="utf-8")
        (folder / "knowledge" / "hard_rules.yaml").write_text("rules: []\n", encoding="utf-8")
        return folder

    def test_the_snapshot_is_a_copy_of_the_frozen_engine_and_nothing_of_the_tree(self):
        with Sandbox() as box:
            frozen = self.frozen(box)
            self.assertEqual(runner.ENGINE_SOURCE, ROOT)                  # without the option: the tree
            runner.ENGINE_SOURCE = frozen
            bench = runner.Bench()
            with runner.engine_state(bench, "frozen_run", True) as (state, parts):
                root = bench.engine_root
                self.assertEqual((state["snapshot"], state["engine_source"]), (True, runner.relative(frozen)))
                # the scorer is the tree's own bench/score.py whatever engine runs: run.json names it (K-007)
                self.assertEqual(state["scorer"], runner.sha256_of(runner.HERE / "score.py")[:12])
                self.assertEqual(len(state["scorer"]), 12)
                self.assertIn("FROZEN = 'v1.0.0'", (root / "pcbx" / "__init__.py").read_text(encoding="utf-8"))
                self.assertEqual(sorted(parts["engine"]), ["pcbx/__init__.py"])
                self.assertEqual(sorted(parts["judge"]), ["pcbx/checker/__init__.py"])
                self.assertEqual(sorted(parts["knowledge"]), ["knowledge/hard_rules.yaml"])
                self.assertFalse((root / "pcbx" / "route").exists())      # the tree's engine is not in it
                now = runner.fingerprint_parts(judge=bench.judge)        # what the end of a run compares with: the
                self.assertEqual(now["engine"], parts["engine"])         # frozen engine again, not the tree
                self.assertEqual(now["judge"], parts["judge"])
            self.assertFalse(root.exists())                               # the snapshot goes with the run
            with self.assertRaises(SystemExit):                           # a frozen engine is never executed "live"
                with runner.engine_state(bench, "frozen_live", False):
                    pass
        self.assertEqual(runner.ENGINE_SOURCE, ROOT)                      # the sandbox gave the tree back

    def test_the_command_line_takes_a_folder_with_an_engine_and_forgets_it_with_the_command(self):
        with Sandbox() as box:
            frozen = self.frozen(box)
            seen = []
            original = runner.benchmark

            def recorded(bench, rows, run_id, label, **kwargs):
                seen.append((runner.ENGINE_SOURCE, kwargs.get("snapshot")))
                return {"total_score": 0.0}

            runner.benchmark = recorded
            try:
                words = ["run", "--rows", "synth_unknown_parts.route", "--label", "the floor"]
                code, text = quiet(runner.main, words + ["--engine", str(box / "nothing_there")])
                self.assertEqual(code, 2)
                self.assertIn("no engine there", text)
                code, text = quiet(runner.main, words + ["--engine", str(frozen), "--live"])
                self.assertEqual(code, 2)
                self.assertIn("does not go with --live", text)
                code, text = quiet(runner.main, words + ["--engine", str(frozen)])
                self.assertEqual(code, 0)
                self.assertIn('"engine_source": "' + runner.relative(frozen) + '"', text)      # the END line names it
                code, text = quiet(runner.main, words)
                self.assertEqual(code, 0)
                self.assertNotIn("engine_source", text)
            finally:
                runner.benchmark = original
            self.assertEqual(seen, [(frozen.resolve(), True), (ROOT, True)])   # the choice ends with its command


class EngineFacts(unittest.TestCase):
    """What the engine says about its own run is kept in row.json (it outlives the cleaning of out/)."""

    def out_folder(self, box: Path) -> Path:
        out = box / "out"
        out.mkdir()
        runner.write_json(out / "run.json", {
            "command": "route", "backend": "own", "seed": 0, "seconds": 41.5, "exit_code": 1, "connections_total": 137,
            "connections_open": 3, "nets_open": ["/A", "/B"], "deviations": 2,
            "gate": {"ok": True, "breaks": [], "inherited": [{"rule": "HR-MFG-03"}]},
            "improvements": {"kept": ["L-701"], "trying": ["L-704"], "used": ["L-701", "L-704"]},
            "new_items": {"tracks": ["uuid"] * 500}, "versions": {"pcbx": "0.1.0", "kicad": "9.0.6"}})
        (out / "open_nets.csv").write_text(
            "net,class,gap_mm,end_a,end_b,layer_a,layer_b,blocker_class,blocker,fix_1,fix_1_cost,fix_2,fix_2_cost,tries\n"
            "/A,slow_digital,3.2,U1.3,R4.1,F.Cu,F.Cu,end_boxed_in,\"/B, /C\",reroute_hemming_net,2,move_passive,5,3\n"
            "/A,slow_digital,1.0,U1.4,R5.1,F.Cu,B.Cu,ends_free_no_path,/VBUS,rip_up_reroute,2,other_layer_pair,2,2\n"
            "/B,power_rail,8.0,J1.1,U2.1,F.Cu,F.Cu,ends_free_no_path,/GND,pour_link,2,edge_trunk,4,1\n", encoding="utf-8")
        (out / "deviations.csv").write_text(
            "time,stage,net_or_part,kind,item,other,value,limit,reason,recovery_step\n"
            "t,route,/A,neck,seg,,0.1,0.15,pinch,neck_down\nt,route,C12,nudge,C12,,0.4,1.0,room,move_passive\n",
            encoding="utf-8")
        return out

    def test_run_json_and_the_two_csv_files_are_counted(self):
        with Sandbox() as box:
            facts = runner.engine_facts(self.out_folder(box))
            engine = facts["engine"]
            self.assertEqual((engine["backend"], engine["connections_open"], engine["nets_open"], engine["deviations"]),
                             ("own", 3, 2, 2))
            self.assertEqual(engine["gate"], {"ok": True, "breaks": []})
            self.assertEqual(engine["improvements"]["used"], ["L-701", "L-704"])
            self.assertNotIn("new_items", engine)                         # the uuid lists stay in the run folder
            self.assertEqual(facts["open_nets"], {"rows": 3, "by_blocker_class": {"end_boxed_in": 1, "ends_free_no_path": 2},
                                                  "by_class": {"slow_digital": 2, "power_rail": 1},
                                                  "names": ["/A", "/A", "/B"]})
            self.assertEqual(facts["deviations"]["by_kind"], {"neck": 1, "nudge": 1})
            self.assertEqual(facts["deviations"]["by_recovery_step"], {"neck_down": 1, "move_passive": 1})
            self.assertEqual(runner.engine_facts(box / "nothing here"), {})
            runner.write_json(box / "out" / "run.json", {"gate": "drc only"})
            self.assertEqual(runner.engine_facts(box / "out")["engine"]["gate"], "drc only")

    def test_a_backend_whose_program_crashed_is_kept_in_the_row(self):
        """K-039 (B-335): run.json names `backend_failed` at its top where a backend's program crashed - the row keeps
        the names, the exits and the last line; a healthy run has no such key in its row."""
        with Sandbox() as box:
            out = self.out_folder(box)
            self.assertNotIn("backend_failed", runner.engine_facts(out)["engine"])
            run = runner.read_json(out / "run.json")
            run["backend_failed"] = [{"name": "freerouting", "exit": 1, "last": "AccessDeniedException: C:\\Windows\\x.dsn " + "x" * 400},
                                     "not a row", {"name": "fastroute", "exit": None, "last": None}]
            runner.write_json(out / "run.json", run)
            kept = runner.engine_facts(out)["engine"]["backend_failed"]
            self.assertEqual([(entry["name"], entry["exit"]) for entry in kept], [("freerouting", 1), ("fastroute", None)])
            self.assertEqual(len(kept[0]["last"]), 200)                       # the last line is cut, not the count
            self.assertEqual(kept[1]["last"], "")
            for empty in ([], None, "freerouting"):
                run["backend_failed"] = empty
                runner.write_json(out / "run.json", run)
                self.assertNotIn("backend_failed", runner.engine_facts(out)["engine"], empty)

    def test_a_row_keeps_what_its_engine_reported(self):
        with Sandbox() as box:
            bench, row = runner.Bench(), one_row("synth_unknown_parts.route")
            source = self.out_folder(box)
            copy = ("import shutil, sys; shutil.copytree(sys.argv[1], sys.argv[2], dirs_exist_ok=True); sys.exit(1)")
            original = runner.engine_command
            runner.engine_command = lambda row, in_dir, out_dir, backend, seed: [
                sys.executable, "-c", copy, str(source), str(out_dir)]
            try:
                record = runner.run_row(bench, runner.RUNS / "t8", row)
            finally:
                runner.engine_command = original
            self.assertEqual((record["exit_code"], record["board"], record["time_limit_s"], record["over_limit"]),
                             (1, False, 600, False))
            self.assertEqual(record["open_nets"]["by_blocker_class"], {"end_boxed_in": 1, "ends_free_no_path": 2})
            self.assertEqual(record["engine"]["improvements"]["trying"], ["L-704"])
            self.assertEqual(runner.read_json(runner.RUNS / "t8" / row["id"] / "row.json")["deviations"]["rows"], 2)


class StaleReferences(unittest.TestCase):
    """ACCEPTANCE 5: when the judge or the judge inputs of a board change, its human reference is judged again
    before any comparison."""

    PARTS = {"judge": {"pcbx/checker/drc.py": "aaa"}, "engine": {}, "knowledge": {}, "judge_inputs": {}}

    def setUp(self):
        self.sandbox = Sandbox()
        self.box = self.sandbox.__enter__()
        self.bench = runner.Bench()
        self.rows = self.bench.select(rows="synth_led_2layer.route,synth_led_2layer.place,synth_unknown_parts.route")
        judge = runner.JUDGE / "synth_led_2layer"
        judge.mkdir(parents=True)
        (judge / "classes.json").write_text('{"nets": {}}', encoding="utf-8")
        (judge / "currents.json").write_text("{}", encoding="utf-8")

    def tearDown(self):
        self.sandbox.__exit__(None, None, None)

    def stamp(self, parts=None):
        runner.write_json(runner.BASELINE / "baseline.json", {"schema": 1, "rows": {
            row["id"]: runner.judged_with(self.bench, row, parts or self.PARTS) for row in self.rows}})

    def test_a_reference_is_stale_when_the_judge_or_its_inputs_are_not_those_it_was_judged_with(self):
        both = ["synth_led_2layer.route", "synth_led_2layer.place"]
        self.assertEqual(runner.stale_baseline_rows(self.bench, self.rows, self.PARTS), both)       # never judged with them
        self.stamp()
        self.assertEqual(runner.stale_baseline_rows(self.bench, self.rows, self.PARTS), [])
        other_judge = dict(self.PARTS, judge={"pcbx/checker/drc.py": "bbb"})
        self.assertEqual(runner.stale_baseline_rows(self.bench, self.rows, other_judge), both)      # the checker changed
        (runner.JUDGE / "synth_led_2layer" / "currents.json").write_text('{"nets": {"/VBUS": 0.5}}', encoding="utf-8")
        self.assertEqual(runner.stale_baseline_rows(self.bench, self.rows, self.PARTS), both)       # a judge input changed
        # synth_unknown_parts has no judge inputs: its reference is KiCad's alone and is never stale
        self.assertNotIn("synth_unknown_parts.route", runner.stale_baseline_rows(self.bench, self.rows, other_judge))

    def run_with(self, **kwargs):
        judged = []

        def fake_baseline(bench, rows, force=False, jobs=1, heartbeat=True, snapshot=False, parts=None):
            judged.append(([row["id"] for row in rows], force, parts is not None))
            self.stamp(parts)
            return 0

        engine, baseline, parts_of = runner.engine_command, runner.baseline, runner.fingerprint_parts
        runner.engine_command = lambda *_args, **_kwargs: [sys.executable, "-c", "pass"]
        runner.baseline = fake_baseline
        runner.fingerprint_parts = lambda root=None, judge=None: dict(self.PARTS)     # a checker nobody edits meanwhile
        try:
            summary, text = quiet(runner.benchmark, self.bench, self.rows, kwargs.pop("run_id"), "a run", heartbeat=False,
                                  **kwargs)
        finally:
            runner.engine_command, runner.baseline, runner.fingerprint_parts = engine, baseline, parts_of
        return judged, summary, text

    def test_a_run_judges_its_stale_references_first_or_says_that_it_did_not(self):
        judged, summary, text = self.run_with(run_id="t9")
        self.assertEqual(judged, [])                                      # not asked to: they are counted and named
        self.assertIn("BASELINE NOT OF THIS JUDGE: the human reference of 2 rows", summary["note"])
        self.assertEqual(summary["run"]["baseline_stale"], 2)
        self.assertEqual(runner.read_json(runner.RUNS / "t9" / "run.json")["baseline_stale"],
                         ["synth_led_2layer.route", "synth_led_2layer.place"])
        judged, summary, text = self.run_with(run_id="t10", rebaseline=True)
        self.assertEqual(judged, [(["synth_led_2layer.route", "synth_led_2layer.place"], True, True)])
        self.assertIn("judging them again first (ACCEPTANCE 5)", text)
        self.assertNotIn("BASELINE NOT OF THIS JUDGE", summary["note"])
        run = runner.read_json(runner.RUNS / "t10" / "run.json")
        self.assertEqual((run["baseline_stale"], len(run["baseline_judged_again"])), ([], 2))
        self.assertNotEqual(run["baseline"], runner.read_json(runner.RUNS / "t9" / "run.json")["baseline"])
        judged, _summary, _text = self.run_with(run_id="t11", rebaseline=True)
        self.assertEqual(judged, [])                                      # nothing is stale any more


class Writers(unittest.TestCase):
    """A file of the runner that another process reads at that instant cannot be replaced or removed on Windows
    (PermissionError; the coordinator's measurement of 2026-12-01 22:25). run.json and row.json are written in the
    main flow of a run: the writers wait for the reader instead of ending a judged run."""

    def setUp(self):
        self.sandbox = Sandbox()
        self.box = self.sandbox.__enter__()
        self.saved = (runner.REPLACE_TRIES, runner.REPLACE_WAIT_S, os.replace)

    def tearDown(self):
        runner.REPLACE_TRIES, runner.REPLACE_WAIT_S, os.replace = self.saved
        self.sandbox.__exit__(None, None, None)

    def test_a_write_that_a_reader_blocks_is_tried_again_and_goes_through(self):
        target = self.box / "run.json"
        runner.write_json(target, {"state": "old"})
        calls, real = [], os.replace

        def blocked_three_times(source, destination):
            calls.append(Path(destination).name)
            if len(calls) <= 3:
                raise PermissionError(13, "the process cannot access the file", str(destination))
            return real(source, destination)

        os.replace, runner.REPLACE_WAIT_S = blocked_three_times, 0.0
        runner.write_json(target, {"state": "new"})
        self.assertEqual(calls, ["run.json"] * 4)
        self.assertEqual(runner.read_json(target), {"state": "new"})
        self.assertFalse(target.with_suffix(".json.tmp").exists())

    def test_a_write_that_never_goes_through_raises_and_the_old_file_stays(self):
        target = self.box / "run.json"
        runner.write_json(target, {"state": "old"})
        calls = []

        def always_blocked(source, destination):
            calls.append(1)
            raise PermissionError(13, "the process cannot access the file", str(destination))

        os.replace, runner.REPLACE_WAIT_S, runner.REPLACE_TRIES = always_blocked, 0.0, 7
        with self.assertRaises(PermissionError):
            runner.write_json(target, {"state": "new"})
        self.assertEqual(len(calls), 7)
        self.assertEqual(runner.read_json(target), {"state": "old"})

    def test_the_tries_of_a_real_run_are_fifty_a_tenth_of_a_second_apart(self):
        self.assertEqual((runner.REPLACE_TRIES, runner.REPLACE_WAIT_S), (50, 0.1))

    @unittest.skipUnless(os.name == "nt", "the sharing rules of Windows")
    def test_a_file_that_a_reader_really_holds_open_is_replaced_and_removed_when_the_reader_lets_go(self):
        import threading
        target, lock = self.box / "row.json", self.box / "RUNNING.json"
        runner.write_json(target, {"state": "old"})
        runner.write_json(lock, {"run_id": "x"})
        readers = [open(target, "rb"), open(lock, "rb")]       # Python opens without the right to delete under it
        scrap = self.box / "nothing.tmp"
        scrap.write_text("x", encoding="utf-8")
        with self.assertRaises(PermissionError):
            os.replace(scrap, target)                          # what a plain replace does under a reader
        runner.REPLACE_WAIT_S = 0.05
        release = threading.Timer(0.4, lambda: [handle.close() for handle in readers])
        release.start()
        try:
            runner.write_json(target, {"state": "new"})        # waits for the reader, then goes through
            self.assertTrue(runner.remove_file(lock))
        finally:
            release.cancel()
            for handle in readers:
                handle.close()
        self.assertEqual(runner.read_json(target), {"state": "new"})
        self.assertFalse(lock.exists())
        self.assertTrue(runner.remove_file(lock))              # a file that is not there is gone

    @unittest.skipUnless(os.name == "nt", "the sharing rules of Windows")
    def test_the_folder_of_an_earlier_try_is_removed_when_the_reader_of_one_of_its_files_lets_go(self):
        import threading
        row_dir = self.box / "run" / "a.route"
        (row_dir / "out").mkdir(parents=True)
        (row_dir / "row.json").write_text("{}", encoding="utf-8")
        (row_dir / "out" / "report.md").write_text("old", encoding="utf-8")
        reader = open(row_dir / "out" / "report.md", "rb")     # a chat that reads the old report with plain open()
        with self.assertRaises(PermissionError):
            shutil.rmtree(row_dir)                             # what the bare call did at the start of a row
        self.assertTrue(row_dir.exists())                      # ... and it leaves a half-removed folder behind
        runner.REPLACE_WAIT_S = 0.05
        release = threading.Timer(0.4, reader.close)
        release.start()
        try:
            runner.remove_tree(row_dir)
        finally:
            release.cancel()
            reader.close()
        self.assertFalse(row_dir.exists())
        runner.remove_tree(row_dir)                            # a folder that is not there is gone

    @unittest.skipUnless(os.name == "nt", "the sharing rules of Windows")
    def test_a_folder_whose_file_stays_open_is_not_written_into(self):
        row_dir = self.box / "run" / "a.route"
        row_dir.mkdir(parents=True)
        (row_dir / "row.json").write_text("{}", encoding="utf-8")
        runner.REPLACE_WAIT_S, runner.REPLACE_TRIES = 0.0, 5
        with open(row_dir / "row.json", "rb"):
            with self.assertRaises(PermissionError):
                runner.remove_tree(row_dir)
        self.assertTrue((row_dir / "row.json").is_file())

    def test_a_row_and_a_copy_of_a_stage_folder_remove_their_old_folder_with_that_patience(self):
        text = Path(runner.__file__).read_text(encoding="utf-8")
        external = (Path(runner.__file__).parent / "external_routers.py").read_text(encoding="utf-8")
        self.assertNotIn("shutil.rmtree(row_dir)", text)
        self.assertNotIn("shutil.rmtree(row_dir)", external)
        self.assertEqual(external.count("runner.remove_tree(row_dir)"), 2)
        self.assertEqual(text.count("remove_tree(row_dir)"), 1)


# a stand-in row for the memory tests: argv = board to write, file to wait for, seconds to wait at most.
# It holds no memory worth the name and never sleeps a fixed time: it ends when its file appears.
STAND_IN_ROW = """
import pathlib, sys, time
out, go, patience = pathlib.Path(sys.argv[1]), pathlib.Path(sys.argv[2]), float(sys.argv[3])
deadline = time.time() + patience
while not go.exists() and time.time() < deadline:
    time.sleep(0.05)
out.parent.mkdir(parents=True, exist_ok=True)
out.write_text("(a result board)", encoding="utf-8")
"""

# a process that really holds memory, with a child that holds more: argv = megabytes, megabytes of the child, seconds
REAL_TREE = """
import subprocess, sys, time
megabytes, child, seconds = int(sys.argv[1]), int(sys.argv[2]), float(sys.argv[3])
block = bytearray(b"\\x01") * (megabytes * 1024 * 1024)          # written, so that it is in the working set
subprocess.Popen([sys.executable, "-c", "import time; b = bytearray(b'\\\\x01') * (%d * 1024 * 1024); "
                  "time.sleep(%f)" % (child, seconds)])
time.sleep(seconds)
"""

MEMORY_ROWS = ("synth_led_2layer.route", "synth_led_6layer.route", "synth_unknown_parts.route")
SHORT_MB = 1024.0        # below this a PC is "short of memory" in the stories of these tests (v1's limit of the stop)


class Readings:
    """What a memory watch is TOLD in a test, in place of what it would read from the PC: the free memory and the
    megabytes of every row's process tree.

    `free_mb`, `row_mb`: numbers, or functions of this object - the story of a test (the PC is short of memory as
    soon as all rows run side by side; one row is huge by then).
    `release`: called at every sample; it returns the rows whose stand-in process may end now - a row of these
    tests waits for that and never for a number of seconds, so no test depends on how fast the PC is."""

    def __init__(self, box: Path, free_mb, row_mb, release=None):
        self.box, self.free_mb, self.row_mb, self.release = box, free_mb, row_mb, release
        self.samples, self.errors = 0, []
        self.side_by_side = 0                                  # samples in which all three rows were running
        self.short = 0                                         # ... and the PC was told to be short of memory
        (box / "go").mkdir(parents=True, exist_ok=True)

    def go_file(self, row_id: str) -> Path:
        return self.box / "go" / row_id

    def let_go(self, rows) -> None:
        for row_id in rows:
            self.go_file(row_id).write_text("go", encoding="utf-8")

    def running(self) -> set:
        watch = runner.MEMORY
        return {step["row"] for step in list(watch.steps.values())} if watch is not None else set()

    def free(self) -> float:                                   # stands in for runner.free_memory_mb: once per sample
        try:
            self.samples += 1
            all_running = self.running() >= set(MEMORY_ROWS)
            if all_running:
                self.side_by_side += 1
            free = float(self.free_mb(self) if callable(self.free_mb) else self.free_mb)
            if all_running and free < SHORT_MB:
                self.short += 1
            if self.release is not None:
                self.let_go(self.release(self))
            return free
        except Exception as error:                             # the watch would swallow it: keep it for the test
            self.errors.append(repr(error))
            raise

    def tree(self, pid, table=None, created=None) -> list:     # stands in for runner.tree_processes
        try:
            watch = runner.MEMORY
            row = next((step["row"] for step in list(watch.steps.values()) if step["pid"] == pid), None)
            size = self.row_mb(self, row) if callable(self.row_mb) else self.row_mb.get(row, 0.0)
            return [{"pid": pid, "name": "python.exe", "mb": float(size)}]
        except Exception as error:
            self.errors.append(repr(error))
            raise


class MemoryOfARow(unittest.TestCase):
    """pcbx v2, task K-006 (the owner's order: no memory rules at all): the process tree of every row is MEASURED for
    the report, and nothing is started, delayed or ended because of memory - v1's emergency stop (K-216) is gone.

    In every test but one the watch is TOLD its readings (class Readings, or plain stand-ins): the free memory of
    the PC and the megabytes of each row's tree. No test reads how much memory the PC has and none waits a number
    of seconds for something to happen - so what four other chats do to the PC meanwhile cannot change a result.
    The rows of the runs are small real processes that end when the readings let them go.
    ONE test, marked slow, measures real processes that really hold their memory."""

    PATCHED = ("MEMORY_SAMPLE_S", "engine_command", "score_command", "process_table", "process_created",
               "tree_processes", "working_set_mb", "free_memory_mb")

    def setUp(self):
        self.sandbox = Sandbox()
        self.box = self.sandbox.__enter__()
        self.bench = runner.Bench()
        self.saved = {name: getattr(runner, name) for name in self.PATCHED}
        self.readings: Optional[Readings] = None

        def stand_in(row, in_dir, out_dir, backend, seed):
            board = Path(out_dir) / (Path(row["input"]).stem + ".kicad_pcb")
            return [sys.executable, "-c", STAND_IN_ROW, str(board), str(self.readings.go_file(row["id"])), "90"]

        def score_stub(row, board, check, seconds, out, human):
            write = "import sys; open(sys.argv[1], 'w').write(sys.argv[2])"
            return [sys.executable, "-c", write, str(out), json.dumps(fake_score(row["id"], score=60.0))]

        runner.engine_command, runner.score_command = stand_in, score_stub

    def tearDown(self):
        for name, value in self.saved.items():
            setattr(runner, name, value)
        self.sandbox.__exit__(None, None, None)

    def told(self, free_mb, row_mb, release=None) -> Readings:
        """The watch of the next run reads from `Readings`."""
        self.readings = Readings(self.box, free_mb, row_mb, release)
        runner.MEMORY_SAMPLE_S = 0.05                          # how often it looks: quick tests
        runner.process_table = lambda: {}
        runner.free_memory_mb, runner.tree_processes = self.readings.free, self.readings.tree
        return self.readings

    def run_rows(self, run_id, jobs=3):
        chosen = self.bench.select(rows=",".join(MEMORY_ROWS))
        summary, text = quiet(runner.benchmark, self.bench, chosen, run_id, "stand-in rows", jobs=jobs, heartbeat=False)
        self.assertIsNotNone(summary, text)
        run = runner.read_json(runner.RUNS / run_id / "run.json")
        return summary, text, run

    def what_happened(self, run_id) -> str:
        """For the message of a failed assertion: every row's record and the end of its log, what the watch wrote
        and what it was told - a failure must say which row and why."""
        run = runner.read_json(runner.RUNS / run_id / "run.json", {}) or {}
        lines = [f"run {run_id}: memory {json.dumps(run.get('memory'))[:1500]}",
                 f"readings: {self.readings.samples} samples, side by side in {self.readings.side_by_side}, short in "
                 f"{self.readings.short}, errors {self.readings.errors[:3]}"]
        for row_id, record in sorted((run.get("records") or {}).items()):
            log = runner.RUNS / run_id / row_id / "log.txt"
            tail = log.read_text(encoding="utf-8", errors="replace").splitlines()[-8:] if log.is_file() else []
            lines += [f"{row_id}: {json.dumps(record)[:700]}"] + [f"    {line[:240]}" for line in tail]
        return "\n".join(lines)

    # ------------------------------------------------------------------ no memory rule
    def test_the_runner_has_no_memory_limit_and_the_watch_no_way_to_end_a_step(self):
        import inspect
        for name in ("MEMORY_ROW_MB", "MEMORY_FREE_MB", "MEMORY_SHORT_S"):                 # v1's three limits are gone
            self.assertFalse(hasattr(runner, name), name)
        self.assertTrue(0 < runner.MEMORY_SAMPLE_S <= 5.0)                 # it still looks at least every 5 s
        watch = runner.MemoryWatch()
        for name in ("end_tree", "ended", "short_outside", "clock"):                       # ... with the stop itself
            self.assertFalse(hasattr(watch, name), name)
        self.assertEqual(list(inspect.signature(watch.register).parameters), ["row_id", "title", "pid"])   # no handle
        code = inspect.getsource(runner.MemoryWatch) + inspect.getsource(runner.RowMemory)
        for word in ("end_child", "end_process_tree", "TerminateJobObject", ".kill(", ".terminate(", "close_job"):
            self.assertNotIn(word, code)
        self.assertIn("none", watch.summary()["acts"])
        text = Path(runner.__file__).read_text(encoding="utf-8")
        for word in ('"ended": "memory"', "ENDED FOR MEMORY", "PC SHORT OF MEMORY", "ended=\"memory\""):
            self.assertNotIn(word, text)                                   # nothing of a run says so any more

    # ------------------------------------------------------------------ what belongs to a row
    def tell_processes(self, table, created, megabytes):
        runner.process_table = lambda: dict(table)
        runner.process_created = lambda pid: created.get(pid)
        runner.working_set_mb = lambda pid: float(megabytes.get(pid, 0.0))

    def test_a_tree_is_the_process_and_what_it_started_never_a_program_that_was_there_before(self):
        """Windows keeps for a process the ID its starter had and gives the id of an ended process to a new one: a
        program whose starter has ended (a background job of another chat) then has the id of a NEW process as its
        parent id. Such a program was running before that process existed - it is not counted to it."""
        self.tell_processes(
            table={10: (1, "python.exe"),           # the step of a row
                   11: (10, "python.exe"), 12: (11, "kicad-cli.exe"), 13: (10, "conhost.exe"),      # what it started
                   20: (10, "java.exe"),            # a job of somebody else: its starter had the id 10 and has ended
                   21: (20, "java.exe"),            # ... and what that job started later
                   30: (10, "System")},             # a process that cannot be asked when it was created
            created={1: 5, 10: 1000, 11: 1001, 12: 1005, 13: 1000, 20: 400, 21: 2000},
            megabytes={10: 50, 11: 200, 12: 300, 13: 7, 20: 5000, 21: 900, 30: 60})
        tree = runner.tree_processes(10)
        self.assertEqual(tree[0], {"pid": 10, "name": "python.exe", "mb": 50.0})          # the process itself first
        self.assertEqual(sorted(entry["pid"] for entry in tree), [10, 11, 12, 13])
        self.assertEqual(runner.tree_memory_mb(10), 557.0)                 # not 6517: the 5000 + 900 + 60 MB are not its
        self.assertEqual(runner.process_tree(10), ["conhost.exe", "kicad-cli.exe", "python.exe"])     # names below it
        self.assertEqual(runner.tree_memory_mb(20), 5900.0)                # the job itself is measured whole
        self.assertEqual(runner.tree_processes(10, created=1000), tree)    # named by id AND creation time: this one
        self.assertEqual(runner.tree_processes(10, created=999), [])       # the id has passed to another process
        self.assertEqual(runner.tree_processes(99), [])                    # a process that is gone holds nothing
        self.assertEqual(runner.tree_memory_mb(99), 0.0)

    def test_a_step_is_named_by_id_and_creation_time_a_later_owner_of_the_id_is_not_measured(self):
        created = {7: 100}
        self.tell_processes(table={7: (1, "python.exe")}, created=created, megabytes={7: 9000})
        runner.free_memory_mb = lambda: 100.0
        watch = runner.MemoryWatch()
        key = watch.register("row", "pcbx route", 7)
        created[7] = 200                                       # the step has ended and its id belongs to a new process
        watch.sample()
        self.assertEqual(watch.unregister(key), {"peak_mb": 0.0})          # 9000 MB under that id are not the row's

    # ------------------------------------------------------------------ the watch, sample by sample
    def test_the_watch_takes_the_peaks_and_the_least_free_memory_and_nothing_follows_from_them(self):
        """The story that ended two rows in v1 (4000 and 3500 MB while the PC had 400 MB free): here it is written
        down, sample after sample, and every step stays registered until its row is over."""
        sizes, free = {101: 900.0, 102: 4000.0, 103: 3500.0}, [5000.0]
        runner.process_table = lambda: {}
        runner.process_created = lambda pid: 1
        runner.tree_processes = lambda pid, table=None, created=None: [
            {"pid": pid, "name": "python.exe", "mb": sizes.get(pid, 0.0) - 100.0}, {"pid": pid + 1000, "name": "kicad-cli.exe", "mb": 100.0}]
        runner.free_memory_mb = lambda: free[0]
        watch = runner.MemoryWatch()
        keys = {pid: watch.register(f"row{pid}", "pcbx route", pid) for pid in sizes}
        watch.sample()                                         # 5000 MB free: peaks are taken
        self.assertEqual(watch.free_min_mb, 5000.0)
        for free[0] in (400.0, 100.0, 0.0, 250.0):             # short, shorter, nothing left, a little again
            sizes[102] += 1000.0                               # ... while the largest row keeps growing
            watch.sample()
            self.assertEqual(sorted(step["pid"] for step in watch.steps.values()), [101, 102, 103])   # all still there
        self.assertEqual((watch.samples, watch.free_min_mb), (5, 0.0))
        self.assertEqual(watch.summary()["peak_memory_mb"], None)          # a row counts when its step is over
        self.assertEqual(watch.unregister(keys[102]), {"peak_mb": 8000.0})
        self.assertEqual(watch.unregister(keys[101]), {"peak_mb": 900.0})
        self.assertEqual(watch.unregister(keys[101]), {"peak_mb": None})   # a step is counted once
        free[0] = 6000.0
        watch.sample()                                         # the PC has memory again: the least stays the least
        summary = watch.summary()
        self.assertEqual((summary["peak_memory_mb"], summary["peak_row"], summary["free_min_mb"]), (8000.0, "row102", 0.0))
        self.assertEqual(summary["rows_peak_mb"], {"row101": 900.0, "row102": 8000.0})     # row103 is still running
        self.assertEqual(set(summary), {"sample_s", "samples", "peak_memory_mb", "peak_row", "rows_peak_mb", "free_min_mb",
                                        "measured", "acts"})               # no limit, no row ended, no episode

    def test_a_reading_that_cannot_be_had_ends_nothing_either(self):
        runner.process_table = lambda: {}
        runner.process_created = lambda pid: 1
        runner.tree_processes = lambda pid, table=None, created=None: [{"pid": pid, "name": "python.exe", "mb": 12.0}]
        runner.free_memory_mb = lambda: None                   # Windows did not say
        watch = runner.MemoryWatch()
        key = watch.register("row", "pcbx route", 5)
        watch.sample()
        self.assertEqual((watch.free_min_mb, watch.unregister(key)), (None, {"peak_mb": 12.0}))

    # ------------------------------------------------------------------ whole runs, the watch told its readings
    def test_three_rows_side_by_side_on_a_pc_without_memory_all_finish_and_are_scored(self):
        """v1 ended the large row here ("ended: memory", no score). v2: the PC may lag - every row runs to its end."""
        large, others = MEMORY_ROWS[0], list(MEMORY_ROWS[1:])
        readings = self.told(
            row_mb=lambda told, row: 9000.0 if row == large and told.side_by_side else 900.0,       # it grows when all run
            free_mb=lambda told: 100.0 if told.side_by_side else 6000.0,                            # ... the PC is short
            release=lambda told: MEMORY_ROWS if told.short >= 8 else [])     # short for 8 samples, all three running
        summary, text, run = self.run_rows("m1")
        happened = self.what_happened("m1")
        self.assertEqual(readings.errors, [], happened)
        self.assertGreaterEqual(readings.short, 8, happened)   # the story was told: short of memory, a row at 9000 MB
        records = run["records"]
        self.assertEqual(summary["rows_scored"], 3, happened)  # ... and every row finished and was judged
        for row_id in MEMORY_ROWS:
            record = records[row_id]
            self.assertEqual((record["exit_code"], record["board"], record["scored"]), (0, True, True), happened)
            self.assertNotIn("ended", record)
            self.assertNotIn("memory", record)
            self.assertFalse(record["ended_at_limit"])
            self.assertEqual(runner.read_json(runner.RUNS / "m1" / row_id / "score.json")["score"], 60.0)
            log = (runner.RUNS / "m1" / row_id / "log.txt").read_text(encoding="utf-8")
            self.assertNotIn("ENDED", log)                     # neither at a limit nor for anything else
            self.assertNotIn("ended: memory", log)
        self.assertEqual((records[large]["peak_memory_mb"], records[large]["peak_memory_step"]), (9000.0, "pcbx route"))
        self.assertIn("process tree at most 9000 MB", (runner.RUNS / "m1" / large / "log.txt").read_text(encoding="utf-8"))
        for row_id in others:
            self.assertEqual(records[row_id]["peak_memory_mb"], 900.0)
        memory = run["memory"]
        self.assertEqual((memory["peak_memory_mb"], memory["peak_row"], memory["free_min_mb"]), (9000.0, large, 100.0))
        self.assertEqual(memory["rows_peak_mb"], {large: 9000.0, others[0]: 900.0, others[1]: 900.0})
        self.assertTrue(memory["measured"])
        for key in ("rows_ended", "short_outside", "rows_above_limit", "row_limit_mb", "free_limit_mb", "short_s"):
            self.assertNotIn(key, memory)                      # no limit and nobody ended: nothing to say about either
        self.assertEqual(summary["run"]["memory"], {"peak_memory_mb": 9000.0, "peak_row": large, "free_min_mb": 100.0,
                                                    "measured": True})
        self.assertNotIn("MEMORY", summary["note"])
        self.assertNotIn("NO SCORE", text)
        self.assertIn("PROGRESS 0/3 rows", text)               # what the job's log shows of a run: where it stands
        self.assertIn("PROGRESS 3/3 rows", text)

    def test_a_run_has_the_same_scores_with_and_without_the_watch(self):
        readings = self.told(free_mb=8000.0, row_mb={row_id: 30.0 for row_id in MEMORY_ROWS},
                             release=lambda told: MEMORY_ROWS if told.side_by_side >= 2 else [])
        with_watch, _text, run = self.run_rows("m3")
        happened = self.what_happened("m3")
        self.assertEqual(readings.errors, [], happened)
        self.assertTrue(run["memory"]["measured"])
        self.assertEqual([record["peak_memory_mb"] for record in run["records"].values()], [30.0, 30.0, 30.0], happened)
        runner.MEMORY_SAMPLE_S = 0                             # no watch thread at all: nobody is told anything
        readings.let_go(MEMORY_ROWS)
        without, _text, bare = self.run_rows("m4")
        self.assertFalse(bare["memory"]["measured"])
        self.assertEqual((bare["memory"]["peak_memory_mb"], bare["memory"]["peak_row"]), (None, None))
        self.assertEqual([record["peak_memory_mb"] for record in bare["records"].values()], [None, None, None])
        for row_id in MEMORY_ROWS:
            self.assertEqual((runner.RUNS / "m3" / row_id / "score.json").read_bytes(),
                             (runner.RUNS / "m4" / row_id / "score.json").read_bytes())      # byte for byte
        self.assertEqual(with_watch["total_score"], without["total_score"])
        self.assertEqual([(row["row"], row["score"]) for row in with_watch["rows"]],
                         [(row["row"], row["score"]) for row in without["rows"]])

    # ------------------------------------------------------------------ the one test with real processes
    @unittest.skipIf(QUICK, "starts processes that hold 140 MB and measures them as Windows reports them")
    @unittest.skipUnless(os.name == "nt", "the memory of a process tree as Windows reports it")
    def test_real_processes_a_tree_is_measured_with_everything_below_it_and_left_running(self):
        process, job = runner.start_in_job([sys.executable, "-c", REAL_TREE, "80", "60", "300"])
        self.assertIsNotNone(job)                              # the step sits in a job object of its own (D-209)
        try:
            deadline, tree = time.time() + 120.0, 0.0          # a wait for a state, with a generous end: not a timing
            while tree < 140.0 and time.time() < deadline:
                time.sleep(0.2)
                tree = runner.tree_memory_mb(process.pid)
            self.assertGreaterEqual(tree, 140.0)               # the process (80 MB) and its child (60 MB) ...
            self.assertLess(runner.working_set_mb(process.pid), tree - 55.0)       # ... which the process alone does not show
            members = runner.tree_processes(process.pid)
            self.assertEqual(members[0]["pid"], process.pid)
            self.assertGreaterEqual(sum(1 for entry in members if entry["name"].lower().startswith("python")), 2)
            self.assertEqual(runner.process_tree(process.pid), sorted(entry["name"] for entry in members[1:]))
            born = {entry["pid"]: runner.process_created(entry["pid"]) for entry in members}
            self.assertTrue(all(moment is not None and moment >= born[process.pid] for moment in born.values()))
            self.assertGreater(runner.free_memory_mb(), 0.0)   # the PC's own reading exists (its value is not judged)
            # the watch on it, told that the PC has no memory left at all: it measures, and the tree goes on running
            runner.free_memory_mb = lambda: 0.0
            watch = runner.MemoryWatch()
            key = watch.register("row", "pcbx route", process.pid)
            for _sample in range(5):
                watch.sample()
            self.assertIsNone(process.poll())                  # the step itself ...
            self.assertEqual({pid for pid, moment in born.items() if runner.process_created(pid) == moment}, set(born))
            # ... and everything below it are the processes they were
            seen = watch.unregister(key)
            self.assertGreaterEqual(seen["peak_mb"], 140.0)
            self.assertEqual(set(seen), {"peak_mb"})
            self.assertEqual(watch.free_min_mb, 0.0)
        finally:
            runner.end_child(process, job)                 # the test ends what it started, through the handles it holds
            runner.close_job(job)
            process.wait(timeout=120)


@unittest.skipIf(QUICK, "starts KiCad")
class DryRun(unittest.TestCase):
    """The whole pipeline of INTERFACES 5.9 on two tiny rows, with the stripped input as the 'result'."""

    def test_a_dry_run_gives_scores_a_summary_and_what_the_dashboard_reads(self):
        with Sandbox():
            bench = runner.Bench()
            rows = bench.select(rows="synth_led_2layer.route,synth_unknown_parts.route")
            summary, text = quiet(runner.benchmark, bench, rows, "t1", "dry run of the test", dry_run=True,
                                  heartbeat=False)
            self.assertIsNotNone(summary, text)
            self.assertEqual((summary["rows_total"], summary["rows_scored"]), (ALL_ROWS, 2))
            by_row = {row["row"]: row for row in summary["rows"]}
            led = by_row["synth_led_2layer.route"]
            self.assertFalse(led["missing"])
            self.assertEqual(led["routed_pct"], 0.0)                      # nothing routed: 9 of 9 connections open
            self.assertEqual(led["unconnected"], 9)
            self.assertEqual(led["vias"], 0)
            self.assertTrue(by_row["h743_fc.route"]["missing"])           # not run: counts 0
            self.assertAlmostEqual(summary["total_score"], sum(r["score"] for r in summary["rows"]) / ALL_ROWS, places=2)
            run_dir = runner.RUNS / "t1"
            self.assertTrue((run_dir / "summary.json").is_file())
            self.assertTrue((run_dir / "synth_led_2layer.route" / "score.json").is_file())
            self.assertTrue((run_dir / "synth_led_2layer.route" / "log.txt").is_file())
            self.assertTrue((run_dir / "synth_led_2layer.route" / "out" / "synth_led_2layer.kicad_pcb").is_file())
            self.assertFalse((run_dir / "synth_led_2layer.route" / "in").exists())       # the copy of the input is removed
            self.assertFalse(runner.LATEST.exists())                      # not a full run: latest.json is not written
            self.assertEqual(runner.read_history(), [])
            self.assertFalse(runner.LOCK.exists())
            # a full-run summary written as latest.json, and its line in history.jsonl, are what a dashboard reads
            # (v1's tools/progress_dashboard.py is not in the v2 tree; dashboard v2 reads the same two files -
            # swarm/FILES.md): every row of the manifest with its numbers, and one line per run
            runner.write_json(runner.LATEST, summary)
            runner.append_history(summary, "t1", "run", "dry run of the test")
            stored = runner.read_json(runner.LATEST)
            self.assertEqual(len(stored["rows"]), ALL_ROWS)
            judged = next(row for row in stored["rows"] if row["row"] == "synth_led_2layer.route")
            for key in ("row", "board", "stage", "score", "routed_pct", "placed_pct", "unconnected", "drc_errors",
                        "hard_rule_breaks", "time_s", "missing"):
                self.assertIn(key, judged, key)
            history = runner.read_history()
            self.assertEqual(history[-1]["total_score"], summary["total_score"])
            self.assertEqual((history[-1]["run_id"], history[-1]["kind"], history[-1]["label"]),
                             ("t1", "run", "dry run of the test"))

    def test_a_row_whose_run_wrote_no_board_has_no_score(self):
        with Sandbox():
            bench = runner.Bench()
            rows = bench.select(rows="synth_unknown_parts.route")
            original = runner.engine_command
            runner.engine_command = lambda *_args, **_kwargs: [sys.executable, "-c", "print('engine: nothing written')"]
            try:
                summary, text = quiet(runner.benchmark, bench, rows, "t2", "an engine that writes nothing",
                                      heartbeat=False)
            finally:
                runner.engine_command = original
            self.assertIn("NO SCORE", text)
            row_dir = runner.RUNS / "t2" / "synth_unknown_parts.route"
            self.assertFalse((row_dir / "score.json").exists())
            self.assertIn("no result board", (row_dir / "log.txt").read_text(encoding="utf-8"))
            self.assertEqual(summary["rows_scored"], 0)
            self.assertEqual(summary["total_score"], 0.0)

    def test_the_stored_baseline_is_reproduced_and_a_difference_is_seen(self):
        sandbox = Sandbox()
        with sandbox:
            bench = runner.Bench()
            rows = bench.select(rows="synth_unknown_parts.route")
            code, text = quiet(runner.baseline, bench, rows)
            self.assertEqual(code, 0, text)
            self.assertEqual({call[1] for call in sandbox.swarm.named("heartbeat")}, {"CHECKER"})
            stored_path = runner.BASELINE / "synth_unknown_parts.route" / "score.json"
            stored = runner.read_json(stored_path)
            self.assertEqual((stored["is_human"], stored["unconnected"], stored["routed_pct"]), (True, 5, 37.5))
            self.assertEqual(sorted(path.name for path in stored_path.parent.iterdir()), ["log.txt", "score.json"])
            real = runner.read_json(ROOT / "results" / "baseline" / "synth_unknown_parts.route" / "score.json")
            if real is not None and not real.get("check_present"):       # the KiCad-only baseline of K-202
                self.assertEqual(runner.score_differences(real, stored), [])
            code, text = quiet(runner.verify_baseline, bench, rows, heartbeat=False)
            self.assertEqual(code, 0, text)
            self.assertIn("same: score 23.625", text)
            self.assertEqual(list(runner.SCRATCH.glob("verify_baseline_*")), [])     # its scratch folder is gone
            self.assertEqual(runner.read_json(stored_path), stored)       # and the stored reference untouched
            runner.write_json(stored_path, dict(stored, vias=stored["vias"] + 1))
            code, text = quiet(runner.verify_baseline, bench, rows, heartbeat=False)
            self.assertEqual(code, 1)
            self.assertIn("DIFFERENT: vias: 1 -> 0", text)


class EndLines(unittest.TestCase):
    """The owner's guard rule 1 (2026-12-02, D-223): what ended says so in ONE last line `END {...}` - the log of a
    row, of a human reference, of an original judged by the gate, and the output of a command that judges. A log
    without it is the log of something that was cut. The runner's own heartbeat is marked as a runner's."""

    REFUSE = ("import pathlib, sys; out = pathlib.Path(sys.argv[1]); out.mkdir(parents=True, exist_ok=True); "
              "(out / 'REFUSED.md').write_text('# REFUSED'); sys.exit(3)")

    def end_of(self, text: str) -> dict:
        lines = [line for line in text.splitlines() if line.startswith("END ")]
        self.assertEqual(len(lines), 1, text[-400:])
        self.assertEqual(text.rstrip("\n").splitlines()[-1], lines[0])    # and it is the LAST line
        return json.loads(lines[0][4:])

    def test_a_row_of_a_run_ends_its_log_with_one_end_line_and_its_row_json_is_written_after_it(self):
        with Sandbox():
            bench, row = runner.Bench(), one_row("synth_unknown_parts.route")
            original = runner.engine_command
            runner.engine_command = lambda row, in_dir, out_dir, backend, seed: [
                sys.executable, "-c", self.REFUSE, str(out_dir)]
            try:
                quiet(runner.benchmark, bench, [row], "BQ-031", "end lines", heartbeat=False)
            finally:
                runner.engine_command = original
            row_dir = runner.RUNS / "BQ-031" / row["id"]
            end = self.end_of((row_dir / "log.txt").read_text(encoding="utf-8"))
            self.assertEqual((end["row"], end["run"], end["exit"], end["scored"]), (row["id"], "BQ-031", 3, False))
            self.assertEqual(sorted(end["fingerprint"]), ["engine", "judge", "judge_inputs", "knowledge"])
            self.assertTrue(all(len(digits) == 12 for digits in end["fingerprint"].values()))
            self.assertRegex(end["finished"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d")
            self.assertEqual(runner.read_json(row_dir / "row.json")["exit_code"], 3)
            self.assertGreaterEqual((row_dir / "row.json").stat().st_mtime_ns, (row_dir / "log.txt").stat().st_mtime_ns)

    def test_a_command_that_judges_prints_one_end_line_as_its_last_line_and_another_command_none(self):
        with Sandbox():
            original = runner.engine_command
            runner.engine_command = lambda row, in_dir, out_dir, backend, seed: [
                sys.executable, "-c", self.REFUSE, str(out_dir)]
            try:
                code, text = quiet(runner.main, ["run", "--rows", "synth_unknown_parts.route", "--label", "end lines",
                                                 "--run-id", "t-end", "--live", "--no-rebaseline", "--task", "K-999"])
            finally:
                runner.engine_command = original
            end = self.end_of(text)
            self.assertEqual((end["command"], end["task"], end["run"], end["exit"]), ("run", "K-999", "t-end", code))
            self.assertEqual((end["rows"], end["scored"], end["one_state"], end["resumed"]), (1, 0, True, False))
            self.assertEqual(sorted(end["fingerprint"]), ["engine", "judge", "judge_inputs", "knowledge"])
            _code, text = quiet(runner.main, ["status"])
            self.assertNotIn("END ", text)

    def test_the_runner_s_heartbeat_is_marked_as_a_runner_s(self):
        with Sandbox():
            swarm = runner._swarm
            with runner.Beat("3 of 39 rows", prefix="BQ-032"):
                pass
            beats = swarm.named("heartbeat")
            self.assertEqual(len(beats), 1)
            self.assertEqual(beats[0][1], runner.ROLE)
            self.assertIn("--runner", beats[0])

    def test_a_human_reference_ends_its_log_with_one_end_line_also_when_the_judgement_failed(self):
        with Sandbox():
            bench, row = runner.Bench(), one_row("synth_unknown_parts.route")
            row_dir = runner.BASELINE / row["id"]
            write = "import json, sys; open(sys.argv[1], 'w').write(json.dumps({'row': sys.argv[2], 'score': 2.0}))"
            original = runner.score_command
            runner.score_command = lambda row, board, check, seconds, out, human: [
                sys.executable, "-c", write, str(out), row["id"]]
            try:
                ok, _what = runner.judge_human(bench, row, row_dir)
                self.assertTrue(ok)
                end = self.end_of((row_dir / "log.txt").read_text(encoding="utf-8"))
                self.assertEqual((end["row"], end["what"], end["exit"], end["scored"]),
                                 (row["id"], "human reference", 0, True))
                runner.score_command = lambda *_args, **_kwargs: [sys.executable, "-c", "import sys; sys.exit(1)"]
                ok, what = runner.judge_human(bench, row, row_dir)
                self.assertFalse(ok)
                end = self.end_of((row_dir / "log_failed.txt").read_text(encoding="utf-8"))
                self.assertEqual((end["exit"], end["scored"], end["ended"]), (1, False, what))
                self.end_of((row_dir / "log.txt").read_text(encoding="utf-8"))     # the stored one is as it was
            finally:
                runner.score_command = original


if __name__ == "__main__":
    unittest.main()
