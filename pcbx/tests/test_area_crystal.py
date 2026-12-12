"""
THE PROOF AND THE CRYSTAL'S KEEP-OUT (task A-115, decision D-059; pcbx.area.prove behind V2-CRYSTAL-KEEPOUT): a pad of
a foreign net with its anchor inside a crystal's keep-out is CLOSED BY A RULE where it stands - no track may be laid
to it, whatever the router searches. Without KiCad and without a router, on the placement fixture place_blocks (the
crystal Y1 set on the front, the resistor R1 - /SENSE and GND - on the back under it, as a designer's board has it):

  * a part OF THE AREA is moved out before anything is routed (`_out_of_the_keepouts`: pcbx.nudge.out_of with the
    placement plan): the nudge is told as every nudge of the proof is - its net, the part and the crystal, no cut
    (there is none: the pad is closed by a rule, not by room) - and afterwards nothing is closed; where the plan says
    that every legal place lets a rule distance give way the part stays, the row says why, and the pad is still named;
  * a part that is NOT the area's is never moved: `_closed_by_rule` names its pad where it stands on the area's
    ground, with "select it or move it", as a note of the proof told once; a pad elsewhere is not the area's business;
  * without a plan (`nudge=False`, or the nudge's switch off) nothing is moved and the pads are still named; with the
    rule's switch off nothing is asked at all;
  * the Proof keeps such a nudge as one made before round 1 (`round` 0), counts its part among `moved_parts`, tells
    it under `tried` of a failing row of its net, and writes the closed pads as `closed_by_rule`;
  * A FAILING ROW THAT ENDS ON A CLOSED PAD SAYS THE RULE (D-059: `closed by HR-SI-06: pad X inside the keep-out of
    Y`, not `no path`): its `reason` is `closed_by_rule`, its `said` the sentence of each closed end, and what the
    router said of the connection is kept under `router`; cut, `hemmed_by`, the count and the state are as they
    were (`tried` ends with 'no nudge and no growth is asked for it', task A-116), and a row without a closed end is
    not touched.
"""
import os
import unittest
from pathlib import Path
from unittest import mock

from pcbx import improve, nudge, params
from pcbx.area import Area
from pcbx.area import prove as prove_module
from pcbx.place import candidates, crystal
from pcbx.place.model import Model
from pcbx.project import Project
from pcbx.tests.test_area_pins import FIXTURE, fixture_classes

AT = (150.0, 130.0)               # where the crystal stands: free ground of the fixture's board
BOX = [(144, 124), (156, 124), (156, 136), (144, 136)]         # an area round the crystal
FAR = [(102, 102), (108, 102), (108, 108), (102, 108)]         # ground on which nothing of this stands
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


def given():
    """A GIVEN placement -> (project, model): Y1 on the front at AT, R1 on the back with both pads 0.3 mm inside the
    upper edge of the keep-out (a half turn does not help: only a move takes the foreign pad out)."""
    project = Project.open(FIXTURE)
    model = crystal.judged(Model.open(project, classes=fixture_classes()))          # as pcbx.area.prove marks its model
    model.move("Y1", *AT, check=False, force=True)
    model.move("R1", AT[0], AT[1] - 1.2, side="B", check=False, force=True)
    return project, model


def area_of(parts, box=BOX) -> Area:
    return Area("xtal", box, ["F.Cu", "B.Cu"], parts)


def without(switch: str):
    """One switch off, every other switch as it is."""
    real = improve.on
    return mock.patch.object(improve, "on", side_effect=lambda change: False if change == switch else real(change))


class TestAPartOfTheAreaIsMovedOut(unittest.TestCase):
    def setUp(self):
        self.project, self.model = given()
        self.plan = candidates.Plan(self.project, fixture_classes(), model=self.model)
        self.context = params.Context(board=self.model.board)
        self.own = {"R1", "Y1"}
        self.area = area_of(sorted(self.own))
        self.lines = []
        self.rule = crystal.rule_of(self.model)
        self.closed = self.rule.closed(self.model)
        self.assertEqual([(row["part"], row["net"], row["crystal"]) for row in self.closed], [("R1", "/SENSE", "Y1")])

    def out(self, plan="the test's"):
        return prove_module._out_of_the_keepouts(self.model, self.plan if plan == "the test's" else plan, self.area,
                                                 self.own, self.context, self.lines.append, "area xtal")

    def test_it_is_moved_out_before_anything_is_routed(self):
        before = self.model.parts["R1"].pose
        with mock.patch.object(nudge, "_gives_way", return_value="") as asked:      # the plan lets every place stand
            made = self.out()
        self.assertTrue(asked.called)                                              # ... and it WAS asked
        self.assertIs(asked.call_args[0][0], self.plan)
        self.assertEqual(len(made), 1)
        row = made[0]
        self.assertEqual((row["net"], row["between"], row["layer"]), ("/SENSE", ["part:R1", "crystal:Y1"], None))
        self.assertEqual((row["needed_mm"], row["room_before_mm"], row["gap_mm"], row["gained_mm"]), (None, None, None, None))
        self.assertEqual((row["ok"], row["applied"], row["refused"]), (True, True, []))
        self.assertEqual([(move["what"], move["id"], move["how"]) for move in row["moves"]], [("part", "R1", "moved")])
        self.assertTrue(row["said"].startswith(self.closed[0]["said"] + ": R1 stood where it may not"), row["said"])
        self.assertEqual(self.lines, [f"area xtal: {row['said']}"])
        self.assertNotEqual(self.model.parts["R1"].pose, before)
        self.assertEqual(self.model.parts["R1"].pose[:2], tuple(row["moves"][0]["to"][:2]))
        # nothing is closed any more: a second call has nothing to move, and the proof has no pad to name
        self.assertEqual(self.rule.closed(self.model), [])
        self.assertEqual(self.out(), [])
        notes = []
        self.assertEqual(prove_module._closed_by_rule(self.model, self.area, self.own, notes), [])
        self.assertEqual(notes, [])

    def test_where_every_legal_place_lets_a_rule_distance_give_way_the_part_stays_and_the_row_says_why(self):
        before = self.model.parts["R1"].pose
        with mock.patch.object(nudge, "_gives_way", return_value="the place puts C4 over a rule distance"):
            made = self.out()
        self.assertEqual(len(made), 1)
        row = made[0]
        self.assertEqual((row["ok"], row["applied"], row["moves"], row["relaid"]), (False, False, [], []))
        self.assertEqual([entry["id"] for entry in row["refused"]], ["part:R1"])
        self.assertIn("the place puts C4 over a rule distance", row["refused"][0]["why"])
        self.assertIn("lets a rule distance give way", row["said"])
        self.assertEqual(self.model.parts["R1"].pose, before)
        # the pad is closed still, and the proof names it as the area's own
        notes = []
        rows = prove_module._closed_by_rule(self.model, self.area, self.own, notes)
        self.assertEqual(rows, [dict(self.closed[0], of_the_area=True)])
        self.assertEqual(notes, [f"area xtal: {self.closed[0]['said']}"])

    def test_with_the_plan_as_it_is_the_part_is_out_or_it_stands_where_it_stood(self):
        before = self.model.parts["R1"].pose
        made = self.out()                                                          # whatever the fixture's plan decides
        self.assertEqual(len(made), 1)
        if made[0]["ok"]:
            self.assertTrue(made[0]["applied"])
            self.assertEqual(self.rule.closed(self.model), [])
        else:
            self.assertEqual((made[0]["applied"], made[0]["moves"]), (False, []))
            self.assertTrue(made[0]["refused"][0]["why"])
            self.assertEqual(self.model.parts["R1"].pose, before)
            self.assertEqual(self.rule.closed(self.model), self.closed)

    def test_without_a_plan_nothing_is_moved_and_the_pad_is_still_named(self):
        before = self.model.parts["R1"].pose
        self.assertEqual(self.out(plan=None), [])                                  # `nudge=False`, or the nudge's switch off
        self.assertEqual((self.model.parts["R1"].pose, self.lines), (before, []))
        rows = prove_module._closed_by_rule(self.model, self.area, self.own, [])
        self.assertEqual([(row["pad"], row["of_the_area"]) for row in rows], [(self.closed[0]["pad"], True)])

    def test_with_the_rules_switch_off_nothing_is_asked(self):
        before = self.model.parts["R1"].pose
        notes = []
        with without(crystal.SWITCH):
            self.assertEqual(self.out(), [])
            self.assertEqual(prove_module._closed_by_rule(self.model, self.area, self.own, notes), [])
        self.assertEqual((self.model.parts["R1"].pose, self.lines, notes), (before, [], []))


class TestTheProofsOwnModel(unittest.TestCase):
    def test_the_proof_marks_its_model_and_a_model_nobody_marked_is_not_judged(self):
        """pcbx.area.prove says of its model that the rule judges it (`crystal.judged`); a model nobody marked - the
        one a full run makes for itself - is not judged by this switch (pcbx.place.crystal, WHOSE PLACEMENTS)."""
        self.assertIn("crystal_module.judged(Model.open(", Path(prove_module.__file__).read_text(encoding="utf-8"))
        plain = Model.open(Project.open(FIXTURE), classes=fixture_classes())
        plain.move("Y1", *AT, check=False, force=True)
        plain.move("R1", AT[0], AT[1] - 1.2, side="B", check=False, force=True)
        self.assertTrue(improve.on(crystal.SWITCH))
        self.assertIsNone(crystal.rule_of(plain))
        own = {"R1", "Y1"}
        self.assertEqual(prove_module._closed_by_rule(plain, area_of(sorted(own)), own, []), [])
        self.assertEqual(len(prove_module._closed_by_rule(crystal.judged(plain), area_of(sorted(own)), own, [])), 1)


class TestAPartThatIsNotTheAreas(unittest.TestCase):
    def setUp(self):
        self.project, self.model = given()
        self.plan = candidates.Plan(self.project, fixture_classes(), model=self.model)
        self.context = params.Context(board=self.model.board)
        self.closed = crystal.rule_of(self.model).closed(self.model)

    def test_it_is_named_on_the_areas_ground_and_never_moved(self):
        before = self.model.parts["R1"].pose
        own = {"Y1"}                                                               # R1 belongs to another block
        area = area_of(["Y1"])
        lines = []
        with mock.patch.object(nudge, "_gives_way", return_value=""):
            made = prove_module._out_of_the_keepouts(self.model, self.plan, area, own, self.context, lines.append, "area xtal")
        self.assertEqual((made, lines, self.model.parts["R1"].pose), ([], [], before))
        notes = []
        rows = prove_module._closed_by_rule(self.model, area, own, notes)
        said = self.closed[0]["said"] + " - the part is not the area's: select it or move it"
        self.assertEqual(rows, [dict(self.closed[0], of_the_area=False, said=said)])
        self.assertEqual(notes, [f"area xtal: {said}"])
        prove_module._closed_by_rule(self.model, area, own, notes)                 # a grown attempt asks again:
        self.assertEqual(notes, [f"area xtal: {said}"])                           # ... the note is told once

    def test_a_pad_that_stands_elsewhere_is_not_the_areas_business(self):
        notes = []
        self.assertEqual(prove_module._closed_by_rule(self.model, area_of([], FAR), set(), notes), [])
        self.assertEqual(notes, [])


class TestWhatTheProofKeeps(unittest.TestCase):
    """A Proof made of rows as the two functions give them - no board, no router."""

    NUDGE = {"net": "/SENSE", "between": ["part:R1", "crystal:Y1"], "layer": None, "needed_mm": None, "room_before_mm": None,
             "gap_mm": None, "gained_mm": None, "relaid": [], "refused": [], "ok": True, "applied": True,
             "moves": [{"what": "part", "id": "R1", "how": "moved", "from": [150.0, 128.8, 0.0, "B"],
                        "to": [150.0, 128.5, 0.0, "B"], "mm": 0.3, "why": "R1 stood where it may not: it is moved"}],
             "said": "closed by HR-SI-06: pad R1.1 inside the keep-out of Y1: R1 stood where it may not: it is moved"}
    CLOSED = {"pad": "D2.2", "net": "/DP", "part": "D2", "crystal": "Y1", "at": [150.4, 130.0], "of_the_area": False,
              "said": "closed by HR-SI-06: pad D2.2 inside the keep-out of Y1 - the part is not the area's: select it or move it"}

    OWN = {"pad": "R1.1", "net": "/SENSE", "part": "R1", "crystal": "Y1", "at": [150.0, 128.8], "of_the_area": True,
           "said": "closed by HR-SI-06: pad R1.1 inside the keep-out of Y1"}
    ALSO = {"pad": "J2.2", "net": "/DP", "part": "J2", "crystal": "Y1", "at": [151.85, 130.0], "of_the_area": False,
            "said": "closed by HR-SI-06: pad J2.2 inside the keep-out of Y1 - the part is not the area's: select it or move it"}
    AT_AN_EXIT = {"pad": "D5.1", "net": "/USB", "part": "D5", "crystal": "Y1", "at": [149.2, 130.0], "of_the_area": True,
                  "said": "closed by HR-SI-06: pad D5.1 inside the keep-out of Y1"}
    NO_PATH = "no path: the pads cannot be reached on the allowed layers"

    def proof(self, before, open_rows=(), closed=None, pins=()):
        found = {"pins": list(pins), "unserved": [], "budget": {}, "edge_mm": 48.0,
                 "nets": {"/SENSE": {"kind": "internal", "inside": ["R1.1", "U1.4"], "outside": [], "away": 0}}}
        rounds = [{"number": 1, "seconds": 0.0, "nudges": [], "open": len(open_rows), "exits_missed": 0,
                   "result": {"open": list(open_rows), "exits": [], "totals": {}}}]
        return prove_module.Proof(area_of(["R1", "Y1"]), None, None, found, rounds, 1, 0.0, [], [],
                                  closed_by_rule=[self.CLOSED] if closed is None else closed, before=before)

    def test_a_nudge_made_before_the_first_round_stands_in_the_proof(self):
        proof = self.proof([self.NUDGE])
        self.assertEqual(proof.state, "proven")
        data = proof.as_dict()
        self.assertEqual(len(data["nudges"]), 1)
        told = data["nudges"][0]
        self.assertEqual((told["grow"], told["round"], told["net"], told["between"]),
                         (0, 0, "/SENSE", ["part:R1", "crystal:Y1"]))
        self.assertEqual((told["layer"], told["needed_mm"], told["room_before_mm"], told["gap_mm"], told["gained_mm"]),
                         (None, None, None, None, None))
        self.assertEqual(told["moves"], self.NUDGE["moves"])
        self.assertEqual(data["moved_parts"], ["R1"])
        self.assertEqual(data["closed_by_rule"], [self.CLOSED])
        self.assertEqual(data["rounds"][0]["nudges_made"], 0)                      # round 1 itself made none

    def test_a_nudge_that_was_refused_is_no_nudge_of_the_proof_and_is_told_with_the_row_of_its_net(self):
        refused = dict(self.NUDGE, ok=False, applied=False, moves=[],
                       refused=[{"what": "part", "id": "part:R1", "why": "no place within 2 mm is legal for it"}],
                       said="closed by HR-SI-06: pad R1.1 inside the keep-out of Y1: R1 stands where it may not: no place")
        row = {"net": "/SENSE", "ends": ["R1.1", "U1.4"], "reason": "closed", "said": "closed by HR-SI-06: pad R1.1 "
               "inside the keep-out of Y1"}
        proof = self.proof([refused], [row])
        self.assertEqual((proof.state, proof.nudges), ("not_proven", []))
        self.assertEqual(proof.as_dict()["moved_parts"], [])
        self.assertEqual([(entry["net"], entry["tried"]) for entry in proof.failing], [("/SENSE", [refused["said"]])])
        self.assertNotIn("router", proof.failing[0])                               # R1.1 is not among THIS proof's closed pads

    def test_a_row_that_ends_on_a_closed_pad_says_the_rule_and_keeps_what_the_router_said(self):
        refused = dict(self.NUDGE, ok=False, applied=False, moves=[],
                       refused=[{"what": "part", "id": "part:R1", "why": "no place within 1 mm is legal for it"}],
                       said=self.OWN["said"] + ": R1 stands where it may not: no place within 1 mm is legal for it")
        rows = [
            # as the router gives them (pcbx.route: reason = the blocker class, said = its own words)
            {"net": "/SENSE", "ends": ["R1.1", "U1.4"], "reason": "end_boxed_in", "said": self.NO_PATH,
             "hemmed_by": ["part:J2", "part:D1"], "room_mm": 0.35, "needed_mm": 0.45, "layer": "F.Cu", "at": [150.9, 129.1]},
            {"net": "/DP", "ends": ["U1.5", "D2.2"], "reason": "ends_free_no_path", "said": self.NO_PATH},
            {"net": "/DP", "ends": ["D2.2", "J2.2"], "reason": "end_boxed_in", "said": self.NO_PATH},
            {"net": "/SENSE", "ends": ["U1.4", "R9.1"], "reason": "ends_free_no_path", "said": self.NO_PATH},
        ]
        pin = {"net": "/USB", "layer": "F.Cu", "at": [156.0, 130.0], "from": "D5.1", "need_mm": 0.2}
        closed = [self.CLOSED, self.OWN, self.ALSO, self.AT_AN_EXIT]
        proof = self.proof([refused], rows, closed=closed, pins=[pin])
        self.assertEqual((proof.state, len(proof.failing)), ("not_proven", 5))     # every row counts as it did
        by_ends = {tuple(row["ends"]): row for row in proof.failing}
        # one end closed, a part of the area: the rule's sentence; the router's words, the cut and the nudge's refusal stay
        own = by_ends[("R1.1", "U1.4")]
        self.assertEqual((own["reason"], own["said"]), ("closed_by_rule", self.OWN["said"]))
        self.assertEqual(own["router"], {"reason": "end_boxed_in", "said": self.NO_PATH})
        self.assertEqual((own["cut"], own["hemmed_by"], own["tried"]),
                         ({"between": ["part:J2", "part:D1"], "room_mm": 0.35, "needed_mm": 0.45, "layer": "F.Cu",
                           "at": [150.9, 129.1]}, ["part:J2", "part:D1"],
                          [refused["said"], prove_module.NO_ROOM_OPENS_IT]))     # (A-116: no nudge, no growth for it)
        # a part that is not the area's: its sentence says what to do
        other = by_ends[("U1.5", "D2.2")]
        self.assertEqual((other["reason"], other["said"], other["router"]),
                         ("closed_by_rule", self.CLOSED["said"], {"reason": "ends_free_no_path", "said": self.NO_PATH}))
        # both ends closed: both sentences, in the order of the ends
        both = by_ends[("D2.2", "J2.2")]
        self.assertEqual((both["reason"], both["said"]), ("closed_by_rule", self.CLOSED["said"] + "; " + self.ALSO["said"]))
        # an exit that was not reached from a closed pad
        at_exit = by_ends[("D5.1", "exit:F.Cu@156.0,130.0")]
        self.assertEqual((at_exit["reason"], at_exit["said"]), ("closed_by_rule", self.AT_AN_EXIT["said"]))
        self.assertEqual(at_exit["router"], {"reason": "exit_not_reached", "said": "the router did not reach the exit on the edge"})
        # a connection with no closed end is the router's row, untouched
        free = by_ends[("U1.4", "R9.1")]
        self.assertEqual((free["reason"], free["said"]), ("ends_free_no_path", self.NO_PATH))
        self.assertNotIn("router", free)
        # D-059: no row that ends on a closed pad says `no path`
        pads = {entry["pad"] for entry in closed}
        for row in proof.failing:
            if pads.intersection(row["ends"]):
                self.assertTrue(row["said"].startswith("closed by HR-SI-06: pad "), row)
                self.assertNotIn("no path", row["said"])
        self.assertEqual(prove_module.CLOSED_BY_RULE, "closed_by_rule")
        data = proof.as_dict()
        self.assertEqual((data["state"], data["failing"], data["closed_by_rule"]), ("not_proven", proof.failing, closed))

    def test_with_nothing_closed_no_row_is_touched(self):
        row = {"net": "/SENSE", "ends": ["R1.1", "U1.4"], "reason": "end_boxed_in", "said": self.NO_PATH}
        proof = self.proof([], [row], closed=[])                                   # the rule's switch off, or no crystal
        self.assertEqual([(entry["reason"], entry["said"], "router" in entry) for entry in proof.failing],
                         [("end_boxed_in", self.NO_PATH, False)])


if __name__ == "__main__":
    unittest.main()
