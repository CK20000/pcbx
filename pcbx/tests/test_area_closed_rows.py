"""
A ROW THAT ENDS ON A PAD A HARD RULE CLOSES ASKS FOR NO NUDGE ROUND AND NO GROWTH (task A-116, the coordinator's word
of 12-08 12:21; D-059): no room opens such a pad - a foreign pad with its anchor inside a crystal's keep-out
(HR-SI-06). Without KiCad and without a router:

  * pcbx.nudge.path.not_closed: the open connections a nudge is asked for are those that do not END on a closed pad;
    `route_rounds` hands only those to the nudge, says how many it left out, and asks the pads again after each round;
  * pcbx.area.grow.wanted: a failing row with the reason `closed_by_rule` asks nothing of the edge, whatever cut the
    router measured on its way - where every row is such a one nothing is asked at all, and `why` says it;
  * pcbx.area.prove.Proof: such a row's `tried` ends with the sentence that says so; the two modules name the reason
    by one word.
"""
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from shapely.geometry import Polygon

from pcbx.area import grow
from pcbx.area import prove as prove_module
from pcbx.nudge import path

SQUARE = Polygon([(0, 0), (10, 0), (10, 10), (0, 10)])
NO_PATH = "no path: the pads cannot be reached on the allowed layers"


def row(net, ends, reason="end_boxed_in", at=(9.8, 5.0), room=0.25, needed=0.45, hemmed=("area",)):
    """A failing row as pcbx.area.prove.Proof gives it."""
    return {"net": net, "ends": list(ends), "reason": reason, "said": NO_PATH,
            "cut": {"between": list(hemmed)[:2], "room_mm": room, "needed_mm": needed, "layer": "F.Cu", "at": list(at)},
            "hemmed_by": list(hemmed), "tried": []}


class TestTheNudgeIsNotAsked(unittest.TestCase):
    ROWS = [{"net": "/A", "ends": ["D1.2", "U1.18"]}, {"net": "/B", "ends": ["U1.3", "R4.1"]},
            {"net": "/A", "ends": ["D1.2", "exit:F.Cu@1,2"]}, {"net": "/C", "ends": ["R9.1", "J2.2"]}]

    def test_the_rows_that_end_on_a_closed_pad_are_left_out(self):
        self.assertEqual(path.not_closed(self.ROWS, ["D1.2", "J2.2"]), [self.ROWS[1]])
        self.assertEqual(path.not_closed(self.ROWS, ["D1.2"]), [self.ROWS[1], self.ROWS[3]])
        self.assertEqual(path.not_closed(self.ROWS, []), self.ROWS)                 # nothing is closed: every row
        self.assertEqual(path.not_closed(self.ROWS, None), self.ROWS)
        self.assertEqual(path.not_closed(self.ROWS, ["D1.1", "D12.2"]), self.ROWS)   # a pad is named whole, not by its start
        self.assertEqual(path.not_closed([], ["D1.2"]), [])

    def rounds(self, closed_now):
        """`route_rounds` with a router that leaves ROWS open and a nudge that moves nothing -> (the rows the nudge
        was asked for, what was said, how often the pads were asked)."""
        board = SimpleNamespace(seed_uuids=lambda seed: None)
        confined = SimpleNamespace(confined=lambda *args, **kwargs: {"open": list(self.ROWS), "exits": [], "totals": {}})
        model = SimpleNamespace(board=None, mark=lambda: 0, take_back=lambda mark: 0)
        said = []
        with mock.patch.object(path, "filled_copy", return_value="a file"), \
                mock.patch.object(path, "own_ids", return_value={"derived": 0, "left": 0}), \
                mock.patch.object(path.Board, "load", return_value=board), \
                mock.patch.object(path, "Rules", return_value=None), \
                mock.patch.object(path, "_nudges", return_value=[]) as nudges:
            rounds, stands, kept = path.route_rounds(
                SimpleNamespace(pro=None, dru=None), model, object(), {}, {}, {}, keep_in=SQUARE, layers=["F.Cu"],
                nets=None, exits=[], closed=[], work_dir=Path("nowhere"), time_limit_s=None, began=0.0,
                say=said.append, name="area x", confined_module=confined, closed_now=closed_now)
        self.assertEqual((len(rounds), stands, kept), (1, 1, board))
        self.assertEqual(rounds[0]["open"], len(self.ROWS))                         # the count is the router's, whole
        return nudges.call_args[0][2], said

    def test_route_rounds_hands_the_nudge_only_the_rows_a_room_could_open(self):
        asked_for = []

        def closed_now():
            asked_for.append(1)
            return ["D1.2", "J2.2"]

        rows, said = self.rounds(closed_now)
        self.assertEqual(rows, [self.ROWS[1]])
        self.assertEqual(len(asked_for), 1)                                          # asked after the round, once
        told = [line for line in said if "no nudge is asked" in line]
        self.assertEqual(len(told), 1)
        self.assertIn("3 open connections end on a pad that a hard rule closes", told[0])
        self.assertIn("no room opens such a pad", told[0])

    def test_without_closed_pads_the_rounds_are_as_they_were(self):
        for closed_now in (None, lambda: []):
            rows, said = self.rounds(closed_now)
            self.assertEqual(rows, self.ROWS)
            self.assertEqual([line for line in said if "no nudge is asked" in line], [])


class TestNoGrowthIsAsked(unittest.TestCase):
    def test_a_closed_row_asks_nothing_whatever_cut_it_names(self):
        at_the_edge = row("/A", ["D1.2", "exit:F.Cu@10,5"])
        self.assertEqual(len(grow.wanted([at_the_edge], SQUARE, 0.25)["sides"]), 1)   # as the router's row: a side moves
        closed = dict(at_the_edge, reason=grow.CLOSED_BY_RULE)
        asked = grow.wanted([closed], SQUARE, 0.25)
        self.assertEqual((asked["sides"], asked["around_mm"], asked["not_asked"]), ([], 0.0, []))
        self.assertIn("1 failing connection ends on a pad that a hard rule closes", asked["why"])
        self.assertIn("no room opens such a pad", asked["why"])
        # ... on the second rung too: every side by the largest lack is asked by the OTHER rows alone
        self.assertEqual(grow.wanted([closed], SQUARE, 0.25, every_side=True)["around_mm"], 0.0)

    def test_the_other_rows_ask_as_before_and_the_closed_ones_are_counted(self):
        open_row = row("/B", ["U1.3", "R4.1"], at=(5.0, 9.9), room=0.1, needed=0.45)
        closed = [row("/A", ["D1.2", "U1.18"], reason=grow.CLOSED_BY_RULE, room=0.0, needed=0.9),
                  row("/A", ["D1.2", "J2.2"], reason=grow.CLOSED_BY_RULE, at=(0.2, 5.0))]
        alone = grow.wanted([open_row], SQUARE, 0.25)
        both = grow.wanted([closed[0], open_row, closed[1]], SQUARE, 0.25)
        self.assertEqual((both["sides"], both["around_mm"]), (alone["sides"], alone["around_mm"]))
        self.assertEqual(len(both["sides"]), 1)
        self.assertTrue(both["why"].startswith(alone["why"]))
        self.assertIn("2 failing connections end on a pad that a hard rule closes", both["why"])
        self.assertIn("nothing is asked for them", both["why"])
        every = grow.wanted([closed[0], open_row], SQUARE, 0.25, every_side=True)
        self.assertEqual(every["around_mm"], grow.wanted([open_row], SQUARE, 0.25, every_side=True)["around_mm"])


class TestTheProofSaysIt(unittest.TestCase):
    def test_one_word_for_the_reason_in_both_modules(self):
        self.assertEqual(prove_module.CLOSED_BY_RULE, grow.CLOSED_BY_RULE)
        self.assertEqual(grow.CLOSED_BY_RULE, "closed_by_rule")
        self.assertIn("CLOSED_BY_RULE", grow.__all__)

    def test_the_rows_tried_ends_with_the_sentence(self):
        from pcbx.tests.test_area_crystal import TestWhatTheProofKeeps, area_of
        keeps = TestWhatTheProofKeeps
        nudge_said = keeps.OWN["said"] + ": R1 stands where it may not: no place within 1 mm is legal for it"
        refused = dict(keeps.NUDGE, ok=False, applied=False, moves=[], said=nudge_said,
                       refused=[{"what": "part", "id": "part:R1", "why": "no place within 1 mm is legal for it"}])
        rows = [{"net": "/SENSE", "ends": ["R1.1", "U1.4"], "reason": "end_boxed_in", "said": NO_PATH},
                {"net": "/SENSE", "ends": ["U1.4", "R9.1"], "reason": "ends_free_no_path", "said": NO_PATH}]
        found = {"pins": [], "unserved": [], "budget": {}, "edge_mm": 48.0,
                 "nets": {"/SENSE": {"kind": "internal", "inside": ["R1.1", "U1.4"], "outside": [], "away": 0}}}
        rounds = [{"number": 1, "seconds": 0.0, "nudges": [], "open": 2, "exits_missed": 0,
                   "result": {"open": rows, "exits": [], "totals": {}}}]
        proof = prove_module.Proof(area_of(["R1", "Y1"]), None, None, found, rounds, 1, 0.0, [], [],
                                   closed_by_rule=[keeps.OWN], before=[refused])
        by_ends = {tuple(entry["ends"]): entry for entry in proof.failing}
        self.assertEqual(by_ends[("R1.1", "U1.4")]["tried"], [nudge_said, prove_module.NO_ROOM_OPENS_IT])
        self.assertEqual(by_ends[("U1.4", "R9.1")]["tried"], [nudge_said])           # its net's nudge, no more
        self.assertIn("no nudge and no growth is asked for it", prove_module.NO_ROOM_OPENS_IT)
        # ... and what the proof hands to the growth asks nothing for the closed row
        asked = grow.wanted(proof.failing, SQUARE, 0.25)
        self.assertIn("1 failing connection ends on a pad that a hard rule closes", asked["why"])


if __name__ == "__main__":
    unittest.main()
