"""
C-621 (D-079) - `pcbx area define` and `pcbx area list` NAME THE GUESTS of an area BEFORE anything is placed: the
parts that stand in its polygon without being its own (pcbx.area.pins.guests_of, A-118), as the plugin's dialog shows
them with the two ways on (tick them too; redraw the box).

  * `define` says them for the area it wrote: `result.guests` is exactly what the engine's own function names for that
    area on that board - [{"ref", "pads", "nets", "leaving"}] - and holds no part of the area;
  * `list` says them for every area of the area file that has any ({id: [...]}), and leaves the others out;
  * an area that names every part on its ground has none: [] and {}.
The commands run as processes of their own, hidden, stdin closed - as the dialog starts them (pcbx_kicad.areas.start).
The lines the dialog makes of it: pcbx/tests/test_plugin_areas.py (TheModel).
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from pcbx import improve
from pcbx.area import SWITCH, pins
from pcbx.area.model import Area
from pcbx.board import Board

ROOT = Path(__file__).resolve().parent.parent.parent
TMP = ROOT / "tmp"
FIXTURE = ROOT / "pcbx" / "tests" / "fixtures" / "c" / "place_small.kicad_pcb"     # eleven parts, nine of them on the board
LAYERS = ["F.Cu", "B.Cu"]


class TheCommandsNameTheGuests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        TMP.mkdir(parents=True, exist_ok=True)
        cls.folder = tempfile.TemporaryDirectory(dir=TMP)

    @classmethod
    def tearDownClass(cls):
        cls.folder.cleanup()

    def run_area(self, *arguments):
        environment = dict(os.environ)
        tried = [name.strip() for name in environment.get(improve.ENV_TRY, "").split(",") if name.strip() and name.strip() != SWITCH]
        environment[improve.ENV_TRY] = ",".join(tried + [SWITCH])
        done = subprocess.run([sys.executable, "-m", "pcbx.area", *map(str, arguments)], cwd=str(ROOT), env=environment,
                              capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=600,
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        document = json.loads(done.stdout)                 # ONE JSON document, and nothing else, on stdout
        self.assertEqual((document["exit_code"], document["ok"]), (done.returncode, done.returncode == 0), document["errors"])
        return done.returncode, document

    def test_define_and_list_name_the_parts_on_the_areas_ground_that_are_not_its_own(self):
        before = sorted(path.name for path in FIXTURE.parent.iterdir())
        board = Board.load(FIXTURE)
        x0, y0, x1, y1 = board.outline.bounds
        box = [[x0 + 1, y0 + 1], [x1 - 1, y0 + 1], [x1 - 1, y1 - 1], [x0 + 1, y1 - 1]]
        corners = " ".join(f"{x},{y}" for x, y in box)
        own = ["C1", "C2", "J1"]
        expected = [{key: row[key] for key in ("ref", "pads", "nets", "leaving")}
                    for row in pins.guests_of(board, Area("a1", box, LAYERS, own))]
        self.assertGreaterEqual(len(expected), 3, "the box over the whole board holds parts the area does not name")
        self.assertFalse({row["ref"] for row in expected} & set(own))
        self.assertIn("U1", [row["ref"] for row in expected])
        areas = Path(self.folder.name) / "guests.pcbx_areas.json"
        code, document = self.run_area("define", FIXTURE, "--id", "a1", "--polygon", corners, "--layers", ",".join(LAYERS),
                                       "--refs", ",".join(own), "--areas", areas)
        self.assertEqual((code, document["ok"]), (0, True), document["errors"])
        self.assertEqual(document["result"]["guests"], expected)
        self.assertEqual(document["result"]["area"]["parts"], own)               # ... and the area is written as before
        code, document = self.run_area("list", FIXTURE, "--areas", areas)
        self.assertEqual((code, document["result"]["guests"]), (0, {"a1": expected}))
        self.assertEqual(sorted(path.name for path in FIXTURE.parent.iterdir()), before)     # the project is untouched

    def test_an_area_that_names_every_part_on_its_ground_has_no_guest(self):
        board = Board.load(FIXTURE)
        x0, y0, x1, y1 = board.outline.bounds
        corners = f"{x0 + 1},{y0 + 1} {x1 - 1},{y0 + 1} {x1 - 1},{y1 - 1} {x0 + 1},{y1 - 1}"
        everybody = sorted(footprint.ref for footprint in board.footprints)
        areas = Path(self.folder.name) / "everybody.pcbx_areas.json"
        code, document = self.run_area("define", FIXTURE, "--id", "all", "--polygon", corners, "--layers", ",".join(LAYERS),
                                       "--refs", ",".join(everybody), "--areas", areas)
        self.assertEqual((code, document["ok"]), (0, True), document["errors"])
        self.assertEqual(document["result"]["guests"], [])
        code, document = self.run_area("list", FIXTURE, "--areas", areas)
        self.assertEqual((code, document["result"]["guests"]), (0, {}))
        self.assertEqual([one["id"] for one in document["result"]["areas"]], ["all"])


if __name__ == "__main__":
    unittest.main()
