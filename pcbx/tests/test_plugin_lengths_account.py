"""
C-743 - the plugin's `Lengths` groups page reads the ACCOUNT of `pcbx tune groups` (C-742): where every net of the
board's length groups stands on the board AS ROUTED - its length, inside or too short / too long and by how many mm -
from that ONE document, without a tuning run (pcbx/plugin/pcbx_kicad/lengths.py; no KiCad and no wx here - the
window's cases are in test_plugin_lengths.py, class TheDialogInKiCad).

THE DOCUMENTS: fixtures/c/tune_groups_account.json - three documents of a board that does not exist, shaped as the
engine prints them; their account was made by pcbx/tune/standing.py's own `rows` and `_members` (the file says how) -
a pair inside, a pair with a line too short, a bus against its clock with a net too short and one too long, a length
window, a pair with a net that is not routed through, a pair that is held to nothing. And THE ENGINE'S OWN PRINT of a
real board: `launch_groups` of fixtures/c/tune_documents.json, made again by make_tune_documents.py with C-742 in the
copy (the designers' routed system76_launch).

  * the ONE line above the list counts where the groups stand - the account's own counts, word for word;
  * a row of the list ends with where its group stands: inside, OUTSIDE (how many nets too short, too long), NOT
    ROUTED THROUGH (which net); a group that is held to nothing ends NO RULE as it did;
  * the chosen group in full: AS ROUTED in one sentence, then each net with its length, where it stands, by how many
    mm, and its length against the net the group is measured by - a pair, a bus against its clock, a window, a group
    with an open net; a leg of a lane says the sum over its lane; the group that is held to nothing gets its lengths
    from `tune length` (the only nets that are still asked);
  * NOTHING IS RECKONED IN THE DIALOG: every figure of every line is a figure of the document;
  * a document WITHOUT an account (an engine before C-742) is shown as it was: no word on where a net stands, the
    base marked, the lengths of `tune length`;
  * on the engine's own document of system76_launch: the counts of the line are the account's, every group that is
    outside says so in its row, every net of every group stands in its group's lines with its own length.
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
FIXTURES = Path(__file__).resolve().parent / "fixtures" / "c"
HAND = json.loads((FIXTURES / "tune_groups_account.json").read_text(encoding="utf-8"))["documents"]
REAL = json.loads((FIXTURES / "tune_documents.json").read_text(encoding="utf-8"))["documents"]
MAKE_AGAIN = ("fixtures/c/tune_documents.json was made by an engine without C-742: `launch_groups` has no `account` - make it "
              "again (pcbx/tests/fixtures/c/make_tune_documents.py) in a copy that has pcbx/tune/standing.py")
# two rows of the account of system76_launch as pcbx.tune.standing made them (B-418's run of 2026-12-09, the lengths
# before the tuning): legs of lanes - the SuperSpeed leg whose lane is outside, the USB 2.0 leg whose lane is inside
LEG_OUTSIDE = {"in_order": False, "cap_mm": 0.07, "whole_mm": 0.15,
               "rows": [{"legs": ["pair /USB/CL_TX1+ /USB/CL_TX1-", "pair /USB/CL_TX1D+ /USB/CL_TX1D-"], "taken": 2.8689, "inside": False}]}
LEG_INSIDE = {"in_order": True, "cap_mm": 1.9173, "whole_mm": 3.0,
              "rows": [{"legs": ["pair /D+ /D-", "pair /DR+ /DR-"], "taken": 0.292015, "inside": True}]}


def load_plugin(*names):
    """Modules of the plugin package by their files, under a package of the test's own (the real package registers
    its action when it is imported and needs KiCad's pcbnew and wx)."""
    package_name = f"pcbx_kicad_under_test_{uuid.uuid4().hex[:6]}"
    package = types.ModuleType(package_name)
    package.__path__ = [str(PACKAGE)]
    sys.modules[package_name] = package
    return [importlib.import_module(f"{package_name}.{name}") for name in names]


def figures_of(node) -> set:
    """Every number of a document's part, as the dialog writes a length (4 decimals) and a part of a budget (3)."""
    found = set()
    if isinstance(node, dict):
        for value in node.values():
            found |= figures_of(value)
    elif isinstance(node, (list, tuple)):
        for value in node:
            found |= figures_of(value)
    elif isinstance(node, (int, float)) and not isinstance(node, bool):
        for digits in (2, 3, 4):
            text = ("%." + str(digits) + "f") % abs(float(node))
            found.add(text.rstrip("0").rstrip(".") or "0")
    return found


class TheAccountInTheModel(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.values, cls.lengths = load_plugin("board_values", "lengths")

    def answer(self, document):
        return self.values.Answer(document, exit_code=document["exit_code"])

    def rows(self, name="hand_groups"):
        return {row["id"]: row for row in self.lengths.group_rows(self.answer(HAND[name]))}

    def test_the_line_above_the_list_counts_where_the_groups_stand(self):
        self.assertEqual(self.lengths.head_line(self.answer(HAND["hand_groups"])),
                         "6 length groups on the saved board, 5 with a rule for KiCad. As routed: 1 inside, 3 OUTSIDE, 1 with a net "
                         "that is not routed through, 1 held to nothing (no rule).")
        self.assertEqual(self.lengths.head_line(self.answer(HAND["hand_groups_held"])),
                         "5 length groups on the saved board, 5 with a rule for KiCad. As routed: 1 inside, 3 OUTSIDE, 1 with a net "
                         "that is not routed through.")
        account = HAND["hand_groups"]["result"]["account"]
        self.assertEqual((account["groups_inside"], account["groups_outside"], account["groups_with_an_open_net"], len(account["not_held"])),
                         (1, 3, 1, 1), "the counts of the line are the account's own")
        self.assertEqual(self.lengths.routed_said(None), "")
        self.assertEqual(self.lengths.routed_said(self.values.Answer(said="pcbx gave no answer")), "")

    def test_a_row_ends_with_where_its_group_stands(self):
        rows = self.rows()
        self.assertEqual({name: row["said"].split("   -   ")[-1] for name, row in rows.items()}, {
            "pair /A+ /A-": "inside",
            "pair /B+ /B-": "OUTSIDE (1 too short)",
            "group bus U1": "OUTSIDE (1 too short, 1 too long)",
            "length /W1 /W2 /W3": "OUTSIDE (1 too short, 1 too long)",
            "pair /O+ /O-": "NOT ROUTED THROUGH: /O+",
            "pair /N+ /N-": "NO RULE"})
        self.assertEqual(rows["group bus U1"]["said"],
                         "group bus U1   -   a test group   -   each net within 2.5 mm of /CLK, either way   -   OUTSIDE (1 too short, 1 too long)")
        by_id = {row["id"]: row for row in HAND["hand_groups"]["result"]["account"]["rows"]}
        for name, row in rows.items():
            self.assertEqual(row["standing"], by_id.get(name), name)             # the account's own row, None for the one held to nothing
        self.assertEqual(self.lengths.standing_said(None), "")

    def test_the_chosen_group_says_each_net_where_it_stands_and_by_how_many_mm(self):
        rows = self.rows()
        lines = self.lengths.detail_lines(rows["pair /A+ /A-"])
        self.assertEqual(lines[1:5], ["held to: its two lines within 0.15 mm of each other",
                                      "AS ROUTED: every net stands inside.",
                                      "  /A+   24.1114 mm   the net the others are measured against",
                                      "  /A-   24.05 mm   inside   (-0.0614 mm against /A+)"])
        lines = self.lengths.detail_lines(rows["pair /B+ /B-"])
        self.assertEqual(lines[2:5], ["AS ROUTED: OUTSIDE - /B+ too short by 0.2803 mm.",
                                      "  /B+   13.4391 mm   TOO SHORT by 0.2803 mm   (-0.4303 mm against /B-)",
                                      "  /B-   13.8694 mm   the net the others are measured against"])
        lines = self.lengths.detail_lines(rows["group bus U1"])                  # a bus against its clock, either way
        self.assertEqual(lines[1:7], ["held to: each net within 2.5 mm of /CLK, either way",
                                      "AS ROUTED: OUTSIDE - /D1 too short by 0.5 mm; /D0 too long by 0.1 mm.",
                                      "  /CLK   8 mm   the net the others are measured against",
                                      "  /D0   10.6 mm   TOO LONG by 0.1 mm   (+2.6 mm against /CLK)",
                                      "  /D1   5 mm   TOO SHORT by 0.5 mm   (-3 mm against /CLK)",
                                      "  /D2   9 mm   inside   (+1 mm against /CLK)"])
        lines = self.lengths.detail_lines(rows["length /W1 /W2 /W3"])            # a window has no net the others are measured by
        self.assertEqual(lines[1:6], ["held to: each net between 20 and 30 mm",
                                      "AS ROUTED: OUTSIDE - /W1 too short by 0.5 mm; /W2 too long by 1.25 mm.",
                                      "  /W1   19.5 mm   TOO SHORT by 0.5 mm",
                                      "  /W2   31.25 mm   TOO LONG by 1.25 mm",
                                      "  /W3   25 mm   inside"])
        lines = self.lengths.detail_lines(rows["pair /O+ /O-"])                  # a net that is not routed through: no verdict
        self.assertEqual(lines[2:5], ["AS ROUTED: not routed through: /O+ - the group has no length to match.",
                                      "  /O+   3.2 mm   NOT ROUTED THROUGH - no length to match",
                                      "  /O-   12 mm   not measured - a net of its group is not routed through"])
        self.assertFalse(any("too short" in line.lower() for line in lines), "what its row reckons by the lengths is not a verdict")
        for name, row in rows.items():                                          # the rest of the row stands as it did
            lines = self.lengths.detail_lines(row)
            self.assertIn(self.lengths.rule_said(row["group"]), lines, name)
            self.assertIn("WHY THIS TOLERANCE: a test's tolerance", lines, name)

    def test_the_group_that_is_held_to_nothing_gets_its_lengths_from_tune_length_and_only_it_is_asked(self):
        found, held = self.answer(HAND["hand_groups"]), self.answer(HAND["hand_groups_held"])
        self.assertEqual(self.lengths.uncounted_nets(found), ["/N+", "/N-"])
        self.assertEqual(self.lengths.nets_words(found, self.lengths.uncounted_nets(found)), ["--nets", "/N+,/N-"])
        self.assertEqual(self.lengths.uncounted_nets(held), [], "the account counts every net: nothing is asked")
        self.assertEqual(len(self.lengths.routed_lengths(found)), 13)
        self.assertEqual(self.lengths.routed_lengths(found)["/B+"], 13.439114)
        row = self.rows()["pair /N+ /N-"]
        self.assertIsNone(row["standing"])
        self.assertEqual(self.lengths.detail_lines(row)[2:4], ["  /N+   (no length counted)", "  /N-   (no length counted)"])
        counted = self.answer(HAND["hand_length"])
        lines = self.lengths.detail_lines(row, counted)
        self.assertEqual(lines[2:5], ["  /N+   5 mm", "  /N-   6 mm",
                                      "NO rule: the tolerance (250 mm) is longer than the board: no rule could ever fail"])
        self.assertFalse(any(line.startswith("AS ROUTED") for line in lines))
        # ... and the lengths of `tune length` change nothing of a group the account counts
        self.assertEqual(self.lengths.detail_lines(self.rows()["pair /B+ /B-"], counted), self.lengths.detail_lines(self.rows()["pair /B+ /B-"]))

    def test_a_leg_of_a_lane_says_the_sum_over_its_lane(self):
        self.assertEqual(self.lengths.lane_lines({"lane_sum": LEG_OUTSIDE}), [
            "a leg of a lane, held by THE SUM over its lane - NOT in order: it is held to 0.07 mm now; where the other legs of its "
            "lane take nothing it may differ by 0.15 mm",
            "  pair /USB/CL_TX1+ /USB/CL_TX1- + pair /USB/CL_TX1D+ /USB/CL_TX1D-: together 2.869 of the lane's budget (1 is all of "
            "it) - OUTSIDE"])
        self.assertEqual(self.lengths.lane_lines({"lane_sum": LEG_INSIDE}), [
            "a leg of a lane, held by THE SUM over its lane - in order: it is held to 1.9173 mm now; where the other legs of its "
            "lane take nothing it may differ by 3 mm",
            "  pair /D+ /D- + pair /DR+ /DR-: together 0.292 of the lane's budget (1 is all of it) - inside"])
        self.assertEqual(self.lengths.lane_lines({}), [])
        self.assertEqual(self.lengths.lane_lines(None), [])
        row = dict(self.rows()["pair /A+ /A-"])
        row["standing"] = dict(row["standing"], lane_sum=LEG_INSIDE)
        lines = self.lengths.detail_lines(row)
        self.assertEqual(lines[5:7], self.lengths.lane_lines({"lane_sum": LEG_INSIDE}), "behind the nets, before the rule")

    def test_nothing_is_reckoned_in_the_dialog(self):
        """Every figure of every line the account adds is a figure of the document - a length, a `by_mm`, a `skew_mm`,
        a cap, a part of a budget - as the dialog writes numbers; the dialog subtracts nothing."""
        for name in ("hand_groups", "hand_groups_held"):
            document = HAND[name]
            known = figures_of(document["result"])
            found = self.answer(document)
            for row in self.lengths.group_rows(found):
                for line in self.lengths.detail_lines(row)[2:]:
                    if line.startswith(("KiCad gets", "NO rule", "found by", "WHY THIS", "  source", "Note")) or not line.strip():
                        continue
                    for word in line.replace("(", " ").replace(")", " ").replace(";", " ").split():
                        number = word.lstrip("+-").rstrip(".,")
                        if number.replace(".", "", 1).isdigit():
                            self.assertIn(number, known, f"{row['id']}: `{number}` of `{line}` is no figure of the document")

    def test_a_document_without_an_account_is_shown_as_it_was(self):
        document = json.loads(json.dumps(HAND["hand_groups"]))
        del document["result"]["account"]
        found = self.answer(document)
        self.assertEqual((self.lengths.account_of(found), self.lengths.standing_of(found), self.lengths.routed_lengths(found),
                          self.lengths.uncounted_nets(found)), ({}, {}, {}, []))
        self.assertEqual(self.lengths.head_line(found), "6 length groups on the saved board, 5 with a rule for KiCad.")
        rows = {row["id"]: row for row in self.lengths.group_rows(found)}
        self.assertTrue(all(row["standing"] is None for row in rows.values()))
        self.assertEqual(rows["group bus U1"]["said"], "group bus U1   -   a test group   -   each net within 2.5 mm of /CLK, either way")
        counted = self.answer({"ok": True, "command": "tune length", "version": "0.1.0", "exit_code": 0, "warnings": [], "errors": [],
                               "result": {"board": "hand", "total_mm": {"/CLK": 8.0, "/D0": 10.6, "/D1": 5.0, "/D2": 9.0}}})
        self.assertEqual(self.lengths.detail_lines(rows["group bus U1"], counted)[1:6], [
            "held to: each net within 2.5 mm of /CLK, either way", "  /CLK   8 mm   (the base)", "  /D0   10.6 mm", "  /D1   5 mm",
            "  /D2   9 mm"])
        self.assertEqual(len(self.lengths.nets_words(found)[1].split(",")), 15, "every net of every group is asked of `tune length`")

    def test_the_engines_own_document_of_a_real_board(self):
        document = REAL["launch_groups"]
        account = document["result"].get("account")
        self.assertIsInstance(account, dict, MAKE_AGAIN)
        found = self.answer(document)
        head = self.lengths.head_line(found)
        self.assertIn(f" As routed: {account['groups_inside']} inside, {account['groups_outside']} OUTSIDE", head)
        by_id = {row["id"]: row for row in account["rows"]}
        rows = self.lengths.group_rows(found)
        self.assertEqual(sum(1 for row in rows if row["standing"]), len(account["rows"]))
        self.assertEqual(self.lengths.uncounted_nets(found),
                         sorted({net for group in document["result"]["groups"] if group["id"] not in by_id for net in group["nets"]}))
        for row in rows:
            standing = by_id.get(row["id"])
            if standing is None:
                continue
            with self.subTest(group=row["id"]):
                self.assertIs(row["standing"], standing)
                last = row["said"].split("   -   ")[-1]
                self.assertEqual(last.startswith("OUTSIDE"), standing["ok"] is False, row["said"])
                self.assertEqual(last == "inside", standing["ok"] is True, row["said"])
                lines = self.lengths.detail_lines(row)
                self.assertEqual(lines[2], "AS ROUTED: " + self.lengths.standing_line(standing))
                for member in standing["nets"]:                             # each net with ITS OWN length and state
                    said = self.lengths.member_said(member, standing.get("target_net"))
                    self.assertIn(f"  {member['net']}   {self.lengths.number(member['length_mm'])} mm   {said}", lines)
                    if member["state"] in ("short", "long"):
                        self.assertIn(" by " + self.lengths.number(member["by_mm"]) + " mm", said)
                self.assertEqual("lane_sum" in standing, any(line.startswith("a leg of a lane, held by THE SUM") for line in lines))


if __name__ == "__main__":
    unittest.main()
