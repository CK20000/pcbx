"""
Tests of pcbx.power.grow (F2-3, task B-203): a region grows from its tree into the room no rail needs.

Nothing here knows a board: rasters of copper and of room, as the planner hands them over. What is measured:
  * a region grows by its limit and no further, through free cells only - it never jumps a wall of foreign copper and
    never passes a strait thinner than the fill keeps (no film that KiCad would drop, no island behind it);
  * the PLANNED copper stays as it is: only what was grown is spread (the fault of the first try, measured on the
    owner's H743 on 2026-12-07: two planned corridors a clearance apart both spread by a tenth and the zone of lower
    priority lost a planned neck, 0.37 mm -> 0.28 mm);
  * two rails keep `gap` between their copper, planned or grown, and a cell both could have goes to the first in turn;
  * a rail without copper, or with no limit, does not grow; the same input gives the same regions;
  * `polygon_of`: the cells of a mask as one polygon - their squares, holes kept.
"""
from __future__ import annotations

import unittest

import numpy as np
from scipy import ndimage

from pcbx.power import grow
from pcbx.route.grid import Grid

STEP = 0.05
KEEP = 0.125                 # half of the thinnest piece the fill keeps (0.25 mm)
GAP = 0.2


def field(height: int = 120, width: int = 160, room: float = 5.0) -> np.ndarray:
    return np.full((height, width), room, dtype=np.float32)


def corridor(shape, row: int, first: int, last: int, half: int = 1) -> np.ndarray:
    mask = np.zeros(shape, dtype=bool)
    mask[row - half:row + half + 1, first:last + 1] = True
    return mask


def apart(first: np.ndarray, second: np.ndarray) -> float:
    """The least distance (mm) between the cell centres of two masks."""
    return float((ndimage.distance_transform_edt(~second) * STEP)[first].min())


class OneRail(unittest.TestCase):
    def test_it_grows_by_its_limit_into_free_room_and_no_further(self):
        room = field()
        mask = corridor(room.shape, 60, 40, 120)
        body = grow.grown(STEP, [mask], [room], GAP, [0.5], [KEEP], [0])[0]
        self.assertTrue((body & mask).sum() == mask.sum())                    # what was planned is all there
        reach = ndimage.distance_transform_edt(~mask) * STEP                   # how far a cell lies from the planned copper
        self.assertGreater(body.sum(), 4 * mask.sum())
        self.assertLessEqual(float(reach[body].max()), 0.5 + KEEP + 2 * STEP)  # the limit, the spread of a centre, the raster
        self.assertGreaterEqual(float(reach[body].max()), 0.5)                 # ... and it is used
        self.assertTrue(body[60 - 9, 80] and body[60 + 9, 80])                 # 0.45 mm above and below the middle of the corridor
        self.assertFalse(body[60 - 16, 80] or body[60 + 16, 80])               # 0.8 mm: beyond
        labels, pieces = ndimage.label(body, structure=np.ones((3, 3)))
        self.assertEqual(pieces, 1)                                            # it hangs on the tree

    def test_it_never_jumps_a_wall_of_foreign_copper(self):
        room = field()
        room[:, 70:74] = -0.1                                                  # a wall across the whole field, 0.2 mm thick
        mask = corridor(room.shape, 60, 40, 60)
        body = grow.grown(STEP, [mask], [room], GAP, [2.0], [KEEP], [0])[0]
        self.assertTrue(body[:, :70].any())
        self.assertFalse(body[:, 70:].any())                                   # nothing in the wall, nothing behind it - within the limit or not

    def test_a_strait_thinner_than_the_fill_keeps_is_not_passed(self):
        def with_a_strait(middle: float) -> np.ndarray:
            room = field()
            room[:, 70:74] = -0.1                                              # the wall ...
            for row in range(54, 67):                                          # ... with a gap: the room falls off from its middle
                room[row, 70:74] = middle - STEP * abs(row - 60)               # by a cell a cell, as a distance does
            return room

        mask = corridor((120, 160), 60, 40, 60)
        thin = with_a_strait(0.10)                                             # copper MAY lie there (0.2 mm of it): a film
        self.assertTrue((thin[58:63, 70:74] >= 0.0).all())
        body = grow.grown(STEP, [mask], [thin], GAP, [2.0], [KEEP], [0])[0]
        self.assertFalse(body[:, 72:].any())                                   # it is not laid and nothing hangs behind it
        wide = with_a_strait(0.20)                                             # 0.4 mm: a piece the fill keeps fits
        body = grow.grown(STEP, [mask], [wide], GAP, [2.0], [KEEP], [0])[0]
        self.assertTrue(body[:, 76:].any())
        self.assertTrue((wide[body] >= 0.0).all())                             # ... and not a cell of it in the wall

    def test_without_copper_or_without_a_limit_nothing_grows(self):
        room = field()
        nothing = np.zeros(room.shape, dtype=bool)
        mask = corridor(room.shape, 60, 40, 120)
        bodies = grow.grown(STEP, [nothing, mask], [room, room], GAP, [1.0, 0.0], [KEEP, KEEP], [0, 1])
        self.assertFalse(bodies[0].any())
        self.assertTrue(np.array_equal(bodies[1], mask))

    def test_the_same_input_gives_the_same_region(self):
        room = field()
        room[20:40, 90:95] = -1.0
        mask = corridor(room.shape, 60, 40, 120)
        first = grow.grown(STEP, [mask], [room], GAP, [1.0], [KEEP], [0])[0]
        second = grow.grown(STEP, [mask.copy()], [room.copy()], GAP, [1.0], [KEEP], [0])[0]
        self.assertTrue(np.array_equal(first, second))


class TwoRails(unittest.TestCase):
    def setUp(self):
        self.room = field(121, 160)                                           # 121 rows: row 60 is the middle, 40 and 80 mirror each other
        self.upper = corridor(self.room.shape, 40, 30, 130)
        self.lower = corridor(self.room.shape, 80, 30, 130)                    # 1.9 mm of free room between the two

    def test_they_keep_their_gap_and_the_planned_copper_stays_as_it_is(self):
        upper, lower = grow.grown(STEP, [self.upper, self.lower], [self.room, self.room], GAP, [1.5, 1.5], [KEEP, KEEP], [0, 1])
        self.assertGreater(upper.sum(), self.upper.sum())
        self.assertGreater(lower.sum(), self.lower.sum())
        self.assertFalse((upper & lower).any())
        self.assertGreaterEqual(apart(upper, lower), GAP - 1e-6)               # grown against grown
        self.assertGreaterEqual(apart(upper, self.lower), GAP - 1e-6)          # grown against planned
        self.assertGreaterEqual(apart(lower, self.upper), GAP - 1e-6)
        self.assertLessEqual(apart(upper, lower), GAP + 2 * KEEP + 3 * STEP)   # ... and the room between them IS taken

    def test_two_planned_corridors_a_gap_apart_do_not_spread_towards_each_other(self):
        """The first try spread the PLANNED copper by `keep` as well: here the two corridors stand 0.25 mm apart (five
        cells), and not a cell is added between them."""
        near = corridor(self.room.shape, 46, 30, 130)                          # rows 45..47; the upper one is rows 39..41
        upper, lower = grow.grown(STEP, [self.upper, near], [self.room, self.room], GAP, [1.5, 1.5], [KEEP, KEEP], [0, 1])
        between = np.zeros(self.room.shape, dtype=bool)
        between[42:45, 30:131] = True
        self.assertFalse((upper & between).any() or (lower & between).any())
        self.assertGreaterEqual(apart(upper, near), 0.2)                       # as planned: four cells of room, 0.2 mm centre to centre
        self.assertTrue(upper[30, 80] and lower[57, 80])                       # ... while each grows on its free side

    def test_the_first_in_turn_has_the_first_pick_of_the_room_between_two(self):
        """38 free rows between two corridors: each can have 17 and keep the gap of four cells - one row is left, and
        both could have it. It goes to whoever takes its ring first in a round."""
        room = field(123, 160)
        upper, lower = corridor(room.shape, 40, 30, 130), corridor(room.shape, 81, 30, 130)      # rows 39..41 and 80..82
        between = slice(42, 80)
        first = grow.grown(STEP, [upper, lower], [room, room], GAP, [3.0, 3.0], [KEEP, KEEP], [0, 1])
        second = grow.grown(STEP, [upper, lower], [room, room], GAP, [3.0, 3.0], [KEEP, KEEP], [1, 0])
        self.assertEqual((int(first[0][between, 80].sum()), int(first[1][between, 80].sum())), (18, 17))
        self.assertEqual((int(second[0][between, 80].sum()), int(second[1][between, 80].sum())), (17, 18))
        for bodies in (first, second):
            self.assertGreaterEqual(apart(bodies[0], bodies[1]), GAP - 1e-6)

    def test_a_rail_with_a_small_limit_leaves_the_room_to_the_other(self):
        upper, lower = grow.grown(STEP, [self.upper, self.lower], [self.room, self.room], GAP, [0.2, 3.0], [KEEP, KEEP], [0, 1])
        reach = ndimage.distance_transform_edt(~self.upper) * STEP
        self.assertLessEqual(float(reach[upper].max()), 0.2 + KEEP + 2 * STEP)
        self.assertTrue(lower[52, 80])                                         # 0.5 mm below the upper corridor's edge: the lower one's


class Polygon(unittest.TestCase):
    def test_the_cells_of_a_mask_are_their_squares_joined(self):
        grid = Grid((0.0, 0.0, 5.0, 5.0), step=STEP)
        mask = np.zeros(grid.shape, dtype=bool)
        mask[10:20, 10:40] = True                                              # 10 rows x 30 cells
        mask[20:30, 10:15] = True                                              # an L: 10 rows x 5 cells more
        polygon = grow.polygon_of(mask, grid)
        self.assertEqual(polygon.geom_type, "Polygon")
        self.assertAlmostEqual(polygon.area, (300 + 50) * STEP * STEP, places=9)
        x0, y0 = grid.xy(10, 10)
        self.assertAlmostEqual(polygon.bounds[0], x0 - STEP / 2, places=9)
        self.assertAlmostEqual(polygon.bounds[1], y0 - STEP / 2, places=9)
        mask[13:17, 20:30] = False                                             # a hole stays a hole
        holed = grow.polygon_of(mask, grid)
        self.assertEqual(len(holed.interiors), 1)
        self.assertAlmostEqual(holed.area, (350 - 40) * STEP * STEP, places=9)
        self.assertTrue(grow.polygon_of(np.zeros(grid.shape, dtype=bool), grid).is_empty)


if __name__ == "__main__":
    unittest.main()
