"""
B-203 (F2-3) - what the fill of a region carries: one piece, and every neck against the current THROUGH it
(pcbx.power.necks; swarm/DECISIONS.md D-025).

  * a neck is judged against the current that flows through it - the sum of the ends behind it: an end of 0.2 A may
    hang on a neck that an end of 1.8 A may not; the trunk at the source carries the rail's whole current;
  * a neck has to be WIDER than the width its current asks: shrunk by half that width something of it must be
    left (the judge's ruler) - the reason for the margin of the planner;
  * a source that hangs on nothing chokes every end; a failure names its ends, their current, the width they need,
    the width at which they are cut off and the place;
  * the narrowest neck between the source and all ends is measured to 0.01 mm and reported beside it;
  * the figures a rail is measured with: the source is the terminal with the largest current, a copper group's
    current counts once, the table has a row for every current that occurs and for the rail's whole;
  * on a board with KiCad's fill saved in it: one island and its necks; two islands are said, not measured.

No KiCad is needed: the fills are written into the board file as KiCad saves them.
"""
import shutil
import unittest
import uuid
from pathlib import Path

from shapely.geometry import box
from shapely.ops import unary_union

from pcbx import sexpr
from pcbx.board import Board
from pcbx.power import necks

ROOT = Path(__file__).resolve().parents[2]
TMP = ROOT / "tmp" / "builder" / f"test_necks_{uuid.uuid4().hex[:8]}"

HEAD = """(kicad_pcb
	(version 20241229)
	(generator "pcbnew")
	(generator_version "9.0")
	(general (thickness 1.6) (legacy_teardrops no))
	(paper "A4")
	(layers
		(0 "F.Cu" signal)
		(4 "In1.Cu" signal)
		(6 "In2.Cu" signal)
		(2 "B.Cu" signal)
		(25 "Edge.Cuts" user)
	)
	(setup (pad_to_mask_clearance 0))
	(net 0 "")
	(net 1 "P")
	(gr_rect (start 10 10) (end 20 20) (stroke (width 0.1) (type solid)) (fill no) (layer "Edge.Cuts") (uuid "00000000-0000-4000-8000-000000000999"))
)
"""
SOURCE = [12.0, 15.0]
E1, E2 = [18.0, 12.0], [18.0, 18.0]
TABLE = [[0.2, 0.2], [0.5, 0.4], [1.8, 0.9], [2.0, 1.0]]            # the width a current needs, rising


def tearDownModule():
    shutil.rmtree(TMP, ignore_errors=True)


def island(neck: float, stub: bool = False):
    """A body round the source (2.5 mm wide), an arm of 2.0 mm to the end E1, and a lobe round the end E2 that hangs
    on the body by a neck `neck` wide and 2.5 mm long. `stub`: a tongue of 0.15 mm on the body's left side."""
    parts = [box(11.0, 11.0, 13.5, 19.0), box(13.5, 11.0, 19.0, 13.0), box(13.5, 18.0 - neck / 2.0, 16.0, 18.0 + neck / 2.0),
             box(16.0, 17.0, 19.0, 19.0)]
    if stub:
        parts.append(box(10.2, 14.925, 11.0, 15.075))
    return unary_union(parts)


def ends(first: float, second: float):
    return [{"name": "via@18,12", "at": E1, "amps": first}, {"name": "via@18,18", "at": E2, "amps": second}]


def filled_board(shapes, name: str = "filled") -> Board:
    """A four-layer board with ONE zone of net P on In2.Cu whose saved fill is these shapes (one island each)."""
    folder = TMP / f"{name}_{uuid.uuid4().hex[:6]}"
    folder.mkdir(parents=True)
    path = folder / "filled.kicad_pcb"
    path.write_text(HEAD, encoding="utf-8")
    board = Board.load(path)
    board.seed_uuids(0)
    zone = board.add_zone("P", ["In2.Cu"], [(10.6, 10.6), (19.4, 10.6), (19.4, 19.4), (10.6, 19.4)], name="pcbx region P",
                          connect_pads="yes")
    for shape in shapes:
        ring = [(round(x, 4), round(y, 4)) for x, y in list(shape.exterior.coords)[:-1]]
        zone.node.append(sexpr.build(["filled_polygon", ["layer", sexpr.Q("In2.Cu")], ["pts"] + [["xy", x, y] for x, y in ring]], indent=2))
    zone._fills = None
    return board


class EachNeckAgainstItsCurrent(unittest.TestCase):
    def test_a_light_end_may_hang_on_a_neck_that_a_heavy_end_may_not(self):
        found = necks.carries(island(0.5), SOURCE, ends(1.8, 0.2), TABLE)        # 0.2 A behind the neck of 0.5 mm: it needs 0.2 mm
        self.assertEqual(found, {"ok": True, "failures": [], "widths_asked": [0.2, 0.4, 0.9, 1.0], "total_amps": 2.0})
        found = necks.carries(island(0.5), SOURCE, ends(0.2, 1.8), TABLE)        # 1.8 A behind it: 0.9 mm needed
        self.assertFalse(found["ok"])
        self.assertEqual(len(found["failures"]), 1)                              # said once, at the first width that cuts it off
        failure = found["failures"][0]
        self.assertEqual({key: failure[key] for key in ("ends", "names", "amps", "needed_mm", "cut_at_mm", "source_choked")},
                         {"ends": [E2], "names": ["via@18,18"], "amps": 1.8, "needed_mm": 0.9, "cut_at_mm": 0.9, "source_choked": False})
        self.assertTrue(13.0 <= failure["at"][0] <= 16.5 and 17.0 <= failure["at"][1] <= 19.0, failure["at"])     # at the neck

    def test_a_neck_has_to_be_wider_than_the_width_its_current_asks(self):
        """Shrunk by half of 0.9 mm nothing is left of a neck of 0.85 mm: 1.8 A (0.9 mm) do not pass. A neck of
        1.0 mm passes them; the rail's whole 2.0 A (1.0 mm) do not pass a neck of 0.95 mm and pass one of 1.2 mm.
        (A neck EXACTLY as wide as the need is a knife's edge of the ruler: the plan lays it a margin wider.)"""
        self.assertFalse(necks.carries(island(0.85), SOURCE, ends(0.2, 1.8), TABLE)["ok"])
        self.assertTrue(necks.carries(island(1.0), SOURCE, ends(0.2, 1.8), TABLE)["ok"])
        found = necks.carries(island(0.95), SOURCE, ends(0.0, 2.0), TABLE)
        self.assertEqual([(failure["amps"], failure["needed_mm"], failure["cut_at_mm"]) for failure in found["failures"]], [(2.0, 1.0, 1.0)])
        self.assertTrue(necks.carries(island(1.2), SOURCE, ends(0.0, 2.0), TABLE)["ok"])

    def test_a_source_that_hangs_on_nothing_chokes_every_end(self):
        found = necks.carries(island(0.5, stub=True), [10.3, 15.0], ends(1.8, 0.2), TABLE)     # the source stands on the tongue
        self.assertEqual([(failure["ends"], failure["amps"], failure["needed_mm"], failure["cut_at_mm"], failure["source_choked"],
                           failure["at"]) for failure in found["failures"]], [([E1, E2], 2.0, 1.0, 0.2, True, None)])

    def test_a_neck_says_the_current_it_was_judged_with_and_how_many_of_its_ends_are_assumed(self):
        """B-203 (D-025): the ends behind a neck can sum to more than the rail's whole current - two parts, each read
        with the net's whole for want of its own. The neck is judged with the rail's whole, and says both numbers."""
        both = [{"name": "via@18,12", "at": E1, "amps": 2.0, "assumed": True}, {"name": "via@18,18", "at": E2, "amps": 2.0, "assumed": True}]
        failure = necks.carries(island(0.5, stub=True), [10.3, 15.0], both, TABLE)["failures"][0]     # the source on the tongue
        self.assertEqual((failure["amps"], failure["judged_amps"], failure["assumed"], failure["needed_mm"]), (4.0, 2.0, 2, 1.0))
        plain = necks.carries(island(0.5), SOURCE, ends(0.2, 1.8), TABLE)["failures"][0]
        self.assertEqual((plain["amps"], plain["judged_amps"], plain["assumed"]), (1.8, 1.8, 0))

    def test_the_table_gives_the_width_of_the_next_current_above(self):
        self.assertEqual([necks.needed_for(TABLE, amps) for amps in (0.0, 0.2, 0.3, 0.5, 1.0, 2.0, 7.0)],
                         [0.2, 0.2, 0.4, 0.4, 0.9, 1.0, 1.0])

    def test_the_narrowest_neck_is_measured_to_a_hundredth(self):
        found = necks.narrowest(island(0.5), [SOURCE, E1, E2], 1.0)
        self.assertEqual((found["ok"], found["needed_mm"], found["at_least"]), (False, 1.0, False))
        self.assertAlmostEqual(found["narrowest_mm"], 0.5, delta=0.011)
        found = necks.narrowest(island(0.5), [SOURCE, E1, E2], 0.4)
        self.assertTrue(found["ok"])
        self.assertAlmostEqual(found["narrowest_mm"], 0.5, delta=0.011)
        found = necks.narrowest(island(0.5), [SOURCE, E1], 0.3)         # between these two no place is below four times the need
        self.assertEqual((found["ok"], found["at_least"], found["narrowest_mm"]), (True, True, 1.2))
        apart = unary_union([box(11.0, 11.0, 13.5, 19.0), box(16.0, 17.0, 19.0, 19.0)])
        self.assertEqual(necks.narrowest(apart, [SOURCE, E2], 0.4)["narrowest_mm"], 0.0)


class Figures(unittest.TestCase):
    def test_the_source_is_the_largest_current_and_a_copper_group_counts_once(self):
        listed = [{"name": "via@18,18", "at": [18.0, 18.0], "amps": 0.2, "group": 2},
                  {"name": "via@12,15", "at": [12.0, 15.0], "amps": 2.0, "group": 0},
                  {"name": "via@18,12", "at": [18.0, 12.0], "amps": 1.8, "group": 1},
                  {"name": "via@17,18", "at": [17.0, 18.0], "amps": 0.2, "group": 2},
                  {"name": "via@12,16", "at": [12.0, 16.0], "amps": 2.0, "group": 0}]
        found = necks.figures_of(listed, lambda amps: amps / 2.0, 2.0)
        self.assertEqual((found["source"], found["source_name"]), ([12.0, 15.0], "via@12,15"))
        self.assertEqual([(end["name"], end["amps"]) for end in found["ends"]],
                         [("via@12,16", 0.0), ("via@17,18", 0.2), ("via@18,12", 1.8), ("via@18,18", 0.0)])
        self.assertEqual(found["widths"], [[0.0, 0.0], [0.2, 0.1], [1.8, 0.9], [2.0, 1.0]])      # 0 A asks for no width
        self.assertIsNone(necks.figures_of(listed, lambda amps: amps / 2.0, None)["widths"])      # no current known: no table
        self.assertEqual(necks.figures_of(listed[:1], lambda amps: 1.0, 2.0), {"source": None, "source_name": None, "ends": [], "widths": None})

    def test_an_end_whose_current_is_the_nets_whole_for_want_of_its_own_is_marked(self):
        listed = [{"name": "via@12,15", "at": [12.0, 15.0], "amps": 2.0, "group": 0},
                  {"name": "via@18,12", "at": [18.0, 12.0], "amps": 2.0, "group": 1, "assumed": True},
                  {"name": "via@18,13", "at": [18.0, 13.0], "amps": 2.0, "group": 1, "assumed": True},
                  {"name": "via@18,18", "at": [18.0, 18.0], "amps": 0.2, "group": 2}]
        found = necks.figures_of(listed, lambda amps: amps / 2.0, 2.0)
        self.assertEqual([(end["name"], end["amps"], end["assumed"]) for end in found["ends"]],
                         [("via@18,12", 2.0, True), ("via@18,13", 0.0, False), ("via@18,18", 0.2, False)])


class OnAFill(unittest.TestCase):
    def rail(self, first: float, second: float, table=TABLE) -> dict:
        return {"net": "P", "layer": "In2.Cu", "amps": 2.0, "source": SOURCE, "ends": ends(first, second), "widths": table}

    def test_one_island_is_measured_with_the_rails_own_figures(self):
        board = filled_board([island(0.5)])
        report = necks.measure(board, [self.rail(1.8, 0.2)])
        self.assertEqual((report["ok"], report["not_one_piece"], report["below"]), (True, [], []))
        row = report["regions"][0]
        self.assertEqual((row["net"], row["layer"], row["pieces"], row["one_piece"], row["ends"], row["said"]), ("P", "In2.Cu", 1, True, 2, ""))
        self.assertTrue(row["carries"]["ok"])
        self.assertAlmostEqual(row["narrowest"]["narrowest_mm"], 0.5, delta=0.011)       # against the whole 2.0 A: 1.0 mm - reported,
        self.assertEqual((row["narrowest"]["ok"], row["narrowest"]["needed_mm"]), (False, 1.0))      # it judges nothing
        report = necks.measure(board, [self.rail(0.2, 1.8)])
        self.assertEqual((report["ok"], report["below"]), (False, ["P@In2.Cu"]))
        self.assertIn("1.8 A to 1 end(s) need 0.9 mm (IPC-2152 for that current) and are cut off from the source at 0.9 mm",
                      report["regions"][0]["said"])
        self.assertEqual(report["regions"][0]["assumed_ends"], 0)
        self.assertNotIn("currents.yaml", report["regions"][0]["said"])

    def test_the_ends_without_a_current_of_their_own_are_counted_and_said(self):
        """B-203: an end read with the rail's whole current for want of its own (`assumed`) is counted, and a rail that
        does not carry says how many of its ends are such - the owner's remedy is a line in currents.yaml."""
        board = filled_board([island(0.5)], "assumed")
        rail = self.rail(0.2, 1.8)
        rail["ends"][1]["assumed"] = True
        row = necks.measure(board, [rail])["regions"][0]
        self.assertEqual(row["assumed_ends"], 1)
        self.assertIn("1 of the rail's 2 ends have no current of their own and are read with the rail's whole 2 A", row["said"])
        self.assertIn("currents.yaml `pads:`", row["said"])

    def test_two_islands_are_said_and_not_measured(self):
        board = filled_board([box(11.0, 11.0, 13.5, 19.0), box(16.0, 17.0, 19.0, 19.0)], "two")
        report = necks.measure(board, [self.rail(0.0, 2.0)])
        row = report["regions"][0]
        self.assertEqual((report["ok"], report["not_one_piece"], row["pieces"], row["one_piece"], row["carries"]), (False, ["P@In2.Cu"], 2, False, None))
        self.assertIn("2 islands", row["said"])
        # B-203: which terminals stand on which piece (the larger first) - the pieces are fed apart
        self.assertEqual(row["islands"], [{"area_mm2": 20.0, "terminals": ["the source"]},
                                          {"area_mm2": 6.0, "terminals": ["via@18,18"]}])
        self.assertIn("(1 terminal(s) on 20 mm2, 1 terminal(s) on 6 mm2)", row["said"])
        report = necks.measure(filled_board([], "none"), [self.rail(0.0, 2.0)])
        self.assertEqual((report["regions"][0]["pieces"], report["ok"]), (0, False))

    def margin(self, board, shape):
        """A second zone of net P on the layer - `pcbx region P margin` - whose saved fill is `shape`."""
        zone = board.add_zone("P", ["In2.Cu"], [(10.6, 10.6), (19.4, 10.6), (19.4, 19.4), (10.6, 19.4)], name="pcbx region P margin",
                              connect_pads="yes")
        ring = [(round(x, 4), round(y, 4)) for x, y in list(shape.exterior.coords)[:-1]]
        zone.node.append(sexpr.build(["filled_polygon", ["layer", sexpr.Q("In2.Cu")], ["pts"] + [["xy", x, y] for x, y in ring]], indent=2))
        zone._fills = None

    def test_a_region_and_its_margin_are_one_piece_where_their_fills_lie_on_each_other(self):
        """B-213: the lean region and its margin are two zones of one net. Their fills are measured as the copper they
        are - one piece where they lie on each other, and the neck as wide as the two make it."""
        board = filled_board([island(0.5)], "with_margin")
        self.assertFalse(necks.measure(board, [self.rail(0.2, 1.8)])["ok"])            # the lean region alone: 1.8 A behind 0.5 mm
        self.margin(board, box(13.0, 16.5, 16.5, 19.5))                                # over the neck, from the body to the lobe
        report = necks.measure(board, [self.rail(0.2, 1.8)])
        row = report["regions"][0]
        self.assertEqual((row["pieces"], row["one_piece"], report["ok"]), (1, True, True))
        self.assertTrue(row["carries"]["ok"])
        apart = filled_board([island(0.5)], "margin_apart")
        self.margin(apart, box(14.0, 14.0, 15.5, 16.0))                                # a margin whose fill touches nothing
        row = necks.measure(apart, [self.rail(0.2, 0.2)])["regions"][0]
        self.assertEqual((row["pieces"], row["one_piece"]), (2, False))

    def test_fills_that_touch_in_a_point_are_one_copper_and_fills_a_clearance_apart_are_two(self):
        """B-213, MEASURED on the owner's H743 (2026-12-10): the margin's fill of /5V_BEC comes in 92 parts round its lean
        region, and their plain union left four slivers that touch the rail's one piece in a point - `5 islands ... not
        one piece`. The fills of two zones of one net are joined across a seam of half a micron; a clearance stays a gap."""
        body = box(10.0, 10.0, 12.0, 12.0)
        corner = box(12.0, 12.0, 12.1, 12.1)                                           # touches the body in the point (12, 12) alone
        beside = box(12.0004, 10.0, 12.5, 11.0)                                        # 0.4 um beside it: the floats' last digits
        apart = box(12.6, 10.0, 13.0, 11.0)                                            # 0.1 mm from `beside`: a clearance
        self.assertEqual(len(necks._parts(unary_union([body, corner]))), 2)            # the plain union: two pieces
        self.assertEqual(len(necks._parts(necks.as_one_copper([body, corner]))), 1)
        self.assertEqual(len(necks._parts(necks.as_one_copper([body, corner, beside]))), 1)
        joined = necks.as_one_copper([body, corner, beside, apart])
        self.assertEqual(len(necks._parts(joined)), 2)
        self.assertAlmostEqual(joined.area, body.area + corner.area + beside.area + apart.area, delta=1e-3)
        self.assertIsNone(necks.as_one_copper([]))
        self.assertIsNone(necks.as_one_copper([None]))

    def test_a_sliver_of_the_margins_fill_is_no_island_beside_the_rails_copper(self):
        """CHECKER-2, 2026-12-10: sparkfun_xrp 5V - `2 islands` became `3 islands (8 terminal(s) on 396.191 mm2, 4
        terminal(s) on 273.654 mm2, 0 terminal(s) on 0 mm2)` with a margin; thunderscope +VUSB was ONE piece with all its
        42 terminals and the report said `2 islands`. KiCad leaves slivers where it cuts the margin's fill along the lean
        region: a piece smaller than a square of 0.1 mm is no island beside a larger one."""
        board = filled_board([island(0.5)], "sliver")
        self.margin(board, box(13.0, 16.5, 16.5, 19.5))                                # the margin joins the rail: one piece
        self.margin(board, box(14.0, 14.0, 14.05, 14.05))                              # ... and leaves a sliver of 0.0025 mm2
        row = necks.measure(board, [self.rail(0.2, 1.8)])["regions"][0]
        self.assertEqual((row["pieces"], row["one_piece"]), (1, True))
        self.assertTrue(row["carries"]["ok"])
        sliver, piece = box(0.0, 0.0, 0.05, 0.05), box(1.0, 1.0, 1.1, 1.1)             # 0.0025 mm2 and 0.01 mm2
        solid = necks.solid_parts(unary_union([sliver, piece]))
        self.assertEqual((len(solid), solid[0].equals(piece)), (1, True))
        self.assertEqual(len(necks.solid_parts(unary_union([sliver, box(0.5, 0.5, 0.52, 0.52)]))), 2)     # slivers alone stay
        self.assertEqual(necks.solid_parts(None), [])

    def test_a_rail_without_a_current_reports_its_narrowest_place(self):
        board = filled_board([island(0.5)], "unknown")
        rail = {"net": "P", "layer": "In2.Cu", "amps": None, "source": SOURCE, "ends": ends(0.0, 0.0), "widths": None}
        report = necks.measure(board, [rail])
        row = report["regions"][0]
        self.assertEqual((report["ok"], row["carries"]), (True, None))
        self.assertAlmostEqual(row["narrowest"]["narrowest_mm"], 0.5, delta=0.011)
        self.assertIn("no current known", row["said"])


if __name__ == "__main__":
    unittest.main()
