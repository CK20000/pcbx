"""
The block loop without the router (pcbx.place.loop) - task B-504, the placement half of the place-route-lock loop.

  * the blocks in the order of blocks.json, the anchor first, every part on a place the model calls legal, every
    rule distance kept (fixture place_loop: place_blocks with every movable part still off the board);
  * after every block the via sites are measured; a block that starves is taken back and placed again with more
    room, and it is logged;
  * the routing of a block is a callable: it is called when the parts of a block stand, a block it cannot route is
    taken back and placed again elsewhere (HR-METHOD-07); without it the run is marked
    "PLACED ONLY - not a result (HR-METHOD-01)" and `assert_result` refuses it;
  * CASE-054: on the unplaced public_rp2040_minimal all twelve decoupling capacitors come within 1.0 mm of a
    supply pin (one part at a time: 9 of 12), measured here with shapely on the pads, not with the scoring code;
  * the moves are applied to a COPY by KiCad's own code; the input is never written; two runs give the same moves;
  * a time limit that is used up still gives every part a place;
  * the work of a search is bounded (a 160-pad IC over the 1 mm grid of a 312 x 107 mm board took 4 - 8 GB and
    did not end): a wider grid first, the asked grid round the places it leads to; the last resort likewise.

PCBX_QUICK=1 (run_tests.py --quick) leaves out the runs that take minutes: the tier 1 place rows of the benchmark
with KiCad's DRC on the copies. All 18 rows: tmp/builder-c/loop_measure_all.py (numbers in STATE_BUILDER-C.md).
"""
import ctypes
import hashlib
import json
import os
import shutil
import sys
import time
import unittest
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
from shapely.geometry import Point
from shapely.ops import unary_union

from pcbx.place import candidates, legal
from pcbx.place.candidates import farads
from pcbx.place.loop import PLACED_ONLY, Loop, Measure, Options, loop
from pcbx.place.model import Model, PlaceError
from pcbx.project import Project

ROOT = Path(__file__).resolve().parent.parent.parent
QUICK = os.environ.get("PCBX_QUICK") == "1"
FIXTURE = ROOT / "pcbx" / "tests" / "fixtures" / "c" / "place_loop.kicad_pcb"
RP2040 = ROOT / "bench" / "boards" / "public_rp2040_minimal" / "place" / "RP2040_minimal.kicad_pcb"
OUT = ROOT / "pcbx" / "_runs" / "c" / "loop_test"
PLACEMENT_ERRORS = ("courtyards_overlap", "clearance", "shorting_items", "copper_edge_clearance", "hole_clearance",
                    "hole_to_hole", "pth_inside_courtyard", "npth_inside_courtyard", "items_not_allowed")


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def pool_size() -> int:
    """Processes a test may run at once: three at most - one PC, six chats (rule D-136) -, and the one process
    of PCBX_TEST_JOBS=1 while a judged full run is going."""
    try:
        asked = int(os.environ.get("PCBX_TEST_JOBS", "3"))
    except ValueError:
        asked = 3
    return max(1, min(3, asked, os.cpu_count() or 1))


def fixture_classes() -> dict:
    return json.loads(FIXTURE.with_suffix(".classes.json").read_text(encoding="utf-8"))


def run_fixture(route_block=None, kind=Loop, **options):
    """One run of the loop on the fixture -> (the Loop, its Outcome)."""
    worker = kind(Project.open(FIXTURE), fixture_classes(), None, route_block, options.pop("time_limit_s", None),
                  options=Options(**options))
    return worker, worker.run()


def places(outcome) -> dict:
    return {part.ref: part.place for part in outcome.parts()}


class HurriedAfterTheFirstBlock(Loop):
    """The loop with a clock of its own: in a hurry as soon as its first block is done - a time limit that cuts in
    between two blocks, without waiting for one."""

    @property
    def hurried(self) -> bool:
        return len(self.records) >= 1


class AtTheLimitAfterTheFirstBlock(HurriedAfterTheFirstBlock):
    """... and so near its limit that not even the measure after a block is made (`Options.measure_share`)."""

    @property
    def at_the_limit(self) -> bool:
        return len(self.records) >= 1


class NoMeasureAfterTheFirstBlock(Loop):
    """A loop that is not in a hurry and still makes no measure after its first block: what the rule 'a block
    without its measure is never locked' is tested with on its own."""

    @property
    def at_the_limit(self) -> bool:
        return len(self.records) >= 1


def block_rows(report: str) -> dict:
    """The rows of the report's table of blocks: {block id: [block, anchor, parts placed, tries, via sites left, pads
    without a site, faults of the try that stands, s]}."""
    lines = report.splitlines()
    start = next(number for number, line in enumerate(lines) if line.startswith("| block | anchor |"))
    rows = {}
    for line in lines[start + 2:]:
        if not line.startswith("|"):
            break
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        rows[cells[0]] = cells
    return rows


_FIRST = {}


def first_run():
    """The plain run of the fixture, made once: (hash of the fixture before it, its folder before it, Loop, Outcome)."""
    if not _FIRST:
        before = sha(FIXTURE)
        files = sorted(path.name for path in FIXTURE.parent.iterdir())
        worker, outcome = run_fixture()
        _FIRST["run"] = (before, files, worker, outcome)
    return _FIRST["run"]


class TestFixture(unittest.TestCase):
    """place_loop: three blocks, sixteen parts off the board, one fixed connector."""

    @classmethod
    def setUpClass(cls):
        cls.before, cls.files, cls.worker, cls.outcome = first_run()

    def test_every_part_has_a_legal_place(self):
        outcome = self.outcome
        self.assertEqual(outcome.unplaced, [])
        self.assertEqual(len(outcome.parts()), 16)
        self.assertTrue(all(part.placed for part in outcome.parts()))
        verdicts = legal.check_all(outcome.model)
        self.assertEqual({ref: verdict.text() for ref, verdict in verdicts.items() if not verdict.ok}, {})

    def test_blocks_in_their_order_and_the_anchor_first(self):
        outcome = self.outcome
        self.assertEqual([record.id for record in outcome.records], outcome.plan.blocks["order"])
        self.assertEqual([record.id for record in outcome.records], ["U1_mcu", "Q1_bridge", "U2_buck"])
        for record in outcome.records:
            first = record.standing.parts[0]
            self.assertEqual((first.ref, first.kind, first.how), (record.anchor, "anchor", "anchor"))
            self.assertEqual(record.to_place, record.parts)

    def test_every_rule_distance_is_kept(self):
        data = self.outcome.as_dict()
        self.assertEqual((data["over_a_limit"], data["break_a_hard_rule"]), ([], []))
        self.assertEqual(data["kept"], {"anchor": [3, 3], "bridge_cap": [1, 1], "bulk": [3, 3], "crystal": [1, 1],
                                        "decoupling": [2, 2], "fet": [1, 1], "gate_part": [1, 1], "inductor": [1, 1],
                                        "load_cap": [2, 2], "resistor": [1, 1]})
        # measured again on the pads: both supply pins of U1 have a 100 nF capacitor within 1.0 mm (check E4)
        parts = self.outcome.model.parts
        small = [pad.polygon() for ref in ("C1", "C2") for pad in parts[ref].fp.pads if pad.net == "+3V3"]
        for pad in parts["U1"].fp.pads:
            if pad.net == "+3V3":
                self.assertLessEqual(pad.polygon().distance(unary_union(small)), 1.0, pad.name)
        # the capacitors of a set are placed as a set
        self.assertEqual({part.ref: part.how for part in self.outcome.parts() if part.kind in ("decoupling", "load_cap")},
                         {"C1": "set", "C2": "set", "C4": "set", "C5": "set"})

    def test_via_sites_are_measured_after_every_block(self):
        outcome = self.outcome
        self.assertIsNotNone(outcome.start)
        sites = [outcome.start.via_sites] + [record.standing.measure.via_sites for record in outcome.records]
        self.assertTrue(all(later < earlier for earlier, later in zip(sites, sites[1:])), sites)
        self.assertEqual(outcome.end.numbers(), outcome.records[-1].standing.measure.numbers())
        self.assertEqual([len(record.attempts) for record in outcome.records], [1, 1, 1])
        self.assertIn("via sites left", outcome.lines[-1])

    def test_the_report_says_which_block_the_last_measure_belongs_to(self):
        """D-208: how many blocks have their measure, and the block the 'via sites left' number was measured after."""
        measured = self.outcome.as_dict()["measured"]
        self.assertEqual(measured["measured"], ["U1_mcu", "Q1_bridge", "U2_buck"])
        self.assertEqual((measured["blocks"], measured["with_parts_to_place"]), (3, 3))
        self.assertEqual((measured["placed_in_a_hurry"], measured["nothing_to_place"], measured["end_after"]),
                         ([], [], "U2_buck"))
        report = self.outcome.report()
        self.assertIn("after the last block (U2_buck); each of the 3 blocks that had parts to place has its measure", report)
        self.assertNotIn("HURRY", report)
        self.assertFalse(any("HURRY" in line for line in self.outcome.lines))
        self.assertEqual([record.hurried for record in self.outcome.records], [False, False, False])
        self.assertEqual([record.unmeasured for record in self.outcome.records], [False, False, False])
        # B-504R (a): the summary counts the blocks placed without their measure, sets or second try ALSO WHEN IT IS 0
        self.assertEqual((measured["without_their_measure"], measured["without_measure_sets_or_second_try"]), ([], []))
        self.assertTrue(measured["measure_asked"])
        said = [line for line in report.splitlines()
                if line.startswith("Blocks placed without their measure, sets or second try: 0 of 3 - every block")]
        self.assertEqual(len(said), 1, report[:2500])
        self.assertEqual(said[0], measured["said"])
        self.assertLess(report.index(said[0]), report.index("| block | anchor |"), "the count stands in the summary")
        rows = block_rows(report)
        self.assertEqual(sorted(rows), ["Q1_bridge", "U1_mcu", "U2_buck"])
        self.assertTrue(all(rows[block][4] not in ("", "not measured") for block in rows), rows)

    def test_placed_only_is_marked_and_refused(self):
        outcome = self.outcome
        self.assertTrue(outcome.placed_only)
        self.assertEqual(outcome.mark, PLACED_ONLY)
        self.assertEqual(PLACED_ONLY, "PLACED ONLY - not a result (HR-METHOD-01)")
        self.assertEqual(outcome.report().splitlines()[0], "# " + PLACED_ONLY)
        self.assertEqual(outcome.as_dict()["mark"], PLACED_ONLY)
        self.assertEqual([record.routed for record in outcome.records], [None, None, None])
        with self.assertRaisesRegex(PlaceError, "PLACED ONLY"):
            outcome.assert_result()

    def test_the_layer_plan_is_decided_first(self):
        self.assertTrue(self.outcome.lines[0].startswith("layer plan: F.Cu "))        # HR-METHOD-02
        self.assertIn("Layer plan (decided before the first part was placed, HR-METHOD-02)", self.outcome.report())
        with self.assertRaisesRegex(PlaceError, "HR-METHOD-02"):
            Loop(Project.open(FIXTURE), fixture_classes(), layer_plan={"layers": []}).run()

    def test_a_place_is_kept_for_every_anchor_before_the_first_block(self):
        lines = self.outcome.lines
        kept = "floor plan: a place is kept for 1 anchors (U1)"     # the SO-8; the two SOT-23 are small: placed in their turn
        self.assertIn(kept, lines)
        self.assertLess(lines.index(kept), next(number for number, line in enumerate(lines) if line.startswith("U1_mcu:")))
        self.assertEqual((self.worker.reserved, self.worker.claims), ({}, {}))      # every anchor was placed for good
        # without the floor plan the anchors are placed as their blocks come: every part still gets its place
        _worker, plain = run_fixture(floorplan=False, measure=False)
        self.assertEqual(plain.unplaced, [])
        self.assertNotIn(kept, plain.lines)

    def test_nothing_is_written(self):
        self.assertEqual(sha(FIXTURE), self.before)
        self.assertEqual(sorted(path.name for path in FIXTURE.parent.iterdir()), self.files)

    def test_two_runs_give_the_same_moves(self):
        _worker, again = run_fixture()
        self.assertEqual(again.moves(), self.outcome.moves())
        self.assertEqual(places(again), places(self.outcome))
        self.assertEqual(len(self.outcome.moves()), 16)

    def test_starved_pads(self):
        """What counts as starved by a block: a pad of an EARLIER block that lost its last via site, and a pad of
        the block itself only when copper of another part lies within reach of it."""
        worker, outcome = self.worker, self.outcome
        model = outcome.model
        todo = [part.ref for part in outcome.records[-1].standing.parts]              # the block placed last
        self.assertEqual(sorted(todo), ["C6", "C7", "L1", "U2"])
        reach = 1.6 + model.clearance_max
        own_pads = [pad for ref in todo for pad in model.parts[ref].fp.pads]
        hemmed = sorted(pad.name for pad in own_pads
                        if any(other.polygon().distance(Point(pad.pos)) <= reach
                               for ref, part in model.parts.items() if ref != pad.fp.ref for other in part.fp.pads))
        alone = sorted(pad.name for pad in own_pads if pad.name not in hemmed)
        self.assertTrue(hemmed and alone, (hemmed, alone))                            # the fixture has both kinds
        earlier = "U1.4"
        kept = worker.before
        try:
            worker.before = Measure(0.0, frozenset({"J1.1"}), 0.0, 0, 0, 0.0)
            after = Measure(0.0, frozenset({pad.name for pad in own_pads} | {earlier, "J1.1"}), 0.0, 0, 0, 0.0)
            self.assertEqual(worker._starved(after, todo), sorted(hemmed + [earlier]))
        finally:
            worker.before = kept


class TestTakenBack(unittest.TestCase):
    def test_a_starving_block_is_placed_again_with_more_room(self):
        class Starving(Loop):
            asked = 0

            def _starved(self, after, todo):
                self.asked += 1
                return ["U1.1", "C1.2"] if self.asked == 1 else []

        worker, outcome = run_fixture(kind=Starving)
        first = outcome.records[0]
        self.assertEqual([(attempt.number, attempt.margin, attempt.starved) for attempt in first.attempts],
                         [(1, 0.05, ["U1.1", "C1.2"]), (2, 0.25, [])])
        self.assertEqual(first.kept, 2)
        self.assertEqual(first.attempts[1].way, "with 0.25 mm of room between its parts")
        self.assertEqual(first.attempts[0].anchor_place, first.attempts[1].anchor_place)
        said = [line for line in outcome.lines if "taken back" in line]
        self.assertEqual(len(said), 1)
        self.assertIn("U1_mcu: try 1 is taken back (2 pads lost their via site (U1.1, C1.2)); placed again with 0.25 mm "
                      "of room between its parts", said[0])
        self.assertEqual(outcome.as_dict()["blocks_placed_again"], ["U1_mcu"])
        # with more room the parts of the block stand further apart, and every one of them is still legal
        self.assertEqual(outcome.unplaced, [])
        verdicts = legal.check_all(outcome.model, margin=0.0)
        self.assertTrue(all(verdict.ok for verdict in verdicts.values()))
        # the faults of a try decide: the try without starved pads stands
        self.assertLess(first.attempts[1].key(), first.attempts[0].key())

    def test_a_block_that_starves_an_earlier_part_is_placed_elsewhere(self):
        class StarvesTheConnector(Loop):
            asked = 0

            def _starved(self, after, todo):
                self.asked += 1
                return ["J1.1"] if self.asked == 1 else []          # a pad of the fixed connector lost its via site

        _worker, outcome = run_fixture(kind=StarvesTheConnector)
        first = outcome.records[0]
        self.assertEqual([(attempt.number, attempt.margin, attempt.starved) for attempt in first.attempts],
                         [(1, 0.05, ["J1.1"]), (2, 0.05, [])])
        self.assertTrue(first.attempts[1].way.startswith("at the next place of its anchor"))
        self.assertNotEqual(first.attempts[0].anchor_place[:2], first.attempts[1].anchor_place[:2])
        self.assertEqual(first.kept, 2)
        self.assertIn("U1_mcu: try 1 is taken back (1 pads lost their via site (J1.1)); placed again at the next place "
                      "of its anchor", " ".join(outcome.lines))
        self.assertEqual(outcome.unplaced, [])

    def test_more_room_that_does_not_help_is_not_kept(self):
        class AlwaysStarving(Loop):
            def _starved(self, after, todo):
                return ["U1.1"] if "U1" in todo else []

        _worker, outcome = run_fixture(kind=AlwaysStarving, measure=True)
        first = outcome.records[0]
        # one try with more room; it helps nothing, so no third one, and the first try stands
        self.assertEqual([attempt.margin for attempt in first.attempts], [0.05, 0.25])
        self.assertEqual(first.kept, 1)
        self.assertIn("U1_mcu: try 2 is taken back", " ".join(outcome.lines))
        self.assertIn("try 1 stands", " ".join(outcome.lines))
        self.assertEqual({part.ref: part.place for part in first.standing.parts},
                         {ref: outcome.model.parts[ref].pose for ref in [part.ref for part in first.standing.parts]})
        self.assertEqual(outcome.unplaced, [])


class TestRouter(unittest.TestCase):
    """The routing of a block is a callable that is plugged in."""

    def test_called_when_the_parts_of_a_block_stand(self):
        calls = []

        def route_block(block, worker):
            placed = all(worker.plan.is_placed(ref) for ref in block["parts"])
            later = [ref for other in worker.plan.blocks["blocks"] if other["order"] > block["order"]
                     for ref in other["parts"] if worker.plan.is_placed(ref) and not worker.model.parts[ref].fixed]
            calls.append((block["id"], placed, later))
            return True

        _worker, outcome = run_fixture(route_block, measure=False)
        self.assertEqual(calls, [("U1_mcu", True, []), ("Q1_bridge", True, []), ("U2_buck", True, [])])   # HR-METHOD-01
        self.assertFalse(outcome.placed_only)
        self.assertEqual(outcome.mark, "")
        self.assertEqual([record.routed for record in outcome.records], [True, True, True])
        self.assertEqual(outcome.report().splitlines()[0], "# Block loop")
        outcome.assert_result()                                     # does not raise

    def test_a_place_that_cannot_be_routed_is_not_accepted(self):
        seen = []

        def route_block(block, worker):
            fp = worker.model.parts[block["anchor"]].fp
            seen.append((block["id"], round(fp.x, 2), round(fp.y, 2)))
            return {"ok": not (block["id"] == "Q1_bridge" and len([entry for entry in seen if entry[0] == "Q1_bridge"]) == 1)}

        _worker, outcome = run_fixture(route_block, measure=False)
        bridge = outcome.records[1]
        self.assertEqual([attempt.routed for attempt in bridge.attempts], [False, True])            # HR-METHOD-07
        self.assertEqual((bridge.kept, bridge.routed), (2, True))
        self.assertNotEqual(bridge.attempts[0].anchor_place[:2], bridge.attempts[1].anchor_place[:2])
        self.assertTrue(bridge.attempts[1].way.startswith("at the next place of its anchor"))
        self.assertIn("Q1_bridge: try 1 is taken back (not routed)", " ".join(outcome.lines))
        self.assertEqual([entry[0] for entry in seen], ["U1_mcu", "Q1_bridge", "Q1_bridge", "U2_buck"])
        self.assertNotEqual(seen[1][1:], seen[2][1:])
        outcome.assert_result()

    def test_a_block_that_is_never_routed_is_no_result(self):
        _worker, outcome = run_fixture(lambda block: block["id"] != "U2_buck", measure=False)      # one argument: the block
        last = outcome.records[-1]
        self.assertFalse(last.routed)
        self.assertEqual(len(last.attempts), Options().attempts_max)
        self.assertTrue(all(attempt.routed is False for attempt in last.attempts))
        self.assertEqual(outcome.unplaced, [])                       # the parts stand, but the board is no result
        with self.assertRaisesRegex(PlaceError, r"could not be routed \(U2_buck\) \(HR-METHOD-07\)"):
            outcome.assert_result()

    def test_the_router_is_told_when_a_block_was_placed_in_a_hurry(self):
        """D-208: a block placed in a hurry is not an accepted block - the router that is plugged in can see it."""
        told = []

        def route_block(block, worker):
            told.append((block["id"], worker.in_a_hurry, worker.not_measured))
            return True

        _worker, outcome = run_fixture(route_block, kind=HurriedAfterTheFirstBlock, time_limit_s=3600.0)
        self.assertEqual(told, [("U1_mcu", False, False), ("Q1_bridge", True, False), ("U2_buck", True, False)])
        self.assertEqual([record.hurried for record in outcome.records], [False, True, True])
        self.assertEqual([record.unmeasured for record in outcome.records], [False, False, False])
        # B-504R: ... and when a block has no measure (so near the limit that not even the measure is made)
        del told[:]
        _worker, outcome = run_fixture(route_block, kind=AtTheLimitAfterTheFirstBlock, time_limit_s=3600.0)
        self.assertEqual(told, [("U1_mcu", False, False), ("Q1_bridge", True, True), ("U2_buck", True, True)])
        self.assertEqual([record.unmeasured for record in outcome.records], [False, True, True])
        del told[:]
        _worker, outcome = run_fixture(route_block, kind=NoMeasureAfterTheFirstBlock, time_limit_s=3600.0)
        self.assertEqual(told, [("U1_mcu", False, False), ("Q1_bridge", False, True), ("U2_buck", False, True)])
        self.assertEqual([record.hurried for record in outcome.records], [False, False, False])


class TestTimeLimit(unittest.TestCase):
    def test_a_used_up_time_limit_still_places_every_part(self):
        _worker, outcome = run_fixture(time_limit_s=1e-6)
        self.assertEqual(outcome.unplaced, [])
        self.assertEqual([len(record.attempts) for record in outcome.records], [1, 1, 1])
        self.assertTrue(all(record.standing.measure is not None for record in outcome.records))  # measured all the same
        self.assertTrue(all(part.how != "set" for part in outcome.parts()))                      # nor for sets
        self.assertIn("floor plan: no more places are kept - the time limit is near", outcome.lines)   # nor a floor plan
        self.assertFalse(any(line.startswith("floor plan: a place is kept") for line in outcome.lines))
        verdicts = legal.check_all(outcome.model)
        self.assertTrue(all(verdict.ok for verdict in verdicts.values()))

    def test_at_a_used_up_limit_every_block_is_still_measured(self):
        """B-504R (b): the measure is made after EVERY block, however near the limit - also when the limit is used up
        before the first block (the default, `Options.measure_share` None). All three blocks are placed in a hurry,
        all three have their measure, and the summary says both."""
        _worker, outcome = run_fixture(time_limit_s=1e-6)
        measured = outcome.as_dict()["measured"]
        self.assertEqual([record.hurried for record in outcome.records], [True, True, True])
        self.assertEqual([record.unmeasured for record in outcome.records], [False, False, False])
        self.assertEqual(measured["measured"], ["U1_mcu", "Q1_bridge", "U2_buck"])
        self.assertEqual((measured["without_their_measure"], measured["no_measure_from_s"], measured["end_after"]),
                         ([], None, "U2_buck"))
        self.assertEqual(measured["without_measure_sets_or_second_try"], ["U1_mcu", "Q1_bridge", "U2_buck"])
        report = outcome.report()
        named = [line for line in report.splitlines()
                 if line.startswith("Blocks placed without their measure, sets or second try: 3 of 3.")]
        self.assertEqual(len(named), 1, report[:2500])
        self.assertTrue(named[0].endswith("WITHOUT THEIR MEASURE (the measure is made after every block, however near "
                                          "the time limit): 0."), named[0])
        self.assertTrue(all(cells[4] not in ("", "not measured") for cells in block_rows(report).values()))
        self.assertFalse(any("WITHOUT ITS MEASURE" in line for line in outcome.lines))

    def test_a_used_up_time_limit_is_said_block_by_block_and_takes_seconds(self):
        """D-208 with a real limit that is used up before the first block, for a caller that names a share of the
        limit from which on not even the measure is made (`Options.measure_share` 0.95): every block is placed in a
        hurry and without its measure; the summary counts both and names all three, and the whole run takes seconds."""
        began = time.perf_counter()
        _worker, outcome = run_fixture(time_limit_s=1e-6, measure_share=0.95)
        seconds = time.perf_counter() - began
        measured = outcome.as_dict()["measured"]
        self.assertEqual(measured["measured"], [])
        self.assertEqual([entry["block"] for entry in measured["placed_in_a_hurry"]], ["U1_mcu", "Q1_bridge", "U2_buck"])
        self.assertEqual(measured["without_their_measure"], ["U1_mcu", "Q1_bridge", "U2_buck"])
        self.assertEqual(measured["without_measure_sets_or_second_try"], ["U1_mcu", "Q1_bridge", "U2_buck"])
        self.assertIsNone(measured["end_after"])
        self.assertEqual([record.hurried for record in outcome.records], [True, True, True])
        self.assertEqual([record.unmeasured for record in outcome.records], [True, True, True])
        report = outcome.report()
        self.assertIn("NO block was measured after it", report)
        self.assertNotIn("after the last block", report)
        named = [line for line in report.splitlines()
                 if line.startswith("Blocks placed without their measure, sets or second try: 3 of 3.")]
        self.assertEqual(len(named), 1, report[:2500])
        self.assertRegex(named[0], r"IN A HURRY - one by one, without sets, repairs or a second try \(.*\): 3 - "
                                   r"U1_mcu \(placed at \d+ s\), Q1_bridge \(placed at \d+ s\), U2_buck \(placed at \d+ s\); "
                                   r"none of them is an accepted block\.")
        self.assertRegex(named[0], r"WITHOUT THEIR MEASURE \(from 0 s on not even the measure is made\): 3 - U1_mcu, "
                                   r"Q1_bridge, U2_buck; a block without its measure is never locked \(HR-METHOD-06\)\.$")
        self.assertEqual({block: cells[4:6] for block, cells in block_rows(report).items()},
                         {block: ["not measured", "not measured"] for block in ("U1_mcu", "Q1_bridge", "U2_buck")})
        self.assertTrue(all("placed in a hurry; not measured" in cells[6] for cells in block_rows(report).values()))
        self.assertEqual(outcome.unplaced, [])
        self.assertLess(seconds, 60.0, "a hurried run of the fixture takes seconds")

    def test_a_block_placed_in_a_hurry_keeps_its_measure_and_is_named(self):
        """B-504R (the owner's order of 2026-12-02): the limit cuts in after the first of three blocks. The two
        blocks after it are placed in a hurry - one by one, no sets, no second try - AND MEASURED like every other
        block: the estimate is kept between two measures, a measure is cheap. The summary counts them (2 of 3 in a
        hurry, 0 without their measure) and names them."""
        _worker, outcome = run_fixture(kind=HurriedAfterTheFirstBlock, time_limit_s=3600.0)
        first, second, third = outcome.records
        self.assertEqual([record.hurried for record in outcome.records], [False, True, True])
        self.assertEqual([record.unmeasured for record in outcome.records], [False, False, False])
        self.assertTrue(all(record.standing.measure is not None for record in outcome.records))
        self.assertTrue(all(part.how != "set" for record in (second, third) for part in record.standing.parts))
        self.assertEqual([len(record.attempts) for record in (second, third)], [1, 1])       # no second try in a hurry
        self.assertEqual(outcome.unplaced, [])                                   # every part still has its place
        self.assertTrue(all(verdict.ok for verdict in legal.check_all(outcome.model).values()))
        measured = outcome.as_dict()["measured"]
        self.assertEqual((measured["blocks"], measured["with_parts_to_place"]), (3, 3))
        self.assertEqual(measured["measured"], ["U1_mcu", "Q1_bridge", "U2_buck"])
        self.assertEqual([entry["block"] for entry in measured["placed_in_a_hurry"]], ["Q1_bridge", "U2_buck"])
        self.assertEqual((measured["without_their_measure"], measured["without_measure_sets_or_second_try"]),
                         ([], ["Q1_bridge", "U2_buck"]))
        self.assertEqual((measured["end_after"], measured["time_limit_s"], measured["in_a_hurry_from_s"],
                          measured["no_measure_from_s"]), ("U2_buck", 3600.0, 2880.0, None))
        self.assertEqual(outcome.end.numbers(), third.standing.measure.numbers())      # 'end' IS the measure of the last block
        sites = [outcome.start.via_sites] + [record.standing.measure.via_sites for record in outcome.records]
        self.assertTrue(all(later < earlier for earlier, later in zip(sites, sites[1:])), sites)
        report = outcome.report()
        self.assertIn("after the last block (U2_buck); each of the 3 blocks that had parts to place has its measure", report)
        named = [line for line in report.splitlines()
                 if line.startswith("Blocks placed without their measure, sets or second try: 2 of 3.")]
        self.assertEqual(len(named), 1, report[:2500])
        self.assertIn("IN A HURRY - one by one, without sets, repairs or a second try (from 2880 s of the time limit of "
                      "3600 s on the parts of a block are only placed, so that every part still gets a place): 2 - ", named[0])
        self.assertRegex(named[0], r"Q1_bridge \(placed at \d+ s\), U2_buck \(placed at \d+ s\); none of them is an accepted block\.")
        self.assertTrue(named[0].endswith("WITHOUT THEIR MEASURE (the measure is made after every block, however near the "
                                          "time limit): 0."), named[0])
        rows = block_rows(report)
        self.assertTrue(all(rows[block][4] not in ("", "not measured") for block in rows), rows)
        self.assertEqual(rows["U2_buck"][4], str(third.standing.measure.numbers()["via_sites"]))
        self.assertIn("placed in a hurry", rows["U2_buck"][6])
        self.assertNotIn("not measured", rows["U2_buck"][6])
        said = [line for line in outcome.lines if "PLACED IN A HURRY" in line]
        self.assertEqual([line.split(":")[0] for line in said], ["Q1_bridge", "U2_buck"])
        self.assertTrue(all("not an accepted block; the via sites after it are measured" in line
                            and "of the 3600 s had passed" in line for line in said), said)
        self.assertFalse(any("WITHOUT ITS MEASURE" in line for line in outcome.lines))
        as_dict = outcome.as_dict()["blocks"]
        self.assertEqual([entry["placed_in_a_hurry"] for entry in as_dict], [False, True, True])
        self.assertEqual([entry["without_its_measure"] for entry in as_dict], [False, False, False])
        self.assertEqual([attempt["placed_in_a_hurry"] for entry in as_dict for attempt in entry["attempts"]], [False, True, True])
        self.assertTrue(all("measure" in attempt for entry in as_dict for attempt in entry["attempts"]))

    def test_blocks_without_their_measure_are_named_and_the_last_measure_has_its_block(self):
        """D-208 / B-504R: a caller names a share of the limit from which on not even the measure is made
        (`Options.measure_share` 0.95; here it is reached after the first block). The report says how many blocks
        have their measure, names the blocks without it, and says which block the 'via sites left' number was
        measured after."""
        _worker, outcome = run_fixture(kind=AtTheLimitAfterTheFirstBlock, time_limit_s=3600.0, measure_share=0.95)
        first, second, third = outcome.records
        self.assertEqual([record.hurried for record in outcome.records], [False, True, True])
        self.assertEqual([record.unmeasured for record in outcome.records], [False, True, True])
        self.assertIsNotNone(first.standing.measure)
        self.assertEqual([second.standing.measure, third.standing.measure], [None, None])
        self.assertEqual(outcome.unplaced, [])
        measured = outcome.as_dict()["measured"]
        self.assertEqual((measured["measured"], measured["without_their_measure"]), (["U1_mcu"], ["Q1_bridge", "U2_buck"]))
        self.assertEqual(measured["without_measure_sets_or_second_try"], ["Q1_bridge", "U2_buck"])
        self.assertEqual(measured["end_after"], "U1_mcu")
        self.assertEqual(outcome.end.numbers(), first.standing.measure.numbers())      # 'end' IS the measure of that block
        report = outcome.report()
        self.assertIn("after block U1_mcu, the LAST BLOCK THAT WAS MEASURED: 1 of the 3 blocks that had parts to place "
                      "have their measure", report)
        self.assertNotIn("after the last block", report)
        named = [line for line in report.splitlines()
                 if line.startswith("Blocks placed without their measure, sets or second try: 2 of 3.")]
        self.assertEqual(len(named), 1, report[:2500])
        self.assertTrue(named[0].endswith("WITHOUT THEIR MEASURE (from 3420 s on not even the measure is made): 2 - Q1_bridge, "
                                          "U2_buck; a block without its measure is never locked (HR-METHOD-06)."), named[0])
        rows = block_rows(report)
        self.assertEqual((rows["Q1_bridge"][4:6], rows["U2_buck"][4:6]), (["not measured"] * 2, ["not measured"] * 2))
        self.assertNotIn(rows["U1_mcu"][4], ("", "not measured"))
        self.assertIn("placed in a hurry; not measured", rows["U2_buck"][6])
        said = [line for line in outcome.lines if "PLACED WITHOUT ITS MEASURE" in line]
        self.assertEqual([line.split(":")[0] for line in said], ["Q1_bridge", "U2_buck"])
        self.assertTrue(all("it is never locked" in line for line in said), said)
        # ... and a loop that is told not to measure at all says so for every block
        _worker, plain = run_fixture(floorplan=False, measure=False)
        told = plain.as_dict()["measured"]
        self.assertEqual((told["measure_asked"], told["measured"], len(told["without_their_measure"])), (False, [], 3))
        self.assertIn("WITHOUT THEIR MEASURE (the loop was run without the measure): 3 - ", plain.report())

    def test_in_a_hurry_an_anchor_takes_the_place_that_was_kept_for_it(self):
        """When the time limit is near, the anchor of a block is not searched over the whole board a second
        time: it takes the place of the floor plan (on video_4layer one such search costs 5 to 20 s, 35 times)."""
        worker = Loop(Project.open(FIXTURE), fixture_classes(), None, None, 3600.0, options=Options(measure=False))
        worker._prepare()
        self.assertEqual(sorted(worker.reserved), ["U1"])                        # the floor plan kept a place for U1
        kept = worker.reserved["U1"]
        searched = []
        search = worker._anchor_places
        worker._anchor_places = lambda block_id: searched.append(block_id) or search(block_id)
        worker.time_limit_s = 1e-6                                               # from now on the loop is in a hurry
        self.assertTrue(worker.hurried)
        records = [worker._block(block_id) for block_id in worker.plan.blocks["order"]]
        self.assertEqual(searched, ["Q1_bridge", "U2_buck"])                     # no place was kept for these two
        self.assertEqual(records[0].standing.parts[0].place, kept)
        self.assertEqual((worker.reserved, worker.claims), ({}, {}))
        self.assertEqual(worker.model.unplaced, [])
        self.assertTrue(all(verdict.ok for verdict in legal.check_all(worker.model).values()))


def peak_working_set_mb():
    """The largest working set this process has had, in MB (Windows' own counter; None elsewhere)."""
    if sys.platform != "win32":
        return None
    from ctypes import wintypes

    class Counters(ctypes.Structure):
        _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD),
                    ("PeakWorkingSetSize", ctypes.c_size_t), ("WorkingSetSize", ctypes.c_size_t),
                    ("QuotaPeakPagedPoolUsage", ctypes.c_size_t), ("QuotaPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t), ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                    ("PagefileUsage", ctypes.c_size_t), ("PeakPagefileUsage", ctypes.c_size_t)]

    kernel, psapi = ctypes.windll.kernel32, ctypes.windll.psapi
    kernel.GetCurrentProcess.restype = wintypes.HANDLE
    psapi.GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(Counters), wintypes.DWORD]
    counters = Counters()
    counters.cb = ctypes.sizeof(Counters)
    psapi.GetProcessMemoryInfo(kernel.GetCurrentProcess(), ctypes.byref(counters), counters.cb)
    return round(counters.PeakWorkingSetSize / 2 ** 20)


def search_on_video() -> dict:
    """In a process of its own, so that the peak of its memory is this search's: the loop's search for the places
    of the first anchor of video_4layer - U11, an IC of 160 pads, on a board of 312 x 107 mm."""
    from pcbx import classify
    manifest = json.loads((ROOT / "bench" / "manifest.json").read_text(encoding="utf-8"))
    row = next(entry for entry in manifest["rows"] if entry["board"] == "video_4layer" and entry["stage"] == "place")
    project = Project.open(ROOT / row["input"])
    worker = Loop(project, classify.classify_nets(project), None, None, None,
                  options=Options(floorplan=False, measure=False))
    worker._prepare()
    plan, model = worker.plan, worker.model
    block_id = plan.blocks["order"][0]
    anchor = plan.block[block_id]["anchor"]
    box = model.outline.bounds
    started = time.perf_counter()
    places = worker._anchor_places(block_id)
    seconds = time.perf_counter() - started
    return {"anchor": anchor, "pads": len(model.parts[anchor].fp.pads),
            "points": candidates._grid_size(box, 1.0), "step": candidates.anchor_step(plan, block_id, 1.0),
            "places": places, "seconds": round(seconds, 1), "peak_mb": peak_working_set_mb(),
            "legal": [bool(model.legal(anchor, *place, margin=worker.options.margin_mm).ok) for place in places]}


class TestBounds(unittest.TestCase):
    """The work of one search is bounded. Measured on video_4layer on 2026-12-01 (312 x 107 mm, ICs of 160 pads):
    legality and scoring cost about 12 us and 5 kB per pad and place, the 1 mm grid of that board is 133 000
    places per anchor - the row took 4 to 8 GB and was stopped before its first block."""

    def test_video_4layer_the_search_that_took_eight_gigabytes(self):
        """The board the bound was made for (the coordinator's D-148: what grows with the board area is tried on
        video_4layer): the places of its first anchor, with the time and the memory of the process."""
        with ProcessPoolExecutor(max_workers=1) as pool:
            result = pool.submit(search_on_video).result()
        self.assertEqual((result["anchor"], result["pads"]), ("U11", 160))
        # in one go this was 33 384 grid points x 4 rotations x 160 pads
        self.assertGreater(result["points"] * result["pads"], 15 * candidates.ANCHOR_WORK_MAX)
        self.assertEqual(result["step"], 8.0)                                    # the first pass: an 8 mm grid
        self.assertEqual(len(result["places"]), Options().anchor_tries)
        self.assertTrue(all(result["legal"]), result["places"])
        self.assertTrue(all(float(value).is_integer() for place in result["places"] for value in place[:2]))
        self.assertTrue(any(place[0] % 8.0 or place[1] % 8.0 for place in result["places"]))    # the second pass: 1 mm
        self.assertLess(result["seconds"], 120.0, result)        # measured: 8.0 s with the PC at 57 - 91 % load
        if result["peak_mb"] is not None:
            self.assertLess(result["peak_mb"], 1500, result)     # measured: 224 MB; a process is ended at 3 GB (D-148)

    def test_an_anchor_on_a_wide_grid_first_and_the_asked_grid_round_its_places(self):
        before, _files, _worker, plain = first_run()
        kept = candidates.ANCHOR_WORK_MAX
        try:
            candidates.ANCHOR_WORK_MAX = 600.0           # the fixture: 2 501 points x 8 / 3 / 5 pads
            worker, outcome = run_fixture()
            steps = {record.anchor: candidates.anchor_step(worker.plan, record.id, 1.0) for record in outcome.records}
        finally:
            candidates.ANCHOR_WORK_MAX = kept
        self.assertEqual(steps, {"U1": 8.0, "Q1": 4.0, "U2": 8.0})
        self.assertEqual(outcome.unplaced, [])
        verdicts = legal.check_all(outcome.model)
        self.assertEqual({ref: verdict.text() for ref, verdict in verdicts.items() if not verdict.ok}, {})
        self.assertEqual(outcome.as_dict()["over_a_limit"], [])
        anchors = {record.anchor: record.standing.parts[0].place for record in outcome.records}
        # the second pass was made: U1 does not stand on the 8 mm grid of its first pass ...
        self.assertTrue(anchors["U1"][0] % 8.0 or anchors["U1"][1] % 8.0, anchors["U1"])
        # ... and here every anchor stands where the 1 mm grid over the whole board puts it
        self.assertEqual(anchors, {record.anchor: record.standing.parts[0].place for record in plain.records})
        self.assertEqual(sha(FIXTURE), before)

    def test_the_last_resort_is_bounded(self):
        worker, _outcome = run_fixture(measure=False)
        pads = len(worker.model.parts["C3"].fp.pads)
        self.assertEqual(pads, 2)
        found = worker._anywhere("C3", worker.options.margin_mm)                 # 60 x 40 mm: the 1 mm grid
        self.assertEqual(sorted(set(np.round(np.diff(np.unique(found.xs)), 4).tolist())), [1.0])
        worker.options.anywhere_work = 3000.0            # 2 400 places x 2 pads are too many: the 2 mm grid instead
        wide = worker._anywhere("C3", worker.options.margin_mm)
        self.assertEqual(sorted(set(np.round(np.diff(np.unique(wide.xs)), 4).tolist())), [2.0])
        self.assertLessEqual(wide.tested / len(candidates.ROTATIONS) * pads, 3000.0)
        self.assertTrue(set(zip(wide.xs.tolist(), wide.ys.tolist(), wide.rots.tolist()))
                        <= set(zip(found.xs.tolist(), found.ys.tolist(), found.rots.tolist())))
        worker.options.anywhere_work = 1.0               # no grid fits: no last resort, and no endless search
        self.assertIsNone(worker._anywhere("C3", worker.options.margin_mm))
        # when the time limit is near, a grid of the last resort has `hurry_points` places at most
        worker.options.anywhere_work = Options().anywhere_work
        worker.options.hurry_points = 700                # the 1 mm grid of the fixture has 2 400
        self.assertFalse(worker.hurried)
        calm = worker._anywhere("C3", worker.options.margin_mm)
        self.assertEqual(sorted(set(np.round(np.diff(np.unique(calm.xs)), 4).tolist())), [1.0])      # no hurry: as before
        worker.time_limit_s = 1e-6
        self.assertTrue(worker.hurried)
        quick = worker._anywhere("C3", worker.options.margin_mm)
        self.assertEqual(sorted(set(np.round(np.diff(np.unique(quick.xs)), 4).tolist())), [2.0])
        self.assertEqual(Options().hurry_points, candidates.POINTS_MAX)


class TestSave(unittest.TestCase):
    def test_the_moves_go_to_a_copy_through_kicad(self):
        before, _files, _worker, outcome = first_run()
        folder = OUT / "save"
        if folder.exists():
            shutil.rmtree(folder)
        written = outcome.save(folder / "place_loop_placed.kicad_pcb")
        self.assertTrue(written.is_file())
        self.assertEqual(sha(FIXTURE), before)
        report = (folder / "place_loop_placed.loop.md").read_text(encoding="utf-8")
        self.assertEqual(report.splitlines()[0], "# " + PLACED_ONLY)
        # the file KiCad wrote has every part where the model has it, and none off the board
        shutil.copyfile(FIXTURE.with_suffix(".kicad_pro"), folder / "place_loop_placed.kicad_pro")
        model = Model.open(Project.open(written), classes=fixture_classes())
        self.assertEqual(model.unplaced, [])
        for part in outcome.parts():
            fp = model.parts[part.ref].fp
            self.assertEqual((round(fp.x, 4), round(fp.y, 4), fp.rot, fp.side), part.place, part.ref)
        with self.assertRaises(Exception):
            outcome.save(FIXTURE)                                    # never the input (HR-OUT-01)
        self.assertEqual(sha(FIXTURE), before)


def supply_pins_without_capacitor(model, holder: str, limit: float = 1.0) -> list:
    """Check E4 worked out on the pads: the power input pins of an IC that have no capacitor of 1 uF or less
    between their net and ground within `limit` mm, copper to copper."""
    ground = {"GND"}
    out = []
    for pad in model.parts[holder].fp.pads:
        if (pad.pintype or "").split("+")[0] != "power_in" or not pad.net or pad.net in ground:
            continue
        copper = []
        for ref, part in model.parts.items():
            nets = {other.net for other in part.fp.pads}
            value = farads(part.fp.value)
            if ref.startswith("C") and pad.net in nets and nets & ground and value is not None and value <= 1e-6:
                copper.extend(other.polygon() for other in part.fp.pads if other.net == pad.net)
        if copper and pad.polygon().distance(unary_union(copper)) > limit + 1e-9:
            out.append(pad.name)
    return out


class TestCase054(unittest.TestCase):
    """CASE-054: placed one at a time, the last capacitors of a crowded IC find their pin built in."""

    @classmethod
    def setUpClass(cls):
        from pcbx import classify
        cls.project = Project.open(RP2040)
        cls.classes = classify.classify_nets(cls.project)
        cls.outcome = loop(cls.project, cls.classes, None, options=Options(measure=False))

    def test_all_twelve_capacitors_within_one_millimetre(self):
        outcome = self.outcome
        self.assertEqual(outcome.unplaced, [])
        self.assertEqual(len(outcome.parts()), 26)
        self.assertEqual(outcome.kept("decoupling"), (12, 12))
        self.assertEqual(outcome.as_dict()["over_a_limit"], [])
        model = outcome.model
        # measured on the pads: every decoupling capacitor within 1.0 mm of a supply pin of its IC ...
        for part in outcome.parts():
            if part.kind != "decoupling":
                continue
            serves = next(block["serves"][part.ref] for block in outcome.plan.blocks["blocks"] if part.ref in block["serves"])
            own = [pad.polygon() for pad in model.parts[part.ref].fp.pads if pad.net == serves["net"]]
            pins = [pad.polygon() for pad in model.parts[serves["at"]].fp.pads if pad.net == serves["net"]]
            self.assertLessEqual(unary_union(own).distance(unary_union(pins)), 1.0 + 1e-9, part.ref)
        # ... and no supply input pin of the three ICs without one (what check E4 asks)
        for holder in ("U1", "U2", "U3"):
            self.assertEqual(supply_pins_without_capacitor(model, holder), [], holder)
        # the eleven pins of U3 and the output pin of its regulator were served by the set, none was given up
        first = outcome.loop.set_searches[0]
        self.assertEqual((first["members"], first["pins"], first["pins_without_a_place"], first["alone"]), (10, 12, [], []))
        verdicts = legal.check_all(model, refs=[part.ref for part in outcome.parts()])     # J3 is fixed 0.2 mm from the edge
        self.assertEqual({ref: verdict.text() for ref, verdict in verdicts.items() if not verdict.ok}, {})

    @unittest.skipIf(QUICK, "PCBX_QUICK=1: a second run of the board")
    def test_one_at_a_time_leaves_pins_without_a_capacitor(self):
        # a project opened anew: the loop goes on from the board as the project has it in memory, and on
        # `self.project` the run of setUpClass has placed every part already (a second run there places nothing)
        again = loop(self.project, self.classes, None, options=Options(measure=False))
        self.assertEqual((len(again.parts()), again.unplaced), (0, []))
        alone = loop(Project.open(RP2040), self.classes, None, options=Options(measure=False, sets=False, repair=False))
        within, total = alone.kept("decoupling")
        self.assertEqual(total, 12)
        # the failure of CASE-054 is still there without sets, in a milder form than when the case was written
        # (then 9 of 12; measured 2026-12-01 with the final order of the stages: 11 of 12 - C13 stands 0.47 mm
        # beyond its limit - and the crystal Y1 ends over its limit; with sets: 12 of 12 and no part over a limit)
        self.assertLess(within, 12)
        self.assertGreaterEqual(within, 9)
        faults = alone.as_dict()["over_a_limit"]
        self.assertTrue(faults)
        self.assertEqual(self.outcome.as_dict()["over_a_limit"], [])
        self.assertEqual(alone.unplaced, [])


def measure_row(board: str) -> dict:
    """One place row of the benchmark: the loop, the copy, KiCad's DRC on it (a process of its own)."""
    from pcbx import classify, kicad
    manifest = json.loads((ROOT / "bench" / "manifest.json").read_text(encoding="utf-8"))
    row = next(entry for entry in manifest["rows"] if entry["board"] == board and entry["stage"] == "place")
    source = ROOT / row["input"]
    before = sha(source)
    project = Project.open(source)
    classes = classify.classify_nets(project)
    outcome = loop(project, classes, None, time_limit_s=row["time_limit_s"])
    folder = OUT / board
    if folder.exists():
        shutil.rmtree(folder)
    folder.mkdir(parents=True)
    kicad.copy_project_context(source.parent, folder, source.stem)
    written = outcome.save(folder / source.name)
    errors = kicad.drc_summary(kicad.drc(written, parity=False))["errors_by_type"]
    inherent = row.get("inherent_errors") or {}
    return {"board": board, "to_place": len(outcome.parts()), "unplaced": outcome.unplaced,
            "unplaced_in_the_file": Model.open(Project.open(written), classes=classes).unplaced,
            "above_inherent": {name: [errors.get(name, 0), inherent.get(name, 0)] for name in PLACEMENT_ERRORS
                               if errors.get(name, 0) > inherent.get(name, 0)},
            "mark": outcome.mark, "input_unchanged": sha(source) == before, "seconds": round(outcome.seconds, 1)}


class TestPlaceRows(unittest.TestCase):
    @unittest.skipIf(QUICK, "PCBX_QUICK=1: the tier 1 place rows take minutes")
    def test_tier_1_rows(self):
        manifest = json.loads((ROOT / "bench" / "manifest.json").read_text(encoding="utf-8"))
        boards = [row["board"] for row in manifest["rows"] if row["stage"] == "place" and row["tier"] == 1]
        self.assertEqual(len(boards), 6)
        with ProcessPoolExecutor(max_workers=pool_size()) as pool:
            rows = list(pool.map(measure_row, boards))
        for row in rows:
            with self.subTest(board=row["board"]):
                self.assertEqual(row["unplaced"], [])
                self.assertEqual(row["unplaced_in_the_file"], [])                 # every movable part on the board
                self.assertEqual(row["above_inherent"], {})                       # KiCad: courtyards, clearances
                self.assertEqual(row["mark"], PLACED_ONLY)
                self.assertTrue(row["input_unchanged"])


if __name__ == "__main__":
    unittest.main()
