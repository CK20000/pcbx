"""
B-315 (D-065) - a row never ends with no board: the route stage sizes a judgement before it asks for one.
  * pcbx.route.sized: the count of what the judge's reading of the necks will cost - the sides of a piece of fill at
    the full width of their net's current, the thinnings each asks, one thinning of the piece measured at each width.
    THE COUNT IS HELD AGAINST THE JUDGE'S OWN CODE: the thinnings pcbx.checker.checks_current.widest_way really makes
    for a side (and, where the tree has it, the ones widest_ways makes for the sides of a piece together - K-022);
  * pcbx.route.run: `_a_judgement_fits` / `_the_reading_fits` - what the count is held against, what the clock holds
    back from then on, the run that is closed where ONE judgement does not fit; THE COUNT IS MADE ON THE FILL THE JUDGE
    WILL READ - `_settle` fills the board with the run's copper, counts on that fill, and leaves before the reading
    and the judge where it does not fit (the stage's working board carries the INPUT's fill: counted there, a
    two-layer board whose pour the run's tracks cut up is twenty times too dear - automation.route, 2026-12-08); a
    run that is closed is not filled again; `_Clock.closed` lays no more copper.
  * C-619: where the router reads the necks of a piece together (`reading_steps`: the halvings of its own ruler) the
    reading is counted with ONE comparison for all of them; the comparison's share stands beside it
    (`reading_compare`) and `fits(..., less=)` asks without it.
A pour drawn with shapely: a plate with pads on thermal spokes. Stand-ins for the run. No KiCad is needed.
"""
import types
import unittest
from pathlib import Path
from unittest import mock

from shapely.geometry import Point, box
from shapely.geometry.base import BaseGeometry
from shapely.ops import unary_union

from pcbx.checker import checks_current
from pcbx.route import run as route_run
from pcbx.route import sized

FULL = 8.0                      # mm: the width the net's whole current needs on the plate
SPOKE = 0.6                     # mm: the width of one thermal spoke
PADS = [(12.0, 20.0), (24.0, 20.0), (36.0, 20.0), (48.0, 20.0)]


def pour(spoke: float = SPOKE) -> tuple:
    """(the fill, the pads): a plate of 60 x 40 mm, four pads of 1 x 1 mm each in a relief gap of 0.4 mm that four
    spokes of `spoke` mm cross. The widest way from a pad to the others is the spoke's width."""
    plate = box(0.0, 0.0, 60.0, 40.0)
    pads, spokes = [], []
    for x, y in PADS:
        pad = box(x - 0.5, y - 0.5, x + 0.5, y + 0.5)
        pads.append(pad)
        plate = plate.difference(pad.buffer(0.4))
        spokes.append(box(x - 1.2, y - spoke / 2.0, x + 1.2, y + spoke / 2.0))
        spokes.append(box(x - spoke / 2.0, y - 1.2, x + spoke / 2.0, y + 1.2))
    fill = unary_union([plate] + spokes)
    assert fill.geom_type == "Polygon"
    return fill, pads


def thinnings_of(function, *arguments, **named) -> tuple:
    """(what the judge's function returns, how often it thinned a piece on the way: `buffer` by less than nothing)."""
    real = BaseGeometry.buffer
    made = []

    def buffer(self, distance, *more, **options):
        if distance < 0:
            made.append(distance)
        return real(self, distance, *more, **options)

    with mock.patch.object(BaseGeometry, "buffer", buffer):
        result = function(*arguments, **named)
    return result, len(made)


class TheWalkOfOneSide(unittest.TestCase):
    PREFIX = [8.0, 7.0, 6.0, 5.0, 4.0, 3.0, 2.0, 1.0]

    def test_a_side_joined_at_the_fourth_halving_walks_five_widths_and_three_more_at_the_finer(self):
        seconds, count = sized.walk(self.PREFIX, 4, 7)
        self.assertEqual(count, 8)
        self.assertAlmostEqual(seconds, 30.0 + 3 * 4.0)

    def test_a_side_joined_nowhere_walks_all_eight(self):
        self.assertEqual(sized.walk(self.PREFIX, None, 7), (36.0, 8))

    def test_the_rulers_halvings_go_on_at_the_finest(self):
        self.assertEqual(sized.walk(self.PREFIX, None, 16), (36.0 + 9 * 1.0, 17))
        seconds, count = sized.walk(self.PREFIX, 1, 16)
        self.assertEqual(count, 17)
        self.assertAlmostEqual(seconds, 15.0 + 15 * 7.0)


class WhichSidesAThinnedFillStillJoins(unittest.TestCase):
    def test_two_shapes_on_one_part_are_joined_the_third_is_not(self):
        parts = [box(0.0, 0.0, 10.0, 1.0)]
        shapes = [Point(1.0, 0.5).buffer(0.2), Point(9.0, 0.5).buffer(0.2), Point(5.0, 5.0).buffer(0.2)]
        self.assertEqual(sized.joined_sides(parts, shapes, 0.2), {0, 1})

    def test_a_part_that_reaches_one_shape_joins_nothing(self):
        parts = [box(0.0, 0.0, 2.0, 1.0)]
        shapes = [Point(1.0, 0.5).buffer(0.2), Point(9.0, 0.5).buffer(0.2)]
        self.assertEqual(sized.joined_sides(parts, shapes, 0.2), set())
        self.assertEqual(sized.joined_sides([], shapes, 0.2), set())


class TheCountOfAPiece(unittest.TestCase):
    def setUp(self):
        self.fill, self.pads = pour()
        self.amps = [1.0] * len(self.pads)
        self.heavy = list(range(len(self.pads)))

    def rest_of(self, index: int):
        return unary_union([pad for position, pad in enumerate(self.pads) if position != index])

    def test_the_judge_thins_the_piece_eight_times_a_side_and_seventeen_at_its_ruler(self):
        """What the count stands on: the judge's own search, counted where it thins."""
        neck, count = thinnings_of(checks_current.widest_way, self.fill, self.pads[0], self.rest_of(0), FULL)
        self.assertEqual(count, 1 + sized.HALVINGS)
        self.assertGreaterEqual(neck, 0.5)
        self.assertLess(neck, SPOKE + 0.01)
        steps = checks_current.steps_for(FULL, 0.001)
        _neck, count = thinnings_of(checks_current.widest_way, self.fill, self.pads[0], self.rest_of(0), FULL, steps)
        self.assertEqual(count, 1 + steps)

    def test_a_search_a_side_is_counted_as_the_judge_makes_it(self):
        steps = checks_current.steps_for(FULL, 0.001)
        found = sized.piece(self.fill, self.pads, self.amps, self.heavy, FULL, steps, shared=False)
        sides = len(self.pads)
        self.assertTrue(found["complete"])
        self.assertEqual((found["searched"], found["narrow"]), (sides, sides))
        self.assertEqual(found["thinned"], 8)                  # the count itself thinned the piece once a width
        self.assertEqual(found["thinnings"]["measurement"], 1 + 8 * sides)
        # two measurements (the second with the places: one more a neck) and two comparisons a neck at the ruler
        self.assertEqual(found["thinnings"]["judgement"], 2 * (1 + 8 * sides) + sides + 2 * (1 + steps) * sides)
        # the reading: one measurement with the places, one comparison a neck, one more thinning a neck
        self.assertEqual(found["thinnings"]["reading"], (1 + 8 * sides) + sides + (1 + steps) * sides + sides)
        self.assertGreater(found["seconds"]["judgement"], found["seconds"]["reading"])
        self.assertGreater(found["seconds"]["reading"], found["seconds"]["measurement"])

    def test_the_sides_searched_together_are_counted_once_a_width(self):
        found = sized.piece(self.fill, self.pads, self.amps, self.heavy, FULL, sized.HALVINGS, shared=True)
        sides = len(self.pads)
        self.assertTrue(found["complete"])
        self.assertEqual((found["searched"], found["narrow"]), (sides, sides))
        # fill_groups, the search's own thinning at the full width, and the seven halvings ONCE for all four pads
        self.assertEqual(found["thinnings"]["measurement"], 1 + 1 + 7)
        # one measurement, the place of the one distinct neck, two comparisons of 1 + 7 thinnings
        self.assertEqual(found["thinnings"]["judgement"], 9 + 1 + 2 * 8)

    def test_the_reading_where_the_router_asks_its_necks_together(self):
        """C-619 - `reading_steps`, the halvings of the router's own ruler: the reading is one measurement, the place of
        every distinct neck, ONE comparison of that many halvings (the full width and every distinct width once) and
        one more thinning a distinct neck. Without it the reading keeps its comparison and its thinning a side."""
        steps = checks_current.steps_for(FULL, 0.001)
        coarse = checks_current.steps_for(FULL, 0.005)
        self.assertLess(coarse, steps)
        sides = len(self.pads)
        alone = sized.piece(self.fill, self.pads, self.amps, self.heavy, FULL, steps, shared=True)
        together = sized.piece(self.fill, self.pads, self.amps, self.heavy, FULL, steps, shared=True, reading_steps=coarse)
        measurement = 1 + 1 + 7                                # the four pads stand on like spokes: one walk, one neck
        for found in (alone, together):
            self.assertTrue(found["complete"])
            self.assertEqual(found["thinnings"]["measurement"], measurement)
            self.assertEqual(found["thinnings"]["judgement"], measurement + 1 + 2 * (1 + steps))
        # a neck by itself: the place of the neck, a comparison a side at the judge's ruler, a thinning a side
        self.assertEqual(alone["thinnings"]["reading"], measurement + 1 + (1 + steps) * sides + sides)
        self.assertEqual(alone["thinnings"]["reading_compare"], (1 + steps) * sides)
        # the necks together: the place, the full width and the router's halvings ONCE, the one distinct neck
        self.assertEqual(together["thinnings"]["reading"], measurement + 1 + (1 + coarse) + 1)
        self.assertEqual(together["thinnings"]["reading_compare"], 1 + coarse)
        # fewer THINNINGS - never fewer seconds: the two counts are measured apart, and the clock decides between them
        self.assertLess(together["thinnings"]["reading"], alone["thinnings"]["reading"])
        for found in (alone, together):                        # the share is a part of the reading (one count: a sum)
            self.assertLessEqual(found["seconds"]["reading_compare"], found["seconds"]["reading"])
            self.assertGreater(found["thinnings"]["reading_compare"], 0)
        # a search a side (no K-022) has its comparison a side whatever the router does
        by_side = sized.piece(self.fill, self.pads, self.amps, self.heavy, FULL, steps, shared=False, reading_steps=coarse)
        self.assertEqual(by_side["thinnings"]["reading_compare"], (1 + steps) * sides)
        self.assertEqual(by_side["thinnings"]["reading"], (1 + 8 * sides) + sides + (1 + steps) * sides + sides)

    def test_fits_asks_without_a_share_the_caller_knows_is_not_paid(self):
        counted = {"seconds": {"measurement": 10.0, "judgement": 30.0, "reading": 40.0, "reading_compare": 25.0}}
        self.assertFalse(sized.fits(counted, 20.0, "reading"))
        self.assertTrue(sized.fits(counted, 20.0, "reading", less=("reading_compare",)))      # the input's necks are remembered
        self.assertFalse(sized.fits(counted, 14.0, "reading", less=("reading_compare",)))
        self.assertTrue(sized.fits({"seconds": {"reading": 5.0}}, 5.0, "reading", less=("reading_compare",)))   # a count without it
        self.assertTrue(sized.fits(None, 1.0, "reading", less=("reading_compare",)))

    def test_fits_takes_a_share_off_at_its_most_where_the_count_has_two_bounds(self):
        """B-319 with C-619's `less`: `fits` asks whether the count AT MOST fits - and a share the caller knows is not paid
        is taken off at ITS most (the bounds are sums a piece, so the difference is the reading at most without it)."""
        counted = {"seconds": {"judgement": 30.0, "reading": 40.0, "reading_compare": 25.0},
                   "bounds": {"judgement": [30.0, 90.0], "reading": [40.0, 100.0], "reading_compare": [25.0, 70.0]}}
        self.assertFalse(sized.fits(counted, 60.0, "reading"))                        # at most 100 s
        self.assertTrue(sized.fits(counted, 30.0, "reading", less=("reading_compare",)))      # at most 100 - 70 s
        self.assertFalse(sized.fits(counted, 29.0, "reading", less=("reading_compare",)))

    def test_with_a_room_the_sides_together_are_counted_from_the_eight_thinnings_and_not_walked(self):
        """B-319: a walk of the search together costs one comparison's worth of real thinnings - with a caller's room
        the count stays at the eight thinnings and gives the search AT LEAST and AT MOST (`together_bounds`)."""
        walked = sized.piece(self.fill, self.pads, self.amps, self.heavy, FULL, 16, shared=True)        # no room: walked
        found = sized.piece(self.fill, self.pads, self.amps, self.heavy, FULL, 16, shared=True, stop=lambda seconds: False)
        sides = len(self.pads)
        self.assertTrue(found["complete"])
        self.assertTrue(found["bounded"])
        self.assertEqual(found["thinned"], 8)                  # the count itself thinned the piece once a width, no more
        self.assertGreater(walked["thinned"], 8)
        self.assertNotIn("bounded", walked)
        # the four pads have the same neck (0.6 mm: joined first at 0.5 mm, the fourth halving) - ONE bracket of four:
        # the halvings 1 .. 4 once, then 3 levels of a measurement and 12 of a comparison inside the bracket, at least
        # one width a level and at most min(4, 2^(depth-1))
        self.assertEqual(found["thinnings"]["measurement"], 1 + 1 + 4 + 3)
        self.assertEqual(found["thinnings_up"]["measurement"], 1 + 1 + 4 + (1 + 2 + 4))
        self.assertEqual(found["thinnings"]["judgement"], (1 + 1 + 4 + 3) + 1 + 2 * (1 + 4 + 12))
        self.assertEqual(found["thinnings_up"]["judgement"], (1 + 1 + 4 + 7) + sides + 2 * (1 + 4 + (1 + 2 + 4 * 10)))
        for key in ("measurement", "judgement"):               # what the walk finds lies between the two
            self.assertLessEqual(found["thinnings"][key], walked["thinnings"][key], key)
            self.assertLessEqual(walked["thinnings"][key], found["thinnings_up"][key], key)
            self.assertLessEqual(found["seconds"][key], found["seconds_up"][key], key)
        # C-619 on the bounds: a neck by itself - the reading's comparison a side at the judge's ruler, least and most
        self.assertEqual((found["thinnings"]["reading_compare"], found["thinnings_up"]["reading_compare"]), ((1 + 16) * sides,) * 2)
        # ... and the necks together (`reading_steps`, the router's own halvings): the full width and one width a level
        # at least (what a walk of ONE neck finds), min(4, 2^(depth-1)) widths a level inside the bracket at most
        coarse = checks_current.steps_for(FULL, 0.005)
        both = sized.piece(self.fill, self.pads, self.amps, self.heavy, FULL, 16, shared=True, stop=lambda seconds: False,
                           reading_steps=coarse)
        self.assertTrue(both["bounded"])
        self.assertEqual(both["thinned"], 8)
        for key in ("measurement", "judgement"):               # the judge's part is what it was
            self.assertEqual((both["thinnings"][key], both["thinnings_up"][key]), (found["thinnings"][key], found["thinnings_up"][key]))
        self.assertEqual(both["thinnings"]["reading_compare"], 1 + coarse)
        self.assertGreater(both["thinnings_up"]["reading_compare"], both["thinnings"]["reading_compare"])
        self.assertEqual(both["thinnings"]["reading"], both["thinnings"]["measurement"] + 1 + (1 + coarse) + 1)
        self.assertEqual(both["thinnings_up"]["reading"],
                         both["thinnings_up"]["measurement"] + sides + both["thinnings_up"]["reading_compare"] + sides)
        for bound in ("seconds", "seconds_up"):                 # the share is a part of the reading, at both ends
            self.assertLessEqual(both[bound]["reading_compare"], both[bound]["reading"])
        self.assertLessEqual(both["seconds"]["reading_compare"], both["seconds_up"]["reading_compare"])

    def test_where_even_the_least_does_not_fit_the_count_ends_certain_and_thins_nothing_more(self):
        asked = []

        def stop(seconds: float) -> bool:
            asked.append(seconds)
            return len(asked) >= 4                              # the three halvings where the pads are apart say no;

        found = sized.piece(self.fill, self.pads, self.amps, self.heavy, FULL, 16, shared=True, stop=stop)
        self.assertFalse(found["complete"])                    # ... the count at least of the search together says yes
        self.assertEqual(len(asked), 4)
        self.assertEqual(found["thinned"], 8)
        self.assertEqual(found["more_widths"], 0)
        self.assertEqual((found["searched"], found["narrow"]), (len(self.pads), len(self.pads)))

    @unittest.skipUnless(hasattr(checks_current, "widest_ways"), "the tree's judge searches every side by itself (no K-022)")
    def test_the_count_of_the_sides_together_is_the_judges_own(self):
        pairs = [(pad, self.rest_of(index)) for index, pad in enumerate(self.pads)]
        _necks, count = thinnings_of(checks_current.widest_ways, self.fill, pairs, FULL, sized.HALVINGS)
        found = sized.piece(self.fill, self.pads, self.amps, self.heavy, FULL, sized.HALVINGS, shared=True)
        self.assertEqual(count, found["thinnings"]["measurement"] - 1)      # (less fill_groups' own thinning)

    def test_the_count_ends_where_it_is_certain_and_before_the_wide_thinnings(self):
        asked = []

        def stop(seconds: float) -> bool:
            asked.append(seconds)
            return True

        found = sized.piece(self.fill, self.pads, self.amps, self.heavy, FULL, 16, shared=False, stop=stop)
        self.assertFalse(found["complete"])
        self.assertEqual(len(asked), 1)
        # the finest first: 0.0625, 0.125, 0.25 and 0.5 mm leave the spokes standing; at 1 mm the pads are apart
        self.assertEqual(found["thinned"], 5)
        self.assertEqual(found["widths"], [0.0625, 0.125, 0.25, 0.5, 1.0])

    def test_a_narrow_full_width_is_thinned_first_and_most_pieces_end_there(self):
        """0.4 mm for the net's whole current: the spokes of 0.6 mm join every pad at that width - the judge makes its
        one thinning and searches nothing, and so does the count (it does not thin the piece seven times to learn it)."""
        found = sized.piece(self.fill, self.pads, self.amps, self.heavy, 0.4, 9, shared=False)
        self.assertTrue(found["complete"])
        self.assertEqual((found["searched"], found["narrow"], found["thinned"]), (0, 0, 1))
        self.assertEqual(found["thinnings"], {"measurement": 1, "judgement": 2, "reading": 1, "reading_compare": 0})
        together = sized.piece(self.fill, self.pads, self.amps, self.heavy, 0.4, 9, shared=True)
        self.assertEqual(together["thinnings"], {"measurement": 1, "judgement": 1, "reading": 1, "reading_compare": 0})

    def test_a_narrow_full_width_with_narrower_spokes_is_searched_side_by_side(self):
        found = sized.piece(self.fill, self.pads, self.amps, self.heavy, 1.0, sized.HALVINGS, shared=False)
        sides = len(self.pads)
        self.assertTrue(found["complete"])
        self.assertEqual((found["searched"], found["narrow"], found["thinned"]), (sides, sides, 8))
        self.assertEqual(found["thinnings"]["measurement"], 1 + 8 * sides)
        self.assertEqual(found["widths"][0], 1.0)

    def test_wide_spokes_join_the_pads_at_a_wider_halving(self):
        fill, pads = pour(spoke=1.5)
        found = sized.piece(fill, pads, self.amps, self.heavy, FULL, sized.HALVINGS, shared=False)
        self.assertTrue(found["complete"])
        self.assertEqual(found["narrow"], len(pads))
        self.assertEqual(found["thinnings"]["measurement"], 1 + 8 * len(pads))


class TheSearchTogetherFromEightThinnings(unittest.TestCase):
    """B-319: `sized.together_bounds` - what the judge's search of several sides TOGETHER asks below the full width, counted
    from the eight thinnings alone: at least and at most."""
    PREFIX = [40.0, 13.0, 6.0, 2.5, 1.2, 1.1, 1.0, 1.0]        # seconds of one thinning at w0, w0/2 ... w0/2^7

    def test_for_one_side_both_counts_are_the_walk_of_one_side(self):
        for k in (1, 4, 7, None):
            (low_s, low_n), (up_s, up_n) = sized.together_bounds([k], self.PREFIX, 16)
            seconds, count = sized.walk(self.PREFIX, k, 16)
            self.assertEqual((low_n, up_n), (count - 1, count - 1), k)                  # (less the thinning at the full width)
            self.assertAlmostEqual(low_s, seconds - self.PREFIX[0], places=9, msg=str(k))
            self.assertGreaterEqual(up_s, low_s, k)

    def test_the_sides_of_one_bracket_ask_one_width_a_level_at_least_and_a_doubling_number_at_most(self):
        (low_s, low_n), (up_s, up_n) = sized.together_bounds([4] * 100, self.PREFIX, 16)
        self.assertEqual(low_n, 4 + 12)                        # the halvings 1 .. 4 once, twelve levels inside the bracket
        self.assertEqual(up_n, 4 + (1 + 2 + 4 + 8 + 16 + 32 + 64) + 100 * 5)
        self.assertAlmostEqual(low_s, sum(self.PREFIX[1:5]) + 12 * self.PREFIX[4])       # at the bracket's cheaper end
        self.assertAlmostEqual(up_s, sum(self.PREFIX[1:5]) + (127 + 500) * self.PREFIX[3])   # ... and at its dearer one

    def test_every_bracket_is_counted_by_itself_and_the_halvings_once_for_all(self):
        (_low_s, low_n), (_up_s, up_n) = sized.together_bounds([2, 2, 5, None], self.PREFIX, 7)
        # the halvings 1 .. 7 once (one side is apart at all of them); the bracket of the second halving: five levels,
        # two sides (at most 1, 2, 2, 2, 2); that of the fifth: two levels, one side; below the seventh: nothing in seven
        self.assertEqual(low_n, 7 + 5 + 2)
        self.assertEqual(up_n, 7 + 9 + 2)
        self.assertEqual(sized.together_bounds([], self.PREFIX, 7), ((0.0, 0), (0.0, 0)))
        (_s, shallow), _up = sized.together_bounds([6], self.PREFIX, 3)                        # a search of three halvings ends above
        self.assertEqual(shallow, 3)                                                     # the side's bracket


class TheSumsOfABoundedCount(unittest.TestCase):
    """B-319: size() sums both bounds - THE COUNT IS THE LEAST (`at_least`), the most stands beside it (`bounds`)."""

    def sized_with(self, room: float, most=None) -> dict:
        fill, pads = pour()
        graph = types.SimpleNamespace(pieces=[("F.Cu", fill, None)], index={("piece", 0): 0}, amps=4.0)
        context = types.SimpleNamespace(nets_with_current=lambda: ["GND"])
        sides = [{"amps": 1.0, "terminals": [index]} for index in range(len(pads))]
        least = {"measurement": 10.0, "judgement": 100.0, "reading": 50.0, "reading_compare": 20.0}
        upper = dict(most or {"measurement": 20.0, "judgement": 300.0, "reading": 90.0, "reading_compare": 45.0})
        upper.setdefault("reading_compare", least["reading_compare"])       # (C-619's share of the reading: a piece has it)
        counted = {"complete": True, "searched": 4, "narrow": 4, "thinned": 8, "bounded": True, "widths": [8.0], "unit_s": [0.01],
                   "seconds": least,
                   "thinnings": {"measurement": 9, "judgement": 44, "reading": 30, "reading_compare": 12},
                   "seconds_up": upper,
                   "thinnings_up": {"measurement": 13, "judgement": 113, "reading": 40, "reading_compare": 18}}
        with mock.patch.object(sized, "piece", return_value=counted), \
                mock.patch.multiple(checks_current, create=True, widest_ways=lambda *asked, **named: None, NECK_CURRENT="net",
                                    copper_graph=lambda _context, _net: graph,
                                    sides_of_piece=lambda _graph, _node: [dict(side) for side in sides],
                                    required_width=lambda _context, _net, _layer, _amps: (FULL,),
                                    terminal_shape=lambda _graph, node, _layer: pads[node]):
            return sized.size(context, room=room)

    def test_where_even_the_most_fits_the_count_is_still_the_least(self):
        """system76_launch.route, 2026-12-08: counted at the most, the reading of the necks (732 s against 514 s left)
        was left out although it fits at the least - what is held against the count is held against the least."""
        found = self.sized_with(1000.0)
        self.assertEqual((found["at_least"], found["bounded"]), (True, 1))
        self.assertNotIn("at_most", found)
        self.assertNotIn("upper", found)
        self.assertEqual((found["seconds"]["judgement"], found["thinnings"]["judgement"]), (100.0, 44))
        self.assertEqual((found["seconds"]["reading"], found["bounds"]["reading"]), (50.0, [50.0, 90.0]))
        self.assertEqual(found["bounds"]["judgement"], [100.0, 300.0])
        self.assertEqual((sized.most(found), sized.most(found, "reading"), sized.most(found, "measurement")), (300.0, 90.0, 20.0))
        self.assertTrue(sized.fits(found, 1000.0))             # even the most fits: sure
        # C-619's share of the reading has its two bounds too, and `fits` takes it off at its most (90 - 45 s)
        self.assertEqual((found["bounds"]["reading_compare"], sized.most(found, "reading_compare")), ([20.0, 45.0], 45.0))
        self.assertFalse(sized.fits(found, 50.0, "reading"))
        self.assertTrue(sized.fits(found, 50.0, "reading", less=("reading_compare",)))
        self.assertFalse(sized.fits(found, 44.0, "reading", less=("reading_compare",)))
        said = sized.said(found)
        self.assertIn("a judgement asks at least 100 s", said)
        self.assertIn("between 100 and 300 s", said)

    def test_between_the_two_the_count_is_the_least_and_it_is_said(self):
        found = self.sized_with(200.0)
        self.assertEqual((found["at_least"], found["bounded"]), (True, 1))
        self.assertEqual(found["seconds"]["judgement"], 100.0)
        self.assertEqual(found["bounds"]["judgement"], [100.0, 300.0])
        self.assertFalse(sized.fits(found, 200.0))             # NOT SURE to fit: the most is past it (the stage does not ask)
        self.assertTrue(sized.fits(found, 300.0))
        self.assertFalse(sized.fits(found, 99.0))
        said = sized.said(found)
        self.assertIn("a judgement asks at least 100 s", said)
        self.assertIn("between 100 and 300 s", said)
        self.assertIn("not walked", said)

    def test_where_the_two_bounds_are_one_the_count_is_said_as_it_is(self):
        found = self.sized_with(200.0, most={"measurement": 10.0, "judgement": 100.0, "reading": 50.0})
        self.assertEqual((found["at_least"], found["bounded"]), (False, 1))
        self.assertEqual(found["bounds"]["judgement"], [100.0, 100.0])
        said = sized.said(found)
        self.assertIn("a judgement asks about 100 s", said)
        self.assertIn("its two bounds are one", said)
        self.assertNotIn("between 100 and 100", said)
        self.assertEqual(sized.most(found), 100.0)
        self.assertEqual((sized.most(None), sized.most({}), sized.most(Stage.count(40.0))), (0.0, 0.0, 40.0))    # one number: itself

class Stage:
    """Stand-ins for what `_a_judgement_fits` asks of a run."""

    def __init__(self, limit=1800.0, left=500.0, held_back=100.0):
        self.lines = []
        self.run = types.SimpleNamespace(options={"time_limit": limit}, time_left=lambda: left, log=self.lines.append)
        self.clock = route_run._Clock(self.run)
        self.clock.reserve = held_back
        self.state = {"clock": self.clock, "asked": 0}
        self.router = types.SimpleNamespace(laid=[object()])
        self.board = types.SimpleNamespace(path=Path("board.kicad_pcb"), copper_zones=[])
        self.target = Path("scratch") / "result_0" / "board.kicad_pcb"      # the fill the judge will read
        self.loaded, self.read = [], []

    @staticmethod
    def count(judgement: float, reading: float = 0.0, pieces: int = 2) -> dict:
        return {"model": "a search a side", "pieces": pieces, "sides": 5, "narrow": 5, "at_least": False,
                "thinnings": {"measurement": 41, "judgement": 257, "reading": 136},
                "seconds": {"measurement": judgement / 6.0, "judgement": judgement, "reading": reading}, "worst": None}

    def asked(self) -> bool:
        """`_a_judgement_fits` as `_settle` asks it: with the board KiCad has just filled. The board that is loaded and
        the one handed to the judge's context are kept (`loaded`, `read`)."""
        def load(path):
            self.loaded.append(Path(path))
            return ("the fill of", Path(path))

        def context(board, *_more):
            self.read.append(board)
            return object()

        with mock.patch.object(route_run.Board, "load", side_effect=load), \
                mock.patch.object(route_run.power_module, "judge_context", side_effect=context):
            return route_run._a_judgement_fits(self.run, self.router, self.target, {}, {}, self.state)

    def fits(self, counted) -> bool:
        with mock.patch("pcbx.route.sized.size", side_effect=counted if isinstance(counted, Exception) else None,
                        return_value=None if isinstance(counted, Exception) else counted), \
                mock.patch("pcbx.route.sized.said", return_value="the count"):
            return self.asked()


class DoesOneJudgementFit(unittest.TestCase):
    def test_a_judgement_that_fits_is_held_back_from_then_on(self):
        stage = Stage(left=500.0, held_back=100.0)
        self.assertTrue(stage.fits(Stage.count(200.0)))
        self.assertTrue(stage.state["sized"]["fits"])
        self.assertAlmostEqual(stage.clock.reserve, 1.5 * (200.0 + route_run.END_OF_RUN_S))
        self.assertIsNone(stage.clock.closed)
        self.assertEqual(len(stage.lines), 1)                  # the count and what is held back: one line, once
        self.assertIn("one judgement of this board is counted at about 200 s before the first is asked", stage.lines[0])
        self.assertIn("500 s of the limit are left, 322 s are held back from now on (B-315)", stage.lines[0])
        self.assertEqual(stage.state["sized"]["counted_on"], "KiCad's fill of the board with the copper of this run")
        self.assertTrue(stage.asked())                         # a later round of the same settle says nothing more
        self.assertEqual(len(stage.lines), 1)

    def test_a_small_judgement_changes_nothing_the_stage_held_back(self):
        stage = Stage(left=500.0, held_back=100.0)
        self.assertTrue(stage.fits(Stage.count(40.0)))
        self.assertEqual(stage.clock.reserve, 100.0)

    def test_a_judgement_that_does_not_fit_closes_the_run(self):
        stage = Stage(left=500.0, held_back=100.0)
        self.assertFalse(stage.fits(Stage.count(5000.0)))
        self.assertFalse(stage.state["sized"]["fits"])
        self.assertTrue(stage.state["sized"]["sure"])           # (a count of one number: what it calls too long is too long)
        self.assertTrue(stage.state["not_judged"].startswith("no judgement of a board with copper of this run fits"))
        self.assertIn("5000 s", stage.state["not_judged"])
        self.assertEqual(stage.clock.closed, stage.state["not_judged"])
        self.assertEqual(stage.clock.left(), 0.0)
        self.assertEqual(stage.clock.left_for_mending(), 0.0)
        self.assertEqual(len(stage.lines), 1)
        self.assertIn("B-315", stage.lines[0])

    @staticmethod
    def between(least: float, most: float) -> dict:
        """A count of the sides searched together (K-022): two numbers a sum (pcbx.route.sized, `bounds`)."""
        return dict(Stage.count(least, reading=least), at_least=True, bounded=1,
                    bounds={"measurement": [least / 6.0, most / 6.0], "judgement": [least, most], "reading": [least, most]})

    def test_between_the_two_bounds_the_judgement_is_not_asked_and_both_numbers_are_said(self):
        """lumenpnp_mobo.route with K-022's judge, 2026-12-08: counted 314 to 3943 s with 1229 s left and asked on the
        least - the judgement came back after 1562 s, past the limit, and the row ended after 3423 s without copper.
        Between the two the count cannot promise that a judgement comes back in time: it is not asked (D-065)."""
        stage = Stage(left=500.0, held_back=100.0)
        self.assertFalse(stage.fits(self.between(200.0, 900.0)))
        self.assertEqual((stage.state["sized"]["fits"], stage.state["sized"]["sure"]), (False, False))
        self.assertTrue(stage.state["not_judged"].startswith("a judgement of a board with copper of this run is not sure to fit"))
        self.assertIn("between 200 and 900 s by the count", stage.state["not_judged"])
        self.assertIn("500 s were left", stage.state["not_judged"])
        self.assertEqual(stage.clock.closed, stage.state["not_judged"])
        self.assertEqual(stage.clock.left(), 0.0)
        self.assertEqual(len(stage.lines), 1)
        self.assertIn("B-315", stage.lines[0])

    def test_where_even_the_most_fits_the_judgement_is_asked(self):
        stage = Stage(left=500.0, held_back=100.0)
        self.assertTrue(stage.fits(self.between(200.0, 400.0)))
        self.assertTrue(stage.state["sized"]["fits"])
        self.assertNotIn("sure", stage.state["sized"])
        self.assertIsNone(stage.clock.closed)
        self.assertIn("one judgement of this board is counted between 200 and 400 s before the first is asked", stage.lines[0])
        self.assertAlmostEqual(stage.clock.reserve, 1.5 * (200.0 + route_run.END_OF_RUN_S))     # (held back by the count, as before)

    def test_where_even_the_least_does_not_fit_it_is_certain_as_before(self):
        stage = Stage(left=500.0, held_back=100.0)
        self.assertFalse(stage.fits(self.between(600.0, 900.0)))
        self.assertEqual((stage.state["sized"]["fits"], stage.state["sized"]["sure"]), (False, True))
        self.assertTrue(stage.state["not_judged"].startswith("no judgement of a board with copper of this run fits"))
        self.assertIn("at least 600 s", stage.state["not_judged"])

    def test_a_later_round_of_a_count_with_two_bounds_is_held_against_the_most_too(self):
        stage = Stage(left=500.0, held_back=100.0)
        self.assertTrue(stage.fits(self.between(200.0, 400.0)))
        stage.run.time_left = lambda: 320.0                    # 400 s fit into 320 s + the 100 s of the old guess ...
        self.assertTrue(stage.asked())
        stage.run.time_left = lambda: 250.0                    # ... and not into 250 s + 100 s, though the least would
        self.assertFalse(stage.asked())
        self.assertFalse(stage.state["sized"]["sure"])

    def test_what_the_stage_always_held_back_for_a_judgement_is_still_given(self):
        stage = Stage(left=20.0, held_back=100.0)             # late: the old guess covers a judgement of 90 s
        self.assertTrue(stage.fits(Stage.count(90.0)))
        self.assertIsNone(stage.clock.closed)

    def test_a_later_round_may_end_as_late_as_the_stages_end_always_could(self):
        stage = Stage(left=500.0, held_back=100.0)
        self.assertTrue(stage.fits(Stage.count(300.0)))
        stage.run.time_left = lambda: 250.0                    # a reading took its time: 300 s do not fit into 250 s ...
        self.assertTrue(stage.asked())
        stage.run.time_left = lambda: 150.0                    # ... but they fit with the 100 s of the old guess; not here
        self.assertFalse(stage.asked())
        self.assertIsNotNone(stage.clock.closed)

    def test_the_count_is_made_once_a_run(self):
        stage = Stage()
        self.assertTrue(stage.fits(Stage.count(200.0)))
        with mock.patch("pcbx.route.sized.size", side_effect=AssertionError("counted twice")):
            self.assertTrue(stage.asked())
        self.assertEqual(len(stage.loaded), 1)                 # ... and the fill is loaded for the count alone

    def test_the_count_is_made_on_the_fill_the_judge_will_read(self):
        stage = Stage()
        self.assertTrue(stage.fits(Stage.count(200.0)))
        self.assertEqual(stage.loaded, [stage.target])         # KiCad's fill of the board with the run's copper ...
        self.assertEqual(stage.read, [("the fill of", stage.target)])      # ... and no other board is counted

    def test_a_board_without_a_side_at_the_full_width_fits_whatever_is_left(self):
        stage = Stage(left=-5.0, held_back=0.0)
        self.assertTrue(stage.fits(Stage.count(0.0, pieces=0)))
        self.assertIsNone(stage.clock.closed)

    def test_a_count_that_fails_costs_nothing(self):
        stage = Stage()
        self.assertTrue(stage.fits(RuntimeError("no such layer")))
        self.assertEqual(stage.state["sized"], {})
        self.assertIn("was not sized", stage.lines[0])

    def test_without_a_limit_nothing_is_counted(self):
        stage = Stage()
        stage.run.time_left = lambda: None
        with mock.patch("pcbx.route.sized.size", side_effect=AssertionError("counted without a limit")):
            self.assertTrue(stage.asked())
        self.assertNotIn("sized", stage.state)
        self.assertEqual(stage.loaded, [])                     # (no board is loaded for nothing)


class DoesTheReadingFit(unittest.TestCase):
    def stage(self, left: float) -> Stage:
        stage = Stage(left=left, held_back=100.0)
        stage.state["sized"] = dict(Stage.count(200.0, reading=300.0), said="the count", held_back_s=100.0)
        return stage

    def test_a_reading_that_leaves_room_for_one_judgement_is_made(self):
        stage = self.stage(600.0)
        self.assertTrue(route_run._the_reading_fits(stage.run, stage.state))
        self.assertEqual(stage.lines, [])

    def test_a_reading_that_does_not_is_left_out_and_said_once(self):
        stage = self.stage(400.0)
        self.assertFalse(route_run._the_reading_fits(stage.run, stage.state))
        self.assertFalse(route_run._the_reading_fits(stage.run, stage.state))
        self.assertEqual(len(stage.lines), 1)
        self.assertIn("500 s", stage.lines[0])
        self.assertIn("B-315", stage.lines[0])
        self.assertIn("the necks of the pours are not read", stage.lines[0])

    def test_a_reading_counted_with_two_bounds_is_made_only_where_even_the_most_leaves_room(self):
        stage = Stage(left=700.0, held_back=100.0)
        stage.state["sized"] = dict(Stage.count(200.0, reading=300.0), said="the count", held_back_s=100.0, at_least=True,
                                    bounded=1, bounds={"measurement": [30.0, 60.0], "judgement": [200.0, 400.0],
                                                       "reading": [300.0, 450.0]})
        self.assertFalse(route_run._the_reading_fits(stage.run, stage.state))        # 500 s at least would fit, 850 s at most do not
        self.assertIn("are counted at up to 850 s and 700 s of the limit are left", stage.lines[0])
        stage.run.time_left = lambda: 900.0
        stage.state["sized"].pop("reading_left_out")
        self.assertTrue(route_run._the_reading_fits(stage.run, stage.state))

    def test_without_a_count_the_reading_is_made_as_before(self):
        stage = Stage(left=1.0)
        self.assertTrue(route_run._the_reading_fits(stage.run, stage.state))
        stage.state["sized"] = {}
        self.assertTrue(route_run._the_reading_fits(stage.run, stage.state))


class TheReadingWithoutTheNecks(unittest.TestCase):
    """`_read_as_the_judge(with_necks=False)`: the judge's measurement of the pours' necks is left out, the run's own
    copper is read all the same."""

    def read(self, with_necks: bool) -> tuple:
        stage = Stage()
        stage.state.update(fills_of_the_input={("zone", "F.Cu"): object()}, pours=["GND"])
        with mock.patch.object(route_run.Board, "load", return_value=object()), \
                mock.patch.object(route_run.power_module, "judge_context", return_value=object()), \
                mock.patch.object(route_run.power_module, "narrower_on_the_fill", return_value={}) as necks, \
                mock.patch.object(route_run.power_module, "small_on_the_fill", return_value={}) as small:
            taken = route_run._read_as_the_judge(stage.run, stage.router, stage.board, Path("filled.kicad_pcb"),
                                                 {"filled_board": "input.kicad_pcb"}, {}, {}, stage.state,
                                                 with_necks=with_necks)
        return taken, necks.call_count, small.call_count

    def test_with_the_necks_both_parts_are_read(self):
        self.assertEqual(self.read(True), (0, 1, 1))

    def test_without_them_the_runs_own_copper_is_still_read(self):
        self.assertEqual(self.read(False), (0, 0, 1))


class TheSameBoardIsNotJudgedTwice(unittest.TestCase):
    """B-319 (lumenpnp_mobo.route, 2026-12-08: the first judgement came back after 1562 s, past the limit, refused - and
    the last settle asked the judge about the same board once more, 1285 s): `_refused_with_no_time_left`."""

    @staticmethod
    def early(ok: bool = False, out_of_time: bool = True) -> dict:
        return {"verdict": {"ok": ok, "breaks": []}, "out_of_time": out_of_time, "new_items": {"tracks": ["t1", "t2"], "vias": ["v1"]}}

    @staticmethod
    def router(*uuids) -> types.SimpleNamespace:
        return types.SimpleNamespace(laid=[types.SimpleNamespace(uuid=uuid) for uuid in uuids])

    def test_a_refusal_that_came_back_with_no_time_left_stands_where_nothing_was_laid_since(self):
        self.assertTrue(route_run._refused_with_no_time_left(self.early(), None, self.router("t1", "t2", "v1")))

    def test_every_other_case_is_settled_as_before(self):
        same = self.router("t1", "t2", "v1")
        self.assertFalse(route_run._refused_with_no_time_left(None, None, same))                   # no judgement after the critical nets
        self.assertFalse(route_run._refused_with_no_time_left(self.early(ok=True), None, same))   # accepted: the checkpoint's line
        self.assertFalse(route_run._refused_with_no_time_left(self.early(out_of_time=False), None, same))      # time for another
        self.assertFalse(route_run._refused_with_no_time_left(self.early(), {"target": "a board"}, same))     # a board to fall back to
        self.assertFalse(route_run._refused_with_no_time_left(self.early(), None, self.router("t1", "t2", "v1", "t3")))   # copper laid since
        self.assertFalse(route_run._refused_with_no_time_left(self.early(), None, self.router("t1")))                     # ... or taken off


class Reached(Exception):
    """The settle went on to its own work."""


class TheSettleCountsOnItsOwnFill(unittest.TestCase):
    """`_settle` with stand-ins for everything it does before the count: the sweep, the flags, the save, KiCad's fill."""

    def settle(self, stage: Stage):
        self.calls = []
        stage.run.scratch = lambda name: Path("scratch") / name
        stage.board.save = lambda path: (self.calls.append("saved"), Path(path))[1]
        pristine = types.SimpleNamespace(dir=Path("input"), name="board")
        with mock.patch.object(route_run.kicad, "refill_zones", side_effect=lambda laid, target: self.calls.append("filled")), \
                mock.patch.object(route_run.kicad, "copy_project_context"), \
                mock.patch.object(route_run, "_sweep_before_kicad", side_effect=lambda *_asked: self.calls.append("swept")), \
                mock.patch.object(route_run.teardrops_module, "unflag", return_value=[]), \
                mock.patch.object(route_run.teardrops_module, "flag", return_value={"items": []}), \
                mock.patch.object(route_run, "_read_as_the_judge", side_effect=AssertionError("read")), \
                mock.patch.object(route_run, "_mend", side_effect=Reached), \
                mock.patch.object(route_run, "_new_items", side_effect=Reached):
            return route_run._settle(stage.run, stage.router, stage.board, pristine, None, {}, {}, {}, "jlcpcb", (), stage.state)

    def test_a_run_that_is_closed_is_not_settled_again(self):
        stage = Stage()
        stage.state["not_judged"] = "no judgement of a board with copper of this run fits the time limit: ..."
        settled = self.settle(stage)
        self.assertEqual(self.calls, [])                       # nothing is swept, saved or filled
        self.assertTrue(settled["out_of_time"])
        self.assertFalse(settled["verdict"]["ok"])
        self.assertEqual(settled["verdict"]["breaks"][0]["detail"], stage.state["not_judged"])
        self.assertEqual((settled["rounds"], settled["target"], settled["longest"]), (0, None, 0.0))
        self.assertEqual(settled["new_items"], {"tracks": [], "vias": [], "zones": []})

    def test_the_first_judgement_of_a_run_is_sized_on_the_stages_own_fill_and_before_the_reading_and_the_judge(self):
        stage = Stage()
        seen = []

        def does_not_fit(_run, _router, target, _classes, _currents, state) -> bool:
            self.calls.append("sized")
            seen.append(target)
            state["not_judged"] = "it does not fit"
            return False

        with mock.patch.object(route_run, "_a_judgement_fits", side_effect=does_not_fit):
            settled = self.settle(stage)                       # (a reading, a mend or a judgement would raise)
        self.assertEqual(self.calls, ["swept", "saved", "filled", "sized"])
        self.assertEqual(seen, [stage.target])                 # the board KiCad has just filled, and no other
        self.assertEqual(settled["target"], stage.target)
        self.assertTrue(settled["out_of_time"])
        self.assertFalse(settled["verdict"]["ok"])
        self.assertEqual(settled["verdict"]["breaks"][0], {"rule": "the time limit", "detail": "it does not fit"})
        self.assertEqual(settled["rounds"], 0)

    def test_a_judgement_that_fits_lets_the_settle_go_on(self):
        stage = Stage()
        with mock.patch.object(route_run, "_a_judgement_fits", return_value=True) as asked:
            self.assertRaises(Reached, self.settle, stage)     # ... on to its mend
        self.assertEqual(asked.call_count, 1)
        self.assertEqual(self.calls, ["swept", "saved", "filled"])

    def test_after_a_judgement_has_come_back_the_stage_goes_by_what_it_measured(self):
        stage = Stage()
        stage.state["asked"] = 1
        with mock.patch.object(route_run, "_a_judgement_fits", side_effect=AssertionError("sized again")):
            self.assertRaises(Reached, self.settle, stage)
        self.assertEqual(self.calls, ["swept", "saved", "filled"])

    def test_a_run_without_copper_is_not_sized(self):
        stage = Stage()
        stage.router.laid = []
        with mock.patch.object(route_run, "_a_judgement_fits", side_effect=AssertionError("sized without copper")):
            self.assertRaises(Reached, self.settle, stage)     # (no mend without copper: on to what the judge is shown)
        self.assertEqual(self.calls, ["swept", "saved", "filled"])


if __name__ == "__main__":
    unittest.main()
