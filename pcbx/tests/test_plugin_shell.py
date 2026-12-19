"""
The plugin shell (pcbx/plugin) - task B-600.

  * the plugin package loads in KiCad's own Python and registers its action (pcbx.kicad.run_python);
  * from KiCad's Python it starts the engine of ES\\.venv as a SEPARATE process on the saved board file; the board
    file stays byte for byte what it was; exit code, run folder and report come back;
  * the result window (wx, built but never shown) shows the verdict and the report;
  * the ES folder is found through the link, through pcbx_home.txt of a copied plugin and through PCBX_HOME;
  * the install script only prints;
  * the sources of the package KiCad loads touch nothing of KiCad's API but ActionPlugin, GetBoard and GetFileName
    (HR-TOOL-03). Since B-601 the button also offers route / place / all and, after `route`, the push of the new
    tracks and vias: that is pcbx/plugin/push.py, a process of its own - its tests are test_plugin_engine.py.

  * B-602 (the window): after a push that did not go through - KiCad was busy (the push's exit code 5), not reached,
    another board was open, a bug - the button 'Put the new tracks and vias into the open board' is live again in
    the same window, after a push that went through it stays grey; the window shows the push's own sentence and the
    launcher's line for the code, no bare 'ended with exit code 5'.

  * B-603 (Stop): a run the user stopped is called 'stopped by you after N s', not 'done' - the exit code of a process
    that is ended from outside (1 on Windows) is no verdict. The verdict says 'NO result' and that nothing can be put
    into the open board, the lines under it list what the run folder holds - also a board file that a stop in the
    run's last seconds left there without run.json ('may be cut off: do not use it'); the push stays grey unless
    run.json and its result board are there (the engine writes run.json last). Tested with a real run that is
    stopped, with a Job whose 'engine' is a small sleeping process of the test's own over run folders in each
    state (also a folder that held a former run: its files are never called this run's result - start() notes
    what lay there), and with the window in KiCad's Python (never shown) whose own on_stop ends a real run. A run
    that ends by itself reads as before.

  * B-604 (the window at its own width, and what a check leaves): no form of the result window's status line is cut
    at the window's own width - the verdict of a stopped run over a run folder in each state, and the line of a run
    that ended by itself with each exit code, for every action, at the text scale 1.00, 1.25 and 1.50. Where the
    sentence is wider than the room the window gives, the window breaks it into lines; the lines joined are the
    launcher's sentence, word for word. Every button lies inside the window at those three scales: the window is
    never narrower than its row of buttons needs. Measured in the window built in KiCad's Python and never shown.
    And `pcbx check` writes check.json and no report: the verdict of a check that ends with exit code 1 names
    check.json, not 'the report', and the button that opens the file reads 'Open check.json'. A 1 is called pcbx's
    verdict only with the file pcbx writes before it ends so - check.json, and run.json after the other four
    commands: over a run folder without it the line says that there is no verdict and points to what the engine
    printed (Python's own 1 when the engine did not start, a process that was ended from outside). And the seconds
    in a run's line are the run's own: they stop at its end and stay when the window writes its text again.

Not tested here: the button inside the running KiCad window (see pcbx/plugin/README.md).
"""
import importlib.util
import io
import json
import os
import re
import shutil
import subprocess
import sys
import time
import unittest
import uuid
from contextlib import redirect_stdout
from pathlib import Path

from pcbx import kfile, kicad
from pcbx.plugin import install

ROOT = Path(__file__).resolve().parent.parent.parent
PLUGIN = ROOT / "pcbx" / "plugin"
PACKAGE = PLUGIN / "pcbx_kicad"
FIXTURE = ROOT / "pcbx" / "tests" / "fixtures" / "c" / "place_small.kicad_pcb"


def load_launcher(path=PACKAGE / "launcher.py"):
    """The launcher module by its file (the package itself needs KiCad's pcbnew and wx)."""
    spec = importlib.util.spec_from_file_location(f"pcbx_launcher_{uuid.uuid4().hex[:6]}", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class Work:
    """A scratch folder in ES/tmp with a copy of the fixture project in <path>/in; removed afterwards."""

    def __enter__(self):
        self.path = ROOT / "tmp" / f"test_c_{uuid.uuid4().hex[:8]}"
        (self.path / "in").mkdir(parents=True)
        for suffix in (".kicad_pcb", ".kicad_pro"):
            shutil.copyfile(FIXTURE.with_suffix(suffix), self.path / "in" / (FIXTURE.stem + suffix))
        self.board = self.path / "in" / FIXTURE.name
        return self

    def __exit__(self, *_exc):
        shutil.rmtree(self.path, ignore_errors=True)


class TestLauncher(unittest.TestCase):
    def setUp(self):
        self.launcher = load_launcher()

    def test_es_is_found_from_the_plugin_folder(self):
        self.assertEqual(Path(self.launcher.find_home()), ROOT)
        self.assertTrue(self.launcher.is_home(str(ROOT)))
        self.assertEqual(Path(self.launcher.engine_python(str(ROOT))), ROOT / ".venv" / "Scripts" / "python.exe")

    def test_a_copied_plugin_finds_es_through_its_note_or_the_environment(self):
        with Work() as work:
            copy = work.path / "plugins" / "pcbx_kicad"
            shutil.copytree(PACKAGE, copy, ignore=shutil.ignore_patterns("__pycache__"))
            launcher = load_launcher(copy / "launcher.py")
            with self.assertRaises(launcher.LauncherError) as caught:       # a bare copy does not know where ES is
                launcher.find_home()
            self.assertIn("PCBX_HOME", str(caught.exception))
            self.assertIn("pcbx_home.txt", str(caught.exception))
            (copy / "pcbx_home.txt").write_text(str(ROOT) + "\n", encoding="utf-8")     # what the install command writes
            self.assertEqual(Path(launcher.find_home()), ROOT)
            (copy / "pcbx_home.txt").write_text("C:\\nowhere\\at\\all\n", encoding="utf-8")
            old = os.environ.get("PCBX_HOME")
            os.environ["PCBX_HOME"] = str(ROOT)
            try:
                self.assertEqual(Path(launcher.find_home()), ROOT)          # the environment variable wins
            finally:
                if old is None:
                    os.environ.pop("PCBX_HOME", None)
                else:
                    os.environ["PCBX_HOME"] = old

    def test_the_command_is_the_command_line_of_pcbx(self):
        launcher = self.launcher
        argv = launcher.command(str(ROOT), "check", str(FIXTURE), str(ROOT / "tmp" / "x"))
        self.assertEqual(argv, [str(ROOT / ".venv" / "Scripts" / "python.exe"), "-m", "pcbx", "check", str(FIXTURE),
                                "--out", str(ROOT / "tmp" / "x")])
        with self.assertRaises(launcher.LauncherError):
            launcher.command(str(ROOT), "format_disk", str(FIXTURE), "x")
        out = Path(launcher.default_out(str(FIXTURE), "rules"))
        self.assertEqual(out.parent, FIXTURE.parent / "pcbx_out")           # beside the project, as the CLI does
        self.assertRegex(out.name, r"^rules_\d{8}_\d{6}$")
        self.assertEqual(sorted(launcher.ACTIONS), ["all", "check", "place", "route", "rules"])       # B-601

    def test_a_board_without_a_file_is_refused(self):
        with self.assertRaises(self.launcher.LauncherError) as caught:
            self.launcher.start("check", str(ROOT / "tmp" / "no_such_board.kicad_pcb"))
        self.assertIn("save it first", str(caught.exception))
        with self.assertRaises(self.launcher.LauncherError):
            self.launcher.start("check", "")

    def test_rules_run_as_a_separate_process_and_the_board_is_untouched(self):
        with Work() as work:
            before = {path.name: kfile.sha256_of(path) for path in (work.path / "in").iterdir()}
            job = self.launcher.run("rules", str(work.board), timeout=300)       # the default run folder
            self.assertEqual(job.exit_code, 0, job.log())
            self.assertNotEqual(job.process.pid, os.getpid())
            self.assertEqual(Path(job.argv[0]), ROOT / ".venv" / "Scripts" / "python.exe")
            out = Path(job.out)
            self.assertEqual(out.parent, work.path / "in" / "pcbx_out")
            for name in ("report.md", "rules_report.md", "classes.json", "rules.json", "run.json"):
                self.assertTrue((out / name).is_file(), name)
            self.assertEqual(Path(job.report_path()).name, "rules_report.md")
            self.assertTrue(Path(job.log_path).is_file())
            self.assertEqual(Path(job.log_path), out.parent / (out.name + ".log"))
            text = job.text()
            self.assertIn("pcbx rules: done: classes, currents and rules are in the run folder", text)
            self.assertIn("--- rules_report.md ---", text)
            self.assertIn(str(work.board), text)
            # the project folder: the same files with the same bytes, plus pcbx_out
            after = {path.name: kfile.sha256_of(path) for path in (work.path / "in").iterdir() if path.is_file()}
            self.assertEqual(after, before)
            self.assertEqual(sorted(path.name for path in (work.path / "in").iterdir() if path.is_dir()), ["pcbx_out"])

    def test_a_failed_check_is_a_result_not_a_crash(self):
        with Work() as work:
            job = self.launcher.run("check", str(work.board), out=str(work.path / "out"), timeout=300)
            self.assertEqual(job.exit_code, 1, job.log())            # the fixture has an edge-clearance error
            # B-604 (5): `pcbx check` writes no report - its verdict names check.json, the button says what it opens
            self.assertEqual(job.meaning(), "done - with open connections or failed checks (a result, not a crash): the "
                             "counts are in this window, every item in check.json in the run folder")
            self.assertNotIn("report", job.meaning())
            self.assertTrue((work.path / "out" / "check.json").is_file())
            self.assertFalse((work.path / "out" / "report.md").exists())
            self.assertIn("check.json", job.text())
            self.assertIn("TOTAL", job.text())                       # the counts: what `pcbx check` printed
            self.assertEqual(Path(job.report_path()).name, "check.json")
            self.assertEqual(self.launcher.report_label(job.report_path()), "Open check.json")

    def test_a_check_names_check_json_and_no_report(self):
        """B-604 (5): `pcbx check` prints its counts and writes check.json - no report (CHECKER-V's check run in the real
        window: the status line said 'see the report' and the button 'Open the report' opened check.json). The verdict
        of a check that ends with exit code 1 keeps 'with open connections or failed checks (a result, not a crash)' and
        names check.json where the other four commands say 'see the report'; and the button that opens the file
        report_path() names is called by what it opens.
        B-604 (8): each of these sentences is said only over a run folder that holds the file pcbx writes before it
        ends with 1 - check.json, run.json; a 1 without it reads 'ended with exit code 1 and left no ...: that is no
        verdict ...', and what the engine printed stands in the text."""
        launcher = self.launcher
        kept = "done - with open connections or failed checks (a result, not a crash): "
        with Work() as work:
            said, bare = {}, {}
            for action in ("check", "rules", "route", "place", "all"):
                job = self.engine_stand_in(work, action=action, code=1)
                job.wait(30)
                bare[action] = job.meaning()                         # (8) a 1 over a run folder WITHOUT pcbx's file
                self.leave_what_pcbx_writes_before_a_1(job)          # ... and with it, as a 1 of pcbx's own leaves it
                said[action] = job.meaning()
                self.assertTrue(said[action].startswith(kept), said[action])        # no word of the first half changed
            self.assertEqual(said["check"], kept + "the counts are in this window, every item in check.json in the run "
                             "folder")
            self.assertNotIn("report", said["check"])
            for action in ("rules", "route", "place", "all"):
                self.assertEqual(said[action], kept + "see the report", action)     # they write one
            # B-604 (8): that sentence is said only where it is true. pcbx writes check.json (a check) or run.json (a
            # run's last file) BEFORE it ends with a 1 of its own; a 1 over a folder without that file is not pcbx's -
            # Python's own when the engine did not start (a module missing, a broken install), a process ended from
            # outside. Then nothing is called done or a result, and no counts, no check.json and no report are named:
            tail = " - the engine ended before it had finished; what it printed, if anything, is in this window"
            self.assertEqual(bare["check"], "ended with exit code 1 and left no check.json: that is no verdict of the "
                             "check" + tail)
            for action in ("rules", "route", "place", "all"):
                self.assertEqual(bare[action], "ended with exit code 1 and left no run.json: that is no verdict of the "
                                 "run" + tail, action)
            for action, sentence in bare.items():
                for word in ("done", "a result", "counts", "every item", "report"):
                    self.assertNotIn(word, sentence, action)
            # ... as when the engine does not start: Python's own exit code 1, and what it printed stands in the text
            out = work.path / "no_engine"
            out.mkdir()
            with open(str(out) + ".log", "w", encoding="utf-8") as log:
                process = subprocess.Popen([sys.executable, "-m", "pcbx_engine_that_is_not_there", "check",
                                            str(work.board)], stdin=subprocess.DEVNULL, stdout=log,
                                           stderr=subprocess.STDOUT,
                                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            job = launcher.Job("check", str(work.board), str(ROOT), str(out), process, str(out) + ".log",
                               ["python", "-m", "pcbx_engine_that_is_not_there", "check"])
            self.assertEqual(job.wait(60), 1)
            self.assertEqual(job.meaning(), bare["check"])
            shown = job.text()
            self.assertEqual(shown.splitlines()[0].split("  (exit code 1, ")[0], "pcbx check: " + bare["check"])
            self.assertIn("--- what pcbx printed ---", shown)
            self.assertIn("No module named pcbx_engine_that_is_not_there", shown)
            self.assertIsNone(job.report_path())                     # nothing to open: the button stays grey
            job = self.engine_stand_in(work, action="check", code=0)                # a check that passes reads as before
            job.wait(30)
            self.assertEqual(job.meaning(), "done: every check passed")
            # the button: while there is nothing to open, and when the file is check.json
            job = self.engine_stand_in(work, action="check", code=1)
            job.wait(30)
            self.assertIsNone(job.report_path())
            self.assertEqual(launcher.report_label(job.report_path()), "Open the report")
            (Path(job.out) / "check.json").write_text("{}", encoding="utf-8")
            self.assertEqual(Path(job.report_path()).name, "check.json")
            self.assertEqual(launcher.report_label(job.report_path()), "Open check.json")
            self.assertTrue(job.text().splitlines()[0].startswith("pcbx check: " + said["check"] + "  (exit code 1, "))
            # ... and a report is called a report: what route, rules and a refused run leave
            for action, names in (("route", ["report.md"]), ("rules", ["report.md", "rules_report.md"]),
                                  ("place", ["REFUSED.md"])):
                job = self.engine_stand_in(work, action=action, code=1)
                job.wait(30)
                for name in names:
                    (Path(job.out) / name).write_text("a report", encoding="utf-8")
                self.assertIn(Path(job.report_path()).name, names, action)
                self.assertEqual(launcher.report_label(job.report_path()), "Open the report", action)

    def test_stop_ends_the_engine(self):
        with Work() as work:
            job = self.launcher.start("rules", str(work.board), out=str(work.path / "out"))
            self.assertFalse(job.done())
            job.cancel()
            job.wait(30)
            self.assertTrue(job.done())
            self.assertNotEqual(job.exit_code, 0)                    # ended from outside, not "done"
            self.assertFalse((work.path / "out" / "report.md").exists())
            # B-603: and it is CALLED stopped - the exit code of a process ended from outside is no verdict
            self.assertTrue(job.meaning().startswith("stopped by you after "), job.meaning())
            self.assertIn("NO result", job.meaning())
            self.assertIn("nothing can be put into the open board", job.meaning())
            self.assertNotIn("done", job.meaning())
            self.assertEqual(job.text().splitlines()[0], "pcbx rules: " + job.meaning())
            self.assertIn("run.json - the last file a run writes - is missing", job.text())
            self.assertFalse(job.can_push())

    def engine_stand_in(self, work, action="route", code=None, out=None):
        """A Job whose 'engine' is a small process of this test's own: it sleeps until it is stopped (code None) or ends
        by itself with `code`. No made-up process number is ever handed to the launcher's stop. `out`: a run folder
        that is there already - the Job is then made as start() makes it, with the stamp of the run.json in it."""
        script = "import time; time.sleep(120)" if code is None else f"import sys; sys.exit({code})"
        held = [self.launcher.file_stamp(str(Path(out) / "run.json"))] if out is not None else []
        process = subprocess.Popen([sys.executable, "-c", script], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                   stderr=subprocess.DEVNULL, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if out is None:
            out = work.path / f"out_{uuid.uuid4().hex[:6]}"
            out.mkdir()
        return self.launcher.Job(action, str(work.board), str(ROOT), str(out), process, str(out) + ".log",
                                 ["pcbx", action], *held)

    def leave_what_pcbx_writes_before_a_1(self, job):
        """Into the stand-in's run folder: the file pcbx writes before it ends with exit code 1 of its own - check.json
        after a check (pcbx.checker.run writes it before cli_check returns its verdict), run.json, the last file a run
        writes (pcbx.run.Run.finish), after every other command (B-604 (8))."""
        if job.action == "check":
            (Path(job.out) / "check.json").write_text("{}", encoding="utf-8")
        else:
            (Path(job.out) / "run.json").write_text(json.dumps({"exit_code": 1, "result": None, "moved_parts": []}),
                                                    encoding="utf-8")

    def test_a_stopped_run_is_called_stopped_and_says_what_the_run_folder_holds(self):
        """B-603: what a stopped engine leaves was measured (route stopped after 3 s and 8 s: stage files, log.txt and
        work/ - no run.json, no result board; stopped the moment its board file appears: that file without run.json).
        run.json is the engine's last file, so only with it is a result whole. The four states of a run folder:"""
        launcher = self.launcher
        no_push = "nothing can be put into the open board"
        last_line = no_push + " (the button stays grey); for a result run pcbx again"
        with Work() as work:
            job = self.engine_stand_in(work)                         # (a) NONE: stopped before it had finished
            out = Path(job.out)
            (out / ".pcbx_run").write_text("marker", encoding="utf-8")
            (out / "work").mkdir()
            (out / "log.txt").write_text("a line", encoding="utf-8")
            (out / "before.png").write_bytes(b"png")
            self.assertEqual(job.meaning(), "running")
            job.cancel()
            job.wait(30)
            self.assertNotEqual(job.exit_code, 0)
            said = job.meaning()
            self.assertTrue(said.startswith("stopped by you after "), said)
            self.assertTrue(said.endswith(" s - NO result: the run folder holds only what the run wrote until then; "
                                          + no_push), said)
            self.assertNotIn("done", said)
            self.assertFalse(job.can_push())
            shown = job.text().splitlines()
            self.assertEqual(shown[0], "pcbx route: " + said)        # the verdict alone, then what the folder holds
            self.assertEqual(shown[1], "the engine's process was ended: its exit code " + str(job.exit_code)
                             + " is no verdict")
            self.assertTrue(shown[2].startswith("run.json - the last file a run writes - is missing: "), shown[2])
            self.assertEqual(shown[3], "the run folder holds: before.png, log.txt, work/ - what the run wrote until "
                             "then, none of it a result")            # the folder itself, without the marker
            self.assertEqual(shown[4], last_line)
            self.assertTrue(shown[5].startswith("board (saved file): "), shown[5])
            self.assertNotIn("a result, not a crash", job.text())
            self.assertNotIn("result board (a COPY", job.text())
            job.cancel()                                             # a second press changes nothing
            self.assertEqual(job.meaning(), said)
            job = self.engine_stand_in(work)                         # (b) NONE: before the run folder held a thing
            job.cancel()
            job.wait(30)
            self.assertIn("NO result", job.meaning())
            self.assertIn("the run folder holds: nothing", job.text().splitlines())
            # (c) WHOLE: the stop reached a run that had just written its whole result - run.json and its board
            for code, pushed in ((0, True), (1, True), (3, False)):
                job = self.engine_stand_in(work)
                out = Path(job.out)
                record = {"exit_code": code, "result": "b.kicad_pcb" if code != 3 else None, "moved_parts": []}
                if code != 3:
                    (out / "b.kicad_pcb").write_text("(kicad_pcb)", encoding="utf-8")
                (out / "run.json").write_text(json.dumps(record), encoding="utf-8")
                job.cancel()
                job.wait(30)
                said = job.meaning()
                own = launcher.DONE["route"] if code == 0 else launcher.EXIT_MEANING[code]
                self.assertTrue(said.startswith("stopped by you after "), said)
                self.assertTrue(said.endswith(" s - but the run had already finished, its result is whole: " + own),
                                said)
                self.assertNotIn(no_push, job.text())
                self.assertIn("run.json - the last file a run writes - is in the run folder: ", job.text())
                self.assertEqual(job.can_push(), pushed, said)       # grey unless the whole result is there
                self.assertEqual("result board (a COPY - your board file is unchanged): " + str(out / "b.kicad_pcb")
                                 in job.text().splitlines(), code != 3)
            # (d) CUT: the stop fell into the run's last seconds - its board file is copied, run.json never written
            job = self.engine_stand_in(work)
            out = Path(job.out)
            (out / "b.kicad_pcb").write_text("(kicad_pcb", encoding="utf-8")
            (out / "log.txt").write_text("a line", encoding="utf-8")
            job.cancel()
            job.wait(30)
            said = job.meaning()
            self.assertTrue(said.startswith("stopped by you after "), said)
            self.assertTrue(said.endswith(" s - NO result: the board file in the run folder has no run.json and may be "
                                          "cut off - do not use it; " + no_push), said)
            shown = job.text().splitlines()
            self.assertEqual(shown[3], "the run folder holds: b.kicad_pcb, log.txt - what the run wrote until then, "
                             "none of it a result")
            self.assertTrue(shown[4].startswith("b.kicad_pcb: a board file without the report and run.json"), shown[4])
            self.assertTrue(shown[4].endswith("it may be cut off: do not use it"), shown[4])
            self.assertEqual(shown[5], last_line)
            self.assertIsNone(job.result_board())
            self.assertFalse(job.can_push())
            # (e) LOST: run.json names a result board that is not in the run folder
            job = self.engine_stand_in(work)
            out = Path(job.out)
            (out / "run.json").write_text(json.dumps({"exit_code": 0, "result": "b.kicad_pcb", "moved_parts": []}),
                                          encoding="utf-8")
            job.cancel()
            job.wait(30)
            said = job.meaning()
            self.assertTrue(said.endswith(" s - NO result: run.json names a result board that is not in the run "
                                          "folder; " + no_push), said)
            self.assertNotIn("done", said)
            shown = job.text().splitlines()
            self.assertEqual(shown[2], "run.json names b.kicad_pcb as the result board, and that file is not in the "
                             "run folder")
            self.assertEqual(shown[4], last_line)
            self.assertFalse(job.can_push())
            # (f) OLD: the run folder held a FINISHED former run, and the stop came before the engine had cleared it
            #     (CHECKER-B's finding; only start(out=...) can name such a folder, the button always takes a new one)
            former = work.path / "former"
            former.mkdir()
            (former / "b.kicad_pcb").write_text("(kicad_pcb)", encoding="utf-8")
            (former / "report.md").write_text("the former run's report", encoding="utf-8")
            (former / "run.json").write_text(json.dumps({"exit_code": 0, "result": "b.kicad_pcb", "moved_parts": []}),
                                             encoding="utf-8")
            job = self.engine_stand_in(work, out=former)
            self.assertEqual(job.held_before, launcher.file_stamp(str(former / "run.json")))
            job.cancel()
            job.wait(30)
            said = job.meaning()
            self.assertTrue(said.endswith(" s - NO result: the run folder still holds a former run's files; "
                                          + no_push), said)
            self.assertNotIn("whole", said)
            self.assertFalse(job.can_push())
            shown = job.text().splitlines()
            self.assertTrue(shown[2].startswith("run.json in the run folder lay there before this run was started: "),
                            shown[2])
            self.assertEqual(shown[3], "the run folder holds: b.kicad_pcb, report.md, run.json - a former run's files, "
                             "none of them this run's")
            self.assertEqual(shown[4], last_line)
            self.assertNotIn("result board (a COPY", job.text())
            self.assertNotIn("the former run's report", job.text())
            # ... and a run.json that was written AFTER the start is this run's own: the result is whole
            (former / "run.json").write_text(json.dumps({"exit_code": 1, "result": "b.kicad_pcb", "moved_parts": [],
                                                         "written": "by this run"}), encoding="utf-8")
            self.assertTrue(job.meaning().endswith(", its result is whole: " + launcher.EXIT_MEANING[1]), job.meaning())
            self.assertTrue(job.can_push())
            self.assertIn("the former run's report", job.text())     # the report beside it is shown again

    def test_start_notes_what_lay_in_the_run_folder_before(self):
        """B-603 (CHECKER-B's finding): a real run into a folder that holds a FINISHED run, stopped at once. start()
        has noted the stamp of the run.json that lay there; whether the engine had cleared the folder already or not,
        the stopped run is never said to have a whole result, and the former run's report is not shown as its own."""
        launcher = self.launcher
        with Work() as work:
            out = work.path / "out"
            first = launcher.run("rules", str(work.board), out=str(out), timeout=300)
            self.assertEqual(first.exit_code, 0, first.log())
            self.assertIsNone(first.held_before)                     # a new folder held nothing
            before = launcher.file_stamp(str(out / "run.json"))
            self.assertIsNotNone(before)
            job = launcher.start("rules", str(work.board), out=str(out))
            job.cancel()
            job.wait(30)
            self.assertEqual(job.held_before, before)
            self.assertIn(job.stopped_with(), ("old", "none", "cut"))
            if launcher.file_stamp(str(out / "run.json")) == before:
                self.assertEqual(job.stopped_with(), "old")
                self.assertIn("the run folder still holds a former run's files", job.meaning())
            self.assertTrue(job.meaning().startswith("stopped by you after "), job.meaning())
            self.assertIn("NO result", job.meaning())
            self.assertNotIn("whole", job.meaning())
            self.assertNotIn("--- rules_report.md ---", job.text())
            self.assertNotIn("--- report.md ---", job.text())
            self.assertFalse(job.can_push())

    def test_a_run_that_ends_by_itself_reads_as_before(self):
        """B-603 (2): exit code 0, 1, 3 or another one of a run that ended by itself means what it meant; a press on
        Stop (or closing the window) after the end notes nothing. B-604 (8): a run that ends by itself with 1 has
        written run.json, its last file - a 1 over a run folder without it is not the run's own (the engine did not
        start, or its process was ended from outside) and is not called 'done ... (a result, not a crash)'."""
        launcher = self.launcher
        with Work() as work:
            for code in (0, 1, 3, 7):
                job = self.engine_stand_in(work, code=code)
                job.wait(30)
                job.cancel()
                self.assertEqual(job.exit_code, code)
                self.assertIsNone(getattr(job, "stopped_after", None))
                if code == 1:
                    self.assertEqual(job.meaning(), "ended with exit code 1 and left no run.json: that is no verdict of "
                                     "the run - the engine ended before it had finished; what it printed, if anything, "
                                     "is in this window")
                    self.assertNotIn("done", job.text().splitlines()[0])
                    self.leave_what_pcbx_writes_before_a_1(job)      # what a run that ends by itself with 1 has written
                wanted = (launcher.DONE["route"] if code == 0 else
                          launcher.EXIT_MEANING.get(code, "ended with exit code " + str(code)))
                self.assertEqual(job.meaning(), wanted)
                self.assertIn("(exit code " + str(code) + ", ", job.text().splitlines()[0])
                self.assertFalse(job.can_push())                     # no result board in this folder

    def test_the_seconds_of_a_run_are_its_own(self):
        """B-604 (9) (CHECKER-V in the real window: after a push the summary's first line read '(exit code 0, 434 s)'
        for a run whose line had read '(exit code 0, 16 s)' when it ended - the seconds were counted anew, from the
        run's start to the moment the text was built again). The seconds of a run are its own: they grow while the
        engine runs and stop at its end - the line is the same however late and however often it is asked."""
        with Work() as work:
            job = self.engine_stand_in(work)                         # an engine that goes on
            before = job.seconds
            time.sleep(0.3)
            self.assertGreater(job.seconds, before)                  # while it runs the seconds grow
            job.cancel()
            job.wait(30)
            job = self.engine_stand_in(work, code=0)                 # a run that ends by itself
            job.wait(30)
            line, seconds = job.text().splitlines()[0], job.seconds
            self.assertRegex(line, r"^pcbx route: done: .*  \(exit code 0, \d+ s\)$")
            time.sleep(1.6)                                          # the window stays open ...
            self.assertEqual(job.text().splitlines()[0], line)       # ... and builds its text again: the same line
            self.assertEqual(job.seconds, seconds)
            self.assertLess(seconds, 30)


class TestInKiCad(unittest.TestCase):
    """The plugin in KiCad's own Python (the Python beside kicad-cli, with pcbnew and wx)."""

    def run_in_kicad(self, lines, args):
        out = kicad.run_python("\n".join(lines), [str(PLUGIN)] + [str(arg) for arg in args], timeout=600)
        return json.loads(out.strip().splitlines()[-1])

    def test_the_plugin_loads_and_registers(self):
        info = self.run_in_kicad([
            "import sys, json, os",
            "sys.path.insert(0, sys.argv[1])",
            # KiCad's own Python aborts on a second register() where no application exists (inside KiCad one does):
            # the package registers two actions now - the page and the classic dialogs (order no. 49)
            "import wx",
            "app = wx.App(False)",
            "import pcbnew",
            "import pcbx_kicad                                  # registers the actions, as KiCad's loader does",
            "from pcbx_kicad import action, launcher",
            "plugin = action.PcbxAction()",
            "print(json.dumps({'name': plugin.name, 'category': plugin.category, 'button': plugin.show_toolbar_button,",
            "                  'icon': plugin.icon_file_name, 'is_action': isinstance(plugin, pcbnew.ActionPlugin),",
            "                  'home': launcher.find_home(), 'python': list(sys.version_info[:2]),",
            "                  'pcbnew': pcbnew.GetBuildVersion()}))",
        ], [])
        self.assertEqual(info["name"], "pcbx: the pcbx page (health check, place, route, tools)")     # order no. 49
        self.assertEqual((info["category"], info["button"], info["is_action"]), ("pcbx", True, True))
        self.assertEqual(Path(info["icon"]), PACKAGE / "icon.png")
        self.assertTrue(Path(info["icon"]).is_file())
        self.assertEqual(Path(info["home"]), ROOT)
        self.assertEqual(info["pcbnew"].split(".")[0], str(kicad.find().major))

    def test_page_has_its_own_icon_and_movable_title_bar(self):
        """Real wx layout and events. No browser, mouse capture or visible window in the test process."""
        from textwrap import dedent

        script = dedent("""
            import sys, json, wx, wx.html2
            from unittest.mock import patch
            sys.path.insert(0, sys.argv[1])
            app = wx.App(False)
            from pcbx_kicad import window

            class View(wx.Panel):
                def LoadURL(self, url):
                    self.url = url

            class HiddenFrame(window.PageFrame):
                def Iconize(self, iconize=True):
                    self.iconized = iconize

                def IsIconized(self):
                    return self.iconized

                def Raise(self):
                    pass

            path = 'demo.kicad_pcb'
            with patch.object(wx.html2.WebView, 'New', side_effect=lambda parent, **kw: View(parent, style=kw['style'])):
                frame = HiddenFrame(None, path, 'about:blank')
            window._frames[path] = frame
            frame.Layout()
            bar = frame.title_bar
            seen = {'title': frame.GetTitle(), 'caption': frame.HasFlag(wx.CAPTION),
                    'no_border': frame.HasFlag(wx.BORDER_NONE) and frame.view.HasFlag(wx.BORDER_NONE),
                    'resize': [frame._edges((0, 0)), frame._edges((100, 50))], 'url': frame.view.url,
                    'icons': [frame.GetIcons().GetIcon(size).GetWidth() for size in (16, 24, 32, 48)],
                    'above': bar.GetRect().Bottom + 1 == frame.view.GetPosition().y,
                    'right': bar.minimize.GetRect().Right < bar.maximize.GetPosition().x and
                             bar.maximize.GetRect().Right < bar.close.GetPosition().x and
                             bar.close.GetRect().Right == bar.GetClientSize().width - 1}
            cursor = wx.SetCursorEvent(0, 0)
            frame.GetEventHandler().ProcessEvent(cursor)
            seen['resize_cursor'] = cursor.HasCursor()
            bar.maximize.GetEventHandler().ProcessEvent(wx.CommandEvent(wx.wxEVT_BUTTON, bar.maximize.GetId()))
            seen['maximized'] = frame.IsMaximized()
            bar.GetEventHandler().ProcessEvent(wx.MouseEvent(wx.wxEVT_LEFT_DCLICK))
            seen['unmaximized'] = not frame.IsMaximized()
            capture = []
            bar.CaptureMouse = lambda: capture.append(True)
            bar.HasCapture = lambda: bool(capture)
            bar.ReleaseMouse = capture.clear
            start = frame.GetPosition()
            for kind, pos in [(wx.wxEVT_LEFT_DOWN, (10, 12)), (wx.wxEVT_MOTION, (43, 39)),
                              (wx.wxEVT_LEFT_UP, (43, 39))]:
                event = wx.MouseEvent(kind)
                event.SetPosition(pos)
                event.SetLeftDown(kind != wx.wxEVT_LEFT_UP)
                bar.GetEventHandler().ProcessEvent(event)
            seen['drag'] = [list(frame.GetPosition() - start), bar.HasCapture()]
            bar.minimize.GetEventHandler().ProcessEvent(wx.CommandEvent(wx.wxEVT_BUTTON, bar.minimize.GetId()))
            seen['minimized'] = frame.IsIconized()
            seen['restored'] = window.open_page(None, path) is frame and not frame.IsIconized()
            bar.close.GetEventHandler().ProcessEvent(wx.CommandEvent(wx.wxEVT_BUTTON, bar.close.GetId()))
            seen['closed'] = path not in window._frames and not frame.timer.IsRunning()
            print(json.dumps(seen))
        """)
        self.assertEqual(self.run_in_kicad([script], []), {
            "title": "pcbx - demo.kicad_pcb", "caption": False, "no_border": True,
            "resize": [[-1, -1], [0, 0]], "url": "about:blank",
            "resize_cursor": True, "maximized": True, "unmaximized": True,
            "icons": [16, 24, 32, 48], "above": True, "right": True, "drag": [[33, 27], False],
            "minimized": True, "restored": True, "closed": True,
        })

    def test_the_button_opens_the_page_and_the_menu_entry_the_classic_dialogs(self):
        """Order no. 49: the toolbar button (PcbxAction) opens the pcbx page of the SAVED board - pcbx_kicad.window's
        open_page(parent, board path), no choice box; the classic dialogs are the menu entry PcbxClassicAction, no
        button. The page is a stand-in here: no server and no web view start in a test."""
        with Work() as work:
            info = self.run_in_kicad([
                "import sys, json, os",
                "sys.path.insert(0, sys.argv[1])",
                "import wx",
                "app = wx.App(False)",
                "import pcbnew",
                "import pcbx_kicad",
                "from pcbx_kicad import action, window",
                "seen = {'pages': [], 'boxes': [], 'asked': []}",
                "window.open_page = lambda parent, board_path: seen['pages'].append(board_path)",
                "action.wx.MessageBox = lambda *a, **k: seen['boxes'].append(str(a[0]))",
                "action._ask_action = lambda parent, board_path: seen['asked'].append(board_path)     # (None: nothing runs)",
                "class Saved(object):",
                "    def GetFileName(self):",
                "        return sys.argv[2]",
                "pcbnew.GetBoard = lambda: Saved()",
                "os.environ.pop('PCBX_CLASSIC', None)",
                "page, classic = action.PcbxAction(), action.PcbxClassicAction()",
                "page.Run()",
                "seen['after_page'] = list(seen['asked'])",
                "classic.Run()",
                "seen['buttons'] = [page.show_toolbar_button, classic.show_toolbar_button]",
                "print(json.dumps(seen))",
            ], [work.board])
        self.assertEqual(info["pages"], [str(work.board)], "the button opens the page of the saved board, once")
        self.assertEqual(info["after_page"], [], "the button asks nothing: the page is the whole of it")
        self.assertEqual(info["asked"], [str(work.board)], "the menu entry asks what to run, as v2.0.0's button did")
        self.assertEqual(info["boxes"], [])
        self.assertEqual(info["buttons"], [True, False])

    def test_the_engine_is_started_from_kicad_as_its_own_process(self):
        with Work() as work:
            before = kfile.sha256_of(work.board)
            info = self.run_in_kicad([
                "import sys, json, os",
                "sys.path.insert(0, sys.argv[1])",
                "import wx",
                "app = wx.App(False)",
                "from pcbx_kicad import action, launcher",
                "job = launcher.run('check', sys.argv[2], out=sys.argv[3], timeout=300)",
                "window = action.RunWindow(None, job)                # built, never shown",
                "window.on_timer(None)",
                "info = {'exit': job.exit_code, 'argv': job.argv, 'pid': job.process.pid, 'own_pid': os.getpid(),",
                "        'files': sorted(os.listdir(job.out)), 'status': window.status.GetLabel(),",
                "        'text': window.text.GetValue()[:4000], 'shown': window.IsShown(),",
                "        'stop': window.stop_button.IsEnabled(), 'folder': window.folder_button.IsEnabled(),",
                "        'report': window.report_button.IsEnabled(), 'timer': window.timer.IsRunning(),",
                "        'push': window.push_button.IsEnabled(), 'report_label': window.report_button.GetLabel(),",
                "        'executable': sys.executable}",
                "window.Destroy()",
                "print(json.dumps(info))",
            ], [work.board, work.path / "out"])
            self.assertEqual(info["exit"], 1)                                  # a result: the fixture fails a check
            self.assertEqual(Path(info["argv"][0]), ROOT / ".venv" / "Scripts" / "python.exe")
            self.assertEqual(info["argv"][1:4], ["-m", "pcbx", "check"])
            self.assertNotEqual(info["pid"], info["own_pid"])
            self.assertNotEqual(Path(info["executable"]).parent, ROOT / ".venv" / "Scripts")     # KiCad's Python ran the plugin
            self.assertEqual(info["files"], ["check.json"])
            # B-604 (5): a check writes no report - the line names check.json, the button says what it opens
            self.assertEqual(" ".join(info["status"].splitlines()), "pcbx check: done - with open connections or failed "
                             "checks (a result, not a crash): the counts are in this window, every item in check.json in "
                             "the run folder")
            self.assertIn("check.json", info["text"])
            self.assertIn("TOTAL", info["text"])                               # the counts are in this window
            self.assertEqual(info["report_label"], "Open check.json")
            self.assertEqual((info["shown"], info["stop"], info["folder"], info["report"], info["timer"]),
                             (False, False, True, True, False))
            self.assertFalse(info["push"], "the push into the open board is offered after `route` only (B-601)")
            self.assertEqual(kfile.sha256_of(work.board), before)              # the saved board is untouched

    def test_the_window_calls_a_stopped_run_stopped(self):
        """B-603: the result window of a REAL run, built in KiCad's Python and never shown; its own on_stop ends the
        run - the Stop button goes grey, the status says 'stopping ...', then the verdict says 'stopped by you after
        N s' and no 'done'; the push stays grey."""
        with Work() as work:
            seen = self.run_in_kicad([
                "import sys, json, os",
                "sys.path.insert(0, sys.argv[1])",
                "import wx",
                "app = wx.App(False)",
                "from pcbx_kicad import action, launcher",
                "job = launcher.start('rules', sys.argv[2], out=sys.argv[3])",
                "window = action.RunWindow(None, job)               # built, never shown",
                "window.on_timer(None)",
                "running = {'status': window.status.GetLabel(), 'stop': window.stop_button.IsEnabled()}",
                "window.on_stop(None)                                # the press on Stop",
                "pressed = {'status': window.status.GetLabel(), 'stop': window.stop_button.IsEnabled()}",
                "job.wait(60)",
                "window.on_timer(None)",
                "seen = {'running': running, 'pressed': pressed, 'exit': job.exit_code,",
                "        'status': ' '.join(window.status.GetLabel().splitlines()),   # a wide line is wrapped (B-604)",
                "        'first': (window.text.GetValue().splitlines() or [''])[0], 'push': window.push_button.IsEnabled(),",
                "        'stop': window.stop_button.IsEnabled(), 'shown': window.IsShown(), 'timer': window.timer.IsRunning(),",
                "        'files': sorted(os.listdir(job.out)) if os.path.isdir(job.out) else []}",
                "window.Destroy()",
                "print(json.dumps(seen))",
            ], [work.board, work.path / "out"])
        self.assertIn("pcbx rules is running on the saved board", seen["running"]["status"])
        self.assertTrue(seen["running"]["stop"])
        self.assertEqual((seen["pressed"]["status"], seen["pressed"]["stop"]), ("pcbx rules: stopping ...", False))
        self.assertNotEqual(seen["exit"], 0)
        self.assertTrue(seen["status"].startswith("pcbx rules: stopped by you after "), seen["status"])
        self.assertIn("NO result", seen["status"])
        self.assertIn("nothing can be put into the open board", seen["status"])
        self.assertEqual(seen["first"], seen["status"])               # the verdict alone on the first line
        self.assertNotIn("done", seen["status"])
        self.assertTrue(seen["first"].startswith("pcbx rules: stopped by you after "), seen["first"])
        self.assertEqual((seen["push"], seen["stop"], seen["shown"], seen["timer"]), (False, False, False, False))
        self.assertNotIn("run.json", seen["files"])

    def test_the_runs_seconds_stay_when_the_window_writes_its_text_again(self):
        """B-604 (9), as it was seen in the real window (F3): the result window of a finished route run - the launcher's
        own Job, the window built in KiCad's Python and never shown. 1.6 s after the run's end a push ends (refused:
        exit code 5) and 1.6 s later another one (through: 0); each time the window writes its text again, the push's
        lines above the run's. The run's line - 'pcbx route: done: ... (exit code 0, N s)' - is the line it was when the
        run ended, and the Job's seconds are the same."""
        with Work() as work:
            out = work.path / "run"
            out.mkdir()
            (out / "b.kicad_pcb").write_text("(kicad_pcb)", encoding="utf-8")
            (out / "run.json").write_text(json.dumps({"exit_code": 0, "result": "b.kicad_pcb", "moved_parts": []}),
                                          encoding="utf-8")
            seen = self.run_in_kicad([
                "import sys, json, os, time",
                "sys.path.insert(0, sys.argv[1])",
                "import wx",
                "app = wx.App(False)",
                "from pcbx_kicad import action, launcher",
                "class Ended:                                       # a process that has ended with this exit code",
                "    pid = 0",
                "    def __init__(self, code): self.code = code",
                "    def poll(self): return self.code",
                "job = launcher.Job('route', sys.argv[2], sys.argv[3], sys.argv[4], Ended(0), sys.argv[4] + '.log',",
                "                   ['pcbx', 'route'])",
                "window = action.RunWindow(None, job)               # built, never shown",
                "window.on_timer(None)                              # the run has ended: the window shows its text",
                "def run_lines():",
                "    return [line for line in window.text.GetValue().splitlines() if line.startswith('pcbx route: ')]",
                "seen = {'at_the_end': run_lines(), 'seconds': job.seconds, 'offered': window.push_button.IsEnabled(),",
                "        'later': {}}",
                "log = sys.argv[4] + '.push.log'",
                "for code in (5, 0):",
                "    time.sleep(1.6)                                 # the window stays open; then a push ends",
                "    with open(log, 'w', encoding='utf-8') as handle:",
                "        handle.write('what the push said')",
                "    window.push_button.Disable()                    # as on_push leaves it when the push starts",
                "    window.push_job = launcher.PushJob(Ended(code), log, ['push'])",
                "    window.on_timer(None)                           # the window writes its text again",
                "    seen['later'][str(code)] = {",
                "        'lines': run_lines(), 'seconds': job.seconds, 'shown': window.IsShown(),",
                "        'push': window.text.GetValue().startswith('--- tracks and vias into the open board ---')}",
                "window.Destroy()",
                "print(json.dumps(seen))",
            ], [work.board, ROOT, out])
        self.assertEqual(len(seen["at_the_end"]), 1, seen["at_the_end"])
        line = seen["at_the_end"][0]
        self.assertRegex(line, r"^pcbx route: done: .*  \(exit code 0, \d+ s\)$")
        self.assertTrue(seen["offered"], "the push is offered after the route run")
        self.assertEqual(sorted(seen["later"]), ["0", "5"])
        for code, later in seen["later"].items():
            said = f"after a push that ended with exit code {code}"
            self.assertFalse(later["shown"], "a window was shown")
            self.assertTrue(later["push"], "the window did not write its text again " + said)
            self.assertEqual(later["lines"], [line], "the run's line " + said)
            self.assertEqual(later["seconds"], seen["seconds"], "the seconds of the run " + said)

    def status_line_cases(self, work):
        """The cases of the status line (B-604): a run folder in each state a stopped run can leave - the states of
        launcher.Job.stopped_with() - and, for every action, a run stopped after 12 s and after 3600 s over each of
        them, and a run that ended by itself with each exit code - with 1 twice: over a folder without the file pcbx
        writes before a 1 of its own (no verdict, (8)) and over one with it. -> dicts for the script in KiCad's
        Python."""
        def folder(name, files):
            out = work.path / "states" / name
            out.mkdir(parents=True)
            for file_name, content in files.items():
                (out / file_name).write_text(content, encoding="utf-8")
            return str(out)

        def record(code, result="b.kicad_pcb"):
            return json.dumps({"exit_code": code, "result": result, "moved_parts": []})

        board = "(kicad_pcb)"
        folders = [("none", folder("none", {"log.txt": "a line", "before.png": "png"}), False),
                   ("lost", folder("lost", {"run.json": record(0)}), False),
                   ("cut", folder("cut", {"b.kicad_pcb": "(kicad_pcb", "log.txt": "a line"}), False),
                   ("whole", folder("whole_0", {"b.kicad_pcb": board, "run.json": record(0)}), False),
                   ("whole", folder("whole_1", {"b.kicad_pcb": board, "run.json": record(1)}), False),
                   ("whole", folder("whole_3", {"run.json": record(3, None)}), False),
                   ("old", folder("old", {"b.kicad_pcb": board, "report.md": "a former run's", "run.json": record(0)}),
                    True)]
        # what pcbx writes before it ends with a 1 of its own: check.json (a check), report.md and run.json (a run)
        own_1 = folder("own_1", {"check.json": "{}", "report.md": "a report", "run.json": record(1, None)})
        cases = []
        for action in ("check", "rules", "route", "place", "all"):
            common = {"action": action, "board": str(work.board)}
            for state, out, old in folders:
                for seconds in (12.0, 3600.0):
                    cases.append(dict(common, name=f"{action}, stopped after {seconds:.0f} s, {Path(out).name}",
                                      state=state, out=out, old=old, code=1, stopped_after=seconds))
            for code in (0, 1, 2, 3, 4, 7):
                cases.append(dict(common, name=f"{action}, ended by itself with {code}", state="ended",
                                  out=folders[0][1], old=False, code=code, stopped_after=None))
            cases.append(dict(common, name=f"{action}, ended by itself with 1 and its file", state="ended",
                              out=own_1, old=False, code=1, stopped_after=None))    # (8): over 'none' a 1 is no verdict
        return cases

    def test_no_form_of_the_status_line_is_cut_at_the_windows_width(self):
        """B-604: the status line of the result window in every form - a run the user stopped, over a run folder in
        each state (none, lost, cut, whole with the run's own exit code 0, 1 and 3, old), and a run that ended by itself
        with each exit code - for every action, after 12 s and after 3600 s, at the text scale 1.00, 1.25 and 1.50 (the
        font of the line scaled in the same window: inside KiCad on a screen scaled above 100 % the text is larger and
        the window's 900 px are not). The window is built in KiCad's Python and never shown, then laid out with a size
        event. In every case no line of the status line is wider than the width the window gives it, its control is
        high enough for its lines and lies inside the window with the border it has on the left, and the lines joined
        with a blank are the launcher's sentence, word for word.
        (CHECKER-B's measurement on B-603's bytes, results/verify/B-603.md section 7: one line that the window neither
        wrapped nor marked as cut - at 868 px two of the four verdicts of a stopped run lost their end.)"""
        scales = (1.0, 1.25, 1.5)
        with Work() as work:
            cases = self.status_line_cases(work)
            plan = work.path / "plan.json"
            plan.write_text(json.dumps({"scales": scales, "cases": cases}), encoding="utf-8")
            rows = self.run_in_kicad([
                "import sys, json, os",
                "sys.path.insert(0, sys.argv[1])",
                "import wx",
                "app = wx.App(False)",
                "from pcbx_kicad import action, launcher",
                "class Ended:                                       # a process that has ended with this exit code",
                "    pid = 0",
                "    def __init__(self, code): self.code = code",
                "    def poll(self): return self.code",
                "with open(sys.argv[2], 'r', encoding='utf-8') as handle:",
                "    plan = json.load(handle)",
                "rows = []",
                "for scale in plan['scales']:",
                "    for case in plan['cases']:",
                "        held = [launcher.file_stamp(os.path.join(case['out'], 'run.json'))] if case['old'] else []",
                "        job = launcher.Job(case['action'], case['board'], sys.argv[3], case['out'], Ended(case['code']),",
                "                           case['out'] + '.log', ['pcbx', case['action']], *held)",
                "        if case['stopped_after'] is not None:",
                "            job.stopped_after = case['stopped_after']   # what cancel() notes when the user stops a run",
                "        window = action.RunWindow(None, job)            # built, never shown",
                "        window.status.SetFont(window.status.GetFont().Scaled(scale))",
                "        window.on_timer(None)                           # the run has ended: the window shows the verdict",
                "        window.SendSizeEvent()                          # ... and lays itself out, as when it is shown",
                "        lines = window.status.GetLabel().splitlines()",
                "        rows.append({'case': case['name'], 'scale': scale, 'lines': lines,",
                "                     'widths': [window.status.GetTextExtent(line).GetWidth() for line in lines],",
                "                     'line_height': window.status.GetTextExtent('Xg').GetHeight(),",
                "                     'given': [window.status.GetSize().GetWidth(), window.status.GetSize().GetHeight()],",
                "                     'left': window.status.GetPosition().x,",
                "                     'inside': window.status.GetParent().GetClientSize().GetWidth(),",
                "                     'sentence': 'pcbx ' + case['action'] + ': ' + job.meaning(),",
                "                     'state': job.stopped_with() if case['stopped_after'] is not None else 'ended',",
                "                     'shown': window.IsShown()})",
                "        window.Destroy()",
                "print(json.dumps(rows))",
            ], [plan, ROOT])
        self.assertEqual(len(rows), len(scales) * len(cases))
        self.assertFalse(any(row["shown"] for row in rows), "a window was shown")
        wanted = [case["state"] for _scale in scales for case in cases]
        self.assertEqual([row["state"] for row in rows], wanted)          # every form is there, in its own state
        self.assertEqual(set(wanted), {"none", "lost", "cut", "whole", "old", "ended"})
        cut = []
        for row in rows:
            # the sentence is the launcher's, word for word: the window only breaks it into lines
            self.assertEqual(" ".join(row["lines"]), row["sentence"], row["case"])
            width, height = row["given"]                                  # what the window gives the status line
            # ... and the line's control ends a border before the window's right edge, as it begins one after the left
            self.assertLessEqual(row["left"] + width, row["inside"] - row["left"], f"{row['case']}, {row['scale']}")
            if max(row["widths"]) > width or len(row["lines"]) * row["line_height"] > height:
                cut.append(f"{row['case']}, text scale {row['scale']}: {len(row['lines'])} line(s), the widest "
                           f"{max(row['widths'])} px, in {width} x {height} px")
        self.assertEqual(len(cut), 0, f"{len(cut)} of {len(rows)} status lines are cut at the window's width, the "
                         "first: " + "; ".join(cut[:5]))
        # (8) both forms of a 1 are among them: without the file pcbx writes before a 1 of its own, and with it
        ended = {row["case"]: row["sentence"] for row in rows if row["scale"] == scales[0] and row["state"] == "ended"}
        tail = " - the engine ended before it had finished; what it printed, if anything, is in this window"
        for action in ("check", "rules", "route", "place", "all"):
            wrote, what = ("check.json", "check") if action == "check" else ("run.json", "run")
            self.assertEqual(ended[f"{action}, ended by itself with 1"], f"pcbx {action}: ended with exit code 1 and "
                             f"left no {wrote}: that is no verdict of the {what}" + tail)
            self.assertTrue(ended[f"{action}, ended by itself with 1 and its file"].startswith(
                f"pcbx {action}: done - with open connections or failed checks (a result, not a crash): "), action)
        for scale in scales:                                              # ... and the measurement is a live one
            stopped = [row for row in rows if row["scale"] == scale and row["state"] != "ended"]
            self.assertTrue(any(len(row["lines"]) > 1 for row in stopped), f"no verdict needs two lines at {scale}")

    def test_every_button_is_inside_the_window(self):
        """B-604 (7): the window is never narrower than its row of buttons needs. The window of a finished run, built in
        KiCad's Python and never shown, with the fonts of its buttons and of the status line scaled 1.00, 1.25 and 1.50
        (a larger text makes the buttons wider and the window's 900 px were not: at 1.50 the row needed 946 px of the
        868 it had - 'Close' had no width at all, 'Stop' was squeezed), laid out with a size event. Every button lies
        inside the window, behind the one before it, and none is narrower than its own best size; the window is wider
        than it was built only where its row of buttons needs it."""
        labels = ["Open the run folder", "Open the report", "Put the new tracks and vias into the open board", "Stop",
                  "Close"]
        with Work() as work:
            seen = self.run_in_kicad([
                "import sys, json, os",
                "sys.path.insert(0, sys.argv[1])",
                "import wx",
                "app = wx.App(False)",
                "from pcbx_kicad import action, launcher",
                "class Job:                                         # a route run that has ended with a result",
                "    action, out, exit_code, seconds, board_path, argv = 'route', sys.argv[2], 0, 1.0, 'board', ['pcbx']",
                "    def done(self): return True",
                "    def meaning(self): return 'done: every connection is made'",
                "    def text(self): return 'THE RUN'",
                "    def log(self, tail=0): return ''",
                "    def can_push(self): return True",
                "    def report_path(self): return None",
                "    def cancel(self): pass",
                "seen = []",
                "for scale in (1.0, 1.25, 1.5):",
                "    window = action.RunWindow(None, Job())         # built, never shown",
                "    built = window.GetClientSize().GetWidth()",
                "    buttons = [window.folder_button, window.report_button, window.push_button, window.stop_button,",
                "               window.close_button]",
                "    for control in [window.status] + buttons:",
                "        control.SetFont(control.GetFont().Scaled(scale))",
                "    window.on_timer(None)                          # the run has ended",
                "    window.SendSizeEvent()                         # the window lays itself out, as when it is shown",
                "    seen.append({'scale': scale, 'built': built, 'shown': window.IsShown(),",
                "                 'inside': window.status.GetParent().GetClientSize().GetWidth(),",
                "                 'buttons': [{'label': button.GetLabel(), 'left': button.GetPosition().x,",
                "                              'width': button.GetSize().GetWidth(), 'best': button.GetBestSize().GetWidth(),",
                "                              'text': button.GetTextExtent(button.GetLabel()).GetWidth()}",
                "                             for button in buttons]})",
                "    window.Destroy()",
                "print(json.dumps(seen))",
            ], [work.path])
        self.assertEqual([entry["scale"] for entry in seen], [1.0, 1.25, 1.5])
        for entry in seen:
            at = f" at the text scale {entry['scale']} (the window's inside: {entry['inside']} px)"
            self.assertFalse(entry["shown"], "a window was shown")
            self.assertEqual([button["label"] for button in entry["buttons"]], labels)
            right = 0
            for button in entry["buttons"]:
                said = f"'{button['label']}'{at}: {button}"
                self.assertGreaterEqual(button["left"], right, "it lies over the button before it - " + said)
                self.assertGreaterEqual(button["width"], button["best"], "narrower than it needs - " + said)
                self.assertGreater(button["width"], button["text"], "narrower than its label - " + said)
                right = button["left"] + button["width"]
                self.assertLessEqual(right, entry["inside"], "it is not inside the window - " + said)
            # the row: the five buttons, four gaps of 8 px between them, the border of 8 px on both sides
            needed = sum(button["best"] for button in entry["buttons"]) + 4 * 8 + 2 * 8
            self.assertEqual(entry["inside"], max(entry["built"], needed), "the window's width" + at)
        self.assertGreater(seen[2]["inside"], seen[2]["built"], "at 1.50 the row of buttons needs more than 900 px gave")

    def test_every_control_of_the_run_window_and_of_the_outline_box_has_a_stable_wx_name(self):
        """D-047 (task C-723): who drives the windows from outside (the CHECKER's GUI pass in an open KiCad) finds every
        control with wx.FindWindowByName(name, window) - `pcbx.run.<attribute>` in the run window, `pcbx.outline.<attribute>`
        in the box that asks for the outline's size. Both are built in KiCad's Python and never shown. No control that takes
        input is without a name, and a name of the one window is not found in the other."""
        with Work() as work:
            seen = self.run_in_kicad([
                "import sys, json, os",
                "sys.path.insert(0, sys.argv[1])",
                "import wx",
                "app = wx.App(False)",
                "from pcbx_kicad import action, launcher",
                "class Job:                                         # a place run that has ended",
                "    action, out, exit_code, seconds, board_path, argv = 'place', sys.argv[2], 0, 1.0, 'board', ['pcbx']",
                "    home, time_limit = None, 60",
                "    def done(self): return True",
                "    def meaning(self): return 'done'",
                "    def text(self): return 'THE RUN'",
                "    def log(self, tail=0): return ''",
                "    def can_push(self): return False",
                "    def report_path(self): return None",
                "    def cancel(self): pass",
                "def walk(window):",
                "    for child in window.GetChildren():",
                "        yield child",
                "        for below in walk(child):",
                "            yield below",
                "taking = (wx.TextCtrl, wx.Button)",
                "def read(window, constant):",
                "    named = window.named()",
                "    return {'window': window.GetName(), 'constant': constant, 'names': sorted(named),",
                "            'found': sorted(name for name, control in named.items() if wx.FindWindowByName(name, window) is control),",
                "            'own': sorted(name for name, control in named.items() if control.GetName() == name),",
                "            'attributes': sorted(name for name, control in named.items()",
                "                                 if getattr(window, name[len(constant) + 1:]) is control),",
                "            'unnamed': [type(child).__name__ + ' ' + child.GetName() for child in walk(window)",
                "                        if isinstance(child, taking) and child.GetName() not in named]}",
                "window = action.RunWindow(None, Job())             # built, never shown",
                "window.timer.Stop()",
                "box = action.OutlineDialog(None, Job(), asked={'can_draw': True, 'bound': 'the parts need 30 x 20 mm', 'where': ''})",
                "seen = {'run': read(window, action.RUN_NAME), 'outline': read(box, action.OUTLINE_NAME),",
                "        'shown': [window.IsShown(), box.IsShown()],",
                "        'across': [wx.FindWindowByName('pcbx.outline.width_field', window) is None,",
                "                   wx.FindWindowByName('pcbx.run.stop_button', box) is None]}",
                "box.Destroy()",
                "window.Destroy()",
                "print(json.dumps(seen))",
            ], [work.path])
        run_names = sorted(["pcbx.run." + name for name in (
            "panel", "status", "text", "folder_button", "report_button", "push_button", "stop_button", "close_button",
            "outline_text", "outline_button")])
        outline_names = sorted(["pcbx.outline." + name for name in (
            "intro", "bound", "width_label", "width_field", "height_label", "height_field", "message", "draw_button",
            "cancel_button")])
        self.assertEqual(seen["shown"], [False, False], "a window was shown")
        for key, name, names in (("run", "pcbx.run", run_names), ("outline", "pcbx.outline", outline_names)):
            found = seen[key]
            with self.subTest(window=name):
                self.assertEqual((found["window"], found["constant"]), (name, name))
                self.assertEqual(found["names"], names, "the names a driver may rely on (INTERFACES C.4)")
                self.assertEqual(found["own"], names, "every control carries its name")
                self.assertEqual(found["found"], names, "wx finds each control by its name, and no other one: the names are unique")
                self.assertEqual(found["attributes"], names, "a name says which attribute of the window the control is")
                self.assertEqual(found["unnamed"], [], "a control that takes input and has no name of the window's")
        self.assertEqual(seen["across"], [True, True], "a name of the one window is not found in the other")

    def test_the_report_button_says_what_it_opens(self):
        """B-604 (5): `pcbx check` writes check.json and no report. The window of a finished run - built in KiCad's
        Python, never shown - over run folders as the commands leave them: after a check the button reads 'Open
        check.json' and the status line names check.json and no report; after a route, a rules or a refused run it
        reads 'Open the report'; with no file to open it is grey. The button is as wide as the label it has then."""
        with Work() as work:
            folders = {}
            for name, files in (("check", ["check.json"]), ("route", ["report.md", "run.json"]),
                                ("rules", ["rules_report.md", "report.md", "run.json"]), ("place", ["REFUSED.md"]),
                                ("all", [])):
                out = work.path / "runs" / name
                out.mkdir(parents=True)
                for file_name in files:
                    (out / file_name).write_text("{}", encoding="utf-8")
                folders[name] = str(out)
            plan = work.path / "folders.json"
            plan.write_text(json.dumps(folders), encoding="utf-8")
            seen = self.run_in_kicad([
                "import sys, json, os",
                "sys.path.insert(0, sys.argv[1])",
                "import wx",
                "app = wx.App(False)",
                "from pcbx_kicad import action, launcher",
                "class Ended:                                       # a process that has ended with this exit code",
                "    pid = 0",
                "    def __init__(self, code): self.code = code",
                "    def poll(self): return self.code",
                "with open(sys.argv[2], 'r', encoding='utf-8') as handle:",
                "    folders = json.load(handle)",
                "seen = {}",
                "for name, code in (('check', 1), ('route', 1), ('rules', 0), ('place', 3), ('all', 4)):",
                "    job = launcher.Job(name, sys.argv[3], sys.argv[4], folders[name], Ended(code), folders[name] + '.log',",
                "                       ['pcbx', name])",
                "    window = action.RunWindow(None, job)           # built, never shown",
                "    before = window.report_button.GetLabel()",
                "    window.on_timer(None)                          # the run has ended",
                "    window.SendSizeEvent()                         # the window lays itself out, as when it is shown",
                "    seen[name] = {'before': before, 'label': window.report_button.GetLabel(),",
                "                  'live': window.report_button.IsEnabled(),",
                "                  'opens': os.path.basename(job.report_path() or ''),",
                "                  'status': ' '.join(window.status.GetLabel().splitlines()), 'shown': window.IsShown(),",
                "                  'width': window.report_button.GetSize().GetWidth(),",
                "                  'best': window.report_button.GetBestSize().GetWidth()}",
                "    window.Destroy()",
                "print(json.dumps(seen))",
            ], [plan, work.board, ROOT])
        self.assertEqual(sorted(seen), ["all", "check", "place", "route", "rules"])
        for name, entry in seen.items():
            self.assertFalse(entry["shown"], "a window was shown")
            self.assertEqual(entry["before"], "Open the report", name)            # while the run goes
            self.assertGreaterEqual(entry["width"], entry["best"], f"the button of {name} is narrower than its label needs")
        check = seen["check"]
        self.assertEqual((check["opens"], check["label"], check["live"]), ("check.json", "Open check.json", True))
        self.assertEqual(check["status"], "pcbx check: done - with open connections or failed checks (a result, not a "
                         "crash): the counts are in this window, every item in check.json in the run folder")
        self.assertNotIn("report", check["status"])
        for name, opens in (("route", "report.md"), ("rules", "rules_report.md"), ("place", "REFUSED.md")):
            self.assertEqual((seen[name]["opens"], seen[name]["label"], seen[name]["live"]),
                             (opens, "Open the report", True), name)
        self.assertEqual(seen["route"]["status"], "pcbx route: done - with open connections or failed checks (a result, "
                         "not a crash): see the report")
        self.assertEqual((seen["all"]["opens"], seen["all"]["label"], seen["all"]["live"]), ("", "Open the report", False))

    def test_the_push_button_is_live_again_after_a_push_that_did_not_go_through(self):
        """B-602 (7): the result window of a finished route run, built in KiCad's Python and never shown; a push that
        ended with exit code 5, 3, 2 or 4 leaves its button live for a second try, a push that went through (0) leaves
        it grey; the text names what the push said and what the code means."""
        sentence = ("not pushed: KiCad is busy - end the tool or close the box, then press the button again (KiCad said at "
                    "the tracks of the open board: 'KiCad is busy and cannot respond to API requests right now'; nothing was "
                    "created in the board)")
        with Work() as work:
            seen = self.run_in_kicad([
                "import sys, json, os",
                "sys.path.insert(0, sys.argv[1])",
                "import wx",
                "app = wx.App(False)",
                "from pcbx_kicad import action, launcher",
                "class Process:                                     # a push that has ended with this exit code",
                "    def __init__(self, code): self.code = code",
                "    def poll(self): return self.code",
                "class Job:                                         # a route run that has ended with a result",
                "    action, out, exit_code, seconds, board_path, argv = 'route', sys.argv[2], 0, 1.0, 'board', ['pcbx']",
                "    def done(self): return True",
                "    def meaning(self): return 'done: every connection is made'",
                "    def text(self): return 'THE RUN'",
                "    def log(self, tail=0): return ''",
                "    def can_push(self): return True",
                "    def report_path(self): return None",
                "    def cancel(self): pass",
                "window = action.RunWindow(None, Job())             # built, never shown",
                "window.on_timer(None)",
                "seen = {'offered': window.push_button.IsEnabled(), 'after': {}, 'meaning': launcher.PUSH_MEANING.get(5)}",
                "log = os.path.join(sys.argv[2], 'push.log')",
                "for code in (5, 3, 2, 4, 0):",
                "    with open(log, 'w', encoding='utf-8') as handle:",
                "        handle.write(sys.argv[3] if code == 5 else 'what the push said')",
                "    window.push_button.Disable()                    # as on_push leaves it when the push starts",
                "    window.push_job = launcher.PushJob(Process(code), log, ['push'])",
                "    window.on_timer(None)",
                "    seen['after'][str(code)] = {'live': window.push_button.IsEnabled(), 'over': window.push_job is None,",
                "                                'text': window.text.GetValue()[:900], 'shown': window.IsShown()}",
                "window.Destroy()",
                "print(json.dumps(seen))",
            ], [work.path, sentence])
        self.assertTrue(seen["offered"], "the push is offered after the route run")
        for code in ("5", "3", "2", "4"):
            self.assertTrue(seen["after"][code]["live"], f"after a push that ended with exit code {code} the button is grey")
        self.assertFalse(seen["after"]["0"]["live"], "after a push that went through the button is live")
        self.assertTrue(all(entry["over"] and not entry["shown"] for entry in seen["after"].values()))
        busy = seen["after"]["5"]["text"]
        self.assertIn("--- tracks and vias into the open board ---", busy)
        self.assertIn(sentence, busy)                                       # what the push said
        self.assertIsNotNone(seen["meaning"], "the launcher has no line for the push's exit code 5")
        self.assertIn("KiCad is busy", seen["meaning"])
        self.assertIn("(" + seen["meaning"] + ")", busy)                    # what the code means
        self.assertNotIn("ended with exit code", busy)
        self.assertIn("THE RUN", busy)                                      # the run's own text stays below it


class TestInstall(unittest.TestCase):
    def test_it_prints_the_commands(self):
        buffer = io.StringIO()
        with redirect_stdout(buffer):
            self.assertEqual(install.main(["--kicad", "9.0.6"]), 0)
        text = buffer.getvalue()
        self.assertIn("NOTHING HAS BEEN INSTALLED OR WRITTEN", text)
        self.assertIn(f'mklink /J "%USERPROFILE%\\Documents\\KiCad\\9.0\\scripting\\plugins\\pcbx_kicad" "{PACKAGE}"', text)
        self.assertIn(f'echo {ROOT}> "%USERPROFILE%\\Documents\\KiCad\\9.0\\scripting\\plugins\\pcbx_kicad\\pcbx_home.txt"', text)
        self.assertIn("rmdir", text)
        self.assertEqual(install.kicad_series("10.0.1"), "10.0")
        self.assertEqual(install.kicad_series(), ".".join(kicad.find().version.split(".")[:2]))

    def test_it_writes_and_runs_nothing(self):
        def listing():
            return {path.relative_to(PLUGIN).as_posix(): (path.stat().st_size, path.stat().st_mtime_ns)
                    for path in PLUGIN.rglob("*") if path.is_file() and "__pycache__" not in path.parts}
        before = listing()
        done = subprocess.run([sys.executable, "-m", "pcbx.plugin.install"], cwd=str(ROOT), capture_output=True, text=True,
                              timeout=120)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("mklink /J", done.stdout)
        self.assertEqual(listing(), before)
        source = (PLUGIN / "install.py").read_text(encoding="utf-8")
        code = source.split('"""', 2)[2]                                      # without the module text
        for forbidden in ("open(", "write_text", "write_bytes", "subprocess", "os.system", "shutil", "mkdir(",
                          "symlink", "copyfile", "Popen"):
            self.assertNotIn(forbidden, code, f"install.py must only print ({forbidden})")


class TestSources(unittest.TestCase):
    """HR-TOOL-03 / CASE-021: the plugin never changes the open board."""

    def test_only_three_things_of_kicads_api_are_used(self):
        used = set()
        for path in sorted(PACKAGE.glob("*.py")):
            text = path.read_text(encoding="utf-8")
            code = re.sub(r'""".*?"""', "", text, flags=re.S)                # the texts name what is NOT done
            used |= set(re.findall(r"\bpcbnew\.(\w+)", code))
            for forbidden in ("update_items", "create_items", "remove_items", "SetPosition", "SetOrientation",
                              "Flip(", "SaveBoard", "SetLocked", "kipy", "BOARD_COMMIT", "SetSelected", "ClearSelected",
                              "SetBrightened", "SetPath", "SetReference"):
                self.assertNotIn(forbidden, code, f"{path.name}: {forbidden}")
        self.assertEqual(used, {"ActionPlugin", "GetBoard"})
        # the board object is asked ONCE; of it the button reads the file name and - for the area dialog (C-603) -
        # which footprints are selected and their symbol paths. Reads, each named here; nothing is set, and no other
        # file of the package touches the board at all
        action = re.sub(r'""".*?"""', "", (PACKAGE / "action.py").read_text(encoding="utf-8"), flags=re.S)
        self.assertEqual(action.count("GetBoard("), 2)                   # once in each entry: the page, the classic dialogs
        self.assertEqual(sorted(set(re.findall(r"\b(?:board|footprint)\.(\w+)\(", action))),
                         ["GetFileName", "GetFootprints", "GetPath", "IsSelected"])
        # C-757: the board object the button holds is handed to time_limit.size_of, which COUNTS - its pads' nets, its
        # footprints, its copper layers. Four reads, each named here; that file sets nothing and asks KiCad for nothing
        self.assertEqual(action.count("time_limit.size_of(board)"), 1)
        counted = re.sub(r'""".*?"""', "", (PACKAGE / "time_limit.py").read_text(encoding="utf-8"), flags=re.S)
        self.assertEqual(sorted(set(re.findall(r"\b(?:board|pad)\.(\w+)\(", counted))),
                         ["GetCopperLayerCount", "GetFootprints", "GetNetCode", "GetPads"])
        self.assertNotIn("import pcbnew", counted)
        self.assertNotIn("import wx", counted)
        # order no. 49: the page's window hands the parts selected in KiCad to the page - it asks the board object once
        # a second and READS which footprints are selected, their references and symbol paths; nothing is set
        page = re.sub(r'""".*?"""', "", (PACKAGE / "window.py").read_text(encoding="utf-8"), flags=re.S)
        self.assertEqual(page.count("GetBoard("), 1)
        self.assertEqual(sorted(set(re.findall(r"\b(?:board|fp)\.(\w+)\(", page))),
                         ["GetFootprints", "GetPath", "GetReference", "IsSelected"])
        for path in sorted(PACKAGE.glob("*.py")):
            if path.name not in ("action.py", "time_limit.py", "window.py"):
                code = re.sub(r'""".*?"""', "", path.read_text(encoding="utf-8"), flags=re.S)
                self.assertEqual(re.findall(r"\b(?:GetFootprints|IsSelected|GetPath|GetPads|GetNetCode|GetCopperLayerCount)\(", code),
                                 [], path.name)
        launcher = (PACKAGE / "launcher.py").read_text(encoding="utf-8")
        self.assertNotIn("import pcbnew", launcher)
        self.assertNotIn("import wx", launcher)


if __name__ == "__main__":
    unittest.main()
