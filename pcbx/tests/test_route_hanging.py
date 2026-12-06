"""
B-324 (switch L-732, on top of B-303R) - copper of the run that hangs on nothing does not go to KiCad:
  * pcbx.route.ripup.branches_of with L-732: a track that lies WHOLLY on another item of the run is not held by it -
    after a take-off by branch a segment on a longer trunk with nothing else at its far end goes too. Without the
    switch the end counts as held (B-303R's file: KiCad named two such segments on esc_rev1, track_dangling 0 -> 2);
  * pcbx.route.ripup.hanging: the router's own copper that hangs on nothing as the board stands - a pad escape whose
    route was never joined to it, a via on one layer, two tracks that only hold each other; copper the board brought
    and copper another stage brought along are never taken;
  * pcbx.route.run._sweep_before_kicad / _sweep: the place in the settle - asked once for one state of the run's
    copper, not for the one judgement of the spokes; what goes is logged, gets its deviation row and its entry in
    run.json (`swept`); a net whose pads would be parted without its copper keeps it - the pads are compared, not
    the number of pieces.
A real board model and a real router on small boards; stand-ins for the run. No KiCad is needed.
"""
import shutil
import unittest
from pathlib import Path
from unittest import mock

from pcbx.designrules import Rules
from pcbx.route import ripup
from pcbx.route import run as route_run
from pcbx.route.core import Router, Transaction
from pcbx.tests.test_route_core import tiny_board


class Laid:
    """A tiny board of net A with a router on it, and copper laid as the router lays it."""

    def __init__(self, case: unittest.TestCase, pads, name: str, before=None):
        self.board = tiny_board(pads, name)
        case.addCleanup(shutil.rmtree, Path(self.board.path).parent, True)
        if before is not None:
            before(self.board)                                # copper and zones the BOARD brings: there before the router
        self.router = Router(self.board, Rules(self.board, None, None))

    def track(self, *points, layer: str = "F.Cu", width: float = 0.2, net: str = "A") -> list:
        transaction = Transaction(self.router)
        transaction.lay([{"kind": "track", "net": net, "layer": layer, "start": start, "end": end, "width": width}
                         for start, end in zip(points, points[1:])])
        return [item.uuid for item in transaction.commit()]

    def via(self, at) -> str:
        transaction = Transaction(self.router)
        transaction.lay([{"kind": "via", "net": "A", "at": at, "size": 0.6, "drill": 0.3, "layers": ("F.Cu", "B.Cu")}])
        return transaction.commit()[0].uuid

    def branches(self, *named, switch: bool) -> set:
        with mock.patch("pcbx.improve.on", side_effect=lambda change: switch and change == "L-732"):
            return ripup.branches_of(self.router, self.board, set(named))

    def hanging(self, skip=None) -> set:
        return ripup.hanging(self.router, self.board, skip=skip)


class ATrackThatLiesWhollyOnAnotherIsNoHeldEnd(unittest.TestCase):
    def three_drops(self) -> tuple:
        """esc_rev1's picture: three pads on F.Cu drop through a via each onto B.Cu and run along ONE line to the same
        place, where a fourth via takes them up to P1 - three segments on top of one another, each with its own via at
        its far end."""
        laid = Laid(self, [("P1", 12, 12, "A"), ("P2", 16, 14, "A"), ("P3", 17, 14, "A"), ("P4", 18, 14, "A")], "hanging_drops")
        home = laid.track((12.0, 12.0), (13.0, 12.0))
        up = laid.via((13.0, 12.0))
        drops = {}
        for name, x in (("P2", 16.0), ("P3", 17.0), ("P4", 18.0)):
            lead = laid.track((x, 14.0), (x, 12.0))
            down = laid.via((x, 12.0))
            along = laid.track((x, 12.0), (13.0, 12.0), layer="B.Cu")
            drops[name] = (lead[0], down, along[0])
        return laid, home, up, drops

    def test_with_the_switch_a_segment_on_a_longer_trunk_goes_when_nothing_else_holds_its_far_end(self):
        laid, _home, _up, drops = self.three_drops()
        lead, down, along = drops["P3"]
        # P3's lead is named: its via joins one layer then and goes; its segment under the board lies wholly on P4's,
        # which reaches from x 18 to x 13 - KiCad calls it dangling, the reading without the switch calls its end held
        self.assertEqual(laid.branches(lead, switch=False), {lead, down})
        self.assertEqual(laid.branches(lead, switch=True), {lead, down, along})
        # the longest of the three lies on no other: named at its lead, all of it goes either way
        lead4, down4, along4 = drops["P4"]
        self.assertEqual(laid.branches(lead4, switch=False), {lead4, down4, along4})
        self.assertEqual(laid.branches(lead4, switch=True), {lead4, down4, along4})

    def test_the_switch_changes_nothing_where_every_end_has_a_holder_of_its_own(self):
        laid, home, up, drops = self.three_drops()
        everything = set(home) | {up} | {uuid for drop in drops.values() for uuid in drop}
        self.assertEqual(laid.hanging(), set())                       # three segments on one another, each with its own via
        lead, down, along = drops["P2"]
        self.assertEqual(laid.branches(along, switch=True), laid.branches(along, switch=False))
        self.assertEqual(laid.branches(along, switch=True), {along})        # its via still joins P2's lead to the two that pass it
        # the way home is named: its via joins one layer and goes. What is left joins P2, P3 and P4 to one another -
        # and ends in a TAIL of three segments on top of one another that leads nowhere. Without the switch the tail
        # stays (each segment is 'held' by the ones it lies on; KiCad names it, a judgement for each). With the
        # switch the segments go one after the other and their vias and leads with them: the piece, as pieces_of
        self.assertEqual(laid.branches(home[0], switch=False), set(home) | {up})
        self.assertEqual(laid.branches(home[0], switch=True), everything)
        self.assertEqual(ripup.pieces_of(laid.router, laid.board, {home[0]}), everything)

    def test_the_switch_is_asked_only_where_copper_of_the_run_is_named(self):
        laid, _home, _up, drops = self.three_drops()
        with mock.patch("pcbx.improve.on", return_value=False) as asked:
            self.assertEqual(ripup.branches_of(laid.router, laid.board, set()), set())
            self.assertEqual(ripup.branches_of(laid.router, laid.board, {"not a uuid of this run"}), set())
            asked.assert_not_called()
            ripup.branches_of(laid.router, laid.board, {drops["P3"][0]})
            asked.assert_called_once_with("L-732")


class TheRoutersOwnCopperThatHangsOnNothing(unittest.TestCase):
    def test_a_pad_escape_whose_route_was_never_joined_to_it(self):
        """recovery.neck_down lays the neck first; when the route then fails the neck stays (WL and DSHOT on esc_rev1),
        and when a later try leaves the pad at another point it stays beside the route (VL)."""
        laid = Laid(self, [("P1", 12, 12, "A"), ("P2", 16, 12, "A")], "hanging_neck")
        neck = laid.track((12.0, 12.0), (12.0, 12.6), width=0.1)         # 0.3 mm beyond the edge of the pad
        self.assertEqual(laid.hanging(), set(neck))
        route = laid.track((12.2, 12.0), (14.0, 12.0), (16.0, 12.0))      # the net is laid after all, from another point of the pad
        self.assertEqual(laid.hanging(), set(neck))                       # the route stays, the neck goes
        self.assertEqual(laid.hanging(skip=set(neck)), set())             # copper that is not the router's own is left
        self.assertTrue(set(route).isdisjoint(laid.hanging()))

    def test_a_via_on_one_layer_two_tracks_that_only_hold_each_other_and_a_whole_route(self):
        laid = Laid(self, [("P1", 12, 12, "A"), ("P2", 16, 12, "A"), ("P3", 14, 16, "A")], "hanging_kinds")
        whole = laid.track((12.0, 12.0), (14.0, 12.0), (16.0, 12.0))
        self.assertEqual(laid.hanging(), set())
        lead = laid.track((14.0, 16.0), (14.0, 14.0))
        down = laid.via((14.0, 14.0))                                    # nothing on B.Cu: it joins one layer
        self.assertEqual(laid.hanging(), set(lead) | {down})
        pair = laid.track((17.0, 17.0), (18.0, 17.0)) + laid.track((18.0, 17.0), (18.0, 18.0))
        self.assertEqual(laid.hanging(), set(lead) | {down} | set(pair))
        self.assertTrue(set(whole).isdisjoint(laid.hanging()))

    def test_copper_the_board_brought_is_never_taken_and_holds_an_end(self):
        laid = Laid(self, [("P1", 12, 12, "A")], "hanging_own",
                    before=lambda board: board.add_track("A", "F.Cu", (14.0, 12.0), (14.0, 16.0), 0.2))    # it hangs itself
        joined = laid.track((12.0, 12.0), (14.0, 12.0))                   # P1 to the end of the board's own track
        self.assertEqual(laid.hanging(), set())
        self.assertEqual([item.uuid for item in laid.router.laid], joined)

    def test_a_zone_of_the_net_holds_an_end(self):
        laid = Laid(self, [("P1", 12, 12, "A")], "hanging_zone",
                    before=lambda board: board.add_zone("A", ["F.Cu"], [(15.0, 11.0), (19.0, 11.0), (19.0, 13.0), (15.0, 13.0)]))
        into = laid.track((12.0, 12.0), (15.5, 12.0))
        self.assertEqual(laid.hanging(), set())
        beside = laid.track((12.0, 12.0), (12.0, 15.0))                   # ends in no zone and on nothing
        self.assertEqual(laid.hanging(), set(beside))
        self.assertTrue(set(into).isdisjoint(laid.hanging()))


class TheSweepBeforeKiCad(unittest.TestCase):
    def setUp(self):
        self.laid = Laid(self, [("P1", 12, 12, "A"), ("P2", 16, 12, "A")], "hanging_sweep")
        self.route = self.laid.track((12.2, 12.0), (14.0, 12.0), (16.0, 12.0))
        self.neck = self.laid.track((12.0, 12.0), (12.0, 12.6), width=0.1)       # a pad escape that nothing was joined to
        self.run = mock.Mock()
        router = self.laid.router
        router.results["A"] = {"net": "A", "connections": 1, "routed": 1, "open": 0, "reasons": [], "items": list(router.laid)}

    def sweep(self, switch: bool, state: dict) -> int:
        with mock.patch("pcbx.improve.on", side_effect=lambda change: switch and change == "L-732") as asked:
            taken = route_run._sweep_before_kicad(self.run, self.laid.router, self.laid.board, state)
        self.asked = asked
        return taken

    def test_the_neck_goes_the_route_stays_and_the_run_says_so(self):
        state = {"asked": 2}
        self.assertEqual(self.sweep(True, state), 1)
        router, board = self.laid.router, self.laid.board
        self.assertEqual([item.uuid for item in router.laid], self.route)
        self.assertEqual({item.uuid for item in board.tracks}, set(self.route))
        self.assertEqual(state["swept"], [{"round": 2, "items": 1, "nets": {"A": 1}}])
        self.assertEqual([item.uuid for item in router.results["A"]["items"]], self.route)
        self.assertEqual((router.results["A"]["open"], len(router.groups("A"))), (0, 1))      # no connection is lost by it
        self.run.deviation.assert_called_once()
        self.assertIn("an end on nothing", self.run.deviation.call_args.kwargs["reason"])
        self.assertIn("swept before KiCad fills the board: 1 item(s)", self.run.log.call_args.args[0])
        # the same copper is not looked at twice, and the switch is not asked for it again
        self.assertEqual(self.sweep(True, state), 0)
        self.asked.assert_not_called()
        self.assertEqual(len(state["swept"]), 1)

    def test_with_the_switch_off_nothing_is_taken_and_the_switch_is_asked_once_for_one_state_of_the_copper(self):
        state = {}
        self.assertEqual(self.sweep(False, state), 0)
        self.asked.assert_called_once_with("L-732")
        self.assertEqual(len(self.laid.router.laid), 3)
        self.assertNotIn("swept", state)
        self.assertEqual(self.sweep(False, state), 0)
        self.asked.assert_not_called()
        more = self.laid.track((16.0, 12.0), (16.0, 13.0))               # the run's copper has changed: looked at again
        self.assertEqual(self.sweep(False, state), 0)
        self.asked.assert_called_once_with("L-732")
        self.assertEqual(self.sweep(True, {}), 2)                        # the neck and the new stub
        self.assertTrue(set(more).isdisjoint({item.uuid for item in self.laid.router.laid}))

    def test_a_net_whose_pads_would_be_parted_keeps_its_copper_and_the_other_nets_are_swept(self):
        """`hanging` reads exact ends; the router joins its pads by copper that touches, as KiCad does. Where the two
        differ - pads of the net would be parted without the copper - it comes back and the net is left as it was;
        what hangs on the other nets goes all the same. No stand-in here: the board's own reading of what touches."""
        laid = Laid(self, [("P1", 12, 12, "A"), ("P2", 16, 12, "A"), ("P3", 12, 16, "B"), ("P4", 16, 16, "B")], "hanging_parted")
        first = laid.track((12.2, 12.0), (14.0, 12.0))
        second = laid.track((14.0, 12.05), (15.8, 12.05))                 # touches the first by its width, 0.05 mm off its end
        route = laid.track((12.2, 16.0), (15.8, 16.0), net="B")
        neck = laid.track((12.0, 16.0), (12.0, 16.6), width=0.1, net="B")
        router, board, run, state = laid.router, laid.board, mock.Mock(), {}
        self.assertEqual(len(router.groups("A")), 1)                       # the router: P1 and P2 are joined
        self.assertEqual(ripup.hanging(router, board), set(first + second + neck))     # the exact ends: both hang
        with mock.patch("pcbx.improve.on", side_effect=lambda change: change == "L-732"):
            self.assertEqual(route_run._sweep_before_kicad(run, router, board, state), 1)
        self.assertEqual({item.uuid for item in board.tracks}, set(first + second + route))
        self.assertEqual([item.uuid for item in router.laid], first + second + route)
        self.assertEqual(state["swept"], [{"round": 0, "items": 1, "nets": {"B": 1}}])
        self.assertEqual((len(router.groups("A")), len(router.groups("B"))), (1, 1))      # joined as before, both
        said = [call.args[0] for call in run.log.call_args_list]
        self.assertTrue(any(text.startswith("sweep A: 2 item(s)") and "left as they are" in text for text in said), said)
        run.deviation.assert_called_once()
        self.assertEqual(run.deviation.call_args.args[1], "B")

    def test_the_pads_are_compared_not_the_number_of_pieces(self):
        """A loose piece that goes and a pad that is parted leave the NUMBER of pieces as it was (on a filled board a
        piece of copper without a pad is a piece of its own): the pads say what the number cannot."""
        router, board = self.laid.router, self.laid.board
        first, second = board.net_pads()["A"]
        before = [{"pads": [first, second], "items": [first, second]}, {"pads": [], "items": ["a loose piece"]}]
        after = [{"pads": [first], "items": [first]}, {"pads": [second], "items": [second]}]
        state = {}
        with mock.patch.object(router, "groups", side_effect=[before, after]):
            self.assertEqual(self.sweep(True, state), 0)
        self.assertEqual({item.uuid for item in board.tracks}, set(self.route) | set(self.neck))
        self.assertEqual(sorted(item.uuid for item in router.laid), sorted(self.route + self.neck))
        self.assertNotIn("swept", state)
        self.run.deviation.assert_not_called()
        self.assertIn("left as they are", self.run.log.call_args.args[0])
        self.assertEqual(len(router.groups("A")), 1)                      # (the real reading: the pads are joined as before)

    def test_a_pad_that_stood_alone_is_no_connection_to_lose(self):
        """A group of ONE pad that is gone from the router's list afterwards (a held pad whose stub went) parts nothing."""
        router, board = self.laid.router, self.laid.board
        first, second = board.net_pads()["A"]
        before = [{"pads": [first], "items": [first, "its stub"]}, {"pads": [second], "items": [second]}]
        after = [{"pads": [second], "items": [second]}]
        with mock.patch.object(router, "groups", side_effect=[before, after]):
            self.assertEqual(self.sweep(True, {}), 1)
        self.assertEqual({item.uuid for item in board.tracks}, set(self.route))

    def test_not_for_the_one_judgement_of_the_spokes_and_never_copper_another_stage_brought(self):
        self.assertEqual(self.sweep(True, {"ask_once": True}), 0)
        self.asked.assert_not_called()
        self.assertEqual(self.sweep(True, {"brought": set(self.neck)}), 0)           # the neck is a block's copper: left to the judge
        self.assertEqual(len(self.laid.router.laid), 3)
        self.run.deviation.assert_not_called()


if __name__ == "__main__":
    unittest.main()
