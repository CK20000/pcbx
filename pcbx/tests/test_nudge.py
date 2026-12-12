"""
The nudge (pcbx.nudge.widen) - task A-501, F5-1: the smallest move that opens a path.

On the small placement fixture (place_small: a SOIC-8, its capacitor beside it, a locked capacitor, a connector):

  * a cut between the capacitor and the IC that lacks 0.3 mm: the capacitor - the two-pad part - moves, straight away,
    by the need rounded up to the placer's fine grid and no farther; the copper gap then holds what the path needs
    (measured here on the pads); the new place is one the placement model calls legal; the IC is named as not moved,
    with the reason; the same call gives the same move;
  * `apply=False` says the move and leaves the board alone;
  * a part that keeps its place (locked) is never moved; nor is a need beyond the owner's limit tried;
  * a cut that already holds the need moves nothing;
  * with a placement plan no rule distance gives way: the capacitor does not end farther over its limit;
  * copper of a net, the board edge: named with the step that is theirs, never moved here;
  * a cut between a part and the BOARD'S EDGE in a neck (fixtures/a/nudge_proof: the part is as near to the other
    side of the neck): with the throat's place the part moves away from the side of the cut;
  * the values come from the registry with their reasons; without the switch the call refuses.

The scene "blocked by one part: not routable before, routed after" needs the router and stands with the proof's
tests (pcbx/tests/test_area_prove.py, task A-502).
"""
import json
import os
import unittest
from pathlib import Path

from shapely.ops import unary_union

from pcbx import improve, nudge, params
from pcbx.place import candidates
from pcbx.place import score as score_module
from pcbx.place.model import Model
from pcbx.project import Project

ROOT = Path(__file__).resolve().parent.parent.parent
FIXTURE = ROOT / "pcbx" / "tests" / "fixtures" / "c" / "place_small.kicad_pcb"
NECK = ROOT / "pcbx" / "tests" / "fixtures" / "a" / "nudge_proof.kicad_pcb"       # C7 in a neck of the board 2.22 mm high
TOL = 1e-6

_ENV_BEFORE = {}


def setUpModule():
    _ENV_BEFORE["try"] = os.environ.get(improve.ENV_TRY)
    tried = [name.strip() for name in (_ENV_BEFORE["try"] or "").split(",") if name.strip()]
    os.environ[improve.ENV_TRY] = ",".join(dict.fromkeys(tried + [nudge.SWITCH]))


def tearDownModule():
    if _ENV_BEFORE.get("try") is None:
        os.environ.pop(improve.ENV_TRY, None)
    else:
        os.environ[improve.ENV_TRY] = _ENV_BEFORE["try"]


def fixture_classes() -> dict:
    """The hand-made classes of pcbx/tests/test_blocks.py for the small fixture."""
    return {"nets": {"GND": {"class": "gnd"}, "+3V3": {"class": "power_rail"}, "/SIG": {"class": "high_speed"},
                     "/A": {"class": "slow_digital"}, "/B": {"class": "slow_digital"}, "/C": {"class": "analog"}},
            "parts": {"U1": {"class": "mcu", "role": "main_controller"}, "C1": {"class": "capacitor", "role": "decoupling"},
                      "C2": {"class": "capacitor", "role": "decoupling"}, "C3": {"class": "capacitor"},
                      "R1": {"class": "resistor"}, "J1": {"class": "connector", "role": "connector"},
                      "H1": {"class": "mechanical"}, "NT1": {"class": "net_tie"}, "E1": {"class": "test_point"},
                      "JP1": {"class": "jumper"}, "X1": {"class": "capacitor"}},
            "ground_nets": ["GND"], "supply_nets": ["+3V3"], "main_controller": "U1",
            "buses": {"SIGBUS": ["/SIG"], "AB": ["/A", "/B"]}, "converters": [], "half_bridges": [],
            "crystals": [], "shunts": []}


def fresh():
    """A fresh model of the fixture -> (project, model)."""
    project = Project.open(FIXTURE)
    return project, Model.open(project, classes=fixture_classes())


def copper(model, key, layer="F.Cu"):
    return unary_union([pad.polygon() for pad in model.parts[key].fp.pads if layer in (pad.copper_layers or ())])


def gap(model, first, second, layer="F.Cu") -> float:
    return float(copper(model, first, layer).distance(copper(model, second, layer)))


class TestTheCutBetweenACapacitorAndItsIC(unittest.TestCase):
    def setUp(self):
        self.project, self.model = fresh()
        self.before = gap(self.model, "C1", "U1")
        self.step = float(params.resolve("nudge.step", params.Context()).value)
        self.limit = float(params.resolve("nudge.passive_max", params.Context()).value)

    def test_the_two_pad_part_moves_by_the_need_and_no_farther(self):
        model = self.model
        origin = model.parts["C1"].pose
        others = {key: part.pose for key, part in model.parts.items() if key != "C1"}
        needed = self.before + 0.3
        answer = nudge.widen(model, ["part:C1", "part:U1"], needed, "F.Cu")
        self.assertTrue(answer["ok"], answer)
        self.assertTrue(answer["applied"])
        self.assertEqual([(move["what"], move["id"], move["how"]) for move in answer["moves"]], [("part", "C1", "moved")])
        move = answer["moves"][0]
        self.assertGreaterEqual(move["mm"], 0.3 - TOL)                 # the need ...
        self.assertLessEqual(move["mm"], 0.3 + self.step + TOL)        # ... rounded up to the grid, and no farther
        self.assertLessEqual(move["mm"], self.limit + TOL)
        self.assertEqual(move["from"], [round(origin[0], 4), round(origin[1], 4), float(origin[2]), origin[3]])
        placed = model.parts["C1"].pose
        self.assertEqual(move["to"], [round(placed[0], 4), round(placed[1], 4), float(placed[2]), placed[3]])
        self.assertNotEqual(placed[:2], origin[:2])
        self.assertEqual(placed[2:], origin[2:])                       # moved, not turned
        # measured again on the pads: the cut holds what the path needs
        self.assertGreaterEqual(gap(model, "C1", "U1"), needed - TOL)
        self.assertAlmostEqual(answer["room_before_mm"], self.before, places=3)
        self.assertAlmostEqual(answer["deficit_mm"], 0.3, places=3)
        self.assertGreaterEqual(answer["gained_mm"], 0.3 - 1e-3)
        self.assertGreaterEqual(answer["room_after_mm"], needed - 1e-3)
        # the place is one the model calls legal; nothing else moved; no copper ends on the part
        self.assertTrue(model.legal("C1").ok, model.legal("C1").text())
        for key, pose in others.items():
            self.assertEqual(model.parts[key].pose, pose, key)
        self.assertEqual(answer["relaid"], [])
        # the IC is named, with the reason it was not the one to move
        refused = {entry["id"]: entry["why"] for entry in answer["refused"]}
        self.assertEqual(list(refused), ["part:U1"])
        self.assertIn("8 pads", refused["part:U1"])
        self.assertIn("C1", answer["said"])
        self.assertIn("0.300 mm were missing", answer["said"])
        json.dumps(answer)

    def test_the_same_call_gives_the_same_move(self):
        first = nudge.widen(self.model, ["part:C1", "part:U1"], self.before + 0.3, "F.Cu")
        _project, again_model = fresh()
        second = nudge.widen(again_model, ["part:C1", "part:U1"], self.before + 0.3, "F.Cu")
        self.assertEqual(json.dumps(first), json.dumps(second))
        # ... and whichever feature is named first
        _project, third_model = fresh()
        third = nudge.widen(third_model, ["part:U1", "part:C1"], self.before + 0.3, "F.Cu")
        self.assertEqual(third["moves"], first["moves"])

    def test_apply_false_says_the_move_and_leaves_the_board_alone(self):
        model = self.model
        answer = nudge.widen(model, ["part:C1", "part:U1"], self.before + 0.3, "F.Cu", apply=False)
        self.assertTrue(answer["ok"])
        self.assertFalse(answer["applied"])
        self.assertEqual(model.moves(), [])
        self.assertAlmostEqual(gap(model, "C1", "U1"), self.before, places=9)
        _project, other = fresh()
        done = nudge.widen(other, ["part:C1", "part:U1"], self.before + 0.3, "F.Cu")
        self.assertEqual(answer["moves"], done["moves"])               # what it says is what the applied call does

    def test_a_caller_that_measured_the_room_itself(self):
        """The router's row: `room_mm` is the free width it found at the throat, `at` the throat's place."""
        model = self.model
        answer = nudge.widen(model, ["part:C1", "part:U1"], 0.45, "F.Cu", room_mm=0.25,
                             at=tuple(copper(model, "C1").centroid.coords[0]))
        self.assertTrue(answer["ok"], answer)
        self.assertAlmostEqual(answer["deficit_mm"], 0.2, places=3)
        self.assertGreaterEqual(answer["moves"][0]["mm"], 0.2 - TOL)
        self.assertLessEqual(answer["moves"][0]["mm"], 0.2 + self.step + TOL)
        self.assertGreaterEqual(gap(model, "C1", "U1"), self.before + 0.2 - TOL)
        self.assertGreaterEqual(answer["room_after_mm"], 0.45 - 1e-3)

    def test_a_cut_that_holds_the_need_moves_nothing(self):
        answer = nudge.widen(self.model, ["part:C1", "part:U1"], max(self.before - 0.05, 0.01), "F.Cu")
        self.assertTrue(answer["ok"])
        self.assertEqual((answer["moves"], answer["deficit_mm"]), ([], 0.0))
        self.assertEqual(self.model.moves(), [])

    def test_a_need_beyond_the_owners_limit_is_not_tried(self):
        answer = nudge.widen(self.model, ["part:C1", "part:U1"], self.before + self.limit + 0.5, "F.Cu")
        self.assertFalse(answer["ok"])
        self.assertEqual(answer["moves"], [])
        self.assertIn("more than a part is nudged", answer["said"])
        self.assertEqual(self.model.moves(), [])
        self.assertEqual(answer["limit_mm"], self.limit)


class TestWhatNeverMoves(unittest.TestCase):
    def setUp(self):
        self.project, self.model = fresh()

    def test_a_part_that_keeps_its_place_is_never_moved(self):
        model = self.model
        self.assertTrue(model.parts["C3"].fixed)                      # locked in the board file
        needed = gap(model, "C3", "U1") + 0.2
        answer = nudge.widen(model, ["part:C3", "part:U1"], needed, "F.Cu")
        self.assertFalse(answer["ok"])
        self.assertEqual(answer["moves"], [])
        refused = {entry["id"]: entry["why"] for entry in answer["refused"]}
        self.assertIn("keeps its place (locked)", refused["part:C3"])
        self.assertIn("8 pads", refused["part:U1"])
        self.assertEqual(model.moves(), [])
        # the connector as well
        answer = nudge.widen(model, ["part:J1", "part:C3"], gap(model, "J1", "C3") + 0.2, "F.Cu")
        self.assertFalse(answer["ok"])
        self.assertTrue(all("keeps its place" in entry["why"] for entry in answer["refused"]), answer["refused"])
        self.assertEqual(model.moves(), [])
        # ... and EVERY part the placement model keeps where it stands - the mounting hole, the part that carries the
        # outline, whatever is locked: each is named with the model's own reason, none is offered a move
        kept = sorted(key for key, part in model.parts.items() if part.fixed)
        self.assertIn("H1", kept)                                     # the mounting hole of the fixture
        for key in kept:
            answer = nudge.widen(model, [f"part:{key}", "part:C1"], 1.0, "F.Cu", apply=False, room_mm=0.5)
            self.assertFalse(any(move["id"] == key for move in answer["moves"]), key)
            refused = {entry["id"]: entry["why"] for entry in answer["refused"]}
            self.assertIn("keeps its place", refused[f"part:{key}"], key)
            for reason in model.parts[key].reasons:
                self.assertIn(reason, refused[f"part:{key}"], key)
        self.assertEqual(model.moves(), [])

    def test_copper_of_a_net_and_the_edge_are_named_with_the_step_that_is_theirs(self):
        model = self.model
        track = unary_union([item.shape for item in model.board.tracks if item.net == "/SIG" and item.layer == "F.Cu"])
        room = float(copper(model, "C3").distance(track))
        answer = nudge.widen(model, ["part:C3", "net:/SIG"], room + 0.2, "F.Cu")
        self.assertFalse(answer["ok"])                                 # the part is locked, the track is the router's
        refused = {entry["id"]: entry["why"] for entry in answer["refused"]}
        self.assertIn("reroute_hemming_net", refused["net:/SIG"])
        self.assertAlmostEqual(answer["room_before_mm"], room, places=3)
        edge = nudge.widen(model, ["edge", "part:C3"], 1.0, "F.Cu", room_mm=0.8)
        self.assertFalse(edge["ok"])
        self.assertIn("edge does not move", {entry["id"]: entry["why"] for entry in edge["refused"]}["edge"])
        self.assertEqual(model.moves(), [])

    def test_a_call_that_cannot_be_used_says_why(self):
        model = self.model
        with self.assertRaises(nudge.NudgeError) as caught:
            nudge.widen(model, ["part:C1", "part:Q99"], 0.5, "F.Cu")
        self.assertIn("Q99", str(caught.exception))
        with self.assertRaises(nudge.NudgeError):
            nudge.widen(model, ["part:C1"], 0.5, "F.Cu")
        with self.assertRaises(nudge.NudgeError):
            nudge.widen(model, ["part:C1", "part:U1"], 0.0, "F.Cu")
        with self.assertRaises(nudge.NudgeError) as caught:
            nudge.widen(model, ["part:C1", "moon"], 0.5, "F.Cu")
        self.assertIn("names no feature", str(caught.exception))
        with self.assertRaises(nudge.NudgeError) as caught:           # a hole has no shape here, and no room was given
            nudge.widen(model, ["part:C1", "hole"], 0.5, "F.Cu")
        self.assertIn("room_mm", str(caught.exception))
        self.assertEqual(model.moves(), [])


class TestTheCutAtTheBoardsEdge(unittest.TestCase):
    """fixtures/a/nudge_proof: C7 stands in a neck of the board, as near to the edge above it as to the one below."""

    def setUp(self):
        self.step = float(params.resolve("nudge.step", params.Context()).value)

    def test_a_cut_at_the_boards_edge_in_a_neck_is_opened_away_from_that_side(self):
        # the router's row on fixtures/a/nudge_proof: /SENSE has to pass between C7 and the edge above it - 0.48 mm
        # are free at (124.4, 119.45), the track with its clearances needs 0.60
        model = Model.open(Project.open(NECK))
        origin = model.parts["C7"].pose
        for names in (["part:C7", "edge"], ["edge", "part:C7"]):
            answer = nudge.widen(model, names, 0.6, "F.Cu", apply=False, at=(124.4, 119.45), room_mm=0.48)
            self.assertTrue(answer["ok"], answer["said"])
            move = answer["moves"][0]
            self.assertEqual((move["id"], move["how"]), ("C7", "moved"))
            self.assertEqual(move["to"][0], move["from"][0])                 # straight away from the edge above it ...
            self.assertGreater(move["to"][1], move["from"][1])               # ... which is DOWN on the board
            self.assertGreaterEqual(move["mm"], 0.12 - TOL)
            self.assertLessEqual(move["mm"], 0.12 + self.step + TOL)
            self.assertIn("edge does not move", {entry["id"]: entry["why"] for entry in answer["refused"]}["edge"])
        self.assertEqual(model.parts["C7"].pose, origin)                     # apply=False
        # without the throat's place the whole ring of the edge is the measure: the other side of the neck is as
        # near, no move gains anything - the part stays
        blind = nudge.widen(model, ["part:C7", "edge"], 0.6, "F.Cu", room_mm=0.48)
        self.assertFalse(blind["ok"])
        self.assertEqual(model.moves(), [])


class TestTheDeficitIsMeasuredOnTheCopper(unittest.TestCase):
    """The CHECKER's measure of A-501 (2026-12-07, work/CHECKER/verify/a501_measure.json) on fixtures/a/nudge_proof:
    the capacitor's pads stand 0.80 mm from the edge above and below; a track of /SENSE (0.2 mm wide, clearance
    0.2 mm, edge clearance 0.5 mm) needs 0.90 mm between pad and edge. The router reads the room on its raster -
    0.48 mm where the copper leaves 0.50 - and names the edge alone when the part stands off a raster place."""

    NEEDED, CLEARANCE = 0.6, 0.2                           # the router's measure: the track and two clearances

    def setUp(self):
        self.model = Model.open(Project.open(NECK))
        self.step = float(params.resolve("nudge.step", params.Context()).value)

    def shifted(self, dy: float) -> Model:
        x, y, rot, side = self.model.parts["C7"].pose
        self.model.move("C7", x, round(y + dy, 4), rot, side, check=False)
        return self.model

    def test_the_move_is_what_the_copper_lacks_whatever_the_raster_read(self):
        answers = [nudge.widen(self.model, ["part:C7", "edge"], self.NEEDED, "F.Cu", apply=False, at=(124.4, 119.45),
                               room_mm=read, clearance_mm=self.CLEARANCE) for read in (0.48, 0.45, 0.5, 0.52)]
        first = answers[0]
        self.assertTrue(first["ok"], first["said"])
        self.assertEqual(first["gap_mm"], {"have": 0.8, "needed": 0.9})          # 0.2 + 0.2 to the pad + 0.5 to the edge
        self.assertEqual((first["deficit_mm"], first["room_before_mm"]), (0.1, 0.5))
        move = first["moves"][0]
        self.assertEqual((move["id"], move["how"], move["mm"]), ("C7", "moved", 0.1))      # two grid steps, not three
        self.assertEqual((move["to"][0], round(move["to"][1] - move["from"][1], 4)), (move["from"][0], 0.1))
        self.assertEqual((first["gained_mm"], first["room_after_mm"]), (0.1, 0.6))
        self.assertIn("0.100 mm were missing", first["said"])
        for again in answers[1:]:                                                 # the caller's reading decides nothing
            self.assertEqual((again["moves"], again["gap_mm"], again["deficit_mm"]), (first["moves"], first["gap_mm"], 0.1))
        # without the net's clearance the call is the one it was: the caller's room is the measure (0.12 are missing)
        old = nudge.widen(self.model, ["part:C7", "edge"], self.NEEDED, "F.Cu", apply=False, at=(124.4, 119.45), room_mm=0.48)
        self.assertIsNone(old["gap_mm"])
        self.assertEqual((old["deficit_mm"], old["moves"][0]["mm"]), (0.12, 0.15))
        self.assertEqual(self.model.moves(), [])

    def test_a_part_a_few_hundredths_off_its_place_moves_by_the_smallest_grid_step_that_opens(self):
        # (how far C7 stands below its place, the gap above it, the move): 0.85 lacks 0.05 - one step; 0.84 lacks
        # 0.06 and 0.82 lacks 0.08 - two steps; never the step more that a deficit read short would cost
        for dy, have, moved in ((0.05, 0.85, 0.05), (0.04, 0.84, 0.1), (0.02, 0.82, 0.1)):
            model = Model.open(Project.open(NECK))
            x, y, rot, side = model.parts["C7"].pose
            model.move("C7", x, round(y + dy, 4), rot, side, check=False)
            answer = nudge.widen(model, ["part:C7", "edge"], self.NEEDED, "F.Cu", at=(124.4, 119.45), room_mm=0.48,
                                 clearance_mm=self.CLEARANCE)
            self.assertTrue(answer["ok"], answer["said"])
            self.assertEqual(answer["gap_mm"], {"have": have, "needed": 0.9}, dy)
            self.assertEqual(answer["moves"][0]["mm"], moved, dy)
            self.assertGreater(answer["moves"][0]["to"][1], answer["moves"][0]["from"][1], dy)      # away from the edge above
            self.assertGreaterEqual(float(copper(model, "C7").distance(model.outline.boundary)), 0.5 - TOL)     # still legal below

    def test_a_cut_that_the_copper_holds_moves_nothing_though_the_raster_read_it_short(self):
        model = self.shifted(0.1)                               # 0.90 mm above the capacitor: a track passes there
        answer = nudge.widen(model, ["part:C7", "edge"], self.NEEDED, "F.Cu", at=(124.4, 119.4), room_mm=0.55,
                             clearance_mm=self.CLEARANCE)
        self.assertTrue(answer["ok"])
        self.assertEqual((answer["moves"], answer["deficit_mm"], answer["gap_mm"]), ([], 0.0, {"have": 0.9, "needed": 0.9}))
        self.assertIn("nothing has to move", answer["said"])

    def test_the_narrow_places_at_the_edge_name_the_part_the_router_did_not(self):
        between = ((113.7, 107.365), (139.52, 120.0))           # the two ends of /SENSE: U1.7 and R1.1
        # as the fixture stands: both sides of C7 lack 0.1 mm - the side nearer to the cut the router named comes first
        found = nudge.narrow_places(self.model, self.NEEDED, self.CLEARANCE, "F.Cu", at=(120.0, 119.45), between=between)
        self.assertEqual([(entry["part"], entry["lack_mm"], entry["have_mm"], entry["needed_mm"]) for entry in found],
                         [("C7", 0.1, 0.8, 0.9), ("C7", 0.1, 0.8, 0.9)])
        self.assertLess(found[0]["at"][1], 120.0)               # above the capacitor, where the router's cut lies
        self.assertGreater(found[1]["at"][1], 120.0)
        self.assertEqual(list(found[0]), ["part", "lack_mm", "have_mm", "needed_mm", "at"])
        # 0.05 mm lower: the side that lacks least first - whatever side the router's corner lies on
        model = self.shifted(0.05)
        for at in ((120.0, 119.45), (120.0, 120.55), None):
            found = nudge.narrow_places(model, self.NEEDED, self.CLEARANCE, "F.Cu", at=at, between=between)
            self.assertEqual([(entry["part"], entry["lack_mm"]) for entry in found], [("C7", 0.05), ("C7", 0.15)], at)
        # that place and the edge are the cut: opened by the one step that is missing
        answer = nudge.widen(model, ["part:C7", "edge"], self.NEEDED, "F.Cu", at=found[0]["at"], room_mm=0.32,
                             clearance_mm=self.CLEARANCE)
        self.assertEqual((answer["ok"], answer["moves"][0]["mm"]), (True, 0.05))
        # the path passes above the capacitor now; what is still narrow is its other side
        left = nudge.narrow_places(model, self.NEEDED, self.CLEARANCE, "F.Cu")
        self.assertEqual([(entry["part"], entry["lack_mm"]) for entry in left], [("C7", 0.2)])
        self.assertGreater(left[0]["at"][1], 120.0)

    def test_what_is_no_narrow_place(self):
        model = self.model
        # a path that needs less than the copper leaves; a part that is not between the connection's two ends
        self.assertEqual(nudge.narrow_places(model, 0.5, self.CLEARANCE, "F.Cu"), [])
        self.assertEqual(nudge.narrow_places(model, self.NEEDED, self.CLEARANCE, "F.Cu", between=((130.5, 110.0), (150.0, 110.0))), [])
        # a part that keeps its place is no part of such a cut: the nudge has nothing to move there
        model.parts["C7"].fixed, model.parts["C7"].reasons = True, ["locked"]
        self.assertEqual(nudge.narrow_places(model, self.NEEDED, self.CLEARANCE, "F.Cu"), [])
        # a need that is no track and two clearances names nothing
        self.assertEqual(nudge.narrow_places(Model.open(Project.open(NECK)), 0.4, 0.2, "F.Cu"), [])


class TestAPartThatDrawsTheBoardsEdge(unittest.TestCase):
    """A footprint with a drawing on Edge.Cuts - a cut-out of its own - is the placer's to carry along; a nudge moves
    no edge (the CHECKER's scene `carrier`: C7 with a slot between its pads)."""

    def test_it_is_named_and_never_moved(self):
        model = Model.open(Project.open(NECK))
        board = model.board
        capacitor = model.parts["C7"].fp
        board.part_edge_owners.append(capacitor)                # as the board reads a footprint's drawing on Edge.Cuts
        board.part_edge_lines.append([(124.85, 119.85), (125.15, 119.85)])
        self.assertFalse(model.parts["C7"].fixed)               # the placement model lets such a part move
        answer = nudge.widen(model, ["part:C7", "edge"], 0.6, "F.Cu", at=(124.4, 119.45), room_mm=0.48, clearance_mm=0.2)
        self.assertFalse(answer["ok"])
        self.assertEqual(answer["moves"], [])
        refused = {entry["id"]: entry["why"] for entry in answer["refused"]}
        self.assertIn("1 drawings of the board's edge", refused["part:C7"])
        self.assertIn("edge does not move", refused["part:C7"])
        self.assertEqual(nudge.narrow_places(model, 0.6, 0.2, "F.Cu"), [])
        self.assertEqual(model.moves(), [])


class TestNoRuleDistanceGivesWay(unittest.TestCase):
    def test_with_a_plan_the_capacitor_does_not_end_farther_over_its_limit(self):
        project, model = fresh()
        plan = candidates.Plan(project, fixture_classes(), model=model)
        before = score_module.here(plan, "C1")
        over_before, room = float(before.over[0]), gap(model, "C1", "U1")
        answer = nudge.widen(model, ["part:C1", "part:U1"], room + 0.3, "F.Cu", plan=plan)
        after = score_module.here(plan, "C1")
        self.assertLessEqual(float(after.over[0]), over_before + 1e-9)        # whatever was decided: never farther over
        if answer["ok"]:
            self.assertGreaterEqual(gap(model, "C1", "U1"), room + 0.3 - TOL)
        else:
            self.assertEqual(model.moves(), [])
            refused = {entry["id"]: entry["why"] for entry in answer["refused"]}
            self.assertIn("part:C1", refused)
            self.assertTrue("rule distance" in refused["part:C1"] or "not legal" in refused["part:C1"]
                            or "hard rule" in refused["part:C1"], refused)
        # without the plan the same cut is opened: the plan is what held the part (or nothing did)
        _project, plain = fresh()
        self.assertTrue(nudge.widen(plain, ["part:C1", "part:U1"], room + 0.3, "F.Cu")["ok"])


class TestValuesAndSwitch(unittest.TestCase):
    def test_every_value_is_declared_with_its_reason(self):
        context = params.Context()
        for key, unit in (("nudge.passive_max", "mm"), ("nudge.via_max", "mm"), ("nudge.track_max", "mm"),
                          ("nudge.rotate_passive", ""), ("nudge.step", "mm"), ("nudge.margin", "mm")):
            record = params.resolve(key, context)
            self.assertEqual(record.unit, unit, key)
            self.assertTrue(record.reason, key)
            self.assertIn(record.origin, params.ORIGINS, key)
            self.assertTrue(record.trail, key)
        self.assertEqual(params.problems(context.records()), [])
        # the limits are the knowledge base's own numbers, read where they stand
        from pcbx import knowledge
        nudges = knowledge.load().pref["placement"]["nudges"]
        self.assertEqual(params.resolve("nudge.passive_max", context).value, float(nudges["passive_move_max_mm"]))
        self.assertEqual(params.resolve("nudge.via_max", context).value, float(nudges["via_shift_max_mm"]))
        self.assertEqual(params.resolve("nudge.track_max", context).value, float(nudges["track_nudge_max_mm"]))
        self.assertEqual(params.resolve("nudge.rotate_passive", context).value, bool(nudges["passive_rotate_180"]))
        self.assertEqual(params.resolve("nudge.step", context).value, candidates.FINE_STEP_MM)
        # ... through the registry's own record of that number (pcbx.params.known): the trail names its key
        limit = params.resolve("nudge.passive_max", context)
        self.assertIn("pref.placement.nudges.passive_move_max_mm", limit.trail[0]["source"])
        self.assertEqual(params.resolve("pref.placement.nudges.passive_move_max_mm", context).value, limit.value)
        # the owner's own value lies above the approved one and is said
        own = params.Context(owner={"nudge.passive_max": 0.4})
        record = params.resolve("nudge.passive_max", own)
        self.assertEqual((record.value, record.origin, record.calculated), (0.4, "owner", float(nudges["passive_move_max_mm"])))

    def test_the_owners_limit_is_the_one_that_bounds_the_move(self):
        _project, model = fresh()
        room = gap(model, "C1", "U1")
        tight = params.Context(owner={"nudge.passive_max": 0.2})
        answer = nudge.widen(model, ["part:C1", "part:U1"], room + 0.3, "F.Cu", context=tight)
        self.assertFalse(answer["ok"])
        self.assertEqual(answer["limit_mm"], 0.2)
        self.assertEqual(model.moves(), [])

    def test_without_the_switch_the_call_refuses(self):
        _project, model = fresh()
        tried = os.environ.get(improve.ENV_TRY, "")
        if nudge.SWITCH in improve.active()["kept"]:
            self.skipTest(f"{nudge.SWITCH} is kept in this tree: there is no 'off' to test in this process")
        try:
            os.environ[improve.ENV_TRY] = ",".join(name for name in tried.split(",") if name.strip() and name.strip() != nudge.SWITCH)
            with self.assertRaises(nudge.NudgeError) as caught:
                nudge.widen(model, ["part:C1", "part:U1"], 5.0, "F.Cu")
            self.assertIn(nudge.SWITCH, str(caught.exception))
        finally:
            os.environ[improve.ENV_TRY] = tried
        self.assertEqual(model.moves(), [])


if __name__ == "__main__":
    unittest.main()
