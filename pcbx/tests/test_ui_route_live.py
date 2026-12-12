"""B-807: the router's live picture - pcbx.route.run._Clock.keep_live writes the board the stage works on into
<out>/work/pcbx_out/route_live/ about once a minute (when the router asks the clock), at each stage's end, and from
a watch thread where the router asks nothing for long; pcbx.ui.draw.live_board takes that file.

    .venv\\Scripts\\python.exe -m unittest pcbx.tests.test_ui_route_live
"""
import shutil
import tempfile
import time
import types
import unittest
from pathlib import Path

from pcbx.board import Board
from pcbx.route import run as route_run
from pcbx.ui import draw

ES2 = Path(__file__).resolve().parents[2]
RUN = ES2 / "work" / "COORDINATOR" / "test1" / "runs" / "full_place_1"
FULL = ES2 / "work" / "COORDINATOR" / "test1" / "full" / "test1.kicad_pcb"


def _fake_run():
    return types.SimpleNamespace(options={}, time_left=lambda: None, log=lambda text: None)


@unittest.skipUnless((RUN / "test1.kicad_pcb").is_file() and FULL.is_file(), "no test boards")
class LiveSnapshot(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.folder = Path(self.tmp.name) / "work" / "pcbx_out" / route_run.LIVE_FOLDER
        self.folder.mkdir(parents=True)
        self.path = self.folder / "test1.kicad_pcb"
        self.saved = (route_run.LIVE_EVERY_S, route_run.LIVE_WATCH_S)

    def tearDown(self):
        route_run.LIVE_EVERY_S, route_run.LIVE_WATCH_S = self.saved
        self.tmp.cleanup()

    def test_written_once_a_minute_at_the_stage_end_and_of_the_board_in_hand(self):
        first, second = Board.load(FULL), Board.load(RUN / "test1.kicad_pcb")
        holder = [first]
        clock = route_run._Clock(_fake_run())
        clock.keep_live(self.path, lambda: holder[0])
        self.assertEqual(self.path.read_bytes(), first.dumps().encode("utf-8"))      # at once
        clock.left()
        self.assertEqual(clock.live["count"], 1)                                      # not again within the minute
        holder[0] = second                                                            # the stage took another board
        clock.live["at"] -= route_run.LIVE_EVERY_S
        clock.left()
        self.assertEqual(clock.live["count"], 2)
        self.assertEqual(self.path.read_bytes(), second.dumps().encode("utf-8"))
        clock.snapshot(force=True)                                                    # the end of a stage
        self.assertEqual(clock.live["count"], 3)
        self.assertFalse(list(self.folder.glob("*.part")))
        clock.end_live()
        self.assertTrue(clock.live["stop"].is_set())
        clock.live["at"] = 0.0
        clock.left()
        self.assertEqual(clock.live["count"], 4)                                      # the last one, then none
        summary = clock.live_summary()
        self.assertEqual(summary["written"], 4)
        self.assertLess(summary["seconds"], 5.0)

    def test_the_watch_writes_where_the_router_asks_nothing(self):
        route_run.LIVE_EVERY_S, route_run.LIVE_WATCH_S = 0.1, 0.05
        clock = route_run._Clock(_fake_run())
        clock.keep_live(self.path, lambda: Board.load(FULL))
        time.sleep(0.6)                                                               # no clock.left() at all
        clock.end_live()
        self.assertGreaterEqual(clock.live["by_watch"], 1)

    def test_a_failing_snapshot_is_let_go(self):
        clock = route_run._Clock(_fake_run())

        def broken():
            raise RuntimeError("half a board")

        clock.keep_live(self.path, broken)
        self.assertEqual(clock.live["failed"], 1)
        self.assertGreaterEqual(clock.left(), 1e8)                                    # the run goes on
        clock.end_live()


@unittest.skipUnless((RUN / "test1.kicad_pcb").is_file(), "no test run folder")
class LiveBoardPicksTheRoutersPicture(unittest.TestCase):
    def test_route_live_before_other_scratch_boards(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "route_x" / "work" / "pcbx_out"
            for part in ("filled", route_run.LIVE_FOLDER):
                (out / part).mkdir(parents=True)
            shutil.copyfile(RUN / "test1.kicad_pcb", out / route_run.LIVE_FOLDER / "test1.kicad_pcb")
            time.sleep(0.05)
            shutil.copyfile(FULL, out / "filled" / "test1.kicad_pcb")               # newer, but the input refilled
            self.assertEqual(draw.live_board(Path(tmp) / "route_x").parent.name, route_run.LIVE_FOLDER)


if __name__ == "__main__":
    unittest.main()
