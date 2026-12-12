"""K-022 - the judge's necks measured together give the numbers they gave one by one (CHECKER-2, 2026-12-08).

`widest_ways` is `widest_way` for many sides of one piece, `necks_on` is `neck_on` for many necks, `pinch(kept=)` is
`pinch`: the same search with the same thinned fill for every side, each erosion of a piece made once. These tests
hold them to EQUAL numbers (==, not a tolerance) on fills of every shape, and count the erosions.
"""
import random
import unittest

from shapely.geometry import Polygon, box
from shapely.geometry.base import BaseGeometry
from shapely.ops import unary_union

from pcbx.checker import checks_current, copper


class Erosions:
    """Counts every thinning - a buffer by less than nothing - made while it is open. (Not the calls of
    copper._polygons: that helper calls itself for the parts of what it is given.)"""

    def __enter__(self):
        self.made = 0
        self._plain = BaseGeometry.buffer
        counter = self

        def buffer(geometry, distance, *more, **named):
            if distance < 0:
                counter.made += 1
            return counter._plain(geometry, distance, *more, **named)

        BaseGeometry.buffer = buffer
        return self

    def __exit__(self, *_error):
        BaseGeometry.buffer = self._plain
        return False


def scene(rng):
    """A piece of fill with holes (necks between them) and pads that hang on it: (piece, [(mine, rest)])."""
    width, height = rng.uniform(20, 40), rng.uniform(15, 30)
    holes = []
    for _ in range(rng.randint(4, 12)):
        x, y = rng.uniform(1, width - 4), rng.uniform(1, height - 4)
        holes.append(box(x, y, x + rng.uniform(0.5, 6), y + rng.uniform(0.3, 5)))
    piece = box(0, 0, width, height).difference(unary_union(holes))
    if piece.geom_type != "Polygon":
        piece = max(piece.geoms, key=lambda part: part.area)
    pads = []
    for _ in range(rng.randint(6, 14)):
        x, y = rng.uniform(0.5, width - 1.5), rng.uniform(0.5, height - 1.5)
        pad = box(x, y, x + 1.0, y + 0.6)
        if pad.intersects(piece):
            pads.append(pad)
    return piece, [(pad, unary_union([other for other in pads if other is not pad])) for pad in pads]


class Together(unittest.TestCase):
    def test_many_sides_get_the_widths_they_get_one_by_one(self):
        rng = random.Random(22)
        asked = 0
        for _ in range(12):
            piece, sides = scene(rng)
            if len(sides) < 3:
                continue
            for below, steps in ((2.3, 7), (50.27, 7), (0.98, 16), (83.73, 16)):
                one_by_one = [checks_current.widest_way(piece, mine, rest, below, steps) for mine, rest in sides]
                self.assertEqual(checks_current.widest_ways(piece, sides, below, steps), one_by_one)
                asked += len(sides)
        self.assertGreater(asked, 200)
        self.assertEqual(checks_current.widest_ways(box(0, 0, 1, 1), [], 1.0), [])

    def test_many_necks_get_the_widths_they_get_one_by_one(self):
        rng = random.Random(23)
        asked = 0
        for _ in range(8):
            piece, sides = scene(rng)
            if len(sides) < 3:
                continue
            necks = [{"kind": f"fill at pad {index}" if index % 3 == 0 else f"neck in the fill towards pad {index}",
                      "_side": mine, "_rest": rest, "_below": (2.3, 50.27)[index % 2], "_piece": piece}
                     for index, (mine, rest) in enumerate(sides)]
            fills = (piece, piece.buffer(-0.07), None, Polygon(), box(500, 500, 510, 510))     # itself, another, none, empty, far away
            for ruler in (None, 0.001):
                pairs = [(neck, fill) for neck in necks for fill in fills]
                one_by_one = [checks_current.neck_on(neck, fill, ruler=ruler) for neck, fill in pairs]
                self.assertEqual(checks_current.necks_on(pairs, ruler=ruler), one_by_one)
                asked += len(pairs)
        self.assertGreater(asked, 400)

    def test_the_place_of_a_neck_is_the_same_with_kept_erosions(self):
        rng = random.Random(24)
        piece, sides = scene(rng)
        kept = {}
        for mine, rest in sides[:5]:
            for width in (0.3, 1.1, 0.3):
                self.assertEqual(checks_current.pinch(piece, mine, rest, width, kept=kept), checks_current.pinch(piece, mine, rest, width))
        self.assertEqual(len(kept), 2)                         # two widths of one piece: two erosions, however many sides

    def test_an_erosion_of_a_piece_is_made_once_a_width(self):
        """The measure of K-022: 20 sides that end in the same place of the search ask for 1 + 7 erosions together,
        not 20 x (1 + 7)."""
        piece = box(0, 0, 60, 40).difference(box(10, 5, 50, 35))               # a frame 5 to 10 mm wide
        pads = [box(1 + 2.5 * index, 1, 2 + 2.5 * index, 1.6) for index in range(20)]
        sides = [(pad, unary_union([other for other in pads if other is not pad])) for pad in pads]
        with Erosions() as together_made:
            together = checks_current.widest_ways(piece, sides, 50.27)
        with Erosions() as one_by_one_made:
            one_by_one = [checks_current.widest_way(piece, mine, rest, 50.27) for mine, rest in sides]
        self.assertEqual(together, one_by_one)
        self.assertEqual(one_by_one_made.made, 20 * 8)
        self.assertLessEqual(together_made.made, 1 + 7 * 2)    # the sides differ at most in the last halvings

    def test_the_first_erosion_is_taken_where_the_caller_has_it(self):
        """measured_necks thins a piece by the net's width for its clusters; the search that follows begins with the
        same erosion - handed on (`first=`, `parts=`), it is not made again and no number moves."""
        rng = random.Random(25)
        asked = 0
        for _ in range(6):
            piece, sides = scene(rng)
            if len(sides) < 3:
                continue
            for below in (2.3, 50.27):
                first = copper._polygons(piece.buffer(-below / 2.0))
                with Erosions() as without:
                    plain = checks_current.widest_ways(piece, sides, below)
                with Erosions() as with_it:
                    handed = checks_current.widest_ways(piece, sides, below, first=first)
                self.assertEqual(handed, plain)
                self.assertEqual(with_it.made, without.made - 1)       # one erosion fewer: the first
                shapes = [mine for mine, _rest in sides]
                with Erosions() as for_the_clusters:
                    groups = checks_current.fill_groups(piece, shapes, below, parts=first)
                self.assertEqual(for_the_clusters.made, 0)             # the clusters thin nothing they were handed
                self.assertEqual(groups, checks_current.fill_groups(piece, shapes, below))
                asked += len(sides)
        self.assertGreater(asked, 30)


if __name__ == "__main__":
    unittest.main()
