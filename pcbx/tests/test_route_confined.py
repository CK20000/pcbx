"""
B-304 (F3-3) - routing inside an area: v1's own router with the area as its world (pcbx.route.confined; swarm/
INTERFACES.md B.6, the answer to A.5; switch V2-ROUTE-CONFINED).

  * the copper of the laid nets stays in the area - the copper, not only its centre line (only the run to an exit
    is let off) - and the area decides the way: the same two pads are joined below a wall in one area and above it
    in another; a pad that lies in the band along the edge is left from its own copper further in;
  * where the area has no way, the connection is open with a blocker class of knowledge/recovery.yaml, with what
    stands in the way (a net, or the part whose pads do) and with the place;
  * an exit is reached by a track that ends ON its point at its width; a net may also only pass through (exit to
    exit); a pad outside the area is no end;
  * a closed polygon is kept free; a layer that is not the area's gets no copper; a via stands only on a site where
    sites are given; nets that are not named get no copper;
  * `apply=False` leaves the board as it was and returns the same result; the same input gives the same copper;
    the time limit leaves what it did not reach `not_tried`; with the switch off the call refuses;
  * on synth_led_2layer (KiCad's own rules, the rules of pcbx.rules.derive) the left 60 % of the board is routed in
    itself: nothing laid stands outside, and KiCad's DRC finds no error the input does not have.

The unit tests need no KiCad; the last group does (PCBX_QUICK=1 leaves it out).
"""
import contextlib
import math
import os
import shutil
import unittest
import uuid
from pathlib import Path
from unittest import mock

import yaml
from shapely.geometry import LineString, Point, box

from pcbx import improve, knowledge
from pcbx.board import Board
from pcbx.designrules import Rules
from pcbx.route import confined as confined_module
from pcbx.route.confined import ConfinedError, SwitchOff, confined

ROOT = Path(__file__).resolve().parents[2]
TMP = ROOT / "tmp" / "builder" / f"test_confined_{uuid.uuid4().hex[:8]}"
QUICK = os.environ.get("PCBX_QUICK") == "1"
SWITCH = "V2-ROUTE-CONFINED"
_env_before = None

HEAD = """(kicad_pcb
	(version 20241229)
	(generator "pcbnew")
	(generator_version "9.0")
	(general (thickness 1.6) (legacy_teardrops no))
	(paper "A4")
	(layers
		(0 "F.Cu" signal)
		(2 "B.Cu" signal)
		(25 "Edge.Cuts" user)
		(27 "Margin" user)
		(31 "F.CrtYd" user "F.Courtyard")
		(35 "F.Fab" user)
	)
	(setup (pad_to_mask_clearance 0))
	(net 0 "")
	(net 1 "A")
	(net 2 "WALL")
	(net 3 "B")
	(net 4 "C")
"""
NETS = {"A": 1, "WALL": 2, "B": 3, "C": 4}
AREA = box(11.0, 11.0, 19.0, 19.0)


def setUpModule():
    global _env_before
    _env_before = os.environ.get("PCBX_TRY")
    os.environ["PCBX_TRY"] = SWITCH


def tearDownModule():
    if _env_before is None:
        os.environ.pop("PCBX_TRY", None)
    else:
        os.environ["PCBX_TRY"] = _env_before
    shutil.rmtree(TMP, ignore_errors=True)


@contextlib.contextmanager
def kept_less(*switches: str, tried: str = ""):
    """The tree as it keeps its switches LESS these, PCBX_TRY as given: a scratch improvements file
    (PCBX_IMPROVEMENTS_FILE) with the kept list in force without them, its overrides as they are - B-510: a case that
    needs a switch OFF stays true after the switch is kept (V2-AREA-RIPUP: 2026-12-11)."""
    state = improve.reload()
    less = {"kept": [name for name in state["kept"] if name not in switches], "reverted": list(state["reverted"]),
            "overrides": state["overrides"]}
    folder = TMP / "kept_less"
    folder.mkdir(parents=True, exist_ok=True)
    scratch = folder / "improvements_less.yaml"
    scratch.write_text(yaml.safe_dump(less), encoding="utf-8")
    with mock.patch.dict(os.environ, {improve.ENV_TRY: tried, improve.ENV_FILE: str(scratch)}):
        yield


def tiny_board(pads, name: str = "tiny") -> Board:
    """A 10 x 10 mm two-layer board (corners 10, 10 and 20, 20) with one 0.6 mm SMD pad on F.Cu per entry
    (ref, x, y, net). KiCad's defaults are its rules: track 0.2 mm, clearance 0.2 mm, edge clearance 0.5 mm, via
    0.6 / 0.3 mm (the board of pcbx/tests/test_route_core.py)."""
    text = HEAD
    for number, (ref, x, y, net) in enumerate(pads):
        tail = f"{number:02d}"
        text += f"""	(footprint "T:P" (layer "F.Cu") (uuid "00000000-0000-4000-8000-0000000000{tail}") (at {x} {y})
		(property "Reference" "{ref}" (at 0 -1 0) (layer "F.Fab") (uuid "00000000-0000-4000-8000-0000000001{tail}") (effects (font (size 1 1) (thickness 0.15))))
		(property "Value" "P" (at 0 1 0) (layer "F.Fab") (uuid "00000000-0000-4000-8000-0000000002{tail}") (effects (font (size 1 1) (thickness 0.15))))
		(attr smd)
		(pad "1" smd rect (at 0 0) (size 0.6 0.6) (layers "F.Cu") (net {NETS[net]} "{net}") (uuid "00000000-0000-4000-8000-0000000003{tail}"))
	)
"""
    text += """	(gr_rect (start 10 10) (end 20 20) (stroke (width 0.1) (type solid)) (fill no) (layer "Edge.Cuts") (uuid "00000000-0000-4000-8000-000000000999"))
)
"""
    folder = TMP / f"{name}_{uuid.uuid4().hex[:6]}"
    folder.mkdir(parents=True)
    path = folder / "tiny.kicad_pcb"
    path.write_text(text, encoding="utf-8")
    board = Board.load(path)
    board.seed_uuids(0)
    return board


def two_pads(wall=None, name: str = "two") -> Board:
    """Net A has a pad at (12, 15) and one at (18, 15); `wall`: a track of net WALL on F.Cu between them, from
    (15, wall[0]) to (15, wall[1])."""
    board = tiny_board([("P1", 12, 15, "A"), ("P2", 18, 15, "A")], name)
    if wall is not None:
        board.add_track("WALL", "F.Cu", (15.0, wall[0]), (15.0, wall[1]), 0.2)
    return board


def lay(board, **what):
    """confined() on a tiny board: KiCad's default rules, no rules.json, no classes, no layer plan."""
    what.setdefault("keep_in", AREA)
    return confined(board, Rules(board, None, None), {"nets": {}}, {"nets": {}}, None, **what)


def copper(board, net: str):
    tracks = [track for track in board.tracks if track.net == net]
    vias = [via for via in board.vias if via.net == net]
    return tracks, vias


def as_rows(tracks):
    return sorted((track.layer, tuple(round(v, 6) for v in track.start), tuple(round(v, 6) for v in track.end), track.width)
                  for track in tracks)


class InTheArea(unittest.TestCase):
    def assert_copper_in(self, board, net: str, area, exits=()):
        """Every track of the net lies in the area with its whole width, every via with its land - but for the run
        to an exit, whose centre line stays in the area."""
        tracks, vias = copper(board, net)
        self.assertTrue(tracks)
        spots = [Point(at) for at in exits]
        for track in tracks:
            line = LineString([track.start, track.end])
            if any(line.distance(spot) < 1e-6 for spot in spots):
                self.assertTrue(area.buffer(1e-6).covers(line), (track.start, track.end))
            else:
                self.assertTrue(area.buffer(1e-6).covers(line.buffer(track.width / 2.0)), (track.start, track.end, track.width))
        for via in vias:
            self.assertTrue(area.buffer(1e-6).covers(Point(via.x, via.y).buffer(via.size / 2.0)), (via.x, via.y))

    def test_the_area_decides_the_way_and_the_copper_stays_in_it(self):
        """A wall of another net stands between the two pads, from y = 13 to y = 17. In an area that reaches from
        12.8 to 19.2 the only way is below the wall; in one from 10.8 to 17.2 it is above."""
        below = box(11.0, 12.8, 19.0, 19.2)
        board = two_pads(wall=(13.0, 17.0))
        result = lay(board, keep_in=below, layers=["F.Cu"])
        self.assertEqual(result["totals"], {"nets": 1, "connections": 1, "joined": 1, "open": 0}, result["open"])
        tracks, vias = copper(board, "A")
        self.assertEqual(vias, [])
        self.assert_copper_in(board, "A", below)
        self.assertGreaterEqual(max(max(track.start[1], track.end[1]) for track in tracks), 17.4 - 1e-6)     # round the wall's lower end
        self.assertEqual({track.layer for track in tracks}, {"F.Cu"})
        row = result["routed"][0]
        self.assertEqual((row["net"], row["complete"], row["ends"]), ("A", True, ["P1.1", "P2.1"]))
        self.assertEqual(len(row["tracks"]), len(tracks))
        self.assertAlmostEqual(row["laid_mm"], sum(track.length for track in tracks), places=3)
        self.assertEqual(sorted(row["items"]), sorted(track.uuid for track in tracks))
        above = box(11.0, 10.8, 19.0, 17.2)
        board = two_pads(wall=(13.0, 17.0))
        result = lay(board, keep_in=above, layers=["F.Cu"])
        self.assertEqual(result["totals"]["joined"], 1, result["open"])
        tracks, _vias = copper(board, "A")
        self.assert_copper_in(board, "A", above)
        self.assertLessEqual(min(min(track.start[1], track.end[1]) for track in tracks), 12.6 + 1e-6)        # round its upper end

    def test_no_way_in_the_area_is_an_open_connection_with_what_stands_in_the_way(self):
        board = two_pads(wall=(13.0, 17.0))
        result = lay(board, keep_in=box(11.0, 13.2, 19.0, 16.8), layers=["F.Cu"])      # the wall crosses the whole area
        self.assertEqual(result["totals"], {"nets": 1, "connections": 1, "joined": 0, "open": 1})
        self.assertEqual(copper(board, "A"), ([], []))
        self.assertEqual(result["routed"], [])
        row = result["open"][0]
        self.assertEqual((row["net"], row["ends"]), ("A", ["P1.1", "P2.1"]))
        self.assertIn(row["reason"], knowledge.load().recovery["blocker_classes"])
        self.assertIn("no path", row["said"])
        self.assertEqual(row["hemmed_by"], ["net:WALL"])
        self.assertEqual(row["layer"], "F.Cu")
        self.assertTrue(14.4 <= row["at"][0] <= 15.6 and 13.2 <= row["at"][1] <= 16.8, row["at"])
        self.assertEqual((row["needed_mm"], row["room_mm"]), (0.6, 0.0))      # a 0.2 mm track with 0.2 mm on each side; through copper

    def test_a_gap_that_is_too_narrow_is_the_cut_with_its_room_and_both_sides(self):
        """Two walls of two nets leave a gap of 0.4 mm between their copper at x = 15; a 0.2 mm track with 0.2 mm
        clearance needs 0.6 mm. The open row names the gap: where, how much room, how much is needed, who stands
        on both sides."""
        board = tiny_board([("P1", 12, 15, "A"), ("P2", 18, 15, "A")], "gap")
        board.add_track("WALL", "F.Cu", (15.0, 10.8), (15.0, 14.7), 0.2)          # its lower end cap reaches y = 14.8
        board.add_track("B", "F.Cu", (15.0, 15.3), (15.0, 19.2), 0.2)             # its upper end cap reaches y = 15.2
        result = lay(board, layers=["F.Cu"], nets=["A"])
        self.assertEqual(result["totals"]["open"], 1)
        row = result["open"][0]
        self.assertIn(row["reason"], knowledge.load().recovery["blocker_classes"])
        self.assertEqual(sorted(row["hemmed_by"]), ["net:B", "net:WALL"])
        self.assertEqual(row["needed_mm"], 0.6)
        self.assertAlmostEqual(row["room_mm"], 0.4, delta=0.051)                # the gap, to a cell
        self.assertAlmostEqual(row["at"][0], 15.0, delta=0.051)
        self.assertAlmostEqual(row["at"][1], 15.0, delta=0.051)
        self.assertEqual(row["layer"], "F.Cu")

    def test_a_part_in_the_way_is_named_as_a_part(self):
        """A column of pads of net B closes the area: what hems the connection is the PARTS (a nudge moves a part,
        a rip-up a net)."""
        pads = [("P1", 12, 15, "A"), ("P2", 18, 15, "A")]
        pads += [(f"Q{number}", 15, 13.5 + 0.6 * number, "B") for number in range(6)]       # copper from y = 13.2 to 16.8
        board = tiny_board(pads, "parts")
        result = lay(board, keep_in=box(11.0, 13.2, 19.0, 16.8), layers=["F.Cu"], nets=["A"])
        self.assertEqual(result["totals"]["open"], 1)
        hemmed = result["open"][0]["hemmed_by"]
        self.assertTrue(hemmed and all(name.startswith("part:Q") for name in hemmed), hemmed)

    def test_a_closed_polygon_is_kept_free(self):
        board = two_pads()
        closed = box(14.5, 11.0, 15.5, 16.5)
        result = lay(board, layers=["F.Cu"], closed=[{"layer": "F.Cu", "polygon": [[14.5, 11.0], [15.5, 11.0], [15.5, 16.5], [14.5, 16.5]]}])
        self.assertEqual(result["totals"]["joined"], 1, result["open"])
        tracks, _vias = copper(board, "A")
        for track in tracks:
            self.assertGreaterEqual(LineString([track.start, track.end]).distance(closed), track.width / 2.0 - 1e-6)
        self.assertGreaterEqual(max(max(track.start[1], track.end[1]) for track in tracks), 16.6 - 1e-6)
        self.assert_copper_in(board, "A", AREA)
        # ... closed on the OTHER layer only, the straight way is free: one run from pad to pad (a track ends in the
        # pad's copper, not on its centre: 5.4 mm lie between the two pads, 6.0 mm between their centres)
        board = two_pads()
        result = lay(board, layers=["F.Cu"], closed=[{"layer": "B.Cu", "polygon": closed}])
        tracks, _vias = copper(board, "A")
        self.assertEqual(result["totals"]["joined"], 1, result["open"])
        self.assertTrue(all(track.layer == "F.Cu" and abs(track.start[1] - track.end[1]) < 1e-9 for track in tracks), as_rows(tracks))
        self.assertTrue(5.4 - 1e-6 <= sum(track.length for track in tracks) <= 6.0 + 1e-6, as_rows(tracks))

    def test_a_layer_that_is_not_the_areas_gets_no_copper_and_vias_stand_on_sites_only(self):
        """The wall crosses the whole board on F.Cu: the only way is through B.Cu, with two vias."""
        sites = [[13.5, 15.0], [16.5, 15.0], [13.0, 12.0], [17.0, 18.0]]
        board = two_pads(wall=(10.8, 19.2))
        result = lay(board, via_sites=sites)
        self.assertEqual(result["totals"]["joined"], 1, result["open"])
        tracks, vias = copper(board, "A")
        self.assertEqual(len(vias), 2)
        self.assertTrue(all([via.x, via.y] in sites for via in vias), [(via.x, via.y) for via in vias])
        self.assertEqual(sorted(result["routed"][0]["vias"]), sorted([via.x, via.y] for via in vias))
        self.assertEqual({track.layer for track in tracks}, {"F.Cu", "B.Cu"})
        self.assert_copper_in(board, "A", AREA)
        board = two_pads(wall=(10.8, 19.2))                      # no site at all: no via, no way
        result = lay(board, via_sites=[])
        self.assertEqual((result["totals"]["joined"], result["totals"]["open"]), (0, 1))
        self.assertEqual(copper(board, "A"), ([], []))
        board = two_pads(wall=(10.8, 19.2))                      # B.Cu is not a layer of the area: no way either
        result = lay(board, layers=["F.Cu"])
        self.assertEqual((result["totals"]["joined"], result["totals"]["open"]), (0, 1))
        self.assertEqual(copper(board, "A"), ([], []))
        board = two_pads(wall=(10.8, 19.2))                      # ... and free of both limits it is joined
        result = lay(board)
        self.assertEqual(result["totals"]["joined"], 1, result["open"])
        self.assertEqual(len(copper(board, "A")[1]), 2)

    def test_a_pad_beside_the_edge_is_left_from_its_own_copper_further_in(self):
        """The centre of P1 lies 0.1 mm from the area's edge: nearer than half a track and a cell (0.15 mm). Its copper
        reaches 0.4 mm into the area: the track starts there, and all of it lies in the area."""
        board = tiny_board([("P1", 11.1, 15.0, "A"), ("P2", 18.0, 15.0, "A")], "band")
        result = lay(board, layers=["F.Cu"])
        self.assertEqual(result["totals"], {"nets": 1, "connections": 1, "joined": 1, "open": 0}, result["open"])
        self.assert_copper_in(board, "A", AREA)
        tracks, _vias = copper(board, "A")
        self.assertGreaterEqual(min(min(track.start[0], track.end[0]) for track in tracks), 11.15 - 1e-6)
        # ... and a pad that lies WHOLLY in that band cannot be left: open, and the area is what hems it
        slim = box(11.0, 11.0, 19.0, 19.0).difference(box(11.0, 14.0, 11.45, 16.0))     # the edge steps in to 11.45 beside P1
        board = tiny_board([("P1", 11.6, 15.0, "A"), ("P2", 18.0, 15.0, "A")], "wholly")   # its copper: 11.3 to 11.9
        wide = {"class": "power_rail", "amps": None, "pad_amps": {}, "clearance_mm": 0.2, "width_mm": {"F.Cu": 1.2, "B.Cu": 1.2},
                "width_min_mm": {"F.Cu": 1.2, "B.Cu": 1.2}, "stub_width_mm": {"F.Cu": 1.2, "B.Cu": 1.2}, "neck": {},
                "via": {"diameter": 0.6, "drill": 0.3, "count": 1}, "layers_allowed": ["F.Cu", "B.Cu"]}
        result = confined(board, Rules(board, None, None), {"nets": {"A": wide}}, {"nets": {}}, None, keep_in=slim, layers=["F.Cu"])
        self.assertEqual(result["totals"]["open"], 1, result["routed"])       # 1.2 mm wide: 0.65 mm from the edge, the pad ends at 0.45
        self.assertEqual(copper(board, "A"), ([], []))
        row = result["open"][0]
        self.assertEqual(row["hemmed_by"][:1], ["area"])
        self.assertEqual(row["needed_mm"], 1.6)
        self.assertLess(row["room_mm"], 1.6)

    def test_nets_that_are_not_named_get_no_copper(self):
        pads = [("P1", 12, 13, "A"), ("P2", 18, 13, "A"), ("P3", 12, 17, "B"), ("P4", 18, 17, "B")]
        board = tiny_board(pads, "named")
        result = lay(board, nets=["A"])
        self.assertEqual(sorted(result["nets"]), ["A"])
        self.assertEqual(result["totals"]["joined"], 1)
        self.assertEqual({track.net for track in board.tracks}, {"A"})
        board = tiny_board(pads, "all")                           # None: every net with two ends in the area
        result = lay(board)
        self.assertEqual(sorted(result["nets"]), ["A", "B"])
        self.assertEqual(result["totals"], {"nets": 2, "connections": 2, "joined": 2, "open": 0})
        self.assertEqual({track.net for track in board.tracks}, {"A", "B"})


class Exits(unittest.TestCase):
    def test_an_exit_is_reached_on_its_point_at_its_width(self):
        board = tiny_board([("P1", 12, 15, "A")], "exit")
        exit_ = {"net": "A", "at": [19.0, 15.0], "layer": "F.Cu", "width_mm": 0.3}
        result = lay(board, layers=["F.Cu"], exits=[exit_])
        self.assertEqual(result["totals"], {"nets": 1, "connections": 1, "joined": 1, "open": 0}, result["open"])
        self.assertEqual(result["exits"], [{"net": "A", "at": [19.0, 15.0], "layer": "F.Cu", "width_mm": 0.3, "ok": True, "said": ""}])
        tracks, _vias = copper(board, "A")
        at_the_exit = [track for track in tracks if tuple(track.end) == (19.0, 15.0) or tuple(track.start) == (19.0, 15.0)]
        self.assertEqual(len(at_the_exit), 1)
        self.assertEqual(at_the_exit[0].width, 0.3)
        self.assertEqual(result["routed"][0]["ends"], ["P1.1", "exit:F.Cu@19,15"])
        for track in tracks:                                      # the centre line stays in the area, up to the exit
            self.assertTrue(AREA.buffer(1e-6).covers(LineString([track.start, track.end])))

    def test_an_exit_without_a_width_takes_the_nets_own(self):
        board = tiny_board([("P1", 12, 15, "A")], "own")
        result = lay(board, layers=["F.Cu"], exits=[{"net": "A", "at": [19.0, 15.0], "layer": "F.Cu"}])
        self.assertTrue(result["exits"][0]["ok"], result["exits"])
        self.assertEqual({track.width for track in copper(board, "A")[0]}, {0.2})

    def test_a_pad_outside_the_area_is_no_end(self):
        left = box(11.0, 11.0, 15.0, 19.0)                        # P2 lies outside
        board = two_pads()
        result = lay(board, keep_in=left, nets=["A"])
        self.assertEqual(result["totals"], {"nets": 1, "connections": 0, "joined": 0, "open": 0})
        self.assertEqual(copper(board, "A"), ([], []))
        board = two_pads()
        result = lay(board, keep_in=left, nets=["A"], layers=["F.Cu"], exits=[{"net": "A", "at": [15.0, 15.0], "layer": "F.Cu", "width_mm": 0.2}])
        self.assertEqual(result["totals"]["joined"], 1, result["open"])
        tracks, _vias = copper(board, "A")
        points = [tuple(point) for track in tracks for point in (track.start, track.end)]
        self.assertIn((15.0, 15.0), points)                         # to the exit ...
        self.assertLessEqual(max(point[0] for point in points), 15.0 + 1e-9)      # ... not to the pad beyond it
        self.assertTrue(2.7 - 1e-6 <= sum(track.length for track in tracks) <= 3.0 + 1e-6, as_rows(tracks))

    def test_a_net_may_only_pass_through(self):
        board = tiny_board([("P1", 12, 12, "B"), ("P2", 13, 12, "B")], "through")       # net A has no pad on this board ...
        board.add_track("A", "F.Cu", (10.8, 15.0), (11.0, 15.0), 0.2)                   # ... but copper that arrives at the area
        exits = [{"net": "A", "at": [11.0, 15.0], "layer": "F.Cu", "width_mm": 0.2},
                 {"net": "A", "at": [19.0, 15.0], "layer": "F.Cu", "width_mm": 0.2}]
        with self.assertRaises(ConfinedError):                    # a net without a pad is not one of the board's
            lay(board, layers=["F.Cu"], exits=exits)
        board = tiny_board([("P1", 12, 12, "B"), ("P2", 13, 12, "B"), ("P3", 15, 10.9, "A")], "through")     # its pad lies outside
        result = lay(board, layers=["F.Cu"], exits=exits, nets=["A"])
        self.assertEqual(result["totals"], {"nets": 1, "connections": 1, "joined": 1, "open": 0}, result["open"])
        self.assertEqual([row["ok"] for row in result["exits"]], [True, True])
        ends = {tuple(point) for track in copper(board, "A")[0] for point in (track.start, track.end)}
        self.assertTrue({(11.0, 15.0), (19.0, 15.0)} <= ends)

    def test_the_landing_of_an_exit_is_kept_free_for_its_net(self):
        """Two exits side by side on the edge, one pitch apart (width + clearance). Net B is laid first (it is the
        shorter) and starts level with the exit of net A: its way to its own exit may not sweep over the place where
        A has to land - it keeps a track's clearance from A's landing as from a pad, and A lands afterwards."""
        board = tiny_board([("P1", 17.0, 14.0, "A"), ("P3", 17.0, 15.0, "B")], "landing")
        exits = [{"net": "A", "at": [19.0, 15.0], "layer": "F.Cu", "width_mm": 0.2},
                 {"net": "B", "at": [19.0, 15.4], "layer": "F.Cu", "width_mm": 0.2}]
        result = lay(board, layers=["F.Cu"], exits=exits)
        self.assertEqual(result["totals"], {"nets": 2, "connections": 2, "joined": 2, "open": 0}, result["open"])
        self.assertEqual([row["ok"] for row in result["exits"]], [True, True], result["exits"])
        landing = Point(19.0, 15.0)
        for track in copper(board, "B")[0]:
            self.assertGreaterEqual(LineString([track.start, track.end]).distance(landing), 0.1 + 0.2 + 0.1 - 1e-6,
                                    (track.start, track.end))

    def test_an_exit_a_neighbour_walled_in_gets_a_second_chance(self):
        """Net B has its turn first (it is the shorter): its way from its pad down to its exit crosses the straight
        way of net A to the edge, and A's exit is walled in between B's track and the edge. The second chance takes
        B up, lays A straight to its exit, and B again - round the far end of A. Both are joined."""
        board = tiny_board([("P1", 15.0, 14.5, "A"), ("P3", 18.4, 13.5, "B")], "second")
        exits = [{"net": "A", "at": [19.0, 14.5], "layer": "F.Cu", "width_mm": 0.2},
                 {"net": "B", "at": [19.0, 15.5], "layer": "F.Cu", "width_mm": 0.2}]
        result = lay(board, layers=["F.Cu"], exits=exits)
        self.assertEqual(result["second_chance"], [{"net": "A", "took_up": "B", "kept": True, "open_before": 1, "open_after": 0}])
        self.assertEqual(result["totals"], {"nets": 2, "connections": 2, "joined": 2, "open": 0}, result["open"])
        self.assertEqual([row["ok"] for row in result["exits"]], [True, True], result["exits"])
        straight = copper(board, "A")[0]
        self.assertAlmostEqual(sum(track.length for track in straight), 4.0, delta=0.31)        # A: from its pad to the edge
        self.assertGreater(sum(track.length for track in copper(board, "B")[0]), 8.0)           # B: the long way round
        rows = {row["net"]: row for row in result["routed"]}                                     # the result is the board as it stands
        self.assertEqual({uuid_ for row in rows.values() for uuid_ in row["items"]},
                         {track.uuid for net in ("A", "B") for track in copper(board, net)[0]})

    def test_a_second_chance_that_helps_nobody_is_taken_back(self):
        """The same two nets in an area too narrow for B to pass round the far end of A: after B is taken up and A is
        laid, B has no way - one connection open as before. The board is the one before the second chance: B stands,
        A is open, and the result says what was tried. A net that copper of ANOTHER call hems gets no second chance."""
        board = tiny_board([("P1", 15.0, 14.5, "A"), ("P3", 18.4, 13.5, "B")], "second_back")
        exits = [{"net": "A", "at": [19.0, 14.5], "layer": "F.Cu", "width_mm": 0.2},
                 {"net": "B", "at": [19.0, 15.5], "layer": "F.Cu", "width_mm": 0.2}]
        result = lay(board, keep_in=box(14.4, 13.0, 19.0, 16.0), layers=["F.Cu"], exits=exits)
        self.assertEqual(result["second_chance"], [{"net": "A", "took_up": "B", "kept": False, "open_before": 1, "open_after": 1}])
        self.assertEqual(result["totals"], {"nets": 2, "connections": 2, "joined": 1, "open": 1})
        self.assertEqual({row["net"]: row["ok"] for row in result["exits"]}, {"A": False, "B": True})
        self.assertEqual(copper(board, "A"), ([], []))
        self.assertTrue(copper(board, "B")[0])
        self.assertEqual([row["net"] for row in result["open"]], ["A"])
        self.assertTrue({"net:B", "part:P3"} & set(result["open"][0]["hemmed_by"]), result["open"][0])      # B's track or B's pad
        walled = two_pads(wall=(13.0, 17.0), name="second_none")                                 # a wall this call did not lay
        self.assertEqual(lay(walled, keep_in=box(11.0, 13.2, 19.0, 16.8), layers=["F.Cu"])["second_chance"], [])

    def test_the_nets_that_wait_for_copper_can_be_asked(self):
        self.assertIs(confined_module.waits_for_copper, confined_module._waits_for_copper)      # public; the old name stays
        board = two_pads(name="waits")
        self.assertEqual(confined_module.waits_for_copper(board, ["F.Cu", "B.Cu"], None, {"nets": {}}, {"nets": {}}), {})
        plan = {"reference_layers": ["B.Cu"], "layers": [], "power_layer": None}
        said = confined_module.waits_for_copper(board, ["F.Cu", "B.Cu"], plan, {"nets": {}}, {"nets": {}, "ground_nets": ["A"]})
        self.assertEqual(list(said), ["A"])
        self.assertIn("ground plane of B.Cu", said["A"])

    def test_an_exit_on_the_edge_of_a_closed_polygon_is_reached_from_outside_it(self):
        """The board job between proven areas (A-104): the area is the whole board, a proven area is CLOSED on its
        layer, and a pin of it is an exit on its edge. The run to that exit ends on the edge - its centre line never
        enters the closed polygon, and away from the exit every track keeps half its width from it."""
        proven = box(16.0, 13.0, 19.0, 17.0)
        board = tiny_board([("P1", 12, 15, "A")], "between")
        exit_ = {"net": "A", "at": [16.0, 15.0], "layer": "F.Cu", "width_mm": 0.2}
        result = lay(board, layers=["F.Cu"], exits=[exit_], closed=[{"layer": "F.Cu", "polygon": proven}])
        self.assertEqual(result["totals"], {"nets": 1, "connections": 1, "joined": 1, "open": 0}, result["open"])
        self.assertEqual([row["ok"] for row in result["exits"]], [True], result["exits"])
        tracks, vias = copper(board, "A")
        self.assertEqual(vias, [])
        self.assertIn((16.0, 15.0), [tuple(point) for track in tracks for point in (track.start, track.end)])
        landing = Point(16.0, 15.0)
        for track in tracks:
            line = LineString([track.start, track.end])
            self.assertLessEqual(line.intersection(proven).length, 1e-6, (track.start, track.end))        # never INTO it
            away = line.difference(landing.buffer(0.1 + 0.05 + 0.15 + 0.05))      # half a width, the margin, the end room, a cell
            if not away.is_empty:
                self.assertGreaterEqual(away.distance(proven), track.width / 2.0 - 1e-6, (track.start, track.end))
        # the same polygon closed on the OTHER layer is nothing to F.Cu: the exit is met as on open ground
        board = tiny_board([("P1", 12, 15, "A")], "between")
        result = lay(board, layers=["F.Cu"], exits=[exit_], closed=[{"layer": "B.Cu", "polygon": proven}])
        self.assertEqual(result["totals"]["joined"], 1, result["open"])
        # ... and an exit that lies IN a closed polygon, not on its edge, is not reached: said, nothing laid into it
        board = tiny_board([("P1", 12, 15, "A")], "between")
        deep = {"net": "A", "at": [17.5, 15.0], "layer": "F.Cu", "width_mm": 0.2}
        result = lay(board, layers=["F.Cu"], exits=[deep], closed=[{"layer": "F.Cu", "polygon": proven}])
        self.assertEqual((result["totals"]["joined"], result["totals"]["open"]), (0, 1))
        self.assertEqual([row["ok"] for row in result["exits"]], [False])
        for track in copper(board, "A")[0]:
            self.assertGreaterEqual(LineString([track.start, track.end]).distance(proven), track.width / 2.0 - 1e-6)

    def test_what_is_not_well_formed_is_said(self):
        board = two_pads()
        for what, words in (({"keep_in": [[0, 0], [1, 1]]}, "keep_in"), ({"layers": ["In1.Cu"]}, "layers"),
                            ({"nets": ["NOPE"]}, "NOPE"), ({"exits": [{"net": "A", "at": [25.0, 15.0], "layer": "F.Cu"}]}, "off the area"),
                            ({"exits": [{"net": "A", "layer": "F.Cu"}]}, "exit 0"),
                            ({"closed": [{"layer": "X.Cu", "polygon": AREA}]}, "X.Cu"), ({"via_sites": [[1.0]]}, "via_sites")):
            with self.assertRaises(ConfinedError) as raised:
                lay(board, **what)
            self.assertIn(words, str(raised.exception), what)
        self.assertEqual((len(board.tracks), len(board.vias)), (0, 0))


class RipUpInAnArea(unittest.TestCase):
    """B-318 (switch V2-AREA-RIPUP): the rip-up inside an area - ONE MORE TRY of the proof (`ripping()`), never
    instead of the plain round: the hemming step is taken up once for all the connections it hems, they are laid first,
    the hemming step again; kept only where fewer connections of the steps it touched are open; the bound is work."""
    BOTH = f"{SWITCH},{confined_module.RIPUP}"
    EXITS = [{"net": "A", "at": [19.0, 14.5], "layer": "F.Cu", "width_mm": 0.2},
             {"net": "B", "at": [19.0, 15.5], "layer": "F.Cu", "width_mm": 0.2}]

    def rip_round(self, across, opens, kept=()):
        """`_rip_round` with the area's facts stood in for: `across` {net: [the nets across its way, nearest first]},
        `opens` the open nets, `kept` the attempts (numbered from 0) that close their nets.
        -> ([(the nets, the steps taken up)] in the order of the attempts, what `_rip_round` returned)"""
        steps = {name: ("signal", name) for name in "ABCDEFGHPQRSTUVW"}
        steps["X+"] = steps["X-"] = ("pair", {"p": "X+", "n": "X-"})
        tried = list("PQRSTUVW") + ["X+", "X-"] + list("ABCDEFGH")
        still = list(opens)
        attempts = []

        def rip_try(router, pours, area, nets, hemmers, steps_, order, rules, kelvin, via_cost):
            good = len(attempts) in kept
            attempts.append((list(nets), [list(names) for names in hemmers]))
            if good:
                for net in nets:
                    still.remove(net)
            return {"for": list(nets), "took_up": [list(names) for names in hemmers], "kept": good,
                    "open_before": len(nets), "open_after": 0 if good else len(nets)}
        with mock.patch.object(confined_module, "_across", side_effect=lambda router, area, net, laid_now, most: list(across.get(net, []))), \
                mock.patch.object(confined_module, "_open_of", side_effect=lambda router, area, nets: sum(1 for net in nets if net in still)), \
                mock.patch.object(confined_module, "_rip_try", side_effect=rip_try):
            done = confined_module._rip_round(None, None, None, tried, {}, steps, {}, {}, 24.0, 6)
        return attempts, done

    def test_a_row_asks_for_it_only_where_copper_of_this_round_hems_it(self):
        result = {"routed": [{"net": "P", "items": ["u1"]}, {"net": "Q", "items": []}],
                  "open": [{"net": "A", "reason": "end_boxed_in", "hemmed_by": ["net:P", "part:U1"]},
                           {"net": "B", "reason": "short_of_room", "hemmed_by": ["net:Q", "hole"]},       # Q laid nothing this round
                           {"net": "C", "reason": "ends_free_no_path", "hemmed_by": ["net:P"]},          # a wall of the round: asked
                           {"net": "D", "reason": "ends_free_no_path", "hemmed_by": ["part:U1"]},        # no net named: not by this row
                           {"net": "E", "reason": "not_tried", "hemmed_by": ["net:P"]},                  # the time limit left it: no class
                           {"net": "P", "reason": "short_of_room", "hemmed_by": ["net:P", "area"]}]}     # its own copper
        self.assertEqual(confined_module.asks_for_ripup(result), ["A: end_boxed_in behind P", "C: ends_free_no_path behind P"])
        self.assertEqual(confined_module.asks_for_ripup(None), [])
        self.assertEqual(confined_module.asks_for_ripup({}), [])

    def test_it_is_laid_only_inside_ripping_and_with_its_switch(self):
        self.assertFalse(confined_module.rip_in_a_try())
        with confined_module.ripping():
            with kept_less(confined_module.RIPUP, tried=SWITCH):
                self.assertFalse(improve.on(confined_module.RIPUP))
                self.assertFalse(confined_module.rip_in_a_try())            # the switch is off
            with mock.patch.dict(os.environ, {"PCBX_TRY": self.BOTH}):
                self.assertTrue(confined_module.rip_in_a_try())
        with mock.patch.dict(os.environ, {"PCBX_TRY": self.BOTH}):
            self.assertFalse(confined_module.rip_in_a_try())                # outside `ripping()` the round is the plain one
            board = tiny_board([("P1", 15.0, 14.5, "A"), ("P3", 18.4, 13.5, "B")], "rip_plain")
            self.assertNotIn("ripup", lay(board, layers=["F.Cu"], exits=self.EXITS))
            with confined_module.ripping():                                 # the second chance closes this scene: nothing asks
                board = tiny_board([("P1", 15.0, 14.5, "A"), ("P3", 18.4, 13.5, "B")], "rip_none")
                result = lay(board, layers=["F.Cu"], exits=self.EXITS)
        self.assertEqual(result["ripup"], [])
        self.assertEqual(result["totals"], {"nets": 2, "connections": 2, "joined": 2, "open": 0}, result["open"])

    def test_the_step_that_hems_most_has_its_turn_first_and_is_taken_up_once_for_all_it_hems(self):
        attempts, done = self.rip_round({"A": ["P"], "B": ["P", "Q"], "C": ["Q"], "D": ["P"]}, "ABCD", kept=(0, 1))
        self.assertEqual(attempts, [(["A", "B", "D"], [["P"]]), (["C"], [["Q"]])])
        self.assertEqual([(row["for"], row["took_up"], row["kept"]) for row in done],
                         [(["A", "B", "D"], [["P"]], True), (["C"], [["Q"]], True)])
        self.assertEqual(self.rip_round({}, "", ())[0], [])                 # nothing open: nothing is taken up
        self.assertEqual(self.rip_round({"A": []}, "A", ())[0], [])         # nothing of this round across its way: nothing either

    def test_where_the_first_alone_does_not_help_it_is_tried_once_more_with_what_hems_those_nets_next(self):
        attempts, done = self.rip_round({"A": ["P", "Q", "R", "S"], "B": ["P", "R"]}, "AB")
        self.assertEqual(attempts, [(["A", "B"], [["P"]]), (["A", "B"], [["P"], ["R"], ["Q"]])])     # R hems both, Q before S: three at most
        self.assertEqual([row["kept"] for row in done], [False, False])     # ... and no group is tried twice the same way

    def test_the_bound_is_work(self):
        across = {net: [hemmer] for net, hemmer in zip("ABCDEFGH", "PQRSTUVW")}      # eight groups, none of them helped
        attempts, done = self.rip_round(across, "ABCDEFGH")
        self.assertEqual((len(attempts), len(done)), (confined_module.RIP_TRIES, confined_module.RIP_TRIES))
        self.assertEqual(attempts[0], (["A"], [["P"]]))                      # among equals: the step laid first

    def test_a_pair_is_one_step(self):
        attempts, _done = self.rip_round({"A": ["X-"]}, "A")
        self.assertEqual(attempts, [(["A"], [["X+", "X-"]])])               # both lines go up together
        attempts, _done = self.rip_round({"X+": ["X-", "P"]}, ["X+"])
        self.assertEqual(attempts, [(["X+"], [["P"]])])                     # the other line of its own pair is no hemmer of it

    def test_an_attempt_that_helps_nobody_is_taken_back_and_copper_of_the_input_is_never_taken_up(self):
        """The scene of the second chance that helps nobody (an area too narrow for B to pass round the far end of A):
        the rip-up makes the same attempt once - B up, A laid, B again - and the board is the one before it."""
        with mock.patch.dict(os.environ, {"PCBX_TRY": self.BOTH}), confined_module.ripping():
            board = tiny_board([("P1", 15.0, 14.5, "A"), ("P3", 18.4, 13.5, "B")], "rip_back")
            result = lay(board, keep_in=box(14.4, 13.0, 19.0, 16.0), layers=["F.Cu"], exits=self.EXITS)
            walled = two_pads(wall=(13.0, 17.0), name="rip_input")          # a wall this call did not lay
            none = lay(walled, keep_in=box(11.0, 13.2, 19.0, 16.8), layers=["F.Cu"])
        self.assertEqual(result["ripup"], [{"for": ["A"], "took_up": [["B"]], "kept": False, "open_before": 1, "open_after": 1}])
        self.assertEqual(result["totals"], {"nets": 2, "connections": 2, "joined": 1, "open": 1})
        self.assertEqual(copper(board, "A"), ([], []))
        self.assertTrue(copper(board, "B")[0])
        self.assertEqual(none["ripup"], [])
        self.assertEqual(len(copper(walled, "WALL")[0]), 1)                 # the wall stands

    def test_two_connections_one_step_hems_are_laid_first_where_the_second_chance_gave_each_up(self):
        """MEASURED 2026-12-10 06:35 (derived in the night; the scene held, two readings of it did not): B has its turn
        first and walls the exits of A and of C; taken up for one of them and laid again it has no way round - one open
        before, one after: the second chance gives each up. Taken up ONCE for both, two connections are joined where
        one opens. The plain round's rows read `ends_free_no_path` - C's behind net B, A's behind the part P3 at its
        narrowest place: ONE row asks for the try, and the round's own reading (`_across`) takes both. After the kept
        attempt B is open and is tried against what now hems it - twice, kept neither time: the board stays."""
        pads = [("P1", 15.0, 14.5, "A"), ("P3", 18.4, 13.5, "B"), ("P5", 16.0, 15.3, "C")]
        exits = self.EXITS + [{"net": "C", "at": [19.0, 15.0], "layer": "F.Cu", "width_mm": 0.2}]
        plain = lay(tiny_board(pads, "rip_two_plain"), keep_in=box(14.4, 13.0, 19.0, 16.0), layers=["F.Cu"], exits=exits)
        self.assertEqual(plain["totals"], {"nets": 3, "connections": 3, "joined": 1, "open": 2}, plain["open"])
        self.assertEqual(sorted(row["net"] for row in plain["open"]), ["A", "C"])
        self.assertEqual([(row["net"], row["took_up"], row["kept"]) for row in plain["second_chance"]],
                         [("C", "B", False), ("A", "B", False)])
        self.assertEqual({row["net"]: (row["reason"], row["hemmed_by"]) for row in plain["open"]},
                         {"A": ("ends_free_no_path", ["part:P3"]), "C": ("ends_free_no_path", ["net:B"])})
        self.assertEqual(confined_module.asks_for_ripup(plain), ["C: ends_free_no_path behind B"])
        with mock.patch.dict(os.environ, {"PCBX_TRY": self.BOTH}), confined_module.ripping():
            board = tiny_board(pads, "rip_two")
            result = lay(board, keep_in=box(14.4, 13.0, 19.0, 16.0), layers=["F.Cu"], exits=exits)
        self.assertEqual([(sorted(row["for"]), row["took_up"], row["kept"], row["open_before"], row["open_after"])
                          for row in result["ripup"]],
                         [(["A", "C"], [["B"]], True, 2, 1),               # once for both: two joined, one opens
                          (["B"], [["C"]], False, 1, 1),                   # B against what hems it now: no gain, taken back
                          (["B"], [["C"], ["A"]], False, 1, 2)])           # ... and with the next step: worse, taken back
        self.assertEqual(result["totals"], {"nets": 3, "connections": 3, "joined": 2, "open": 1}, result["open"])
        self.assertEqual([row["net"] for row in result["open"]], ["B"])
        self.assertTrue(copper(board, "A")[0] and copper(board, "C")[0])


class TwoPadsOfOneNumber(unittest.TestCase):
    """B-322 (BUILDER-A's A-118 on pw_foc: U5's pin 2 outside an area and its tab, also numbered 2, in it). v1 holds a
    pad BY ITS NAME; the confined router holds the pads that are no ends here. A part with two pads of one number, one
    in the area and one outside: the one outside is held - the one inside is an end and is joined."""

    def twin_board(self, name: str = "twin") -> Board:
        """U5 at (15, 15) with TWO pads numbered 2 on net A - a tab at its place and a pin 4 mm above it, at (15, 11) -
        and P1.1 of net A at (12, 16)."""
        text = HEAD + """	(footprint "T:U" (layer "F.Cu") (uuid "00000000-0000-4000-8000-0000000000a0") (at 15 15)
		(property "Reference" "U5" (at 0 -1 0) (layer "F.Fab") (uuid "00000000-0000-4000-8000-0000000001a0") (effects (font (size 1 1) (thickness 0.15))))
		(property "Value" "U" (at 0 1 0) (layer "F.Fab") (uuid "00000000-0000-4000-8000-0000000002a0") (effects (font (size 1 1) (thickness 0.15))))
		(attr smd)
		(pad "2" smd rect (at 0 0) (size 1.2 1.2) (layers "F.Cu") (net 1 "A") (uuid "00000000-0000-4000-8000-0000000003a0"))
		(pad "2" smd rect (at 0 -4) (size 0.6 0.6) (layers "F.Cu") (net 1 "A") (uuid "00000000-0000-4000-8000-0000000003a1"))
	)
	(footprint "T:P" (layer "F.Cu") (uuid "00000000-0000-4000-8000-0000000000a2") (at 12 16)
		(property "Reference" "P1" (at 0 -1 0) (layer "F.Fab") (uuid "00000000-0000-4000-8000-0000000001a2") (effects (font (size 1 1) (thickness 0.15))))
		(property "Value" "P" (at 0 1 0) (layer "F.Fab") (uuid "00000000-0000-4000-8000-0000000002a2") (effects (font (size 1 1) (thickness 0.15))))
		(attr smd)
		(pad "1" smd rect (at 0 0) (size 0.6 0.6) (layers "F.Cu") (net 1 "A") (uuid "00000000-0000-4000-8000-0000000003a2"))
	)
	(gr_rect (start 10 10) (end 20 20) (stroke (width 0.1) (type solid)) (fill no) (layer "Edge.Cuts") (uuid "00000000-0000-4000-8000-000000000999"))
)
"""
        folder = TMP / f"{name}_{uuid.uuid4().hex[:6]}"
        folder.mkdir(parents=True)
        path = folder / "twin.kicad_pcb"
        path.write_text(text, encoding="utf-8")
        board = Board.load(path)
        board.seed_uuids(0)
        return board

    def test_the_pad_in_the_area_stays_an_end_and_its_twin_outside_gets_nothing(self):
        area = box(11.0, 13.0, 19.0, 19.0)                                  # the tab and P1.1 in it, the pin at y = 11 outside
        board = self.twin_board()
        twins = [pad for pad in board.fp("U5").pads if pad.name == "U5.2"]
        self.assertEqual(len(twins), 2)
        result = lay(board, keep_in=area, layers=["F.Cu"])
        self.assertEqual(result["totals"], {"nets": 1, "connections": 1, "joined": 1, "open": 0}, result["open"])
        tracks, vias = copper(board, "A")
        self.assertTrue(tracks)
        self.assertEqual(vias, [])
        for track in tracks:                                                # the copper stays in the area ...
            self.assertTrue(area.buffer(1e-6).covers(LineString([track.start, track.end]).buffer(track.width / 2.0)))
        pin = next(pad for pad in twins if pad.pos[1] < 13.0)
        tab = next(pad for pad in twins if pad.pos[1] > 13.0)
        ends = [Point(end) for track in tracks for end in (track.start, track.end)]
        self.assertTrue(any(tab.polygon().buffer(1e-6).covers(end) for end in ends))       # ... it ends on the tab ...
        self.assertTrue(all(pin.polygon().distance(end) > 0.5 for end in ends))            # ... and nothing comes to the pin

    def test_with_both_pads_outside_the_number_is_no_end(self):
        """The other way round, as before: an area that holds neither pad of that number has one end of the net and
        nothing to join."""
        area = box(11.0, 15.5, 13.5, 19.0)                                  # P1.1 alone
        board = self.twin_board("twin_out")
        result = lay(board, keep_in=area, layers=["F.Cu"])
        self.assertEqual((result["totals"]["connections"], result["totals"]["joined"]), (0, 0))
        self.assertEqual(copper(board, "A"), ([], []))


class TheCall(unittest.TestCase):
    def test_apply_false_leaves_the_board_as_it_was_and_the_same_input_gives_the_same_copper(self):
        results = []
        for apply in (True, True, False):
            board = two_pads(wall=(13.0, 17.0))
            before = board.dumps()
            result = lay(board, keep_in=box(11.0, 12.8, 19.0, 19.2), layers=["F.Cu"], apply=apply)
            results.append([(row["net"], row["tracks"], row["vias"], row["laid_mm"]) for row in result["routed"]])
            if apply:
                self.assertNotEqual(board.dumps(), before)
            else:
                self.assertEqual(board.dumps(), before)             # byte for byte
        self.assertEqual(results[0], results[1])
        self.assertEqual(results[0], results[2])
        self.assertTrue(results[0][0][1])

    def test_the_time_limit_leaves_what_it_did_not_reach_not_tried(self):
        board = two_pads()
        result = lay(board, time_limit_s=0.0)
        self.assertEqual(result["totals"], {"nets": 1, "connections": 1, "joined": 0, "open": 1})
        self.assertEqual([(row["reason"], row["hemmed_by"]) for row in result["open"]], [("not_tried", [])])
        self.assertEqual(copper(board, "A"), ([], []))

    def test_with_the_switch_off_the_call_refuses(self):
        """Off = not named in PCBX_TRY and not kept in knowledge/improvements.yaml (after the move it IS kept there:
        the test reads a file of its own in which nothing is kept)."""
        from pcbx import improve
        board = two_pads()
        nothing_kept = TMP / "improvements_nothing_kept.yaml"
        nothing_kept.parent.mkdir(parents=True, exist_ok=True)
        nothing_kept.write_text("kept: []\nreverted: []\noverrides: {}\n", encoding="utf-8")
        file_before = os.environ.get(improve.ENV_FILE)
        os.environ["PCBX_TRY"] = ""
        os.environ[improve.ENV_FILE] = str(nothing_kept)
        try:
            with self.assertRaises(SwitchOff):
                lay(board)
        finally:
            os.environ["PCBX_TRY"] = SWITCH
            if file_before is None:
                os.environ.pop(improve.ENV_FILE, None)
            else:
                os.environ[improve.ENV_FILE] = file_before
        self.assertEqual(copper(board, "A"), ([], []))

    def test_every_number_is_a_declared_parameter_with_its_reason(self):
        from pcbx import params
        context = params.Context()
        keys = ("confined.edge_cells", "confined.end_cells", "confined.via_cost", "confined.hemmed_max",
                "confined.tie_step_cells", "confined.tie_tries")
        records = [params.resolve(key, context) for key in keys]
        self.assertEqual(params.problems(records), [])
        self.assertEqual([record.origin for record in records], ["assumed"] * 6)
        board = two_pads()
        context = params.Context(owner={"confined.hemmed_max": 1})
        confined(board, Rules(board, None, None), {"nets": {}}, {"nets": {}}, None, keep_in=AREA, context=context)
        self.assertEqual(sorted(record.key for record in context.records()), sorted(keys))


class TheExactCheck(unittest.TestCase):
    """The guard of Router.guards on its own: the pieces a search proposes, before anything is written."""

    def setUp(self):
        self.board = two_pads()
        self.router = confined_module._Router(self.board, Rules(self.board, None, None), {"nets": {}}, None)
        index = self.router.fields.layer_index
        exits = {"A": [confined_module._Exit("A", (19.0, 13.0), "F.Cu", 0.2)]}
        self.area = confined_module._Area(self.router, AREA, ["F.Cu"], [(index["F.Cu"], box(14.0, 16.0, 16.0, 18.0))],
                                          [(13.0, 13.0)], exits, 1, 3)
        self.area.nets = {"A"}
        self.guard = confined_module._Edge(self.area)

    def track(self, start, end, width=0.2, layer="F.Cu"):
        return {"kind": "track", "net": "A", "layer": layer, "start": start, "end": end, "width": width}

    def via(self, at, size=0.6):
        return {"kind": "via", "net": "A", "at": at, "size": size, "drill": 0.3, "layers": ("F.Cu", "B.Cu")}

    def test_what_stays_in_the_area_is_no_problem(self):
        fine = [self.track((12.0, 15.0), (18.0, 15.0)), self.track((11.1, 12.0), (18.9, 12.0)), self.via((13.0, 13.0)),
                self.track((18.0, 13.0), (19.0, 13.0)),              # the run to the exit ends ON the edge
                self.track((12.0, 15.0), (12.0, 15.0 + 1e-3))]
        self.assertEqual(self.guard.problems("A", fine), [])
        self.assertEqual(self.guard.problems("B", [self.track((12.0, 15.0), (25.0, 15.0))]), [])     # not a net of this routing

    def test_what_leaves_it_is_a_problem_at_that_place(self):
        pieces = [self.track((12.0, 12.0), (19.5, 12.0)),           # over the edge
                  self.track((11.05, 12.0), (11.05, 14.0)),         # its centre line in the area, its copper not
                  self.track((12.0, 17.0), (17.0, 17.0)),           # through the closed polygon
                  self.track((13.0, 15.95), (17.0, 15.95)),         # beside it, nearer than half its width
                  self.track((12.0, 13.0), (13.0, 13.0), layer="B.Cu"),
                  self.via((18.9, 12.0)),                           # its land over the edge
                  self.via((14.0, 13.0)),                           # no site
                  self.track((18.0, 15.0), (19.0, 15.0))]           # to the edge where no exit is
        problems = self.guard.problems("A", pieces)
        self.assertEqual([(problem["index"], problem["type"]) for problem in problems],
                         [(0, "area_edge"), (1, "area_edge"), (2, "area_closed"), (3, "area_closed"), (4, "area_layer"),
                          (5, "area_edge"), (6, "area_via_site"), (7, "area_edge")])
        for problem in problems:                                  # what Router.connect reads of a problem
            self.assertEqual(len(problem["at"]), 2)
            self.assertGreater(problem["close"], 0.0)
            self.assertIsInstance(problem["value"] + problem["limit"], float)
            self.assertTrue(problem["other"])
        self.assertGreaterEqual(problems[0]["at"][0], 18.9 - 1e-6)  # where it leaves

    def test_the_masks_of_the_search_keep_one_cell_more(self):
        grid = self.router.grid
        free = self.router.fields.passable("A", 0.1, 0.2)
        confined_module._confine_fields(self.router, self.area)
        held = self.router.fields.passable("A", 0.1, 0.2)
        front, back = self.router.fields.layer_index["F.Cu"], self.router.fields.layer_index["B.Cu"]

        def cell(x, y, layer=front):
            ix, iy = grid.cell(x, y)
            return int(free[layer, iy, ix]), int(held[layer, iy, ix])
        self.assertEqual(cell(11.15, 17.0), (1, 1))                # half a width and one cell from the edge: open
        self.assertEqual(cell(11.10, 17.0), (1, 0))                # nearer: closed for this net
        self.assertEqual(cell(15.0, 15.85), (1, 1))                # beside the closed polygon, the same
        self.assertEqual(cell(15.0, 15.90), (1, 0))
        self.assertEqual(cell(15.0, 17.0), (1, 0))                 # in it
        self.assertEqual(cell(15.0, 15.0, back), (1, 0))           # a layer that is not the area's
        self.assertEqual(cell(18.95, 13.0), (1, 1))                # the band along the edge is open round the exit ...
        self.assertEqual(cell(18.95, 14.0), (1, 0))                # ... and nowhere else
        other = self.router.fields.passable("B", 0.1, 0.2)         # a net that is not laid here sees the board as it is
        ix, iy = grid.cell(11.10, 17.0)
        self.assertEqual(int(other[front, iy, ix]), 1)
        vias = self.router.fields.via_ok("A", 0.6, 0.3, 0.2)
        self.assertEqual(int(vias.sum()), 1)                       # the one site
        ix, iy = grid.cell(13.0, 13.0)
        self.assertEqual(int(vias[iy, ix]), 1)


class PourOnOnePad(unittest.TestCase):
    """A pour that hangs on ONE pad of its net: once that pad has a track KiCad no longer counts its thermal spokes
    (`starved_thermal`, measured on synth_led_2layer) - the pour is tied to the net a second time by a via on the
    net's own track."""

    def board(self, name: str) -> Board:
        """Net A: a through-hole pad at (12, 15), a surface pad at (18, 15), and a pour on B.Cu over the whole board -
        only the through-hole pad has copper there."""
        folder = TMP / f"{name}_{uuid.uuid4().hex[:6]}"
        folder.mkdir(parents=True)
        words = HEAD + """	(footprint "T:H" (layer "F.Cu") (uuid "00000000-0000-4000-8000-000000000010") (at 12 15)
		(property "Reference" "P1" (at 0 -2 0) (layer "F.Fab") (uuid "00000000-0000-4000-8000-000000000011") (effects (font (size 1 1) (thickness 0.15))))
		(property "Value" "P" (at 0 2 0) (layer "F.Fab") (uuid "00000000-0000-4000-8000-000000000012") (effects (font (size 1 1) (thickness 0.15))))
		(attr through_hole)
		(pad "1" thru_hole circle (at 0 0) (size 1.2 1.2) (drill 0.6) (layers "*.Cu" "*.Mask") (net 1 "A") (uuid "00000000-0000-4000-8000-000000000013"))
	)
	(footprint "T:P" (layer "F.Cu") (uuid "00000000-0000-4000-8000-000000000020") (at 18 15)
		(property "Reference" "P2" (at 0 -1 0) (layer "F.Fab") (uuid "00000000-0000-4000-8000-000000000021") (effects (font (size 1 1) (thickness 0.15))))
		(property "Value" "P" (at 0 1 0) (layer "F.Fab") (uuid "00000000-0000-4000-8000-000000000022") (effects (font (size 1 1) (thickness 0.15))))
		(attr smd)
		(pad "1" smd rect (at 0 0) (size 0.6 0.6) (layers "F.Cu") (net 1 "A") (uuid "00000000-0000-4000-8000-000000000023"))
	)
	(gr_rect (start 10 10) (end 20 20) (stroke (width 0.1) (type solid)) (fill no) (layer "Edge.Cuts") (uuid "00000000-0000-4000-8000-000000000999"))
)
"""
        path = folder / "pour.kicad_pcb"
        path.write_text(words, encoding="utf-8")
        board = Board.load(path)
        board.seed_uuids(0)
        board.add_zone("A", ["B.Cu"], [(10.5, 10.5), (19.5, 10.5), (19.5, 19.5), (10.5, 19.5)])      # thermal spokes: KiCad's default
        return board

    def test_the_pour_gets_a_second_tie_where_its_one_pad_got_a_track(self):
        board = self.board("tie")
        result = lay(board, nets=["A"])
        self.assertEqual(result["totals"], {"nets": 1, "connections": 1, "joined": 1, "open": 0})
        tracks, vias = copper(board, "A")
        self.assertEqual(len(vias), 1, result["pours_tied"])
        self.assertEqual(len(result["pours_tied"]), 1)
        row = result["pours_tied"][0]
        self.assertEqual((row["pad"], row["net"], row["layer"], row["tied"]), ("P1.1", "A", "B.Cu", True))
        self.assertEqual(row["via"], [vias[0].x, vias[0].y])
        self.assertIn("starved_thermal", row["said"])
        # the via stands on the net's own track, clear of the pad's hole (0.25 mm hole to hole), as near to the pad as that allows
        self.assertTrue(any(LineString([track.start, track.end]).distance(Point(vias[0].x, vias[0].y)) <= 1e-6 for track in tracks))
        apart = math.hypot(vias[0].x - 12.0, vias[0].y - 15.0)
        self.assertGreaterEqual(apart, 0.3 + 0.15 + 0.25 - 1e-6)
        self.assertLessEqual(apart, 0.3 + 0.15 + 0.25 + 0.2 + 1e-6)
        self.assertIn(vias[0].uuid, result["routed"][0]["items"])                 # it is copper of the net like any other
        again = self.board("again")                                               # the same input, the same copper
        lay(again, nets=["A"])
        self.assertEqual(as_rows(copper(again, "A")[0]), as_rows(tracks))
        self.assertEqual([(via.x, via.y) for via in copper(again, "A")[1]], [(vias[0].x, vias[0].y)])

    def test_a_pad_without_a_track_and_a_board_that_is_only_tried_keep_what_they_have(self):
        board = self.board("alone")
        result = lay(board, nets=["A"], keep_in=box(10.6, 13.0, 14.0, 17.0))      # the surface pad is outside: nothing to join
        self.assertEqual((result["totals"]["connections"], result["pours_tied"], len(board.vias)), (0, [], 0))
        board = self.board("tried")
        before = board.dumps()
        result = lay(board, nets=["A"], apply=False)
        self.assertEqual((result["pours_tied"][0]["tied"], board.dumps()), (True, before))


@unittest.skipIf(QUICK, "slow: the rules of synth_led_2layer are derived and KiCad's DRC judges the result")
class OnABoard(unittest.TestCase):
    """The left 60 % of synth_led_2layer routed in itself, with the rules pcbx derives for the board: every net with
    two ends there, and three nets that go on to the right leave through an exit 0.3 mm inside the cut."""
    LEAVING = (("GND", "J1.2", 95.0), ("MID", "R2.2", 96.0), ("Net-(D1-A)", "R1.2", 88.0))      # net, a pad of it in the area, y of its exit

    @classmethod
    def setUpClass(cls):
        from pcbx import classify, kicad, layerplan
        from pcbx import rules as rules_module
        from pcbx.project import Project
        from pcbx.rules import currents as currents_module
        cls.kicad = kicad
        folder = TMP / "led"
        folder.mkdir(parents=True)
        (folder / ".pcbx_run").write_text("the run folder of a test\n", encoding="utf-8")      # pcbx.rules.emit writes into a COPY only
        source = Project.open(ROOT / "bench" / "boards" / "synth_led_2layer" / "route" / "synth_led_2layer.kicad_pro")
        cls.project = source.copy_to(folder / "work")
        cls.board = cls.project.board()
        cls.board.seed_uuids(0)
        cls.classes = classify.classify_nets(cls.project)
        cls.plan = layerplan.plan(cls.project, cls.classes)
        amps = currents_module.estimate(cls.project, cls.classes)
        cls.rules = rules_module.derive(cls.project, cls.classes, amps, plan=cls.plan)
        rules_module.emit(cls.project, cls.rules)
        in_force = Project.open(cls.project.pcb_path)
        cls.design = Rules(cls.board, in_force.pro, in_force.dru)
        minx, miny, maxx, maxy = cls.board.outline.bounds
        cls.cut = round(minx + 0.6 * (maxx - minx), 2)
        cls.area = box(minx, miny, cls.cut, maxy)
        cls.exits = [{"net": net, "at": [round(cls.cut - 0.3, 2), y], "layer": cls.board.pad(pad).copper_layers[0], "width_mm": None}
                     for net, pad, y in cls.LEAVING]
        cls.before = (len(cls.board.tracks), len(cls.board.vias))
        cls.result = confined(cls.board, cls.design, cls.rules, cls.classes, cls.plan, keep_in=cls.area, exits=cls.exits)
        cls.folder = folder

    def test_the_count_adds_up_and_every_open_connection_has_its_row(self):
        totals = self.result["totals"]
        self.assertGreaterEqual(totals["connections"], 6, self.result["nets"])          # +9V alone has three in the area
        self.assertEqual(totals["joined"] + totals["open"], totals["connections"])
        self.assertEqual(totals["connections"], sum(row["connections"] for row in self.result["nets"].values()))
        self.assertGreaterEqual(totals["joined"], 0.8 * totals["connections"], self.result["open"])
        self.assertEqual(len(self.result["open"]), totals["open"])
        classes = set(knowledge.load().recovery["blocker_classes"]) | {"not_tried"}
        for row in self.result["open"]:
            self.assertIn(row["reason"], classes, row)
            self.assertTrue(row["said"], row)
        self.assertEqual(self.result["skipped"], [])
        self.assertEqual(self.result["nets"]["+9V"]["open"], 0, self.result["open"])

    def test_the_exits_are_reached_on_their_points(self):
        self.assertEqual([(row["net"], row["ok"]) for row in self.result["exits"]],
                         sorted((entry["net"], True) for entry in self.exits), self.result["exits"])
        for entry in self.exits:
            ends = [tuple(point) for track in self.board.tracks if track.net == entry["net"] and track.layer == entry["layer"]
                    for point in (track.start, track.end)]
            self.assertIn(tuple(entry["at"]), ends, entry)

    def test_nothing_laid_stands_outside_the_area(self):
        new_tracks = self.board.tracks[self.before[0]:]
        new_vias = self.board.vias[self.before[1]:]
        self.assertTrue(new_tracks)
        wide = self.area.buffer(0.05 + 1e-6)                      # a centre line: in the area, or within a cell of it at an end
        for track in new_tracks:
            self.assertTrue(wide.covers(LineString([track.start, track.end])), (track.net, track.start, track.end))
        for via in new_vias:
            self.assertTrue(self.area.buffer(1e-6).covers(Point(via.x, via.y).buffer(via.size / 2.0)), (via.net, via.x, via.y))
        laid = {uuid_ for row in self.result["routed"] for uuid_ in row["items"]}
        self.assertEqual(laid, {item.uuid for item in list(new_tracks) + list(new_vias)})

    def test_kicad_finds_no_error_the_input_does_not_have(self):
        kicad = self.kicad

        def judged(path: Path, label: str) -> dict:
            folder = self.folder / f"judge_{label}"
            folder.mkdir(parents=True, exist_ok=True)
            kicad.copy_project_context(self.project.dir, folder, self.project.name, self.project.name)
            filled = folder / f"{self.project.name}.kicad_pcb"
            kicad.refill_zones(path, filled)
            return kicad.drc_summary(kicad.drc(filled, parity=False))
        first = judged(self.project.pcb_path, "input")
        laid = self.folder / "laid" / f"{self.project.name}.kicad_pcb"
        laid.parent.mkdir(parents=True, exist_ok=True)
        self.board.save(laid)
        # KiCad fills under the rules of the project beside the board it loads: the laid board gets the input's rules
        kicad.copy_project_context(self.project.dir, laid.parent, self.project.name, self.project.name, with_schematic=False)
        second = judged(laid, "laid")
        for kind, count in second["errors_by_type"].items():
            self.assertLessEqual(count, first["errors_by_type"].get(kind, 0), (kind, second["errors_by_type"]))
        self.assertLess(second["unconnected"], first["unconnected"])


if __name__ == "__main__":
    unittest.main()
