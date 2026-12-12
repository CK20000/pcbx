"""pcbx.ui.values: the Values tab - every value `pcbx params` gives for the board, each with its reason, the board's
own first (order no. 49, task A-804)."""
import json
import os
import shutil
import tempfile
import time
import unittest
from pathlib import Path

from pcbx.ui import values
from pcbx.tests.test_ui_facts import FIXTURES, KICAD

DOCUMENT = {"ok": True, "warnings": ["1 nets have no current"], "result": {"parameters": [
    {"key": "code.route.run.rounds", "scope": {}, "value": 3, "unit": "count", "origin": "assumed",
     "reason": "a named number of the code", "group": "Code: route.run", "what": "rounds"},
    {"key": "area.margin", "scope": {}, "value": 0.1, "unit": "mm", "origin": "calculated",
     "reason": "half of the largest clearance", "group": "Areas", "what": "the margin of an area"},
    {"key": "route.track_width", "scope": {"net": "GND", "layer": "F.Cu"}, "value": 0.25, "unit": "mm",
     "origin": "project", "reason": "the net class Default", "group": "Tracks and vias", "what": "track width"},
    {"key": "pref.placement.gap", "scope": {}, "value": [1, 2.5], "unit": "mm", "origin": "standard",
     "reason": "the knowledge base", "group": "Knowledge base: placement", "what": "gaps"},
]}}


class Rows(unittest.TestCase):
    def test_notes_first_then_the_boards_own_values_then_the_rest(self):
        rows = values.rows_of(DOCUMENT)
        self.assertEqual([row["key"] for row in rows],
                         ["", "route.track_width", "area.margin", "code.route.run.rounds", "pref.placement.gap"])
        self.assertEqual(rows[0]["group"], values.NOTES)
        self.assertEqual(rows[1]["name"], "route.track_width (net=GND, layer=F.Cu)")
        self.assertEqual((rows[1]["shown"], rows[1]["why"], rows[1]["board"]), ("0.25 mm", "the net class Default", True))
        self.assertFalse(rows[3]["board"])
        self.assertEqual(rows[4]["shown"], "1, 2.5")
        for row in rows:
            self.assertTrue({"name", "value", "unit", "why", "group"} <= set(row))

    def test_a_command_keeps_what_its_run_uses(self):
        rows = values.rows_of(DOCUMENT)
        keys = lambda command: [row["key"] for row in rows if values.used_by(row, command)]
        self.assertNotIn("area.margin", keys("route"))
        self.assertNotIn("pref.placement.gap", keys("route"))
        self.assertEqual(keys("check"), ["", "route.track_width"])
        self.assertEqual(keys("all"), keys("place"))
        self.assertEqual(len(keys("all")), len(rows))

    def test_plain_words_and_one_row_for_the_same_value_of_many_nets(self):
        # round UI-2 (A-825, P08: "66 route.stub_width rows differ only by layer")
        records = [{"key": "route.stub_width", "scope": {"net": net, "layer": layer}, "value": 0.1, "unit": "mm",
                    "origin": "calculated", "reason": "as wide as the trunk", "group": "Tracks and vias", "what": "stub width"}
                   for net in ("A", "B", "C") for layer in ("F.Cu", "B.Cu")]
        records += [{"key": "route.track_width", "scope": {"net": "GND", "layer": layer}, "value": 0.5, "unit": "mm",
                     "origin": "calculated", "reason": "IPC-2152: 1 A", "group": "Tracks and vias", "what": "track width"}
                    for layer in ("F.Cu", "B.Cu")]
        records += [{"key": "rules.current", "scope": {"net": net}, "value": 1.0, "unit": "A", "origin": "standard",
                     "reason": "part: U1 AMS1117-3.3: output rating 1 A (parts.yaml: x1117 family datasheet)",
                     "group": "Currents", "what": "current"} for net in ("+3V3", "+5V")]
        records += [{"key": "code.grid.grow_min_mm", "scope": {}, "value": 0.5, "unit": "mm", "origin": "assumed",
                     "reason": "B-213 (V2-REGION-MARGIN): a branch laid thin", "group": "Code: grid", "what": "grow min"}]
        document = {"ok": True, "warnings": ["no record: pcbx/ui/runs.py:179 STAGE_WEIGHT", "1 nets have no current"],
                    "result": {"parameters": records}}
        rows = values.plain_rows(values.rows_of(document))
        names = [row["name"] for row in rows]
        self.assertIn("Track width at a pad - 3 nets on B.Cu, F.Cu", names)
        self.assertIn("Track width - GND on B.Cu, F.Cu", names)
        stub = next(row for row in rows if row["key"] == "route.stub_width")
        self.assertEqual((stub["count"], stub["items"]), (6, ["A", "B", "C"]))
        currents = [row for row in rows if row["key"] == "rules.current"]
        self.assertEqual([row["name"] for row in currents], ["Current - +3V3", "Current - +5V"])   # each rail apart
        self.assertEqual(currents[0]["why"], "U1 AMS1117-3.3: output rating 1 A")                  # as Power says it
        self.assertTrue(any("parts.yaml" in line for line in currents[0]["details"]))
        self.assertEqual(currents[0]["origin"], "a datasheet or standard")
        grow = next(row for row in rows if row["key"] == "code.grid.grow_min_mm")
        self.assertEqual(grow["why"], "a branch laid thin")
        self.assertIn("B-213", " ".join(grow["details"]))
        notes = [row for row in rows if row["group"] == values.NOTES]
        self.assertEqual([row["why"] for row in notes], ["1 nets have no current"])          # code notes leave the Notes
        self.assertEqual(rows[-1]["group"], values.CODE_NOTES)
        self.assertFalse(any("route." in name or "(net=" in name for name in names))

    def test_a_note_in_plain_words(self):
        # ROUND UI-3 (the coordinator, 19:43): the engine's note about a net without a current, as a user says it
        engine = "1 nets have no current, so no width from IPC-2152 (say it in `currents:` of the user file): GND"
        document = {"ok": True, "warnings": [engine], "result": {"parameters": []}}
        note = values.plain_rows(values.rows_of(document))[0]
        self.assertEqual(note["why"], "1 net has no current: GND keeps the project's width (give its current in "
                                      "currents.yaml to size it)")
        self.assertEqual(note["details"], [engine])
        self.assertEqual(values.plain_note(engine.replace("1 nets", "2 nets").replace("GND", "GND, +5V")),
                         "2 nets have no current: GND, +5V keep the project's width (give their currents in currents.yaml "
                         "to size them)")
        self.assertEqual(values.plain_note("something else"), "something else")


@unittest.skipUnless(KICAD, "`pcbx params` reads the netlist through KiCad")
class Values(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = Path(tempfile.mkdtemp(prefix="pcbx_ui_values_"))
        shutil.copytree(FIXTURES / "full", cls.folder / "full")
        cls.board = cls.folder / "full" / "test1.kicad_pcb"

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.folder, ignore_errors=True)

    def test_every_value_of_the_board_with_its_reason_and_kept_until_saved_again(self):
        rows = values.values(self.board)
        json.dumps(rows)
        widths = [row for row in rows if row["key"] == "route.track_width"]
        self.assertTrue(widths)
        self.assertTrue(all(row["unit"] == "mm" and row["why"] and row["board"] for row in widths))
        first_general = next(index for index, row in enumerate(rows) if not row["board"])
        self.assertTrue(all(not row["board"] for row in rows[first_general:]))
        started = time.time()
        self.assertEqual(values.values(self.board), rows)                  # kept: no second `pcbx params`
        self.assertLess(time.time() - started, 0.5)
        self.assertLess(len(values.values(self.board, "check")), len(rows))
        later = time.time() + 5
        os.utime(self.board, (later, later))                               # saved again: read again
        self.assertIsNot(values.values(self.board), rows)

    def test_a_board_that_is_not_there_says_why(self):
        with self.assertRaises(values.ValuesError):
            values.values(self.folder / "nothing" / "test1.kicad_pcb")


if __name__ == "__main__":
    unittest.main()
