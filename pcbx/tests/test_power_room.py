"""
B-202 / B-304 - how much room copper of a net has on a layer, and where it is missing (pcbx.power.room).

  * `capacity` is v1's `Fields.passable` for every width at once: capacity >= half is exactly passable(half), cell
    by cell, for copper, holes, the edge - the two can never drift apart;
  * `throat` is the cut of a connection without a way: the narrowest place of the WIDEST way between its two pieces,
    the room there, what is needed, and what stands on both sides - a part where a pad does, a net where a track
    does, the area's own bound where that is the nearer one; a way that fits is said to be open;
  * `around` names what stands round a place, nearest first.

No KiCad: tiny boards, KiCad's default rules (track 0.2 mm, clearance 0.2 mm, 0.5 mm to the edge).
"""
import shutil
import unittest
import uuid
from pathlib import Path

import numpy as np

from pcbx.board import Board
from pcbx.designrules import Rules
from pcbx.power.room import around, capacity, throat
from pcbx.route.grid import Fields

ROOT = Path(__file__).resolve().parents[2]
TMP = ROOT / "tmp" / "builder" / f"test_room_{uuid.uuid4().hex[:8]}"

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
"""
NETS = {"A": 1, "WALL": 2, "B": 3}


def tearDownModule():
    shutil.rmtree(TMP, ignore_errors=True)


def tiny_board(pads, name: str = "tiny") -> Board:
    """A 10 x 10 mm two-layer board (corners 10, 10 and 20, 20), one 0.6 mm SMD pad on F.Cu per (ref, x, y, net)."""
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


def gap_board(gap: float):
    """Net A has a pad at (12, 15) and one at (18, 15); a track of WALL comes down to the middle from above and one of
    net B up from below - `gap` mm lie between the copper of the two at x = 15."""
    board = tiny_board([("P1", 12, 15, "A"), ("P2", 18, 15, "A")], "gap")
    board.add_track("WALL", "F.Cu", (15.0, 10.8), (15.0, 15.0 - gap / 2.0 - 0.1), 0.2)
    board.add_track("B", "F.Cu", (15.0, 15.0 + gap / 2.0 + 0.1), (15.0, 19.2), 0.2)
    fields = Fields(board, Rules(board, None, None))
    return board, fields


def cells_of(fields, x0: float, x1: float, y: float = 15.0):
    grid = fields.grid
    return [(grid.cell(x, y)[1], grid.cell(x, y)[0]) for x in np.arange(x0, x1 + 1e-9, grid.step)]


class Capacity(unittest.TestCase):
    def test_it_is_passable_for_every_width_at_once(self):
        board = tiny_board([("P1", 12, 15, "A"), ("P2", 15, 15, "B"), ("P3", 17, 13, "A")], "capacity")
        board.add_track("WALL", "F.Cu", (11.0, 12.0), (16.0, 12.0), 0.2)
        board.add_via("B", (17.0, 17.0), 0.6, 0.3)
        fields = Fields(board, Rules(board, None, None))
        for name in ("F.Cu", "B.Cu"):
            layer = fields.layer_index[name]
            for net in ("A", "B", "NOBODY"):
                room = capacity(fields, net, layer, 0.2)
                self.assertEqual(room.shape, fields.grid.shape)
                for half in (0.05, 0.1, 0.2, 0.35, 0.6):
                    free = fields.passable(net, half, 0.2)[layer] == 1
                    same = (room >= half - 1e-6) == free
                    self.assertTrue(bool(same.all()), (name, net, half, int((~same).sum())))
        room = capacity(fields, "A", fields.layer_index["F.Cu"], 0.2)
        ix, iy = fields.grid.cell(14.4, 15.0)                      # 0.3 mm from the pad of net B: 0.1 mm of half width
        self.assertAlmostEqual(float(room[iy, ix]), 0.1, places=4)
        ix, iy = fields.grid.cell(15.0, 15.0)                      # in that pad: nothing fits
        self.assertLess(float(room[iy, ix]), 0.0)
        ix, iy = fields.grid.cell(9.9, 15.0)                       # outside the board: no cell
        self.assertEqual(float(room[iy, ix]), float("-inf"))
        ix, iy = fields.grid.cell(12.0, 17.5)                      # open ground: as far as the fields see, less the clearance
        self.assertAlmostEqual(float(room[iy, ix]), fields.reach - 0.2, places=4)


class Throat(unittest.TestCase):
    def test_a_gap_that_is_too_narrow(self):
        board, fields = gap_board(0.4)
        layer = fields.layer_index["F.Cu"]
        cut = throat(fields, board, "A", layer, 0.2, 0.1, cells_of(fields, 11.75, 12.25), cells_of(fields, 17.75, 18.25))
        self.assertEqual((cut["layer"], cut["open"]), ("F.Cu", False))
        self.assertAlmostEqual(cut["at"][0], 15.0, delta=0.051)
        self.assertAlmostEqual(cut["at"][1], 15.0, delta=0.051)
        self.assertAlmostEqual(cut["room_mm"], 0.4, delta=0.02)    # what lies between the two coppers
        self.assertEqual(cut["needed_mm"], 0.6)                    # 0.2 mm of track, 0.2 mm on each side
        self.assertAlmostEqual(cut["missing_mm"], 0.2, delta=0.02)
        self.assertEqual(sorted(cut["between"]), ["net:B", "net:WALL"])

    def test_a_gap_that_fits_is_open_and_a_wall_leaves_no_room(self):
        board, fields = gap_board(0.8)
        layer = fields.layer_index["F.Cu"]
        cut = throat(fields, board, "A", layer, 0.2, 0.1, cells_of(fields, 11.75, 12.25), cells_of(fields, 17.75, 18.25))
        self.assertTrue(cut["open"])
        self.assertGreaterEqual(cut["room_mm"], 0.6)
        self.assertEqual(cut["missing_mm"], 0.0)
        board, fields = gap_board(0.4)
        # a wall from edge to edge (one that only closed the gap would leave the way round its ends, between its copper
        # and the edge: half a width of exactly 0 fits there, and the cut is said THERE with 0.4 mm of room - measured)
        board.add_track("WALL", "F.Cu", (15.0, 10.0), (15.0, 20.0), 0.2)
        fields = Fields(board, Rules(board, None, None))
        cut = throat(fields, board, "A", layer, 0.2, 0.1, cells_of(fields, 11.75, 12.25), cells_of(fields, 17.75, 18.25))
        self.assertEqual((cut["open"], cut["room_mm"], cut["needed_mm"]), (False, 0.0, 0.6))
        self.assertIn("net:WALL", cut["between"])
        self.assertIsNone(throat(fields, board, "A", layer, 0.2, 0.1, [], cells_of(fields, 17.75, 18.25)))

    def test_a_bound_that_is_handed_in_is_named_where_it_is_the_nearer_one(self):
        board, fields = gap_board(0.8)
        layer = fields.layer_index["F.Cu"]
        grid = fields.grid
        limit = np.full(grid.shape, np.inf, dtype=np.float32)
        ix, _iy = grid.cell(15.0, 15.0)
        limit[:, ix - 2:ix + 3] = 0.05                             # an area that is 0.05 mm of half width wide there
        cut = throat(fields, board, "A", layer, 0.2, 0.1, cells_of(fields, 11.75, 12.25), cells_of(fields, 17.75, 18.25),
                     limit=limit, limit_name="area")
        self.assertEqual((cut["open"], cut["between"][0]), (False, "area"))
        self.assertAlmostEqual(cut["room_mm"], 0.5, delta=0.02)    # 2 x (0.05 + 0.2)
        limit[:, ix] = -np.inf                                     # ... and one that has no cell there at all: no way
        self.assertIsNone(throat(fields, board, "A", layer, 0.2, 0.1, cells_of(fields, 11.75, 12.25), cells_of(fields, 17.75, 18.25),
                                 limit=limit))


class Around(unittest.TestCase):
    def test_a_part_where_a_pad_stands_a_net_where_a_track_does(self):
        board = tiny_board([("P1", 12, 15, "A"), ("Q7", 15.0, 14.4, "B")], "around")
        board.add_track("WALL", "F.Cu", (14.0, 16.0), (16.0, 16.0), 0.2)
        fields = Fields(board, Rules(board, None, None))
        layer = fields.layer_index["F.Cu"]
        ix, iy = fields.grid.cell(15.0, 15.2)
        self.assertEqual(around(fields, board, "A", layer, (iy, ix), 0.75), ["part:Q7", "net:WALL"])     # 0.5 mm and 0.7 mm away
        self.assertEqual(around(fields, board, "A", layer, (iy, ix), 0.55), ["part:Q7"])
        self.assertEqual(around(fields, board, "B", layer, (iy, ix), 0.75), ["net:WALL"])                # its own pad is nothing in its way
        ix, iy = fields.grid.cell(10.3, 17.5)
        self.assertEqual(around(fields, board, "A", layer, (iy, ix), 0.5), ["edge"])
        ix, iy = fields.grid.cell(13.0, 18.0)
        self.assertEqual(around(fields, board, "A", layer, (iy, ix), 0.5), [])

    def test_the_edge_is_named_by_its_own_clearance(self):
        """A place between a pad and the board's edge: the pad's copper stands 0.25 mm off, the edge 0.55 mm - further
        than copper reaches for a 0.2 mm track (0.35 mm), but the edge keeps 0.5 mm where copper keeps 0.2: both
        bound a conductor there, and a cut that named the pad alone would send the nudge to the wrong side
        (BUILDER-A's finding of 2026-12-07)."""
        board = tiny_board([("P1", 12, 15, "A"), ("Q7", 15.0, 11.1, "B")], "edge")
        fields = Fields(board, Rules(board, None, None))
        self.assertEqual(float(fields.edge_clearance), 0.5)
        layer = fields.layer_index["F.Cu"]
        ix, iy = fields.grid.cell(15.0, 10.55)
        self.assertEqual(around(fields, board, "A", layer, (iy, ix), 0.35), ["part:Q7"])                   # one reach for all: no edge
        # each limit by its own bound: the edge leaves 0.55 - 0.5 = 0.05 mm of half width there, as the pad does
        self.assertEqual(around(fields, board, "A", layer, (iy, ix), 0.35, clearance=0.2, within=0.1), ["part:Q7", "edge"])
        self.assertEqual(around(fields, board, "A", layer, (iy, ix), 0.35, clearance=0.2, within=0.0), ["part:Q7"])
        ix, iy = fields.grid.cell(15.0, 15.0)                      # in the middle of the board nothing changes
        self.assertEqual(around(fields, board, "A", layer, (iy, ix), 0.35, clearance=0.2, within=0.1), [])


if __name__ == "__main__":
    unittest.main()
