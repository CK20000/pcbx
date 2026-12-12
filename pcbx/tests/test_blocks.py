"""
Blocks of a board (pcbx.place.blocks) - task B-501.

  * the format of blocks.json (swarm/INTERFACES.md 5.5);
  * H743: every capacitor of the owner's table fc_check.py CAPS (68) is in the block of its IC - on the UNPLACED
    benchmark input, from the netlist and the schematic alone; the placed board gives the same blocks;
  * every movable part is in exactly one block; fixed = locked parts + connectors, holes, switches, edge / test pads;
  * the order of work starts with the main controller, converters before sensors (the owner's block order);
  * every bus that joins two ends has a corridor on a layer the layer plan allows.

The classifier (pcbx.classify, BUILDER-A) gives the classes. PCBX_QUICK=1 (run_tests.py --quick) checks the H743
and one small board; without it all 18 place rows of the benchmark are checked.
"""
import json
import os
import re
import unittest
from pathlib import Path

import pcbx.place
from pcbx import classify, kfile
from pcbx.place import Model
from pcbx.place.blocks import BlockError, block_of, read_schematic, report, schematic_places
from pcbx.project import Project

ROOT = Path(__file__).resolve().parent.parent.parent
QUICK = os.environ.get("PCBX_QUICK") == "1"
FIXTURE = ROOT / "pcbx" / "tests" / "fixtures" / "c" / "place_small.kicad_pcb"
H743_PLACE = ROOT / "bench" / "boards" / "h743_fc" / "place" / "H743_FC.kicad_pro"
H743_HUMAN = ROOT / "boards" / "h743_fc" / "H743_FC.kicad_pro"
KINDS = {"converter", "mcu", "sensor", "bridge", "connector", "other"}


def manifest_rows(stage="place"):
    rows = json.loads((ROOT / "bench" / "manifest.json").read_text(encoding="utf-8"))["rows"]
    return [row for row in rows if row["stage"] == stage]


def caps_of_fc_check():
    """{capacitor: (part it belongs to, pin)} - the owner's table CAPS of sources/FC/H743_FC/fc_check.py:87."""
    text = (ROOT / "sources" / "FC" / "H743_FC" / "fc_check.py").read_text(encoding="utf-8")
    table = text[text.index("CAPS = {"):text.index("NET_TARGETS")]
    return {match.group(1): (match.group(2), match.group(3))
            for match in re.finditer(r"'(\w+)':\('(\w+)','(\w+)',", table)}


_cache = {}


def blocks_of(path):
    """(project, classes, blocks) of a project file - made once per test run."""
    key = str(path)
    if key not in _cache:
        project = Project.open(path)
        classes = classify.classify_nets(project)
        _cache[key] = (project, classes, pcbx.place.blocks(project, classes))
    return _cache[key]


class TestFixture(unittest.TestCase):
    """A hand-made classes dict on the small placement fixture: every rule once, without the classifier."""

    def classes(self, **changes):
        data = {"nets": {"GND": {"class": "gnd"}, "+3V3": {"class": "power_rail"}, "/SIG": {"class": "high_speed"},
                         "/A": {"class": "slow_digital"}, "/B": {"class": "slow_digital"}, "/C": {"class": "analog"}},
                "parts": {"U1": {"class": "mcu", "role": "main_controller"}, "C1": {"class": "capacitor", "role": "decoupling"},
                          "C2": {"class": "capacitor", "role": "decoupling"}, "C3": {"class": "capacitor"},
                          "R1": {"class": "resistor"}, "J1": {"class": "connector", "role": "connector"},
                          "H1": {"class": "mechanical"}, "NT1": {"class": "net_tie"}, "E1": {"class": "test_point"},
                          "JP1": {"class": "jumper"}, "X1": {"class": "capacitor"}},
                "ground_nets": ["GND"], "supply_nets": ["+3V3"], "main_controller": "U1",
                "buses": {"SIGBUS": ["/SIG"], "AB": ["/A", "/B"]}, "converters": [], "half_bridges": [],
                "crystals": [], "shunts": []}
        data.update(changes)
        return data

    def test_format_and_rules(self):
        project = Project.open(FIXTURE)
        data = pcbx.place.blocks(project, self.classes(), layer_plan={"layers": [
            {"name": "F.Cu", "role": "signal", "reference": "B.Cu", "fast_ok": True},
            {"name": "B.Cu", "role": "gnd_plane", "reference": None, "fast_ok": False}], "source": "test"})
        self.assertEqual(sorted(data), ["blocks", "board", "corridors", "fixed", "layer_plan", "movable", "notes",
                                        "order", "schema", "schematic"])
        self.assertEqual((data["schema"], data["board"], data["schematic"], data["movable"]), (1, "place_small", False, 7))
        self.assertEqual(data["fixed"], ["C3", "E1", "H1", "J1"])                 # locked, edge, hole, connector
        self.assertEqual(data["order"], ["U1_mcu"])
        block = data["blocks"][0]
        self.assertEqual(sorted(block), ["anchor", "external_nets", "fixed", "id", "internal_nets", "kind", "order",
                                         "parts", "serves", "sheet", "why"])
        self.assertEqual((block["id"], block["anchor"], block["kind"], block["order"], block["fixed"]),
                         ("U1_mcu", "U1", "mcu", 1, False))
        self.assertEqual(block["parts"], ["U1", "C1", "C2", "JP1", "NT1", "R1", "X1"])     # the anchor first
        # C1, C2: capacitors between the supply +3V3 and ground at the only IC with a pin on it; X1 (classed as a
        # capacitor here) lies between the signal /C and ground: a filter capacitor at U1's pin on /C
        self.assertEqual(block["serves"], {"C1": {"at": "U1", "net": "+3V3"}, "C2": {"at": "U1", "net": "+3V3"},
                                           "X1": {"at": "U1", "net": "/C"}})
        self.assertIn("capacitor on +3V3 at U1", block["why"]["C1"])
        self.assertIn("net /A, /SIG to U1's block", block["why"]["R1"])           # R1 follows its signal nets
        self.assertIn("capacitor on /C at U1", block["why"]["X1"])
        # internal: every pad of the net is on a part of the block; external: a fixed part is on it too
        # (+3V3 and GND: the locked C3 and the connector J1; /B: the edge pad E1; /SIG: J1)
        self.assertEqual(block["internal_nets"], ["/A", "/C"])
        self.assertEqual(block["external_nets"], ["+3V3", "/B", "/SIG", "GND"])
        # the connector J1 holds no movable part of its own: no block, but it is the end of the /SIG bus
        self.assertEqual([(c["bus"], c["from"], c["to"], c["layer"], c["nets"], c["fast"]) for c in data["corridors"]],
                         [("AB", "U1", "E1", "F.Cu", ["/B"], False), ("SIGBUS", "U1", "J1", "F.Cu", ["/SIG"], True)])
        # width: one track of the net's class (0.2) with a clearance (0.2) on both sides
        self.assertAlmostEqual(data["corridors"][1]["width_mm"], 0.6, places=6)
        self.assertEqual(block_of(data)["JP1"], "U1_mcu")
        text = report(data)
        self.assertIn("## 1. U1_mcu (mcu)", text)
        self.assertIn("| SIGBUS | U1 | J1 | F.Cu | 0.6 | /SIG |", text)

    def test_a_connector_with_parts_of_its_own_is_a_block_with_a_fixed_anchor(self):
        # the classifier calls U1 a connector: it is on the board, so it keeps its place - and anchors its parts
        classes = self.classes(main_controller=None)
        classes["parts"]["U1"] = {"class": "connector"}
        data = pcbx.place.blocks(Project.open(FIXTURE), classes, layer_plan={})
        ids = {block["id"]: block for block in data["blocks"]}
        self.assertEqual(list(ids), ["U1_conn"])
        self.assertEqual((ids["U1_conn"]["kind"], ids["U1_conn"]["fixed"]), ("connector", True))
        self.assertIn("U1", data["fixed"])
        self.assertEqual(set(block_of(data)), {"U1", "C1", "C2", "R1", "NT1", "JP1", "X1"})
        self.assertEqual(data["movable"], 6)
        self.assertIsNone(data["corridors"][0]["layer"])                           # no layer plan: no layer yet
        # J1 (a connector without parts of its own) is no block; without any anchor a block error would be raised
        self.assertNotIn("J1_conn", ids)

    def test_without_a_schematic(self):
        project = Project.open(FIXTURE)
        self.assertEqual(schematic_places(project), {})
        self.assertEqual(read_schematic(project), ({}, {}))

    def test_nothing_is_written(self):
        before = kfile.sha256_of(FIXTURE)
        pcbx.place.blocks(Project.open(FIXTURE), self.classes(), layer_plan={})
        self.assertEqual(kfile.sha256_of(FIXTURE), before)


class TestH743(unittest.TestCase):
    """The acceptance of B-501 on the owner's flight controller."""

    @classmethod
    def setUpClass(cls):
        cls.project, cls.classes, cls.data = blocks_of(H743_PLACE)
        cls.where = block_of(cls.data)

    def test_every_capacitor_of_fc_check_is_in_the_block_of_its_ic(self):
        table = caps_of_fc_check()
        self.assertEqual(len(table), 68)
        wrong = {cap: (self.where.get(cap), part, self.where.get(part)) for cap, (part, _pin) in table.items()
                 if cap not in self.where or self.where.get(cap) != self.where.get(part)}
        self.assertEqual(wrong, {})

    def test_schematic_is_read(self):
        places, names = read_schematic(self.project)
        on_board = {fp.ref for fp in self.project.board().footprints}
        self.assertEqual(len(on_board & set(places)), 212)           # 216 footprints, 4 of them are not in the schematic
        self.assertEqual(sorted(set(names.values())), ["/", "/IO/", "/MCU/", "/Memory_OSD/", "/Power/", "/Sensors/", "/USB_C/"])
        sheet, x, y = places["C106"][0]
        self.assertEqual((names[sheet], x, y), ("/MCU/", 266.7, 38.1))
        self.assertTrue(self.data["schematic"])

    def test_blocks_of_the_owner(self):
        blocks = {block["id"]: block for block in self.data["blocks"]}
        self.assertEqual(self.data["order"][0], "U101_mcu")
        self.assertEqual(blocks["U101_mcu"]["kind"], "mcu")
        self.assertEqual(blocks["U101_mcu"]["sheet"], "/MCU/")
        for part in ("Y101", "C113", "C114", "C101", "C105", "FB101"):          # crystal, load and supply capacitors
            self.assertIn(part, blocks["U101_mcu"]["parts"])
        self.assertEqual(blocks["U301_buck"]["kind"], "converter")
        for part in ("L301", "C302", "C303", "C304", "C305", "C306", "C307"):
            self.assertIn(part, blocks["U301_buck"]["parts"])
        # each IMU with its own regulator (a private rail), the two barometers with theirs
        self.assertEqual(blocks["U204_sensor"]["parts"], ["U204", "C201", "C202", "C207", "C208", "C209", "R201", "U201"])
        self.assertIn("regulator of the local rail /Sensors/3V3_IMU1 of U204", blocks["U204_sensor"]["why"]["U201"])
        self.assertTrue({"U203", "U206", "U207"} <= set(self.where) and
                        len({self.where[ref] for ref in ("U203", "U206", "U207")}) == 1)
        # the transistor that switches the 10 V rail anchors its own parts and its capacitor
        self.assertEqual(blocks["Q302_switch"]["anchor"], "Q302")
        self.assertIn("C319", blocks["Q302_switch"]["parts"])
        # the order of work of the owner's own run: MCU, bucks, power parts, ..., sensors
        order = self.data["order"]
        self.assertLess(order.index("U301_buck"), order.index("U305_ldo"))
        self.assertLess(order.index("U305_ldo"), order.index("U204_sensor"))
        self.assertLess(order.index("Q302_switch"), order.index("U204_sensor"))
        self.assertEqual([block["order"] for block in self.data["blocks"]], list(range(1, len(order) + 1)))

    def test_corridors(self):
        corridors = self.data["corridors"]
        by_bus = {}
        for corridor in corridors:
            by_bus.setdefault(corridor["bus"], []).append(corridor)
        # SPI1 goes from the MCU to IMU1, three nets side by side on the inner signal layer under the ground plane
        spi1 = by_bus["SPI1"]
        self.assertEqual([(c["from"], c["to"], c["layer"], len(c["nets"]), c["fast"]) for c in spi1],
                         [("U101", "U204", "In2.Cu", 3, True)])
        self.assertAlmostEqual(spi1[0]["width_mm"], 3 * 0.15 + 4 * 0.1, places=6)       # tracks 0.15, clearance 0.10
        self.assertEqual({(c["from"], c["to"]) for c in by_bus["USB"]}, {("U101", "J401")})
        self.assertEqual(len(by_bus["MOTOR"]), 9)                    # to the connector J601 and eight edge pads
        self.assertNotIn("CAN", by_bus)                              # CANH / CANL stay inside the transceiver's block
        self.assertEqual(self.data["layer_plan"], "knowledge/boards/H743_FC.yaml")

    @unittest.skipIf(QUICK, "classifies the placed H743 as well (quick mode)")
    def test_the_placed_board_gives_the_same_blocks(self):
        _project, _classes, human = blocks_of(H743_HUMAN)
        self.assertEqual({block["id"]: block["parts"] for block in human["blocks"]},
                         {block["id"]: block["parts"] for block in self.data["blocks"]})
        self.assertEqual(human["order"], self.data["order"])
        self.assertEqual(human["corridors"], self.data["corridors"])


class TestRows(unittest.TestCase):
    """Invariants on the place rows of the benchmark."""

    def rows(self):
        rows = manifest_rows()
        return [row for row in rows if row["board"] in ("public_devobordo", "h743_fc")] if QUICK else rows

    def test_every_movable_part_is_in_one_block(self):
        checked = 0
        for row in self.rows():
            project, classes, data = blocks_of(ROOT / row["input"])
            model = Model.open(project, classes=classes)
            listed = [ref for block in data["blocks"] for ref in block["parts"]]
            self.assertEqual(len(listed), len(set(listed)), f"{row['id']}: a part is in two blocks")
            self.assertTrue(set(model.movable) <= set(listed), f"{row['id']}: {sorted(set(model.movable) - set(listed))[:5]}")
            # what is in a block and not movable is the fixed anchor of a block (a connector with parts of its own)
            for block in data["blocks"]:
                extra = [ref for ref in block["parts"] if ref not in model.movable]
                self.assertEqual(extra, [block["anchor"]] if block["fixed"] else [], row["id"])
                self.assertIn(block["kind"], KINDS)
                self.assertEqual(block["parts"][0], block["anchor"])
                self.assertTrue(block["id"].startswith(block["anchor"] + "_"))
            self.assertEqual(data["fixed"], sorted(ref for ref in model.fixed if "#" not in ref), row["id"])
            self.assertEqual(set(data["fixed"]), set(row["fixed"]), row["id"])       # the benchmark's own list
            self.assertEqual(data["order"], [block["id"] for block in data["blocks"]])
            self.assertEqual(data["movable"], len(model.movable))
            main = classes.get("main_controller")
            if main:
                self.assertEqual(data["blocks"][0]["anchor"], main, row["id"])       # MCU breakout first
            checked += 1
        self.assertGreaterEqual(checked, 2)

    def test_a_corridor_for_every_bus_between_two_ends(self):
        for row in self.rows():
            project, classes, data = blocks_of(ROOT / row["input"])
            where = block_of(data)
            fixed = set(data["fixed"])
            board = project.board()
            pads = board.net_pads()
            with_corridor = {corridor["bus"] for corridor in data["corridors"]}
            layers = set(board.copper_layers)
            for bus, nets in (classes.get("buses") or {}).items():
                ends = {where.get(pad.fp.ref) or (pad.fp.ref if pad.fp.ref in fixed else None)
                        for net in nets for pad in pads.get(net, [])}
                ends.discard(None)
                if len(ends) >= 2:
                    self.assertIn(bus, with_corridor, f"{row['id']}: bus {bus} joins {sorted(ends)[:4]}")
                else:
                    self.assertNotIn(bus, with_corridor, row["id"])
            for corridor in data["corridors"]:
                self.assertGreater(corridor["width_mm"], 0.0)
                self.assertTrue(corridor["layer"] is None or corridor["layer"] in layers, row["id"])
                self.assertNotEqual(corridor["from"], corridor["to"])

    @unittest.skipIf(QUICK, "placed and unplaced input of every row (quick mode)")
    def test_blocks_do_not_depend_on_the_placement(self):
        """The human board and the unplaced benchmark input give the same blocks, when the same parts are fixed.
        (Left to itself the model fixes more on the human board: a connector that lies on the board keeps its
        place, the same connector piled up beside the board has to be placed.)"""
        compared = 0
        for row in manifest_rows():
            if row["board"] in ("video_4layer", "automation"):       # the two largest: covered by the H743
                continue
            _project, classes, unplaced = blocks_of(ROOT / row["input"])
            # the same classes for both boards: this test is about the blocks (on foc_g431 the classifier pairs
            # the parallel FETs of a phase differently on the placed and on the unplaced board)
            project = Project.open(ROOT / row["reference"])
            model = Model.open(project, classes=classes)
            for ref, part in model.parts.items():
                part.fixed = part.duplicate or ref in row["fixed"]
            placed = pcbx.place.blocks(project, classes, model=model)
            self.assertEqual({block["id"]: block["parts"] for block in placed["blocks"]},
                             {block["id"]: block["parts"] for block in unplaced["blocks"]}, row["id"])
            self.assertEqual(placed["order"], unplaced["order"], row["id"])
            compared += 1
        self.assertEqual(compared, 16)


if __name__ == "__main__":
    unittest.main()
