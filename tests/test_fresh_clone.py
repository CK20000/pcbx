"""
Tests of tools/fresh_clone.py (task C-753) - the parts that READ. No clone is made here, no environment is built and
the network is not asked: `python tools/fresh_clone.py` itself is the measure, and its report says what it found.

* the line ends of a file's bytes;
* the ONE document of a command, read from what it printed;
* what the modules that are not green printed, read: the exceptions and the paths of the clone they name;
* the ten lines of a report - with every step, and where the tests were not run or a command had no board;
* NO BOX ON THE SCREEN: a test file that runs the plugin's real button without a stand-in for its message box is named,
  and then the clone's tests are not run (2026-12-10: such a box stood on the screen from a clone's test);
* the modules that are not green only for data git does not track, named by that path;
* THE CLONE IS ITS OWN ROOT: where the clone's Python says another folder, boards/holdout_hashes.json is laid in and it
  is asked again; where it is still another folder nothing is run, and the ten lines say so.
"""
import importlib.util
import json
import shutil
import unittest
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("fresh_clone_under_test", ROOT / "tools" / "fresh_clone.py")
fresh_clone = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(fresh_clone)

CLONE = Path(r"D:\short\fc_abc1234") if fresh_clone.os.name == "nt" else Path("/short/fc_abc1234")
INSIDE = str(CLONE) + ("\\" if fresh_clone.os.name == "nt" else "/")
PRINTED = "\n".join([
    "a line before any module: it belongs to none",
    "[3/189] tests/test_board_model.py",
    "    exit 1   run 29   OK 5   failed 0   errors 24   skipped 6   1 s   peak 38 MB",
    "    what the module's process printed:",
    "      ERROR: test_x (tests.test_board_model.X.test_x)",
    "      Traceback (most recent call last):",
    "      FileNotFoundError: [Errno 2] No such file or directory: " + repr(INSIDE + "boards" + INSIDE[-1] + "h743_fc" + INSIDE[-1] + "H743_FC.kicad_pcb"),
    "      FAIL: test_y (tests.test_board_model.X.test_y)",
    "      AssertionError: 'a\\r\\nb' != 'a\\nb'",
    "[4/189] pcbx/tests/test_classify.py",
    "      pcbx.run.InputError: the board " + INSIDE + "boards" + INSIDE[-1] + "esc" + INSIDE[-1] + "x.kicad_pcb does not exist",
    "[5/189] pcbx/tests/test_green.py",
    "    exit 0   run 3   OK 3   failed 0   errors 0   skipped 0   1 s   peak 20 MB",
])
REPORT = {
    "made": "2026-12-10T18:00:00+05:30", "minutes": 61.5,
    "clone": {"commit": "3ff9a610bc40b806f6d6afc3697bfc5cecbac157", "tracked_files": 1774, "core.autocrlf": "true", "gitattributes": False,
              "against_the_working_folder": {"the_same_bytes": 632, "only_the_line_ends_differ": 1142, "other_content": 1},
              "pinned_inputs": {"pinned_files": 573, "the_pinned_bytes": 147, "other_bytes": 422, "not_in_the_clone": 4,
                                "not_in_the_clone_on_purpose": 4, "rows": 75, "rows_not_as_pinned": ["a.route"] * 62}},
    "environment": {"python": "3.12.0", "installed_from": "the network (the README's `pip install -r requirements.txt`)",
                    "tried": [{"from": "the network (the README's `pip install -r requirements.txt`)", "exit": 0, "seconds": 46.3}]},
    "commands": [{"command": "route", "as_typed": "python -m pcbx route bench/boards/x/route/x.kicad_pcb --out out_route", "exit": 0, "seconds": 44.0,
                  "says": {"connections_total": 9, "connections_open": 0}},
                 {"command": "area blocks", "as_typed": "python -m pcbx area blocks bench/boards/y/place/y.kicad_pcb", "exit": 0, "seconds": 3.4,
                  "says": {"blocks": 8}},
                 {"command": "params", "as_typed": "python -m pcbx params bench/boards/y/place/y.kicad_pro --short", "exit": 2, "seconds": 3.5,
                  "says": {"parameters": None}, "errors": [{"code": "input", "message": "no such board"}]}],
    "tests": {"modules_run": 189, "modules_green": 120, "tests_ok": 3000, "tests_failed": 12, "tests_errors": 300, "tests_skipped": 400,
              "seconds": 3600.0, "limit_minutes": 150, "stopped_at_the_limit": False,
              "not_green": [{"module": "tests/test_board_model.py"}, {"module": "pcbx/tests/test_classify.py"}],
              "paths_the_tests_missed": {"boards/h743_fc": {"times": 30, "modules": 2, "examples": []}}},
    "not_tracked": [{"name": "boards", "named_by_tracked_code": 116}, {"name": "docs/TASK_BRIEF.md", "named_by_tracked_code": 0},
                    {"name": "boards_new", "said": "the holdout's: named, never opened"}],
}


class WhatIsRead(unittest.TestCase):
    def test_the_line_ends_of_a_files_bytes(self):
        for data, said in ((b"a\r\nb\r\n", "crlf"), (b"a\nb\n", "lf"), (b"a\r\nb\n", "mixed"), (b"no end", "none"), (b"", "none")):
            with self.subTest(data=data):
                self.assertEqual(fresh_clone.line_ends(data), said)

    def test_the_one_document_of_a_command_is_its_last_line(self):
        self.assertEqual(fresh_clone.document_of('a stray line\n{"ok": true, "exit_code": 0}\n'), {"ok": True, "exit_code": 0})
        self.assertIsNone(fresh_clone.document_of("usage: pcbx ...\n"))
        self.assertIsNone(fresh_clone.document_of(""))

    def test_what_the_modules_that_are_not_green_printed_names_the_exceptions_and_the_paths_of_the_clone(self):
        read = fresh_clone.why_not_green(PRINTED, CLONE)
        self.assertEqual(sorted(read), ["pcbx/tests/test_classify.py", "tests/test_board_model.py"], "a green module and a line before any are not read")
        board = read["tests/test_board_model.py"]
        self.assertEqual(board["missing"], {"boards/h743_fc/H743_FC.kicad_pcb": 1}, "the path, as a clone would have to hold it")
        self.assertEqual(len(board["raised"]), 2)                                   # the two exceptions - not the headers `ERROR:` / `FAIL:`
        self.assertTrue(all(not line.startswith(("ERROR:", "FAIL:")) for line in board["raised"]))
        self.assertIn("AssertionError: 'a\\r\\nb' != 'a\\nb'", board["raised"])
        self.assertEqual(read["pcbx/tests/test_classify.py"]["missing"], {"boards/esc/x.kicad_pcb": 1},
                         "a path that stands in an exception's line without quotes is named too")


class TheTenLines(unittest.TestCase):
    def test_a_whole_report_is_ten_lines_and_each_step_has_its_own(self):
        lines = fresh_clone.ten_lines(REPORT)
        self.assertEqual(len(lines), 10)
        self.assertTrue(lines[0].startswith("pcbx from a fresh clone - commit 3ff9a610bc (1774 tracked files), 2026-12-10T18:00:00+05:30, 61.5 minutes"))
        self.assertIn("632 files as in the working folder, 1142 with other line ends, 1 with other content", lines[1])
        self.assertIn("core.autocrlf: true; .gitattributes: none", lines[1])
        self.assertIn("of the benchmark's 573 pinned stage inputs 147 have the pinned bytes, 422 other bytes, 4 are not in the clone "
                      "(4 of them of v1's two holdout boards, out of git on purpose) - 62 of 75 rows touched", lines[1])
        self.assertIn("installed from the network", lines[2])
        self.assertIn("`python -m pcbx route bench/boards/x/route/x.kicad_pcb --out out_route`: exit 0 in 44.0 s", lines[3])
        self.assertIn("exit 2 in 3.5 s", lines[5])
        self.assertIn("errors ['input']", lines[5])
        self.assertIn("189 modules run, 120 green; tests 3000 ok, 12 failed, 300 errors, 400 skipped", lines[6])
        self.assertIn("NOT GREEN IN THE CLONE: 2 modules; THE PATHS THEY MISSED: boards/h743_fc (2 modules)", lines[7])
        self.assertEqual(lines[8], "8. NOT TRACKED AND NAMED BY TRACKED CODE: boards (116 files)")       # what no code names is not listed here
        self.assertIn("`pip install -r requirements.txt` (vendor/wheels is not tracked)", lines[9])
        self.assertNotIn("boards_new", " ".join(lines), "the holdout's folder is named in the JSON at most, never in the ten lines")

    def test_tests_that_were_not_run_and_a_command_without_its_board_are_said(self):
        report = json.loads(json.dumps(REPORT))
        del report["tests"]
        report["commands"][0] = {"command": "route", "problem": "the board of this command is not in the clone"}
        report["environment"] = {"python": "3.12.0", "problem": "pip installed the requirements by none of the ways", "tried": []}
        lines = fresh_clone.ten_lines(report)
        self.assertEqual(len(lines), 10)
        self.assertIn("installed from NOTHING - pip installed the requirements by none of the ways", lines[2])
        self.assertEqual(lines[3], "3. `pcbx route`: the board of this command is not in the clone")
        self.assertEqual(lines[6:8], ["6. `run_tests.py --quick`: NOT RUN", "7. NOT GREEN IN THE CLONE: NOT RUN"])
        stopped = json.loads(json.dumps(REPORT))
        stopped["tests"]["stopped_at_the_limit"] = True
        self.assertIn("120 green - STOPPED at 150 minutes; tests", fresh_clone.ten_lines(stopped)[6])


class NoBoxOnTheScreen(unittest.TestCase):
    def setUp(self):
        self.clone = ROOT / "tmp" / f"test_fresh_clone_{uuid.uuid4().hex[:8]}"
        (self.clone / "pcbx" / "tests").mkdir(parents=True)
        (self.clone / "tests").mkdir()
        self.addCleanup(shutil.rmtree, self.clone, True)

    def write(self, name, *lines):
        (self.clone / name).write_text("\n".join(lines) + "\n", encoding="utf-8")

    def test_a_test_file_that_runs_the_real_button_without_a_stand_in_for_its_box_is_named(self):
        button = "action." + fresh_clone.BUTTON_RUN                  # (not written out here: this file is read by the same scan)
        self.write("pcbx/tests/test_bare.py", "seen = []", button)
        self.write("pcbx/tests/test_safe.py", "action.wx.MessageBox = lambda *a, **k: seen.append(['A BOX', str(a[0])])", button)
        self.write("pcbx/tests/test_other.py", "wx.MessageBox('this test opens no button')")
        self.write("tests/test_bare_too.py", button)
        self.write("pcbx/tests/helper.py", button)                    # no test file: not run by run_tests.py, not read
        self.assertEqual(fresh_clone.box_hazard(self.clone), ["pcbx/tests/test_bare.py", "tests/test_bare_too.py"])

    def test_a_clone_without_such_a_file_has_no_hazard_and_this_tree_has_none(self):
        self.write("pcbx/tests/test_safe.py", "action.wx.MessageBox = stand_in", "action." + fresh_clone.BUTTON_RUN)
        self.assertEqual(fresh_clone.box_hazard(self.clone), [])
        self.assertEqual(fresh_clone.box_hazard(ROOT), [], "a test of this tree runs the plugin's real button and its box is no stand-in")

    def test_the_ten_lines_say_that_the_tests_were_not_run_and_for_which_files(self):
        report = json.loads(json.dumps(REPORT))
        report["tests"] = {"not_run": "a test file of this commit runs the plugin's real button with no stand-in for its message box: "
                                      "in a clone the box would stand on the screen", "files": ["pcbx/tests/test_bare.py"]}
        lines = fresh_clone.ten_lines(report)
        self.assertEqual(len(lines), 10)
        self.assertTrue(lines[6].startswith("6. `run_tests.py --quick`: NOT RUN - a test file of this commit runs the plugin's real button"))
        self.assertTrue(lines[6].endswith(": pcbx/tests/test_bare.py"))
        self.assertEqual(lines[7], "7. NOT GREEN IN THE CLONE: NOT RUN")


class LocalData(unittest.TestCase):
    NOT_GREEN = [
        {"module": "tests/test_board_model.py", "read": {"missing": {"boards/h743_fc/H743_FC.kicad_pcb": 20, "boards/registry.json": 4}}},
        {"module": "pcbx/tests/test_currents.py", "read": {"missing": {"results/judge/esc_rev1/classes.json": 1, "boards/esc_rev1/x.kicad_pcb": 2}}},
        {"module": "pcbx/tests/test_backend_programs.py", "read": {"missing": {"pcbx/ext/fastroute/fastroute.exe": 1}}},
        {"module": "pcbx/tests/test_scoring.py", "read": {"missing": {}}},
        {"module": "pcbx/tests/test_cli.py", "read": None},
        {"module": "pcbx/tests/test_far.py", "read": {"missing": {"C:/somewhere/else/boards/x": 1, "results/judgement.json": 1}}},
    ]
    NAMES = ["boards", "results/judge", "results/baseline", "vendor", "pcbx/ext/fastroute/fastroute.exe", "docs/TASK_BRIEF.md"]

    def test_a_module_is_named_under_every_untracked_path_it_missed_and_the_rest_under_other(self):
        read = fresh_clone.needs_local_data(self.NOT_GREEN, self.NAMES)
        self.assertEqual(read["by_path"], {"boards": ["tests/test_board_model.py", "pcbx/tests/test_currents.py"],
                                           "pcbx/ext/fastroute/fastroute.exe": ["pcbx/tests/test_backend_programs.py"],
                                           "results/judge": ["pcbx/tests/test_currents.py"]})
        self.assertEqual(list(read["by_path"]), ["boards", "pcbx/ext/fastroute/fastroute.exe", "results/judge"], "the path most modules miss first")
        self.assertEqual(read["other"], ["pcbx/tests/test_scoring.py", "pcbx/tests/test_cli.py", "pcbx/tests/test_far.py"],
                         "a path that only begins like an untracked name, and one outside the clone, are not that name")

    def test_the_ten_lines_name_the_data_that_is_not_in_git(self):
        report = json.loads(json.dumps(REPORT))
        report["tests"]["not_green"] = self.NOT_GREEN
        report["tests"]["needs_local_data"] = fresh_clone.needs_local_data(self.NOT_GREEN, self.NAMES)
        lines = fresh_clone.ten_lines(report)
        self.assertEqual(len(lines), 10)
        self.assertEqual(lines[7], "7. NOT GREEN IN THE CLONE: 6 modules - FOR DATA THAT IS NOT IN GIT: boards (2 modules); "
                                   "pcbx/ext/fastroute/fastroute.exe (1 modules); results/judge (1 modules); for something else: 3 "
                                   "(test_scoring.py, test_cli.py, test_far.py)")


class TheClonesRoot(unittest.TestCase):
    """own_root with a stand-in for the clone's Python: what it answers for `pcbx.ROOT` is scripted."""

    def setUp(self):
        self.base = ROOT / "tmp" / f"test_fresh_clone_root_{uuid.uuid4().hex[:8]}"
        self.outer, self.clone = self.base / "outer", self.base / "outer" / "tmp" / "fc_x"
        self.clone.mkdir(parents=True)
        (self.outer / "boards").mkdir()
        self.addCleanup(shutil.rmtree, self.base, True)
        self.before = (fresh_clone.ROOT, fresh_clone.run)
        self.addCleanup(lambda: (setattr(fresh_clone, "ROOT", self.before[0]), setattr(fresh_clone, "run", self.before[1])))
        fresh_clone.ROOT = self.outer
        self.asked = []

    def answers(self, *folders):
        said = list(folders)

        def run(command, cwd, timeout, env=None):
            self.asked.append([str(word) for word in command][1:])
            folder = str(said.pop(0))
            return {"exit": 0 if folder else 1, "seconds": 0.1, "stdout": "a stray line\n" + folder + "\n" if folder else "", "stderr": "",
                    "timed_out": False}
        fresh_clone.run = run

    def test_a_clone_inside_the_working_folder_gets_the_hashes_and_is_its_own_root_then(self):
        (self.outer / "boards" / "holdout_hashes.json").write_bytes(b'{"sha256": ["ab"]}\r\n')
        self.answers(self.outer, self.clone)
        told = fresh_clone.own_root(self.clone, Path("python"))
        self.assertEqual(told, {"as_cloned": str(self.outer), "laid": "boards/holdout_hashes.json", "root": str(self.clone), "is_the_clone": True})
        self.assertEqual((self.clone / "boards" / "holdout_hashes.json").read_bytes(), b'{"sha256": ["ab"]}\r\n', "the bytes, nothing else")
        self.assertEqual(sorted(path.name for path in (self.clone / "boards").iterdir()), ["holdout_hashes.json"], "the hashes alone: no board")
        self.assertEqual(self.asked, [["-c", "import pcbx; print(pcbx.ROOT)"]] * 2)

    def test_a_clone_that_is_its_own_root_gets_nothing(self):
        (self.outer / "boards" / "holdout_hashes.json").write_bytes(b"{}")
        self.answers(self.clone)
        told = fresh_clone.own_root(self.clone, Path("python"))
        self.assertEqual(told, {"as_cloned": str(self.clone), "laid": None, "root": str(self.clone), "is_the_clone": True})
        self.assertFalse((self.clone / "boards").exists())

    def test_where_it_is_still_another_folder_nothing_may_run(self):
        self.answers(self.outer)                                     # no hashes in the working folder to lay in
        told = fresh_clone.own_root(self.clone, Path("python"))
        self.assertEqual((told["is_the_clone"], told["laid"]), (False, None))
        self.assertIn("the clone is not its own root: pcbx.ROOT is " + str(self.outer), told["problem"])
        self.assertIn("boards/holdout_hashes.json is not in the working folder to lay in", told["problem"])
        (self.outer / "boards" / "holdout_hashes.json").write_bytes(b"{}")
        self.answers(self.outer, self.outer)
        told = fresh_clone.own_root(self.clone, Path("python"))
        self.assertEqual((told["is_the_clone"], told["laid"]), (False, "boards/holdout_hashes.json"))
        self.assertIn("was laid in and did not help", told["problem"])
        self.answers("", "")                                         # the clone's Python said nothing at all, twice
        self.assertIn("pcbx.ROOT is not said", fresh_clone.own_root(self.clone, Path("python"))["problem"])

    def test_the_ten_lines_say_the_root_and_that_nothing_ran_where_it_is_not_the_clone(self):
        report = json.loads(json.dumps(REPORT))
        report["root"] = {"as_cloned": "D:\\outer", "laid": "boards/holdout_hashes.json", "root": "D:\\outer\\tmp\\fc_x", "is_the_clone": True}
        lines = fresh_clone.ten_lines(report)
        self.assertEqual(len(lines), 10)
        self.assertTrue(lines[2].endswith("; pcbx's root: the clone itself (as cloned it was D:\\outer: boards/holdout_hashes.json was laid in)"), lines[2])
        report["root"] = {"as_cloned": "D:\\clone", "laid": None, "root": "D:\\clone", "is_the_clone": True}
        self.assertTrue(fresh_clone.ten_lines(report)[2].endswith("; pcbx's root: the clone itself"))
        report["root"] = {"as_cloned": "D:\\outer", "laid": None, "root": "D:\\outer", "is_the_clone": False,
                          "problem": "the clone is not its own root: pcbx.ROOT is D:\\outer - nothing is run in it"}
        del report["commands"], report["tests"]
        lines = fresh_clone.ten_lines(report)
        self.assertEqual(len(lines), 10, "ten lines also where nothing ran")
        self.assertIn("pcbx's root: NOT THE CLONE - the clone is not its own root: pcbx.ROOT is D:\\outer", lines[2])
        self.assertEqual(lines[3:8], ["3. A COMMAND OF THE README: NOT RUN", "4. A COMMAND OF THE README: NOT RUN", "5. A COMMAND OF THE README: NOT RUN",
                                      "6. `run_tests.py --quick`: NOT RUN", "7. NOT GREEN IN THE CLONE: NOT RUN"])


if __name__ == "__main__":
    unittest.main()
