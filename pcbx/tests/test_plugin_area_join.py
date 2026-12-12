"""
C-744 - the plugin reaches THE BOARD-LEVEL JOB BETWEEN THE PROVEN AREAS: what the areas dialog says of `pcbx area join`
(A-104; D-099's taken-off stubs, B-326) - the model pcbx/plugin/pcbx_kicad/area_join.py, without KiCad and without wx.

THE DOCUMENTS (fixtures/c/area_join_documents.json; the file says how each was made): SIX ARE THE COMMAND'S OWN. Four
are what `pcbx area join` PRINTED on BUILDER-A's rows of 12-10 - pw_foc_drive with two giant ICs and all five pins met
(`open_all_met`), public_rp2040_minimal where the job FELL BACK to v1's own stage (`fell_back`), where the stub of an
exit nobody met was TAKEN OFF (`taken_off`, D-099) and where the guard said CHANGED (`changed`, exit 4). Two are his
records of a run folder laid into the envelope the command prints: the stage's judge refused the board (`refused`),
and the scene of A-105 that ended `joined` with three giant ICs. One is shaped by hand: `no_giant`.

  * the command line; a dialog that has no proven board says so and asks nothing;
  * THE VERDICT FIRST, the state in the dialog's words and then the engine's own sentence, word for word: joined,
    OPEN, REFUSED, CHANGED - and that the job fell back to v1's own stage where it did; an input the command
    refuses (no area is a giant IC) is said with the engine's reason;
  * a line an area: a giant IC with its pins met, what it holds and UNCHANGED - or CHANGED with the engine's sentences
    - or open ground for the job with the engine's own reason (`why_not`);
  * D-099: the stub of an exit nobody met is TAKEN OFF - the area's line says how many tracks and vias went, the
    exit's line says NOT MET with the engine's reason (and not `not met` twice);
  * a line an exit with its rating; the nets between two giant ICs; KiCad's count of the connections, the copper
    that was locked and the ways out, what the stage was held against, what its judge named - or that it names
    no finding: the DRC of the result is said either way - and under the closure too, where the job fell back; a
    board that is not published is called so;
  * NOTHING IS RECKONED: every figure of every line is a figure of the document;
  * the whole text: the verdict first, the result board and `a COPY` last.
NOT HERE: the dialog's button and its text control (the window's cases, in KiCad's Python, by day).
"""
import importlib
import json
import sys
import types
import unittest
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PACKAGE = ROOT / "pcbx" / "plugin" / "pcbx_kicad"
DOCUMENTS = json.loads((Path(__file__).resolve().parent / "fixtures" / "c" / "area_join_documents.json").read_text(encoding="utf-8"))["documents"]
REAL = ("fell_back", "open_all_met", "refused", "joined", "taken_off", "changed")
PRINTED = ("fell_back", "open_all_met", "taken_off", "changed")        # the command's stdout, as it was printed
AS_IT_WAS = "Your board file and the open board are as they were: the result is a COPY."
FELL_BACK = ("THE JOB FELL BACK TO v1's OWN ROUTE STAGE: the judge refused the board under the areas' closure, so the areas' "
             "copper was given up and the published board is v1's own - no area is joined on it.")


def load_plugin(*names):
    """Modules of the plugin package by their files, under a package of the test's own (the real package registers
    its action when it is imported and needs KiCad's pcbnew and wx)."""
    package_name = f"pcbx_kicad_under_test_{uuid.uuid4().hex[:6]}"
    package = types.ModuleType(package_name)
    package.__path__ = [str(PACKAGE)]
    sys.modules[package_name] = package
    return [importlib.import_module(f"{package_name}.{name}") for name in names]


def figures_of(node) -> set:
    """Every number of a document's part as the dialog writes one (up to 4 decimals, no trailing zeros)."""
    found = set()
    if isinstance(node, dict):
        for value in node.values():
            found |= figures_of(value)
    elif isinstance(node, (list, tuple)):
        found.add(str(len(node)))                                     # how many rows a list has is a figure of the document
        for value in node:
            found |= figures_of(value)
    elif isinstance(node, (int, float)) and not isinstance(node, bool):
        text = "%.4f" % abs(float(node))
        found.add(text.rstrip("0").rstrip(".") or "0")
    elif isinstance(node, str):                                       # a number in a sentence of the engine is the engine's
        found |= set(numbers_in(node))
    return found


def numbers_in(text: str) -> list:
    """The words of a line that are numbers, as they stand in it."""
    words = text.replace("(", " ").replace(")", " ").replace(",", " ").replace(";", " ").replace(":", " ").split()
    return [word.rstrip(".") for word in words if word.rstrip(".").replace(".", "", 1).isdigit()]


class TheModel(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.launcher, cls.values, cls.join = load_plugin("launcher", "board_values", "area_join")

    def answer(self, name):
        document = DOCUMENTS[name]
        return self.values.Answer(document, exit_code=document["exit_code"])

    def test_the_fixture_holds_the_commands_own_documents_and_what_the_model_reads_of_them(self):
        self.assertEqual(sorted(DOCUMENTS), sorted(REAL + ("no_giant",)))
        for name in REAL:
            document = DOCUMENTS[name]
            with self.subTest(document=name):
                self.assertEqual(sorted(document), ["command", "errors", "exit_code", "ok", "result", "version", "warnings"])
                self.assertEqual(document["command"], "area join")
                result = document["result"]
                for key in ("state", "areas", "between_areas", "connections", "nets_open", "exits", "copper", "closure", "stage",
                            "board", "out"):
                    self.assertIn(key, result)
                for area in result["areas"]:
                    self.assertEqual(sorted(set(area) - {"exits_taken_off"}),
                                     ["changed", "giant", "holds", "id", "pins", "pins_reached", "proof", "unchanged", "why_not"])
                for entry in result["exits"]:
                    self.assertEqual(sorted(entry), ["area", "current_a", "layer", "net", "ok", "pin", "said"])
                self.assertEqual(sorted(set(result["copper"]) - {"taken_off"}), ["changed", "gone", "locked", "of_the_input", "ways_out"])
                self.assertEqual(sorted(set(result["stage"]) - {"given_up"}), ["against", "command", "exit_code", "gate", "moved_parts", "result"])
                self.assertNotIn(":\\\\", json.dumps(document), "no path of the PC the record was made on")
        self.assertEqual([DOCUMENTS[name]["result"]["state"] for name in REAL], ["open", "open", "refused", "joined", "open", "changed"])
        self.assertEqual([DOCUMENTS[name]["exit_code"] for name in REAL], [1, 1, 3, 0, 1, 4])
        for name in PRINTED:                                                 # what the command prints today holds the keys of D-099
            result = DOCUMENTS[name]["result"]
            self.assertTrue(all("exits_taken_off" in area for area in result["areas"]), name)
            self.assertIn("taken_off", result["copper"])
            self.assertIn("given_up", result["stage"])
        self.assertEqual([error["code"] for error in DOCUMENTS["changed"]["errors"]], ["bug"])

    def test_the_command_line(self):
        home = str(ROOT)
        python = self.launcher.engine_python(home)
        self.assertEqual(self.join.command(home, "C:\\run\\demo.kicad_pro", "C:\\b\\pcbx_out\\area_join_1"),
                         [python, "-m", "pcbx", "area", "join", "C:\\run\\demo.kicad_pro", "--out", "C:\\b\\pcbx_out\\area_join_1"])
        self.assertEqual(self.join.command(home, "p.kicad_pro", "out", areas="a.json", before="b.kicad_pcb", time_limit=600)[6:],
                         ["--out", "out", "--areas", "a.json", "--before", "b.kicad_pcb", "--time-limit", "600"])

    def test_without_a_proven_board_nothing_is_asked(self):
        asking = self.join.start(str(ROOT / "tmp" / "no_such_proof.kicad_pro"), "out", home=str(ROOT))
        self.assertTrue(asking.done())
        self.assertIn("prove an area first", asking.answer().said)
        self.assertEqual(self.join.join_lines(asking.answer()),
                         ["pcbx could not join the areas: " + asking.answer().said, AS_IT_WAS])

    def test_the_verdict_stands_first_with_the_engines_own_sentence(self):
        said = {"joined": "JOINED: every connection between the giant ICs is routed, and every giant IC is as it was.",
                "open_all_met": "OPEN: the board-level job left connections or pins open.",
                "taken_off": "OPEN: the board-level job left connections or pins open.",
                "refused": "REFUSED: the judge of the route stage refuses the board - no board is published.",
                "changed": "CHANGED - THIS IS NO RESULT: the job changed what a proven area holds. The board is set aside."}
        for name, first in said.items():
            with self.subTest(document=name):
                answer = self.answer(name)
                lines = self.join.verdict_lines(answer)
                self.assertEqual(lines[0], first)
                self.assertEqual(lines[1:], ["  pcbx says: " + error["message"] for error in DOCUMENTS[name]["errors"]])
                self.assertEqual(self.join.join_lines(answer)[:len(lines)], lines, "the verdict is the first thing of the whole text")
                self.assertEqual(self.join.state_of(answer), DOCUMENTS[name]["result"]["state"])
        self.assertEqual(self.join.verdict_lines(self.answer("joined")), [said["joined"]])
        self.assertEqual(self.join.verdict_lines(None), [])

    def test_a_job_that_fell_back_to_v1s_own_stage_says_so(self):
        answer = self.answer("fell_back")
        lines = self.join.verdict_lines(answer)
        self.assertEqual(lines[:2], ["OPEN: the board-level job left connections or pins open.", FELL_BACK])
        self.assertEqual(lines[2], "  pcbx says: " + DOCUMENTS["fell_back"]["errors"][0]["message"])
        self.assertEqual(self.join.area_lines(answer), [
            "J2_conn - no giant IC, open ground for the job: given up - it was a giant IC, and the stage's judge refused the board "
            "under the closure",
            "U3_mcu - no giant IC, open ground for the job: it is not proven: 15 failing rows"])
        stage = self.join.stage_lines(answer)
        at = stage.index("UNDER THE CLOSURE the stage had ended with exit code 3; its judge named:")
        refused = DOCUMENTS["fell_back"]["result"]["stage"]["given_up"]["gate"]["breaks"]
        self.assertEqual(stage[at + 1:at + 1 + len(refused)], [f"  {entry['rule']}: {entry['detail']}" for entry in refused])
        self.assertEqual(self.join.exit_lines(answer), [], "no pin is met on v1's own board: the document names no exit")
        for name in ("open_all_met", "refused", "joined", "taken_off", "changed"):
            self.assertEqual(self.join.given_up(self.answer(name)), {})
            self.assertNotIn(FELL_BACK, self.join.join_lines(self.answer(name)))

    def test_a_line_an_area_a_giant_ic_or_open_ground_with_the_engines_reason(self):
        self.assertEqual(self.join.area_lines(self.answer("open_all_met")), [
            "J4_conn - a GIANT IC: 2 of 2 pins met; it holds 3 parts, 9 tracks, 0 vias - UNCHANGED",
            "J3_conn - a GIANT IC: 3 of 3 pins met; it holds 5 parts, 24 tracks, 0 vias - UNCHANGED",
            "U8_gate_driver - no giant IC, open ground for the job: it is not proven: 1 failing row"])
        self.assertEqual(self.join.area_lines(self.answer("refused"))[0],
                         "J2_conn - a GIANT IC: 2 of 3 pins met; it holds 3 parts, 22 tracks, 4 vias - not compared: the stage published "
                         "no board")
        changed = self.join.area_lines(self.answer("changed"))
        sentences = DOCUMENTS["changed"]["result"]["areas"][0]["changed"]      # the engine's own, a line each
        self.assertEqual(changed[:3], ["J2_conn - a GIANT IC: 2 of 3 pins met; it holds 3 parts, 22 tracks, 4 vias - CHANGED:"]
                         + ["    " + sentence for sentence in sentences])
        self.assertEqual(sentences[0], "the track of /QSPI_SS on F.Cu (90.4500, 83.9000) - (91.0500, 83.9000), 0.15 mm is gone")
        self.assertEqual(len(sentences), 2)
        for name in REAL:                                                    # the reason is the engine's own, word for word
            lines = self.join.area_lines(self.answer(name))
            for area in DOCUMENTS[name]["result"]["areas"]:
                if not area["giant"]:
                    self.assertIn(area["id"] + " - no giant IC, open ground for the job: " + area["why_not"], lines)

    def test_d_099_the_stub_of_an_exit_nobody_met_is_taken_off_and_said(self):
        answer = self.answer("taken_off")
        areas = self.join.area_lines(answer)
        self.assertEqual(areas[:2], [
            "J2_conn - a GIANT IC: 2 of 3 pins met; it holds 3 parts, 22 tracks, 4 vias - UNCHANGED",
            "  3 tracks and vias of its exits that nobody met were TAKEN OFF (D-099): the published board holds no copper that hangs "
            "on nothing; the area is held against what it held before less them, and its proof stands"])
        self.assertEqual(len(DOCUMENTS["taken_off"]["result"]["areas"][0]["exits_taken_off"]), 3)
        not_met = DOCUMENTS["taken_off"]["result"]["exits"][2]              # the engine's sentence begins `not met: `
        self.assertEqual(not_met["said"], "not met: no copper of the board arrived at this exit - the area's own stub that ended on "
                                          "it (3 piece(s)) is not on the board (an end in the air is no pin of the result, D-099)")
        self.assertEqual(self.join.exit_lines(answer)[2],
                         "  J2_conn: /QSPI_SS on F.Cu at (91.37, 84.225) - NOT MET: " + not_met["said"][len("not met: "):])
        self.assertEqual(self.join.exit_lines(answer)[2].lower().count("not met"), 1)
        self.assertIn("  1 track or via of its exits that nobody met was TAKEN OFF (D-099): the published board holds no copper that "
                      "hangs on nothing; the area is held against what it held before less them, and its proof stands",
                      self.join.area_lines(self.answer("changed")))
        one = {"exits_taken_off": ["17b8b924-0de4-47ab-ac06-1484a1be2207"]}
        self.assertTrue(self.join.taken_off_said(one).startswith("  1 track or via of its exits that nobody met was TAKEN OFF (D-099)"))
        for nothing in ({}, {"exits_taken_off": []}, {"exits_taken_off": None}):
            self.assertEqual(self.join.taken_off_said(nothing), "")
        for name in ("fell_back", "open_all_met", "refused", "joined"):      # no stub went (or a record of before the key):
            self.assertFalse(any("TAKEN OFF" in line for line in self.join.area_lines(self.answer(name))))    # no sentence, no fault

    def test_a_line_an_exit_with_its_rating_and_the_nets_between_the_giant_ics(self):
        self.assertEqual(self.join.exit_lines(self.answer("open_all_met")), [
            "  J4_conn: current analog reading on F.Cu at (129.2823, 92.63) - met",
            "  J4_conn: GND on F.Cu at (133.9539, 92.63), rated 1 A - met",
            "  J3_conn: Net-(U4-A) on F.Cu at (117.128, 44.0399) - met",
            "  J3_conn: Net-(U11-A) on F.Cu at (117.128, 46.1602) - met",
            "  J3_conn: 3V3 on F.Cu at (115.3597, 53.847), rated 0.0066 A - met"])
        self.assertEqual(self.join.exit_lines(self.answer("refused"))[2],
                         "  J2_conn: /QSPI_SS on F.Cu at (91.37, 84.225) - NOT MET: the copper that ends on this exit is not joined to "
                         "the rest of its net outside")
        self.assertEqual(self.join.between_lines(self.answer("joined")), ["  /LINK: between a, c - routed"])
        self.assertEqual(self.join.between_lines(self.answer("open_all_met")), [])
        met_further = {"area": "A", "net": "N", "pin": [1.0, 2.0], "layer": "F.Cu", "current_a": None, "ok": True,
                       "said": "met where the area's stub ends, 0.1 mm beyond the exit's point"}
        document = dict(DOCUMENTS["joined"], result=dict(DOCUMENTS["joined"]["result"], exits=[met_further]))
        self.assertEqual(self.join.exit_lines(self.values.Answer(document, exit_code=0)),
                         ["  A: N on F.Cu at (1, 2) - met: met where the area's stub ends, 0.1 mm beyond the exit's point"])

    def test_what_the_stage_did_in_the_engines_own_counts(self):
        stage = self.join.stage_lines(self.answer("open_all_met"))
        self.assertEqual(stage, [
            "KiCad counts 2 of 96 connections open on the board the stage published.",
            "open nets: /p+, Motor out",
            "copper of this run on the board before the job: 33 tracks and vias LOCKED (what a giant IC holds), 40 as ways out (what "
            "an area that is no giant IC holds: the stage goes on from it and may take it off); 4 taken off before the stage.",
            "the stage: v1's route stage, exit code 1, held against the board as it came.",
            "the stage's judge names no finding: it holds pcbx's hard rules, and what KiCad's DRC counts, against the board "
            "as it came."])
        for name in ("fell_back", "joined", "taken_off"):                 # the judge is said also where it has nothing to name
            self.assertIn(stage[-1], self.join.stage_lines(self.answer(name)), name)
        refused = self.join.stage_lines(self.answer("refused"))
        self.assertFalse(any("names no finding" in line for line in refused), "a judge with findings names them")
        result = DOCUMENTS["refused"]["result"]
        for gate, said in (({"ok": False, "breaks": []}, ["the stage's judge REFUSES the board and names no finding."]),
                           ({}, []), (None, [])):                        # a document without a judge's word: nothing is said of it
            document = dict(DOCUMENTS["refused"], result=dict(result, stage=dict(result["stage"], gate=gate)))
            lines = self.join.stage_lines(self.values.Answer(document, exit_code=3))
            self.assertEqual([line for line in lines if "judge" in line], said, gate)
        self.assertEqual(refused[0], "KiCad counts 51 of 148 connections open on the board the stage ended with - it is NOT published.")
        self.assertTrue(refused[1].startswith("open nets: /GPIO0, /GPIO1, /GPIO10, "), refused[1])
        self.assertTrue(refused[1].endswith(" ... and 31 more"), refused[1])
        breaks = DOCUMENTS["refused"]["result"]["stage"]["gate"]["breaks"]
        self.assertIn(f"the stage's judge names {len(breaks)} findings:", refused)
        self.assertIn(f"  {breaks[0]['rule']}: {breaks[0]['detail']}", refused)
        changed = self.join.stage_lines(self.answer("changed"))
        self.assertIn("LOCKED COPPER THAT IS NOT AS IT WAS: 2 gone, 0 altered.", changed)
        self.assertEqual(changed[0], "KiCad counts 21 of 148 connections open on the board the stage ended with - it is NOT published.")

    def test_nothing_is_reckoned_in_the_dialog(self):
        """Every figure of the lines of the areas, the exits and the stage is a figure of the document (or the count of
        one of its lists) - the dialog adds, subtracts and divides nothing."""
        for name, document in DOCUMENTS.items():
            if document["result"] is None:
                continue
            known = figures_of(document["result"])
            answer = self.answer(name)
            shown = (self.join.area_lines(answer) + self.join.exit_lines(answer) + self.join.between_lines(answer)
                     + self.join.stage_lines(answer))
            for line in shown:
                told = line.split(" ... and ")[0]                         # (`and n more`: how many rows the dialog leaves out)
                for number in numbers_in(told.replace("D-099", "").replace("v1's", "")):
                    self.assertIn(number, known, f"{name}: `{number}` of `{line}` is no figure of the document")

    def test_the_whole_text_the_verdict_first_the_result_board_last(self):
        lines = self.join.join_lines(self.answer("open_all_met"))
        self.assertEqual(lines[0], "OPEN: the board-level job left connections or pins open.")
        self.assertEqual([line for line in lines if line.isupper() or line.endswith(":") and not line.startswith(" ")][:2],
                         ["THE AREAS:", "THE EXITS (the pins of the giant ICs):"])
        self.assertIn("Note: " + DOCUMENTS["open_all_met"]["warnings"][0], lines)
        self.assertTrue(lines[-2].startswith("result board (a COPY): "), lines[-2])
        self.assertTrue(lines[-2].endswith("FOC drive v2.1.kicad_pcb"), lines[-2])
        self.assertEqual(lines[-1], AS_IT_WAS)
        self.assertEqual(self.join.join_lines(self.answer("refused"))[-2:], ["the job published no board", AS_IT_WAS])
        self.assertEqual(self.join.result_board(self.answer("refused")), "")
        refusal = self.join.join_lines(self.answer("no_giant"))
        self.assertEqual(refusal, ["pcbx could not join the areas: " + self.answer("no_giant").said, AS_IT_WAS])
        self.assertIn("no area of this board is a giant IC", refusal[0])
        self.assertEqual(self.join.join_lines(None), [])


if __name__ == "__main__":
    unittest.main()
