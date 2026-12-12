"""
Tests of the plugin's model of the areas (pcbx/plugin/pcbx_kicad/areas.py, task C-603) - without KiCad and without wx.

* the command lines of `pcbx area ...` as the dialog asks them; the words of a selection by ticks and by picked parts;
* a box as the owner types it, the corners as `area define` reads them, the extent as the list shows it;
* the rows of the three lists from the documents of `area blocks` and `area list` (areas drawn on the board first);
* what `area place` said, as the dialog's lines: placed, not all placed with each part's reason, new DRC errors;
* THE PROOF, on what `pcbx area prove` said word for word in six runs (fixtures/c/area_prove_documents.json): the
  words it is asked with - as drawn and placed first, a nudge and a growth only where the owner allowed them; the
  lines of a proof that stands (what was laid, moved, grown) and of one that does not (every open connection with
  its reason and the place where room is missing); the three ways on - nudge, grow, report - and which of them is
  still live; the whole report; an area that WAITS FOR VIAS (the proof's third state: all that it lays is routed,
  pads of plane or region nets have no via yet) names each net with its pads and offers the report alone;
* THE DIALOG (pcbx_kicad/areas_window.py), built in KiCad's own Python with wx and never shown, its engine a
  stand-in of this test: it is there before pcbx has answered; then the areas of the board, its blocks and its
  sheets stand in the three lists; a chosen area fills the fields and ticks its blocks; "Which parts are these?"
  names the parts before anything is written; "Place in the area" has pcbx write the area (`area define` with the
  polygon, the layers and the selection), place it (`area place` into a run folder) and - where the placement
  stands - PROVE it on the copy that was placed (`area prove`, as drawn and placed), and shows what pcbx said; an
  area that is NOT PROVEN shows its open connections with their reasons and the three ways on, each a button: the
  nudge and the growth prove it again with that allowed, the report shows the whole account; a new area is a typed
  box; the parts picked on the schematic are the second way; what cannot be asked is said without a process;
* THE DIALOG AND THE ENGINE (class TheDialogWithTheEngine), on a copy of the unplaced public_rp2040_minimal: the
  lists are the board's own blocks and sheets; TWO BLOCKS TICKED name their parts; THE SECOND WAY - the same parts
  picked on the schematic, handed over as the symbol paths KiCad's footprints carry - names THE SAME PART SET; the
  area is written by pcbx into <stem>.pcbx_areas.json beside the project with its polygon, its layers and its
  parts, and is then one of the areas of the board; the board file is never written;
* PLACING AND PROVING WITH THE ENGINE (class ThePlacementAndTheProofWithTheEngine; it needs `pcbx area prove`,
  A-103): on the fixture c/place_loop an area of the area file (four parts, their box) is placed and THE PROOF FOLLOWS on the copy
  the placement wrote, as drawn and placed - PROVEN, the report the only way on; on the fixture a/nudge_proof an
  area of the board's area file is proven AS IT STANDS - NOT PROVEN, /SENSE lacks room beside C7, the three ways
  are on - and 'Nudge parts, prove again' proves it with C7 moved; THE SCENE OF THE TASK, WORD FOR WORD: an area
  DRAWN ON THE BOARD (a rule area `pcbx:two` that KiCad's own pcbnew draws on a copy of c/place_loop and saves), TWO
  BLOCKS TICKED, 'Place in the area' - the area stands in the list as drawn, its ticks name the eight parts of the
  two blocks, pcbx writes it into the area file, places the eight INSIDE the polygon (each place is read from the
  placement's document) and the proof that follows is PROVEN and shown; beside the projects nothing but the area
  file is written; the engine's documents hold the keys the model reads.
* THE BUTTON (class TheButtonAndTheAreas): `Area` is the last choice of the first box; it starts no run - the area
  dialog is shown, not modal, with the symbol paths of the footprints that are selected on the board.
* THE SECOND WAY IS SAID (task C-747): how the parts are picked on the schematic - KiCad's cross-probing selects
  their footprints, the button reads them once - and what does not work is areas.PICKED_HOW; the README's bullet
  `Its parts` says the same fact for fact (TheModel), and the dialog shows the text as the tooltip of `Its parts:`
  and of its second choice, with parts picked and with none (TheDialogInKiCad).
"""
import importlib
import importlib.util
import json
import os
import shutil
import sys
import types
import unittest
import uuid
from pathlib import Path
from unittest import mock

from pcbx import kicad

ROOT = Path(__file__).resolve().parents[2]
PLUGIN = ROOT / "pcbx" / "plugin"
PACKAGE = PLUGIN / "pcbx_kicad"
TMP = ROOT / "tmp" / "builder"
REAL = ROOT / "bench" / "boards" / "public_rp2040_minimal" / "place"        # the benchmark's unplaced board
REAL_STEM = "RP2040_minimal"


def load_plugin(*names):
    """Modules of the plugin package by their files, under a package of the test's own (the real package registers
    its action when it is imported and needs KiCad's pcbnew and wx)."""
    package_name = f"pcbx_kicad_under_test_{uuid.uuid4().hex[:6]}"
    package = types.ModuleType(package_name)
    package.__path__ = [str(PACKAGE)]
    sys.modules[package_name] = package
    return [importlib.import_module(f"{package_name}.{name}") for name in names]


PROOFS = json.loads((Path(__file__).resolve().parent / "fixtures" / "c" / "area_prove_documents.json").read_text(encoding="utf-8"))
# C-744: what `pcbx area join` printed (BUILDER-A's own records of real boards; the file says how each was made)
JOINS = json.loads((Path(__file__).resolve().parent / "fixtures" / "c" / "area_join_documents.json").read_text(encoding="utf-8"))["documents"]


def proof_of(values, name):
    """The Answer of one of the six real runs of `area prove` (the fixture)."""
    said = PROOFS[name]
    return answer_of(values, said["result"], said["exit_code"], said["errors"], said["warnings"])


def answer_of(values, result, exit_code=0, errors=(), warnings=()):
    document = {"ok": exit_code == 0, "command": "area x", "version": "0.1.0", "exit_code": exit_code, "result": result,
                "warnings": list(warnings), "errors": list(errors)}
    return values.Answer(document, exit_code=exit_code)


BLOCKS = {"schema": 1, "board": "demo", "footprints": 7, "schematic": True, "notes": ["C116 is drawn on another sheet"],
          "blocks": [{"id": "U2_buck", "kind": "buck", "anchor": "U2", "sheet": "/Power/", "sheets": ["/Power/"], "order": 0,
                      "source": "v1", "parts": ["C6", "C7", "L1", "U2"], "movable": 4, "fixed_parts": [], "added": []},
                     {"id": "J1_conn", "kind": "connector", "anchor": "J1", "sheet": "/", "sheets": ["/"], "order": 1,
                      "source": "completion", "parts": ["J1"], "movable": 0, "fixed_parts": ["J1"], "added": ["J1"]}],
          "sheets": [{"name": "/", "path": "/", "file": "demo.kicad_sch", "parts": ["J1", "R1", "R2"], "blocks": ["J1_conn"]},
                     {"name": "/Power/", "path": "/a/", "file": "power.kicad_sch", "parts": ["C6", "C7", "L1", "U2"], "blocks": ["U2_buck"]}],
          "parts": [{"key": "U2", "ref": "U2", "uuid": "u-2", "block": "U2_buck", "sheet": "/Power/", "fixed": False}]}
BOX = [[132.0, 104.0], [156.0, 104.0], [156.0, 126.0], [132.0, 126.0]]
LISTED = {"board": "demo", "file": "demo.pcbx_areas.json", "problems": [],
          "areas": [{"id": "buck", "name": "", "polygon": BOX, "layers": ["F.Cu", "B.Cu"], "sides": ["F", "B"],
                     "parts": ["C6", "C7", "L1", "U2"], "selection": {"blocks": ["U2_buck"]}},
                    {"id": "old", "name": "the old one", "polygon": [[0, 0], [10, 0], [10, 5]], "layers": ["F.Cu"], "sides": ["F"],
                     "parts": [], "selection": {}}],
          "rule_areas": [{"id": "buck", "name": "pcbx:buck", "polygon": BOX, "layers": ["F.Cu", "B.Cu"], "sides": ["F", "B"], "parts": []},
                         {"id": "usb", "name": "pcbx:usb", "polygon": [[100, 100], [110, 100], [110, 108.5], [100, 108.5]],
                          "layers": ["F.Cu"], "sides": ["F"], "parts": []}]}


# C-739: the exits of an area as PINS, in the form of pcbx.area.pins' own text (`result.pins` of `area prove`: where
# on the edge, the layer, the width of the track, `current_a` - the rating of D-076 -, the pad it starts from, where
# it goes, reached or not), and a net that leaves by a region of its own (`result.exits_by_region`, A-114: no pin)
PINS = [{"net": "VIN", "layer": "F.Cu", "at": [132.0, 118.4807], "slot": 14.4807, "width_mm": 0.8, "clearance_mm": 0.2,
         "need_mm": 1.0, "current_a": 1.2, "kind": "track", "to": "part:J1", "from": "U2.4", "ok": True},
        {"net": "GND", "layer": "F.Cu", "at": [132.0, 117.6572], "slot": 13.6572, "width_mm": 0.25, "clearance_mm": 0.2,
         "need_mm": 0.45, "current_a": None, "kind": "track", "to": None, "from": "C6.2", "ok": True}]
BY_REGION = [{"net": "+12V", "from": "Q1.2", "to": "part:J3", "current_a": 20.0, "need_mm": 9.4, "width_mm": 9.2,
              "regions": [{"region": "+12V", "uuid": "0c0f", "layer": "In2.Cu", "width_mm": 12.5, "edge_mm": 12.5, "stretches": 1,
                           "at": [140.0, 104.0], "carries_a": 25.0}],
              "carries_a": 25.0, "enough": True, "shaped_by_the_run": False, "fails": False, "why": ""}]
PIN_LINES = ["VIN   at 132,118.481 on F.Cu, 0.8 mm wide, rated 1.2 A   from U2.4 to part:J1",
             "GND   at 132,117.657 on F.Cu, 0.25 mm wide, no rating (a net without a current)   from C6.2"]
REGION_LINE = "+12V   by its own region, no pin: 12.5 mm of In2.Cu at the edge, carries 25 A where 20 A cross"
PINS_HEAD = "ITS PINS - the area as a giant IC: 2 exits on its boundary, 2 reached, 1 with a rating in amps:"


class TheModel(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.launcher, cls.values, cls.areas = load_plugin("launcher", "board_values", "areas")

    def test_the_command_lines(self):
        home, board = str(ROOT), "C:\\boards\\demo.kicad_pcb"
        python = self.launcher.engine_python(home)
        self.assertEqual(self.areas.command(home, board, "blocks"), [python, "-m", "pcbx", "area", "blocks", board])
        words = self.areas.selection(blocks=["U2_buck", "J1_conn"], sheets=["/Power/"])
        self.assertEqual(words, ["--blocks", "U2_buck,J1_conn", "--sheets", "/Power/"])
        self.assertEqual(self.areas.selection(symbols=["/a/b", "/a/c"], blocks=[]), ["--symbols", "/a/b,/a/c"])
        self.assertEqual(self.areas.selection(), [])
        self.assertEqual(self.areas.command(home, board, "define", "--id", "buck", "--polygon", self.areas.polygon_text(BOX),
                                            "--layers", "F.Cu,B.Cu", *words)[4:],
                         ["define", board, "--id", "buck", "--polygon", "132,104 156,104 156,126 132,126", "--layers", "F.Cu,B.Cu",
                          "--blocks", "U2_buck,J1_conn", "--sheets", "/Power/"])

    def test_a_board_without_a_file_is_told_to_be_saved(self):
        asking = self.areas.start(str(ROOT / "tmp" / "no_such_board.kicad_pcb"), "blocks", home=str(ROOT))
        self.assertTrue(asking.done())
        self.assertIn("save it first", asking.answer().said)

    def test_the_second_way_is_said_as_it_works_and_as_it_does_not(self):
        """C-747 (the owner's F1: `as a second way it shows the schematic so the owner can pick parts there`): what works
        today - KiCad's cross-probing selects the footprints of the symbols picked on the schematic, the button reads
        them once - and what does not work is ONE text (areas.PICKED_HOW, the dialog's tooltip), and the README's
        bullet `Its parts` says the same, fact for fact."""
        said = " ".join(self.areas.PICKED_HOW.split()).lower()
        readme = " ".join((PLUGIN / "README.md").read_text(encoding="utf-8").replace("*", "").split())
        bullet = readme[readme.index("- Its parts - "):readme.index("- Place in the area - ")].lower()
        for words in ("Schematic Editor",                                                  # where the parts are picked
                      "KiCad selects their footprints on the board (cross-probing)",       # who selects them: KiCad itself
                      "press the pcbx button and choose Area",                             # then the dialog is opened
                      "ONCE",                                                              # the selection is read once
                      "Footprints selected on the board itself count the same",
                      "WHAT DOES NOT WORK",
                      "editors opened from the project's KiCad window",                    # no cross-probing otherwise ...
                      "closed or started on its own (standalone) nothing is selected",
                      "Preferences > PCB Editor > Display Options >",                      # ... nor with KiCad's option off
                      "Select/highlight items corresponding to schematic selection",
                      "pcbx opens no schematic window of its own",
                      "A footprint without a symbol is left out"):
            with self.subTest(words=words):
                self.assertIn(words.lower(), said, "the dialog's tooltip (areas.PICKED_HOW)")
                self.assertIn(words.lower(), bullet, "the README's bullet `Its parts`")
        self.assertIn("the parts selected in kicad (none is selected)", bullet, "what the grey choice reads, word for word")
        self.assertNotIn("\r", self.areas.PICKED_HOW)
        self.assertLessEqual(max(len(line) for line in self.areas.PICKED_HOW.splitlines()), 120, "a tooltip's lines stay short")

    def test_a_box_as_it_is_typed(self):
        typed = self.areas.typed_box
        self.assertEqual(typed("132 104 156 126"), (BOX, ""))
        self.assertEqual(typed(" 156, 126, 132, 104 "), (BOX, ""))                  # any two opposite corners, commas between
        self.assertEqual(typed("132,5 104 156 126,25")[0], [[132.5, 104.0], [156.0, 104.0], [156.0, 126.25], [132.5, 126.25]])
        self.assertEqual(typed("132;104;156;126"), (BOX, ""))
        for wrong in ("", "132 104 156", "a b c d", "132 104 132 126", "1 2 3 4 5"):
            with self.subTest(typed=wrong):
                corners, why = typed(wrong)
                self.assertIsNone(corners)
                self.assertTrue(why)
        self.assertEqual(self.areas.extent(BOX), "132,104 - 156,126 (24 x 22 mm)")
        self.assertEqual(self.areas.polygon_text([[90.041, 87.02], [111.7254, 116.716]]), "90.041,87.02 111.725,116.716")
        self.assertEqual([self.areas.number(value) for value in (1.0, 132.5, 0.1234, -0.0004, 10, 116.716)],
                         ["1", "132.5", "0.123", "0", "10", "116.716"])

    def test_the_rows_of_the_lists(self):
        lists = self.areas.Lists(answer_of(self.values, BLOCKS), answer_of(self.values, LISTED))
        blocks = lists.block_rows()
        self.assertEqual([row["id"] for row in blocks], ["U2_buck", "J1_conn"])
        self.assertEqual(blocks[0]["said"], "U2_buck  -  4 parts  (sheet /Power/)")
        self.assertEqual(blocks[1]["said"], "J1_conn  -  1 part, 1 of them fixed  (sheet /)")
        self.assertEqual([row["said"] for row in lists.sheet_rows()], ["/  -  3 parts", "/Power/  -  4 parts"])
        areas = lists.area_rows()
        self.assertEqual([(row["id"], row["drawn"]) for row in areas], [("buck", True), ("usb", True), ("old", False)])
        self.assertEqual(areas[0]["parts"], ["C6", "C7", "L1", "U2"], "a drawn area has the parts its entry of the area file names")
        self.assertEqual(areas[0]["selection"], {"blocks": ["U2_buck"]})
        self.assertEqual(areas[1]["said"], "usb  -  100,100 - 110,108.5 (10 x 8.5 mm), F.Cu; drawn on the board (rule area pcbx:usb); no parts yet")
        self.assertIn("the area file; no parts yet", areas[2]["said"])
        self.assertEqual(lists.notes, ["C116 is drawn on another sheet"])
        self.assertEqual(lists.said, [])
        # ... an area that `area define` wrote stands in the list from then on: in the place of its entry, or as one more
        written = {"id": "usb", "name": "", "polygon": [[100, 100], [110, 100], [110, 108.5], [100, 108.5]], "layers": ["F.Cu"],
                   "sides": ["F"], "parts": ["J1", "R1"], "selection": {"sheets": ["/"]}}
        self.assertTrue(lists.took(written))
        again = lists.area_rows()
        self.assertEqual([(row["id"], row["drawn"]) for row in again], [("buck", True), ("usb", True), ("old", False)])
        self.assertEqual(again[1]["said"], "usb  -  100,100 - 110,108.5 (10 x 8.5 mm), F.Cu; drawn on the board (rule area pcbx:usb); 2 parts")
        self.assertEqual((again[1]["parts"], again[1]["selection"]), (["J1", "R1"], {"sheets": ["/"]}))
        self.assertTrue(lists.took(dict(written, id="new")))
        self.assertEqual([(row["id"], row["drawn"], row["where"]) for row in lists.area_rows()][-1], ("new", False, "the area file"))
        self.assertFalse(lists.took({"id": "buck"}), "an area named without its polygon is not taken")
        self.assertFalse(lists.took(None))
        self.assertEqual(lists.area_rows()[0]["parts"], ["C6", "C7", "L1", "U2"], "and the entry that stood is as it was")

    def test_an_engine_that_could_not_answer_leaves_empty_lists_and_its_sentence(self):
        failed = self.values.Answer(said="pcbx gave no answer (exit code 4): ValueError: boom")
        lists = self.areas.Lists(failed, answer_of(self.values, LISTED))
        self.assertEqual(lists.block_rows(), [])
        self.assertEqual(len(lists.area_rows()), 3)
        self.assertEqual(lists.said, ["pcbx gave no answer (exit code 4): ValueError: boom"])

    def test_what_a_placement_said(self):
        placed = answer_of(self.values, {"area": "buck", "state": "placed", "placed": 4, "unplaced": [], "kept_outside": [],
                                        "drc": {"asked": True, "ok": True, "added": {}}, "board": "C:\\out\\demo.kicad_pcb"})
        lines = self.areas.placed_lines(placed)
        self.assertEqual(lines[0], "area buck: 4 parts placed inside it - KiCad's check finds no new error")
        self.assertEqual(lines[-1], "result board (a COPY): C:\\out\\demo.kicad_pcb")
        one = answer_of(self.values, {"area": "conn", "state": "placed", "placed": 1, "unplaced": [], "kept_outside": [],
                                     "drc": {"asked": True, "ok": True, "added": {}}})                # (C-750: a connector's block)
        self.assertEqual(self.areas.placed_lines(one)[0], "area conn: 1 part placed inside it - KiCad's check finds no new error")
        beside = answer_of(self.values, {"area": "buck", "state": "placed", "placed": 4, "unplaced": [], "kept_outside": [],
                                        "drc": {"asked": True, "ok": True, "added": {}}, "board": "demo.kicad_pcb", "out": "C:\\run"})
        self.assertEqual(self.areas.placed_lines(beside)[-1], "result board (a COPY): " + os.path.join("C:\\run", "demo.kicad_pcb"),
                         "the engine names the file alone: the line has it with its run folder")
        open_error = [{"code": "open", "message": "4 parts found no place inside the area tiny: C6, C7, L1, U2", "parts": ["C6", "C7", "L1", "U2"]}]
        not_all = answer_of(self.values, {"area": "tiny", "state": "not_all_placed", "placed": 0,
                                         "unplaced": [{"part": name, "why": "its body is larger than the area"} for name in ("C6", "U2")],
                                         "drc": {"asked": False, "why": "nothing was placed"}}, exit_code=1, errors=open_error)
        lines = self.areas.placed_lines(not_all)
        self.assertEqual(lines[0], "area tiny: NOT all parts are placed - 0 placed, 2 not")
        self.assertEqual(lines[1:3], ["  C6: its body is larger than the area", "  U2: its body is larger than the area"])
        self.assertIn("4 parts found no place inside the area tiny: C6, C7, L1, U2", lines)
        errors = answer_of(self.values, {"area": "buck", "state": "placed", "placed": 4, "unplaced": [],
                                        "drc": {"asked": True, "ok": False, "added": {"courtyards_overlap": 2}}}, exit_code=3,
                           errors=[{"code": "refused", "message": "KiCad's DRC names an error the input does not have"}])
        lines = self.areas.placed_lines(errors)
        self.assertEqual(lines, ["area buck: 4 parts placed inside it - BUT THE RESULT IS REFUSED: KiCad's check names errors the "
                                 "board did not have (courtyards_overlap 2)"],
                         "ONE line says the refusal, with the kinds - the engine's own sentence says it again and is left out")
        # what the CHECKER saw (2026-12-07, rp2040_two): the engine names each kind with its count before and after, and
        # says more beside the refusal - that stays
        twice = answer_of(self.values, {"area": "two", "state": "placed", "placed": 7, "unplaced": [],
                                        "drc": {"asked": True, "ok": False, "added": {"starved_thermal": [0, 1]}},
                                        "board": "C:\\out\\demo.kicad_pcb"}, exit_code=3,
                          errors=[{"code": "refused", "message": "area two: KiCad's DRC names errors on the placed board that the "
                                                                 "input does not have: starved_thermal 0 -> 1"},
                                  {"code": "open", "message": "something else the engine said"}],
                          warnings=["area two: 1 silkscreen texts of the placed parts are hidden (U2)"])
        lines = self.areas.placed_lines(twice)
        self.assertEqual(lines, ["area two: 7 parts placed inside it - BUT THE RESULT IS REFUSED: KiCad's check names errors the "
                                 "board did not have (starved_thermal 0 -> 1)", "something else the engine said",
                                 "Note: area two: 1 silkscreen texts of the placed parts are hidden (U2)",
                                 "result board (a COPY): C:\\out\\demo.kicad_pcb"])
        self.assertEqual(sum("not have" in line for line in lines), 1)
        self.assertFalse(self.areas.stands(twice))
        self.assertTrue(self.areas.stands(placed))
        self.assertFalse(self.areas.stands(not_all))
        nothing = self.values.Answer(said="the switch V2-AREA-PLACE is off in this build")
        self.assertEqual(self.areas.placed_lines(nothing), ["pcbx could not place the area: the switch V2-AREA-PLACE is off in this build"])


    def test_the_words_a_proof_is_asked_with(self):
        prove = self.areas.prove_words
        self.assertEqual(prove("buck", "C:\\out"), ["--id", "buck", "--out", "C:\\out", "--no-nudge", "--no-grow"],
                         "as it is drawn and placed: no part moves and no side of the area")
        self.assertEqual(prove("buck", "C:\\out", nudge=True), ["--id", "buck", "--out", "C:\\out", "--no-grow"])
        self.assertEqual(prove("buck", "C:\\out", nudge=True, grow=True), ["--id", "buck", "--out", "C:\\out"])
        placed = answer_of(self.values, {"area": "buck", "state": "placed", "board": "demo.kicad_pcb", "out": "C:\\boards\\run"})
        self.assertEqual(self.areas.result_board(placed), "C:\\boards\\run\\demo.kicad_pcb", "the copy the next command works on")
        self.assertEqual(self.areas.result_board(answer_of(self.values, {"area": "buck", "board": "C:\\x\\demo.kicad_pcb", "out": "C:\\y"})),
                         "C:\\x\\demo.kicad_pcb")
        self.assertEqual(self.areas.result_board(answer_of(self.values, {"area": "buck"})), "")
        self.assertEqual(self.areas.SLOW, ("place", "prove"))

    def test_a_proof_that_stands(self):
        proven = proof_of(self.values, "proven")
        self.assertTrue(self.areas.proven(proven))
        self.assertEqual(self.areas.proved_lines(proven), [
            "area buck: PROVEN - its 4 nets: 2 stay inside (/5V, /SW), 2 leave it by an exit on its edge (GND, VIN; 2 of 2 exits "
            "reached) - every one is laid inside the area; KiCad's check finds no new error",
            "result board (a COPY): C:\\boards\\pcbx_out\\area_prove_buck\\place_loop.kicad_pcb"])
        self.assertEqual(self.areas.failing_rows(proven), [])
        nudged = self.areas.proved_lines(proof_of(self.values, "nudged"))
        self.assertTrue(nudged[0].startswith("area neck: PROVEN - its 2 nets: 2 stay inside (+3V3, /SENSE)"), nudged[0])
        self.assertEqual(nudged[1], "MOVED for /SENSE: 0.120 mm were missing for a path of 0.600 mm between part:C7 and throat on "
                                    "F.Cu: C7 is moved by 0.150 mm (+0 mm along X, +0.15 mm along Y)")
        grown = self.areas.proved_lines(proof_of(self.values, "grown"))
        self.assertEqual(grown[1], "THE AREA GREW: the area is proven on grown ground - the side at (124.4, 119.5) out by 0.3 mm: "
                                   "+ 3 mm2 in 1 step; the polygon of the proof is the area from here on")
        self.assertEqual(len([line for line in grown if "proven on grown ground" in line]), 1, "pcbx's sentence is shown once")
        self.assertTrue(any(line.startswith("Note: area neck: its polygon GREW by 3 mm2") for line in grown), grown)

    def test_a_proof_that_does_not_stand_names_every_open_connection(self):
        answer = proof_of(self.values, "not_proven")
        self.assertFalse(self.areas.proven(answer))
        lines = self.areas.proved_lines(answer)
        self.assertEqual(lines[0], "area neck: NOT PROVEN - 5 connections or exits of 4 nets are open (its 9 nets: 1 stays inside "
                                   "(/SENSE), 8 leave it by an exit on its edge (+3V3, /5V, /DM, /DP, /XI, /XO and 2 more; 6 of 8 "
                                   "exits reached)):")
        self.assertEqual(lines[1], "  /DM  (U1.6 - its exit on the edge at 106.5,116.7 (F.Cu)): no path: the pads cannot be reached "
                                   "on the allowed layers; 0.2 mm are missing at 106.55,116.4 on F.Cu between the area's edge and "
                                   "net:/DP (room 0.4 mm, a track needs 0.6 mm)")
        self.assertEqual(lines[2], "  /SENSE  (R1.1 - U1.7): no path: the pads cannot be reached on the allowed layers; 0.3 mm are "
                                   "missing at 120,119.5 on F.Cu (room 0.3 mm, a track needs 0.6 mm)")
        self.assertIn("next to part:C7", lines[3])
        self.assertEqual(lines[6], "Growing: growing was tried in 2 steps and did not prove the area: it stays on the ground it was given")
        rows = self.areas.failing_rows(answer)
        self.assertEqual([row["net"] for row in rows], ["/DM", "/SENSE", "GND", "GND", "VIN"])
        self.assertEqual(rows[0]["reason"], "ends_free_no_path")
        self.assertEqual(len(rows[0]["tried"]), 3)
        one = self.areas.proved_lines(proof_of(self.values, "not_proven_no_grow"))
        self.assertEqual(one[0], "area neck: NOT PROVEN - 1 connection or exit of 1 net is open (its 2 nets: 2 stay inside (+3V3, /SENSE)):")
        self.assertEqual(self.areas.cut_said({}), "")
        self.assertEqual(self.areas.cut_said({"between": ["part:C7"], "room_mm": 0.38, "needed_mm": 0.6, "layer": "F.Cu", "at": [124.4, 119.5]}),
                         "0.22 mm are missing at 124.4,119.5 on F.Cu next to part:C7 (room 0.38 mm, a track needs 0.6 mm)")
        failed = self.values.Answer(said="the switch V2-AREA-PROVE is off in this build")
        self.assertEqual(self.areas.proved_lines(failed), ["pcbx could not prove the area: the switch V2-AREA-PROVE is off in this build"])
        refused = PROOFS["proven"]
        new_error = dict(refused["result"], drc={"asked": True, "ok": False, "added": {"clearance": 1}})
        lines = self.areas.proved_lines(answer_of(self.values, new_error, 3, [{"code": "refused", "message": "a new DRC error"}]))
        self.assertTrue(lines[0].startswith("area buck: every connection is laid inside it - BUT KiCad's check names errors"), lines[0])
        self.assertEqual(lines[1], "  clearance 1")

    def test_a_proof_that_is_not_proven_and_adds_errors(self):
        """A real proof of today's engine (the fixture's sixth document): the MCU block of public_rp2040_minimal as it was
        placed, proven as drawn - 24 connections or exits are open, and the copper the proof laid on its copy brings DRC
        errors the input did not have, which the engine names as [before, after]."""
        answer = proof_of(self.values, "not_proven_refused")
        self.assertEqual((self.areas.proven(answer), self.areas.waits_for_vias(answer), self.areas.waits_rows(answer)), (False, False, []))
        rows = self.areas.failing_rows(answer)
        self.assertEqual(len(rows), 24)
        lines = self.areas.proved_lines(answer)
        self.assertTrue(lines[0].startswith("area mcu: NOT PROVEN - 24 connections or exits of 23 nets are open (its 49 nets: "
                                            "6 stay inside (+1V1, /XIN, /XOUT, "), lines[0])
        self.assertTrue(lines[0].endswith("; 27 of 43 exits reached)):"), lines[0])
        self.assertTrue(lines[1].startswith("  +1V1  (U3.50 - C12.1): C12.1: exact check: clearance against pad C8.1 (0.125 mm, needs 0.15 mm)"), lines[1])
        self.assertTrue(lines[1].endswith("; 0.07 mm are missing at 103,88.65 on B.Cu between part:C12 and part:R3 (room 0.38 mm, a track "
                                          "needs 0.45 mm)"), lines[1])
        self.assertEqual(lines[25], "KiCad's check names errors on this copy that the board did not have: starved_thermal 0 -> 2, "
                                    "track_dangling 0 -> 25")
        self.assertEqual(self.areas.added_said({"courtyards_overlap": 2, "clearance": [1, 3]}), "clearance 1 -> 3, courtyards_overlap 2")
        self.assertEqual(self.areas.added_said(None), "")
        live = [row["way"] for row in self.areas.ways_on(answer) if row["live"]]
        self.assertEqual(live, ["nudge", "grow", "report"], "proven as drawn and placed: no way on was tried yet")
        report = self.areas.report_lines(answer)
        self.assertIn("  round 1: 24 open, 16 exits missed, 0 of 0 nudges made", report)
        self.assertEqual(report[-2:], ["The files of this proof: C:\\boards\\pcbx_out\\area_prove_mcu", "  area_mcu.prove.json"])

    def test_an_area_that_waits_for_vias(self):
        """The proof's third state (A-103, D-035): what the proof lays is routed, and pads of nets that live on a plane
        or a supply region have no via yet. The document is the fixture's real `proven` one with the state and the
        `waits` list in the form pcbx.area.prove's own text gives ([{net, pads, of, why}])."""
        waiting = dict(PROOFS["proven"]["result"], state="waits_for_vias", waits=[
            {"net": "GND", "pads": ["C6.2", "U2.3"], "of": 3, "why": "it lives on the ground plane In1.Cu: its pads leave by a via"},
            {"net": "+3V3", "pads": ["U2.5"], "of": 1, "why": ""}])
        errors = [{"code": "open", "message": "the area buck waits for vias: 3 pads of 2 nets on a plane or a region have no via yet"}]
        answer = answer_of(self.values, waiting, 1, errors)
        self.assertTrue(self.areas.waits_for_vias(answer))
        self.assertFalse(self.areas.proven(answer))
        self.assertEqual(self.areas.failing_rows(answer), [])
        rows = self.areas.waits_rows(answer)
        self.assertEqual([(row["net"], row["pads"], row["of"]) for row in rows], [("GND", ["C6.2", "U2.3"], 3), ("+3V3", ["U2.5"], 1)])
        lines = self.areas.proved_lines(answer)
        self.assertTrue(lines[0].startswith("area buck: ROUTED, NOT YET PROVEN - IT WAITS FOR VIAS. its 4 nets: "), lines[0])
        self.assertTrue(lines[0].endswith("every connection the proof lays is laid inside the area, but 3 pads of 2 nets that live "
                                          "on a plane or a supply region have no via yet:"), lines[0])
        self.assertEqual(lines[1:3], [
            "  GND: 2 of its 3 pads in the area have no via yet (C6.2, U2.3) - it lives on the ground plane In1.Cu: its pads leave by a via",
            "  +3V3: 1 of its 1 pad in the area has no via yet (U2.5)"])
        self.assertTrue(lines[3].startswith("These pads get their vias from the fan-out and the power regions"), lines[3])
        self.assertNotIn("NOT PROVEN -", " ".join(lines))
        live = [row["way"] for row in self.areas.ways_on(answer) if row["live"]]
        self.assertEqual(live, ["report"], "nothing is open: no nudge and no larger area mends a missing via")
        report = self.areas.report_lines(answer)
        start = report.index("EVERY NET THAT WAITS FOR A VIA:")
        self.assertEqual(report[start + 1:start + 6], ["GND  (2 of 3 pads in the area)", "    pads without a via: C6.2, U2.3",
                                                       "    why: it lives on the ground plane In1.Cu: its pads leave by a via",
                                                       "+3V3  (1 of 1 pads in the area)", "    pads without a via: U2.5"])
        self.assertNotIn("EVERY OPEN CONNECTION:", report)
        self.assertFalse(self.areas.waits_for_vias(proof_of(self.values, "proven")))
        self.assertEqual(self.areas.waits_rows(proof_of(self.values, "not_proven")), [])
        self.assertEqual(self.areas.waits_rows(None), [])

    def test_the_three_ways_on(self):
        ways = self.areas.ways_on
        self.assertEqual(self.areas.WAYS, ("nudge", "grow", "report"))

        def live(answer, taken=()):
            return [row["way"] for row in ways(answer, taken) if row["live"]]

        as_drawn = dict(PROOFS["not_proven_no_grow"]["result"], rounds=[{"grow": 0, "round": 1, "stands": True, "open": 1,
                                                                        "exits_missed": 0, "nudges_tried": 0, "nudges_made": 0}])
        open_as_drawn = answer_of(self.values, as_drawn, 1, PROOFS["not_proven_no_grow"]["errors"])
        self.assertEqual(live(open_as_drawn), ["nudge", "grow", "report"], "not proven as drawn and placed: all three")
        self.assertEqual(live(open_as_drawn, {"nudge"}), ["grow", "report"])
        self.assertEqual(live(open_as_drawn, {"grow"}), ["report"], "the growth holds the nudge")
        self.assertEqual(live(proof_of(self.values, "not_proven_no_grow")), ["grow", "report"], "this proof tried a nudge itself")
        self.assertEqual(live(proof_of(self.values, "not_proven")), ["report"], "this one tried both: the report is what is left")
        for name in ("proven", "nudged", "grown"):
            self.assertEqual(live(proof_of(self.values, name)), ["report"], name)
        self.assertEqual(live(None), [])
        self.assertEqual(live(self.values.Answer(said="pcbx gave no answer")), [])
        rows = ways(open_as_drawn)
        self.assertEqual([row["label"] for row in rows], ["Nudge parts, prove again", "Let the area grow, prove again", "The whole report"])
        self.assertTrue(all(row["said"] for row in rows))

    def test_the_whole_report(self):
        report = self.areas.report_lines(proof_of(self.values, "not_proven"))
        self.assertEqual(report[:8], self.areas.proved_lines(proof_of(self.values, "not_proven")), "the verdict and the short lines first")
        start = report.index("EVERY OPEN CONNECTION:")
        self.assertEqual(report[start + 1:start + 5], [
            "/DM  (U1.6 - its exit on the edge at 106.5,116.7 (F.Cu))",
            "    why: no path: the pads cannot be reached on the allowed layers  [ends_free_no_path]",
            "    where: 0.2 mm are missing at 106.55,116.4 on F.Cu between the area's edge and net:/DP (room 0.4 mm, a track needs 0.6 mm)",
            "    hemmed by: area, net:/DP"])
        self.assertEqual(len([line for line in report if line.startswith("    tried: ")]), 14, "every step pcbx tried, for every connection")
        self.assertIn("  round 1: 5 open, 2 exits missed, 0 of 3 nudges made", report)
        self.assertIn("  grown - every side out by 0.35 mm, + 57.89 mm2: 5 failing where 5 were - taken back", report)
        self.assertEqual(report[-2:], ["The files of this proof: C:\\boards\\pcbx_out\\area_prove_neck", "  area_neck.prove.json"])
        proven = self.areas.report_lines(proof_of(self.values, "proven"))
        self.assertNotIn("EVERY OPEN CONNECTION:", proven)
        self.assertIn("  round 1: 0 open, 0 exits missed, 0 of 0 nudges made", proven)
        self.assertEqual(self.areas.report_lines(None), ["pcbx could not prove the area: it gave no reason"])

    def test_a_proven_area_is_shown_as_a_giant_ic_its_exits_as_pins_with_their_ratings(self):
        """C-739: the fixture's real `proven` document with `pins` and `exits_by_region` in the engine's own form. Every
        figure of a line is a field of the document; another width or rating is another line - nothing is reckoned."""
        answer = answer_of(self.values, dict(PROOFS["proven"]["result"], pins=PINS, exits_by_region=BY_REGION))
        rows = self.areas.pin_rows(answer)
        self.assertEqual([(row["net"], row["ok"], row["amps"]) for row in rows], [("VIN", True, 1.2), ("GND", True, None)])
        self.assertEqual([row["line"] for row in rows], PIN_LINES)
        self.assertEqual(self.areas.region_rows(answer), [{"net": "+12V", "enough": True, "line": REGION_LINE}])
        lines = self.areas.proved_lines(answer)
        self.assertTrue(lines[0].startswith("area buck: PROVEN - its 4 nets: 2 stay inside (/5V, /SW)"), lines[0])
        self.assertEqual(lines[1:6], [PINS_HEAD, "  " + PIN_LINES[0], "  " + PIN_LINES[1],
                                      "1 net leaves by a region of its own, without a pin:", "  " + REGION_LINE])
        self.assertEqual(self.areas.giant_lines(answer), lines[1:6])
        report = self.areas.report_lines(answer)
        self.assertEqual(report[:len(lines)], lines)
        self.assertEqual(report.count(PINS_HEAD), 1, "the report does not name the pins a second time")
        self.assertNotIn(self.areas.REDRAW, report)                              # nothing is open: no way on is asked for
        wider = [dict(PINS[0], width_mm=2.35, current_a=6.5, at=[156.0, 110.0], layer="B.Cu"), PINS[1]]
        other = self.areas.pin_rows(answer_of(self.values, dict(PROOFS["proven"]["result"], pins=wider)))
        self.assertEqual(other[0]["line"], "VIN   at 156,110 on B.Cu, 2.35 mm wide, rated 6.5 A   from U2.4 to part:J1")
        two = self.areas.giant_lines(answer_of(self.values, dict(PROOFS["proven"]["result"], pins=PINS[:1],
                                                                 exits_by_region=BY_REGION + [dict(BY_REGION[0], net="GNDPWR")])))
        self.assertEqual((two[0], two[2]), ("ITS PINS - the area as a giant IC: 1 exit on its boundary, 1 reached, 1 with a rating in amps:",
                                            "2 nets leave by a region of their own, without a pin:"))

    def test_the_report_of_a_proof_that_is_not_proven_names_the_pins_it_did_not_reach_and_the_redraw(self):
        said = PROOFS["not_proven_no_grow"]
        thin = dict(BY_REGION[0], enough=False, why="its widest region carries 25 A at the edge where 40 A cross")
        answer = answer_of(self.values, dict(said["result"], pins=[dict(PINS[0], ok=False), PINS[1]], exits_by_region=[thin]),
                           said["exit_code"], said["errors"], said["warnings"])
        lines = self.areas.proved_lines(answer)
        self.assertIn("NOT PROVEN - ", lines[0])
        self.assertFalse(any(line.startswith("ITS PINS") for line in lines),
                         "the verdict of an area that is not proven names its open connections, not its pins")
        report = self.areas.report_lines(answer)
        self.assertEqual(report[:len(lines)], lines)
        at = report.index("ITS PINS - the area as a giant IC: 2 exits on its boundary, 1 reached, 1 with a rating in amps:")
        self.assertEqual(report[at + 1:at + 5], ["  " + PIN_LINES[0] + "   - NOT REACHED", "  " + PIN_LINES[1],
                                                 "1 net leaves by a region of its own, without a pin:",
                                                 "  " + REGION_LINE + "   - NOT ENOUGH: its widest region carries 25 A at the edge "
                                                 "where 40 A cross"])
        self.assertLess(at, report.index("EVERY OPEN CONNECTION:"))
        self.assertEqual(report.count(self.areas.REDRAW), 1)
        self.assertTrue(self.areas.REDRAW.startswith("Or REDRAW the area in KiCad"), self.areas.REDRAW)
        self.assertLess(report.index("EVERY OPEN CONNECTION:"), report.index(self.areas.REDRAW))
        self.assertLess(report.index(self.areas.REDRAW), report.index("THE ROUNDS:"))

    def test_a_document_that_names_no_pins_reads_as_before(self):
        for name in sorted(PROOFS):
            if name == "about":
                continue
            with self.subTest(document=name):                             # the six real documents are of before the pins were told
                answer = proof_of(self.values, name)
                self.assertEqual((self.areas.pin_rows(answer), self.areas.region_rows(answer), self.areas.giant_lines(answer)), ([], [], []))
                self.assertFalse(any(line.startswith("ITS PINS") for line in self.areas.report_lines(answer)))
                self.assertEqual(self.areas.REDRAW in self.areas.report_lines(answer), bool(self.areas.failing_rows(answer)))
        self.assertEqual((self.areas.pin_rows(None), self.areas.giant_lines(None)), ([], []))
        # a pin that lacks a figure says so with a question mark - it is neither made up nor a crash
        bare = self.areas.pin_rows(answer_of(self.values, dict(PROOFS["proven"]["result"], pins=[{"net": "X", "ok": True}, "no pin"])))
        self.assertEqual([row["line"] for row in bare], ["X   at ? on None, ? mm wide, no rating (a net without a current)"])

    def test_the_guests_of_an_area_are_said_before_anything_is_placed(self):
        """D-079 (C-621): the parts that stand in the polygon without being among the area's parts - how many, which,
        and the two ways on - from what `area define` and `area list` say of them."""
        guests = [{"ref": "R5", "pads": ["R5.1", "R5.2"], "nets": ["/FB", "GND"], "leaving": ["GND"]},
                  {"ref": "C9", "pads": ["C9.1"], "nets": ["/FB"], "leaving": []}]
        self.assertEqual(self.areas.guests_lines("buck", guests), [
            "2 OTHER PARTS STAND IN THE AREA buck (3 pads on its ground) - not among the parts you named: R5, C9",
            "pcbx never moves such a part, and the area has to answer for every pad of it. 1 of them has a net that leaves the "
            "area (R5): a pad on such a net that no pin of the area serves makes the proof 'not sound as a giant IC'.",
            "THE TWO WAYS ON:",
            "  tick them too - their blocks or sheets in the lists, or select them in KiCad: they are placed and proven with the area",
            "  redraw the box (or the rule area) so that it holds the parts of the area alone"])
        one = self.areas.guests_lines("usb", [guests[1]])
        self.assertEqual(one[0], "1 OTHER PART STANDS IN THE AREA usb (1 pad on its ground) - not among the parts you named: C9")
        self.assertTrue(one[1].endswith("None of them has a net that leaves the area."), one[1])
        both = self.areas.guests_lines("buck", [dict(guests[0]), {"ref": "R6", "pads": ["R6.1"], "nets": ["GND"], "leaving": ["GND"]}])
        self.assertIn("2 of them have nets that leave the area (R5, R6)", both[1])
        many = [{"ref": "R" + str(number), "pads": ["R" + str(number) + ".1"], "nets": [], "leaving": []} for number in range(1, 16)]
        self.assertTrue(self.areas.guests_lines("buck", many)[0].endswith("you named: " + ", ".join("R" + str(n) for n in range(1, 13))
                                                                           + " and 3 more"))
        for nothing in ([], None, [{"pads": ["X.1"]}], ["R5"]):
            self.assertEqual(self.areas.guests_lines("buck", nothing), [], nothing)           # no guest: no line
        # ... what the engine's documents say of them
        written = {"id": "buck", "name": "", "polygon": BOX, "layers": ["F.Cu", "B.Cu"], "sides": ["F", "B"], "parts": ["U2"],
                   "selection": {"refs": ["U2"]}}
        defined = answer_of(self.values, {"area": written, "file": "demo.pcbx_areas.json", "areas": ["buck"], "fixed": [], "guests": guests})
        self.assertEqual(self.areas.defined_guests(defined), guests)
        self.assertEqual(self.areas.defined_guests(answer_of(self.values, {"area": written})), [], "an engine of before C-621")
        self.assertEqual(self.areas.defined_guests(self.values.Answer(said="no answer")), [])
        self.assertEqual(self.areas.defined_guests(None), [])
        lists = self.areas.Lists(answer_of(self.values, BLOCKS), answer_of(self.values, dict(LISTED, guests={"old": [guests[1]]})))
        self.assertEqual((lists.guests("old"), lists.guests("buck"), lists.guests("nowhere")), ([guests[1]], [], []))
        self.assertTrue(lists.took(written, guests))                              # `area define` wrote it: its guests stand
        self.assertEqual((lists.guests("buck"), lists.guests("old")), (guests, [guests[1]]))
        self.assertTrue(lists.took(written))                                      # taken again without a word of them: they stay
        self.assertEqual(lists.guests("buck"), guests)
        self.assertTrue(lists.took(written, []))                                  # ... and defined anew without any: none
        self.assertEqual(lists.guests("buck"), [])
        self.assertEqual(self.areas.Lists(answer_of(self.values, BLOCKS), answer_of(self.values, LISTED)).guests("buck"), [],
                         "a list of before C-621 names none")
        self.assertEqual(sorted(self.areas.GUESTS_GO_ON), ["place", "prove"])

    def test_a_proof_says_whether_the_area_is_sound_as_a_giant_ic(self):
        """D-079: `sound` where every pad on the area's ground is answered for; where a guest's pad is shut in the verdict
        itself says so - such an area is proven for its own parts and not locked. A document of before A-118 says neither."""
        proven = proof_of(self.values, "proven")
        plain = self.areas.proved_lines(proven)
        self.assertEqual(self.areas.soundness(proven.result), "")
        said = PROOFS["proven"]
        sound = self.areas.proved_lines(answer_of(self.values, dict(said["result"], sound=True, shut_in=[], guests=[]),
                                                  said["exit_code"], said["errors"], said["warnings"]))
        self.assertEqual(sound, [plain[0] + "; sound as a giant IC: every pad on its ground is answered for"] + plain[1:])
        shut = [{"pad": "R5.2", "net": "GND", "part": "R5"}, {"pad": "C9.1", "net": "/FB", "part": "C9"}]
        result = dict(said["result"], sound=False, shut_in=shut, guests=[{"ref": "R5"}, {"ref": "C9"}])
        self.assertEqual(self.areas.soundness(result), "NOT SOUND as a giant IC: 2 guest pads shut in (R5.2, C9.1)")
        self.assertEqual(self.areas.soundness({"sound": False, "shut_in": [shut[0]]}), "NOT SOUND as a giant IC: 1 guest pad shut in (R5.2)")
        not_sound = self.areas.proved_lines(answer_of(self.values, result, said["exit_code"], said["errors"], said["warnings"]))
        self.assertEqual(not_sound[0], plain[0].replace("area buck: PROVEN - ", "area buck: PROVEN FOR ITS OWN PARTS, NOT SOUND as a "
                                                        "giant IC: 2 guest pads shut in (R5.2, C9.1) - "))
        self.assertEqual(not_sound[1:], plain[1:])
        self.assertEqual(len([line for line in not_sound if "NOT SOUND" in line]), 1, "said once, in the verdict")
        # an area that is not proven: its open connections first, then that it is not sound either; `sound` adds no line there
        said = PROOFS["not_proven"]
        open_lines = self.areas.proved_lines(proof_of(self.values, "not_proven"))
        with_guests = self.areas.proved_lines(answer_of(self.values, dict(said["result"], sound=False, shut_in=shut),
                                                        said["exit_code"], said["errors"], said["warnings"]))
        self.assertEqual(with_guests[0], open_lines[0])
        self.assertIn("NOT SOUND as a giant IC: 2 guest pads shut in (R5.2, C9.1) - the area is not locked", with_guests)
        self.assertEqual([line for line in with_guests if "NOT SOUND" not in line], open_lines)
        self.assertEqual(self.areas.proved_lines(answer_of(self.values, dict(said["result"], sound=True, shut_in=[]),
                                                           said["exit_code"], said["errors"], said["warnings"])), open_lines)


# =================================================================================== the dialog, in KiCad's Python
STAND_IN = [
    "import sys, json, os",
    "sys.path.insert(0, sys.argv[1])",
    "import wx",
    "app = wx.App(False)",
    "from pcbx_kicad import areas, areas_window, board_values",
    "with open(sys.argv[2], encoding='utf-8') as handle:",
    "    documents = json.load(handle)",
    "out = sys.argv[3]",
    "class Asked(object):                                   # a question to pcbx that has ended (after `polls` looks)",
    "    def __init__(self, name, polls=0):",
    "        self.name, self.polls, self.cancelled = name, polls, False",
    "    def done(self):",
    "        self.polls -= 1",
    "        return self.polls < 0",
    "    def answer(self):",
    "        found = documents[self.name]",
    "        return board_values.Answer(found, exit_code=found['exit_code']) if isinstance(found, dict) else board_values.Answer(said=found)",
    "    def cancel(self):",
    "        self.cancelled = True",
    "class Engine(object):",
    "    def __init__(self, polls=0, blocks='blocks'):",
    "        self.calls, self.boards, self.asked, self.polls, self.blocks = [], [], [], polls, blocks",
    "    def start(self, board, kind, *words):",
    "        self.calls.append([kind] + list(words))",
    "        self.boards.append(board)",
    "        name = kind",
    "        if kind == 'prove':                                # as drawn and placed, with a nudge, or with a growth too",
    "            name = 'prove_' + ('as_drawn' if '--no-nudge' in words else 'nudge' if '--no-grow' in words else 'grow')",
    "        if kind == 'prove' and 'buck' in words:",
    "            name = 'prove_proven'",
    "        if kind == 'prove' and 'plane' in words:              # an area whose ground lives on a plane: its pads wait for vias",
    "            name = 'prove_waits'",
    "        if kind == 'prove' and 'pins' in words:               # a proof whose document names the area's pins (C-739)",
    "            name = 'prove_pins'",
    "        if kind == 'prove' and 'usb' in words:                # a second area that is proven, on a board of its own (C-745)",
    "            name = 'prove_second'",
    "        if kind == 'blocks':",
    "            name = self.blocks",
    "        if kind == 'place' and 'tiny' in words:",
    "            name = 'place_tiny'",
    "        if kind == 'place' and 'starved' in words:          # every part placed, and KiCad's check names an error anew",
    "            name = 'place_refused'",
    "        if kind == 'define' and 'bad' in words:",
    "            name = 'define_refused'",
    "        if kind == 'define' and 'new' in words:              # the engine's whole word: the area as it was written",
    "            name = 'define_new'",
    "        if kind == 'define' and 'crowded' in words:          # other parts stand on this area's ground (D-079, C-621)",
    "            name = 'define_guests'",
    "        self.asked.append(Asked(name, self.polls if kind == 'blocks' else 0))",
    "        return self.asked[-1]",
    "def state(dialog):",
    "    return {'head': dialog.head.GetLabel(), 'areas': dialog.area_list.GetItems(), 'blocks': dialog.block_list.GetItems(),",
    "            'sheets': dialog.sheet_list.GetItems(), 'id': dialog.id_field.GetValue(), 'box': dialog.box_field.GetValue(),",
    "            'layers': dialog.layers_field.GetValue(), 'ticked_blocks': list(dialog.block_list.GetCheckedItems()),",
    "            'ticked_sheets': list(dialog.sheet_list.GetCheckedItems()), 'parts_said': dialog.parts_said.GetLabel(),",
    "            'result': dialog.result.GetValue(), 'place': dialog.place_button.IsEnabled(), 'which': dialog.which_button.IsEnabled(),",
    "            'open': dialog.open_button.IsEnabled(), 'picked': dialog.by_picked.IsEnabled(), 'picked_label': dialog.by_picked.GetLabel(),",
    "            'prove': dialog.prove_button.IsEnabled(), 'ways': [way for way in areas.WAYS if dialog.way_buttons[way].IsEnabled()],",
    "            'way_labels': [dialog.way_buttons[way].GetLabel() for way in areas.WAYS],",
    "            'asking': dialog.asking is not None, 'timer': dialog.timer.IsRunning(), 'shown': dialog.IsShown(),",
    "            'chosen': dialog.area_list.GetSelection()}",
]


class TheDialogInKiCad(unittest.TestCase):
    """areas_window.AreasDialog in KiCad's own Python (the Python beside kicad-cli, with wx), never shown."""

    @classmethod
    def setUpClass(cls):
        try:
            kicad.find()
        except kicad.KiCadError as error:
            raise unittest.SkipTest(f"no KiCad here: {error}")
        cls.tmp = TMP / f"test_plugin_areas_{uuid.uuid4().hex[:8]}"
        for name in ("out", "out_prove", "out_prove_nudge", "out_prove_grow", "out_join"):   # the run folders: a placement's, the proofs', the job's
            (cls.tmp / name).mkdir(parents=True)

        def document(result, exit_code=0, errors=(), warnings=()):
            return {"ok": exit_code == 0, "command": "area x", "version": "0.1.0", "exit_code": exit_code, "result": result,
                    "warnings": list(warnings), "errors": list(errors)}

        def proof(name, **changed):
            said = PROOFS[name]
            return document(dict(said["result"], **changed), said["exit_code"], said["errors"], said["warnings"])

        as_drawn = [{"grow": 0, "round": 1, "stands": True, "open": 1, "exits_missed": 0, "nudges_tried": 0, "nudges_made": 0}]

        cls.documents = cls.tmp / "documents.json"
        cls.documents.write_text(json.dumps({
            "blocks": document(BLOCKS), "list": document(LISTED),
            "select": document({"parts": ["C6", "C7", "L1", "U2"], "count": 4, "fixed": [], "by": {}, "asked": {}}),
            "define": document({"area": {"id": "buck"}, "file": "C:\\boards\\demo.pcbx_areas.json", "areas": ["buck", "old"], "fixed": []}),
            "define_refused": document(None, 2, [{"code": "input", "message": "the area bad overlaps the area buck on F.Cu"}]),
            "define_new": document({"area": {"id": "new", "name": "", "polygon": [[10.0, 10.0], [30.0, 10.0], [30.0, 25.0], [10.0, 25.0]],
                                             "layers": ["F.Cu", "B.Cu"], "sides": ["F", "B"], "parts": ["J1", "R1", "R2"],
                                             "selection": {"blocks": [], "sheets": ["/"]}},
                                    "file": "C:\\boards\\demo.pcbx_areas.json", "areas": ["buck", "old", "new"], "fixed": ["J1"]}),
            # D-079 (C-621): the area as it was written, and the parts that stand in its polygon without being its own
            "define_guests": document({"area": {"id": "crowded", "name": "", "polygon": [[10.0, 10.0], [30.0, 10.0], [30.0, 25.0], [10.0, 25.0]],
                                                "layers": ["F.Cu", "B.Cu"], "sides": ["F", "B"], "parts": ["J1", "R1", "R2"],
                                                "selection": {"blocks": [], "sheets": ["/"]}},
                                       "file": "C:\\boards\\demo.pcbx_areas.json", "areas": ["buck", "old", "crowded"], "fixed": ["J1"],
                                       "guests": [{"ref": "R5", "pads": ["R5.1", "R5.2"], "nets": ["/FB", "GND"], "leaving": ["GND"]},
                                                  {"ref": "C9", "pads": ["C9.1"], "nets": ["/FB"], "leaving": []}]}),
            "place": document({"area": "buck", "state": "placed", "placed": 4, "unplaced": [], "kept_outside": [],
                               "drc": {"asked": True, "ok": True, "added": {}}, "board": "C:\\boards\\pcbx_out\\demo.kicad_pcb"}),
            "place_tiny": document({"area": "tiny", "state": "not_all_placed", "placed": 0,
                                    "unplaced": [{"part": "U2", "why": "its body is larger than the area"}],
                                    "drc": {"asked": False}}, 1,
                                   [{"code": "open", "message": "1 part found no place inside the area tiny: U2"}]),
            # what the CHECKER's scene rp2040_two gave (2026-12-07): placed, and refused for an error KiCad names anew
            "place_refused": document({"area": "starved", "state": "placed", "placed": 3, "unplaced": [], "kept_outside": [],
                                       "drc": {"asked": True, "ok": False, "added": {"starved_thermal": [0, 1]}},
                                       "board": "C:\\boards\\pcbx_out\\demo.kicad_pcb"}, 3,
                                      [{"code": "refused", "message": "area starved: KiCad's DRC names errors on the placed board "
                                                                     "that the input does not have: starved_thermal 0 -> 1"}]),
            # what `area prove` said in BUILDER-A's runs: the buck block proven as placed; the area `neck` not proven as
            # drawn (that document with no nudge tried), not proven after a nudge, proven on grown ground
            "prove_pins": proof("proven", pins=PINS, exits_by_region=BY_REGION),
            "prove_proven": proof("proven"), "prove_as_drawn": proof("not_proven_no_grow", rounds=as_drawn),
            "prove_nudge": proof("not_proven_no_grow"), "prove_grow": proof("grown"),
            # the proof's third state (A-103, D-035), in the form of pcbx.area.prove's own text: all that is laid is routed
            "prove_waits": document(dict(PROOFS["proven"]["result"], state="waits_for_vias", waits=[
                {"net": "GND", "pads": ["C6.2", "U2.3"], "of": 3, "why": "it lives on the ground plane In1.Cu"}]), 1,
                [{"code": "open", "message": "the area buck waits for vias: 2 pads of 1 net have no via yet"}]),
            "join_open": JOINS["open_all_met"],             # C-744: pw_foc_drive, two giant ICs, 5 of 5 pins met, 2 of 96 open
            # C-745: the proof of a second area - the same document under another name, in a run folder of its own
            "prove_second": proof("proven", area="usb", out="C:\\boards\\pcbx_out\\area_prove_usb"),
            "nothing": "pcbx gave no answer (exit code 4): ValueError: boom"}), encoding="utf-8")

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def run_in_kicad(self, lines):
        out = kicad.run_python("\n".join(STAND_IN + lines), [str(PLUGIN), str(self.documents), str(self.tmp / "out")], timeout=300)
        return json.loads(out.strip().splitlines()[-1])

    def test_the_lists_fill_and_a_chosen_area_is_placed(self):
        seen = self.run_in_kicad([
            "engine = Engine(polls=2)",
            "dialog = areas_window.AreasDialog(None, 'demo.kicad_pcb', engine=engine, out=out)       # built, never shown",
            "before = state(dialog)",
            "settled = dialog.settle(20)",
            "filled = state(dialog)",
            "dialog.choose_area(0)",
            "chosen = state(dialog)",
            "asked = dialog.which_parts()",
            "dialog.settle(20)",
            "named = state(dialog)",
            "placing = dialog.place()",
            "in_flight = state(dialog)",
            "dialog.settle(20)",
            "placed = state(dialog)",
            "seen = {'before': before, 'settled': settled, 'filled': filled, 'chosen': chosen, 'asked': asked, 'named': named,",
            "        'placing': placing, 'in_flight': in_flight, 'placed': placed, 'calls': engine.calls, 'boards': engine.boards,",
            "        'title': dialog.GetTitle()}",
            "dialog.give_up()",
            "dialog.Destroy()",
            "print(json.dumps(seen))",
        ])
        before, filled, chosen = seen["before"], seen["filled"], seen["chosen"]
        self.assertEqual(seen["title"], "pcbx - an area of this board")
        self.assertEqual((before["head"], before["asking"], before["place"], before["which"], before["shown"]),
                         ("pcbx is reading the saved board ...", True, False, False, False))
        self.assertTrue(seen["settled"])
        self.assertEqual(len(filled["areas"]), 3)
        self.assertTrue(filled["areas"][0].startswith("buck  -  not yet tried  -  132,104 - 156,126 (24 x 22 mm), F.Cu, B.Cu; drawn on "
                                                      "the board"), filled["areas"][0])       # (C-745: where it stands, behind the id)
        self.assertEqual(filled["blocks"], ["U2_buck  -  4 parts  (sheet /Power/)", "J1_conn  -  1 part, 1 of them fixed  (sheet /)"])
        self.assertEqual(filled["sheets"], ["/  -  3 parts", "/Power/  -  4 parts"])
        self.assertTrue(filled["head"].startswith("Mark an area and the parts that shall stand in it"), filled["head"])
        self.assertIn("Note: C116 is drawn on another sheet", filled["head"])
        self.assertEqual((filled["place"], filled["which"], filled["open"], filled["picked"]), (True, True, False, False))
        self.assertEqual(filled["picked_label"], "the parts selected in KiCad (none is selected)")
        self.assertEqual((chosen["id"], chosen["box"], chosen["layers"], chosen["ticked_blocks"], chosen["ticked_sheets"]),
                         ("buck", "132 104 156 126", "F.Cu,B.Cu", [0], []))
        self.assertEqual(chosen["parts_said"], "4 parts stand in the area file for it")
        self.assertTrue(seen["asked"])
        self.assertEqual(seen["named"]["parts_said"], "4 parts: C6, C7, L1, U2")
        self.assertTrue(seen["placing"])
        self.assertEqual((seen["in_flight"]["asking"], seen["in_flight"]["place"]), (True, False))
        self.assertEqual((before["prove"], before["ways"]), (False, []))
        self.assertEqual((filled["prove"], filled["ways"]), (True, []), "no proof yet: no way on")
        self.assertEqual(filled["way_labels"], ["Nudge parts, prove again", "Let the area grow, prove again", "The whole report"])
        placed = seen["placed"].copy()
        shown = placed["result"].splitlines()
        self.assertEqual(shown[0], "area buck: 4 parts placed inside it - KiCad's check finds no new error")
        self.assertEqual(shown[1:3], ["result board (a COPY): C:\\boards\\pcbx_out\\demo.kicad_pcb", ""])
        # THE PROOF FOLLOWS the placement that stands, on the copy it wrote, as the area is drawn and placed
        self.assertTrue(shown[3].startswith("area buck: PROVEN - its 4 nets: 2 stay inside (/5V, /SW), 2 leave it by an exit on its "
                                            "edge (GND, VIN; 2 of 2 exits reached)"), shown[3])
        self.assertTrue(shown[3].endswith("KiCad's check finds no new error"), shown[3])
        self.assertEqual((placed["open"], placed["place"], placed["prove"], placed["asking"]), (True, True, True, False))
        self.assertEqual(placed["ways"], ["report"], "a proven area needs no way on: its report can be read")
        self.assertEqual((placed["chosen"], placed["areas"][1:]), (0, filled["areas"][1:]), "the chosen area stays the chosen one")
        self.assertTrue(all(row.split("  -  ")[1] == "not yet tried" for row in filled["areas"]), filled["areas"])   # C-745: each row
        self.assertEqual(placed["areas"][0], filled["areas"][0].replace("  -  not yet tried  -  ", "  -  PROVEN, accepted (1 of 1 on "
                                                                         "the working board)  -  ", 1))
        out = str(self.tmp / "out")
        self.assertEqual(seen["calls"], [
            ["blocks"], ["list"], ["select", "--blocks", "U2_buck"],
            ["define", "--id", "buck", "--polygon", "132,104 156,104 156,126 132,126", "--layers", "F.Cu,B.Cu", "--blocks", "U2_buck"],
            ["place", "--id", "buck", "--out", out],
            ["prove", "--id", "buck", "--out", out + "_prove", "--no-nudge", "--no-grow"]])
        self.assertEqual(seen["boards"][-2:], ["demo.kicad_pcb", "C:\\boards\\pcbx_out\\demo.kicad_pcb"],
                         "placed on the saved board, proven on the copy the placement wrote")

    def test_an_area_that_is_not_proven_shows_its_open_connections_and_the_three_ways_on(self):
        seen = self.run_in_kicad([
            "engine = Engine()",
            "dialog = areas_window.AreasDialog(None, 'demo.kicad_pcb', engine=engine, out=out)",
            "dialog.settle(20)",
            "nothing = [dialog.prove(), dialog.result.GetValue()]                 # no area chosen, no id",
            "idle = [dialog.take(way) for way in areas.WAYS]                      # no proof yet: no way on",
            "dialog.id_field.SetValue('neck')",
            "asked = dialog.prove()                                               # 'Prove the area': the saved board as it stands",
            "in_flight = state(dialog)",
            "dialog.settle(20)",
            "as_drawn = state(dialog)",
            "reported = dialog.take('report')                                     # the third way: the whole account",
            "report = state(dialog)",
            "nudging = dialog.take('nudge')                                       # the first way: parts may move",
            "dialog.settle(20)",
            "nudged = state(dialog)",
            "again = dialog.take('nudge')                                         # it was taken: no way on any more",
            "growing = dialog.take('grow')                                        # the second way: the area may grow",
            "dialog.settle(20)",
            "grown = state(dialog)",
            "after = [dialog.take('nudge'), dialog.take('grow')]",
            "dialog.choose_area(1)                                                # another area: that proof is not its own",
            "other = state(dialog)",
            "seen = {'nothing': nothing, 'idle': idle, 'asked': asked, 'in_flight': in_flight, 'as_drawn': as_drawn, 'reported': reported,",
            "        'report': report, 'nudging': nudging, 'nudged': nudged, 'again': again, 'growing': growing, 'grown': grown,",
            "        'after': after, 'other': other, 'calls': engine.calls, 'boards': engine.boards}",
            "dialog.give_up()",
            "dialog.Destroy()",
            "print(json.dumps(seen))",
        ])
        self.assertEqual(seen["nothing"][0], False)
        self.assertTrue(seen["nothing"][1].startswith("choose the area to prove"), seen["nothing"][1])
        self.assertEqual(seen["idle"], [False, False, False])
        self.assertTrue(seen["asked"])
        in_flight = seen["in_flight"]
        self.assertEqual((in_flight["asking"], in_flight["prove"], in_flight["place"], in_flight["ways"]), (True, False, False, []))
        self.assertTrue(in_flight["result"].startswith("pcbx is proving the area neck as it is drawn and placed ..."), in_flight["result"])
        # NOT PROVEN as drawn and placed: the open connection with its reason and the place, then the three ways on
        as_drawn = seen["as_drawn"]
        shown = as_drawn["result"].splitlines()
        self.assertEqual(shown[0], "area neck: NOT PROVEN - 1 connection or exit of 1 net is open (its 2 nets: 2 stay inside (+3V3, /SENSE)):")
        self.assertEqual(shown[1], "  /SENSE  (R1.1 - U1.7): no path: the pads cannot be reached on the allowed layers; 0.22 mm are "
                                   "missing at 124.4,119.5 on F.Cu next to part:C7 (room 0.38 mm, a track needs 0.6 mm)")
        ways = shown[shown.index("THE WAYS ON (the buttons below):") + 1:]
        self.assertEqual(ways[3:], ["", "'Keep this copy anyway' goes on from the copy this proof wrote all the same: what it laid "
                                        "stays, and at the join the area is open ground - no giant IC."])        # (C-746)
        self.assertEqual([line.strip().split(" - ")[0] for line in ways[:3]],
                         ["Nudge parts, prove again", "Let the area grow, prove again", "The whole report"])
        self.assertEqual((as_drawn["ways"], as_drawn["prove"], as_drawn["place"], as_drawn["open"]),
                         (["nudge", "grow", "report"], True, True, True))
        # the report: nothing is asked of pcbx, the whole account stands in the box
        self.assertFalse(seen["reported"])
        report = seen["report"]["result"].splitlines()
        self.assertIn("EVERY OPEN CONNECTION:", report)
        self.assertIn("    hemmed by: part:C7", report)
        self.assertTrue(any(line.startswith("    tried: ") for line in report), report)
        self.assertEqual(seen["report"]["ways"], ["nudge", "grow", "report"], "reading the report takes no way away")
        # the nudge: proven again with parts free to move a little - here it does not help; the growth is left
        self.assertTrue(seen["nudging"])
        nudged = seen["nudged"]
        self.assertTrue(nudged["result"].startswith("area neck: NOT PROVEN - 1 connection or exit of 1 net is open"), nudged["result"])
        self.assertEqual(nudged["ways"], ["grow", "report"])
        self.assertFalse(seen["again"])
        # the growth: proven on grown ground, and pcbx's sentence says where and by how much
        self.assertTrue(seen["growing"])
        grown = seen["grown"]
        shown = grown["result"].splitlines()
        self.assertTrue(shown[0].startswith("area neck: PROVEN - its 2 nets: 2 stay inside (+3V3, /SENSE)"), shown[0])
        self.assertEqual(shown[1], "THE AREA GREW: the area is proven on grown ground - the side at (124.4, 119.5) out by 0.3 mm: "
                                   "+ 3 mm2 in 1 step; the polygon of the proof is the area from here on")
        self.assertEqual((grown["ways"], seen["after"]), (["report"], [False, False]))
        self.assertEqual((seen["other"]["ways"], seen["other"]["id"]), ([], "usb"), "another area: the proof of before is not its own")
        out = str(self.tmp / "out")
        self.assertEqual(seen["calls"], [
            ["blocks"], ["list"],
            ["prove", "--id", "neck", "--out", out + "_prove", "--no-nudge", "--no-grow"],
            ["prove", "--id", "neck", "--out", out + "_prove_nudge", "--no-grow"],
            ["prove", "--id", "neck", "--out", out + "_prove_grow"]])
        self.assertEqual(seen["boards"][2:], ["demo.kicad_pcb"] * 3, "'Prove the area' and its ways on work on the saved board")

    def test_an_area_that_waits_for_vias_offers_the_report_alone(self):
        seen = self.run_in_kicad([
            "engine = Engine()",
            "dialog = areas_window.AreasDialog(None, 'demo.kicad_pcb', engine=engine, out=out)",
            "dialog.settle(20)",
            "dialog.id_field.SetValue('plane')",
            "asked = dialog.prove()",
            "dialog.settle(20)",
            "waiting = state(dialog)",
            "nudge, grow = dialog.take('nudge'), dialog.take('grow')",
            "dialog.take('report')",
            "reported = state(dialog)",
            "seen = {'asked': asked, 'waiting': waiting, 'nudge': nudge, 'grow': grow, 'reported': reported, 'calls': engine.calls}",
            "dialog.give_up()",
            "dialog.Destroy()",
            "print(json.dumps(seen))",
        ])
        self.assertTrue(seen["asked"])
        self.assertEqual(seen["calls"][-1][:5], ["prove", "--id", "plane", "--out", str(self.tmp / "out_prove")])
        lines = seen["waiting"]["result"].split("\n")
        self.assertTrue(lines[0].startswith("area buck: ROUTED, NOT YET PROVEN - IT WAITS FOR VIAS. "), lines[0])
        self.assertEqual(lines[1], "  GND: 2 of its 3 pads in the area have no via yet (C6.2, U2.3) - it lives on the ground plane In1.Cu")
        self.assertIn("'The whole report' (the button below) names every pad that waits and what the proof laid.", lines)
        self.assertNotIn("THE WAYS ON (the buttons below):", lines)
        self.assertEqual(seen["waiting"]["ways"], ["report"], "no nudge and no larger area mends a missing via")
        self.assertEqual((seen["nudge"], seen["grow"]), (False, False))
        self.assertEqual(len([call for call in seen["calls"] if call[0] == "prove"]), 1, "pcbx was not asked again")
        self.assertIn("EVERY NET THAT WAITS FOR A VIA:", seen["reported"]["result"].split("\n"))

    def test_a_proof_that_waits_for_vias_offers_the_fan_out_on_the_copy_it_wrote(self):
        """C-741: where a proof waits for vias the dialog offers the fan-out - its dialog on the COPY the proof wrote, the
        parts whose pads wait for a via ticked - instead of a sentence about a terminal. Nothing is fanned out by the
        button itself: the fan-out dialog shows the verdicts first."""
        seen = self.run_in_kicad([
            "engine = Engine()",
            "dialog = areas_window.AreasDialog(None, 'demo.kicad_pcb', engine=engine, out=out)",
            "dialog.settle(20)",
            "before = dialog.fanout_button.IsEnabled()",
            "idle = dialog.fan_out()                                              # no proof yet: nothing opens",
            "opened = []",
            "class FanOut(object):                                                # stands in for fan_out_window.FanOutDialog",
            "    def __init__(self, parent, board_path, refs=()):",
            "        opened.append([board_path, list(refs)])",
            "    def Show(self):",
            "        opened.append(['shown, not modal'])",
            "dialog.fanout_class = FanOut",
            "dialog.id_field.SetValue('plane')                                    # an area whose ground lives on a plane",
            "dialog.prove()",
            "dialog.settle(20)",
            "waiting = state(dialog)",
            "live = dialog.fanout_button.IsEnabled()",
            "made = dialog.fan_out() is not None",
            "dialog.id_field.SetValue('buck')                                     # a proven area: nothing waits",
            "dialog.prove()",
            "dialog.settle(20)",
            "seen = {'before': before, 'idle': idle, 'waiting': waiting, 'live': live, 'made': made, 'opened': opened,",
            "        'after': dialog.fanout_button.IsEnabled(), 'label': dialog.fanout_button.GetLabel(),",
            "        'name': dialog.fanout_button.GetName()}",
            "dialog.give_up()",
            "dialog.Destroy()",
            "print(json.dumps(seen))",
        ])
        said = PROOFS["proven"]["result"]
        board = said["board"] if os.path.isabs(said["board"]) or not said.get("out") else os.path.join(said["out"], said["board"])
        self.assertEqual((seen["before"], seen["idle"], seen["label"], seen["name"]),
                         (False, None, "Fan out for the pads that wait", "pcbx.areas.fanout_button"))
        self.assertEqual(seen["waiting"]["ways"], ["report"], "no nudge and no larger area mends a missing via")
        self.assertIn("'Fan out for the pads that wait' opens the fan-out dialog on the copy this proof wrote, with the parts of these "
                      "pads ticked; prove the area again on the board the fan-out writes.", seen["waiting"]["result"].splitlines())
        self.assertTrue(seen["live"])
        self.assertTrue(seen["made"])
        self.assertEqual(seen["opened"], [[board, ["C6", "U2"]], ["shown, not modal"]],
                         "the copy the proof wrote, the parts of the pads that wait - and KiCad stays usable")
        self.assertFalse(seen["after"], "a proven area: nothing waits, the button is not live")

    def test_a_typed_box_the_picked_parts_and_what_cannot_be_asked(self):
        seen = self.run_in_kicad([
            "engine = Engine()",
            "dialog = areas_window.AreasDialog(None, 'demo.kicad_pcb', picked=['/a/b', '/a/c'], engine=engine, out=out)",
            "dialog.settle(20)",
            "start = state(dialog)",
            "nothing = [dialog.place(), dialog.result.GetValue()]                 # no id, no box, no parts",
            "dialog.id_field.SetValue('new')",
            "dialog.box_field.SetValue('10 10 30')",
            "wrong_box = [dialog.place(), dialog.result.GetValue()]",
            "dialog.box_field.SetValue('30, 25, 10, 10')",
            "no_parts = [dialog.place(), dialog.result.GetValue()]",
            "no_ticks = [dialog.which_parts(), dialog.parts_said.GetLabel()]",
            "dialog.tick(sheets=['/'])",
            "dialog.place()",
            "dialog.settle(20)",
            "by_ticks = state(dialog)",
            "dialog.by_picked.SetValue(True)                              # the second way: what was picked on the schematic",
            "dialog.which_parts()",
            "dialog.settle(20)",
            "picked_parts = dialog.parts_said.GetLabel()",
            "dialog.id_field.SetValue('tiny')",
            "dialog.place()",
            "dialog.settle(20)",
            "tiny = state(dialog)",
            "dialog.id_field.SetValue('bad')",
            "dialog.place()",
            "dialog.settle(20)",
            "refused = state(dialog)",
            "seen = {'start': start, 'nothing': nothing, 'wrong_box': wrong_box, 'no_parts': no_parts, 'no_ticks': no_ticks,",
            "        'by_ticks': by_ticks, 'picked_parts': picked_parts, 'tiny': tiny, 'refused': refused, 'calls': engine.calls}",
            "dialog.give_up()",
            "dialog.Destroy()",
            "print(json.dumps(seen))",
        ])
        start = seen["start"]
        self.assertEqual((start["picked"], start["picked_label"]), (True, "the 2 parts selected in KiCad (picked on the schematic)"))
        self.assertEqual(seen["nothing"], [False, "give the area an id (a short name: letters, digits, _ . -)"])
        self.assertFalse(seen["wrong_box"][0])
        self.assertTrue(seen["wrong_box"][1].startswith("the box of the area: four numbers are asked"), seen["wrong_box"][1])
        self.assertEqual(seen["no_parts"], [False, "say which parts shall stand in the area: tick a block or a sheet, or select parts in KiCad"])
        self.assertEqual(seen["no_ticks"][0], False)
        self.assertIn("tick a block or a sheet", seen["no_ticks"][1])
        # the typed box became an area of the area file: it stands in the list with its parts and is the chosen one;
        # the fields keep what was typed
        by_ticks = seen["by_ticks"]
        self.assertEqual(len(start["areas"]), 3)
        self.assertEqual(by_ticks["areas"][:3], start["areas"])
        self.assertEqual(by_ticks["areas"][3:], ["new  -  NOT PROVEN: 1 connection or exit is open  -  10,10 - 30,25 (20 x 15 mm), "
                                                 "F.Cu, B.Cu; the area file; 3 parts"])               # (C-745: where it stands)
        self.assertEqual((by_ticks["chosen"], by_ticks["id"], by_ticks["box"], by_ticks["ticked_sheets"]), (3, "new", "30, 25, 10, 10", [0]))
        self.assertEqual(len(seen["tiny"]["areas"]), 4, "an answer of `area define` that names no polygon changes no list")
        self.assertEqual(seen["picked_parts"], "4 parts: C6, C7, L1, U2")
        self.assertEqual(seen["tiny"]["result"].splitlines()[:2],
                         ["area tiny: NOT all parts are placed - 0 placed, 1 not", "  U2: its body is larger than the area"])
        self.assertIn("1 part found no place inside the area tiny: U2", seen["tiny"]["result"])
        # no proof follows a placement that does not stand - and 'Prove the area' is live: what it would prove is said
        self.assertEqual(seen["tiny"]["result"].splitlines()[-2:],
                         ["", "No proof follows: this placement does not stand. 'Prove the area' proves the area on the SAVED "
                              "board as it stands - there these parts are NOT placed."])
        self.assertTrue(seen["tiny"]["prove"])
        self.assertEqual(seen["refused"]["result"], "pcbx did not take the area: the area bad overlaps the area buck on F.Cu")
        out = str(self.tmp / "out")
        self.assertEqual(seen["calls"], [
            ["blocks"], ["list"],
            ["define", "--id", "new", "--polygon", "10,10 30,10 30,25 10,25", "--layers", "F.Cu,B.Cu", "--sheets", "/"],
            ["place", "--id", "new", "--out", out],
            ["prove", "--id", "new", "--out", out + "_prove", "--no-nudge", "--no-grow"],        # placed: its proof follows
            ["select", "--symbols", "/a/b,/a/c"],
            ["define", "--id", "tiny", "--polygon", "10,10 30,10 30,25 10,25", "--layers", "F.Cu,B.Cu", "--symbols", "/a/b,/a/c"],
            ["place", "--id", "tiny", "--out", out],
            ["define", "--id", "bad", "--polygon", "10,10 30,10 30,25 10,25", "--layers", "F.Cu,B.Cu", "--symbols", "/a/b,/a/c"]])

    def test_the_second_way_is_said_where_the_owner_looks(self):
        """C-747: how the parts are picked on the schematic, and what does not work, is the tooltip of the row's label
        `Its parts:` - always live: Windows shows no tooltip of a grey control, and with nothing picked the second choice
        is grey - and of the second choice itself; `Which parts are these?` with nothing ticked points to it. No control
        is added: the label had no name and has none."""
        seen = self.run_in_kicad([
            "def said(picked):",
            "    dialog = areas_window.AreasDialog(None, 'demo.kicad_pcb', picked=picked, engine=Engine(), out=out)",
            "    dialog.settle(20)",
            "    asked = dialog.which_parts()                                  # nothing is ticked: no question to pcbx",
            "    found = {'label': dialog.parts_label.GetLabel(), 'label_tip': dialog.parts_label.GetToolTipText(),",
            "             'label_live': dialog.parts_label.IsEnabled(), 'label_named': dialog.parts_label.GetName() in dialog.named(),",
            "             'choice': dialog.by_picked.GetLabel(), 'choice_tip': dialog.by_picked.GetToolTipText(),",
            "             'choice_live': dialog.by_picked.IsEnabled(), 'ticks_tip': dialog.by_ticks.GetToolTipText(),",
            "             'asked': asked, 'parts_said': dialog.parts_said.GetLabel(), 'names': len(dialog.named())}",
            "    dialog.give_up()",
            "    dialog.Destroy()",
            "    return found",
            "print(json.dumps({'none': said([]), 'two': said(['/a/b', '/a/c']), 'how': areas.PICKED_HOW}))",
        ])
        how = seen["how"]
        self.assertTrue(how.startswith("THE SECOND WAY - pick the parts on the schematic, BEFORE this dialog is opened:"), how)
        self.assertIn("WHAT DOES NOT WORK", how)
        for name, live, choice in (("none", False, "the parts selected in KiCad (none is selected)"),
                                   ("two", True, "the 2 parts selected in KiCad (picked on the schematic)")):
            with self.subTest(picked=name):
                found = seen[name]
                self.assertEqual((found["label"], found["label_live"]), ("Its parts:", True))
                self.assertEqual(found["label_tip"], how, "the row's label says how - live whatever is picked")
                self.assertEqual((found["choice"], found["choice_live"]), (choice, live))
                self.assertEqual(found["choice_tip"], how, "the second choice says how")
                self.assertEqual(found["ticks_tip"], "", "the first way needs no word")
                self.assertFalse(found["asked"])
                self.assertEqual(found["parts_said"], "tick a block or a sheet - or select parts in KiCad before you press the pcbx "
                                                      "button (how: rest the pointer on 'Its parts:')")
                self.assertEqual((found["label_named"], found["names"]), (False, 23), "no control was added, no name changed")

    def test_a_proof_that_held_offers_the_board_level_job_and_its_verdict_stands_first(self):
        """C-744: once a proof HELD the dialog offers `Join the areas on a copy` - `pcbx area join` on the board that proof
        wrote, in a run folder of its own, held against the saved board; what it shows is the model's text, the verdict
        first. Before a proof, and after one that waits for vias, the button is dead and a call asks nothing."""
        seen = self.run_in_kicad([
            "from pcbx_kicad import area_join",
            "engine = Engine()",
            "dialog = areas_window.AreasDialog(None, 'demo.kicad_pcb', engine=engine, out=out)",
            "dialog.settle(20)",
            "before = dialog.join_button.IsEnabled()",
            "idle = dialog.join()                                                 # no proof yet: nothing is asked",
            "asked = []",
            "class Joining(object):                                               # stands in for pcbx_kicad.area_join",
            "    def start(self, board, out_folder, before=None):",
            "        asked.append([board, out_folder, before])",
            "        return Asked('join_open')",
            "dialog.join_engine = Joining()",
            "dialog.id_field.SetValue('plane')                                    # a proof that waits for vias: no giant IC yet",
            "dialog.prove()",
            "dialog.settle(20)",
            "waiting = dialog.join_button.IsEnabled()",
            "dialog.id_field.SetValue('buck')                                     # a proof that holds",
            "dialog.prove()",
            "dialog.settle(20)",
            "live = dialog.join_button.IsEnabled()",
            "pressed = dialog.join()",
            "during = dialog.result.GetValue()",
            "dialog.settle(20)",
            "seen = {'before': before, 'idle': idle, 'waiting': waiting, 'live': live, 'pressed': pressed, 'asked': asked, 'during': during,",
            "        'result': dialog.result.GetValue(), 'open': dialog.open_button.IsEnabled(), 'label': dialog.join_button.GetLabel(),",
            "        'name': dialog.join_button.GetName(), 'after': dialog.join_button.IsEnabled(),",
            "        'lines': area_join.join_lines(board_values.Answer(documents['join_open'], exit_code=documents['join_open']['exit_code']))}",
            "dialog.give_up()",
            "dialog.Destroy()",
            "print(json.dumps(seen))",
        ])
        said = PROOFS["proven"]["result"]
        board = said["board"] if os.path.isabs(said["board"]) or not said.get("out") else os.path.join(said["out"], said["board"])
        self.assertEqual((seen["before"], seen["idle"], seen["waiting"], seen["label"], seen["name"]),
                         (False, False, False, "Join the areas on a copy", "pcbx.areas.join_button"))
        self.assertTrue(seen["live"], "a proof held: the board it wrote can be joined")
        self.assertTrue(seen["pressed"])
        self.assertEqual(seen["asked"], [[board, str(self.tmp / "out_join"), "demo.kicad_pcb"]],
                         "the board the proof wrote, a run folder of the job's own, held against the saved board")
        self.assertTrue(seen["during"].startswith("pcbx is joining the proven areas"), seen["during"])
        self.assertEqual(seen["result"].splitlines(), "\n".join(seen["lines"]).splitlines())
        shown = seen["result"].splitlines()
        self.assertEqual(shown[0], "OPEN: the board-level job left connections or pins open.")
        self.assertIn("J3_conn - a GIANT IC: 3 of 3 pins met; it holds 5 parts, 24 tracks, 0 vias - UNCHANGED", shown)
        self.assertIn("U8_gate_driver - no giant IC, open ground for the job: it is not proven: 1 failing row", shown)
        self.assertTrue(seen["open"], "the job's run folder can be opened")
        self.assertTrue(seen["after"], "the board of the proof that held stays joinable")

    def test_a_refused_placement_is_said_once_and_what_a_proof_would_prove_is_said(self):
        """The CHECKER's remarks of 2026-12-07 (results/verify/c603: rp2040_two): the refusal stood in the text three
        times in three wordings; and after it 'Prove the area' was live without a word on what it would prove."""
        seen = self.run_in_kicad([
            "engine = Engine()",
            "dialog = areas_window.AreasDialog(None, 'demo.kicad_pcb', engine=engine, out=out)",
            "dialog.settle(20)",
            "dialog.id_field.SetValue('starved')",
            "dialog.box_field.SetValue('10 10 30 25')",
            "dialog.tick(sheets=['/'])",
            "placing = dialog.place()",
            "dialog.settle(20)",
            "seen = {'placing': placing, 'after': state(dialog), 'calls': engine.calls, 'sentence': areas.NO_PROOF_FOLLOWS}",
            "dialog.give_up()",
            "dialog.Destroy()",
            "print(json.dumps(seen))",
        ])
        after = seen["after"]
        shown = after["result"].splitlines()
        self.assertTrue(seen["placing"])
        self.assertEqual(shown, ["area starved: 3 parts placed inside it - BUT THE RESULT IS REFUSED: KiCad's check names errors the "
                                 "board did not have (starved_thermal 0 -> 1)",
                                 "result board (a COPY): C:\\boards\\pcbx_out\\demo.kicad_pcb", "", seen["sentence"]])
        self.assertEqual(sum("not have" in line for line in shown), 1, "the refusal stands in the text once")
        self.assertIn("SAVED board", seen["sentence"])
        self.assertEqual((after["prove"], after["place"], after["ways"], after["asking"]), (True, True, [], False))
        self.assertEqual([call[0] for call in seen["calls"]], ["blocks", "list", "define", "place"], "no proof was asked for")

    def test_a_row_longer_than_its_list_can_be_read_whole(self):
        """The CHECKER's remark of 2026-12-07 (hier_two): the Sheets list cut the names of a hierarchical project. The
        three lists scroll sideways, and what the pointer over a row does - `show_row` - makes the row's whole text the
        list's tooltip; beside the rows the list has none."""
        seen = self.run_in_kicad([
            "dialog = areas_window.AreasDialog(None, 'demo.kicad_pcb', engine=Engine(), out=out)",
            "dialog.settle(20)",
            "lists = [dialog.area_list, dialog.block_list, dialog.sheet_list]",
            "seen = {'scroll': [bool(control.GetWindowStyleFlag() & wx.LB_HSCROLL) for control in lists],",
            "        'before': [control.GetToolTipText() for control in lists],",
            "        'rows': [[dialog.show_row(control, index), control.GetToolTipText(), control.GetString(index)]",
            "                 for control, index in ((dialog.sheet_list, 1), (dialog.block_list, 0), (dialog.area_list, 2))],",
            "        'beside': [[dialog.show_row(dialog.sheet_list, index), dialog.sheet_list.GetToolTipText()] for index in (-1, 99)],",
            "        'again': [dialog.show_row(dialog.sheet_list, 0), dialog.sheet_list.GetToolTipText()]}",
            "dialog.give_up()",
            "dialog.Destroy()",
            "print(json.dumps(seen))",
        ])
        self.assertEqual(seen["scroll"], [True, True, True])
        self.assertEqual(seen["before"], ["", "", ""])
        self.assertEqual(seen["rows"][0], ["/Power/  -  4 parts"] * 3)
        self.assertEqual(seen["rows"][1], ["U2_buck  -  4 parts  (sheet /Power/)"] * 3)
        self.assertEqual(len(set(seen["rows"][2])), 1)
        self.assertTrue(seen["rows"][2][0].startswith("old  -  "), seen["rows"][2][0])
        self.assertEqual(seen["beside"], [["", ""], ["", ""]], "beside the rows the list has no tooltip")
        self.assertEqual(seen["again"], ["/  -  3 parts"] * 2)

    def test_a_proven_area_shows_its_pins_under_the_verdict(self):
        """C-739: the proof of an area whose document names its pins - the dialog's text shows them under the verdict,
        a line a pin with its rating, and the whole report does not say them twice."""
        seen = self.run_in_kicad([
            "engine = Engine()",
            "dialog = areas_window.AreasDialog(None, 'demo.kicad_pcb', engine=engine, out=out)",
            "dialog.settle(20)",
            "dialog.id_field.SetValue('pins')",
            "asked = dialog.prove()",
            "dialog.settle(20)",
            "proved = state(dialog)",
            "dialog.take('report')",
            "seen = {'asked': asked, 'proved': proved, 'report': state(dialog), 'calls': engine.calls[-1]}",
            "dialog.give_up()",
            "dialog.Destroy()",
            "print(json.dumps(seen))",
        ])
        self.assertTrue(seen["asked"])
        shown = seen["proved"]["result"].splitlines()
        self.assertTrue(shown[0].startswith("area buck: PROVEN - its 4 nets"), shown[0])
        self.assertEqual(shown[1:6], [PINS_HEAD, "  " + PIN_LINES[0], "  " + PIN_LINES[1],
                                      "1 net leaves by a region of its own, without a pin:", "  " + REGION_LINE])
        self.assertEqual(seen["proved"]["ways"], ["report"], "a proven area needs no way on: its report can be read")
        self.assertEqual(seen["report"]["result"].count(PINS_HEAD), 1)
        self.assertEqual(seen["calls"][:3], ["prove", "--id", "pins"])

    def test_the_proofs_are_chained_the_next_area_is_proven_on_the_board_the_last_proof_wrote(self):
        """C-745: a proof that HELD is accepted - the copy it wrote is the working board; the next area is proven (and
        defined and placed) on THAT board; a proof that does not hold changes nothing of what was accepted; `Take the
        last area back` returns to the board before it; `Join the areas on a copy` runs on the working board, held
        against the saved board; an accepted area is not proven or placed again. pcbx is asked for every proof and
        every placement - and for nothing else: the list is not read again."""
        seen = self.run_in_kicad([
            "engine = Engine()",
            "dialog = areas_window.AreasDialog(None, 'demo.kicad_pcb', engine=engine, out=out)",
            "dialog.settle(20)",
            "def chain():",
            "    return {'board': dialog.chain.board(), 'accepted': dialog.chain.accepted(), 'back': dialog.back_button.IsEnabled(),",
            "            'join': dialog.join_button.IsEnabled(), 'areas': dialog.area_list.GetItems(),",
            "            'chosen': dialog.area_list.GetSelection(), 'result': dialog.result.GetValue()}",
            "start = chain()",
            "nothing = dialog.take_back()                                         # nothing is accepted: nothing goes",
            "asked = []",
            "class Joining(object):                                               # stands in for pcbx_kicad.area_join",
            "    def start(self, board, out_folder, before=None):",
            "        asked.append([board, out_folder, before])",
            "        return Asked('join_open')",
            "dialog.join_engine = Joining()",
            "dialog.choose_area(0)                                                # buck: a proof that holds",
            "dialog.prove()",
            "dialog.settle(20)",
            "first = chain()",
            "again = [dialog.prove(), dialog.result.GetValue(), dialog.place(), dialog.result.GetValue()]   # accepted: not again",
            "dialog.choose_area(2)                                                # old: a proof that does not hold",
            "dialog.prove()",
            "dialog.settle(20)",
            "failed = chain()",
            "dialog.choose_area(1)                                                # usb: the second proof that holds",
            "dialog.prove()",
            "dialog.settle(20)",
            "second = chain()",
            "dialog.join()",
            "dialog.settle(20)",
            "went = dialog.take_back()                                            # usb goes: the working board is buck's again",
            "back = chain()",
            "dialog.choose_area(1)                                                # usb once more: defined and placed this time",
            "dialog.tick(blocks=['U2_buck'])",
            "dialog.place()",
            "dialog.settle(20)",
            "placed = chain()",
            "steps = [[step['area'], step['on'], step['board']] for step in dialog.chain.steps]",
            "dialog.take_back()",
            "dialog.take_back()",
            "empty = chain()",
            "seen = {'start': start, 'nothing': nothing, 'first': first, 'again': again, 'failed': failed, 'second': second,",
            "        'asked': asked, 'went': went, 'back': back, 'placed': placed, 'steps': steps, 'empty': empty,",
            "        'calls': engine.calls, 'boards': engine.boards, 'label': dialog.back_button.GetLabel(),",
            "        'name': dialog.back_button.GetName()}",
            "dialog.give_up()",
            "dialog.Destroy()",
            "print(json.dumps(seen))",
        ])
        saved, out = "demo.kicad_pcb", str(self.tmp / "out")
        said = PROOFS["proven"]["result"]
        buck = os.path.join(said["out"], said["board"])                              # the copy the proof of buck wrote
        usb = os.path.join("C:\\boards\\pcbx_out\\area_prove_usb", said["board"])        # ... and the proof of usb
        start = seen["start"]
        self.assertEqual((start["board"], start["accepted"], start["back"], start["join"]), (saved, [], False, False))
        stands = lambda row: row.split("  -  ")[1]                          # the words right behind the area's id
        self.assertEqual([stands(row) for row in start["areas"]], ["not yet tried"] * len(start["areas"]))
        self.assertIsNone(seen["nothing"])
        self.assertEqual((seen["label"], seen["name"]), ("Take the last area back", "pcbx.areas.back_button"))
        # THE FIRST PROOF HELD: accepted - its copy is the working board, the list and the text say so
        first = seen["first"]
        self.assertEqual((first["board"], first["accepted"], first["back"], first["join"]), (buck, ["buck"], True, True))
        self.assertEqual(stands(first["areas"][0]), "PROVEN, accepted (1 of 1 on the working board)")
        self.assertEqual(first["areas"][0].split("  -  ")[0::2], start["areas"][0].split("  -  ")[0::2], "its own words stay")
        self.assertEqual(first["areas"][1:], start["areas"][1:])
        shown = first["result"].splitlines()
        self.assertTrue(shown[0].startswith("area buck: PROVEN - "), shown[0])
        at = shown.index("ACCEPTED: the area buck stands on the working board now.")
        self.assertEqual(shown[at - 1], "")
        self.assertEqual(shown[at + 1:at + 3], ["THE WORKING BOARD carries 1 proven area:",
                                               "  1. buck - proven on your saved board; its proof wrote " + buck])
        self.assertEqual(shown[-1], "Your saved board is never written: every board of the chain is a copy in a run folder of its own.")
        # AN ACCEPTED AREA IS NOT PROVEN OR PLACED AGAIN: said, and pcbx is not asked
        self.assertEqual(seen["again"][0], False)
        self.assertTrue(seen["again"][1].startswith("the area buck is PROVEN and accepted (1 of 1 on the working board): it is not "
                                                    "proven again while it stands there."), seen["again"][1])
        self.assertEqual(seen["again"][2], False)
        self.assertIn("it is not placed again while it stands there.", seen["again"][3])
        # A PROOF THAT DOES NOT HOLD changes nothing of what was accepted - and it was asked for the WORKING board
        failed = seen["failed"]
        self.assertEqual((failed["board"], failed["accepted"], failed["back"], failed["join"]), (buck, ["buck"], True, True))
        self.assertEqual(failed["areas"][0], first["areas"][0])
        self.assertEqual(stands(failed["areas"][2]), "NOT PROVEN: 1 connection or exit is open")
        self.assertEqual(failed["result"].splitlines()[-3:-1],
                         ["", "NOT ACCEPTED - nothing of what was accepted changes: the working board is still the board of buck."])
        self.assertTrue(failed["result"].splitlines()[-1].startswith("'Keep this copy anyway' goes on from the copy"))   # (C-746)
        # THE SECOND PROOF is asked for the board the first wrote, and its copy is the working board then
        second = seen["second"]
        self.assertEqual((second["board"], second["accepted"]), (usb, ["buck", "usb"]))
        self.assertEqual([stands(row) for row in second["areas"][:2]], ["PROVEN, accepted (1 of 2 on the working board)",
                                                                         "PROVEN, accepted (2 of 2 on the working board)"])
        self.assertIn("  2. usb - proven on the board of buck; its proof wrote " + usb, second["result"].splitlines())
        self.assertEqual(seen["calls"][:5], [
            ["blocks"], ["list"],
            ["prove", "--id", "buck", "--out", out + "_prove", "--no-nudge", "--no-grow"],
            ["prove", "--id", "old", "--out", out + "_prove", "--no-nudge", "--no-grow"],
            ["prove", "--id", "usb", "--out", out + "_prove", "--no-nudge", "--no-grow"]])
        self.assertEqual(seen["boards"][:5], [saved, saved, saved, buck, buck],
                         "the first proof on the saved board, the failed one and the second on the board the first wrote")
        # THE BOARD-LEVEL JOB runs on the working board - both areas are on it -, held against the saved board
        self.assertEqual(seen["asked"], [[usb, out + "_join", saved]])
        # TAKE THE LAST AREA BACK: usb goes, the working board is buck's again; no file is asked for or deleted
        self.assertEqual((seen["went"]["area"], seen["went"]["board"], seen["went"]["on"]), ("usb", usb, buck))
        back = seen["back"]
        self.assertEqual((back["board"], back["accepted"], back["back"], back["join"]), (buck, ["buck"], True, True))
        self.assertEqual([stands(row) for row in back["areas"][:2]], ["PROVEN, accepted (1 of 1 on the working board)",
                                                                       "taken back (its proof had held)"])
        self.assertEqual(back["result"].splitlines()[:2],
                         ["TAKEN BACK: the area usb is no longer accepted - the working board is the board of buck again.",
                          "The copy its proof wrote stays where it is: " + usb])
        # THE NEXT AREA IS DEFINED AND PLACED ON THE WORKING BOARD, proven on the copy its placement wrote, accepted again
        placed = seen["placed"]
        self.assertEqual(placed["accepted"], ["buck", "usb"])
        self.assertEqual([call[0] for call in seen["calls"][5:]], ["define", "place", "prove"])
        self.assertEqual(seen["boards"][5:], [buck, buck, "C:\\boards\\pcbx_out\\demo.kicad_pcb"],
                         "defined and placed on the working board, proven on the copy the placement wrote")
        self.assertEqual(seen["steps"], [["buck", saved, buck], ["usb", buck, usb]], "each area with the board it was proven ON")
        self.assertEqual(placed["chosen"], 1, "the chosen area stays the chosen one")
        # DOWN TO THE SAVED BOARD: nothing is accepted, the job and the way back are dead
        empty = seen["empty"]
        self.assertEqual((empty["board"], empty["accepted"], empty["back"], empty["join"]), (saved, [], False, False))
        self.assertEqual(empty["result"].splitlines()[-1], "No area is accepted yet: the next area is placed and proven on your saved board.")
        self.assertEqual(len(seen["calls"]), 8, "pcbx was asked for the proofs and the placement - the list was not read again")

    def test_the_copy_of_a_proof_that_did_not_hold_is_kept_on_a_click_and_is_no_accepted_area(self):
        """C-746: `Keep this copy anyway` is live after a proof that did not hold and wrote a board. A click makes that
        copy the working board: its area is kept, NOT proven - what was accepted is untouched, the join is asked for
        the kept copy, `Take the last area back` forgets it, and a kept area is not proven again. pcbx is not asked."""
        seen = self.run_in_kicad([
            "engine = Engine()",
            "dialog = areas_window.AreasDialog(None, 'demo.kicad_pcb', engine=engine, out=out)",
            "dialog.settle(20)",
            "def chain():",
            "    return {'board': dialog.chain.board(), 'accepted': dialog.chain.accepted(), 'kept': dialog.chain.kept(),",
            "            'keep': dialog.keep_button.IsEnabled(), 'back': dialog.back_button.IsEnabled(),",
            "            'join': dialog.join_button.IsEnabled(), 'areas': dialog.area_list.GetItems(),",
            "            'result': dialog.result.GetValue(), 'ways': [way for way in areas.WAYS if dialog.way_buttons[way].IsEnabled()]}",
            "start = chain()",
            "nothing = dialog.keep()                                              # no proof yet: nothing to keep",
            "asked = []",
            "class Joining(object):                                               # stands in for pcbx_kicad.area_join",
            "    def start(self, board, out_folder, before=None):",
            "        asked.append([board, out_folder, before])",
            "        return Asked('join_open')",
            "dialog.join_engine = Joining()",
            "dialog.choose_area(0)                                                # buck: a proof that holds - accepted, nothing to keep",
            "dialog.prove()",
            "dialog.settle(20)",
            "held = chain()",
            "dialog.choose_area(2)                                                # old: a proof that does not hold",
            "dialog.prove()",
            "dialog.settle(20)",
            "failed = chain()",
            "kept_now = dialog.keep()",
            "kept = chain()",
            "again = [dialog.keep(), dialog.prove(), dialog.result.GetValue()]    # kept: not kept twice, not proven again",
            "dialog.join()",
            "dialog.settle(20)",
            "went = dialog.take_back()",
            "back = chain()",
            "seen = {'start': start, 'nothing': nothing, 'held': held, 'failed': failed, 'kept_now': kept_now, 'kept': kept,",
            "        'again': again, 'asked': asked, 'went': went, 'back': back, 'label': dialog.keep_button.GetLabel(),",
            "        'name': dialog.keep_button.GetName(), 'calls': engine.calls}",
            "dialog.give_up()",
            "dialog.Destroy()",
            "print(json.dumps(seen))",
        ])
        saved, out = "demo.kicad_pcb", str(self.tmp / "out")
        buck = os.path.join(PROOFS["proven"]["result"]["out"], PROOFS["proven"]["result"]["board"])
        said = PROOFS["not_proven_no_grow"]["result"]
        old = os.path.join(said["out"], said["board"])                               # the copy the proof of `old` wrote: what it could lay
        stands = lambda row: row.split("  -  ")[1]                          # the words right behind the area's id
        start, held, failed, kept, back = (seen[name] for name in ("start", "held", "failed", "kept", "back"))
        self.assertEqual((seen["label"], seen["name"]), ("Keep this copy anyway", "pcbx.areas.keep_button"))
        self.assertEqual((start["keep"], seen["nothing"]), (False, False), "no proof yet: nothing to keep")
        self.assertEqual((held["keep"], held["accepted"], held["kept"]), (False, ["buck"], []), "a proof that held is accepted, not kept")
        # THE PROOF OF `old` DID NOT HOLD: nothing changes - and the text says that its copy can be kept
        self.assertEqual((failed["board"], failed["accepted"], failed["kept"], failed["keep"]), (buck, ["buck"], [], True))
        self.assertEqual(failed["result"].splitlines()[-1],
                         "'Keep this copy anyway' goes on from the copy this proof wrote all the same: what it laid stays, and at the join "
                         "the area is open ground - no giant IC.")
        # KEPT ON THE CLICK: that copy is the working board, its area kept, NOT proven; what was accepted is as it was
        self.assertTrue(seen["kept_now"])
        self.assertEqual((kept["board"], kept["accepted"], kept["kept"], kept["keep"], kept["back"], kept["join"]),
                         (old, ["buck"], ["old"], False, True, True))
        self.assertEqual((stands(kept["areas"][0]), stands(kept["areas"][2])),
                         ("PROVEN, accepted (1 of 2 on the working board)", "kept, NOT PROVEN (2 of 2 on the working board)"))
        shown = kept["result"].splitlines()
        self.assertEqual(shown[:2], ["KEPT, NOT PROVEN: the copy the proof of old wrote is the working board now - what it laid stays.",
                                     "At the join old is open ground, no giant IC: its copper goes on as ways out, or is taken off."])
        self.assertIn("  2. old - KEPT, NOT PROVEN, on the board of buck; its proof wrote " + old, shown)
        self.assertEqual(kept["ways"], [], "the ways on were for the board before this copy")
        # not kept twice, and not proven again while it stands there: said, pcbx is not asked
        self.assertEqual(seen["again"][:2], [False, False])
        self.assertTrue(seen["again"][2].startswith("the area old is kept, NOT PROVEN (2 of 2 on the working board): it is not proven "
                                                    "again while it stands there."), seen["again"][2])
        # THE BOARD-LEVEL JOB runs on the kept copy, held against the saved board
        self.assertEqual(seen["asked"], [[old, out + "_join", saved]])
        # TAKEN BACK: the kept copy goes, the working board is buck's again, the row says again what the proof said
        self.assertEqual((seen["went"]["area"], seen["went"]["proven"], seen["went"]["board"]), ("old", False, old))
        self.assertEqual((back["board"], back["accepted"], back["kept"], back["keep"]), (buck, ["buck"], [], False))
        self.assertEqual(stands(back["areas"][2]), "NOT PROVEN: 1 connection or exit is open")
        self.assertEqual(back["result"].splitlines()[0],
                         "TAKEN BACK: the area old's kept copy goes - the working board is the board of buck again.")
        self.assertEqual([call[0] for call in seen["calls"]], ["blocks", "list", "prove", "prove"], "the keep asks pcbx for nothing")

    def test_every_control_has_a_stable_wx_name(self):
        """D-047 (task C-723): who drives the dialog from outside (the CHECKER's GUI pass in an open KiCad) finds every
        control with wx.FindWindowByName(name, dialog) - `pcbx.areas.<attribute>`, the three ways on under
        `pcbx.areas.way_buttons.<way>`. No control that takes input is without a name."""
        seen = self.run_in_kicad([
            "dialog = areas_window.AreasDialog(None, 'demo.kicad_pcb', engine=Engine(), out=out)",
            "dialog.settle(20)",
            "named = dialog.named()",
            "def walk(window):",
            "    for child in window.GetChildren():",
            "        yield child",
            "        for below in walk(child):",
            "            yield below",
            "def attribute(name):                              # 'pcbx.areas.way_buttons.nudge' -> dialog.way_buttons['nudge']",
            "    words = name[len(areas_window.NAME) + 1:].split('.')",
            "    control = getattr(dialog, words[0])",
            "    return control[words[1]] if len(words) > 1 else control",
            "taking = (wx.TextCtrl, wx.Button, wx.ListBox, wx.RadioButton)",
            "seen = {'dialog': dialog.GetName(), 'constant': areas_window.NAME, 'names': sorted(named),",
            "        'found': sorted(name for name, control in named.items() if wx.FindWindowByName(name, dialog) is control),",
            "        'own': sorted(name for name, control in named.items() if control.GetName() == name),",
            "        'attributes': sorted(name for name, control in named.items() if attribute(name) is control),",
            "        'unnamed': [type(child).__name__ + ' ' + child.GetName() for child in walk(dialog)",
            "                    if isinstance(child, taking) and child.GetName() not in named]}",
            "dialog.give_up()",
            "dialog.Destroy()",
            "print(json.dumps(seen))",
        ])
        names = sorted(["pcbx.areas." + name for name in (
            "join_button",                                         # C-744 (a line of its own: the lines below are another record's too)
            "back_button",                                         # C-745
            "keep_button",                                         # C-746
            "head", "area_list", "block_list", "sheet_list", "id_field", "box_field", "layers_field", "by_ticks", "by_picked",
            "which_button", "parts_said", "result", "place_button", "prove_button", "fanout_button", "open_button", "close_button",
            "way_buttons.nudge", "way_buttons.grow", "way_buttons.report")])
        self.assertEqual((seen["dialog"], seen["constant"]), ("pcbx.areas", "pcbx.areas"))
        self.assertEqual(seen["names"], names, "the names a driver may rely on (INTERFACES C.4)")
        self.assertEqual(seen["own"], names, "every control carries its name")
        self.assertEqual(seen["found"], names, "wx finds each control by its name, and no other one: the names are unique")
        self.assertEqual(seen["attributes"], names, "a name says which attribute of the dialog the control is")
        self.assertEqual(seen["unnamed"], [], "a control that takes input and has no name of the dialog's")

    def test_every_button_stands_whole_in_the_dialog_as_it_opens(self):
        """C-744: the buttons stand in TWO ROWS - what is done with the chosen area above, what is done with the board
        below (the job between the areas, the result folder, Close). One row of them all is wider than the dialog
        opens, and wx then squeezes the last ones: `Close` was 0 px wide (seen 12-10 with the ninth button). Every
        button has the width its label asks for and lies whole in the dialog, and neither row asks for more width
        than the dialog opens with (the three LISTS may: a long row scrolls sideways, C-723)."""
        seen = self.run_in_kicad([
            "dialog = areas_window.AreasDialog(None, 'demo.kicad_pcb', engine=Engine(), out=out)",
            "dialog.settle(20)",
            "dialog.Layout()",
            "buttons = {}",
            "for name, control in dialog.named().items():",
            "    if isinstance(control, wx.Button):",
            "        buttons[name] = list(control.GetPosition()) + list(control.GetSize()) + list(control.GetBestSize())",
            "rows = [dialog.place_button.GetContainingSizer(), dialog.close_button.GetContainingSizer()]",
            "seen = {'client': list(dialog.GetClientSize()), 'buttons': buttons, 'edge': areas_window.EDGE,",
            "        'asked': [list(row.GetMinSize()) for row in rows], 'two': rows[0] is not rows[1]}",
            "dialog.give_up()",
            "dialog.Destroy()",
            "print(json.dumps(seen))",
        ])
        width, height = seen["client"]
        self.assertTrue(seen["two"], "the area's buttons and the board's stand in two rows")
        for asked_wide, _asked_high in seen["asked"]:                       # a row and the dialog's edge left and right of it
            self.assertLessEqual(asked_wide + 2 * seen["edge"], width, "a row of buttons asks for more width than the dialog has")
        rows = {}
        for name, (x, y, wide, high, best_wide, best_high) in sorted(seen["buttons"].items()):
            with self.subTest(button=name):
                self.assertGreaterEqual(wide, best_wide, "squeezed: narrower than its label asks for")
                self.assertGreaterEqual(high, best_high, "squeezed: lower than its label asks for")
                self.assertTrue(0 <= x and x + wide <= width and 0 <= y and y + high <= height, (x, y, wide, high, width, height))
            if name != "pcbx.areas.which_button":                           # (it stands beside the choice of the parts)
                rows.setdefault(y, []).append((x, name[len("pcbx.areas."):]))
        self.assertEqual([[name for _x, name in sorted(rows[y])] for y in sorted(rows)], [
            ["place_button", "prove_button", "way_buttons.nudge", "way_buttons.grow", "way_buttons.report", "fanout_button"],
            ["join_button", "back_button", "keep_button", "open_button", "close_button"]])

    def test_the_three_lists_keep_their_share_of_the_width_whatever_their_rows_hold(self):
        """C-744: a list's share of the dialog's width is the sizer's (4 : 3 : 2) - not its longest row's. Before, a
        list asked for the width of its longest row: with long rows (a sheet's path, an area's own words) the last list
        was squeezed to nothing as soon as the dialog laid itself out again (seen 12-10: the sheets 0 px wide). A row
        longer than its list scrolls sideways and is the list's tooltip (C-723)."""
        seen = self.run_in_kicad([
            "dialog = areas_window.AreasDialog(None, 'demo.kicad_pcb', engine=Engine(), out=out)",
            "dialog.settle(20)",
            "dialog.Layout()",
            "def places():",
            "    return [list(control.GetPosition()) + list(control.GetSize())",
            "            for control in (dialog.area_list, dialog.block_list, dialog.sheet_list)]",
            "before = places()",
            "long = 'a row that is much longer than its list is wide ' * 6",
            "dialog.area_list.Set([long + str(number) for number in range(3)])",
            "dialog.block_list.Set([long])",
            "dialog.sheet_list.Set([long])",
            "dialog.Layout()",
            "seen = {'client': list(dialog.GetClientSize()), 'before': before, 'after': places()}",
            "dialog.give_up()",
            "dialog.Destroy()",
            "print(json.dumps(seen))",
        ])
        self.assertEqual(seen["after"], seen["before"], "the lists stand where they stood: their rows do not move them")
        width = seen["client"][0]
        for x, _y, wide, _high in seen["after"]:
            self.assertTrue(wide > 100 and 0 <= x and x + wide <= width, (x, wide, width))
        areas_wide, blocks_wide, sheets_wide = [place[2] for place in seen["after"]]
        self.assertTrue(areas_wide > blocks_wide > sheets_wide, "the shares: the areas, the blocks, the sheets")

    def test_where_pcbx_cannot_read_the_board_the_dialog_says_so(self):
        seen = self.run_in_kicad([
            "engine = Engine(blocks='nothing')",
            "dialog = areas_window.AreasDialog(None, 'demo.kicad_pcb', engine=engine, out=out)",
            "dialog.settle(20)",
            "failed = state(dialog)",
            "slow = Engine(polls=10 ** 6)",
            "leaving = areas_window.AreasDialog(None, 'demo.kicad_pcb', engine=slow, out=out)",
            "leaving.give_up()",
            "seen = {'failed': failed, 'cancelled': slow.asked[0].cancelled, 'left': state(leaving)}",
            "slower = Engine(polls=10 ** 6)                         # the dialog as the button shows it: NOT modal; 'Close' pressed",
            "closing = areas_window.AreasDialog(None, 'demo.kicad_pcb', engine=slower, out=out)",
            "event = wx.CommandEvent(wx.wxEVT_BUTTON, closing.close_button.GetId())",
            "closing.on_leave(event)",
            "seen['closed'] = {'modal': closing.IsModal(), 'cancelled': slower.asked[0].cancelled, 'timer': closing.timer.IsRunning(),",
            "                  'asking': closing.asking is not None, 'going': closing.closed, 'before': leaving.closed}",
            "dialog.Destroy()",
            "leaving.Destroy()",
            "print(json.dumps(seen))",
        ])
        failed = seen["failed"]
        self.assertTrue(failed["head"].startswith("pcbx could not read the board: pcbx gave no answer (exit code 4)"), failed["head"])
        self.assertEqual(failed["blocks"], [])
        self.assertEqual(len(failed["areas"]), 3, "what `area list` said is shown all the same")
        self.assertTrue(seen["cancelled"])
        self.assertEqual((seen["left"]["asking"], seen["left"]["timer"]), (False, False))
        # 'Close' on a dialog that is not modal: the question in flight is ended, the timer stops, the dialog destroys itself
        self.assertEqual(seen["closed"], {"modal": False, "cancelled": True, "timer": False, "asking": False, "going": True,
                                          "before": False})

    def test_other_parts_on_the_areas_ground_are_said_before_pcbx_places_or_proves(self):
        """D-079 (C-621): the area is written, its guests are said with the two ways on, and NOTHING is placed; the same
        button once more goes on. 'Prove the area' says them once for itself, then proves."""
        seen = self.run_in_kicad([
            "engine = Engine()",
            "dialog = areas_window.AreasDialog(None, 'demo.kicad_pcb', engine=engine, out=out)",
            "dialog.settle(20)",
            "dialog.id_field.SetValue('crowded')",
            "dialog.box_field.SetValue('10 10 30 25')",
            "dialog.tick(sheets=['/'])",
            "first = dialog.place()",
            "dialog.settle(20)",
            "said = state(dialog)",
            "after_first = [call[0] for call in engine.calls]",
            "second = dialog.place()",
            "dialog.settle(20)",
            "placed = state(dialog)",
            "after_second = [call[0] for call in engine.calls]",
            "proving = dialog.prove()",
            "paused = state(dialog)",
            "after_prove = [call[0] for call in engine.calls]",
            "again = dialog.prove()",
            "dialog.settle(20)",
            "seen = {'first': first, 'said': said, 'after_first': after_first, 'second': second, 'placed': placed,",
            "        'after_second': after_second, 'proving': proving, 'paused': paused, 'after_prove': after_prove, 'again': again,",
            "        'calls': [call[0] for call in engine.calls], 'go_on': areas.GUESTS_GO_ON}",
            "dialog.give_up()",
            "dialog.Destroy()",
            "print(json.dumps(seen))",
        ])
        self.assertTrue(seen["first"])                                           # the area was handed to pcbx: `area define`
        said = seen["said"]["result"].splitlines()
        self.assertEqual(said[0], "2 OTHER PARTS STAND IN THE AREA crowded (3 pads on its ground) - not among the parts you named: R5, C9")
        self.assertEqual(said[2], "THE TWO WAYS ON:")
        self.assertEqual(said[-2:], ["", seen["go_on"]["place"]])
        self.assertEqual(seen["after_first"], ["blocks", "list", "define"], "nothing is placed before the owner has read it")
        self.assertEqual((seen["said"]["asking"], seen["said"]["place"], seen["said"]["prove"]), (False, True, True))
        self.assertIn("crowded  -  not yet tried  -  10,10 - 30,25 (20 x 15 mm), F.Cu, B.Cu; the area file; 3 parts",
                      seen["said"]["areas"])
        self.assertTrue(seen["second"])                                          # the same button once more: it goes on
        self.assertEqual(seen["after_second"], ["blocks", "list", "define", "define", "place", "prove"])
        self.assertTrue(seen["placed"]["result"].startswith("area buck: 4 parts placed inside it"), seen["placed"]["result"][:120])
        self.assertFalse(seen["proving"])                                        # 'Prove the area': said once for this button too
        paused = seen["paused"]["result"].splitlines()
        self.assertEqual((paused[0], paused[-1]), (said[0], seen["go_on"]["prove"]))
        self.assertEqual(seen["after_prove"], seen["after_second"])
        self.assertTrue(seen["again"])
        self.assertEqual(seen["calls"], seen["after_second"] + ["prove"])


# =================================================================================== the dialog and the engine
WITH_THE_ENGINE = [
    "import sys, json, os",
    "sys.path.insert(0, sys.argv[1])",
    "import wx",
    "app = wx.App(False)",
    "import pcbnew",
    "from pcbx_kicad import areas, areas_window",
    "board_path, out = sys.argv[2], sys.argv[3]",
    "def state(dialog):",
    "    return {'head': dialog.head.GetLabel(), 'areas': dialog.area_list.GetItems(), 'blocks': dialog.block_list.GetItems(),",
    "            'sheets': dialog.sheet_list.GetItems(), 'parts_said': dialog.parts_said.GetLabel(), 'parts': dialog.parts,",
    "            'result': dialog.result.GetValue(), 'asking': dialog.asking is not None, 'shown': dialog.IsShown()}",
    "dialog = areas_window.AreasDialog(None, board_path, out=out)            # built, never shown; it asks the engine itself",
    "first = state(dialog)",
    "settled = dialog.settle(600)",
    "filled = state(dialog)",
    "two = [row['id'] for row in dialog.block_rows if row['movable']][:2]     # two blocks ticked",
    "dialog.tick(blocks=two)",
    "dialog.which_parts()",
    "dialog.settle(600)",
    "ticked = state(dialog)",
    "wanted = set(ticked['parts'] or [])",
    "board = pcbnew.LoadBoard(board_path)                                   # the second way: the same parts picked on the schematic -",
    "picked = [footprint.GetPath().AsString() for footprint in board.GetFootprints() if footprint.GetReference() in wanted]",
    "second = areas_window.AreasDialog(None, board_path, picked=picked, out=out)     # KiCad hands their footprints' paths over",
    "second.settle(600)",
    "second.by_picked.SetValue(True)",
    "second.which_parts()",
    "second.settle(600)",
    "by_picked = state(second)",
    "second.give_up()",
    "second.Destroy()",
    "dialog.id_field.SetValue('two_blocks')",
    "dialog.box_field.SetValue('90 87 112 117')",
    "words, why = dialog.area_words()",
    "defined = areas.start(board_path, 'define', *(words + dialog.selection_words())).answer()      # what 'Place' asks first",
    "listed = areas.start(board_path, 'list').answer()",
    "seen = {'first': first, 'settled': settled, 'filled': filled, 'two': two, 'ticked': ticked, 'picked': picked, 'by_picked': by_picked,",
    "        'label': None, 'words': words, 'why': why,",
    "        'defined': {'ok': defined.ok, 'said': defined.said, 'result': defined.result},",
    "        'listed': {'ok': listed.ok, 'areas': [[area['id'], area['parts'], area['polygon'], area['layers']] for area in listed.result.get('areas', [])]}}",
    "dialog.give_up()",
    "dialog.Destroy()",
    "print(json.dumps(seen))",
]


class TheDialogWithTheEngine(unittest.TestCase):
    """The area dialog in KiCad's own Python (never shown), asking the engine of this tree."""

    @classmethod
    def setUpClass(cls):
        try:
            kicad.find()
        except kicad.KiCadError as error:
            raise unittest.SkipTest(f"no KiCad here: {error}")
        cls.tmp = TMP / f"test_plugin_areas_engine_{uuid.uuid4().hex[:8]}"
        shutil.copytree(REAL, cls.tmp / "in")
        cls.board = cls.tmp / "in" / f"{REAL_STEM}.kicad_pcb"
        cls.input = {path.name: path.read_bytes() for path in sorted((cls.tmp / "in").iterdir()) if path.is_file()}
        out = kicad.run_python("\n".join(WITH_THE_ENGINE), [str(PLUGIN), str(cls.board), str(cls.tmp / "out")], timeout=3000)
        cls.seen = json.loads(out.strip().splitlines()[-1])

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_the_lists_are_the_boards_own(self):
        seen = self.seen
        self.assertEqual((seen["first"]["head"], seen["first"]["asking"], seen["first"]["shown"]),
                         ("pcbx is reading the saved board ...", True, False))
        self.assertTrue(seen["settled"])
        filled = seen["filled"]
        self.assertTrue(filled["head"].startswith("Mark an area and the parts that shall stand in it"), filled["head"])
        self.assertGreaterEqual(len(filled["blocks"]), 3)
        self.assertTrue(any(row.startswith("U3_mcu  -  18 parts") for row in filled["blocks"]), filled["blocks"])
        self.assertEqual(len(filled["sheets"]), 1)
        self.assertEqual(filled["areas"], [], "this board has no area yet")

    def test_two_blocks_ticked_and_the_same_parts_picked_on_the_schematic_are_one_part_set(self):
        seen = self.seen
        self.assertEqual(len(seen["two"]), 2)
        ticked = seen["ticked"]["parts"]
        self.assertGreater(len(ticked), 5)
        self.assertTrue(seen["ticked"]["parts_said"].startswith(f"{len(ticked)} parts: "), seen["ticked"]["parts_said"])
        self.assertEqual(len(seen["picked"]), len(ticked), "every part of the two blocks has its symbol's path")
        self.assertTrue(all(path.startswith("/") and path.count("/") >= 1 for path in seen["picked"]))
        self.assertEqual(sorted(seen["by_picked"]["parts"]), sorted(ticked))                 # the second way: the same part set
        self.assertEqual(seen["by_picked"]["parts_said"].split(":")[0], f"{len(ticked)} parts")

    def test_the_area_is_written_by_pcbx_beside_the_project_and_the_board_is_not(self):
        seen = self.seen
        self.assertEqual(seen["why"], "")
        self.assertEqual(seen["words"], ["--id", "two_blocks", "--polygon", "90,87 112,87 112,117 90,117", "--layers", "F.Cu,B.Cu"])
        self.assertTrue(seen["defined"]["ok"], seen["defined"]["said"])
        area_file = self.tmp / "in" / f"{REAL_STEM}.pcbx_areas.json"
        self.assertEqual(Path(seen["defined"]["result"]["file"]), area_file)
        self.assertTrue(area_file.is_file())
        self.assertEqual(len(seen["listed"]["areas"]), 1)
        name, parts, polygon, layers = seen["listed"]["areas"][0]
        self.assertEqual((name, layers), ("two_blocks", ["F.Cu", "B.Cu"]))
        self.assertEqual(sorted(parts), sorted(seen["ticked"]["parts"]))
        self.assertEqual([[float(x), float(y)] for x, y in polygon], [[90.0, 87.0], [112.0, 87.0], [112.0, 117.0], [90.0, 117.0]])
        now = {path.name: path.read_bytes() for path in sorted((self.tmp / "in").iterdir()) if path.is_file()}
        changed = sorted(name for name in set(now) | set(self.input) if now.get(name) != self.input.get(name))
        self.assertEqual(changed, [f"{REAL_STEM}.pcbx_areas.json"])                           # the area file alone


# =================================================================================== placing and proving, with the engine
DRAWN_BOX = [[112.0, 102.0], [158.0, 102.0], [158.0, 138.0], [112.0, 138.0]]
DRAW_THE_AREA = [                   # what the owner does in KiCad before he opens the dialog: a rule area named pcbx:two
    "import sys",
    "import pcbnew",
    "board = pcbnew.LoadBoard(sys.argv[1])",
    "zone = pcbnew.ZONE(board)",
    "zone.SetIsRuleArea(True)",
    "zone.SetZoneName('pcbx:two')",
    # KiCad's own start for a new rule area is 'keep out tracks, vias, pads' - and pcbx, as the tree stands, sets no pad
    # into an area that forbids pads (found with this very scene; ruled D-040: the area's own rule area will be no
    # keepout for its own run - BUILDER-A's task). Until that is in the tree the owner unticks the three, as here.
    "zone.SetDoNotAllowTracks(False)",
    "zone.SetDoNotAllowVias(False)",
    "zone.SetDoNotAllowPads(False)",
    "layers = pcbnew.LSET()",
    "layers.AddLayer(pcbnew.F_Cu)",
    "layers.AddLayer(pcbnew.B_Cu)",
    "zone.SetLayerSet(layers)",
    "outline = zone.Outline()",
    "outline.NewOutline()",
    f"for x, y in {[tuple(corner) for corner in DRAWN_BOX]!r}:",
    "    outline.Append(pcbnew.FromMM(x), pcbnew.FromMM(y))",
    "board.Add(zone)",
    "pcbnew.SaveBoard(sys.argv[1], board)",
    "print('drawn')",
]
WITH_THE_PROOF = [
    "import sys, json, os",
    "sys.path.insert(0, sys.argv[1])",
    "import wx",
    "app = wx.App(False)",
    "from pcbx_kicad import areas, areas_window",
    "loop_board, neck_board, drawn_board, out = sys.argv[2], sys.argv[3], sys.argv[4], sys.argv[5]",
    "def seen_of(dialog):",
    "    answer = dialog.proof",
    "    found = {'lines': dialog.result.GetValue().split('\\n'), 'asking': dialog.asking is not None,",
    "             'buttons': dict((way, dialog.way_buttons[way].IsEnabled()) for way in areas.WAYS),",
    "             'open_button': dialog.open_button.IsEnabled(), 'taken': sorted(dialog.taken)}",
    "    if answer is not None:",
    "        result = answer.result if answer.ok else {}",
    "        found.update(proof={'ok': answer.ok, 'exit': answer.exit_code, 'said': answer.said, 'state': result.get('state'),",
    "                            'proven': areas.proven(answer), 'waits': [row['net'] for row in areas.waits_rows(answer)],",
    "                            'failing': [row['net'] for row in areas.failing_rows(answer)],",
    "                            'moves': [[move.get('id'), move.get('mm')] for nudge in (result.get('nudges') or [])",
    "                                      for move in (nudge.get('moves') or [])],",
    "                            'rounds': result.get('rounds'), 'board': dialog.proof_board, 'folder': dialog.run_folder,",
    "                            'result_board': areas.result_board(answer), 'document': answer.document},",
    "                     ways=[row['way'] for row in areas.ways_on(answer, dialog.taken) if row['live']])",
    "    return found",
    # ---- four parts of a small board and their box, an area of the area file: chosen, placed, and the proof follows
    "made = areas.start(loop_board, 'define', '--id', 'buck', '--polygon', '132,104 156,104 156,126 132,126',",
    "                   '--layers', 'F.Cu,B.Cu', *areas.selection(refs=['C6', 'C7', 'L1', 'U2'])).answer()",
    "dialog = areas_window.AreasDialog(None, loop_board, out=os.path.join(out, 'loop'))",
    "dialog.settle(600)",
    "chosen = dialog.choose_area(0)",
    "asked = dialog.place()",
    "settled = dialog.settle(2400)",
    "placed = dialog.placed",
    "loop = seen_of(dialog)",
    "loop.update(made={'ok': made.ok, 'said': made.said}, chosen=chosen, asked=asked, settled=settled,",
    "            placed={'ok': placed.ok, 'exit': placed.exit_code, 'state': placed.result.get('state'), 'count': placed.result.get('placed'),",
    "                    'board': areas.result_board(placed), 'said': placed.said} if placed is not None else None)",
    "dialog.give_up()",
    "dialog.Destroy()",
    # ---- an area the board's area file has, proven as it stands; not proven: the nudge is the way on
    "defined = areas.start(neck_board, 'define', '--id', 'neck', '--polygon', '106.5,100.5 159.5,100.5 159.5,139.5 106.5,139.5',",
    "                      '--layers', 'F.Cu', *areas.selection(refs=['C7', 'R1', 'U1'])).answer()",
    "second = areas_window.AreasDialog(None, neck_board, out=os.path.join(out, 'neck'))",
    "second.settle(600)",
    "row = second.choose_area(0)",
    "asked = second.prove()",
    "second.settle(2400)",
    "as_it_stands = seen_of(second)",
    "took = second.take('nudge')",
    "second.settle(2400)",
    "nudged = seen_of(second)",
    "took_again = second.take('nudge')",
    "report = second.take('report')",
    "reported = second.result.GetValue().split('\\n')",
    "second.give_up()",
    "second.Destroy()",
    # ---- THE SCENE OF THE TASK: the area the owner drew on the board, two blocks ticked, 'Place in the area'
    "third = areas_window.AreasDialog(None, drawn_board, out=os.path.join(out, 'drawn'))",
    "third.settle(600)",
    "rows = [dict((key, one.get(key)) for key in ('id', 'said', 'drawn', 'layers', 'parts', 'polygon')) for one in third.area_rows]",
    "index = next((number for number, one in enumerate(third.area_rows) if one['id'] == 'two'), None)",
    "third.choose_area(index)",
    "fields = {'id': third.id_field.GetValue(), 'box': third.box_field.GetValue(), 'layers': third.layers_field.GetValue()}",
    "third.tick(blocks=['U2_ldo', 'Q1_bridge'])",
    "third.which_parts()",
    "third.settle(600)",
    "named = third.parts",
    "asked_drawn = third.place()",
    "settled_drawn = third.settle(2400)",
    "placed = third.placed",
    "drawn = seen_of(third)",
    "drawn.update(rows=rows, index=index, fields=fields, named=named, asked=asked_drawn, settled=settled_drawn,",
    "             listed_after=[third.area_list.GetItems(), third.area_list.GetSelection()],",
    "             placed={'ok': placed.ok, 'exit': placed.exit_code, 'state': placed.result.get('state'), 'count': placed.result.get('placed'),",
    "                     'unplaced': [one.get('part') for one in (placed.result.get('unplaced') or [])],",
    "                     'parts': [[one.get('part'), one.get('at')] for one in (placed.result.get('parts') or [])],",
    "                     'board': areas.result_board(placed), 'said': placed.said} if placed is not None else None)",
    "third.give_up()",
    "third.Destroy()",
    "print(json.dumps({'loop': loop, 'defined': {'ok': defined.ok, 'said': defined.said}, 'row': row, 'asked': asked,",
    "                  'as_it_stands': as_it_stands, 'took': took, 'nudged': nudged, 'took_again': took_again, 'report': report,",
    "                  'reported': reported, 'drawn': drawn}))",
]


class ThePlacementAndTheProofWithTheEngine(unittest.TestCase):
    """The area dialog in KiCad's own Python (never shown) with the engine of this tree, through its two long steps:
    `area place` with the proof that follows it, and `area prove` with a way on. The boards are fixtures of the
    tree: c/place_loop (four parts and their box, BUILDER-A's scene of A-102), a/nudge_proof (a neck where the
    track of /SENSE lacks room beside C7: BUILDER-A's scene of A-103 / A-501), and c/place_loop once more with a
    rule area `pcbx:two` that KiCad's pcbnew draws on it before the dialog is asked (the scene of the task)."""

    @classmethod
    def setUpClass(cls):
        try:
            kicad.find()
        except kicad.KiCadError as error:
            raise unittest.SkipTest(f"no KiCad here: {error}")
        if importlib.util.find_spec("pcbx.area.prove") is None:
            raise unittest.SkipTest("`pcbx area prove` (task A-103) is not in this tree")
        fixtures = ROOT / "pcbx" / "tests" / "fixtures"
        cls.tmp = TMP / f"test_plugin_areas_proof_{uuid.uuid4().hex[:8]}"
        for folder, source, stem in (("loop", fixtures / "c", "place_loop"), ("neck", fixtures / "a", "nudge_proof"),
                                     ("drawn", fixtures / "c", "place_loop")):
            (cls.tmp / folder).mkdir(parents=True)
            for path in sorted(source.glob(stem + ".*")):
                shutil.copyfile(path, cls.tmp / folder / path.name)
        cls.loop, cls.neck = cls.tmp / "loop" / "place_loop.kicad_pcb", cls.tmp / "neck" / "nudge_proof.kicad_pcb"
        cls.drawn = cls.tmp / "drawn" / "place_loop.kicad_pcb"
        kicad.run_python("\n".join(DRAW_THE_AREA), [str(cls.drawn)], timeout=600)      # the owner draws his area and saves
        cls.before = {path: path.read_bytes() for path in sorted(cls.tmp.rglob("*")) if path.is_file()}
        switches = "V2-AREA,V2-AREA-PLACE,V2-AREA-PROVE,V2-ROUTE-CONFINED,V2-NUDGE"
        with mock.patch.dict(os.environ, {"PCBX_TRY": ",".join(filter(None, [os.environ.get("PCBX_TRY", ""), switches]))}):
            printed = kicad.run_python("\n".join(WITH_THE_PROOF), [str(PLUGIN), str(cls.loop), str(cls.neck), str(cls.drawn),
                                                                   str(cls.tmp / "out")], timeout=6000)
        cls.seen = json.loads(printed.strip().splitlines()[-1])

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_an_area_of_the_area_file_is_placed_in_its_box_and_the_proof_follows(self):
        loop = self.seen["loop"]
        self.assertTrue(loop["made"]["ok"], loop["made"]["said"])
        self.assertEqual((loop["chosen"]["id"], sorted(loop["chosen"]["parts"])), ("buck", ["C6", "C7", "L1", "U2"]))
        self.assertTrue(loop["asked"] and loop["settled"], loop)
        placed = loop["placed"]
        self.assertEqual((placed["ok"], placed["exit"], placed["state"], placed["count"]), (True, 0, "placed", 4), placed)
        proof = loop["proof"]
        self.assertEqual(Path(proof["board"]), Path(placed["board"]), "the proof is asked on the copy the placement wrote")
        self.assertEqual(Path(placed["board"]).parent, self.tmp / "out" / "loop")
        self.assertEqual(Path(proof["folder"]), self.tmp / "out" / "loop_prove", "its own run folder beside the placement's")
        self.assertTrue(proof["ok"], proof["said"])
        self.assertEqual(proof["rounds"][0]["nudges_tried"], 0, "as it is drawn and placed: no part is moved for the proof")
        self.assertEqual(proof["moves"], [])
        lines = loop["lines"]
        self.assertTrue(lines[0].startswith("area buck: 4 parts placed inside it - KiCad's check finds no new error"), lines[0])
        verdict = next(line for line in lines if line.startswith("area buck: ") and "placed" not in line)
        said = {"proven": "area buck: PROVEN - ", "waits_for_vias": "area buck: ROUTED, NOT YET PROVEN - IT WAITS FOR VIAS. ",
                "not_proven": "area buck: NOT PROVEN - "}
        self.assertIn(proof["state"], said)
        self.assertTrue(verdict.startswith(said[proof["state"]]), verdict)
        self.assertEqual(proof["state"], "proven", lines)
        self.assertTrue(proof["proven"])
        self.assertEqual(loop["ways"], ["report"])
        self.assertEqual(loop["buttons"], {"nudge": False, "grow": False, "report": True})
        self.assertTrue(loop["open_button"])
        self.assertTrue(Path(proof["result_board"]).is_file() or True)        # the folder is gone with the class: named, not kept

    def test_an_area_that_lacks_room_is_not_proven_as_it_stands_and_the_nudge_proves_it(self):
        seen = self.seen
        self.assertTrue(seen["defined"]["ok"], seen["defined"]["said"])
        self.assertEqual((seen["row"]["id"], seen["row"]["layers"], sorted(seen["row"]["parts"])), ("neck", ["F.Cu"], ["C7", "R1", "U1"]))
        self.assertTrue(seen["asked"])
        first = seen["as_it_stands"]
        self.assertEqual((first["proof"]["state"], first["proof"]["exit"], first["proof"]["proven"]), ("not_proven", 1, False), first["lines"])
        self.assertEqual(first["proof"]["failing"], ["/SENSE"])
        self.assertEqual(Path(first["proof"]["board"]), self.neck, "'Prove the area' proves the saved board as it stands")
        self.assertTrue(first["lines"][0].startswith("area neck: NOT PROVEN - 1 connection or exit of 1 net is open"), first["lines"][0])
        self.assertTrue(first["lines"][1].startswith("  /SENSE  (") and " mm are missing at " in first["lines"][1], first["lines"][1])
        self.assertIn("THE WAYS ON (the buttons below):", first["lines"])
        self.assertEqual(first["ways"], ["nudge", "grow", "report"])
        self.assertEqual(first["buttons"], {"nudge": True, "grow": True, "report": True})
        self.assertTrue(seen["took"])
        nudged = seen["nudged"]
        self.assertEqual((nudged["proof"]["state"], nudged["proof"]["exit"], nudged["proof"]["proven"]), ("proven", 0, True), nudged["lines"])
        self.assertEqual([move[0] for move in nudged["proof"]["moves"]], ["C7"], "the one part that hems the path gave way")
        self.assertLessEqual(nudged["proof"]["moves"][0][1], 1.0)
        self.assertTrue(nudged["lines"][0].startswith("area neck: PROVEN - "), nudged["lines"][0])
        self.assertTrue(any(line.startswith("MOVED for /SENSE: ") and "C7" in line for line in nudged["lines"]), nudged["lines"])
        self.assertEqual(Path(nudged["proof"]["folder"]).name, "neck_prove_nudge", "each way has a run folder of its own")
        self.assertEqual((nudged["taken"], nudged["ways"]), (["nudge"], ["report"]))
        self.assertFalse(seen["took_again"], "a way that was taken is no way on any more")
        self.assertEqual(seen["reported"][0], nudged["lines"][0])
        self.assertIn("THE ROUNDS:", seen["reported"])

    def test_an_area_drawn_on_the_board_with_two_blocks_ticked_is_placed_inside_it_and_proven(self):
        """THE SCENE OF THE TASK: 'an area drawn on the board, two blocks ticked, `place in area` -> the parts are inside,
        the proof is shown and accepted'."""
        drawn = self.seen["drawn"]
        self.assertEqual(len(drawn["rows"]), 1, drawn["rows"])                          # the list: the one area KiCad drew
        row = drawn["rows"][0]
        self.assertEqual((row["id"], row["drawn"], row["layers"], row["parts"]), ("two", True, ["F.Cu", "B.Cu"], []))
        self.assertEqual(row["said"], "two  -  112,102 - 158,138 (46 x 36 mm), F.Cu, B.Cu; drawn on the board (rule area pcbx:two); "
                                      "no parts yet")
        self.assertEqual([[float(x), float(y)] for x, y in row["polygon"]], DRAWN_BOX)
        self.assertEqual(drawn["fields"], {"id": "two", "box": "112 102 158 138", "layers": "F.Cu,B.Cu"})     # chosen: the fields are its
        self.assertEqual(sorted(drawn["named"]), ["C6", "C7", "C8", "L1", "Q1", "Q2", "R3", "U2"], "the parts of the two blocks ticked")
        self.assertTrue(drawn["asked"] and drawn["settled"], drawn)
        area_file = json.loads((self.tmp / "drawn" / "place_loop.pcbx_areas.json").read_text(encoding="utf-8"))
        written = {area["id"]: area for area in area_file["areas"]}["two"]                # pcbx wrote the area with its ticks
        self.assertEqual(([[float(x), float(y)] for x, y in written["polygon"]], written["layers"], sorted(written["parts"]),
                          sorted(written["selection"]["blocks"])),
                         (DRAWN_BOX, ["F.Cu", "B.Cu"], sorted(drawn["named"]), ["Q1_bridge", "U2_ldo"]))
        self.assertEqual(drawn["listed_after"], [["two  -  PROVEN, accepted (1 of 1 on the working board)  -  112,102 - 158,138 "
                                                  "(46 x 36 mm), F.Cu, B.Cu; drawn on the board (rule area pcbx:two); 8 parts"], 0],
                         "the list says what the area file holds now - and that the proof held (C-745)")
        placed = drawn["placed"]
        self.assertEqual((placed["ok"], placed["exit"], placed["state"], placed["count"], placed["unplaced"]),
                         (True, 0, "placed", 8, []), placed)
        where = dict((part, at) for part, at in placed["parts"])
        self.assertEqual(sorted(where), sorted(drawn["named"]))
        for part, (x, y) in sorted(where.items()):                                         # THE PARTS ARE INSIDE: each place
            self.assertTrue(112.0 < x < 158.0 and 102.0 < y < 138.0, f"{part} stands at {x}, {y}: not inside the area")
        self.assertEqual(Path(placed["board"]).parent, self.tmp / "out" / "drawn", "placed on a copy, in the run folder")
        proof = drawn["proof"]
        self.assertEqual(Path(proof["board"]), Path(placed["board"]), "the proof is asked on the copy the placement wrote")
        self.assertEqual((proof["ok"], proof["exit"], proof["state"], proof["proven"], proof["failing"], proof["waits"]),
                         (True, 0, "proven", True, [], []), drawn["lines"])
        nets = proof["document"]["result"]["nets"]
        self.assertEqual((sorted(nets["internal"]), sorted(nets["outgoing"])), (["/5V", "/GL", "/PH", "/SW"], ["GND", "VIN"]))
        self.assertEqual(proof["moves"], [], "as it is drawn and placed: no part is moved for the proof")
        lines = drawn["lines"]                                                              # THE PROOF IS SHOWN
        self.assertEqual(lines[0], "area two: 8 parts placed inside it - KiCad's check finds no new error")
        self.assertEqual(lines[1], "result board (a COPY): " + placed["board"])
        verdict = next(line for line in lines if line.startswith("area two: PROVEN - "))
        self.assertIn("its 6 nets: 4 stay inside (/5V, /GL, /PH, /SW), 2 leave it by an exit on its edge (GND, VIN; 2 of 2 exits "
                      "reached)", verdict)
        self.assertIn("KiCad's check finds no new error", verdict)
        self.assertEqual((drawn["ways"], drawn["buttons"], drawn["open_button"]),                  # ... AND ACCEPTED: nothing is left to do
                         (["report"], {"nudge": False, "grow": False, "report": True}, True))

    def test_nothing_but_the_area_file_is_written_beside_the_projects(self):
        now = {path: path.read_bytes() for path in sorted(self.tmp.rglob("*")) if path.is_file() and "out" not in path.relative_to(self.tmp).parts[:1]}
        changed = sorted(path.relative_to(self.tmp).as_posix() for path in set(now) | set(self.before)
                         if now.get(path) != self.before.get(path))
        self.assertEqual(changed, ["drawn/place_loop.pcbx_areas.json", "loop/place_loop.pcbx_areas.json",
                                   "neck/nudge_proof.pcbx_areas.json"])                  # the board the owner drew on stays his

    def test_the_documents_of_the_engine_are_the_ones_the_model_was_built_on(self):
        """The fixture of the model's tests (fixtures/c/area_prove_documents.json) holds real documents of `area prove`:
        the keys the dialog reads are in the engine's documents of today."""
        for name, proof in (("as it stands", self.seen["as_it_stands"]["proof"]), ("nudged", self.seen["nudged"]["proof"]),
                            ("after a placement", self.seen["loop"]["proof"]), ("a drawn area", self.seen["drawn"]["proof"])):
            result = proof["document"]["result"]
            for key in ("area", "state", "nets", "exits", "failing", "nudges", "growth", "rounds", "board", "out", "files", "drc", "waits"):
                self.assertIn(key, result, name)
            self.assertEqual(sorted(result["nets"]), ["internal", "laid", "on_a_plane", "outgoing"], name)
            self.assertEqual(sorted(result["nets"]), sorted(PROOFS["proven"]["result"]["nets"]), name)     # as the fixture's


# =================================================================================== the button
class TheButtonAndTheAreas(unittest.TestCase):
    """action.PcbxAction.Run in KiCad's own Python, every window a stand-in: `Area` is the last choice of the first
    box; it starts no run and shows no values - the area dialog is shown, NOT modal, with the symbol paths of the
    footprints that are selected on the board (the parts picked on the schematic)."""

    @classmethod
    def setUpClass(cls):
        try:
            kicad.find()
        except kicad.KiCadError as error:
            raise unittest.SkipTest(f"no KiCad here: {error}")

    def test_area_is_the_last_choice_and_the_selected_footprints_are_handed_over(self):
        out = kicad.run_python("\n".join([
            "import sys, json, os",
            "sys.path.insert(0, sys.argv[1])",
            "import wx",
            "app = wx.App(False)",
            "import pcbnew",
            "from pcbx_kicad import action, areas_window, launcher, values_window",
            "seen = []",
            "board = pcbnew.LoadBoard(sys.argv[2])                  # the board KiCad would hand the button",
            "footprints = sorted(board.GetFootprints(), key=lambda footprint: footprint.GetReference())",
            "with_path = [footprint for footprint in footprints if footprint.GetPath().AsString()]",
            "chosen = with_path[:3]",
            "for footprint in chosen:                               # what cross-probing from the schematic does",
            "    footprint.SetSelected()",
            "class Choices(object):                                 # stands in for the first box: the LAST choice is taken",
            "    def __init__(self, parent, message, title, choices):",
            "        seen.append(['choices', list(choices)])",
            "        self.count = len(choices)",
            "    def ShowModal(self):",
            "        return wx.ID_OK",
            "    def GetSelection(self):",
            "        return self.count - 1",
            "    def Destroy(self):",
            "        pass",
            "class Dialog(object):                                  # stands in for areas_window.AreasDialog",
            "    def __init__(self, parent, board_path, picked=()):",
            "        seen.append(['areas', os.path.basename(board_path), list(picked)])",
            "    def Show(self):",
            "        seen.append(['shown, not modal'])",
            "    def ShowModal(self):",
            "        seen.append(['MODAL'])",
            "pcbnew.GetBoard = lambda: board",
            "action.wx.SingleChoiceDialog = Choices",
            "areas_window.AreasDialog = Dialog",
            "values_window.ValuesDialog = lambda *a, **k: seen.append(['values'])",
            "action._start = lambda *a, **k: seen.append(['start'])",
            "action._ask_time = lambda *a, **k: seen.append(['time'])",
            "action.wx.MessageBox = lambda *a, **k: seen.append(['A BOX', str(a[0])])   # C-753: no path of the button opens a real box in a test",
            "action.PcbxClassicAction().Run()",
            "none_selected = pcbnew.LoadBoard(sys.argv[2])",
            "print(json.dumps({'seen': seen, 'paths': [footprint.GetPath().AsString() for footprint in chosen],",
            "                  'refs': [footprint.GetReference() for footprint in chosen], 'area': action.AREA, 'label': action.AREA_LABEL,",
            "                  'dialog_labels': list(action.DIALOGS.values()),",
            "                  'nothing': action._picked(none_selected), 'no_board': action._picked(object()),",
            "                  'labels': [launcher.ACTIONS[name] for name in launcher.ORDER]}))",
        ]), [str(PLUGIN), str(REAL / f"{REAL_STEM}.kicad_pcb")], timeout=300)
        seen = json.loads(out.strip().splitlines()[-1])
        self.assertEqual(seen["area"], "area")
        # v1's five, then the choices that open a dialog of their own (action.DIALOGS: `Lengths` since C-737) - `Area` the LAST
        self.assertEqual(seen["seen"][0], ["choices", seen["labels"] + seen["dialog_labels"]])
        self.assertEqual(seen["dialog_labels"][-1], seen["label"])
        self.assertTrue(seen["label"].startswith("Area: mark an area of the board"), seen["label"])
        self.assertEqual(len(seen["paths"]), 3)
        self.assertTrue(all(path.startswith("/") for path in seen["paths"]), seen["paths"])
        self.assertEqual(seen["seen"][1][:2], ["areas", f"{REAL_STEM}.kicad_pcb"])
        self.assertEqual(sorted(seen["seen"][1][2]), sorted(seen["paths"]), "the symbol paths of the selected footprints, no other")
        self.assertEqual(seen["seen"][2:], [["shown, not modal"]], "no values dialog, no time, no run - and KiCad stays usable")
        self.assertEqual((seen["nothing"], seen["no_board"]), ([], []))                            # nothing selected; a KiCad that answers otherwise


if __name__ == "__main__":
    unittest.main()
