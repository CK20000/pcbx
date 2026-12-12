"""
WHAT WAITS FOR A VIA IS READ INSIDE THE AREA (task A-107; pcbx.area.prove._waits_for_a_via, _joined_inside; the
CHECKER's ruling of 2026-12-09 on esc_sense_amp's C24.2). Without KiCad: small boards written WITH their fills, read
by pcbx's own board - nothing here is a stand-in.

A pad of a net that lives on a plane has its way where the copper it hangs on INSIDE THE AREA holds a via that
stands in the area, a plated through-hole pad, or the fill of the net's own plane that runs on beyond the area:

  * a pad with no track on a pour island: the island without a via is no way (K-015); the same island WITH a via in
    it, inside the area, serves every pad on it - KiCad's own connectivity, pad - fill - via (v1's choice for a pad
    that hangs on a pour: no stub is laid on top of a pour);
  * THE CONDITION: the fill that joins the pad and the via is taken inside the area. An island that leaves the area
    and comes back in to its via joins the two only round OUTSIDE - the board-level job's own tracks can cut that
    way - and serves nobody, although the board's own tracing calls it one piece; a via on the island beyond the
    area's edge serves nobody either;
  * two islands inside the area that a track joins round outside: the island with the via serves its pad, the other
    pad waits - one answer for the pads of one piece INSIDE the area, not of the whole board's piece;
  * a track to a via inside the area is a way as ever, a stub alone is none; a plated pad on the island is a way
    where it stands in the area's piece, not round outside;
  * the plane's own fill under the pad (a layer the plan gives the net) is a way where the piece runs on beyond the
    area, cut to the area or not - a plane is the board's.
"""
import tempfile
import unittest
from pathlib import Path

from pcbx.area import Area
from pcbx.area import prove as prove_module
from pcbx.board import Board, Via

ROOT = Path(__file__).resolve().parent.parent.parent
TMP = ROOT / "tmp"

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
		(35 "F.Fab" user)
	)
	(setup (pad_to_mask_clearance 0))
	(net 0 "")
	(net 1 "G")
"""
AREA = Area("t", [(12, 12), (26, 12), (26, 26), (12, 26)], ["F.Cu", "B.Cu"], ["C1", "C2"])
BELOW = {"G": {"B.Cu"}}                               # the plan: the net's plane lies on the back
FRONT = {"G": {"F.Cu"}}                               # ... or on the front, where the pads are
ISLAND = [(13, 13), (24, 13), (24, 17), (13, 17)]     # a pour island under both pads, wholly in the area
# ONE piece of KiCad's fill that leaves the area over its right side (x = 26) and comes back in lower down: inside
# the area it is two pieces - (13, 13) - (26, 17) with the pads and (20, 21) - (26, 24)
ROUND_OUTSIDE = [(13, 13), (30, 13), (30, 24), (20, 24), (20, 21), (28, 21), (28, 17), (13, 17)]
OUT_OVER_THE_EDGE = [(13, 13), (30, 13), (30, 17), (13, 17)]      # the island runs on beyond the area's right side


def points(ring) -> str:
    return " ".join(f"(xy {x} {y})" for x, y in ring)


def board_with(folder: Path, fills, parts=(("C1", 15, 15), ("C2", 22, 15)), plated=()) -> Board:
    """A 30 x 30 mm two-layer board (corner 10, 10): one 0.6 mm SMD pad of net G per part (ref, x, y), one plated
    through-hole pad of net G per `plated` (ref, x, y), and ONE zone of G on F.Cu written with `fills` (rings) as
    KiCad's fill of it."""
    text = HEAD
    for number, (ref, x, y) in enumerate(parts):
        tail = f"{number:02d}"
        text += f"""	(footprint "T:P" (layer "F.Cu") (uuid "00000000-0000-4000-8000-0000000000{tail}") (at {x} {y})
		(property "Reference" "{ref}" (at 0 -1 0) (layer "F.Fab") (uuid "00000000-0000-4000-8000-0000000001{tail}") (effects (font (size 1 1) (thickness 0.15))))
		(property "Value" "P" (at 0 1 0) (layer "F.Fab") (uuid "00000000-0000-4000-8000-0000000002{tail}") (effects (font (size 1 1) (thickness 0.15))))
		(attr smd)
		(pad "1" smd rect (at 0 0) (size 0.6 0.6) (layers "F.Cu") (net 1 "G") (uuid "00000000-0000-4000-8000-0000000003{tail}"))
	)
"""
    for number, (ref, x, y) in enumerate(plated):
        tail = f"{number + 50:02d}"
        text += f"""	(footprint "T:H" (layer "F.Cu") (uuid "00000000-0000-4000-8000-0000000000{tail}") (at {x} {y})
		(property "Reference" "{ref}" (at 0 -1 0) (layer "F.Fab") (uuid "00000000-0000-4000-8000-0000000001{tail}") (effects (font (size 1 1) (thickness 0.15))))
		(property "Value" "H" (at 0 1 0) (layer "F.Fab") (uuid "00000000-0000-4000-8000-0000000002{tail}") (effects (font (size 1 1) (thickness 0.15))))
		(attr through_hole)
		(pad "1" thru_hole circle (at 0 0) (size 1.2 1.2) (drill 0.6) (layers "*.Cu" "*.Mask") (net 1 "G") (uuid "00000000-0000-4000-8000-0000000003{tail}"))
	)
"""
    text += """	(zone (net 1) (net_name "G") (layers "F.Cu") (uuid "00000000-0000-4000-8000-00000000a107") (name "g")
		(hatch edge 0.5) (connect_pads (clearance 0.2)) (min_thickness 0.2) (filled_areas_thickness no)
		(fill yes (thermal_gap 0.3) (thermal_bridge_width 0.3))
		(polygon (pts (xy 11 11) (xy 39 11) (xy 39 39) (xy 11 39)))
"""
    for ring in fills:
        text += f'		(filled_polygon (layer "F.Cu") (pts {points(ring)}))\n'
    text += """	)
	(gr_rect (start 10 10) (end 40 40) (stroke (width 0.1) (type solid)) (fill no) (layer "Edge.Cuts") (uuid "00000000-0000-4000-8000-000000000998"))
)
"""
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "waits.kicad_pcb"
    path.write_text(text, encoding="utf-8")
    board = Board.load(path)
    board.seed_uuids(0)
    return board


def waits(board, home=BELOW, area=AREA):
    return [entry["pads"] for entry in prove_module._waits_for_a_via(board, area, ["G"], {}, home)]


class TestReadInsideTheArea(unittest.TestCase):
    def setUp(self):
        TMP.mkdir(parents=True, exist_ok=True)
        self.folder = tempfile.TemporaryDirectory(dir=TMP)
        self.home = Path(self.folder.name)

    def tearDown(self):
        self.folder.cleanup()

    def test_an_island_without_a_via_is_no_way_and_with_a_via_in_it_it_serves_its_pads(self):
        board = board_with(self.home / "a", [ISLAND])
        told = prove_module._waits_for_a_via(board, AREA, ["G"], {}, BELOW)
        self.assertEqual(told, [{"net": "G", "pads": ["C1.1", "C2.1"], "of": 2, "why": prove_module.ON_A_PLANE}])
        # esc_sense_amp's C24.2: no track - the via stands in the pour the pad hangs on, some way off
        board.add_via("G", (18.5, 15.0), 0.6, 0.3)
        self.assertEqual(waits(board), [])
        # ... a via of the island that stands on another island's ground is none: two islands, the via in the second
        apart = board_with(self.home / "b", [[(13, 13), (17, 13), (17, 17), (13, 17)], [(20, 13), (24, 13), (24, 17), (20, 17)]])
        apart.add_via("G", (22.0, 16.5), 0.6, 0.3)
        self.assertEqual(waits(apart), [["C1.1"]])

    def test_a_way_that_runs_round_outside_the_area_is_none(self):
        board = board_with(self.home / "a", [ROUND_OUTSIDE])
        via = board.add_via("G", (22.0, 22.5), 0.6, 0.3)                 # in the area, on the SAME piece of KiCad's fill
        pad = next(pad for fp in board.footprints for pad in fp.pads if pad.name == "C1.1")
        # the board's own tracing calls it one piece: pad - fill - via ...
        self.assertTrue(any(item is via for item in board.connected_items(pad)))
        # ... but inside the area the fill is two pieces, and the pads' piece holds no via
        self.assertEqual(waits(board), [["C1.1", "C2.1"]])
        reached = prove_module._joined_inside(board.connected_items(pad), pad, AREA.shape())
        self.assertIs(reached[0], pad)
        self.assertFalse(any(isinstance(item, Via) for item in reached))
        self.assertEqual(sorted(item.name for item in reached if hasattr(item, "name") and not isinstance(item, tuple)), ["C1.1", "C2.1"])
        # a via on the pads' own piece, inside the area: served
        board.add_via("G", (18.5, 15.0), 0.6, 0.3)
        self.assertEqual(waits(board), [])

    def test_a_via_on_the_island_beyond_the_areas_edge_serves_nobody(self):
        board = board_with(self.home / "a", [OUT_OVER_THE_EDGE])
        board.add_via("G", (28.0, 15.0), 0.6, 0.3)                       # on the island, 2 mm outside the area
        self.assertEqual(waits(board), [["C1.1", "C2.1"]])
        # the same board with an area that holds the via: served
        wider = Area("w", [(12, 12), (31, 12), (31, 26), (12, 26)], ["F.Cu", "B.Cu"], ["C1", "C2"])
        self.assertEqual(waits(board, area=wider), [])

    def test_one_answer_for_the_pads_of_one_piece_inside_the_area(self):
        # two islands in the area, each under one pad; a track of the net joins them ROUND OUTSIDE the area
        board = board_with(self.home / "a", [[(13, 13), (17, 13), (17, 17), (13, 17)], [(20, 13), (24, 13), (24, 17), (20, 17)]])
        for start, end in (((16.5, 15.0), (16.5, 11.0)), ((16.5, 11.0), (23.5, 11.0)), ((23.5, 11.0), (23.5, 13.5))):
            board.add_track("G", "F.Cu", start, end, 0.25)                # up over the area's top side (y = 12) and back
        board.add_via("G", (14.0, 16.0), 0.6, 0.3)                       # the first island has its via
        pad = next(pad for fp in board.footprints for pad in fp.pads if pad.name == "C2.1")
        self.assertTrue(any(isinstance(item, Via) for item in board.connected_items(pad)))     # one piece for the board
        self.assertEqual(waits(board), [["C2.1"]])
        # the same track laid INSIDE the area joins the second island to the via: nobody waits
        inside = board_with(self.home / "b", [[(13, 13), (17, 13), (17, 17), (13, 17)], [(20, 13), (24, 13), (24, 17), (20, 17)]])
        inside.add_track("G", "F.Cu", (16.5, 15.0), (20.5, 15.0), 0.25)
        inside.add_via("G", (14.0, 16.0), 0.6, 0.3)
        self.assertEqual(waits(inside), [])

    def test_a_track_to_a_via_and_a_plated_pad_as_ever_inside_the_area(self):
        board = board_with(self.home / "a", [])
        board.add_track("G", "F.Cu", (15.0, 15.0), (15.0, 18.0), 0.25)   # a stub alone is no way
        self.assertEqual(waits(board), [["C1.1", "C2.1"]])
        board.add_via("G", (15.0, 18.0), 0.6, 0.3)                       # its via at the stub's end
        self.assertEqual(waits(board), [["C2.1"]])
        # a plated pad on the island of both pads, in the area: the way of both
        holed = board_with(self.home / "b", [ISLAND], plated=(("J1", 18.5, 15.0),))
        self.assertEqual(waits(holed), [])
        # a plated pad the island reaches only beyond the area's edge: nobody's way
        beyond = board_with(self.home / "c", [OUT_OVER_THE_EDGE], plated=(("J1", 28.5, 15.0),))
        self.assertEqual(waits(beyond), [["C1.1", "C2.1"]])
        # a plated pad of the area's own part is its own way
        own = board_with(self.home / "d", [], parts=(("C1", 15, 15),), plated=(("C2", 22, 15),))
        self.assertEqual(waits(own), [["C1.1"]])

    def test_the_planes_own_fill_under_the_pad(self):
        # the plan gives the net the FRONT: the pour the pads hang on is the plane itself where it runs on beyond the area
        board = board_with(self.home / "a", [OUT_OVER_THE_EDGE])
        self.assertEqual(waits(board, home=FRONT), [])
        self.assertEqual(waits(board, home=BELOW), [["C1.1", "C2.1"]])       # on another layer it is no way by itself
        self.assertEqual(waits(board, home=None), [["C1.1", "C2.1"]])        # no plan: no fill counts
        # an island of that pour wholly inside the area joins the pads to each other and to nothing else
        island = board_with(self.home / "b", [ISLAND])
        self.assertEqual(waits(island, home=FRONT), [["C1.1", "C2.1"]])
        # ONE piece that leaves and comes back: the pads' part of it is the plane's own copper - a plane is the board's
        back = board_with(self.home / "c", [ROUND_OUTSIDE])
        self.assertEqual(waits(back, home=FRONT), [])



if __name__ == "__main__":
    unittest.main()
