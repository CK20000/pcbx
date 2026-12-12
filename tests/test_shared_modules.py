"""
Tests of the shared modules that are a contract between two BUILDERs (coordinator-owned):
    pcbx.route.backends   - discovery of the routing backends (BUILDER-A's router, BUILDER-B's external backends)
    pcbx.improve          - the switches of the improvement loop, and the overrides they bring into pcbx.knowledge
    pcbx.kicad            - a headless KiCad job cannot wait for a click and does not outlive its time limit
"""
import importlib
import os
import shutil
import sys
import unittest
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from pcbx.route import backends  # noqa: E402

GOOD = """
NAME = "{name}"
LICENSE = "MIT"
def available():
    return {ok}, "{why}"
def run(board_path, out_path, nets, protected, rules, layer_plan, time_limit_s, log_path):
    return {{"ok": True, "routed_nets": list(nets), "failed_nets": [], "seconds": 0.0, "notes": []}}
"""


class BackendDiscovery(unittest.TestCase):
    def setUp(self):
        self.folder = ROOT / "tmp" / f"backends_{uuid.uuid4().hex[:8]}"
        self.folder.mkdir(parents=True)
        self.tag = uuid.uuid4().hex[:6]
        backends.__path__.append(str(self.folder))
        importlib.invalidate_caches()

    def tearDown(self):
        backends.__path__.remove(str(self.folder))
        for name in [n for n in sys.modules if n.startswith("pcbx.route.backends.t_")]:
            del sys.modules[name]
        shutil.rmtree(self.folder, ignore_errors=True)
        importlib.invalidate_caches()

    def write(self, name, text):
        (self.folder / f"{name}.py").write_text(text, encoding="utf-8")
        importlib.invalidate_caches()
        return name

    def test_a_module_with_the_four_names_is_a_backend(self):
        good = self.write(f"t_good_{self.tag}", GOOD.format(name=f"t_good_{self.tag}", ok=True, why="ready"))
        away = self.write(f"t_away_{self.tag}", GOOD.format(name=f"t_away_{self.tag}", ok=False, why="java missing"))
        self.write(f"_helper_{self.tag}", "X = 1\n")
        found = backends.names()
        self.assertIn(good, found)
        self.assertIn(away, found)
        self.assertNotIn(f"_helper_{self.tag}", found)
        if "own" in found:
            self.assertEqual(found[0], "own")
        module = backends.load(good)
        result = module.run("in.kicad_pcb", "out.kicad_pcb", ["A", "B"], [], {}, {}, 10.0, "log.txt")
        self.assertEqual(result["routed_nets"], ["A", "B"])
        rows = {row["name"]: row for row in backends.describe()}
        self.assertEqual((rows[good]["available"], rows[good]["license"]), (True, "MIT"))
        self.assertEqual((rows[away]["available"], rows[away]["why"]), (False, "java missing"))

    def test_an_incomplete_or_broken_backend_is_named_and_does_not_hide_the_others(self):
        good = self.write(f"t_good_{self.tag}", GOOD.format(name=f"t_good_{self.tag}", ok=True, why="ready"))
        half = self.write(f"t_half_{self.tag}", 'NAME = "t_half_%s"\nLICENSE = "MIT"\n' % self.tag)
        other = self.write(f"t_other_{self.tag}", GOOD.format(name="somebody_else", ok=True, why="ready"))
        broken = self.write(f"t_broken_{self.tag}", "import a_module_that_does_not_exist\n")
        with self.assertRaises(backends.BackendError) as caught:
            backends.load(half)
        self.assertIn("available, run", str(caught.exception))
        with self.assertRaises(backends.BackendError) as caught:
            backends.load(other)
        self.assertIn("file name and NAME must agree", str(caught.exception))
        with self.assertRaises(backends.BackendError):
            backends.load(broken)
        with self.assertRaises(backends.BackendError):
            backends.load("no_such_backend")
        rows = {row["name"]: row for row in backends.describe()}          # never raises
        self.assertTrue(rows[good]["available"])
        for name in (half, other, broken):
            self.assertFalse(rows[name]["available"])
            self.assertIn("Error", rows[name]["why"])


    def test_best_is_reached_through_the_package_and_is_no_backend(self):
        """backends.best (BUILDER-B, B-310) is a function of the package, loaded on its first call; the helper module
        behind it is not listed as a backend, and it never writes over the board it was given (HR-OUT-01).
        `judge` (B-318R, in the tree since 2026-12-06 00:08; swarm/INTERFACES.md 7) is one keyword more and optional:
        a call without it reaches the helper exactly as before. (This test did not know the keyword until the full
        pass of the tests of 2026-12-06 18:27 found it red: a move of a shared package is followed by this module.)"""
        import inspect
        self.assertNotIn("_best", backends.names())
        self.assertNotIn("best", backends.names())
        signature = inspect.signature(backends.best)
        self.assertEqual(list(signature.parameters), ["board_path", "out_path", "nets", "protected", "rules",
                                                      "layer_plan", "time_limit_s", "log_path", "names", "judge"])
        for optional in ("log_path", "names", "judge"):
            self.assertIsNone(signature.parameters[optional].default, optional)
        board = self.folder / "same.kicad_pcb"
        board.write_text("(kicad_pcb)", encoding="utf-8")
        with self.assertRaises(Exception) as caught:
            backends.best(board, board, None, [], {}, {}, 5.0)
        self.assertIn("never writes over the board it was given", str(caught.exception))
        self.assertEqual(board.read_text(encoding="utf-8"), "(kicad_pcb)")


class ImproveSwitches(unittest.TestCase):
    """pcbx.improve: a loop change is on when it is kept or named in PCBX_TRY; overrides reach pcbx.knowledge."""

    def setUp(self):
        from pcbx import improve, knowledge
        self.improve, self.knowledge = improve, knowledge
        self.file = ROOT / "tmp" / f"improvements_{uuid.uuid4().hex[:8]}.yaml"
        self.saved = {name: os.environ.get(name) for name in (improve.ENV_FILE, improve.ENV_TRY)}
        os.environ[improve.ENV_FILE] = str(self.file)
        os.environ.pop(improve.ENV_TRY, None)

    def tearDown(self):
        for name, value in self.saved.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value
        self.file.unlink(missing_ok=True)
        self.knowledge.load(refresh=True)                       # back to the real knowledge base

    def write(self, text):
        self.file.write_text(text, encoding="utf-8")
        self.improve.reload()

    def test_a_switch_is_on_when_kept_or_tried(self):
        self.write("kept: [L-701]\nreverted: [L-702]\noverrides: {}\n")
        self.assertTrue(self.improve.on("L-701"))
        self.assertFalse(self.improve.on("L-702"))
        self.assertFalse(self.improve.on("L-703"))
        os.environ[self.improve.ENV_TRY] = "L-703, L-702"
        self.assertTrue(self.improve.on("L-703"))
        self.assertTrue(self.improve.on("L-702"))                # a reverted change may be tried again
        self.assertEqual(self.improve.active(), {"kept": ["L-701"], "trying": ["L-703", "L-702"]})
        for name in ("L-701", "L-702", "L-703"):
            self.assertIn(name, self.improve.used())
        with self.assertRaises(self.improve.ImprovementError):
            self.improve.on("via cost 25")
        self.assertEqual(self.improve.problems(), [])

    def test_a_change_of_v2_is_switched_by_its_name(self):
        """Task C-006: a change of v2 has a name for its switch - V2-<NAME> in capitals, digits and dashes, the form
        tools/swarm.py asks of `done --switch` - beside the loop tasks' L-<n>. Every other word is still no switch."""
        self.write("kept: [L-701, V2-OUTLINE-FP]\nreverted: [V2-TRIED-1]\noverrides: {}\n")
        self.assertTrue(self.improve.on("V2-OUTLINE-FP"))                     # kept: on
        self.assertFalse(self.improve.on("V2-TRIED-1"))                       # reverted: off
        self.assertFalse(self.improve.on("V2-AREA-PROOF"))                    # named nowhere: off, and no error
        self.assertEqual(self.improve.problems(), [])                         # a V2 name in the file is no form error
        os.environ[self.improve.ENV_TRY] = "V2-AREA-PROOF, L-703"
        self.assertTrue(self.improve.on("V2-AREA-PROOF"))                     # tried: on
        self.assertTrue(self.improve.on("L-703"))
        self.assertEqual(self.improve.active(), {"kept": ["L-701", "V2-OUTLINE-FP"], "trying": ["V2-AREA-PROOF", "L-703"]})
        for name in ("V2-OUTLINE-FP", "V2-TRIED-1", "V2-AREA-PROOF"):
            self.assertIn(name, self.improve.used())
        for word in ("V2-", "V2-A", "V2-x1", "v2-outline-fp", "V2_OUTLINE", "V3-OUTLINE", "V2-OUTLINE FP", "V2--",
                     "L-", "X-701", "V2-" + "A" * 32, " V2-OUTLINE-FP", "OUTLINE-FP", ""):
            with self.subTest(word=word), self.assertRaises(self.improve.ImprovementError):
                self.improve.on(word)
        self.assertTrue(self.improve.ID_FORM.match("V2-" + "A" * 31))          # the longest name the swarm tool takes
        self.write("kept: [V2-OUTLINE-FP, v2-lower]\nreverted: []\noverrides:\n  V2-OUTLINE-FP:\n    preferences: {}\n"
                   "  V2 bad:\n    preferences: {}\n")
        self.assertEqual(self.improve.problems(), ["improvements.yaml kept: 'v2-lower' is not a loop task id",
                                                   "improvements.yaml overrides: 'V2 bad' is not a loop task id"])

    def test_an_override_of_a_v2_change_acts_only_while_it_is_on(self):
        """... and the overrides of knowledge/improvements.yaml reach pcbx.knowledge for a V2 name as for L-<n>."""
        self.write("kept: []\nreverted: []\noverrides:\n  V2-STITCH-RADIUS:\n    preferences:\n"
                   "      routing.stitch_via_radius_mm: 1.5\n")
        self.assertEqual(self.knowledge.load(refresh=True).pref["routing"]["stitch_via_radius_mm"], 1.0)   # off
        os.environ[self.improve.ENV_TRY] = "V2-STITCH-RADIUS"
        self.assertEqual(self.knowledge.load().pref["routing"]["stitch_via_radius_mm"], 1.5)               # tried
        os.environ.pop(self.improve.ENV_TRY)
        self.assertEqual(self.knowledge.load().pref["routing"]["stitch_via_radius_mm"], 1.0)

    def test_no_file_means_nothing_is_on_and_the_knowledge_is_untouched(self):
        self.file.unlink(missing_ok=True)
        self.improve.reload()
        self.assertFalse(self.improve.on("L-701"))
        radius = self.knowledge.load(refresh=True).pref["routing"]["stitch_via_radius_mm"]
        self.assertEqual(radius, 1.0)

    def test_an_override_replaces_a_value_only_while_its_change_is_on(self):
        self.write("kept: []\nreverted: []\noverrides:\n  L-704:\n    preferences:\n"
                   "      routing.stitch_via_radius_mm: 1.5\n      routing.order.0: tried_first\n")
        base = self.knowledge.load(refresh=True)
        self.assertEqual(base.pref["routing"]["stitch_via_radius_mm"], 1.0)        # off: the file as it stands
        first = base.pref["routing"]["order"][0]
        os.environ[self.improve.ENV_TRY] = "L-704"
        tried = self.knowledge.load()                             # the cache follows the set of active changes
        self.assertEqual(tried.pref["routing"]["stitch_via_radius_mm"], 1.5)
        self.assertEqual(tried.pref["routing"]["order"][0], "tried_first")
        os.environ.pop(self.improve.ENV_TRY)
        self.assertEqual(self.knowledge.load().pref["routing"]["order"][0], first)
        self.write("kept: [L-704]\nreverted: []\noverrides:\n  L-704:\n    preferences:\n"
                   "      routing.stitch_via_radius_mm: 1.5\n")
        self.assertEqual(self.knowledge.load(refresh=True).pref["routing"]["stitch_via_radius_mm"], 1.5)   # kept

    def test_an_override_of_something_that_does_not_exist_is_an_error(self):
        self.write("kept: [L-705]\nreverted: []\noverrides:\n  L-705:\n    preferences:\n      routing.no_such_value: 3\n")
        with self.assertRaises(self.improve.ImprovementError) as caught:
            self.knowledge.load(refresh=True)
        self.assertIn("no_such_value", str(caught.exception))
        self.write("kept: [L-705, bad id]\nreverted: [L-705]\noverrides:\n  L-705:\n    hard_rules: {}\n")
        found = " | ".join(self.improve.problems())
        self.assertIn("not a loop task id", found)
        self.assertIn("both kept and reverted", found)
        self.assertIn("unknown section", found)


class ProjectContext(unittest.TestCase):
    """What travels with a board into a working copy (pcbx.kicad.copy_project_context)."""

    def test_the_owners_values_file_travels_with_the_project(self):
        """CHECKER-V's verification of B-105: `<stem>.pcbx.yaml` beside the input was not copied, so `pcbx rules`
        left a net at its ASSUMED current although the owner had given one ('my overrides win')."""
        from pcbx import kicad
        work = ROOT / "tmp" / f"context_{uuid.uuid4().hex[:8]}"
        source, target = work / "in", work / "out"
        (source / "sub").mkdir(parents=True)
        (source / "pcbx_out" / "old_run").mkdir(parents=True)
        try:
            for name in ("demo.kicad_pro", "demo.kicad_dru", "demo.kicad_sch", "other.kicad_pro"):
                (source / name).write_text("(x)", encoding="utf-8")
            (source / "demo.pcbx.yaml").write_text("currents: {'+5V': {amps: 4.0}}\n", encoding="utf-8")
            (source / "other.pcbx.yaml").write_text("currents: {}\n", encoding="utf-8")
            (source / "sub" / "demo.pcbx.yaml").write_text("currents: {}\n", encoding="utf-8")
            (source / "pcbx_out" / "old_run" / "demo.pcbx.yaml").write_text("currents: {}\n", encoding="utf-8")
            (source / "notes.txt").write_text("not part of the project", encoding="utf-8")
            copied = kicad.copy_project_context(source, target, "demo", "work")
            names = sorted(path.relative_to(target).as_posix() for path in copied)
            self.assertEqual(names, ["work.kicad_dru", "work.kicad_pro", "work.kicad_sch", "work.pcbx.yaml"])
            self.assertEqual((target / "work.pcbx.yaml").read_bytes(), (source / "demo.pcbx.yaml").read_bytes())
            same = kicad.copy_project_context(source, work / "same", "demo")
            self.assertIn("demo.pcbx.yaml", [path.name for path in same])
        finally:
            shutil.rmtree(work, ignore_errors=True)


class KiCadJobs(unittest.TestCase):
    """A headless KiCad job must not be able to wait for a click, and must not outlive its time limit.
    (2026-12-01: a 'wxWidgets Debug Alert' window of a DSN export stood on the owner's screen - CASE-046.)"""

    def test_a_job_that_asserts_inside_wxwidgets_finishes(self):
        from pcbx import kicad
        board = next((ROOT / "boards" / "stickhub").glob("*.kicad_pcb"))
        target = ROOT / "tmp" / f"dsn_{uuid.uuid4().hex[:8]}.dsn"
        try:
            self.assertTrue(kicad.export_dsn(board, target))          # this export raised the assert window
            self.assertGreater(target.stat().st_size, 10000)
        finally:
            target.unlink(missing_ok=True)
        out = kicad.run_python("""
            import wx
            wx.LogWarning("a message that would have been a window")
            print("asserts off:", hasattr(wx, "DisableAsserts"))
        """, timeout=60)
        self.assertIn("asserts off: True", out)
        self.assertIn("a message that would have been a window", kicad.last_stderr)

    # A helper process for the three tests below: it adds a line to the file it is given five times a second and
    # ends by itself after 40 s. Whether it still runs is read from the file - no process is looked up.
    BEAT = ("import sys, time\n"
            "end = time.time() + 40\n"
            "while time.time() < end:\n"
            "    open(sys.argv[1], 'a').write('beat\\n')\n"
            "    time.sleep(0.2)\n")

    @staticmethod
    def _beats(beat: Path, wait_s: float = 20.0) -> bool:
        """Has the helper written at least one line (it was started and ran)?"""
        import time
        end = time.time() + wait_s
        while time.time() < end:
            if beat.exists() and beat.stat().st_size > 0:
                return True
            time.sleep(0.1)
        return False

    @staticmethod
    def _stands_still(beat: Path) -> bool:
        """Has the helper that wrote into `beat` ended? It ran (the file is not empty) and writes no more."""
        import time
        time.sleep(1.0)
        size = beat.stat().st_size if beat.exists() else 0
        time.sleep(1.5)
        return size > 0 and beat.stat().st_size == size

    def test_a_job_past_its_limit_is_ended_with_everything_it_started(self):
        import subprocess
        import time
        from pcbx import kicad
        beat = ROOT / "tmp" / f"beat_{uuid.uuid4().hex[:8]}.txt"
        script = f"""
            import subprocess, sys, time
            subprocess.Popen([sys.executable, "-c", {self.BEAT!r}, r"{beat}"])
            time.sleep(120)
        """
        started = time.time()
        try:
            with self.assertRaises(subprocess.TimeoutExpired):
                kicad.run_python(script, timeout=10)
            self.assertLess(time.time() - started, 60)
            self.assertTrue(self._stands_still(beat))               # the job's own child is gone as well
        finally:
            beat.unlink(missing_ok=True)

    def test_what_a_job_left_behind_is_ended_through_its_job_and_not_found_by_a_parent_id(self):
        """The owner's rule of 2026-12-02 09:13 and BUILDER-B's finding of 09:31. A child that has ended by itself
        but left a helper holding its output: at the limit the helper is ended too - it is in the job object of
        the child, the system's own list of what the child started. A search for 'the processes whose parent id is
        the child's' finds nothing here (the child is gone), and could name a stranger, because Windows gives
        process ids out again."""
        import subprocess
        import time
        from pcbx import kicad
        beat = ROOT / "tmp" / f"beat_{uuid.uuid4().hex[:8]}.txt"
        leaves_a_helper = ("import subprocess, sys\n"
                           f"subprocess.Popen([sys.executable, '-c', {self.BEAT!r}, r'{beat}'],\n"
                           "                 stdout=sys.stdout, stderr=sys.stderr)\n")
        started = time.time()
        try:
            with self.assertRaises(subprocess.TimeoutExpired):
                kicad._run_captured([sys.executable, "-c", leaves_a_helper], timeout=5)
            self.assertLess(time.time() - started, 15)              # ended at the limit, not waited out
            self.assertTrue(self._stands_still(beat))
        finally:
            beat.unlink(missing_ok=True)

    def test_a_child_is_ended_through_the_handle_its_starter_holds(self):
        """`job_for_child` / `end_child` / `close_job`, as the engine, the runner and the plugin use them: with a
        job the child and what it started end together; without one the child alone, by its own handle."""
        import subprocess
        from pcbx import kicad
        beats = [ROOT / "tmp" / f"beat_{uuid.uuid4().hex[:8]}.txt" for _ in range(2)]
        starts_a_helper = ("import subprocess, sys, time\n"
                           f"subprocess.Popen([sys.executable, '-c', {self.BEAT!r}, sys.argv[1]])\n"
                           "time.sleep(60)\n")
        children = []
        try:
            child = subprocess.Popen([sys.executable, "-c", starts_a_helper, str(beats[0])])
            children.append(child)
            job = kicad.job_for_child(child)
            if os.name == "nt":
                self.assertTrue(job)
            self.assertTrue(self._beats(beats[0]))
            self.assertEqual(kicad.end_child(child, job), bool(job))
            kicad.close_job(job)
            child.wait(timeout=20)
            self.assertNotEqual(child.returncode, 0)
            if job:
                self.assertTrue(self._stands_still(beats[0]))       # the helper went with its job

            alone = subprocess.Popen([sys.executable, "-c", self.BEAT, str(beats[1])])
            children.append(alone)
            self.assertTrue(self._beats(beats[1]))
            self.assertFalse(kicad.end_child(alone, None))          # no job: the child alone, by its handle
            alone.wait(timeout=20)
            self.assertTrue(self._stands_still(beats[1]))
            kicad.close_job(None)                                   # nothing to give back: no error
        finally:
            for started_here in children:
                if started_here.poll() is None:
                    started_here.kill()                             # this test's own child, by its own handle
            for beat in beats:
                beat.unlink(missing_ok=True)

    def test_every_job_is_written_down_with_its_process_id_when_a_file_is_named(self):
        """The owner's rule of 2026-12-02 09:13: every KiCad or kicad-cli process a chat starts is recorded at its
        start. With PCBX_PIDS_FILE set, every job of pcbx.kicad adds one line - time, its process id, the id of the
        process that started it, what it is, its command line; without the variable nothing is written, and a
        file that cannot be written stops no job."""
        from pcbx import kicad
        folder = ROOT / "tmp" / f"pids_{uuid.uuid4().hex[:8]}"
        folder.mkdir(parents=True)
        target = folder / "pids.txt"
        before = os.environ.pop("PCBX_PIDS_FILE", None)
        try:
            kicad.run_cli(["version"], timeout=120)
            self.assertFalse(target.exists())
            os.environ["PCBX_PIDS_FILE"] = str(target)
            kicad.run_cli(["version"], timeout=120)
            self.assertIn("one job", kicad.run_python("print('one job')", timeout=300))
            lines = [line.split("\t") for line in target.read_text(encoding="utf-8").splitlines()]
            self.assertEqual(len(lines), 2)
            for line in lines:
                self.assertEqual(len(line), 5)
                self.assertGreater(int(line[1]), 0)
                self.assertEqual(int(line[2]), os.getpid())
            self.assertIn("kicad-cli", lines[0][3].lower())
            self.assertIn("version", lines[0][4])
            self.assertIn("python", lines[1][3].lower())
            os.environ["PCBX_PIDS_FILE"] = str(folder / "no_such_folder" / "pids.txt")
            kicad.run_cli(["version"], timeout=120)
        finally:
            os.environ.pop("PCBX_PIDS_FILE", None)
            if before is not None:
                os.environ["PCBX_PIDS_FILE"] = before
            shutil.rmtree(folder, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
