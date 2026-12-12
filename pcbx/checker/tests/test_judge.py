"""
Tests of the judge inputs (pcbx.checker.judge, task K-203): the pad currents by rule (ACCEPTANCE_NOTES N-011,
N-016, N-019e), the checks of a classes.json, and the ONE COMMAND that makes the four files of a board nobody
looks at.

The rule tests work on the generated G4 board with classes, currents, pin types and part records given here - no
KiCad, no engine. `TheCommand` starts the rules engine and KiCad on the small LED board (skipped with
PCBX_QUICK=1).
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import unittest
import uuid
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

from pcbx.board import Board                                      # noqa: E402
from pcbx.checker import CheckerError, judge                      # noqa: E402
from pcbx.checker.context import Context                          # noqa: E402

QUICK = os.environ.get("PCBX_QUICK") == "1"
G4 = ROOT / "boards" / "synth_g4_6layer" / "synth_g4_6layer.kicad_pcb"
LED = ROOT / "boards" / "synth_led_2layer" / "synth_led_2layer.kicad_pcb"
H743 = ROOT / "boards" / "h743_fc" / "H743_FC.kicad_pcb"
FIXTURES = Path(__file__).resolve().parent / "fixtures"
SCRATCH = ROOT / "tmp" / "checker"

# The G4 board: J1 (+5V, GND) -> U1 AMS1117 (GND, +3V3, +5V); C1 10u on +5V, C2 22u and C3 / C4 100n on +3V3;
# U2 STM32G431 (pin 1 +3V3); R5 10k from +3V3 to /NRST; R4 and R6 10k to GND; D1 / D2 to GND.
CLASSES = {
    "nets": {"+5V": {"class": "power_rail", "voltage_v": 5.0}, "+3V3": {"class": "power_rail", "voltage_v": 3.3},
             "GND": {"class": "gnd", "voltage_v": 0.0}, "/NRST": {"class": "slow_digital"}},
    "supply_nets": ["+3V3", "+5V"], "ground_nets": ["GND"],
    "parts": {"J1": {"class": "connector"}, "J2": {"class": "connector"}, "U1": {"class": "ldo", "role": "regulator"},
              "U2": {"class": "mcu", "role": "main_controller"},
              "C1": {"class": "capacitor", "role": "bulk"}, "C2": {"class": "capacitor", "role": "bulk"},
              "C3": {"class": "capacitor", "role": "decoupling"}, "C4": {"class": "capacitor", "role": "decoupling"},
              "C5": {"class": "capacitor", "role": "filter"},
              "R1": {"class": "resistor"}, "R2": {"class": "resistor"}, "R3": {"class": "resistor"},
              "R4": {"class": "resistor"}, "R5": {"class": "resistor"}, "R6": {"class": "resistor"},
              "D1": {"class": "led"}, "D2": {"class": "led"}},
}
RECORDS = {"U1": {"class": "ldo", "part": "re:^(AMS|LM|LD|NCP|TLV|AZ|SPX|BL|LMS)1117"},
           "U2": {"class": "mcu", "part": "re:^STM32G4"},
           "C1": {"class": "capacitor", "farads": 1.0e-5}, "C2": {"class": "capacitor", "farads": 2.2e-5},
           "C3": {"class": "capacitor", "farads": 1.0e-7}, "C4": {"class": "capacitor", "farads": 1.0e-7},
           "R4": {"class": "resistor", "ohms": 1.0e4}, "R5": {"class": "resistor", "ohms": 1.0e4},
           "R6": {"class": "resistor", "ohms": 1.0e4}}
CURRENTS = {"nets": {"+5V": {"amps": 1.0}, "+3V3": {"amps": 0.8}, "GND": {"amps": 1.0}}}


def pads(classes=None, currents=None, pins=None, records=None, board=None):
    """(values, rules, summary) of pad_currents on the G4 board with what is given changed."""
    merged = dict(CLASSES)
    for key, value in (classes or {}).items():
        merged[key] = {**CLASSES.get(key, {}), **value} if isinstance(value, dict) else value
    return judge.pad_currents(board or Board.load(G4), merged, currents or CURRENTS, {"pins": pins or {}},
                              {**RECORDS, **(records or {})})


class Work:
    def __enter__(self) -> Path:
        self.path = SCRATCH / f"test_judge_{uuid.uuid4().hex[:8]}"
        self.path.mkdir(parents=True)
        return self.path

    def __exit__(self, *_exc):
        shutil.rmtree(self.path, ignore_errors=True)


# ============================================================================================ the rules
class PadCurrents(unittest.TestCase):
    def test_n_016_1_a_capacitor_carries_nothing_unless_it_is_large_or_at_a_converter(self):
        values, rules, _summary = pads()
        self.assertEqual(values["+3V3"]["C3.1"], 0.0)
        self.assertEqual(rules["+3V3"]["C3.1"], "capacitor of 1 uF or less (0.1 uF)")
        self.assertEqual(values["GND"]["C3.2"], 0.0)
        # 22 uF and 10 uF: above 1 uF, the net's current - a pad without an entry counts with it
        self.assertNotIn("C2.1", values["+3V3"])
        self.assertNotIn("C1.1", values.get("+5V", {}))
        # N-022d: a capacitor whose value nobody can read ("0"): what is not known counts with the net's current
        unreadable = pads(records={"C3": {"class": "capacitor", "farads": 0.0}})
        self.assertNotIn("C3.1", unreadable[0]["+3V3"])
        self.assertEqual(unreadable[0]["+3V3"]["C4.1"], 0.0)
        self.assertEqual(unreadable[2]["by_rule"]["capacitor with load"], pads()[2]["by_rule"]["capacitor with load"] + 2)
        # exactly 1 uF is "1 uF or less"
        one = pads(records={"C2": {"class": "capacitor", "farads": 1.0e-6}})[0]
        self.assertEqual(one["+3V3"]["C2.1"], 0.0)
        # a 100 nF capacitor that is the output capacitor of a converter, or the DC link of a half bridge
        at_converter = pads(classes={"converters": [{"ic": "U1", "output_caps": ["C3"], "input_caps": []}]})[0]
        self.assertNotIn("C3.1", at_converter["+3V3"])
        self.assertEqual(at_converter["+3V3"]["C4.1"], 0.0)
        link = pads(classes={"half_bridges": [{"high": "Q1", "low": "Q2", "caps": ["C4"]}]})[0]
        self.assertNotIn("C4.1", link["+3V3"])
        by_role = pads(classes={"parts": {"C3": {"class": "capacitor", "role": "input_cap"}}})[0]
        self.assertNotIn("C3.1", by_role["+3V3"])

    def test_n_016_2_a_resistor_carries_v_over_r(self):
        values, rules, _summary = pads()
        self.assertEqual(values["+3V3"]["R5.1"], 0.00033)                  # a pull-up: 3.3 V / 10 k
        self.assertEqual(rules["+3V3"]["R5.1"], "resistor: 3.3 V / 10000 ohm")
        # R4 lies between GND and a net of unknown voltage: that net may stand at the highest supply (5 V)
        self.assertEqual(values["GND"]["R4.2"], 0.0005)
        self.assertEqual(rules["GND"]["R4.2"], "resistor: 5 V / 10000 ohm (no known voltage above 0 V: the highest "
                                               "supply voltage)")
        # never more than the net's current
        small = pads(records={"R5": {"class": "resistor", "ohms": 1.0}})[0]
        self.assertNotIn("R5.1", small["+3V3"])
        # a shunt and a 0 ohm link pass the net's current; so does a resistor nobody can read
        for change in ({"classes": {"shunts": [{"ref": "R5"}]}}, {"records": {"R5": {"class": "resistor", "ohms": 0.0}}},
                       {"records": {"R5": {"class": "resistor", "ohms": None, "value": "?"}}}):
            board = Board.load(G4)
            if "records" in change and change["records"]["R5"]["ohms"] is None:
                board.fp("R5").value = "see BOM"
            self.assertNotIn("R5.1", pads(board=board, **change)[0].get("+3V3", {}), change)

    def test_n_016_2_a_test_point_carries_nothing(self):
        values, rules, _summary = pads(classes={"parts": {"J2": {"class": "test_point", "role": "test_point"}}})
        self.assertEqual((values["GND"]["J2.2"], rules["GND"]["J2.2"]), (0.0, "test point"))

    def test_n_016_3_a_part_without_load_current_has_its_typical_current_on_every_pad(self):
        values, rules, summary = pads()
        self.assertEqual(values["+3V3"]["U2.1"], 0.03)                     # STM32G4 of the part knowledge
        self.assertEqual(rules["+3V3"]["U2.1"], "mcu STM32G431KBTx: typical current of the part")
        # the controller is known by its part number: not assumed. (The two indicator LEDs of the board are - they
        # count with the value of their class since N-016b, see the test below.)
        self.assertEqual(summary["assumed_parts"], ["D1", "D2"])
        # every pad the part has on a net with a current: its ground pins too
        self.assertTrue(all(value == 0.03 for pad, value in values["GND"].items() if pad.startswith("U2.")))
        self.assertGreaterEqual(sum(1 for pad in values["GND"] if pad.startswith("U2.")), 1)
        # a controller the part knowledge does not know: the value of its class, marked ASSUMED
        unknown, why, counted = pads(records={"U2": {"class": "mcu", "part": None}})
        self.assertEqual(unknown["+3V3"]["U2.1"], 0.1)
        self.assertIn("ASSUMED typical current of the class", why["+3V3"]["U2.1"])
        self.assertEqual(counted["assumed_parts"], ["D1", "D2", "U2"])
        # never more than the net's current
        capped = pads(currents={"nets": {"+3V3": {"amps": 0.02}}})[0]
        self.assertNotIn("U2.1", capped.get("+3V3", {}))

    def test_n_016b_an_indicator_led_carries_the_value_of_its_class_not_the_current_of_its_net(self):
        """ACCEPTANCE_NOTES N-016b (C-703, D-201): the part knowledge gives the class `led` a class value of its own
        (`i_typ_class_a` 0.06 A, ASSUMED: three dies at the class's `if_max_a`). An LED is a part that passes no load
        current (N-016 (3)): its pad counts with that value, never with the 1 A of the ground net it stands on."""
        values, rules, summary = pads()
        self.assertEqual((values["GND"]["D1.1"], values["GND"]["D2.1"]), (0.06, 0.06))
        self.assertEqual(rules["GND"]["D1.1"], "led GREEN: ASSUMED typical current of the class")
        self.assertEqual(summary["assumed_parts"], ["D1", "D2"])
        self.assertEqual(summary["by_rule"]["part without load current, class value ASSUMED"], 2)
        # the anodes stand on nets without a current of their own: no entry there
        self.assertFalse([pad for net, entries in values.items() if net != "GND" for pad in entries
                          if pad.startswith(("D1.", "D2."))])
        # never more than the net's current: on a ground of 0.05 A the pad counts with the net's
        low = pads(currents={"nets": {"+5V": {"amps": 1.0}, "+3V3": {"amps": 0.8}, "GND": {"amps": 0.05}}})[0]
        self.assertNotIn("D1.1", low.get("GND", {}))

    def test_n_016_4_parts_that_pass_load_current_keep_the_nets_current(self):
        values, _rules, summary = pads()
        for pad in ("J1.1", "U1.3"):                                      # connector, regulator input
            self.assertNotIn(pad, values.get("+5V", {}))
        self.assertNotIn("U1.2", values["+3V3"])                           # regulator output
        self.assertEqual(summary["pads"], summary["at_net_current"] + sum(len(v) for v in values.values()))
        # a part of unknown kind: the net's current
        self.assertNotIn("U2.1", pads(classes={"parts": {"U2": {"class": "unknown"}}},
                                      records={"U2": {"class": "unknown"}})[0]["+3V3"])

    def test_n_019e_an_input_pin_carries_nothing_on_any_part_an_output_pin_only_on_a_load_part_does(self):
        # the feedback pin of a regulator sits on its output rail: 0 A (the example of the note: U301.6 of the H743)
        feedback = pads(pins={"U1": {"2": {"name": "FB", "type": "input"}}})
        self.assertEqual((feedback[0]["+3V3"]["U1.2"], feedback[1]["+3V3"]["U1.2"]), (0.0, "pin of type input (N-019e)"))
        # an output pin of a part that passes no load current (a strapped pin of the controller): 0 A
        strapped = pads(pins={"U2": {"1": {"name": "PA0", "type": "output"}}})
        self.assertEqual(strapped[0]["+3V3"]["U2.1"], 0.0)
        # the switch pin of a converter is of type output in many symbols: it is a load pin and keeps the current
        switch_pin = pads(pins={"U1": {"2": {"name": "SW", "type": "output"}}})
        self.assertNotIn("U1.2", switch_pin[0]["+3V3"])
        # old regulator symbols give VI and GND the type input: the part knowledge names them as the regulator's
        # supply pins (roles in / gnd), and they keep the net's current
        legacy = pads(pins={"U1": {"3": {"name": "VI", "type": "input"}, "1": {"name": "GND", "type": "input"}}},
                      records={"U1": {"class": "ldo", "roles": {"in": ["3"], "out": ["2"], "gnd": ["1"]}}})
        self.assertNotIn("U1.3", legacy[0].get("+5V", {}))
        self.assertNotIn("U1.1", legacy[0]["GND"])
        # the same for a pin whose own name says supply: VCC of a logic part typed input keeps the part's current
        named = pads(pins={"U2": {"1": {"name": "VCC", "type": "input"}}})
        self.assertEqual(named[0]["+3V3"]["U2.1"], 0.03)
        for name in ("VCC", "VDDA", "GND", "AGND", "GND_S", "+3.3V", "3V3", "+5V", "VIN", "VBAT", "V+", "VSS"):
            self.assertTrue(judge.SUPPLY_PIN_NAME.match(name), name)
        for name in ("FB", "EN", "~{EN}", "VREF+", "A0", "1", "SD_MODE", "OE", "IN", "OUT", "MODE", "CLK", "-", "+", ""):
            self.assertFalse(judge.SUPPLY_PIN_NAME.match(name), name)
        # ... while its enable pin (role en) on the same rail is a signal pin
        enable = pads(pins={"U1": {"3": {"name": "EN", "type": "input"}}},
                      records={"U1": {"class": "ldo", "roles": {"in": ["9"], "en": ["3"]}}})
        self.assertEqual(enable[0]["+5V"]["U1.3"], 0.0)
        # "input+no_connect" is an input; a bidirectional pin of the controller on a rail has the part's current
        self.assertEqual(pads(pins={"U2": {"1": {"name": "x", "type": "input+no_connect"}}})[0]["+3V3"]["U2.1"], 0.0)
        self.assertEqual(pads(pins={"U2": {"1": {"name": "x", "type": "bidirectional"}}})[0]["+3V3"]["U2.1"], 0.03)

    def test_k_029_a_pad_of_a_closed_part_passes_no_more_than_its_parts_pads_on_its_other_nets(self):
        # D-073, K-021's verdict: C2 (22 uF) stands between +3V3 (0.8 A) and GND. By rule 3 its ground pad counts with
        # the ground's current - 24.7 A through a capacitor whose other pad passes 0.8 A (esc_gate_driver's C2.2)
        heavy = {"nets": {"+5V": {"amps": 1.0}, "+3V3": {"amps": 0.8}, "GND": {"amps": 24.7}}}
        values, rules, summary = pads(currents=heavy)
        self.assertEqual(values["GND"]["C2.2"], 0.8)
        self.assertEqual(rules["GND"]["C2.2"], "capacitor C2 passes no more than its pads on its other nets (+3V3 0.8 A) - "
                                              "Kirchhoff at a closed part (K-029); by the net 24.7 A")
        self.assertEqual(values["GND"]["C1.2"], 1.0)                       # 10 uF on +5V (1 A)
        self.assertNotIn("C2.1", values["+3V3"])                           # the pad on the smaller net keeps its figure
        # the regulator's ground pin: no more than in and out together
        self.assertEqual(values["GND"]["U1.1"], 1.8)
        self.assertIn("(+3V3 0.8 A, +5V 1 A)", rules["GND"]["U1.1"])
        # a capacitor of 100 nF carries nothing on either pad: nothing to bound, its own rule stays
        self.assertEqual((values["GND"]["C3.2"], rules["GND"]["C3.2"]), (0.0, "capacitor of 1 uF or less (0.1 uF)"))
        # NOT CLOSED: a connector passes the net's current - there the current leaves the board
        self.assertNotIn("J1.2", values["GND"])
        # AN OPEN NET, NO BOUND - never by a guess: the anodes of the LEDs stand on nets nobody gave a current
        self.assertEqual(values["GND"]["D2.1"], 0.06)
        self.assertIn("ASSUMED typical current of the class", rules["GND"]["D2.1"])
        as_diode = pads(classes={"parts": {"D1": {"class": "diode"}}}, currents=heavy)[0]
        self.assertNotIn("D1.1", as_diode["GND"])                          # a diode at the net's 24.7 A, as before
        # ... and with a current on its anode net the diode's ground pad passes that and no more
        known = pads(classes={"parts": {"D1": {"class": "diode"}}},
                     currents={"nets": dict(heavy["nets"], **{"Net-(D1-A)": {"amps": 0.02}})})
        self.assertEqual(known[0]["GND"]["D1.1"], 0.02)
        self.assertNotIn("D1.2", known[0].get("Net-(D1-A)", {}))
        # the counts: C1.2, C2.2 and U1.1 stood at the net's current and stand in the list now
        self.assertEqual(summary["bounded_at_closed_parts"], 3)
        self.assertEqual(summary["pads"], summary["at_net_current"] + sum(len(v) for v in values.values()))
        # a board on which the rule lowers nothing says nothing of it: its files keep their bytes
        self.assertNotIn("bounded_at_closed_parts", pads(currents={"nets": {"+3V3": {"amps": 0.8}}})[2])
        # never above the pad's own figure: with the ground at 0.5 A nothing is raised to 0.8
        low = pads(currents={"nets": {"+5V": {"amps": 1.0}, "+3V3": {"amps": 0.8}, "GND": {"amps": 0.5}}})
        self.assertNotIn("C2.2", low[0].get("GND", {}))
        self.assertEqual(low[0]["+3V3"]["C2.1"], 0.5)                      # the other way round: 0.8 A bounded by the ground's 0.5
        # a part that is not fitted has no bound and is no part of the count
        board = Board.load(G4)
        board.fp("C2").dnp = True
        self.assertNotIn("C2.2", pads(board=board, currents=heavy)[0]["GND"])

    def test_k_029_the_one_function_counts_a_parts_pads_on_one_other_net_together_and_never_above_that_net(self):
        parts = {"Q1": {"class": "mosfet"}}
        board_nets = {"GATE": [("Q1", 1)], "A": [("Q1", 2), ("Q1", 3)], "B": [("Q1", 4)]}
        nets = {"GATE": {"amps": 0.01, "pads": {"Q1.1": 0.0}}, "A": {"amps": 2.0, "pads": {"Q1.2": 0.3, "Q1.3": 0.4}},
                "B": {"amps": 5.0}}
        found = judge.closed_part_bounds(parts, board_nets, nets)
        # the two pads on A pass 0.3 + 0.4 A TOGETHER - the sum, not the larger of them
        self.assertEqual(found, {"B": {"Q1.4": (0.7, "mosfet Q1 passes no more than its pads on its other nets (A 0.7 A, GATE 0 A)")}})
        # ... and never more than that net carries: A at 0.5 A
        low = dict(nets, A={"amps": 0.5, "pads": {"Q1.2": 0.3, "Q1.3": 0.4}})
        self.assertEqual(judge.closed_part_bounds(parts, board_nets, low)["B"]["Q1.4"][0], 0.5)
        # a net of the part nobody gave a current: NO bound for any of its pads
        self.assertEqual(judge.closed_part_bounds(parts, board_nets, {"A": nets["A"], "B": nets["B"]}), {})
        # not closed by its class, of unknown kind, not fitted, or on one net alone: none
        self.assertEqual(judge.closed_part_bounds({"Q1": {"class": "connector"}}, board_nets, nets), {})
        self.assertEqual(judge.closed_part_bounds({}, board_nets, nets), {})
        self.assertEqual(judge.closed_part_bounds({"Q1": {"class": "mosfet", "dnp": True}}, board_nets, nets), {})
        self.assertEqual(judge.closed_part_bounds({"C9": {"class": "capacitor"}}, {"B": [("C9", 1), ("C9", 2)]}, nets), {})
        # the figures as they came, not one from another: both pads of a part between two nets are asked at once
        pair = judge.closed_part_bounds({"L1": {"class": "inductor"}}, {"A": [("L1", 1)], "B": [("L1", 2)]}, nets)
        self.assertEqual(pair, {"B": {"L1.2": (2.0, "inductor L1 passes no more than its pads on its other nets (A 2 A)")}})
        # two pads of one number on a net (a footprint that numbers two pads alike) count twice on the other side
        twin = judge.closed_part_bounds({"D9": {"class": "diode"}}, {"A": [("D9", 1), ("D9", 1)], "B": [("D9", 2)]},
                                        {"A": {"amps": 2.0, "pads": {"D9.1": 0.3}}, "B": {"amps": 5.0}})
        self.assertEqual(twin["B"]["D9.2"][0], 0.6)
        # every class of the part knowledge is closed, has a typical current of its own, or is named as open here -
        # a class that comes later is looked at before it is read as either
        open_classes = {"antenna", "battery", "buzzer", "connector", "mechanical", "relay", "resistor", "test_point",
                        "thermistor", "transformer", "unknown", "varistor"}
        import yaml
        from pcbx import twin as twin_module
        with open(twin_module.PARTS_YAML, "r", encoding="utf-8") as handle:
            classes = set((yaml.safe_load(handle).get("classes") or {}))
        self.assertEqual(classes - judge.CLOSED_CLASSES - set(judge.part_knowledge()["class_amps"]) - open_classes, set())
        self.assertFalse(judge.CLOSED_CLASSES & open_classes)

    def test_k_029_the_engines_copy_of_the_rule_reads_the_same(self):
        # pcbx.rules.currents has the rule too (B-312, switch V2-POUR-PAD-CURRENT - written before this function stood in
        # the tree). ONE figure for judge and engine: until the engine calls judge.closed_part_bounds its copy is held
        # to it here - the same classes, and on these cases the same pads with the same figures and the same words
        from pcbx.rules import currents as engine
        self.assertEqual(set(getattr(engine, "CLOSED_PART_CLASSES", judge.CLOSED_CLASSES)), set(judge.CLOSED_CLASSES))
        parts = {"Q1": {"class": "mosfet"}, "L1": {"class": "inductor"}, "C2": {"class": "capacitor"},
                 "U1": {"class": "ldo"}, "J1": {"class": "connector"}, "D7": {"class": "diode", "dnp": True},
                 "D8": {"class": "diode"}}
        board_nets = {"GATE": [("Q1", 1)], "A": [("Q1", 2), ("Q1", 3), ("L1", 1), ("U1", 3), ("J1", 1), ("D8", 1)],
                      "B": [("Q1", 4), ("L1", 2), ("C2", 1), ("U1", 2), ("D7", 1)],
                      "GND": [("C2", 2), ("U1", 1), ("J1", 2), ("D7", 2)], "OPEN": [("D8", 2)]}
        nets = {"GATE": {"amps": 0.01, "pads": {"Q1.1": 0.0}}, "A": {"amps": 2.0, "pads": {"Q1.2": 0.3, "Q1.3": 0.4}},
                "B": {"amps": 5.0}, "GND": {"amps": 24.7}}
        ours = judge.closed_part_bounds(parts, board_nets, nets)
        theirs = engine.closed_part_bounds(parts, board_nets, nets)
        self.assertEqual({net: {pad: (round(amps, 6), why) for pad, (amps, why) in found.items()}
                          for net, found in theirs.items()}, ours)
        # ... and the case says something: the FET, the inductor, the capacitor and the regulator are bounded, the
        # connector, the part that is not fitted and the diode with an open net are not
        self.assertEqual({pad for found in ours.values() for pad in found}, {"Q1.4", "L1.2", "C2.2", "U1.1"})
        self.assertEqual((ours["GND"]["C2.2"][0], ours["GND"]["U1.1"][0], ours["B"]["L1.2"][0]), (5.0, 7.0, 2.0))

    def test_only_nets_with_a_current_and_only_populated_parts(self):
        values, _rules, summary = pads(currents={"nets": {"+3V3": {"amps": 0.8}, "/NRST": {"amps": 0.0}, "GND": 0}})
        self.assertEqual(sorted(values), ["+3V3"])
        board = Board.load(G4)
        board.fp("C3").dnp = True
        without = pads(board=board, currents={"nets": {"+3V3": {"amps": 0.8}}})
        self.assertNotIn("C3.1", without[0]["+3V3"])
        self.assertEqual(without[2]["pads"], summary["pads"] - 1)

    def test_the_context_reads_the_frozen_form(self):
        values, rules, summary = pads()
        engine = {"board": "G4", "nets": {net: dict(entry, basis="ASSUMED", source="test") for net, entry
                                          in CURRENTS["nets"].items()}}
        document = judge.currents_document("g4", engine, values, rules, summary)
        context = Context(G4, board=Board.load(G4), classes=CLASSES, currents=document, planes=["In1.Cu"])
        self.assertEqual(context.net_current("+3V3"), 0.8)
        self.assertEqual(context.pad_current("+3V3", "C3.1"), 0.0)
        self.assertEqual(context.pad_current("+3V3", "U2.1"), 0.03)
        self.assertEqual(context.pad_current("+3V3", "U1.2"), 0.8)          # no entry: the net's current
        self.assertEqual(document["nets"]["+3V3"]["pads_rule"]["C3.1"], "capacitor of 1 uF or less (0.1 uF)")
        self.assertEqual(judge.currents_checks(engine), [])
        self.assertEqual(len(judge.currents_checks({"nets": {"+5V": {"amps": 1.0}, "X": {"amps": "2 A", "basis": "user",
                                                                                         "source": "s"}}})), 2)


class EngineAgainstJudge(unittest.TestCase):
    def test_where_the_engines_pads_differ_is_listed(self):
        board = Board.load(G4)
        values, _rules, _summary = pads()
        same = {"nets": {net: {"amps": entry["amps"], "pads": dict(values.get(net, {}))}
                         for net, entry in CURRENTS["nets"].items()}}
        self.assertEqual(judge.compare_pads(same, values, board), [])
        theirs = json.loads(json.dumps(same))
        del theirs["nets"]["+3V3"]["pads"]["C3.1"]                         # the engine: the net's current
        theirs["nets"]["+3V3"]["pads"]["U2.1"] = 0.1                       # the class value instead of the part's
        theirs["nets"]["+3V3"]["pads"]["R5.1"] = 0.000331                  # within 1.1 %: no difference
        theirs["nets"]["+3V3"]["pads"]["C99.1"] = 0.0                      # a pad of a part that is not fitted
        found = judge.compare_pads(theirs, values, board)
        self.assertEqual([(entry["pad"], entry["engine"], entry["judge"]) for entry in found],
                         [("C3.1", 0.8, 0.0), ("U2.1", 0.1, 0.03)])


class Profile(unittest.TestCase):
    def test_the_owners_profile_of_the_h743_allows_vias_in_pads(self):
        # knowledge/boards/H743_FC.yaml: manufacturing {profile: jlcpcb, via_in_pad: true, hole_to_copper_mm: 0.20}
        document = judge.profile_document("h743_fc", H743)
        self.assertEqual((document["profile"], document["overrides"]), ("jlcpcb", {"via_in_pad": True}))
        self.assertEqual(document["design_min"]["via_in_pad"], True)
        self.assertEqual(document["design_min"]["via_diameter_mm"], 0.40)
        self.assertEqual(document["source"], "knowledge/boards/H743_FC.yaml: manufacturing")
        from pcbx.checker import gate
        self.assertEqual(gate.profile_of(document), ("jlcpcb + via_in_pad: true", document["design_min"]))

    def test_a_board_the_owner_wrote_nothing_for_has_the_default_profile(self):
        document = judge.profile_document("g4", G4)
        self.assertEqual((document["profile"], document["overrides"]), ("jlcpcb", {}))
        self.assertFalse(document["design_min"]["via_in_pad"])
        self.assertIn("default profile", document["source"])
        from pcbx.checker import gate
        self.assertEqual(gate.profile_of(document)[0], "jlcpcb")
        self.assertEqual(gate.profile_of(None), gate.profile_of(document))


class ClassesChecks(unittest.TestCase):
    def classes(self) -> dict:
        board = Board.load(G4)
        nets = {net: {"class": "slow_digital", "reason": "test"} for net, found in board.net_pads().items() if net}
        nets["GND"] = {"class": "gnd", "reason": "name"}
        return {"nets": nets, "parts": {fp.ref: {"class": "unknown"} for fp in board.footprints},
                "ground_nets": ["GND"], "supply_nets": []}

    def test_a_complete_classification_has_no_problem(self):
        result = judge.classes_checks(Board.load(G4), self.classes())
        self.assertEqual(result["problems"], [])
        self.assertEqual(result["parts_of_the_board_without_an_entry"], 0)
        self.assertEqual(sum(result["by_class"].values()), result["nets_with_two_pads"])

    def test_a_net_without_a_class_a_class_that_does_not_exist_and_a_part_that_is_not_there(self):
        classes = self.classes()
        del classes["nets"]["/NRST"]
        classes["nets"]["+5V"] = {"class": "power", "reason": "x"}
        classes["nets"]["+3V3"] = {"class": "power_rail", "reason": " "}
        classes["crystals"] = [{"ref": "Y9", "nets": ["/XTAL_IN"], "ic": "U2", "load_caps": []}]
        problems = judge.classes_checks(Board.load(G4), classes)["problems"]
        self.assertEqual(len(problems), 5)
        self.assertIn("1 net(s) of the board without a class: /NRST", problems[0])
        self.assertIn("none of the eleven: +5V", problems[1])
        self.assertIn("without a reason: +3V3", problems[2])
        self.assertIn("not on the board: Y9", problems[3])
        self.assertIn("not on the board: /XTAL_IN", problems[4])


@unittest.skipIf(QUICK, "reads the H743 with the part knowledge")
class OnTheH743(unittest.TestCase):
    """The rules on the owner's board, with the classes and pin types of the test fixtures and real part records."""

    @classmethod
    def setUpClass(cls):
        cls.board = Board.load(H743)
        cls.classes = json.loads((FIXTURES / "h743_fc_classes.json").read_text(encoding="utf-8"))
        cls.pins = json.loads((FIXTURES / "h743_fc_pins.json").read_text(encoding="utf-8"))
        cls.records = judge.twin_records(H743)
        currents = {"nets": {"/5V_BEC": {"amps": 3.0}, "/3V3_MCU": {"amps": 0.5}, "/GND": {"amps": 3.0},
                             "/Power/BUCK1_SW": {"amps": 3.0}, "/VBAT_PAD": {"amps": 3.0}}}
        cls.values, cls.rules, cls.summary = judge.pad_currents(cls.board, cls.classes, currents, cls.pins, cls.records)

    def test_the_feedback_pin_of_the_5_v_converter_carries_nothing(self):
        # N-019e: U301.6 (FB) sits on /5V_BEC; at the net's 3 A it would need a 0.94 mm track into a 0.25 mm pin
        self.assertEqual(self.pins["pins"]["U301"]["6"], {"name": "FB", "type": "input"})
        self.assertEqual(self.values["/5V_BEC"]["U301.6"], 0.0)
        self.assertEqual(self.rules["/5V_BEC"]["U301.6"], "pin of type input (N-019e)")

    def test_the_switch_pin_and_the_supply_pins_of_the_converter_keep_the_nets_current(self):
        self.assertEqual(self.pins["pins"]["U301"]["3"]["type"], "output")       # SW
        self.assertNotIn("U301.3", self.values.get("/Power/BUCK1_SW", {}))
        self.assertNotIn("U301.1", self.values.get("/VBAT_PAD", {}))             # VIN
        self.assertNotIn("U301.2", self.values["/GND"])                          # PGND
        self.assertNotIn("L301.1", self.values.get("/Power/BUCK1_SW", {}))

    def test_the_controller_has_the_current_of_the_part_knowledge_on_every_supply_and_ground_pin(self):
        supply = {pad: value for pad, value in self.values["/3V3_MCU"].items() if pad.startswith("U101.")}
        self.assertGreaterEqual(len(supply), 6)
        self.assertEqual(set(supply.values()), {0.15})                           # STM32H7: 0.15 A typical
        ground = {pad: value for pad, value in self.values["/GND"].items() if pad.startswith("U101.")}
        self.assertEqual(set(ground.values()), {0.15})

    def test_capacitors_test_points_and_class_values(self):
        self.assertEqual(self.values["/3V3_MCU"]["C101.1"], 0.0)                 # 100 nF
        self.assertNotIn("C305.1", self.values["/5V_BEC"])                       # output capacitor of U301
        self.assertEqual(self.values["/5V_BEC"]["TP7.1"], 0.0)
        self.assertEqual(self.values["/5V_BEC"]["U602.5"], 0.05)                 # a logic gate: class value
        self.assertIn("ASSUMED", self.rules["/5V_BEC"]["U602.5"])
        self.assertIn("U602", self.summary["assumed_parts"])
        self.assertNotIn("U101", self.summary["assumed_parts"])
        self.assertGreater(self.summary["by_rule"]["capacitor"], 50)             # on the five nets given here


# ============================================================================================ the command
class Provenance(unittest.TestCase):
    """The text a judge input carries for the file it was made from must not depend on where the command runs.
    CHECKER-B's finding of 2026-12-01 11:03: called from the snapshot of a benchmark run (pcbx.ROOT = the snapshot,
    the board in <ES>/boards) `judge make` wrote the absolute path into planes.json and pins.json - the same board
    gave other bytes than its approved set in results/judge."""

    def test_a_file_of_the_tree_is_named_from_the_tree_wherever_pcbx_runs(self):
        named = "boards/synth_led_2layer/synth_led_2layer.kicad_pcb"
        self.assertEqual(judge.provenance(LED), named)
        self.assertIsNone(judge.provenance(None))
        with Work() as work:
            snapshot = work / "engine_x"                             # pcbx.ROOT of a run: no board lies inside it
            (snapshot / "knowledge" / "boards").mkdir(parents=True)
            (snapshot / "boards").mkdir()
            with mock.patch.object(judge, "ROOT", snapshot):
                self.assertEqual(judge.provenance(LED), named)                   # no absolute path
                self.assertEqual(judge.provenance(str(LED)), named)
                self.assertEqual(judge.provenance(ROOT / "bench" / "boards" / "pw_test1" / "route" / "pw_test1.kicad_pcb"),
                                 "bench/boards/pw_test1/route/pw_test1.kicad_pcb")
                # a file of the snapshot itself is named from the snapshot, as before
                self.assertEqual(judge.provenance(snapshot / "knowledge" / "boards" / "H743_FC.yaml"),
                                 "knowledge/boards/H743_FC.yaml")
        # a file that lies in no pcbx tree keeps the text it was given
        outside = Path(ROOT.anchor) / "no_such_tree_of_pcbx" / "x.kicad_pcb"
        self.assertEqual(judge.provenance(outside), str(outside))


@unittest.skipIf(QUICK, "starts the rules engine and KiCad")
class TheCommand(unittest.TestCase):
    @staticmethod
    def hashes(folder: Path) -> dict:
        return {path.name: hashlib.sha256(path.read_bytes()).hexdigest() for path in sorted(folder.iterdir())
                if path.is_file()}

    def test_one_command_makes_the_four_files_twice_the_same_and_leaves_the_board_alone(self):
        with Work() as work:
            before = self.hashes(LED.parent)
            first = judge.make(LED, name="led", out_dir=work / "judge" / "led")
            made = work / "judge" / "led"
            self.assertEqual(sorted(path.name for path in made.iterdir()),
                             ["classes.json", "currents.json", "judge.json", "pins.json", "planes.json", "profile.json"])
            self.assertEqual(first["profile"]["profile"], "jlcpcb")          # the owner wrote none for this board
            self.assertEqual(first["profile"]["overrides"], {})
            self.assertEqual(first["files"], {name: digest for name, digest in self.hashes(made).items()
                                              if name != "judge.json"})
            self.assertEqual(first["problems"], [])
            self.assertEqual(first["planes"]["kind"], "human original")
            self.assertEqual(first["currents"]["nets_with_a_current"], 2)
            self.assertEqual(self.hashes(LED.parent), before)                    # the board's folder is untouched
            self.assertEqual([path.name for path in (work / "judge").iterdir()], ["led"])     # no half-made folder
            # the checker reads them as they are
            context = Context(LED, board=Board.load(LED), classes=made / "classes.json", currents=made / "currents.json")
            self.assertEqual(context.plane_layers, first["planes"]["plane_layers"])
            self.assertEqual(context.pad_current("+9V", "C1.1"), 0.0)
            self.assertEqual(context.pad_current("GND", "R3.2"), 0.0009)         # 9 V / 10 k: MID may stand at 9 V
            self.assertEqual(first["pad_differences"], 0)                        # the engine has the same pad currents
            # made again, over the first: the same four files, byte for byte (no time stamp is frozen)
            second = judge.make(LED, name="led", out_dir=made)
            self.assertEqual(second["files"], first["files"])
            self.assertNotIn("generated", json.loads((made / "classes.json").read_text(encoding="utf-8")))

    def test_the_command_line_one_line_per_board_and_exit_2_without_a_traceback(self):
        with Work() as work:
            done = subprocess.run([sys.executable, "-m", "pcbx.checker.judge", "make", str(LED), "--name", "led",
                                   "--out", str(work / "led")], cwd=str(ROOT), capture_output=True, text=True,
                                  timeout=600)
            self.assertEqual(done.returncode, 0, done.stderr[-400:])
            self.assertEqual(len(done.stdout.strip().splitlines()), 1)
            self.assertIn("nets with a current 2", done.stdout)
            missing = subprocess.run([sys.executable, "-m", "pcbx.checker.judge", "make", str(work / "none.kicad_pcb")],
                                     cwd=str(ROOT), capture_output=True, text=True, timeout=120)
            self.assertEqual(missing.returncode, 2)
            self.assertNotIn("Traceback", missing.stderr)
            self.assertEqual(len(missing.stderr.strip().splitlines()), 1)

    def test_made_from_the_snapshot_of_a_run_the_five_files_are_the_same_bytes(self):
        # what the final evaluation does (K-214): the command runs with a COPY of pcbx, knowledge/ and the frozen
        # judge as the working directory - pcbx.ROOT is that copy - for a board that lies in the tree
        with Work() as work:
            snapshot = work / "engine_try"
            shutil.copytree(ROOT / "pcbx", snapshot / "pcbx",
                            ignore=shutil.ignore_patterns("__pycache__", "_runs", "tests", "ext"))
            shutil.copytree(ROOT / "knowledge", snapshot / "knowledge")
            shutil.copytree(ROOT / "bench" / "frozen", snapshot / "bench" / "frozen")
            shutil.copyfile(ROOT / "bench" / "reference_calc.py", snapshot / "bench" / "reference_calc.py")
            (snapshot / "boards").mkdir()
            shutil.copyfile(ROOT / "boards" / "holdout_hashes.json", snapshot / "boards" / "holdout_hashes.json")
            here = subprocess.run([sys.executable, "-m", "pcbx.checker.judge", "make", str(LED), "--name", "led",
                                   "--out", str(work / "tree" / "led")], cwd=str(ROOT), capture_output=True, text=True,
                                  timeout=600)
            there = subprocess.run([sys.executable, "-m", "pcbx.checker.judge", "make", str(LED), "--name", "led",
                                    "--out", str(work / "snapshot" / "led")], cwd=str(snapshot), capture_output=True,
                                   text=True, timeout=600)
            self.assertEqual((here.returncode, there.returncode), (0, 0), (here.stderr[-300:], there.stderr[-300:]))
            first, second = self.hashes(work / "tree" / "led"), self.hashes(work / "snapshot" / "led")
            first.pop("judge.json"), second.pop("judge.json")        # carries the time it was made
            self.assertEqual(sorted(first), ["classes.json", "currents.json", "pins.json", "planes.json", "profile.json"])
            self.assertEqual(first, second)
            record = json.loads((work / "snapshot" / "led" / "judge.json").read_text(encoding="utf-8"))
            self.assertEqual(record["made_from"], "boards/synth_led_2layer/synth_led_2layer.kicad_pcb")
            planes = json.loads((work / "snapshot" / "led" / "planes.json").read_text(encoding="utf-8"))
            self.assertEqual(planes["measured_on"], "boards/synth_led_2layer/synth_led_2layer.kicad_pcb")
            self.assertNotIn(str(ROOT.parent), (work / "snapshot" / "led" / "pins.json").read_text(encoding="utf-8"))
            with self.assertRaises(CheckerError):
                judge.make(work / "none.kicad_pcb")


if __name__ == "__main__":
    unittest.main()
