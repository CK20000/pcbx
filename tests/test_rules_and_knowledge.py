"""
Rules in force (pcbx.designrules), the knowledge base (pcbx.knowledge) and the swarm protocol (tools/swarm.py).
"""
import json
import os
import shutil
import subprocess
import sys
import time
import unittest
import uuid
from datetime import datetime
from pathlib import Path

from pcbx import designrules, knowledge
from pcbx.project import Project

ROOT = Path(__file__).resolve().parent.parent


class RulesInForce(unittest.TestCase):
    """sources/FC/H743_FC/ROUTING_LESSONS.md:9-11: track 0.15 (0.10 minimum), clearance 0.10, via 0.40/0.20,
    0.8 mm for VBAT_PAD / 5V_BEC / 10V_VTX / 10V_RAW, 0.4 mm for 5V_SYS and the 3V3 rails - all from the
    .kicad_dru; the net class says 0.2 / 0.6 and is NOT what DRC enforces (HR-TOOL-02, CASE-031)."""

    @classmethod
    def setUpClass(cls):
        cls.rules = Project.open(ROOT / "boards" / "h743_fc" / "H743_FC.kicad_pro").rules()

    def test_custom_rules_beat_the_net_class(self):
        signal = self.rules.for_net("/SPI1_SCK")
        self.assertEqual((signal.track_width, signal.track_width_min), (0.15, 0.1))
        self.assertEqual(signal.clearance, 0.1)
        self.assertEqual((signal.via_diameter, signal.via_drill), (0.4, 0.2))
        self.assertIn("custom rule", signal.basis["track_width"])
        self.assertEqual(self.rules.classes["Default"]["clearance"], 0.2)          # what a naive reader would take

    def test_supply_widths(self):
        for net in ("/VBAT_PAD", "/5V_BEC", "/10V_VTX", "/Power/10V_RAW"):
            self.assertEqual(self.rules.for_net(net).track_width_min, 0.8, net)
        for net in ("/5V_SYS", "/3V3_MCU", "/Sensors/3V3_IMU1", "/MCU/3V3_A"):
            self.assertEqual(self.rules.for_net(net).track_width_min, 0.4, net)

    def test_usb_pair(self):
        usb = self.rules.for_net("/USB_DP")
        self.assertEqual((usb.track_width, usb.diff_pair_gap), (0.3, 0.18))

    def test_board_values(self):
        self.assertEqual(self.rules.board["hole_clearance"], 0.2)                  # deviation of 2026-11-26
        self.assertEqual(self.rules.board["hole_to_hole"], 0.25)
        self.assertEqual(self.rules.board["edge_clearance"], 0.5)
        self.assertEqual(self.rules.syntax_errors, [])

    def test_pair_rules_of_the_esc(self):
        rules = Project.open(ROOT / "boards" / "esc_rev1" / "foc_g431_rev1.kicad_pro").rules()
        self.assertEqual(rules.syntax_errors, [])
        smd = {"Pad_Type": "SMD"}
        self.assertEqual(rules.clearance("A", "B", type_a="Pad", type_b="Pad", extra_a=smd, extra_b=smd), 0.15)
        self.assertEqual(rules.for_net("GND").netclass, "power")

    def test_condition_language(self):
        tree = designrules.parse_condition("A.NetName == '/Sensors/3V3_*' && (A.Type == 'Via' || !(A.Width < 0.2mm))")
        ctx = {"A": {"NetName": "/Sensors/3V3_IMU1", "Type": "Track", "Width": 0.4}}
        self.assertIs(designrules.evaluate(tree, ctx), True)
        ctx["A"]["Width"] = 0.15
        self.assertIs(designrules.evaluate(tree, ctx), False)
        self.assertEqual(designrules.parse_condition("A.Hole_Size == 12mil")[3], ("lit", 12 * 0.0254))
        unknown = designrules.evaluate(designrules.parse_condition("A.intersectsArea('GROMMET_*')"), {"A": {}})
        self.assertIs(unknown, designrules.UNKNOWN)
        with self.assertRaises(designrules.RuleSyntaxError):
            designrules.parse_condition("A.NetName == ")

    def test_board_without_a_project_uses_kicads_defaults(self):
        rules = Project.open(ROOT / "boards" / "synth_led_2layer" / "synth_led_2layer.kicad_pcb").rules()
        net = rules.for_net("GND")
        self.assertEqual((net.track_width, net.clearance, net.via_diameter, net.via_drill), (0.2, 0.2, 0.6, 0.3))


class KnowledgeBase(unittest.TestCase):
    def test_form(self):
        self.assertEqual(knowledge.problems(), [])

    def test_content_the_owner_asked_for(self):
        kb = knowledge.load()
        self.assertGreaterEqual(len(kb.hard), 35)
        self.assertGreaterEqual(len(kb.cases), 40)
        self.assertEqual(kb.hard_param("HR-SI-03", "max_parallel_mm"), 3.0)
        self.assertEqual(kb.hard_param("HR-SI-04", "pour_clearance_min_mm"), 0.2)
        self.assertEqual(kb.hard_param("HR-SI-04", "island_area_min_mm2"), 1.0)
        self.assertEqual(kb.hard_param("HR-SI-05", "sensitive_to_noisy_min_mm"), 3.0)
        self.assertEqual(kb.hard_param("HR-MFG-01", "via_diameter_min_mm"), 0.4)
        self.assertEqual(kb.hard_param("HR-MFG-02", "neck_run_max_mm"), 2.0)
        self.assertFalse(kb.hard_param("HR-MFG-03", "via_in_pad_allowed"))
        self.assertEqual(kb.hard_param("HR-PWR-05", "rho_solder_ohm_m"), 1.32e-7)
        self.assertTrue(all(rule["origin"] == "notes" for rule in kb.hard.values()))
        self.assertEqual(kb.fast_classes, ["clock_crystal", "high_speed", "diff_pair"])
        self.assertEqual(kb.pref["routing"]["cost_per_net"]["void_mm"], 8.0)          # LAYOUT_NOTES.md:287
        self.assertIn("end_boxed_in", kb.recovery["recipes"])

    def test_formulas_of_the_models(self):
        # the worked examples written beside the formulas in preferences.yaml
        import math
        dT, current = 20.0, 10.0
        area = (117.555 * dT ** -0.913 + 1.15) * current ** (0.84 * dT ** -0.108 + 1.159)
        self.assertAlmostEqual(area, 513.1, delta=0.3)
        h, er, t, w, s = 0.2234, 4.25, 0.035, 0.30, 0.18
        z0 = 87 / math.sqrt(er + 1.41) * math.log(5.98 * h / (0.8 * w + t))
        zdiff = 2 * z0 * (1 - 0.48 * math.exp(-0.96 * s / h))
        self.assertAlmostEqual(zdiff, 90.0, delta=0.3)


if __name__ == "__main__":
    unittest.main()
