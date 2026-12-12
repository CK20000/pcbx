"""
Tests of the signal-integrity checks E1, E2, E3 (task K-204; definitions: ACCEPTANCE.md section 6).

Numbers of the owner's notes reproduced on his own boards (sources/FC/H743_FC/analysis/REV_B_LOG.md:164-212):
    CASE-027  fast nets on In4, the layer without a reference: Rev A /SPI3_SCK 15.11 mm and /SPI2_MISO 30.10 mm,
              Rev B 0.00 mm and 6.43 mm
    CASE-028  length of the 23 fast nets without ground above or below: Rev A 93.17 mm, Rev B 48.44 mm, per net
    CASE-029  parallel run on In4 / In5: /SPI3_MISO beside /FLASH_CS 3.72 mm (Rev B), /SPI2_MISO beside /UART6_TX
              14.76 mm (Rev A)
The board tests read KiCad's saved fill of the checkpoints (no KiCad is started); the others work on a small
generated board with the ground copper given as polygons.
"""
from __future__ import annotations

import math
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

import shapely                                                    # noqa: E402
from shapely.geometry import Point, box                           # noqa: E402

from pcbx.board import Board                                      # noqa: E402
from pcbx.checker import checks_si                                # noqa: E402
from pcbx.checker.context import Context                          # noqa: E402

SEED = ROOT / "boards" / "synth_led_6layer" / "synth_led_6layer.kicad_pcb"       # 40 x 30 mm, six copper layers
SEED_2L = ROOT / "boards" / "synth_led_2layer" / "synth_led_2layer.kicad_pcb"
REV_B = ROOT / "boards" / "h743_fc" / "H743_FC.kicad_pcb"
REV_A = ROOT / "boards" / "h743_fc_checkpoints" / "before_revB_2026-11-28" / "H743_FC.kicad_pcb"

# net: (Rev A, Rev B) length without ground above or below in mm - the fast-net table of REV_B_LOG.md:180
FAST_NET_TABLE = {
    "/Memory_OSD/OSD_MISO_5V": (2.23, 2.23), "/SPI1_MISO": (0.76, 0.76), "/SPI1_MOSI": (0.76, 0.76),
    "/SPI1_SCK": (1.58, 1.58), "/SPI2_MISO": (32.33, 5.93), "/SPI2_MOSI": (4.02, 2.75), "/SPI2_SCK": (3.13, 3.13),
    "/SPI3_MISO": (7.58, 5.50), "/SPI3_MOSI": (2.34, 2.34), "/SPI3_SCK": (15.90, 3.13), "/SPI4_MISO": (0.0, 0.0),
    "/SPI4_MOSI": (0.0, 0.0), "/SPI4_SCK": (1.57, 1.57), "/USB_DM": (2.53, 2.53), "/USB_DP": (2.44, 2.44),
    "/Memory_OSD/OSD_VIN": (0.0, 0.0), "/Memory_OSD/VIDEO_AC": (9.00, 6.79), "/VIDEO_IN": (4.28, 4.28),
    "/VIDEO_OUT": (2.72, 2.72), "/MCU/HSE_IN": (0.0, 0.0), "/MCU/HSE_OUT": (0.0, 0.0),
    "/Memory_OSD/OSD_XFB": (0.0, 0.0), "/Memory_OSD/OSD_XIN": (0.0, 0.0)}
CRYSTAL_NETS = {"/MCU/HSE_IN", "/MCU/HSE_OUT", "/Memory_OSD/OSD_XFB", "/Memory_OSD/OSD_XIN"}
# Rev B routed length, vias (REV_B_LOG.md:180, columns "length" and "vias")
LENGTH_AND_VIAS = {"/SPI2_MISO": (58.40, 5), "/SPI3_SCK": (35.22, 4), "/USB_DM": (45.09, 2), "/USB_DP": (47.93, 2),
                   "/VIDEO_IN": (39.25, 5), "/SPI4_MISO": (5.86, 0), "/Memory_OSD/VIDEO_AC": (49.97, 6)}


def h743_classes(board: Board) -> dict:
    """Judge inputs for the tests: the 23 nets of the fast-net table are the fast nets (as the coordinator set
    for the time before the classifier exists); nets with a copper zone are supplies; the rest slow signals."""
    zone_nets = {zone.net for zone in board.copper_zones if zone.net}
    nets = {}
    for net in board.nets():
        if net == "/GND":
            name = "gnd"
        elif net in FAST_NET_TABLE:
            name = "clock_crystal" if net in CRYSTAL_NETS else ("diff_pair" if "USB" in net else "high_speed")
        elif net in zone_nets:
            name = "power_rail"
        else:
            name = "slow_digital"
        nets[net] = {"class": name, "reason": "test"}
    return {"schema": 1, "nets": nets, "ground_nets": ["/GND"]}


def synthetic(seed: Path = SEED, classes=None, ground=None, opens=None, reading=None, planes=None) -> Context:
    """The seed board without its routing; ground copper per layer given as polygons instead of KiCad's fill."""
    board = Board.load(seed)
    board.strip_routing()
    classes = classes or {"MID": "high_speed", "Net-(D1-A)": "slow_digital", "+9V": "power_rail", "GND": "gnd"}
    context = Context(seed, board=board, classes={"nets": {net: {"class": name} for net, name in classes.items()},
                                                  "ground_nets": ["GND"]},
                      drc={"unconnected_by_net": opens or {}}, plane_coverage_reference=reading, planes=planes)
    for layer in board.copper_layers:
        copper = (ground or {}).get(layer, shapely.Polygon())
        shapely.prepare(copper)
        context._ground_copper[layer] = copper
    return context


OUTLINE = box(100.0, 80.0, 140.0, 110.0)                     # the seed's board outline, 1200 mm2


def item(check: dict, net: str) -> dict:
    return next(entry for entry in check["items"] if entry["item"] == net)


# ============================================================================================ sampling
class Sampling(unittest.TestCase):
    def test_pieces_of_at_most_the_step_cover_the_whole_length(self):
        positions, tangents, piece = checks_si.sample_polyline([(0.0, 0.0), (1.0, 0.0)])
        self.assertEqual(len(positions), 20)
        self.assertAlmostEqual(piece, 0.05)
        self.assertAlmostEqual(positions[0][0], 0.025)
        self.assertAlmostEqual(positions[-1][0], 0.975)
        self.assertTrue(all(abs(t[0] - 1.0) < 1e-12 and abs(t[1]) < 1e-12 for t in tangents))
        positions, _tangents, piece = checks_si.sample_polyline([(0.0, 0.0), (0.12, 0.0)])
        self.assertEqual(len(positions), 3)
        self.assertAlmostEqual(piece * len(positions), 0.12)

    def test_a_bent_line_keeps_its_direction_per_piece(self):
        positions, tangents, piece = checks_si.sample_polyline([(0.0, 0.0), (1.0, 0.0), (1.0, 2.0)])
        self.assertAlmostEqual(piece * len(positions), 3.0)
        self.assertAlmostEqual(tangents[0][0], 1.0)
        self.assertAlmostEqual(tangents[-1][1], 1.0)
        self.assertAlmostEqual(positions[-1][0], 1.0)

    def test_nothing_to_sample(self):
        self.assertEqual(len(checks_si.sample_polyline([(1.0, 1.0), (1.0, 1.0)])[0]), 0)
        self.assertEqual(len(checks_si.sample_polyline([(1.0, 1.0)])[0]), 0)


# ============================================================================================ E1
class GroundUnderFastNets(unittest.TestCase):
    def test_a_via_end_costs_the_clearance_hole_plus_half_the_track_width(self):
        # plane on In1 with the clearance hole of a 0.4 mm via: radius 0.2 + 0.12 = 0.32 mm
        hole = Point(110.0, 95.0).buffer(0.32, quad_segs=32)
        context = synthetic(ground={"In1.Cu": OUTLINE.difference(hole)})
        context.board.add_via("MID", (110.0, 95.0), 0.4, 0.2)
        context.board.add_track("MID", "F.Cu", (110.0, 95.0), (115.0, 95.0), 0.15)
        check = checks_si.check_e1(context)
        entry = item(check, "MID")
        self.assertAlmostEqual(entry["value"], 0.32 + 0.075, delta=0.05)          # "about 0.4 mm per via end"
        self.assertEqual(entry["via_ends"], 1)
        self.assertAlmostEqual(entry["limit"], 0.4 * 1 + max(1.0, 0.10 * 5.0))
        self.assertTrue(entry["pass"])
        self.assertEqual(entry["by_layer"]["F.Cu"][0], 5.0)

    def test_ground_on_either_neighbour_counts_and_the_own_layer_does_not(self):
        context = synthetic(ground={"In2.Cu": OUTLINE})                   # ground only on the track's own layer
        context.board.add_track("MID", "In2.Cu", (105.0, 90.0), (125.0, 90.0), 0.2)
        entry = item(checks_si.check_e1(context), "MID")
        self.assertAlmostEqual(entry["value"], 20.0, delta=0.05)
        self.assertFalse(entry["pass"])                                    # allowance max(1.0, 2.0) = 2.0 mm
        self.assertEqual(entry["limit"], 2.0)
        for neighbour in ("In1.Cu", "In3.Cu"):
            context = synthetic(ground={neighbour: OUTLINE})
            context.board.add_track("MID", "In2.Cu", (105.0, 90.0), (125.0, 90.0), 0.2)
            self.assertEqual(item(checks_si.check_e1(context), "MID")["value"], 0.0, neighbour)

    def test_the_full_track_width_must_be_over_ground(self):
        # ground ends 0.05 mm inside the edge of a 0.3 mm track: the centre line is covered, the track is not
        context = synthetic(ground={"In1.Cu": box(100.0, 80.0, 140.0, 90.10)})
        context.board.add_track("MID", "F.Cu", (105.0, 90.0), (115.0, 90.0), 0.3)
        self.assertAlmostEqual(item(checks_si.check_e1(context), "MID")["value"], 10.0, delta=0.05)
        context = synthetic(ground={"In1.Cu": box(100.0, 80.0, 140.0, 90.16)})
        context.board.add_track("MID", "F.Cu", (105.0, 90.0), (115.0, 90.0), 0.3)
        self.assertEqual(item(checks_si.check_e1(context), "MID")["value"], 0.0)

    def test_on_a_two_layer_board_the_other_side_is_the_reference(self):
        context = synthetic(seed=SEED_2L, ground={"B.Cu": box(100.0, 80.0, 120.0, 110.0)})
        context.board.add_track("MID", "F.Cu", (110.0, 95.0), (130.0, 95.0), 0.25)
        entry = item(checks_si.check_e1(context), "MID")
        self.assertAlmostEqual(entry["value"], 10.0 + 0.125, delta=0.06)   # the half beyond x = 120 has no ground

    def test_only_fast_nets_are_items_and_an_unrouted_net_fails(self):
        context = synthetic(ground={"In1.Cu": OUTLINE}, opens={"MID": 2})
        check = checks_si.check_e1(context)
        self.assertEqual([entry["item"] for entry in check["items"]], ["MID"])
        entry = item(check, "MID")
        self.assertIsNone(entry["value"])
        self.assertFalse(entry["pass"])
        self.assertIn("not completely routed", entry["note"])

    def test_not_applicable_without_a_ground_zone(self):
        context = synthetic()
        for zone in [z for z in context.board.zones if z.net == "GND"]:
            context.board.remove(zone)
        check = checks_si.check_e1(context)
        self.assertEqual(check["items"], [])
        self.assertIn("no ground zone", check["note"])


# ============================================================================================ E2
class FastNetsOnLayersWithoutAReference(unittest.TestCase):
    def test_a_layer_beside_a_ground_plane_is_referenced_the_others_are_not(self):
        context = synthetic(ground={"In1.Cu": OUTLINE})                   # In1 is a plane: F and In2 are referenced
        context.board.add_track("MID", "F.Cu", (105.0, 90.0), (110.0, 90.0), 0.15)
        context.board.add_track("MID", "In2.Cu", (110.0, 90.0), (112.0, 90.0), 0.15)
        check = checks_si.check_e2(context)
        self.assertEqual(check["plane_layers"], ["In1.Cu"])
        self.assertEqual(check["unreferenced_layers"], ["In1.Cu", "In3.Cu", "In4.Cu", "B.Cu"])
        self.assertEqual(item(check, "MID")["value"], 0.0)
        self.assertTrue(item(check, "MID")["pass"])
        context.board.add_track("MID", "In3.Cu", (112.0, 90.0), (118.43, 90.0), 0.15)
        context._tracks = None
        entry = item(checks_si.check_e2(context), "MID")
        self.assertEqual(entry["value"], 6.43)
        self.assertFalse(entry["pass"])
        self.assertEqual(entry["by_layer"], {"F.Cu": 5.0, "In2.Cu": 2.0, "In3.Cu": 6.43})

    def test_eighty_percent_of_the_outline_makes_a_plane(self):
        enough = box(100.0, 80.0, 132.4, 110.0)                           # 81 % of 1200 mm2
        short = box(100.0, 80.0, 131.6, 110.0)                            # 79 %
        self.assertEqual(synthetic(ground={"In1.Cu": enough}).plane_layers, ["In1.Cu"])
        context = synthetic(ground={"In1.Cu": short})
        self.assertEqual(context.plane_layers, [])
        check = checks_si.check_e2(context)
        self.assertEqual(check["items"], [])
        self.assertIn("no ground plane layer", check["note"])
        self.assertAlmostEqual(check["planes"]["measured_here"]["In1.Cu"]["ground_share_of_outline"], 0.79, places=3)
        self.assertIn("measured on the judged board", check["planes"]["source"])

    def test_a_layer_with_more_than_five_percent_of_the_signal_tracks_is_no_plane(self):
        context = synthetic(ground={"In1.Cu": OUTLINE, "B.Cu": OUTLINE})
        context.board.add_track("MID", "F.Cu", (105.0, 90.0), (124.0, 90.0), 0.15)            # 19 mm
        context.board.add_track("Net-(D1-A)", "In1.Cu", (105.0, 100.0), (106.0, 100.0), 0.15)  # 1 mm = 5 %
        self.assertEqual(context.plane_layers, ["In1.Cu", "B.Cu"])
        context = synthetic(ground={"In1.Cu": OUTLINE, "B.Cu": OUTLINE})
        context.board.add_track("MID", "F.Cu", (105.0, 90.0), (124.0, 90.0), 0.15)
        context.board.add_track("Net-(D1-A)", "In1.Cu", (105.0, 100.0), (106.2, 100.0), 0.15)  # 1.2 mm = 5.9 %
        self.assertEqual(context.plane_layers, ["B.Cu"])
        # N-001: "signal track" here = a track of any net that is not a ground net - a supply track counts ...
        context = synthetic(ground={"In1.Cu": OUTLINE})
        context.board.add_track("MID", "F.Cu", (105.0, 90.0), (124.0, 90.0), 0.15)
        context.board.add_track("+9V", "In1.Cu", (105.0, 100.0), (115.0, 100.0), 0.5)
        self.assertEqual(context.plane_layers, [])
        # ... and a ground track does not
        context = synthetic(ground={"In1.Cu": OUTLINE})
        context.board.add_track("MID", "F.Cu", (105.0, 90.0), (124.0, 90.0), 0.15)
        context.board.add_track("GND", "In1.Cu", (105.0, 100.0), (115.0, 100.0), 0.5)
        self.assertEqual(context.plane_layers, ["In1.Cu"])

    def test_the_plane_set_of_the_judge_input_is_used_whatever_the_judged_board_measures(self):
        # N-001: the set is fixed per board. This result has cut In1 down to 50 %: E2 still judges against the
        # set, and the layer that fell below the definition is reported as a finding
        half = box(100.0, 80.0, 120.0, 110.0)
        context = synthetic(ground={"In1.Cu": half}, planes=["In1.Cu"])
        context.board.add_track("MID", "In3.Cu", (105.0, 90.0), (110.0, 90.0), 0.15)
        self.assertEqual(context.measured_plane_layers(), [])
        check = checks_si.check_e2(context)
        self.assertEqual(check["plane_layers"], ["In1.Cu"])
        self.assertEqual(item(check, "MID")["value"], 5.0)
        self.assertEqual(check["planes"]["below_definition"], ["In1.Cu"])
        self.assertIn("50.0 %", check["planes"]["findings"][0])
        self.assertEqual(check["planes"]["source"], "given")
        # a board whose judge input has no plane layer: not applicable, for everybody
        context = synthetic(ground={"In1.Cu": OUTLINE}, planes=[])
        self.assertEqual(context.measured_plane_layers(), ["In1.Cu"])
        self.assertEqual(checks_si.check_e2(context)["items"], [])


# ============================================================================================ E3
class ParallelRuns(unittest.TestCase):
    def pair(self, offset=0.3, angle=0.0, length=4.0, layers=("In3.Cu", "In4.Cu"), ground=None, classes=None):
        context = synthetic(ground=ground or {"In1.Cu": OUTLINE}, classes=classes)
        context.board.add_track("MID", layers[0], (110.0, 95.0), (110.0 + length, 95.0), 0.15)
        dx, dy = length * math.cos(math.radians(angle)), length * math.sin(math.radians(angle))
        context.board.add_track("Net-(D1-A)", layers[1], (110.0, 95.0 + offset), (110.0 + dx, 95.0 + offset + dy), 0.15)
        return context

    def test_a_run_longer_than_3_mm_fails_for_both_nets(self):
        check = checks_si.check_e3(self.pair(length=4.0))
        self.assertEqual(check["layer_pairs"], [["In2.Cu", "In3.Cu"], ["In3.Cu", "In4.Cu"], ["In4.Cu", "B.Cu"]])
        for net, other in (("MID", "Net-(D1-A)"), ("Net-(D1-A)", "MID")):
            entry = item(check, net)
            self.assertAlmostEqual(entry["value"], 4.0, delta=0.05)
            self.assertFalse(entry["pass"])
            self.assertEqual(entry["other_net"], other)
        self.assertEqual(len(check["runs_over_limit"]), 2)
        self.assertTrue(item(checks_si.check_e3(self.pair(length=2.9)), "MID")["pass"])

    def test_not_parallel_or_too_far_apart_is_no_run(self):
        self.assertEqual(item(checks_si.check_e3(self.pair(offset=0.7)), "MID")["value"], 0.0)
        self.assertEqual(item(checks_si.check_e3(self.pair(offset=0.02, angle=9.0)), "MID")["value"], 0.0)
        within = item(checks_si.check_e3(self.pair(offset=0.02, angle=7.0)), "MID")["value"]
        self.assertGreater(within, 3.0)                                    # 7 degrees: still parallel, until 0.6 mm apart

    def test_the_other_track_must_be_beside_not_ahead(self):
        context = synthetic(ground={"In1.Cu": OUTLINE})
        context.board.add_track("MID", "In3.Cu", (110.0, 95.0), (114.0, 95.0), 0.15)
        context.board.add_track("Net-(D1-A)", "In4.Cu", (114.3, 95.2), (118.3, 95.2), 0.15)     # starts where MID ends
        self.assertEqual(item(checks_si.check_e3(context), "MID")["value"], 0.0)

    def test_the_run_of_a_pair_is_the_whole_length_they_share_not_the_longest_stretch(self):
        # two stretches of 2 mm beside the same net (the owner's 14.76 mm of SPI2_MISO / UART6_TX is such a sum)
        context = synthetic(ground={"In1.Cu": OUTLINE})
        context.board.add_track("MID", "In3.Cu", (110.0, 95.0), (120.0, 95.0), 0.15)
        context.board.add_track("Net-(D1-A)", "In4.Cu", (110.0, 95.3), (112.0, 95.3), 0.15)
        context.board.add_track("Net-(D1-A)", "In4.Cu", (112.0, 95.3), (112.0, 98.0), 0.15)
        context.board.add_track("Net-(D1-A)", "In4.Cu", (116.0, 98.0), (116.0, 95.3), 0.15)
        context.board.add_track("Net-(D1-A)", "In4.Cu", (116.0, 95.3), (118.0, 95.3), 0.15)
        entry = item(checks_si.check_e3(context), "MID")
        self.assertAlmostEqual(entry["value"], 4.0, delta=0.11)
        self.assertFalse(entry["pass"])

    def test_same_layer_plane_layer_ground_and_supply_nets(self):
        # side by side on ONE layer is not this check
        self.assertEqual(item(checks_si.check_e3(self.pair(layers=("In3.Cu", "In3.Cu"))), "MID")["value"], 0.0)
        # a pair of layers with a plane in it is not coupled. In1 stays a ground plane layer only while it
        # carries at most 5 % of the signal track length: 4 mm of 104 mm here
        context = self.pair(layers=("F.Cu", "In1.Cu"))
        context.board.add_track("MID", "F.Cu", (102.0, 82.0), (138.0, 82.0), 0.15)
        context.board.add_track("MID", "F.Cu", (138.0, 82.0), (138.0, 108.0), 0.15)
        context.board.add_track("MID", "F.Cu", (138.0, 108.0), (104.0, 108.0), 0.15)
        self.assertEqual(context.plane_layers, ["In1.Cu"])
        self.assertEqual(item(checks_si.check_e3(context), "MID")["value"], 0.0)
        # with half of the signal tracks on it, In1 is no plane any more and the pair F / In1 is coupled
        context = self.pair(layers=("F.Cu", "In1.Cu"))
        self.assertEqual(context.plane_layers, [])
        self.assertGreater(item(checks_si.check_e3(context), "MID")["value"], 3.0)
        # outer layer beside an inner signal layer counts (at least one of the two is inner)
        self.assertGreater(item(checks_si.check_e3(self.pair(layers=("In4.Cu", "B.Cu"))), "MID")["value"], 3.0)
        # a ground track beside a signal is a return path, not an aggressor
        classes = {"MID": "high_speed", "Net-(D1-A)": "gnd", "+9V": "power_rail", "GND": "gnd"}
        check = checks_si.check_e3(self.pair(classes=classes))
        self.assertEqual(item(check, "MID")["value"], 0.0)
        # only signal nets are items; a supply net is not judged but couples into a signal beside it
        classes = {"MID": "high_speed", "Net-(D1-A)": "power_rail", "+9V": "power_rail", "GND": "gnd"}
        check = checks_si.check_e3(self.pair(classes=classes))
        self.assertEqual([entry["item"] for entry in check["items"]], ["MID"])
        self.assertGreater(item(check, "MID")["value"], 3.0)

    def test_applicable_only_with_an_inner_signal_layer(self):
        context = synthetic(seed=SEED_2L, ground={"B.Cu": OUTLINE})
        check = checks_si.check_e3(context)
        self.assertEqual(check["items"], [])
        self.assertIn("no inner signal layer", check["note"])

    def test_an_unrouted_signal_net_fails(self):
        context = synthetic(ground={"In1.Cu": OUTLINE}, opens={"Net-(D1-A)": 1})
        entry = item(checks_si.check_e3(context), "Net-(D1-A)")
        self.assertIsNone(entry["value"])
        self.assertFalse(entry["pass"])


# ============================================================================================ the owner's boards
class H743(unittest.TestCase):
    """CASE-027, CASE-028, CASE-029 on the H743 master (Rev B) and the checkpoint before Rev B (Rev A)."""

    @classmethod
    def setUpClass(cls):
        cls.boards = {"A": Board.load(REV_A), "B": Board.load(REV_B)}
        cls.classes = {key: h743_classes(board) for key, board in cls.boards.items()}

    def context(self, revision: str, reading: str = "allowed") -> Context:
        path = REV_A if revision == "A" else REV_B
        return Context(path, board=self.boards[revision], classes=self.classes[revision],
                       plane_coverage_reference=reading)

    def test_the_table_has_23_nets_and_they_are_the_fast_nets(self):
        self.assertEqual(len(FAST_NET_TABLE), 23)
        self.assertEqual(self.context("B").fast_nets, sorted(FAST_NET_TABLE))
        self.assertAlmostEqual(sum(v[0] for v in FAST_NET_TABLE.values()), 93.17, places=2)
        self.assertAlmostEqual(sum(v[1] for v in FAST_NET_TABLE.values()), 48.44, places=2)

    def test_case_028_length_without_ground_per_net(self):
        for revision, column, total in (("A", 0, 93.17), ("B", 1, 48.44)):
            check = checks_si.check_e1(self.context(revision))
            self.assertEqual(len(check["items"]), 23)
            close = [entry["item"] for entry in check["items"]
                     if abs(entry["value"] - FAST_NET_TABLE[entry["item"]][column]) <= 0.3]
            self.assertGreaterEqual(len(close), 20, f"Rev {revision}: nets within 0.3 mm of the table")
            self.assertEqual(len(close), 23, f"Rev {revision}: measured - every net is within 0.3 mm")
            self.assertAlmostEqual(check["sum_mm"], total, delta=3.0)
            self.assertAlmostEqual(check["sum_mm"], total, delta=0.35)       # measured: 93.32 and 48.72 mm
        check = checks_si.check_e1(self.context("B"))
        for net, noted in (("/USB_DM", 2.53), ("/USB_DP", 2.44), ("/SPI4_MISO", 0.0), ("/MCU/HSE_IN", 0.0),
                           ("/VIDEO_IN", 4.28), ("/SPI2_MISO", 5.93)):
            self.assertAlmostEqual(item(check, net)["value"], noted, delta=0.3, msg=net)

    def test_case_028_lengths_and_vias_of_the_table(self):
        context = self.context("B")
        check = checks_si.check_e1(context)
        for net, (length, vias) in LENGTH_AND_VIAS.items():
            entry = item(check, net)
            self.assertAlmostEqual(entry["length_mm"], length, delta=0.05, msg=net)
            self.assertEqual(len(context.vias_of(net)), vias, net)
            # a track leaves each via above and below (the two video nets: three at one of their vias); stubs
            # inside a via land are no exits of their own
            self.assertIn(entry["via_ends"], (2 * vias, 2 * vias + 1), net)
        self.assertEqual(item(check, "/USB_DM")["via_ends"], 4)
        self.assertEqual(item(check, "/SPI2_MISO")["via_ends"], 10)
        self.assertEqual(item(check, "/VIDEO_IN")["via_ends"], 11)

    def test_a_stub_inside_a_via_land_is_not_a_via_end(self):
        context = synthetic(ground={"In1.Cu": OUTLINE})
        context.board.add_via("MID", (110.0, 95.0), 0.4, 0.2)
        context.board.add_track("MID", "F.Cu", (110.0, 95.0), (110.05, 95.0), 0.15)      # 0.05 mm, inside the land
        context.board.add_track("MID", "F.Cu", (110.05, 95.0), (114.0, 95.0), 0.15)
        context.board.add_track("MID", "B.Cu", (110.0, 95.0), (110.0, 99.0), 0.15)
        self.assertEqual(checks_si.via_ends(context, "MID"), 2)
        self.assertEqual(checks_si.via_ends(context, "Net-(D1-A)"), 0)

    def test_what_passes_e1_is_what_the_notes_left_standing(self):
        # Rev A: the two nets that were moved (32.33 and 15.90 mm), SPI3_MISO (7.58 mm) and SPI2_MOSI (4.02 mm
        # against 0.4 x 6 via ends + 1.43 = 3.83 mm); Rev B: only SPI3_MISO (5.50 mm against 3.13 mm, still on In4)
        results = {r: checks_si.check_e1(self.context(r)) for r in ("A", "B")}
        failing = {r: sorted(e["item"] for e in check["items"] if not e["pass"]) for r, check in results.items()}
        self.assertEqual(failing["A"], ["/SPI2_MISO", "/SPI2_MOSI", "/SPI3_MISO", "/SPI3_SCK"])
        self.assertEqual(failing["B"], ["/SPI3_MISO"])
        entry = item(results["B"], "/SPI3_MISO")
        self.assertAlmostEqual(entry["value"], 5.50, delta=0.05)
        self.assertAlmostEqual(entry["limit"], 0.4 * 4 + max(1.0, 0.10 * 15.31), delta=0.02)

    def test_case_027_fast_nets_on_in4(self):
        for revision, noted in (("A", {"/SPI3_SCK": 15.11, "/SPI2_MISO": 30.10}),
                                ("B", {"/SPI3_SCK": 0.00, "/SPI2_MISO": 6.43})):
            check = checks_si.check_e2(self.context(revision))
            self.assertEqual(check["plane_layers"], ["In1.Cu", "In6.Cu"])
            self.assertEqual(check["unreferenced_layers"], ["In1.Cu", "In3.Cu", "In4.Cu", "In6.Cu"])
            for net, length in noted.items():
                entry = item(check, net)
                self.assertAlmostEqual(entry["by_layer"].get("In4.Cu", 0.0), length, delta=0.05, msg=f"Rev {revision} {net}")
                self.assertAlmostEqual(entry["value"], length, delta=0.05, msg=f"Rev {revision} {net}")
                self.assertEqual(entry["pass"], length == 0.0)
        # "still on In4 and not asked to move" (REV_B_LOG.md:207): SPI3_MISO 6.79, VIDEO_AC 5.85, SPI2_MOSI 2.47 mm
        check = checks_si.check_e2(self.context("B"))
        still = {entry["item"]: entry["value"] for entry in check["items"] if not entry["pass"]}
        self.assertEqual(sorted(still), ["/Memory_OSD/VIDEO_AC", "/SPI2_MISO", "/SPI2_MOSI", "/SPI3_MISO"])
        self.assertAlmostEqual(still["/SPI3_MISO"], 6.79, delta=0.05)
        self.assertAlmostEqual(still["/Memory_OSD/VIDEO_AC"], 5.85, delta=0.05)
        self.assertAlmostEqual(still["/SPI2_MOSI"], 2.47, delta=0.05)
        self.assertAlmostEqual(sum(still.values()), 21.5, delta=0.1)        # "fast-net copper on In4: 60.3 -> 21.5 mm"

    def test_the_ground_planes_of_the_h743_by_both_readings_of_the_80_percent(self):
        # MEASURED: In1 has 79.2 % of the outline under ground copper (87.2 % of the area where the four grommet
        # rule areas allow a fill), In6 82.4 %. Read literally only In6 is a ground plane layer.
        literal = self.context("B", reading="outline")
        coverage = literal.coverage()
        self.assertAlmostEqual(coverage["In1.Cu"]["ground_share_of_outline"], 0.792, delta=0.002)
        self.assertAlmostEqual(coverage["In1.Cu"]["ground_share_of_allowed"], 0.872, delta=0.002)
        self.assertAlmostEqual(coverage["In6.Cu"]["ground_share_of_outline"], 0.824, delta=0.002)
        self.assertAlmostEqual(coverage["In4.Cu"]["ground_mm2"], 924.8, delta=0.5)     # the notes: In4 pour 924.8 mm2
        self.assertEqual(literal.plane_layers, ["In6.Cu"])
        ruled = self.context("B")                                           # the reading of N-001
        self.assertEqual(ruled.plane_layers, ["In1.Cu", "In6.Cu"])
        document = ruled.planes_document("h743_fc", "boards/h743_fc/H743_FC.kicad_pcb", "human original")
        self.assertEqual(document["plane_layers"], ["In1.Cu", "In6.Cu"])
        self.assertEqual(document["ground_nets"], ["/GND"])
        self.assertAlmostEqual(document["layers"]["In4.Cu"]["ground_share_of_fillable"], 0.790, delta=0.002)
        self.assertAlmostEqual(document["layers"]["In4.Cu"]["signal_track_share"], 0.093, delta=0.002)
        self.assertFalse(document["layers"]["In4.Cu"]["plane"])
        # the same set given as the judge input: nothing below the definition on the board it was measured on
        judged = Context(REV_B, board=self.boards["B"], classes=self.classes["B"], planes=document)
        self.assertEqual(judged.planes_report()["below_definition"], [])
        self.assertEqual(judged.plane_layers, ["In1.Cu", "In6.Cu"])
        check = checks_si.check_e2(literal)
        self.assertEqual(sum(1 for entry in check["items"] if not entry["pass"]), 23)   # every fast net touches F.Cu
        self.assertAlmostEqual(item(check, "/SPI2_MISO")["value"], 2.78 + 28.75 + 6.43, delta=0.05)

    def test_case_029_parallel_run_of_spi3_miso_beside_flash_cs(self):
        check = checks_si.check_e3(self.context("B"))
        self.assertEqual(check["layer_pairs"], [["In2.Cu", "In3.Cu"], ["In3.Cu", "In4.Cu"], ["In4.Cu", "In5.Cu"]])
        entry = item(check, "/SPI3_MISO")
        self.assertAlmostEqual(entry["value"], 3.72, delta=0.2)
        self.assertEqual(entry["other_net"], "/FLASH_CS")
        self.assertEqual(entry["layers"], ["In4.Cu", "In5.Cu"])
        self.assertFalse(entry["pass"])
        over = [e["item"] for e in check["items"] if e["item"] in FAST_NET_TABLE and e["value"] > 3.0]
        self.assertEqual(over, ["/SPI3_MISO"])                               # "no other fast net ... above 3 mm"
        self.assertAlmostEqual(item(check, "/FLASH_CS")["value"], 3.72, delta=0.2)    # the same run seen from the other net

    def test_case_029_rev_a_spi2_miso_beside_uart6_tx(self):
        # REV_B_LOG.md:164: "the 14.76 mm parallel run with UART6_TX (In4 over In5) is gone"
        entry = item(checks_si.check_e3(self.context("A")), "/SPI2_MISO")
        self.assertAlmostEqual(entry["value"], 14.76, delta=0.2)
        self.assertEqual(entry["other_net"], "/UART6_TX")
        gone = item(checks_si.check_e3(self.context("B")), "/SPI2_MISO")
        self.assertLessEqual(gone["value"], 3.0)
        self.assertTrue(gone["pass"])


if __name__ == "__main__":
    unittest.main()
