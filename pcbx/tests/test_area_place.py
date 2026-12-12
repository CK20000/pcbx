"""
The parts of an area are placed INSIDE its polygon (pcbx.area.place, `pcbx area place`) - task A-102, F1-2.

  * the scene of the block loop's own tests (fixture place_loop: three blocks, sixteen parts off the board, one fixed
    connector): a block is placed in a box - every part of it inside the polygon less its margin, on a place the
    model calls legal, every rule distance kept (measured here on the pads, not with the scoring code), nothing else
    moved; the same call gives the same places;
  * a polygon with a slanted edge; an area whose parts stand on the back alone; the ways out of the controller's
    pins kept free before its capacitors are set, and not kept when that is switched off;
  * a box that is too small for every part (D-040 (2)): each is refused before the placer looks at a place - no pass
    is made, the result says why per part and at once; the parts stand EXACTLY where they stood, none is placed
    outside, the result says `not_all_placed` and `save` refuses unless the partial board is asked for;
  * a box that holds only some of the parts: the area is tried again as a whole with a place kept for every anchor
    first, and the pass that leaves the fewest stands; a part larger than the box is refused, the others are placed;
  * the measure beside it (`unconfined`): the same parts with nothing that keeps them in - v1's placer;
  * behind its switch: without V2-AREA-PLACE nothing is placed;
  * `pcbx area place` prints ONE JSON document, writes its run folder and nothing into the project; KiCad's own code
    moves the parts, KiCad's DRC names no courtyards_overlap and no error the input does not have; exit 1 where a
    part has no place, exit 2 for an area that does not exist and with the switch off;
  * without PCBX_QUICK: a board whose project counts its silkscreen (public_rp2040_minimal, the controller's block):
    the references KiCad's DRC finds on a pad once their parts are placed are hidden, and no error is added;
  * without PCBX_QUICK: the sheet /Power/ of the owner's flight controller (50 parts: the 48 its sheet draws and two
    capacitors whose footprints carry its path - KiCad's own answer, pcbx.area.select) in the box of the designer's
    own placement of it - from the area file, and from a rule area `pcbx:power` drawn on the board (KiCad 9's own
    form: its placement source names the sheet).

PCBX_QUICK=1 (run_tests.py --quick) leaves out the flight controller: its two runs take minutes.
"""
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
import uuid
from pathlib import Path

import yaml
from shapely.ops import unary_union

from pcbx import improve, sexpr
from pcbx.area import SWITCH, Area, AreaError, AreaSet, Index, natural_key, rule_area_expr
from pcbx.area import place as place_module
from pcbx.area.place import SWITCH as PLACE_SWITCH
from pcbx.board import Board
from pcbx.place import legal
from pcbx.project import Project

ROOT = Path(__file__).resolve().parent.parent.parent
TMP = ROOT / "tmp"
QUICK = os.environ.get("PCBX_QUICK") == "1"
FIXTURE = ROOT / "pcbx" / "tests" / "fixtures" / "c" / "place_loop.kicad_pcb"
H743_PLACE = ROOT / "bench" / "boards" / "h743_fc" / "place" / "H743_FC.kicad_pro"
RP2040_PLACE = ROOT / "bench" / "boards" / "public_rp2040_minimal" / "place" / "RP2040_minimal.kicad_pro"
# the box of the designer's own placement of the controller's block on that board, grown by 1 mm
RP2040_MCU_BOX = [(90.041, 87.02), (111.725, 87.02), (111.725, 116.716), (90.041, 116.716)]
# the fixture's board is (100, 100) - (160, 140); the connector J1 stands at its left edge
BUCK_BOX = [(132, 104), (156, 104), (156, 126), (132, 126)]
MCU_BOX = [(108, 102), (134, 102), (134, 132), (108, 132)]
CUT_BOX = [(130, 104), (156, 104), (156, 126), (142, 126), (130, 114)]       # the lower left corner is cut off
TINY_BOX = [(140, 110), (141.2, 110), (141.2, 111.2), (140, 111.2)]          # 1.2 x 1.2 mm: no part with two pads fits
SMALL_BOX = [(140, 110), (145, 110), (145, 114), (140, 114)]                  # 5 x 4 mm: the buck's IC and its inductor, no more
SMALLER_BOX = [(140, 110), (144.5, 110), (144.5, 114.5), (140, 114.5)]        # 4.5 x 4.5 mm: the inductor is larger than it
# the box of the designer's own placement of the sheet /Power/ on the flight controller, grown by 1 mm
H743_POWER_BOX = [(132.3, 92.14), (161.51, 92.14), (161.51, 121.5), (132.3, 121.5)]
TOL = 1e-6

_ENV_BEFORE = {}


def setUpModule():
    """The two switches are tried for the time of this module, however it was started."""
    _ENV_BEFORE["try"] = os.environ.get(improve.ENV_TRY)
    tried = [name.strip() for name in (_ENV_BEFORE["try"] or "").split(",") if name.strip()]
    os.environ[improve.ENV_TRY] = ",".join(dict.fromkeys(tried + [SWITCH, PLACE_SWITCH]))


def tearDownModule():
    if _ENV_BEFORE.get("try") is None:
        os.environ.pop(improve.ENV_TRY, None)
    else:
        os.environ[improve.ENV_TRY] = _ENV_BEFORE["try"]


def sha(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def without_uuids(text: str) -> str:
    """A board file's text with every uuid blanked: what two files have in common whose items KiCad numbered anew."""
    return re.sub(r'\(uuid "[0-9a-fA-F-]*"\)', '(uuid "")', text)


def fixture_classes() -> dict:
    return json.loads(FIXTURE.with_suffix(".classes.json").read_text(encoding="utf-8"))


def scene(blocks=("U2_buck",), polygon=BUCK_BOX, sides=None):
    """A fresh project of the fixture, its index and the area of the named blocks. -> (project, index, area)"""
    project = Project.open(FIXTURE)
    index = Index(project, classes=fixture_classes())
    picked = index.resolve(blocks=list(blocks))
    one = Area("box", polygon, ["F.Cu", "B.Cu"], picked.parts, sides=sides, selection=picked.asked)
    return project, index, one


def placed_scene(blocks=("U2_buck",), polygon=BUCK_BOX, sides=None, **options):
    project, index, one = scene(blocks, polygon, sides)
    before = {key: part.pose for key, part in index.model.parts.items()}
    result = place_module.place(project, one, index=index, classes=index.classes, **options)
    return one, before, result


def body_of(model, key):
    """Everything of a part that has to lie in its area - made here from the model's own geometry: the courtyards as
    drawn, the pad copper, the holes."""
    part = model.parts[key]
    shapes = [court for court in model.courts_now(part).values() if not court.is_empty]
    shapes += [pad.polygon() for pad in part.fp.pads if pad.copper_layers]
    shapes += [pad.hole() for pad in part.fp.pads if pad.hole() is not None]
    return unary_union(shapes)


def assert_inside(case, one, result):
    """Every placed part lies in the polygon less the margin; nothing is reported outside."""
    case.assertEqual(result.outside, [])
    margin = float(result.margin.value)
    case.assertGreaterEqual(margin, 0.0)
    room = one.shape().buffer(-margin) if margin > 0 else one.shape()
    for key in result.placed:
        case.assertTrue(room.buffer(TOL).covers(body_of(result.model, key)), key)


def assert_others_stand(case, before, result):
    """No part outside the selection has moved, and no selected part that keeps its place."""
    for key, pose in before.items():
        if key not in result.movable:
            case.assertEqual(result.model.parts[key].pose, pose, key)


def gap(model, ref_a, net_a, ref_b, net_b) -> float:
    """Copper to copper, the nearest pads of two parts on the named nets (the judge's measure of E4)."""
    pads_a = [pad.polygon() for pad in model.parts[ref_a].fp.pads if pad.net == net_a]
    pads_b = [pad.polygon() for pad in model.parts[ref_b].fp.pads if pad.net == net_b]
    return float(unary_union(pads_a).distance(unary_union(pads_b)))


_BUCK = {}


def buck_run():
    """The block of the buck converter in its box, placed once: (area, poses before, Placement)."""
    if not _BUCK:
        _BUCK["run"] = placed_scene()
    return _BUCK["run"]


class TestABlockInABox(unittest.TestCase):
    """place_loop: the block U2_buck (the converter, its inductor, its input and output capacitor) in a box."""

    @classmethod
    def setUpClass(cls):
        cls.files = sorted(path.name for path in FIXTURE.parent.iterdir())
        cls.hash = sha(FIXTURE)
        cls.area, cls.before, cls.result = buck_run()

    def test_every_part_stands_inside_the_area_on_a_legal_place(self):
        result = self.result
        self.assertEqual(result.state, "placed")
        self.assertEqual(sorted(result.movable, key=natural_key), ["C6", "C7", "L1", "U2"])
        self.assertEqual(sorted(result.placed, key=natural_key), ["C6", "C7", "L1", "U2"])
        self.assertEqual((result.unplaced, result.kept, result.rejects), ([], [], []))
        assert_inside(self, self.area, result)
        verdicts = legal.check_all(result.model, refs=result.placed)
        self.assertEqual({ref: verdict.text() for ref, verdict in verdicts.items() if not verdict.ok}, {})
        # the area is a kind of the model's own answer: outside the box the same part has no legal place
        x0, y0, x1, y1 = self.area.bounds()
        there = result.model.legal("C6", x1 + 2.0, (y0 + y1) / 2.0)
        self.assertFalse(there.ok)
        self.assertIn("area", there.kinds())

    def test_every_rule_distance_is_kept(self):
        result, model = self.result, self.result.model
        self.assertEqual(result.over, [])
        # measured again on the pads: the switch pin to the inductor (E7 a: |dx| + |dy| of the pad centres, 3.0 mm),
        # the input capacitor at the converter's supply pin and the output capacitor at the inductor (E4: 3.0 mm)
        switch = next(pad for pad in model.parts["U2"].fp.pads if pad.net == "/SW")
        coil = min((pad for pad in model.parts["L1"].fp.pads if pad.net == "/SW"),
                   key=lambda pad: abs(pad.pos[0] - switch.pos[0]) + abs(pad.pos[1] - switch.pos[1]))
        self.assertLessEqual(abs(coil.pos[0] - switch.pos[0]) + abs(coil.pos[1] - switch.pos[1]), 3.0 + TOL)
        self.assertLessEqual(gap(model, "C6", "VIN", "U2", "VIN"), 3.0 + TOL)
        self.assertLessEqual(gap(model, "C7", "/5V", "L1", "/5V"), 3.0 + TOL)

    def test_nothing_else_moved_and_nothing_was_written(self):
        assert_others_stand(self, self.before, self.result)
        self.assertEqual(sorted(path.name for path in FIXTURE.parent.iterdir()), self.files)
        self.assertEqual(sha(FIXTURE), self.hash)
        # the parts that were not selected still lie off the board: an area places its own parts and no other
        outline = self.result.model.outline
        away = [key for key in self.before if key not in self.result.movable and not self.result.model.is_placed(key)]
        self.assertEqual(len(away), 12)
        for key in away:
            self.assertFalse(outline.intersects(self.result.model.parts[key].fp.courtyard()), key)

    def test_the_result_is_a_json_document_without_a_clock(self):
        data = self.result.as_dict()
        text = json.dumps(data)
        self.assertEqual((data["area"], data["state"], data["confined"]), ("box", "placed", True))
        self.assertEqual((data["selected"], data["to_place"], data["placed"]), (4, 4, 4))
        self.assertEqual([entry["part"] for entry in data["parts"]], ["C6", "C7", "L1", "U2"])
        for entry in data["parts"]:
            self.assertEqual(entry["block"], "U2_buck")
            self.assertEqual(entry["at"], [round(value, 4) for value in self.result.model.parts[entry["part"]].pose[:2]])
            self.assertIn(entry["side"], ("F", "B"))
        self.assertEqual((data["unplaced"], data["over_a_limit"], data["outside"], data["break_a_hard_rule"]), ([], [], [], []))
        self.assertEqual(data["copper_left_behind"], [])
        self.assertEqual(data["margin"]["key"], "area.margin")
        self.assertTrue(data["margin"]["reason"])
        self.assertLessEqual(data["room"]["usable_mm2"], data["room"]["area_mm2"])
        self.assertLess(data["room"]["to_place_mm2"], data["room"]["usable_mm2"])
        self.assertEqual([block["id"] for block in data["blocks"]], ["U2_buck"])
        self.assertNotIn("seconds", text)                         # the seconds are apart: a result carries no clock
        self.assertNotIn("log", data)
        # one pass over the area was enough: every part found its place in it
        self.assertEqual([(entry["pass"], entry["stands"], entry["placed"], entry["unplaced"]) for entry in data["passes"]],
                         [(1, True, 4, [])])
        timing = self.result.timing()
        self.assertEqual(sorted(timing), ["blocks", "passes", "seconds"])
        self.assertEqual((list(timing["blocks"]), len(timing["passes"])), (["U2_buck"], 1))
        self.assertTrue(self.result.lines)

    def test_the_same_call_gives_the_same_places(self):
        _area, _before, again = placed_scene()
        self.assertEqual(json.dumps(again.as_dict()), json.dumps(self.result.as_dict()))

    def test_take_back_leaves_the_board_as_it_was(self):
        one, before, result = placed_scene()
        self.assertEqual(result.state, "placed")
        result.take_back()
        for key, pose in before.items():
            self.assertEqual(result.model.parts[key].pose, pose, key)
        self.assertEqual(result.model.moves(), [])


class TestOtherAreas(unittest.TestCase):
    def test_a_polygon_with_a_slanted_edge(self):
        one, before, result = placed_scene(polygon=CUT_BOX)
        self.assertEqual((result.state, len(result.placed)), ("placed", 4))
        assert_inside(self, one, result)                          # the slanted edge is held like the straight ones
        assert_others_stand(self, before, result)
        verdicts = legal.check_all(result.model, refs=result.placed)
        self.assertEqual({ref: verdict.text() for ref, verdict in verdicts.items() if not verdict.ok}, {})

    def test_the_controllers_block_and_the_ways_out_of_its_pins(self):
        one, before, result = placed_scene(blocks=("U1_mcu",), polygon=MCU_BOX)
        self.assertEqual(result.state, "placed", result.as_dict()["unplaced"])
        self.assertEqual(sorted(result.placed, key=natural_key), sorted(result.movable, key=natural_key))
        self.assertIn("U1", result.placed)
        assert_inside(self, one, result)
        assert_others_stand(self, before, result)
        self.assertEqual((result.over, result.rejects), ([], []))
        # both supply pins of the controller have a 100 nF capacitor within 1.0 mm (check E4), measured on the pads
        model = result.model
        small = unary_union([pad.polygon() for ref in ("C1", "C2") for pad in model.parts[ref].fp.pads if pad.net == "+3V3"])
        for pad in model.parts["U1"].fp.pads:
            if pad.net == "+3V3":
                self.assertLessEqual(pad.polygon().distance(small), 1.0 + TOL, pad.name)
        # the ways out: the USB pair leaves the block (the connector is another block) - a lane was kept free in
        # front of those pins while the capacitors were set, and none is left in the model afterwards
        ways = {entry["anchor"]: entry for entry in result.as_dict()["ways_out"]}
        self.assertIn("U1", ways)
        self.assertGreaterEqual(ways["U1"]["kept"], 1)
        self.assertFalse([entry for entry in model.custom_keepouts if entry.get("rule") == place_module.WAYS_RULE])
        # ... and without them: the same parts, as legal, and no way is named
        _one, _before, plain = placed_scene(blocks=("U1_mcu",), polygon=MCU_BOX, ways=False)
        self.assertEqual(plain.state, "placed")
        self.assertEqual(plain.as_dict()["ways_out"], [])
        assert_inside(self, one, plain)

    def test_an_area_on_the_back_alone(self):
        one, before, result = placed_scene(sides=["B"])
        self.assertEqual(one.sides, ["B"])
        self.assertEqual((result.state, len(result.placed)), ("placed", 4))
        assert_inside(self, one, result)
        for key in result.placed:
            part = result.model.parts[key]
            if not part.fp.through_hole:                          # a through-hole part stays on its side, everywhere
                self.assertEqual(part.fp.side, "B", key)

    def test_an_area_that_lies_outside_the_board_or_names_an_unknown_part(self):
        project, index, one = scene()
        outside = Area("off", [(300, 300), (320, 300), (320, 320), (300, 320)], ["F.Cu", "B.Cu"], one.parts)
        with self.assertRaises(AreaError) as caught:
            place_module.place(project, outside, index=index, classes=index.classes)
        self.assertIn("outside the board", str(caught.exception))
        unknown = Area("who", BUCK_BOX, ["F.Cu", "B.Cu"], ["U2", "Q77"])
        with self.assertRaises(AreaError) as caught:
            place_module.place(project, unknown, index=index, classes=index.classes)
        self.assertIn("Q77", str(caught.exception))
        self.assertEqual(index.model.moves(), [])                  # nothing was moved for either


class TestTheRoomFromTheEdgeAndThePartsThatKeepTheirPlace(unittest.TestCase):
    def test_a_part_keeps_half_of_the_widest_track_out_of_its_pads_from_the_edge(self):
        """The track out of a pad: as wide as the net's track on the pad's layer, never wider than the pad itself."""
        one, _before, result = buck_run()
        margin = float(result.margin.value)
        rules = result.outcome.rules or {}
        chosen = 0.05                                             # the room pcbx adds to every place it chooses
        for key in result.placed:
            room = result.edge_room[key]
            self.assertGreaterEqual(room, margin)
            widest = 0.0                                          # measured here on the pads (no net of this board lives on a plane)
            for pad in result.model.parts[key].fp.pads:
                per_layer = (rules.get("nets") or {}).get(pad.net, {}).get("width_mm") or {}
                asked = [float(per_layer[layer]) for layer in pad.copper_layers if layer in one.layers and layer in per_layer]
                if pad.net and asked:
                    widest = max(widest, min(max(asked), min(pad.w, pad.h)))
            self.assertAlmostEqual(room, max(margin, widest / 2.0 + chosen), places=4, msg=key)
            inner = one.shape().buffer(-room).buffer(TOL)
            self.assertTrue(inner.covers(body_of(result.model, key)), key)
        data = result.as_dict()
        self.assertEqual(data["room"]["edge_mm"]["margin"], margin)
        named = {key for keys in data["room"]["edge_mm"]["half_the_widest_track_out_of_its_pads"].values() for key in keys}
        self.assertEqual(named, {key for key in result.placed if result.edge_room[key] > margin + 1e-9})

    def test_the_trunk_of_a_net_is_no_measure_of_a_small_pad(self):
        """A net that asks for a trunk of 34 mm (a motor phase) leaves a 0603 resistor's pad as wide as that pad, no
        wider: the resistor keeps half its pad from the edge - not 17 mm (esc_rev1's six sense resistors found no
        place in any area that way)."""
        project, index, one = scene()
        model = index.model
        key = "C6"
        nets = {pad.net for pad in model.parts[key].fp.pads if pad.net}
        huge = {"nets": {net: {"width_mm": {"F.Cu": 34.0, "B.Cu": 34.0}} for net in nets}}
        _usable, usable_of, edge_room = place_module.rooms(model, one, [key], huge, index.classes, None, 0.1, 0.05)
        across = max(min(pad.w, pad.h) for pad in model.parts[key].fp.pads if pad.net)
        self.assertAlmostEqual(edge_room[key], across / 2.0 + 0.05, places=4)
        self.assertLess(edge_room[key], 2.0)
        self.assertFalse(usable_of[key].is_empty)

    def test_a_selected_part_that_keeps_its_place_outside_leaves_the_area_unplaced(self):
        """The connector J1 stands at the left edge of the board and is never moved: selected for a box elsewhere, it
        is named, and the area is not placed with it."""
        project, index, one = scene()
        picked = index.resolve(blocks=["U2_buck"], refs=["J1"])
        with_connector = Area("box", BUCK_BOX, ["F.Cu", "B.Cu"], picked.parts, selection=picked.asked)
        before = index.model.parts["J1"].pose
        result = place_module.place(project, with_connector, index=index, classes=index.classes)
        self.assertEqual(result.kept, ["J1"])
        self.assertEqual(result.kept_outside, ["J1"])
        self.assertEqual(result.state, "not_all_placed")
        self.assertEqual(sorted(result.placed, key=natural_key), ["C6", "C7", "L1", "U2"])     # the others are placed
        self.assertEqual(result.model.parts["J1"].pose, before)
        data = result.as_dict()
        self.assertEqual((data["kept_outside"], data["unplaced"]), (["J1"], []))
        self.assertEqual([(entry["part"], entry["inside"]) for entry in data["kept_their_place"]], [("J1", False)])
        with self.assertRaises(AreaError):
            result.save(TMP / "never_written.kicad_pcb")
        # a box drawn round the connector as well: it is inside, and the area is placed
        x0, y0, x1, y1 = result.model.parts["J1"].fp.courtyard().bounds
        wide = [(x0 - 1.0, min(y0 - 1.0, 104.0)), (156, min(y0 - 1.0, 104.0)), (156, max(y1 + 1.0, 126.0)), (x0 - 1.0, max(y1 + 1.0, 126.0))]
        project, index, _one = scene()
        round_it = Area("box", wide, ["F.Cu", "B.Cu"], picked.parts, selection=picked.asked)
        again = place_module.place(project, round_it, index=index, classes=index.classes)
        self.assertEqual((again.kept, again.kept_outside), (["J1"], []))
        self.assertEqual(again.state, "placed", again.as_dict()["unplaced"])


class TestABoxThatIsTooSmall(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.area, cls.before, cls.result = placed_scene(polygon=TINY_BOX)

    def test_the_parts_stand_exactly_where_they_stood(self):
        result = self.result
        self.assertEqual(result.state, "not_all_placed")
        self.assertEqual((result.placed, result.outside), ([], []))
        self.assertEqual(sorted(result.unplaced, key=natural_key), ["C6", "C7", "L1", "U2"])
        for key, pose in self.before.items():
            self.assertEqual(result.model.parts[key].pose, pose, key)
        self.assertEqual(result.model.moves(), [])                 # KiCad has nothing to move: the board is the input's
        data = result.as_dict()
        self.assertEqual([entry["part"] for entry in data["unplaced"]], ["C6", "C7", "L1", "U2"])
        for entry in data["unplaced"]:
            # D-040 (2): every part is LARGER THAN THE BOX and is refused before the placer looks at a place - or, for
            # a part with a wide track, no box is left once its room from the edge is kept
            self.assertTrue("larger than the room the area leaves it" in entry["why"] or "nothing of the area is left" in entry["why"],
                            entry)
            self.assertEqual((entry["on_board"], entry["old_place_taken_by"]), (False, []))
            self.assertGreater(entry["courtyard_mm2"], 0.0)
        self.assertEqual(data["to_place"], 4)
        # no part can stand in the box: the placer is not started, no pass is made, and the result says why
        self.assertEqual(sorted(result.refused, key=natural_key), ["C6", "C7", "L1", "U2"])
        self.assertEqual((data["passes"], data["blocks"], result.timing()["passes"]), ([], [], []))
        self.assertTrue(any("NO PART CAN STAND IN IT" in line for line in result.lines), result.lines)

    def test_such_an_area_is_not_saved_as_a_placement(self):
        TMP.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=TMP) as folder:
            with self.assertRaises(AreaError) as caught:
                self.result.save(Path(folder) / "placed.kicad_pcb")
            self.assertIn("is not placed", str(caught.exception))
            self.assertFalse((Path(folder) / "placed.kicad_pcb").exists())
            written = self.result.save(Path(folder) / "look.kicad_pcb", partial=True)
            self.assertTrue(written.is_file())


class TestABoxThatHoldsOnlySomeOfTheParts(unittest.TestCase):
    def test_the_area_is_tried_again_with_a_place_kept_for_every_anchor(self):
        """The module text, point 6: a first pass that placed SOME parts and left others is followed by a pass that
        keeps a place for more anchors before the first block; the pass that leaves the fewest stands - the earlier
        one where they leave as many."""
        _one, before, result = placed_scene(polygon=SMALL_BOX)
        self.assertEqual((result.state, result.refused), ("not_all_placed", {}))
        self.assertEqual((sorted(result.placed), sorted(result.unplaced)), (["L1", "U2"], ["C6", "C7"]))
        passes = result.as_dict()["passes"]
        self.assertEqual([(entry["pass"], entry["placed"], entry["stands"]) for entry in passes], [(1, 2, True), (2, 2, False)])
        self.assertIn("anchor", passes[1]["way"])
        for key in ("C6", "C7"):                                   # what found no place stands exactly where it stood
            self.assertEqual(result.model.parts[key].pose, before[key], key)
        assert_inside(self, _one, result)

    def test_a_part_larger_than_the_box_is_refused_and_the_others_are_placed(self):
        """D-040 (2): the inductor cannot stand in 4.5 x 4.5 mm whatever is placed beside it - it is refused before
        the placer starts (no half minute of search for it), the parts that fit are placed in ONE pass."""
        _one, before, result = placed_scene(polygon=SMALLER_BOX)
        self.assertEqual(sorted(result.refused), ["L1"])
        self.assertIn("larger than the room the area leaves it", result.refused["L1"])
        self.assertEqual((result.state, sorted(result.placed), result.unplaced), ("not_all_placed", ["C6", "C7", "U2"], ["L1"]))
        self.assertEqual(result.model.parts["L1"].pose, before["L1"])
        data = result.as_dict()
        self.assertEqual([(entry["pass"], entry["placed"]) for entry in data["passes"]], [(1, 3)])
        self.assertEqual([entry["why"] for entry in data["unplaced"]], [result.refused["L1"]])


class TestTheMeasureBesideIt(unittest.TestCase):
    def test_unconfined_is_v1s_placer_on_the_same_parts(self):
        project, index, one = scene()
        before = {key: part.pose for key, part in index.model.parts.items()}
        free = place_module.unconfined(project, one, index=index, classes=index.classes)
        self.assertFalse(free.confined)
        self.assertEqual(free.as_dict()["confined"], False)
        self.assertEqual(sorted(free.placed, key=natural_key), ["C6", "C7", "L1", "U2"])     # the same parts, all placed
        assert_others_stand(self, before, free)
        self.assertFalse(getattr(free.model, "keep_in", None))     # nothing kept them in
        verdicts = legal.check_all(free.model, refs=free.placed)
        self.assertEqual({ref: verdict.text() for ref, verdict in verdicts.items() if not verdict.ok}, {})
        # what it calls `outside` is measured as the placement measures `inside`: against the polygon less the room
        # each part keeps from the edge (the margin, or half the widest track out of its pads)
        self.assertEqual(sorted(free.outside),
                         sorted(key for key in free.placed
                                if not free.usable_of[key].buffer(TOL).covers(body_of(free.model, key))))
        for key in free.placed:
            self.assertGreaterEqual(free.edge_room[key], float(free.margin.value))


class TestTheSwitch(unittest.TestCase):
    def test_without_the_switch_nothing_is_placed(self):
        project, index, one = scene()
        TMP.mkdir(parents=True, exist_ok=True)
        tried, file_before = os.environ.get(improve.ENV_TRY), os.environ.get(improve.ENV_FILE)
        with tempfile.TemporaryDirectory(dir=TMP) as folder:
            source = Path(file_before) if file_before else improve.FILE
            raw = (yaml.safe_load(source.read_text(encoding="utf-8")) or {}) if source.is_file() else {}
            raw["kept"] = [name for name in raw.get("kept") or [] if str(name) != PLACE_SWITCH]
            off_file = Path(folder) / "improvements_without_the_switch.yaml"
            off_file.write_text(yaml.safe_dump(raw), encoding="utf-8")
            try:
                os.environ[improve.ENV_FILE] = str(off_file)
                os.environ[improve.ENV_TRY] = ",".join(name for name in (tried or "").split(",")
                                                       if name.strip() and name.strip() != PLACE_SWITCH)
                with self.assertRaises(AreaError) as caught:
                    place_module.place(project, one, index=index, classes=index.classes)
                self.assertIn(PLACE_SWITCH, str(caught.exception))
            finally:
                if file_before is None:
                    os.environ.pop(improve.ENV_FILE, None)
                else:
                    os.environ[improve.ENV_FILE] = file_before
                os.environ[improve.ENV_TRY] = tried or ""
                improve.reload()
        self.assertEqual(index.model.moves(), [])


def run_area(case, *arguments, switches=(SWITCH, PLACE_SWITCH), off_file=None, timeout=3600):
    """`python -m pcbx.area ...` as a process of its own, hidden, stdin closed -> (exit code, the ONE document)."""
    environment = dict(os.environ)
    environment[improve.ENV_TRY] = ",".join(switches)
    if off_file is not None:
        environment[improve.ENV_FILE] = str(off_file)
    done = subprocess.run([sys.executable, "-m", "pcbx.area", *map(str, arguments)], cwd=str(ROOT), env=environment,
                          capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=timeout,
                          creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    try:
        document = json.loads(done.stdout)                 # ONE JSON document, and nothing else, on stdout
    except ValueError:
        case.fail(f"stdout is no JSON document (exit {done.returncode}): {done.stdout[-400:]!r} | {done.stderr[-1500:]}")
    case.assertEqual(list(document), ["ok", "command", "version", "exit_code", "result", "warnings", "errors"])
    case.assertEqual((document["exit_code"], document["ok"]), (done.returncode, done.returncode == 0))
    case.assertEqual(document["command"], "area " + str(arguments[0]))
    return done.returncode, document


def area_file(folder: Path, project_path: Path, classes, area_id: str, polygon, **selection) -> Path:
    """An area file with ONE area of the named selection, written into `folder` (never beside the project)."""
    project = Project.open(project_path)
    index = Index(project, classes=classes)
    picked = index.resolve(**selection)
    one = Area(area_id, polygon, ["F.Cu", "B.Cu"], picked.parts, selection=picked.asked)
    path = Path(folder) / f"{project.name}_{area_id}.pcbx_areas.json"
    AreaSet(project.name, [one]).save(path)
    return path


class TestTheCommand(unittest.TestCase):
    """`pcbx area place` on the fixture: KiCad moves the parts and is asked about the board."""

    @classmethod
    def setUpClass(cls):
        TMP.mkdir(parents=True, exist_ok=True)
        cls.folder = tempfile.TemporaryDirectory(dir=TMP)
        cls.home = Path(cls.folder.name)
        cls.files = sorted(path.name for path in FIXTURE.parent.iterdir())
        cls.hash = sha(FIXTURE)
        cls.areas = area_file(cls.home, FIXTURE, fixture_classes(), "buck", BUCK_BOX, blocks=["U2_buck"])

    @classmethod
    def tearDownClass(cls):
        cls.folder.cleanup()

    def test_place_writes_its_run_folder_and_kicad_finds_no_fault(self):
        out = self.home / "out_buck"
        code, document = run_area(self, "place", FIXTURE.with_suffix(".kicad_pro"), "--id", "buck", "--areas", self.areas,
                                  "--out", out)
        self.assertEqual((code, document["errors"]), (0, []), document)
        result = document["result"]
        self.assertEqual((result["area"], result["state"], result["placed"], result["to_place"]), ("buck", "placed", 4, 4))
        self.assertEqual((result["outside"], result["unplaced"]), ([], []))
        # the run folder: the board KiCad moved the parts on, the project beside it, the areas, the record
        self.assertEqual(result["board"], "place_loop.kicad_pcb")
        self.assertEqual(Path(result["out"]), out.resolve())
        for name in ("place_loop.kicad_pcb", "place_loop.kicad_pro", "place_loop.pcbx_areas.json", "area_buck.place.json",
                     "area_buck.drc_before.json", "area_buck.drc_after.json", "classes.json", "currents.yaml",
                     "layer_plan.json", "rules.json"):
            self.assertTrue((out / name).is_file(), name)
            self.assertIn(name, result["files"])
        self.assertFalse((out / "drc").exists())                   # the judge's scratch is gone, its reports stay
        self.assertEqual(result["input_sha256"], self.hash)
        self.assertEqual(result["board_sha256"], sha(out / "place_loop.kicad_pcb"))
        self.assertNotEqual(result["board_sha256"], self.hash)
        first_board = (out / "place_loop.kicad_pcb").read_text(encoding="utf-8")
        # nothing was written into the project
        self.assertEqual(sorted(path.name for path in FIXTURE.parent.iterdir()), self.files)
        self.assertEqual(sha(FIXTURE), self.hash)
        # the board as KiCad wrote it has the parts where the document says, and every other part where it was
        placed, source = Board.load(out / "place_loop.kicad_pcb"), Board.load(FIXTURE)
        named = {entry["part"]: entry for entry in result["parts"]}
        self.assertEqual(sorted(named), ["C6", "C7", "L1", "U2"])
        shape = Area("buck", BUCK_BOX, ["F.Cu", "B.Cu"]).shape()
        for fp in placed.footprints:
            there = source.fp(fp.ref)
            if fp.ref in named:
                self.assertAlmostEqual(fp.x, named[fp.ref]["at"][0], places=4, msg=fp.ref)
                self.assertAlmostEqual(fp.y, named[fp.ref]["at"][1], places=4, msg=fp.ref)
                self.assertEqual(fp.side, named[fp.ref]["side"], fp.ref)
                self.assertTrue(shape.covers(fp.courtyard()), fp.ref)
            else:
                self.assertEqual((round(fp.x, 6), round(fp.y, 6), fp.side), (round(there.x, 6), round(there.y, 6), there.side), fp.ref)
                self.assertAlmostEqual((fp.rot - there.rot + 180.0) % 360.0 - 180.0, 0.0, places=6, msg=fp.ref)
        # KiCad's own DRC, the input and the placed board: no courtyards overlap, no error the input does not have
        drc = result["drc"]
        self.assertTrue(drc["asked"])
        self.assertEqual((drc["ok"], drc["added"]), (True, {}))
        self.assertEqual(drc["courtyards_overlap"][1], 0)
        self.assertLessEqual(drc["errors"][1], drc["errors"][0])
        # the record in the run folder: the document's result, and beside it the log and the seconds
        record = json.loads((out / "area_buck.place.json").read_text(encoding="utf-8"))
        self.assertEqual({key: record[key] for key in result}, result)
        self.assertTrue(record["log"])
        self.assertIn("seconds", record["timing"])
        self.assertEqual((record["errors"], record["warnings"]), (document["errors"], document["warnings"]))
        # the areas of the run folder are the ones that were read
        self.assertEqual(AreaSet.load(out / "place_loop.pcbx_areas.json"), AreaSet.load(self.areas))
        # a second run into the same folder replaces the first - what the first wrote and the second does not is gone -
        # and gives the same places
        code, again = run_area(self, "place", FIXTURE, "--id", "buck", "--areas", self.areas, "--out", out, "--no-drc")
        self.assertEqual(code, 0, again)
        self.assertEqual(again["result"]["parts"], result["parts"])
        # ... on the same board: KiCad gives a new uuid to every item of this fixture that carries none (51 of them) -
        # a board KiCad has saved once has them all - and nothing else differs between the two files
        self.assertEqual(without_uuids((out / "place_loop.kicad_pcb").read_text(encoding="utf-8")), without_uuids(first_board))
        self.assertEqual(again["result"]["drc"], {"asked": False, "why": "--no-drc"})
        self.assertFalse((out / "area_buck.drc_after.json").exists())
        self.assertEqual(sorted(path.name for path in out.iterdir() if path.is_file() and not path.name.startswith(".")),
                         sorted(name for name in again["result"]["files"] if "/" not in name))

    def test_a_part_without_a_place_is_exit_1_and_the_result_is_there(self):
        areas = area_file(self.home, FIXTURE, fixture_classes(), "tiny", TINY_BOX, blocks=["U2_buck"])
        out = self.home / "out_tiny"
        code, document = run_area(self, "place", FIXTURE, "--id", "tiny", "--areas", areas, "--out", out)
        self.assertEqual(code, 1, document)
        self.assertEqual([error["code"] for error in document["errors"]], ["open"])
        self.assertEqual(document["errors"][0]["parts"], ["C6", "C7", "L1", "U2"])
        self.assertIn("grow the area", document["errors"][0]["message"])
        self.assertIn("NO PART CAN STAND IN IT", document["errors"][0]["message"])      # D-040 (2): said before the placer
        self.assertEqual(document["result"]["passes"], [])
        result = document["result"]
        self.assertEqual((result["state"], result["placed"], result["outside"]), ("not_all_placed", 0, []))
        self.assertEqual(result["drc"]["asked"], False)
        self.assertEqual(result["board_sha256"], self.hash)        # nothing found a place: the board is the input's
        self.assertEqual(sha(FIXTURE), self.hash)

    def test_what_cannot_be_used_is_exit_2_and_writes_nothing(self):
        out = self.home / "out_none"
        code, document = run_area(self, "place", FIXTURE, "--id", "nowhere", "--areas", self.areas, "--out", out)
        self.assertEqual((code, document["result"], document["errors"][0]["code"]), (2, None, "input"))
        self.assertIn("no area 'nowhere'", document["errors"][0]["message"])
        self.assertIn("buck", document["errors"][0]["message"])     # it says what there is
        self.assertFalse(out.exists())
        code, document = run_area(self, "place", FIXTURE, "--id", "bad id", "--areas", self.areas, "--out", out)
        self.assertEqual((code, document["errors"][0]["code"]), (2, "input"))
        self.assertFalse(out.exists())
        # the project folder itself is never the run folder
        code, document = run_area(self, "place", FIXTURE, "--id", "buck", "--areas", self.areas, "--out", FIXTURE.parent)
        self.assertEqual((code, document["errors"][0]["code"]), (2, "input"))
        self.assertIn("HR-OUT-01", document["errors"][0]["message"])
        self.assertEqual(sorted(path.name for path in FIXTURE.parent.iterdir()), self.files)
        # a folder that holds something else is not taken either
        other = self.home / "holds_something"
        other.mkdir()
        (other / "notes.txt").write_text("mine", encoding="utf-8")
        code, document = run_area(self, "place", FIXTURE, "--id", "buck", "--areas", self.areas, "--out", other)
        self.assertEqual((code, document["errors"][0]["code"]), (2, "input"))
        self.assertEqual(sorted(path.name for path in other.iterdir()), ["notes.txt"])

    def test_with_the_switch_off_the_command_refuses(self):
        source = Path(os.environ[improve.ENV_FILE]) if os.environ.get(improve.ENV_FILE) else improve.FILE
        raw = (yaml.safe_load(source.read_text(encoding="utf-8")) or {}) if source.is_file() else {}
        raw["kept"] = [name for name in raw.get("kept") or [] if str(name) != PLACE_SWITCH]
        off_file = self.home / f"improvements_without_{uuid.uuid4().hex[:8]}.yaml"
        off_file.write_text(yaml.safe_dump(raw), encoding="utf-8")
        out = self.home / "out_off"
        code, document = run_area(self, "place", FIXTURE, "--id", "buck", "--areas", self.areas, "--out", out,
                                  switches=(SWITCH,), off_file=off_file)
        self.assertEqual((code, document["result"]), (2, None))
        self.assertEqual((document["errors"][0]["code"], document["errors"][0]["switch"]), ("input", PLACE_SWITCH))
        self.assertFalse(out.exists())


@unittest.skipIf(QUICK, "PCBX_QUICK: the two areas of the flight controller take minutes")
class TestTheFlightControllersPowerSheet(unittest.TestCase):
    """H743, the unplaced benchmark input: the 50 parts of the sheet /Power/ in the box the designer placed 48 of them
    in (two capacitors stand on the sheet on the board alone: the schematic draws them elsewhere)."""

    @classmethod
    def setUpClass(cls):
        TMP.mkdir(parents=True, exist_ok=True)
        cls.folder = tempfile.TemporaryDirectory(dir=TMP)
        cls.home = Path(cls.folder.name)
        cls.hash = sha(H743_PLACE.with_suffix(".kicad_pcb"))

    @classmethod
    def tearDownClass(cls):
        cls.folder.cleanup()

    def test_from_the_area_file_with_kicads_drc(self):
        areas = area_file(self.home, H743_PLACE, None, "power", H743_POWER_BOX, sheets=["/Power/"])
        out = self.home / "out_power"
        code, document = run_area(self, "place", H743_PLACE, "--id", "power", "--areas", areas, "--out", out)
        result = document["result"]
        self.assertIsNotNone(result, document["errors"])
        self.assertEqual((result["selected"], result["to_place"]), (50, 50))
        self.assertEqual((result["state"], result["placed"], result["outside"]), ("placed", 50, []), result["unplaced"])
        drc = result["drc"]
        self.assertTrue(drc["asked"])
        self.assertEqual(drc["courtyards_overlap"], [0, 0])
        self.assertEqual((drc["ok"], drc["added"]), (True, {}))
        self.assertNotIn("refused", [error["code"] for error in document["errors"]])
        self.assertIn(code, (0, 1), document["errors"])            # 1 only for a part where a hard rule is broken
        self.assertEqual(sha(H743_PLACE.with_suffix(".kicad_pcb")), self.hash)
        shape = Area("power", H743_POWER_BOX, ["F.Cu", "B.Cu"]).shape()
        placed = Board.load(out / "H743_FC.kicad_pcb")
        for entry in result["parts"]:
            self.assertTrue(shape.covers(placed.fp(entry["part"]).courtyard()), entry["part"])

    def test_from_a_rule_area_drawn_on_the_board(self):
        """KiCad 9's own form: a rule area named pcbx:power whose placement source is the sheet /Power/ - no area
        file at all. The board that carries it is a copy; the parts are the sheet's."""
        copy = Project.open(H743_PLACE).copy_to(self.home / "with_rule_area")
        document = sexpr.load(copy.pcb_path)
        drawn = Area("power", H743_POWER_BOX, ["F.Cu", "B.Cu"], selection={"sheets": ["/Power/"]})
        node = sexpr.build(rule_area_expr(drawn, board_name=copy.name), indent=1, style=document.style)
        text = document.dumps()
        cut = text.rindex(")")
        copy.pcb_path.write_text(text[:cut] + node.dumps() + "\n" + text[cut:], encoding="utf-8", newline="")
        out = self.home / "out_rule_area"
        code, answer = run_area(self, "place", copy.pro_path, "--id", "power", "--out", out, "--no-drc")
        result = answer["result"]
        self.assertIsNotNone(result, answer["errors"])
        self.assertEqual((result["selected"], result["to_place"]), (50, 50))
        self.assertEqual((result["state"], result["placed"], result["outside"]), ("placed", 50, []), result["unplaced"])
        self.assertIn(code, (0, 1), answer["errors"])
        kept = AreaSet.load(out / "H743_FC.pcbx_areas.json")       # the rule area joined the areas of the run folder
        self.assertEqual(kept.ids(), ["power"])
        self.assertEqual(kept.area("power").source["kind"], "kicad_rule_area")
        self.assertEqual(len(kept.area("power").parts), 50)


@unittest.skipIf(QUICK, "PCBX_QUICK: the controller's block of the RP2040 board takes minutes")
class TestABoardWhoseProjectCountsItsSilkscreen(unittest.TestCase):
    """public_rp2040_minimal counts silk_overlap and silk_over_copper as ERRORS. A part that is placed takes its
    reference with it: six of them come to lie on a pad opening - findings the input does not have. The command hides
    those texts in the board it writes, as `pcbx place` does (pcbx.place.silk), and KiCad's DRC adds no error."""

    def test_the_texts_kicad_names_are_hidden_and_no_error_is_added(self):
        TMP.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=TMP) as folder:
            home = Path(folder)
            areas = area_file(home, RP2040_PLACE, None, "mcu", RP2040_MCU_BOX, blocks=["U3_mcu"])
            out = home / "out_mcu"
            code, document = run_area(self, "place", RP2040_PLACE, "--id", "mcu", "--areas", areas, "--out", out)
            result = document["result"]
            self.assertIsNotNone(result, document["errors"])
            self.assertEqual((code, document["errors"]), (0, []), document["errors"])
            self.assertEqual((result["state"], result["selected"], result["placed"], result["outside"]), ("placed", 18, 18, []))
            silk = result["silkscreen"]
            self.assertIn("silk_over_copper", silk["judged"])
            self.assertGreaterEqual(len(silk["hidden"]), 1)
            placed = {entry["part"] for entry in result["parts"]}
            for entry in silk["hidden"]:
                self.assertIn(entry["part"], placed)                  # a text of a part this run placed, never another's
                self.assertIn(entry["type"], silk["judged"])
            self.assertEqual(silk["left_without_a_text"], {})
            self.assertTrue(any("silkscreen texts" in text for text in document["warnings"]), document["warnings"])
            drc = result["drc"]
            self.assertEqual((drc["asked"], drc["ok"], drc["added"]), (True, True, {}))
            self.assertEqual(drc["courtyards_overlap"][1], 0)
            # the board of the run folder is the one with the texts hidden: its hash is the one the document names
            self.assertEqual(result["board_sha256"], sha(out / "RP2040_minimal.kicad_pcb"))
            self.assertEqual(sha(RP2040_PLACE.with_suffix(".kicad_pcb")), self.input_hash)

    @classmethod
    def setUpClass(cls):
        cls.input_hash = sha(RP2040_PLACE.with_suffix(".kicad_pcb"))


if __name__ == "__main__":
    unittest.main()
