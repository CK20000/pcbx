"""Tests of pcbx.ui.api_order - "Make order files" from a run's result (B-822, round UI-2).

    .venv\\Scripts\\python.exe -m unittest pcbx.tests.test_ui_order
"""
import shutil
import tempfile
import time
import unittest
import zipfile
from pathlib import Path

from pcbx.ui import api_order

ES2 = Path(__file__).resolve().parents[2]
RUN = ES2 / "work" / "COORDINATOR" / "test1" / "runs" / "full_place_1"


def _kicad_cli() -> bool:
    try:
        from pcbx import kicad
        kicad.find()
        return True
    except Exception:
        return False


HAVE_RUN = (RUN / "test1.kicad_pcb").is_file()
HAVE_CLI = _kicad_cli()


def _copy_run(tmp: Path) -> Path:
    """A board folder of its own with one run (the run's files, not its work folder)."""
    run = tmp / "pcbx_out" / "all_20261212_120000"
    run.mkdir(parents=True)
    for path in RUN.iterdir():
        if path.is_file():
            shutil.copy2(path, run / path.name)
    return run


class Refusals(unittest.TestCase):
    def test_plain_sentences_without_a_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            board = Path(tmp) / "board.kicad_pcb"
            with self.assertRaises(api_order.OrderError) as said:
                api_order.get(board, {"run": [""]})
            self.assertIn("Choose a run", str(said.exception))
            with self.assertRaises(api_order.OrderError) as said:
                api_order.post(board, {"run": "all_19990101_000000"})
            self.assertIn("not there any more", str(said.exception))
            with self.assertRaises(api_order.OrderError):
                api_order.get(board, {"run": ["..\\x"]})
            self.assertTrue(issubclass(api_order.OrderError, ValueError))         # the server says it with 400


@unittest.skipUnless(HAVE_RUN and HAVE_CLI, "no test run or no kicad-cli")
class OrderFiles(unittest.TestCase):
    def test_every_file_a_fab_needs_in_one_zip(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = _copy_run(Path(tmp))
            board = Path(tmp) / "test1.kicad_pcb"
            self.assertEqual(api_order.get(board, {"run": [run.name]})["state"], "none")
            steps = []
            result = api_order.make(run, steps.append)
            self.assertEqual(steps, ["Gerbers", "drill files", "pick-and-place positions", "parts list (BOM)", "the zip"])
            self.assertEqual(result["state"], "done")
            kinds = [f["kind"] for f in result["files"]]
            self.assertGreaterEqual(kinds.count("Gerber"), 9)                 # 2 copper + mask, paste, silk, outline
            for kind in ("drill", "positions", "parts list", "zip"):
                self.assertIn(kind, kinds)
            archive = Path(result["zip"])
            self.assertEqual(archive.parent, run / "order")
            with zipfile.ZipFile(archive) as bundle:
                names = set(bundle.namelist())
            self.assertIn("gerbers/test1-F_Cu.gtl", names)
            self.assertIn("gerbers/test1-Edge_Cuts.gm1", names)
            self.assertIn("test1-bom.csv", names)
            self.assertIn("test1-positions.csv", names)
            self.assertTrue(any(n.endswith("-PTH.drl") for n in names))
            self.assertIn(result["level"], ("ready", "check", "not_ready"))
            self.assertEqual(result["level"] == "ready", not result["warnings"])
            self.assertTrue(result["title"] and "kicad-cli" not in result["title"])
            self.assertTrue(any("exit code 0" in d for d in result["details"]))     # codes only in the Details
            for words in result["warnings"]:
                self.assertNotRegex(words, r"exit code|\.csv|[A-Z]+\d+_[a-z]+")
            # a part over the edge and a part the parts list names but the board lacks: not ready, in words
            from pcbx.board import Board
            loaded = Board.load(run / "test1.kicad_pcb")
            loaded.move_footprint("C1", x=113.0)
            loaded.save(Path(tmp) / "moved.kicad_pcb")
            shutil.move(str(Path(tmp) / "moved.kicad_pcb"), str(run / "test1.kicad_pcb"))
            again = api_order.make(run)
            self.assertEqual(again["level"], "not_ready")
            self.assertTrue(any(w.startswith("C1 sticks out") for w in again["warnings"]))

    def test_the_job_runs_hidden_and_the_page_reads_it(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = _copy_run(Path(tmp))
            board = Path(tmp) / "test1.kicad_pcb"
            first = api_order.post(board, {"run": run.name})
            self.assertEqual(first["state"], "working")
            self.assertIn("Making the order files", first["title"])
            deadline = time.time() + 180
            state = first
            while state["state"] == "working" and time.time() < deadline:
                time.sleep(1.0)
                state = api_order.get(board, {"run": [run.name]})
            self.assertEqual(state["state"], "done", state)
            self.assertTrue(Path(state["zip"]).is_file())
            self.assertNotIn("runner_pid", state)
            stopped = api_order.post(board, {"run": run.name, "do": "stop"})       # nothing running: just the state
            self.assertEqual(stopped["state"], "done")


if __name__ == "__main__":
    unittest.main()
