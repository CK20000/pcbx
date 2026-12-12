"""pcbx.ui.estimate: the time limit of a run with its reason - the plugin's own calculation over the benchmark's
measured rows, on the board as pcbx.board counts it (no pcbnew; order no. 49, task A-803) - and since round UI-2
(A-822) the REAL runs first: this board's own earlier runs, then the 25 runs of the UI review (estimate_rows.json)."""
import json
import shutil
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from pcbx.ui import estimate
from pcbx.tests.test_ui_facts import FIXTURES

BOARD = FIXTURES / "full" / "test1.kicad_pcb"


def stand_in(connections: int, parts: int, layers: int = 4):
    """A board of `parts` footprints whose pads make `connections` connections: one net through all of them."""
    pads = [SimpleNamespace(net="N1") for _ in range(connections + 1)]
    footprints = [SimpleNamespace(pads=pads if index == 0 else []) for index in range(parts)]
    return SimpleNamespace(footprints=footprints, copper_layers=["L"] * layers)


class Estimate(unittest.TestCase):
    def test_the_board_is_counted_as_the_plugin_counts_it(self):
        from pcbx.board import Board
        self.assertEqual(estimate.size_of(Board.load(BOARD)), {"connections": 21, "parts": 11, "layers": 2})

    def test_route_of_the_owners_board(self):
        found = estimate.estimate(BOARD, "route")
        json.dumps(found)
        self.assertEqual((found["time_limit_s"], found["label"], found["index"]), (300, "5 minutes", 0))
        self.assertEqual(sorted(found["rows"]), ["ecc83_tube_amp.route", "pw_test2.route"])
        self.assertAlmostEqual(found["expected_s"], (17.0 + 50.8) / 2.0)
        self.assertIn("21 connections, 11 parts, 2 copper layers", found["why"])
        self.assertEqual([entry["seconds"] for entry in found["limits"]], [300, 1200, 3600, None])

    def test_place_of_the_tube_preamp_gets_the_limit_its_real_runs_finished_in(self):
        # the review: the preselected 5 minutes cut 6 of 12 runs of this size before routing; with 20 they finished
        found = estimate.estimate(BOARD, "place")
        json.dumps(found)
        self.assertEqual((found["time_limit_s"], found["label"]), (1200, "20 minutes"))
        self.assertEqual(found["basis"], "page")
        self.assertIn("ran out of time with a limit of 5 minutes", found["why"])
        self.assertIn("the run ends as soon as it is done", found["why"])
        self.assertEqual(found["about"], "up to 5 minutes")
        self.assertLessEqual(found["expected_s"], 330)
        self.assertTrue(all("limit" in line for line in found["details"]))
        self.assertNotIn("benchmark", found["why"])

    def test_check_and_rules_take_no_limit(self):
        for command in ("check", "rules"):
            found = estimate.estimate(BOARD, command)
            self.assertIsNone(found["time_limit_s"])
            self.assertIn("no time limit", found["why"])
        with self.assertRaises(ValueError):
            estimate.estimate(BOARD, "everything")

    def test_a_large_board_gets_an_hour_and_a_larger_one_no_limit(self):
        found = estimate.estimate(None, "route", board=stand_in(1200, 300))
        self.assertEqual((found["time_limit_s"], found["label"]), (3600, "1 hour"))
        self.assertIsNotNone(found["expected_s"])
        found = estimate.estimate(None, "route", board=stand_in(5000, 900))
        self.assertIsNone(found["time_limit_s"])
        self.assertEqual(found["label"], "no limit")
        self.assertIn("larger than every benchmark board", found["details"][0])

    def test_a_big_board_whose_runs_never_finished_says_so(self):
        found = estimate.estimate(None, "all", board=stand_in(500, 210, layers=8))
        self.assertEqual(found["label"], "1 hour")                  # P17 and P19 ran out of 20 minutes
        self.assertIsNone(found["expected_s"])
        self.assertEqual(found["about"], "")
        self.assertIn("No run of this size has finished yet", found["why"])

    def test_a_size_without_real_runs_is_never_below_the_floor(self):
        found = estimate.estimate(None, "all", board=stand_in(70, 40))
        self.assertEqual(found["basis"], "benchmark")
        self.assertGreaterEqual(found["need_s"], estimate.floor_s({"connections": 70}))
        self.assertEqual(found["label"], "20 minutes")


class RealRuns(unittest.TestCase):
    """A run's run.json read as a row: finished, cut by time, or nothing to say (stopped by the user)."""

    def run_json(self, **more):
        run = {"command": "all", "seconds": 240.0, "options": {"time_limit": 300.0}, "connections_total": 21,
               "connections_open": 0, "exit_code": 0, "placement": {"placed": 11, "to_place": 11}}
        run.update(more)
        return run

    def test_rows_of_runs(self):
        row = estimate.row_of_run(self.run_json(), {"connections": 21, "parts": 11, "layers": 2})
        self.assertEqual((row["finished"], row["cut"], row["command"]), (True, False, "all"))
        row = estimate.row_of_run(self.run_json(connections_open=21, returned_accepted_placement={"last_stage": "not started"}))
        self.assertEqual((row["finished"], row["cut"]), (False, True))
        row = estimate.row_of_run(self.run_json(placement={"placed": 11, "to_place": 11, "placed_in_a_hurry": ["U1"]}))
        self.assertEqual((row["finished"], row["cut"]), (True, True))           # done, but hurried: the limit was short
        self.assertTrue(estimate.row_of_run(self.run_json(connections_open=3, seconds=200.0))["cut"])
        self.assertFalse(estimate.row_of_run(self.run_json(connections_open=3, seconds=60.0))["cut"])
        self.assertTrue(estimate.row_of_run(self.run_json(), stopped="stopped at the time limit")["cut"])
        self.assertIsNone(estimate.row_of_run(self.run_json(), stopped="stopped by you"))
        self.assertIsNone(estimate.row_of_run(self.run_json(command="check")))
        self.assertEqual(estimate.row_of_run(self.run_json(command="place"))["command"], "all")

    def test_the_review_rows_are_there(self):
        rows = estimate.page_rows()
        self.assertEqual(len(rows), 25)
        self.assertEqual(sum(1 for row in rows if row["finished"]), 13)
        self.assertTrue(all({"connections", "parts", "limit_s", "seconds", "finished", "cut"} <= set(row) for row in rows))

    def test_the_boards_own_runs_come_first(self):
        folder = Path(tempfile.mkdtemp(prefix="pcbx_ui_estimate_"))
        try:
            shutil.copytree(FIXTURES / "full", folder / "full")
            board = folder / "full" / "test1.kicad_pcb"
            runs = folder / "full" / "pcbx_out"
            for name, seconds, open_count, limit in (("all_1", 250.0, 21, 300.0), ("all_2", 210.0, 0, 1200.0)):
                (runs / name).mkdir(parents=True)
                (runs / name / "run.json").write_text(json.dumps(self.run_json(
                    seconds=seconds, connections_open=open_count, options={"time_limit": limit})), encoding="utf-8")
            own = estimate.own_rows(board)
            self.assertEqual(sorted(row["row"] for row in own), ["all_1", "all_2"])
            found = estimate.estimate(board, "all")
            self.assertEqual(found["basis"], "own")
            self.assertEqual(found["label"], "20 minutes")
            self.assertIn("earlier runs of this board", found["why"])
            (runs / "all_3").mkdir()
            (runs / "all_3" / "run.json").write_text(json.dumps(self.run_json(
                seconds=1250.0, connections_open=5, options={"time_limit": 1200.0})), encoding="utf-8")
            self.assertEqual(estimate.estimate(board, "all")["label"], "1 hour")     # 20 minutes cut it too
        finally:
            shutil.rmtree(folder, ignore_errors=True)

    def test_about_says_whole_minutes(self):
        self.assertEqual(estimate.about(30.0), "under a minute")
        self.assertEqual(estimate.about(200.0), "about 3 minutes")
        self.assertEqual(estimate.about(None, 120.0, 300.0), "about 2 to 5 minutes")
        self.assertEqual(estimate.about(None, 20.0, 300.0), "up to 5 minutes")
        self.assertEqual(estimate.about(None), "")


if __name__ == "__main__":
    unittest.main()
