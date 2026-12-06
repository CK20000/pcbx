"""
B-307 - pcbx.route.connectivity: which copper is joined and which connections are open, without calling KiCad.
Written by BUILDER-B for BUILDER-A's router core, to BUILDER-A's acceptance of 2026-12-01:

  1. The open connections are KiCad's, per net, on every route row of the benchmark twice - the stripped route
     input and the human original (42 boards, each filled by KiCad first). Measured 2026-12-01 with KiCad 9.0.6:
     equal on 41 of 42. The one difference is KiCad's report, not the count:

         video_4layer, route input   KiCad's DRC lists 499 unconnected items - its report ends there (at most 499
                                     entries for unconnected items and clearance, 199 for every other type).
                                     KiCad's own connectivity (pcbnew GetUnconnectedCount) says 1345 on the same
                                     filled board, and so does Connectivity. The test compares with that number
                                     whenever the report holds 499 entries.

  2. Zone fill that holds no pad, track or via is no piece of a net (KiCad draws no ratsnest line to it), however
     many islands lie on each other; a via in it makes it one; abutting zones of one net are joined. The class
     Fills has KiCad build exactly these cases and compares the counts (esc_rev1 has them: three zones of one net
     on four inner layers of the unrouted board).
  3. Speed on the human-routed H743 (3 671 pieces of copper, 163 pieces of fill with 117 709 corners): build
     0.9 s (limit 3 s); a track or via added or removed in well under 2 ms; the picture after 300 changes is the
     picture of a rebuild.
  4. graph / bridges (asked for by BUILDER-A for the currents through necks, N-011) on a hand-built tree and loop.
  5. CASE-048 (KiCad's report is capped): AgainstKiCad.test_case_048_kicads_report_ends_at_499_entries_and_the_
     count_of_the_copper_does_not.

The classes Pieces, UnusedLayers and Graph need no KiCad. PCBX_QUICK=1 skips the others.
"""
import json
import os
import random
import shutil
import time
import unittest
import uuid
from pathlib import Path

from pcbx import kicad
from pcbx.board import Board
from pcbx.checker import drc
from pcbx.route.connectivity import Connectivity

ROOT = Path(__file__).resolve().parents[2]
BENCH = ROOT / "bench" / "boards"
SYNTH = BENCH / "synth_led_2layer" / "route" / "synth_led_2layer.kicad_pcb"
SYNTH6 = BENCH / "synth_led_6layer" / "route" / "synth_led_6layer.kicad_pcb"
TMP = ROOT / "tmp" / "builder-b" / "tests"
QUICK = os.environ.get("PCBX_QUICK") == "1"
REPORT_LIMIT = 499                    # KiCad's DRC lists no more unconnected items than this

# Pads of the synthetic board (all SMD on F.Cu but J1, which is through-hole):
#   +9V         J1.1 (106, 90)   R1.1 (117, 88)   R2.1 (117, 96)   C1.1 (117, 104)
#   GND         J1.2 (106, 95)   D1.1 (127, 88)   R3.2 (129, 96)   C1.2 (119, 104)
#   MID         R2.2 (119, 96)   R3.1 (127, 96)   TP1.1 (134, 104)
#   Net-(D1-A)  R1.2 (119, 88)   D1.2 (129, 88)


def label(item):
    """A name for an item that is the same in two pictures of one board."""
    if isinstance(item, tuple):
        return item
    if hasattr(item, "number"):
        return ("pad", item.name, round(item.pos[0], 4), round(item.pos[1], 4))
    return item.uuid


def picture(connectivity: Connectivity):
    """Everything a caller can ask, in a form that two Connectivity objects of one board can be compared by."""
    pieces = {net: sorted(sorted(map(repr, map(label, group))) for group in connectivity.components(net))
              for net in connectivity.nets()}
    return connectivity.by_net(), pieces


def pads_of(side):
    return sorted(pad.name for pad in side)


class Pieces(unittest.TestCase):
    """Known copper on the stripped synthetic two-layer board."""

    def setUp(self):
        self.board = Board.load(SYNTH)
        self.joined = Connectivity(self.board)

    def lay(self, net, layer, start, end, width=0.2):
        track = self.board.add_track(net, layer, start, end, width)
        self.joined.add(track)
        return track

    def piece_of(self, item):
        for net in self.joined.nets():
            for group in self.joined.components(net):
                if any(member is item for member in group):
                    return group
        return None

    def test_an_unrouted_board_has_one_open_connection_less_than_pads_in_every_net(self):
        self.assertEqual(self.joined.by_net(), {"+9V": 3, "GND": 3, "MID": 2, "Net-(D1-A)": 1})
        self.assertEqual(self.joined.open_count(), 9)
        self.assertEqual(len(self.joined.components("MID")), 3)
        self.assertEqual(self.joined.nets(), ["+9V", "GND", "MID", "Net-(D1-A)"])

    def test_tracks_from_pad_to_pad_close_the_connection_and_removing_one_opens_it(self):
        net = "Net-(D1-A)"
        first = self.lay(net, "F.Cu", (119.0, 88.0), (119.0, 86.0))
        second = self.lay(net, "F.Cu", (119.0, 86.0), (129.0, 86.0))
        self.assertEqual(self.joined.by_net().get(net), 1, "two of three stretches: still open")
        third = self.lay(net, "F.Cu", (129.0, 86.0), (129.0, 88.0))
        self.assertNotIn(net, self.joined.by_net())
        self.assertEqual(self.joined.open_count(), 8)
        whole = self.joined.components(net)
        self.assertEqual(len(whole), 1)
        self.assertEqual(sorted(type(item).__name__ for item in whole[0]), ["Pad", "Pad", "Track", "Track", "Track"])
        self.board.remove(second)
        self.joined.remove(second)
        self.assertEqual(self.joined.by_net().get(net), 1)
        self.assertEqual(sorted(len(group) for group in self.joined.components(net)), [2, 2])
        self.assertTrue(any(item is self.board.pad("R1.2") for item in self.piece_of(first)))
        self.assertTrue(any(item is self.board.pad("D1.2") for item in self.piece_of(third)))

    def test_copper_that_touches_is_joined_and_a_micrometre_of_air_is_not(self):
        # J1.1 is a round pad of 2.4 mm at (106, 90): on the line y = 90 its copper ends at x = 107.2 and 104.8
        pad = self.board.pad("J1.1")
        touching = self.lay("+9V", "F.Cu", (107.299, 90.0), (110.0, 90.0), 0.2)     # its round end reaches 107.199
        apart = self.lay("+9V", "F.Cu", (104.699, 90.0), (102.0, 90.0), 0.2)        # its round end stops at 104.799
        group = self.piece_of(pad)
        self.assertTrue(any(item is touching for item in group), "an overlap of 1 um is a connection")
        self.assertFalse(any(item is apart for item in group), "a gap of 1 um is none")
        self.assertEqual(self.joined.by_net()["+9V"], 4, "the stretch beside the pad is a piece of its own")

    def test_a_track_that_crosses_a_pad_beside_its_centre_is_joined(self):
        # TP1.1 is 1.5 mm square at (134, 104): the track passes 0.6 mm beside the centre and ends far from it
        crossing = self.lay("MID", "F.Cu", (134.6, 100.0), (134.6, 108.0), 0.2)
        self.assertTrue(any(item is self.board.pad("TP1.1") for item in self.piece_of(crossing)))
        self.assertEqual(self.joined.by_net()["MID"], 2)

    def test_layers_are_joined_by_vias_and_through_hole_pads_only(self):
        net = "+9V"
        # on the back from J1.1 (a through-hole pad) to the place under R1.1 (an SMD pad on the front)
        under = self.lay(net, "B.Cu", (106.0, 90.0), (117.0, 88.0))
        self.assertTrue(any(item is self.board.pad("J1.1") for item in self.piece_of(under)))
        self.assertFalse(any(item is self.board.pad("R1.1") for item in self.piece_of(under)))
        self.assertEqual(self.joined.by_net()[net], 3, "copper under an SMD pad does not reach it")
        via = self.board.add_via(net, (117.0, 88.0), 0.6, 0.3)
        self.joined.add(via)
        self.assertTrue(any(item is self.board.pad("R1.1") for item in self.piece_of(under)))
        self.assertEqual(self.joined.by_net()[net], 2)

    def test_copper_of_another_net_never_joins(self):
        # a GND track from GND's own pad D1.1 runs into the pad R1.2 of Net-(D1-A): a short for the DRC, no joint
        stray = self.lay("GND", "F.Cu", (127.0, 88.0), (119.0, 88.0))
        group = self.piece_of(stray)
        self.assertEqual({item.net for item in group}, {"GND"})
        self.assertEqual(self.joined.by_net(), {"+9V": 3, "GND": 3, "MID": 2, "Net-(D1-A)": 1})

    def test_copper_without_a_pad_is_a_piece_of_its_own(self):
        self.lay("MID", "F.Cu", (110.0, 108.0), (112.0, 108.0))
        self.assertEqual(self.joined.by_net()["MID"], 3, "KiCad draws a ratsnest line to a loose stretch as well")

    def test_opens_are_the_shortest_links_between_the_pieces(self):
        opens = self.joined.opens("MID")
        self.assertEqual([entry["gap_mm"] for entry in opens], [8.0, 10.6301])
        first = opens[0]
        self.assertEqual({first["a"].name, first["b"].name}, {"R2.2", "R3.1"})
        self.assertEqual({first["pos_a"], first["pos_b"]}, {(119.0, 96.0), (127.0, 96.0)})
        self.assertEqual((first["net"], first["layer_a"], first["layer_b"]), ("MID", "F.Cu", "F.Cu"))
        # a stretch from R3.1 towards TP1 moves the second link: it now starts at the end of that stretch
        stub = self.lay("MID", "F.Cu", (127.0, 96.0), (127.0, 99.0))
        opens = self.joined.opens("MID")
        self.assertEqual([entry["gap_mm"] for entry in opens], [8.0, 8.6023])
        second = opens[1]
        self.assertTrue(second["a"] is stub or second["b"] is stub)
        self.assertEqual({second["pos_a"], second["pos_b"]}, {(127.0, 99.0), (134.0, 104.0)})
        every = self.joined.opens()
        self.assertEqual(len(every), self.joined.open_count())
        self.assertEqual([entry["gap_mm"] for entry in every], sorted(entry["gap_mm"] for entry in every))

    def test_add_and_remove_give_the_picture_of_a_rebuild(self):
        """300 random changes - tracks between pads, grid points and each other's ends, vias, removals - and after
        every tenth the incremental picture is compared with a new one of the same board."""
        rng = random.Random(7)
        nets = self.board.nets()
        spots = [tuple(pad.pos) for net in nets for pad in self.board.pads(net)]
        spots += [(float(x), float(y)) for x in range(104, 138, 4) for y in range(84, 108, 4)]
        laid = []
        for step in range(300):
            action = rng.random()
            if laid and action < 0.3:
                item = laid.pop(rng.randrange(len(laid)))
                self.board.remove(item)
                self.joined.remove(item)
            elif action < 0.45:
                via = self.board.add_via(rng.choice(nets), rng.choice(spots), 0.6, 0.3)
                self.joined.add(via)
                laid.append(via)
            else:
                start, end = rng.choice(spots), rng.choice(spots)
                if start == end:
                    continue
                track = self.board.add_track(rng.choice(nets), rng.choice(["F.Cu", "B.Cu"]), start, end, 0.2)
                self.joined.add(track)
                laid.append(track)
            if step % 10 == 9:
                self.assertEqual(picture(self.joined), picture(Connectivity(self.board)), f"after step {step}")
        self.joined.rebuild()
        self.assertEqual(picture(self.joined), picture(Connectivity(self.board)))


class UnusedLayers(unittest.TestCase):
    """A via with `remove_unused_layers` on the six-layer synthetic board: KiCad joins a track to it on an inner
    layer only when the track reaches its HOLE (CN_VISITOR: FLASHING::NEVER_FLASHED on such a layer)."""

    def setUp(self):
        self.board = Board.load(SYNTH6)
        self.via = self.board.add_via("MID", (112.0, 108.0), 0.6, 0.3)          # land r 0.30, hole r 0.15
        # copper of the tracks starts 0.175 mm from the via's centre: inside the land, outside the hole
        self.inner = self.board.add_track("MID", "In2.Cu", (112.25, 108.0), (115.0, 108.0), 0.15)
        self.outer = self.board.add_track("MID", "F.Cu", (112.25, 108.0), (115.0, 108.0), 0.15)
        self.centre = self.board.add_track("MID", "In3.Cu", (112.0, 108.0), (112.0, 105.0), 0.15)

    def with_via(self):
        joined = Connectivity(self.board)
        for group in joined.components("MID"):
            if any(item is self.via for item in group):
                return group
        self.fail("the via is in no piece")

    def test_a_via_that_leaves_unused_layers_out_counts_there_with_its_hole(self):
        group = self.with_via()
        self.assertTrue(all(any(item is track for item in group) for track in (self.inner, self.outer, self.centre)),
                        "an ordinary via has its land on every layer")
        self.via.remove_unused = True
        group = self.with_via()
        self.assertFalse(any(item is self.inner for item in group), "beside the hole on an inner layer: not joined")
        self.assertTrue(any(item is self.outer for item in group), "the end layers keep their land")
        self.assertTrue(any(item is self.centre for item in group), "a track that ends in the hole is joined")


class Graph(unittest.TestCase):
    """+9V routed as a tree on the front: J1.1 -t1- junction (112, 92) -t2- R1.1, junction -t3- R2.1 -t4- C1.1."""

    def setUp(self):
        self.board = Board.load(SYNTH)
        add = self.board.add_track
        self.t1 = add("+9V", "F.Cu", (106.0, 90.0), (112.0, 92.0), 0.3)
        self.t2 = add("+9V", "F.Cu", (112.0, 92.0), (117.0, 88.0), 0.3)
        self.t3 = add("+9V", "F.Cu", (112.0, 92.0), (117.0, 96.0), 0.3)
        self.t4 = add("+9V", "F.Cu", (117.0, 96.0), (117.0, 104.0), 0.3)
        self.joined = Connectivity(self.board)

    def necks(self, **kwargs):
        return {entry["item"].uuid: [pads_of(side) for side in entry["sides"]]
                for entry in self.joined.bridges("+9V", **kwargs)}

    def test_the_graph_names_what_touches_what(self):
        graph = self.joined.graph("+9V")
        self.assertEqual(len(graph), 8)                                   # four pads, four tracks
        ident = self.joined.item_id
        self.assertIs(self.joined.item(ident(self.t1)), self.t1)
        touching = {self.joined.item(other) for other in graph[ident(self.t1)]}
        self.assertEqual(touching, {self.board.pad("J1.1"), self.t2, self.t3})
        self.assertEqual({self.joined.item(other) for other in graph[ident(self.board.pad("C1.1"))]}, {self.t4})
        for key, others in graph.items():                                 # the relation holds both ways
            for other in others:
                self.assertIn(key, graph[other])
        self.assertIsNotNone(ident(self.board.pad("TP1.1")), "a pad of another net is in the picture as well")
        self.assertIsNone(ident(object()))
        self.assertAlmostEqual(self.joined.shape(self.t4).area, 8.0 * 0.3 + 3.14159265 * 0.15 ** 2, places=2)

    def test_bridges_are_the_necks_with_the_pads_on_each_side(self):
        self.assertEqual(self.necks(), {
            self.t1.uuid: [["C1.1", "R1.1", "R2.1"], ["J1.1"]],
            self.t2.uuid: [["C1.1", "J1.1", "R2.1"], ["R1.1"]],
            self.t3.uuid: [["C1.1", "R2.1"], ["J1.1", "R1.1"]],
            self.t4.uuid: [["J1.1", "R1.1", "R2.1"], ["C1.1"]]})

    def test_a_second_way_round_leaves_only_the_real_necks(self):
        loop = self.board.add_track("+9V", "F.Cu", (117.0, 88.0), (117.0, 96.0), 0.3)       # R1.1 to R2.1
        self.joined.add(loop)
        self.assertEqual(self.necks(), {self.t1.uuid: [["C1.1", "R1.1", "R2.1"], ["J1.1"]],
                                        self.t4.uuid: [["J1.1", "R1.1", "R2.1"], ["C1.1"]]})
        # the pad of R2.1 is no neck although everything to C1.1 passes over it: the tracks meet on it
        self.assertEqual(self.joined.bridges("+9V", kinds=("pad",)), [])

    def test_a_pad_is_a_neck_when_its_tracks_do_not_meet_on_it(self):
        """MID from R2.2 (119, 96) over the pad of R3.1 (127, 96; 1.0 x 1.3 mm) to TP1.1: one track ends on the left
        half of that pad, the next starts on its right half, 0.7 mm away - the pad's copper is all that joins them."""
        board = Board.load(SYNTH)
        board.add_track("MID", "F.Cu", (119.0, 96.0), (126.7, 96.0), 0.2)
        board.add_track("MID", "F.Cu", (127.3, 96.4), (134.0, 104.0), 0.2)
        joined = Connectivity(board)
        self.assertNotIn("MID", joined.by_net())
        self.assertEqual([entry["item"].name for entry in joined.bridges("MID", kinds=("pad",))], ["R3.1"])
        sides = joined.bridges("MID", kinds=("pad",))[0]["sides"]
        self.assertEqual([pads_of(side) for side in sides], [["R2.2"], ["TP1.1"]])
        self.assertEqual(len(joined.bridges("MID")), 2, "and each of the two tracks is a neck of its own")

    def test_a_net_without_copper_has_no_neck(self):
        self.assertEqual(self.joined.bridges("MID"), [])
        self.assertEqual(self.joined.bridges("no such net"), [])
        self.assertEqual(self.joined.graph("no such net"), {})


class Order(unittest.TestCase):
    """The order of every answer is that of the board file - not that of the memory addresses of a process.
    Found at the adoption gate on 2026-12-01: a pour in two parts with the same number of pads, the gate kept the
    first, and on two ways into the same code another part came first (160 -> 73 open against 160 -> 75 for one
    raw board). Walked as Python's sets give them, the pieces of 46 of the 80 nets of this board came in another
    order on a second load of the same file, the graph of 51, the bridges of 36, and opens() named other pairs."""

    BOARD = ROOT / "boards" / "foc_g431" / "foc_g431.kicad_pcb"

    @staticmethod
    def everything(joined: Connectivity):
        nets = joined.nets()
        return ({net: [[label(item) for item in group] for group in joined.components(net)] for net in nets},
                {net: [(label(joined.item(key)), [label(joined.item(other)) for other in others])
                       for key, others in joined.graph(net).items()] for net in nets},
                [(entry["net"], label(entry["a"]), label(entry["b"]), entry["gap_mm"]) for entry in joined.opens()],
                {net: [(label(entry["item"]), [[pad.name for pad in side] for side in entry["sides"]])
                       for entry in joined.bridges(net)] for net in nets})

    def test_two_loads_of_one_file_answer_in_the_same_order(self):
        first = self.everything(Connectivity(Board.load(self.BOARD)))
        junk = [bytearray(37 + (number * 7919) % 4001) for number in range(20000)]      # the next load lies elsewhere
        second = self.everything(Connectivity(Board.load(self.BOARD)))
        del junk
        for name, one, other in zip(("components", "graph", "opens", "bridges"), first, second):
            self.assertEqual(one, other, f"{name}: another order on the second load of the same file")

    def test_the_pieces_come_in_the_order_of_the_board_file(self):
        board = Board.load(self.BOARD)
        joined = Connectivity(board)
        place = {}
        for item in [pad for fp in board.footprints for pad in fp.pads] + list(board.tracks) + list(board.vias):
            place[id(item)] = len(place)
        for net in joined.nets():
            groups = joined.components(net)
            firsts = [place[id(group[0])] for group in groups]             # a piece begins with its first pad,
            self.assertEqual(firsts, sorted(firsts), net)                  # track or via; fill comes after them
            for group in groups:
                self.assertEqual(place[id(group[0])], min(place[id(item)] for item in group if not isinstance(item, tuple)))
        # a track laid later is the last item: the piece it joins keeps its place among the pieces
        net = next(name for name in joined.nets() if len(joined.components(name)) > 1
                   and all(any(hasattr(item, "number") for item in group) for group in joined.components(name)[:2]))
        before = [label(group[0]) for group in joined.components(net)]
        pads = [next(item for item in group if hasattr(item, "number")) for group in joined.components(net)[:2]]
        track = board.add_track(net, pads[0].copper_layers[0], tuple(pads[0].pos), tuple(pads[1].pos), 0.2)
        joined.add(track)
        after = [label(group[0]) for group in joined.components(net)]
        self.assertEqual(after[0], before[0])
        self.assertLessEqual(len(after), len(before))


_COUNT = r'''
import json, sys, pcbnew
board = pcbnew.LoadBoard(sys.argv[1])
board.BuildConnectivity()
print("RESULT " + json.dumps({"open": board.GetConnectivity().GetUnconnectedCount(False)}))
'''

_ZONE_CASES = r'''
import json, sys, pcbnew
source, folder = sys.argv[1], sys.argv[2]
B = pcbnew.B_Cu
CASES = {
    "one_island": ([(110, 100, 114, 106, 5)], []),
    "two_on_each_other": ([(110, 100, 114, 106, 5), (112, 100, 116, 106, 5)], []),
    "three_in_a_chain": ([(110, 100, 114, 106, 5), (112, 100, 116, 106, 6), (115, 100, 119, 106, 7)], []),
    "island_with_a_via": ([(110, 100, 114, 106, 5)], [(112, 103)]),
    "abutting_with_a_via_each": ([(110, 100, 114, 106, 5), (112, 100, 116, 106, 6)], [(111, 103), (115, 103)]),
    "apart_with_a_via_each": ([(110, 100, 113, 103, 5), (122, 100, 125, 103, 5)], [(111.5, 101.5), (123.5, 101.5)]),
}
result = {}
for name, (zones, vias) in CASES.items():
    board = pcbnew.LoadBoard(source)
    net = board.GetNetcodeFromNetname("MID")
    for x0, y0, x1, y1, priority in zones:
        zone = pcbnew.ZONE(board)
        zone.SetNetCode(net)
        zone.SetLayer(B)
        zone.SetAssignedPriority(priority)
        zone.SetIslandRemovalMode(pcbnew.ISLAND_REMOVAL_MODE_NEVER)
        outline = zone.Outline()
        outline.NewOutline()
        for x, y in ((x0, y0), (x1, y0), (x1, y1), (x0, y1)):
            outline.Append(pcbnew.FromMM(x), pcbnew.FromMM(y))
        board.Add(zone)
    for x, y in vias:
        via = pcbnew.PCB_VIA(board)
        via.SetPosition(pcbnew.VECTOR2I(pcbnew.FromMM(x), pcbnew.FromMM(y)))
        try:
            via.SetWidth(pcbnew.F_Cu, pcbnew.FromMM(0.6))
        except TypeError:
            via.SetWidth(pcbnew.FromMM(0.6))
        via.SetDrill(pcbnew.FromMM(0.3))
        via.SetNetCode(net)
        board.Add(via)
    pcbnew.ZONE_FILLER(board).Fill(board.Zones())
    board.BuildConnectivity()
    result[name] = board.GetConnectivity().GetUnconnectedCount(False)
    pcbnew.SaveBoard(folder + "/" + name + ".kicad_pcb", board, True)
print("RESULT " + json.dumps(result))
'''


def kicad_result(script: str, *args) -> dict:
    out = kicad.run_python(script, [str(arg) for arg in args], timeout=600)
    line = next(text for text in out.splitlines() if text.startswith("RESULT "))
    return json.loads(line[7:])


@unittest.skipIf(QUICK, "calls KiCad")
class Fills(unittest.TestCase):
    """What KiCad counts when zone fill of a net touches no pad: KiCad builds the cases, fills them and counts;
    Connectivity reads the boards KiCad saved. MID has three SMD pads on the front and two open connections; the
    zones are drawn on the back, where MID has nothing."""

    @classmethod
    def setUpClass(cls):
        cls.work = TMP / f"conn_fills_{uuid.uuid4().hex[:8]}"
        cls.work.mkdir(parents=True)
        kicad.copy_project_context(SYNTH.parent, cls.work, SYNTH.stem)
        shutil.copyfile(SYNTH, cls.work / SYNTH.name)             # KiCad opens the copy, never the benchmark's file
        cls.kicad = kicad_result(_ZONE_CASES, cls.work / SYNTH.name, cls.work.as_posix())

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.work, ignore_errors=True)

    def test_kicad_counts_fill_that_holds_nothing_as_no_piece(self):
        # the facts the rule stands on (KiCad 9.0.6); the unrouted board has 9 open connections
        self.assertEqual(self.kicad, {"one_island": 9, "two_on_each_other": 9, "three_in_a_chain": 9,
                                      "island_with_a_via": 10, "abutting_with_a_via_each": 10,
                                      "apart_with_a_via_each": 11})

    def test_connectivity_counts_them_as_kicad_does(self):
        for name, expected in self.kicad.items():
            with self.subTest(case=name):
                joined = Connectivity(Board.load(self.work / f"{name}.kicad_pcb"))
                self.assertEqual(joined.open_count(), expected)
                self.assertEqual(joined.by_net()["MID"], expected - 7)

    def test_fill_is_in_the_graph_even_when_it_is_no_piece(self):
        joined = Connectivity(Board.load(self.work / "two_on_each_other.kicad_pcb"))
        fills = [key for key in joined.graph("MID") if isinstance(key, tuple)]
        self.assertEqual(len(fills), 2)
        self.assertEqual(joined.graph("MID")[fills[0]], [fills[1]], "the two islands lie on each other")
        self.assertEqual(len(joined.components("MID")), 3, "the three pads; the fill is no piece")
        joined = Connectivity(Board.load(self.work / "abutting_with_a_via_each.kicad_pcb"))
        with_fill = [group for group in joined.components("MID") if any(isinstance(item, tuple) for item in group)]
        self.assertEqual(len(with_fill), 1)
        self.assertEqual(sorted(type(item).__name__ for item in with_fill[0]), ["Via", "Via", "tuple", "tuple"])


def route_rows():
    manifest = json.loads((ROOT / "bench" / "manifest.json").read_text(encoding="utf-8"))
    for row in manifest["rows"]:
        if row["stage"] == "route":
            yield f"{row['board']}:input", ROOT / row["input"]
            yield f"{row['board']}:human", ROOT / row["reference"]


@unittest.skipIf(QUICK, "calls KiCad")
class AgainstKiCad(unittest.TestCase):
    """Acceptance 1 and 3. PCBX_CONN_BOARDS=name,name limits the comparison to boards whose name holds one of them."""

    @classmethod
    def setUpClass(cls):
        cls.work = TMP / f"conn_kicad_{uuid.uuid4().hex[:8]}"
        cls.work.mkdir(parents=True)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.work, ignore_errors=True)

    def filled(self, name: str, path: Path) -> dict:
        return drc.run(path, parity=False, refill=True, work_dir=self.work / name.replace(":", "."))

    def test_the_open_connections_are_kicads_on_every_route_row_and_every_human_board(self):
        only = [part for part in os.environ.get("PCBX_CONN_BOARDS", "").split(",") if part]
        compared = capped = 0
        for name, path in route_rows():
            if only and not any(part in name for part in only):
                continue
            with self.subTest(board=name):
                theirs = self.filled(name, path)
                joined = Connectivity(Board.load(theirs["filled_board"]))
                mine = joined.by_net()
                compared += 1
                if theirs["unconnected"] >= REPORT_LIMIT:
                    # the report is cut off: KiCad's connectivity itself is the reference for the total, and every
                    # net of the report has at least the connections the report shows
                    capped += 1
                    self.assertEqual(joined.open_count(), kicad_result(_COUNT, theirs["filled_board"])["open"])
                    for net, count in theirs["unconnected_by_net"].items():
                        self.assertGreaterEqual(mine.get(net, 0), count, net)
                else:
                    self.assertEqual(mine, {net: n for net, n in theirs["unconnected_by_net"].items() if n})
                    self.assertEqual(joined.open_count(), theirs["unconnected"])
                shutil.rmtree(self.work / name.replace(":", "."), ignore_errors=True)
        if not only:
            self.assertEqual(compared, 42)
            self.assertLessEqual(capped, 1, "only the unrouted video_4layer is above KiCad's report limit")

    def test_case_048_kicads_report_ends_at_499_entries_and_the_count_of_the_copper_does_not(self):
        """CASE-048: KiCad's DRC report lists at most 499 unconnected items. The unrouted video_4layer has 1345
        open connections by KiCad's own connectivity; a count taken from the report says 499."""
        path = dict(route_rows())["video_4layer:input"]
        theirs = self.filled("case_048", path)
        self.assertEqual(theirs["unconnected"], REPORT_LIMIT, "the report is cut off at KiCad's limit")
        joined = Connectivity(Board.load(theirs["filled_board"]))
        self.assertEqual(kicad_result(_COUNT, theirs["filled_board"])["open"], 1345)
        self.assertEqual(joined.open_count(), 1345)
        self.assertEqual(len(joined.opens()), 1345)
        listed = theirs["unconnected_by_net"]
        self.assertTrue(all(joined.by_net().get(net, 0) >= count for net, count in listed.items()))

    def test_the_routed_h743_is_built_in_three_seconds_and_changed_in_two_milliseconds(self):
        theirs = self.filled("h743_speed", ROOT / "boards" / "h743_fc" / "H743_FC.kicad_pcb")
        board = Board.load(theirs["filled_board"])
        builds = []
        for _ in range(3):
            started = time.perf_counter()
            joined = Connectivity(board)
            builds.append(time.perf_counter() - started)
        self.assertLess(min(builds), 3.0, builds)
        self.assertEqual(joined.open_count(), theirs["unconnected"])
        # 200 tracks and 100 vias of nets of the board, at the places of its pads, laid and taken off again
        rng = random.Random(11)
        pads = [pad for fp in board.footprints for pad in fp.pads if pad.net]
        before = picture(joined)
        laid = []
        started = time.perf_counter()
        for number in range(300):
            pad = rng.choice(pads)
            x, y = pad.pos
            if number % 3 == 2:
                item = board.add_via(pad.net, (x, y), 0.4, 0.2)
            else:
                layer = rng.choice(board.copper_layers)
                item = board.add_track(pad.net, layer, (x, y), (x + rng.uniform(-3, 3), y + rng.uniform(-3, 3)), 0.15)
            started_one = time.perf_counter()
            joined.add(item)
            laid.append((item, time.perf_counter() - started_one))
        adding = sum(seconds for _, seconds in laid) / len(laid)
        self.assertEqual(picture(joined), picture(Connectivity(board)), "300 additions against a rebuild")
        started = time.perf_counter()
        for item, _ in laid:
            joined.remove(item)
        removing = (time.perf_counter() - started) / len(laid)
        for item, _ in laid:
            board.remove(item)
        self.assertEqual(picture(joined), before, "everything taken off again: the picture of the start")
        self.assertLess(adding, 0.002, f"add takes {adding * 1000:.2f} ms")
        self.assertLess(removing, 0.002, f"remove takes {removing * 1000:.2f} ms")


if __name__ == "__main__":
    unittest.main()
