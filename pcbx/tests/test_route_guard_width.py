"""
B-411 (F4-4; v1's B-369 / L-765, written there and never run; switch V2-GUARD-WIDTH) - the OWN router's guard under a
fast track is as wide as the plane's own cut: pcbx.route.core.Router.guard_reference.

A fast net (clock_crystal, high_speed, diff_pair) runs only over the ground copper of its layer's reference layer, and
what it was laid over is kept whole: on the reference layer the track's own shape becomes copper of its net in the
fields, and a track or a via of another net keeps its clearance from it (HR-SI-02). That clearance is the other NET's.
KiCad's fill pulls back from that net's copper by the ZONE's clearance and drops what is narrower than the zone's
minimum thickness - `need_reference` reads both as `ring`, and `_unreferenced` holds the fast net itself to it. So
copper laid AFTER a fast net could stand in the band between the two and take the reference from under it:

  * video_4layer (BUILDER-B's probe, 2026-12-06): a via of 0.89 mm, 0.445 + 0.2 + 0.1 = 0.745 mm beside a fast track,
    is allowed - and its hole in the plane (0.445 + 0.4) reaches 0.845 mm. Both flow rows of that day lost
    /graphic/CLK10MHz at their last judgement (4.15 and 4.80 mm without reference where 3.56 mm are allowed);
  * automation.route (K-504): 'PH1: 8.39 mm without reference where 2.91 mm are allowed' behind the supplies, 68 items of
    six fast nets taken off at the first judgement, 87 of seven nets at the last; 28 of its 62 open connections name it.

The fixture: a 10 x 10 mm four-layer board; the fast net A lies on F.Cu from (11.5, 15) to (18.5, 15), 0.2 mm wide; the
ground plane of net G on In1.Cu is the reference of F.Cu - zone clearance 0.4 mm, minimum thickness 0.25 mm, so `ring` is
0.525 mm; every net's clearance is 0.2 mm (KiCad's default class); a via of net B is 0.89 / 0.4 mm. With the switch the
guard's radius is 0.1 + (0.525 - 0.2) = 0.425 mm: the centre of a via of B keeps 0.425 + 0.2 + 0.445 = 1.07 mm from the
track's centre line (the plane's hole ends 0.225 mm from it: the track's half width and half the minimum thickness), a
track of B on the reference layer 0.425 + 0.2 + 0.1 = 0.725 mm (its copper 0.525 mm from the track's shadow).

RED on the file before the change: the first three tests of the class. No KiCad is needed. (v1's file asked that the
switch be the ONLY one asked; the router's index asks switches of its own when it is built, so the tests here count
how often THIS switch was asked.)
"""
import shutil
import unittest
import uuid
from unittest import mock

from pcbx import sexpr
from pcbx.board import Board
from pcbx.designrules import Rules
from pcbx.route.core import Router
from pcbx.tests import test_route_core
from pcbx.tests.test_route_core import FOUR_LAYERS, HEAD_FOUR_LAYERS

TMP = test_route_core.ROOT / "tmp" / "builder" / f"test_guard_width_{uuid.uuid4().hex[:8]}"
SWITCH = "V2-GUARD-WIDTH"
VIA = (0.89, 0.4)
CLASSES = {"nets": {"A": {"class": "high_speed"}, "B": {"class": "slow_digital"}, "G": {"class": "gnd"}}, "ground_nets": ["G"]}
PLAN = {"layers": [{"name": "F.Cu", "role": "signal", "reference": "In1.Cu"}, {"name": "In1.Cu", "role": "gnd_plane"},
                   {"name": "In2.Cu", "role": "signal"}, {"name": "B.Cu", "role": "signal"}],
        "reference_layers": ["In1.Cu"], "supply_nets": []}
RULES = {"nets": {net: {"class": CLASSES["nets"][net]["class"], "clearance_mm": 0.2,
                        "width_mm": {name: 0.2 for name in FOUR_LAYERS}, "width_min_mm": {name: 0.2 for name in FOUR_LAYERS},
                        "via": {"diameter": VIA[0], "drill": VIA[1], "count": 1}, "layers_allowed": list(FOUR_LAYERS)}
                  for net in ("A", "B")}}


def tearDownModule():
    shutil.rmtree(TMP, ignore_errors=True)


def board_with_a_plane(zone_clearance: float = 0.4, min_thickness: float = 0.25) -> Board:
    """The fixture of the module text: two pads of A and two of B on F.Cu, the plane of G on In1.Cu with its fill written
    into the file as KiCad would save it (the fields read a fill without KiCad), A's track laid."""
    text = HEAD_FOUR_LAYERS
    for number, (ref, x, y, net, net_number) in enumerate((("P1", 11.5, 15.0, "A", 1), ("P2", 18.5, 15.0, "A", 1),
                                                           ("P3", 11.5, 11.5, "B", 3), ("P4", 18.5, 18.5, "B", 3))):
        tail = f"{number:02d}"
        text += f"""	(footprint "T:P" (layer "F.Cu") (uuid "00000000-0000-4000-8000-0000000000{tail}") (at {x} {y})
		(property "Reference" "{ref}" (at 0 -1 0) (layer "F.Fab") (uuid "00000000-0000-4000-8000-0000000001{tail}") (effects (font (size 1 1) (thickness 0.15))))
		(property "Value" "P" (at 0 1 0) (layer "F.Fab") (uuid "00000000-0000-4000-8000-0000000002{tail}") (effects (font (size 1 1) (thickness 0.15))))
		(attr smd)
		(pad "1" smd rect (at 0 0) (size 0.4 0.4) (layers "F.Cu") (net {net_number} "{net}") (uuid "00000000-0000-4000-8000-0000000003{tail}"))
	)
"""
    text += """	(gr_rect (start 10 10) (end 20 20) (stroke (width 0.1) (type solid)) (fill no) (layer "Edge.Cuts") (uuid "00000000-0000-4000-8000-000000000999"))
)
"""
    folder = TMP / f"plane_{uuid.uuid4().hex[:6]}"
    folder.mkdir(parents=True)
    path = folder / "plane.kicad_pcb"
    path.write_text(text, encoding="utf-8")
    board = Board.load(path)
    board.seed_uuids(0)
    ring = [(10.5, 10.5), (19.5, 10.5), (19.5, 19.5), (10.5, 19.5)]
    zone = board.add_zone("G", ["In1.Cu"], ring, clearance=zone_clearance, min_thickness=min_thickness)
    zone.node.append(sexpr.build(["filled_polygon", ["layer", sexpr.Q("In1.Cu")], ["pts"] + [["xy", x, y] for x, y in ring]], indent=2))
    board.add_track("A", "F.Cu", (11.5, 15.0), (18.5, 15.0), 0.2)
    return board


class TheGuardUnderAFastTrack(unittest.TestCase):
    def router(self, on: bool = True, guarded: bool = True, **zone):
        """The router on the fixture, the fast track guarded as pcbx.route.critical guards what it lays."""
        board = board_with_a_plane(**zone)
        self.asked = []

        def switch(change: str) -> bool:
            self.asked.append(change)
            return on and change == SWITCH

        with mock.patch("pcbx.improve.on", side_effect=switch):
            router = Router(board, Rules(board, None, None), RULES, PLAN)
            self.assertEqual(router.need_reference(CLASSES), 1)
            self.assertEqual(sorted(router._reference_fill), [0])          # F.Cu has reference copper: the plane of G
            self.assertAlmostEqual(router._reference_fill[0][1], float(zone.get("zone_clearance", 0.4))
                                   + float(zone.get("min_thickness", 0.25)) / 2.0, places=6)
            if guarded:
                self.assertEqual(router.guard_reference(list(board.tracks)), 1)
        return router

    def via(self, router, beside: float, net: str = "B") -> bool:
        """May the centre of a via of `net` stand `beside` mm from the fast track's centre line (at x = 15)?"""
        ix, iy = router.grid.cell(15.0, 15.0 + beside)
        return bool(router.fields.via_ok(net, VIA[0], VIA[1], 0.2)[iy, ix])

    def track(self, router, beside: float, net: str = "B") -> bool:
        """May the centre line of a 0.2 mm track of `net` run on the REFERENCE layer `beside` mm from the fast track's?"""
        ix, iy = router.grid.cell(15.0, 15.0 + beside)
        return bool(router.fields.passable(net, 0.1, 0.2)[router.fields.layer_index["In1.Cu"]][iy, ix])

    # ------------------------------------------------------------------ the change (red on the file before it)
    def test_a_via_beside_a_fast_track_keeps_the_planes_own_cut_from_it(self):
        router = self.router()
        self.assertFalse(self.via(router, 0.75))             # 0.745 mm is what the net's clearance alone asks: its hole in the
        self.assertFalse(self.via(router, 0.95))             # plane (0.445 + 0.4 = 0.845 mm) would reach under the track
        self.assertFalse(self.via(router, 1.05))             # 1.07 mm: the hole ends half the minimum thickness beside the track
        self.assertTrue(self.via(router, 1.10))
        self.assertFalse(self.via(router, -0.75))            # ... on both sides
        self.assertTrue(self.via(router, -1.10))
        self.assertEqual(self.asked.count(SWITCH), 1)        # asked once: where a fast track is guarded and the ring is the wider

    def test_a_track_of_another_net_on_the_reference_layer_keeps_it_too(self):
        router = self.router()
        self.assertFalse(self.track(router, 0.45))           # its net's clearance alone: 0.1 + 0.2 + 0.1 = 0.4 mm
        self.assertFalse(self.track(router, 0.70))
        self.assertTrue(self.track(router, 0.75))            # 0.725 mm: its copper 0.525 mm (`ring`) from the track's shadow

    def test_the_guard_is_as_wide_on_every_router_that_is_built_again(self):
        router = self.router()
        again = Router(router.board, Rules(router.board, None, None), RULES, PLAN)     # as pcbx.route.run._router_on does
        with mock.patch("pcbx.improve.on", side_effect=lambda change: change == SWITCH):
            again.need_reference(CLASSES)
            again.guard_reference(list(again.board.tracks))
        self.assertFalse(self.via(again, 1.05))
        self.assertTrue(self.via(again, 1.10))

    # ------------------------------------------------------------------ what stays as it was (green before the change too)
    def test_with_the_switch_off_the_guard_is_the_tracks_own_shape(self):
        router = self.router(on=False)
        self.assertFalse(self.via(router, 0.70))
        self.assertTrue(self.via(router, 0.75))              # the flaw the switch is for: allowed, and the plane is cut under the track
        self.assertFalse(self.track(router, 0.35))
        self.assertTrue(self.track(router, 0.45))            # 0.1 + 0.2 + 0.1 = 0.4 mm: its net's clearance from the shadow

    def test_the_fast_net_itself_and_a_board_without_the_difference_are_what_they_were(self):
        router = self.router()
        self.assertTrue(self.via(router, 0.5, net="A"))      # the net's own copper is no obstacle to it
        narrow = self.router(zone_clearance=0.1, min_thickness=0.1)      # ring 0.15 mm, below the class's 0.2: nothing to add
        self.assertNotIn(SWITCH, self.asked)                 # ... and the switch is not asked
        self.assertTrue(self.via(narrow, 0.75))
        bare = self.router(guarded=False)                    # no fast track was guarded: the switch was not asked, and
        self.assertNotIn(SWITCH, self.asked)                 # nothing of the fast net lies on the reference layer
        self.assertTrue(self.track(bare, 0.0))


if __name__ == "__main__":
    unittest.main()
