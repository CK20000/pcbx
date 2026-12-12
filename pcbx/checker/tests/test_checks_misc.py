"""
Tests of the checks E13, E14, E15, E16 (task K-208; definitions: ACCEPTANCE.md section 6).

On the owner's H743 (Rev B = boards/h743_fc, Rev A = the checkpoint before_revB_2026-11-28):
    CASE-040  layer changes without a ground via within 1 mm, counted per net class; the two moved nets
    REV_B_LOG 2a: pour clearance 0.12 -> 0.20 mm on F, B and In2, all islands removed
    LAYOUT_NOTES.md:313/325: 2.8 mm of 0.10 - 0.12 mm track in 6 pieces, each below 2 mm
The small cases work on the generated board synth_g4_6layer without its routing (no KiCad is started).
"""
from __future__ import annotations

import math
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

import numpy as np                                                # noqa: E402

from pcbx.board import Board                                      # noqa: E402
from pcbx.checker import checks_misc as cm                        # noqa: E402
from pcbx.checker.context import Context                          # noqa: E402

FIXTURES = Path(__file__).resolve().parent / "fixtures"
G4 = ROOT / "boards" / "synth_g4_6layer" / "synth_g4_6layer.kicad_pcb"
REV_B = ROOT / "boards" / "h743_fc" / "H743_FC.kicad_pcb"
REV_A = ROOT / "boards" / "h743_fc_checkpoints" / "before_revB_2026-11-28" / "H743_FC.kicad_pcb"
G4_NETS = {"+3V3": "power_rail", "+5V": "power_rail", "GND": "gnd", "/ADC_IN1": "analog", "/AIN1": "analog",
           "/BOOT0": "slow_digital", "/LED_GREEN": "slow_digital", "/LED_RED": "slow_digital", "/NRST": "slow_digital",
           "Net-(D1-A)": "slow_digital", "Net-(D2-A)": "slow_digital"}


class FixedRules:
    """Rules in force for a test: one preferred width and one minimum for every net."""

    def __init__(self, width: float, minimum: float, clearance: float = 0.2):
        self.width, self.minimum, self.clearance_mm = width, minimum, clearance

    def for_net(self, net, layer=None):
        return type("NetRules", (), {"track_width": self.width, "track_width_min": self.minimum,
                                     "clearance": self.clearance_mm})()


def bench(planes=("In1.Cu",), opens=None, net_classes=None, reference=None, rules=None) -> Context:
    board = Board.load(G4)
    board.strip_routing()
    nets = dict(G4_NETS)
    nets.update(net_classes or {})
    classes = {"schema": 1, "nets": {net: {"class": name} for net, name in nets.items()}, "ground_nets": ["GND"]}
    context = Context(G4, board=board, classes=classes, planes=list(planes), reference=reference,
                      drc={"unconnected_by_net": opens or {}})
    if rules is not None:
        context._rules = rules
    return context


def route(context: Context, net: str, points, width: float = 0.2, layer: str = "F.Cu") -> float:
    length = 0.0
    for start, end in zip(points, points[1:]):
        context.board.add_track(net, layer, tuple(start), tuple(end), width)
        length += math.dist(start, end)
    return length


def ring(x0: float, y0: float, x1: float, y1: float) -> list:
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


def pour(context: Context, layer: str, rings) -> object:
    """Give the ground zone of a layer a fill (KiCad's saved pieces) without running KiCad."""
    zone = next(zone for zone in context.board.copper_zones if zone.net == "GND" and layer in zone.layers)
    zone._fills = {layer: list(rings)}
    return zone


def item(check: dict, name: str) -> dict:
    return next(entry for entry in check["items"] if entry["item"] == name)


def names(check: dict) -> list:
    return [entry["item"] for entry in check["items"]]


# ============================================================================================ E13
class GroundPours(unittest.TestCase):
    BOARD = ring(101.0, 81.0, 159.0, 124.0)

    def test_only_pours_on_layers_with_signal_tracks_are_items(self):
        context = bench()
        pour(context, "B.Cu", [self.BOARD])
        self.assertEqual(cm.check_e13(context)["items"], [])                  # no signal track anywhere
        route(context, "+5V", [(110.0, 85.0), (120.0, 85.0)], layer="B.Cu")
        self.assertEqual(cm.check_e13(context)["items"], [])                  # a supply track is no signal
        route(context, "/NRST", [(110.0, 87.0), (120.0, 87.0)], layer="B.Cu")
        check = cm.check_e13(context)
        self.assertEqual(names(check), ["GND pour @ B.Cu clearance", "GND pour @ B.Cu islands", "GND pour @ B.Cu stitching"])
        self.assertEqual(check["signal_layers"], ["B.Cu"])

    def test_clearance_islands_and_the_farthest_point_of_the_fill(self):
        context = bench()
        route(context, "/NRST", [(110.0, 87.0), (120.0, 87.0)], layer="B.Cu")
        zone = pour(context, "B.Cu", [self.BOARD])
        context.board.add_via("GND", (130.0, 100.0), 0.6, 0.3)
        check = cm.check_e13(context)
        self.assertEqual(item(check, "GND pour @ B.Cu clearance")["value"], 0.3)          # the generator's zone
        self.assertTrue(item(check, "GND pour @ B.Cu clearance")["pass"])
        self.assertEqual(item(check, "GND pour @ B.Cu islands")["value"], 0)
        # anchors of the fill: the via and the two plated pads of the terminals (J1.2, J2.2); the farthest grid
        # point is the corner (159, 124)
        anchors = np.array([(130.0, 100.0), (106.0, 93.0), (106.0, 113.0)])
        xs, ys = np.meshgrid(np.arange(101.0, 159.5, 1.0), np.arange(81.0, 124.5, 1.0))
        distance = np.hypot(xs[..., None] - anchors[:, 0], ys[..., None] - anchors[:, 1]).min(axis=-1)
        stitching = item(check, "GND pour @ B.Cu stitching")
        self.assertAlmostEqual(stitching["value"], float(distance.max()), delta=0.01)
        self.assertAlmostEqual(stitching["value"], math.hypot(159.0 - 130.0, 124.0 - 100.0), delta=0.01)
        self.assertGreater(stitching["value"], 35.0)
        self.assertFalse(stitching["pass"])
        self.assertEqual(stitching["limit"], 10.0)
        # a clearance below 0.2 mm fails
        zone.clearance = 0.12
        self.assertFalse(item(cm.check_e13(context), "GND pour @ B.Cu clearance")["pass"])

    def test_an_island_is_a_piece_no_ground_via_or_pad_touches(self):
        context = bench()
        route(context, "/NRST", [(110.0, 87.0), (120.0, 87.0)], layer="B.Cu")
        context.board.add_via("GND", (130.0, 100.0), 0.6, 0.3)
        context.board.add_via("GND", (150.2, 120.2), 0.6, 0.3)
        # the body, a patch of 0.25 mm2 on nothing, a patch of 0.25 mm2 round a via, a loose piece of 4 mm2
        pour(context, "B.Cu", [ring(101.0, 81.0, 140.0, 115.0), ring(145.0, 85.0, 145.5, 85.5),
                               ring(150.0, 120.0, 150.5, 120.5), ring(145.0, 100.0, 147.0, 102.0)])
        check = cm.check_e13(context)
        islands = item(check, "GND pour @ B.Cu islands")
        self.assertEqual(islands["value"], 1)                                # only the small loose one
        self.assertFalse(islands["pass"])
        self.assertIn("4 pieces, 2 without a ground via or pad", islands["note"])
        stitching = item(check, "GND pour @ B.Cu stitching")
        self.assertEqual(stitching["value"], 99.0)                           # a piece nothing ties to ground
        self.assertFalse(stitching["pass"])

    def test_a_well_stitched_pour_passes(self):
        context = bench()
        route(context, "/NRST", [(110.0, 87.0), (120.0, 87.0)], layer="B.Cu")
        pour(context, "B.Cu", [ring(110.0, 90.0, 130.0, 104.0)])
        for position in ((115.0, 97.0), (125.0, 97.0)):
            context.board.add_via("GND", position, 0.6, 0.3)
        stitching = item(cm.check_e13(context), "GND pour @ B.Cu stitching")
        self.assertAlmostEqual(stitching["value"], math.hypot(5.0, 7.0), delta=0.01)      # a corner, 8.6 mm
        self.assertTrue(stitching["pass"])


# ============================================================================================ E14
FAST = {"/LED_GREEN": "high_speed"}


def layer_change(to_layer: str = "In4.Cu", ground_via=None, **more) -> Context:
    """/LED_GREEN (fast here): R1.1 -> front -> via A (125, 110) -> In2 -> via B (130, 110) -> `to_layer`."""
    context = bench(planes=["In1.Cu", "B.Cu"], net_classes=dict(FAST, **more.pop("net_classes", {})), **more)
    route(context, "/LED_GREEN", [(119.0, 110.0), (125.0, 110.0)])
    route(context, "/LED_GREEN", [(125.0, 110.0), (130.0, 110.0)], layer="In2.Cu")
    route(context, "/LED_GREEN", [(130.0, 110.0), (136.0, 110.0)], layer=to_layer)
    context.board.add_via("/LED_GREEN", (125.0, 110.0), 0.6, 0.3)
    context.board.add_via("/LED_GREEN", (130.0, 110.0), 0.6, 0.3)
    if ground_via is not None:
        context.board.add_via("GND", ground_via, 0.6, 0.3)
    return context


class ReturnVias(unittest.TestCase):
    def test_reference_planes_of_the_layers(self):
        context = bench(planes=["In1.Cu", "B.Cu"])
        self.assertEqual(cm.references(context, "F.Cu"), frozenset(["In1.Cu"]))
        self.assertEqual(cm.references(context, "In2.Cu"), frozenset(["In1.Cu"]))
        self.assertEqual(cm.references(context, "In3.Cu"), frozenset())               # between In2 and In4: none
        self.assertEqual(cm.references(context, "In4.Cu"), frozenset(["B.Cu"]))
        self.assertEqual(cm.references(context, "In1.Cu"), frozenset(["In1.Cu"]))
        self.assertTrue(cm.changes_reference(context, ["F.Cu", "In4.Cu"]))
        self.assertFalse(cm.changes_reference(context, ["F.Cu", "In2.Cu"]))
        self.assertTrue(cm.changes_reference(context, ["In2.Cu", "In3.Cu"]))          # to a layer without a reference
        self.assertFalse(cm.changes_reference(context, ["F.Cu"]))

    def test_a_via_that_changes_the_reference_needs_a_ground_via_within_1_mm(self):
        check = cm.check_e14(layer_change(ground_via=(130.6, 110.0)))
        # via A joins F and In2: both over In1 - no item; via B joins In2 (In1) and In4 (B.Cu)
        self.assertEqual(names(check), ["/LED_GREEN @ (130.00, 110.00)"])
        entry = check["items"][0]
        self.assertAlmostEqual(entry["value"], 0.6, delta=0.001)
        self.assertTrue(entry["pass"])
        self.assertEqual(entry["note"], "In2.Cu -> In4.Cu")
        self.assertEqual(check["by_class"]["high_speed"], {"vias": 2, "change_the_reference": 1, "without_ground_via": 0})
        far = cm.check_e14(layer_change(ground_via=(132.0, 110.0)))
        self.assertAlmostEqual(far["items"][0]["value"], 2.0, delta=0.001)
        self.assertFalse(far["items"][0]["pass"])
        self.assertEqual(far["by_class"]["high_speed"]["without_ground_via"], 1)
        none = cm.check_e14(layer_change())
        self.assertEqual(none["items"][0]["value"], 99.0)
        self.assertIn("no ground via on the board", none["items"][0]["note"])

    def test_no_change_no_item_and_slow_nets_are_only_counted(self):
        same = cm.check_e14(layer_change(to_layer="F.Cu", ground_via=(140.0, 100.0)))
        self.assertEqual(same["items"], [])
        self.assertEqual(same["by_class"]["high_speed"], {"vias": 2, "change_the_reference": 0, "without_ground_via": 0})
        slow = cm.check_e14(layer_change(net_classes={"/LED_GREEN": "slow_digital"}))
        self.assertEqual(slow["items"], [])
        self.assertEqual(slow["by_class"]["slow_digital"], {"vias": 2, "change_the_reference": 1, "without_ground_via": 1})

    def test_a_via_in_a_pad_changes_from_the_layer_of_the_pad(self):
        context = bench(planes=["In1.Cu", "B.Cu"], net_classes=FAST)
        context.board.add_via("/LED_GREEN", (119.0, 110.0), 0.6, 0.3)        # in R1.1 on the front
        route(context, "/LED_GREEN", [(119.0, 110.0), (130.0, 110.0)], layer="In4.Cu")
        check = cm.check_e14(context)
        self.assertEqual(names(check), ["/LED_GREEN @ (119.00, 110.00)"])
        self.assertEqual(check["items"][0]["note"].split(";")[0], "F.Cu -> In4.Cu")

    def test_not_applicable_without_a_plane_and_an_open_fast_net_fails(self):
        self.assertIn("not applicable", cm.check_e14(bench(planes=[], net_classes=FAST))["note"])
        check = cm.check_e14(layer_change(opens={"/LED_GREEN": 1}))
        self.assertEqual(names(check), ["/LED_GREEN"])
        self.assertIsNone(check["items"][0]["value"])
        self.assertFalse(check["items"][0]["pass"])


# ============================================================================================ E15
class Manufacturing(unittest.TestCase):
    def test_the_longest_continuous_run_of_narrow_track(self):
        rules = FixedRules(width=0.2, minimum=0.1)
        context = bench(rules=rules)
        route(context, "/NRST", [(110.0, 85.0), (110.8, 85.0), (111.3, 85.5), (111.3, 86.0)], width=0.15)   # 2.007 mm
        route(context, "/NRST", [(111.3, 86.0), (120.0, 86.0)], width=0.2)                                   # class width
        route(context, "/NRST", [(120.0, 86.0), (120.9, 86.0)], width=0.12)                                  # a second run
        check = cm.check_e15(context)
        self.assertEqual(names(check), ["longest run of narrow track", "smallest via", "vias in SMD pads",
                                        "tracks below the minimum width"])
        run = item(check, "longest run of narrow track")
        self.assertAlmostEqual(run["value"], 0.8 + math.hypot(0.5, 0.5) + 0.5, delta=0.001)
        self.assertFalse(run["pass"])                                        # 2.007 mm is not below 2.0 mm
        self.assertEqual(run["runs"], 2)
        self.assertAlmostEqual(run["narrow_mm"], 2.007 + 0.9, delta=0.001)
        self.assertEqual(check["narrow_by_width"], {"0.12": {"mm": 0.9, "pieces": 1, "longest_piece_mm": 0.9},
                                                    "0.15": {"mm": 2.007, "pieces": 3, "longest_piece_mm": 0.8}})
        # 0.1 mm shorter: below the limit
        context = bench(rules=rules)
        route(context, "/NRST", [(110.0, 85.0), (110.7, 85.0), (111.2, 85.5), (111.2, 86.0)], width=0.15)
        self.assertTrue(item(cm.check_e15(context), "longest run of narrow track")["pass"])
        # nothing narrow at all
        context = bench(rules=rules)
        route(context, "/NRST", [(110.0, 85.0), (120.0, 85.0)], width=0.2)
        run = item(cm.check_e15(context), "longest run of narrow track")
        self.assertEqual((run["value"], run["runs"], run["pass"]), (0.0, 0, True))

    def test_tracks_below_the_minimum_of_the_rules_in_force(self):
        context = bench(rules=FixedRules(width=0.2, minimum=0.1))
        route(context, "/NRST", [(110.0, 85.0), (112.0, 85.0)], width=0.08)
        route(context, "/NRST", [(112.0, 85.0), (114.0, 85.0)], width=0.1)
        below = item(cm.check_e15(context), "tracks below the minimum width")
        self.assertEqual((below["value"], below["limit"], below["pass"]), (1, 0, False))
        self.assertIn("2.00 mm", below["note"])

    def test_the_smallest_via_and_the_human_reference(self):
        context = bench()
        context.board.add_via("GND", (130.0, 100.0), 0.6, 0.3)
        context.board.add_via("GND", (132.0, 100.0), 0.4, 0.2)
        via = item(cm.check_e15(context), "smallest via")
        self.assertEqual((via["value"], via["drill_mm"], via["limit"], via["limit_drill_mm"], via["pass"]), (0.4, 0.2, 0.4, 0.2, True))
        context.board.add_via("GND", (134.0, 100.0), 0.3, 0.15)
        self.assertFalse(item(cm.check_e15(context), "smallest via")["pass"])
        # the human board has such a via as well: then it is the limit
        human = {"checks": [{"id": "E15", "items": [{"item": "smallest via", "value": 0.3, "drill_mm": 0.15},
                                                    {"item": "vias in SMD pads", "value": 1}]}]}
        context = bench(reference=human)
        context.board.add_via("GND", (134.0, 100.0), 0.3, 0.15)
        via = item(cm.check_e15(context), "smallest via")
        self.assertEqual((via["limit"], via["limit_drill_mm"], via["pass"]), (0.3, 0.15, True))
        # no via: nothing to judge
        self.assertTrue(item(cm.check_e15(bench()), "smallest via")["pass"])
        self.assertIsNone(item(cm.check_e15(bench()), "smallest via")["value"])

    def test_vias_whose_hole_overlaps_an_smd_pad(self):
        def judged(positions, reference=None) -> dict:
            context = bench(reference=reference)
            for position in positions:
                context.board.add_via("+5V", position, 0.4, 0.2)
            return item(cm.check_e15(context), "vias in SMD pads")

        # C1.1 at (113, 100) is 1.0 x 1.3 mm: its right edge at x = 113.5
        inside, on_the_edge, beside = (113.0, 100.0), (113.55, 100.0), (113.65, 100.0)
        entry = judged([inside, on_the_edge, beside])
        self.assertEqual((entry["value"], entry["centres_inside"], entry["holes_inside"]), (2, 1, 1))
        self.assertTrue(entry["pass"])                                       # judged as the reference itself
        self.assertEqual(entry["limit"], 2)

        def human(count):
            return {"checks": [{"id": "E15", "items": [{"item": "vias in SMD pads", "value": count}]}]}

        self.assertFalse(judged([inside, on_the_edge], human(1))["pass"])
        self.assertTrue(judged([inside], human(1))["pass"])
        self.assertTrue(judged([], human(1))["pass"])
        # the human check has no such item (a board without human routing): left out
        context = bench(reference={"checks": [{"id": "E15", "items": []}]})
        self.assertNotIn("vias in SMD pads", names(cm.check_e15(context)))


# ============================================================================================ E16
class RouteQuality(unittest.TestCase):
    def test_the_rectilinear_minimum_spanning_tree(self):
        self.assertEqual(cm.rectilinear_mst([(0.0, 0.0)]), 0.0)
        self.assertAlmostEqual(cm.rectilinear_mst([(0.0, 0.0), (4.0, 3.0)]), 7.0)
        self.assertAlmostEqual(cm.rectilinear_mst([(0.0, 0.0), (4.0, 0.0), (4.0, 3.0), (0.0, 3.0)]), 10.0)   # three sides
        self.assertAlmostEqual(cm.rectilinear_mst([(0.0, 0.0), (10.0, 0.0), (5.0, 1.0)]), 6.0 + 6.0)

    def net(self, context: Context) -> tuple:
        pads = {pad.name: pad.pos for pad in context.board.net_pads()["/NRST"]}
        tree = cm.rectilinear_mst(list(pads.values()))
        return pads, tree

    def test_vias_against_the_budget_and_length_against_the_tree(self):
        context = bench()
        pads, tree = self.net(context)
        self.assertEqual(sorted(pads), ["C5.1", "R5.2", "U2.4"])
        length = route(context, "/NRST", [pads["U2.4"], pads["C5.1"], pads["R5.2"]])
        context.board.add_via("/NRST", pads["C5.1"], 0.6, 0.3)
        check = cm.check_e16(context)
        vias, detour = item(check, "/NRST vias"), item(check, "/NRST detour")
        budget = cm.limits.via_budget("slow_digital")
        self.assertEqual((vias["value"], vias["limit"], vias["pass"]), (1, budget, 1 <= budget))
        self.assertAlmostEqual(detour["value"], round(length / tree, 3), delta=0.001)
        self.assertTrue(detour["pass"])
        self.assertEqual(detour["limit"], 3.0)
        self.assertAlmostEqual(detour["tree_mm"], tree, delta=0.001)
        # nets of a class without a budget and nets with one pad are no via items / no items
        self.assertNotIn("+5V vias", names(check))
        self.assertNotIn("+5V detour", names(check))

    def test_three_times_the_tree_or_25_mm_over(self):
        context = bench()
        pads, tree = self.net(context)
        loop = [pads["U2.4"], (pads["U2.4"][0], 124.0), (158.0, 124.0), (158.0, 82.0), (pads["C5.1"][0], 82.0), pads["C5.1"],
                pads["R5.2"]]
        length = route(context, "/NRST", loop)
        self.assertGreater(length, 3.0 * tree)
        self.assertGreater(length - tree, 25.0)
        detour = item(cm.check_e16(context), "/NRST detour")
        self.assertAlmostEqual(detour["value"], round(length / tree, 3), delta=0.001)
        self.assertFalse(detour["pass"])
        # a short net may be 25 mm over even at more than three times its tree
        context = bench()
        start, end = (119.0, 110.0), (121.0, 110.0)                          # R1.1 and R1.2 of two nets; use /LED_GREEN
        pads = [pad.pos for pad in context.board.net_pads()["/LED_GREEN"]]
        tree = cm.rectilinear_mst(pads)
        length = route(context, "/LED_GREEN", [pads[0], (pads[0][0], pads[0][1] + 0.4 * tree + 10.0), pads[1]])
        detour = item(cm.check_e16(context), "/LED_GREEN detour")
        if length > 3.0 * tree:
            self.assertEqual(detour["pass"], length - tree <= 25.0)

    def test_more_vias_than_the_budget_and_the_human_reference(self):
        budget = cm.limits.via_budget("slow_digital")

        def judged(reference=None) -> dict:
            context = bench(reference=reference)
            pads, _tree = self.net(context)
            route(context, "/NRST", [pads["U2.4"], pads["C5.1"], pads["R5.2"]])
            for step in range(budget + 2):
                context.board.add_via("/NRST", (pads["C5.1"][0] - 1.0 - step, pads["C5.1"][1]), 0.6, 0.3)
            return item(cm.check_e16(context), "/NRST vias")

        self.assertEqual((judged()["value"], judged()["pass"]), (budget + 2, False))
        human = {"checks": [{"id": "E16", "items": [{"item": "/NRST vias", "value": budget + 2}]}]}
        entry = judged(human)
        self.assertEqual((entry["limit"], entry["pass"]), (budget + 2, True))
        self.assertIn("human reference", entry["note"])

    def test_an_open_net_fails_both_items(self):
        check = cm.check_e16(bench(opens={"/NRST": 2}))
        self.assertIsNone(item(check, "/NRST vias")["value"])
        self.assertFalse(item(check, "/NRST vias")["pass"])
        self.assertFalse(item(check, "/NRST detour")["pass"])


# ============================================================================================ the owner's board
class H743(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rev_b = Context(REV_B, board=Board.load(REV_B), classes=FIXTURES / "h743_fc_classes.json",
                            planes=["In1.Cu", "In6.Cu"])
        cls.rev_a = Context(REV_A, board=Board.load(REV_A), classes=FIXTURES / "h743_fc_classes.json",
                            planes=["In1.Cu", "In6.Cu"])

    def test_pours_rev_a_clearance_012_rev_b_020_and_no_island(self):
        # REV_B_LOG 2a: clearance of GND_F.Cu, GND_B.Cu, GND_In2.Cu 0.12 -> 0.20 mm; new pours on In4 and In5
        before, after = cm.check_e13(self.rev_a), cm.check_e13(self.rev_b)
        self.assertEqual(sorted(entry["value"] for entry in before["items"] if entry["kind"] == "clearance"), [0.12, 0.12, 0.12])
        self.assertEqual(sum(1 for entry in before["items"] if not entry["pass"]), 3)
        clearances = {entry["item"]: entry["value"] for entry in after["items"] if entry["kind"] == "clearance"}
        self.assertEqual(clearances, {f"GND_{layer} @ {layer} clearance": 0.2 for layer in ("F.Cu", "In2.Cu", "In4.Cu", "In5.Cu", "B.Cu")})
        self.assertEqual(len(after["items"]), 15)
        self.assertTrue(all(entry["pass"] for entry in after["items"]))
        self.assertTrue(all(entry["value"] == 0 for entry in after["items"] if entry["kind"] == "islands"))
        self.assertTrue(all(entry["value"] < 10.0 for entry in after["items"] if entry["kind"] == "stitching"))

    def test_case_040_layer_changes_without_a_ground_via(self):
        check = cm.check_e14(self.rev_b)
        counts = check["by_class"]
        self.assertEqual(set(counts), {"analog", "diff_pair", "high_speed", "slow_digital"})
        total = {key: sum(entry[key] for entry in counts.values()) for key in ("vias", "change_the_reference", "without_ground_via")}
        # FINDINGS SI-5 on Rev A: 212 signal vias, 153 change the reference, 89 without a ground via within 1 mm
        before = cm.check_e14(self.rev_a)["by_class"]
        total_a = {key: sum(entry[key] for entry in before.values()) for key in ("vias", "change_the_reference", "without_ground_via")}
        self.assertAlmostEqual(total_a["vias"], 212, delta=12)
        self.assertAlmostEqual(total_a["change_the_reference"], 153, delta=10)
        self.assertAlmostEqual(total_a["without_ground_via"], 89, delta=5)
        self.assertEqual(total["vias"], total_a["vias"] + 4)                 # Rev B: four more signal vias
        # the two moved nets: 4 + 5 vias (the fast-net table of REV_B_LOG.md:180), every one changes the reference
        moved = [entry for entry in check["items"] if entry["net"] in ("/SPI3_SCK", "/SPI2_MISO")]
        self.assertEqual(len(moved), 9)
        near = sorted(entry["value"] for entry in moved if entry["pass"])
        self.assertEqual(len(near), 3)                                       # the log says "4 of the 10 ... 0.52 to 0.64 mm"
        self.assertAlmostEqual(near[0], 0.53, delta=0.01)
        self.assertAlmostEqual(near[-1], 0.64, delta=0.01)
        self.assertAlmostEqual(min(entry["value"] for entry in moved if not entry["pass"]), 1.014, delta=0.002)
        self.assertTrue(all(entry["limit"] == 1.0 for entry in moved))

    def test_narrow_track_and_vias_in_pads_of_the_master(self):
        check = cm.check_e15(self.rev_b)
        # LAYOUT_NOTES.md:313 / 325: "narrow 0.10-0.12 mm track ... 2.8 mm in 6", none of them 2 mm long
        table = check["narrow_by_width"]
        thin = [table[width] for width in table if float(width) <= 0.12]
        self.assertEqual(sum(entry["pieces"] for entry in thin), 6)
        self.assertAlmostEqual(sum(entry["mm"] for entry in thin), 2.77, delta=0.01)
        self.assertLess(max(entry["longest_piece_mm"] for entry in thin), 2.0)
        run = item(check, "longest run of narrow track")
        by_net = run["by_net"]
        self.assertAlmostEqual(by_net["/IMU1_INT"], 0.83, delta=0.01)
        self.assertAlmostEqual(by_net["/IMU2_CS"], 0.38, delta=0.01)
        self.assertAlmostEqual(by_net["/PINIO1"], 0.53, delta=0.01)
        self.assertAlmostEqual(by_net["/Memory_OSD/OSD_MISO_5V"], 0.33, delta=0.01)
        # by the words of ACCEPTANCE - narrower than the class width of the net - the list is longer: the project's
        # own rule asks 0.30 mm for the USB pair, which is laid at 0.15 mm, and /UART2_TX has 2.96 mm at 0.13 mm
        # in one run with its 0.70 mm at 0.12 mm
        self.assertEqual(self.rev_b.rules.for_net("/USB_DP", "In2.Cu").track_width, 0.3)
        self.assertAlmostEqual(run["value"], 39.77, delta=0.02)
        self.assertIn("/USB_DP on In2.Cu", run["note"])
        self.assertAlmostEqual(by_net["/UART2_TX"], 3.66, delta=0.01)
        self.assertFalse(run["pass"])
        # vias in SMD pads: 77 holes overlap a pad (ACCEPTANCE's count); 53 have their centre in the pad, 37 the
        # whole hole - the notes' "49 vias sit inside SMD pads" (LAYOUT_NOTES.md:367) lies between these two
        vias = item(check, "vias in SMD pads")
        self.assertEqual((vias["value"], vias["centres_inside"], vias["holes_inside"]), (77, 53, 37))
        self.assertEqual(item(check, "smallest via")["value"], 0.4)
        self.assertEqual(item(check, "smallest via")["drill_mm"], 0.2)
        self.assertEqual(item(check, "tracks below the minimum width")["value"], 0)
        # Rev A had 68 (FINDINGS MF-2: "72 vias touch pads")
        self.assertEqual(item(cm.check_e15(self.rev_a), "vias in SMD pads")["value"], 68)

    def test_route_quality_of_the_master(self):
        check = cm.check_e16(self.rev_b)
        kinds = {}
        for entry in check["items"]:
            kinds[(entry["kind"], entry["pass"])] = kinds.get((entry["kind"], entry["pass"]), 0) + 1
        self.assertEqual(kinds, {("vias", True): 71, ("vias", False): 37, ("detour", True): 98, ("detour", False): 1})
        usb = item(check, "/USB_DP detour")
        self.assertAlmostEqual(usb["routed_mm"], 47.93, delta=0.02)          # REV_B_LOG.md:180


if __name__ == "__main__":
    unittest.main()
