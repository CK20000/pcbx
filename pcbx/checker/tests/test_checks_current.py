"""
Tests of the checks of what the copper carries: E10, E11, E12 (task K-207; definitions: ACCEPTANCE.md section 6,
ACCEPTANCE_NOTES N-010 and N-011).

    CASE-007  a foreign via in the 0.5 mm neck of a supply zone: 1 piece before, 2 after (KiCad's fill)
    CASE-015  three foreign vias across a 2.0 mm finger of a zone with 0.8 mm minimum width: the webs are dropped
              by KiCad's fill, the far pad is unconnected and E12 fails
    CASE-023  each of the six supply rails on In3.Cu of the H743 master is one piece
    CASE-037  Rev A of the H743: the single vias on the battery and 10 V paths are reported as under-rated
The widths and via counts are those of bench/reference_calc.py (the frozen calculator); the tests check which
current and which stack-up values the checks hand to it.

The two fixture cases start KiCad (fill and DRC of a board of a few parts); everything else works on models.
"""
from __future__ import annotations

import math
import os
import shutil
import sys
import unittest
import uuid
from pathlib import Path
from typing import Optional

from shapely.geometry import Point, box

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

from pcbx.board import Board                                      # noqa: E402
from pcbx.checker import checks_current as cc                     # noqa: E402
from pcbx.checker import drc, regress                             # noqa: E402
from pcbx.checker.context import Context                          # noqa: E402

G4 = ROOT / "boards" / "synth_g4_6layer" / "synth_g4_6layer.kicad_pcb"
REV_B = ROOT / "boards" / "h743_fc" / "H743_FC.kicad_pcb"
REV_A = ROOT / "boards" / "h743_fc_checkpoints" / "before_revB_2026-11-28" / "H743_FC.kicad_pcb"
ESC = ROOT / "boards" / "esc_rev1" / "foc_g431_rev1.kicad_pcb"
VIDEO = ROOT / "boards" / "video_4layer" / "video.kicad_pcb"
VIDEO_ROUTE = ROOT / "bench" / "boards" / "video_4layer" / "route" / "video.kicad_pcb"
VIDEO_JUDGE = ROOT / "results" / "judge" / "video_4layer"
QUICK = os.environ.get("PCBX_QUICK") == "1"
SCRATCH = ROOT / "tmp" / "checker"
CALC = cc.reference_calc()
G4_NETS = {"+3V3": "power_rail", "+5V": "power_rail", "GND": "gnd"}


def bench(currents=None, planes=("In1.Cu",), opens=None, renets=(), layer_plan=None) -> Context:
    """The generated G4 board without its routing (six layers of 35 um, 0.32 mm apart; +5V: J1.1, C1.1, U1.3)."""
    board = Board.load(G4)
    board.strip_routing()
    for name, net in renets:
        board.pad(name).net = net
    classes = {"schema": 1, "nets": {net: {"class": name} for net, name in G4_NETS.items()}, "ground_nets": ["GND"],
               "supply_nets": ["+3V3", "+5V"]}
    return Context(G4, board=board, classes=classes, currents={"nets": currents or {}}, planes=planes if isinstance(planes, dict) else list(planes),
                   drc={"unconnected_by_net": opens or {}}, layer_plan=layer_plan)


def route(context: Context, net: str, points, width: float, layer: str = "F.Cu") -> None:
    for start, end in zip(points, points[1:]):
        context.board.add_track(net, layer, tuple(start), tuple(end), width)


def width_for(amps: float, plane_dist=0.32, t_cu_um=35.0) -> float:
    return CALC.ipc2152_width_mm(amps, 10.0, t_cu_um, 1.6, None, plane_dist, mode="revised")["width_mm"]


def item(check: dict, name: str) -> dict:
    return next(entry for entry in check["items"] if entry["item"] == name)


def names(check: dict) -> list:
    return [entry["item"] for entry in check["items"]]


# ============================================================================================ the required width
class RequiredWidth(unittest.TestCase):
    def test_the_inputs_are_those_of_n_010(self):
        context = bench(planes=["In1.Cu", "B.Cu"])
        # the nearest ground plane layer OTHER than the piece's own layer, by the stack-up
        self.assertEqual(cc.plane_of(context, "F.Cu")[:2], ("In1.Cu", 0.32))
        self.assertEqual(cc.plane_of(context, "In3.Cu")[0], "In1.Cu")
        self.assertAlmostEqual(cc.plane_of(context, "In3.Cu")[1], 0.64)
        self.assertEqual(cc.plane_of(context, "In4.Cu")[0], "B.Cu")
        self.assertEqual(cc.plane_of(context, "In1.Cu")[0], "B.Cu")          # a piece ON a plane layer: the other one
        self.assertAlmostEqual(cc.plane_of(context, "In1.Cu")[1], 1.28)
        width, inputs = cc.required_width(context, "+5V", "F.Cu", 2.0)
        self.assertEqual({key: inputs[key] for key in ("amps", "dt_k", "t_cu_um", "board_mm", "plane", "plane_dist_mm", "mode")},
                         {"amps": 2.0, "dt_k": 10.0, "t_cu_um": 35.0, "board_mm": 1.6, "plane": "In1.Cu",
                          "plane_dist_mm": 0.32, "mode": "revised"})
        self.assertAlmostEqual(width, width_for(2.0), places=9)
        self.assertAlmostEqual(width, 0.4849, delta=0.0005)
        self.assertAlmostEqual(cc.required_width(context, "+5V", "In3.Cu", 2.0)[0], width_for(2.0, plane_dist=0.64), places=9)

    def test_a_board_without_a_plane_layer_has_no_plane_factor(self):
        context = bench(planes=[])
        self.assertEqual(cc.plane_of(context, "F.Cu"), (None, None, None))
        without = cc.required_width(context, "+5V", "F.Cu", 2.0)[0]
        self.assertAlmostEqual(without, CALC.ipc2152_width_mm(2.0, 10.0, 35.0, 1.6, None, None, mode="revised")["width_mm"], places=9)
        self.assertGreater(without, 2.0 * width_for(2.0))                    # about 2.2 times wider
        # one plane only: a piece on it has no other plane
        self.assertEqual(cc.plane_of(bench(planes=["In1.Cu"]), "In1.Cu"), (None, None, None))

    def test_the_area_of_the_plane_comes_from_planes_json(self):
        planes = {"plane_layers": ["In1.Cu"], "layers": {"In1.Cu": {"ground_mm2": 25.0 * 645.16}}}
        context = bench(planes=planes)
        plane, distance, area = cc.plane_of(context, "F.Cu")
        self.assertEqual((plane, distance), ("In1.Cu", 0.32))
        self.assertAlmostEqual(area, 25.0)                                   # in2: above 20 the chart width shrinks
        expected = CALC.ipc2152_width_mm(2.0, 10.0, 35.0, 1.6, 25.0, 0.32, mode="revised")["width_mm"]
        self.assertAlmostEqual(cc.required_width(context, "+5V", "F.Cu", 2.0)[0], expected, places=9)
        self.assertLess(expected, width_for(2.0))

    def test_k_037_an_engines_own_call_is_granted_no_more_area_than_the_judged_board_has(self):
        # B-333 lets a run name the area of its width planes (`layers`: what its rules sized with). The gate takes THE
        # SMALLER of that figure and the ground copper it measures on the judged board (Context.coverage)
        classes = {"schema": 1, "nets": {net: {"class": name} for net, name in G4_NETS.items()}, "ground_nets": ["GND"],
                   "supply_nets": ["+3V3", "+5V"]}

        def call(planes):
            return Context(G4, board=Board.load(G4), classes=classes, currents={"nets": {}}, planes=planes,
                           drc={"unconnected_by_net": {}})

        measured = call(["In1.Cu"]).coverage()["In1.Cu"]["ground_mm2"]           # the generated board's own plane: 2494 mm2
        self.assertTrue(2000.0 < measured < 2700.0, measured)
        named = {"plane_layers": ["In1.Cu"], "frees": False, "width_planes": ["In1.Cu"],
                 "layers": {"In1.Cu": {"ground_mm2": 25.0 * 645.16}}}             # 25 in2 named - the board has 3.9 in2
        context = call(named)
        plane, distance, area = cc.plane_of(context, "F.Cu")
        self.assertEqual((plane, distance), ("In1.Cu", 0.32))
        self.assertAlmostEqual(area, measured / 645.16, places=9)                # what the board has, not what was named
        width, inputs = cc.required_width(context, "+5V", "F.Cu", 2.0)
        self.assertAlmostEqual(width, width_for(2.0), places=9)                  # below 20 in2: no factor of the area
        self.assertEqual(inputs["plane_area_in2"], round(measured / 645.16, 4))
        # named LESS than the board has: the named figure stands - a call never gets more than it asked for
        less = dict(named, layers={"In1.Cu": {"ground_mm2": 1000.0}})
        self.assertAlmostEqual(cc.plane_of(call(less), "F.Cu")[2], 1000.0 / 645.16, places=9)
        # a plane layer WITHOUT ground on the judged board: no area at all (the factor of the distance alone)
        bare = bench(planes=named)                                               # the board without its routing and fills
        self.assertEqual(bare.coverage()["In1.Cu"]["ground_mm2"], 0.0)
        self.assertEqual(cc.plane_of(bare, "F.Cu"), ("In1.Cu", 0.32, None))
        self.assertAlmostEqual(cc.required_width(bare, "+5V", "F.Cu", 2.0)[0], width_for(2.0), places=9)
        # THE BENCHMARK'S JUDGE (planes.json: no `frees: False`) is not asked - its area was measured where it was made:
        # no verdict of the judge moves by this
        judge_side = {"plane_layers": ["In1.Cu"], "layers": {"In1.Cu": {"ground_mm2": 25.0 * 645.16}}}
        self.assertAlmostEqual(cc.plane_of(call(judge_side), "F.Cu")[2], 25.0)
        self.assertAlmostEqual(cc.plane_of(bench(planes=judge_side), "F.Cu")[2], 25.0)
        # a stand-in that cannot measure (no `coverage`): the named area as it is
        import types
        stand_in = types.SimpleNamespace(board=context.board, layers=context.layers, planes=named, plane_layers=["In1.Cu"],
                                         width_planes=["In1.Cu"])
        self.assertAlmostEqual(cc.plane_of(stand_in, "F.Cu")[2], 25.0)
        # THE THREE FIGURES (what the verdict of an engine's own call says per width plane): named, measured, granted
        self.assertEqual(cc.plane_area(context, "In1.Cu"), (25.0 * 645.16, measured, measured))
        self.assertEqual(cc.plane_area(call(less), "In1.Cu"), (1000.0, measured, 1000.0))
        self.assertEqual(cc.plane_area(bare, "In1.Cu"), (25.0 * 645.16, 0.0, 0.0))
        self.assertEqual(cc.plane_area(call(judge_side), "In1.Cu"), (25.0 * 645.16, None, 25.0 * 645.16))
        self.assertEqual(cc.plane_area(stand_in, "In1.Cu"), (25.0 * 645.16, None, 25.0 * 645.16))
        self.assertEqual(cc.plane_area(context, "In4.Cu"), (None, None, None))           # no area named for it: none
        # A LAYER NAMED WITH AN AREA THAT IS NO WIDTH PLANE GETS NONE: In4.Cu lies beside B.Cu and has an area in
        # `layers` - the widths on B.Cu count on In1.Cu, the only layer the rules sized with, and with no width plane
        # named at all no area counts anywhere
        beside = {"In1.Cu": {"ground_mm2": 25.0 * 645.16}, "In4.Cu": {"ground_mm2": 25.0 * 645.16}}
        two = call(dict(named, plane_layers=["In1.Cu", "In4.Cu"], layers=beside))
        self.assertEqual(cc.plane_of(two, "B.Cu")[0], "In1.Cu")
        nothing_sized = call(dict(named, plane_layers=["In1.Cu", "In4.Cu"], layers=beside, width_planes=[]))
        for layer in ("F.Cu", "In2.Cu", "B.Cu"):
            self.assertEqual(cc.plane_of(nothing_sized, layer), (None, None, None), layer)

    def test_no_current_asks_for_the_projects_own_minimum(self):
        context = bench()
        width, inputs = cc.required_width(context, "+5V", "F.Cu", 0.0)
        self.assertEqual(width, context.rules.for_net("+5V", "F.Cu").track_width_min)
        self.assertIn("project", inputs["basis"])


# ============================================================================================ the copper graph
TRUNK = [(106.0, 88.0), (113.0, 88.0), (122.3, 88.0), (122.3, 93.0)]          # J1.1 -> junction -> corner -> U1.3
STUB = [(113.0, 88.0), (113.0, 100.0)]                                        # junction -> C1.1
PADS = {"C1.1": 0.0, "U1.3": 0.5}                                             # J1.1 has no entry: the net's 2 A


def tree(currents=None, trunk=0.3, stub=0.2, **more) -> Context:
    context = bench(currents=currents or {"+5V": {"amps": 2.0, "pads": PADS}}, **more)
    route(context, "+5V", TRUNK, trunk)
    route(context, "+5V", STUB, stub)
    return context


class Bridges(unittest.TestCase):
    def currents_of(self, context: Context) -> dict:
        graph = cc.copper_graph(context, "+5V")
        out = {}
        for number, edge in enumerate(graph.edges):
            if edge["track"]:
                _layer, start, end, _width, _length = edge["track"]
                out[(start, end)] = graph.edge_current(number)
        return out

    def test_a_bridge_carries_the_smaller_sum_of_the_pad_currents_on_its_sides(self):
        currents = self.currents_of(tree())
        self.assertEqual(len(currents), 4)
        # connector (2 A) | regulator pin 0.5 A + capacitor 0 A: every piece of the trunk carries 0.5 A
        self.assertEqual(currents[((106.0, 88.0), (113.0, 88.0))], (0.5, "bridge"))
        self.assertEqual(currents[((113.0, 88.0), (122.3, 88.0))], (0.5, "bridge"))
        self.assertEqual(currents[((122.3, 88.0), (122.3, 93.0))], (0.5, "bridge"))
        # the stub serves the capacitor pad alone: 0 A
        self.assertEqual(currents[((113.0, 88.0), (113.0, 100.0))], (0.0, "bridge"))

    def test_without_pad_currents_every_pad_counts_with_the_nets_current(self):
        currents = self.currents_of(tree(currents={"+5V": {"amps": 2.0}}))
        self.assertEqual(set(currents.values()), {(2.0, "bridge")})

    def test_a_second_way_makes_a_mesh_and_a_mesh_carries_the_nets_current(self):
        context = tree()
        route(context, "+5V", [(106.0, 88.0), (106.0, 85.0), (122.3, 85.0), (122.3, 88.0)], 0.3)
        currents = self.currents_of(context)
        self.assertEqual(currents[((106.0, 88.0), (113.0, 88.0))], (2.0, "mesh"))
        self.assertEqual(currents[((113.0, 88.0), (122.3, 88.0))], (2.0, "mesh"))
        self.assertEqual(currents[((122.3, 88.0), (122.3, 93.0))], (0.5, "bridge"))      # still the only way to U1.3
        self.assertEqual(currents[((113.0, 88.0), (113.0, 100.0))], (0.0, "bridge"))

    def test_the_pads_of_one_part_count_once(self):
        pads = {"U2.1": 0.1, "U2.14": 0.1, "U2.15": 0.1, "U2.32": 0.1}
        context = bench(currents={"+3V3": {"amps": 1.0, "pads": pads}})
        graph = cc.copper_graph(context, "+3V3")
        mcu = [node for node in graph.pad_amps if graph.pad_part[node] == "U2"]
        self.assertEqual(len(mcu), 4)
        self.assertAlmostEqual(graph.side_sum(mcu), 0.1)
        self.assertAlmostEqual(graph.side_sum(graph.pad_amps), 0.1 + 1.0 * (len({graph.pad_part[n] for n in graph.pad_amps}) - 1))

    def test_what_kicad_joins_is_joined(self):
        # a track end that stops short of a pad but reaches it with its round cap; a via beside a track end;
        # a track that runs over a pad; two tracks that cross
        context = bench(currents={"+5V": {"amps": 2.0}})
        route(context, "+5V", [(106.0, 88.0), (112.3, 99.9)], 0.6)            # ends 0.2 mm left of C1.1 (edge x = 112.5)
        graph = cc.CopperGraph(context, "+5V")
        label, pads = graph.components()
        self.assertEqual(sorted(len(nodes) for nodes in pads.values()), [1, 2])   # J1.1 + C1.1 joined, U1.3 alone
        context = bench(currents={"+5V": {"amps": 2.0}})
        route(context, "+5V", [(106.0, 88.0), (130.0, 88.0)], 0.3)            # passes 4.5 mm above U1.3: not joined
        route(context, "+5V", [(113.0, 80.0), (113.0, 110.0)], 0.3)           # crosses it, and runs over C1.1
        graph = cc.CopperGraph(context, "+5V")
        label, pads = graph.components()
        self.assertEqual(sorted(len(nodes) for nodes in pads.values()), [1, 2])
        pieces = [edge["track"] for edge in graph.edges if edge["track"]]
        self.assertEqual(len(pieces), 5)                                      # 2 + 3: cut at the crossing and at the pad
        self.assertAlmostEqual(sum(piece[4] for piece in pieces), 24.0 + 30.0)


# ============================================================================================ N-011b
class AJointIsCountedOnce(unittest.TestCase):
    """ACCEPTANCE_NOTES N-011b (BUILDER-A's observation of 2026-12-01 20:48, measured 22:07): a track piece that
    touches a pad, a via or the copper of a track segment at both its ends, with no place without copper between
    them, is in series - the second touch is no second way - and carries the bridge current. Before, a piece no
    longer than half the sum of its own width and its neighbour's was always "mesh" (the round end of the
    neighbour reaches over it) and was asked for the net's whole current: 0.3 mm for 2 A, E10 0.619, where 0.5 A
    pass through it. A real ring - copper round a place without copper - stays a mesh.
    The models: the generated G4 bench, +5V with 2 A; J1.1 feeds, U1.3 takes 0.5 A, C1.1 takes none."""

    @staticmethod
    def pieces(context: Context, net: str = "+5V") -> list:
        """[(length mm, width mm, amps, why)] of every track piece of the net."""
        graph = cc.CopperGraph(context, net)
        return sorted((round(edge["track"][4], 3), edge["track"][3]) + graph.edge_current(number)
                      for number, edge in enumerate(graph.edges) if edge["track"])

    @staticmethod
    def series(short_mm: float, width: float = 0.3, next_width: Optional[float] = None) -> Context:
        """J1.1 -> junction -> a SHORT piece -> corner -> U1.3, and the stub of the tests above to C1.1."""
        context = bench(currents={"+5V": {"amps": 2.0, "pads": PADS}})
        route(context, "+5V", [(106.0, 88.0), (113.0, 88.0)], width)
        route(context, "+5V", [(113.0, 88.0), (113.0 + short_mm, 88.0)], width)
        route(context, "+5V", [(113.0 + short_mm, 88.0), (122.3, 88.0), (122.3, 93.0)], next_width or width)
        route(context, "+5V", STUB, 0.2)
        return context

    def test_a_short_piece_in_series_carries_the_bridge_current(self):
        # 0.31 mm was a bridge before; 0.30 and 0.20 mm - no longer than half the sum of the two widths - were "mesh"
        for short in (0.31, 0.30, 0.20):
            with self.subTest(short_mm=short):
                pieces = self.pieces(self.series(short))
                self.assertIn((short, 0.3, 0.5, "bridge"), pieces)
                self.assertEqual({(amps, why) for _length, _width, amps, why in pieces}, {(0.5, "bridge"), (0.0, "bridge")})
                entry = item(cc.check_e10(self.series(short)), "+5V")
                self.assertAlmostEqual(entry["value"], round(0.3 / width_for(0.5), 3), delta=0.001)      # 6.82
                self.assertTrue(entry["pass"])
                self.assertEqual((entry["track_pieces"], entry["bridges"]), (5, 5))
        # a wider neighbour (0.8 mm) reaches back over the whole piece of 0.5 mm: the round end of the wide track
        # touches the trunk behind the piece - still one way
        self.assertIn((0.5, 0.3, 0.5, "bridge"), self.pieces(self.series(0.5, 0.3, 0.8)))

    def test_the_chords_of_an_arc_are_in_series(self):
        # a quarter turn of eight chords of 0.25 mm in a track of 0.6 mm: every chord end reaches the next two chords
        context = bench(currents={"+5V": {"amps": 2.0, "pads": PADS}})
        radius = 0.25 * 8 / (math.pi / 2.0)
        centre = (112.0, 88.0 + radius)
        points = [(106.0, 88.0), (112.0, 88.0)]
        for step in range(1, 9):
            angle = -math.pi / 2.0 + (math.pi / 2.0) * step / 8
            points.append((round(centre[0] + radius * math.cos(angle), 4), round(centre[1] + radius * math.sin(angle), 4)))
        points += [(points[-1][0], 93.0), (122.3, 93.0)]
        route(context, "+5V", points, 0.6)
        pieces = self.pieces(context)
        chords = [piece for piece in pieces if piece[0] < 0.26]
        self.assertEqual(len(chords), 8)
        self.assertEqual({piece[2:] for piece in pieces}, {(0.5, "bridge")})
        entry = item(cc.check_e10(context), "+5V")
        self.assertAlmostEqual(entry["value"], round(0.6 / width_for(0.5), 3), delta=0.001)              # 13.64
        self.assertEqual((entry["track_pieces"], entry["bridges"]), (11, 11))

    def test_a_last_piece_into_a_pad_and_into_a_via(self):
        # 0.4 mm into the pad U1.3: the pad touches both ends of the piece - it is joined to the run once
        context = bench(currents={"+5V": {"amps": 2.0, "pads": PADS}})
        pad = context.board.pad("U1.3")
        before = (pad.pos[0], pad.pos[1] - 0.4)
        route(context, "+5V", [(106.0, 88.0), (113.0, 88.0), (pad.pos[0], 88.0), before], 0.6)
        route(context, "+5V", [before, pad.pos], 0.4)
        route(context, "+5V", STUB, 0.2)
        self.assertIn((0.4, 0.4, 0.5, "bridge"), self.pieces(context))
        graph = cc.CopperGraph(context, "+5V")
        node = next(node for node, found in graph.pad_of.items() if found.name == "U1.3")
        joints = [edge for edge in graph.edges if edge["track"] is None and node in (edge["a"], edge["b"])]
        self.assertGreaterEqual(len(graph.touching[node]), 2)            # two points of the run touch the pad ...
        self.assertEqual(len(joints), 1)                                 # ... and it is joined to the run at one
        self.assertTrue(item(cc.check_e10(context), "+5V")["pass"])
        # 0.07 mm into a via: the trunk ends beside it, a last piece goes on into its centre; on from there on the back
        context = bench(currents={"+5V": {"amps": 2.0, "pads": PADS}})
        via = (118.0, 88.0)
        route(context, "+5V", [(106.0, 88.0), (113.0, 88.0), (via[0] - 0.07, via[1])], 0.3)
        route(context, "+5V", [(via[0] - 0.07, via[1]), via], 0.3)
        context.board.add_via("+5V", via, 0.6, 0.3)
        context.board.add_via("+5V", (122.3, 90.0), 0.6, 0.3)
        route(context, "+5V", [via, (122.3, 88.0), (122.3, 90.0)], 0.3, layer="B.Cu")
        route(context, "+5V", [(122.3, 90.0), (122.3, 93.0)], 0.3)
        route(context, "+5V", STUB, 0.2)
        pieces = self.pieces(context)
        self.assertIn((0.07, 0.3, 0.5, "bridge"), pieces)
        self.assertNotIn("mesh", {piece[3] for piece in pieces})
        label, pads = cc.CopperGraph(context, "+5V").components()
        self.assertEqual(sorted(len(nodes) for nodes in pads.values()), [3])        # nothing fell apart

    def test_a_neck_at_a_pad_laid_in_two_short_pieces_is_a_neck_at_the_pad(self):
        # N-016 point 5 asks for a bridge: 3 A on +3V3 need 0.93 mm, the pin U2.1 is 0.5 mm; the neck of 0.5 mm is
        # laid in two pieces of 0.3 mm - each was "mesh" (3 A, FAIL) while its neighbour's round end reached over it
        context = bench(currents={"+3V3": {"amps": 3.0}})
        pin, source = context.board.pad("U2.1"), context.board.pad("C3.1")
        start, middle = (pin.pos[0] - 0.6, pin.pos[1]), (pin.pos[0] - 0.3, pin.pos[1])
        route(context, "+3V3", [source.pos, (source.pos[0], pin.pos[1] - 3.0), (start[0], pin.pos[1] - 3.0), start], 1.2)
        route(context, "+3V3", [start, middle, pin.pos], 0.5)
        entry = item(cc.check_e10(context), "+3V3")
        self.assertEqual(entry["necks_at_pads"], 2)
        self.assertAlmostEqual(entry["value"], 1.0, delta=0.001)             # as wide as the pin: enough
        self.assertTrue(entry["pass"])

    def test_a_track_end_that_stops_short_of_a_track_is_still_joined(self):
        # the stub to C1.1 stops 0.2 mm short of the trunk's centre line: only its round end touches - that touch
        # IS the joint and stays
        context = bench(currents={"+5V": {"amps": 2.0, "pads": PADS}})
        route(context, "+5V", [(106.0, 88.0), (122.3, 88.0), (122.3, 93.0)], 0.3)
        route(context, "+5V", [(113.0, 88.2), (113.0, 100.0)], 0.3)
        graph = cc.CopperGraph(context, "+5V")
        label, pads = graph.components()
        self.assertEqual(sorted(len(nodes) for nodes in pads.values()), [3])
        self.assertEqual({piece[2:] for piece in self.pieces(context)}, {(0.5, "bridge"), (0.0, "bridge")})

    def test_a_real_ring_stays_a_mesh(self):
        # a square ring in the trunk, copper round a place without copper: two ways. With a side of 0.5 mm and a
        # track of 0.3 mm the hole is 0.2 mm wide - still a hole
        for side in (1.0, 0.5):
            with self.subTest(side_mm=side):
                context = bench(currents={"+5V": {"amps": 2.0, "pads": PADS}})
                route(context, "+5V", [(106.0, 88.0), (113.0, 88.0)], 0.3)
                route(context, "+5V", [(113.0, 88.0), (113.0, 88.0 - side), (113.0 + side, 88.0 - side),
                                       (113.0 + side, 88.0)], 0.3)
                route(context, "+5V", [(113.0, 88.0), (113.0 + side, 88.0)], 0.3)
                route(context, "+5V", [(113.0 + side, 88.0), (122.3, 88.0), (122.3, 93.0)], 0.3)
                pieces = self.pieces(context)
                self.assertEqual([piece for piece in pieces if piece[3] == "mesh"], [(side, 0.3, 2.0, "mesh")] * 4)
                entry = item(cc.check_e10(context), "+5V")
                self.assertAlmostEqual(entry["value"], round(0.3 / width_for(2.0), 3), delta=0.001)      # 0.619
                self.assertFalse(entry["pass"])

    def test_a_piece_beside_the_fill_of_the_nets_own_zone_stays_a_mesh(self):
        # a pour of +5V on the front whose edge overlaps the trunk by 0.05 mm: two points of the trunk touch the
        # fill, the piece between them lies beside it - the fill joins the same two ends, a second way of copper
        work = SCRATCH / f"k219_{uuid.uuid4().hex[:8]}"
        work.mkdir(parents=True)
        self.addCleanup(shutil.rmtree, work, True)
        board = Board.load(G4)
        board.strip_routing()
        trunk = [(106.0, 88.0), (108.0, 88.0), (112.0, 88.0), (118.0, 88.0), (122.3, 88.0), (122.3, 93.0)]
        for points, width in ((trunk, 0.3), ([(108.0, 88.0), (108.0, 100.0), (113.0, 100.0)], 0.2)):
            for start, end in zip(points, points[1:]):
                board.add_track("+5V", "F.Cu", start, end, width)
        ring = [(110.0, 88.1), (120.0, 88.1), (120.0, 92.0), (110.0, 92.0)]
        zone = zone_text("+5V", "F.Cu", ring, "pour_5v")
        fill = ('\t\t(filled_polygon\n\t\t\t(layer "F.Cu")\n\t\t\t(pts\n\t\t\t\t'
                + " ".join(f"(xy {x} {y})" for x, y in ring) + "\n\t\t\t)\n\t\t)\n")
        cut = zone.rindex("\t)\n")
        zone = zone[:cut] + fill + zone[cut:]
        text = board.dumps()
        cut = text.rindex("\t(embedded_fonts no)")
        path = work / "beside_the_fill.kicad_pcb"
        path.write_text(text[:cut] + zone + text[cut:], encoding="utf-8")
        classes = {"schema": 1, "nets": {net: {"class": name} for net, name in G4_NETS.items()}, "ground_nets": ["GND"],
                   "supply_nets": ["+3V3", "+5V"]}
        context = Context(path, board=Board.load(path), classes=classes,
                          currents={"nets": {"+5V": {"amps": 2.0, "pads": PADS}}}, planes=["In1.Cu"],
                          drc={"unconnected_by_net": {}})
        pieces = self.pieces(context)
        self.assertIn((6.0, 0.3, 2.0, "mesh"), pieces)                        # beside the fill: the net's current
        self.assertEqual([piece for piece in pieces if piece[3] == "mesh"], [(6.0, 0.3, 2.0, "mesh")])
        self.assertIn((4.0, 0.3, 0.5, "bridge"), pieces)                      # the piece before it: in series


# ============================================================================================ N-011c: manual spokes
def rect(x0, y0, x1, y1):
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


class ManualSpokes(unittest.TestCase):
    """ACCEPTANCE_NOTES N-011c: a track piece with one end in a pad and the other on the piece of zone fill that the
    pad's own spokes reach, no farther from the pad's copper than the zone's thermal gap plus 2.0 mm, is a MANUAL
    SPOKE - KiCad counts it as a spoke of the pad. It is no conductor of the net (no item of E10 as a track piece:
    before, it closed a ring round the thermal gap, was a mesh and was asked for the NET's whole current), and the
    pad's current is asked of the pour's spokes and the track together.

    A +5V pour on the back round the through-hole pad J1.1 (2.4 mm round at (106, 88)), fills written by hand:
    a field from x = 96 to 110 with the hole of the thermal relief (the pad and a gap of 0.5 mm) and two spokes of
    0.5 mm (to the right and downwards); a via of +5V in the field, tied to C1.1 by a track on the front."""

    FIELD = [rect(96, 84, 110, 86.3), rect(96, 89.7, 110, 91.5), rect(96, 86.3, 104.3, 89.7), rect(107.7, 86.3, 110, 89.7)]
    SPOKES = [rect(106.9, 87.75, 107.7, 88.25), rect(105.75, 88.9, 106.25, 89.7)]
    TIE = [(109.0, 85.2), (113.0, 85.2), (113.0, 100.0)]

    def model(self, tracks=(), spokes=None, amps=None, field=None, more_zones=()) -> Context:
        """`spokes`: the rings of the pour's own spokes (None: the two of SPOKES); `field`: the rings of the field
        (None: FIELD); `more_zones`: [(name, outline, [rings])] - other zones of +5V on the back with their fills."""
        work = SCRATCH / f"k221_{uuid.uuid4().hex[:8]}"
        work.mkdir(parents=True)
        self.addCleanup(shutil.rmtree, work, True)
        board = Board.load(G4)
        board.strip_routing()
        board.add_via("+5V", self.TIE[0], 0.6, 0.3)
        for start, end in zip(self.TIE, self.TIE[1:]):
            board.add_track("+5V", "F.Cu", start, end, 1.2)
        for points, width in tracks:
            for start, end in zip(points, points[1:]):
                board.add_track("+5V", "B.Cu", start, end, width)
        def filled(name: str, outline, rings) -> str:
            zone = zone_text("+5V", "B.Cu", outline, name)
            fills = "".join('\t\t(filled_polygon\n\t\t\t(layer "B.Cu")\n\t\t\t(pts\n\t\t\t\t'
                            + " ".join(f"(xy {x} {y})" for x, y in ring) + "\n\t\t\t)\n\t\t)\n" for ring in rings)
            cut = zone.rindex("\t)\n")
            return zone[:cut] + fills + zone[cut:]

        zone = filled("pour_5v", rect(96, 84, 110, 91.5),
                      (self.FIELD if field is None else list(field)) + (self.SPOKES if spokes is None else list(spokes)))
        zone += "".join(filled(name, outline, rings) for name, outline, rings in more_zones)
        text = board.dumps()
        cut = text.rindex("\t(embedded_fonts no)")
        path = work / "manual_spoke.kicad_pcb"
        path.write_text(text[:cut] + zone + text[cut:], encoding="utf-8")
        classes = {"schema": 1, "nets": {net: {"class": name} for net, name in G4_NETS.items()}, "ground_nets": ["GND"],
                   "supply_nets": ["+3V3", "+5V"]}
        return Context(path, board=Board.load(path), classes=classes,
                       currents={"nets": {"+5V": amps or {"amps": 3.0}}}, planes=["In1.Cu"], drc={"unconnected_by_net": {}})

    def on_the_back(self, context: Context) -> list:
        """[(edge, length, width, verdict of E10 or None)] of the track pieces of +5V on the back."""
        graph = cc.copper_graph(context, "+5V")
        return [(number, round(edge["track"][4], 3), edge["track"][3], cc.piece_verdict(context, graph, number))
                for number, edge in enumerate(graph.edges) if edge["track"] is not None and edge["track"][0] == "B.Cu"]

    def at_the_pad(self, context: Context) -> dict:
        graph = cc.copper_graph(context, "+5V")
        return next(neck for neck in cc.zone_necks(context, graph) if neck["kind"] == "fill at pad J1.1")

    def test_the_pours_own_spokes_alone(self):
        # two spokes of 0.5 mm reach the pad: 1.0 mm for the 3 A of the pad, which need 1.194 mm on the back
        context = self.model()
        graph = cc.copper_graph(context, "+5V")
        self.assertEqual(graph.manual_spokes(), {})
        neck = self.at_the_pad(context)
        self.assertAlmostEqual(neck["width_mm"], 1.0, delta=0.02)
        self.assertNotIn("manual_spokes", neck)
        self.assertNotIn("manual_spokes", item(cc.check_e10(context), "+5V"))

    def test_a_manual_spoke_is_no_conductor_and_counts_with_the_spokes_of_the_pour(self):
        # a track of 0.4 mm from the middle of the pad to the left, 0.4 mm into the fill beyond the gap: 2.1 mm
        # long, 0.9 mm of it outside the pad
        context = self.model(tracks=[([(106.0, 88.0), (103.9, 88.0)], 0.4)])
        graph = cc.copper_graph(context, "+5V")
        pieces = self.on_the_back(context)
        self.assertEqual([(length, width) for _edge, length, width, _verdict in pieces], [(2.1, 0.4)])
        edge = pieces[0][0]
        self.assertIsNone(pieces[0][3])                                  # no item of E10 as a track piece
        self.assertEqual(list(graph.manual_spokes()), [edge])
        pad, piece, _foot = graph.manual_spokes()[edge]
        self.assertEqual((graph.nodes[pad][:2], graph.nodes[piece][0]), (("pad", "J1.1"), "piece"))
        self.assertNotIn(edge, graph.bridges())                          # a ring round the thermal gap: it was a
        self.assertEqual(graph.edge_current(edge), (3.0, "mesh"))        # mesh, asked for the net's 3 A at 0.4 mm
        # the pad's 3 A against the two spokes of the pour and the track together: 0.5 + 0.5 + 0.4 mm
        neck = self.at_the_pad(context)
        self.assertAlmostEqual(neck["width_mm"], 1.4, delta=0.03)
        self.assertEqual((neck["manual_spokes"], neck["why"]), (1, "fill and 1 manual spoke(s), the only way"))
        self.assertGreaterEqual(neck["ratio"], 1.0)
        entry = item(cc.check_e10(context), "+5V")
        self.assertEqual(entry["manual_spokes"], 1)
        # the foot of the spoke on the fill is no thing that hangs on the fill: the side is still "pad J1.1"
        kinds = sorted(neck["kind"] for neck in cc.zone_necks(context, graph))
        self.assertEqual(kinds, ["fill at pad J1.1", "fill at via 0", "neck in the fill towards pad J1.1"])

    def test_how_far_a_manual_spoke_may_run(self):
        # what lies outside the pad's copper (the pad ends at x = 104.8) may be the thermal gap + 2.0 mm long
        for end_x, outside, spoke in ((102.3, 2.5, True), (102.2, 2.6, False), (100.0, 4.8, False)):
            with self.subTest(outside_the_pad_mm=outside):
                context = self.model(tracks=[([(106.0, 88.0), (end_x, 88.0)], 0.4)])
                graph = cc.copper_graph(context, "+5V")
                _edge, _length, _width, verdict = self.on_the_back(context)[0]
                self.assertEqual(bool(graph.manual_spokes()), spoke)
                if spoke:
                    self.assertIsNone(verdict)
                else:
                    # a longer piece lies in parallel with the pour: a conductor of the net, as before
                    self.assertEqual((verdict["why"], verdict["amps"], verdict["width_mm"]), ("mesh", 3.0, 0.4))
                    self.assertAlmostEqual(verdict["required_mm"], 1.194, delta=0.001)
                    # and its far end is a thing that hangs on the fill, as every track end is
                    kinds = [neck["kind"] for neck in cc.zone_necks(context, graph)]
                    self.assertIn("fill at pad J1.1 and 1 more", kinds)
                    self.assertNotIn("manual_spokes", item(cc.check_e10(context), "+5V"))

    def test_a_pad_the_pour_gives_no_spoke_has_no_manual_spoke(self):
        # without spokes of the pour the track is the pad's ONLY way: a bridge that carries what the pad does - a
        # conductor, judged as one (N-016: as narrow as the pad for 2 mm; this one is narrower than 3 A allow)
        context = self.model(tracks=[([(106.0, 88.0), (103.9, 88.0)], 0.4)], spokes=[])
        graph = cc.copper_graph(context, "+5V")
        self.assertEqual(graph.manual_spokes(), {})
        edge, _length, _width, verdict = self.on_the_back(context)[0]
        self.assertIn(edge, graph.bridges())
        self.assertEqual((verdict["why"], verdict["amps"]), ("bridge", 3.0))
        self.assertLess(verdict["ratio"], 1.0)

    def test_the_foot_may_stand_on_the_fill_of_another_zone_that_meets_the_fill_at_the_pad(self):
        # BUILDER-A's pad Q10.3 on esc_rev1: the pad lies in a small zone of its own, and the pour round that zone -
        # another zone of the net, whose fill meets it - is where the manual spoke ends. Fills that meet are one piece
        # of copper. Here: the pour gives the pad no spoke; a second zone of +5V is the bridge to the right, 0.5 mm
        # wide, from the pad to the pour; the track ends on the pour on the left
        bridge = rect(106.9, 87.75, 107.7, 88.25)
        context = self.model(tracks=[([(106.0, 88.0), (103.9, 88.0)], 0.4)], spokes=[],
                             more_zones=[("pad_5v", bridge, [bridge])])
        graph = cc.copper_graph(context, "+5V")
        self.assertEqual(len(graph.pieces), 2)
        edge, _length, _width, verdict = self.on_the_back(context)[0]
        self.assertEqual(list(graph.manual_spokes()), [edge])
        pad, piece, _foot = graph.manual_spokes()[edge]
        touched_by_the_pad = {other for other, _number in graph.adjacent[pad] if graph.nodes[other][0] == "piece"}
        self.assertNotIn(piece, touched_by_the_pad)                      # the foot stands on the OTHER zone's fill
        self.assertIsNone(verdict)

    def test_a_track_to_fill_that_is_no_copper_of_the_pads_pour_stays_a_conductor(self):
        # the field without its left block, and an island of fill there, 0.5 mm from the rest: the track from the pad
        # ends on the island - 2.3 mm outside the pad, short enough -, but the island is no copper of the pad's pour
        field = [self.FIELD[0], self.FIELD[1], self.FIELD[3]]
        island = rect(101.0, 86.8, 103.0, 89.2)
        context = self.model(tracks=[([(106.0, 88.0), (102.5, 88.0)], 0.4)], field=field, spokes=self.SPOKES + [island])
        graph = cc.copper_graph(context, "+5V")
        self.assertEqual(len(graph.pieces), 2)
        self.assertEqual(graph.manual_spokes(), {})
        edge, length, _width, verdict = self.on_the_back(context)[0]
        self.assertEqual(length, 3.5)
        self.assertIsNotNone(verdict)                                    # a conductor: the only way to the island

    def test_a_track_from_a_via_into_the_fill_is_no_manual_spoke(self):
        # the via of the tie stands in the fill; a second via beside the pour with a track into it: no pad, no spoke
        context = self.model(tracks=[([(95.0, 88.0), (96.6, 88.0)], 0.4)])
        context.board.add_via("+5V", (95.0, 88.0), 0.6, 0.3)
        graph = cc.CopperGraph(context, "+5V")
        self.assertEqual(graph.manual_spokes(), {})


# ============================================================================================ E10
class WidthForTheCurrent(unittest.TestCase):
    def test_the_smallest_ratio_of_width_to_required_width(self):
        check = cc.check_e10(tree())
        self.assertEqual(names(check), ["+5V"])
        entry = item(check, "+5V")
        self.assertAlmostEqual(entry["value"], round(0.3 / width_for(0.5), 3), delta=0.001)       # trunk, 0.5 A
        self.assertTrue(entry["pass"])
        self.assertEqual((entry["track_pieces"], entry["bridges"]), (4, 4))
        self.assertEqual(entry["worst"]["why"], "bridge")
        self.assertAlmostEqual(entry["worst"]["amps"], 0.5)
        self.assertEqual(entry["limit"], 1.0)

    def test_a_trunk_too_narrow_for_what_passes_fails(self):
        self.assertAlmostEqual(width_for(0.5), 0.044, delta=0.001)
        entry = item(cc.check_e10(tree(trunk=0.03)), "+5V")
        self.assertAlmostEqual(entry["value"], round(0.03 / width_for(0.5), 3), delta=0.001)
        self.assertFalse(entry["pass"])
        self.assertIn("0.030 mm for 0.5 A (bridge)", entry["note"])

    def test_the_stub_of_a_capacitor_is_judged_with_the_nets_current_without_pad_currents(self):
        # N-011 in numbers: 0.2 mm to the capacitor passes with the pad currents, fails without them
        entry = item(cc.check_e10(tree(currents={"+5V": {"amps": 2.0}})), "+5V")
        self.assertAlmostEqual(entry["value"], round(0.2 / width_for(2.0), 3), delta=0.001)       # 0.412
        self.assertFalse(entry["pass"])

    def test_a_mesh_is_judged_with_the_nets_current(self):
        context = tree()
        route(context, "+5V", [(106.0, 88.0), (106.0, 85.0), (122.3, 85.0), (122.3, 88.0)], 0.3)
        entry = item(cc.check_e10(context), "+5V")
        self.assertAlmostEqual(entry["value"], round(0.3 / width_for(2.0), 3), delta=0.001)       # 0.619
        self.assertEqual(entry["worst"]["why"], "mesh")
        self.assertFalse(entry["pass"])

    def test_a_layer_far_from_the_plane_needs_more(self):
        context = bench(currents={"+5V": {"amps": 2.0}})
        route(context, "+5V", TRUNK, 0.5, layer="In3.Cu")
        context.board.add_via("+5V", TRUNK[0], 0.6, 0.3)
        context.board.add_via("+5V", TRUNK[-1], 0.6, 0.3)
        entry = item(cc.check_e10(context), "+5V")
        self.assertEqual(entry["worst"]["layer"], "In3.Cu")
        self.assertAlmostEqual(entry["value"], round(0.5 / width_for(2.0, plane_dist=0.64), 3), delta=0.001)   # 0.962
        self.assertFalse(entry["pass"])
        # the same track on the front, 0.32 mm from the plane, is wide enough
        context = bench(currents={"+5V": {"amps": 2.0}})
        route(context, "+5V", TRUNK, 0.5)
        self.assertTrue(item(cc.check_e10(context), "+5V")["pass"])

    def test_a_bridge_to_one_pad_may_be_as_narrow_as_the_pad_for_2_mm(self):
        # N-016 point 5: 3 A on +3V3 needs 0.93 mm; the pin U2.1 is narrower than that
        def judged(neck_mm: float, neck_width: float) -> dict:
            context = bench(currents={"+3V3": {"amps": 3.0}})
            pin, source = context.board.pad("U2.1"), context.board.pad("C3.1")
            self.assertLess(min(pin.w, pin.h), width_for(3.0))
            start = (pin.pos[0] - neck_mm, pin.pos[1])
            route(context, "+3V3", [source.pos, (source.pos[0], pin.pos[1] - 3.0), (start[0], pin.pos[1] - 3.0), start], 1.2)
            route(context, "+3V3", [start, pin.pos], neck_width)
            return item(cc.check_e10(context), "+3V3"), min(pin.w, pin.h)

        entry, pad_side = judged(1.5, 0.5)
        self.assertEqual(pad_side, 0.5)
        self.assertEqual(entry["necks_at_pads"], 1)
        self.assertAlmostEqual(entry["value"], 1.0, delta=0.001)             # as wide as the pin: enough
        self.assertTrue(entry["pass"])
        self.assertIn("neck at pad U2.1", entry["note"])
        entry, _side = judged(1.5, 0.3)                                       # narrower than the pin
        self.assertAlmostEqual(entry["value"], round(0.3 / 0.5, 3), delta=0.001)
        self.assertFalse(entry["pass"])
        entry, _side = judged(2.5, 0.5)                                       # the neck is longer than 2 mm
        self.assertAlmostEqual(entry["value"], round(0.5 / width_for(3.0), 3), delta=0.001)
        self.assertFalse(entry["pass"])
        self.assertEqual(entry["necks_at_pads"], 0)

    def test_items_are_the_nets_with_a_current_and_an_open_net_fails(self):
        currents = {"+5V": {"amps": 2.0}, "+3V3": {"amps": 0.0}, "/NOT_ON_THE_BOARD": {"amps": 1.0}}
        check = cc.check_e10(tree(currents=currents, opens={"+5V": 1}))
        self.assertEqual(names(check), ["+5V"])
        entry = item(check, "+5V")
        self.assertIsNone(entry["value"])
        self.assertFalse(entry["pass"])
        self.assertEqual(cc.check_e10(bench())["items"], [])
        # routed, but with nothing between its pads to measure
        nothing = item(cc.check_e10(bench(currents={"+5V": {"amps": 2.0}})), "+5V")
        self.assertIsNone(nothing["value"])
        self.assertTrue(nothing["pass"])


# ============================================================================================ E11
def two_layers(vias, back=((110.0, 88.0), (118.0, 88.0)), currents=None, **more) -> Context:
    """J1.1 -> front track -> vias -> back track -> via at (118, 88) -> front track -> U1.3."""
    context = bench(currents=currents or {"+5V": {"amps": 2.0}}, **more)
    route(context, "+5V", [(106.0, 88.0), vias[0]], 0.5)
    route(context, "+5V", list(back), 0.5, layer="B.Cu")
    route(context, "+5V", [(118.0, 88.0), (122.3, 88.0), (122.3, 93.0)], 0.5)
    for position in list(vias) + [(118.0, 88.0), (118.0, 89.0)]:
        context.board.add_via("+5V", position, 0.6, 0.3)
    route(context, "+5V", [(118.0, 88.0), (118.0, 89.0)], 0.5)
    route(context, "+5V", [(118.0, 88.0), (118.0, 89.0)], 0.5, layer="B.Cu")
    return context


class ViasForTheCurrent(unittest.TestCase):
    def test_a_single_via_in_the_only_path(self):
        self.assertAlmostEqual(CALC.via_current_a(0.3, 18.0, 10.0), 1.381, delta=0.001)
        self.assertEqual(CALC.via_count(2.0, 0.3, 18.0, 10.0), 2)
        check = cc.check_e11(two_layers([(110.0, 88.0)]))
        self.assertEqual(names(check), ["+5V @ (110.0, 88.0)", "+5V @ (118.0, 88.5)"])
        single, pair = item(check, "+5V @ (110.0, 88.0)"), item(check, "+5V @ (118.0, 88.5)")
        self.assertEqual((single["vias"], single["needed"], single["value"], single["pass"]), (1, 2, 0.5, False))
        self.assertEqual(single["amps"], 2.0)
        self.assertEqual(single["drill_mm"], 0.3)
        self.assertIn("the only way", single["note"])
        # the two vias 1 mm apart are one group and enough
        self.assertEqual((pair["vias"], pair["needed"], pair["value"], pair["pass"]), (2, 2, 1.0, True))

    def test_n_019c_parallel_vias_share_the_current_also_more_than_2_mm_apart(self):
        # the front track goes on to a second via 3 mm further: both join the piece of J1.1 to the back track.
        # Neither is judged alone with the net's current; together they are one layer change (2.0 A: two vias)
        context = two_layers([(110.0, 88.0)])
        route(context, "+5V", [(110.0, 88.0), (113.0, 88.0)], 0.5)
        context.board.add_via("+5V", (113.0, 88.0), 0.6, 0.3)
        graph = cc.copper_graph(context, "+5V")
        alone = sorted(graph.group_current(group)[1] for group in graph.via_groups())
        self.assertEqual(alone, ["one of several ways", "one of several ways", "the only way"])
        check = cc.check_e11(context)
        self.assertEqual(names(check), ["+5V @ (111.5, 88.0)", "+5V @ (118.0, 88.5)"])
        both = item(check, "+5V @ (111.5, 88.0)")
        self.assertEqual((both["vias"], both["needed"], both["amps"], both["pass"]), (2, 2, 2.0, True))
        self.assertIn("all vias between one piece of copper and the rest", both["note"])
        # the back track is a piece too: the vias at its two ends are in series and are never added up
        self.assertEqual(item(check, "+5V @ (118.0, 88.5)")["vias"], 2)

    def test_n_019c_too_few_parallel_vias_for_the_current_still_fail(self):
        # 4.0 A need three 0.3 mm vias: two parallel ones 3 mm apart are one group of two and fail
        self.assertEqual(CALC.via_count(4.0, 0.3, 18.0, 10.0), 3)
        def parallel(*more) -> Context:
            context = two_layers([(110.0, 88.0)], currents={"+5V": {"amps": 4.0}})
            for x in more:
                route(context, "+5V", [(110.0, 88.0), (x, 88.0)], 0.5)
                context.board.add_via("+5V", (x, 88.0), 0.6, 0.3)
            return context

        both = item(cc.check_e11(parallel(113.0)), "+5V @ (111.5, 88.0)")
        self.assertEqual((both["vias"], both["needed"], both["pass"]), (2, 3, False))
        # a third one 2.5 mm further on the same two pieces is counted with them
        three = [entry for entry in cc.check_e11(parallel(113.0, 115.5))["items"] if entry["vias"] == 3]
        self.assertEqual([(entry["needed"], entry["pass"]) for entry in three], [(3, True)])

    def test_n_019c_parallel_vias_between_pieces_without_current_are_no_item(self):
        # J1.1 and U1.3 draw nothing: the parallel vias carry nothing that can be told
        context = two_layers([(110.0, 88.0)], currents={"+5V": {"amps": 2.0, "pads": {"J1.1": 0.0, "U1.3": 0.0}}})
        route(context, "+5V", [(110.0, 88.0), (113.0, 88.0)], 0.5)
        context.board.add_via("+5V", (113.0, 88.0), 0.6, 0.3)
        check = cc.check_e11(context)
        self.assertEqual(names(check), [])
        self.assertEqual(check["groups_without_current"], 3)

    def test_n_019c_a_via_that_doubles_a_through_hole_pad_is_not_measured(self):
        # the back track starts on the through-hole pad J1.1 itself: front and back track are one piece of copper
        # without any via, the vias at 107 and 110 only double that joint
        context = two_layers([(110.0, 88.0)], back=((107.0, 88.0), (118.0, 88.0)))
        context.board.add_via("+5V", (107.0, 88.0), 0.6, 0.3)
        check = cc.check_e11(context)
        self.assertEqual(names(check), ["+5V @ (118.0, 88.5)"])
        self.assertEqual(check["groups_without_current"], 2)

    def test_the_current_of_a_group_is_what_its_far_side_can_take(self):
        # U1.3 takes 0.5 A: one 0.3 mm via carries 1.38 A
        check = cc.check_e11(two_layers([(110.0, 88.0)], currents={"+5V": {"amps": 2.0, "pads": {"U1.3": 0.5}}}))
        single = item(check, "+5V @ (110.0, 88.0)")
        self.assertEqual((single["amps"], single["needed"], single["value"], single["pass"]), (0.5, 1, 1.0, True))

    def test_a_via_that_serves_a_pad_without_current_is_no_item(self):
        context = two_layers([(110.0, 88.0)], currents={"+5V": {"amps": 2.0, "pads": {"C1.1": 0.0}}})
        context.board.add_via("+5V", (113.0, 98.0), 0.6, 0.3)
        route(context, "+5V", [(113.0, 100.0), (113.0, 98.0)], 0.2)
        route(context, "+5V", [(113.0, 98.0), (113.0, 88.0)], 0.2, layer="B.Cu")
        check = cc.check_e11(context)
        self.assertEqual(names(check), ["+5V @ (110.0, 88.0)", "+5V @ (118.0, 88.5)"])
        self.assertEqual(check["groups_without_current"], 1)
        # a net without vias, a net that is open
        self.assertEqual(cc.check_e11(tree())["items"], [])
        open_net = cc.check_e11(two_layers([(110.0, 88.0)], opens={"+5V": 2}))
        self.assertEqual(names(open_net), ["+5V"])
        self.assertFalse(item(open_net, "+5V")["pass"])


# ============================================================================================ the owner's boards
class H743(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.board = Board.load(REV_B)
        zone_nets = {zone.net for zone in cls.board.copper_zones if zone.net and zone.net != "/GND"}
        cls.classes = {"nets": {net: {"class": "power_rail"} for net in zone_nets}, "ground_nets": ["/GND"]}
        cls.classes["nets"]["/GND"] = {"class": "gnd"}

    def context(self, path=REV_B, currents=None) -> Context:
        board = self.board if path == REV_B else Board.load(path)
        return Context(path, board=board, classes=self.classes, currents={"nets": currents or {}},
                       planes=["In1.Cu", "In6.Cu"])

    def test_the_copper_graph_agrees_with_kicad_every_net_of_the_master_is_one_piece(self):
        # CASE-031: KiCad reports 0 unconnected on the master; a net the graph leaves in two parts is a missed joint
        context = self.context()
        split = []
        for net, pads in self.board.net_pads().items():
            if net and len(pads) > 1:
                _label, parts = cc.CopperGraph(context, net).components()
                if len(parts) > 1:
                    split.append(net)
        self.assertEqual(split, [])

    def test_case_023_the_six_rails_on_in3_are_one_piece_each(self):
        check = cc.check_e12(self.context())
        self.assertEqual(check["power_layers"], ["In3.Cu", "In4.Cu"])
        rails = {"/3V3_MCU", "/5V_SYS", "/5V_BEC", "/Power/10V_RAW", "/10V_VTX", "/VBAT_PAD"}
        on_in3 = {entry["item"]: entry for entry in check["items"] if entry["item"].endswith("@ In3.Cu")}
        self.assertEqual(set(on_in3), {f"{net} @ In3.Cu" for net in rails})
        for entry in on_in3.values():
            self.assertEqual((entry["value"], entry["not_in_fill"], entry["pass"]), (1, 0, True))
        # In4 carries short link zones of two supply nets: each zone is one piece (two zones of VBAT)
        self.assertEqual(sorted(set(names(check)) - set(on_in3)), ["/3V3_MCU @ In4.Cu", "/VBAT_PAD @ In4.Cu"])
        self.assertTrue(all(entry["pass"] for entry in check["items"]))
        self.assertIn("2 zones", item(check, "/VBAT_PAD @ In4.Cu")["note"])
        regions = regress.regions_of(check)
        self.assertEqual(regions["/VBAT_PAD @ In3.Cu"]["pieces"], 1)
        self.assertAlmostEqual(regions["/VBAT_PAD @ In3.Cu"]["area_mm2"], 83.05, delta=0.05)
        self.assertGreater(len(regions["/VBAT_PAD @ In3.Cu"]["vias"]), 5)

    def test_n_021a_a_layer_plan_does_not_move_the_power_layers_of_e12(self):
        # the engine's plan calls In3 alone a power layer and (wrongly) In5 as well: the judge finds the layers on
        # the board itself - inner layers with supply zones of two or more nets - and has the same eight items
        plan = {"schema": 1, "layers": [{"name": layer, "role": "power_regions" if layer in ("In3.Cu", "In5.Cu")
                                         else "signal"} for layer in self.context().layers]}
        board = Board.load(REV_B)
        with_plan = Context(REV_B, board=board, classes=self.context().classes, planes=["In1.Cu", "In6.Cu"],
                            layer_plan=plan)
        check = cc.check_e12(with_plan)
        self.assertEqual(check["power_layers"], ["In3.Cu", "In4.Cu"])
        self.assertEqual(names(check), names(cc.check_e12(self.context())))
        self.assertEqual(len(check["items"]), 8)
        self.assertIn("never from a layer plan", check["power_layers_from"])
        # where hard rule HR-SI-08 looks (N-021b): every inner layer with a zone of a supply net
        self.assertEqual(cc.supply_layers(with_plan), ["In3.Cu", "In4.Cu"])

    def test_case_037_single_vias_of_rev_a_are_under_rated(self):
        currents = {"/VBAT_PAD": {"amps": 3.0}, "/Power/10V_RAW": {"amps": 2.0}, "/10V_VTX": {"amps": 2.0}}
        rev_a = cc.check_e11(self.context(REV_A, currents))
        failing = {entry["item"]: entry for entry in rev_a["items"] if not entry["pass"]}
        for name, needed in (("/VBAT_PAD @ (154.6, 119.8)", 3), ("/Power/10V_RAW @ (153.0, 100.5)", 2),
                             ("/10V_VTX @ (134.5, 112.2)", 2)):
            self.assertIn(name, failing)
            self.assertEqual((failing[name]["vias"], failing[name]["needed"], failing[name]["drill_mm"]), (1, needed, 0.2))
        self.assertAlmostEqual(CALC.via_current_a(0.2, 18.0, 10.0), 1.12, delta=0.005)     # FINDINGS: "1.12 to 1.46 A"
        # Rev B: five vias in the battery pad, two at the 10 V via
        rev_b = cc.check_e11(self.context(REV_B, currents))
        battery = item(rev_b, "/VBAT_PAD @ (155.1, 121.4)")
        self.assertEqual((battery["vias"], battery["needed"], battery["pass"]), (5, 3, True))
        ten = item(rev_b, "/Power/10V_RAW @ (152.9, 100.2)")
        self.assertEqual((ten["vias"], ten["needed"], ten["pass"]), (2, 2, True))

    def test_the_08_mm_power_tracks_of_the_master_are_narrow_for_3_a(self):
        # ACCEPTANCE_NOTES N-011, "what stays a finding": 0.8 mm where 3 A needs 0.93 mm on an outer layer
        context = self.context(currents={"/5V_BEC": {"amps": 3.0}, "/VBAT_PAD": {"amps": 3.0}})
        needed = cc.required_width(context, "/5V_BEC", "F.Cu", 3.0)[0]
        self.assertAlmostEqual(needed, 0.93, delta=0.01)
        self.assertAlmostEqual(0.8 / needed, 0.86, delta=0.01)
        check = cc.check_e10(context)
        self.assertEqual(names(check), ["/5V_BEC", "/VBAT_PAD"])
        self.assertFalse(item(check, "/5V_BEC")["pass"])
        self.assertFalse(item(check, "/VBAT_PAD")["pass"])
        graph = cc.copper_graph(context, "/VBAT_PAD")
        widths = sorted({edge["track"][3] for number, edge in enumerate(graph.edges)
                         if edge["track"] and not graph.in_fill(number) and graph.edge_current(number)[0] == 3.0})
        self.assertEqual(widths, [0.8])

    def test_ground_tracks_inside_the_ground_pour_are_part_of_the_pour(self):
        context = self.context(currents={"/GND": {"amps": 3.0}})
        graph = cc.copper_graph(context, "/GND")
        tracks = [number for number, edge in enumerate(graph.edges) if edge["track"]]
        self.assertGreater(len(tracks), 30)
        self.assertTrue(all(graph.in_fill(number) for number in tracks))


class Esc(unittest.TestCase):
    def test_the_copper_graph_agrees_with_kicad_on_the_esc(self):
        board = Board.load(ESC)
        context = Context(ESC, board=board, classes={"nets": {}}, currents={"nets": {}}, planes=[])
        split = [net for net, pads in board.net_pads().items()
                 if net and len(pads) > 1 and len(cc.CopperGraph(context, net).components()[1]) > 1]
        self.assertEqual(split, [])


# ============================================================================================ KiCad's fill
ZONE = """	(zone
		(net {code})
		(net_name "{net}")
		(layer "{layer}")
		(uuid "{uuid}")
		(name "{name}")
		(hatch edge 0.5)
		(priority {priority})
		(connect_pads yes
			(clearance 0.2)
		)
		(min_thickness {min_thickness})
		(filled_areas_thickness no)
		(fill yes
			(thermal_gap 0.5)
			(thermal_bridge_width 0.5)
		)
		(polygon
			(pts
				{points}
			)
		)
	)
"""
NET_CODES = {"+5V": 1, "GND": 2, "+3V3": 4}


def zone_text(net: str, layer: str, outline, name: str, min_thickness: float = 0.25, priority: int = 1) -> str:
    points = " ".join(f"(xy {x} {y})" for x, y in outline)
    return ZONE.format(code=NET_CODES[net], net=net, layer=layer, uuid=uuid.uuid4(), name=name, priority=priority,
                       min_thickness=min_thickness, points=points)


class LandsAlone(unittest.TestCase):
    """ACCEPTANCE_NOTES N-023q as geometry (checks_current.lands_alone): a piece of fill that is nothing but the land
    of a via or the copper of a pad of the net - it holds it and lies wholly inside it grown by the zone's clearance -
    is no piece of the rail. (On KiCad's own fill: Filled.test_n_023q_... and test_gate.WithKiCad.)"""

    BODY = box(0.0, 0.0, 30.0, 20.0)
    LAND = Point(50.0, 10.0).buffer(0.3)                             # a via of 0.6 mm outside the body

    def test_a_piece_inside_the_land_of_its_own_via(self):
        under = Point(50.0, 10.0).buffer(0.295)                      # measured: 0.274 mm2 under a land of 0.282 mm2
        self.assertEqual(cc.lands_alone([self.BODY, under], [self.LAND], 0.2), [1])
        # two holes that run together: the piece reaches 0.1 mm beyond the land (measured: 0.104 mm), less than the
        # clearance of 0.3 mm
        oval = under.union(Point(50.1, 10.0).buffer(0.295))
        self.assertEqual(cc.lands_alone([self.BODY, oval], [self.LAND], 0.3), [1])
        self.assertEqual(cc.lands_alone([self.BODY, oval], [self.LAND], 0.05), [])       # beyond a clearance of 0.05

    def test_a_piece_that_is_more_than_the_land_or_holds_none_stays_a_piece(self):
        wide = Point(50.0, 10.0).buffer(0.6)                         # 0.3 mm of copper round the land, clearance 0.2
        self.assertEqual(cc.lands_alone([self.BODY, wide], [self.LAND], 0.2), [])
        under = Point(50.0, 10.0).buffer(0.295)
        elsewhere = Point(60.0, 10.0).buffer(0.3)                    # no via or pad of the net touches the piece
        self.assertEqual(cc.lands_alone([self.BODY, under], [elsewhere], 0.2), [])
        self.assertEqual(cc.lands_alone([self.BODY, under], [], 0.2), [])

    def test_the_largest_piece_of_a_fill_is_never_a_land(self):
        land_a, land_b = Point(5.0, 5.0).buffer(0.3), Point(8.0, 5.0).buffer(0.3)
        under_a, under_b = Point(5.0, 5.0).buffer(0.29), Point(8.0, 5.0).buffer(0.2)
        self.assertEqual(cc.lands_alone([under_a], [land_a], 0.2), [])                   # a zone that is one small piece
        self.assertEqual(cc.lands_alone([under_a, under_b], [land_a, land_b], 0.2), [1])  # all lands: the largest stays


class SpokesAlone(unittest.TestCase):
    """ACCEPTANCE_NOTES N-023s as geometry (checks_current.spokes_alone): a piece of fill that is nothing but relief
    spokes between pads of the net - it touches them, lies wholly inside them grown by the relief gap and the
    clearance, and each of them has copper of the main piece at it - is no piece of the plane. Two pads of 1.6 mm,
    2.54 mm apart, in one hole of the plane (their relief gaps meet); the zone's gap and clearance 0.4 mm each, as on
    video_4layer. (On KiCad's own fill: TheBarsOfVideo4Layer below; in the gate: test_gate.ABarOfReliefSpokes.)"""

    HOLED = box(0.0, 0.0, 30.0, 20.0).difference(box(9.0, 9.0, 13.6, 11.0))
    PAD_A, PAD_B = Point(10.0, 10.0).buffer(0.8), Point(12.54, 10.0).buffer(0.8)
    SPOKE_A, SPOKE_B = box(9.85, 8.9, 10.15, 9.5), box(12.39, 8.9, 12.69, 9.5)      # from the plane to each pad
    BAR = box(10.0, 9.85, 12.54, 10.15)                                             # the two spokes that face each other

    def plane(self, *spokes):
        body = self.HOLED
        for spoke in spokes:
            body = body.union(spoke)
        return body

    def test_a_bar_between_two_pads_that_keep_a_spoke_of_their_own_is_no_piece(self):
        pieces = [self.plane(self.SPOKE_A, self.SPOKE_B), self.BAR]
        self.assertEqual(cc.spokes_alone(pieces, [self.PAD_A, self.PAD_B], 0.4, 0.4), [1])
        # the order of the pieces does not matter, and a land that is not touched does not either
        far = Point(25.0, 5.0).buffer(0.8)
        self.assertEqual(cc.spokes_alone(list(reversed(pieces)), [far, self.PAD_B, self.PAD_A], 0.4, 0.4), [0])

    def test_a_bar_whose_pads_have_no_other_spoke_stays_a_piece(self):
        # (c): the two pads hang on the bar alone - the plane does not reach them: that is a cut
        self.assertEqual(cc.spokes_alone([self.plane(), self.BAR], [self.PAD_A, self.PAD_B], 0.4, 0.4), [])
        # one pad with a spoke of its own, the other without: still a piece - EVERY pad it touches
        self.assertEqual(cc.spokes_alone([self.plane(self.SPOKE_A), self.BAR], [self.PAD_A, self.PAD_B], 0.4, 0.4), [])
        self.assertEqual(cc.spokes_alone([self.plane(self.SPOKE_B), self.BAR], [self.PAD_A, self.PAD_B], 0.4, 0.4), [])

    def test_a_piece_that_holds_fill_beyond_the_reliefs_of_its_pads_stays_a_piece(self):
        # (b): the piece reaches 2 mm to the left of pad A's centre, 1.2 mm beyond its copper - more than gap + clearance (0.8 mm)
        holed = box(0.0, 0.0, 30.0, 20.0).difference(box(6.5, 9.0, 13.6, 11.0))
        plane = holed.union(self.SPOKE_A).union(self.SPOKE_B)
        long_piece = box(8.0, 9.85, 12.54, 10.15)
        self.assertEqual(cc.spokes_alone([plane, long_piece], [self.PAD_A, self.PAD_B], 0.4, 0.4), [])
        self.assertEqual(cc.spokes_alone([plane, self.BAR], [self.PAD_A, self.PAD_B], 0.4, 0.4), [1])     # the bar itself: none
        # with the clearance alone (a zone that names no relief gap) the middle of the bar is 0.07 mm beyond the pads
        self.assertEqual(cc.spokes_alone([plane, self.BAR], [self.PAD_A, self.PAD_B], 0.4, 0.0), [])
        self.assertEqual(cc.spokes_alone([plane, self.BAR], [self.PAD_A, self.PAD_B], 0.4, None), [])

    def test_a_piece_that_touches_no_pad_and_the_largest_piece_are_never_one(self):
        plane = self.plane(self.SPOKE_A, self.SPOKE_B)
        elsewhere = [Point(25.0, 5.0).buffer(0.8)]
        self.assertEqual(cc.spokes_alone([plane, self.BAR], elsewhere, 0.4, 0.4), [])                    # (a)
        self.assertEqual(cc.spokes_alone([plane, self.BAR], [], 0.4, 0.4), [])
        self.assertEqual(cc.spokes_alone([self.BAR], [self.PAD_A, self.PAD_B], 0.4, 0.4), [])            # a fill of one piece
        # a fill that is all bars keeps its largest as the piece of the plane: a second, shorter bar between the same
        # pads is left out, the first never
        second = box(10.4, 10.3, 12.14, 10.5)
        self.assertEqual(cc.spokes_alone([self.BAR, second], [self.PAD_A, self.PAD_B], 0.4, 0.4), [1])
        self.assertEqual(cc.spokes_alone([second, self.BAR], [self.PAD_A, self.PAD_B], 0.4, 0.4), [0])

    def test_what_is_a_land_alone_already_is_not_asked_again(self):
        pieces = [self.plane(self.SPOKE_A, self.SPOKE_B), self.BAR]
        self.assertEqual(cc.spokes_alone(pieces, [self.PAD_A, self.PAD_B], 0.4, 0.4, skip={1}), [])
        # and N-023q is as it was: the bar is no land alone (it lies in no ONE pad grown by the clearance)
        self.assertEqual(cc.lands_alone(pieces, [self.PAD_A, self.PAD_B], 0.4), [])


@unittest.skipIf(QUICK, "starts KiCad on video_4layer (twice)")
class TheBarsOfVideo4Layer(unittest.TestCase):
    """N-023s on KiCad's own fill of video_4layer (K-223; the case of K-501's row video_4layer.place): the +5V plane on
    In2 and the two bars of 0.528 mm2 between pads 7 and 8 of U21 and of U1 - on the designer's placement without its
    tracks (the route input of the benchmark) and on the designer's own board, where a real second piece of 94.3 mm2
    stays a piece."""

    @classmethod
    def setUpClass(cls):
        cls.work = SCRATCH / f"k223_{uuid.uuid4().hex[:8]}"
        cls.work.mkdir(parents=True)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.work, ignore_errors=True)

    def judged(self, name: str, board: Path, rules_of: Optional[Path] = None) -> Context:
        result = drc.run(board, parity=False, work_dir=self.work / name, context_of=rules_of)
        return Context(board_path=board, filled_board=result["filled_board"], drc=result,
                       classes=VIDEO_JUDGE / "classes.json", currents=VIDEO_JUDGE / "currents.json", rules_from=rules_of)

    def test_the_designers_placement_three_polygons_one_piece(self):
        context = self.judged("route_input", VIDEO_ROUTE)
        self.assertEqual(cc.supply_layers(context), ["In2.Cu"])
        plane = next(zone for zone in context.board.copper_zones if zone.net == "+5V" and "In2.Cu" in zone.layers)
        self.assertEqual(plane.pieces("In2.Cu"), 3)                              # KiCad's fill: the plane and two bars
        rail, lands = cc.fill_pieces(context, "+5V", "In2.Cu")
        self.assertEqual((len(rail), len(lands)), (3, 0))                        # the count of N-023q alone: as it was
        parts = cc.fill_parts(context, "+5V", "In2.Cu")
        self.assertEqual((len(parts["rail"]), len(parts["lands_alone"]), len(parts["spokes_alone"])), (1, 0, 2))
        for bar in parts["spokes_alone"]:
            self.assertAlmostEqual(bar.area, 0.528, delta=0.01)
        region = next(entry for entry in cc.regions(context, ["In2.Cu"], with_islands=True) if entry["key"] == "+5V @ In2.Cu")
        self.assertEqual((region["pieces"], region["spokes_alone"], region["islands"]), (1, 2, 0))
        self.assertAlmostEqual(region["spokes_alone_mm2"], 1.056, delta=0.02)
        self.assertEqual(sorted(tuple(bar["between"]) for bar in region["spokes_alone_at"]), [("U1.7", "U1.8"), ("U21.7", "U21.8")])
        self.assertEqual(len(region["piece_areas_mm2"]), 1)
        # without `with_islands` - the entries of the scored check E12 - nothing is new: three pieces, no such key
        as_e12 = next(entry for entry in cc.regions(context, ["In2.Cu"]) if entry["key"] == "+5V @ In2.Cu")
        self.assertEqual(as_e12["pieces"], 3)
        self.assertNotIn("spokes_alone", as_e12)
        # (E12 itself has no item on this board: no inner layer carries supply zones of two nets)
        self.assertEqual(cc.check_e12(context)["items"], [])

    def test_the_designers_board_keeps_its_real_second_piece(self):
        context = self.judged("designer", VIDEO, rules_of=VIDEO_ROUTE)
        parts = cc.fill_parts(context, "+5V", "In2.Cu")
        self.assertEqual((len(parts["rail"]), len(parts["spokes_alone"])), (2, 2))
        self.assertAlmostEqual(parts["rail"][1].area, 94.35, delta=0.5)          # behind a line of antipads: a piece
        region = next(entry for entry in cc.regions(context, ["In2.Cu"], with_islands=True) if entry["key"] == "+5V @ In2.Cu")
        self.assertEqual((region["pieces"], region["spokes_alone"]), (2, 2))
        self.assertEqual(len(cc.fill_pieces(context, "+5V", "In2.Cu")[0]), 4)    # KiCad's four polygons


class Filled(unittest.TestCase):
    """Fixtures KiCad fills: the G4 board without routing, with supply zones on In3 and vias."""

    @classmethod
    def setUpClass(cls):
        cls.work = SCRATCH / f"k207_{uuid.uuid4().hex[:8]}"
        cls.work.mkdir(parents=True)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.work, ignore_errors=True)

    def judged(self, name: str, zones, vias, tracks=(), via_size=(0.4, 0.2)) -> tuple:
        """Write the fixture, have KiCad fill and check it -> (context on the filled copy, drc result)."""
        board = Board.load(G4)
        board.strip_routing()
        for net, position in vias:
            board.add_via(net, position, *via_size)
        for net, layer, points, width in tracks:
            for start, end in zip(points, points[1:]):
                board.add_track(net, layer, start, end, width)
        text = board.dumps()
        marker = "\t(embedded_fonts no)"                    # the last one closes the board
        cut = text.rindex(marker)
        text = text[:cut] + "".join(zones) + text[cut:]
        folder = self.work / name
        folder.mkdir()
        path = folder / "fixture.kicad_pcb"
        path.write_text(text, encoding="utf-8")
        result = drc.run(path, parity=False, refill=True, work_dir=folder / "work")
        classes = {"nets": {net: {"class": kind} for net, kind in G4_NETS.items()}, "ground_nets": ["GND"]}
        return Context(path, filled_board=result["filled_board"], drc=result, classes=classes,
                       currents={"nets": {"+5V": {"amps": 2.0}}}, planes=["In1.Cu"]), result

    def test_case_007_a_foreign_via_in_the_neck_of_a_supply_zone(self):
        # +5V on In3: two fields of 6 x 6 mm joined by a neck of 0.5 mm; a small +3V3 zone makes In3 a power layer
        dumbbell = [(110, 100), (116, 100), (116, 102.75), (120, 102.75), (120, 100), (126, 100), (126, 106),
                    (120, 106), (120, 103.25), (116, 103.25), (116, 106), (110, 106)]
        zones = [zone_text("+5V", "In3.Cu", dumbbell, "rail_5v"),
                 zone_text("+3V3", "In3.Cu", [(130, 100), (136, 100), (136, 106), (130, 106)], "rail_3v3")]
        vias = [("+5V", (113.0, 103.0)), ("+5V", (123.0, 103.0))]
        before, _drc = self.judged("case007_before", zones, vias)
        check_before = cc.check_e12(before)
        self.assertEqual(check_before["power_layers"], ["In3.Cu"])
        self.assertEqual(names(check_before), ["+3V3 @ In3.Cu", "+5V @ In3.Cu"])
        rail = item(check_before, "+5V @ In3.Cu")
        self.assertEqual((rail["value"], rail["vias"], rail["not_in_fill"], rail["pass"]), (1, 2, 0, True))
        self.assertAlmostEqual(rail["area_mm2"], 36.0 + 36.0 + 4.0 * 0.5, delta=1.5)
        # the neck is what E10 measures for a net joined by a zone: the two vias carry the net's 2 A here
        after, _drc = self.judged("case007_after", zones, vias + [("GND", (118.0, 103.0))])
        check_after = cc.check_e12(after)
        split = item(check_after, "+5V @ In3.Cu")
        self.assertEqual((split["value"], split["pass"]), (2, False))
        self.assertIn("pieces", split["note"])
        self.assertTrue(item(check_after, "+3V3 @ In3.Cu")["pass"])
        # the gate's comparison of the two states: one more piece is never allowed
        compared = regress.compare_regions(check_before, check_after)
        self.assertFalse(compared["ok"])
        changed = {entry["region"]: entry for entry in compared["changed"]}
        self.assertEqual(changed["+5V @ In3.Cu"]["pieces"], [1, 2])
        self.assertTrue(changed["+5V @ In3.Cu"]["blocking"])

    def test_the_neck_of_a_zone_that_joins_two_pads_is_measured_for_e10(self):
        # the same dumbbell; its two vias are joined to C1.1 and U1.3 on the front: the zone is the only way
        dumbbell = [(110, 100), (116, 100), (116, 102.75), (120, 102.75), (120, 100), (126, 100), (126, 106),
                    (120, 106), (120, 103.25), (116, 103.25), (116, 106), (110, 106)]
        zones = [zone_text("+5V", "In3.Cu", dumbbell, "rail_5v")]
        vias = [("+5V", (113.0, 103.0)), ("+5V", (123.0, 103.0))]
        tracks = [("+5V", "F.Cu", [(113.0, 100.0), (113.0, 103.0)], 1.0),
                  ("+5V", "F.Cu", [(123.0, 103.0), (123.0, 96.0), (122.3, 96.0), (122.3, 93.0)], 1.0)]
        context, _drc = self.judged("neck", zones, vias, tracks)
        context.drc = {"unconnected_by_net": {}}                             # J1.1 stays open: not the point here
        graph = cc.copper_graph(context, "+5V")
        necks = cc.zone_necks(context, graph)
        inside = [neck for neck in necks if neck["kind"].startswith("neck in the fill")]
        self.assertEqual(len(inside), 1)
        self.assertAlmostEqual(inside[0]["width_mm"], 0.5, delta=0.03)       # the drawn neck
        self.assertEqual(inside[0]["amps"], 2.0)
        needed = width_for(2.0, plane_dist=0.64)                             # In3 is 0.64 mm from the plane In1
        self.assertAlmostEqual(inside[0]["ratio"], 0.5 / needed, delta=0.06)
        entry = item(cc.check_e10(context), "+5V")
        self.assertFalse(entry["pass"])
        self.assertIn("neck in the fill", entry["note"])
        self.assertAlmostEqual(entry["value"], 0.5 / needed, delta=0.06)
        # what reaches each via from the fill is plenty: the whole ring round its land
        rings = [neck for neck in necks if neck["kind"].startswith("fill at via")]
        self.assertEqual(len(rings), 2)
        self.assertTrue(all(neck["width_mm"] > 1.2 for neck in rings))

    def test_case_015_webs_below_the_minimum_width_are_dropped_by_the_fill(self):
        # +5V on In3: a field with a finger of 2.0 mm, minimum width 0.8 mm; C1.1 hangs on the field, U1.3 on the
        # end of the finger
        shape = [(109, 101), (117, 101), (117, 104), (131, 104), (131, 106), (117, 106), (117, 109), (109, 109)]
        zones = [zone_text("+5V", "In3.Cu", shape, "rail_5v", min_thickness=0.8),
                 zone_text("+3V3", "In3.Cu", [(140, 100), (146, 100), (146, 106), (140, 106)], "rail_3v3")]
        vias = [("+5V", (113.0, 103.0)), ("+5V", (129.0, 105.0))]
        tracks = [("+5V", "F.Cu", [(113.0, 100.0), (113.0, 103.0)], 0.5),
                  ("+5V", "F.Cu", [(129.0, 105.0), (129.0, 96.0), (122.3, 96.0), (122.3, 93.0)], 0.5)]
        before, drc_before = self.judged("case015_before", zones, vias, tracks)
        rail = item(cc.check_e12(before), "+5V @ In3.Cu")
        self.assertEqual((rail["value"], rail["vias"], rail["pass"]), (1, 2, True))
        # three foreign vias across the finger: 0.1 mm webs between their clearances
        cut = [("GND", (124.0, 104.1)), ("GND", (124.0, 105.0)), ("GND", (124.0, 105.9))]
        after, drc_after = self.judged("case015_after", zones, vias + cut, tracks)
        rail = item(cc.check_e12(after), "+5V @ In3.Cu")
        self.assertFalse(rail["pass"])
        self.assertTrue(rail["value"] != 1 or rail["not_in_fill"] > 0)
        # the far pad is no longer connected in KiCad's own check
        self.assertGreater(drc_after["unconnected_by_net"].get("+5V", 0), drc_before["unconnected_by_net"].get("+5V", 0))
        compared = regress.compare_regions(cc.check_e12(before), cc.check_e12(after))
        self.assertFalse(compared["ok"])

    def test_n_023q_the_land_of_a_rails_own_via_in_the_hole_of_another_zone_is_no_piece_of_the_rail(self):
        # +5V on In3 (priority 1, holds the pad J1.1) under a +3V3 pour (priority 2); a +5V via inside the pour, tied
        # to the pad C1.1 by a track on the front. KiCad's fill of +5V has two pieces - the rail and the land of the
        # via in the hole the pour keeps round it. E12 counts one piece and says what it left out.
        rail = zone_text("+5V", "In3.Cu", [(102, 84), (130, 84), (130, 108), (102, 108)], "rail_5v", priority=1)
        pour = zone_text("+3V3", "In3.Cu", [(123, 98), (128.5, 98), (128.5, 104), (123, 104)], "pour_3v3", priority=2)
        tie = [("+5V", "F.Cu", [(113.0, 100.0), (113.0, 102.5), (125.5, 102.5)], 0.25)]
        context, _drc = self.judged("land", [rail, pour], [("+5V", (125.5, 102.5))], tie, via_size=(0.6, 0.3))
        filled = next(zone for zone in context.board.copper_zones if zone.name == "rail_5v")
        self.assertEqual(filled.pieces("In3.Cu"), 2)
        check = cc.check_e12(context)
        self.assertEqual(check["power_layers"], ["In3.Cu"])
        entry = item(check, "+5V @ In3.Cu")
        self.assertEqual((entry["value"], entry["vias"], entry["not_in_fill"], entry["pass"]), (1, 1, 0, True))
        self.assertIn("1 land(s) of its own vias or pads in the hole of another zone", entry["note"])
        self.assertIn("no piece of the rail (N-023q)", entry["note"])
        region = next(found for found in check["regions"] if found["key"] == "+5V @ In3.Cu")
        self.assertEqual((region["pieces"], region["pieces_of_the_worst_zone"], region["lands_alone"]), (1, 1, 1))
        self.assertEqual(len(region["piece_areas_mm2"]), 1)
        self.assertAlmostEqual(region["lands_alone_mm2"], 0.274, delta=0.02)     # the land of a 0.6 mm via: 0.283 mm2
        # the other rail of the layer has no such piece and no such key
        self.assertNotIn("lands_alone", next(found for found in check["regions"] if found["key"] == "+3V3 @ In3.Cu"))
        # MEASURED beside it: with a via of 0.4 mm in the same place KiCad's fill of the rail has no second piece -
        # one piece, nothing to leave out
        small, _drc = self.judged("land_small", [rail, pour], [("+5V", (125.5, 102.5))], tie)
        self.assertEqual(next(zone for zone in small.board.copper_zones if zone.name == "rail_5v").pieces("In3.Cu"), 1)
        region = next(found for found in cc.check_e12(small)["regions"] if found["key"] == "+5V @ In3.Cu")
        self.assertEqual(region["pieces"], 1)
        self.assertNotIn("lands_alone", region)


if __name__ == "__main__":
    unittest.main()
