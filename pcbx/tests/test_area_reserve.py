"""
RESERVED CHANNELS AND VIA SITES THROUGH AN AREA (pcbx.area.reserve, `pcbx area reserve`) - task A-105, F1-5: ground inside
an area's polygon that the area keeps free for the board. Behind the switch V2-AREA-RESERVE.

Without KiCad - an area of 20 x 10 mm on F.Cu and B.Cu, and a 10 x 10 mm board with an area across its middle:

  * a CHANNEL is the corridor of its width along its path on one layer, cut to the area's polygon; it leads from edge
    to edge (a path that goes on beyond the edge is cut, one that ends inside is refused); it bends with its path; a
    layer the area does not have, a width of nothing and a strip that leaves the polygon on its way are refused;
  * HOW WIDE: the tracks, a clearance between each two and one on each side - on the router's grid each pitch a whole
    number of steps and one step more;
  * a VIA SITE lies in the area with its land and its clearance;
  * the reservations as a set: two names for two channels, no via site on a channel or on another site;
  * WHO KEEPS THEM FREE: the proof (`closed_to_the_area`: a channel on its layer, a via site on every layer), the
    placement (`kept_free`, `keep_outs`), the board-level job (`open_to_the_board`: the polygon less the channels of
    the layer and less the via sites) - and an area without reservations is its own polygon on every layer;
  * BEHIND THE SWITCH: while V2-AREA-RESERVE is off the reservations of an area file are read by nobody (`in_force`,
    `ground_of`);
  * WHAT STANDS IN A RESERVATION (`standing_in`): a pad, a track, a via whose copper lies in it - on the channel's
    layer, on any layer for a via site; copper on another layer passes under a channel, copper that touches the edge
    stands in nothing; the proof asks for the copper IT laid; `failing` makes the proof's rows of it;
  * WHAT AN AREA HOLDS (pcbx.area.lock): a track of the board through a channel and a via on a via site are no items of
    the area - with the switch off they are;
  * THE BOARD-LEVEL JOB (pcbx.area.join): the closure closes each layer less what is reserved, piece by piece; a board
    that passes through the channel leaves the giant IC unchanged and `reserved` names the net - with the switch off
    the same board is CHANGED;
  * THE PLACEMENT (pcbx.area.place, fixture place_loop): a channel laid through the row of a pad of the plain placement,
    a via site on another pad - placed again, no pad stands in either;
  * THE PROOF (pcbx.area.prove): no copper of the proof and no exit in the channel; an area that reserves does not
    grow; a channel reserved through a pad that stands is a failing row `reservation_not_free`;
  * THE COMMAND `pcbx area reserve`: a channel sized from rules.json for its nets or for N tracks of a class, or as
    wide as it is said; a via site; replaced by name, dropped, cleared; what cannot be reserved is refused with the
    reason; the area file lists the reservations and `area list` shows them; behind its switch.

With KiCad (not in the quick suites; it needs pcbx.route.closure in the tree) - THE SCENE OF THE CARD, fixture
a/area_row: THREE AREAS IN A ROW, the middle one from the upper to the lower edge of the board and closed on both
layers; it reserves a channel on the front and a via site. Every area is defined, placed and proven by the commands;
then the board-level job: A REACHES C THROUGH B's CHANNEL, the stage's judge passes the board, B HOLDS WHAT IT HELD
(its proof stands, its fingerprint is its proof's), and the area file lists the reservation.
"""
import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from shapely.geometry import LineString, Point, box

from pcbx import improve, kicad
from pcbx import nudge as nudge_module
from pcbx.area import SWITCH, Area, AreaError, AreaSet, Index
from pcbx.area import cli as area_cli
from pcbx.area import join as join_module
from pcbx.area import lock, reserve
from pcbx.area import place as place_module
from pcbx.area import prove as prove_module
from pcbx.area.place import SWITCH as PLACE_SWITCH
from pcbx.board import Board
from pcbx.project import Project
from pcbx.route.grid import grid_step
from pcbx.tests.test_route_core import tiny_board

try:
    from pcbx.route import confined as _confined
except ImportError:                                   # a tree without B-304: what needs the router is skipped
    _confined = None
try:
    from pcbx.route import closure as closure_module
    CLOSURE_SWITCHES = (closure_module.SWITCH, closure_module.confined.SWITCH)
except ImportError:                                   # a tree without B-307: the scene is skipped
    closure_module, CLOSURE_SWITCHES = None, ()

ROOT = Path(__file__).resolve().parent.parent.parent
TMP = ROOT / "tmp"
QUICK = os.environ.get("PCBX_QUICK") == "1"
SWITCHES = (SWITCH, PLACE_SWITCH, prove_module.SWITCH, join_module.SWITCH, nudge_module.SWITCH, reserve.SWITCH) + CLOSURE_SWITCHES
BOX = [(0.0, 0.0), (20.0, 0.0), (20.0, 10.0), (0.0, 10.0)]
PLACE_LOOP = ROOT / "pcbx" / "tests" / "fixtures" / "c" / "place_loop.kicad_pcb"
BUCK_BOX = [(132, 104), (156, 104), (156, 126), (132, 126)]
BUCK_PARTS = ["C6", "C7", "L1", "U2"]
ROW = ROOT / "pcbx" / "tests" / "fixtures" / "a" / "area_row.kicad_pcb"     # R1 - /LINK - U1; Q2 - /CTRL - R3
# the tiny board (corner 10, 10; 10 x 10 mm): net A from left to right, the area MID across the middle with its own net B
PADS = [("P1", 11.5, 15, "A"), ("P2", 18.5, 15, "A"), ("P3", 15, 12, "B"), ("P4", 15, 18, "B")]
MID = [(13.0, 10.5), (17.0, 10.5), (17.0, 19.5), (13.0, 19.5)]
BUS = box(13.0, 14.7, 17.0, 15.3)                    # its channel on the front: 0.6 mm along y = 15

_ENV_BEFORE = {}


def setUpModule():
    _ENV_BEFORE["try"] = os.environ.get(improve.ENV_TRY)
    tried = [name.strip() for name in (_ENV_BEFORE["try"] or "").split(",") if name.strip()]
    os.environ[improve.ENV_TRY] = ",".join(dict.fromkeys(tried + list(SWITCHES)))
    improve.reload()


def tearDownModule():
    if _ENV_BEFORE.get("try") is None:
        os.environ.pop(improve.ENV_TRY, None)
    else:
        os.environ[improve.ENV_TRY] = _ENV_BEFORE["try"]
    improve.reload()


@contextlib.contextmanager
def switch_off():
    """V2-AREA-RESERVE off for a moment, whatever the tree keeps and the caller tries."""
    real = improve.on
    with mock.patch.object(improve, "on", side_effect=lambda name: False if name == reserve.SWITCH else real(name)):
        yield


def area(**more) -> Area:
    return Area("b", BOX, ["F.Cu", "B.Cu"], ["U1"], **more)


def mid(board=None, sites=(), **more) -> Area:
    """The area across the middle of the tiny board with its channel `bus` on the front (and `sites`); with a board:
    proven and locked on it."""
    one = Area("mid", MID, ["F.Cu", "B.Cu"], ["P3", "P4"], **more)
    one.reservations = reserve.reserve(one, [reserve.channel(one, "bus", "F.Cu", [(13, 15), (17, 15)], 0.6, tracks=1, nets=["A"])],
                                       list(sites))
    if board is not None:
        one.locked = True
        one.proof = {"state": "proven", "open": 0, "failing": [], "waits": [], "sound": True, "shut_in": [],
                     "fingerprint": lock.fingerprint(board, one)}
    return one


class TestAChannel(unittest.TestCase):
    def test_the_corridor_of_its_width_along_its_path_from_edge_to_edge(self):
        found = reserve.channel(area(), "bus", "B.Cu", [(0, 5), (20, 5)], 1.2, tracks=3, net_class="signal",
                                nets=["/SCK", "/MOSI", "/MISO"], why="the SPI bus of the sensor block")
        self.assertEqual((found["id"], found["layer"], found["width_mm"], found["tracks"], found["class"]),
                         ("bus", "B.Cu", 1.2, 3, "signal"))
        self.assertEqual(found["for"], ["/MISO", "/MOSI", "/SCK"])
        self.assertEqual(found["path"], [[0.0, 5.0], [20.0, 5.0]])
        self.assertTrue(reserve._channel_shape(found).equals(box(0.0, 4.4, 20.0, 5.6)))
        json.dumps(found)                                                           # JSON-ready

    def test_a_path_that_goes_on_beyond_the_edge_is_cut_to_the_area(self):
        found = reserve.channel(area(), "bus", "F.Cu", [(-3, 5), (25, 5)], 1.2)
        self.assertTrue(reserve._channel_shape(found).equals(box(0.0, 4.4, 20.0, 5.6)))
        self.assertEqual((found["tracks"], found["class"], found["for"], found["why"]), (None, None, None, ""))

    def test_it_bends_with_its_path(self):
        found = reserve.channel(area(), "bus", "F.Cu", [(0, 5), (10, 5), (10, 10)], 1.2)
        shape = reserve._channel_shape(found)
        self.assertAlmostEqual(shape.area, 18.0, places=6)                          # two legs and the corner between them
        for x, y in ((1.0, 5.0), (10.0, 5.0), (10.0, 9.0)):
            self.assertTrue(shape.covers(Point(x, y)), (x, y))
        self.assertFalse(shape.covers(Point(12.0, 5.0)))

    def test_what_is_no_channel_is_refused_with_the_reason(self):
        for path, said in (([(0, 5), (12, 5)], "channel bus ends inside the area at (12, 5): a channel leads from edge to edge"),
                           ([(4, 5), (20, 5)], "ends inside the area at (4, 5)"),
                           ([(0, 5)], "a path has two different points or more"),
                           ([(0, 5), (0, 5)], "a path has two different points or more")):
            with self.assertRaises(AreaError) as raised:
                reserve.channel(area(), "bus", "B.Cu", path, 1.2)
            self.assertIn(said, str(raised.exception))
        with self.assertRaises(AreaError) as raised:
            reserve.channel(area(), "bus", "In1.Cu", [(0, 5), (20, 5)], 1.2)
        self.assertIn("lies on In1.Cu, which is no layer of the area (F.Cu, B.Cu)", str(raised.exception))
        with self.assertRaises(AreaError) as raised:
            reserve.channel(area(), "bus", "B.Cu", [(0, 5), (20, 5)], 0.0)
        self.assertIn("its width is 0.0 mm", str(raised.exception))
        with self.assertRaises(AreaError):
            reserve.channel(area(), "", "B.Cu", [(0, 5), (20, 5)], 1.2)
        # a strip that leaves the polygon on its way: an area with a notch in its lower side
        notched = Area("n", [(0, 0), (8, 0), (8, 6), (12, 6), (12, 0), (20, 0), (20, 10), (0, 10)], ["F.Cu"], ["U1"])
        with self.assertRaises(AreaError) as raised:
            reserve.channel(notched, "bus", "F.Cu", [(0, 5), (20, 5)], 1.2)
        self.assertIn("is no single strip of the area's ground along its path", str(raised.exception))


class TestHowWide(unittest.TestCase):
    def test_the_tracks_a_clearance_between_each_two_and_one_on_each_side(self):
        self.assertEqual(reserve.width_for(1, 0.2, 0.2), 0.6)
        self.assertEqual(reserve.width_for(3, 0.2, 0.2), 1.4)                      # 3 tracks, 2 gaps between, 1 on each side
        self.assertEqual(reserve.width_for(2, 0.5, 0.15), 1.45)
        self.assertEqual(reserve.width_of([0.5, 0.2, 0.2], 0.2), 1.7)              # each track its own width
        self.assertEqual(reserve.width_of([0.2, 0.5, 0.2], 0.2), 1.7)              # ... in any order
        for tracks, width, clearance in ((0, 0.2, 0.2), (2, 0.0, 0.2), (2, 0.2, -0.1)):
            with self.assertRaises(AreaError):
                reserve.width_for(tracks, width, clearance)
        for widths in ([], [0.2, 0.0], [0.2, "wide"]):
            with self.assertRaises(AreaError):
                reserve.width_of(widths, 0.2)

    def test_on_the_routers_grid_each_pitch_is_whole_steps_and_one_step_is_added(self):
        self.assertEqual(reserve.width_for(1, 0.2, 0.2, 0.05), 0.65)               # one track: the step alone
        self.assertEqual(reserve.width_for(3, 0.2, 0.2, 0.05), 1.45)               # a pitch of 0.4 is 8 steps as it is
        # 0.127 + 0.127 = 0.254 between two middle lines is no whole number of steps: 0.3
        self.assertEqual(reserve.width_for(3, 0.127, 0.127, 0.05), round(0.127 + 2 * 0.127 + 2 * 0.3 + 0.05, 6))
        # 0.5 beside 0.25 with 0.2 between: 0.575 from middle to middle -> 0.6
        self.assertEqual(reserve.width_of([0.5, 0.25], 0.2, 0.05), 1.425)
        self.assertEqual(reserve.width_of([0.5, 0.25], 0.2, 0.0), 1.35)


class TestAViaSite(unittest.TestCase):
    def test_it_lies_in_the_area_with_its_land_and_its_clearance(self):
        found = reserve.via_site(area(), (10, 2), 0.6, 0.3, clearance_mm=0.2, net="/SCK", why="the bus changes layers here")
        self.assertEqual(found, {"at": [10.0, 2.0], "diameter_mm": 0.6, "drill_mm": 0.3, "clearance_mm": 0.2, "for": "/SCK",
                                 "why": "the bus changes layers here"})
        self.assertEqual(reserve.via_site(area(), (10, 2), 0.6, 0.3)["for"], None)
        for at in ((0.2, 5.0), (25.0, 5.0)):                                        # its land would cross the edge; outside
            with self.assertRaises(AreaError) as raised:
                reserve.via_site(area(), at, 0.6, 0.3, clearance_mm=0.2)
            self.assertIn("does not lie in the area with its land and its clearance", str(raised.exception))
        with self.assertRaises(AreaError):
            reserve.via_site(area(), (10, 2), 0.3, 0.3)                            # a drill as wide as the land is no via


class TestTheReservationsOfAnArea(unittest.TestCase):
    def setUp(self):
        self.area = area()
        self.bus = reserve.channel(self.area, "bus", "B.Cu", [(0, 5), (20, 5)], 1.2)
        self.site = reserve.via_site(self.area, (10, 2), 0.6, 0.3, clearance_mm=0.2)
        self.area.reservations = reserve.reserve(self.area, [self.bus], [self.site])

    def test_as_a_set(self):
        self.assertEqual(self.area.reservations, {"channels": [self.bus], "via_sites": [self.site]})
        with self.assertRaises(AreaError) as raised:
            reserve.reserve(self.area, [self.bus, dict(self.bus)], [])
        self.assertIn("two channels are named bus", str(raised.exception))
        on_the_bus = reserve.via_site(self.area, (10, 5), 0.6, 0.3)
        with self.assertRaises(AreaError) as raised:
            reserve.reserve(self.area, [self.bus], [on_the_bus])
        self.assertIn("the via site at (10, 5) stands on the channel bus", str(raised.exception))
        beside = reserve.via_site(self.area, (10.6, 2), 0.6, 0.3, clearance_mm=0.2)
        with self.assertRaises(AreaError) as raised:
            reserve.reserve(self.area, [self.bus], [self.site, beside])
        self.assertIn("the via sites at (10, 2) and (10.6, 2) stand on each other", str(raised.exception))

    def test_the_proof_keeps_its_own_copper_out(self):
        closed = reserve.closed_to_the_area(self.area)
        self.assertEqual([entry["layer"] for entry in closed], ["B.Cu", None])     # a channel on its layer, a site on all
        self.assertTrue(closed[0]["polygon"].equals(box(0.0, 4.4, 20.0, 5.6)))
        self.assertAlmostEqual(closed[1]["polygon"].area, 3.14159 * 0.5 * 0.5, places=1)      # the land and its clearance
        self.assertTrue(closed[1]["polygon"].covers(Point(10.0, 2.49)))
        self.assertEqual(reserve.closed_to_the_area(area()), [])

    def test_the_placement_keeps_its_pads_off(self):
        kept = reserve.kept_free(self.area)
        self.assertEqual([(layers, name) for _shape, layers, name in kept],
                         [(["B.Cu"], "the channel bus that area b keeps free on B.Cu"),
                          ([], "the via site at (10, 2) that area b keeps free")])   # no layer named: every copper layer
        self.assertTrue(kept[0][0].equals(box(0.0, 4.4, 20.0, 5.6)))
        self.assertEqual(reserve.kept_free(area()), [])
        # ... as keep-outs of the placement model: a rule area that keeps PADS out on its layers
        zones = reserve.keep_outs(self.area, lambda outline, layers, name: SimpleNamespace(outline=outline, layers=layers, name=name))
        self.assertEqual([(entry["rule"], entry["flags"], entry["exempt"], entry["label"], entry["zone"].layers) for entry in zones],
                         [(reserve.RULE, {"pad"}, set(), "the channel bus that area b keeps free on B.Cu", ["B.Cu"]),
                          (reserve.RULE, {"pad"}, set(), "the via site at (10, 2) that area b keeps free", [])])
        self.assertTrue(zones[0]["zone"].outline.equals(box(0.0, 4.4, 20.0, 5.6)))

    def test_the_board_gets_the_polygon_less_what_is_reserved(self):
        shapes = reserve.open_to_the_board(self.area)
        self.assertEqual(list(shapes), ["F.Cu", "B.Cu"])
        whole = self.area.shape()
        site = reserve._site_shape(self.site)
        self.assertTrue(shapes["F.Cu"].equals(whole.difference(site)))             # the front: the site alone
        self.assertTrue(shapes["B.Cu"].equals(whole.difference(site).difference(box(0.0, 4.4, 20.0, 5.6))))
        self.assertEqual(shapes["B.Cu"].geom_type, "MultiPolygon")                 # the channel parts the back in two
        self.assertEqual(len(reserve.pieces(shapes["B.Cu"])), 2)                   # ... two closed polygons for the job
        self.assertEqual(reserve.pieces(shapes["F.Cu"]), [shapes["F.Cu"]])
        self.assertFalse(shapes["B.Cu"].covers(Point(10.0, 5.0)))                  # the board may pass here ...
        self.assertTrue(shapes["F.Cu"].covers(Point(10.0, 5.0)))                   # ... on the back alone
        self.assertFalse(shapes["F.Cu"].covers(Point(10.0, 2.0)))                  # and change layers here
        plain = reserve.open_to_the_board(area())
        self.assertTrue(all(shape.equals(whole) for shape in plain.values()))      # no reservation: the area's own polygon

    def test_behind_the_switch_they_are_read_by_nobody(self):
        self.assertTrue(reserve.has(self.area))
        self.assertTrue(reserve.in_force(self.area))
        self.assertFalse(reserve.has(area()))
        self.assertFalse(reserve.in_force(area()))
        self.assertEqual(reserve.ground_of(self.area)["B.Cu"].geom_type, "MultiPolygon")
        whole = area().shape()
        self.assertTrue(all(shape.equals(whole) for shape in reserve.ground_of(area()).values()))
        with switch_off():
            self.assertTrue(reserve.has(self.area))                                 # the file names them ...
            self.assertFalse(reserve.in_force(self.area))                           # ... and nobody reads them
            ground = reserve.ground_of(self.area)
            self.assertEqual(list(ground), ["F.Cu", "B.Cu"])
            self.assertTrue(all(shape.equals(whole) for shape in ground.values()))

    def test_they_go_into_the_areas_json_and_come_back(self):
        again = Area.from_dict(json.loads(json.dumps(self.area.to_dict())))
        self.assertEqual(again.reservations, self.area.reservations)
        self.assertEqual(reserve.told(again), {
            "channels": [{"id": "bus", "layer": "B.Cu", "path": [[0.0, 5.0], [20.0, 5.0]], "width_mm": 1.2, "tracks": None,
                          "class": None, "for": None, "why": ""}],
            "via_sites": [{"at": [10.0, 2.0], "diameter_mm": 0.6, "drill_mm": 0.3, "clearance_mm": 0.2, "for": None, "why": ""}]})
        self.assertEqual(reserve.told(area()), {"channels": [], "via_sites": []})


class Tiny(unittest.TestCase):
    """The tiny board with the copper of MID's own proof: P3 down to a via, under the channel on the back, up again to
    P4 - nothing of it on the front where the channel lies."""

    def setUp(self):
        self.board = self.made(PADS)

    def made(self, pads):
        board = tiny_board(pads, "reserve")
        self.addCleanup(shutil.rmtree, Path(board.path).parent, True)
        board.seed_uuids("the proof of mid")
        board.add_track("B", "F.Cu", (15.0, 12.0), (15.0, 13.5), 0.2)
        board.add_via("B", (15.0, 13.5), 0.6, 0.3)
        self.under = board.add_track("B", "B.Cu", (15.0, 13.5), (15.0, 16.5), 0.2).uuid
        board.add_via("B", (15.0, 16.5), 0.6, 0.3)
        board.add_track("B", "F.Cu", (15.0, 16.5), (15.0, 18.0), 0.2)
        return board

    def through(self, board=None):
        """The board's own track of A through the channel -> its uuid."""
        return (board or self.board).add_track("A", "F.Cu", (11.5, 15.0), (18.5, 15.0), 0.2).uuid


class TestWhatStandsInAReservation(Tiny):
    def test_copper_on_another_layer_passes_under_a_channel(self):
        self.assertEqual(reserve.standing_in(self.board, mid()), [])
        self.assertEqual(reserve.failing(self.board, mid()), [])

    def test_a_pad_in_the_channel(self):
        board = self.made(PADS + [("P5", 16, 15, "B")])
        self.assertEqual(reserve.standing_in(board, mid()), [
            {"reservation": "channel bus", "kind": "pad", "name": "P5.1", "net": "B", "layer": "F.Cu", "at": [16.0, 15.0]}])
        self.assertEqual(reserve.standing_in(board, mid(), laid=()), reserve.standing_in(board, mid()))    # a pad is always asked
        self.assertEqual(reserve.failing(board, mid()), [
            {"net": "B", "ends": ["P5.1", "reservation:channel bus"], "reason": "reservation_not_free",
             "said": "the channel bus that the area keeps free on F.Cu is not free: the pad P5.1 stands in it",
             "cut": {"between": ["reservation:channel bus"], "room_mm": None, "needed_mm": None, "layer": "F.Cu", "at": [16.0, 15.0]},
             "hemmed_by": ["reservation:channel bus"], "tried": []}])

    def test_a_track_and_a_via_in_the_channel_and_whose_copper_is_asked(self):
        track = self.board.add_track("B", "F.Cu", (14.0, 14.0), (14.0, 16.0), 0.2).uuid
        via = self.board.add_via("B", (16.0, 15.0), 0.6, 0.3).uuid
        found = reserve.standing_in(self.board, mid())
        self.assertEqual([(row["kind"], row["name"], row["net"], row["layer"], row["at"]) for row in found],
                         [("track", track, "B", "F.Cu", [14.0, 15.0]), ("via", via, "B", "F.Cu", [16.0, 15.0])])
        # the proof asks for what IT laid: copper the board brought through a channel is the board's use of it
        self.assertEqual([row["name"] for row in reserve.standing_in(self.board, mid(), laid=[via])], [via])
        self.assertEqual(reserve.standing_in(self.board, mid(), laid=()), [])
        said = [row["said"] for row in reserve.failing(self.board, mid())]
        self.assertEqual(said, ["the channel bus that the area keeps free on F.Cu is not free: a track of B the proof laid at "
                                "(14, 15) stands in it",
                                "the channel bus that the area keeps free on F.Cu is not free: a via of B the proof laid at "
                                "(16, 15) stands in it"])

    def test_copper_that_touches_the_edge_stands_in_nothing(self):
        self.board.add_track("B", "F.Cu", (13.5, 15.4), (16.5, 15.4), 0.2)         # its copper ends where the channel begins
        self.assertEqual(reserve.standing_in(self.board, mid()), [])

    def test_a_via_site_is_asked_on_every_layer(self):
        site = reserve.via_site(Area("mid", MID, ["F.Cu", "B.Cu"], ["P3", "P4"]), (14.0, 17.0), 0.6, 0.3, clearance_mm=0.2)
        one = mid(sites=[site])
        self.assertEqual(reserve.standing_in(self.board, one), [])
        back = self.board.add_track("B", "B.Cu", (13.5, 17.0), (14.5, 17.0), 0.2).uuid      # on the back, where no channel is
        found = reserve.standing_in(self.board, one)
        self.assertEqual([(row["reservation"], row["kind"], row["name"], row["layer"]) for row in found],
                         [("via site (14, 17)", "track", back, "B.Cu")])
        self.assertIn("the via site (14, 17) that the area keeps free on every layer is not free",
                      reserve.failing(self.board, one)[0]["said"])

    def test_what_of_the_board_passes(self):
        site = reserve.via_site(Area("mid", MID, ["F.Cu", "B.Cu"], ["P3", "P4"]), (14.0, 17.0), 0.6, 0.3, clearance_mm=0.2)
        one = mid(sites=[site])
        self.assertEqual(reserve.passing(self.board, one), {"channels": [{"id": "bus", "layer": "F.Cu", "nets": [], "tracks": 0}],
                                                            "via_sites": [{"at": [14.0, 17.0], "nets": [], "vias": 0}]})
        track = self.through()
        via = self.board.add_via("A", (14.0, 17.0), 0.6, 0.3).uuid
        self.assertEqual(reserve.passing(self.board, one), {"channels": [{"id": "bus", "layer": "F.Cu", "nets": ["A"], "tracks": 1}],
                                                            "via_sites": [{"at": [14.0, 17.0], "nets": ["A"], "vias": 1}]})
        self.assertEqual(reserve.passing(self.board, one, own=[track, via]),
                         {"channels": [{"id": "bus", "layer": "F.Cu", "nets": [], "tracks": 0}],
                          "via_sites": [{"at": [14.0, 17.0], "nets": [], "vias": 0}]})


class TestWhatTheAreaHolds(Tiny):
    """pcbx.area.lock on the area's ground less what it keeps free."""

    def test_a_track_of_the_board_through_the_channel_is_no_item_of_the_area(self):
        one = mid()
        before = lock.facts(self.board, one)
        self.assertEqual((len(before["tracks"]), len(before["vias"])), (3, 2))     # its own: front, back, front; two vias
        mark = lock.fingerprint(self.board, one)
        track = self.through()
        tracks, _vias = lock.copper(self.board, one)
        self.assertNotIn(track, [item.uuid for item in tracks])
        self.assertIn(self.under, [item.uuid for item in tracks])                  # its own track under the channel is
        self.assertEqual(lock.changed(before, lock.facts(self.board, one)), [])
        self.assertEqual(lock.fingerprint(self.board, one), mark)

    def test_with_the_switch_off_it_is(self):
        one = mid()
        with switch_off():
            before = lock.facts(self.board, one)
            track = self.through()
            tracks, _vias = lock.copper(self.board, one)
            self.assertIn(track, [item.uuid for item in tracks])
            self.assertEqual(lock.changed(before, lock.facts(self.board, one)),
                             ["the track of A on F.Cu (11.5000, 15.0000) - (18.5000, 15.0000), 0.2 mm is new"])

    def test_a_track_beside_the_channel_is_the_areas(self):
        one = mid()
        before = lock.facts(self.board, one)
        self.board.add_track("A", "F.Cu", (11.5, 16.0), (18.5, 16.0), 0.2)         # 0.7 mm beside the channel's edge
        self.assertEqual(len(lock.changed(before, lock.facts(self.board, one))), 1)

    def test_a_via_on_a_via_site_is_the_boards_and_one_elsewhere_the_areas(self):
        site = reserve.via_site(Area("mid", MID, ["F.Cu", "B.Cu"], ["P3", "P4"]), (14.0, 17.0), 0.6, 0.3, clearance_mm=0.2)
        one = mid(sites=[site])
        before = lock.facts(self.board, one)
        self.board.add_via("A", (14.0, 17.0), 0.6, 0.3)
        self.assertEqual(lock.changed(before, lock.facts(self.board, one)), [])
        self.board.add_via("A", (16.0, 17.0), 0.6, 0.3)
        self.assertEqual(lock.changed(before, lock.facts(self.board, one)),
                         ["the via of A at (16.0000, 17.0000), 0.6 / 0.3 mm is new"])
        # a via IN the channel stands on the back too, where the area is closed: it is the area's - and a change
        self.board.add_via("A", (14.0, 15.0), 0.6, 0.3)
        self.assertEqual(len(lock.changed(before, lock.facts(self.board, one))), 2)


class TestTheBoardLevelJob(Tiny):
    """pcbx.area.join: what the stage is handed, and what its board is held against."""

    def test_the_closure_closes_each_layer_less_what_is_reserved(self):
        site = reserve.via_site(Area("mid", MID, ["F.Cu", "B.Cu"], ["P3", "P4"]), (14.0, 17.0), 0.6, 0.3, clearance_mm=0.2)
        one = mid(self.board, sites=[site])
        notes = []
        closure, exits = join_module.closure_of([one], notes)
        self.assertEqual(exits, [])
        front = [entry["polygon"] for entry in closure["closed"] if entry["layer"] == "F.Cu"]
        back = [entry["polygon"] for entry in closure["closed"] if entry["layer"] == "B.Cu"]
        self.assertEqual((len(front), len(back)), (2, 1))                           # the channel parts the front in two
        self.assertTrue(all(piece.geom_type == "Polygon" for piece in front + back))
        land = 36.0 - back[0].area                                                  # the site's land and clearance
        self.assertAlmostEqual(land, 3.14159 * 0.25, places=1)
        self.assertAlmostEqual(sum(piece.area for piece in front), 36.0 - 2.4 - land, places=6)
        for piece in front:
            self.assertFalse(piece.intersects(BUS.buffer(-1e-6)))
        self.assertFalse(back[0].covers(Point(14.0, 17.0)))                         # a via of the board may stand here
        self.assertTrue(back[0].covers(Point(15.0, 15.0)))                          # the back is closed under the channel
        self.assertEqual(notes, ["area mid keeps 1 channel and 1 via site free for the board: they are open to the "
                                 "board-level job; channel bus on F.Cu, 0.6 mm wide"])

    def test_with_the_switch_off_the_polygon_is_closed_as_it_is(self):
        one = mid(self.board)
        with switch_off():
            notes = []
            closure, _exits = join_module.closure_of([one], notes)
        self.assertEqual([(entry["layer"], entry["polygon"].equals(one.shape())) for entry in closure["closed"]],
                         [("F.Cu", True), ("B.Cu", True)])
        self.assertEqual(notes, [])

    def joined(self, one, out: Path):
        """The job's result for a stage that published `out`/tiny.kicad_pcb."""
        found, why_not = join_module.giants([one])
        _closure, exits = join_module.closure_of(found)
        whose = join_module.copper_of(self.board, [one], found)
        items = {item.uuid: join_module._fields(item) for item in (*self.board.tracks, *self.board.vias)}
        held = {uuid: items[uuid] for uuid in whose["laid"] if uuid not in whose["ways"]}
        run = {"result": "tiny.kicad_pcb", "exit_code": 0, "connections_total": 2, "connections_open": 0, "nets_open": [],
               "seconds": 1.0, "times": {}, "gate": {"ok": True, "breaks": []},
               "closure": {"exits": [], "inside": [], "through": [], "unserved": [], "blamed": [], "locked": len(held),
                           "open": [], "second_router": "not asked: the stage ran under a closure"}}
        return join_module.Joined([one], found, why_not, {one.id: lock.facts(self.board, one)}, exits, whose, held,
                                  SimpleNamespace(exit_code=0, out=out, run=run), join_module.THE_BOARD_ITSELF, [], [])

    def published(self) -> Path:
        """The board a stage published: the proof's board with the track of A through the channel -> its folder."""
        out = Path(self.board.path).parent / "route"
        out.mkdir()
        final = Board.load(self.proved)
        final.seed_uuids("the stage")
        final.add_track("A", "F.Cu", (11.5, 15.0), (18.5, 15.0), 0.2)
        final.save(out / "tiny.kicad_pcb", apply_moves=False)
        return out

    def setUp(self):
        super().setUp()
        self.proved = self.board.save(Path(self.board.path).parent / "proved" / "tiny.kicad_pcb", apply_moves=False)
        self.board = Board.load(self.proved)

    def test_a_board_that_passes_through_the_channel_leaves_the_giant_ic_as_it_was(self):
        one = mid(self.board)
        joined = self.joined(one, self.published())
        self.assertEqual((joined.state, joined.unchanged, joined.changes), ("joined", {"mid": True}, {"mid": []}))
        data = joined.as_dict()
        self.assertEqual(data["reserved"], [{"area": "mid", "channels": [{"id": "bus", "layer": "F.Cu", "nets": ["A"], "tracks": 1}],
                                             "via_sites": []}])
        self.assertEqual(json.loads(json.dumps(data)), data)
        self.assertNotIn("seconds", json.dumps(data))

    def test_with_the_switch_off_the_same_board_is_changed(self):
        one = mid(self.board)
        out = self.published()
        with switch_off():
            joined = self.joined(one, out)
            self.assertEqual((joined.state, joined.unchanged), ("changed", {"mid": False}))
            self.assertEqual(joined.changes["mid"], ["the track of A on F.Cu (11.5000, 15.0000) - (18.5000, 15.0000), 0.2 mm is new"])
            self.assertNotIn("reserved", joined.as_dict())

    def test_an_area_that_reserves_nothing_has_no_such_key(self):
        one = Area("mid", MID, ["F.Cu", "B.Cu"], ["P3", "P4"], locked=True)
        one.proof = {"state": "proven", "open": 0, "failing": [], "waits": [], "sound": True, "shut_in": [],
                     "fingerprint": lock.fingerprint(self.board, one)}
        joined = self.joined(one, self.published())
        self.assertEqual(joined.state, "changed")                                   # the board went through the area
        self.assertNotIn("reserved", joined.as_dict())


def buck_scene():
    """A fresh project of place_loop, its index and the converter's block as an area in its box."""
    project = Project.open(PLACE_LOOP)
    index = Index(project, classes=json.loads(PLACE_LOOP.with_suffix(".classes.json").read_text(encoding="utf-8")))
    picked = index.resolve(blocks=["U2_buck"])
    return project, index, Area("box", BUCK_BOX, ["F.Cu", "B.Cu"], picked.parts, selection=picked.asked)


def front_pads(model, keys):
    """The pads on the front of the parts `keys` as the model has them placed, by name."""
    return sorted((pad for key in keys for pad in model.parts[key].fp.pads if "F.Cu" in pad.copper_layers),
                  key=lambda pad: pad.name)


class TestThePlacementKeepsItsPadsOff(unittest.TestCase):
    """place_loop, the converter's block in its box - placed plainly; then a channel is laid along the row of one pad
    of that placement and a via site on another, and the block is placed again."""

    def test_no_pad_of_a_placed_part_stands_in_what_is_kept_free(self):
        project, index, one = buck_scene()
        plain = place_module.place(project, one, index=index, classes=index.classes)
        self.assertEqual((plain.state, plain.unplaced), ("placed", []))
        pads = front_pads(plain.model, plain.placed)
        first = pads[0]
        y = round(first.pos[1], 3)
        inner = box(133.0, 105.0, 155.0, 125.0)                                      # a site lies in the area with its land
        other = next((pad for pad in pads if abs(pad.pos[1] - y) > 1.5 and inner.covers(Point(pad.pos))), None)   # off that row
        project, index, one = buck_scene()
        bus = reserve.channel(one, "bus", "F.Cu", [(132, y), (156, y)], 0.6)
        sites = [] if other is None else [reserve.via_site(one, (round(other.pos[0], 3), round(other.pos[1], 3)), 0.6, 0.3,
                                                           clearance_mm=0.2)]
        one.reservations = reserve.reserve(one, [bus], sites)
        taken = reserve.standing_in(plain.model.board, one, laid=())                 # the plain placement stands in both
        self.assertIn(first.name, [row["name"] for row in taken])
        if other is not None:
            self.assertIn((other.name, f"via site ({sites[0]['at'][0]:g}, {sites[0]['at'][1]:g})"),
                          [(row["name"], row["reservation"]) for row in taken])
        lines = []
        again = place_module.place(project, one, index=index, classes=index.classes, log=lines.append)
        self.assertEqual((again.state, again.unplaced, again.outside), ("placed", [], []))
        self.assertEqual(reserve.standing_in(again.model.board, one, laid=()), [])
        self.assertTrue(any("kept free of pads" in line and "the channel bus that area box keeps free on F.Cu" in line
                            for line in lines), lines[:6])
        self.assertTrue(any(entry.get("rule") == reserve.RULE for entry in again.model.custom_keepouts))

    def test_with_the_switch_off_the_block_is_placed_as_ever(self):
        project, index, one = buck_scene()
        plain = place_module.place(project, one, index=index, classes=index.classes)
        poses = {key: plain.model.parts[key].pose for key in plain.placed}
        first = front_pads(plain.model, plain.placed)[0]
        project, index, one = buck_scene()
        one.reservations = reserve.reserve(one, [reserve.channel(one, "bus", "F.Cu", [(132, round(first.pos[1], 3)),
                                                                                        (156, round(first.pos[1], 3))], 0.6)])
        with switch_off():
            again = place_module.place(project, one, index=index, classes=index.classes)
        self.assertEqual({key: again.model.parts[key].pose for key in again.placed}, poses)
        self.assertFalse(any(entry.get("rule") == reserve.RULE for entry in again.model.custom_keepouts))


@unittest.skipIf(_confined is None, "pcbx.route.confined (task B-304) is not in this tree: the proof needs the router")
class TestTheProofKeepsItsCopperOut(unittest.TestCase):
    """place_loop, the converter's block: placed and proven with a channel across its box - and proven with a channel
    that was reserved, against the order of things, through a pad that stands."""

    @classmethod
    def setUpClass(cls):
        TMP.mkdir(parents=True, exist_ok=True)
        cls.folder = tempfile.TemporaryDirectory(dir=TMP)
        cls.home = Path(cls.folder.name)

    @classmethod
    def tearDownClass(cls):
        cls.folder.cleanup()

    def scene(self, name: str):
        folder = self.home / name
        project = Project.open(PLACE_LOOP).copy_to(folder / "work")
        (folder / kicad.RUN_MARKER).write_text("a run folder of pcbx\n", encoding="utf-8")
        ready = place_module.prepare(project)
        index = Index(ready.project, classes=ready.classes)
        one = Area("buck", BUCK_BOX, ["F.Cu", "B.Cu"], BUCK_PARTS, selection={"refs": BUCK_PARTS})
        return folder, ready, index, one

    def proven(self, folder, ready, index, one, **options):
        return prove_module.prove(ready.project, one, work_dir=folder / "work" / kicad.RUN_FOLDER_NAME / "prove", index=index,
                                  classes=ready.classes, rules=ready.rules, layer_plan=ready.layer_plan, ask_kicad=False,
                                  **options)

    def test_no_copper_of_the_proof_and_no_exit_lies_in_the_channel_and_the_area_does_not_grow(self):
        folder, ready, index, one = self.scene("kept")
        bus = reserve.channel(one, "bus", "F.Cu", [(132, 115), (156, 115)], 0.65)
        one.reservations = reserve.reserve(one, [bus])
        placed = place_module.place(ready.project, one, index=index, classes=ready.classes, rules=ready.rules,
                                    layer_plan=ready.layer_plan)
        self.assertEqual(placed.state, "placed")
        proof = self.proven(folder, ready, index, one)
        data = proof.as_dict()
        self.assertEqual([row for row in proof.failing if row["reason"] == reserve.NOT_FREE], [])
        self.assertEqual(reserve.standing_in(proof.board, one), [])                 # no pad, no track, no via - of anybody
        strip = reserve._channel_shape(bus).buffer(-1e-6)
        for pin in proof.pins:
            self.assertFalse(pin["layer"] == "F.Cu" and strip.covers(Point(pin["at"])), pin)
        self.assertEqual((data["growth"]["stands"], data["growth"]["steps"]), (False, []))
        self.assertEqual(data["polygon"], [[float(x), float(y)] for x, y in BUCK_BOX])
        if proof.failing:                                                           # not proven: it says why it did not grow
            self.assertIn("the area keeps channels or via sites free for the board", data["growth"]["said"])
        else:
            self.assertIn("not needed", data["growth"]["said"])

    def test_a_channel_through_a_pad_that_stands_is_a_failing_row(self):
        folder, ready, index, one = self.scene("taken")
        placed = place_module.place(ready.project, one, index=index, classes=ready.classes, rules=ready.rules,
                                    layer_plan=ready.layer_plan)
        self.assertEqual(placed.state, "placed")
        first = front_pads(placed.model, placed.placed)[0]
        y = round(first.pos[1], 3)
        one.reservations = reserve.reserve(one, [reserve.channel(one, "bus", "F.Cu", [(132, y), (156, y)], 0.65)])
        proof = self.proven(folder, ready, index, one, nudge=False)                  # no part is moved: the pad stands
        rows = [row for row in proof.failing if row["reason"] == reserve.NOT_FREE]
        self.assertIn(first.name, [row["ends"][0] for row in rows])
        self.assertTrue(all(row["ends"][1] == "reservation:channel bus" for row in rows))
        self.assertIn(f"the channel bus that the area keeps free on F.Cu is not free: the pad {first.name} stands in it",
                      [row["said"] for row in rows])
        data = proof.as_dict()
        self.assertEqual(proof.state, "not_proven")
        self.assertEqual(data["growth"]["stands"], False)
        self.assertIn("growing was not tried: the area keeps channels or via sites free for the board", data["growth"]["said"])
        json.dumps(data)


RULES = {"nets": {
    "/LINK": {"class": "slow_digital", "width_mm": {"F.Cu": 0.2, "B.Cu": 0.2}, "clearance_mm": 0.2,
              "via": {"diameter": 0.6, "drill": 0.3}, "layers_allowed": ["F.Cu", "B.Cu"]},
    "/CTRL": {"class": "slow_digital", "width_mm": {"F.Cu": 0.25, "B.Cu": 0.25}, "clearance_mm": 0.15,
              "via": {"diameter": 0.6, "drill": 0.3}, "layers_allowed": ["F.Cu", "B.Cu"]},
    "/WIDE": {"class": "power_rail", "width_mm": {"F.Cu": 0.5, "B.Cu": 0.8}, "clearance_mm": 0.2,
              "via": {"diameter": 0.8, "drill": 0.4}, "layers_allowed": ["B.Cu"]}}}
B_POLYGON = "124,100 136,100 136,140 124,140"


class TestTheCommand(unittest.TestCase):
    """`pcbx area reserve` on a copy of the fixture area_row, in this process; rules.json as a run would have written
    it (no KiCad: nothing is derived)."""

    def setUp(self):
        TMP.mkdir(parents=True, exist_ok=True)
        self.home = Path(tempfile.mkdtemp(prefix="test_area_reserve_", dir=TMP))
        self.addCleanup(shutil.rmtree, self.home, True)
        for suffix in (".kicad_pcb", ".kicad_pro"):
            shutil.copyfile(ROW.with_suffix(suffix), self.home / f"area_row{suffix}")
        self.project = self.home / "area_row.kicad_pro"
        self.rules = self.home / "rules.json"
        self.rules.write_text(json.dumps(RULES), encoding="utf-8")
        self.areas = self.home / "area_row.pcbx_areas.json"
        self.grid = float(grid_step(Board.load(self.home / "area_row.kicad_pcb")))
        code, document = self.run_area("define", self.project, "--id", "b", "--polygon", B_POLYGON, "--layers", "F.Cu,B.Cu",
                                       "--sides", "F", "--refs", "Q2,R3")
        self.assertEqual(code, 0, document["errors"])

    def run_area(self, *arguments):
        """-> (exit code, the ONE document)."""
        printed = io.StringIO()
        with contextlib.redirect_stdout(printed):
            code = area_cli.main([str(word) for word in arguments])
        document = json.loads(printed.getvalue())                                   # ONE document, and nothing else
        self.assertEqual(list(document), ["ok", "command", "version", "exit_code", "result", "warnings", "errors"])
        self.assertEqual((document["exit_code"], document["ok"]), (code, code == 0))
        return code, document

    def reserve(self, *arguments):
        return self.run_area("reserve", self.project, "--id", "b", "--rules", self.rules, *arguments)

    def kept(self) -> dict:
        return AreaSet.load(self.areas).area("b").reservations

    def test_a_channel_for_its_nets_sized_from_rules_json(self):
        self.assertEqual(self.grid, 0.05)
        code, document = self.reserve("--channel", "link", "--layer", "F.Cu", "--path", "124,120 136,120", "--for", "/LINK",
                                      "--why", "the link from a to c")
        self.assertEqual((code, document["command"], document["warnings"]), (0, "area reserve", []))
        result = document["result"]
        channel = {"id": "link", "layer": "F.Cu", "path": [[124.0, 120.0], [136.0, 120.0]], "width_mm": 0.65, "tracks": 1,
                   "class": "slow_digital", "for": ["/LINK"]}
        self.assertEqual(result["channel"], channel)                                # 0.2 + 2 x 0.2 and a step of the grid
        self.assertEqual(result["sized"], {"from": "rules.json", "tracks_mm": [0.2], "clearance_mm": 0.2, "grid_mm": 0.05})
        self.assertEqual((result["area"], result["file"], result["via_site"]), ("b", str(self.areas), None))
        self.assertEqual(result["reservations"], {"channels": [dict(channel, why="the link from a to c")], "via_sites": []})
        kept = self.kept()                                                          # the area file lists it ...
        self.assertEqual({key: kept["channels"][0][key] for key in channel}, channel)
        self.assertTrue(reserve._channel_shape(kept["channels"][0]).equals(box(124.0, 119.675, 136.0, 120.325)))
        code, listed = self.run_area("list", self.project)                          # ... and `area list` shows it
        self.assertEqual(code, 0)
        self.assertEqual(listed["result"]["areas"][0]["reservations"], kept)
        self.assertNotIn("seconds", json.dumps(document))

    def test_two_nets_of_two_widths_and_tracks_of_a_class(self):
        code, document = self.reserve("--channel", "pair", "--layer", "F.Cu", "--path", "124,110 136,110", "--for", "/LINK,/CTRL")
        self.assertEqual(code, 0, document["errors"])
        # 0.25 and 0.2 with the larger clearance of the two, 0.2: 0.425 from middle to middle -> 0.45 on the grid
        self.assertEqual(document["result"]["channel"]["width_mm"], round(0.125 + 0.2 + 0.1 + 0.2 + 0.45 + 0.05, 6))
        self.assertEqual(document["result"]["sized"]["tracks_mm"], [0.25, 0.2])
        self.assertEqual((document["result"]["channel"]["tracks"], document["result"]["channel"]["class"]), (2, "slow_digital"))
        code, document = self.reserve("--channel", "bus", "--layer", "B.Cu", "--path", "124,130 136,130", "--tracks", "3",
                                      "--class", "slow_digital")
        self.assertEqual(code, 0, document["errors"])
        # three tracks of the widest of the class, 0.25, with its largest clearance, 0.2
        self.assertEqual(document["result"]["channel"], {"id": "bus", "layer": "B.Cu", "path": [[124.0, 130.0], [136.0, 130.0]],
                                                         "width_mm": 1.6, "tracks": 3, "class": "slow_digital", "for": None})
        self.assertEqual([entry["id"] for entry in self.kept()["channels"]], ["pair", "bus"])

    def test_as_wide_as_it_is_said_and_nothing_is_derived(self):
        code, document = self.run_area("reserve", self.project, "--id", "b", "--channel", "link", "--layer", "F.Cu",
                                       "--path", "120,120 140,120", "--width", "0.8", "--tracks", "2", "--class", "signal")
        self.assertEqual(code, 0, document["errors"])
        self.assertEqual(document["result"]["channel"], {"id": "link", "layer": "F.Cu", "path": [[120.0, 120.0], [140.0, 120.0]],
                                                         "width_mm": 0.8, "tracks": 2, "class": "signal", "for": None})
        self.assertEqual(document["result"]["sized"], {"from": "--width"})
        self.assertFalse((self.home / "pcbx_out").exists())                         # no working copy was made

    def test_a_via_site(self):
        code, document = self.reserve("--via-site", "130,110", "--via-for", "/LINK", "--why", "the link changes layers")
        self.assertEqual(code, 0, document["errors"])
        site = {"at": [130.0, 110.0], "diameter_mm": 0.6, "drill_mm": 0.3, "clearance_mm": 0.2, "for": "/LINK"}
        self.assertEqual((document["result"]["via_site"], document["result"]["channel"]), (site, None))
        code, document = self.reserve("--via-site", "130,130")                      # for nobody: the largest via of the board
        self.assertEqual(document["result"]["via_site"], {"at": [130.0, 130.0], "diameter_mm": 0.8, "drill_mm": 0.4,
                                                          "clearance_mm": 0.2, "for": None})
        code, document = self.run_area("reserve", self.project, "--id", "b", "--via-site", "130,110", "--via", "0.5,0.2,0.15")
        self.assertEqual(code, 0, document["errors"])                               # the same place: replaced, as it is said
        self.assertEqual([(entry["at"], entry["diameter_mm"], entry["clearance_mm"]) for entry in self.kept()["via_sites"]],
                         [([130.0, 130.0], 0.8, 0.2), ([130.0, 110.0], 0.5, 0.15)])

    def test_replaced_by_name_dropped_and_cleared(self):
        self.reserve("--channel", "link", "--layer", "F.Cu", "--path", "124,120 136,120", "--for", "/LINK")
        self.reserve("--channel", "bus", "--layer", "B.Cu", "--path", "124,130 136,130", "--for", "/CTRL")
        code, document = self.reserve("--channel", "link", "--layer", "B.Cu", "--path", "124,110 136,110", "--for", "/LINK")
        self.assertEqual(code, 0, document["errors"])
        self.assertEqual([(entry["id"], entry["layer"]) for entry in self.kept()["channels"]], [("bus", "B.Cu"), ("link", "B.Cu")])
        code, document = self.reserve("--drop", "bus")
        self.assertEqual((code, [entry["id"] for entry in self.kept()["channels"]]), (0, ["link"]))
        code, document = self.reserve("--drop", "bus")
        self.assertEqual((code, document["errors"][0]["code"]), (2, "input"))
        self.assertIn("area b has no channel of that name (link)", document["errors"][0]["message"])
        code, document = self.reserve("--clear")
        self.assertEqual((code, self.kept()), (0, {"channels": [], "via_sites": []}))

    def test_what_cannot_be_reserved_is_refused_with_the_reason(self):
        before = self.areas.read_bytes()
        for arguments, said in (
                (("--channel", "x", "--layer", "F.Cu", "--path", "124,120 130,120", "--for", "/LINK"),
                 "channel x ends inside the area at (130, 120): a channel leads from edge to edge"),
                (("--channel", "x", "--layer", "In1.Cu", "--path", "124,120 136,120", "--width", "0.6"),
                 "lies on In1.Cu, which is no layer of the area"),
                (("--channel", "x", "--layer", "F.Cu", "--path", "124,120 136,120", "--for", "/NONE"),
                 "rules.json names no net '/NONE'"),
                (("--channel", "x", "--layer", "F.Cu", "--path", "124,120 136,120", "--for", "/LINK,/WIDE"),
                 "/WIDE may not run on F.Cu (rules.json allows it B.Cu)"),
                (("--channel", "x", "--layer", "F.Cu", "--path", "124,120 136,120", "--tracks", "2"),
                 "--tracks N: of which class?"),
                (("--channel", "x", "--layer", "F.Cu", "--path", "124,120 136,120", "--tracks", "2", "--class", "rf"),
                 "rules.json has no net of that class with a track on F.Cu (its classes: power_rail, slow_digital)"),
                (("--channel", "x", "--layer", "F.Cu", "--path", "124,120 136,120"), "--channel: how wide?"),
                (("--channel", "x", "--path", "124,120 136,120", "--width", "0.6"), "a channel has a --layer and a --path"),
                (("--channel", "x", "--layer", "F.Cu", "--path", "124;120", "--width", "0.6"), "--path: '124' is not a point 'x,y' in mm"),
                (("--layer", "F.Cu", "--width", "0.6"), "name it (--channel NAME)"),
                (("--via-site", "130,110 131,111"), "--via-site: one place 'x,y', not 2"),
                (("--via-site", "124.2,110", "--via-for", "/LINK"), "does not lie in the area with its land and its clearance"),
                (("--via-site", "130,110", "--via", "0.6"), "'diameter,drill' or 'diameter,drill,clearance' in mm"),
                (("--via-for", "/LINK"), "name its place (--via-site \"x,y\")")):
            code, document = self.reserve(*arguments)
            self.assertEqual((code, [entry["code"] for entry in document["errors"]], document["result"]), (2, ["input"], None), arguments)
            self.assertIn(said, document["errors"][0]["message"], arguments)
        self.assertEqual(self.areas.read_bytes(), before)                           # nothing was written
        code, document = self.run_area("reserve", self.project, "--id", "z", "--clear")
        self.assertEqual(code, 2)
        self.assertIn("there is no area 'z' in area_row.pcbx_areas.json: it names b", document["errors"][0]["message"])
        code, document = self.run_area("reserve", self.project, "--id", "b", "--clear", "--areas", self.home / "none.json")
        self.assertEqual(code, 2)
        self.assertIn("there is no area file none.json: an area is defined first", document["errors"][0]["message"])
        code, document = self.reserve("--channel", "x", "--layer", "F.Cu", "--path", "124,120 136,120", "--for", "/LINK",
                                      "--rules", self.home / "no_rules.json")
        self.assertEqual(code, 2)
        self.assertIn("no rules.json can be read there", document["errors"][0]["message"])

    def test_an_area_that_is_proven_takes_no_reservation(self):
        areas = AreaSet.load(self.areas)
        areas.area("b").proof = {"state": "proven"}
        areas.area("b").locked = True
        areas.save(self.areas)
        code, document = self.reserve("--channel", "link", "--layer", "F.Cu", "--path", "124,120 136,120", "--for", "/LINK")
        self.assertEqual((code, document["errors"][0]["code"]), (2, "input"))
        self.assertIn("area b is proven already (proven): what an area keeps free is said BEFORE it is placed and proven",
                      document["errors"][0]["message"])

    def test_behind_its_switch(self):
        with switch_off():
            code, document = self.reserve("--channel", "link", "--layer", "F.Cu", "--path", "124,120 136,120", "--for", "/LINK")
        self.assertEqual((code, document["errors"][0]["code"], document["errors"][0]["switch"]), (2, "input", reserve.SWITCH))
        self.assertEqual(self.kept(), {"channels": [], "via_sites": []})


# ----------------------------------------------------------------------------------------------- with KiCad
# THREE AREAS IN A ROW on the board (100, 100) - (160, 140): a and c hold one part each and the two ends of /LINK; b
# lies between them from the upper to the lower edge of the board, on both layers - /LINK passes it through its
# channel or not at all
AREAS = [("a", "R1", "104,112 118,112 118,128 104,128"),
         ("b", "Q2,R3", B_POLYGON),
         ("c", "U1", "142,112 156,112 156,128 142,128")]
CHANNEL_PATH = "124,120 136,120"
SITE = (130.0, 110.0)


def area_command(*arguments, switches=SWITCHES, timeout=1800):
    """`python -m pcbx.area ...` as a process of its own, hidden, stdin closed -> (exit code, the ONE document)."""
    environment = dict(os.environ)
    environment[improve.ENV_TRY] = ",".join(switches)
    done = subprocess.run([sys.executable, "-m", "pcbx.area", *map(str, arguments)], cwd=str(ROOT), env=environment,
                          capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=timeout,
                          creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    try:
        document = json.loads(done.stdout)                 # ONE JSON document, and nothing else, on stdout
    except ValueError:
        raise AssertionError(f"stdout is no JSON document (exit {done.returncode}): {done.stdout[-400:]!r} | "
                             f"{done.stderr[-1500:]}") from None
    return done.returncode, document


def three_in_a_row(home: Path):
    """The scene: -> (the run folder of the last `area prove` - the project, the board with the three areas' copper,
    the area file -, {step: (exit code, document)})."""
    start = home / "input"
    start.mkdir(parents=True)
    for suffix in (".kicad_pcb", ".kicad_pro"):
        shutil.copyfile(ROW.with_suffix(suffix), start / f"area_row{suffix}")
    project = start / "area_row.kicad_pro"
    said = {}
    for area_id, parts, polygon in AREAS:
        code, document = area_command("define", project, "--id", area_id, "--polygon", polygon, "--layers", "F.Cu,B.Cu",
                                      "--sides", "F", "--refs", parts)
        if code:
            raise AssertionError(f"area define {area_id}: {document['errors']}")
    # WHAT b KEEPS FREE, said before anything is placed: the channel for /LINK on the front - sized by the command from
    # the rules it derives - and a via site
    said["reserve"] = area_command("reserve", project, "--id", "b", "--channel", "link", "--layer", "F.Cu", "--path", CHANNEL_PATH,
                                   "--for", "/LINK", "--via-site", f"{SITE[0]:g},{SITE[1]:g}", "--via-for", "/LINK",
                                   "--why", "the link from a to c", "--out", home / "0_reserve_b")
    if said["reserve"][0]:
        raise AssertionError(f"area reserve b: {said['reserve'][1]['errors']}")
    step = 0
    for command in ("place", "prove"):
        for area_id, _parts, _polygon in AREAS:
            step += 1
            folder = home / f"{step}_{command}_{area_id}"
            code, document = area_command(command, project, "--id", area_id, "--out", folder)
            if code not in (0, 1, 3) or not (folder / "area_row.kicad_pcb").is_file():
                raise AssertionError(f"area {command} {area_id}: exit {code}: {document['errors']}")
            said[(command, area_id)] = (code, document)
            project = folder / "area_row.kicad_pro"
    return project.parent, said


@unittest.skipIf(QUICK, "three areas are placed and proven by the commands, then v1's route stage runs (minutes)")
@unittest.skipIf(closure_module is None, "pcbx.route.closure (task B-307) is not in this tree")
class ThreeAreasInARow(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            kicad.find()
        except kicad.KiCadError as error:
            raise unittest.SkipTest(f"no KiCad: {error}")
        TMP.mkdir(parents=True, exist_ok=True)
        cls.home = Path(tempfile.mkdtemp(prefix="test_area_reserve_row_", dir=TMP))
        cls.source, cls.said = three_in_a_row(cls.home)
        cls.came = cls.home / "input" / "area_row.kicad_pcb"
        cls.came_bytes = cls.came.read_bytes()
        cls.areas = {one.id: one for one in AreaSet.load(cls.source / "area_row.pcbx_areas.json").areas}
        cls.out = cls.home / "join"
        cls.code, cls.document = area_command("join", cls.source / "area_row.kicad_pro", "--out", cls.out, "--before", cls.came,
                                              "--time-limit", 600)
        cls.result = cls.document["result"] or {}
        cls.board = Board.load(cls.out / "area_row.kicad_pcb") if (cls.out / "area_row.kicad_pcb").is_file() else None

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.home, ignore_errors=True)

    def test_the_area_file_lists_the_reservation(self):
        kept = self.areas["b"].reservations
        channel = kept["channels"][0]
        made = self.said["reserve"][1]["result"]
        self.assertEqual((channel["id"], channel["layer"], channel["path"], channel["tracks"], channel["for"], channel["why"]),
                         ("link", "F.Cu", [[124.0, 120.0], [136.0, 120.0]], 1, ["/LINK"], "the link from a to c"))
        self.assertTrue(channel["class"])                                           # the class rules.json gives /LINK
        sized = made["sized"]                                                       # one track, a clearance on each side, a step
        self.assertEqual(channel["width_mm"], round(sized["tracks_mm"][0] + 2 * sized["clearance_mm"] + sized["grid_mm"], 6))
        self.assertEqual([(site["at"], site["for"]) for site in kept["via_sites"]], [([130.0, 110.0], "/LINK")])
        self.assertGreater(kept["via_sites"][0]["diameter_mm"], kept["via_sites"][0]["drill_mm"])
        self.assertEqual((self.areas["a"].reservations, self.areas["c"].reservations),
                         ({"channels": [], "via_sites": []}, {"channels": [], "via_sites": []}))
        for name in ("classes.json", "currents.yaml", "layer_plan.json", "rules.json"):   # what it was sized from
            self.assertTrue((self.home / "0_reserve_b" / name).is_file(), name)

    def test_b_is_placed_and_proven_with_what_it_keeps_free(self):
        code, placed = self.said[("place", "b")]
        self.assertEqual((code, placed["result"]["state"]), (0, "placed"), placed["errors"])
        self.assertEqual(placed["result"]["reservations"]["standing_in"], [])
        code, proved = self.said[("prove", "b")]
        self.assertEqual((code, proved["result"]["state"]), (0, "proven"), proved["errors"])
        self.assertEqual(proved["result"]["reservations"]["free"], True)
        self.assertEqual(proved["result"]["growth"]["stands"], False)
        one = self.areas["b"]
        self.assertTrue(one.locked)
        proved_board = Board.load(self.home / "5_prove_b" / "area_row.kicad_pcb")
        self.assertEqual(reserve.standing_in(proved_board, one), [])                # no pad, no copper of anybody
        self.assertGreaterEqual(len([track for track in proved_board.tracks if track.net == "/CTRL"]), 1)   # its own net is routed

    def test_a_reaches_c_through_bs_channel_and_the_judge_passes_the_board(self):
        result = self.result
        self.assertEqual((self.code, result.get("state")), (0, "joined"), (self.document["errors"], result.get("notes")))
        self.assertEqual([(entry["id"], entry["giant"]) for entry in result["areas"]], [("a", True), ("b", True), ("c", True)],
                         [entry["why_not"] for entry in result["areas"]])
        self.assertEqual(result["between_areas"], [{"net": "/LINK", "areas": ["a", "c"], "routed": True}])
        self.assertEqual((result["connections"]["open"], result["nets_open"]), (0, []))
        self.assertTrue(all(entry["ok"] for entry in result["exits"]), result["exits"])
        self.assertTrue(result["stage"]["gate"]["ok"], result["stage"]["gate"])     # the stage's judge: KiCad's DRC, the rules
        self.assertEqual(result["stage"]["given_up"], None)
        passed = result["reserved"]
        self.assertEqual([entry["area"] for entry in passed], ["b"])
        self.assertEqual([(entry["id"], entry["layer"], entry["nets"]) for entry in passed[0]["channels"]],
                         [("link", "F.Cu", ["/LINK"])])
        self.assertGreaterEqual(passed[0]["channels"][0]["tracks"], 1)
        # ... and on the board itself: nothing of /LINK lies on b's ground but in its channel (and on its via site)
        one = self.areas["b"]
        ground = reserve.open_to_the_board(one)
        for track in self.board.tracks:
            if track.net == "/LINK" and track.layer in ground:
                self.assertLessEqual(LineString(track.points).intersection(ground[track.layer]).length, 1e-6, track)
        strip = reserve._channel_shape(one.reservations["channels"][0])
        crossing = [track for track in self.board.tracks if track.net == "/LINK" and track.layer == "F.Cu"
                    and LineString(track.points).intersection(strip).length > 1e-6]
        self.assertTrue(crossing)
        site = reserve._site_shape(one.reservations["via_sites"][0])
        for via in self.board.vias:
            if via.net == "/LINK" and one.shape().covers(Point(via.x, via.y)):
                self.assertTrue(site.covers(Point(via.x, via.y)), (via.x, via.y))

    def test_b_holds_what_it_held(self):
        entry = next(entry for entry in self.result["areas"] if entry["id"] == "b")
        self.assertEqual((entry["unchanged"], entry["changed"], entry["exits_taken_off"]), (True, [], []))
        one = self.areas["b"]
        self.assertEqual(lock.fingerprint(self.board, one), one.proof["fingerprint"])        # its proof stands on this board
        self.assertEqual((self.result["copper"]["gone"], self.result["copper"]["changed"]), ([], []))
        self.assertEqual(reserve.standing_in(self.board, one, laid=()), [])                  # and no pad stands in it

    def test_nothing_of_the_input_was_written_and_the_result_has_no_clock(self):
        self.assertEqual(self.came.read_bytes(), self.came_bytes)
        self.assertEqual(list(self.document), ["ok", "command", "version", "exit_code", "result", "warnings", "errors"])
        self.assertNotIn("seconds", json.dumps(self.result))
        kept = AreaSet.load(self.out / "area_row.pcbx_areas.json").area("b")                # the areas go on as they are
        self.assertEqual(kept.reservations, self.areas["b"].reservations)


if __name__ == "__main__":
    unittest.main()
