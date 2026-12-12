"""
The sides the parts of an area TAKE (pcbx.area.place.sides_to_take, task A-129, behind V2-AREA-ONE-SIDE).

An area names the sides its parts MAY take - both, wherever it names both outer copper layers - and the placer was
handed them as the sides they take: the controller's block of public_rp2040_minimal.place and
public_devobordo.place, placed again in its box, had 16 of 18 and 16 of 23 parts on the back, where v1's own place
stage has all on the front; 15 of the 25 failing rows of the class `end_boxed_in` the proofs left were a connection
between a pad on the front and such a part on the back. v1's rule for a board - the back is used where the board uses
it already, or where one side has not the room - is read on the area:

  * THE RULE (no board): an area that names one side keeps it; parts that stand on both sides already take both;
    parts whose courtyards are more than the fill of the usable ground take both; else the ONE side they stand on -
    and what is said names the numbers;
  * THE PLACEMENT on the scene of the block loop's own tests (fixture place_loop, the controller's block, an area that
    names both sides): WITH the switch every part of the block is placed on the front, inside the area, legal, and
    the result says `sides: {named, taken, why}`; WITHOUT it the result has no such key and the loop is handed the
    sides the area names - the bytes of today;
  * ONE SIDE THAT HAS NOT THE PLACES GIVES WAY: in a box where the front alone leaves parts without a place the whole
    area is tried again with every side it names - never fewer parts placed than without the rule - and the result
    says which pass stands and why;
  * an area on the back alone, and the measure `unconfined`, are what they were.
"""
import os
import unittest
from types import SimpleNamespace
from unittest import mock

from shapely.geometry import box

from pcbx import improve
from pcbx.area import SWITCH, Area
from pcbx.area import place as place_module
from pcbx.area.place import ONE_SIDE_SWITCH
from pcbx.area.place import SWITCH as PLACE_SWITCH
from pcbx.tests import test_area_place as scenes

_ENV_BEFORE = {}


def setUpModule():
    """V2-AREA and V2-AREA-PLACE are tried for the time of this module, however it was started; V2-AREA-ONE-SIDE is
    set by each case (`tried`, `not_tried`): what a case says holds whatever the caller tries and the tree keeps."""
    _ENV_BEFORE["try"] = os.environ.get(improve.ENV_TRY)
    tried = [name.strip() for name in (_ENV_BEFORE["try"] or "").split(",") if name.strip()]
    os.environ[improve.ENV_TRY] = ",".join(dict.fromkeys(tried + [SWITCH, PLACE_SWITCH]))


def tearDownModule():
    if _ENV_BEFORE.get("try") is None:
        os.environ.pop(improve.ENV_TRY, None)
    else:
        os.environ[improve.ENV_TRY] = _ENV_BEFORE["try"]


def switch(state: bool):
    """`improve.on` answers `state` for V2-AREA-ONE-SIDE - and False for the finer rule of task A-130
    (V2-AREA-SIDE-BY-NET: a part at a time; it has its own cases in pcbx/tests/test_area_side_by_net.py, and with it a
    tight box takes a pass more); every other switch is what it is."""
    real = improve.on
    answers = {ONE_SIDE_SWITCH: state, getattr(place_module, "SIDE_BY_NET_SWITCH", None): False}
    return mock.patch.object(improve, "on", side_effect=lambda name: answers[name] if name in answers else real(name))


def tried():
    return switch(True)


def not_tried():
    return switch(False)


def stub(sides_of_parts: dict, areas_mm2: float = 2.0):
    """A model that knows where its parts stand and how large they are: {key: side} -> the model."""
    return SimpleNamespace(parts={key: SimpleNamespace(fp=SimpleNamespace(side=side), area=areas_mm2)
                                  for key, side in sides_of_parts.items()})


def area_of(parts, sides=None, layers=("F.Cu", "B.Cu")):
    return Area("box", [(0, 0), (20, 0), (20, 10), (0, 10)], list(layers), list(parts), sides=sides)


class TheRule(unittest.TestCase):
    """`sides_to_take(model, area, to_place, usable, fill) -> (sides, said)` - no board, no placer."""

    USABLE = box(1, 1, 19, 9)                                   # 144 mm2

    def test_the_one_side_the_parts_stand_on_where_it_has_the_room(self):
        parts = ["C1", "C2", "U1"]
        model = stub({key: "F" for key in parts})
        sides, said = place_module.sides_to_take(model, area_of(parts), parts, self.USABLE, 0.95)
        self.assertEqual(sides, ["F"])
        self.assertIn("keep side F, where all 3 of them stand", said)
        self.assertIn("6.0 mm2 of courtyards on 144.0 mm2", said)
        # ... and the back, where that is the side they stand on
        model = stub({key: "B" for key in parts})
        self.assertEqual(place_module.sides_to_take(model, area_of(parts), parts, self.USABLE, 0.95)[0], ["B"])

    def test_parts_that_stand_on_both_sides_already_take_both(self):
        model = stub({"C1": "F", "C2": "B", "U1": "F"})
        sides, said = place_module.sides_to_take(model, area_of(["C1", "C2", "U1"]), ["C1", "C2"], self.USABLE, 0.95)
        self.assertEqual(sides, ["F", "B"])
        self.assertIn("they stand on both already (1 on B, 2 on F)", said)
        # a part that keeps its place counts as one that is placed: the area uses the back where it stands there
        model = stub({"C1": "F", "J1": "B"})
        self.assertEqual(place_module.sides_to_take(model, area_of(["C1", "J1"]), ["C1"], self.USABLE, 0.95)[0], ["F", "B"])

    def test_one_side_that_has_not_the_room_gives_both(self):
        parts = [f"C{number}" for number in range(1, 11)]
        model = stub({key: "F" for key in parts}, areas_mm2=14.0)          # 140 mm2 of courtyards on 144 mm2
        sides, said = place_module.sides_to_take(model, area_of(parts), parts, self.USABLE, 0.95)
        self.assertEqual(sides, ["F", "B"])
        self.assertIn("their courtyards are 140.0 mm2 and one side has 144.0 mm2", said)
        self.assertIn("more than 0.95 of it", said)
        # under the fill one side still holds them: 136 mm2, where 0.95 of 144 is 136.8
        model = stub({key: "F" for key in parts}, areas_mm2=13.6)
        self.assertEqual(place_module.sides_to_take(model, area_of(parts), parts, self.USABLE, 0.95)[0], ["F"])
        # only the parts TO PLACE need room: one that keeps its place has it
        model = stub({key: "F" for key in parts}, areas_mm2=14.0)
        self.assertEqual(place_module.sides_to_take(model, area_of(parts), parts[:5], self.USABLE, 0.95)[0], ["F"])

    def test_an_area_that_names_one_side_keeps_it(self):
        parts = ["C1", "C2"]
        model = stub({key: "F" for key in parts})
        for named in (["B"], ["F"]):
            sides, said = place_module.sides_to_take(model, area_of(parts, sides=named), parts, self.USABLE, 0.95)
            self.assertEqual(sides, named)
            self.assertIn(f"side {named[0]}: the one the area names", said)

    def test_parts_the_model_does_not_know_decide_nothing(self):
        model = stub({"C1": "F"})
        self.assertEqual(place_module.sides_to_take(model, area_of(["C1", "X9"]), ["C1"], self.USABLE, 0.95)[0], ["F"])


# the fixture's board is (100, 100) - (160, 140); the controller's block U1_mcu has eight parts to place (62.7 mm2 of
# courtyards), all on the front as the board comes
TIGHT_BOX = [(110, 104), (119, 104), (119, 113), (110, 113)]          # 9 x 9 mm: the front alone leaves one without a place
FULL_BOX = [(110, 104), (118.5, 104), (118.5, 112.5), (110, 112.5)]   # 8.5 x 8.5 mm: the courtyards are over 0.95 of it


def placed_with(state: bool, blocks=("U1_mcu",), polygon=None, sides=None, **options):
    """The block placed in its box with V2-AREA-ONE-SIDE tried or not. -> (area, poses before, result, the sides the
    loop was handed pass by pass)."""
    handed = []
    real = place_module.Loop

    def loop(*args, **kwargs):
        handed.append(None if kwargs.get("sides") is None else list(kwargs["sides"]))
        return real(*args, **kwargs)

    with switch(state), mock.patch.object(place_module, "Loop", side_effect=loop):
        one, before, result = scenes.placed_scene(blocks=blocks, polygon=polygon or scenes.MCU_BOX, sides=sides, **options)
    return one, before, result, handed


def sides_of(result) -> dict:
    found = {}
    for key in result.placed:
        found.setdefault(result.model.parts[key].fp.side, []).append(key)
    return {side: sorted(keys, key=scenes.natural_key) for side, keys in found.items()}


class ThePlacement(unittest.TestCase):
    """`place` on the fixture place_loop: the controller's block in an area that names both sides."""

    def test_with_the_switch_every_part_of_the_block_is_placed_on_the_side_they_stand_on(self):
        one, before, result, handed = placed_with(True)
        self.assertEqual(one.sides, ["F", "B"])                              # the area MAY use both
        self.assertEqual(handed, [["F"]])                                    # ... and the loop is handed the front
        self.assertEqual((result.state, len(result.placed)), ("placed", 8))
        self.assertEqual(sorted(sides_of(result)), ["F"])
        scenes.assert_inside(self, one, result)
        told = result.as_dict()
        self.assertEqual((told["sides"]["named"], told["sides"]["taken"]), (["F", "B"], ["F"]))
        self.assertIn("keep side F, where all 8 of them stand", told["sides"]["why"])
        self.assertEqual(len(told["passes"]), 1)
        for key, pose in before.items():                                     # nothing else moved
            if key not in result.movable:
                self.assertEqual(result.model.parts[key].pose, pose, key)

    def test_without_the_switch_the_loop_is_handed_the_sides_the_area_names_and_the_result_has_no_such_key(self):
        one, _before, result, handed = placed_with(False)
        self.assertEqual(handed, [["F", "B"]])
        self.assertEqual((result.state, len(result.placed)), ("placed", 8))
        self.assertNotIn("sides", result.as_dict())
        # what the rule answers on this scene: the placer puts the block's capacitors on the back where it may
        self.assertIn("B", sides_of(result))

    def test_the_same_placement_twice_is_the_same_document(self):
        first = placed_with(True)[2].as_dict()
        second = placed_with(True)[2].as_dict()
        self.assertEqual(first, second)

    def test_one_side_that_has_not_the_places_gives_way_to_the_sides_the_area_names(self):
        one, _before, result, handed = placed_with(True, polygon=TIGHT_BOX)
        self.assertEqual(handed[:2], [["F"], ["F", "B"]])                    # the front first, then the whole area again
        told = result.as_dict()
        first, second = told["passes"][0], told["passes"][1]
        self.assertEqual((first["stands"], len(first["unplaced"]) >= 1), (False, True))
        self.assertIn("every side the area names (F/B)", second["way"])
        self.assertEqual((second["stands"], second["unplaced"]), (True, []))
        self.assertEqual((result.state, len(result.placed)), ("placed", 8))
        scenes.assert_inside(self, one, result)
        self.assertEqual(told["sides"]["taken"], ["F", "B"])
        self.assertIn(f"side F alone left {len(first['unplaced'])} of them without a place", told["sides"]["why"])
        # NEVER FEWER PARTS PLACED THAN WITHOUT THE RULE - here the very places
        _one, _before, plain, plain_handed = placed_with(False, polygon=TIGHT_BOX)
        self.assertEqual(plain_handed, [["F", "B"]])
        self.assertEqual(len(plain.placed), len(result.placed))
        self.assertEqual(plain.as_dict()["parts"], told["parts"])

    def test_one_side_that_has_not_the_room_is_not_tried(self):
        one, _before, result, handed = placed_with(True, polygon=FULL_BOX)
        self.assertEqual(handed, [["F", "B"]])                               # one pass, with both
        told = result.as_dict()
        self.assertEqual((result.state, len(told["passes"])), ("placed", 1))
        self.assertEqual(told["sides"]["taken"], ["F", "B"])
        self.assertIn("more than 0.95 of it", told["sides"]["why"])
        _one, _before, plain, _handed = placed_with(False, polygon=FULL_BOX)
        self.assertEqual(plain.as_dict()["parts"], told["parts"])

    def test_an_area_on_the_back_alone_is_what_it_was(self):
        one, _before, result, handed = placed_with(True, blocks=("U2_buck",), polygon=scenes.BUCK_BOX, sides=["B"])
        self.assertEqual((one.sides, handed), (["B"], [["B"]]))
        self.assertEqual((result.state, len(result.placed)), ("placed", 4))
        for key in result.placed:
            part = result.model.parts[key]
            if not part.fp.through_hole:
                self.assertEqual(part.fp.side, "B", key)
        told = result.as_dict()["sides"]
        self.assertEqual((told["named"], told["taken"]), (["B"], ["B"]))
        self.assertIn("the one the area names", told["why"])

    def test_the_measure_beside_it_is_v1s_placer_as_it_is(self):
        project, index, one = scenes.scene(blocks=("U1_mcu",), polygon=scenes.MCU_BOX)
        handed = []
        real = place_module.Loop

        def loop(*args, **kwargs):
            handed.append(kwargs.get("sides"))
            return real(*args, **kwargs)

        with tried(), mock.patch.object(place_module, "Loop", side_effect=loop):
            measure = place_module.unconfined(project, one, index=index, classes=index.classes)
        self.assertEqual(handed, [None])                                     # v1's own sides: nothing is handed
        self.assertNotIn("sides", measure.as_dict())


if __name__ == "__main__":
    unittest.main()
