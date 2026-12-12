"""
B-202 (F2-2) - the skeletons of the power regions of one layer (pcbx.power.planner): a tree per rail over its
terminals, every branch as wide as the current through it needs, found on room maps; rails take turns.

  * on open ground a terminal is joined by the straight way; the current of two sinks adds up towards the root
    (Kirchhoff), never above the rail's own current; a rail without a known current is laid at its least width;
  * WIDTH FIRST: a gap that takes one sink's branch does not take the second one on top - the second sink goes
    through the wide gap, or stays open with its reason where there is none; it does not squeeze through beside
    the first either;
  * a NECK only at an end: a terminal with foreign copper close by is left at the width of its own copper, for a
    few cells, and the piece is marked;
  * terminals of one copper group are one sink: the second one is covered at the least width and brings no current;
  * RAILS TAKE TURNS: where the first rail took the only gap the second one fits through, its branch is taken up,
    the second rail is joined and the first one goes round - both complete, and the same plan every time;
  * taking a branch up loses exactly the terminals behind it, and what then leads nowhere is pruned.

No board, no KiCad: the room maps are made here.
"""
import unittest

import numpy as np
from scipy import ndimage

from pcbx.power.planner import Plan, Rail, Terminal, Tree

STEP = 0.1          # mm a cell
CLEARANCE = 0.2
REACH = 3.0


def ground(ny, nx, copper=()):
    """The room of a field of ny x nx cells with copper of another net in the boxes (y0, y1, x0, x1), half open: the
    distance of a cell to that copper less the clearance, as pcbx.power.room.capacity gives it."""
    mask = np.zeros((ny, nx), dtype=bool)
    for y0, y1, x0, x1 in copper:
        mask[y0:y1, x0:x1] = True
    if not mask.any():
        return np.full((ny, nx), REACH - CLEARANCE, dtype=np.float32)
    away = ndimage.distance_transform_edt(~mask) * STEP
    return (np.minimum(away, REACH) - CLEARANCE).astype(np.float32)


def by_amps(amps):
    """0.6 mm for 1 A, 1.0 mm for 2 A, 1.4 mm for 3 A."""
    return 0.2 + 0.4 * amps


def rail(net, terminals, room, width=by_amps, amps=None, floor=0.2):
    made = [Terminal(name, cell, (cell[1] * STEP, cell[0] * STEP), amps=current, group=group, radius=radius)
            for name, cell, current, group, radius in terminals]
    return Rail(net, made, room, width, floor, CLEARANCE, amps=amps)


def cells_of(tree):
    return {cell for chain in tree.chains() for cell in chain["cells"]}


class TwoWidths(unittest.TestCase):
    """B-203 (F2-3, D-025): what a piece is DRAWN with, and what the CURRENT ALONE asks for - a neck is judged against
    the second, and nothing is drawn by it."""

    def test_asked_is_the_currents_own_width_and_the_plan_draws_as_before(self):
        made = [Terminal("a", (1, 1), (STEP, STEP), amps=1.0, group=0, radius=0.3)]
        two = Rail("P", made, ground(4, 4), by_amps, 0.2, CLEARANCE, amps=2.0, asked=lambda amps: 0.1 * amps)
        self.assertEqual((two.asked(1.0), two.asked(0.0), two.asked(5.0)), (0.1, 0.0, 0.2))      # never above the rail's own current
        self.assertAlmostEqual(two.half(1.0), by_amps(1.0) / 2.0)                    # what is drawn does not read it
        self.assertAlmostEqual(two.least(1.0), by_amps(1.0) / 2.0)
        one = Rail("P", made, ground(4, 4), by_amps, 0.2, CLEARANCE, amps=2.0)
        self.assertAlmostEqual(one.asked(1.0), by_amps(1.0))                         # without it the drawn width is the asked one
        self.assertEqual(one.asked(0.0), 0.0)


class OneRail(unittest.TestCase):
    def test_open_ground_gives_the_straight_way_at_the_width_of_the_current(self):
        room = ground(41, 81)
        plan = Plan(STEP, [rail("P", [("R", (20, 5), 2.0, None, 0.0), ("A", (20, 60), 1.0, None, 0.0)], room)]).run()
        tree = plan.trees[0]
        self.assertEqual(plan.open, [])
        self.assertEqual(tree.joined, {0: 2.0, 1: 1.0})
        chains = tree.chains()
        self.assertEqual(len(chains), 1)
        self.assertEqual((chains[0]["cells"][0], chains[0]["cells"][-1]), ((20, 5), (20, 60)))
        self.assertTrue(all(iy == 20 for iy, _ix in chains[0]["cells"]))
        self.assertEqual((chains[0]["amps"], chains[0]["neck"]), (1.0, False))
        self.assertAlmostEqual(chains[0]["half_mm"], 0.3)
        self.assertEqual(plan.rips, 0)

    def test_the_currents_add_up_towards_the_root_and_never_above_the_rails_own(self):
        room = ground(41, 81)
        sinks = [("R", (20, 5), 3.0, None, 0.0), ("A", (20, 40), 1.0, None, 0.0), ("B", (20, 70), 1.0, None, 0.0)]
        plan = Plan(STEP, [rail("P", sinks, room)]).run()
        chains = plan.trees[0].chains()
        self.assertEqual(plan.open, [])
        self.assertEqual([(chain["cells"][0], chain["cells"][-1], chain["amps"]) for chain in chains],
                         [((20, 5), (20, 40), 2.0), ((20, 40), (20, 70), 1.0)])
        self.assertAlmostEqual(chains[0]["half_mm"], 0.5)                    # 1.0 mm for 2 A
        self.assertAlmostEqual(chains[1]["half_mm"], 0.3)
        capped = Plan(STEP, [rail("P", sinks, room, amps=1.5)]).run()
        first = capped.trees[0].chains()[0]
        self.assertEqual(first["amps"], 1.5)                                 # the rail itself carries no more
        self.assertAlmostEqual(first["half_mm"], 0.4)

    def test_a_rail_without_a_known_current_is_laid_at_its_least_width(self):
        room = ground(41, 81)
        plan = Plan(STEP, [rail("P", [("R", (20, 5), None, None, 0.0), ("A", (20, 60), None, None, 0.0)], room)]).run()
        chains = plan.trees[0].chains()
        self.assertEqual(plan.open, [])
        self.assertEqual(chains[0]["amps"], 0.0)
        self.assertAlmostEqual(chains[0]["half_mm"], 0.1)                    # half the least width

    def wall(self, second_gap: bool):
        """A wall at columns 30-32. Gap 1 (rows 15-25) is 0.4 mm of half width at its middle: a branch for 1 A (0.3)
        fits, one for 2 A (0.5) does not. Gap 2 (rows 60-100), when it is there, takes anything."""
        copper = [(0, 15, 30, 33), (26, 60, 30, 33), (101, 121, 30, 33)]
        if not second_gap:
            copper.append((60, 101, 30, 33))
        room = ground(121, 81, copper)
        self.assertAlmostEqual(float(room[20, 31]), 0.4, places=5)
        sinks = [("R", (20, 5), 3.0, None, 0.0), ("A", (20, 40), 1.0, None, 0.0), ("B", (20, 70), 1.0, None, 0.0)]
        return Plan(STEP, [rail("P", sinks, room)]).run()

    def test_width_first_the_second_sink_goes_through_the_wide_gap(self):
        plan = self.wall(second_gap=True)
        tree = plan.trees[0]
        self.assertEqual(plan.open, [])
        self.assertEqual(tree.narrow, {})                                    # no neck anywhere: every branch fits as it is
        through = {cell for cell in cells_of(tree) if 30 <= cell[1] <= 32}
        self.assertTrue(any(15 <= iy <= 25 for iy, _ix in through))          # sink A through gap 1 ...
        self.assertTrue(any(60 <= iy <= 100 for iy, _ix in through))         # ... sink B through gap 2
        in_gap_1 = [chain for chain in tree.chains() if any(30 <= ix <= 32 and 15 <= iy <= 25 for iy, ix in chain["cells"])]
        self.assertEqual({chain["amps"] for chain in in_gap_1}, {1.0})       # gap 1 carries one sink, as wide as it is
        self.assertEqual(max(chain["amps"] for chain in tree.chains()), 2.0)  # ... and the two meet before the root
        for chain in tree.chains():                                          # every branch has its room, cell by cell
            for cell in chain["cells"][1:]:
                self.assertGreaterEqual(float(tree.rail.room[cell]), chain["half_mm"] - 1e-5, (cell, chain["amps"]))

    def test_without_a_second_gap_the_second_sink_is_joined_on_a_neck_that_is_said(self):
        """The last resort: no way at the width of its current - the widest way there is, and the gap that now carries
        both sinks is a neck with its width (a region reaches every via its copper can reach; B-203 judges the neck)."""
        plan = self.wall(second_gap=False)
        tree = plan.trees[0]
        self.assertEqual((plan.open, plan.necked), ([], [(0, 2)]))
        self.assertEqual(sorted(tree.joined), [0, 1, 2])
        in_gap = [chain for chain in tree.chains() if any(30 <= ix <= 32 for _iy, ix in chain["cells"])]
        self.assertTrue(in_gap and all(chain["neck"] for chain in in_gap))
        self.assertEqual({chain["amps"] for chain in in_gap}, {2.0})         # the gap carries both sinks: 1.0 mm asked ...
        self.assertAlmostEqual(min(chain["half_mm"] for chain in in_gap), 0.4, places=5)      # ... 0.8 mm is what it has
        for chain in in_gap:
            self.assertEqual(len(chain["halves"]), len(chain["cells"]))

    def test_a_neck_only_at_the_end(self):
        """Copper of another net 0.3 mm beside the terminal: a branch for 1 A (0.3 mm to each side, 0.2 mm clear) cannot
        end ON the terminal - its last cells are as wide as the terminal's own copper (0.4 mm) lets them be."""
        room = ground(41, 81, [(19, 22, 63, 65)])
        self.assertLess(float(room[20, 60]), 0.3)
        plan = Plan(STEP, [rail("P", [("R", (20, 5), 2.0, None, 0.0), ("A", (20, 60), 1.0, None, 0.2)], room)]).run()
        tree = plan.trees[0]
        self.assertEqual(plan.open, [])
        chains = tree.chains()
        necks = [chain for chain in chains if chain["neck"]]
        self.assertEqual(len(necks), 1)
        self.assertEqual(necks[0]["cells"][-1], (20, 60))
        self.assertLessEqual(len(necks[0]["cells"]), 6)                      # a few cells, not a branch
        self.assertEqual(len(necks[0]["halves"]), len(necks[0]["cells"]))
        self.assertLess(necks[0]["half_mm"], 0.3)
        wide = [chain for chain in chains if not chain["neck"]]
        self.assertTrue(wide and all(abs(chain["half_mm"] - 0.3) < 1e-9 for chain in wide))
        for chain in wide:
            for cell in chain["cells"][1:]:
                self.assertGreaterEqual(float(room[cell]), 0.3 - 1e-5)

    def test_terminals_of_one_copper_group_are_one_sink(self):
        room = ground(41, 81)
        sinks = [("R", (20, 5), 3.0, None, 0.0), ("A1", (20, 40), 1.0, "A", 0.0), ("A2", (23, 40), 1.0, "A", 0.0)]
        plan = Plan(STEP, [rail("P", sinks, room)]).run()
        tree = plan.trees[0]
        self.assertEqual(plan.open, [])
        self.assertEqual(tree.joined, {0: 3.0, 1: 1.0, 2: 0.0})
        self.assertEqual(max(chain["amps"] for chain in tree.chains()), 1.0)   # the group's current once, not twice
        link = [chain for chain in tree.chains() if chain["cells"][-1] == (23, 40)]
        self.assertEqual(len(link), 1)
        self.assertEqual(link[0]["amps"], 0.0)
        self.assertAlmostEqual(link[0]["half_mm"], 0.1)

    def test_a_terminal_that_is_shut_in_stays_open(self):
        ring = [(10, 11, 50, 71), (30, 31, 50, 71), (10, 31, 50, 51), (10, 31, 70, 71)]
        room = ground(41, 81, ring)
        plan = Plan(STEP, [rail("P", [("R", (20, 5), 2.0, None, 0.0), ("A", (20, 60), 1.0, None, 0.0)], room)]).run()
        self.assertEqual([(number, index) for number, index, _why in plan.open], [(0, 1)])
        self.assertEqual(plan.trees[0].chains(), [])


class TwoRails(unittest.TestCase):
    def field(self):
        """A wall across (rows 40-42) with gap 1 at columns 28-38 (0.4 mm of half width in its middle) and the wide
        gap 2 at columns 80-100; below it a wall down the middle (columns 60-62) with a gap at rows 71-77 that takes
        the thin rail only (0.2 mm). Rail X is thin (0.3 mm), rail Y is wide (0.6 mm)."""
        copper = [(40, 43, 0, 28), (40, 43, 39, 80), (40, 43, 101, 121), (43, 71, 60, 63), (78, 101, 60, 63)]
        room = ground(101, 121, copper)
        self.assertAlmostEqual(float(room[41, 33]), 0.4, places=5)
        self.assertAlmostEqual(float(room[74, 61]), 0.2, places=5)
        thin = rail("X", [("X1", (20, 33), 2.0, None, 0.0), ("X2", (48, 20), 1.0, None, 0.0)], room, width=lambda amps: 0.3)
        wide = rail("Y", [("Y1", (20, 45), 2.0, None, 0.0), ("Y2", (65, 45), 1.0, None, 0.0)], room, width=lambda amps: 0.6)
        return room, [thin, wide]

    def crossings(self, tree):
        cells = cells_of(tree)
        return {"gap 1": any(40 <= iy <= 42 and 28 <= ix <= 38 for iy, ix in cells),
                "gap 2": any(40 <= iy <= 42 and 80 <= ix <= 100 for iy, ix in cells),
                "the gap below": any(60 <= ix <= 62 and 71 <= iy <= 77 for iy, ix in cells)}

    def test_the_rails_take_turns(self):
        """With the compact rail first, X is laid first and takes gap 1, the short way. Y fits through gap 1 only: X's
        branch is taken up, Y is joined, X goes round - through gap 2 and the gap below."""
        _room, rails = self.field()
        plan = Plan(STEP, rails, order="compact").run()
        self.assertEqual(plan.open, [])
        self.assertGreaterEqual(plan.rips, 1)
        self.assertEqual(self.crossings(plan.trees[1]), {"gap 1": True, "gap 2": False, "the gap below": False})
        self.assertEqual(self.crossings(plan.trees[0]), {"gap 1": False, "gap 2": True, "the gap below": True})
        self.assertEqual(sorted(plan.trees[0].joined), [0, 1])
        self.assertEqual(sorted(plan.trees[1].joined), [0, 1])
        apart = ndimage.distance_transform_edt(~plan.copper(1)) * STEP        # the two rails keep their clearance
        self.assertGreaterEqual(min(float(apart[cell]) - plan.trees[0].half(cell) for cell in plan.trees[0].order), CLEARANCE - 1e-6)

    def test_without_taking_turns_the_second_rail_is_joined_on_a_neck(self):
        """Nothing may be taken up: X keeps gap 1, and Y's second terminal goes the only way that is left - through
        gap 2 and the gap below, which is thinner than Y asks: the last resort, said in `necked`."""
        _room, rails = self.field()
        plan = Plan(STEP, rails, rips=0, order="compact", rescue=False).run()
        self.assertEqual((plan.open, plan.necked, plan.rips), ([], [(1, 1)], 0))
        self.assertEqual(self.crossings(plan.trees[0])["gap 1"], True)
        self.assertEqual(self.crossings(plan.trees[1]), {"gap 1": False, "gap 2": True, "the gap below": True})
        below = [chain for chain in plan.trees[1].chains() if any(60 <= ix <= 62 and 71 <= iy <= 77 for iy, ix in chain["cells"])]
        self.assertTrue(below and all(chain["neck"] for chain in below))
        self.assertAlmostEqual(min(chain["half_mm"] for chain in below), 0.2, places=5)       # 0.3 mm asked, 0.2 mm is there

    def test_the_rail_with_the_longest_way_per_terminal_has_the_first_turn(self):
        """The order of the plan as it comes (`long`): Y's two terminals lie further apart than X's, so Y is laid first
        and takes gap 1, the only one it fits through; X goes round at once - nothing has to be taken up."""
        _room, rails = self.field()
        plan = Plan(STEP, rails).run()
        self.assertEqual((plan.order, plan.open, plan.necked, plan.rips), ("long", [], [], 0))
        self.assertEqual(self.crossings(plan.trees[1]), {"gap 1": True, "gap 2": False, "the gap below": False})
        self.assertEqual(self.crossings(plan.trees[0]), {"gap 1": False, "gap 2": True, "the gap below": True})
        ranks = {order: [rails[number].net for number in sorted(range(2), key=Plan(STEP, rails, order=order)._rank)]
                 for order in ("long", "wide", "compact")}
        self.assertEqual(ranks, {"long": ["Y", "X"], "wide": ["Y", "X"], "compact": ["X", "Y"]})
        with self.assertRaises(ValueError):
            Plan(STEP, rails, order="first come")

    def test_the_rescue_lays_what_stayed_open_through_the_other_rail(self):
        """Nothing may be taken up in the plan itself (rips=0), the compact rail is first, and Y's copper is never
        thinner than 0.5 mm: X keeps gap 1 and Y's second terminal stays open - the gap below is too thin even for
        the last resort. The rescue lays Y through X's corridor in gap 1 and X goes round; nothing is open afterwards,
        so the step is kept. Where nothing is open the rescue has nothing to do."""
        room, rails = self.field()
        stiff = rail("Y", [("Y1", (20, 45), 2.0, None, 0.0), ("Y2", (65, 45), 1.0, None, 0.0)], room, width=lambda amps: 0.6, floor=0.5)
        left = Plan(STEP, [rails[0], stiff], rips=0, order="compact", rescue=False).run()
        self.assertEqual(([(number, index) for number, index, _why in left.open], left.rescued), ([(1, 1)], 0))
        plan = Plan(STEP, [rails[0], stiff], rips=0, order="compact").run()
        self.assertEqual((plan.open, plan.rescued), ([], 1))
        self.assertEqual(self.crossings(plan.trees[1]), {"gap 1": True, "gap 2": False, "the gap below": False})
        self.assertEqual(self.crossings(plan.trees[0]), {"gap 1": False, "gap 2": True, "the gap below": True})
        apart = ndimage.distance_transform_edt(~plan.copper(1)) * STEP        # the two rails keep their clearance
        self.assertGreaterEqual(min(float(apart[cell]) - plan.trees[0].half(cell) for cell in plan.trees[0].order), CLEARANCE - 1e-6)
        _room, rails = self.field()                                           # Y on a neck, nothing open: nothing to rescue
        plan = Plan(STEP, rails, rips=0, order="compact").run()
        self.assertEqual((plan.open, plan.rescued, plan.necked), ([], 0, [(1, 1)]))

    def test_the_same_input_gives_the_same_plan(self):
        plans = []
        for _again in range(2):
            _room, rails = self.field()
            plan = Plan(STEP, rails).run()
            plans.append([[(chain["cells"], chain["amps"], chain["half_mm"]) for chain in tree.chains()] for tree in plan.trees])
        self.assertEqual(plans[0], plans[1])


class Trees(unittest.TestCase):
    def tree(self):
        """root (5, 0) - a trunk to (5, 10) - there two branches: to A (5, 20) and to B (15, 10)."""
        room = ground(21, 31)
        this = rail("P", [("R", (5, 0), 3.0, None, 0.0), ("A", (5, 20), 1.0, None, 0.0), ("B", (15, 10), 0.5, None, 0.0)], room)
        tree = Tree(this)
        tree.start(0)
        tree.attach(1, [(5, ix) for ix in range(20, -1, -1)], 1.0)
        tree.attach(2, [(iy, 10) for iy in range(15, 4, -1)], 0.5)
        return tree

    def test_the_current_behind_every_cell(self):
        tree = self.tree()
        self.assertEqual((tree.carried((5, 5)), tree.carried((5, 10)), tree.carried((5, 15)), tree.carried((10, 10))), (1.5, 1.5, 1.0, 0.5))
        self.assertEqual([(chain["cells"][0], chain["cells"][-1], chain["amps"]) for chain in tree.chains()],
                         [((5, 0), (5, 10), 1.5), ((5, 10), (5, 20), 1.0), ((5, 10), (15, 10), 0.5)])

    def test_taking_a_branch_up_loses_what_is_behind_it_and_nothing_else(self):
        tree = self.tree()
        self.assertEqual(tree.take_up((5, 15)), [1])                         # in the middle of A's branch
        self.assertNotIn((5, 20), tree.parent)
        self.assertIn((5, 14), tree.parent)                                  # a piece that leads nowhere is left ...
        self.assertEqual(tree.prune(), 4)                                    # ... until it is pruned: (5, 11) to (5, 14)
        self.assertNotIn((5, 11), tree.parent)
        self.assertEqual(sorted(tree.joined), [0, 2])
        self.assertEqual(tree.carried((5, 5)), 0.5)
        self.assertEqual([(chain["cells"][0], chain["cells"][-1]) for chain in tree.chains()], [((5, 0), (15, 10))])
        self.assertEqual(tree.take_up((5, 0)), [2])                          # at the root: all of it, the root stays
        self.assertEqual((tree.order, sorted(tree.joined)), ([(5, 0)], [0]))
        self.assertEqual(tree.take_up((9, 9)), [])                           # no cell of the tree

    def test_a_group_goes_with_the_one_that_brought_its_current(self):
        room = ground(21, 31)
        sinks = [("R", (5, 0), 3.0, None, 0.0), ("A1", (5, 20), 1.0, "A", 0.0), ("A2", (15, 10), 1.0, "A", 0.0)]
        tree = Tree(rail("P", sinks, room))
        tree.start(0)
        tree.attach(1, [(5, ix) for ix in range(20, -1, -1)], 1.0)
        tree.attach(2, [(iy, 10) for iy in range(15, 4, -1)], 0.0)            # covered: its group's current is there
        self.assertEqual(tree.carried((5, 5)), 1.0)
        self.assertEqual(tree.take_up((5, 15)), [1, 2])                      # A1 goes - and A2, whose piece is only a cover
        self.assertEqual(sorted(tree.joined), [0])


if __name__ == "__main__":
    unittest.main()
