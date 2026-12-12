"""
Tests of the placement checks E4, E5, E6, E7, E19, E20 (task K-205; definitions: ACCEPTANCE.md section 6).

CASE-030 - "the generalised check must reproduce the hand-written one on its own board": the owner's fc_check.py
gives on the H743 master cap 64/68, buck 2/2, keepout 20/20, TOTAL 99/126 (C102 1.05 mm, C106 3.04 mm). Here
  * the owner's own measures are re-implemented on the checker's board model and give exactly these numbers;
  * the generalised checks are run on the same board and compared with his table, pair by pair.
Where the generalised check measures something else than the hand-written one (copper to copper instead of the
circle approximation, pad copper instead of part centres, the nearest pin instead of the pin named by hand) both
numbers are asserted, side by side.

No test starts KiCad. The small boards are the generated synth_g4_6layer (an LDO, an MCU, five capacitors) with
footprints moved in the model.
"""
from __future__ import annotations

import ast
import math
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

from pcbx.board import Board                                      # noqa: E402
from pcbx.checker import checks_place as cp                       # noqa: E402
from pcbx.checker import copper                                   # noqa: E402
from pcbx.checker.context import Context, capacitance_f           # noqa: E402

FIXTURES = Path(__file__).resolve().parent / "fixtures"
G4 = ROOT / "boards" / "synth_g4_6layer" / "synth_g4_6layer.kicad_pcb"
H743_PCB = ROOT / "boards" / "h743_fc" / "H743_FC.kicad_pcb"
FC_CHECK = ROOT / "sources" / "FC" / "H743_FC" / "fc_check.py"

G4_PARTS = {"U1": "ldo", "U2": "mcu", "C1": "capacitor", "C2": "capacitor", "C3": "capacitor", "C4": "capacitor",
            "C5": "capacitor", "R1": "resistor", "R2": "resistor", "R3": "resistor", "R4": "resistor", "R5": "resistor",
            "R6": "resistor", "D1": "led", "D2": "led", "J1": "connector", "J2": "connector"}
G4_NETS = {"+3V3": "power_rail", "+5V": "power_rail", "GND": "gnd", "/ADC_IN1": "analog", "/AIN1": "analog",
           "/BOOT0": "slow_digital", "/LED_GREEN": "slow_digital", "/LED_RED": "slow_digital", "/NRST": "slow_digital",
           "Net-(D1-A)": "slow_digital", "Net-(D2-A)": "slow_digital"}


def g4(moves=(), reference=None, opens=None, planes=("In1.Cu",), **classes_extra) -> Context:
    """The generated G4 board without its routing, with hand-written judge inputs; `moves`: (ref, x, y[, rot[, side]])."""
    board = Board.load(G4)
    board.strip_routing()
    for move in moves:
        ref, x, y = move[:3]
        board.move_footprint(ref, x, y, rot=move[3] if len(move) > 3 else None, side=move[4] if len(move) > 4 else None)
    classes = {"schema": 1, "nets": {net: {"class": name} for net, name in G4_NETS.items()},
               "parts": {ref: {"class": name, "sensitive": False, "noisy": False} for ref, name in G4_PARTS.items()},
               "ground_nets": ["GND"], "supply_nets": ["+3V3", "+5V"], "main_controller": "U2",
               "converters": [], "crystals": [], "buses": {}, "pairs": [], "decoupling": []}
    for key, value in classes_extra.items():
        if key == "sensitive":
            for ref in value:
                classes["parts"][ref]["sensitive"] = True
        elif key == "net_classes":
            for net, name in value.items():
                classes["nets"][net] = {"class": name}
        else:
            classes[key] = value
    return Context(G4, board=board, classes=classes, reference=reference, planes=list(planes),
                   drc={"unconnected_by_net": opens or {}})


def item(check: dict, name: str) -> dict:
    return next(entry for entry in check["items"] if entry["item"] == name)


def names(check: dict) -> list:
    return [entry["item"] for entry in check["items"]]


# ============================================================================================ small things
class Values(unittest.TestCase):
    def test_capacitor_values_are_read_from_the_value_field(self):
        cases = {"100n": 1e-7, "4.7u": 4.7e-6, "4u7": 4.7e-6, "22u 16V X5R": 22e-6, "100n/100V": 1e-7, "14p": 14e-12,
                 "0.1uF": 1e-7, "1u": 1e-6, "2.2uF/16V": 2.2e-6, "10000pF": 1e-8, "1n5": 1.5e-9, "47u 6V3": 47e-6,
                 "1\u00b5F": 1e-6, "10 uF": 1e-5}
        for text, farads in cases.items():
            self.assertAlmostEqual(capacitance_f(text), farads, delta=farads * 1e-9, msg=text)
        for text in ("0.01", "DNP", "", "X7R"):
            self.assertIsNone(capacitance_f(text), text)

    def test_loop_area_of_a_simple_and_of_a_crossed_path(self):
        self.assertAlmostEqual(cp.loop_area([(0, 0), (4, 0), (4, 3), (0, 3)]), 12.0)
        # the same corners in an order that crosses: two triangles of 3 mm2 each
        self.assertAlmostEqual(cp.loop_area([(0, 0), (4, 0), (0, 3), (4, 3)]), 6.0)
        self.assertEqual(cp.loop_area([(0, 0), (1, 1)]), 0.0)

    def test_bus_limits_of_a_small_and_of_a_large_board(self):
        self.assertEqual(cp.bus_limit("USB", 36.0, 36.0), 12.0)
        self.assertEqual(cp.bus_limit("SPI3", 36.0, 36.0), 12.0)
        self.assertEqual(cp.bus_limit("UART6", 36.0, 36.0), 15.0)
        self.assertEqual(cp.bus_limit("MOTOR", 36.0, 36.0), 15.0)
        self.assertIsNone(cp.bus_limit("I2C1", 36.0, 36.0))              # ACCEPTANCE names no target for it
        self.assertEqual(cp.bus_limit("I2C1", 60.0, 45.0), 52.5)         # otherwise: half of width + height
        self.assertEqual(cp.bus_limit("USB", 49.9, 50.0), 49.95)


# ============================================================================================ E4
class Decoupling(unittest.TestCase):
    def test_as_generated_no_capacitor_is_near_a_supply_pin(self):
        check = cp.check_e4(g4())
        # U2 has four supply input pins on +3V3 (1, 14, 15, 32); U1.3 (+5V) has no capacitor of 1 uF or less on its
        # net, U1.2 is an output: neither is an item of the first kind. C1 (10u) and C2 (22u) are the bulk items.
        self.assertEqual(names(check), ["U2.1", "U2.14", "U2.15", "U2.32", "C1", "C2"])
        self.assertFalse(any(entry["pass"] for entry in check["items"]))
        self.assertEqual(item(check, "U2.1")["limit"], 1.0)
        self.assertEqual(item(check, "C2")["limit"], 3.0)
        self.assertEqual(item(check, "C2")["pin"], "U1.2")               # 22u on +3V3: the LDO output is its power pin
        # two rounded pads corner to corner (corner radius 0.25 mm each): the distance of the two corner circles'
        # centres less both radii - 0.2 mm more than between the corners of the bounding rectangles
        centres = math.hypot((124.5 + 0.25) - (120.5 - 0.25), (99.35 + 0.25) - (93.8 - 0.25))
        self.assertAlmostEqual(item(check, "C2")["value"], centres - 2 * 0.25, delta=0.003)
        self.assertAlmostEqual(item(check, "C2")["value"], 7.040, delta=0.003)
        self.assertEqual(item(check, "C1")["pin"], "U1.3")

    def test_the_gap_is_copper_to_copper_to_the_nearest_small_capacitor(self):
        # C3 turned so that its +3V3 pad faces U2 pin 1, 0.5 mm from the pad edge
        check = cp.check_e4(g4(moves=[("C3", 133.05, 99.2, 180.0)]))
        pin = item(check, "U2.1")
        self.assertAlmostEqual(pin["value"], 0.5, delta=0.001)
        self.assertTrue(pin["pass"])
        self.assertEqual(pin["capacitor"], "C3")
        self.assertEqual(pin["pin_name"], "VDD")
        # the owner's quick measure for the same pair: centre distance minus half the smaller pad sides
        self.assertAlmostEqual(pin["fc_check_mm"], (135.8 - 134.05) - 0.5 - 0.25, delta=0.001)
        # pin 32 is served by the same capacitor, 2.4 mm away: every supply pin is judged on its own
        other = item(check, "U2.32")
        self.assertAlmostEqual(other["value"], 2.4, delta=0.05)          # corner to corner of two rounded pads
        self.assertFalse(other["pass"])
        self.assertEqual(other["capacitor"], "C3")

    def test_a_capacitor_under_the_pin_on_the_other_side_counts(self):
        check = cp.check_e4(g4(moves=[("C4", 142.2, 106.2, 0.0, "B")]))
        entry = item(check, "U2.14")
        self.assertEqual(entry["value"], 0.0)                            # projected: the pads overlap in the view
        self.assertTrue(entry["pass"])
        self.assertIn("other side", entry["note"])
        beside = item(check, "U2.15")                                    # the next pin: 0.05 mm beside the same pad
        self.assertAlmostEqual(beside["value"], 0.05, delta=0.001)
        self.assertTrue(beside["pass"])

    def test_a_bulk_capacitor_is_judged_against_its_power_pin_with_3_mm(self):
        # C2 below the LDO output pin: 2.9 mm from pad edge to pad edge
        check = cp.check_e4(g4(moves=[("C2", 121.0, 97.35 + 0.0, 0.0)]))
        entry = item(check, "C2")
        self.assertEqual(entry["pin"], "U1.2")
        self.assertAlmostEqual(entry["value"], (97.35 - 0.65) - 93.8, delta=0.001)
        self.assertTrue(entry["pass"])
        self.assertEqual(entry["kind"], "bulk")
        # a bulk capacitor is no "capacitor of 1 uF or less": it does not serve the supply pins of the first kind
        self.assertTrue(all(e["capacitor"] in ("C3", "C4") for e in check["items"] if e["kind"] == "small"))

    def test_an_enable_or_feedback_pin_on_a_rail_is_no_supply_pin(self):
        context = g4()
        pad = context.board.pad("U2.14")
        pad.pintype = "input"
        self.assertNotIn("U2.14", names(cp.check_e4(context)))

    def test_parts_that_are_not_populated_are_left_out(self):
        context = g4(moves=[("C3", 133.05, 99.2, 180.0)])
        context.board.fp("C3").dnp = True
        check = cp.check_e4(context)
        self.assertEqual(item(check, "U2.1")["capacitor"], "C4")         # the next one, far away
        self.assertFalse(item(check, "U2.1")["pass"])
        context = g4()
        context.board.fp("U2").dnp = True
        self.assertEqual(names(cp.check_e4(context)), ["C1", "C2"])

    def test_without_pin_types_the_pins_of_the_frozen_decoupling_list_are_taken(self):
        context = g4(decoupling=[{"cap": "C3", "ic": "U2", "pin": "32", "net": "+3V3", "gnd_net": "GND", "kind": "small",
                                  "value_f": 1e-7}])
        for fp in context.board.footprints:
            for pad in fp.pads:
                pad.pintype = ""
        check = cp.check_e4(context)
        self.assertEqual([n for n in names(check) if n.startswith("U")], ["U2.32"])
        self.assertIn("decoupling list", check["pin_types_from"])
        # with a pins.json the types come from the schematic, whatever the board file carries
        context.pins = {"pins": {"U2": {"1": {"name": "VDD", "type": "power_in"}, "32": {"name": "VDD", "type": "input"}}}}
        self.assertEqual([n for n in names(cp.check_e4(context)) if n.startswith("U")], ["U2.1"])

    def test_the_pairing_table_lists_every_capacitor_to_ground_with_its_nearest_pin(self):
        check = cp.check_e4(g4(moves=[("C3", 133.05, 99.2, 180.0)]))
        pairs = {entry["cap"]: entry for entry in check["pairs"]}
        self.assertEqual(sorted(pairs), ["C1", "C2", "C3", "C4", "C5"])
        self.assertEqual(pairs["C3"]["pin"], "U2.1")
        self.assertAlmostEqual(pairs["C3"]["gap_mm"], 0.5, delta=0.001)
        self.assertEqual(pairs["C5"]["pin"], "U2.4")                     # the 100n on /NRST: not a supply, still listed
        self.assertEqual(pairs["C1"]["pin"], "U1.3")


# ============================================================================================ E5
class Crystal(unittest.TestCase):
    """R3 stands in for a crystal (legs /AIN1 and /ADC_IN1, IC U2), R4 for a load capacitor on /ADC_IN1."""
    CRYSTAL = [{"ref": "R3", "nets": ["/ADC_IN1"], "load_caps": ["R4"], "ic": "U2"}]

    def routed(self, **kwargs) -> Context:
        context = g4(crystals=self.CRYSTAL, **kwargs)
        board = context.board
        start, end = board.pad("R3.2").pos, board.pad("U2.5").pos      # (115, 108) -> (135.8, 102.4)
        board.add_track("/ADC_IN1", "F.Cu", start, (118.0, 108.0), 0.2)
        board.add_track("/ADC_IN1", "F.Cu", (118.0, 108.0), (118.0, 102.4), 0.2)
        board.add_track("/ADC_IN1", "F.Cu", (118.0, 102.4), end, 0.2)
        board.add_track("/ADC_IN1", "F.Cu", (118.0, 108.0), (118.0, 114.0), 0.2)      # a branch to R4: not the leg
        board.add_track("/ADC_IN1", "F.Cu", (118.0, 114.0), board.pad("R4.1").pos, 0.2)
        return context

    def test_the_leg_is_the_copper_path_from_the_crystal_pad_to_the_ic_pin(self):
        context = self.routed()
        check = cp.check_e5(context)
        leg = item(check, "/ADC_IN1")
        expected = 3.0 + 5.6 + (135.8 - 118.0)
        self.assertAlmostEqual(leg["value"], expected, delta=0.01)
        self.assertAlmostEqual(leg["net_track_mm"], expected + 6.0 + 5.0, delta=0.01)   # with the branch
        # no reference was given: the board is judged as the human original, its own 26.4 mm is the limit
        self.assertTrue(leg["pass"])
        self.assertAlmostEqual(leg["limit"], expected, delta=0.01)
        self.assertIn("human reference", leg["note"])

    def test_the_human_reference_replaces_the_5_mm_only_when_it_is_longer(self):
        longer = {"checks": [{"id": "E5", "items": [{"item": "/ADC_IN1", "value": 30.0}]}]}
        leg = item(cp.check_e5(self.routed(reference=longer)), "/ADC_IN1")
        self.assertEqual(leg["limit"], 30.0)
        self.assertTrue(leg["pass"])
        shorter = {"checks": [{"id": "E5", "items": [{"item": "/ADC_IN1", "value": 3.0}]}]}
        leg = item(cp.check_e5(self.routed(reference=shorter)), "/ADC_IN1")
        self.assertEqual(leg["limit"], 5.0)
        self.assertFalse(leg["pass"])                                    # 26.4 mm against 5.0 mm

    def test_an_unrouted_leg_fails(self):
        check = cp.check_e5(g4(crystals=self.CRYSTAL, opens={"/ADC_IN1": 1}))
        leg = item(check, "/ADC_IN1")
        self.assertIsNone(leg["value"])
        self.assertFalse(leg["pass"])

    def test_foreign_track_and_vias_under_the_crystal(self):
        context = self.routed()
        board = context.board
        check = cp.check_e5(context)
        self.assertEqual(item(check, "R3 foreign track")["value"], 0.0)   # its own nets and ground do not count
        self.assertTrue(item(check, "R3 foreign vias")["pass"])
        x0, y0, x1, y1 = board.fp("R3").courtyard().bounds
        board.add_track("/LED_RED", "F.Cu", (x0 - 5.0, 108.0), (x1 + 5.0, 108.0), 0.2)   # straight through
        board.add_track("GND", "F.Cu", (x0 - 5.0, 108.3), (x1 + 5.0, 108.3), 0.2)        # ground: allowed
        board.add_via("/LED_RED", ((x0 + x1) / 2.0, 108.0), 0.6, 0.3)
        board.add_via("/LED_GREEN", (x1 + 0.2 + 0.29, 108.0), 0.6, 0.3)                   # land reaches into the area
        board.add_via("/LED_GREEN", (x1 + 0.2 + 0.31, 109.0), 0.6, 0.3)                   # just outside
        context._tracks = context._vias = None
        check = cp.check_e5(context)
        track = item(check, "R3 foreign track")
        self.assertAlmostEqual(track["value"], (x1 - x0) + 0.4, delta=0.01)   # courtyard grown by 0.2 mm each side
        self.assertFalse(track["pass"])
        self.assertEqual(item(check, "R3 foreign vias")["value"], 2)
        self.assertIn("F.Cu", track["note"])

    def test_the_layers_under_a_crystal_end_at_the_first_ground_plane(self):
        context = g4(crystals=self.CRYSTAL)                               # planes: In1.Cu
        fp = context.board.fp("R3")
        self.assertEqual(cp.crystal_layers(context, fp), ["F.Cu"])
        self.assertEqual(cp.crystal_layers(g4(planes=("In3.Cu",)), fp), ["F.Cu", "In1.Cu", "In2.Cu"])
        self.assertEqual(cp.crystal_layers(g4(planes=()), fp), ["F.Cu", "In1.Cu", "In2.Cu", "In3.Cu", "In4.Cu", "B.Cu"])
        x0, y0, x1, y1 = fp.courtyard().bounds
        context.board.add_track("/LED_RED", "In2.Cu", (x0 - 5.0, 108.0), (x1 + 5.0, 108.0), 0.2)   # below the plane
        self.assertEqual(item(cp.check_e5(context), "R3 foreign track")["value"], 0.0)
        deep = g4(crystals=self.CRYSTAL, planes=("In3.Cu",))
        deep.board.add_track("/LED_RED", "In2.Cu", (x0 - 5.0, 108.0), (x1 + 5.0, 108.0), 0.2)
        self.assertGreater(item(cp.check_e5(deep), "R3 foreign track")["value"], 1.0)

    def test_the_load_capacitor_gap(self):
        check = cp.check_e5(g4(crystals=self.CRYSTAL))
        far = item(check, "R4 - R3")
        self.assertTrue(4.7 < far["value"] < 5.0, far["value"])          # R4.1 at (113, 114), R3.2 at (115, 108)
        self.assertFalse(far["pass"])
        near = cp.check_e5(g4(crystals=self.CRYSTAL, moves=[("R4", 118.0, 108.0)]))
        self.assertAlmostEqual(item(near, "R4 - R3")["value"], 116.5 - 115.5, delta=0.001)
        self.assertTrue(item(near, "R4 - R3")["pass"])


class CopperPath(unittest.TestCase):
    def test_a_path_goes_through_vias_and_joins_in_the_middle_of_a_track(self):
        context = g4()
        board = context.board
        a, b = board.pad("R1.1"), board.pad("U2.2")                       # U2.2 has no net in the file: use R2.1
        b = board.pad("R2.1")
        board.add_track("/LED_GREEN", "F.Cu", a.pos, (119.0, 112.0), 0.2)
        board.add_via("/LED_GREEN", (119.0, 112.0), 0.6, 0.3)
        board.add_track("/LED_GREEN", "B.Cu", (119.0, 112.0), (119.0, 120.0), 0.2)       # 8 mm on the other side
        board.add_track("/LED_GREEN", "B.Cu", (119.0, 115.0), (125.0, 115.0), 0.2)       # joins the middle of it
        graph = copper.TrackGraph(context, "/LED_GREEN")
        start = graph.attach_pad(a)
        self.assertAlmostEqual(graph.shortest(start, graph._node((125.0, 115.0), "B.Cu")), 2.0 + 3.0 + 6.0, delta=0.001)
        self.assertAlmostEqual(graph.shortest(start, graph._node((119.0, 120.0), "B.Cu")), 2.0 + 8.0, delta=0.001)
        self.assertIsNone(copper.path_length(context, "/LED_GREEN", a, b))               # R2.1 is not on these tracks


# ============================================================================================ E6
class SensitiveAndNoisy(unittest.TestCase):
    def context(self, x: float) -> Context:
        # R4 is the sensitive part; the net /LED_GREEN plays a switch node (pads R1.1 at (119, 110) and a U2 pin)
        return g4(moves=[("R4", x, 110.0)], sensitive=["R4"], net_classes={"/LED_GREEN": "switch_node"})

    def test_a_pair_closer_than_3_mm_fails_and_a_pair_beyond_12_mm_is_no_item(self):
        check = cp.check_e6(self.context(123.0))                           # pad edge to pad edge 2.0 mm
        self.assertEqual(check["sensitive_parts"], ["R4"])
        self.assertEqual(check["noisy_items"], ["switch node /LED_GREEN"])
        entry = item(check, "R4 - switch node /LED_GREEN")
        self.assertAlmostEqual(entry["value"], 2.0, delta=0.01)
        self.assertFalse(entry["pass"])
        self.assertEqual(entry["limit"], 3.0)
        self.assertTrue(item(cp.check_e6(self.context(125.0)), "R4 - switch node /LED_GREEN")["pass"])     # 4.0 mm
        far = g4(moves=[("R4", 104.0, 124.0), ("U2", 150.0, 90.0)], sensitive=["R4"], net_classes={"/LED_GREEN": "switch_node"})
        self.assertEqual(cp.check_e6(far)["items"], [])

    def test_routed_copper_of_the_noisy_net_counts_and_layers_do_not_matter(self):
        context = self.context(125.0)
        context.board.add_track("/LED_GREEN", "B.Cu", (119.0, 110.0), (124.0, 113.0), 0.2)   # passes under R4 on the back
        entry = item(cp.check_e6(context), "R4 - switch node /LED_GREEN")
        self.assertLess(entry["value"], 3.0)
        self.assertFalse(entry["pass"])

    def test_inductors_usb_and_video_are_noisy_and_a_part_on_the_noisy_net_itself_is_not_judged(self):
        context = g4(sensitive=["R5", "C5"],
                     converters=[{"ic": "U1", "inductor": "C2", "switch_net": "+3V3", "vin_net": "+5V", "gnd_net": "GND"}],
                     pairs=[{"p": "/NRST", "n": "/BOOT0", "kind": "usb"}], buses={"VIDEO": ["/ADC_IN1"]})
        check = cp.check_e6(context)
        self.assertEqual(check["noisy_items"], ["inductor C2", "USB copper", "video copper"])
        # R5 and C5 sit on /NRST, the "USB" net of this test: no pair with USB copper
        self.assertFalse(any(entry["noisy"] == "USB copper" for entry in check["items"]))
        self.assertTrue(all(entry["sensitive"] in ("R5", "C5") for entry in check["items"]))


# ============================================================================================ E7, E19, E20
class Converter(unittest.TestCase):
    CONVERTER = [{"ic": "U1", "inductor": "C2", "switch_net": "+3V3", "vin_net": "+5V", "vout_net": "+3V3",
                  "gnd_net": "GND", "vin_pin": "3", "gnd_pin": "1", "sw_pin": "2", "output_caps": ["C4"]}]

    def test_switch_node_distance_is_manhattan_between_the_pad_centres(self):
        check = cp.check_e7(g4(converters=self.CONVERTER))
        entry = item(check, "U1 switch node")
        self.assertAlmostEqual(entry["value"], (125.0 - 120.0) + (100.0 - 93.0), delta=0.001)
        self.assertFalse(entry["pass"])
        near = cp.check_e7(g4(converters=self.CONVERTER, moves=[("C2", 122.0, 95.0)]))
        self.assertAlmostEqual(item(near, "U1 switch node")["value"], 1.0 + 2.0, delta=0.001)
        self.assertTrue(item(near, "U1 switch node")["pass"])

    def test_the_hot_loop_and_its_human_reference(self):
        moves = [("C1", 120.0, 97.0, 180.0)]                              # +5V pad at (121, 97), GND pad at (119, 97)
        own = cp.check_e7(g4(converters=self.CONVERTER, moves=moves))
        loop = item(own, "U1 hot loop")
        self.assertAlmostEqual(loop["value"], (4.6 + 2.0) / 2.0 * 4.0, delta=0.001)     # a trapezoid of 13.2 mm2
        self.assertEqual(loop["capacitor"], "C1")
        self.assertTrue(loop["pass"])                                     # judged as the reference itself
        self.assertIn("this is the reference", loop["note"])

        def reference(value):
            return {"checks": [{"id": "E7", "items": [{"item": "U1 hot loop", "value": value}]}]}

        worse = item(cp.check_e7(g4(converters=self.CONVERTER, moves=moves, reference=reference(10.0))), "U1 hot loop")
        self.assertFalse(worse["pass"])
        self.assertAlmostEqual(worse["limit"], 10.2, delta=0.001)         # the human value with 2 % tolerance
        same = item(cp.check_e7(g4(converters=self.CONVERTER, moves=moves, reference=reference(13.0))), "U1 hot loop")
        self.assertTrue(same["pass"])                                     # 13.2 <= 13.26
        # the human check has no such item: left out for everybody
        none = cp.check_e7(g4(converters=self.CONVERTER, moves=moves, reference={"checks": [{"id": "E7", "items": []}]}))
        self.assertEqual(names(none), ["U1 switch node"])

    def test_the_input_capacitor_is_the_one_nearest_to_the_vin_pin(self):
        # C1 stays far away but a second capacitor on +5V sits at the pin: C3 re-netted for this test
        context = g4(converters=self.CONVERTER, moves=[("C3", 123.3, 96.0, 90.0)])
        for pad in context.board.fp("C3").pads:
            pad.net = "+5V" if pad.net == "+3V3" else pad.net
        loop = item(cp.check_e7(context), "U1 hot loop")
        self.assertEqual(loop["capacitor"], "C3")

    def test_switching_parts_under_the_controller(self):
        check = cp.check_e19(g4(converters=self.CONVERTER))
        # the inductor (C2 here), the output capacitor C4, C3 with a pad on the switch net, the converter IC
        self.assertEqual(names(check), ["C2", "C3", "C4", "U1"])
        self.assertTrue(all(entry["pass"] for entry in check["items"]))
        under = cp.check_e19(g4(converters=self.CONVERTER, moves=[("U1", 140.0, 102.0, 0.0, "B")]))
        self.assertEqual(item(under, "U1")["value"], 1)
        self.assertFalse(item(under, "U1")["pass"])
        same_side = cp.check_e19(g4(converters=self.CONVERTER, moves=[("U1", 140.0, 102.0)]))
        self.assertTrue(item(same_side, "U1")["pass"])                    # beside it on the same side is not "under"
        outside = cp.check_e19(g4(converters=self.CONVERTER, moves=[("U1", 120.0, 102.0, 0.0, "B")]))
        self.assertTrue(item(outside, "U1")["pass"])
        self.assertEqual(cp.check_e19(g4(converters=self.CONVERTER, main_controller=None))["items"], [])

    def test_output_capacitors_are_the_bulk_capacitors_on_the_output_net(self):
        # a converter whose switch net carries no capacitor: what is left are the output capacitors
        converter = dict(self.CONVERTER[0], inductor="R1", switch_net="/LED_GREEN", output_caps=["C4"])
        context = g4(converters=[converter])
        self.assertEqual({ref: round(context.capacitor_value(ref) * 1e9) for ref in ("C2", "C3", "C4")},
                         {"C2": 22000, "C3": 100, "C4": 100})            # nF
        # without the classifier's electrical set: every capacitor above 1 uF between +3V3 and ground; the
        # classifier's own `output_caps` (C4, dealt out by distance) does not decide
        self.assertEqual(cp.output_capacitors(context, converter), ["C2"])
        # with the set: the 100 nF capacitors at the loads of the rail are no switching parts
        with_set = dict(converter, output_cap_candidates=["C2", "C3", "C4"])
        self.assertEqual(cp.output_capacitors(g4(converters=[with_set]), with_set), ["C2"])
        self.assertEqual(names(cp.check_e19(g4(converters=[with_set]))), ["C2", "R1", "U1"])
        # the same items wherever the parts lie
        moved = g4(converters=[with_set], moves=[("C4", 121.0, 95.0), ("C2", 150.0, 110.0)])
        self.assertEqual(names(cp.check_e19(moved)), ["C2", "R1", "U1"])
        # a capacitor without a readable value counts when the classifier lists it as an output capacitor
        self.assertIsNone(context.capacitor_value("C9"))                  # no such part: no value
        listed = dict(with_set, output_cap_candidates=["C2", "C9"], output_caps=["C9"])
        self.assertEqual(cp.output_capacitors(context, listed), ["C2", "C9"])
        self.assertEqual(cp.output_capacitors(context, dict(listed, output_caps=[])), ["C2"])

    def test_bus_nets_from_the_controller(self):
        # the G4 board is 60 x 45 mm: every bus net has the target 0.5 x (60 + 45) = 52.5 mm
        check = cp.check_e20(g4(buses={"UART1": ["/NRST"], "I2C1": ["/LED_GREEN", "/LED_RED"], "SPI9": ["/AIN1"]}))
        self.assertEqual(check["board_mm"], [60.0, 45.0])
        self.assertEqual(names(check), ["/LED_GREEN", "/LED_RED", "/NRST"])   # /AIN1 does not start at the controller
        self.assertTrue(all(entry["limit"] == 52.5 for entry in check["items"]))
        nrst = item(check, "/NRST")
        pin = g4().board.pad("U2.4").pos
        farthest = max(abs(pin[0] - x) + abs(pin[1] - y) for x, y in ((151.0, 110.0), (153.0, 104.0)))   # C5.1, R5.2
        self.assertAlmostEqual(nrst["value"], farthest, delta=0.001)


# ============================================================================================ the owner's board
def caps_table() -> dict:
    """The CAPS dict of the owner's fc_check.py, read out of its source."""
    text = FC_CHECK.read_text(encoding="utf-8")
    start = text.index("CAPS = {")
    return ast.literal_eval(text[start + len("CAPS = "):text.index("}", start) + 1])


def fc_check_groups(board: Board) -> dict:
    """The owner's fc_check.py re-implemented on the checker's board model: {group: [passed, rows]}."""
    x0, y0, x1, y1 = board.bounds()
    width, height = x1 - x0, y1 - y0
    groups = {"outline": [0, 0], "cap": [0, 0], "net": [0, 0], "buck": [0, 0], "imu": [0, 0], "keepout": [0, 0],
              "under_mcu": [0, 0]}
    values = {}

    def record(group, ok, key=None, value=None):
        groups[group][0] += bool(ok)
        groups[group][1] += 1
        if key is not None:
            values[key] = value

    for fp in board.footprints:
        if fp.ref.startswith("H") or not fp.pads:
            continue
        if not all(x0 - 0.01 <= p.pos[0] <= x1 + 0.01 and y0 - 0.01 <= p.pos[1] <= y1 + 0.01 for p in fp.pads):
            record("outline", False)
    for cap, (ic, pin, limit, rule) in caps_table().items():
        c, i = board.fp(cap), board.fp(ic)
        ip = i.pad(pin)
        candidates = [p for p in c.pads if p.net == ip.net] or c.pads
        g = min(cp.fc_check_gap(p, ip) for p in candidates)
        side_ok = c.side == i.side or rule == "under_ok"
        record("cap", (g <= limit and side_ok) or c.dnp, cap, g)
    mcu = board.fp("U101")
    targets = [("USB_D", 12), ("UART", 15), ("SPI2", 12), ("SPI3", 12), ("OSD_CS", 12), ("FLASH_CS", 12)]
    for pad in mcu.pads:
        net = pad.net or ""
        target = next((t for key, t in targets if key in net), None)
        if re.fullmatch(r"/M[1-8]", net):
            target = 15
        if target is None or "GND" in net:
            continue
        ends = [q for fp in board.footprints if fp.ref != "U101" and not fp.dnp for q in fp.pads if q.net == net]
        if not ends:
            continue
        length = max(abs(q.pos[0] - pad.pos[0]) + abs(q.pos[1] - pad.pos[1]) for q in ends)
        record("net", length <= target, net, length)
    for ic, inductor in (("U301", "L301"), ("U302", "L302")):
        a, b = board.fp(ic), board.fp(inductor)
        sw = [p for p in a.pads if p.net and "SW" in p.net]
        lp = [q for q in b.pads if q.net == sw[0].net]
        d = min(abs(q.pos[0] - s.pos[0]) + abs(q.pos[1] - s.pos[1]) for q in lp for s in sw)
        record("buck", d <= 3, ic, d)
    cx, cy = x0 + width / 2, y0 + height / 2
    for imu in ("U204", "U205"):
        fp = board.fp(imu)
        record("imu", math.hypot(fp.x - cx, fp.y - cy) <= 6)
    for sensitive in ("U204", "U205", "U206", "U207", "Y501"):
        for noisy in ("L301", "L302", "U301", "U302"):
            a, b = board.fp(sensitive), board.fp(noisy)
            d = math.hypot(a.x - b.x, a.y - b.y)
            record("keepout", d >= 8, f"{sensitive}-{noisy}", d)
    xs, ys = [p.pos[0] for p in mcu.pads], [p.pos[1] for p in mcu.pads]
    outputs = ("C305", "C306", "C307", "C313", "C314", "C315", "C316", "C330", "C331")
    for fp in board.footprints:
        if fp.side != mcu.side and min(xs) <= fp.x <= max(xs) and min(ys) <= fp.y <= max(ys):
            if fp.ref.startswith("L3") or fp.ref in ("U301", "U302") or fp.ref in outputs:
                record("under_mcu", False)
    return {"groups": groups, "values": values,
            "total": [sum(g[0] for g in groups.values()), sum(g[1] for g in groups.values())]}


class H743(unittest.TestCase):
    """CASE-030 on boards/h743_fc (Rev B master)."""

    @classmethod
    def setUpClass(cls):
        cls.board = Board.load(H743_PCB)
        cls.context = Context(H743_PCB, board=cls.board, classes=FIXTURES / "h743_fc_classes.json",
                              pins=FIXTURES / "h743_fc_pins.json", planes=["In1.Cu", "In6.Cu"])
        cls.fc = fc_check_groups(cls.board)
        cls.caps = caps_table()

    def test_the_owners_own_check_is_reproduced_on_the_board_model(self):
        groups = self.fc["groups"]
        self.assertEqual(groups["cap"], [64, 68])
        self.assertEqual(groups["buck"], [2, 2])
        self.assertEqual(groups["keepout"], [20, 20])
        self.assertEqual(self.fc["total"], [99, 126])
        self.assertAlmostEqual(self.fc["values"]["C102"], 1.05, delta=0.005)
        self.assertAlmostEqual(self.fc["values"]["C106"], 3.04, delta=0.005)
        failing = sorted(cap for cap, (ic, pin, limit, rule) in self.caps.items() if self.fc["values"][cap] > limit)
        self.assertEqual(failing, ["C102", "C106", "C306", "C503"])

    def test_case_030_decoupling_pairs_of_the_owners_table(self):
        check = cp.check_e4(self.context)
        self.assertEqual(check["pin_types_from"], "pins.json")
        pairs = {entry["cap"]: entry for entry in check["pairs"]}
        same = [cap for cap, (ic, pin, _limit, _rule) in self.caps.items() if pairs.get(cap, {}).get("pin") == f"{ic}.{pin}"]
        self.assertEqual(len(self.caps), 68)
        self.assertGreaterEqual(len(same), 60)
        self.assertEqual(len(same), 60)                                    # measured
        different = {cap: pairs.get(cap, {}).get("pin") for cap in self.caps if cap not in same}
        self.assertEqual(different, {"C106": "U101.6", "C302": "U301.9", "C327": "U101.50",
                                     # no pad on ground: bootstrap and series capacitors are not in the table
                                     "C304": None, "C312": None, "C508": None, "C509": None, "C510": None})
        # C102 at U101 pin 27: 1.05 mm by the owner's measure, 1.045 mm copper to copper
        self.assertEqual(pairs["C102"]["pin"], "U101.27")
        self.assertAlmostEqual(pairs["C102"]["fc_check_mm"], 1.05, delta=0.02)
        self.assertAlmostEqual(pairs["C102"]["gap_mm"], 1.045, delta=0.005)
        # C106: the owner's table names U101 pin 100 (3.04 mm by his measure, 2.35 mm copper to copper); the pad
        # nearest to C106 is U101 pin 6 (VBAT, on the same net), 0.12 mm away, under it on the other side
        c106 = next(p for p in self.board.fp("C106").pads if p.net == "/3V3_MCU")
        pin100, pin6 = self.board.pad("U101.100"), self.board.pad("U101.6")
        self.assertAlmostEqual(cp.fc_check_gap(c106, pin100), 3.04, delta=0.02)
        self.assertAlmostEqual(cp.gap(c106, pin100), 2.351, delta=0.005)
        self.assertAlmostEqual(cp.gap(c106, pin6), 0.121, delta=0.005)
        self.assertEqual(pairs["C106"]["pin"], "U101.6")

    def test_case_030_what_e4_scores(self):
        check = cp.check_e4(self.context)
        small = [entry for entry in check["items"] if entry["kind"] == "small"]
        bulk = [entry for entry in check["items"] if entry["kind"] == "bulk"]
        self.assertEqual((len(small), len(bulk)), (31, 17))
        failing = {entry["item"]: (entry["value"], entry.get("capacitor") or entry.get("pin"))
                   for entry in check["items"] if not entry["pass"]}
        # three of the four failures of the owner's check, by the copper-to-copper gap:
        self.assertAlmostEqual(failing["U101.27"][0], 1.045, delta=0.005)      # C102, his 1.05
        self.assertEqual(failing["U101.27"][1], "C102")
        self.assertAlmostEqual(failing["U502.21"][0], 1.049, delta=0.005)      # C503, his 1.53
        self.assertAlmostEqual(failing["C306"][0], 3.125, delta=0.005)         # at L301.2, his 3.40
        self.assertEqual(failing["C306"][1], "L301.2")
        # the fourth, C106, passes here (0.12 mm from the VBAT pin); instead the VBAT pin itself has no capacitor
        # of 1 uF or less within 1 mm: a finding the hand-written table does not have
        self.assertAlmostEqual(failing["U101.6"][0], 1.79, delta=0.01)
        self.assertEqual(sorted(failing), ["C306", "U101.27", "U101.6", "U502.21"])
        self.assertTrue(item(check, "C106")["pass"])
        # a regulator output is not a supply INPUT pin: the LDO output U305.5 is judged through its bulk capacitor
        self.assertNotIn("U305.5", names(check))
        self.assertEqual(item(check, "U101.100")["capacitor"], "C105")

    def test_case_030_converters(self):
        check = cp.check_e7(self.context)
        self.assertEqual(names(check), ["U301 switch node", "U301 hot loop", "U302 switch node", "U302 hot loop"])
        for ic in ("U301", "U302"):
            entry = item(check, f"{ic} switch node")
            self.assertTrue(entry["pass"], ic)
            self.assertAlmostEqual(entry["value"], self.fc["values"][ic], delta=0.005)   # the owner's own number
        self.assertAlmostEqual(item(check, "U301 switch node")["value"], 2.97, delta=0.01)
        self.assertAlmostEqual(item(check, "U302 switch node")["value"], 2.54, delta=0.01)
        self.assertEqual(item(check, "U301 hot loop")["capacitor"], "C303")
        self.assertEqual(item(check, "U302 hot loop")["capacitor"], "C311")
        self.assertAlmostEqual(item(check, "U301 hot loop")["value"], 2.217, delta=0.01)
        self.assertAlmostEqual(item(check, "U302 hot loop")["value"], 1.196, delta=0.01)

    def test_case_030_keep_out_group(self):
        # the owner's measure is centre to centre: at least 8 mm for all 20 pairs (smallest 8.7 mm)
        centre = {key: value for key, value in self.fc["values"].items() if "-" in key and key[0] in "UY"}
        self.assertEqual(len(centre), 20)
        self.assertGreaterEqual(min(centre.values()), 8.0)
        self.assertAlmostEqual(min(centre.values()), 8.7, delta=0.05)
        # E6 measures copper to copper against the noisy COPPER (switch node, inductor pads): the same parts are
        # 4.79 mm apart or more - every pair of the group passes the 3 mm of the hard rule
        check = cp.check_e6(self.context)
        group = [entry for entry in check["items"] if entry["sensitive"] in ("U204", "U205", "U206", "U207", "Y501")
                 and (entry["noisy"].startswith("inductor") or entry["noisy"].startswith("switch node"))]
        self.assertTrue(group)
        self.assertTrue(all(entry["pass"] for entry in group))
        self.assertAlmostEqual(min(entry["value"] for entry in group), 4.79, delta=0.02)
        self.assertEqual(check["noisy_items"], ["switch node /Power/BUCK1_SW", "switch node /Power/BUCK2_SW",
                                                "inductor L301", "inductor L302", "USB copper", "video copper"])
        # what the notes found as well (FINDINGS.md BK-3: "crystal over the 5 V converter"): Y101 lies over the
        # switch node of buck 1 in the view of the board
        self.assertEqual(item(check, "Y101 - switch node /Power/BUCK1_SW")["value"], 0.0)

    def test_crystals_of_the_h743(self):
        check = cp.check_e5(self.context)
        self.assertAlmostEqual(item(check, "/MCU/HSE_IN")["net_track_mm"], 2.33, delta=0.02)    # the fast-net table
        self.assertAlmostEqual(item(check, "/MCU/HSE_OUT")["net_track_mm"], 5.49, delta=0.02)
        self.assertAlmostEqual(item(check, "/MCU/HSE_IN")["value"], 1.19, delta=0.02)           # crystal pad -> MCU pin
        self.assertAlmostEqual(item(check, "/MCU/HSE_OUT")["value"], 4.39, delta=0.02)
        self.assertTrue(item(check, "/MCU/HSE_OUT")["pass"])
        for leg in ("/Memory_OSD/OSD_XFB", "/Memory_OSD/OSD_XIN"):                               # longer than 5 mm:
            self.assertGreater(item(check, leg)["value"], 5.0)                                   # the human's own
            self.assertTrue(item(check, leg)["pass"])                                            # length is the limit
        self.assertAlmostEqual(item(check, "C113 - Y101")["value"], 0.5, delta=0.01)
        self.assertAlmostEqual(item(check, "C114 - Y101")["value"], 0.535, delta=0.01)
        self.assertEqual(item(check, "Y101 foreign track")["value"], 0.0)
        self.assertEqual(item(check, "Y101 foreign vias")["value"], 4)      # vias of the supplies under the crystal
        self.assertEqual(item(check, "Y501 foreign vias")["value"], 7)

    def test_under_the_controller_and_bus_targets(self):
        under = cp.check_e19(self.context)
        self.assertEqual(len(under["items"]), 15)
        self.assertTrue(all(entry["pass"] for entry in under["items"]))
        self.assertEqual(self.fc["groups"]["under_mcu"], [0, 0])            # the owner's check finds none either
        buses = cp.check_e20(self.context)
        self.assertEqual(buses["board_mm"], [36.0, 36.0])
        self.assertEqual(len(buses["items"]), 38)                            # 8 motor, 12 SPI, 16 UART, 2 USB
        self.assertEqual(sum(1 for entry in buses["items"] if entry["pass"]), 16)
        # the nets the owner's check has too give the same Manhattan lengths
        for net in ("/USB_DM", "/SPI2_MISO", "/SPI3_SCK", "/M1", "/UART6_TX"):
            self.assertAlmostEqual(item(buses, net)["value"], self.fc["values"][net], delta=0.005, msg=net)
        self.assertFalse(item(buses, "/USB_DM")["pass"])                     # 35 mm against 12: his check says so too


if __name__ == "__main__":
    unittest.main()
