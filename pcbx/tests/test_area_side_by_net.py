"""
The small parts of nets that take no via keep the side the area's parts stand on (pcbx.area.place.held_sides,
pcbx.place.candidates.sides_of; task A-130, behind V2-AREA-SIDE-BY-NET).

The placer takes the back for the small parts of a block wherever it may (A-129's measure on the controller's block of
two boards). That is right for a supply pin's capacitor and wrong for a crystal's load capacitor or a pair's series
resistor: a clock and a pair's leg are laid on one layer, and a fine-pitch pin has no via site. So the hold is a part
at a time:

  * THE RULE (no board): a part that is placed now, no through-hole part, with at most four pads, one of them on a net
    of the class clock_crystal or diff_pair, is held on the one side the area's parts stand on; an area that names one
    side, or whose parts stand on both sides already, holds no part;
  * THE PLACER READS IT (pcbx.place.candidates.sides_of): a held part takes its side alone where the plan allows it;
    a model without a hold, a part that is not held and a through-hole part are what they were;
  * THE PLACEMENT on the scene of the block loop's own tests (fixture place_loop, the controller's block: a crystal,
    its two load capacitors, three supply capacitors): WITH the switch the crystal and its load capacitors stand on the
    front and the supply capacitors where the placer puts them; the result says `held: {side, parts, kept, why}`; the
    model carries no hold afterwards. WITHOUT it the result has no such key and the model was never touched;
  * A HOLD THAT LEAVES A PART WITHOUT A PLACE GIVES WAY: the whole area is placed again without it, and the result
    says so - never fewer parts placed than without the rule.
"""
import os
import unittest
from types import SimpleNamespace
from unittest import mock

from pcbx import improve
from pcbx.area import SWITCH, Area
from pcbx.area import place as place_module
from pcbx.area.place import SIDE_BY_NET_SWITCH
from pcbx.area.place import SWITCH as PLACE_SWITCH
from pcbx.place import candidates
from pcbx.tests import test_area_place as scenes

_ENV_BEFORE = {}
CLASSES = {"nets": {"/XI": {"class": "clock_crystal"}, "/XO": {"class": "clock_crystal"}, "/DP": {"class": "diff_pair"},
                    "+3V3": {"class": "power_rail"}, "GND": {"class": "gnd"}, "/EN": {"class": "slow_digital"}}}
TIGHT_BOX = [(110, 104), (119, 104), (119, 113), (110, 113)]          # 9 x 9 mm: the front alone has not the places


def setUpModule():
    """V2-AREA and V2-AREA-PLACE are tried for the time of this module; the switch of this task is set by each case."""
    _ENV_BEFORE["try"] = os.environ.get(improve.ENV_TRY)
    tried = [name.strip() for name in (_ENV_BEFORE["try"] or "").split(",") if name.strip()]
    os.environ[improve.ENV_TRY] = ",".join(dict.fromkeys(tried + [SWITCH, PLACE_SWITCH]))


def tearDownModule():
    if _ENV_BEFORE.get("try") is None:
        os.environ.pop(improve.ENV_TRY, None)
    else:
        os.environ[improve.ENV_TRY] = _ENV_BEFORE["try"]


def switches(by_net: bool):
    """`improve.on` answers `by_net` for V2-AREA-SIDE-BY-NET and False for V2-AREA-ONE-SIDE (the coarser rule of A-129
    is not what is tested here); every other switch is what it is."""
    real = improve.on
    answers = {SIDE_BY_NET_SWITCH: by_net, place_module.ONE_SIDE_SWITCH: False}
    return mock.patch.object(improve, "on", side_effect=lambda name: answers[name] if name in answers else real(name))


def part(side, nets, through_hole=False):
    return SimpleNamespace(fp=SimpleNamespace(side=side, through_hole=through_hole,
                                              pads=[SimpleNamespace(net=net) for net in nets]), area=2.0)


def area_of(parts, sides=None):
    return Area("box", [(0, 0), (20, 0), (20, 10), (0, 10)], ["F.Cu", "B.Cu"], list(parts), sides=sides)


class TheRule(unittest.TestCase):
    """`held_sides(model, area, to_place, classes) -> ({part: side}, said)` - no board, no placer."""

    def block(self, side="F"):
        return {"U1": part(side, ["/XI", "/XO", "/DP", "+3V3", "GND", "/EN", "+3V3", "GND"]),
                "Y1": part(side, ["/XI", "/XO"]), "C4": part(side, ["/XI", "GND"]), "C5": part(side, ["/XO", "GND"]),
                "R9": part(side, ["/DP", "/EN"]), "C1": part(side, ["+3V3", "GND"]), "R2": part(side, ["/EN", "GND"]),
                "J1": part(side, ["/DP", "GND"], through_hole=True)}

    def test_the_small_parts_of_a_clock_and_of_a_pair_are_held_on_the_side_the_parts_stand_on(self):
        parts = self.block()
        held, said = place_module.held_sides(SimpleNamespace(parts=parts), area_of(parts), sorted(parts), CLASSES)
        self.assertEqual(held, {"Y1": "F", "C4": "F", "C5": "F", "R9": "F"})
        self.assertIn("4 small parts of nets that take no via (clock_crystal, diff_pair) keep side F: C4, C5, R9, Y1", said)
        # ... the controller itself (more pads than a small part has), the supply's capacitor, the slow net's
        # resistor and the through-hole connector are not
        for free in ("U1", "C1", "R2", "J1"):
            self.assertNotIn(free, held)
        # on the back, where that is the side they stand on
        parts = self.block("B")
        self.assertEqual(set(place_module.held_sides(SimpleNamespace(parts=parts), area_of(parts), sorted(parts), CLASSES)[0].values()), {"B"})

    def test_only_a_part_that_is_placed_now_is_held(self):
        parts = self.block()
        held, _said = place_module.held_sides(SimpleNamespace(parts=parts), area_of(parts), ["C4", "C1"], CLASSES)
        self.assertEqual(held, {"C4": "F"})

    def test_an_area_whose_parts_stand_on_both_sides_or_that_names_one_side_holds_no_part(self):
        parts = self.block()
        parts["C1"] = part("B", ["+3V3", "GND"])
        held, said = place_module.held_sides(SimpleNamespace(parts=parts), area_of(parts), sorted(parts), CLASSES)
        self.assertEqual(held, {})
        self.assertIn("stand on both already", said)
        parts = self.block()
        held, said = place_module.held_sides(SimpleNamespace(parts=parts), area_of(parts, sides=["F"]), sorted(parts), CLASSES)
        self.assertEqual(held, {})
        self.assertIn("names side F alone", said)

    def test_a_block_without_such_a_net_and_a_board_without_classes_hold_no_part(self):
        parts = {"C1": part("F", ["+3V3", "GND"]), "R2": part("F", ["/EN", "GND"])}
        held, said = place_module.held_sides(SimpleNamespace(parts=parts), area_of(parts), sorted(parts), CLASSES)
        self.assertEqual(held, {})
        self.assertIn("no small part of the area stands on a net that takes no via", said)
        parts = self.block()
        self.assertEqual(place_module.held_sides(SimpleNamespace(parts=parts), area_of(parts), sorted(parts), None)[0], {})


class ThePlacerReadsIt(unittest.TestCase):
    """pcbx.place.candidates.sides_of(plan, ref)."""

    def plan(self, sides, keep_side=None, through_hole=False, side="F"):
        footprint = SimpleNamespace(side=side, through_hole=through_hole)
        model = SimpleNamespace(part=lambda ref: SimpleNamespace(fp=footprint))
        if keep_side is not None:
            model.keep_side = keep_side
        return SimpleNamespace(model=model, sides=tuple(sides))

    def test_a_held_part_takes_its_side_alone(self):
        self.assertEqual(candidates.sides_of(self.plan(("F", "B"), {"C4": "F"}), "C4"), ("F",))
        self.assertEqual(candidates.sides_of(self.plan(("F", "B"), {"C4": "B"}), "C4"), ("B",))

    def test_what_is_not_held_is_what_it_was(self):
        self.assertEqual(candidates.sides_of(self.plan(("F", "B")), "C4"), ("F", "B"))                    # no hold at all
        self.assertEqual(candidates.sides_of(self.plan(("F", "B"), {}), "C4"), ("F", "B"))                # an empty one
        self.assertEqual(candidates.sides_of(self.plan(("F", "B"), {"C5": "F"}), "C4"), ("F", "B"))       # another part's
        self.assertEqual(candidates.sides_of(self.plan(("B", "F"), {"C5": "F"}, side="B"), "C4"), ("B", "F"))
        # a side the plan does not allow holds nothing; a through-hole part stays on its side whatever is held
        self.assertEqual(candidates.sides_of(self.plan(("F",), {"C4": "B"}), "C4"), ("F",))
        self.assertEqual(candidates.sides_of(self.plan(("F", "B"), {"J1": "F"}, through_hole=True, side="B"), "J1"), ("B",))


def placed_with(by_net: bool, polygon=None, hold=None):
    """The controller's block of the fixture placed in its box. `hold`: what `held_sides` answers instead of its own.
    -> (area, result, the holds the model carried pass by pass)."""
    carried = []
    real = place_module.Loop

    def loop(*args, **kwargs):
        carried.append(dict(getattr(kwargs["model"], "keep_side", None) or {}) if hasattr(kwargs["model"], "keep_side") else None)
        return real(*args, **kwargs)

    patches = [switches(by_net), mock.patch.object(place_module, "Loop", side_effect=loop)]
    if hold is not None:
        patches.append(mock.patch.object(place_module, "held_sides", side_effect=lambda *args: (dict(hold), "a hold of the test")))
    for patch in patches:
        patch.start()
    try:
        one, _before, result = scenes.placed_scene(blocks=("U1_mcu",), polygon=polygon or scenes.MCU_BOX)
    finally:
        for patch in reversed(patches):
            patch.stop()
    return one, result, carried


def side_of(result, key):
    return result.model.parts[key].fp.side


class ThePlacement(unittest.TestCase):
    """`place` on the fixture place_loop: U1 with its crystal Y1, the load capacitors C4 and C5 (clock_crystal) and the
    supply capacitors C1, C2, C3; every part on the front as the board comes; the area names both sides."""

    def test_with_the_switch_the_crystals_parts_stand_on_the_front_and_the_supply_capacitors_where_the_placer_puts_them(self):
        one, result, carried = placed_with(True)
        self.assertEqual(carried, [{"Y1": "F", "C4": "F", "C5": "F"}])              # ONE pass, with the hold
        self.assertEqual((result.state, len(result.placed)), ("placed", 8))
        scenes.assert_inside(self, one, result)
        for key in ("Y1", "C4", "C5"):
            self.assertEqual(side_of(result, key), "F", key)
        told = result.as_dict()
        self.assertEqual((told["held"]["side"], told["held"]["parts"], told["held"]["kept"]), ("F", ["C4", "C5", "Y1"], True))
        self.assertIn("3 small parts of nets that take no via", told["held"]["why"])
        self.assertNotIn("sides", told)                                             # A-129's rule was not asked
        self.assertEqual(getattr(result.model, "keep_side", {}), {})                # no later mover is held by it
        # the supply capacitors are not held: the placer puts them under the controller, as without the rule
        _one, plain, _carried = placed_with(False)
        for key in ("C1", "C2", "C3"):
            self.assertEqual(side_of(result, key), side_of(plain, key), key)

    def test_without_the_switch_the_result_has_no_such_key_and_the_model_is_never_touched(self):
        _one, result, carried = placed_with(False)
        self.assertEqual(carried, [None])                                           # the model has no `keep_side` at all
        self.assertEqual((result.state, len(result.placed)), ("placed", 8))
        self.assertNotIn("held", result.as_dict())
        self.assertFalse(hasattr(result.model, "keep_side"))

    def test_the_same_placement_twice_is_the_same_document(self):
        self.assertEqual(placed_with(True)[1].as_dict(), placed_with(True)[1].as_dict())

    def test_a_hold_that_leaves_a_part_without_a_place_gives_way(self):
        # every small part of the block held on the front in a box where the front has not the places (A-129's scene)
        everything = {key: "F" for key in ("C1", "C2", "C3", "C4", "C5", "R1", "Y1")}
        one, result, carried = placed_with(True, polygon=TIGHT_BOX, hold=everything)
        self.assertEqual(carried[:2], [everything, {}])                             # with the hold, then without it
        told = result.as_dict()
        first, second = told["passes"][0], told["passes"][1]
        self.assertEqual((first["stands"], len(first["unplaced"]) >= 1), (False, True))
        self.assertIn("no part is held on a side", second["way"])
        self.assertEqual((second["stands"], second["unplaced"]), (True, []))
        self.assertEqual((result.state, len(result.placed)), ("placed", 8))
        scenes.assert_inside(self, one, result)
        self.assertEqual((told["held"]["kept"], told["held"]["parts"]), (False, sorted(everything, key=scenes.natural_key)))
        self.assertIn(f"{len(first['unplaced'])} parts were left without a place", told["held"]["why"])
        # NEVER FEWER PARTS PLACED THAN WITHOUT THE RULE - here the very places
        _one, plain, _carried = placed_with(False, polygon=TIGHT_BOX)
        self.assertEqual(plain.as_dict()["parts"], told["parts"])


if __name__ == "__main__":
    unittest.main()
