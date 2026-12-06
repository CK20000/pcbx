"""
B-306 - pcbx.route.exact, the exact geometric check before anything is written (HR-TOOL-01, HR-MFG-05, HR-SI-07;
CASE-013). Written by BUILDER-B for BUILDER-A's router core, to BUILDER-A's acceptance of 2026-12-01:

  1. CASE-013: a via whose copper clears a foreign track by 0.10 mm while its hole wall is 0.18 mm from it,
     hole-to-copper 0.20 mm -> one hole_clearance problem naming the track.
  2. Agreement with KiCad's DRC on random candidates of pw_test1, synth_led_2layer, public_devobordo and h743_fc
     (bench route inputs): Exact says clean exactly when KiCad reports no error of the types Exact covers.
     Measured 2026-12-01 with 200 candidate groups per board (PCBX_EXACT_GROUPS=200):
         public_devobordo 200 / 200 (137 dirty for KiCad)     synth_led_2layer 200 / 200 (52 dirty)
         h743_fc          200 / 200 (147 dirty)               pw_test1         200 / 200 (123 dirty)
     no miss (Exact clean, KiCad error), no false alarm. A normal test run takes 40 groups per board; PCBX_QUICK=1
     skips the comparison.
  3. Speed on the routed H743 (3 570 pieces of copper, 476 holes): index 0.3 s (limit 5 s); 2 292 candidates per
     second for the question "clean?" and 3 580 per second for clean candidates, measured while other jobs ran.
     THE TEST HOLDS NO CLOCK BOUND ON THAT RATE (B-329, 2026-12-03): on a shared PC the rate swings by a factor of
     two and more (571 to 2 588 clean candidates per second in the nine rounds of ONE run beside four rows of a
     benchmark run) and the old bound of 2 000 per second failed by the load alone. It times the check and a fixed
     workload of the same kind (`speed_reference`: a shapely tree of 3 000 boxes, a window query and the distances
     for a short line - no board) IN TURNS, one candidate and eight probes at a time, and holds the MEDIAN RATIO of
     the two rates over nine rounds. THE RATIO IS STEADIER THAN THE RATE, NOT STEADY. Measured beside that load in
     44 runs of the test (the whole file, its class alone, the test alone): the median was 0.134 to 0.144 in 38 of
     them - also in runs that were pushed aside for a quarter of their time - and 0.1255 to 0.1332 in six, all six
     with the whole file running, at 06:20 and from 06:58 to 07:04 on 2026-12-03; five of them were slow in every
     round (the best round 2 043 to 2 393 per second, where a free core makes about 4 000). What made those six low
     was not found: not Python's collector (five passes of its young generations in the nine rounds and no full
     one; the same medians with it off), and in the later runs, with the run's CPU time and page faults counted,
     the low level did not return.
     THE BOUND, SPEED_RATIO_MIN = 0.108 (the coordinator's call), stands 14 % below the LOWEST of those medians -
     the 14 % the old bound left under the load the suites usually ran in (2 000 against 2 335 per second,
     CHECKER-V2's medians in turns). WHAT IT LETS THROUGH: a fall of the check's rate by up to 14 % in such minutes
     and by up to 22 or 23 % otherwise (the usual median is 0.139 to 0.140) - there it is LOOSER than the old bound
     was under load, and TIGHTER than the old bound was on a quiet PC, where 2 000 per second let the rate fall by
     44 to 50 % (the best rounds measured: 3 560 per second with tracks of 0.2 mm, 3 941 with the test's own
     candidates; 4 040 by each candidate's fastest timing). `test_the_speed_bound_catches_a_slower_check` holds the
     bound itself: the check as it is passes it, a stand-in that asks two of every three questions twice (two
     thirds as long again) fails it, and so does one that asks every question twice.
  4. Margin 0: copper exactly at the clearance is clean, 0.0005 mm closer is not (tolerance 1e-6 mm).

How a candidate is made comparable with KiCad: a track that touches nothing but ONE foreign pad gets that pad's net
when KiCad loads the board, so an isolated candidate cannot short for KiCad. Every candidate group is therefore a
track that starts on a pad of its own net, in 30 % of the groups with a via at its far end. Groups that lie more
than 3 mm apart share one board copy and one DRC run; a KiCad violation counts for the group whose uuid it names.
What Exact reports and KiCad has no rule for (via_in_pad, region) is left out of the comparison, and so is
copper outside the outline (KiCad only measures to the edge lines; the benchmark's judge rejects such a board).
"""
import math
import os
import random
import re
import shutil
import time
import unittest
import uuid
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import shapely
from shapely.geometry import LineString, Point

from pcbx import kicad
from pcbx.board import Board
from pcbx.project import Project
from pcbx.route.exact import Exact

ROOT = Path(__file__).resolve().parents[2]
BENCH = ROOT / "bench" / "boards"
SYNTH = BENCH / "synth_led_2layer" / "route" / "synth_led_2layer.kicad_pcb"       # outline (100, 80) - (140, 110)
TMP = ROOT / "tmp" / "builder-b" / "tests"
QUICK = os.environ.get("PCBX_QUICK") == "1"
GROUPS = int(os.environ.get("PCBX_EXACT_GROUPS", "40"))
AGREEMENT_BOARDS = (("pw_test1", "test1.kicad_pcb"), ("synth_led_2layer", "synth_led_2layer.kicad_pcb"),
                    ("public_devobordo", "devboard.kicad_pcb"), ("h743_fc", "H743_FC.kicad_pcb"))
KICAD_TYPES = {"clearance", "shorting_items", "tracks_crossing", "hole_clearance", "hole_to_hole", "holes_co_located",
               "copper_edge_clearance", "items_not_allowed", "track_width", "via_diameter", "drill_out_of_range",
               "annular_width"}
EXACT_ONLY = {"via_in_pad", "region"}
SPEED_ROUNDS = 9            # the rounds of the speed test: their MEDIAN ratio counts
SPEED_PROBES = 8            # probes of the reference after every candidate - the two then take about the same time
SPEED_RATIO_MIN = 0.108     # the check's rate over the reference's: 14 % below its lowest median measured (0.1255)


def speed_reference(seed: int = 306, count: int = 3000, probes: int = 600):
    """A workload of the check's kind without a board, the same every time: `count` small boxes in a shapely tree
    and `probes` short lines. -> (the boxes, the tree, the lines)"""
    rng = random.Random(seed)
    boxes = []
    for _ in range(count):
        x, y = rng.uniform(0.0, 100.0), rng.uniform(0.0, 100.0)
        boxes.append(shapely.box(x, y, x + rng.uniform(0.2, 2.0), y + rng.uniform(0.2, 2.0)))
    boxes = np.array(boxes, dtype=object)
    lines = []
    for _ in range(probes):
        x, y = rng.uniform(0.0, 100.0), rng.uniform(0.0, 100.0)
        angle, length = rng.uniform(0.0, 2.0 * math.pi), rng.uniform(0.2, 2.0)
        lines.append(LineString([(x, y), (x + length * math.cos(angle), y + length * math.sin(angle))]))
    return boxes, shapely.STRtree(boxes), lines


def in_turns(exact, candidates, boxes, tree, lines):
    """One round of the speed test: the check of ONE candidate, then SPEED_PROBES probes of the reference (a window
    query in the tree and the distances to what it finds), in turns - so that both see the same load of the PC.
    -> (candidates per second, probes per second)"""
    clock = time.perf_counter
    check_s = reference_s = 0.0
    position, count = 0, len(lines)
    for candidate in candidates:
        started = clock()
        exact.check([candidate])
        middle = clock()
        for step in range(SPEED_PROBES):
            line = lines[(position + step) % count]
            minx, miny, maxx, maxy = line.bounds
            found = tree.query(shapely.box(minx - 0.5, miny - 0.5, maxx + 0.5, maxy + 0.5))
            if len(found):
                float(shapely.distance(line, boxes[found]).min())
        ended = clock()
        check_s += middle - started
        reference_s += ended - middle
        position += SPEED_PROBES
    return len(candidates) / check_s, len(candidates) * SPEED_PROBES / reference_s


def speed_candidates(board, exact) -> list:
    """The clean candidates of the speed test: 3 000 short tracks from pads of the board, the same every time, and of
    them those the check finds nothing against."""
    rng = random.Random(3)
    pads = [pad for pad in board.pads() if pad.net and pad.copper_layers]
    candidates = []
    for _ in range(3000):
        pad = rng.choice(pads)
        angle, length = rng.uniform(0, 2 * math.pi), rng.uniform(0.2, 2.0)
        end = (pad.pos[0] + length * math.cos(angle), pad.pos[1] + length * math.sin(angle))
        candidates.append(track(pad.net, rng.choice(list(pad.copper_layers)), pad.pos, end))
    return [c for c in candidates if exact.clean([c])]


def speed_ratios(exact, clean, rounds: int = SPEED_ROUNDS):
    """`rounds` rounds of `in_turns`: (the ratios check rate / reference rate, sorted; the rounds' two rates)."""
    boxes, tree, lines = speed_reference()
    in_turns(exact, clean[:60], boxes, tree, lines)               # once, unmeasured
    found = [in_turns(exact, clean, boxes, tree, lines) for _ in range(rounds)]
    return sorted(check / reference for check, reference in found), found


class FixedRules:
    """Rules with known numbers, for the tests of the geometry (the comparison with KiCad uses the real ones)."""

    def __init__(self, clearance=0.1, hole_clearance=0.2, hole_to_hole=0.25, edge=0.5, track=0.1, via=(0.3, 0.2),
                 annular=0.05):
        self.board = {"clearance_min": clearance, "min_track_width": track, "min_via_diameter": via[0],
                      "min_via_drill": via[1], "min_via_annular_width": annular, "hole_to_hole": hole_to_hole,
                      "hole_clearance": hole_clearance, "edge_clearance": edge}
        self.classes = {"Default": {"clearance": clearance}}
        self.custom = []
        self.pairs = {}
        self._net = SimpleNamespace(track_width_min=track, via_diameter_min=via[0], via_drill_min=via[1])

    def clearance(self, net_a, net_b, layer=None, type_a="Track", type_b="Track", extra_a=None, extra_b=None,
                  override_a=None, override_b=None):
        local = [value for value in (override_a, override_b) if value]
        if local:
            return max(local)
        return self.pairs.get(frozenset((net_a, net_b)), self.board["clearance_min"])

    def hole_clearance(self, override_a=None, override_b=None):
        return max([self.board["hole_clearance"]] + [value for value in (override_a, override_b) if value])

    def for_net(self, net, layer=None):
        return self._net


def track(net, layer, start, end, width=0.15):
    return {"kind": "track", "net": net, "layer": layer, "start": start, "end": end, "width": width}


def via(net, at, size=0.4, drill=0.2, layers=("F.Cu", "B.Cu")):
    return {"kind": "via", "net": net, "at": at, "size": size, "drill": drill, "layers": layers}


class Geometry(unittest.TestCase):
    """Known copper on the stripped synthetic board: one foreign track and one foreign via in free space."""

    def setUp(self):
        self.board = Board.load(SYNTH)
        self.rules = FixedRules()
        self.foreign = self.board.add_track("+9V", "F.Cu", (110.0, 100.0), (120.0, 100.0), 0.2)   # edges at y 99.9 / 100.1
        self.post = self.board.add_via("+9V", (125.0, 105.0), 0.4, 0.3)                           # land r 0.2, hole r 0.15
        self.exact = Exact(self.board, self.rules)

    def types(self, candidates, **kwargs):
        return sorted(p["type"] for p in self.exact.check(candidates, **kwargs))

    def test_case_013_the_hole_of_a_via_is_checked_not_only_its_copper(self):
        # land 0.40, drill 0.24: copper 0.10 from the track's edge, hole wall 0.18 from it; hole-to-copper 0.20
        problems = self.exact.check([via("MID", (115.0, 100.4), size=0.40, drill=0.24)])
        self.assertEqual([p["type"] for p in problems], ["hole_clearance"])
        problem = problems[0]
        self.assertEqual(problem["other"], "track of +9V on F.Cu")
        self.assertEqual((problem["other_net"], problem["other_uuid"], problem["index"]), ("+9V", self.foreign.uuid, 0))
        self.assertAlmostEqual(problem["value"], 0.18, places=6)
        self.assertAlmostEqual(problem["limit"], 0.20, places=6)
        # with a hole that keeps 0.20 the same land is clean
        self.assertEqual(self.exact.check([via("MID", (115.0, 100.4), size=0.40, drill=0.20)]), [])

    def test_margin_zero_track_to_track(self):
        y = 100.1 + 0.1 + 0.075                                   # exactly 0.1000 between the copper edges
        self.assertEqual(self.exact.check([track("MID", "F.Cu", (111.0, y), (119.0, y))]), [])
        problems = self.exact.check([track("MID", "F.Cu", (111.0, y - 0.0005), (119.0, y - 0.0005))])
        self.assertEqual([p["type"] for p in problems], ["clearance"])
        self.assertAlmostEqual(problems[0]["value"], 0.0995, places=6)
        self.assertEqual(self.exact.check([track("MID", "F.Cu", (111.0, y - 2e-7), (119.0, y - 2e-7))]), [],
                         "inside the tolerance of 1e-6 mm")
        self.assertEqual(self.exact.check([track("MID", "B.Cu", (111.0, 100.0), (119.0, 100.0))]), [], "another layer")

    def test_margin_zero_track_to_via_land_and_hole(self):
        self.rules.board["hole_clearance"] = 0.0
        exact = Exact(self.board, self.rules)
        y = 105.0 + 0.2 + 0.1 + 0.075                             # 0.1000 to the land of the via
        self.assertEqual(exact.check([track("MID", "F.Cu", (124.0, y), (126.0, y))]), [])
        self.assertEqual([p["type"] for p in exact.check([track("MID", "F.Cu", (124.0, y - 0.0005), (126.0, y - 0.0005))])],
                         ["clearance"])
        # with the hole rule back: the track clears the land by 0.12 and the hole wall by 0.17 only
        y = 105.0 + 0.2 + 0.12 + 0.075
        problems = self.exact.check([track("MID", "B.Cu", (124.0, y), (126.0, y))])
        self.assertEqual([p["type"] for p in problems], ["hole_clearance"])
        self.assertEqual((problems[0]["other"], problems[0]["other_uuid"]), ("hole of the via of +9V", self.post.uuid))
        self.assertAlmostEqual(problems[0]["value"], 0.17, places=6)

    def test_margin_zero_track_to_a_rectangular_pad(self):
        pad = self.board.pad("R1.1")                              # +9V, SMD, 1.0 x 1.3 at (117, 88)
        minx, miny, maxx, maxy = pad.polygon("F.Cu").bounds
        x = maxx + 0.1 + 0.075
        clean = self.exact.check([track("GND", "F.Cu", (x, miny), (x, maxy))])
        self.assertEqual([p for p in clean if p["other"] == "pad R1.1"], [])
        near = [p for p in self.exact.check([track("GND", "F.Cu", (x - 0.0005, miny), (x - 0.0005, maxy))])
                if p["other"] == "pad R1.1"]
        self.assertEqual([p["type"] for p in near], ["clearance"])
        self.assertAlmostEqual(near[0]["value"], 0.0995, places=6)
        self.assertEqual(near[0]["other_net"], "+9V")

    def test_a_short_is_named_as_one(self):
        problems = self.exact.check([track("MID", "F.Cu", (115.0, 99.0), (115.0, 101.0))])
        self.assertEqual([p["type"] for p in problems], ["shorting_items"])
        self.assertEqual(problems[0]["other_uuid"], self.foreign.uuid)
        self.assertEqual(problems[0]["layer"], "F.Cu")
        self.assertEqual(problems[0]["at"], (115.0, 100.0))

    def test_the_same_net_never_clashes_and_ignored_copper_is_left_out(self):
        crossing = track("MID", "F.Cu", (115.0, 99.0), (115.0, 101.0))
        self.assertEqual(self.exact.check([dict(crossing, net="+9V")]), [])
        self.assertEqual(self.exact.check([crossing], ignore=[self.foreign.uuid]), [])
        self.assertEqual(self.exact.check([via("+9V", (125.6, 105.0))]), [], "0.25 between the two drills, same net")
        self.assertTrue(self.exact.clean([dict(crossing, net="+9V")]))
        self.assertFalse(self.exact.clean([crossing]))
        self.assertEqual(len(self.exact.check([crossing, crossing], limit=1)), 1)

    def test_margin_zero_hole_to_hole(self):
        # the drills of two vias of ONE net: only the drill-to-drill rule is left (0.15 + 0.10 + 0.25 = 0.50)
        self.assertEqual(self.exact.check([via("+9V", (125.5, 105.0))]), [])
        problems = self.exact.check([via("+9V", (125.4995, 105.0))])
        self.assertEqual([p["type"] for p in problems], ["hole_to_hole"])
        self.assertAlmostEqual(problems[0]["value"], 0.2495, places=6)
        self.assertAlmostEqual(problems[0]["limit"], 0.25, places=6)

    def test_margin_zero_to_the_board_edge_and_copper_outside(self):
        x = 100.0 + 0.5 + 0.2                                     # outline x = 100; land r 0.2
        self.assertEqual(self.exact.check([via("MID", (x, 85.0))]), [])
        problems = self.exact.check([via("MID", (x - 0.0005, 85.0))])
        self.assertEqual([p["type"] for p in problems], ["copper_edge_clearance"])
        self.assertEqual(problems[0]["other"], "board edge")
        self.assertAlmostEqual(problems[0]["value"], 0.4995, places=6)
        outside = self.exact.check([track("MID", "F.Cu", (105.0, 82.0), (98.0, 82.0))])
        self.assertEqual([p["type"] for p in outside], ["copper_edge_clearance"])
        far = self.exact.check([via("MID", (90.0, 85.0))])        # 10 mm outside: no edge near, still not allowed
        self.assertEqual([p["type"] for p in far], ["copper_edge_clearance"])

    def test_sizes_against_the_minima(self):
        self.assertEqual(self.types([track("MID", "F.Cu", (130.0, 90.0), (131.0, 90.0), width=0.0995)]), ["track_width"])
        self.assertEqual(self.types([track("MID", "F.Cu", (130.0, 90.0), (131.0, 90.0), width=0.1)]), [])
        self.assertEqual(self.types([via("MID", (130.0, 90.0), size=0.29, drill=0.19)]),
                         ["drill_out_of_range", "via_diameter"])
        self.assertEqual(self.types([via("MID", (130.0, 90.0), size=0.3, drill=0.21)]), ["annular_width"])
        self.assertEqual(self.types([via("MID", (130.0, 90.0), size=0.3, drill=0.2)]), [])

    def test_a_via_in_an_smd_pad_is_its_own_type(self):
        pad = self.board.pad("R2.2")                              # MID, SMD at (119, 96)
        problems = self.exact.check([via("MID", pad.pos)])
        self.assertEqual([p["type"] for p in problems], ["via_in_pad"])
        self.assertEqual((problems[0]["other"], problems[0]["other_net"]), ("pad R2.2", "MID"))
        beside = (pad.pos[0] + pad.w / 2.0 + 0.1 + 0.0005, pad.pos[1])      # the hole just off the pad's copper
        self.assertEqual([p["type"] for p in self.exact.check([via("MID", beside)]) if p["type"] == "via_in_pad"], [])

    def test_candidates_are_checked_against_each_other(self):
        a = track("MID", "F.Cu", (130.0, 85.0), (134.0, 85.0))
        b = track("GND", "F.Cu", (132.0, 84.0), (132.0, 86.0))
        problems = self.exact.check([a, b])
        self.assertEqual([(p["type"], p["index"], p["other"], p["other_net"]) for p in problems],
                         [("shorting_items", 0, "candidate 1", "GND")])
        self.assertEqual(self.exact.check([a, dict(b, net="MID")]), [])
        self.assertEqual(self.exact.check([a, dict(b, layer="B.Cu")]), [])
        vias = [via("MID", (130.0, 92.0)), via("MID", (130.4, 92.0))]         # drills 0.2 apart: 0.25 asked
        self.assertEqual([(p["type"], p["other"]) for p in self.exact.check(vias)], [("hole_to_hole", "candidate 1")])
        pair = [via("MID", (130.0, 92.0)), track("GND", "F.Cu", (130.3, 91.0), (130.3, 93.0), width=0.1)]
        kinds = sorted(p["type"] for p in self.exact.check(pair))
        self.assertEqual(kinds, ["clearance", "hole_clearance"])              # land 0.05, hole wall 0.15 from the track

    def test_add_remove_and_rebuild_keep_the_index_in_step(self):
        crossing = track("MID", "F.Cu", (130.0, 99.0), (130.0, 101.0))
        self.assertEqual(self.exact.check([crossing]), [])
        added = self.board.add_track("+9V", "F.Cu", (128.0, 100.0), (132.0, 100.0), 0.2)
        self.assertEqual(self.exact.check([crossing]), [], "the index does not know the new track yet")
        self.exact.add(added)
        self.assertEqual(self.types([crossing]), ["shorting_items"])
        self.exact.remove(added.uuid)
        self.assertEqual(self.exact.check([crossing]), [])
        self.exact.add(added)
        many = [self.board.add_track("+9V", "B.Cu", (101.0 + 0.05 * n, 108.0), (101.0 + 0.05 * n, 108.5), 0.02)
                for n in range(Exact.MERGE_AT + 20)]
        for item in many:
            self.exact.add(item)                                  # crosses the size at which the tree is built again
        self.assertEqual(self.types([crossing]), ["shorting_items"])
        self.exact.remove(added)                                  # the Track object, after the merge
        self.assertEqual(self.exact.check([crossing]), [])
        self.exact.remove(self.foreign)                           # copper that was there when the index was built
        self.assertEqual(self.exact.check([track("MID", "F.Cu", (115.0, 99.0), (115.0, 101.0))]), [])
        self.exact.rebuild()                                      # the board model still has both tracks
        self.assertEqual(self.types([crossing]), ["shorting_items"])
        self.assertEqual(self.types([track("MID", "F.Cu", (115.0, 99.0), (115.0, 101.0))]), ["shorting_items"])

    def test_a_pair_rule_and_a_local_pad_clearance_decide_the_limit(self):
        self.rules.pairs[frozenset(("MID", "+9V"))] = 0.3
        self.rules.classes["Wide"] = {"clearance": 0.3}           # where the real rules keep such a value
        exact = Exact(self.board, self.rules)
        y = 100.1 + 0.25 + 0.075
        problems = exact.check([track("MID", "F.Cu", (111.0, y), (119.0, y))])
        self.assertEqual([(p["type"], p["limit"]) for p in problems], [("clearance", 0.3)])
        self.assertEqual(exact.check([track("GND", "F.Cu", (111.0, y), (119.0, y))]), [], "another pair, 0.1")
        pad = self.board.pad("R1.1")
        pad.clearance = 0.4                                       # KiCad's local clearance of the pad
        exact = Exact(self.board, self.rules)
        minx, miny, maxx, maxy = pad.polygon("F.Cu").bounds
        x = maxx + 0.35 + 0.075
        near = [p for p in exact.check([track("GND", "F.Cu", (x, miny), (x, maxy))]) if p["other"] == "pad R1.1"]
        self.assertEqual([(p["type"], p["limit"]) for p in near], [("clearance", 0.4)])


class RealBoards(unittest.TestCase):
    """Rule areas and supply regions of the owner's H743 (no KiCad call: the human board carries its fills)."""

    @classmethod
    def setUpClass(cls):
        cls.project = Project.open(ROOT / "boards" / "h743_fc" / "H743_FC.kicad_pro")
        cls.board = cls.project.board()
        cls.rules = cls.project.rules()

    def test_rule_areas_forbid_tracks_and_vias_on_their_layers_only(self):
        exact = Exact(self.board, self.rules)
        areas = [area for area in self.board.keepouts if (area.keepout or {}).get("tracks") == "not_allowed"]
        self.assertTrue(areas, "the H743 has rule areas that forbid tracks (the grommets)")
        area = areas[0]
        spot = area.outline.representative_point()
        layer = area.active_layers[0]
        problems = exact.check([track("/SPI1_SCK", layer, (spot.x, spot.y), (spot.x + 0.1, spot.y))])
        hits = [p for p in problems if p["type"] == "items_not_allowed"]
        self.assertEqual(len(hits), 1)
        self.assertEqual(hits[0]["other"], f"rule area {area.name or '(no name)'}")
        self.assertEqual(hits[0]["layer"], layer)
        free = [name for name in self.board.copper_layers if name not in area.active_layers]
        if free:
            problems = exact.check([track("/SPI1_SCK", free[0], (spot.x, spot.y), (spot.x + 0.1, spot.y))])
            self.assertEqual([p for p in problems if p["type"] == "items_not_allowed"], [])
        if (area.keepout or {}).get("vias") == "not_allowed":
            problems = exact.check([via("/SPI1_SCK", (spot.x, spot.y), layers=(self.board.copper_layers[0],
                                                                                self.board.copper_layers[-1]))])
            self.assertIn("items_not_allowed", [p["type"] for p in problems])

    def test_a_named_region_is_hard_copper_of_its_net(self):
        zone = next(z for z in self.board.copper_zones
                    if z.net and "In3.Cu" in z.layers and z.fill("In3.Cu") is not None and not z.fill("In3.Cu").is_empty)
        spot = zone.fill("In3.Cu").representative_point()
        other = next(net for net in self.board.nets() if net and net != zone.net)
        plain = Exact(self.board, self.rules)
        with_region = Exact(self.board, self.rules, regions=[zone.uuid])
        probe = track(other, "In3.Cu", (spot.x, spot.y), (spot.x + 0.05, spot.y), width=0.1)
        self.assertNotIn("region", [p["type"] for p in plain.check([probe])])
        hits = [p for p in with_region.check([probe]) if p["type"] == "region"]
        self.assertEqual(len(hits), 1)
        self.assertEqual((hits[0]["other_net"], hits[0]["other_uuid"], hits[0]["layer"]), (zone.net, zone.uuid, "In3.Cu"))
        self.assertGreaterEqual(hits[0]["limit"], zone.clearance or 0.0)
        self.assertEqual([p for p in with_region.check([dict(probe, net=zone.net)]) if p["type"] == "region"], [])

    @unittest.skipIf(QUICK, "timing")
    def test_speed_on_the_routed_board(self):
        started = time.time()
        exact = Exact(self.board, self.rules)
        self.assertLess(time.time() - started, 5.0, "index of the routed H743")
        clean = speed_candidates(self.board, exact)
        self.assertGreater(len(clean), 100)
        # the PC is shared: no clock bound - the check against a reference workload timed in turns with it (B-329)
        ratios, rounds = speed_ratios(exact, clean)
        middle = ratios[len(ratios) // 2]
        self.assertGreaterEqual(
            middle, SPEED_RATIO_MIN,
            f"the check's rate over the reference's: median {middle:.4f} of {SPEED_ROUNDS} rounds ({ratios[0]:.4f} .. "
            f"{ratios[-1]:.4f}); the best round {max(check for check, _ in rounds):.0f} clean candidates per second "
            f"beside {max(reference for _, reference in rounds):.0f} probes per second")

    @unittest.skipIf(QUICK, "timing")
    def test_the_speed_bound_catches_a_slower_check(self):
        """The bound of the speed test, held itself: the check as it is lies above SPEED_RATIO_MIN, a check that takes
        two thirds as long again (a stand-in that asks two of every three questions twice) lies below it, and so does
        one that takes twice as long (every question twice). 480 candidates, five rounds each, their median - a
        round long enough that a pause of 30 ms does not carry it across the bound (with rounds of 240 and the
        bound at 0.119 'the check as it is' came out at 0.1176 once in 33 runs: three low rounds of five).
        Measured beside four rows of a benchmark run, three runs: 0.139 to 0.141 as it is, 0.085 to 0.087 and 0.072
        to 0.073 for the two stand-ins."""
        exact = Exact(self.board, self.rules)
        clean = speed_candidates(self.board, exact)[:480]

        def asking(twice: int, of: int):
            asked = [0]

            def check(candidates):
                asked[0] += 1
                if asked[0] % of < twice:
                    exact.check(candidates)
                return exact.check(candidates)
            return SimpleNamespace(check=check)

        own, _rounds = speed_ratios(exact, clean, rounds=5)
        longer, _rounds = speed_ratios(asking(2, 3), clean, rounds=5)
        twice, _rounds = speed_ratios(asking(1, 1), clean, rounds=5)
        self.assertGreaterEqual(own[2], SPEED_RATIO_MIN, f"the check as it is: {own}")
        self.assertLess(longer[2], SPEED_RATIO_MIN, f"a check that takes two thirds as long again: {longer}")
        self.assertLess(twice[2], SPEED_RATIO_MIN, f"a check that takes twice as long: {twice}")

    def test_the_question_is_it_clean_ends_at_the_first_problem_and_names_the_same_one(self):
        """`limit` ends a check at the first problems instead of listing every neighbour first (CHECKER-B's
        measurement on this board: the question was no faster than the full list). 600 random tracks and vias in
        the crowded routed board: the answer is the head of the full list, and the question is asked at least as
        fast as the full list is made. Measured 2026-12-01 on a loaded PC: 1614 full lists, 1736 -> 3361 clean()
        per second (6000 candidates, 78 % of them with a problem)."""
        exact = Exact(self.board, self.rules)
        rng = random.Random(5)
        minx, miny, maxx, maxy = self.board.outline.bounds
        nets, layers = self.board.nets(), self.board.copper_layers
        candidates = []
        for number in range(600):
            x, y = rng.uniform(minx + 1, maxx - 1), rng.uniform(miny + 1, maxy - 1)
            if number % 4 == 3:
                candidates.append(via(rng.choice(nets), (x, y), layers=(layers[0], layers[-1])))
            else:
                candidates.append(track(rng.choice(nets), rng.choice(layers), (x, y),
                                        (x + rng.uniform(-1.5, 1.5), y + rng.uniform(-1.5, 1.5))))
        full = [exact.check([c]) for c in candidates]
        self.assertGreater(sum(1 for problems in full if len(problems) > 1), 100, "many candidates have several problems")
        self.assertEqual([exact.check([c], limit=1) for c in candidates], [problems[:1] for problems in full])
        self.assertEqual([exact.check([c], limit=2) for c in candidates], [problems[:2] for problems in full])
        self.assertEqual([exact.clean([c]) for c in candidates], [not problems for problems in full])
        pair = [candidates[0], candidates[1], candidates[2]]
        self.assertEqual(exact.check(pair, limit=1), exact.check(pair)[:1])
        self.assertEqual(exact.check([candidates[0]]), full[0], "and a check without a limit is whole again afterwards")
        started = time.perf_counter()
        for candidate in candidates:
            exact.check([candidate])
        whole = time.perf_counter() - started
        started = time.perf_counter()
        for candidate in candidates:
            exact.clean([candidate])
        self.assertLess(time.perf_counter() - started, whole * 1.05)


PW = BENCH / "pw_test1" / "route" / "test1.kicad_pcb"       # a rectangle on Margin, stroke 0.15 mm, left side at x = 100


class MarginGraphics(unittest.TestCase):
    """Copper beside a graphic on the Margin layer: KiCad measures to the DRAWN line (the centre line widened by
    half the stroke), to an Edge.Cuts graphic to the centre line. Found by CHECKER-B's verification of B-306:
    Exact measured to the centre line of both and called clean what KiCad rejects inside the half stroke."""

    def setUp(self):
        self.exact = Exact(Board.load(PW), FixedRules(edge=0.5))

    def edge(self, x):
        problems = self.exact.check([track("NEW", "F.Cu", (x, 124.0), (x, 126.0), width=0.2)])
        return [p for p in problems if p["type"] == "copper_edge_clearance"]

    def test_margin_zero_beside_a_margin_graphic_counts_its_stroke(self):
        # left of the rectangle: centre line at x = 100, drawn line down to 99.925; the track's copper ends at x + 0.1
        at = 100.0 - 0.075 - 0.5 - 0.1
        self.assertEqual(self.edge(at), [], "exactly the clearance from the drawn line is clean")
        found = self.edge(at + 0.0005)
        self.assertEqual(len(found), 1)
        self.assertAlmostEqual(found[0]["value"], 0.4995, places=6)
        self.assertAlmostEqual(found[0]["limit"], 0.5, places=6)
        self.assertEqual(len(self.edge(100.0 - 0.5 - 0.1)), 1, "the clearance from the centre line is not enough")

    def test_the_rows_for_a_raster_carry_the_half_stroke(self):
        rows = self.exact.edge_rows()
        self.assertEqual([round(radius, 4) for _, radius in rows], [0.0, 0.075])       # the outline, the rectangle
        self.assertEqual(rows[1][0].geom_type, "LineString")
        self.assertAlmostEqual(rows[1][0].length, 2 * (40.89 + 68.59), places=2)
        self.assertEqual(self.exact.edge.geom_type, "MultiLineString")                 # centre lines, as before


def candidate_groups(board, count, seed):
    """`count` groups: a track from a pad of its own net, in 30 % with a via at the far end (see the module text)."""
    rng = random.Random(seed)
    pads = [pad for pad in board.pads() if pad.net and pad.copper_layers]
    outline = board.outline
    groups = []
    while len(groups) < count:
        pad = rng.choice(pads)
        layer = rng.choice(list(pad.copper_layers))
        angle, length = rng.uniform(0, 2 * math.pi), rng.uniform(0.3, 3.0)
        start = (round(pad.pos[0], 4), round(pad.pos[1], 4))
        end = (round(start[0] + length * math.cos(angle), 4), round(start[1] + length * math.sin(angle), 4))
        if outline is not None and not outline.covers(Point(end)):
            continue
        group = [track(pad.net, layer, start, end, width=rng.choice([0.15, 0.2, 0.3, 0.5, 1.0]))]
        if rng.random() < 0.3:
            size, drill = rng.choice([(0.4, 0.2), (0.6, 0.3)])
            group.append(via(pad.net, end, size=size, drill=drill, layers=(board.copper_layers[0], board.copper_layers[-1])))
        groups.append(group)
    return groups


def box_of(group):
    xs, ys, radius = [], [], 0.0
    for candidate in group:
        if candidate["kind"] == "track":
            xs += [candidate["start"][0], candidate["end"][0]]
            ys += [candidate["start"][1], candidate["end"][1]]
            radius = max(radius, candidate["width"] / 2.0)
        else:
            xs.append(candidate["at"][0])
            ys.append(candidate["at"][1])
            radius = max(radius, candidate["size"] / 2.0)
    return min(xs) - radius, min(ys) - radius, max(xs) + radius, max(ys) + radius


def batches(groups, per_batch, apart=3.0):
    left, boxes, out = list(range(len(groups))), [box_of(group) for group in groups], []
    while left:
        batch, rest = [], []
        for index in left:
            b = boxes[index]
            if len(batch) < per_batch and all(b[0] - boxes[o][2] > apart or boxes[o][0] - b[2] > apart or
                                              b[1] - boxes[o][3] > apart or boxes[o][1] - b[3] > apart for o in batch):
                batch.append(index)
            else:
                rest.append(index)
        out.append(batch)
        left = rest
    return out


@unittest.skipIf(QUICK, "calls KiCad's DRC many times")
class AgreementWithKiCad(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.work = TMP / f"exact_{uuid.uuid4().hex[:8]}"
        cls.work.mkdir(parents=True)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.work, ignore_errors=True)

    def compare(self, name: str, file_name: str, per_batch: int = 40):
        from pcbx.checker import drc
        source = BENCH / name / "route"
        folder = self.work / name
        shutil.copytree(source, folder / "row")
        board_path = folder / "row" / file_name
        project = Project.open(board_path)
        board = project.board()
        exact = Exact(board, project.rules())
        groups = candidate_groups(board, GROUPS, seed=1)
        named = {index: set() for index in range(len(groups))}
        for number, batch in enumerate(batches(groups, per_batch)):
            copy = Board.load(board_path)
            uuids = {}
            for index in batch:
                for c in groups[index]:
                    item = copy.add_track(c["net"], c["layer"], c["start"], c["end"], c["width"]) if c["kind"] == "track" \
                        else copy.add_via(c["net"], c["at"], c["size"], c["drill"], layers=c["layers"])
                    uuids[item.uuid] = index
            stage = folder / f"batch_{number}"
            stage.mkdir()
            kicad.copy_project_context(board_path.parent, stage, board_path.stem, with_schematic=False)
            result = drc.run(copy.save(stage / board_path.name), parity=False, refill=True, work_dir=stage / "judge")
            for violation in drc.load_report(result).get("violations", []):
                if violation.get("excluded") or violation.get("type") not in KICAD_TYPES:
                    continue
                for item in violation.get("items", []):
                    if item.get("uuid") in uuids:
                        named[uuids[item["uuid"]]].add(violation["type"])
            shutil.rmtree(stage, ignore_errors=True)
        misses, false_alarms = [], []
        for index, group in enumerate(groups):
            mine = {p["type"] for p in exact.check(group)} - EXACT_ONLY
            if named[index] and not mine:
                misses.append((index, group[0], sorted(named[index])))
            elif mine and not named[index]:
                false_alarms.append((index, group[0], sorted(mine)))
        dirty = sum(1 for types in named.values() if types)
        self.assertEqual(misses, [], f"{name}: Exact calls clean what KiCad's DRC rejects")
        self.assertLessEqual(len(false_alarms), 0.02 * len(groups), f"{name}: {false_alarms[:3]}")
        self.assertGreater(dirty, 0.2 * len(groups), "the candidates must test something")
        self.assertLess(dirty, len(groups), "and some of them must be clean")
        return len(groups), dirty, len(false_alarms)

    def test_beside_a_margin_graphic_kicad_measures_to_the_drawn_line(self):
        """Five tracks left of pw_test1's rectangle on Margin (stroke 0.15 mm; the project's edge clearance is 0),
        their copper 0.000, 0.040, 0.074, 0.076 and 0.120 mm from the rectangle's CENTRE line: KiCad reports the
        first three, and so must Exact."""
        from pcbx.checker import drc
        folder = self.work / "margin"
        shutil.copytree(BENCH / "pw_test1" / "route", folder / "row")
        board_path = folder / "row" / "test1.kicad_pcb"
        project = Project.open(board_path)
        board = project.board()
        exact = Exact(board, project.rules())
        clearance = float(project.rules().board.get("edge_clearance") or 0.0)
        net = board.nets()[0]
        steps = [0.000, 0.040, 0.074, 0.076, 0.120]
        candidates = [track(net, "F.Cu", (100.0 - clearance - step - 0.1, y), (100.0 - clearance - step - 0.1, y + 1.5), 0.2)
                      for step, y in zip(steps, (64.0, 80.0, 96.0, 112.0, 126.0))]
        copy = Board.load(board_path)
        uuids = [copy.add_track(c["net"], c["layer"], c["start"], c["end"], c["width"]).uuid for c in candidates]
        stage = folder / "ladder"
        stage.mkdir()
        kicad.copy_project_context(board_path.parent, stage, board_path.stem, with_schematic=False)
        result = drc.run(copy.save(stage / board_path.name), parity=False, refill=True, work_dir=stage / "judge")
        named = set()
        for violation in drc.load_report(result).get("violations", []):
            if violation.get("type") == "copper_edge_clearance" and not violation.get("excluded"):
                named |= {item.get("uuid") for item in violation.get("items", [])}
        theirs = [uuid in named for uuid in uuids]
        mine = [any(p["type"] == "copper_edge_clearance" for p in exact.check([c])) for c in candidates]
        self.assertEqual(theirs, [True, True, True, False, False], "KiCad counts half the stroke of 0.15 mm")
        self.assertEqual(mine, theirs)

    def test_text_on_a_copper_layer_is_copper_without_a_net(self):
        """CASE-061 / D-141: KiCad's DRC counts text on a copper layer as copper of no net. complex_hierarchy has
        'Complex hierarchy Demo' on F.Cu; the board model lists it under copper_graphics as a box (net ''), and
        Exact takes copper_graphics into its copper table. Three tracks of +12V, 0.25 mm wide, on F.Cu:
          across the letters (y = 69.0)          KiCad: an error with the PCB text, under one of two names (below);
                                                 Exact: shorting_items
          above the box of the model (y = 63.5)  clean of the text for both
          in the box, above the letters (65.6)   KiCad: clean; Exact refuses it - the model's box is wider than
                                                 the letters, so Exact errs on the safe side only.
        KiCad's NAME for the track across the letters follows the order of the two uuids (measured 2026-12-02,
        KiCad 9.0.6): it tests the pair with the lower uuid first and calls an overlap shorting_items only when
        the SECOND item has a net. A track whose uuid is one below the text's is a `clearance` break ('actual
        0.0000 mm', items track, text); one above, `shorting_items` ('nets <no net> and +12V', items text, track).
        The copper is the same. This test used to lay its tracks with random uuids and expect shorting_items: it
        was red in 22 % of its runs (the text's uuid begins 376f). It lays the track both ways now; Exact does not
        guess KiCad's order and says shorting_items."""
        from pcbx.checker import drc
        folder = self.work / "text"
        shutil.copytree(BENCH / "complex_hierarchy" / "route", folder / "row")
        board_path = folder / "row" / "complex_hierarchy.kicad_pcb"
        project = Project.open(board_path)
        board = project.board()
        texts = [graphic for graphic in board.copper_graphics if graphic.get("kind") == "text" and graphic["layer"] == "F.Cu"]
        self.assertEqual([(graphic["net"], graphic["owner"]) for graphic in texts], [("", None)])
        exact = Exact(board, project.rules())
        candidates = [track("+12V", "F.Cu", (165.0, y), (180.0, y), width=0.25) for y in (69.0, 63.5, 65.6)]
        found = re.search(r'\(gr_text "Complex hierarchy\\nDemo"\s*\(at [^)]*\)\s*\(layer "F\.Cu"\)\s*\(uuid "([0-9a-f-]{36})"\)',
                          board_path.read_text(encoding="utf-8"))
        self.assertIsNotNone(found, "the text on F.Cu and its uuid")
        text_uuid = uuid.UUID(found.group(1))
        theirs, orders = {}, {}
        for side, step in (("below", -1), ("above", 1)):
            copy = Board.load(board_path)
            made = [copy.add_track(c["net"], c["layer"], c["start"], c["end"], c["width"]).uuid for c in candidates]
            across = str(uuid.UUID(int=text_uuid.int + step))
            stage = folder / f"stage_{side}"
            stage.mkdir()
            kicad.copy_project_context(board_path.parent, stage, board_path.stem, with_schematic=False)
            saved = copy.save(stage / board_path.name)
            written = saved.read_bytes()
            self.assertEqual(written.count(made[0].encode("ascii")), 1)
            saved.write_bytes(written.replace(made[0].encode("ascii"), across.encode("ascii")))
            uuids = [across] + made[1:]
            result = drc.run(saved, parity=False, refill=True, work_dir=stage / "judge")
            named = {item: set() for item in uuids}
            for violation in drc.load_report(result).get("violations", []):
                items = violation.get("items", [])
                if violation.get("excluded") or not any("text" in item.get("description", "").lower() for item in items):
                    continue
                for item in items:
                    if item.get("uuid") in named:
                        named[item["uuid"]].add(violation["type"])
                if across in [item.get("uuid") for item in items]:
                    orders[side] = ["track" if item.get("uuid") == across else "text" for item in items]
            theirs[side] = [named[item] for item in uuids]
        self.assertEqual(theirs["below"], [{"clearance"}, set(), set()], "the track's uuid one below the text's")
        self.assertEqual(theirs["above"], [{"shorting_items"}, set(), set()], "the track's uuid one above the text's")
        self.assertEqual(orders, {"below": ["track", "text"], "above": ["text", "track"]})
        mine = [{p["type"] for p in exact.check([c]) if p["other"].startswith("graphic") and p["other_net"] == ""}
                for c in candidates]
        self.assertEqual(mine, [{"shorting_items"}, set(), {"shorting_items"}])
        self.assertFalse(exact.clean([candidates[0]]))

    def test_pw_test1(self):
        self.compare(*AGREEMENT_BOARDS[0])

    def test_synth_led_2layer(self):
        self.compare(*AGREEMENT_BOARDS[1], per_batch=12)

    def test_public_devobordo(self):
        self.compare(*AGREEMENT_BOARDS[2], per_batch=25)

    def test_h743_fc(self):
        self.compare(*AGREEMENT_BOARDS[3])


if __name__ == "__main__":
    unittest.main()
