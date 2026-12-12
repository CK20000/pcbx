"""
Tests of the hard-rule gate (pcbx.checker.gate), of `pcbx check --before` and of check.json as the frozen
bench/score.py reads it (task K-209; swarm/INTERFACES.md sections 4, 5.8 and 6).

The gate rejects, each shown here on a board:
    a new open net                 HR-OUT-02   (CASE-001; also where KiCad's list is cut off at 499: N-018)
    an added DRC error             HR-OUT-03
    a split rail                   HR-SI-08    (CASE-007, KiCad's own fill: a foreign via in the neck of a zone)
    a neck a via made too narrow   HR-SI-08    (the owner's rule of 2026-12-01, ACCEPTANCE_NOTES N-023: a via of
                                               another net may pass through a supply region while the region stays
                                               one piece, keeps its pads and vias and its narrowest part still
                                               carries its current; a track of another net never lies in a fill;
                                               a neck the designer drew too narrow is inherited)
    a part cut off by a fence      HR-SI-08    (N-023f: KiCad's fill deletes the part of a zone that vias fenced off - the
                                               zone stays "one piece" and loses no pad; the copper that is gone tells.
                                               N-023p: counted in connected parts, each against 0.1 mm2 - a pocket
                                               between antipads is reported, a seam of the file is no copper)
    what a stripped input does     HR-SI-08    (an inner supply zone is unconnected there and KiCad fills it
                                               differently - N-023m: its islands go at the first connection, no cut;
                                               N-023o: a zone without fill on the input comes up as one piece and is
                                               compared with KiCad's fill of the result without the run's copper of
                                               other nets. N-023n was withdrawn: no allowance for another zone)
    a ground plane cut in two      HR-SI-01    (N-023g: a plane layer of the judge inputs with ground over less than
                                               80 % of the outline in the result is no reference any more)
    a pour squeezed by other nets  HR-PWR-01   (N-025: asked for every net with a current and zone fill on the input,
                                               the squeezing copper is named; N-025b: each neck against the copper
                                               at its own place on the input's fill, not against the smallest neck
                                               of the net; a neck HR-SI-08 names is not named twice; N-025d: named
                                               is the run's copper of other nets across the way the neck had on
                                               the input, the squeezed net stands in `squeezed` and never in `nets`)
    a 0.3 mm via                   HR-MFG-01
    a 3 mm neck of 0.10 mm track   HR-MFG-02
    a via in a pad                 HR-MFG-03   (N-029: under `via_in_pad: tabs` a via of the pad's own net may stand
                                               in an SMD pad that is a tab on its own pour - checks_misc.tab_pad;
                                               any other word of the profile is an error)
    a fast net on In4              HR-SI-01    (the layer of the H743 without a plane beside it)
    a sense pair laid apart        HR-PWR-02   (constructed on the placement of esc_rev1; laid as a pair it passes)
and what was in the input already is inherited: reported, never blocking.

    CASE-004  a failed check is exit code 1 with a complete check.json, not a crash (here on h743_fc)

Model tests build the input and the result as two board models (no KiCad). The two fixture classes at the end
start KiCad; `run_tests.py --quick` (PCBX_QUICK=1) skips them.
"""
from __future__ import annotations

import importlib.util
import json
import math
import os
import re
import shutil
import subprocess
import sys
import unittest
import uuid
from pathlib import Path
from typing import Tuple
from unittest import mock

from shapely.geometry import Point, Polygon, box
from shapely.ops import unary_union

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

from pcbx.board import Board                                      # noqa: E402
from pcbx.checker import CheckerError, checks_current, checks_misc, drc, gate, regress  # noqa: E402
from pcbx.checker import gate as gate_module                      # noqa: E402
from pcbx.checker.context import Context                          # noqa: E402
from pcbx.checker.tests.test_checks_current import zone_text      # noqa: E402

QUICK = os.environ.get("PCBX_QUICK") == "1"
G4 = ROOT / "boards" / "synth_g4_6layer" / "synth_g4_6layer.kicad_pcb"
LED = ROOT / "boards" / "synth_led_2layer" / "synth_led_2layer.kicad_pcb"
H743 = ROOT / "boards" / "h743_fc" / "H743_FC.kicad_pcb"
ESC = ROOT / "boards" / "esc_rev1" / "foc_g431_rev1.kicad_pcb"
FIXTURES = Path(__file__).resolve().parent / "fixtures"
SCRATCH = ROOT / "tmp" / "checker"
CLASSES = {"schema": 1, "ground_nets": ["GND"], "supply_nets": ["+3V3", "+5V"],
           "nets": {"+3V3": {"class": "power_rail"}, "+5V": {"class": "power_rail"}, "GND": {"class": "gnd"},
                    "/LED_GREEN": {"class": "slow_digital"}, "/LED_RED": {"class": "slow_digital"},
                    "/NRST": {"class": "slow_digital"}, "/BOOT0": {"class": "slow_digital"},
                    "/ADC_IN1": {"class": "analog"}, "/AIN1": {"class": "analog"}}}


def state(*steps, currents=None, planes=("In1.Cu",), opens=None, errors=None, capped=None, classes=None) -> Context:
    """The generated G4 board without its routing, with what `steps` (functions of the board) add to it, and
    KiCad's numbers as given: one state of a run. Six layers; default rules 0.2 mm track; J1 is through-hole."""
    board = Board.load(G4)
    board.strip_routing()
    for step in steps:
        if step is not None:
            step(board)
    opens, errors = dict(opens or {}), dict(errors or {})
    result = {"unconnected_by_net": opens, "unconnected": sum(opens.values()), "errors_by_type": errors,
              "errors": sum(errors.values()), "capped": capped or {"unconnected": False, "types": []}}
    return Context(G4, board=board, classes=classes or CLASSES, currents={"nets": currents or {}},
                   planes=list(planes), drc=result)


def track(net, points, width=0.2, layer="F.Cu"):
    def step(board):
        for start, end in zip(points, points[1:]):
            board.add_track(net, layer, tuple(start), tuple(end), width)
    return step


def via(net, at, size=0.4, drill=0.2):
    return lambda board: board.add_via(net, tuple(at), size, drill)


def status(verdict: dict) -> dict:
    return {rule["id"]: rule["status"] for rule in verdict["hard_rules"]}


def detail(verdict: dict, rule: str) -> str:
    return next(entry["detail"] for entry in verdict["hard_rules"] if entry["id"] == rule)


def broken(verdict: dict) -> list:
    return sorted({entry["rule"] for entry in verdict["breaks"]})


class Work:
    def __enter__(self) -> Path:
        self.path = SCRATCH / f"test_gate_{uuid.uuid4().hex[:8]}"
        self.path.mkdir(parents=True)
        return self.path

    def __exit__(self, *_exc):
        shutil.rmtree(self.path, ignore_errors=True)


# ============================================================================================ what the run laid
class WhatTheRunLaid(unittest.TestCase):
    def test_new_copper_is_found_by_comparing_the_boards_not_by_uuid(self):
        old = track("+5V", [(106.0, 88.0), (113.0, 88.0), (113.0, 100.0)], 0.8)
        before = state(old)
        after = state(old, track("/LED_GREEN", [(131.0, 113.0), (133.0, 113.0)]), via("/LED_GREEN", (135.0, 113.0)))
        # the two models were built apart: the old track has another uuid in each, and is not new for that
        self.assertFalse({str(t.uuid) for t in before.board.tracks} & {str(t.uuid) for t in after.board.tracks})
        found = gate_module.changes(before.board, after.board)
        self.assertEqual((len(found["tracks"]), len(found["vias"]), len(found["zones"])), (1, 1, 0))
        self.assertEqual(found["moved_parts"], [])
        self.assertEqual(found["removed"], {"tracks": 0, "vias": 0, "zones": 0})
        new_track = next(t for t in after.board.tracks if str(t.uuid) == found["tracks"][0])
        self.assertEqual(new_track.net, "/LED_GREEN")
        # the other way round the same items are what a run removed
        self.assertEqual(gate_module.changes(after.board, before.board)["removed"], {"tracks": 1, "vias": 1, "zones": 0})

    def test_a_track_laid_again_wider_is_new(self):
        before = state(track("+5V", [(106.0, 88.0), (113.0, 88.0)], 0.3))
        after = state(track("+5V", [(106.0, 88.0), (113.0, 88.0)], 0.8))
        found = gate_module.changes(before.board, after.board)
        self.assertEqual((len(found["tracks"]), found["removed"]["tracks"]), (1, 1))

    def test_a_moved_part_is_found_by_its_pose(self):
        before = state()
        after = state(lambda board: board.move_footprint("C5", x=150.0, y=112.0),
                      lambda board: board.move_footprint("R6", rot=90.0))
        self.assertEqual(gate_module.changes(before.board, after.board)["moved_parts"], ["C5", "R6"])
        verdict = gate_module.judge(after, before)
        self.assertEqual(verdict["changes"]["moved_parts"], ["C5", "R6"])
        self.assertTrue(verdict["changes"]["nothing_laid"])

    def test_what_the_caller_names_is_added_to_what_the_comparison_finds(self):
        old = track("+5V", [(106.0, 88.0), (113.0, 88.0)], 0.8)
        before, after = state(old), state(old, via("/NRST", (150.0, 107.0), 0.3, 0.15))
        named = {"vias": ["no-such-uuid"]}
        verdict = gate_module.judge(after, before, named)
        self.assertEqual(verdict["changes"]["vias"], 1)                  # the one the comparison found
        self.assertEqual(len(verdict["new_items"]["vias"]), 2)
        self.assertEqual(broken(verdict), ["HR-MFG-01"])


# ============================================================================================ no regression
class NoRegress(unittest.TestCase):
    def test_case_001_a_new_open_net_is_rejected_though_the_total_is_the_same(self):
        before = state(opens={"/IMU2_CS": 1, "+5V": 2})
        after = state(opens={"+3V3": 1, "+5V": 2})
        verdict = gate_module.judge(after, before)
        self.assertFalse(verdict["ok"])
        self.assertEqual(broken(verdict), ["HR-OUT-02"])
        self.assertEqual(verdict["new_open_nets"], ["+3V3"])
        self.assertEqual(verdict["closed_nets"], ["/IMU2_CS"])
        self.assertIn("+3V3 0 -> 1", detail(verdict, "HR-OUT-02"))
        self.assertEqual(status(verdict)["HR-OUT-03"], "pass")

    def test_an_added_drc_error_is_rejected_per_type(self):
        before = state(errors={"clearance": 2})
        after = state(errors={"clearance": 1, "shorting_items": 1})
        verdict = gate_module.judge(after, before)
        self.assertEqual(broken(verdict), ["HR-OUT-03"])
        self.assertEqual(verdict["drc"]["errors_added"], {"shorting_items": [0, 1]})
        self.assertIn("shorting_items 0 -> 1", detail(verdict, "HR-OUT-03"))

    def test_n_018_a_type_at_the_cap_before_and_after_cannot_be_compared_and_does_not_block(self):
        cut = {"unconnected": False, "types": ["clearance"]}
        before = state(errors={"clearance": 499, "track_width": 3}, capped=cut)
        after = state(errors={"clearance": 499, "track_width": 3}, capped=cut)
        verdict = gate_module.judge(after, before)
        self.assertTrue(verdict["ok"], verdict["breaks"])
        self.assertEqual(verdict["drc"]["errors_undecided"], ["clearance"])
        self.assertIn("cannot be compared", detail(verdict, "HR-OUT-03"))
        # a type that reaches its cap only in the result has more errors: that is decided
        worse = gate_module.judge(state(errors={"clearance": 499}, capped=cut), state(errors={"clearance": 12}))
        self.assertEqual(broken(worse), ["HR-OUT-03"])

    def test_k_027_a_count_kicad_does_not_repeat_is_not_held_against_a_run_where_the_input_has_it_already(self):
        # buspirate5: six checks of ONE saved board count `invalid_outline` 8, 8, 9, 8, 8, 9 (its outline is malformed)
        before = state(errors={"invalid_outline": 8, "clearance": 2})
        after = state(errors={"invalid_outline": 9, "clearance": 2})
        self.assertTrue(gate_module.edge_drawings(before.board))                         # the board has drawings there
        verdict = gate_module.judge(after, before)
        self.assertTrue(verdict["ok"], verdict["breaks"])
        self.assertEqual(status(verdict)["HR-OUT-03"], "pass")
        self.assertEqual(verdict["drc"]["errors_added"], {})
        self.assertEqual(verdict["drc"]["errors_not_compared"], {"invalid_outline": [8, 9]})
        said = detail(verdict, "HR-OUT-03")
        self.assertIn("not compared", said)
        self.assertIn("invalid_outline 8 -> 9 - the drawings on Edge.Cuts are the input's", said)
        # a count that fell is named the same way; a count that is the same is not named at all
        fewer = gate_module.judge(before, after)
        self.assertEqual(fewer["drc"]["errors_not_compared"], {"invalid_outline": [9, 8]})
        same = gate_module.judge(state(errors={"invalid_outline": 8, "clearance": 2}), before)
        self.assertEqual(same["drc"]["errors_not_compared"], {})
        self.assertNotIn("not compared", detail(same, "HR-OUT-03"))
        # every other type is compared beside it, as ever - and the detail still names what was left out
        worse = gate_module.judge(state(errors={"invalid_outline": 9, "clearance": 3}), before)
        self.assertEqual(broken(worse), ["HR-OUT-03"])
        self.assertEqual(worse["drc"]["errors_added"], {"clearance": [2, 3]})
        self.assertIn("invalid_outline 8 -> 9", detail(worse, "HR-OUT-03"))

    def test_k_027_from_a_sound_outline_to_a_malformed_one_is_a_break_and_a_moved_drawing_is_said(self):
        def cut_out(board):                              # a part that draws on Edge.Cuts stands elsewhere now
            board.edge_lines.append([(120.0, 100.0), (125.0, 100.0)])
        # the input has NO such error: none repeats, and one in the result is one more
        verdict = gate_module.judge(state(cut_out, errors={"invalid_outline": 1}), state(errors={}))
        self.assertEqual(broken(verdict), ["HR-OUT-03"])
        self.assertEqual(verdict["drc"]["errors_added"], {"invalid_outline": [0, 1]})
        self.assertEqual(verdict["drc"]["errors_not_compared"], {})
        self.assertNotIn("not compared", detail(verdict, "HR-OUT-03"))
        # the input has it already and a drawing moved: not compared either - and the reader is told to look
        moved = gate_module.judge(state(cut_out, errors={"invalid_outline": 9}), state(errors={"invalid_outline": 8}))
        self.assertTrue(moved["ok"], moved["breaks"])
        self.assertIn("1 drawing(s) on Edge.Cuts are NOT the input's", detail(moved, "HR-OUT-03"))

    def test_k_027_the_drawings_on_edge_cuts_are_read_to_the_nanometre_in_any_order(self):
        before, after = state(), state()
        after.board.edge_lines.reverse()                                           # another order in the file
        after.board.edge_lines[0] = [(x + 2e-8, y - 2e-8) for x, y in after.board.edge_lines[0]]      # float dust
        self.assertEqual(gate_module.edge_drawings(before.board), gate_module.edge_drawings(after.board))
        after.board.edge_lines[0] = [(x + 2e-6, y) for x, y in after.board.edge_lines[0]]              # two nanometres
        self.assertNotEqual(gate_module.edge_drawings(before.board), gate_module.edge_drawings(after.board))
        self.assertIsNone(gate_module.edge_drawings(gate_module._Numbers({}).board))        # no board model: not known

    def test_n_018_where_kicads_list_is_cut_off_the_opens_are_counted_from_the_copper(self):
        # KiCad lists 499 unconnected items in both states and names /AIN1 in neither; the copper shows that the
        # run took the track of /AIN1 away
        cut = {"unconnected": True, "types": []}
        listed = {"+5V": 2, "GND": 497}
        before = state(track("/AIN1", [(106.0, 108.0), (113.0, 108.0)]), opens=listed, capped=cut)
        after = state(opens=listed, capped=cut)
        verdict = gate_module.judge(after, before)
        self.assertEqual(broken(verdict), ["HR-OUT-02"])
        self.assertEqual(verdict["new_open_nets"], ["/AIN1"])
        self.assertIn("N-018", verdict["drc"]["opens_counted_from"])
        # the same two boards the other way round: a net was closed, nothing is worse
        better = gate_module.judge(before, after)
        self.assertEqual(status(better)["HR-OUT-02"], "pass")
        self.assertEqual(better["closed_nets"], ["/AIN1"])

    def test_without_an_input_nothing_is_compared(self):
        verdict = gate_module.judge(state(via("/NRST", (150.0, 107.0), 0.3, 0.15)), None)
        self.assertEqual(status(verdict)["HR-OUT-02"], "not_applicable")
        self.assertEqual(status(verdict)["HR-SI-08"], "not_applicable")
        self.assertTrue(verdict["ok"])                                    # nothing is known to be new
        self.assertEqual(len(verdict["hard_rules"]), 19)
        self.assertTrue(verdict["complete"])
        self.assertEqual(verdict["covers"], [rule["id"] for rule in verdict["hard_rules"]])


class SupplyRegionsAndPlanes(unittest.TestCase):
    """HR-SI-08 as the owner refined it (N-023): the pieces, islands, pads and vias of the supply zones. What
    KiCad's fill did is given here as the regions of the two states (the fixtures with KiCad's own fill - the
    tracks in a fill, the necks, the vias that pass - are in WithKiCad); the board is the G4 board, whose +3V3 zone
    on In2 covers 92 % of the outline - a plane - while a zone of 6 x 6 mm on In3 is a region."""

    @staticmethod
    def region(net, layer, pieces=1, area=36.0, pads=(), vias=(), islands=0):
        return {"key": f"{net} @ {layer}", "net": net, "layer": layer, "pieces": pieces, "area_mm2": area,
                "pads": list(pads), "vias": list(vias), "zones": [], "zone_uuids": [], "islands": islands}

    def verdict(self, was, now, *steps, declared=()):
        field = lambda board: board.add_zone("+5V", ["In3.Cu"], [(110, 100), (116, 100), (116, 106), (110, 106)],
                                             name="rail_5v")
        before, after = state(field), state(field, *steps)
        from unittest import mock
        with mock.patch.object(checks_current, "regions", side_effect=[was, now]):
            return gate_module.judge(after, before, declared_regions=declared)

    def test_the_board_wide_zone_is_a_plane_the_small_one_a_region(self):
        board = state().board
        self.assertEqual(board.supply_planes("In2.Cu", ["+3V3", "+5V"]), ["+3V3"])
        self.assertEqual(board.supply_planes("In3.Cu", ["+3V3", "+5V"]), [])
        same = [self.region("+3V3", "In2.Cu", area=2400.0), self.region("+5V", "In3.Cu")]
        verdict = self.verdict(same, same)
        self.assertEqual(status(verdict)["HR-SI-08"], "pass")
        self.assertIn("1 supply region(s) and 1 plane(s)", detail(verdict, "HR-SI-08"))
        self.assertEqual(verdict["literal_rule"]["would_refuse"], False)

    def test_n_023_the_area_of_a_region_is_reported_and_no_longer_refuses(self):
        was = [self.region("+5V", "In3.Cu", area=36.0)]
        smaller = self.verdict(was, [self.region("+5V", "In3.Cu", area=35.5)])
        self.assertTrue(smaller["ok"], smaller["breaks"])
        self.assertIn("reported, not blocking: region +5V @ In3.Cu: area 36.00 -> 35.50 mm2 (-0.50)",
                      detail(smaller, "HR-SI-08"))
        # N-023e: what the rule as written before would have said is carried along, without effect
        literal = smaller["literal_rule"]
        self.assertEqual(literal["area_changed"], [{"region": "+5V @ In3.Cu", "before_mm2": 36.0, "after_mm2": 35.5,
                                                    "own_net_routed_in_this_run": False}])
        self.assertTrue(literal["would_refuse"])
        # within 0.01 mm2 nothing is said at all
        same = self.verdict(was, [self.region("+5V", "In3.Cu", area=36.009)])
        self.assertEqual((same["literal_rule"]["area_changed"], same["literal_rule"]["would_refuse"]), ([], False))

    def test_a_zone_gets_no_more_pieces_no_new_island_and_keeps_its_pads_and_vias(self):
        was = [self.region("+3V3", "In2.Cu", pieces=1, area=2400.0, pads=["U1.2"], vias=["120.000,95.000"])]
        holes = self.verdict(was, [self.region("+3V3", "In2.Cu", area=2380.0, pads=["U1.2"], vias=["120.000,95.000"])])
        self.assertTrue(holes["ok"], holes["breaks"])
        self.assertIn("reported, not blocking: plane +3V3 @ In2.Cu: area 2400.00 -> 2380.00 mm2 (-20.00)",
                      detail(holes, "HR-SI-08"))
        split = self.verdict(was, [self.region("+3V3", "In2.Cu", pieces=2, area=2380.0, pads=["U1.2"],
                                               vias=["120.000,95.000"])])
        self.assertEqual(broken(split), ["HR-SI-08"])
        self.assertIn("plane +3V3 @ In2.Cu: pieces 1 -> 2", detail(split, "HR-SI-08"))
        lost = self.verdict(was, [self.region("+3V3", "In2.Cu", area=2380.0, pads=[], vias=["120.000,95.000"])])
        self.assertEqual(broken(lost), ["HR-SI-08"])
        self.assertIn("1 pad(s) no longer in the fill: U1.2", detail(lost, "HR-SI-08"))
        # video_4layer In2 has 4 pieces in the human original: "no more than before", not "one"
        four = [self.region("+3V3", "In2.Cu", pieces=4, area=2400.0)]
        self.assertEqual(status(self.verdict(four, four))["HR-SI-08"], "pass")
        # N-023a: no new island - a piece that holds no pad and no via of its net - also where the count of
        # pieces is what it was
        two = [self.region("+5V", "In3.Cu", pieces=2, pads=["J1.1", "C1.1"])]
        island = self.verdict(two, [self.region("+5V", "In3.Cu", pieces=2, pads=["J1.1", "C1.1"], islands=1)])
        self.assertEqual(broken(island), ["HR-SI-08"])
        self.assertIn("region +5V @ In3.Cu: islands (pieces without a pad or via of the net) 0 -> 1",
                      detail(island, "HR-SI-08"))
        kept = [self.region("+5V", "In3.Cu", pieces=2, islands=1)]
        self.assertEqual(status(self.verdict(kept, kept))["HR-SI-08"], "pass")       # an island of the input stays

    def test_a_region_that_is_gone_or_new_in_two_pieces_is_rejected(self):
        was = [self.region("+5V", "In3.Cu", pads=["J1.1"])]
        gone = self.verdict(was, [])
        self.assertEqual(broken(gone), ["HR-SI-08"])
        self.assertIn("region +5V @ In3.Cu: gone", detail(gone, "HR-SI-08"))
        new = self.verdict([], [self.region("+5V", "In3.Cu", pieces=2)])
        self.assertIn("region +5V @ In3.Cu: new, in 2 pieces", detail(new, "HR-SI-08"))
        self.assertEqual(status(self.verdict([], [self.region("+5V", "In3.Cu")]))["HR-SI-08"], "pass")


class LostCopper(unittest.TestCase):
    """ACCEPTANCE_NOTES N-023f, point (6), as geometry (gate.lost_outside): what a zone lost between two fills,
    outside the antipads of the holes a run made - "a via takes its antipad out of the zone and nothing more". No
    board and no KiCad here: the fixtures with KiCad's own fill are in WithKiCad."""

    PLANE = box(0.0, 0.0, 40.0, 20.0)                                 # 800 mm2

    @staticmethod
    def antipad(x: float, y: float, radius: float = 0.5):
        return Point(x, y).buffer(radius)

    def test_a_via_takes_its_antipad_and_nothing_more(self):
        holes = [self.antipad(10.0, 10.0), self.antipad(25.0, 10.0)]
        now = self.PLANE.difference(unary_union(holes))
        measured = gate_module.lost_outside(self.PLANE, now, holes, 0.25)
        self.assertAlmostEqual(measured["lost_mm2"], 2 * math.pi * 0.25, delta=0.02)
        self.assertEqual((measured["cut_mm2"], measured["parts"]), (0.0, []))

    def test_the_web_between_two_antipads_that_kicad_prunes_is_no_cut(self):
        # two antipads 0.2 mm apart: the web between them is below the zone's minimum thickness of 0.25 mm and
        # KiCad's fill drops it. What is gone lies within the minimum thickness of an antipad.
        holes = [self.antipad(10.0, 10.0), self.antipad(11.2, 10.0)]
        web = box(10.4, 9.85, 10.8, 10.15)
        now = self.PLANE.difference(unary_union(holes + [web]))
        measured = gate_module.lost_outside(self.PLANE, now, holes, 0.25)
        self.assertGreater(measured["lost_mm2"], 2 * math.pi * 0.25)
        self.assertEqual(measured["cut_mm2"], 0.0)
        # the same hole in the fill with antipads that are NOT grown by the minimum thickness would count
        self.assertGreater(gate_module.lost_outside(self.PLANE, now, holes, 0.0)["cut_mm2"], 0.01)

    def test_the_part_a_fence_of_vias_cut_off_is_a_cut(self):
        # a fence across the plane at x = 20, antipad to antipad: KiCad's fill deletes the right half, which holds
        # no pad of the net. Lost: the right half and the left halves of the twenty antipads.
        holes = [self.antipad(20.0, 0.5 + step) for step in range(20)]
        now = box(0.0, 0.0, 20.0, 20.0).difference(unary_union(holes))
        measured = gate_module.lost_outside(self.PLANE, now, holes, 0.25)
        self.assertAlmostEqual(measured["lost_mm2"], 400.0 + 20 * math.pi * 0.25 / 2.0, delta=0.1)
        self.assertGreater(measured["cut_mm2"], 380.0)                # the half, less the strip beside the fence
        self.assertLess(measured["cut_mm2"], 400.0)
        self.assertAlmostEqual(measured["parts"][0].area, measured["cut_mm2"], delta=0.01)       # one part
        self.assertGreater(measured["parts"][0].representative_point().x, 20.0)

    def test_copper_lost_where_no_hole_of_the_run_is_counts_in_full(self):
        # a strip of 0.1 mm along one edge (the clearance of a track of another net laid beside the zone)
        measured = gate_module.lost_outside(self.PLANE, box(0.0, 0.0, 40.0, 19.9), [], 0.25)
        self.assertAlmostEqual(measured["cut_mm2"], 4.0, delta=0.001)
        same = gate_module.lost_outside(self.PLANE, self.PLANE, [], 0.25)
        self.assertEqual((same["lost_mm2"], same["cut_mm2"]), (0.0, 0.0))
        # a zone that had no fill lost nothing; one whose fill is gone lost all of it
        self.assertEqual(gate_module.lost_outside(box(0, 0, 0, 0), self.PLANE, [], 0.25)["cut_mm2"], 0.0)
        self.assertAlmostEqual(gate_module.lost_outside(self.PLANE, None, [], 0.25)["cut_mm2"], 800.0, delta=0.001)

    def test_seams_and_the_polygon_of_an_arc_are_no_copper(self):
        # Measured on video_4layer (K-217; BUILDER-A's candidate of 2026-12-01 15:43, +5V plane on In2, 681 vias of
        # other nets): 1538 of the 1548 lost "parts" are SEAMS OF THE FILE - KiCad writes a piece of fill with its
        # holes as one ring, each hole hung on the outline by a slit whose foot is an extra corner on an edge, at a
        # whole nanometre; two fills have other slits and differ by a triangle 0.4 to 3.7 nm high per slit. Together
        # 0.0001 mm2: they never reach the tolerance, but they are no copper and are not counted as parts.
        # (1) KiCad draws the antipad as a polygon up to 0.005 mm outside the circle; a zone whose minimum thickness
        # is 0 gives the antipad nothing to grow by - it is grown by GROW_FLOOR_MM at least
        hole = self.antipad(10.0, 10.0)
        drawn = Point(10.0, 10.0).buffer(0.504)
        measured = gate_module.lost_outside(self.PLANE, self.PLANE.difference(drawn), [hole], 0.0)
        self.assertGreater(measured["lost_mm2"], math.pi * 0.25)
        self.assertEqual((measured["cut_mm2"], measured["parts"]), (0.0, []))
        # (2) a seam of 0.004 mm along 30 mm (0.12 mm2 - more than the tolerance) is nowhere as wide as SLIVER_MM
        seam = gate_module.lost_outside(self.PLANE, self.PLANE.difference(box(5.0, 5.0, 35.0, 5.004)), [], 0.25)
        self.assertGreater(seam["lost_mm2"], gate_module.CUT_TOLERANCE_MM2)
        self.assertEqual(seam["cut_mm2"], 0.0)
        # a strip of 0.05 mm is copper and counts in full
        strip = gate_module.lost_outside(self.PLANE, self.PLANE.difference(box(5.0, 5.0, 35.0, 5.05)), [], 0.25)
        self.assertAlmostEqual(strip["cut_mm2"], 1.5, delta=0.001)
        self.assertLessEqual(gate_module.SLIVER_MM, 0.01)
        self.assertGreaterEqual(gate_module.GROW_FLOOR_MM, 0.005)


def rect(x0, y0, x1, y1):
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


def with_fill(zone: str, layer: str, *rings) -> str:
    """A zone text with its fill written by hand, in KiCad's own form: one filled_polygon per piece."""
    fills = "".join(f'\t\t(filled_polygon\n\t\t\t(layer "{layer}")\n\t\t\t(pts\n\t\t\t\t'
                    + " ".join(f"(xy {x} {y})" for x, y in ring) + "\n\t\t\t)\n\t\t)\n" for ring in rings)
    cut = zone.rindex("\t)\n")
    return zone[:cut] + fills + zone[cut:]


def on_two_layers(zone: str) -> str:
    """The zone of zone_text() on F.Cu and In3.Cu: tied to a pad on the front, it has NO fill on In3 until a via
    of its net reaches it (KiCad deletes its copper there as an island) - a zone without fill on the input."""
    return zone.replace('(layer "In3.Cu")', '(layers "F.Cu" "In3.Cu")')


class OtherZonesOfTheInput(unittest.TestCase):
    """ACCEPTANCE_NOTES N-023n WAS WITHDRAWN (D-159): there is no allowance for copper that "went to another zone of
    the input". It was ruled for a zone of the input that is empty there and takes its copper out of a supply region
    once its net is connected - a case KiCad 9.0.6 never makes: it takes a zone out of a lower one by its OUTLINE
    whether it has fill or not (WithKiCad.test_n_023n_...; on public_motormonster the +12V region has 0.000 mm2 of
    input fill inside the outlines of the phase zones). Shown here on fills WRITTEN BY HAND - a filler that behaved
    as the note assumed: a +5V region of 20 x 12 mm on In3 whose input fill covers the place of a +3V3 pour of
    5.5 x 6 mm. The gate says "cut" and "track in the fill" for a pour of the input exactly as for a pour the run
    created."""

    RAIL = zone_text("+5V", "In3.Cu", rect(110, 96, 130, 108), "rail_5v", priority=1)
    POUR = on_two_layers(zone_text("+3V3", "In3.Cu", rect(123, 98, 128.5, 104), "pour_3v3", priority=2))
    # the run: the first via of +3V3 in its pour, and a track of +3V3 on In3 inside the pour
    LAID = {"vias": [("+3V3", (125.5, 102.5))], "tracks": [("+3V3", "In3.Cu", [(125.5, 102.5), (125.5, 99.5)], 0.2)]}

    def model(self, work: Path, name: str, zones, vias=(), tracks=()) -> Context:
        board = Board.load(G4)
        board.strip_routing()
        for net, position in vias:
            board.add_via(net, position, 0.6, 0.3)
        for net, layer, points, width in tracks:
            for start, end in zip(points, points[1:]):
                board.add_track(net, layer, start, end, width)
        text = board.dumps()
        cut = text.rindex("\t(embedded_fonts no)")
        path = work / f"{name}.kicad_pcb"
        path.write_text(text[:cut] + "".join(zones) + text[cut:], encoding="utf-8")
        numbers = {"unconnected_by_net": {}, "unconnected": 0, "errors_by_type": {}, "errors": 0,
                   "capped": {"unconnected": False, "types": []}}
        return Context(path, board=Board.load(path), classes=CLASSES, currents={"nets": {}}, planes=["In1.Cu"],
                       drc=numbers)

    def test_no_allowance_for_another_zone_of_the_input_or_of_the_run(self):
        whole = with_fill(self.RAIL, "In3.Cu", rect(110, 96, 130, 108))
        # the region with the place of the pour and the clearance of 0.2 mm taken out: four rectangles round it
        around = with_fill(self.RAIL, "In3.Cu", rect(110, 96, 122.8, 108), rect(128.7, 96, 130, 108),
                           rect(122.8, 96, 128.7, 97.8), rect(122.8, 104.2, 128.7, 108))
        on_front = with_fill(self.POUR, "F.Cu", rect(123, 98, 128.5, 104))
        filled = with_fill(on_front, "In3.Cu", rect(123, 98, 128.5, 104))
        for label, zones_before, named in (("a pour of the input", [whole, on_front], 2),
                                           ("a pour the run created", [whole], 3)):
            with self.subTest(label), Work() as work:
                before = self.model(work, "before", zones_before)
                after = self.model(work, "after", [around, filled], **self.LAID)
                verdict = gate_module.judge(after, before)
                self.assertEqual(broken(verdict), ["HR-SI-08"])
                entry = verdict["breaks"][0]
                self.assertEqual(entry["findings"], 2)
                self.assertIn("region +5V @ In3.Cu: 1 track(s) of other nets laid in its fill "
                              "(track of +3V3 at (125.50, 101.00))", entry["items"])
                self.assertRegex(entry["items"][1], r"^region \+5V @ In3\.Cu: cut - 36\.00 mm2 of its fill is gone ")
                # named: the via and the track of +3V3 - and the pour itself when the run created it
                self.assertEqual((entry["nets"], len(entry["uuids"])), (["+3V3"], named))
                region = next(item for item in verdict["zone_cuts"]["listed"] if item["zone"] == "region +5V @ In3.Cu")
                self.assertAlmostEqual(region["lost_mm2"], 5.9 * 6.4, delta=0.01)        # the pour and its clearance
                self.assertNotIn("to_other_zones_of_the_input_mm2", region)


def hand_model(work: Path, name: str, zones, vias=(), tracks=(), currents=None, pads=None) -> Context:
    """The G4 board without its routing, with zones whose fills are written by hand (with_fill), as a judged state.
    `pads`: {pad name: (width, height)} - the size of a pad as it is written into the board (N-029: a tab)."""
    board = Board.load(G4)
    board.strip_routing()
    for pad_name, (width, height) in (pads or {}).items():
        board.pad(pad_name).node.child("size").set_atoms(width, height)
    for net, position in vias:
        board.add_via(net, position, 0.6, 0.3)
    for net, layer, points, width in tracks:
        for start, end in zip(points, points[1:]):
            board.add_track(net, layer, start, end, width)
    text = board.dumps()
    cut = text.rindex("\t(embedded_fonts no)")
    path = work / f"{name}.kicad_pcb"
    path.write_text(text[:cut] + "".join(zones) + text[cut:], encoding="utf-8")
    numbers = {"unconnected_by_net": {}, "unconnected": 0, "errors_by_type": {}, "errors": 0,
               "capped": {"unconnected": False, "types": []}}
    return Context(path, board=Board.load(path), classes=CLASSES, currents={"nets": currents or {}}, planes=["In1.Cu"],
                   drc=numbers)


class ANeckOfAnInputZoneSqueezedByOtherNets(unittest.TestCase):
    """ACCEPTANCE_NOTES N-025 (D-171) on fills WRITTEN BY HAND: HR-PWR-01 (b) - the neck of a zone fill of the input
    that is narrower now than its current needs - is asked for every net with a current that has zone fill on the
    input, whether or not that net has new copper, and the finding names the run's copper of OTHER nets at the neck.
    Before, a pour that tracks of other nets squeezed was judged only when its own net happened to have new copper
    too, and the finding named that net's own copper. (On KiCad's fill: WithKiCad.test_n_025_...)

    A +5V pour on the BACK - an outer layer: no region of HR-SI-08 -, two fields joined by a neck of 2.4 mm, the
    only way from C1.1 to U1.3 for 3 A (each hangs on a via through a track on the front). The run lays a ground
    track on the back that ends in the neck and leaves 0.5 mm of it; +5V itself gets no new copper."""

    AMPS = {"+5V": {"amps": 3.0}}
    FEED = [("+5V", "F.Cu", [(113.0, 100.0), (113.0, 103.0)], 1.0),
            ("+5V", "F.Cu", [(123.0, 103.0), (123.0, 96.0), (122.3, 96.0), (122.3, 93.0)], 1.0)]
    ENDS = [("+5V", (113.0, 103.0)), ("+5V", (123.0, 103.0))]
    POUR = zone_text("+5V", "B.Cu", [(110, 100), (116, 100), (116, 101.8), (120, 101.8), (120, 100), (126, 100),
                                     (126, 106), (120, 106), (120, 104.2), (116, 104.2), (116, 106), (110, 106)],
                     "pour_5v")
    WIDE = [(110, 100), (116, 100), (116, 101.8), (120, 101.8), (120, 100), (126, 100), (126, 106), (120, 106),
            (120, 104.2), (116, 104.2), (116, 106), (110, 106)]
    # the same fill with what a ground track of 0.2 mm up to (118, 103.4) and 0.2 mm of clearance take out of it
    NOTCHED = [(110, 100), (116, 100), (116, 101.8), (117.7, 101.8), (117.7, 103.7), (118.3, 103.7), (118.3, 101.8),
               (120, 101.8), (120, 100), (126, 100), (126, 106), (120, 106), (120, 104.2), (116, 104.2), (116, 106),
               (110, 106)]
    SQUEEZE = {"vias": [("GND", (118.0, 99.0))], "tracks": [("GND", "B.Cu", [(118.0, 99.0), (118.0, 103.4)], 0.2)]}
    ELSEWHERE = {"vias": [("GND", (111.5, 108.0))]}

    def judged(self, work: Path, fill_before, fill_after, laid: dict) -> Tuple[dict, Context]:
        before = hand_model(work, "before", [with_fill(self.POUR, "B.Cu", fill_before)], vias=self.ENDS,
                            tracks=self.FEED, currents=self.AMPS)
        after = hand_model(work, "after", [with_fill(self.POUR, "B.Cu", fill_after)],
                           vias=self.ENDS + list(laid.get("vias", ())),
                           tracks=self.FEED + list(laid.get("tracks", ())), currents=self.AMPS)
        return gate_module.judge(after, before), after

    def test_a_pour_squeezed_by_a_track_of_another_net_is_refused_and_the_track_is_named(self):
        with Work() as work:
            verdict, after = self.judged(work, self.WIDE, self.NOTCHED, self.SQUEEZE)
            needed = checks_current.required_width(after, "+5V", "B.Cu", 3.0)[0]
            self.assertTrue(0.5 < needed < 2.4, needed)                  # the neck was wide enough, it is not now
            self.assertEqual(broken(verdict), ["HR-PWR-01"])
            entry = verdict["breaks"][0]
            self.assertEqual(entry["findings"], 1)
            self.assertRegex(entry["items"][0],
                             r"^\+5V neck in the fill towards via \d on B\.Cu at \(\d+\.\d+, \d+\.\d+\): 0\.[45]\d\d mm "
                             r"for 3 A, needs \d\.\d\d\d mm \(zone of the input, the widest way between the same pads "
                             r"was at least \d\.\d\d\d mm on the input: narrower now; squeezed by track of GND at "
                             r"\(118\.00, 101\.20\)\)$")
            self.assertEqual(entry["squeezed"], ["+5V"])                 # N-025d: the victim, in a key of its own
            # what the break names: the ground track on the back - not the via 4 mm away, and nothing of +5V
            laid = [str(item.uuid) for item in after.board.tracks if item.net == "GND"]
            self.assertEqual((entry["nets"], entry["uuids"]), (["GND"], laid))
            self.assertEqual(verdict["changes"]["tracks"], 1)
            self.assertNotIn("+5V", {item.net for item in after.board.tracks if str(item.uuid) in entry["uuids"]})

    def test_the_same_board_without_the_squeezing_copper_passes(self):
        with Work() as work:
            verdict, _after = self.judged(work, self.WIDE, self.WIDE, self.ELSEWHERE)
        self.assertTrue(verdict["ok"], verdict["breaks"])
        self.assertEqual(status(verdict)["HR-PWR-01"], "pass")
        self.assertIn("0 net(s) with a current and new copper", detail(verdict, "HR-PWR-01"))
        self.assertIn("1 more net(s) with a current and zone fill on the input: no neck of a fill made narrower "
                      "than its current needs (N-025)", detail(verdict, "HR-PWR-01"))

    def test_a_neck_as_narrow_on_the_input_is_no_finding(self):
        # the designer's own neck of 0.5 mm; the run lays a ground via elsewhere
        with Work() as work:
            verdict, _after = self.judged(work, self.NOTCHED, self.NOTCHED, self.ELSEWHERE)
        self.assertTrue(verdict["ok"], verdict["breaks"])
        inherited = [entry["detail"] for entry in verdict["inherited"] if entry["rule"] == "HR-PWR-01"]
        self.assertEqual(len([text for text in inherited if "neck in the fill towards" in text]), 1)
        self.assertTrue(all(text.endswith(": zone of the input") for text in inherited), inherited)
        # N-025b: compared at its own place - as narrow there on the input
        self.assertRegex(inherited[0], r": 0\.[45]\d\d mm for 3 A, needs \d\.\d\d\d mm; the widest way between the "
                                       r"same pads was 0\.[45]\d\d mm on the input: zone of the input$")

    def test_a_narrower_neck_with_no_copper_of_another_net_at_it_says_so(self):
        # the fill is narrower and nothing the run laid lies at the neck (a model: KiCad would not fill it so):
        # refused all the same - the neck is below its width and was not -, and the finding says that it names nothing
        with Work() as work:
            verdict, after = self.judged(work, self.WIDE, self.NOTCHED, self.ELSEWHERE)
            needed = checks_current.required_width(after, "+5V", "B.Cu", 3.0)[0]
        self.assertEqual(broken(verdict), ["HR-PWR-01"])
        entry = verdict["breaks"][0]
        self.assertIn(f"narrower now; no copper of another net of this run lies across that way, nor within "
                      f"{needed + 0.2:.2f} mm of its narrowest place on B.Cu)", entry["items"][0])
        # N-025d: nothing is named - the zone's own net is the victim, not the culprit, and stands in `squeezed`
        self.assertEqual((entry["nets"], entry["uuids"]), ([], []))
        self.assertEqual(entry["squeezed"], ["+5V"])

    def test_without_copper_of_this_run_nothing_was_squeezed_by_it(self):
        # no track, via or zone of the run: point (b) is about what the run's copper does - not asked
        with Work() as work:
            verdict, _after = self.judged(work, self.WIDE, self.WIDE, {})
        self.assertTrue(verdict["ok"], verdict["breaks"])
        self.assertEqual(status(verdict)["HR-PWR-01"], "not_applicable")
        self.assertIn("no copper of this run beside a zone fill of such a net", detail(verdict, "HR-PWR-01"))


class AManualSpoke(unittest.TestCase):
    """ACCEPTANCE_NOTES N-011c on fills WRITTEN BY HAND: a track piece with one end in a pad and the other on the piece
    of zone fill that the pad's own spokes reach - a manual spoke, which KiCad counts as a spoke of the pad - is no
    item of HR-PWR-01 (a); point (b) judges the pad's current against the pour's spokes and the track together.
    Before, such a piece closed a ring round the thermal gap, was a mesh and was asked for the NET's whole current
    (BUILDER-A on esc_rev1, pad Q10.3: 0.4 mm where 24.7 A ask for 83.7 mm).

    A +5V pour on the back round the through-hole pad J1.1 (2.4 mm round at (106, 88)): a field with the hole of the
    thermal relief (the pad and a gap of 0.5 mm) and two spokes of 0.5 mm, to the right and downwards; a via of +5V
    in the field, tied to C1.1 on the front. 3 A need 1.194 mm on the back; the two spokes give the pad 1.0 mm."""

    AMPS = {"+5V": {"amps": 3.0}}
    POUR = zone_text("+5V", "B.Cu", rect(96, 84, 110, 91.5), "pour_5v")
    FIELD = [rect(96, 84, 110, 86.3), rect(96, 89.7, 110, 91.5), rect(96, 86.3, 104.3, 89.7), rect(107.7, 86.3, 110, 89.7)]
    RIGHT, DOWN = rect(106.9, 87.75, 107.7, 88.25), rect(105.75, 88.9, 106.25, 89.7)
    VIAS = [("+5V", (109.0, 85.2))]
    TIE = [("+5V", "F.Cu", [(109.0, 85.2), (113.0, 85.2), (113.0, 100.0)], 1.2)]

    def judged(self, work: Path, laid_tracks, fill_after=None, laid_vias=()) -> Tuple[dict, Context]:
        whole = self.FIELD + [self.RIGHT, self.DOWN]
        before = hand_model(work, "before", [with_fill(self.POUR, "B.Cu", *whole)], vias=self.VIAS, tracks=self.TIE,
                            currents=self.AMPS)
        after = hand_model(work, "after", [with_fill(self.POUR, "B.Cu", *(fill_after or whole))],
                           vias=self.VIAS + list(laid_vias), tracks=self.TIE + list(laid_tracks), currents=self.AMPS)
        return gate_module.judge(after, before), after

    def test_a_manual_spoke_of_the_run_is_no_conductor_of_the_net(self):
        # 0.4 mm from the middle of the pad to the left, 0.4 mm into the fill beyond the gap (0.9 mm outside the pad)
        with Work() as work:
            verdict, after = self.judged(work, [("+5V", "B.Cu", [(106.0, 88.0), (103.9, 88.0)], 0.4)])
            self.assertTrue(verdict["ok"], verdict["breaks"])
            self.assertEqual(status(verdict)["HR-PWR-01"], "pass")
            self.assertIn("0 new track piece(s)", detail(verdict, "HR-PWR-01"))
            self.assertIn("1 manual spoke(s) of this run judged with the spokes the pour gives their pads (N-011c)",
                          detail(verdict, "HR-PWR-01"))
            # what the pad has now: the two spokes of the pour and the track, 1.4 mm for 3 A - no neck any more;
            # the widest single way to the pad is still one spoke of 0.5 mm, as on the input: inherited
            graph = checks_current.copper_graph(after, "+5V")
            at_the_pad = next(neck for neck in checks_current.zone_necks(after, graph) if neck["kind"] == "fill at pad J1.1")
            self.assertAlmostEqual(at_the_pad["width_mm"], 1.4, delta=0.03)
            inherited = [item["detail"] for item in verdict["inherited"] if item["rule"] == "HR-PWR-01"]
            self.assertEqual(len(inherited), 1, inherited)
            self.assertRegex(inherited[0], r"^\+5V neck in the fill towards pad J1\.1 on B\.Cu at .*: 0\.[45]\d\d mm with 1 "
                                           r"manual spoke\(s\) of the pad \(N-011c\) for 3 A, needs 1\.194 mm; the widest "
                                           r"way between the same pads was 0\.[45]\d\d mm on the input: zone of the input$")

    def test_the_same_track_to_a_far_part_of_the_pour_stays_a_conductor(self):
        # 6 mm long, 4.8 mm of it outside the pad: it lies in parallel with the pour and is asked for the net's current
        with Work() as work:
            verdict, after = self.judged(work, [("+5V", "B.Cu", [(106.0, 88.0), (100.0, 88.0)], 0.4)])
            self.assertEqual(broken(verdict), ["HR-PWR-01"])
            entry = verdict["breaks"][0]
            self.assertEqual(entry["items"], ["+5V on B.Cu at (103.00, 88.00): 0.400 mm for 3 A (mesh), needs 1.194 mm"])
            laid = [str(item.uuid) for item in after.board.tracks if item.layer == "B.Cu"]
            self.assertEqual((entry["nets"], entry["uuids"], entry["squeezed"]), (["+5V"], laid, []))

    def test_spokes_and_manual_spoke_together_too_narrow_for_the_pad_are_a_finding_of_b(self):
        # the run lays a ground track below the pad that takes the spoke downwards (the fill keeps its clearance and
        # the spoke has nothing to hold on to), and a manual spoke of 0.2 mm to the left: the pad had 1.0 mm on the
        # input and has 0.5 + 0.2 mm now, for 3 A that need 1.194 mm
        taken = [rect(96, 84, 110, 86.3), rect(96, 89.7, 104.7, 91.5), rect(107.3, 89.7, 110, 91.5),
                 rect(104.7, 90.4, 107.3, 91.5), rect(96, 86.3, 104.3, 89.7), rect(107.7, 86.3, 110, 89.7), self.RIGHT]
        with Work() as work:
            verdict, after = self.judged(work, [("+5V", "B.Cu", [(106.0, 88.0), (103.9, 88.0)], 0.2),
                                                ("GND", "B.Cu", [(105.0, 90.1), (107.0, 90.1)], 0.2)], fill_after=taken)
            self.assertEqual(broken(verdict), ["HR-PWR-01"])
            entry = verdict["breaks"][0]
            at_the_pad = [text for text in entry["items"] if text.startswith("+5V fill at pad J1.1")]
            self.assertEqual(len(at_the_pad), 1, entry["items"])
            self.assertRegex(at_the_pad[0],
                             r"^\+5V fill at pad J1\.1 on B\.Cu at \(106\.00, 88\.00\): 0\.7\d\d mm with 1 manual "
                             r"spoke\(s\) of the pad \(N-011c\) for 3 A, needs 1\.194 mm \(zone of the input, the copper "
                             r"that reaches the same pads was 1\.0\d\d mm on the input: narrower now; squeezed by track "
                             r"of GND at \(106\.00, 90\.10\)\)$")
            # named: the ground track - not the manual spoke, which is copper of the squeezed net itself
            ground = [str(item.uuid) for item in after.board.tracks if item.net == "GND"]
            self.assertEqual((entry["nets"], entry["uuids"], entry["squeezed"]), (["GND"], ground, ["+5V"]))
            self.assertEqual(entry["findings"], len(entry["items"]))
            self.assertTrue(all("(zone of the input" in text for text in entry["items"]), entry["items"])


class TheCopperAcrossTheWayOfTheInput(unittest.TestCase):
    """ACCEPTANCE_NOTES N-025d on fills WRITTEN BY HAND: a break of HR-PWR-01 (b) names the run's copper of other nets
    that lies ACROSS THE WAY the neck had on the input's fill - the corridor of the width that way had, between the
    same two sides - whatever its distance from the narrowest place of the result; and the net of the pour is the
    victim: it stands in `squeezed`, never in `nets`. Before, the gate looked round the narrowest place of the
    RESULT. Where a run parted a pour far from it (BUILDER-A on h743_fc: 3 to 7 mm from the pad, the widest way
    left is a sliver whose copper is the same on both boards) it found nothing there, named the squeezed net, and
    `pcbx route` took that net's own copper off round after round.

    The +5V pour of ANeckOfAnInputZoneSqueezedByOtherNets on the back, its fills written as rectangles that touch:
    two fields of 6 x 6 mm, each with one of the two vias 3 A pass, and a band of 2.4 mm between them."""

    Squeezed = ANeckOfAnInputZoneSqueezedByOtherNets
    LEFT, RIGHT, BAND = rect(110, 100, 116, 106), rect(120, 100, 126, 106), rect(116, 101.8, 120, 104.2)
    # a second way below the fields, 0.6 mm wide - and 0.3 mm where it leaves the left field, 3 mm from the via
    BYPASS = [rect(112.85, 106, 113.15, 106.6), rect(112.7, 106.6, 113.3, 108.4), rect(113.3, 107.8, 124.7, 108.4),
              rect(124.7, 106, 125.3, 108.4)]

    def judged(self, work: Path, fill_before, fill_after, vias, tracks, pour=None) -> Tuple[dict, Context]:
        squeezed = self.Squeezed
        pour = pour or squeezed.POUR
        before = hand_model(work, "before", [with_fill(pour, "B.Cu", *fill_before)], vias=squeezed.ENDS,
                            tracks=squeezed.FEED, currents=squeezed.AMPS)
        after = hand_model(work, "after", [with_fill(pour, "B.Cu", *fill_after)], vias=squeezed.ENDS + list(vias),
                           tracks=squeezed.FEED + list(tracks), currents=squeezed.AMPS)
        zone = next(item for item in after.board.copper_zones if item.name == "pour_5v")
        self.assertEqual(zone.fill("B.Cu").geom_type, "Polygon")         # the rectangles are one piece of fill
        return gate_module.judge(after, before), after

    def test_a_pour_parted_far_from_its_narrowest_place_names_the_copper_that_parted_it(self):
        # the input: the band, and the second way below. The run lays a ground track through the band 5 mm from the
        # left via: what is left between the vias is the second way, narrowest where it always was - 5 mm from the
        # track, with no copper of the run anywhere near
        parted = [self.LEFT, self.RIGHT, rect(116, 101.8, 117.7, 104.2), rect(118.3, 101.8, 120, 104.2)] + self.BYPASS
        with Work() as work:
            verdict, after = self.judged(work, [self.LEFT, self.RIGHT, self.BAND] + self.BYPASS, parted,
                                         vias=[("GND", (118.0, 99.0))],
                                         tracks=[("GND", "B.Cu", [(118.0, 99.0), (118.0, 105.0)], 0.2)])
            self.assertEqual(broken(verdict), ["HR-PWR-01"])
            entry = verdict["breaks"][0]
            self.assertEqual(entry["findings"], 1, entry["items"])
            found = re.match(r"^\+5V neck in the fill towards via \d on B\.Cu at \((\d+\.\d+), (\d+\.\d+)\): 0\.3\d\d mm for "
                             r"3 A, needs 1\.194 mm \(zone of the input, the widest way between the same pads was at "
                             r"least \d\.\d\d\d mm on the input: narrower now; squeezed by track of GND at "
                             r"\(118\.00, 102\.00\)\)$", entry["items"][0])
            self.assertTrue(found, entry["items"][0])
            # the narrowest place of the result is where the second way leaves the left field ...
            place = (float(found.group(1)), float(found.group(2)))
            self.assertLess(math.hypot(place[0] - 113.0, place[1] - 106.3), 0.5, place)
            # ... farther from the track than any search round that place went (the needed width and the clearance)
            needed = checks_current.required_width(after, "+5V", "B.Cu", 3.0)[0]
            self.assertGreater(118.0 - 0.1 - place[0], 3 * (needed + 0.2))
            track = [str(item.uuid) for item in after.board.tracks if item.net == "GND"]
            self.assertEqual((entry["nets"], entry["uuids"]), (["GND"], track))
            self.assertEqual(entry["squeezed"], ["+5V"])

    def test_copper_the_way_goes_round_and_copper_that_takes_nothing_of_the_fill_are_not_named(self):
        # the ground track of the class above ends in the band and leaves 0.5 mm of it. The run also lays a ground
        # via in the middle of the left field (the fill keeps its clearance: a hole of 1 x 1 mm, the way goes round
        # it) and one below the band, 0.65 mm from the narrowest place, that keeps its clearance from the fill
        # (it takes nothing of it; a search round the narrowest place named it)
        holed = [rect(110, 100, 113.7, 106), rect(114.7, 100, 116, 106), rect(113.7, 100, 114.7, 103.6),
                 rect(113.7, 104.6, 114.7, 106), self.RIGHT, rect(116, 101.8, 117.7, 104.2),
                 rect(117.7, 103.7, 118.3, 104.2), rect(118.3, 101.8, 120, 104.2)]
        squeezed = self.Squeezed
        with Work() as work:
            verdict, after = self.judged(work, [self.LEFT, self.RIGHT, self.BAND], holed,
                                         vias=squeezed.SQUEEZE["vias"] + [("GND", (114.2, 104.1)), ("GND", (118.0, 104.9))],
                                         tracks=squeezed.SQUEEZE["tracks"])
            self.assertEqual(broken(verdict), ["HR-PWR-01"])
            entry = verdict["breaks"][0]
            self.assertEqual(entry["findings"], 1, entry["items"])
            self.assertRegex(entry["items"][0],
                             r"^\+5V neck in the fill towards via \d on B\.Cu at \(118\.\d+, 103\.9\d\): 0\.[45]\d\d mm "
                             r"for 3 A, needs 1\.194 mm \(zone of the input, the widest way between the same pads was "
                             r"at least \d\.\d\d\d mm on the input: narrower now; squeezed by track of GND at "
                             r"\(118\.00, 101\.20\)\)$")
            track = [str(item.uuid) for item in after.board.tracks if item.net == "GND"]
            self.assertEqual((entry["nets"], entry["uuids"]), (["GND"], track))
            self.assertEqual(entry["squeezed"], ["+5V"])

    def test_where_the_way_is_closed_in_two_places_the_one_with_less_copper_is_named(self):
        # two ways of 2.4 mm from field to field on the input: the band, and a second one below. The run closes the
        # band with one ground track (0.5 mm of it are left) and the second way with a row of three ground vias.
        # Either place opened again gives the pour its way back: named is the one track, not the three vias as well
        below = [rect(111.8, 106, 114.2, 110), rect(121.8, 106, 124.2, 110)]
        whole = [self.LEFT, self.RIGHT, self.BAND, rect(111.8, 110, 124.2, 112.4)] + below
        closed = [self.LEFT, self.RIGHT, rect(116, 101.8, 117.7, 104.2), rect(117.7, 103.7, 118.3, 104.2),
                  rect(118.3, 101.8, 120, 104.2), rect(111.8, 110, 117.5, 112.4), rect(118.5, 110, 124.2, 112.4)] + below
        pour = zone_text("+5V", "B.Cu", rect(110, 100, 126, 112.4), "pour_5v")
        squeezed = self.Squeezed
        row = [("GND", (118.0, 110.4)), ("GND", (118.0, 111.2)), ("GND", (118.0, 112.0))]
        with Work() as work:
            verdict, after = self.judged(work, whole, closed, pour=pour, vias=squeezed.SQUEEZE["vias"] + row,
                                         tracks=squeezed.SQUEEZE["tracks"])
            self.assertEqual(broken(verdict), ["HR-PWR-01"])
            entry = verdict["breaks"][0]
            self.assertEqual(entry["findings"], 1, entry["items"])
            self.assertRegex(entry["items"][0],
                             r"^\+5V neck in the fill towards via \d on B\.Cu at \(118\.\d+, 103\.9\d\): 0\.[45]\d\d mm "
                             r"for 3 A, needs 1\.194 mm \(zone of the input, the widest way between the same pads was "
                             r"at least \d\.\d\d\d mm on the input: narrower now; squeezed by track of GND at "
                             r"\(118\.00, 101\.20\)\)$")
            track = [str(item.uuid) for item in after.board.tracks if item.net == "GND"]
            self.assertEqual((entry["nets"], entry["uuids"]), (["GND"], track))

    def test_of_a_part_of_the_fill_that_went_as_a_whole_the_fence_is_named(self):
        # a band of 6 mm between the fields. The run lays two ground tracks through it, 4.2 mm apart, and KiCad's
        # fill drops the island between them; a ground via of the run stands where the island was, at the lower
        # edge of the band: with the island back, the way passes above it (1.6 mm of the 2.4 mm are free there).
        # The way was closed by the two tracks, not by the via - both tracks have to go, the via may stay.
        right, band = rect(122, 100, 128, 106), rect(116, 101.8, 122, 104.2)
        pour = zone_text("+5V", "B.Cu", [(110, 100), (128, 100), (128, 108.4), (110, 108.4)], "pour_5v")
        fenced = [self.LEFT, right, rect(116, 101.8, 116.6, 104.2), rect(121.4, 101.8, 122, 104.2)] + self.BYPASS
        with Work() as work:
            verdict, after = self.judged(work, [self.LEFT, right, band] + self.BYPASS, fenced, pour=pour,
                                         vias=[("GND", (116.9, 99.0)), ("GND", (121.1, 99.0)), ("GND", (119.0, 103.9))],
                                         tracks=[("GND", "B.Cu", [(116.9, 99.0), (116.9, 105.0)], 0.2),
                                                 ("GND", "B.Cu", [(121.1, 99.0), (121.1, 105.0)], 0.2)])
            self.assertEqual(broken(verdict), ["HR-PWR-01"])
            entry = verdict["breaks"][0]
            self.assertEqual(entry["findings"], 1, entry["items"])
            self.assertRegex(entry["items"][0],
                             r"narrower now; squeezed by track of GND at \((116\.90|121\.10), 102\.00\), track of GND at "
                             r"\((116\.90|121\.10), 102\.00\)\)$")
            tracks = sorted(str(item.uuid) for item in after.board.tracks if item.net == "GND")
            self.assertEqual((entry["nets"], sorted(entry["uuids"])), (["GND"], tracks))
            self.assertEqual(entry["squeezed"], ["+5V"])

    def test_a_via_that_leaves_less_than_the_way_had_on_either_side_is_across_the_way_too(self):
        # the same fence and island, the via now in the MIDDLE of the band: with the island back, 0.7 mm are free
        # above its antipad and 0.7 mm below - no way of the 1.194 mm the current needs. All three have to go.
        right, band = rect(122, 100, 128, 106), rect(116, 101.8, 122, 104.2)
        pour = zone_text("+5V", "B.Cu", [(110, 100), (128, 100), (128, 108.4), (110, 108.4)], "pour_5v")
        fenced = [self.LEFT, right, rect(116, 101.8, 116.6, 104.2), rect(121.4, 101.8, 122, 104.2)] + self.BYPASS
        with Work() as work:
            verdict, after = self.judged(work, [self.LEFT, right, band] + self.BYPASS, fenced, pour=pour,
                                         vias=[("GND", (116.9, 99.0)), ("GND", (121.1, 99.0)), ("GND", (119.0, 103.0))],
                                         tracks=[("GND", "B.Cu", [(116.9, 99.0), (116.9, 105.0)], 0.2),
                                                 ("GND", "B.Cu", [(121.1, 99.0), (121.1, 105.0)], 0.2)])
            entry = verdict["breaks"][0]
            self.assertIn("via of GND at (119.00, 103.00)", entry["items"][0])
            named = sorted([str(item.uuid) for item in after.board.tracks if item.net == "GND"]
                           + [str(item.uuid) for item in after.board.vias if (item.x, item.y) == (119.0, 103.0)])
            self.assertEqual((entry["nets"], sorted(entry["uuids"])), (["GND"], named))


class EachNeckAtItsOwnPlace(unittest.TestCase):
    """ACCEPTANCE_NOTES N-025b (D-174) on fills WRITTEN BY HAND: HR-PWR-01 (b) asks "narrower than it was" of each
    neck at its own place - the same pads, vias and track ends measured on the fill of the input, as HR-SI-08 (5)
    does (checks_current.neck_on, ruler 0.001 mm, tolerance 0.01 mm). Before, ONE number per net decided - the
    smallest neck of the net on the input as a share of its width: (1) a neck the run squeezed from wide to too
    narrow passed as inherited while any other neck of the net was narrower as a share (a thermal relief at a pad is
    enough), and (2) where the fill of the input joined nothing yet, every narrow neck of the result was inherited.
    One defect, one rule: a neck of a supply region that HR-SI-08 (5) names is not named a second time; one that is
    narrower than it was and NOT by a via (a track beside the fill) is left to this rule - no neck goes unnamed.
    (On KiCad's fill: WithKiCad.test_n_025b_...)"""

    Squeezed = ANeckOfAnInputZoneSqueezedByOtherNets
    # the fill reaches the through-hole pad J1.1 (106, 88) by ONE spoke of 0.3 mm: a narrow thermal relief
    SPOKE = [(110, 100.6), (105.85, 100.6), (105.85, 88.0), (106.15, 88.0), (106.15, 100.3), (110, 100.3)]

    def test_a_thermal_relief_elsewhere_is_no_licence_for_a_neck_squeezed_from_wide_to_too_narrow(self):
        squeezed = self.Squeezed
        outline = squeezed.WIDE + self.SPOKE
        pour = zone_text("+5V", "B.Cu", outline, "pour_5v")
        with Work() as work:
            before = hand_model(work, "before", [with_fill(pour, "B.Cu", outline)], vias=squeezed.ENDS,
                                tracks=squeezed.FEED, currents=squeezed.AMPS)
            after = hand_model(work, "after", [with_fill(pour, "B.Cu", squeezed.NOTCHED + self.SPOKE)],
                               vias=squeezed.ENDS + squeezed.SQUEEZE["vias"],
                               tracks=squeezed.FEED + squeezed.SQUEEZE["tracks"], currents=squeezed.AMPS)
            needed = checks_current.required_width(after, "+5V", "B.Cu", 3.0)[0]
            # the input: the spoke at J1.1 is the smallest neck of the net as a share of its width - 0.3 mm of 1.19 mm
            graph = checks_current.copper_graph(before, "+5V")
            smallest = min(neck["ratio"] for neck in checks_current.zone_necks(before, graph))
            self.assertAlmostEqual(smallest, 0.3 / needed, delta=0.02)
            verdict = gate_module.judge(after, before)
            # the result: the neck between the two fields is 0.5 mm of 2.4 mm - a LARGER share than the spoke, so the
            # one number per net called it "no narrower than the net was"
            self.assertGreater(0.5 / needed, smallest + 0.1)
            self.assertEqual(broken(verdict), ["HR-PWR-01"])
            entry = verdict["breaks"][0]
            self.assertEqual(entry["findings"], 1, entry["items"])
            self.assertRegex(entry["items"][0],
                             r"^\+5V neck in the fill towards .* on B\.Cu at \(\d+\.\d+, \d+\.\d+\): 0\.[45]\d\d mm for "
                             r"3 A, needs 1\.194 mm \(zone of the input, the widest way between the same pads was at least \d+\.\d\d\d mm on the input: narrower "
                             r"now; squeezed by track of GND at \(118\.00, 101\.20\)\)$")
            laid = [str(item.uuid) for item in after.board.tracks if item.net == "GND"]
            self.assertEqual((entry["nets"], entry["uuids"]), (["GND"], laid))
            # the spoke itself is as narrow as it was at ITS place: inherited, with its width on the input
            inherited = [item["detail"] for item in verdict["inherited"] if item["rule"] == "HR-PWR-01"]
            at_the_pad = [text for text in inherited if "pad J1.1" in text]
            self.assertTrue(at_the_pad, inherited)
            for text in at_the_pad:
                self.assertRegex(text, r": 0\.[23]\d\d mm for 3 A, needs 1\.194 mm; (the copper that reaches the same "
                                       r"pads|the widest way between the same pads) was 0\.[23]\d\d mm on the input: "
                                       r"zone of the input$")

    def test_a_fill_that_joined_nothing_on_the_input_is_no_licence(self):
        # the input: the pour hangs on ONE via - it joins nothing, so it has no neck at all. The run ties U1.3 to it
        # by a second via and lays a ground track into the way between the two: 0.1 mm are left where 1 A needs
        # 0.176 mm. (1 A: one via of 0.3 mm drill carries it - nothing else of the result breaks the rule.)
        squeezed = self.Squeezed
        with Work() as work:
            before = hand_model(work, "before", [with_fill(squeezed.POUR, "B.Cu", squeezed.WIDE)],
                                vias=squeezed.ENDS[:1], tracks=squeezed.FEED[:1], currents=self.AMP)
            after = hand_model(work, "after", [with_fill(squeezed.POUR, "B.Cu", self.LEFT)],
                               vias=squeezed.ENDS + self.TRACK["vias"], tracks=squeezed.FEED + self.TRACK["tracks"],
                               currents=self.AMP)
            graph = checks_current.copper_graph(before, "+5V")
            self.assertEqual(checks_current.zone_necks(before, graph), [])           # no neck on the input
            verdict = gate_module.judge(after, before)
            self.assertEqual(broken(verdict), ["HR-PWR-01"])
            entry = verdict["breaks"][0]
            self.assertEqual(entry["findings"], 1, entry["items"])
            self.assertRegex(entry["items"][0],
                             r"^\+5V neck in the fill towards .* on B\.Cu at \(\d+\.\d+, \d+\.\d+\): 0\.[01]\d\d mm for "
                             r"1 A, needs 0\.176 mm \(zone of the input, the widest way between the same pads was at least \d+\.\d\d\d mm on the input: narrower "
                             r"now; squeezed by track of GND at \(118\.00, 101\.40\)\)$")
            laid = [str(item.uuid) for item in after.board.tracks if item.net == "GND"]
            self.assertEqual((entry["nets"], entry["uuids"]), (["GND"], laid))

    def test_the_copper_that_is_named_lies_at_the_neck_however_wide_the_current_asks(self):
        # 35 A ask for a width no board has (84 mm here): every neck of such a net is below its width, and
        # "within the needed width" of it lies the whole board. The way between the vias was 2.4 mm wide: what
        # squeezed it lies across the way of that width (N-025d) - the ground track, not the ground via 4.9 mm
        # away. (Measured on foc_g431, +BATT 35 A needs 154.7 mm: a finding named 718 tracks and vias.)
        squeezed = self.Squeezed
        amps = {"+5V": {"amps": 35.0}}
        with Work() as work:
            before = hand_model(work, "before", [with_fill(squeezed.POUR, "B.Cu", squeezed.WIDE)], vias=squeezed.ENDS,
                                tracks=squeezed.FEED, currents=amps)
            after = hand_model(work, "after", [with_fill(squeezed.POUR, "B.Cu", squeezed.NOTCHED)],
                               vias=squeezed.ENDS + squeezed.SQUEEZE["vias"],
                               tracks=squeezed.FEED + squeezed.SQUEEZE["tracks"], currents=amps)
            self.assertGreater(checks_current.required_width(after, "+5V", "B.Cu", 35.0)[0], 60.0)
            verdict = gate_module.judge(after, before)
            self.assertEqual(broken(verdict), ["HR-PWR-01"])
            entry = verdict["breaks"][0]
            # no part of the fill is 84 mm wide, so the one neck is met from either side: towards each of the vias
            self.assertEqual(entry["findings"], 2, entry["items"])
            for text in entry["items"]:
                # the place is the narrowest place - found with the ruler's width: E10's own search of the width, 7
                # halvings of 84 mm, ends at 0 here and cannot tell it
                self.assertRegex(text, r"^\+5V neck in the fill towards via \d on B\.Cu at \(118\.\d+, 103\.9\d\): "
                                       r"0\.[45]\d\d mm for 35 A, needs \d\d\.\d\d\d mm \(zone of the input, the widest "
                                       r"way between the same pads was 2\.[34]\d\d mm on the input: narrower now; "
                                       r"squeezed by track of GND at \(118\.00, 101\.20\)\)$")
            track = [str(item.uuid) for item in after.board.tracks if item.net == "GND"]
            self.assertEqual((entry["nets"], entry["uuids"]), (["GND"], track))
            # the copper that reaches the two vias is as it was (rings of at most 0.6 mm round them): inherited
            inherited = [item["detail"] for item in verdict["inherited"] if item["rule"] == "HR-PWR-01"]
            self.assertTrue(inherited and all(text.endswith("mm on the input: zone of the input")
                                              for text in inherited), inherited)
            self.assertTrue(all("; the copper that reaches the same pads was " in text for text in inherited), inherited)

    # ------------------------------------------------------------------ a supply region: HR-SI-08 (5) and this rule
    def region(self, work: Path, neck_before, neck_after, laid: dict, without=None):
        """The +5V zone as a REGION on In3 (an inner layer, no plane): input and result with fills written by hand;
        `without`: the fill KiCad makes of the result without the run's copper of other nets (the second fill)."""
        squeezed = self.Squeezed
        zone = zone_text("+5V", "In3.Cu", neck_before, "rail_5v")
        before = hand_model(work, "before", [with_fill(zone, "In3.Cu", neck_before)], vias=squeezed.ENDS,
                            tracks=squeezed.FEED, currents=squeezed.AMPS)
        after = hand_model(work, "after", [with_fill(zone, "In3.Cu", neck_after)],
                           vias=squeezed.ENDS + list(laid.get("vias", ())),
                           tracks=squeezed.FEED + list(laid.get("tracks", ())), currents=squeezed.AMPS)
        rail = next(item for item in after.board.copper_zones if item.name == "rail_5v")
        asked = []

        def without_vias(uuids):
            asked.append(list(uuids))
            return {(str(rail.uuid), "In3.Cu"): Polygon(without)}

        verdict = gate_module.judge(after, before, without_vias=without_vias if without is not None else None)
        return verdict, after, asked

    def test_a_neck_of_a_region_that_hr_si_08_names_is_not_named_twice(self):
        # a ground via in the neck of the region: HR-SI-08 (5) fills again without it and names the via; this rule is
        # silent about the same neck and says whom it left it to
        squeezed = self.Squeezed
        with Work() as work:
            verdict, after, asked = self.region(work, squeezed.WIDE, squeezed.NOTCHED,
                                                {"vias": [("GND", (118.0, 102.6))]}, without=squeezed.WIDE)
        self.assertEqual(broken(verdict), ["HR-SI-08"])
        fresh = [str(item.uuid) for item in after.board.vias if item.net == "GND"]
        self.assertEqual(asked, [fresh])
        named = [text for entry in verdict["breaks"] for text in entry["items"] if "neck in the fill" in text]
        self.assertEqual(len(named), 1, named)
        self.assertIn("bounded by via of GND at (118.00, 102.60)", named[0])
        self.assertEqual(status(verdict)["HR-PWR-01"], "pass")
        self.assertIn("1 neck(s) of supply regions judged by HR-SI-08 (5) alone (N-025b)", detail(verdict, "HR-PWR-01"))
        self.assertEqual([item for item in verdict["inherited"] if item["rule"] == "HR-PWR-01"], [])

    def test_a_neck_of_a_region_squeezed_by_a_track_beside_it_is_left_to_this_rule(self):
        # the designer's neck is 1.1 mm where 3 A need 1.049 mm. The run lays a ground TRACK on In3 beside the neck,
        # outside the fill of the input: the fill keeps its clearance and the neck is 0.95 mm. HR-SI-08 (4) is about
        # tracks IN a fill, (5) about vias, (6) about more than 0.1 mm2 (0.045 mm2 are gone): none names it.
        squeezed = self.Squeezed
        drawn = WithKiCad.dumbbell(1.1)
        pushed = ([(110, 100), (116, 100), (116, 102.45), (117.85, 102.45), (117.85, 102.6), (118.15, 102.6),
                   (118.15, 102.45), (120, 102.45)] + drawn[4:])
        beside = {"tracks": [("GND", "In3.Cu", [(117.9, 102.15), (118.1, 102.15)], 0.2)]}
        with Work() as work:
            verdict, after, asked = self.region(work, drawn, pushed, beside)
            self.assertEqual(asked, [])                                  # no via of another net: no second fill
            self.assertEqual(broken(verdict), ["HR-PWR-01"])
            necks = verdict["region_necks"]
            self.assertEqual((necks["below_width"], necks["not_by_vias_of_this_run"], necks["broken"]), (1, 1, 0))
            entry = verdict["breaks"][0]
            self.assertEqual(entry["findings"], 1, entry["items"])
            self.assertRegex(entry["items"][0],
                             r"^\+5V neck in the fill towards .* on In3\.Cu at \(\d+\.\d+, \d+\.\d+\): 0\.9[45]\d mm for "
                             r"3 A, needs 1\.049 mm \(zone of the input, the widest way between the same pads was at least \d+\.\d\d\d mm on the input: narrower "
                             r"now; squeezed by track of GND at \(118\.00, 102\.15\)\)$")
            laid = [str(item.uuid) for item in after.board.tracks if item.net == "GND"]
            self.assertEqual((entry["nets"], entry["uuids"]), (["GND"], laid))

    # ------------------------------------------------------------------ no fill at that place on the input
    AMP = {"+5V": {"amps": 1.0}}                     # one via of 0.3 mm drill carries 1 A: only the neck can break
    LEFT = [(110, 100), (116, 100), (116, 101.8), (117.7, 101.8), (117.7, 104.1), (118.3, 104.1), (118.3, 101.8),
            (120, 101.8), (120, 100), (126, 100), (126, 106), (120, 106), (120, 104.2), (116, 104.2), (116, 106),
            (110, 106)]                              # 0.1 mm left of the neck where 1 A needs 0.176 mm
    TRACK = {"vias": [("GND", (118.0, 99.0))], "tracks": [("GND", "B.Cu", [(118.0, 99.0), (118.0, 103.8)], 0.2)]}

    def first_fill(self, work: Path, laid: dict, without):
        """A +5V pour on the BACK that has NO fill on the input (nothing ties it yet). The run lays its two vias and
        their tracks: on the result it is the only way from C1.1 to U1.3, with 0.1 mm left of its neck. `without`:
        the fill KiCad makes of the result without the run's copper of other nets; None: no KiCad to ask."""
        squeezed = self.Squeezed
        before = hand_model(work, "before", [squeezed.POUR], currents=self.AMP)
        after = hand_model(work, "after", [with_fill(squeezed.POUR, "B.Cu", self.LEFT)],
                           vias=squeezed.ENDS + list(laid.get("vias", ())),
                           tracks=squeezed.FEED + list(laid.get("tracks", ())), currents=self.AMP)
        pour = next(item for item in after.board.copper_zones if item.name == "pour_5v")
        asked = []

        def without_vias(uuids):
            asked.append(list(uuids))
            return {(str(pour.uuid), "B.Cu"): Polygon(without)}

        verdict = gate_module.judge(after, before, without_vias=without_vias if without is not None else None)
        return verdict, after, asked

    def test_without_fill_on_the_input_the_neck_is_compared_with_the_result_filled_without_the_runs_copper(self):
        squeezed = self.Squeezed
        with Work() as work:
            # (1) wide when KiCad fills the result without the run's ground track: the track squeezed it
            verdict, after, asked = self.first_fill(work, self.TRACK, without=squeezed.WIDE)
            track = [str(item.uuid) for item in after.board.tracks if item.net == "GND"]
            self.assertEqual(asked, [track])             # the copper of other nets at the outline: the track - the
            self.assertEqual(verdict["refills_without_vias"], 1)                     # via lies 0.7 mm outside it
            self.assertEqual(broken(verdict), ["HR-PWR-01"])
            entry = verdict["breaks"][0]
            self.assertEqual(entry["findings"], 1, entry["items"])
            self.assertRegex(entry["items"][0],
                             r"needs 0\.176 mm \(zone of the input, the widest way between the same pads was at least "
                             r"\d+\.\d\d\d mm when KiCad fills the result without the run's copper of other nets at the "
                             r"zone \(no fill there on the input, N-023o\): narrower now; squeezed by track of GND at "
                             r"\(118\.00, 101\.40\)\)$")
            self.assertEqual((entry["nets"], entry["uuids"]), (["GND"], track))
        with Work() as work:
            # (2) as narrow without it: the designer's own outline
            verdict, _after, asked = self.first_fill(work, self.TRACK, without=self.LEFT)
            self.assertEqual(len(asked), 1)
            self.assertTrue(verdict["ok"], verdict["breaks"])
            inherited = [item["detail"] for item in verdict["inherited"] if item["rule"] == "HR-PWR-01"]
            self.assertTrue(any(text.endswith("mm when KiCad fills the result without the run's copper of other nets "
                                              "at the zone (no fill there on the input, N-023o): zone of the input")
                                and "; the widest way between the same pads was " in text
                                for text in inherited), inherited)
        with Work() as work:
            # (3) nobody to fill it again: the rule is NOT JUDGED and the result does not pass
            verdict, _after, _asked = self.first_fill(work, self.TRACK, without=None)
            self.assertFalse(verdict["ok"])
            self.assertEqual([entry["rule"] for entry in verdict["not_judged"]], ["HR-PWR-01"])
            self.assertIn("N-025b", verdict["not_judged"][0]["detail"])
            self.assertEqual(verdict["breaks"], [])

    def test_without_copper_of_other_nets_at_the_zone_nothing_is_filled_again(self):
        # the same narrow fill and a ground via 2 mm outside the outline: nothing of the run can have squeezed the
        # zone - no second fill is asked for, the neck is the designer's own
        with Work() as work:
            verdict, _after, asked = self.first_fill(work, {"vias": [("GND", (111.5, 108.3))]}, without=self.LEFT)
        self.assertEqual(asked, [])
        self.assertTrue(verdict["ok"], verdict["breaks"])
        inherited = [item["detail"] for item in verdict["inherited"] if item["rule"] == "HR-PWR-01"]
        self.assertTrue(any(text.endswith("; no fill at this place on the input, and no copper of other nets of this "
                                          "run on or beside the outline of the zone: zone of the input")
                            for text in inherited), inherited)


class APadOfAPartTheRunPlaced(unittest.TestCase):
    """ACCEPTANCE_NOTES N-025e (D-196), on BUILDER-C's finding of 2026-12-02 on esc_rev1.place. HR-PWR-01 (b) compares
    each neck with the copper at the same place on the fill of the input - but a pad of a part the run MOVED stood
    elsewhere on the input, and the fill there is the bare pour: every thermal relief of a placed pad was 'narrower
    now', with no copper to name, and no result of a place row with copper could pass (nor could the designer's own
    placement). Where the run moved parts the reference is KiCad's fill of the PLACED board without the run's copper
    - the board the placement left: (b) names what the run's COPPER squeezed, as on a route row. Where the run has no
    copper of other nets at the zone, nothing of it can have squeezed the pour and no fill is asked for.

    A +5V pour on the FRONT, x 108.5 ... 113.9, y 102 ... 106.5, bare on the input but for the via at (110, 104.25)
    on which J1.1 hangs through a track on the back.
    The run moves C1 from (114, 100) to (114, 104.25): its pad C1.1 (+5V; 112.5 ... 113.5, 103.6 ... 104.9) now stands
    in the pour, and the fill of the result joins it by ONE spoke of 0.25 mm where 3 A need more."""

    AMPS = {"+5V": {"amps": 3.0}}
    ENDS = [("+5V", (110.0, 104.25))]
    FEED = [("+5V", "B.Cu", [(106.0, 88.0), (110.0, 104.25)], 1.0)]      # J1.1 hangs on the via: the pour carries 3 A
    POUR = zone_text("+5V", "F.Cu", rect(108.5, 102.0, 113.9, 106.5), "pour_5v_front")
    BARE = rect(108.5, 102.0, 113.9, 106.5)
    # the relief of the placed pad: a gap of 0.4 mm round it, open to the edge of the pour; one spoke from the left
    ONE_SPOKE = [(108.5, 102.0), (113.9, 102.0), (113.9, 103.2), (112.1, 103.2), (112.1, 104.125), (112.6, 104.125),
                 (112.6, 104.375), (112.1, 104.375), (112.1, 105.3), (113.9, 105.3), (113.9, 106.5), (108.5, 106.5)]
    # ... and with the spoke from above that the pad has when no ground track runs down to it
    TWO_SPOKES = [(108.5, 102.0), (113.9, 102.0), (113.9, 103.2), (113.125, 103.2), (113.125, 103.7), (112.875, 103.7),
                  (112.875, 103.2), (112.1, 103.2), (112.1, 104.125), (112.6, 104.125), (112.6, 104.375),
                  (112.1, 104.375), (112.1, 105.3), (113.9, 105.3), (113.9, 106.5), (108.5, 106.5)]
    # the fill of the result with a ground track of 0.2 mm from above to (113, 103.3): no copper where the spoke was
    TRACK_TOOK_IT = [(108.5, 102.0), (112.7, 102.0), (112.7, 103.2), (112.1, 103.2), (112.1, 104.125), (112.6, 104.125),
                     (112.6, 104.375), (112.1, 104.375), (112.1, 105.3), (113.9, 105.3), (113.9, 106.5), (108.5, 106.5)]
    ELSEWHERE = {"vias": [("GND", (110.0, 109.5))]}
    DOWN_TO_THE_PAD = {"vias": [("GND", (113.0, 101.0))], "tracks": [("GND", "F.Cu", [(113.0, 101.0), (113.0, 103.3)], 0.2)]}

    @staticmethod
    def model(work: Path, name: str, fill, laid: dict, move: bool) -> Context:
        board = Board.load(G4)
        board.strip_routing()
        for net, position in APadOfAPartTheRunPlaced.ENDS + list(laid.get("vias", ())):
            board.add_via(net, position, 0.6, 0.3)
        for net, layer, points, width in APadOfAPartTheRunPlaced.FEED + list(laid.get("tracks", ())):
            for start, end in zip(points, points[1:]):
                board.add_track(net, layer, start, end, width)
        text = board.dumps()
        cut = text.rindex("\t(embedded_fonts no)")
        path = work / f"{name}.kicad_pcb"
        path.write_text(text[:cut] + with_fill(APadOfAPartTheRunPlaced.POUR, "F.Cu", fill) + text[cut:], encoding="utf-8")
        board = Board.load(path)
        if move:
            board.move_footprint("C1", x=114.0, y=104.25)        # in the model: the file follows only when KiCad saves it
        numbers = {"unconnected_by_net": {}, "unconnected": 0, "errors_by_type": {}, "errors": 0,
                   "capped": {"unconnected": False, "types": []}}
        return Context(path, board=board, classes=CLASSES, currents={"nets": APadOfAPartTheRunPlaced.AMPS},
                       planes=["In1.Cu"], drc=numbers)

    def judged(self, work: Path, fill_after, laid: dict, without=None, moved: bool = True):
        """The verdict; `without`: the fill KiCad makes of the placed board without the run's copper (None: no KiCad
        to ask). `moved` False: C1 stands in the pour on the input already (a route row)."""
        before = self.model(work, "before", self.BARE if moved else fill_after, {}, move=not moved)
        after = self.model(work, "after", fill_after, laid, move=True)
        pour = next(item for item in after.board.copper_zones if item.name == "pour_5v_front")
        asked = []

        def without_vias(uuids):
            asked.append(list(uuids))
            return {(str(pour.uuid), "F.Cu"): Polygon(without)}

        verdict = gate_module.judge(after, before, without_vias=without_vias if without is not None else None)
        return verdict, after, asked

    def test_the_relief_of_a_pad_the_run_placed_is_no_neck_the_run_made_narrower(self):
        with Work() as work:
            verdict, after, asked = self.judged(work, self.ONE_SPOKE, self.ELSEWHERE, without=self.ONE_SPOKE)
            needed = checks_current.required_width(after, "+5V", "F.Cu", 3.0)[0]
        self.assertGreater(needed, 0.5)                                  # one spoke of 0.25 mm is below it, two are too
        self.assertEqual(verdict["changes"]["moved_parts"], ["C1"])
        self.assertEqual((status(verdict)["HR-PWR-01"], verdict["not_judged"]), ("pass", []))
        self.assertNotIn("HR-PWR-01", broken(verdict))
        self.assertEqual(asked, [])                                      # no copper of other nets at the zone: no second fill
        inherited = [entry["detail"] for entry in verdict["inherited"] if entry["rule"] == "HR-PWR-01"]
        mine = [text for text in inherited if "C1.1" in text]
        self.assertTrue(mine, inherited)
        self.assertTrue(all(text.endswith("; the pad came with a part this run placed (no such place on the input, N-025e), "
                                          "and no copper of other nets of this run lies on or beside the outline of "
                                          "the zone: zone of the input") for text in mine), mine)
        self.assertRegex(mine[0], r"^\+5V fill at pad C1\.1 on F\.Cu at \(113\.00, 104\.25\): 0\.250 mm for 3 A, needs ")

    def test_a_track_of_another_net_that_took_a_spoke_of_the_placed_pad_is_named(self):
        with Work() as work:
            verdict, after, asked = self.judged(work, self.TRACK_TOOK_IT, self.DOWN_TO_THE_PAD, without=self.TWO_SPOKES)
            track = [str(item.uuid) for item in after.board.tracks if item.net == "GND"]
        self.assertEqual(len(asked), 1)                                  # the ground track lies in the outline: one fill
        laid = sorted(str(item.uuid) for item in list(after.board.tracks) + list(after.board.vias)
                      if item.net == "GND")
        self.assertEqual(sorted(asked[0]), laid)                         # ... of the board without ALL the run laid
        self.assertEqual(verdict["refills_without_vias"], 1)
        self.assertEqual(broken(verdict), ["HR-PWR-01"])
        entry = verdict["breaks"][0]
        ring = [text for text in entry["items"] if text.startswith("+5V fill at pad C1.1 on F.Cu")]
        self.assertEqual(len(ring), 1, entry["items"])
        self.assertRegex(ring[0],
                         r": 0\.250 mm for 3 A, needs \d\.\d\d\d mm \(zone of the input, the copper that reaches the same "
                         r"pads was 0\.500 mm when KiCad fills the placed board without the run's copper \(the pad came with a "
                         r"part this run placed: no such place on the input, N-025e\): narrower now; "
                         r"squeezed by track of GND at \(113\.00, 102\.15\)")
        self.assertEqual(entry["squeezed"], ["+5V"])
        self.assertEqual(entry["nets"], ["GND"])
        self.assertTrue(set(track) <= set(entry["uuids"]), entry["uuids"])

    def test_a_track_beside_the_placed_pad_that_took_nothing_is_not_blamed(self):
        # the same ground track, but KiCad's fill without it joins the pad by the same one spoke: nothing was squeezed
        with Work() as work:
            verdict, _after, asked = self.judged(work, self.TRACK_TOOK_IT, self.DOWN_TO_THE_PAD, without=self.TRACK_TOOK_IT)
        self.assertEqual(len(asked), 1)
        self.assertEqual((status(verdict)["HR-PWR-01"], verdict["not_judged"]), ("pass", []))
        inherited = [entry["detail"] for entry in verdict["inherited"] if entry["rule"] == "HR-PWR-01" and "C1.1" in entry["detail"]]
        self.assertEqual(len(inherited), 2, inherited)                   # the copper that reaches the pad, and the way to it
        self.assertTrue(any("the copper that reaches the same pads was 0.250 mm when KiCad fills the placed board without the "
                            "run's copper (the pad came with a part this run placed: no such place on the input, "
                            "N-025e)" in text for text in inherited), inherited)
        self.assertTrue(all("(the pad came with a part this run placed: no such place on the input, N-025e): zone of the input"
                            in text for text in inherited), inherited)

    def test_nobody_to_fill_it_again_is_not_judged(self):
        with Work() as work:
            verdict, _after, _asked = self.judged(work, self.TRACK_TOOK_IT, self.DOWN_TO_THE_PAD, without=None)
        self.assertFalse(verdict["ok"])
        self.assertEqual([entry["rule"] for entry in verdict["not_judged"]], ["HR-PWR-01"])

    def test_a_pad_that_stood_there_on_the_input_keeps_the_comparison_with_the_input(self):
        """The route row: the part is where the input has it. A relief as narrow on the input is inherited without
        any second fill; a spoke the run's track took is found against the INPUT's fill."""
        with Work() as work:
            verdict, _after, asked = self.judged(work, self.ONE_SPOKE, self.ELSEWHERE, without=self.ONE_SPOKE, moved=False)
            self.assertEqual((verdict["changes"]["moved_parts"], asked), ([], []))
            self.assertEqual((status(verdict)["HR-PWR-01"], verdict["not_judged"]), ("pass", []))
            inherited = [entry["detail"] for entry in verdict["inherited"] if entry["rule"] == "HR-PWR-01" and "C1.1" in entry["detail"]]
            self.assertEqual(len(inherited), 2, inherited)
            self.assertTrue(any("the copper that reaches the same pads was 0.250 mm on the input: zone of the input" in text
                                for text in inherited), inherited)
            self.assertTrue(all(text.endswith("0.250 mm on the input: zone of the input") for text in inherited), inherited)
        with Work() as work:
            before = self.model(work, "before", self.TWO_SPOKES, {}, move=True)
            after = self.model(work, "after", self.TRACK_TOOK_IT, self.DOWN_TO_THE_PAD, move=True)
            verdict = gate_module.judge(after, before)                   # no second fill is needed, none is there to ask
            self.assertEqual(broken(verdict), ["HR-PWR-01"])
            self.assertIn("the copper that reaches the same pads was 0.500 mm on the input: narrower now; squeezed by "
                          "track of GND at (113.00, 102.15)", " ".join(verdict["breaks"][0]["items"]))


class TheLandOfAZonesOwnVia(unittest.TestCase):
    """ACCEPTANCE_NOTES N-023q, condition (a), on fills WRITTEN BY HAND: a piece that is nothing but the land of the
    zone's own via (it holds the via, it lies wholly inside the land) is no piece of the zone when none of it was
    fill of the zone before - and it IS one when the zone had that copper: then the zone's own fill was split.
    (On KiCad's fill: WithKiCad.test_n_023q_...) A +5V region of 20 x 12 mm on In3, a +5V via of 0.6 mm at
    (125.5, 102.5), a hole of 2 x 2 mm round it in the fill, and a piece of 0.4 x 0.4 mm under the via."""

    RAIL = zone_text("+5V", "In3.Cu", rect(110, 96, 130, 108), "rail_5v", priority=1)
    VIA = [("+5V", (125.5, 102.5))]
    ROUND_THE_HOLE = [rect(110, 96, 124.5, 108), rect(126.5, 96, 130, 108), rect(124.5, 96, 126.5, 101.5),
                      rect(124.5, 103.5, 126.5, 108)]
    LAND = rect(125.3, 102.3, 125.7, 102.7)

    def test_copper_the_zone_gained_under_its_own_via_is_no_piece(self):
        holed = with_fill(self.RAIL, "In3.Cu", *self.ROUND_THE_HOLE)
        with_land = with_fill(self.RAIL, "In3.Cu", *self.ROUND_THE_HOLE, self.LAND)
        with Work() as work:
            before = hand_model(work, "before", [holed])
            after = hand_model(work, "after", [with_land], vias=self.VIA)
            verdict = gate_module.judge(after, before)
        self.assertTrue(verdict["ok"], verdict["breaks"])
        entry = next(item for item in verdict["regions_changed"] if item["region"] == "+5V @ In3.Cu")
        self.assertEqual((entry["pieces"], entry["lands_alone"]), ([1, 1], [0, 1]))
        self.assertEqual(verdict["zone_cuts"]["lands_alone"],
                         {"region +5V @ In3.Cu": {"pieces": 1, "mm2": 0.16, "of_them_copper_the_zone_had": 0}})
        self.assertIn("1 land(s) of a zone's own vias or pads in the hole of another zone are no piece of it (N-023q)",
                      detail(verdict, "HR-SI-08"))

    def test_copper_the_zone_had_stays_a_piece(self):
        # the input's fill covers the place: the same result means a ring was cut round the zone's own via and the
        # piece under it is the zone's own copper, split off
        whole = with_fill(self.RAIL, "In3.Cu", rect(110, 96, 130, 108))
        with_land = with_fill(self.RAIL, "In3.Cu", *self.ROUND_THE_HOLE, self.LAND)
        with Work() as work:
            before = hand_model(work, "before", [whole])
            after = hand_model(work, "after", [with_land], vias=self.VIA)
            verdict = gate_module.judge(after, before)
        self.assertEqual(broken(verdict), ["HR-SI-08"])
        self.assertIn("region +5V @ In3.Cu: pieces 1 -> 2", verdict["breaks"][0]["items"])
        entry = next(item for item in verdict["regions_changed"] if item["region"] == "+5V @ In3.Cu")
        self.assertEqual((entry["pieces"], entry["lands_alone_that_were_fill_before"]), ([1, 2], 1))
        self.assertEqual(verdict["zone_cuts"]["lands_alone"]["region +5V @ In3.Cu"]["of_them_copper_the_zone_had"], 1)


class ABarOfReliefSpokes(unittest.TestCase):
    """ACCEPTANCE_NOTES N-023s in the gate, on fills WRITTEN BY HAND: a piece that is nothing but relief spokes between
    two lands of the zone's own net (it touches them, lies wholly inside them grown by the relief gap and the
    clearance - 0.5 + 0.2 mm here -, and each of them has copper of the main piece at it) is no piece and no island of
    HR-SI-08 point (1); it is reported. A +5V region of 20 x 12 mm on In3, two +5V vias of 0.6 mm 1.2 mm apart in one
    hole of the fill, a spoke from the plane to each, and a bar of 0.3 mm between the two.
    (On KiCad's own fill of video_4layer: test_checks_current.TheBarsOfVideo4Layer; the function: SpokesAlone.)"""

    RAIL = zone_text("+5V", "In3.Cu", rect(110, 96, 130, 108), "rail_5v", priority=1)
    VIAS = [("+5V", (118.0, 102.0)), ("+5V", (119.2, 102.0))]
    ROUND_THE_HOLE = [rect(110, 96, 117.0, 108), rect(120.2, 96, 130, 108), rect(117.0, 96, 120.2, 101.0),
                      rect(117.0, 103.0, 120.2, 108)]
    SPOKE_A, SPOKE_B = rect(117.85, 100.9, 118.15, 101.8), rect(119.05, 100.9, 119.35, 101.8)
    BAR = rect(118.0, 101.85, 119.2, 102.15)
    NAME = "region +5V @ In3.Cu"

    def fills(self, *rings):
        return [with_fill(self.RAIL, "In3.Cu", *self.ROUND_THE_HOLE, *rings)]

    def test_a_bar_between_two_lands_that_keep_their_own_spokes_is_no_piece(self):
        with Work() as work:
            before = hand_model(work, "before", self.fills(self.SPOKE_A, self.SPOKE_B))
            after = hand_model(work, "after", self.fills(self.SPOKE_A, self.SPOKE_B, self.BAR), vias=self.VIAS)
            verdict = gate_module.judge(after, before)
        self.assertTrue(verdict["ok"], verdict["breaks"])
        entry = next(item for item in verdict["regions_changed"] if item["region"] == "+5V @ In3.Cu")
        self.assertEqual((entry["pieces"], entry["spokes_alone"], entry["blocking"]), ([1, 1], [0, 1], False))
        self.assertEqual(verdict["zone_cuts"]["spokes_alone"],
                         {self.NAME: {"pieces": 1, "mm2": 0.36,
                                      "at": [{"mm2": 0.36, "at": [118.6, 102.0],
                                              "between": ["via 118.000,102.000", "via 119.200,102.000"]}]}})
        self.assertIn("1 bar(s) of relief spokes between pads of a zone's own net are no piece of it (N-023s)",
                      detail(verdict, "HR-SI-08"))

    def test_the_same_bar_on_both_sides_moves_nothing(self):
        # a route row: the parts stand on the input already - the bar is there before and after, and is counted on neither
        with Work() as work:
            before = hand_model(work, "before", self.fills(self.SPOKE_A, self.SPOKE_B, self.BAR), vias=self.VIAS)
            after = hand_model(work, "after", self.fills(self.SPOKE_A, self.SPOKE_B, self.BAR), vias=self.VIAS)
            verdict = gate_module.judge(after, before)
        self.assertTrue(verdict["ok"], verdict["breaks"])
        self.assertNotIn("+5V @ In3.Cu", {item["region"] for item in verdict["regions_changed"]})
        self.assertEqual(verdict["zone_cuts"]["spokes_alone"][self.NAME]["pieces"], 1)

    def test_a_bar_whose_lands_have_no_spoke_of_their_own_stays_a_piece(self):
        # the two vias hang on the bar alone - the plane does not reach them: the rail is in two pieces
        with Work() as work:
            before = hand_model(work, "before", self.fills())
            after = hand_model(work, "after", self.fills(self.BAR), vias=self.VIAS)
            verdict = gate_module.judge(after, before)
        self.assertEqual(broken(verdict), ["HR-SI-08"])
        self.assertIn(f"{self.NAME}: pieces 1 -> 2", verdict["breaks"][0]["items"])
        self.assertEqual(verdict["zone_cuts"]["spokes_alone"], {})

    def test_one_land_without_a_spoke_of_its_own_is_enough_for_a_piece(self):
        with Work() as work:
            before = hand_model(work, "before", self.fills(self.SPOKE_A))
            after = hand_model(work, "after", self.fills(self.SPOKE_A, self.BAR), vias=self.VIAS)
            verdict = gate_module.judge(after, before)
        self.assertEqual(broken(verdict), ["HR-SI-08"])
        self.assertIn(f"{self.NAME}: pieces 1 -> 2", verdict["breaks"][0]["items"])

    def test_a_piece_that_reaches_beyond_the_reliefs_of_its_lands_stays_a_piece(self):
        # the hole is wider and the piece reaches 1.8 mm to the left of the first via's centre: 0.8 mm beyond its land
        # grown by gap + clearance (0.3 + 0.7 mm) - more than relief spokes, although both lands keep their own
        wide = [rect(110, 96, 115.5, 108), rect(120.2, 96, 130, 108), rect(115.5, 96, 120.2, 101.0),
                rect(115.5, 103.0, 120.2, 108), self.SPOKE_A, self.SPOKE_B]
        long_piece = rect(116.2, 101.85, 119.2, 102.15)
        with Work() as work:
            before = hand_model(work, "before", [with_fill(self.RAIL, "In3.Cu", *wide)])
            after = hand_model(work, "after", [with_fill(self.RAIL, "In3.Cu", *wide, long_piece)], vias=self.VIAS)
            verdict = gate_module.judge(after, before)
        self.assertEqual(broken(verdict), ["HR-SI-08"])
        self.assertIn(f"{self.NAME}: pieces 1 -> 2", verdict["breaks"][0]["items"])
        self.assertEqual(verdict["zone_cuts"]["spokes_alone"], {})


class NeckRuler(unittest.TestCase):
    """The ruler of the neck comparison of HR-SI-08 (the coordinator's observation of 2026-12-01 14:43): "not
    narrower than in the input, to 0.01 mm" (N-023b) cannot be decided with E10's own search - 7 halvings of the
    width asked, 0.018 mm on 2.326 mm. The gate measures every width it compares to 0.001 mm."""

    SIDE, REST = box(0.0, 0.0, 1.0, 4.0), box(9.0, 0.0, 10.0, 4.0)

    @staticmethod
    def dumbbell(neck: float):
        return unary_union([box(0.0, 0.0, 3.0, 4.0), box(3.0, 2.0 - neck / 2.0, 7.0, 2.0 + neck / 2.0),
                            box(7.0, 0.0, 10.0, 4.0)])

    def width(self, neck: float, ruler=None) -> float:
        fill = self.dumbbell(neck)
        probe = {"kind": "neck in the fill towards a pad", "_side": self.SIDE, "_rest": self.REST, "_below": 2.326,
                 "_piece": fill}
        return checks_current.neck_on(probe, fill, ruler=ruler)

    def test_the_ruler_is_ten_times_finer_than_the_tolerance(self):
        self.assertLessEqual(10 * gate_module.NECK_RULER_MM, gate_module.NECK_TOLERANCE_MM + 1e-12)
        self.assertEqual(checks_current.steps_for(2.326, 0.001), 12)      # 2.326 / 2 ** 12 = 0.0006 mm
        self.assertEqual(checks_current.steps_for(1.049, 0.001), 11)
        self.assertEqual(checks_current.steps_for(0.05, 0.001), 7)        # never fewer halvings than E10 makes

    def test_e10s_seven_halvings_cannot_decide_a_hundredth_of_a_millimetre(self):
        # one step of E10's search is 2.326 / 128 = 0.0182 mm: a narrowing of 0.010 mm inside a step is not seen,
        # one of 0.002 mm across a step reads as 0.018 mm
        self.assertEqual(self.width(1.015), self.width(1.005))
        self.assertAlmostEqual(self.width(1.000) - self.width(0.998), 2.326 / 128, delta=1e-6)
        # the gate's ruler: each width to 0.001 mm
        for neck in (1.015, 1.005, 1.000, 0.998):
            self.assertAlmostEqual(self.width(neck, ruler=gate_module.NECK_RULER_MM), neck, delta=0.001)
        # E10's own value is untouched by the finer ruler of the gate (check.json and the scores do not move)
        self.assertEqual(self.width(1.000), checks_current.widest_way(self.dumbbell(1.000), self.SIDE, self.REST, 2.326))
        # a neck as wide as asked is measured as "the width asked", by both
        self.assertEqual((self.width(2.4), self.width(2.4, ruler=0.001)), (2.326, 2.326))


class WhatABreakNames(unittest.TestCase):
    """A break names everything it refuses (BUILDER-A's request of 2026-12-01 10:45): the text shows six findings,
    the data has them all, with the nets and the copper of this run they blame."""

    def test_every_finding_with_its_net_and_its_copper(self):
        spots = [(110.0 + 2.0 * number, 104.0) for number in range(8)]
        small = [via("/NRST", spot, 0.3, 0.15) for spot in spots]
        before, after = state(), state(*small)
        verdict = gate_module.judge(after, before)
        entry = next(entry for entry in verdict["breaks"] if entry["rule"] == "HR-MFG-01")
        self.assertEqual((entry["findings"], len(entry["items"]), entry["items_capped"]), (8, 8, False))
        self.assertIn("; 2 more", entry["detail"])                       # the text for people stays short
        self.assertTrue(all("/NRST at (" in text and "0.3 / 0.15 mm" in text for text in entry["items"]))
        self.assertEqual(entry["nets"], ["/NRST"])
        laid = sorted(str(item.uuid) for item in after.board.vias)
        self.assertEqual(entry["uuids"], laid)
        self.assertEqual(entry["parts"], [])
        # a rule that judges parts names the parts
        json.dumps(verdict["breaks"])                                    # plain data: it goes into check.json

    def test_a_new_open_net_is_named_as_a_net(self):
        before = state(opens={"/NRST": 0})
        after = state(track("/LED_RED", [(120.0, 104.0), (124.0, 104.0)]), opens={"/NRST": 1})
        entry = next(entry for entry in gate_module.judge(after, before)["breaks"] if entry["rule"] == "HR-OUT-02")
        self.assertEqual((entry["nets"], entry["items"]), (["/NRST"], ["/NRST 0 -> 1"]))


# ============================================================================================ new copper
class NewCopper(unittest.TestCase):
    def test_a_03_mm_via_is_rejected(self):
        before = state()
        verdict = gate_module.judge(state(via("/NRST", (150.0, 107.0), 0.3, 0.15)), before)
        self.assertFalse(verdict["ok"])
        self.assertEqual(broken(verdict), ["HR-MFG-01"])
        self.assertIn("0.3 / 0.15 mm", detail(verdict, "HR-MFG-01"))
        # 0.40 / 0.20 mm is the limit and passes; a drill of 0.15 mm under a 0.4 mm land does not
        self.assertEqual(status(gate_module.judge(state(via("/NRST", (150.0, 107.0))), before))["HR-MFG-01"], "pass")
        self.assertEqual(broken(gate_module.judge(state(via("/NRST", (150.0, 107.0), 0.4, 0.15)), before)),
                         ["HR-MFG-01"])
        # "unless the manufacturing profile in use says otherwise"
        small = {"via_diameter_mm": 0.3, "via_drill_mm": 0.15}
        allowed = gate_module.judge(state(via("/NRST", (150.0, 107.0), 0.3, 0.15)), before, profile=small)
        self.assertEqual(status(allowed)["HR-MFG-01"], "pass")
        with self.assertRaises(CheckerError):
            gate_module.judge(state(), before, profile="no_such_profile")

    def test_a_small_via_of_the_input_is_not_the_runs(self):
        old = via("/NRST", (150.0, 107.0), 0.3, 0.15)
        verdict = gate_module.judge(state(old, via("/BOOT0", (145.0, 112.0))), state(old))
        self.assertTrue(verdict["ok"], verdict["breaks"])
        self.assertEqual(status(verdict)["HR-MFG-01"], "pass")
        self.assertIn("1 new via", detail(verdict, "HR-MFG-01"))

    def test_a_3_mm_neck_is_rejected(self):
        before = state()
        # (the tracks of these tests lie in free space: an end on a pad would also ask for its teardrop flag)
        neck = gate_module.judge(state(track("/LED_GREEN", [(131.0, 113.0), (134.0, 113.0)], 0.10)), before)
        self.assertEqual(broken(neck), ["HR-MFG-02"])
        self.assertIn("3.00 mm of 0.1 mm track in one run", detail(neck, "HR-MFG-02"))
        # an escape of 1.5 mm at 0.10 mm is what the rule allows
        escape = gate_module.judge(state(track("/LED_GREEN", [(131.0, 113.0), (132.5, 113.0)], 0.10)), before)
        self.assertEqual(status(escape)["HR-MFG-02"], "pass")
        # nothing is laid narrower than the minimum, however short
        hair = gate_module.judge(state(track("/LED_GREEN", [(131.0, 113.0), (131.5, 113.0)], 0.08)), before)
        self.assertEqual(broken(hair), ["HR-MFG-02"])
        self.assertIn("the minimum is 0.1 mm", detail(hair, "HR-MFG-02"))

    def test_a_narrow_run_of_the_input_is_inherited_and_one_the_run_made_longer_is_not(self):
        old = track("/LED_GREEN", [(131.0, 113.0), (136.0, 113.0)], 0.10)              # 5 mm, already there
        elsewhere = track("/NRST", [(146.0, 113.0), (148.0, 113.0)])
        verdict = gate_module.judge(state(old, elsewhere), state(old))
        self.assertTrue(verdict["ok"], verdict["breaks"])
        self.assertTrue(any(entry["rule"] == "HR-MFG-02" and "track of the input" in entry["detail"]
                            for entry in verdict["inherited"]))
        short = track("/LED_GREEN", [(131.0, 113.0), (132.5, 113.0)], 0.10)            # 1.5 mm: fine as it is
        longer = gate_module.judge(state(short, track("/LED_GREEN", [(132.5, 113.0), (133.5, 113.0)], 0.10)),
                                   state(short))
        self.assertEqual(broken(longer), ["HR-MFG-02"])
        self.assertIn("1.00 mm of it new", detail(longer, "HR-MFG-02"))

    def test_a_via_in_a_pad_is_rejected(self):
        before = state()
        in_pad = via("+3V3", (125.0, 100.0))                                           # the centre of C2.1
        verdict = gate_module.judge(state(in_pad), before)
        self.assertEqual(broken(verdict), ["HR-MFG-03"])
        self.assertIn("in pad C2.1", detail(verdict, "HR-MFG-03"))
        # beside the pad it is no via in a pad
        self.assertEqual(status(gate_module.judge(state(via("+3V3", (125.0, 102.0))), before))["HR-MFG-03"], "pass")
        # "unless the profile allows it"
        capped_vias = gate_module.judge(state(in_pad), before, profile={"via_in_pad": True})
        self.assertEqual(status(capped_vias)["HR-MFG-03"], "pass")
        # one that the input had is inherited
        inherited = gate_module.judge(state(in_pad, via("/BOOT0", (145.0, 112.0))), state(in_pad))
        self.assertTrue(inherited["ok"], inherited["breaks"])
        self.assertTrue(any(entry["rule"] == "HR-MFG-03" for entry in inherited["inherited"]))

    def test_a_fast_net_on_a_layer_without_a_plane_beside_it_is_rejected(self):
        # planes In1 and In2: In3 has In2 beside it, In4 has In3 and B - no plane, like In4 of the H743
        fast = dict(CLASSES, nets=dict(CLASSES["nets"], **{"/LED_GREEN": {"class": "high_speed"}}))
        planes = ("In1.Cu", "In2.Cu")
        before = state(classes=fast, planes=planes)
        on_in4 = state(track("/LED_GREEN", [(121.0, 110.0), (127.0, 110.0)], layer="In4.Cu"), classes=fast, planes=planes)
        verdict = gate_module.judge(on_in4, before)
        self.assertIn("HR-SI-01", broken(verdict))
        self.assertIn("/LED_GREEN 6.00 mm on In4.Cu", detail(verdict, "HR-SI-01"))
        on_in3 = state(track("/LED_GREEN", [(121.0, 110.0), (127.0, 110.0)], layer="In3.Cu"), classes=fast, planes=planes)
        self.assertEqual(status(gate_module.judge(on_in3, before))["HR-SI-01"], "pass")
        # a slow net may lie there
        slow = state(track("/LED_RED", [(121.0, 116.0), (127.0, 116.0)], layer="In4.Cu"), classes=fast, planes=planes)
        self.assertEqual(status(gate_module.judge(slow, before))["HR-SI-01"], "pass")

    def test_n_023g_a_plane_layer_that_is_no_plane_in_the_result_is_no_reference_any_more(self):
        # The plane set of the judge inputs is In1: F.Cu has it beside it and a fast net may lie there - as long as
        # In1 is a plane in the RESULT. Where the run leaves ground over less than 80 % of the fillable outline
        # (measured on KiCad's fill: given here, the fixture with the fill is in WithKiCad), F.Cu has no reference.
        fast = dict(CLASSES, nets=dict(CLASSES["nets"], **{"/LED_GREEN": {"class": "high_speed"}}))
        before = state(classes=fast)
        after = state(track("/LED_GREEN", [(121.0, 104.0), (127.0, 104.0)]), classes=fast)
        unfilled = gate_module.judge(after, before)                      # a model without a fill measures nothing
        self.assertEqual(status(unfilled)["HR-SI-01"], "pass")
        self.assertEqual((unfilled["ground_planes"]["measured"], unfilled["ground_planes"]["lost"]), (None, []))

        def judged(share_now: float, share_before: float = 0.913) -> dict:
            def coverage(context):
                share = share_now if context.board is result.board else share_before
                return {layer: {"ground_share_of_allowed": share if layer == "In1.Cu" else 0.0,
                                "ground_share_of_outline": share if layer == "In1.Cu" else 0.0,
                                "signal_track_share": 0.0, "ground_mm2": 0.0, "plane": False}
                        for layer in context.layers}
            result = state(track("/LED_GREEN", [(121.0, 104.0), (127.0, 104.0)]), classes=fast)
            with mock.patch.object(gate_module, "_has_fill", return_value=True), \
                    mock.patch.object(Context, "coverage", autospec=True, side_effect=coverage):
                return gate_module.judge(result, state(classes=fast))

        cut = judged(0.443)
        self.assertIn("HR-SI-01", broken(cut))
        said = detail(cut, "HR-SI-01")
        self.assertIn("/LED_GREEN 6.00 mm on F.Cu (the plane beside it is no ground plane in the result)", said)
        self.assertIn("NO GROUND PLANE ANY MORE in the result (N-023g, 80 % asked): In1.Cu: ground over 44.3 % of the "
                      "fillable outline, 91.3 % in the input", said)
        planes = cut["ground_planes"]
        self.assertEqual((planes["plane_layers"], planes["kept"], planes["lost"]), (["In1.Cu"], [], ["In1.Cu"]))
        self.assertEqual(planes["measured"], {"In1.Cu": {"result": 0.443, "input": 0.913}})
        # nothing this run laid lies on In1: the break names the fast net and its track
        entry = next(entry for entry in cut["breaks"] if entry["rule"] == "HR-SI-01")
        self.assertEqual((entry["nets"], len(entry["uuids"])), (["/LED_GREEN"], 1))
        self.assertEqual(planes["takers"], {"In1.Cu": {"vias": 0, "tracks": 0, "zones": 0, "nets": []}})
        # 80 % is "a plane" (ACCEPTANCE section 6: "at least 80 %"); a hole more is not
        self.assertEqual(status(judged(0.80))["HR-SI-01"], "pass")
        self.assertEqual(judged(0.7999)["ground_planes"]["lost"], ["In1.Cu"])
        # the plane a little smaller than in the input, and still a plane: nothing is said
        smaller = judged(0.85)
        self.assertEqual((status(smaller)["HR-SI-01"], smaller["ground_planes"]["lost"]), ("pass", []))
        self.assertNotIn("NO GROUND PLANE", detail(smaller, "HR-SI-01"))

    def test_a_power_track_too_narrow_for_its_current_is_rejected(self):
        amps = {"+5V": {"amps": 2.0, "pads": {"C1.1": 0.0}}}
        before = state(currents=amps)
        path = [(106.0, 88.0), (122.3, 88.0), (122.3, 93.0)]                            # J1.1 -> U1.3
        thin = gate_module.judge(state(track("+5V", path, 0.3), currents=amps), before)
        self.assertEqual(broken(thin), ["HR-PWR-01"])
        self.assertIn("0.300 mm for 2 A", detail(thin, "HR-PWR-01"))
        wide = gate_module.judge(state(track("+5V", path, 1.0), currents=amps), before)
        self.assertEqual(status(wide)["HR-PWR-01"], "pass")
        # the stub to the capacitor that draws nothing may be as narrow as the project's own track (N-011)
        stub = gate_module.judge(state(track("+5V", path, 1.0), track("+5V", [(113.0, 88.0), (113.0, 100.0)], 0.2),
                                       currents=amps), before)
        self.assertEqual(status(stub)["HR-PWR-01"], "pass")
        # a narrow track of the input is not blamed on a run that adds a wide piece
        old = track("+5V", path, 0.3)
        added = gate_module.judge(state(old, track("+5V", [(113.0, 88.0), (113.0, 100.0)], 0.2), currents=amps),
                                  state(old, currents=amps))
        self.assertTrue(added["ok"], added["breaks"])

    def test_a_single_new_via_for_a_current_that_needs_two_is_rejected(self):
        amps = {"+5V": {"amps": 2.0, "pads": {"C1.1": 0.0}}}
        before = state(currents=amps)

        def through(*positions):
            return [track("+5V", [(106.0, 88.0), (110.0, 88.0)], 1.0),
                    track("+5V", [(110.0, 88.0), (118.0, 88.0)], 1.0, layer="B.Cu"),
                    track("+5V", [(118.0, 88.0), (122.3, 88.0), (122.3, 93.0)], 1.0),
                    via("+5V", (118.0, 88.0), 0.6, 0.3), via("+5V", (118.0, 89.0), 0.6, 0.3),
                    track("+5V", [(118.0, 88.0), (118.0, 89.0)], 1.0),
                    track("+5V", [(118.0, 88.0), (118.0, 89.0)], 1.0, layer="B.Cu")] + [
                        via("+5V", position, 0.6, 0.3) for position in positions]

        single = gate_module.judge(state(*through((110.0, 88.0)), currents=amps), before)
        self.assertEqual(broken(single), ["HR-PWR-01"])
        self.assertIn("1 via(s) of 0.3 mm drill for 2 A (the only way), 2 needed", detail(single, "HR-PWR-01"))
        # the input's own single via: a run that adds a second one beside it made it right, and one that only
        # touches the net elsewhere inherits it
        steps = through((110.0, 88.0))
        second = [track("+5V", [(110.0, 88.0), (110.0, 89.0)], 1.0),
                  track("+5V", [(110.0, 88.0), (110.0, 89.0)], 1.0, layer="B.Cu"), via("+5V", (110.0, 89.0), 0.6, 0.3)]
        repaired = gate_module.judge(state(*steps, *second, currents=amps), state(*steps, currents=amps))
        self.assertTrue(repaired["ok"], repaired["breaks"])
        self.assertEqual(status(repaired)["HR-PWR-01"], "pass")


# ============================================================================================ finding by finding
class WhatEachFindingBlames(unittest.TestCase):
    """K-024 (the ask of the area's proof, D-063): a break says FINDING BY FINDING what it blames - `rows`, in the order
    of `items` - where `nets` / `uuids` / `parts` say it for the break as a whole. HR-PWR-01 names which of its three
    kinds a finding is, and a via count carries its numbers: a reader need not parse the sentence. No sentence, no
    verdict and no other key of a break changes with it."""

    AMPS = {"+5V": {"amps": 2.0, "pads": {"C1.1": 0.0}}}
    PATH = [(106.0, 88.0), (122.3, 88.0), (122.3, 93.0)]                                # J1.1 -> U1.3

    def entry(self, verdict: dict, rule: str) -> dict:
        return next(entry for entry in verdict["breaks"] if entry["rule"] == rule)

    def test_every_row_is_one_finding_with_the_nets_and_the_copper_it_blames(self):
        after = state(via("/NRST", (150.0, 107.0), 0.3, 0.15), via("/BOOT0", (145.0, 112.0), 0.3, 0.15))
        entry = self.entry(gate_module.judge(after, state()), "HR-MFG-01")
        self.assertEqual((entry["findings"], len(entry["rows"])), (2, 2))
        self.assertEqual([row["text"] for row in entry["rows"]], entry["items"])         # the same findings, the same order
        laid = {item.net: str(item.uuid) for item in after.board.vias}
        self.assertEqual({row["nets"][0]: row["uuids"] for row in entry["rows"]}, {net: [item] for net, item in laid.items()})
        for row in entry["rows"]:
            self.assertEqual(tuple(row), gate_module.ROW_KEYS)                           # nothing beside the six keys
            self.assertEqual((row["kind"], row["parts"], row["squeezed"]), (None, [], []))   # one kind of finding: none named
            self.assertIn(f"{row['nets'][0]} at ", row["text"])
        # the break as a whole says what it said before
        self.assertEqual((entry["nets"], entry["uuids"]), (["/BOOT0", "/NRST"], sorted(laid.values())))
        json.dumps(entry)                                                                # plain data: it goes into check.json

    def test_a_track_too_narrow_for_its_current_is_a_row_of_kind_track(self):
        after = state(track("+5V", self.PATH, 0.3), currents=self.AMPS)
        entry = self.entry(gate_module.judge(after, state(currents=self.AMPS)), "HR-PWR-01")
        laid = {str(item.uuid) for item in after.board.tracks}
        self.assertEqual(len(entry["rows"]), entry["findings"])
        for row in entry["rows"]:
            self.assertEqual(tuple(row), gate_module.ROW_KEYS)                           # a track piece carries no numbers
            self.assertEqual((row["kind"], row["nets"], row["squeezed"]), ("track", ["+5V"], []))
            self.assertEqual(len(row["uuids"]), 1)
            self.assertIn(row["uuids"][0], laid)
            self.assertIn("0.300 mm for 2 A", row["text"])
        self.assertEqual(sorted(row["uuids"][0] for row in entry["rows"]), entry["uuids"])

    def test_a_via_count_is_a_row_of_kind_vias_with_its_numbers(self):
        steps = [track("+5V", [(106.0, 88.0), (110.0, 88.0)], 1.0),
                 track("+5V", [(110.0, 88.0), (118.0, 88.0)], 1.0, layer="B.Cu"),
                 track("+5V", [(118.0, 88.0), (122.3, 88.0), (122.3, 93.0)], 1.0),
                 via("+5V", (118.0, 88.0), 0.6, 0.3), via("+5V", (118.0, 89.0), 0.6, 0.3),
                 track("+5V", [(118.0, 88.0), (118.0, 89.0)], 1.0),
                 track("+5V", [(118.0, 88.0), (118.0, 89.0)], 1.0, layer="B.Cu"),
                 via("+5V", (110.0, 88.0), 0.6, 0.3)]                                    # ONE via where 2 A need two
        after = state(*steps, currents=self.AMPS)
        entry = self.entry(gate_module.judge(after, state(currents=self.AMPS)), "HR-PWR-01")
        self.assertEqual((entry["findings"], len(entry["rows"])), (1, 1))
        row = entry["rows"][0]
        self.assertEqual(row["text"], entry["items"][0])
        self.assertIn("1 via(s) of 0.3 mm drill for 2 A (the only way), 2 needed", row["text"])    # the sentence, as it was
        alone = [str(item.uuid) for item in after.board.vias if (item.x, item.y) == (110.0, 88.0)]
        self.assertEqual((row["kind"], row["nets"], row["uuids"], row["parts"], row["squeezed"]), ("vias", ["+5V"], alone, [], []))
        self.assertEqual({key: row[key] for key in row if key not in gate_module.ROW_KEYS},
                         {"at": [110.0, 88.0], "vias": 1, "drill": 0.3, "amps": 2.0, "needs": 2, "why": "the only way"})
        self.assertEqual(tuple(row)[:6], gate_module.ROW_KEYS)
        json.dumps(row)

    def test_a_squeezed_neck_is_a_row_of_kind_neck_that_blames_the_other_nets_copper(self):
        plant = ANeckOfAnInputZoneSqueezedByOtherNets()
        with Work() as work:
            verdict, after = plant.judged(work, plant.WIDE, plant.NOTCHED, plant.SQUEEZE)
            entry = self.entry(verdict, "HR-PWR-01")
            self.assertEqual(len(entry["rows"]), 1)
            row = entry["rows"][0]
            ground = [str(item.uuid) for item in after.board.tracks if item.net == "GND"]
            self.assertEqual((row["kind"], row["nets"], row["uuids"], row["squeezed"]), ("neck", ["GND"], ground, ["+5V"]))
            self.assertEqual((row["text"], tuple(row)), (entry["items"][0], gate_module.ROW_KEYS))
            self.assertEqual((entry["nets"], entry["uuids"], entry["squeezed"]), (row["nets"], row["uuids"], row["squeezed"]))

    def test_the_rows_are_cut_where_the_items_are_cut_and_a_plain_text_is_a_row_too(self):
        after = state(via("/NRST", (150.0, 107.0), 0.3, 0.15), via("/BOOT0", (145.0, 112.0), 0.3, 0.15))
        with mock.patch.object(gate_module, "ITEMS_MAX", 1):
            entry = self.entry(gate_module.judge(after, state()), "HR-MFG-01")
        self.assertEqual((entry["findings"], len(entry["items"]), len(entry["rows"]), entry["items_capped"]), (2, 1, 1, True))
        self.assertEqual(entry["rows"][0]["text"], entry["items"][0])
        self.assertEqual(len(entry["nets"]), 2)                                          # the break still names both
        # a finding that is a plain text (not made with _f) blames nothing and is a row all the same
        judged = gate_module._State.__new__(gate_module._State)
        judged.status, judged.breaks = {}, []
        judged.fail("HR-X", ["a plain sentence", gate_module._f("one with a net", net="GND", parts=["U1"])], "finding(s)")
        self.assertEqual(judged.breaks[0]["rows"], [
            {"text": "a plain sentence", "kind": None, "nets": [], "uuids": [], "parts": [], "squeezed": []},
            {"text": "one with a net", "kind": None, "nets": ["GND"], "uuids": [], "parts": ["U1"], "squeezed": []}])
        with self.assertRaises(ValueError):                                              # numbers never hide a key of the row
            gate_module._f("x", net="GND", numbers={"nets": 3})


# ============================================================================================ a via in a tab
TAB, TAB_AT, TAB_SIZE = "U1.2", (120.0, 93.0), (3.2, 4.0)
TAB_POUR = zone_text("+3V3", "F.Cu", rect(118.4, 90.0, 121.6, 96.0), "pour_3v3_at_the_tab")
TAB_WHOLE = rect(118.4, 90.0, 121.6, 96.0)                   # the pad lies in the fill entirely
TAB_HALF = rect(118.4, 93.0, 121.6, 96.0)                    # the fill ends at the pad's middle


def tab_model(work: Path, name: str, vias=(), size=TAB_SIZE, fill=TAB_WHOLE, pour=TAB_POUR) -> Context:
    """The G4 board without its routing, on fills WRITTEN BY HAND: U1.2 (+3V3 on F.Cu at 120.0 / 93.0; the board has
    it 1.0 x 1.6 mm) written as a pad of 3.2 x 4.0 mm - 118.4 .. 121.6 by 91.0 .. 95.0, 0.2 mm from U1.1 (GND) and
    U1.3 (+5V) - under a +3V3 zone on the front (`size` None: the pad as it is; `fill` None: no such zone). The
    board's own +3V3 plane lies on In2.Cu, under the pad: not the pad's layer."""
    zones = [with_fill(pour, "F.Cu", fill)] if fill else []
    return hand_model(work, name, zones, vias=list(vias), pads={TAB: size} if size else None)


class AViaInATab(unittest.TestCase):
    """ACCEPTANCE_NOTES N-029 (D-413, task K-515): the third value of the profile's `via_in_pad`. Under `tabs` a via
    the run laid may have its hole on an SMD pad when (1) it is of the pad's own net, (2) the pad's smaller side is at
    least 3.0 mm (`tab_min_side_mm`) and (3) the pad lies to at least 0.9 in zone fill of its own net on its layer.
    Every other new via with its hole on an SMD pad is a finding of HR-MFG-03 as before; `true` and `false` read as
    they did; any other word is an error of the profile. ONE measure for the gate and the engine:
    pcbx.checker.checks_misc.tab_pad."""

    TABS = {"via_in_pad": "tabs"}
    OWN = [("+3V3", TAB_AT)]                                 # the run's via: of the pad's net, at the pad's centre

    def judged(self, work: Path, name: str, vias, profile=TABS, **how) -> dict:
        before = tab_model(work, name + "_before", **how)
        after = tab_model(work, name + "_after", vias=vias, **how)
        return gate_module.judge(after, before, profile=profile)

    def test_a_via_of_the_pads_net_in_a_tab_passes_under_tabs_and_is_a_finding_under_false(self):
        with Work() as work:
            verdict = self.judged(work, "tabs", self.OWN)
            self.assertEqual(status(verdict)["HR-MFG-03"], "pass")
            self.assertTrue(verdict["ok"], verdict["breaks"])
            said = detail(verdict, "HR-MFG-03")
            self.assertIn("1 new via(s): 1 in a tab on its own pour", said)
            self.assertIn("via_in_pad tabs", said)
            self.assertIn("none other with its hole on an SMD pad", said)
            # the same two boards under the default profile: the via is in a pad, and that is a finding as it was
            refused = self.judged(work, "false", self.OWN, profile=None)
            self.assertEqual(broken(refused), ["HR-MFG-03"])
            self.assertIn("+3V3 at (120.00, 93.00) in pad U1.2", detail(refused, "HR-MFG-03"))
            self.assertIn("via_in_pad false", detail(refused, "HR-MFG-03"))
            self.assertEqual(broken(self.judged(work, "said_false", self.OWN, profile={"via_in_pad": False})),
                             ["HR-MFG-03"])
            # ... and `true` allows every via in a pad, as it did
            allowed = self.judged(work, "true", self.OWN, profile={"via_in_pad": True})
            self.assertEqual(status(allowed)["HR-MFG-03"], "pass")
            self.assertIn("allows vias in pads", detail(allowed, "HR-MFG-03"))

    def test_a_via_of_another_net_in_a_tab_is_a_finding_under_tabs(self):
        with Work() as work:
            verdict = self.judged(work, "other_net", [("GND", TAB_AT)])
        self.assertIn("HR-MFG-03", broken(verdict))
        said = detail(verdict, "HR-MFG-03")
        self.assertIn("1 new via(s) with the hole on an SMD pad that is no tab on its own pour", said)
        self.assertIn("GND at (120.00, 93.00) in pad U1.2 - the pad is of +3V3", said)

    def test_a_via_in_a_small_pad_that_lies_in_its_own_fill_is_a_finding_under_tabs(self):
        with Work() as work:
            verdict = self.judged(work, "small", self.OWN, size=None)        # U1.2 as the board has it: 1.0 x 1.6 mm
            self.assertEqual(broken(verdict), ["HR-MFG-03"])
            self.assertIn("+3V3 at (120.00, 93.00) in pad U1.2 - the pad's smaller side is 1 mm, a tab has 3 mm or "
                          "more", detail(verdict, "HR-MFG-03"))
            # `tab_min_side_mm` of the profile is the measure: a profile that says 1.0 mm makes this pad a tab, and
            # one that says 3.5 mm takes the pad of 3.2 x 4.0 mm out
            fine = dict(self.TABS, tab_min_side_mm=1.0)
            self.assertEqual(status(self.judged(work, "fine", self.OWN, profile=fine, size=None))["HR-MFG-03"], "pass")
            coarse = self.judged(work, "coarse", self.OWN, profile=dict(self.TABS, tab_min_side_mm=3.5))
            self.assertEqual(broken(coarse), ["HR-MFG-03"])
            self.assertIn("the pad's smaller side is 3.2 mm, a tab has 3.5 mm or more", detail(coarse, "HR-MFG-03"))

    def test_a_via_in_a_large_pad_outside_its_own_fill_is_a_finding_under_tabs(self):
        with Work() as work:
            # no zone of its net on its layer at all (the +3V3 plane on In2.Cu lies under the pad: another layer)
            bare = self.judged(work, "bare", self.OWN, fill=None)
            self.assertEqual(broken(bare), ["HR-MFG-03"])
            self.assertIn("in pad U1.2 - 0.00 of the pad lies in zone fill of its own net, a tab has 0.9 or more",
                          detail(bare, "HR-MFG-03"))
            # half of it in its fill
            half = self.judged(work, "half", self.OWN, fill=TAB_HALF)
            self.assertEqual(broken(half), ["HR-MFG-03"])
            self.assertIn("in pad U1.2 - 0.50 of the pad lies in zone fill of its own net", detail(half, "HR-MFG-03"))
            # the fill of ANOTHER net over it is not its own pour
            foreign = zone_text("+5V", "F.Cu", rect(118.4, 90.0, 121.6, 96.0), "pour_5v_over_the_tab")
            other = self.judged(work, "foreign", self.OWN, pour=foreign)
            self.assertIn("HR-MFG-03", broken(other))
            self.assertIn("in pad U1.2 - 0.00 of the pad lies in zone fill of its own net", detail(other, "HR-MFG-03"))

    def test_under_tabs_the_break_names_only_the_vias_that_stand_in_no_tab(self):
        in_c2 = ("+3V3", (125.0, 100.0))                                     # the centre of C2.1, 1.0 x 1.3 mm
        with Work() as work:
            before = tab_model(work, "two_before")
            after = tab_model(work, "two_after", vias=self.OWN + [in_c2])
            verdict = gate_module.judge(after, before, profile=self.TABS)
        self.assertEqual(broken(verdict), ["HR-MFG-03"])
        entry = verdict["breaks"][0]
        self.assertEqual(entry["findings"], 1)
        self.assertRegex(entry["items"][0], r"^\+3V3 at \(125\.00, 100\.00\) in pad C2\.1 - the pad's smaller side is "
                                            r"1 mm, a tab has 3 mm or more$")
        self.assertIn("1 more in a tab", entry["detail"])
        small = [str(item.uuid) for item in after.board.vias if (item.x, item.y) == in_c2[1]]
        self.assertEqual((len(small), entry["uuids"]), (1, small))           # what to take off: not the via in the tab

    def test_a_via_of_the_input_in_a_pad_is_inherited_under_tabs_as_it_was(self):
        in_c2, elsewhere = ("+3V3", (125.0, 100.0)), ("/BOOT0", (145.0, 112.0))
        with Work() as work:
            before = tab_model(work, "old_before", vias=[in_c2])
            after = tab_model(work, "old_after", vias=[in_c2, elsewhere])
            verdict = gate_module.judge(after, before, profile=self.TABS)
        self.assertTrue(verdict["ok"], verdict["breaks"])
        self.assertEqual(status(verdict)["HR-MFG-03"], "pass")
        self.assertEqual(detail(verdict, "HR-MFG-03"), "1 new via(s), none with its hole on an SMD pad")
        self.assertTrue(any(entry["rule"] == "HR-MFG-03" and "in pad C2.1: via of the input" in entry["detail"]
                            for entry in verdict["inherited"]), verdict["inherited"])

    def test_an_unknown_word_is_an_error_of_the_profile(self):
        before = state()
        in_pad = state(via("+3V3", (125.0, 100.0)))
        for word in ("maybe", "true", "false", "Tabs", "tab", "yes", 1, 0, ["tabs"]):
            with self.assertRaises(CheckerError, msg=repr(word)) as refused:
                gate_module.judge(in_pad, before, profile={"via_in_pad": word})
            self.assertIn("via_in_pad", str(refused.exception))
            # the word is read with the profile: a run that laid no via is refused the same way
            with self.assertRaises(CheckerError, msg=repr(word)):
                gate_module.judge(state(), before, profile={"via_in_pad": word})
            # ... and so is a profile.json that holds it
            document = {"schema": 1, "profile": "jlcpcb", "design_min": {"via_in_pad": word}}
            with self.assertRaises(CheckerError, msg=repr(word)):
                gate_module.profile_of(document)
        for size in (0, -1.0, "3", True):
            with self.assertRaises(CheckerError, msg=repr(size)):
                gate_module.profile_of(dict(self.TABS, tab_min_side_mm=size))
        # the three values, and how the profile is named with each
        self.assertEqual(gate_module.profile_of(self.TABS)[0], "jlcpcb + via_in_pad: tabs")
        self.assertEqual(gate_module.profile_of(self.TABS)[1]["via_in_pad"], "tabs")
        self.assertEqual(gate_module.profile_of({"via_in_pad": True})[0], "jlcpcb + via_in_pad: true")
        self.assertEqual(gate_module.profile_of({"via_in_pad": False})[0], "jlcpcb")
        self.assertEqual(gate_module.profile_of(dict(self.TABS, tab_min_side_mm=4))[1]["tab_min_side_mm"], 4)
        document = {"schema": 1, "profile": "jlcpcb", "design_min": {"via_in_pad": "tabs", "tab_min_side_mm": 3.5}}
        self.assertEqual(gate_module.profile_of(document)[1]["tab_min_side_mm"], 3.5)


class TabPad(unittest.TestCase):
    """pcbx.checker.checks_misc.tab_pad / tab_pads / via_in_pad_of (task K-515): the one measure of a tab the gate and
    the engine share. `tab_pad` is geometry alone - a pad and the fill of its own net by layer; the via's net and the
    word of the profile are the caller's. `tab_pads` reads the fill the board file holds and asks KiCad nothing."""

    def test_the_two_numbers_are_those_of_the_ruling(self):
        self.assertEqual((checks_misc.TAB_MIN_SIDE_MM, checks_misc.TAB_IN_FILL), (3.0, 0.9))
        self.assertEqual(checks_misc.tab_min_side_of(None), 3.0)
        self.assertEqual(checks_misc.tab_min_side_of({"via_in_pad": "tabs"}), 3.0)
        self.assertEqual(checks_misc.tab_min_side_of({"tab_min_side_mm": 4}), 4.0)
        for size in (0, -1.0, "3", True, float("nan"), float("inf")):
            with self.assertRaises(CheckerError, msg=repr(size)):
                checks_misc.tab_min_side_of({"tab_min_side_mm": size})

    def test_tab_pads_of_a_board_are_its_large_smd_pads_in_fill_of_their_own_net(self):
        with Work() as work:
            board = tab_model(work, "tab").board
            self.assertEqual([pad.name for pad in checks_misc.tab_pads(board)], ["U1.2"])
            self.assertIs(checks_misc.tab_pads(board)[0], board.pad("U1.2"))     # the pad itself: names can repeat
            # as large, without its pour - and in its pour, as small as the board has it
            self.assertEqual(checks_misc.tab_pads(tab_model(work, "bare", fill=None).board), [])
            small = tab_model(work, "small", size=None).board
            self.assertEqual(checks_misc.tab_pads(small), [])
            self.assertEqual([pad.name for pad in checks_misc.tab_pads(small, min_side_mm=1.0)], ["U1.2"])
            self.assertEqual(checks_misc.tab_pads(board, min_side_mm=3.5), [])
            # half of it in the fill: no tab at 0.9, a tab for a caller that asks for 0.5
            half = tab_model(work, "half", fill=TAB_HALF).board
            self.assertEqual(checks_misc.tab_pads(half), [])
            self.assertEqual([pad.name for pad in checks_misc.tab_pads(half, in_fill=0.5)], ["U1.2"])
            # a part that is not fitted has no tab
            board.fp("U1").dnp = True
            self.assertEqual(checks_misc.tab_pads(board), [])

    def test_a_via_that_stands_in_the_tab_takes_nothing_from_it(self):
        # the pad's copper against the fill, not against what holes leave of it: the twelfth via of a field is
        # judged on the same pad as the first
        field = [("+3V3", (119.2 + 0.8 * column, 91.8 + 0.8 * row)) for column in range(3) for row in range(4)]
        with Work() as work:
            empty, full = tab_model(work, "empty").board, tab_model(work, "full", vias=field).board
            self.assertEqual((len(empty.vias), len(full.vias)), (0, 12))
            for board in (empty, full):
                pad = board.pad("U1.2")
                fill = checks_misc.net_fill(board, "+3V3")
                self.assertEqual(sorted(fill), ["F.Cu"])
                self.assertTrue(checks_misc.tab_pad(pad, fill))
                self.assertAlmostEqual(checks_misc.pad_in_fill(pad, fill), 1.0, places=6)
            self.assertEqual([pad.name for pad in checks_misc.tab_pads(full)], ["U1.2"])

    def test_tab_pad_is_geometry_alone(self):
        with Work() as work:
            board = tab_model(work, "geometry", fill=None).board             # no zone on the front: the fill is given
            pad, small = board.pad("U1.2"), board.pad("C2.1")
            x0, y0, x1, y1 = pad.polygon().bounds
            self.assertEqual((round(x0, 3), round(y0, 3), round(x1, 3), round(y1, 3)), (118.4, 91.0, 121.6, 95.0))
            whole = {"F.Cu": box(x0 - 1.0, y0 - 1.0, x1 + 1.0, y1 + 1.0)}
            self.assertTrue(checks_misc.tab_pad(pad, whole))
            self.assertTrue(checks_misc.tab_pad(pad, whole, min_side_mm=3.2))
            self.assertFalse(checks_misc.tab_pad(pad, whole, min_side_mm=3.21))
            self.assertFalse(checks_misc.tab_pad(small, {"F.Cu": box(100.0, 80.0, 160.0, 120.0)}))    # 1.0 x 1.3 mm
            # without fill, with fill on another layer only, with an empty fill: no tab
            self.assertFalse(checks_misc.tab_pad(pad, {}))
            self.assertFalse(checks_misc.tab_pad(pad, None))
            self.assertFalse(checks_misc.tab_pad(pad, {"In2.Cu": whole["F.Cu"]}))
            self.assertFalse(checks_misc.tab_pad(pad, {"F.Cu": Polygon()}))
            self.assertFalse(checks_misc.tab_pad(pad, {"F.Cu": None}))
            # the share: a strip of the pad's whole width outside the fill
            self.assertAlmostEqual(checks_misc.pad_in_fill(pad, whole), 1.0, places=9)
            most = {"F.Cu": box(x0, y0, x1, y1 - 0.2)}                       # 0.2 mm of 4.0 outside
            less = {"F.Cu": box(x0, y0, x1, y1 - 0.8)}                       # 0.8 mm of 4.0 outside
            self.assertTrue(0.9 < checks_misc.pad_in_fill(pad, most) < 1.0)
            self.assertTrue(0.7 < checks_misc.pad_in_fill(pad, less) < 0.9)
            self.assertTrue(checks_misc.tab_pad(pad, most))
            self.assertFalse(checks_misc.tab_pad(pad, less))
            self.assertFalse(checks_misc.tab_pad(pad, most, in_fill=0.99))
            self.assertTrue(checks_misc.tab_pad(pad, less, in_fill=0.7))
            # a pad with a hole is no tab, and neither is a pad without a net
            through = board.pad("J1.1")
            self.assertFalse(through.smd)
            self.assertFalse(checks_misc.tab_pad(through, {layer: box(90.0, 70.0, 170.0, 130.0)
                                                           for layer in through.copper_layers}))
            pad.net = ""
            self.assertFalse(checks_misc.tab_pad(pad, whole))

    def test_the_word_of_a_profile(self):
        self.assertIs(checks_misc.via_in_pad_of(None), False)
        self.assertIs(checks_misc.via_in_pad_of({}), False)
        self.assertIs(checks_misc.via_in_pad_of({"profile": "jlcpcb"}), False)
        self.assertIs(checks_misc.via_in_pad_of({"via_in_pad": None}), False)
        self.assertIs(checks_misc.via_in_pad_of({"via_in_pad": False}), False)
        self.assertIs(checks_misc.via_in_pad_of({"via_in_pad": True}), True)
        self.assertEqual(checks_misc.via_in_pad_of({"via_in_pad": "tabs"}), "tabs")
        for word in ("maybe", "true", "false", "Tabs", "tab", "yes", "", 1, 0, 1.0, ["tabs"], {"tabs": True}):
            with self.assertRaises(CheckerError, msg=repr(word)) as refused:
                checks_misc.via_in_pad_of({"via_in_pad": word})
            self.assertIn("false, true or tabs", str(refused.exception))
        with self.assertRaises(CheckerError):
            checks_misc.via_in_pad_of("tabs")                                # a profile is a mapping, not its word


# ============================================================================================ the owner's board
class WithoutThePlanesOfTheJudge(unittest.TestCase):
    """ACCEPTANCE_NOTES N-028 (D-190, D-194): an engine's own call of the gate has no planes.json of the judge. It used
    to hand in nothing, and the gate then takes as ground plane layers what the RESULT measures: a run that took a
    plane below 80 % removed the rule that protects it (K-301 run 2, public_rp2040_minimal: HR-SI-01 'not
    applicable'), and a layer that meets the definition only without the designer's copper freed what the benchmark's
    judge forbids (video_4layer: HR-SI-06 under X3). An engine now hands in the layers its layer plan COMMITTED to -
    `planes={"plane_layers": [...], "frees": False}`: they carry (one that is a plane on the fill of the input has to
    be one on the result), one that was never a plane breaks nothing, and none of them frees a layer under a crystal.
    A call that hands in nothing is judged as before."""

    FAST = dict(CLASSES, nets=dict(CLASSES["nets"], **{"/LED_GREEN": {"class": "high_speed"}}))
    # R5 stands in for a crystal: its courtyard is x 150.25 ... 153.75, y 102.83 ... 104.9, on F.Cu
    WITH_A_CRYSTAL = dict(CLASSES, crystals=[{"ref": "R5", "nets": ["+3V3", "/NRST"]}])

    @staticmethod
    def context(*steps, classes=None, planes=None) -> Context:
        """A state of the G4 board as a caller without judge inputs hands it to the gate: classes as data and the
        planes it names (None: nothing)."""
        board = Board.load(G4)
        board.strip_routing()
        for step in steps:
            step(board)
        result = {"unconnected_by_net": {}, "unconnected": 0, "errors_by_type": {}, "errors": 0,
                  "capped": {"unconnected": False, "types": []}}
        return Context(G4, board=board, classes=classes or CLASSES, currents={"nets": {}}, drc=result, planes=planes)

    @classmethod
    def no_planes(cls, *steps, classes=None) -> Context:
        return cls.context(*steps, classes=classes)

    @classmethod
    def handed(cls, *steps, classes=None, committed=("In1.Cu",)) -> Context:
        """... as an engine hands it in since D-194: the layers its layer plan committed to."""
        return cls.context(*steps, classes=classes, planes={"plane_layers": list(committed), "frees": False})

    @staticmethod
    def judged(after: Context, before: Context, share_after: float, share_before: float = 0.913) -> dict:
        """The verdict with In1.Cu measured as given on the two boards (the fixtures with KiCad's fill are in
        WithKiCad): ground over `share` of the outline, no signal track on the layer."""
        def coverage(context):
            share = share_after if context.board is after.board else share_before
            return {layer: {"ground_share_of_allowed": share if layer == "In1.Cu" else 0.0,
                            "ground_share_of_outline": share if layer == "In1.Cu" else 0.0,
                            "signal_track_share": 0.0, "ground_mm2": 0.0, "plane": layer == "In1.Cu" and share >= 0.8}
                    for layer in context.layers}
        with mock.patch.object(gate_module, "_has_fill", return_value=True), \
                mock.patch.object(Context, "coverage", autospec=True, side_effect=coverage):
            return gate_module.judge(after, before)

    def test_a_call_that_hands_in_nothing_is_judged_as_before(self):
        """D-194 (1): no fallback - the planes are what the judged board itself measures, and the verdict says so.
        (This is the call that lets a lost plane through: an engine has to hand in its list.)"""
        fast_track = track("/LED_GREEN", [(121.0, 104.0), (127.0, 104.0)])
        after = self.no_planes(fast_track, classes=self.FAST)
        cut = self.judged(after, self.no_planes(classes=self.FAST), 0.443)
        self.assertEqual(status(cut)["HR-SI-01"], "not_applicable")          # the plane the run took is no plane of the call
        self.assertEqual((cut["ground_planes"]["plane_layers"], cut["ground_planes"]["source"]),
                         ([], gate_module.PLANES_OF_THE_BOARD))
        self.assertTrue(after.planes_free)
        # the result measures a plane: it is one, and under a crystal it frees the layers below it
        under_it = track("/LED_RED", [(150.0, 104.0), (154.0, 104.0)], layer="B.Cu")
        freed = self.judged(self.no_planes(under_it, classes=self.WITH_A_CRYSTAL), self.no_planes(classes=self.WITH_A_CRYSTAL), 0.9)
        self.assertEqual((freed["ground_planes"]["plane_layers"], status(freed)["HR-SI-06"]), (["In1.Cu"], "pass"))
        # a call with the judge's own set is not touched either
        named = state(under_it, classes=self.WITH_A_CRYSTAL, planes=("In1.Cu",))
        verdict = gate_module.judge(named, state(classes=self.WITH_A_CRYSTAL, planes=("In1.Cu",)))
        self.assertEqual((status(verdict)["HR-SI-06"], verdict["ground_planes"]["source"], named.planes_free),
                         ("pass", "the judge inputs", True))

    def test_the_layers_an_engine_committed_to_carry_and_free_nothing(self):
        # (a) CARRY: In1.Cu is what the plan named as the reference of F.Cu - the result has to show a plane there
        fast_track = track("/LED_GREEN", [(121.0, 104.0), (127.0, 104.0)])
        cut = self.judged(self.handed(fast_track, classes=self.FAST), self.handed(classes=self.FAST), 0.443)
        self.assertIn("HR-SI-01", broken(cut))
        said = detail(cut, "HR-SI-01")
        self.assertIn("/LED_GREEN 6.00 mm on F.Cu (the plane beside it is no ground plane in the result)", said)
        self.assertIn("In1.Cu: ground over 44.3 % of the fillable outline, 91.3 % in the input", said)
        planes = cut["ground_planes"]
        self.assertEqual((planes["plane_layers"], planes["kept"], planes["lost"], planes["never_a_plane"], planes["source"]),
                         (["In1.Cu"], [], ["In1.Cu"], [], gate_module.PLANES_OF_THE_RUN))
        kept = self.judged(self.handed(fast_track, classes=self.FAST), self.handed(classes=self.FAST), 0.85)
        self.assertEqual((status(kept)["HR-SI-01"], kept["ground_planes"]["kept"]), ("pass", ["In1.Cu"]))
        # a layer the result happens to show as a plane, and the plan did not commit to, is none
        other = self.judged(self.handed(fast_track, classes=self.FAST, committed=()), self.handed(classes=self.FAST, committed=()), 0.95)
        self.assertEqual((other["ground_planes"]["plane_layers"], status(other)["HR-SI-01"]), ([], "not_applicable"))
        # (b) CRYSTAL: the list frees no layer - a track of another net under the crystal on B.Cu is a finding
        under_it = track("/LED_RED", [(150.0, 104.0), (154.0, 104.0)], layer="B.Cu")
        after = self.handed(under_it, classes=self.WITH_A_CRYSTAL)
        strict = self.judged(after, self.handed(classes=self.WITH_A_CRYSTAL), 0.9)
        self.assertEqual(broken(strict), ["HR-SI-06"])
        self.assertIn("/LED_RED", detail(strict, "HR-SI-06"))
        self.assertIn("under R5 on B.Cu", detail(strict, "HR-SI-06"))
        self.assertFalse(after.planes_free)
        # the crystal's own nets and ground may lie there, as under any rule
        own = self.judged(self.handed(track("/NRST", [(150.0, 104.0), (154.0, 104.0)], layer="B.Cu"), classes=self.WITH_A_CRYSTAL),
                          self.handed(classes=self.WITH_A_CRYSTAL), 0.9)
        self.assertEqual(status(own)["HR-SI-06"], "pass")

    def test_a_layer_that_was_no_plane_on_the_input_is_never_a_plane_and_breaks_nothing(self):
        """D-194 (a2): only what is a plane on KiCad's fill of the input can be lost (esc_rev1 In1.Cu 0.0 %, foc_g431
        In1.Cu 79.9 % - no router can cure what was not there)."""
        fast_track = track("/LED_GREEN", [(121.0, 104.0), (127.0, 104.0)])
        for share_before, share_after in ((0.6, 0.6), (0.799, 0.5), (0.0, 0.0)):
            with self.subTest(input=share_before, result=share_after):
                never = self.judged(self.handed(fast_track, classes=self.FAST), self.handed(classes=self.FAST),
                                    share_after, share_before=share_before)
                planes = never["ground_planes"]
                self.assertEqual((planes["kept"], planes["lost"], planes["never_a_plane"]), ([], [], ["In1.Cu"]))
                self.assertEqual(status(never)["HR-SI-01"], "pass")      # F.Cu keeps the reference the plan named
                self.assertNotIn("HR-SI-01", broken(never))
                # (HR-SI-02 measures the copper under the track itself and is not touched: this model has no fill)
                self.assertIn("NEVER A PLANE", detail(never, "HR-SI-01"))
                self.assertIn(f"In1.Cu: ground over {100 * share_after:.1f} % of the fillable outline, "
                              f"{100 * share_before:.1f} % in the input", detail(never, "HR-SI-01"))
        # a plane on the input (80 % exactly is one) that the run takes below: lost, as ever
        lost = self.judged(self.handed(fast_track, classes=self.FAST), self.handed(classes=self.FAST), 0.799, share_before=0.8)
        self.assertEqual((lost["ground_planes"]["lost"], lost["ground_planes"]["never_a_plane"]), (["In1.Cu"], []))
        self.assertIn("HR-SI-01", broken(lost))
        # no plane on the input, one on the result (the run joined the zone to its net): kept
        risen = self.judged(self.handed(fast_track, classes=self.FAST), self.handed(classes=self.FAST), 0.9, share_before=0.0)
        self.assertEqual((risen["ground_planes"]["kept"], risen["ground_planes"]["never_a_plane"], status(risen)["HR-SI-01"]),
                         (["In1.Cu"], [], "pass"))
        # the judge's OWN set knows no 'never': a layer of planes.json below 80 % on the result is lost (N-023g)
        judges = state(fast_track, classes=self.FAST, planes=("In1.Cu",))
        own_set = self.judged(judges, state(classes=self.FAST, planes=("In1.Cu",)), 0.6, share_before=0.6)
        self.assertEqual((own_set["ground_planes"]["lost"], own_set["ground_planes"]["never_a_plane"]), (["In1.Cu"], []))
        self.assertIn("HR-SI-01", broken(own_set))

    def test_the_widths_of_an_engines_call_count_only_on_the_planes_its_rules_sized_them_with(self):
        """D-193 (c) made exact on BUILDER-A's finding (2026-12-02): the reference of HR-SI-02 reads the list an engine
        hands in as it reads the judge's set; the WIDTHS (the plane factor of IPC-2152, N-010) count only on the
        layers named under "width_planes" - a layer the plan merely committed to gives no factor, so the call never
        asks less width than the engine's rules did. And only the crystal reads `frees`."""
        judges = state(classes=self.WITH_A_CRYSTAL, planes=("In1.Cu",))
        engines = self.handed(classes=self.WITH_A_CRYSTAL)              # the promise alone: no plane for the widths
        sized = self.context(classes=self.WITH_A_CRYSTAL,
                             planes={"plane_layers": ["In1.Cu"], "frees": False, "width_planes": ["In1.Cu"]})
        without = self.no_planes(classes=self.WITH_A_CRYSTAL)           # board model without a fill: it measures no plane
        self.assertEqual((engines.plane_layers, engines.width_planes, sized.width_planes, judges.width_planes),
                         (["In1.Cu"], [], ["In1.Cu"], ["In1.Cu"]))
        for layer in ("F.Cu", "In2.Cu", "B.Cu"):
            # HR-SI-02 / HR-SI-01: the same neighbours as with the judge's set
            self.assertEqual(engines.has_plane_neighbour(layer), judges.has_plane_neighbour(layer), layer)
            # the widths: with the engine's width planes as with the judge's set, without them as with no plane at all
            self.assertEqual(checks_current.plane_of(sized, layer)[:2], checks_current.plane_of(judges, layer)[:2], layer)
            self.assertEqual(checks_current.required_width(sized, "+3V3", layer, 2.0)[0],
                             checks_current.required_width(judges, "+3V3", layer, 2.0)[0], layer)
            self.assertEqual(checks_current.plane_of(engines, layer), (None, None, None), layer)
            self.assertEqual(checks_current.required_width(engines, "+3V3", layer, 2.0)[0],
                             checks_current.required_width(without, "+3V3", layer, 2.0)[0], layer)
        self.assertEqual(checks_current.plane_of(sized, "F.Cu")[0], "In1.Cu")
        self.assertGreater(checks_current.required_width(engines, "+3V3", "F.Cu", 2.0)[0],
                           checks_current.required_width(sized, "+3V3", "F.Cu", 2.0)[0])
        # a width plane that is not in the list of the plan is taken all the same: the two lists are two questions
        other = self.context(classes=self.WITH_A_CRYSTAL, planes={"plane_layers": [], "frees": False, "width_planes": ["In1.Cu"]})
        self.assertEqual((other.plane_layers, other.width_planes), ([], ["In1.Cu"]))
        # ... and only the crystal reads `frees`: the judge's set frees the layers below In1.Cu, the engine's none
        from pcbx.checker import checks_place
        crystal = next(fp for fp in engines.board.footprints if fp.ref == "R5")
        self.assertEqual(checks_place.crystal_layers(judges, crystal), ["F.Cu"])
        self.assertEqual(checks_place.crystal_layers(engines, crystal), list(engines.layers))
        self.assertEqual(checks_place.crystal_layers(sized, crystal), list(sized.layers))

    def test_k_037_the_verdict_says_the_area_named_measured_and_granted_for_each_width_plane(self):
        """K-037 (B-333's other half): an engine's own call may name the AREA of a width plane (`layers`: what its rules
        sized with). The gate grants the smaller of that and the ground copper the judged board has on the layer, and
        the verdict says the three figures; a layer named with an area that is no width plane is named as that."""
        named = {"plane_layers": ["In1.Cu"], "frees": False, "width_planes": ["In1.Cu"],
                 "layers": {"In1.Cu": {"ground_mm2": 30000.0}, "In4.Cu": {"ground_mm2": 30000.0}}}

        def planes_said(planes, ground_mm2):
            after, before = self.context(classes=self.FAST, planes=planes), self.context(classes=self.FAST, planes=planes)

            def coverage(context):
                return {layer: {"ground_share_of_allowed": 0.9 if layer == "In1.Cu" else 0.0,
                                "ground_share_of_outline": 0.9 if layer == "In1.Cu" else 0.0, "signal_track_share": 0.0,
                                "ground_mm2": ground_mm2 if layer == "In1.Cu" else 0.0, "plane": layer == "In1.Cu"}
                        for layer in context.layers}
            with mock.patch.object(gate_module, "_has_fill", return_value=True), \
                    mock.patch.object(Context, "coverage", autospec=True, side_effect=coverage):
                verdict = gate_module.judge(after, before)
                return verdict["ground_planes"], checks_current.plane_of(after, "F.Cu")[2]

        cut, area = planes_said(named, 12000.0)                      # the board has less ground than the call named
        self.assertEqual(cut["width_plane_areas"],
                         {"In1.Cu": {"named_mm2": 30000.0, "measured_mm2": 12000.0, "granted_mm2": 12000.0}})
        self.assertEqual(cut["areas_of_no_width_plane"], ["In4.Cu"])
        self.assertAlmostEqual(area, 12000.0 / 645.16, places=9)     # ... and the widths are asked with what is granted
        whole, area = planes_said(named, 31000.0)                    # more ground than named: the named figure stands
        self.assertEqual(whole["width_plane_areas"],
                         {"In1.Cu": {"named_mm2": 30000.0, "measured_mm2": 31000.0, "granted_mm2": 30000.0}})
        self.assertAlmostEqual(area, 30000.0 / 645.16, places=9)
        # NOTHING NAMED, NOTHING SAID: a call without `layers` has the keys it always had, and no area
        plain, area = planes_said({"plane_layers": ["In1.Cu"], "frees": False, "width_planes": ["In1.Cu"]}, 12000.0)
        self.assertEqual((sorted(key for key in plain if "area" in key), area), ([], None))
        # the benchmark's judge (its own planes.json) is no such call: its area is what planes.json holds
        judges, area = planes_said({"plane_layers": ["In1.Cu"], "layers": {"In1.Cu": {"ground_mm2": 30000.0}}}, 12000.0)
        self.assertEqual((sorted(key for key in judges if "area" in key), judges["source"]), ([], "the judge inputs"))
        self.assertAlmostEqual(area, 30000.0 / 645.16, places=9)


# ============================================================================================ a plane the result has
class AGroundPlaneTheResultHas(unittest.TestCase):
    """ACCEPTANCE_NOTES N-001b (K-224, as corrected on 2026-12-02 18:42): for the two hard rules that give credit for a
    ground plane - HR-PWR-01 (the plane beside a conductor) and HR-SI-01 (the reference of a fast net) - a layer counts
    when it is in the board's set (planes.json, N-001) OR is a ground plane ON THE RESULT, measured by the judge on the
    fill of the result: the LARGEST piece of the layer's ground copper covers at least 80 % of the fillable outline and
    the layer carries at most 5 % of the signal track length. Whether HR-SI-01 applies is decided by the board's set;
    the union only adds. The E-checks keep the board's set; an engine's own call of the gate is not touched.

    The models: the G4 board (six layers, 60 mm x 45 mm, no rule area) without its routing, with ground zones whose
    fills are written by hand - one polygon per piece, in KiCad's own form."""

    FAST = dict(CLASSES, nets=dict(CLASSES["nets"], **{"/LED_GREEN": {"class": "high_speed"}}))
    AMPS = {"+5V": {"amps": 2.0, "pads": {"C1.1": 0.0}}}
    POWER_PATH = [(106.0, 88.0), (122.3, 88.0), (122.3, 93.0)]         # J1.1 -> U1.3 on F.Cu, as in NewCopper
    FAST_PATH = [(121.0, 104.0), (127.0, 104.0)]                       # 6 mm of /LED_GREEN on F.Cu

    @staticmethod
    def strip(start: float, end: float):
        """A strip of the board over its whole height, from `start` to `end` as shares of its width (60 mm)."""
        return rect(100.0 + 60.0 * start, 80.0, 100.0 + 60.0 * end, 125.0)

    @classmethod
    def ground(cls, layer: str, *strips) -> str:
        """A ground zone over the whole board on `layer` whose fill is the given strips: one piece each."""
        zone = zone_text("GND", layer, rect(100.0, 80.0, 160.0, 125.0), f"ground on {layer} by hand")
        return with_fill(zone, layer, *[cls.strip(start, end) for start, end in strips])

    @staticmethod
    def model(work: Path, name: str, zones, planes, steps=(), currents=None, classes=None, layer_plan=None) -> Context:
        """A judged state: the stripped G4 board with what `steps` lay and the zones with their hand-written fills,
        and the plane set of the judge inputs as given (a list: the board's set, as planes.json names it)."""
        board = Board.load(G4)
        board.strip_routing()
        for step in steps:
            step(board)
        text = board.dumps()
        cut = text.rindex("\t(embedded_fonts no)")
        path = work / f"{name}.kicad_pcb"
        path.write_text(text[:cut] + "".join(zones) + text[cut:], encoding="utf-8")
        numbers = {"unconnected_by_net": {}, "unconnected": 0, "errors_by_type": {}, "errors": 0,
                   "capped": {"unconnected": False, "types": []}}
        return Context(path, board=Board.load(path), classes=classes or CLASSES, currents={"nets": currents or {}},
                       planes=list(planes), drc=numbers, layer_plan=layer_plan)

    @staticmethod
    def as_before_n_001b(after: Context, before: Context) -> dict:
        """The verdict with no plane measured on the result: the reading before N-001b."""
        def none(context):
            return {layer: {"pieces": 0, "largest_piece_share": 0.0, "largest_piece_mm2": 0.0, "signal_track_share": 0.0,
                            "plane": False} for layer in context.layers}
        with mock.patch.object(Context, "one_piece_planes", autospec=True, side_effect=none):
            return gate_module.judge(after, before)

    def test_the_largest_piece_of_the_ground_of_a_layer_is_what_is_measured(self):
        """The measurement itself (Context.one_piece_planes): one piece of 90 % is a plane; 87 % in two pieces of 47 %
        and 40 % is a plane by the definition of the board's set (all the ground of the layer, N-001) and none here;
        60 % is none by either; and a layer that carries more than 5 % of the signal track length is none."""
        with Work() as work:
            zones = [self.ground("In1.Cu", (0.0, 0.9)), self.ground("In3.Cu", (0.0, 0.47), (0.55, 0.95)),
                     self.ground("In4.Cu", (0.2, 0.8))]
            context = self.model(work, "pieces", zones, planes=["In4.Cu"])
            measured, pieces = context.coverage(), context.one_piece_planes()
            self.assertEqual({layer: entry["pieces"] for layer, entry in pieces.items()},
                             {"F.Cu": 0, "In1.Cu": 1, "In2.Cu": 0, "In3.Cu": 2, "In4.Cu": 1, "B.Cu": 0})
            self.assertAlmostEqual(pieces["In1.Cu"]["largest_piece_share"], 0.90, places=6)
            self.assertAlmostEqual(pieces["In1.Cu"]["largest_piece_mm2"], 0.90 * 2700.0, places=2)
            self.assertAlmostEqual(measured["In3.Cu"]["ground_share_of_allowed"], 0.87, places=6)
            self.assertAlmostEqual(pieces["In3.Cu"]["largest_piece_share"], 0.47, places=6)
            self.assertAlmostEqual(pieces["In4.Cu"]["largest_piece_share"], 0.60, places=6)
            self.assertEqual({layer: (measured[layer]["plane"], pieces[layer]["plane"]) for layer in ("In1.Cu", "In3.Cu", "In4.Cu")},
                             {"In1.Cu": (True, True), "In3.Cu": (True, False), "In4.Cu": (False, False)})
            # the union: the board's set (In4.Cu - below the definition here, it STAYS) and what this board has in one piece
            self.assertEqual((context.plane_layers, context.planes_union, context.planes_only_of_the_result),
                             (["In4.Cu"], ["In1.Cu", "In4.Cu"], ["In1.Cu"]))
            report = context.planes_report(union=True)
            self.assertEqual((report["plane_layers"], report["union"], report["union_adds"], report["below_definition"]),
                             (["In4.Cu"], ["In1.Cu", "In4.Cu"], ["In1.Cu"], ["In4.Cu"]))
            self.assertEqual(report["pieces_here"]["In3.Cu"],
                             {"ground_pieces": 2, "largest_piece_share": 0.47, "largest_piece_mm2": 1269.0, "plane_in_one_piece": False})
            self.assertIn("In4.Cu: a ground plane layer of the board's judge input, but on this board ground covers 60.0 %",
                          report["findings"][0])
            # the entry of E2 carries the report as it was: the E-checks keep the board's set
            plain = context.planes_report()
            self.assertEqual(sorted(plain), ["below_definition", "findings", "measured_here", "plane_layers", "source"])
            self.assertEqual(plain, {key: report[key] for key in plain})
            # the second reading of the board, for the widths: made once, another plane set, the same board model
            wide = context.with_the_union()
            self.assertIsNot(wide, context)
            self.assertIs(context.with_the_union(), wide)
            self.assertIs(wide.board, context.board)
            self.assertEqual((wide.plane_layers, wide.width_planes, context.width_planes), (["In1.Cu", "In4.Cu"], ["In1.Cu", "In4.Cu"], ["In4.Cu"]))
            self.assertEqual(wide.planes["layers"]["In1.Cu"]["ground_mm2"], pieces["In1.Cu"]["largest_piece_mm2"])
            self.assertEqual(checks_current.plane_of(wide, "F.Cu")[0], "In1.Cu")
            self.assertEqual(checks_current.plane_of(context, "F.Cu")[0], "In4.Cu")
            # more than 5 % of the signal track length on the layer: no plane, whatever its ground
            busy = self.model(work, "busy", zones, planes=["In4.Cu"], steps=[track("/NRST", [(120.0, 100.0), (140.0, 100.0)], layer="In1.Cu")])
            self.assertEqual((busy.one_piece_planes()["In1.Cu"]["plane"], busy.planes_union), (False, ["In4.Cu"]))
            self.assertIs(busy.with_the_union(), busy)
            # an engine's own call (the list its plan committed to) is not part of N-001b: nothing is added
            engines = Context(context.board_path, board=context.board, classes=CLASSES, currents={"nets": {}}, drc=context.drc,
                              planes={"plane_layers": ["In4.Cu"], "frees": False})
            self.assertEqual((engines.planes_union, engines.planes_only_of_the_result), (["In4.Cu"], []))
            self.assertIs(engines.with_the_union(), engines)

    def widths(self, work: Path, zones) -> Tuple[float, float]:
        """(the width 2 A need on F.Cu with no plane, with the plane In1.Cu the result has) on a model with `zones`."""
        probe = self.model(work, "probe", zones, planes=[], currents=self.AMPS)
        bare = checks_current.required_width(probe, "+5V", "F.Cu", 2.0)[0]
        with_plane = checks_current.required_width(probe.with_the_union(), "+5V", "F.Cu", 2.0)[0]
        return bare, with_plane

    def test_a_plane_only_the_result_has_is_credit_for_the_width_of_a_conductor(self):
        """Accept (3), first case, HR-PWR-01 - foc_g431.place of K-501: the board's set is empty, the result has a plane
        on In1.Cu in one piece, and a 2 A track sized with that plane was refused as too narrow."""
        with Work() as work:
            plane = [self.ground("In1.Cu", (0.0, 0.9))]
            bare, with_plane = self.widths(work, plane)
            self.assertLess(with_plane, bare - 0.01)                   # the plane beside the conductor makes it narrower
            width = round((bare + with_plane) / 2.0, 3)                # wide enough with the plane, too narrow without
            power = track("+5V", self.POWER_PATH, width)
            before = self.model(work, "before", plane, planes=[], currents=self.AMPS)
            after = self.model(work, "after", plane, planes=[], steps=[power], currents=self.AMPS)
            verdict = gate_module.judge(after, before)
            self.assertEqual(status(verdict)["HR-PWR-01"], "pass")
            self.assertIn("the plane beside a conductor is taken from the union of the board's set and the ground plane(s) "
                          "the result has in one piece (N-001b): In1.Cu", detail(verdict, "HR-PWR-01"))
            planes = verdict["ground_planes"]
            self.assertEqual((planes["plane_layers"], planes["union"], list(planes["result_planes"])), ([], ["In1.Cu"], ["In1.Cu"]))
            self.assertEqual(planes["result_planes"]["In1.Cu"],
                             {"largest_piece_share": 0.9, "pieces": 1, "signal_track_share": 0.0, "in_the_set": False})
            # WHETHER HR-SI-01 applies is decided by the board's set: it is empty, the rule stays not applicable
            self.assertEqual(status(verdict)["HR-SI-01"], "not_applicable")
            self.assertIn("the board has no ground plane layer", detail(verdict, "HR-SI-01"))
            # the same result read as before N-001b: the track is too narrow for its current
            old = self.as_before_n_001b(after, before)
            self.assertIn("HR-PWR-01", broken(old))
            self.assertIn(f"{width:.3f} mm for 2 A", detail(old, "HR-PWR-01"))
            self.assertIn(f"needs {bare:.3f} mm", detail(old, "HR-PWR-01"))
            self.assertEqual({rule: state for rule, state in status(verdict).items() if state != status(old)[rule]},
                             {"HR-PWR-01": "pass"})
            # a track that is too narrow even with the plane stays refused, and the break says with which planes
            thin = self.model(work, "thin", plane, planes=[], steps=[track("+5V", self.POWER_PATH, round(with_plane - 0.05, 3))],
                              currents=self.AMPS)
            refused = gate_module.judge(thin, before)
            self.assertIn("HR-PWR-01", broken(refused))
            self.assertIn(f"needs {with_plane:.3f} mm", detail(refused, "HR-PWR-01"))
            self.assertIn("(N-001b): In1.Cu", detail(refused, "HR-PWR-01"))

    def test_a_layer_the_run_names_with_no_ground_on_the_result_is_no_credit(self):
        """Accept (3), second case - esc_rev1.place of K-501: the run's layer plan named In1.Cu a ground plane, and on
        the published board the layer has no ground at all. The benchmark's check measures: no plane, no credit."""
        with Work() as work:
            bare, with_plane = self.widths(work, [self.ground("In1.Cu", (0.0, 0.9))])
            width = round((bare + with_plane) / 2.0, 3)
            plan = {"layers": [{"name": "F.Cu", "role": "signal", "reference": "In1.Cu"}, {"name": "In1.Cu", "role": "gnd_plane"}],
                    "source": "the run's own layer plan"}
            before = self.model(work, "before", [], planes=[], currents=self.AMPS, layer_plan=plan)
            after = self.model(work, "after", [], planes=[], steps=[track("+5V", self.POWER_PATH, width)], currents=self.AMPS,
                               layer_plan=plan)
            self.assertEqual((after.planes_union, after.one_piece_planes()["In1.Cu"]["pieces"]), ([], 0))
            self.assertIs(after.with_the_union(), after)
            verdict = gate_module.judge(after, before)
            self.assertIn("HR-PWR-01", broken(verdict))
            self.assertIn(f"needs {bare:.3f} mm", detail(verdict, "HR-PWR-01"))
            self.assertNotIn("N-001b", detail(verdict, "HR-PWR-01"))
            self.assertEqual((verdict["ground_planes"]["union"], verdict["ground_planes"]["result_planes"]), ([], {}))

    def test_ground_in_pieces_of_which_the_largest_is_below_80_percent_is_no_credit(self):
        """Accept (3), third case: 87 % of ground on the layer in two pieces of 47 % and 40 % - a plane by the two
        numbers of the definition as the board's set is measured, and no plane the result has (N-001b: the largest piece)."""
        with Work() as work:
            bare, with_plane = self.widths(work, [self.ground("In1.Cu", (0.0, 0.9))])
            width = round((bare + with_plane) / 2.0, 3)
            pieces = [self.ground("In1.Cu", (0.0, 0.47), (0.55, 0.95))]
            before = self.model(work, "before", pieces, planes=[], currents=self.AMPS)
            after = self.model(work, "after", pieces, planes=[], steps=[track("+5V", self.POWER_PATH, width)], currents=self.AMPS)
            self.assertTrue(after.coverage()["In1.Cu"]["plane"])
            self.assertEqual((after.one_piece_planes()["In1.Cu"]["plane"], after.planes_union), (False, []))
            verdict = gate_module.judge(after, before)
            self.assertIn("HR-PWR-01", broken(verdict))
            self.assertIn(f"needs {bare:.3f} mm", detail(verdict, "HR-PWR-01"))
            self.assertEqual((verdict["ground_planes"]["union"], verdict["ground_planes"]["result_planes"]), ([], {}))
            self.assertEqual(status(verdict), status(self.as_before_n_001b(after, before)))

    def test_where_hr_si_01_applies_a_plane_of_the_result_is_one_more_reference(self):
        """Accept (3), first case, HR-SI-01 - public_motormonster.place of K-501: the board's set names one layer, the
        result has a plane in one piece on another, and the fast nets that lie beside it were refused as without a
        reference. The union only ADDS a reference: where the board's set is empty the rule stays not applicable
        (the case above), and ground in pieces adds none."""
        fast = track("/LED_GREEN", self.FAST_PATH)
        with Work() as work:
            own = self.ground("In4.Cu", (0.0, 0.9))                    # the plane of the board's set, kept by the result
            for name, extra, expected in (("one piece", [self.ground("In1.Cu", (0.05, 0.95))], "pass"),
                                          ("two pieces", [self.ground("In1.Cu", (0.0, 0.47), (0.55, 0.95))], "fail"),
                                          ("no ground", [], "fail")):
                with self.subTest(In1=name):
                    zones = [own] + extra
                    before = self.model(work, f"before {name}", zones, planes=["In4.Cu"], classes=self.FAST)
                    after = self.model(work, f"after {name}", zones, planes=["In4.Cu"], steps=[fast], classes=self.FAST)
                    verdict = gate_module.judge(after, before)
                    self.assertEqual(status(verdict)["HR-SI-01"], expected)
                    planes = verdict["ground_planes"]
                    self.assertEqual((planes["plane_layers"], planes["kept"], planes["lost"]), (["In4.Cu"], ["In4.Cu"], []))
                    said = detail(verdict, "HR-SI-01")
                    if expected == "pass":
                        self.assertEqual((planes["union"], sorted(planes["result_planes"])), (["In1.Cu", "In4.Cu"], ["In1.Cu", "In4.Cu"]))
                        self.assertTrue(planes["result_planes"]["In4.Cu"]["in_the_set"])
                        self.assertIn("ALSO A REFERENCE (N-001b: a ground plane the result has in one piece, not in the board's "
                                      "set): In1.Cu: one piece of ground over 90.0 % of the fillable outline", said)
                        # F.Cu and In2.Cu lie beside In1.Cu now; In1.Cu itself and no other layer changed
                        self.assertIn("(In1.Cu, In4.Cu)", said)
                        old = self.as_before_n_001b(after, before)
                        self.assertIn("HR-SI-01", broken(old))
                        self.assertIn("/LED_GREEN 6.00 mm on F.Cu", detail(old, "HR-SI-01"))
                        self.assertEqual({rule: state for rule, state in status(verdict).items() if state != status(old)[rule]},
                                         {"HR-SI-01": "pass"})
                    else:
                        self.assertEqual(planes["union"], ["In4.Cu"])
                        self.assertIn("/LED_GREEN 6.00 mm on F.Cu", said)
                        self.assertNotIn("N-001b", said)
                        self.assertEqual(status(verdict), status(self.as_before_n_001b(after, before)))

    def test_a_layer_of_the_boards_set_below_the_definition_stays_and_is_a_finding(self):
        """Accept (3), fourth case - public_motormonster.place In2.Cu: a layer of planes.json that the result takes
        below the definition stays a plane for the widths (N-001 (3)) and is a FINDING of check.json; for HR-SI-01 it
        is no reference any more, as before (N-023g). N-001b takes nothing away."""
        with Work() as work:
            below = [self.ground("In1.Cu", (0.2, 0.8))]                # 60 % of ground: below the definition
            before = self.model(work, "before", below, planes=["In1.Cu"], currents=self.AMPS, classes=self.FAST)
            wide = track("+5V", self.POWER_PATH, 1.0)                  # wide enough with In1.Cu beside it (NewCopper)
            after = self.model(work, "after", below, planes=["In1.Cu"], steps=[wide], currents=self.AMPS, classes=self.FAST)
            self.assertEqual((after.plane_layers, after.planes_union, after.planes_only_of_the_result), (["In1.Cu"], ["In1.Cu"], []))
            self.assertIs(after.with_the_union(), after)               # the one reading of the board: nothing can move
            report = after.planes_report(union=True)
            self.assertEqual((report["union"], report["union_adds"], report["below_definition"]), (["In1.Cu"], [], ["In1.Cu"]))
            self.assertEqual(len(report["findings"]), 1)
            self.assertIn("ground covers 60.0 % of the fillable outline", report["findings"][0])
            self.assertEqual(checks_current.plane_of(after, "F.Cu")[0], "In1.Cu")
            verdict = gate_module.judge(after, before)
            self.assertEqual(status(verdict)["HR-PWR-01"], "pass")
            self.assertNotIn("N-001b", detail(verdict, "HR-PWR-01"))
            self.assertEqual((verdict["ground_planes"]["lost"], verdict["ground_planes"]["union"], verdict["ground_planes"]["result_planes"]),
                             (["In1.Cu"], ["In1.Cu"], {}))
            self.assertEqual(verdict["hard_rules"], self.as_before_n_001b(after, before)["hard_rules"])

    def test_on_the_board_the_set_was_measured_on_nothing_moves(self):
        """Accept (3), fifth case - a human reference: the result IS the board the set was measured on, so the planes it
        has in one piece are layers of its own set. The union is the set, the board has ONE reading, and the verdict is
        the verdict as it was - every rule, every text."""
        fast = track("/LED_GREEN", self.FAST_PATH)
        power = track("+5V", self.POWER_PATH, 0.3)                     # too narrow for 2 A with or without a plane
        with Work() as work:
            zones = [self.ground("In1.Cu", (0.0, 0.9)), self.ground("In4.Cu", (0.05, 0.95)), self.ground("B.Cu", (0.0, 0.47), (0.55, 0.95))]
            own_set = ["In1.Cu", "In4.Cu"]                             # what this very board has in one piece
            before = self.model(work, "before", zones, planes=own_set, currents=self.AMPS, classes=self.FAST)
            after = self.model(work, "after", zones, planes=own_set, steps=[fast, power], currents=self.AMPS, classes=self.FAST)
            self.assertEqual(([layer for layer, entry in after.one_piece_planes().items() if entry["plane"]], after.planes_union,
                              after.planes_only_of_the_result), (own_set, own_set, []))
            self.assertIs(after.with_the_union(), after)
            verdict = gate_module.judge(after, before)
            old = self.as_before_n_001b(after, before)
            self.assertEqual(verdict["hard_rules"], old["hard_rules"])
            self.assertEqual(verdict["breaks"], old["breaks"])
            self.assertEqual((verdict["ground_planes"]["union"], sorted(verdict["ground_planes"]["result_planes"])), (own_set, own_set))
            self.assertIn("HR-PWR-01", broken(verdict))                # ... and it is a verdict with something in it

    def test_an_engines_own_call_is_judged_with_the_list_it_hands_in(self):
        """Point (2) of the task's first accept is taken out (L-731): an engine's own call of the gate - `planes=
        {"plane_layers": [...], "frees": False}` - is no part of N-001b. A plane the candidate has beyond that list adds
        no reference and no width; what the call takes on the engine's word (`width_planes`) it takes as before."""
        with Work() as work:
            plane = [self.ground("In1.Cu", (0.0, 0.9))]
            bare, with_plane = self.widths(work, plane)
            width = round((bare + with_plane) / 2.0, 3)

            def handed(name, steps=(), **more):
                context = self.model(work, name, plane, planes=[], steps=steps, currents=self.AMPS)
                return Context(context.board_path, board=context.board, classes=CLASSES, currents={"nets": self.AMPS}, drc=context.drc,
                               planes=dict({"plane_layers": [], "frees": False}, **more))
            before = handed("before")
            after = handed("after", steps=[track("+5V", self.POWER_PATH, width)])
            self.assertEqual((after.planes_union, after.width_planes), ([], []))
            self.assertIs(after.with_the_union(), after)
            verdict = gate_module.judge(after, before)
            self.assertIn("HR-PWR-01", broken(verdict))                # no credit for the plane the candidate has
            self.assertEqual((verdict["ground_planes"]["union"], verdict["ground_planes"]["result_planes"]), ([], {}))
            # ... and a layer the engine NAMES for its widths counts on its word, ground or no ground (the finding of K-224)
            named = handed("named", steps=[track("+5V", self.POWER_PATH, width)], width_planes=["In2.Cu"])
            self.assertEqual((named.width_planes, named.coverage()["In2.Cu"]["ground_mm2"]), (["In2.Cu"], 0.0))
            self.assertEqual(checks_current.plane_of(named, "F.Cu")[0], "In2.Cu")


@unittest.skipIf(QUICK, "loads the H743 several times")
class OnTheH743(unittest.TestCase):
    """The human original as the input of a run that adds a few items (board models, no KiCad)."""

    @classmethod
    def setUpClass(cls):
        cls.classes = json.loads((FIXTURES / "h743_fc_classes.json").read_text(encoding="utf-8"))
        cls.before = cls.context()

    @classmethod
    def context(cls, *steps) -> Context:
        board = Board.load(H743)
        for step in steps:
            step(board)
        return Context(H743, board=board, classes=cls.classes, planes=["In1.Cu", "In6.Cu"],
                       drc={"unconnected_by_net": {}, "errors_by_type": {}})

    def test_the_original_against_itself_inherits_and_blocks_nothing(self):
        verdict = gate_module.judge(self.context(), self.before)
        self.assertTrue(verdict["ok"], verdict["breaks"])
        self.assertTrue(verdict["changes"]["nothing_laid"])
        self.assertEqual(verdict["changes"]["moved_parts"], [])
        self.assertEqual(set(status(verdict).values()), {"pass", "not_applicable"})
        self.assertEqual(status(verdict)["HR-SI-08"], "pass")           # the six rails on In3 as they were
        # the owner's own findings are there and are inherited: fast-net track on In4, vias under the crystal
        rules = {entry["rule"] for entry in verdict["inherited"]}
        self.assertIn("HR-SI-01", rules)
        self.assertIn("HR-SI-06", rules)
        self.assertTrue(any("In4.Cu" in entry["detail"] for entry in verdict["inherited"] if entry["rule"] == "HR-SI-01"))

    def test_a_fast_net_on_in4_is_rejected(self):
        fast = self.before.fast_nets[0]
        after = self.context(lambda board: board.add_track(fast, "In4.Cu", (150.0, 100.0), (152.0, 100.0), 0.15))
        verdict = gate_module.judge(after, self.before)
        self.assertFalse(verdict["ok"])
        self.assertIn("HR-SI-01", broken(verdict))
        self.assertIn(f"{fast} 2.00 mm on In4.Cu", detail(verdict, "HR-SI-01"))
        self.assertEqual(verdict["changes"]["tracks"], 1)

    def test_new_copper_under_the_crystal_and_a_new_via_without_teardrops_are_rejected(self):
        crystal = self.before.footprint("Y101")
        x, y = crystal.x, crystal.y

        def lay(board):
            board.add_track("/BUZZER", "F.Cu", (x - 0.4, y), (x + 0.4, y), 0.15)
            board.add_via("/BUZZER", (x + 0.4, y), 0.4, 0.2)

        verdict = gate_module.judge(self.context(lay), self.before)
        self.assertIn("HR-SI-06", broken(verdict))
        self.assertIn("/BUZZER 0.80 mm under Y101 on F.Cu", detail(verdict, "HR-SI-06"))
        self.assertIn("via of /BUZZER under Y101", detail(verdict, "HR-SI-06"))
        # the track ends on the new via: its teardrop flag is not set (KiCad's fill then builds no teardrop)
        self.assertIn("HR-MFG-04", broken(verdict))
        self.assertIn("via of /BUZZER", detail(verdict, "HR-MFG-04"))
        # the four foreign vias the original has under Y101 stay inherited
        self.assertGreaterEqual(sum(1 for entry in verdict["inherited"] if entry["rule"] == "HR-SI-06"), 4)

    def test_a_new_signal_track_between_pads_with_teardrop_flags_passes(self):
        flagged = [pad for fp in self.before.board.footprints for pad in fp.pads
                   if pad.net and self.before.is_signal(pad.net) and gate_module.teardrops_on(pad)]
        self.assertGreater(len(flagged), 100)
        pad = flagged[0]
        px, py = pad.pos
        layer = pad.copper_layers[0]
        after = self.context(lambda board: board.add_track(pad.net, layer, (px, py), (px + 0.3, py), 0.15))
        verdict = gate_module.judge(after, self.before)
        self.assertEqual(status(verdict)["HR-MFG-04"], "pass", detail(verdict, "HR-MFG-04"))
        self.assertRegex(detail(verdict, "HR-MFG-04"), r"^[12] end\(s\) of new signal tracks on pads and vias: "
                                                       r"teardrop flags set")

    def test_a_sensitive_part_moved_onto_a_switch_node_is_rejected(self):
        from pcbx.checker.checks_place import check_e6
        e6 = check_e6(self.before)
        far = [item for item in e6["items"] if item["value"] is not None and item["value"] > 6.0
               and item["noisy"].startswith("switch node")]
        self.assertTrue(far)
        ref, node = far[0]["sensitive"], far[0]["noisy"].split()[-1]
        pad = next(pad for fp in self.before.board.footprints for pad in fp.pads if pad.net == node)
        after = self.context(lambda board: board.move_footprint(ref, x=pad.pos[0] + 1.5, y=pad.pos[1]))
        verdict = gate_module.judge(after, self.before)
        self.assertEqual(verdict["changes"]["moved_parts"], [ref])
        self.assertIn("HR-SI-05", broken(verdict))
        self.assertIn(ref, detail(verdict, "HR-SI-05"))
        # the original's own sensitive parts that sit too near are inherited, not blamed on this run
        self.assertTrue(any(entry["rule"] == "HR-SI-05" and "not moved" in entry["detail"]
                            for entry in verdict["inherited"]))


@unittest.skipIf(QUICK, "loads the ESC several times")
class KelvinPairOnTheEsc(unittest.TestCase):
    """HR-PWR-02 on new copper, judged as written (the coordinator's ruling of 2026-12-01 09:17): a constructed
    layout on the placement of esc_rev1. The shunt R22 (pads 9.8 mm apart) is measured through R14 and R17, which
    stand 10.8 mm apart, into U1. The human layout takes each line straight to its resistor: share 0.0."""

    U, TU, IN_P, IN_N = "/current sensing/U", "/current sensing/Tu", "Net-(U1-IN+)", "Net-(U1-IN-)"
    # line 1: R22.1 -> R14.1, R14.2 -> U1.8 (IN+)
    LINE_1 = [(U, [(168.9, 53.8), (168.9, 56.0)]), (IN_P, [(170.6, 56.55), (171.8, 56.75)])]
    # line 2 as the human laid it: R22.2 -> R17.1 the short way, R17.2 -> U1.1 (IN-)
    APART = [(TU, [(179.2, 53.8), (179.2, 55.2), (181.243, 55.2), (181.243, 56.61)]),
             (IN_N, [(179.418, 56.61), (178.0, 56.61)])]
    # line 2 brought over to line 1, run beside it (0.53 and 0.44 mm centre to centre) and on to its own resistor
    PAIRED = [(TU, [(178.2, 53.9), (178.2, 54.35), (169.43, 54.35), (169.43, 57.19), (178.7, 57.19), (178.7, 57.45),
                    (181.243, 57.45), (181.243, 56.8)]), (IN_N, [(179.418, 56.61), (178.0, 56.61)])]

    @classmethod
    def setUpClass(cls):
        cls.classes = json.loads((FIXTURES / "esc_rev1_classes.json").read_text(encoding="utf-8"))
        cls.before = cls.context()

    @classmethod
    def context(cls, *lines, opens=None) -> Context:
        from pcbx import sexpr
        board = Board.load(ESC)
        board.strip_routing()
        for net, points in [entry for line in lines for entry in line]:
            for start, end in zip(points, points[1:]):
                board.add_track(net, "B.Cu", start, end, 0.25)           # the project's own track width
        if lines:
            for name in ("R14.2", "U1.8", "R17.2", "U1.1"):              # the ends of the new signal tracks
                board.pad(name).node.append(sexpr.build(["teardrops", ["enabled", "yes"]]))
        return Context(ESC, board=board, classes=cls.classes, planes=[],
                       drc={"unconnected_by_net": dict(opens or {}), "errors_by_type": {}})

    def test_the_second_sense_line_laid_beside_the_first_passes_the_pair_and_the_gate(self):
        after = self.context(self.LINE_1, self.PAIRED)
        from pcbx.checker.checks_power import check_e9
        items = {entry["item"]: entry for entry in check_e9(after)["items"]}
        self.assertGreaterEqual(items["R22 sense pair"]["value"], 0.8)
        self.assertEqual(items["R22 taps in the pads"]["value"], 1)
        self.assertGreaterEqual(items["R22 sense to power copper"]["value"], 1.0)
        verdict = gate_module.judge(after, self.before)
        self.assertTrue(verdict["ok"], verdict["breaks"])
        self.assertEqual(status(verdict)["HR-PWR-02"], "pass")
        self.assertIn("the sense tracks as a pair", detail(verdict, "HR-PWR-02"))
        self.assertEqual(status(verdict)["HR-MFG-04"], "pass")           # teardrop flags at the four signal ends

    def test_laid_apart_the_pair_breaks_the_rule_as_written(self):
        verdict = gate_module.judge(self.context(self.LINE_1, self.APART), self.before)
        self.assertEqual(broken(verdict), ["HR-PWR-02"])
        self.assertIn("R22 sense pair: 0.0", detail(verdict, "HR-PWR-02"))
        # the taps are in the pads and the lines are away from the power copper: only the pair is missing
        self.assertNotIn("taps", detail(verdict, "HR-PWR-02"))

    def test_a_sense_line_that_stays_open_breaks_nothing(self):
        # where the copper leaves no way the sense net stays open and is logged (HR-OUT-04): line 1 alone,
        # KiCad lists the two nets of line 2 as open in the input and in the result
        before = self.context(opens={self.U: 1, self.TU: 1, self.IN_P: 1, self.IN_N: 1})
        after = self.context(self.LINE_1, opens={self.TU: 1, self.IN_N: 1})
        verdict = gate_module.judge(after, before)
        self.assertTrue(verdict["ok"], verdict["breaks"])
        self.assertEqual(status(verdict)["HR-PWR-02"], "pass")
        self.assertEqual(verdict["closed_nets"], [self.U, self.IN_P])


# ============================================================================================ KiCad as the judge
@unittest.skipIf(QUICK, "starts KiCad")
class WithKiCad(unittest.TestCase):
    """The gate end to end: both boards filled and checked by KiCad."""

    @classmethod
    def setUpClass(cls):
        cls.work = SCRATCH / f"k209_{uuid.uuid4().hex[:8]}"
        cls.work.mkdir(parents=True)
        cls.classes = {"nets": {"+3V3": {"class": "power_rail"}, "+5V": {"class": "power_rail"},
                                "GND": {"class": "gnd"}}, "ground_nets": ["GND"]}

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.work, ignore_errors=True)

    def board(self, name: str, zones, vias, tracks=()) -> Path:
        board = Board.load(G4)
        board.strip_routing()
        for net, position in vias:
            board.add_via(net, position, 0.6, 0.3)        # the board has no project file: KiCad's own minimum
        for net, layer, points, width in tracks:
            for start, end in zip(points, points[1:]):
                board.add_track(net, layer, start, end, width)
        text = board.dumps()
        cut = text.rindex("\t(embedded_fonts no)")
        folder = self.work / name
        folder.mkdir()
        path = folder / "fixture.kicad_pcb"
        path.write_text(text[:cut] + "".join(zones) + text[cut:], encoding="utf-8")
        return path

    def judged(self, name: str, board: Path, context_of=None) -> dict:
        return drc.run(board, parity=False, work_dir=self.work / f"drc_{name}", context_of=context_of)

    def test_case_007_a_split_rail_is_rejected_where_kicads_drc_sees_nothing(self):
        # +5V on In3: two fields joined by a neck of 0.5 mm. The two fields are also joined by a track on the
        # front, so that a split of the zone opens no connection: KiCad's DRC cannot see it (FAILURE_LOG.md:113)
        dumbbell = [(110, 100), (116, 100), (116, 102.75), (120, 102.75), (120, 100), (126, 100), (126, 106),
                    (120, 106), (120, 103.25), (116, 103.25), (116, 106), (110, 106)]
        zones = [zone_text("+5V", "In3.Cu", dumbbell, "rail_5v"),
                 zone_text("+3V3", "In3.Cu", [(130, 100), (136, 100), (136, 106), (130, 106)], "rail_3v3")]
        vias = [("+5V", (113.0, 103.0)), ("+5V", (123.0, 103.0))]
        link = [("+5V", "F.Cu", [(113.0, 103.0), (113.0, 98.0), (123.0, 98.0), (123.0, 103.0)], 0.5)]
        before = self.board("case007_before", zones, vias, link)
        after = self.board("case007_after", zones, vias + [("GND", (118.0, 103.0))], link)
        numbers = {"before_drc": self.judged("007b", before), "after_drc": self.judged("007a", after, before)}
        verdict = gate(before, after, self.classes, {"nets": {}}, {}, planes=["In1.Cu"], **numbers)
        self.assertFalse(verdict["ok"])
        self.assertEqual(broken(verdict), ["HR-SI-08"])
        said = detail(verdict, "HR-SI-08")
        self.assertIn("region +5V @ In3.Cu: pieces 1 -> 2", said)
        # the break names the copper to take off: the one via of another net that lies at the cut
        entry = verdict["breaks"][0]
        fresh = [str(item.uuid) for item in Board.load(after).vias if item.net == "GND"]
        self.assertEqual((entry["nets"], entry["uuids"]), (["GND"], fresh))
        # N-023e: what the rule as written before would have said - one via in the fill the region had
        self.assertEqual(verdict["literal_rule"]["by_region"], {"+5V @ In3.Cu": {"vias": 1, "tracks": 0}})
        self.assertEqual(status(verdict)["HR-OUT-02"], "pass")           # no net has more open connections
        self.assertEqual(verdict["new_open_nets"], [])
        self.assertEqual((verdict["changes"]["vias"], verdict["changes"]["tracks"]), (1, 0))
        changed = {entry["region"]: entry for entry in verdict["regions_changed"]}
        self.assertEqual(changed["+5V @ In3.Cu"]["pieces"], [1, 2])
        self.assertEqual(changed["+5V @ In3.Cu"]["kind"], "region")
        self.assertNotIn("+3V3 @ In3.Cu", changed)
        # the same via passes the board-wide +3V3 zone of In2: a plane, its lost area is reported and does not block
        self.assertEqual((changed["+3V3 @ In2.Cu"]["kind"], changed["+3V3 @ In2.Cu"]["blocking"]), ("plane", False))
        self.assertIn("reported, not blocking: plane +3V3 @ In2.Cu: area", said)
        # a split is never allowed, declared or not
        declared = gate(before, after, self.classes, {"nets": {}}, {}, planes=["In1.Cu"],
                        declared_regions=["+5V @ In3.Cu"], **numbers)
        self.assertEqual(broken(declared), ["HR-SI-08"])

    def test_n_021b_a_via_of_another_net_may_pass_a_plane_a_track_may_not_lie_in_it(self):
        # the board's own +3V3 zone on In2 covers 92 % of the board: a plane (no zone is added here)
        before = self.board("plane_before", [], [])
        with_via = self.board("plane_via", [], [("GND", (118.0, 103.0))])
        # a ground track on In2 from the through-hole pad J1.2 (joined to its net: it opens no connection)
        with_track = self.board("plane_track", [], [], [("GND", "In2.Cu", [(106.0, 93.0), (110.0, 93.0)], 0.2)])
        before_drc = self.judged("pb", before)
        passed = gate(before, with_via, self.classes, {"nets": {}}, {}, planes=["In1.Cu"], before_drc=before_drc,
                      after_drc=self.judged("pv", with_via, before))
        self.assertTrue(passed["ok"], passed["breaks"])
        self.assertEqual(status(passed)["HR-SI-08"], "pass")
        self.assertIn("1 plane(s)", detail(passed, "HR-SI-08"))
        self.assertIn("reported, not blocking: plane +3V3 @ In2.Cu: area", detail(passed, "HR-SI-08"))
        entry = next(entry for entry in passed["regions_changed"] if entry["region"] == "+3V3 @ In2.Cu")
        self.assertEqual(entry["pieces"], [1, 1])
        self.assertLess(entry["area_mm2"][1], entry["area_mm2"][0] - 0.2)      # the antipad of the via
        refused = gate(before, with_track, self.classes, {"nets": {}}, {}, planes=["In1.Cu"], before_drc=before_drc,
                       after_drc=self.judged("pt", with_track, before))
        self.assertEqual(broken(refused), ["HR-SI-08"])
        self.assertIn("plane +3V3 @ In2.Cu: 1 track(s) of other nets laid in its fill (track of GND",
                      detail(refused, "HR-SI-08"))
        self.assertEqual(passed["vias_through_zones"], {"plane +3V3 @ In2.Cu": 1})
        self.assertEqual(passed["literal_rule"]["would_refuse"], False)      # the literal rule spoke of regions

    # ------------------------------------------------------------------ the owner's rule of 2026-12-01 (N-023)
    # +5V carries 3 A: on In3 (0.64 mm from the plane In1, 35 um) IPC-2152 asks for 1.049 mm. The zone on In3 is
    # the only way from C1.1 to U1.3: each hangs on a via through a track on the front.
    AMPS = {"nets": {"+5V": {"amps": 3.0}}}
    FEED = [("+5V", "F.Cu", [(113.0, 100.0), (113.0, 103.0)], 1.0),
            ("+5V", "F.Cu", [(123.0, 103.0), (123.0, 96.0), (122.3, 96.0), (122.3, 93.0)], 1.0)]
    ENDS = [("+5V", (113.0, 103.0)), ("+5V", (123.0, 103.0))]

    @staticmethod
    def dumbbell(neck: float):
        low, high = 103.0 - neck / 2.0, 103.0 + neck / 2.0
        return [(110, 100), (116, 100), (116, low), (120, low), (120, 100), (126, 100), (126, 106), (120, 106),
                (120, high), (116, high), (116, 106), (110, 106)]

    def run_of(self, name: str, outline, extra_vias, extra_tracks=()) -> dict:
        zones = [zone_text("+5V", "In3.Cu", outline, "rail_5v")]
        before = self.board(f"{name}_before", zones, self.ENDS, self.FEED)
        after = self.board(f"{name}_after", zones, self.ENDS + list(extra_vias), self.FEED + list(extra_tracks))
        verdict = gate(before, after, self.classes, self.AMPS, {}, planes=["In1.Cu"],
                       before_drc=self.judged(f"{name}_b", before), after_drc=self.judged(f"{name}_a", after, before),
                       work_dir=self.work / f"gate_{name}")
        verdict["_after"] = after
        return verdict

    def test_n_023_a_via_in_the_middle_of_a_wide_region_passes(self):
        verdict = self.run_of("wide", [(110, 100), (126, 100), (126, 106), (110, 106)], [("GND", (118.0, 103.0))])
        self.assertTrue(verdict["ok"], verdict["breaks"])
        said = detail(verdict, "HR-SI-08")
        self.assertIn("1 new via(s) of other nets pass through region(s) (N-023)", said)
        self.assertIn("no neck of a region below the width of its current", said)
        self.assertEqual(verdict["vias_through_zones"], {"plane +3V3 @ In2.Cu": 1, "region +5V @ In3.Cu": 1})
        self.assertEqual(verdict["refills_without_vias"], 0)             # nothing was narrow: no second fill
        # the rule as it was written before would have refused this board; said, with no effect (N-023e)
        literal = verdict["literal_rule"]
        self.assertEqual((literal["vias"], literal["tracks"], literal["would_refuse"]), (1, 0, True))
        self.assertEqual(literal["area_changed"][0]["region"], "+5V @ In3.Cu")
        self.assertIn("reported, not blocking: ", said)                  # the area the zones lost

    def test_n_023_a_via_that_leaves_the_only_way_narrower_than_its_width_breaks(self):
        # a neck of 2.4 mm - wide enough for 3 A - with a via of another net in its middle: its antipad of 1.0 mm
        # leaves 0.7 mm on either side. The region is still one piece and holds its two vias: only the width tells.
        verdict = self.run_of("neck", self.dumbbell(2.4), [("GND", (118.0, 103.0))])
        # one defect, one rule (N-025b): the neck of a supply region is named by HR-SI-08 (5) - HR-PWR-01 (b), which
        # asks the necks of +5V since N-025 although the net has no new copper, leaves it to that rule and says so
        self.assertEqual(broken(verdict), ["HR-SI-08"])
        self.assertEqual(status(verdict)["HR-PWR-01"], "pass")
        self.assertIn("1 neck(s) of supply regions judged by HR-SI-08 (5) alone (N-025b)", detail(verdict, "HR-PWR-01"))
        entry = verdict["breaks"][0]
        self.assertEqual(entry["findings"], 1)
        self.assertRegex(entry["items"][0], r"^region \+5V @ In3\.Cu: neck in the fill towards .* is 0\.[67]\d\d mm wide "
                                            r"for 3 A, needs 1\.049 mm; wide enough without the run's vias of other "
                                            r"nets - bounded by via of GND at \(118\.00, 103\.00\)$")
        fresh = [str(item.uuid) for item in Board.load(verdict["_after"]).vias if item.net == "GND"]
        self.assertEqual((entry["nets"], entry["uuids"]), (["GND"], fresh))
        necks = verdict["region_necks"]
        self.assertEqual((necks["below_width"], necks["broken"], necks["filled_again_without_vias"]), (1, 1, 1))
        self.assertEqual(verdict["refills_without_vias"], 1)             # KiCad filled the result without the via
        listed = necks["listed"][0]
        self.assertAlmostEqual(listed["width_mm"], 0.7, delta=0.04)
        self.assertEqual((listed["in_the_input_mm"], listed["without_the_runs_vias_mm"]), (1.049, 1.049))
        self.assertAlmostEqual(listed["at"][0], 118.0, delta=0.6)        # the narrowest place: beside the via
        changed = {item["region"]: item for item in verdict["regions_changed"]}
        self.assertEqual(changed["+5V @ In3.Cu"]["pieces"], [1, 1])      # no split: (1) and (2) hold
        self.assertEqual(status(verdict)["HR-OUT-03"], "pass")           # and KiCad's DRC sees nothing

    def test_n_023c_a_via_beside_a_neck_the_designer_drew_too_narrow_is_inherited(self):
        # the designer's own neck of 0.5 mm, too narrow for 3 A in the input already; the run lays a via of
        # another net in the left field, away from the neck
        verdict = self.run_of("drawn", self.dumbbell(0.5), [("GND", (111.5, 104.5))])
        self.assertTrue(verdict["ok"], verdict["breaks"])
        necks = verdict["region_necks"]
        self.assertEqual((necks["below_width"], necks["as_narrow_in_the_input"], necks["broken"]), (1, 1, 0))
        self.assertEqual(verdict["refills_without_vias"], 0)             # as narrow before: no second fill needed
        inherited = [entry["detail"] for entry in verdict["inherited"] if entry["rule"] == "HR-SI-08"]
        self.assertEqual(len(inherited), 1)
        self.assertIn("needs 1.049 mm", inherited[0])
        self.assertIn("mm in the input: the designer's own outline (N-023c)", inherited[0])
        self.assertIn("1 neck(s) of regions below the width of their current, none made by a via of another net of "
                      "this run (1 as narrow in the input)", detail(verdict, "HR-SI-08"))

    # ------------------------------------------------------------------ N-025: a pour squeezed by other nets
    def pour_runs(self, name: str, neck: float, runs: dict) -> dict:
        """The +5V zone of the tests above on the BACK - an outer layer, so it is no region of HR-SI-08 - and several
        results of one input: {label: (vias the run lays, tracks the run lays)} -> {label: verdict}."""
        zones = [zone_text("+5V", "B.Cu", self.dumbbell(neck), "pour_5v")]
        before = self.board(f"{name}_before", zones, self.ENDS, self.FEED)
        before_drc = self.judged(f"{name}_b", before)
        out = {}
        for label, (extra_vias, extra_tracks) in runs.items():
            after = self.board(f"{name}_{label}", zones, self.ENDS + list(extra_vias), self.FEED + list(extra_tracks))
            verdict = gate(before, after, self.classes, self.AMPS, {}, planes=["In1.Cu"], before_drc=before_drc,
                           after_drc=self.judged(f"{name}_{label}_a", after, before),
                           work_dir=self.work / f"gate_{name}_{label}")
            verdict["_after"] = after
            out[label] = verdict
        return out

    def test_n_025_a_pour_squeezed_by_copper_of_another_net_breaks_hr_pwr_01(self):
        # +5V (3 A) has NO new copper in any of the three results. Before N-025 point (b) of HR-PWR-01 was asked
        # only for nets with new copper: the first two results passed.
        runs = self.pour_runs("pour", 2.4, {
            "track": ([("GND", (118.0, 99.0))], [("GND", "B.Cu", [(118.0, 99.0), (118.0, 103.4)], 0.2)]),
            "via": ([("GND", (118.0, 103.0))], []),
            "free": ([("GND", (111.5, 104.5))], [])})
        # (1) a ground track on the back that ends in the neck: KiCad's fill leaves about 0.5 mm of 2.4 mm
        verdict = runs["track"]
        self.assertEqual(broken(verdict), ["HR-PWR-01"])
        entry = verdict["breaks"][0]
        self.assertEqual(entry["findings"], 1)
        self.assertRegex(entry["items"][0],
                         r"^\+5V neck in the fill towards .* on B\.Cu at \(\d+\.\d+, \d+\.\d+\): 0\.[3-6]\d\d mm for "
                         r"3 A, needs 1\.194 mm \(zone of the input, the widest way between the same pads was at least \d+\.\d\d\d mm on the input: narrower "
                         r"now; squeezed by track of GND at \(118\.00, 101\.20\)\)$")
        board = Board.load(verdict["_after"])
        self.assertEqual((entry["nets"], entry["uuids"]),
                         (["GND"], [str(item.uuid) for item in board.tracks if item.net == "GND"]))
        self.assertEqual(status(verdict)["HR-OUT-03"], "pass")           # KiCad's DRC sees nothing
        self.assertNotIn("HR-SI-08", broken(verdict))                    # an outer layer: no region
        # (2) a ground via in the middle of the neck: 0.7 mm left on either side of its antipad
        verdict = runs["via"]
        self.assertEqual(broken(verdict), ["HR-PWR-01"])
        entry = verdict["breaks"][0]
        self.assertRegex(entry["items"][0], r"narrower now; squeezed by via of GND at \(118\.00, 103\.00\)\)$")
        board = Board.load(verdict["_after"])
        self.assertEqual((entry["nets"], entry["uuids"]),
                         (["GND"], [str(item.uuid) for item in board.vias if item.net == "GND"]))
        # (3) the same input with a ground via in a wide field of the pour: nothing is squeezed
        verdict = runs["free"]
        self.assertTrue(verdict["ok"], verdict["breaks"])
        self.assertEqual(status(verdict)["HR-PWR-01"], "pass")
        self.assertIn("1 more net(s) with a current and zone fill on the input: no neck of a fill made narrower "
                      "than its current needs (N-025)", detail(verdict, "HR-PWR-01"))

    def test_n_025_a_neck_of_a_pour_the_designer_drew_too_narrow_is_inherited(self):
        # the designer's own neck of 0.5 mm, too narrow for 3 A on the input already: no finding (as N-023c)
        verdict = self.pour_runs("drawn_pour", 0.5, {"free": ([("GND", (111.5, 104.5))], [])})["free"]
        self.assertTrue(verdict["ok"], verdict["breaks"])
        inherited = [entry["detail"] for entry in verdict["inherited"] if entry["rule"] == "HR-PWR-01"]
        self.assertTrue(any("neck in the fill towards" in text and text.endswith(": zone of the input")
                            for text in inherited), inherited)

    # ------------------------------------------------------------------ N-025e: a pad of a part the run moved
    def test_n_025e_the_relief_of_a_pad_the_run_placed_is_judged_against_the_placed_board(self):
        """A +5V pour on the FRONT (10 A), bare on the input but for the via J1.1 hangs on. The run moves C1 into it:
        KiCad joins C1.1 by a thermal relief whose spokes together are too narrow for 10 A - the zone's own way of
        joining a pad, at a place the input has no pad. Against the bare pour of the input it was 'narrower now' with
        nothing to name (BUILDER-C on esc_rev1.place); the reference is the placed board without the run's copper."""
        amps = {"nets": {"+5V": {"amps": 10.0}}}
        # thermal reliefs (the fixture's zones join their pads solid): gap 0.5 mm, four spokes of 0.5 mm
        zones = [zone_text("+5V", "F.Cu", rect(108.5, 102.0, 119.0, 106.5), "pour_front").replace(
            "(connect_pads yes", "(connect_pads")]
        ends = [("+5V", (110.0, 104.25))]
        feed = [("+5V", "B.Cu", [(106.0, 88.0), (110.0, 104.25)], 1.0)]
        before = self.board("placed_before", zones, ends, feed)
        before_drc = self.judged("placed_b", before)

        def placed(name: str, vias=(), tracks=()) -> dict:
            drawn = self.board(f"{name}_drawn", zones, ends + list(vias), feed + list(tracks))
            board = Board.load(drawn)
            board.move_footprint("C1", x=114.0, y=104.25)        # C1.1 (+5V): 112.5 ... 113.5, 103.6 ... 104.9
            path = self.work / name / "fixture.kicad_pcb"         # pcbx never writes over the board it loaded
            path.parent.mkdir()
            board.save(path, apply_moves=True)                    # KiCad's own code moves the part in the file
            verdict = gate(before, path, self.classes, amps, {}, planes=["In1.Cu"], before_drc=before_drc,
                           after_drc=self.judged(f"{name}_a", path, before), work_dir=self.work / f"gate_{name}")
            verdict["_after"] = path
            return verdict

        def at_the_pad(verdict: dict) -> list:
            return [entry["detail"] for entry in verdict["inherited"]
                    if entry["rule"] == "HR-PWR-01" and "C1.1" in entry["detail"]]

        # (1) the placement, and a ground via of the run far from the pour: the relief is the zone's own - no finding,
        #     and no second fill (nothing of the run lies at the zone)
        alone = placed("placed_alone", vias=[("GND", (125.0, 112.0))])
        self.assertEqual(alone["changes"]["moved_parts"], ["C1"])
        self.assertEqual((status(alone)["HR-PWR-01"], alone["not_judged"]), ("pass", []))
        self.assertEqual(alone["refills_without_vias"], 0)
        self.assertTrue(at_the_pad(alone), alone["inherited"])
        self.assertTrue(all(text.endswith("; the pad came with a part this run placed (no such place on the input, "
                                          "N-025e), and no copper of other nets of this run lies on or beside the "
                                          "outline of the zone: zone of the input") for text in at_the_pad(alone)),
                        at_the_pad(alone))
        # (2) the same placement, and a ground track of the run from above down to the pad: it lies where the upper
        #     spoke of the relief would be - the pad has less copper than on the board the placement left.
        #     (Its via stands 0.35 mm below the place C1.1 had on the input, 112.5 ... 113.5 / 99.35 ... 100.65: the
        #     fixture draws the copper BEFORE KiCad moves the part, and a via that touched the +5V pad there came
        #     back as +5V - pcbnew.LoadBoard gives copper that hangs on no pad of its own net the net of the pad it
        #     touches. Measured 2026-12-02 with the via at y = 100.9: via and track were +5V in the saved board.)
        cut = placed("placed_cut", vias=[("GND", (113.0, 101.3))],
                     tracks=[("GND", "F.Cu", [(113.0, 101.3), (113.0, 103.2)], 0.2)])
        self.assertEqual(sorted({item.net for item in Board.load(cut["_after"]).tracks if item.layer == "F.Cu"}),
                         ["GND"])                                         # the fixture is what it says
        self.assertEqual(cut["refills_without_vias"], 1)                  # ONE fill: the placed board without the run's copper
        self.assertEqual(broken(cut), ["HR-PWR-01"])
        entry = cut["breaks"][0]
        ring = [text for text in entry["items"] if text.startswith("+5V fill at pad C1.1 on F.Cu")]
        self.assertEqual(len(ring), 1, entry["items"])
        self.assertRegex(ring[0], r"mm for 10 A, needs \d+\.\d\d\d mm \(zone of the input, the copper that reaches the same "
                                  r"pads was \d\.\d\d\d mm when KiCad fills the placed board without the run's copper \(the "
                                  r"pad came with a part this run placed: no such place on the input, N-025e\): narrower "
                                  r"now; squeezed by track of GND at \(113\.00, 102\.25\)")
        board = Board.load(cut["_after"])
        track = [str(item.uuid) for item in board.tracks if item.net == "GND"]
        self.assertEqual((entry["nets"], entry["squeezed"]), (["GND"], ["+5V"]))
        self.assertTrue(set(track) <= set(entry["uuids"]), (track, entry["uuids"]))
        # (3) a ground track of the run in the pour that touches no spoke: one fill, the pad has what it had - inherited
        beside = placed("placed_beside", vias=[("GND", (117.0, 100.9))],
                        tracks=[("GND", "F.Cu", [(117.0, 100.9), (117.0, 103.0)], 0.2)])
        self.assertEqual(beside["refills_without_vias"], 1)
        self.assertEqual((status(beside)["HR-PWR-01"], beside["not_judged"]), ("pass", []))
        self.assertTrue(at_the_pad(beside), beside["inherited"])
        self.assertTrue(any("when KiCad fills the placed board without the run's copper (the pad came with a part this "
                            "run placed: no such place on the input, N-025e): zone of the input" in text
                            for text in at_the_pad(beside)), at_the_pad(beside))

    # ------------------------------------------------------------------ N-025b: each neck at its own place
    def test_n_025b_a_narrow_thermal_relief_elsewhere_is_no_licence_for_a_squeezed_neck(self):
        # The +5V pour on the back also holds the through-hole pad J1.1, by a thermal relief with spokes of 0.3 mm:
        # on the input that spoke is the smallest neck of the net as a share of its width (0.3 of 1.194 mm). The run
        # lays a ground track into the neck between the two fields and leaves about 0.5 mm of 2.4 mm - a LARGER
        # share than the spoke. With one number per net (the smallest neck of the net on the input) the squeezed
        # neck was "no narrower than the net was" and passed.
        outline = self.dumbbell(2.4) + [(110, 102), (107.6, 102), (107.6, 90.5), (103, 90.5), (103, 85), (109.6, 85),
                                        (109.6, 100)]
        relief = zone_text("+5V", "B.Cu", outline, "pour_5v").replace("(connect_pads yes", "(connect_pads").replace(
            "(thermal_bridge_width 0.5)", "(thermal_bridge_width 0.3)")
        before = self.board("relief_before", [relief], self.ENDS, self.FEED)
        after = self.board("relief_after", [relief], self.ENDS + [("GND", (118.0, 99.0))],
                           self.FEED + [("GND", "B.Cu", [(118.0, 99.0), (118.0, 103.4)], 0.2)])
        verdict = gate(before, after, self.classes, self.AMPS, {}, planes=["In1.Cu"],
                       before_drc=self.judged("relief_b", before), after_drc=self.judged("relief_a", after, before),
                       work_dir=self.work / "gate_relief")
        self.assertEqual(broken(verdict), ["HR-PWR-01"])
        entry = verdict["breaks"][0]
        self.assertEqual(entry["findings"], 1, entry["items"])
        self.assertRegex(entry["items"][0],
                         r"^\+5V neck in the fill towards .* on B\.Cu at \(\d+\.\d+, \d+\.\d+\): 0\.[3-6]\d\d mm for "
                         r"3 A, needs 1\.194 mm \(zone of the input, the widest way between the same pads was at least \d+\.\d\d\d mm on the input: narrower "
                         r"now; squeezed by track of GND at \(118\.00, 101\.20\)\)$")
        board = Board.load(after)
        self.assertEqual((entry["nets"], entry["uuids"]),
                         (["GND"], [str(item.uuid) for item in board.tracks if item.net == "GND"]))
        # the thermal relief is as narrow as it was at ITS place: inherited, with its width on the input
        inherited = [item["detail"] for item in verdict["inherited"] if item["rule"] == "HR-PWR-01"]
        spokes = [text for text in inherited if "neck in the fill towards pad J1.1" in text]
        self.assertEqual(len(spokes), 1, inherited)
        self.assertRegex(spokes[0], r": 0\.[23]\d\d mm for 3 A, needs 1\.194 mm; the widest way between the same "
                                    r"pads was 0\.[23]\d\d mm on the input: zone of the input$")
        squeezed = float(entry["items"][0].split(": ")[1].split(" mm")[0])
        spoke = float(spokes[0].split(": ")[1].split(" mm")[0])
        self.assertGreater(squeezed, spoke + 0.05)       # the squeezed neck is the wider of the two: the old licence
        self.assertEqual(status(verdict)["HR-OUT-03"], "pass")           # KiCad's DRC sees nothing

    def test_n_025b_a_pour_that_joined_nothing_on_the_input_is_no_licence(self):
        # the input: both vias stand in the pour, but only C1.1 is tied to its via - the pour joins nothing that
        # carries a current, it has no neck at all. The run lays the track from U1.3 to the other via, and a ground
        # track into the way between the two. With one number per net there was nothing to compare with, and every
        # neck of the result was inherited.
        zones = [zone_text("+5V", "B.Cu", self.dumbbell(2.4), "pour_5v")]
        before = self.board("alone_before", zones, self.ENDS, self.FEED[:1])
        after = self.board("alone_after", zones, self.ENDS + [("GND", (118.0, 99.0))],
                           self.FEED + [("GND", "B.Cu", [(118.0, 99.0), (118.0, 103.4)], 0.2)])
        verdict = gate(before, after, self.classes, self.AMPS, {}, planes=["In1.Cu"],
                       before_drc=self.judged("alone_b", before), after_drc=self.judged("alone_a", after, before),
                       work_dir=self.work / "gate_alone")
        self.assertEqual(broken(verdict), ["HR-PWR-01"])
        entry = verdict["breaks"][0]
        self.assertEqual(entry["findings"], 1, entry["items"])
        self.assertRegex(entry["items"][0],
                         r"^\+5V neck in the fill towards .* on B\.Cu at \(\d+\.\d+, \d+\.\d+\): 0\.[3-6]\d\d mm for "
                         r"3 A, needs 1\.194 mm \(zone of the input, the widest way between the same pads was at least \d+\.\d\d\d mm on the input: narrower "
                         r"now; squeezed by track of GND at \(118\.00, 101\.20\)\)$")
        board = Board.load(after)
        self.assertEqual((entry["nets"], entry["uuids"]),
                         (["GND"], [str(item.uuid) for item in board.tracks if item.net == "GND"]))

    # ------------------------------------------------------------------ N-011c: a manual spoke
    def test_n_011c_a_manual_spoke_is_counted_by_kicad_and_is_no_conductor_of_the_net(self):
        # A +5V pour on the back that holds the through-hole pad J1.1 in its lower left corner: of the four spokes
        # KiCad draws at 45 degrees from a round pad only the one up and to the right lands on fill - a starved
        # thermal relief (the board's rule wants two), on the input already. J1.1 hangs on the pour alone; a via in
        # the pour is tied to C1.1.
        corner = [(105.4, 84.0), (116, 84.0), (116, 88.6), (105.4, 88.6)]
        relief = zone_text("+5V", "B.Cu", corner, "pour_5v").replace("(connect_pads yes", "(connect_pads")
        vias = [("+5V", (113.0, 88.0))]
        tie = [("+5V", "F.Cu", [(113.0, 88.0), (113.0, 100.0)], 1.0)]
        before = self.board("spoke_before", [relief], vias, tie)
        before_drc = self.judged("spoke_b", before)
        self.assertEqual(before_drc["errors_by_type"].get("starved_thermal", 0), 1)
        # (1) the run lays a track of 0.4 mm from the middle of the pad straight to the right onto the fill: 2.4 mm
        # long, 1.2 mm of it outside the pad (thermal gap 0.5 mm + 2.0 mm are allowed)
        short = self.board("spoke_short", [relief], vias, tie + [("+5V", "B.Cu", [(106.0, 88.0), (108.4, 88.0)], 0.4)])
        short_drc = self.judged("spoke_s", short, before)
        self.assertEqual(short_drc["errors_by_type"].get("starved_thermal", 0), 0)       # KiCad counts it as a spoke
        verdict = gate(before, short, self.classes, self.AMPS, {}, planes=["In1.Cu"], before_drc=before_drc,
                       after_drc=short_drc, work_dir=self.work / "gate_spoke_short")
        self.assertTrue(verdict["ok"], verdict["breaks"])
        self.assertIn("1 manual spoke(s) of this run judged with the spokes the pour gives their pads (N-011c)",
                      detail(verdict, "HR-PWR-01"))
        # the pad's 3 A against the pour's spoke and the track together: more copper than on the input - inherited
        inherited = [item["detail"] for item in verdict["inherited"] if item["rule"] == "HR-PWR-01"]
        at_the_pad = [text for text in inherited if text.startswith("+5V fill at pad J1.1")]
        self.assertEqual(len(at_the_pad), 1, inherited)
        self.assertRegex(at_the_pad[0], r": 0\.[89]\d\d mm with 1 manual spoke\(s\) of the pad \(N-011c\) for 3 A, needs "
                                        r"1\.194 mm; the copper that reaches the same pads was 0\.[45]\d\d mm on the "
                                        r"input: zone of the input$")
        # (2) the same track 6 mm long, to a far part of the pour: it lies in parallel with the pour - a conductor
        # of the net, asked for the net's current as before (KiCad counts it as a spoke all the same)
        far = self.board("spoke_far", [relief], vias, tie + [("+5V", "B.Cu", [(106.0, 88.0), (112.0, 87.0)], 0.4)])
        far_drc = self.judged("spoke_f", far, before)
        self.assertEqual(far_drc["errors_by_type"].get("starved_thermal", 0), 0)
        refused = gate(before, far, self.classes, self.AMPS, {}, planes=["In1.Cu"], before_drc=before_drc,
                       after_drc=far_drc, work_dir=self.work / "gate_spoke_far")
        self.assertEqual(broken(refused), ["HR-PWR-01"])
        self.assertRegex(refused["breaks"][0]["items"][0],
                         r"^\+5V on B\.Cu at \(109\.00, 87\.50\): 0\.400 mm for 3 A \(mesh\), needs 1\.194 mm$")
        self.assertEqual(refused["breaks"][0]["findings"], 1, refused["breaks"][0]["items"])

    def test_n_023_a_track_of_another_net_in_a_region_breaks(self):
        # a ground track on In3 from the through-hole pad J1.2 into the +5V region beside it
        zones = [zone_text("+5V", "In3.Cu", [(107.5, 90), (113, 90), (113, 96), (107.5, 96)], "rail_5v")]
        before = self.board("track_before", zones, [])
        after = self.board("track_after", zones, [], [("GND", "In3.Cu", [(106.0, 93.0), (110.0, 93.0)], 0.2)])
        verdict = gate(before, after, self.classes, self.AMPS, {}, planes=["In1.Cu"],
                       before_drc=self.judged("track_b", before), after_drc=self.judged("track_a", after, before))
        self.assertEqual(broken(verdict), ["HR-SI-08"])
        self.assertIn("region +5V @ In3.Cu: 1 track(s) of other nets laid in its fill (track of GND at (108.00, 93.00))",
                      detail(verdict, "HR-SI-08"))
        entry = verdict["breaks"][0]
        laid = [str(item.uuid) for item in Board.load(after).tracks if item.layer == "In3.Cu"]
        self.assertEqual((entry["nets"], entry["uuids"]), (["GND"], laid))
        self.assertEqual(verdict["literal_rule"]["by_region"], {"+5V @ In3.Cu": {"vias": 0, "tracks": 1}})

    # ------------------------------------------------------------------ N-023f "no cut", N-023g "a plane stays a plane"
    def test_n_023f_a_fence_of_vias_that_cuts_a_part_off_a_region_breaks(self):
        # +5V on In3 holds the through-hole pad J1.1. A fence of 22 ground vias, antipad to antipad, across the
        # region: KiCad's fill DELETES the part behind the fence, which holds no pad of the net. The region is
        # still "one piece", lost no pad and no via, and KiCad's DRC has nothing to say - only the copper that is
        # gone tells (CHECKER-B's measurement on synth_led_6layer, 2026-12-01 11:20).
        zones = [zone_text("+5V", "In3.Cu", [(102, 84), (126, 84), (126, 106), (102, 106)], "rail_5v")]
        fence = [("GND", (110.0, 84.5 + step)) for step in range(22)]
        before = self.board("fence_before", zones, [])
        after = self.board("fence_after", zones, fence)
        verdict = gate(before, after, self.classes, self.AMPS, {}, planes=["In1.Cu"],
                       before_drc=self.judged("fence_b", before), after_drc=self.judged("fence_a", after, before),
                       work_dir=self.work / "gate_fence")
        self.assertEqual(broken(verdict), ["HR-SI-08"])
        entry = verdict["breaks"][0]
        self.assertEqual(entry["findings"], 1)
        self.assertRegex(entry["items"][0], r"^region \+5V @ In3\.Cu: cut - 3\d\d\.\d\d mm2 of its fill is gone outside "
                                            r"the antipads of the run's vias of other nets \(fill 52\d\.\d\d -> "
                                            r"16\d\.\d\d mm2; \d+ part\(s\), the largest 3\d\d\.\d\d mm2 at ")
        self.assertIn("a via takes its antipad and nothing more (N-023f)", entry["items"][0])
        fresh = sorted(str(item.uuid) for item in Board.load(after).vias)
        self.assertEqual((entry["nets"], entry["uuids"], len(fresh)), (["GND"], fresh, 22))       # the fence is named
        # points (1) to (4) of N-023 see nothing: one piece, no island, no pad and no via lost, no DRC error
        changed = {item["region"]: item for item in verdict["regions_changed"]}
        region = changed["+5V @ In3.Cu"]
        self.assertEqual((region["pieces"], region["islands"], region["pads_lost"], region["vias_lost"],
                          region["blocking"]), ([1, 1], [0, 0], [], [], False))
        self.assertEqual((status(verdict)["HR-OUT-02"], status(verdict)["HR-OUT-03"]), ("pass", "pass"))
        cuts = verdict["zone_cuts"]
        self.assertEqual((cuts["zones_compared"], cuts["cut"], cuts["tolerance_mm2"]), (2, 1, 0.1))
        by_zone = {item["zone"]: item for item in cuts["listed"]}
        self.assertEqual(by_zone["region +5V @ In3.Cu"]["verdict"], "cut")
        self.assertGreater(by_zone["region +5V @ In3.Cu"]["outside_the_antipads_mm2"], 300.0)
        # the same 22 vias only slot the +3V3 plane of In2: what it lost are their antipads - no cut
        plane = by_zone["plane +3V3 @ In2.Cu"]
        self.assertEqual((plane["verdict"], plane["outside_the_antipads_mm2"], plane["vias_of_other_nets_of_this_run"]),
                         ("no cut", 0.0, 22))
        self.assertGreater(plane["lost_mm2"], 15.0)
        # ground vias take nothing from the ground plane
        self.assertEqual((verdict["ground_planes"]["kept"], verdict["ground_planes"]["lost"]), (["In1.Cu"], []))

    def test_n_023f_a_fence_across_a_board_wide_plane_breaks_as_well(self):
        # +5V over the whole of In3 - a plane - and the fence right across the board at x = 130: the plane keeps
        # the side of its pad J1.1 and loses the other half; one piece, no pad lost (N-023a alone would pass it)
        zones = [zone_text("+5V", "In3.Cu", [(101, 81), (159, 81), (159, 124), (101, 124)], "plane_5v")]
        fence = [("GND", (130.0, 81.5 + step)) for step in range(43)]
        before = self.board("across_before", zones, [])
        after = self.board("across_after", zones, fence)
        verdict = gate(before, after, self.classes, self.AMPS, {}, planes=["In1.Cu"],
                       before_drc=self.judged("across_b", before), after_drc=self.judged("across_a", after, before),
                       work_dir=self.work / "gate_across")
        self.assertEqual(broken(verdict), ["HR-SI-08"])
        items = verdict["breaks"][0]["items"]
        self.assertEqual(len([text for text in items if text.startswith("plane +5V @ In3.Cu: cut - ")]), 1)
        changed = {item["region"]: item for item in verdict["regions_changed"]}
        plane = changed["+5V @ In3.Cu"]
        self.assertEqual((plane["kind"], plane["pieces"], plane["pads_lost"], plane["blocking"]), ("plane", [1, 1], [], False))
        by_zone = {item["zone"]: item for item in verdict["zone_cuts"]["listed"]}
        self.assertEqual(by_zone["plane +5V @ In3.Cu"]["verdict"], "cut")
        self.assertGreater(by_zone["plane +5V @ In3.Cu"]["outside_the_antipads_mm2"], 1000.0)
        self.assertLess(by_zone["plane +5V @ In3.Cu"]["fill_mm2"][1], 0.55 * by_zone["plane +5V @ In3.Cu"]["fill_mm2"][0])
        # the +3V3 plane of In2 holds no pad at all on this board: KiCad keeps both halves - two pieces, point (1)
        self.assertEqual(len([text for text in items if text.startswith("plane +3V3 @ In2.Cu: pieces 1 -> 2")]), 1)

    def test_n_023g_a_ground_plane_cut_in_two_is_no_reference_any_more(self):
        # the same fence, now of +5V vias (tied to the pad J1.1 by a track on the front: no connection opens). They
        # cut the GROUND planes In1 and B; KiCad deletes the half that holds no ground pad. Where the judge inputs
        # have a plane, ground covers 44 % of the outline (91 % in the input): the layers are no reference any more.
        # A new track of a fast net on F.Cu - whose only neighbour is In1 - breaks HR-SI-01.
        classes = dict(self.classes, nets=dict(self.classes["nets"], **{"/BOOT0": {"class": "high_speed"}}))
        start = next(pad for pad in Board.load(G4).fp("R6").pads if pad.net == "/BOOT0").pos
        fence = [("+5V", (130.0, 81.5 + step)) for step in range(43)]
        feed = [("+5V", "F.Cu", [(106.0, 88.0), (106.0, 84.5), (130.0, 84.5)], 0.25),
                ("+5V", "F.Cu", [(130.0, 81.5), (130.0, 123.5)], 0.25)]
        fast = [("/BOOT0", "F.Cu", [tuple(start), (start[0], start[1] + 3.0)], 0.2)]
        before = self.board("ground_before", [], [])
        after = self.board("ground_after", [], fence, feed + fast)
        verdict = gate(before, after, classes, {"nets": {}}, {}, planes=["In1.Cu", "B.Cu"],
                       before_drc=self.judged("ground_b", before), after_drc=self.judged("ground_a", after, before),
                       work_dir=self.work / "gate_ground")
        self.assertEqual(verdict["not_judged"], [])
        self.assertEqual((status(verdict)["HR-OUT-02"], status(verdict)["HR-OUT-03"]), ("pass", "pass"))
        planes = verdict["ground_planes"]
        self.assertEqual((planes["plane_layers"], planes["kept"], planes["lost"]),
                         (["In1.Cu", "B.Cu"], [], ["In1.Cu", "B.Cu"]))
        for layer in ("In1.Cu", "B.Cu"):
            self.assertGreater(planes["measured"][layer]["input"], 0.9)
            self.assertLess(planes["measured"][layer]["result"], 0.5)
        self.assertIn("HR-SI-01", broken(verdict))
        said = detail(verdict, "HR-SI-01")
        self.assertIn("/BOOT0 3.00 mm on F.Cu (the plane beside it is no ground plane in the result) - named: the 43 "
                      "track(s) / via(s) / zone(s) of other nets of this run that take the ground of the plane", said)
        # what is to take off is the fence, not the fast net: the break names its 43 vias
        entry = next(entry for entry in verdict["breaks"] if entry["rule"] == "HR-SI-01")
        fence_ids = sorted(str(item.uuid) for item in Board.load(after).vias)
        self.assertEqual((entry["nets"], entry["uuids"]), (["+5V"], fence_ids))
        self.assertEqual(planes["takers"]["In1.Cu"], {"vias": 43, "tracks": 0, "zones": 0, "nets": ["+5V"]})
        self.assertRegex(said, r"NO GROUND PLANE ANY MORE in the result \(N-023g, 80 % asked\): In1\.Cu: ground over "
                               r"4\d\.\d % of the fillable outline, 9\d\.\d % in the input; B\.Cu: ")
        # point (6) of N-023f measured on the ground of the plane layers: reported with the verdict
        cuts = {item["layer"]: item for item in planes["cuts"]}
        self.assertEqual(sorted(cuts), ["B.Cu", "In1.Cu"])
        self.assertGreater(cuts["In1.Cu"]["outside_the_antipads_mm2"], 1000.0)
        self.assertEqual(cuts["In1.Cu"]["vias_of_other_nets_of_this_run"], 43)
        # without a fast net in the judge inputs the rule has nothing to judge - and still names the loss
        slow = gate(before, after, self.classes, {"nets": {}}, {}, planes=["In1.Cu", "B.Cu"],
                    before_drc=self.judged("ground_b2", before), after_drc=self.judged("ground_a2", after, before),
                    work_dir=self.work / "gate_ground_slow")
        self.assertEqual(status(slow)["HR-SI-01"], "not_applicable")
        self.assertIn("NO GROUND PLANE ANY MORE in the result (N-023g, 80 % asked): In1.Cu", detail(slow, "HR-SI-01"))

    # ------------------------------------------------------------------ N-023m: point (6) piece by piece
    # An UNCONNECTED supply zone (no pad of its net on the layer: every inner supply zone of a stripped input without
    # a through-hole pad) keeps every scrap of its fill - KiCad deletes the padless pieces only when one piece gets a
    # connection. Here: +5V on In3, a field of 6 x 6 mm and a scrap of 1.5 x 1.5 mm joined by a neck of 0.2 mm,
    # which the fill prunes (minimum thickness 0.25 mm): two pieces, neither holds a pad.
    SCRAPS = [(110, 100), (116, 100), (116, 102.9), (120, 102.9), (120, 102.25), (121.5, 102.25), (121.5, 103.75),
              (120, 103.75), (120, 103.1), (116, 103.1), (116, 106), (110, 106)]

    def first_connection(self, name: str, via_at, track) -> dict:
        zones = [zone_text("+5V", "In3.Cu", self.SCRAPS, "rail_5v")]
        before = self.board(f"{name}_before", zones, [])
        after = self.board(f"{name}_after", zones, [("+5V", via_at)], [("+5V", "F.Cu", track, 0.5)])
        verdict = gate(before, after, self.classes, {"nets": {}}, {}, planes=["In1.Cu"],
                       before_drc=self.judged(f"{name}_b", before), after_drc=self.judged(f"{name}_a", after, before),
                       work_dir=self.work / f"gate_{name}")
        verdict["_after"] = after
        return verdict

    def test_n_023m_the_scraps_kicad_deletes_at_the_first_connection_of_a_zone_are_no_cut(self):
        # the first connection of the zone - a via on a track from the pad C1.1 - lands in the field: KiCad deletes
        # the scrap, 2.24 mm2 "lost" with no copper of another net anywhere near (BUILDER-A's measurement on
        # public_motormonster, +12V on In1: four squares of 0.389 mm2 between the pads of U3)
        verdict = self.first_connection("islands", (113.0, 103.0), [(113.0, 100.0), (113.0, 103.0)])
        self.assertTrue(verdict["ok"], verdict["breaks"])
        self.assertEqual(status(verdict)["HR-SI-08"], "pass")
        changed = {item["region"]: item for item in verdict["regions_changed"]}
        self.assertEqual((changed["+5V @ In3.Cu"]["pieces"], changed["+5V @ In3.Cu"]["islands"]), ([2, 1], [2, 0]))
        cuts = verdict["zone_cuts"]
        self.assertEqual((cuts["cut"], cuts["islands_gone"]), (0, 1))
        self.assertAlmostEqual(cuts["islands_gone_mm2"], 2.24, delta=0.05)
        region = next(item for item in cuts["listed"] if item["zone"] == "region +5V @ In3.Cu")
        self.assertEqual((region["verdict"], region["outside_the_antipads_mm2"], region["body_gone"], region["islands_gone"]),
                         ("no cut", 0.0, False, 1))

    def test_n_023m_the_body_of_a_zone_may_not_vanish(self):
        # the same zone, the first connection now in the SCRAP (a via on a track from the pad U1.3): KiCad keeps the
        # scrap and deletes the field - the zone is "one piece" again and holds its only via. The largest piece of
        # the input's fill is gone: a cut, and the run's own copper of the net is named.
        verdict = self.first_connection("body", (120.75, 103.0), [(122.3, 93.0), (122.3, 97.0), (120.75, 97.0), (120.75, 103.0)])
        self.assertEqual(broken(verdict), ["HR-SI-08"])
        entry = verdict["breaks"][0]
        self.assertEqual(entry["findings"], 1)
        self.assertRegex(entry["items"][0], r"^region \+5V @ In3\.Cu: cut - 3\d\.\d\d mm2 of its fill is gone ")
        self.assertIn("the BODY of the zone - its largest piece on the input - is gone (N-023m)", entry["items"][0])
        laid = Board.load(verdict["_after"])
        own = sorted(str(item.uuid) for item in list(laid.vias) + list(laid.tracks))
        self.assertEqual((entry["nets"], entry["uuids"]), (["+5V"], own))
        region = next(item for item in verdict["zone_cuts"]["listed"] if item["zone"] == "region +5V @ In3.Cu")
        self.assertEqual((region["verdict"], region["body_gone"], region["islands_gone"]), ("cut", True, 0))
        self.assertAlmostEqual(region["outside_the_antipads_mm2"], 35.99, delta=0.1)
        self.assertEqual((status(verdict)["HR-OUT-02"], status(verdict)["HR-OUT-03"]), ("pass", "pass"))

    # ------------------------------------------------------------------ N-023n: another zone of the input
    def run_from(self, name: str, before: Path, before_drc: dict, zones, vias, tracks=()) -> dict:
        after = self.board(f"{name}_after", zones, vias, tracks)
        verdict = gate(before, after, self.classes, {"nets": {}}, {}, planes=["In1.Cu"], before_drc=before_drc,
                       after_drc=self.judged(f"{name}_a", after, before), work_dir=self.work / f"gate_{name}")
        verdict["_after"] = after
        return verdict

    def test_n_023n_kicad_takes_a_zone_out_of_a_lower_one_by_its_outline_filled_or_not(self):
        # A +5V region on In3 (priority 1) and over it a +3V3 pour on F.Cu and In3 (priority 2), tied to the pad C2.1
        # on the front: on the stripped input the pour has NO fill on In3 (KiCad deletes it there as an island).
        # MEASURED: its place is out of the +5V region all the same - 202.19 mm2 of 240 on the input and on the
        # result. So the case N-023n was ruled for - the pour "takes its copper out of the region once its net is
        # connected" - does not arise with KiCad 9.0.6 (public_motormonster: +12V has 0.000 mm2 of input fill inside
        # the outlines of the phase zones), and the note was withdrawn (D-159). This is the record of what KiCad does.
        rail = zone_text("+5V", "In3.Cu", [(110, 96), (130, 96), (130, 108), (110, 108)], "rail_5v", priority=1)
        pour = on_two_layers(zone_text("+3V3", "In3.Cu", [(123, 98), (128.5, 98), (128.5, 104), (123, 104)],
                                       "pour_3v3", priority=2))
        first = [("+3V3", (125.5, 102.5))]
        before = self.board("n_before", [rail, pour], [])
        before_drc = self.judged("n_b", before)
        filled = {zone.name: zone for zone in Board.load(before_drc["filled_board"]).copper_zones if zone.name}
        self.assertEqual(filled["pour_3v3"].pieces("In3.Cu"), 0)
        self.assertAlmostEqual(filled["rail_5v"].filled_area("In3.Cu"), 202.19, delta=0.5)      # not 240
        # (1) the first via of +3V3 in its pour: the pour comes up as one piece, the region loses nothing
        verdict = self.run_from("n_zone", before, before_drc, [rail, pour], first)
        self.assertTrue(verdict["ok"], verdict["breaks"])
        changed = {item["region"]: item for item in verdict["regions_changed"]}
        self.assertNotIn("+5V @ In3.Cu", changed)                        # not a square millimetre moved
        self.assertEqual((changed["+3V3 @ In3.Cu"]["pieces"], changed["+3V3 @ In3.Cu"]["no_fill_on_the_input"]), ([0, 1], True))
        self.assertEqual(verdict["refills_without_vias"], 0)
        # (2) with a track of +3V3 on In3 inside its pour: no track in the region's fill - the region has no fill there
        inside = self.run_from("n_inside", before, before_drc, [rail, pour], first,
                               [("+3V3", "In3.Cu", [(125.5, 102.5), (125.5, 99.5)], 0.2)])
        self.assertTrue(inside["ok"], inside["breaks"])
        self.assertEqual(inside["literal_rule"]["tracks"], 0)
        # (3) the track leaves its pour and runs 4 mm into the region: a track in the fill, and what its clearance
        # takes is a cut (N-023i)
        leaves = self.run_from("n_leaves", before, before_drc, [rail, pour], first,
                               [("+3V3", "In3.Cu", [(125.5, 102.5), (119.0, 102.5)], 0.2)])
        self.assertEqual(broken(leaves), ["HR-SI-08"])
        items = leaves["breaks"][0]["items"]
        self.assertEqual(items[0], "region +5V @ In3.Cu: 1 track(s) of other nets laid in its fill "
                                   "(track of +3V3 at (122.25, 102.50))")
        self.assertRegex(items[1], r"^region \+5V @ In3\.Cu: cut - 2\.\d\d mm2 of its fill is gone ")
        # (4) the same pour as a zone THE RUN creates: it takes 36 mm2 out of the region - a cut, the zone is named
        alone = self.board("n_alone_before", [rail], [])
        created = self.run_from("n_created", alone, self.judged("n_alone_b", alone), [rail, pour], first)
        self.assertEqual(broken(created), ["HR-SI-08"])
        entry = created["breaks"][0]
        self.assertRegex(entry["items"][0], r"^region \+5V @ In3\.Cu: cut - 36\.\d\d mm2 of its fill is gone ")
        laid = Board.load(created["_after"])
        named = sorted([str(item.uuid) for item in laid.vias]
                       + [str(zone.uuid) for zone in laid.copper_zones if zone.name == "pour_3v3"])
        self.assertEqual((entry["nets"], sorted(entry["uuids"])), (["+3V3"], named))

    # ------------------------------------------------------------------ N-023o: a zone without fill on the input
    # +5V on F.Cu and In3, 16 x 9 mm, tied to the pad C1.1 on the front: no fill on In3 on the stripped input.
    FIELD = [(110, 97), (126, 97), (126, 106), (110, 106)]
    TIE = [("+5V", (112.0, 103.5))]                                      # the run's first via of +5V in the zone

    def test_n_023o_a_zone_without_fill_on_the_input_comes_up_as_one_piece(self):
        field = on_two_layers(zone_text("+5V", "In3.Cu", self.FIELD, "pour_5v"))
        before = self.board("o_before", [field], [])
        before_drc = self.judged("o_b", before)
        self.assertEqual(next(zone for zone in Board.load(before_drc["filled_board"]).copper_zones
                              if zone.name == "pour_5v").pieces("In3.Cu"), 0)
        # (1) the first via of its net: 0 -> 1 piece is no break, and nothing is filled a second time
        verdict = self.run_from("o_one", before, before_drc, [field], self.TIE)
        self.assertTrue(verdict["ok"], verdict["breaks"])
        region = next(item for item in verdict["regions_changed"] if item["region"] == "+5V @ In3.Cu")
        self.assertEqual((region["pieces"], region["no_fill_on_the_input"], region["blocking"]), ([0, 1], True, False))
        self.assertTrue(region["compared_with"].startswith("nothing: no copper of other nets of this run"))
        self.assertEqual(verdict["refills_without_vias"], 0)
        listed = verdict["zone_cuts"]["without_fill_on_the_input"]
        self.assertEqual(listed, [{"zone": "region +5V @ In3.Cu", "pieces_on_the_result": [1],
                                   "copper_of_other_nets_of_this_run_at_its_outline": {"vias": 0, "tracks": 0, "zones": 0},
                                   "filled_again_without_it": False}])
        # (2) with one ground via in the middle of it: KiCad fills the result again without that via - the zone's
        # own via stays, it is its only tie - and the zone lost the antipad and nothing more
        passing = self.run_from("o_via", before, before_drc, [field], self.TIE + [("GND", (119.0, 101.5))])
        self.assertTrue(passing["ok"], passing["breaks"])
        self.assertEqual(passing["refills_without_vias"], 1)
        record = next(item for item in passing["zone_cuts"]["listed"] if item["zone"] == "region +5V @ In3.Cu")
        self.assertEqual((record["verdict"], record["outside_the_antipads_mm2"]), ("no cut", 0.0))
        self.assertAlmostEqual(record["lost_mm2"], 0.79, delta=0.05)
        self.assertAlmostEqual(record["fill_mm2"][0], 143.98, delta=0.2)                 # the fill without the via
        self.assertTrue(record["before"].startswith("KiCad's fill of the result without the run's copper of other nets"))
        # (3) a fence of nine ground vias across it: the part behind the fence is deleted - still a cut
        fence = [("GND", (119.0, 97.5 + step)) for step in range(9)]
        fenced = self.run_from("o_fence", before, before_drc, [field], self.TIE + fence)
        self.assertEqual(broken(fenced), ["HR-SI-08"])
        entry = fenced["breaks"][0]
        self.assertEqual(entry["findings"], 1)
        self.assertRegex(entry["items"][0], r"^region \+5V @ In3\.Cu: cut - 5\d\.\d\d mm2 of its fill is gone outside the "
                                            r"antipads of the run's vias of other nets \(fill 143\.\d\d -> 77\.\d\d mm2; 1 part")
        self.assertIn("the zone has no fill on the input: compared with KiCad's fill of the result without the run's "
                      "copper of other nets (N-023o)", entry["items"][0])
        fresh = sorted(str(item.uuid) for item in Board.load(fenced["_after"]).vias if item.net == "GND")
        self.assertEqual((entry["nets"], sorted(entry["uuids"]), len(fresh)), (["GND"], fresh, 9))
        self.assertEqual(fenced["refills_without_vias"], 1)
        changed = next(item for item in fenced["regions_changed"] if item["region"] == "+5V @ In3.Cu")
        self.assertEqual((changed["pieces"], changed["pads_lost"], changed["vias_lost"]), ([0, 1], [], []))

    def test_n_023o_two_pieces_break_as_for_a_new_zone(self):
        # the same zone drawn as two fields joined by a neck of 0.2 mm, which the fill prunes; each field gets a via
        # of +5V (the right one hangs on the pad U1.3 by a track on the front). 0 -> 2 pieces: a break, and the via
        # that ties the smaller piece on is named
        outline = [(110, 97), (116, 97), (116, 102.9), (120, 102.9), (120, 97), (125, 97), (125, 106), (120, 106),
                   (120, 103.1), (116, 103.1), (116, 106), (110, 106)]
        fields = on_two_layers(zone_text("+5V", "In3.Cu", outline, "pour_5v"))
        before = self.board("o2_before", [fields], [])
        verdict = self.run_from("o2", before, self.judged("o2_b", before), [fields],
                                [("+5V", (113.0, 103.0)), ("+5V", (123.0, 103.0))],
                                [("+5V", "F.Cu", [(123.0, 103.0), (123.0, 96.0), (122.3, 96.0), (122.3, 93.0)], 0.5)])
        self.assertEqual(broken(verdict), ["HR-SI-08"])
        entry = verdict["breaks"][0]
        self.assertEqual(entry["items"], ["region +5V @ In3.Cu: no fill on the input and 2 pieces on the result: a zone "
                                          "without a 'before' comes up as one piece (N-023o)"])
        smaller = [str(item.uuid) for item in Board.load(verdict["_after"]).vias if item.x > 120.0]
        self.assertEqual((entry["nets"], entry["uuids"]), (["+5V"], smaller))
        self.assertEqual(verdict["refills_without_vias"], 0)

    # ------------------------------------------------------------------ N-023q: the land of a zone's own via
    def test_n_023q_the_land_of_a_zones_own_via_in_the_hole_of_another_zone_is_no_piece(self):
        # A +5V region on In3 (priority 1, holds the pad J1.1) and over it a +3V3 pour (priority 2). KiCad takes the
        # pour out of the region by the pour's FILL, grown by the clearance; the fill keeps a hole round a +5V via
        # that passes it (land + clearance), and the region fills what the clearance leaves of that hole: the via's
        # land. MEASURED: +5V 1 piece 624.92 mm2 -> 2 pieces 625.19 mm2, the second 0.274 mm2 under the via, none
        # of it fill before. It is no piece of the rail.
        rail = zone_text("+5V", "In3.Cu", [(102, 84), (130, 84), (130, 108), (102, 108)], "rail_5v", priority=1)
        pour = zone_text("+3V3", "In3.Cu", [(123, 98), (128.5, 98), (128.5, 104), (123, 104)], "pour_3v3", priority=2)
        before = self.board("q_before", [rail, pour], [])
        before_drc = self.judged("q_b", before)
        through = [("+5V", (125.5, 102.5))]
        # (1) the via tied to the pad C1.1 by a track on the front
        tied = self.run_from("q_tied", before, before_drc, [rail, pour], through,
                             [("+5V", "F.Cu", [(113.0, 100.0), (113.0, 102.5), (125.5, 102.5)], 0.25)])
        self.assertTrue(tied["ok"], tied["breaks"])
        filled = next(zone for zone in Board.load(self.work / "drc_q_tied_a" / "filled" / "fixture.kicad_pcb").copper_zones
                      if zone.name == "rail_5v")
        self.assertEqual(filled.pieces("In3.Cu"), 2)                     # KiCad's fill has the two pieces
        entry = next(item for item in tied["regions_changed"] if item["region"] == "+5V @ In3.Cu")
        self.assertEqual((entry["pieces"], entry["lands_alone"], entry["blocking"]), ([1, 1], [0, 1], False))
        self.assertAlmostEqual(entry["lands_alone_mm2"][1], 0.274, delta=0.02)
        self.assertEqual(tied["zone_cuts"]["lands_alone"],
                         {"region +5V @ In3.Cu": {"pieces": 1, "mm2": entry["lands_alone_mm2"][1],
                                                  "of_them_copper_the_zone_had": 0}})
        self.assertIn("1 land(s) of a zone's own vias or pads in the hole of another zone are no piece of it (N-023q)",
                      detail(tied, "HR-SI-08"))
        # the pour: one via of another net passes it and takes its antipad, nothing more
        self.assertEqual(tied["vias_through_zones"].get("region +3V3 @ In3.Cu"), 1)
        # (2) the same via NOT tied to a pad: KiCad deletes the piece as an island - nothing is left to count
        loose = self.run_from("q_loose", before, before_drc, [rail, pour], through)
        self.assertEqual(status(loose)["HR-SI-08"], "pass")
        self.assertEqual(loose["zone_cuts"]["lands_alone"], {})
        self.assertNotIn("+5V @ In3.Cu", {item["region"] for item in loose["regions_changed"]})

    def test_n_023q_a_dormant_part_of_a_zone_that_the_run_ties_is_a_second_piece(self):
        # +5V on In3 drawn as two fields joined by a neck of 0.2 mm, which the fill prunes. The left field holds the
        # pad J1.1; the right one is an island on the stripped input and KiCad deletes it there. The run ties the
        # right field with a via on a track from the pad U1.3: copper the zone did not have, held by its own via -
        # but no land: 60 mm2 of rail. The rail is in two pieces, and that stays a break.
        outline = [(102, 84), (110, 84), (110, 87.9), (118, 87.9), (118, 84), (126, 84), (126, 92), (118, 92),
                   (118, 88.1), (110, 88.1), (110, 92), (102, 92)]
        zones = [zone_text("+5V", "In3.Cu", outline, "rail_5v")]
        before = self.board("dormant_before", zones, [])
        before_drc = self.judged("dormant_b", before)
        self.assertEqual(next(zone for zone in Board.load(before_drc["filled_board"]).copper_zones
                              if zone.name == "rail_5v").pieces("In3.Cu"), 1)
        verdict = self.run_from("dormant", before, before_drc, zones, [("+5V", (124.5, 89.0))],
                                [("+5V", "F.Cu", [(122.3, 93.0), (124.5, 93.0), (124.5, 89.0)], 0.25)])
        self.assertEqual(broken(verdict), ["HR-SI-08"])
        self.assertEqual(verdict["breaks"][0]["items"], ["region +5V @ In3.Cu: pieces 1 -> 2"])
        self.assertEqual(verdict["zone_cuts"]["lands_alone"], {})
        entry = next(item for item in verdict["regions_changed"] if item["region"] == "+5V @ In3.Cu")
        self.assertGreater(entry["area_mm2"][1] - entry["area_mm2"][0], 50.0)

    # ------------------------------------------------------------------ point (6): the tolerance per connected part
    def test_pockets_between_antipads_are_reported_and_a_part_above_the_tolerance_is_a_cut(self):
        # +5V on In3 holds the pad J1.1; the +3V3 plane of In2 is tied to the pad C3.1 in the input already (so that
        # KiCad deletes islands there as well). Four ground vias on the corners of a square of 1.2 mm close a pocket
        # in: the webs between their antipads are below the minimum thickness, KiCad prunes them and deletes the
        # island. Outside the antipads grown by the minimum thickness 0.04 mm2 of each pocket is left. Three such
        # squares: 0.12 mm2 together - more than the tolerance as a sum, no part above it. (Measured on
        # video_4layer, K-217: 10 such pockets on 681 vias through a plane, six of them at most 0.1 mm2.)
        rail = [zone_text("+5V", "In3.Cu", [(102, 84), (126, 84), (126, 106), (102, 106)], "rail_5v")]
        tie, link = [("+3V3", (135.0, 85.0))], [("+3V3", "F.Cu", [(135.0, 88.0), (135.0, 85.0)], 0.5)]

        def square(x, y):
            return [("GND", (x + dx, y + dy)) for dx in (-0.6, 0.6) for dy in (-0.6, 0.6)]

        before = self.board("pockets_before", rail, tie, link)
        before_drc = self.judged("pockets_b", before)
        verdict = self.run_from("pockets", before, before_drc, rail,
                                tie + square(119.0, 99.0) + square(119.0, 103.0) + square(109.5, 100.0), link)
        self.assertTrue(verdict["ok"], verdict["breaks"])
        cuts = verdict["zone_cuts"]
        self.assertEqual((cuts["cut"], cuts["pockets"], cuts["tolerance_is"]), (0, 3, "per connected part"))
        self.assertAlmostEqual(cuts["pockets_mm2"], 0.124, delta=0.02)
        self.assertGreater(cuts["pockets_mm2"], cuts["tolerance_mm2"])   # as a sum it would have been a cut
        region = next(item for item in cuts["listed"] if item["zone"] == "region +5V @ In3.Cu")
        self.assertEqual((region["verdict"], region["pockets"], region["in_parts_above_the_tolerance_mm2"]), ("no cut", 3, 0.0))
        self.assertAlmostEqual(region["outside_the_antipads_mm2"], region["pockets_mm2"], delta=0.001)
        # eight vias round a square of 2.4 mm close in a pocket of which 1.20 mm2 lies outside the antipads: a cut
        ring = [("GND", (112.0 + dx, 88.0 + dy)) for dx in (-1.2, 0.0, 1.2) for dy in (-1.2, 0.0, 1.2) if dx or dy]
        closed = self.run_from("ring", before, before_drc, rail, tie + ring, link)
        self.assertEqual(broken(closed), ["HR-SI-08"])
        entry = closed["breaks"][0]
        texts = sorted(text.split(" of its fill")[0] for text in entry["items"])
        self.assertEqual(len(texts), 2)
        self.assertRegex(texts[0], r"^plane \+3V3 @ In2\.Cu: cut - 0\.6\d mm2$")
        self.assertRegex(texts[1], r"^region \+5V @ In3\.Cu: cut - 1\.[12]\d mm2$")
        fresh = sorted(str(item.uuid) for item in Board.load(closed["_after"]).vias if item.net == "GND")
        self.assertEqual((entry["nets"], sorted(entry["uuids"]), len(fresh)), (["GND"], fresh, 8))


@unittest.skipIf(QUICK, "starts KiCad on video_4layer (about 90 s)")
class CappedListOnVideo4Layer(unittest.TestCase):
    """N-018 on the board that showed it: KiCad lists 499 of the 1345 open connections of the unrouted
    video_4layer. A run that closes connections lets nets appear in the list that the cut-off list of the input
    never named - by the lists alone they "became open" (52 nets looked worse to a gate, 2026-12-01 08:58)."""

    def test_n_018_the_unrouted_input_against_a_partly_routed_copy_opens_nothing(self):
        manifest = json.loads((ROOT / "bench" / "manifest.json").read_text(encoding="utf-8"))
        rows = manifest["rows"] if isinstance(manifest, dict) else manifest
        row = next(entry for entry in rows if entry["id"] == "video_4layer.route")
        before, human = ROOT / row["input"], ROOT / row["reference"]
        with Work() as work:
            board = Board.load(human)
            nets = sorted({item.net for item in board.tracks if item.net})
            keep = set(nets[: int(len(nets) * 0.4)])                     # 40 % of the routed nets stay routed
            for item in [item for item in list(board.tracks) + list(board.vias) if item.net not in keep]:
                board.remove(item)
            (work / "after").mkdir()
            after = board.save(work / "after" / before.name)
            before_drc = drc.run(before, parity=False, work_dir=work / "drc_before")
            after_drc = drc.run(after, parity=False, work_dir=work / "drc_after", context_of=before)
            # both lists stand at the cap
            self.assertEqual((before_drc["unconnected"], after_drc["unconnected"]), (499, 499))
            self.assertTrue(before_drc["capped"]["unconnected"] and after_drc["capped"]["unconnected"])
            # the lists as they are: nets that only moved into the list look worse
            listed = regress.compare_opens(regress.opens_of(before_drc), regress.opens_of(after_drc))
            self.assertGreater(len(listed["new_open_nets"]), 5)
            # counted from the copper of the two filled boards nothing is worse, and the gate says so
            counted = regress.compare_opens(before_drc, after_drc)
            self.assertEqual(counted["new_open_nets"], [])
            self.assertTrue(counted["reliable"])
            self.assertEqual(counted["total_before"], 1345)                # KiCad's own connectivity counts 1345
            self.assertLess(counted["total_after"], counted["total_before"])
            verdict = gate(before, after, None, None, {}, before_drc=before_drc, after_drc=after_drc)
            self.assertEqual(status(verdict)["HR-OUT-02"], "pass")
            self.assertEqual(verdict["new_open_nets"], [])
            self.assertEqual(len(verdict["closed_nets"]), len(keep))
            self.assertIn("counted from the copper itself", detail(verdict, "HR-OUT-02"))
            self.assertIn("1345 ->", detail(verdict, "HR-OUT-02"))


@unittest.skipIf(QUICK, "starts KiCad on the H743 three times (about 3 min)")
class HumanH743AsARun(unittest.TestCase):
    """N-023d: "Apply the same rule to every board and to the human reference." The owner's own layout judged as
    a run from the route input of its benchmark row (his placement and zones, no tracks and no vias), with the
    approved judge inputs of results/judge/h743_fc."""

    def test_n_023_the_verdict_on_the_owners_layout_beside_the_literal_rule(self):
        rows = json.loads((ROOT / "bench" / "manifest.json").read_text(encoding="utf-8"))["rows"]
        row = next(entry for entry in rows if entry["board"] == "h743_fc" and entry["stage"] == "route")
        judge = ROOT / "results" / "judge" / "h743_fc"
        with Work() as work:
            verdict = gate(ROOT / row["input"], ROOT / row["reference"], judge / "classes.json",
                           judge / "currents.json", {}, profile=judge / "profile.json", planes=judge / "planes.json",
                           work_dir=work)
        self.assertEqual(verdict["not_judged"], [])
        # N-023e - the rule as it was written before: 220 vias and tracks of other nets on or beside the six
        # regions of In3 (219 vias and one track), and one track beside the battery region of In4
        literal = verdict["literal_rule"]
        on_in3 = {key.split(" @ ")[0]: entry["vias"] + entry["tracks"] for key, entry in literal["by_region"].items()
                  if key.endswith("@ In3.Cu")}
        self.assertEqual(on_in3, {"/10V_VTX": 26, "/3V3_MCU": 31, "/5V_BEC": 75, "/5V_SYS": 24, "/Power/10V_RAW": 22,
                                  "/VBAT_PAD": 42})
        self.assertEqual((literal["vias"], literal["tracks"], literal["would_refuse"]), (219, 2, True))
        self.assertEqual(len(literal["area_changed"]), 6)
        # N-023 - the owner's rule: every region is still one piece with its pads and vias, no track lies in a
        # fill; 20 necks are below the IPC-2152 width of their 3 A (2.326 mm on In3), 12 of them as narrow in the
        # input - the designer's own outlines - and 8 made narrower by vias of other nets
        necks = verdict["region_necks"]
        self.assertEqual((necks["below_width"], necks["as_narrow_in_the_input"], necks["not_by_vias_of_this_run"],
                          necks["broken"]), (20, 12, 0, 8))
        # one more fill by KiCad for each NET with such a neck: the result without the run's vias of other nets on
        # or beside the zones of that net (K-217; one fill for the whole board took a zone's own vias off as well)
        self.assertEqual(verdict["refills_without_vias"], 2)
        self.assertEqual(necks["second_fills"], {"/5V_BEC": 74, "/VBAT_PAD": 42})
        self.assertEqual(status(verdict)["HR-SI-08"], "fail")
        entry = next(entry for entry in verdict["breaks"] if entry["rule"] == "HR-SI-08")
        self.assertEqual((entry["findings"], len(entry["items"])), (8, 8))
        self.assertTrue(all(" without the run's vias of other nets - bounded by via of " in text
                            for text in entry["items"]))
        self.assertTrue(all(text.startswith(("region /5V_BEC @ In3.Cu: ", "region /VBAT_PAD @ In3.Cu: "))
                            for text in entry["items"]))
        self.assertGreaterEqual(len(entry["uuids"]), 8)                  # the vias that bound the necks
        self.assertNotIn("pieces", detail(verdict, "HR-SI-08").split("; reported")[0])
        self.assertNotIn("laid in its fill", detail(verdict, "HR-SI-08"))
        # the three widths of each neck are measured to 0.001 mm (the comparison is to 0.01 mm)
        self.assertEqual((necks["ruler_mm"], necks["tolerance_mm"]), (0.001, 0.01))
        # N-023f: the vias took their antipads and nothing more - no zone lost copper outside them (the six
        # regions of In3 lost 1.3 to 18.0 mm2, all of it antipads)
        cuts = verdict["zone_cuts"]
        self.assertEqual((cuts["zones_compared"], cuts["cut"]), (8, 0))
        self.assertEqual(len(cuts["listed"]), 6)
        self.assertTrue(all(item["outside_the_antipads_mm2"] <= 0.01 for item in cuts["listed"]))
        self.assertNotIn("cut - ", detail(verdict, "HR-SI-08"))
        # N-023g: In1 and In6 are planes in the owner's layout as the judge inputs say (87.2 % and 82.4 % of the
        # fillable outline; 95.3 % and 89.8 % in the route input)
        planes = verdict["ground_planes"]
        self.assertEqual((planes["kept"], planes["lost"]), (["In1.Cu", "In6.Cu"], []))
        self.assertAlmostEqual(planes["measured"]["In1.Cu"]["result"], 0.872, delta=0.002)
        self.assertAlmostEqual(planes["measured"]["In6.Cu"]["result"], 0.824, delta=0.002)
        self.assertTrue(all(item["outside_the_antipads_mm2"] <= 0.01 for item in planes["cuts"]))


@unittest.skipIf(QUICK, "starts KiCad")
class CheckJson(unittest.TestCase):
    """`pcbx check` end to end: check.json, the exit code, the hard-rule section, and the frozen scoring script."""

    @staticmethod
    def score_module():
        spec = importlib.util.spec_from_file_location("frozen_score_k209", ROOT / "bench" / "score.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module

    def test_before_fills_the_hard_rule_section_one_entry_per_gate_rule(self):
        with Work() as work:
            board = Board.load(LED)
            for item in [t for t in board.tracks if t.net == "+9V"]:
                board.remove(item)
            (work / "in").mkdir()
            shutil.copyfile(LED.with_suffix(".kicad_sch"), work / "in" / LED.with_suffix(".kicad_sch").name)
            unrouted = board.save(work / "in" / LED.name)
            done = subprocess.run([sys.executable, "-m", "pcbx.checker", str(LED), "--before", str(unrouted),
                                   "--out", str(work / "out")], cwd=str(ROOT), capture_output=True, text=True,
                                  timeout=600)
            self.assertIn(done.returncode, (0, 1), done.stderr[-600:])
            self.assertNotIn("Traceback", done.stderr)
            self.assertIn("hard rules", done.stdout)
            check = json.loads((work / "out" / "check.json").read_text(encoding="utf-8"))
            self.assertEqual([rule["id"] for rule in check["hard_rules"]], gate_module.COVERS)
            self.assertTrue(all(rule["status"] in ("pass", "fail", "not_applicable") for rule in check["hard_rules"]))
            by_id = {rule["id"]: rule for rule in check["hard_rules"]}
            self.assertEqual(by_id["HR-OUT-02"]["status"], "pass")
            self.assertIn("3 -> 0", by_id["HR-OUT-02"]["detail"])
            self.assertEqual(by_id["HR-OUT-03"]["status"], "pass")
            self.assertTrue(check["gate"]["changes"]["tracks"] > 0)       # found by comparing the two boards
            self.assertEqual(check["gate"]["changes"]["removed"], {"tracks": 0, "vias": 0, "zones": 0})
            self.assertEqual(check["kicad"]["judged_under"], check["gate"]["input"])
            # N-023e: the gate block carries the numbers of the literal rule (None: no supply zone on an inner layer)
            self.assertEqual((check["gate"]["literal_rule"], check["gate"]["region_necks"]), (None, None))
            # N-023f / g: what the zones lost outside the antipads (None: no supply zone on an inner layer), and
            # the ground plane layers as they are in the result (none lost here)
            self.assertIsNone(check["gate"]["zone_cuts"])
            self.assertEqual(check["gate"]["ground_planes"]["lost"], [])
            # N-001b: check.json says with which set HR-PWR-01 and HR-SI-01 were judged - `union`, beside the board's
            # set and what this board measures; the gate block has the same set; the entry of E2 is as it was
            planes = check["planes"]
            self.assertTrue({"plane_layers", "measured_here", "union", "union_adds", "pieces_here"} <= set(planes))
            self.assertEqual(planes["union"], [layer for layer in planes["measured_here"]
                                               if layer in planes["plane_layers"] or planes["pieces_here"][layer]["plane_in_one_piece"]])
            self.assertEqual(planes["union_adds"], [layer for layer in planes["union"] if layer not in planes["plane_layers"]])
            self.assertEqual(check["gate"]["ground_planes"]["union"], planes["union"])
            e2 = next(entry for entry in check["checks"] if entry["id"] == "E2")
            self.assertEqual(sorted(e2["planes"]), ["below_definition", "findings", "measured_here", "plane_layers", "source"])
            self.assertTrue(all({"rule", "detail", "items", "nets", "uuids", "parts"} <= set(entry)
                                for entry in check["gate"]["breaks"]))
            self.assertTrue(check["complete"])
            self.assertFalse((work / "out" / "check_work").exists())
            # the frozen scoring script counts the broken hard rules from this section
            read = self.score_module().read_check(work / "out" / "check.json")
            self.assertEqual(read["hard_rule_breaks"], sum(1 for rule in check["hard_rules"] if rule["status"] == "fail"))

    def test_case_004_h743_fc_exit_code_1_a_complete_check_json_and_the_scoring_script_reads_it(self):
        with Work() as work:
            done = subprocess.run([sys.executable, "-m", "pcbx.checker", str(H743), "--classes",
                                   str(FIXTURES / "h743_fc_classes.json"), "--out", str(work / "out")],
                                  cwd=str(ROOT), capture_output=True, text=True, timeout=1500)
            self.assertEqual(done.returncode, 1, done.stderr[-600:])     # the original has findings: a result
            self.assertNotIn("Traceback", done.stderr)
            self.assertIn("TOTAL", done.stdout)
            check = json.loads((work / "out" / "check.json").read_text(encoding="utf-8"))
            self.assertTrue(check["complete"])
            self.assertEqual([entry["id"] for entry in check["checks"]], [f"E{n}" for n in range(1, 21)])
            self.assertEqual(check["checks_missing"], ["E21"])
            self.assertEqual((check["kicad"]["errors"], check["kicad"]["unconnected"]), (0, 0))
            self.assertEqual(check["kicad"]["capped"], {"unconnected": False, "types": []})
            self.assertEqual(check["hard_rules"], [])                    # no input given: nothing to compare
            for entry in check["checks"]:
                self.assertEqual(entry["applicable"], bool(entry["items"]))
                for item in entry["items"]:
                    self.assertIn(item["pass"], (True, False))
                    self.assertIn("item", item)
            self.assertEqual(check["totals"]["items"], sum(len(entry["items"]) for entry in check["checks"]))
            read = self.score_module().read_check(work / "out" / "check.json")
            self.assertTrue(read["present"])
            self.assertIsNotNone(read["engineering_score"])
            self.assertGreater(read["engineering_score"], 0.0)
            self.assertIsNotNone(read["critical_passed"])
            self.assertIsNotNone(read["critical_total"])
            self.assertGreater(read["critical_total"], 0)
            self.assertEqual(read["hard_rule_breaks"], 0)
            self.assertEqual(set(read["per_check"]), {f"E{n}" for n in range(1, 21)})


if __name__ == "__main__":
    unittest.main()
