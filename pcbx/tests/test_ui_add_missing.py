"""A-821 (round UI-2): the health check in plain words - the pads whose net differs are LISTED, and a part of the
schematic that the board lacks has its fix button: pcbx.ui.prepare.add_missing adds it to a COPY (KiCad's own code,
the nets of the schematic), /api/ext/prepare offers and does it; the user's board is never written."""
import json
import shutil
import tempfile
import unittest
from pathlib import Path

from pcbx import kfile
from pcbx.board import Board
from pcbx.place.model import Model
from pcbx.project import Project
from pcbx.ui import api_prepare, facts, prepare
from pcbx.tests.test_ui_facts import FIXTURES, KICAD


class NetDifferences(unittest.TestCase):
    """facts.net_differences on made-up nets: every kind, one line per pad, a rename as one line."""

    def test_no_wire_in_the_schematic_is_safe_to_run_if_the_board_is_right(self):
        differences = [{"pad": "R1.1", "schematic": "unconnected-(R1-Pad1)", "board": "+9V"},
                       {"pad": "C1.2", "schematic": "unconnected-(C1-Pad2)", "board": "GND"}]
        card = facts.net_differences(differences, {"unconnected-(R1-Pad1)": [("R1", "1")]}, {"+9V": [("R1", "1")]},
                                     {"R1", "C1"}, pads_total=2)
        self.assertEqual(card["title"], "All 2 pads of the board are connected differently than in the schematic")
        self.assertEqual(card["items"], ["C1.2: board GND → schematic no wire", "R1.1: board +9V → schematic no wire"])
        self.assertEqual(card["level"], "warn")
        self.assertIn("Safe to run if the board is right", card["text"])
        self.assertIn("no wires at all", card["text"])
        self.assertEqual(card["refs"], ["C1", "R1"])
        self.assertEqual(card["count"], 2)
        self.assertNotIn("unconnected-(", " ".join(card["items"]) + card["text"] + card["fix"])   # KiCad's names: Details
        self.assertTrue(any("unconnected-(R1-Pad1)" in line for line in card["details"]))

    def test_a_real_difference_says_fix_this_first_and_every_kind_has_its_line(self):
        schematic = {"/A": [("U1", "1"), ("R1", "1")], "/B": [("U1", "2"), ("R2", "1")], "/C": [("U1", "3")],
                     "/D": [("U1", "4")]}
        board = {"/A": [("U1", "1"), ("R2", "1")], "/X": [("U1", "2")], "/E": [("U1", "5")]}
        differences = [{"pad": "R1.1", "schematic": "/A", "board": ""},
                       {"pad": "R2.1", "schematic": "/B", "board": "/A"},
                       {"pad": "U1.3", "schematic": "/C", "board": None},
                       {"pad": "U1.5", "schematic": None, "board": "/E"}]
        card = facts.net_differences(differences, schematic, board, {"U1", "R1", "R2"}, pads_total=40)
        self.assertEqual(card["kinds"], {"no_net": 1, "other": 1, "no_pad": 1, "no_pin": 1})
        self.assertEqual(card["items"], ["R1.1: board no net → schematic /A", "R2.1: board /A → schematic /B",
                                         "U1.3: the footprint has no pad 3 → schematic /C",
                                         "U1.5: board /E → the symbol has no pin 5"])
        self.assertTrue(card["title"].startswith("4 pads are connected differently"))
        self.assertIn("Fix this first", card["text"])
        self.assertIn("Update PCB from Schematic", card["fix"])

    def test_a_net_of_another_name_only_is_one_line_and_harmless(self):
        schematic = {"/VCC": [("U1", "1"), ("C1", "1")]}
        board = {"VCC": [("U1", "1"), ("C1", "1")]}
        differences = [{"pad": "C1.1", "schematic": "/VCC", "board": "VCC"},
                       {"pad": "U1.1", "schematic": "/VCC", "board": "VCC"}]
        card = facts.net_differences(differences, schematic, board, {"U1", "C1"})
        self.assertEqual(card["level"], "info")
        self.assertEqual(card["items"], ["VCC on the board is /VCC in the schematic (2 pads: C1.1, U1.1) - only the name differs"])
        self.assertIn("safe to run", card["text"])
        self.assertIsNone(facts.net_differences([], {}, {}, set()))


@unittest.skipUnless(KICAD, "KiCad adds the footprint and exports the netlist")
class AddMissing(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = Path(tempfile.mkdtemp(prefix="pcbx_ui_add_"))
        shutil.copytree(FIXTURES / "src", cls.folder / "src")
        cls.src = cls.folder / "src" / "test1.kicad_pcb"
        cls.before = kfile.sha256_of(cls.src)
        cls.found = facts.gather(cls.src, use_cache=False)
        cls.out = prepare.add_missing(cls.src, cls.folder / "added", "U1", "Valve:Valve_ECC-83-2")

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.folder, ignore_errors=True)

    def test_the_card_of_the_missing_valve_has_its_button_and_plain_words(self):
        card = {item["id"]: item for item in self.found["items"]}["missing:U1"]
        self.assertEqual(card["button"]["label"], "Add U1 (Valve:Valve_ECC-83-2) to the copy")
        self.assertEqual(card["button"]["kind"], "prepare")
        self.assertEqual(card["button"]["args"], {"refs": ["U1"], "lib_ids": {"U1": "Valve:Valve_ECC-83-2"}})
        self.assertIn("your board is not touched", card["fix"])
        self.assertNotIn("`", card["text"] + card["fix"])
        self.assertIn("footprint in the schematic: Footprints:Valve_ECC-83-2", card["details"])
        self.assertEqual(self.found["missing"][0]["use"], "Valve:Valve_ECC-83-2")

    def test_the_copy_has_the_valve_on_the_nets_of_the_schematic_and_the_board_is_not_written(self):
        self.assertEqual(kfile.sha256_of(self.src), self.before)
        board = Board.load(self.out)
        valve = board.fp("U1")
        self.assertEqual(valve.lib_id, "Valve:Valve_ECC-83-2")
        self.assertEqual(valve.value, "ECC83")
        nets = {pad.number: pad.net for pad in valve.pads}
        self.assertEqual(nets["1"], "Net-(U1A-G)")
        self.assertEqual(nets["4"], nets["5"])
        self.assertEqual(nets["9"], "Net-(P4-PM)")
        said = json.loads((self.out.parent / prepare.ADD_REPORT_NAME).read_text(encoding="utf-8"))
        self.assertEqual([part["ref"] for part in said["added"]], ["U1"])
        model = Model.open(Project.open(self.out))
        self.assertIn("U1", model.unplaced)                        # beside the outline: the run places it
        again = facts.gather(self.out, use_cache=False)
        self.assertEqual(again["missing"], [])
        self.assertEqual(again.get("net_differences"), 0)

    def test_what_cannot_be_added_is_refused_with_its_reason(self):
        with self.assertRaisesRegex(prepare.PrepareError, "on the board already"):
            prepare.add_missing(self.src, self.folder / "r1", "R1", "Resistor_THT:R_Axial_DIN0207_L6.3mm_D2.5mm_P7.62mm_Horizontal")
        with self.assertRaisesRegex(prepare.PrepareError, "no footprint Nope:Valve"):
            prepare.add_missing(self.src, self.folder / "nope", "U1", "Nope:Valve")
        with self.assertRaisesRegex(prepare.PrepareError, "has no part U9"):
            prepare.add_missing(self.src, self.folder / "u9", "U9", "Valve:Valve_ECC-83-2")

    def test_the_endpoint_offers_adds_and_adds_to_its_own_copy_once(self):
        offer = api_prepare.get(self.src, {})
        self.assertEqual(offer["missing"], ["U1"])
        self.assertEqual(offer["offer"][0]["args"]["lib_ids"], {"U1": "Valve:Valve_ECC-83-2"})
        done = api_prepare.post(self.src, {"refs": ["U1"]})
        copy = Path(done["input"])
        self.assertTrue(copy.is_file())
        self.assertIn("pcbx_out", copy.parts)
        self.assertIn("Your board is not touched", done["message"])
        self.assertEqual(done["missing_left"], [])
        again = api_prepare.post(self.src, {"refs": ["U1"], "base": done["input"]})
        self.assertEqual(again["input"], done["input"])
        self.assertEqual(again["added"], [])
        with self.assertRaises(prepare.PrepareError):
            api_prepare.post(self.src, {"refs": ["U1"], "base": str(self.src)})      # only a copy in pcbx_out
        self.assertEqual(kfile.sha256_of(self.src), self.before)


if __name__ == "__main__":
    unittest.main()
