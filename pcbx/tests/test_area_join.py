"""
THE BOARD-LEVEL JOB BETWEEN PROVEN AREAS (pcbx.area.join, `pcbx area join`) - task A-104, F1-4: every proven area is a
giant IC whose pins are its exits; what is left of the board is routed by v1's WHOLE ROUTE STAGE UNDER A CLOSURE
(BUILDER-B's pcbx.route.closure, task B-307), and NOTHING INSIDE A GIANT IC CHANGES.

Without KiCad and without a router - a 10 x 10 mm board with five pads, three areas (left and right proven and locked,
low not proven) and the copper a flow laid for them:

  * WHICH AREAS ARE GIANT ICs: locked, sound and proven - an area without a proof, one with failing rows, one that is
    not sound (D-079), one whose board KiCad's DRC refused and one that waits for vias are none, and each says why;
  * THE CLOSURE the stage is handed: every giant IC's polygon - its holes too - closed on each of its layers, its
    reached pins the exits, each with the pin's rating (`current_a`, D-076);
  * WHOSE COPPER IS WHOSE: with the board as it came, everything the flow laid is copper of this run - what a giant
    IC holds and what no area holds is locked, what an area that is no giant IC holds goes on as WAYS OUT (B-309: the
    stage ends on it and sweeps what hangs on nothing); copper the board had as it came is the input's; without that
    board the giant ICs' copper is locked and nothing else is named; the parts a placement moved are named for the judge;
  * THE RESULT: joined - every pin met, nothing open, every giant IC as it was; open; refused (the stage published no
    board); CHANGED - a locked item gone, a track of the stage inside a giant IC - never a result; a way out the stage
    swept is no change; a net with pins on two giant ICs is routed between them; the document has no clock;
  * THE JOB hands the stage what it built, refuses a board without a giant IC, an area that changed after its proof,
    a stage that cannot use the board - and passes a bug of the stage on as one; behind its switches; THE HAIR by which
    an exit's stub reaches beyond its area's edge on the router's grid - copper of the flow that no area holds - goes
    before the stage with the copper of an area that is no giant IC and STAYS, locked, at a giant IC's exit, where the
    stage may take it off with the exit (with its stub where the exit is not met, alone where it is: D-099); WHAT
    HANGS BEHIND AN EXIT is asked of the stage's own walk where the tree has it (pcbx.route.ends.loose_pieces, B-326:
    KiCad's count - a nub of microns in a stub goes with it), of `loose_ends` where it has not; so are the loose ends
    of the ways out of an area that is no giant IC, before the stage (`hanging`, task A-106);
  * THE STAGE is a run of its own: its input is the board as it came, its working copy the board with the areas'
    copper; `lay` gets the copper of this run, the ways out among it, the moved parts and the closure.

With KiCad (not in the quick suites; it needs pcbx.route.closure in the tree): fixture place_loop with THREE areas,
each defined, placed and proven by the commands - then the job: the giant ICs are as they were, every net between
two of them is routed between their pins, and the stage's own judge decided about the board.
"""
import contextlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from pcbx import improve, kicad
from pcbx import nudge as nudge_module
from pcbx import run as run_module
from pcbx.area import SWITCH, Area, AreaError, AreaSet
from pcbx.area import join as join_module
from pcbx.area import lock
from pcbx.area import prove as prove_module
from pcbx.area.place import SWITCH as PLACE_SWITCH
from pcbx.board import Board
from pcbx.route import ends as ends_module
from pcbx.route import run as route_run
from pcbx.tests.test_route_core import tiny_board

try:
    from pcbx.route import closure as closure_module
    CLOSURE_SWITCHES = (closure_module.SWITCH, closure_module.confined.SWITCH)
except ImportError:                                   # a tree without B-307: what needs the closure is skipped
    closure_module, CLOSURE_SWITCHES = None, ()

ROOT = Path(__file__).resolve().parent.parent.parent
TMP = ROOT / "tmp"
FIXTURE = ROOT / "pcbx" / "tests" / "fixtures" / "c" / "place_loop.kicad_pcb"
QUICK = os.environ.get("PCBX_QUICK") == "1"
SWITCHES = (SWITCH, PLACE_SWITCH, prove_module.SWITCH, join_module.SWITCH, nudge_module.SWITCH) + CLOSURE_SWITCHES
PADS = [("P1", 12, 12, "A"), ("P2", 13, 13, "B"), ("P3", 17, 12, "A"), ("P4", 12, 17, "B"), ("P5", 17, 17, "B")]
LEFT = [(10.5, 10.5), (14.5, 10.5), (14.5, 14.5), (10.5, 14.5)]
RIGHT = [(15.5, 10.5), (19.5, 10.5), (19.5, 14.5), (15.5, 14.5)]
LOW = [(10.5, 15.5), (19.5, 15.5), (19.5, 19.5), (10.5, 19.5)]
NO_SECOND = "not asked: the stage ran under a closure"

_ENV_BEFORE = {}


def setUpModule():
    _ENV_BEFORE["try"] = os.environ.get(improve.ENV_TRY)
    tried = [name.strip() for name in (_ENV_BEFORE["try"] or "").split(",") if name.strip()]
    os.environ[improve.ENV_TRY] = ",".join(dict.fromkeys(tried + list(SWITCHES)))
    improve.reload()


def tearDownModule():
    if _ENV_BEFORE.get("try") is None:
        os.environ.pop(improve.ENV_TRY, None)
    else:
        os.environ[improve.ENV_TRY] = _ENV_BEFORE["try"]
    improve.reload()


def pin(net, x, y, amps=None, ok=True):
    """A pin as `pcbx area prove` writes one into the area's file."""
    return {"net": net, "layer": "F.Cu", "at": [x, y], "slot": 0, "width_mm": 0.2, "clearance_mm": 0.2, "need_mm": 0.6,
            "current_a": amps, "kind": "outgoing", "from": "", "to": "", "ok": ok}


def proven(board, area):
    """The proof of an area that is proven, sound and holds on `board` what it holds."""
    return {"state": "proven", "open": 0, "failing": [], "waits": [], "sound": True, "shut_in": [],
            "fingerprint": lock.fingerprint(board, area)}


class Scene(unittest.TestCase):
    """The board as it came (five pads, no copper), the board a flow left (the copper of three areas), the areas."""

    def setUp(self):
        user = tiny_board(PADS, "join")
        self.folder = Path(user.path).parent
        self.addCleanup(shutil.rmtree, self.folder, True)
        self.came = Path(user.path)
        self.came_bytes = self.came.read_bytes()
        flow = Board.load(self.came)
        flow.seed_uuids("the flow")
        self.a_left = flow.add_track("A", "F.Cu", (12.0, 12.0), (14.5, 12.0), 0.2).uuid       # P1 to the pin of left
        self.b_left = flow.add_track("B", "F.Cu", (13.0, 13.0), (13.0, 14.5), 0.2).uuid       # P2 to the pin of left
        self.a_right = flow.add_track("A", "F.Cu", (17.0, 12.0), (15.5, 12.0), 0.2).uuid      # P3 to the pin of right
        self.a_spur = flow.add_track("A", "F.Cu", (17.0, 12.0), (18.0, 13.0), 0.2).uuid
        self.a_via = flow.add_via("A", (18.0, 13.0), 0.6, 0.3).uuid
        self.b_low = flow.add_track("B", "F.Cu", (12.0, 17.0), (14.0, 17.0), 0.2).uuid        # low: laid, not proven
        self.proved = flow.save(self.folder / "proved" / "tiny.kicad_pcb", apply_moves=False)
        self.proved_bytes = self.proved.read_bytes()
        self.board = Board.load(self.proved)
        self.left = Area("left", LEFT, ["F.Cu"], ["P1", "P2"], pins=[pin("A", 14.5, 12.0, 0.5), pin("B", 13.0, 14.5)], locked=True)
        self.right = Area("right", RIGHT, ["F.Cu"], ["P3"], pins=[pin("A", 15.5, 12.0, 0.5)], locked=True)
        self.low = Area("low", LOW, ["F.Cu"], ["P4", "P5"],
                        proof={"state": "not_proven", "failing": [{"net": "B"}, {"net": "B"}], "waits": [], "sound": True})
        for area in (self.left, self.right):
            area.proof = proven(self.board, area)
        self.areas = [self.left, self.right, self.low]
        self.locked_uuids = sorted([self.a_left, self.b_left, self.a_right, self.a_spur, self.a_via])
        self.flow_uuids = sorted(self.locked_uuids + [self.b_low])                 # everything the flow laid

    def routed(self, drop=(), more=(), name="route"):
        """The board a stage published into a run folder of its own: the flow's board less `drop` (uuids), with the
        stage's own tracks `more` ((net, start, end)) -> the folder."""
        out = self.folder / name
        out.mkdir()
        final = Board.load(self.proved)
        final.seed_uuids("the stage")
        for item in [item for item in (*final.tracks, *final.vias) if item.uuid in set(drop)]:
            final.remove(item)
        for net, start, end in more:
            final.add_track(net, "F.Cu", start, end, 0.2)
        final.save(out / "tiny.kicad_pcb", apply_moves=False)
        return out

    def result(self, out, exit_code=0, open_nets=(), not_met=(), published=True, taken_off=None):
        """What the stage returns (pcbx.run.RunResult) for the exits of left and right; `not_met`: the nets whose
        pins it did not meet; `taken_off`: {(net, x of the exit): [uuids]} - the stubs it took off for them (D-099)."""
        rows = [{"net": net, "at": [x, y], "layer": "F.Cu", "width_mm": 0.2, "current_a": amps, "leaf": True,
                 "ok": net not in not_met, "said": "" if net not in not_met else "the copper that ends on this exit is "
                                                                                 "not joined to the rest of its net outside"}
                for net, x, y, amps in (("A", 14.5, 12.0, 0.5), ("B", 13.0, 14.5, None), ("A", 15.5, 12.0, 0.5))]
        for row in rows:
            named = (taken_off or {}).get((row["net"], row["at"][0]))
            if named is not None:
                row["taken_off"] = list(named)
        run = {"result": "tiny.kicad_pcb" if published else None, "exit_code": exit_code, "connections_total": 3,
               "connections_open": len(open_nets), "nets_open": sorted(open_nets), "seconds": 12.3, "times": {"gate": 3.0},
               "gate": {"ok": published, "breaks": [] if published else [{"rule": "HR-OUT-03", "detail": "clearance: 0 -> 1"}]},
               "closure": {"exits": rows, "inside": [], "through": [], "unserved": [], "blamed": [], "locked": 5, "open": [],
                           "second_router": NO_SECOND}}
        return SimpleNamespace(exit_code=exit_code, out=out, run=run)

    def joined(self, result, came=True, locked=None):
        found, why_not = join_module.giants(self.areas)
        _closure, exits = join_module.closure_of(found)
        whose = join_module.copper_of(self.board, self.areas, found, Board.load(self.came) if came else None)
        items = {item.uuid: join_module._fields(item) for item in (*self.board.tracks, *self.board.vias)}
        held = {uuid: items[uuid] for uuid in whose["laid"] if uuid not in whose["ways"]} if locked is None else locked
        return join_module.Joined(self.areas, found, why_not, {area.id: lock.facts(self.board, area) for area in found},
                                  exits, whose, held, result, join_module.AS_IT_CAME, [], [])

    # the stage's own copper on the scene: the two pins of A met, the pin of B joined to P4 and P5
    JOINING = [("A", (14.5, 12.0), (15.5, 12.0)), ("B", (13.0, 14.5), (12.0, 17.0)), ("B", (12.0, 17.0), (17.0, 17.0))]


class WhichAreasAreGiantICs(Scene):
    def test_locked_sound_and_proven(self):
        found, why_not = join_module.giants(self.areas)
        self.assertEqual([area.id for area in found], ["left", "right"])
        self.assertEqual(why_not, {"low": "it is not proven: 2 failing rows"})

    def test_every_other_area_says_why_it_is_none(self):
        bare = Area("bare", LOW, ["F.Cu"], ["P4"])
        self.assertEqual(join_module.giants([bare]), ([], {"bare": "it has no proof (`pcbx area prove`)"}))
        # D-079: an area that is proven for its own parts and is not SOUND - a guest's pad is shut in
        guest = Area("guest", LOW, ["F.Cu"], ["P4"], locked=True,
                     proof={"state": "proven", "failing": [], "waits": [], "sound": False,
                            "shut_in": [{"pad": "R9.1", "net": "/SENSE", "part": "R9"}]})
        found, why_not = join_module.giants([guest])
        self.assertEqual(found, [])
        self.assertEqual(why_not["guest"], "it is not sound as a giant IC (D-079): 1 guest pad shut in (R9.1)")
        # an area that waits for vias: locked (nothing its proof laid is open) - and no giant IC
        waits = Area("waits", LOW, ["F.Cu"], ["P4"], locked=True,
                     proof={"state": "waits_for_vias", "failing": [], "sound": True,
                            "waits": [{"net": "GND", "pads": ["C4.2", "U8.8"]}, {"net": "+3V3", "pads": ["C13.1"]}]})
        found, why_not = join_module.giants([waits])
        self.assertEqual(found, [])
        self.assertEqual(why_not["waits"], "it waits for vias: 3 pads of its plane and region nets have none yet, and "
                                           "nothing of the board is laid into a closed polygon")
        # KiCad's DRC refused the board its proof wrote: its copper would be locked - nothing of it could be cured
        refused = Area("refused", LOW, ["F.Cu"], ["P4"], locked=True,
                       proof={"state": "proven", "failing": [], "waits": [], "sound": True, "kicad_ok": False})
        self.assertEqual(join_module.giants([refused]), ([], {"refused": "KiCad's DRC names an error on the board its proof "
                                                                           "wrote that the input does not have (`pcbx area "
                                                                           "prove` refused it)"}))
        asked = Area("asked", LOW, ["F.Cu"], ["P4"], locked=True,
                     proof={"state": "proven", "failing": [], "waits": [], "sound": True, "kicad_ok": True})
        not_asked = Area("not_asked", LOW, ["F.Cu"], ["P5"], locked=True,
                         proof={"state": "proven", "failing": [], "waits": [], "sound": True, "kicad_ok": None})
        self.assertEqual(join_module.giants([asked, not_asked]), ([asked, not_asked], {}))
        # locked by an older file, the proof without a word of soundness: a giant IC
        old = Area("old", LOW, ["F.Cu"], ["P4"], locked=True, proof={"state": "proven", "failing": [], "waits": []})
        self.assertEqual(join_module.giants([old])[0], [old])
        # not locked and no failing row named: said all the same
        loose = Area("loose", LOW, ["F.Cu"], ["P4"], proof={"state": "proven", "failing": [], "waits": []})
        self.assertEqual(join_module.giants([loose])[1], {"loose": "it is not locked: its proof did not hold"})


class TheClosureTheStageIsHanded(Scene):
    def test_the_polygons_are_closed_on_their_layers_and_the_reached_pins_are_the_exits(self):
        closure, exits = join_module.closure_of([self.left, self.right])
        self.assertEqual(sorted(closure), ["closed", "exits"])                     # no keep-in: the board is the world
        self.assertEqual([entry["layer"] for entry in closure["closed"]], ["F.Cu", "F.Cu"])
        self.assertTrue(closure["closed"][0]["polygon"].equals(self.left.shape()))
        self.assertTrue(closure["closed"][1]["polygon"].equals(self.right.shape()))
        self.assertEqual(closure["exits"], [
            {"net": "A", "at": [14.5, 12.0], "layer": "F.Cu", "width_mm": 0.2, "current_a": 0.5},       # the pin's rating (D-076)
            {"net": "B", "at": [13.0, 14.5], "layer": "F.Cu", "width_mm": 0.2, "current_a": None},
            {"net": "A", "at": [15.5, 12.0], "layer": "F.Cu", "width_mm": 0.2, "current_a": 0.5}])
        self.assertEqual([(entry["area"], entry["net"]) for entry in exits], [("left", "A"), ("left", "B"), ("right", "A")])

    def test_an_area_on_two_layers_is_closed_on_both_and_keeps_its_holes(self):
        hole = [(11.5, 11.0), (12.5, 11.0), (12.5, 11.4), (11.5, 11.4)]
        both = Area("both", LEFT, ["F.Cu", "B.Cu"], ["P1"], holes=[hole], locked=True)
        closure, _exits = join_module.closure_of([both])
        self.assertEqual([entry["layer"] for entry in closure["closed"]], ["F.Cu", "B.Cu"])
        self.assertEqual(len(closure["closed"][0]["polygon"].interiors), 1)        # the board may be laid in the hole

    def test_a_pin_its_areas_own_copper_did_not_reach_is_no_exit_and_is_said(self):
        self.left.pins[1]["ok"] = False
        notes = []
        closure, exits = join_module.closure_of([self.left], notes)
        self.assertEqual([entry["net"] for entry in closure["exits"]], ["A"])
        self.assertEqual(len(exits), 1)
        self.assertEqual(len(notes), 1)
        self.assertIn("area left: the pin of B was not reached by the area's own copper", notes[0])


class WhoseCopperIsWhose(Scene):
    def test_with_the_board_as_it_came_the_flows_copper_is_this_runs(self):
        found, _why = join_module.giants(self.areas)
        whose = join_module.copper_of(self.board, self.areas, found, Board.load(self.came))
        self.assertEqual(whose["laid"], self.flow_uuids)                           # copper of this run, all of it
        self.assertEqual(whose["ways"], [self.b_low])                              # an area that is no giant IC: a way out
        self.assertEqual(whose["held"], {"left": [self.a_left, self.b_left], "right": [self.a_right, self.a_spur, self.a_via]})
        self.assertEqual(whose["of_the_input"], {})

    def test_what_no_area_holds_of_the_flows_copper_is_locked_too(self):
        flow = Board.load(self.proved)
        flow.seed_uuids("a mend")
        mend = flow.add_track("B", "F.Cu", (15.0, 15.0), (15.0, 15.3), 0.2).uuid   # between the areas: no area's
        again = flow.save(self.folder / "mended" / "tiny.kicad_pcb", apply_moves=False)
        found, _why = join_module.giants(self.areas)
        whose = join_module.copper_of(Board.load(again), self.areas, found, Board.load(self.came))
        self.assertEqual(whose["laid"], sorted(self.flow_uuids + [mend]))
        self.assertEqual(whose["ways"], [self.b_low])                              # the mend is locked: no way out

    def test_copper_the_board_had_as_it_came_is_the_inputs(self):
        # the board came with the track of A in the left area already: the area was proven round it
        early = Board.load(self.came)
        early.seed_uuids("the flow")
        first = early.add_track("A", "F.Cu", (12.0, 12.0), (14.5, 12.0), 0.2).uuid
        self.assertEqual(first, self.a_left)                                       # the same seed, the same first uuid
        came = early.save(self.folder / "came" / "tiny.kicad_pcb", apply_moves=False)
        found, _why = join_module.giants(self.areas)
        whose = join_module.copper_of(self.board, self.areas, found, Board.load(came))
        self.assertEqual(whose["laid"], sorted(set(self.flow_uuids) - {self.a_left}))
        self.assertEqual((whose["ways"], whose["of_the_input"]), ([self.b_low], {"left": 1}))
        self.assertEqual(whose["held"]["left"], [self.a_left, self.b_left])       # held all the same: it is compared

    def test_without_that_board_the_giant_ics_copper_is_locked_and_nothing_else_is_named(self):
        found, _why = join_module.giants(self.areas)
        whose = join_module.copper_of(self.board, self.areas, found)
        self.assertEqual((whose["laid"], whose["ways"], whose["of_the_input"]), (self.locked_uuids, [], {}))

    def test_the_parts_a_placement_moved_are_named_for_the_judge(self):
        placed = Board.load(self.came)
        self.assertEqual(join_module.moved_of(placed, Board.load(self.came)), [])
        placed.move_footprint("P4", 12.5, 17.0, 90.0, "F")
        placed.move_footprint("P1", 12.0, 12.0, 0.0, "F")                          # where it stood: not moved
        self.assertEqual(join_module.moved_of(placed, Board.load(self.came)), ["P4"])


class TheResult(Scene):
    def test_joined_every_pin_met_nothing_open_every_giant_ic_as_it_was(self):
        joined = self.joined(self.result(self.routed(more=self.JOINING)))
        self.assertEqual(joined.state, "joined")
        self.assertEqual(joined.unchanged, {"left": True, "right": True})
        self.assertEqual((joined.gone, joined.altered), ([], []))
        self.assertEqual(joined.between, [{"net": "A", "areas": ["left", "right"], "routed": True}])
        self.assertEqual(joined.board_path, self.folder / "route" / "tiny.kicad_pcb")
        data = joined.as_dict()
        self.assertEqual(data["state"], "joined")
        self.assertEqual([(entry["id"], entry["giant"], entry["why_not"], entry["pins"], entry["pins_reached"], entry["unchanged"])
                          for entry in data["areas"]],
                         [("left", True, None, 2, 2, True), ("right", True, None, 1, 1, True),
                          ("low", False, "it is not proven: 2 failing rows", 0, 0, None)])
        self.assertEqual(data["areas"][0]["holds"], {"parts": 2, "tracks": 2, "vias": 0})
        self.assertEqual(data["areas"][1]["holds"], {"parts": 1, "tracks": 2, "vias": 1})
        self.assertIsNone(data["areas"][2]["holds"])
        self.assertEqual(data["connections"], {"total": 3, "open": 0})
        self.assertEqual(data["copper"], {"locked": 5, "ways_out": 1, "taken_off": 0, "of_the_input": {}, "gone": [],
                                          "changed": []})
        self.assertEqual(data["exits"][0], {"area": "left", "net": "A", "pin": [14.5, 12.0], "layer": "F.Cu", "current_a": 0.5,
                                            "ok": True, "said": ""})
        self.assertEqual(data["closure"], {"inside": [], "through": [], "unserved": [], "blamed": [], "locked": 5, "open": [],
                                           "second_router": NO_SECOND})
        self.assertEqual(data["stage"], {"command": "route", "exit_code": 0, "result": "tiny.kicad_pcb",
                                         "against": "the board as it came", "moved_parts": [], "gate": {"ok": True, "breaks": []},
                                         "given_up": None})
        # ONE JSON document, and no clock in it: the seconds are the record's (`timing`)
        self.assertEqual(json.loads(json.dumps(data)), data)
        self.assertNotIn("seconds", json.dumps(data))
        self.assertEqual(joined.timing(), {"seconds": 12.3, "stages": {"gate": 3.0}})

    def test_open_a_connection_or_a_pin_is_left(self):
        out = self.routed(more=self.JOINING[:1])
        joined = self.joined(self.result(out, exit_code=1, open_nets=["B"], not_met=["B"]))
        self.assertEqual((joined.state, joined.open), ("open", 1))
        self.assertEqual(joined.between, [{"net": "A", "areas": ["left", "right"], "routed": True}])
        self.assertEqual([(entry["net"], entry["ok"]) for entry in joined.exits], [("A", True), ("B", False), ("A", True)])
        self.assertIn("not joined to the rest of its net outside", joined.as_dict()["exits"][1]["said"])
        self.assertEqual(joined.as_dict()["areas"][0]["pins_reached"], 1)
        # a net between two giant ICs that KiCad counts open is not routed, whatever its pins say
        joined = self.joined(self.result(self.routed(name="route2"), exit_code=1, open_nets=["A"]))
        self.assertEqual((joined.state, joined.between[0]["routed"]), ("open", False))

    def test_refused_the_stage_published_no_board(self):
        out = self.folder / "route"
        out.mkdir()
        joined = self.joined(self.result(out, exit_code=3, published=False))
        self.assertEqual((joined.state, joined.board_path, joined.board), ("refused", None, None))
        self.assertEqual(joined.unchanged, {"left": None, "right": None})          # nothing to compare: nothing was published
        data = joined.as_dict()
        self.assertEqual((data["stage"]["exit_code"], data["stage"]["result"]), (3, None))
        self.assertEqual(data["stage"]["gate"]["breaks"], [{"rule": "HR-OUT-03", "detail": "clearance: 0 -> 1"}])
        self.assertFalse(data["between_areas"][0]["routed"])

    def test_changed_a_locked_item_is_gone(self):
        joined = self.joined(self.result(self.routed(drop=[self.b_left], more=self.JOINING)))
        self.assertEqual(joined.state, "changed")                                  # never a result
        self.assertEqual((joined.gone, joined.altered), ([self.b_left], []))
        self.assertEqual(joined.unchanged, {"left": False, "right": True})
        self.assertEqual(joined.changes["left"], ["the track of B on F.Cu (13.0000, 13.0000) - (13.0000, 14.5000), 0.2 mm is gone"])
        self.assertEqual(joined.as_dict()["copper"]["gone"], [self.b_left])

    def test_a_way_out_the_stage_swept_is_no_change(self):
        # the copper of an area that is no giant IC is not locked: the stage may take it off or sweep what hangs
        joined = self.joined(self.result(self.routed(drop=[self.b_low], more=self.JOINING)))
        self.assertEqual((joined.state, joined.gone, joined.altered), ("joined", [], []))

    def test_changed_the_stage_laid_a_track_inside_a_giant_ic(self):
        inside = [("B", (13.0, 13.0), (11.5, 13.5))]
        joined = self.joined(self.result(self.routed(more=self.JOINING + inside)))
        self.assertEqual(joined.state, "changed")
        self.assertEqual(joined.changes["left"], ["the track of B on F.Cu (11.5000, 13.5000) - (13.0000, 13.0000), 0.2 mm is new"])
        self.assertEqual((joined.gone, joined.altered), ([], []))                  # no locked item was touched for it

    def test_changed_a_locked_item_is_another_track_than_it_was(self):
        items = {item.uuid: join_module._fields(item) for item in (*self.board.tracks, *self.board.vias)}
        held = {uuid: items[uuid] for uuid in self.locked_uuids}
        was = held[self.a_spur]
        held[self.a_spur] = was[:-1] + (was[-1] + 50000,)                          # it was 0.05 mm wider before the stage
        joined = self.joined(self.result(self.routed(more=self.JOINING)), locked=held)
        self.assertEqual((joined.state, joined.gone, joined.altered), ("changed", [], [self.a_spur]))

    def test_a_track_of_the_stage_that_ends_on_a_pin_is_no_item_of_the_area(self):
        # the board's track ends ON the pin, on the area's edge: it touches the polygon in one point
        joined = self.joined(self.result(self.routed(more=self.JOINING)))
        self.assertEqual(joined.after["left"], joined.before["left"])
        self.assertEqual(joined.after["right"], joined.before["right"])


class WhatEndsOnNothing(Scene):
    """pcbx.area.join.loose_ends on the scene's pads - P1 (12, 12) and P3 (17, 12) of A, P2 (13, 13), P4 (12, 17) and
    P5 (17, 17) of B, all on the front: what KiCad would call a dangling track or via, found by taking it off piece
    by piece."""

    def bare(self):
        board = Board.load(self.came)
        board.seed_uuids("loose ends")
        return board

    def test_a_stub_goes_back_to_the_pad_it_left_from_piece_by_piece(self):
        board = self.bare()
        first = board.add_track("B", "F.Cu", (12.0, 17.0), (14.0, 17.0), 0.2).uuid       # P4 - a corner
        second = board.add_track("B", "F.Cu", (14.0, 17.0), (14.0, 18.5), 0.2).uuid      # the corner - the air
        self.assertEqual(join_module.loose_ends(board, [first, second]), [second, first])
        self.assertEqual(join_module.loose_ends(board, [second, first]), [second, first])   # the same board, the same order
        # copper that is not asked about is never named - and what it holds does not hang
        self.assertEqual(join_module.loose_ends(board, [first]), [])
        self.assertEqual(join_module.loose_ends(board, []), [])
        self.assertEqual(len(board.tracks), 2)                                           # the board is not changed

    def test_what_joins_two_pads_stays_and_a_branch_off_it_goes(self):
        board = self.bare()
        left = board.add_track("B", "F.Cu", (12.0, 17.0), (14.5, 17.0), 0.2).uuid        # P4 - the junction
        right = board.add_track("B", "F.Cu", (14.5, 17.0), (17.0, 17.0), 0.2).uuid       # the junction - P5
        branch = board.add_track("B", "F.Cu", (14.5, 17.0), (14.5, 15.6), 0.2).uuid      # the junction - an exit nobody took
        self.assertEqual(join_module.loose_ends(board, [left, right, branch]), [branch])
        # a track that ends ON another track's middle is held there (KiCad: the end is asked within half its width)
        tee = board.add_track("B", "F.Cu", (13.0, 13.0), (13.0, 17.0), 0.2).uuid         # P2 - the middle of `left`
        self.assertEqual(join_module.loose_ends(board, [left, right, tee]), [])
        # a track of ANOTHER net at its end holds nothing
        other = board.add_track("A", "F.Cu", (14.5, 15.6), (17.0, 12.0), 0.2).uuid       # P3 - where the branch ends
        self.assertEqual(join_module.loose_ends(board, [branch]), [branch])
        self.assertEqual(join_module.loose_ends(board, [other]), [other])

    def test_a_via_goes_with_its_stub_and_stays_between_two_tracks(self):
        board = self.bare()
        stub = board.add_track("B", "F.Cu", (12.0, 17.0), (13.5, 18.0), 0.2).uuid        # P4 - its via, which joins nothing else
        via = board.add_via("B", (13.5, 18.0), 0.6, 0.3).uuid
        self.assertEqual(join_module.loose_ends(board, [stub, via]), [via, stub])
        self.assertEqual(join_module.loose_ends(board, [stub]), [])                      # held by the via while it is there
        # P4 - front - via - back - via - front - P5: every piece is held at both ends
        board = self.bare()
        chain = [board.add_track("B", "F.Cu", (12.0, 17.0), (13.5, 18.0), 0.2).uuid,
                 board.add_via("B", (13.5, 18.0), 0.6, 0.3).uuid,
                 board.add_track("B", "B.Cu", (13.5, 18.0), (15.5, 18.0), 0.2).uuid,
                 board.add_via("B", (15.5, 18.0), 0.6, 0.3).uuid,
                 board.add_track("B", "F.Cu", (15.5, 18.0), (17.0, 17.0), 0.2).uuid]
        self.assertEqual(join_module.loose_ends(board, chain), [])
        self.assertEqual(join_module.loose_ends(board, chain[:4]), [])                   # the last piece holds the rest
        # ... and with the last piece gone the whole way back to P4 hangs
        board.remove(next(item for item in board.tracks if item.uuid == chain[4]))
        self.assertEqual(sorted(join_module.loose_ends(board, chain[:4])), sorted(chain[:4]))


@unittest.skipIf(closure_module is None, "pcbx.route.closure (task B-307) is not in this tree")
class TheJob(Scene):
    def job(self, result, came=True, **more):
        self.lines = []
        with mock.patch.object(join_module, "_stage", return_value=result) as stage:
            joined = join_module.join(self.proved, self.areas, out=self.folder / "route", came=self.came if came else None,
                                      log=self.lines.append, **more)
        return joined, stage

    def test_the_stage_is_handed_the_closure_the_copper_of_this_run_and_the_ways_out(self):
        # the area that is not proven holds ONE track that joins its two pads: nothing of it ends on nothing
        whole = self.low_joined()
        joined, stage = self.job(self.result(self.routed(more=self.JOINING)), time_limit_s=90.0)
        self.assertEqual(stage.call_count, 1)
        board_path, came, closure, whose, out, limit, moved = stage.call_args[0]       # seven: the board goes on as it is
        self.assertEqual((board_path, came, out, limit, moved), (self.proved, self.came, self.folder / "route", 90.0, []))
        self.assertEqual([entry["layer"] for entry in closure["closed"]], ["F.Cu", "F.Cu"])
        self.assertEqual([(entry["net"], entry["at"]) for entry in closure["exits"]],
                         [("A", [14.5, 12.0]), ("B", [13.0, 14.5]), ("A", [15.5, 12.0])])
        self.assertEqual((whose["laid"], whose["ways"]), (sorted(self.locked_uuids + [whole]), [whole]))
        self.assertNotIn("taken", whose)
        self.assertEqual(joined.state, "joined")
        self.assertEqual(joined.against, "the board as it came")
        self.assertEqual(len(joined.notes), 1)
        self.assertEqual(joined.notes[0], "area low is no giant IC - it is not proven: 2 failing rows: it is open ground for "
                                          "the board-level job, and the copper the flow laid there (1 track and vias) is not "
                                          "locked: the stage goes on from it, and what of it hangs on nothing at the end is "
                                          "swept")
        self.assertIn("join: 2 giant ICs (left, right) - 2 closed polygons, 3 pins, 5 tracks and vias locked, 1 more go on as "
                      "ways out", self.lines[0])
        self.assertEqual((joined.as_dict()["copper"]["locked"], joined.as_dict()["copper"]["ways_out"],
                          joined.as_dict()["copper"]["taken_off"]), (5, 1, 0))
        self.assertIn("join: joined - the stage's exit code 0, 0 of 3 connections open, 3 of 3 pins met", self.lines[-1])
        self.assertEqual(self.came.read_bytes(), self.came_bytes)                  # nothing of the input is written

    def low_joined(self) -> str:
        """The scene once more, the track of the area `low` laid from pad to pad (P4 - P5) -> its uuid."""
        flow = Board.load(self.proved)
        flow.seed_uuids("the flow, on")
        flow.remove(next(item for item in flow.tracks if item.uuid == self.b_low))
        whole = flow.add_track("B", "F.Cu", (12.0, 17.0), (17.0, 17.0), 0.2).uuid
        self.proved = flow.save(self.folder / "proved_whole" / "tiny.kicad_pcb", apply_moves=False)
        self.proved_bytes = self.proved.read_bytes()
        self.board = Board.load(self.proved)
        for area in (self.left, self.right):
            area.proof = proven(self.board, area)
        return whole

    def test_an_area_that_is_no_giant_ic_hands_on_no_copper_that_ends_on_nothing(self):
        # public_rp2040_minimal, 2026-12-09: the 41 exits of an area that was not proven went on as ways out, and the
        # stage's judge spent its row on KiCad's track_dangling. Here: the track of `low` leaves P4 and ends in the air
        joined, stage = self.job(self.result(self.routed(drop=[self.b_low], more=self.JOINING)))
        board_path, came, _closure, whose, _out, _limit, _moved, working = stage.call_args[0]    # eight: a board of the job's own
        self.assertEqual((board_path, came), (self.proved, self.came))
        self.assertEqual(sorted(item.uuid for item in (*working.tracks, *working.vias)), self.locked_uuids)
        self.assertEqual((whose["laid"], whose["ways"], whose["taken"]), (self.locked_uuids, [], [self.b_low]))
        self.assertEqual(joined.state, "joined")
        self.assertEqual(joined.as_dict()["copper"], {"locked": 5, "ways_out": 0, "taken_off": 1, "of_the_input": {},
                                                      "gone": [], "changed": []})
        self.assertEqual(joined.notes[0], "area low is no giant IC - it is not proven: 2 failing rows: it is open ground for "
                                          "the board-level job; 1 more were taken off before the stage - its exits and what "
                                          "hung on them: copper that ends on nothing is handed to no stage")
        self.assertNotIn("go on as ways out", self.lines[0])
        self.assertEqual(self.proved.read_bytes(), self.proved_bytes)              # the flow's board: read, never written

    def low_with_a_nub(self):
        """The scene once more, the track of `low` (not proven) laid from P4 up to its area's upper edge in THREE
        pieces, as a router lays a stub where its path turns by a hair: the run, a NUB of 3.5 um in the run's end cap,
        the last piece - it ends on the edge at (12, 15.5), in the air. -> (the run, the nub, the last piece)"""
        flow = Board.load(self.proved)
        flow.seed_uuids("the flow, a nub in low")
        flow.remove(next(item for item in flow.tracks if item.uuid == self.b_low))
        run = flow.add_track("B", "F.Cu", (12.0, 17.0), (12.0, 16.0), 0.2).uuid
        nub = flow.add_track("B", "F.Cu", (12.0, 16.0), (12.0025, 15.9975), 0.2).uuid
        last = flow.add_track("B", "F.Cu", (12.0025, 15.9975), (12.0, 15.5), 0.2).uuid
        self.proved = flow.save(self.folder / "proved_low_nub" / "tiny.kicad_pcb", apply_moves=False)
        self.proved_bytes = self.proved.read_bytes()
        self.board = Board.load(self.proved)
        for area in (self.left, self.right):
            area.proof = proven(self.board, area)
        return run, nub, last

    def test_the_loose_ends_of_the_ways_out_are_asked_of_the_stages_own_walk_where_the_tree_has_it(self):
        # A-106, public_rp2040_minimal.place through the areas, 2026-12-10: the exit stubs of the controller's area, not
        # proven, had nubs; `loose_ends` took the last piece of each and stopped - 23 dangling tracks went to the stage,
        # its judge refused every board, the job fell back. The stage's own walk reads KiCad's count: the stub goes whole
        run, nub, last = self.low_with_a_nub()
        asked = []

        def walk(board, among, connectivity=None):
            asked.append((sorted(among), sorted(item.uuid for item in (*board.tracks, *board.vias))))
            return [last, nub, run]                                                   # (as pcbx.route.ends.loose_ends answers here)

        with mock.patch.object(ends_module, "loose_ends", walk, create=True):
            joined, stage = self.job(self.result(self.routed(drop=[run, nub, last], more=self.JOINING)))
        _board, _came, _closure, whose, _out, _limit, _moved, working = stage.call_args[0]
        self.assertEqual(asked, [(sorted([run, nub, last]), sorted(self.locked_uuids + [run, nub, last]))])
        self.assertEqual((whose["ways"], whose["taken"]), ([], sorted([run, nub, last])))
        self.assertEqual(sorted(item.uuid for item in (*working.tracks, *working.vias)), self.locked_uuids)
        self.assertEqual((joined.state, joined.as_dict()["copper"]["taken_off"]), ("joined", 3))
        # in a tree before B-326 it is `loose_ends`, which asks what STANDS at an end: the nub holds the run
        with mock.patch.object(ends_module, "loose_ends", None, create=True):
            joined, stage = self.job(self.result(self.routed(drop=[last], more=self.JOINING, name="route2")))
        _board, _came, _closure, whose, _out, _limit, _moved, working = stage.call_args[0]
        self.assertEqual((whose["ways"], whose["taken"]), (sorted([run, nub]), [last]))

    def test_an_area_whose_own_board_kicad_refused_hands_on_nothing(self):
        whole = self.low_joined()                                                  # sound copper, pad to pad - and refused
        self.low.proof = dict(self.low.proof, kicad_ok=False)
        joined, stage = self.job(self.result(self.routed(drop=[whole], more=self.JOINING)))
        _board, _came, _closure, whose, _out, _limit, _moved, working = stage.call_args[0]
        self.assertEqual(sorted(item.uuid for item in (*working.tracks, *working.vias)), self.locked_uuids)
        self.assertEqual((whose["ways"], whose["taken"]), ([], [whole]))
        self.assertIn("1 more were taken off before the stage - KiCad refused the area's own board, nothing of its proof "
                      "goes on", joined.notes[0])

    def with_hairs(self):
        """The scene once more, as a router lays it where an area's edge is no line of its grid: a stub runs THROUGH
        the edge to the next grid point, and a HAIR comes back to the exit's own point - its middle line touches the
        polygon in one point, so no area holds it. Here: the track of `low` (not proven) from P4 up through its upper
        edge (y = 15.5) to 15.45, its hair back to the edge; and the stub of B on `left` (a giant IC) from P2 through
        its lower edge (y = 14.5) to 14.55, its hair back to the pin at (13, 14.5).
        -> (the track of low, its hair, the stub of B on left, its hair)"""
        flow = Board.load(self.proved)
        flow.seed_uuids("the flow, with hairs")
        for gone in (self.b_low, self.b_left):
            flow.remove(next(item for item in flow.tracks if item.uuid == gone))
        up = flow.add_track("B", "F.Cu", (12.0, 17.0), (12.0, 15.45), 0.2).uuid
        hair = flow.add_track("B", "F.Cu", (12.0, 15.45), (12.0, 15.5), 0.2).uuid
        b_long = flow.add_track("B", "F.Cu", (13.0, 13.0), (13.0, 14.55), 0.2).uuid
        at_left = flow.add_track("B", "F.Cu", (13.0, 14.55), (13.0, 14.5), 0.2).uuid
        self.proved = flow.save(self.folder / "proved_hairs" / "tiny.kicad_pcb", apply_moves=False)
        self.proved_bytes = self.proved.read_bytes()
        self.board = Board.load(self.proved)
        for area in (self.left, self.right):
            area.proof = proven(self.board, area)
        self.stand = sorted([self.a_left, b_long, self.a_right, self.a_spur, self.a_via, at_left])     # locked: the giants' and the hair
        return up, hair, b_long, at_left

    HAIRS_SAID = ("1 hair at the exits of the giant ICs - the last piece of a stub that runs on to the router's grid point "
                  "beyond the edge and comes back to the exit's own point; no area holds it - stays, locked: the stage meets "
                  "the exit on it, and may take it off with the exit (`areas[].exits_taken_off`)")

    def test_a_hair_goes_with_the_copper_of_an_area_that_is_no_giant_ic_and_stays_at_a_giant_ics_exit(self):
        # public_rp2040_minimal, 2026-12-09: 0.02 mm of +3V3 beyond the edge of an area whose copper was taken off stayed
        # on the board, LOCKED, and stood by itself - one more open connection of its net and a dangling track
        up, hair, b_long, at_left = self.with_hairs()
        found, _why = join_module.giants(self.areas)
        held = join_module.copper_of(self.board, self.areas, found, Board.load(self.came))
        self.assertEqual((held["ways"], held["held"]["left"]), ([up], [self.a_left, b_long]))    # no area holds a hair
        joined, stage = self.job(self.result(self.routed(drop=[up, hair], more=self.JOINING)))
        _board, _came, _closure, whose, _out, _limit, _moved, working = stage.call_args[0]
        self.assertEqual(sorted(item.uuid for item in (*working.tracks, *working.vias)), self.stand)
        self.assertEqual((whose["laid"], whose["ways"], whose["taken"]), (self.stand, [], sorted([up, hair])))
        self.assertEqual(joined.state, "joined")
        self.assertEqual(joined.as_dict()["copper"], {"locked": 6, "ways_out": 0, "taken_off": 2, "of_the_input": {},
                                                      "gone": [], "changed": []})
        self.assertEqual(joined.notes, [
            "area low is no giant IC - it is not proven: 2 failing rows: it is open ground for the board-level job; 1 more "
            "were taken off before the stage - its exits and what hung on them: copper that ends on nothing is handed to no "
            "stage",
            "1 track and vias of the flow's copper that no area holds hung on the copper of an area that is no giant IC alone "
            "- the hair by which an exit's stub reaches beyond its area's edge on the router's grid - and was taken off "
            "before the stage with it",
            self.HAIRS_SAID])
        self.assertEqual(self.proved.read_bytes(), self.proved_bytes)

    def test_the_stub_of_an_exit_nobody_met_may_go_with_its_hair(self):
        # D-099 at an exit with a hair: the stage's walk takes the hair first and the run behind it, and names both
        up, hair, b_long, at_left = self.with_hairs()
        out = self.routed(drop=[b_long, at_left, up, hair], more=self.JOINING[:1])
        joined, _stage = self.job(self.result(out, exit_code=1, open_nets=["B"], not_met=["B"],
                                              taken_off={("B", 13.0): [at_left, b_long]}))
        self.assertEqual((joined.state, joined.gone, joined.unchanged), ("open", [], {"left": True, "right": True}))
        self.assertEqual(joined.as_dict()["areas"][0]["exits_taken_off"], sorted([at_left, b_long]))

    def test_a_hair_may_go_alone_beside_an_exit_that_is_met(self):
        # BUILDER-B, 2026-12-10: where the board's copper ends on the stub's grid point and not on the exit's own point,
        # KiCad names the hair alone - it goes alone, and the exit's row is `ok: true` with `taken_off: [the hair]`
        up, hair, b_long, at_left = self.with_hairs()
        out = self.routed(drop=[at_left, up, hair], more=self.JOINING)
        joined, _stage = self.job(self.result(out, taken_off={("B", 13.0): [at_left]}))
        self.assertEqual((joined.state, joined.gone, joined.unchanged), ("joined", [], {"left": True, "right": True}))
        self.assertEqual(joined.as_dict()["areas"][0]["exits_taken_off"], [at_left])
        # ... but the STUB of an exit the stage says it met may not go with it
        out = self.routed(drop=[at_left, b_long, up, hair], more=self.JOINING, name="route2")
        joined, _stage = self.job(self.result(out, taken_off={("B", 13.0): [at_left, b_long]}))
        self.assertEqual((joined.state, joined.gone), ("changed", [b_long]))
        self.assertEqual(joined.as_dict()["areas"][0]["exits_taken_off"], [at_left])

    def test_an_exit_nobody_met_is_no_pin_of_the_result_and_its_stub_may_go(self):
        # D-099: the stage did not meet the pin of B on `left`; at its last settle it took the stub off - P2 to the
        # area's edge - and names it. That removal, and nothing else, is no change of the giant IC
        out = self.routed(drop=[self.b_left, self.b_low], more=self.JOINING[:1])
        named = {("B", 13.0): [self.b_left]}
        joined, _stage = self.job(self.result(out, exit_code=1, open_nets=["B"], not_met=["B"], taken_off=named))
        self.assertEqual((joined.state, joined.gone, joined.altered), ("open", [], []))
        self.assertEqual(joined.unchanged, {"left": True, "right": True})
        data = joined.as_dict()
        self.assertEqual([entry["exits_taken_off"] for entry in data["areas"]], [[self.b_left], [], []])
        self.assertEqual([(entry["net"], entry["ok"]) for entry in data["exits"]], [("A", True), ("B", False), ("A", True)])
        self.assertEqual((data["areas"][0]["pins"], data["areas"][0]["pins_reached"]), (2, 1))
        self.assertEqual(json.loads(json.dumps(data)), data)

    def test_nothing_but_the_stub_of_an_exit_that_was_not_met_may_go(self):
        named = {("B", 13.0): [self.b_left]}
        # the same answer, and a second locked track is gone that the stage does not name: CHANGED
        out = self.routed(drop=[self.b_left, self.b_low, self.a_spur], more=self.JOINING[:1])
        joined, _stage = self.job(self.result(out, exit_code=1, open_nets=["B"], not_met=["B"], taken_off=named))
        self.assertEqual((joined.state, joined.gone), ("changed", [self.a_spur]))
        self.assertEqual(joined.unchanged, {"left": True, "right": False})
        # a stub named for an exit the stage says it MET is not allowed to go
        out = self.routed(drop=[self.b_left, self.b_low], more=self.JOINING, name="route2")
        joined, _stage = self.job(self.result(out, taken_off=named))
        self.assertEqual((joined.state, joined.gone), ("changed", [self.b_left]))
        self.assertEqual(joined.as_dict()["areas"][0]["exits_taken_off"], [])
        # copper that did not hang on the area's own exits - here a track of the OTHER giant IC - is not allowed either
        out = self.routed(drop=[self.b_low, self.a_right], more=self.JOINING[1:], name="route3")
        other = {("B", 13.0): [self.a_right]}
        joined, _stage = self.job(self.result(out, exit_code=1, open_nets=["B"], not_met=["B"], taken_off=other))
        self.assertEqual((joined.state, joined.gone), ("changed", [self.a_right]))
        # a stub the stage NAMES as taken off and that is still on the board: the answer and the board differ - changed
        out = self.routed(drop=[self.b_low], more=self.JOINING[:1], name="route4")
        joined, _stage = self.job(self.result(out, exit_code=1, open_nets=["B"], not_met=["B"], taken_off=named))
        self.assertEqual((joined.state, joined.gone, joined.unchanged["left"]), ("changed", [], False))

    def with_a_nub(self):
        """The scene once more, the stub of B on `left` as a router lays it where its path turns by a hair - THREE
        pieces: the run from P2, a NUB of 3.5 um that lies in the end cap of the run, and the last piece, which ends on
        the pin at (13, 14.5). -> (the run, the nub, the last piece)"""
        flow = Board.load(self.proved)
        flow.seed_uuids("the flow, with a nub")
        flow.remove(next(item for item in flow.tracks if item.uuid == self.b_left))
        run = flow.add_track("B", "F.Cu", (13.0, 13.0), (13.0, 14.0), 0.2).uuid
        nub = flow.add_track("B", "F.Cu", (13.0, 14.0), (13.0025, 14.0025), 0.2).uuid
        last = flow.add_track("B", "F.Cu", (13.0025, 14.0025), (13.0, 14.5), 0.2).uuid
        self.proved = flow.save(self.folder / "proved_nub" / "tiny.kicad_pcb", apply_moves=False)
        self.proved_bytes = self.proved.read_bytes()
        self.board = Board.load(self.proved)
        for area in (self.left, self.right):
            area.proof = proven(self.board, area)
        return run, nub, last

    def walks(self, pieces):
        """The stage's two walks as a test sets them: `pcbx.route.ends.loose_pieces` - what the D-099 compare asks,
        begun at the exits - is `pieces` (None: a tree before B-326), and `pcbx.route.ends.loose_ends` - what the ways
        out's loose ends are asked of before the stage (`hanging`, task A-106; in the tree with B-326 it is `loose_pieces`
        without points) - is absent, so that the scene's own loose end is pcbx.area.join.loose_ends' in every tree."""
        both = contextlib.ExitStack()
        both.enter_context(mock.patch.object(ends_module, "loose_pieces", pieces, create=True))
        both.enter_context(mock.patch.object(ends_module, "loose_ends", None, create=True))
        return both

    def not_met_with_a_nub(self, run, nub, last, name="route"):
        """What a stage with B-326 answers on that scene: the pin of B not met, its stub taken off whole and named."""
        out = self.routed(drop=[run, nub, last, self.b_low], more=self.JOINING[:1], name=name)
        return self.result(out, exit_code=1, open_nets=["B"], not_met=["B"], taken_off={("B", 13.0): [last, nub, run]})

    def test_without_the_stages_own_walk_a_nub_in_a_stub_ends_the_walk_and_the_rest_may_not_go(self):
        # public_rp2040_minimal.route with B-326's bytes, 2026-12-10: the stage took the three pieces of J2_conn's stub of
        # /QSPI_SS off and named them. `loose_ends` asks what STANDS at an end: the nub lies in the end cap of the run,
        # the two hold each other, the last piece alone is the area's stub - and the compare said CHANGED, two gone
        run, nub, last = self.with_a_nub()
        self.assertEqual(join_module.loose_ends(self.board, [run, nub, last]), [last])
        with self.walks(None):                                                     # a tree before B-326
            joined, _stage = self.job(self.not_met_with_a_nub(run, nub, last))
        self.assertEqual((joined.state, joined.gone, joined.unchanged), ("changed", sorted([nub, run]), {"left": False, "right": True}))
        self.assertEqual(joined.as_dict()["areas"][0]["exits_taken_off"], [last])

    def test_with_the_stages_own_walk_what_hangs_behind_an_exit_is_its_stub_nub_and_all(self):
        run, nub, last = self.with_a_nub()
        asked, reaches = [], []

        def walk(board, among, connectivity=None, at=None):
            # pcbx.route.ends.loose_pieces as it answers here: begun at the pin of B, one piece a round, by KiCad's count
            asked.append((sorted(among), connectivity, [(point["net"], point["layer"], tuple(point["at"])) for point in at],
                          sorted(item.uuid for item in (*board.tracks, *board.vias))))
            reaches.append(sorted({point["reach"] for point in at}))
            number = next(index for index, point in enumerate(at) if point["net"] == "B")
            return [{"uuid": last, "round": 1, "at": [(13.0, 14.5)], "after": [], "points": [number]},
                    {"uuid": nub, "round": 2, "at": [(13.0025, 14.0025)], "after": [last], "points": [number]},
                    {"uuid": run, "round": 3, "at": [(13.0, 14.0)], "after": [nub, last], "points": [number]}]

        with self.walks(walk):
            joined, _stage = self.job(self.not_met_with_a_nub(run, nub, last))
        self.assertEqual((joined.state, joined.gone, joined.altered), ("open", [], []))
        self.assertEqual(joined.unchanged, {"left": True, "right": True})
        self.assertEqual([entry["exits_taken_off"] for entry in joined.as_dict()["areas"]], [sorted([last, nub, run]), [], []])
        # the walk is asked once, on the board as the stage is handed it (what the job took off before is off): all
        # the giant ICs hold, at their three pins
        giants_hold = sorted([self.a_left, run, nub, last, self.a_right, self.a_spur, self.a_via])
        self.assertEqual(asked, [(giants_hold, None,
                                  [("A", "F.Cu", (14.5, 12.0)), ("B", "F.Cu", (13.0, 14.5)), ("A", "F.Cu", (15.5, 12.0))],
                                  giants_hold)])
        # ... and a piece the walk does not name behind the exit is not the exit's: named by the stage, it is gone
        with self.walks(lambda *_args, **_more: []):
            joined, _stage = self.job(self.not_met_with_a_nub(run, nub, last, name="route2"))
        self.assertEqual((joined.state, joined.gone), ("changed", sorted([last, nub, run])))
        # HOW FAR BEYOND AN EXIT'S POINT A STUB MAY END: the step of the grid the stage ran on (run.json `grid_step_mm`) -
        # the stage asks its own walk with it; where the run names no such number, the step the board gets by itself
        for number, said in enumerate((0.1, None, "coarse", True, -0.1), start=3):
            answer = self.not_met_with_a_nub(run, nub, last, name=f"route{number}")
            answer.run["grid_step_mm"] = said
            with self.walks(walk):
                self.job(answer)
        self.assertEqual(reaches, [[0.05], [0.1], [0.05], [0.05], [0.05], [0.05]])

    @unittest.skipUnless(callable(getattr(ends_module, "loose_pieces", None)),
                         "the stage's own walk (pcbx.route.ends.loose_pieces, task B-326) is not in this tree")
    def test_the_stages_own_walk_itself_takes_the_nub_and_the_run_behind_it(self):
        run, nub, last = self.with_a_nub()
        found, _why = join_module.giants(self.areas)
        _closure, exits = join_module.closure_of(found)
        whose = join_module.copper_of(self.board, self.areas, found, Board.load(self.came))
        stubs = join_module.exit_stubs(self.proved, found, whose, exits)
        self.assertEqual({name: sorted(uuids) for name, uuids in stubs.items()},
                         {"left": sorted([self.a_left, run, nub, last]), "right": [self.a_right]})
        joined, _stage = self.job(self.not_met_with_a_nub(run, nub, last))
        self.assertEqual((joined.state, joined.gone, joined.unchanged), ("open", [], {"left": True, "right": True}))

    def test_where_the_judge_refuses_the_board_v1s_own_stage_runs_and_the_areas_are_given_up(self):
        out = self.folder / "route"
        out.mkdir()
        (out / "run.json").write_text('{"files": ["REFUSED.md"]}', encoding="utf-8")
        (out / "REFUSED.md").write_text("HR-OUT-03", encoding="utf-8")
        (out / "refused").mkdir()
        (out / "refused" / "tiny.kicad_pcb").write_bytes(self.proved_bytes)
        refused = self.result(out, exit_code=3, published=False)
        calls = []

        def stage(board_path, came, closure, whose, folder, limit, moved=(), working=None):
            calls.append((closure, dict(whose), working))
            if closure is not None:
                return refused
            alone = Board.load(self.came)                                          # v1's own board: the input, routed
            alone.seed_uuids("v1")
            alone.add_track("A", "F.Cu", (12.0, 12.0), (17.0, 12.0), 0.2)
            alone.save(folder / "tiny.kicad_pcb", apply_moves=False)
            run = {"result": "tiny.kicad_pcb", "exit_code": 1, "connections_total": 3, "connections_open": 2,
                   "nets_open": ["B"], "seconds": 5.0, "times": {}, "gate": {"ok": True, "breaks": []}}
            return SimpleNamespace(exit_code=1, out=folder, run=run)

        self.lines = []
        with mock.patch.object(join_module, "_stage", side_effect=stage):
            joined = join_module.join(self.proved, self.areas, out=out, came=self.came, log=self.lines.append)
        self.assertEqual(len(calls), 2)
        closure, whose, working = calls[1]                                         # v1's own stage: no closure, nothing declared
        self.assertEqual((closure, whose), (None, {"laid": [], "ways": []}))
        self.assertEqual([*working.tracks, *working.vias], [])                     # the board as the flow placed it, bare
        self.assertEqual(joined.state, "open")                                     # never `joined`: no area is on the board
        data = joined.as_dict()
        self.assertEqual([(entry["id"], entry["giant"], entry["pins"], entry["unchanged"]) for entry in data["areas"]],
                         [("left", False, 0, None), ("right", False, 0, None), ("low", False, 0, None)])
        self.assertEqual(data["areas"][0]["why_not"], "given up - it was a giant IC, and the stage's judge refused the board "
                                                      "under the closure")
        self.assertEqual(data["areas"][2]["why_not"], "it is not proven: 2 failing rows")
        self.assertEqual((data["exits"], data["between_areas"]), ([], []))
        self.assertEqual(data["connections"], {"total": 3, "open": 2})
        self.assertEqual(data["stage"]["given_up"], {"exit_code": 3, "gate": refused.run["gate"], "kept_in": "under_the_closure",
                                                     "copper": {"locked": 5, "ways_out": 0, "taken_off": 1}})
        self.assertEqual((data["stage"]["exit_code"], data["stage"]["result"]), (1, "tiny.kicad_pcb"))
        self.assertEqual(joined.board_path, out / "tiny.kicad_pcb")
        # the areas that were given up are not locked any more: their proofs do not hold on v1's own board
        self.assertEqual([area.locked for area in self.areas], [False, False, False])
        self.assertEqual(join_module.giants(self.areas)[1]["left"], "it is not locked: its proof did not hold")
        # what the refused run wrote is kept, and the folder is still a run's own for pcbx.run.Run
        self.assertEqual(sorted(path.name for path in (out / "under_the_closure").iterdir()), ["REFUSED.md", "refused", "run.json"])
        self.assertTrue((out / "run.json").is_file())
        self.assertIn("the stage's judge refused the board under the closure (HR-OUT-03: clearance: 0 -> 1): the areas' "
                      "copper is given up and v1's own route stage runs on the board without it", joined.notes[-1][0].lower()
                      + joined.notes[-1][1:])
        self.assertEqual(json.loads(json.dumps(data)), data)
        self.assertEqual(self.came.read_bytes(), self.came_bytes)

    def test_without_the_fall_back_a_refused_board_ends_the_job_refused(self):
        out = self.folder / "route"
        out.mkdir()
        joined, stage = self.job(self.result(out, exit_code=3, published=False), fall_back=False)
        self.assertEqual((stage.call_count, joined.state, joined.board_path), (1, "refused", None))
        self.assertIsNone(joined.as_dict()["stage"]["given_up"])

    def test_without_the_board_as_it_came_the_board_itself_is_the_input(self):
        joined, stage = self.job(self.result(self.routed(more=self.JOINING)), came=False)
        _board, came, _closure, whose, _out, limit, moved = stage.call_args[0]
        self.assertEqual((came, limit, moved), (None, None, []))
        self.assertEqual((whose["laid"], whose["ways"]), (self.locked_uuids, []))
        self.assertEqual(joined.against, "the board itself")
        self.assertIn("what it holds stays as copper of the input", joined.notes[0])

    def test_a_board_without_a_giant_ic_is_refused_and_says_why(self):
        self.left.locked = self.right.locked = False
        with mock.patch.object(join_module, "_stage") as stage:
            with self.assertRaises(AreaError) as raised:
                join_module.join(self.proved, self.areas, out=self.folder / "route", came=self.came)
        stage.assert_not_called()
        self.assertIn("no area of this board is a giant IC", str(raised.exception))
        self.assertIn("left: it is not locked: its proof did not hold", str(raised.exception))
        self.assertIn("low: it is not proven: 2 failing rows", str(raised.exception))

    def test_an_area_that_changed_after_its_proof_is_refused_before_anything_is_laid(self):
        self.left.proof["fingerprint"] = "0" * 64
        with mock.patch.object(join_module, "_stage") as stage:
            with self.assertRaises(AreaError) as raised:
                join_module.join(self.proved, self.areas, out=self.folder / "route", came=self.came)
        stage.assert_not_called()
        self.assertIn("area left holds something else on this board than its proof wrote down", str(raised.exception))

    def test_a_stage_that_cannot_use_the_board_and_a_bug_of_the_stage(self):
        refused = SimpleNamespace(exit_code=2, out=self.folder / "route", run={"error": "ClosureError: closure.exits[0] ..."})
        with self.assertRaises(AreaError) as raised:
            self.job(refused)
        self.assertIn("the route stage cannot use this board: ClosureError", str(raised.exception))
        broken = SimpleNamespace(exit_code=4, out=self.folder / "route", run={"error": "KeyError: 'x'"})
        with self.assertRaises(RuntimeError) as raised:
            self.job(broken)
        self.assertNotIsInstance(raised.exception, AreaError)                      # a bug stays a bug
        self.assertIn("ended with exit code 4: KeyError: 'x'", str(raised.exception))

    def test_behind_its_switches(self):
        real = improve.on
        for off in (join_module.SWITCH,) + CLOSURE_SWITCHES:
            with mock.patch.object(improve, "on", side_effect=lambda change, off=off: False if change == off else real(change)), \
                    mock.patch.object(join_module, "_stage") as stage:
                with self.assertRaises(AreaError) as raised:
                    join_module.join(self.proved, self.areas, out=self.folder / "route", came=self.came)
            stage.assert_not_called()
            self.assertIn(off, str(raised.exception))

    def test_the_board_as_it_came_has_to_be_a_file(self):
        with self.assertRaises(AreaError) as raised:
            join_module.join(self.proved, self.areas, out=self.folder / "route", came=self.folder / "nowhere.kicad_pcb")
        self.assertIn("the board as it came is no file", str(raised.exception))


class TheStageIsARunOfItsOwn(Scene):
    def frame(self, result):
        """What pcbx.run.Run.start returns, as far as the stage uses it: the working copy is the INPUT's board."""
        work = self.folder / "work"
        work.mkdir()
        shutil.copyfile(self.came, work / "tiny.kicad_pcb")
        self.aborted = []

        def abort(error, exit_code):
            self.aborted.append((type(error).__name__, exit_code))
            return SimpleNamespace(exit_code=exit_code, out=self.folder / "route", run={"error": str(error)})

        return SimpleNamespace(work=SimpleNamespace(pcb_path=work / "tiny.kicad_pcb"), finish=lambda: result, abort=abort)

    def stage(self, came=True, lay=None, moved=(), working=None, plain=False):
        found, _why = join_module.giants(self.areas)
        self.closure, _exits = join_module.closure_of(found)
        self.whose = join_module.copper_of(self.board, self.areas, found, Board.load(self.came) if came else None)
        self.finished = SimpleNamespace(exit_code=0, out=self.folder / "route", run={})
        self.run_frame = self.frame(self.finished)
        more = () if working is None else (working,)
        with mock.patch.object(run_module.Run, "start", return_value=self.run_frame) as start, \
                mock.patch.object(route_run, "lay", side_effect=lay) as laid:
            answer = join_module._stage(self.proved, self.came if came else None, None if plain else self.closure,
                                        self.whose, self.folder / "route", 90.0, moved, *more)
        return answer, start, laid

    def test_a_board_of_the_jobs_own_is_the_working_copy_where_the_job_took_something_off(self):
        working = Board.load(self.proved)
        working.remove(next(item for item in working.tracks if item.uuid == self.b_low))
        _answer, _start, laid = self.stage(working=working)
        copy = Board.load(self.run_frame.work.pcb_path)
        self.assertEqual(sorted(item.uuid for item in (*copy.tracks, *copy.vias)), self.locked_uuids)
        self.assertEqual(laid.call_args[1]["closure"], self.closure)
        self.assertEqual(self.proved.read_bytes(), self.proved_bytes)              # the flow's board: read, never written

    def test_without_a_closure_it_is_v1s_own_stage_and_nothing_is_declared(self):
        # what the job falls back to where the judge refuses the board under the closure
        _answer, start, laid = self.stage(plain=True, moved=["P4"])
        self.assertEqual(start.call_args[0], ("route", self.came))
        self.assertEqual(laid.call_args, mock.call(self.run_frame, moved_parts=["P4"]))

    def test_its_input_is_the_board_as_it_came_and_its_working_copy_carries_the_areas_copper(self):
        answer, start, laid = self.stage(moved=["P4"])
        self.assertIs(answer, self.finished)
        self.assertEqual(start.call_args, mock.call("route", self.came, out=self.folder / "route",
                                                    options={"time_limit": 90.0, "images": False}, images=False))
        self.assertEqual(self.run_frame.work.pcb_path.read_bytes(), self.proved_bytes)     # the board the flow left
        self.assertEqual(laid.call_args, mock.call(self.run_frame, moved_parts=["P4"], laid=self.flow_uuids,
                                                   ways_out=[self.b_low], closure=self.closure))
        self.assertEqual(self.proved.read_bytes(), self.proved_bytes)              # the flow's board: read, never written
        self.assertEqual(self.came.read_bytes(), self.came_bytes)

    def test_without_that_board_the_input_is_the_board_itself_and_its_copy_is_not_touched(self):
        _answer, start, laid = self.stage(came=False)
        self.assertEqual(start.call_args[0], ("route", self.proved))
        self.assertEqual(self.run_frame.work.pcb_path.read_bytes(), self.came_bytes)       # as Run.start left it (the stand-in's)
        self.assertEqual(laid.call_args, mock.call(self.run_frame, moved_parts=[], laid=self.locked_uuids, ways_out=[],
                                                   closure=self.closure))

    def test_a_closure_the_stage_cannot_read_ends_it_as_input_and_anything_else_as_a_bug(self):
        answer, _start, _laid = self.stage(lay=run_module.InputError("closure.exits[0] names the net 'X'"))
        self.assertEqual((answer.exit_code, self.aborted), (2, [("InputError", 2)]))
        answer, _start, _laid = self.stage_again(lay=KeyError("x"))
        self.assertEqual((answer.exit_code, self.aborted), (4, [("KeyError", 4)]))

    def stage_again(self, **more):
        shutil.rmtree(self.folder / "work")
        return self.stage(**more)

    def test_an_input_the_run_cannot_start_on_is_the_users(self):
        found, _why = join_module.giants(self.areas)
        closure, _exits = join_module.closure_of(found)
        whose = join_module.copper_of(self.board, self.areas, found)
        with mock.patch.object(run_module.Run, "start", side_effect=run_module.InputError("no KiCad was found")):
            with self.assertRaises(AreaError) as raised:
                join_module._stage(self.proved, None, closure, whose, self.folder / "route", None)
        self.assertIn("the route stage cannot begin: no KiCad was found", str(raised.exception))


# ----------------------------------------------------------------------------------------------- with KiCad
# the three blocks of the fixture by their PARTS (a block's id hangs on the classes a caller hands in: `U1_unknown`
# and `U2_ldo` by the command's own reading, `U1_mcu` and `U2_buck` with the tests' classes)
AREAS = [("mcu", "U1,C1,C2,C3,C4,C5,R1,Y1", "108,102 130,102 130,138 108,138"),
         ("bridge", "Q1,Q2,C6,C8,R3", "133,102 158,102 158,119 133,119"),
         ("buck", "U2,C7,L1", "133,122 158,122 158,138 133,138")]


def area_command(*arguments, switches=SWITCHES, timeout=1800):
    """`python -m pcbx.area ...` as a process of its own, hidden, stdin closed -> (exit code, the ONE document)."""
    environment = dict(os.environ)
    environment[improve.ENV_TRY] = ",".join(switches)
    done = subprocess.run([sys.executable, "-m", "pcbx.area", *map(str, arguments)], cwd=str(ROOT), env=environment,
                          capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=timeout,
                          creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    try:
        document = json.loads(done.stdout)                 # ONE JSON document, and nothing else, on stdout
    except ValueError:
        raise AssertionError(f"stdout is no JSON document (exit {done.returncode}): {done.stdout[-400:]!r} | "
                             f"{done.stderr[-1500:]}") from None
    return done.returncode, document


def copper(board) -> list:
    """The tracks and vias of a board as facts (no uuid): what two runs of one job have in common."""
    tracks = sorted((track.net, track.layer, tuple(sorted([tuple(round(value, 4) for value in track.start),
                                                           tuple(round(value, 4) for value in track.end)])),
                     round(track.width, 4)) for track in board.tracks)
    vias = sorted((via.net, round(via.x, 4), round(via.y, 4), round(via.size, 4), round(via.drill, 4)) for via in board.vias)
    return [tracks, vias]


def three_areas(home: Path) -> Path:
    """The scene: -> the run folder of the last `area prove` (the project, the board with the three areas' copper,
    the area file). An area whose proof leaves something open goes on as it is: the job says what it is."""
    start = home / "input"
    start.mkdir(parents=True)
    for suffix in (".kicad_pcb", ".kicad_pro"):
        shutil.copyfile(FIXTURE.with_suffix(suffix), start / f"place_loop{suffix}")
    project = start / "place_loop.kicad_pro"
    for area_id, parts, polygon in AREAS:
        # the parts on the FRONT: a crystal's net takes no via, and its load capacitors on the back would leave it open
        code, document = area_command("define", project, "--id", area_id, "--polygon", polygon, "--layers", "F.Cu,B.Cu",
                                      "--sides", "F", "--refs", parts)
        if code:
            raise AssertionError(f"area define {area_id}: {document['errors']}")
    step = 0
    for command in ("place", "prove"):
        for area_id, _parts, _polygon in AREAS:
            step += 1
            folder = home / f"{step}_{command}_{area_id}"
            # with KiCad's DRC: an area whose board KiCad refuses says so in its file (`proof.kicad_ok`) and is no
            # giant IC - the stage's judge would name its copper, and locked copper is cured by nobody
            code, document = area_command(command, project, "--id", area_id, "--out", folder)
            if code not in (0, 1, 3) or not (folder / "place_loop.kicad_pcb").is_file():
                raise AssertionError(f"area {command} {area_id}: exit {code}: {document['errors']}")
            project = folder / "place_loop.kicad_pro"
    return project.parent


@unittest.skipIf(QUICK, "three areas are placed and proven by the commands, then v1's route stage runs (minutes)")
@unittest.skipIf(closure_module is None, "pcbx.route.closure (task B-307) is not in this tree")
class ThreeAreasAndTheBoardBetweenThem(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            kicad.find()
        except kicad.KiCadError as error:
            raise unittest.SkipTest(f"no KiCad: {error}")
        TMP.mkdir(parents=True, exist_ok=True)
        cls.home = Path(tempfile.mkdtemp(prefix="test_area_join_", dir=TMP))
        cls.source = three_areas(cls.home)
        cls.came = cls.home / "input" / "place_loop.kicad_pcb"
        cls.came_bytes = cls.came.read_bytes()
        cls.board_file = cls.source / "place_loop.kicad_pcb"
        cls.board_bytes = cls.board_file.read_bytes()
        cls.areas = AreaSet.load(cls.source / "place_loop.pcbx_areas.json").areas
        cls.lines = []
        cls.joined = join_module.join(cls.board_file, cls.areas, out=cls.home / "join" / "route", came=cls.came,
                                      time_limit_s=600.0, log=cls.lines.append)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.home, ignore_errors=True)

    def test_the_stage_published_a_board_and_nothing_of_the_input_was_written(self):
        joined = self.joined
        self.assertIn(joined.state, ("joined", "open"), (joined.state, joined.as_dict()["stage"], self.lines[-3:]))
        self.assertTrue(joined.board_path.is_file())
        self.assertEqual(self.came.read_bytes(), self.came_bytes)
        self.assertEqual(self.board_file.read_bytes(), self.board_bytes)
        self.assertTrue((self.home / "join" / "route" / "run.json").is_file())     # the stage's own run folder

    def test_no_item_inside_a_giant_ic_changed(self):
        joined = self.joined
        self.assertTrue(joined.giants, [area.id for area in self.areas])
        self.assertEqual(joined.unchanged, {area.id: True for area in joined.giants}, joined.changes)
        self.assertEqual((joined.gone, joined.altered), ([], []))
        for area in joined.giants:                                                  # ... and its fingerprint is its proof's
            self.assertEqual(lock.fingerprint(joined.board, area), area.proof["fingerprint"], area.id)
        self.assertEqual(joined.closure.get("inside"), [])                         # the stage's own measure of the same

    def test_every_connection_between_two_giant_ics_is_routed_between_their_pins(self):
        joined = self.joined
        for entry in joined.between:
            self.assertTrue(entry["routed"], entry)
        if joined.state == "joined":
            self.assertTrue(all(entry["ok"] for entry in joined.exits))
            self.assertEqual(joined.open, 0)

    def test_the_parts_the_placement_moved_went_to_the_judge(self):
        self.assertTrue(self.joined.moved)                                          # `area place` moved the areas' parts
        self.assertEqual(sorted(self.joined.run.get("moved_parts") or []), sorted(self.joined.moved))

    def test_the_result_is_one_json_document_without_a_clock(self):
        data = self.joined.as_dict()
        self.assertEqual(json.loads(json.dumps(data)), data)
        self.assertNotIn("seconds", json.dumps(data))

    def test_the_command_once_more_the_same_copper_and_its_run_folder_is_the_stages(self):
        folder = self.home / "command"
        code, document = area_command("join", self.source / "place_loop.kicad_pro", "--out", folder, "--before", self.came,
                                      "--time-limit", 600)
        self.assertEqual(list(document), ["ok", "command", "version", "exit_code", "result", "warnings", "errors"])
        self.assertIn(code, (0, 1), document["errors"])
        result = document["result"]
        self.assertEqual((result["state"], document["command"]), ("joined" if code == 0 else "open", "area join"))
        self.assertEqual(result["state"], self.joined.state)
        self.assertEqual(result["areas"], self.joined.as_dict()["areas"])
        self.assertEqual(result["between_areas"], self.joined.as_dict()["between_areas"])
        for name in ("run.json", "log.txt", "report.md", "place_loop.kicad_pcb", "place_loop.kicad_pro",
                     "place_loop.pcbx_areas.json", "area_join.json"):
            self.assertTrue((folder / name).is_file(), name)
        self.assertEqual(result["board"], "place_loop.kicad_pcb")
        # the same job twice lays the same copper
        self.assertEqual(copper(Board.load(folder / "place_loop.kicad_pcb")), copper(self.joined.board))
        self.assertEqual(AreaSet.load(folder / "place_loop.pcbx_areas.json").areas, self.areas)      # the areas go on as they are
        self.assertEqual(self.board_file.read_bytes(), self.board_bytes)           # nothing is written into the input
        record = json.loads((folder / "area_join.json").read_text(encoding="utf-8"))
        self.assertIn("timing", record)                                            # the seconds: in the record, not in the document
        self.assertNotIn("timing", result)


if __name__ == "__main__":
    unittest.main()
