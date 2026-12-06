"""Tests of tools/coordinator_pause.py - the coordinator's helpers for a gap between judged runs (D-276) and for
the pauses of 2026-12-03 15:00 (D-271, D-278) and 2026-12-04 15:00 (D-352). The helper is loaded as the coordinator loads it (exec of its
text) into a namespace of stand-ins; nothing of the real swarm is touched.

    python tests/test_coordinator_pause.py
"""
from __future__ import annotations

import datetime
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HELPER = ROOT / "tools" / "coordinator_pause.py"


class FakeSwarm:
    def __init__(self):
        self.jobs = []
        self.judged = None
        self.tasks = []

    def jobs_rows(self):
        return list(self.jobs)

    def judged_run(self):
        return self.judged

    def load_tasks(self):
        return {"tasks": list(self.tasks)}


def load_helper(folder):
    """The helper's names in a namespace of stand-ins; returns (namespace, sent messages, fake swarm, ledger)."""
    sent = []
    swarm = FakeSwarm()
    ledger = {
        "BUILDER-A": {"hand_over_now": "", "new_chat_seen": ""},
        "CHECKER-V": {"hand_over_now": "01:41:16", "new_chat_seen": "01:48:46"},
    }
    state_file = folder / "STATE.md"
    state_file.write_text("# STATE\n\n<!-- HANDOVER BEGIN -->\n## HANDOVER\nbody\n<!-- HANDOVER END -->\n\nolder\n", encoding="utf-8")
    (folder / "swarm").mkdir()

    def tell(role, text):
        sent.append((role, text))

    def write_lf(path, text):
        Path(path).write_bytes(text.replace("\r\n", "\n").encode("utf-8"))

    namespace = {
        "ES": folder,
        "SWARM_TOOL": swarm,
        "tell": tell,
        "write_lf": write_lf,
        "state_path": state_file,
        "read_ledger": lambda: ledger,
    }
    exec(compile(HELPER.read_text(encoding="utf-8"), str(HELPER), "exec"), namespace)
    return namespace, sent, swarm, ledger


class Base(unittest.TestCase):
    def setUp(self):
        self.folder = Path(tempfile.mkdtemp(prefix="pause_test_"))
        self.names, self.sent, self.swarm, self.ledger = load_helper(self.folder)

    def tearDown(self):
        shutil.rmtree(self.folder, ignore_errors=True)

    @staticmethod
    def at(hours, minutes, seconds=0):
        return datetime.datetime(2026, 12, 3, hours, minutes, seconds)


class GapClose(Base):
    def test_closing_line_goes_to_all_six_and_names_the_minute_of_the_go(self):
        closed = self.names["close_gap"]("batch2_on", "08:50", now=self.at(8, 44))
        self.assertEqual(closed, "08:44")
        self.assertEqual([role for role, _text in self.sent], list(self.names["PAUSE_WORKERS"]))
        for role, text in self.sent:
            self.assertTrue(text.startswith(f"COORDINATOR to {role} - THE GAP IS CLOSED (08:44)"))
            self.assertIn("at 08:50, not before", text)
            self.assertIn("batch2_on", text)

    def test_a_go_less_than_five_minutes_after_the_closing_line_is_refused(self):
        with self.assertRaises(ValueError):
            self.names["close_gap"]("batch2_on", "08:47", now=self.at(8, 44))
        self.assertEqual(self.sent, [])

    def test_go_is_not_allowed_before_five_minutes_and_before_its_minute(self):
        allowed, reasons = self.names["go_allowed"]("08:44", "08:50", now=self.at(8, 46))
        self.assertFalse(allowed)
        self.assertEqual(len(reasons), 2)
        self.assertIn("not 5 minutes old", reasons[0])
        self.assertIn("08:50 is not reached", reasons[1])

    def test_the_case_of_02_06_the_announced_minute_is_not_reached_although_no_job_runs(self):
        # 2026-12-03: announced 02:15, JOBS.json empty at 02:06 - the GO went out and two short jobs ran into the run
        allowed, reasons = self.names["go_allowed"]("02:00", "02:15", now=self.at(2, 6))
        self.assertFalse(allowed)
        self.assertEqual(reasons, ["the announced minute 02:15 is not reached"])

    def test_go_is_not_allowed_while_a_job_runs_a_run_goes_or_a_refresh_is_in_flight(self):
        self.swarm.jobs = [{"owner": "BUILDER-C", "name": "b510_control"}]
        self.swarm.judged = {"run": "batch1_on_three"}
        self.ledger["BUILDER-A"]["hand_over_now"] = "05:22:00"
        allowed, reasons = self.names["go_allowed"]("08:44", "08:50", now=self.at(8, 51))
        self.assertFalse(allowed)
        self.assertEqual(len(reasons), 3)
        self.assertIn("BUILDER-C:b510_control", reasons[0])
        self.assertIn("judged run", reasons[1])
        self.assertIn("BUILDER-A", reasons[2])

    def test_the_coordinators_own_refresh_does_not_hold_the_go(self):
        # after its own refresh the ledger's entry COORDINATOR has no 'new chat seen': the chat that asks is that chat
        self.ledger["COORDINATOR"] = {"hand_over_now": "04:58:00", "new_chat_seen": ""}
        allowed, reasons = self.names["go_allowed"]("05:30", "05:36", now=self.at(5, 36, 10))
        self.assertTrue(allowed, reasons)

    def test_go_is_allowed_when_all_holds(self):
        allowed, reasons = self.names["go_allowed"]("08:44", "08:50", now=self.at(8, 50, 5))
        self.assertTrue(allowed, reasons)
        self.assertEqual(reasons, [])


class Pause(Base):
    def test_no_judged_run_starts_with_a_planned_end_after_14_45(self):
        may_start = self.names["judged_run_may_start"]
        self.assertTrue(may_start("14:45", now=self.at(9, 0)))
        self.assertTrue(may_start("12:10", now=self.at(9, 0)))
        self.assertFalse(may_start("14:46", now=self.at(9, 0)))
        self.assertFalse(may_start("15:20", now=self.at(11, 0)))

    def test_the_last_steps_are_not_sent_before_14_25(self):
        with self.assertRaises(RuntimeError):
            self.names["last_steps"](now=self.at(13, 50))
        self.assertEqual(self.sent, [])

    def test_the_last_steps_go_to_all_six_and_return_what_runs(self):
        self.swarm.jobs = [{"owner": "CHECKER-B", "name": "batch2_on", "task": "K-503", "command": "run"}]
        self.swarm.judged = {"run": "batch2_on"}
        result = self.names["last_steps"](now=self.at(14, 30))
        self.assertEqual([role for role, _text in self.sent], list(self.names["PAUSE_WORKERS"]))
        self.assertIn("cannot END by 14:55", self.sent[0][1])
        self.assertIn("heartbeat BUILDER-A", self.sent[0][1])
        self.assertEqual(result["jobs"][0]["name"], "batch2_on")
        self.assertEqual(result["judged_run"], {"run": "batch2_on"})

    def test_stop_is_refused_before_14_55(self):
        with self.assertRaises(RuntimeError):
            self.names["write_stop"](now=self.at(14, 40))
        self.assertFalse((self.folder / "swarm" / "STOP.txt").exists())
        self.assertEqual(self.sent, [])

    def test_stop_at_15_00_writes_the_file_and_tells_all_six_once(self):
        said = self.names["write_stop"](now=self.at(15, 0))
        stop_file = self.folder / "swarm" / "STOP.txt"
        self.assertTrue(stop_file.exists())
        self.assertIn("PAUSE since 2026-12-03 15:00", stop_file.read_text(encoding="utf-8"))
        self.assertNotIn(b"\r", stop_file.read_bytes())
        self.assertEqual([role for role, _text in self.sent], list(self.names["PAUSE_WORKERS"]))
        self.assertIn("--state stopped", self.sent[3][1])
        self.assertIn("heartbeat CHECKER-V ", self.sent[3][1])
        self.assertIn("six chats told", said)
        again = self.names["write_stop"](now=self.at(15, 1))
        self.assertEqual(again, "STOP.txt stands already")
        self.assertEqual(len(self.sent), 6)

    def test_stop_before_its_time_needs_force(self):
        said = self.names["write_stop"](now=self.at(11, 0), force=True)
        self.assertIn("STOP.txt written 11:00", said)

    def test_the_snapshot_names_jobs_claims_and_verifications(self):
        self.swarm.jobs = [
            {"owner": "BUILDER-A", "name": "b324_esc_pair", "task": "B-324", "started": "14:20", "command": "python x.py"},
        ]
        self.swarm.tasks = [
            {"id": "B-325", "status": "claimed", "owner": "BUILDER-A"},
            {"id": "B-510", "status": "claimed", "owner": "BUILDER-C"},
            {"id": "B-506", "status": "done", "verified": None,
             "verifying": {"by": "CHECKER-V", "measured": {"time": "21:54"}}},
            {"id": "B-509", "status": "done", "verified": None, "verifying": {"by": "CHECKER-V2"}},
            {"id": "B-508", "status": "done", "verified": None},
            {"id": "B-504", "status": "done", "verified": {"result": "pass"}},
            {"id": "K-701", "status": "todo", "owner": ""},
            {"id": "K-223", "status": "done", "verified": None},      # a checker's own task: nobody stamps it
            {"id": "C-704", "status": "done"},
        ]
        snapshot = self.names["pause_snapshot"]()
        self.assertEqual(snapshot["claims"]["BUILDER-A"], ["B-325"])
        self.assertEqual(snapshot["claims"]["BUILDER-C"], ["B-510"])
        self.assertEqual(snapshot["verifying"]["CHECKER-V"], ["B-506 (measured)"])
        self.assertEqual(snapshot["verifying"]["CHECKER-V2"], ["B-509 (in work)"])
        self.assertEqual(snapshot["waiting_unverified"], ["B-508"])
        text = self.names["snapshot_markdown"](snapshot)
        self.assertIn("Judged run at the stop: none", text)
        self.assertIn("BUILDER-A | task B-324 | `b324_esc_pair`", text)
        self.assertIn("command: `python x.py`", text)
        self.assertIn("- CHECKER-B: claims none; verifications none", text)
        self.assertIn("Done and waiting for a checker: B-508", text)

    def test_the_stop_section_goes_under_the_title_and_above_the_handover(self):
        self.names["install_stop_section"]("## STOP - the pause of 15:00\n\n- what ran\n")
        text = (self.folder / "STATE.md").read_text(encoding="utf-8")
        self.assertTrue(text.startswith("# STATE\n\n## STOP - the pause of 15:00\n\n- what ran\n\n<!-- HANDOVER BEGIN -->"))
        self.assertIn("older", text)
        with self.assertRaises(ValueError):
            self.names["install_stop_section"]("no heading")


class OneLook(Base):
    def test_the_status_line_names_ages_jobs_memory_and_the_judged_run(self):
        beats = {
            "BUILDER-A": {"time": "2026-12-03T04:00:00+05:30"},
            "CHECKER-B": {"time": "2026-12-03T03:52:10+05:30"},
        }
        (self.folder / "swarm" / "HEARTBEAT.json").write_text(json.dumps(beats), encoding="utf-8")
        self.swarm.jobs = [{"owner": "CHECKER-B", "name": "batch1_on_three", "max_mb": 0.0},
                           {"owner": "BUILDER-C", "name": "probe", "max_mb": 800.0}]
        self.swarm.judged = {"label": "the ON run", "by": "CHECKER-B", "started": "2026-12-03T02:07:29+05:30"}
        memory = {"ram_total": 15.82, "ram_free": 3.58, "commit_limit": 27.12, "commit_free": 4.52}
        line = self.names["status_line"](now=self.at(4, 2, 30), memory=memory)
        self.assertTrue(line.startswith("04:02:30 | heartbeat ages (min): BUILDER-A 2, BUILDER-B ?, "))
        self.assertIn("CHECKER-B 10", line)
        self.assertIn("jobs running 2: CHECKER-B:0; BUILDER-C:800", line)
        self.assertIn("RAM free 3.58 GB, commit free 4.52 of 27.12", line)
        self.assertTrue(line.endswith("judged run: yes, since 02:07"))

    def test_the_status_line_without_jobs_and_without_a_run(self):
        memory = {"ram_total": 15.82, "ram_free": 5.6, "commit_limit": 24.82, "commit_free": 6.7}
        line = self.names["status_line"](now=self.at(5, 0), memory=memory)
        self.assertIn("jobs running 0 |", line)
        self.assertTrue(line.endswith("judged run: no"))


class PauseOfTheFourth(Base):
    """The pause of 2026-12-04 15:00 (the owner's order of 06:58 that day; D-352): every job ends before 14:45, the
    swarm resumes in new chats, the last heartbeat is a full stop."""

    @staticmethod
    def on(hours, minutes, day=4):
        return datetime.datetime(2026, 12, day, hours, minutes)

    def test_no_judged_run_and_no_job_starts_with_a_planned_end_after_14_45(self):
        self.assertTrue(self.names["judged_run_may_start"]("14:45", now=self.on(9, 0)))
        self.assertFalse(self.names["judged_run_may_start"]("14:46", now=self.on(9, 0)))
        self.assertTrue(self.names["job_may_start"]("14:45", now=self.on(12, 30)))
        self.assertFalse(self.names["job_may_start"]("14:50", now=self.on(12, 30)))
        # the day before, a job could end by 14:55
        self.assertTrue(self.names["job_may_start"]("14:50", now=self.at(12, 30)))

    def test_after_the_stop_nothing_starts_while_stop_txt_stands(self):
        stop_file = self.folder / "swarm" / "STOP.txt"
        stop_file.write_text("PAUSE", encoding="utf-8")
        self.assertFalse(self.names["judged_run_may_start"]("23:00", now=self.on(19, 30)))
        self.assertFalse(self.names["job_may_start"]("19:40", now=self.on(19, 30)))
        stop_file.unlink()
        self.assertTrue(self.names["judged_run_may_start"]("23:00", now=self.on(19, 30)))
        self.assertTrue(self.names["job_may_start"]("19:40", now=self.on(19, 30)))

    def test_the_last_steps_name_14_45_the_order_and_the_full_handover(self):
        with self.assertRaises(RuntimeError):
            self.names["last_steps"](now=self.on(13, 50))
        self.assertEqual(self.sent, [])
        self.names["last_steps"](now=self.on(14, 30))
        self.assertEqual([role for role, _text in self.sent], list(self.names["PAUSE_WORKERS"]))
        text = self.sent[1][1]
        self.assertTrue(text.startswith("COORDINATOR to BUILDER-B - 14:30, THE LAST STEPS BEFORE THE PAUSE OF 15:00"))
        self.assertIn("D-352", text)
        self.assertNotIn("D-271", text)
        self.assertIn("cannot END by 14:45", text)
        self.assertIn("FULL HANDOVER", text)
        self.assertIn("between 18:30 and 19:00 in NEW chats", text)
        self.assertIn('`FIRST COMMAND: python tools/swarm.py heartbeat BUILDER-B "new chat - reading the handover"`', text)
        self.assertIn("neither the word REFRESH nor the word HANDOVER in capitals", text)
        self.assertIn("If at 15:05 there is no STOP.txt", text)

    def test_stop_is_refused_before_14_55_and_written_at_15_00(self):
        with self.assertRaises(RuntimeError):
            self.names["write_stop"](now=self.on(14, 40))
        self.assertFalse((self.folder / "swarm" / "STOP.txt").exists())
        self.assertEqual(self.sent, [])
        said = self.names["write_stop"](now=self.on(15, 0))
        self.assertIn("STOP.txt written 15:00", said)
        file_text = (self.folder / "swarm" / "STOP.txt").read_text(encoding="utf-8")
        self.assertIn("PAUSE since 2026-12-04 15:00 by the owner's order (D-352)", file_text)
        self.assertIn("between 18:30 and 19:00 in NEW chats", file_text)
        self.assertIn("deletes this file as its first step after it has read STATE.md", file_text)
        self.assertEqual([role for role, _text in self.sent], list(self.names["PAUSE_WORKERS"]))
        line = self.sent[5][1]
        self.assertTrue(line.startswith("COORDINATOR to CHECKER-V2 - 15:00: THE RUN PAUSES NOW (the owner's order; D-352)"))
        self.assertIn('heartbeat CHECKER-V2 "SAVED - <one line>" --state stopped', line)
        self.assertIn("neither the word REFRESH nor the word HANDOVER in capitals", line)

    def test_a_last_heartbeat_with_one_of_the_two_words_is_no_full_stop(self):
        full_stop = self.names["last_heartbeat_is_a_full_stop"]
        self.assertTrue(full_stop("SAVED - the handover stands at the top of STATE.md; no job runs"))
        self.assertFalse(full_stop("SAVED - THE HANDOVER STANDS at the top of STATE.md"))
        self.assertFalse(full_stop("SAVED - REFRESH asked for at 14:10"))


class NoPauseDay(Base):
    """A day the owner ordered no pause for: nothing of the pause happens by a slip of the hand."""

    @staticmethod
    def on(hours, minutes):
        return datetime.datetime(2026, 12, 5, hours, minutes)

    def test_a_judged_run_and_a_job_may_start(self):
        self.assertTrue(self.names["judged_run_may_start"]("23:50", now=self.on(9, 0)))
        self.assertTrue(self.names["job_may_start"]("23:50", now=self.on(16, 0)))

    def test_no_last_steps_go_out(self):
        with self.assertRaises(RuntimeError):
            self.names["last_steps"](now=self.on(14, 30))
        self.assertEqual(self.sent, [])

    def test_stop_txt_is_written_only_with_force(self):
        with self.assertRaises(RuntimeError):
            self.names["write_stop"](now=self.on(15, 0))
        self.assertFalse((self.folder / "swarm" / "STOP.txt").exists())
        self.assertEqual(self.sent, [])
        said = self.names["write_stop"](now=self.on(15, 0), force=True)
        self.assertIn("STOP.txt written 15:00", said)
        self.assertIn("by the owner's order: the run pauses", (self.folder / "swarm" / "STOP.txt").read_text(encoding="utf-8"))
        self.assertIn("THE RUN PAUSES NOW (the owner's order).", self.sent[0][1])


class StateFile(Base):
    def test_the_stop_section_goes_into_state_md_of_the_project_whatever_the_session_variable_holds(self):
        # D-309: a session variable `state_path` that pointed elsewhere took the section with it
        elsewhere = self.folder / "elsewhere.md"
        elsewhere.write_text("# OTHER\n\nbody\n", encoding="utf-8")
        self.names["state_path"] = elsewhere
        self.names["install_stop_section"]("## STOP - the pause of 15:00\n\n- what ran\n")
        self.assertEqual(elsewhere.read_text(encoding="utf-8"), "# OTHER\n\nbody\n")
        self.assertTrue((self.folder / "STATE.md").read_text(encoding="utf-8").startswith("# STATE\n\n## STOP - the pause"))


if __name__ == "__main__":
    sys.exit(0 if unittest.main(exit=False, verbosity=1).result.wasSuccessful() else 1)
