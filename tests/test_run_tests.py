"""
run_tests.py (C-710): every test module in a process of its own, the numbers summed, every skip named.

The tests build a TOY project below tmp/ - a copy of run_tests.py and a handful of small test modules - and start the
copy there. None of them starts the project's own suite.
"""
import json
import os
import shutil
import subprocess
import sys
import unittest
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RUN_TESTS = Path(os.environ.get("PCBX_RUN_TESTS_FILE") or ROOT / "run_tests.py")

MARK = (
    "import os, unittest\n"
    "def mark(name):\n"
    "    with open(os.path.join(os.environ['TOY_ROOT'], 'ran.txt'), 'a', encoding='utf-8') as handle:\n"
    "        handle.write(f\"{name} {os.getpid()} {os.environ.get('PCBX_QUICK', '-')}\\n\")\n"
)
TOY = {
    "tests/test_green.py": MARK + (
        "class Green(unittest.TestCase):\n"
        "    def test_passes_one(self):\n"
        "        mark('green')\n"
        "    def test_passes_two(self):\n"
        "        self.assertEqual(1 + 1, 2)\n"),
    "tests/test_red.py": MARK + (
        "class Red(unittest.TestCase):\n"
        "    def test_fails(self):\n"
        "        mark('red')\n"
        "        self.assertEqual(1, 2)\n"
        "    def test_passes(self):\n"
        "        pass\n"),
    "tests/test_skip.py": MARK + (
        "class Skips(unittest.TestCase):\n"
        "    @unittest.skip('no KiCad here')\n"
        "    def test_needs_kicad(self):\n"
        "        pass\n"
        "    def test_passes_one(self):\n"
        "        mark('skip')\n"),
    "tests/test_crash.py": MARK + (
        "class Crash(unittest.TestCase):\n"
        "    def test_goes_down(self):\n"
        "        mark('crash')\n"
        "        os._exit(7)\n"),
    "tests/test_import_error.py": "import a_module_that_is_not_there\n",
    "tests/test_empty.py": "import unittest\n",
    "pcbx/__init__.py": "NAME = 'toy'\n",
    "pcbx/tests/__init__.py": "",
    "pcbx/tests/test_packaged.py": MARK + (
        "import pcbx\n"
        "class Packaged(unittest.TestCase):\n"
        "    def test_the_package_is_found_from_the_project_folder(self):\n"
        "        mark('packaged')\n"
        "        self.assertEqual(pcbx.NAME, 'toy')\n"),
}
SLOW = MARK + (
    "import time\n"
    "class Slow(unittest.TestCase):\n"
    "    def test_takes_too_long(self):\n"
    "        mark('slow')\n"
    "        time.sleep(60)\n")


class EveryModuleInAProcessOfItsOwn(unittest.TestCase):

    def setUp(self):
        self.toy = ROOT / "tmp" / f"runtests_{uuid.uuid4().hex[:8]}"
        for name, text in TOY.items():
            path = self.toy / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
        shutil.copy2(RUN_TESTS, self.toy / "run_tests.py")
        self.env = dict(os.environ, TOY_ROOT=str(self.toy))
        self.env.pop("PCBX_QUICK", None)

    def tearDown(self):
        shutil.rmtree(self.toy, ignore_errors=True)

    def run_tests(self, *arguments, timeout=600):
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        return subprocess.run([sys.executable, str(self.toy / "run_tests.py"), *arguments], capture_output=True, text=True,
                              env=self.env, cwd=str(self.toy), timeout=timeout, creationflags=flags)

    def ran(self):
        path = self.toy / "ran.txt"
        return [line.split() for line in path.read_text(encoding="utf-8").splitlines()] if path.exists() else []

    def rows(self, name="results.jsonl"):
        return {row["module"]: row for row in map(json.loads, (self.toy / name).read_text(encoding="utf-8").splitlines())}

    def test_the_numbers_are_summed_every_skip_is_named_and_what_is_not_green_fails_the_run(self):
        done = self.run_tests("--results", "results.jsonl")
        said = done.stdout
        self.assertEqual(done.returncode, 1, said + done.stderr)
        self.assertIn("tests                    6 modules   run     7   OK     4   failed   1   errors   1   skipped   1", said)
        self.assertIn("pcbx/tests               1 modules   run     1   OK     1   failed   0   errors   0   skipped   0", said)
        self.assertIn("TOTAL                    7 modules   run     8   OK     5   failed   1   errors   1   skipped   1", said)
        self.assertIn("SKIPPED (1):", said)
        self.assertIn("tests/test_skip.py: test_skip.Skips.test_needs_kicad - no KiCad here", said)
        self.assertIn("NOT GREEN (4):", said)
        self.assertIn("tests/test_red.py: failed 1, errors 0 - test_red.Red.test_fails", said)
        self.assertIn("tests/test_crash.py: the module's process ended with exit code 7 and left no numbers (a crash)", said)
        self.assertIn("tests/test_import_error.py: failed 0, errors 1", said)
        self.assertIn("tests/test_empty.py: ran no test at all", said)
        self.assertIn("NOT ALL GREEN", said)
        rows = self.rows()
        self.assertEqual(len(rows), 7)
        self.assertEqual((rows["tests/test_green.py"]["exit"], rows["tests/test_green.py"]["ok"],
                          rows["tests/test_green.py"]["green"]), (0, 2, True))
        self.assertEqual((rows["tests/test_crash.py"]["exit"], rows["tests/test_crash.py"]["green"]), (7, False))
        self.assertEqual(rows["tests/test_skip.py"]["skips"], [["test_skip.Skips.test_needs_kicad", "no KiCad here"]])
        self.assertTrue(rows["tests/test_skip.py"]["green"])                   # a skip is named, it does not fail the run
        self.assertGreater(rows["tests/test_green.py"]["peak_mb"], 8)          # the module's own interpreter, not a launcher
        self.assertIsNone(rows["tests/test_crash.py"]["peak_mb"])              # a crash says no number - none is guessed
        pids = {name: pid for name, pid, _quick in self.ran()}
        self.assertEqual(sorted(pids), ["crash", "green", "packaged", "red", "skip"])
        self.assertEqual(len(set(pids.values())), 5)                           # a process each
        self.assertTrue(all(quick == "-" for _name, _pid, quick in self.ran()))

    def test_ok_is_counted_not_computed_where_a_class_is_skipped_or_breaks_before_its_tests(self):
        """CHECKER-V2's reading of 2026-12-06 (C-710): `run - failed - errors - skipped` is one too low where a class is
        skipped or breaks in setUpClass - unittest adds it to skipped / errors and not to the tests run - and below zero
        where one test fails in three subtests. OK is the count of the tests that passed."""
        extra = {
            "tests/test_class_skipped.py": (
                "import unittest\n"
                "class Passes(unittest.TestCase):\n"
                "    def test_one(self):\n        pass\n"
                "    def test_two(self):\n        pass\n"
                "    def test_three(self):\n        pass\n"
                "class NoKicad(unittest.TestCase):\n"
                "    @classmethod\n"
                "    def setUpClass(cls):\n        raise unittest.SkipTest('no KiCad here')\n"
                "    def test_never_runs(self):\n        pass\n"),
            "tests/test_subtests.py": (
                "import unittest\n"
                "class Sub(unittest.TestCase):\n"
                "    def test_three_fail_inside(self):\n"
                "        for value in (1, 2, 3):\n"
                "            with self.subTest(value=value):\n"
                "                self.assertEqual(value, 0)\n"
                "    def test_passes(self):\n        pass\n"),
            "tests/test_class_error.py": (
                "import unittest\n"
                "class Passes(unittest.TestCase):\n"
                "    def test_one(self):\n        pass\n"
                "class Breaks(unittest.TestCase):\n"
                "    @classmethod\n"
                "    def setUpClass(cls):\n        raise RuntimeError('no fixture')\n"
                "    def test_never_runs(self):\n        pass\n"),
        }
        for name, text in extra.items():
            (self.toy / name).write_text(text, encoding="utf-8")
        done = self.run_tests("--only", "test_class_skipped", "--only", "test_subtests", "--only", "test_class_error",
                              "--results", "counted.jsonl")
        self.assertEqual(done.returncode, 1, done.stdout + done.stderr)
        rows = self.rows("counted.jsonl")
        skipped = rows["tests/test_class_skipped.py"]
        self.assertEqual((skipped["run"], skipped["ok"], skipped["skipped"], skipped["green"]), (3, 3, 1, True))
        self.assertEqual(skipped["skips"][0][1], "no KiCad here")
        sub = rows["tests/test_subtests.py"]
        self.assertEqual((sub["run"], sub["ok"], sub["failed"], sub["green"]), (2, 1, 3, False))
        broken = rows["tests/test_class_error.py"]
        self.assertEqual((broken["run"], broken["ok"], broken["errors"], broken["green"]), (1, 1, 1, False))
        self.assertIn("TOTAL                    3 modules   run     6   OK     5   failed   3   errors   1   skipped   1", done.stdout)

    def test_what_a_module_prints_reaches_the_caller_under_v_and_for_a_module_that_is_not_green(self):
        """CHECKER-V2's measurement of 2026-12-06 (C-710): the module's process is hidden and had no handle of the caller -
        with -v not one line of a module was printed, and a red module was named without its traceback."""
        done = self.run_tests("--only", "test_green", "--only", "test_red", "-v")
        said = done.stdout + done.stderr
        self.assertEqual(done.returncode, 1, said)
        self.assertIn("test_passes_one (test_green.Green.test_passes_one)", said)      # the names, under -v
        self.assertIn("AssertionError: 1 != 2", said)                                  # the traceback of what failed
        done = self.run_tests("--only", "test_green", "--only", "test_red")
        said = done.stdout + done.stderr
        self.assertIn("what the module's process printed", said)                       # a red module says why, also without -v
        self.assertIn("AssertionError: 1 != 2", said)
        self.assertNotIn("test_passes_one (test_green.Green.test_passes_one)", said)   # a green one stays one line
        rows_file = self.toy / "printed.jsonl"
        self.run_tests("--only", "test_red", "--results", "printed.jsonl")
        self.assertNotIn("_printed", rows_file.read_text(encoding="utf-8"))            # the output is no part of a results line

    def test_only_the_modules_named_and_all_green_ends_zero(self):
        done = self.run_tests("--only", "test_green", "--only", "pcbx/tests", "--quick")
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertIn("TOTAL                    2 modules   run     3   OK     3", done.stdout)
        self.assertIn("ALL GREEN", done.stdout)
        self.assertNotIn("NOT ALL GREEN", done.stdout)
        self.assertEqual(sorted((name, quick) for name, _pid, quick in self.ran()), [("green", "1"), ("packaged", "1")])

    def test_a_run_goes_on_behind_the_modules_a_results_file_already_has(self):
        first = self.run_tests("--only", "test_green", "--only", "test_skip", "--results", "results.jsonl")
        self.assertEqual(first.returncode, 0, first.stdout + first.stderr)
        self.assertEqual(sorted(name for name, _pid, _quick in self.ran()), ["green", "skip"])
        second = self.run_tests("--resume", "results.jsonl")
        self.assertEqual(second.returncode, 1, second.stdout + second.stderr)
        self.assertIn("--resume: 2 of 7 modules stand in results.jsonl and are not run again", second.stdout)
        self.assertNotIn("] tests/test_green.py", second.stdout)
        names = sorted(name for name, _pid, _quick in self.ran())
        self.assertEqual(names, ["crash", "green", "packaged", "red", "skip"])          # green and skip ran ONCE
        self.assertIn("TOTAL                    7 modules   run     8   OK     5   failed   1   errors   1   skipped   1",
                      second.stdout)                                                  # their numbers are in the sum
        self.assertIn("tests/test_skip.py: test_skip.Skips.test_needs_kicad - no KiCad here", second.stdout)
        self.assertEqual(len(self.rows()), 7)

    def test_a_name_for_the_tests_and_a_module_that_then_runs_nothing(self):
        done = self.run_tests("--only", "test_green", "--only", "test_red", "-k", "passes_one")
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)                 # test_red runs nothing: not failed
        self.assertIn("TOTAL                    2 modules   run     1   OK     1", done.stdout)

    def test_the_help_the_list_and_an_unknown_word_start_nothing(self):
        for arguments, code, words in ((("-h",), 0, "EVERY TEST MODULE RUNS IN A PROCESS OF ITS OWN"),
                                       (("--help", "--quick"), 0, "EVERY TEST MODULE RUNS IN A PROCESS OF ITS OWN"),
                                       (("--list",), 0, "7 test modules - nothing was started"),
                                       (("--everything",), 2, "unknown argument(s) ['--everything'] - nothing was started"),
                                       (("-k",), 2, "-k without its value"),
                                       (("--module-limit-s", "soon"), 2, "is no number")):
            done = self.run_tests(*arguments)
            self.assertEqual(done.returncode, code, arguments)
            self.assertIn(words, done.stdout, arguments)
        self.assertIn("pcbx/tests/test_packaged.py", self.run_tests("--list").stdout)
        self.assertEqual(self.ran(), [])                                             # no test of the toy ever ran

    def test_a_module_that_runs_past_its_limit_is_ended_and_the_next_one_runs(self):
        (self.toy / "tests" / "test_a_slow_one.py").write_text(SLOW, encoding="utf-8")
        done = self.run_tests("--only", "test_a_slow_one", "--only", "test_green", "--module-limit-s", "3")
        self.assertEqual(done.returncode, 1, done.stdout + done.stderr)
        self.assertIn("tests/test_a_slow_one.py: ended at its limit of 3 s", done.stdout)
        self.assertEqual([name for name, _pid, _quick in self.ran()], ["slow", "green"])   # the next module ran


if __name__ == "__main__":
    unittest.main()
