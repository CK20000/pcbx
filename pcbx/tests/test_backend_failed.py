"""
B-335 - a backend that CRASHES is said loudly, and the cause of 2026-12-10 is mended.

THE FINDING (the CHECKER, 12-10 13:26): from about noon `freerouting` failed on every row of his runner - `no adopted
board: the router wrote no session file (exit 1); last output: at java.base/java.lang.Thread.run ...` - `best` fell to
the next router without a word, and rows were measured without it. THE CAUSE (a pair at one clock, the same bytes):
the second router nests its scratch under the row's out folder; from an out folder of 118 characters the paths the
program is given pass Windows' 260 and its native program fails, from one of 60 characters it wins the row.

  * THE SCRATCH FOLDER (`_common.work_folder`): beside the result as ever where its path is short; where its own path
    is longer than WORK_PATH_MOST characters it is `<ES>/tmp/w/<12 hex>` - short, inside ES, the same folder for the
    same call, another one for another backend, emptied and dropped like the other;
  * A PROGRAM THAT CRASHED IS MARKED (`_dsnflow.route`, with KiCad): no session file and an error exit give
    `crashed: {exit, last, what}`; a process of `best` that leaves no result is one too;
  * `best` NAMES THEM AND GOES ON: `tried[].crashed`, `failed: [{name, exit, last}]` (the key only where one failed),
    one line of its log, the next backend still gets its turn and wins;
  * THE RUN SAYS IT (`pcbx.route.run.backend_failed`; `_second.carry_failed`): `backend_failed` for the top of
    run.json from `best`'s `failed` or one backend's own `crashed`; a crash inside the SECOND run is carried into the
    run that asked for it - its fact, its run.json's top, its log - whether the second board is kept or not.
"""
import os
import shutil
import sys
import unittest
import uuid
from pathlib import Path

from pcbx.route import run as route_run
from pcbx.route.backends import _best, _common, _dsnflow, _second
from pcbx.tests import test_backend_adopt as adopt_scenes
from pcbx.tests import test_backend_best as best_scenes
from pcbx.tests import test_backend_second as second_scenes

ROOT = Path(__file__).resolve().parents[2]
TMP = ROOT / "tmp" / "builder" / f"test_backend_failed_{uuid.uuid4().hex[:8]}"
QUICK = os.environ.get("PCBX_QUICK") == "1"
JAVA = "\tat java.base@25.0.4/java.lang.Thread.run(Thread.java:1474)"


def tearDownModule():
    shutil.rmtree(TMP, ignore_errors=True)


class TheScratchFolder(unittest.TestCase):
    def test_a_short_path_lies_beside_the_result_as_ever(self):
        out = TMP / "short" / "out" / "board.kicad_pcb"
        folder = _common.work_folder(out, "freerouting")
        self.assertEqual(folder, out.parent / "board.freerouting_work")
        self.assertTrue(folder.is_dir())
        self.assertLessEqual(len(str(folder.resolve())), _common.WORK_PATH_MOST)

    def test_a_long_path_gets_a_short_folder_inside_es(self):
        out = TMP / ("d" * 50) / ("e" * 50) / "out" / "board.kicad_pcb"
        out.parent.mkdir(parents=True)
        beside = out.parent / "board.freerouting_work"
        self.assertGreater(len(str(beside.resolve())), _common.WORK_PATH_MOST)      # (what the rule is for)
        folder = _common.work_folder(out, "freerouting")
        self.assertEqual(folder.parent, _common.SHORT_WORK)
        self.assertEqual(_common.SHORT_WORK, ROOT / "tmp" / "w")                    # inside ES
        self.assertEqual(len(folder.name), 12)
        self.assertTrue(folder.is_dir())
        self.assertFalse(beside.exists())
        (folder / "left.txt").write_text("x", encoding="utf-8")
        again = _common.work_folder(out, "freerouting")                             # the same call: the same folder, emptied
        self.assertEqual(again, folder)
        self.assertEqual(list(again.iterdir()), [])
        other = _common.work_folder(out, "fastroute")                               # another backend: another folder
        self.assertNotEqual(other, folder)
        self.assertEqual(other.parent, _common.SHORT_WORK)
        for made in (folder, other):
            _common.drop_work(made)
            self.assertFalse(made.exists())


class BestNamesWhoFailed(best_scenes.Case):
    def test_a_backend_that_crashes_is_named_and_the_next_one_still_wins(self):
        def runner(job, limit_s, work):
            if job["name"] == "a":                                                  # what `_in_process` returns for a process that died
                return {"ok": False, "ended": True, "seconds": 0.2, "notes": ["its process left no result (exit 1): " + JAVA],
                        "routed_nets": [], "failed_nets": [],
                        "crashed": {"exit": 1, "last": JAVA, "what": "its process left no result"}}
            return best_scenes.direct(job, limit_s, work)
        result = self.call({"a": {"close": 3}, "b": {"close": 2}}, runner=runner)
        self.assertEqual(result["backend"], "b")                                    # `best` went on to the next
        self.assertEqual(result["failed"], [{"name": "a", "exit": 1, "last": JAVA}])
        rows = {row["backend"]: row for row in result["tried"]}
        self.assertEqual(rows["a"]["crashed"], {"exit": 1, "last": JAVA, "what": "its process left no result"})
        self.assertNotIn("crashed", rows["b"])
        self.assertEqual(rows["b"]["why"], "the winner")
        self.assertIn("a: FAILED (its process left no result, exit 1) - " + JAVA, self.log.read_text(encoding="utf-8"))
        self.assertEqual(route_run.backend_failed("best", result), result["failed"])   # what the run puts at run.json's top

    def test_a_backend_that_raises_is_named_too(self):
        result = self.call({"a": {"raise": "boom"}, "b": {"close": 2}})
        self.assertEqual(result["backend"], "b")
        self.assertEqual(result["failed"], [{"name": "a", "exit": None, "last": "RuntimeError: boom"}])

    def test_where_nothing_failed_the_result_has_no_key_more(self):
        result = self.call({"a": {"close": 3}, "b": {"fail": "the router wrote no session file"}})
        self.assertNotIn("failed", result)                                          # (a backend that says no is no crash)
        self.assertEqual([row for row in result["tried"] if "crashed" in row], [])
        self.assertEqual(route_run.backend_failed("best", result), [])

    def test_a_process_that_dies_and_leaves_no_result_is_a_crash(self):
        job = {"module": "pcbx.tests.no_such_backend_module", "board_path": str(self.board),      # (no `name`: the worker dies at once)
               "out_path": str(self.work / "gone" / "out.kicad_pcb"), "nets": None, "protected": [], "rules": None, "layer_plan": None,
               "time_limit_s": 30, "log_path": str(self.work / "gone.log"), "result_path": str(self.work / "gone_result.json")}
        answer = _best._in_process(job, 120.0, self.work)
        self.assertEqual((answer["ok"], answer["ended"]), (False, True))
        self.assertEqual(answer["crashed"]["what"], "its process left no result")
        self.assertNotIn(answer["crashed"]["exit"], (0, None))
        self.assertIn("KeyError", answer["crashed"]["last"])                        # the last line its process wrote

    def test_a_backend_that_raises_in_its_own_process_is_named(self):
        result = self.call({"a": {"raise": "boom"}, "b": {"close": 2}}, runner=_best._in_process)
        self.assertEqual(result["backend"], "b")
        self.assertEqual([(row["name"], row["exit"]) for row in result["failed"]], [("a", None)])
        self.assertIn("RuntimeError: boom", result["failed"][0]["last"])
        rows = {row["backend"]: row for row in result["tried"]}
        self.assertEqual(rows["a"]["crashed"]["what"], "it raised in its process")


class TheRunSaysIt(unittest.TestCase):
    def test_one_backend_alone_names_itself(self):
        crashed = {"ok": False, "backend": "freerouting", "crashed": {"exit": 1, "last": "x" * 300, "what": "no session file"}}
        self.assertEqual(route_run.backend_failed("freerouting", crashed), [{"name": "freerouting", "exit": 1, "last": "x" * 200}])
        raised = {"ok": False, "crashed": {"exit": None, "last": "RuntimeError: boom", "what": "it raised"}}
        self.assertEqual(route_run.backend_failed("trouting", raised), [{"name": "trouting", "exit": None, "last": "RuntimeError: boom"}])
        self.assertEqual(route_run.backend_failed("trouting", {"ok": False, "notes": ["it closed no connection"]}), [])

    def test_the_runs_one_line_says_it(self):
        from types import SimpleNamespace
        from pcbx import cli
        run = {"connections_total": 8, "connections_open": 0, "gate": {"ok": True}, "seconds": 48.4,
               "backend_failed": [{"name": "freerouting", "exit": 1, "last": JAVA}]}
        self.assertEqual(cli.summary_line("route", SimpleNamespace(run=run, exit_code=0, out="out")),
                         "pcbx route: 8 connections, 0 open; gate ok; BACKEND FAILED: freerouting (exit 1); 48.4 s; exit 0 -> out")
        del run["backend_failed"]                                                # nothing failed: the line is what it was
        self.assertEqual(cli.summary_line("route", SimpleNamespace(run=run, exit_code=0, out="out")),
                         "pcbx route: 8 connections, 0 open; gate ok; 48.4 s; exit 0 -> out")

    def test_a_crash_inside_the_second_run_is_carried_into_the_run_that_asked(self):
        run = second_scenes.StandInRun()
        fact = {"asked": True, "kept": "own"}
        failed = [{"name": "freerouting", "exit": 1, "last": JAVA}]
        self.assertEqual(_second.carry_failed(run, fact, {"backend_failed": failed, "exit_code": 0}), failed)
        self.assertEqual(fact["backend_failed"], failed)
        self.assertEqual(run.facts["backend_failed"], failed)                       # the top of this run's run.json
        said = [line for line in run.logged if "BACKEND FAILED" in line]
        self.assertEqual(len(said), 1)
        self.assertIn("second router: BACKEND FAILED - freerouting (exit 1) - " + JAVA, said[0])
        self.assertIn("measured without it", said[0])
        quiet = second_scenes.StandInRun()                                          # nothing failed: nothing is said
        other = {"asked": True}
        self.assertEqual(_second.carry_failed(quiet, other, {"exit_code": 0}), [])
        self.assertEqual((other, [line for line in quiet.logged if "FAILED" in line]), ({"asked": True}, []))
        self.assertNotIn("backend_failed", quiet.facts)


@unittest.skipIf(QUICK, "calls KiCad")
class AProgramThatCrashes(unittest.TestCase):
    def setUp(self):
        self.work = TMP / f"crash_{uuid.uuid4().hex[:8]}"

    def tearDown(self):
        shutil.rmtree(self.work, ignore_errors=True)

    def route(self, code: str) -> dict:
        board = adopt_scenes.make_input(self.work / "in")
        out = self.work / "out" / f"{adopt_scenes.STEM}.kicad_pcb"
        return _dsnflow.route("standin", dict(_dsnflow.DEFAULTS, guard_spokes=0), lambda context: [sys.executable, "-c", code],
                              board, out, adopt_scenes.GENERAL, adopt_scenes.PROTECTED, None, None, 300, None)

    def test_no_session_file_and_an_error_exit_is_a_crash(self):
        result = self.route("import sys; sys.stderr.write('Exception in thread main\\n" + JAVA.replace("\t", "\\t") + "\\n'); sys.exit(1)")
        self.assertFalse(result["ok"])
        self.assertTrue(any("no session file (exit 1)" in note for note in result["notes"]), result["notes"])
        self.assertEqual((result["crashed"]["exit"], result["crashed"]["what"]), (1, "no session file"))
        self.assertIn("java.lang.Thread.run", result["crashed"]["last"])
        self.assertEqual(route_run.backend_failed("standin", result), [{"name": "standin", "exit": 1, "last": result["crashed"]["last"]}])

    def test_a_program_that_ends_well_and_writes_nothing_is_no_crash(self):
        result = self.route("print('nothing to do')")
        self.assertFalse(result["ok"])
        self.assertTrue(any("no session file (exit 0)" in note for note in result["notes"]), result["notes"])
        self.assertNotIn("crashed", result)


if __name__ == "__main__":
    unittest.main()
