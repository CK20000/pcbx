"""
Rules in force (pcbx.designrules), the knowledge base (pcbx.knowledge) and the swarm protocol (tools/swarm.py).
"""
import json
import os
import shutil
import subprocess
import sys
import time
import unittest
import uuid
from datetime import datetime
from pathlib import Path

from pcbx import designrules, knowledge
from pcbx.project import Project

ROOT = Path(__file__).resolve().parent.parent


class RulesInForce(unittest.TestCase):
    """sources/FC/H743_FC/ROUTING_LESSONS.md:9-11: track 0.15 (0.10 minimum), clearance 0.10, via 0.40/0.20,
    0.8 mm for VBAT_PAD / 5V_BEC / 10V_VTX / 10V_RAW, 0.4 mm for 5V_SYS and the 3V3 rails - all from the
    .kicad_dru; the net class says 0.2 / 0.6 and is NOT what DRC enforces (HR-TOOL-02, CASE-031)."""

    @classmethod
    def setUpClass(cls):
        cls.rules = Project.open(ROOT / "boards" / "h743_fc" / "H743_FC.kicad_pro").rules()

    def test_custom_rules_beat_the_net_class(self):
        signal = self.rules.for_net("/SPI1_SCK")
        self.assertEqual((signal.track_width, signal.track_width_min), (0.15, 0.1))
        self.assertEqual(signal.clearance, 0.1)
        self.assertEqual((signal.via_diameter, signal.via_drill), (0.4, 0.2))
        self.assertIn("custom rule", signal.basis["track_width"])
        self.assertEqual(self.rules.classes["Default"]["clearance"], 0.2)          # what a naive reader would take

    def test_supply_widths(self):
        for net in ("/VBAT_PAD", "/5V_BEC", "/10V_VTX", "/Power/10V_RAW"):
            self.assertEqual(self.rules.for_net(net).track_width_min, 0.8, net)
        for net in ("/5V_SYS", "/3V3_MCU", "/Sensors/3V3_IMU1", "/MCU/3V3_A"):
            self.assertEqual(self.rules.for_net(net).track_width_min, 0.4, net)

    def test_usb_pair(self):
        usb = self.rules.for_net("/USB_DP")
        self.assertEqual((usb.track_width, usb.diff_pair_gap), (0.3, 0.18))

    def test_board_values(self):
        self.assertEqual(self.rules.board["hole_clearance"], 0.2)                  # deviation of 2026-11-26
        self.assertEqual(self.rules.board["hole_to_hole"], 0.25)
        self.assertEqual(self.rules.board["edge_clearance"], 0.5)
        self.assertEqual(self.rules.syntax_errors, [])

    def test_pair_rules_of_the_esc(self):
        rules = Project.open(ROOT / "boards" / "esc_rev1" / "foc_g431_rev1.kicad_pro").rules()
        self.assertEqual(rules.syntax_errors, [])
        smd = {"Pad_Type": "SMD"}
        self.assertEqual(rules.clearance("A", "B", type_a="Pad", type_b="Pad", extra_a=smd, extra_b=smd), 0.15)
        self.assertEqual(rules.for_net("GND").netclass, "power")

    def test_condition_language(self):
        tree = designrules.parse_condition("A.NetName == '/Sensors/3V3_*' && (A.Type == 'Via' || !(A.Width < 0.2mm))")
        ctx = {"A": {"NetName": "/Sensors/3V3_IMU1", "Type": "Track", "Width": 0.4}}
        self.assertIs(designrules.evaluate(tree, ctx), True)
        ctx["A"]["Width"] = 0.15
        self.assertIs(designrules.evaluate(tree, ctx), False)
        self.assertEqual(designrules.parse_condition("A.Hole_Size == 12mil")[3], ("lit", 12 * 0.0254))
        unknown = designrules.evaluate(designrules.parse_condition("A.intersectsArea('GROMMET_*')"), {"A": {}})
        self.assertIs(unknown, designrules.UNKNOWN)
        with self.assertRaises(designrules.RuleSyntaxError):
            designrules.parse_condition("A.NetName == ")

    def test_board_without_a_project_uses_kicads_defaults(self):
        rules = Project.open(ROOT / "boards" / "synth_led_2layer" / "synth_led_2layer.kicad_pcb").rules()
        net = rules.for_net("GND")
        self.assertEqual((net.track_width, net.clearance, net.via_diameter, net.via_drill), (0.2, 0.2, 0.6, 0.3))


class KnowledgeBase(unittest.TestCase):
    def test_form(self):
        self.assertEqual(knowledge.problems(), [])

    def test_content_the_owner_asked_for(self):
        kb = knowledge.load()
        self.assertGreaterEqual(len(kb.hard), 35)
        self.assertGreaterEqual(len(kb.cases), 40)
        self.assertEqual(kb.hard_param("HR-SI-03", "max_parallel_mm"), 3.0)
        self.assertEqual(kb.hard_param("HR-SI-04", "pour_clearance_min_mm"), 0.2)
        self.assertEqual(kb.hard_param("HR-SI-04", "island_area_min_mm2"), 1.0)
        self.assertEqual(kb.hard_param("HR-SI-05", "sensitive_to_noisy_min_mm"), 3.0)
        self.assertEqual(kb.hard_param("HR-MFG-01", "via_diameter_min_mm"), 0.4)
        self.assertEqual(kb.hard_param("HR-MFG-02", "neck_run_max_mm"), 2.0)
        self.assertFalse(kb.hard_param("HR-MFG-03", "via_in_pad_allowed"))
        self.assertEqual(kb.hard_param("HR-PWR-05", "rho_solder_ohm_m"), 1.32e-7)
        self.assertTrue(all(rule["origin"] == "notes" for rule in kb.hard.values()))
        self.assertEqual(kb.fast_classes, ["clock_crystal", "high_speed", "diff_pair"])
        self.assertEqual(kb.pref["routing"]["cost_per_net"]["void_mm"], 8.0)          # LAYOUT_NOTES.md:287
        self.assertIn("end_boxed_in", kb.recovery["recipes"])

    def test_formulas_of_the_models(self):
        # the worked examples written beside the formulas in preferences.yaml
        import math
        dT, current = 20.0, 10.0
        area = (117.555 * dT ** -0.913 + 1.15) * current ** (0.84 * dT ** -0.108 + 1.159)
        self.assertAlmostEqual(area, 513.1, delta=0.3)
        h, er, t, w, s = 0.2234, 4.25, 0.035, 0.30, 0.18
        z0 = 87 / math.sqrt(er + 1.41) * math.log(5.98 * h / (0.8 * w + t))
        zdiff = 2 * z0 * (1 - 0.48 * math.exp(-0.96 * s / h))
        self.assertAlmostEqual(zdiff, 90.0, delta=0.3)


class SwarmProtocol(unittest.TestCase):
    """tools/swarm.py on a scratch copy of the swarm folder (PCBX_SWARM_DIR)."""

    def env(self, **more):
        """The environment of a chat's own call: the scratch swarm folder, and nothing a job of tools/job.py sets
        (PCBX_JOB_ID, PCBX_PIDS_FILE - with them a heartbeat is the runner's, and these tests may run inside a job)."""
        env = {key: value for key, value in os.environ.items() if not key.startswith("PCBX_")}
        return dict(env, PCBX_SWARM_DIR=str(self.folder), PCBX_TEST_MEMORY_FILE=str(self.folder / "pc_memory.json"), **more)

    def pc(self, commit, ram=8000):
        """What the PC has free (MB), as the test says it: tools/swarm.py reads the file at every look (D-236)."""
        (self.folder / "pc_memory.json").write_text(json.dumps({"commit_free": commit, "ram_free": ram}), encoding="utf-8")

    def run_swarm(self, *args, expect=0, env=None):
        done = subprocess.run([sys.executable, str(ROOT / "tools" / "swarm.py"), *args], capture_output=True,
                              text=True, env=self.env(**(env or {})))
        self.assertEqual(done.returncode != 0, expect != 0, done.stdout + done.stderr)
        return done.stdout + done.stderr

    def job(self, name, *arguments, code="pass", env=None):
        """tools/job.py run in the scratch chat folder: (exit code, what it printed, the status file as a dict)."""
        chat = self.folder / "chat"
        done = subprocess.run([sys.executable, str(ROOT / "tools" / "job.py"), "run", "--folder", str(chat), "--name", name,
                               *arguments, "--", sys.executable, "-c", code], capture_output=True, text=True,
                              env=self.env(**(env or {})))
        try:
            status = json.loads((chat / "jobs" / f"{name}.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            status = {}
        return done.returncode, done.stdout + done.stderr, status

    def finished_job(self, task_id) -> str:
        """The id of a job of `task_id` that has ended by itself - what a verdict rests on (owner, 2026-12-02 12:42)."""
        code, said, status = self.job(f"v{uuid.uuid4().hex[:6]}", "--task", task_id)
        self.assertEqual(code, 0, said)
        return status["job_id"]

    def verdict(self, task_id, role, result, note):
        return self.run_swarm("verify", task_id, role, result, note, "--job", self.finished_job(task_id))

    def setUp(self):
        self.folder = ROOT / "tmp" / f"swarm_{uuid.uuid4().hex[:8]}"
        (self.folder / "inbox").mkdir(parents=True)
        (self.folder / "locks").mkdir()
        self.pc(commit=20000)

    def tearDown(self):
        shutil.rmtree(self.folder, ignore_errors=True)

    def test_tasks_inbox_heartbeat_queue(self):
        self.run_swarm("add-task", "B-001", "BUILDER-A", "first", "--outputs", "pcbx/a.py")
        self.run_swarm("add-task", "B-002", "BUILDER-B", "second", "--depends", "B-001")
        self.run_swarm("add-task", "K-001", "CHECKER-V", "check", "--depends", "B-001")
        self.assertIn("waits for B-001", self.run_swarm("claim", "B-002", "BUILDER-B", expect=1))
        self.assertIn("belongs to role BUILDER-A", self.run_swarm("claim", "B-001", "BUILDER-B", expect=1))
        self.assertIn("belongs to role BUILDER-A", self.run_swarm("claim", "B-001", "CHECKER-V", expect=1))
        self.run_swarm("claim", "B-001", "BUILDER-A")
        self.assertIn("cannot claim", self.run_swarm("claim", "B-001", "BUILDER-A", expect=1))
        self.run_swarm("done", "B-001", "BUILDER-A", "written and tested")
        self.run_swarm("claim", "K-001", "CHECKER-V")
        tasks = {t["id"]: t for t in json.loads((self.folder / "TASKS.json").read_text(encoding="utf-8"))["tasks"]}
        self.assertEqual((tasks["B-001"]["status"], tasks["K-001"]["status"], tasks["K-001"]["owner"]),
                         ("done", "claimed", "CHECKER-V"))
        self.run_swarm("send", "COORDINATOR", "BUILDER-C", "interface question: units of Board.add_track?")
        unread = self.run_swarm("inbox", "COORDINATOR")
        self.assertIn("1 unread", unread)
        self.assertIn("from BUILDER-C", unread)                    # a role name with a hyphen is a sender
        self.assertIn("0 unread", self.run_swarm("inbox", "COORDINATOR"))
        self.run_swarm("heartbeat", "BUILDER-B", "B-002 backends")
        beats = json.loads((self.folder / "HEARTBEAT.json").read_text(encoding="utf-8"))
        self.assertEqual(beats["BUILDER-B"]["task"], "B-002 backends")
        request = self.run_swarm("bench-request", "BUILDER-A", "router v2", "via cost 25").strip()
        self.assertEqual(request, "BQ-001")
        self.assertIn("only CHECKER-B runs", self.run_swarm("bench-next", "--role", "CHECKER-V", expect=1))
        self.assertIn('"status": "running"', self.run_swarm("bench-next"))
        self.assertIn("busy", self.run_swarm("bench-next", "--role", "CHECKER-B"))
        self.run_swarm("bench-finish", "BQ-001", "done", "results/runs/BQ-001/summary.json", "--score", "41.5")
        queue = json.loads((self.folder / "BENCH_QUEUE.json").read_text(encoding="utf-8"))
        self.assertEqual((queue["requests"][0]["status"], queue["requests"][0]["total_score"]), ("done", 41.5))
        self.assertIn("unknown role", self.run_swarm("heartbeat", "BUILDER-D", "x", expect=1))
        self.assertEqual(list((self.folder / "locks").glob("*.lock")), [])

    def test_a_verdict_rests_only_on_a_job_that_has_ended_and_judged_the_tasks_current_files(self):
        """Owner, 2026-12-02 12:42, rules 1 and 2 (chats died while their jobs went on; B-303 carried a PASS that
        rested on rows of a benchmark that was still running): a verdict names the jobs it rests on; each has an
        END line, ended by itself, is a job of the task and judged the bytes the task's files have NOW."""
        scratch = ROOT / "tmp" / f"verdict_{uuid.uuid4().hex[:8]}"
        scratch.mkdir(parents=True)
        try:
            output = scratch / "module.py"
            output.write_text("value = 1\n", encoding="utf-8")
            name = output.relative_to(ROOT).as_posix()
            self.run_swarm("add-task", "B-001", "BUILDER-A", "a module", "--outputs", name)
            self.run_swarm("add-task", "B-002", "BUILDER-B", "another")
            for task, role in (("B-001", "BUILDER-A"), ("B-002", "BUILDER-B")):
                self.run_swarm("claim", task, role)
                self.run_swarm("done", task, role, "tests pass")
            self.run_swarm("verify-claim", "CHECKER-V", "B-001")
            refused = self.run_swarm("verify", "B-001", "CHECKER-V", "pass", "measured", expect=1)
            self.assertIn("a verdict rests on a job that has ENDED", refused)
            self.assertIn("--job", refused)
            first = self.finished_job("B-001")
            self.assertIn("OK: a verdict on B-001 may rest on", self.run_swarm("job-check", "B-001", "--job", first))
            output.write_text("value = 2\n", encoding="utf-8")              # edited after the job judged it
            refused = self.run_swarm("verify", "B-001", "CHECKER-V", "pass", "measured", "--job", first, expect=1)
            self.assertIn("OTHER BYTES", refused)
            self.assertIn("run it again from the start", refused)
            self.assertIn("OTHER BYTES", self.run_swarm("job-check", "B-001", "--job", first, expect=1))
            foreign = self.finished_job("B-002")                            # a job of another task
            self.assertIn("is a job of B-002, not of B-001",
                          self.run_swarm("verify", "B-001", "CHECKER-V", "fail", "x", "--job", foreign, expect=1))
            code, said, cut = self.job("cut", "--task", "B-001", "--limit-s", "2", code="import time; time.sleep(60)")
            self.assertEqual(code, 124, said)
            self.assertIn("did not end by itself",
                          self.run_swarm("verify", "B-001", "CHECKER-V", "fail", "x", "--job", cut["job_id"], expect=1))
            without = self.folder / "chat" / "jobs" / "B-001_gone_20261202-120000"     # a job that went down: no END line
            without.mkdir(parents=True)
            (without / "log.txt").write_text('START {"job": "B-001_gone_20261202-120000"}\nhalf of the output\n', encoding="utf-8")
            self.assertIn("NO END LINE", self.run_swarm("verify", "B-001", "CHECKER-V", "pass", "x", "--job", str(without), expect=1))
            self.assertNotIn("verified", self.tasks()["B-001"])              # not one of the refused verdicts was written
            second = self.finished_job("B-001")
            said = self.run_swarm("verify", "B-001", "CHECKER-V", "pass", "measured again", "--job", second)
            self.assertIn(f"resting on {second} (END line, exit 0)", said)
            record = self.tasks()["B-001"]
            self.assertEqual([entry["job"] for entry in record["verified"]["jobs"]], [second])
            self.assertEqual(list(record["verified"]["files"]), [name])
            self.assertEqual(record["verifications"][-1]["jobs"], [second])
            # a job that was started before END lines existed: its status file is its end record, and the task's
            # files must not have been written since it started
            old = self.folder / "chat" / "jobs" / "b001old.json"
            old.write_text(json.dumps({"name": "b001old", "started": "2026-12-02T10:00:00", "ended": "2026-12-02T10:05:00",
                                       "why": "ended by itself", "exit_code": 0}), encoding="utf-8")
            self.assertIn("were written AFTER its start", self.run_swarm("job-check", "B-001", "--job", str(old), expect=1))
            morning = time.mktime(time.strptime("2026-12-02 09:00:00", "%Y-%m-%d %H:%M:%S"))
            os.utime(output, (morning, morning))
            self.assertIn("status file (started before END lines existed", self.run_swarm("job-check", "B-001", "--job", str(old)))
            old.write_text(json.dumps({"name": "b001old", "started": "2026-12-02T10:00:00", "why": None}), encoding="utf-8")
            self.assertIn("has NOT ENDED", self.run_swarm("job-check", "B-001", "--job", str(old), expect=1))
            old.write_text(json.dumps({"name": "b001old", "started": "2031-01-01T10:00:00", "ended": "2031-01-01T10:05:00",
                                       "why": "ended by itself", "exit_code": 0}), encoding="utf-8")
            self.assertIn("a copy of the tool", self.run_swarm("job-check", "B-001", "--job", str(old), expect=1))
            # the task's current files may lie in a builder's copy that waits for its move: --tree
            copy = scratch / "copy"
            (copy / Path(name).parent).mkdir(parents=True)
            (copy / name).write_text("value = 3\n", encoding="utf-8")
            code, said, in_copy = self.job("copy", "--task", "B-001", "--tree", str(copy))
            self.assertEqual(code, 0, said)
            self.assertIn("OTHER BYTES", self.run_swarm("job-check", "B-001", "--job", in_copy["job_id"], expect=1))
            self.assertIn("OK:", self.run_swarm("job-check", "B-001", "--job", in_copy["job_id"], "--tree", str(copy)))
        finally:
            shutil.rmtree(scratch, ignore_errors=True)

    def tasks(self):
        return {task["id"]: task for task in json.loads((self.folder / "TASKS.json").read_text(encoding="utf-8"))["tasks"]}

    def test_a_verdict_that_does_not_hold_is_taken_back_and_stays_in_the_record(self):
        self.run_swarm("add-task", "B-001", "BUILDER-A", "work")
        self.run_swarm("claim", "B-001", "BUILDER-A")
        self.run_swarm("done", "B-001", "BUILDER-A", "ok")
        self.run_swarm("verify-claim", "CHECKER-V")
        self.verdict("B-001", "CHECKER-V", "pass", "by the letter")
        self.assertIn("that checker or the coordinator", self.run_swarm("verify-withdraw", "B-001", "CHECKER-B", "x", expect=1))
        said = self.run_swarm("verify-withdraw", "B-001", "CHECKER-V", "it rested on rows of a run that had not ended")
        self.assertIn("taken back", said)
        record = self.tasks()["B-001"]
        self.assertNotIn("verified", record)
        self.assertEqual(record["verifying"]["by"], "CHECKER-V")
        self.assertEqual([(old["result"], old["withdrawn"]["by"]) for old in record["withdrawn_verdicts"]], [("pass", "CHECKER-V")])
        self.assertIn("rows of a run", record["verifications"][-1]["withdrawn"]["why"])
        self.assertIn("VERDICT WITHDRAWN: B-001", self.run_swarm("inbox", "BUILDER-A"))
        self.assertIn("in work: CHECKER-V", self.run_swarm("tasks", "--unverified"))
        self.assertIn("carries no verdict", self.run_swarm("verify-withdraw", "B-001", "COORDINATOR", "again", expect=1))

    def test_the_heartbeat_of_a_runner_is_kept_apart_from_the_chats_own(self):
        """Owner, 2026-12-02 12:42, rule 4: a benchmark runner beat every 5 minutes while its chat was dead, and the
        chat looked alive. The 30-minute rule and the red mark read the heartbeat the chat sends itself."""
        def beat():
            return json.loads((self.folder / "HEARTBEAT.json").read_text(encoding="utf-8"))["CHECKER-B"]

        self.run_swarm("add-task", "K-501", "CHECKER-B", "the full benchmark")
        self.run_swarm("claim", "K-501", "CHECKER-B")
        self.run_swarm("heartbeat", "CHECKER-B", "K-501: starting the run | 0/39 rows | ETA 19:00")
        own = beat()
        said = self.run_swarm("heartbeat", "CHECKER-B", "K-501: benchmark 5/39 rows done (run k501_all), running a.place",
                              env={"PCBX_JOB_ID": "K-501_k501_run_20261202-114517"})
        self.assertIn("RUNNER heartbeat (K-501_k501_run_20261202-114517)", said)
        after = beat()
        self.assertEqual((after["task"], after["time"], after["state"]), (own["task"], own["time"], own["state"]))
        self.assertEqual(after["runner"]["task"], "K-501: benchmark 5/39 rows done (run k501_all), running a.place")
        self.assertEqual(after["runner"]["job"], "K-501_k501_run_20261202-114517")
        self.assertEqual(after["tasks"]["K-501"]["progress"], {"done": 5, "total": 39, "unit": "rows"})   # the bar moves
        for way in ({"env": {"PCBX_PIDS_FILE": "tmp/checker-b/pids.txt"}}, {}):          # a job of before the job ids; --runner
            arguments = ["heartbeat", "CHECKER-B", "K-501: benchmark 6/39 rows done"] + ([] if way else ["--runner"])
            self.assertIn("RUNNER heartbeat", self.run_swarm(*arguments, **way))
            self.assertEqual(beat()["time"], own["time"])
        self.assertIn("(runner)", self.run_swarm("status"))
        time.sleep(1.1)
        self.run_swarm("heartbeat", "CHECKER-B", "K-501: I watch the run")              # the chat itself
        again = beat()
        self.assertNotEqual(again["time"], own["time"])
        self.assertEqual(again["runner"]["task"], "K-501: benchmark 6/39 rows done")     # the runner's stays beside it
        # a chat that is silent for 30 minutes loses its claims whatever its runner says
        data = json.loads((self.folder / "HEARTBEAT.json").read_text(encoding="utf-8"))
        data["CHECKER-B"]["time"] = "2026-12-01T00:00:00+05:30"
        (self.folder / "HEARTBEAT.json").write_text(json.dumps(data), encoding="utf-8")
        tasks = json.loads((self.folder / "TASKS.json").read_text(encoding="utf-8"))
        tasks["tasks"][0]["claimed_at"] = "2026-12-01T00:00:00+05:30"
        (self.folder / "TASKS.json").write_text(json.dumps(tasks), encoding="utf-8")
        self.run_swarm("heartbeat", "CHECKER-B", "K-501: benchmark 7/39 rows done", "--runner")
        self.assertIn("K-501", self.run_swarm("reap"))
        self.assertEqual(self.tasks()["K-501"]["status"], "todo")

    def test_a_third_checker_takes_the_oldest_free_verification_and_no_phase_verdict(self):
        """Owner, 2026-12-02 13:20: CHECKER-V2 joins the pool of the verifications - the oldest free one first, the
        same rules; the phase verdicts stay CHECKER-V's; it has its own inbox and heartbeat."""
        for task, role in (("B-001", "BUILDER-A"), ("B-002", "BUILDER-B")):
            self.run_swarm("add-task", task, role, f"work of {role}", "--phase", "phase1")
            self.run_swarm("claim", task, role)
            self.run_swarm("done", task, role, "ok")
            time.sleep(1.1)
        self.run_swarm("add-task", "K-101", "CHECKER-V", "phase 1 verdict", "--phase", "phase1")
        self.assertIn("VERIFY: 2 verifications wait, the oldest B-001", self.run_swarm("heartbeat", "CHECKER-V2", "started"))
        claimed = self.run_swarm("verify-claim", "CHECKER-V2")
        self.assertIn("B-001 is yours to verify", claimed)
        self.assertIn("results/verify/scripts/v2_<task>.py", claimed)
        self.assertIn("B-001 is being verified by CHECKER-V2", self.run_swarm("verify-claim", "CHECKER-B", "B-001", expect=1))
        self.assertIn("belongs to role CHECKER-V", self.run_swarm("claim", "K-101", "CHECKER-V2", expect=1))
        job = self.finished_job("B-001")
        self.run_swarm("run-start", "K-501 all")                                        # under a judged run it prepares
        self.assertIn("no verdict of CHECKER-V2 while a judged run is going",
                      self.run_swarm("verify", "B-001", "CHECKER-V2", "fail", "one point", "--job", job, expect=1))
        self.run_swarm("run-end")
        self.run_swarm("verify", "B-001", "CHECKER-V2", "fail", "one point", "--job", job)
        refused = self.run_swarm("verify-claim", "CHECKER-V", "B-001", expect=1)       # the same checker looks again
        self.assertIn("B-001 failed with CHECKER-V2", refused)
        self.assertIn("who is not busy", refused)
        self.run_swarm("send", "COORDINATOR", "CHECKER-V2", "CHECKER-V2 to COORDINATOR - a question")
        self.assertIn("from CHECKER-V2", self.run_swarm("inbox", "COORDINATOR"))
        swapped = self.run_swarm("send", "CHECKER-V2", "COORDINATOR", "CHECKER-V2 to COORDINATOR - the wrong way round", expect=1)
        self.assertIn("NOT SENT", swapped)
        self.run_swarm("send", "CHECKER-V2", "COORDINATOR", "COORDINATOR to CHECKER-V2 - welcome")
        unread = self.run_swarm("inbox", "CHECKER-V2")              # its own inbox: the judged run's two messages and mine
        self.assertIn("3 unread", unread)
        self.assertIn("COORDINATOR to CHECKER-V2 - welcome", unread)

    def test_the_list_of_jobs_and_a_job_that_is_forgotten_not_ended(self):
        """Owner, 2026-12-02 13:07, rule 6: swarm/JOBS.json - job id, task, owner chat, command, start time; a chat that
        starts after a drop reads it first."""
        self.assertIn("0 jobs in swarm/JOBS.json", self.run_swarm("jobs"))
        entry = {"job": "B-001_gone_20261202-120000", "task": "B-001", "owner": "CHECKER-V", "name": "gone",
                 "chat_folder": "tmp/checker", "folder": "tmp/checker/jobs/B-001_gone_20261202-120000",
                 "command": "python verify_b001.py", "started": "2026-12-02T12:00:00+05:30", "beat": "2026-12-02T12:00:20+05:30"}
        (self.folder / "JOBS.json").write_text(json.dumps({"schema": 1, "jobs": {entry["job"]: entry}}), encoding="utf-8")
        listed = self.run_swarm("jobs", "--role", "CHECKER-V")
        self.assertIn("1 job in swarm/JOBS.json of CHECKER-V", listed)
        self.assertIn("SILENT - no END line", listed)
        self.assertIn("python verify_b001.py", listed)
        self.assertIn("0 jobs", self.run_swarm("jobs", "--role", "CHECKER-B"))
        self.assertIn("B-001_gone_20261202-120000", self.run_swarm("status"))
        self.assertIn("its own chat or the coordinator", self.run_swarm("jobs", "--forget", entry["job"], "BUILDER-A", expect=1))
        self.assertIn("kept under `lost`", self.run_swarm("jobs", "--forget", entry["job"], "CHECKER-V", "the PC went down"))
        data = json.loads((self.folder / "JOBS.json").read_text(encoding="utf-8"))
        self.assertEqual(data["jobs"], {})
        self.assertEqual([(lost["job"], lost["by"], lost["why"]) for lost in data["lost"]],
                         [(entry["job"], "CHECKER-V", "the PC went down")])
        fresh = dict(entry, job="B-001_alive_20261202-130000", beat=time.strftime("%Y-%m-%dT%H:%M:%S%z"))
        (self.folder / "JOBS.json").write_text(json.dumps({"schema": 1, "jobs": {fresh["job"]: fresh}}), encoding="utf-8")
        self.assertIn("only a job that gives no sign of life", self.run_swarm("jobs", "--forget", fresh["job"], "COORDINATOR", expect=1))

    def test_a_checker_holds_at_most_two_verifications_in_work(self):
        """Owner, 2026-12-02 14:02: CHECKER-V held five verifications and could run one heavy job at a time. As a
        builder holds two claims, a checker holds two verifications in work - one active, one waiting on a job. One
        that is measured to the end and waits only for its stamp (the END of the job it rests on) stays with its
        checker and does not count (D-228)."""
        for number in range(1, 6):
            task = f"B-00{number}"
            self.run_swarm("add-task", task, "BUILDER-A", f"work {number}")
            self.run_swarm("claim", task, "BUILDER-A")
            self.run_swarm("done", task, "BUILDER-A", "ok")
            time.sleep(1.1)
        self.assertIn("B-001 is yours to verify", self.run_swarm("verify-claim", "CHECKER-V"))
        self.assertIn("one at a time", self.run_swarm("verify-claim", "CHECKER-V", expect=1))      # unnamed: the oldest, one
        self.assertIn("B-002 is yours to verify", self.run_swarm("verify-claim", "CHECKER-V", "B-002"))
        refused = self.run_swarm("verify-claim", "CHECKER-V", "B-003", expect=1)
        self.assertIn("CHECKER-V holds 2 verifications in work (B-001, B-002)", refused)
        self.assertIn("at most 2", refused)
        self.assertIn("verify-measured", refused)
        self.assertNotIn("verifying", self.tasks()["B-003"])
        # measured to the end, only the stamp waits: it stays with its checker and frees a place
        self.assertIn("is being verified by CHECKER-V, not by CHECKER-B",
                      self.run_swarm("verify-measured", "B-001", "CHECKER-B", "x", expect=1))
        said = self.run_swarm("verify-measured", "B-001", "CHECKER-V", "the END of job K-501_k501_run (D-224)")
        self.assertIn("does not count against the two", said)
        self.assertIn("now: B-002", said)
        listed = self.run_swarm("tasks", "--unverified")
        self.assertIn("MEASURED by CHECKER-V", listed)
        self.assertIn("the stamp waits for: the END of job K-501_k501_run", listed)
        self.assertIn("B-001 (CHECKER-V, measured)", self.run_swarm("status"))
        self.assertIn("B-003 is yours to verify", self.run_swarm("verify-claim", "CHECKER-V", "B-003"))
        self.assertIn("holds 2 verifications in work (B-002, B-003)", self.run_swarm("verify-claim", "CHECKER-V", "B-004", expect=1))
        self.assertIn("B-001 is being verified by CHECKER-V", self.run_swarm("verify-claim", "CHECKER-V2", "B-001", expect=1))
        # the third checker takes the oldest FREE one; what a checker gives back is free for it
        self.assertIn("B-004 is yours to verify", self.run_swarm("verify-claim", "CHECKER-V2"))
        self.run_swarm("verify-release", "B-003", "CHECKER-V", "to the free queue, notes in results/verify/B-003.md")
        self.assertIn("B-003 is yours to verify", self.run_swarm("verify-claim", "CHECKER-V2", "B-003"))
        self.assertIn("CHECKER-V2 holds 2 verifications in work", self.run_swarm("verify-claim", "CHECKER-V2", "B-005", expect=1))
        # the measured one gets its stamp when its job has ended, and then nothing is left of the mark
        self.verdict("B-001", "CHECKER-V", "pass", "stamped when the job had ended")
        self.assertNotIn("verifying", self.tasks()["B-001"])
        self.assertEqual(self.tasks()["B-001"]["verified"]["result"], "pass")
        # a checker that holds only a measured one is not busy: without a name it gets the oldest free one
        self.verdict("B-002", "CHECKER-V", "pass", "measured")
        self.run_swarm("verify-claim", "CHECKER-V", "B-005")
        self.run_swarm("verify-measured", "B-005", "CHECKER-V", "the END of a job")
        self.run_swarm("add-task", "B-006", "BUILDER-B", "later work")
        self.run_swarm("claim", "B-006", "BUILDER-B")
        self.run_swarm("done", "B-006", "BUILDER-B", "ok")
        self.assertIn("B-006 is yours to verify", self.run_swarm("verify-claim", "CHECKER-V"))

    def test_the_jobs_of_the_chats_together_stay_below_a_sum(self):
        """D-240: ten jobs with 13.6 GB of --max-mb ran at once on 2026-12-02 17:40 - the gate saw the RAM free at each
        start, not what the jobs would take. The --max-mb of all running jobs of the chats together stays at or below
        9 GB (3 GB while a judged run is going); a builder leaves 1.5 GB of it for the checkers while they wait."""
        self.pc(commit=20000, ram=20000)
        stamp = datetime.now().astimezone().isoformat(timespec="seconds")

        def running(*sizes, owner="CHECKER-V2", more=None):
            jobs = {f"job{index}": {"job": f"job{index}", "owner": owner, "name": f"n{index}", "started": stamp,
                                    "beat": stamp, "max_mb": size} for index, size in enumerate(sizes)}
            jobs.update(more or {})
            (self.folder / "JOBS.json").write_text(json.dumps({"schema": 1, "jobs": jobs}), encoding="utf-8")

        running(2000, 2000, 2000, 1500)                                   # 7.5 GB run
        self.assertIn("START:", self.run_swarm("gate", "CHECKER-V", "--max-mb", "1500"))             # 9.0 GB: the bound itself
        refused = self.run_swarm("gate", "CHECKER-V", "--max-mb", "1600", expect=1)
        self.assertIn("NOT YET:", refused)
        self.assertIn("the 4 jobs of the chats that run have --max-mb of 7.3 GB together", refused)
        self.assertIn("above the 8.8 GB the chats may hold together", refused)
        for number in range(1, 5):                                        # four verifications wait for a checker's job
            task = f"B-00{number}"
            self.run_swarm("add-task", task, "BUILDER-A", f"work {number}")
            self.run_swarm("claim", task, "BUILDER-A")
            self.run_swarm("done", task, "BUILDER-A", "ok")
        self.assertIn("a BUILDER may fill while verifications wait", self.run_swarm("gate", "BUILDER-A", "--max-mb", "300", expect=1))
        self.assertIn("START:", self.run_swarm("gate", "CHECKER-V", "--max-mb", "300"))
        # a judged run: 3 GB for the chats together; the run's own jobs are the run and do not count
        self.run_swarm("run-start", "K-501 all")
        runner = {"row": {"job": "row", "owner": "CHECKER-B", "name": "row", "started": stamp, "beat": stamp, "max_mb": None}}
        running(600, 600, 600, 600, more=runner)
        self.assertIn("START:", self.run_swarm("gate", "CHECKER-V", "--max-mb", "600"))
        running(600, 600, 600, 600, 600, more=runner)
        self.assertIn("the chats may hold while a judged run is going", self.run_swarm("gate", "CHECKER-V", "--max-mb", "300", expect=1))
        self.run_swarm("run-end")

    def test_a_larger_job_starts_only_on_the_coordinators_word(self):
        """D-239: above 600 MB while a judged run is going, above 2 GB otherwise, and a heavy job of a chat for light
        work - only on the coordinator's word: for one chat, one task where it names one, some hours. The RAM is asked
        all the same; and a chat's job is at below-normal priority also when no judged run is going."""
        self.run_swarm("add-task", "B-005", "BUILDER-C", "a placer task")
        self.pc(commit=20000, ram=20000)
        self.assertIn("holds at most 2000 MB", self.run_swarm("gate", "BUILDER-C", "--max-mb", "2600", "--task", "B-005", expect=1))
        self.assertIn("at most 3000 MB", self.run_swarm("word", "BUILDER-C", "--max-mb", "3500", "--why", "a row of 3.4 GB", expect=1))
        self.assertIn("needs its line why", self.run_swarm("word", "BUILDER-C", "--max-mb", "2600", expect=1))
        said = self.run_swarm("word", "BUILDER-C", "--max-mb", "2600", "--task", "B-005", "--why", "video_4layer.place holds 2.4 GB")
        self.assertIn("ONE job of up to 2600 MB", said)
        self.assertIn("START:", self.run_swarm("gate", "BUILDER-C", "--max-mb", "2600", "--task", "B-005"))
        self.assertIn("NOT YET:", self.run_swarm("gate", "BUILDER-C", "--max-mb", "2600", expect=1))          # another task
        self.assertIn("NOT YET:", self.run_swarm("gate", "BUILDER-A", "--max-mb", "2600", expect=1))          # another chat
        self.pc(commit=20000, ram=3000)                               # the RAM is asked all the same: 2.6 + 1.0 GB
        self.assertIn("of RAM free to start", self.run_swarm("gate", "BUILDER-C", "--max-mb", "2600", "--task", "B-005", expect=1))
        self.assertIn("BUILDER-C B-005", self.run_swarm("word"))
        # a judged run: a chat for light work gets ONE heavy job on the word, and loses it with the word
        self.run_swarm("run-start", "K-501 all")
        self.pc(commit=20000, ram=20000)
        self.assertIn("holds at most 300 MB", self.run_swarm("gate", "CHECKER-V2", "--max-mb", "1300", expect=1))
        self.run_swarm("word", "CHECKER-V2", "--max-mb", "1300", "--hours", "1", "--why", "B-505's rows do not rest on the run")
        said = self.run_swarm("gate", "CHECKER-V2", "--max-mb", "1300")
        self.assertIn("START:", said)
        self.assertIn("below-normal priority", said)
        self.assertIn("1 word(s) of CHECKER-V2 taken back", self.run_swarm("word", "CHECKER-V2", "off"))
        self.assertIn("NOT YET:", self.run_swarm("gate", "CHECKER-V2", "--max-mb", "1300", expect=1))
        self.run_swarm("run-end")
        self.assertIn("below-normal priority", self.run_swarm("gate", "CHECKER-V", "--max-mb", "300"))

    def test_the_start_gate_counts_ram_and_lets_the_checkers_go_first(self):
        """Owner's proposals of 2026-12-02 14:54 and 16:04 (D-236): verification is the bottleneck - checker jobs first;
        and a job starts when RAM free minus its --max-mb leaves what must stay free: 2.0 GB for the rows of a judged
        run, 1.0 GB otherwise. Commit free is only a floor (the page file grows by itself). A builder needs 1.0 GB
        more while more than 3 verifications wait for a checker's job - unless its task is on the path."""
        for number in range(1, 5):
            task = f"B-00{number}"
            self.run_swarm("add-task", task, "BUILDER-A", f"work {number}")
            self.run_swarm("claim", task, "BUILDER-A")
            self.run_swarm("done", task, "BUILDER-A", "ok")
        self.run_swarm("add-task", "B-009", "BUILDER-C", "the repair a failed verification waits for")
        self.pc(commit=20000, ram=2200)                           # no judged run: 0.3 GB for the job, 1.0 GB stay free
        said = self.run_swarm("gate", "CHECKER-V", "--max-mb", "300")
        self.assertIn("START:", said)
        self.assertIn("checker job", said)
        refused = self.run_swarm("gate", "BUILDER-A", "--max-mb", "300", expect=1)
        self.assertIn("NOT YET:", refused)
        self.assertIn("RAM free 2.15 GB", refused)
        self.assertIn("needs 2.25 GB of RAM free", refused)
        self.assertIn("4 verifications wait for a checker's job", refused)
        self.assertIn("checkers go first", refused)
        self.assertIn("go with the checkers' jobs", self.run_swarm("path", "B-009", "on", "B-004 waits for it"))
        self.assertIn("START:", self.run_swarm("gate", "BUILDER-C", "--max-mb", "300", "--task", "B-009"))
        self.assertIn("NOT YET:", self.run_swarm("gate", "BUILDER-C", "--max-mb", "300", expect=1))     # another job of that chat
        self.assertIn("a builder's again", self.run_swarm("path", "B-009", "off"))
        self.assertIn("NOT YET:", self.run_swarm("gate", "BUILDER-C", "--max-mb", "300", "--task", "B-009", expect=1))
        # two of the four are measured and wait only for their stamp: builders are not held behind the other TWO
        self.run_swarm("verify-claim", "CHECKER-V")
        self.run_swarm("verify-measured", "B-001", "CHECKER-V", "the END of a job")
        self.run_swarm("verify-claim", "CHECKER-V", "B-002")
        self.run_swarm("verify-measured", "B-002", "CHECKER-V", "the END of a job")
        self.assertIn("START:", self.run_swarm("gate", "BUILDER-A", "--max-mb", "300"))
        # a judged run: 2.0 GB of RAM stay free for its rows, a job holds at most 600 MB, the run's own jobs pass
        self.run_swarm("run-start", "K-501 all")
        self.pc(commit=20000, ram=2500)
        refused = self.run_swarm("gate", "CHECKER-V", "--max-mb", "600", expect=1)
        self.assertIn("2.0 GB that stay free for the rows of the judged run", refused)
        self.assertIn("needs 2.54 GB of RAM free", refused)
        self.pc(commit=20000, ram=2700)
        self.assertIn("below-normal priority", self.run_swarm("gate", "CHECKER-V", "--max-mb", "600"))
        self.assertIn("holds at most 600 MB while a judged run is going", self.run_swarm("gate", "CHECKER-V", "--max-mb", "700", expect=1))
        self.assertIn("holds at most 300 MB", self.run_swarm("gate", "CHECKER-V2", "--max-mb", "600", expect=1))
        self.pc(commit=2600, ram=8000)                            # commit free at 2.6 GB holds nobody: it is a floor
        self.assertIn("START:", self.run_swarm("gate", "CHECKER-V", "--max-mb", "600"))
        self.pc(commit=1400, ram=8000)
        self.assertIn("commit free is below the floor of 1.5 GB", self.run_swarm("gate", "CHECKER-V", "--max-mb", "300", expect=1))
        self.pc(commit=100, ram=100)
        self.assertIn("run job", self.run_swarm("gate", "CHECKER-B"))
        self.run_swarm("run-end")
        self.pc(commit=20000, ram=1200)
        self.assertIn("1.0 GB that stay free", self.run_swarm("gate", "CHECKER-V", "--max-mb", "300", expect=1))
        self.pc(commit=20000, ram=1400)
        self.assertIn("START:", self.run_swarm("gate", "CHECKER-V", "--max-mb", "300"))

    def test_the_gate_rule_k701_starts_every_job_at_once_and_keeps_the_gate_for_the_holdout(self):
        """Owner, 2026-12-06 14:08 (D-436): "remove the memory gate as well - start every job at once whatever the free
        RAM; Windows will use the page file. Only the holdout (K-701) keeps the gate." ONE switch, swarm/GATE_RULE.txt,
        asked at every start: without the file the gate is as it was; under `k701` a start is refused only while the
        judged run whose label names K-701 is going - and the bound of light work and the soft cap's RAM floor follow
        the same condition."""
        floors = (
            "import importlib.util\n"
            f"spec = importlib.util.spec_from_file_location('swarm_under_test', r'{ROOT / 'tools' / 'swarm.py'}')\n"
            "module = importlib.util.module_from_spec(spec)\n"
            "spec.loader.exec_module(module)\n"
            "print('FLOORS', module.cap_floor_mb(), module.cap_floor_mb({'label': 'K-517 a step'}),"
            " module.cap_floor_mb({'label': 'K-701 the holdout'}))\n")

        def floors_now():
            return subprocess.run([sys.executable, "-c", floors], capture_output=True, text=True, env=self.env()).stdout

        self.pc(commit=100, ram=100)
        self.assertIn("start gate: ON", self.run_swarm("gate-rule"))                     # no file: the gate as it was
        self.assertIn("NOT YET:", self.run_swarm("gate", "BUILDER-A", "--max-mb", "300", expect=1))
        self.assertIn("FLOORS 2048.0 3072.0 3072.0", floors_now())
        self.assertIn("start gate: OFF", self.run_swarm("gate-rule", "k701"))
        refused = self.run_swarm("gate", "BUILDER-A", "--max-mb", "300", expect=1)       # ONE condition stays: the
        self.assertIn("below the floor of 1.0 GB", refused)                              # floor of commit (D-443)
        self.pc(commit=1100, ram=100)
        self.assertIn("starts at once", self.run_swarm("gate", "BUILDER-A", "--max-mb", "300"))
        self.assertIn("START:", self.run_swarm("gate", "BUILDER-A", "--max-mb", "2900"))   # no bound of its size, no sum,
        self.pc(commit=20000, ram=100)                                                  # and its size is not added
        self.assertIn("FLOORS 0.0 0.0 3072.0", floors_now())
        self.run_swarm("run-start", "K-517 a step of the loop")                          # a judged run, not the holdout's
        self.assertIn("START:", self.run_swarm("gate", "CHECKER-V2", "--max-mb", "2000"))
        code, said, _ = self.job("heavy_1", "--role", "CHECKER-V2", "--max-mb", "2000", "--limit-s", "900")
        self.assertEqual(code, 0, said)                                                  # no bound of light work either
        self.run_swarm("run-end")
        self.run_swarm("run-start", "K-701 the holdout")                                 # the holdout keeps the gate
        self.assertIn("start gate: ON (the holdout's run is going", self.run_swarm("gate-rule"))
        refused = self.run_swarm("gate", "CHECKER-V", "--max-mb", "600", expect=1)
        self.assertIn("2.0 GB that stay free for the rows of the judged run", refused)
        self.pc(commit=20000, ram=8000)
        self.assertIn("holds at most 300 MB", self.run_swarm("gate", "CHECKER-V2", "--max-mb", "600", expect=1))
        self.assertIn("holds at most 600 MB", self.run_swarm("gate", "BUILDER-A", "--max-mb", "700", expect=1))
        code, said, _ = self.job("heavy_2", "--role", "CHECKER-V2", "--max-mb", "2000", "--limit-s", "900")
        self.assertEqual(code, 123, said)
        self.assertIn("light work only", said)
        self.pc(commit=100, ram=100)
        self.assertIn("run job", self.run_swarm("gate", "CHECKER-B"))                    # the run's own jobs pass
        self.run_swarm("run-end")
        self.pc(commit=20000, ram=100)
        self.assertIn("START:", self.run_swarm("gate", "CHECKER-V", "--max-mb", "600"))
        (self.folder / "GATE_RULE.txt").write_text("k701 now\n", encoding="utf-8")       # not exactly the word: on
        self.assertIn("counted as on", self.run_swarm("gate-rule"))
        self.assertIn("NOT YET:", self.run_swarm("gate", "CHECKER-V", "--max-mb", "600", expect=1))
        self.assertIn("start gate: ON", self.run_swarm("gate-rule", "on"))
        self.assertIn("SWITCH", (self.folder / "GATE.log").read_text(encoding="utf-8"))

    def test_a_file_edited_after_its_verification_is_named(self):
        """A 'verified' stamp belongs to the files as they were: `changed` names what was edited afterwards
        (2026-12-01: pcbx/route/exact.py was edited five minutes after its second verification)."""
        scratch = ROOT / "tmp" / f"verified_{uuid.uuid4().hex[:8]}"
        scratch.mkdir(parents=True)
        try:
            output = scratch / "module.py"
            output.write_text("value = 1\n", encoding="utf-8")
            name = output.relative_to(ROOT).as_posix()
            self.run_swarm("add-task", "B-001", "BUILDER-B", "helper", "--outputs", f"{name},{scratch.relative_to(ROOT).as_posix()}")
            self.run_swarm("claim", "B-001", "BUILDER-B")
            self.run_swarm("done", "B-001", "BUILDER-B", "tests pass")
            self.run_swarm("verify-claim", "CHECKER-V")
            self.verdict("B-001", "CHECKER-V", "pass", "own measurement")
            task = json.loads((self.folder / "TASKS.json").read_text(encoding="utf-8"))["tasks"][0]
            self.assertEqual(list(task["verified"]["files"]), [name])            # named twice, kept once
            self.assertIn("0 verified task(s)", self.run_swarm("changed"))
            self.assertNotIn("changed since verification", self.run_swarm("status"))
            output.write_text("value = 2\n", encoding="utf-8")
            listed = self.run_swarm("changed")
            self.assertIn("1 verified task(s)", listed)
            self.assertIn(name, listed)
            self.assertIn("changed since verification: B-001 (1 file(s), verifier CHECKER-V)", self.run_swarm("status"))
            self.assertIn("B-001 is yours to verify", self.run_swarm("verify-claim", "CHECKER-B", "B-001"))   # a second look: either checker
            self.verdict("B-001", "CHECKER-B", "pass", "looked again")
            self.assertIn("0 verified task(s)", self.run_swarm("changed"))
        finally:
            shutil.rmtree(scratch, ignore_errors=True)

    def test_either_checker_verifies_and_the_one_that_is_free_claims_the_oldest(self):
        """Owner, 2026-12-01 23:34 - verification is universal: no fixed verifier; a checker with nothing of its own
        to run claims the OLDEST waiting verification before it starts (no two take the same one); only the claimer
        gives the verdict; a failed one is checked again by the same checker unless it is busy; benchmarks come
        first for CHECKER-B; phase verdicts are CHECKER-V's; from the start of the loop CHECKER-B takes none."""
        def tasks():
            return {t["id"]: t for t in json.loads((self.folder / "TASKS.json").read_text(encoding="utf-8"))["tasks"]}

        def row(task_id):
            return next(line for line in self.run_swarm("tasks", "--unverified").splitlines() if line.startswith(task_id))

        for task, role, phase in (("B-001", "BUILDER-A", "phase1"), ("B-002", "BUILDER-B", "phase3"),
                                  ("B-003", "BUILDER-C", "phase4"), ("B-009", "BUILDER-A", "phase3")):
            self.run_swarm("add-task", task, role, f"work of {role}", "--phase", phase)
        self.run_swarm("add-task", "K-219", "CHECKER-V", "the judge", "--phase", "phase2")
        self.run_swarm("add-task", "K-101", "CHECKER-V", "phase 1 verdict", "--phase", "phase1")
        self.run_swarm("add-task", "K-401", "CHECKER-V", "phase 4 verdict", "--phase", "phase4")
        self.run_swarm("add-task", "K-301", "CHECKER-B", "router benchmark", "--depends", "K-219,B-009", "--phase", "phase3")
        for task, role in (("B-001", "BUILDER-A"), ("B-002", "BUILDER-B"), ("B-003", "BUILDER-C")):
            self.run_swarm("claim", task, role)
            self.run_swarm("done", task, role, "tests pass")
            time.sleep(1.1)                                  # one after the other: the queue is ordered by the time
        listed = self.run_swarm("tasks", "--unverified")
        self.assertIn("3 BUILDER tasks wait for a verification, oldest first", listed)
        self.assertEqual([line.split()[0] for line in listed.splitlines() if line.startswith("B-00")], ["B-001", "B-002", "B-003"])
        self.assertTrue(all("free -" in row(task) for task in ("B-001", "B-002", "B-003")))
        # no verdict without a claim; no fixed verifier any more; a BUILDER claims none
        self.assertIn("nobody has claimed it", self.run_swarm("verify", "B-001", "CHECKER-V", "pass", "x", expect=1))
        self.assertIn("set-verifier is gone", self.run_swarm("set-verifier", "B-001", "CHECKER-B", expect=1))
        self.assertIn("claimed by CHECKER-V or CHECKER-B", self.run_swarm("verify-claim", "BUILDER-A", expect=1))
        # CHECKER-V has a task of its own to run (its phase verdicts rest on tasks that still wait: they do not count)
        refused = self.run_swarm("verify-claim", "CHECKER-V", expect=1)
        self.assertIn("CHECKER-V has a runnable task of its own: K-219", refused)
        self.assertNotIn("K-101", refused)
        self.assertNotIn("K-401", refused)
        self.assertNotIn("VERIFY:", self.run_swarm("heartbeat", "CHECKER-V", "reading the notes", "--state", "waiting"))
        # CHECKER-B waits for K-219 before its benchmark: it is free, is told so, and gets the OLDEST
        said = self.run_swarm("heartbeat", "CHECKER-B", "waiting for the judge", "--state", "waiting")
        self.assertIn("VERIFY: 3 verifications wait, the oldest B-001", said)
        claimed = self.run_swarm("verify-claim", "CHECKER-B")
        self.assertIn("B-001 is yours to verify", claimed)
        self.assertIn("bench/verify/", claimed)
        self.assertIn("results/verify/B-001.md", claimed)
        self.assertNotIn("NOTE", self.run_swarm("heartbeat", "CHECKER-B", "verify B-001: own script | 1/4 boards"))
        self.assertIn("CHECKER-B verifies B-001 (one at a time)", self.run_swarm("verify-claim", "CHECKER-B", expect=1))
        self.assertIn("in work: CHECKER-B since", row("B-001"))
        self.assertIn("B-001 (CHECKER-B)", self.run_swarm("status"))
        # CHECKER-V finishes its own task first, then takes the next one; nobody takes what the other one has
        self.run_swarm("claim", "K-219", "CHECKER-V")
        self.assertIn("CHECKER-V has claimed K-219", self.run_swarm("verify-claim", "CHECKER-V", expect=1))
        self.run_swarm("done", "K-219", "CHECKER-V", "judge repaired")
        self.assertIn("B-001 is being verified by CHECKER-B", self.run_swarm("verify-claim", "CHECKER-V", "B-001", expect=1))
        self.assertIn("B-002 is yours to verify", self.run_swarm("verify-claim", "CHECKER-V"))
        self.assertIn("CHECKER-V has claimed it", self.run_swarm("verify", "B-002", "CHECKER-B", "pass", "x", expect=1))
        self.assertIn("verify-claim CHECKER-V B-003", self.run_swarm("heartbeat", "CHECKER-V", "verify B-003: starting"))
        # a failed verification: back to the BUILDER, then the SAME checker - the other one only while that one is busy
        self.verdict("B-001", "CHECKER-B", "fail", "one accept point fails")
        self.assertNotIn("NOTE", self.run_swarm("heartbeat", "CHECKER-B", "verify B-001: writing the report"))   # its verdict of a moment ago
        self.assertIn("VERIFICATION FAILED: B-001", self.run_swarm("inbox", "BUILDER-A"))
        self.assertIn("VERIFICATION FAILED: B-001", self.run_swarm("inbox", "COORDINATOR"))
        self.assertIn("FAILED with CHECKER-B", row("B-001"))
        self.assertIn("then CHECKER-B again", row("B-001"))
        self.verdict("B-002", "CHECKER-V", "pass", "measured")
        refused = self.run_swarm("verify-claim", "CHECKER-V", "B-001", expect=1)
        self.assertIn("B-001 failed with CHECKER-B", refused)
        self.assertIn("who is not busy", refused)
        self.assertIn("B-003 is yours to verify", self.run_swarm("verify-claim", "CHECKER-V"))       # the oldest FREE one
        self.assertIn("free again", self.run_swarm("verify-release", "B-003", "CHECKER-V", "the BUILDER's hashes are not there yet"))
        self.assertIn("free -", row("B-003"))
        # full benchmarks have priority for CHECKER-B: with one queued it takes no verification - and it is busy,
        # so CHECKER-V may take the one that failed with it
        self.run_swarm("bench-request", "BUILDER-A", "router v2", "x")
        self.assertIn("full benchmarks have priority", self.run_swarm("verify-claim", "CHECKER-B", expect=1))
        taken = self.run_swarm("verify-claim", "CHECKER-V", "B-001")
        self.assertIn("B-001 is yours to verify", taken)
        self.assertIn("it failed with CHECKER-B, who is busy", taken)
        self.verdict("B-001", "CHECKER-V", "pass", "measured on the repaired file")
        record = tasks()["B-001"]
        self.assertEqual([(entry["result"], entry["by"]) for entry in record["verifications"]],
                         [("fail", "CHECKER-B"), ("pass", "CHECKER-V")])
        self.assertNotIn("verifier", record)
        self.assertNotIn("verifying", record)
        rows = [line.split()[:4] for line in self.run_swarm("verified").splitlines() if line.startswith("B-00")]
        self.assertEqual(rows, [["B-001", "BUILDER-A", "CHECKER-B", "fail"], ["B-001", "BUILDER-A", "CHECKER-V", "pass"],
                                ["B-002", "BUILDER-B", "CHECKER-V", "pass"], ["B-003", "BUILDER-C", "-", "waiting"]])
        self.assertEqual([(entry["by"], entry["why"]) for entry in tasks()["B-003"]["verification_released"]],
                         [("CHECKER-V", "the BUILDER's hashes are not there yet")])           # that it was given back is kept
        self.assertIn("by CHECKER-V", self.run_swarm("tasks", "--role", "BUILDER-A"))
        self.assertIn("waits", self.run_swarm("tasks", "--role", "BUILDER-C"))
        # a phase verdict is CHECKER-V's alone
        self.assertIn("belongs to role CHECKER-V", self.run_swarm("claim", "K-101", "CHECKER-B", expect=1))
        # a named verification that is not the oldest is allowed and says so; finished again, a task waits anew
        self.run_swarm("add-task", "B-004", "BUILDER-A", "later work", "--phase", "phase1")
        self.run_swarm("claim", "B-004", "BUILDER-A")
        self.run_swarm("done", "B-004", "BUILDER-A", "ok")
        said = self.run_swarm("verify-claim", "CHECKER-V", "B-004")
        self.assertIn("NOTE (oldest first): the oldest waiting verification is B-003", said)
        self.run_swarm("release", "B-004", "COORDINATOR", "opened again")
        self.assertNotIn("verifying", tasks()["B-004"])
        # with the tasks of a phase verified, its verdict is CHECKER-V's own runnable task - and comes first
        refused = self.run_swarm("verify-claim", "CHECKER-V", expect=1)
        self.assertIn("CHECKER-V has a runnable task of its own: K-101", refused)
        self.assertNotIn("K-401", refused)                           # B-003 of phase 4 still waits
        # the queued benchmark runs and ends: CHECKER-B is free again and takes the oldest free one
        self.run_swarm("bench-next")
        self.assertIn("full benchmarks have priority", self.run_swarm("verify-claim", "CHECKER-B", expect=1))    # running
        self.run_swarm("bench-finish", "BQ-001", "done", "results/runs/BQ-001/summary.json", "--score", "41.5")
        self.assertIn("B-003 is yours to verify", self.run_swarm("verify-claim", "CHECKER-B"))
        self.verdict("B-003", "CHECKER-B", "pass", "measured")
        self.assertIn("a runnable task of its own: K-101, K-401", self.run_swarm("verify-claim", "CHECKER-V", expect=1))
        # CHECKER-B's judged run and, from the start of the improvement loop, no new verification for CHECKER-B
        self.run_swarm("claim", "B-004", "BUILDER-A")
        self.run_swarm("done", "B-004", "BUILDER-A", "ok again")
        self.run_swarm("run-start", "K-301 own")
        self.assertIn("its judged run is going", self.run_swarm("verify-claim", "CHECKER-B", expect=1))
        self.run_swarm("run-end")
        self.assertIn("B-004 is yours to verify", self.run_swarm("verify-claim", "CHECKER-B"))
        self.run_swarm("verify-release", "B-004", "CHECKER-B", "the loop starts")
        self.run_swarm("add-task", "K-502", "CHECKER-V", "phase 5 verdict", "--phase", "phase5")
        self.run_swarm("claim", "K-502", "CHECKER-V")
        self.run_swarm("done", "K-502", "CHECKER-V", "phase 5 verified")
        self.assertIn("the improvement loop has started", self.run_swarm("verify-claim", "CHECKER-B", expect=1))

    def test_a_checker_takes_a_verification_by_name_beside_a_task_of_its_own(self):
        """2026-12-02 01:15: CHECKER-V had K-221 - a task it builds in a copy and cannot finish before K-302 - and the
        tool refused it every verification, the ones K-302 waits for included. BY NAME a checker takes a verification
        beside a task of its own or another verification; without a name the rule of the free checker stands; the
        owner's points 5 and 6 stay closed for CHECKER-B (a benchmark queued or running, its judged run, the loop)."""
        for task, role in (("B-001", "BUILDER-A"), ("B-002", "BUILDER-A"), ("B-003", "BUILDER-B")):
            self.run_swarm("add-task", task, role, f"work of {role}", "--phase", "phase3")
            self.run_swarm("claim", task, role)
            self.run_swarm("done", task, role, "tests pass")
            time.sleep(1.1)
        self.run_swarm("add-task", "K-221", "CHECKER-V", "the judge, built in a copy", "--phase", "phase2")
        self.run_swarm("add-task", "K-301", "CHECKER-B", "router benchmark", "--phase", "phase3")
        # CHECKER-V has a runnable task of its own: no claim without a name, the named one goes and says what lies beside it
        refused = self.run_swarm("verify-claim", "CHECKER-V", expect=1)
        self.assertIn("a runnable task of its own: K-221", refused)
        self.assertIn("verify-claim CHECKER-V <TASK>", refused)
        said = self.run_swarm("verify-claim", "CHECKER-V", "B-002")
        self.assertIn("B-002 is yours to verify", said)
        self.assertIn("NOTE (beside your own work): CHECKER-V has a runnable task of its own: K-221", said)
        self.assertIn("NOTE (oldest first): the oldest waiting verification is B-001", said)
        # its task claimed, and a second verification beside the first: by name, with the note
        self.run_swarm("claim", "K-221", "CHECKER-V")
        said = self.run_swarm("verify-claim", "CHECKER-V", "B-001")
        self.assertIn("B-001 is yours to verify", said)
        self.assertIn("NOTE (beside your own work): CHECKER-V has claimed K-221", said)
        self.assertIn("CHECKER-V has claimed K-221", self.run_swarm("verify-claim", "CHECKER-V", expect=1))
        self.assertNotIn("NOTE", self.run_swarm("heartbeat", "CHECKER-V", "verify B-001: own run on a copy | 1/3 steps"))
        self.verdict("B-001", "CHECKER-V", "pass", "measured")
        self.verdict("B-002", "CHECKER-V", "pass", "measured")
        # CHECKER-B: its claimed benchmark task alone does not close a named claim; its judged run and a queued benchmark do
        self.run_swarm("claim", "K-301", "CHECKER-B")
        self.assertIn("CHECKER-B has claimed K-301", self.run_swarm("verify-claim", "CHECKER-B", expect=1))
        self.run_swarm("run-start", "K-301 own")
        self.assertIn("its judged run is going", self.run_swarm("verify-claim", "CHECKER-B", "B-003", expect=1))
        self.run_swarm("run-end")
        self.run_swarm("bench-request", "BUILDER-A", "router v2", "x")
        self.assertIn("full benchmarks have priority", self.run_swarm("verify-claim", "CHECKER-B", "B-003", expect=1))
        self.run_swarm("bench-next")
        self.run_swarm("bench-finish", "BQ-001", "done", "results/runs/BQ-001/summary.json", "--score", "41.5")
        said = self.run_swarm("verify-claim", "CHECKER-B", "B-003")            # between two runs, K-301 still claimed
        self.assertIn("B-003 is yours to verify", said)
        self.assertIn("NOTE (beside your own work): CHECKER-B has claimed K-301", said)
        # from the start of the improvement loop CHECKER-B takes none, by name or not
        self.run_swarm("verify-release", "B-003", "CHECKER-B", "the loop starts")
        self.run_swarm("add-task", "K-502", "CHECKER-V", "phase 5 verdict", "--phase", "phase5")
        self.run_swarm("claim", "K-502", "CHECKER-V")
        self.run_swarm("done", "K-502", "CHECKER-V", "phase 5 verified")
        self.assertIn("the improvement loop has started", self.run_swarm("verify-claim", "CHECKER-B", "B-003", expect=1))
        self.assertIn("B-003 is yours to verify", self.run_swarm("verify-claim", "CHECKER-V", "B-003"))

    def test_a_judged_run_asks_every_chat_for_a_quiet_pc(self):
        """A row's time limit is wall-clock time: on 2026-12-01 the PC stood at 100 % and rows took 3 to 6 times
        their usual time. CHECKER-B says when a judged run starts and ends; everybody is told, status shows it."""
        self.assertIn("only CHECKER-B runs", self.run_swarm("run-start", "K-301 own", "--role", "BUILDER-A", expect=1))
        self.assertIn("every chat is told", self.run_swarm("run-start", "K-301 route rows, backend own"))
        self.assertIn("a judged run is going already", self.run_swarm("run-start", "another", expect=1))
        self.assertIn("JUDGED RUN GOING since", self.run_swarm("status"))
        told = self.run_swarm("inbox", "BUILDER-C")
        self.assertIn("JUDGED RUN STARTED: K-301 route rows, backend own", told)
        self.assertIn("ONE heavy process per chat", told)
        self.assertIn("0 unread", self.run_swarm("inbox", "CHECKER-B"))          # the runner does not write to itself
        self.assertIn("NOTE (quiet PC)", self.run_swarm("heartbeat", "BUILDER-A", "B-305: tier 1 table"))
        self.assertNotIn("NOTE (quiet PC)", self.run_swarm("heartbeat", "CHECKER-B", "K-301: row 3 of 21"))
        self.assertIn("judged run ended", self.run_swarm("run-end", "21 rows, 2 h 40 min"))
        self.assertNotIn("JUDGED RUN GOING", self.run_swarm("status"))
        self.assertIn("JUDGED RUN ENDED", self.run_swarm("inbox", "BUILDER-C"))
        self.assertIn("no judged run is going", self.run_swarm("run-end", expect=1))

    def test_the_names_of_the_first_two_chats_still_work(self):
        """BUILDER = BUILDER-A and CHECKER = CHECKER-V (the chats that started before the swarm change)."""
        self.run_swarm("add-task", "B-001", "BUILDER-A", "first")
        claimed = self.run_swarm("claim", "B-001", "BUILDER")
        self.assertIn("NOTE: role BUILDER is now BUILDER-A", claimed)
        self.run_swarm("done", "B-001", "BUILDER", "ok")
        task = json.loads((self.folder / "TASKS.json").read_text(encoding="utf-8"))["tasks"][0]
        self.assertEqual((task["status"], task["owner"]), ("done", "BUILDER-A"))
        self.run_swarm("heartbeat", "CHECKER", "K-204")
        beats = json.loads((self.folder / "HEARTBEAT.json").read_text(encoding="utf-8"))
        self.assertEqual(list(beats), ["CHECKER-V"])
        # an entry written by a still-running old process under the old name moves to the new one
        beats["BUILDER"] = dict(beats["CHECKER-V"], role="BUILDER", task="old process")
        (self.folder / "HEARTBEAT.json").write_text(json.dumps(beats), encoding="utf-8")
        self.run_swarm("heartbeat", "COORDINATOR", "looking")
        beats = json.loads((self.folder / "HEARTBEAT.json").read_text(encoding="utf-8"))
        self.assertEqual(sorted(beats), ["BUILDER-A", "CHECKER-V", "COORDINATOR"])
        self.assertEqual(beats["BUILDER-A"]["task"], "old process")
        self.run_swarm("send", "CHECKER", "COORDINATOR", "you are CHECKER-V now")
        self.assertTrue((self.folder / "inbox" / "CHECKER-V.md").exists())
        self.assertFalse((self.folder / "inbox" / "CHECKER.md").exists())
        self.assertIn("1 unread", self.run_swarm("inbox", "CHECKER-V"))

    def test_a_failed_verification_and_a_task_opened_again(self):
        self.run_swarm("add-task", "B-001", "BUILDER-C", "placement model")
        self.run_swarm("claim", "B-001", "BUILDER-C")
        self.assertIn("only a done task", self.run_swarm("verify-claim", "CHECKER-V", "B-001", expect=1))
        self.assertIn("only a done task", self.run_swarm("verify", "B-001", "CHECKER-V", "pass", "x", expect=1))
        self.run_swarm("done", "B-001", "BUILDER-C", "tests pass")
        self.assertIn("B-001", self.run_swarm("tasks", "--unverified"))
        self.assertIn("to verify, oldest first (a free checker claims the first free one): B-001", self.run_swarm("status"))
        self.assertIn("is given by CHECKER-V or CHECKER-B", self.run_swarm("verify", "B-001", "BUILDER-A", "pass", "x", expect=1))
        self.run_swarm("verify-claim", "CHECKER-V")
        self.verdict("B-001", "CHECKER-V", "fail", "2 of 10 moved parts 0.2 mm off")
        told = self.run_swarm("inbox", "BUILDER-C")
        self.assertIn("VERIFICATION FAILED: B-001", told)
        self.assertIn("from CHECKER-V", told)
        self.assertIn("VERIFICATION FAILED: B-001", self.run_swarm("inbox", "COORDINATOR"))
        status = self.run_swarm("status")
        self.assertIn("VERIFICATION FAILED: B-001", status)
        self.assertIn("B-001 (FAILED with CHECKER-V)", status)
        # repaired in place: the same checker claims it again by its name and passes it
        self.assertIn("no verification waits that is free", self.run_swarm("verify-claim", "CHECKER-V", expect=1))
        self.run_swarm("verify-claim", "CHECKER-V", "B-001")
        self.verdict("B-001", "CHECKER-V", "fail", "still 1 of 10")
        # the coordinator opens it again; finished again, it waits again - for whoever is free
        self.run_swarm("release", "B-001", "COORDINATOR", "opened again after the failed verification")
        self.run_swarm("claim", "B-001", "BUILDER-C")
        self.run_swarm("done", "B-001", "BUILDER-C", "fixed")
        self.assertIn("free -", self.run_swarm("tasks", "--unverified"))
        self.run_swarm("verify-claim", "CHECKER-B")
        self.verdict("B-001", "CHECKER-B", "pass", "10 of 10 within 0.001 mm")
        self.assertNotIn("B-001", self.run_swarm("tasks", "--unverified"))
        self.assertIn("done verified", self.run_swarm("tasks", "--role", "BUILDER-C"))
        # the coordinator may give a verdict itself (it has no claim to make)
        self.run_swarm("add-task", "B-002", "BUILDER-B", "a helper")
        self.run_swarm("claim", "B-002", "BUILDER-B")
        self.run_swarm("done", "B-002", "BUILDER-B", "tests pass")
        self.verdict("B-002", "COORDINATOR", "pass", "re-run by the coordinator")

    def test_the_improvement_loop(self):
        """Tasks L-7xx: open when phase 5 is verified, one after the other per BUILDER, closed by the coordinator."""
        self.run_swarm("add-task", "B-601", "BUILDER-C", "plugin")
        self.run_swarm("add-task", "K-502", "CHECKER-V", "verify phase 5")
        self.run_swarm("add-task", "C-700", "COORDINATOR", "close the loop")
        self.run_swarm("add-task", "K-701", "CHECKER-B", "final holdout", "--depends", "C-700")
        for task_id, role in (("L-701", "BUILDER-A"), ("L-702", "BUILDER-B"), ("L-703", "BUILDER-C")):
            self.run_swarm("add-task", task_id, role, "improvement loop", "--depends", "K-502")
        self.assertIn("starts when phase 5 is verified (K-502)", self.run_swarm("status"))
        self.assertIn("waits for K-502", self.run_swarm("claim", "L-701", "BUILDER-A", expect=1))
        self.run_swarm("claim", "K-502", "CHECKER-V")
        self.run_swarm("done", "K-502", "CHECKER-V", "phase 5 verified")
        self.assertIn("improvement loop: OPEN", self.run_swarm("status"))
        # a BUILDER with a phase task left does that first
        self.assertIn("still has phase work (B-601)", self.run_swarm("claim", "L-703", "BUILDER-C", expect=1))
        self.run_swarm("claim", "L-701", "BUILDER-A")
        self.run_swarm("loop-verdict", "L-701", "kept", "score 61.20 -> 62.05")
        self.assertIn("has its verdict already", self.run_swarm("loop-verdict", "L-701", "reverted", "x", expect=1))
        self.assertIn("your next loop task: L-704", self.run_swarm("done", "L-701", "BUILDER-A", "kept"))
        self.assertNotIn("L-701", self.run_swarm("tasks", "--unverified"))        # judged by the benchmark
        current = {"BUILDER-A": "L-704", "BUILDER-B": "L-702"}
        for index, role in enumerate(["BUILDER-B", "BUILDER-A", "BUILDER-B", "BUILDER-A", "BUILDER-B"], 1):
            self.run_swarm("claim", current[role], role)
            said = self.run_swarm("loop-verdict", current[role], "withdrawn" if index == 2 else "reverted", f"no gain {index}")
            self.assertIn(f"{index} in a row without gain", said)
            self.assertEqual("CLOSE THE LOOP" in said, index == 5)
            current[role] = self.run_swarm("done", current[role], role, "no gain").split("your next loop task: ")[1].split()[0]
        self.assertIn("<-- CLOSE IT", self.run_swarm("status"))
        self.assertIn("waits for C-700", self.run_swarm("claim", "K-701", "CHECKER-B", expect=1))
        closed = json.loads(self.run_swarm("loop-close", "5 loop tasks in a row without gain"))
        self.assertEqual(sorted(closed["removed"]), sorted(["L-703", current["BUILDER-A"], current["BUILDER-B"]]))
        self.assertIn("improvement loop: CLOSED", self.run_swarm("status"))
        self.run_swarm("claim", "K-701", "CHECKER-B")                              # the final holdout is released

    def test_the_deadline_ends_the_loop_by_itself(self):
        self.run_swarm("add-task", "K-502", "CHECKER-V", "verify phase 5")
        self.run_swarm("add-task", "L-701", "BUILDER-A", "improvement loop", "--depends", "K-502")
        self.run_swarm("add-task", "L-702", "BUILDER-B", "improvement loop", "--depends", "K-502")
        self.run_swarm("claim", "K-502", "CHECKER-V")
        self.run_swarm("done", "K-502", "CHECKER-V", "ok")
        self.run_swarm("claim", "L-701", "BUILDER-A")
        data = json.loads((self.folder / "TASKS.json").read_text(encoding="utf-8"))
        # NO deadline by default: the owner lifted his date of 2026-12-03 12:00 on that day at 00:24 (D-271, D-314)
        self.assertEqual(data["loop"]["deadline"], "")
        self.assertIn("no deadline is set", self.run_swarm("status"))
        self.assertIn("improvement loop: OPEN", self.run_swarm("status"))
        data["loop"]["deadline"] = "2026-01-01T00:00:00+05:30"
        (self.folder / "TASKS.json").write_text(json.dumps(data), encoding="utf-8")
        self.assertIn("deadline", self.run_swarm("claim", "L-702", "BUILDER-B", expect=1))
        self.assertNotIn("your next loop task", self.run_swarm("done", "L-701", "BUILDER-A", "in flight at the deadline"))
        self.assertIn("CLOSED", self.run_swarm("status"))

    def test_a_date_in_the_loop_record_is_said_in_the_status_and_an_empty_one_never_closes_the_loop(self):
        """D-314: no deadline stands until the owner names one; the loop record of TASKS.json holds it."""
        self.run_swarm("add-task", "K-502", "CHECKER-V", "verify phase 5")
        self.run_swarm("add-task", "L-701", "BUILDER-A", "improvement loop", "--depends", "K-502")
        self.run_swarm("claim", "K-502", "CHECKER-V")
        self.run_swarm("done", "K-502", "CHECKER-V", "ok")
        said = self.run_swarm("status")
        self.assertIn("improvement loop: OPEN", said)
        self.assertIn("closes after 5 in a row; no deadline is set", said)
        self.assertNotIn(" or at ", said.split("improvement loop:")[1].splitlines()[0])
        data = json.loads((self.folder / "TASKS.json").read_text(encoding="utf-8"))
        data.setdefault("loop", {})["deadline"] = "2099-12-31T23:59:00+05:30"     # `status` writes no loop record
        (self.folder / "TASKS.json").write_text(json.dumps(data), encoding="utf-8")
        said = self.run_swarm("status")
        self.assertIn("closes after 5 in a row or at 2099-12-31 23:59", said)
        self.assertIn("improvement loop: OPEN", said)
        self.run_swarm("claim", "L-701", "BUILDER-A")

    def test_claim_before_you_start_and_the_heartbeat_names_the_claimed_task(self):
        """The owner's rule of 2026-12-01: `heartbeat` says so when the text and the claims do not match."""
        self.run_swarm("add-task", "K-206", "CHECKER-V", "loop checks")
        self.run_swarm("add-task", "B-105", "BUILDER-A", "rules engine")
        self.run_swarm("add-task", "K-211", "CHECKER-B", "runner")
        said = self.run_swarm("heartbeat", "CHECKER-V", "K-206: measuring ESC loops")
        self.assertIn("NOTE (claim before you start)", said)
        self.assertIn("claim K-206 CHECKER-V", said)
        self.assertIn("CHECKER-V: your heartbeat says you work on K-206", self.run_swarm("claims"))
        self.assertIn("CLAIM RULE CHECKER-V", self.run_swarm("status"))
        self.run_swarm("claim", "K-206", "CHECKER-V")
        self.assertNotIn("NOTE", self.run_swarm("heartbeat", "CHECKER-V", "K-206: measuring ESC loops"))
        self.assertIn("names none of them", self.run_swarm("heartbeat", "CHECKER-V", "reading the notes"))
        self.run_swarm("claim", "B-105", "BUILDER-A")
        self.run_swarm("done", "B-105", "BUILDER-A", "tests pass")
        self.assertNotIn("NOTE", self.run_swarm("heartbeat", "BUILDER-A", "B-105 done; writing the state file"))
        said = self.run_swarm("heartbeat", "CHECKER-V", "verify B-105: recomputing the widths")     # not claimed
        self.assertIn("verify-claim CHECKER-V B-105", said)
        self.assertIn("you have no claimed task", self.run_swarm("heartbeat", "BUILDER-B", "trying freerouting on a board"))
        self.run_swarm("bench-request", "BUILDER-A", "router v2", "x")
        self.assertNotIn("NOTE", self.run_swarm("heartbeat", "CHECKER-B", "BQ-001: 12 of 39 rows"))
        self.assertIn("claim K-211 CHECKER-B", self.run_swarm("heartbeat", "CHECKER-B", "K-211 preparation"))
        self.assertNotIn("NOTE", self.run_swarm("heartbeat", "BUILDER-C", "nothing claimable", "--state", "waiting"))
        left = self.run_swarm("claims")
        self.assertIn("BUILDER-B", left)
        self.assertIn("CHECKER-B", left)
        self.assertNotIn("BUILDER-A", left)
        self.assertNotIn("BUILDER-C", left)

    def test_a_task_id_with_a_letter_after_its_number_is_a_task_of_its_own(self):
        """The owner's order of 2026-12-02 10:56 names a repair task B-504R. The heartbeat of the builder that
        claimed it is read as B-504R - not as no task at all, and not as the next id that stands in the text - and
        B-504 beside it stays B-504."""
        def beat(role):
            return json.loads((self.folder / "HEARTBEAT.json").read_text(encoding="utf-8"))[role]

        self.run_swarm("add-task", "B-504", "BUILDER-C", "the block loop without the router")
        self.run_swarm("add-task", "B-504R", "BUILDER-C", "the repair of B-504", "--depends", "B-504")
        self.run_swarm("add-task", "K-501", "CHECKER-B", "full benchmark")
        self.run_swarm("claim", "B-504", "BUILDER-C")
        self.run_swarm("done", "B-504", "BUILDER-C", "18 place rows")
        self.run_swarm("claim", "B-504R", "BUILDER-C")
        said = self.run_swarm("heartbeat", "BUILDER-C",
                              "B-504R: the measure made cheap, in my copy (into the tree after K-501) | 2/6 steps | ETA 14:30")
        self.assertNotIn("NOTE", said)
        self.assertIn("[B-504R: 2/6 steps, ETA 14:30]", said)
        entry = beat("BUILDER-C")
        self.assertEqual(entry["task_id"], "B-504R")
        self.assertEqual(entry["tasks"]["B-504R"]["progress"], {"done": 2, "total": 6, "unit": "steps"})
        self.assertNotIn("BUILDER-C", self.run_swarm("claims"))
        # the task without the letter is still itself: a checker that names it has to claim ITS verification
        said = self.run_swarm("heartbeat", "CHECKER-V", "verify B-504: the 17 rows part by part")
        self.assertIn("verify-claim CHECKER-V B-504", said)
        self.assertNotIn("B-504R", said)
        self.assertEqual(beat("CHECKER-V")["task_id"], "B-504")
        # and the repair is verified like any finished BUILDER task
        self.run_swarm("done", "B-504R", "BUILDER-C", "the suites pass in the copy; moved in one step")
        waiting = self.run_swarm("tasks", "--unverified")
        self.assertIn("B-504R", waiting)
        self.assertIn("B-504 ", waiting)

    def test_stale_lock_is_taken_over_and_logged(self):
        lock = self.folder / "locks" / "TASKS.json.lock"
        lock.write_text(json.dumps({"owner": "BUILDER-A", "time": "2026-01-01T00:00:00+00:00", "file": "TASKS.json"}))
        self.run_swarm("add-task", "C-001", "COORDINATOR", "after a stale lock")
        self.assertIn("took over stale lock", (self.folder / "locks" / "takeover.log").read_text(encoding="utf-8"))

    def test_a_heartbeat_says_how_far_a_countable_job_is(self):
        """Owner's order of 2026-12-01 21:57: '<TASK>: <what> | <done>/<total> <unit> | ETA <hh:mm>' - written into
        the text or given as --progress / --eta; a heartbeat without them is as valid as before. The entry keeps
        what was read and, per task, when its count last changed (the dashboard's Live tab reads both)."""
        def beat(role):
            return json.loads((self.folder / "HEARTBEAT.json").read_text(encoding="utf-8"))[role]

        self.run_swarm("add-task", "K-301", "CHECKER-B", "router benchmark")
        self.run_swarm("add-task", "K-300", "CHECKER-B", "external routers")
        self.run_swarm("claim", "K-301", "CHECKER-B")
        self.run_swarm("claim", "K-300", "CHECKER-B")
        said = self.run_swarm("heartbeat", "CHECKER-B", "K-301: preparing the snapshot")          # the old format
        self.assertNotIn("NOTE", said)
        self.assertNotIn("[", said)
        entry = beat("CHECKER-B")
        self.assertEqual((entry["task"], entry["task_id"]), ("K-301: preparing the snapshot", "K-301"))
        self.assertNotIn("progress", entry)
        self.assertNotIn("eta", entry)
        said = self.run_swarm("heartbeat", "CHECKER-B", "K-301: own backend | 12/39 rows | ETA 23:40")   # in the text
        self.assertIn("[K-301: 12/39 rows, ETA 23:40]", said)
        entry = beat("CHECKER-B")
        self.assertEqual(entry["progress"], {"done": 12, "total": 39, "unit": "rows"})
        self.assertEqual((entry["eta"], entry["eta_at"][11:16]), ("23:40", "23:40"))
        first = entry["tasks"]["K-301"]["changed"]
        self.assertEqual(first, entry["time"])
        time.sleep(1.1)
        self.run_swarm("heartbeat", "CHECKER-B", "K-301: own backend", "--progress", "12/39 rows", "--eta", "23:40")
        entry = beat("CHECKER-B")                                                                 # through the flags
        self.assertEqual(entry["task"], "K-301: own backend | 12/39 rows | ETA 23:40")
        self.assertEqual(entry["tasks"]["K-301"]["changed"], first)             # the same count is no change
        self.assertNotEqual(entry["time"], first)
        self.run_swarm("heartbeat", "CHECKER-B", "K-301: own backend", "--progress", "13 of 39 rows")
        entry = beat("CHECKER-B")
        self.assertEqual(entry["task"], "K-301: own backend | 13/39 rows")
        self.assertEqual(entry["tasks"]["K-301"]["changed"], entry["time"])     # another count is one
        self.assertNotIn("eta", entry)                                           # and the old ETA is not carried on
        # the other claimed task is named: what was known of the first one stays, with the time it was said
        self.run_swarm("heartbeat", "CHECKER-B", "K-300: regate | 5/73 boards")
        entry = beat("CHECKER-B")
        self.assertEqual((entry["task_id"], entry["progress"]["total"]), ("K-300", 73))
        self.assertEqual(entry["tasks"]["K-301"]["progress"], {"done": 13, "total": 39, "unit": "rows"})
        self.assertNotEqual(entry["tasks"]["K-301"]["reported"], "")
        # the benchmark runner's own sentences are read: ONE count with a unit of rows, boards, tests or runs
        self.run_swarm("heartbeat", "CHECKER-B", "K-301: benchmark 14/39 rows done, running foc_g431.route")
        self.assertEqual(beat("CHECKER-B")["progress"], {"done": 14, "total": 39, "unit": "rows"})
        for no_count in ("K-301: E1 85/146 items failed on 2 boards; 3/4 rows and 5/6 tests",
                         "K-301: the files of 2026/12/01 | 2026/12/01 | nothing countable | 0/0 rows"):
            self.run_swarm("heartbeat", "CHECKER-B", no_count)
            self.assertNotIn("progress", beat("CHECKER-B"), no_count)
        # a flag that cannot be read never costs the heartbeat
        said = self.run_swarm("heartbeat", "CHECKER-B", "K-301: own backend", "--progress", "many", "--eta", "25:10")
        self.assertEqual(said.count("NOTE (format)"), 2)
        self.assertEqual(beat("CHECKER-B")["task"], "K-301: own backend")
        # `wait` says the same text again: what was read from it stays
        self.run_swarm("heartbeat", "CHECKER-B", "K-301: own backend | 20/39 rows | ETA 23:40")
        changed = beat("CHECKER-B")["tasks"]["K-301"]["changed"]
        self.run_swarm("wait", "CHECKER-B", "--timeout", "2")
        entry = beat("CHECKER-B")
        self.assertEqual((entry["state"], entry["progress"]["done"], entry["eta"]), ("waiting", 20, "23:40"))
        self.assertEqual(entry["tasks"]["K-301"]["changed"], changed)

    def test_a_builder_holds_at_most_two_claims_and_a_release_adds_its_one_line(self):
        """Owner's order of 2026-12-02 08:16: BUILDER-A held four claims and BUILDER-C three while their oldest tasks
        did not move. A builder holds at most two - one active, one waiting on a run; a claim that cannot move goes
        back to todo with one line why, and that line is ADDED to the task's note."""
        for number in (1, 2, 3):
            self.run_swarm("add-task", f"B-90{number}", "BUILDER-A", f"task {number}", "--note", f"the note of task {number}")
        self.run_swarm("add-task", "B-911", "BUILDER-B", "another builder's task")
        self.run_swarm("claim", "B-901", "BUILDER-A")
        self.run_swarm("claim", "B-902", "BUILDER-A")
        refused = self.run_swarm("claim", "B-903", "BUILDER-A", expect=1)
        self.assertIn("holds 2 claims (B-901, B-902)", refused)
        self.assertIn("at most 2", refused)
        self.assertIn("release <TASK> BUILDER-A", refused)
        self.run_swarm("claim", "B-911", "BUILDER-B")                       # the count is per builder
        self.assertIn("one line why", self.run_swarm("release", "B-902", "BUILDER-A", expect=1))
        self.run_swarm("release", "B-902", "BUILDER-A", "waits for the judge change K-221; nothing of mine to do")
        tasks = {t["id"]: t for t in json.loads((self.folder / "TASKS.json").read_text(encoding="utf-8"))["tasks"]}
        self.assertEqual((tasks["B-902"]["status"], tasks["B-902"]["owner"]), ("todo", ""))
        self.assertTrue(tasks["B-902"]["note"].startswith("the note of task 2 | released "), tasks["B-902"]["note"])
        self.assertIn("by BUILDER-A: waits for the judge change K-221", tasks["B-902"]["note"])
        self.run_swarm("claim", "B-903", "BUILDER-A")                       # two again
        self.run_swarm("done", "B-901", "BUILDER-A", "finished")
        self.run_swarm("claim", "B-902", "BUILDER-A")                       # a finished task frees its place
        self.run_swarm("add-task", "B-904", "BUILDER-A", "one more")
        self.assertIn("holds 2 claims (B-902, B-903)", self.run_swarm("claim", "B-904", "BUILDER-A", expect=1))

    def test_a_checker_takes_a_verification_older_than_six_hours_before_a_new_task_of_its_own(self):
        """Owner's order of 2026-12-02 08:16: B-302 had waited 24 h for its verification. Neither checker starts a new
        task of its own while a waiting verification that nobody has taken is older than 6 h; one in work does not
        hold it, a young one does not, and CHECKER-B is free of it once the improvement loop runs."""
        self.run_swarm("add-task", "B-801", "BUILDER-B", "old work")
        self.run_swarm("add-task", "B-802", "BUILDER-C", "young work")
        self.run_swarm("add-task", "K-801", "CHECKER-V", "a task of the checker's own")
        self.run_swarm("add-task", "K-802", "CHECKER-B", "a task of the other checker's own")
        self.run_swarm("add-task", "K-502", "CHECKER-V", "phase 5 verdict")
        for task_id, role in (("B-801", "BUILDER-B"), ("B-802", "BUILDER-C")):
            self.run_swarm("claim", task_id, role)
            self.run_swarm("done", task_id, role, "written")
        import datetime
        path = self.folder / "TASKS.json"

        def set_finished(task_id, hours_ago):
            data = json.loads(path.read_text(encoding="utf-8"))
            moment = datetime.datetime.now().astimezone() - datetime.timedelta(hours=hours_ago)
            for task in data["tasks"]:
                if task["id"] == task_id:
                    task["finished_at"] = moment.isoformat(timespec="seconds")
            path.write_text(json.dumps(data), encoding="utf-8")

        set_finished("B-801", 5.5)
        self.run_swarm("claim", "K-802", "CHECKER-B")                       # nothing older than 6 h waits
        self.run_swarm("release", "K-802", "CHECKER-B", "only tried")
        set_finished("B-801", 7)
        refused = self.run_swarm("claim", "K-801", "CHECKER-V", expect=1)
        self.assertIn("B-801 (7 h)", refused)
        self.assertNotIn("B-802", refused)
        self.assertIn("verify-claim CHECKER-V B-801", refused)
        self.assertIn("B-801", self.run_swarm("claim", "K-802", "CHECKER-B", expect=1))
        # a checker with a runnable task of its own may take the OLD one without naming it
        self.assertIn("B-801", self.run_swarm("verify-claim", "CHECKER-B"))
        self.run_swarm("claim", "K-801", "CHECKER-V")                       # it is in work now: nobody is held
        self.verdict("B-801", "CHECKER-B", "pass", "measured")
        set_finished("B-802", 9)
        self.assertIn("B-802", self.run_swarm("claim", "K-802", "CHECKER-B", expect=1))
        # ... and once the loop runs (K-502 done), CHECKER-B takes no verification and is not held by one
        self.run_swarm("verify-claim", "CHECKER-V", "B-802")
        self.verdict("B-802", "CHECKER-V", "pass", "measured")
        self.run_swarm("add-task", "B-803", "BUILDER-A", "late work")
        self.run_swarm("claim", "B-803", "BUILDER-A")
        self.run_swarm("done", "B-803", "BUILDER-A", "written")
        set_finished("B-803", 8)
        self.assertIn("B-803", self.run_swarm("claim", "K-502", "CHECKER-V", expect=1))
        self.run_swarm("verify-claim", "CHECKER-V", "B-803")
        self.run_swarm("verify-release", "B-803", "CHECKER-V", "to open the loop in this test")
        data = json.loads(path.read_text(encoding="utf-8"))
        for task in data["tasks"]:
            if task["id"] == "K-502":
                task.update(status="done", owner="CHECKER-V")
        path.write_text(json.dumps(data), encoding="utf-8")
        self.run_swarm("claim", "K-802", "CHECKER-B")                       # the loop runs: benchmarks only
        self.run_swarm("release", "K-801", "CHECKER-V", "to try again")
        self.assertIn("B-803", self.run_swarm("claim", "K-801", "CHECKER-V", expect=1))

    def test_the_function_send_refuses_the_swapped_names_as_the_command_does(self):
        """COORDINATOR, 2026-12-02 07:10 - 07:15: `SW.send("COORDINATOR", "BUILDER-A", "COORDINATOR to BUILDER-A - ...")`
        from Python put five messages into its own inbox, signed with the names of the chats they were meant for.
        The guard of CASE-078 stood in the command line only (CASE-082)."""
        code = (
            "import importlib.util, sys\n"
            f"spec = importlib.util.spec_from_file_location('swarm_under_test', r'{ROOT / 'tools' / 'swarm.py'}')\n"
            "module = importlib.util.module_from_spec(spec)\n"
            "spec.loader.exec_module(module)\n"
            "try:\n"
            "    module.send('COORDINATOR', 'BUILDER-A', 'COORDINATOR to BUILDER-A - one line, no work')\n"
            "    print('WRITTEN')\n"
            "except ValueError as error:\n"
            "    print('REFUSED', error)\n"
            "module.send('BUILDER-A', 'COORDINATOR', 'COORDINATOR to BUILDER-A - one line, no work')\n"
            "module.send('COORDINATOR', 'COORDINATOR', 'FOR THE OWNER 07:12 - a line')\n"
            "module.send('CHECKER-B', 'COORDINATOR', 'COORDINATOR to BUILDER-A (copy CHECKER-B) - a copy')\n"
            "print('DONE')\n"
        )
        env = dict(os.environ, PCBX_SWARM_DIR=str(self.folder))
        done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env=env)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertIn("REFUSED NOT SENT", done.stdout)
        self.assertIn("send BUILDER-A COORDINATOR", done.stdout)       # the command as it was meant
        self.assertNotIn("WRITTEN", done.stdout)
        self.assertIn("DONE", done.stdout)
        own = (self.folder / "inbox" / "COORDINATOR.md").read_text(encoding="utf-8")
        self.assertNotIn("from BUILDER-A", own)
        self.assertIn("FOR THE OWNER", own)
        self.assertIn("from COORDINATOR", (self.folder / "inbox" / "BUILDER-A.md").read_text(encoding="utf-8"))
        self.assertIn("a copy", (self.folder / "inbox" / "CHECKER-B.md").read_text(encoding="utf-8"))

    def test_a_message_sent_with_the_two_names_the_wrong_way_round_is_refused(self):
        """BUILDER-C, 2026-12-01 22:19 - 23:17: `send BUILDER-C CHECKER-V "BUILDER-C to CHECKER-V - ..."` put three messages
        into its own inbox, and CHECKER-V did not know for an hour that model.py was changing (CASE-078)."""
        text = "BUILDER-C to CHECKER-V (copy COORDINATOR) - model.py and legal.py change from 22:20 on"
        refused = self.run_swarm("send", "BUILDER-C", "CHECKER-V", text, expect=1)
        self.assertIn("NOT SENT", refused)
        self.assertIn("send CHECKER-V BUILDER-C", refused)             # the command as it was meant
        self.assertFalse((self.folder / "inbox" / "BUILDER-C.md").exists())
        self.assertIn("NOT SENT", self.run_swarm("send", "BUILDER", "CHECKER-V", "BUILDER to CHECKER-V - an old name", expect=1))
        # the right way round, the copy to a third chat, a text without that head and a chat's line to itself all go
        self.assertIn("sent to CHECKER-V's inbox (from BUILDER-C)", self.run_swarm("send", "CHECKER-V", "BUILDER-C", text))
        self.run_swarm("send", "COORDINATOR", "BUILDER-C", text)
        self.run_swarm("send", "BUILDER-A", "CHECKER-B", "CHECKER-B - K-301 timing: run-start at about 01:12")
        self.run_swarm("send", "BUILDER-A", "CHECKER-B", "to BUILDER-A: the hashes, please")
        self.run_swarm("send", "COORDINATOR", "COORDINATOR", "COORDINATOR to COORDINATOR - a line for the owner")
        self.assertIn("1 unread", self.run_swarm("inbox", "CHECKER-V"))
        self.assertIn("2 unread", self.run_swarm("inbox", "BUILDER-A"))
        self.assertIn("2 unread", self.run_swarm("inbox", "COORDINATOR"))

    def test_a_heartbeat_says_how_many_messages_are_unread(self):
        """A chat that works on without `inbox` misses rulings (2026-12-01: five messages unread for an hour, the
        owner's heartbeat format among them): `heartbeat` prints the number and the time of the oldest one."""
        self.run_swarm("add-task", "B-502", "BUILDER-C", "block placer")
        self.run_swarm("claim", "B-502", "BUILDER-C")
        self.assertNotIn("INBOX", self.run_swarm("heartbeat", "BUILDER-C", "B-502: placing"))
        self.run_swarm("send", "BUILDER-C", "COORDINATOR", "the new heartbeat format")
        said = self.run_swarm("heartbeat", "BUILDER-C", "B-502: placing")
        self.assertIn("INBOX: 1 unread message for BUILDER-C, the oldest from ", said)
        self.assertIn("python tools/swarm.py inbox BUILDER-C", said)
        self.run_swarm("send", "BUILDER-C", "CHECKER-V", "a second one")
        self.assertIn("INBOX: 2 unread messages", self.run_swarm("heartbeat", "BUILDER-C", "B-502: placing | 3/6 rows"))
        self.assertIn("2 unread messages for BUILDER-C", self.run_swarm("inbox", "BUILDER-C"))
        self.assertNotIn("INBOX", self.run_swarm("heartbeat", "BUILDER-C", "B-502: placing"))       # read: nothing to say


if __name__ == "__main__":
    unittest.main()
