"""
B-303R (plain code since B-334: no switch stands before it) - copper is not laid and taken off again by whole pieces:
  * refused copper goes by BRANCH: the item a break names and only what is then left with an end on nothing
    (pcbx.route.ripup.branches_of), not the whole piece from pad to pad (pcbx.route.ripup.pieces_of; a supply tree
    with T-junctions is one piece) - a real board model and a real router on small boards;
  * the mend after KiCad's fill does not lay a net again whose last mend joined nothing (pcbx.route.run._mend) -
    stand-ins for the filled board, its connectivity and the router;
  * the stage's own reading of its copper (pcbx.route.power.fit_to_the_judge) takes back by branch what cannot be
    made wide enough, reads the net again, and takes the whole piece only in its last round - stand-ins for the
    judge's reading and the router;
  * the guard of a pour's junctions (pcbx.route.power.Squeeze sides) reads the fill beside a cut as KiCad fills it:
    what is thinner than the zone's minimum width goes too - a real router on a small board with two zones;
  * before the judge is asked, the fill KiCad made is read as the judge will read it (pcbx.route.run._read_as_the_judge
    with pcbx.route.power.narrower_on_the_fill and small_on_the_fill: the judge's own measured_necks, neck_on and
    piece_verdict on that fill against KiCad's fill of the input) and the copper to blame goes with what then
    dangles - a real router on small boards, a stand-in for KiCad's fill.

Every test that goes through a place a switch once stood before runs with EVERY switch off (pcbx.improve.on -> False):
what it asks is the behaviour of the base state. No KiCad is needed.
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

    def track(self, *points, layer: str = "F.Cu", width: float = 0.2) -> list:
        transaction = Transaction(self.router)
        transaction.lay([{"kind": "track", "net": "A", "layer": layer, "start": start, "end": end, "width": width}
                         for start, end in zip(points, points[1:])])
        return [item.uuid for item in transaction.commit()]

    def via(self, at) -> str:
        transaction = Transaction(self.router)
        transaction.lay([{"kind": "via", "net": "A", "at": at, "size": 0.6, "drill": 0.3, "layers": ("F.Cu", "B.Cu")}])
        return transaction.commit()[0].uuid

    def branches(self, *named, counted=None) -> set:
        return ripup.branches_of(self.router, self.board, set(named), counted)

    def pieces(self, *named) -> set:
        return ripup.pieces_of(self.router, self.board, set(named))


class TheNamedItemAndWhatThenDangles(unittest.TestCase):
    def tee(self) -> tuple:
        """P1 - P2 in two pieces, P2 - P3 (joined to them only through the pad P2), and P4 to the MIDDLE of P1 - P2."""
        laid = Laid(self, [("P1", 12, 12, "A"), ("P2", 16, 12, "A"), ("P3", 16, 17, "A"), ("P4", 12, 17, "A")], "branches")
        first = laid.track((12.0, 12.0), (14.0, 12.0), (16.0, 12.0))
        second = laid.track((16.0, 12.0), (16.0, 17.0))
        branch = laid.track((12.0, 17.0), (12.0, 14.5), (14.0, 14.5), (14.0, 12.0))
        return laid, first, second, branch

    def test_a_tree_keeps_its_trunk_and_its_other_stubs(self):
        laid, first, second, branch = self.tee()
        whole = set(first) | set(branch)                                  # ONE piece: the T has no pad in it
        self.assertEqual(laid.pieces(branch[1]), whole)
        counted: dict = {}
        self.assertEqual(laid.branches(branch[1], counted=counted), set(branch))      # the stub goes, P1 - P2 stands
        self.assertEqual(counted, {"named": 1, "dangling": 2, "piece": 5})
        self.assertEqual(laid.branches(branch[2]), set(branch))                       # ... also when its foot is named
        self.assertEqual(laid.branches(first[0]), {first[0]})             # P1's half goes: P4 - the T - P2 is whole copper
        self.assertEqual(laid.branches(first[1]), {first[1]})
        self.assertEqual(laid.branches(first[0], first[1]), whole)        # both halves: the stub ends on nothing
        self.assertEqual(laid.branches(second[0]), set(second))           # a piece without a junction goes as ever
        self.assertEqual(laid.branches(), set())
        self.assertEqual(laid.branches("not a uuid of this run"), set())

    def test_never_more_than_the_piece_from_pad_to_pad(self):
        laid, first, second, branch = self.tee()
        everything = first + second + branch
        for named in [{uuid} for uuid in everything] + [set(first), set(branch), {first[0], branch[0]}, set(everything)]:
            taken = laid.branches(*named)
            self.assertTrue(named <= taken <= laid.pieces(*named), named)

    def test_nothing_that_stays_has_an_end_on_nothing(self):
        laid, first, second, branch = self.tee()
        for named in ({first[0]}, {branch[1]}, {first[1], branch[0]}):
            gone = laid.branches(*named)
            staying = [item for item in laid.router.laid if item.uuid not in gone]
            pads = [pad.pos for pad in laid.board.net_pads()["A"]]
            for item in staying:
                for end in (tuple(item.start), tuple(item.end)):
                    at_a_pad = any(abs(end[0] - x) < 0.3 and abs(end[1] - y) < 0.3 for x, y in pads)
                    on_another = any(other is not item and (tuple(other.start) == end or tuple(other.end) == end) for other in staying)
                    self.assertTrue(at_a_pad or on_another, (named, item))

    def test_a_via_that_joins_one_layer_goes_and_what_hung_on_it(self):
        laid = Laid(self, [("P1", 12, 12, "A"), ("P2", 16, 12, "A"), ("P3", 14, 16, "A")], "branch_via")
        front = laid.track((12.0, 12.0), (13.0, 12.0))
        down = laid.via((13.0, 12.0))
        under = laid.track((13.0, 12.0), (15.0, 12.0), layer="B.Cu")
        up = laid.via((15.0, 12.0))
        back = laid.track((15.0, 12.0), (16.0, 12.0))
        stub = laid.track((13.0, 12.0), (13.0, 16.0), (14.0, 16.0))      # from the first via's place to P3, on F.Cu
        whole = set(front + [down] + under + [up] + back + stub)
        self.assertEqual(laid.pieces(under[0]), whole)
        # the track under the board is named: its two vias join one layer each - they go, and the piece to P2 with its
        # via; P1 - the corner - P3 stays, it is whole without them
        self.assertEqual(laid.branches(under[0]), set(under) | {down, up} | set(back))
        self.assertEqual(laid.branches(back[0]), set(back) | {up} | set(under) | {down})
        self.assertEqual(laid.branches(stub[0]), set(stub))               # P1 - via - under - via - P2 stays

    def test_the_boards_own_copper_holds_an_end(self):
        laid = Laid(self, [("P1", 12, 12, "A"), ("P2", 16, 12, "A")], "branch_own",
                    before=lambda board: board.add_track("A", "F.Cu", (14.0, 12.0), (14.0, 16.0), 0.2))
        left = laid.track((12.0, 12.0), (14.0, 12.0))                     # P1 to the end of a track the board brought
        right = laid.track((14.0, 12.0), (16.0, 12.0))                    # ... and on to P2
        self.assertEqual(laid.pieces(left[0]), set(left + right))         # one piece: they meet where no pad is
        self.assertEqual(laid.branches(left[0]), set(left))               # P2 stays joined to the board's own copper
        self.assertEqual(laid.branches(right[0]), set(right))
        hook = laid.track((14.0, 14.0), (15.0, 14.0), (15.0, 15.0))       # off the middle of the board's track, to nowhere
        self.assertEqual(laid.branches(hook[0]), set(hook))               # its second piece hangs on nothing then

    def test_a_zone_of_the_net_holds_an_end_also_before_it_is_filled(self):
        laid = Laid(self, [("P1", 12, 12, "A"), ("P4", 14, 15, "A")], "branch_zone",
                    before=lambda board: board.add_zone("A", ["F.Cu"], [(15.0, 11.0), (19.0, 11.0), (19.0, 13.0), (15.0, 13.0)]))
        trunk = laid.track((12.0, 12.0), (14.0, 12.0))
        into = laid.track((14.0, 12.0), (15.5, 12.0))                     # ends in the zone
        down = laid.track((14.0, 12.0), (14.0, 15.0))                     # to P4
        self.assertEqual(laid.branches(down[0]), set(down))               # the trunk still joins P1 to the zone
        self.assertEqual(laid.branches(into[0]), set(into))               # ... or P1 to P4
        self.assertEqual(laid.branches(trunk[0]), set(trunk))             # the zone and P4 stay joined

    def test_two_tracks_that_only_hold_each_other_go(self):
        laid = Laid(self, [("P1", 12, 12, "A"), ("P2", 18, 18, "A")], "branch_pair")
        lead = laid.track((12.0, 12.0), (14.0, 12.0))
        thin = laid.track((14.0, 12.0), (15.0, 12.0))
        wide = laid.track((14.0, 12.0), (15.0, 12.0), width=0.3)          # the same two ends, wider: laid on top
        self.assertEqual(len(thin + wide), 2)
        self.assertEqual(laid.branches(lead[0]), set(lead + thin + wide))


class WhatGoesWithTheCopperABreakNames(unittest.TestCase):
    """pcbx.route.run._with_what_dangles: the named item and what then dangles - the branch, not the piece from pad to
    pad - with every switch off."""

    def test_the_branch_goes_and_not_the_piece_from_pad_to_pad(self):
        laid = Laid(self, [("P1", 12, 12, "A"), ("P2", 16, 12, "A"), ("P4", 12, 17, "A")], "branch_switch")
        first = laid.track((12.0, 12.0), (14.0, 12.0), (16.0, 12.0))
        branch = laid.track((12.0, 17.0), (12.0, 14.5), (14.0, 14.5), (14.0, 12.0))
        self.assertEqual(laid.pieces(branch[1]), set(first) | set(branch))        # the piece from pad to pad: the trunk too
        with mock.patch("pcbx.improve.on", return_value=False):
            counted: dict = {}
            self.assertEqual(route_run._with_what_dangles(laid.router, laid.board, {branch[1]}, counted), set(branch))
            self.assertEqual(counted, {"named": 1, "dangling": 2, "piece": 5})
            self.assertEqual(route_run._with_what_dangles(laid.router, laid.board, set(), {}), set())     # nothing named


class TheMendDoesNotRepeatWhatJoinedNothing(unittest.TestCase):
    """K-501: the mend laid ground and took it back three times in one settle before the judge was asked - esc_rev1
    0 of 13 joined in its second and third round, 110 s each; foc_g431 -2, 0, -1."""

    def setUp(self):
        self.run = mock.Mock()
        self.router = mock.Mock()
        self.router.results = {"GND": {"open": 2}}
        self.state = {"opens_before": {"GND": 11}, "clock": mock.Mock(), "in_force": None, "in_pad": False}
        self.state["clock"].left_for_mending.return_value = 100.0
        self.groups = [14, 14]                                             # the net's groups before and after its mend
        self.mender = mock.Mock()
        self.mender.rules_json = {"nets": {"GND": {}}}

        def lay_something(_net):
            self.mender.laid = self.mender.laid + [mock.Mock(uuid=f"new {len(self.mender.laid)}")]
            return {"reasons": []}

        def router_on(*_arguments):
            self.mender.laid = [mock.Mock(uuid="old")]
            self.mender.groups.side_effect = [[None] * count for count in self.groups]
            self.mender.route_net.side_effect = lay_something
            return self.mender

        connectivity = mock.Mock()
        connectivity.by_net.return_value = {"GND": 13}
        # (B-330: the mend reads the zones of the filled board before it asks its switch - this board has none)
        self.patches = [mock.patch.object(route_run.Board, "load", return_value=mock.Mock(copper_zones=[])),
                        mock.patch("pcbx.route.connectivity.Connectivity", return_value=connectivity),
                        mock.patch.object(route_run, "_only_held", return_value=False),
                        mock.patch.object(route_run, "_router_on", side_effect=router_on),
                        mock.patch("pcbx.route.power.Pours"),
                        mock.patch("pcbx.route.critical.kelvin_pads", return_value={})]
        _load, _connectivity, _held, self.router_on, _pours, _kelvin = [patch.start() for patch in self.patches]
        self.addCleanup(lambda: [patch.stop() for patch in self.patches])

    def mend(self):
        with mock.patch("pcbx.improve.on", return_value=False):          # every switch off: the base state
            return route_run._mend(self.run, self.router, Path("filled.kicad_pcb"), {}, self.state, 0)

    def test_a_net_whose_mend_joined_nothing_is_not_mended_again(self):
        first = self.mend()
        self.assertEqual((first["joined"], first["items"], first["nets"]), (0, 1, ["GND"]))    # copper laid, nothing joined
        self.assertEqual(self.state["mend_gave_nothing"], {"GND"})
        self.router_on.reset_mock()
        second = self.mend()
        self.assertIsNone(second)                                         # the settle goes on to the judge
        self.router_on.assert_not_called()                                # no router is built for nothing
        self.assertIn("not laid again: its last mend joined nothing", self.run.log.call_args[0][0])

    def test_a_mend_that_joins_something_may_come_again(self):
        self.groups = [14, 12]                                            # two connections joined
        first = self.mend()
        self.assertEqual(first["joined"], 2)
        self.assertEqual(self.state["mend_gave_nothing"], set())
        self.router_on.reset_mock()
        second = self.mend()
        self.router_on.assert_called_once()
        self.assertIsNotNone(second)


class TheStagesOwnReadingTakesBackByBranch(unittest.TestCase):
    """pcbx.route.power.fit_to_the_judge. K-501: 1420 items laid and taken back by it, by whole pieces from pad to
    pad - automation.route 308 items of GND at once for a piece of 0.2 mm where the judge reads 2 A."""

    def setUp(self):
        from pcbx.route import power
        self.power = power
        self.router = mock.Mock()
        self.router._problems.return_value = [{"type": "clearance"}]       # no room to lay anything again wider
        self.router.laid = [mock.Mock(uuid=f"track {number}", layer="F.Cu", start=(float(number), 0.0), end=(float(number) + 1.0, 0.0),
                                      width=0.2) for number in range(12)]
        self.router.board.remove.side_effect = lambda item: self.router.laid.remove(item)

        def too_narrow(_router, _net):                                    # the judge's reading: the first piece is too narrow
            return [{"kind": "track", "item": self.router.laid[0], "needs": 0.98, "amps": 2.0, "why": "mesh"}] \
                if len(self.router.laid) > self.fine_from else []

        self.fine_from = 0
        self.patches = [mock.patch.object(power, "small_for_the_judge", side_effect=too_narrow),
                        mock.patch("pcbx.route.ripup.branches_of", side_effect=lambda _router, _board, named: set(named)),
                        mock.patch("pcbx.route.ripup.pieces_of", side_effect=lambda router, _board, _named: {item.uuid for item in router.laid}),
                        mock.patch("pcbx.route.ripup.refresh")]
        self.reading, self.by_branch, self.by_piece, _refresh = [patch.start() for patch in self.patches]
        self.addCleanup(lambda: [patch.stop() for patch in self.patches])

    def fit(self) -> dict:
        with mock.patch("pcbx.improve.on", return_value=False):          # every switch off: the base state
            return self.power.fit_to_the_judge(self.router, None, "GND")

    def test_the_piece_that_is_too_narrow_goes_and_the_net_is_read_again(self):
        self.fine_from = 9                                                # fine once three pieces are gone
        out = self.fit()
        self.assertEqual((out["taken_back"], out["widened"]), (3, 0))
        self.assertEqual(self.by_branch.call_count, 3)
        self.by_piece.assert_not_called()
        self.assertEqual(len(self.router.laid), 9)                        # the rest of the net stands

    def test_only_the_last_round_takes_the_whole_piece(self):
        out = self.fit()                                                  # never fine: 7 rounds by branch, the eighth by piece
        self.assertEqual(self.by_branch.call_count, self.power.FIT_ROUNDS_BY_BRANCH + 2)
        self.by_piece.assert_called_once()
        self.assertEqual((out["taken_back"], len(self.router.laid)), (12, 0))     # it ends with nothing it knows to be too small

    def test_the_rounds_by_branch_are_there_only_from_the_first_piece_that_has_to_go(self):
        self.router._problems.return_value = []                           # there is room: every piece is laid again wider
        with mock.patch.object(self.power, "_widen") as widened:
            out = self.fit()                                              # never fine, and nothing has to go: three rounds as ever
        self.assertEqual((out["widened"], out["taken_back"]), (3, 0))
        self.assertEqual((widened.call_count, self.reading.call_count), (3, 3))
        self.by_branch.assert_not_called()
        self.by_piece.assert_not_called()


class ASideIsReadAsKiCadFillsIt(unittest.TestCase):
    """pcbx.route.power.Squeeze (B-303R): beside a cut, what is thinner than the zone's minimum width is not filled.
    The fixture: a zone of N1 with a higher priority (11 to 13 x 14 to 16, pad A in it) and a pour of N1 that reaches
    it through a band of 0.5 mm between the zone and a gap (x 13.5 on, y 13.85 to 16.1); 2 A need 3 mm here, so the
    junction is below its width on the input and may not get narrower. The copper that reaches the zone is least on
    the ring of 0.6 mm: only the two corners below and above the gap."""

    WALL = {"kind": "track", "net": "WALL", "layer": "F.Cu", "width": 0.2}

    def fixture(self):
        from pcbx import sexpr
        from pcbx.route.power import Pours
        from pcbx.tests import test_route_critical as critical
        self.addCleanup(shutil.rmtree, critical.TMP, True)
        board = critical.pads_board([("A", 12, 15, "N1"), ("C", 17, 17.5, "N1")])
        rings = [([(11.0, 14.0), (13.0, 14.0), (13.0, 16.0), (11.0, 16.0)], 5),
                 ([(13.0, 13.0), (19.3, 13.0), (19.3, 13.85), (13.5, 13.85), (13.5, 16.1), (19.3, 16.1), (19.3, 19.0), (13.0, 19.0)], 0)]
        for ring, priority in rings:
            zone = board.add_zone("N1", ["F.Cu"], list(ring), priority=priority, clearance=0.2, min_thickness=0.25, connect_pads="yes")
            zone.node.append(sexpr.build(["filled_polygon", ["layer", sexpr.Q("F.Cu")], ["pts"] + [["xy", x, y] for x, y in ring]],
                                         indent=2))
        router = Router(board, Rules(board, None, None), critical.current_rules("N1", 2.0, 3.0))
        pours = Pours(router)
        router.guards = [pours]
        return router, pours

    def under_the_gap(self, y: float, x0: float) -> list:
        return [dict(self.WALL, start=(x0, y), end=(15.5, y))]

    def test_a_strip_thinner_than_the_minimum_width_beside_the_cut_is_gone(self):
        """A track under the gap leaves 0.13 mm of the pour between its clearance and the gap - where the outermost
        ring crosses. The cut itself touches no ring; KiCad fills no such strip, and the track is refused for it."""
        router, pours = self.fixture()
        with mock.patch("pcbx.improve.on", return_value=False):               # every switch off: the base state
            side = next(entry for entry in pours.squeeze.sides("N1") if entry["beside"] is not None)       # the pour's side
            self.assertEqual((side["name"], side["amps"], side["needs"]), ("another zone", 2.0, 3.0))
            saved = min(side["saved"].values())
            self.assertEqual(saved, side["saved"][0.6])
            found = pours.problems("WALL", self.under_the_gap(13.42, 13.70))
            self.assertEqual([problem["type"] for problem in found], ["pour_squeezed"])
            self.assertLess(found[0]["value"], saved - 0.05)
            self.assertIn("the fill that reaches another zone", found[0]["other"])
            # a strip of the zone's minimum width stays, and so does a track that is nowhere near
            self.assertEqual(pours.problems("WALL", self.under_the_gap(13.30, 13.72)), [])
            self.assertEqual(pours.problems("WALL", self.under_the_gap(13.40, 14.20)), [])

    def test_nothing_is_read_before_a_candidate_comes_near_a_guarded_side(self):
        router, pours = self.fixture()
        with mock.patch("pcbx.improve.on", return_value=False), \
                mock.patch.object(pours.squeeze, "_side_today", wraps=pours.squeeze._side_today) as read:
            self.assertEqual(pours.problems("WALL", [dict(self.WALL, start=(17.0, 13.4), end=(18.5, 13.4))]), [])     # far from every side
            read.assert_not_called()                                           # ... and no fill was read for it
            self.assertEqual(len(pours.problems("WALL", self.under_the_gap(13.42, 13.70))), 1)
            read.assert_called()

    def test_copper_that_lies_there_already_is_read_the_same_way_and_not_blamed_on_the_next_candidate(self):
        router, pours = self.fixture()
        with mock.patch("pcbx.improve.on", return_value=False):               # every switch off: the base state
            self.assertEqual(len(pours.problems("WALL", self.under_the_gap(13.42, 13.70))), 1)
            transaction = Transaction(router)
            transaction.lay(self.under_the_gap(13.42, 13.70))                  # laid all the same (as copper of an earlier stage)
            transaction.commit()
            side = next(entry for entry in pours.squeeze.sides("N1") if entry["beside"] is not None)
            self.assertEqual(pours.problems("WALL", self.under_the_gap(13.30, 13.72)), [])
            today = pours.squeeze._side_today(side)
            self.assertLess(min(today["now"].values()), min(side["saved"].values()) - 0.05)       # the strip is gone today

    def test_what_is_too_thin_beside_a_cut(self):
        import shapely
        from pcbx.route.power import Squeeze
        pour = shapely.box(13.0, 13.0, 19.3, 19.0)
        cut = shapely.Point(13.75, 15.0).buffer(0.51)                          # leaves 0.24 mm at the pour's edge x = 13
        gone = Squeeze._too_thin(pour, cut, 0.25)
        self.assertIsNotNone(gone)
        self.assertAlmostEqual(gone.bounds[0], 13.0, places=6)
        self.assertTrue(gone.bounds[1] < 15.0 < gone.bounds[3] and gone.bounds[2] < 13.26, gone.bounds)
        self.assertFalse(gone.intersects(cut.buffer(-0.001)))                  # (what the cut takes itself is not counted here)
        # the zone of the same net with the higher priority lies behind that edge: KiCad takes its area out LAST - no strip
        self.assertIsNone(Squeeze._too_thin(pour, cut, 0.25, beside=shapely.box(11.0, 14.0, 13.0, 16.0)))
        # a strip of 0.31 mm stays; a zone that fills everything (no minimum width) loses nothing beside a cut
        self.assertIsNone(Squeeze._too_thin(pour, shapely.Point(13.82, 15.0).buffer(0.51), 0.25))
        self.assertIsNone(Squeeze._too_thin(pour, cut, 0.0))
        # what copper on the board took already is not taken twice
        taken = shapely.box(12.9, 14.0, 13.3, 16.0)
        self.assertGreater(gone.intersection(taken).area, 0.9 * gone.area)
        again = Squeeze._too_thin(pour, cut, 0.25, removed=taken)
        self.assertTrue(again is None or again.intersection(taken).area < 1e-9)


class ThePoursAreReadAsTheJudgeWillReadThem(unittest.TestCase):
    """pcbx.route.run._read_as_the_judge with pcbx.route.power.narrower_on_the_fill and small_on_the_fill (B-303R): the
    fill KiCad made of the board with this run's copper is read with the judge's own functions against KiCad's fill of
    the input BEFORE the judge is asked, and the copper to blame goes with what then dangles. KiCad's fill has a
    stand-in here: the pour less the copper of other nets grown by the zone's clearance, and less what is then
    thinner than the zone's minimum width. 20 A on N1: every neck is far below the width of its current."""

    WALL = {"kind": "track", "net": "WALL", "layer": "F.Cu", "width": 0.2}
    NECK = [(11.7, 14.7), (14.0, 14.7), (14.0, 11.0), (19.3, 11.0), (19.3, 19.0), (14.0, 19.0), (14.0, 15.3), (11.7, 15.3)]
    SMALL = [(11.0, 14.0), (13.0, 14.0), (13.0, 16.0), (11.0, 16.0)]
    POUR = [(13.0, 13.0), (19.3, 13.0), (19.3, 13.85), (13.5, 13.85), (13.5, 16.1), (19.3, 16.1), (19.3, 19.0), (13.0, 19.0)]
    CURRENTS = {"nets": {"N1": {"amps": 20.0}}}

    def board_of_two_zones(self, pour_fill=None):
        """A small zone of N1 (priority 5, pad A) and the pour that reaches it through a band beside a gap (as above).
        `pour_fill`: the rings of the pour's fill (default: its outline - the fill of the input)."""
        from pcbx import sexpr
        from pcbx.tests import test_route_critical as critical
        self.addCleanup(shutil.rmtree, critical.TMP, True)
        board = critical.pads_board([("A", 12, 15, "N1"), ("C", 17, 17.5, "N1")])
        for outline, priority, fills in ((self.SMALL, 5, [self.SMALL]), (self.POUR, 0, pour_fill or [self.POUR])):
            zone = board.add_zone("N1", ["F.Cu"], list(outline), priority=priority, clearance=0.2, min_thickness=0.25, connect_pads="yes")
            for ring in fills:
                zone.node.append(sexpr.build(["filled_polygon", ["layer", sexpr.Q("F.Cu")], ["pts"] + [["xy", x, y] for x, y in ring]],
                                             indent=2))
        return board

    def as_kicad_fills(self, router, outline) -> list:
        """The stand-in for KiCad's fill of a zone: `outline` less every piece of the router's copper grown by the zone's
        clearance, and less what is then thinner than its minimum width. -> the rings of its parts"""
        import shapely
        from pcbx.route.power import Squeeze
        fill = shapely.Polygon(outline)
        for item in router.laid:
            fill = Squeeze._without(fill, item.shape.buffer(0.2), 0.25)
        parts = [part for part in getattr(fill, "geoms", [fill]) if part.geom_type == "Polygon" and part.area > 1e-6]
        self.assertFalse(any(len(part.interiors) for part in parts))          # (a hole would need KiCad's own way of writing it)
        return [[(round(x, 4), round(y, 4)) for x, y in list(part.exterior.coords)[:-1]] for part in parts]

    def one_pour(self):
        """Pad A in a lobe of a pour of N1 that reaches its body, and pad C, through a neck of 0.6 mm."""
        from pcbx.route.power import Pours
        from pcbx.tests import test_route_critical as critical
        self.addCleanup(shutil.rmtree, critical.TMP, True)
        board = critical.pads_board([("A", 12, 15, "N1"), ("C", 17, 15, "N1")])
        critical.filled_shape(board, "N1", "F.Cu", self.NECK)
        router = Router(board, Rules(board, None, None), critical.current_rules("N1", 20.0, 3.0))
        pours = Pours(router)
        router.guards = [pours]
        return router, pours

    @staticmethod
    def lay(router, start, end, net: str = "WALL") -> str:
        transaction = Transaction(router)                                  # laid past the guard: as copper the guard let pass
        transaction.lay([dict(ThePoursAreReadAsTheJudgeWillReadThem.WALL, net=net, start=start, end=end)])
        return transaction.commit()[0].uuid

    def test_a_junction_that_got_narrower_on_the_fill_is_found_and_the_copper_at_it_goes(self):
        """Two tracks of other nets over the pour's band. The one far from the small zone takes fill at no neck. The one
        beside the zone leaves a strip thinner than the minimum width: KiCad does not fill it, and less copper reaches
        the zone than on the input - 'fill at another zone', read on rings as the judge reads it."""
        from pcbx.board import Board
        from pcbx.route import power
        from pcbx.tests import test_route_critical as critical
        board = self.board_of_two_zones()
        router = Router(board, Rules(board, None, None), critical.current_rules("N1", 20.0, 3.0))
        folder = Path(board.path).parent
        before = {"filled_board": board.save(folder / "input_filled.kicad_pcb")}       # the fill of the input, as KiCad saved it
        reference = {(str(zone.uuid), "F.Cu"): zone.fill("F.Cu") for zone in Board.load(before["filled_board"]).copper_zones}

        def filled(name: str) -> Path:
            return self.board_of_two_zones(self.as_kicad_fills(router, self.POUR)).save(folder / name)

        def read(target: Path) -> dict:
            return power.narrower_on_the_fill(router, Board.load(target), reference, None, self.CURRENTS, None)
        self.assertEqual([str(zone.uuid) for zone in Board.load(filled("same.kicad_pcb")).copper_zones],
                         [str(zone.uuid) for zone in board.copper_zones])
        self.assertEqual(read(folder / "same.kicad_pcb"), {})                          # no copper of another net: nothing is narrower
        far = self.lay(router, (17.0, 13.4), (18.5, 13.4), net="GND")                  # takes fill, but none at a neck
        self.assertEqual(read(filled("far.kicad_pcb")), {})
        near = self.lay(router, (13.70, 13.42), (15.5, 13.42))                         # leaves a strip KiCad will not fill
        target = filled("near.kicad_pcb")
        found = read(target)
        self.assertEqual(sorted(found), ["N1"])
        self.assertEqual([(entry["neck"]["kind"], entry["ring"], entry["how"], [item.uuid for item in entry["items"]])
                          for entry in found["N1"]], [("fill at another zone", True, "took the copper", [near])])
        self.assertLess(found["N1"][0]["now"], found["N1"][0]["was"] - 0.05)
        self.assertIn("it squeezes the pour of N1: fill at another zone on F.Cu", found["N1"][0]["said"])
        run, state = mock.Mock(), {"asked": 0}
        taken = route_run._read_as_the_judge(run, router, router.board, target, before, None, self.CURRENTS, state)
        self.assertEqual((taken, [item.uuid for item in router.laid]), (1, [far]))    # what squeezes nothing stands
        self.assertEqual(state["pours"], ["N1"])
        self.assertEqual([(entry["items"], entry["nets"], entry["rules"]) for entry in state["taken_off"]], [(1, ["WALL"], ["HR-PWR-01"])])
        self.assertIn("it squeezes the pour of N1: fill at another zone", router.results["WALL"]["reasons"][0])
        # KiCad fills again, without the track: nothing is narrower, nothing more goes - the judge is asked
        self.assertEqual(route_run._read_as_the_judge(run, router, router.board, filled("again.kicad_pcb"), before, None,
                                                      self.CURRENTS, state), 0)
        self.assertEqual((len(state["taken_off"]), [item.uuid for item in router.laid]), (1, [far]))

    def test_the_fill_kicad_made_is_read_before_the_judge_is_asked(self):
        """pcbx.route.run._read_as_the_judge on a stand-in for KiCad's fill of the board with the track (the pour less the
        track and its clearance, as KiCad would save it): a track beside the neck, farther from pad A than the judge's
        rings reach - what reaches the pad is what it was, the WAY to it is 0.45 mm where it was 0.6 mm ('neck in the
        fill towards pad A.1', read from both ends). The track goes with its reason, the caller fills again; a second
        reading finds nothing."""
        import shapely
        from pcbx.board import Board
        from pcbx.route import power
        from pcbx.tests import test_route_critical as critical
        router, _pours = self.one_pour()
        folder = Path(router.board.path).parent
        before = {"filled_board": router.board.save(folder / "input_filled.kicad_pcb")}        # the fill of the input, as KiCad saved it
        beside = self.lay(router, (13.35, 14.55), (13.7, 14.55))
        cut = shapely.Polygon(self.NECK).difference(shapely.LineString([(13.35, 14.55), (13.7, 14.55)]).buffer(0.3))
        filled = critical.pads_board([("A", 12, 15, "N1"), ("C", 17, 15, "N1")])
        critical.filled_shape(filled, "N1", "F.Cu", [(round(x, 4), round(y, 4)) for x, y in list(cut.exterior.coords)[:-1]])
        target = filled.save(folder / "result_filled.kicad_pcb")
        self.assertEqual([str(zone.uuid) for zone in Board.load(target).copper_zones], [str(zone.uuid) for zone in router.board.copper_zones])
        currents = self.CURRENTS
        reference = {(str(zone.uuid), "F.Cu"): zone.fill("F.Cu") for zone in Board.load(before["filled_board"]).copper_zones}
        found = power.narrower_on_the_fill(router, Board.load(target), reference, None, currents, None)
        self.assertEqual(sorted(found), ["N1"])
        for entry in found["N1"]:
            self.assertEqual((entry["ring"], [item.uuid for item in entry["items"]]), (False, [beside]))
            self.assertTrue(entry["neck"]["kind"].startswith("neck in the fill towards pad"), entry["neck"]["kind"])
            self.assertEqual(entry["how"], "lies across the way")                     # (named by the judge's own search)
        self.assertAlmostEqual(found["N1"][0]["was"], 0.6, delta=0.01)
        self.assertLess(found["N1"][0]["now"], 0.5)
        self.assertEqual(power.narrower_on_the_fill(router, Board.load(target), reference, None, currents, None, nets={"GND"}), {})
        run, state = mock.Mock(), {"asked": 0}
        taken = route_run._read_as_the_judge(run, router, router.board, target, before, None, currents, state)
        self.assertEqual((taken, router.laid, state["pours"]), (1, [], ["N1"]))
        self.assertEqual([(entry["round"], entry["items"], entry["nets"], entry["rules"]) for entry in state["taken_off"]],
                         [(0, 1, ["WALL"], ["HR-PWR-01"])])
        self.assertTrue(state["taken_off"][0]["by"].startswith("read before the judge was asked"), state["taken_off"][0]["by"])
        self.assertIn("it squeezes the pour of N1: neck in the fill towards pad", router.results["WALL"]["reasons"][0])
        run.deviation.assert_called_once()
        # the fill of the input read against itself: nothing is narrower, nothing is taken off, the judge is asked
        self.assertEqual(route_run._read_as_the_judge(run, router, router.board, Path(before["filled_board"]), before, None, currents, state), 0)
        self.assertEqual(len(state["taken_off"]), 1)

    def test_copper_of_the_run_that_is_too_small_for_its_current_is_read_on_that_fill_too(self):
        """HR-PWR-01 (a): a track of 0.2 mm of N1 from pad A round the neck into the pour's body is a second way beside
        the pour - the judge reads the net's 20 A for it. Read on the filled board before the judge is asked, it goes,
        and the net is not laid the same way again."""
        from pcbx.board import Board
        from pcbx.route import power
        router, _pours = self.one_pour()
        folder = Path(router.board.path).parent
        before = {"filled_board": router.board.save(folder / "input_filled.kicad_pcb")}
        transaction = Transaction(router)
        transaction.lay([{"kind": "track", "net": "N1", "layer": "F.Cu", "start": start, "end": end, "width": 0.2}
                         for start, end in (((12.0, 15.0), (12.0, 17.5)), ((12.0, 17.5), (15.0, 17.5)))])
        own = {item.uuid for item in transaction.commit()}
        target = router.board.save(folder / "result_filled.kicad_pcb")
        currents = self.CURRENTS
        found = power.small_on_the_fill(router, power.judge_context(Board.load(target), None, currents, None))
        self.assertEqual(sorted(found), ["N1"])
        self.assertTrue({item.uuid for entry in found["N1"] for item in entry["items"]} <= own)
        self.assertIn("for 20 A", found["N1"][0]["said"])
        run, state = mock.Mock(), {"asked": 0}
        taken = route_run._read_as_the_judge(run, router, router.board, target, before, None, currents, state)
        self.assertEqual((taken, router.laid), (2, []))                               # the named piece and what then dangles
        self.assertEqual(state["refused_for_current"], {"N1"})
        self.assertEqual(state["taken_off"][0]["rules"], ["HR-PWR-01"])
        self.assertIn("its own copper is too small for the current the judge reads", router.results["N1"]["reasons"][0])

    def test_a_pour_with_more_copper_than_its_current_needs_loses_nothing_and_a_board_without_a_pour_is_not_read(self):
        """0.5 A need 0.2 mm: a track that cuts the pour between the two pads from its upper edge leaves a way of 0.5 mm -
        narrower than on the input, and wide enough: no neck is below the width of its current, nothing is to blame.
        A board whose input has no zone fill of a net with a current is read once (`pours` is empty) and never again."""
        import shapely
        from pcbx.board import Board
        from pcbx.route import power
        from pcbx.tests import test_route_critical as critical
        self.addCleanup(shutil.rmtree, critical.TMP, True)
        pads = [("A", 12, 15, "N1"), ("C", 17, 15, "N1")]
        box = (10.7, 10.7, 19.3, 19.3)
        board = critical.pads_board(pads)
        critical.filled_zone(board, "N1", "F.Cu", box)
        router = Router(board, Rules(board, None, None), critical.current_rules("N1", 0.5, 0.2))
        folder = Path(board.path).parent
        before = {"filled_board": board.save(folder / "input_filled.kicad_pcb")}
        wall = self.lay(router, (14.5, 10.5), (14.5, 18.5))
        cut = shapely.box(*box).difference(shapely.LineString([(14.5, 10.5), (14.5, 18.5)]).buffer(0.3))
        self.assertEqual((cut.geom_type, len(cut.interiors)), ("Polygon", 0))
        filled = critical.pads_board(pads)
        critical.filled_shape(filled, "N1", "F.Cu", [(round(x, 4), round(y, 4)) for x, y in list(cut.exterior.coords)[:-1]])
        target = filled.save(folder / "result_filled.kicad_pcb")
        currents = {"nets": {"N1": {"amps": 0.5}}}
        reference = {(str(zone.uuid), "F.Cu"): zone.fill("F.Cu") for zone in Board.load(before["filled_board"]).copper_zones}
        self.assertEqual(sorted(reference), [(str(zone.uuid), "F.Cu") for zone in Board.load(target).copper_zones])
        self.assertEqual(power.narrower_on_the_fill(router, Board.load(target), reference, None, currents, None), {})
        run, state = mock.Mock(), {"asked": 0}
        self.assertEqual(route_run._read_as_the_judge(run, router, router.board, target, before, None, currents, state), 0)
        self.assertEqual(([item.uuid for item in router.laid], state["pours"], "taken_off" in state), ([wall], ["N1"], False))
        # no zone fill of a net with a current on the input: found at the first reading, and the board is not loaded again
        bare = critical.pads_board(pads)
        plain = Router(bare, Rules(bare, None, None), critical.current_rules("N1", 0.5, 0.2))
        self.lay(plain, (14.5, 10.5), (14.5, 18.5))
        before = {"filled_board": bare.save(Path(bare.path).parent / "input_filled.kicad_pcb")}
        run, state = mock.Mock(), {"asked": 0}
        self.assertEqual(route_run._read_as_the_judge(run, plain, bare, Path(bare.path), before, None, currents, state), 0)
        self.assertEqual(state["pours"], [])
        with mock.patch("pcbx.route.run.Board.load", side_effect=AssertionError("the board is read again")):
            self.assertEqual(route_run._read_as_the_judge(run, plain, bare, Path(bare.path), before, None, currents, state), 0)
        run.log.assert_not_called()


if __name__ == "__main__":
    unittest.main()
