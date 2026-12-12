"""
THE NUDGE MOVES A PART OUT OF A PLACE IT MAY NOT STAND ON (pcbx.nudge.out_of, task A-115): a two-pad part of a GIVEN
placement with a pad of a foreign net inside a crystal's keep-out (HR-SI-06, the kind `crystal` of pcbx.place.legal,
switch V2-CRYSTAL-KEEPOUT) - no track may be laid to that pad, so the part goes. Without KiCad, on the placement
fixture place_blocks (the crystal Y1 on the front, the resistor R1 - /SENSE and GND - on the back under it):

  * the SHORTEST move by whole steps of the placer's fine grid to a place the model calls legal: the pad leaves the
    keep-out by the nearest edge, the part stays on its grid, on its side and at its rotation, and nothing is closed
    afterwards; the same call gives the same move; `apply=False` only says it;
  * a HALF TURN in place where that alone does it: the foreign pad and the ground pad change sides;
  * a part that stands on a legal place is not touched; a part that keeps its place, and a part of more than two
    pads, are refused with the reason; behind the switch V2-NUDGE;
  * A REFUSAL NAMES THE CAUSE THAT OCCURRED (the CHECKER's finding on StickHub's D1 and D10): where no place within
    the limit is legal it says that, with the model's reason against the half turn - never `every legal place ...
    lets a rule distance give way`, which is written only where a legal place WAS refused by the placement plan, with
    the reason of the first place asked; no reason is ever left empty.
"""
import math
import os
import re
import unittest
from unittest import mock

from pcbx import improve, nudge, params
from pcbx.place import crystal, legal
from pcbx.place.model import Model
from pcbx.project import Project
from pcbx.tests.test_area_pins import FIXTURE, fixture_classes

AT = (150.0, 130.0)               # where the crystal stands: free ground of the fixture's board
_ENV_BEFORE = {}


def setUpModule():
    _ENV_BEFORE["try"] = os.environ.get(improve.ENV_TRY)
    tried = [name.strip() for name in (_ENV_BEFORE["try"] or "").split(",") if name.strip()]
    os.environ[improve.ENV_TRY] = ",".join(dict.fromkeys(tried + [crystal.SWITCH, nudge.SWITCH]))


def tearDownModule():
    if _ENV_BEFORE.get("try") is None:
        os.environ.pop(improve.ENV_TRY, None)
    else:
        os.environ[improve.ENV_TRY] = _ENV_BEFORE["try"]


def given(dx: float, dy: float, fixed=()) -> Model:
    """A GIVEN placement: Y1 on the front at AT, R1 on the back (dx, dy) from the crystal's middle - set down as a
    designer's board has it, nobody asked."""
    model = crystal.judged(Model.open(Project.open(FIXTURE), classes=fixture_classes(), fixed=fixed))     # a nudge's model
    model.move("Y1", *AT, check=False, force=True)
    model.move("R1", AT[0] + dx, AT[1] + dy, side="B", check=False, force=True)
    return model


def pad(model, net: str):
    return next(one for one in model.parts["R1"].fp.pads if one.net == net)


def value(name: str, model):
    return params.resolve(name, params.Context(board=model.board)).value


class TestOutOfTheKeepOut(unittest.TestCase):
    def test_the_shortest_move_takes_the_pad_out_by_the_nearest_edge(self):
        model = given(0.0, -1.2)                                          # both pads 0.3 mm inside the upper edge
        rule = crystal.rule_of(model)
        self.assertEqual([row["pad"] for row in rule.closed(model)], [pad(model, "/SENSE").name])
        step, limit = float(value("nudge.step", model)), float(value("nudge.passive_max", model))
        self.assertGreater(limit, 0.3)
        before = model.parts["R1"].pose
        said = nudge.out_of(model, "R1", apply=False)                     # only said: nothing moves
        self.assertEqual((said["ok"], said["applied"], model.parts["R1"].pose), (True, False, before))
        answer = nudge.out_of(model, "R1")
        self.assertEqual((answer["part"], answer["ok"], answer["applied"], answer["refused"]), ("R1", True, True, []))
        self.assertIn("crystal Y1", answer["was"] + answer["said"])
        self.assertEqual(len(answer["moves"]), 1)
        move = answer["moves"][0]
        self.assertEqual((move["what"], move["id"], move["how"], move["from"][:2]),
                         ("part", "R1", "moved", [AT[0], round(AT[1] - 1.2, 4)]))
        self.assertEqual(said["moves"], answer["moves"])                  # what was said is what was done
        # straight up, by the 0.3 mm it lacked - or one step more where the edge itself counts as inside
        self.assertEqual(move["to"][0], AT[0])
        self.assertLess(move["to"][1], AT[1] - 1.2)
        self.assertGreaterEqual(move["mm"], 0.3 - 1e-9)
        self.assertLessEqual(move["mm"], 0.3 + step + 1e-9)
        self.assertAlmostEqual(move["mm"] / step, round(move["mm"] / step), places=6)        # whole steps of the grid
        self.assertEqual((move["to"][2], move["to"][3]), (before[2], "B"))                 # its rotation and its side stay
        self.assertEqual(model.parts["R1"].pose[:2], tuple(move["to"][:2]))
        # nothing is closed any more, and the model calls the place legal
        self.assertEqual(rule.closed(model), [])
        self.assertTrue(legal.check(model, "R1").ok)
        self.assertEqual(nudge.out_of(model, "R1")["moves"], [])          # it stands: a second call moves nothing
        # the same placement, the same move
        again = nudge.out_of(given(0.0, -1.2), "R1")
        self.assertEqual(again["moves"], answer["moves"])

    def test_a_half_turn_in_place_where_that_alone_does_it(self):
        probe = given(0.0, 0.0)
        sense, ground = pad(probe, "/SENSE"), pad(probe, "GND")
        towards = 1.0 if sense.pos[0] < ground.pos[0] else -1.0            # the ground pad lies on this side of R1
        apart = abs(sense.pos[0] - ground.pos[0])
        # the foreign pad 0.2 mm inside the keep-out's side edge, the ground pad outside it
        edge = AT[0] + towards * (2.3 + crystal.growth_mm())
        middle = edge - towards * 0.2 + towards * apart / 2.0
        model = given(middle - AT[0], 0.0)
        rule = crystal.rule_of(model)
        self.assertEqual(len(rule.closed(model)), 1)
        answer = nudge.out_of(model, "R1")
        self.assertTrue(answer["ok"])
        move = answer["moves"][0]
        if bool(value("nudge.rotate_passive", model)):
            self.assertEqual((move["how"], move["mm"], move["to"][:2]), ("turned", 0.0, move["from"][:2]))
            self.assertAlmostEqual(abs(move["to"][2] - move["from"][2]) % 360.0, 180.0, places=6)
        else:
            self.assertEqual(move["how"], "moved")
        self.assertEqual(rule.closed(model), [])
        self.assertTrue(legal.check(model, "R1").ok)

    def test_a_part_that_stands_on_a_legal_place_is_not_touched(self):
        model = given(6.0, 0.0)
        before = model.parts["R1"].pose
        answer = nudge.out_of(model, "R1")
        self.assertEqual((answer["ok"], answer["applied"], answer["moves"], answer["was"]), (True, False, [], ""))
        self.assertEqual(model.parts["R1"].pose, before)

    def test_a_part_that_keeps_its_place_and_a_part_of_many_pads_are_refused_with_the_reason(self):
        model = given(0.0, -1.2, fixed=["R1"])
        before = model.parts["R1"].pose
        answer = nudge.out_of(model, "R1")
        self.assertEqual((answer["ok"], answer["applied"], answer["moves"]), (False, False, []))
        self.assertEqual([entry["id"] for entry in answer["refused"]], ["part:R1"])
        self.assertTrue(answer["refused"][0]["why"])
        self.assertEqual(model.parts["R1"].pose, before)
        # the controller's eight pads are the placer's to move, never the nudge's: the crystal set on the back under
        # its right-hand pins (/SENSE and /DM stand in the keep-out)
        many = crystal.judged(Model.open(Project.open(FIXTURE), classes=fixture_classes()))
        many.move("Y1", many.parts["U1"].fp.x + 2.7, many.parts["U1"].fp.y, side="B", check=False, force=True)
        self.assertFalse(legal.check(many, "U1").ok)
        refused = nudge.out_of(many, "U1")
        self.assertEqual((refused["ok"], refused["moves"]), (False, []))
        self.assertIn("is not nudged", refused["refused"][0]["why"])

    def test_it_stands_behind_the_switch_of_the_nudge_and_knows_its_parts(self):
        model = given(0.0, -1.2)
        with self.assertRaises(nudge.NudgeError):
            nudge.out_of(model, "R99")
        real = improve.on
        with mock.patch.object(improve, "on", side_effect=lambda change: False if change == nudge.SWITCH else real(change)):
            with self.assertRaises(nudge.NudgeError):
                nudge.out_of(model, "R1")
        self.assertTrue(math.isfinite(nudge.out_of(model, "R1", apply=False)["limit_mm"]))


class TestARefusalNamesTheCauseThatOccurred(unittest.TestCase):
    """Two causes, never mixed: NO place is legal - or legal places exist and each lets a rule distance give way."""

    EMPTY_REASON = re.compile(r":\s*(;|\)|$)")                  # a colon with nothing behind it

    def refused(self, model, **patches):
        before = model.parts["R1"].pose
        with mock.patch.multiple(nudge, **patches):
            answer = nudge.out_of(model, "R1", plan=object())             # a plan: `_gives_way` is the test's own
        self.assertEqual((answer["ok"], answer["applied"], answer["moves"], answer["relaid"]), (False, False, [], []))
        self.assertEqual([entry["id"] for entry in answer["refused"]], ["part:R1"])
        self.assertEqual(model.parts["R1"].pose, before)
        why = answer["refused"][0]["why"]
        self.assertEqual(answer["said"], f"R1 stands where it may not ({answer['was']}): {why}")
        self.assertIsNone(self.EMPTY_REASON.search(why), why)
        return why

    def test_where_no_place_is_legal_it_says_so_with_the_models_reason_against_the_half_turn(self):
        model = given(0.0, 0.0)                                           # under the crystal's middle: the nearest edge is
        limit = float(value("nudge.passive_max", model))                  # 1.5 mm away, farther than the nudge may go
        self.assertLess(limit, 1.5 - float(value("nudge.step", model)))
        never = mock.Mock(side_effect=AssertionError("no legal place: the plan has nothing to be asked"))
        why = self.refused(model, _gives_way=never)
        self.assertTrue(why.startswith(f"no place within {limit:g} mm is legal for it"), why)
        self.assertNotIn("lets a rule distance give way", why)
        if bool(value("nudge.rotate_passive", model)):                    # the half turn was asked and the model refused it
            self.assertIn(", and the half turn in place is not legal either (", why)
            self.assertIn("crystal Y1", why)                              # ... for the pad that would stand in the keep-out
        else:
            self.assertIn("(a half turn in place is not asked: nudge.rotate_passive is off)", why)

    def test_where_the_half_turn_is_no_question_it_says_that_and_no_more(self):
        model = given(0.0, 0.0)
        limit = float(value("nudge.passive_max", model))
        why = self.refused(model, _swaps_on_a_half_turn=mock.Mock(return_value=False),
                           _gives_way=mock.Mock(side_effect=AssertionError("nothing to be asked")))
        if bool(value("nudge.rotate_passive", model)):
            self.assertEqual(why, f"no place within {limit:g} mm is legal for it (a half turn in place is not asked: "
                                  f"its two pads would not stand on each other's places)")
        self.assertNotIn("is not legal either", why)

    def test_where_legal_places_exist_and_each_gives_way_it_says_that_with_the_reason_of_the_first(self):
        model = given(0.0, -1.2)                                          # 0.3 mm inside: legal places are near
        limit = float(value("nudge.passive_max", model))
        gives = mock.Mock(return_value="the place puts C4 over a rule distance")
        why = self.refused(model, _gives_way=gives)
        asked = gives.call_count
        self.assertGreater(asked, 0)
        self.assertTrue(why.startswith(f"every legal place within {limit:g} mm lets a rule distance give way ({asked} asked) "
                                       f"- the first, "), why)
        self.assertIn(" mm away: the place puts C4 over a rule distance", why)
        self.assertNotIn("no place within", why)
        if bool(value("nudge.rotate_passive", model)):                    # both pads inside: the turn takes neither out
            self.assertIn("; the half turn in place is not legal (", why)
            self.assertNotIn("is not legal either", why)

    def test_the_first_place_asked_is_the_one_whose_reason_is_told(self):
        model = given(0.0, -1.2)
        reasons = iter(f"reason {number}" for number in range(1, 10000))
        why = self.refused(model, _gives_way=mock.Mock(side_effect=lambda *args: next(reasons)))
        self.assertIn(": reason 1", why)
        self.assertNotIn("reason 2", why)


if __name__ == "__main__":
    unittest.main()
