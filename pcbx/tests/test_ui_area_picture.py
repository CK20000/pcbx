"""Tests of the areas on the board picture (B-825, round UI-2): the box dragged on the board's own mm picture, the
proven area and where its parts went drawn after a run - pcbx/ui/api_area.py picture() and draw.area_overlay().

    .venv\\Scripts\\python.exe -m unittest pcbx.tests.test_ui_area_picture
"""
import shutil
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

from pcbx.ui import api_area, draw

ES2 = Path(__file__).resolve().parents[2]
P18 = ES2 / "ux" / "work" / "P18" / "board"
PANEL = ES2 / "pcbx" / "ui" / "static" / "panels" / "area.js"
SVG_G = "{http://www.w3.org/2000/svg}g"


class Overlay(unittest.TestCase):
    def test_an_area_is_drawn_in_the_pictures_mm_with_its_name(self):
        svg = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 50 40"><rect width="50" height="40"/></svg>'
        drawn = draw.area_overlay(svg, [{"id": "power", "polygon": [[10, 10], [30, 10], [30, 25], [10, 25]],
                                         "lit": True}, {"id": "empty", "polygon": []}])
        root = ET.fromstring(drawn)
        areas = [g for g in root.iter(SVG_G) if g.get("data-area")]
        self.assertEqual([g.get("data-area") for g in areas], ["power"])
        self.assertIn("M10 10 30 10 30 25 10 25Z", drawn)
        self.assertIn(">area power</text>", drawn)
        self.assertEqual(draw.area_overlay(svg, []), svg)

    def test_the_panel_drags_the_box_on_the_picture(self):
        text = PANEL.read_text(encoding="utf-8")
        for piece in ("/api/ext/area?what=picture", "getScreenCTM", "onpointerdown", "Drag a box on the board",
                      "Where its parts went", "if (!live() || A.drag)"):
            self.assertIn(piece, text)


@unittest.skipUnless((P18 / "RP2040_minimal.pcbx_areas.json").is_file() and (P18 / "pcbx_out" / "areas").is_dir(),
                     "no board with a proven area")
class Pictures(unittest.TestCase):
    def test_the_board_with_its_areas_and_a_run_with_its_parts_lit(self):
        with tempfile.TemporaryDirectory() as tmp:
            board_dir = Path(tmp) / "board"
            board_dir.mkdir()
            for item in P18.iterdir():
                if item.is_file():
                    shutil.copy2(item, board_dir / item.name)
            shutil.copytree(P18 / "pcbx_out" / "areas", board_dir / "pcbx_out" / "areas")
            board = board_dir / "RP2040_minimal.kicad_pcb"
            plain = api_area.get(board, {"what": ["picture"]})
            root = ET.fromstring(plain["svg"])
            self.assertEqual(root.get("data-units"), "mm")                         # the page drags in mm
            self.assertIn("power", [g.get("data-area") for g in root.iter(SVG_G) if g.get("data-area")])
            name = api_area.runs(board)[0]["name"]
            done = api_area.get(board, {"what": ["picture"], "name": [name]})
            self.assertEqual(done["area"], "power")
            self.assertEqual(sorted(done["parts"]), ["C1", "C2", "C3", "U1"])
            run_root = ET.fromstring(done["svg"])
            parts = {g.get("data-ref"): g for g in run_root.iter(SVG_G) if g.get("data-ref") and g.get("data-side")}
            self.assertIsNone(parts["U1"].get("opacity"))                          # its parts lit
            self.assertEqual(parts["U3"].get("opacity"), "0.35")                   # the others faded
            self.assertEqual(run_root.get("data-off-board"), "")                   # not its business: no red flood
            with self.assertRaises(api_area.AreaError):
                api_area.get(board, {"what": ["picture"], "name": ["../../x"]})


if __name__ == "__main__":
    unittest.main()
