"""pcbx.ui.api_push: 'Put the new tracks into the open board' from the page - what a push of a run would create, read
from its folder alone, and the push as the run window starts it (here only as a dry run: a real push writes into the
board open in KiCad) (order no. 49, task A-809)."""
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from pcbx.ui import api_push
from pcbx.tests.test_ui_facts import FIXTURES, KICAD

ROOT = Path(__file__).resolve().parents[2]


class Refusals(unittest.TestCase):
    def setUp(self):
        self.folder = Path(tempfile.mkdtemp(prefix="pcbx_ui_push_"))
        self.board = self.folder / "b.kicad_pcb"
        self.board.write_text("(kicad_pcb)", encoding="utf-8")
        (self.folder / "pcbx_out" / "check_1").mkdir(parents=True)

    def tearDown(self):
        shutil.rmtree(self.folder, ignore_errors=True)

    def test_no_such_run_and_a_run_without_a_result(self):
        for name in ("", "..\\x", "../x", "nothing"):
            with self.assertRaises(api_push.PushError):
                api_push.get(self.board, {"name": [name]})
        said = api_push.get(self.board, {"name": ["check_1"]})
        self.assertFalse(said["can"])
        self.assertIn("no run.json", said["why"])

    def test_the_exit_codes_are_said_as_the_run_window_says_them(self):
        meanings = api_push.meanings()
        self.assertIn("busy", meanings[5])
        self.assertIn("Undo", meanings[0])


@unittest.skipUnless(KICAD, "a route run needs KiCad")
class RouteRun(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = Path(tempfile.mkdtemp(prefix="pcbx_ui_push_run_"))
        shutil.copytree(FIXTURES / "src", cls.folder / "src")
        cls.board = cls.folder / "src" / "test1.kicad_pcb"
        out = cls.board.parent / "pcbx_out" / "route_1"
        subprocess.run([sys.executable, "-m", "pcbx", "route", str(cls.board), "--out", str(out), "--time-limit", "120"],
                       cwd=str(ROOT), capture_output=True, timeout=600,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.folder, ignore_errors=True)

    def test_what_a_push_creates_a_dry_run_and_a_board_saved_since(self):
        said = api_push.get(self.board, {"name": ["route_1"]})
        self.assertTrue(said["can"], said["why"])
        self.assertGreater(said["tracks"], 0)
        self.assertTrue(said["label"].startswith(f"Put {said['tracks']} tracks"))
        done = api_push.post(self.board, {"name": "route_1", "dry_run": True})
        self.assertEqual((done["exit_code"], done["level"], done["pushed"]), (0, "ok", False))
        self.assertIn("would be created", done["said"])
        with open(self.board, "a", encoding="utf-8") as handle:          # the board is saved again after the run
            handle.write("\n")
        said = api_push.get(self.board, {"name": ["route_1"]})
        self.assertFalse(said["can"])
        self.assertIn("saved again", said["why"])


if __name__ == "__main__":
    unittest.main()
