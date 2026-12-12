"""pcbx.ui.api_check: the Checks panel's data - the newest `pcbx check` of the board (check.json) with KiCad's errors,
unconnected items and parity, the engineering checks passed / failed / not applicable with their failing items in
words, and a note where the board was saved after the check (order no. 49, task A-810)."""
import shutil
import tempfile
import time
import unittest
from pathlib import Path

from pcbx.ui import api_check, runs
from pcbx.tests.test_ui_facts import FIXTURES, KICAD

CHECK = {"board_sha256": "", "complete": True, "checks_missing": ["E21"], "totals": {"items": 3, "passed": 1},
         "kicad": {"errors": 2, "errors_by_type": {"clearance": 1, "solder_mask_bridge": 1}, "unconnected": 3,
                   "unconnected_by_net": {"GND": 2, "VCC": 1}, "parity": 0, "warnings": 4, "version": "9.0.6"},
         "checks": [
             {"id": "E1", "name": "ground under fast nets", "critical": True, "applicable": False, "items": [],
              "note": "not applicable: the board has no ground zone"},
             {"id": "E10", "name": "track width for the current", "critical": True, "applicable": True, "items": [
                 {"item": "+5V", "value": 0.2, "limit": 0.5, "unit": "mm", "pass": False, "note": "2 A on 0.2 mm"},
                 {"item": "GND", "value": 1.0, "limit": 0.5, "unit": "mm", "pass": True}]},
             {"id": "E15", "name": "manufacturing", "critical": False, "applicable": True, "items": [
                 {"item": "smallest via", "value": None, "limit": 0.4, "unit": "mm", "pass": False, "note": "no via"}]}],
         "hard_rules": [{"id": "HR-MFG-01", "status": "fail", "detail": "a track below the factory's limit"}],
         "gate": None}


class Summary(unittest.TestCase):
    def test_each_check_passed_failed_or_not_applicable_with_its_items_in_words(self):
        found = api_check.summary_of(CHECK)
        states = {entry["id"]: (entry["state"], entry["level"], entry["failed"]) for entry in found["checks"]}
        self.assertEqual(states, {"E1": ("not_applicable", "info", 0), "E10": ("failed", "stop", 1),
                                  "E15": ("failed", "warn", 1)})
        e10 = next(entry for entry in found["checks"] if entry["id"] == "E10")
        self.assertEqual(e10["failing"][0]["text"], "+5V: 0.2 mm, the limit 0.5 mm - 2 A on 0.2 mm")
        e15 = next(entry for entry in found["checks"] if entry["id"] == "E15")
        self.assertEqual(e15["failing"][0]["text"], "smallest via - no via")
        self.assertEqual(found["kicad"]["errors_by_type"][0], {"type": "clearance", "count": 1, "text": "copper too close"})
        self.assertEqual(found["kicad"]["unconnected_by_net"][0], {"net": "GND", "count": 2})
        self.assertEqual(found["hard_rules"][0]["status"], "fail")
        self.assertEqual(found["missing"], ["E21"])

    def test_plain_words_a_reason_on_every_check_that_does_not_apply_and_one_verdict(self):
        # round UI-2 (A-825, P08): "19 of 20 not applicable, most with an empty 'What it found'"
        check = dict(CHECK, checks=CHECK["checks"] + [
            {"id": "E5", "name": "crystal", "critical": True, "applicable": False, "items": []},
            {"id": "E16", "name": "route quality", "critical": False, "applicable": False, "items": []}])
        found = api_check.summary_of(check, routed=False)
        said = {entry["id"]: entry["found"] for entry in found["checks"]}
        self.assertEqual(said["E1"], "Does not apply: the board has no ground zone.")
        self.assertEqual(said["E5"], "Does not apply: pcbx found no crystal.")
        self.assertEqual(said["E16"], "Does not apply: nothing is routed yet.")
        self.assertEqual(said["E10"], "1 of 2 failed.")
        self.assertTrue(all(entry["found"] for entry in found["checks"]))
        verdict = api_check.verdict_of(found)
        self.assertEqual(verdict["level"], "stop")
        self.assertIn("KiCad's check found 2 errors", verdict["title"])
        self.assertIn("1 hard rule broken", verdict["title"])
        clean = api_check.verdict_of({"kicad": {"errors": 0, "unconnected": 0, "parity": 0}, "checks": [], "hard_rules": []})
        self.assertEqual(clean["level"], "ok")

    def test_a_board_without_a_check(self):
        folder = Path(tempfile.mkdtemp(prefix="pcbx_ui_check_"))
        try:
            board = folder / "b.kicad_pcb"
            board.write_text("(kicad_pcb)", encoding="utf-8")
            self.assertEqual(api_check.get(board, {}), {"run": None, "running": None, "stale": "", "runs": []})
            with self.assertRaises(api_check.CheckError):
                api_check.get(board, {"name": ["check_1"]})
        finally:
            shutil.rmtree(folder, ignore_errors=True)


@unittest.skipUnless(KICAD, "a check needs KiCad")
class RealCheck(unittest.TestCase):
    def test_the_newest_check_of_the_board_and_a_board_saved_after_it(self):
        folder = Path(tempfile.mkdtemp(prefix="pcbx_ui_check_run_"))
        try:
            shutil.copytree(FIXTURES / "src", folder / "src")
            board = folder / "src" / "test1.kicad_pcb"
            name = runs.start(board, "check")
            ends = time.time() + 300
            found = {}
            while time.time() < ends:
                found = api_check.get(board, {})
                if found["run"] and found["running"] is None:
                    break
                time.sleep(1)
            self.assertEqual(found["run"]["name"], name)
            self.assertEqual(found["kicad"]["unconnected"], 11)
            self.assertEqual(found["kicad"]["errors"], 0)
            e15 = next(entry for entry in found["checks"] if entry["id"] == "E15")
            self.assertEqual(e15["state"], "passed")
            self.assertEqual(found["stale"], "")
            with open(board, "a", encoding="utf-8") as handle:
                handle.write("\n")
            self.assertIn("saved again", api_check.get(board, {})["stale"])
        finally:
            shutil.rmtree(folder, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
