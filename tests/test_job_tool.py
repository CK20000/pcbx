"""
tools/job.py - a chat's own job is written down and ends ITSELF (the owner's rule of 2026-12-02 09:13, CASE-085).

The tests start only small Python processes of their own and look only at those (by the process ids the jobs
themselves wrote down).

The owner's guard rules of 2026-12-02 12:42 and 13:07 (class `AJobThatSaysWhenItHasEnded`): a job id and a folder of
its own, ONE END line with the hashes of what the job judged, swarm/JOBS.json while it runs, never started twice.
Every test gives the tool a scratch swarm folder (PCBX_SWARM_DIR): the project's own swarm/JOBS.json is not touched.
"""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
import unittest
import uuid
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
JOB = ROOT / "tools" / "job.py"
SWARM = ROOT / "tools" / "swarm.py"

# a command that starts a helper of its own, writes the helper's process id into a file, and then waits
WITH_A_HELPER = (
    "import subprocess, sys, time\n"
    "helper = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(120)'])\n"
    "open(sys.argv[1], 'w').write(str(helper.pid))\n"
    "print('started', flush=True)\n"
    "time.sleep(120)\n"
)


def alive(pid: int) -> bool:
    """Is the process with this id (one the test's own job started) still there?"""
    listed = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/NH"], capture_output=True, text=True).stdout
    return str(pid) in listed


class JobCase(unittest.TestCase):
    """A scratch folder below tmp/ and a scratch swarm folder for the jobs of one test."""

    def setUp(self):
        self.folder = ROOT / "tmp" / f"jobtool_{uuid.uuid4().hex[:8]}"
        self.folder.mkdir(parents=True)
        self.mark = self.folder / "helper_pid.txt"
        self.swarm = self.folder / "swarm"
        (self.swarm / "locks").mkdir(parents=True)
        self.env = {key: value for key, value in os.environ.items() if not key.startswith("PCBX_")}
        self.env["PCBX_SWARM_DIR"] = str(self.swarm)
        self.memory = self.folder / "pc_memory.json"         # what the PC has free, as the test says it (D-236)
        self.env["PCBX_TEST_MEMORY_FILE"] = str(self.memory)
        self.pc(commit=20000, ram=8000)

    def pc(self, commit, ram=8000):
        """The PC's free commit and RAM in MB, as tools/swarm.py reads them at its next look."""
        self.memory.write_text(json.dumps({"commit_free": commit, "ram_free": ram}), encoding="utf-8")

    def tearDown(self):
        shutil.rmtree(self.folder, ignore_errors=True)

    def switch(self, word, encoding="utf-8"):
        """The owner's switch of the self-end on low RAM (2026-12-03 22:27), as a hand writes it into the scratch
        swarm folder: swarm/LOW_RAM_END.txt. A job reads it at every check."""
        (self.swarm / "LOW_RAM_END.txt").write_bytes(word.encode(encoding))

    def job(self, *arguments, **keywords):
        keywords.setdefault("env", self.env)
        return subprocess.run([sys.executable, str(JOB), *arguments], capture_output=True, text=True, **keywords)

    def status(self, name):
        return json.loads((self.folder / "jobs" / f"{name}.json").read_text(encoding="utf-8"))

    def wait_for_the_mark(self, seconds=90.0):                # the PC's own time to start a process: see the limit test
        end = time.time() + seconds
        while time.time() < end:
            if self.mark.exists() and self.mark.read_text().strip():
                return int(self.mark.read_text())
            time.sleep(0.2)
        self.fail("the command never started its helper")


@unittest.skipUnless(os.name == "nt", "the job object is a Windows mechanism")
class AJobOfOnesOwn(JobCase):

    def test_a_job_past_its_limit_ends_itself_with_everything_it_started_and_is_written_down(self):
        started = time.time()
        # The limit is 20 s and not 4: under a judged run this PC took 0.3 to 19 s to START a process (2026-12-02
        # 15:37, live tool and copy alike) and more than 30 s in the minute a large row ended (16:19) - a command
        # that has not come to its first line inside the limit has started no helper to look for
        done = self.job("run", "--folder", str(self.folder), "--name", "limit", "--limit-s", "20",
                        "--", sys.executable, "-c", WITH_A_HELPER, str(self.mark), timeout=170)
        self.assertEqual(done.returncode, 124, done.stdout + done.stderr)
        status = self.status("limit")
        self.assertLess(status["seconds"], 35)                      # by the job's OWN clock: the limit ended it
        self.assertLess(time.time() - started, 170)
        helper = int(self.mark.read_text())
        self.assertTrue(status["in_a_job_of_its_own"])
        self.assertIn("time limit", status["why"])
        time.sleep(1.0)
        self.assertFalse(alive(status["pid"]))                      # the command ...
        self.assertFalse(alive(helper))                             # ... and what it had started
        lines = [line.split("\t") for line in (self.folder / "pids.txt").read_text(encoding="utf-8").splitlines()]
        self.assertEqual([line[3] for line in lines], ["job:limit", "ended:limit"])
        self.assertEqual(int(lines[0][1]), status["pid"])
        self.assertEqual(int(lines[0][2]), status["runner_pid"])

    def test_stop_only_writes_a_file_and_the_job_ends_itself(self):
        running = subprocess.Popen([sys.executable, str(JOB), "run", "--folder", str(self.folder), "--name", "early",
                                    "--", sys.executable, "-c", WITH_A_HELPER, str(self.mark)], env=self.env)
        try:
            helper = self.wait_for_the_mark()
            self.assertTrue(alive(helper))
            asked = self.job("stop", "--folder", str(self.folder), "--name", "early", timeout=30)
            self.assertEqual(asked.returncode, 0, asked.stdout + asked.stderr)
            self.assertTrue((self.folder / "jobs" / "early.stop").exists())
            self.assertEqual(running.wait(timeout=30), 125)
            time.sleep(1.0)
            self.assertFalse(alive(helper))
            self.assertEqual(self.status("early")["why"], "stop file")
            self.assertIn("has ended already", self.job("stop", "--folder", str(self.folder), "--name", "early").stdout)
        finally:
            if running.poll() is None:
                running.terminate()                                 # the test's own handle, should a check fail

    def test_the_commands_exit_code_and_output_come_through_and_nothing_stays_behind(self):
        log = self.folder / "out.log"
        left_behind = (
            "import subprocess, sys\n"
            "helper = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(120)'])\n"
            "open(sys.argv[1], 'w').write(str(helper.pid))\n"
            "print('hello from the job')\n"
            "raise SystemExit(7)\n"
        )
        done = self.job("run", "--folder", str(self.folder), "--name", "seven", "--log", str(log),
                        "--", sys.executable, "-c", left_behind, str(self.mark), timeout=60)
        self.assertEqual(done.returncode, 7, done.stdout + done.stderr)
        self.assertIn("hello from the job", log.read_text(encoding="utf-8"))
        self.assertEqual(self.status("seven")["why"], "ended by itself")
        time.sleep(1.5)
        self.assertFalse(alive(int(self.mark.read_text())))         # a helper the command left behind went with it
        listed = self.job("list", "--folder", str(self.folder)).stdout
        self.assertIn("seven", listed)
        self.assertIn("exit 7", listed)

    def test_a_job_that_takes_more_memory_than_it_was_given_ends_itself(self):
        hungry = "import time\nblock = bytearray(400 * 1024 * 1024)\nprint(len(block), flush=True)\ntime.sleep(120)\n"
        done = self.job("run", "--folder", str(self.folder), "--name", "hungry", "--max-mb", "150",
                        "--", sys.executable, "-c", hungry, timeout=90)
        self.assertEqual(done.returncode, 126, done.stdout + done.stderr)
        status = self.status("hungry")
        self.assertIn("memory above 150", status["why"])
        self.assertGreater(status["peak_mb"], 150)                  # RAM held: the block is written to

    def test_memory_that_is_only_committed_and_never_touched_does_not_count(self):
        """D-203 / D-206 bound the RAM a job HOLDS. The engine commits about 0.8 GB it never touches (fields of the
        router); a tool that counted committed memory ended every `pcbx all` row at --max-mb 1000 while the row
        held 0.2 - 0.6 GB (BUILDER-C and BUILDER-A, 2026-12-02 09:36 - 09:41)."""
        reserves = (
            "import ctypes, time\n"
            "kernel = ctypes.WinDLL('kernel32')\n"
            "kernel.VirtualAlloc.restype = ctypes.c_void_p\n"
            "kernel.VirtualAlloc.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_uint32, ctypes.c_uint32]\n"
            "block = kernel.VirtualAlloc(None, 600 * 1024 * 1024, 0x3000, 0x04)\n"     # committed, never touched
            "print('committed' if block else 'refused', flush=True)\n"
            "time.sleep(4)\n"
        )
        log = self.folder / "reserves.log"
        done = self.job("run", "--folder", str(self.folder), "--name", "reserves", "--max-mb", "150",
                        "--log", str(log), "--", sys.executable, "-c", reserves, timeout=90)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertIn("committed", log.read_text(encoding="utf-8"))
        status = self.status("reserves")
        self.assertEqual(status["why"], "ended by itself")
        self.assertLess(status["peak_mb"], 150)                     # the RAM it held
        self.assertGreater(status["peak_committed_mb"], 600)        # what it had only committed

    def test_the_environment_names_the_folders_pid_file_and_a_folder_outside_tmp_is_refused(self):
        shows = "import os\nprint(os.environ.get('PCBX_PIDS_FILE'))\n"
        log = self.folder / "env.log"
        done = self.job("run", "--folder", str(self.folder), "--name", "env", "--log", str(log),
                        "--", sys.executable, "-c", shows, timeout=60)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertEqual(Path(log.read_text(encoding="utf-8").strip()), self.folder / "pids.txt")
        refused = self.job("run", "--folder", str(ROOT / "pcbx"), "--name", "no", "--", sys.executable, "-c", "pass")
        self.assertNotEqual(refused.returncode, 0)
        self.assertIn("inside", refused.stderr + refused.stdout)
        self.assertFalse((ROOT / "pcbx" / "jobs").exists())


SLEEPS = "import time\nprint('started', flush=True)\ntime.sleep(120)\n"


@unittest.skipUnless(os.name == "nt", "the job object is a Windows mechanism")
class AJobThatSaysWhenItHasEnded(JobCase):
    """Owner, 2026-12-02 12:42 and 13:07: chats died while their jobs went on. A job has an id and a folder of its
    own, its log ends with ONE END line (exit code, finish time, the hashes of the files it judged), it stands in
    swarm/JOBS.json while it runs and takes itself out with its END line, and it is never started twice."""

    def setUp(self):
        super().setUp()
        self.judged = self.folder / "module.py"
        self.judged.write_text("value = 1\n", encoding="utf-8")
        self.judged_name = self.judged.relative_to(ROOT).as_posix()
        tasks = [{"id": "B-901", "role": "BUILDER-A", "title": "a module", "status": "done", "owner": "BUILDER-A",
                  "depends_on": [], "outputs": [self.judged_name], "phase": "", "accept": "", "note": ""},
                 {"id": "B-902", "role": "BUILDER-B", "title": "another", "status": "done", "owner": "BUILDER-B",
                  "depends_on": [], "outputs": [], "phase": "", "accept": "", "note": ""}]
        (self.swarm / "TASKS.json").write_text(json.dumps({"schema": 1, "tasks": tasks}), encoding="utf-8")

    def swarm_tool(self, *arguments, env=None):
        done = subprocess.run([sys.executable, str(SWARM), *arguments], capture_output=True, text=True,
                              env=dict(self.env, **(env or {})))
        return done.returncode, done.stdout + done.stderr

    def listed(self):
        try:
            return json.loads((self.swarm / "JOBS.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {"jobs": {}, "lost": []}

    def lines_of(self, name):
        return (ROOT / self.status(name)["job_dir"] / "log.txt").read_text(encoding="utf-8").splitlines()

    def end_of(self, name):
        last = self.lines_of(name)[-1]
        self.assertTrue(last.startswith("END {"), last)
        return json.loads(last[4:])

    def start(self, name, *more, code=SLEEPS, env=None):
        """A job that goes on (the test's own process), returned when it stands in swarm/JOBS.json AND has written
        its status file (the two are written one after the other: under load a reader came between them)."""
        running = subprocess.Popen([sys.executable, str(JOB), "run", "--folder", str(self.folder), "--name", name, *more,
                                    "--", sys.executable, "-c", code], env=dict(self.env, **(env or {})),
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.addCleanup(lambda: running.poll() is None and running.terminate())
        end = time.time() + 30
        while time.time() < end:
            if (any(entry.get("name") == name for entry in self.listed()["jobs"].values())
                    and (self.folder / "jobs" / f"{name}.json").exists()):
                return running
            time.sleep(0.2)
        self.fail(f"job {name} never entered swarm/JOBS.json")

    def test_a_job_has_an_id_a_folder_of_its_own_and_one_end_line_with_the_hashes_of_what_it_judged(self):
        log = self.folder / "out.log"
        log.write_text("an older run\n", encoding="utf-8")
        shows = ("import os, sys\n"
                 "open(os.path.join(sys.argv[1], 'made.txt'), 'w').write('by the job')\n"
                 "print(os.environ['PCBX_JOB_ID'], os.environ['PCBX_JOB_DIR'], os.environ['PCBX_JOB_TASK'])\n")
        done = self.job("run", "--folder", str(self.folder), "--name", "judge", "--task", "B-901", "--log", str(log),
                        "--", sys.executable, "-c", shows, "{JOB_DIR}", timeout=60)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        status = self.status("judge")
        job_id, job_dir = status["job_id"], ROOT / status["job_dir"]
        self.assertRegex(job_id, r"^B-901_judge_\d{8}-\d{6}$")
        self.assertEqual(job_dir, self.folder / "jobs" / job_id)
        self.assertEqual((job_dir / "made.txt").read_text(), "by the job")               # {JOB_DIR}: its own folder
        self.assertEqual(json.loads((job_dir / "job.json").read_text(encoding="utf-8")), status)
        written = log.read_text(encoding="utf-8")                                        # --log is as it always was
        self.assertEqual(written, f"an older run\n{job_id} {job_dir} B-901\n")
        lines = self.lines_of("judge")
        self.assertTrue(lines[0].startswith("START {"))
        self.assertEqual(lines[1:-1], [f"{job_id} {job_dir} B-901"])                     # this job's output only
        self.assertEqual(sum(line.startswith("END ") for line in lines), 1)              # ONE END line, the last
        end = self.end_of("judge")
        digest = hashlib.sha256(self.judged.read_bytes()).hexdigest()
        self.assertEqual((end["job"], end["tasks"], end["exit"], end["why"]), (job_id, ["B-901"], 0, "ended by itself"))
        self.assertEqual(end["files"], {self.judged_name: digest[:12]})
        self.assertEqual(end["changed"], [])
        self.assertRegex(end["finished"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d[+-]\d\d:\d\d$")
        self.assertEqual(status["judged"], {self.judged_name: digest})
        self.assertEqual(self.listed()["jobs"], {})                                      # it took itself out
        code, said = self.swarm_tool("job-check", "B-901", "--job", job_id)
        self.assertEqual(code, 0, said)
        self.assertIn("OK: a verdict on B-901 may rest on", said)
        self.assertIn(job_id, self.job("list", "--folder", str(self.folder)).stdout)
        refused = self.job("run", "--folder", str(self.folder), "--name", "no", "--task", "B-999", "--", sys.executable, "-c", "pass")
        self.assertIn("no such task", refused.stderr + refused.stdout)

    def test_a_file_that_changes_while_the_job_runs_is_named_and_the_job_bears_no_verdict(self):
        edits = "import sys\nopen(sys.argv[1], 'w').write('value = 2\\n')\n"
        done = self.job("run", "--folder", str(self.folder), "--name", "moving", "--task", "B-901",
                        "--", sys.executable, "-c", edits, str(self.judged), timeout=60)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        end = self.end_of("moving")
        self.assertEqual(end["changed"], [self.judged_name])
        code, said = self.swarm_tool("job-check", "B-901", "--job", end["job"])
        self.assertNotEqual(code, 0)
        self.assertIn("OTHER BYTES", said)                       # the END line carries the hash of the start
        steady = self.job("run", "--folder", str(self.folder), "--name", "steady", "--task", "B-901",
                          "--", sys.executable, "-c", "pass", timeout=60)
        self.assertEqual(steady.returncode, 0)
        self.assertEqual(self.swarm_tool("job-check", "B-901", "--job", self.end_of("steady")["job"])[0], 0)

    def test_a_job_that_was_cut_says_so_in_its_end_line_and_one_that_went_down_has_none(self):
        cut = self.job("run", "--folder", str(self.folder), "--name", "cut", "--task", "B-901", "--limit-s", "3",
                       "--", sys.executable, "-c", SLEEPS, timeout=90)
        self.assertEqual(cut.returncode, 124)
        end = self.end_of("cut")
        self.assertEqual((end["exit"], end["why"]), (124, "time limit 3 s"))
        code, said = self.swarm_tool("job-check", "B-901", "--job", end["job"])
        self.assertNotEqual(code, 0)
        self.assertIn("did not end by itself", said)
        self.assertIn("run it again from the start", said)

        quick = {"PCBX_JOB_SILENT_S": "3", "PCBX_JOB_SILENT_WAIT_S": "2"}
        down = self.start("down", "--task", "B-902")
        job_id = self.status("down")["job_id"]
        down.terminate()                                         # the job's own script goes down (the test's own handle)
        down.wait(timeout=30)
        self.assertFalse(any(line.startswith("END ") for line in self.lines_of("down")))
        self.assertIn(job_id, self.listed()["jobs"])             # nobody took it out: it never ended
        code, said = self.swarm_tool("job-check", "B-902", "--job", job_id, env=quick)
        self.assertNotEqual(code, 0)
        self.assertIn("NO END LINE", said)
        time.sleep(3.5)
        watched = self.job("watch", "--job", job_id, "--timeout", "20", env=dict(self.env, **quick), timeout=60)
        self.assertEqual(watched.returncode, 101, watched.stdout + watched.stderr)
        self.assertIn("SILENT", watched.stdout)
        self.assertIn("SILENT", self.swarm_tool("jobs", env=quick)[1])

    def test_a_job_is_never_started_twice_and_one_that_is_lost_runs_again_from_the_start(self):
        first = self.start("long", "--task", "B-901")
        entry = next(iter(self.listed()["jobs"].values()))
        self.assertEqual((entry["task"], entry["owner"], entry["name"]), ("B-901", "?", "long"))
        for key in ("job", "command", "started", "beat", "folder"):
            self.assertTrue(entry.get(key), key)                 # job id, task, owner chat, command, start time
        again = self.job("run", "--folder", str(self.folder), "--name", "long", "--", sys.executable, "-c", "pass", timeout=60)
        self.assertEqual(again.returncode, 123, again.stdout + again.stderr)
        self.assertIn("NOT STARTED", again.stdout)
        self.assertIn("never started twice", again.stdout)
        same_task = self.job("run", "--folder", str(self.folder), "--name", "other", "--task", "B-901",
                             "--", sys.executable, "-c", "pass", timeout=60)
        self.assertEqual(same_task.returncode, 123, same_task.stdout + same_task.stderr)
        self.assertFalse((self.folder / "jobs" / "other.json").exists())                 # nothing was started
        beside = self.job("run", "--folder", str(self.folder), "--name", "beside", "--task", "B-902",
                          "--", sys.executable, "-c", "pass", timeout=60)
        self.assertEqual(beside.returncode, 0, beside.stdout + beside.stderr)            # another task: free
        watching = self.job("watch", "--job", self.status("long")["job_id"], "--timeout", "1", timeout=60)
        self.assertEqual(watching.returncode, 100)
        self.assertIn("RUNNING", watching.stdout)
        self.assertEqual(self.job("stop", "--folder", str(self.folder), "--name", "long", timeout=30).returncode, 0)
        self.assertEqual(first.wait(timeout=30), 125)
        self.assertEqual(self.end_of("long")["why"], "stop file")
        self.assertEqual(self.listed()["jobs"], {})
        adopted = self.job("watch", "--folder", str(self.folder), "--name", "long", "--timeout", "5", timeout=60)
        self.assertEqual(adopted.returncode, 0)
        self.assertIn("ENDED", adopted.stdout)

        quick = {"PCBX_JOB_SILENT_S": "3", "PCBX_JOB_SILENT_WAIT_S": "2"}
        lost = self.start("lost", "--task", "B-901")
        lost_id = self.status("lost")["job_id"]
        lost.terminate()
        lost.wait(timeout=30)
        at_once = self.job("run", "--folder", str(self.folder), "--name", "lost", "--task", "B-901",
                           "--", sys.executable, "-c", "pass", timeout=60)
        self.assertEqual(at_once.returncode, 123)                # a sign of life 0 s ago: it counts as running
        time.sleep(3.5)
        anew = self.job("run", "--folder", str(self.folder), "--name", "lost", "--task", "B-901",
                        "--", sys.executable, "-c", "pass", env=dict(self.env, **quick), timeout=90)
        self.assertEqual(anew.returncode, 0, anew.stdout + anew.stderr)
        self.assertIn("recorded as LOST", anew.stdout)
        new_id = self.status("lost")["job_id"]
        self.assertNotEqual(new_id, lost_id)                     # a new folder, from the start
        self.assertTrue((self.folder / "jobs" / lost_id).is_dir() and (self.folder / "jobs" / new_id).is_dir())
        self.assertEqual([entry["job"] for entry in self.listed()["lost"]], [lost_id])
        self.assertEqual(self.listed()["jobs"], {})

    def test_a_chat_for_light_work_gets_only_light_jobs_while_a_judged_run_is_going(self):
        heavy = ("run", "--folder", str(self.folder), "--name", "heavy", "--role", "CHECKER-V2", "--max-mb", "600",
                 "--limit-s", "900", "--", sys.executable, "-c", "pass")
        self.assertEqual(self.job(*heavy, timeout=60).returncode, 0)                     # no judged run: as every chat
        (self.swarm / "RUNNING.json").write_text(json.dumps({"label": "K-501", "by": "CHECKER-B", "started": "x"}))
        refused = self.job(*heavy, timeout=60)
        self.assertEqual(refused.returncode, 123, refused.stdout + refused.stderr)
        self.assertIn("light work only", refused.stdout)
        light = self.job("run", "--folder", str(self.folder), "--name", "light", "--role", "CHECKER-V2", "--max-mb", "300",
                         "--limit-s", "120", "--", sys.executable, "-c", "pass", timeout=60)
        self.assertEqual(light.returncode, 0, light.stdout + light.stderr)
        other = self.job("run", "--folder", str(self.folder), "--name", "other", "--role", "CHECKER-V", "--max-mb", "600",
                         "--limit-s", "900", "--", sys.executable, "-c", "pass", timeout=60)
        self.assertEqual(other.returncode, 0, other.stdout + other.stderr)               # the one-heavy-job rule is theirs


PRIORITY_CLASS = ("import ctypes\n"
                  "kernel = ctypes.WinDLL('kernel32')\n"
                  "kernel.GetCurrentProcess.restype = ctypes.c_void_p\n"
                  "kernel.GetPriorityClass.argtypes = [ctypes.c_void_p]\n"
                  "print(kernel.GetPriorityClass(kernel.GetCurrentProcess()))\n")
BELOW_NORMAL = 0x4000


@unittest.skipUnless(os.name == "nt", "the job object is a Windows mechanism")
class AJobThatGivesWayToVerificationsAndToAJudgedRun(JobCase):
    """Owner's proposals of 2026-12-02 14:54 and 16:04 (D-236): checkers first, and a gate on RAM. A job starts when
    RAM free minus its --max-mb leaves what must stay free - 2.0 GB for the rows of a judged run, 1.0 GB otherwise;
    commit free is only a floor (the page file grows by itself); while more than 3 verifications wait for a checker's
    job a BUILDER's job needs 1.0 GB more."""

    def setUp(self):
        super().setUp()
        tasks = [{"id": f"B-90{number}", "role": "BUILDER-A", "title": f"work {number}", "status": "done", "owner": "BUILDER-A",
                  "depends_on": [], "outputs": [], "phase": "", "accept": "", "note": "",
                  "finished_at": f"2026-12-02T10:0{number}:00+05:30"} for number in range(1, 5)]
        self.write_tasks(tasks)

    def write_tasks(self, tasks):
        self.tasks = tasks
        (self.swarm / "TASKS.json").write_text(json.dumps({"schema": 1, "tasks": tasks}), encoding="utf-8")

    def run_job(self, name, *more, code="pass"):
        log = self.folder / f"{name}.log"
        done = self.job("run", "--folder", str(self.folder), "--name", name, "--log", str(log), *more,
                        "--", sys.executable, "-c", code, timeout=120)
        printed = log.read_text(encoding="utf-8") if log.exists() else ""
        return done.returncode, done.stdout + done.stderr, printed

    def test_the_gate_counts_ram_and_lets_the_checkers_go_first(self):
        self.pc(commit=20000, ram=2200)          # a 300 MB job; 1.0 GB stays free; a builder 1.0 GB more
        code, said, _ = self.run_job("builder", "--role", "BUILDER-A", "--max-mb", "300")
        self.assertEqual(code, 123, said)
        self.assertIn("NOT STARTED", said)
        self.assertIn("4 verifications wait for a checker's job (B-901, B-902, B-903, B-904) and checkers go first", said)
        self.assertIn("RAM free 2.15 GB", said)
        self.assertIn("needs 2.25 GB of RAM free", said)
        self.assertFalse((self.folder / "jobs" / "builder.json").exists())                    # nothing was started
        self.assertEqual(self.run_job("checker", "--role", "CHECKER-V", "--max-mb", "300")[0], 0)
        self.assertEqual(self.run_job("second", "--role", "CHECKER-V2", "--max-mb", "300")[0], 0)
        # the repair a failed verification waits for, the change the loop judges next: marked `path`
        self.tasks.append({"id": "B-905", "role": "BUILDER-C", "title": "a repair", "status": "claimed", "owner": "BUILDER-C",
                           "depends_on": [], "outputs": [], "path": {"since": "x", "why": "B-904 waits for it"}})
        self.write_tasks(self.tasks)
        code, said, _ = self.run_job("repair", "--role", "BUILDER-C", "--max-mb", "300", "--task", "B-905")
        self.assertEqual(code, 0, said)
        self.assertEqual(self.status("repair")["gate"]["cls"], "checker")
        self.assertEqual(self.status("repair")["gate"]["needs_ram_mb"], 1300)
        # three are measured and wait only for their stamp: one verification needs a checker - builders are not held
        for task in self.tasks[:3]:
            task["verifying"] = {"by": "CHECKER-V", "since": "x", "measured": {"time": "x", "waits_for": "the END of a job"}}
        self.write_tasks(self.tasks)
        self.assertEqual(self.run_job("builder", "--role", "BUILDER-A", "--max-mb", "300")[0], 0)
        self.pc(commit=20000, ram=1200)          # ... and RAM bounds every job: 0.3 + 1.0 GB
        self.assertEqual(self.run_job("short", "--role", "CHECKER-V", "--max-mb", "300")[0], 123)
        self.pc(commit=2600, ram=8000)           # commit free of 2.6 GB holds nobody (measured: Windows keeps it there)
        self.assertEqual(self.run_job("commit", "--role", "CHECKER-V", "--max-mb", "600")[0], 0)
        self.pc(commit=900, ram=8000)            # ... it is only a floor, for a page file that cannot grow
        code, said, _ = self.run_job("floor", "--role", "CHECKER-V", "--max-mb", "300")
        self.assertEqual(code, 123, said)
        self.assertIn("commit free is below the floor of 1.0 GB", said)
        self.pc(commit=20000, ram=1900)          # a job without --max-mb counts as one of 1 GB: 1.0 + 1.0 GB
        code, said, _ = self.run_job("unbounded", "--role", "CHECKER-V")
        self.assertEqual(code, 123, said)
        self.assertIn("none given", said)
        self.pc(commit=20000, ram=20000)
        code, said, _ = self.run_job("large", "--role", "CHECKER-V", "--max-mb", "2500")
        self.assertEqual(code, 123, said)
        self.assertIn("holds at most 2000 MB", said)
        self.pc(commit=20000, ram=1200)          # --wait-gate: it waits for room instead of refusing
        waiting = subprocess.Popen([sys.executable, str(JOB), "run", "--folder", str(self.folder), "--name", "waits",
                                    "--role", "CHECKER-V", "--max-mb", "300", "--wait-gate", "60",
                                    "--", sys.executable, "-c", "pass"], env=self.env,
                                   stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        time.sleep(3.0)
        self.assertIsNone(waiting.poll())
        self.pc(commit=20000, ram=8000)
        self.assertEqual(waiting.wait(timeout=60), 0)
        self.assertIn("waiting up to 60 s for the start gate", waiting.stdout.read())

    def test_under_a_judged_run_a_chats_job_is_small_gives_the_rows_the_processor_and_ends_itself_when_ram_is_short(self):
        (self.swarm / "RUNNING.json").write_text(json.dumps({"label": "K-501", "by": "CHECKER-B", "started": "x"}))
        self.pc(commit=20000, ram=2500)          # a 600 MB job; 2.0 GB stay free for the rows
        code, said, _ = self.run_job("verify", "--role", "CHECKER-V", "--max-mb", "600")
        self.assertEqual(code, 123, said)
        self.assertIn("2.0 GB that stay free for the rows of the judged run", said)
        self.pc(commit=20000, ram=2700)
        code, said, printed = self.run_job("verify", "--role", "CHECKER-V", "--max-mb", "600", code=PRIORITY_CLASS)
        self.assertEqual(code, 0, said)
        self.assertEqual(int(printed.strip()), BELOW_NORMAL)                 # the rows get the processor first
        self.assertTrue(self.status("verify")["gate"]["low_priority"])
        code, said, _ = self.run_job("big", "--role", "CHECKER-V", "--max-mb", "700")
        self.assertEqual(code, 123, said)
        self.assertIn("holds at most 600 MB while a judged run is going", said)
        code, said, _ = self.run_job("light", "--role", "CHECKER-V2", "--max-mb", "300", "--limit-s", "60")
        self.assertEqual(code, 0, said)
        # the jobs of the chat whose judged run it is ARE the run: no gate, the priority they came with
        self.pc(commit=100, ram=100)
        code, said, printed = self.run_job("row", "--role", "CHECKER-B", code=PRIORITY_CLASS)
        self.assertEqual(code, 0, said)
        own = subprocess.run([sys.executable, "-c", PRIORITY_CLASS], capture_output=True, text=True).stdout.strip()
        self.assertEqual(printed.strip(), own)
        self.assertEqual(self.status("row")["gate"]["cls"], "run")
        # RAM runs short while a chat's job runs: it ends ITSELF, and says so in its END line - with the owner's switch
        # ON (his decision of 2026-12-03 22:27: the rule is off by default and stands behind the switch as it was)
        self.switch("on")
        self.pc(commit=20000, ram=5000)
        quick = dict(self.env, PCBX_LOW_RAM_S="2")
        sleeps = "import time\ntime.sleep(90)\n"
        mine = subprocess.Popen([sys.executable, str(JOB), "run", "--folder", str(self.folder), "--name", "mine",
                                 "--role", "CHECKER-V", "--max-mb", "300", "--", sys.executable, "-c", sleeps],
                                env=quick, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        rows = subprocess.Popen([sys.executable, str(JOB), "run", "--folder", str(self.folder), "--name", "rows",
                                 "--role", "CHECKER-B", "--", sys.executable, "-c", "import time\ntime.sleep(14)\n"],
                                env=quick, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            time.sleep(4.0)
            self.pc(commit=20000, ram=300)
            self.assertEqual(mine.wait(timeout=45), 122)
            self.assertEqual(rows.wait(timeout=45), 0)                       # the run's own job goes on to its end
            status = self.status("mine")
            self.assertIn("this job ends itself", status["why"])
            self.assertIn("RAM free 0.29 GB", status["why"])
            last = (ROOT / status["job_dir"] / "log.txt").read_text(encoding="utf-8").splitlines()[-1]
            self.assertTrue(last.startswith("END {"), last)
            self.assertEqual(json.loads(last[4:])["exit"], 122)
        finally:
            for running in (mine, rows):
                if running.poll() is None:
                    running.terminate()

    def test_on_the_coordinators_word_one_larger_job_runs_and_a_chats_job_always_gives_the_processor_away(self):
        """D-239: a chat's job runs at below-normal priority also when no judged run is going; and a job above the
        gate's bound - here the heavy job of a chat for light work under a judged run - starts on the coordinator's
        word, ONE at a time."""
        code, said, printed = self.run_job("quiet", "--role", "CHECKER-V", "--max-mb", "300", code=PRIORITY_CLASS)
        self.assertEqual(code, 0, said)
        self.assertEqual(int(printed.strip()), BELOW_NORMAL)
        (self.swarm / "RUNNING.json").write_text(json.dumps({"label": "K-501", "by": "CHECKER-B", "started": "x"}))
        self.pc(commit=20000, ram=20000)
        code, said, _ = self.run_job("heavy", "--role", "CHECKER-V2", "--max-mb", "1300", "--limit-s", "3000")
        self.assertEqual(code, 123, said)
        self.assertIn("light work only", said)
        until = (datetime.now().astimezone() + timedelta(hours=1)).isoformat(timespec="seconds")
        (self.swarm / "WORDS.json").write_text(json.dumps({"words": [
            {"role": "CHECKER-V2", "task": "", "max_mb": 1300, "jobs": 1, "until": until,
             "why": "its rows do not rest on the run"}]}), encoding="utf-8")
        sleeps = "import time\ntime.sleep(25)\n"
        first = subprocess.Popen([sys.executable, str(JOB), "run", "--folder", str(self.folder), "--name", "heavy",
                                  "--role", "CHECKER-V2", "--max-mb", "1300", "--limit-s", "3000",
                                  "--", sys.executable, "-c", sleeps], env=self.env,
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            end = time.time() + 90
            listed = False
            while time.time() < end and not listed:
                time.sleep(0.5)
                try:
                    jobs = json.loads((self.swarm / "JOBS.json").read_text(encoding="utf-8")).get("jobs", {})
                    listed = (any(entry.get("name") == "heavy" for entry in jobs.values())
                              and (self.folder / "jobs" / "heavy.json").exists())
                except (OSError, ValueError):
                    listed = False
            self.assertTrue(listed, "the heavy job never entered swarm/JOBS.json")
            self.assertEqual(self.status("heavy")["gate"]["word"], "its rows do not rest on the run")
            code, said, _ = self.run_job("second", "--role", "CHECKER-V2", "--max-mb", "1300", "--limit-s", "3000")
            self.assertEqual(code, 123, said)
            self.assertIn("the coordinator's word covers 1 job of CHECKER-V2 above 300 MB at a time", said)
            self.assertEqual(first.wait(timeout=120), 0)
        finally:
            if first.poll() is None:
                first.terminate()

    def test_a_chats_job_ends_itself_on_low_ram_also_when_no_judged_run_is_going(self):
        """D-240: ten jobs at once took RAM free down to 1.78 GB with no judged run going - the youngest job of a chat
        ends ITSELF when RAM free stays below 0.5 GB, whatever is going. Since 2026-12-03 22:27 behind the owner's
        switch (off by default): this is the rule with the switch ON, unchanged."""
        self.switch("on")
        self.pc(commit=20000, ram=5000)
        quick = dict(self.env, PCBX_LOW_RAM_S="2")
        sleeps = "import time\ntime.sleep(90)\n"
        mine = subprocess.Popen([sys.executable, str(JOB), "run", "--folder", str(self.folder), "--name", "mine",
                                 "--role", "BUILDER-B", "--max-mb", "300", "--", sys.executable, "-c", sleeps],
                                env=quick, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            end = time.time() + 90
            while time.time() < end and not (self.folder / "jobs" / "mine.json").exists():
                time.sleep(0.5)
            time.sleep(2.0)
            self.pc(commit=20000, ram=300)
            self.assertEqual(mine.wait(timeout=60), 122)
            status = self.status("mine")
            self.assertIn("this job ends itself", status["why"])
            last = (ROOT / status["job_dir"] / "log.txt").read_text(encoding="utf-8").splitlines()[-1]
            self.assertEqual(json.loads(last[4:])["exit"], 122)
        finally:
            if mine.poll() is None:
                mine.terminate()


@unittest.skipUnless(os.name == "nt", "the job object is a Windows mechanism")
class TheOwnersSwitchOfTheSelfEndOnLowRam(JobCase):
    """The owner's decision of 2026-12-03 22:27 (D-333): a chat's job is no longer ended on low RAM. The rule stays in
    the code behind ONE switch, OFF by default, read from swarm/LOW_RAM_END.txt at EVERY check - so flipping it reaches
    a job that is running, with no restart. `run` (the coordinator's option): on only while a judged run is going."""

    SLEEPS = "import time\ntime.sleep({seconds})\n"

    def start(self, name, seconds, role="BUILDER-B", **environment):
        """A chat's job that only sleeps, with a grace of 2 s instead of 20 and a warning after 4 s instead of 60."""
        env = dict(self.env, PCBX_LOW_RAM_S="2", PCBX_LOW_RAM_WARN_S="4", **environment)
        running = subprocess.Popen([sys.executable, str(JOB), "run", "--folder", str(self.folder), "--name", name,
                                    "--role", role, "--max-mb", "300", "--",
                                    sys.executable, "-c", self.SLEEPS.format(seconds=seconds)],
                                   env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        end = time.time() + 90
        while time.time() < end and not (self.folder / "jobs" / f"{name}.json").exists():
            time.sleep(0.2)
        self.assertTrue((self.folder / "jobs" / f"{name}.json").exists(), "the job never started")
        return running

    def tool(self, *arguments):
        done = subprocess.run([sys.executable, str(SWARM), *arguments], capture_output=True, text=True, env=self.env,
                              timeout=60)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        return done.stdout

    def low_ram_lines(self):
        log = self.swarm / "LOW_RAM.log"
        lines = log.read_text(encoding="utf-8").splitlines() if log.exists() else []
        return [line for line in lines if "\tLOW RAM\t" in line]

    def test_off_by_default_a_job_goes_on_through_low_ram_and_says_so_once(self):
        """No file = off: RAM free stays below the bound far longer than the grace, the job is NOT ended, ends by
        itself with its own exit code, and ONE line in swarm/LOW_RAM.log names it with the memory it holds."""
        self.assertFalse((self.swarm / "LOW_RAM_END.txt").exists())
        mine = self.start("mine", 30)
        try:
            self.pc(commit=20000, ram=300)
            time.sleep(19.0)                                     # the grace was 2 s; three or four looks have passed
            self.assertIsNone(mine.poll(), "the job was ended although the switch is off")
            lines = self.low_ram_lines()
            self.assertEqual(len(lines), 1, lines)               # once for the episode, not at every look
            self.assertIn("self-end OFF: nothing is ended", lines[0])
            self.assertIn("RAM free 300 MB", lines[0])
            self.assertIn("(BUILDER-B) holds ", lines[0])
            self.assertIn(self.status("mine")["job_id"], lines[0])
            entry = json.loads((self.swarm / "JOBS.json").read_text(encoding="utf-8"))["jobs"][self.status("mine")["job_id"]]
            self.assertEqual(entry["low_ram"], "switch")         # the list says which jobs ask the switch
            self.assertEqual(mine.wait(timeout=60), 0)
            status = self.status("mine")
            self.assertEqual((status["why"], status["exit_code"]), ("ended by itself", 0))
            last = (ROOT / status["job_dir"] / "log.txt").read_text(encoding="utf-8").splitlines()[-1]
            self.assertEqual(json.loads(last[4:])["exit"], 0)
        finally:
            if mine.poll() is None:
                mine.terminate()

    def test_the_switch_is_read_at_every_check_so_flipping_it_reaches_a_running_job(self):
        """A job that started with the switch off: RAM free is low and it goes on. Then the file says `on` - written
        as PowerShell's `"on" > file` writes it, UTF-16 with its mark - and THAT job ends itself, exit 122: the switch
        is no value the process loaded at its start."""
        mine = self.start("mine", 120)
        try:
            self.pc(commit=20000, ram=300)
            time.sleep(13.0)
            self.assertIsNone(mine.poll(), "the job was ended although the switch is off")
            self.switch("on\r\n", encoding="utf-16")
            self.assertEqual(mine.wait(timeout=45), 122)
            status = self.status("mine")
            self.assertIn("this job ends itself", status["why"])
            self.assertIn("RAM free 0.29 GB", status["why"])
            last = (ROOT / status["job_dir"] / "log.txt").read_text(encoding="utf-8").splitlines()[-1]
            self.assertEqual(json.loads(last[4:])["exit"], 122)
        finally:
            if mine.poll() is None:
                mine.terminate()

    def test_switched_off_while_a_job_runs_it_is_not_ended_any_more(self):
        """The other way: a job that started with the switch ON; the owner switches it off; RAM free runs low
        afterwards - the job goes on to its own end."""
        self.switch("on")
        mine = self.start("mine", 26)
        try:
            self.assertIn("low-RAM self-end: OFF", self.tool("low-ram-end", "off"))
            self.pc(commit=20000, ram=300)
            time.sleep(14.0)
            self.assertIsNone(mine.poll(), "the job was ended although the switch was turned off")
            self.assertEqual(mine.wait(timeout=60), 0)
        finally:
            if mine.poll() is None:
                mine.terminate()

    def test_the_word_run_ends_a_chats_job_only_while_a_judged_run_is_going(self):
        """`run`: with no judged run going it is off; from the moment one is going, a chat's job gives way on low RAM."""
        self.switch("run")
        mine = self.start("mine", 120, role="CHECKER-V")
        try:
            self.pc(commit=20000, ram=300)
            time.sleep(13.0)
            self.assertIsNone(mine.poll(), "the job was ended although no judged run is going")
            (self.swarm / "RUNNING.json").write_text(json.dumps({"label": "K-504", "by": "CHECKER-B", "started": "x"}))
            self.assertEqual(mine.wait(timeout=45), 122)
            self.assertIn("this job ends itself", self.status("mine")["why"])
        finally:
            if mine.poll() is None:
                mine.terminate()

    def test_the_status_line_says_on_or_off_and_the_file_is_read_however_it_was_written(self):
        """`status` and `low-ram-end` say what holds; the one-line command writes the file; a hand's file is read in
        UTF-8 or UTF-16, in any case, with spaces, line ends, quotation marks; anything else counts as OFF and is said -
        also `on` with a note behind it: the whole content is the word."""
        self.assertIn("low-RAM self-end: OFF (no file swarm/LOW_RAM_END.txt", self.tool("low-ram-end"))
        self.assertIn("low-RAM self-end: OFF (no file swarm/LOW_RAM_END.txt", self.tool("status"))
        said = self.tool("low-ram-end", "on")
        self.assertIn("low-RAM self-end: ON (swarm/LOW_RAM_END.txt says `on`", said)
        self.assertEqual((self.swarm / "LOW_RAM_END.txt").read_bytes(), b"on\n")
        self.assertIn("low-RAM self-end: ON (", self.tool("status"))
        self.assertIn("\tSWITCH\ton\t", (self.swarm / "LOW_RAM.log").read_text(encoding="utf-8"))
        self.assertIn("low-RAM self-end: OFF (swarm/LOW_RAM_END.txt says `run`: on only while a judged run is going - "
                      "none is going)", self.tool("low-ram-end", "run"))
        (self.swarm / "RUNNING.json").write_text(json.dumps({"label": "K-504", "by": "CHECKER-B", "started": "x"}))
        self.assertIn("low-RAM self-end: ON (swarm/LOW_RAM_END.txt says `run`: on only while a judged run is going - "
                      "one is going)", self.tool("low-ram-end"))
        (self.swarm / "RUNNING.json").unlink()
        self.assertIn("low-RAM self-end: OFF (swarm/LOW_RAM_END.txt says `off`", self.tool("low-ram-end", "off"))
        # the WHOLE content is the word: `on` with anything after it is not `on` (ON is the side that ends jobs)
        written = {"on": [b"on", b"ON\r\n", b" On \r\n", "on\r\n".encode("utf-16"), "on".encode("utf-16-le"),
                          b"\xef\xbb\xbfon\n", b'"on"\r\n', b"on\n\n"],
                   "off": [b"off\n", "off\r\n".encode("utf-16"), b"", b"\r\n", b"yes\n", b"1", b"onn\n", b"\xff\xfe",
                           b"on   # the owner, 23:10\n", b"on now\n", b"on off\n", b"on\noff\n", b"off\non\n",
                           "on until the run ends\r\n".encode("utf-16")]}
        for expected, contents in written.items():
            for content in contents:
                (self.swarm / "LOW_RAM_END.txt").write_bytes(content)
                line = self.tool("low-ram-end")
                self.assertTrue(line.startswith(f"low-RAM self-end: {expected.upper()} ("), (content, line))
        (self.swarm / "LOW_RAM_END.txt").write_bytes(b"yes\n")
        self.assertIn("none of off / on / run - counted as off", self.tool("low-ram-end"))
        refused = subprocess.run([sys.executable, str(SWARM), "low-ram-end", "maybe"], capture_output=True, text=True,
                                 env=self.env, timeout=60)
        self.assertNotEqual(refused.returncode, 0)
        self.assertEqual((self.swarm / "LOW_RAM_END.txt").read_bytes(), b"yes\n")     # a wrong word writes nothing


class TheRuleOfTheCap(JobCase):
    """The owner's proposal of 2026-12-03 23:29 and the coordinator's choice (D-335): the cap --max-mb ends a job only
    when RAM free is ALSO short. Behind ONE switch, read from swarm/CAP_RULE.txt at every check of a job that is over
    its cap: `hard` (and no file) is the rule as it was, `soft` lets the job go on while RAM free is above a floor."""

    HOLDS = "import time\nblock = bytearray({mb} * 1024 * 1024)\nprint(len(block), flush=True)\ntime.sleep({seconds})\n"

    def rule(self, word, encoding="utf-8"):
        """The switch as a hand writes it into the scratch swarm folder: swarm/CAP_RULE.txt."""
        (self.swarm / "CAP_RULE.txt").write_bytes(word.encode(encoding))

    def start(self, name, mb, cap, seconds, role="BUILDER-B", **environment):
        """A chat's job that holds `mb` MB for `seconds`, with --max-mb `cap` and a grace of 2 s instead of 20."""
        env = dict(self.env, PCBX_CAP_SHORT_S="2")
        env.update(environment)
        running = subprocess.Popen([sys.executable, str(JOB), "run", "--folder", str(self.folder), "--name", name,
                                    "--role", role, "--max-mb", str(cap), "--",
                                    sys.executable, "-c", self.HOLDS.format(mb=mb, seconds=seconds)],
                                   env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        end = time.time() + 90
        while time.time() < end and not (self.folder / "jobs" / f"{name}.json").exists():
            time.sleep(0.2)
        self.assertTrue((self.folder / "jobs" / f"{name}.json").exists(), "the job never started")
        return running

    def tool(self, *arguments):
        done = subprocess.run([sys.executable, str(SWARM), *arguments], capture_output=True, text=True, env=self.env,
                              timeout=60)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        return done.stdout

    def cap_lines(self, kind="OVER CAP"):
        log = self.swarm / "CAP.log"
        lines = log.read_text(encoding="utf-8").splitlines() if log.exists() else []
        return [line for line in lines if f"\t{kind}\t" in line]

    def entry(self, name):
        return json.loads((self.swarm / "JOBS.json").read_text(encoding="utf-8"))["jobs"].get(self.status(name)["job_id"], {})

    def end(self, *jobs):
        for job in jobs:
            if job.poll() is None:
                job.terminate()

    def test_hard_without_a_file_the_rule_is_as_it_was(self):
        """No file = hard: a job that holds more than its --max-mb is ended, exit 126, with the words it always had -
        although RAM is free. And an empty file, or one that says anything else, is hard as well."""
        self.assertFalse((self.swarm / "CAP_RULE.txt").exists())
        self.assertIn("cap rule: HARD (no file swarm/CAP_RULE.txt", self.tool("cap-rule"))
        mine = self.start("mine", 230, 150, 60)
        try:
            self.assertEqual(mine.wait(timeout=60), 126)
            status = self.status("mine")
            self.assertEqual(status["why"], "memory above 150 MB")
            self.assertEqual(self.cap_lines(), [])                # nothing 'went on'
        finally:
            self.end(mine)
        self.rule("softly\n")
        self.assertIn("neither hard nor soft - counted as hard", self.tool("cap-rule"))
        other = self.start("other", 230, 150, 60)
        try:
            self.assertEqual(other.wait(timeout=60), 126)
        finally:
            self.end(other)

    def test_soft_a_job_over_its_cap_goes_on_while_ram_is_free_and_says_so_once(self):
        """`soft` and 8 GB free: the job holds 230 MB (and its interpreter) with --max-mb 150 and is NOT ended; it ends by itself with its
        own exit code; ONE line in swarm/CAP.log names it; swarm/JOBS.json says that it is over its cap and what it
        holds."""
        self.rule("soft\n")
        mine = self.start("mine", 230, 150, 30)
        try:
            time.sleep(24.0)                                     # one sign of life (every 20 s) has passed
            self.assertIsNone(mine.poll(), "the job was ended although RAM is free and the rule is soft")
            lines = self.cap_lines()
            self.assertEqual(len(lines), 1, lines)               # once, not at every look
            self.assertIn(self.status("mine")["job_id"], lines[0])
            self.assertIn("(BUILDER-B) holds ", lines[0])
            self.assertIn("--max-mb 150", lines[0])
            self.assertIn("the rule is soft: it goes on", lines[0])
            entry = self.entry("mine")
            self.assertIs(entry.get("over_cap"), True)
            self.assertGreater(entry["held_mb"], 150)
            self.assertEqual(mine.wait(timeout=60), 0)
            status = self.status("mine")
            self.assertEqual((status["why"], status["exit_code"]), ("ended by itself", 0))
            self.assertGreater(status["peak_mb"], 150)
        finally:
            self.end(mine)

    def test_soft_when_ram_free_falls_below_the_floor_the_job_over_its_cap_is_ended(self):
        """`soft`: the job goes on over its cap while 8 GB are free; RAM free falls to 1.5 GB (the floor is 2.0) and
        stays there for the grace - the job is ended, exit 126, and says why. A job UNDER its cap beside it is not
        touched by this rule."""
        self.rule("soft\n")
        mine = self.start("mine", 230, 150, 120)
        small = self.start("small", 20, 150, 40, role="BUILDER-C")
        try:
            time.sleep(8.0)
            self.assertIsNone(mine.poll(), "the job was ended although RAM is free")
            self.pc(commit=20000, ram=1500)
            self.assertEqual(mine.wait(timeout=45), 126)
            status = self.status("mine")
            self.assertIn("memory above 150 MB (it holds ", status["why"])
            self.assertIn("while RAM free is 1.46 GB, below 2.0 GB", status["why"])
            self.assertIn("the cap rule is soft", status["why"])
            last = (ROOT / status["job_dir"] / "log.txt").read_text(encoding="utf-8").splitlines()[-1]
            self.assertEqual(json.loads(last[4:])["exit"], 126)
            self.assertIsNone(small.poll(), "a job under its cap was ended by the rule of the cap")
            self.pc(commit=20000, ram=8000)
            self.assertEqual(small.wait(timeout=90), 0)
        finally:
            self.end(mine, small)

    def test_soft_under_a_judged_run_the_floor_is_higher(self):
        """2.5 GB free: above the floor of 2.0 GB, so the job over its cap goes on - until a judged run is going: the
        rows' 2.0 GB and 1.0 GB more must stay, and the job is ended."""
        self.rule("soft\n")
        self.pc(commit=20000, ram=2500)
        mine = self.start("mine", 230, 150, 120, role="CHECKER-V")
        try:
            time.sleep(10.0)
            self.assertIsNone(mine.poll(), "the job was ended at 2.5 GB free although no judged run is going")
            (self.swarm / "RUNNING.json").write_text(json.dumps({"label": "K-504", "by": "CHECKER-B", "started": "x"}))
            self.assertEqual(mine.wait(timeout=45), 126)
            self.assertIn("while RAM free is 2.44 GB, below 3.0 GB", self.status("mine")["why"])
        finally:
            self.end(mine)

    def test_soft_above_twice_its_cap_a_job_is_ended_at_once(self):
        """The ceiling: a job with --max-mb 150 that holds 400 MB is ended although 8 GB are free and the rule is
        soft - a search that runs away is still stopped."""
        self.rule("soft\n")
        mine = self.start("mine", 400, 150, 60)
        try:
            self.assertEqual(mine.wait(timeout=60), 126)
            status = self.status("mine")
            self.assertIn("memory above 300 MB, the ceiling of a job with --max-mb 150", status["why"])
            self.assertGreater(status["peak_mb"], 300)
        finally:
            self.end(mine)

    def test_soft_the_job_furthest_over_its_cap_goes_first(self):
        """Two jobs over their caps (by about 110 MB and by about 80 MB); RAM free falls below the floor: the one further over is
        ended; the other one's grace only starts when that one has gone - RAM is free again by then, and it goes on
        to its own end."""
        self.rule("soft\n")
        far = self.start("far", 230, 150, 120)
        near = self.start("near", 200, 150, 60, role="BUILDER-C", PCBX_CAP_SHORT_S="14")   # its own grace: 14 s
        try:
            time.sleep(26.0)                                     # each has said once what it holds (every 20 s)
            self.assertIsNone(far.poll())
            self.assertIsNone(near.poll())
            self.assertGreater(self.entry("far")["held_mb"] - 150, self.entry("near")["held_mb"] - 150)
            self.pc(commit=20000, ram=1500)
            self.assertEqual(far.wait(timeout=30), 126)          # after the grace of 2 s
            self.assertIsNone(near.poll(), "the job nearer to its cap was ended first")
            self.pc(commit=20000, ram=8000)
            self.assertEqual(near.wait(timeout=90), 0)
            self.assertEqual(self.status("near")["why"], "ended by itself")
        finally:
            self.end(far, near)

    def test_the_rule_is_read_at_every_check_and_the_status_line_says_what_holds(self):
        """A job that went on over its cap under `soft`; the file then says `hard` - written as PowerShell writes it -
        and THAT job is ended: the rule is no value the process loaded at its start. `status` and `cap-rule` say what
        holds; the one-line command writes the file; a wrong word writes nothing."""
        self.assertIn("cap rule: SOFT (swarm/CAP_RULE.txt says `soft`", self.tool("cap-rule", "soft"))
        self.assertEqual((self.swarm / "CAP_RULE.txt").read_bytes(), b"soft\n")
        self.assertIn("cap rule: SOFT (", self.tool("status"))
        self.assertEqual(len(self.cap_lines("SWITCH")), 1)
        mine = self.start("mine", 230, 150, 120)
        try:
            time.sleep(8.0)
            self.assertIsNone(mine.poll(), "the job was ended although the rule is soft and RAM is free")
            self.rule("hard\r\n", encoding="utf-16")
            self.assertEqual(mine.wait(timeout=45), 126)
            self.assertEqual(self.status("mine")["why"], "memory above 150 MB")
        finally:
            self.end(mine)
        self.assertIn("cap rule: HARD (swarm/CAP_RULE.txt says `hard`", self.tool("cap-rule"))
        for content in (b"soft", b"SOFT\r\n", b" Soft \n", "soft\r\n".encode("utf-16"), b'"soft"\n'):
            (self.swarm / "CAP_RULE.txt").write_bytes(content)
            self.assertTrue(self.tool("cap-rule").startswith("cap rule: SOFT ("), content)
        for content in (b"", b"hard\n", b"soft now\n", b"soft\nhard\n", b"yes\n", b"\xff\xfe"):
            (self.swarm / "CAP_RULE.txt").write_bytes(content)
            self.assertTrue(self.tool("cap-rule").startswith("cap rule: HARD ("), content)
        refused = subprocess.run([sys.executable, str(SWARM), "cap-rule", "maybe"], capture_output=True, text=True,
                                 env=self.env, timeout=60)
        self.assertNotEqual(refused.returncode, 0)
        self.assertEqual((self.swarm / "CAP_RULE.txt").read_bytes(), b"\xff\xfe")     # a wrong word writes nothing


class TheToolRepairsOfTheNight(JobCase):
    """C-707 (D-315, D-335, D-338, D-344, D-346): a lock that could not be removed no longer stops the heartbeats for
    half an hour; a start that is refused or waits is written down where a chat can read it; a BUILDER task without
    outputs is said at `done`; CHECKER-B verifies while the owner has halted the loop."""

    SLEEPS = "import time\ntime.sleep({seconds})\n"

    def tool(self, *arguments, ok=True):
        done = subprocess.run([sys.executable, str(SWARM), *arguments], capture_output=True, text=True, env=self.env,
                              timeout=90)
        if ok:
            self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        return done

    def run_job(self, name, *arguments, seconds=1, role="BUILDER-A", max_mb="300"):
        return self.job("run", "--folder", str(self.folder), "--name", name, "--role", role, "--max-mb", max_mb,
                        *arguments, "--", sys.executable, "-c", self.SLEEPS.format(seconds=seconds), timeout=120)

    def gate_lines(self, kind):
        log = self.swarm / "GATE.log"
        lines = log.read_text(encoding="utf-8").splitlines() if log.exists() else []
        return [line.split("\t") for line in lines if f"\t{kind}\t" in line]

    def refused(self, name):
        return json.loads((self.folder / "jobs" / f"{name}.refused.json").read_text(encoding="utf-8"))

    def tasks(self, *tasks, **loop):
        data = {"tasks": [dict({"title": "a task", "depends_on": [], "outputs": [], "phase": ""}, **task) for task in tasks]}
        if loop:
            data["loop"] = loop
        (self.swarm / "TASKS.json").write_text(json.dumps(data), encoding="utf-8")

    def test_a_start_the_gate_refuses_leaves_a_file_and_a_line(self):
        """RAM free 0.5 GB: the job is not started (exit 123) - and what was only printed until now stands in
        <folder>/jobs/<name>.refused.json and as one GATE line in swarm/GATE.log. A later start that goes through
        takes the file away; the line stays."""
        self.pc(commit=20000, ram=500)
        done = self.run_job("poor")
        self.assertEqual(done.returncode, 123, done.stdout + done.stderr)
        self.assertIn("NOT STARTED", done.stdout)
        note = self.refused("poor")
        self.assertEqual((note["kind"], note["owner"], note["exit_code"], note["max_mb"]), ("GATE", "BUILDER-A", 123, 300.0))
        self.assertTrue(note["why"])
        self.assertFalse((self.folder / "jobs" / "poor.json").exists())          # no state file: nothing was started
        lines = self.gate_lines("GATE")
        self.assertEqual(len(lines), 1, lines)
        self.assertEqual((lines[0][2], lines[0][3], lines[0][5]), ("BUILDER-A", "poor", "300"))
        self.pc(commit=20000, ram=8000)
        self.assertEqual(self.run_job("poor").returncode, 0)
        self.assertFalse((self.folder / "jobs" / "poor.refused.json").exists())
        self.assertEqual(len(self.gate_lines("GATE")), 1)

    def test_a_start_that_waited_for_the_gate_is_written_down_with_its_seconds(self):
        """--wait-gate: RAM free is short, then it is there - the job starts and ends by itself, and ONE line says that
        it waited and for how long. A wait that ends without room is a GATE line with its seconds."""
        self.pc(commit=20000, ram=500)
        said = self.folder / "patient.out"
        with open(said, "w", encoding="utf-8") as out:
            waiting = subprocess.Popen([sys.executable, str(JOB), "run", "--folder", str(self.folder), "--name", "patient",
                                        "--role", "BUILDER-A", "--max-mb", "300", "--wait-gate", "60", "--",
                                        sys.executable, "-c", self.SLEEPS.format(seconds=1)],
                                       env=self.env, stdout=out, stderr=subprocess.DEVNULL)
            try:
                # NOT 'after four seconds': under the PC's load the start of the job alone took longer than that, the
                # job then met the gate with the room already there and wrote no WAITED line (2026-12-05, twice in
                # four runs). The test waits until the job SAYS that it stands at the gate.
                end = time.time() + 90
                while time.time() < end and "waiting up to" not in said.read_text(encoding="utf-8", errors="replace"):
                    time.sleep(0.2)
                self.assertIn("waiting up to", said.read_text(encoding="utf-8", errors="replace"))
                time.sleep(4.0)
                self.pc(commit=20000, ram=8000)
                self.assertEqual(waiting.wait(timeout=120), 0)
            finally:
                if waiting.poll() is None:
                    waiting.terminate()
        lines = self.gate_lines("WAITED")
        self.assertEqual(len(lines), 1, lines)
        self.assertEqual((lines[0][2], lines[0][3]), ("BUILDER-A", "patient"))
        self.assertGreaterEqual(float(lines[0][6]), 4.0)
        self.assertEqual(self.gate_lines("GATE"), [])
        self.pc(commit=20000, ram=500)
        done = self.run_job("in_vain", "--wait-gate", "3")
        self.assertEqual(done.returncode, 123, done.stdout + done.stderr)
        self.assertGreaterEqual(self.refused("in_vain")["waited_s"], 1)
        self.assertEqual(len(self.gate_lines("GATE")), 1)

    def test_never_twice_and_light_work_are_written_down_too(self):
        """A job of the same folder and name is running: the second start is refused (exit 123) and says in a file
        which job stands in its way - a chat that starts its jobs hidden saw nothing of it until now (D-344). The
        same for a chat of light work under a judged run."""
        first = subprocess.Popen([sys.executable, str(JOB), "run", "--folder", str(self.folder), "--name", "same",
                                  "--role", "BUILDER-A", "--max-mb", "300", "--",
                                  sys.executable, "-c", self.SLEEPS.format(seconds=25)],
                                 env=self.env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            end = time.time() + 90
            while time.time() < end and not (self.folder / "jobs" / "same.json").exists():
                time.sleep(0.2)
            second = self.run_job("same")
            self.assertEqual(second.returncode, 123, second.stdout + second.stderr)
            note = self.refused("same")
            self.assertEqual(note["kind"], "TWICE")
            self.assertIn("NOT STARTED", note["why"])
            self.assertEqual(len(self.gate_lines("TWICE")), 1)
            self.assertIsNone(first.poll(), "the running job was touched by the refusal of the second start")
            self.assertEqual(first.wait(timeout=90), 0)
        finally:
            if first.poll() is None:
                first.terminate()
        (self.swarm / "RUNNING.json").write_text(json.dumps({"label": "K-504", "by": "CHECKER-B", "started": "x"}))
        heavy = self.run_job("heavy", role="CHECKER-V2", max_mb="600")
        self.assertEqual(heavy.returncode, 123, heavy.stdout + heavy.stderr)
        self.assertEqual(self.refused("heavy")["kind"], "LIGHT")
        self.assertEqual(len(self.gate_lines("LIGHT")), 1)

    def test_a_start_goes_through_while_another_process_reads_the_older_refusal(self):
        """CHECKER-V2's case of 2026-12-04 10:07: the record of an older refusal is held open by a reader of ANOTHER
        process (Windows refuses to remove such a file) - the start the gate lets through must happen all the same:
        a record stops no start."""
        self.pc(commit=20000, ram=500)
        self.assertEqual(self.run_job("held").returncode, 123)
        record = self.folder / "jobs" / "held.refused.json"
        self.assertTrue(record.exists())
        reader = subprocess.Popen([sys.executable, "-c",
                                   "import sys, time\nhandle = open(sys.argv[1], encoding='utf-8')\n"
                                   "print('open', flush=True)\ntime.sleep(25)\n", str(record)],
                                  stdout=subprocess.PIPE, text=True)
        try:
            self.assertEqual(reader.stdout.readline().strip(), "open")
            self.pc(commit=20000, ram=8000)
            done = self.run_job("held")
            self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
            state = json.loads((self.folder / "jobs" / "held.json").read_text(encoding="utf-8"))
            self.assertEqual((state["exit_code"], bool(state["ended"])), (0, True))
        finally:
            reader.terminate()
            reader.wait(timeout=30)

    def test_the_list_says_refused_for_a_refused_start_and_leaves_it_out_once_the_job_has_run(self):
        """`job.py list` read the record of a refusal as a state file and called the start RUNNING (CHECKER-V2,
        2026-12-04 10:07). A refused start is said as REFUSED; when a start of that name has gone through since,
        only the job is listed."""
        self.pc(commit=20000, ram=500)
        self.assertEqual(self.run_job("poor").returncode, 123)
        listed = self.job("list", "--folder", str(self.folder)).stdout
        self.assertIn("REFUSED", listed)
        self.assertIn("no job was started", listed)
        self.assertNotIn("RUNNING", listed)
        record = (self.folder / "jobs" / "poor.refused.json").read_text(encoding="utf-8")
        self.pc(commit=20000, ram=8000)
        self.assertEqual(self.run_job("poor").returncode, 0)
        (self.folder / "jobs" / "poor.refused.json").write_text(record, encoding="utf-8")     # as if it could not be removed
        listed = self.job("list", "--folder", str(self.folder)).stdout
        self.assertNotIn("REFUSED", listed)
        self.assertNotIn("RUNNING", listed)
        self.assertIn("ended", listed)

    def test_a_heartbeat_lock_left_behind_is_taken_over_after_a_minute(self):
        """D-289: a lock of HEARTBEAT.json whose holder could not remove it stopped every heartbeat until the
        30-minute takeover. Now: two minutes old - the next heartbeat takes it over, says so in takeover.log, and is
        written; ten seconds old - it is waited for, as before."""
        lock = self.swarm / "locks" / "HEARTBEAT.json.lock"
        old = (datetime.now().astimezone() - timedelta(minutes=2)).isoformat(timespec="seconds")
        lock.write_text(json.dumps({"owner": "CHECKER-B", "time": old, "file": "HEARTBEAT.json"}), encoding="utf-8")
        self.tool("heartbeat", "CHECKER-V", "K-999: a heartbeat behind a lock left behind")
        beats = json.loads((self.swarm / "HEARTBEAT.json").read_text(encoding="utf-8"))
        self.assertIn("K-999", beats["CHECKER-V"]["task"])
        self.assertFalse(lock.exists())
        self.assertIn("CHECKER-V took over stale lock HEARTBEAT.json.lock of CHECKER-B",
                      (self.swarm / "locks" / "takeover.log").read_text(encoding="utf-8"))
        young = (datetime.now().astimezone() - timedelta(seconds=10)).isoformat(timespec="seconds")
        lock.write_text(json.dumps({"owner": "CHECKER-B", "time": young, "file": "HEARTBEAT.json"}), encoding="utf-8")
        refused = self.tool("heartbeat", "CHECKER-V", "K-999: a second one", ok=False)
        self.assertNotEqual(refused.returncode, 0)                 # a young lock is somebody's write: not taken over
        self.assertTrue(lock.exists())

    def test_release_tries_again_while_another_process_reads_the_lock_file(self):
        """D-289's likely cause: Windows refuses to remove a file while another process has it open; `release` swallowed
        that and the lock stayed. Now it tries for a second. Here a reader holds the lock file open for 0.4 s."""
        script = (
            "import sys, threading, time\n"
            f"sys.path.insert(0, {str(ROOT / 'tools')!r})\n"
            "import swarm\n"
            "swarm.acquire('PROBE.json', 'BUILDER-A')\n"
            "path = swarm.lock_path('PROBE.json')\n"
            "def read():\n"
            "    with open(path, encoding='utf-8') as handle:\n"
            "        handle.read()\n"
            "        time.sleep(0.4)\n"
            "reader = threading.Thread(target=read)\n"
            "reader.start()\n"
            "time.sleep(0.1)\n"
            "swarm.release('PROBE.json', 'BUILDER-A')\n"
            "reader.join()\n"
            "print('LEFT BEHIND' if path.exists() else 'RELEASED')\n"
        )
        done = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True, env=self.env, timeout=60)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertEqual(done.stdout.strip(), "RELEASED")

    def test_a_builders_task_without_outputs_is_said_when_it_is_done(self):
        """D-346 (e): three tasks stood without `outputs` in one night and their stamps bound no byte. `done` of such
        a task says so and writes the coordinator one line; a task that names its files gets no such line."""
        self.tasks({"id": "B-900", "role": "BUILDER-A", "status": "claimed", "owner": "BUILDER-A"},
                   {"id": "B-901", "role": "BUILDER-A", "status": "claimed", "owner": "BUILDER-A",
                    "outputs": ["pcbx/place/legal.py"]})
        said = self.tool("done", "B-900", "BUILDER-A", "built").stdout
        self.assertIn("NOTE: B-900 is `done` and names NO OUTPUT FILE", said)
        inbox = (self.swarm / "inbox" / "COORDINATOR.md").read_text(encoding="utf-8")
        self.assertIn("B-900 is `done` and names NO OUTPUT FILE", inbox)
        self.assertNotIn("NOTE:", self.tool("done", "B-901", "BUILDER-A", "built").stdout)

    def test_checker_b_takes_a_verification_while_the_loop_is_halted(self):
        """D-338: 'the improvement loop has started: CHECKER-B takes no new verification' knew nothing of a halt; the
        coordinator opened it by hand eleven times. With `halted` in the loop's record the claim goes through; without
        it the rule stands as it was."""
        tasks = ({"id": "K-502", "role": "CHECKER-V", "status": "done", "owner": ""},
                 {"id": "B-902", "role": "BUILDER-C", "status": "done", "owner": "",
                  "finished_at": datetime.now().astimezone().isoformat(timespec="seconds")})
        self.tasks(*tasks)
        refused = self.tool("verify-claim", "CHECKER-B", "B-902", ok=False)
        self.assertNotEqual(refused.returncode, 0)
        self.assertIn("the improvement loop has started", refused.stdout + refused.stderr)
        self.tasks(*tasks, halted=True)
        self.assertIn("B-902 is yours to verify", self.tool("verify-claim", "CHECKER-B", "B-902").stdout)


class SwarmToolCase(JobCase):
    """tools/swarm.py as a command and as a module of small scripts, on the scratch swarm folder of one test."""

    HEAD = ("import json, os, sys, threading, time\n"
            f"sys.path.insert(0, {str(ROOT / 'tools')!r})\n"
            "import swarm\n")

    def tool(self, *arguments, ok=True):
        done = subprocess.run([sys.executable, str(SWARM), *arguments], capture_output=True, text=True, env=self.env,
                              timeout=90)
        if ok:
            self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        return done

    def script(self, body, *arguments, timeout=90):
        return subprocess.run([sys.executable, "-c", self.HEAD + body, *arguments], capture_output=True, text=True,
                              env=self.env, timeout=timeout)

    def start(self, body, *arguments):
        return subprocess.Popen([sys.executable, "-c", self.HEAD + body, *arguments], stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, text=True, env=self.env)

    def ended(self, process, timeout=90):
        out, err = process.communicate(timeout=timeout)
        return process.returncode, out, err

    def takeovers(self):
        log = self.swarm / "locks" / "takeover.log"
        return log.read_text(encoding="utf-8").splitlines() if log.exists() else []

    def wait_for(self, path, seconds=60.0):
        end = time.time() + seconds
        while time.time() < end:
            if path.exists() and path.read_text().strip():
                return
            time.sleep(0.02)
        self.fail(f"{path.name} was never written")

    def tasks(self, *tasks, **loop):
        data = {"tasks": [dict({"title": "a task", "depends_on": [], "outputs": [], "phase": "", "owner": ""}, **task)
                          for task in tasks]}
        if loop:
            data["loop"] = loop
        (self.swarm / "TASKS.json").write_text(json.dumps(data), encoding="utf-8")

    def task(self, task_id):
        data = json.loads((self.swarm / "TASKS.json").read_text(encoding="utf-8"))
        return next(task for task in data["tasks"] if task["id"] == task_id)


class TheLockByTheFilesOwnAge(SwarmToolCase):
    """C-709 (CHECKER-V2's finding at C-707's verification, 2026-12-04 10:13): a lock file that is there and cannot be
    read - empty, its writer between creating and writing it - was taken over AT ONCE, because the age of a time that
    cannot be read is endless; the waiter went round 330 times in half a second, a line in takeover.log each, and took
    the writer's valid lock while the writer was inside. Such a file is judged by ITS OWN AGE now."""

    # the writer as `acquire` writes a lock - but it stands still between creating the file and writing it
    WRITER = (
        "path = swarm.lock_path('PROBE.json')\n"
        "path.parent.mkdir(parents=True, exist_ok=True)\n"
        "handle = open(path, 'x', encoding='utf-8')\n"
        "open(sys.argv[1], 'w').write('created')\n"
        "end = time.time() + 60\n"
        "while not os.path.exists(sys.argv[2]) and time.time() < end:\n"      # until the waiter stands beside it
        "    time.sleep(0.02)\n"
        "time.sleep(0.6)\n"                                                   # the file is there and EMPTY
        "handle.write(json.dumps({'owner': 'WRITER', 'time': swarm.now(), 'file': 'PROBE.json'}))\n"
        "handle.close()\n"
        "time.sleep(0.6)\n"                                                   # inside its lock
        "try:\n"
        "    info = json.loads(path.read_text(encoding='utf-8'))\n"
        "except (OSError, ValueError):\n"
        "    info = {}\n"
        "print('KEPT' if info.get('owner') == 'WRITER' else 'LOST: ' + json.dumps(info))\n"
        "print(repr(time.time()))\n"                                          # the moment before it lets go
        "swarm.release('PROBE.json', 'WRITER')\n"
    )
    WAITER = (
        "open(sys.argv[1], 'w').write('waiting')\n"
        "swarm.acquire('PROBE.json', 'WAITER', wait_s=90)\n"
        "print(repr(time.time()))\n"
        "swarm.release('PROBE.json', 'WAITER')\n"
    )

    def test_an_empty_lock_file_of_a_live_writer_is_waited_for_and_the_writer_keeps_its_lock(self):
        """The checker's case: the writer holds the empty file for 0.6 s and is inside its lock for 0.6 s more; a
        waiter stands beside it all that time. The writer keeps its lock, the waiter gets it only when the writer
        has let go, and takeover.log has no line."""
        created, waiting = self.folder / "created.txt", self.folder / "waiting.txt"
        writer = self.start(self.WRITER, str(created), str(waiting))
        self.wait_for(created)
        waiter = self.start(self.WAITER, str(waiting))
        code, out, err = self.ended(writer)
        self.assertEqual(code, 0, out + err)
        kept, let_go = out.split("\n")[:2]
        self.assertEqual(kept.strip(), "KEPT")
        code, out, err = self.ended(waiter)
        self.assertEqual(code, 0, out + err)
        self.assertGreater(float(out.strip()), float(let_go))        # the waiter came in after the writer let go
        self.assertEqual(self.takeovers(), [])
        self.assertFalse((self.swarm / "locks" / "PROBE.json.lock").exists())

    def test_an_empty_lock_file_is_as_old_as_the_file_young_it_is_waited_for_old_it_is_taken_over_once(self):
        """A lock file that holds nothing: ten seconds old with a bound of a minute - somebody's write, the waiter
        gives up after its wait and the file stands; five minutes old - left behind, taken over, and of two waiters
        that come at once ONE takes it over, with ONE line, and the other waits for that one's lock."""
        lock = self.swarm / "locks" / "PROBE.json.lock"
        lock.write_text("", encoding="utf-8")
        young = time.time() - 10
        os.utime(lock, (young, young))
        refused = self.script("swarm.acquire('PROBE.json', 'WAITER', wait_s=1.5, stale_s=60)\n")
        self.assertNotEqual(refused.returncode, 0)
        self.assertIn("TimeoutError", refused.stderr)
        self.assertTrue(lock.exists())
        self.assertEqual(lock.read_text(encoding="utf-8"), "")
        self.assertEqual(self.takeovers(), [])
        old = time.time() - 300
        os.utime(lock, (old, old))
        body = ("swarm.acquire('PROBE.json', sys.argv[1], wait_s=30, stale_s=60)\n"
                "time.sleep(0.5)\n"
                "info = json.loads(swarm.lock_path('PROBE.json').read_text(encoding='utf-8'))\n"
                "print('MINE' if info.get('owner') == sys.argv[1] else 'NOT MINE: ' + json.dumps(info))\n"
                "swarm.release('PROBE.json', sys.argv[1])\n")
        first, second = self.start(body, "BUILDER-A"), self.start(body, "BUILDER-B")
        for process in (first, second):
            code, out, err = self.ended(process)
            self.assertEqual(code, 0, out + err)
            self.assertEqual(out.strip(), "MINE")                  # each was alone inside its lock
        lines = self.takeovers()
        self.assertEqual(len(lines), 1, lines)
        self.assertIn("took over stale lock PROBE.json.lock of ? from ?", lines[0])
        self.assertIn("its own age", lines[0])
        self.assertEqual(sorted(path.name for path in (self.swarm / "locks").iterdir() if path.name != "takeover.guard"),
                         ["takeover.log"])                # the guard of a takeover (C-709R) is never removed

    def test_six_waiters_on_one_signal_at_one_stale_lock_take_it_over_with_one_line(self):
        """CHECKER-V2's case of 2026-12-05 12:56 (C-709R), as its trace showed it: SIX waiters come at once to one empty
        lock five minutes old. ONE takes it over, with ONE line in takeover.log; each is alone inside and finds its own
        lock when it leaves. On the takeover without a guard the `os.rename` of the SAME stale file returned without an
        error for two or three waiters (a rename on Windows goes by the file's handle), and each of them wrote a line -
        two to four lines in half of the rounds; no lock was lost. The six start their `acquire` ON ONE SIGNAL (a file
        the test writes when all six stand ready): started one after the other they meet only by chance, and the test
        was green on the unguarded tool (CHECKER-V2 at its second look, 2026-12-05 17:19). Eight rounds."""
        lock = self.swarm / "locks" / "PROBE.json.lock"
        marks = self.folder / "marks.txt"
        body = ("open(sys.argv[3], 'w').write('ready')\n"
                "end = time.time() + 60\n"
                "while not os.path.exists(sys.argv[4]) and time.time() < end:\n"       # all six leave on one signal
                "    pass\n"
                "token = swarm.acquire('PROBE.json', sys.argv[1], wait_s=60, stale_s=60)\n"
                "with open(sys.argv[2], 'a', encoding='utf-8') as out:\n"
                "    out.write('in ' + sys.argv[1] + '\\n')\n"
                "time.sleep(0.05)\n"
                "mine = swarm.lock_is_mine('PROBE.json', token)\n"
                "with open(sys.argv[2], 'a', encoding='utf-8') as out:\n"
                "    out.write('out ' + sys.argv[1] + '\\n')\n"
                "print('MINE' if mine else 'NOT MINE')\n"
                "swarm.release('PROBE.json', sys.argv[1], token)\n")
        for round_number in range(8):
            lock.parent.mkdir(parents=True, exist_ok=True)
            signal = self.folder / f"go_{round_number}.txt"
            ready = [self.folder / f"ready_{round_number}_{index}.txt" for index in range(6)]
            marks.write_text("", encoding="utf-8")
            before = len(self.takeovers())
            waiters = [self.start(body, f"WAITER-{index}", str(marks), str(ready[index]), str(signal)) for index in range(6)]
            for path in ready:
                self.wait_for(path)
            lock.write_text("", encoding="utf-8")                        # the stale lock: empty and five minutes old
            old = time.time() - 300
            os.utime(lock, (old, old))
            signal.write_text("go", encoding="utf-8")
            for process in waiters:
                code, out, err = self.ended(process, timeout=120)
                self.assertEqual(code, 0, out + err)
                self.assertEqual(out.strip(), "MINE", f"round {round_number}")
            lines = self.takeovers()[before:]
            self.assertEqual(len(lines), 1, f"round {round_number}: {lines}")
            self.assertIn("took over stale lock PROBE.json.lock", lines[0])
            order = marks.read_text(encoding="utf-8").split("\n")[:-1]
            self.assertEqual(len(order), 12, f"round {round_number}: {order}")
            for first, second in zip(order[0::2], order[1::2]):          # in X, out X, in Y, out Y: never two inside
                self.assertTrue(first.startswith("in ") and second.startswith("out "), f"round {round_number}: {order}")
                self.assertEqual(first[3:], second[4:], f"round {round_number}: {order}")
            self.assertFalse(lock.exists())

    def test_an_empty_lock_left_behind_is_taken_over_after_half_a_minute_a_readable_one_keeps_its_bound(self):
        """C-709R: a lock file that holds no time is left behind after UNREADABLE_LOCK_STALE_S (30 s) also where the
        bound of its file is 30 minutes - else an empty lock of TASKS.json or of an inbox would stand for half an hour
        (CHECKER-V2, 2026-12-05). A lock that can be read keeps the bound of its file: 40 s old, it is waited for."""
        lock = self.swarm / "locks" / "PROBE.json.lock"
        lock.parent.mkdir(parents=True, exist_ok=True)
        lock.write_text("", encoding="utf-8")
        old = time.time() - 40
        os.utime(lock, (old, old))
        taken = self.script("swarm.acquire('PROBE.json', 'WAITER', wait_s=5)\n"
                            "swarm.release('PROBE.json', 'WAITER')\n")
        self.assertEqual(taken.returncode, 0, taken.stdout + taken.stderr)
        lines = self.takeovers()
        self.assertEqual(len(lines), 1, lines)
        self.assertIn("its own age", lines[0])
        held = self.script(
            "import datetime\n"
            "then = (datetime.datetime.now().astimezone() - datetime.timedelta(seconds=40)).isoformat(timespec='seconds')\n"
            "path = swarm.lock_path('PROBE.json')\n"
            "path.write_text(json.dumps({'owner': 'HOLDER', 'time': then, 'file': 'PROBE.json'}), encoding='utf-8')\n"
            "swarm.acquire('PROBE.json', 'WAITER', wait_s=1.5)\n")
        self.assertNotEqual(held.returncode, 0)
        self.assertIn("TimeoutError", held.stderr)
        self.assertIn("HOLDER", held.stderr)
        self.assertTrue(lock.exists())
        self.assertEqual(len(self.takeovers()), 1)

    def test_a_writer_that_lost_its_lock_while_it_wrote_throws_its_file_away(self):
        """C-709R: the temporary file is written first, under a name of the process's own, and the lock is asked
        directly before the rename. The lock lost: nothing is written and no temporary file stays; still its own: the
        file is written."""
        result = self.script(
            "path = swarm.SWARM / 'PROBE_DATA.json'\n"
            "swarm.write_json(path, {'n': 1})\n"
            "print(swarm._write_json_while_mine(path, {'n': 2}, lambda: False))\n"
            "print(json.loads(path.read_text(encoding='utf-8'))['n'])\n"
            "print(swarm._write_json_while_mine(path, {'n': 3}, lambda: True))\n"
            "print(json.loads(path.read_text(encoding='utf-8'))['n'])\n"
            "print(sorted(entry.name for entry in swarm.SWARM.iterdir() if entry.name.endswith('.tmp')))\n")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(result.stdout.split("\n")[:5], ["False", "1", "True", "3", "[]"])

    def test_four_writers_at_once_lose_no_write_and_take_nothing_over(self):
        """Four processes add one to a number in a file, twenty times each, each under the lock: eighty at the end,
        no takeover, no error - whatever instant a waiter looks at the lock file in (just created and still empty,
        just released and gone)."""
        body = ("path = swarm.SWARM / 'COUNT.json'\n"
                "for _ in range(20):\n"
                "    with swarm.locked('COUNT.json', sys.argv[1]):\n"
                "        number = swarm.read_json(path, {'n': 0})['n']\n"
                "        swarm.write_json(path, {'n': number + 1})\n")
        writers = [self.start(body, f"WRITER-{index}") for index in range(4)]
        for process in writers:
            code, out, err = self.ended(process, timeout=240)
            self.assertEqual(code, 0, out + err)
        self.assertEqual(json.loads((self.swarm / "COUNT.json").read_text(encoding="utf-8")), {"n": 80})
        self.assertEqual(self.takeovers(), [])

    def test_a_writer_that_stood_still_inside_its_lock_reads_again_and_no_heartbeat_is_lost(self):
        """The heartbeat's lock is taken over after a minute (here: a second). A LIVE writer that stood still inside
        it for longer wrote what it had read BEFORE the takeover - and the heartbeat of the chat that took the lock
        over was gone. Now it sees that the lock is not its own any more and reads again: both heartbeats stand."""
        inside, go_on = self.folder / "inside.txt", self.folder / "go_on.txt"
        slow = self.start(
            "swarm.HEARTBEAT_LOCK_STALE_S = 1.0\n"
            "plain, calls = swarm.read_json, []\n"
            "def read_and_stand_still(path, default):\n"
            "    data = plain(path, default)\n"
            "    if path.name == 'HEARTBEAT.json' and not calls:\n"
            "        calls.append(1)\n"
            "        open(sys.argv[1], 'w').write('inside')\n"
            "        end = time.time() + 80\n"
            "        while not os.path.exists(sys.argv[2]) and time.time() < end:\n"
            "            time.sleep(0.05)\n"
            "    return data\n"
            "swarm.read_json = read_and_stand_still\n"
            "swarm.heartbeat('BUILDER-A', 'B-900: the writer that stood still')\n", str(inside), str(go_on))
        self.wait_for(inside)
        quick = self.script("swarm.HEARTBEAT_LOCK_STALE_S = 1.0\n"
                            "swarm.heartbeat('BUILDER-B', 'B-901: the one that took the lock over')\n")
        self.assertEqual(quick.returncode, 0, quick.stdout + quick.stderr)
        go_on.write_text("go on", encoding="utf-8")                  # the slow writer wakes up - its lock is gone
        code, out, err = self.ended(slow)
        self.assertEqual(code, 0, out + err)
        beats = json.loads((self.swarm / "HEARTBEAT.json").read_text(encoding="utf-8"))
        self.assertIn("B-901", beats.get("BUILDER-B", {}).get("task", ""))      # not lost to the slow writer
        self.assertIn("B-900", beats.get("BUILDER-A", {}).get("task", ""))      # and the slow one's own is there
        lines = self.takeovers()
        self.assertEqual(len(lines), 1, lines)
        self.assertIn("BUILDER-B took over stale lock HEARTBEAT.json.lock of BUILDER-A", lines[0])
        self.assertFalse((self.swarm / "locks" / "HEARTBEAT.json.lock").exists())

    def test_release_leaves_the_lock_of_another_process_of_the_same_role_and_unlock_goes_by_the_name(self):
        """A role has more than one process (a chat and its runners). One whose lock was taken over by another of
        the same role must not remove that one's lock when it comes to its own release; the commands `lock` and
        `unlock`, which hold a lock from one process to the next, go by the owner's name as before."""
        done = self.script(
            "token = swarm.acquire('PROBE.json', 'BUILDER-A')\n"
            "path = swarm.lock_path('PROBE.json')\n"
            "print(swarm.lock_is_mine('PROBE.json', token))\n"
            "path.write_text(json.dumps({'owner': 'BUILDER-A', 'time': swarm.now(), 'file': 'PROBE.json',\n"
            "                            'token': 'another-process'}), encoding='utf-8')\n"
            "print(swarm.lock_is_mine('PROBE.json', token))\n"
            "swarm.release('PROBE.json', 'BUILDER-A')\n"
            "print(path.exists())\n")
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertEqual(done.stdout.split(), ["True", "False", "True"])
        lock = self.swarm / "locks" / "PROBE.json.lock"
        lock.unlink()
        self.tool("lock", "PROBE.json", "BUILDER-A")
        self.assertTrue(lock.exists())
        self.tool("unlock", "PROBE.json", "BUILDER-B")              # another role's name: the lock stays
        self.assertTrue(lock.exists())
        self.tool("unlock", "PROBE.json", "BUILDER-A")
        self.assertFalse(lock.exists())


class ATaskTheCoordinatorClosed(SwarmToolCase):
    """D-382 (the owner's order of 2026-12-05 03:51): seven BUILDER tasks stood in the verification queue as 'FAILED:
    its builder repairs, then its checker again' for up to two and a half days - six of them repaired under ids of
    their own or taken back by the loop, looked at by nobody. The coordinator CLOSES such a task: it waits for nothing
    any more, says how and why, and keeps its failed stamp."""

    def a_swarm(self):
        stamp = datetime.now().astimezone().isoformat(timespec="seconds")
        fail = {"result": "fail", "by": "CHECKER-V2", "time": stamp, "note": "FAIL on one clause"}
        self.tasks(
            {"id": "B-910", "role": "BUILDER-A", "status": "done", "finished_at": stamp, "verified": dict(fail),
             "verifications": [dict(fail)]},
            {"id": "B-911", "role": "BUILDER-A", "status": "todo", "depends_on": ["B-910"]},
            {"id": "B-912", "role": "BUILDER-A", "status": "done", "finished_at": stamp,
             "verified": {"result": "pass", "by": "CHECKER-V", "time": stamp, "note": "PASS"}},
            {"id": "B-913", "role": "BUILDER-B", "status": "claimed", "owner": "BUILDER-B", "claimed_at": stamp},
            {"id": "B-914", "role": "BUILDER-C", "status": "todo"},
            {"id": "B-915", "role": "BUILDER-C", "status": "done", "finished_at": stamp,
             "verifying": {"by": "CHECKER-V", "since": stamp}},
            {"id": "K-910", "role": "CHECKER-V", "status": "done"})
        return fail

    def test_a_closed_task_leaves_the_queue_keeps_its_stamp_and_counts_as_done_for_what_depends_on_it(self):
        fail = self.a_swarm()
        before = self.tool("status").stdout
        self.assertIn("VERIFICATION FAILED: B-910", before)
        self.assertIn("B-910 (FAILED with CHECKER-V2)", before)
        said = self.tool("close", "B-910", "repaired by B-910R (PASS) - in force", "its one failed clause is met "
                         "by B-910R, which passed and is kept", "--see", "B-910R,L-799",
                         "--order", "the owner's order of 03:51").stdout
        self.assertIn("B-910 closed (it was done): repaired by B-910R (PASS) - in force", said)
        task = self.task("B-910")
        self.assertEqual(task["status"], "closed")
        self.assertEqual(task["verified"], fail)                              # the checker's stamp is untouched
        self.assertEqual(task["verifications"], [fail])
        closed = task["closed"]
        self.assertEqual((closed["by"], closed["was"], closed["see"], closed["order"]),
                         ("COORDINATOR", "done", ["B-910R", "L-799"], "the owner's order of 03:51"))
        self.assertIn("which passed and is kept", closed["why"])
        self.assertTrue(task["note"].startswith("CLOSED "))
        after = self.tool("status").stdout
        self.assertNotIn("VERIFICATION FAILED", after)
        self.assertNotIn("B-910 (FAILED", after)
        self.assertIn("closed by the coordinator", after)
        self.assertNotIn("B-910", self.tool("tasks", "--unverified").stdout)
        listed = self.tool("tasks", "--status", "closed").stdout
        self.assertIn("B-910", listed)
        self.assertIn("(it was done): repaired by B-910R (PASS) - in force  -> B-910R, L-799", listed)
        self.assertIn("claimed", self.tool("claim", "B-911", "BUILDER-A").stdout)   # its depends_on is a closed task

    def test_what_is_not_closed_and_what_a_closed_task_refuses(self):
        self.a_swarm()
        for task_id, words in (("B-912", "there is nothing to close"),          # done and verified
                               ("K-910", "there is nothing to close"),          # done, no checker stamps it
                               ("B-913", "is claimed by BUILDER-B"),             # somebody works on it
                               ("B-915", "under a checker's hands")):
            refused = self.tool("close", task_id, "how", "why", ok=False)
            self.assertNotEqual(refused.returncode, 0, task_id)
            self.assertIn(words, refused.stdout + refused.stderr, task_id)
        refused = self.tool("close", "B-910", "how", "  ", ok=False)             # no reason: nothing is closed
        self.assertNotEqual(refused.returncode, 0)
        self.assertEqual(self.task("B-910")["status"], "done")
        self.tool("close", "B-914", "not built - dropped", "its premise was taken back")   # a task never built
        self.assertEqual(self.task("B-914")["closed"]["was"], "todo")
        self.tool("close", "B-910", "taken back by the loop", "the loop took its change back")
        for arguments, words in ((("close", "B-910", "how", "why"), "closed already"),
                                 (("claim", "B-914", "BUILDER-C"), "is closed by the coordinator"),
                                 (("release", "B-910", "BUILDER-A", "once more"), "is closed by the coordinator"),
                                 (("done", "B-910", "COORDINATOR", "again"), "is closed by the coordinator"),
                                 (("verify-claim", "CHECKER-V2", "B-910"), "only a done task can be verified")):
            refused = self.tool(*arguments, ok=False)
            self.assertNotEqual(refused.returncode, 0, arguments)
            self.assertIn(words, refused.stdout + refused.stderr, arguments)
        self.assertEqual(self.task("B-910")["verified"]["result"], "fail")


if __name__ == "__main__":
    unittest.main()
