"""
The measure of the block loop, kept between two tries (pcbx.place.measure) - task B-504R.

`Kept` has to give THE SAME NUMBERS as a fresh pcbx.congestion.Congestion of the same board - every array, cell for
cell, every list, the cost to the last bit - because the loop decides between two tries of a block by them:

  * the search round an obstacle, compiled, finds the way and the price of Congestion._search on price fields full
    of equal prices (where the order of the heap decides); the compiled prices of the borders and the compiled way
    with at most two bends are those of Congestion._prices and Congestion._best_way on made-up loads;
  * the first time a Kept IS a Congestion; after parts were moved, turned, flipped, taken off the board, after
    tracks and vias were laid, lifted and taken back, `again()` is a fresh Congestion - and it drew a few windows,
    not the board;
  * what is not a part, a track or a via (a zone, a rule) makes it draw everything again - the same numbers still;
  * supply regions on an inner layer (the 6-layer H743 checkpoint, five regions; the refined rule N-023 and the
    literal one): a through-hole part moved into a region, a via laid in it;
  * footprints with rule areas of their own (royalblue54l_feather) that move with them;
  * the loop itself: every measure of every try of the fixture is a fresh Congestion, and a measure keeps the via
    sites of its moment, not the estimate;
  * the placer with the real router: tracks and vias are laid, taken back and locked between the measures - every
    measure is a fresh Congestion still.

PCBX_QUICK=1 leaves out the H743 checkpoint (a minute).
"""
import os
import random
import unittest
from pathlib import Path

import numpy as np

from pcbx.board import Board
from pcbx.congestion import SEARCH_CELLS, STEP_COST, Congestion
from pcbx.place import measure
from pcbx.place.loop import Loop, Options
from pcbx.place.measure import Kept, Sites
from pcbx.project import Project
from pcbx.tests.test_congestion import CHECKPOINTS, Work, checkpoint, fixture

ROOT = Path(__file__).resolve().parent.parent.parent
QUICK = os.environ.get("PCBX_QUICK") == "1"
LOOP_FIXTURE = ROOT / "pcbx" / "tests" / "fixtures" / "c" / "place_loop.kicad_pcb"
ROYALBLUE = ROOT / "bench" / "boards" / "royalblue54l_feather" / "place" / "RoyalBlue54L-Feather.kicad_pcb"

ARRAYS = ("inside", "on_board", "via_free", "free_track", "border_x", "border_y", "via_capacity", "via_demand",
          "via_demand_all", "set_cap_x", "set_cap_y", "use_x", "use_y", "share_x", "share_y", "utilisation",
          "via_utilisation", "overfull_track", "overfull_via", "overfull", "tight", "xs", "ys")
TABLES = ("via_free_of", "via_free_through", "via_capacity_of", "via_capacity_through", "via_demand_of")
VALUES = ("x0", "y0", "nx", "ny", "fine", "step", "cell", "layers", "signal", "role", "supply_planes", "region_nets",
          "region_rule", "region_widths", "width", "clearance", "via_diameter", "via_drill", "hole_to_copper",
          "hole_to_hole", "edge", "pitch", "via_pitch", "usage_target", "overflow_weight", "via_site_weight",
          "connections", "sets", "inside_of", "paths", "searched", "wire_mm", "vias_wanted", "plane_pads",
          "nets_routed", "nets_on_planes", "no_via_site", "no_via_site_sure", "overflow", "via_overflow", "cost")


def differences(kept, fresh) -> list:
    """What a kept estimate has otherwise than a fresh one of the same board ([] = nothing, to the last bit)."""
    found = []
    for name in ARRAYS:
        if not np.array_equal(getattr(kept, name), getattr(fresh, name)):
            mine, theirs = np.asarray(getattr(kept, name)), np.asarray(getattr(fresh, name))
            count = int((mine != theirs).sum()) if mine.shape == theirs.shape else -1
            found.append(f"{name}: {count} values differ")
    for name in TABLES:
        mine, theirs = getattr(kept, name), getattr(fresh, name)
        if sorted(mine) != sorted(theirs):
            found.append(f"{name}: nets {sorted(mine)} != {sorted(theirs)}")
            continue
        for net in mine:
            if not np.array_equal(mine[net], theirs[net]):
                found.append(f"{name}[{net}]: {int((mine[net] != theirs[net]).sum())} values differ")
    for name in VALUES:
        if getattr(kept, name) != getattr(fresh, name):
            found.append(f"{name}: {str(getattr(kept, name))[:80]} != {str(getattr(fresh, name))[:80]}")
    if [(number, net, id(zone)) for number, net, zone in kept.regions] != \
            [(number, net, id(zone)) for number, net, zone in fresh.regions]:
        found.append("regions")
    if not found and kept.to_dict() != fresh.to_dict():
        found.append("to_dict()")
    return found


def move_about(board, generator: random.Random, refs, count: int) -> list:
    """Move `count` of the parts somewhere: on the board, turned, now and then to the other side or off the board."""
    x0, y0, x1, y1 = board.bounds()
    moved = []
    for ref in generator.sample(list(refs), count):
        fp = board.fp(ref)
        side = fp.side
        if generator.random() < 0.2:
            side = "B" if fp.side == "F" else "F"
        if generator.random() < 0.15:
            place = (x1 + 20.0 + generator.random() * 10.0, y0 + generator.random() * (y1 - y0))       # off the board
        else:
            place = (round(x0 + 2.0 + generator.random() * (x1 - x0 - 4.0), 3),
                     round(y0 + 2.0 + generator.random() * (y1 - y0 - 4.0), 3))
        board.move_footprint(ref, x=place[0], y=place[1], rot=generator.choice([0.0, 90.0, 180.0, 270.0, 45.0]), side=side)
        moved.append(ref)
    return moved


class Prices:
    """What Congestion._search needs of an estimate: its two price arrays (a field made up for the test)."""

    def __init__(self, price_x, price_y):
        self.price_x, self.price_y = price_x, price_y

    def _prices(self, a, b, own, cost, margin):
        assert margin == SEARCH_CELLS
        return self.price_x.copy(), self.price_y.copy(), 0, 0

    _fields = _prices                                          # what Kept._search asks (the compiled prices)


class TestTheSearch(unittest.TestCase):
    def test_the_compiled_search_is_the_search_of_the_estimate(self):
        """Price fields of a few equal prices - where many ways cost the same and the order of the heap decides -,
        walls that cost a thousand times more, fields of one row and of one cell: the same way, cell for cell, and
        the same price, bit for bit."""
        generator = np.random.default_rng(504)
        cases = 0
        for height, width in [(1, 1), (1, 9), (7, 1), (2, 2), (6, 9), (12, 17), (25, 31), (40, 28)]:
            for _ in range(40):
                steps = generator.choice([0.0, 0.0, 0.125, 0.25, 0.5, 0.7300000000000001, 1000.5, 1e9],
                                         size=(2, height, width))
                if generator.random() < 0.3:
                    steps = steps + generator.random(size=steps.shape) * 1e-9          # ... and nearly equal ones
                field = Prices(np.ascontiguousarray(steps[0]), np.ascontiguousarray(steps[1]))
                a = (int(generator.integers(width)), int(generator.integers(height)))
                b = (int(generator.integers(width)), int(generator.integers(height)))
                slow = Congestion._search(field, a, b, 0, 0.3)
                fast = Kept._search(field, a, b, 0, 0.3)
                self.assertEqual(slow, fast, (height, width, a, b))
                self.assertIsNotNone(fast)
                self.assertEqual((fast[0][0], fast[0][-1]), (a, b))
                cases += 1
        self.assertEqual(cases, 320)

    def test_the_compiled_prices_and_ways_are_those_of_the_estimate(self):
        """The prices of the borders (Congestion._prices with _share in it), the way with at most two bends
        (_best_way) and the search (_search) on a real estimate with three sets of layers (nets held to the front,
        nets held to the back, nets that may use both) and made-up loads: empty borders, borders used a little, borders
        far above their capacity, capacities of nothing - and loads that differ by less than the six places the ways
        are compared at. Bit for bit."""
        board, classes, rules, plan = fixture()
        for number, entry in enumerate(rules["nets"].values()):
            if number % 3 == 0:
                entry["layers_allowed"] = ["F.Cu"]
            elif number % 3 == 1:
                entry["layers_allowed"] = ["B.Cu"]
        fields = Kept(board, classes, rules, plan)
        self.assertEqual(len(fields.sets), 3)
        self.assertEqual(sorted(len(inner) for inner in fields.inside_of), [1, 1, 3])
        generator = np.random.default_rng(1206)
        ways = searches = 0
        for trial in range(8):
            for use in (fields.use_x, fields.use_y):
                use[:] = generator.choice([0.0, 0.0, 0.4, 0.8, 1.2, 4.0, 40.0], size=use.shape)
                if trial % 2:
                    use += generator.integers(0, 4, size=use.shape) * 1e-7
            if trial >= 4:
                for capacity in (fields.set_cap_x, fields.set_cap_y):
                    capacity *= generator.choice([0.0, 1.0, 1.0, 1.0], size=capacity.shape)
            for _ in range(50):
                a = (int(generator.integers(fields.nx)), int(generator.integers(fields.ny)))
                b = (int(generator.integers(fields.nx)), int(generator.integers(fields.ny)))
                if generator.random() < 0.3:                  # ... and two cells in one row or one column
                    b = (a[0], b[1]) if generator.random() < 0.5 else (b[0], a[1])
                own = int(generator.integers(len(fields.sets)))
                cost = float(generator.choice([0.4, 0.45, 0.7]))
                for margin in (3, SEARCH_CELLS):
                    slow = Congestion._prices(fields, a, b, own, cost, margin)
                    fast = fields._fields(a, b, own, cost, margin)
                    self.assertEqual(slow[2:], fast[2:])
                    self.assertTrue(np.array_equal(slow[0], fast[0]) and np.array_equal(slow[1], fast[1]),
                                    (trial, a, b, own, cost, margin))
                self.assertEqual(Congestion._best_way(fields, a, b, own, cost), fields._best_way(a, b, own, cost),
                                 (trial, a, b, own, cost))
                ways += 1
                if trial % 4 == 0:                            # the search in Python takes its time: a quarter of the cases
                    self.assertEqual(Congestion._search(fields, a, b, own, cost), fields._search(a, b, own, cost),
                                     (trial, a, b, own, cost))
                    searches += 1
        self.assertEqual((ways, searches), (400, 100))

    def test_a_goal_behind_a_wall(self):
        """One gap in a wall of blocked borders: both searches go through the gap, with the same price."""
        price_x = np.full((9, 12), 0.25)
        price_y = np.full((9, 12), 0.25)
        price_x[:, 5] = 1e9                                   # the borders between column 5 and column 6 ...
        price_x[7, 5] = 0.25                                  # ... but for the one in row 7
        field = Prices(price_x, price_y)
        slow = Congestion._search(field, (1, 1), (10, 1), 0, 0.3)
        fast = Kept._search(field, (1, 1), (10, 1), 0, 0.3)
        self.assertEqual(slow, fast)
        self.assertIn((5, 7), fast[0])
        self.assertIn((6, 7), fast[0])
        self.assertAlmostEqual(fast[1], 0.25 * (len(fast[0]) - 1))
        self.assertEqual(STEP_COST, 1e-3)


class TestKept(unittest.TestCase):
    def test_the_first_time_it_is_the_estimate(self):
        board, classes, rules, plan = fixture()
        kept = Kept(board, classes, rules, plan)
        self.assertEqual(differences(kept, Congestion(board, classes, rules, plan)), [])
        self.assertTrue(kept.drawn["everything"])
        self.assertTrue(kept.same(board, classes, rules, plan))
        self.assertFalse(kept.same(board, classes, dict(rules), plan))
        self.assertFalse(kept.same(Board.load(board.path), classes, rules, plan))
        sites = kept.sites()
        self.assertIsInstance(sites, Sites)
        self.assertEqual(sites.via_capacity.shape, (kept.ny, kept.nx))
        self.assertGreater(kept.margin_mm(), 0.5)
        self.assertLess(kept.margin_mm(), 1.5)                # no region: the edge and half a via, 0.5 + 0.3 + a little

    def test_parts_moved_turned_flipped_and_taken_off(self):
        """Forty times a few parts go somewhere else; each time `again()` is a fresh estimate, and it is made of
        windows: far less than the board is drawn again."""
        board, classes, rules, plan = fixture()
        generator = random.Random(4)
        refs = [fp.ref for fp in board.footprints]
        kept = Kept(board, classes, rules, plan)
        windows, cells, everything = 0, 0, 0
        for step in range(40):
            moved = move_about(board, generator, refs, generator.choice([1, 1, 2, 3]))
            self.assertIs(kept.again(), kept)
            fresh = Congestion(board, classes, rules, plan)
            self.assertEqual(differences(kept, fresh), [], f"step {step}: {moved} moved")
            windows += kept.drawn["windows"]
            cells += kept.drawn["cells"]
            everything += kept.drawn["everything"]
        self.assertGreater(windows, 40)
        self.assertLess(everything, 20)
        self.assertLess(cells, 0.6 * 40 * kept.nx * kept.ny)
        print(f"40 changes: {windows} windows, {cells} of {40 * kept.nx * kept.ny} cells drawn again, "
              f"{everything} times everything")

    def test_nothing_changed_nothing_drawn(self):
        board, classes, rules, plan = fixture()
        kept = Kept(board, classes, rules, plan)
        before = kept.to_dict()
        kept.again()
        self.assertEqual(kept.drawn, {"windows": 0, "cells": 0, "everything": False, "why": ""})
        self.assertEqual(kept.to_dict(), before)
        self.assertEqual(differences(kept, Congestion(board, classes, rules, plan)), [])

    def test_a_part_taken_back_where_it_stood(self):
        """What the loop does with a try that does not stand: the moves are undone - the estimate is the one from
        before, and the sites a measure kept in between are still those of its moment."""
        board, classes, rules, plan = fixture()
        kept = Kept(board, classes, rules, plan)
        first = kept.to_dict()
        ref = board.footprints[0].ref
        mark = board.mark()
        board.move_footprint(ref, x=board.fp(ref).x + 7.0, y=board.fp(ref).y + 3.0, rot=90.0)
        kept.again()
        there = kept.sites()
        sum_there = float(there.via_capacity.sum())
        self.assertEqual(differences(kept, Congestion(board, classes, rules, plan)), [])
        self.assertNotEqual(kept.to_dict(), first)
        board.undo(mark)
        kept.again()
        self.assertEqual(kept.to_dict(), first)
        self.assertEqual(differences(kept, Congestion(board, classes, rules, plan)), [])
        self.assertEqual(float(there.via_capacity.sum()), sum_there)
        self.assertIsNot(there.via_capacity, kept.via_capacity)

    def test_tracks_and_vias_laid_lifted_and_taken_back(self):
        board, classes, rules, plan = fixture()
        kept = Kept(board, classes, rules, plan)
        nets = [net for net in board.nets() if net][:3]
        x0, y0, x1, y1 = board.bounds()
        generator = random.Random(7)
        laid = []
        for step in range(12):
            at = (round(x0 + 3 + generator.random() * (x1 - x0 - 6), 2), round(y0 + 3 + generator.random() * (y1 - y0 - 6), 2))
            to = (round(at[0] + generator.uniform(-6, 6), 2), round(at[1] + generator.uniform(-6, 6), 2))
            net = generator.choice(nets)
            laid.append(board.add_track(net, generator.choice(["F.Cu", "B.Cu"]), at, to, 0.2))
            if step % 3 == 0:
                laid.append(board.add_via(net, to, 0.6, 0.3))
            kept.again()
            self.assertEqual(differences(kept, Congestion(board, classes, rules, plan)), [], f"laid, step {step}")
            self.assertFalse(kept.drawn["everything"])
            self.assertGreaterEqual(kept.drawn["windows"], 1)
        mark = board.mark()
        for item in laid[::2]:
            board.remove(item)
        kept.again()
        self.assertEqual(differences(kept, Congestion(board, classes, rules, plan)), [], "lifted")
        board.undo(mark)                                      # ... and the lifted ones are back
        kept.again()
        self.assertEqual(differences(kept, Congestion(board, classes, rules, plan)), [], "taken back")
        self.assertEqual(len(board.tracks) + len(board.vias), len(laid))

    def test_what_is_not_a_part_makes_it_draw_everything(self):
        """A zone that was not there, another rule: the frame is not what it was - everything is drawn again, and
        the numbers are those of a fresh estimate (which reads the same rules)."""
        board, classes, rules, plan = fixture()
        kept = Kept(board, classes, rules, plan)
        x0, y0, x1, y1 = board.bounds()
        board.add_zone("GND", ["B.Cu"], [(x0 + 5, y0 + 5), (x0 + 25, y0 + 5), (x0 + 25, y0 + 20), (x0 + 5, y0 + 20)])
        kept.again()
        self.assertTrue(kept.drawn["everything"])
        self.assertEqual(differences(kept, Congestion(board, classes, rules, plan)), [])
        kept.again()
        self.assertFalse(kept.drawn["everything"])            # the zone is known now
        for entry in rules["nets"].values():
            entry["clearance_mm"] = 0.25
        kept.again()
        self.assertTrue(kept.drawn["everything"])
        self.assertEqual(kept.clearance, 0.25)
        self.assertEqual(differences(kept, Congestion(board, classes, rules, plan)), [])


class TestFootprintsWithRuleAreas(unittest.TestCase):
    @unittest.skipUnless(ROYALBLUE.exists(), "the benchmark board is not there")
    def test_a_rule_area_moves_with_its_footprint(self):
        """royalblue54l_feather (8 layers): two footprints carry rule areas of their own. Moved on the board and
        flipped, with a few other parts - a fresh estimate each time."""
        board = Board.load(ROYALBLUE)
        with_areas = [fp.ref for fp in board.footprints if fp.zones]
        self.assertGreaterEqual(len(with_areas), 1)
        kept = Kept(board, None, None, None)
        self.assertEqual(differences(kept, Congestion(board, None, None, None)), [])
        generator = random.Random(54)
        others = [fp.ref for fp in board.footprints if not fp.zones]
        for step in range(6):
            moved = move_about(board, generator, with_areas, 1) + move_about(board, generator, others, 2)
            kept.again()
            self.assertEqual(differences(kept, Congestion(board, None, None, None)), [], f"step {step}: {moved}")
            self.assertFalse(kept.drawn["everything"], kept.drawn)


@unittest.skipIf(QUICK, "PCBX_QUICK=1")
@unittest.skipUnless((CHECKPOINTS / "pre_routing").exists(), "the H743 checkpoints are not there")
class TestRegions(unittest.TestCase):
    def test_parts_and_vias_in_supply_regions(self):
        """The 6-layer H743 before its routing: five supply regions on In3.Cu. Under the refined rule (N-023) and the
        literal one: SMD parts moved, a through-hole part moved into the regions (its pads are copper of another net
        on the regions' layer), vias laid in them - a fresh estimate each time, from windows."""
        with Work() as folder:
            board, classes, rules, plan = checkpoint(folder, "pre_routing")
            through = [fp.ref for fp in board.footprints
                       if any(pad.drill and len(pad.copper_layers) > 2 for pad in fp.pads)]
            smd = [fp.ref for fp in board.footprints if fp.ref not in through]
            self.assertTrue(through and smd)
            generator = random.Random(743)
            x0, y0, x1, y1 = board.bounds()
            nets = [net for net in board.nets() if net and "GND" not in net][:4]
            for rule in ("refined", "literal"):
                kept = Kept(board, classes, rules, plan, supply_regions=rule)
                self.assertEqual(len(kept.regions), 5)
                self.assertEqual(differences(kept, Congestion(board, classes, rules, plan, supply_regions=rule)), [])
                if rule == "refined":
                    self.assertGreater(kept.margin_mm(), 1.5)         # the ring of a region reaches farther than a via
                # the board is 36 mm wide and a region's ring reaches 3 mm: the windows of three parts cover most of
                # it. Twice: as the loop uses it (everything is drawn then), and with windows whatever they cover
                for share in (measure.FULL_SHARE, 9.0):
                    kept.full_share = share
                    windows = everything = 0
                    for step in range(4):
                        moved = move_about(board, generator, smd, 2)
                        if step % 2 == 0:
                            moved += move_about(board, generator, through, 1)
                        else:
                            at = (round(x0 + 6 + generator.random() * (x1 - x0 - 12), 2),
                                  round(y0 + 6 + generator.random() * (y1 - y0 - 12), 2))
                            board.add_via(generator.choice(nets), at, 0.45, 0.2)
                            moved.append(f"a via at {at}")
                        kept.again()
                        fresh = Congestion(board, classes, rules, plan, supply_regions=rule)
                        self.assertEqual(differences(kept, fresh), [], f"{rule}, share {share}, step {step}: {moved}")
                        windows += kept.drawn["windows"]
                        everything += kept.drawn["everything"]
                    print(f"{rule}, windows up to {share} of the board: {windows} windows, {everything} of 4 times "
                          f"everything; margin {kept.margin_mm():.2f} mm")
                    if share > 1.0:
                        self.assertEqual(everything, 0)
                        self.assertGreater(windows, 0)


class Checking(Loop):
    """The loop that makes a fresh estimate beside every measure and notes what the kept one has otherwise."""

    def _measure(self):
        result = super()._measure()
        fresh = Congestion(self.model.board, self.classes, self.rules, self.layer_plan, cell_mm=self.options.cell_mm,
                           blocks=self.plan.blocks)
        self.checked = getattr(self, "checked", 0) + 1
        self.unlike = getattr(self, "unlike", []) + differences(self._kept, fresh)
        self.drawn = getattr(self, "drawn", []) + [dict(self._kept.drawn)]
        numbers = (float(fresh.via_capacity[fresh.on_board].sum()), frozenset(fresh.no_via_site_sure), float(fresh.cost),
                   int(fresh.overfull.sum()), int(fresh.overfull_via.sum()), len(fresh.no_via_site))
        if numbers != (result.via_sites, result.without, result.cost, result.overfull, result.overfull_via, result.may_need):
            self.unlike.append(f"the numbers of measure {self.checked}")
        return result


class TestTheLoop(unittest.TestCase):
    def test_every_measure_of_the_loop_is_a_fresh_estimate(self):
        classes = __import__("json").loads(LOOP_FIXTURE.with_suffix(".classes.json").read_text(encoding="utf-8"))
        worker = Checking(Project.open(LOOP_FIXTURE), classes, None, None, None, options=Options())
        outcome = worker.run()
        tries = sum(len(record.attempts) for record in outcome.records)
        self.assertEqual(worker.unlike, [])
        self.assertEqual(worker.checked, tries + 1)                       # every try, and before the first block
        self.assertIsInstance(worker._kept, measure.Kept)
        self.assertTrue(worker.drawn[0]["everything"])
        self.assertLess(sum(1 for entry in worker.drawn[1:] if entry["everything"]), len(worker.drawn) - 1)
        # a measure keeps the via sites of its moment (what the notes on the supply regions read), not the estimate
        for record in outcome.records:
            for attempt in record.attempts:
                self.assertTrue(attempt.measure.fields is None or isinstance(attempt.measure.fields, Sites))
        print(f"{worker.checked} measures, each a fresh estimate; windows drawn: "
              f"{[entry['windows'] for entry in worker.drawn]}, cells: {[entry['cells'] for entry in worker.drawn]}")


class TestThePlacer(unittest.TestCase):
    def test_every_measure_with_the_real_router_is_a_fresh_estimate(self):
        """The placer as `pcbx all` uses it (BUILDER-A's router on a KiCad-filled copy, block by block): between two
        measures tracks and vias are laid on the board of the model, taken back with a try that does not stand, and
        locked. Every measure of the run is a fresh estimate of that board."""
        from unittest import mock
        from pcbx.place.placer import Placer
        from pcbx.tests.test_placer import copy_of_fixture, fixture_classes
        unlike, seen = [], []
        kept_measure = Loop._measure

        def checking(self):
            result = kept_measure(self)
            board = self.model.board
            fresh = Congestion(board, self.classes, self.rules, self.layer_plan, cell_mm=self.options.cell_mm,
                               blocks=self.plan.blocks)
            unlike.extend(differences(self._kept, fresh))
            seen.append((len(board.tracks), len(board.vias), bool(self._kept.drawn["everything"])))
            return result

        folder, project = copy_of_fixture("measure_real")
        lines = []
        with mock.patch.object(Loop, "_measure", checking):
            placer = Placer(project, fixture_classes(), None, None, log=lines.append, work_dir=folder / "blocks")
            result = placer.run()
        self.assertEqual(unlike, [], lines[-20:])
        self.assertGreaterEqual(len(seen), 4)                             # before the first block, and every try
        self.assertEqual(seen[0][:2], (0, 0))
        self.assertGreater(max(tracks for tracks, _vias, _all in seen), 10)       # the copper of the blocks was there
        self.assertLess(sum(1 for _tracks, _vias, everything in seen[1:] if everything), len(seen) - 1)
        self.assertEqual([entry["locked"] for entry in result.blocks], [True, True, True], lines)
        print(f"{len(seen)} measures with the router between them (tracks, vias, everything drawn): {seen}")


if __name__ == "__main__":
    unittest.main()
