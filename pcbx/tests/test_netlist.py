"""
B-101 - the netlist: KiCad's own export of the schematic, the twin's part classes, parity with the board.

  * every board of boards/registry.json: the nets and pins of the netlist equal the pad nets of the board, or the
    pad is listed as a difference; 0 differences on h743_fc, esc_rev1 and automation; the counts of the other
    boards as measured on 2026-12-01 (and as KiCad's own parity check names them);
  * a project without a schematic, with a schematic that is not wired, or with one KiCad cannot read falls back
    to the pad nets of the board and says so;
  * the part classes are the twin's, class for class and role for role (pcbx.twin.load_components);
  * netlist.json has the form of INTERFACES section 3; nothing of the input is written.

Needs KiCad. PCBX_QUICK=1 checks six boards instead of all.
"""
import hashlib
import json
import os
import shutil
import unittest
import uuid
from pathlib import Path

from pcbx import kicad, netlist, twin
from pcbx.project import Project

ROOT = Path(__file__).resolve().parents[2]
QUICK = os.environ.get("PCBX_QUICK") == "1"
TMP = ROOT / "tmp" / "builder"
QUICK_BOARDS = ("h743_fc", "esc_rev1", "automation", "synth_led_2layer", "synth_unknown_parts", "public_motormonster")
# (only in schematic, only on board, pads with another net) - every board not named here: (0, 0, 0)
PARITY = {"synth_g4_6layer": (0, 0, 44), "synth_led_2layer": (0, 0, 13), "synth_led_6layer": (0, 0, 13),
          "pw_foc_drive": (0, 4, 0), "public_motormonster": (1, 0, 0)}
BOARD_SOURCE = ("synth_g4_6layer", "synth_led_2layer", "synth_led_6layer", "synth_unknown_parts")

EXPORT = """(export (version "E")
  (design (source "x.kicad_sch") (tool "Eeschema 9.0.6"))
  (components
    (comp (ref "R1") (value "10k") (footprint "Resistor_SMD:R_0402_1005Metric")
      (fields (field (name "MPN") "RC0402") (field (name "Current") "0.1"))
      (libsource (lib "Device") (part "R") (description "Resistor"))
      (property (name "Sheetname") (value "Power"))
      (property (name "Sheetfile") (value "power.kicad_sch"))
      (property (name "ki_keywords") (value "R res"))
      (sheetpath (names "/Power/") (tstamps "/1/"))
      (tstamps "2"))
    (comp (ref "U1") (value "LM358") (footprint "")
      (libsource (lib "Amplifier_Operational") (part "LM358") (description "Dual op amp"))
      (property (name "dnp"))
      (sheetpath (names "/") (tstamps "/"))
      (tstamps "3")))
  (nets
    (net (code "1") (name "/Power/VIN") (class "Default")
      (node (ref "R1") (pin "1") (pintype "passive"))
      (node (ref "U1") (pin "8") (pinfunction "V+") (pintype "power_in")))
    (net (code "2") (name "unconnected-(U1-Pad1)") (class "Default")
      (node (ref "U1") (pin "1") (pinfunction "~") (pintype "output")))
    (net (code "3") (name "GND") (class "Default")
      (node (ref "R1") (pin "2") (pintype "passive")))))
"""


def registry():
    return json.loads((ROOT / "boards" / "registry.json").read_text(encoding="utf-8"))


def sha(path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


class Units(unittest.TestCase):
    def setUp(self):
        self.tmp = TMP / f"test_netlist_{uuid.uuid4().hex[:8]}"
        self.tmp.mkdir(parents=True)
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def test_parse_export_of_kicad(self):
        path = self.tmp / "x.net"
        path.write_text(EXPORT, encoding="utf-8")
        parts, nets = netlist.parse_export(path)
        self.assertEqual(sorted(parts), ["R1", "U1"])
        r1 = parts["R1"]
        self.assertEqual((r1["value"], r1["footprint"], r1["lib_id"]), ("10k", "Resistor_SMD:R_0402_1005Metric", "Device:R"))
        self.assertEqual(r1["fields"], {"MPN": "RC0402", "Current": "0.1"})
        self.assertEqual((r1["sheet"], r1["sheet_file"], r1["dnp"]), ("/Power/", "power.kicad_sch", False))
        self.assertEqual(r1["pins"], {"1": {"name": "", "type": "passive", "net": "/Power/VIN"},
                                      "2": {"name": "", "type": "passive", "net": "GND"}})
        u1 = parts["U1"]
        self.assertTrue(u1["dnp"])
        self.assertEqual(u1["pins"]["8"], {"name": "V+", "type": "power_in", "net": "/Power/VIN"})
        self.assertEqual(nets["/Power/VIN"], [("R1", "1"), ("U1", "8")])
        self.assertEqual(nets["unconnected-(U1-Pad1)"], [("U1", "1")])
        (self.tmp / "y.net").write_text("(kicad_pcb (version 1))", encoding="utf-8")
        with self.assertRaises(ValueError):
            netlist.parse_export(self.tmp / "y.net")

    def test_parity_counts_what_is_electrically_different(self):
        def part(pins, **more):
            return {"pins": {n: {"name": "", "type": "", "net": net} for n, net in pins.items()}, **more}
        schematic = {"R1": part({"1": "A", "2": "GND"}), "R2": part({"1": "A", "2": "B"}),
                     "U1": part({"1": "unconnected-(U1-Pad1)", "2": "A", "3": "B"}), "R9": part({"1": "A", "2": "B"})}
        board = {"R1": part({"1": "A", "2": "GND"}),
                 "R2": part({"1": "A", "2": "C"}),                              # another net
                 "U1": part({"1": "", "2": "A", "9": "GND", "10": ""}),         # pin 3 has no pad, pad 9 has no pin
                 "H1": part({"1": "GND"}, board_only=True),                     # not in the schematic on purpose
                 "REF**": part({}, footprints=3),                               # three footprints share the name
                 "J7": part({"1": "A"})}
        found = netlist.parity_of(schematic, board)
        self.assertEqual(found["only_in_schematic"], ["R9"])
        self.assertEqual(found["only_on_board"], ["J7", "REF**", "REF**", "REF**"])
        self.assertEqual(found["net_differences"], [{"pad": "R2.2", "schematic": "B", "board": "C"},
                                                    {"pad": "U1.9", "schematic": None, "board": "GND"},
                                                    {"pad": "U1.3", "schematic": "B", "board": None}])

    def test_json_form(self):
        project = Project.open(ROOT / "boards" / "ecc83_tube_amp" / "ecc83-pp.kicad_pcb")
        found = netlist.load(project)
        path = found.to_json(self.tmp / "netlist.json")
        text = path.read_text(encoding="utf-8")
        data = json.loads(text)
        self.assertEqual(data["schema"], 1)
        self.assertEqual((data["board"], data["source"], data["schematic"]), ("ecc83-pp", "schematic", "ecc83-pp.kicad_sch"))
        self.assertEqual(data["pcb_sha256"], sha(project.pcb_path))
        self.assertEqual(data["counts"], {"parts": 15, "nets": 13, "board_nets": 13, "parity_differences": 0})
        self.assertEqual(set(data["parity"]), {"only_in_schematic", "only_on_board", "net_differences"})
        self.assertTrue(text.startswith('{\n "schema": 1,'))                       # 1-blank indentation
        part = data["parts"]["R1"]
        for key in ("value", "footprint", "lib_id", "class", "fields", "sheet", "dnp", "pins"):
            self.assertIn(key, part)
        self.assertEqual(part["class"], "resistor")
        for pin in part["pins"].values():
            self.assertEqual(set(pin), {"name", "type", "net"})
        for nodes in data["nets"].values():
            for node in nodes:
                self.assertEqual(len(node), 2)
        self.assertNotIn("pads", part)

    def test_a_schematic_kicad_cannot_read_falls_back_to_the_board(self):
        folder = self.tmp / "broken"
        shutil.copytree(ROOT / "boards" / "ecc83_tube_amp", folder)
        (folder / "ecc83-pp.kicad_sch").write_text("(kicad_sch (version 20231120) (this is not a schematic", encoding="utf-8")
        found = netlist.load(Project.open(folder / "ecc83-pp.kicad_pcb"))
        self.assertEqual(found.source, "board")
        self.assertEqual(len(found.nets), 13)
        self.assertEqual(found.nets, found.board_nets)
        self.assertTrue(any("nets are read from the board" in warning for warning in found.warnings))
        self.assertEqual(found.parts["R1"]["class"], "resistor")                     # the classes survive


class Boards(unittest.TestCase):
    def test_netlist_equals_the_pad_nets_of_every_board(self):
        checked = 0
        for entry in registry():
            if QUICK and entry["name"] not in QUICK_BOARDS:
                continue
            with self.subTest(board=entry["name"]):
                before = sha(ROOT / entry["pcb"])
                project = Project.open(ROOT / entry["pcb"])
                found = netlist.load(project)
                board = project.board()
                listed = {difference["pad"] for difference in found.parity["net_differences"]}
                expected = PARITY.get(entry["name"], (0, 0, 0))
                self.assertEqual((len(found.parity["only_in_schematic"]), len(found.parity["only_on_board"]),
                                  len(found.parity["net_differences"])), expected)
                self.assertEqual(found.source, "board" if entry["name"] in BOARD_SOURCE else "schematic")
                # every pad of the board: the netlist has its net, or the pad is a listed difference
                wrong = []
                for fp in board.footprints:
                    for pad in fp.pads:
                        if not pad.net or pad.name in listed:
                            continue
                        if found.pin(fp.ref, pad.number)["net"] != pad.net:
                            wrong.append(pad.name)
                self.assertEqual(wrong, [])
                # the board's nets are exactly the nets of the board file
                self.assertEqual(set(found.board_nets), set(board.nets()) - {""})
                for net, pads in board.net_pads().items():
                    if net:
                        self.assertEqual(set(found.board_nets[net]), {(pad.fp.ref, pad.number) for pad in pads})
                if expected == (0, 0, 0):
                    connected = {net for net in found.nets if not net.startswith("unconnected-(")}
                    on_board = {net for net in found.board_nets if not net.startswith("unconnected-(")}
                    self.assertEqual(connected, on_board)
                # every part has a class of the twin, a value and its pins
                for ref, part in found.parts.items():
                    self.assertTrue(part["class"], ref)
                    self.assertIsInstance(part["pins"], dict)
                self.assertEqual(sha(ROOT / entry["pcb"]), before)
                checked += 1
        self.assertEqual(checked, len(QUICK_BOARDS) if QUICK else len(registry()))

    def test_no_schematic_and_unwired_schematic_use_the_board(self):
        bare = netlist.load(Project.open(ROOT / "boards" / "synth_unknown_parts" / "synth_unknown_parts.kicad_pcb"))
        self.assertEqual((bare.source, bare.schematic, bare.parity_count), ("board", None, 0))
        self.assertEqual(len(bare.nets), 5)
        self.assertIn("no schematic", bare.warnings[0])
        stub = netlist.load(Project.open(ROOT / "boards" / "synth_led_2layer" / "synth_led_2layer.kicad_pcb"))
        self.assertEqual(stub.source, "board")
        self.assertEqual(sorted(stub.nets), sorted(stub.board_nets))
        self.assertEqual(len(stub.nets), 4)
        self.assertIn("does not describe this board (13 of 13", stub.warnings[0])
        self.assertEqual(stub.parts["R1"]["lib_id"], "Device:R")                     # what the schematic knows is kept
        self.assertEqual(stub.pin("R1", "1")["net"], "+9V")

    def test_the_three_named_boards_agree_with_kicads_own_parity_check(self):
        names = ("esc_rev1",) if QUICK else ("h743_fc", "esc_rev1", "automation")
        entries = {entry["name"]: entry for entry in registry()}
        for name in names:
            with self.subTest(board=name):
                report = kicad.drc(ROOT / entries[name]["pcb"], parity=True)
                kinds = {item.get("type") for item in report["schematic_parity"]}
                self.assertFalse(kinds & {"net_conflict", "missing_footprint", "extra_footprint", "duplicate_footprints"})
                found = netlist.load(Project.open(ROOT / entries[name]["pcb"]))
                self.assertEqual(found.parity_count, 0)

    def test_part_classes_are_the_twins(self):
        names = ("esc_rev1",) if QUICK else ("h743_fc", "esc_rev1", "public_devobordo", "video_4layer")
        entries = {entry["name"]: entry for entry in registry()}
        for name in names:
            with self.subTest(board=name):
                found = netlist.load(Project.open(ROOT / entries[name]["pcb"]))
                _components, reference = twin.load_components(ROOT / entries[name]["pcb"])
                compared = 0
                for ref, record in reference["components"].items():
                    if ref not in found.parts:
                        continue
                    part = found.parts[ref]
                    self.assertEqual(part["class"], record["class"], ref)
                    self.assertEqual(part["roles"], {role: [str(p) for p in pins] for role, pins in (record.get("roles") or {}).items()}, ref)
                    self.assertEqual(part["confidence"], record.get("confidence"), ref)
                    compared += 1
                self.assertGreater(compared, 30)

    def test_h743_parts_pins_and_fields(self):
        found = netlist.load(Project.open(ROOT / "boards" / "h743_fc" / "H743_FC.kicad_pcb"))
        self.assertEqual((found.source, len(found.nets), len(found.board_nets), found.parity_count), ("schematic", 179, 179, 0))
        self.assertEqual(len(found.parts), 216)                      # 212 of the schematic + 4 board-only footprints
        self.assertEqual(sum(1 for part in found.parts.values() if part["in_schematic"]), 212)
        mcu = found.parts["U101"]
        self.assertEqual((mcu["class"], mcu["value"], mcu["sheet"]), ("mcu", "STM32H743VIT6", "/MCU/"))
        self.assertEqual(mcu["fields"]["MPN"], "STM32H743VIT6")
        self.assertEqual(mcu["lib_id"], "MCU_ST_STM32H7:STM32H743VITx")
        self.assertEqual(found.pin("U101", "84"), {"name": "PD3", "type": "bidirectional", "net": "/CAN_STB"})
        self.assertEqual(found.nets["/CAN_STB"], [("R606", "2"), ("U101", "84"), ("U601", "8")])
        self.assertEqual(len(mcu["pins"]), 100)
        self.assertEqual(found.part_class("U301"), "buck")
        self.assertEqual(found.parts["U301"]["roles"]["sw"], ["3"])
        self.assertEqual(found.part_class("Y101"), "crystal")
        self.assertAlmostEqual(found.parts["C101"]["farads"], 1e-7)
        self.assertEqual(found.part_class("NOPE"), "unknown")
        self.assertEqual(found.pin("NOPE", "1"), {"name": "", "type": "", "net": ""})
        self.assertIn("/3V3_MCU", found.nets_of("U101"))


if __name__ == "__main__":
    unittest.main()
