"""
B-313 - a layer change of a current that needs several vias gets them TOGETHER (switch V2-VIA-GROUPS).

What was found (the CHECKER's fifteen real-board areas, read by BUILDER-A on 2026-12-07): six connections of
esc_rev1 - its 12 V and the two switch nodes, 2 A each, two vias a layer change by rules.json - end "no path: the pads
cannot be reached on the allowed layers - without a layer change: its current needs 2 vias at one and the router lays
single vias". v1's search lays ONE via at a layer change, the judge refuses a single via there (E11), so v1 forbade the
layer change altogether (pcbx.route.power.route_power_net).

What holds with the switch on, for such a connection and no other:
  * `group_sites` / `_lies_on` (pure): where the further vias of a group may stand - in a row from the first, along
    the connection's own pieces first - and which stretch a piece covers already;
  * `give_groups`: every via of a connection the search laid gets its further vias, each joined to its neighbour on
    BOTH layers of the change by a piece of the connection's width; the judge's own reading of the net
    (pcbx.route.power.small_for_the_judge: E10 and E11 on its graph) then names nothing;
  * `route_power_net`: the connection that was open is laid, with its groups; where a group finds no room everything
    the connection laid is taken back and it stays open with what was missing - no single via is left;
  * without the switch the connection is open as before, with v1's sentence; a connection that has a way on its own
    layers never asks the switch;
  * THE SECOND SEARCH (2026-12-08, after the proof of esc_buck: one of its three rows closed, the other two said 'no
    room for 2 vias at ...' - the single via the search laid stood in the pocket beside its pad): where a group finds
    no room the connection is searched ONCE more with its vias kept off the cells where one via fits and a group
    does not (`alone_sites`, read from the fields; closed on the layers that are not an end's, so the way out of a
    pad stays open), and a group may stand in any of the eight directions of the grid (`compass_sites`);
  * THROUGH THE PLANE OF ANOTHER NET (the same day, after the proof of esc_gate_driver: isolated_copper 4 -> 9 in its
    ground plane): a row is first asked to leave that copper between its antipads - Fields.zone_verdict with the
    group's other vias taken as laid - at the group's own distance, then at the wider ones; only where none has room
    is a row at the group's own distance taken as it is;
  * NO HOLE OF A GROUP AT A PAD (2026-12-08, CHECKER-2's verdict: on esc_gate_driver the second via of 12V's group had
    its hole's edge ON the edge of D3.2 - the exact check counts an overlap, the judge a touch: HR-MFG-03):
    `hole_at_a_pad` is asked for the search's own via and for every further one of a row, and `alone_sites` knows the
    cells whose hole would stand at a pad; a tab of the via's own net and an owner who allows vias in pads apart;
  * ONE MORE TRY OF AN AREA'S ROUND, NEVER INSTEAD OF IT (the coordinator's word of the same day, after
    esc_gate_driver: 18 failing rows against 25 and ten DRC errors more; D-077: ONE comparison for every such try,
    in pcbx.area.tries): the router of an AREA lays groups only inside `trying()` (`groups_on(router)`), so an area's
    plain round is plain whatever the switch says; `asks_for_groups` names the failing rows of a plain round that ask
    for the try. The comparison - fewer failing rows and no type of DRC error more, or the plain round stands - is
    not in pcbx.route.power.
No KiCad is needed (the fixture is the one of pcbx/tests/test_route_critical.py: two pads, a wall between them).
"""
import math
import os
import shutil
import types
import unittest
import uuid
from pathlib import Path
from unittest import mock

import numpy as np

from pcbx import improve
from pcbx.board import Board
from pcbx.designrules import Rules
from pcbx.route import power
from pcbx.route.core import Router, Transaction
from pcbx.route.power import Pours, give_groups, group_sites, route_power_net, small_for_the_judge

ROOT = Path(__file__).resolve().parents[2]
TMP = ROOT / "tmp" / "builder" / f"test_via_groups_{uuid.uuid4().hex[:8]}"
SWITCH = "V2-VIA-GROUPS"
NETS = {"N1": 1, "WALL": 2}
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
	(net 1 "N1")
	(net 2 "WALL")
"""


def tearDownModule():
    shutil.rmtree(TMP, ignore_errors=True)


def pads_board(pads) -> Board:
    """A 10 x 10 mm board (corner 10, 10) with one 0.6 mm SMD pad per entry (ref, x, y, net) on F.Cu."""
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
    folder = TMP / f"board_{uuid.uuid4().hex[:6]}"
    folder.mkdir(parents=True)
    path = folder / "board.kicad_pcb"
    path.write_text(text, encoding="utf-8")
    board = Board.load(path)
    board.seed_uuids(0)
    return board


def current_rules(net: str, amps: float, wide: float, pad_amps=None, layers=("F.Cu", "B.Cu"), via=(0.6, 0.3), per_via: float = 10.0) -> dict:
    """rules.json as far as the router reads it for one net with a current: `wide` mm for the whole current on every
    layer, 0.2 mm (the project's own minimum) for a conductor that carries nothing; one via takes `per_via` A."""
    inputs = {"project_min_mm": 0.2, "project_width_mm": 0.2, "dt_k": 10.0, "t_cu_um": 35.0, "board_mm": 1.6, "plane_area_in2": None,
              "plane_dist_mm": None, "mode": "revised"}
    return {"nets": {net: {"class": "power_rail", "amps": amps, "pad_amps": dict(pad_amps or {}), "clearance_mm": 0.2,
                           "width_mm": {name: wide for name in layers}, "width_min_mm": {name: wide for name in layers},
                           "stub_width_mm": {name: 0.2 for name in layers}, "width_inputs": {name: dict(inputs) for name in layers},
                           "neck": {}, "via": {"diameter": via[0], "drill": via[1], "count": 1, "amps_per_via": per_via},
                           "layers_allowed": list(layers)}}}


def switched(on: bool):
    """The switch on or off for a block - whatever this process tries, and whatever the tree has kept by then."""
    TMP.mkdir(parents=True, exist_ok=True)
    nothing_kept = TMP / "improvements.yaml"
    nothing_kept.write_text("kept: []\n", encoding="utf-8")
    return mock.patch.dict(os.environ, {improve.ENV_TRY: SWITCH if on else "", improve.ENV_FILE: str(nothing_kept)})


def walled(per_via: float = 1.0, wall: bool = True):
    """Pads A and C of N1 (2 A, 0.5 mm for all of it; one via takes `per_via` A), 6 mm apart on F.Cu, and a track of
    another net between them from edge to edge: on F.Cu there is no way, under it on B.Cu there is."""
    board = pads_board([("A", 12, 15, "N1"), ("C", 18, 15, "N1")])
    if wall:
        board.add_track("WALL", "F.Cu", (15.0, 10.7), (15.0, 19.3), 0.2)
    router = Router(board, Rules(board, None, None), current_rules("N1", 2.0, 0.5, per_via=per_via))
    pours = Pours(router)
    router.guards = [pours]
    return board, router, pours


def vias_of(board) -> list:
    return sorted((round(via.x, 3), round(via.y, 3)) for via in board.vias if via.net == "N1")


def partners(board, pitch: float) -> list:
    """For every via of N1: how many other vias of N1 stand within `pitch` of it."""
    places = vias_of(board)
    return [sum(1 for other in places if other != place and ((other[0] - place[0]) ** 2 + (other[1] - place[1]) ** 2) ** 0.5 <= pitch)
            for place in places]


class WhereTheViasOfAGroupStand(unittest.TestCase):
    def test_along_the_connections_own_pieces_first_then_across_then_beyond(self):
        rows = group_sites((14.0, 15.0), [(12.0, 15.0), (14.0, 17.0)], 0.85, 1)          # it came from the left and goes on down
        self.assertEqual([[(round(x, 3), round(y, 3)) for x, y in row] for row in rows],
                         [[(13.15, 15.0)], [(14.0, 15.85)], [(14.0, 14.15)], [(14.85, 15.0)]])
        rows = group_sites((14.0, 15.0), [(12.0, 15.0), (16.0, 15.0)], 0.85, 2)          # straight on: two more, in a row
        self.assertEqual([[(round(x, 3), round(y, 3)) for x, y in row] for row in rows],
                         [[(13.15, 15.0), (12.3, 15.0)], [(14.85, 15.0), (15.7, 15.0)], [(14.0, 14.15), (14.0, 13.3)],
                          [(14.0, 15.85), (14.0, 16.7)]])
        self.assertEqual(group_sites((1.0, 1.0), [None, None], 0.85, 1), [])             # no piece to go by
        self.assertEqual(group_sites((1.0, 1.0), [(1.0, 1.0), None], 0.85, 1), [])
        askew = group_sites((14.0, 15.0), [(13.0, 14.0), (15.0, 15.0)], 0.85, 1)          # a piece at 45 degrees
        self.assertEqual((round(askew[0][0][0], 3), round(askew[0][0][1], 3)), (13.399, 14.399))
        self.assertEqual(len(askew), 8)                                                  # every direction once

    def test_a_stretch_a_piece_covers_already(self):
        piece = {"start": (12.0, 15.0), "end": (14.0, 15.0)}
        self.assertTrue(power._lies_on(piece, (14.0, 15.0), (13.15, 15.0)))
        self.assertFalse(power._lies_on(piece, (14.0, 15.0), (14.85, 15.0)))             # beyond its end
        self.assertFalse(power._lies_on(piece, (14.0, 15.0), (14.0, 15.85)))             # off its line
        self.assertFalse(power._lies_on(None, (0.0, 0.0), (1.0, 1.0)))
        self.assertFalse(power._lies_on({"start": (1.0, 1.0), "end": (1.0, 1.0)}, (1.0, 1.0), (1.0, 1.0)))


class AGroupForEveryViaOfAConnection(unittest.TestCase):
    """`give_groups` on a connection laid by hand: F.Cu to (13.5, 15), a via, B.Cu under the wall to (16.5, 15), a via,
    F.Cu to the other pad - the copper of pcbx/tests/test_route_critical.py that the judge names twice ('vias', 2,
    'the only way') while each layer change has ONE via."""

    WAY = [{"kind": "track", "net": "N1", "layer": "F.Cu", "start": (12.0, 15.0), "end": (13.5, 15.0), "width": 0.5},
           {"kind": "via", "net": "N1", "at": (13.5, 15.0), "size": 0.6, "drill": 0.3, "layers": ("F.Cu", "B.Cu")},
           {"kind": "track", "net": "N1", "layer": "B.Cu", "start": (13.5, 15.0), "end": (16.5, 15.0), "width": 0.5},
           {"kind": "via", "net": "N1", "at": (16.5, 15.0), "size": 0.6, "drill": 0.3, "layers": ("F.Cu", "B.Cu")},
           {"kind": "track", "net": "N1", "layer": "F.Cu", "start": (16.5, 15.0), "end": (18.0, 15.0), "width": 0.5}]

    def laid(self):
        board, router, pours = walled()
        transaction = Transaction(router)
        transaction.lay([dict(piece) for piece in self.WAY])
        return board, router, pours, transaction.commit()

    def test_the_single_vias_are_what_the_judge_names_and_the_groups_are_not(self):
        board, router, pours, _items = self.laid()
        self.assertEqual({(entry["kind"], entry["needs"]) for entry in small_for_the_judge(router, "N1")}, {("vias", 2)})
        items, why = give_groups(router, pours, "N1", self.WAY, 2, None)
        self.assertEqual(why, "")
        self.assertEqual(sorted(type(item).__name__ for item in items), ["Track", "Track", "Via", "Via"])
        self.assertEqual(len(vias_of(board)), 4)
        pitch = 0.6 + float(router.fields.hole_to_hole) + 2 * float(router.grid.step)
        self.assertEqual(partners(board, pitch), [1, 1, 1, 1])                           # two groups of two
        for item in items:                                                               # every new piece joins two vias, at the
            if type(item).__name__ == "Track":                                           # connection's own width, on the layer
                self.assertEqual(round(item.width, 3), 0.5)                              # that had no copper between them
                self.assertIn((round(item.start[0], 3), round(item.start[1], 3)), vias_of(board))
                self.assertIn((round(item.end[0], 3), round(item.end[1], 3)), vias_of(board))
        self.assertEqual(small_for_the_judge(router, "N1"), [])                          # E10 and E11 on the judge's own graph
        self.assertEqual(len(router.groups("N1")), 1)
        self.assertTrue(all(item in router.laid for item in items))

    def test_where_a_group_finds_no_room_nothing_of_the_groups_is_left(self):
        board, router, pours, items = self.laid()
        refuse = [{"type": "clearance", "other": "a wall of the test", "value": 0.1, "limit": 0.2, "at": (13.0, 15.0), "index": 0}]
        with mock.patch.object(router, "_problems", return_value=refuse):
            laid, why = give_groups(router, pours, "N1", self.WAY, 2, None)
        self.assertEqual(laid, [])
        self.assertIn("no room for 2 vias at (13.5, 15): clearance against a wall of the test (0.1 mm, needs 0.2 mm)", why)
        self.assertEqual(len(vias_of(board)), 2)                                         # the connection's own two stand
        self.assertEqual([item for item in router.laid if item not in items], [])
        # the second via's group cannot be built: the first one's, laid already, goes again
        calls = {"count": 0}
        real = router._problems

        def first_only(candidates):
            calls["count"] += 1
            return real(candidates) if calls["count"] == 1 else refuse

        with mock.patch.object(router, "_problems", side_effect=first_only):
            laid, why = give_groups(router, pours, "N1", self.WAY, 2, None)
        self.assertEqual(laid, [])
        self.assertIn("no room for 2 vias at (16.5, 15)", why)
        self.assertEqual(len(vias_of(board)), 2)

    def test_a_via_on_an_end_of_the_connection_has_no_group(self):
        board, router, pours, _items = self.laid()
        laid, why = give_groups(router, pours, "N1", self.WAY[1:], 2, None)              # the way begins with its via
        self.assertEqual(laid, [])
        self.assertIn("stands on an end of the connection", why)


class ThroughThePlaneOfAnotherNet(unittest.TestCase):
    """give_groups where the fields know copper of another net under the layer change (a plane, a region): the fields'
    own word - Fields.zone_verdict with the group's other vias taken as laid - is the test's here: it lets a single via
    stand anywhere and wants 1.2 mm between two vias of one layer change (copper of the plane between their antipads)."""

    WAY = AGroupForEveryViaOfAConnection.WAY

    def laid(self):
        board, router, pours = walled()
        transaction = Transaction(router)
        transaction.lay([dict(piece) for piece in self.WAY])
        transaction.commit()
        return board, router, pours

    def asked(self, router, wants_mm: float, questions: list):
        def verdict(net, at, size, clearance, earlier=()):
            questions.append((tuple(round(value, 3) for value in at), len(earlier)))
            near = [spot for spot, _size, _net in earlier if math.hypot(at[0] - spot[0], at[1] - spot[1]) < wants_mm]
            return "plane of GND on In1.Cu: two vias of one connection closer than the copper between them has to be wide" if near else None

        area = types.SimpleNamespace(window=(0, 0, 0, 0), net_id=-1, depth=None, clearance=0.0, thickness=0.2, kind="plane",
                                     net="GND", number=1, width=None)
        return mock.patch.object(router.fields, "areas", [area]), mock.patch.object(type(router.fields), "zone_verdict",
                                                                                   side_effect=verdict)

    def nearest(self, board) -> list:
        """For every via of N1: the distance to the nearest other one."""
        places = vias_of(board)
        return [round(min(math.hypot(other[0] - place[0], other[1] - place[1]) for other in places if other != place), 3)
                for place in places]

    def test_the_groups_vias_stand_apart_where_the_plane_needs_its_copper_between_them(self):
        board, router, pours = self.laid()
        questions: list = []
        areas, verdict = self.asked(router, 1.2, questions)
        with areas, verdict:
            items, why = give_groups(router, pours, "N1", self.WAY, 2, None)
        self.assertEqual(why, "")
        self.assertEqual(len(vias_of(board)), 4)
        pitch = 0.6 + float(router.fields.hole_to_hole)
        for distance in self.nearest(board):                                             # at the first wider distance: the
            self.assertGreaterEqual(distance, 1.2)                                       # group's own + 0.6 mm, on the grid
            self.assertLessEqual(distance, pitch + 0.6 + 2 * float(router.grid.step))
        self.assertTrue(any(taken == 1 for _at, taken in questions))                     # a further via was asked WITH the first
        self.assertEqual(small_for_the_judge(router, "N1"), [])                          # two vias a layer change, joined
        self.assertEqual(len(router.groups("N1")), 1)

    def test_where_no_row_has_room_apart_the_row_at_the_groups_own_distance_is_taken_as_it_is(self):
        board, router, pours = self.laid()
        questions: list = []
        areas, verdict = self.asked(router, 99.0, questions)                             # no two vias may stand "apart" anywhere
        with areas, verdict:
            items, why = give_groups(router, pours, "N1", self.WAY, 2, None)
        self.assertEqual(why, "")
        self.assertEqual(len(vias_of(board)), 4)
        pitch = 0.6 + float(router.fields.hole_to_hole)
        for distance in self.nearest(board):
            self.assertLessEqual(distance, pitch + 2 * float(router.grid.step))          # the group's own distance
        self.assertEqual(small_for_the_judge(router, "N1"), [])


class TheConnectionThatNeededALayerChange(unittest.TestCase):
    def test_without_the_switch_it_is_open_with_v1s_sentence(self):
        with switched(False):
            board, router, pours = walled()
            result = route_power_net(router, pours, "N1")
        self.assertEqual((result["routed"], result["open"]), (0, 1))
        self.assertIn("without a layer change: its current needs 2 vias at one and the router lays single vias", result["reasons"][0])
        self.assertEqual(vias_of(board), [])
        self.assertNotIn("via_groups", result)

    def test_with_the_switch_it_is_laid_with_a_group_at_each_layer_change(self):
        with switched(True):
            board, router, pours = walled()
            result = route_power_net(router, pours, "N1")
        self.assertEqual((result["routed"], result["open"], result["reasons"]), (1, 0, []))
        self.assertEqual(result["via_groups"], 2)                                        # down under the wall, and up again
        self.assertEqual(len(vias_of(board)), 4)
        pitch = 0.6 + float(router.fields.hole_to_hole) + 2 * float(router.grid.step)
        self.assertEqual(partners(board, pitch), [1, 1, 1, 1])
        self.assertEqual(small_for_the_judge(router, "N1"), [])
        self.assertEqual(len(router.groups("N1")), 1)
        self.assertTrue(all(item in router.laid for item in result["items"]))

    def test_where_the_group_finds_no_room_the_connection_is_taken_back_and_says_what_was_missing(self):
        with switched(True):
            board, router, pours = walled()
            with mock.patch.object(power, "give_groups", return_value=([], "no room for 2 vias at (13.5, 15): the test's wall")):
                result = route_power_net(router, pours, "N1")
        self.assertEqual((result["routed"], result["open"]), (0, 1))
        self.assertIn("no path", result["reasons"][0])
        self.assertIn("a layer change of its current needs 2 vias at one, and no room for 2 vias at (13.5, 15): the test's wall",
                      result["reasons"][0])
        self.assertNotIn("the router lays single vias", result["reasons"][0])
        self.assertEqual((vias_of(board), [track for track in board.tracks if track.net == "N1"], router.laid), ([], [], []))

    def test_where_no_way_leads_there_with_layer_changes_either_it_says_so(self):
        """The wall on BOTH layers: a group would be laid, but there is no way to lay one. v1's sentence 'the router lays
        single vias' is not true of such a run (esc_gate_driver's 12V in the proof of 2026-12-08: boxed in on every
        layer)."""
        with switched(True):
            board = pads_board([("A", 12, 15, "N1"), ("C", 18, 15, "N1")])
            for layer in ("F.Cu", "B.Cu"):
                board.add_track("WALL", layer, (15.0, 10.7), (15.0, 19.3), 0.2)
            router = Router(board, Rules(board, None, None), current_rules("N1", 2.0, 0.5, per_via=1.0))
            pours = Pours(router)
            router.guards = [pours]
            result = route_power_net(router, pours, "N1")
        self.assertEqual((result["routed"], result["open"]), (0, 1))
        self.assertTrue(result["reasons"][0].startswith("no path") or ": no path" in result["reasons"][0], result["reasons"][0])
        self.assertIn("a layer change of its current needs 2 vias at one, and the search finds no way with layer changes either",
                      result["reasons"][0])
        self.assertNotIn("the router lays single vias", result["reasons"][0])
        self.assertEqual((vias_of(board), router.laid), ([], []))

    def test_a_current_one_via_carries_and_a_way_on_its_own_layer_never_ask_the_switch(self):
        for per_via, wall in ((10.0, True), (1.0, False)):
            with switched(True):
                improve._used[:] = [name for name in improve._used if name != SWITCH]
                board, router, pours = walled(per_via=per_via, wall=wall)
                result = route_power_net(router, pours, "N1")
                self.assertEqual((result["routed"], result["open"]), (1, 0), (per_via, wall))
                self.assertNotIn(SWITCH, improve.used(), (per_via, wall))
                self.assertNotIn("via_groups", result)
                self.assertEqual(len(vias_of(board)), 2 if wall else 0)                  # one via a layer change is enough there


class OffThePlacesWhereOneViaStandsAlone(unittest.TestCase):
    """`alone_sites` on a field of our own: step 0.05 mm, a via of 0.6 mm, 0.25 mm hole to hole - the vias of a group
    stand 17 cells apart along the grid and 12 cells each way on a diagonal."""

    PARAMETERS = {"via": (0.6, 0.3), "clearance": 0.2}

    def router_of(self, ok, layers=("F.Cu", "In1.Cu", "B.Cu"), smd=None, in_pad=False):
        """`smd`: the fields' distance (mm) from every cell to the nearest SMD pad - none near, where it is not given."""
        self.asked = {}

        def via_ok(net, size, drill, clearance, slack, in_pad):
            self.asked.update(net=net, size=size, drill=drill, clearance=clearance, slack=slack, in_pad=in_pad)
            return ok

        far = np.full(np.asarray(ok).shape, np.inf, dtype=np.float32) if smd is None else smd
        return types.SimpleNamespace(fields=types.SimpleNamespace(via_ok=via_ok, hole_to_hole=0.25, smd=far),
                                     grid=types.SimpleNamespace(step=0.05), in_pad=in_pad, layers=list(layers))

    def field(self):
        ok = np.zeros((80, 80), dtype=np.uint8)
        for cell in ((30, 10),                          # nothing near it
                     (30, 30), (30, 47), (30, 64),      # three in a row along x, 17 cells apart
                     (10, 40), (22, 52),                # two on a diagonal, 12 cells each way
                     (60, 20), (60, 36)):               # two that stand 16 cells apart: too near for a group
            ok[cell] = 1
        return ok

    def cells(self, field) -> list:
        return sorted(map(tuple, np.argwhere(field).tolist()))

    def test_the_eight_directions_of_the_grid(self):
        rows = power.compass_sites((14.0, 15.0), 0.85, 2)
        self.assertEqual(len(rows), 8)
        self.assertEqual([(round(x, 3), round(y, 3)) for x, y in rows[0]], [(14.85, 15.0), (15.7, 15.0)])
        for row in rows:
            self.assertEqual(len(row), 2)
            for number, (x, y) in enumerate(row, start=1):
                self.assertAlmostEqual(math.hypot(x - 14.0, y - 15.0), 0.85 * number, places=9)
        self.assertEqual(len({(round(row[0][0], 6), round(row[0][1], 6)) for row in rows}), 8)       # every direction once

    def test_a_field_moved_by_cells(self):
        field = np.zeros((3, 4), dtype=bool)
        field[1, 2] = True
        self.assertEqual(self.cells(power._shifted(field, 0, 1)), [(1, 1)])              # out[y, x] = field[y, x + 1]
        self.assertEqual(self.cells(power._shifted(field, 1, 0)), [(0, 2)])
        self.assertEqual(self.cells(power._shifted(field, -1, -1)), [(2, 3)])
        self.assertEqual(self.cells(power._shifted(field, 0, 0)), [(1, 2)])
        self.assertFalse(power._shifted(field, 0, 9).any())                              # beyond the edge: nothing
        self.assertFalse(power._shifted(field, -2, 0).any())

    def test_a_cell_is_alone_where_no_further_via_fits_at_the_groups_distance(self):
        router = self.router_of(self.field())
        alone = power.alone_sites(router, "N1", self.PARAMETERS, 2)
        self.assertEqual(alone.dtype, np.bool_)
        self.assertEqual(self.cells(alone), [(30, 10), (60, 20), (60, 36)])
        self.assertEqual((self.asked["net"], self.asked["size"], self.asked["drill"], self.asked["clearance"], self.asked["in_pad"]),
                         ("N1", 0.6, 0.3, 0.2, False))
        self.assertAlmostEqual(self.asked["slack"], 0.025)                               # the slack of the search's second round
        # three at one: a row of two more FROM the first via, in one direction - the middle one of three has none
        three = power.alone_sites(router, "N1", self.PARAMETERS, 3)
        self.assertEqual(self.cells(three), [(10, 40), (22, 52), (30, 10), (30, 47), (60, 20), (60, 36)])

    def test_a_cell_whose_partner_would_stand_with_its_hole_at_a_pad_is_alone(self):
        """The field of one via lets a hole touch a pad (it is asked at the search's slack); a group's via is refused
        there (hole_at_a_pad) - so such a cell is no partner, and no first via of a group either."""
        pairs = np.zeros((80, 80), dtype=np.uint8)
        pairs[30, 30] = pairs[30, 47] = 1
        self.assertEqual(self.cells(power.alone_sites(self.router_of(pairs), "N1", self.PARAMETERS, 2)), [])
        smd = np.full((80, 80), np.inf, dtype=np.float32)
        smd[30, 47] = 0.15                                                               # the hole's edge on a pad's edge
        self.assertEqual(self.cells(power.alone_sites(self.router_of(pairs, smd=smd), "N1", self.PARAMETERS, 2)),
                         [(30, 30), (30, 47)])
        smd[30, 47] = 0.15 + 2 * power.GROUP_PAD_GAP_MM                                  # off it: a place like any other
        self.assertEqual(self.cells(power.alone_sites(self.router_of(pairs, smd=smd), "N1", self.PARAMETERS, 2)), [])
        smd[30, 47] = 0.0                                                                # the owner allows vias in pads
        self.assertEqual(self.cells(power.alone_sites(self.router_of(pairs, smd=smd, in_pad=True), "N1", self.PARAMETERS, 2)), [])

    def test_the_cells_are_closed_on_the_layers_that_are_not_an_ends(self):
        router = self.router_of(self.field())
        sources, targets = {(0, 30, 5): None}, {(0, 30, 70): None}
        closed = power._off_the_alone_sites(router, "N1", sources, targets, self.PARAMETERS, 2)
        self.assertEqual(closed.shape, (3, 80, 80))
        self.assertFalse(closed[0].any())                                                # the ends' own layer: tracks pass as before
        for layer in (1, 2):
            self.assertEqual(self.cells(closed[layer]), [(30, 10), (60, 20), (60, 36)])
        # ends on every layer of the board: nothing can be closed; and no cell that stands alone: nothing to close
        self.assertIsNone(power._off_the_alone_sites(router, "N1", {(0, 30, 5): None}, {(1, 30, 70): None, (2, 30, 70): None},
                                                     self.PARAMETERS, 2))
        pairs = np.zeros((80, 80), dtype=np.uint8)
        pairs[30, 30] = pairs[30, 47] = 1
        self.assertIsNone(power._off_the_alone_sites(self.router_of(pairs), "N1", sources, targets, self.PARAMETERS, 2))


class TheSecondSearch(unittest.TestCase):
    """connect_with_groups through route_power_net on the walled board: the group of a first search is refused by the
    test, and the cells round the vias that search laid are named as standing alone."""

    def run_with(self, refuse_every_time: bool):
        board, router, pours = walled()
        real_give = power.give_groups
        seen = {"ways": [], "whys": [], "masks": []}

        def give(router_, pours_, net, candidates, count, amps):
            vias = [candidate["at"] for candidate in candidates if candidate["kind"] == "via"]
            seen["ways"].append([router.grid.cell(*place) for place in vias])
            if len(seen["ways"]) == 1 or refuse_every_time:
                seen["whys"].append(f"no room for 2 vias at ({vias[0][0]:g}, {vias[0][1]:g}): the test's wall")
                return [], seen["whys"][-1]
            return real_give(router_, pours_, net, candidates, count, amps)

        def alone(router_, net, parameters, count):
            mask = np.zeros(router.fields.d1.shape[1:], dtype=bool)
            for ix, iy in seen["ways"][-1]:                                              # eight cells round each via of the
                mask[max(0, iy - 8):iy + 9, max(0, ix - 8):ix + 9] = True                # search before: no via there again
            seen["masks"].append(mask)
            return mask

        with mock.patch.object(power, "give_groups", side_effect=give), mock.patch.object(power, "alone_sites", side_effect=alone):
            result = route_power_net(router, pours, "N1")
        return board, router, result, seen

    def test_where_the_first_place_has_no_room_the_connection_is_searched_once_more_off_the_cells_that_stand_alone(self):
        with switched(True):
            board, router, result, seen = self.run_with(refuse_every_time=False)
        self.assertEqual((result["routed"], result["open"], result["reasons"]), (1, 0, []))
        self.assertEqual((len(seen["ways"]), len(seen["masks"])), (2, 1))                # two searches, the cells asked once
        self.assertEqual(len(seen["ways"][0]), 2)
        for ix, iy in seen["ways"][1]:                                                   # the second search laid no via on a
            self.assertFalse(seen["masks"][0][iy, ix], (ix, iy))                         # cell that was named
        self.assertEqual(result["via_groups"], len(seen["ways"][1]))
        self.assertEqual(len(vias_of(board)), 2 * len(seen["ways"][1]))                  # every layer change with its two
        self.assertEqual(small_for_the_judge(router, "N1"), [])
        self.assertEqual(len(router.groups("N1")), 1)

    def test_where_the_second_search_finds_no_room_either_it_is_open_with_what_the_first_place_missed(self):
        with switched(True):
            board, router, result, seen = self.run_with(refuse_every_time=True)
        self.assertEqual((result["routed"], result["open"]), (0, 1))
        # route_power_net tries the connection from each of its two ends: EACH try is searched once more, never a third time
        self.assertGreaterEqual(len(seen["masks"]), 1)
        self.assertEqual(len(seen["ways"]), 2 * len(seen["masks"]))
        for number, mask in enumerate(seen["masks"]):
            for ix, iy in seen["ways"][2 * number + 1]:                                  # every second search kept its vias off
                self.assertFalse(mask[iy, ix], (number, ix, iy))                         # the cells its first one had named
        firsts = seen["whys"][0::2]                                                      # what the FIRST place of a try missed
        self.assertTrue(any("a layer change of its current needs 2 vias at one, and " + why in result["reasons"][0] for why in firsts),
                        (result["reasons"][0], firsts))
        self.assertIn("no path", result["reasons"][0])                                   # the search's own reason leads
        self.assertNotIn("the router lays single vias", result["reasons"][0])
        self.assertEqual((vias_of(board), [track for track in board.tracks if track.net == "N1"], router.laid), ([], [], []))


class NoHoleOfAGroupAtAPad(unittest.TestCase):
    """CHECKER-2's finding of 2026-12-08 (esc_gate_driver, 12V: the second via of a group with its hole's edge on the
    edge of D3.2, a pad of its own net - no clearance speaks there): the judge counts a hole that TOUCHES a pad as a
    via in it (HR-MFG-03), the exact check only one that overlaps it. The board is the walled one with a third pad P
    where the test puts it."""

    WAY = AGroupForEveryViaOfAConnection.WAY

    def with_pad(self, x: float, y: float, net: str = "N1"):
        board = pads_board([("A", 12, 15, "N1"), ("C", 18, 15, "N1"), ("P", x, y, net)])
        board.add_track("WALL", "F.Cu", (15.0, 10.7), (15.0, 19.3), 0.2)
        router = Router(board, Rules(board, None, None), current_rules("N1", 2.0, 0.5, per_via=1.0))
        pours = Pours(router)
        router.guards = [pours]
        return board, router, pours

    def laid(self, x: float, y: float):
        board, router, pours = self.with_pad(x, y)
        transaction = Transaction(router)
        transaction.lay([dict(piece) for piece in self.WAY])
        transaction.commit()
        return board, router, pours

    def test_a_hole_that_touches_a_pad_stands_at_it(self):
        _board, router, _pours = self.with_pad(13.0, 12.0, net="WALL")                    # P: 12.7 .. 13.3 x 11.7 .. 12.3
        self.assertEqual(power.hole_at_a_pad(router, "N1", (13.0, 12.45), 0.3), "P.1")    # the hole's edge on the pad's edge
        self.assertEqual(power.hole_at_a_pad(router, "N1", (13.0, 12.40), 0.3), "P.1")    # in it
        self.assertEqual(power.hole_at_a_pad(router, "N1", (13.0, 12.4505), 0.3), "P.1")  # nearer than GROUP_PAD_GAP_MM
        self.assertIsNone(power.hole_at_a_pad(router, "N1", (13.0, 12.47), 0.3))          # 0.02 mm off it
        self.assertIsNone(power.hole_at_a_pad(router, "N1", (13.0, 12.55), 0.4))          # further off, a larger hole: 0.05 mm
        self.assertEqual(power.hole_at_a_pad(router, "N1", (13.0, 12.55), 0.5), "P.1")    # ... and one that reaches the edge
        self.assertEqual(power.hole_at_a_pad(router, "N1", (12.0, 15.45), 0.3), "A.1")    # a pad of the via's own net is a pad
        self.assertIsNone(power.hole_at_a_pad(router, "N1", (15.0, 15.0), 0.3))           # no pad near

    def test_a_tab_of_the_vias_own_net_and_an_owner_who_allows_vias_in_pads(self):
        _board, router, _pours = self.with_pad(13.0, 12.0, net="WALL")
        with mock.patch.object(router.exact, "tabs", {"A.1": "N1"}):                      # the owner's `via_in_pad: tabs`
            self.assertIsNone(power.hole_at_a_pad(router, "N1", (12.0, 15.0), 0.3))       # a via of its net may stand in it
            self.assertEqual(power.hole_at_a_pad(router, "WALL", (12.0, 15.0), 0.3), "A.1")
            self.assertEqual(power.hole_at_a_pad(router, "N1", (18.0, 15.0), 0.3), "C.1")  # the other pad is no tab
        self.assertEqual(power.hole_at_a_pad(router, "N1", (12.0, 15.0), 0.3), "A.1")
        with mock.patch.object(router, "in_pad", True):
            self.assertIsNone(power.hole_at_a_pad(router, "N1", (12.0, 15.0), 0.3))
            self.assertIsNone(power.hole_at_a_pad(router, "N1", (13.0, 12.4), 0.3))

    def first_place(self):
        """Where the first row of a group puts its via beside the way's first via (13.5, 15): along the piece it came
        on, at the group's distance, on the grid."""
        _board, router, _pours = walled()
        step = float(router.grid.step)
        pitch = math.ceil((0.6 + float(router.fields.hole_to_hole)) / step - 1e-9) * step
        place = router.grid.xy(*router.grid.cell(13.5 - pitch, 15.0))
        return float(place[0]), float(place[1])

    def test_a_row_whose_further_via_would_touch_a_pad_is_no_row(self):
        first = self.first_place()
        rounded = (round(first[0], 3), round(first[1], 3))
        pad_at = (first[0], first[1] + 0.45)                                             # P's lower edge on that hole's edge
        # the exact check alone lets the row through - a touch is no overlap for it: the via stands at the pad
        board, router, pours = self.laid(*pad_at)
        with mock.patch.object(power, "hole_at_a_pad", return_value=None):
            items, why = give_groups(router, pours, "N1", self.WAY, 2, None)
        self.assertEqual(why, "")
        self.assertIn(rounded, vias_of(board))
        self.assertEqual(power.hole_at_a_pad(router, "N1", first, 0.3), "P.1")
        # asked, that row is none: the group stands in another direction, and no hole of the net at a pad
        board, router, pours = self.laid(*pad_at)
        items, why = give_groups(router, pours, "N1", self.WAY, 2, None)
        self.assertEqual(why, "")
        self.assertEqual(len(vias_of(board)), 4)
        self.assertNotIn(rounded, vias_of(board))
        for via in board.vias:
            self.assertIsNone(power.hole_at_a_pad(router, "N1", (via.x, via.y), via.drill), (via.x, via.y))
        self.assertEqual(partners(board, 0.6 + float(router.fields.hole_to_hole) + 2 * float(router.grid.step)), [1, 1, 1, 1])

    def test_where_every_row_would_touch_a_pad_the_group_says_which(self):
        first = self.first_place()
        board, router, pours = self.laid(first[0], first[1] + 0.45)
        with mock.patch.object(power, "hole_at_a_pad", side_effect=lambda router_, net, at, drill: None if at == (13.5, 15.0) else "P.1"):
            items, why = give_groups(router, pours, "N1", self.WAY, 2, None)
        self.assertEqual(items, [])
        self.assertIn("no room for 2 vias at (13.5, 15): the hole of one would stand at pad P.1 (HR-MFG-03", why)
        self.assertEqual(len(vias_of(board)), 2)                                         # the connection's own two stand

    def test_no_group_is_built_on_a_via_that_stands_at_a_pad_itself(self):
        board, router, pours = self.laid(13.5, 15.45)                                    # P's lower edge on the first via's hole
        items, why = give_groups(router, pours, "N1", self.WAY, 2, None)
        self.assertEqual(items, [])
        self.assertIn("the via at (13.5, 15) stands with its hole at pad P.1: no group is built on a via in a pad (HR-MFG-03)", why)
        self.assertEqual(len(vias_of(board)), 2)


class TheTryOfAnAreasRound(unittest.TestCase):
    """What pcbx.route.power gives THE ONE COMPARISON of every 'one more try' of an area's round (pcbx.area.tries,
    D-077): `asks_for_groups` - does a failing row of the plain round ask for this try - and `trying()` - the round
    routed once more with it; `groups_on(router)` is what the router itself asks. The comparison (fewer failing rows,
    no type of DRC error more, which round stood) is not in pcbx.route.power and is not tested here."""

    ASKS = {"net": "12V", "ends": ["C1.1", "U1.3"], "reason": "no_path",
            "said": "no path: the pads cannot be reached on the allowed layers - without a layer change: its current needs 2 vias "
                    "at one and the router lays single vias"}
    OTHER = {"net": "SIG", "ends": ["R1.1", "R2.1"], "reason": "no_path", "said": "no path: hemmed in by net:GND"}

    def test_the_router_of_an_area_lays_groups_only_inside_the_try(self):
        board_router = types.SimpleNamespace(area=None)                                  # `pcbx route`: the judge stands behind it
        area_router = types.SimpleNamespace(area=object())                               # pcbx.route.confined sets `router.area`
        with switched(True):
            self.assertTrue(power.groups_on())                                           # no router named: the board's own
            self.assertEqual((power.groups_on(board_router), power.groups_on(area_router)), (True, False))
            with power.trying():
                self.assertEqual((power.groups_on(board_router), power.groups_on(area_router)), (True, True))
                with power.trying():                                                     # it nests
                    self.assertTrue(power.groups_on(area_router))
                self.assertTrue(power.groups_on(area_router))
            self.assertFalse(power.groups_on(area_router))
            with self.assertRaises(KeyError):
                with power.trying():
                    raise KeyError("the round broke")
            self.assertFalse(power.groups_on(area_router))                               # a broken round leaves it clean
        with switched(False):
            self.assertFalse(power.groups_on())
            with power.trying():
                self.assertEqual((power.groups_on(board_router), power.groups_on(area_router)), (False, False))

    def test_in_an_area_the_connection_gets_its_groups_only_inside_the_try(self):
        """route_power_net on the walled board with a router that is an area's (`router.area`): outside the try of a round
        it is v1's answer though the switch is on - whoever calls pcbx.route.confined, with or without the rounds' try."""
        with switched(True):
            board, router, pours = walled()
            router.area = types.SimpleNamespace(nets={"N1"})
            result = route_power_net(router, pours, "N1")
            self.assertEqual((result["routed"], result["open"]), (0, 1))
            self.assertIn("its current needs 2 vias at one and the router lays single vias", result["reasons"][0])
            self.assertEqual(vias_of(board), [])
            self.assertNotIn("via_groups", result)
            board, router, pours = walled()
            router.area = types.SimpleNamespace(nets={"N1"})
            with power.trying():
                result = route_power_net(router, pours, "N1")
            self.assertEqual((result["routed"], result["open"], result["via_groups"]), (1, 0, 2))
            self.assertEqual(len(vias_of(board)), 4)

    def test_the_rows_of_a_round_that_ask_for_the_try(self):
        result = {"open": [self.ASKS, self.OTHER], "exits": [{"net": "X", "ok": False}, {"net": "Y", "ok": True}]}
        self.assertEqual(power.asks_for_groups(result), ["12V | C1.1 - U1.3"])
        self.assertEqual(power.asks_for_groups({"open": [self.OTHER]}), [])
        self.assertEqual(power.asks_for_groups({}), [])
        # a row whose group found no room says what was missing - it does not ask again
        tried = dict(self.ASKS, said="no path - a layer change of its current needs 2 vias at one, and no room for 2 vias at (1, 2)")
        self.assertEqual(power.asks_for_groups({"open": [tried]}), [])
        # the row's `reason` is read where it has no sentence of its own
        bare = {"net": "5V", "ends": ["L1.2", "U5.3"], "reason": self.ASKS["said"]}
        self.assertEqual(power.asks_for_groups({"open": [bare, self.OTHER]}), ["5V | L1.2 - U5.3"])

    def test_the_route_of_the_walled_board_asks_as_the_rows_of_an_area_do(self):
        """The sentence `asks_for_groups` looks for is the one route_power_net writes where the groups are off."""
        with switched(False):
            board, router, pours = walled()
            result = route_power_net(router, pours, "N1")
        row = {"net": "N1", "ends": ["A.1", "C.1"], "said": result["reasons"][0]}
        self.assertEqual(power.asks_for_groups({"open": [row]}), ["N1 | A.1 - C.1"])

    def test_the_comparison_of_a_try_is_not_written_a_second_time_here(self):
        """D-077: the try's owner hands in what asks and how the round is routed with it - pcbx.area.tries takes these
        by name (a tree without them has no such try) and holds the one comparison."""
        self.assertEqual(power.VIA_GROUP_SWITCH, SWITCH)
        for name in ("asks_for_groups", "trying", "groups_on"):
            self.assertTrue(callable(getattr(power, name, None)), name)
        for gone in ("round_with_groups", "errors_of_round", "failing_rows", "plain"):
            self.assertFalse(hasattr(power, gone), gone)


if __name__ == "__main__":
    unittest.main()
