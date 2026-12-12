"""
Tests of pcbx.place.planes (task B-509, switch L-725): the pour keep-out a footprint carries against the planes of
the board.

    python -m unittest pcbx.tests.test_place_planes -v          (PCBX_QUICK=1 leaves the anchor search of the row out)

* TestTheRule, TestThePush: the arithmetic on made-up shapes - which fills are protected and with which bound, when a
  place is refused (per connected piece, per layer), where a place is pushed to.
* TestTheBoard: the input of royalblue54l_feather.place (bench/boards, read only). Its module U1 carries a rule area
  that allows no pour on any copper layer; K-501 stood it at (168.0, 105.0) -90 deg and the judge refused the board
  (HR-SI-08: 12.32 mm2 of the VDD plane gone on In2 and on In4). With the switch on that place is not legal and says
  why; pushed, it is flush in the gap the planes leave; with the switch off nothing changes.
* TestTheAnchor: the candidates of U1's block with the switch on - none takes more than the bound from a plane, and
  places off the 1 mm grid are among them.
"""
import os
import unittest
from pathlib import Path
from unittest import mock

import numpy as np
from shapely.geometry import box
from shapely.ops import unary_union

from pcbx import classify
from pcbx.place import candidates, legal, planes
from pcbx.place.model import Model
from pcbx.project import Project

ROOT = Path(__file__).resolve().parent.parent.parent
QUICK = os.environ.get("PCBX_QUICK") == "1"
ROYALBLUE = ROOT / "bench" / "boards" / "royalblue54l_feather" / "place" / "RoyalBlue54L-Feather.kicad_pcb"
K501_PLACE = (168.0, 105.0, -90.0, "F")                 # where the tree's loop stood U1 in K-501 (the row's placement.json)


NOTHING_KEPT = ROOT / "pcbx" / "_runs" / "c" / "planes_test" / "nothing_kept.yaml"


def switched(state: bool):
    """The switch L-725 on or off for a block of code (pcbx.improve reads PCBX_TRY and its file at every question).
    OFF MEANS OFF ALSO ON A TREE THAT KEEPS THE SWITCH (knowledge/improvements.yaml keeps L-725 since the loop kept it,
    2026-12-03: with PCBX_TRY empty alone the rule stayed in force and three tests that ask what holds without it
    failed): the question is then asked with a file that keeps nothing, as pcbx/tests/test_place_thermal.py asks."""
    if state:
        return mock.patch.dict(os.environ, {"PCBX_TRY": planes.SWITCH})
    NOTHING_KEPT.parent.mkdir(parents=True, exist_ok=True)
    if not NOTHING_KEPT.is_file():
        NOTHING_KEPT.write_text("kept: []\nreverted: []\noverrides: {}\n", encoding="utf-8")
    return mock.patch.dict(os.environ, {"PCBX_TRY": "", "PCBX_IMPROVEMENTS_FILE": str(NOTHING_KEPT)})


class Zone:
    def __init__(self, net, layers, fill, outline=None):
        self.net, self.layers, self._fill, self.outline = net, tuple(layers), fill, outline if outline is not None else fill

    def fill(self, layer):
        return self._fill if layer in self.layers else None


class Board:
    """As much of pcbx.board.Board as pcbx.place.planes asks for: 60 x 40 mm, four copper layers."""
    copper_layers = ("F.Cu", "In1.Cu", "In2.Cu", "B.Cu")
    outline = box(0.0, 0.0, 60.0, 40.0)
    keepouts = ()

    def __init__(self, zones):
        self.copper_zones = list(zones)

    def outline_cover(self, zones) -> float:
        return unary_union([zone.outline for zone in zones]).intersection(self.outline).area / self.outline.area

    def supply_planes(self, layer, supply_nets):
        nets = {zone.net for zone in self.copper_zones if zone.net in set(supply_nets) and layer in zone.layers}
        return sorted(net for net in nets if self.outline_cover(
            [zone for zone in self.copper_zones if zone.net == net and layer in zone.layers]) >= 0.8)


class Made:
    """A model as pcbx.place.planes sees one: a board, where copper may be (0.5 mm from the edge), its parts and a
    classification."""
    parts: dict = {}

    def __init__(self, zones):
        self.board = Board(zones)
        self.allowed = Board.outline.buffer(-0.5, join_style="mitre")
        self.classes = {"ground_nets": ["GND"], "supply_nets": ["+3V3"],
                        "nets": {"+5V": {"class": "power_rail"}, "SIG": {"class": "slow_digital"}, "GND": {"class": "gnd"}}}


class Part:
    """A shape with one rule area: 10 x 4 mm, its low-x low-y corner at the part's origin."""
    ref = "U1"

    def __init__(self, layers=("F.Cu", "In1.Cu", "In2.Cu", "B.Cu"), flags=("tracks", "vias", "copperpour"), poly=None):
        self.keepouts = [{"poly": poly if poly is not None else box(0.0, 0.0, 10.0, 4.0), "layers": tuple(layers),
                          "flags": set(flags), "name": "antenna"}]


def refused(model, part, x, y) -> list:
    return [(label, round(float(values[0]), 3), limit) for _places, _name, label, values, limit
            in planes.refused(model, part, np.array([x]), np.array([y]))]


class TestTheRule(unittest.TestCase):
    def setUp(self):
        plane = box(0.0, 0.0, 50.0, 40.0)                               # stops 10 mm before the board's end
        self.zones = [Zone("+3V3", ["In2.Cu"], plane),                  # a plane: 83 % of the outline
                      Zone("+5V", ["In1.Cu"], box(0.0, 0.0, 20.0, 10.0)),            # a region
                      Zone("GND", ["In1.Cu"], box(20.0, 0.0, 50.0, 40.0)),           # ground, half the board: no plane
                      Zone("GND", ["F.Cu", "B.Cu"], plane),                          # pours on the outer layers
                      Zone("SIG", ["In2.Cu"], box(52.0, 0.0, 58.0, 5.0)),            # a zone of a signal net
                      Zone("+3V3", ["In1.Cu"], None, outline=box(30.0, 0.0, 40.0, 40.0))]   # the file has no fill of it
        self.model = Made(self.zones)

    def test_nothing_is_protected_while_the_switch_is_off(self):
        with switched(False):
            self.assertEqual(planes.protected(self.model), [])
            self.assertEqual(refused(self.model, Part(), 20.0, 20.0), [])
            self.assertEqual([found.size for found in planes.flush(self.model, Part(), np.array([45.0]), np.array([20.0]))], [0, 0])

    def test_what_is_protected_mirrors_the_judge(self):
        with switched(True):
            entries = {entry["label"]: entry for entry in planes.protected(self.model)}
        found = {label: entry["limit"] for label, entry in entries.items()}
        cut, ground = planes.bounds_mm2()
        self.assertEqual(found, {"plane +3V3 @ In2.Cu": cut, "region +5V @ In1.Cu": cut, "region +3V3 @ In1.Cu": cut},
                         "supply fills of the inner layers; no pour of an outer layer, no signal zone, no ground that "
                         "is not a plane")
        self.assertEqual((cut, ground), (0.1, 1.0), "the numbers of the knowledge base (HR-SI-08, HR-SI-04)")
        # a zone the board file has no fill of counts with its drawn area inside the board, less the edge clearance
        drawn = entries["region +3V3 @ In1.Cu"]
        self.assertEqual((drawn["from"], drawn["bounds"]), ("the drawn area of the zone", (30.0, 0.5, 40.0, 39.5)))
        self.assertEqual(entries["plane +3V3 @ In2.Cu"]["from"], "the fill of the board file")

    def test_a_rule_area_of_the_board_is_no_copper_of_the_drawn_area(self):
        class Area:
            footprint, active_layers, keepout, outline = "", ("In1.Cu",), {"copperpour": "not_allowed"}, box(30.0, 10.0, 40.0, 20.0)

        model = Made([Zone("+3V3", ["In1.Cu"], None, outline=box(30.0, 0.0, 40.0, 40.0))])
        model.board.keepouts = (Area(),)
        with switched(True):
            self.assertEqual(refused(model, Part(layers=("In1.Cu",)), 30.0, 12.0), [], "where the board allows no pour")
            self.assertEqual(refused(model, Part(layers=("In1.Cu",)), 30.0, 22.0), [("region +3V3 @ In1.Cu", 40.0, 0.1)])

    def test_a_ground_plane_of_an_inner_layer_is_protected_with_its_own_bound(self):
        model = Made([Zone("GND", ["In1.Cu"], box(0.0, 0.0, 50.0, 40.0))])
        with switched(True):
            self.assertEqual([(entry["label"], entry["limit"]) for entry in planes.protected(model)],
                             [("ground plane GND @ In1.Cu", 1.0)])
            self.assertEqual(refused(model, Part(), 49.8, 10.0), [], "0.8 mm2 of a ground plane: within its bound")
            self.assertEqual(refused(model, Part(), 49.7, 10.0), [("ground plane GND @ In1.Cu", 1.2, 1.0)])

    def test_a_place_is_refused_by_what_one_piece_takes(self):
        part = Part()
        with switched(True):
            self.assertEqual(refused(self.model, part, 50.0, 20.0), [], "flush at the end of the plane")
            self.assertEqual(refused(self.model, part, 49.98, 20.0), [], "0.08 mm2: within the judge's tolerance")
            self.assertEqual(refused(self.model, part, 49.9, 20.0), [("plane +3V3 @ In2.Cu", 0.4, 0.1)])
            self.assertEqual(refused(self.model, part, 15.0, 8.0),
                             [("region +5V @ In1.Cu", 10.0, 0.1), ("plane +3V3 @ In2.Cu", 40.0, 0.1)],
                             "every layer the keep-out names is looked at")

    def test_two_small_pieces_are_not_one_cut(self):
        """The judge holds its tolerance against each connected part: two slivers of 0.08 mm2 are no cut."""
        comb = unary_union([box(0.0, 0.0, 50.0, 40.0), box(50.0, 10.0, 50.02, 14.0), box(50.0, 30.0, 50.02, 34.0)])
        model = Made([Zone("+3V3", ["In2.Cu"], comb)])
        tall = Part(poly=box(0.0, 0.0, 10.0, 30.0))
        with switched(True):
            self.assertEqual(refused(model, tall, 50.0, 8.0), [], "0.08 + 0.08 mm2 in two pieces")
            self.assertEqual(refused(model, tall, 49.98, 8.0), [("plane +3V3 @ In2.Cu", 0.76, 0.1)])

    def test_only_a_pour_keepout_on_the_layer_of_the_fill_counts(self):
        with switched(True):
            self.assertEqual(refused(self.model, Part(flags=("tracks", "vias")), 20.0, 20.0), [], "pour is allowed")
            self.assertEqual(refused(self.model, Part(layers=("F.Cu", "B.Cu")), 20.0, 20.0), [], "outer layers only")
            self.assertEqual(refused(self.model, Part(layers=("In1.Cu",)), 20.0, 20.0), [], "no protected fill there")


class TestThePush(unittest.TestCase):
    def setUp(self):
        self.model = Made([Zone("+3V3", ["In2.Cu"], box(0.0, 0.0, 50.0, 40.0))])

    def pushed(self, part, x, y) -> list:
        with switched(True):
            xs, ys = planes.flush(self.model, part, np.array([x]), np.array([y]))
        return sorted(zip(xs.tolist(), ys.tolist()))

    def test_a_place_partly_on_the_plane_is_pushed_off_it(self):
        self.assertEqual(self.pushed(Part(), 44.0, 20.0), [(50.0, 20.0)], "6 mm of the keep-out lie on the plane")
        self.assertEqual(self.pushed(Part(), 48.875, 20.0), [(50.0, 20.0)], "off the grid where it has to be")

    def test_a_place_that_is_free_or_wholly_on_the_plane_is_left(self):
        self.assertEqual(self.pushed(Part(), 50.0, 20.0), [])
        self.assertEqual(self.pushed(Part(), 20.0, 20.0), [], "nowhere near the gap: no direction to push in")

    def test_the_push_goes_along_the_axis_the_copper_comes_from(self):
        model = Made([Zone("+3V3", ["In2.Cu"], box(0.0, 10.0, 60.0, 40.0))])            # a gap of 10 mm at low y
        with switched(True):
            xs, ys = planes.flush(model, Part(), np.array([20.0, 20.0]), np.array([8.0, 3.0]))
        self.assertEqual(sorted(zip(xs.tolist(), ys.tolist())), [(20.0, 6.0)], "up out of the plane; (20, 3) is free")

    def test_a_pushed_place_is_legal_by_the_rule(self):
        for x, y in self.pushed(Part(), 44.0, 20.0):
            with switched(True):
                self.assertEqual(refused(self.model, Part(), x, y), [])


@unittest.skipUnless(ROYALBLUE.exists(), "the benchmark board is not there")
class TestTheBoard(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.project = Project.open(ROYALBLUE)
        cls.classes = classify.classify_nets(cls.project)
        cls.model = Model.open(cls.project, cls.classes)

    def plane_reasons(self, verdict) -> list:
        return [reason for reason in verdict.reasons if "copper pour" in reason.text]

    def test_the_planes_of_the_row(self):
        with switched(True):
            found = {entry["label"]: entry for entry in planes.protected(self.model)}
        self.assertIn("plane VDD @ In2.Cu", found)
        self.assertIn("plane VDD @ In4.Cu", found)
        self.assertEqual({entry["limit"] for label, entry in found.items() if "VDD" in label}, {0.1})
        self.assertFalse([label for label in found if "F.Cu" in label or "B.Cu" in label], "no pour of an outer layer")
        areas = [area for area in self.model.shape("U1", K501_PLACE[2], K501_PLACE[3]).keepouts if "copperpour" in area["flags"]]
        self.assertEqual(len(areas), 1, "U1 carries one rule area that allows no pour")
        self.assertTrue({"In2.Cu", "In4.Cu"} <= set(areas[0]["layers"]))

    def test_the_place_of_k501_is_refused_and_says_why(self):
        x, y, rot, side = K501_PLACE
        with switched(True):
            verdict = legal.check(self.model, "U1", x, y, rot, side)
        found = self.plane_reasons(verdict)
        self.assertFalse(verdict.ok)
        self.assertTrue(found, verdict.text())
        by_plane = {reason.other: reason for reason in found}
        for label in ("plane VDD @ In2.Cu", "plane VDD @ In4.Cu"):
            self.assertIn(label, by_plane)
            self.assertAlmostEqual(by_plane[label].value, 12.32, delta=0.15, msg="what the judge measured in K-501")
            self.assertEqual((by_plane[label].kind, by_plane[label].blocking, by_plane[label].drc, by_plane[label].limit),
                             ("keepout", True, "", 0.1))
        many = legal.check_many(self.model, "U1", [x], [y], rot, side)
        with switched(True):
            refused_many = legal.check_many(self.model, "U1", [x], [y], rot, side)
        self.assertFalse(bool(refused_many.ok[0]))
        self.assertEqual(bool(many.ok[0]), legal.check(self.model, "U1", x, y, rot, side).ok,
                         "with the switch off the rule is not there")

    def test_nothing_changes_while_the_switch_is_off(self):
        x, y, rot, side = K501_PLACE
        with switched(False):
            self.assertEqual(self.plane_reasons(legal.check(self.model, "U1", x, y, rot, side)), [])

    def test_pushed_the_keepout_lies_flush_in_the_gap(self):
        x, y, rot, side = K501_PLACE
        with switched(True):
            shape = self.model.shape("U1", rot, side)
            xs, ys = planes.flush(self.model, shape, np.array([x]), np.array([y]))
            places = sorted(zip(xs.tolist(), ys.tolist()))
            self.assertEqual(len(places), 1, places)
            self.assertAlmostEqual(places[0][0] - x, 1.12, delta=0.02, msg="1.12 mm short, as the cut of K-501 says")
            self.assertEqual(places[0][1], y)
            verdict = legal.check(self.model, "U1", places[0][0], places[0][1], rot, side)
            self.assertEqual(self.plane_reasons(verdict), [], verdict.text())


@unittest.skipIf(QUICK, "PCBX_QUICK=1")
@unittest.skipUnless(ROYALBLUE.exists(), "the benchmark board is not there")
class TestTheAnchor(unittest.TestCase):
    def test_the_candidates_of_the_module_keep_off_the_planes_and_some_are_off_the_grid(self):
        project = Project.open(ROYALBLUE)
        classes = classify.classify_nets(project)
        with switched(True):
            plan = candidates.Plan(project, classes)
            block_id = next(name for name, block in plan.block.items() if block["anchor"] == "U1")
            found = candidates.anchor_places(plan, block_id)
            self.assertGreater(len(found), 0, "the module has a legal place")
            taken = 0.0
            for rot, side in sorted(set(zip(found.rots.tolist(), found.sides.tolist()))):
                pick = (found.rots == rot) & (found.sides == side)
                shape = plan.model.shape("U1", rot, side)
                for _places, _name, _label, values, _limit in planes.refused(plan.model, shape, found.xs[pick], found.ys[pick]):
                    taken = max(taken, float(values.max()))
            self.assertEqual(taken, 0.0, "no candidate takes more than the bound from a plane")
            off_grid = np.abs(found.xs - np.round(found.xs)) + np.abs(found.ys - np.round(found.ys)) > 1e-6
            self.assertTrue(off_grid.any(), "the places flush in the gap are off the 1 mm grid")
        with switched(False):
            plan = candidates.Plan(Project.open(ROYALBLUE), classes)
            before = candidates.anchor_places(plan, block_id)
            on_grid = np.abs(before.xs - np.round(before.xs)) + np.abs(before.ys - np.round(before.ys)) <= 1e-6
            self.assertTrue(on_grid.all(), "with the switch off: the grid, as before")


if __name__ == "__main__":
    unittest.main(verbosity=2)
