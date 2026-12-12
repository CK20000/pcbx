"""
AN EXIT BY REGION (task A-114; pcbx.area.pins.regions_across / leaves_by, pcbx.area.prove): a net the edge has no
track for - the conductor of a 25 A net is wider than the area's side - leaves by its own region where one crosses
the edge. Without KiCad.

  * on the placement fixture (place_blocks, the controller's area): a zone of the net across the edge makes the net
    no `unserved` row - it stands in `by_region`, named with the region, its width at the edge, the current that
    width carries by the rules engine (IPC-2152 with the inputs rules.json holds), what crosses, and whether that is
    enough; every other net has its exit exactly as before; regions on two layers are told layer by layer and carry
    side by side; a stretch that runs through the closing point of the edge's ring is ONE stretch; a region on a layer
    the area does not name is none; a net without a current is named without one; a net with no region across the
    edge is `unserved` as ever, with the same sentence;
  * measured on the copper (a board written WITH its fills): the width at the edge is that of KiCad's fill, not of
    the drawn outline; a region that is drawn across the edge and whose fill does not cross it is NO exit - the net
    is `unserved` again and the sentence says so; a board nobody filled keeps the outline as its measure; a region
    that carries less than what crosses is a NOTE of the proof, not a refusal, where the input brought it - and a
    FAILING row `region_too_narrow` where the run shaped the region itself (D-060);
  * the proof: a net that leaves by its region is no failing row and no pin - `exits_by_region` names it, and an
    area with nothing else open is proven.
"""
import json
import tempfile
import unittest
from pathlib import Path

from shapely.geometry import LineString

from pcbx.area import Area
from pcbx.area import pins
from pcbx.area import prove as prove_module
from pcbx.board import Board
from pcbx.project import Project
from pcbx.rules import ipc2152
from pcbx.tests.test_area_pins import FIXTURE, U1_BOX, fixture_classes, rules_for, with_a_current

ROOT = Path(__file__).resolve().parent.parent.parent
TMP = ROOT / "tmp"
ZONE = "00000000-0000-4000-8000-00000000a114"      # the region of the written board
# what a width of outer copper carries by the rules engine with the inputs of test_area_pins.INPUTS (10 K, 35 um)


def carried(width_mm: float) -> float:
    return round(ipc2152.current_for_width_a(width_mm, 10.0, 35.0, 1.6, None, None, "revised"), 3)


class TestARegionAcrossTheEdge(unittest.TestCase):
    """place_blocks: U1 stands in its area (118, 110) - (132, 126); /DP carries 24.7 A - 83.73 mm of copper where the
    longest side of the area has 16 mm."""

    def setUp(self):
        self.board = Project.open(FIXTURE).board()
        self.area = Area("u1", U1_BOX, ["F.Cu", "B.Cu"])
        self.rules = with_a_current(rules_for(self.board), "/DP", 24.7, 83.73)

    def exits(self, area=None, rules=None):
        return pins.exits_of(self.board, area or self.area, rules or self.rules, fixture_classes(), None)

    def test_a_region_of_the_net_across_the_edge_is_its_exit(self):
        plain = self.exits()                                              # no region: the row of A-103, as ever
        self.assertEqual(([entry["net"] for entry in plain["unserved"]], plain["by_region"]), (["/DP"], []))
        self.assertIn("leaves by a region, not by an exit", plain["unserved"][0]["why"])
        # a region of /DP, 6 mm wide, from the controller out over the left side of the area (x = 118)
        self.board.add_zone("/DP", ["F.Cu"], [(110, 115), (122, 115), (122, 121), (110, 121)], name="dp")
        found = self.exits()
        self.assertEqual(found["unserved"], [])
        self.assertEqual([entry["net"] for entry in found["by_region"]], ["/DP"])
        row = found["by_region"][0]
        self.assertEqual((row["current_a"], row["need_mm"], row["width_mm"], row["measured_on"]), (24.7, 83.93, 83.73, "outline"))
        self.assertEqual(row["why"], plain["unserved"][0]["why"])          # why the edge has no track for it stays said
        self.assertTrue(str(row["from"]).startswith("U1."))
        self.assertEqual(len(row["regions"]), 1)
        region = row["regions"][0]
        self.assertEqual((region["region"], region["layer"], region["width_mm"], region["edge_mm"], region["stretches"],
                          region["at"]), ("dp", "F.Cu", 6.0, 6.0, 1, [118.0, 118.0]))
        self.assertTrue(region["uuid"])
        # the current 6 mm of that copper carry by the rules engine - less than what crosses, and the record says so
        self.assertEqual(region["carries_a"], carried(6.0))
        self.assertEqual((row["carries_a"], row["enough"]), (carried(6.0), False))
        self.assertLess(row["carries_a"], 24.7)
        # it is no pin, and every other net has its exit exactly where it has it without the region
        self.assertNotIn("/DP", [pin["net"] for pin in found["pins"]])
        self.assertEqual(json.dumps(found["pins"]), json.dumps(plain["pins"]))
        self.assertEqual(found["budget"], plain["budget"])
        self.assertEqual(json.dumps(self.exits()), json.dumps(found))      # the same call, the same answer

    def test_regions_on_two_layers_are_told_layer_by_layer_and_carry_side_by_side(self):
        self.board.add_zone("/DP", ["B.Cu"], [(124, 120), (128, 120), (128, 130), (124, 130)], name="below")   # 4 mm, lower side
        self.board.add_zone("/DP", ["F.Cu"], [(110, 115), (122, 115), (122, 121), (110, 121)], name="dp")      # 6 mm, left side
        row = self.exits()["by_region"][0]
        self.assertEqual([(region["region"], region["layer"], region["width_mm"]) for region in row["regions"]],
                         [("dp", "F.Cu", 6.0), ("below", "B.Cu", 4.0)])       # in the board's order of layers
        self.assertEqual(row["regions"][1]["at"], [126.0, 126.0])
        self.assertEqual(row["carries_a"], round(carried(6.0) + carried(4.0), 3))
        self.assertFalse(row["enough"])
        # copper all round on both layers: 60 mm of edge each - together more than what crosses
        self.board.add_zone("/DP", ["F.Cu", "B.Cu"], [(112, 104), (138, 104), (138, 132), (112, 132)], name="all round")
        wide = self.exits()["by_region"][0]
        around = [region for region in wide["regions"] if region["region"] == "all round"]
        self.assertEqual([(region["layer"], region["width_mm"], region["stretches"]) for region in around],
                         [("F.Cu", 60.0, 1), ("B.Cu", 60.0, 1)])
        self.assertEqual(wide["regions"][0]["region"], "all round")          # on a layer the widest first
        self.assertGreater(wide["carries_a"], 24.7)
        self.assertTrue(wide["enough"])

    def test_a_stretch_through_the_closing_point_of_the_ring_is_one_stretch(self):
        # round the area's first corner (118, 110): 3 mm of the upper side and 2 mm of the left side
        self.board.add_zone("/DP", ["F.Cu"], [(116, 108), (121, 108), (121, 112), (116, 112)], name="corner")
        region = self.exits()["by_region"][0]["regions"][0]
        self.assertEqual((region["width_mm"], region["edge_mm"], region["stretches"]), (5.0, 5.0, 1))
        self.assertEqual(region["at"], [118.5, 110.0])                       # the middle of the five millimetres
        self.assertEqual(region["carries_a"], carried(5.0))
        ring = LineString(list(self.area.shape().exterior.coords))
        self.assertEqual(pins._edge_stretches(self.board.copper_zones[-1].outline, ring, ring.length), [(58.0, 5.0)])

    def test_two_stretches_of_one_region_are_two_conductors(self):
        # a region that leaves over the left side and over the right side: 6 mm each
        self.board.add_zone("/DP", ["F.Cu"], [(110, 115), (140, 115), (140, 121), (110, 121)], name="through")
        region = self.exits()["by_region"][0]["regions"][0]
        self.assertEqual((region["width_mm"], region["edge_mm"], region["stretches"]), (6.0, 12.0, 2))
        self.assertEqual(region["carries_a"], round(2 * ipc2152.current_for_width_a(6.0, 10.0, 35.0, 1.6, None, None, "revised"), 3))

    def test_a_region_on_a_layer_the_area_does_not_name_is_none(self):
        self.board.add_zone("/DP", ["B.Cu"], [(110, 115), (122, 115), (122, 121), (110, 121)], name="below")
        front = Area("u1", U1_BOX, ["F.Cu"])
        found = self.exits(area=front)
        self.assertEqual(([entry["net"] for entry in found["unserved"]], found["by_region"]), (["/DP"], []))
        self.assertEqual(pins.regions_across(self.board, front, "/DP", self.rules), [])
        self.assertEqual(len(pins.regions_across(self.board, self.area, "/DP", self.rules)), 1)
        # a zone of another net across the edge is nothing to this net
        self.assertEqual(pins.regions_across(self.board, self.area, "/DM", self.rules), [])
        # ... and a zone nobody filled crosses nowhere with its copper
        self.assertEqual(pins.regions_across(self.board, self.area, "/DP", self.rules, filled=True), [])

    def test_a_net_without_a_current_is_named_without_one(self):
        self.board.add_zone("/DP", ["F.Cu"], [(110, 115), (122, 115), (122, 121), (110, 121)], name="dp")
        found = self.exits(rules=rules_for(self.board, wide={"/DP": 83.73}))     # as wide, and rules.json gives no current
        row = found["by_region"][0]
        self.assertEqual((row["net"], row["current_a"], row["carries_a"], row["enough"]), ("/DP", None, None, None))
        self.assertEqual((row["regions"][0]["width_mm"], row["regions"][0]["carries_a"]), (6.0, None))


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
	)
	(setup (pad_to_mask_clearance 0))
	(net 0 "")
	(net 1 "G")
"""


def points(box) -> str:
    x0, y0, x1, y1 = box
    return f"(xy {x0} {y0}) (xy {x1} {y0}) (xy {x1} {y1}) (xy {x0} {y1})"


def board_with_a_region(folder: Path, fills) -> Board:
    """A 20 x 20 mm two-layer board (corner 10, 10) with ONE zone of net G on F.Cu, drawn as the strip (11, 14) -
    (25, 18) and written with `fills` (boxes) as KiCad's fill of it; no fill at all for ()."""
    text = HEAD + f"""	(zone (net 1) (net_name "G") (layers "F.Cu") (uuid "{ZONE}") (name "g")
		(hatch edge 0.5) (connect_pads (clearance 0.2)) (min_thickness 0.2) (filled_areas_thickness no)
		(fill yes (thermal_gap 0.3) (thermal_bridge_width 0.3))
		(polygon (pts {points((11, 14, 25, 18))}))
"""
    for box in fills:
        text += f'		(filled_polygon (layer "F.Cu") (pts {points(box)}))\n'
    text += """	)
	(gr_rect (start 10 10) (end 30 30) (stroke (width 0.1) (type solid)) (fill no) (layer "Edge.Cuts") (uuid "00000000-0000-4000-8000-000000000998"))
)
"""
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "region.kicad_pcb"
    path.write_text(text, encoding="utf-8")
    return Board.load(path)


RIGHT = Area("t", [(18, 11), (29, 11), (29, 29), (18, 29)], ["F.Cu", "B.Cu"])      # its left side cuts the strip at x = 18
RULES = {"nets": {"G": {"amps": 24.7, "width_mm": {"F.Cu": 83.73, "B.Cu": 83.73}, "clearance_mm": 0.2,
                        "width_inputs": {layer: {"current_a": 24.7, "dt_k": 10.0, "t_cu_um": 35.0, "board_mm": 1.6,
                                                 "plane_dist_mm": None, "plane_area_in2": None, "mode": "revised"}
                                         for layer in ("F.Cu", "B.Cu")}}}}
WHY = "a track of 83.730 mm is wider than the longest side of the area's edge (18.000 mm): a conductor like that leaves by a region, not by an exit"


def found_on_the_outline(board, current_a: float = 24.7) -> dict:
    """What pcbx.area.pins says of such a net before the board is routed: it leaves by its region, as drawn."""
    regions = pins.regions_across(board, RIGHT, "G", RULES)
    entry = {"net": "G", "from": "U1.1", "to": None, "current_a": current_a, "need_mm": 83.93, "width_mm": 83.73, "why": WHY}
    return {"pins": [], "unserved": [], "by_region": [pins.leaves_by(entry, regions, "outline")], "budget": {}, "edge_mm": 58.0,
            "nets": {"G": {"kind": "outgoing", "inside": ["U1.1"], "outside": ["J1.1"], "away": 0}}}


def proof_of(found) -> "prove_module.Proof":
    """A Proof made of what the pins said and of a router that left nothing open - no board, no router."""
    rounds = [{"number": 1, "seconds": 0.0, "nudges": [], "open": 0, "exits_missed": 0,
               "result": {"open": [], "exits": [], "totals": {}}}]
    return prove_module.Proof(RIGHT, None, None, found, rounds, 1, 0.0, [], [])


class TestMeasuredOnTheCopper(unittest.TestCase):
    def setUp(self):
        TMP.mkdir(parents=True, exist_ok=True)
        self.folder = tempfile.TemporaryDirectory(dir=TMP)
        self.home = Path(self.folder.name)
        self.notes, self.lines = [], []

    def tearDown(self):
        self.folder.cleanup()

    def on_the_fill(self, fills):
        board = board_with_a_region(self.home, fills)
        found = found_on_the_outline(board)
        self.assertEqual([(region["width_mm"], region["at"]) for region in found["by_region"][0]["regions"]], [(4.0, [18.0, 16.0])])
        prove_module._regions_on_the_fill(board, RIGHT, found, RULES, self.notes, self.lines.append, "area t")
        return found

    def test_the_width_at_the_edge_is_that_of_kicads_fill(self):
        found = self.on_the_fill([(11, 15, 25, 17)])                      # 2 mm of the drawn 4 are copper where it crosses
        self.assertEqual(found["unserved"], [])
        row = found["by_region"][0]
        self.assertEqual((row["net"], row["measured_on"], row["current_a"], row["why"]), ("G", "fill", 24.7, WHY))
        region = row["regions"][0]
        self.assertEqual((region["region"], region["layer"], region["width_mm"], region["at"]), ("g", "F.Cu", 2.0, [18.0, 16.0]))
        self.assertEqual((region["carries_a"], row["carries_a"], row["enough"]), (carried(2.0), carried(2.0), False))
        # less than what crosses, and the region is copper the input brought (D-060): a NOTE of the proof with both
        # numbers, once - not a refusal
        self.assertEqual((row["shaped_by_the_run"], row["fails"]), (False, False))
        self.assertEqual(len(self.notes), 1)
        self.assertIn(f"carries {carried(2.0):g} A where 24.7 A cross", self.notes[0])
        self.assertIn("copper the input brought", self.notes[0])
        self.assertEqual(proof_of(found).state, "proven")
        prove_module._regions_on_the_fill(board_with_a_region(self.home / "again", [(11, 15, 25, 17)]), RIGHT, found, RULES,
                                          self.notes, self.lines.append, "area t")
        self.assertEqual(len(self.notes), 1)
        self.assertTrue(any("leaves by its region" in line and "measured on the fill" in line for line in self.lines), self.lines)

    def test_a_region_whose_fill_does_not_cross_the_edge_is_no_exit(self):
        found = self.on_the_fill([(11, 14, 17, 18)])                      # the copper ends 1 mm before the edge
        self.assertEqual(found["by_region"], [])
        self.assertEqual([(row["net"], row["need_mm"], row["room_mm"]) for row in found["unserved"]], [("G", 83.93, 0.0)])
        why = found["unserved"][0]["why"]
        self.assertTrue(why.startswith(WHY))
        self.assertIn("its region (g) is drawn across the area's edge, but the copper KiCad fills it with does not cross", why)
        self.assertEqual(self.notes, [])

    def test_a_board_nobody_filled_keeps_the_drawn_outline_as_its_measure(self):
        found = self.on_the_fill([])
        row = found["by_region"][0]
        self.assertEqual((row["measured_on"], row["regions"][0]["width_mm"], found["unserved"]), ("outline", 4.0, []))
        self.assertEqual(row["carries_a"], carried(4.0))

    def test_a_region_the_run_shaped_itself_carries_its_current_or_the_exit_fails(self):
        """D-060: 'each region carries its current' holds for the regions THE RUN made (their uuids are handed in as
        the gate tells them); the designer's own are named."""
        board = board_with_a_region(self.home, [(11, 15, 25, 17)])
        found = found_on_the_outline(board)
        prove_module._regions_on_the_fill(board, RIGHT, found, RULES, self.notes, self.lines.append, "area t", own_zones=[ZONE])
        row = found["by_region"][0]
        self.assertEqual((row["enough"], row["shaped_by_the_run"], row["fails"]), (False, True, True))
        self.assertEqual(self.notes, [])                                  # a failing row says it, no note beside it
        self.assertTrue(any("the exit FAILS" in line for line in self.lines), self.lines)
        proof = proof_of(found)
        self.assertEqual(proof.state, "not_proven")
        self.assertEqual([(entry["net"], entry["reason"], entry["ends"]) for entry in proof.failing], [("G", "region_too_narrow", [])])
        self.assertIn(f"carries {carried(2.0):g} A where 24.7 A cross", proof.failing[0]["said"])
        self.assertEqual(proof.failing[0]["cut"], {"between": ["area"], "room_mm": 2.0, "needed_mm": 83.73, "layer": "F.Cu",
                                                   "at": [18.0, 16.0]})
        self.assertEqual(proof.as_dict()["exits_by_region"], [row])       # it is still named where the exits by region are
        # another zone's uuid is not this region's: the designer's copper, named
        other = found_on_the_outline(board)
        prove_module._regions_on_the_fill(board, RIGHT, other, RULES, [], self.lines.append, "area t", own_zones=["some-other-zone"])
        self.assertEqual((other["by_region"][0]["shaped_by_the_run"], other["by_region"][0]["fails"]), (False, False))
        # ... and a region of the run's own that carries what crosses is an exit like any other
        light = found_on_the_outline(board, current_a=1.0)
        prove_module._regions_on_the_fill(board, RIGHT, light, RULES, self.notes, self.lines.append, "area t", own_zones=[ZONE])
        self.assertEqual((light["by_region"][0]["enough"], light["by_region"][0]["shaped_by_the_run"],
                          light["by_region"][0]["fails"]), (True, True, False))
        self.assertEqual((proof_of(light).state, self.notes), ("proven", []))


class TestTheProofNamesIt(unittest.TestCase):
    def proof_of(self, found):
        return proof_of(found)

    def test_a_net_that_leaves_by_its_region_is_no_failing_row_and_no_pin(self):
        TMP.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=TMP) as folder:
            found = found_on_the_outline(board_with_a_region(Path(folder), []))
        proof = self.proof_of(found)
        self.assertEqual((proof.state, proof.failing, proof.pins), ("proven", [], []))
        self.assertEqual([entry["net"] for entry in proof.by_region], ["G"])
        data = proof.as_dict()
        self.assertEqual((data["state"], data["failing"], data["pins"], data["exits"]), ("proven", [], [], []))
        self.assertEqual(data["exits_by_region"], found["by_region"])
        json.dumps(data)                                                  # JSON-ready, as every result

    def test_without_a_region_it_is_the_failing_row_it_was(self):
        found = {"pins": [], "unserved": [{"net": "G", "layer": "F.Cu", "need_mm": 83.93, "room_mm": 0.0, "why": WHY}],
                 "by_region": [], "budget": {}, "edge_mm": 58.0,
                 "nets": {"G": {"kind": "outgoing", "inside": ["U1.1"], "outside": ["J1.1"], "away": 0}}}
        proof = self.proof_of(found)
        self.assertEqual(proof.state, "not_proven")
        self.assertEqual([(row["net"], row["reason"], row["said"]) for row in proof.failing], [("G", "no_exit", WHY)])
        self.assertEqual(proof.as_dict()["exits_by_region"], [])
        # a `found` of before A-114 (no such key) is read as none
        del found["by_region"]
        self.assertEqual(self.proof_of(found).by_region, [])


if __name__ == "__main__":
    unittest.main()
