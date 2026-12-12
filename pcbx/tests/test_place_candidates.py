"""
Candidate places and their scores (pcbx.place.candidates, pcbx.place.score) - task B-503.

  * the limits and weights are the owner's (knowledge/preferences.yaml placement, hard rules HR-SI-05, HR-PWR-03);
  * every rule distance once, on the fixture place_blocks (pcbx/tests/fixtures/c): which pads a part has to be
    near, the legal places round them, and that the best place measures as the JUDGE measures it (the formulas of
    ACCEPTANCE.md section 6, worked out again here with shapely - not taken from the scoring code);
  * a decoupling capacitor goes to the supply pin that has none yet; a sensitive part and noisy copper keep 3.0 mm;
    a switching part does not go under the controller;
  * nothing is moved and no file is written (HR-METHOD-01); two runs give the same lists;
  * 10 000 places of a part are tested and scored in seconds (CASE-014);
  * measured on human layouts: how often the designer's place of a part is one of the best N different places
    pcbx finds, everything else standing where the designer put it - numbers per kind of part.

PCBX_QUICK=1 (run_tests.py --quick) measures one small board (public_rp2040_minimal); without it all 18 place
rows of the benchmark are measured (their human layouts are the inputs of the route rows) and the table is
written to pcbx/_runs/c/survey/. The measured numbers are in STATE_BUILDER-C.md.
"""
import hashlib
import itertools
import json
import math
import os
import time
import unittest
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import shapely
from shapely.geometry import Polygon
from shapely.ops import unary_union

from pcbx.place import candidates, score
from pcbx.place.candidates import Plan, around, farads
from pcbx.project import Project

ROOT = Path(__file__).resolve().parent.parent.parent
QUICK = os.environ.get("PCBX_QUICK") == "1"
FIXTURE = ROOT / "pcbx" / "tests" / "fixtures" / "c" / "place_blocks.kicad_pcb"
SURVEY_OUT = ROOT / "pcbx" / "_runs" / "c" / "survey"


def fixture_plan(**options) -> Plan:
    classes = json.loads(FIXTURE.with_suffix(".classes.json").read_text(encoding="utf-8"))
    return Plan(Project.open(FIXTURE), classes, **options)


def pool_size() -> int:
    """Processes a test may run at once: three at most - one PC, six chats (rule D-136) -, and the one process
    of PCBX_TEST_JOBS=1 while a judged full run is going."""
    try:
        asked = int(os.environ.get("PCBX_TEST_JOBS", "3"))
    except ValueError:
        asked = 3
    return max(1, min(3, asked, os.cpu_count() or 1))


def pads(plan: Plan, ref: str, net: str = None, numbers=None) -> list:
    return [pad for pad in plan.model.parts[ref].fp.pads
            if (net is None or pad.net == net) and (numbers is None or pad.number in numbers)]


def gap(pads_a, pads_b) -> float:
    """Copper to copper, in the view from above: the judges' measure of E4, E5 c and E17."""
    return min(a.polygon().distance(b.polygon()) for a in pads_a for b in pads_b)


def manhattan(pads_a, pads_b) -> float:
    """|dx| + |dy| of the pad positions: the judges' measure of E7 a."""
    return min(abs(a.pos[0] - b.pos[0]) + abs(a.pos[1] - b.pos[1]) for a in pads_a for b in pads_b)


def loop_area(points) -> float:
    """The judges' loop area (checks E7 b, E8 a): the polygon through the points, every lobe when it crosses itself."""
    polygon = Polygon(points)
    return float(polygon.area if polygon.is_valid else shapely.make_valid(polygon).area)


def centre(group) -> tuple:
    point = unary_union([pad.polygon() for pad in group]).centroid
    return (point.x, point.y)


def put(plan: Plan, ref: str, place) -> None:
    """Move a part in the model (not in any file) to a candidate place."""
    x, y, rot, side = place
    plan.model.move(ref, x, y, rot, side)


class TestNumbers(unittest.TestCase):
    def test_farads(self):
        for text, value in (("100n", 1e-7), ("4.7uF", 4.7e-6), ("4u7", 4.7e-6), ("0.1 uF / 16V", 1e-7), ("10\u00b5", 1e-5),
                            ("22p", 22e-12), ("1u", 1e-6), ("22u 16V X5R", 22e-6)):
            self.assertAlmostEqual(farads(text) / value, 1.0, places=9, msg=text)
        for text in ("X", "", "DNP", "MountingHole"):
            self.assertIsNone(farads(text), text)

    def test_limits_are_the_owners(self):
        from pcbx import knowledge
        kb = knowledge.load()
        distances, weights = kb.pref["placement"]["distances_mm"], kb.pref["placement"]["weights"]
        limits = score.Limits.load()
        self.assertEqual((limits.decoupling_mm, limits.bulk_mm, limits.switch_node_mm, limits.crystal_leg_mm, limits.load_cap_mm),
                         (distances["decoupling_to_pin_max"], distances["bulk_cap_to_pin_max"], distances["buck_switch_node_max"],
                          distances["crystal_leg_max"], distances["crystal_load_cap_to_crystal_max"]))
        self.assertEqual((limits.decoupling_mm, limits.bulk_mm, limits.switch_node_mm, limits.crystal_leg_mm, limits.load_cap_mm),
                         (1.0, 3.0, 3.0, 5.0, 1.0))
        self.assertEqual((limits.gate_mm, limits.snubber_mm, limits.sensitive_min_mm, limits.sensitive_preferred_mm),
                         (3.0, 5.0, 3.0, 8.0))
        self.assertEqual(limits.sensitive_min_mm, kb.hard_param("HR-SI-05", "sensitive_to_noisy_min_mm"))
        for key in ("decoupling_over_limit_per_mm", "bulk_over_limit_per_mm", "switch_node_over_limit_per_mm",
                    "crystal_leg_over_limit_per_mm", "sensitive_under_preferred_per_mm", "hot_loop_area_per_mm2",
                    "commutation_loop_area_per_mm2"):
            self.assertEqual(limits.weights[key], weights[key], key)
        self.assertEqual(limits.wire, weights["wire_length_per_mm"])
        self.assertEqual(limits.tier_tolerance, kb.pref["placement"]["tier_tolerance"])
        # a board file may ask for other distances; the hard minimum of HR-SI-05 stays
        own = score.Limits.load({"placement": {"decoupling_to_pin_max_mm": 2.0, "sensitive_to_noisy_min_mm": 6.0}})
        self.assertEqual((own.decoupling_mm, own.sensitive_preferred_mm, own.sensitive_min_mm), (2.0, 6.0, 3.0))
        self.assertIn("board file", own.sources["decoupling_mm"])

    def test_loop_area_is_the_judges(self):
        rng = np.random.default_rng(7)
        for corners in (3, 4, 5, 6, 7):
            px, py = rng.uniform(0, 10, size=(300, corners)), rng.uniform(0, 10, size=(300, corners))
            mine = score.polygon_area(px, py)
            truth = np.array([loop_area(list(zip(px[row], py[row]))) for row in range(len(px))])
            self.assertLess(float(np.abs(mine - truth).max()), 1e-9, f"{corners} corners")
        # a bow tie: both lobes count, they do not cancel
        self.assertAlmostEqual(float(score.polygon_area(np.array([[0.0, 2.0, 0.0, 2.0]]), np.array([[0.0, 2.0, 2.0, 0.0]]))[0]), 2.0)

    def test_order_of_the_tiers(self):
        scores = score.Scores(7)
        #                        reject  rules  close  wire   room  near
        rows = [(False, 0.00, 0.50, 10.0, 0.0, 1.0),      # 0
                (False, 0.00, 0.50, 10.08, 0.0, 0.0),     # 1: wire within 2 % of the best: equal, nearer -> before 0
                (False, 0.00, 0.40, 30.0, 5.0, 9.0),      # 2: closer to its pin: before 0 and 1 whatever the wire
                (False, 1.00, 0.00, 20.0, 0.0, 0.0),      # 3: over a limit: after every place that keeps the limits
                (True, 0.00, 0.00, 0.00, 0.0, 0.0),       # 4: breaks a hard rule: last
                (False, 0.00, 0.50, 12.0, 0.0, 0.0),      # 5: more wire than 0 and 1
                (False, 0.00, 0.50, 10.0, 0.5, 0.0)]      # 6: as 0, but in the free space of the controller
        for index, (reject, rules, close, wire, room, near) in enumerate(rows):
            scores.reject[index], scores.rules[index], scores.close[index] = reject, rules, close
            scores.wire[index], scores.room[index], scores.near[index] = wire, room, near
        self.assertEqual(score.order(scores, 0.02).tolist(), [2, 1, 0, 6, 5, 3, 4])
        self.assertEqual(score.TIERS, ("reject", "rules", "close", "wire", "room", "near", "crowd"))
        # the density round the place has the last word
        scores.crowd[1] = 1.0
        scores.near[0] = 0.0
        self.assertEqual(score.order(scores, 0.02).tolist()[:3], [2, 0, 1])


class TestFixture(unittest.TestCase):
    """place_blocks: every rule distance once."""

    def test_blocks_order_and_kinds(self):
        plan = fixture_plan()
        self.assertEqual(plan.blocks["order"], ["U1_mcu", "Q1_bridge", "U2_buck"])
        self.assertEqual(plan.blocks["fixed"], ["J1"])
        # the anchor, the crystal, the capacitors with a 1.0 mm rule, the bulk capacitor, then the rest
        self.assertEqual([(ref, plan.kind(ref)) for ref in plan.order("U1_mcu")],
                         [("U1", "anchor"), ("Y1", "crystal"), ("C1", "decoupling"), ("C2", "decoupling"),
                          ("C4", "load_cap"), ("C5", "load_cap"), ("C3", "bulk"), ("R1", "resistor")])
        self.assertEqual([(ref, plan.kind(ref)) for ref in plan.order("Q1_bridge")],
                         [("Q1", "anchor"), ("Q2", "fet"), ("C8", "bridge_cap"), ("R3", "gate_part")])
        self.assertEqual([(ref, plan.kind(ref)) for ref in plan.order("U2_buck")],
                         [("U2", "anchor"), ("L1", "inductor"), ("C6", "bulk"), ("C7", "bulk")])
        self.assertEqual(plan.sides, ("F",))                     # the board has no part on the back
        self.assertEqual((sorted(plan.sensitive), sorted(plan.noisy_inductors), sorted(plan.switching), sorted(plan.keep_free)),
                         (["R1", "Y1"], ["L1"], ["C7", "L1", "U2"], ["J1", "U1"]))
        self.assertEqual(plan.placed(), {"U1", "C1", "U2", "J1", "Q1", "Q2"})

    def test_targets_are_the_rules(self):
        plan = fixture_plan()

        def rules(ref):
            return [(t.kind, t.pads, t.other, t.other_pads, t.also, t.limit_mm, t.weight, t.metric) for t in plan.targets(ref)]
        # C1 stands 0.465 mm from pin 8, so the second 100 nF goes to pin 1; without C1 both pins are open
        self.assertAlmostEqual(gap(pads(plan, "C1", "+3V3"), pads(plan, "U1", numbers=["8"])), 0.465, places=3)
        self.assertEqual(rules("C2"), [("decoupling", ["1"], "U1", ["1"], [], 1.0, 20.0, "gap")])
        self.assertEqual(rules("C1"), [("decoupling", ["1"], "U1", ["1", "8"], [], 1.0, 20.0, "gap")])
        self.assertEqual(rules("C3"), [("bulk", ["1"], "U1", ["1", "8"], [], 3.0, 8.0, "gap")])
        self.assertEqual(rules("Y1"), [("crystal_leg", ["1"], "U1", ["2"], [], 5.0, 15.0, "manhattan"),
                                       ("crystal_leg", ["2"], "U1", ["3"], [], 5.0, 15.0, "manhattan")])
        self.assertEqual(rules("C4"), [("load_cap", ["1"], "Y1", ["1"], [], 1.0, 15.0, "gap")])
        self.assertEqual(rules("C5"), [("load_cap", ["1"], "Y1", ["2"], [], 1.0, 15.0, "gap")])
        self.assertEqual(rules("L1"), [("switch_node", ["1"], "U2", ["5"], [], 3.0, 15.0, "manhattan")])
        self.assertEqual(rules("C6"), [("bulk", ["1"], "U2", ["1"], [], 3.0, 8.0, "gap")])
        # the output capacitor is judged at the inductor; the feedback pin of the converter (an input) is no power pin
        self.assertEqual(rules("C7"), [("bulk", ["1"], "L1", ["2"], [], 3.0, 8.0, "gap")])
        self.assertEqual(plan.supply_pins("U2", "/5V", candidates.POWER_PIN_TYPES, strict=True), [])
        self.assertEqual(rules("R3"), [("pulldown", ["1", "2"], "Q2", ["1"], [], 3.0, 15.0, "gap")])
        self.assertEqual(rules("Q2"), [("bridge_node", ["3"], "Q1", ["2"], [], 3.0, 15.0, "gap")])
        self.assertEqual(rules("R1"), [])
        loops = {ref: [(loop.kind, loop.corners, loop.weight, loop.each_pad) for loop in plan.loops(ref)] for ref in ("C6", "C8", "C2")}
        self.assertEqual(loops["C6"], [("hot_loop", [("C6", ["1"]), ("U2", ["1"]), ("U2", ["2"]), ("C6", ["2"])], 4.0, True)])
        self.assertEqual(loops["C8"], [("commutation_loop", [("C8", ["1"]), ("Q1", ["3"]), ("Q1", ["2"]), ("Q2", ["3"]),
                                                             ("Q2", ["2"]), ("C8", ["2"])], 2.0, False)])
        self.assertEqual(loops["C2"], [])
        for target in plan.targets("C2") + plan.targets("R3") + plan.targets("Q2"):
            self.assertTrue(target.source)                       # every limit says where it comes from
        self.assertIn("ASSUMED", plan.targets("Q2")[0].source)
        self.assertIn("HR-PWR-03", plan.targets("R3")[0].source)

    def test_pins_that_have_no_capacitor_yet(self):
        plan = fixture_plan()
        self.assertEqual((plan.pin_type("U1", "1"), plan.pin_type("U1", "2"), plan.pin_type("C1", "1")), ("power_in", "input", ""))
        self.assertEqual(plan.supply_pins("U1", "+3V3"), ["1", "8"])
        self.assertEqual(plan.unserved(["U1"], "+3V3", "C2", 1.0), [("U1", ["1"])])
        self.assertEqual(plan.unserved(["U1"], "+3V3", "C1", 1.0), [("U1", ["1", "8"])])
        found = around(plan, "C2")
        put(plan, "C2", found.best(1)[0])                        # C2 now stands at pin 1
        self.assertLessEqual(gap(pads(plan, "C2", "+3V3"), pads(plan, "U1", numbers=["1"])), 1.0)
        # every pin has a capacitor: a third one of the same value may go to either, one of another value as well
        self.assertEqual(plan.unserved(["U1"], "+3V3", "C3", 1.0, 1e-7), [("U1", ["1", "8"])])
        self.assertEqual(plan.unserved(["U1"], "+3V3", "C3", 1.0, 1e-8), [("U1", ["1", "8"])])
        # without the fallbacks: the supply inputs without a capacitor only - none here, so a capacitor that
        # stands off its pin while the others serve every pin would be a spare one (check E4 asks nothing of it)
        self.assertEqual(plan.unserved(["U1"], "+3V3", "C3", 1.0, fallbacks=False), [])
        self.assertEqual(plan.unserved(["U1"], "+3V3", "C2", 1.0, fallbacks=False), [("U1", ["1"])])
        self.assertFalse(plan.is_spare("C2"))                    # pin 1 has no other capacitor: C2 is needed
        self.assertFalse(plan.is_spare("C3"))                    # 10 uF: a bulk capacitor is never a spare one
        plan.model.move("C1", 150.0, 132.0)                      # C1 away: pin 8 is open again, pin 1 is not
        self.assertEqual(plan.unserved(["U1"], "+3V3", "C3", 1.0, 1e-7), [("U1", ["8"])])
        self.assertEqual([(t.other, t.other_pads) for t in plan.targets("C1")], [("U1", ["8"])])
        self.assertFalse(plan.is_spare("C1"))                    # C1 is needed at pin 8

    def test_decoupling_capacitor(self):
        plan = fixture_plan()
        found = around(plan, "C2")
        self.assertGreater(len(found), 1000)
        self.assertGreater(found.tested, len(found))             # places on U1 and on C1 were tried and dropped
        best = found.distinct(1)[0]
        measured = found.scores.measured(best)["decoupling:U1:0"]
        self.assertEqual(found.scores.tiers(best)["rules"], 0.0)
        put(plan, "C2", found.place(best))
        self.assertTrue(plan.model.legal("C2", margin=candidates.MARGIN_MM).ok)
        judged = gap(pads(plan, "C2", "+3V3"), pads(plan, "U1", "+3V3"))        # check E4: nearest pin on the net
        self.assertAlmostEqual(judged, measured, places=3)
        # the courtyards of the two parts allow no less than 0.415 mm (0.25 + 0.05 margin under the 0402's own)
        self.assertAlmostEqual(judged, 0.415, places=2)
        self.assertLessEqual(judged, 1.0)
        # the list is sorted: no later place is better in an earlier tier
        keys = score.bins(found.scores, plan.limits.tier_tolerance)[found.order]
        for first, second in zip(keys[:-1].tolist(), keys[1:].tolist()):
            self.assertLessEqual(first, second)
        # different places are 0.5 mm apart
        chosen = found.distinct(8)
        self.assertEqual(len(chosen), 8)
        for a, b in itertools.combinations(chosen, 2):
            self.assertGreaterEqual(math.hypot(found.xs[a] - found.xs[b], found.ys[a] - found.ys[b]), candidates.APART_MM)
        self.assertEqual(found.best(8), [found.place(index) for index in chosen])

    def test_every_candidate_is_legal(self):
        plan = fixture_plan()
        found = around(plan, "C3", fine=False)
        rng = np.random.default_rng(3)
        for index in rng.choice(len(found), size=40, replace=False):
            x, y, rot, side = found.place(int(index))
            self.assertTrue(plan.model.legal("C3", x, y, rot, side, margin=candidates.MARGIN_MM).ok, (x, y, rot, side))
        self.assertLess(len(found), found.tested)                # the places on U1 and on C1 are not in the list

    def test_bulk_capacitor(self):
        plan = fixture_plan()
        found = around(plan, "C3")
        put(plan, "C3", found.best(1)[0])
        judged = gap(pads(plan, "C3", "+3V3"), pads(plan, "U1", "+3V3"))        # E4: nearest power pin on the net
        self.assertLessEqual(judged, 3.0)
        self.assertAlmostEqual(judged, found.scores.measured(found.distinct(1)[0])["bulk:U1:0"], places=3)

    def test_crystal_and_load_capacitors(self):
        plan = fixture_plan()
        # the crystal has no place yet: its load capacitor is looked for round the oscillator pin of U1 meanwhile
        windows = candidates.windows_of(plan, "C4")
        pin = pads(plan, "U1", "/XI")[0].pos
        self.assertEqual(len(windows), 1)
        self.assertTrue(windows[0][0] < pin[0] < windows[0][2] and windows[0][1] < pin[1] < windows[0][3])
        found = around(plan, "Y1")
        best = found.distinct(1)[0]
        self.assertFalse(found.scores.reject[best])
        put(plan, "Y1", found.place(best))
        legs = [manhattan(pads(plan, "Y1", net), pads(plan, "U1", net)) for net in ("/XI", "/XO")]
        measured = found.scores.measured(best)
        self.assertAlmostEqual(legs[0], measured["crystal_leg:U1:0"], places=3)
        self.assertAlmostEqual(legs[1], measured["crystal_leg:U1:1"], places=3)
        self.assertLessEqual(max(legs), 5.0)
        # a sensitive part: 3.0 mm from USB copper at least (HR-SI-05), 8.0 mm preferred - here it can have the 8
        usb = pads(plan, "U1", "/DP") + pads(plan, "U1", "/DM") + pads(plan, "J1", "/DP") + pads(plan, "J1", "/DM")
        self.assertAlmostEqual(gap(pads(plan, "Y1"), usb), measured["sensitive_noisy"], places=3)
        self.assertGreaterEqual(gap(pads(plan, "Y1"), usb), 8.0)
        for ref, net in (("C4", "/XI"), ("C5", "/XO")):
            found = around(plan, ref)
            put(plan, ref, found.best(1)[0])
            self.assertLessEqual(gap(pads(plan, ref, net), pads(plan, "Y1", net)), 1.0)      # check E5 c
            self.assertTrue(plan.model.legal(ref, margin=candidates.MARGIN_MM).ok)

    def test_converter(self):
        plan = fixture_plan()
        self.assertEqual(len(around(plan, "C7")), 0)             # its inductor has no place yet
        found = around(plan, "L1")
        best = found.distinct(1)[0]
        put(plan, "L1", found.place(best))
        judged = manhattan(pads(plan, "U2", "/SW"), pads(plan, "L1", "/SW"))    # check E7 a
        self.assertAlmostEqual(judged, found.scores.measured(best)["switch_node:U2:0"], places=3)
        self.assertLessEqual(judged, 3.0)
        found = around(plan, "C6")
        best = found.distinct(1)[0]
        put(plan, "C6", found.place(best))
        self.assertLessEqual(gap(pads(plan, "C6", "VIN"), pads(plan, "U2", numbers=["1"])), 3.0)
        loop = loop_area([pads(plan, "C6", "VIN")[0].pos, pads(plan, "U2", numbers=["1"])[0].pos,
                          pads(plan, "U2", numbers=["2"])[0].pos, pads(plan, "C6", "GND")[0].pos])           # check E7 b
        self.assertAlmostEqual(loop, found.scores.measured(best)["hot_loop:0"], places=3)
        self.assertLess(loop, 0.5)
        found = around(plan, "C7")
        put(plan, "C7", found.best(1)[0])
        self.assertLessEqual(gap(pads(plan, "C7", "/5V"), pads(plan, "L1", "/5V")), 3.0)     # E4, bulk at the inductor

    def test_half_bridge(self):
        plan = fixture_plan()
        # the low-side FET stands 4.3 mm from the high side: pcbx finds it a place within the 3.0 mm of a switch node
        self.assertGreater(gap(pads(plan, "Q2", "/PH"), pads(plan, "Q1", "/PH")), 3.0)
        found = around(plan, "Q2")
        put(plan, "Q2", found.best(1)[0])
        self.assertLessEqual(gap(pads(plan, "Q2", "/PH"), pads(plan, "Q1", "/PH")), 3.0)
        found = around(plan, "R3")
        best = found.distinct(1)[0]
        put(plan, "R3", found.place(best))
        judged = gap(pads(plan, "R3"), pads(plan, "Q2", "/GL"))                  # check E17: any pad to the gate pad
        self.assertAlmostEqual(judged, found.scores.measured(best)["pulldown:Q2:0"], places=3)
        self.assertLessEqual(judged, 3.0)
        found = around(plan, "C8")
        best = found.distinct(1)[0]
        put(plan, "C8", found.place(best))
        corners = [centre(pads(plan, "C8", "VIN")), centre(pads(plan, "Q1", "VIN")), centre(pads(plan, "Q1", "/PH")),
                   centre(pads(plan, "Q2", "/PH")), centre(pads(plan, "Q2", "GND")), centre(pads(plan, "C8", "GND"))]
        self.assertAlmostEqual(loop_area(corners), found.scores.measured(best)["commutation_loop:0"], places=3)   # E8 a
        # no place in the list has a smaller loop
        self.assertAlmostEqual(found.scores.measured(best)["commutation_loop:0"],
                               float(np.nanmin(found.scores.detail["commutation_loop:0"])), places=1)

    def test_sensitive_and_noisy_keep_apart(self):
        plan = fixture_plan()
        self.assertEqual([(numbers, label) for numbers, _copper, label in plan.keep_apart("R1")],
                         [(None, "switch node /PH"), (None, "switch node /SW"), (None, "USB copper")])
        found = around(plan, "R1")
        noisy = unary_union([pad.polygon() for ref in ("U1", "U2", "J1", "Q1", "Q2") for pad in pads(plan, ref)
                             if pad.net in ("/DP", "/DM", "/SW", "/PH")])
        self.assertGreater(int(found.scores.reject.sum()), 100)
        self.assertGreater(int((~found.scores.reject).sum()), 100)
        rng = np.random.default_rng(5)
        for index in rng.choice(len(found), size=60, replace=False):
            x, y, rot, side = found.place(int(index))
            copper = shapely.affinity.translate(plan.model.shape("R1", rot, side).copper, x, y)
            self.assertEqual(bool(found.scores.reject[index]), copper.distance(noisy) < 3.0 - 1e-6, (x, y, rot))
        for place in found.best(5):
            copper = shapely.affinity.translate(plan.model.shape("R1", place[2], place[3]).copper, place[0], place[1])
            self.assertGreaterEqual(copper.distance(noisy), 3.0)
        self.assertEqual(len(found.best(3, allow_reject=True)), 3)
        # the other way round: with R1 placed, the inductor (a noisy part) keeps 3.0 mm from R1's pads
        plan.model.move("R1", 144.5, 121.0, 0.0, "F")
        self.assertTrue(plan.model.legal("R1").ok)
        self.assertEqual([(numbers, label) for numbers, _copper, label in plan.keep_apart("L1")],
                         [(["1"], "switch node /SW"), (["1", "2"], "inductor L1")])
        found = around(plan, "L1")
        self.assertGreater(int(found.scores.reject.sum()), 100)
        there = unary_union([pad.polygon() for pad in pads(plan, "R1")])
        for place in found.best(5):
            copper = shapely.affinity.translate(plan.model.shape("L1", place[2], place[3]).copper, place[0], place[1])
            self.assertGreaterEqual(copper.distance(there), 3.0)

    def test_no_switching_part_under_the_controller(self):
        plan = fixture_plan(sides=("F", "B"))
        self.assertEqual(plan.under_controller("L1"), {"mode": "part", "box": (122.3, 116.095, 127.7, 119.905), "side": "F"})
        self.assertIsNone(plan.under_controller("C2"))
        back = score.places(plan, "L1", [125.0, 122.3, 150.0, 121.0], [118.0, 116.095, 130.0, 118.0], 0.0, "B")
        self.assertEqual(back.reject.tolist(), [True, True, False, False])       # check E19: the part's own position counts
        self.assertEqual(score.places(plan, "L1", [125.0], [118.0], 0.0, "F").reject.tolist(), [False])
        self.assertEqual(candidates.sides_of(plan, "L1"), ("F", "B"))
        found = around(plan, "L1")
        self.assertEqual(sorted(set(found.sides.tolist())), ["B", "F"])
        # the controller itself may not be put over the converter that stands on the other side
        self.assertEqual(plan.under_controller("U1"), {"mode": "controller", "parts": [(140.0, 125.0, "F")]})
        self.assertEqual(score.places(plan, "U1", [140.0, 125.0], [125.0, 118.0], 0.0, "B").reject.tolist(), [True, False])

    def test_no_pad_on_the_pad_of_another_part(self):
        """Two parts are not soldered onto one pad: KiCad has no finding for copper of the same net, the score has."""
        plan = fixture_plan()
        # C2 on C1 (same nets, pad on pad), C2 with its +3V3 pad on pin 8 of U1 (same net), and a free place
        scores = score.places(plan, "C2", [129.7, 128.3, 150.0], [116.095, 116.095, 132.0], 0.0, "F")
        self.assertEqual(scores.reject.tolist(), [True, True, False])
        self.assertTrue(plan.model.legal("C2", 150.0, 132.0, 0.0, "F").ok)
        found = around(plan, "C2")
        self.assertEqual(int(found.scores.reject.sum()), 0)      # the courtyards keep legal places off other pads here

    def test_seeds_and_the_present_place(self):
        plan = fixture_plan()
        found = around(plan, "C1", seeds=[(129.7, 116.095, None, "F")])
        here = (np.abs(found.xs - 129.7) < 1e-6) & (np.abs(found.ys - 116.095) < 1e-6)
        self.assertEqual(sorted(found.rots[here].tolist()), [-90.0, 0.0, 90.0, 180.0])      # the place itself, every rotation
        rank = found.rank_of_present()
        self.assertEqual((rank["match"], rank["legal_here"], rank["present"]["reject"]), (1, True, False))
        self.assertEqual(rank["present"]["close"], 0.465)
        self.assertLess(rank["distance_mm"], 0.2)                # the best place is where C1 stands, a little nearer
        self.assertEqual(rank["decided_by"], "close")
        # no place is counted twice
        keys = set(zip(np.round(found.xs, 4).tolist(), np.round(found.ys, 4).tolist(), found.rots.tolist(), found.sides.tolist()))
        self.assertEqual(len(keys), len(found))
        # an anchor is searched over the whole board
        everywhere = candidates.anchor_places(plan, "U2_buck", step=2.0)
        self.assertGreater(len(everywhere), 500)
        self.assertGreater(float(everywhere.xs.max() - everywhere.xs.min()), 40.0)

    def test_nothing_is_moved_and_nothing_written(self):
        folder = FIXTURE.parent
        before = {path.name: hashlib.sha256(path.read_bytes()).hexdigest() for path in sorted(folder.iterdir()) if path.is_file()}
        listing = sorted(path.name for path in folder.iterdir())
        plan = fixture_plan()
        poses = {ref: part.pose for ref, part in plan.model.parts.items()}
        first = around(plan, "C2")
        result = candidates.survey(plan)
        second = around(plan, "C2")
        self.assertEqual(plan.model.moves(), [])
        self.assertEqual({ref: part.pose for ref, part in plan.model.parts.items()}, poses)
        self.assertEqual({path.name: hashlib.sha256(path.read_bytes()).hexdigest() for path in sorted(folder.iterdir())
                          if path.is_file()}, before)
        self.assertEqual(sorted(path.name for path in folder.iterdir()), listing)
        # the same question, the same answer - also from a second plan
        other = around(fixture_plan(), "C2")
        for found in (second, other):
            self.assertTrue(np.array_equal(first.xs, found.xs) and np.array_equal(first.ys, found.ys))
            self.assertTrue(np.array_equal(first.rots, found.rots) and np.array_equal(first.order, found.order))
        # the survey looks at the placed movable parts that are no anchors: C1 and Q2
        self.assertEqual([(row["ref"], row["kind"]) for row in result["parts"]], [("C1", "decoupling"), ("Q2", "fet")])
        self.assertEqual(result["by_kind"]["decoupling"]["within_top_5"], 1)
        self.assertEqual(result["by_kind"]["fet"]["over_limit"], 1)      # 4.3 mm between the FETs: over the 3.0 mm

    def test_ten_thousand_places_in_seconds(self):
        """CASE-014: candidates are tested by the thousand - legality and all tiers of the score."""
        plan = fixture_plan()
        gx, gy = np.meshgrid(np.linspace(101.0, 159.0, 100), np.linspace(101.0, 139.0, 100))
        around(plan, "C2", fine=False)                           # the obstacle index is built once per board state
        started = time.perf_counter()
        found = candidates.at(plan, "C2", gx.ravel(), gy.ravel(), (0.0,), ("F",))
        spent = time.perf_counter() - started
        self.assertEqual(found.tested, 10000)
        self.assertGreater(len(found), 8000)
        self.assertLess(spent, 10.0, f"10 000 places took {spent:.2f} s")       # measured: 0.7 s

    def test_places_in_pieces_give_the_same_list(self):
        """A large part over a large board is tested and scored in pieces (CHUNK_PAD_PLACES places x pads: the
        1 mm grid of video_4layer for its 160-pad IC took more memory than the PC has). A piece is worked on its
        own, so the candidates, their order and every score are the same as in one go."""
        plan = fixture_plan()
        gx, gy = np.meshgrid(np.arange(101.0, 159.0, 0.5), np.arange(101.0, 139.0, 0.5))
        self.assertEqual([(piece.start, piece.stop) for piece in candidates._pieces(10, 4)], [(0, 10)])
        self.assertEqual([(piece.start, piece.stop) for piece in candidates._pieces(150, 10 ** 9)], [(0, 64), (64, 128), (128, 150)])
        self.assertEqual(candidates._pieces(0, 8), [])
        kept = candidates.CHUNK_PAD_PLACES
        try:
            for ref in ("C2", "U2"):                             # a two-pad capacitor and the SOT-23 of the buck
                candidates.CHUNK_PAD_PLACES = 10 ** 9
                whole = candidates.at(plan, ref, gx.ravel(), gy.ravel(), candidates.ROTATIONS, ("F",))
                candidates.CHUNK_PAD_PLACES = 500                # pieces of 250 places and fewer
                pieces = candidates.at(plan, ref, gx.ravel(), gy.ravel(), candidates.ROTATIONS, ("F",))
                self.assertGreater(len(candidates._pieces(gx.size, len(plan.model.parts[ref].fp.pads))), 20)
                self.assertGreater(len(whole), 1000, ref)
                self.assertEqual((pieces.tested, len(pieces)), (whole.tested, len(whole)), ref)
                for name in ("xs", "ys", "rots", "sides", "order"):
                    self.assertTrue(np.array_equal(getattr(whole, name), getattr(pieces, name)), f"{ref} {name}")
                for name in score.ARRAYS:
                    self.assertTrue(np.array_equal(getattr(whole.scores, name), getattr(pieces.scores, name)), f"{ref} {name}")
                self.assertEqual(sorted(whole.scores.detail), sorted(pieces.scores.detail))
                for key, values in whole.scores.detail.items():
                    self.assertTrue(np.array_equal(values, pieces.scores.detail[key], equal_nan=True), f"{ref} {key}")
        finally:
            candidates.CHUNK_PAD_PLACES = kept

    def test_the_search_of_an_anchor_is_bounded(self):
        """The whole-board search of an anchor takes a wider grid where grid points x pads pass the bound; the
        asked grid is then searched round the places chosen from it (`anchor_closer`)."""
        plan = fixture_plan()
        block_id = "U2_buck"
        anchor = plan.block[block_id]["anchor"]
        pads_of_anchor = len(plan.model.parts[anchor].fp.pads)
        box = plan.model.outline.bounds
        self.assertEqual(candidates._grid_size(box, 1.0), len(candidates._grid([box], 1.0)[0]))
        self.assertEqual(candidates._grid_size(box, 0.25), len(candidates._grid([box], 0.25)[0]))
        points = candidates._grid_size(box, 1.0)
        # within the bound: the asked grid, as before
        asked = candidates.anchor_places(plan, block_id, step=1.0)
        self.assertEqual((asked.step_mm, candidates.anchor_step(plan, block_id, 1.0)), (1.0, 1.0))
        self.assertEqual(asked.tested, points * len(candidates.ROTATIONS))
        # a bound that the 2 mm grid just keeps: the step is doubled once
        bound = float(candidates._grid_size(box, 2.0) * pads_of_anchor)
        self.assertLess(bound, points * pads_of_anchor)
        self.assertEqual(candidates.anchor_step(plan, block_id, 1.0, bound), 2.0)
        self.assertEqual(candidates.anchor_step(plan, block_id, 1.0, bound - 1.0), 4.0)
        coarse = candidates.anchor_places(plan, block_id, step=1.0, work_max=bound)
        self.assertEqual(coarse.step_mm, 2.0)
        self.assertLessEqual(coarse.tested * pads_of_anchor, bound * len(candidates.ROTATIONS))
        self.assertTrue(np.all(np.abs(np.round(coarse.xs / 2.0) * 2.0 - coarse.xs) < 1e-6))          # a 2 mm grid ...
        self.assertTrue(set(zip(coarse.xs.tolist(), coarse.ys.tolist(), coarse.rots.tolist()))
                        <= set(zip(asked.xs.tolist(), asked.ys.tolist(), asked.rots.tolist())))    # ... of the same places
        # the second pass: the 1 mm grid within 2 mm of the three best places, joined, nothing twice
        best = coarse.best(3, apart=3.0)
        closer = candidates.anchor_closer(plan, block_id, best, 1.0, 2.0, coarse=coarse)
        self.assertEqual(closer.step_mm, 1.0)
        self.assertGreater(len(closer), len(coarse))
        keys = set(zip(closer.xs.tolist(), closer.ys.tolist(), closer.rots.tolist(), closer.sides.tolist()))
        self.assertEqual(len(keys), len(closer))
        odd = (np.abs(np.round(closer.xs / 2.0) * 2.0 - closer.xs) > 0.5) | (np.abs(np.round(closer.ys / 2.0) * 2.0 - closer.ys) > 0.5)
        self.assertTrue(odd.any())                                               # places the 2 mm grid does not have
        near = np.zeros(len(closer), dtype=bool)
        for x, y, _rot, _side in best:
            near |= (np.abs(closer.xs - x) < 2.0 - 1e-6) & (np.abs(closer.ys - y) < 2.0 - 1e-6)
        self.assertTrue(near[odd].all())                                         # ... all of them round the three places
        # each of them is a place of the asked grid with the same scores: the second pass finds what one pass would
        index_of = {key: number for number, key in enumerate(zip(asked.xs.tolist(), asked.ys.tolist(), asked.rots.tolist()))}
        for number in np.flatnonzero(odd)[:50]:
            twin = index_of[(float(closer.xs[number]), float(closer.ys[number]), float(closer.rots[number]))]
            self.assertEqual(closer.scores.tiers(int(number)), asked.scores.tiers(twin))


# ============================================================================================= human layouts
def manifest_rows(stage: str) -> dict:
    rows = json.loads((ROOT / "bench" / "manifest.json").read_text(encoding="utf-8"))["rows"]
    return {row["board"]: row for row in rows if row["stage"] == stage}


def survey_board(board: str, share: int = 0, shares: int = 1) -> dict:
    """The survey of the human layout of one benchmark board (the input of its route row: the designer's
    placement, tracks removed), classes from the classifier, pin types from the schematic. `share` of `shares`:
    every shares-th part only (a large board is measured by several processes)."""
    import pcbx.netlist
    from pcbx import classify
    project = Project.open(ROOT / manifest_rows("route")[board]["input"])
    started, cpu_started = time.time(), time.process_time()
    plan = Plan(project, classify.classify_nets(project), netlist=pcbx.netlist.load(project))
    refs = candidates.survey_parts(plan)[share::shares]
    result = candidates.survey(plan, refs=refs)
    result["board"] = board
    result["seconds"] = round(time.time() - started, 1)
    result["cpu_seconds"] = round(time.process_time() - cpu_started, 1)      # of this process: what the search costs, whatever else the PC does
    result["tested"] = sum(row["tested"] for row in result["parts"])
    return result


def survey_share(job) -> dict:
    return survey_board(*job)


def table(rows) -> str:
    keys = ("parts", "top_1", "top_5", "top_20", "within", "within_top_1", "within_top_5", "within_top_20", "over_limit",
            "breaks_hard_rule", "no_candidate", "median_distance_mm")
    lines = [f"{'kind':12s}" + "".join(f"{key.replace('within_top', 'w_top').replace('breaks_hard_rule', 'hard').replace('no_candidate', 'none').replace('median_distance_mm', 'median'):>10s}" for key in keys)]
    total = {key: 0 for key in keys[:-1]}
    for kind, entry in candidates.summary(rows).items():
        lines.append(f"{kind:12s}" + "".join(f"{str(entry[key]):>10s}" for key in keys))
        for key in keys[:-1]:
            total[key] += entry[key]
    lines.append(f"{'all':12s}" + "".join(f"{str(total[key]):>10s}" for key in keys[:-1]))
    return "\n".join(lines)


class TestUnplacedBoard(unittest.TestCase):
    """The machinery on an unplaced benchmark input: block by block, the anchor, then its parts in the placer's
    order, each put (in memory) at its best place before the next is looked at. No routing here and no board:
    this is not the placer (HR-METHOD-01), it shows that every part of every block gets legal, scored places."""

    def test_rp2040_minimal_from_the_unplaced_input(self):
        import pcbx.netlist
        from pcbx import classify
        from pcbx.place import legal
        source = ROOT / manifest_rows("place")["public_rp2040_minimal"]["input"]
        before = hashlib.sha256(source.read_bytes()).hexdigest()
        project = Project.open(source)
        plan = Plan(project, classify.classify_nets(project), netlist=pcbx.netlist.load(project))
        model = plan.model
        movable = [ref for ref, part in model.parts.items() if not part.fixed]
        self.assertEqual((len(model.parts), len(movable), len(plan.placed())), (34, 26, 8))
        self.assertEqual(plan.blocks["order"][0], "U3_mcu")
        measured = {}
        for block_id in plan.blocks["order"]:
            anchor = plan.block[block_id]["anchor"]
            if not plan.is_placed(anchor):
                found = candidates.anchor_places(plan, block_id, step=1.0)
                self.assertGreater(len(found), 500, block_id)
                put(plan, anchor, found.best(1)[0])
            for ref in plan.order(block_id)[1:]:
                if model.parts[ref].fixed or plan.is_placed(ref):
                    continue
                found = around(plan, ref)
                self.assertGreater(len(found), 0, f"{ref}: no legal place")
                index = found.distinct(1)[0]
                measured[ref] = (plan.kind(ref), found.scores.tiers(index), found.scores.measured(index))
                put(plan, ref, found.place(index))
        self.assertEqual(sorted(model.unplaced), [])
        for ref in movable:                                          # every place pcbx chose is legal, margin included
            self.assertTrue(legal.check(model, ref, margin=candidates.MARGIN_MM).ok, ref)
        kinds = {}
        for ref, (kind, tiers, _distances) in measured.items():
            entry = kinds.setdefault(kind, [0, 0])
            entry[0] += 1
            entry[1] += tiers["over"] < 0.025 and not tiers["reject"]
        # measured: 12 capacitors with a 1.0 mm rule, 8 of them within it when each takes its best place in turn
        # (the designer: 0 of 12 on this board; what is left for the placer of B-502 is the rest, whose pins the
        # earlier ones have built in); the three bulk capacitors, the crystal and both load capacitors within
        # their limits. It was 9 of 12 until 2026-12-01: this project counts silkscreen findings as errors, and since
        # ruling N-027 a part keeps off the board's own pin labels - the controller stands 4 mm further left for it
        # and C10 misses its pin by 2.4 mm (tmp/builder-c/naive_rp2040.py: 8 with the rule, 9 without). The block
        # loop, which places the capacitors of an IC as a SET, still brings 12 of 12 (CASE-054, test_place_loop).
        self.assertEqual(kinds["decoupling"][0], 12, kinds)
        self.assertGreaterEqual(kinds["decoupling"][1], 8, kinds)
        self.assertEqual((kinds["bulk"], kinds["crystal"], kinds["load_cap"]), ([3, 3], [1, 1], [2, 2]))
        self.assertEqual(hashlib.sha256(source.read_bytes()).hexdigest(), before)


class TestHumanLayouts(unittest.TestCase):
    """How often is the designer's place of a part one of the best N different places pcbx finds?"""

    def test_rp2040_minimal(self):
        result = survey_board("public_rp2040_minimal")
        rows = result["parts"]
        by_kind = result["by_kind"]
        self.assertEqual(len(rows), 23)
        self.assertEqual(sum(entry["no_candidate"] for entry in by_kind.values()), 0)
        # the designer of this board kept none of the twelve 100 nF capacitors within 1.0 mm of its pin
        # (1.85 .. 3.4 mm); pcbx finds every one of them a legal place within the limit
        decoupling = [row for row in rows if row["kind"] == "decoupling"]
        self.assertEqual((len(decoupling), by_kind["decoupling"]["over_limit"]), (12, 12))
        for row in decoupling:
            self.assertGreater(row["present"]["rules"], 15.0, row["ref"])
            self.assertEqual((row["best"]["rules"], row["decided_by"]), (0.0, "rules"), row["ref"])
            self.assertLessEqual(row["best"]["close"], 1.0, row["ref"])
        # the search stays bounded: CPU seconds of this process, not wall-clock time - beside every chat's suites the
        # same survey took 184 s by the clock (2026-12-02 09:02) where it takes 77 - 86 s beside one other job
        self.assertLess(result["cpu_seconds"], 120.0, f"{result['seconds']} s by the clock")
        self.assertGreater(result["tested"], 100000)

    @unittest.skipIf(QUICK, "PCBX_QUICK=1: the 18 human layouts take minutes")
    def test_all_place_rows(self):
        place_rows = manifest_rows("place")
        boards = sorted(place_rows)
        self.assertEqual(len(boards), 18)
        jobs = []                                            # a large board is shared out: 40 footprints per process
        for board in boards:
            shares = max(1, min(6, int(place_rows[board]["footprints"]) // 40))
            jobs.extend((board, share, shares) for share in range(shares))
        jobs.sort(key=lambda job: -int(place_rows[job[0]]["footprints"]) // job[2])
        with ProcessPoolExecutor(max_workers=pool_size()) as pool:
            pieces = list(pool.map(survey_share, jobs))
        SURVEY_OUT.mkdir(parents=True, exist_ok=True)
        rows, results = [], {}
        for piece in pieces:
            result = results.setdefault(piece["board"], {"board": piece["board"], "parts": [], "seconds": 0.0, "tested": 0})
            result["parts"].extend(piece["parts"])
            result["seconds"] = round(result["seconds"] + piece["seconds"], 1)
            result["tested"] += piece["tested"]
        for board in boards:
            result = results[board]
            result["by_kind"] = candidates.summary(result["parts"])
            (SURVEY_OUT / f"{board}.json").write_text(json.dumps(result, indent=1, default=str), encoding="utf-8")
            rows.extend(result["parts"])
        text = table(rows) + "\n\n" + "\n".join(
            f"{board:24s} parts {len(results[board]['parts']):4d}  in the best 20: "
            f"{sum(1 for row in results[board]['parts'] if row['match'] is not None and row['match'] <= 20):4d}  "
            f"places tested {results[board]['tested']:9d}  {results[board]['seconds']:7.1f} s of processes" for board in boards)
        (SURVEY_OUT / "table.txt").write_text(text + "\n", encoding="utf-8")
        print("\n" + text)
        by_kind = candidates.summary(rows)
        self.assertGreater(len(rows), 1000)                  # measured: 1 039 parts
        # a legal place is found for every part (where its own is not legal and its surroundings are full, further out)
        self.assertEqual(sum(entry["no_candidate"] for entry in by_kind.values()), 0)
        # floors a little under the measured shares (the measured numbers are in the comment of FLOORS)
        for kind, key, floor in FLOORS:
            entry = by_kind[kind]
            share = entry[key] / max(entry["within" if key.startswith("within") else "parts"], 1)
            self.assertGreaterEqual(share, floor, f"{kind} {key}: {entry}")
        hits = sum(1 for row in rows if row["match"] is not None and row["match"] <= 20)
        self.assertGreaterEqual(hits / len(rows), 0.38)       # measured: 441 of 1 039 = 42.4 %
        # the owner's own board, laid out by these rules: 110 of 139 parts in the best 20, 41 of 46 decoupling
        # capacitors (all 35 that keep their limit), 18 of 18 bulk capacitors
        h743 = results["h743_fc"]["by_kind"]
        self.assertGreaterEqual(h743["decoupling"]["top_20"] / h743["decoupling"]["parts"], 0.80)
        self.assertGreaterEqual(h743["decoupling"]["within_top_20"] / h743["decoupling"]["within"], 0.90)
        self.assertGreaterEqual(h743["bulk"]["top_20"] / h743["bulk"]["parts"], 0.85)
        own = results["h743_fc"]["parts"]
        self.assertGreaterEqual(sum(1 for row in own if row["match"] is not None and row["match"] <= 20) / len(own), 0.70)


# (kind, count, floor of count / parts - or count / within for the within_top counts).
# Measured 2026-12-01 on the 18 human layouts (1 039 parts, 18.6 million places, 263 s on 6 processes):
#   decoupling  233 parts, 65 keep the 1.0 mm (161 do not: the designers of the public boards rarely do): of the 65,
#               27 / 45 / 57 are the best / one of the best 5 / one of the best 20 different places pcbx finds
#   bulk         87 parts, 44 keep the 3.0 mm: 7 / 18 / 30;   resistor 351 parts: 54 / 96 / 168
#   capacitor (no rule) 117: 17 / 24 / 39;   diode 69: 10 / 21 / 29;   IC inside a block 13: 7 / 9 / 12
FLOORS = (("decoupling", "within_top_20", 0.80), ("decoupling", "within_top_5", 0.60), ("bulk", "within_top_20", 0.58),
          ("resistor", "top_20", 0.42), ("resistor", "top_5", 0.23), ("capacitor", "top_20", 0.28), ("diode", "top_20", 0.35),
          ("ic", "top_5", 0.50))


if __name__ == "__main__":
    unittest.main()
