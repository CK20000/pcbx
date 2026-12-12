"""
C-607 (FIX-2, one more memory path) - the second router, Trouting, gets the workers pcbx asks for.

The tool cuts `--jobs` to what fits in 70 % of the RAM that is free when it starts (its cli.fit_jobs ->
parallel.fit_jobs): in v1's floor multichannel_mixer.route ran '2 at a time instead of 3: each needs about 984 MB and
4002 MB of memory is free' and the tool wrote no board inside its limit. v2 has no memory rule: with the switch
V2-TROUTING-WORKERS pcbx starts the tool's own `main` with its memory question answered 'cannot be told'.

  * THE TOOL BY ITSELF: told that 1 GB is free, its fit_jobs gives 1 worker for 3 asked and says so;
  * AS pcbx STARTS IT (the very words of the start, in a process of their own, with the path the backend gives the
    tool): the same question gives the 3 that were asked for, and nothing is logged;
  * THE START IS THE TOOL'S OWN MAIN with the tool's own arguments: `--help` reads the same both ways;
  * THE COMMAND of the backend: off `-m trouting.cli` as v1.0.0, on `-c START_AS_ASKED`; the tool's arguments, its
    `--jobs` and its environment are the same either way; the backend's log says which way it went;
  * NOTHING OF THE TOOL IS EDITED: parallel.py and cli.py are the files pcbx/ext/MANIFEST.json pins;
  * (slow, PCBX_QUICK=1 leaves it out) THE REAL TOOL started that way routes the smallest benchmark row through the
    backend's gate - its pool of workers runs -, the process that was started is the `-c` one, and its output
    names no worker cut.

With KiCad for the command and the real run (the backend judges the board before it starts the tool).
"""
import contextlib
import hashlib
import json
import os
import shutil
import subprocess
import sys
import unittest
import uuid
from pathlib import Path
from unittest import mock

import yaml

from pcbx import improve, kicad
from pcbx.route.backends import _common, trouting

ROOT = Path(__file__).resolve().parents[2]
TMP = ROOT / "tmp" / "builder" / f"test_trouting_workers_{uuid.uuid4().hex[:8]}"
ROW = ROOT / "bench" / "boards" / "synth_led_2layer" / "route"
STEM = "synth_led_2layer"
QUICK = os.environ.get("PCBX_QUICK") == "1"
SWITCH = "V2-TROUTING-WORKERS"
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
# a board of 2000 x 2000 cells on 2 layers: the tool reckons 50 bytes a cell and layer, twice for a spawned worker,
# and 50 MB on top - about 0.8 GB apiece, the size of the floor's case
PROBE = ("import types; cli._BOARD = types.SimpleNamespace(W=2000, H=2000, L=2); said = []; "
         "print(cli.fit_jobs(3, 12, said.append)); print(len(said)); print(said[0].strip() if said else '-')")
ONE_GB_IS_FREE = "from trouting import cli, parallel; parallel.free_memory = lambda: 1 << 30"


def setUpModule():
    TMP.mkdir(parents=True, exist_ok=True)


def tearDownModule():
    shutil.rmtree(TMP, ignore_errors=True)


@contextlib.contextmanager
def switched(on: bool):
    """The switch on (tried) or off (neither kept nor tried), whatever this tree has kept."""
    kept = [name for name in improve.active()["kept"] if name != SWITCH]
    scratch = TMP / f"improvements_{uuid.uuid4().hex[:6]}.yaml"
    scratch.write_text(yaml.safe_dump({"kept": kept, "reverted": [], "overrides": {}}), encoding="utf-8")
    tried = [name for name in improve.trying() if name != SWITCH] + ([SWITCH] if on else [])
    with mock.patch.dict(os.environ, {"PCBX_IMPROVEMENTS_FILE": str(scratch), "PCBX_TRY": ",".join(tried)}):
        yield


def python(*words, timeout=120):
    """`python <words>` with the path the backend gives the tool -> (exit code, stdout, stderr). Nothing is written
    into pcbx/ext: the byte code goes to this test's scratch."""
    work = TMP / f"tool_{uuid.uuid4().hex[:6]}"
    work.mkdir(parents=True)
    environment = dict(os.environ, PYTHONPATH=str(trouting.FOLDER), PYTHONPYCACHEPREFIX=str(work / "pycache"),
                       PYTHONIOENCODING="utf-8")
    done = subprocess.run([sys.executable, *words], cwd=str(work), env=environment, stdin=subprocess.DEVNULL,
                          capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout,
                          creationflags=NO_WINDOW)
    return done.returncode, done.stdout, done.stderr


class TheToolsOwnQuestion(unittest.TestCase):
    def test_by_itself_the_tool_cuts_its_workers_to_the_free_memory(self):
        code, out, err = python("-c", ONE_GB_IS_FREE + "; " + PROBE)
        self.assertEqual(code, 0, err)
        workers, lines, said = out.splitlines()
        self.assertEqual((workers, lines), ("1", "1"))
        self.assertRegex(said, r"^1 at a time instead of 3: each needs about \d+ MB and 1024 MB of memory is free$")

    def test_started_as_pcbx_starts_it_the_workers_are_the_ones_asked_for(self):
        self.assertTrue(trouting.START_AS_ASKED.startswith("import sys; " + trouting.MEMORY_CANNOT_BE_TOLD + "; "))
        self.assertTrue(trouting.START_AS_ASKED.endswith("sys.exit(cli.main(sys.argv[1:]))"))
        code, out, err = python("-c", trouting.MEMORY_CANNOT_BE_TOLD + "; " + PROBE)
        self.assertEqual(code, 0, err)
        self.assertEqual(out.splitlines(), ["3", "0", "-"], "3 asked, 3 given, and no line about memory")
        code, out, err = python("-c", trouting.MEMORY_CANNOT_BE_TOLD + "; " + PROBE.replace("fit_jobs(3, 12", "fit_jobs(3, 2"))
        self.assertEqual((code, out.splitlines()), (0, ["2", "0", "-"]), "never more workers than set-ups: the tool's own rule stays")

    def test_the_start_is_the_tools_own_main_with_the_tools_own_arguments(self):
        as_v1 = python("-u", *trouting.start_words(False), "--help")
        as_asked = python("-u", *trouting.start_words(True), "--help")
        self.assertEqual(as_v1[0], 0, as_v1[2])
        self.assertEqual(as_asked[0], 0, as_asked[2])
        self.assertIn("--jobs", as_v1[1])
        self.assertIn("--max-minutes", as_v1[1])
        self.assertEqual(as_asked[1], as_v1[1], "the same usage text: the same parser reads the same arguments")

    def test_nothing_of_the_tool_is_edited(self):
        pinned = json.loads((ROOT / "pcbx" / "ext" / "MANIFEST.json").read_text(encoding="utf-8"))["files"]
        for name in ("parallel.py", "cli.py", "job.py", "__init__.py"):
            path = trouting.PACKAGE / name
            entry = pinned[f"trouting/trouting/{name}"]
            self.assertEqual((hashlib.sha256(path.read_bytes()).hexdigest(), path.stat().st_size), (entry["sha256"], entry["size"]), name)
        self.assertIn("def free_memory():", (trouting.PACKAGE / "parallel.py").read_text(encoding="utf-8"))
        self.assertIn("0.7 * free // each", (trouting.PACKAGE / "parallel.py").read_text(encoding="utf-8"))


class TheSwitch(unittest.TestCase):
    def test_off_it_is_v1s_start_and_on_the_answered_one(self):
        self.assertEqual(trouting.start_words(False), ["-m", "trouting.cli"])
        self.assertEqual(trouting.start_words(True), ["-c", trouting.START_AS_ASKED])
        with switched(False):
            self.assertFalse(trouting.workers_as_asked())
        with switched(True):
            self.assertTrue(trouting.workers_as_asked())
        self.assertIn(SWITCH, improve.used(), "the run names the switch it asked")
        self.assertEqual(trouting.SWITCH_WORKERS, SWITCH)


class TheBackendsCommand(unittest.TestCase):
    """The backend up to the moment it starts the tool, on the smallest benchmark row; the tool itself is a stand-in
    that only writes down how it was called."""

    @classmethod
    def setUpClass(cls):
        try:
            kicad.find()
        except kicad.KiCadError as error:
            raise unittest.SkipTest(f"no KiCad here: {error}")
        ok, why = trouting.available()
        if not ok:
            raise unittest.SkipTest(f"trouting is not available here: {why}")
        cls.work = TMP / f"command_{uuid.uuid4().hex[:6]}"
        cls.row = cls.work / "row"
        shutil.copytree(ROW, cls.row)
        cls.board = cls.row / f"{STEM}.kicad_pcb"

    def called(self, name: str, on: bool, rules=None) -> dict:
        seen = {}

        def stand_in(command, work, environment, output, limit):
            seen.update(command=[str(word) for word in command], environment=dict(environment))
            Path(output).write_text("a stand-in: the tool is not started\n", encoding="utf-8")
            return {"started": False, "exit_code": None, "seconds": 0.0, "timed_out": False}

        out_dir = self.work / name
        out_dir.mkdir()
        kicad.copy_project_context(self.row, out_dir, STEM, with_schematic=False)
        with switched(on), mock.patch.object(_common, "run_program", stand_in):       # a limit with room: the first
            seen["result"] = trouting.run(self.board, out_dir / f"{STEM}.kicad_pcb", None, [], rules, None, 900.0,
                                          out_dir / "backend.log")                  # call starts KiCad for the judge
        self.assertIn("command", seen, seen["result"]["notes"])
        seen["log"] = (out_dir / "backend.log").read_text(encoding="utf-8", errors="replace")
        return seen

    def test_the_command_off_and_on(self):
        off, on = self.called("off", False), self.called("on", True)
        self.assertEqual(off["command"][:4], [sys.executable, "-u", "-m", "trouting.cli"])               # as v1.0.0
        self.assertEqual(on["command"][:4], [sys.executable, "-u", "-c", trouting.START_AS_ASKED])
        for seen in (off, on):
            words = seen["command"][4:]
            self.assertEqual([word for word in words if word.startswith("-")],
                             ["-o", "--keep-tracks", "--no-suggest", "--max-minutes", "--jobs"])
            self.assertEqual(words[words.index("--jobs") + 1], "3", "pcbx's own number of workers (DEFAULTS)")
            self.assertTrue(words[0].endswith(f"{STEM}.kicad_pcb"))
            self.assertEqual(seen["environment"]["PYTHONPATH"], str(trouting.FOLDER))
            self.assertFalse(seen["result"]["ok"])
            self.assertIn("the tool wrote no board", " ".join(seen["result"]["notes"]))
        self.assertIn(f"its workers are the 3 asked for, whatever memory is free ({SWITCH})", on["log"])
        self.assertNotIn("whatever memory is free", off["log"])

    def test_the_owners_number_of_workers_is_the_one_that_is_asked_for(self):
        seen = self.called("five", True, rules={"backend_options": {"trouting": {"jobs": 5}}})
        words = seen["command"][4:]
        self.assertEqual(words[words.index("--jobs") + 1], "5")
        self.assertIn("its workers are the 5 asked for", seen["log"])


@unittest.skipIf(QUICK, "runs the real router")
class TheRealTool(unittest.TestCase):
    def test_started_that_way_it_routes_the_smallest_row(self):
        try:
            kicad.find()
        except kicad.KiCadError as error:
            self.skipTest(f"no KiCad here: {error}")
        ok, why = trouting.available()
        if not ok:
            self.skipTest(f"trouting is not available here: {why}")
        work = TMP / f"real_{uuid.uuid4().hex[:6]}"
        row = work / "row"
        shutil.copytree(ROW, row)
        board = row / f"{STEM}.kicad_pcb"
        before = hashlib.sha256(board.read_bytes()).hexdigest()
        out_dir = work / "out"
        out_dir.mkdir()
        kicad.copy_project_context(row, out_dir, STEM, with_schematic=False)
        pids = work / "pids.txt"
        with switched(True), mock.patch.dict(os.environ, {"PCBX_PIDS_FILE": str(pids)}):
            result = trouting.run(board, out_dir / f"{STEM}.kicad_pcb", None, [], None, None, 150.0, out_dir / "backend.log")
        self.assertEqual(hashlib.sha256(board.read_bytes()).hexdigest(), before, "the input was written")
        self.assertTrue(result["ok"], result["notes"])
        self.assertTrue(result["routed_nets"], result["notes"])
        started = [line for line in pids.read_text(encoding="utf-8").splitlines() if "trouting" in line]
        self.assertTrue(any("parallel.free_memory = lambda: None" in line for line in started), started)
        self.assertFalse([line for line in started if "-m trouting.cli" in line], "the tool was started the answered way")
        said = (out_dir / "backend.trouting.out.txt").read_text(encoding="utf-8", errors="replace")
        self.assertIn("board read:", said)
        self.assertNotIn("at a time instead of", said)
        self.assertNotIn("memory is free", said)
        self.assertIn("setup via", said, "its pool of workers ran: every set-up reports")


if __name__ == "__main__":
    unittest.main()
