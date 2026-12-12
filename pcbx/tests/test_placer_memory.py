"""
The placer and the memory of the PC (pcbx.place.placer) - task A-010 of v2 (decision D-004: no memory rules).

v1.0.0 gives up the routing of every later block once the process holds more than the limit of the router's last
stage (pcbx.route.run.MEMORY_LIMIT_MB, env PCBX_MEMORY_LIMIT_MB): the blocks are then placed and left to the final
routing. With the switch V2-PLACE-NO-MEMORY-STOP what the process holds is a MEASURE - it is still reported
(`memory_peak_mb`) - and nothing is ever given up for it:

  * the stop itself, with what the process "holds" set by the test: v1 stops, says so once and stays stopped; with
    the switch the answer is always no, the peak is kept, nothing is said; a PC that cannot say what it holds stops
    nobody either way;
  * a whole run on fixture place_loop with the REAL router and a limit of 1 MB (every process is above it): v1
    routes no block and locks none; with the switch the three blocks are routed and locked as in a run without any
    limit, and the log has no line about memory.

AN ANCHOR NEVER LOSES THE PLACE THE FLOOR PLAN KEPT FOR IT (the task's repair, 2026-12-08; pcbx.place.loop
`Loop._anchor`, behind the same switch): with no memory rule the copper of every block stands, and a kept anchor that
is lifted at its turn finds its own place refused by the placement's margin (the copper round it was laid at the bare
distances of the rules) - on video_4layer.place ten ICs of 177 parts ended without a place. With stand-ins for the
model and the two searches:

  * v1 makes its two steps - the way's place, then the search of one part - and nothing more;
  * with the switch an anchor that ends them without a place goes back to its kept place AT MARGIN 0, said once and
    counted (`Loop.came_back`, `how` "kept place"); a later try of the block does not search again;
  * a place of its own comes first: the way's place, or what the search of one part finds;
  * a kept place the model refuses even at the rules' distances is taken all the same - nothing was placed or laid
    since the anchor was lifted -, the reasons are said and kept (`Loop.back_refused`); v1 leaves such an anchor off
    the board;
  * an anchor the floor plan kept no place for is placed as before.

A test that needs the switch OFF reads a scratch improvements file (PCBX_IMPROVEMENTS_FILE) with nothing kept: it
stays true after the switch is kept in the tree.
"""
import os
import shutil
import types
import unittest
from pathlib import Path
from unittest import mock

from pcbx import improve
from pcbx.place import loop as loop_module
from pcbx.place import placer as placer_module
from pcbx.place.placer import Placer
from pcbx.project import Project
from pcbx.route import run as route_run

ROOT = Path(__file__).resolve().parent.parent.parent
FIXTURE = ROOT / "pcbx" / "tests" / "fixtures" / "c" / "place_loop.kicad_pcb"
OUT = ROOT / "pcbx" / "_runs" / "a" / "placer_memory_test"
SWITCH = placer_module.MEMORY_SWITCH
ORDER = ["U1_mcu", "Q1_bridge", "U2_buck"]


def fixture_classes() -> dict:
    import json
    return json.loads(FIXTURE.with_suffix(".classes.json").read_text(encoding="utf-8"))


def environment(folder: Path, switch_on: bool, **more) -> dict:
    """The environment of a test: the switch tried, or - off - a scratch improvements file with nothing kept."""
    tried = [name.strip() for name in os.environ.get(improve.ENV_TRY, "").split(",") if name.strip() and name.strip() != SWITCH]
    found = dict(more)
    if switch_on:
        found[improve.ENV_TRY] = ",".join(tried + [SWITCH])
    else:
        folder.mkdir(parents=True, exist_ok=True)
        nothing = folder / "improvements_nothing_kept.yaml"
        nothing.write_text("kept: []\n", encoding="utf-8")
        found[improve.ENV_TRY] = ",".join(tried)
        found[improve.ENV_FILE] = str(nothing)
    return found


def stub(lines):
    """What `Placer._memory_over` reads of a placer, and nothing else."""
    return types.SimpleNamespace(memory_stopped_at=None, memory_peak_mb=0.0, say=lines.append,
                                 _memory_limit=Placer._memory_limit)


class TestTheStopItself(unittest.TestCase):
    def setUp(self):
        self.folder = OUT / "stop"
        shutil.rmtree(self.folder, ignore_errors=True)

    def tearDown(self):
        improve.reload()

    def test_v1_gives_up_the_routing_of_blocks_above_the_limit_and_says_so_once(self):
        lines = []
        placer = stub(lines)
        with mock.patch.dict(os.environ, environment(self.folder, False, PCBX_MEMORY_LIMIT_MB="2500")):
            self.assertFalse(improve.on(SWITCH))
            with mock.patch.object(route_run, "working_set_mb", return_value=1200.0):
                self.assertFalse(Placer._memory_over(placer))
            with mock.patch.object(route_run, "working_set_mb", return_value=2600.0):
                self.assertTrue(Placer._memory_over(placer))
            with mock.patch.object(route_run, "working_set_mb", return_value=900.0):
                self.assertTrue(Placer._memory_over(placer))                  # once over, it stays stopped
        self.assertEqual((placer.memory_stopped_at, placer.memory_peak_mb), (2600.0, 2600.0))
        self.assertEqual(len(lines), 1)
        self.assertTrue(lines[0].startswith("memory: the process holds 2600 MB, more than the 2500 MB"), lines)

    def test_with_the_switch_the_peak_is_measured_and_nothing_is_given_up(self):
        lines = []
        placer = stub(lines)
        with mock.patch.dict(os.environ, environment(self.folder, True, PCBX_MEMORY_LIMIT_MB="2500")):
            self.assertTrue(improve.on(SWITCH))
            for held in (1200.0, 2600.0, 9000.0, 900.0):
                with mock.patch.object(route_run, "working_set_mb", return_value=held):
                    self.assertFalse(Placer._memory_over(placer), held)
        self.assertIsNone(placer.memory_stopped_at)
        self.assertEqual(placer.memory_peak_mb, 9000.0)                       # still measured, still reported
        self.assertEqual(lines, [])

    def test_a_pc_that_cannot_say_what_it_holds_stops_nobody(self):
        for switch_on in (False, True):
            placer = stub([])
            with mock.patch.dict(os.environ, environment(self.folder, switch_on)):
                with mock.patch.object(route_run, "working_set_mb", return_value=None):
                    self.assertFalse(Placer._memory_over(placer))
            self.assertEqual((placer.memory_stopped_at, placer.memory_peak_mb), (None, 0.0))


class TestAWholeRunAboveTheLimit(unittest.TestCase):
    """Fixture place_loop with the real router; the limit is 1 MB, so every process is above it from the start."""

    def run_of(self, name: str, switch_on: bool):
        folder = OUT / name
        shutil.rmtree(folder, ignore_errors=True)
        project = Project.open(FIXTURE).copy_to(folder / "copy")
        lines = []
        with mock.patch.dict(os.environ, environment(folder, switch_on, PCBX_MEMORY_LIMIT_MB="1")):
            placer = Placer(project, fixture_classes(), None, None, log=lines.append, work_dir=folder / "blocks")
            result = placer.run()
        improve.reload()
        return placer, result, lines

    def test_v1_routes_no_block_and_locks_none(self):
        placer, result, lines = self.run_of("v1", False)
        self.assertEqual([entry["id"] for entry in result.blocks], ORDER)
        self.assertEqual([entry["locked"] for entry in result.blocks], [False, False, False], lines)
        said = [line for line in lines if line.startswith("memory: the process holds")]
        self.assertEqual(len(said), 1, lines)
        self.assertIsNotNone(placer.memory_stopped_at)
        self.assertGreater(placer.memory_stopped_at, 1.0)

    def test_with_the_switch_every_block_is_routed_and_locked(self):
        placer, result, lines = self.run_of("v2", True)
        self.assertEqual([entry["id"] for entry in result.blocks], ORDER)
        self.assertEqual([entry["locked"] for entry in result.blocks], [True, True, True], lines)
        for entry in result.blocks:
            self.assertEqual(entry["route"]["open_connections"], 0, entry["id"])
        self.assertEqual([line for line in lines if line.startswith("memory:")], [])
        self.assertIsNone(placer.memory_stopped_at)
        self.assertGreater(placer.memory_peak_mb, 1.0)                        # above the limit all the time, and said


class TestAnAnchorKeepsItsKeptPlace(unittest.TestCase):
    """`Loop._anchor` with stand-ins: what is asked of the model, in which order, and what is said."""
    KEPT = (165.0, 105.0, 90.0, "F")
    BLOCK = {"id": "U24_unknown", "anchor": "U24"}
    REFUSED = "pad U24.20 lies on track of /VAA on F.Cu"

    def setUp(self):
        self.folder = OUT / "anchor"
        shutil.rmtree(self.folder, ignore_errors=True)
        self.lines, self.asked = [], []
        self.margin = loop_module.Options().margin_mm

    def tearDown(self):
        improve.reload()

    def a_loop(self, legal_places=(), one="", kept=True):
        """A stand-in for the loop: `_put` takes a place of `legal_places` ((place, margin) pairs), `_one` answers
        `one`; `kept`: the floor plan kept a place for the anchor and its turn has come."""
        verdict = types.SimpleNamespace(text=lambda limit=10: self.REFUSED)

        def put(ref, place, margin):
            self.asked.append(("put", place, margin))
            return (place, margin) in legal_places

        def search(ref, margin):
            self.asked.append(("one", margin))
            return one

        def move(ref, *place, check=True):
            self.asked.append(("move", place, check))

        return types.SimpleNamespace(options=loop_module.Options(), kept_of={"U24": self.KEPT} if kept else {},
                                     came_back=[], back_refused=[], _searched=set(), say=self.lines.append, _put=put,
                                     _one=search,
                                     model=types.SimpleNamespace(legal=lambda ref, *place, margin=0.0: verdict, move=move))

    def anchor(self, loop, place=None, switch_on=True):
        way = loop_module.Way(place, self.margin, "as it comes")
        with mock.patch.dict(os.environ, environment(self.folder, switch_on)):
            return loop_module.Loop._anchor(loop, self.BLOCK, way)

    def test_v1_makes_its_two_steps_and_nothing_more(self):
        loop = self.a_loop(legal_places=[(self.KEPT, 0.0)])
        self.assertEqual(self.anchor(loop, switch_on=False), "")
        self.assertEqual(self.asked, [("put", None, self.margin), ("one", self.margin)])
        self.assertEqual((loop.came_back, self.lines), ([], []))

    def test_with_the_switch_the_anchor_goes_back_at_the_distances_of_the_rules(self):
        loop = self.a_loop(legal_places=[(self.KEPT, 0.0)])
        self.assertEqual(self.anchor(loop), "kept place")
        self.assertEqual(self.asked, [("put", None, self.margin), ("one", self.margin), ("put", self.KEPT, 0.0)])
        self.assertEqual(loop.came_back, ["U24"])
        self.assertEqual(len(self.lines), 1)
        self.assertIn("U24 finds no place at its turn - it goes back to the place the floor plan kept for it "
                      "(165.00, 105.00)", self.lines[0])
        self.assertEqual(loop_module.BACK, "kept place")

    def test_a_later_try_of_the_block_does_not_search_again(self):
        loop = self.a_loop(legal_places=[(self.KEPT, 0.0)])
        self.anchor(loop)
        del self.asked[:]
        self.assertEqual(self.anchor(loop), "kept place")                          # the try before it was taken back
        self.assertEqual(self.asked, [("put", None, self.margin), ("put", self.KEPT, 0.0)])
        self.assertEqual((loop.came_back, len(self.lines)), (["U24"], 1))          # counted once, said once

    def test_a_place_of_its_own_comes_first(self):
        there = (120.0, 90.0, 0.0, "F")
        loop = self.a_loop(legal_places=[(there, self.margin), (self.KEPT, 0.0)])
        self.assertEqual(self.anchor(loop, place=there), "anchor")                 # the way's place
        self.assertEqual(self.asked, [("put", there, self.margin)])
        del self.asked[:]
        loop = self.a_loop(legal_places=[(self.KEPT, 0.0)], one="anywhere")       # what the search of one part finds
        self.assertEqual(self.anchor(loop), "anywhere")
        self.assertEqual(self.asked, [("put", None, self.margin), ("one", self.margin)])
        self.assertEqual((loop.came_back, self.lines), ([], []))

    def test_a_kept_place_the_model_refuses_is_taken_all_the_same_and_the_reasons_are_kept(self):
        """Nothing was placed or laid since the anchor was lifted: it stands where it stood - never off the board."""
        loop = self.a_loop(legal_places=[])
        self.assertEqual(self.anchor(loop), "kept place")
        self.assertEqual(self.asked, [("put", None, self.margin), ("one", self.margin), ("put", self.KEPT, 0.0),
                                      ("move", self.KEPT, False)])
        self.assertEqual(loop.came_back, ["U24"])
        self.assertEqual(loop.back_refused, [{"ref": "U24", "why": self.REFUSED}])
        self.assertEqual(len(self.lines), 1)
        self.assertIn("ALTHOUGH THE MODEL REFUSES IT THERE (" + self.REFUSED + ")", self.lines[0])
        self.assertIn("KiCad's DRC is the judge", self.lines[0])
        del self.asked[:]
        self.assertEqual(self.anchor(loop), "kept place")                          # a later try: set again, said once
        self.assertEqual(self.asked, [("put", None, self.margin), ("put", self.KEPT, 0.0), ("move", self.KEPT, False)])
        self.assertEqual((loop.came_back, len(loop.back_refused), len(self.lines)), (["U24"], 1, 1))

    def test_v1_leaves_such_an_anchor_off_the_board(self):
        loop = self.a_loop(legal_places=[])
        self.assertEqual(self.anchor(loop, switch_on=False), "")
        self.assertEqual(self.asked, [("put", None, self.margin), ("one", self.margin)])
        self.assertEqual((loop.came_back, loop.back_refused, self.lines), ([], [], []))

    def test_an_anchor_without_a_kept_place_is_placed_as_before(self):
        loop = self.a_loop(legal_places=[(self.KEPT, 0.0)], kept=False)
        self.assertEqual(self.anchor(loop), "")
        self.assertEqual(self.anchor(loop), "")                                    # and searched in every try, as in v1
        self.assertEqual(self.asked, [("put", None, self.margin), ("one", self.margin)] * 2)
        self.assertEqual((loop.came_back, self.lines), ([], []))


if __name__ == "__main__":
    unittest.main()
