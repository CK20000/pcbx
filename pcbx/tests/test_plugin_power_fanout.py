"""
Tests of the plugin's `Power` and `Fan-out` (task C-741, F6 x F2 and F6 x F3): the models
pcbx/plugin/pcbx_kicad/power_regions.py and fan_out.py - without KiCad and without wx -, the dialogs power_window.py
and fan_out_window.py (pcbx_kicad/asking_window.py is what they share) and the button's two choices.

TWO KINDS OF DOCUMENTS, and each test says which it stands on:
* fixtures/c/power_fanout_shaped.json - documents IN THE SHAPE the engine's own texts give, made by hand: every
  branch of the two models is held on them LINE FOR LINE (`lines` of that file are the lines as they were read and
  found right when the models were written; the sentences that matter most stand here again, word for word);
* fixtures/c/power_fanout_documents.json - what `pcbx power layers | build | follow` and `pcbx fanout table | run`
  PRINTED for the inputs of the feature scenes of F2 and F3 (fixtures/c/make_power_fanout_documents.py). On these
  the tests hold (a) that every key the models read IS in the engine's document - a model must not show `None` or
  `?` for a figure the engine gives under another name - and (b) lines that are derived from the document itself.

* THE MODELS (classes ThePowerModel, TheFanOutModel): the command lines; a board without a file; the one line above
  each list; a row a rail / an IC; the chosen one in full with THE REASON in the engine's own words; what `build`,
  `follow` and `run` did, THE VERDICT FIRST - in order, or the engine's own sentences (its one error parted at '; ')
  -, a line a rail with its terminals and KiCad's fill, the necks as the engine measured them (its sentence behind
  the region's rail and layer; none for a region in order), every terminal no region reaches with the cut that stops
  it, what was not drawn and why; A DOCUMENT OF `follow` BY ITS OWN KEYS (the engine's sentence, a line a terminal
  joined by a corridor, what was taken back, every rail of the plan on KiCad's fill - its `rails` name only what was
  built from nothing: read on the real document 12-10); the pins that have their way, which of
  them stand on their plane on KiCad's fill, a line a part, every pin without a site with the test that failed,
  what was taken back; the words of `fanout run` (the scope, the parts); the parts whose pads wait for a via in a
  proof of an area;
* THE DIALOGS (class TheDialogsInKiCad), built in KiCad's own Python with wx and never shown, their engine a
  stand-in that answers with the shaped documents: each is there before pcbx has answered; the list fills and the
  first row is shown in full; the buttons ask pcbx with a run folder each and show the verdict; a board without a
  rail for a region / without an IC says so in one line and offers nothing; the fan-out's ticks and scope become
  `--ref` and `--scope`; parts handed in by the area dialog are the only ones ticked and a part that is no IC is
  named; closing ends a question in flight; every control has its wx name (D-047);
* THE BUTTON (class TheButtonAndTheTwoDialogs): `Power` and `Fan-out` stand in the first box behind v1's five;
  `Area` stays the last choice; each starts no run and shows its dialog NOT modal with the board's file.

* THE DIALOGS WITH THE ENGINE (class TheDialogsWithTheEngine; needs KiCad for the fill and the judge; left out under
  PCBX_QUICK=1): on copies of the inputs of two feature scenes `Power` reads the rails and builds VDD's plane, and
  `Fan-out` fans U3 of KiCad's demo board `video` out - into run folders UNDER EACH PROJECT'S OWN pcbx_out, where
  the button puts them (B-332) -, the dialog's text is the model's line for line, and every file the projects had
  is what it was, byte for byte.

NOT TESTED HERE, and said: the dialogs on a person's screen in an open KiCad.
"""
import hashlib
import importlib
import json
import os
import shutil
import sys
import types
import unittest
import uuid
from pathlib import Path

from pcbx import kicad

ROOT = Path(__file__).resolve().parents[2]
PLUGIN = ROOT / "pcbx" / "plugin"
PACKAGE = PLUGIN / "pcbx_kicad"
TMP = ROOT / "tmp" / "builder"
FIXTURES = Path(__file__).resolve().parent / "fixtures" / "c"
SHAPED = json.loads((FIXTURES / "power_fanout_shaped.json").read_text(encoding="utf-8"))
MADE_UP, LINES = SHAPED["documents"], SHAPED["lines"]
REAL = json.loads((FIXTURES / "power_fanout_documents.json").read_text(encoding="utf-8"))["documents"]
AS_IT_WAS = "Your board file and the open board are as they were: the result is a COPY."
NO_ANSWER = "pcbx gave no answer (exit code 4): ValueError: boom"
QUICK = os.environ.get("PCBX_QUICK") == "1"
SCENES = ROOT / "bench" / "features" / "scenes"           # the inputs of the feature scenes: what the real documents were made on
ENGINE_SCENES = {"power": ("F2/plane_under_every_via", "RoyalBlue54L-Feather"), "fan": ("F3/supply_pins_reach_their_planes", "video")}
FAN_REF = "U3"                                            # the part the scene fans out


def load_plugin(*names):
    """Modules of the plugin package by their files, under a package of the test's own (the real package registers
    its action when it is imported and needs KiCad's pcbnew and wx)."""
    package_name = f"pcbx_kicad_under_test_{uuid.uuid4().hex[:6]}"
    package = types.ModuleType(package_name)
    package.__path__ = [str(PACKAGE)]
    sys.modules[package_name] = package
    return [importlib.import_module(f"{package_name}.{name}") for name in names]


def document_of(result, exit_code=0, errors=(), warnings=(), command="x"):
    return {"ok": exit_code == 0, "command": command, "version": "0.1.0", "exit_code": exit_code, "result": result,
            "warnings": list(warnings), "errors": list(errors)}


PLAN = document_of(MADE_UP["PLAN"], command="power layers")
NO_REGION = document_of(dict(MADE_UP["PLAN"], rails=[dict(rail, **{"as": "track", "layer": None}) for rail in MADE_UP["PLAN"]["rails"]]),
                        warnings=["fewer than four copper layers: no inner layer for a power region; every rail stays a track"],
                        command="power layers")
BUILT_BAD = document_of(MADE_UP["BUILT"], 1, MADE_UP["OPEN_ERROR"], MADE_UP["BUILT_WARNINGS"], command="power build")
FOLLOWED = document_of(MADE_UP["FOLLOWED"], 0, command="power follow")
FOLLOW_KEPT = document_of(MADE_UP["FOLLOW_KEPT"], 1, MADE_UP["KEPT_ERROR"], MADE_UP["KEPT_WARNINGS"], command="power follow")
TABLE = document_of(MADE_UP["TABLE"], command="fanout table")
NO_IC = document_of(dict(MADE_UP["TABLE"], rows=[], footprints=0, verdicts={}), command="fanout table")
MADE = document_of(MADE_UP["MADE"], 0, warnings=MADE_UP["MADE_WARNINGS"], command="fanout run")


class ThePowerModel(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.launcher, cls.values, cls.power = load_plugin("launcher", "board_values", "power_regions")

    def answer(self, document):
        return self.values.Answer(document, exit_code=document["exit_code"])

    def test_the_command_lines_and_a_board_without_a_file(self):
        home, board = str(ROOT), "C:\\boards\\demo.kicad_pcb"
        python = self.launcher.engine_python(home)
        self.assertEqual(self.power.command(home, board, "layers"), [python, "-m", "pcbx", "power", "layers", board])
        self.assertEqual(self.power.command(home, board, "build", "--out", "C:\\boards\\pcbx_out\\power_build_1")[3:],
                         ["power", "build", board, "--out", "C:\\boards\\pcbx_out\\power_build_1"])
        self.assertEqual(self.power.SLOW, ("build", "follow"))
        asking = self.power.start(str(ROOT / "tmp" / "no_such_board.kicad_pcb"), "layers", home=str(ROOT))
        self.assertTrue(asking.done())
        self.assertIn("save it first", asking.answer().said)

    def test_the_rails_the_one_line_and_the_chosen_rail_with_its_reason(self):
        plan = self.answer(PLAN)
        self.assertEqual(self.power.head_line(plan), LINES["plan_head"])
        self.assertEqual(LINES["plan_head"], "3 supply rails on the saved board: 2 by a region or a plane (In2.Cu), the others by tracks.")
        rows = self.power.rail_rows(plan)
        self.assertEqual([row["said"] for row in rows], LINES["plan_rows"])
        self.assertEqual(rows[2]["said"], "VBUS   -   tracks   -   no current known, 2 parts")
        self.assertEqual([row["own"] for row in rows], ["region", "track", ""], "what the board's own zones say, beside pcbx's choice")
        lines = self.power.rail_lines(rows[1])
        self.assertEqual(lines, LINES["plan_rail_1"])
        self.assertEqual(lines[1], "WHY: " + MADE_UP["PLAN"]["rails"][1]["reason"])               # the engine's sentence, word for word
        self.assertEqual(lines[-1], "the board's own zones carry it as: track")
        self.assertEqual(self.power.layer_lines(plan), LINES["plan_layers"])
        self.assertEqual([rail["net"] for rail in self.power.carried(plan)], ["+3V3", "+5V"])
        self.assertEqual(self.power.rail_lines(None), [])

    def test_a_board_without_a_rail_for_a_region_and_an_engine_without_an_answer(self):
        none = self.answer(NO_REGION)
        self.assertEqual(self.power.carried(none), [])
        self.assertEqual(self.power.head_line(none), "This board has no supply rail pcbx would carry by a region or a plane: every rail "
                                                     "stays a track. fewer than four copper layers: no inner layer for a power region; "
                                                     "every rail stays a track")
        self.assertEqual(len(self.power.rail_rows(none)), 3, "the rails are listed all the same: each stays a track, and says why")
        bare = self.answer(document_of(dict(MADE_UP["PLAN"], rails=[]), command="power layers"))
        self.assertEqual(self.power.head_line(bare), "This board has no supply rail: nothing for a power region.")
        failed = self.values.Answer(said=NO_ANSWER)
        self.assertEqual(self.power.head_line(failed), "pcbx could not read the board's supply rails: " + NO_ANSWER)
        self.assertEqual((self.power.rail_rows(failed), self.power.layer_lines(failed), self.power.head_line(None)), ([], [], ""))

    def test_what_build_said_the_verdict_first_and_the_engines_own_sentences(self):
        built = self.answer(BUILT_BAD)
        lines = self.power.built_lines(built, "build")
        self.assertEqual(lines, LINES["built_bad"])
        self.assertEqual(lines[0], "NOT EVERYTHING IS IN ORDER (2 rails). pcbx says:")
        self.assertEqual(lines[1:5], ["  " + part for part in MADE_UP["OPEN_ERROR"][0]["message"].split("; ")])
        self.assertIn("  +5V on In2.Cu (region): 5 of 6 terminals under its copper; KiCad's fill: 2 PIECES, 5 of 6 terminals in it "
                      "(outside: via 6); its narrowest neck 0.6 mm where its current asks 1.31 mm", lines)
        self.assertIn("  via 6 of +5V at 151,97.2 on In2.Cu: no way to its tree at any width - 0.18 mm of room where 0.45 mm are "
                      "needed at 149.6,97 between net:+3V3 and hole:J2.3", lines)
        necks = {region["net"]: region["said"] for region in MADE_UP["BUILT"]["judge"]["necks"]["regions"]}
        self.assertIn("  +3V3 on In2.Cu: " + necks["+3V3"] + " (2 groups of ends are cut off in all)", lines)   # the engine's `said`,
        self.assertIn("  " + necks["+5V"], lines)                           # ... behind its rail where it does not name it itself
        self.assertEqual(necks["+5V"], "2 islands of +5V on In2.Cu: the region is not one piece")
        self.assertEqual(lines[lines.index("") + 1], "THE REGIONS THAT WERE BUILT, a line a rail:")
        self.assertIn("  GND on In1.Cu: the board's own zone stands: it is carried by its designer's copper", lines)
        self.assertFalse(any(line.startswith("Note: GND on In1.Cu") for line in lines), "a rail that is not drawn is said once")
        self.assertEqual(lines[-1], AS_IT_WAS)
        self.assertFalse(self.power.inside(built))

    def test_what_follow_said_a_document_of_its_own(self):
        """`follow` builds no rail that has its region: its document is read by its own keys (the real one: below)."""
        again = self.answer(FOLLOWED)
        lines = self.power.built_lines(again, "follow")
        self.assertEqual(lines, LINES["followed"])
        self.assertTrue(lines[0].startswith("THE REGIONS FOLLOWED THEIR VIAS: "), lines[0])
        self.assertIn("  " + MADE_UP["FOLLOWED"]["follow"]["said"], lines)                    # the engine's sentence, word for word
        self.assertIn("  via 6 of +5V on In2.Cu: joined by a corridor 0.45 mm wide, 3.2 mm long; +3V3 gave room (via 9 of +3V3 "
                      "joined again: 0.42 mm wide, 1.15 mm long)", lines)
        self.assertIn("  +5V on In2.Cu: one piece, 6 of 6 terminals in it; 5 stood under its region as the board came", lines)
        self.assertNotIn("TERMINALS NO REGION REACHES, AND WHAT STOPS IT:", lines)
        self.assertFalse(any(line.startswith("EVERY REGION STANDS") or line.startswith("NO REGION WAS") for line in lines),
                         "no rail is in `rails`: that is no build that drew nothing")
        self.assertTrue(self.power.inside(again))
        kept = self.answer(FOLLOW_KEPT)
        lines = self.power.built_lines(kept, "follow")
        self.assertEqual(lines, LINES["follow_kept"])
        self.assertEqual(lines[:2], ["NOT EVERYTHING IS IN ORDER. pcbx says:", "  1 terminal(s) are not covered by their region"])
        self.assertEqual(lines[lines.index("TAKEN BACK:") + 1], "  " + MADE_UP["KEPT_WARNINGS"][0])
        self.assertFalse(any(line.startswith("Note: ") for line in lines), "what was taken back is said once")
        self.assertIn("  via 6 of +5V at 151,97.2 on In2.Cu: KiCad's DRC finds errors the board did not have: clearance (2)", lines)
        self.assertFalse(self.power.inside(kept))
        without = self.answer(document_of(dict(MADE_UP["FOLLOW_KEPT"], uncovered=[]), 0, command="power follow"))
        self.assertEqual(self.power.built_lines(without, "follow")[0],
                         "NOTHING WAS CHANGED: pcbx could do nothing without giving up copper that stood.")
        idle = dict(MADE_UP["FOLLOWED"], zones=[], extended=[], followed="nothing to do", judge={"filled_by": None, "said": "nothing changed"},
                    follow=dict(MADE_UP["FOLLOWED"]["follow"], said="", bare_before={}))
        lines = self.power.built_lines(self.answer(document_of(idle, 0, command="power follow")), "follow")
        self.assertEqual(lines, ["NOTHING TO FOLLOW: pcbx found no terminal to join to its region and no region to build - nothing was "
                                 "changed.", "", "KiCad filled and judged nothing: nothing changed", AS_IT_WAS])
        nothing = self.answer(document_of(dict(MADE_UP["BUILT"], rails=[], uncovered=[], kept=[], judge={}), 0, command="power build"))
        self.assertEqual(self.power.built_lines(nothing, "build")[0], "NO REGION WAS BUILT: no rail of the plan is drawn on this board.")
        refused = self.values.Answer(said=NO_ANSWER)
        self.assertEqual(self.power.built_lines(refused, "build"), ["pcbx could not shape the regions: " + NO_ANSWER])
        self.assertEqual(self.power.built_lines(refused, "follow"), ["pcbx could not follow the vias: " + NO_ANSWER])
        self.assertEqual(self.power.built_lines(None), [])

    def test_the_real_documents_hold_every_key_the_model_reads(self):
        """The engine's own documents (the fixture's maker): where a key the model reads is not there, the model would
        show `None` or `?` for a figure the engine has under another name - this is the test that says so."""
        for name in ("regions_layers", "plane_layers"):
            with self.subTest(document=name):
                result = REAL[name]["result"]
                self.assertTrue(result["rails"], "the scene's board has supply rails")
                for rail in result["rails"]:
                    self.assertLessEqual({"net", "amps", "basis", "parts", "pads", "width_mm", "channels", "as", "layer", "reason"}, set(rail))
                    self.assertIn(rail["as"], ("plane", "region", "track"))
                for layer in result["layers"]:
                    self.assertLessEqual({"name", "role", "reason", "rails"}, set(layer))
                self.assertIsInstance(result["designer"]["rails"], dict)
        for name in ("regions_build", "plane_build", "follow"):
            with self.subTest(document=name):
                result = REAL[name]["result"]
                if name != "follow":                          # `follow` names in `rails` only what it built from nothing
                    self.assertTrue(result["rails"], "the scene builds regions")
                for rail in result["rails"]:
                    self.assertLessEqual({"net", "layer", "as", "amps", "terminals", "covered", "neck_mm", "neck_needed_mm"}, set(rail))
                    self.assertIsInstance(rail["terminals"], int)
                    self.assertIsInstance(rail["covered"], int)
                    self.assertIn(rail["net"], result["judge"]["rails"])
                for filled in result["judge"]["rails"].values():
                    self.assertLessEqual({"layer", "pieces", "terminals", "in_fill", "outside"}, set(filled))
                for entry in result["uncovered"]:
                    self.assertLessEqual({"net", "layer", "name", "at", "reason", "cut"}, set(entry))
                for entry in result["kept"]:
                    self.assertLessEqual({"net", "layer", "why"}, set(entry))
                self.assertLessEqual({"board", "filled_by", "unconnected_on_rails", "errors_new", "necks"}, set(result["judge"]))
                measured = result["judge"]["necks"]
                named = set(measured["below"]) | set(measured["not_one_piece"])            # the engine names a region net@layer
                for region in measured["regions"]:
                    self.assertLessEqual({"net", "layer", "said", "carries"}, set(region))
                    self.assertIsInstance(region["said"], str)
                    if region["net"] + "@" + region["layer"] in named:                     # ... and has a sentence where it is not in
                        self.assertTrue(region["said"].strip(), region["net"])              # order (none for a region that is)
        told = REAL["follow"]["result"]                       # A DOCUMENT OF `follow`: its own keys
        self.assertLessEqual({"follow", "followed", "extended", "rebuilt", "stood"}, set(told))
        self.assertLessEqual({"measured_on", "held", "bare_before", "said"}, set(told["follow"]))
        self.assertIn(told["followed"], ("nothing to do", "rails", "kept"))
        self.assertTrue(told["extended"], "the scene's moved via is joined to its region")
        for entry in told["extended"]:
            self.assertLessEqual({"net", "layer", "name", "at", "width_mm", "needed_mm", "necked", "length_mm", "through", "rejoined"},
                                 set(entry))
            for again in entry["rejoined"]:
                self.assertLessEqual({"net", "name", "width_mm", "length_mm", "through"}, set(again))
        for entry in told["stood"]:
            self.assertLessEqual({"net", "layer", "why"}, set(entry))
        self.assertLessEqual(set(told["follow"]["held"]), set(told["judge"]["rails"]), "every rail that was weighed is on KiCad's fill")

    def test_the_lines_of_the_real_documents_are_the_documents_own(self):
        for name in ("regions_layers", "plane_layers"):
            with self.subTest(document=name):
                plan, result = self.answer(REAL[name]), REAL[name]["result"]
                rows = self.power.rail_rows(plan)
                self.assertEqual([row["net"] for row in rows], [rail["net"] for rail in result["rails"]])
                for row, rail in zip(rows, result["rails"]):
                    self.assertTrue(row["said"].startswith(rail["net"] + "   -   " + self.power.AS_SAID[rail["as"]]), row["said"])
                    lines = self.power.rail_lines(row)
                    if rail["reason"]:
                        self.assertIn("WHY: " + rail["reason"], lines)
                    self.assertFalse(any("?" in line.split("WHY: ")[0] for line in lines if not line.startswith("WHY: ")), lines)
                self.assertEqual(len(self.power.layer_lines(plan)), len(result["layers"]))
                self.assertTrue(self.power.head_line(plan).startswith(str(len(result["rails"])) + " supply rail"), self.power.head_line(plan))
        for name, action in (("regions_build", "build"), ("plane_build", "build"), ("follow", "follow")):
            with self.subTest(document=name):
                document = REAL[name]
                result = document["result"]
                lines = self.power.built_lines(self.answer(document), action)
                in_order = "THE REGIONS FOLLOWED THEIR VIAS: " if action == "follow" else "EVERY REGION STANDS: "
                self.assertEqual(lines[0].startswith(in_order), document["exit_code"] == 0, lines[0])
                if document["exit_code"] != 0:
                    parts = [part for error in document["errors"] for part in error["message"].split("; ")]
                    self.assertEqual(lines[1:1 + len(parts)], ["  " + part for part in parts])
                for rail in result["rails"]:
                    start = f"  {rail['net']} on {rail['layer']} ({rail['as']}): {rail['covered']} of {rail['terminals']} terminals under its copper"
                    self.assertTrue(any(line.startswith(start) for line in lines), start)
                said = [region for region in result["judge"]["necks"]["regions"] if region["said"]]
                for region in said[:self.power.SHOWN]:          # the engine's sentence behind the region it is said of
                    named = f"{region['net']} on {region['layer']}"
                    self.assertIn("  " + (region["said"] if named in region["said"] else named + ": " + region["said"]),
                                  [line.rsplit(" (", 1)[0] if line.endswith(" in all)") else line for line in lines])
                self.assertEqual("ON KiCad's FILL - one piece, and every neck against the current through it:" in lines, bool(said))
                self.assertFalse(any(line.strip() == "" and line != "" for line in lines), "no line of blanks: a region in order has none")
                for entry in result["uncovered"]:
                    start = f"  {entry['name']} of {entry['net']} at "
                    self.assertTrue(any(line.startswith(start) and entry["reason"] in line for line in lines), start)
                self.assertEqual(lines[-1], AS_IT_WAS)
                self.assertTrue(result["judge"]["board"].startswith("<scratch>"), "the copy KiCad judged, never the project")
        result = REAL["follow"]["result"]                      # WHAT THE FOLLOW DID, from its own keys
        lines = self.power.built_lines(self.answer(REAL["follow"]), "follow")
        self.assertFalse(any(line.startswith("NO REGION WAS") for line in lines), "no rail in `rails` is not `nothing was built`")
        self.assertIn("THE FOLLOW, measured on " + result["follow"]["measured_on"] + ":", lines)
        self.assertIn("  " + result["follow"]["said"], lines)
        for entry in result["extended"]:
            start = (f"  {entry['name']} of {entry['net']} on {entry['layer']}: joined by a corridor "
                     f"{self.power.number(entry['width_mm'])} mm wide, {self.power.number(entry['length_mm'])} mm long")
            self.assertTrue(any(line.startswith(start) for line in lines), start)
            for again in entry["rejoined"]:
                self.assertTrue(any(f"{again['name']} of {again['net']} joined again: " in line for line in lines), again["name"])
        for net, filled in result["judge"]["rails"].items():
            start = f"  {net} on {filled['layer']}: "
            end = f"{result['follow']['held'][net]} stood under its region as the board came"
            self.assertTrue(any(line.startswith(start) and line.endswith(end) for line in lines), start)


class TheFanOutModel(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.launcher, cls.values, cls.fan = load_plugin("launcher", "board_values", "fan_out")

    def answer(self, document):
        return self.values.Answer(document, exit_code=document["exit_code"])

    def test_the_command_lines_and_the_words_of_a_run(self):
        home, board = str(ROOT), "C:\\boards\\demo.kicad_pcb"
        python = self.launcher.engine_python(home)
        self.assertEqual(self.fan.command(home, board, "table"), [python, "-m", "pcbx", "fanout", "table", board])
        self.assertEqual(self.fan.run_words("C:\\b\\pcbx_out\\fanout_run_1"), ["--out", "C:\\b\\pcbx_out\\fanout_run_1", "--scope", "supply"])
        self.assertEqual(self.fan.run_words("X", "all", ["U3", "U5", " "]), ["--out", "X", "--scope", "all", "--ref", "U3,U5"])
        self.assertEqual(self.fan.run_words("X", "sideways"), ["--out", "X", "--scope", "supply"], "a scope the command does not know")
        self.assertEqual(sorted(self.fan.SCOPE_SAID), ["all", "supply"])
        asking = self.fan.start(str(ROOT / "tmp" / "no_such_board.kicad_pcb"), "table", home=str(ROOT))
        self.assertIn("save it first", asking.answer().said)

    def test_the_ics_the_one_line_and_the_chosen_ic_with_the_reason_of_its_verdict(self):
        table = self.answer(TABLE)
        self.assertEqual(self.fan.head_line(table), LINES["table_head"])
        self.assertEqual(LINES["table_head"], "3 ICs on the saved board: 1 inward, 1 exposed pad, 1 outward. No via stands in a pad "
                                              "(the profile jlcpcb).")
        rows = self.fan.part_rows(table)
        self.assertEqual([row["said"] for row in rows], LINES["table_rows"])
        self.assertEqual(rows[0]["said"], "U3   -   LQFP-48_7x7mm_P0.5mm (quad, 48 pins, pitch 0.5 mm)   -   INWARD")
        lines = self.fan.part_lines(rows[0])
        self.assertEqual(lines, LINES["table_part_0"])
        self.assertEqual(lines[:2], ["U3 (mcu, front side): INWARD - its pins can have their vias under the body",
                                     "WHY: " + MADE_UP["TABLE"]["rows"][0]["reason"]])          # the engine's reason, word for word
        self.assertEqual(self.fan.part_lines(rows[1]), LINES["table_part_1"])
        self.assertEqual(self.fan.part_lines(rows[1])[-1], "its exposed pad: 1.7 x 1.7 mm, 4 vias of its own")
        self.assertEqual(self.fan.part_lines(None), [])
        self.assertEqual(self.fan.head_line(self.answer(NO_IC)), "This board has no IC pcbx would fan out: the table is for parts v1's "
                                                                 "classification calls an IC.")
        self.assertEqual(self.fan.head_line(self.values.Answer(said=NO_ANSWER)), "pcbx could not read the board's ICs: " + NO_ANSWER)
        self.assertEqual((self.fan.part_rows(self.answer(NO_IC)), self.fan.head_line(None)), ([], ""))

    def test_what_the_run_said_the_verdict_first(self):
        made = self.answer(MADE)
        lines = self.fan.fanned_lines(made)
        self.assertEqual(lines, LINES["made"])
        self.assertEqual(lines[:2], ["THE FAN-OUT STANDS: 8 of 9 pins of 1 part have their way under the body, 7 vias, 1 found no site "
                                     "and leave outward.",
                                     "On KiCad's fill: 6 of 7 served pins stand on their plane by their via."])
        self.assertIn("  U3 (inward): 8 of 9 pins served, 7 vias, 8 stubs, 1 WITHOUT A SITE", lines)
        self.assertIn("      U3.47 (GND): every site of its axis stands on copper of another net [foreign_copper by net:/SWDIO]", lines)
        self.assertIn("TAKEN BACK (KiCad's fill left the via on copper that is not its plane): U3.36", lines)
        self.assertIn("Note: " + MADE_UP["MADE_WARNINGS"][0], lines)
        self.assertEqual(lines[-1], AS_IT_WAS)
        self.assertTrue(self.fan.inside(made))
        message = ("KiCad's DRC finds errors on the result that the project's own board does not have: clearance (2); 1 served pin(s) "
                   "stand on copper that nothing joins to their plane - cut off by the clearance holes round their via (U3.24)")
        judge = dict(MADE_UP["MADE"]["judge"], errors_new={"clearance": 2},
                     reaches=dict(MADE_UP["MADE"]["judge"]["reaches"], cut_off=["U3.24"], outside_the_body=["U3.9"]))
        bad = self.answer(document_of(dict(MADE_UP["MADE"], judge=judge, taken_back=[]), 1, [{"code": "open", "message": message}],
                                      command="fanout run"))
        lines = self.fan.fanned_lines(bad)
        self.assertEqual(lines[0], "NOT IN ORDER: 8 of 9 pins of 1 part have their way under the body, 7 vias, 1 found no site and "
                                   "leave outward. pcbx says:")
        self.assertEqual(lines[1:3], ["  " + part for part in message.split("; ")])
        self.assertEqual(lines[3], "On KiCad's fill: 6 of 7 served pins stand on their plane by their via; 1 on copper that is cut "
                                   "off its plane (U3.24); 1 with a via outside the body (U3.9).")
        self.assertIn("KiCad's DRC on the copy: errors the project's own board does not have - clearance (2); open connections 11 "
                      "before, 4 after", lines)
        nothing = self.answer(document_of(dict(MADE_UP["MADE"], parts=[], totals={}, judge={}), 0, command="fanout run"))
        self.assertTrue(self.fan.fanned_lines(nothing)[0].startswith("NOTHING WAS FANNED OUT: no IC of the board is in the run"))
        self.assertEqual(self.fan.fanned_lines(self.values.Answer(said=NO_ANSWER)), ["pcbx could not fan out: " + NO_ANSWER])
        self.assertEqual(self.fan.fanned_lines(None), [])

    def test_the_parts_whose_pads_wait_for_a_via_in_a_proof(self):
        proof = self.answer(document_of({"state": "waits_for_vias", "waits": [
            {"net": "GND", "pads": ["C6.2", "U2.3"], "of": 3, "why": "it lives on the ground plane In1.Cu"},
            {"net": "+3V3", "pads": ["U2.5", "U10.A1"], "of": 2}]}, 1, [{"code": "open", "message": "it waits for vias"}]))
        self.assertEqual(self.fan.waiting_refs(proof), ["C6", "U2", "U10"], "each part once, in the order of the proof's rows")
        self.assertEqual(self.fan.waiting_refs(self.answer(document_of({"state": "proven", "waits": []}))), [])
        self.assertEqual(self.fan.waiting_refs(None), [])

    def test_the_real_documents_hold_every_key_the_model_reads(self):
        table = REAL["table"]["result"]
        self.assertTrue(table["rows"], "the board of the scene has ICs")
        self.assertLessEqual({"profile", "in_pad", "verdicts", "rows"}, set(table))
        for row in table["rows"]:
            self.assertLessEqual({"ref", "side", "part_class", "footprint", "package", "pins", "pitch_mm", "via", "stub_mm", "rows",
                                  "band_mm", "vias_fit", "channels_left", "verdict", "reason"}, set(row))
            self.assertLessEqual({"diameter_mm", "drill_mm", "clearance_mm"}, set(row["via"]))
            self.assertIn(row["verdict"], self.fan.VERDICT_SAID)
        made = REAL["run"]["result"]
        self.assertLessEqual({"scope", "parts", "totals", "taken_back", "judge"}, set(made))
        self.assertLessEqual({"parts", "pins", "served", "vias", "unserved"}, set(made["totals"]))
        self.assertLessEqual({"board", "errors_new", "open", "open_before", "reaches"}, set(made["judge"]))
        self.assertLessEqual({"asked", "reached", "cut_off", "outside_the_body"}, set(made["judge"]["reaches"]))
        for part in made["parts"]:
            self.assertLessEqual({"ref", "verdict", "pins", "served", "stubs", "vias", "unserved"}, set(part))
            for entry in part["unserved"]:
                self.assertLessEqual({"pad", "net", "reason"}, set(entry))

    def test_the_lines_of_the_real_documents_are_the_documents_own(self):
        table, result = self.answer(REAL["table"]), REAL["table"]["result"]
        rows = self.fan.part_rows(table)
        self.assertEqual([row["ref"] for row in rows], [row["ref"] for row in result["rows"]])
        for shown, row in zip(rows, result["rows"]):
            self.assertTrue(shown["said"].endswith("   -   " + row["verdict"].replace("_", " ").upper()), shown["said"])
            lines = self.fan.part_lines(shown)
            self.assertIn("WHY: " + row["reason"], lines)
            self.assertFalse(any("?" in line for line in lines[2:]), lines)
        self.assertTrue(self.fan.head_line(table).startswith(str(len(result["rows"])) + " IC"), self.fan.head_line(table))
        document = REAL["run"]
        lines = self.fan.fanned_lines(self.answer(document))
        totals = document["result"]["totals"]
        self.assertEqual(lines[0].startswith("THE FAN-OUT STANDS: "), document["exit_code"] == 0, lines[0])
        self.assertIn(f"{totals['served']} of {totals['pins']} pins of {totals['parts']} part", lines[0])
        reaches = document["result"]["judge"]["reaches"]
        self.assertTrue(any(line.startswith(f"On KiCad's fill: {reaches['reached']} of {reaches['asked']} served pins stand on their plane")
                            for line in lines), lines[:4])
        for part in document["result"]["parts"]:
            start = f"  {part['ref']} ({part['verdict'].replace('_', ' ')}): {len(part['served'])} of {part['pins']} pins served, {len(part['vias'])} vias"
            self.assertTrue(any(line.startswith(start) for line in lines), start)
        self.assertEqual(lines[-1], AS_IT_WAS)


# ==================================================================================== the dialogs in KiCad's Python
STAND_IN = [
    "import sys, json, os",
    "sys.path.insert(0, sys.argv[1])",
    "import wx",
    "app = wx.App(False)",
    "from pcbx_kicad import board_values, fan_out, fan_out_window, power_regions, power_window",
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
    "class Engine(object):                                  # stands in for a model module: the board's name says which board",
    "    def __init__(self, polls=0):",
    "        self.calls, self.boards, self.asked, self.polls = [], [], [], polls",
    "    def start(self, board, kind, *words):",
    "        self.calls.append([kind] + list(words))",
    "        self.boards.append(board)",
    "        name = kind + ('_none' if board.startswith('none') and kind in ('layers', 'table') else '')",
    "        if board.startswith('broken') and kind in ('layers', 'table'):",
    "            name = 'nothing'",
    "        self.asked.append(Asked(name, self.polls if kind in ('layers', 'table') else 0))",
    "        return self.asked[-1]",
    "def power_state(dialog):",
    "    return {'head': dialog.head.GetLabel(), 'rows': dialog.rail_list.GetItems(), 'chosen': dialog.rail_list.GetSelection(),",
    "            'detail': dialog.detail.GetValue(), 'result': dialog.result.GetValue(), 'build': dialog.build_button.IsEnabled(),",
    "            'follow': dialog.follow_button.IsEnabled(), 'open': dialog.open_button.IsEnabled(), 'asking': dialog.asking is not None,",
    "            'timer': dialog.timer.IsRunning(), 'shown': dialog.IsShown()}",
    "def fan_state(dialog):",
    "    return {'head': dialog.head.GetLabel(), 'rows': dialog.part_list.GetItems(), 'ticked': dialog.ticked(),",
    "            'chosen': dialog.part_list.GetSelection(), 'detail': dialog.detail.GetValue(), 'result': dialog.result.GetValue(),",
    "            'scope': dialog.scope(), 'run': dialog.run_button.IsEnabled(), 'open': dialog.open_button.IsEnabled(),",
    "            'asking': dialog.asking is not None, 'timer': dialog.timer.IsRunning(), 'shown': dialog.IsShown()}",
    "def walk(window):",
    "    for child in window.GetChildren():",
    "        yield child",
    "        for below in walk(child):",
    "            yield below",
    "def names(dialog, module, taking):",
    "    named = dialog.named()",
    "    return {'dialog': dialog.GetName(), 'constant': dialog.NAME, 'names': sorted(named),",
    "            'found': sorted(name for name, control in named.items() if wx.FindWindowByName(name, dialog) is control),",
    "            'own': sorted(name for name, control in named.items() if control.GetName() == name),",
    "            'attributes': sorted(name for name, control in named.items() if getattr(dialog, name[len(dialog.NAME) + 1:]) is control),",
    "            'unnamed': [type(child).__name__ + ' ' + child.GetName() for child in walk(dialog)",
    "                        if isinstance(child, taking) and child.GetName() not in named]}",
]


class TheDialogsInKiCad(unittest.TestCase):
    """power_window.PowerDialog and fan_out_window.FanOutDialog in KiCad's own Python (the Python beside kicad-cli, with
    wx), never shown; their engine answers with the shaped documents."""

    @classmethod
    def setUpClass(cls):
        try:
            kicad.find()
        except kicad.KiCadError as error:
            raise unittest.SkipTest(f"no KiCad here: {error}")
        cls.tmp = TMP / f"test_plugin_power_fanout_{uuid.uuid4().hex[:8]}"
        for name in ("out_power_build", "out_power_follow", "out_fanout_run"):        # the run folders the answers stand for
            (cls.tmp / name).mkdir(parents=True)
        cls.documents = cls.tmp / "documents.json"
        cls.documents.write_text(json.dumps({
            "layers": PLAN, "layers_none": NO_REGION, "build": BUILT_BAD, "follow": FOLLOWED,
            "table": TABLE, "table_none": NO_IC, "run": MADE, "nothing": NO_ANSWER}), encoding="utf-8")

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def run_in_kicad(self, lines):
        out = kicad.run_python("\n".join(STAND_IN + lines), [str(PLUGIN), str(self.documents), str(self.tmp / "out")], timeout=300)
        return json.loads(out.strip().splitlines()[-1])

    def test_the_rails_fill_and_the_regions_are_built_and_followed_on_copies(self):
        seen = self.run_in_kicad([
            "engine = Engine(polls=2)",
            "dialog = power_window.PowerDialog(None, 'demo.kicad_pcb', engine=engine, out=out)          # built, never shown",
            "before = power_state(dialog)",
            "settled = dialog.settle(20)",
            "filled = power_state(dialog)",
            "shown = dialog.choose(1)",
            "building = dialog.build()",
            "in_flight = power_state(dialog)",
            "twice = dialog.follow()                                  # a second press while pcbx works asks nothing",
            "dialog.settle(20)",
            "built = power_state(dialog)",
            "following = dialog.follow()",
            "dialog.settle(20)",
            "seen = {'before': before, 'settled': settled, 'filled': filled, 'shown': shown, 'building': building, 'in_flight': in_flight,",
            "        'twice': twice, 'built': built, 'following': following, 'followed': power_state(dialog), 'calls': engine.calls,",
            "        'boards': sorted(set(engine.boards)), 'title': dialog.GetTitle()}",
            "dialog.give_up()",
            "dialog.Destroy()",
            "print(json.dumps(seen))",
        ])
        out = str(self.tmp / "out")
        before, filled = seen["before"], seen["filled"]
        self.assertEqual(seen["title"], "pcbx - the supply rails of this board")
        self.assertEqual((before["head"], before["asking"], before["build"], before["follow"], before["shown"]),
                         ("pcbx is reading the saved board ...", True, False, False, False))
        self.assertTrue(seen["settled"])
        self.assertEqual(filled["head"].replace("\n", " "), LINES["plan_head"])
        self.assertEqual((filled["rows"], filled["chosen"]), (LINES["plan_rows"], 0))
        self.assertEqual((filled["build"], filled["follow"], filled["open"], filled["asking"]), (True, True, False, False))
        self.assertEqual(seen["shown"][:len(LINES["plan_rail_1"])], LINES["plan_rail_1"])
        self.assertEqual(seen["shown"][len(LINES["plan_rail_1"]):], ["", "THE COPPER LAYERS:"] + ["  " + line for line in LINES["plan_layers"]])
        self.assertTrue(seen["building"])
        self.assertFalse(seen["twice"])
        self.assertEqual((seen["in_flight"]["asking"], seen["in_flight"]["build"], seen["in_flight"]["follow"]), (True, False, False))
        self.assertEqual(seen["built"]["result"].splitlines(), "\n".join(LINES["built_bad"]).splitlines())
        self.assertEqual((seen["built"]["open"], seen["built"]["build"]), (True, True))
        self.assertTrue(seen["following"])
        self.assertEqual(seen["followed"]["result"].splitlines(), "\n".join(LINES["followed"]).splitlines())
        self.assertEqual(seen["calls"], [["layers"], ["build", "--out", out + "_power_build"], ["follow", "--out", out + "_power_follow"]])
        self.assertEqual(seen["boards"], ["demo.kicad_pcb"], "every question is asked of the saved board")

    def test_the_ics_fill_and_the_ticks_and_the_scope_are_the_words_of_the_run(self):
        seen = self.run_in_kicad([
            "engine = Engine(polls=2)",
            "dialog = fan_out_window.FanOutDialog(None, 'demo.kicad_pcb', engine=engine, out=out)       # built, never shown",
            "before = fan_state(dialog)",
            "settled = dialog.settle(20)",
            "filled = fan_state(dialog)",
            "shown = dialog.choose(1)",
            "fanning = dialog.fan()                                   # every IC ticked: the command's own default, no list",
            "in_flight = fan_state(dialog)",
            "dialog.settle(20)",
            "made = fan_state(dialog)",
            "two = dialog.tick(['U3', 'U9'])",
            "dialog.scope_all.SetValue(True)",
            "dialog.fan()",
            "dialog.settle(20)",
            "none = dialog.tick([])",
            "idle = [dialog.fan(), fan_state(dialog)['run']]",
            "seen = {'before': before, 'settled': settled, 'filled': filled, 'shown': shown, 'fanning': fanning, 'in_flight': in_flight,",
            "        'made': made, 'two': two, 'none': none, 'idle': idle, 'calls': engine.calls, 'title': dialog.GetTitle()}",
            "dialog.give_up()",
            "dialog.Destroy()",
            "print(json.dumps(seen))",
        ])
        out = str(self.tmp / "out")
        before, filled = seen["before"], seen["filled"]
        self.assertEqual(seen["title"], "pcbx - the fan-out of this board's ICs")
        self.assertEqual((before["head"], before["asking"], before["run"], before["shown"]),
                         ("pcbx is reading the saved board ...", True, False, False))
        self.assertTrue(seen["settled"])
        self.assertEqual(filled["head"].replace("\n", " "), LINES["table_head"])
        self.assertEqual((filled["rows"], filled["ticked"], filled["chosen"], filled["scope"]),
                         (LINES["table_rows"], ["U3", "U5", "U9"], 0, "supply"))
        self.assertEqual(filled["detail"].splitlines(), LINES["table_part_0"])
        self.assertEqual((filled["run"], filled["open"]), (True, False))
        self.assertEqual(seen["shown"], LINES["table_part_1"])
        self.assertTrue(seen["fanning"])
        self.assertEqual((seen["in_flight"]["asking"], seen["in_flight"]["run"]), (True, False))
        self.assertTrue(seen["in_flight"]["result"].startswith("pcbx is laying pin, stub and via for 3 parts on a copy of the board"))
        self.assertEqual(seen["made"]["result"].splitlines(), "\n".join(LINES["made"]).splitlines())
        self.assertEqual((seen["made"]["open"], seen["made"]["run"]), (True, True))
        self.assertEqual((seen["two"], seen["none"]), (["U3", "U9"], []))
        self.assertEqual(seen["idle"], [False, False], "nothing ticked: nothing is asked, the button is not live")
        self.assertEqual(seen["calls"], [["table"], ["run", "--out", out + "_fanout_run", "--scope", "supply"],
                                         ["run", "--out", out + "_fanout_run", "--scope", "all", "--ref", "U3,U9"]])

    def test_parts_handed_in_by_the_area_dialog_are_the_only_ones_ticked_and_a_part_that_is_no_ic_is_named(self):
        seen = self.run_in_kicad([
            "engine = Engine()",
            "dialog = fan_out_window.FanOutDialog(None, 'demo.kicad_pcb', engine=engine, out=out, refs=['C6', 'U5'])",
            "dialog.settle(20)",
            "state = fan_state(dialog)",
            "dialog.fan()",
            "dialog.settle(20)",
            "seen = {'state': state, 'calls': engine.calls}",
            "dialog.give_up()",
            "dialog.Destroy()",
            "print(json.dumps(seen))",
        ])
        state = seen["state"]
        self.assertEqual((state["ticked"], state["chosen"]), (["U5"], 1))
        self.assertEqual(state["head"].replace("\n", " "), LINES["table_head"] + " Not an IC of this board, and not fanned out: C6.")
        self.assertEqual(seen["calls"][-1], ["run", "--out", str(self.tmp / "out") + "_fanout_run", "--scope", "supply", "--ref", "U5"])

    def test_boards_with_nothing_to_do_say_so_in_one_line_and_an_engine_without_an_answer_is_said(self):
        seen = self.run_in_kicad([
            "power = power_window.PowerDialog(None, 'none.kicad_pcb', engine=Engine(), out=out)",
            "power.settle(20)",
            "fan = fan_out_window.FanOutDialog(None, 'none.kicad_pcb', engine=Engine(), out=out)",
            "fan.settle(20)",
            "broken = power_window.PowerDialog(None, 'broken.kicad_pcb', engine=Engine(), out=out)",
            "broken.settle(20)",
            "lost = fan_out_window.FanOutDialog(None, 'broken.kicad_pcb', engine=Engine(), out=out)",
            "lost.settle(20)",
            "seen = {'power': power_state(power), 'asked': [power.build(), power.follow(), fan.fan()], 'fan': fan_state(fan),",
            "        'broken': power_state(broken), 'lost': fan_state(lost)}",
            "for one in (power, fan, broken, lost):",
            "    one.give_up()",
            "    one.Destroy()",
            "print(json.dumps(seen))",
        ])
        power, fan = seen["power"], seen["fan"]
        self.assertTrue(power["head"].replace("\n", " ").startswith("This board has no supply rail pcbx would carry by a region or a "
                                                                    "plane: every rail stays a track."), power["head"])
        self.assertEqual((len(power["rows"]), power["build"], power["follow"]), (3, False, False))
        self.assertEqual(seen["asked"], [False, False, False])
        self.assertEqual(fan["head"].replace("\n", " "), "This board has no IC pcbx would fan out: the table is for parts v1's "
                                                         "classification calls an IC.")
        self.assertEqual((fan["rows"], fan["run"]), ([], False))
        self.assertEqual(seen["broken"]["head"].replace("\n", " "), "pcbx could not read the board's supply rails: " + NO_ANSWER)
        self.assertEqual(seen["lost"]["head"].replace("\n", " "), "pcbx could not read the board's ICs: " + NO_ANSWER)
        self.assertEqual((seen["broken"]["build"], seen["lost"]["run"]), (False, False))

    def test_closing_ends_the_question_in_flight(self):
        seen = self.run_in_kicad([
            "seen = {}",
            "for name, make in (('power', power_window.PowerDialog), ('fanout', fan_out_window.FanOutDialog)):",
            "    slow = Engine(polls=10 ** 6)",
            "    closing = make(None, 'demo.kicad_pcb', engine=slow, out=out)       # as the button shows it: NOT modal; 'Close' pressed",
            "    closing.on_leave(wx.CommandEvent(wx.wxEVT_BUTTON, closing.close_button.GetId()))",
            "    seen[name] = {'modal': closing.IsModal(), 'cancelled': slow.asked[0].cancelled, 'timer': closing.timer.IsRunning(),",
            "                  'asking': closing.asking is not None, 'going': closing.closed}",
            "print(json.dumps(seen))",
        ])
        for name in ("power", "fanout"):
            self.assertEqual(seen[name], {"modal": False, "cancelled": True, "timer": False, "asking": False, "going": True}, name)

    def test_every_control_of_both_dialogs_has_a_stable_wx_name(self):
        """D-047: who drives a dialog from outside finds every control with wx.FindWindowByName(name, dialog)."""
        seen = self.run_in_kicad([
            "power = power_window.PowerDialog(None, 'demo.kicad_pcb', engine=Engine(), out=out)",
            "power.settle(20)",
            "fan = fan_out_window.FanOutDialog(None, 'demo.kicad_pcb', engine=Engine(), out=out)",
            "fan.settle(20)",
            "taking = (wx.TextCtrl, wx.Button, wx.ListBox, wx.RadioButton)",
            "seen = {'power': names(power, power_window, taking), 'fanout': names(fan, fan_out_window, taking)}",
            "for one in (power, fan):",
            "    one.give_up()",
            "    one.Destroy()",
            "print(json.dumps(seen))",
        ])
        wanted = {"power": ("pcbx.power", ("head", "rail_list", "detail", "result", "build_button", "follow_button", "open_button",
                                           "close_button")),
                  "fanout": ("pcbx.fanout", ("head", "part_list", "detail", "scope_supply", "scope_all", "result", "run_button",
                                             "open_button", "close_button"))}
        for key, (name, controls) in wanted.items():
            with self.subTest(dialog=key):
                names = sorted(name + "." + control for control in controls)
                found = seen[key]
                self.assertEqual((found["dialog"], found["constant"]), (name, name))
                self.assertEqual(found["names"], names, "the names a driver may rely on")
                self.assertEqual(found["own"], names, "every control carries its name")
                self.assertEqual(found["found"], names, "wx finds each control by its name, and no other one")
                self.assertEqual(found["attributes"], names, "a name says which attribute of the dialog the control is")
                self.assertEqual(found["unnamed"], [], "a control that takes input and has no name of the dialog's")


# ================================================================================= the dialogs and the engine
WITH_THE_ENGINE = [
    "import sys, json, os",
    "sys.path.insert(0, sys.argv[1])",
    "import wx",
    "app = wx.App(False)",
    "from pcbx_kicad import power_regions, power_window, fan_out, fan_out_window",
    "power_board, fan_board, ref = sys.argv[2], sys.argv[3], sys.argv[4]",
    "dialog = power_window.PowerDialog(None, power_board)                   # built, never shown; it asks the engine itself,",
    "first = dialog.head.GetLabel()                                         # and its run folder is the button's own",
    "settled = dialog.settle(900)",
    "power = {'first': first, 'settled': settled, 'head': dialog.head.GetLabel(), 'rows': dialog.rail_list.GetItems(),",
    "         'detail': dialog.detail.GetValue(), 'can_build': dialog.build_button.IsEnabled()}",
    "power['building'] = dialog.build()",
    "dialog.settle(3600)",
    "judge = (dialog.done.result or {}).get('judge') or {}",
    "power['built'] = {'text': dialog.result.GetValue(), 'folder': dialog.run_folder, 'ok': bool(dialog.done.ok),",
    "                  'exit': dialog.done.exit_code, 'said': dialog.done.said, 'board': judge.get('board'),",
    "                  'open': dialog.open_button.IsEnabled(), 'lines': power_regions.built_lines(dialog.done, 'build')}",
    "dialog.give_up()",
    "dialog.Destroy()",
    "dialog = fan_out_window.FanOutDialog(None, fan_board)",
    "dialog.settle(900)",
    "fan = {'head': dialog.head.GetLabel(), 'rows': dialog.part_list.GetItems(), 'refs': [row['ref'] for row in dialog.rows],",
    "       'scope': dialog.scope()}",
    "fan['ticked'] = dialog.tick([ref])",
    "fan['fanning'] = dialog.fan()",
    "dialog.settle(3600)",
    "judge = (dialog.made.result or {}).get('judge') or {}",
    "fan['made'] = {'text': dialog.result.GetValue(), 'folder': dialog.run_folder, 'ok': bool(dialog.made.ok),",
    "               'exit': dialog.made.exit_code, 'said': dialog.made.said, 'board': judge.get('board'),",
    "               'open': dialog.open_button.IsEnabled(), 'lines': fan_out.fanned_lines(dialog.made)}",
    "dialog.give_up()",
    "dialog.Destroy()",
    "print(json.dumps({'power': power, 'fan': fan}))",
]


def files_of(folder: Path) -> dict:
    """{path below `folder`: sha256} of every file that is not in a run folder of pcbx."""
    found = {}
    for path in sorted(folder.rglob("*")):
        relative = path.relative_to(folder)
        if path.is_file() and relative.parts[0] != kicad.RUN_FOLDER_NAME:
            found[relative.as_posix()] = hashlib.sha256(path.read_bytes()).hexdigest()
    return found


@unittest.skipIf(QUICK, "PCBX_QUICK=1: the engine builds a plane and fans a part out; KiCad fills and judges (minutes)")
class TheDialogsWithTheEngine(unittest.TestCase):
    """The two dialogs and the REAL engine on copies of the inputs of two feature scenes - F2 `plane_under_every_via`
    (RoyalBlue54L-Feather: VDD as a plane) and F3 `supply_pins_reach_their_planes` (KiCad's demo board `video`, U3) -,
    the run folders where the button puts them: under each project's own pcbx_out (B-332)."""

    @classmethod
    def setUpClass(cls):
        try:
            kicad.find()
        except kicad.KiCadError as error:
            raise unittest.SkipTest(f"no KiCad here: {error}")
        for scene, _stem in ENGINE_SCENES.values():
            if not (SCENES / scene / "in").is_dir():
                raise unittest.SkipTest(f"the input of the scene {scene} is not here")
        cls.tmp = TMP / f"test_plugin_power_fanout_engine_{uuid.uuid4().hex[:8]}"
        cls.homes, cls.boards, cls.before = {}, {}, {}
        for name, (scene, stem) in ENGINE_SCENES.items():
            cls.homes[name] = cls.tmp / name
            shutil.copytree(SCENES / scene / "in", cls.homes[name])
            cls.boards[name] = cls.homes[name] / f"{stem}.kicad_pcb"
            cls.before[name] = files_of(cls.homes[name])
        out = kicad.run_python("\n".join(WITH_THE_ENGINE), [str(PLUGIN), str(cls.boards["power"]), str(cls.boards["fan"]), FAN_REF],
                               timeout=7200)
        cls.seen = json.loads(out.strip().splitlines()[-1])

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_power_reads_the_rails_and_builds_the_plane_under_the_projects_own_pcbx_out(self):
        power = self.seen["power"]
        self.assertEqual(power["first"], "pcbx is reading the saved board ...")
        self.assertTrue(power["settled"])
        self.assertIn(" supply rail", power["head"])
        self.assertTrue(any(row.startswith("VDD   -   a PLANE on In3.Cu") for row in power["rows"]), power["rows"])
        self.assertIn("WHY: ", power["detail"])
        self.assertTrue(power["can_build"] and power["building"])
        built = power["built"]
        self.assertTrue(built["ok"], built["said"])
        self.assertEqual(built["exit"], 0, built["text"])
        self.assertEqual(built["text"].splitlines(), "\n".join(built["lines"]).splitlines(), "the text is the model's, line for line")
        self.assertTrue(built["lines"][0].startswith("EVERY REGION STANDS: 1 rail - "), built["lines"][0])
        self.assertTrue(any(line.startswith("  VDD on In3.Cu (plane): ") and "KiCad's fill: one piece" in line for line in built["lines"]),
                        built["lines"])
        self.assertEqual(built["lines"][-1], AS_IT_WAS)
        folder = Path(built["folder"])
        self.assertEqual(folder.parent, self.homes["power"] / kicad.RUN_FOLDER_NAME, "the run folder the button gives: under pcbx_out")
        self.assertTrue(folder.name.startswith("power_build_"), folder.name)
        self.assertEqual(Path(built["board"]).parent.parent, folder, "the copy KiCad filled and judged lies in that run folder")
        self.assertTrue(Path(built["board"]).is_file())
        self.assertTrue(built["open"])

    def test_fan_out_names_the_ics_and_fans_the_ticked_one_out_under_the_projects_own_pcbx_out(self):
        fan = self.seen["fan"]
        self.assertIn(FAN_REF, fan["refs"])
        self.assertEqual(len(fan["rows"]), len(fan["refs"]))
        self.assertEqual((fan["ticked"], fan["scope"], fan["fanning"]), ([FAN_REF], "supply", True))
        made = fan["made"]
        self.assertTrue(made["ok"], made["said"])
        self.assertEqual(made["text"].splitlines(), "\n".join(made["lines"]).splitlines(), "the text is the model's, line for line")
        self.assertEqual(made["exit"], 0, made["text"])
        self.assertEqual(made["lines"][-1], AS_IT_WAS)
        folder = Path(made["folder"])
        self.assertEqual(folder.parent, self.homes["fan"] / kicad.RUN_FOLDER_NAME, "the run folder the button gives: under pcbx_out")
        self.assertTrue(folder.name.startswith("fanout_run_"), folder.name)
        self.assertTrue(made["open"])

    def test_the_projects_are_as_they_were_and_nothing_new_stands_in_them_but_pcbx_out(self):
        for name, home in self.homes.items():
            with self.subTest(project=name):
                self.assertEqual(files_of(home), self.before[name], "every file the project had is what it was, byte for byte")
                new = sorted(path.name for path in home.iterdir() if path.name not in {before.split("/")[0] for before in self.before[name]})
                self.assertEqual(new, [kicad.RUN_FOLDER_NAME])


# ================================================================================================ the button
class TheButtonAndTheTwoDialogs(unittest.TestCase):
    """action.PcbxAction.Run in KiCad's own Python, every window a stand-in: `Power` and `Fan-out` stand behind v1's
    five; each starts no run and shows no values - its dialog is shown, NOT modal, with the board's file."""

    @classmethod
    def setUpClass(cls):
        try:
            kicad.find()
        except kicad.KiCadError as error:
            raise unittest.SkipTest(f"no KiCad here: {error}")

    def test_power_and_fan_out_stand_in_the_first_box_and_open_their_dialogs_not_modal(self):
        board = ROOT / "bench" / "boards" / "public_rp2040_minimal" / "place" / "RP2040_minimal.kicad_pcb"
        out = kicad.run_python("\n".join([
            "import sys, json, os",
            "sys.path.insert(0, sys.argv[1])",
            "import wx",
            "app = wx.App(False)",
            "import pcbnew",
            "from pcbx_kicad import action, areas_window, fan_out_window, launcher, lengths_window, power_window, values_window",
            "seen, wanted = [], [None]",
            "class Board(object):                                   # the open board: its file name is all the button may ask",
            "    def GetFileName(self):",
            "        return sys.argv[2]",
            "    def GetFootprints(self):",
            "        seen.append(['THE FOOTPRINTS WERE READ'])",
            "        return []",
            "class Choices(object):                                 # stands in for the first box: `wanted` is taken",
            "    def __init__(self, parent, message, title, choices):",
            "        seen.append(['choices', list(choices)])",
            "        self.choices = list(choices)",
            "    def ShowModal(self):",
            "        return wx.ID_OK",
            "    def GetSelection(self):",
            "        return self.choices.index(wanted[0])",
            "    def Destroy(self):",
            "        pass",
            "def stand_in(name):",
            "    class Dialog(object):",
            "        def __init__(self, parent, board_path):",
            "            seen.append([name, os.path.basename(board_path)])",
            "        def Show(self):",
            "            seen.append(['shown, not modal'])",
            "        def ShowModal(self):",
            "            seen.append(['MODAL'])",
            "    return Dialog",
            "pcbnew.GetBoard = lambda: Board()",
            "action.wx.SingleChoiceDialog = Choices",
            "power_window.PowerDialog = stand_in('power')",
            "fan_out_window.FanOutDialog = stand_in('fanout')",
            "lengths_window.LengthsDialog = lambda *a, **k: seen.append(['lengths'])",
            "areas_window.AreasDialog = lambda *a, **k: seen.append(['areas'])",
            "values_window.ValuesDialog = lambda *a, **k: seen.append(['values'])",
            "action._start = lambda *a, **k: seen.append(['start'])",
            "action._ask_time = lambda *a, **k: seen.append(['time'])",
            "action.wx.MessageBox = lambda *a, **k: seen.append(['A BOX', str(a[0])])   # C-753: no path of the button opens a real box in a test",
            "for label in (action.POWER_LABEL, action.FANOUT_LABEL):",
            "    wanted[0] = label",
            "    action.PcbxClassicAction().Run()",
            "print(json.dumps({'seen': seen, 'dialogs': list(action.DIALOGS), 'dialog_labels': list(action.DIALOGS.values()),",
            "                  'power': action.POWER_LABEL, 'fanout': action.FANOUT_LABEL,",
            "                  'labels': [launcher.ACTIONS[name] for name in launcher.ORDER]}))",
        ]), [str(PLUGIN), str(board)], timeout=300)
        seen = json.loads(out.strip().splitlines()[-1])
        self.assertEqual(seen["dialogs"], ["power", "fanout", "lengths", "area"], "behind v1's five; `Area` stays the last choice")
        choices = ["choices", seen["labels"] + seen["dialog_labels"]]
        self.assertEqual(seen["seen"], [choices, ["power", "RP2040_minimal.kicad_pcb"], ["shown, not modal"],
                                        choices, ["fanout", "RP2040_minimal.kicad_pcb"], ["shown, not modal"]],
                         "no values dialog, no time, no run, no other dialog, no footprint read - and KiCad stays usable")
        self.assertTrue(seen["power"].startswith("Power: the supply rails"), seen["power"])
        self.assertTrue(seen["fanout"].startswith("Fan-out: which ICs can have their vias under the body"), seen["fanout"])


if __name__ == "__main__":
    unittest.main()
