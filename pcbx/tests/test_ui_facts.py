"""pcbx.ui.facts: the health check before a run says what is wrong and what to do - on the owner's own test board
(order no. 49: every part inside the outline, U1 missing on the board), the same board with U1 and every part
outside the outline, and that board without its outline."""
import json
import re
import shutil
import tempfile
import unittest
from pathlib import Path

from pcbx import kicad
from pcbx.ui import facts, prepare

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "ui"


def kicad_found() -> bool:
    try:
        kicad.find()
        return True
    except Exception:
        return False


KICAD = kicad_found()


def without_outline(board: Path, out: Path) -> Path:
    """The board with its one rectangle on Edge.Cuts cut out."""
    text = board.read_text(encoding="utf-8")
    blocks = [match for match in re.finditer(r"\t\(gr_rect\r?\n(?:\t\t[^\n]*\n)+?\t\)\r?\n", text)
              if '"Edge.Cuts"' in match.group(0)]
    assert len(blocks) == 1, "the fixture has one outline rectangle"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text[:blocks[0].start()] + text[blocks[0].end():], encoding="utf-8")
    return out


class Facts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = Path(tempfile.mkdtemp(prefix="pcbx_ui_facts_"))
        for name in ("src", "full"):
            shutil.copytree(FIXTURES / name, cls.folder / name)
        cls.src = facts.gather(cls.folder / "src" / "test1.kicad_pcb")
        cls.full = facts.gather(cls.folder / "full" / "test1.kicad_pcb")

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.folder, ignore_errors=True)

    def items(self, found):
        return {item["id"]: item for item in found["items"]}

    def test_every_answer_is_json_and_the_worst_comes_first(self):
        order = {level: index for index, level in enumerate(facts.LEVELS)}
        for found in (self.src, self.full):
            json.dumps(found)
            levels = [order[item["level"]] for item in found["items"]]
            self.assertEqual(levels, sorted(levels))
            self.assertEqual(found["worst"], found["items"][0]["level"])
            for item in found["items"]:
                self.assertTrue({"id", "level", "title", "text", "fix"} <= set(item))

    def test_the_owners_board_would_place_nothing_and_says_so(self):
        place = self.items(self.src)["place"]
        self.assertEqual(place["level"], "warn")
        self.assertEqual(place["action"], "place_again")
        self.assertIn("inside the outline", place["text"])
        offer = self.src["suggest"]["place_again"]
        self.assertTrue(offer["offer"])
        self.assertEqual(offer["default"], "all")          # nothing routed, nothing locked: a heap from Update PCB
        self.assertEqual({choice["mode"]: choice["count"] for choice in offer["choices"]}, {"parts": 6, "all": 10})
        self.assertEqual(self.src["parts"]["kept_by_kind"], ["P1", "P2", "P3", "P4"])

    @unittest.skipUnless(KICAD, "KiCad's command line is needed to read the schematic")
    def test_a_part_missing_on_the_board_is_a_stop_with_its_reason_and_its_fix(self):
        missing = self.items(self.src)["missing:U1"]
        self.assertEqual(missing["level"], "stop")
        # round UI-2: ONE short sentence why, ONE what to do + its button; the library story under Details
        self.assertEqual(missing["text"], "Its footprint names the library Footprints, which this KiCad does not have.")
        self.assertEqual(missing["button"]["label"], "Add U1 (Valve:Valve_ECC-83-2) to the copy")
        self.assertTrue(any("Footprints:Valve_ECC-83-2" in line for line in missing["details"]))
        self.assertTrue(any("Update PCB from Schematic" in line for line in missing["details"]))
        self.assertEqual(self.src["missing"][0]["ref"], "U1")
        self.assertEqual(self.src["worst"], "stop")
        self.assertTrue(self.src["can_run"])               # a run works - without U1, and the page says so

    def test_a_board_whose_parts_lie_outside_has_them_to_place(self):
        found = self.items(self.full)
        self.assertEqual(found["place"]["level"], "ok")
        self.assertEqual(found["place"]["title"], "11 parts to place")
        self.assertEqual(found["outline"]["title"], "Board outline 55 x 45 mm")
        self.assertEqual(found["copper"]["title"], "21 connections to route")    # as the run counts them (KiCad's way)
        self.assertEqual(self.full["board"]["connections"], 21)
        self.assertFalse(self.full["suggest"]["place_again"]["offer"])
        self.assertEqual(self.full["counts"]["stop"], 0)
        self.assertEqual(self.full["missing"], [])

    def test_no_outline_is_a_stop_with_a_size_and_the_offer_to_place_again(self):
        board = without_outline(self.folder / "full" / "test1.kicad_pcb", self.folder / "bare" / "test1.kicad_pcb")
        shutil.copyfile(self.folder / "full" / "test1.kicad_sch", board.with_suffix(".kicad_sch"))
        found = facts.gather(board, with_netlist=False)
        outline = self.items(found)["outline"]
        self.assertEqual((outline["level"], outline["action"]), ("stop", "outline"))
        size = found["suggest"]["size"]
        self.assertGreaterEqual(size["height_mm"], found["suggest"]["least"]["narrow_mm"])
        self.assertIn(f"{size['width_mm']:g} x {size['height_mm']:g} mm", outline["details"][0])
        self.assertEqual((found["suggest"]["place_again"]["offer"], found["suggest"]["place_again"]["default"]),
                         (True, "all"))

    def test_an_outline_drawn_round_the_heap_leaves_it_inside_and_that_is_said(self):
        board = without_outline(self.folder / "full" / "test1.kicad_pcb", self.folder / "heap" / "test1.kicad_pcb")
        drawn = prepare.outline(board, self.folder / "heap_outline", 60, 45)
        found = facts.gather(drawn, with_netlist=False)
        place = self.items(found)["place"]
        self.assertEqual(place["level"], "warn")
        self.assertTrue(place["title"].startswith("Only "), place["title"])
        self.assertEqual(found["suggest"]["place_again"]["default"], "all")

    def test_a_board_never_saved_is_a_stop(self):
        found = facts.gather(self.folder / "nothing" / "test1.kicad_pcb")
        self.assertEqual((found["items"][0]["id"], found["items"][0]["level"]), ("saved", "stop"))
        self.assertFalse(found["can_run"])

    def test_why_a_part_is_missing(self):
        folder = self.folder / "library"
        (folder / "Valve").mkdir(parents=True)
        (folder / "Valve" / "Valve_ECC-83-2.kicad_mod").write_text("(footprint)", encoding="utf-8")
        libraries = {"Valve": folder / "Valve"}
        part = {"footprint": "Footprints:Valve_ECC-83-2", "value": "ECC83"}
        said = facts.explain_missing("U1", part, libraries)
        self.assertEqual(said["found_in"], ["Valve"])
        self.assertIn("footprint to Valve:Valve_ECC-83-2", said["fix"])
        self.assertEqual(said["use"], "Valve:Valve_ECC-83-2")          # what pcbx can add to its copy (A-821)
        said = facts.explain_missing("U1", {"footprint": "", "value": "ECC83"}, libraries)
        self.assertIn("no footprint", said["why"])
        self.assertEqual(said["use"], "")
        said = facts.explain_missing("U1", {"footprint": "Valve:Valve_ECC-83-2"}, libraries)
        self.assertIn("not been updated", said["why"])
        self.assertEqual(said["use"], "Valve:Valve_ECC-83-2")

    def test_a_line_may_list_its_own_items(self):
        # ROUND UI-3 (A-831): P19's big board has parts the schematic lacks - that line raised
        # "_item() got multiple values for argument 'items'" and the whole health check was lost
        found = []
        facts._item(found, "extra", "info", "9 parts on the board that the schematic does not have", "H1, ...", "",
                    items=[f"H{number}" for number in range(1, 10)], count=9, refs=["H1"])
        facts._item(found, "extra", "info", "2 parts on the board that the schematic does not have", "H1, H2", "",
                    items=None, count=2, refs=["H1", "H2"])
        self.assertEqual(found[0]["items"][0], "H1")
        self.assertNotIn("items", found[1])
        self.assertEqual(found[1]["count"], 2)


if __name__ == "__main__":
    unittest.main()
