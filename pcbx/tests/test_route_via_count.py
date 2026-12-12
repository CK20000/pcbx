"""
B-327 (switch L-736) - at a layer change the search asks the via count for the current BEHIND the connection, as the
judge reads it: pcbx.route.core.Router.current_behind and route_net.

rules.json gives a net `via.amps_per_via`, and `Router.vias_needed(net)` - asked without a current - says how many
vias the NET's whole current needs at one layer change. The search lays single vias, so a net whose whole current
needs a group stays on its layers altogether (public_motormonster, 2026-12-01: single vias of 3.5 A nets were laid,
refused and taken off). But the judge reads a via that is the only way between two pieces of a net with the smaller
of the two sums of pad currents on its sides (pcbx.checker.checks_current, N-011): BUILDER-B's reading of K-501
(tmp/builder-b/b326/measure_note.md) - 97 connections on 8 rows stay open for their via count, and ONE class via
carries the current behind 52 of them (automation.route: 19 of 19, 0 to 0.05 A behind a count asked for 2 A).
Tested here, on real boards with a real router (no KiCad):
  * current_behind, clause by clause: the smaller of the two sides; a pad without an entry counts with the net's
    current; the pads of one part count once, with the largest of them; never above the net's current;
  * a wall across F.Cu, the only way round it the other side, a net of 2.5 A (three vias at one layer change): with
    the switch the pad behind the wall that draws 0.02 A is reached with single vias - on the tree's file it stays
    open; a pad that draws the net's current stays open as before; without the switch nothing changes, and the
    switch is asked only where the net's whole current needs a group;
  * HR-PWR-01 is not weakened: the reading MOVES when more copper comes to hang behind the via, and the net is read
    again with the judge's own graph when its connections are laid (pcbx.route.power.fit_to_the_judge) - a layer
    change that then has fewer vias than its current needs goes with its piece, the connection is open with E11 as
    its reason. The judge's own count stays the last word.
"""
import shutil
import unittest
import uuid
from pathlib import Path
from unittest import mock

from pcbx.board import Board
from pcbx.designrules import Rules
from pcbx.route.core import Router

ROOT = Path(__file__).resolve().parents[2]
TMP = ROOT / "tmp" / "builder" / f"test_via_count_{uuid.uuid4().hex[:8]}"

HEAD = """(kicad_pcb
	(version 20241229)
	(generator "pcbnew")
	(generator_version "9.0")
	(general (thickness 1.6) (legacy_teardrops no))
	(paper "A4")
	(layers
		(0 "F.Cu" signal)
		(2 "B.Cu" signal)
		(25 "Edge.Cuts" user)
		(27 "Margin" user)
		(31 "F.CrtYd" user "F.Courtyard")
		(35 "F.Fab" user)
	)
	(setup (pad_to_mask_clearance 0))
	(net 0 "")
	(net 1 "A")
	(net 2 "WALL")
"""
NETS = {"A": 1, "WALL": 2}


def tearDownModule():
    shutil.rmtree(TMP, ignore_errors=True)


def board_of(parts, name: str = "wall") -> Board:
    """A 10 x 10 mm two-layer board (corner 10, 10). `parts`: (ref, x, y, [(pad number, dx, net), ...]) - 0.6 mm SMD pads on
    F.Cu; and a wall of another net across F.Cu at x = 15, so that the only way from left to right is the other side."""
    text = HEAD
    for number, (ref, x, y, pads) in enumerate(parts):
        tail = f"{number:02d}"
        text += f"""	(footprint "T:P" (layer "F.Cu") (uuid "00000000-0000-4000-8000-0000000000{tail}") (at {x} {y})
		(property "Reference" "{ref}" (at 0 -1 0) (layer "F.Fab") (uuid "00000000-0000-4000-8000-0000000001{tail}") (effects (font (size 1 1) (thickness 0.15))))
		(property "Value" "P" (at 0 1 0) (layer "F.Fab") (uuid "00000000-0000-4000-8000-0000000002{tail}") (effects (font (size 1 1) (thickness 0.15))))
		(attr smd)
"""
        for index, (pad, dx, net) in enumerate(pads):
            text += (f'		(pad "{pad}" smd rect (at {dx} 0) (size 0.6 0.6) (layers "F.Cu") (net {NETS[net]} "{net}") '
                     f'(uuid "00000000-0000-4000-8000-00000000{index + 3:02d}{tail}"))\n')
        text += "	)\n"
    text += """	(gr_rect (start 10 10) (end 20 20) (stroke (width 0.1) (type solid)) (fill no) (layer "Edge.Cuts") (uuid "00000000-0000-4000-8000-000000000999"))
)
"""
    folder = TMP / f"{name}_{uuid.uuid4().hex[:6]}"
    folder.mkdir(parents=True)
    path = folder / "tiny.kicad_pcb"
    path.write_text(text, encoding="utf-8")
    board = Board.load(path)
    board.seed_uuids(0)
    board.add_track("WALL", "F.Cu", (15.0, 10.7), (15.0, 19.3), 0.2)
    return board


def rules_of(amps: float, pad_amps: dict, per_via: float = 1.0) -> dict:
    """rules.json as far as the router and the judge's graph read it for the net A: 0.2 mm carries the whole current on
    every layer (the widths are not the matter here), one class via carries `per_via` A."""
    layers = ("F.Cu", "B.Cu")
    inputs = {"project_min_mm": 0.2, "project_width_mm": 0.2, "dt_k": 10.0, "t_cu_um": 35.0, "board_mm": 1.6, "plane_area_in2": None,
              "plane_dist_mm": None, "mode": "revised"}
    return {"nets": {"A": {"class": "power_rail", "amps": amps, "pad_amps": dict(pad_amps), "clearance_mm": 0.2,
                           "width_mm": {name: 0.2 for name in layers}, "width_min_mm": {name: 0.2 for name in layers},
                           "stub_width_mm": {name: 0.2 for name in layers}, "width_inputs": {name: dict(inputs) for name in layers},
                           "neck": {}, "via": {"diameter": 0.6, "drill": 0.3, "count": 1, "amps_per_via": per_via},
                           "layers_allowed": list(layers)}}}


def router_of(parts, amps: float, pad_amps: dict) -> Router:
    board = board_of(parts)
    return Router(board, Rules(board, None, None), rules_of(amps, pad_amps))


def switch(on: bool):
    return mock.patch("pcbx.improve.on", side_effect=lambda change: on and change == "L-736")


LEFT = ("P1", 12, 15, [("1", 0, "A")])
RIGHT = ("P2", 18, 15, [("1", 0, "A")])


class TheCurrentBehindAConnection(unittest.TestCase):
    """Accept (1), clause by clause - as pcbx.checker.checks_current sums the pads on the two sides of a bridge."""

    def setUp(self):
        self.router = router_of([LEFT, RIGHT, ("P3", 18, 17.5, [("1", 0, "A")]), ("U1", 12, 12, [("1", 0, "A"), ("2", 1.2, "A")])],
                                2.5, {"P2.1": 0.02, "P3.1": 1.5, "U1.1": 0.3, "U1.2": 0.5})
        self.pad = {pad.name: pad for pad in self.router.board.net_pads()["A"]}

    def behind(self, here, there):
        return self.router.current_behind("A", [self.pad[name] for name in here], [self.pad[name] for name in there])

    def test_the_smaller_of_the_two_sums_of_pad_currents(self):
        self.assertAlmostEqual(self.behind(["P2.1"], ["P3.1", "U1.2"]), 0.02)
        self.assertAlmostEqual(self.behind(["P3.1", "U1.2"], ["P2.1"]), 0.02)           # whichever side is asked first
        self.assertAlmostEqual(self.behind(["P2.1", "P3.1"], ["U1.2"]), 0.5)
        self.assertEqual(self.router.vias_needed("A", self.behind(["P2.1"], ["P3.1"])), 1)
        self.assertEqual(self.router.vias_needed("A", self.behind(["P3.1"], ["P1.1"])), 2)

    def test_a_pad_without_an_entry_counts_with_the_nets_current(self):
        self.assertAlmostEqual(self.behind(["P1.1"], ["P3.1"]), 1.5)                    # P1.1 has no entry: 2.5 A on its side
        self.assertAlmostEqual(self.behind(["P1.1"], ["P1.1"]), 2.5)

    def test_the_pads_of_one_part_count_once_with_the_largest_of_them(self):
        self.assertAlmostEqual(self.behind(["U1.1", "U1.2"], ["P3.1"]), 0.5)            # not 0.8
        self.assertAlmostEqual(self.behind(["U1.1", "U1.2", "P2.1"], ["P3.1"]), 0.52)

    def test_never_above_the_nets_current(self):
        self.router.rules_json["nets"]["A"]["pad_amps"].update({"P1.1": 2.0, "P3.1": 2.0, "U1.2": 2.0})
        self.assertAlmostEqual(self.behind(["P1.1", "P3.1"], ["U1.2", "P3.1"]), 2.5)    # 4.0 A on either side, the net carries 2.5
        self.router.rules_json["nets"]["A"]["amps"] = 0.0
        self.assertIsNone(self.behind(["P1.1"], ["P3.1"]))                              # a net without a current


class ALayerChangeForTheCurrentBehindIt(unittest.TestCase):
    def vias(self, router) -> list:
        return [item for item in router.laid if type(item).__name__ == "Via"]

    def test_a_pad_that_draws_little_is_reached_with_single_vias(self):
        """On the tree's file this fails: the net's whole current needs three vias, the net stays on its layer."""
        router = router_of([LEFT, RIGHT], 2.5, {"P2.1": 0.02})
        self.assertEqual(router.vias_needed("A"), 3)
        lines = []
        router.log = lines.append
        with switch(True):
            result = router.route_net("A")
        self.assertEqual((result["routed"], result["open"], result["reasons"]), (1, 0, []))
        self.assertEqual(len(self.vias(router)), 2)                                     # down and up again, one via each
        self.assertEqual(result["for_the_current_behind"], 1)
        self.assertIn("1 with a layer change for the current behind it (L-736)", lines[-1])

    def test_without_the_switch_the_net_stays_on_its_layer_as_before(self):
        router = router_of([LEFT, RIGHT], 2.5, {"P2.1": 0.02})
        with switch(False) as asked:
            result = router.route_net("A")
        self.assertEqual((result["routed"], result["open"]), (0, 1))
        self.assertIn("its current needs 3 vias at one", result["reasons"][0])
        self.assertEqual(router.laid, [])
        self.assertNotIn("for_the_current_behind", result)
        self.assertIn("L-736", [call.args[0] for call in asked.call_args_list])         # asked: the net's current needs a group

    def test_a_pad_that_draws_the_nets_current_stays_open_with_the_switch_too(self):
        router = router_of([LEFT, RIGHT], 2.5, {})                                      # no entry: 2.5 A behind either end
        with switch(True):
            result = router.route_net("A")
        self.assertEqual((result["routed"], result["open"]), (0, 1))
        self.assertIn("its current needs 3 vias at one", result["reasons"][0])
        self.assertEqual(router.laid, [])

    def test_the_switch_is_not_asked_where_one_via_carries_the_net(self):
        router = router_of([LEFT, RIGHT], 0.5, {})
        with switch(True) as asked:
            result = router.route_net("A")
        self.assertEqual((result["routed"], result["open"]), (1, 0))
        asked_for = [call.args[0] for call in asked.call_args_list]
        self.assertNotIn("L-736", asked_for)
        self.assertNotIn("for_the_current_behind", result)

    def test_the_reading_moves_and_the_net_is_read_again_before_the_judge(self):
        """Accept (2): P2 (0.02 A) is reached with single vias; then P3 (2.2 A), on P2's side of the wall, is joined to
        P2 without a layer change - and now 2.22 A stand behind the layer change. The net is read again with the
        judge's own graph when its connections are laid: fewer vias than three (E11) - it goes with its piece."""
        router = router_of([LEFT, RIGHT, ("P3", 18, 17.5, [("1", 0, "A")])], 2.5, {"P2.1": 0.02, "P3.1": 2.2})
        with switch(True):
            result = router.route_net("A")
        self.assertEqual(result["for_the_current_behind"], 1)                           # it was laid ...
        self.assertEqual(self.vias(router), [])                                         # ... and went again: nothing against HR-PWR-01
        self.assertEqual((result["routed"], result["open"]), (1, 1))                    # P2 - P3 stays, on one layer
        self.assertTrue(any("3 are needed (E11)" in reason and "2.22 A" in reason for reason in result["reasons"]), result["reasons"])
        self.assertEqual({item.layer for item in router.laid}, {"F.Cu"})


if __name__ == "__main__":
    unittest.main()
