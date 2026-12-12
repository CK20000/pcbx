"""
C-610 (F4-2) - the GEOMETRY of a meander as a pure function (pcbx.tune.shape; swarm/INTERFACES.md B.7).

  (1) every point lies inside the room it was given, the ends are the stretch's own ends;
  (2) the length it says it added is the length of its points - by pcbx.tune.length_of_points, and by pcbx.tune.length
      of the same points laid as tracks into a board (B-403's function);
  (3) amplitude, spacing and corners come from the registry's meander values, each with its reason (the legs keep
      the leg gap - the coupling rule -, every corner turns by 45 degrees, no piece is shorter than a track is wide);
  (4) where the room is too small it says how much it could add and what stops it - never a silent skip, never a
      partial meander handed over as whole;
  (5) a pair: both lines bent together, the gap kept along the meander, or the reason; and one line of a pair gets
      low bumps without legs;
  (6) a meander laid by it into a KiCad board passes KiCad's DRC with nothing new, and KiCad counts the length it
      said (class `AgainstKicad`, needs KiCad; PCBX_QUICK=1 leaves it out).
The function reads and writes no board and has no clock: its budget is counted in questions to the room.
"""
import copy
import math
import os
import shutil
import unittest

from shapely.geometry import LineString, box

from pcbx import params, tune
from pcbx.board import Board
from pcbx.project import Project
from pcbx.tests import test_tune_length as boards            # its small boards: board_of (a stack-up), bare_file
from pcbx.tune import judge, shape

QUICK = os.environ.get("PCBX_QUICK") == "1"
# a 0.2 mm track over a plane 0.2 mm below: what `values_for` gives on the four-layer board of the length tests
VALUES = {"leg_gap_mm": 0.6, "amplitude_max_mm": 3.0, "chamfer_mm": 0.2, "segment_min_mm": 0.2, "amplitude_min_mm": 0.2,
          "amplitude_step": 0.7, "amplitude_refine": 3}
STRETCH = {"start": [10.0, 10.0], "end": [30.0, 10.0], "width_mm": 0.2}
WIDE = box(9.0, 6.0, 31.0, 14.0)                               # 4 mm of room on either side of STRETCH
BASE = 1.0                                                    # leg gap + two corner cuts: what a bump takes of the run


def tearDownModule():
    shutil.rmtree(boards.TMP, ignore_errors=True)


def lengths_of(points):
    return [math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(points, points[1:])]


def turns_of(points):
    """The turn at every inner point, in degrees (positive: towards the +1 side of the piece before it)."""
    found = []
    for a, b, c in zip(points, points[1:], points[2:]):
        before = math.atan2(b[1] - a[1], b[0] - a[0])
        after = math.atan2(c[1] - b[1], c[0] - b[0])
        found.append(math.degrees((after - before + math.pi) % (2.0 * math.pi) - math.pi))
    return found


def in_room(points, room) -> bool:
    return bool(room.buffer(1e-6, join_style=2).covers(LineString(points)))


def legs_of(points, stretch=STRETCH):
    """The pieces that stand square to a stretch along x: [(x, the height they span)]."""
    return [(round(a[0], 6), abs(b[1] - a[1])) for a, b in zip(points, points[1:]) if abs(a[0] - b[0]) < 1e-9 and abs(a[1] - b[1]) > 1e-9]


class OneLine(unittest.TestCase):
    def well_formed(self, found, stretch, room, values=VALUES, least=None):
        """What holds for every meander: its ends, its room, its corners, its pieces, its length."""
        points = found["points"]
        self.assertEqual((points[0], points[-1]), (list(map(float, stretch["start"])), list(map(float, stretch["end"]))))
        self.assertTrue(in_room(points, room), "a point or a piece lies outside the room")
        self.assertTrue(all(point == [round(point[0], 6), round(point[1], 6)] for point in points))
        self.assertTrue(all(a != b for a, b in zip(points, points[1:])), "two points the same")
        for turn in turns_of(points):
            self.assertAlmostEqual(abs(turn), 45.0, places=3, msg="a corner that does not turn by 45 degrees")
        least = values["segment_min_mm"] if least is None else least
        self.assertGreaterEqual(min(lengths_of(points)), least - 1e-5, "a piece shorter than segment_min_mm")
        straight = tune.length_of_points([stretch["start"], stretch["end"]])
        self.assertAlmostEqual(found["added_mm"], tune.length_of_points(points) - straight, places=6)
        if found["ok"]:
            self.assertEqual(found["missing_mm"], 0.0)                 # a whole answer misses nothing - 0.0, not 0.000001
        else:
            self.assertAlmostEqual(found["missing_mm"], max(0.0, self.asked - found["added_mm"]), places=6)
        self.assertEqual(found["ok"], abs(self.asked - found["added_mm"]) <= 0.005)
        self.assertLessEqual(found["added_mm"], self.asked + 0.005, "more than was asked for")

    def meander(self, stretch, room, add, values=VALUES, **more):
        self.asked = add
        return shape.meander(stretch, room, add, values, **more)

    # ------------------------------------------------------------------------------------------- (1) the room, the ends
    def test_every_point_lies_in_the_room_and_the_ends_are_the_stretchs_own(self):
        found = self.meander(STRETCH, WIDE, 5.0)
        self.well_formed(found, STRETCH, WIDE)
        self.assertEqual((found["ok"], found["side"], found["why"], found["room_request"]), (True, 1, None, None))
        one_sided = box(9.0, 6.0, 31.0, 10.0)                  # the stretch lies ON the room's edge: the edge is part of it
        found = self.meander(STRETCH, one_sided, 5.0)
        self.well_formed(found, STRETCH, one_sided)
        self.assertEqual((found["ok"], found["side"]), (True, -1))             # the side that has room, though +1 is asked first
        self.assertTrue(all(point[1] <= 10.0 for point in found["points"]))
        low = box(9.0, 9.0, 31.0, 10.9)                        # 0.9 mm on the +1 side: the bumps are as high as the room
        found = self.meander(STRETCH, low, 5.0, side=1)
        self.well_formed(found, STRETCH, low)
        self.assertTrue(found["ok"])
        self.assertLessEqual(max(point[1] for point in found["points"]), 10.9 + 1e-6)
        self.assertGreater(found["amplitude_mm"], 0.85)        # ... and the room there is, is used
        corners = [[9.0, 6.0], [31.0, 6.0], [31.0, 14.0], [9.0, 14.0]]         # the room as a list of corner lists
        self.assertEqual(shape.meander(STRETCH, [corners], 5.0, VALUES)["points"], shape.meander(STRETCH, WIDE, 5.0, VALUES)["points"])

    def test_a_stretch_at_any_angle(self):
        for end in ([22.0, 19.0], [10.0, 28.0], [24.14, 24.14], [3.0, 2.5]):
            stretch = {"start": [10.0, 10.0], "end": end, "width_mm": 0.2}
            room = LineString([stretch["start"], stretch["end"]]).buffer(2.5, cap_style=2)
            for side in (1, -1):
                with self.subTest(end=end, side=side):
                    found = self.meander(stretch, room, 6.0, side=side)
                    self.well_formed(found, stretch, room)
                    self.assertEqual((found["ok"], found["side"]), (True, side))
                    dx, dy = end[0] - 10.0, end[1] - 10.0
                    out = max(found["points"], key=lambda point: abs((point[0] - 10.0) * -dy + (point[1] - 10.0) * dx))
                    across = ((out[0] - 10.0) * -dy + (out[1] - 10.0) * dx) / math.hypot(dx, dy)
                    self.assertGreater(across * side, 0.0)     # +1 is the side of the vector (-dy, dx)

    def test_something_in_the_room_is_gone_round_or_stayed_under(self):
        island = WIDE.difference(box(10.3, 11.0, 11.1, 11.4))  # copper where the first bump's legs would run
        found = self.meander(STRETCH, island, 2.5, side=1)
        self.well_formed(found, STRETCH, island)
        self.assertTrue(found["ok"])
        pocket = box(9.0, 9.9, 31.0, 10.1).union(box(14.0, 9.9, 16.6, 13.5))      # room for bumps in one place only
        found = self.meander(STRETCH, pocket, 3.0)
        self.well_formed(found, STRETCH, pocket)
        self.assertEqual((found["ok"], found["bumps"]), (True, 1))
        risen = [point for point in found["points"] if abs(point[1] - 10.0) > 0.1 + 1e-6]     # what leaves the strip ...
        self.assertTrue(risen and all(14.0 - 1e-6 <= point[0] <= 16.6 + 1e-6 for point in risen))   # ... stands in the pocket

    # ------------------------------------------------------------------------------------------- (2) the length
    def test_the_length_it_says_is_the_length_of_its_points(self):
        for add in (0.17, 0.25, 0.35, 0.5, 0.7, 1.0, 2.5, 7.3, 12.0, 40.0):
            with self.subTest(add=add):
                found = self.meander(STRETCH, WIDE, add)
                self.well_formed(found, STRETCH, WIDE)
                self.assertTrue(found["ok"], found["why"])
                self.assertAlmostEqual(found["added_mm"], add, delta=0.005)
                board = boards.board_of(name="shape")          # the same points laid as tracks: B-403's length of the net
                for start, end in zip(found["points"], found["points"][1:]):
                    board.add_track("A", "F.Cu", tuple(start), tuple(end), 0.2)
                self.assertAlmostEqual(tune.length(board, "A")["total_mm"] - 20.0, found["added_mm"], delta=0.01)
                self.assertAlmostEqual(tune.length(board, "A")["total_mm"] - 20.0, found["added_mm"], places=5)

    def test_one_bump_and_its_inverse(self):
        self.assertAlmostEqual(shape.added(1.0, 0.2), 2.0 - (8.0 - 4.0 * math.sqrt(2.0)) * 0.2, places=9)
        self.assertAlmostEqual(shape.added(0.3, 0.2), 0.3 * (2.0 * math.sqrt(2.0) - 2.0), places=9)      # no legs under 2 corner cuts
        for amplitude in (0.15, 0.4, 0.41, 1.0, 3.0):
            self.assertAlmostEqual(shape.amplitude_for(shape.added(amplitude, 0.2), 0.2), amplitude, places=9)
            points = shape.bump(BASE, amplitude, 0.2)
            self.assertAlmostEqual(tune.length_of_points(points) - BASE, shape.added(amplitude, 0.2), places=9)
            self.assertEqual((points[0], points[-1]), ((0.0, 0.0), (BASE, 0.0)))

    # ------------------------------------------------------------------------------------------- (3) the values
    def test_the_legs_keep_the_leg_gap_and_no_bump_is_higher_than_the_largest(self):
        found = self.meander(STRETCH, WIDE, 40.0)
        self.well_formed(found, STRETCH, WIDE)
        legs = legs_of(found["points"])
        self.assertEqual(len(legs), 2 * found["bumps"])
        places = [x for x, _height in legs]
        gaps = [round(b - a, 6) for a, b in zip(places, places[1:])]
        self.assertEqual(set(gaps), {0.6}, "the legs of a bump, and of two neighbours, stand the leg gap apart")
        self.assertLessEqual(found["amplitude_mm"], 3.0 + 1e-9)
        self.assertAlmostEqual(max(abs(point[1] - 10.0) for point in found["points"]), found["amplitude_mm"], places=6)
        self.assertAlmostEqual(found["points"][1][0] - 10.0, 0.2, places=6)        # the run kept before the first bump
        corner_pieces = [length for length in lengths_of(found["points"]) if abs(length - 0.2 * math.sqrt(2.0)) < 1e-6]
        self.assertEqual(len(corner_pieces), 4 * found["bumps"])                   # every corner is cut by the chamfer
        all_of_it = self.meander(STRETCH, WIDE, 500.0)                             # more than fits: every bump at the largest
        self.assertEqual((all_of_it["ok"], all_of_it["amplitude_mm"], all_of_it["bumps"]), (False, 3.0, 16))
        self.assertAlmostEqual(all_of_it["added_mm"], 16 * shape.added(3.0, 0.2), places=4)

    def test_other_values_another_shape(self):
        wide_legs = self.meander(STRETCH, WIDE, 40.0, dict(VALUES, leg_gap_mm=1.2))
        self.well_formed(wide_legs, STRETCH, WIDE, dict(VALUES, leg_gap_mm=1.2))
        places = [x for x, _height in legs_of(wide_legs["points"])]
        self.assertEqual({round(b - a, 6) for a, b in zip(places, places[1:])}, {1.2})
        low = self.meander(STRETCH, WIDE, 12.0, dict(VALUES, amplitude_max_mm=1.0))
        self.well_formed(low, STRETCH, WIDE, dict(VALUES, amplitude_max_mm=1.0))
        self.assertTrue(low["ok"])
        self.assertLessEqual(low["amplitude_mm"], 1.0 + 1e-9)
        self.assertGreater(low["bumps"], self.meander(STRETCH, WIDE, 12.0)["bumps"])
        cut = self.meander(STRETCH, WIDE, 12.0, dict(VALUES, chamfer_mm=0.4))
        self.well_formed(cut, STRETCH, WIDE, dict(VALUES, chamfer_mm=0.4))
        self.assertTrue(any(abs(length - 0.4 * math.sqrt(2.0)) < 1e-6 for length in lengths_of(cut["points"])))
        places = [x for x, _height in legs_of(cut["points"])]                   # a leg gap under two cuts and a piece: the top
        self.assertEqual({round(b - a, 6) for a, b in zip(places, places[1:])}, {1.0})     # between the corners is a piece too
        long_pieces = self.meander(STRETCH, WIDE, 12.0, dict(VALUES, segment_min_mm=0.5))
        self.well_formed(long_pieces, STRETCH, WIDE, dict(VALUES, segment_min_mm=0.5))
        self.assertTrue(long_pieces["ok"])

    def test_a_leg_shorter_than_a_piece_may_be_is_not_laid(self):
        """Between two corner cuts (0.4 mm: the legs are just gone) and two cuts and the shortest piece (0.6 mm) no
        amplitude is laid - the length that one such bump would add (0.33 to 0.73 mm) is shared by two or three."""
        for add, bumps in ((0.3, 1), (0.5, 2), (0.7, 3), (0.74, 1)):
            with self.subTest(add=add):
                found = self.meander(STRETCH, WIDE, add)
                self.well_formed(found, STRETCH, WIDE)
                self.assertEqual((found["ok"], found["bumps"]), (True, bumps))
                self.assertTrue(found["amplitude_mm"] <= 0.4 + 1e-6 or found["amplitude_mm"] >= 0.6 - 1e-6)

    def test_the_values_come_from_the_registry_each_with_its_reason(self):
        board = boards.board_of(name="values")
        context = params.Context(board=board, rules={"nets": {}})
        found = shape.values_for(context, "F.Cu", 0.2)
        self.assertEqual({name: found[name] for name in VALUES}, VALUES)
        self.assertEqual(tuple(name for name in found if name not in ("said", "records")), shape.NUMBERS)
        self.assertEqual(found["leg_gap_mm"], params.resolve("tune.leg_gap", context, layer="F.Cu", width=0.2, pair=False).value)
        self.assertEqual(found["amplitude_max_mm"], params.resolve("tune.amplitude_max", context, layer="F.Cu").value)
        self.assertEqual(found["chamfer_mm"], params.resolve("tune.chamfer_widths", context).value * 0.2)
        keys = [record["key"] for record in found["records"]]
        self.assertEqual(keys, ["tune.leg_gap", "tune.amplitude_max", "tune.chamfer_widths", "tune.amplitude_min",
                                "tune.amplitude_step", "tune.amplitude_refine"])
        for record in found["records"]:
            self.assertTrue(record["reason"].strip() and record["origin"], record["key"])
        self.assertIn("couple", found["said"]["leg_gap_mm"])                       # the spacing is the coupling rule
        self.assertIn("acute", found["said"]["chamfer_mm"])                        # the corner cut: no acute angle
        self.assertEqual(sorted(found["said"]), sorted(name for name in found if name not in ("said", "records")))
        wider = shape.values_for(context, "F.Cu", 0.5)                             # three track widths beat three heights
        self.assertEqual((wider["leg_gap_mm"], wider["chamfer_mm"], wider["segment_min_mm"]), (1.5, 0.5, 0.5))
        made = self.meander(STRETCH, WIDE, 7.3, found)                             # ... and they are what `meander` takes
        self.well_formed(made, STRETCH, WIDE)
        self.assertEqual(made["points"], shape.meander(STRETCH, WIDE, 7.3, VALUES)["points"])

    # ------------------------------------------------------------------------------------------- (4) no room
    def test_where_not_all_fits_it_says_how_much_and_what_stops_it(self):
        found = self.meander(STRETCH, WIDE, 200.0)                                 # the stretch is too short for it
        self.well_formed(found, STRETCH, WIDE)
        self.assertFalse(found["ok"])
        self.assertAlmostEqual(found["added_mm"] + found["missing_mm"], 200.0, places=5)
        self.assertTrue(found["why"].startswith("88.5 of the 200 mm asked for fit - the stretch stops them"), found["why"])
        self.assertIsNone(found["room_request"])                                   # no room beside it would help
        narrow = box(9.0, 9.75, 31.0, 10.25)                                       # 0.25 mm beside the stretch
        found = self.meander(STRETCH, narrow, 5.0)
        self.well_formed(found, STRETCH, narrow)
        self.assertEqual((found["ok"], found["bumps"]), (False, 16))
        self.assertTrue(3.2 < found["added_mm"] < 3.32)                            # 16 bumps of a quarter of a millimetre
        self.assertIn("the room beside the stretch stops them", found["why"])
        self.assertIn("the lowest 0.2471 mm high where 3 mm may be laid", found["why"])     # how high the room lets a bump be
        self.assertEqual(found["room_request"]["needed_mm"], found["missing_mm"])
        pocket = box(9.0, 9.9, 31.0, 10.1).union(box(14.0, 9.9, 16.6, 13.5))
        found = self.meander(STRETCH, pocket, 12.0)
        self.well_formed(found, STRETCH, pocket)
        self.assertEqual((found["ok"], found["bumps"], found["amplitude_mm"]), (False, 2, 3.0))
        self.assertIn("part of the stretch has no room", found["why"])

    def test_the_room_it_asks_for_holds_the_length(self):
        """`room_request`: the rectangle the meander for the WHOLE length takes in free room - laid beside what room
        there is, the stretch holds the length; None where no room beside this stretch would."""
        narrow = box(9.0, 9.75, 31.0, 10.25)
        pocket = box(9.0, 9.9, 31.0, 10.1).union(box(14.0, 9.9, 16.6, 13.5))
        for room, add, rect in ((narrow, 5.0, [10.2, 10.0, 11.2, 12.734315]), (pocket, 12.0, [10.2, 10.0, 13.6, 12.234315]),
                                (box(9.0, 9.95, 31.0, 10.05), 3.0, [10.2, 10.0, 11.2, 11.734315])):
            with self.subTest(add=add):
                found = self.meander(STRETCH, room, add, side=1)
                self.assertFalse(found["ok"])
                self.assertEqual(found["room_request"], {"rect": rect, "needed_mm": found["missing_mm"]})
                wider = room.union(box(*rect))
                again = self.meander(STRETCH, wider, add, side=1)
                self.well_formed(again, STRETCH, wider)
                self.assertTrue(again["ok"], again["why"])
        down = self.meander(STRETCH, box(9.0, 9.95, 31.0, 10.05), 3.0, side=-1)    # ... on the side that was asked for
        self.assertEqual(down["room_request"]["rect"], [10.2, 8.265685, 11.2, 10.0])
        one_place = {"start": [10.0, 10.0], "end": [11.45, 10.0], "width_mm": 0.2}
        for stretch, add in ((STRETCH, 200.0), (one_place, 0.5), (STRETCH, 0.05)):   # too short for it; no bumps add just that
            self.assertIsNone(self.meander(stretch, WIDE, add)["room_request"], add)

    def test_a_room_that_holds_just_what_is_needed_is_used(self):
        """The steps find a place's room to within a share of a step (0.2471 mm of 0.25 mm): where the bumps found so
        are short, the room is asked for exactly what is missing."""
        narrow = box(9.0, 9.75, 31.0, 10.25)
        found = self.meander(STRETCH, narrow, 3.3)                                 # 16 bumps of 0.2471 mm add 3.27 mm
        self.well_formed(found, STRETCH, narrow)
        self.assertEqual((found["ok"], found["bumps"]), (True, 16))
        self.assertTrue(0.2471 < found["amplitude_mm"] <= 0.25)
        self.assertFalse(self.meander(STRETCH, narrow, 3.32)["ok"])                # 16 bumps of 0.25 mm add 3.31 mm

    def test_every_choice_of_bumps_is_reckoned(self):
        """A low first place does not spoil the length: the second place's bump alone adds it. And where no choice
        of bumps adds just that length, the most that stays under it is laid, with the reason."""
        stretch = {"start": [10.0, 10.0], "end": [12.65, 10.0], "width_mm": 0.2}   # room for two bumps
        room = box(9.0, 9.0, 13.0, 10.3).union(box(11.3, 9.0, 13.0, 14.0))         # 0.3 mm above the first, 4 mm above the second
        for add in (0.75, 0.95):                                                   # an even share would be a leg too short
            with self.subTest(add=add):
                found = self.meander(stretch, room, add, side=1)
                self.well_formed(found, stretch, room)
                self.assertEqual((found["ok"], found["bumps"]), (True, 1))
                self.assertGreaterEqual(found["points"][1][0], 11.4 - 1e-6)        # it stands at the second place
        found = self.meander(stretch, room, 0.45, side=1)                          # two bumps without legs, evenly
        self.well_formed(found, stretch, room)
        self.assertEqual((found["ok"], found["bumps"]), (True, 2))
        heights = sorted({round(abs(point[1] - 10.0), 6) for point in found["points"]} - {0.0})
        self.assertEqual(len(heights), 1, heights)
        found = self.meander(stretch, room, 0.6, side=1)                           # 0.24 + 0.33 at most, or 0.73 and more
        self.well_formed(found, stretch, room)
        self.assertEqual((found["ok"], found["bumps"]), (False, 2))
        self.assertIn("what is left to add (0.03106 mm) is less than the lowest bump adds (0.1657 mm) - a bump adds up to "
                      "0.3314 mm without legs or 0.7314 mm and more with them: a leg shorter than 0.2 mm is not laid", found["why"])
        wider = room.union(box(*found["room_request"]["rect"]))                    # with 0.36 mm above both it is two bumps
        self.assertTrue(self.meander(stretch, wider, 0.6, side=1)["ok"])

    def test_rooms_at_random(self):
        """200 rooms made of a thin strip along the stretch with boxes of any height beside it and, in some, a hole:
        what holds for every meander holds in each, and where the function asks for room, the room it asks for
        holds the length."""
        import random
        from shapely.ops import unary_union
        chooser = random.Random(6102)
        asked = held = whole = 0
        for case in range(200):
            length = chooser.choice([1.45, 2.65, 5.0, 8.0, 20.0])
            stretch = {"start": [10.0, 10.0], "end": [10.0 + length, 10.0], "width_mm": 0.2}
            parts, at = [box(9.0, 9.9, 11.0 + length, 10.1)], 10.0
            while at < 10.0 + length:
                wide = chooser.uniform(0.6, 3.0)
                high = chooser.choice([0.0, 0.0, chooser.uniform(0.1, 0.6), chooser.uniform(0.5, 3.5)])
                if high > 0.0:
                    parts.append(box(at, 10.0, at + wide, 10.0 + high))
                at += wide
            room = unary_union(parts)
            if chooser.random() < 0.3:
                hole = chooser.uniform(10.0, 10.0 + length)
                room = room.difference(box(hole, 10.3, hole + 0.3, 10.6))
            add = chooser.choice([chooser.uniform(0.17, 1.2), chooser.uniform(0.5, 6.0), chooser.uniform(3.0, 30.0)])
            with self.subTest(case=case):
                found = self.meander(stretch, room, add, side=1)
                self.well_formed(found, stretch, room)
                self.assertEqual(found["why"] is None, found["ok"])
                whole += found["ok"]
                if found["room_request"] is not None:
                    asked += 1
                    wider = room.union(box(*found["room_request"]["rect"]))
                    again = self.meander(stretch, wider, add, side=1)
                    self.well_formed(again, stretch, wider)
                    self.assertTrue(again["ok"], again["why"])
                    held += 1
        self.assertEqual(asked, held)
        self.assertTrue(whole > 50 and asked > 50, (whole, asked))                 # both kinds of room are among them

    def test_the_split_against_every_choice_tried_one_by_one(self):
        """`_reachable` and `_split` against the plain way: every place empty, without legs or with them."""
        import itertools
        import random
        chooser = random.Random(610)
        for _case in range(300):
            ranges = []
            for _place in range(chooser.randint(1, 6)):
                depth = chooser.choice([chooser.uniform(0.1657, 0.3314), chooser.uniform(0.7314, 5.53)])
                ranges.append([(0.1657, min(0.3314, depth))] + ([(0.7314, depth)] if depth >= 0.7314 else []))
            amount = chooser.uniform(0.05, 1.3 * sum(place[-1][1] for place in ranges))
            best = 0.0
            for choice in itertools.product(*[[None] + place for place in ranges]):
                taken = [span for span in choice if span is not None]
                if sum(span[0] for span in taken) <= amount:
                    best = max(best, min(sum(span[1] for span in taken), amount))
            reached = [[(0.0, 0.0)]]
            for place in ranges:
                reached.append(shape._reachable(reached[-1], place, amount))
            gains = shape._split(reached, ranges)
            self.assertAlmostEqual(sum(gains.values()), best, places=7, msg=(ranges, amount))
            for index, gain in gains.items():
                self.assertTrue(any(low - 1e-7 <= gain <= high + 1e-7 for low, high in ranges[index]), (ranges, amount, gains))

    def test_where_nothing_fits_the_stretch_comes_back_with_the_reason(self):
        cases = (
            (STRETCH, box(9.0, 9.95, 31.0, 10.05), 3.0, "no bump lies in the room beside the stretch: on neither side"),
            ({"start": [10.0, 10.0], "end": [10.9, 10.0], "width_mm": 0.2}, WIDE, 1.0, "the stretch is 0.9 mm long: one bump with"),
            (STRETCH, box(9.0, 20.0, 31.0, 24.0), 5.0, "the stretch itself does not lie in the room"),
            (STRETCH, WIDE, 0.05, "0.05 mm is less than the lowest bump adds (0.1657 mm"),
            (STRETCH, [], 5.0, "the room is empty"),
            (STRETCH, WIDE, 5.0, "no amplitude is laid with these values"),
        )
        for stretch, room, add, why in cases:
            with self.subTest(why=why):
                values = dict(VALUES, amplitude_max_mm=0.1) if why.startswith("no amplitude") else VALUES
                found = self.meander(stretch, room, add, values)
                self.assertEqual((found["ok"], found["added_mm"], found["bumps"], found["missing_mm"]), (False, 0.0, 0, add))
                self.assertEqual(found["points"], [list(map(float, stretch["start"])), list(map(float, stretch["end"]))])
                self.assertTrue(found["why"].startswith(why), found["why"])
        one_place = {"start": [10.0, 10.0], "end": [11.45, 10.0], "width_mm": 0.2}     # room for ONE bump: 0.5 mm is no bump's length
        found = self.meander(one_place, WIDE, 0.5)
        self.well_formed(found, one_place, WIDE)
        self.assertEqual((found["ok"], found["bumps"]), (False, 1))
        self.assertAlmostEqual(found["added_mm"], shape.added(0.4, 0.2), places=5)   # the most that stays under it
        self.assertIn("what is left to add (0.1686 mm) is no length the 1 bump(s) that have a place here can add", found["why"])

    def test_what_is_asked_wrongly_is_refused(self):
        for more in ({"style": "wavy"}, {"side": 2}):
            with self.assertRaises(ValueError):
                shape.meander(STRETCH, WIDE, 1.0, VALUES, **more)
        with self.assertRaises(ValueError):
            shape.meander(STRETCH, WIDE, 0.0, VALUES)
        with self.assertRaises(ValueError):
            shape.meander(STRETCH, WIDE, 1.0, VALUES, style="together")           # a pair names its gap
        for name in shape.NUMBERS:                                                # the module holds no number of its own
            with self.assertRaises(ValueError) as refused:
                shape.meander(STRETCH, WIDE, 1.0, {key: value for key, value in VALUES.items() if key != name})
            self.assertIn(f'values names no "{name}"', str(refused.exception))
        with self.assertRaises(ValueError):
            shape.meander(STRETCH, WIDE, 1.0, dict(VALUES, amplitude_step=1.0))
        with self.assertRaises(ValueError):
            shape.meander(STRETCH, WIDE, 1.0, dict(VALUES, amplitude_min_mm=0.0), style="pair")   # its rise has no other floor

    # ------------------------------------------------------------------------------------------- pure, and its budget
    def test_the_same_input_gives_the_same_output_and_nothing_is_touched(self):
        stretch, values = copy.deepcopy(STRETCH), copy.deepcopy(VALUES)
        first = shape.meander(stretch, WIDE, 7.3, values)
        self.assertEqual((stretch, values), (STRETCH, VALUES))
        self.assertEqual(first, shape.meander(stretch, WIDE, 7.3, values))
        self.assertFalse(hasattr(shape, "time"), "the geometry has no clock")

    def test_the_budget_is_counted_in_questions_to_the_room(self):
        # one bump: the stretch, the feet at its place, the largest amplitude there, the amplitude that is laid
        self.assertEqual(shape.meander(STRETCH, WIDE, 1.0, VALUES)["room_tests"], 4)
        self.assertEqual(shape.meander(STRETCH, WIDE, 40.0, VALUES)["room_tests"], 1 + 8 * 3)   # eight bumps: eight places
        places = 2 * (round((20.0 - 2 * 0.2 - BASE) / 0.2) + 1)                                 # every 0.2 mm, on both sides
        nothing = shape.meander(STRETCH, box(9.0, 9.95, 31.0, 10.05), 3.0, VALUES)
        self.assertEqual(nothing["room_tests"], 1 + places)                                    # one question passes a place
        steps = 1 + math.ceil(math.log(0.2 / 3.0) / math.log(0.7)) + 3                          # the amplitudes a place is asked
        strip = box(9.0, 9.85, 31.0, 10.15)                                                    # the feet lie in it, no bump does
        self.assertLessEqual(shape.meander(STRETCH, strip, 3.0, VALUES)["room_tests"], 1 + places * (1 + steps))


class APair(unittest.TestCase):
    PAIR = {"start": [10.0, 10.0], "end": [30.0, 10.0], "width_mm": 0.2, "gap_mm": 0.2}       # the CENTRE LINE of the pair
    DISTANCE = 0.4                                                                            # its lines, centre to centre

    def test_both_lines_are_bent_together_and_the_gap_is_kept(self):
        values = dict(VALUES, leg_gap_mm=1.0)                  # a pair's line: five dielectric heights between two legs
        for add in (0.3, 1.0, 4.0, 15.0):
            with self.subTest(add=add):
                found = shape.meander(self.PAIR, WIDE, add, values, style="together")
                self.assertTrue(found["ok"], found["why"])
                centre, (one, other) = found["points"], found["lines"]
                self.assertTrue(in_room(centre, WIDE))
                self.assertEqual((one[0], one[-1]), ([10.0, 10.2], [30.0, 10.2]))             # the line on the +1 side
                self.assertEqual((other[0], other[-1]), ([10.0, 9.8], [30.0, 9.8]))
                self.assertEqual(len(one), len(centre))
                first, second = LineString(one), LineString(other)
                self.assertGreaterEqual(first.distance(second), self.DISTANCE - 2e-6)          # never nearer than the pair's gap
                widest = max(second.distance(LineString([a, b]).interpolate(share, normalized=True))
                             for a, b in zip(one, one[1:]) for share in (0.0, 0.25, 0.5, 0.75, 1.0))
                self.assertLessEqual(widest, self.DISTANCE / math.cos(math.radians(22.5)) + 2e-6)   # ... a mitred corner at most
                for line in (one, other):
                    self.assertAlmostEqual(tune.length_of_points(line) - 20.0, found["added_mm"], places=4)   # both as long
                    self.assertGreaterEqual(min(lengths_of(line)), 0.2 - 1e-5)                 # the inner line keeps every piece
                    for turn in turns_of(line):
                        self.assertAlmostEqual(abs(turn), 45.0, places=2)
                legs = sorted(x for x, _height in legs_of(one) + legs_of(other))               # the legs of BOTH lines:
                apart = [b - a for a, b in zip(legs, legs[1:]) if b - a > self.DISTANCE + 1e-6]   # a line's leg and its
                self.assertTrue(all(gap >= 1.0 - 1e-6 for gap in apart), apart)                # partner's, then the leg gap
                self.assertEqual(bool(legs), found["amplitude_mm"] > 0.8)

    def test_a_pair_without_room_comes_back_with_the_reason(self):
        found = shape.meander(self.PAIR, box(9.0, 9.9, 31.0, 10.1), 4.0, dict(VALUES, leg_gap_mm=1.0), style="together")
        self.assertEqual((found["ok"], found["added_mm"], found["bumps"]), (False, 0.0, 0))
        self.assertTrue(found["why"].startswith("no bump lies in the room beside the stretch"), found["why"])
        self.assertEqual(found["lines"], [[[10.0, 10.2], [30.0, 10.2]], [[10.0, 9.8], [30.0, 9.8]]])     # the pair as it was
        self.assertEqual(found["room_request"]["needed_mm"], 4.0)

    def test_one_line_of_a_pair_gets_low_bumps_without_legs(self):
        board = boards.board_of(name="pair_values")
        context = params.Context(board=board, rules={"nets": {}})
        values = shape.values_for(context, "F.Cu", 0.2, pair={"gap_mm": 0.2})
        self.assertEqual((values["amplitude_max_mm"], values["segment_min_mm"]), (0.19, 0.6))   # under one gap; three widths
        self.assertEqual(values["amplitude_min_mm"], 0.141422)                                  # a rise as long as the track is wide
        self.assertIn("no piece is shorter than the track is wide", values["said"]["amplitude_min_mm"])
        self.assertEqual([record["key"] for record in values["records"]],
                         ["tune.pair_bump_widths", "tune.pair_bump_gaps", "tune.amplitude_step", "tune.amplitude_refine"])
        self.assertIn("tune.pair_bump_gaps", values["said"]["amplitude_max_mm"])
        self.assertIn("tune.pair_bump_widths", values["said"]["segment_min_mm"])
        stretch = {"start": [10.0, 10.0], "end": [30.0, 10.0], "width_mm": 0.2}
        for add in (0.12, 0.3, 1.0):
            with self.subTest(add=add):
                found = shape.meander(stretch, WIDE, add, values, side=-1, style="pair")       # away from the other line
                self.assertTrue(found["ok"], found["why"])
                self.assertEqual((found["side"], legs_of(found["points"])), (-1, []))
                self.assertLessEqual(found["amplitude_mm"], 0.19 + 1e-9)
                self.assertTrue(all(point[1] <= 10.0 for point in found["points"]))
                flat = [length for a, b, length in zip(found["points"], found["points"][1:], lengths_of(found["points"]))
                        if abs(a[1] - b[1]) < 1e-9]
                self.assertGreaterEqual(min(flat), 0.6 - 1e-6)                                 # every top, every run between
                self.assertGreaterEqual(min(lengths_of(found["points"])), 0.2 - 1e-6)          # ... and no rise under a width
                for turn in turns_of(found["points"]):
                    self.assertAlmostEqual(abs(turn), 45.0, places=2)
        too_much = shape.meander(stretch, WIDE, 4.0, values, side=-1, style="pair")
        self.assertEqual((too_much["ok"], too_much["amplitude_mm"], too_much["room_request"]), (False, 0.19, None))
        self.assertIn("the stretch stops them", too_much["why"])
        too_little = shape.meander(stretch, WIDE, 0.1, values, side=-1, style="pair")
        self.assertTrue(too_little["why"].startswith("0.1 mm is less than the lowest bump adds (0.1172 mm"), too_little["why"])
        together = shape.values_for(context, "F.Cu", 0.2, pair={"gap_mm": 0.2, "together": True})
        self.assertEqual((together["leg_gap_mm"], together["chamfer_mm"], together["segment_min_mm"]), (1.0, 0.2, 0.2))


@unittest.skipIf(QUICK, "PCBX_QUICK=1: KiCad is not asked")
class AgainstKicad(unittest.TestCase):
    """(6) A meander laid into a board: KiCad's DRC finds nothing it did not find before, and KiCad counts the
    length the function said."""
    PADS = [("SIG", 12.0, 20.0, 0), ("SIG", 32.0, 20.0, 0), ("OTHER", 12.0, 22.0, 0), ("OTHER", 32.0, 22.0, 0)]
    OTHER = ("OTHER", "F.Cu", 12.0, 22.0, 32.0, 22.0)          # another net's track 2 mm beside the stretch, on its +1 side
    CLEARANCE = 0.2                                            # KiCad's own for a board without a project file

    def judged(self, tracks, name):
        from pcbx import kicad
        path = boards.bare_file(pads=self.PADS, tracks=tracks, name=name)
        report = kicad.drc(path, parity=False)
        return path, kicad.drc_summary(report)

    def test_a_meander_laid_into_a_board_passes_kicads_drc_with_nothing_new(self):
        stretch = {"start": [12.0, 20.0], "end": [32.0, 20.0], "width_mm": 0.2}
        other = LineString([(12.0, 22.0), (32.0, 22.0)]).buffer(0.1).union(box(11.7, 21.7, 12.3, 22.3)).union(box(31.7, 21.7, 32.3, 22.3))
        room = box(11.0, 16.0, 33.0, 24.0).difference(other.buffer(self.CLEARANCE + 0.1 + 0.01))    # for the CENTRE line
        found = shape.meander(stretch, room, 6.0, VALUES, side=1)                  # towards the other net: the room decides
        self.assertTrue(found["ok"], found["why"])
        self.assertGreater(found["bumps"], 1)
        self.assertLess(max(point[1] for point in found["points"]), 21.6)
        _path, before = self.judged([("SIG", "F.Cu", 12.0, 20.0, 32.0, 20.0), self.OTHER], "before")
        laid = [("SIG", "F.Cu", a[0], a[1], b[0], b[1]) for a, b in zip(found["points"], found["points"][1:])]
        path, after = self.judged(laid + [self.OTHER], "after")
        self.assertEqual((after["errors"], after["errors_by_type"], after["unconnected"]),
                         (before["errors"], before["errors_by_type"], before["unconnected"]))
        self.assertEqual(after["unconnected"], 0)
        said = judge.kicad_lengths(Project.open(path), ["SIG"], boards.TMP / "shape_kicad")
        self.assertAlmostEqual(said["SIG"], 20.0 + found["added_mm"], delta=0.01)
        self.assertAlmostEqual(tune.length(Board.load(path), "SIG")["total_mm"], said["SIG"], delta=0.001)
        nearer = [("SIG", "F.Cu", 12.0, 20.0, 20.0, 20.0), ("SIG", "F.Cu", 20.0, 20.0, 20.0, 21.75), ("SIG", "F.Cu", 20.0, 21.75, 22.0, 21.75),
                  ("SIG", "F.Cu", 22.0, 21.75, 22.0, 20.0), ("SIG", "F.Cu", 22.0, 20.0, 32.0, 20.0)]
        _path, too_near = self.judged(nearer + [self.OTHER], "too_near")           # the measure can fail: a bump INTO the clearance
        self.assertGreater(too_near["errors"], before["errors"])


if __name__ == "__main__":
    unittest.main()
