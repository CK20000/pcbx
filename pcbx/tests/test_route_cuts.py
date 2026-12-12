"""
pcbx.route.recovery.cuts - THE CUT OF AN OPEN ROW OF THE BOARD-LEVEL STAGE (task B-336; no switch: a reading).

The confined route says of every connection it leaves open where room is missing - `hemmed_by`, `at`, `layer`,
`needed_mm`, `room_mm` (swarm/INTERFACES.md B.6) - and pcbx.nudge answers exactly that. The board-level stage said a
class and a sentence only. These scenes are the confined route's own (pcbx/tests/test_route_confined.py: a 10 x 10 mm
two-layer board, 0.2 mm tracks and clearances), asked of v1's plain router:
  * a gap of 0.4 mm between two walls where a track needs 0.6 mm - the row is `short_of_room`, and its cut is the gap;
  * a pad shut in by a ring of another net - `end_boxed_in`, the cut is the ring, the room 0;
  * what gets NO cut, each with its reason counted; the bound (the nearest rows first); nothing laid, nothing booked;
  * the stage's own helper (run.json `open_cuts`, `open_cuts_read`) and the closure's `open` rows;
  * ONLY OF THE ROUTER'S OWN BOARD (class OnlyOfTheRoutersOwnBoard; CHECKER-2's finding on pw_foc_drive.route): a board
    the judge refused is not read; where a second router's board becomes the result the two keys leave run.json and the
    log says so (and stay where the own board stays); the board as it came at the stage's deadline has none.
"""
import shutil
import types
import unittest
from unittest import mock

from pcbx.designrules import Rules
from pcbx.route import closure as closure_module
from pcbx.route import recovery
from pcbx.route import run as route_run
from pcbx.route.core import Router
from pcbx.tests import test_route_confined as scenes

ACCEPTED = {"ok": True, "breaks": []}                      # the judge's word on the router's board: the cuts are read


def tearDownModule():
    shutil.rmtree(scenes.TMP, ignore_errors=True)


def row_of(net: str, kind: str, a: str, b: str, gap: float) -> dict:
    """A row as pcbx.route.recovery.open_rows writes it (the keys `cuts` reads, and the blocker's sentence)."""
    return {"net": net, "class": "", "gap_mm": gap, "end_a": a, "end_b": b, "layer_a": "F.Cu", "layer_b": "F.Cu",
            "blocker_class": kind, "blocker": "no path"}


def gap_board(name: str = "gap"):
    """Two pads of net A at (12, 15) and (18, 15); a wall of WALL from above and one of B from below leave 0.4 mm
    between their copper at x = 15, y = 15."""
    board = scenes.tiny_board([("P1", 12, 15, "A"), ("P2", 18, 15, "A")], name)
    board.add_track("WALL", "F.Cu", (15.0, 10.8), (15.0, 14.7), 0.2)
    board.add_track("B", "F.Cu", (15.0, 15.3), (15.0, 19.2), 0.2)
    return board


def ring_board(name: str = "ring"):
    """The pad P1.1 of net A at (12, 15) inside a closed ring of net WALL, 0.8 mm from its centre on every side; the
    other pad of A at (18, 15)."""
    board = scenes.tiny_board([("P1", 12, 15, "A"), ("P2", 18, 15, "A")], name)
    corners = [(11.2, 14.2), (12.8, 14.2), (12.8, 15.8), (11.2, 15.8)]
    for index, start in enumerate(corners):
        board.add_track("WALL", "F.Cu", start, corners[(index + 1) % 4], 0.2)
    return board


def router_on(board) -> Router:
    return Router(board, Rules(board, None, None))


def copper_of(board) -> list:
    return sorted((type(item).__name__, item.uuid) for item in list(board.tracks) + list(board.vias))


class TheCutOfAnOpenRow(unittest.TestCase):
    def test_a_gap_too_narrow_is_named_with_its_room_and_both_sides(self):
        """The row comes from `open_rows` itself: a net whose copper the judge had taken off again is `short_of_room`."""
        board = gap_board()
        router = router_on(board)
        before, forced = copper_of(board), set(router.forced)
        rows = recovery.open_rows(router, reasons={"A": recovery.TAKEN_OFF + ": no board with this copper passed the judge"})
        self.assertEqual([(row["net"], row["blocker_class"], row["end_a"], row["end_b"]) for row in rows],
                         [("A", "short_of_room", "P1.1", "P2.1")])
        read = recovery.cuts(router, rows)
        self.assertEqual(read, {"asked": 1, "named": 1, "out_of_an_end": 0, "left_out": 0, "no_cut": {}})
        cut = rows[0]["cut"]
        self.assertEqual(sorted(cut), ["at", "hemmed_by", "layer", "needed_mm", "room_mm"])      # the confined route's keys
        self.assertEqual(sorted(cut["hemmed_by"]), ["net:B", "net:WALL"])
        self.assertEqual((cut["layer"], cut["needed_mm"]), ("F.Cu", 0.6))      # a 0.2 mm track with 0.2 mm on each side
        self.assertAlmostEqual(cut["room_mm"], 0.4, delta=0.051)                # the gap, to a cell
        self.assertAlmostEqual(cut["at"][0], 15.0, delta=0.051)
        self.assertAlmostEqual(cut["at"][1], 15.0, delta=0.11)
        # a READING: no copper, and the router's book of forced cells is what it was
        self.assertEqual(copper_of(board), before)
        self.assertEqual(set(router.forced), forced)
        self.assertEqual(recovery.cuts(router, [dict(rows[0], cut=None)])["named"], 1)      # asked again: the same answer
        again = [row_of("A", "short_of_room", "P1.1", "P2.1", 6.0)]
        recovery.cuts(router, again)
        self.assertEqual(again[0]["cut"], cut)

    def test_an_end_shut_in_by_a_ring_names_the_ring_and_no_room(self):
        board = ring_board()
        router = router_on(board)
        rows = [row_of("A", "end_boxed_in", "P1.1", "P2.1", 6.0)]
        read = recovery.cuts(router, rows)
        self.assertEqual((read["asked"], read["named"], read["out_of_an_end"], read["no_cut"]), (1, 1, 0, {}))
        cut = rows[0]["cut"]
        self.assertNotIn("end", cut)                                           # a way BETWEEN the pieces: the confined route's keys
        self.assertEqual(cut["hemmed_by"], ["net:WALL"])
        self.assertEqual((cut["layer"], cut["needed_mm"], cut["room_mm"]), ("F.Cu", 0.6, 0.0))      # through copper: no room at all
        self.assertTrue(11.0 <= cut["at"][0] <= 13.0 and 14.0 <= cut["at"][1] <= 16.0, cut["at"])   # on the ring

    def test_only_the_two_classes_are_asked_and_the_nearest_rows_first(self):
        board = gap_board("classes")
        router = router_on(board)
        rows = [row_of("A", "ends_free_no_path", "P1.1", "P2.1", 6.0),         # not a class a cut is read for
                row_of("A", "cuts_ground_pour", "P1.1", "P2.1", 6.0)]
        self.assertEqual(recovery.cuts(router, rows), {"asked": 0, "named": 0, "out_of_an_end": 0, "left_out": 0, "no_cut": {}})
        self.assertTrue(all("cut" not in row for row in rows))
        self.assertEqual(recovery.CUT_CLASSES, ("end_boxed_in", "short_of_room"))
        far, near = row_of("A", "short_of_room", "P1.1", "P2.1", 6.0), row_of("A", "end_boxed_in", "P1.1", "P2.1", 2.0)
        read = recovery.cuts(router, [far, near], most=1)                      # the bound is work: the nearest row alone
        self.assertEqual((read["asked"], read["named"], read["left_out"]), (2, 1, 1))
        self.assertIn("cut", near)
        self.assertNotIn("cut", far)

    def test_a_row_without_a_cut_says_why(self):
        free = scenes.tiny_board([("P1", 12, 15, "A"), ("P2", 18, 15, "A"), ("P3", 15, 12, "B")], "free")
        router = router_on(free)
        rows = [row_of("A", "short_of_room", "P1.1", "P2.1", 6.0),             # nothing stands between them
                row_of("A", "short_of_room", "P1.1", "P9.1", 6.0),             # an end the router does not know
                row_of("B", "end_boxed_in", "P3.1", "P3.1", 0.0)]              # both ends in one piece
        read = recovery.cuts(router, rows)
        self.assertEqual((read["asked"], read["named"], read["left_out"]), (3, 0, 0))
        self.assertEqual(read["no_cut"], {
            "an end is not in the router's own pieces": 1,
            "the router holds both ends in one piece: KiCad's fill parts them, no room is missing": 1,
            "the widest way between its pieces fits the track: room is not what is missing": 1})
        self.assertTrue(all("cut" not in row for row in rows))
        with mock.patch.object(recovery, "_cut_of", side_effect=ValueError("boom")):     # the explanation costs nothing
            self.assertEqual(recovery.cuts(router, rows[:1])["no_cut"], {"could not be read (ValueError)": 1})

    def on_two_sides(self, router):
        """The copper of net A as if its second pad stood on the OTHER side of the board: the first piece's own cells,
        and for the second one cell of B.Cu far from everything - the two share no layer."""
        first = next(group for group in router.groups("A") if any(pad.name == "P1.1" for pad in group["pads"]))
        forced = set(router.forced)
        own = router.cells(first)
        router.forced.clear()
        router.forced.update(forced)
        return mock.patch.object(router, "cells", side_effect=[own, {(1, 0, 0): (10.0, 10.0)}])

    def test_two_pieces_that_share_no_layer_have_no_way_between_them(self):
        board = gap_board("sides")
        router = router_on(board)
        rows = [row_of("A", "short_of_room", "P1.1", "P2.1", 6.0)]
        with self.on_two_sides(router):
            read = recovery.cuts(router, rows)
        self.assertEqual(read["no_cut"], {"its two pieces share no layer near the gap, or no way joins them there": 1})

    def test_an_end_shut_in_whose_other_end_is_on_the_other_side_names_the_way_out_of_it(self):
        """system76_launch.route, 2026-12-10: 36 of the 40 nearest rows had their two ends on two sides of the board and
        got no cut. The class says an END is shut in: the cut is then the narrowest place on the widest way out of it."""
        board = ring_board("way_out")
        router = router_on(board)
        before, forced = copper_of(board), set(router.forced)
        rows = [row_of("A", "end_boxed_in", "P1.1", "P2.1", 6.0)]
        with self.on_two_sides(router):
            read = recovery.cuts(router, rows)
        self.assertEqual(read, {"asked": 1, "named": 1, "out_of_an_end": 1, "left_out": 0, "no_cut": {}})
        cut = rows[0]["cut"]
        self.assertEqual(sorted(cut), ["at", "end", "hemmed_by", "layer", "needed_mm", "room_mm"])
        self.assertEqual((cut["end"], cut["hemmed_by"], cut["layer"]), ("P1.1", ["net:WALL"], "F.Cu"))
        self.assertEqual((cut["needed_mm"], cut["room_mm"]), (0.6, 0.0))      # the ring is closed: through copper
        self.assertTrue(11.0 <= cut["at"][0] <= 13.0 and 14.0 <= cut["at"][1] <= 16.0, cut["at"])
        self.assertEqual((copper_of(board), set(router.forced)), (before, forced))
        free = scenes.tiny_board([("P1", 12, 15, "A"), ("P2", 18, 15, "A")], "way_out_free")      # nothing shuts it in
        router = router_on(free)
        rows = [row_of("A", "end_boxed_in", "P1.1", "P2.1", 6.0)]
        with self.on_two_sides(router):
            read = recovery.cuts(router, rows)
        self.assertEqual(read["no_cut"], {"the widest way out of each end fits the track: room is not what is missing": 1})


class TheStageSaysIt(unittest.TestCase):
    def test_run_json_gets_the_cuts_only_where_a_row_of_the_classes_is_open(self):
        board = gap_board("stage")
        router = router_on(board)
        run = mock.Mock()
        rows = [row_of("A", "short_of_room", "P1.1", "P2.1", 6.0)]
        route_run._name_the_cuts(run, router, rows, ACCEPTED)
        facts = run.fact.call_args[1]
        self.assertEqual(sorted(facts), ["open_cuts", "open_cuts_read"])
        self.assertEqual(len(facts["open_cuts"]), 1)
        named = facts["open_cuts"][0]
        self.assertEqual(sorted(named), ["at", "class", "end_a", "end_b", "hemmed_by", "layer", "needed_mm", "net", "room_mm"])
        self.assertEqual((named["net"], named["end_a"], named["end_b"], named["class"]), ("A", "P1.1", "P2.1", "short_of_room"))
        self.assertEqual(sorted(named["hemmed_by"]), ["net:B", "net:WALL"])
        read = facts["open_cuts_read"]
        self.assertEqual((read["asked"], read["named"], read["left_out"], read["no_cut"]), (1, 1, 0, {}))
        self.assertGreaterEqual(read["seconds"], 0.0)
        self.assertIn("the cut of 1 of 1 open connection(s) a nudge could answer is named", run.log.call_args[0][0])
        quiet = mock.Mock()                                                    # no row of the classes: no key, no line
        route_run._name_the_cuts(quiet, router, [row_of("A", "ends_free_no_path", "P1.1", "P2.1", 6.0)], ACCEPTED)
        quiet.fact.assert_not_called()
        quiet.log.assert_not_called()

    def test_a_fault_of_the_reading_is_said_and_costs_nothing(self):
        run = mock.Mock()
        with mock.patch.object(recovery, "cuts", side_effect=RuntimeError("boom")):
            route_run._name_the_cuts(run, mock.Mock(), [row_of("A", "short_of_room", "P1.1", "P2.1", 6.0)], ACCEPTED)
        run.fact.assert_not_called()
        self.assertIn("the cuts of the open rows could not be read: RuntimeError: boom", run.log.call_args[0][0])

    def test_the_closures_open_rows_carry_the_cut(self):
        cut = {"hemmed_by": ["part:C7", "net:GND"], "at": [15.0, 15.0], "layer": "B.Cu", "needed_mm": 0.6, "room_mm": 0.4}
        with_cut = dict(row_of("A", "short_of_room", "P1.1", "P2.1", 6.0), cut=cut)
        without = row_of("B", "ends_free_no_path", "P3.1", "P4.1", 3.0)
        router = types.SimpleNamespace(closure={"exits": [], "blamed": [], "locked": []}, laid=[], grid=types.SimpleNamespace(step=0.1))
        final = types.SimpleNamespace(net_pads=lambda: {}, tracks=[], vias=[])
        with mock.patch.object(closure_module, "_inside", return_value=[]), mock.patch.object(closure_module, "_through", return_value=[]):
            said = closure_module.said(router, final, connectivity=object(), open_rows=[with_cut, without])
        self.assertEqual(said["open"], [
            {"net": "A", "ends": ["P1.1", "P2.1"], "reason": "short_of_room", "said": "no path", "hemmed_by": ["part:C7", "net:GND"],
             "at": [15.0, 15.0], "layer": "B.Cu", "needed_mm": 0.6, "room_mm": 0.4},
            {"net": "B", "ends": ["P3.1", "P4.1"], "reason": "ends_free_no_path", "said": "no path", "hemmed_by": [],      # as it was
             "at": None, "layer": "F.Cu", "needed_mm": None, "room_mm": None}])


class Run:
    """What `command` asks of pcbx.run.Run once the stage has ended."""
    length_tuning = None

    def __init__(self):
        self.facts, self.said, self.named = {}, [], []

    def fact(self, **facts):
        self.facts.update(facts)

    def log(self, line):
        self.said.append(line)

    def candidate(self, board, **_more):
        self.named.append(board)


class OnlyOfTheRoutersOwnBoard(unittest.TestCase):
    """CHECKER-2's finding (pw_foc_drive.route, 2026-12-10: the result was the SECOND router's board and run.json kept
    `open_cuts: []` and `open_cuts_read: {asked: 2, named: 0, ...}` of the own): the reading is of the own router's
    board the judge accepted - a run that ends on another board has neither key."""
    CUTS = {"open_cuts": [], "open_cuts_read": {"asked": 2, "named": 0, "out_of_an_end": 0, "left_out": 0, "no_cut": {"x": 2}}}
    SAID = "the cuts of the open rows were read on the own router's board and the result is the second router's"

    def ended_with(self, second):
        """`command` on a run whose own router ended with the cuts read; `second`: what the second router's run gives."""
        run = Run()

        def lay(a_run, _lay, _back, ended):
            ended.update(classes={}, currents={}, profile="jlcpcb", planes=None)
            a_run.fact(connections_open=4, **{key: type(value)(value) for key, value in self.CUTS.items()})

        with mock.patch.object(route_run.deadline_module, "under_watch", side_effect=lay), \
                mock.patch.object(route_run.deadline_module, "AsItCame"), \
                mock.patch("pcbx.route.backends._second.opinion", return_value=second) as asked:
            route_run.command(run)
        self.assertEqual(asked.call_count, 1)
        return run

    def test_the_second_routers_board_takes_them_out_of_run_json(self):
        run = self.ended_with({"board": "second.kicad_pcb", "new_items": {"tracks": [], "vias": [], "zones": []}, "declared": []})
        self.assertEqual(run.named, ["second.kicad_pcb"])                         # ITS board is the candidate ...
        self.assertEqual(run.facts, {"connections_open": 4})                      # ... and no key of the own reading is left
        self.assertEqual(len(run.said), 1)
        self.assertTrue(run.said[0].startswith(self.SAID), run.said)

    def test_the_own_routers_board_keeps_them(self):
        run = self.ended_with(None)                                               # the second router's board is not better
        self.assertEqual(run.named, [])
        self.assertEqual(run.facts, {"connections_open": 4, **self.CUTS})
        self.assertEqual(run.said, [])

    def test_a_run_that_read_none_says_nothing_of_them(self):
        run = Run()

        def lay(_run, _lay, _back, ended):
            ended.update(classes={}, currents={}, profile="jlcpcb", planes=None)

        with mock.patch.object(route_run.deadline_module, "under_watch", side_effect=lay), \
                mock.patch.object(route_run.deadline_module, "AsItCame"), \
                mock.patch("pcbx.route.backends._second.opinion", return_value={"board": "b", "new_items": {}, "declared": []}):
            route_run.command(run)
        self.assertEqual((run.facts, run.said, run.named), ({}, [], ["b"]))

    def test_a_board_the_judge_refused_is_not_read(self):
        router = router_on(gap_board("refused"))
        rows = [row_of("A", "short_of_room", "P1.1", "P2.1", 6.0)]
        run = mock.Mock()
        refused = {"ok": False, "breaks": [{"rule": "HR-OUT-03", "detail": "track_dangling 0 -> 2"}]}
        with mock.patch.object(recovery, "cuts", wraps=recovery.cuts) as read:
            route_run._name_the_cuts(run, router, rows, refused)                  # the checkpoint, the input or no board at all
            read.assert_not_called()
            run.fact.assert_not_called()
            run.log.assert_not_called()
            self.assertNotIn("cut", rows[0])
            route_run._name_the_cuts(run, router, rows, ACCEPTED)                 # the same rows on a board the judge accepted
            self.assertEqual(read.call_count, 1)
        self.assertEqual(sorted(run.fact.call_args[1]), sorted(recovery.CUT_FACTS))
        self.assertIn("cut", rows[0])

    def test_the_board_as_it_came_at_the_deadline_has_none(self):
        from pcbx.route import deadline
        from pcbx.tests import test_route_deadline as at_the_deadline
        folder = scenes.TMP / "as_it_came"
        shutil.rmtree(folder, ignore_errors=True)
        run = at_the_deadline.Run(folder)
        run.fact(connections_open=4, **self.CUTS)                                 # the stage had read its own board - and hung
        self.assertEqual(deadline.AsItCame(run)(dict(at_the_deadline.TheBoardAsItCame.RECORD)), 1)
        self.assertEqual(sorted(run.facts), ["checkpoint", "connections_open", "deadline", "returned_checkpoint", "returned_unchanged"])
        self.assertIs(run.facts["returned_unchanged"], True)


if __name__ == "__main__":
    unittest.main()
