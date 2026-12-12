"""
The block placer (pcbx.place.placer, pcbx.place.run, pcbx.place.silk, pcbx.place.mend) - task B-502: place a block,
route it, look at its escapes, lock it - then the next one (docs/TASK_BRIEF.md "Method", HR-METHOD-01 ... 07).

  * HR-METHOD-02: no part is placed without a layer plan; the plan is the first thing the log says;
  * HR-METHOD-01 / 05, CASE-020: with the REAL router (pcbx.route) on a copy of fixture place_loop the log shows
    layer plan -> MCU fan-out -> the corridor of the bus -> block by block (routed, LOCKED), every block is done
    before the next one starts, the copper of a locked block is locked in the file, the fixture is not written;
  * HR-METHOD-07: a block that cannot be routed where it stands is taken back - parts and copper - and placed again;
    of two places that cannot be routed the one with fewer open connections stands and its copper is laid again
    (a router that follows a script: the placer's bookkeeping is what is tested there, not the router);
  * HR-METHOD-06: a pad that still has to leave and is boxed in keeps its block from being locked
    (pcbx.escape.Escape.leaving on a pad with free copper round it, then with a ring of foreign copper);
  * CASE-077: no copper is laid to an anchor that stands on a place the floor plan only keeps for it, and copper
    of a block that joins no pad is found (and taken off);
  * HR-MFG-03: a place that puts an SMD pad on the hole of a via of its own net is refused - unless the owner
    allows vias in pads;
  * the board's own silkscreen drawings are places the pad openings and the drawn silkscreen of a part keep off
    where the project counts a part on them as an error (HR-OUT-03), and only there;
  * pcbx.place.mend: KiCad's findings the input does not have; the manual spokes for the six starved thermal
    reliefs KiCad reports on the designer's own placement of public_rp2040_minimal without tracks - KiCad counts
    none of them afterwards and no other finding is added (KiCad's fill and DRC decide, not pcbx);
  * the silkscreen step hides the text KiCad names and nothing else.

Without PCBX_QUICK=1 also: `python -m pcbx all` on tier 1 place rows of the benchmark - a result with every
movable part inside the outline, the judge's word in run.json, the log in the order of the method (CASE-020 on
public_rp2040_minimal: the corridors are in log.txt before the first block after the controller's).
"""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import unittest
from collections import Counter
from pathlib import Path

from shapely.geometry import Point

from pcbx import kicad
from pcbx.board import Board
from pcbx.designrules import Rules
from pcbx.escape import Escape
from pcbx.place import legal, mend, silk
from pcbx.place.model import Model, PlaceError, silk_drawings
from pcbx.place.placer import BlockRoute, Placer, Settings, filled_copy
from pcbx.project import Project

ROOT = Path(__file__).resolve().parent.parent.parent
QUICK = os.environ.get("PCBX_QUICK") == "1"
FIXTURE = ROOT / "pcbx" / "tests" / "fixtures" / "c" / "place_loop.kicad_pcb"
SMALL = ROOT / "pcbx" / "tests" / "fixtures" / "c" / "place_small.kicad_pcb"
BENCH = ROOT / "bench" / "boards"
RP2040_ROUTE = BENCH / "public_rp2040_minimal" / "route" / "RP2040_minimal.kicad_pcb"
OUT = ROOT / "pcbx" / "_runs" / "c" / "placer_test"
ORDER = ["U1_mcu", "Q1_bridge", "U2_buck"]


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def fixture_classes() -> dict:
    return json.loads(FIXTURE.with_suffix(".classes.json").read_text(encoding="utf-8"))


def fresh(name: str) -> Path:
    folder = OUT / name
    shutil.rmtree(folder, ignore_errors=True)
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def copy_of_fixture(name: str):
    folder = fresh(name)
    return folder, Project.open(FIXTURE).copy_to(folder / "copy")


def index_of(lines, start: str, after: int = 0) -> int:
    """The first line from `after` on that starts with `start` (-1: none)."""
    for number in range(after, len(lines)):
        if lines[number].startswith(start):
            return number
    return -1


class Scripted(Placer):
    """The placer with a router that follows a script: {block id: [what its first try gives, its second, ...]}, each
    {"open": n, "boxed": [pad names]}; a try without an entry is routed completely. Every try lays ONE short track
    at the first pad of the block's anchor, so that what is taken back and what is laid again can be seen."""

    def __init__(self, *args, script=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.script = {key: list(value) for key, value in (script or {}).items()}
        self.calls = []

    def _route_now(self, block, loop):
        done = BlockRoute(block=block["id"])
        steps = self.script.get(block["id"]) or []
        step = steps.pop(0) if steps else {}
        self.calls.append((block["id"], self._poses(block)))
        pad = next(pad for pad in loop.model.parts[block["anchor"]].fp.pads if pad.net)
        x, y = pad.pos
        done.copper = [{"kind": "track", "net": pad.net, "layer": pad.copper_layers[0], "start": (x, y),
                        "end": (x, y - 0.25), "width": 0.15, "locked": False}]
        done.tracks = 1
        done.uuids = [item.uuid for item in self._lay(loop.model.board, done.copper)]
        done.nets, done.connections = 1, 3
        done.open = int(step.get("open", 0))
        done.routed = done.connections - done.open
        done.boxed = list(step.get("boxed", []))
        if done.open:
            done.open_nets[pad.net] = "the script says so"
        done.ok = done.faults == 0
        return done


def scripted(name: str, script: dict, **settings):
    folder, project = copy_of_fixture(name)
    lines = []
    placer = Scripted(project, fixture_classes(), None, None, log=lines.append, work_dir=folder / "blocks",
                      settings=Settings(**settings), script=script)
    result = placer.run()
    return placer, result, lines


class TestLayerPlanFirst(unittest.TestCase):
    """HR-METHOD-02."""

    def test_no_part_is_placed_without_a_layer_plan(self):
        folder, project = copy_of_fixture("no_plan")
        placer = Scripted(project, fixture_classes(), None, {"layers": []}, work_dir=folder / "blocks")
        with self.assertRaises(PlaceError) as caught:
            placer.run()
        self.assertIn("HR-METHOD-02", str(caught.exception))
        self.assertEqual(placer.calls, [])

    def test_the_router_needs_a_scratch_folder_and_the_loop_alone_does_not(self):
        project = Project.open(FIXTURE)
        with self.assertRaises(PlaceError):
            Placer(project, fixture_classes(), None, None)
        Placer(project, fixture_classes(), None, None, route=False)


class TestTakenBackAndPlacedAgain(unittest.TestCase):
    """HR-METHOD-07 and the order of HR-METHOD-01, with a router that follows a script."""

    def test_a_block_that_cannot_be_routed_is_taken_back_and_routed_at_its_next_place(self):
        placer, result, lines = scripted("again", {"Q1_bridge": [{"open": 2}, {}]})
        calls = [poses for block, poses in placer.calls if block == "Q1_bridge"]
        self.assertEqual(len(calls), 2)
        self.assertNotEqual(calls[0], calls[1], "the second try stands where the first did")
        taken = [line for line in lines if line.startswith("Q1_bridge: try 1 is taken back")]
        self.assertEqual(len(taken), 1, lines)
        self.assertIn("placed again", taken[0])
        self.assertIn("2 connections open", taken[0])
        self.assertTrue(any(line.startswith("Q1_bridge: LOCKED") for line in lines), lines)
        by_id = {entry["id"]: entry for entry in result.blocks}
        self.assertEqual((by_id["Q1_bridge"]["tries"], by_id["Q1_bridge"]["locked"]), (2, True))
        self.assertEqual([entry["id"] for entry in result.blocks], ORDER)
        board = placer.loop.model.board
        # the copper of the try that was taken back is gone: one scripted track per block stands, all of them locked
        self.assertEqual(len(board.tracks), 3)
        self.assertEqual(len(result.laid["tracks"]), 3)
        self.assertTrue(all(track.locked for track in board.tracks))
        anchor_pad = next(pad for pad in board.fp("Q1").pads if pad.net)
        self.assertTrue(any(Point(track.start).distance(Point(anchor_pad.pos)) < 1e-6 for track in board.tracks),
                        "the track of the try that stands starts at the anchor where it stands now")
        self.assertEqual(sorted(result.moved), sorted(placer.loop.model.movable))

    def test_every_block_is_done_before_the_next_one_starts(self):
        placer, result, lines = scripted("order", {})
        plan = index_of(lines, "layer plan:")
        self.assertGreaterEqual(plan, 0, lines)
        ends = []
        for block in ORDER:
            first = index_of(lines, f"{block}:")
            locked = index_of(lines, f"{block}: LOCKED")
            self.assertGreater(first, plan, f"{block} is spoken of before the layer plan")
            self.assertGreater(locked, 0, f"{block} was not locked: {lines}")
            ends.append((first, locked))
        for (first, locked), (next_first, _next_locked) in zip(ends, ends[1:]):
            self.assertLess(locked, next_first, "a block was begun before the one before it was locked")
        # CASE-020 on the fixture: fan-out of the controller, then the corridor, then the first other block
        fan_out = index_of(lines, "MCU fan-out: U1")
        corridor = index_of(lines, "corridor reserved:")
        self.assertTrue(0 < fan_out < corridor < ends[1][0], (fan_out, corridor, ends))
        self.assertEqual(len(result.corridors), 1)
        self.assertEqual((result.corridors[0]["from"], result.corridors[0]["to"]), ("U1", "J1"))
        self.assertEqual(result.fan_out[0]["ic"], "U1")

    def test_of_two_places_that_cannot_be_routed_the_one_with_fewer_open_connections_stands(self):
        placer, result, lines = scripted("fewest", {"Q1_bridge": [{"open": 1}, {"open": 3}]})
        calls = [poses for block, poses in placer.calls if block == "Q1_bridge"]
        self.assertEqual(len(calls), 2, "a place that was routed before is not routed a second time")
        self.assertTrue(any(line.startswith("Q1_bridge: try 2 is taken back") and "try 1 stands" in line for line in lines), lines)
        self.assertTrue(any(line.startswith("Q1_bridge: the copper of the try that stands is laid again (1 tracks, 0 vias)")
                            for line in lines), lines)
        not_locked = [line for line in lines if line.startswith("Q1_bridge: NOT LOCKED")]
        self.assertEqual(len(not_locked), 1, lines)
        self.assertIn("1 connections open", not_locked[0])
        self.assertIn("left to the final routing", not_locked[0])
        self.assertEqual(placer._poses(placer.loop.plan.block["Q1_bridge"]), calls[0])
        by_id = {entry["id"]: entry for entry in result.blocks}
        self.assertFalse(by_id["Q1_bridge"]["locked"])
        self.assertEqual(by_id["Q1_bridge"]["route"]["open_connections"], 1)
        self.assertTrue(by_id["U2_buck"]["locked"], "the block after it was not placed and routed")
        board = placer.loop.model.board
        self.assertEqual(len(board.tracks), 3)
        anchor_pad = next(pad for pad in board.fp("Q1").pads if pad.net)
        mine = [track for track in board.tracks if Point(track.start).distance(Point(anchor_pad.pos)) < 1e-6]
        self.assertEqual(len(mine), 1)
        self.assertFalse(mine[0].locked, "copper of a block that is not routed completely was locked")
        self.assertEqual(sum(1 for track in board.tracks if track.locked), 2)

    def test_one_place_only_when_the_settings_say_so(self):
        placer, result, lines = scripted("one_try", {"Q1_bridge": [{"open": 1}]}, route_tries=1)
        self.assertEqual(sum(1 for block, _poses in placer.calls if block == "Q1_bridge"), 1)
        self.assertFalse(any(line.startswith("Q1_bridge: try 1 is taken back") for line in lines), lines)
        self.assertTrue(any(line.startswith("Q1_bridge: NOT LOCKED") for line in lines), lines)

    def test_a_boxed_in_pad_keeps_a_block_from_being_locked_where_it_stands(self):
        placer, result, lines = scripted("boxed", {"U2_buck": [{"boxed": ["U2.3"]}, {}]})
        routed = [line for line in lines if line.startswith("U2_buck: routed, try 1")]
        self.assertEqual(len(routed), 1, lines)
        self.assertTrue(any(line.startswith("U2_buck: try 1 is taken back") for line in lines), lines)
        by_id = {entry["id"]: entry for entry in result.blocks}
        self.assertEqual((by_id["U2_buck"]["tries"], by_id["U2_buck"]["locked"]), (2, True))
        placer, result, lines = scripted("boxed_twice", {"U2_buck": [{"boxed": ["U2.3"]}, {"boxed": ["U2.3"]}]})
        not_locked = [line for line in lines if line.startswith("U2_buck: NOT LOCKED")]
        self.assertEqual(len(not_locked), 1, lines)
        self.assertIn("1 pads boxed in (U2.3)", not_locked[0])


class TestWithTheRealRouter(unittest.TestCase):
    """The placer as `pcbx all` uses it: BUILDER-A's router on a KiCad-filled copy of the board, block by block."""

    @classmethod
    def setUpClass(cls):
        cls.before = sha(FIXTURE)
        cls.files = sorted(path.name for path in FIXTURE.parent.iterdir())
        cls.folder, project = copy_of_fixture("real")
        cls.lines = []
        cls.placer = Placer(project, fixture_classes(), None, None, log=cls.lines.append, work_dir=cls.folder / "blocks")
        cls.result = cls.placer.run()
        kicad.copy_project_context(project.dir, cls.folder / "placed", project.name)
        cls.saved = cls.placer.save(cls.folder / "placed" / project.pcb_path.name)

    def test_three_blocks_placed_routed_and_locked_in_turn(self):
        lines, result = self.lines, self.result
        self.assertEqual([entry["id"] for entry in result.blocks], ORDER)
        self.assertEqual([entry["locked"] for entry in result.blocks], [True, True, True], lines)
        for entry in result.blocks:
            route = entry["route"]
            self.assertEqual(route["open_connections"], 0)
            self.assertEqual(route["routed"], route["connections"])
            self.assertEqual(route["boxed_in"], [])
        plan = index_of(lines, "layer plan:")
        fan_out = index_of(lines, "MCU fan-out: U1")
        corridor = index_of(lines, "corridor reserved: USB U1 -> J1")
        second = index_of(lines, "Q1_bridge:")
        self.assertTrue(0 <= plan < index_of(lines, "U1_mcu:") < index_of(lines, "U1_mcu: LOCKED") < fan_out < corridor < second,
                        lines)
        self.assertLess(index_of(lines, "Q1_bridge: LOCKED"), index_of(lines, "U2_buck:"))
        self.assertGreater(index_of(lines, "U2_buck: LOCKED"), 0)

    def test_the_copper_of_the_blocks_stands_locked_and_joins_pads(self):
        board = self.placer.loop.model.board
        laid = set(self.result.laid["tracks"]) | set(self.result.laid["vias"])
        self.assertGreaterEqual(len(self.result.laid["tracks"]), 30)
        items = [item for item in list(board.tracks) + list(board.vias) if item.uuid in laid]
        self.assertEqual(len(items), len(laid))
        self.assertTrue(all(item.locked for item in items))
        self.assertEqual(Placer._orphans(board, items), [], "copper of a block that joins no pad")
        # every connection inside the blocks is made by copper: no net of the fixture is left in two pieces
        open_nets = {}
        for net, pads in board.net_pads().items():
            pads = [pad for pad in pads if pad.copper_layers]
            if len(pads) < 2:
                continue
            joined = board.connected_items(pads[0], with_zones=False)
            missing = [pad.name for pad in pads if not any(other is pad for other in joined)]
            if missing:
                open_nets[net] = missing
        self.assertEqual(open_nets, {})

    def test_every_part_stands_on_a_legal_place_and_the_file_is_kicads(self):
        model = self.placer.loop.model
        self.assertEqual(sorted(self.result.moved), sorted(model.movable))
        outline = model.outline
        for ref in model.movable:
            self.assertTrue(outline.contains(model.parts[ref].fp.courtyard()), f"{ref} is not inside the outline")
        saved = Board.load(self.saved)
        for ref in model.movable:
            mine, theirs = model.parts[ref].fp, saved.fp(ref)
            self.assertAlmostEqual(mine.x, theirs.x, places=4)
            self.assertAlmostEqual(mine.y, theirs.y, places=4)
        self.assertEqual(len(saved.tracks), len(model.board.tracks))
        self.assertEqual(sum(1 for track in saved.tracks if track.locked), len(self.result.laid["tracks"]))

    def test_the_fixture_is_not_written(self):
        self.assertEqual(sha(FIXTURE), self.before)
        self.assertEqual(sorted(path.name for path in FIXTURE.parent.iterdir()), self.files)

    def test_kicad_finds_no_error_on_the_copper_of_the_blocks(self):
        report = kicad.drc(self.saved, parity=False)
        laid = set(self.result.laid["tracks"]) | set(self.result.laid["vias"])
        mine = [entry for entry in mend.errors_of(report)
                if any(str(item.get("uuid")) in laid for item in entry.get("items") or [])]
        self.assertEqual([(entry["type"], entry.get("description")) for entry in mine], [])
        self.assertEqual(report.get("unconnected_items") or [], [])


class Remembering(Scripted):
    """The scripted placer that remembers the ways out it kept in each try of a block (L-703; they are given up when
    the pins have left)."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.seen = []                     # (block id, the ways that were kept in that try)

    def _fan_out_first(self, block, loop):
        super()._fan_out_first(block, loop)
        self.seen.append((block["id"], [dict(way) for way in self.ways.get(block["anchor"], [])]))


def remembering(name: str, script: dict):
    folder, project = copy_of_fixture(name)
    lines = []
    placer = Remembering(project, fixture_classes(), None, None, log=lines.append, work_dir=folder / "blocks", script=script)
    return placer, placer.run(), lines


class TestTheFanOutBeforeTheParts(unittest.TestCase):
    """L-703, task B-508 (behind pcbx.improve.on("L-703"), off by default) - HR-METHOD-03 as written: the ways out of
    a controller's pins are kept free BEFORE any other part of its block is placed; no pad of another part may stand
    in one; a capacitor that cannot keep both its distance and the ways is logged with its distance."""

    SWITCH = {"PCBX_TRY": "L-703"}

    def on_the_board(self):
        """The model of the fixture with U1 on the board (in the fixture every movable part lies beside it)."""
        _folder, project = copy_of_fixture("ways_model")
        model = Model.open(project, fixture_classes())
        model.move("U1", 130.0, 120.0, 0.0, "F")
        return model

    def test_the_ways_out_of_an_ic_run_straight_from_its_rim(self):
        from pcbx.place.placer import WAY_REACH_MM, ways_out
        model = self.on_the_board()
        ways = {way["pad"]: way for way in ways_out(model, "U1", None, margin=0.05)}
        self.assertEqual(sorted(ways), [f"U1.{number}" for number in range(1, 9)])      # every pin lies at the rim
        for number in range(1, 9):
            way = ways[f"U1.{number}"]
            pad = next(pad for pad in model.parts["U1"].fp.pads if pad.name == way["pad"])
            left = number <= 4
            self.assertEqual(way["direction"], (-1.0, 0.0) if left else (1.0, 0.0), way["pad"])
            bounds = pad.polygon().bounds
            self.assertAlmostEqual(way["start"][0], bounds[0] if left else bounds[2], places=3)     # the outer end of the pad
            self.assertAlmostEqual(way["start"][1], pad.pos[1], places=3)
            self.assertAlmostEqual(abs(way["end"][0] - pad.pos[0]), WAY_REACH_MM, places=2)      # the lane of pcbx.escape
            self.assertAlmostEqual(way["free_mm"], way["wanted_mm"], places=3)
            self.assertAlmostEqual(way["half_mm"], 0.3, places=3)                 # no rules.json: as wide as the pad
            room = way["half_mm"] + way["clearance_mm"] + 0.05
            x0, y0, x1, y1 = way["area"].bounds
            self.assertAlmostEqual(y1 - y0, 2 * room, places=3)                   # a track of its net with its clearance
            self.assertAlmostEqual(x1 - x0, way["free_mm"], places=3)             # ... from the end of the pad on
        self.assertEqual(ways_out(model, "C1", None), [], "a part that stands nowhere has no way out")

    def test_a_way_ends_where_something_stands_already(self):
        from shapely.ops import unary_union
        from pcbx.place.placer import WAY_MIN_MM, ways_out
        model = self.on_the_board()
        free = {way["pad"]: way for way in ways_out(model, "U1", None, margin=0.05)}
        pin = next(pad for pad in model.parts["U1"].fp.pads if pad.name == "U1.7")
        # a capacitor of other nets about 1.5 mm in front of pin 7: its way is cut there, the others are as they were
        model.move("C6", pin.polygon().bounds[2] + 2.5, pin.pos[1], 0.0, "F", check=False)
        capacitor = unary_union([pad.polygon() for pad in model.parts["C6"].fp.pads])
        cut = {way["pad"]: way for way in ways_out(model, "U1", None, margin=0.05)}
        way = cut["U1.7"]
        room = way["half_mm"] + way["clearance_mm"] + 0.05
        self.assertAlmostEqual(way["free_mm"], Point(way["start"]).distance(capacitor) - room, places=2)
        self.assertLess(way["free_mm"], way["wanted_mm"])
        self.assertLess(way["area"].intersection(capacitor).area, 1e-6, "the way that is kept runs into the capacitor")
        for name in ("U1.5", "U1.6", "U1.8"):
            self.assertEqual(cut[name]["free_mm"], free[name]["free_mm"], name)
        # so near that less than WAY_MIN_MM is free: no way is left to keep
        nearer = Point(way["start"]).distance(capacitor) - room - WAY_MIN_MM / 2.0
        model.move("C6", model.parts["C6"].fp.x - nearer, pin.pos[1], 0.0, "F", check=False)
        gone = {entry["pad"]: entry for entry in ways_out(model, "U1", None, margin=0.05)}["U1.7"]
        self.assertLess(gone["free_mm"], WAY_MIN_MM)
        self.assertIsNone(gone["area"])

    def test_with_the_switch_no_pad_of_the_block_stands_in_a_way_out(self):
        from unittest import mock
        from shapely.ops import unary_union
        with mock.patch.dict(os.environ, self.SWITCH):
            placer, result, lines = remembering("ways_on", {})
        said = [line for line in lines if line.startswith("U1_mcu: fan-out first")]
        self.assertEqual(len(said), 1, lines)
        tries = [ways for block, ways in placer.seen if block == "U1_mcu"]
        self.assertEqual(len(tries), 1)
        self.assertEqual([ways for block, ways in placer.seen if block != "U1_mcu"], [[], []])    # no controller: no way
        ways = tries[0]
        own = set(placer.loop.plan.block["U1_mcu"]["parts"])
        board = placer.loop.model.board
        leaving = sorted(pad.name for pad in board.fp("U1").pads if pad.net and pad.net not in ("+3V3", "GND")
                         and any(other.fp.ref not in own for other in board.net_pads()[pad.net]))
        self.assertTrue(leaving, "the controller of the fixture has no pin that leaves its block: the test says nothing")
        self.assertEqual(sorted(way["pad"] for way in ways), leaving)
        self.assertIn(f"{len(leaving)} pins of U1 have to leave the block; a way out is kept free for {len(leaving)} of them "
                      f"before any other part of the block is placed", said[0])
        kept = unary_union([way["area"] for way in ways])
        for ref in sorted(own - {"U1"}):
            for pad in board.fp(ref).pads:
                self.assertLess(kept.intersection(pad.polygon()).area, 1e-6, f"{pad.name} stands in a way out of U1")
        # the fixture has the room: the capacitors of both supply pins stand inside their distance all the same
        self.assertEqual(result.outcome.as_dict()["over_a_limit"], [])
        self.assertFalse(any("stands over its limit" in line or "has no capacitor inside its distance" in line for line in lines),
                         lines)
        # the scripted router joins every pin: no way stays kept, and the model has none of them any more
        self.assertTrue(any(line.startswith(f"U1_mcu: 0 of the {len(leaving)} ways out of U1 stay kept") for line in lines), lines)
        self.assertEqual(placer.ways, {})
        self.assertEqual([area for area in placer.loop.model.custom_keepouts if area.get("rule") == "L-703"], [])
        self.assertEqual((result.fan_out[0]["ways_kept_first"], result.fan_out[0]["ways_still_kept"]), (len(leaving), 0))
        self.assertEqual([entry["locked"] for entry in result.blocks], [True, True, True])

    def test_without_the_switch_no_way_is_kept(self):
        placer, result, lines = remembering("ways_off", {})
        self.assertEqual((placer.seen, placer.ways), ([], {}))
        self.assertIsNone(placer.loop.after_anchor)
        self.assertFalse(any("fan-out first" in line or "ways out" in line for line in lines), lines)
        self.assertNotIn("ways_kept_first", result.fan_out[0])
        self.assertEqual(placer.loop.model.custom_keepouts, [])

    def test_a_capacitor_that_cannot_keep_both_is_logged_with_its_distance(self):
        from unittest import mock
        from pcbx.place import placer as placer_module
        real = placer_module.ways_out

        def wide(model, anchor, rules=None, margin=0.0, reach=placer_module.WAY_REACH_MM):
            # ways so wide that no place inside a capacitor's distance is left beside the pins that leave
            found = real(model, anchor, rules, margin, reach)
            for way in found:
                if way["area"] is not None:
                    way["area"] = way["area"].buffer(4.0)
            return found

        with mock.patch.dict(os.environ, self.SWITCH), mock.patch.object(placer_module, "ways_out", wide):
            placer, result, lines = remembering("ways_wide", {})
        said = [line for line in lines if "leaves the ways out of U1's pins free" in line]
        self.assertTrue(said, lines)
        for line in said:
            self.assertRegex(line, r"^U1_mcu: (C\d+ \((decoupling|bulk|load_cap)\) stands over its limit - .*\d+\.\d\d mm"
                                   r"|supply pin U1\.\d+ \(\S+\) has no capacitor inside its distance - the nearest one of its "
                                   r"net, C\d+, stands \d+\.\d\d mm away) - no place inside the limit leaves the ways out of "
                                   r"U1's pins free$")
        distances = [float(line.split(" stands ")[1].split(" mm away")[0]) for line in said if " mm away" in line]
        self.assertTrue(all(distance > 1.0 for distance in distances), said)
        # the ways were kept all the same: every part of the block stands outside them
        ways = next(ways for block, ways in placer.seen if block == "U1_mcu")
        board = placer.loop.model.board
        for ref in sorted(set(placer.loop.plan.block["U1_mcu"]["parts"]) - {"U1"}):
            for pad in board.fp(ref).pads:
                self.assertFalse(any(way["area"].intersection(pad.polygon()).area > 1e-6 for way in ways), pad.name)
        self.assertEqual(result.outcome.unplaced, [])

    def test_with_the_real_router_the_ways_are_held_and_every_block_is_locked(self):
        from unittest import mock
        folder, project = copy_of_fixture("ways_real")
        lines = []
        with mock.patch.dict(os.environ, self.SWITCH):
            placer = Placer(project, fixture_classes(), None, None, log=lines.append, work_dir=folder / "blocks")
            result = placer.run()
        self.assertTrue(any(line.startswith("U1_mcu: fan-out first") for line in lines), lines)
        held = [line for line in lines if "are held free in the router's fields" in line]
        self.assertTrue(held and held[0].startswith("U1_mcu: "), lines)
        # ... while the nets that are laid first are laid, in the controller's own block: before the other nets every
        # hold is let go again, and no later block's router holds one
        self.assertTrue(all("while the nets that are laid first are laid" in line and line.startswith("U1_mcu: ")
                            for line in held), held)
        gone = [line for line in lines if "ways are let go again before the other nets are laid" in line]
        self.assertEqual(len(gone), len(held), lines)
        self.assertTrue(all(line.startswith("U1_mcu: ") for line in gone), gone)
        self.assertLess(lines.index(held[0]), lines.index(gone[0]))
        self.assertEqual([entry["locked"] for entry in result.blocks], [True, True, True], lines)
        fan_out = result.fan_out[0]
        self.assertEqual((fan_out["ic"], fan_out["without"]), ("U1", []))
        self.assertGreater(fan_out["ways_kept_first"], 0)
        self.assertEqual(fan_out["ways_held"], "first")
        kicad.copy_project_context(project.dir, folder / "placed", project.name)
        saved = placer.save(folder / "placed" / project.pcb_path.name)
        report = kicad.drc(saved, parity=False)
        laid = set(result.laid["tracks"]) | set(result.laid["vias"])
        mine = [entry for entry in mend.errors_of(report)
                if any(str(item.get("uuid")) in laid for item in entry.get("items") or [])]
        self.assertEqual([(entry["type"], entry.get("description")) for entry in mine], [])

    def test_held_through_the_whole_routing_as_first_built(self):
        """WAYS_HELD = "all": the ways are copper of their nets in every block's router until its routing ends (how
        L-703 was first built and measured; kept to be measured against)."""
        from unittest import mock
        from pcbx.place import placer as placer_module
        folder, project = copy_of_fixture("ways_real_all")
        lines = []
        with mock.patch.dict(os.environ, self.SWITCH), mock.patch.object(placer_module, "WAYS_HELD", "all"):
            placer = Placer(project, fixture_classes(), None, None, log=lines.append, work_dir=folder / "blocks")
            result = placer.run()
        held = [line for line in lines if "are held free in the router's fields" in line]
        self.assertTrue(held and held[0].startswith("U1_mcu: "), lines)
        self.assertFalse(any("while the nets that are laid first" in line or "are let go again" in line for line in lines), lines)
        self.assertEqual([entry["locked"] for entry in result.blocks], [True, True, True], lines)
        self.assertEqual(result.fan_out[0]["ways_held"], "all")

    def test_the_hold_is_put_into_the_fields_and_taken_out_again(self):
        """`_hold_ways` and `_let_ways_go` with a router that only keeps what it is given (no KiCad, no search): what the
        placer adds to the fields is what it takes out again - nothing else of theirs -, the router's indexes are
        built anew once, and "first" holds the ways of the block's own IC only."""
        from types import SimpleNamespace
        from unittest import mock
        from pcbx.place import loop as loop_module
        from pcbx.place import placer as placer_module
        model = self.on_the_board()
        _folder, project = copy_of_fixture("ways_fields")
        placer = Placer(project, fixture_classes(), None, None, route=False)
        placer.loop = SimpleNamespace(model=model, options=loop_module.Options(), rules=None)
        block = {"id": "U1_mcu", "anchor": "U1", "kind": "mcu", "parts": ["U1"]}
        placer._fan_out_first(block, placer.loop)
        ways = placer.ways["U1"]
        self.assertTrue(ways, "the controller of the fixture has no pin with a way out: the test says nothing")

        class Fields:
            def __init__(self, layers):
                self.layer_index = {name: number for number, name in enumerate(layers)}
                self.extras = [["a guarded spoke of the router's own", 0.1, "GND", 0, 0, None]]

            def add_extra(self, geometry, radius, net, lo, hi):
                self.extras.append([geometry, float(radius), net, int(lo), int(hi), None])

        def router():
            return SimpleNamespace(fields=Fields(model.board.copper_layers),
                                   group_of=lambda net, pad: {"items": [pad]})

        first = router()
        own_spoke = first.fields.extras[0]
        self.assertEqual(placer._hold_ways(first, model.board, block), len(ways))
        self.assertEqual(len(first.fields.extras), 1 + len(ways))
        self.assertEqual(sorted(entry[2] for entry in first.fields.extras[1:]), sorted(way["net"] for way in ways))
        with mock.patch("pcbx.route.ripup.refresh") as refresh:
            other = router()
            self.assertEqual(placer._let_ways_go(other), 0, "another router's fields hold none of them")
            refresh.assert_not_called()
            self.assertEqual(placer._let_ways_go(first), len(ways))
            refresh.assert_called_once_with(first)
            self.assertEqual(first.fields.extras, [own_spoke])
            self.assertIs(first.fields.extras[0], own_spoke)
            self.assertEqual(placer._let_ways_go(first), 0)           # nothing is let go twice
            refresh.assert_called_once_with(first)
        # "first": only in the router of the IC's own block; "all": in every block's; "none": in none
        later = {"id": "U2_ldo", "anchor": "U2", "kind": "ldo", "parts": ["U2"]}
        second = router()
        self.assertEqual(placer._hold_ways(second, model.board, later), 0)
        self.assertEqual(len(second.fields.extras), 1)
        with mock.patch.object(placer_module, "WAYS_HELD", "all"):
            self.assertEqual(placer._hold_ways(second, model.board, later), len(ways))
        with mock.patch.object(placer_module, "WAYS_HELD", "none"):
            third = router()
            self.assertEqual(placer._hold_ways(third, model.board, block), 0)
            self.assertEqual(len(third.fields.extras), 1)
        # a pin that is joined to something has no way to hold
        joined = SimpleNamespace(fields=Fields(model.board.copper_layers),
                                 group_of=lambda net, pad: {"items": [pad, "a track"]})
        self.assertEqual(placer._hold_ways(joined, model.board, block), 0)

    def test_an_error_in_the_switch_is_not_the_end_of_the_run(self):
        """The switch never costs a row its board: an error while the ways are looked for, held or let go (a footprint
        this code has not met, a field of the router that has changed) is logged, what was begun is taken back, and
        the block goes on as without the switch. No KiCad, no search."""
        from types import SimpleNamespace
        from unittest import mock
        from pcbx.place import loop as loop_module
        from pcbx.place import placer as placer_module
        model = self.on_the_board()
        _folder, project = copy_of_fixture("ways_guard")
        lines = []
        placer = Placer(project, fixture_classes(), None, None, route=False, log=lines.append)
        placer.loop = SimpleNamespace(model=model, options=loop_module.Options(), rules=None)
        block = {"id": "U1_mcu", "anchor": "U1", "kind": "mcu", "parts": ["U1"]}

        # (1) the ways cannot be found: none is kept, nothing of them is left in the model, the log says why
        with mock.patch.object(placer_module, "ways_out", side_effect=ValueError("a pad without a shape")):
            placer._fan_out_first(block, placer.loop)
        self.assertEqual(placer.ways, {})
        self.assertEqual([area for area in model.custom_keepouts if area.get("rule") == "L-703"], [])
        said = [line for line in lines if "fan-out first NOT MADE" in line]
        self.assertEqual(len(said), 1, lines)
        self.assertTrue(said[0].startswith("U1_mcu: ") and "ValueError: a pad without a shape" in said[0]
                        and said[0].endswith("placed as without the switch L-703"), said)

        # ... also when it breaks after a way is in the model already: that one is taken out again
        class Refusing(list):                                # the model's list of kept areas: it takes ONE way only
            def append(self, area):
                if any(entry.get("rule") == "L-703" for entry in self):
                    raise TypeError("a way the model does not take")
                super().append(area)

        model.custom_keepouts = Refusing(model.custom_keepouts)
        placer._fan_out_first(block, placer.loop)
        self.assertIn("TypeError: a way the model does not take", lines[-1])
        self.assertEqual(placer.ways, {})
        self.assertEqual([area for area in model.custom_keepouts if area.get("rule") == "L-703"], [])
        self.assertEqual([label for label in model.custom_exempt if label.startswith("the way out of ")], [])
        self.assertEqual(len([line for line in lines if "fan-out first NOT MADE" in line]), 2, lines)
        model.custom_keepouts = list(model.custom_keepouts)

        # (2) the hold breaks half way: what was put into the router's fields is taken out again, nothing is held
        placer._fan_out_first(block, placer.loop)
        ways = placer.ways["U1"]
        self.assertGreater(len(ways), 2, "the controller of the fixture has too few ways out: the test says nothing")

        class Fields:
            def __init__(self, layers, fail_at=None):
                self.layer_index = {name: number for number, name in enumerate(layers)}
                self.extras = [["a guarded spoke of the router's own", 0.1, "GND", 0, 0, None]]
                self.fail_at = fail_at

            def add_extra(self, geometry, radius, net, lo, hi):
                if self.fail_at is not None and len(self.extras) > self.fail_at:
                    raise RuntimeError("the fields take no more")
                self.extras.append([geometry, float(radius), net, int(lo), int(hi), None])

        broken = SimpleNamespace(fields=Fields(model.board.copper_layers, fail_at=2),
                                 group_of=lambda net, pad: {"items": [pad]})
        own_spoke = broken.fields.extras[0]
        with mock.patch("pcbx.route.ripup.refresh") as refresh:
            self.assertEqual(placer._hold_ways(broken, model.board, block), 0)
            refresh.assert_called_once_with(broken)
        self.assertEqual(broken.fields.extras, [own_spoke])
        self.assertIsNone(placer._held_in)
        self.assertTrue(any(line.startswith("U1_mcu: the ways out could NOT be held in the router's fields - RuntimeError: "
                                            "the fields take no more") for line in lines), lines)
        # a router without the fields this code knows: the same, and nothing to take out
        self.assertEqual(placer._hold_ways(SimpleNamespace(), model.board, block), 0)
        self.assertIsNone(placer._held_in)

        # (3) letting go breaks (the router's indexes cannot be built anew): said, and the placer holds nothing any more
        whole = SimpleNamespace(fields=Fields(model.board.copper_layers), group_of=lambda net, pad: {"items": [pad]})
        self.assertEqual(placer._hold_ways(whole, model.board, block), len(ways))
        with mock.patch("pcbx.route.ripup.refresh", side_effect=KeyError("layer")):
            placer._say_let_go(block, whole)
        self.assertIsNone(placer._held_in)
        self.assertTrue(any(line.startswith("U1_mcu: the ways could NOT be let go again - KeyError: ") for line in lines), lines)


class Watching(Placer):
    """The real placer, watched: before each block is routed, which anchors stand on a place that is only kept;
    afterwards, whether a piece of the block's copper ends on a pad of one of them."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.kept = {}                     # block id -> the anchors of later blocks that stood on a kept place
        self.on_kept = []                  # (block id, reference of the kept anchor, piece of copper)

    def _route_now(self, block, loop):
        waiting = sorted(set(loop.reserved) - set(block["parts"]))
        pads = [(ref, pad.polygon().buffer(0.01)) for ref in waiting for pad in loop.model.parts[ref].fp.pads if pad.copper_layers]
        done = super()._route_now(block, loop)
        self.kept.setdefault(block["id"], waiting)
        for piece in done.copper:
            ends = [piece["start"], piece["end"]] if piece["kind"] == "track" else [piece["at"]]
            for ref, shape in pads:
                if any(shape.contains(Point(end)) for end in ends):
                    self.on_kept.append((block["id"], ref, piece))
        return done


class TestKeptAnchors(unittest.TestCase):
    """CASE-077: an anchor of a block to come stands on a place the floor plan only KEEPS for it. Copper laid to its
    pads would be left behind when it takes another place at its own turn (public_rp2040_minimal: a +3V3 track to
    the regulator's kept place, joined to nothing afterwards; the next block's router stopped on it)."""

    def test_no_copper_is_laid_to_an_anchor_whose_place_is_only_kept(self):
        from pcbx.place.loop import Options
        folder, project = copy_of_fixture("kept")
        lines = []
        placer = Watching(project, fixture_classes(), None, None, log=lines.append, work_dir=folder / "blocks",
                          options=Options(floorplan_min_mm2=0.0))        # every anchor gets a kept place first
        result = placer.run()
        self.assertTrue(any(line.startswith("floor plan: a place is kept for") for line in lines), lines)
        self.assertEqual(placer.kept.get("U1_mcu"), ["Q1", "U2"], "the test tests nothing: no anchor stood on a kept place")
        self.assertEqual(placer.on_kept, [])
        # ... and the nets to them were not forgotten: the block of each anchor made them at its own turn
        board = placer.loop.model.board
        self.assertEqual([entry["locked"] for entry in result.blocks], [True, True, True], lines)
        laid = [item for item in list(board.tracks) + list(board.vias)]
        self.assertEqual(Placer._orphans(board, laid), [])

    def test_copper_that_joins_no_pad_is_found(self):
        board = Project.open(FIXTURE).board()
        pad = board.pad("J1.2")
        x, y = pad.pos
        joined = [board.add_track(pad.net, "F.Cu", (x, y), (x + 2.0, y), 0.2),
                  board.add_track(pad.net, "F.Cu", (x + 2.0, y), (x + 2.0, y + 3.0), 0.2)]
        via = board.add_via(pad.net, (x + 2.0, y + 3.0), 0.6, 0.3)
        alone = [board.add_track(pad.net, "F.Cu", (x + 20.0, y), (x + 24.0, y), 0.2),
                 board.add_track(pad.net, "B.Cu", (x + 20.0, y + 5.0), (x + 22.0, y + 5.0), 0.2)]
        alone_via = board.add_via(pad.net, (x + 22.0, y + 5.0), 0.6, 0.3)
        items = joined + [via] + alone + [alone_via]
        self.assertEqual(sorted(item.uuid for item in Placer._orphans(board, items)),
                         sorted(item.uuid for item in alone + [alone_via]))
        self.assertEqual(Placer._orphans(board, joined + [via]), [])
        # only what is asked about is named: the others of a piece without a pad are not ours to take
        self.assertEqual([item.uuid for item in Placer._orphans(board, alone[:1])], [alone[0].uuid])


class TestLeaving(unittest.TestCase):
    """HR-METHOD-06: pcbx.escape.Escape.leaving - a via site within 1.6 mm or a free lane, else the pad is boxed in."""

    def test_a_pad_with_room_leaves_and_a_pad_in_a_ring_of_foreign_copper_does_not(self):
        board = Project.open(FIXTURE).board()
        pad = board.pad("J1.2")
        free = Escape(board, fixture_classes(), nets=[]).leaving([pad])
        self.assertEqual(len(free), 1)
        self.assertTrue(free[0]["ok"], free)
        self.assertTrue(free[0]["escape_lane"] or free[0]["via_site_distance_mm"] is not None)
        x, y = pad.pos
        half = max(pad.w, pad.h) / 2.0 + 0.45
        corners = [(x - half, y - half), (x + half, y - half), (x + half, y + half), (x - half, y + half)]
        for start, end in zip(corners, corners[1:] + corners[:1]):
            board.add_track("/SW", "F.Cu", start, end, 0.2)
        boxed = Escape(board, fixture_classes(), nets=[]).leaving([pad])
        self.assertFalse(boxed[0]["ok"], boxed)
        self.assertFalse(boxed[0]["escape_lane"])
        self.assertLess(boxed[0]["reach_mm"], 3.0)


class TestViaInPad(unittest.TestCase):
    """HR-MFG-03 in the placement: a part is not put with an SMD pad on a via that stands."""

    def test_a_pad_on_the_hole_of_a_via_of_its_own_net(self):
        project = Project.open(FIXTURE)
        model = Model.open(project, fixture_classes())
        self.assertFalse(model.via_in_pad)
        self.assertTrue(legal.check(model, "C1", 130.0, 120.0, 0.0, "F").ok)
        model.move("C1", 130.0, 120.0, 0.0, "F")
        pad = model.parts["C1"].fp.pad("1")
        model.board.add_via(pad.net, pad.pos, 0.6, 0.3)
        model.touch()
        verdict = legal.check(model, "C1")
        self.assertFalse(verdict.ok)
        self.assertEqual(verdict.kinds(), ["hole_copper"])
        self.assertEqual(verdict.drc, [], "KiCad has no finding for a via in a pad of its own net")
        self.assertIn("HR-MFG-03", verdict.text())
        self.assertTrue(legal.check(model, "C1", 133.0, 120.0, 0.0, "F").ok)
        allowed = Model(model.board, rules=project.rules(), severities=project.pro.severities, classes=fixture_classes(),
                        via_in_pad=True)
        self.assertTrue(legal.check(allowed, "C1").ok)


def with_a_silkscreen_text(severity: str):
    """The fixture's board with one text of the board on the front silkscreen, and severities that count a part on
    it as `severity` -> Model (the board is no file: the text counts with the box that holds it)."""
    project = Project.open(FIXTURE)
    text = FIXTURE.read_text(encoding="utf-8")
    cut = text.rstrip().rfind(")")
    drawing = ('\t(gr_text "PIN 1"\n\t\t(at 130 120 0)\n\t\t(layer "F.SilkS")\n\t\t(uuid "5e0f0a52-1111-4222-8333-444455556666")\n'
               '\t\t(effects\n\t\t\t(font\n\t\t\t\t(size 1 1)\n\t\t\t\t(thickness 0.15)\n\t\t\t)\n\t\t)\n\t)\n')
    from pcbx import sexpr
    board = Board.from_document(sexpr.loads(text[:cut] + drawing + text[cut:]))
    severities = dict(project.pro.severities or {})
    severities.update({"silk_overlap": severity, "silk_over_copper": severity})
    return Model(board, rules=project.rules(), severities=severities, classes=fixture_classes())


class TestSilkscreenOfTheBoard(unittest.TestCase):
    def test_a_part_keeps_off_a_text_of_the_board_where_the_project_counts_it_as_an_error(self):
        model = with_a_silkscreen_text("error")
        self.assertEqual(model.silk_judged, ["silk_overlap", "silk_over_copper"])
        self.assertEqual(len(model.silk_drawings), 1)
        drawing = model.silk_drawings[0]
        self.assertEqual((drawing["side"], drawing["exact"]), ("F", False))
        self.assertTrue(drawing["shape"].contains(Point(130.0, 120.0)))
        verdict = legal.check(model, "C1", 130.0, 120.0, 0.0, "F")
        self.assertFalse(verdict.ok)
        self.assertEqual(verdict.kinds(), ["silk"])
        self.assertEqual(verdict.drc, [], "the box bounds the letters: no finding of KiCad is claimed")
        self.assertIn("silkscreen text 'PIN 1'", verdict.text())
        self.assertIn("pad opening", verdict.text())
        self.assertTrue(legal.check(model, "C1", 130.0, 126.0, 0.0, "F").ok)
        many = legal.check_many(model, "C1", [130.0, 130.0, 138.0], [120.0, 126.0, 120.0], 0.0, "F")
        self.assertEqual(list(many.ok), [False, True, True])
        self.assertEqual(many.counts().get("silk"), 1)

    def test_a_project_that_counts_it_as_a_warning_keeps_the_model_it_had(self):
        for severity in ("warning", "ignore"):
            model = with_a_silkscreen_text(severity)
            self.assertEqual((model.silk_judged, model.silk_drawings), ([], []))
            self.assertTrue(legal.check(model, "C1", 130.0, 120.0, 0.0, "F").ok)
        self.assertEqual(silk_drawings(Project.open(FIXTURE).board()), [])

    def test_a_frame_is_kept_clear_with_its_stroke_and_a_filled_shape_with_its_area(self):
        project = Project.open(FIXTURE)
        text = FIXTURE.read_text(encoding="utf-8")
        cut = text.rstrip().rfind(")")
        frame = ('\t(gr_rect\n\t\t(start 125 115)\n\t\t(end 135 125)\n\t\t(stroke\n\t\t\t(width 0.15)\n\t\t\t(type default)\n\t\t)\n'
                 '\t\t(fill no)\n\t\t(layer "F.SilkS")\n\t\t(uuid "5e0f0a52-1111-4222-8333-444455557777")\n\t)\n')
        from pcbx import sexpr
        severities = dict(project.pro.severities or {})
        severities.update({"silk_overlap": "error"})
        board = Board.from_document(sexpr.loads(text[:cut] + frame + text[cut:]))
        model = Model(board, rules=project.rules(), severities=severities, classes=fixture_classes())
        self.assertEqual(len(model.silk_drawings), 1)
        self.assertTrue(legal.check(model, "C1", 130.0, 120.0, 0.0, "F").ok, "a part stands inside a drawn frame")
        pad = model.parts["C1"].fp.pad("1")
        offset = pad.pos[0] - model.parts["C1"].fp.x          # the pad's opening goes on the frame's left line
        self.assertEqual(legal.check(model, "C1", 125.0 - offset, 120.0, 0.0, "F").kinds(), ["silk"])
        board = Board.from_document(sexpr.loads(text[:cut] + frame.replace("(fill no)", "(fill yes)") + text[cut:]))
        model = Model(board, rules=project.rules(), severities=severities, classes=fixture_classes())
        self.assertEqual(legal.check(model, "C1", 130.0, 120.0, 0.0, "F").kinds(), ["silk"])


SILK_LINE = ('\t\t(fp_line\n\t\t\t(start -0.9 {y})\n\t\t\t(end 0.9 {y})\n\t\t\t(stroke\n\t\t\t\t(width 0.12)\n\t\t\t\t(type solid)\n\t\t\t)\n'
             '\t\t\t(layer "F.SilkS")\n\t\t\t(uuid "{uuid}")\n\t\t)\n')


def with_drawn_silkscreen(severity: str = "error", clearance: float = 0.15):
    """The fixture's board with two lines on the front silkscreen of C1 and of C2 (0.7 mm above and below the
    part's middle: outside its pads), in a project that counts silkscreen findings as `severity` and asks
    `clearance` mm between silkscreen items -> Model."""
    from pcbx import sexpr
    project = Project.open(FIXTURE)
    text = FIXTURE.read_text(encoding="utf-8")
    for number, ref in enumerate(("C1", "C2")):
        at = text.index(f'(property "Reference" "{ref}"')
        pad = text.index("\t\t(pad ", at)
        lines = "".join(SILK_LINE.format(y=y, uuid=f"5e0f0a52-2222-4222-8333-00000000{number}{index}00")
                        for index, y in enumerate((-0.7, 0.7)))
        text = text[:pad] + lines + text[pad:]
    board = Board.from_document(sexpr.loads(text))
    severities = dict(project.pro.severities or {})
    severities.update({"silk_overlap": severity, "silk_over_copper": severity, "silk_edge_clearance": severity})
    rules = project.rules()
    rules.minima["min_silk_clearance"] = clearance
    return Model(board, rules=rules, severities=severities, classes=fixture_classes())


class TestSilkscreenClearanceToTheBoard(unittest.TestCase):
    """The drawn silkscreen of a part keeps the project's silk clearance to what the BOARD draws on the silkscreen
    (B-506, found on esc_rev1: the outline of a capacitor 0.062 mm from the letter 'V' of a pin label, 0.150 mm
    asked - KiCad's `silk_overlap`, the one type that refused that placement)."""

    @staticmethod
    def model_with_a_frame(severity: str = "error", clearance: float = 0.15):
        from pcbx import sexpr
        project = Project.open(FIXTURE)
        text = FIXTURE.read_text(encoding="utf-8")
        at = text.index('(property "Reference" "C1"')
        pad = text.index("\t\t(pad ", at)
        lines = "".join(SILK_LINE.format(y=y, uuid=f"5e0f0a52-3333-4222-8333-0000000000{index}0")
                        for index, y in enumerate((-0.7, 0.7)))
        text = text[:pad] + lines + text[pad:]
        cut = text.rstrip().rfind(")")
        frame = ('\t(gr_rect\n\t\t(start 125 115)\n\t\t(end 135 125)\n\t\t(stroke\n\t\t\t(width 0.15)\n\t\t\t(type default)\n\t\t)\n'
                 '\t\t(fill no)\n\t\t(layer "F.SilkS")\n\t\t(uuid "5e0f0a52-1111-4222-8333-444455558888")\n\t)\n')
        board = Board.from_document(sexpr.loads(text[:cut] + frame + text[cut:]))
        severities = dict(project.pro.severities or {})
        severities.update({"silk_overlap": severity, "silk_over_copper": severity, "silk_edge_clearance": severity})
        rules = project.rules()
        rules.minima["min_silk_clearance"] = clearance
        return Model(board, rules=rules, severities=severities, classes=fixture_classes())

    def test_an_outline_keeps_the_silk_clearance_to_a_line_of_the_board(self):
        model = self.model_with_a_frame()
        # the upper line of C1 lies 0.7 mm above its middle and is 0.12 mm wide; the frame's upper line is drawn at
        # y = 115 with a stroke of 0.15 mm: its lower edge is at 115.075
        def at(gap: float) -> float:
            return 115.075 + gap + 0.06 + 0.7
        near = legal.check(model, "C1", 130.0, at(0.10), 0.0, "F")
        self.assertEqual(near.kinds(), ["silk"], near.text())
        self.assertEqual(near.drc, ["silk_overlap"])
        reason = near.blocking[0]
        self.assertAlmostEqual(reason.value, 0.10, places=3)
        self.assertAlmostEqual(reason.limit, 0.15, places=6)
        self.assertIn("silkscreen drawing of the board", reason.text)
        self.assertTrue(legal.check(model, "C1", 130.0, at(0.16), 0.0, "F").ok)
        many = legal.check_many(model, "C1", [130.0, 130.0, 130.0], [at(0.10), at(0.16), 120.0], 0.0, "F")
        self.assertEqual(list(many.ok), [False, True, True])
        # a project that asks for no silk clearance: an outline beside the line is no finding
        loose = self.model_with_a_frame(clearance=0.0)
        self.assertTrue(legal.check(loose, "C1", 130.0, at(0.02), 0.0, "F").ok)
        # ... and one that does not count the type at all is not tested
        self.assertTrue(legal.check(self.model_with_a_frame("warning"), "C1", 130.0, at(0.02), 0.0, "F").ok)


class TestSilkscreenBetweenParts(unittest.TestCase):
    """The drawn silkscreen of a part against other parts and the board edge - only where the project counts it."""

    def test_outline_to_outline_keeps_the_projects_silk_clearance(self):
        model = with_drawn_silkscreen("error", 0.15)
        self.assertEqual(model.silk_rules, ["silk_overlap", "silk_over_copper", "silk_edge_clearance"])
        self.assertEqual(model.silk_clearance, 0.15)
        model.move("C1", 130.0, 120.0, 0.0, "F")
        # C2 below C1: its upper line 0.7 above its middle, C1's lower line 0.7 below; the lines are 0.12 wide
        near = legal.check(model, "C2", 130.0, 120.0 + 1.4 + 0.12 + 0.10, 0.0, "F")
        self.assertEqual(near.kinds(), ["silk"], near.text())
        self.assertEqual(near.drc, ["silk_overlap"])
        reason = near.blocking[0]
        self.assertAlmostEqual(reason.value, 0.10, places=3)
        self.assertAlmostEqual(reason.limit, 0.15, places=6)
        self.assertIn("the drawn silkscreen of C1", reason.text)
        self.assertTrue(legal.check(model, "C2", 130.0, 120.0 + 1.4 + 0.12 + 0.16, 0.0, "F").ok)
        many = legal.check_many(model, "C2", [130.0, 130.0], [121.62, 121.68], 0.0, "F")
        self.assertEqual(list(many.ok), [False, True])
        self.assertEqual(many.counts().get("silk"), 1)

    def test_outline_on_a_pad_opening_and_a_pad_opening_on_an_outline(self):
        model = with_drawn_silkscreen("error", 0.0)
        model.move("C1", 130.0, 120.0, 0.0, "F")
        pad = model.parts["C1"].fp.pad("1")
        # the upper line of C2 (0.7 mm above its middle) through pad 1 of C1
        on_pad = legal.check(model, "C2", pad.pos[0], pad.pos[1] + 0.7, 0.0, "F")
        self.assertIn("silk", on_pad.kinds())
        self.assertIn("silk_over_copper", on_pad.drc)
        self.assertTrue(any("lies on the opening of pad C1.1" in reason.text for reason in on_pad.blocking), on_pad.text(12))
        # ... and the other way round: pad 1 of C2 on the lower line of C1 (0.7 mm below its middle)
        offset = model.parts["C2"].fp.pad("1").pos[0] - model.parts["C2"].fp.x
        on_line = legal.check(model, "C2", 130.0 - offset, 120.7, 0.0, "F")
        self.assertIn("silk_over_copper", on_line.drc)
        self.assertTrue(any("a pad opening of the part lies on the drawn silkscreen of C1" in reason.text
                            for reason in on_line.blocking), on_line.text(12))
        # with no silk clearance asked, two outlines that do not touch are no finding
        self.assertNotIn("silk", legal.check(model, "C2", 130.0, 120.0 + 1.4 + 0.12 + 0.05, 0.0, "F").kinds())

    def test_outline_at_the_board_edge(self):
        model = with_drawn_silkscreen("error", 0.15)
        x0, y0, x1, y1 = model.outline.bounds
        middle = (x0 + x1) / 2.0
        # the upper line of C1 (0.7 above its middle, 0.06 half width) 0.10 mm from the upper edge: too near
        near = legal.check(model, "C1", middle, y0 + 0.7 + 0.06 + 0.10, 0.0, "F")
        self.assertIn("silk", near.kinds(), near.text(9))
        self.assertIn("silk_edge_clearance", near.drc)
        clear = legal.check(model, "C1", middle, y0 + 0.7 + 0.06 + 0.20, 0.0, "F")
        self.assertNotIn("silk", clear.kinds(), clear.text(9))

    def test_a_project_that_does_not_count_it_is_not_tested(self):
        for severity in ("warning", "ignore"):
            model = with_drawn_silkscreen(severity, 0.15)
            self.assertEqual(model.silk_rules, [])
            model.move("C1", 130.0, 120.0, 0.0, "F")
            self.assertTrue(legal.check(model, "C2", 130.0, 121.62, 0.0, "F").ok)
            self.assertEqual(model.scene().silk["F"].geoms.size, 0)
        plain = Model.open(Project.open(FIXTURE), fixture_classes())
        self.assertEqual((plain.silk_rules, plain.silk_drawings), ([], []))


@unittest.skipIf(QUICK, "KiCad's DRC on six benchmark boards")
class TestSilkscreenAgainstKiCad(unittest.TestCase):
    """The silkscreen rule on the designers' own layouts of the place rows whose project counts silk findings as
    errors: the model refuses no part where the designer has it, and KiCad names no movable part there in a silk
    finding without a text. (The other direction was measured on the first placement of esc_rev1 that the judge
    refused: KiCad's seven findings - the outline of Q10 at the edge, a polygon of U8 on a pad of R15, the outlines
    of C15 and L2 0.075 mm apart - are the five parts the model refuses there, with the same 0.075 mm;
    tmp/builder-c/silk_catch.py, judged_findings.py.)"""

    BOARDS = ("ecc83_tube_amp", "public_rp2040_minimal", "pic_programmer", "esc_rev1", "complex_hierarchy", "video_4layer")
    TEXTS = ("Reference field", "Value field", "Footprint text", "PCB text", "Text box", "Field ")

    def test_no_human_position_is_refused_and_kicad_names_none(self):
        manifest = json.loads((ROOT / "bench" / "manifest.json").read_text(encoding="utf-8"))
        parts = 0
        for name in self.BOARDS:
            with self.subTest(board=name):
                row = next(row for row in manifest["rows"] if row["board"] == name and row["stage"] == "place")
                project = Project.open(ROOT / row["reference"])
                model = Model.open(project)
                self.assertTrue(model.silk_rules, f"{name} does not count silkscreen findings as errors any more")
                movable = set(model.movable)
                parts += len(movable)
                refused = {ref: legal.check(model, ref).text() for ref in model.movable
                           if "silk" in legal.check(model, ref).kinds()}
                self.assertEqual(refused, {})
                report = kicad.drc(ROOT / row["reference"], parity=False)
                owner = mend.owners(model.board)
                named = set()
                for entry in mend.errors_of(report):
                    if entry["type"] not in ("silk_overlap", "silk_over_copper", "silk_edge_clearance"):
                        continue
                    described = [str(item.get("description")) for item in entry.get("items") or []]
                    if any(text.startswith(self.TEXTS) for text in described):
                        continue
                    named |= {owner.get(str(item.get("uuid"))) for item in entry.get("items") or []} & movable
                self.assertEqual(sorted(named), [])
        self.assertEqual(parts, 421)


class TestFindings(unittest.TestCase):
    """pcbx.place.mend.new_findings: what HR-OUT-03 counts, finding by finding."""

    @staticmethod
    def entry(kind, *uuids, severity="error", excluded=False):
        return {"type": kind, "severity": severity, "excluded": excluded, "description": kind,
                "items": [{"uuid": uuid, "description": uuid, "pos": {"x": 1.0, "y": 2.0}} for uuid in uuids]}

    def test_only_the_findings_the_input_does_not_have_of_the_types_that_rose(self):
        e = self.entry
        before = {"violations": [e("silk_overlap", "a", "b"), e("clearance", "c", "d"), e("starved_thermal", "z", "p1")]}
        after = {"violations": [e("silk_overlap", "b", "a"), e("silk_overlap", "a", "x"), e("clearance", "c", "y"),
                                e("starved_thermal", "z", "p1"), e("starved_thermal", "z", "p2"),
                                e("track_dangling", "t", severity="warning"), e("hole_clearance", "h", excluded=True)]}
        fresh = mend.new_findings(before, after)
        self.assertEqual(sorted(mend.key_of(entry) for entry in fresh),
                         [("silk_overlap", "a", "x"), ("starved_thermal", "p2", "z")])
        self.assertEqual(mend.new_findings(after, after), [])
        self.assertEqual(mend.position_of(fresh[0]), (1.0, 2.0))

    def test_the_part_a_finding_is_about(self):
        model = Model.open(Project.open(FIXTURE), fixture_classes())
        model.move("C1", 130.0, 120.0, 0.0, "F")
        board = model.board
        owner = str(board.fp("C1").pads[0].node.value("uuid"))
        named = {"type": "x", "items": [{"uuid": owner, "pos": {"x": 0.0, "y": 0.0}}]}
        self.assertEqual(mend.part_of(board, named, ["C1", "C2"]), "C1")
        self.assertIsNone(mend.part_of(board, named, ["C2"]))
        near = {"type": "x", "items": [{"uuid": "no-such-item", "pos": {"x": 130.3, "y": 120.2}}]}
        self.assertEqual(mend.part_of(board, near, ["C1", "C2"]), "C1")
        far = {"type": "x", "items": [{"uuid": "no-such-item", "pos": {"x": 150.0, "y": 135.0}}]}
        self.assertIsNone(mend.part_of(board, far, ["C1", "C2"]))


@unittest.skipUnless(RP2040_ROUTE.is_file(), "the benchmark boards are not there")
class TestManualSpokes(unittest.TestCase):
    """pcbx.place.mend.Spokes on the designer's own placement of public_rp2040_minimal, stripped of its tracks: the
    six starved thermal reliefs KiCad reports there (bench/manifest.json: errors_filled of the route row) are what
    every placement of that board starts with - a QFN supply pin in a pour of its net has one way out."""

    @classmethod
    def setUpClass(cls):
        cls.before_hash = sha(RP2040_ROUTE)
        cls.folder = fresh("spokes")
        cls.project = Project.open(RP2040_ROUTE).copy_to(cls.folder / "copy")
        board = cls.project.board()
        board.seed_uuids("test-placer-spokes")
        filled_path = filled_copy(board, cls.project, cls.folder / "filled")          # under the project's rules
        cls.report = kicad.drc(filled_path, parity=False)
        cls.filled = Board.load(filled_path)
        cls.spokes = mend.Spokes(cls.filled, Rules(cls.filled, cls.project.pro, cls.project.dru))
        cls.starved = [entry for entry in mend.errors_of(cls.report) if entry["type"] == "starved_thermal"]
        cls.done = {}
        served = set()
        for entry in cls.starved:
            pad, layer, zone = mend.starved_pad(entry, cls.spokes.pads, cls.filled)
            if pad.name in served:
                continue
            found = cls.spokes.mend(pad, layer, zone)
            cls.done[pad.name] = found
            if found is None:
                continue
            served.update({pad.name, found["to"]})
            for piece in found["pieces"]:
                board.add_track(piece["net"], piece["layer"], piece["start"], piece["end"], piece["width"])
        cls.mended_path = filled_copy(board, cls.project, cls.folder / "mended")
        cls.after = kicad.drc(cls.mended_path, parity=False)

    def test_the_placement_alone_starves_six_pads(self):
        manifest = json.loads((ROOT / "bench" / "manifest.json").read_text(encoding="utf-8"))
        row = next(row for row in manifest["rows"] if row["id"] == "public_rp2040_minimal.route")
        self.assertEqual(len(self.starved), row["errors_filled"]["starved_thermal"])
        self.assertEqual(len(self.starved), 6)
        pads = [mend.starved_pad(entry, self.spokes.pads, self.filled) for entry in self.starved]
        self.assertTrue(all(pad is not None and layer == "F.Cu" and zone for pad, layer, zone in pads))
        self.assertEqual(sum(1 for pad, _layer, _zone in pads if pad.fp.ref == "U3"), 4, "the pins of the QFN")

    def test_every_one_of_them_gets_a_spoke_that_the_exact_check_passes(self):
        self.assertEqual([name for name, found in self.done.items() if found is None], [])
        for name, found in self.done.items():
            self.assertIn(found["how"], ("to a pad", "own spoke", "along the pour's spoke"))
            self.assertTrue(1 <= len(found["pieces"]) <= 2)
            first = found["pieces"][0]
            pad = self.filled.pad(name)
            self.assertLess(Point(first["start"]).distance(Point(pad.pos)), 1e-6, "the track leaves the pad at its centre")
            self.assertEqual(first["net"], pad.net)
            self.assertLessEqual(first["width"], max(min(pad.w, pad.h), 0.15) + 1e-9)

    def test_kicad_counts_none_of_them_afterwards_and_no_finding_is_added(self):
        before = Counter(entry["type"] for entry in mend.errors_of(self.report))
        after = Counter(entry["type"] for entry in mend.errors_of(self.after))
        self.assertEqual(after.get("starved_thermal", 0), 0, [entry.get("items") for entry in mend.errors_of(self.after)
                                                              if entry["type"] == "starved_thermal"])
        self.assertEqual({kind: (before.get(kind, 0), count) for kind, count in after.items() if count > before.get(kind, 0)}, {})
        self.assertEqual(mend.new_findings(self.report, self.after), [])
        self.assertLessEqual(len(self.after.get("unconnected_items") or []), len(self.report.get("unconnected_items") or []))

    def test_the_benchmark_board_is_not_written(self):
        self.assertEqual(sha(RP2040_ROUTE), self.before_hash)


class TestTheCopyABlockIsRoutedOn(unittest.TestCase):
    """pcbx.place.placer.filled_copy: the board with the model's moves, filled by KiCad as the JUDGE will fill it - the
    project's rules, and the pads where they stand now. (Board.save(fill=True) gives neither: its docstring says what
    was measured on esc_rev1.place - the router of a block saw no pour on the back side and laid tracks through the
    thermal spokes there.)"""

    EDGE_MM = 1.0                              # what this project asks between copper and the board edge (KiCad: 0.5)

    def setUp(self):
        self.folder = fresh("filled_copy")
        source = Project.open(SMALL)
        board = Board.load(SMALL)
        # a ground pour on both sides over the right part of the board, 0.6 mm inside the edge; on the front X1 and
        # NT1 join it where they stand - on the back no pad does
        board.add_zone("GND", ["F.Cu", "B.Cu"], [(116.0, 100.6), (139.4, 100.6), (139.4, 129.4), (116.0, 129.4)],
                       clearance=0.3, min_thickness=0.25, connect_pads="", thermal_gap=0.5, thermal_bridge_width=0.5)
        kicad.copy_project_context(source.dir, self.folder / "copy", source.name)
        project_file = self.folder / "copy" / SMALL.with_suffix(".kicad_pro").name
        settings = json.loads(project_file.read_text(encoding="utf-8"))
        self.assertEqual(settings["board"]["design_settings"]["rules"]["min_copper_edge_clearance"], 0.5)
        settings["board"]["design_settings"]["rules"]["min_copper_edge_clearance"] = self.EDGE_MM
        project_file.write_text(json.dumps(settings, indent=2), encoding="utf-8")
        self.project = Project.open(board.save(self.folder / "copy" / SMALL.name))
        self.board = self.project.board(reload=True)
        # C1 goes to the back side: its ground pad is the only pad the pour joins there
        self.board.move_footprint("C1", 130.0, 115.0, 0.0, "B")
        self.assertTrue(self.board.pending_moves())

    def tearDown(self):
        shutil.rmtree(self.folder, ignore_errors=True)

    def measure(self, path: Path) -> dict:
        from shapely.geometry import box
        board = Board.load(path)
        zone = next(zone for zone in board.copper_zones if zone.net == "GND")
        pad = board.pad("C1.2")
        edge = box(100.0, 100.0, 140.0, 130.0).exterior
        back, front = zone.fill("B.Cu"), zone.fill("F.Cu")
        return {"pad on": list(pad.copper_layers),
                "back": 0.0 if back is None else round(back.area, 1),
                "joined": bool(back is not None and not back.is_empty and back.intersects(pad.polygon("B.Cu"))),
                "to the edge": round(front.distance(edge), 3)}

    def test_the_pour_joins_a_part_that_was_moved_and_the_projects_rules_hold(self):
        path = filled_copy(self.board, self.project, self.folder / "filled")
        self.assertEqual(path, self.folder / "filled" / SMALL.name)
        self.assertTrue((self.folder / "filled" / SMALL.with_suffix(".kicad_pro").name).is_file())
        found = self.measure(path)
        self.assertEqual(found["pad on"], ["B.Cu"], "KiCad did not move the part to the back side")
        self.assertGreater(found["back"], 400.0, f"no pour on the back side: {found}")
        self.assertTrue(found["joined"], f"the pour on the back side does not join the pad that was moved into it: {found}")
        self.assertAlmostEqual(found["to the edge"], self.EDGE_MM, delta=0.02,
                               msg=f"the fill does not keep the PROJECT's distance to the board edge: {found}")
        # the same again from the file KiCad wrote, loaded afresh: nothing changes (it IS the judge's fill)
        again = self.folder / "again" / SMALL.name
        kicad.copy_project_context(self.project.dir, again.parent, self.project.name)
        kicad.refill_zones(path, again)
        self.assertEqual(self.measure(again), found)
        # the board of the model is not written, and it still holds its move
        self.assertTrue(self.board.pending_moves())

    def test_a_block_is_filled_under_the_rules_of_the_input_not_of_the_working_copy(self):
        """The judge fills under the INPUT's rules; the working copy of a run carries the rules pcbx derived
        (pcbx.rules.emit) - here one the input does not have: 2.0 mm between copper and the board edge."""
        import types
        from shapely.geometry import box
        working = Project.open(self.project.pcb_path).copy_to(self.folder / "working")
        project_file = working.pcb_path.with_suffix(".kicad_pro")
        settings = json.loads(project_file.read_text(encoding="utf-8"))
        settings["board"]["design_settings"]["rules"]["min_copper_edge_clearance"] = 2.0
        project_file.write_text(json.dumps(settings, indent=2), encoding="utf-8")
        working = Project.open(working.pcb_path)
        loop = types.SimpleNamespace(model=types.SimpleNamespace(board=self.board))
        edge = box(100.0, 100.0, 140.0, 130.0).exterior
        found = {}
        for name, fills_as in (("as the input", self.project), ("as the working copy", None)):
            placer = Placer(working, {}, None, None, work_dir=self.folder / name.replace(" ", "_"), fills_as=fills_as)
            board = placer._filled({"id": "one block"}, loop)
            zone = next(zone for zone in board.copper_zones if zone.net == "GND")
            found[name] = round(zone.fill("F.Cu").distance(edge), 2)
            self.assertGreater(placer.fill_seconds, 0.0)
        self.assertEqual(found, {"as the input": self.EDGE_MM, "as the working copy": 2.0})


class TestSilkscreenStep(unittest.TestCase):
    """pcbx.place.silk.hide and judged."""

    def test_hide_writes_what_kicad_reads_as_a_hidden_text(self):
        folder = fresh("hide")
        board = Project.open(FIXTURE).board()
        texts = silk._texts(board)
        uuid, (fp, node, what) = next((uuid, found) for uuid, found in texts.items() if found[2] == "reference" and found[0].ref == "C1")
        self.assertTrue(silk.hide(board, node))
        self.assertFalse(silk.hide(board, node), "hidden twice")
        path = board.save(folder / FIXTURE.name, apply_moves=False)
        again = Board.load(path)
        _fp, node_again, _what = silk._texts(again)[uuid]
        self.assertEqual(str(node_again.child("hide").value()), "yes")
        others = [found for other, found in silk._texts(again).items() if other != uuid and found[2] == "reference"]
        self.assertTrue(all(found[1].child("hide") is None or str(found[1].child("hide").value()) != "yes" for found in others))

    def test_judged_follows_the_project(self):
        project = Project.open(FIXTURE)
        self.assertEqual(silk.judged(project), [], "the fixture ignores silkscreen findings")
        report = {"violations": [{"type": "silk_overlap", "severity": "error", "items": [{"uuid": "b"}, {"uuid": "a"}]},
                                 {"type": "silk_overlap", "severity": "warning", "items": []},
                                 {"type": "clearance", "severity": "error", "items": []}]}
        found = silk.findings(report)
        self.assertEqual(len(found), 1)
        self.assertEqual(silk.key_of(found[0]), ("silk_overlap", "a", "b"))


class TestClosedPoses(unittest.TestCase):
    """pcbx.place.poses and the model: a pose in which KiCad's library comparison would add a finding is closed."""

    def test_a_closed_pose_is_refused_and_the_other_poses_are_not(self):
        project = Project.open(FIXTURE)
        model = Model(project.board(), rules=project.rules(), severities=project.pro.severities, classes=fixture_classes(),
                      closed_poses={"C1": [["F", 90.0], ["F", -90.0]]})
        self.assertEqual(model.closed_poses, {"C1": {("F", 90), ("F", -90)}})
        for rot in (90.0, -90.0, 270.0):
            verdict = legal.check(model, "C1", 130.0, 120.0, rot, "F")
            self.assertEqual(verdict.kinds(), ["library"], (rot, verdict.text()))
            self.assertEqual(verdict.drc, ["lib_footprint_mismatch"])
            self.assertIn("N-027", verdict.text())
        for rot, side in ((0.0, "F"), (180.0, "F"), (90.0, "B")):
            self.assertTrue(legal.check(model, "C1", 130.0, 120.0, rot, side).ok, (rot, side))
        self.assertTrue(legal.check(model, "C2", 135.0, 120.0, 90.0, "F").ok, "another part is not meant")
        many = legal.check_many(model, "C1", [130.0, 132.0, 134.0], [120.0, 120.0, 120.0], 90.0, "F")
        self.assertEqual((list(many.ok), many.counts()), ([False, False, False], {"legal": 0, "library": 3}))

    def test_kicad_is_not_asked_where_the_project_does_not_count_it(self):
        from pcbx.place import poses
        project = Project.open(FIXTURE)
        self.assertFalse(poses.judged(project))
        self.assertEqual(poses.closed_poses(project), {})
        self.assertEqual(Model.open(project, fixture_classes()).closed_poses, {})
        report = {"violations": [
            {"type": "lib_footprint_mismatch", "severity": "error", "items": [{"description": "Footprint Q2"}]},
            {"type": "lib_footprint_mismatch", "severity": "error", "items": [{"description": "Footprint D4"}]},
            {"type": "lib_footprint_mismatch", "severity": "warning", "items": [{"description": "Footprint R1"}]},
            {"type": "clearance", "severity": "error", "items": [{"description": "Footprint C9"}]}]}
        self.assertEqual(poses._named(report), ["D4", "Q2"])

    @unittest.skipIf(QUICK, "nine KiCad jobs on esc_rev1")
    def test_the_poses_of_esc_rev1_as_kicad_answers(self):
        from pcbx.place import poses
        manifest = json.loads((ROOT / "bench" / "manifest.json").read_text(encoding="utf-8"))
        row = next(row for row in manifest["rows"] if row["id"] == "esc_rev1.place")
        folder = fresh("poses")
        project = Project.open(ROOT / row["input"]).copy_to(folder / "copy")
        self.assertTrue(poses.judged(project))
        asked = poses.ask(project)
        self.assertEqual(len(asked["input"]), row["inherent_errors"]["lib_footprint_mismatch"])
        self.assertEqual({key: len(named) for key, named in asked["poses"].items()},
                         {"F/0": 23, "F/90": 30, "F/180": 23, "F/-90": 30, "B/0": 23, "B/90": 30, "B/180": 23, "B/-90": 35})
        closed = asked["closed"]
        quarter = [["F", 90.0], ["F", -90.0], ["B", 90.0], ["B", -90.0]]
        self.assertEqual({ref: found for ref, found in closed.items() if ref.startswith("Q")},
                         {ref: quarter for ref in ("Q10", "Q11", "Q12", "Q2", "Q4", "Q5", "Q8", "Q9")})
        self.assertEqual({ref: found for ref, found in closed.items() if ref.startswith("D")},
                         {ref: [["B", -90.0]] for ref in ("D1", "D17", "D2", "D3", "D4")})
        self.assertEqual(len(closed), 13)
        model = Model.open(project)
        self.assertEqual(len(model.closed_poses), 13)
        self.assertEqual(model.closed_poses["Q2"], {("F", 90), ("F", -90), ("B", 90), ("B", -90)})
        self.assertEqual(sha(ROOT / row["input"]), row["input_sha256"])
        # 0 and 180 degrees stay open for the transistors, on both sides
        for ref in ("Q2", "Q10"):
            self.assertFalse({("F", 0), ("F", 180), ("B", 0), ("B", 180)} & model.closed_poses[ref])
        # the cache: the second question starts no KiCad job
        real = poses.kicad.drc
        poses.kicad.drc = lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("KiCad was asked a second time"))
        try:
            again = poses.ask(project)
        finally:
            poses.kicad.drc = real
        self.assertEqual(again["closed"], closed)

    @unittest.skipIf(QUICK, "the block loop on esc_rev1 and KiCad's DRC on its placement")
    def test_a_placement_of_esc_rev1_adds_no_library_finding(self):
        from pcbx import classify
        from pcbx.place import poses
        from pcbx.place.loop import Options, loop
        manifest = json.loads((ROOT / "bench" / "manifest.json").read_text(encoding="utf-8"))
        row = next(row for row in manifest["rows"] if row["id"] == "esc_rev1.place")
        folder = fresh("poses_placed")
        project = Project.open(ROOT / row["input"]).copy_to(folder / "copy")
        outcome = loop(project, classify.classify_nets(project), None, options=Options(measure=False))
        model = outcome.model
        self.assertEqual(len(model.closed_poses), 13)
        standing = {ref: (model.parts[ref].fp.side, int(round(model.parts[ref].fp.rot))) for ref in model.closed_poses}
        self.assertEqual({ref: pose for ref, pose in standing.items() if pose in model.closed_poses[ref]}, {})
        quarter = [ref for ref, part in model.parts.items() if part.movable and abs(int(round(part.fp.rot))) == 90]
        self.assertTrue(quarter, "no part at all stands at a quarter turn: the test would say nothing")
        kicad.copy_project_context(project.dir, folder / "placed", project.name)
        placed = outcome.save(folder / "placed" / project.pcb_path.name, report=False)
        report = kicad.drc(placed, parity=False)
        named = poses._named(report)
        # no part is named that the input did not name; fewer is possible (U8 is named as it came and at 180 degrees,
        # not at a quarter turn - measured)
        came = poses.ask(project)["input"]
        self.assertEqual(sorted(set(named) - set(came)), [], "the placement added a library finding")
        self.assertLessEqual(len(named), row["inherent_errors"]["lib_footprint_mismatch"], named)
        self.assertGreaterEqual(len(named), len(came) - 1, "more than U8 lost its finding: look at what KiCad compares")


class TestPlacedInAHurry(unittest.TestCase):
    """D-208 (the repair of B-504) and B-504R in the placer: a block the loop placed in a hurry - the time limit was
    near, its parts were placed one by one without sets, repairs or a second try - is not an accepted block: it is
    never locked, however completely its routing came out, and it is named. Its measure is kept (B-504R). A block
    without its measure is never locked either (HR-METHOD-06). run.json names every block that is not locked with
    what kept it from being locked (D-204 (2)); the exit code is not changed by any of this (B-504R: no exit code)."""

    def hurried_run(self, name: str, limit: bool = False, hurry: bool = True):
        from unittest import mock
        from pcbx.place import loop as loop_module
        # a time limit that cuts in after the first block, without waiting for it; the script routes every block completely
        after_the_first = property(lambda self: len(self.records) >= 1)
        never = property(lambda self: False)
        with mock.patch.object(loop_module.Loop, "hurried", after_the_first if hurry else never), \
                mock.patch.object(loop_module.Loop, "at_the_limit", after_the_first if limit else never):
            return scripted(name, {})

    def test_a_block_placed_in_a_hurry_is_never_locked_and_keeps_its_measure(self):
        placer, result, lines = self.hurried_run("hurry")
        by_id = {entry["id"]: entry for entry in result.blocks}
        self.assertEqual([by_id[block]["locked"] for block in ORDER], [True, False, False])
        self.assertEqual([by_id[block]["placed_in_a_hurry"] for block in ORDER], [False, True, True])
        self.assertEqual([by_id[block]["without_its_measure"] for block in ORDER], [False, False, False])
        for block in ORDER[1:]:
            route = by_id[block]["route"]
            self.assertEqual((route["open_connections"], route["boxed_in"], route["reserved_pins_lost"]), (0, [], []),
                             "the script routed it completely: only the hurry keeps it from being locked")
            self.assertEqual((route["ok"], route["placed_in_a_hurry"], route["without_its_measure"]), (False, True, False))
            said = [line for line in lines if line.startswith(f"{block}: NOT LOCKED")]
            self.assertEqual(len(said), 1, lines)
            self.assertIn("placed in a hurry", said[0])
            self.assertIn("not accepted (D-208)", said[0])
            self.assertNotIn("without its measure", said[0])
            self.assertTrue(any(line.startswith(f"{block}: PLACED IN A HURRY") for line in lines), lines)
        self.assertEqual(by_id["U1_mcu"]["route"]["placed_in_a_hurry"], False)
        self.assertTrue(any(line.startswith("U1_mcu: LOCKED") for line in lines), lines)
        self.assertFalse(any(line.startswith(("Q1_bridge: LOCKED", "U2_buck: LOCKED")) for line in lines), lines)
        # the copper of the first block is locked in the board; what the hurried blocks laid stands, not locked
        self.assertEqual(sorted(bool(track.locked) for track in placer.loop.model.board.tracks), [False, False, True])
        summary = [line for line in lines if line.startswith("blocks:")]
        self.assertIn("1 locked, 2 not locked (2 placed in a hurry, 0 without their measure)", summary[0])
        self.assertEqual(result.outcome.unplaced, [])                 # every part has its place all the same
        measured = result.outcome.as_dict()["measured"]
        self.assertEqual(measured["measured"], ORDER)                 # B-504R: the blocks placed in a hurry are measured
        self.assertEqual((measured["without_their_measure"], measured["without_measure_sets_or_second_try"]), ([], ORDER[1:]))

    def test_a_block_without_its_measure_is_never_locked(self):
        """HR-METHOD-06 / B-504R: so near the limit that not even the measure is made - and, on its own, a loop that
        is not in a hurry but has no measure of a block: the block is routed completely and is not locked."""
        for name, hurry, counts in (("no_measure", True, "(2 placed in a hurry, 2 without their measure)"),
                                    ("no_measure_alone", False, "(0 placed in a hurry, 2 without their measure)")):
            placer, result, lines = self.hurried_run(name, limit=True, hurry=hurry)
            by_id = {entry["id"]: entry for entry in result.blocks}
            self.assertEqual([by_id[block]["locked"] for block in ORDER], [True, False, False], name)
            self.assertEqual([by_id[block]["without_its_measure"] for block in ORDER], [False, True, True], name)
            self.assertEqual([by_id[block]["placed_in_a_hurry"] for block in ORDER], [False, hurry, hurry], name)
            for block in ORDER[1:]:
                route = by_id[block]["route"]
                self.assertEqual((route["open_connections"], route["boxed_in"], route["reserved_pins_lost"]), (0, [], []))
                self.assertEqual((route["ok"], route["without_its_measure"]), (False, True))
                said = [line for line in lines if line.startswith(f"{block}: NOT LOCKED")]
                self.assertEqual(len(said), 1, lines)
                self.assertIn("placed without its measure", said[0])
                self.assertIn("never locked (HR-METHOD-06)", said[0])
                self.assertTrue(any(line.startswith(f"{block}: PLACED WITHOUT ITS MEASURE") for line in lines), lines)
            self.assertEqual(sorted(bool(track.locked) for track in placer.loop.model.board.tracks), [False, False, True])
            summary = [line for line in lines if line.startswith("blocks:")]
            self.assertIn(f"1 locked, 2 not locked {counts}", summary[0])
            measured = result.outcome.as_dict()["measured"]
            self.assertEqual((measured["measured"], measured["without_their_measure"]), (ORDER[:1], ORDER[1:]))
            from pcbx.place import run as place_run
            not_locked = place_run._not_locked(result.blocks)
            self.assertEqual([entry["block"] for entry in not_locked], ORDER[1:])
            self.assertTrue(all("placed without its measure: the via sites left and the pads without one are not known "
                                "after it" in entry["why"] for entry in not_locked), not_locked)

    def test_without_a_hurry_the_summary_counts_none(self):
        _placer, result, lines = scripted("no_hurry", {})
        self.assertEqual([entry["locked"] for entry in result.blocks], [True, True, True])
        self.assertEqual([entry["placed_in_a_hurry"] for entry in result.blocks], [False, False, False])
        self.assertEqual([entry["without_its_measure"] for entry in result.blocks], [False, False, False])
        self.assertFalse(any("PLACED IN A HURRY" in line or "WITHOUT ITS MEASURE" in line for line in lines), lines)
        summary = [line for line in lines if line.startswith("blocks:")]
        self.assertIn("3 locked, 0 not locked (0 placed in a hurry, 0 without their measure)", summary[0])
        measured = result.outcome.as_dict()["measured"]
        self.assertEqual(measured["without_measure_sets_or_second_try"], [])
        self.assertTrue(measured["said"].startswith("Blocks placed without their measure, sets or second try: 0 of 3 - "))

    def test_run_json_names_the_blocks_that_are_not_locked(self):
        """D-204 (2): the blocks that are not locked, each with what kept it from being locked. (B-504R changes no
        exit code: what a run with such a block ends with is not decided here - D-212 (2).)"""
        from pcbx.place import run as place_run
        # (1) placed in a hurry: both blocks are named with that reason
        _placer, result, _lines = self.hurried_run("hurry_exit")
        not_locked = place_run._not_locked(result.blocks)
        self.assertEqual([entry["block"] for entry in not_locked], ORDER[1:])
        self.assertTrue(all(entry["why"].startswith("placed in a hurry: the time limit was near") for entry in not_locked),
                        not_locked)
        # (2) not routed completely in its turn (D-204 (2)): named with what is open
        _placer, result, _lines = scripted("open_exit", {"Q1_bridge": [{"open": 2}, {"open": 1}]})
        named = place_run._not_locked(result.blocks)
        self.assertEqual(named, [{"block": "Q1_bridge", "why": "1 of its 3 connections open after its routing"}])
        # (3) every block locked: nobody is named
        _placer, result, _lines = scripted("locked_exit", {})
        self.assertEqual(place_run._not_locked(result.blocks), [])
        self.assertFalse(hasattr(place_run, "_never_exit_0"), "B-504R changes no exit code")


def pcbx_all(row_board: str, name: str, limit: int):
    """`python -m pcbx all` on the place row of a benchmark board, as the benchmark runs it -> (exit code, out)."""
    manifest = json.loads((ROOT / "bench" / "manifest.json").read_text(encoding="utf-8"))
    row = next(row for row in manifest["rows"] if row["board"] == row_board and row["stage"] == "place")
    out = OUT / "all" / name
    shutil.rmtree(out, ignore_errors=True)
    done = subprocess.run([sys.executable, "-m", "pcbx", "all", str(ROOT / row["input"]), "--out", str(out),
                           "--time-limit", str(limit)], cwd=str(ROOT), capture_output=True, text=True, timeout=limit + 600)
    return done.returncode, out, row


def log_lines(out: Path):
    """The lines of log.txt without their clock and seconds."""
    lines = []
    for line in (out / "log.txt").read_text(encoding="utf-8", errors="replace").splitlines():
        parts = line.split(None, 2)
        lines.append(parts[2] if len(parts) == 3 else line)
    return lines


@unittest.skipIf(QUICK, "runs of minutes: python -m pcbx all on benchmark rows")
class TestPcbxAll(unittest.TestCase):
    def check_result(self, code, out, row):
        self.assertIn(code, (0, 1), (out / "log.txt").read_text(encoding="utf-8", errors="replace")[-1500:])
        run = json.loads((out / "run.json").read_text(encoding="utf-8"))
        self.assertTrue(run["gate"]["ok"], run["gate"])
        result = out / Path(row["input"]).name
        self.assertTrue(result.is_file())
        board = Board.load(result)
        outline = board.outline
        fixed = set(row["fixed"])
        outside = [fp.ref for fp in board.footprints if fp.ref not in fixed and not outline.buffer(1e-6).contains(fp.courtyard())]
        self.assertEqual(outside, [], "movable parts that are not inside the outline")
        self.assertEqual(sha(ROOT / row["input"]), row["input_sha256"], "the input was written")
        return run, board

    def test_synth_led_2layer(self):
        code, out, row = pcbx_all("synth_led_2layer", "synth_led_2layer", 1200)
        run, _board = self.check_result(code, out, row)
        self.assertEqual(code, 0)
        placement = run["facts"]["placement"] if "facts" in run else run["placement"]
        self.assertEqual(placement["placed"], placement["to_place"])
        self.assertTrue(placement["the_judge_on_the_blocks"]["accepted"])
        lines = log_lines(out)
        self.assertTrue(0 <= index_of(lines, "layer plan:") < index_of(lines, "blocks:"), lines[:30])
        # B-504R (a): the summary says how many blocks were placed without their measure, sets or second try - ALSO
        # WHEN IT IS 0 OF n - in run.json and in report.md
        counted = placement["without_measure_sets_or_second_try"]
        self.assertEqual((counted["count"], counted["blocks"]), (0, []))
        self.assertGreaterEqual(counted["of"], 1)
        self.assertEqual((placement["placed_in_a_hurry"], placement["without_their_measure"]), ([], []))
        self.assertEqual(len(placement["measured_after_the_block"]["measured"]), counted["of"])
        said = f"Blocks placed without their measure, sets or second try: 0 of {counted['of']} - every block"
        self.assertTrue(counted["said"].startswith(said), counted["said"])
        report = (out / "report.md").read_text(encoding="utf-8")
        self.assertIn(counted["said"], report)
        self.assertLess(report.index("Placement: block by block"), report.index(said))

    def test_the_silkscreen_of_ecc83(self):
        code, out, row = pcbx_all("ecc83_tube_amp", "ecc83_tube_amp", 1200)
        run, board = self.check_result(code, out, row)
        facts = run["facts"] if "facts" in run else run
        silkscreen = facts["silkscreen"]
        self.assertEqual(silkscreen["judged"], ["silk_overlap", "silk_over_copper"])
        self.assertEqual(silkscreen["left_without_a_text"], {})
        hidden = [found for found in silk._texts(board).values()
                  if found[1].child("hide") is not None and str(found[1].child("hide").value()) == "yes"]
        rows = (out / "deviations.csv").read_text(encoding="utf-8").count("hidden on the silkscreen")
        self.assertEqual(rows, silkscreen["texts_hidden"])
        self.assertGreaterEqual(len(hidden), silkscreen["texts_hidden"])

    def test_a_used_up_time_limit_names_the_blocks_placed_in_a_hurry_and_they_keep_their_measure(self):
        """D-208 / B-504R with a real limit: `pcbx all --time-limit 1` on synth_led_2layer. The limit is used up before
        the first block: its block is placed in a hurry - AND MEASURED all the same (B-504R (b): the measure is made
        after every block, however near the limit). It is not locked; the log, run.json and report.md count and name
        it; every part has a place. (The exit code is whatever the run frame makes of the last stage: B-504R changes
        no exit code.)"""
        code, out, row = pcbx_all("synth_led_2layer", "synth_led_2layer_hurry", 1)
        run, _board = self.check_result(code, out, row)
        placement = run["facts"]["placement"] if "facts" in run else run["placement"]
        self.assertEqual(placement["placed"], placement["to_place"])
        self.assertEqual(placement["locked"], 0)
        self.assertTrue(placement["placed_in_a_hurry"])
        self.assertEqual(placement["placed_in_a_hurry"], [entry["block"] for entry in placement["not_locked"]])
        self.assertEqual(placement["without_their_measure"], [])
        self.assertTrue(all(entry["why"].startswith("placed in a hurry") and "placed without its measure" not in entry["why"]
                            for entry in placement["not_locked"]), placement["not_locked"])
        self.assertEqual(placement["measured_after_the_block"]["measured"], placement["placed_in_a_hurry"])
        self.assertIsNone(placement["measured_after_the_block"]["no_measure_from_s"])
        counted = placement["without_measure_sets_or_second_try"]
        self.assertEqual((counted["count"], counted["blocks"]), (len(placement["placed_in_a_hurry"]), placement["placed_in_a_hurry"]))
        self.assertEqual(counted["count"], counted["of"])
        report = (out / "report.md").read_text(encoding="utf-8")
        self.assertIn(f"NOT LOCKED, {len(placement['not_locked'])} of {placement['blocks']} blocks", report)
        self.assertIn(f"Blocks placed without their measure, sets or second try: {counted['count']} of {counted['of']}.", report)
        self.assertIn("WITHOUT THEIR MEASURE (the measure is made after every block, however near the time limit): 0.", report)
        self.assertIn(counted["said"], report)
        lines = log_lines(out)
        self.assertTrue(any("PLACED IN A HURRY" in line for line in lines), lines[-40:])
        self.assertFalse(any("PLACED WITHOUT ITS MEASURE" in line for line in lines), lines[-40:])
        self.assertFalse(any(line.startswith("blocks not locked:") for line in lines), "no exit code is changed here")

    def test_case_020_the_corridors_come_before_the_first_block_after_the_controller(self):
        code, out, row = pcbx_all("public_rp2040_minimal", "public_rp2040_minimal", 1200)
        lines = log_lines(out)
        blocks = json.loads((out / "blocks.json").read_text(encoding="utf-8"))
        order = blocks["order"]
        self.assertEqual(blocks["blocks"][0]["kind"] if blocks["blocks"][0]["id"] == order[0] else "mcu", "mcu")
        plan = index_of(lines, "layer plan:")
        fan_out = index_of(lines, "MCU fan-out:")
        first_corridor = index_of(lines, "corridor reserved:")
        last_corridor = max(number for number, line in enumerate(lines) if line.startswith("corridor reserved:"))
        second_block = index_of(lines, f"{order[1]}:")
        self.assertTrue(0 <= plan < fan_out < first_corridor <= last_corridor < second_block, (plan, fan_out, first_corridor, second_block))
        self.assertEqual(sum(1 for line in lines if line.startswith("corridor reserved:")), len(blocks["corridors"]))
        self.check_result(code, out, row)


if __name__ == "__main__":
    unittest.main()
