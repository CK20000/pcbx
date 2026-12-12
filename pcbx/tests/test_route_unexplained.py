"""
B-341 (switch L-742) - a refusal for a finding of KiCad that names NO copper, in the last stage of a board that came
with copper of the blocks (pcbx.route.run):

  (1) the adoption gate is asked against the board WITHOUT this run's copper wherever copper was brought along
      (`_named_by_kicad(..., brought=True)`): the board as it came holds the blocks' locked copper, and once a
      take-off has removed one item of it the gate ends "locked copper: n missing" after its first check - K-504:
      asked at 16 judgements, it named copper and took none at 6, all on automation.place and pw_foc_drive.place;
  (2) a net whose copper went on that path of `_take_off` - the gate's piece or the nearest copper - goes to the mend
      WITH THE PLACES KiCad named (`_places_kicad_names`), and the mend lays it again only clear of them (`_ClearOf`,
      a guard on the router of the mend): K-504, pw_foc_drive.place - the same three items of 3V3 taken off and laid
      back three times, the same refusal each time.

With the switch off no line of either clause is reached: `_take_off` hands nothing over, `_named_by_kicad` is asked as
before, the mend has no guard of this kind. No KiCad is needed: small boards, a real router, reports written by hand,
stand-ins for the adoption gate.
"""
import json
import shutil
import unittest
import uuid
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import shapely

from pcbx.board import Board
from pcbx.designrules import Rules
from pcbx.route import run as route_run
from pcbx.route.core import Router, Transaction
from pcbx.tests.test_route_core import TMP, tiny_board

STARVED = "Thermal relief connection to zone incomplete (layer F.Cu; zone min spoke count 2; actual 1)"


def only(switch: str):
    """pcbx.improve.on with exactly this switch on."""
    return mock.patch("pcbx.improve.on", side_effect=lambda name: name == switch)


def all_off():
    return mock.patch("pcbx.improve.on", return_value=False)


def reports(folder: Path, new_pads, old_pads=()) -> dict:
    """KiCad's two reports written by hand: the input's (`old_pads`) and the judged board's (both) - each pad a
    `starved_thermal` with its zone, as KiCad writes it. -> the verdict's two paths."""
    folder.mkdir(parents=True, exist_ok=True)

    def entry(ref: str, x: float, y: float) -> dict:
        return {"type": "starved_thermal", "severity": "error", "description": STARVED,
                "items": [{"description": "Zone [B] on F.Cu", "pos": {"x": 10.0, "y": 10.0}, "uuid": "zone-b"},
                          {"description": f"Pad 1 [B] of {ref} on F.Cu", "pos": {"x": x, "y": y}, "uuid": f"pad-{ref}"}]}

    def write(name: str, pads) -> str:
        path = folder / name
        path.write_text(json.dumps({"violations": [entry(*pad) for pad in pads]}), encoding="utf-8")
        return str(path)

    return {"before_report": write("before.json", old_pads), "after_report": write("after.json", list(old_pads) + list(new_pads))}


def edge_distance(item, place) -> float:
    """From the edge of a laid track or via to a place - as the guard and `_beside_kicads_findings` measure."""
    spot = shapely.Point(place[0], place[1])
    if type(item).__name__ == "Track":
        return shapely.LineString([item.start, item.end]).distance(spot) - item.width / 2.0
    return shapely.Point(item.x, item.y).distance(spot) - item.size / 2.0


class ThePlacesKiCadNames(unittest.TestCase):
    """`_places_kicad_names`: the places of the NEW errors of KiCad's report - the pad, never the zone's corner - with
    the layer KiCad names."""

    def test_the_new_findings_give_their_pads_place_and_layer_and_the_inputs_findings_none(self):
        folder = TMP / f"places_{uuid.uuid4().hex[:6]}"
        self.addCleanup(shutil.rmtree, folder, True)
        verdict = reports(folder, new_pads=[("U2", 15.0, 15.0), ("C6", 17.5, 12.25)], old_pads=[("C4", 30.0, 30.0)])
        self.assertEqual(route_run._places_kicad_names(None, verdict), [(15.0, 15.0, "F.Cu"), (17.5, 12.25, "F.Cu")])
        # the input's own report may come with the stage's "before" instead of the verdict
        before = {"report": verdict["before_report"]}
        self.assertEqual(route_run._places_kicad_names(before, {"after_report": verdict["after_report"]}),
                         [(15.0, 15.0, "F.Cu"), (17.5, 12.25, "F.Cu")])
        # nothing new: nothing named; no report: nothing named
        self.assertEqual(route_run._places_kicad_names(None, dict(verdict, after_report=verdict["before_report"])), [])
        self.assertEqual(route_run._places_kicad_names(None, {}), [])

    def test_a_finding_without_a_layer_in_its_words_takes_the_layer_of_its_item_or_none(self):
        folder = TMP / f"places_{uuid.uuid4().hex[:6]}"
        folder.mkdir(parents=True)
        self.addCleanup(shutil.rmtree, folder, True)
        path = folder / "after.json"
        path.write_text(json.dumps({"violations": [
            {"type": "clearance", "severity": "error", "description": "Clearance violation (netclass 'Default' clearance 0.2 mm; actual 0.1 mm)",
             "items": [{"description": "Track [A] on B.Cu, length 2 mm", "pos": {"x": 12.0, "y": 13.0}, "uuid": "t1"},
                       {"description": "Via [B]", "pos": {"x": 12.5, "y": 13.0}, "uuid": "v1"}]},
            {"type": "clearance", "severity": "warning", "description": "a warning is no error", "items": [
                {"description": "Track [A] on B.Cu", "pos": {"x": 1.0, "y": 1.0}, "uuid": "t2"}]}]}), encoding="utf-8")
        self.assertEqual(route_run._places_kicad_names(None, {"after_report": str(path)}),
                         [(12.0, 13.0, "B.Cu"), (12.5, 13.0, None)])


class TheGuardKeepsANetClearOfAPlace(unittest.TestCase):
    """`_ClearOf`: what it calls a problem, and what the router's search does with it."""

    def test_what_is_a_problem_and_what_is_none(self):
        guard = route_run._ClearOf({"A": [(15.0, 15.0, "F.Cu")]}, reach=1.0)

        def track(layer, start, end, net="A", width=0.2):
            return {"kind": "track", "net": net, "layer": layer, "start": start, "end": end, "width": width}

        def via(at, net="A"):
            return {"kind": "via", "net": net, "at": at, "size": 0.6, "drill": 0.3, "layers": ("F.Cu", "B.Cu")}

        through = guard.problems("A", [track("F.Cu", (11.0, 14.0), (13.0, 14.0)), track("F.Cu", (13.0, 15.5), (17.0, 15.5))])
        self.assertEqual(len(through), 1)
        problem = through[0]
        self.assertEqual((problem["type"], problem["index"], problem["at"], problem["layer"]), ("kicad_place", 1, (15.0, 15.0), "F.Cu"))
        self.assertAlmostEqual(problem["value"], 0.4)                    # 0.5 mm from the centre line, 0.1 mm of it copper
        self.assertAlmostEqual(problem["limit"], 1.0)
        self.assertAlmostEqual(problem["close"], 1.1)                    # the reach and half the track: its edge keeps the reach
        self.assertEqual(guard.problems("A", [track("F.Cu", (13.0, 16.2), (17.0, 16.2))]), [])           # 1.1 mm from its edge
        self.assertEqual(guard.problems("A", [track("B.Cu", (13.0, 15.0), (17.0, 15.0))]), [])           # under it, on another layer
        self.assertEqual(guard.problems("B", [track("F.Cu", (13.0, 15.0), (17.0, 15.0), net="B")]), [])   # a net nobody handed over
        near = guard.problems("A", [via((15.0, 16.0))])                  # a via stands on every layer: 0.7 mm from its edge
        self.assertEqual((len(near), near[0]["layer"]), (1, None))
        self.assertAlmostEqual(near[0]["close"], 1.3)
        self.assertEqual(guard.problems("A", [via((15.0, 16.4))]), [])   # 1.1 mm from its edge
        anywhere = route_run._ClearOf({"A": [(15.0, 15.0, None)]}, reach=1.0)       # KiCad named no layer: every layer
        self.assertEqual(len(anywhere.problems("A", [track("B.Cu", (13.0, 15.0), (17.0, 15.0))])), 1)
        self.assertEqual(route_run._ClearOf({"A": [(15.0, 15.0, "F.Cu")]}).reach, route_run.KICAD_REACH_MM)

    def router_with(self, name: str, places, reach=None):
        board = tiny_board([("P1", 11, 15, "A"), ("P2", 19, 15, "A")], name)
        self.addCleanup(shutil.rmtree, Path(board.path).parent, True)
        router = Router(board, Rules(board, None, None))
        if places is not None:
            router.guards = [route_run._ClearOf({"A": places}) if reach is None else route_run._ClearOf({"A": places}, reach)]
        return board, router

    def test_the_search_goes_round_the_place_where_the_straight_way_runs_through_it(self):
        place = (15.0, 15.0, "F.Cu")
        _board, plain = self.router_with("straight", None)
        self.assertEqual(plain.route_net("A")["open"], 0)
        self.assertLess(min(edge_distance(item, place) for item in plain.laid), 0.5)        # the straight way runs through it
        _board, router = self.router_with("round", [place])
        result = router.route_net("A")
        self.assertEqual((result["open"], result["routed"]), (0, 1), result["reasons"])
        self.assertEqual(len(router.groups("A")), 1)                     # the two pads are one piece of copper
        on_its_layer = [item for item in router.laid if type(item).__name__ == "Via" or item.layer == "F.Cu"]
        self.assertTrue(on_its_layer)
        self.assertGreaterEqual(min(edge_distance(item, place) for item in on_its_layer), route_run.KICAD_REACH_MM - 1e-6)

    def test_where_no_way_is_left_the_connection_stays_open(self):
        _board, router = self.router_with("no_way", [(19.0, 15.0, None)])       # the place is the net's own pad, on every layer
        result = router.route_net("A")
        self.assertEqual((result["open"], result["routed"]), (1, 0))
        self.assertEqual(router.laid, [])
        self.assertIn("kicad_place", result["reasons"][0])
        self.assertIn("a place KiCad named", result["reasons"][0])


class WhatTheTakeOffHandsTheMend(unittest.TestCase):
    """`_take_off` on a break of a DRC rule that names no copper: with L-742 the nets whose copper goes - the gate's
    piece or the nearest copper - come back with the places KiCad named; without it, and where the judge names the
    copper, nothing is handed over."""

    def stage(self, name: str):
        board = tiny_board([("P1", 12, 12, "A"), ("P2", 18, 12, "A"), ("P3", 15, 13, "B")], name)
        folder = Path(board.path).parent
        self.addCleanup(shutil.rmtree, folder, True)
        router = Router(board, Rules(board, None, None))
        transaction = Transaction(router)
        transaction.lay([{"kind": "track", "net": "A", "layer": "F.Cu", "start": (12.0, 12.0), "end": (18.0, 12.0), "width": 0.2}])
        laid = transaction.commit()
        logged = []
        run = SimpleNamespace(log=logged.append, deviation=lambda *args, **kwargs: None)
        verdict = dict(reports(folder, new_pads=[("P3", 15.0, 13.0)]),
                       breaks=[{"rule": "HR-OUT-03", "findings": 1, "detail": "1 violation type(s) with more DRC errors than in the "
                                "input: starved_thermal 0 -> 1", "items": [], "nets": [], "uuids": [], "parts": []}])
        return board, router, run, logged, verdict, laid[0].uuid

    def take_off(self, board, router, run, verdict, state):
        return route_run._take_off(run, router, board, None, None, None, {}, verdict, {}, last=False, fall_back=True, state=state)

    def test_the_nearest_copper_goes_and_its_net_comes_back_with_the_place(self):
        board, router, run, logged, verdict, _uuid = self.stage("nearest")
        with only("L-742"), mock.patch("pcbx.route.run._named_by_kicad", return_value=set()) as gate:
            removed = self.take_off(board, router, run, verdict, {})
        self.assertEqual((removed["items"], removed["nets"]), (1, ["A"]))
        self.assertIn("the copper nearest to the place KiCad names", removed["by"])
        self.assertEqual(removed["clear_of"], {"A": [(15.0, 13.0, "F.Cu")]})
        self.assertFalse(gate.call_args.kwargs["brought"])                # nothing was brought along: the gate as before
        self.assertTrue([line for line in logged if "names no copper" in line and "L-742" in line], logged)
        self.assertEqual(len(board.tracks), 0)

    def test_the_gates_piece_comes_back_with_the_place_too(self):
        board, router, run, _logged, verdict, laid_uuid = self.stage("gate")
        with only("L-742"), mock.patch("pcbx.route.run._named_by_kicad", return_value={laid_uuid}) as gate, \
                mock.patch("pcbx.route.run._beside_kicads_findings") as nearest:
            removed = self.take_off(board, router, run, verdict, {"brought": {"some-uuid-of-the-blocks"}})
        self.assertIn("the piece KiCad's report names", removed["by"])
        self.assertEqual(removed["clear_of"], {"A": [(15.0, 13.0, "F.Cu")]})
        self.assertTrue(gate.call_args.kwargs["brought"])                 # copper was brought along: the gate hears of it
        nearest.assert_not_called()

    def test_without_the_switch_the_same_copper_goes_and_nothing_is_handed_over(self):
        for state in ({}, {"brought": {"some-uuid-of-the-blocks"}}, None):
            board, router, run, logged, verdict, _uuid = self.stage("off")
            with all_off(), mock.patch("pcbx.route.run._named_by_kicad", return_value=set()) as gate:
                removed = self.take_off(board, router, run, verdict, state)
            self.assertEqual((removed["items"], removed["nets"], removed["clear_of"]), (1, ["A"], {}))
            self.assertFalse(gate.call_args.kwargs["brought"])
            self.assertFalse([line for line in logged if "L-742" in line])

    def test_the_stage_of_before_the_change_hands_nothing_over_with_the_switch_on(self):
        """`state` is how the settle says it wants the hand-over: a caller that gives none gets the tree's behaviour."""
        board, router, run, _logged, verdict, _uuid = self.stage("no_state")
        with only("L-742"), mock.patch("pcbx.route.run._named_by_kicad", return_value=set()) as gate:
            removed = route_run._take_off(run, router, board, None, None, None, {}, verdict, {}, last=False, fall_back=True)
        self.assertEqual((removed["items"], removed["clear_of"]), (1, {}))
        self.assertFalse(gate.call_args.kwargs["brought"])

    def test_copper_the_judge_names_is_not_handed_over(self):
        """HR-SI-02 names its copper: the router obeys that rule and the mend goes another way by itself (K-504:
        pic_programmer.place, 17 nets laid back after judgement 1 and accepted next)."""
        board, router, run, _logged, verdict, laid_uuid = self.stage("named")
        verdict["breaks"] = [{"rule": "HR-SI-02", "findings": 1, "detail": "1 fast net(s) with new track and too little reference "
                              "copper under them: A", "items": [], "nets": ["A"], "uuids": [laid_uuid], "parts": []}]
        with only("L-742"), mock.patch("pcbx.route.run._named_by_kicad") as gate:
            removed = self.take_off(board, router, run, verdict, {"brought": {"some-uuid-of-the-blocks"}})
        self.assertEqual((removed["items"], removed["nets"], removed["clear_of"]), (1, ["A"], {}))
        gate.assert_not_called()

    def test_a_finding_without_a_place_hands_nothing_over(self):
        """An open net (HR-OUT-02) is no error of KiCad's report with a place: the gate's piece goes, the mend is free."""
        board, router, run, _logged, verdict, laid_uuid = self.stage("no_place")
        verdict["after_report"] = verdict["before_report"]              # no new error in KiCad's report
        verdict["breaks"] = [{"rule": "HR-OUT-02", "findings": 1, "detail": "1 net(s) with more open connections: B 0 -> 1",
                              "items": [], "nets": [], "uuids": [], "parts": []}]
        with only("L-742"), mock.patch("pcbx.route.run._named_by_kicad", return_value={laid_uuid}):
            removed = self.take_off(board, router, run, verdict, {})
        self.assertEqual((removed["items"], removed["clear_of"]), (1, {}))


class TheGateIsAskedAgainstTheBoardWithoutTheRunsCopper(unittest.TestCase):
    """`_named_by_kicad(..., brought=True)`: the "before" the adoption gate gets is the laid board without the copper
    of this run - the blocks' copper that is still there included - and no longer the board as it came."""

    def setUp(self):
        self.board = tiny_board([("P1", 12, 12, "A"), ("P2", 18, 12, "A"), ("P3", 12, 17, "B"), ("P4", 18, 17, "B")], "gate_before")
        self.folder = Path(self.board.path).parent
        self.addCleanup(shutil.rmtree, self.folder, True)
        # the board as it came: an old locked track of the INPUT, and two locked tracks of the blocks
        self.inherited = self.board.add_track("B", "F.Cu", (12.0, 17.0), (14.0, 17.0), 0.2, locked=True)
        self.block_kept = self.board.add_track("A", "F.Cu", (12.0, 12.0), (14.0, 12.0), 0.2, locked=True)
        self.block_gone = self.board.add_track("A", "F.Cu", (16.0, 12.0), (18.0, 12.0), 0.2, locked=True)
        came = self.board.save(self.folder / "came" / "tiny.kicad_pcb")
        self.pristine = SimpleNamespace(pcb_path=came, dir=came.parent, name="tiny")
        # the board the judge refused: a take-off has removed one track of the blocks, the stage laid one of its own
        self.board.remove(self.block_gone)
        self.own = self.board.add_track("B", "F.Cu", (16.0, 17.0), (18.0, 17.0), 0.2)
        self.laid = self.board.save(self.folder / "laid_3" / "tiny.kicad_pcb")
        self.new_items = {"tracks": [self.block_kept.uuid, self.own.uuid], "vias": [], "zones": []}
        self.asked = []
        self.run = SimpleNamespace(log=lambda text: None, scratch=self.scratch)

    def scratch(self, name: str) -> Path:
        folder = self.folder / "scratch" / name
        folder.mkdir(parents=True, exist_ok=True)
        return folder

    def salvage(self, start, laid, items, protected, plan, **more):
        self.asked.append({"start": Path(start), "laid": Path(laid), "items": items, "before": more.get("before")})
        return {"new_items": {"tracks": [self.block_kept.uuid], "vias": []}}       # the gate keeps one track, the other goes

    def ask(self, **more) -> set:
        with mock.patch("pcbx.route.backends._adopt.salvage", side_effect=self.salvage), \
                mock.patch("pcbx.route.run.kicad.copy_project_context"):
            return route_run._named_by_kicad(self.run, self.pristine, self.laid, {"report": "the input's"}, {}, self.new_items,
                                             None, None, **more)

    def test_with_copper_brought_along_the_before_is_the_laid_board_without_the_runs_copper(self):
        self.assertEqual(self.ask(brought=True), {self.own.uuid})
        asked = self.asked[0]
        self.assertNotEqual(asked["start"], self.pristine.pcb_path)
        self.assertIsNone(asked["before"])                              # the gate asks KiCad about that board itself
        before = Board.load(asked["start"])
        on_it = {item.uuid for item in before.tracks}
        self.assertEqual(on_it, {self.inherited.uuid})                  # the input's own copper stays, the run's is off
        # what made the gate deaf: every locked item of its "before" has to stand on the candidate
        candidate = {item.uuid for item in Board.load(self.laid).tracks}
        self.assertTrue({item.uuid for item in before.tracks if item.locked} <= candidate)
        came = Board.load(self.pristine.pcb_path)
        self.assertFalse({item.uuid for item in came.tracks if item.locked} <= candidate)       # ... which the board as it came cannot

    def test_without_it_the_before_is_the_board_as_it_came(self):
        self.assertEqual(self.ask(), {self.own.uuid})
        self.assertEqual(self.ask(brought=False), {self.own.uuid})
        for asked in self.asked:
            self.assertEqual(asked["start"], self.pristine.pcb_path)
            self.assertEqual(asked["before"], {"report": "the input's"})


class TheMendLaysItBackOnlyClearOfThePlaces(unittest.TestCase):
    """`_mend` with state["clear_of"]: a real router on a small board whose net A was joined when the stage began (0
    open 'before the run') and has no copper now - a take-off removed it."""

    def setUp(self):
        self.board = tiny_board([("P1", 11, 15, "A"), ("P2", 19, 15, "A")], "mend_clear")
        self.addCleanup(shutil.rmtree, Path(self.board.path).parent, True)
        self.router = Router(self.board, Rules(self.board, None, None))
        self.logged = []
        self.run = SimpleNamespace(log=self.logged.append, options={})
        self.place = (15.0, 15.0, "F.Cu")

    def state(self, **more) -> dict:
        return dict({"opens_before": {"A": 0}, "in_force": SimpleNamespace(pro=None, dru=None), "in_pad": False,
                     "clock": SimpleNamespace(left_for_mending=lambda: 100.0)}, **more)

    def mend(self, state: dict):
        with all_off():                                                 # the mend reads the state, not the switch
            return route_run._mend(self.run, self.router, self.board.path, {}, state, 0)

    def test_without_places_the_net_is_laid_back_the_straight_way(self):
        again = self.mend(self.state())
        self.assertEqual((again["nets"], again["joined"]), (["A"], 1))
        self.assertLess(min(edge_distance(item, self.place) for item in again["router"].laid), 0.5)
        self.assertFalse([line for line in self.logged if "L-742" in line])

    def test_with_the_places_it_is_laid_back_clear_of_them(self):
        again = self.mend(self.state(clear_of={"A": [self.place]}))
        self.assertEqual((again["nets"], again["joined"]), (["A"], 1))
        mender = again["router"]
        self.assertEqual(len(mender.groups("A")), 1)
        on_its_layer = [item for item in mender.laid if type(item).__name__ == "Via" or item.layer == "F.Cu"]
        self.assertGreaterEqual(min(edge_distance(item, self.place) for item in on_its_layer), route_run.KICAD_REACH_MM - 1e-6)
        self.assertTrue([line for line in self.logged if "only clear of the 1 place(s) KiCad named" in line and "L-742" in line])
        # the guard was the mend's own: the router that goes on has the guard of the pours and no other
        self.assertFalse([guard for guard in mender.guards if isinstance(guard, route_run._ClearOf)])

    def test_where_no_way_is_clear_of_them_the_net_stays_open_and_is_not_tried_again(self):
        state = self.state(clear_of={"A": [(19.0, 15.0, None)]})        # the place is the net's own pad
        self.assertIsNone(self.mend(state))                             # no copper was laid: the judge sees the board without it
        self.assertEqual(state["mend_gave_nothing"], {"A"})
        self.assertIsNone(self.mend(state))
        self.assertIn("not laid again: its last mend joined nothing", self.logged[-1])

    def test_a_net_nobody_handed_over_is_not_asked_about(self):
        again = self.mend(self.state(clear_of={"B": [self.place]}))
        self.assertEqual((again["nets"], again["joined"]), (["A"], 1))
        self.assertLess(min(edge_distance(item, self.place) for item in again["router"].laid), 0.5)


class TheCircleOnASmallBoard(unittest.TestCase):
    """`_settle` as a whole, with stand-ins for KiCad's fill and for the judge only: net A was joined by copper of the
    blocks when the stage began, and that copper starves the pad P3 - the judge refuses the board for it (HR-OUT-03,
    no copper named) as long as copper of A lies nearer than 1 mm to the pad, and the adoption gate names nothing.
    WITHOUT THE SWITCH the figure of pw_foc_drive.place in K-504: the copper goes as the nearest, the mend lays the same
    again, the judge refuses the same - until the mend's rounds are used up and A stays open. WITH IT: one take-off, one
    mend clear of the place, the board is accepted with A joined."""

    PAD = (15.0, 16.0)

    def setUp(self):
        self.board = tiny_board([("P1", 11, 15, "A"), ("P2", 19, 15, "A"), ("P3", self.PAD[0], self.PAD[1], "B"),
                                 ("P4", 11, 19, "WALL"), ("P5", 12.5, 19, "WALL")], "circle")
        self.folder = Path(self.board.path).parent
        self.addCleanup(shutil.rmtree, self.folder, True)
        self.router = Router(self.board, Rules(self.board, None, None))
        transaction = Transaction(self.router)                          # the copper of the blocks: A the straight way, and
        transaction.lay([                                               # a net far from the pad that nobody blames
            {"kind": "track", "net": "A", "layer": "F.Cu", "start": (11.0, 15.0), "end": (19.0, 15.0), "width": 0.2},
            {"kind": "track", "net": "WALL", "layer": "F.Cu", "start": (11.0, 19.0), "end": (12.5, 19.0), "width": 0.2}])
        self.brought = {item.uuid for item in transaction.commit()}
        self.judged = []
        self.logged = []
        self.verdict_files = reports(self.folder / "reports", new_pads=[("P3",) + self.PAD])
        self.run = SimpleNamespace(log=self.logged.append, deviation=lambda *args, **kwargs: None, options={},
                                   scratch=self.scratch, time_left=lambda: None, judge=self.judge)
        self.pristine = SimpleNamespace(dir=self.folder, name="tiny", pcb_path=self.board.path)

    def scratch(self, name: str) -> Path:
        folder = self.folder / "scratch" / name
        folder.mkdir(parents=True, exist_ok=True)
        return folder

    def judge(self, target, **_asked) -> dict:
        """The judge's stand-in: KiCad calls P3 starved while copper of A on its layer lies nearer to it than 1 mm."""
        board = Board.load(target)
        near = [item for item in list(board.tracks) + list(board.vias) if item.net == "A"
                and (type(item).__name__ == "Via" or item.layer == "F.Cu") and edge_distance(item, self.PAD) < 1.0]
        self.judged.append({"copper_of_a": sum(1 for item in list(board.tracks) + list(board.vias) if item.net == "A"),
                            "near": len(near)})
        if not near:
            return {"ok": True, "breaks": []}
        return dict(self.verdict_files, ok=False, breaks=[
            {"rule": "HR-OUT-03", "findings": 1, "detail": "1 violation type(s) with more DRC errors than in the input: "
             "starved_thermal 0 -> 1", "items": [], "nets": [], "uuids": [], "parts": []}])

    def settle(self) -> dict:
        self.router.laid = [item for item in list(self.board.tracks) + list(self.board.vias) if item.uuid in self.brought]
        state = {"in_force": SimpleNamespace(pro=None, dru=None), "in_pad": False, "opens_before": {"A": 0, "WALL": 0},
                 "clock": SimpleNamespace(left_for_mending=lambda: 100.0), "planes": None, "brought": set(self.brought),
                 "checkpoint": {"judgement": 0}}

        def fill(laid, target):
            Path(target).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(laid, target)

        with mock.patch("pcbx.route.run.kicad.refill_zones", side_effect=fill), \
                mock.patch("pcbx.route.run.kicad.copy_project_context"), \
                mock.patch.object(route_run.teardrops_module, "unflag", return_value=[]), \
                mock.patch.object(route_run.teardrops_module, "flag", return_value={"items": []}), \
                mock.patch("pcbx.route.run._named_by_kicad", return_value=set()):
            settled = route_run._settle(self.run, self.router, self.board, self.pristine, None, {}, {}, {}, "jlcpcb", (), state)
        return dict(settled, state=state)

    def test_without_the_switch_the_same_copper_is_laid_back_until_the_mends_are_used_up(self):
        with all_off():
            settled = self.settle()
        self.assertTrue(settled["verdict"]["ok"])
        self.assertEqual(len(settled["taken_off"]), route_run.MEND_ROUNDS + 1)       # the blocks' copper, then each mend's
        self.assertEqual(len(settled["mended"]), route_run.MEND_ROUNDS)
        self.assertEqual([entry["near"] > 0 for entry in self.judged], [True] * (route_run.MEND_ROUNDS + 1) + [False])
        self.assertEqual(self.judged[-1]["copper_of_a"], 0)              # accepted in the end - without the connection
        self.assertEqual(len(settled["router"].groups("A")), 2)
        self.assertNotIn("clear_of", settled["state"])
        self.assertFalse([entry for entry in settled["taken_off"] if "clear_of" in entry])

    def test_with_the_switch_one_take_off_and_one_mend_clear_of_the_place_end_it(self):
        with only("L-742"):
            settled = self.settle()
        self.assertTrue(settled["verdict"]["ok"])
        self.assertEqual(len(settled["taken_off"]), 1)
        self.assertEqual(settled["taken_off"][0]["clear_of"], ["A"])
        self.assertEqual(len(settled["mended"]), 1)
        self.assertEqual([entry["near"] > 0 for entry in self.judged], [True, False])     # two judgements instead of five
        self.assertGreater(self.judged[-1]["copper_of_a"], 0)            # accepted WITH the connection
        self.assertEqual(len(settled["router"].groups("A")), 1)
        self.assertEqual(settled["state"]["clear_of"], {"A": [self.PAD + ("F.Cu",)]})
        on_its_layer = [item for item in settled["router"].laid if item.net == "A"
                        and (type(item).__name__ == "Via" or item.layer == "F.Cu")]
        self.assertGreaterEqual(min(edge_distance(item, self.PAD) for item in on_its_layer), route_run.KICAD_REACH_MM - 1e-6)
        json.dumps(settled["taken_off"])                                 # what goes into run.json


if __name__ == "__main__":
    unittest.main()
