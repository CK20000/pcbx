"""
C-619 - the router's own reading of a pour's necks asks the judge once for all necks of a piece (pcbx/route/power.py
`_narrower`, `_ways_on_their_piece`; the judge's shared walk is K-022's: checks_current.necks_on and widest_ways).

BUILDER-B's finding of 2026-12-08 08:40: after K-022 the dear part of a judgement that is left was `_narrower`, which
asked `neck_on` once for every neck - a search of its own on the whole piece - and `_way_on` once more. Now every
question is collected and asked together: the necks of one piece share each thinning of the piece.

  * `_ways_on_their_piece` answers what `_way_on` answers, neck by neck, on pieces of every shape and for every width -
    and thins a piece ONCE for all necks that ask the same width;
  * `_narrower` finds the SAME necks with the same `now` and `was` (==, no tolerance) as the reading neck by neck -
    held against that reading written out here with the judge's own `neck_on` - remembers the same widest ways, and
    makes fewer thinnings: twenty necks of one piece are searched with a ninth of them; what reaches a side on
    rings is read as before; necks that are no question (wide enough, `at_least`, without a side, another zone)
    stay out;
  * what was remembered is not asked again.

No KiCad, no board: pieces of fill made of boxes, the judge's necks as plain dicts, a stand-in for the router.
"""
import random
import types
import unittest
from unittest import mock

from shapely.geometry import box
from shapely.geometry.base import BaseGeometry
from shapely.ops import unary_union

from pcbx.checker import checks_current
from pcbx.route import power

NET, ZONE, LAYER = "GND", "00000000-0000-4000-8000-00000000c619", "F.Cu"


class Thinnings:
    """Counts every thinning - a buffer by less than nothing - made while it is open (CHECKER-2's counter of K-022)."""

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


def necks_of(piece, sides) -> list:
    """The judge's necks of one piece as measured_necks(locate=True) hands them on (the keys the router reads): every
    third reaches its side on rings, the others are ways through the fill, measured up to the width of their current."""
    necks = []
    for index, (mine, rest) in enumerate(sides):
        below = (2.3, 50.27)[index % 2]
        ring = index % 3 == 0
        neck = {"kind": f"fill at pad {index}" if ring else f"neck in the fill towards pad {index}", "zone": ZONE, "layer": LAYER,
                "where": [round(mine.centroid.x, 3), round(mine.centroid.y, 3)], "amps": 3.0, "required_mm": below,
                "_side": mine, "_rest": rest, "_below": below, "_piece": piece}
        neck["width_mm"] = (checks_current.neck_on(neck, piece) if ring
                            else checks_current.widest_way(piece, mine, rest, below)) or 0.0
        neck["ratio"] = min(1.0, neck["width_mm"] / below)
        necks.append(neck)
    return necks


def one_by_one(necks, reference, remembered) -> list:
    """THE READING NECK BY NECK, as `_narrower` made it before C-619 - the judge's `neck_on` once a neck and `_way_on`
    once more: [(the neck's number, on rings?, now, was)] of the necks that are narrower than on the input."""
    found = []
    for number, neck in enumerate(necks):
        key = (str(neck.get("zone")), neck["layer"])
        if neck.get("at_least") or not neck["ratio"] < 1.0 - 1e-6 or neck.get("_side") is None:
            continue
        before = reference.get(key)
        if before is None or before.is_empty:
            continue
        ring = neck["kind"].startswith("fill at")
        if ring:
            now, was = checks_current.neck_on(neck, neck["_piece"]), checks_current.neck_on(neck, before)
            if now is None or was is None or not now < was - power.NECK_KEPT_MM:
                continue
        else:
            side, rest = neck["_side"], neck["_rest"]
            mark = (NET, key, neck["kind"], tuple(neck["where"]), round(side.area, 3), tuple(round(value, 2) for value in side.bounds),
                    round(rest.area, 3), tuple(round(value, 2) for value in rest.bounds))
            if mark not in remembered:
                remembered[mark] = checks_current.neck_on(neck, before, ruler=power.NECK_RULER_MM)
            was = remembered[mark]
            if was is None or was - power.NECK_KEPT_MM <= 0.02 or power._way_on(neck, neck["_piece"], was - power.NECK_KEPT_MM):
                continue
            now = float(neck["width_mm"])
        found.append((number, ring, float(now), float(was)))
    return found


def router_of() -> types.SimpleNamespace:
    """What `_narrower` reads of a router: the net's zones, the copper the run laid (none), a net's clearance."""
    zone = types.SimpleNamespace(uuid=ZONE, net=NET, clearance=0.2, min_thickness=0.25)
    return types.SimpleNamespace(board=types.SimpleNamespace(copper_zones=[zone]), laid=[],
                                 parameters=lambda net: {"clearance": 0.2})


def read(necks, reference, remembered) -> list:
    """`_narrower` on these necks: [(the neck's number, on rings?, now, was)]. What it does AFTER the reading - the
    search for the copper to blame, which thins the fill too and is what it was - is left out here: the thinnings
    that are counted are the reading's."""
    numbers = {id(neck): number for number, neck in enumerate(necks)}
    with mock.patch.object(checks_current, "measured_necks", return_value=necks), \
            mock.patch.object(power, "_lost_room", return_value=None), \
            mock.patch.object(power, "_lost_at_the_rings", return_value=None), \
            mock.patch("pcbx.checker.gate._across_the_way", return_value=[]):
        found = power._narrower(router_of(), NET, None, None, reference, None, remembered)
    return [(numbers[id(entry["neck"])], entry["ring"], entry["now"], entry["was"]) for entry in found]


class TheWaysOfManyNecks(unittest.TestCase):
    def test_every_neck_gets_the_answer_it_gets_alone(self):
        rng = random.Random(619)
        asked = 0
        yes = 0
        for _ in range(10):
            piece, sides = scene(rng)
            if len(sides) < 3:
                continue
            necks = [{"_side": mine, "_rest": rest, "_piece": piece} for mine, rest in sides]
            pairs = [(neck, width) for width in (0.05, 0.4, 0.4, 1.3, 2.295, 7.0, 50.265) for neck in necks]
            alone = [power._way_on(neck, neck["_piece"], width) for neck, width in pairs]
            self.assertEqual(power._ways_on_their_piece(pairs), alone)
            asked += len(pairs)
            yes += sum(alone)
        self.assertGreater(asked, 300)
        self.assertGreater(yes, 30)                            # both answers are there: the measure can fail
        self.assertGreater(asked - yes, 30)
        self.assertEqual(power._ways_on_their_piece([]), [])
        self.assertEqual(power._ways_on_their_piece([({"_side": box(0, 0, 1, 1), "_rest": box(3, 0, 4, 1), "_piece": None}, 0.5)]),
                         [False])                              # no piece: no way, as _way_on says of no fill

    def test_a_piece_is_thinned_once_for_all_necks_of_one_width(self):
        piece = box(0, 0, 60, 40).difference(box(10, 5, 50, 35))               # a frame 5 to 10 mm wide
        pads = [box(1 + 2.5 * index, 1, 2 + 2.5 * index, 1.6) for index in range(20)]
        necks = [{"_side": pad, "_rest": unary_union([other for other in pads if other is not pad]), "_piece": piece}
                 for pad in pads]
        with Thinnings() as together:
            answers = power._ways_on_their_piece([(neck, 2.295) for neck in necks] + [(neck, 12.0) for neck in necks])
        with Thinnings() as alone:
            one_at_a_time = [power._way_on(neck, piece, 2.295) for neck in necks] + [power._way_on(neck, piece, 12.0) for neck in necks]
        self.assertEqual(answers, one_at_a_time)
        self.assertEqual(answers, [True] * 20 + [False] * 20)  # the frame is 5 mm wide at its narrowest
        self.assertEqual((together.made, alone.made), (2, 40))


class TheReading(unittest.TestCase):
    def scenes(self):
        rng = random.Random(6190)
        for _ in range(8):
            piece, sides = scene(rng)
            if len(sides) < 4:
                continue
            necks = necks_of(piece, sides)
            # the input's fill was wider: today's piece has lost 0.15 mm all round - every neck is narrower now
            yield necks, {(ZONE, LAYER): piece.buffer(0.15, join_style=2)}

    def test_the_same_necks_with_the_same_widths_as_neck_by_neck(self):
        found = 0
        searched = 0
        thinned = [0, 0]
        for necks, reference in self.scenes():
            before, after = {}, {}
            with Thinnings() as alone:
                expected = one_by_one(necks, reference, before)
            with Thinnings() as together:
                got = read(necks, reference, after)
            self.assertEqual(got, expected)                    # ==: the same floats
            self.assertEqual(after, before, "the widest ways on the input's fill that are remembered")
            self.assertTrue(after)
            self.assertLessEqual(together.made, alone.made)
            thinned = [thinned[0] + together.made, thinned[1] + alone.made]
            found += len(got)
            searched += len(after)
        self.assertGreater(found, 15)
        self.assertGreater(searched, 15)
        self.assertLess(thinned[0], thinned[1], "the necks of a piece share its thinnings")

    def test_twenty_necks_of_one_piece_share_the_thinnings_of_their_search(self):
        """The measure of C-619 (BUILDER-B's finding): 20 necks of one piece that need the same width were 20 searches of
        the widest way on the input's fill and 20 looks at today's piece - each a thinning of the whole piece a step.
        Together they are ONE search level by level - a thinning for every width that is asked at a level, and the sides
        ask the same until the last halvings - and one look for every width that is looked for."""
        piece = box(0, 0, 60, 40).difference(box(10, 5, 50, 35))               # a frame 5 to 10 mm wide
        pads = [box(1 + 2.5 * index, 1, 2 + 2.5 * index, 1.6) for index in range(20)]
        necks = []
        for index, pad in enumerate(pads):
            rest = unary_union([other for other in pads if other is not pad])
            width = checks_current.widest_way(piece, pad, rest, 50.27)
            necks.append({"kind": f"neck in the fill towards pad {index}", "zone": ZONE, "layer": LAYER,
                          "where": [round(pad.centroid.x, 3), round(pad.centroid.y, 3)], "amps": 24.7, "required_mm": 50.27,
                          "_side": pad, "_rest": rest, "_below": 50.27, "_piece": piece, "width_mm": width,
                          "ratio": width / 50.27})
        reference = {(ZONE, LAYER): piece.buffer(0.15, join_style=2)}
        steps = checks_current.steps_for(50.27, power.NECK_RULER_MM)
        before, after = {}, {}
        with Thinnings() as alone:
            expected = one_by_one(necks, reference, before)
        with Thinnings() as together:
            got = read(necks, reference, after)
        self.assertEqual(got, expected)
        self.assertEqual(len(got), 20)                         # every neck lost 0.3 mm of its way
        self.assertEqual(after, before)
        self.assertEqual(alone.made, 20 * (1 + steps + 1))     # each neck: the search on the input's fill, the look at today's
        self.assertLess(together.made, alone.made // 5)        # (37 against 320 here: the sides part in the last halvings)
        self.assertEqual([ring for _number, ring, _now, _was in got], [False] * 20)

    def test_what_reaches_a_side_on_rings_is_read_as_before(self):
        """Five pads that stand half on the fill's edge: the copper that reaches each is a length on rings (no search).
        The input's fill reached 0.15 mm farther - every one of them has lost copper."""
        piece = box(0, 0, 20, 10)
        pads = [box(2 + 3 * index, -0.3, 3 + 3 * index, 0.3) for index in range(5)]
        necks = []
        for index, pad in enumerate(pads):
            neck = {"kind": f"fill at pad {index}", "zone": ZONE, "layer": LAYER, "where": [round(pad.centroid.x, 3), 0.0],
                    "amps": 24.7, "required_mm": 50.27, "_side": pad,
                    "_rest": unary_union([other for other in pads if other is not pad]), "_below": 50.27, "_piece": piece}
            neck["width_mm"] = checks_current.neck_on(neck, piece)
            neck["ratio"] = neck["width_mm"] / 50.27
            necks.append(neck)
        reference = {(ZONE, LAYER): piece.buffer(0.15, join_style=2)}
        expected = one_by_one(necks, reference, {})
        remembered = {}
        got = read(necks, reference, remembered)
        self.assertEqual(got, expected)
        self.assertEqual([(number, ring) for number, ring, _now, _was in got], [(index, True) for index in range(5)])
        for _number, _ring, now, was in got:
            self.assertGreater(was - now, 0.25)                # each ring has two ends that the input's fill reached past
        self.assertEqual(remembered, {}, "a length on rings is no search: nothing is remembered")

    def test_what_is_no_question_stays_out(self):
        necks, reference = next(self.scenes())
        whole = read(necks, reference, {})
        self.assertGreater(len(whole), 3)
        first = whole[0][0]
        for change, said in (({"at_least": True}, "a neck the judge only bounds from below"), ({"ratio": 1.0}, "wide enough"),
                             ({"_side": None}, "no side"), ({"zone": "another zone"}, "a zone the input has no fill of")):
            changed = [dict(neck, **change) if number == first else neck for number, neck in enumerate(necks)]
            numbers = [number for number, _ring, _now, _was in read(changed, reference, {})]
            self.assertEqual(numbers, [number for number, _ring, _now, _was in whole if number != first], said)
        self.assertEqual(read(necks, {}, {}), [])              # no fill of the input at all
        self.assertEqual(read(necks, {(ZONE, LAYER): necks[0]["_piece"]}, {}), [],
                         "the input's fill is today's piece: nothing is narrower")

    def test_what_is_remembered_is_not_searched_again(self):
        necks, reference = next(self.scenes())
        remembered = {}
        with Thinnings() as first:
            whole = read(necks, reference, remembered)
        kept = dict(remembered)
        with Thinnings() as second:
            again = read(necks, reference, remembered)
        self.assertEqual(again, whole)
        self.assertEqual(remembered, kept)
        self.assertLess(second.made, first.made)
        with mock.patch.object(checks_current, "necks_on", wraps=checks_current.necks_on) as asked:
            read(necks, reference, remembered)
        with_a_ruler = [call for call in asked.call_args_list if call.kwargs.get("ruler") is not None]
        self.assertEqual(with_a_ruler, [], "every widest way on the input is remembered: the ruler's search is not asked")


if __name__ == "__main__":
    unittest.main()
