"""
Tests of the power-stage checks E8, E9, E17, E18 (task K-206; definitions: ACCEPTANCE.md section 6) and of the
copper path through poured copper they are built on (pcbx.checker.copper.NetCopper).

On the owner's ESC (boards/esc_rev1 = rev1, boards/esc_revB = the board after change 032):
    CASE-032  commutation loop of phase W: the largest of the three in rev1, shorter in revB
    CASE-033  both shunts are tapped inside their pads
The board tests read KiCad's saved fill (no KiCad is started). The small cases use the generated board
synth_g4_6layer without its routing: parts are moved and pads are given other nets in the model, so that two
two-pad parts stand for the two FETs of a half bridge.
"""
from __future__ import annotations

import math
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

from shapely.geometry import LineString, Point, box               # noqa: E402

from pcbx.board import Board                                      # noqa: E402
from pcbx.checker import checks_power as power                    # noqa: E402
from pcbx.checker import copper                                   # noqa: E402
from pcbx.checker.context import Context                          # noqa: E402

FIXTURES = Path(__file__).resolve().parent / "fixtures"
G4 = ROOT / "boards" / "synth_g4_6layer" / "synth_g4_6layer.kicad_pcb"
ESC_REV1 = ROOT / "boards" / "esc_rev1" / "foc_g431_rev1.kicad_pcb"
ESC_REVB = ROOT / "boards" / "esc_revB" / "foc_g431_rev1.kicad_pcb"

G4_NETS = {"+3V3": "power_rail", "+5V": "power_rail", "GND": "gnd", "/ADC_IN1": "analog", "/AIN1": "analog",
           "/BOOT0": "slow_digital", "/LED_GREEN": "slow_digital", "/LED_RED": "slow_digital", "/NRST": "slow_digital",
           "Net-(D1-A)": "slow_digital", "Net-(D2-A)": "slow_digital"}
THIN = 0.2                       # mm: a track so thin that the way through it is its centre line


def bench(renets=(), moves=(), net_classes=None, opens=None, planes=(), reference=None, **classes_extra) -> Context:
    """The G4 board without routing. renets: ("R1.1", net); moves: (ref, x, y[, rot[, side]])."""
    board = Board.load(G4)
    board.strip_routing()
    for move in moves:
        ref, x, y = move[:3]
        board.move_footprint(ref, x, y, rot=move[3] if len(move) > 3 else None, side=move[4] if len(move) > 4 else None)
    for name, net in renets:
        board.pad(name).net = net
    nets = dict(G4_NETS)
    nets.update(net_classes or {})
    classes = {"schema": 1, "nets": {net: {"class": name} for net, name in nets.items()},
               "parts": {fp.ref: {"class": "capacitor" if fp.ref.startswith("C") else "other"} for fp in board.footprints},
               "ground_nets": ["GND"], "supply_nets": ["+3V3", "+5V"], "half_bridges": [], "shunts": []}
    classes.update(classes_extra)
    return Context(G4, board=board, classes=classes, reference=reference, planes=list(planes),
                   drc={"unconnected_by_net": opens or {}})


def route(context: Context, net: str, points, width: float = THIN, layer: str = "F.Cu") -> float:
    """Lay a track through the points; returns its length."""
    length = 0.0
    for start, end in zip(points, points[1:]):
        context.board.add_track(net, layer, tuple(start), tuple(end), width)
        length += math.dist(start, end)
    return length


def shoelace(points) -> float:
    total = 0.0
    for (x1, y1), (x2, y2) in zip(points, points[1:] + points[:1]):
        total += x1 * y2 - x2 * y1
    return abs(total) / 2.0


def item(check: dict, name: str) -> dict:
    return next(entry for entry in check["items"] if entry["item"] == name)


def names(check: dict) -> list:
    return [entry["item"] for entry in check["items"]]


# ============================================================================================ the copper path
class CopperPath(unittest.TestCase):
    def test_a_bent_track_is_measured_from_pad_edge_to_pad_edge(self):
        context = bench(renets=[("R1.1", "+5V")])
        board = context.board
        # C1.1 at (113, 100), 1.0 x 1.3 mm; R1.1 at (119, 110): down 10 mm, right 6 mm
        route(context, "+5V", [(113.0, 100.0), (113.0, 110.0), (119.0, 110.0)])
        value = copper.NetCopper(context, "+5V").distance([board.pad("C1.1")], [board.pad("R1.1")])
        self.assertAlmostEqual(value, (10.0 - 0.65) + (6.0 - 0.5), delta=0.25)       # 14.85 mm of track outside the pads
        # the same two pads the other way round, and through the cache of the judged board
        again = copper.net_copper(context, "+5V")
        self.assertIs(again, copper.net_copper(context, "+5V"))
        self.assertAlmostEqual(again.distance([board.pad("R1.1")], [board.pad("C1.1")]), value, delta=1e-6)

    def test_a_straight_line_at_any_angle_is_at_most_3_percent_too_long(self):
        for degrees in (0.0, 13.0, 22.5, 32.0, 45.0, 60.0, 77.0, 90.0):
            context = bench()
            start = (115.0, 85.0)
            end = (start[0] + 20.0 * math.cos(math.radians(degrees)), start[1] + 20.0 * math.sin(math.radians(degrees)))
            route(context, "+5V", [start, end], width=0.3)
            net = copper.NetCopper(context, "+5V")
            value = net.distance([(Point(start).buffer(0.3), ["F.Cu"])], [(Point(end).buffer(0.3), ["F.Cu"])])
            exact = 20.0 - 2 * 0.3
            self.assertGreaterEqual(value, exact - 0.2, degrees)
            self.assertLessEqual(value, exact * 1.03 + 0.2, degrees)

    def test_a_via_adds_the_length_of_its_barrel(self):
        context = bench()
        board = context.board
        route(context, "+5V", [(115.0, 85.0), (120.0, 85.0)])
        route(context, "+5V", [(120.0, 85.0), (130.0, 85.0)], layer="B.Cu")
        route(context, "+5V", [(130.0, 85.0), (135.0, 85.0)])
        board.add_via("+5V", (120.0, 85.0), 0.6, 0.3)
        board.add_via("+5V", (130.0, 85.0), 0.6, 0.3)
        ends = [(Point(115.0, 85.0).buffer(0.3), ["F.Cu"])], [(Point(135.0, 85.0).buffer(0.3), ["F.Cu"])]
        value = copper.NetCopper(context, "+5V").distance(*ends)
        barrel = board.stackup.distance("F.Cu", "B.Cu")
        self.assertGreater(barrel, 1.0)                                    # six layers: about 1.6 mm
        self.assertAlmostEqual(value, 20.0 - 0.6 + 2 * barrel, delta=0.3)
        # without the vias the two front pieces are not joined
        context = bench()
        route(context, "+5V", [(115.0, 85.0), (120.0, 85.0)])
        route(context, "+5V", [(120.0, 85.0), (130.0, 85.0)], layer="B.Cu")
        route(context, "+5V", [(130.0, 85.0), (135.0, 85.0)])
        self.assertIsNone(copper.NetCopper(context, "+5V").distance(*ends))

    def test_poured_copper_is_copper_and_the_way_through_it_is_straight(self):
        context = bench(renets=[("R1.1", "+5V")])
        board = context.board
        plate = box(111.0, 98.0, 121.0, 112.0)                             # covers C1.1 and R1.1
        value = copper.NetCopper(context, "+5V", extra_shapes={"F.Cu": [plate]}).distance(
            [board.pad("C1.1")], [board.pad("R1.1")])
        straight = board.pad("C1.1").polygon().distance(board.pad("R1.1").polygon())
        self.assertAlmostEqual(straight, math.hypot(118.5 - 113.5, 109.35 - 100.65), delta=0.25)
        self.assertGreaterEqual(value, straight - 0.2)
        self.assertLessEqual(value, straight * 1.03 + 0.2)
        # on another layer the plate does not join the two pads of the front side
        self.assertIsNone(copper.NetCopper(context, "+5V", extra_shapes={"B.Cu": [plate]}).distance(
            [board.pad("C1.1")], [board.pad("R1.1")]))

    def test_the_search_goes_on_until_no_way_outside_the_window_can_be_shorter(self):
        # two points 2 mm apart, joined only by a hairpin that runs 25 mm away and back
        context = bench()
        hairpin = [(120.0, 85.0), (120.0, 110.0), (122.0, 110.0), (122.0, 85.0)]
        length = route(context, "+5V", hairpin)
        self.assertAlmostEqual(length, 52.0)
        net = copper.NetCopper(context, "+5V")
        ends = [(Point(120.0, 85.0).buffer(0.3), ["F.Cu"])], [(Point(122.0, 85.0).buffer(0.3), ["F.Cu"])]
        self.assertAlmostEqual(net.distance(*ends), 52.0 - 0.6, delta=0.5)
        # told to give up beyond 20 mm it says "longer than that" instead of searching the whole board
        self.assertEqual(net.distance(*ends, give_up=20.0), math.inf)
        self.assertAlmostEqual(net.distance(*ends, give_up=60.0), 52.0 - 0.6, delta=0.5)

    def test_touching_pads_and_missing_ends(self):
        context = bench(renets=[("R1.1", "+5V")], moves=[("R1", 115.0, 100.0)])     # R1.1 at (114, 100) overlaps C1.1
        board = context.board
        net = copper.NetCopper(context, "+5V")
        self.assertEqual(net.distance([board.pad("C1.1")], [board.pad("R1.1")]), 0.0)
        self.assertIsNone(net.distance([], [board.pad("R1.1")]))
        self.assertIsNone(net.distance([board.pad("C1.1")], [board.pad("J1.1")]))     # no copper between them

    def test_the_track_path_names_its_pieces_and_a_via_in_a_pad_joins_the_pad(self):
        context = bench(renets=[("R1.1", "+5V")])
        board = context.board
        route(context, "+5V", [(113.0, 100.0), (113.0, 110.0), (119.0, 110.0)])
        length, pieces, vias = copper.track_path(context, "+5V", board.pad("C1.1"), board.pad("R1.1"))
        self.assertAlmostEqual(length, 16.0)
        self.assertEqual([(piece[0], piece[3]) for piece in pieces], [("F.Cu", THIN), ("F.Cu", THIN)])
        self.assertEqual(vias, [])
        # a tap that leaves the pad through a via standing in it and runs on the back
        context = bench(renets=[("R1.1", "+5V")])
        board = context.board
        board.add_via("+5V", (113.0, 100.0), 0.6, 0.3)
        board.add_via("+5V", (119.0, 110.0), 0.6, 0.3)
        route(context, "+5V", [(113.0, 100.0), (119.0, 110.0)], layer="B.Cu")
        length, pieces, vias = copper.track_path(context, "+5V", board.pad("C1.1"), board.pad("R1.1"))
        self.assertAlmostEqual(length, math.hypot(6.0, 10.0))
        self.assertEqual(len(vias), 2)
        self.assertEqual(pieces[0][0], "B.Cu")


# ============================================================================================ E8
BRIDGE = {"high": "R1", "low": "D1", "supply_net": "+5V", "switch_net": "Net-(D1-A)", "return_net": "GND",
          "shunt": None, "gate_nets": {}, "gate_resistors": [], "pulldowns": [], "snubbers": []}
# R1.1 becomes the drain of the high-side FET on +5V; D1 is turned so that its pad on the switch node faces R1
BRIDGE_RENETS = [("R1.1", "+5V")]
BRIDGE_MOVES = [("D1", 128.0, 110.0, 180.0)]
CORNERS = [(113.0, 100.0), (119.0, 110.0), (121.0, 110.0), (127.0, 110.0), (129.0, 110.0), (115.0, 100.0)]


def bridge_bench(routed=("supply", "switch", "return"), **more) -> Context:
    context = bench(renets=list(more.pop("renets", [])) + BRIDGE_RENETS, moves=list(more.pop("moves", [])) + BRIDGE_MOVES,
                    half_bridges=[more.pop("bridge", BRIDGE)], **more)
    if "supply" in routed:
        route(context, "+5V", [(113.0, 100.0), (113.0, 110.0), (119.0, 110.0)])              # 14.85 mm outside the pads
    if "switch" in routed:
        route(context, "Net-(D1-A)", [(121.0, 110.0), (127.0, 110.0)])                       # 5.0 mm
    if "return" in routed:
        route(context, "GND", [(129.0, 110.0), (131.0, 110.0), (131.0, 100.0), (115.0, 100.0)])   # 27.0 mm
    return context


PATH = (10.0 - 0.65) + (6.0 - 0.5) + (6.0 - 1.0) + (2.0 - 0.5) + 10.0 + (16.0 - 0.5)        # 46.85 mm


def human_e8(area, path) -> dict:
    return {"checks": [{"id": "E8", "items": [{"item": "R1/D1 loop area", "value": area},
                                              {"item": "R1/D1 loop path", "value": path}]}]}


class CommutationLoop(unittest.TestCase):
    def test_the_loop_of_a_half_bridge_area_and_copper_path(self):
        context = bridge_bench()
        self.assertEqual([(p.number, p.net, p.pos) for p in context.board.fp("D1").pads],
                         [("1", "GND", (129.0, 110.0)), ("2", "Net-(D1-A)", (127.0, 110.0))])
        check = power.check_e8(context)
        self.assertEqual(names(check), ["R1/D1 loop area", "R1/D1 loop path"])
        area, path = item(check, "R1/D1 loop area"), item(check, "R1/D1 loop path")
        # capacitor+ -> drain -> source -> drain -> source -> capacitor-: a trapezoid, (2 + 10) / 2 x 10 mm
        self.assertAlmostEqual(shoelace(CORNERS), 60.0)
        self.assertAlmostEqual(area["value"], 60.0, delta=0.01)
        self.assertEqual(area["capacitor"], "C1")
        self.assertAlmostEqual(PATH, 46.85)
        # on the 0.1 mm grid every end and every corner of a leg may come out a cell short
        self.assertAlmostEqual(path["value"], PATH, delta=0.9)
        self.assertAlmostEqual(path["legs_mm"]["supply"], 14.85, delta=0.3)
        self.assertAlmostEqual(path["legs_mm"]["switch node"], 5.0, delta=0.2)
        self.assertAlmostEqual(path["legs_mm"]["return"], 27.0, delta=0.4)
        # judged without a reference the board is the reference itself
        self.assertTrue(area["pass"] and path["pass"])
        self.assertIn("this is the reference", path["note"])
        self.assertEqual(area["limit"], area["value"])

    def test_limits_are_the_human_reference_and_110_percent_of_it(self):
        worse = power.check_e8(bridge_bench(reference=human_e8(50.0, 40.0)))
        self.assertFalse(item(worse, "R1/D1 loop area")["pass"])
        self.assertAlmostEqual(item(worse, "R1/D1 loop area")["limit"], 50.0 * 1.02, delta=0.01)
        self.assertFalse(item(worse, "R1/D1 loop path")["pass"])                 # 46.85 > 40 x 1.10 x 1.02 = 44.88
        self.assertAlmostEqual(item(worse, "R1/D1 loop path")["limit"], 40.0 * 1.10 * 1.02, delta=0.01)
        same = power.check_e8(bridge_bench(reference=human_e8(59.0, 42.0)))
        self.assertTrue(item(same, "R1/D1 loop area")["pass"])                   # 60.0 <= 59 x 1.02 = 60.18
        self.assertTrue(item(same, "R1/D1 loop path")["pass"])                   # 46.85 <= 42 x 1.122 = 47.12
        # the human check has no such item: left out for everybody
        none = power.check_e8(bridge_bench(reference={"checks": [{"id": "E8", "items": []}]}))
        self.assertEqual(none["items"], [])

    def test_a_leg_without_copper_fails_and_is_left_out_of_a_reference(self):
        check = power.check_e8(bridge_bench(routed=("supply", "switch"), reference=human_e8(60.0, 46.0)))
        path = item(check, "R1/D1 loop path")
        self.assertIsNone(path["value"])
        self.assertFalse(path["pass"])
        self.assertIsNone(path["legs_mm"]["return"])
        self.assertIn("return no copper path", path["note"])
        self.assertTrue(item(check, "R1/D1 loop area")["pass"])                  # the placement is still measured
        # the same board judged as the reference: there is nothing to compare a path with
        self.assertEqual(names(power.check_e8(bridge_bench(routed=("supply", "switch")))), ["R1/D1 loop area"])

    def test_the_nearest_capacitor_closes_the_loop(self):
        # C2 (pads at (125, 100) and (127, 100)) gets its first pad on +5V: 11.66 + 10.20 mm against 11.66 + 17.20
        context = bridge_bench(renets=[("C2.1", "+5V")], routed=())
        loop = power.bridge_loop(context, BRIDGE)
        self.assertEqual(loop["capacitor"], "C2")
        self.assertAlmostEqual(loop["closing_mm"], math.dist((125, 100), (119, 110)) + math.dist((129, 110), (127, 100)),
                               delta=0.01)
        self.assertEqual(item(power.check_e8(context), "R1/D1 loop area")["capacitor"], "C2")
        # moved to the far corner it is C1 again
        far = bridge_bench(renets=[("C2.1", "+5V")], moves=[("C2", 150.0, 120.0)], routed=())
        self.assertEqual(power.bridge_loop(far, BRIDGE)["capacitor"], "C1")
        self.assertAlmostEqual(power.bridge_loop(far, BRIDGE)["closing_mm"],
                               math.dist((113, 100), (119, 110)) + math.dist((129, 110), (115, 100)), delta=0.01)

    def test_a_shunt_inside_the_loop_is_a_corner_and_a_leg(self):
        # the low-side source goes to /ADC_IN1, the shunt R4 from there to GND; R4 turned: pad 1 at (123, 104)
        bridge = dict(BRIDGE, return_net="/ADC_IN1", shunt="R4")
        context = bridge_bench(bridge=bridge, renets=[("D1.1", "/ADC_IN1")], moves=[("R4", 122.0, 104.0, 180.0)],
                               routed=("supply", "switch"))
        self.assertEqual([(p.number, p.net, p.pos) for p in context.board.fp("R4").pads],
                         [("1", "/ADC_IN1", (123.0, 104.0)), ("2", "GND", (121.0, 104.0))])
        route(context, "/ADC_IN1", [(129.0, 110.0), (129.0, 104.0), (123.0, 104.0)])        # 5.35 + 5.5 mm
        route(context, "GND", [(121.0, 104.0), (115.0, 104.0), (115.0, 100.0)])             # 5.5 + 3.35 mm
        check = power.check_e8(context)
        corners = CORNERS[:5] + [(123.0, 104.0), (121.0, 104.0), (115.0, 100.0)]
        self.assertAlmostEqual(item(check, "R1/D1 loop area")["value"], shoelace(corners), delta=0.01)
        path = item(check, "R1/D1 loop path")
        self.assertEqual(sorted(path["legs_mm"]), ["behind the shunt", "return", "supply", "switch node"])
        self.assertAlmostEqual(path["legs_mm"]["return"], (6.0 - 0.65) + (6.0 - 0.5), delta=0.3)
        self.assertAlmostEqual(path["legs_mm"]["behind the shunt"], (6.0 - 0.5) + (4.0 - 0.65), delta=0.3)
        self.assertIn("shunt R4", path["note"])

    def test_no_bridge_no_item_and_a_missing_part_is_no_item(self):
        self.assertEqual(power.check_e8(bench())["items"], [])
        self.assertEqual(power.check_e8(bench(half_bridges=[dict(BRIDGE, high="Q99")]))["items"], [])
        # without the pad on the supply the part is no high-side FET
        self.assertEqual(power.check_e8(bench(half_bridges=[BRIDGE], moves=BRIDGE_MOVES))["items"], [])


# ============================================================================================ E9
SHUNT = {"ref": "R3", "nets": ["/AIN1", "/ADC_IN1"], "sense_nets": ["/AIN1", "/ADC_IN1"], "amplifier": "D2"}
POWER_NETS = {"/AIN1": "high_current", "/ADC_IN1": "high_current"}


def kelvin_bench(pair_mm: float = 30.6, taps=(True, True), **more) -> Context:
    """Shunt R3 at the bottom, the amplifier D2 straight above it; the two sense tracks leave the pads, come
    together to 0.6 mm centre distance (0.4 mm between their copper) for `pair_mm` and part again."""
    top = 120.0 - 2.0 - 0.7 - pair_mm - 0.7 - 2.0
    context = bench(renets=[("D2.1", "/AIN1"), ("D2.2", "/ADC_IN1")] + list(more.pop("renets", [])),
                    moves=[("R3", 114.0, 120.0), ("D2", 114.0, top)] + list(more.pop("moves", [])),
                    net_classes=dict(POWER_NETS, **more.pop("net_classes", {})), shunts=[more.pop("shunt", SHUNT)], **more)
    for net, x, inner, tapped in (("/AIN1", 113.0, 113.7, taps[0]), ("/ADC_IN1", 115.0, 114.3, taps[1])):
        start = (x, 120.0) if tapped else (x, 119.0)                    # 119.0: 0.35 mm outside the pad of the shunt
        route(context, net, [start, (x, 118.0), (inner, 117.3), (inner, 117.3 - pair_mm), (x, top + 2.0), (x, top)])
    return context


# Where the two tracks run towards each other at 45 degrees they are "together" for the last NEAR mm before the
# straight part: a point s mm up the slope is hypot(0.6 + s / sqrt 2, s / sqrt 2) from the other track's corner,
# and 0.5 mm between the copper of two 0.2 mm tracks is 0.7 mm between their centre lines.
NEAR = (-0.6 * math.sqrt(2.0) + math.sqrt(0.72 + 4.0 * (0.49 - 0.36))) / 2.0          # 0.1325 mm


class KelvinSense(unittest.TestCase):
    def test_taps_in_the_pads_and_a_pair_that_runs_together(self):
        context = kelvin_bench()
        self.assertEqual([p.pos for p in context.board.fp("R3").pads], [(113.0, 120.0), (115.0, 120.0)])
        check = power.check_e9(context)
        self.assertEqual(names(check), ["R3 taps in the pads", "R3 sense pair", "R3 sense to power copper"])
        taps = item(check, "R3 taps in the pads")
        self.assertEqual(taps["value"], 1)
        self.assertTrue(taps["pass"])
        length = 2.0 + math.hypot(0.7, 0.7) + 30.6 + math.hypot(0.7, 0.7) + 2.0
        self.assertAlmostEqual(taps["tracks_mm"]["D2.1"]["at the shunt"], length, delta=0.01)
        self.assertIsNone(taps["tracks_mm"]["D2.1"]["to the amplifier"])     # the tap is the amplifier pin itself
        pair = item(check, "R3 sense pair")
        self.assertAlmostEqual(pair["value"], (30.6 + 2 * NEAR) / length, delta=0.005)    # 0.844
        self.assertTrue(pair["pass"])
        distance = item(check, "R3 sense to power copper")
        self.assertIsNone(distance["value"])                                 # no other power copper on the front
        self.assertTrue(distance["pass"])

    def test_a_pair_that_is_together_for_half_its_length_fails(self):
        check = power.check_e9(kelvin_bench(pair_mm=6.6))
        pair = item(check, "R3 sense pair")
        length = 2.0 + math.hypot(0.7, 0.7) + 6.6 + math.hypot(0.7, 0.7) + 2.0
        self.assertAlmostEqual(pair["value"], (6.6 + 2 * NEAR) / length, delta=0.005)     # 0.546
        self.assertFalse(pair["pass"])
        self.assertEqual(pair["limit"], 0.8)

    def test_a_track_that_stops_beside_the_pad_is_no_tap(self):
        check = power.check_e9(kelvin_bench(taps=(False, True)))
        taps = item(check, "R3 taps in the pads")
        self.assertEqual(taps["value"], 0)
        self.assertFalse(taps["pass"])
        self.assertIn("D2.1 on /AIN1: no track into the pad", taps["note"])
        # one of the two sense tracks is no track: no pair either
        self.assertEqual(item(check, "R3 sense pair")["value"], 0.0)
        # the same when the net is not routed at all: it cannot be measured
        open_net = power.check_e9(kelvin_bench(taps=(False, True), opens={"/AIN1": 1}))
        self.assertIsNone(item(open_net, "R3 taps in the pads")["value"])
        self.assertFalse(item(open_net, "R3 taps in the pads")["pass"])
        self.assertIsNone(item(open_net, "R3 sense pair")["value"])
        self.assertIsNone(item(open_net, "R3 sense to power copper")["value"])
        self.assertFalse(item(open_net, "R3 sense to power copper")["pass"])

    def test_distance_to_the_copper_of_another_power_net_on_the_same_layer(self):
        # a 1 mm track of +5V (here a high-current net) left of the pair: its edge at x = 112.5, the pair's at 113.6
        away = [("C1", 150.0, 122.0)]                         # C1.1 is a pad of +5V right beside the pair
        context = kelvin_bench(net_classes={"+5V": "high_current"}, moves=away)
        route(context, "+5V", [(112.0, 95.0), (112.0, 110.0)], width=1.0)
        distance = item(power.check_e9(context), "R3 sense to power copper")
        self.assertAlmostEqual(distance["value"], (113.7 - THIN / 2) - 112.5, delta=0.005)     # 1.1 mm
        self.assertTrue(distance["pass"])
        self.assertIn("+5V on F.Cu", distance["note"])
        # 0.9 mm further right it is 0.2 mm away
        context = kelvin_bench(net_classes={"+5V": "high_current"}, moves=away)
        route(context, "+5V", [(112.9, 95.0), (112.9, 110.0)], width=1.0)
        distance = item(power.check_e9(context), "R3 sense to power copper")
        self.assertAlmostEqual(distance["value"], 0.2, delta=0.005)
        self.assertFalse(distance["pass"])
        # a pad of that net counts like its tracks: C1.1 (edge at x = 113.5) where the generator put it
        context = kelvin_bench(net_classes={"+5V": "high_current"})
        self.assertAlmostEqual(item(power.check_e9(context), "R3 sense to power copper")["value"], 0.1, delta=0.005)
        # on the back it is not on the layer of the sense tracks; a supply rail is no high-current net
        context = kelvin_bench(net_classes={"+5V": "high_current"}, moves=away)
        route(context, "+5V", [(112.9, 95.0), (112.9, 110.0)], width=1.0, layer="B.Cu")
        self.assertTrue(item(power.check_e9(context), "R3 sense to power copper")["pass"])
        context = kelvin_bench()
        route(context, "+5V", [(112.9, 95.0), (112.9, 110.0)], width=1.0)
        self.assertTrue(item(power.check_e9(context), "R3 sense to power copper")["pass"])

    def test_series_resistors_in_front_of_the_amplifier(self):
        # R5 and R6 between the shunt nets and the amplifier inputs /NRST and /BOOT0
        shunt = dict(SHUNT, sense_nets=["/NRST", "/BOOT0"])
        context = bench(renets=[("R5.1", "/AIN1"), ("R5.2", "/NRST"), ("R6.1", "/ADC_IN1"), ("R6.2", "/BOOT0"),
                                ("D2.1", "/NRST"), ("D2.2", "/BOOT0")],
                        moves=[("R3", 114.0, 120.0), ("R5", 110.0, 114.0), ("R6", 118.0, 114.0), ("D2", 114.0, 104.0)],
                        net_classes=POWER_NETS, shunts=[shunt])
        pad = context.board.pad
        stub_1 = route(context, "/AIN1", [pad("R3.1").pos, (113.0, 116.0), pad("R5.1").pos])
        stub_2 = route(context, "/ADC_IN1", [pad("R3.2").pos, (115.0, 116.0), pad("R6.1").pos])
        on_1 = route(context, "/NRST", [pad("R5.2").pos, (113.0, 110.0), pad("D2.1").pos])
        on_2 = route(context, "/BOOT0", [pad("R6.2").pos, (115.0, 110.0), pad("D2.2").pos])
        check = power.check_e9(context)
        taps = item(check, "R3 taps in the pads")
        self.assertEqual(taps["value"], 1)
        self.assertEqual(sorted(taps["tracks_mm"]), ["R5.1", "R6.1"])
        self.assertAlmostEqual(taps["tracks_mm"]["R5.1"]["at the shunt"], stub_1, delta=0.01)
        self.assertAlmostEqual(taps["tracks_mm"]["R5.1"]["to the amplifier"], on_1, delta=0.01)
        self.assertAlmostEqual(taps["tracks_mm"]["R6.1"]["at the shunt"], stub_2, delta=0.01)
        self.assertAlmostEqual(taps["tracks_mm"]["R6.1"]["to the amplifier"], on_2, delta=0.01)
        self.assertIn("R3 sense pair", names(check))
        # the way on to the amplifier is missing and its net is open: nothing of the pair can be judged
        context = bench(renets=[("R5.1", "/AIN1"), ("R5.2", "/NRST"), ("R6.1", "/ADC_IN1"), ("R6.2", "/BOOT0"),
                                ("D2.1", "/NRST"), ("D2.2", "/BOOT0")],
                        moves=[("R3", 114.0, 120.0), ("R5", 110.0, 114.0), ("R6", 118.0, 114.0), ("D2", 114.0, 104.0)],
                        net_classes=POWER_NETS, shunts=[shunt], opens={"/NRST": 1})
        pad = context.board.pad
        route(context, "/AIN1", [pad("R3.1").pos, (113.0, 116.0), pad("R5.1").pos])
        route(context, "/ADC_IN1", [pad("R3.2").pos, (115.0, 116.0), pad("R6.1").pos])
        route(context, "/BOOT0", [pad("R6.2").pos, (115.0, 110.0), pad("D2.2").pos])
        check = power.check_e9(context)
        self.assertEqual(item(check, "R3 taps in the pads")["value"], 1)       # the taps themselves are there
        self.assertIsNone(item(check, "R3 sense pair")["value"])
        self.assertFalse(item(check, "R3 sense pair")["pass"])

    def test_a_shunt_measured_on_one_pad_only_has_no_pair(self):
        # low-side shunt R4 between /ADC_IN1 and GND; the amplifier D2 sees /ADC_IN1 only (its other pad is ground)
        shunt = {"ref": "R4", "nets": ["/ADC_IN1", "GND"], "sense_nets": ["/ADC_IN1"], "amplifier": "D2"}
        context = bench(renets=[("D2.2", "/ADC_IN1")], moves=[("D2", 114.0, 104.0)], shunts=[shunt])
        pad = context.board.pad
        route(context, "/ADC_IN1", [pad("R4.1").pos, (113.0, 110.0), pad("D2.2").pos])
        check = power.check_e9(context)
        self.assertEqual(names(check), ["R4 taps in the pads", "R4 sense to power copper"])
        self.assertEqual(item(check, "R4 taps in the pads")["value"], 1)
        # nothing measures the shunt: no item at all
        self.assertEqual(power.check_e9(bench(shunts=[dict(shunt, sense_nets=[], amplifier=None)]))["items"], [])
        self.assertEqual(power.check_e9(bench())["items"], [])


# ============================================================================================ E17
def gate_bench(moves=(), renets=(), **bridge_more) -> Context:
    """U1 is the FET: its pad 1 at (117.7, 93), 1.0 x 1.6 mm, is the gate on /BOOT0; R6 is the gate-source resistor."""
    bridge = dict(BRIDGE, high="U1", low="D1", gate_nets={"high": "/BOOT0", "low": None}, pulldowns=["R6"])
    bridge.update(bridge_more)
    return bench(renets=[("U1.1", "/BOOT0")] + list(renets), moves=list(moves), half_bridges=[bridge])


class GateParts(unittest.TestCase):
    def test_a_gate_source_resistor_at_the_gate_pad(self):
        # R6.1 (on /BOOT0) straight below the gate pad: pad edges at y = 93.8 and y = 96.0 - 0.65
        check = power.check_e17(gate_bench(moves=[("R6", 118.7, 96.0)]))
        self.assertEqual(names(check), ["R6"])
        entry = item(check, "R6")
        self.assertAlmostEqual(entry["value"], (96.0 - 0.65) - 93.8, delta=0.002)     # 1.55 mm
        self.assertEqual(entry["limit"], 3.0)
        self.assertTrue(entry["pass"])
        self.assertEqual(entry["fet"], "U1")
        self.assertIn("U1.1", entry["note"])

    def test_as_generated_the_resistor_is_far_from_the_gate(self):
        entry = item(power.check_e17(gate_bench()), "R6")
        # R6.1 at (151, 116): 32.3 mm and 21.55 mm between the pad edges, a little more round the corners
        self.assertGreater(entry["value"], math.hypot(150.5 - 118.2, 115.35 - 93.8))
        self.assertLess(entry["value"], math.hypot(150.5 - 118.2, 115.35 - 93.8) + 0.3)
        self.assertFalse(entry["pass"])

    def test_a_resistor_behind_the_gate_resistor_belongs_to_that_gate(self):
        # driver output /NRST -> gate resistor R5 -> gate /BOOT0; the pull-down R6 hangs on the driver output
        renets = [("R5.1", "/BOOT0"), ("R6.1", "/NRST")]
        check = power.check_e17(gate_bench(renets=renets, moves=[("R6", 118.7, 96.0)], gate_resistors=["R5"]))
        self.assertAlmostEqual(item(check, "R6")["value"], 1.55, delta=0.002)
        # the bridge has a second FET with a gate on another net: the resistor is not judged against that one
        two = gate_bench(renets=renets + [("D1.1", "/LED_RED")], moves=[("R6", 118.7, 96.0), ("D1", 119.7, 98.5)],
                         gate_resistors=["R5"], gate_nets={"high": "/BOOT0", "low": "/LED_RED"})
        self.assertEqual(item(power.check_e17(two), "R6")["fet"], "U1")
        self.assertAlmostEqual(item(power.check_e17(two), "R6")["value"], 1.55, delta=0.002)

    def test_a_snubber_part_at_its_fet(self):
        # C5 as the snubber: moved so that its pad 1 lies 2.0 mm right of U1.3 (edge at x = 122.8)
        check = power.check_e17(gate_bench(moves=[("C5", 126.3, 93.0)], pulldowns=[], snubbers=["C5"]))
        entry = item(check, "C5")
        self.assertAlmostEqual(entry["value"], (125.3 - 0.5) - 122.8, delta=0.002)
        self.assertEqual(entry["limit"], 5.0)
        self.assertTrue(entry["pass"])
        far = item(power.check_e17(gate_bench(pulldowns=[], snubbers=["C5"])), "C5")
        self.assertFalse(far["pass"])
        self.assertEqual(power.check_e17(bench())["items"], [])


# ============================================================================================ E18
MOAT = box(129.5, 90.0, 130.5, 125.0)                        # 1 mm wide, from y = 90 down to the lower board edge
GROUND = box(100.0, 80.0, 160.0, 125.0).difference(MOAT)     # one piece: the two sides are joined above y = 90


def split_bench(islands=None, cuts=(MOAT,), copper_shapes=None, **more) -> Context:
    """A ground layer In1 with a split under the front layer: the islands, the moats and the ground conductor are
    given as polygons instead of KiCad's fill."""
    context = bench(planes=["In1.Cu"], **more)
    islands = islands if islands is not None else [(GROUND, "GND")]
    context._ground_islands = {layer: [] for layer in context.layers}
    context._ground_islands["In1.Cu"] = list(islands)
    context._moats = {layer: [] for layer in context.layers}
    context._moats["In1.Cu"] = list(cuts)
    shapes = copper_shapes if copper_shapes is not None else [piece for piece, _net in islands]
    context._ground_conductor = [copper.NetCopper(context, set(), extra_shapes={"In1.Cu": shapes})]
    return context


class GroundSplit(unittest.TestCase):
    def test_a_crossing_near_the_tie_passes_and_one_far_from_it_fails(self):
        context = split_bench()
        route(context, "/LED_GREEN", [(125.0, 96.0), (135.0, 96.0)])          # 6 mm below the end of the moat
        route(context, "/LED_RED", [(125.0, 104.0), (135.0, 104.0)])          # 14 mm below it
        route(context, "/NRST", [(105.0, 85.0), (155.0, 85.0)])               # above the moat: no crossing
        check = power.check_e18(context)
        self.assertEqual(names(check), ["/LED_GREEN", "/LED_RED"])
        near, far = item(check, "/LED_GREEN"), item(check, "/LED_RED")
        # the way round: up along the moat, across its end (1 mm), down again; the value is half of it
        self.assertAlmostEqual(near["value"], (6.0 + 1.0 + 6.0) / 2.0, delta=0.4)
        self.assertTrue(near["pass"])
        self.assertAlmostEqual(far["value"], (14.0 + 1.0 + 14.0) / 2.0, delta=0.4)
        self.assertFalse(far["pass"])
        self.assertEqual(far["limit"], 10.0)
        self.assertIn("over a moat", far["note"])
        self.assertIn("on F.Cu over In1.Cu", far["note"])

    def test_the_worst_crossing_of_a_net_counts(self):
        context = split_bench()
        route(context, "/LED_GREEN", [(125.0, 96.0), (135.0, 96.0), (135.0, 104.0), (125.0, 104.0)])
        entry = item(power.check_e18(context), "/LED_GREEN")
        self.assertEqual(entry["crossings"], 2)
        self.assertAlmostEqual(entry["value"], 14.5, delta=0.4)
        self.assertFalse(entry["pass"])

    def test_two_sides_that_are_joined_nowhere(self):
        whole = box(129.5, 80.0, 130.5, 125.0)
        left, right = box(100.0, 80.0, 129.5, 125.0), box(130.5, 80.0, 160.0, 125.0)
        context = split_bench(islands=[(left, "GND"), (right, "GND")], cuts=[whole])
        route(context, "/LED_GREEN", [(125.0, 96.0), (135.0, 96.0)])
        entry = item(power.check_e18(context), "/LED_GREEN")
        self.assertEqual(entry["value"], 30.0)                               # "at least": the search stops there
        self.assertFalse(entry["pass"])
        self.assertIn("no way round within 30 mm", entry["note"])

    def test_two_ground_nets_and_a_hole_that_is_no_split(self):
        left, right = box(100.0, 80.0, 129.5, 125.0), box(130.5, 80.0, 160.0, 125.0)
        tie = box(129.5, 90.0, 130.5, 91.0)                                  # the net tie, 5 mm above the crossing
        context = split_bench(islands=[(left, "GND"), (right, "AGND")], cuts=[], copper_shapes=[left, right, tie])
        route(context, "/LED_GREEN", [(125.0, 96.5), (135.0, 96.5)])
        entry = item(power.check_e18(context), "/LED_GREEN")
        self.assertAlmostEqual(entry["value"], (5.5 + 1.0 + 5.5) / 2.0, delta=0.4)
        self.assertIn("from GND to AGND", entry["note"])
        # one net, no moat: a gap in the pour is a hole, not a split (E1 measures the missing ground)
        holed = split_bench(islands=[(left, "GND"), (right, "GND")], cuts=[])
        route(holed, "/LED_GREEN", [(125.0, 96.5), (135.0, 96.5)])
        self.assertEqual(power.check_e18(holed)["items"], [])
        # a supply track is no signal
        supply = split_bench()
        route(supply, "+5V", [(125.0, 96.0), (135.0, 96.0)])
        self.assertEqual(power.check_e18(supply)["items"], [])

    def test_a_part_between_two_ground_nets_joins_them(self):
        # R4 (pads 2 mm apart) between AGND and GND
        context = bench(renets=[("R4.1", "AGND")], net_classes={"AGND": "gnd"}, ground_nets=["GND", "AGND"])
        conductor = power.ground_conductor(context)
        pad = context.board.pad
        self.assertAlmostEqual(conductor.distance([pad("R4.1")], [pad("R4.2")]), 1.0, delta=0.15)
        # a part with a signal on one pad ties nothing
        other = bench(renets=[("R3.1", "AGND")], net_classes={"AGND": "gnd"}, ground_nets=["GND", "AGND"])
        self.assertIsNone(power.ground_conductor(other).distance([other.board.pad("R3.1")], [other.board.pad("R4.2")]))

    def test_the_reference_layer(self):
        context = split_bench()
        self.assertEqual(power.reference_layer(context, "F.Cu"), "In1.Cu")
        self.assertEqual(power.reference_layer(context, "In2.Cu"), "In1.Cu")
        self.assertIsNone(power.reference_layer(context, "B.Cu"))             # In4 has no ground here
        # without a plane layer in the judge input: the neighbour with more ground
        context = split_bench()
        context._plane_layers = []
        context._ground_islands["In3.Cu"] = [(box(100.0, 80.0, 110.0, 90.0), "GND")]
        self.assertEqual(power.reference_layer(context, "In2.Cu"), "In1.Cu")
        self.assertEqual(power.reference_layer(context, "In4.Cu"), "In3.Cu")


# ============================================================================================ the owner's ESC
def phase(check: dict, pairs) -> float:
    """The loop of a phase: the longer copper path of its two FET pairs (front and back)."""
    return max(item(check, f"{pair} loop path")["value"] for pair in pairs)


PHASES = {"U": ("Q1/Q2", "Q3/Q4"), "V": ("Q5/Q6", "Q7/Q8"), "W": ("Q9/Q10", "Q11/Q12")}


class Esc(unittest.TestCase):
    """CASE-032 and CASE-033 on boards/esc_rev1 and boards/esc_revB (the same placement, 1732 tracks, 618 vias;
    revB has the power-ground spine on the inner layers)."""

    @classmethod
    def setUpClass(cls):
        cls.rev1 = Context(ESC_REV1, board=Board.load(ESC_REV1), classes=FIXTURES / "esc_rev1_classes.json", planes=[])
        cls.revb = Context(ESC_REVB, board=Board.load(ESC_REVB), classes=FIXTURES / "esc_rev1_classes.json", planes=[])
        cls.e8_rev1 = power.check_e8(cls.rev1)
        cls.e8_revb = power.check_e8(cls.revb)

    def test_case_032_the_loop_of_phase_w(self):
        rev1 = {name: phase(self.e8_rev1, pairs) for name, pairs in PHASES.items()}
        revb = {name: phase(self.e8_revb, pairs) for name, pairs in PHASES.items()}
        # rev1: the loop of W is the largest of the three (notes: 11.41 nH against 6.57 and 6.16)
        self.assertGreater(rev1["W"], rev1["U"])
        self.assertGreater(rev1["W"], rev1["V"])
        self.assertAlmostEqual(rev1["U"], 18.0, delta=0.5)
        self.assertAlmostEqual(rev1["V"], 10.5, delta=0.5)
        self.assertAlmostEqual(rev1["W"], 41.3, delta=0.5)
        # its return leg is the long one: 33 mm from the low-side source of Q12 to the capacitor
        self.assertAlmostEqual(item(self.e8_rev1, "Q11/Q12 loop path")["legs_mm"]["return"], 33.25, delta=0.5)
        # revB: the loop of W is smaller than in rev1 (the spine: return leg 17 mm)
        self.assertLess(revb["W"], rev1["W"])
        self.assertAlmostEqual(revb["W"], 25.2, delta=0.5)
        self.assertAlmostEqual(item(self.e8_revb, "Q11/Q12 loop path")["legs_mm"]["return"], 17.14, delta=0.5)
        # U and V change by less than 15 % between the two boards (here: not at all)
        for name in ("U", "V"):
            self.assertLess(abs(revb[name] - rev1[name]) / rev1[name], 0.15)
            self.assertAlmostEqual(revb[name], rev1[name], delta=0.05)
        # NOT reproduced by a length of copper: "within 25 % of U and V". The notes' 6.95 nH against 6.70 and 6.09
        # come from the planes that lie over each other; the shortest copper path of W is still 1.4 x that of U.
        self.assertGreater(revb["W"] / revb["U"], 1.25)
        self.assertAlmostEqual(revb["W"] / revb["U"], 1.40, delta=0.05)

    def test_the_loop_area_is_the_placement_and_does_not_see_the_change(self):
        for pair in sum(PHASES.values(), ()):
            first, second = item(self.e8_rev1, f"{pair} loop area"), item(self.e8_revb, f"{pair} loop area")
            self.assertEqual(first["value"], second["value"])
            self.assertEqual(first["capacitor"], second["capacitor"])
        self.assertEqual(len(self.e8_rev1["items"]), 12)
        self.assertEqual({entry["capacitor"] for entry in self.e8_rev1["items"]}, {"C5", "C8", "C9", "C32"})
        self.assertAlmostEqual(item(self.e8_rev1, "Q5/Q6 loop area")["value"], 59.82, delta=0.05)

    def test_revb_judged_against_rev1_as_the_human_reference(self):
        reference = {"checks": [dict(self.e8_rev1, id="E8")]}
        context = Context(ESC_REVB, board=self.revb.board, classes=FIXTURES / "esc_rev1_classes.json", planes=[],
                          reference=reference)
        check = power.check_e8(context)
        self.assertEqual(len(check["items"]), 12)
        self.assertTrue(all(entry["pass"] for entry in check["items"]))
        worst = item(check, "Q11/Q12 loop path")
        self.assertAlmostEqual(worst["limit"], 41.33 * 1.10 * 1.02, delta=0.6)
        # and the other way round: rev1 against revB fails exactly on the pair the change repaired
        back = Context(ESC_REV1, board=self.rev1.board, classes=FIXTURES / "esc_rev1_classes.json", planes=[],
                       reference={"checks": [dict(self.e8_revb, id="E8")]})
        failing = [entry["item"] for entry in power.check_e8(back)["items"] if not entry["pass"]]
        self.assertEqual(failing, ["Q11/Q12 loop path"])

    def test_case_033_both_shunts_are_tapped_inside_their_pads(self):
        for context in (self.rev1, self.revb):
            check = power.check_e9(context)
            self.assertEqual(names(check), ["R22 taps in the pads", "R22 sense pair", "R22 sense to power copper",
                                            "R23 taps in the pads", "R23 sense pair", "R23 sense to power copper"])
            for shunt, taps in (("R22", ("R14.1", "R17.1")), ("R23", ("R18.1", "R20.1"))):
                entry = item(check, f"{shunt} taps in the pads")
                self.assertEqual(entry["value"], 1)
                self.assertTrue(entry["pass"])
                self.assertEqual(sorted(entry["tracks_mm"]), sorted(taps))
                for tap in taps:                      # 5.7 to 6.2 mm from the pad to the series resistor
                    self.assertGreater(entry["tracks_mm"][tap]["at the shunt"], 5.5)
                    self.assertLess(entry["tracks_mm"][tap]["at the shunt"], 6.3)
                    self.assertGreater(entry["tracks_mm"][tap]["to the amplifier"], 1.9)
            # measured, and a finding: the two tracks of a shunt go to pins on opposite sides of the amplifier
            # and never come nearer than 4.6 mm - no pair
            self.assertEqual(item(check, "R22 sense pair")["value"], 0.0)
            self.assertEqual(item(check, "R23 sense pair")["value"], 0.0)
            self.assertAlmostEqual(item(check, "R22 sense to power copper")["value"], 1.94, delta=0.02)
            self.assertAlmostEqual(item(check, "R23 sense to power copper")["value"], 3.79, delta=0.02)
            self.assertTrue(item(check, "R22 sense to power copper")["pass"])

    def test_gate_source_resistors_of_the_esc_sit_at_the_driver(self):
        check = power.check_e17(self.rev1)
        self.assertEqual(names(check), ["R26", "R27", "R28", "R29", "R30", "R31"])
        self.assertTrue(all(10.0 < entry["value"] < 16.0 for entry in check["items"]))
        self.assertFalse(any(entry["pass"] for entry in check["items"]))

    def test_gate_tracks_cross_the_moat_of_revb_far_from_the_tie(self):
        self.assertEqual(power.check_e18(self.rev1)["items"], [])            # rev1: no signal crosses a moat
        check = power.check_e18(self.revb)
        self.assertEqual(names(check), ["Net-(Q10-G)", "Net-(Q12-G)", "Net-(Q9-G)"])
        for entry in check["items"]:
            self.assertIn("on In2.Cu over In1.Cu, over a moat", entry["note"])
            self.assertAlmostEqual(entry["value"], 43.6, delta=0.6)          # the spine meets the ground at the battery pad
            self.assertFalse(entry["pass"])


if __name__ == "__main__":
    unittest.main()
