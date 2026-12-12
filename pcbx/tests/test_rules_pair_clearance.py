"""
C-618 - the rules engine solves a differential pair with the clearance IN FORCE for its two nets (switch
V2-PAIR-CLEARANCE-IN-FORCE).

What was found (2026-12-08, while the CHECKER measured C-613 on tinytapeout_rp2040's benchmark stage - one board file,
no project: KiCad's defaults, 0.2 mm between two nets): `pcbx.rules._pairs` solved the pair with the PROFILE's least
clearance (0.1 mm) as the least gap - 0.165 / 0.11 mm for 90 ohm on the board's whole stack-up - while the router keeps
the clearance of the two nets (0.2 mm) between the halves and lays the pair at its class width. The solved gap was a
figure no router lays, and the class written for the pair carried a diff_pair_gap below its clearance.

What holds, on `_pairs` itself with a board and rules of the test's own (no file, no KiCad):
  * without the switch the solution is v1's, to the figure (0.165 / 0.11 mm);
  * with it the gap is the clearance in force - the larger of rules.json's value for each net and of the project's
    rule between the two - the width is solved for THAT gap, the impedance stands in the tolerance, `basis` says where
    the gap comes from, and the class the pair gets (diff_pair_gap = the pair's gap, clearance = the net's) no longer
    has a gap below its clearance;
  * where the clearance in force is the profile's least nothing changes and the switch is not even asked;
  * a pair geometry the project itself gives is kept as it is; the alternative shown beside it follows the rule;
  * a stripline pair follows it as a microstrip pair does.
"""
import os
import shutil
import types
import unittest
import uuid
from pathlib import Path
from unittest import mock

from pcbx import improve
from pcbx import rules as rules_module
from pcbx.rules import impedance

ROOT = Path(__file__).resolve().parents[2]
TMP = ROOT / "tmp" / "builder" / f"test_pair_clearance_{uuid.uuid4().hex[:8]}"
SWITCH = "V2-PAIR-CLEARANCE-IN-FORCE"
H_MM, ER, T_MM = 0.13626, 4.3, 0.035          # tinytapeout_rp2040: F.Cu over In1.Cu, both sheets of the prepreg
LAYERS = ["F.Cu", "In1.Cu", "In2.Cu", "B.Cu"]
PLAN = {"layers": [{"name": "F.Cu", "reference": "In1.Cu", "role": "signal"},
                   {"name": "In1.Cu", "reference": None, "role": "gnd_plane"},
                   {"name": "In2.Cu", "reference": None, "role": "power_regions"},
                   {"name": "B.Cu", "reference": "In2.Cu", "role": "signal"}]}
CLASSES = {"pairs": [{"p": "usb_d+", "n": "usb_d-", "kind": "usb", "z_diff_ohm": 90.0}]}
MINIMUM = {"track_mm": 0.1, "clearance_mm": 0.1}


def tearDownModule():
    shutil.rmtree(TMP, ignore_errors=True)


def switched(on: bool):
    """The switch on or off for a block - whatever this process tries, and whatever the tree has kept by then."""
    TMP.mkdir(parents=True, exist_ok=True)
    nothing_kept = TMP / "improvements.yaml"
    nothing_kept.write_text("kept: []\n", encoding="utf-8")
    return mock.patch.dict(os.environ, {improve.ENV_TRY: SWITCH if on else "", improve.ENV_FILE: str(nothing_kept)})


def board_of(distance=None):
    """A board as far as `_pairs` reads it: four copper layers and a stack-up that names a height."""
    stackup = types.SimpleNamespace(defined_in_file=True, copper_thickness=lambda layer: T_MM,
                                    distance=distance or (lambda first, second: H_MM), epsilon_r=lambda layer, reference: ER)
    return types.SimpleNamespace(copper_layers=list(LAYERS), stackup=stackup)


def rules_of(between: float = 0.2, netclass: str = "Default", pair_width=0.2, pair_gap=0.25):
    """The project's rules as far as `_pairs` reads them: the class of a net, no custom rule, the clearance between two
    nets."""
    own = types.SimpleNamespace(netclass=netclass, track_width=0.2, diff_pair_width=pair_width, diff_pair_gap=pair_gap)
    return types.SimpleNamespace(for_net=lambda net: own, custom=[], clearance=lambda first, second: between)


def nets_of(clearance: float = 0.2, allowed=("F.Cu", "B.Cu")) -> dict:
    entry = {"layers_allowed": list(allowed), "clearance_mm": clearance, "width_mm": {name: 0.2 for name in LAYERS}}
    return {"usb_d+": dict(entry), "usb_d-": dict(entry)}


def solved(on: bool, nets=None, rules=None, board=None) -> tuple:
    findings = []
    with switched(on):
        improve._used[:] = [name for name in improve._used if name != SWITCH]
        pairs = rules_module._pairs(board or board_of(), rules or rules_of(), CLASSES, PLAN, nets or nets_of(), MINIMUM, findings)
        asked = SWITCH in improve.used()
    return pairs[0], findings, asked


class TheGapOfASolvedPair(unittest.TestCase):
    def test_without_the_switch_it_is_v1s_solution_to_the_figure(self):
        pair, findings, asked = solved(False)
        self.assertEqual((pair["width_mm"], pair["gap_mm"], pair["solved"]), (0.165, 0.11, True))      # the CHECKER's figures
        self.assertAlmostEqual(pair["z_diff_ohm"], 89.89, places=2)
        self.assertEqual(pair["basis"], "solved for 90 ohm; gap: s = 0.8 h rounded to 0.01 mm, at least 0.1 mm (ASSUMED rule)")
        self.assertLess(pair["gap_mm"], nets_of()["usb_d+"]["clearance_mm"])            # v1: a gap the router never lays
        self.assertTrue(asked)                                                           # (asked, and answered no)

    def test_with_the_switch_the_gap_is_the_clearance_in_force_and_the_width_is_solved_for_it(self):
        pair, findings, asked = solved(True)
        self.assertTrue(asked)
        self.assertEqual((pair["gap_mm"], pair["solved"]), (0.2, True))
        self.assertEqual(pair["width_mm"], 0.205)                                        # 0.2074 mm exactly, to the step of 5 um
        self.assertAlmostEqual(pair["z_diff_ohm"], round(impedance.microstrip_zdiff(0.205, 0.2, H_MM, T_MM, ER), 2), places=2)
        self.assertLess(abs(pair["z_diff_ohm"] - 90.0) / 90.0, 0.02)
        self.assertIn("at least 0.2 mm (ASSUMED rule)", pair["basis"])
        self.assertIn("0.2 mm is the clearance in force for the pair's two nets (the profile's least is 0.1 mm)", pair["basis"])
        self.assertEqual([text for text in findings if "pair" in text], [])
        # the class pcbx writes for a solved pair has diff_pair_gap = the pair's gap and clearance = its net's
        # (pcbx.rules._kicad_rules): the gap is not below the clearance any more
        self.assertGreaterEqual(pair["gap_mm"], nets_of()["usb_d+"]["clearance_mm"])
        self.assertEqual((pair["h_mm"], pair["er"], pair["t_mm"]), (round(H_MM, 4), ER, T_MM))       # the names B-311 reads

    def test_the_projects_rule_between_the_two_nets_counts_where_it_asks_for_more(self):
        pair, _findings, _asked = solved(True, rules=rules_of(between=0.25))
        self.assertEqual(pair["gap_mm"], 0.25)
        self.assertIn("0.25 mm is the clearance in force", pair["basis"])
        self.assertLess(abs(pair["z_diff_ohm"] - 90.0) / 90.0, 0.03)
        one_net_asks_more = nets_of()
        one_net_asks_more["usb_d-"]["clearance_mm"] = 0.3                                # (its voltage, or a class of its own)
        pair, _findings, _asked = solved(True, nets=one_net_asks_more)
        self.assertEqual(pair["gap_mm"], 0.3)

    def test_where_the_clearance_in_force_is_the_profiles_least_nothing_changes_and_the_switch_is_not_asked(self):
        for on in (False, True):
            pair, _findings, asked = solved(on, nets=nets_of(clearance=0.1), rules=rules_of(between=0.1))
            self.assertEqual((pair["width_mm"], pair["gap_mm"]), (0.165, 0.11), on)
            self.assertNotIn("clearance in force", pair["basis"])
            self.assertFalse(asked, on)

    def test_a_gap_that_0_8_h_already_keeps_above_the_clearance_is_left_alone(self):
        thick = board_of(distance=lambda first, second: 0.36)                            # 0.8 h = 0.29 mm: above 0.2 mm
        off, _findings, _asked = solved(False, board=thick)
        on, _findings, _asked = solved(True, board=thick)
        self.assertEqual((on["width_mm"], on["gap_mm"], on["z_diff_ohm"]), (off["width_mm"], off["gap_mm"], off["z_diff_ohm"]))
        self.assertEqual(on["gap_mm"], 0.29)


class TheProjectsOwnPair(unittest.TestCase):
    def test_a_pair_geometry_of_the_project_is_kept_and_its_alternative_follows_the_rule(self):
        own = rules_of(netclass="USB", pair_width=0.3, pair_gap=0.12)                    # the project asks 0.3 / 0.12 mm
        for on, gap in ((False, 0.11), (True, 0.2)):
            pair, findings, _asked = solved(on, rules=own)
            self.assertEqual((pair["width_mm"], pair["gap_mm"], pair["solved"]), (0.3, 0.12, False), on)
            self.assertEqual(pair["basis"], "pair geometry of the project (net class or custom rule): kept")
            self.assertEqual(pair["alternative"]["gap_mm"], gap, on)                     # what pcbx would lay instead
            self.assertEqual(len([text for text in findings if "kept because the project" in text]), 1)


class AStriplinePair(unittest.TestCase):
    def test_between_two_planes_the_gap_follows_the_clearance_in_force_too(self):
        nets = nets_of(allowed=("In1.Cu",))                                              # an inner layer between two planes
        plan = {"layers": [{"name": "F.Cu", "reference": None, "role": "gnd_plane"},
                           {"name": "In1.Cu", "reference": "F.Cu", "role": "signal"},
                           {"name": "In2.Cu", "reference": None, "role": "power_regions"},
                           {"name": "B.Cu", "reference": "In2.Cu", "role": "signal"}]}
        results = {}
        for on in (False, True):
            findings = []
            with switched(on):
                results[on] = rules_module._pairs(board_of(distance=lambda first, second: 0.2), rules_of(), CLASSES, plan, nets,
                                                  MINIMUM, findings)[0]
        self.assertEqual(results[False]["formula"], impedance.FORMULAS["stripline_zdiff"])
        self.assertEqual(results[False]["gap_mm"], 0.16)                                 # 0.8 b, below the 0.2 mm in force
        self.assertEqual(results[True]["gap_mm"], 0.2)
        self.assertIn("0.2 mm is the clearance in force", results[True]["basis"])


if __name__ == "__main__":
    unittest.main()
