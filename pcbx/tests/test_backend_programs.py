"""
B-302 - the external routing backends as programs on this PC (pcbx/route/backends/<name>.py, pcbx/ext/).

  * the shared discovery finds each backend module by itself and every module keeps the contract of
    swarm/INTERFACES.md section 7 (NAME = file name, LICENSE, available() -> (bool, why), run(...) with the eight
    arguments); helper modules (their names start with "_") are not backends;
  * the programs in pcbx/ext are the files that were downloaded: every file matches pcbx/ext/MANIFEST.json, every
    backend's folder holds its licence text, and pcbx/ext/LICENSES.md names every backend with version, licence,
    source and the SHA-256 of its download;
  * a backend that is not available says why and returns ok False without touching anything;
  * (slow) every backend that is available routes the stripped synth_led_2layer board through run(): what it hands
    back passed the adoption gate - no net with more open connections, no DRC error type with more errors, the
    input file untouched - and at least one net is closed. Numbers of these runs are BUILDER numbers.

PCBX_QUICK=1 skips the runs of the real programs.
"""
import hashlib
import inspect
import json
import os
import shutil
import sys
import time
import types
import unittest
import uuid
from pathlib import Path

from pcbx import kicad
from pcbx.checker import drc, regress
from pcbx.route import backends
from pcbx.route.backends import _common

ROOT = Path(__file__).resolve().parents[2]
EXT = ROOT / "pcbx" / "ext"
ROW = ROOT / "bench" / "boards" / "synth_led_2layer" / "route"
STEM = "synth_led_2layer"
TMP = ROOT / "tmp" / "builder-b" / "tests"
QUICK = os.environ.get("PCBX_QUICK") == "1"
EXTERNAL = ("freerouting", "fastroute", "kicadroutingtools", "trouting")
ARGUMENTS = ["board_path", "out_path", "nets", "protected", "rules", "layer_plan", "time_limit_s", "log_path"]


def manifest_tool():
    """pcbx/ext/make_manifest.py as a module, compiled in memory: an import would leave a __pycache__ folder in
    pcbx/ext, which holds nothing but the programs and their papers."""
    path = EXT / "make_manifest.py"
    module = types.ModuleType("pcbx_ext_make_manifest")
    module.__file__ = str(path)
    exec(compile(path.read_text(encoding="utf-8"), str(path), "exec"), module.__dict__)
    return module


class Contract(unittest.TestCase):
    def test_every_backend_is_found_and_keeps_the_contract(self):
        names = backends.names()
        for name in EXTERNAL:
            self.assertIn(name, names)
        self.assertFalse([name for name in names if name.startswith("_")])
        for name in EXTERNAL:
            module = backends.load(name)
            self.assertEqual(module.NAME, name)
            self.assertTrue(isinstance(module.LICENSE, str) and module.LICENSE)
            parameters = inspect.signature(module.run).parameters
            self.assertEqual(list(parameters)[:len(ARGUMENTS)], ARGUMENTS)
            more = list(parameters)[len(ARGUMENTS):]          # B-318 (INTERFACES 7): the engine's own question
            self.assertIn(more, ([], ["judge"]))              # may be handed in as a ninth, optional argument
            if more:
                self.assertIsNone(parameters["judge"].default)
            ok, why = module.available()
            self.assertIsInstance(ok, bool)
            self.assertTrue(isinstance(why, str) and why)
        described = {row["name"]: row for row in backends.describe()}
        for name in EXTERNAL:
            self.assertEqual(described[name]["license"], backends.load(name).LICENSE)

    def test_a_missing_program_says_why_and_touches_nothing(self):
        from pcbx.route.backends import fastroute
        real = fastroute.PROGRAM
        work = TMP / f"missing_{uuid.uuid4().hex[:8]}"
        work.mkdir(parents=True)
        try:
            fastroute.PROGRAM = work / "not_here.exe"
            ok, why = fastroute.available()
            self.assertFalse(ok)
            self.assertIn("LICENSES.md", why)
            result = fastroute.run(ROW / f"{STEM}.kicad_pcb", work / "out.kicad_pcb", ["MID"], [], None, None, 60, None)
            self.assertFalse(result["ok"])
            self.assertEqual(result["failed_nets"], ["MID"])
            self.assertTrue(any("cannot run" in note for note in result["notes"]))
            self.assertEqual(list(work.iterdir()), [])
        finally:
            fastroute.PROGRAM = real
            shutil.rmtree(work, ignore_errors=True)

    def test_a_misspelt_option_is_an_error_not_a_default(self):
        from pcbx.route.backends import freerouting
        with self.assertRaises(_common.BackendError):
            _common.options("freerouting", freerouting.DEFAULTS, {"backend_options": {"freerouting": {"max_pases": 3}}})

    def test_freerouting_is_told_to_keep_its_vias_off_the_pads(self):
        """Left alone, Freerouting 2.6.0 lets 'the board's own vias decide' whether a via may touch a pad. The board
        `pcbx route` hands over carries the engine's vias; measured 2026-12-01 on synth_g4_6layer: 8 of its 8 new
        vias sat on SMD pads (HR-MFG-03), the gate took 4 of 8 nets off again; told `false`, it brought 8 of 8."""
        from pcbx.route.backends import _adopt, freerouting
        work = TMP / f"command_{uuid.uuid4().hex[:8]}"

        def arguments(**options):
            settings = _common.options("freerouting", freerouting.DEFAULTS, {"backend_options": {"freerouting": options}})
            context = {"settings": settings, "dsn": work / "b.dsn", "ses": work / "b.ses", "work": work,
                       "budget_s": 60.0, "ignore_classes": [], "project_files": {}, "board_copy": work / "b.kicad_pcb",
                       "report": work / "report.json"}
            return [text for text in freerouting._command(context) if "via_touching_pad" in text]

        real = _adopt._limits
        try:
            self.assertEqual(arguments(), ["--router.autorouter.via_touching_pad=false"])   # HR-MFG-03 as it is
            self.assertEqual(arguments(via_touching_pad=True), ["--router.autorouter.via_touching_pad=true"])
            _adopt._limits = lambda: dict(real(), via_in_pad_allowed=True)
            self.assertEqual(arguments(), [], "a via in a pad is allowed: Freerouting decides as it does by itself")
            self.assertEqual(arguments(via_touching_pad=False), ["--router.autorouter.via_touching_pad=false"])
        finally:
            _adopt._limits = real


class Programs(unittest.TestCase):
    def test_the_files_in_ext_are_the_ones_in_the_manifest(self):
        tool = manifest_tool()
        stored = json.loads((EXT / "MANIFEST.json").read_text(encoding="utf-8"))
        self.assertEqual(tool.differences(stored, tool.scan()), [])

    def test_every_backend_has_its_licence_text_and_its_line_in_licenses_md(self):
        text = (EXT / "LICENSES.md").read_text(encoding="utf-8")
        for name in EXTERNAL:
            module = backends.load(name)
            folder = EXT / name
            self.assertTrue(folder.is_dir(), f"pcbx/ext/{name} is missing")
            licence = folder / "LICENSE"
            self.assertTrue(licence.is_file() and licence.stat().st_size > 500, f"no licence text in pcbx/ext/{name}")
            self.assertIn(f"`{name}`", text)
            self.assertIn(module.VERSION, text)
            self.assertIn(module.LICENSE, text)
        hashes = set()
        for line in text.splitlines():
            for word in line.replace("`", " ").replace("|", " ").split():
                if len(word) == 64 and all(ch in "0123456789abcdef" for ch in word):
                    hashes.add(word)
        self.assertGreaterEqual(len(hashes), len(EXTERNAL), "one SHA-256 per download")
        self.assertTrue((EXT / "ROUTER_SURVEY.md").is_file())

    def test_no_source_tree_or_build_cache_in_ext(self):
        junk = [p for p in EXT.rglob("*") if p.is_dir() and p.name in ("__pycache__", "target", ".git", "node_modules")]
        self.assertEqual(junk, [])
        size = sum(p.stat().st_size for p in EXT.rglob("*") if p.is_file())
        self.assertLess(size, 120e6, "pcbx/ext must stay lean")


@unittest.skipIf(QUICK, "runs the external routers")
class Routes(unittest.TestCase):
    """Each available backend on the smallest benchmark row (4 nets, 9 connections, a GND pour on B.Cu)."""

    @classmethod
    def setUpClass(cls):
        cls.work = TMP / f"routes_{uuid.uuid4().hex[:8]}"
        cls.row = cls.work / "row"
        shutil.copytree(ROW, cls.row)
        cls.board = cls.row / f"{STEM}.kicad_pcb"
        cls.sha = hashlib.sha256(cls.board.read_bytes()).hexdigest()
        cls.before = drc.run(cls.board, parity=False, refill=True, work_dir=cls.work / "before")

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.work, ignore_errors=True)

    def route(self, name: str, limit: float = 150.0):
        module = backends.load(name)
        ok, why = module.available()
        if not ok:
            self.skipTest(f"{name} is not available here: {why}")
        out_dir = self.work / name
        out_dir.mkdir()
        kicad.copy_project_context(self.row, out_dir, STEM, with_schematic=False)
        out = out_dir / f"{STEM}.kicad_pcb"
        result = module.run(self.board, out, None, [], None, None, limit, out_dir / "backend.log")
        self.assertEqual(hashlib.sha256(self.board.read_bytes()).hexdigest(), self.sha, "the input was written")
        for key in ("ok", "routed_nets", "failed_nets", "seconds", "notes"):
            self.assertIn(key, result)
        self.assertTrue(result["ok"], result["notes"])
        self.assertTrue(out.is_file())
        self.assertLess(result["seconds"], limit + 30.0)
        after = drc.run(out, parity=False, refill=True, work_dir=out_dir / "judge")
        self.assertTrue(regress.compare_opens(self.before, after)["ok"], "a net has more open connections")
        self.assertTrue(regress.compare_errors(self.before, after)["ok"], after["errors_by_type"])
        self.assertLess(after["unconnected"], self.before["unconnected"], "nothing was routed")
        self.assertTrue(result["routed_nets"])
        self.assertTrue((out_dir / "backend.log").is_file())
        return result, after

    def test_freerouting(self):
        self.route("freerouting")

    def test_fastroute(self):
        self.route("fastroute")

    def test_kicadroutingtools(self):
        self.route("kicadroutingtools")

    def test_trouting(self):
        self.route("trouting")


class WrittenDown(unittest.TestCase):
    """The owner's rule of 2026-12-02 09:13: every KiCad, kicad-cli or router process a chat starts is written into
    its pids.txt when it starts. `_common.run_program` starts every router; with PCBX_PIDS_FILE set it writes one
    line through pcbx.kicad.note_pid - the time, the id of the program, the id of this process, the program's
    name, its command line - and without the variable nothing."""

    def test_run_program_writes_down_the_program_it_starts(self):
        work = TMP / f"pids_{uuid.uuid4().hex[:8]}"
        work.mkdir(parents=True)
        pids = work / "pids.txt"
        command = [sys.executable, "-c", "print('a router would run here')"]
        had = os.environ.pop("PCBX_PIDS_FILE", None)
        try:
            outcome = _common.run_program(command, work, dict(os.environ), work / "first.out.txt", 60)
            self.assertEqual((outcome["started"], outcome["exit_code"]), (True, 0))
            self.assertFalse(pids.exists(), "no variable, no line")
            os.environ["PCBX_PIDS_FILE"] = str(pids)
            outcome = _common.run_program(command, work, dict(os.environ), work / "second.out.txt", 60)
            self.assertEqual((outcome["started"], outcome["exit_code"]), (True, 0))
            lines = [line.split("\t") for line in pids.read_text(encoding="utf-8").splitlines()]
            self.assertEqual(len(lines), 1)
            stamp, program_id, starter_id, what, text = lines[0]
            self.assertGreater(int(program_id), 0)
            self.assertNotEqual(int(program_id), os.getpid())
            self.assertEqual(int(starter_id), os.getpid())
            self.assertEqual(what, Path(sys.executable).name)
            self.assertIn("a router would run here", text)
            self.assertRegex(stamp, r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d$")
        finally:
            if had is None:
                os.environ.pop("PCBX_PIDS_FILE", None)
            else:
                os.environ["PCBX_PIDS_FILE"] = had
            shutil.rmtree(work, ignore_errors=True)


class AtItsLimit(unittest.TestCase):
    """The owner's rule of 2026-12-02 09:13 (D-209): a chat ends only what it started. `_common.run_program` puts
    every router into a Windows job of its own and ends it at its time limit THROUGH THAT JOB - the kernel's own
    list of what the router started. No process is looked up by a parent id (Windows uses id numbers again: an older
    process of somebody else could be taken for a child), and no other program is run to end anything. The tests
    look up no process either: what was started writes a beat into a file and stops by itself after 30 s."""

    def setUp(self):
        self.work = TMP / f"limit_{uuid.uuid4().hex[:8]}"
        self.work.mkdir(parents=True)
        self.beating = self.work / "beats.py"
        self.beating.write_text("import sys, time\n"
                                "end = time.time() + 30.0\n"
                                "while time.time() < end:\n"
                                "    with open(sys.argv[1], 'a') as handle:\n"
                                "        handle.write('.')\n"
                                "    time.sleep(0.1)\n", encoding="utf-8")

    def tearDown(self):
        shutil.rmtree(self.work, ignore_errors=True)

    def still(self, beat: Path) -> bool:
        """Has the beat stopped? (half a second for what was ended to be gone, then one and a half of watching)"""
        time.sleep(0.5)
        size = beat.stat().st_size
        time.sleep(1.5)
        return beat.stat().st_size == size

    @unittest.skipUnless(os.name == "nt", "the owner's PC is Windows: jobs are its own")
    def test_at_the_limit_a_grandchild_whose_parent_is_gone_ends_too(self):
        """The program starts a middle process and waits; the middle starts the grandchild and ends itself at once.
        The grandchild's parent id now names a process that is gone - a walk over parent ids from the program does
        not reach it. The job does: at the limit the beat stops."""
        middle, program, beat = self.work / "middle.py", self.work / "program.py", self.work / "beat.txt"
        middle.write_text("import subprocess, sys\n"
                          "subprocess.Popen([sys.executable, sys.argv[1], sys.argv[2]])\n", encoding="utf-8")
        program.write_text("import subprocess, sys, time\n"
                           "subprocess.run([sys.executable, sys.argv[1], sys.argv[2], sys.argv[3]])\n"
                           "time.sleep(60.0)\n", encoding="utf-8")
        started = time.time()
        outcome = _common.run_program([sys.executable, str(program), str(middle), str(self.beating), str(beat)],
                                      self.work, dict(os.environ), self.work / "out.txt", 6.0)
        self.assertTrue(outcome["timed_out"])
        self.assertLess(time.time() - started, 25.0)
        self.assertTrue(beat.is_file() and beat.stat().st_size > 0, "the grandchild beat while the program ran")
        self.assertTrue(self.still(beat), "the grandchild goes on beating after the limit")

    def test_the_module_runs_no_program_but_the_router(self):
        """One Popen - the router - and no other program: nothing is run to end a process, and the router is not
        looked up by its id (`subprocess.run` was how a tree was ended before D-209)."""
        source = inspect.getsource(_common)
        self.assertEqual(source.count("subprocess.Popen("), 1)
        self.assertNotIn("subprocess.run(", source)
        self.assertNotIn("(process.pid)", source, "nothing is called with the router's id alone")

    @unittest.skipUnless(os.name == "nt", "the owner's PC is Windows: jobs are its own")
    def test_without_a_job_the_program_alone_is_ended_and_its_output_says_so(self):
        program = self.work / "sleeps.py"
        program.write_text("import time\ntime.sleep(3.0)\n", encoding="utf-8")
        real = _common.job_for
        _common.job_for = lambda process: None
        try:
            started = time.time()
            outcome = _common.run_program([sys.executable, str(program)], self.work, dict(os.environ),
                                          self.work / "out.txt", 1.0)
        finally:
            _common.job_for = real
        self.assertTrue(outcome["timed_out"])
        self.assertLess(time.time() - started, 15.0)
        self.assertIn("no job object could be made", (self.work / "out.txt").read_text(encoding="utf-8"))
        time.sleep(2.5)            # the interpreter behind the venv's python.exe was not looked for: it ends by itself


if __name__ == "__main__":
    unittest.main()
