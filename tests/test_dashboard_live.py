"""
The Live tab of tools/progress_dashboard.py (owner's order of 2026-12-01 21:57) - its numbers, without a window.

Every test builds a small swarm folder, run folder and log folder of its own under ES/tmp and points the module
at them; the real swarm/ and results/ are never read. Ages are measured against a `now` the test chooses.
"""
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import threading
import time
import unittest
import uuid
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def load_dashboard():
    # PCBX_DASHBOARD_FILE: a copy of the dashboard that is tested before it is put in place (the swap is one rename)
    path = os.environ.get("PCBX_DASHBOARD_FILE") or ROOT / "tools" / "progress_dashboard.py"
    spec = importlib.util.spec_from_file_location("progress_dashboard_under_test", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class LiveTab(unittest.TestCase):
    def setUp(self):
        self.dash = load_dashboard()
        self.root = ROOT / "tmp" / f"live_{uuid.uuid4().hex[:8]}"
        self.swarm = self.root / "swarm"
        (self.swarm / "inbox").mkdir(parents=True)
        (self.swarm / "locks").mkdir()
        self.runs = self.root / "results" / "runs"
        self.runs.mkdir(parents=True)
        (self.root / "tmp").mkdir()
        self.dash.ROOT = self.root
        self.dash.SWARM = self.swarm
        self.dash.RUNS = self.runs
        self.dash.HOLDOUT_RUNS = self.root / "results" / "holdout" / "runs"
        self.dash.LOG_ROOTS = (self.root / "tmp", self.root / "results")
        self.now = datetime.now().astimezone().replace(second=0, microsecond=0)

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    # ------------------------------------------------------------------ helpers
    def ago(self, **span) -> str:
        return (self.now - timedelta(**span)).isoformat(timespec="seconds")

    def write(self, name, data):
        (self.swarm / name).write_text(json.dumps(data), encoding="utf-8")

    def live(self, watch=None):
        self.dash._LISTINGS.clear()
        return self.dash.read_live(now=self.now, watch=watch)

    def swarm_tool(self, *args):
        # a chat's own call: nothing a job of tools/job.py sets (with PCBX_JOB_ID a heartbeat is the runner's)
        env = {key: value for key, value in os.environ.items() if not key.startswith("PCBX_")}
        env["PCBX_SWARM_DIR"] = str(self.swarm)
        done = subprocess.run([sys.executable, str(ROOT / "tools" / "swarm.py"), *args], capture_output=True, text=True, env=env)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        return done.stdout

    @staticmethod
    def task(ident, role, status, **more):
        return dict({"id": ident, "role": role, "title": f"title of {ident}", "status": status, "owner": role,
                     "depends_on": []}, **more)

    def job_folder(self, chat, job_id, **status):
        """A job folder as tools/job.py leaves it: tmp/<chat>/jobs/<job id>/job.json."""
        folder = self.root / "tmp" / chat / "jobs" / job_id
        folder.mkdir(parents=True)
        (folder / "job.json").write_text(json.dumps(dict({"job_id": job_id}, **status)), encoding="utf-8")
        return folder

    def running_job(self, job_id, task, chat, started_minutes, beat_minutes=1, log_lines=None):
        """A job as it stands in swarm/JOBS.json while it runs, and what it has written into its --log so far."""
        (self.root / "tmp" / chat / "jobs" / job_id).mkdir(parents=True, exist_ok=True)
        if log_lines is not None:
            (self.root / "tmp" / chat / f"{job_id}.log").write_text("\n".join(log_lines) + "\n", encoding="utf-8")
        return {"job": job_id, "task": task, "owner": "?", "chat_folder": f"tmp/{chat}",
                "folder": f"tmp/{chat}/jobs/{job_id}", "command": "python row.py", "started": self.ago(minutes=started_minutes),
                "log": f"tmp/{chat}/{job_id}.log", "beat": self.ago(minutes=beat_minutes)}

    @staticmethod
    def text_of(lines):
        return "\n".join("".join(part[0] for part in line if part[0] != "BAR") for line in lines)

    # ------------------------------------------------------------------ 1 + 2: claimed tasks, heartbeat format
    def test_a_claimed_task_shows_owner_ages_bar_and_eta_from_a_real_heartbeat(self):
        """The whole way: tools/swarm.py writes the heartbeat in the owner's format, the tab reads the bar from it."""
        self.swarm_tool("add-task", "K-301", "CHECKER-B", "router benchmark")
        self.swarm_tool("add-task", "B-313", "BUILDER-A", "own router")
        self.swarm_tool("claim", "K-301", "CHECKER-B")
        self.swarm_tool("claim", "B-313", "BUILDER-A")
        eta = (datetime.now() + timedelta(minutes=95)).strftime("%H:%M")
        self.swarm_tool("heartbeat", "CHECKER-B", "K-301: own backend", "--progress", "12/39 rows", "--eta", eta)
        self.swarm_tool("heartbeat", "BUILDER-A", "B-313: measuring on the graph")                 # the old format
        self.now = datetime.now().astimezone().replace(second=0, microsecond=0) + timedelta(minutes=5)
        live = self.live()
        rows = {row["id"]: row for row in live["claims"]}
        self.assertEqual(set(rows), {"K-301", "B-313"})
        first = rows["K-301"]
        self.assertEqual((first["owner"], first["count"], first["fresh"], first["eta"]),
                         ("CHECKER-B", {"done": 12, "total": 39, "unit": "rows"}, True, eta))
        self.assertTrue(3 * 60 < first["claim_age"] <= 5 * 60 and 3 * 60 < first["beat_age"] <= 5 * 60)
        self.assertTrue(87 * 60 <= first["eta_in"] <= 92 * 60, first["eta_in"])
        self.assertEqual(first["red"], [])
        self.assertIsNone(rows["B-313"]["count"])                      # nothing countable was said: no bar
        self.assertEqual(rows["B-313"]["text"], "B-313: measuring on the graph")
        lines = self.dash.live_view(live)
        bars = [part for line in lines for part in line if part[0] == "BAR"]
        self.assertEqual(bars, [("BAR", "Blue", 30.8)])
        text = self.text_of(lines)
        self.assertIn("12/39 rows  (30 %)", text)
        self.assertIn(f"ETA {eta}, in 1 h", text)
        self.assertIn("no count in its heartbeat", text)
        self.assertIn("2 claimed tasks", text)
        self.assertIn("no red marks", text)
        self.assertIn("[###.......] 12/39 rows", self.dash.live_plain(lines))

    def test_a_count_said_earlier_is_shown_as_such_when_the_heartbeat_names_another_task(self):
        tasks = [self.task("K-300", "CHECKER-B", "claimed", claimed_at=self.ago(minutes=50)),
                 self.task("K-210", "CHECKER-B", "claimed", claimed_at=self.ago(minutes=40))]
        self.write("TASKS.json", {"tasks": tasks})
        self.write("HEARTBEAT.json", {"CHECKER-B": {
            "role": "CHECKER-B", "task": "K-210: verify-baseline | 1/3 rows", "time": self.ago(minutes=1), "state": "working",
            "task_id": "K-210", "progress": {"done": 1, "total": 3, "unit": "rows"},
            "tasks": {"K-210": {"seen": self.ago(minutes=1), "reported": self.ago(minutes=1), "changed": self.ago(minutes=4),
                                "progress": {"done": 1, "total": 3, "unit": "rows"}},
                      "K-300": {"seen": self.ago(minutes=30), "reported": self.ago(minutes=30), "changed": self.ago(minutes=31),
                                "progress": {"done": 40, "total": 73, "unit": "boards"}}}}})
        rows = {row["id"]: row for row in self.live()["claims"]}
        self.assertTrue(rows["K-210"]["fresh"])
        self.assertEqual((rows["K-300"]["fresh"], rows["K-300"]["count"]["done"], rows["K-300"]["named"]), (False, 40, False))
        text = self.text_of(self.dash.live_view(self.live()))
        self.assertIn("40/73 boards  (54 %)  (count of ", text)
        styles = [part[1] for line in self.dash.live_view(self.live()) for part in line if part[0] == "BAR"]
        self.assertEqual(sorted(styles), ["Blue", "Grey"])

    # ------------------------------------------------------------------ 7: the three red marks
    def test_the_three_red_marks_and_their_limits(self):
        def beat(role, ident, minutes, changed=None):
            entry = {"role": role, "task": f"{ident}: working", "time": self.ago(minutes=minutes), "state": "working",
                     "task_id": ident}
            if changed is not None:
                count = {"done": 3, "total": 9, "unit": "boards"}
                entry.update(progress=count, tasks={ident: {"seen": entry["time"], "reported": entry["time"],
                                                            "changed": self.ago(minutes=changed), "progress": count}})
            return entry

        tasks = [
            self.task("B-001", "BUILDER-A", "claimed", claimed_at=self.ago(minutes=30)),      # heartbeat 16 min old
            self.task("B-002", "BUILDER-B", "claimed", claimed_at=self.ago(minutes=30)),      # heartbeat 14 min old
            self.task("B-003", "BUILDER-C", "claimed", claimed_at=self.ago(minutes=181)),     # 3 h 01, never a count
            self.task("K-004", "CHECKER-V", "claimed", claimed_at=self.ago(minutes=600)),     # 10 h, count moved 10 min ago
            self.task("K-005", "CHECKER-B", "claimed", claimed_at=self.ago(minutes=600)),     # 10 h, count still for 3 h 05
            self.task("C-006", "COORDINATOR", "claimed", claimed_at=self.ago(minutes=179)),   # 2 h 59, never a count
            self.task("B-010", "BUILDER-A", "done", finished_at=self.ago(minutes=61)),        # waits 61 min
            self.task("B-011", "BUILDER-A", "done", finished_at=self.ago(minutes=59)),        # waits 59 min
            self.task("B-012", "BUILDER-B", "done", finished_at=self.ago(minutes=500),
                      verified={"result": "fail", "by": "CHECKER-B", "time": self.ago(minutes=5), "note": "one point fails"}),
            self.task("B-013", "BUILDER-B", "done", finished_at=self.ago(minutes=500),
                      verified={"result": "pass", "by": "CHECKER-V", "time": self.ago(minutes=400), "note": "ok"}),
            self.task("L-701", "BUILDER-A", "done", finished_at=self.ago(minutes=500)),       # a loop task: the benchmark judges it
            self.task("K-020", "CHECKER-V", "done", finished_at=self.ago(minutes=500)),       # no BUILDER task
        ]
        self.write("TASKS.json", {"tasks": tasks})
        self.write("HEARTBEAT.json", {
            "BUILDER-A": beat("BUILDER-A", "B-001", 16), "BUILDER-B": beat("BUILDER-B", "B-002", 14),
            "BUILDER-C": beat("BUILDER-C", "B-003", 2), "CHECKER-V": beat("CHECKER-V", "K-004", 2, changed=10),
            "CHECKER-B": beat("CHECKER-B", "K-005", 2, changed=185), "COORDINATOR": beat("COORDINATOR", "C-006", 2)})
        # since 2026-12-02 20:07 a claim of more than an hour also needs a job of its task in the last hour
        self.job_folder("checker", "K-004_rows_20261202-100000", finished=self.ago(minutes=20))
        self.job_folder("coordinator", "C-006_suite_20261202-100000", finished=self.ago(minutes=30))
        live = self.live()
        red = {row["id"]: row["red"] for row in live["claims"]}
        self.assertEqual([len(red[ident]) for ident in ("B-001", "B-002", "B-003", "K-004", "K-005", "C-006")], [1, 0, 1, 0, 1, 0])
        self.assertIn("last heartbeat of BUILDER-A 16 min ago", red["B-001"][0])
        self.assertIn("claimed 3 h 01 min ago and no count was ever reported", red["B-003"][0])
        self.assertIn("the count has not changed for 3 h 05 min", red["K-005"][0])
        waiting = {row["id"]: row for row in live["verifications"]}
        self.assertEqual(set(waiting), {"B-010", "B-011", "B-012"})                 # passed, loop and checker tasks are not in it
        self.assertEqual([waiting[ident]["red"] for ident in ("B-010", "B-011", "B-012")], [True, False, True])
        self.assertEqual((waiting["B-012"]["state"], waiting["B-012"]["checker"]), ("failed", "CHECKER-B"))
        self.assertEqual((waiting["B-010"]["state"], waiting["B-010"]["checker"]), ("free", ""))      # no fixed verifier
        self.assertEqual(live["red"], 3 + 2)
        lines = self.dash.live_view(live)
        text = self.text_of(lines)
        self.assertIn("5 red marks", text)
        self.assertIn("RED  claimed 3 h 01 min ago", text)
        self.assertIn("FAILED with CHECKER-B", text)
        self.assertEqual(sum(1 for line in lines for part in line if part[1] in ("red", "redbold") and "RED  " in part[0]), 3)

    # ------------------------------------------------------------------ the owner's red rule of 2026-12-02 20:07
    def test_a_claim_is_red_after_an_hour_without_a_job_that_names_its_task(self):
        """Claims that were working (their jobs ran and ended) stood red by the count alone. A claim of more than an
        hour is red when no job of its task runs and none ended in the last hour - whatever its count says."""
        def beat(role, ident):
            count = {"done": 3, "total": 9, "unit": "rows"}
            stamp = self.ago(minutes=2)
            return {"role": role, "task": f"{ident}: working", "time": stamp, "state": "working", "task_id": ident,
                    "progress": count,
                    "tasks": {ident: {"seen": stamp, "reported": stamp, "changed": self.ago(minutes=5), "progress": count}}}

        tasks = [
            self.task("B-101", "BUILDER-A", "claimed", claimed_at=self.ago(minutes=70)),     # no job at all
            self.task("B-102", "BUILDER-B", "claimed", claimed_at=self.ago(minutes=70)),     # its last job ended 61 min ago
            self.task("B-103", "BUILDER-C", "claimed", claimed_at=self.ago(minutes=70)),     # its last job ended 59 min ago
            self.task("K-104", "CHECKER-V", "claimed", claimed_at=self.ago(minutes=50)),     # 50 min old: no job yet
            self.task("K-105", "CHECKER-B", "claimed", claimed_at=self.ago(minutes=70)),     # only a job without its name runs
            self.task("K-106", "CHECKER-V2", "claimed", claimed_at=self.ago(minutes=70)),    # a job for two tasks ended 10 min ago
        ]
        self.write("TASKS.json", {"tasks": tasks})
        self.write("HEARTBEAT.json", {task["owner"]: beat(task["owner"], task["id"]) for task in tasks})
        self.job_folder("builder-b", "B-102_rows_20261202-100000", finished=self.ago(minutes=61))
        self.job_folder("builder-c", "B-103_rows_20261202-100000", finished=self.ago(minutes=59))
        self.job_folder("builder-c", "B-103_rows_20261202-090000", finished=self.ago(minutes=200))
        self.job_folder("checker-v2", "B-999+K-106_pair_20261202-100000", finished=self.ago(minutes=10))
        self.job_folder("checker-b", "K-105_lost_20261202-100000")                            # a status file without an end
        self.write("JOBS.json", {"schema": 1, "jobs": {"job_rows_20261202-110000": self.running_job(
            "job_rows_20261202-110000", "-", "checker-b", 20, log_lines=["row 3 of 9"])}})
        live = self.live()
        red = {row["id"]: row["red"] for row in live["claims"]}
        self.assertEqual([len(red[ident]) for ident in ("B-101", "B-102", "B-103", "K-104", "K-105", "K-106")], [1, 1, 0, 0, 1, 0])
        self.assertIn("no job of B-101 is running and none has ended that names it", red["B-101"][0])
        self.assertIn("no job of B-102 is running and the last one ended 1 h 01 min ago", red["B-102"][0])
        self.assertIn("red after 1 h without a job that names the task", red["K-105"][0])
        self.assertEqual(live["red"], 3)
        text = self.text_of(self.dash.live_view(live))
        self.assertIn("RED  no job of B-101 is running", text)
        self.assertIn("none ended in the last hour", text)                       # the head line says the rule

    def test_a_count_that_stands_is_not_red_while_a_job_of_the_task_runs_and_its_last_line_is_shown(self):
        count = {"done": 5, "total": 17, "unit": "rows"}
        stamp = self.ago(minutes=2)
        tasks = [self.task("B-504R", "BUILDER-C", "claimed", claimed_at=self.ago(minutes=600)),
                 self.task("B-509", "BUILDER-C", "claimed", claimed_at=self.ago(minutes=600))]
        self.write("TASKS.json", {"tasks": tasks})
        self.write("HEARTBEAT.json", {"BUILDER-C": {
            "role": "BUILDER-C", "task": "B-504R: the rows", "time": stamp, "state": "working", "task_id": "B-504R",
            "progress": count,
            "tasks": {"B-504R": {"seen": stamp, "reported": stamp, "changed": self.ago(minutes=185), "progress": count},
                      "B-509": {"seen": stamp, "reported": stamp, "changed": self.ago(minutes=185), "progress": count}}}})
        job_id = "B-504R_row_automation_20261202-193258"
        self.write("JOBS.json", {"schema": 1, "jobs": {job_id: self.running_job(
            job_id, "B-504R", "builder-c", 12, log_lines=["block 30 of 31 placed", "", "measure 36 of 36: 3.8 s"])}})
        live = self.live()
        rows = {row["id"]: row for row in live["claims"]}
        self.assertEqual(rows["B-504R"]["red"], [])              # claimed 10 h ago, the count stands for 3 h 05: a job of it runs
        self.assertEqual([(job["job"], job["line"]) for job in rows["B-504R"]["jobs"]], [(job_id, "measure 36 of 36: 3.8 s")])
        self.assertEqual(len(rows["B-509"]["red"]), 1)           # the same count, and no job of B-509
        self.assertIn("the count has not changed for 3 h 05 min (red after 3 h), and no job of B-509 is running",
                      rows["B-509"]["red"][0])
        self.assertEqual(live["red"], 1)
        text = self.text_of(self.dash.live_view(live))
        self.assertIn(f"job {job_id}, running 12 min: measure 36 of 36: 3.8 s", text)
        # the job gives no sign of life any more: it still stands in JOBS.json - the JOB is red, the claim is not
        jobs = json.loads((self.swarm / "JOBS.json").read_text(encoding="utf-8"))
        jobs["jobs"][job_id]["beat"] = self.ago(minutes=10)
        self.write("JOBS.json", jobs)
        live = self.live()
        rows = {row["id"]: row for row in live["claims"]}
        self.assertEqual((rows["B-504R"]["red"], rows["B-504R"]["jobs"][0]["state"]), ([], "silent"))
        self.assertEqual(live["red"], 2)                         # B-509's claim and the silent job
        self.assertIn("NO SIGN OF LIFE", self.text_of(self.dash.live_view(live)))

    # ------------------------------------------------------------------ the owner's guard rules of 2026-12-02
    def test_a_runner_that_beats_does_not_hide_a_chat_that_is_silent(self):
        """Rule 4 (12:42): chats had died while their benchmark runner went on beating every 5 minutes. The red mark
        reads the heartbeat the chat sends itself; the runner's is shown beside it and moves the bar."""
        tasks = [self.task("K-501", "CHECKER-B", "claimed", claimed_at=self.ago(minutes=120))]
        self.write("TASKS.json", {"tasks": tasks})
        count = {"done": 22, "total": 39, "unit": "rows"}
        self.write("HEARTBEAT.json", {"CHECKER-B": {
            "role": "CHECKER-B", "task": "K-501: I watch the run", "time": self.ago(minutes=25), "state": "working", "task_id": "K-501",
            "runner": {"task": "K-501: benchmark 22/39 rows done (run k501_all)", "time": self.ago(minutes=2),
                       "job": "K-501_k501_run_20261202-114517", "task_id": "K-501", "progress": count},
            "tasks": {"K-501": {"seen": self.ago(minutes=2), "reported": self.ago(minutes=2), "changed": self.ago(minutes=9),
                                "progress": count}}}})
        self.write("JOBS.json", {"schema": 1, "jobs": {"K-501_k501_run_20261202-114517": self.running_job(
            "K-501_k501_run_20261202-114517", "K-501", "checker-b", 118)}})          # the run is a job of the task
        live = self.live()
        row = live["claims"][0]
        self.assertEqual(round(row["beat_age"] / 60), 25)                       # the chat's own
        self.assertEqual((round(row["runner"]["age"] / 60), row["runner"]["job"]), (2, "K-501_k501_run_20261202-114517"))
        self.assertEqual(len(row["red"]), 1)
        self.assertIn("last heartbeat of CHECKER-B 25 min ago (red after 15 min)", row["red"][0])
        self.assertIn("its runner beat 2 min ago: the CHAT is silent, not the job", row["red"][0])
        self.assertTrue(row["fresh"])                                           # the count is the runner's, 2 minutes old
        self.assertEqual(live["red"], 1)
        text = self.text_of(self.dash.live_view(live))
        self.assertIn("runner (not the chat), 2 min ago, job K-501_k501_run_20261202-114517: K-501: benchmark 22/39 rows", text)
        self.assertIn("22/39 rows", text)
        self.assertEqual(round(live["bench"]["runner_beat_age"] / 60), 2)       # the benchmark asks for the runner's
        # the chat beats again: no red mark, the runner's line stays
        beats = json.loads((self.swarm / "HEARTBEAT.json").read_text(encoding="utf-8"))
        beats["CHECKER-B"]["time"] = self.ago(minutes=1)
        self.write("HEARTBEAT.json", beats)
        live = self.live()
        self.assertEqual((live["claims"][0]["red"], live["red"]), ([], 0))
        self.assertIn("runner (not the chat)", self.text_of(self.dash.live_view(live)))

    def test_the_jobs_of_jobs_json_with_their_sign_of_life(self):
        """Rule 6 (13:07): the Live tab lists swarm/JOBS.json - job id, task, owner chat, command, start time. A job
        that has written its END line, or whose status file says `ended`, is not a running job; one without a sign
        of life and without END line is red."""
        def folder(job_id, lines):
            path = self.root / "tmp" / "checker" / "jobs" / job_id
            path.mkdir(parents=True)
            (path / "log.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
            return f"tmp/checker/jobs/{job_id}"

        def entry(job_id, **more):
            return dict({"job": job_id, "task": "B-314", "owner": "CHECKER-V", "name": "x", "command": f"python verify.py {job_id}",
                         "started": self.ago(minutes=30), "beat": self.ago(seconds=10)}, **more)

        (self.root / "tmp" / "checker-b" / "jobs").mkdir(parents=True)
        (self.root / "tmp" / "checker-b" / "jobs" / "k501_run.json").write_text(json.dumps({"name": "k501_run"}), encoding="utf-8")
        (self.root / "tmp" / "checker-b" / "jobs" / "old_done.json").write_text(json.dumps({"ended": "2026-12-02T12:00:00"}), encoding="utf-8")
        jobs = {
            "B-314_runs_1": entry("B-314_runs_1", folder=folder("B-314_runs_1", ['START {"job": "B-314_runs_1"}', "half way"])),
            "B-314_lost_1": entry("B-314_lost_1", folder=folder("B-314_lost_1", ['START {"job": "B-314_lost_1"}']),
                                  beat=self.ago(minutes=10), started=self.ago(minutes=40)),
            "B-314_done_1": entry("B-314_done_1", folder=folder("B-314_done_1", ["output", 'END {"job": "B-314_done_1", "exit": 0}'])),
            "K-501_k501_run_1": entry("K-501_k501_run_1", task="K-501", owner="CHECKER-B", beat="", started=self.ago(minutes=150),
                                      status_file="tmp/checker-b/jobs/k501_run.json"),
            "K-222_old_done": entry("K-222_old_done", task="K-222", owner="CHECKER-B", beat="",
                                    status_file="tmp/checker-b/jobs/old_done.json"),
        }
        self.write("JOBS.json", {"schema": 1, "jobs": jobs})
        live = self.live()
        rows = {row["job"]: row for row in live["jobs"]}
        self.assertEqual(sorted(rows), ["B-314_lost_1", "B-314_runs_1", "K-501_k501_run_1"])       # the two ended ones are not there
        self.assertEqual([row["job"] for row in live["jobs"]], ["K-501_k501_run_1", "B-314_lost_1", "B-314_runs_1"])   # oldest first
        self.assertEqual((rows["B-314_runs_1"]["state"], rows["B-314_runs_1"]["owner"], rows["B-314_runs_1"]["task"]),
                         ("running", "CHECKER-V", "B-314"))
        self.assertEqual((rows["B-314_lost_1"]["state"], rows["B-314_lost_1"]["red"]), ("silent", True))
        self.assertEqual((rows["K-501_k501_run_1"]["state"], rows["K-501_k501_run_1"]["old"]), ("running", True))
        self.assertEqual(live["red"], 1)
        text = self.text_of(self.dash.live_view(live))
        self.assertIn("JOBS   2 running", text)
        self.assertIn("1 without a sign of life", text)
        self.assertIn("CHECKER-V   B-314_runs_1   task B-314   since ", text)
        self.assertIn("sign of life 10 s ago", text)
        self.assertIn("python verify.py B-314_runs_1", text)
        self.assertIn("started before job ids", text)
        self.assertIn("the job is LOST unless it comes back", text)
        self.assertLess(text.index("JOBS   2 running"), text.index("BACKGROUND JOBS"))
        self.write("JOBS.json", {"schema": 1, "jobs": {}})
        self.assertIn("no job stands in swarm/JOBS.json", self.text_of(self.dash.live_view(self.live())))

    def test_a_verification_that_is_measured_and_waits_for_its_stamp_says_so(self):
        """Owner, 2026-12-02 14:02 (D-228): a checker holds two verifications in work; one that is measured to the
        end and waits only for the END of the job its stamp rests on stays with its checker and is shown as that."""
        tasks = [self.task("B-303", "BUILDER-A", "done", finished_at=self.ago(hours=5),
                           verifying={"by": "CHECKER-V", "since": self.ago(minutes=40),
                                      "measured": {"time": self.ago(minutes=5), "waits_for": "the END of K-501's job"}}),
                 self.task("B-314", "BUILDER-B", "done", finished_at=self.ago(hours=6),
                           verifying={"by": "CHECKER-V", "since": self.ago(minutes=100)})]
        self.write("TASKS.json", {"tasks": tasks})
        self.write("HEARTBEAT.json", {})
        live = self.live()
        rows = {row["id"]: row for row in live["verifications"]}
        self.assertEqual(rows["B-303"]["measured"]["waits_for"], "the END of K-501's job")
        self.assertIsNone(rows["B-314"]["measured"])
        text = self.text_of(self.dash.live_view(live))
        self.assertIn("MEASURED by CHECKER-V", text)
        self.assertIn("the stamp waits for: the END of K-501's job", text)
        self.assertIn("in work: CHECKER-V since", text)

    def test_a_task_without_a_heartbeat_of_its_owner_is_red(self):
        self.write("TASKS.json", {"tasks": [self.task("B-001", "BUILDER-A", "claimed", claimed_at=self.ago(minutes=2))]})
        self.write("HEARTBEAT.json", {})
        row = self.live()["claims"][0]
        self.assertEqual(row["red"], ["BUILDER-A has no heartbeat"])

    # ------------------------------------------------------------------ 3: verification queue
    def test_the_verification_queue_oldest_first_with_who_has_claimed_what(self):
        """Owner, 2026-12-01 23:34: either checker verifies; a waiting task is free, in work with the checker that
        claimed it (`verifying`), or failed with the checker that looks again. Oldest first."""
        tasks = [self.task("B-312", "BUILDER-B", "done", finished_at=self.ago(minutes=20)),
                 self.task("B-303", "BUILDER-A", "done", finished_at=self.ago(hours=14)),
                 self.task("B-504", "BUILDER-C", "done", finished_at=self.ago(hours=5),
                           verifying={"by": "CHECKER-B", "since": self.ago(minutes=12)}),
                 self.task("B-310", "BUILDER-B", "done", finished_at=self.ago(hours=11),
                           verified={"result": "fail", "by": "CHECKER-V", "time": self.ago(hours=8), "note": "one line missing"}),
                 self.task("B-305", "BUILDER-A", "done", finished_at=self.ago(hours=7),
                           verified={"result": "pass", "by": "CHECKER-B", "time": self.ago(hours=6), "note": "ok"},
                           verifying={"by": "CHECKER-V", "since": self.ago(minutes=3)}),
                 self.task("B-301", "BUILDER-A", "done", finished_at=self.ago(hours=13),
                           verified={"result": "pass", "by": "CHECKER-V", "time": self.ago(hours=12), "note": "ok"})]
        self.write("TASKS.json", {"tasks": tasks})
        eta = (self.now + timedelta(minutes=30)).strftime("%H:%M")
        self.write("HEARTBEAT.json", {"CHECKER-B": {
            "role": "CHECKER-B", "task": f"verify B-504: rows | 9/18 rows | ETA {eta}", "time": self.ago(minutes=1),
            "state": "working", "task_id": "B-504", "progress": {"done": 9, "total": 18, "unit": "rows"}, "eta": eta,
            "eta_at": (self.now + timedelta(minutes=30)).isoformat(timespec="seconds")}})
        rows = self.live()["verifications"]
        self.assertEqual([(row["id"], row["state"], row["checker"]) for row in rows],
                         [("B-303", "free", ""), ("B-310", "failed", "CHECKER-V"), ("B-504", "in work", "CHECKER-B"),
                          ("B-312", "free", ""), ("B-305", "second look", "CHECKER-V")])        # oldest first; B-301 is verified
        self.assertEqual([None if row["waited"] is None else round(row["waited"] / 60) for row in rows], [840, 660, 300, 20, None])
        self.assertEqual([row["red"] for row in rows], [True, True, True, False, False])
        self.assertEqual(rows[2]["count"], {"done": 9, "total": 18, "unit": "rows"})
        self.assertEqual(round(rows[2]["claim_age"] / 60), 12)
        self.assertEqual(self.live()["red"], 3)
        text = self.text_of(self.dash.live_view(self.live()))
        self.assertIn("4 waiting, oldest first: 2 free, 1 in work, 1 failed", text)
        self.assertIn("either checker verifies: the one that is free claims the oldest", text)
        self.assertIn("B-303  BUILDER-A   waiting 14 h 00 min", text)
        self.assertIn("in work: CHECKER-B since ", text)
        self.assertIn(f"9/18 rows  (50 %)   ETA {eta}, in 30 min", text)
        self.assertIn("FAILED with CHECKER-V", text)
        self.assertIn("BUILDER-B repairs, then CHECKER-V again", text)
        self.assertIn("B-305  BUILDER-A   verified - CHECKER-V looks at it a second time", text)
        self.assertNotIn("B-301", text.split("VERIFICATION QUEUE")[1].split("BENCHMARK")[0])       # verified: not in the queue

    def test_a_task_the_coordinator_closed_is_no_row_of_the_queue_and_is_named_below_it(self):
        """D-382 (the owner's order of 2026-12-05 03:51): a task with the status `closed` waits for nothing - it is no
        row of the verification queue although its last stamp is a fail; one grey line below the queue names the
        closed tasks, newest first, and the closing is an event."""
        fail = {"result": "fail", "by": "CHECKER-V2", "time": self.ago(hours=50), "note": "one clause"}
        tasks = [self.task("B-322", "BUILDER-B", "closed", finished_at=self.ago(hours=60), verified=dict(fail),
                           verifications=[dict(fail)],
                           closed={"by": "COORDINATOR", "time": self.ago(minutes=30), "was": "done",
                                   "how": "reverted by the loop - repaired as B-330 (PASS)", "see": ["B-330", "L-740"],
                                   "why": "the facts", "order": "the owner's order"}),
                 self.task("B-331", "BUILDER-B", "closed",
                           closed={"by": "COORDINATOR", "time": self.ago(minutes=10), "was": "todo",
                                   "how": "not built - dropped", "see": [], "why": "its premise was taken back"}),
                 self.task("B-318", "BUILDER-B", "done", finished_at=self.ago(hours=64),
                           verified={"result": "fail", "by": "CHECKER-V2", "time": self.ago(hours=58), "note": "one point"})]
        self.write("TASKS.json", {"tasks": tasks})
        live = self.live()
        self.assertEqual([(row["id"], row["state"]) for row in live["verifications"]], [("B-318", "failed")])
        self.assertEqual([(row["id"], row["was"]) for row in live["closed"]], [("B-331", "todo"), ("B-322", "done")])
        text = self.text_of(self.dash.live_view(live))
        self.assertIn("1 waiting, oldest first: 0 free, 0 in work, 1 failed", text)
        self.assertIn("closed by the coordinator - 2 tasks that wait for nothing (how each ended: tab Swarm):  "
                      "B-331, B-322", text)
        self.assertNotIn("B-322  BUILDER-B", text.split("VERIFICATION QUEUE")[1].split("BENCHMARK")[0])
        events = [(event["kind"], event["text"]) for event in live["events"]]
        self.assertIn(("CLOSED", "B-322 by the coordinator (it was done): reverted by the loop - repaired as B-330 "
                                 "(PASS)"), events)
        self.assertEqual(live["red"], 1)                             # the one failed task that is still open

    # ------------------------------------------------------------------ 4: benchmark queue and the running benchmark
    def run_folder(self, run_id, info, started_minutes=30):
        run_dir = self.runs / run_id
        run_dir.mkdir(parents=True)
        (self.runs / "RUNNING.json").write_text(json.dumps(
            {"run_id": run_id, "pid": os.getpid(), "started": self.ago(minutes=started_minutes)}), encoding="utf-8")
        (run_dir / "run.json").write_text(json.dumps(dict(info, run_id=run_id)), encoding="utf-8")
        rested = time.time() - 300
        for path in (self.runs / "RUNNING.json", run_dir / "run.json"):
            os.utime(path, (rested, rested))                     # written five minutes ago: the window may open them
        return run_dir

    def job(self, folder, done_minutes=None, running=False):
        folder.mkdir(parents=True)
        (folder / "log.txt").write_text("row started\nstep 1\n", encoding="utf-8")
        if done_minutes is not None:
            (folder / "row.json").write_text("{}", encoding="utf-8")
            stamp = self.now.timestamp() - 60 * done_minutes
            os.utime(folder / "row.json", (stamp, stamp))

    def test_the_running_benchmark_rows_done_current_row_elapsed_and_eta(self):
        self.write("TASKS.json", {"tasks": []})
        self.write("HEARTBEAT.json", {})
        self.write("BENCH_QUEUE.json", {"requests": [
            {"id": "BQ-001", "requested_by": "BUILDER-A", "time": self.ago(hours=5), "label": "first", "what": "x",
             "scope": "full", "status": "done", "started": self.ago(hours=5), "finished": self.ago(hours=4), "total_score": 41.5},
            {"id": "BQ-002", "requested_by": "BUILDER-C", "time": self.ago(minutes=50), "label": "placer v2", "what": "blocks",
             "scope": "quick", "status": "queued", "started": "", "finished": "", "total_score": None}]})
        self.write("RUNNING.json", {"label": "K-301 own", "by": "CHECKER-B", "started": self.ago(minutes=30)})
        run_dir = self.run_folder("K-301_own", {"label": "router benchmark, own", "kind": "run", "jobs": 1,
                                                "rows": ["a.route", "b.route", "c.route", "d.route", "e.route"]})
        self.job(run_dir / "a.route", done_minutes=20)
        self.job(run_dir / "b.route", done_minutes=10)
        self.job(run_dir / "c.route")                                                    # running now
        bench = self.live()["bench"]
        run = bench["run"]
        self.assertEqual((run["run_id"], run["done"], run["total"], run["exact"], run["unit"]), ("K-301_own", 2, 5, True, "rows"))
        self.assertEqual([row["row"] for row in run["current"]], ["c.route"])
        self.assertEqual(run["elapsed"], 30 * 60)
        self.assertEqual(run["eta_s"], 3 * (30 * 60) / 2)                       # 3 rows left at 15 min a row
        self.assertEqual([request["id"] for request in bench["queue"]], ["BQ-002"])
        self.assertEqual((bench["last"]["id"], bench["last"]["score"]), ("BQ-001", 41.5))
        self.assertEqual(bench["judged"]["label"], "K-301 own")
        text = self.text_of(self.dash.live_view(self.live()))
        self.assertIn("running: K-301_own", text)
        self.assertIn("2/5 rows  (40 %)   elapsed 30 min   ETA ", text)
        self.assertIn(", in 45 min (from the 2 rows done since ", text)
        self.assertIn("current row: c.route", text)
        self.assertIn("JUDGED RUN since ", text)
        self.assertIn("BQ-002 queued   by BUILDER-C, waiting 50 min (quick): placer v2 - blocks", text)
        self.assertIn("last finished: BQ-001 done", text)
        self.assertEqual([str(path.relative_to(run_dir)) for path in self.live()["pinned"]], [os.path.join("c.route", "log.txt")])

    def test_a_run_of_the_external_routers_counts_backend_by_row(self):
        self.write("TASKS.json", {"tasks": []})
        run_dir = self.run_folder("external_x", {"kind": "external routers", "jobs": 2, "rows": ["a.route", "b.route", "c.route"],
                                                 "run_backends": ["fastroute", "freerouting", "trouting"]})
        self.job(run_dir / "fastroute" / "a.route", done_minutes=25)
        self.job(run_dir / "fastroute" / "b.route", done_minutes=20)
        (run_dir / "fastroute" / "summary.json").write_text("{}", encoding="utf-8")       # it ran what it could: 2 rows
        self.job(run_dir / "freerouting" / "a.route", done_minutes=5)
        self.job(run_dir / "freerouting" / "b.route")
        run = self.live()["bench"]["run"]
        self.assertEqual((run["done"], run["total"], run["exact"], run["unit"]), (3, 2 + 3 + 3, False, "jobs"))
        self.assertEqual([row["row"] for row in run["current"]], ["freerouting / b.route"])
        self.assertIn("(at most: 3 backends x rows", self.text_of(self.dash.live_view(self.live())))

    def test_no_benchmark_and_a_lock_left_by_a_run_that_has_ended(self):
        """No process is asked whether it lives (the owner's word of 2026-12-01 23:34). A run that is going sends
        CHECKER-B's heartbeat every 5 minutes: the tab says so when that heartbeat is old while the lock is there."""
        self.write("TASKS.json", {"tasks": []})
        self.assertIsNone(self.live()["bench"]["run"])
        self.assertIn("no benchmark is running", self.text_of(self.dash.live_view(self.live())))
        self.run_folder("BQ-009", {"rows": ["a.route"], "jobs": 1})
        self.write("HEARTBEAT.json", {"CHECKER-B": {"role": "CHECKER-B", "task": "BQ-009: benchmark 0/1 rows done",
                                                    "time": self.ago(minutes=4), "state": "working"}})
        text = self.text_of(self.dash.live_view(self.live()))
        self.assertIn("running: BQ-009", text)
        self.assertNotIn("may be left over", text)
        self.write("HEARTBEAT.json", {"CHECKER-B": {"role": "CHECKER-B", "task": "BQ-009: benchmark 0/1 rows done",
                                                    "time": self.ago(minutes=40), "state": "working"}})
        text = self.text_of(self.dash.live_view(self.live()))
        self.assertIn("the runner's heartbeat (CHECKER-B) is 40 min old", text)
        self.assertIn("may be left over", text)
        source = (ROOT / "tools" / "progress_dashboard.py").read_text(encoding="utf-8") if not os.environ.get("PCBX_DASHBOARD_FILE") \
            else Path(os.environ["PCBX_DASHBOARD_FILE"]).read_text(encoding="utf-8")
        for word in ("OpenProcess", "tasklist", "taskkill", "os.kill", "Win32_Process"):
            self.assertNotIn(word, source, f"the window asks about or ends a process: {word}")

    # ------------------------------------------------------------------ 5: background jobs
    def test_the_last_three_lines_of_the_logs_of_running_jobs(self):
        self.write("TASKS.json", {"tasks": []})
        folder = self.root / "tmp" / "builder-b"
        (folder / "lib.pretty").mkdir(parents=True)
        (folder / "regate.log").write_text("".join(f"board {index} judged\n" for index in range(1, 8)), encoding="utf-8")
        (folder / "old.log").write_text("finished long ago\n", encoding="utf-8")
        long_ago = time.time() - 20 * 60
        os.utime(folder / "old.log", (long_ago, long_ago))
        (folder / "notes.txt").write_text("no log\n", encoding="utf-8")                    # not a log by its name
        (folder / "empty.err").write_text("", encoding="utf-8")
        (folder / "lib.pretty" / "x.log").write_text("inside a footprint library\n", encoding="utf-8")
        (self.root / "tmp" / "checker").mkdir()
        (self.root / "tmp" / "checker" / "suite.out.txt").write_bytes(
            "\ufeffrow 1 ok\r\nrow 2 ok\r\n37 %\r41 %\r\n".encode("utf-16-le"))            # PowerShell's `>`
        watch = self.dash.LogWatch()
        logs, hidden, scanned, _seconds = watch.scan()
        found = {log["path"].replace("\\", "/"): log for log in logs}
        self.assertEqual(set(found), {"tmp/builder-b/regate.log", "tmp/checker/suite.out.txt"})
        self.assertEqual(found["tmp/builder-b/regate.log"]["lines"], ["board 5 judged", "board 6 judged", "board 7 judged"])
        self.assertEqual(found["tmp/builder-b/regate.log"]["role"], "BUILDER-B")
        self.assertEqual(found["tmp/checker/suite.out.txt"]["lines"], ["row 1 ok", "row 2 ok", "41 %"])
        self.assertEqual(found["tmp/checker/suite.out.txt"]["role"], "CHECKER-V")
        # a log whose time stands still but whose size grows between two looks is a running job's (a job that holds
        # its log open does not move the time the folder shows)
        with open(folder / "old.log", "a", encoding="utf-8") as handle:
            handle.write("still alive\n")
        os.utime(folder / "old.log", (long_ago, long_ago))
        logs, hidden, scanned, _seconds = watch.scan()
        self.assertIn("tmp/builder-b/old.log", {log["path"].replace("\\", "/") for log in logs})
        # more than three per chat: the newest three, the rest counted
        for index in range(5):
            (folder / f"job{index}.log").write_text(f"job {index}\n", encoding="utf-8")
        logs, hidden, scanned, _seconds = watch.scan()
        self.assertEqual(sum(1 for log in logs if log["role"] == "BUILDER-B"), 3)
        self.assertEqual(hidden, {"BUILDER-B": 4})
        text = self.text_of(self.dash.live_view(self.live(watch)))
        self.assertIn("8 log files written in the last 10 min", text)
        self.assertIn("BUILDER-B: 4 more log files", text)
        self.assertIn("          41 %", text)

    def test_the_log_of_the_row_that_is_running_is_shown_whatever_its_age(self):
        self.write("TASKS.json", {"tasks": []})
        run_dir = self.run_folder("BQ-003", {"rows": ["a.route", "b.route"], "jobs": 1})
        self.job(run_dir / "a.route")
        silent = time.time() - 45 * 60
        os.utime(run_dir / "a.route" / "log.txt", (silent, silent))                      # a router that says nothing for 45 min
        watch = self.dash.LogWatch()
        watch.scan()
        self.assertEqual(watch.result[0], [])
        watch.pinned = tuple(self.live(watch)["pinned"])
        logs = watch.scan()[0]
        self.assertEqual([(log["pinned"], log["role"], log["lines"]) for log in logs], [(True, "CHECKER-B", ["row started", "step 1"])])
        self.assertIn("(row of the running benchmark)", self.text_of(self.dash.live_view(self.live(watch))))

    # ------------------------------------------------------------------ 6: events
    def test_the_last_twenty_events_newest_first_with_times(self):
        tasks = [
            self.task("B-001", "BUILDER-A", "done", claimed_at=self.ago(minutes=90), finished_at=self.ago(minutes=60),
                      note="tests pass", verifications=[{"result": "fail", "by": "CHECKER-V", "time": self.ago(minutes=50), "note": "one point"},
                                                        {"result": "pass", "by": "CHECKER-V", "time": self.ago(minutes=10), "note": "measured again"}],
                      verified={"result": "pass", "by": "CHECKER-V", "time": self.ago(minutes=10), "note": "measured again"}),
            self.task("B-002", "BUILDER-B", "claimed", claimed_at=self.ago(minutes=30)),
            self.task("B-003", "BUILDER-C", "failed", claimed_at=self.ago(minutes=80), finished_at=self.ago(minutes=70), note="KiCad crashed"),
            self.task("B-004", "BUILDER-C", "todo", claimed_at=""),
        ] + [self.task(f"K-1{index:02d}", "CHECKER-V", "done", claimed_at=self.ago(hours=3, minutes=index),
                       finished_at=self.ago(hours=2, minutes=index)) for index in range(12)]
        self.write("TASKS.json", {"tasks": tasks})
        copy = "the new heartbeat format: <TASK>: <what> | <done>/<total> <unit> | ETA <hh:mm>"
        for role, minutes in (("BUILDER-A", 20), ("BUILDER-B", 20), ("COORDINATOR", 5)):
            body = copy if role != "COORDINATOR" else "B-002: question about the layer plan"
            sender = "COORDINATOR" if role != "COORDINATOR" else "BUILDER-B"
            (self.swarm / "inbox" / f"{role}.md").write_bytes(
                (f"# Inbox of {role}\r\n\r\nNewest message at the bottom.\r\n\r\n## {self.ago(hours=9)} | from CHECKER-V\r\n\r\nold news\r\n"
                 f"\r\n## {self.ago(minutes=minutes)} | from {sender}\r\n\r\n{body}\r\nsecond line\r\n").encode("utf-8"))
        events = self.live()["events"]
        self.assertEqual(len(events), 20)
        self.assertEqual([event["time"] for event in events], sorted((event["time"] for event in events), reverse=True))
        head = [(event["kind"], event["text"].split(":")[0]) for event in events[:8]]
        self.assertEqual(head, [("MESSAGE", "BUILDER-B -> COORDINATOR"), ("VERIFIED", "B-001 passed by CHECKER-V"),
                                ("MESSAGE", "COORDINATOR -> BUILDER-A, BUILDER-B"), ("CLAIM", "B-002 by BUILDER-B"),
                                ("VERIFY FAIL", "B-001 FAILED by CHECKER-V"), ("DONE", "B-001 by BUILDER-A"),
                                ("FAIL", "B-003 by BUILDER-C"), ("CLAIM", "B-003 by BUILDER-C")])
        self.assertEqual([event["red"] for event in events[:8]], [False, False, False, False, True, False, True, False])
        self.assertIn("second line", events[0]["text"])
        self.assertNotIn("old news", " ".join(event["text"] for event in events))          # 9 h old: behind the twenty
        lines = self.dash.live_view(self.live())
        text = self.text_of(lines)
        self.assertIn("EVENTS   the last 20, newest first", text)
        self.assertIn(f"{(self.now - timedelta(minutes=5)).strftime('%H:%M')}  MESSAGE", text)

    # ------------------------------------------------------------------ who has not read its inbox
    def test_messages_nobody_has_read_for_ten_minutes_are_named(self):
        """The inbox is the only way to reach a chat (2026-12-01: BUILDER-C had six messages unread for an hour).
        The tab names every role whose oldest unread message is 10 minutes old or more; `tools/swarm.py inbox ROLE`
        keeps the read marker it is measured against."""
        self.write("TASKS.json", {"tasks": [self.task("B-502", "BUILDER-C", "claimed", claimed_at=self.ago(minutes=130))]})
        self.write("HEARTBEAT.json", {"BUILDER-C": {"role": "BUILDER-C", "task": "B-502: placing", "time": self.ago(minutes=1),
                                                    "state": "working", "task_id": "B-502"}})
        (self.swarm / "inbox" / "BUILDER-C.md").write_bytes(
            ("# Inbox of BUILDER-C\r\n\r\n" + "".join(
                f"## {self.ago(minutes=minutes)} | from COORDINATOR\r\n\r\nmessage of {minutes} min ago\r\n\r\n"
                for minutes in (300, 66, 27, 2))).encode("utf-8"))
        (self.swarm / "inbox" / ".BUILDER-C.read").write_text(json.dumps({"count": 1, "time": self.ago(minutes=75)}), encoding="utf-8")
        (self.swarm / "inbox" / "CHECKER-V.md").write_bytes(
            f"# Inbox of CHECKER-V\r\n\r\n## {self.ago(minutes=4)} | from COORDINATOR\r\n\r\nfresh\r\n".encode("utf-8"))
        live = self.live()
        self.assertEqual([(row["role"], row["count"], round(row["age"] / 60)) for row in live["unread"]],
                         [("BUILDER-C", 3, 66), ("CHECKER-V", 1, 4)])
        text = self.text_of(self.dash.live_view(live))
        self.assertIn("not read yet:  BUILDER-C 3 messages in its inbox, the oldest from ", text)
        self.assertIn("(1 h 06 min ago)", text)
        self.assertNotIn("CHECKER-V 1 message", text)                        # four minutes: nothing to say yet
        self.assertEqual(len(live["events"]), 6)                             # the claim and the five messages
        # read by its chat: the line goes
        (self.swarm / "inbox" / ".BUILDER-C.read").write_text(json.dumps({"count": 4, "time": self.ago(minutes=0)}), encoding="utf-8")
        self.assertNotIn("not read yet", self.text_of(self.dash.live_view(self.live())))

    def test_the_whole_text_of_a_file_and_its_last_bytes_are_kept_apart(self):
        path = self.swarm / "inbox" / "BUILDER-A.md"
        path.write_bytes(b"first line\n" + b"x" * 500 + b"\nlast line\n")
        self.dash._LISTINGS.clear()
        self.assertEqual(self.dash.read_once(path, tail=12), "x\nlast line\n")
        self.assertTrue(self.dash.read_once(path).startswith("first line"))
        self.assertEqual(len(self.dash.read_once(path)), 522)
        self.assertEqual(self.dash.read_once(path, tail=12), "x\nlast line\n")        # and the other way round

    # ------------------------------------------------------------------ the window never gets in a writer's way
    def test_a_file_is_opened_once_per_change_and_a_runners_file_only_after_it_has_rested(self):
        opened = []
        real = self.dash.shared_bytes
        self.dash.shared_bytes = lambda path, tail=None: (opened.append(Path(path).name), real(path, tail))[1]
        path = self.swarm / "TASKS.json"
        self.write("TASKS.json", {"tasks": []})
        for _ in range(5):
            self.dash._LISTINGS.clear()
            self.assertEqual(self.dash.read_json_once(path, None), {"tasks": []})
        self.assertEqual(opened, ["TASKS.json"])
        self.write("TASKS.json", {"tasks": [self.task("B-001", "BUILDER-A", "todo")]})
        self.dash._LISTINGS.clear()
        self.assertEqual(len(self.dash.read_json_once(path, None)["tasks"]), 1)
        self.assertEqual(opened, ["TASKS.json", "TASKS.json"])
        fresh = self.runs / "run.json"
        fresh.write_text('{"rows": []}', encoding="utf-8")
        self.dash._LISTINGS.clear()
        self.assertIsNone(self.dash.read_json_once(fresh, None, settle_s=60.0))            # written this second: not opened
        self.assertEqual(opened.count("run.json"), 0)
        rested = time.time() - 120
        os.utime(fresh, (rested, rested))
        self.dash._LISTINGS.clear()
        self.assertEqual(self.dash.read_json_once(fresh, None, settle_s=60.0), {"rows": []})
        self.assertEqual(opened.count("run.json"), 1)
        self.assertIsNone(self.dash.read_once(self.runs / "missing.json"))

    @unittest.skipUnless(os.name == "nt", "the sharing rules of Windows")
    def test_a_log_can_be_deleted_and_its_folder_removed_while_the_window_reads_it(self):
        """What the benchmark runner does to a row folder (rmtree at the start of a row, unlink of its lock) beside a
        reader in a loop: with the window's way of reading none of it fails. (A REPLACE of an open file fails on
        Windows whatever the reader does - that is why a runner's json file is opened once, after it has rested.)"""
        folder = self.root / "tmp" / "row"
        stop = threading.Event()

        def reader():
            while not stop.is_set():
                self.dash.shared_bytes(folder / "log.txt", 4096)
                self.dash.folder_listing(folder, max_age=0.0)

        threads = [threading.Thread(target=reader) for _ in range(2)]
        for thread in threads:
            thread.start()
        failures = []
        try:
            for index in range(300):
                try:
                    folder.mkdir(parents=True, exist_ok=True)
                    with open(folder / "log.txt", "a", encoding="utf-8") as handle:
                        handle.write(f"line {index}\n")
                    if index % 3 == 0:
                        os.unlink(folder / "log.txt")
                    if index % 5 == 0:
                        shutil.rmtree(folder)
                except OSError as error:
                    failures.append(f"{index}: {type(error).__name__}: {error}")
        finally:
            stop.set()
            for thread in threads:
                thread.join()
        self.assertEqual(failures, [])

    def test_small_things(self):
        span = self.dash.span
        self.assertEqual([span(40), span(2700), span(4000), span(200000), span(None)], ["<1 min", "45 min", "1 h 06 min", "2 d 7 h", "?"])
        self.assertEqual(self.dash.log_owner("tmp\\builder\\logs\\x.out"), "BUILDER-A")
        self.assertEqual(self.dash.log_owner("results/runs/BQ-001/a.route/log.txt"), "CHECKER-B")
        names = ["log.txt", "gate_log.txt", "x.log", "x.out", "x.err", "x.out.txt", "stdout_3.txt", "catalog.txt", "x.json", "blog.txt"]
        self.assertEqual([bool(self.dash.LOG_NAME.search(name)) for name in names],
                         [True, True, True, True, True, True, True, False, False, False])

    def test_the_swarm_tab_says_whether_a_job_is_ended_on_low_ram_as_the_tool_says_it(self):
        """The owner's switch of 2026-12-03 22:27 (swarm/LOW_RAM_END.txt; off by default): the window's line and the
        line of `python tools/swarm.py status` agree on ON / OFF for every way the file can be written."""
        def window() -> str:
            self.dash._LISTINGS.clear()
            return self.dash.low_ram_end_line()

        def both() -> tuple:
            said = [line for line in self.swarm_tool("status").splitlines() if line.startswith("low-RAM self-end: ")]
            self.assertEqual(len(said), 1, said)
            return window().split(" (")[0], said[0].split(" (")[0]

        self.assertEqual(window(), "low-RAM self-end: OFF (no file swarm/LOW_RAM_END.txt: no job is ended on low RAM)")
        self.assertEqual(both(), ("low-RAM self-end: OFF", "low-RAM self-end: OFF"))
        cases = [(b"on\n", "ON"), ("on\r\n".encode("utf-16"), "ON"), (b'"ON"\r\n', "ON"), (b"off\n", "OFF"),
                 ("off".encode("utf-16-le"), "OFF"), (b"yes\n", "OFF"), (b"", "OFF"), (b"on now\n", "OFF"),
                 (b"on\noff\n", "OFF"), (b"run\n", "OFF")]
        for content, expected in cases:
            (self.swarm / "LOW_RAM_END.txt").write_bytes(content)
            self.assertEqual(both(), (f"low-RAM self-end: {expected}",) * 2, content)
        self.write("RUNNING.json", {"label": "K-504", "by": "CHECKER-B", "started": self.ago(minutes=5)})
        self.assertEqual(both(), ("low-RAM self-end: ON", "low-RAM self-end: ON"))       # `run`, and a judged run is going
        self.assertIn("says `run`: on only while a judged run is going - one is going", window())
        (self.swarm / "RUNNING.json").unlink()
        for word in ("off", "run", "off", "run", "on", "off", "run", "off"):     # `off` and `run`: the same size, flipped fast
            (self.swarm / "LOW_RAM_END.txt").write_bytes(word.encode("utf-8") + b"\n")
            self.assertEqual(both(), (f"low-RAM self-end: {'ON' if word == 'on' else 'OFF'}",) * 2, word)
            self.assertIn(f"says `{word}`", window())
        (self.swarm / "LOW_RAM_END.txt").unlink()
        self.assertEqual(both(), ("low-RAM self-end: OFF", "low-RAM self-end: OFF"))


if __name__ == "__main__":
    unittest.main()
