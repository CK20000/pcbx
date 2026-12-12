"""
The index of a board and the selection of an area's parts (pcbx.area.select, pcbx.area.cli) - task A-101, F1-1.

  * every footprint is in exactly ONE functional block and exactly ONE sheet - on the small fixture, on the H743
    (the unplaced benchmark input: 104 of its 216 footprints carry no path of their own) and, without PCBX_QUICK,
    on the designer's board of every benchmark row;
  * the sheet of a part is the one KiCad itself names - the sheet instance of the footprint's own path: a part of
    several units on several sheets (cynthion's FPGA IC1, without PCBX_QUICK) is on the sheet of the unit its
    footprint was made from, as in KiCad's netlist and in a rule area's placement source;
  * v1's blocks stand as they are: the index only adds the parts v1 leaves out, each with its reason;
  * a selection by blocks, by sheets, by a list of references and by symbols resolves to the same part set;
  * a name that matches nothing is an error that names it;
  * `pcbx area blocks | select | define | list` print ONE JSON document on stdout and write nothing into the
    project; with the switch V2-AREA off the commands refuse (exit 2).

PCBX_QUICK=1 (run_tests.py --quick) leaves out the pass over every board.
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest
import uuid
from pathlib import Path

import yaml

from pcbx import improve
from pcbx.area import SWITCH, AreaError, Index, natural_key
from pcbx.area.select import BOARD_SHEET, LOOSE_BLOCK, MECHANICAL_BLOCK
from pcbx.board import Board
from pcbx.place.blocks import _sheet_of_footprint
from pcbx.project import Project

ROOT = Path(__file__).resolve().parent.parent.parent
TMP = ROOT / "tmp"
QUICK = os.environ.get("PCBX_QUICK") == "1"
FIXTURE = ROOT / "pcbx" / "tests" / "fixtures" / "c" / "place_small.kicad_pcb"
H743_PLACE = ROOT / "bench" / "boards" / "h743_fc" / "place" / "H743_FC.kicad_pro"
CYNTHION = ROOT / "boards" / "cynthion" / "cynthion.kicad_pro"       # a new board of v2: its FPGA has units on several sheets


def fixture_classes():
    """The hand-made classes of pcbx/tests/test_blocks.py for the small fixture: every rule once."""
    return {"nets": {"GND": {"class": "gnd"}, "+3V3": {"class": "power_rail"}, "/SIG": {"class": "high_speed"},
                     "/A": {"class": "slow_digital"}, "/B": {"class": "slow_digital"}, "/C": {"class": "analog"}},
            "parts": {"U1": {"class": "mcu", "role": "main_controller"}, "C1": {"class": "capacitor", "role": "decoupling"},
                      "C2": {"class": "capacitor", "role": "decoupling"}, "C3": {"class": "capacitor"},
                      "R1": {"class": "resistor"}, "J1": {"class": "connector", "role": "connector"},
                      "H1": {"class": "mechanical"}, "NT1": {"class": "net_tie"}, "E1": {"class": "test_point"},
                      "JP1": {"class": "jumper"}, "X1": {"class": "capacitor"}},
            "ground_nets": ["GND"], "supply_nets": ["+3V3"], "main_controller": "U1",
            "buses": {"SIGBUS": ["/SIG"], "AB": ["/A", "/B"]}, "converters": [], "half_bridges": [],
            "crystals": [], "shunts": []}


def assert_one_block_one_sheet(case, index, footprints):
    """THE property of F1-1: every footprint of the board has one entry, one block that lists it, one sheet that
    lists it - and nothing is listed twice or missing."""
    data = index.as_dict()
    keys = [part["key"] for part in data["parts"]]
    case.assertEqual(len(keys), footprints)
    case.assertEqual(len(set(keys)), footprints)
    case.assertEqual(data["footprints"], footprints)
    in_blocks = [key for block in data["blocks"] for key in block["parts"]]
    case.assertEqual(sorted(in_blocks), sorted(keys))                    # each exactly once over all blocks
    in_sheets = [key for sheet in data["sheets"] for key in sheet["parts"]]
    case.assertEqual(sorted(in_sheets), sorted(keys))                    # each exactly once over all sheets
    blocks = {block["id"]: block for block in data["blocks"]}
    sheets = {sheet["name"]: sheet for sheet in data["sheets"]}
    case.assertEqual(len(blocks), len(data["blocks"]))
    case.assertEqual(len(sheets), len(data["sheets"]))
    for part in data["parts"]:
        case.assertIn(part["key"], blocks[part["block"]]["parts"])
        case.assertIn(part["key"], sheets[part["sheet"]]["parts"])
        case.assertTrue(part["why"], part)                               # nobody is somewhere without a reason
    for block in data["blocks"]:
        case.assertTrue(block["parts"], block["id"])                     # no empty block
        if block["anchor"] is not None:
            case.assertEqual(block["parts"][0], block["anchor"])
        case.assertEqual(block["movable"] + len(block["fixed_parts"]), len(block["parts"]))
        case.assertEqual(block["sheets"], sorted({index.parts[key]["sheet"] for key in block["parts"]}))
    case.assertEqual([block["order"] for block in data["blocks"]], list(range(1, len(data["blocks"]) + 1)))
    json.dumps(data)                                                     # it is a JSON document
    return data


def assert_sheets_are_kicads(case, index) -> int:
    """THE sheet of a part is the one KiCad itself names: the sheet instance of the footprint's own path, wherever
    the schematic knows that instance (KiCad's netlist, the footprint's `sheetname` and a rule area's placement
    source go by it). -> how many footprints were asked."""
    asked = 0
    for key, entry in index.parts.items():
        fp = index.model.parts[key].fp
        if not fp.path:
            continue
        own = _sheet_of_footprint(fp)
        if own in index.sheet_names:
            asked += 1
            case.assertEqual(entry["sheet"], index.sheet_names[own], key)
    return asked


def assert_selections_agree(case, index):
    """A block, a sheet and the whole board: named by its tick or by the list of its parts - the same set."""
    for block_id, block in index.blocks.items():
        by_block = index.resolve(blocks=[block_id])
        by_parts = index.resolve(refs=block["parts"])
        case.assertEqual(by_block.parts, by_parts.parts, block_id)
        case.assertEqual(by_block.parts, sorted(block["parts"], key=natural_key))
    for sheet_name, sheet in index.sheets.items():
        if not sheet["parts"]:
            case.assertEqual(index.resolve(sheets=[sheet_name]).parts, [])
            continue
        by_sheet = index.resolve(sheets=[sheet_name])
        case.assertEqual(by_sheet.parts, index.resolve(refs=sheet["parts"]).parts, sheet_name)
        # the blocks of a sheet reach at least the sheet; cut down to the sheet's parts they are the sheet
        by_blocks = index.resolve(blocks=sheet["blocks"])
        case.assertTrue(set(by_sheet.parts) <= set(by_blocks.parts), sheet_name)
    everything = sorted(index.parts, key=natural_key)
    case.assertEqual(index.resolve(blocks=list(index.blocks)).parts, everything)
    case.assertEqual(index.resolve(sheets=list(index.sheets)).parts, everything)
    case.assertEqual(index.resolve(refs=everything).parts, everything)


class TestFixture(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.index = Index(Project.open(FIXTURE), classes=fixture_classes())

    def test_every_footprint_in_one_block_and_one_sheet(self):
        data = assert_one_block_one_sheet(self, self.index, 11)
        self.assertEqual([block["id"] for block in data["blocks"]], ["U1_mcu", "J1_conn", MECHANICAL_BLOCK])
        self.assertEqual((data["board"], data["schematic"], data["schema"]), ("place_small", False, 1))
        self.assertEqual([sheet["name"] for sheet in data["sheets"]], [BOARD_SHEET])     # no schematic, no paths

    def test_v1s_block_stands_and_the_rest_is_completed_with_a_reason(self):
        blocks = {block["id"]: block for block in self.index.as_dict()["blocks"]}
        mcu = blocks["U1_mcu"]
        # v1's block (pcbx/tests/test_blocks.py: U1, C1, C2, JP1, NT1, R1, X1) plus what follows its nets
        self.assertEqual(mcu["parts"], ["U1", "C1", "C2", "C3", "E1", "JP1", "NT1", "R1", "X1"])
        self.assertEqual((mcu["source"], mcu["kind"], mcu["anchor"], mcu["order"]), ("v1", "mcu", "U1", 1))
        self.assertEqual((mcu["added"], mcu["fixed_parts"], mcu["movable"]), (["C3", "E1"], ["C3", "E1"], 7))
        self.assertEqual(mcu["internal_nets"], ["+3V3", "/A", "/B", "/C"])
        self.assertEqual(mcu["external_nets"], ["/SIG", "GND"])
        parts = self.index.parts
        # the locked capacitor has supply and ground only: it follows them; the edge pad follows its signal
        self.assertEqual(parts["C3"]["why"], "keeps its place (locked); net +3V3 leads to U1_mcu")
        self.assertEqual(parts["E1"]["why"], "keeps its place (edge); net /B leads to U1_mcu")
        self.assertIn("capacitor on +3V3 at U1", parts["C1"]["why"])                  # v1's own reason, untouched
        # a connector that holds no movable part: v1 drops it, the index gives it its own block again
        conn = blocks["J1_conn"]
        self.assertEqual((conn["parts"], conn["kind"], conn["source"], conn["movable"]), (["J1"], "connector", "completion", 0))
        self.assertEqual(parts["J1"]["why"],
                         "keeps its place (connector); anchor of a block of its own: nothing movable belongs to it")
        self.assertEqual(blocks[MECHANICAL_BLOCK]["parts"], ["H1"])
        self.assertEqual(parts["H1"]["why"], "keeps its place (hole); no pad with a net")
        self.assertEqual((parts["H1"]["fixed"], parts["H1"]["reasons"], parts["H1"]["class"]), (True, ["hole"], "mechanical"))
        self.assertNotIn(LOOSE_BLOCK, blocks)

    def test_a_selection_resolves_to_the_same_parts_whichever_way_it_is_named(self):
        assert_selections_agree(self, self.index)
        picked = self.index.resolve(blocks=["J1_conn"], refs=["C2", "C1"], sheets=[])
        self.assertEqual(picked.parts, ["C1", "C2", "J1"])
        self.assertEqual(picked.by, {"J1": "block J1_conn", "C2": "picked", "C1": "picked"})
        self.assertEqual(picked.fixed, ["J1"])
        self.assertEqual(picked.asked["blocks"], ["J1_conn"])
        self.assertEqual(picked.as_dict()["count"], 3)
        # the first tick that names a part is the one it is listed under; nothing is counted twice
        both = self.index.resolve(blocks=["U1_mcu"], refs=["C1"], sheets=[BOARD_SHEET])
        self.assertEqual(len(both.parts), 11)
        self.assertEqual(both.by["C1"], "block U1_mcu")
        self.assertEqual(both.by["H1"], f"sheet {BOARD_SHEET}")
        by_uuid = self.index.resolve(refs=[f"uuid:{self.index.parts['R1']['uuid']}"])
        self.assertEqual(by_uuid.parts, ["R1"])
        self.assertEqual(self.index.resolve().parts, [])

    def test_a_name_that_matches_nothing_is_an_error_that_names_it(self):
        with self.assertRaises(AreaError) as caught:
            self.index.resolve(blocks=["U9_mcu", "U1_mcu"], sheets=["/Power/"], refs=["C1", "Q7"], symbols=["0000"],
                               component_classes=["fast"])
        message = str(caught.exception)
        for words in ("no block U9_mcu", "no sheet /Power/", "no part Q7", "no symbol 0000", "no component class fast"):
            self.assertIn(words, message)
        self.assertNotIn("C1", message.replace("component class", ""))

    def test_the_same_board_gives_the_same_index(self):
        again = Index(Project.open(FIXTURE), classes=fixture_classes())
        self.assertEqual(json.dumps(again.as_dict()), json.dumps(self.index.as_dict()))


class TestH743(unittest.TestCase):
    """The unplaced benchmark input of the owner's flight controller: 216 footprints, 7 sheets, 20 blocks of v1."""

    @classmethod
    def setUpClass(cls):
        cls.project = Project.open(H743_PLACE)
        cls.index = Index(cls.project)

    def test_every_footprint_in_one_block_and_one_sheet(self):
        data = assert_one_block_one_sheet(self, self.index, 216)
        self.assertTrue(data["schematic"])
        names = [sheet["name"] for sheet in data["sheets"]]
        self.assertEqual(names, ["/", "/IO/", "/MCU/", "/Memory_OSD/", "/Power/", "/Sensors/", "/USB_C/", BOARD_SHEET])
        sheets = {sheet["name"]: sheet for sheet in data["sheets"]}
        self.assertEqual(sheets[BOARD_SHEET]["parts"], ["H1", "H2", "H3", "H4"])      # the schematic does not know them
        self.assertEqual(sheets["/Power/"]["file"], "sheets/04_Power_D.kicad_sch")
        self.assertEqual(sheets["/"]["file"], "H743_FC.kicad_sch")
        # a part whose footprint carries no path is on the sheet its symbol is drawn on
        self.assertEqual(self.index.model.parts["C304"].fp.path, "")
        self.assertEqual(self.index.parts["C304"]["sheet"], "/Power/")
        # ... and every footprint that carries one is on the sheet of that path: KiCad's own answer
        self.assertGreaterEqual(assert_sheets_are_kicads(self, self.index), 100)

    def test_v1s_blocks_stand_as_they_are(self):
        v1 = self.index.v1["blocks"]
        self.assertEqual(len(v1), 20)
        self.assertEqual(list(self.index.blocks)[:20], [block["id"] for block in v1])      # v1's order of work first
        for block in v1:
            mine = self.index.blocks[block["id"]]
            self.assertEqual(mine["source"], "v1")
            self.assertEqual(sorted(set(mine["parts"]) - set(mine["added"])), sorted(block["parts"]), block["id"])
            self.assertEqual(mine["parts"][0], block["anchor"])
            for key in mine["added"]:
                self.assertNotIn(key, block["parts"])
                self.assertTrue(self.index.parts[key]["fixed"], key)       # v1 left out what its placer never moves
                self.assertIn("keeps its place (", self.index.parts[key]["why"])
        completion = [block for block in self.index.blocks.values() if block["source"] == "completion"]
        self.assertEqual([block["id"] for block in completion],
                         ["J604_conn", "J605_conn", "J607_conn", "J608_conn", "TP101_conn", MECHANICAL_BLOCK])
        self.assertEqual(self.index.blocks[MECHANICAL_BLOCK]["parts"], ["H1", "H2", "H3", "H4"])

    def test_a_selection_resolves_to_the_same_parts_whichever_way_it_is_named(self):
        assert_selections_agree(self, self.index)
        index = self.index
        power = index.resolve(sheets=["/Power/"])
        # the 48 parts the sheet draws and two capacitors the BOARD has on it: their footprints carry the path of this
        # sheet, the schematic draws them on /MCU/ and /USB_C/ - KiCad's own answer is the footprint's, and it is said
        # (three parts of this board stand so: the third is a resistor of /Memory_OSD/)
        self.assertEqual(len(power.parts), 50)
        self.assertTrue({"C116", "C402"} <= set(power.parts))
        said = [note for note in index.notes if "another sheet on the board than in the schematic" in note]
        self.assertEqual(len(said), 1, index.notes)
        self.assertTrue(said[0].startswith("3 parts "), said[0])
        for words in ("C116: /Power/ on the board, /MCU/ in the schematic", "C402: /Power/ on the board, /USB_C/ in the schematic",
                      "R403: /Memory_OSD/ on the board, /USB_C/ in the schematic"):
            self.assertIn(words, said[0])
        self.assertEqual(index.resolve(sheets=[index.sheets["/Power/"]["path"]]).parts, power.parts)   # by KiCad's path
        below = index.resolve(sheets=["/*"])
        self.assertEqual(len(below.parts), 212)                             # every sheet of the schematic: all but the holes
        # by symbols: the path KiCad writes on a footprint, the same path found in the schematic for a footprint
        # that carries none, and the symbol's uuid alone
        with_path = next(key for key in sorted(index.parts, key=natural_key) if index.model.parts[key].fp.path)
        self.assertEqual(index.resolve(symbols=[index.model.parts[with_path].fp.path]).parts, [with_path])
        places = {reference: (sheet, symbol) for (sheet, symbol), reference in index.symbols.items()}
        sheet_path, symbol_uuid = places["C304"]
        self.assertEqual(index.resolve(symbols=[f"{sheet_path}/{symbol_uuid}"]).parts, ["C304"])
        self.assertEqual(index.resolve(symbols=[symbol_uuid]).parts, ["C304"])
        mixed = index.resolve(blocks=["U301_buck"], sheets=["/USB_C/"], refs=["H1"], symbols=[symbol_uuid])
        expected = set(index.blocks["U301_buck"]["parts"]) | set(index.sheets["/USB_C/"]["parts"]) | {"H1", "C304"}
        self.assertEqual(mixed.parts, sorted(expected, key=natural_key))
        self.assertEqual(mixed.parts, index.resolve(refs=mixed.parts).parts)
        self.assertIn("H1", mixed.fixed)

    def test_the_same_board_gives_the_same_index(self):
        again = Index(Project.open(H743_PLACE))
        self.assertEqual(json.dumps(again.as_dict()), json.dumps(self.index.as_dict()))


@unittest.skipIf(QUICK, "PCBX_QUICK: the pass over every board is left out")
class TestEveryBoard(unittest.TestCase):
    def test_every_footprint_in_one_block_and_one_sheet_on_the_designers_boards(self):
        rows = json.loads((ROOT / "bench" / "manifest.json").read_text(encoding="utf-8"))["rows"]
        references = {}
        for row in rows:
            if row.get("reference"):
                references.setdefault(row["board"], row["reference"])
        self.assertGreaterEqual(len(references), 20)
        for name, reference in sorted(references.items()):
            with self.subTest(board=name):
                project = Project.open(ROOT / reference)
                index = Index(project)
                assert_one_block_one_sheet(self, index, len(project.board().footprints))
                assert_selections_agree(self, index)
                assert_sheets_are_kicads(self, index)


@unittest.skipIf(QUICK, "PCBX_QUICK: the large board is left out")
@unittest.skipUnless(CYNTHION.is_file(), "the board cynthion is not in this tree")
class TestAPartOfSeveralUnits(unittest.TestCase):
    """cynthion: the FPGA IC1 is drawn as units on several sheets. Its footprint was made from the unit on
    '/FPGA Banks 0 and 1/': KiCad's netlist, the footprint's own `sheetname` and a rule area's placement source name
    that sheet - and so does the index (the CHECKER's finding on task A-101: the sheet of the unit drawn first in
    the files was named instead)."""

    def test_the_sheet_is_the_one_of_the_footprints_own_path(self):
        index = Index(Project.open(CYNTHION))
        self.assertEqual(index.parts["IC1"]["sheet"], "/FPGA Banks 0 and 1/")
        self.assertIn("IC1", index.sheets["/FPGA Banks 0 and 1/"]["parts"])
        self.assertEqual(index.model.parts["IC1"].fp.sheetname.strip("/"), "FPGA Banks 0 and 1")
        self.assertGreater(len({sheet for _unit, sheet in index.units["IC1"]}), 1)       # its units: several sheets
        self.assertGreater(assert_sheets_are_kicads(self, index), 0)
        assert_one_block_one_sheet(self, index, len(index.model.parts))
        # a selection by that sheet holds IC1; one by another sheet of its units does not
        self.assertIn("IC1", index.resolve(sheets=["/FPGA Banks 0 and 1/"]).parts)
        others = sorted({index.sheet_names[sheet] for _unit, sheet in index.units["IC1"]} - {"/FPGA Banks 0 and 1/"})
        for name in others:
            self.assertNotIn("IC1", index.resolve(sheets=[name]).parts, name)


class TestCommands(unittest.TestCase):
    """`python -m pcbx.area ...` as a process of its own, hidden, stdin closed."""

    @classmethod
    def setUpClass(cls):
        TMP.mkdir(parents=True, exist_ok=True)
        cls.folder = tempfile.TemporaryDirectory(dir=TMP)
        # an improvements file whose `kept` does not name the switch: 'off' also once the tree keeps it
        source = Path(os.environ[improve.ENV_FILE]) if os.environ.get(improve.ENV_FILE) else improve.FILE
        raw = (yaml.safe_load(source.read_text(encoding="utf-8")) or {}) if source.is_file() else {}
        raw["kept"] = [name for name in raw.get("kept") or [] if str(name) != SWITCH]
        cls.off_file = Path(cls.folder.name) / f"improvements_without_{uuid.uuid4().hex[:8]}.yaml"
        cls.off_file.write_text(yaml.safe_dump(raw), encoding="utf-8")

    @classmethod
    def tearDownClass(cls):
        cls.folder.cleanup()

    def run_area(self, *arguments, on=True):
        environment = dict(os.environ)
        tried = [name.strip() for name in environment.get(improve.ENV_TRY, "").split(",")
                 if name.strip() and name.strip() != SWITCH]
        if on:
            tried.append(SWITCH)
        else:
            environment[improve.ENV_FILE] = str(self.off_file)
        environment.pop(improve.ENV_TRY, None)
        if tried:
            environment[improve.ENV_TRY] = ",".join(tried)
        done = subprocess.run([sys.executable, "-m", "pcbx.area", *map(str, arguments)], cwd=str(ROOT), env=environment,
                              capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=600,
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        document = json.loads(done.stdout)                 # ONE JSON document, and nothing else, on stdout
        self.assertEqual(list(document), ["ok", "command", "version", "exit_code", "result", "warnings", "errors"])
        self.assertEqual((document["exit_code"], document["ok"]), (done.returncode, done.returncode == 0))
        return done.returncode, document

    def test_blocks_prints_one_json_document(self):
        code, document = self.run_area("blocks", FIXTURE.with_suffix(".kicad_pro"))
        self.assertEqual((code, document["ok"], document["command"], document["errors"]), (0, True, "area blocks", []))
        result = document["result"]
        self.assertEqual(result["footprints"], 11)
        self.assertEqual(sorted(part["key"] for part in result["parts"]),
                         sorted(["C1", "C2", "C3", "E1", "H1", "J1", "JP1", "NT1", "R1", "U1", "X1"]))
        self.assertEqual(sum(len(block["parts"]) for block in result["blocks"]), 11)
        self.assertEqual(sum(len(sheet["parts"]) for sheet in result["sheets"]), 11)

    def test_select_and_what_cannot_be_used(self):
        code, document = self.run_area("select", FIXTURE, "--refs", "C2,C1", "--sheets", BOARD_SHEET)
        self.assertEqual((code, document["ok"], document["result"]["count"]), (0, True, 11))
        self.assertEqual(document["result"]["by"]["C1"], f"sheet {BOARD_SHEET}")
        code, document = self.run_area("select", FIXTURE, "--blocks", "nowhere", "--refs", "C1")
        self.assertEqual((code, document["ok"], document["result"]), (2, False, None))
        self.assertEqual(document["errors"][0]["code"], "input")
        self.assertIn("no block nowhere", document["errors"][0]["message"])
        code, document = self.run_area("blocks", Path(self.folder.name) / "no_such_board.kicad_pcb")
        self.assertEqual((code, document["ok"], document["errors"][0]["code"]), (2, False, "input"))

    def test_define_writes_the_area_file_and_nothing_into_the_project(self):
        before = sorted(path.name for path in FIXTURE.parent.iterdir())
        x0, y0, x1, y1 = Board.load(FIXTURE).outline.bounds
        corners = f"{x0 + 1},{y0 + 1} {x1 - 1},{y0 + 1} {x1 - 1},{y1 - 1} {x0 + 1},{y1 - 1}"
        areas = Path(self.folder.name) / "small.pcbx_areas.json"
        code, document = self.run_area("define", FIXTURE, "--id", "a1", "--polygon", corners, "--layers", "F.Cu,B.Cu",
                                       "--refs", "C2,C1,J1", "--name", "first", "--areas", areas)
        self.assertEqual((code, document["ok"]), (0, True), document["errors"])
        area = document["result"]["area"]
        self.assertEqual((area["id"], area["parts"], area["layers"], area["sides"]), ("a1", ["C1", "C2", "J1"], ["F.Cu", "B.Cu"], ["F", "B"]))
        self.assertEqual(area["selection"]["refs"], ["C2", "C1", "J1"])
        self.assertEqual(document["result"]["fixed"], ["J1"])
        self.assertTrue(areas.is_file())
        # a second area that takes a part of the first: refused, and the file stays as it was
        kept = areas.read_bytes()
        code, document = self.run_area("define", FIXTURE, "--id", "a2", "--polygon", "500,500 510,500 510,510",
                                       "--layers", "F.Cu", "--refs", "C1", "--areas", areas)
        self.assertEqual((code, document["ok"]), (2, False))
        self.assertIn("part C1 is in area a1 and in area a2", document["errors"][0]["message"])
        self.assertIn("lies outside the board", document["errors"][0]["message"])
        self.assertEqual(areas.read_bytes(), kept)
        code, document = self.run_area("list", FIXTURE, "--areas", areas)
        self.assertEqual((code, document["ok"]), (0, True))
        self.assertEqual([one["id"] for one in document["result"]["areas"]], ["a1"])
        self.assertEqual((document["result"]["rule_areas"], document["result"]["problems"]), ([], []))
        self.assertEqual(sorted(path.name for path in FIXTURE.parent.iterdir()), before)     # the project is untouched

    def test_with_the_switch_off_the_commands_refuse(self):
        code, document = self.run_area("blocks", FIXTURE, on=False)
        self.assertEqual((code, document["ok"], document["result"]), (2, False, None))
        self.assertEqual((document["errors"][0]["code"], document["errors"][0]["switch"]), ("input", SWITCH))
        self.assertIn(SWITCH, document["errors"][0]["message"])


if __name__ == "__main__":
    unittest.main()
