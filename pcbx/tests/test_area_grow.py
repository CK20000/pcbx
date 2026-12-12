"""
GROWING an area that is not proven (pcbx.area.grow) - task A-103, F1-3: the geometry alone, no board and no KiCad.

  * a cut that the area's own edge narrows moves THAT side out by what the cut lacks, rounded up to the router's
    cell and one cell more - whichever way round the polygon is drawn, on a box and on an L;
  * a net without an exit moves every side; a cut between parts moves every side only when nothing else is asked;
  * a conductor wider than the area's longest side asks for nothing - on either rung -, and is named;
  * the area grows over free ground only: not over the board's outline, not onto another area, never in two
    pieces, its holes stay holes, and the area as it was given is never cut;
  * the grown area is the same area on new ground: every field kept, the same polygon from the same input.
"""
import unittest

from shapely.geometry import Polygon, box

from pcbx.area import Area
from pcbx.area import grow

CELL = 0.05                                             # the router's cell on all but very large boards (B.6)
BOX = [(100, 100), (120, 100), (120, 110), (100, 110)]
BOARD = box(90, 90, 130, 120)


def at_the_edge(net, at, needed=0.6, room=0.3, other="part:C7"):
    """A failing connection whose cut is narrowed by the area's own edge."""
    return {"net": net, "reason": "blocked", "hemmed_by": [other, "area"],
            "cut": {"between": [other, "area"], "needed_mm": needed, "room_mm": room, "layer": "F.Cu", "at": list(at)}}


def between_parts(net, at, needed=0.5, room=0.1):
    return {"net": net, "reason": "blocked", "hemmed_by": ["part:R1", "part:C2"],
            "cut": {"between": ["part:R1", "part:C2"], "needed_mm": needed, "room_mm": room, "layer": "F.Cu", "at": list(at)}}


def without_exit(net, needed=0.4):
    return {"net": net, "reason": "no_exit", "hemmed_by": ["area"],
            "cut": {"between": ["area"], "needed_mm": needed, "room_mm": None, "layer": "F.Cu", "at": None}}


def corners(shape):
    return sorted((round(x, 6), round(y, 6)) for x, y in list(shape.exterior.coords)[:-1])


class TestWhatTheFailingListAsks(unittest.TestCase):
    def test_a_cut_at_the_edge_moves_that_side_out_by_what_it_lacks(self):
        asked = grow.wanted([at_the_edge("/SENSE", (119.8, 104.0))], Polygon(BOX), CELL)
        self.assertEqual(asked["around_mm"], 0.0)
        self.assertEqual(len(asked["sides"]), 1)
        side = asked["sides"][0]
        self.assertEqual(side["side"], [[120.0, 100.0], [120.0, 110.0]])
        # 0.6 needed - 0.3 there = 0.3 lacking: six cells, and one more
        self.assertEqual((side["by_mm"], side["for"], side["near"]), (0.35, ["/SENSE"], [119.8, 104.0]))
        self.assertIn("1 side", asked["why"])

    def test_a_lack_is_rounded_up_to_whole_cells_and_one_more(self):
        for lack, expected in ((0.3, 0.35), (0.31, 0.4), (0.049, 0.1), (0.0, 0.05)):
            asked = grow.wanted([at_the_edge("/A", (119.8, 104.0), needed=0.5 + lack, room=0.5)], Polygon(BOX), CELL)
            self.assertEqual(asked["sides"][0]["by_mm"], expected, lack)

    def test_two_cuts_on_one_side_the_larger_lack_counts(self):
        asked = grow.wanted([at_the_edge("/A", (119.9, 102.0), needed=0.6, room=0.4),
                             at_the_edge("/B", (119.9, 108.0), needed=0.9, room=0.2)], Polygon(BOX), CELL)
        self.assertEqual(len(asked["sides"]), 1)
        self.assertEqual((asked["sides"][0]["by_mm"], asked["sides"][0]["for"], asked["sides"][0]["near"]),
                         (0.75, ["/A", "/B"], [119.9, 108.0]))

    def test_cuts_on_two_sides_move_two_sides(self):
        asked = grow.wanted([at_the_edge("/A", (119.9, 102.0)), at_the_edge("/B", (105.0, 100.1), needed=0.5, room=0.3)],
                            Polygon(BOX), CELL)
        self.assertEqual([side["side"] for side in asked["sides"]],
                         [[[100.0, 100.0], [120.0, 100.0]], [[120.0, 100.0], [120.0, 110.0]]])
        self.assertEqual([side["by_mm"] for side in asked["sides"]], [0.25, 0.35])

    def test_a_net_without_an_exit_moves_every_side_by_half_of_what_an_exit_takes(self):
        asked = grow.wanted([without_exit("/A", needed=0.4), without_exit("/B", needed=0.6)], Polygon(BOX), CELL)
        self.assertEqual((asked["sides"], asked["around_mm"]), ([], 0.35))          # half of 0.6, and one cell
        self.assertIn("2 nets found no exit", asked["why"])

    def test_a_cut_between_parts_moves_every_side_only_when_nothing_else_is_asked(self):
        alone = grow.wanted([between_parts("/B", (110, 105))], Polygon(BOX), CELL)
        self.assertEqual((alone["sides"], alone["around_mm"]), ([], 0.45))
        self.assertIn("a way round", alone["why"])
        beside = grow.wanted([between_parts("/B", (110, 105)), at_the_edge("/A", (119.8, 104.0))], Polygon(BOX), CELL)
        self.assertEqual((len(beside["sides"]), beside["around_mm"]), (1, 0.0))

    def test_a_cut_with_one_side_named_is_the_edges_where_the_throat_lies_at_the_edge(self):
        # the router names what stands on one side; the other side of the throat is the area's edge itself
        def one_name(at, names=("part:C7",)):
            return {"net": "/SENSE", "reason": "blocked", "hemmed_by": list(names),
                    "cut": {"between": list(names), "needed_mm": 0.6, "room_mm": 0.48, "layer": "F.Cu", "at": list(at)}}
        near = grow.wanted([one_name((119.7, 104.0))], Polygon(BOX), CELL)
        self.assertEqual([(side["side"], side["by_mm"]) for side in near["sides"]], [([[120.0, 100.0], [120.0, 110.0]], 0.2)])
        far = grow.wanted([one_name((110.0, 105.0))], Polygon(BOX), CELL)                # 5 mm from every side
        self.assertEqual((far["sides"], far["around_mm"]), ([], 0.2))
        both = grow.wanted([one_name((119.7, 104.0), ("part:C7", "part:C6"))], Polygon(BOX), CELL)   # two parts hem it
        self.assertEqual((both["sides"], both["around_mm"]), ([], 0.2))

    def test_the_second_rung_moves_every_side_by_the_largest_lack(self):
        failing = [at_the_edge("/A", (119.8, 104.0), needed=0.6, room=0.3), between_parts("/B", (110, 105), needed=0.5, room=0.1),
                   without_exit("/C", needed=0.4)]
        first = grow.wanted(failing, Polygon(BOX), CELL)
        self.assertEqual((len(first["sides"]), first["around_mm"]), (1, 0.25))       # the side of /A, and more edge for /C
        second = grow.wanted(failing, Polygon(BOX), CELL, every_side=True)
        self.assertEqual((second["sides"], second["around_mm"]), ([], 0.45))         # the largest lack: /B's 0.4, and one cell
        self.assertIn("every side", second["why"])
        self.assertEqual(grow.wanted([], Polygon(BOX), CELL, every_side=True)["around_mm"], 0.0)

    def test_a_side_shorter_than_the_path_is_wide_is_no_side_to_move(self):
        chamfered = Polygon([(100, 100), (119.8, 100), (120, 100.2), (120, 110), (100, 110)])
        asked = grow.wanted([at_the_edge("/A", (119.9, 100.1), needed=0.6, room=0.3)], chamfered, CELL)
        self.assertEqual((asked["sides"], asked["around_mm"]), ([], 0.35))

    def test_an_empty_list_asks_nothing(self):
        asked = grow.wanted([], Polygon(BOX), CELL)
        self.assertEqual((asked["sides"], asked["around_mm"], asked["why"], asked["not_asked"]), ([], 0.0, "", []))
        self.assertEqual(grow.grown(Polygon(BOX), asked, within=BOARD), (None, 0.0))

    def test_a_conductor_wider_than_the_longest_side_asks_for_nothing(self):
        # esc_rev1, 2026-12-07: a net of 24.7 A is 83.73 mm wide in rules.json; its exit "needed" 83.88 mm of an edge
        # whose longest side has 20 - and every side was moved out by 42 mm
        for every_side in (False, True):
            alone = grow.wanted([without_exit("/PHASE", needed=83.88)], Polygon(BOX), CELL, every_side=every_side)
            self.assertEqual((alone["sides"], alone["around_mm"], alone["not_asked"]), ([], 0.0, ["/PHASE"]), every_side)
            self.assertIn("/PHASE", alone["why"])
            self.assertIn("20.00 mm", alone["why"])                # the longest side of the box, said
            self.assertEqual(grow.grown(Polygon(BOX), alone, within=BOARD), (None, 0.0))
        # a cut of such a conductor inside the area is no lack of a track either
        fat = dict(between_parts("/PHASE", (110, 105), needed=83.88, room=0.4))
        self.assertEqual(grow.wanted([fat], Polygon(BOX), CELL)["around_mm"], 0.0)
        self.assertEqual(grow.wanted([fat], Polygon(BOX), CELL, every_side=True)["around_mm"], 0.0)
        # beside it, what a growth does answer is asked as if it were alone
        mixed = grow.wanted([without_exit("/PHASE", needed=83.88), without_exit("/B", needed=0.6), fat], Polygon(BOX), CELL)
        self.assertEqual((mixed["sides"], mixed["around_mm"], mixed["not_asked"]), ([], 0.35, ["/PHASE"]))
        self.assertIn("1 net found no exit", mixed["why"])
        # a need as long as the longest side is still a track's: 20 mm on a side of 20
        edge_long = grow.wanted([without_exit("/WIDE", needed=20.0)], Polygon(BOX), CELL)
        self.assertEqual((edge_long["around_mm"], edge_long["not_asked"]), (10.05, []))

    def test_a_failing_connection_that_names_no_width_asks_for_nothing(self):
        # the router's row for copper the judge's reading took back, for a pair it does not build: no cut, no width
        def unnamed(net):
            return {"net": net, "reason": "ends_free_no_path", "hemmed_by": ["area"],
                    "cut": {"between": ["area"], "needed_mm": None, "room_mm": None, "layer": None, "at": None}}
        for every_side in (False, True):
            alone = grow.wanted([unnamed("GND"), unnamed("GND")], Polygon(BOX), CELL, every_side=every_side)
            self.assertEqual((alone["sides"], alone["around_mm"], alone["not_asked"]), ([], 0.0, []), every_side)
            self.assertIn("2 failing connections name no width", alone["why"])
        one = grow.wanted([unnamed("GND")], Polygon(BOX), CELL)
        self.assertIn("1 failing connection names no width", one["why"])
        # beside a row that does name its lack, that one is asked as if it were alone - on both rungs
        mixed = grow.wanted([unnamed("GND"), at_the_edge("/SENSE", (119.8, 104.0))], Polygon(BOX), CELL)
        self.assertEqual(([side["by_mm"] for side in mixed["sides"]], mixed["around_mm"]), ([0.35], 0.0))
        second = grow.wanted([unnamed("GND"), at_the_edge("/SENSE", (119.8, 104.0))], Polygon(BOX), CELL, every_side=True)
        self.assertEqual((second["sides"], second["around_mm"]), ([], 0.35))


class TestTheGroundItGrowsOver(unittest.TestCase):
    def grown(self, failing, shape=None, **options):
        shape = Polygon(BOX) if shape is None else shape
        return grow.grown(shape, grow.wanted(failing, shape, CELL), **options)

    def test_the_side_moves_out_and_the_others_stay(self):
        bigger, added = self.grown([at_the_edge("/SENSE", (119.8, 104.0))], within=BOARD)
        self.assertEqual(corners(bigger), [(100.0, 100.0), (100.0, 110.0), (120.35, 100.0), (120.35, 110.0)])
        self.assertEqual(added, 3.5)

    def test_the_same_for_a_polygon_drawn_the_other_way_round(self):
        one, _added = self.grown([at_the_edge("/SENSE", (119.8, 104.0))], within=BOARD)
        other, added = self.grown([at_the_edge("/SENSE", (119.8, 104.0))], shape=Polygon(list(reversed(BOX))), within=BOARD)
        self.assertTrue(other.equals(one))
        self.assertEqual(added, 3.5)
        self.assertNotEqual(other.exterior.is_ccw, one.exterior.is_ccw)             # each keeps its own way round

    def test_every_side_moves_out_and_corners_stay_corners(self):
        bigger, added = self.grown([without_exit("/A", needed=0.4)], within=BOARD)
        self.assertEqual(corners(bigger), [(99.75, 99.75), (99.75, 110.25), (120.25, 99.75), (120.25, 110.25)])
        self.assertEqual(added, 15.25)

    def test_it_does_not_grow_over_the_boards_outline(self):
        board = box(90, 90, 120, 120)                                               # the board ends at the east side
        self.assertEqual(self.grown([at_the_edge("/SENSE", (119.8, 104.0))], within=board), (None, 0.0))
        bigger, _added = self.grown([between_parts("/B", (110, 105))], within=board)
        self.assertEqual(corners(bigger), [(99.55, 99.55), (99.55, 110.45), (120.0, 99.55), (120.0, 110.45)])

    def test_it_does_not_grow_onto_another_area(self):
        neighbour = box(120, 95, 125, 115)                                          # along the whole east side
        self.assertEqual(self.grown([at_the_edge("/SENSE", (119.8, 104.0))], within=BOARD, keep_off=[neighbour]), (None, 0.0))
        half = box(120, 105, 125, 115)                                              # along its upper half
        bigger, added = self.grown([at_the_edge("/SENSE", (119.8, 104.0))], within=BOARD, keep_off=[half])
        self.assertEqual(corners(bigger), [(100.0, 100.0), (100.0, 110.0), (120.0, 105.0), (120.0, 110.0),
                                           (120.35, 100.0), (120.35, 105.0)])
        self.assertEqual(added, 1.75)

    def test_the_area_as_it_was_given_is_never_cut(self):
        board = box(90, 90, 115, 120)                                               # the area itself hangs over the outline
        bigger, _added = self.grown([between_parts("/B", (110, 105))], within=board)
        self.assertTrue(bigger.covers(Polygon(BOX)))
        overlapping = box(118, 95, 125, 115)                                        # a neighbour drawn over it (a fault elsewhere)
        bigger, _added = self.grown([between_parts("/B", (110, 105))], within=BOARD, keep_off=[overlapping])
        self.assertTrue(bigger.covers(Polygon(BOX)))

    def test_ground_that_does_not_touch_the_area_is_not_the_areas(self):
        wall = box(120.0, 90, 120.2, 120)                                           # a thin neighbour along the east side
        bigger, _added = self.grown([between_parts("/B", (110, 105), needed=0.9, room=0.1)], within=BOARD, keep_off=[wall])
        self.assertEqual(bigger.geom_type, "Polygon")
        self.assertEqual(corners(bigger), [(99.15, 99.15), (99.15, 110.85), (120.0, 99.15), (120.0, 110.85)])

    def test_its_holes_stay_holes(self):
        holed = Polygon(BOX, [[(108, 103), (112, 103), (112, 107), (108, 107)]])
        bigger, added = self.grown([without_exit("/A", needed=0.4)], shape=holed, within=BOARD)
        self.assertEqual(len(bigger.interiors), 1)
        self.assertEqual(sorted(bigger.interiors[0].coords)[0], (108.0, 103.0))
        self.assertEqual(added, 15.25)

    def test_an_l_grows_on_the_side_of_the_cut(self):
        ell = Polygon([(100, 100), (120, 100), (120, 105), (110, 105), (110, 110), (100, 110)])
        bigger, added = self.grown([at_the_edge("/A", (115.0, 104.9))], shape=ell, within=BOARD)
        self.assertEqual(corners(bigger), [(100.0, 100.0), (100.0, 110.0), (110.0, 105.35), (110.0, 110.0),
                                           (120.0, 100.0), (120.0, 105.35)])
        self.assertEqual(added, 3.5)

    def test_the_same_input_gives_the_same_polygon(self):
        failing = [at_the_edge("/A", (119.9, 102.0)), without_exit("/B")]
        first, _added = self.grown(failing, within=BOARD)
        second, _added = self.grown(failing, within=BOARD)
        self.assertEqual(list(first.exterior.coords), list(second.exterior.coords))

    def test_the_grown_ground_is_a_polygon_an_area_can_have_or_there_is_none(self):
        # the CHECKER's measure on the H743's memory block (2026-12-07): the proof ended on 'the polygon crosses itself
        # or a hole leaves it' - a polygon of its own making, left by cutting other parts' ground out of the grown one
        shape = box(0, 0, 10, 10)
        pierced = Polygon(box(-1, -1, 11, 11).exterior, [[(10.5, 4), (11.2, 5), (10.5, 6)]])      # a hole that leaves it
        self.assertFalse(pierced.is_valid)
        mended = grow._as_an_area_holds_it(pierced, shape, 1.0)
        self.assertIsNotNone(mended)
        self.assertTrue(mended.is_valid)
        self.assertTrue(mended.covers(shape))                                    # the area as it was is never cut
        as_an_area = Area("a", list(mended.exterior.coords)[:-1], ["F.Cu"], holes=[list(hole.coords)[:-1] for hole in mended.interiors])
        self.assertEqual(as_an_area.problems(), [])
        # a ring that crosses itself and no piece of which covers the area: there is no ground to grow on
        self.assertIsNone(grow._as_an_area_holds_it(Polygon([(0, 0), (10, 10), (10, 0), (0, 10)]), shape, 1.0))
        # a piece that would cut the area as it was: none either
        self.assertIsNone(grow._as_an_area_holds_it(box(2, 2, 11, 11), shape, 1.0))
        # a sound polygon goes through as it is
        sound = box(-1, -1, 11, 11)
        self.assertTrue(grow._as_an_area_holds_it(sound, shape, 1.0).equals(sound))

    def test_the_grown_polygon_of_the_h743s_memory_block(self):
        # THE CASE ITSELF (fixtures/a/grown_h743_memory.wkt: what `grown` made of the block's box 131.815,109.155 /
        # 148.598,121.65 moved out by 1.05 mm on every side, the ground of 211 other parts cut out of it): sound as
        # shapely holds it, but a hole touches the grown edge at 138.35, 122.7 - and written with the six decimals of
        # an area file the ring crosses itself there
        from pathlib import Path

        from shapely import wkt
        made = wkt.loads((Path(__file__).parent / "fixtures" / "a" / "grown_h743_memory.wkt").read_text(encoding="utf-8"))
        given = box(131.815, 109.155, 148.598, 121.65)
        self.assertTrue(made.is_valid)
        written = Polygon(grow._ring_of(made.exterior), [grow._ring_of(hole) for hole in made.interiors])
        self.assertFalse(written.is_valid)
        sound = grow._as_an_area_holds_it(made, given, 1.0)
        self.assertIsNotNone(sound)
        as_an_area = Area("h743_memory", grow._ring_of(sound.exterior), ["F.Cu"], holes=[grow._ring_of(hole) for hole in sound.interiors])
        self.assertEqual(as_an_area.problems(), [])
        self.assertTrue(as_an_area.shape().buffer(1e-6).covers(given))           # the area as it was is never cut
        self.assertAlmostEqual(sound.area, made.area, delta=0.01)               # and the ground is the same ground


class TestTheSameAreaOnNewGround(unittest.TestCase):
    def test_every_field_is_kept_and_the_polygon_is_the_grown_one(self):
        one = Area("buck", BOX, ["F.Cu", "B.Cu"], ["C6", "U2"], name="the converter", selection={"refs": ["C6", "U2"]})
        bigger, _added = grow.grown(one.shape(), grow.wanted([at_the_edge("/SENSE", (119.8, 104.0))], one.shape(), CELL),
                                    within=BOARD)
        grown = grow.area_on(one, bigger)
        self.assertEqual(grown.polygon, [(100.0, 100.0), (120.35, 100.0), (120.35, 110.0), (100.0, 110.0)])
        expected = dict(one.to_dict(), polygon=[[100.0, 100.0], [120.35, 100.0], [120.35, 110.0], [100.0, 110.0]])
        self.assertEqual(grown.to_dict(), expected)
        self.assertEqual(one.polygon, [(100.0, 100.0), (120.0, 100.0), (120.0, 110.0), (100.0, 110.0)])   # the given one is not touched

    def test_the_ring_starts_at_its_first_corner_whatever_shapely_starts_with(self):
        turned = Polygon([(120, 110), (100, 110), (100, 100), (120, 100)])
        one = Area("a", BOX, ["F.Cu"])
        self.assertEqual(grow.area_on(one, turned).polygon[0], (100.0, 100.0))


if __name__ == "__main__":
    unittest.main()
