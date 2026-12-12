"""Tests of tools/dashboard (pcbx v2, task C-002): what the progress page shows comes from the swarm's files - and no
file of the swarm is ever written by it.

Every test works on a scratch root of its own (a small swarm folder made here): ES2/swarm is never read or touched,
v1's records are a scratch file, and nothing is started but a server on a free local port inside this process.
"""
from __future__ import annotations

import builtins
import hashlib
import json
import os
import re
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT / "tools") not in sys.path:
    sys.path.insert(0, str(ROOT / "tools"))

from dashboard import data, eta, server                  # noqa: E402

ZONE = timezone(timedelta(hours=5, minutes=30))
NOW = datetime(2026, 12, 7, 10, 0, 0, tzinfo=ZONE)


def at(minutes_ago: float) -> str:
    return (NOW - timedelta(minutes=minutes_ago)).replace(microsecond=0).isoformat()


def task(task_id, role, status, kind="build", size="S", item="F1-1", **more) -> dict:
    return dict({"id": task_id, "role": role, "owner": role if status != "todo" else "", "title": f"the work of {task_id}",
                 "phase": item.split("-")[0], "item": item, "kind": kind, "size": size, "stakes": "feature", "status": status}, **more)


class Scratch(unittest.TestCase):
    """A root with a swarm folder as tools/swarm.py writes one (swarm/FILES.md)."""

    def setUp(self):
        self.folder = tempfile.TemporaryDirectory(prefix="dashboard_v2_")
        self.root = Path(self.folder.name)
        self.swarm = self.root / "swarm"
        (self.swarm / "refresher").mkdir(parents=True)
        (self.root / "results").mkdir()
        (self.root / "jobs").mkdir()
        self.log = self.root / "jobs" / "log.txt"
        self.log.write_text("=== START CHECKER_baseline ===\nrow one\nPROGRESS 3/51 rows\nrow four\nPROGRESS 12/51 rows\n", encoding="utf-8")
        self.put("HEARTBEAT.json", {
            "COORDINATOR": {"role": "COORDINATOR", "task": "the cycle", "time": at(2), "state": "working", "waits_for": "", "since": at(300), "chats": 1},
            "BUILDER-A": {"role": "BUILDER-A", "task": "A-101: the area model", "task_id": "A-101", "time": at(16), "state": "working", "waits_for": "", "since": at(90)},
            "BUILDER-B": {"role": "BUILDER-B", "task": "B-201 said done", "time": at(4), "state": "waiting", "waits_for": "STAMP", "since": at(30)},
            "BUILDER-C": {"role": "BUILDER-C", "task": "SAVED - the dashboard", "time": at(200), "state": "stopped", "waits_for": "", "since": at(200)},
            "CHECKER": {"role": "CHECKER", "task": "K-002: the baseline", "time": at(14), "state": "working", "waits_for": "", "since": at(120),
                        "progress": {"done": 12, "total": 51, "unit": "rows"}, "eta": "13:30"}})
        self.tasks = [
            task("A-101", "BUILDER-A", "claimed", claimed_at=at(90)),
            task("A-102", "BUILDER-A", "todo", size="M", item="F1-2"),
            task("B-201", "BUILDER-B", "done", item="F2-1", claimed_at=at(400), finished_at=at(300),
                 waiting={"for": "CHECKER", "what": "verification", "since": at(30)}),
            task("B-202", "BUILDER-B", "failed", item="F2-1", claimed_at=at(500), finished_at=at(450),
                 waiting={"for": "BUILDER-B", "what": "repair", "since": at(45)},
                 verified={"result": "fail", "by": "CHECKER", "time": at(45), "note": "the region is in two pieces"},
                 verifications=[{"result": "fail", "by": "CHECKER", "time": at(45)}]),
            task("C-001", "BUILDER-C", "verified", kind="fix", item="F1-1", claimed_at=at(700), finished_at=at(600),
                 waiting={"for": "BUILDER-C", "what": "move", "since": at(5)},
                 verified={"result": "pass", "by": "CHECKER", "time": at(5), "note": "ok"},
                 verifications=[{"result": "pass", "by": "CHECKER", "time": at(5)}]),
            task("X-001", "COORDINATOR", "complete", kind="tool", item="F1-1", claimed_at=at(900), finished_at=at(840),
                 completed_at=at(800), verified={"result": "pass", "by": "BUILDER-C", "time": at(810), "note": "ok"},
                 verifications=[{"result": "pass", "by": "BUILDER-C", "time": at(810)}]),
        ]
        self.put("TASKS.json", {"schema": 2, "updated": at(5), "tasks": self.tasks})
        self.put("JOBS.json", {"schema": 2, "jobs": {"CHECKER_baseline_1": {
            "job": "CHECKER_baseline_1", "owner": "CHECKER", "name": "baseline", "task": "K-002", "log": str(self.log),
            "started": at(120), "expect_s": 3600, "expected_end": at(60), "timed": True}}, "ended": [
            {"job": "BUILDER-A_tests_1", "owner": "BUILDER-A", "ended": at(50), "exit": None, "why": "LOST: its runner is gone and wrote no END line"},
            {"job": "BUILDER-A_tests_0", "owner": "BUILDER-A", "ended": at(70), "exit": 0, "why": "ended by itself"}]})
        self.put("RUNNING.json", {"label": "baseline A", "by": "CHECKER", "started": at(120), "expected_end": at(-180), "snapshot": True})
        self.put("PROGRESS.json", {
            "title": "pcbx v2", "started": "2026-12-06T23:53:50+05:30", "planned_end": "2026-12-11T23:59:00+05:30",
            "overall_percent": 12.5, "overall_percent_tasks": 20.8, "items_done": 1, "items_total": 4, "updated": at(5),
            "days": [{"day": 0, "date": "2026-12-06", "plan": "set up"}, {"day": 1, "date": "2026-12-07", "plan": "areas"},
                     {"day": 2, "date": "2026-12-08", "plan": "proof"}],
            "phases": [
                {"id": "F1", "name": "F1 Area batch placement", "weight": 24, "owner": "BUILDER-A", "percent": 0.0, "percent_tasks": 16.6,
                 "status": "running", "items_done": 0, "items_total": 2,
                 "items": [{"id": "F1-1", "text": "area model", "state": "doing", "tasks_total": 3, "tasks_complete": 1, "task_ids": ["A-101", "C-001", "X-001"]},
                           {"id": "F1-2", "text": "placed inside", "state": "todo", "tasks_total": 1, "tasks_complete": 0, "task_ids": ["A-102"]}]},
                {"id": "F2", "name": "F2 Power regions", "weight": 13, "owner": "BUILDER-B", "percent": 0.0, "percent_tasks": 0.0,
                 "status": "failed", "items_done": 0, "items_total": 1,
                 "items": [{"id": "F2-1", "text": "regions", "state": "failed", "tasks_total": 2, "tasks_complete": 0, "task_ids": ["B-201", "B-202"]}]},
                {"id": "SETUP", "name": "Day 0", "weight": 5, "owner": "COORDINATOR", "percent": 100.0, "percent_tasks": 100.0,
                 "status": "done", "items_done": 1, "items_total": 1, "items": []}]})
        (self.swarm / "EVENTS.jsonl").write_text(
            json.dumps({"time": at(400), "event": "run_start", "role": "CHECKER", "text": "quick 1"}) + "\n"
            + json.dumps({"time": at(340), "event": "run_end", "role": "CHECKER", "text": "quick 1", "seconds": 3600}) + "\n"
            + json.dumps({"time": at(120), "event": "run_start", "role": "CHECKER", "text": "baseline A"}) + "\n"
            + json.dumps({"time": at(90), "event": "task_claimed", "role": "BUILDER-A", "task": "A-101"}) + "\n"
            + '{"time": "2026-12-07T09:00:00+05:30", "event": "heartb' + "\n"                      # a line cut in two by two writers
            + json.dumps({"time": at(30), "event": "task_done", "role": "BUILDER-B", "task": "B-201"}) + "\n"
            # C-735: the roles' signs of life, one every five minutes since the first event - a log as the swarm writes one.
            # A gap of more than ten minutes without any event says `the PC was off or asleep` and counts in no wait
            + "".join(json.dumps({"time": at(minutes), "event": "heartbeat", "role": "COORDINATOR", "state": "working"}) + "\n"
                      for minutes in range(400, -1, -5)), encoding="utf-8")
        for name in ("refresher.log", "state.json"):
            (self.swarm / "refresher" / name).write_text("the owner's", encoding="utf-8")
        self.v1 = self.root / "v1_tasks.json"
        self.v1.write_text(json.dumps({"tasks": [
            {"id": f"B-{300 + n}", "role": "BUILDER-A", "title": "a part of the router", "claimed_at": at(5000 + 100 * n),
             "finished_at": at(5000 + 100 * n - 30 - 10 * n),
             "verifications": [{"result": "pass", "by": "CHECKER-V", "time": at(5000 + 100 * n - 30 - 10 * n - 20 - 5 * n)}]}
            for n in range(9)] + [
            {"id": "K-501", "role": "CHECKER-B", "title": "the benchmark's fifth step", "claimed_at": at(9000), "finished_at": at(8400)},
            {"id": "B-506R", "role": "BUILDER-B", "title": "the thermal pieces", "claimed_at": at(9000), "finished_at": at(8950)},
            {"id": "X-020", "role": "COORDINATOR", "title": "README and the report", "claimed_at": at(9000), "finished_at": at(8500)},
            {"id": "X-021", "role": "COORDINATOR", "title": "the job tool", "claimed_at": at(9000), "finished_at": at(7000)},
            {"id": "B-001", "role": "BUILDER-A", "title": "never claimed"}]}), encoding="utf-8")
        patcher = mock.patch.object(eta, "V1_TASKS", self.v1)
        patcher.start()
        self.addCleanup(patcher.stop)
        data._cpu_before = None

    def tearDown(self):
        self.folder.cleanup()

    def put(self, name: str, content) -> None:
        (self.swarm / name).write_text(json.dumps(content, indent=1), encoding="utf-8")

    def results(self, below=(), not_compared=("esc_rev1.place",), above=()) -> None:
        """A floor, two comparison lines of the quick set and the feature tests. The newest line leaves esc_rev1.place
        `not compared` (the page's own rule speaks there) unless the test says what the comparison called it."""
        floor = {"engine": "v1.0.0", "run": "baseline A", "rows": {
            "pw_test1.route": {"routed_pct": 100.0, "drc_errors": 0, "hard_breaks": 0, "score": 95.0},
            "esc_rev1.place": {"routed_pct": 97.0, "drc_errors": 2, "hard_breaks": 0, "score": 71.5},
            "video_4layer.route": {"routed_pct": 99.0, "drc_errors": 0, "hard_breaks": 0, "score": 88.0}}}
        (self.root / "results" / "floor.json").write_text(json.dumps(floor), encoding="utf-8")
        lines = [
            {"time": at(600), "label": "quick 1", "set": "quick", "engine": "abc", "below_floor": [],
             "rows": {"pw_test1.route": {"routed_pct": 100.0, "drc_errors": 0, "hard_breaks": 0, "score": 95.0},
                      "esc_rev1.place": {"routed_pct": 97.0, "drc_errors": 2, "hard_breaks": 0, "score": 71.0}}},
            {"time": at(100), "label": "quick 2", "set": "quick", "engine": "def", "below_floor": list(below),
             "above_floor": list(above), "not_compared": list(not_compared),
             "rows": {"pw_test1.route": {"routed_pct": 100.0, "drc_errors": 0, "hard_breaks": 0, "score": 95.5},
                      "esc_rev1.place": {"routed_pct": 97.5, "drc_errors": 3, "hard_breaks": 0, "score": 72.0}}}]
        (self.root / "results" / "history.jsonl").write_text("\n".join(json.dumps(line) for line in lines) + "\n", encoding="utf-8")
        (self.root / "results" / "features.json").write_text(json.dumps({"time": at(90), "engine": "def", "features": {
            "F1": [{"test": "area proof", "pass": True, "measure": "100 %"}, {"test": "exits", "pass": None, "detail": "could not run"}],
            "F2": [{"test": "one piece", "pass": False, "measure": 2}]}}), encoding="utf-8")

    def fingerprint(self) -> dict:
        """SHA-256 and modification time of every file of the swarm, of the results and of v1's records."""
        seen = {}
        for folder in (self.swarm, self.root / "results", self.root / "jobs"):
            for path in sorted(folder.rglob("*")):
                if path.is_file():
                    seen[str(path.relative_to(self.root))] = (hashlib.sha256(path.read_bytes()).hexdigest(), path.stat().st_mtime_ns)
        seen["v1"] = (hashlib.sha256(self.v1.read_bytes()).hexdigest(), self.v1.stat().st_mtime_ns)
        return seen

    def snap(self, **more) -> dict:
        return data.snapshot(self.root, now=more.pop("now", NOW), **more)


# ============================================================================================== it only reads
class ItNeverWrites(Scratch):
    def test_no_file_of_the_swarm_changes_in_twenty_refreshes_and_through_the_server(self):
        self.results(below=["esc_rev1.place"])
        before = self.fingerprint()
        for step in range(20):
            self.snap(now=NOW + timedelta(seconds=data.REFRESH_S * step))
        live = server.make_server(self.root, port=0)
        thread = threading.Thread(target=live.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
        thread.start()
        try:
            address = f"http://127.0.0.1:{live.server_address[1]}"
            for _ in range(5):
                state = json.loads(urllib.request.urlopen(address + "/api/state", timeout=20).read().decode("utf-8"))
                self.assertNotIn("error", state)
                urllib.request.urlopen(address + "/", timeout=20).read()
        finally:
            live.shutdown()
            live.server_close()
            thread.join(timeout=10)
        self.assertEqual(self.fingerprint(), before)             # the same bytes AND the same modification times
        made = sorted(str(path.relative_to(self.root)).replace("\\", "/") for path in (self.root / "work").rglob("*") if path.is_file())
        self.assertEqual(made, ["work/BUILDER-C/dashboard/eta_history.jsonl", "work/BUILDER-C/dashboard/refresher_seen.json",
                                "work/BUILDER-C/dashboard/v1_records.json"])     # its own data: its own folder, nowhere else
        self.assertEqual(sorted(path.name for path in self.root.iterdir()), ["jobs", "results", "swarm", "v1_tasks.json", "work"])

    def test_every_file_of_the_swarm_is_opened_for_reading_only(self):
        self.results()
        opened = []
        real_open = builtins.open

        def watching(file, mode="r", *args, **kwargs):
            opened.append((str(file), mode))
            return real_open(file, mode, *args, **kwargs)

        with mock.patch.object(builtins, "open", watching), \
                mock.patch.object(os, "replace", side_effect=AssertionError("os.replace")), \
                mock.patch.object(os, "remove", side_effect=AssertionError("os.remove")), \
                mock.patch.object(os, "unlink", side_effect=AssertionError("os.unlink")):
            self.snap()
            self.snap(now=NOW + timedelta(seconds=data.REFRESH_S))
        own = str(data.own_folder(self.root))
        foreign = [(name, mode) for name, mode in opened if not name.startswith(own)]
        self.assertTrue(any(name.endswith("TASKS.json") for name, _mode in foreign))
        self.assertEqual([entry for entry in foreign if set(entry[1]) - set("rb")], [])        # nothing but "r" / "rb"
        self.assertEqual([name for name, _mode in opened if "refresher" in Path(name).parts[-2:-1]], [])   # never opened: os.stat alone

    def test_a_reading_that_remembers_nothing_leaves_no_file_at_all(self):
        before = self.fingerprint()
        state = data.snapshot(self.root, now=NOW, remember=False)
        self.assertEqual(self.fingerprint(), before)
        self.assertFalse((self.root / "work").exists())
        self.assertEqual(state["refresh_s"], 10)


# ============================================================================================== the alerts
class TheAlerts(Scratch):
    def kinds(self, state) -> list:
        return [(entry["level"], entry["kind"]) for entry in state["alerts"]]

    def test_a_role_silent_for_more_than_fifteen_minutes(self):
        state = self.snap()
        silent = [entry["text"] for entry in state["alerts"] if entry["kind"] == "silent"]
        self.assertEqual(len(silent), 1)                                    # BUILDER-A, 16 min; the CHECKER at 14 min is not
        self.assertTrue(silent[0].startswith("BUILDER-A is silent for 16 min"), silent[0])
        roles = {entry["role"]: entry for entry in state["live"]["roles"]}
        self.assertEqual([role for role, entry in roles.items() if entry["silent"]], ["BUILDER-A"])
        self.assertFalse(roles["BUILDER-C"]["silent"])                      # stopped on purpose (a pause): not "silent"
        self.assertEqual(roles["CHECKER"]["heartbeat_age_s"], 14 * 60)
        later = self.snap(now=NOW + timedelta(minutes=2))                   # two minutes on: the CHECKER is past 15 too
        self.assertEqual(sorted(entry["text"].split(" is silent")[0] for entry in later["alerts"] if entry["kind"] == "silent"),
                         ["BUILDER-A", "CHECKER"])

    def test_a_job_past_its_expected_end_and_a_lost_job(self):
        state = self.snap()
        late = [entry["text"] for entry in state["alerts"] if entry["kind"] == "job_late"]
        self.assertEqual(len(late), 1)
        self.assertIn("CHECKER_baseline_1 is 60 min past its expected end", late[0])
        lost = [entry["text"] for entry in state["alerts"] if entry["kind"] == "job_lost"]
        self.assertEqual(len(lost), 1)
        self.assertIn("BUILDER-A_tests_1 is LOST", lost[0])
        on_time = json.loads((self.swarm / "JOBS.json").read_text(encoding="utf-8"))
        on_time["jobs"]["CHECKER_baseline_1"]["expected_end"] = at(-10)
        self.put("JOBS.json", on_time)
        self.assertNotIn(("amber", "job_late"), self.kinds(self.snap()))

    def test_a_row_below_the_floor(self):
        self.assertEqual(self.snap()["benchmark"]["floor"], "not yet")      # no floor yet: nothing to be below
        self.assertNotIn(("red", "below_floor"), self.kinds(self.snap()))
        self.results()
        state = self.snap()
        below = [entry["text"] for entry in state["alerts"] if entry["kind"] == "below_floor"]
        self.assertEqual(len(below), 1)                                     # left `not compared`, one DRC error more than the floor: no band for that
        self.assertIn("esc_rev1.place is below v1.0.0's floor (DRC errors: 3 against 2 of the floor", below[0])
        rows = {row["row"]: row for row in state["benchmark"]["rows"]}
        self.assertEqual([row for row, entry in rows.items() if entry["below"]], ["esc_rev1.place"])
        self.assertIsNone(rows["video_4layer.route"]["latest"])             # in the floor, not run since: shown, never 'below'
        self.assertEqual(rows["pw_test1.route"]["latest"]["score"], 95.5)   # the NEWEST run that holds the row
        self.results(below=["pw_test1.route"])                              # the CHECKER's own comparison names a row
        again = [entry["text"] for entry in self.snap()["alerts"] if entry["kind"] == "below_floor"]
        self.assertEqual(len(again), 2)
        self.assertTrue(any("pw_test1.route" in text and "the run's own comparison says so" in text for text in again))

    def test_the_comparisons_verdict_is_never_overruled(self):
        """The CHECKER's plant of 2026-12-07 (C-005): the verdict of bench/floor.py's comparison stands - a row it calls
        above the floor, or the same, is never red here, whatever the page's own rule would say of its numbers. (The
        line below is one as the comparison wrote it before D-033; since D-033 it calls a DRC error more BELOW itself.)"""
        self.results(not_compared=(), above=["esc_rev1.place"])             # 3 DRC errors against 2, yet the comparison says ABOVE
        state = self.snap()
        rows = {row["row"]: row for row in state["benchmark"]["rows"]}
        self.assertEqual((rows["esc_rev1.place"]["state"], rows["esc_rev1.place"]["below"], rows["esc_rev1.place"]["why"]), ("above", False, ""))
        self.assertNotIn(("red", "below_floor"), self.kinds(state))
        self.results(not_compared=())                                       # in no list of the line: the same as the floor
        state = self.snap()
        rows = {row["row"]: row for row in state["benchmark"]["rows"]}
        self.assertEqual((rows["esc_rev1.place"]["state"], rows["esc_rev1.place"]["below"]), ("same", False))
        self.assertNotIn(("red", "below_floor"), self.kinds(state))

    def test_the_pages_own_rule_takes_hard_rules_and_drc_errors_each_for_itself(self):
        """D-033 (2026-12-07): worse on ANY of them is worse - a gain on one never buys back a loss on the other. (The
        lexical reading of D-022, which this test held until then, called a hard-rule break less with a DRC error more
        'not worse'.)"""
        worse = data._worse_without_a_band
        floor = {"hard_breaks": 1, "drc_errors": 0}
        self.assertEqual(worse(floor, {"hard_breaks": 0, "drc_errors": 1}), "DRC errors: 1 against 0 of the floor")     # not bought back
        self.assertEqual(worse(floor, {"hard_breaks": 0, "drc_errors": 40}), "DRC errors: 40 against 0 of the floor")
        self.assertEqual(worse(floor, {"hard_breaks": 2, "drc_errors": 0}), "hard-rule breaks: 2 against 1 of the floor")
        self.assertEqual(worse({"hard_breaks": 0, "drc_errors": 5}, {"hard_breaks": 1, "drc_errors": 0}),
                         "hard-rule breaks: 1 against 0 of the floor")              # fewer DRC errors do not buy a hard-rule break
        self.assertEqual(worse(floor, {"hard_breaks": 1, "drc_errors": 1}), "DRC errors: 1 against 0 of the floor")
        self.assertEqual(worse(floor, {"hard_breaks": 2, "drc_errors": 3}),
                         "hard-rule breaks: 2 against 1 of the floor; DRC errors: 3 against 0 of the floor")     # both are named
        self.assertEqual(worse(floor, {"hard_breaks": 1, "drc_errors": 0}), "")
        self.assertEqual(worse(floor, {"hard_breaks": 0, "drc_errors": 0}), "")     # better on one, the same on the other
        self.assertEqual(worse({"drc_errors": 0}, {"hard_breaks": 0, "drc_errors": 1}), "DRC errors: 1 against 0 of the floor")   # no count of the first: the second is asked
        self.assertEqual(worse({"hard_breaks": 0, "drc_errors": None}, {"hard_breaks": 1, "drc_errors": 9}),
                         "hard-rule breaks: 1 against 0 of the floor")              # a measure that cannot be read says nothing
        self.assertEqual(worse(None, {"hard_breaks": 3}), "")

    def test_a_row_whose_score_fell_is_named_and_not_red(self):
        """D-033: the score is no verdict. The comparison names the rows whose score fell beyond its band while the three
        hold (`score_fell` of its history line); the page shows that beside the row and raises no alert."""
        self.results(not_compared=())
        history = self.root / "results" / "history.jsonl"
        lines = [json.loads(line) for line in history.read_text(encoding="utf-8").splitlines()]
        lines[-1]["score_fell"] = ["pw_test1.route"]
        history.write_text("\n".join(json.dumps(line) for line in lines) + "\n", encoding="utf-8")
        state = self.snap()
        rows = {row["row"]: row for row in state["benchmark"]["rows"]}
        self.assertEqual((rows["pw_test1.route"]["score_fell"], rows["pw_test1.route"]["below"], rows["pw_test1.route"]["state"]),
                         (True, False, "same"))
        self.assertEqual((rows["esc_rev1.place"]["score_fell"], rows["video_4layer.route"]["score_fell"]), (False, False))
        self.assertNotIn(("red", "below_floor"), self.kinds(state))
        page = (Path(data.__file__).resolve().parent / "page.html").read_text(encoding="utf-8")
        self.assertIn('r.score_fell ? " · the score fell (named, no verdict)" : ""', page)

    def test_the_refresher_is_judged_by_two_modification_times_and_a_measured_period(self):
        log = self.swarm / "refresher" / "refresher.log"
        start = NOW.timestamp() - 1000
        seen = []
        for step, expected in ((0, None), (1, None), (2, True), (3, True)):
            os.utime(log, (start + 60 * step, start + 60 * step))
            moment = datetime.fromtimestamp(start + 60 * step + 5, tz=ZONE)
            seen.append(data.refresher(self.root, moment))
            self.assertIs(seen[-1]["running"], expected, seen[-1])
        self.assertIn("not measured yet", seen[0]["said"])
        self.assertEqual((seen[-1]["period_s"], seen[-1]["steps"], seen[-1]["age_s"]), (60.0, 3, 5.0))
        still = data.refresher(self.root, datetime.fromtimestamp(start + 180 + 140, tz=ZONE))      # 2.3 periods: one missed turn
        self.assertIs(still["running"], True)
        gone = datetime.fromtimestamp(start + 180 + 200, tz=ZONE)                                # 3.3 periods without a change
        self.assertIs(data.refresher(self.root, gone)["running"], False)
        state = self.snap(now=gone)
        alert = [entry["text"] for entry in state["alerts"] if entry["kind"] == "refresher"]
        self.assertEqual(len(alert), 1)
        self.assertIn("has not changed for 3 min", alert[0])
        self.assertIn("every 60 s", alert[0])
        log.unlink()
        self.assertIs(data.refresher(self.root, gone)["running"], False)

    def test_the_worst_alert_stands_first_and_stop_is_said(self):
        (self.swarm / "STOP.txt").write_text("2026-12-07T09:59:00+05:30 COORDINATOR: the PC goes down\n", encoding="utf-8")
        self.results()
        levels = [entry["level"] for entry in self.snap()["alerts"]]
        self.assertEqual(levels, sorted(levels, key=["red", "amber", "note"].index))
        self.assertEqual(levels[-1], "note")
        self.assertIn("STOP.txt stands", self.snap()["alerts"][-1]["text"])


# ============================================================================================== queue, live, overview
class TheQueue(Scratch):
    def test_ages_count_from_the_moment_the_task_started_to_wait_for_this(self):
        queue = self.snap()["queue"]
        self.assertEqual([entry["id"] for entry in queue], ["B-202", "B-201", "C-001"])        # oldest wait first
        by_id = {entry["id"]: entry for entry in queue}
        self.assertEqual(by_id["B-201"]["age_s"], 30 * 60)                  # said done 300 min ago, waiting for THIS since 30
        self.assertEqual((by_id["B-201"]["waits_for"], by_id["B-201"]["said"]), ("CHECKER", "waits to be verified"))
        self.assertEqual((by_id["B-202"]["said"], by_id["B-202"]["age_s"]), ("waiting for repair (a check failed)", 45 * 60))
        self.assertEqual((by_id["B-202"]["failed_by"], by_id["B-202"]["failed_note"]), ("CHECKER", "the region is in two pieces"))
        self.assertEqual(by_id["C-001"]["said"], "stamped - waits for its builder to move it")
        self.assertEqual(by_id["C-001"]["failed_note"], "")


class WaitingForAVerdict(Scratch):
    """C-729 / D-080 (the owner's order no. 15: no task waits more than 1.5 hours for its verdict): the queue's colours,
    what a task waits for, the alerts, the figures of the last 24 hours, and the switches that stand apart."""

    def waiting(self, task_id: str, minutes: float, checker: str = "CHECKER", what: str = "verification") -> dict:
        status = {"verification": "done", "move": "verified", "repair": "failed"}[what]
        return task(task_id, "BUILDER-B", status, item="F2-1", claimed_at=at(minutes + 200), finished_at=at(minutes),
                    waiting={"for": checker, "what": what, "since": at(minutes)})

    def plant(self, *more) -> None:
        self.put("TASKS.json", {"schema": 2, "updated": at(5), "tasks": self.tasks + list(more)})

    def queue(self) -> dict:
        return {entry["id"]: entry for entry in self.snap()["queue"]}

    def verdict_alerts(self, **more) -> list:
        return [(entry["level"], entry["text"]) for entry in self.snap(**more)["alerts"] if entry["kind"] == "verdict_wait"]

    def test_a_task_that_waits_for_its_verdict_is_amber_after_an_hour_and_red_after_an_hour_and_a_half(self):
        self.plant(self.waiting("W-059", 59), self.waiting("W-060", 60), self.waiting("W-089", 89.5), self.waiting("W-090", 90, "CHECKER-2"),
                   self.waiting("W-700", 700), self.waiting("M-300", 300, "BUILDER-B", "move"), self.waiting("R-300", 300, "BUILDER-B", "repair"))
        seen = self.queue()
        self.assertEqual({name: seen[name]["level"] for name in ("B-201", "W-059", "W-060", "W-089", "W-090", "W-700")},
                         {"B-201": "", "W-059": "", "W-060": "amber", "W-089": "amber", "W-090": "red", "W-700": "red"})
        self.assertEqual((seen["M-300"]["level"], seen["R-300"]["level"]), ("", ""))       # stamped, or failed: they wait for no verdict
        self.assertEqual((seen["W-090"]["waits_for"], seen["W-090"]["age_said"], seen["W-700"]["age_said"], seen["W-059"]["age_said"]),
                         ("CHECKER-2", "1 h 30", "11 h 40", "59 min"))                    # the age from `waiting.since`, with whom
        self.assertEqual((data.WAIT_AMBER_S, data.WAIT_RED_S), (3600, 5400))
        self.assertEqual([data.said_wait(seconds) for seconds in (0, 59, 3599, 3600, 6000, 39900, None)],
                         ["0 min", "0 min", "59 min", "1 h 00", "1 h 40", "11 h 05", "?"])

    def test_the_queue_says_what_a_task_waits_for_where_the_files_say_it(self):
        self.plant(self.waiting("B-303", 200), self.waiting("C-613", 300), self.waiting("A-110", 100))
        self.assertEqual(self.queue()["B-303"]["for_what"], "the PC - a timed run has it alone: baseline A")     # the scratch swarm's run
        self.put("RUNNING.json", {"label": "second window (D-075): c613 (tinytapeout_rp2040.route), b303 (h743_fc.route)", "by": "CHECKER",
                                  "started": at(40), "expected_end": at(-35)})
        seen = self.queue()
        self.assertEqual(seen["C-613"]["for_what"], "its rows run now - the timed run that is on: second window (D-075): c613 "
                                                    "(tinytapeout_rp2040.route), b303 (h743_fc.route)")
        self.assertTrue(seen["B-303"]["for_what"].startswith("its rows run now - the timed run that is on: "))
        self.assertTrue(seen["A-110"]["for_what"].startswith("the PC - a timed run has it alone: "))          # the run does not name it
        self.assertEqual((seen["C-001"]["for_what"], seen["B-202"]["for_what"]), ("", ""))                      # a move, a repair: as today
        self.assertEqual(seen["B-202"]["said"], "waiting for repair (a check failed)")
        (self.swarm / "RUNNING.json").unlink()
        self.assertEqual(self.queue()["B-303"]["for_what"], "")             # no file says more: its checker's reading
        auto = self.root / "results" / "auto"
        auto.mkdir()
        (auto / "alone.json").write_text(json.dumps({"rows": [{"row": "h743_fc.route", "tasks": ["B-303"]},
                                                              {"row": "esc_rev1.route", "task": "B-303"}, "pw_test1.route"]}), encoding="utf-8")
        (auto / "night_plan.json").write_text(json.dumps({"rows": {"lumenpnp_mobo.route": {"candidates": ["B-303", "A-110"], "floor_s": 5400}}}),
                                              encoding="utf-8")
        seen = self.queue()
        self.assertEqual(seen["B-303"]["for_what"], "a quiet slot (the PC alone): h743_fc.route, esc_rev1.route (results/auto/alone.json); "
                                                    "the night's plan: lumenpnp_mobo.route (results/auto/night_plan.json)")
        self.assertEqual(seen["A-110"]["for_what"], "the night's plan: lumenpnp_mobo.route (results/auto/night_plan.json)")
        self.assertEqual(seen["C-613"]["for_what"], "")
        (auto / "alone.json").write_text("{ cut in tw", encoding="utf-8")   # a file that cannot be read, a list of anything: no error
        (auto / "night_plan.json").write_text(json.dumps(["x.route", 7, {"no": "row"}, {"row": "y.route", "tasks": "A-110"}]), encoding="utf-8")
        seen = self.queue()
        self.assertEqual((seen["B-303"]["for_what"], seen["A-110"]["for_what"]),
                         ("", "the night's plan: y.route (results/auto/night_plan.json)"))
        many = [{"row": f"row_{number}.route", "tasks": ["C-613"]} for number in range(7)]
        (auto / "alone.json").write_text(json.dumps(many), encoding="utf-8")
        self.assertEqual(self.queue()["C-613"]["for_what"], "a quiet slot (the PC alone): row_0.route, row_1.route, row_2.route, row_3.route "
                                                            "and 3 more (results/auto/alone.json)")

    def test_every_task_that_waits_longer_than_an_hour_and_a_half_for_its_verdict_is_an_alert(self):
        self.plant(self.waiting("W-100", 100, "CHECKER-2"), self.waiting("W-075", 75), self.waiting("M-500", 500, "BUILDER-B", "move"),
                   self.waiting("R-500", 500, "BUILDER-B", "repair"))
        self.assertEqual(self.verdict_alerts(), [("red", "W-100 waits 1 h 40 for CHECKER-2")])     # the amber one is no alert yet
        self.assertEqual(self.queue()["W-100"]["for_what"], "the PC - a timed run has it alone: baseline A")     # ... said in its row
        self.assertEqual(self.verdict_alerts(now=NOW + timedelta(minutes=20)),                      # twenty minutes on it is: the oldest first
                         [("red", "W-100 waits 2 h 00 for CHECKER-2"), ("red", "W-075 waits 1 h 35 for CHECKER")])
        levels = [entry["level"] for entry in self.snap()["alerts"]]
        self.assertEqual(levels, sorted(levels, key=["red", "amber", "note"].index))
        self.plant()
        self.assertEqual(self.verdict_alerts(), [])                         # the scratch swarm's own task waits for 30 minutes

    def test_the_verdicts_of_the_last_24_hours_in_one_line(self):
        def record(task_id: str, *events) -> dict:
            return task(task_id, "BUILDER-B", "complete", history=[{"time": at(minutes), "event": event, "by": "x"} for event, minutes in events])

        self.assertEqual((self.snap()["verdicts"]["verdicts"], self.snap()["verdicts"]["said"]), (0, "The last 24 hours: no verdict."))
        self.plant(
            record("V-1", ("claimed", 400), ("done", 300), ("verified pass", 270), ("moved", 260)),                  # waited 30 min
            record("V-2", ("done", 900), ("done", 800), ("verified fail", 600), ("done", 500), ("verified pass", 380)),    # 200 min from the
            #                                                                              `done` before it (the second record), then 120 min
            record("V-3", ("done", 2000), ("verifier changed", 1700), ("verified pass", 1300)),                      # 700 min
            record("V-4", ("done", 3000), ("verified pass", 1500)),         # a verdict of 25 hours ago: not of the last 24
            record("V-5", ("verified pass", 50)),                           # no `done` before it: nothing to measure
            record("V-6", ("done", 100)))                                   # no verdict yet
        figures = self.snap()["verdicts"]
        self.assertEqual((figures["span_h"], figures["verdicts"], figures["passes"], figures["fails"]), (24, 4, 3, 1))
        self.assertEqual((figures["median_s"], figures["longest_s"], figures["longest_task"], figures["over_limit"], figures["limit_s"]),
                         (160 * 60, 700 * 60, "V-3", 3, 5400))
        self.assertEqual(figures["said"], "The last 24 hours: 4 verdicts (3 pass, 1 fail) - median wait 2 h 40, longest 11 h 40 (V-3), "
                                          "3 over 1 h 30.")
        self.plant(record("V-1", ("done", 300), ("verified pass", 270)))
        self.assertEqual(self.snap()["verdicts"]["said"], "The last 24 hours: 1 verdict (1 pass, 0 fail) - median wait 30 min, longest "
                                                          "30 min (V-1), 0 over 1 h 30.")

    def test_a_switch_that_waits_for_its_rows_stands_apart_and_is_no_waiting_task(self):
        self.assertEqual(self.snap()["switch_waits"], [])
        held = task("S-001", "BUILDER-B", "complete", item="F2-1", completed_at=at(600), switch="V2-SOMETHING",
                    switch_waits={"switch": "V2-SOMETHING", "since": at(600), "for": ["esc_rev1.route", "h743_fc.place"]})
        words = task("S-002", "BUILDER-A", "complete", completed_at=at(30), switch="V2-OTHER", switch_waits={"since": at(30), "for": "the quick rows"})
        kept = task("S-003", "BUILDER-A", "complete", completed_at=at(30), switch="V2-KEPT", switch_waits=None)
        self.plant(held, words, kept)
        state = self.snap()
        self.assertEqual([(entry["id"], entry["owner"], entry["switch"], entry["said"], entry["age_s"]) for entry in state["switch_waits"]],
                         [("S-001", "BUILDER-B", "V2-SOMETHING", "switch waits for esc_rev1.route, h743_fc.place", 600 * 60),
                          ("S-002", "BUILDER-A", "V2-OTHER", "switch waits for the quick rows", 30 * 60)])
        self.assertEqual([entry["id"] for entry in state["queue"]], ["B-202", "B-201", "C-001"])     # ten hours - and no waiting task:
        self.assertEqual([entry for entry in state["alerts"] if entry["kind"] == "verdict_wait"], [])   # no colour, no alert

    def test_the_bookmarks_under_each_worker_say_what_the_queue_and_the_switches_say(self):
        """The owner's order no. 32 (2026-12-09): no table of the queue and none of the switches - `marks`: under its owner a
        record that waits (verdict, repair, move), under the checker that took it (verify), a claimed task (work), a
        switch that waits for its rows - each made from the snapshot's own `queue` and `switch_waits`."""
        taken = dict(self.waiting("W-100", 100), verifying={"by": "CHECKER-2", "since": at(50)})
        switch = task("S-001", "BUILDER-B", "complete", completed_at=at(600), switch="V2-SOMETHING",
                      switch_waits={"switch": "V2-SOMETHING", "since": at(600), "for": ["esc_rev1.route"]})
        self.plant(taken, self.waiting("W-030", 30), self.waiting("R-001", 20, "BUILDER-B", "repair"),
                   self.waiting("M-001", 10, "BUILDER-B", "move"), task("B-777", "BUILDER-B", "claimed", claimed_at=at(45)), switch)
        state = self.snap()
        under = {part["role"]: part["marks"] for part in state["live"]["roles"]}
        of_b = {(mark["kind"], mark["id"]): mark for mark in under["BUILDER-B"]}
        for key in (("repair", "R-001"), ("verdict", "W-100"), ("verdict", "W-030"), ("move", "M-001"), ("work", "B-777"), ("switch", "S-001")):
            self.assertIn(key, of_b)
        self.assertEqual((of_b[("verdict", "W-100")]["level"], of_b[("verdict", "W-030")]["level"]), ("red", ""))      # D-080's colours
        self.assertEqual(of_b[("verdict", "W-100")]["age_said"], "1 h 40")
        self.assertIn("taken by CHECKER-2", " ".join(of_b[("verdict", "W-100")]["lines"]))
        self.assertIn("free - no checker has taken it yet", " ".join(of_b[("verdict", "W-030")]["lines"]))
        self.assertIn("V2-SOMETHING", " ".join(of_b[("switch", "S-001")]["lines"]))
        self.assertIn("esc_rev1.route", " ".join(of_b[("switch", "S-001")]["lines"]))
        self.assertIn(("verify", "W-100"), [(mark["kind"], mark["id"]) for mark in under["CHECKER-2"]])       # ... and under who took it
        kinds = [mark["kind"] for mark in under["BUILDER-B"]]
        self.assertEqual(kinds, sorted(kinds, key=data.MARK_ORDER.index))                         # a worker's bookmarks in one order
        self.assertEqual({entry["id"]: entry["taken_by"] for entry in state["queue"]}["W-100"], "CHECKER-2")
        self.assertEqual(sorted(under), sorted(data.ROLES))                                       # every worker has its row, empty or not

    def test_the_page_draws_the_bookmarks_under_each_worker_and_no_alerts_at_the_top(self):
        """The owner's orders no. 31 and 32: no alerts at the very top, no table of the queue and none of the switches -
        bookmarks under each worker and the detail of one on a click; the colours are the page's own soft ones."""
        page = server.PAGE.read_text(encoding="utf-8")
        for words in ('m.level === "red" ? "bad" : m.level === "amber" ? "warn" : markWords(m)[0]', "esc(verdicts.said",
                      "drawLive(state.live, state.eta.jobs, state.pauses, state.refresher, state.verdicts);",
                      'box.querySelectorAll("button[data-mark]")', 'openMark = openMark === ribbon.dataset.mark ? "" : ribbon.dataset.mark;',
                      "if (state.page !== pageSeen) { location.reload(); return; }"):
            self.assertIn(words, page)
        for gone in ("drawAlerts", "drawQueue", 'id="alerts"', 'id="queue"', "Verification queue</h2>"):
            self.assertNotIn(gone, page)
        self.assertIn(".warn { color: var(--warn); } .bad { color: var(--bad); }", page)          # the page's own soft colours


class LiveWork(Scratch):
    def test_each_role_its_state_its_job_and_why_it_waits(self):
        live = self.snap()["live"]
        roles = {entry["role"]: entry for entry in live["roles"]}
        self.assertEqual([entry["role"] for entry in live["roles"]], list(data.ROLES))
        self.assertEqual(roles["BUILDER-B"]["why"], "waits for a stamp (its work waits to be verified): B-201 waits for CHECKER since 30 min")
        self.assertEqual(roles["BUILDER-C"]["why"], "stopped (a pause, or a new chat is being started)")
        self.assertEqual(roles["COORDINATOR"]["why"], "")
        self.assertEqual((roles["CHECKER"]["progress"]["done"], roles["CHECKER"]["eta"]), (12, "13:30"))
        (job,) = roles["CHECKER"]["jobs"]
        self.assertEqual(job["progress"], {"done": 12, "total": 51, "unit": "rows", "percent": 23.5})    # the LAST line of its log
        self.assertEqual((job["running_s"], job["late_s"], job["timed"]), (7200, 3600, True))
        self.assertEqual(live["timed_run"]["label"], "baseline A")
        self.assertEqual(roles["BUILDER-A"]["jobs"], [])

    def test_the_second_checker_is_shown_like_every_role(self):
        """D-051 (2026-12-07): CHECKER-2, a role the owner starts after the swarm's own start."""
        self.assertEqual(data.ROLES[-2:], ("CHECKER", "CHECKER-2"))
        state = self.snap()                                                 # before its first heartbeat
        last = state["live"]["roles"][-1]
        self.assertEqual((last["role"], last["state"], last["silent"], last["heartbeat_age_s"], last["jobs"]),
                         ("CHECKER-2", "no heartbeat yet", False, None, []))
        self.assertEqual([entry["text"] for entry in state["alerts"] if "CHECKER-2" in entry["text"]], [])     # no alert names it yet
        beats = json.loads((self.swarm / "HEARTBEAT.json").read_text(encoding="utf-8"))
        beats["CHECKER-2"] = {"role": "CHECKER-2", "task": "B-203: its own measure", "task_id": "B-203", "time": at(3),
                              "state": "working", "waits_for": "", "since": at(40), "chats": 1}
        beats["BUILDER-A"].update(state="waiting", waits_for="CHECKER-2", time=at(1))
        self.put("HEARTBEAT.json", beats)
        self.tasks.append(task("B-203", "BUILDER-B", "done", item="F2-1", claimed_at=at(200), finished_at=at(50),
                               waiting={"for": "CHECKER-2", "what": "verification", "since": at(50)}))
        self.put("TASKS.json", {"schema": 2, "updated": at(1), "tasks": self.tasks})
        jobs = json.loads((self.swarm / "JOBS.json").read_text(encoding="utf-8"))
        jobs["jobs"]["CHECKER-2_b203_measure_1"] = {"job": "CHECKER-2_b203_measure_1", "owner": "CHECKER-2", "name": "b203_measure",
                                                    "task": "B-203", "log": str(self.log), "started": at(10), "expect_s": 1800,
                                                    "expected_end": at(-20), "timed": False}
        self.put("JOBS.json", jobs)
        state = self.snap()
        roles = {entry["role"]: entry for entry in state["live"]["roles"]}
        second = roles["CHECKER-2"]
        self.assertEqual((second["state"], second["task_id"], second["heartbeat_age_s"], second["silent"]), ("working", "B-203", 180, False))
        self.assertEqual([job["job"] for job in second["jobs"]], ["CHECKER-2_b203_measure_1"])      # its job stands under its name
        self.assertEqual([job["job"] for job in roles["CHECKER"]["jobs"]], ["CHECKER_baseline_1"])  # ... and not under the CHECKER's
        self.assertEqual(roles["BUILDER-A"]["why"], "waits for CHECKER-2")
        waiting = {entry["id"]: entry for entry in state["queue"]}
        self.assertEqual((waiting["B-203"]["waits_for"], waiting["B-203"]["said"], waiting["B-203"]["age_s"]),
                         ("CHECKER-2", "waits to be verified", 50 * 60))
        self.assertEqual(waiting["B-201"]["waits_for"], "CHECKER")
        beats["CHECKER-2"]["time"] = at(16)                                  # ... and silent for 16 minutes: the alert of every role
        self.put("HEARTBEAT.json", beats)
        state = self.snap()
        self.assertTrue({entry["role"]: entry for entry in state["live"]["roles"]}["CHECKER-2"]["silent"])
        named = [entry for entry in state["alerts"] if entry["text"].startswith("CHECKER-2 is silent for 16 min")]
        self.assertEqual([(entry["level"], entry["kind"]) for entry in named], [("red", "silent")])

    def test_a_role_that_waits_for_the_pc_names_the_run(self):
        beats = json.loads((self.swarm / "HEARTBEAT.json").read_text(encoding="utf-8"))
        beats["BUILDER-A"].update(state="waiting", waits_for="PC", time=at(1))
        self.put("HEARTBEAT.json", beats)
        roles = {entry["role"]: entry for entry in self.snap()["live"]["roles"]}
        self.assertEqual(roles["BUILDER-A"]["why"], "waits for the PC (a timed benchmark run has it alone): baseline A")

    @unittest.skipUnless(os.name == "nt", "the PC's totals are asked of Windows")
    def test_cpu_and_memory_are_totals_of_the_pc(self):
        first = data.pc_totals()
        self.assertTrue(0.0 <= first["cpu_percent"] <= 100.0)                # the first look measures over 0.3 s, once
        self.assertIsNotNone(data._cpu_before)
        self.assertTrue(0.0 < first["ram_percent"] <= 100.0)
        self.assertTrue(0.0 < first["ram_used_gb"] <= first["ram_total_gb"])
        sum(n * n for n in range(300000))
        second = data.pc_totals()
        self.assertTrue(second["cpu_percent"] is None or 0.0 <= second["cpu_percent"] <= 100.0)
        self.assertEqual(sorted(first), ["cpu_percent", "disk_free_gb", "disk_percent", "disk_total_gb", "ram_percent",
                                         "ram_total_gb", "ram_used_gb"])            # totals: no process, no name, no folder
        # the working drive (2026-12-10: it stood at zero free for twenty minutes and jobs came out red)
        self.assertTrue(0.0 <= first["disk_free_gb"] <= first["disk_total_gb"])
        self.assertTrue(0.0 <= first["disk_percent"] <= 100.0)


class TheOverview(Scratch):
    def test_percent_items_days_and_todays_position_come_from_the_progress_file(self):
        overview = self.snap()["overview"]
        self.assertEqual((overview["overall_percent"], overview["overall_percent_tasks"], overview["items_done"], overview["items_total"]),
                         (12.5, 20.8, 1, 4))
        phases = {phase["id"]: phase for phase in overview["phases"]}
        self.assertEqual([phase["id"] for phase in overview["phases"]], ["F1", "F2", "SETUP"])
        self.assertEqual((phases["F1"]["feature"], phases["SETUP"]["feature"]), (True, False))
        self.assertEqual(phases["F1"]["tasks"], {"complete": 1, "verified": 1, "done": 0, "failed": 0, "claimed": 1, "todo": 1, "closed": 0})
        self.assertEqual(phases["F2"]["tasks"]["failed"], 1)
        self.assertEqual([item["state"] for item in phases["F1"]["items"]], ["doing", "todo"])
        self.assertEqual([day["today"] for day in overview["timeline"]["days"]], [False, True, False])
        span = (datetime.fromisoformat("2026-12-11T23:59:00+05:30") - datetime.fromisoformat("2026-12-06T23:53:50+05:30")).total_seconds()
        gone = (NOW - datetime.fromisoformat("2026-12-06T23:53:50+05:30")).total_seconds()
        self.assertAlmostEqual(overview["timeline"]["now_fraction"], gone / span, places=9)
        self.assertEqual(overview["finish"]["planned_end"], "2026-12-11T23:59:00+05:30")

    def test_a_line_of_v1s_history_has_no_rows_and_breaks_nothing(self):
        """results/history.jsonl came with v1's own lines: totals of a run, no `rows`, no `set`."""
        (self.root / "results" / "history.jsonl").write_text(json.dumps(
            {"time": at(5000), "label": "K-504: the new baseline", "total_score": 77.496, "kind": "run", "rows_scored": 39,
             "stage_scores": {"route": 78.455, "place": 76.4}}) + "\n", encoding="utf-8")
        bench = self.snap()["benchmark"]
        self.assertEqual((bench["floor"], bench["runs"], bench["rows"], bench["quick"]), ("not yet", 1, [], []))

    def test_a_cut_line_of_the_event_file_is_left_out(self):
        self.assertEqual([event["event"] for event in data.load(self.root)["events"] if event["event"] != "heartbeat"],
                         ["run_start", "run_end", "run_start", "task_claimed", "task_done"])       # (C-735: and the signs of life)


# ============================================================================================== the benchmark
class TheBenchmark(Scratch):
    """The CHECKER's files as it writes them (its message of 2026-12-07 03:18), and the run that is going."""

    def run_folder(self, name="floor_a", rows=("pw_test1.route", "esc_rev1.place", "video_4layer.route", "h743_fc.route"), summary=False) -> Path:
        folder = self.root / "results" / "runs" / name
        folder.mkdir(parents=True)
        (folder / "run.json").write_text(json.dumps({"run_id": name, "label": "RUN A: v1.0.0 as tagged", "kind": "run", "jobs": 4, "try": None,
                                                    "rows": list(rows), "started": at(100)}), encoding="utf-8")
        if summary:
            (folder / "summary.json").write_text("{}", encoding="utf-8")
        return folder

    def judged(self, folder: Path, row: str, **numbers) -> None:
        (folder / row).mkdir(exist_ok=True)
        score = dict({"row": row, "score": 90.0, "routed_pct": 100.0, "placed_pct": 100.0, "drc_errors": 0, "hard_rule_breaks": 0,
                      "time_s": 310.5, "invalid": [], "unconnected": [], "drc_errors_by_type": {}}, **numbers)
        (folder / row / "score.json").write_text(json.dumps(score), encoding="utf-8")
        (folder / row / "row.json").write_text(json.dumps({"scored": True}), encoding="utf-8")

    def test_the_rows_of_the_run_that_is_going_are_shown_as_they_are_judged(self):
        folder = self.run_folder()
        self.judged(folder, "pw_test1.route", score=95.2)
        (folder / "esc_rev1.place").mkdir()
        (folder / "esc_rev1.place" / "row.json").write_text("{}", encoding="utf-8")          # ended and left no board to judge
        (folder / "video_4layer.route").mkdir()                                              # started, not ended
        bench = self.snap()["benchmark"]
        going = bench["running"]
        self.assertEqual((going["run"], going["label"], going["jobs"], going["rows_total"], going["rows_judged"]),
                         ("floor_a", "RUN A: v1.0.0 as tagged", 4, 4, 2))
        self.assertEqual([(row["row"], row["state"]) for row in going["rows"]],              # in the run's own order
                         [("pw_test1.route", "judged"), ("esc_rev1.place", "no result"), ("video_4layer.route", "running"),
                          ("h743_fc.route", "not yet")])
        first = going["rows"][0]
        self.assertEqual({key: first[key] for key in ("score", "routed_pct", "drc_errors", "hard_breaks", "time_s", "invalid", "floor", "below")},
                         {"score": 95.2, "routed_pct": 100.0, "drc_errors": 0, "hard_breaks": 0, "time_s": 310.5, "invalid": [],
                          "floor": None, "below": False})
        self.assertEqual(bench["floor"], "not yet")                                          # the floor's own run: nothing to compare with yet
        before = self.fingerprint()
        for step in range(3):
            self.snap(now=NOW + timedelta(seconds=data.REFRESH_S * step))
        self.assertEqual(self.fingerprint(), before)                                         # read, never written

    def test_a_judged_row_with_more_errors_than_the_floor_is_an_alert_before_the_run_has_ended(self):
        self.results()
        folder = self.run_folder("quick_7", rows=("pw_test1.route", "esc_rev1.place"))
        self.judged(folder, "pw_test1.route", score=80.0)                                    # a lower score: its band is the CHECKER's to judge
        self.judged(folder, "esc_rev1.place", drc_errors=2, hard_rule_breaks=1)              # the floor: 2 errors, 0 breaks
        state = self.snap()
        rows = {row["row"]: row for row in state["benchmark"]["running"]["rows"]}
        self.assertEqual((rows["pw_test1.route"]["below"], rows["pw_test1.route"]["floor"]["score"]), (False, 95.0))
        self.assertEqual((rows["esc_rev1.place"]["below"], rows["esc_rev1.place"]["why"]), (True, "hard-rule breaks: 1 against 0 of the floor"))
        said = [entry["text"] for entry in state["alerts"] if entry["kind"] == "below_floor"]
        self.assertTrue(any("row esc_rev1.place of the run that is going (quick_7) is below v1.0.0's floor so far" in text for text in said), said)
        self.assertFalse(any("pw_test1.route" in text for text in said))

    def test_a_judged_row_with_a_drc_error_more_is_below_whatever_else_got_better(self):
        """D-033 (it corrects the lexical reading this test held): the floor has one hard-rule break on the row, the run
        that is going has none there and one DRC error more - the row IS below so far: a hard-rule break less does not
        buy a DRC error."""
        self.results()
        floor = json.loads((self.root / "results" / "floor.json").read_text(encoding="utf-8"))
        floor["rows"]["pw_test1.route"].update({"hard_breaks": 1, "drc_errors": 0})
        (self.root / "results" / "floor.json").write_text(json.dumps(floor), encoding="utf-8")
        folder = self.run_folder("quick_9", rows=("pw_test1.route",))
        self.judged(folder, "pw_test1.route", drc_errors=1, hard_rule_breaks=0)
        state = self.snap()
        row = state["benchmark"]["running"]["rows"][0]
        self.assertEqual((row["row"], row["state"], row["below"], row["why"]),
                         ("pw_test1.route", "judged", True, "DRC errors: 1 against 0 of the floor"))
        self.assertTrue([entry for entry in state["alerts"] if entry["kind"] == "below_floor" and "pw_test1.route" in entry["text"]])
        self.judged(folder, "pw_test1.route", drc_errors=0, hard_rule_breaks=0)              # better on one, the same on the other
        row = self.snap()["benchmark"]["running"]["rows"][0]
        self.assertEqual((row["below"], row["why"]), (False, ""))

    def test_a_run_that_has_ended_or_was_left_behind_is_not_going(self):
        self.run_folder("ended", summary=True)
        self.assertIsNone(self.snap()["benchmark"]["running"])                               # its summary is written
        old, new = self.run_folder("interrupted"), self.run_folder("quick_8")
        os.utime(old / "run.json", (1_700_000_000, 1_700_000_000))
        self.assertEqual(self.snap()["benchmark"]["running"]["run"], "quick_8")              # of two without a summary: the newest
        self.put("JOBS.json", {"schema": 2, "jobs": {"BUILDER-A_tests_9": {"job": "BUILDER-A_tests_9", "owner": "BUILDER-A", "name": "tests",
                                                                           "started": at(3), "log": str(self.log)}}, "ended": []})
        self.assertIsNone(self.snap()["benchmark"]["running"])                               # no job of the CHECKER runs: nothing is going
        self.assertIsNone(data.running_run(self.root / "nowhere", {"j": {"owner": "CHECKER"}}))     # no results folder at all

    def test_a_nights_pairs_in_the_runner_roots_are_going_and_what_was_left_behind_is_not(self):
        """The owner's order no. 31 (2026-12-09): the page showed a run of a day and a half ago as `going` - a folder an
        interrupted run left in the tree's results/runs - while the night's pairs ran in the CHECKER's runner roots, a run a
        row and a side. The pairs are shown side by side; a stale folder and a runner that is no more are not."""
        def side(runner, name, tries, engine, pid):
            folder = self.root / "work" / "CHECKER" / runner / "results" / "runs" / name
            (folder / "pw_test1.route").mkdir(parents=True)
            (folder / "run.json").write_text(json.dumps({"run_id": name, "label": "the night", "jobs": 1, "try": tries, "rows": ["pw_test1.route"],
                                                         "started": at(20), "state": {"engine_source": engine}}), encoding="utf-8")
            (folder.parent / "RUNNING.json").write_text(json.dumps({"run_id": name, "pid": pid, "started": at(20)}), encoding="utf-8")
        side("runner_a", "n_off_x", "", "D:/w/v_n3", os.getpid())
        side("runner_b", "n_on_x", "V2-A,V2-B", "D:/w/v_n3", os.getpid())
        side("runner_e", "n_v1_x", "", "D:/w/v1.0.0", os.getpid())
        side("runner_f", "its_runner_is_no_more", "", "D:/w/v_n3", 2 ** 22 + 12344)
        stale = self.run_folder("left_days_ago")                                               # in the tree's own results/runs
        os.utime(stale / "run.json", (1_700_000_000, 1_700_000_000))
        os.utime(stale, (1_700_000_000, 1_700_000_000))
        state = self.snap()
        self.assertIsNone(state["benchmark"]["running"])
        self.assertIsNone(state["charts"]["going"])
        self.assertEqual([(entry["row"], entry["side"], entry["root"], entry["state"]) for entry in state["charts"]["pairs"]],
                         [("pw_test1.route", "off", "runner_a", "running"), ("pw_test1.route", "on", "runner_b", "running"),
                          ("pw_test1.route", "v1.0.0", "runner_e", "running")])
        self.assertTrue(all(entry["used_s"] is not None for entry in state["charts"]["pairs"]))

    def test_the_quick_sets_trend_goes_on_with_the_runs_no_comparison_holds(self):
        """Since D-080 a quick run is held against the tree's boards byte for byte and writes no comparison: the trend stood
        still at the last line of results/history.jsonl. The runs that ended after it with the quick set's rows come too -
        a row whose numbers are the newest comparison's stands as it stood there, another is `not compared`."""
        rows = {"a.route": {"score": 90.0, "routed_pct": 100.0, "drc_errors": 0}, "b.place": {"score": 80.0, "routed_pct": 90.0, "drc_errors": 1}}
        line = {"time": at(600), "set": "quick", "run_id": "quick1.rejudged", "rows": rows, "below_floor": [], "above_floor": ["b.place"],
                "not_compared": []}
        (self.root / "results" / "history.jsonl").write_text(json.dumps(line) + "\n", encoding="utf-8")

        def ended(name, scores, minutes):
            folder = self.root / "results" / "runs" / name
            folder.mkdir(parents=True)
            listed = [dict(numbers, row=row) for row, numbers in scores.items()] + [{"row": "c.route", "missing": True, "score": 0.0}]
            (folder / "summary.json").write_text(json.dumps({"time": at(minutes), "label": name, "rows": listed}), encoding="utf-8")
        ended("quick1", rows, 620)                                                             # the run the comparison names
        ended("slot_a", rows, 60)                                                              # the same boards again
        ended("slot_b", dict(rows, **{"a.route": {"score": 91.0, "routed_pct": 100.0, "drc_errors": 0}}), 30)
        ended("a_part", {"a.route": rows["a.route"]}, 20)                                      # not the quick set's rows
        ended("slot_c", {"a.route": rows["a.route"]}, 10)                                      # asked for both (its run.json) -
        (self.root / "results" / "runs" / "slot_c" / "run.json").write_text(                    # one row left no result
            json.dumps({"run_id": "slot_c", "rows": ["a.route", "b.place"]}), encoding="utf-8")
        self.assertEqual([entry["run"] for entry in data.quick_runs_since(self.root, [line])], ["slot_a", "slot_b", "slot_c"])
        quick = self.snap()["benchmark"]["quick"]
        self.assertEqual([(entry.get("run"), entry["rows"], entry["above_floor"], entry["not_compared"], entry.get("lost")) for entry in quick],
                         [(None, 2, 1, 0, None), ("slot_a", 2, 1, 0, 0), ("slot_b", 2, 1, 1, 0), ("slot_c", 2, 0, 1, 1)])
        self.assertTrue(all(entry["below_floor"] == 0 for entry in quick))                     # no verdict is made on such a run

    def test_a_score_is_read_once_until_its_file_changes(self):
        folder = self.run_folder()
        self.judged(folder, "pw_test1.route", score=95.2)
        read, real = [], data.read_json

        def counting(path, default=None):
            if str(path).endswith("score.json"):
                read.append(str(path))
            return real(path, default)

        data._scores_seen.clear()
        with mock.patch.object(data, "read_json", counting):
            for step in range(4):
                self.snap(now=NOW + timedelta(seconds=data.REFRESH_S * step))
            self.assertEqual(len(read), 1)                                                   # four refreshes, one reading
            self.judged(folder, "pw_test1.route", score=96.25, drc_errors=11)                # the row is judged again: another file
            self.assertEqual(self.snap()["benchmark"]["running"]["rows"][0]["score"], 96.25)
            self.assertEqual(len(read), 2)

    def test_every_feature_test_is_shown_with_its_scenes_in_the_checker_s_form_and_in_the_first_one(self):
        self.assertEqual(self.snap()["benchmark"]["features"], "not yet")
        scene = {"id": "ldo_area", "feature": "F1", "what": "an LDO block placed in its area", "expect": "pass", "switch": "V2-AREA",
                 "state": "pass", "as_expected": True, "exit_code": 0, "seconds": 41.2, "why": "",
                 "measures": [{"name": "parts_inside_area", "state": "pass"}, {"name": "exits_reached", "state": "pass"}]}
        negative = dict(scene, id="area_too_small", what="an area no placement fits", expect="fail", state="fail",
                        why="failing: parts_inside_area", measures=[{"name": "parts_inside_area", "state": "fail"}])
        wrong = dict(scene, id="two_blocks", state="fail", as_expected=False, why="failing: exits_reached",
                     measures=[{"name": "parts_inside_area", "state": "pass"}, {"name": "exits_reached", "state": "fail"}])
        silent = dict(scene, id="no_kicad", feature="F2", state="could_not_run", as_expected=False, why="could not run: one_piece", measures=[])
        (self.root / "results" / "features.json").write_text(json.dumps({
            "schema": 1, "written": at(15), "run": "20261207_090000", "engine": ".", "scenes_run": 4, "partial": False, "ok": False,
            "features": {"F1": {"state": "fail", "scenes": 3, "negative_scenes": 1, "enough_scenes": True, "not_as_expected": ["two_blocks"],
                                "results": [scene, negative, wrong]},
                         "F2": {"state": "could_not_run", "scenes": 1, "negative_scenes": 0, "enough_scenes": False, "not_as_expected": ["no_kicad"],
                                "results": [silent]},
                         "F3": {"state": "no_scenes", "scenes": 0, "negative_scenes": 0, "enough_scenes": False, "not_as_expected": [], "results": []}}}),
            encoding="utf-8")
        shown = self.snap()["benchmark"]["features"]
        self.assertEqual((shown["run"], shown["written"], shown["engine"], shown["ok"]), ("20261207_090000", at(15), ".", False))
        self.assertEqual({name: (entry["state"], entry["scenes"], entry["negative_scenes"], entry["enough_scenes"])
                          for name, entry in shown["features"].items()},
                         {"F1": ("fail", 3, 1, True), "F2": ("could_not_run", 1, 0, False), "F3": ("no_scenes", 0, 0, False)})
        self.assertEqual([(test["test"], test["expect"], test["pass"], test["measure"]) for test in shown["features"]["F1"]["tests"]],
                         [("ldo_area", "pass", True, "2 of 2 measures pass"),
                          ("area_too_small", "fail", True, "0 of 1 measures pass"),           # a negative scene that fails is AS EXPECTED
                          ("two_blocks", "pass", False, "1 of 2 measures pass")])
        self.assertEqual(shown["features"]["F1"]["tests"][2]["detail"], "failing: exits_reached")
        self.assertEqual([(test["test"], test["pass"]) for test in shown["features"]["F2"]["tests"]], [("no_kicad", None)])   # never a pass
        self.results()                                                                       # the first form of swarm/FILES.md: a list per feature
        first = self.snap()["benchmark"]["features"]
        self.assertEqual({name: (entry["state"], entry["scenes"]) for name, entry in first["features"].items()},
                         {"F1": ("could_not_run", 2), "F2": ("fail", 1)})
        self.assertEqual([(test["test"], test["pass"], test["measure"]) for test in first["features"]["F1"]["tests"]],
                         [("area proof", True, "100 %"), ("exits", None, "")])
        self.assertEqual((first["written"], first["engine"]), (at(90), "def"))

    def test_the_checker_s_forms_of_the_floor_and_of_a_comparison(self):
        floor = {"schema": 1, "engine": "v1.0.0", "run": "floor_a", "jobs": 4, "rows_missing": ["aioc.route", "aioc.place"], "rows": {
            "pw_test1.route": {"routed_pct": 100.0, "placed_pct": 100.0, "unconnected": 0, "drc_errors": 0, "hard_breaks": 0, "score": 95.0,
                               "time_s": 300.0, "result": True, "from_run": "floor_a", "band": {"measured": True, "runs": 3, "routed_pct": 0.0, "score": 0.4}},
            "dense.route": {"routed_pct": None, "placed_pct": None, "unconnected": None, "drc_errors": None, "hard_breaks": None, "score": None,
                            "time_s": 1800.0, "result": False, "why": "refused by the hard-rule gate"}}}
        (self.root / "results" / "floor.json").write_text(json.dumps(floor), encoding="utf-8")
        lines = [{"time": at(700), "label": "RUN A", "total_score": 77.5, "kind": "run", "run_id": "floor_a", "rows_scored": 43},       # the runner's own line
                 {"time": at(60), "label": "quick 3", "set": "QUICK", "engine": "abc", "try": "V2-AREA", "jobs": 4, "run_id": "quick_3",
                  "rows": {"pw_test1.route": {"routed_pct": 100.0, "drc_errors": 0, "hard_breaks": 0, "score": 96.0},
                           "dense.route": {"routed_pct": 40.0, "drc_errors": 4, "hard_breaks": 0, "score": 12.0}},
                  "below_floor": [], "above_floor": ["pw_test1.route"], "not_compared": ["dense.route"]}]
        (self.root / "results" / "history.jsonl").write_text("\n".join(json.dumps(line) for line in lines) + "\n", encoding="utf-8")
        state = self.snap()
        bench = state["benchmark"]
        self.assertEqual(bench["floor"], {"engine": "v1.0.0", "run": "floor_a", "rows": 2, "rows_missing": 2})
        self.assertEqual((bench["runs"], bench["compared"]), (2, 1))                         # the line without rows is counted and skipped
        rows = {row["row"]: row for row in bench["rows"]}
        self.assertEqual((rows["pw_test1.route"]["state"], rows["pw_test1.route"]["below"], rows["pw_test1.route"]["floor_note"]), ("above", False, ""))
        self.assertEqual((rows["dense.route"]["state"], rows["dense.route"]["below"], rows["dense.route"]["floor_note"]),
                         ("not compared", False, "v1.0.0 left no valid board: refused by the hard-rule gate"))
        self.assertEqual([(point["label"], point["rows"], point["score"]) for point in bench["quick"]], [("quick 3", 2, 54.0)])     # `QUICK` is the quick set
        self.assertEqual([entry for entry in state["alerts"] if entry["kind"] == "below_floor"], [])


# ============================================================================================== the ETAs
class MeasuredEtas(Scratch):
    def test_v1s_kind_and_size_are_derived_as_the_notes_say(self):
        records = {record["id"]: record for record in eta.v1_records(self.v1)}
        self.assertEqual(len(records), 13)                                  # the task that was never claimed is no record
        self.assertEqual((records["K-501"]["kind"], records["K-501"]["size"], records["K-501"]["work_h"]), ("bench", "L", 10.0))
        self.assertEqual((records["B-506R"]["kind"], records["B-506R"]["size"]), ("fix", "S"))
        self.assertEqual((records["X-020"]["kind"], records["X-020"]["size"]), ("doc", "L"))
        self.assertEqual((records["X-021"]["kind"], records["X-021"]["size"]), ("tool", "XL"))
        self.assertEqual((records["B-300"]["kind"], records["B-300"]["size"], records["B-300"]["work_h"]), ("build", "S", 0.5))
        self.assertAlmostEqual(records["B-303"]["wait_h"], 35 / 60, places=3)             # from its finish to its first verdict
        self.assertEqual([eta.size_of(hours) for hours in (0.1, 2.0, 2.01, 6.0, 24.0, 24.1)], ["S", "S", "M", "M", "L", "XL"])

    def test_a_range_is_the_median_and_the_80th_percentile_of_the_records(self):
        records = eta.v1_records(self.v1)
        values, basis = eta.pool_for("build", "S", records)
        self.assertEqual(sorted(values), [round((30 + 10 * n) / 60, 4) for n in range(9)])     # 0.5 h ... 1.83 h
        self.assertEqual(basis, "9 records of kind build, size S")
        self.assertEqual((eta.percentile(values, 0.5), eta.percentile(values, 0.8)), (round(70 / 60, 4), round(90 / 60, 4)))
        few, said = eta.pool_for("design", "S", records)
        self.assertEqual(said, "10 records of size S (only 0 of kind design)")                 # too few of its kind: the size alone
        self.assertEqual(len(few), 10)

    def test_a_stamped_tasks_move_is_measured_not_assumed(self):
        """The owner's order no. 34 (2026-12-10): the picture of the estimates held a straight line at `0 time` - every
        stamped task had three ASSUMED minutes for its move. From five measured moves on (v2's own: from the pass stamp to
        the tree) a stamped task asks them, and only those longer than the time it has waited for its move."""
        self.assertEqual({entry["id"]: entry for entry in self.snap()["eta"]["tasks"]}["C-001"]["basis"], eta.ASSUMED_MOVE)
        tasks = json.loads((self.swarm / "TASKS.json").read_text(encoding="utf-8"))
        for number, minutes in enumerate((1, 2, 4, 30, 60, 240)):               # six moves: most take minutes, one waited hours
            tasks["tasks"].append(task(f"M-{100 + number}", "BUILDER-B", "complete", item="F2-1", claimed_at=at(900), finished_at=at(800),
                                       files=[{"path": "pcbx/x.py"}], verified={"result": "pass", "by": "CHECKER", "time": at(700)},
                                       moved={"time": at(700 - minutes)}, completed_at=at(700 - minutes)))
        self.put("TASKS.json", tasks)
        records = eta.v2_records(tasks["tasks"])
        self.assertEqual(sorted(round(value * 60) for value in eta.moves_of(records)), [1, 2, 4, 30, 60, 240])
        stamped = {entry["id"]: entry for entry in self.snap()["eta"]["tasks"]}["C-001"]     # it waits 5 minutes for its move:
        self.assertEqual(stamped["basis"], "stamped: its move into the tree, measured on 6 moves of v2")
        self.assertEqual((stamped["left_likely_h"], stamped["left_late_h"]), (round(55 / 60, 2), round(235 / 60, 2)))   # 30, 60, 240 are longer

    def test_a_record_built_on_one_that_is_not_in_the_tree_ends_behind_it(self):
        """BUILDER-C's reading of 2026-12-10: the swarm tool moves no record before the record it is built on (nor before an
        open record it depends on) - a `done` record that waits for such a parent was promised with its own wait alone.
        Its end is the parent's and one move more; its basis says behind which record; without a parent nothing changes."""
        before = {entry["id"]: entry for entry in self.snap()["eta"]["tasks"]}
        self.assertNotIn("behind", before["B-201"]["basis"])
        tasks = json.loads((self.swarm / "TASKS.json").read_text(encoding="utf-8"))
        for entry in tasks["tasks"]:
            if entry["id"] == "B-201":                              # said done, built on A-101 - which is still in work
                entry["built_on"] = "A-101"
            if entry["id"] == "C-001":                              # stamped, and it depends on the same record
                entry["depends_on"] = ["A-101"]
        self.put("TASKS.json", tasks)
        after = {entry["id"]: entry for entry in self.snap()["eta"]["tasks"]}
        self.assertEqual(after["A-101"], before["A-101"])               # the parent's own estimate is what it was
        for name in ("B-201", "C-001"):
            self.assertTrue(after[name]["basis"].endswith("; it moves behind A-101, which is not in the tree yet"), after[name]["basis"])
            self.assertGreater(after[name]["likely"], after["A-101"]["likely"])
            self.assertGreater(after[name]["late"], after["A-101"]["late"])
            self.assertGreaterEqual(after[name]["left_likely_h"], after["A-101"]["left_likely_h"])
        self.assertGreater(after["C-001"]["left_likely_h"], before["C-001"]["left_likely_h"])    # (it had three assumed minutes)
        self.assertEqual(after["B-202"], before["B-202"])               # a record without a parent: nothing changes
        # the sentence the history's 83 old lines are known by is pinned: reworded, they would be judged dots again
        self.assertEqual(eta.ASSUMED_MOVE, "stamped: only its builder's move is left")

    def test_a_task_in_work_asks_only_the_records_that_are_longer_than_the_time_it_has_used(self):
        state = self.snap()
        by_id = {entry["id"]: entry for entry in state["eta"]["tasks"]}
        claimed = by_id["A-101"]                                            # build S, claimed 90 min ago: only longer records are asked
        # 9 records of v1 and v2's own two finished build tasks of size S (B-201: 100 min, B-202: 50 min), three times each
        self.assertIn("15 records of kind build, size S; 1.5 h used", claimed["basis"])
        self.assertEqual(sorted(by_id), ["A-101", "A-102", "B-201", "B-202", "C-001"])         # the complete one is not estimated
        self.assertLessEqual(claimed["left_likely_h"], claimed["left_late_h"])
        self.assertGreater(claimed["left_likely_h"], 0.0)
        self.assertEqual(by_id["C-001"]["basis"], "stamped: only its builder's move is left")
        self.assertTrue(by_id["B-202"]["basis"].startswith("a repair: "))
        # it waits 30 min: v1's 35 ... 60 min are asked, and B-202's 405 min (three times)
        self.assertEqual(by_id["B-201"]["basis"], "the wait for a verdict: 12 records of kind build, size S")
        outlived = json.loads((self.swarm / "TASKS.json").read_text(encoding="utf-8"))
        outlived["tasks"][0]["claimed_at"] = at(600)                        # ten hours on a task whose longest record is 1.8 h
        self.put("TASKS.json", outlived)
        self.assertIn("it has taken longer than every record", {entry["id"]: entry for entry in self.snap()["eta"]["tasks"]}["A-101"]["basis"])

    def test_the_finish_is_a_range_and_the_same_state_shows_the_same_range(self):
        first, second = self.snap()["overview"]["finish"], self.snap()["overview"]["finish"]
        self.assertEqual(first, second)
        self.assertTrue(first["likely"] and first["late"])
        self.assertLessEqual(first["likely"], first["late"])
        self.assertGreater(first["likely"], NOW.isoformat())
        self.assertEqual(first["open_tasks"], 5)
        self.assertIn(first["late_role"], ("BUILDER-A", "BUILDER-B"))
        self.assertEqual(self.snap()["eta"]["records"], {"v1": 13, "v2": 4})        # B-201, B-202, C-001, X-001: claim and finish

    def test_the_first_estimate_of_each_state_and_the_completion_are_written_down_once(self):
        for _ in range(3):
            history = self.snap()["eta"]["history"]
        self.assertEqual({name: history[name] for name in ("estimates", "completed", "judged", "in_range", "early", "late")},
                         {"estimates": 4, "completed": 0, "judged": 0, "in_range": 0, "early": 0, "late": 0})
        self.assertEqual([entry["task"] for entry in history["tasks"]], ["A-101", "B-201", "B-202", "C-001"])
        self.assertEqual([step["outcome"] for entry in history["tasks"] for step in entry["estimates"]], [""] * 4)      # all open
        self.assertEqual((history["correction"]["applied"], history["correction"]["factor"]), (False, 1.0))
        lines = data.read_lines(eta.history_file(self.root))
        self.assertEqual(sorted((line["task"], line["status"]) for line in lines),
                         [("A-101", "claimed"), ("B-201", "done"), ("B-202", "failed"), ("C-001", "verified")])     # a `todo` is not written
        done = json.loads((self.swarm / "TASKS.json").read_text(encoding="utf-8"))
        done["tasks"][4].update(status="complete", completed_at=at(-1))
        done["tasks"][4].pop("waiting")
        self.put("TASKS.json", done)
        after = self.snap(now=NOW + timedelta(minutes=2))["eta"]["history"]
        # the owner's order no. 34 (2026-12-10): C-001 was stamped with three ASSUMED minutes for its move (no move is measured
        # in this scratch) - such a figure is no estimate: it is written down, counted as `assumed` and not judged
        self.assertEqual((after["estimates"], after["completed"], after["judged"], after["assumed"]), (4, 1, 0, 1))
        self.assertEqual(after["in_range"] + after["early"] + after["late"], 0)
        moved = {entry["task"]: entry for entry in after["tasks"]}["C-001"]
        self.assertEqual((moved["completed"], moved["title"]), (at(-1), "the work of C-001"))
        self.assertEqual([(step["outcome"], step.get("assumed")) for step in moved["estimates"]], [("", True)])
        self.assertEqual(self.snap(now=NOW + timedelta(minutes=3))["eta"]["history"], after)       # ... and only once


# ============================================================================================== waits, jobs, the history
class WaitsJobsAndTheCorrection(Scratch):
    def test_the_three_waits_are_measured(self):
        waits = self.snap()["eta"]["waits"]
        # v1: 9 verdicts, none failed; v2: B-202 failed, C-001 and X-001 passed - each of v2's counts three times
        self.assertEqual(waits["failed_checks"], {"fails": 3, "verdicts": 18, "share": 0.167})
        self.assertEqual(waits["verdict"]["records"], 9 + 3 * 3)                     # v1's nine waits, v2's three
        self.assertLessEqual(waits["verdict"]["likely_h"], waits["verdict"]["late_h"])
        # timed runs: one hour that ended (400 -> 340 min ago) and the run that is on since 120 min; first event 400 min ago
        self.assertEqual(waits["pc"], {"busy_h": 3.0, "span_h": round(400 / 60, 2), "share": 0.45, "runs": 2, "free_in_h": 3.0,
                                       "busy_at_todays_speed_h": 3.0})      # no speed step has begun: as they were
        self.put("RUNNING.json", None)
        (self.swarm / "RUNNING.json").unlink()
        idle = self.snap()["eta"]["waits"]["pc"]
        self.assertEqual((idle["busy_h"], idle["runs"], idle["free_in_h"]), (1.0, 1, None))

    def test_a_role_that_waits_for_the_pc_starts_its_own_work_when_the_run_is_expected_to_end(self):
        before = self.snap()["eta"]
        beats = json.loads((self.swarm / "HEARTBEAT.json").read_text(encoding="utf-8"))
        beats["BUILDER-A"].update(state="waiting", waits_for="PC", time=at(1))
        self.put("HEARTBEAT.json", beats)
        after = self.snap()["eta"]
        self.assertIsNone(before["by_role"]["BUILDER-A"]["waits_for_pc_h"])
        self.assertEqual(after["by_role"]["BUILDER-A"]["waits_for_pc_h"], 3.0)
        self.assertAlmostEqual(after["by_role"]["BUILDER-A"]["left_likely_h"] - before["by_role"]["BUILDER-A"]["left_likely_h"], 3.0, places=1)
        self.assertEqual(after["by_role"]["BUILDER-B"], before["by_role"]["BUILDER-B"])              # the others as before

    def test_a_running_job_s_range_comes_from_its_own_progress(self):
        state = self.snap()
        (job,) = state["eta"]["jobs"].values()
        left = 7200 * (51 - 12) / 12                                                 # 12 of 51 rows in two hours
        self.assertEqual(job["likely"], (NOW + timedelta(seconds=left)).isoformat())
        self.assertEqual(job["late"], "")                                            # no job record yet: no late end is invented
        self.assertIn("its own progress: 12 of 51 rows in 2.0 h", job["basis"])
        self.assertIn("no late end yet", job["basis"])

    def test_the_late_end_of_a_job_comes_from_v2_s_own_ended_jobs_or_from_v1_s_scatter(self):
        ended = [{"time": at(300 - n), "event": "job_end", "job": f"j{n}", "seconds": seconds, "expect_s": 100}
                 for n, seconds in enumerate((50, 80, 100, 100, 120, 150, 200, 400))]
        ended.append({"time": at(200), "event": "job_end", "job": "ended", "seconds": 5, "expect_s": 100, "text": "ended on request: x"})
        self.assertEqual(eta.job_ratios(ended), [0.5, 0.8, 1.0, 1.0, 1.2, 1.5, 2.0, 4.0])      # the one that was ended is no record
        scatter = eta.job_scatter(self.root, ended)
        self.assertEqual((scatter["ratio_likely"], scatter["late_factor"]), (1.2, round(2.0 / 1.2, 3)))
        self.assertIn("8 ended jobs of v2", scatter["from"])
        no_line = {"job": "x", "running_s": 60.0, "expect_s": 100, "progress": None}
        given = eta.job_eta(no_line, NOW, scatter)                                   # no PROGRESS line: expected x 1.2, 60 s used
        self.assertEqual(given["likely"], (NOW + timedelta(seconds=60)).isoformat())
        self.assertEqual(given["late"], (NOW + timedelta(seconds=60 * round(2.0 / 1.2, 3))).replace(microsecond=0).isoformat())
        past = eta.job_eta(dict(no_line, running_s=500.0), NOW, scatter)
        self.assertIn("it is past that", past["basis"])
        self.assertEqual(eta.job_eta({"job": "x", "running_s": 5.0}, NOW, scatter)["likely"], "")
        # v1's scatter: a job that ran five times strayed up to twice its median; a job that ran once says nothing
        rows = [["b332_green_1", 10.0], ["b332_green_2", 10.0], ["b332_green_3", 12.0], ["b332_green_4", 20.0], ["b332_green_5", 9.0],
                ["k501_all", 9000.0], ["tiny_1", 1.0], ["tiny_2", 1.0], ["tiny_3", 3.0]]
        self.assertEqual(eta.v1_job_scatter_of(rows), {"late_factor": 1.2, "jobs": 5, "groups": 1})

    def test_v1_s_job_records_are_read_once_from_named_folders_and_kept_in_the_own_folder(self):
        folder = self.root / "v1_tmp" / "builder-c" / "jobs"
        for number, seconds in enumerate((30.0, 30.0, 33.0, 45.0, 60.0), 1):
            job = folder / f"B-1_suite_{number}_2026"
            job.mkdir(parents=True)
            (job / "job.json").write_text(json.dumps({"name": f"suite_{number}", "seconds": seconds, "limit_s": 900, "why": "ended by itself"}), encoding="utf-8")
        stopped = folder / "B-1_suite_6_2026"
        stopped.mkdir()
        (stopped / "job.json").write_text(json.dumps({"name": "suite_6", "seconds": 900.0, "why": "time limit 900 s"}), encoding="utf-8")
        with mock.patch.object(eta, "V1_JOB_FOLDERS", (folder, self.root / "v1_tmp" / "nobody" / "jobs")):
            self.assertEqual(eta.job_scatter(self.root, [])["late_factor"], None)
            scatter = eta.warm_v1_jobs(self.root)
            # five runs with a median of 33 s; four of five strayed no further than 45 / 33; the stopped one is no record
            self.assertEqual((scatter["late_factor"], scatter["jobs"], scatter["groups"]), (1.364, 5, 1))
            with mock.patch.object(eta, "read_v1_jobs", side_effect=AssertionError("read a second time")):
                self.assertEqual(eta.warm_v1_jobs(self.root), scatter)
            found = eta.job_scatter(self.root, [])
        self.assertEqual(found["late_factor"], 1.364)
        self.assertIn("the scatter of 5 runs of 1 repeated jobs of v1", found["from"])
        self.assertTrue((data.own_folder(self.root) / "v1_job_scatter.json").is_file())

    def test_the_method_is_corrected_from_its_own_history(self):
        self.assertEqual(eta.correction([1.5, 2.0, 2.5])["applied"], False)          # three judged: not yet
        four = eta.correction([1.0, 1.5, 2.0, 2.5])
        self.assertEqual((four["applied"], four["factor"], four["judged"]), (True, 2.0, 4))
        self.assertIn("corrected: work still to do x 2.00", four["said"])
        self.assertEqual((eta.correction([9.0] * 5)["factor"], eta.correction([0.1] * 5)["factor"]), (3.0, 0.5))      # never beyond its limits
        before = {entry["id"]: entry for entry in self.snap(remember=False)["eta"]["tasks"]}
        lines = []
        for number in range(4):                                                      # four tasks in work took twice their likely time
            lines.append({"event": "estimate", "task": f"Z-00{number}", "status": "claimed", "at": at(600),
                          "likely": at(480), "late": at(420), "basis": "x"})
            lines.append({"event": "completed", "task": f"Z-00{number}", "at": at(360)})
        history = eta.history_file(self.root)
        history.parent.mkdir(parents=True)
        history.write_text("\n".join(json.dumps(line) for line in lines) + "\n", encoding="utf-8")
        state = self.snap(remember=False)["eta"]
        self.assertEqual((state["history"]["judged"], state["history"]["late"]), (4, 4))
        self.assertEqual((state["history"]["correction"]["applied"], state["history"]["correction"]["factor"]), (True, 2.0))
        after = {entry["id"]: entry for entry in state["tasks"]}
        self.assertIn("corrected x 2.00", after["A-102"]["basis"])                   # work still to do: twice as long
        self.assertAlmostEqual(after["A-102"]["left_likely_h"], 2 * before["A-102"]["left_likely_h"], delta=0.02)
        self.assertEqual(after["B-201"]["left_likely_h"], before["B-201"]["left_likely_h"])        # a wait is no work: as it was
        self.assertIn("corrected: work still to do x 2.00", " ".join(state["notes"]))


# ============================================================================================== the PC's speed
class ThePcsSpeed(Scratch):
    """C-728 (D-074) - the owner made the PC about 1.3 times as fast on 2026-12-08 14:32: a recorded MACHINE time that
    ended before a speed step is read at today's speed, a builder's own time and a job's own PROGRESS rate are not.
    The scratch swarm lives on 2026-12-07 (before the real step), so the tests put a step of their own 100 minutes
    before NOW: the timed run of 400 - 340 minutes ago ended before it, the run that is on since 120 straddles it."""

    STEP = (at(100), 1.3, "the test's step: turbo on")

    def jobs_on_both_sides(self) -> list:
        return [{"time": at(200), "event": "job_end", "job": "before", "seconds": 130, "expect_s": 100},
                {"time": at(100), "event": "job_end", "job": "at_the_minute", "seconds": 100, "expect_s": 100},
                {"time": at(50), "event": "job_end", "job": "after", "seconds": 100, "expect_s": 100},
                {"time": at(250), "event": "job_end", "job": "ended", "seconds": 5, "expect_s": 100, "text": "ended on request: x"}]

    def test_the_table_has_the_step_of_d_074(self):
        since, factor, source = eta.SPEED_STEPS[0]
        self.assertEqual((since, factor), ("2026-12-08T14:32:00+05:30", 1.3))
        self.assertIn("D-074", source)
        self.assertIsNone(eta.speed_in_force(datetime(2026, 12, 8, 14, 31, 59, tzinfo=ZONE)))
        in_force = eta.speed_in_force(datetime(2026, 12, 8, 14, 32, 0, tzinfo=ZONE))
        self.assertEqual((in_force["since"], in_force["factor"], in_force["steps"]), ("2026-12-08T14:32:00+05:30", 1.3, 1))
        self.assertIsNone(eta.speed_in_force(None))
        # the scratch swarm's own day lies before it: nothing of this is in force there
        state = self.snap()
        self.assertIsNone(state["eta"]["speed"])
        self.assertFalse(any("The PC's speed" in note for note in state["notes"]))

    def test_a_machine_time_that_ended_before_a_step_is_read_at_todays_speed(self):
        with mock.patch.object(eta, "SPEED_STEPS", (self.STEP,)):
            self.assertEqual(eta.speed_since(at(200), NOW), 1.3)
            self.assertEqual(eta.speed_since(at(100), NOW), 1.0)                     # it ended at the step's minute: after it
            self.assertEqual(eta.speed_since(at(50), NOW), 1.0)
            self.assertEqual(eta.speed_since("no time at all", NOW), 1.0)
            self.assertEqual(eta.speed_since(at(200), None), 1.0)                    # nobody asked for a speed
            self.assertEqual(eta.speed_since(at(200), NOW - timedelta(minutes=150)), 1.0)    # a reading before the step
            self.assertAlmostEqual(eta.at_todays_speed(130.0, at(200), NOW), 100.0)
            self.assertEqual(eta.at_todays_speed(130.0, at(50), NOW), 130.0)
        two = (self.STEP, (at(60), 2.0, "a second change of the setting"))
        with mock.patch.object(eta, "SPEED_STEPS", two):
            self.assertAlmostEqual(eta.speed_since(at(200), NOW), 2.6)               # both lie between its end and now
            self.assertEqual(eta.speed_since(at(80), NOW), 2.0)
            self.assertEqual(eta.speed_since(at(10), NOW), 1.0)
            self.assertEqual((eta.speed_in_force(NOW)["factor"], eta.speed_in_force(NOW)["steps"]), (2.0, 2))
            self.assertEqual(eta.speed_in_force(NOW - timedelta(minutes=70))["factor"], 1.3)

    def test_the_ratio_of_the_ended_jobs_on_both_sides_of_the_step(self):
        ended = self.jobs_on_both_sides()
        with mock.patch.object(eta, "SPEED_STEPS", (self.STEP,)):
            self.assertEqual(eta.job_ratios(ended), [1.3, 1.0, 1.0])                 # as recorded: the one that was ended is none
            today = eta.job_ratios(ended, NOW)
            self.assertEqual([round(value, 9) for value in today], [1.0, 1.0, 1.0])  # 130 s then is 100 s on today's PC
            self.assertEqual(eta.job_ratios(ended, NOW - timedelta(minutes=150)), [1.3, 1.0, 1.0])
            # eight jobs that all kept 1.3 times their expected time before the step, none after: a running job without
            # a PROGRESS line gets its starter's time as it stands - not x 1.3, which is what the old PC would take
            old = [{"time": at(300 - n), "event": "job_end", "job": f"j{n}", "seconds": 130, "expect_s": 100} for n in range(8)]
            as_recorded, read_today = eta.job_scatter(self.root, old), eta.job_scatter(self.root, old, NOW)
            self.assertEqual((as_recorded["ratio_likely"], read_today["ratio_likely"]), (1.3, 1.0))
            self.assertNotIn("speed step", as_recorded["from"])
            self.assertIn("8 of them ended before the PC's speed step and are read at today's speed", read_today["from"])
            no_line = {"job": "x", "running_s": 60.0, "expect_s": 100, "progress": None}
            self.assertEqual(eta.job_eta(no_line, NOW, read_today)["likely"], (NOW + timedelta(seconds=40)).isoformat())
            self.assertEqual(eta.job_eta(no_line, NOW, as_recorded)["likely"], (NOW + timedelta(seconds=70)).isoformat())
            # a job's own PROGRESS rate measures itself: no step touches it
            (job,) = self.snap()["eta"]["jobs"].values()
            self.assertEqual(job["likely"], (NOW + timedelta(seconds=7200 * (51 - 12) / 12)).isoformat())

    def test_the_page_says_which_step_is_in_force_and_the_timed_runs_at_todays_speed(self):
        before = self.snap()["eta"]
        with mock.patch.object(eta, "SPEED_STEPS", (self.STEP,)):
            state = self.snap()
        speed, pc = state["eta"]["speed"], state["eta"]["waits"]["pc"]
        self.assertEqual((speed["since"], speed["factor"], speed["source"]), (at(100), 1.3, "the test's step: turbo on"))
        # the fact stays the fact - one hour that ended, two that are on -, and beside it what the ended run takes today
        self.assertEqual((pc["busy_h"], pc["share"], pc["runs"]), (3.0, 0.45, 2))
        self.assertEqual(pc["busy_at_todays_speed_h"], round(1.0 / 1.3 + 2.0, 2))
        (note,) = [line for line in state["notes"] if line.startswith("The PC's speed")]
        self.assertIn(f"since {at(100)[:16].replace('T', ' ')} it is 1.3 times as fast as before (the test's step: turbo on)", note)
        self.assertIn("take 2.77 h where they had the PC for 3.0 h", note)
        self.assertIn("The task records (a builder's own time) and a job's own PROGRESS rate are not read so", note)
        # no task's range and no role's end moves with the step: they are a builder's time
        self.assertEqual(state["eta"]["tasks"], before["tasks"])
        self.assertEqual(state["eta"]["by_role"], before["by_role"])
        self.assertEqual(state["eta"]["finish"], before["finish"])


# ============================================================================================== the pictures (C-733)
class ThePictures(Scratch):
    """The owner's order no. 20 (task C-733): the overview, the benchmark and the ETAs as pictures at a glance. ONE
    SOURCE - `charts` of a reading holds the series of every picture, and each is held here against the numbers its
    TABLE shows in the same reading; the page draws from the series and folds the tables under the charts."""

    SERIES = ["days", "estimates", "feature_tests", "features", "going", "overall", "pairs", "phases", "quick", "roles", "routed", "rows",
              "waits"]                                                 # (`pairs`: a night's sides in the runner roots, order no. 31)

    def state(self, **more) -> dict:
        state = self.snap(**more)
        self.assertEqual(sorted(state["charts"]), self.SERIES)
        return state

    def progress(self, **changes) -> None:
        progress = json.loads((self.swarm / "PROGRESS.json").read_text(encoding="utf-8"))
        progress.update(changes)
        self.put("PROGRESS.json", progress)

    def test_the_ring_is_the_overall_percent_with_the_finish_range(self):
        state = self.state()
        ring, overview = state["charts"]["overall"], state["overview"]
        self.assertEqual((ring["percent"], ring["percent_tasks"], ring["items_done"], ring["items_total"]), (12.5, 20.8, 1, 4))
        self.assertEqual((ring["percent"], ring["percent_tasks"], ring["items_done"], ring["items_total"]),
                         (overview["overall_percent"], overview["overall_percent_tasks"], overview["items_done"], overview["items_total"]))
        finish = overview["finish"]
        self.assertTrue(finish["likely"] and finish["late"])
        self.assertEqual((ring["likely"], ring["late"], ring["planned_end"], ring["open_tasks"]),
                         (finish["likely"], finish["late"], finish["planned_end"], finish["open_tasks"]))
        self.assertIs(ring["in_time"], True)                                  # the late end lies before the planned end
        self.progress(planned_end=NOW.isoformat())                            # the plan ends NOW: whatever is open ends later
        late = self.state()["charts"]["overall"]
        self.assertEqual((late["planned_end"], late["in_time"]), (NOW.isoformat(), False))

    def test_the_radar_has_the_features_with_their_items_done_and_in_work(self):
        state = self.state()
        radar = {entry["id"]: entry for entry in state["charts"]["features"]}
        phases = {phase["id"]: phase for phase in state["overview"]["phases"]}
        self.assertEqual(sorted(radar), ["F1", "F2"])                         # the features alone: SETUP is a phase and no feature
        for name, entry in radar.items():
            self.assertEqual((entry["items_done"], entry["items_total"], entry["percent"], entry["percent_tasks"], entry["name"]),
                             (phases[name]["items_done"], phases[name]["items_total"], phases[name]["percent"], phases[name]["percent_tasks"],
                              phases[name]["name"]))
            self.assertEqual(entry["in_work"], sum(1 for item in phases[name]["items"] if item["state"] in ("doing", "failed")))
        self.assertEqual((radar["F1"]["in_work"], radar["F1"]["done_share"], radar["F1"]["reached_share"]), (1, 0.0, 0.5))     # F1-1 in work, F1-2 to do
        self.assertEqual((radar["F2"]["in_work"], radar["F2"]["done_share"], radar["F2"]["reached_share"]), (1, 0.0, 1.0))     # its one item is under repair
        self.assertEqual([entry["weakest"] for entry in radar.values()], [False, False])       # both have nothing done: none is THE weak one
        self.assertEqual([(entry["id"], entry["percent"], entry["items_done"], entry["items_total"]) for entry in state["charts"]["phases"]],
                         [("SETUP", 100.0, 1, 1)])                            # the phases that are no feature: bars beside the radar
        progress = json.loads((self.swarm / "PROGRESS.json").read_text(encoding="utf-8"))
        progress["phases"][0].update(items_done=1, percent=50.0)
        progress["phases"][0]["items"][0]["state"] = "done"
        self.put("PROGRESS.json", progress)
        radar = {entry["id"]: entry for entry in self.state()["charts"]["features"]}
        self.assertEqual((radar["F1"]["done_share"], radar["F1"]["in_work"], radar["F1"]["reached_share"]), (0.5, 0, 0.5))
        self.assertEqual((radar["F1"]["weakest"], radar["F2"]["weakest"]), (False, True))      # the weak feature is marked

    def test_the_five_days_are_one_bar_with_todays_mark_and_the_finish_band(self):
        state = self.state()
        bar, timeline, finish = state["charts"]["days"], state["overview"]["timeline"], state["overview"]["finish"]
        self.assertEqual((bar["started"], bar["planned_end"], bar["end"]),
                         (timeline["started"], timeline["planned_end"], timeline["planned_end"]))      # the finish lies inside the plan: the bar is the plan
        self.assertEqual((bar["now_fraction"], bar["planned_fraction"]), (round(timeline["now_fraction"], 4), 1.0))
        self.assertTrue(bar["now_fraction"] < bar["likely_fraction"] <= bar["late_fraction"] < 1.0, bar)
        self.assertEqual([(day["day"], day["date"], day["plan"], day["today"]) for day in bar["days"]],
                         [(day["day"], day["date"], day["plan"], day["today"]) for day in timeline["days"]])
        self.assertEqual([day["today"] for day in bar["days"]], [False, True, False])
        first, today, last = bar["days"]
        self.assertEqual((first["from"], first["to"], today["to"]), (0.0, today["from"], last["from"]))      # from the start on, each day up to the next
        self.assertTrue(today["from"] < bar["now_fraction"] < today["to"])    # now stands in today's piece
        self.assertAlmostEqual(today["to"] - today["from"], last["to"] - last["from"], places=3)       # a whole day is as wide as another
        self.progress(planned_end=NOW.isoformat())                            # the finish runs past the plan: the bar runs on to the late end
        state = self.state()
        bar, finish = state["charts"]["days"], state["overview"]["finish"]
        self.assertEqual((bar["end"], bar["late_fraction"]), (finish["late"], 1.0))
        self.assertEqual(bar["now_fraction"], bar["planned_fraction"])        # (the plan ends now)
        self.assertTrue(0.0 < bar["planned_fraction"] < bar["likely_fraction"] <= 1.0, bar)
        self.progress(started="", planned_end="")                             # no plan: no bar, and nothing breaks
        self.assertEqual((self.state()["charts"]["days"]["now_fraction"], self.state()["charts"]["days"]["days"]), (None, []))

    def test_a_bar_a_role_is_its_work_left_and_a_waiting_role_says_the_one_word_why(self):
        state = self.state()
        bars = {entry["role"]: entry for entry in state["charts"]["roles"]}
        self.assertEqual(list(bars), list(data.ROLES))
        by_role = state["eta"]["by_role"]
        self.assertEqual(sorted(by_role), ["BUILDER-A", "BUILDER-B", "BUILDER-C"])
        for role, left in by_role.items():
            self.assertEqual((bars[role]["open"], bars[role]["likely_h"], bars[role]["late_h"], bars[role]["likely"], bars[role]["late"]),
                             (left["open"], left["left_likely_h"], left["left_late_h"], left["likely"], left["late"]))
        beats = {entry["role"]: entry for entry in state["live"]["roles"]}
        self.assertEqual((bars["BUILDER-B"]["state"], bars["BUILDER-B"]["why"]), ("waiting", "STAMP"))      # the role that waits, and the ONE word why
        self.assertEqual(bars["BUILDER-B"]["why"], beats["BUILDER-B"]["waits_for"])
        self.assertEqual((bars["BUILDER-A"]["state"], bars["BUILDER-A"]["why"]), ("silent", ""))            # no heartbeat for 16 minutes
        self.assertEqual((bars["BUILDER-C"]["state"], bars["CHECKER"]["state"]), ("stopped", "working"))
        self.assertEqual((bars["COORDINATOR"]["open"], bars["COORDINATOR"]["likely_h"], bars["COORDINATOR"]["late_h"]), (0, None, None))   # nothing open
        self.assertEqual((bars["CHECKER-2"]["open"], bars["CHECKER-2"]["state"]), (0, "no heartbeat yet"))

    def test_the_dots_are_the_judged_estimates_against_the_time_it_really_took(self):
        dots = self.state()["charts"]["estimates"]
        self.assertEqual((dots["points"], dots["estimates"], dots["judged"]), ([], 4, 0))      # four estimates written down, none judged: no dot
        done = json.loads((self.swarm / "TASKS.json").read_text(encoding="utf-8"))
        done["tasks"][4].update(status="complete", completed_at=at(-1))        # C-001 is complete a minute on
        done["tasks"][4].pop("waiting")
        self.put("TASKS.json", done)
        state = self.state(now=NOW + timedelta(minutes=2))
        dots, history = state["charts"]["estimates"], state["eta"]["history"]
        self.assertEqual((dots["estimates"], dots["judged"], dots["in_range"], dots["early"], dots["late"]),
                         (history["estimates"], history["judged"], history["in_range"], history["early"], history["late"]))
        self.assertEqual((dots["corrected"], dots["factor"]), (history["correction"]["applied"], history["correction"]["factor"]))
        self.assertEqual(len(dots["points"]), history["judged"])              # a dot a judged estimate
        # C-001 was stamped with the ASSUMED three minutes for its move (no move is measured in this scratch): that figure
        # is no estimate - it is not judged and is no dot (the owner's order no. 34: 83 of them stood as a line at `0 time`)
        self.assertEqual((dots["points"], dots["assumed"], history["assumed"], history["judged"]), ([], 1, 1, 0))
        self.assertTrue({entry["task"]: entry for entry in history["tasks"]}["C-001"]["estimates"][-1]["assumed"])

    def test_the_three_waits_are_the_measured_ones(self):
        state = self.state()
        figures, waits = state["charts"]["waits"], state["eta"]["waits"]
        self.assertEqual((figures["verdict_likely_h"], figures["verdict_late_h"], figures["verdict_records"]),
                         (waits["verdict"]["likely_h"], waits["verdict"]["late_h"], waits["verdict"]["records"]))
        self.assertEqual((figures["failed_share"], figures["fails"], figures["verdicts"]),
                         (waits["failed_checks"]["share"], waits["failed_checks"]["fails"], waits["failed_checks"]["verdicts"]))
        self.assertEqual((figures["pc_share"], figures["pc_busy_h"], figures["pc_span_h"], figures["pc_runs"], figures["pc_free_in_h"]),
                         (waits["pc"]["share"], waits["pc"]["busy_h"], waits["pc"]["span_h"], waits["pc"]["runs"], waits["pc"]["free_in_h"]))
        self.assertGreater(figures["verdicts"], 0)

    def test_the_pie_counts_the_rows_of_the_table_and_names_the_ones_below_the_floor(self):
        empty = self.state()["charts"]["rows"]
        self.assertEqual(empty, {"floor": False, "total": 0, "counts": {name: 0 for name in data.ROW_CLASSES}, "below_rows": [], "score_fell": 0})
        self.results()
        state = self.state()
        pie, table = state["charts"]["rows"], state["benchmark"]["rows"]
        self.assertEqual((pie["floor"], pie["total"], sum(pie["counts"].values())), (True, len(table), len(table)))      # every row in one slice
        self.assertEqual(pie["counts"], {"below": 1, "above": 0, "same": 1, "no board": 0, "not compared": 0, "not run": 1})
        self.assertEqual(pie["below_rows"], [row["row"] for row in table if row["below"]])
        self.assertEqual(pie["below_rows"], ["esc_rev1.place"])               # a DRC error more than the floor: the table's red row
        self.assertEqual({row["row"]: data.row_class(row) for row in table},
                         {"esc_rev1.place": "below", "pw_test1.route": "same", "video_4layer.route": "not run"})
        self.results(below=["pw_test1.route"], not_compared=(), above=["esc_rev1.place"])       # the comparison's own verdicts
        pie = self.state()["charts"]["rows"]
        self.assertEqual((pie["counts"]["below"], pie["counts"]["above"], pie["counts"]["not run"], pie["below_rows"]), (1, 1, 1, ["pw_test1.route"]))
        self.results(not_compared=("pw_test1.route",))                        # left not compared and no worse by the page's own rule
        self.assertEqual(self.state()["charts"]["rows"]["counts"], {"below": 0, "above": 0, "same": 1, "no board": 0, "not compared": 1, "not run": 1})
        floor = json.loads((self.root / "results" / "floor.json").read_text(encoding="utf-8"))
        nothing = {"routed_pct": None, "drc_errors": None, "hard_breaks": None, "score": None, "result": False}
        floor["rows"]["launch.place"] = dict(nothing, why="no board (exit code 5)")
        (self.root / "results" / "floor.json").write_text(json.dumps(floor), encoding="utf-8")
        with open(self.root / "results" / "history.jsonl", "a", encoding="utf-8") as handle:       # neither v1.0.0 nor this run left a board
            handle.write(json.dumps({"time": at(50), "label": "the pair", "set": "pair", "engine": "def", "below_floor": [],
                                     "rows": {"launch.place": nothing}}) + "\n")
        state = self.state()
        self.assertEqual(state["charts"]["rows"]["counts"], {"below": 0, "above": 0, "same": 1, "no board": 1, "not compared": 1, "not run": 1})
        self.assertEqual([entry for entry in state["alerts"] if entry["kind"] == "below_floor"], [])       # (and no alert: the table calls none below)

    def test_routed_percent_row_by_row_is_the_tables_sorted_by_the_floors(self):
        self.assertEqual(self.state()["charts"]["routed"], [])
        self.results()
        state = self.state()
        marks, table = state["charts"]["routed"], {row["row"]: row for row in state["benchmark"]["rows"]}
        self.assertEqual([(mark["row"], mark["floor"], mark["now"], mark["class"]) for mark in marks],
                         [("pw_test1.route", 100.0, 100.0, "same"), ("video_4layer.route", 99.0, None, "not run"),
                          ("esc_rev1.place", 97.0, 97.5, "below")])           # v1.0.0 against now, the floor's highest first
        for mark in marks:
            row = table[mark["row"]]
            self.assertEqual((mark["floor"], mark["now"], mark["why"]), (row["floor"]["routed_pct"], (row["latest"] or {}).get("routed_pct"), row["why"]))
        self.assertIn("DRC errors: 3 against 2 of the floor", marks[2]["why"])    # why the red mark is red

    def test_the_quick_set_is_a_stacked_column_a_comparison(self):
        self.assertEqual(self.state()["charts"]["quick"], [])
        self.results(below=["pw_test1.route"], not_compared=(), above=["esc_rev1.place"])
        state = self.state()
        columns, lines = state["charts"]["quick"], state["benchmark"]["quick"]
        self.assertEqual([(column["label"], column["time"], column["rows"], column["score"]) for column in columns],
                         [(line["label"], line["time"], line["rows"], line["score"]) for line in lines])
        self.assertEqual([column["label"] for column in columns], ["quick 1", "quick 2"])       # over time: the oldest first
        self.assertEqual([(column["same"], column["above"], column["below"], column["not_compared"]) for column in columns], [(2, 0, 0, 0), (0, 1, 1, 0)])
        self.assertEqual([(line["below_floor"], line["above_floor"], line["not_compared"]) for line in lines], [(0, 0, 0), (1, 1, 0)])
        self.results()                                                        # the newest comparison left a row not compared
        columns = self.state()["charts"]["quick"]
        self.assertEqual([(column["same"], column["above"], column["below"], column["not_compared"]) for column in columns], [(2, 0, 0, 0), (1, 0, 0, 1)])
        for column in columns:
            self.assertEqual(column["same"] + column["above"] + column["below"] + column["not_compared"], column["rows"])

    def test_the_feature_tests_are_bars_of_scenes_as_expected_and_not(self):
        self.assertEqual(self.state()["charts"]["feature_tests"], "not yet")
        self.results()
        state = self.state()
        bars, table = state["charts"]["feature_tests"], state["benchmark"]["features"]
        self.assertEqual((bars["run"], bars["written"], bars["ok"]), (table["run"], table["written"], table["ok"]))
        self.assertEqual([(bar["feature"], bar["state"], bar["scenes"], bar["as_expected"], bar["not_as_expected"], bar["could_not_run"])
                          for bar in bars["features"]], [("F1", "could_not_run", 2, 1, 0, 1), ("F2", "fail", 1, 0, 1, 0)])     # F2 fails: the bad tone
        for bar in bars["features"]:
            shown = table["features"][bar["feature"]]
            self.assertEqual((bar["state"], bar["scenes"], bar["negative_scenes"], bar["enough_scenes"]),
                             (shown["state"], shown["scenes"], shown["negative_scenes"], shown["enough_scenes"]))
            self.assertEqual((bar["as_expected"], bar["not_as_expected"], bar["could_not_run"]),
                             tuple(sum(1 for test in shown["tests"] if test["pass"] is verdict) for verdict in (True, False, None)))

    def test_a_run_that_is_going_is_a_ring_of_rows_ended_and_a_column_a_row(self):
        self.assertIsNone(self.state()["charts"]["going"])                    # no run is going: no ring
        self.results()
        folder = TheBenchmark.run_folder(self, "quick_7", rows=("pw_test1.route", "esc_rev1.place", "video_4layer.route", "h743_fc.route", "dense.route"))
        TheBenchmark.judged(self, folder, "pw_test1.route", score=80.0, time_s=120.0)
        TheBenchmark.judged(self, folder, "esc_rev1.place", drc_errors=2, hard_rule_breaks=1)       # a hard-rule break more than the floor: below so far
        (folder / "video_4layer.route").mkdir()                               # started, not ended
        (folder / "dense.route").mkdir()
        (folder / "dense.route" / "row.json").write_text("{}", encoding="utf-8")       # ended and left no board to judge
        state = self.state()
        ring, table = state["charts"]["going"], state["benchmark"]["running"]
        self.assertEqual((ring["run"], ring["label"], ring["started"], ring["rows_total"], ring["rows_done"]),
                         (table["run"], table["label"], table["started"], table["rows_total"], table["rows_judged"]))
        self.assertEqual((ring["rows_total"], ring["rows_done"], ring["judged"], ring["no_result"], ring["running"], ring["not_yet"], ring["below"]),
                         (5, 3, 2, 1, 1, 1, 1))
        self.assertEqual([(row["row"], row["state"], row["below"], row["time_s"], row["score"], row["floor_score"]) for row in ring["rows"]],
                         [("pw_test1.route", "judged", False, 120.0, 80.0, 95.0), ("esc_rev1.place", "judged", True, 310.5, 90.0, 71.5),
                          ("video_4layer.route", "running", False, None, None, 88.0), ("h743_fc.route", "not yet", False, None, None, None),
                          ("dense.route", "no result", False, None, None, None)])              # a column a row, in the run's own order
        self.assertEqual([(row["row"], row["state"], row["below"]) for row in ring["rows"]], [(row["row"], row["state"], row["below"]) for row in table["rows"]])

    def test_a_series_that_cannot_be_made_costs_the_pictures_and_not_the_page(self):
        """C-734 (BUILDER-B's reading of C-733): `snapshot` made the series with nothing round the call, so ONE value a
        series does not expect cost the owner the WHOLE page - its tables too. Now such a reading comes with
        `charts: {"error": ...}` and every other part as it is; the page says one line in the pictures' place and opens
        the tables (`!c`)."""
        self.results()
        whole = self.snap(remember=False)
        self.assertEqual(sorted(whole["charts"]), self.SERIES)
        made = data.overview

        def with_a_word_for_a_number(raw, now):
            part = made(raw, now)
            part["phases"][0]["items_total"] = "four"                         # what a table shows as it is, and a series reckons with
            return part

        with mock.patch.object(data, "overview", side_effect=with_a_word_for_a_number):
            state = self.snap(remember=False)
        self.assertEqual(sorted(state["charts"]), ["error"])
        self.assertIn("ValueError", state["charts"]["error"])
        self.assertIn("four", state["charts"]["error"])
        self.assertEqual(state["overview"]["phases"][0]["items_total"], "four")   # the table's part came as it was read
        self.assertEqual(sorted(state), sorted(whole))
        for part in whole:                                                    # ... and every other part is the reading's own
            if part not in ("charts", "overview", "live"):                    # (`live` measures the PC at each reading)
                self.assertEqual(state[part], whole[part], part)
        self.assertEqual(sorted(state["live"]), sorted(whole["live"]))
        self.assertEqual([role["role"] for role in state["live"]["roles"]], [role["role"] for role in whole["live"]["roles"]])
        json.dumps(state)
        with mock.patch.object(data, "charts", side_effect=KeyError("planted")):      # whatever a series trips over
            self.assertEqual(self.snap(remember=False)["charts"], {"error": "KeyError: 'planted'"})

    def test_the_page_draws_every_picture_from_its_series_and_folds_the_tables(self):
        page = server.PAGE.read_text(encoding="utf-8")
        self.assertIn("const charts = failed ? null : (state.charts || null);", page)
        self.assertIn("drawOverview(state.overview, charts);", page)
        self.assertIn("drawBenchmark(state.benchmark, charts); drawEta(state.eta, charts);", page)
        drawn = {"chartOverall": "c.overall", "chartRadar": "c.features", "chartPhases": "c.phases", "chartDays": "c.days, c.overall",
                 "chartRoles": "c.roles", "chartEstimates": "c.estimates", "chartWaits": "c.waits", "chartRows": "c.rows",
                 "chartRouted": "c.routed", "chartQuick": "c.quick", "chartFeatureTests": "c.feature_tests", "chartGoing": "c.going",
                 "chartPairs": "c.pairs"}
        for name, series in drawn.items():                                    # every picture: a function of its own, drawn from its series
            self.assertIn(f"function {name}(", page)
            self.assertIn(f"safe(() => {name}({series}))", page)
        self.assertEqual(sorted(series.split(",")[0][2:] for series in drawn.values()), self.SERIES)       # a picture a series, none left over
        pictures = page.split("THE PICTURES (C-733)")[1].split("function drawOverview")[0]
        self.assertNotIn("<table", pictures)                                  # a picture is no table ...
        for words in ("<svg", "<circle", "<polygon", "<path", "<rect", "<polyline", "<title>"):      # ... it is the page's own SVG, the figures under the pointer
            self.assertIn(words, pictures)
        self.assertGreaterEqual(page.count('<div class="cap">'), 12)          # a line of caption a chart
        folds = re.findall(r'fold\("([a-z-]+)", "[^"]+"', page)
        self.assertEqual(folds, ["overview-phases", "overview-days", "bench-going", "bench-features", "bench-rows", "eta-words", "eta-jobs",
                                 "eta-open", "eta-history", "notes"])         # every table of before: folded under its chart
        self.assertIn('<details class="fold" data-fold="${esc(id)}"${open || openFolds.has(id) ? " open" : ""}>', page)       # closed by default
        self.assertIn("if (part.open) openFolds.add(part.dataset.fold); else openFolds.delete(part.dataset.fold);", page)     # ... and what is opened stays open
        self.assertIn("this picture could not be drawn", page)                # a picture that fails costs nothing else of the page
        self.assertIn("The pictures need the dashboard's newer data", page)   # an older server, without `charts`: said, the tables stand open
        self.assertIn("The pictures could not be made from this reading (${esc(failed)})", page)      # C-734: a reading whose series failed
        self.assertIn("NO_CHARTS = failed ?", page)
        self.assertEqual(re.findall(r"<script[^>]*\bsrc\b", page), [])        # the page's own code: no library

    def test_the_server_hands_the_series_with_every_reading(self):
        self.results()
        live = server.make_server(self.root, port=0)
        thread = threading.Thread(target=live.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
        thread.start()
        try:
            answer = urllib.request.urlopen(f"http://127.0.0.1:{live.server_address[1]}/api/state", timeout=20)
            state = json.loads(answer.read().decode("utf-8"))
        finally:
            live.shutdown()
            live.server_close()
            thread.join(timeout=10)
        self.assertEqual(sorted(state["charts"]), self.SERIES)
        self.assertEqual(state["charts"]["rows"]["below_rows"], ["esc_rev1.place"])
        self.assertEqual(state["charts"]["rows"]["total"], len(state["benchmark"]["rows"]))


# ============================================================================================== the pauses and the PC's off hours
class ThePausesAndTheOffHours(Scratch):
    """C-735 (the owner's word of 2026-12-09, `check what progress we are missing or falsely calculated`): three pauses
    - swarm/STOP.txt stood - took 8.8 hours of one day, the laptop was off inside two of them, and every figure the page
    reckons from the clock counted them as waiting or working time (a wait of 2.3 h read 5.7 h). The owner's pauses
    (EVENTS.jsonl `stop` ... `resume`, as tools/swarm.py `pauses()` reads them) and every gap of more than ten minutes
    without ANY event (the PC was off or asleep) count in no wait, no age and no measured duration."""

    def waiting(self, task_id: str, minutes: float, **more) -> dict:
        return task(task_id, "BUILDER-B", "done", item="F2-1", claimed_at=at(minutes + 200), finished_at=at(minutes),
                    waiting={"for": "CHECKER", "what": "verification", "since": at(minutes)}, **more)

    def plant(self, *more) -> None:
        self.put("TASKS.json", {"schema": 2, "updated": at(5), "tasks": self.tasks + list(more)})

    def events(self, *more, hole=None) -> None:
        """The scratch swarm's event file again, in the order of time: its own lines - but no heartbeat between `hole`
        = (minutes ago, minutes ago): nobody gave a sign of life there - and the lines `more`."""
        lines = []
        for raw in (self.swarm / "EVENTS.jsonl").read_text(encoding="utf-8").splitlines():
            try:
                line = json.loads(raw)
            except ValueError:
                continue
            ago = (NOW - datetime.fromisoformat(line["time"])).total_seconds() / 60.0
            if hole and line["event"] == "heartbeat" and hole[1] < ago < hole[0]:
                continue
            lines.append(line)
        lines = sorted(lines + list(more), key=lambda line: datetime.fromisoformat(line["time"]))
        (self.swarm / "EVENTS.jsonl").write_text("".join(json.dumps(line) + "\n" for line in lines), encoding="utf-8")

    @staticmethod
    def stop(minutes: float) -> dict:
        return {"time": at(minutes), "event": "stop", "role": "COORDINATOR", "text": "the owner's hard pause"}

    @staticmethod
    def resume(minutes: float) -> dict:
        return {"time": at(minutes), "event": "resume", "role": "COORDINATOR"}

    def queue(self) -> dict:
        return {entry["id"]: entry for entry in self.snap()["queue"]}

    def verdict_alerts(self) -> list:
        return [entry["text"] for entry in self.snap()["alerts"] if entry["kind"] == "verdict_wait"]

    def test_a_wait_across_a_pause_counts_only_the_time_outside_it(self):
        judged = self.waiting("V-001", 300, history=[{"event": "done", "time": at(300)}, {"event": "verified pass", "time": at(40)}])
        self.plant(self.waiting("W-200", 200), self.waiting("W-120", 120), judged)
        # by the clock: both wait longer than an hour and a half, and the verdict came after 4 h 20
        seen = self.queue()
        self.assertEqual([(seen[name]["age_said"], seen[name]["level"]) for name in ("W-200", "W-120")],
                         [("3 h 20", "red"), ("2 h 00", "red")])
        self.assertEqual(self.verdict_alerts(), ["V-001 waits 5 h 00 for CHECKER", "W-200 waits 3 h 20 for CHECKER", "W-120 waits 2 h 00 for CHECKER"])
        self.assertIn("longest 4 h 20 (V-001)", self.snap()["verdicts"]["said"])
        self.assertEqual(self.snap()["pauses"], {"today_h": 0.0, "pauses": 0, "off_h": 0.0, "open": False, "said": "", "periods": []})
        # THE OWNER PAUSED for 140 minutes (190 to 50 minutes ago; the roles' PC stayed on): nobody could have given a
        # verdict in them - W-200 has waited 10 + 50 minutes, W-120 the 50 since the pause ended, the verdict took 2 h
        self.events(self.stop(190), self.resume(50))
        seen = self.queue()
        self.assertEqual([(seen[name]["age_said"], seen[name]["level"], seen[name]["age_s"]) for name in ("W-200", "W-120", "B-201")],
                         [("1 h 00", "amber", 3600), ("50 min", "", 3000), ("30 min", "", 1800)])
        self.assertEqual(seen["W-200"]["since"], at(200))                    # (when it began to wait is what it was)
        self.assertEqual(self.verdict_alerts(), ["V-001 waits 2 h 40 for CHECKER"])
        figures = self.snap()["verdicts"]
        self.assertEqual((figures["verdicts"], figures["longest_s"], figures["over_limit"]), (1, 7200, 1))
        self.assertIn("median wait 2 h 00, longest 2 h 00 (V-001), 1 over 1 h 30", figures["said"])
        # ONE line says it
        said = self.snap()["pauses"]
        self.assertEqual((said["today_h"], said["pauses"], said["off_h"], said["open"]), (2.33, 1, 0.0, False))
        self.assertEqual(said["said"], "paused today: 2.3 h (1 pause) - not counted in any wait.")
        self.assertEqual(said["periods"], [{"kind": "pause", "from": at(190), "to": at(50), "hours": 2.33}])

    def test_a_pause_that_stands_ends_now_and_no_working_or_running_time_counts_it(self):
        self.plant(self.waiting("W-200", 200))
        clock = self.snap()
        self.events(self.stop(20))                                           # no `resume`: STOP.txt stands
        state = self.snap()
        self.assertEqual({entry["id"]: entry["age_said"] for entry in state["queue"]}["W-200"], "3 h 00")
        self.assertEqual((state["pauses"]["open"], state["pauses"]["said"]),
                         (True, "paused today: 0.3 h (1 pause, one stands now) - not counted in any wait."))

        def role(snapshot, name):
            return next(entry for entry in snapshot["live"]["roles"] if entry["role"] == name)

        # a role's `working for` and a job's running time leave the pause out; what a pause took of a job's time is no
        # lateness; the timed run the same
        self.assertEqual((role(clock, "BUILDER-A")["state_since_s"], role(state, "BUILDER-A")["state_since_s"]), (5400, 4200))
        self.assertEqual([(job["running_s"], job["late_s"]) for job in clock["live"]["jobs"]], [(7200, 3600)])
        self.assertEqual([(job["running_s"], job["late_s"]) for job in state["live"]["jobs"]], [(6000, 2400)])
        self.assertEqual((clock["live"]["timed_run"]["running_s"], state["live"]["timed_run"]["running_s"]), (7200, 6000))
        # ... a role's HEARTBEAT AGE stays clock time: it says when the role last spoke
        self.assertEqual((role(state, "BUILDER-A")["heartbeat_age_s"], role(state, "BUILDER-A")["silent"]), (960, True))
        # the PC's busy share: the run that is on has had the PC for 100 of its 120 minutes, of 380 minutes that count
        self.assertEqual((clock["eta"]["waits"]["pc"]["busy_h"], clock["eta"]["waits"]["pc"]["span_h"]), (3.0, 6.67))
        self.assertEqual((state["eta"]["waits"]["pc"]["busy_h"], state["eta"]["waits"]["pc"]["span_h"]), (2.67, 6.33))

    def test_a_gap_of_more_than_ten_minutes_without_any_event_is_the_pc_off_or_asleep(self):
        self.plant(self.waiting("W-200", 200))
        self.events(hole=(80, 40))                                           # no event of any role for 40 minutes, and no STOP
        state = self.snap()
        self.assertEqual({entry["id"]: entry["age_said"] for entry in state["queue"]}["W-200"], "2 h 40")
        said = state["pauses"]
        self.assertEqual((said["today_h"], said["pauses"], said["off_h"]), (0.67, 0, 0.67))
        self.assertEqual(said["said"], "no pause today, and 0.7 h more with the PC off or asleep outside any pause - not counted in any "
                                       "wait. The PC was off or asleep (no event of any role for more than 10 minutes): 08:40-09:20.")
        self.assertEqual(said["periods"], [{"kind": "off", "from": at(80), "to": at(40), "hours": 0.67}])
        self.assertTrue(any("count in no measured time" in note for note in state["notes"]), state["notes"])
        # a gap of ten minutes is none
        self.setUp()
        self.plant(self.waiting("W-200", 200))
        self.events(hole=(25, 15))
        self.assertEqual((self.snap()["pauses"]["said"], self.queue()["W-200"]["age_said"]), ("", "3 h 20"))
        # the PC off INSIDE a pause counts once: the pause of 50 minutes holds the gap of 40
        self.setUp()
        self.plant(self.waiting("W-200", 200))
        self.events(self.stop(85), self.resume(35), hole=(80, 40))
        state = self.snap()
        self.assertEqual({entry["id"]: entry["age_said"] for entry in state["queue"]}["W-200"], "2 h 30")
        self.assertEqual((state["pauses"]["today_h"], state["pauses"]["pauses"], state["pauses"]["off_h"]), (0.83, 1, 0.67))
        self.assertEqual(state["pauses"]["said"], "paused today: 0.8 h (1 pause) - not counted in any wait. The PC was off or asleep "
                                                  "(no event of any role for more than 10 minutes): 08:40-09:20.")
        # the time since the LAST event is no gap (the page is read: the PC is on), and an event after `now` is not read
        quiet = data.quiet_times([{"time": at(300), "event": "heartbeat"}, {"time": at(295), "event": "heartbeat"},
                                  {"time": at(-30), "event": "stop"}], NOW)
        self.assertEqual(quiet, {"pauses": [], "off": [], "all": [], "open": False})

    def test_an_estimate_that_was_late_only_by_a_pause_is_in_range_once_the_pause_is_out(self):
        # X-001 was estimated 300 minutes ago to end 200 (likely) to 150 (late) minutes ago and ended 100 minutes ago:
        # late, by the clock
        history = data.own_folder(self.root) / "eta_history.jsonl"
        history.parent.mkdir(parents=True)
        history.write_text(json.dumps({"event": "estimate", "task": "X-001", "status": "claimed", "at": at(300), "kind": "tool",
                                       "size": "S", "likely": at(200), "late": at(150), "basis": "planted"}) + "\n"
                           + json.dumps({"event": "completed", "task": "X-001", "at": at(100)}) + "\n", encoding="utf-8")
        before = self.snap(remember=False)
        past = before["eta"]["history"]
        self.assertEqual((past["judged"], past["late"], past["in_range"]), (1, 1, 0))
        self.assertEqual(past["tasks"][0]["estimates"], [{"status": "claimed", "at": at(300), "likely": at(200), "late": at(150),
                                                          "outcome": "late", "basis": "planted"}])
        self.assertEqual(before["charts"]["estimates"]["points"][0]["real_h"], 3.333)
        # ... but the owner had paused for 80 of those 200 minutes: it took 120 minutes of time that counts - inside the
        # range of 100 to 150. It is judged again, the dot of the picture moves with it, and the ratio the method is
        # corrected by is the time it really took over the time its likely end allowed
        self.events(self.stop(250), self.resume(170))
        after = self.snap(remember=False)
        past = after["eta"]["history"]
        self.assertEqual((past["judged"], past["late"], past["in_range"]), (1, 0, 1))
        self.assertEqual(past["tasks"][0]["estimates"], [{"status": "claimed", "at": at(300), "likely": at(200), "late": at(150),
                                                          "outcome": "in range", "basis": "planted", "paused_s": 4800,
                                                          "counted_s": 7200}])
        point = after["charts"]["estimates"]["points"][0]
        self.assertEqual((point["outcome"], point["estimated_h"], point["late_h"], point["real_h"]), ("in range", 1.667, 2.5, 2.0))
        quiet = data.quiet_times(data.load(self.root)["events"], NOW)["all"]
        self.assertEqual(quiet, [(data.parse_time(at(250)), data.parse_time(at(170)))])
        self.assertEqual(eta.read_history(self.root, quiet=quiet)["correction"]["judged"], 1)
        self.assertEqual(eta.read_history(self.root)["late"], 1)                # (asked without them: the clock's judgement)

    def test_a_task_s_measured_work_and_wait_and_a_job_s_time_leave_the_pause_out(self):
        quiet = [(data.parse_time(at(250)), data.parse_time(at(150)))]          # 100 minutes
        done = task("T-001", "BUILDER-A", "complete", claimed_at=at(300), finished_at=at(100),
                    verified={"result": "pass", "by": "CHECKER", "time": at(40)}, verifications=[{"result": "pass", "by": "CHECKER", "time": at(40)}])
        self.assertEqual([(record["work_h"], record["wait_h"]) for record in eta.v2_records([done])], [(3.3333, 1.0)])
        self.assertEqual([(record["work_h"], record["wait_h"]) for record in eta.v2_records([done], quiet)], [(1.6667, 1.0)])
        # what is left of a task in work asks only the records longer than the time it has USED - without the pause
        claimed = task("T-002", "BUILDER-A", "claimed", claimed_at=at(100))
        short = [(data.parse_time(at(90)), data.parse_time(at(50)))]            # 40 of its 100 minutes
        self.assertIn("; 1.7 h used", eta.left_of(claimed, eta.v1_records(), NOW)[1])
        self.assertIn("; 1.0 h used", eta.left_of(claimed, eta.v1_records(), NOW, short)[1])
        # a job that ran across the pause: two hours by its record, one hour of them counts - it kept its expected hour
        ended = [{"time": at(120), "event": "job_end", "seconds": 7200, "expect_s": 3600}]
        self.assertEqual((eta.job_ratios(ended), eta.job_ratios(ended, quiet=[(data.parse_time(at(220)), data.parse_time(at(160)))])),
                         ([2.0], [1.0]))
        # the arithmetic itself: what of the quiet times lies between two moments is taken out, once
        self.assertEqual([data.seconds_between(at(300), NOW, quiet), data.seconds_between(at(200), NOW, quiet),
                          data.seconds_between(at(100), NOW, quiet), data.seconds_between(at(300), NOW), data.seconds_between("no time", NOW, quiet)],
                         [12000.0, 9000.0, 6000.0, 18000.0, None])

    def test_a_pause_moves_the_plans_end_and_the_deadline_of_every_estimate_it_lies_in(self):
        """The owner's order no. 33 (2026-12-10): `the actual deadline should shift also`. The plan's end is said MOVED by
        the hours that count in no time and `later than planned` is held against the moved end; the history counts the
        estimates a pause lies in - late only by the clock (not marked late) and late in working hours all the same."""
        events = [json.loads(line) for line in (self.swarm / "EVENTS.jsonl").read_text(encoding="utf-8").splitlines()
                  if line.strip().endswith("}")]
        events += [{"time": at(300), "event": "stop", "role": "COORDINATOR"}, {"time": at(120), "event": "resume", "role": "COORDINATOR"}]
        (self.swarm / "EVENTS.jsonl").write_text(
            "".join(json.dumps(line) + "\n" for line in sorted(events, key=lambda line: line["time"])), encoding="utf-8")
        state = self.snap(remember=False)
        finish = state["overview"]["finish"]
        self.assertEqual(finish["paused_h"], 3.0)                                               # three hours stood still
        self.assertEqual(data.parse_time(finish["planned_end_moved"]) - data.parse_time(finish["planned_end"]), timedelta(hours=3))
        self.assertEqual(finish["planned_end"], "2026-12-11T23:59:00+05:30")                    # the plan's own word is kept
        self.assertEqual((state["charts"]["overall"]["planned_end_moved"], state["overview"]["timeline"]["planned_end_moved"]),
                         (finish["planned_end_moved"], finish["planned_end_moved"]))
        self.assertEqual((state["charts"]["days"]["paused_h"], state["charts"]["overall"]["paused_h"]), (3.0, 3.0))
        quiet = [(NOW - timedelta(minutes=300), NOW - timedelta(minutes=120))]
        history = data.own_folder(self.root) / "eta_history.jsonl"
        history.parent.mkdir(parents=True, exist_ok=True)
        lines = [{"event": "estimate", "task": "P-001", "status": "claimed", "at": at(400), "likely": at(330), "late": at(250)},
                 {"event": "estimate", "task": "P-002", "status": "claimed", "at": at(400), "likely": at(390), "late": at(380)},
                 {"event": "estimate", "task": "P-003", "status": "claimed", "at": at(110), "likely": at(105), "late": at(90)}]
        lines += [{"event": "completed", "task": name, "at": at(100)} for name in ("P-001", "P-002", "P-003")]
        history.write_text("".join(json.dumps(line) + "\n" for line in lines), encoding="utf-8")
        past = eta.read_history(self.root, [], quiet)
        self.assertEqual(past["moved"], {"estimates": 2, "not_late_now": 1, "late_all_the_same": 1})
        self.assertEqual((past["early"], past["in_range"], past["late"]), (0, 2, 1))             # P-001 took 120 of its 70 to 150 minutes
        self.assertEqual(eta.read_history(self.root, [], None)["late"], 2)                      # ... and was late by the clock
        page = server.PAGE.read_text(encoding="utf-8")
        for words in ("A pause moves the deadline:", 'later than planned</span>${moved}', "moved by the pauses:"):
            self.assertIn(words, page)

    def test_the_page_shows_the_line_of_the_pauses_at_the_foot_of_the_live_work(self):
        page = (ROOT / "tools" / "dashboard" / "page.html").read_text(encoding="utf-8")     # (under the alerts until order no. 31)
        self.assertIn("drawLive(state.live, state.eta.jobs, state.pauses, state.refresher, state.verdicts)", page)
        self.assertIn("pauses && pauses.said", page)                         # an older server gives none: nothing is shown


# ============================================================================================== the server and the page
class TheServerAndThePage(Scratch):
    def serve(self):
        live = server.make_server(self.root, port=0)
        thread = threading.Thread(target=live.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
        thread.start()

        def stop():
            live.shutdown()
            live.server_close()
            thread.join(timeout=10)
        self.addCleanup(stop)
        return live, f"http://127.0.0.1:{live.server_address[1]}"

    def test_one_page_its_data_and_nothing_else(self):
        live, address = self.serve()
        self.assertEqual(live.server_address[0], "127.0.0.1")               # this PC only
        page = urllib.request.urlopen(address + "/", timeout=20)
        self.assertEqual(page.headers["Content-Type"], "text/html; charset=utf-8")
        self.assertIn(b"pcbx v2 - progress", page.read())
        answer = urllib.request.urlopen(address + "/api/state", timeout=20)
        self.assertEqual(answer.headers["Cache-Control"], "no-store")
        state = json.loads(answer.read().decode("utf-8"))
        self.assertEqual(sorted(state), ["alerts", "benchmark", "charts", "eta", "generated", "live", "notes", "overview", "page", "pauses",
                                         "queue", "refresh_s", "refresher", "root", "switch_waits", "verdicts"])   # (`pauses`: C-735; `page`: order no. 31)
        with self.assertRaises(urllib.error.HTTPError) as missing:
            urllib.request.urlopen(address + "/swarm/TASKS.json", timeout=20)
        self.assertEqual(missing.exception.code, 404)                       # it hands out no file

    def test_the_files_are_read_once_however_often_the_page_asks(self):
        live, address = self.serve()
        answers = {urllib.request.urlopen(address + "/api/state", timeout=20).read() for _ in range(6)}
        self.assertEqual(len(answers), 1)
        self.assertEqual(live.readings.count, 1)                            # no polling faster than the page's 10 s
        self.assertEqual((data.REFRESH_S, server.MIN_AGE_S), (10, 5))
        live.readings._taken -= server.MIN_AGE_S + 1                        # ... and a reading that is old is taken again
        urllib.request.urlopen(address + "/api/state", timeout=20).read()
        self.assertEqual(live.readings.count, 2)

    def test_a_server_for_a_look_reads_and_remembers_nothing(self):
        """C-733: the page of a work copy is looked at beside the standing server, on a port of its own - and the
        dashboard's own folder keeps ONE writer: a reading of such a server writes nothing at all."""
        live = server.make_server(self.root, port=0, remember=False)
        thread = threading.Thread(target=live.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
        thread.start()
        try:
            answer = urllib.request.urlopen(f"http://127.0.0.1:{live.server_address[1]}/api/state", timeout=20)
            state = json.loads(answer.read().decode("utf-8"))
        finally:
            live.shutdown()
            live.server_close()
            thread.join(timeout=10)
        self.assertIn("charts", state)
        self.assertEqual(state["eta"]["history"]["estimates"], 0)              # no estimate is written down by a look
        self.assertFalse((self.root / "work").exists())                     # no ETA history, no time of the refresher's log: no file
        made, warmed = [], []

        class Standing:
            def serve_forever(self, poll_interval=None):
                raise KeyboardInterrupt

            def server_close(self):
                made.append("closed")

        def make(root, port, remember=True):
            made.append((root, port, remember))
            return Standing()

        with mock.patch.object(server, "warm", lambda root: warmed.append(root)), mock.patch.object(server, "make_server", make), \
                mock.patch.object(server, "runs_already", return_value=False):
            self.assertEqual(server.main(["--root", str(self.root), "--port", "0", "--look"]), 0)
        self.assertEqual((made, warmed), ([(str(self.root), 0, False), "closed"], []))       # --look: no memory, v1's job records are not read

    def test_the_standing_server_follows_a_move_of_its_data_code(self):
        """C-733: page.html is read from its file at every request, data.py and eta.py are loaded once - a move into
        the tree would leave the new page with the old data. So a reading asks for the two files' times first and
        loads both again where one has changed; a file that cannot be loaded leaves the code as it was."""
        readings = server.Readings(self.root)
        self.assertEqual(readings.code_times(), tuple(os.stat(module.__file__).st_mtime_ns for module in (data, eta)))
        with mock.patch.object(server.importlib, "reload") as again:
            readings.body()
            readings._taken -= server.MIN_AGE_S + 1
            readings.body()
            self.assertEqual((again.call_count, readings.reloads, readings.count), (0, 0, 2))      # nothing has changed: nothing is loaded again
            moved = (readings._code[0] + 1, readings._code[1])                  # a move changes data.py under the server
            with mock.patch.object(server.Readings, "code_times", return_value=moved):
                readings._taken -= server.MIN_AGE_S + 1
                readings.body()
                self.assertEqual(([call.args[0] for call in again.call_args_list], readings.reloads), ([data, eta], 1))
                readings._taken -= server.MIN_AGE_S + 1
                readings.body()
                self.assertEqual((again.call_count, readings.reloads), (2, 1))  # loaded once for one change
            again.reset_mock()
            again.side_effect = SyntaxError("caught half written")
            with mock.patch.object(server.Readings, "code_times", return_value=(moved[0] + 1, moved[1])):
                readings._taken -= server.MIN_AGE_S + 1
                body = readings.body()
                self.assertEqual((again.call_count, readings.reloads), (1, 1))  # it could not be loaded: the code stays as it was ...
                self.assertIn("charts", json.loads(body.decode("utf-8")))       # ... the reading is made all the same ...
                readings._taken -= server.MIN_AGE_S + 1
                readings.body()
                self.assertEqual(again.call_count, 2)                           # ... and the next reading asks again

    def test_v1_s_job_records_are_read_in_the_background_and_not_while_a_timed_run_has_the_pc(self):
        folder = self.root / "v1_tmp" / "checker" / "jobs"
        for number, seconds in enumerate((30.0, 30.0, 33.0, 45.0, 60.0), 1):
            job = folder / f"K-1_suite_{number}_2026"
            job.mkdir(parents=True)
            (job / "job.json").write_text(json.dumps({"name": f"suite_{number}", "seconds": seconds, "why": "ended by itself"}), encoding="utf-8")
        kept = data.own_folder(self.root) / "v1_job_scatter.json"
        naps = []

        def nap(seconds):                                                   # the scratch swarm's timed run ends during the second look
            naps.append(seconds)
            self.assertFalse(kept.exists())                                 # nothing is read while the run has the PC alone
            if len(naps) == 2:
                (self.swarm / "RUNNING.json").unlink()

        with mock.patch.object(eta, "V1_JOB_FOLDERS", (folder,)):
            self.assertTrue(server.warm(self.root, wait_s=7.0, sleep=nap))
            self.assertEqual(naps, [7.0, 7.0])
            self.assertEqual(json.loads(kept.read_text(encoding="utf-8"))["late_factor"], 1.364)
            with mock.patch.object(eta, "warm_v1_jobs", side_effect=OSError("the folder is gone")):
                self.assertFalse(server.warm(self.root, sleep=nap))         # a failure of it ends nothing
        self.assertEqual(naps, [7.0, 7.0])                                  # no run is on: no further look
        self.assertEqual(server.WARM_WAIT_S, 60.0)

    def test_the_server_starts_that_reading_in_a_thread_of_its_own(self):
        read, seen = threading.Event(), []

        def warm(root):
            seen.append((root, threading.current_thread().name, threading.current_thread().daemon))
            read.set()

        class Standing:
            def serve_forever(self, poll_interval=None):
                read.wait(timeout=10)
                raise KeyboardInterrupt

            def server_close(self):
                seen.append("closed")

        with mock.patch.object(server, "warm", warm), mock.patch.object(server, "make_server", return_value=Standing()), \
                mock.patch.object(server, "runs_already", return_value=False):
            self.assertEqual(server.main(["--root", str(self.root), "--port", "0"]), 0)
        self.assertEqual(seen, [(str(self.root), "warm-v1-job-records", True), "closed"])

    def test_the_page_is_dark_muted_refreshes_every_ten_seconds_and_asks_nobody_else(self):
        page = server.PAGE.read_text(encoding="utf-8")
        self.assertIn("const REFRESH_MS = 10000;", page)
        self.assertEqual(data.REFRESH_S * 1000, 10000)                      # the page and the server say the same
        self.assertIn("setInterval(refresh, REFRESH_MS);", page)
        self.assertIn(".roles { display: grid; grid-template-columns: repeat(3, 1fr);", page)   # six roles: two rows of three
        colours = [colour.lower() for colour in re.findall(r"#[0-9a-fA-F]{3,8}\b", page)]
        self.assertGreater(len(colours), 15)
        for colour in set(colours):
            self.assertEqual(len(colour), 7, colour)                        # #rrggbb throughout
            red, green, blue = (int(colour[index:index + 2], 16) for index in (1, 3, 5))
            self.assertLess(max(red, green, blue), 0xD2, f"{colour} is too bright for a dark page")        # no white, nothing near it
            self.assertLess(max(red, green, blue) - min(red, green, blue), 0x70, f"{colour} is a harsh colour")
        self.assertIsNone(re.search(r"(?<![-\w])(white|#fff)(?![-\w])", page, flags=re.IGNORECASE))     # ('white-space' is no colour)
        ground = re.search(r"--ground:\s*(#[0-9a-f]{6})", page).group(1)
        self.assertLess(max(int(ground[index:index + 2], 16) for index in (1, 3, 5)), 0x30)     # a dark ground
        self.assertEqual(re.findall(r"""(?:src|href)\s*=\s*["']?(?:https?:)?//""", page), [])        # nothing is loaded from elsewhere
        self.assertNotIn("http://", page.replace("http://127.0.0.1", ""))
        self.assertNotIn("https://", page)
        self.assertEqual(re.findall(r"fetch\(\"([^\"]+)\"", page), ["/api/state"])

    def test_one_reading_on_the_command_line(self):
        import io
        from contextlib import redirect_stdout
        printed = io.StringIO()
        with redirect_stdout(printed):
            code = server.main(["--root", str(self.root), "--once"])
        self.assertEqual(code, 0)
        state = json.loads(printed.getvalue())
        self.assertEqual(state["root"], str(self.root))
        self.assertFalse((self.root / "work").exists())                     # --once remembers nothing


if __name__ == "__main__":
    unittest.main()
