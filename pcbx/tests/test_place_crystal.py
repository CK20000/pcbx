"""
HR-SI-06 AS A RULE OF THE PLACEMENT (task A-115, decision D-059; switch V2-CRYSTAL-KEEPOUT): the kind `crystal` of
pcbx.place.legal - no pad of a foreign net with its anchor inside a crystal's keep-out (pcbx.place.crystal). Without
KiCad, on the placement fixture place_blocks (two copper layers, no ground plane; the crystal Y1 with its legs /XI
and /XO, its load capacitors C4 and C5):

  * a part on the BACK under the crystal on the front is refused by its foreign pad - by the pad's ANCHOR: where
    only the ground pad stands inside, the place is legal; the crystal's own load capacitor may stand there;
  * many places are judged like each alone (`check_many`), exactly where the anchor is inside the courtyard grown by
    the hard rule's own value;
  * the other way round: the CRYSTAL is refused a place at which its keep-out would hold a standing foreign pad;
  * what a placement AS IT STANDS has closed is named pad by pad with its crystal (`closed`), in the words every
    report uses;
  * what is foreign: not the crystal's own nets, not ground, not a pad without a net, not a net of one pad;
  * with the switch off nothing is tested and every answer is what it was; a board whose classes name no crystal of
    its own has no rule; the codes of the kinds that were there are unchanged;
  * WHOSE MODELS: the rule judges a model that was marked for it (`crystal.judged`: the area's commands, the nudge);
    the model a full run makes for itself is judged only behind V2-CRYSTAL-KEEPOUT-RUN.
"""
import os
import re
import unittest
from pathlib import Path
from unittest import mock

import numpy as np
import shapely

from pcbx import improve, knowledge
from pcbx.place import crystal, legal
from pcbx.place.model import Model
from pcbx.project import Project
from pcbx.tests.test_area_pins import FIXTURE, fixture_classes

ROOT = Path(__file__).resolve().parent.parent.parent
AT = (150.0, 130.0)               # free ground of the fixture's board (100, 100) - (160, 140)
_ENV_BEFORE = {}


def setUpModule():
    _ENV_BEFORE["try"] = os.environ.get(improve.ENV_TRY)
    tried = [name.strip() for name in (_ENV_BEFORE["try"] or "").split(",") if name.strip()]
    os.environ[improve.ENV_TRY] = ",".join(dict.fromkeys(tried + [crystal.SWITCH]))


def tearDownModule():
    if _ENV_BEFORE.get("try") is None:
        os.environ.pop(improve.ENV_TRY, None)
    else:
        os.environ[improve.ENV_TRY] = _ENV_BEFORE["try"]


def a_model(classes=None, judged: bool = True) -> Model:
    """A model of the fixture; `judged`: marked as the area's commands and the nudge mark theirs (crystal.judged) -
    False: as a full run makes its own."""
    model = Model.open(Project.open(FIXTURE), classes=fixture_classes() if classes is None else classes)
    return crystal.judged(model) if judged else model


def switched_off():
    """The switch of this rule off, every other switch as it is."""
    real = improve.on
    return mock.patch.object(improve, "on", side_effect=lambda change: False if change == crystal.SWITCH else real(change))


def in_a_full_run_too():
    """The switch that turns the rule on for every model - the model of a full run as well - on, every other as it is."""
    real = improve.on
    return mock.patch.object(improve, "on", side_effect=lambda change: True if change == crystal.RUN_SWITCH else real(change))


def pad_of(shape, net: str):
    return next(pad for pad in shape.pads if pad.net == net)


class TestAPartAtAStandingCrystal(unittest.TestCase):
    def setUp(self):
        self.model = a_model()
        self.model.move("Y1", *AT)                                        # the crystal on the front, nothing near it
        self.rule = crystal.rule_of(self.model)
        self.area = self.rule.keepout(self.model, "Y1")
        self.back = self.model.shape("R1", side="B")                      # R1: /SENSE and GND, here on the back
        self.sense, self.ground = pad_of(self.back, "/SENSE"), pad_of(self.back, "GND")

    def test_the_keep_out_is_the_courtyard_grown_by_the_hard_rules_own_value(self):
        growth = float(knowledge.load().hard_param("HR-SI-06", "courtyard_growth_mm"))
        self.assertEqual(self.rule.growth, growth)
        for found, wanted in zip(self.area.bounds, (AT[0] - 2.3 - growth, AT[1] - 1.3 - growth,
                                                    AT[0] + 2.3 + growth, AT[1] + 1.3 + growth)):
            self.assertAlmostEqual(found, wanted, places=6)               # the courtyard of Y1 is 4.6 x 2.6 mm
        self.assertEqual(crystal.layers_of(self.model.board.copper_layers, "F"), list(self.model.board.copper_layers))

    def test_a_part_on_the_back_under_the_crystal_is_refused_by_its_foreign_pad(self):
        verdict = legal.check(self.model, "R1", *AT, side="B")
        self.assertFalse(verdict.ok)
        self.assertEqual(verdict.kinds(), ["crystal"])
        mine = [reason for reason in verdict.blocking if reason.kind == "crystal"]
        self.assertEqual([(reason.item, reason.other, reason.drc) for reason in mine], [(f"pad {self.sense.name}", "crystal Y1", "")])
        self.assertIn("HR-SI-06", mine[0].text)
        self.assertIn("/SENSE", mine[0].text)
        # clear of the keep-out the same part on the same side is legal; so is the crystal's own load capacitor under it
        self.assertTrue(legal.check(self.model, "R1", AT[0] + 4.0, AT[1], side="B").ok)
        self.assertTrue(legal.check(self.model, "C4", *AT, side="B").ok)

    def test_it_is_the_anchor_that_counts_and_ground_may_stand_inside(self):
        x0, _y0, x1, _y1 = self.area.bounds
        # the foreign pad's anchor 0.3 mm outside the keep-out, the ground pad's inside it
        if self.sense.pos[0] > self.ground.pos[0]:
            x = x1 + 0.3 - self.sense.pos[0]
        else:
            x = x0 - 0.3 - self.sense.pos[0]
        self.assertTrue(self.area.contains(shapely.Point(x + self.ground.pos[0], AT[1] + self.ground.pos[1])))
        self.assertFalse(self.area.contains(shapely.Point(x + self.sense.pos[0], AT[1] + self.sense.pos[1])))
        self.assertTrue(legal.check(self.model, "R1", x, AT[1], side="B").ok)
        # ... and 0.1 mm inside it the place is refused, although nothing of the part touches anything
        inside = x + (-0.4 if self.sense.pos[0] > self.ground.pos[0] else 0.4)
        self.assertEqual(legal.check(self.model, "R1", inside, AT[1], side="B").kinds(), ["crystal"])

    def test_many_places_are_judged_like_each_alone(self):
        xs = np.arange(AT[0] - 4.0, AT[0] + 4.01, 0.25)
        ys = np.full(xs.size, AT[1])
        expected = shapely.contains_xy(self.area, xs + self.sense.pos[0], ys + self.sense.pos[1])
        self.assertTrue(expected.any() and not expected.all())
        many = legal.check_many(self.model, "R1", xs, ys, side="B")
        self.assertEqual(many.ok.tolist(), (~expected).tolist())
        self.assertEqual((many.why == legal.KIND_CODE["crystal"]).tolist(), expected.tolist())
        self.assertEqual(many.counts(), {"legal": int((~expected).sum()), "crystal": int(expected.sum())})
        for index in (0, int(np.nonzero(expected)[0][0]), xs.size - 1):
            self.assertEqual(legal.check(self.model, "R1", float(xs[index]), AT[1], side="B").ok, bool(many.ok[index]))

    def test_what_is_foreign_to_a_crystal(self):
        self.assertTrue(self.rule.foreign(self.model, "/SENSE", "Y1"))
        for net in ("/XI", "/XO", "GND", ""):
            self.assertFalse(self.rule.foreign(self.model, net, "Y1"), net)
        self.assertIn("/EN", self.rule.single(self.model))                 # one pad on the whole board: nothing to join
        self.assertFalse(self.rule.foreign(self.model, "/EN", "Y1"))

    def test_with_the_switch_off_nothing_is_tested(self):
        with switched_off():
            self.assertIsNone(crystal.rule_of(self.model))
            self.assertTrue(legal.check(self.model, "R1", *AT, side="B").ok)
        self.assertEqual(legal.check(self.model, "R1", *AT, side="B").kinds(), ["crystal"])        # ... and on again


class TestACrystalOverStandingPads(unittest.TestCase):
    def setUp(self):
        self.model = a_model()
        self.model.move("R1", *AT, side="B")                              # the resistor stands first, on the back
        self.anchor = next(pad for pad in self.model.parts["R1"].fp.pads if pad.net == "/SENSE")

    def test_the_crystal_is_refused_a_place_at_which_its_keep_out_would_hold_the_pad(self):
        verdict = legal.check(self.model, "Y1", *AT)
        self.assertEqual(verdict.kinds(), ["crystal"])
        mine = [reason for reason in verdict.blocking if reason.kind == "crystal"]
        self.assertEqual([(reason.item, reason.other) for reason in mine], [(f"pad {self.anchor.name}", "crystal Y1")])
        self.assertTrue(legal.check(self.model, "Y1", AT[0] + 6.0, AT[1]).ok)

    def test_many_places_of_the_crystal(self):
        rule = crystal.rule_of(self.model)
        local = rule._grown(self.model.shape("Y1").courts_full.values())   # its keep-out with the crystal at (0, 0)
        xs = np.arange(AT[0] - 5.0, AT[0] + 5.01, 0.5)
        ys = np.full(xs.size, AT[1])
        expected = shapely.contains_xy(local, self.anchor.pos[0] - xs, self.anchor.pos[1] - ys)
        self.assertTrue(expected.any() and not expected.all())
        many = legal.check_many(self.model, "Y1", xs, ys)
        self.assertEqual((many.why == legal.KIND_CODE["crystal"]).tolist(), expected.tolist())
        self.assertEqual(many.ok.tolist(), (~expected).tolist())

    def test_what_the_placement_as_it_stands_has_closed(self):
        with switched_off():
            self.model.move("Y1", *AT)                                    # a GIVEN placement: nobody asked this rule
        rule = crystal.rule_of(self.model)
        self.assertEqual(rule.closed(self.model),
                         [{"pad": self.anchor.name, "net": "/SENSE", "part": "R1", "crystal": "Y1",
                           "at": [round(self.anchor.pos[0], 4), round(self.anchor.pos[1], 4)],
                           "said": f"closed by HR-SI-06: pad {self.anchor.name} inside the keep-out of Y1"}])
        self.assertEqual(legal.check(self.model, "R1").kinds(), ["crystal"])      # the part, judged where it stands
        self.assertEqual(legal.check(self.model, "Y1").kinds(), ["crystal"])      # ... and the crystal where it stands
        self.model.move("R1", AT[0] + 6.0, AT[1], side="B", check=False)
        self.assertEqual(rule.closed(self.model), [])


class TestWhoseModelsAreJudged(unittest.TestCase):
    """The rule judges the models that were marked for it - the area's commands and the nudge mark theirs; the model
    a full run makes for itself is judged only behind V2-CRYSTAL-KEEPOUT-RUN (measured: stickhub.place, module text
    of pcbx.place.crystal)."""

    def test_the_model_of_a_full_run_is_not_judged_by_this_switch(self):
        plain = a_model(judged=False)
        plain.move("Y1", *AT)
        self.assertTrue(improve.on(crystal.SWITCH))                       # the switch IS on (setUpModule) ...
        self.assertIsNone(crystal.rule_of(plain))                         # ... and this model is not its business
        self.assertTrue(legal.check(plain, "R1", *AT, side="B").ok)
        many = legal.check_many(plain, "R1", np.array([AT[0]]), np.array([AT[1]]), side="B")
        self.assertEqual(many.counts(), {"legal": 1})
        marked = crystal.judged(plain)                                    # the same model, marked: judged from here on
        self.assertIs(marked, plain)
        self.assertEqual(legal.check(plain, "R1", *AT, side="B").kinds(), ["crystal"])

    def test_with_the_switch_of_the_full_run_every_model_is_judged(self):
        plain = a_model(judged=False)
        plain.move("Y1", *AT)
        with in_a_full_run_too():
            self.assertIsNotNone(crystal.rule_of(plain))
            self.assertEqual(legal.check(plain, "R1", *AT, side="B").kinds(), ["crystal"])
            with switched_off():                                          # ... whatever the area's switch says
                self.assertIsNotNone(crystal.rule_of(plain))
        self.assertIsNone(crystal.rule_of(plain))                         # and off again with it
        self.assertTrue(legal.check(plain, "R1", *AT, side="B").ok)

    def test_the_plan_of_a_full_run_makes_a_model_that_is_not_marked(self):
        from pcbx.place import candidates
        plan = candidates.Plan(Project.open(FIXTURE), fixture_classes())
        self.assertFalse(getattr(plan.model, "crystal_judged", False))
        self.assertIsNone(crystal.rule_of(plan.model))

    def test_who_marks_a_model(self):
        """The area's placement and the nudge (the area's proof: test_area_crystal) - and nobody on the way of a full
        run."""
        package = ROOT / "pcbx"
        for relative in ("area/place.py", "nudge/path.py"):
            self.assertIn("crystal_module.judged(Model.open(", (package / relative).read_text(encoding="utf-8"), relative)
        for relative in ("place/candidates.py", "place/loop.py", "place/placer.py", "place/run.py", "place/model.py",
                         "place/legal.py"):
            marks = re.findall(r"crystal\w*\.judged\(", (package / relative).read_text(encoding="utf-8"))
            self.assertEqual(marks, [], relative)


class TestWhereThereIsNoRule(unittest.TestCase):
    def test_a_board_whose_classes_name_no_crystal_of_its_own_has_no_rule(self):
        for crystals in ([], [{"ref": "Y9", "nets": ["/XI", "/XO"]}]):
            classes = dict(fixture_classes(), crystals=crystals)
            model = a_model(classes)
            self.assertIsNone(crystal.Rule.of(model))
            self.assertIsNone(crystal.rule_of(model))
            self.assertTrue(legal.check(model, "R1", *AT, side="B").ok)

    def test_a_crystal_that_has_no_place_yet_keeps_nothing_out(self):
        model = a_model()                                                # Y1 lies beside the board still
        rule = crystal.rule_of(model)
        self.assertIsNotNone(rule)
        self.assertIsNone(rule.keepout(model, "Y1"))
        self.assertEqual(rule.closed(model), [])
        self.assertTrue(legal.check(model, "R1", *AT, side="B").ok)

    def test_the_codes_of_the_kinds_that_were_there_are_unchanged(self):
        self.assertEqual(legal.KINDS[:13], ("", "outside", "courtyard", "body", "copper", "hole_copper", "hole_hole",
                                            "hole_courtyard", "keepout", "silk", "library", "thermal", "area"))
        self.assertEqual((legal.KINDS[13], legal.KIND_CODE["crystal"], crystal.KIND), ("crystal", 13, "crystal"))
        self.assertEqual(crystal.said("D2.2", "Y1"), "closed by HR-SI-06: pad D2.2 inside the keep-out of Y1")

    def test_the_test_itself_for_whoever_holds_a_keep_out(self):
        """`closes`: the one reading the placement and the router's rows share (D-059)."""
        area = shapely.box(0.0, 0.0, 4.0, 2.0)
        allowed = {"/XI", "/XO", "GND", ""}
        layers = ["F.Cu", "B.Cu"]
        self.assertTrue(crystal.closes(area, allowed, "/U1D+", (1.0, 1.0), ["F.Cu"], layers))
        self.assertTrue(crystal.closes(area, allowed, "/U1D+", (1.0, 1.0), ["B.Cu"], layers))       # either side
        self.assertFalse(crystal.closes(area, allowed, "/U1D+", (4.0, 1.0), ["F.Cu"], layers))      # on the edge: outside
        self.assertFalse(crystal.closes(area, allowed, "/U1D+", (5.0, 1.0), ["F.Cu"], layers))
        for net in ("/XI", "GND", ""):                                                             # may pass under it
            self.assertFalse(crystal.closes(area, allowed, net, (1.0, 1.0), ["F.Cu"], layers), net)
        self.assertFalse(crystal.closes(area, allowed, "/U1D+", (1.0, 1.0), ["B.Cu"], ["F.Cu"]))    # no counted layer
        self.assertFalse(crystal.closes(area, allowed, "/U1D+", (1.0, 1.0), [], layers))            # a pad without copper


if __name__ == "__main__":
    unittest.main()
