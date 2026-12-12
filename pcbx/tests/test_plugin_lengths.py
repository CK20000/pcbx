"""
Tests of the plugin's `Lengths` (task C-737, F6 x F4): the model pcbx/plugin/pcbx_kicad/lengths.py - without KiCad and
without wx -, the dialog pcbx_kicad/lengths_window.py and the button's new choice.

THE DOCUMENTS ARE REAL: fixtures/c/tune_documents.json holds what `pcbx tune groups | length | rules | run` printed
for the designers' routed system76_launch and buspirate5 (fixtures/c/make_tune_documents.py: every sentence word for
word; what was cut is named in the file). What the model must show is DERIVED FROM THE DOCUMENT in each test - the
nets a document names as bent, the counts its judge holds - so that a fixture made again by a later engine is held
by the same tests.

* THE MODEL (class TheModel): the command lines; a board without a file; the words `tune length` is asked with (the
  nets of the groups; none where a name holds a comma); the ONE line above the list - how many groups, how many with
  a rule, the pairs nobody names - and the one line of a board WITHOUT a group; a row a group with what its nets
  are held to; the chosen group in full: each net with the length the engine counted, the base marked, the nets
  left out with their reason, the rule, and WHY THIS TOLERANCE in the engine's own sentence with formula and
  source; a group without a rule says why; what `tune rules` wrote, the verdict first; what `tune run` did, THE
  VERDICT FIRST - every group inside, or the engine's own sentences for what is not, then every net that could not
  be brought inside with its reason, every net that was bent with its bumps and millimetres, KiCad's count before
  and after, the result board, and that the saved board is as it was; the whole account, a line a net; an engine
  that could not answer is said in every place;
* THE DIALOG (class TheDialogInKiCad), built in KiCad's own Python with wx and never shown, its engine a stand-in
  that answers with the real documents: it is there before pcbx has answered; then the groups stand in the list,
  the nets' lengths are asked for and the first group is shown in full; a chosen row is shown in full; `Write the
  rules into a copy` and `Tune on a copy` ask pcbx with a run folder each and show its verdict; the box hands on
  `--locked`; `Every net of the run` shows the account; a board without a group says so in one line and offers
  neither; a refused run folder and an engine without an answer are said; closing ends a question in flight;
  every control has its wx name (D-047);
* THE BUTTON (class TheButtonAndTheLengths): `Lengths` stands in the first box behind v1's five and before `Area`;
  it starts no run and shows no values - the lengths dialog is shown, NOT modal, with the board's file;
* THE DIALOG AND THE ENGINE (class TheDialogWithTheEngine; needs KiCad for the judge; left out under PCBX_QUICK=1):
  on a copy of the designer's routed StickHub the dialog lists the board's eight USB pairs with their lengths,
  writes their rules and tunes - into run folders UNDER THE PROJECT'S OWN pcbx_out, where the button puts them
  (C-740) -, every group stands inside and nothing is bent; every file the project had is what it was, byte for
  byte, and nothing new stands in its folder but pcbx_out.

C-743 - THE ACCOUNT OF `tune groups` (where every net stands on the board as routed): the model's cases on a document
with one are test_plugin_lengths_account.py's. HERE the fixture's documents are held WITHOUT it (taken out below: an
engine before C-742 - two questions, the lengths of `tune length`), and the window has two cases with it: the page
is filled from the ONE document, and only the nets its account does not count are asked of `tune length`. The
dialog with the real engine asks once and says of the StickHub's eight pairs that they stand inside.

NOT TESTED, and said: the dialog on a person's screen in an open KiCad - the list under the pointer, the texts as
wx wraps them, the click itself.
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
QUICK = os.environ.get("PCBX_QUICK") == "1"
REAL = ROOT / "boards" / "stickhub"                       # the designer's routed StickHub: eight USB pairs, all inside
REAL_STEM = "StickHub"
# THE BUTTON's case needs a board FILE and nothing of it: the benchmark's route input of the same board, which is IN GIT.
# (C-753, 2026-12-10: boards/ is not in git - in a clone the real button answered the missing file with a message box
# on the screen. Since then every case that runs the real button has a stand-in for wx.MessageBox too.)
IN_GIT = ROOT / "bench" / "boards" / "stickhub" / "route" / f"{REAL_STEM}.kicad_pcb"
FIXTURE = json.loads((Path(__file__).resolve().parent / "fixtures" / "c" / "tune_documents.json").read_text(encoding="utf-8"))
DOCUMENTS = FIXTURE["documents"]
# C-743: a document of `tune groups` by an engine with C-742 has its `account`. This file's cases hold the dialog on
# documents WITHOUT one - it is taken out here; HAND are the three small documents with one (their file says how
# they were made)
for _document in DOCUMENTS.values():
    if isinstance(_document.get("result"), dict):
        _document["result"].pop("account", None)
HAND = json.loads((Path(__file__).resolve().parent / "fixtures" / "c" / "tune_groups_account.json").read_text(encoding="utf-8"))["documents"]
BOARDS = ("launch", "buspirate5")
NO_GROUP = ("This board has no length group: pcbx finds no pair and no bus on it whose interface it can name - nothing "
            "to match, no rule to write.")
AS_IT_WAS = "Your board file and the open board are as they were: the result is a COPY."


def load_plugin(*names):
    """Modules of the plugin package by their files, under a package of the test's own (the real package registers
    its action when it is imported and needs KiCad's pcbnew and wx)."""
    package_name = f"pcbx_kicad_under_test_{uuid.uuid4().hex[:6]}"
    package = types.ModuleType(package_name)
    package.__path__ = [str(PACKAGE)]
    sys.modules[package_name] = package
    return [importlib.import_module(f"{package_name}.{name}") for name in names]


def document_of(result, exit_code=0, errors=(), warnings=(), command="tune x"):
    return {"ok": exit_code == 0, "command": command, "version": "0.1.0", "exit_code": exit_code, "result": result,
            "warnings": list(warnings), "errors": list(errors)}


NONE = document_of({"board": "bare", "groups": [], "with_rule": 0, "unnamed": []}, command="tune groups")
ALONE = document_of({"board": "bare", "groups": [], "with_rule": 0,
                     "unnamed": [{"nets": ["/X_P", "/X_N"], "found_by": "net names that differ by their polarity alone", "said": ""}]},
                    warnings=["/X_P / /X_N: two nets that differ by their polarity alone, but nothing names their interface - no "
                              "group, no rule (name it in the board's knowledge file to make it one)"], command="tune groups")
REFUSED = document_of(None, 2, [{"code": "input", "message": "--out C:\\boards\\rules lies in the project's own folder: pcbx never "
                                 "writes into a project (HR-OUT-01) - give a run folder under C:\\boards\\pcbx_out or a folder "
                                 "outside the project"}], command="tune rules")
NO_ANSWER = "pcbx gave no answer (exit code 4): ValueError: boom"


class TheModel(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.launcher, cls.values, cls.lengths = load_plugin("launcher", "board_values", "lengths")

    def answer(self, name):
        document = DOCUMENTS[name] if isinstance(name, str) else name
        return self.values.Answer(document, exit_code=document["exit_code"])

    def test_the_fixture_holds_the_engines_own_documents_of_both_boards(self):
        self.assertEqual(sorted(DOCUMENTS), sorted(f"{board}_{kind}" for board in BOARDS for kind in ("groups", "length", "rules", "run")))
        for name, document in DOCUMENTS.items():
            with self.subTest(document=name):
                self.assertEqual(document["command"], "tune " + name.split("_")[-1])
                self.assertEqual(sorted(document), ["command", "errors", "exit_code", "ok", "result", "version", "warnings"])
                self.assertNotIn(":\\\\", json.dumps(document), "no path of the PC the fixture was made on")
        for board in BOARDS:
            self.assertTrue(DOCUMENTS[f"{board}_groups"]["result"]["groups"], f"{board} has length groups")
            self.assertEqual(DOCUMENTS[f"{board}_rules"]["result"]["groups"], DOCUMENTS[f"{board}_groups"]["result"]["groups"])

    def test_the_command_lines(self):
        home, board = str(ROOT), "C:\\boards\\demo.kicad_pcb"
        python = self.launcher.engine_python(home)
        self.assertEqual(self.lengths.command(home, board, "groups"), [python, "-m", "pcbx", "tune", "groups", board])
        self.assertEqual(self.lengths.command(home, board, "run", "--out", "C:\\boards\\pcbx_out\\tune_run_1", "--locked")[3:],
                         ["tune", "run", board, "--out", "C:\\boards\\pcbx_out\\tune_run_1", "--locked"])
        self.assertEqual(self.lengths.SLOW, ("rules", "run"))

    def test_a_board_without_a_file_is_told_to_be_saved(self):
        asking = self.lengths.start(str(ROOT / "tmp" / "no_such_board.kicad_pcb"), "groups", home=str(ROOT))
        self.assertTrue(asking.done())
        self.assertIn("save it first", asking.answer().said)

    def test_the_words_the_lengths_are_asked_with(self):
        for board in BOARDS:
            found = self.answer(f"{board}_groups")
            nets = sorted({net for group in found.result["groups"] for net in group["nets"]})
            self.assertEqual(self.lengths.nets_words(found), ["--nets", ",".join(nets)])
            self.assertEqual(sorted(DOCUMENTS[f"{board}_length"]["result"]["total_mm"]), nets, "the fixture's lengths are these nets'")
        self.assertEqual(self.lengths.nets_words(self.answer(NONE)), [])
        comma = document_of({"board": "x", "groups": [{"id": "pair A,1 A,2", "nets": ["A,1", "A,2"]}], "unnamed": []})
        self.assertEqual(self.lengths.nets_words(self.answer(comma)), [], "the engine parts the list at commas: every net is asked")
        self.assertEqual(self.lengths.nets_words(self.values.Answer(said=NO_ANSWER)), [])
        self.assertEqual(self.lengths.lengths_of(self.answer("launch_length")), DOCUMENTS["launch_length"]["result"]["total_mm"])
        self.assertEqual(self.lengths.lengths_of(None), {})

    def test_the_one_line_above_the_list(self):
        for board in BOARDS:
            groups = DOCUMENTS[f"{board}_groups"]["result"]["groups"]
            unnamed = DOCUMENTS[f"{board}_groups"]["result"]["unnamed"]
            line = self.lengths.head_line(self.answer(f"{board}_groups"))
            ruled = sum(1 for group in groups if group["rule"])
            self.assertTrue(line.startswith(f"{len(groups)} length groups on the saved board, {ruled} with a rule for KiCad."), line)
            self.assertEqual("no interface anybody names" in line, bool(unnamed))
        self.assertEqual(self.lengths.head_line(self.answer(NONE)), NO_GROUP)                     # ONE line, and nothing beside it
        alone = self.lengths.head_line(self.answer(ALONE))
        self.assertEqual(alone, NO_GROUP + " 1 pair has the names of a pair and no interface anybody names: no group, no rule "
                                           "(the last rows).")
        self.assertEqual(self.lengths.head_line(self.values.Answer(said=NO_ANSWER)),
                         "pcbx could not read the board's length groups: " + NO_ANSWER)
        self.assertEqual(self.lengths.head_line(None), "")

    def test_a_row_a_group_and_what_its_nets_are_held_to(self):
        found = self.answer("launch_groups")
        groups = found.result["groups"]
        rows = self.lengths.group_rows(found)
        self.assertEqual([row["id"] for row in rows], [group["id"] for group in groups] + [
            " / ".join(entry["nets"]) for entry in found.result["unnamed"]])
        for row, group in zip(rows, groups):
            with self.subTest(group=group["id"]):
                self.assertIs(row["group"], group)
                self.assertTrue(row["said"].startswith(group["id"] + "   -   " + group["what"] + "   -   "), row["said"])
                self.assertIn(self.lengths.tolerance_said(group), row["said"])
                self.assertEqual(row["said"].endswith("NO RULE"), not group["rule"])
                held = self.lengths.tolerance_said(group)
                if group["kind"] == "pair_skew":
                    self.assertEqual(held, "its two lines within %s mm of each other" % self.lengths.number(group["tolerance_mm"], 2))
                elif group.get("compared") == "base":
                    self.assertEqual(held, "each net within %s mm of %s, either way"
                                     % (self.lengths.number(group["tolerance_mm"], 2), group["base"]))
        clocked = [group for group in groups if group.get("compared") == "base"]
        self.assertTrue(clocked, "system76_launch has a bus that is held against its clock (its Quad-SPI flash)")
        # the other forms, each in the group's own figures
        self.assertEqual(self.lengths.tolerance_said({"kind": "group_skew", "tolerance_mm": 4.2, "compared": "longest", "base": "/CLK"}),
                         "every net within 4.2 mm of the longest")
        self.assertEqual(self.lengths.tolerance_said({"kind": "length", "window_mm": {"min": 10.0, "max": 12.5}}),
                         "each net between 10 and 12.5 mm")
        self.assertEqual(self.lengths.tolerance_said({"kind": "length", "window_mm": {"min": None, "max": 30.0}}), "each net at most 30 mm")
        # a pair nobody names is a row of its own, behind the groups
        rows = self.lengths.group_rows(self.answer(ALONE))
        self.assertEqual([(row["id"], row["group"], row["said"]) for row in rows],
                         [("/X_P / /X_N", None, "(no group)   /X_P / /X_N   -   nothing names its interface")])
        self.assertEqual(rows[0]["note"], ALONE["warnings"][0])
        self.assertEqual(self.lengths.group_rows(self.answer(NONE)), [])
        self.assertEqual(self.lengths.group_rows(self.values.Answer(said=NO_ANSWER)), [])

    def test_the_chosen_group_in_full_with_its_lengths_and_the_reason_of_its_tolerance(self):
        found, counted = self.answer("launch_groups"), self.answer("launch_length")
        total = counted.result["total_mm"]
        rows = self.lengths.group_rows(found, counted)
        for row in rows:
            group = row["group"]
            if group is None:
                continue
            with self.subTest(group=group["id"]):
                lines = self.lengths.detail_lines(row, counted)
                self.assertTrue(lines[0].startswith(f"{group['id']} - {group['what']} ({group['interface']}): "), lines[0])
                self.assertEqual(lines[1], "held to: " + self.lengths.tolerance_said(group))
                for net in group["nets"]:                          # each net with the length THE ENGINE counted - no other figure
                    mark = "   (the base)" if group.get("base") == net else ""
                    self.assertIn(f"  {net}   {self.lengths.number(total[net])} mm{mark}", lines)
                for left in group.get("left_out") or []:
                    self.assertIn(f"  not matched: {left['net']} - {left['why']}", lines)
                self.assertIn(self.lengths.rule_said(group), lines)
                self.assertIn("found by: " + group["found_by"], lines)
                self.assertIn("WHY THIS TOLERANCE: " + group["reason"]["said"], lines)       # the engine's sentence, word for word
                self.assertIn("  " + group["reason"]["formula"], lines)
                self.assertIn("  source: " + group["reason"]["source"], lines)
        clocked = next(row for row in rows if row["group"] and row["group"].get("left_out"))
        self.assertTrue(any(line.startswith("  not matched: ") for line in self.lengths.detail_lines(clocked, counted)),
                        "the select of the Quad-SPI bus is named as left out, with the engine's reason")
        # before the lengths are counted - or where they could not be - a net says so and nothing is made up
        lines = self.lengths.detail_lines(rows[0])
        self.assertIn(f"  {rows[0]['group']['nets'][0]}   (no length counted)", lines)
        self.assertEqual(self.lengths.detail_lines(None), [])
        # a pair nobody names: the engine's own warning is its text; the dialog edits nothing
        alone = self.lengths.group_rows(self.answer(ALONE))[0]
        lines = self.lengths.detail_lines(alone)
        self.assertTrue(lines[0].startswith("/X_P / /X_N - two nets that differ by their polarity alone"), lines[0])
        self.assertIn("pcbx says: " + ALONE["warnings"][0], lines)
        self.assertTrue(lines[-1].startswith("To make it a group, name its interface in the board's knowledge file"), lines[-1])

    def test_a_group_without_a_rule_says_why(self):
        ruled = DOCUMENTS["launch_groups"]["result"]["groups"][0]
        self.assertEqual(self.lengths.rule_said(ruled), "KiCad gets the rule '" + ruled["rule_name"] + "'")
        die = dict(ruled, rule=False, not_measurable="die_length -1518.485687 mm on U15.1")
        self.assertEqual(self.lengths.rule_said(die), "NO rule and not tuned: die_length -1518.485687 mm on U15.1 is a pad-to-die "
                                                      "length no package has - KiCad adds it into the net's length")
        self.assertEqual(self.lengths.rule_said(dict(ruled, rule=False)), "NO rule for KiCad - its reason says why")
        self.assertEqual(self.lengths.rule_said(dict(ruled, rule=False, too_small="its share is below 0.01 mm")),
                         "NO rule: its share is below 0.01 mm")
        row = self.lengths.group_rows(self.answer(document_of({"board": "x", "groups": [die], "unnamed": []},
                                                              warnings=[die["id"] + ": no rule and not tuned - it is said"])))[0]
        self.assertTrue(row["said"].endswith("   -   NO RULE"), row["said"])
        self.assertIn("Note: " + die["id"] + ": no rule and not tuned - it is said", self.lengths.detail_lines(row))

    def test_what_tune_rules_wrote_the_verdict_first(self):
        for board in BOARDS:
            with self.subTest(board=board):
                written = self.answer(f"{board}_rules")
                result = written.result
                lines = self.lengths.rules_lines(written)
                groups, rules = len(result["groups"]), len(result["rules"])
                self.assertEqual(lines[0], f"{rules} rules for {groups} groups written into a COPY of the project: {result['file']}")
                self.assertTrue(result["file"].startswith("<scratch>"), result["file"])          # the copy, never the project
                self.assertIn("  " + result["rules"][0], lines)
                for entry in result["skipped"]:
                    self.assertIn(f"  {entry['id']}: {entry['why']}", lines)
                if result.get("clocks"):
                    net, length = sorted(result["clocks"].items())[0]
                    self.assertIn(f"  {net}   {self.lengths.number(length)} mm", lines)
                    self.assertTrue(any("write the rules again when one of these nets is moved" in line for line in lines))
                self.assertTrue(lines[-1].endswith(AS_IT_WAS), lines[-1])
        self.assertEqual(self.lengths.rules_lines(self.answer(REFUSED)),
                         ["pcbx did not write the rules: " + REFUSED["errors"][0]["message"]])
        self.assertEqual(self.lengths.rules_lines(self.values.Answer(said=NO_ANSWER)), ["pcbx did not write the rules: " + NO_ANSWER])
        self.assertEqual(self.lengths.rules_lines(None), [])

    def test_what_tune_run_did_the_verdict_first(self):
        for board in BOARDS:
            with self.subTest(board=board):
                document = DOCUMENTS[f"{board}_run"]
                tuned = self.answer(f"{board}_run")
                result, judge = document["result"], document["result"]["judge"]
                lines = self.lengths.run_lines(tuned)
                rows = [(group, row) for group in result["groups"] for row in group["nets"]]
                counted = f"({len(result['groups'])} groups, {result['nets_lengthened']} net" \
                          + ("" if result["nets_lengthened"] == 1 else "s") + " lengthened)"
                # THE VERDICT FIRST: the engine's exit code decides it, and its own sentences say what is not inside
                self.assertEqual(self.lengths.inside(tuned), document["exit_code"] == 0)
                if document["exit_code"] == 0:
                    self.assertTrue(lines[0].startswith("EVERY GROUP"), lines[0])
                else:
                    self.assertEqual(lines[0], f"NOT EVERY GROUP STANDS INSIDE {counted}. pcbx says:")
                    self.assertEqual(lines[1:1 + len(document["errors"])], ["  " + error["message"] for error in document["errors"]])
                self.assertIn(counted, lines[0])
                # what could not be brought inside, each net with the engine's reason
                outside = [(group, row) for group, row in rows if row["state"] in ("missing", "over")]
                self.assertEqual("NOT BROUGHT INSIDE, AND WHY:" in lines, bool(outside or any(
                    group.get("not_tuned") or group.get("kept") for group in result["groups"])))
                for group, row in outside[:5]:
                    said = "STILL TOO SHORT" if row["state"] == "missing" else "TOO LONG"
                    self.assertIn(f"  {row['net']} of {group['id']} - {said}: {row['reason']}", lines)
                # what was bent, and by how much: exactly the nets the document says got a meander
                bent = [(group, row) for group, row in rows if row["bumps"]]
                self.assertEqual(len(bent), result["nets_lengthened"])
                at = lines.index("BENT (a meander on a COPY of the board):")
                if not bent:
                    self.assertEqual(lines[at + 1], "  nothing: no net was lengthened")
                for number, (group, row) in enumerate(bent):
                    word = "bump" if row["bumps"] == 1 else "bumps"
                    self.assertEqual(lines[at + 1 + number],
                                     f"  {row['net']}: {row['bumps']} {word}, +{self.lengths.number(row['added_mm'])} mm: "
                                     f"{self.lengths.number(row['before_mm'])} -> {self.lengths.number(row['after_mm'])} mm   ({group['id']})")
                # KiCad's own count on the copy, before and after
                self.assertIn(f"KiCad's DRC under pcbx's {len(judge['rules'])} rules: skew violations {judge['skew_violations_before']} "
                              f"before, {judge['skew_violations']} after; length violations {judge['length_violations_before']} before, "
                              f"{judge['length_violations']} after.", lines)
                new = judge.get("errors_new") or {}
                if new:
                    self.assertIn("KiCad names errors the untuned board does not have: "
                                  + ", ".join(f"{name} ({count})" for name, count in sorted(new.items())), lines)
                else:
                    self.assertIn("KiCad names no error the untuned board does not have.", lines)
                for entry in judge["said"][:3]:
                    self.assertIn("  KiCad: " + entry["text"], lines)
                # the result is a COPY, and the last word is that the saved board is as it was
                self.assertEqual(lines[-2:], ["result board (a COPY): " + result["tuned"], AS_IT_WAS])
                self.assertEqual(self.lengths.result_board(tuned), result["tuned"])
                self.assertTrue(result["tuned"].startswith("<scratch>"), result["tuned"])
        self.assertEqual(self.lengths.run_lines(self.values.Answer(said=NO_ANSWER)), ["pcbx could not tune the board: " + NO_ANSWER])
        self.assertEqual(self.lengths.run_lines(None), [])
        self.assertEqual(self.lengths.result_board(None), "")
        self.assertFalse(self.lengths.inside(None))

    def test_the_run_of_system76_launch_names_the_clock_that_has_no_room(self):
        """The board of F4's negative scene: the clock of the Quad-SPI flash has no room on its short stretches - the
        run ends open, and the dialog's first lines say so in the engine's words."""
        document = DOCUMENTS["launch_run"]
        self.assertEqual(document["exit_code"], 1)
        lines = self.lengths.run_lines(self.answer("launch_run"))
        self.assertTrue(lines[0].startswith("NOT EVERY GROUP STANDS INSIDE ("), lines[0])
        missing = [row for group in document["result"]["groups"] for row in group["nets"] if row["state"] == "missing"]
        self.assertIn("/QSCK", [row["net"] for row in missing])
        self.assertTrue(any(line.startswith("  /QSCK of group qspi ") and " - STILL TOO SHORT: " in line for line in lines))
        self.assertTrue(any(line.startswith("  group qspi ") and " - KEEPS WHAT IT HAD: " in line for line in lines))
        bent = [row for group in document["result"]["groups"] for row in group["nets"] if row["bumps"]]
        self.assertGreaterEqual(len(bent), 4, "the four SuperSpeed pairs to the USB-C sockets get their bumps")

    def test_verdicts_of_runs_with_every_group_inside_and_of_groups_that_were_not_tuned(self):
        run = json.loads(json.dumps(DOCUMENTS["launch_run"]))                # a copy to make the other verdicts from
        pair = next(group for group in run["result"]["groups"] if not any(row["bumps"] for row in group["nets"])
                    and all(row["state"] in ("target", "within") for row in group["nets"]))
        inside = document_of(dict(run["result"], groups=[pair], nets_lengthened=0, nets_missing=0), 0, command="tune run")
        lines = self.lengths.run_lines(self.answer(inside))
        self.assertEqual(lines[0], "EVERY GROUP STANDS INSIDE ITS TOLERANCE (1 group, 0 nets lengthened).")
        self.assertNotIn("NOT BROUGHT INSIDE, AND WHY:", lines)
        self.assertIn("  nothing: no net was lengthened", lines)
        why = "the project's own rule 'usb uncoupled' bounds the uncoupled length of a differential pair at 2 mm - the pair is left as it is"
        untuned = document_of(dict(run["result"], groups=[pair, dict(pair, id="pair /A /B", not_tuned=why)], nets_lengthened=0), 0,
                              warnings=["pair /A /B: not tuned - " + why], command="tune run")
        lines = self.lengths.run_lines(self.answer(untuned))
        self.assertEqual(lines[0], "EVERY GROUP THAT WAS TUNED STANDS INSIDE - 1 of the 2 groups was NOT tuned (2 groups, 0 nets lengthened).")
        self.assertIn("  pair /A /B - NOT TUNED: " + why, lines)
        self.assertFalse(any(line.startswith("Note: pair /A /B") for line in lines), "a group's own warning is said once, in its place")
        none = document_of({"board": "bare", "groups": [], "nets_lengthened": 0, "judge": {}}, 0, command="tune run")
        self.assertEqual(self.lengths.run_lines(self.answer(none)), [NO_GROUP, AS_IT_WAS])

    def test_the_whole_account_a_line_a_net(self):
        for board in BOARDS:
            with self.subTest(board=board):
                result = DOCUMENTS[f"{board}_run"]["result"]
                lines = self.lengths.account_lines(self.answer(f"{board}_run"))
                self.assertEqual(len(lines), len(result["groups"]) + sum(len(group["nets"]) for group in result["groups"]))
                at = 0
                for group in result["groups"]:
                    self.assertTrue(lines[at].startswith(group["id"] + " - "), lines[at])
                    for number, row in enumerate(group["nets"], 1):
                        said = self.lengths.STATE_SAID[row["state"]]
                        self.assertEqual(lines[at + number], f"  {row['net']}   {self.lengths.number(row['before_mm'])} -> "
                                                             f"{self.lengths.number(row['after_mm'])} mm   {said}: {row['reason']}")
                    at += 1 + len(group["nets"])
        self.assertEqual(self.lengths.account_lines(self.values.Answer(said=NO_ANSWER)), ["pcbx could not tune the board: " + NO_ANSWER])

    def test_a_length_as_the_dialog_shows_it(self):
        self.assertEqual([self.lengths.number(value) for value in (23.89286, 13.0, 0.07, 0.000049, -0.00001, None, True)],
                         ["23.8929", "13", "0.07", "0", "0", "", ""])
        self.assertEqual(self.lengths.number(1.5, 2), "1.5")
        self.assertEqual(self.lengths.number("wide"), "wide")


# ===================================================================================== the dialog in KiCad's Python
STAND_IN = [
    "import sys, json, os",
    "sys.path.insert(0, sys.argv[1])",
    "import wx",
    "app = wx.App(False)",
    "from pcbx_kicad import lengths, lengths_window, board_values",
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
    "class Engine(object):                                  # stands in for pcbx_kicad.lengths: the board's name says which board",
    "    def __init__(self, polls=0):",
    "        self.calls, self.boards, self.asked, self.polls = [], [], [], polls",
    "    def start(self, board, kind, *words):",
    "        self.calls.append([kind] + list(words))",
    "        self.boards.append(board)",
    "        name = kind",
    "        if kind == 'groups' and board.startswith('none'):",
    "            name = 'groups_none'",
    "        if kind == 'groups' and board.startswith('broken'):",
    "            name = 'nothing'",
    "        if kind == 'rules' and board.startswith('refused'):",
    "            name = 'rules_refused'",
    "        if board.startswith('routed') and kind in ('groups', 'length'):       # C-743: a document with its account",
    "            name = kind + '_routed'",
    "        if board.startswith('held') and kind == 'groups':                     # ... whose account counts every net",
    "            name = 'groups_held'",
    "        self.asked.append(Asked(name, self.polls if kind == 'groups' else 0))",
    "        return self.asked[-1]",
    "def state(dialog):",
    "    return {'head': dialog.head.GetLabel(), 'rows': dialog.group_list.GetItems(), 'chosen': dialog.group_list.GetSelection(),",
    "            'detail': dialog.detail.GetValue(), 'result': dialog.result.GetValue(), 'rules': dialog.rules_button.IsEnabled(),",
    "            'run': dialog.run_button.IsEnabled(), 'locked': dialog.locked_box.IsEnabled(), 'account': dialog.account_button.IsEnabled(),",
    "            'open': dialog.open_button.IsEnabled(), 'asking': dialog.asking is not None, 'timer': dialog.timer.IsRunning(),",
    "            'shown': dialog.IsShown()}",
]


class TheDialogInKiCad(unittest.TestCase):
    """lengths_window.LengthsDialog in KiCad's own Python (the Python beside kicad-cli, with wx), never shown; its engine
    answers with the REAL documents of system76_launch."""

    @classmethod
    def setUpClass(cls):
        try:
            kicad.find()
        except kicad.KiCadError as error:
            raise unittest.SkipTest(f"no KiCad here: {error}")
        cls.launcher, cls.values, cls.lengths = load_plugin("launcher", "board_values", "lengths")
        cls.tmp = TMP / f"test_plugin_lengths_{uuid.uuid4().hex[:8]}"
        for name in ("out_tune_rules", "out_tune_run"):                 # the run folders the stand-in's answers stand for
            (cls.tmp / name).mkdir(parents=True)
        cls.documents = cls.tmp / "documents.json"
        cls.documents.write_text(json.dumps({
            "groups": DOCUMENTS["launch_groups"], "length": DOCUMENTS["launch_length"], "rules": DOCUMENTS["launch_rules"],
            "run": DOCUMENTS["launch_run"], "groups_none": NONE, "rules_refused": REFUSED, "nothing": NO_ANSWER,
            "groups_routed": HAND["hand_groups"], "length_routed": HAND["hand_length"], "groups_held": HAND["hand_groups_held"]}),
            encoding="utf-8")
        cls.found = cls.values.Answer(DOCUMENTS["launch_groups"], exit_code=0)
        cls.counted = cls.values.Answer(DOCUMENTS["launch_length"], exit_code=0)
        cls.rows = cls.lengths.group_rows(cls.found, cls.counted)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def run_in_kicad(self, lines):
        out = kicad.run_python("\n".join(STAND_IN + lines), [str(PLUGIN), str(self.documents), str(self.tmp / "out")], timeout=300)
        return json.loads(out.strip().splitlines()[-1])

    def as_shown(self, lines):
        """Lines as a text control gives them back: its text, parted at its line ends (whatever wx writes for one)."""
        return "\n".join(lines).splitlines()

    def test_the_groups_fill_the_lengths_are_asked_and_a_chosen_group_is_shown_in_full(self):
        seen = self.run_in_kicad([
            "engine = Engine(polls=2)",
            "dialog = lengths_window.LengthsDialog(None, 'demo.kicad_pcb', engine=engine, out=out)       # built, never shown",
            "before = state(dialog)",
            "settled = dialog.settle(20)",
            "filled = state(dialog)",
            "shown = dialog.choose(len(dialog.rows) - 1)",
            "chosen = state(dialog)",
            "seen = {'before': before, 'settled': settled, 'filled': filled, 'shown': shown, 'chosen': chosen, 'calls': engine.calls,",
            "        'boards': engine.boards, 'title': dialog.GetTitle(), 'beyond': dialog.choose(10 ** 6)}",
            "dialog.give_up()",
            "dialog.Destroy()",
            "print(json.dumps(seen))",
        ])
        before, filled, chosen = seen["before"], seen["filled"], seen["chosen"]
        self.assertEqual(seen["title"], "pcbx - the lengths of this board")
        self.assertEqual((before["head"], before["asking"], before["rules"], before["run"], before["locked"], before["shown"]),
                         ("pcbx is reading the saved board ...", True, False, False, False, False))
        self.assertTrue(seen["settled"])
        self.assertEqual(filled["head"].replace("\n", " "), self.lengths.head_line(self.found))
        self.assertEqual(filled["rows"], [row["said"] for row in self.rows])
        self.assertEqual(filled["chosen"], 0, "the first group is the chosen one once its lengths are counted")
        self.assertEqual(filled["detail"].splitlines(), self.as_shown(self.lengths.detail_lines(self.rows[0], self.counted)))
        self.assertEqual((filled["rules"], filled["run"], filled["locked"], filled["account"], filled["open"], filled["asking"]),
                         (True, True, True, False, False, False))
        self.assertEqual(filled["result"], "What pcbx says of the rules and of the tuning stands here.")
        last = len(self.rows) - 1
        self.assertEqual((chosen["chosen"], chosen["detail"].splitlines()),
                         (last, self.as_shown(self.lengths.detail_lines(self.rows[last], self.counted))))
        self.assertEqual(seen["shown"], self.lengths.detail_lines(self.rows[last], self.counted))
        self.assertEqual(seen["beyond"], [], "a row the list does not have shows nothing")
        self.assertEqual(seen["calls"], [["groups"], ["length"] + self.lengths.nets_words(self.found)])
        self.assertEqual(seen["boards"], ["demo.kicad_pcb", "demo.kicad_pcb"], "both on the saved board")

    def test_the_rules_go_into_a_copy_and_the_tuning_says_its_verdict_first(self):
        seen = self.run_in_kicad([
            "engine = Engine()",
            "dialog = lengths_window.LengthsDialog(None, 'demo.kicad_pcb', engine=engine, out=out)",
            "dialog.settle(20)",
            "writing = dialog.write_rules()",
            "in_flight = state(dialog)",
            "twice = dialog.write_rules()                             # a second press while pcbx works asks nothing",
            "dialog.settle(20)",
            "written = state(dialog)",
            "nothing_yet = dialog.show_account()",
            "tuning = dialog.tune()",
            "dialog.settle(20)",
            "tuned = state(dialog)",
            "account = dialog.show_account()",
            "accounted = state(dialog)",
            "dialog.locked_box.SetValue(True)",
            "dialog.tune()",
            "dialog.settle(20)",
            "seen = {'writing': writing, 'in_flight': in_flight, 'twice': twice, 'written': written, 'nothing_yet': nothing_yet,",
            "        'tuning': tuning, 'tuned': tuned, 'account': account, 'accounted': accounted, 'calls': engine.calls[2:],",
            "        'boards': sorted(set(engine.boards))}",
            "dialog.give_up()",
            "dialog.Destroy()",
            "print(json.dumps(seen))",
        ])
        out = str(self.tmp / "out")
        written = self.values.Answer(DOCUMENTS["launch_rules"], exit_code=DOCUMENTS["launch_rules"]["exit_code"])
        tuned = self.values.Answer(DOCUMENTS["launch_run"], exit_code=DOCUMENTS["launch_run"]["exit_code"])
        self.assertTrue(seen["writing"])
        self.assertFalse(seen["twice"])
        self.assertEqual((seen["in_flight"]["asking"], seen["in_flight"]["rules"], seen["in_flight"]["run"], seen["in_flight"]["open"]),
                         (True, False, False, False))
        self.assertEqual(seen["in_flight"]["result"], "pcbx is writing the rules of the groups into a copy of the project ...")
        self.assertEqual(seen["written"]["result"].splitlines(), self.as_shown(self.lengths.rules_lines(written)))
        self.assertEqual((seen["written"]["open"], seen["written"]["rules"], seen["written"]["run"], seen["written"]["account"]),
                         (True, True, True, False))
        self.assertEqual(seen["nothing_yet"], [], "no run yet: no account")
        self.assertTrue(seen["tuning"])
        lines = self.lengths.run_lines(tuned)
        self.assertEqual(seen["tuned"]["result"].splitlines(), self.as_shown(lines))
        self.assertEqual(seen["tuned"]["result"].splitlines()[0], lines[0], "the verdict is the first line")
        self.assertEqual((seen["tuned"]["account"], seen["tuned"]["open"]), (True, True))
        self.assertEqual(seen["account"], self.lengths.account_lines(tuned))
        self.assertEqual(seen["accounted"]["result"].splitlines(), self.as_shown(self.lengths.account_lines(tuned)))
        self.assertEqual(seen["calls"], [["rules", "--out", out + "_tune_rules"], ["run", "--out", out + "_tune_run"],
                                         ["run", "--out", out + "_tune_run", "--locked"]])
        self.assertEqual(seen["boards"], ["demo.kicad_pcb"], "every question is asked of the saved board")

    def test_a_document_with_its_account_fills_the_page_and_only_what_it_does_not_count_is_asked(self):
        """C-743: `tune groups` says where every net stands on the board as routed - the page is filled from that ONE
        document; `tune length` is asked for the nets of the one group that is held to nothing, and for no other."""
        seen = self.run_in_kicad([
            "engine = Engine()",
            "dialog = lengths_window.LengthsDialog(None, 'routed.kicad_pcb', engine=engine, out=out)",
            "settled = dialog.settle(20)",
            "filled = state(dialog)",
            "seen = {'settled': settled, 'filled': filled, 'second': dialog.choose(1), 'last': dialog.choose(len(dialog.rows) - 1),",
            "        'calls': engine.calls, 'boards': engine.boards}",
            "dialog.give_up()",
            "dialog.Destroy()",
            "print(json.dumps(seen))",
        ])
        found = self.values.Answer(HAND["hand_groups"], exit_code=0)
        counted = self.values.Answer(HAND["hand_length"], exit_code=0)
        rows = self.lengths.group_rows(found)
        filled = seen["filled"]
        self.assertTrue(seen["settled"])
        self.assertEqual(filled["head"].replace("\n", " "), self.lengths.head_line(found))
        self.assertIn("As routed: 1 inside, 3 OUTSIDE, 1 with a net that is not routed through, 1 held to nothing (no rule).",
                      filled["head"].replace("\n", " "))
        self.assertEqual(filled["rows"], [row["said"] for row in rows])
        self.assertEqual([said.split("   -   ")[-1] for said in filled["rows"]],
                         ["inside", "OUTSIDE (1 too short)", "OUTSIDE (1 too short, 1 too long)", "OUTSIDE (1 too short, 1 too long)",
                          "NOT ROUTED THROUGH: /O+", "NO RULE"])
        self.assertEqual((filled["chosen"], filled["detail"].splitlines()), (0, self.as_shown(self.lengths.detail_lines(rows[0], counted))))
        self.assertEqual(seen["second"], self.lengths.detail_lines(rows[1], counted))
        self.assertIn("  /B+   13.4391 mm   TOO SHORT by 0.2803 mm   (-0.4303 mm against /B-)", seen["second"])
        self.assertEqual(seen["last"][2:4], ["  /N+   5 mm", "  /N-   6 mm"], "the group that is held to nothing: `tune length`'s")
        self.assertEqual(seen["calls"], [["groups"], ["length", "--nets", "/N+,/N-"]])
        self.assertEqual(seen["boards"], ["routed.kicad_pcb", "routed.kicad_pcb"])

    def test_an_account_that_counts_every_net_is_the_one_question(self):
        seen = self.run_in_kicad([
            "engine = Engine()",
            "dialog = lengths_window.LengthsDialog(None, 'held.kicad_pcb', engine=engine, out=out)",
            "settled = dialog.settle(20)",
            "seen = {'settled': settled, 'filled': state(dialog), 'calls': engine.calls, 'counted': dialog.counted is not None}",
            "dialog.give_up()",
            "dialog.Destroy()",
            "print(json.dumps(seen))",
        ])
        found = self.values.Answer(HAND["hand_groups_held"], exit_code=0)
        rows = self.lengths.group_rows(found)
        filled = seen["filled"]
        self.assertTrue(seen["settled"])
        self.assertEqual((seen["calls"], seen["counted"]), ([["groups"]], False), "no second question: the document says the lengths")
        self.assertEqual(filled["head"].replace("\n", " "), self.lengths.head_line(found))
        self.assertEqual((filled["chosen"], filled["detail"].splitlines()), (0, self.as_shown(self.lengths.detail_lines(rows[0]))))
        self.assertEqual((filled["rules"], filled["run"], filled["locked"], filled["asking"]), (True, True, True, False))

    def test_a_board_without_a_group_says_so_in_one_line_and_offers_neither(self):
        seen = self.run_in_kicad([
            "engine = Engine()",
            "dialog = lengths_window.LengthsDialog(None, 'none.kicad_pcb', engine=engine, out=out)",
            "dialog.settle(20)",
            "seen = {'state': state(dialog), 'rules': dialog.write_rules(), 'run': dialog.tune(), 'calls': engine.calls}",
            "dialog.give_up()",
            "dialog.Destroy()",
            "print(json.dumps(seen))",
        ])
        state = seen["state"]
        self.assertEqual(state["head"].replace("\n", " "), NO_GROUP)
        self.assertEqual((state["rows"], state["rules"], state["run"], state["locked"], state["account"], state["open"]),
                         ([], False, False, False, False, False))
        self.assertEqual((seen["rules"], seen["run"]), (False, False))
        self.assertEqual(seen["calls"], [["groups"]], "no length is asked for, nothing is written")

    def test_a_refused_run_folder_and_an_engine_without_an_answer_are_said(self):
        seen = self.run_in_kicad([
            "engine = Engine()",
            "dialog = lengths_window.LengthsDialog(None, 'refused.kicad_pcb', engine=engine, out=out + '_nowhere')",
            "dialog.settle(20)",
            "dialog.write_rules()",
            "dialog.settle(20)",
            "refused = state(dialog)",
            "broken = lengths_window.LengthsDialog(None, 'broken.kicad_pcb', engine=Engine(), out=out)",
            "broken.settle(20)",
            "seen = {'refused': refused, 'broken': state(broken)}",
            "for one in (dialog, broken):",
            "    one.give_up()",
            "    one.Destroy()",
            "print(json.dumps(seen))",
        ])
        self.assertEqual(seen["refused"]["result"], "pcbx did not write the rules: " + REFUSED["errors"][0]["message"])
        self.assertEqual((seen["refused"]["open"], seen["refused"]["rules"]), (False, True), "nothing to open; the button is live again")
        broken = seen["broken"]
        self.assertEqual(broken["head"].replace("\n", " "), "pcbx could not read the board's length groups: " + NO_ANSWER)
        self.assertEqual((broken["rows"], broken["rules"], broken["run"]), ([], False, False))

    def test_closing_ends_the_question_in_flight(self):
        seen = self.run_in_kicad([
            "slow = Engine(polls=10 ** 6)",
            "leaving = lengths_window.LengthsDialog(None, 'demo.kicad_pcb', engine=slow, out=out)",
            "leaving.give_up()",
            "seen = {'cancelled': slow.asked[0].cancelled, 'left': state(leaving)}",
            "slower = Engine(polls=10 ** 6)                         # the dialog as the button shows it: NOT modal; 'Close' pressed",
            "closing = lengths_window.LengthsDialog(None, 'demo.kicad_pcb', engine=slower, out=out)",
            "event = wx.CommandEvent(wx.wxEVT_BUTTON, closing.close_button.GetId())",
            "closing.on_leave(event)",
            "seen['closed'] = {'modal': closing.IsModal(), 'cancelled': slower.asked[0].cancelled, 'timer': closing.timer.IsRunning(),",
            "                  'asking': closing.asking is not None, 'going': closing.closed, 'before': leaving.closed}",
            "leaving.Destroy()",
            "print(json.dumps(seen))",
        ])
        self.assertTrue(seen["cancelled"])
        self.assertEqual((seen["left"]["asking"], seen["left"]["timer"]), (False, False))
        self.assertEqual(seen["closed"], {"modal": False, "cancelled": True, "timer": False, "asking": False, "going": True,
                                          "before": False})

    def test_every_control_has_a_stable_wx_name(self):
        """D-047: who drives the dialog from outside finds every control with wx.FindWindowByName(name, dialog) -
        `pcbx.lengths.<attribute>`. No control that takes input is without a name."""
        seen = self.run_in_kicad([
            "dialog = lengths_window.LengthsDialog(None, 'demo.kicad_pcb', engine=Engine(), out=out)",
            "dialog.settle(20)",
            "named = dialog.named()",
            "def walk(window):",
            "    for child in window.GetChildren():",
            "        yield child",
            "        for below in walk(child):",
            "            yield below",
            "taking = (wx.TextCtrl, wx.Button, wx.ListBox, wx.CheckBox)",
            "seen = {'dialog': dialog.GetName(), 'constant': lengths_window.NAME, 'names': sorted(named),",
            "        'found': sorted(name for name, control in named.items() if wx.FindWindowByName(name, dialog) is control),",
            "        'own': sorted(name for name, control in named.items() if control.GetName() == name),",
            "        'attributes': sorted(name for name, control in named.items()",
            "                             if getattr(dialog, name[len(lengths_window.NAME) + 1:]) is control),",
            "        'unnamed': [type(child).__name__ + ' ' + child.GetName() for child in walk(dialog)",
            "                    if isinstance(child, taking) and child.GetName() not in named]}",
            "dialog.give_up()",
            "dialog.Destroy()",
            "print(json.dumps(seen))",
        ])
        names = sorted(["pcbx.lengths." + name for name in (
            "head", "group_list", "detail", "result", "locked_box", "rules_button", "run_button", "account_button", "open_button",
            "close_button")])
        self.assertEqual((seen["dialog"], seen["constant"]), ("pcbx.lengths", "pcbx.lengths"))
        self.assertEqual(seen["names"], names, "the names a driver may rely on")
        self.assertEqual(seen["own"], names, "every control carries its name")
        self.assertEqual(seen["found"], names, "wx finds each control by its name, and no other one: the names are unique")
        self.assertEqual(seen["attributes"], names, "a name says which attribute of the dialog the control is")
        self.assertEqual(seen["unnamed"], [], "a control that takes input and has no name of the dialog's")


# ================================================================================================ the button
class TheButtonAndTheLengths(unittest.TestCase):
    """action.PcbxAction.Run in KiCad's own Python, every window a stand-in: `Lengths` stands behind v1's five and
    before `Area`; it starts no run and shows no values - the lengths dialog is shown, NOT modal, with the board's
    file. Nothing of the open board is read for it."""

    @classmethod
    def setUpClass(cls):
        try:
            kicad.find()
        except kicad.KiCadError as error:
            raise unittest.SkipTest(f"no KiCad here: {error}")

    def test_lengths_stands_before_area_and_opens_its_dialog_not_modal(self):
        out = kicad.run_python("\n".join([
            "import sys, json, os",
            "sys.path.insert(0, sys.argv[1])",
            "import wx",
            "app = wx.App(False)",
            "import pcbnew",
            "from pcbx_kicad import action, areas_window, launcher, lengths_window, values_window",
            "seen = []",
            "class Board(object):                                   # the open board: its file name is all the button may ask",
            "    def GetFileName(self):",
            "        return sys.argv[2]",
            "    def GetFootprints(self):",
            "        seen.append(['THE FOOTPRINTS WERE READ'])",
            "        return []",
            "class Choices(object):                                 # stands in for the first box: `Lengths` is taken",
            "    def __init__(self, parent, message, title, choices):",
            "        seen.append(['choices', list(choices)])",
            "        self.choices = list(choices)",
            "    def ShowModal(self):",
            "        return wx.ID_OK",
            "    def GetSelection(self):",
            "        return self.choices.index(action.LENGTHS_LABEL)",
            "    def Destroy(self):",
            "        pass",
            "class Dialog(object):                                  # stands in for lengths_window.LengthsDialog",
            "    def __init__(self, parent, board_path):",
            "        seen.append(['lengths', os.path.basename(board_path)])",
            "    def Show(self):",
            "        seen.append(['shown, not modal'])",
            "    def ShowModal(self):",
            "        seen.append(['MODAL'])",
            "pcbnew.GetBoard = lambda: Board()",
            "action.wx.SingleChoiceDialog = Choices",
            "lengths_window.LengthsDialog = Dialog",
            "areas_window.AreasDialog = lambda *a, **k: seen.append(['areas'])",
            "values_window.ValuesDialog = lambda *a, **k: seen.append(['values'])",
            "action._start = lambda *a, **k: seen.append(['start'])",
            "action._ask_time = lambda *a, **k: seen.append(['time'])",
            "action.wx.MessageBox = lambda *a, **k: seen.append(['A BOX', str(a[0])])   # C-753: no path of the button opens a real box in a test",
            "action.PcbxClassicAction().Run()",
            "print(json.dumps({'seen': seen, 'lengths': action.LENGTHS, 'label': action.LENGTHS_LABEL, 'area': action.AREA_LABEL,",
            "                  'dialogs': list(action.DIALOGS), 'dialog_labels': list(action.DIALOGS.values()),",
            "                  'labels': [launcher.ACTIONS[name] for name in launcher.ORDER]}))",
        ]), [str(PLUGIN), str(IN_GIT)], timeout=300)
        seen = json.loads(out.strip().splitlines()[-1])
        self.assertEqual((seen["lengths"], seen["dialogs"][-2:]), ("lengths", ["lengths", "area"]))        # before Area, the last
        self.assertEqual(seen["seen"][0], ["choices", seen["labels"] + seen["dialog_labels"]])              # v1's five, the dialogs
        self.assertEqual(seen["dialog_labels"][-2:], [seen["label"], seen["area"]])
        self.assertTrue(seen["label"].startswith("Lengths: the nets whose lengths must agree"), seen["label"])
        self.assertEqual(seen["seen"][1:], [["lengths", f"{REAL_STEM}.kicad_pcb"], ["shown, not modal"]],
                         "no values dialog, no time, no run, no area dialog, no footprint read - and KiCad stays usable")


# ================================================================================= the dialog and the engine
WITH_THE_ENGINE = [
    "import sys, json, os",
    "sys.path.insert(0, sys.argv[1])",
    "import wx",
    "app = wx.App(False)",
    "from pcbx_kicad import lengths, lengths_window",
    "board_path = sys.argv[2]",
    "dialog = lengths_window.LengthsDialog(None, board_path)                # built, never shown; it asks the engine itself,",
    "first = dialog.head.GetLabel()                                         # and its run folders are the button's own",
    "settled = dialog.settle(900)",
    "seen = {'first': first, 'settled': settled, 'head': dialog.head.GetLabel(), 'rows': dialog.group_list.GetItems(),",
    "        'detail': dialog.detail.GetValue(), 'groups': len(lengths.groups_of(dialog.found)),",
    "        'lengths': lengths.routed_lengths(dialog.found) or lengths.lengths_of(dialog.counted),      # C-743: the account's",
    "        'asked_length': dialog.counted is not None, 'account': lengths.account_of(dialog.found)}",
    "seen['writing'] = dialog.write_rules()",
    "dialog.settle(1800)",
    "seen['rules'] = {'text': dialog.result.GetValue(), 'folder': dialog.run_folder, 'ok': bool(dialog.written.ok),",
    "                 'exit': dialog.written.exit_code, 'file': (dialog.written.result or {}).get('file'), 'open': dialog.open_button.IsEnabled()}",
    "seen['tuning'] = dialog.tune()",
    "dialog.settle(3600)",
    "seen['run'] = {'text': dialog.result.GetValue(), 'folder': dialog.run_folder, 'ok': bool(dialog.tuned.ok),",
    "               'exit': dialog.tuned.exit_code, 'board': lengths.result_board(dialog.tuned), 'inside': lengths.inside(dialog.tuned),",
    "               'lengthened': (dialog.tuned.result or {}).get('nets_lengthened'), 'account': dialog.show_account()}",
    "dialog.give_up()",
    "dialog.Destroy()",
    "print(json.dumps(seen))",
]


def files_of(folder: Path) -> dict:
    """{path below `folder`: sha256} of every file that is not in a run folder of pcbx."""
    found = {}
    for path in sorted(folder.rglob("*")):
        relative = path.relative_to(folder)
        if path.is_file() and relative.parts[0] != kicad.RUN_FOLDER_NAME:
            found[relative.as_posix()] = hashlib.sha256(path.read_bytes()).hexdigest()
    return found


@unittest.skipIf(QUICK, "PCBX_QUICK=1: the engine reads, writes the rules and tunes; KiCad judges (minutes)")
class TheDialogWithTheEngine(unittest.TestCase):
    """The dialog and the REAL engine on a copy of the designer's routed StickHub, the run folders where the button
    puts them: under the project's own pcbx_out (C-740)."""

    @classmethod
    def setUpClass(cls):
        try:
            kicad.find()
        except kicad.KiCadError as error:
            raise unittest.SkipTest(f"no KiCad here: {error}")
        from pcbx.project import Project
        cls.tmp = TMP / f"test_plugin_lengths_engine_{uuid.uuid4().hex[:8]}"
        cls.home = cls.tmp / "project"
        Project.open(str(REAL / f"{REAL_STEM}.kicad_pro")).copy_to(cls.home)        # what a run copies of a project
        cls.board = cls.home / f"{REAL_STEM}.kicad_pcb"
        cls.before = files_of(cls.home)
        out = kicad.run_python("\n".join(WITH_THE_ENGINE), [str(PLUGIN), str(cls.board)], timeout=7200)
        cls.seen = json.loads(out.strip().splitlines()[-1])
        cls.lengths = load_plugin("lengths")[0]

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_the_groups_are_the_boards_own_with_the_lengths_the_engine_counted(self):
        seen = self.seen
        self.assertEqual(seen["first"], "pcbx is reading the saved board ...")
        self.assertTrue(seen["settled"])
        self.assertEqual(seen["groups"], 8, "the StickHub has eight USB pairs")
        self.assertTrue(seen["head"].replace("\n", " ").startswith("8 length groups on the saved board, 8 with a rule for KiCad."), seen["head"])
        self.assertEqual(len(seen["rows"]), 8)
        self.assertTrue(all("USB 2.0 data pair" in row and "its two lines within" in row for row in seen["rows"]), seen["rows"])
        self.assertEqual(len(seen["lengths"]), 16, "sixteen nets, each with a length")
        self.assertTrue(all(length > 0 for length in seen["lengths"].values()))
        first = seen["detail"].splitlines()
        self.assertTrue(first[1].startswith("held to: its two lines within "), first[1])
        self.assertTrue(any(line.startswith("WHY THIS TOLERANCE: USB 2.0 data pair: ") for line in first), seen["detail"])
        self.assertFalse(any("(no length counted)" in line for line in first), seen["detail"])
        # C-743: the ONE document says it all - no `tune length` was asked, and the designer's eight pairs stand inside
        self.assertFalse(seen["asked_length"])
        account = seen["account"]
        self.assertEqual((account["groups_inside"], account["groups_outside"], account["groups_with_an_open_net"], account["not_held"]),
                         (8, 0, 0, []))
        self.assertIn(" As routed: 8 inside, 0 OUTSIDE.", seen["head"].replace("\n", " "))
        self.assertTrue(all(row.endswith("   -   inside") for row in seen["rows"]), seen["rows"])
        self.assertEqual(first[2], "AS ROUTED: every net stands inside.")

    def test_the_rules_stand_in_a_copy_under_the_projects_own_pcbx_out(self):
        rules = self.seen["rules"]
        self.assertTrue(self.seen["writing"])
        self.assertEqual((rules["ok"], rules["exit"], rules["open"]), (True, 0, True), rules["text"])
        folder = Path(rules["folder"])
        self.assertEqual(folder.parent, self.home / kicad.RUN_FOLDER_NAME)
        self.assertTrue(folder.name.startswith("tune_rules_"), folder.name)
        self.assertEqual(Path(rules["file"]), folder / "work" / f"{REAL_STEM}.kicad_dru")
        self.assertTrue(rules["text"].startswith("8 rules for 8 groups written into a COPY of the project: "), rules["text"])
        self.assertIn("pcbx skew", Path(rules["file"]).read_text(encoding="utf-8"))

    def test_the_tuning_says_every_group_inside_and_bends_nothing_on_a_board_that_is_matched(self):
        run = self.seen["run"]
        self.assertTrue(self.seen["tuning"])
        self.assertEqual((run["ok"], run["exit"], run["inside"], run["lengthened"]), (True, 0, True, 0), run["text"])
        lines = run["text"].splitlines()
        self.assertEqual(lines[0], "EVERY GROUP STANDS INSIDE ITS TOLERANCE (8 groups, 0 nets lengthened).")
        self.assertIn("  nothing: no net was lengthened", lines)
        self.assertIn("KiCad names no error the untuned board does not have.", lines)
        self.assertEqual(lines[-2:], ["result board (a COPY): " + run["board"], AS_IT_WAS])
        folder = Path(run["folder"])
        self.assertEqual(folder.parent, self.home / kicad.RUN_FOLDER_NAME)
        self.assertTrue(folder.name.startswith("tune_run_"), folder.name)
        self.assertEqual(Path(run["board"]), folder / "candidate" / f"{REAL_STEM}.kicad_pcb")
        self.assertTrue(Path(run["board"]).is_file())
        self.assertEqual(len(run["account"]), 8 + 16, "the account: a line a group, a line a net")

    def test_the_project_is_as_it_was_and_nothing_new_stands_in_it_but_pcbx_out(self):
        self.assertEqual(files_of(self.home), self.before)
        self.assertEqual(sorted(path.name for path in self.home.iterdir() if path.name not in
                                {Path(name).parts[0] for name in self.before}), [kicad.RUN_FOLDER_NAME])


if __name__ == "__main__":
    unittest.main()
