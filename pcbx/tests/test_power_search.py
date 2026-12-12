"""
B-202 (F2-2) - the cheapest way and the widest way across one layer (pcbx.power.search).

  * on open ground the path is the straight line; a wall is passed through its gap; no gap, no path;
  * a cell that costs more is gone round when the way round is cheaper, and used when it is not;
  * a diagonal step never squeezes between two closed cells; a goal cell is open whatever its cost says;
  * of several starts and goals the cheapest pair is joined; the same input gives the same path;
  * the WIDEST way goes through the wider of two gaps even when the narrow one is nearer, names its narrowest cell
    (the throat) and how wide it is; ends do not narrow a way; where every way runs through copper the figure is
    negative; a cell that does not exist (-inf) is never entered.
"""
import unittest

import numpy as np

from pcbx.power.search import cheapest_path, widest_path


def length(path):
    return sum(((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2) ** 0.5 for a, b in zip(path, path[1:]))


class Path(unittest.TestCase):
    def test_open_ground_gives_the_straight_line(self):
        cost = np.ones((20, 30), dtype=np.float32)
        path = cheapest_path(cost, [(10, 2)], [(10, 25)])
        self.assertEqual(path[0], (10, 2))
        self.assertEqual(path[-1], (10, 25))
        self.assertEqual(len(path), 24)
        self.assertTrue(all(iy == 10 for iy, _ix in path))
        diagonal = cheapest_path(cost, [(2, 2)], [(12, 12)])
        self.assertEqual(len(diagonal), 11)
        self.assertAlmostEqual(length(diagonal), 10 * 2 ** 0.5, places=6)

    def test_a_wall_is_passed_through_its_gap_and_not_without_one(self):
        cost = np.ones((20, 30), dtype=np.float32)
        cost[:, 15] = 0.0
        self.assertIsNone(cheapest_path(cost, [(10, 2)], [(10, 25)]))
        cost[3, 15] = 1.0
        path = cheapest_path(cost, [(10, 2)], [(10, 25)])
        self.assertIn((3, 15), path)
        self.assertTrue(all(cost[iy, ix] > 0 for iy, ix in path))
        stats = {}
        cheapest_path(cost, [(10, 2)], [(10, 25)], stats=stats)
        self.assertGreater(stats["expanded"], len(path))

    def test_a_dear_cell_is_gone_round_when_that_is_cheaper(self):
        cost = np.ones((21, 41), dtype=np.float32)
        cost[5:16, 20] = 50.0                                   # a band another rail asked for: dear, not closed
        path = cheapest_path(cost, [(10, 2)], [(10, 38)])
        self.assertTrue(all(cost[iy, ix] == 1.0 for iy, ix in path))          # round the band
        cost[:, 20] = 50.0                                      # the band from edge to edge: no way round
        path = cheapest_path(cost, [(10, 2)], [(10, 38)])
        self.assertEqual(sum(1 for iy, ix in path if cost[iy, ix] == 50.0), 1)   # crossed once, straight through

    def test_no_squeezing_through_a_corner(self):
        cost = np.ones((6, 6), dtype=np.float32)
        cost[2, 3] = 0.0
        cost[3, 2] = 0.0                                        # (2, 2) and (3, 3) touch at a corner only
        path = cheapest_path(cost, [(2, 2)], [(3, 3)])
        self.assertGreater(len(path), 2)
        for (ay, ax), (by, bx) in zip(path, path[1:]):
            if ay != by and ax != bx:
                self.assertTrue(cost[ay, bx] > 0 and cost[by, ax] > 0)

    def test_a_goal_cell_is_open_whatever_its_cost_says(self):
        cost = np.ones((8, 8), dtype=np.float32)
        cost[4, 6] = 0.0                                        # a terminal that stands in closed ground
        path = cheapest_path(cost, [(4, 1)], [(4, 6)])
        self.assertEqual(path[-1], (4, 6))

    def test_the_cheapest_pair_of_several_starts_and_goals(self):
        cost = np.ones((30, 30), dtype=np.float32)
        path = cheapest_path(cost, [(2, 2), (20, 20)], [(28, 2), (22, 23)])
        self.assertEqual((path[0], path[-1]), ((20, 20), (22, 23)))
        self.assertIsNone(cheapest_path(cost, [], [(1, 1)]))
        self.assertIsNone(cheapest_path(cost, [(1, 1)], [(99, 99)]))            # a goal outside the grid is none

    def test_the_same_input_gives_the_same_path(self):
        random = np.random.default_rng(7)
        cost = (1.0 + 4.0 * random.random((60, 80))).astype(np.float32)
        cost[random.random((60, 80)) < 0.15] = 0.0
        cost[5, 5] = cost[50, 70] = 1.0
        first = cheapest_path(cost, [(5, 5)], [(50, 70)])
        second = cheapest_path(cost.copy(), [(5, 5)], [(50, 70)])
        self.assertIsNotNone(first)
        self.assertEqual(first, second)


class Widest(unittest.TestCase):
    def field(self):
        """A wall across the middle with two gaps: a narrow one straight ahead (0.1 wide at its best cell) and a wide
        one far to the right (0.4)."""
        room = np.full((41, 81), 1.0, dtype=np.float32)
        room[20, :] = -0.2                                      # copper
        room[20, 10] = 0.1                                      # the narrow gap, on the straight line
        room[20, 70] = 0.4                                      # the wide gap
        return room

    def test_the_wider_gap_is_taken_and_the_throat_is_named(self):
        room = self.field()
        found = widest_path(room, [(5, 10)], [(35, 10)])
        self.assertEqual((found["path"][0], found["path"][-1]), ((5, 10), (35, 10)))
        self.assertIn((20, 70), found["path"])
        self.assertNotIn((20, 10), found["path"])
        self.assertAlmostEqual(found["bottleneck"], 0.4, places=6)
        self.assertEqual(found["at"], (20, 70))
        room[20, 70] = -0.2                                     # the wide gap closed: the narrow one is the widest way
        found = widest_path(room, [(5, 10)], [(35, 10)])
        self.assertIn((20, 10), found["path"])
        self.assertAlmostEqual(found["bottleneck"], 0.1, places=6)
        self.assertEqual(found["at"], (20, 10))
        self.assertEqual(len(found["path"]), 31)                # ... and among equally wide ways the shortest: straight down

    def test_where_every_way_runs_through_copper_the_figure_is_negative(self):
        room = self.field()
        room[20, 10] = room[20, 70] = -0.2
        found = widest_path(room, [(5, 10)], [(35, 10)])
        self.assertIsNotNone(found)
        self.assertAlmostEqual(found["bottleneck"], -0.2, places=6)
        self.assertEqual(found["at"][0], 20)

    def test_a_cell_that_does_not_exist_is_never_entered(self):
        room = self.field()
        room[20, :] = -np.inf                                   # outside the area: no way at all
        self.assertIsNone(widest_path(room, [(5, 10)], [(35, 10)]))
        room[20, 40] = 0.3
        found = widest_path(room, [(5, 10)], [(35, 10)])
        self.assertIn((20, 40), found["path"])
        self.assertTrue(all(np.isfinite(room[iy, ix]) for iy, ix in found["path"]))

    def test_the_ends_do_not_narrow_the_way(self):
        room = np.full((9, 30), 0.5, dtype=np.float32)
        room[4, 2] = -1.0                                       # a terminal in closed ground at each end
        room[4, 27] = -1.0
        found = widest_path(room, [(4, 2)], [(4, 27)])
        self.assertAlmostEqual(found["bottleneck"], 0.5, places=6)
        touching = widest_path(room, [(4, 2)], [(4, 3)])
        self.assertEqual(touching["bottleneck"], float("inf"))
        self.assertIsNone(touching["at"])
        self.assertIsNone(widest_path(room, [(4, 2)], [(4, 2)]))    # nothing to join
        self.assertIsNone(widest_path(room, [], [(4, 2)]))

    def test_no_squeezing_through_a_corner_and_the_same_way_twice(self):
        room = np.full((6, 6), 1.0, dtype=np.float32)
        room[2, 3] = -0.5
        room[3, 2] = -0.5                                       # (2, 2) and (3, 3) touch at a corner only
        found = widest_path(room, [(2, 2)], [(3, 3)])
        self.assertGreater(len(found["path"]), 2)               # round the corner: the diagonal would be -0.5 wide
        self.assertAlmostEqual(found["bottleneck"], 1.0, places=6)
        random = np.random.default_rng(3)
        noisy = random.random((50, 70)).astype(np.float32)
        first = widest_path(noisy, [(3, 3)], [(45, 66)])
        second = widest_path(noisy.copy(), [(3, 3)], [(45, 66)])
        self.assertEqual(first, second)
        self.assertGreaterEqual(min(float(noisy[iy, ix]) for iy, ix in first["path"][1:-1]), first["bottleneck"] - 1e-6)


if __name__ == "__main__":
    unittest.main()
