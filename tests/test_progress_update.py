"""Tests of tools/progress_update.py - the only writer of PROGRESS.json.

An event of a failure or a block is an OPEN problem only while its item (or its task) is in that state. The owner,
2026-12-03 07:06: the dashboard's line "Failures / blocked items recorded" still showed a block that had been lifted
at 06:56. The writer now turns such an event into kind `resolved` (it keeps `was`, `resolved`, `resolved_as`); the
dashboard lists the kinds failed and blocked, so it shows the open ones only. Nothing is deleted.

    python tests/test_progress_update.py

PCBX_PROGRESS_UPDATE_FILE: a copy of the writer that is tested before it is put in place (the swap is one rename).
Every test writes a small PROGRESS file of its own into a temporary folder; the real PROGRESS.json is never opened.
"""
from __future__ import annotations

import importlib.util
import json
import os
import re
import shutil
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DASHBOARD = ROOT / "tools" / "progress_dashboard.py"


def load_writer():
    path = os.environ.get("PCBX_PROGRESS_UPDATE_FILE") or ROOT / "tools" / "progress_update.py"
    spec = importlib.util.spec_from_file_location("progress_update_under_test", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def dashboard_red_kinds():
    """The kinds the dashboard lists under 'Failures / blocked items recorded' - read from its source, no window."""
    source = DASHBOARD.read_text(encoding="utf-8")
    listed = re.search(r'^RED_STATUSES = \(([^)]*)\)', source, flags=re.M)
    kinds = tuple(re.findall(r'"([a-z]+)"', listed.group(1)))
    filtered = 'problems = [event for event in data.get("events", []) if event.get("kind") in RED_STATUSES]' in source
    return kinds, filtered


class ProgressFile(unittest.TestCase):
    def setUp(self):
        self.writer = load_writer()
        self.folder = Path(tempfile.mkdtemp(prefix="progress_update_"))
        self.path = self.folder / "PROGRESS.json"
        items = [{"text": f"item text {number}", "state": "todo", "note": ""} for number in range(1, 13)]
        data = {
            "title": "test",
            "phases": [
                {"id": "phase6", "name": "Phase 6", "weight": 5, "status": "running", "items": items},
                {"id": "phase7", "name": "Phase 7", "weight": 15, "status": "running",
                 "items": [{"text": "other 1", "state": "todo"}, {"text": "other 2", "state": "todo"},
                           {"text": "other 3", "state": "todo"}]},
            ],
            "events": [{"time": "2026-12-01T05:00:00+05:30", "task": "phase6", "kind": "info", "text": "an older line"}],
        }
        self.path.write_text(json.dumps(data, indent=1), encoding="utf-8")

    def tearDown(self):
        shutil.rmtree(self.folder, ignore_errors=True)

    def events(self):
        return json.loads(self.path.read_text(encoding="utf-8"))["events"]

    def open_problems(self):
        """What the dashboard's line shows: the events whose kind it lists."""
        kinds, _filtered = dashboard_red_kinds()
        return [event for event in self.events() if event.get("kind") in kinds]


class ABlockIsRecordedAsBefore(ProgressFile):
    def test_a_blocked_item_gets_its_event(self):
        self.writer.set_item("phase6", 3, "blocked", "waits for the owner", path=self.path)
        event = self.events()[-1]
        self.assertEqual(event["kind"], "blocked")
        self.assertTrue(event["text"].startswith("item 3: item text 3 - waits for the owner"), event["text"])
        self.assertEqual(len(self.open_problems()), 1)

    def test_the_dashboard_lists_failed_and_blocked_and_nothing_else(self):
        kinds, filtered = dashboard_red_kinds()
        self.assertEqual(sorted(kinds), ["blocked", "failed"])
        self.assertTrue(filtered, "the dashboard no longer filters its line by RED_STATUSES - read this test again")

    def test_info_events_are_never_touched(self):
        self.writer.set_item("phase6", 3, "blocked", "why", path=self.path)
        self.writer.set_item("phase6", 3, "doing", path=self.path)
        first = self.events()[0]
        self.assertEqual((first["kind"], first["text"]), ("info", "an older line"))
        self.assertNotIn("resolved", first)


class ABlockThatIsLiftedIsNoOpenProblem(ProgressFile):
    def test_blocked_then_doing_resolves_the_event_with_its_time(self):
        self.writer.set_item("phase6", 3, "blocked", "waits for the owner", path=self.path)
        before = len(self.events())
        self.writer.set_item("phase6", 3, "doing", "the block is lifted", path=self.path)
        events = self.events()
        self.assertEqual(len(events), before, "nothing is deleted and nothing is added")
        event = events[-1]
        self.assertEqual(event["kind"], "resolved")
        self.assertEqual(event["was"], "blocked")
        self.assertEqual(event["resolved_as"], "doing")
        self.assertGreaterEqual(datetime.fromisoformat(event["resolved"]), datetime.fromisoformat(event["time"]))
        self.assertTrue(event["text"].startswith("item 3: "), "the text of the event stays what it was")
        self.assertEqual(self.open_problems(), [])

    def test_failed_then_blocked_then_done_resolves_both(self):
        self.writer.set_item("phase6", 2, "failed", "first", path=self.path)
        self.writer.set_item("phase6", 2, "blocked", "second", path=self.path)
        self.assertEqual(len(self.open_problems()), 2, "an item that is still red keeps both lines")
        self.writer.set_item("phase6", 2, "done", path=self.path)
        resolved = [event for event in self.events() if event.get("kind") == "resolved"]
        self.assertEqual(sorted(event["was"] for event in resolved), ["blocked", "failed"])
        self.assertEqual({event["resolved_as"] for event in resolved}, {"done"})
        self.assertEqual(self.open_problems(), [])

    def test_the_block_of_item_12_is_not_item_1s(self):
        self.writer.set_item("phase6", 1, "blocked", "one", path=self.path)
        self.writer.set_item("phase6", 12, "blocked", "twelve", path=self.path)
        self.writer.set_item("phase6", 1, "doing", path=self.path)
        still_open = self.open_problems()
        self.assertEqual(len(still_open), 1)
        self.assertTrue(still_open[0]["text"].startswith("item 12: "), still_open[0]["text"])

    def test_the_same_number_in_another_task_stays_open(self):
        self.writer.set_item("phase6", 3, "blocked", "six", path=self.path)
        self.writer.set_item("phase7", 3, "blocked", "seven", path=self.path)
        self.writer.set_item("phase6", 3, "todo", path=self.path)
        still_open = self.open_problems()
        self.assertEqual([event["task"] for event in still_open], ["phase7"])


class ATaskThatLeavesItsFailure(ProgressFile):
    def test_the_tasks_own_event_is_resolved_and_its_items_event_is_not(self):
        self.writer.set_task("phase6", status="blocked", note="power outage", path=self.path)
        self.writer.set_item("phase6", 3, "blocked", "an item of it", path=self.path)
        self.assertEqual(len(self.open_problems()), 2)
        self.writer.set_task("phase6", status="running", path=self.path)
        by_text = {event["text"].split(" - ")[0]: event for event in self.events()}
        self.assertEqual(by_text["power outage"]["kind"], "resolved")
        self.assertEqual(by_text["power outage"]["was"], "blocked")
        self.assertEqual(by_text["power outage"]["resolved_as"], "running")
        self.assertEqual(by_text["item 3: item text 3"]["kind"], "blocked")
        self.assertEqual(len(self.open_problems()), 1)

    def test_a_failed_task_whose_last_item_is_done_is_no_open_problem(self):
        self.writer.set_task("phase7", status="failed", note="the phase failed", path=self.path)
        for number in (1, 2, 3):
            self.writer.set_item("phase7", number, "done", path=self.path)
        data = json.loads(self.path.read_text(encoding="utf-8"))
        self.assertEqual(data["phases"][1]["status"], "done")
        self.assertEqual(self.open_problems(), [])
        resolved = [event for event in data["events"] if event.get("kind") == "resolved"]
        self.assertEqual([(event["was"], event["resolved_as"]) for event in resolved], [("failed", "done")])


class ResolvedByHand(ProgressFile):
    def an_old_file(self):
        """As PROGRESS.json stood on 2026-12-03 07:06: the item is `doing` again, its block of 05:28 still listed."""
        data = json.loads(self.path.read_text(encoding="utf-8"))
        data["phases"][0]["items"][2]["state"] = "doing"
        data["events"].append({"time": "2026-12-03T05:28:36+05:30", "task": "phase6", "kind": "blocked",
                               "text": "item 3: item text 3 - for the owner's hand"})
        self.path.write_text(json.dumps(data, indent=1), encoding="utf-8")

    def test_an_event_recorded_before_the_rule_is_resolved_with_the_time_given(self):
        self.an_old_file()
        self.assertEqual(len(self.open_problems()), 1)
        self.writer.resolve("phase6", 3, when="2026-12-03T06:56:47+05:30", path=self.path)
        event = self.events()[-1]
        self.assertEqual((event["kind"], event["was"], event["resolved"], event["resolved_as"]),
                         ("resolved", "blocked", "2026-12-03T06:56:47+05:30", "doing"))
        self.assertEqual(self.open_problems(), [])

    def test_a_second_call_changes_nothing(self):
        self.an_old_file()
        self.writer.resolve("phase6", 3, when="2026-12-03T06:56:47+05:30", path=self.path)
        first = self.path.read_bytes()
        self.writer.resolve("phase6", 3, when="2026-12-03T09:00:00+05:30", path=self.path)
        self.assertEqual(self.path.read_bytes(), first)

    def test_what_is_still_blocked_is_refused(self):
        self.writer.set_item("phase6", 3, "blocked", "still true", path=self.path)
        with self.assertRaises(ValueError):
            self.writer.resolve("phase6", 3, path=self.path)
        self.assertEqual(len(self.open_problems()), 1)

    def test_the_command_line_knows_resolve(self):
        with self.assertRaises(SystemExit) as stopped:
            self.writer.main(["resolve", "--help"])
        self.assertEqual(stopped.exception.code, 0)


if __name__ == "__main__":
    unittest.main(verbosity=1)
