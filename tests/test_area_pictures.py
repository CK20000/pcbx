"""Tests of tools/area_pictures.py - F1 in pictures: an area drawn as a giant IC, the board joined between them (A-133).

The scene is made by hand and needs no KiCad: the board of the block loop's own tests (fixture place_loop), copper
laid on it with the board model, and a proof document, an areas file and a join document written as `pcbx area prove`
and `pcbx area join` write theirs. What a picture SHOWS is read back from the picture: the colour of the pixel where
the result says a pin stands, the edge of the body, the number at a cut, the copper that meets a pin.

  * a proven area: its parts (the areas file), its guest, the copper on its ground, a pin on every side of the edge;
  * an area not proven: the pin that is not met is red, every failing row has its number, rows at one cut share it,
    an end the board does not have costs the line and not the picture;
  * the board joined: two giant ICs, the way from a pin to the first pad and no further, an area that stayed open
    ground, a connection left open - and an area the areas file does not have is said, not drawn;
  * the same files give the same picture, byte for byte; nothing but the picture is written;
  * what is refused prints one JSON document and writes nothing.
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOOL = ROOT / "tools" / "area_pictures.py"
FIXTURE = ROOT / "pcbx" / "tests" / "fixtures" / "c" / "place_loop.kicad_pcb"
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

COLUMN = [[167.0, 103.0], [173.0, 103.0], [173.0, 133.0], [167.0, 133.0]]        # the column of small parts
CHIPS = [[181.0, 102.0], [191.0, 102.0], [191.0, 117.0], [181.0, 117.0]]         # U1 and U2
LOOSE = [[175.0, 102.5], [177.5, 102.5], [177.5, 111.0], [175.0, 111.0]]         # R3, C8, C1: not proven
COLUMN_PARTS = ["C2", "C3", "C4", "C5", "C6", "L1", "R1", "Y1"]                  # C7 stands there too: a guest


def load_tool():
    spec = importlib.util.spec_from_file_location("area_pictures_under_test", TOOL)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def sha(path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def proof(state: str) -> dict:
    """The document of a proof of the area `column`, as area_column.prove.json holds it."""
    proven = state == "proven"
    failing = [] if proven else [
        {"net": "/XO", "ends": ["Y1.2", "C5.1"], "reason": "short_of_room", "hemmed_by": ["part:C4", "net:GND"],
         "cut": {"between": ["part:C4", "net:GND"], "room_mm": 0.1, "needed_mm": 0.45, "layer": "F.Cu", "at": [171.0, 114.0]}},
        {"net": "/5V", "ends": ["L1.2", "C7.1"], "reason": "end_boxed_in", "hemmed_by": ["part:C4", "net:GND"],
         "cut": {"between": ["part:C4", "net:GND"], "room_mm": 0.1, "needed_mm": 0.45, "layer": "F.Cu", "at": [171.0, 114.0]}},
        {"net": "GND", "ends": ["C6.2", "exit:F.Cu@167.0,118.0"], "reason": "end_boxed_in", "hemmed_by": [],
         "cut": {"between": [], "room_mm": None, "needed_mm": None, "layer": None, "at": None}},
        {"net": "VIN", "ends": ["NOPE.1", "C6.1"], "reason": "end_boxed_in", "hemmed_by": [],
         "cut": {"between": [], "room_mm": None, "needed_mm": None, "layer": None, "at": None}},
    ]
    pins = [
        {"net": "+3V3", "layer": "F.Cu", "at": [173.0, 104.0], "ok": True, "from": "C2.1", "to": "part:U1", "width_mm": 0.4},
        {"net": "GND", "layer": "F.Cu", "at": [167.0, 118.0], "ok": proven, "from": "C5.2", "to": "part:J1", "width_mm": 0.4},
        {"net": "/5V", "layer": "B.Cu", "at": [170.0, 133.0], "ok": True, "from": "C7.1", "to": "part:U2", "width_mm": 0.4},
        {"net": "/SW", "layer": "F.Cu", "at": [168.0, 103.0], "ok": True, "from": "L1.1", "to": "part:U2", "width_mm": 0.4},
    ]
    return {
        "schema": 1, "area": "column", "state": state, "polygon": COLUMN, "holes": [], "open": len(failing),
        "router_count": {"connections": 9, "joined": 9 - len(failing), "open": len(failing)},
        "nets": {"laid": 3, "internal": ["/XI"], "outgoing": ["+3V3", "GND", "/5V", "/SW"], "on_a_plane": []},
        "pins": pins,
        "exits": [{"net": pin["net"], "pin": pin["at"], "layer": pin["layer"], "ok": pin["ok"]} for pin in pins],
        "failing": failing,
        "guests": [{"ref": "C7", "pads": ["C7.1", "C7.2"], "nets": ["/5V", "GND"], "leaving": ["/5V"]}],
        "drc": {"asked": True, "ok": True, "errors": [0, 0]},
        "board": "scene.kicad_pcb",
    }


def areas_file() -> dict:
    def entry(name, polygon, parts):
        return {"schema": 1, "id": name, "name": "", "polygon": polygon, "holes": [], "layers": ["F.Cu", "B.Cu"],
                "sides": ["F", "B"], "parts": parts, "locked": False}
    return {"schema": 1, "board": "scene", "areas": [entry("column", COLUMN, COLUMN_PARTS), entry("chips", CHIPS, ["U1", "U2"]),
                                                    entry("loose", LOOSE, ["R3", "C8", "C1"])]}


def join() -> dict:
    """The document of the board-level job, as area_join.json holds it."""
    def area(name, giant, pins, reached, holds, why=None):
        return {"id": name, "giant": giant, "why_not": why, "proof": "proven" if giant else "not_proven", "pins": pins,
                "pins_reached": reached, "unchanged": True if giant else None, "changed": [], "exits_taken_off": [], "holds": holds}
    return {
        "schema": 1, "state": "open",
        "areas": [area("column", True, 1, 1, {"parts": 9, "tracks": 7, "vias": 2}),
                  area("chips", True, 1, 0, {"parts": 2, "tracks": 1, "vias": 0}),
                  area("loose", False, 0, 0, None, "it is not proven: 2 failing rows"),
                  area("gone", False, 0, 0, None, "it is not proven: 1 failing row")],
        "connections": {"total": 20, "open": 1}, "nets_open": ["/SENSE"],
        "exits": [{"area": "column", "net": "+3V3", "pin": [173.0, 104.0], "layer": "F.Cu", "current_a": None, "ok": True, "said": ""},
                  {"area": "chips", "net": "+3V3", "pin": [181.0, 106.0], "layer": "F.Cu", "current_a": None, "ok": False,
                   "said": "no copper of the board ends on it"}],
        "closure": {"inside": [], "through": [], "unserved": [], "blamed": [], "locked": 10,
                    "open": [{"net": "/SENSE", "ends": ["R1.1", "U1.7"], "reason": "placement_infeasible", "said": "",
                              "hemmed_by": [], "at": None, "layer": "F.Cu", "needed_mm": None, "room_mm": None}]},
        "board": "scene.kicad_pcb",
    }


class Scene(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from pcbx.board import Board
        cls.tool = load_tool()
        cls.home = Path(tempfile.mkdtemp(prefix="area_pictures_"))
        cls.run_folder = cls.home / "run"
        cls.run_folder.mkdir()
        board = Board.load(FIXTURE)
        laid = [
            # on the ground of `column`: seven tracks and two vias
            ("/XI", "F.Cu", (168.75, 111.0), (168.75, 115.0)), ("/XI", "F.Cu", (168.75, 115.0), (169.52, 115.0)),
            ("+3V3", "F.Cu", (169.52, 104.0), (169.52, 103.5)), ("+3V3", "F.Cu", (169.52, 103.5), (172.5, 103.5)),
            ("GND", "F.Cu", (170.48, 115.0), (171.6, 115.0)), ("GND", "B.Cu", (171.6, 115.0), (171.6, 118.0)),
            ("GND", "F.Cu", (171.6, 118.0), (170.48, 118.0)),
            # the stub of the exit reaches a hair beyond the edge; the board's copper goes on from its end to C1.1 ...
            ("+3V3", "F.Cu", (172.5, 103.5), (173.05, 104.05)),
            ("+3V3", "F.Cu", (173.05, 104.05), (174.5, 104.05)), ("+3V3", "F.Cu", (174.5, 104.05), (174.5, 110.0)),
            ("+3V3", "F.Cu", (174.5, 110.0), (175.52, 110.0)),
            # ... and beyond that pad it is no way from the pin any more
            ("+3V3", "F.Cu", (175.52, 110.0), (175.52, 112.5)),
            # `chips`: its own stub, and a piece of the board's copper that ends on its pin
            ("+3V3", "F.Cu", (183.3, 104.095), (181.0, 106.0)), ("+3V3", "F.Cu", (181.0, 106.0), (178.5, 106.0)),
        ]
        for net, layer, start, end in laid:
            board.add_track(net, layer, start, end, 0.4)
        for at in ((171.6, 115.0), (171.6, 118.0)):
            board.add_via("GND", at, 0.8, 0.4)
        cls.board = cls.run_folder / "scene.kicad_pcb"
        board.save(cls.board)
        cls.areas = cls.run_folder / "scene.pcbx_areas.json"
        cls.areas.write_text(json.dumps(areas_file(), indent=1), encoding="utf-8")
        cls.proven = cls.write("area_column.prove.json", proof("proven"))
        cls.not_proven = cls.write("area_column.not_proven.json", proof("not_proven"))
        cls.joined = cls.write("area_join.json", join())
        cls.files = cls.listing()
        cls.fixture_sha = sha(FIXTURE)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.home, ignore_errors=True)

    @classmethod
    def write(cls, name, document) -> Path:
        path = cls.run_folder / name
        path.write_text(json.dumps(document, indent=1), encoding="utf-8")
        return path

    @classmethod
    def listing(cls) -> dict:
        return {path.name: sha(path) for path in sorted(cls.run_folder.iterdir())}

    def tearDown(self):
        self.assertEqual(self.listing(), self.files, "the run folder is read, never written")
        self.assertEqual(sha(FIXTURE), self.fixture_sha)

    def draw(self, *arguments, name="picture.png"):
        """The command in this process; -> (its document, the picture's path)."""
        out = self.home / "out" / self._testMethodName / name
        told = self.tool.run([str(argument) for argument in arguments] + ["--out", str(out)])
        self.assertEqual(sorted(told), ["command", "errors", "exit_code", "ok", "result", "warnings"])
        return told, out

    def drawn(self, *arguments, name="picture.png"):
        told, out = self.draw(*arguments, name=name)
        self.assertTrue(told["ok"], told["errors"])
        self.assertEqual((told["exit_code"], told["errors"]), (0, []))
        from PIL import Image
        with Image.open(out) as opened:
            picture = opened.convert("RGB")
        self.assertEqual(list(picture.size), told["result"]["size_px"])
        self.assertEqual(told["result"]["sha256"], sha(out))
        self.assertEqual(told["result"]["picture"], str(out))
        return told["result"], picture

    def pixel_of(self, result, point):
        """Where a place of the board (mm) stands in the picture."""
        x0, y0 = result["view_mm"][0], result["view_mm"][1]
        return ((point[0] - x0) * result["px_per_mm"], result["panel_top_px"] + (point[1] - y0) * result["px_per_mm"])

    def amber_near(self, picture, at, reach=12) -> int:
        """How many pixels around a place have the amber of what fails (a number plate holds some four hundred)."""
        count = 0
        for x in range(int(round(at[0])) - reach, int(round(at[0])) + reach + 1):
            for y in range(int(round(at[1])) - reach, int(round(at[1])) + reach + 1):
                count += all(abs(a - b) <= 24 for a, b in zip(picture.getpixel((x, y)), self.tool.MARK))
        return count

    def assertColour(self, picture, at, colour, slack=10, said=""):
        found = picture.getpixel((int(round(at[0])), int(round(at[1]))))
        self.assertTrue(all(abs(a - b) <= slack for a, b in zip(found, colour)), f"{said}: {found} at {at}, expected {colour}")


class TestAreaPicture(Scene):
    def test_a_proven_area_is_drawn_as_a_giant_ic(self):
        result, picture = self.drawn("area", self.proven)
        self.assertEqual((result["area"], result["state"], result["board"]), ("column", "proven", "scene.kicad_pcb"))
        self.assertEqual(result["size_px"][0], 1800)
        self.assertEqual(result["drawn"], {"parts": 8, "guests": 1, "tracks": 7, "vias": 2, "pins": 4, "pins_not_met": 0,
                                           "failing": 0, "failing_with_both_ends": 0, "cuts": 0})
        self.assertEqual((result["parts"], result["guests"]), (COLUMN_PARTS, ["C7"]))
        self.assertEqual([(pin["net"], pin["side"]) for pin in result["pins"]],
                         [("+3V3", "E"), ("GND", "W"), ("/5V", "S"), ("/SW", "N")])
        for pin in result["pins"]:                      # a pin stands where the result says, and where the board has it
            self.assertColour(picture, pin["px"], self.tool.PIN_OK, said=pin["net"])
            expected = self.pixel_of(result, pin["at"])
            self.assertAlmostEqual(pin["px"][0], expected[0], delta=0.6)
            self.assertAlmostEqual(pin["px"][1], expected[1], delta=0.6)
        for point in ((170.0, 103.0), (173.0, 120.0), (167.0, 110.0), (171.5, 133.0)):        # the body's edge, all round
            self.assertColour(picture, self.pixel_of(result, point), self.tool.EDGE_PROVEN, slack=24, said=f"edge at {point}")
        self.assertIn("PROVEN", result["said"][0])
        self.assertNotIn("NOT PROVEN", result["said"][0])
        self.assertIn("8 parts and 1 guest, 3 nets laid inside it with 7 track pieces and 2 vias, 4 exits on the edge",
                      result["said"][1])
        self.assertEqual(result["marks"], [])

    def test_an_area_not_proven_shows_what_fails(self):
        result, picture = self.drawn("area", self.not_proven)
        self.assertEqual(result["state"], "not_proven")
        self.assertEqual(result["drawn"], {"parts": 8, "guests": 1, "tracks": 7, "vias": 2, "pins": 4, "pins_not_met": 1,
                                           "failing": 4, "failing_with_both_ends": 3, "cuts": 2})
        colours = {pin["net"]: self.tool.PIN_OK if pin["ok"] else self.tool.PIN_BAD for pin in result["pins"]}
        self.assertEqual(colours["GND"], self.tool.PIN_BAD)
        for pin in result["pins"]:
            self.assertColour(picture, pin["px"], colours[pin["net"]], said=pin["net"])
        marks = result["marks"]
        self.assertEqual([mark["number"] for mark in marks], [1, 2, 3, 4])
        self.assertEqual(marks[0]["said"],
                         "/XO:  Y1.2 - C5.1  |  short of room  |  0.10 mm where 0.45 mm are needed between part C4 and net GND")
        self.assertEqual(marks[2]["said"], "GND:  C6.2 - its exit at (167.00, 118.00)  |  end boxed in")
        self.assertEqual(marks[0]["at"], [171.0, 114.0])                    # at its cut ...
        self.assertEqual(marks[0]["px"], marks[1]["px"])                    # ... which the second row shares: one number plate
        for found, expected in zip(marks[2]["at"], ((170.48 + 167.0) / 2.0, (126.0 + 118.0) / 2.0)):
            self.assertAlmostEqual(found, expected, places=6)               # no cut: the middle of the connection
        for found, expected in zip(marks[3]["at"], (169.52, 126.0)):
            self.assertAlmostEqual(found, expected, places=6)               # one end the board does not have: the other
        for mark in marks:                              # every number stands on its amber plate
            self.assertGreater(self.amber_near(picture, mark["px"]), 200, f"the plate of number {mark['number']}")
        self.assertLess(self.amber_near(picture, self.pixel_of(result, (168.0, 130.5))), 5)     # and where nothing fails: none
        start, end = self.pixel_of(result, (170.48, 126.0)), self.pixel_of(result, (167.0, 118.0))
        amber = 0
        for step in range(5, 96):                       # the failing connection GND: dashed, end to end
            at = (start[0] + (end[0] - start[0]) * step / 100.0, start[1] + (end[1] - start[1]) * step / 100.0)
            found = picture.getpixel((int(round(at[0])), int(round(at[1]))))
            amber += all(abs(a - b) <= 30 for a, b in zip(found, self.tool.FAIL))
        self.assertGreater(amber, 30)
        self.assertLess(amber, 85)                      # dashed: not one stroke
        self.assertIn("NOT PROVEN", result["said"][0])
        self.assertIn("4 of 9 connections fail, 1 of 4 exits are not met", result["said"][1])

    def test_the_same_files_give_the_same_picture(self):
        first, _ = self.drawn("area", self.not_proven, name="first.png")
        second, _ = self.drawn("area", self.not_proven, name="second.png")
        self.assertEqual(first["sha256"], second["sha256"])
        first.pop("picture"), second.pop("picture")
        self.assertEqual(first, second)
        narrow, picture = self.drawn("area", self.not_proven, "--width", "900", "--title", "An area, half as wide", name="narrow.png")
        self.assertEqual(picture.size[0], 900)
        self.assertEqual(narrow["drawn"], first["drawn"])
        self.assertEqual(narrow["said"][0], "An area, half as wide")
        self.assertAlmostEqual(narrow["px_per_mm"] * 2.0, first["px_per_mm"], delta=0.4)

    def test_without_an_areas_file_the_parts_are_read_from_the_board(self):
        elsewhere = self.home / "bare"
        elsewhere.mkdir(exist_ok=True)
        shutil.copy(self.board, elsewhere / "scene.kicad_pcb")
        document = elsewhere / "area_column.prove.json"
        document.write_text(json.dumps({"command": "area prove", "ok": True, "exit_code": 0, "errors": [], "warnings": [],
                                        "result": proof("proven"), "version": "x"}), encoding="utf-8")
        result, _ = self.drawn("area", document)          # ... and the document the command PRINTED is read as its file is
        self.assertEqual((result["parts"], result["guests"]), (COLUMN_PARTS, ["C7"]))
        self.assertEqual(result["drawn"]["tracks"], 7)
        with_file, _ = self.drawn("area", self.proven, name="with_file.png")
        self.assertEqual(result["sha256"], with_file["sha256"])
        other, _ = self.drawn("area", document, "--board", self.board, "--areas", self.areas, name="named.png")
        self.assertEqual(other["sha256"], with_file["sha256"])


class TestJoinPicture(Scene):
    def test_the_board_joined_between_two_giant_ics(self):
        told, out = self.draw("join", self.joined)
        self.assertTrue(told["ok"], told["errors"])
        self.assertEqual(told["warnings"], ["area gone has no polygon in the areas file: it is not drawn"])
        result, picture = self.drawn("join", self.joined)
        self.assertEqual(result["drawn"], {"giants": 2, "areas_open": 1, "pins": 2, "pins_not_met": 1, "ways_tracks": 5,
                                           "ways_vias": 0, "open": 1, "open_with_both_ends": 1})
        self.assertEqual((result["giants"], result["areas_open"]), (["column", "chips"], ["loose"]))
        self.assertEqual([(pin["area"], pin["net"], pin["side"], pin["ok"]) for pin in result["pins"]],
                         [("column", "+3V3", "E", True), ("chips", "+3V3", "W", False)])
        self.assertColour(picture, result["pins"][0]["px"], self.tool.PIN_OK, said="the pin of column")
        self.assertColour(picture, result["pins"][1]["px"], self.tool.PIN_BAD, said="the pin of chips")
        # the way from the pin of `column` is white as far as the pad of C1 - and the copper beyond that pad is not
        for point in ((174.5, 107.5), (174.5, 109.0), (174.8, 110.0)):
            self.assertColour(picture, self.pixel_of(result, point), self.tool.WAY, slack=40, said=f"way at {point}")
        beyond = picture.getpixel(tuple(int(round(value)) for value in self.pixel_of(result, (175.52, 111.8))))
        self.assertLess(max(beyond), 200, f"the copper beyond the first pad is no way: {beyond}")
        for point in ((182.0, 102.0), (191.0, 110.0), (170.0, 133.0)):      # the bodies' edges
            self.assertColour(picture, self.pixel_of(result, point), self.tool.EDGE_PROVEN, slack=30, said=f"edge at {point}")
        self.assertEqual(result["said"][0], "scene joined between 2 giant ICs (column, chips)")
        self.assertEqual(result["said"][1], "1 of 2 pins met, 19 of 20 connections of the board closed, 1 open (/SENSE); "
                                            "1 area not proven: open ground")
        self.assertEqual(result["marks"][0]["said"], "/SENSE:  R1.1 - U1.7  |  placement infeasible")
        self.assertLessEqual(result["view_mm"][0], 98.0)                    # the board's outline, and the areas off it
        self.assertGreaterEqual(result["view_mm"][2], 193.0)

    def test_a_tall_board_has_its_words_beside_it(self):
        from pcbx.board import Board
        board = Board.load(self.board)
        tall = {"schema": 1, "board": "scene", "areas": [dict(areas_file()["areas"][0], polygon=[[101.0, 30.0], [108.0, 30.0],
                                                                                              [108.0, 138.0], [101.0, 138.0]])]}
        document = dict(join(), areas=join()["areas"][:1], exits=[], closure={"open": []})
        out = self.home / "out" / "tall.png"
        result = self.tool.join_picture(document, board, {"column": tall["areas"][0]}, out)
        self.assertEqual(result["size_px"][0], 1800)
        self.assertLess((result["view_mm"][2] - result["view_mm"][0]) * result["px_per_mm"], 1800 - 640)   # the panel is narrow
        self.assertEqual(result["drawn"]["giants"], 1)

    def test_a_join_needs_the_areas_file(self):
        elsewhere = self.home / "no_areas"
        elsewhere.mkdir(exist_ok=True)
        shutil.copy(self.board, elsewhere / "scene.kicad_pcb")
        document = elsewhere / "area_join.json"
        document.write_text(json.dumps(join()), encoding="utf-8")
        told, out = self.draw("join", document)
        self.assertEqual((told["ok"], told["exit_code"], told["result"]), (False, 2, None))
        self.assertEqual(told["errors"][0]["code"], "no_areas")
        self.assertFalse(out.exists())


class TestRefused(Scene):
    def refused(self, code, *arguments):
        told, out = self.draw(*arguments)
        self.assertEqual((told["ok"], told["exit_code"], told["result"]), (False, 2, None), told)
        self.assertEqual([error["code"] for error in told["errors"]], [code])
        self.assertFalse(out.exists(), "nothing is written where the picture is refused")
        self.assertFalse(out.parent.exists())
        return told["errors"][0]["message"]

    def test_what_is_refused(self):
        self.assertIn("is no file", self.refused("not_found", "area", self.run_folder / "area_nowhere.prove.json"))
        self.assertIn("has no `polygon`", self.refused("not_the_document", "area", self.joined))
        self.assertIn("has no `areas`", self.refused("not_the_document", "join", self.proven))
        self.assertIn("not a JSON document", self.refused("unreadable", "area", self.board))
        self.refused("no_board", "area", self.proven, "--board", self.run_folder / "other.kicad_pcb")
        self.refused("no_areas", "area", self.proven, "--areas", self.run_folder / "other.json")
        self.assertIn("600 to 6000", self.refused("usage", "area", self.proven, "--width", "200"))
        flat = self.home / "flat.json"
        flat.write_text(json.dumps(dict(proof("proven"), polygon=[[1.0, 1.0], [2.0, 2.0], [3.0, 3.0]])), encoding="utf-8")
        self.refused("no_polygon", "area", flat, "--board", self.board)
        nameless = self.home / "nameless.json"
        nameless.write_text(json.dumps({key: value for key, value in proof("proven").items() if key != "board"}), encoding="utf-8")
        self.assertIn("--board", self.refused("no_board", "area", nameless))

    def test_the_command_as_it_is_typed(self):
        out = self.home / "out" / "typed" / "typed.png"
        done = subprocess.run([sys.executable, str(TOOL), "area", str(self.proven), "--out", str(out)], capture_output=True,
                              text=True, encoding="utf-8", errors="replace", stdin=subprocess.DEVNULL, creationflags=NO_WINDOW)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        told = json.loads(done.stdout)                  # one JSON document, and nothing else on stdout
        self.assertEqual((told["command"], told["ok"]), ("area_pictures area", True))
        self.assertEqual(told["result"]["sha256"], sha(out))
        same, _ = self.drawn("area", self.proven)
        self.assertEqual(told["result"]["sha256"], same["sha256"])
        for arguments, code in (([], "usage"), (["area", str(self.proven)], "usage"), (["sketch", "x", "--out", "y.png"], "usage"),
                                (["area", str(self.proven), "--out", str(out.with_suffix(".jpg"))], "usage")):
            done = subprocess.run([sys.executable, str(TOOL), *arguments], capture_output=True, text=True, encoding="utf-8",
                                  errors="replace", stdin=subprocess.DEVNULL, creationflags=NO_WINDOW)
            self.assertEqual(done.returncode, 2, done.stdout + done.stderr)
            told = json.loads(done.stdout)
            self.assertEqual((told["ok"], told["result"], [error["code"] for error in told["errors"]]), (False, None, [code]))
        self.assertFalse(out.with_suffix(".jpg").exists())


class TestGeometry(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tool = load_tool()

    def test_labels_keep_their_order_and_their_pitch(self):
        placed = self.tool.spread([10.0, 11.0, 12.0, 60.0], 20.0)
        self.assertEqual(placed, sorted(placed))
        for a, b in zip(placed, placed[1:]):
            self.assertGreaterEqual(b - a, 20.0 - 1e-9)
        self.assertAlmostEqual(sum(placed[:3]) / 3.0, 11.0)                 # the three that crowd stay centred on their pins
        self.assertEqual(placed[3], 60.0)                                   # the one with room stays where its pin is
        self.assertEqual(self.tool.spread([5.0, 50.0], 20.0), [5.0, 50.0])
        mixed = self.tool.spread([30.0, 10.0, 11.0], 20.0)                  # given in any order, answered in the same
        self.assertLess(mixed[1], mixed[2])
        self.assertLess(mixed[2], mixed[0])
        self.assertEqual(self.tool.spread([], 20.0), [])
        self.assertEqual(self.tool.fit([0.0, 20.0], 10.0, 100.0), [10.0, 30.0])
        self.assertEqual(self.tool.fit([90.0, 110.0], 10.0, 100.0), [80.0, 100.0])
        self.assertEqual(self.tool.fit([0.0, 200.0], 10.0, 100.0), [-45.0, 155.0])              # longer than the room: centred

    def test_a_pin_points_away_from_the_ground(self):
        ell = self.tool.ground_of([[0.0, 0.0], [10.0, 0.0], [10.0, 4.0], [4.0, 4.0], [4.0, 10.0], [0.0, 10.0]])
        self.assertEqual(self.tool.side_of(self.tool.outward(ell, (5.0, 0.0))), "N")
        self.assertEqual(self.tool.side_of(self.tool.outward(ell, (10.0, 2.0))), "E")
        self.assertEqual(self.tool.side_of(self.tool.outward(ell, (7.0, 4.0))), "S")            # the inner corner's two edges
        self.assertEqual(self.tool.side_of(self.tool.outward(ell, (4.0, 7.0))), "E")
        self.assertEqual(self.tool.side_of(self.tool.outward(ell, (0.0, 5.0))), "W")
        holed = self.tool.ground_of([[0.0, 0.0], [10.0, 0.0], [10.0, 10.0], [0.0, 10.0]],
                                    [[[4.0, 4.0], [6.0, 4.0], [6.0, 6.0], [4.0, 6.0]]])
        self.assertEqual(self.tool.side_of(self.tool.outward(holed, (4.0, 5.0))), "E")          # into the hole: off the ground

    def test_the_ends_of_a_row_are_found(self):
        from pcbx.board import Board
        board = Board.load(FIXTURE)
        self.assertEqual(self.tool.end_point(board, "exit:F.Cu@110.778,83.29"), (110.778, 83.29))
        self.assertEqual(self.tool.end_point(board, "track end (120.45, 77.8)"), (120.45, 77.8))
        pad = self.tool.end_point(board, "Y1.2")
        self.assertAlmostEqual(pad[0], 171.25)
        self.assertAlmostEqual(pad[1], 111.0)
        self.assertIsNone(self.tool.end_point(board, "NOPE.1"))
        self.assertIsNone(self.tool.end_point(board, "Y1.99"))
        row = {"net": "/p+", "ends": ["R19.1", "track end (120.45, 77.8)"], "reason": "placement_infeasible", "hemmed_by":
               ["part:C8", "net:/QSPI_SD2", "hole"], "at": [1.0, 2.0], "layer": "F.Cu", "needed_mm": 0.45, "room_mm": 0.3041}
        self.assertEqual(self.tool.row_said(row), "/p+:  R19.1 - track end (120.45, 77.8)  |  placement infeasible  |  "
                                                  "0.30 mm where 0.45 mm are needed between part C8 and net /QSPI_SD2")
        self.assertEqual(self.tool.cut_of(row)["at"], [1.0, 2.0])           # the board job says the cut on the row itself


if __name__ == "__main__":
    unittest.main()
