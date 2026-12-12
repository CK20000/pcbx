"""
B-325 (v2; switch V2-ROUTE-NO-DANGLING-END) - the END PIECE of a connection as KiCad counts it (pcbx.route.ends).

BUILDER-A's finding of 2026-12-09 is the measure: a last piece of 0.05 mm, width 0.15, from the end of a run onto the
middle of a track that lies at 45 degrees - joined at both ends, and `track_dangling` for KiCad. The same three
pieces stand here 83 mm to the left and 90 mm up.
  * `count`: KiCad's count for one piece (CONNECTIVITY_DATA::TestTrackEndpointDangling) - that piece is counted at
    one end only; where the track's nearer end point lies on the other side, or the piece arrives square, it is
    counted at both; a pad, a via or fill under both ends ends the question; the bound is the reach of the two half
    widths, not half the width; the run's own round end is no copper that STANDS at the far end;
  * `uncounted`: the pieces of a board that KiCad's count calls dangling, and which of them are joined all the same;
  * `mended`: the piece is NOT LAID where the run's end stands in the copper it arrives in, DRAWN IN where it does not
    or where the end is one point the run has to end on; the other end of the path the same; an end in the air, a
    piece that is counted, a via under it, fill under it: nothing is asked, not even the switch; off: None;
  * pcbx.route.core.Router.connect lays what `mended` gives - and the candidates as they were where the exact check
    has something against a drawn-in piece;
  * KiCad itself (its DRC through pcbx.gate): 1 dangling track with the piece, 0 without it and 0 with it drawn in,
    no unconnected item in any of the three - and `uncounted` says the same each time. Needs KiCad.
B-326 (D-099) - `loose_ends`: the copper of a set that hangs on nothing, taken off piece by piece (the contract of
BUILDER-A's pcbx.area.join.loose_ends; his three cases stand here on the same five pads): a stub goes back to the
pad it left from, in one order; what joins two pads stays and a branch off it goes; a track that ends on another
track's middle is held, a track of another net holds nothing; a via goes with its stub and stays between two layers -
and a via whose tracks lie on ONE layer goes (KiCad's via_dangling); the piece of B-325 is joined and does not hang.
"""
import json
import os
import shutil
import types
import unittest
import uuid
from pathlib import Path
from unittest import mock

import shapely
from shapely.geometry import LineString, Point

from pcbx import gate, improve
from pcbx.board import Board
from pcbx.designrules import Rules
from pcbx.route import ends
from pcbx.route.core import Router
from pcbx.route.exact import Exact

ROOT = Path(__file__).resolve().parents[2]
TMP = ROOT / "tmp" / "builder" / f"test_route_ends_{uuid.uuid4().hex[:8]}"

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
	(net 1 "GND")
	(net 2 "SIG")
"""
NETS = {"GND": 1, "SIG": 2}

# the three pieces of 2026-12-09 (rp2040_mcu, GND on F.Cu), moved by (-83, -90)
RUN = ((12.3, 13.6), (14.3, 15.6))                 # the run: 45 degrees, to the last cell before the target
SHORT = ((14.3, 15.6), (14.35, 15.6))              # the last cell: 0.05 mm, onto the target's centre line
TARGET = ((13.85, 16.1), (15.95, 14.0))            # the track it arrives on, at 45 degrees the other way
PADS = [("P1", RUN[0][0], RUN[0][1], "GND"), ("P2", TARGET[0][0], TARGET[0][1], "GND"), ("P3", TARGET[1][0], TARGET[1][1], "GND")]


def tearDownModule():
    shutil.rmtree(TMP, ignore_errors=True)


def tiny_board(pads=PADS, name: str = "ends") -> Board:
    """A 10 x 10 mm two-layer board (corner 10, 10) with one 0.6 mm SMD pad per entry (ref, x, y, net); KiCad's
    defaults are its rules."""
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


def track(ends_of, width: float = 0.15, net: str = "GND", layer: str = "F.Cu") -> dict:
    return {"kind": "track", "net": net, "layer": layer, "start": tuple(ends_of[0]), "end": tuple(ends_of[1]), "width": width}


def beside(ends_of, width: float = 0.15):
    """A track as a neighbour of `count`."""
    return ("Track", LineString(ends_of), width / 2.0, (tuple(ends_of[0]), tuple(ends_of[1])))


def stand_in(board) -> types.SimpleNamespace:
    """What `mended` asks of a router: the index of the exact check, the connectivity of a filled board, the layers."""
    return types.SimpleNamespace(exact=Exact(board, Rules(board, None, None)), connectivity=None, layers=list(board.copper_layers))


def switched(on: bool):
    """The switch on or off for this process, as a run has it (PCBX_TRY)."""
    return mock.patch.dict(os.environ, {"PCBX_TRY": ends.SWITCH if on else ""})


def asked_of(recorder) -> list:
    return [call.args[0] for call in recorder.call_args_list]


class KiCadsCount(unittest.TestCase):
    def test_the_piece_of_2026_12_09_is_counted_at_one_end_only(self):
        said = ends.count(SHORT[0], SHORT[1], 0.075, [beside(RUN), beside(TARGET)])
        self.assertEqual(said, {"start": True, "end": False, "at_start": True, "at_end": True})      # dangling - and joined there

    def test_where_the_tracks_nearer_end_point_lies_on_the_other_side_the_same_piece_is_counted(self):
        shorter = (TARGET[0], (14.6, 15.35))               # the same line, ended 0.35 mm behind the place
        said = ends.count(SHORT[0], SHORT[1], 0.075, [beside(RUN), beside(shorter)])
        self.assertEqual((said["start"], said["end"]), (True, True))

    def test_a_piece_that_arrives_square_is_counted(self):
        across = ((12.0, 15.0), (16.0, 15.0))
        run, last = ((14.0, 13.0), (14.0, 14.95)), ((14.0, 14.95), (14.0, 15.0))
        said = ends.count(last[0], last[1], 0.075, [beside(run), beside(across)])
        self.assertEqual((said["start"], said["end"]), (True, True))                # its far end is the nearer one, always

    def test_a_piece_of_some_length_is_counted_where_it_is_hit(self):
        across = ((12.0, 15.0), (16.0, 15.0))
        said = ends.count((14.0, 13.0), (14.0, 15.0), 0.075, [beside(across)])
        self.assertEqual(said, {"start": False, "end": True, "at_start": False, "at_end": True})     # a stub: its start is in the air

    def test_the_bound_is_the_reach_of_the_two_half_widths_not_half_the_width(self):
        across = ((12.0, 15.0), (16.0, 15.0))              # width 0.15: with a piece of width 0.15 its reach is 0.15 mm
        for away, counted in ((0.05, False), (0.085, False), (0.14, False), (0.16, True), (0.3, True)):
            start, end = (13.0 - away, 15.0 - away), (13.0, 15.0)                   # at 45 degrees, towards the track's nearer end
            run = ((start[0], 13.0), start)
            said = ends.count(start, end, 0.075, [beside(run), beside(across)])
            self.assertEqual((said["start"], said["end"], said["at_end"]), (True, counted, True), away)

    def test_a_pad_a_via_or_fill_under_both_ends_ends_the_question(self):
        for kind, geometry, radius in (("Pad", shapely.box(14.0, 15.3, 14.6, 15.9), 0.0), ("Via", Point(14.3, 15.6), 0.3),
                                       ("Zone", shapely.box(13.0, 14.0, 16.0, 17.0), 0.0)):
            said = ends.count(SHORT[0], SHORT[1], 0.075, [beside(RUN), beside(TARGET), (kind, geometry, radius, None)])
            self.assertEqual((said["start"], said["end"]), (True, True), kind)

    def test_the_runs_own_round_end_is_no_copper_that_stands_at_the_far_end(self):
        said = ends.count(SHORT[0], SHORT[1], 0.075, [beside(RUN)])                 # the exit of an area: its end is in the air
        self.assertEqual(said, {"start": True, "end": False, "at_start": True, "at_end": False})
        behind = ((12.3, 13.6), (14.296, 15.596))          # ... and a run that ends just behind the piece's start
        tiny = ((14.296, 15.596), (14.3, 15.6))
        said = ends.count(SHORT[0], SHORT[1], 0.075, [beside(behind), beside(tiny)])
        self.assertEqual((said["start"], said["end"], said["at_end"]), (True, False, False))


class ThePiecesOfABoard(unittest.TestCase):
    def board_with(self, *pieces, pads=PADS) -> Board:
        board = tiny_board(pads)
        for ends_of in pieces:
            board.add_track("GND", "F.Cu", ends_of[0], ends_of[1], 0.15)
        return board

    def test_the_piece_is_found_and_said_to_be_joined(self):
        board = self.board_with(TARGET, RUN, SHORT)
        found = ends.uncounted(board)
        self.assertEqual(len(found), 1)
        self.assertEqual((found[0]["track"].start, found[0]["track"].end), SHORT)
        self.assertEqual((found[0]["end"], found[0]["at"], found[0]["joined"]), ("end", SHORT[1], True))

    def test_without_it_the_run_ends_in_the_tracks_copper_and_everything_is_counted(self):
        self.assertEqual(ends.uncounted(self.board_with(TARGET, RUN)), [])

    def test_drawn_into_the_run_everything_is_counted(self):
        self.assertEqual(ends.uncounted(self.board_with(TARGET, (RUN[0], SHORT[1]))), [])

    def test_an_end_in_the_air_is_found_and_not_said_to_be_joined(self):
        board = self.board_with(RUN, SHORT, pads=PADS[:1])                       # no target: the exit of an area
        found = ends.uncounted(board)
        self.assertEqual([(entry["track"].end, entry["end"], entry["joined"]) for entry in found], [(SHORT[1], "end", False)])
        behind, tiny, last = ((12.3, 13.6), (14.296, 15.596)), ((14.296, 15.596), (14.3, 15.6)), SHORT
        found = ends.uncounted(self.board_with(behind, tiny, last, pads=PADS[:1]))
        self.assertEqual([(entry["track"].end, entry["joined"]) for entry in found], [(SHORT[1], False)])


FIVE = [("P1", 12, 12, "SIG"), ("P3", 17, 12, "SIG"), ("P2", 13, 13, "GND"), ("P4", 12, 17, "GND"), ("P5", 17, 17, "GND")]


class WhatHangsOnNothing(unittest.TestCase):
    """`loose_ends` on five pads - P1 (12, 12) and P3 (17, 12) of SIG, P2 (13, 13), P4 (12, 17) and P5 (17, 17) of GND."""

    def test_a_stub_goes_back_to_the_pad_it_left_from_piece_by_piece(self):
        board = tiny_board(FIVE)
        first = board.add_track("GND", "F.Cu", (12.0, 17.0), (14.0, 17.0), 0.2).uuid         # P4 - a corner
        second = board.add_track("GND", "F.Cu", (14.0, 17.0), (14.0, 18.5), 0.2).uuid        # the corner - the air
        self.assertEqual(ends.loose_ends(board, [first, second]), [second, first])
        self.assertEqual(ends.loose_ends(board, [second, first]), [second, first])           # the same board, the same order
        self.assertEqual(ends.loose_ends(board, [first]), [])           # copper that is not asked about holds what ends on it
        self.assertEqual(ends.loose_ends(board, []), [])
        self.assertEqual(len(board.tracks), 2)                                               # the board is not changed

    def test_what_joins_two_pads_stays_and_a_branch_off_it_goes(self):
        board = tiny_board(FIVE)
        left = board.add_track("GND", "F.Cu", (12.0, 17.0), (14.5, 17.0), 0.2).uuid          # P4 - the junction
        right = board.add_track("GND", "F.Cu", (14.5, 17.0), (17.0, 17.0), 0.2).uuid         # the junction - P5
        branch = board.add_track("GND", "F.Cu", (14.5, 17.0), (14.5, 15.6), 0.2).uuid        # the junction - an exit nobody took
        self.assertEqual(ends.loose_ends(board, [left, right, branch]), [branch])
        tee = board.add_track("GND", "F.Cu", (13.0, 13.0), (13.0, 17.0), 0.2).uuid           # P2 - the middle of `left`: held there
        self.assertEqual(ends.loose_ends(board, [left, right, tee]), [])
        other = board.add_track("SIG", "F.Cu", (14.5, 15.6), (17.0, 12.0), 0.2).uuid         # another net, where the branch ends:
        self.assertEqual(ends.loose_ends(board, [branch]), [branch])                         # it holds nothing
        self.assertEqual(ends.loose_ends(board, [other]), [other])

    def test_a_via_goes_with_its_stub_and_stays_between_two_layers(self):
        board = tiny_board(FIVE)
        stub = board.add_track("GND", "F.Cu", (12.0, 17.0), (13.5, 18.0), 0.2).uuid          # P4 - its via, which joins nothing else
        via = board.add_via("GND", (13.5, 18.0), 0.6, 0.3).uuid
        self.assertEqual(ends.loose_ends(board, [stub, via]), [via, stub])
        self.assertEqual(ends.loose_ends(board, [stub]), [])                                 # held by the via while it is there
        board = tiny_board(FIVE)                             # P4 - front - via - back - via - front - P5: all held at both ends
        chain = [board.add_track("GND", "F.Cu", (12.0, 17.0), (13.5, 18.0), 0.2).uuid,
                 board.add_via("GND", (13.5, 18.0), 0.6, 0.3).uuid,
                 board.add_track("GND", "B.Cu", (13.5, 18.0), (15.5, 18.0), 0.2).uuid,
                 board.add_via("GND", (15.5, 18.0), 0.6, 0.3).uuid,
                 board.add_track("GND", "F.Cu", (15.5, 18.0), (17.0, 17.0), 0.2).uuid]
        self.assertEqual(ends.loose_ends(board, chain), [])
        self.assertEqual(ends.loose_ends(board, chain[:4]), [])                              # the last piece holds the rest
        board.remove(next(item for item in board.tracks if item.uuid == chain[4]))           # ... and with it gone the whole
        self.assertEqual(sorted(ends.loose_ends(board, chain[:4])), sorted(chain[:4]))       # way back to P4 hangs

    def test_a_via_whose_tracks_lie_on_one_layer_goes(self):
        board = tiny_board(FIVE)                             # P4 - front - via - FRONT - P5: KiCad calls that via dangling
        first = board.add_track("GND", "F.Cu", (12.0, 17.0), (14.5, 18.0), 0.2).uuid
        via = board.add_via("GND", (14.5, 18.0), 0.6, 0.3).uuid
        second = board.add_track("GND", "F.Cu", (14.5, 18.0), (17.0, 17.0), 0.2).uuid
        self.assertEqual(ends.loose_ends(board, [first, via, second]), [via])                # the two tracks hold each other there

    def test_the_piece_kicad_counts_wrongly_is_joined_and_does_not_hang(self):
        board = tiny_board()
        target = board.add_track("GND", "F.Cu", TARGET[0], TARGET[1], 0.15).uuid
        run = board.add_track("GND", "F.Cu", RUN[0], RUN[1], 0.15).uuid
        short = board.add_track("GND", "F.Cu", SHORT[0], SHORT[1], 0.15).uuid
        self.assertEqual(ends.loose_ends(board, [target, run, short]), [])
        self.assertEqual(len(ends.uncounted(board)), 1)                                      # (KiCad's count names it all the same)

    def test_each_piece_says_where_it_hung_and_after_what(self):
        board = tiny_board(FIVE)
        first = board.add_track("GND", "F.Cu", (12.0, 17.0), (14.0, 17.0), 0.2).uuid         # P4 - a corner
        second = board.add_track("GND", "F.Cu", (14.0, 17.0), (14.0, 18.5), 0.2).uuid        # the corner - the air
        spur = board.add_track("GND", "F.Cu", (12.0, 17.0), (11.0, 18.0), 0.2).uuid          # P4 - the air, another way
        pieces = ends.loose_pieces(board, [first, second, spur])
        self.assertEqual([piece["uuid"] for piece in pieces], [second, spur, first])
        self.assertEqual([piece["uuid"] for piece in pieces], ends.loose_ends(board, [first, second, spur]))
        said = {piece["uuid"]: piece for piece in pieces}
        self.assertEqual((said[second]["round"], said[second]["at"], said[second]["after"]), (1, [(14.0, 18.5)], []))
        self.assertEqual((said[spur]["round"], said[spur]["at"], said[spur]["after"]), (1, [(11.0, 18.0)], []))
        # the first piece hung on the second alone: the spur ends on the same pad for a reason of its own
        self.assertEqual((said[first]["round"], said[first]["at"], said[first]["after"]), (2, [(14.0, 17.0)], [second]))

    def test_a_via_and_the_stub_behind_it_say_it_too(self):
        board = tiny_board(FIVE)
        stub = board.add_track("GND", "F.Cu", (12.0, 17.0), (13.5, 18.0), 0.2).uuid          # P4 - its via, which joins nothing else
        via = board.add_via("GND", (13.5, 18.0), 0.6, 0.3).uuid
        behind = board.add_track("GND", "B.Cu", (13.5, 18.0), (15.0, 18.0), 0.2).uuid        # the via - the air, on the back
        pieces = ends.loose_pieces(board, [stub, via, behind])
        self.assertEqual([(piece["uuid"], piece["round"]) for piece in pieces], [(behind, 1), (via, 2), (stub, 3)])
        self.assertEqual([piece["at"] for piece in pieces], [[(15.0, 18.0)], [(13.5, 18.0)], [(13.5, 18.0)]])
        self.assertEqual([piece["after"] for piece in pieces], [[], [behind], [via]])
        self.assertEqual(ends.loose_pieces(board, []), [])

    def test_a_nub_in_the_end_cap_of_its_run_goes_with_the_piece_it_led_to(self):
        """The GND stub of BUILDER-A's area J2_conn, 2026-12-09, moved by (-80, -65): the run, a nub of 0.007 mm, the
        piece that ends on the exit. With that last piece off the body of the run still STANDS at the nub's far end -
        and KiCad's count calls the nub dangling: behind what went, the walk follows KiCad's count."""
        board = tiny_board([("P1", 13.75, 12.0, "GND")], "nub")
        run = board.add_track("GND", "F.Cu", (13.75, 12.0), (13.75, 14.7), 0.15).uuid
        nub = board.add_track("GND", "F.Cu", (13.75, 14.7), (13.75505, 14.69495), 0.15).uuid
        last = board.add_track("GND", "F.Cu", (13.75505, 14.69495), (13.91, 14.8499), 0.15).uuid
        self.assertEqual(ends.loose_ends(board, [run, nub, last]), [last, nub, run])
        self.assertEqual(ends.loose_ends(board, [nub, last]), [last, nub])              # the run is not asked about: it stays
        rows = {piece["uuid"]: piece for piece in ends.loose_pieces(board, [run, nub, last])}
        self.assertEqual((rows[nub]["round"], rows[nub]["at"], rows[nub]["after"]), (2, [(13.75505, 14.69495)], [last]))
        board.remove(next(item for item in board.tracks if item.uuid == last))
        self.assertEqual([(row["track"].uuid, row["end"], row["joined"]) for row in ends.uncounted(board)], [(nub, "end", True)])
        self.assertEqual(ends.loose_ends(board, [run, nub]), [])                        # nothing went before it: it stands, as agreed

    def test_begun_at_a_point_a_hair_laid_back_onto_its_run_holds_nothing(self):
        """The edge of an area need not lie on the grid of its router: the stub runs on to the next grid point and a
        hair comes back to the exit's own point. The two hold each other in the air. Begun at the point, the walk
        takes the hair by KiCad's count - which names it - and the run behind it."""
        board = tiny_board([("P1", 14.0, 12.0, "GND")], "hair")
        run = board.add_track("GND", "F.Cu", (14.0, 12.0), (14.0, 15.0), 0.15).uuid           # through (14, 14.98) to the grid point
        hair = board.add_track("GND", "F.Cu", (14.0, 15.0), (14.0, 14.98), 0.15).uuid         # ... and back onto the point
        point = {"net": "GND", "layer": "F.Cu", "at": (14.0, 14.98), "reach": 0.05}
        self.assertEqual(ends.loose_ends(board, [run, hair]), [])                             # each stands at the other's end
        pieces = ends.loose_pieces(board, [run, hair], at=[point])
        self.assertEqual([(piece["uuid"], piece["round"], piece["points"]) for piece in pieces], [(hair, 1, [0]), (run, 2, [0])])
        self.assertEqual((pieces[0]["at"], pieces[1]["after"]), ([(14.0, 14.98)], [hair]))
        board.add_track("GND", "F.Cu", (14.0, 14.98), (16.0, 14.98), 0.15)                    # copper of another piece arrives there:
        self.assertEqual(ends.loose_pieces(board, [run, hair], at=[point]), [])               # both are held

    def test_begun_at_a_point_only_what_hangs_there_goes(self):
        board = tiny_board([("P1", 14.0, 12.0, "GND")], "beyond")
        run = board.add_track("GND", "F.Cu", (14.0, 12.0), (14.0, 15.0), 0.15).uuid           # ends 0.02 mm beyond the point, no hair
        spur = board.add_track("GND", "F.Cu", (14.0, 12.0), (12.5, 12.0), 0.15).uuid          # P1 - the air, somewhere else
        point = {"net": "GND", "layer": "F.Cu", "at": (14.0, 14.98), "reach": 0.05}
        self.assertEqual([piece["uuid"] for piece in ends.loose_pieces(board, [run, spur], at=[point])], [run])
        self.assertEqual(sorted(ends.loose_ends(board, [run, spur])), sorted([run, spur]))    # (without a point: all that hangs)
        self.assertEqual(ends.loose_pieces(board, [run, spur], at=[dict(point, reach=0.0)]), [])      # 0.02 mm beyond is not ON it
        self.assertEqual(ends.loose_pieces(board, [run, spur], at=[dict(point, at=(14.04, 14.98))]), [])     # a point beside the run
        self.assertEqual(ends.loose_pieces(board, [run, spur], at=[dict(point, layer="B.Cu")]), [])
        self.assertEqual(ends.loose_pieces(board, [run, spur], at=[dict(point, net="SIG")]), [])
        self.assertEqual(ends.loose_pieces(board, [run, spur], at=[]), [])


class TheEndPieceMended(unittest.TestCase):
    def setUp(self):
        self.board = tiny_board()
        self.board.add_track("GND", "F.Cu", TARGET[0], TARGET[1], 0.15)
        self.router = stand_in(self.board)

    def mend(self, candidates, on: bool = True, on_a_point=(False, False), router=None):
        with switched(on), mock.patch("pcbx.improve.on", wraps=improve.on) as asked:
            after = ends.mended(router or self.router, "GND", candidates, on_a_point)
        return after, asked_of(asked)

    def test_the_piece_is_not_laid_where_the_run_ends_in_the_copper_it_arrives_in(self):
        lead = ((12.3, 13.0), RUN[0])
        after, asked = self.mend([track(lead), track(RUN), track(SHORT)])
        self.assertEqual(after, [track(lead), track(RUN)])
        self.assertEqual(asked, [ends.SWITCH])

    def test_with_the_switch_off_the_candidates_stand_as_they_were(self):
        after, asked = self.mend([track(RUN), track(SHORT)], on=False)
        self.assertIsNone(after)
        self.assertEqual(asked, [ends.SWITCH])               # asked once: there was something to mend

    def test_the_candidates_handed_in_are_not_changed(self):
        candidates = [track(RUN), track(SHORT)]
        after, _asked = self.mend(candidates)
        self.assertEqual(after, [track(RUN)])
        self.assertEqual(candidates, [track(RUN), track(SHORT)])

    def test_the_start_of_a_path_is_mended_as_its_end(self):
        back = [track((SHORT[1], SHORT[0])), track((RUN[1], RUN[0]))]             # the path starts ON the track
        after, asked = self.mend(back)
        self.assertEqual(after, [track((RUN[1], RUN[0]))])
        self.assertEqual(asked, [ends.SWITCH])

    def test_an_end_that_is_one_point_is_drawn_in_never_left_out(self):
        lead = ((12.3, 13.0), RUN[0])
        after, _asked = self.mend([track(lead), track(RUN), track(SHORT)], on_a_point=(False, True))
        self.assertEqual(after, [track(lead), track((RUN[0], SHORT[1]))])        # one piece, and it ends ON the point
        after, _asked = self.mend([track(lead), track(RUN), track(SHORT)], on_a_point=(True, False))
        self.assertEqual(after, [track(lead), track(RUN)])                       # (the other end's word is not this end's)

    def test_it_is_drawn_in_where_the_run_does_not_end_in_the_copper(self):
        board = tiny_board()
        board.add_track("GND", "F.Cu", (12.0, 15.0), (16.0, 15.0), 0.1)             # a narrow track: its copper ends 0.05 mm from its line
        lead, run, last = ((12.0, 13.0), (12.93, 13.0)), ((12.93, 13.0), (12.93, 14.93)), ((12.93, 14.93), (13.0, 15.0))
        after, asked = self.mend([track(lead), track(run), track(last)], router=stand_in(board))
        self.assertEqual(after, [track(lead), track((run[0], last[1]))])
        self.assertEqual(asked, [ends.SWITCH])

    def test_what_is_counted_is_not_touched_and_the_switch_is_not_asked(self):
        across = tiny_board()
        across.add_track("GND", "F.Cu", (12.0, 15.0), (16.0, 15.0), 0.15)
        square = [track(((14.0, 13.0), (14.0, 14.95))), track(((14.0, 14.95), (14.0, 15.0)))]
        long_one = [track(((13.0, 13.0), (14.0, 13.0))), track(((14.0, 13.0), (14.0, 15.0)))]
        for candidates, router in ((square, stand_in(across)), (long_one, stand_in(across)), ([track(SHORT)], self.router)):
            after, asked = self.mend(candidates, router=router)
            self.assertIsNone(after)
            self.assertEqual(asked, [])

    def test_an_end_in_the_air_is_kicads_to_call_dangling(self):
        bare = stand_in(tiny_board(PADS[:1]))                # no target: the exit of an area
        after, asked = self.mend([track(RUN), track(SHORT)], router=bare)
        self.assertIsNone(after)
        self.assertEqual(asked, [])

    def test_a_via_under_the_piece_ends_the_question(self):
        via = {"kind": "via", "net": "GND", "at": SHORT[0], "size": 0.6, "drill": 0.3, "layers": ("F.Cu", "B.Cu")}
        after, asked = self.mend([track(RUN, layer="B.Cu"), via, track(SHORT)])
        self.assertIsNone(after)
        self.assertEqual(asked, [])

    def test_fill_under_the_piece_ends_the_question(self):
        fill = types.SimpleNamespace(zone=True, mask=1, geom=shapely.box(13.0, 14.0, 16.0, 17.0))
        filled = stand_in(self.board)
        filled.connectivity = types.SimpleNamespace(_bit={"F.Cu": 1, "B.Cu": 2}, _by_net={"GND": ["fill"]}, _nodes={"fill": fill},
                                                    _ordered=lambda keys: list(keys))
        after, asked = self.mend([track(RUN), track(SHORT)], router=filled)
        self.assertIsNone(after)
        self.assertEqual(asked, [])


class TheRouterLaysIt(unittest.TestCase):
    """pcbx.route.core.Router.connect with the pieces of 2026-12-09 as its candidates (width 0.2, KiCad's default)."""

    ACROSS = ((12.0, 15.0), (16.0, 15.0))                  # a track 0.1 mm wide: a run that stops 0.07 mm from its line does not end in its copper
    ACROSS_PADS = [PADS[0], ("P2", 12.0, 15.0, "GND"), ("P3", 16.0, 15.0, "GND")]
    BENT = [((12.3, 13.6), (12.93, 13.6)), ((12.93, 13.6), (12.93, 14.93)), ((12.93, 14.93), (13.0, 15.0))]

    def routed(self, on: bool, pieces, target=TARGET, target_width: float = 0.2, wall=None, pads=PADS):
        board = tiny_board(pads)
        board.add_track("GND", "F.Cu", target[0], target[1], target_width)
        if wall is not None:
            board.add_track("SIG", "F.Cu", wall[0], wall[1], 0.1)
        before = len(board.tracks)
        with switched(on):
            router = Router(board, Rules(board, None, None))
            parameters = router.parameters("GND")
            parameters["allowed"] = ["F.Cu"]
            first = next(group for group in router.groups("GND") if any(pad.name == "P1.1" for pad in group["pads"]))
            other = next(group for group in router.groups("GND") if group is not first and len(group["items"]) > 1)
            candidates = [track(ends_of, 0.2) for ends_of in pieces]
            with mock.patch.object(router, "candidates", return_value=candidates):
                done = router.connect("GND", router.cells(first), router.cells(other), parameters)
        self.assertTrue(done["ok"], done.get("reason"))
        laid = [(item.start, item.end) for item in board.tracks[before:]]
        return board, done, laid

    def test_off_the_piece_is_laid_and_kicads_count_calls_it_dangling(self):
        board, done, laid = self.routed(False, [RUN, SHORT])
        self.assertEqual(laid, [RUN, SHORT])
        self.assertEqual([(entry["track"].end, entry["joined"]) for entry in ends.uncounted(board)], [(SHORT[1], True)])

    def test_on_it_is_not_laid_and_everything_is_counted(self):
        board, done, laid = self.routed(True, [RUN, SHORT])
        self.assertEqual(laid, [RUN])
        self.assertEqual(done["candidates"], [track(RUN, 0.2)])
        self.assertEqual(ends.uncounted(board), [])
        self.assertEqual(len(board.connected_items(board.pad("P1.1"), with_zones=False)), 5)      # three pads, the track, the run

    def test_a_drawn_in_piece_is_laid_where_the_exact_check_has_nothing_against_it(self):
        lead, run, last = self.BENT
        board, _done, laid = self.routed(False, self.BENT, target=self.ACROSS, target_width=0.1, pads=self.ACROSS_PADS)
        self.assertEqual(laid, self.BENT)
        self.assertEqual([(entry["track"].end, entry["joined"]) for entry in ends.uncounted(board)], [(last[1], True)])
        board, _done, laid = self.routed(True, self.BENT, target=self.ACROSS, target_width=0.1, pads=self.ACROSS_PADS)
        self.assertEqual(laid, [lead, (run[0], last[1])])
        self.assertEqual(ends.uncounted(board), [])

    def test_and_the_candidates_as_they_were_where_it_has(self):
        wall = ((13.29, 13.9), (13.29, 14.5))               # another net, 0.21 mm beside the run: the drawn-in piece would lean into its clearance
        _board, _done, laid = self.routed(True, self.BENT, target=self.ACROSS, target_width=0.1, wall=wall, pads=self.ACROSS_PADS)
        self.assertEqual(laid, self.BENT)


class KiCadItself(unittest.TestCase):
    """KiCad's own DRC on the three boards: with the piece, without it, with it drawn in."""

    def judged(self, name: str, *pieces) -> tuple:
        board = tiny_board(name=name)
        for ends_of in pieces:
            board.add_track("GND", "F.Cu", ends_of[0], ends_of[1], 0.15)
        folder = Path(board.path).parent / "out"
        folder.mkdir()
        verdict = gate.drc_filled(board.save(folder / "tiny.kicad_pcb"), folder / "drc")
        report = json.loads(Path(verdict["report"]).read_text(encoding="utf-8"))
        dangling = [entry for entry in report.get("violations", []) if entry.get("type") == "track_dangling"]
        return len(dangling), verdict["unconnected"], len(ends.uncounted(board))

    def test_kicad_counts_as_this_module_says_it_does(self):
        self.assertEqual(self.judged("as_found", TARGET, RUN, SHORT), (1, 0, 1))         # joined, and dangling for KiCad
        self.assertEqual(self.judged("not_laid", TARGET, RUN), (0, 0, 0))                # the connection stands by KiCad's own count
        self.assertEqual(self.judged("drawn_in", TARGET, (RUN[0], SHORT[1])), (0, 0, 0))


if __name__ == "__main__":
    unittest.main()
