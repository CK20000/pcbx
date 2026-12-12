"""Tests of tools/swarm.py (v2) - the shared files of the swarm, the stamp, the move script, hidden jobs.

Every test works in a scratch root (PCBX_SWARM_ROOT) with a small tree of its own: ES2/swarm is never touched.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TOOL = ROOT / "tools" / "swarm.py"
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


class Scratch(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory(prefix="swarm_v2_")
        self.root = Path(self.folder.name)
        (self.root / "swarm").mkdir()
        (self.root / "pcbx").mkdir()
        (self.root / "knowledge").mkdir()
        (self.root / "pcbx" / "area.py").write_text("VALUE = 1\n", encoding="utf-8")
        (self.root / "knowledge" / "improvements.yaml").write_bytes(b"# switches\r\nkept: [L-722, L-702]\r\nreverted: [L-701]\r\n")
        progress = {"schema": 3, "phases": [
            {"id": "F1", "weight": 3, "items": [{"id": "F1-1", "text": "area model"}, {"id": "F1-2", "text": "proof"}]},
            {"id": "F2", "weight": 1, "items": [{"id": "F2-1", "text": "regions"}]}]}
        (self.root / "swarm" / "PROGRESS.json").write_text(json.dumps(progress), encoding="utf-8")

    def tearDown(self):
        deadline = time.time() + 20
        while time.time() < deadline and self.json("JOBS.json").get("jobs"):
            time.sleep(0.3)
        try:
            self.folder.cleanup()
        except OSError:
            pass

    def run_tool(self, *arguments, ok=True, environment=None):
        done = subprocess.run([sys.executable, str(TOOL), *arguments], capture_output=True, text=True, encoding="utf-8",
                              errors="replace", stdin=subprocess.DEVNULL, creationflags=NO_WINDOW,
                              env=dict(os.environ, PCBX_SWARM_ROOT=str(self.root), **(environment or {})))
        if ok:
            self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        else:
            self.assertEqual(done.returncode, 2, done.stdout + done.stderr)
            self.assertIn("REFUSED", done.stdout)
        return done.stdout

    def json(self, name):
        try:
            return json.loads((self.root / "swarm" / name).read_text(encoding="utf-8"))
        except OSError:
            return {}

    def task(self, task_id):
        return next(task for task in self.json("TASKS.json")["tasks"] if task["id"] == task_id)

    def candidate(self, role="BUILDER-A", text="VALUE = 2\n"):
        self.run_tool("workcopy", role)
        copy = self.root / "work" / role / "tree"
        (copy / "pcbx" / "area.py").write_text(text, encoding="utf-8")
        return copy


class TestTalk(Scratch):
    def test_heartbeat_and_the_refreshers_words(self):
        self.run_tool("heartbeat", "BUILDER-A", "new chat - reading START and STATE", "--new-chat")
        self.run_tool("heartbeat", "BUILDER-A", "A-101: the area model", "--state", "waiting", "--waits-for", "STAMP")
        beat = self.json("HEARTBEAT.json")["BUILDER-A"]
        self.assertEqual((beat["state"], beat["waits_for"], beat["task_id"]), ("waiting", "STAMP", "A-101"))
        self.assertTrue(beat["chat_started"] and beat["since"])
        bare = self.run_tool("heartbeat", "BUILDER-A", "A-101: waiting", "--state", "waiting", ok=False)   # the owner's order no. 42
        self.assertIn("FOR WHOM", bare)
        self.assertEqual(self.json("HEARTBEAT.json")["BUILDER-A"]["task"], "A-101: the area model")           # nothing was written
        text = self.run_tool("heartbeat", "BUILDER-A", "HANDOVER written, REFRESH me", ok=False)
        self.assertIn("refresher", text)
        self.assertNotIn("HANDOVER", self.json("HEARTBEAT.json")["BUILDER-A"]["task"])
        self.run_tool("heartbeat", "BUILDER-A", "C-002: the page's auto-refresh works", ok=False)        # any case, any word
        self.run_tool("heartbeat", "BUILDER-A", "wrote my handovers", ok=False)
        raw = (self.root / "swarm" / "HEARTBEAT.json").read_text(encoding="utf-8").lower()
        self.assertNotIn("refresh", raw)                      # no key and no value of the file holds the words unasked
        self.assertNotIn("handover", raw)
        self.run_tool("heartbeat", "BUILDER-A", "HANDOVER written - REFRESH", "--state", "stopped", "--ask-refresh")
        self.assertIn("REFRESH", self.json("HEARTBEAT.json")["BUILDER-A"]["task"])
        self.run_tool("heartbeat", "NOBODY", "x", ok=False)

    def test_a_runners_beat_does_not_make_the_chat_look_alive(self):
        self.run_tool("heartbeat", "CHECKER", "K-003: baseline")
        first = self.json("HEARTBEAT.json")["CHECKER"]["time"]
        time.sleep(1.1)
        self.run_tool("heartbeat", "CHECKER", "row 3 of 51", "--runner")
        beat = self.json("HEARTBEAT.json")["CHECKER"]
        self.assertEqual(beat["time"], first)
        self.assertEqual(beat["runner"]["text"], "row 3 of 51")

    def test_send_inbox_all(self):
        self.assertIn("BUILDER-B", self.run_tool("send", "ALL", "COORDINATOR", "COORDINATOR to ALL - hello"))
        self.assertIn("hello", self.run_tool("inbox", "BUILDER-B", "--peek"))
        self.assertIn("hello", self.run_tool("inbox", "BUILDER-B"))
        self.assertIn("nothing unread", self.run_tool("inbox", "BUILDER-B"))
        self.assertIn("nothing unread", self.run_tool("inbox", "COORDINATOR"))
        # a message goes out under its own name: '<ROLE> to ...' with another FROM is refused, nothing is written
        said = self.run_tool("send", "COORDINATOR", "CHECKER", "CHECKER-2 to COORDINATOR - a line under the wrong name", ok=False)
        self.assertIn("FROM is CHECKER", said)
        self.assertIn("nothing unread", self.run_tool("inbox", "COORDINATOR", "--peek"))
        self.run_tool("send", "COORDINATOR", "CHECKER-2", "CHECKER-2 to COORDINATOR - under its own name")
        self.run_tool("send", "COORDINATOR", "CHECKER", "CHECKER to COORDINATOR - under its own name too")
        self.run_tool("send", "COORDINATOR", "CHECKER", "MOVED K-001 into the tree - a text that names no sender passes")
        read = self.run_tool("inbox", "COORDINATOR")
        self.assertEqual((read.count("under its own name"), read.count("names no sender")), (2, 1))


class TestStampAndMove(Scratch):
    def add(self, task_id="A-101", role="BUILDER-A", stakes="feature", item="F1-1", switch=""):
        arguments = ["add", task_id, role, "the area model", "--phase", "F1", "--item", item, "--kind", "build", "--size", "M",
                     "--stakes", stakes]
        if switch:
            arguments += ["--switch", switch]
        self.run_tool(*arguments)

    def test_the_whole_way_of_a_change(self):
        self.add()
        copy = self.candidate()
        self.run_tool("claim", "A-101", "BUILDER-A")
        self.run_tool("done", "A-101", "BUILDER-A", "x", "--files", "pcbx/area.py", "--switch", "area", ok=False)
        self.run_tool("done", "A-101", "BUILDER-A", "12 tests pass with the switch on", "--files", "pcbx/area.py",
                      "--switch", "V2-AREA")
        task = self.task("A-101")
        self.assertEqual((task["status"], task["waiting"]["for"], task["waiting"]["what"]), ("done", "CHECKER", "verification"))
        self.assertIn("VERIFY A-101", self.run_tool("inbox", "CHECKER"))
        # never by its own role, never by another builder on a feature, nothing moves without the stamp
        self.run_tool("verify", "A-101", "BUILDER-A", "pass", "x", ok=False)
        self.run_tool("verify", "A-101", "BUILDER-B", "pass", "x", ok=False)
        self.assertIn("no stamp", self.run_tool("move", "A-101", "BUILDER-A", ok=False))
        self.run_tool("verify", "A-101", "CHECKER", "pass", "tests run with PCBX_TRY=V2-AREA: 12 pass; quick set at the floor")
        self.assertEqual(self.task("A-101")["waiting"]["what"], "move")
        self.assertIn("DRY", self.run_tool("move", "A-101", "BUILDER-A", "--dry"))
        self.run_tool("move", "A-101", "BUILDER-A")
        self.assertEqual((self.root / "pcbx" / "area.py").read_text(encoding="utf-8"), "VALUE = 2\n")
        self.assertEqual((self.root / "knowledge" / "improvements.yaml").read_bytes(),
                         b"# switches\r\nkept: [L-722, L-702, V2-AREA]\r\nreverted: [L-701]\r\n")
        task = self.task("A-101")
        self.assertEqual(task["status"], "complete")
        self.assertNotIn("waiting", task)
        self.assertIn("MOVED A-101", self.run_tool("inbox", "COORDINATOR"))
        progress = self.json("PROGRESS.json")
        self.assertEqual(progress["phases"][0]["items"][0]["state"], "done")
        self.assertEqual(progress["phases"][0]["percent"], 50.0)
        self.assertEqual(progress["overall_percent"], 37.5)
        self.assertTrue(copy.exists())

    def test_a_move_commits_what_git_tracks_and_leaves_local_data_out(self):
        def git(*arguments):
            return subprocess.run(["git", "-C", str(self.root), *arguments], capture_output=True, text=True,
                                  stdin=subprocess.DEVNULL, creationflags=NO_WINDOW)
        if git("init", "-q").returncode != 0:
            self.skipTest("no git")
        git("config", "user.name", "test")
        git("config", "user.email", "test@test.local")
        (self.root / ".git" / "info" / "exclude").write_text("/boards/\n/swarm/\n/work/\n", encoding="utf-8")
        git("add", "-A")
        git("commit", "-q", "-m", "start")
        self.add()
        copy = self.candidate()
        (copy / "boards" / "new_board").mkdir(parents=True)
        (copy / "boards" / "new_board" / "LICENSE.md").write_text("MIT", encoding="utf-8")
        self.run_tool("claim", "A-101", "BUILDER-A")
        self.run_tool("done", "A-101", "BUILDER-A", "ready", "--files", "pcbx/area.py", "boards/new_board/LICENSE.md")
        self.run_tool("verify", "A-101", "CHECKER", "pass", "measured")
        self.run_tool("move", "A-101", "BUILDER-A")
        moved = self.task("A-101")["moved"]
        self.assertNotIn("NOT COMMITTED", moved["commit"])
        self.assertIn("1 local data files not in git", moved["commit"])
        self.assertTrue((self.root / "boards" / "new_board" / "LICENSE.md").is_file())
        self.assertEqual(git("status", "--short").stdout.strip(), "")
        self.assertIn("A-101", git("log", "--oneline", "-n", "1").stdout)

    def test_a_file_changed_after_the_stamp_does_not_move(self):
        self.add()
        copy = self.candidate()
        self.run_tool("claim", "A-101", "BUILDER-A")
        self.run_tool("done", "A-101", "BUILDER-A", "ready", "--files", "pcbx/area.py")
        self.run_tool("verify", "A-101", "CHECKER", "pass", "measured")
        (copy / "pcbx" / "area.py").write_text("VALUE = 3\n", encoding="utf-8")
        self.assertIn("without a stamp", self.run_tool("move", "A-101", "BUILDER-A", ok=False))
        self.assertEqual((self.root / "pcbx" / "area.py").read_text(encoding="utf-8"), "VALUE = 1\n")

    def test_a_file_changed_after_done_gets_no_stamp(self):
        self.add()
        copy = self.candidate()
        self.run_tool("claim", "A-101", "BUILDER-A")
        self.run_tool("done", "A-101", "BUILDER-A", "ready", "--files", "pcbx/area.py")
        (copy / "pcbx" / "area.py").write_text("VALUE = 3\n", encoding="utf-8")
        self.assertIn("changed since", self.run_tool("verify", "A-101", "CHECKER", "pass", "measured", ok=False))
        self.run_tool("done", "A-101", "BUILDER-A", "ready again, with the change", "--files", "pcbx/area.py")     # done again
        self.run_tool("verify", "A-101", "CHECKER", "pass", "measured on the new bytes")
        self.run_tool("move", "A-101", "BUILDER-A")
        self.assertEqual((self.root / "pcbx" / "area.py").read_text(encoding="utf-8"), "VALUE = 3\n")

    def test_conflict_when_the_tree_changed_meanwhile(self):
        self.add()
        self.add("B-201", "BUILDER-B", item="F2-1")
        self.candidate("BUILDER-A", "VALUE = 2\n")
        self.candidate("BUILDER-B", "VALUE = 20\n")
        for task_id, role in (("A-101", "BUILDER-A"), ("B-201", "BUILDER-B")):
            self.run_tool("claim", task_id, role)
            self.run_tool("done", task_id, role, "ready", "--files", "pcbx/area.py")
            self.run_tool("verify", task_id, "CHECKER", "pass", "measured")
        self.run_tool("move", "A-101", "BUILDER-A")
        self.assertIn("CONFLICT", self.run_tool("move", "B-201", "BUILDER-B", ok=False))
        self.assertIn("CONFLICT at the move of B-201", self.run_tool("inbox", "COORDINATOR"))
        self.assertEqual((self.root / "pcbx" / "area.py").read_text(encoding="utf-8"), "VALUE = 2\n")
        report = json.loads(self.run_tool("workcopy", "BUILDER-B", "--sync"))
        self.assertEqual(report["conflicts"], ["pcbx/area.py"])
        self.assertTrue((self.root / "work" / "BUILDER-B" / "tree" / "pcbx" / "area.py.tree").exists())
        # a done on the old base is refused until the copy is merged and synced
        self.run_tool("verify", "B-201", "CHECKER", "fail", "conflict", ok=False)
        # the stamped record that met the conflict is synced, merged and SAID DONE AGAIN - its old stamp goes, a new one moves it
        self.run_tool("workcopy", "BUILDER-B", "--sync")
        (self.root / "work" / "BUILDER-B" / "tree" / "pcbx" / "area.py").write_text("VALUE = 22\n", encoding="utf-8")
        self.run_tool("workcopy", "BUILDER-B", "--sync", "--resolved", "pcbx/area.py")
        self.run_tool("done", "B-201", "BUILDER-B", "merged behind A-101", "--files", "pcbx/area.py")
        task = self.task("B-201")
        self.assertEqual((task["status"], "verified" in task), ("done", False))
        self.assertIn("no stamp", self.run_tool("move", "B-201", "BUILDER-B", ok=False))
        self.run_tool("verify", "B-201", "CHECKER", "pass", "a clean merge, its tests green")
        self.run_tool("move", "B-201", "BUILDER-B")
        self.assertEqual((self.root / "pcbx" / "area.py").read_text(encoding="utf-8"), "VALUE = 22\n")

    def test_a_copy_links_the_environment_and_is_deleted_without_following_it(self):
        (self.root / ".venv" / "Scripts").mkdir(parents=True)
        (self.root / ".venv" / "Scripts" / "python.exe").write_text("stand-in", encoding="utf-8")
        report = json.loads(self.run_tool("workcopy", "BUILDER-C", "--name", "plugin"))
        copy = self.root / "work" / "BUILDER-C" / "plugin"
        if os.name == "nt":
            self.assertTrue(report["venv_linked"])
            self.assertTrue((copy / ".venv" / "Scripts" / "python.exe").is_file())
        report = json.loads(self.run_tool("workcopy", "BUILDER-C", "--name", "plugin", "--delete"))
        self.assertFalse(copy.exists())
        self.assertTrue((self.root / ".venv" / "Scripts" / "python.exe").is_file())        # the tree's own is untouched
        self.run_tool("workcopy", "BUILDER-C", "--name", "nothing", "--delete", ok=False)

    def test_sync_brings_untouched_files_up(self):
        self.add()
        self.candidate("BUILDER-A", "VALUE = 2\n")
        self.run_tool("workcopy", "BUILDER-C")
        self.run_tool("claim", "A-101", "BUILDER-A")
        self.run_tool("done", "A-101", "BUILDER-A", "ready", "--files", "pcbx/area.py")
        self.run_tool("verify", "A-101", "CHECKER", "pass", "measured")
        self.run_tool("move", "A-101", "BUILDER-A")
        (self.root / "boards" / "new_board").mkdir(parents=True)
        (self.root / "boards" / "new_board" / "x.kicad_pcb").write_text("(kicad_pcb)", encoding="utf-8")
        report = json.loads(self.run_tool("workcopy", "BUILDER-C", "--sync"))
        self.assertEqual(report["data_added"], 1)                 # a board that is new in the tree comes into the copy
        self.assertTrue((self.root / "work" / "BUILDER-C" / "tree" / "boards" / "new_board" / "x.kicad_pcb").is_file())
        self.assertIn("pcbx/area.py", report["updated"])
        self.assertEqual(report["conflicts"], [])
        self.assertEqual((self.root / "work" / "BUILDER-C" / "tree" / "pcbx" / "area.py").read_text(encoding="utf-8"), "VALUE = 2\n")

    def test_a_copy_made_while_a_move_lands_holds_the_tree_as_it_stands(self):
        """CHECKER-2's trap of 2026-12-08: a move between the copying and the hashing left OLD bytes under NEW hashes."""
        import importlib.util
        from unittest import mock
        with mock.patch.dict(os.environ, {"PCBX_SWARM_ROOT": str(self.root)}):
            spec = importlib.util.spec_from_file_location("swarm_tool_in_this_test", str(TOOL))
            tool = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(tool)
        plain = tool.shutil.copytree

        def copied_then_moved(source, target, **keywords):
            made = plain(source, target, **keywords)
            if Path(source).name == "pcbx":                     # the tree changes right after its folder was copied
                (self.root / "pcbx" / "area.py").write_text("VALUE = 3\n", encoding="utf-8")
            return made

        with mock.patch.object(tool.shutil, "copytree", side_effect=copied_then_moved):
            report = tool.workcopy("BUILDER-B", "late")
        copy = self.root / "work" / "BUILDER-B" / "late"
        self.assertEqual((copy / "pcbx" / "area.py").read_text(encoding="utf-8"), "VALUE = 3\n")     # the tree as it stands
        self.assertEqual(report.get("copied_again"), 1)
        base = json.loads((copy / ".base.json").read_text(encoding="utf-8"))["files"]
        self.assertEqual(base["pcbx/area.py"], tool.sha256_of(copy / "pcbx" / "area.py"))            # the base is what the copy holds
        again = json.loads(self.run_tool("workcopy", "BUILDER-B", "--name", "late", "--sync"))
        self.assertEqual((again["kept_yours"], again["updated"], again["conflicts"]), (0, [], []))

    def test_failed_waits_for_repair_and_small_is_cross_checked(self):
        self.add(stakes="small")
        self.candidate()
        self.run_tool("claim", "A-101", "BUILDER-A")
        self.run_tool("done", "A-101", "BUILDER-A", "ready", "--files", "pcbx/area.py")
        self.assertEqual(self.task("A-101")["waiting"]["for"], "CHECKER")          # small, but pcbx/area.py is the engine (D-036)
        self.assertIn("D-036", self.run_tool("verify", "A-101", "BUILDER-C", "pass", "x", ok=False))
        self.run_tool("verify", "A-101", "BUILDER-C", "fail", "the test fails with the switch on")
        task = self.task("A-101")
        self.assertEqual((task["status"], task["waiting"]["for"], task["waiting"]["what"]), ("failed", "BUILDER-A", "repair"))
        self.assertEqual(self.json("PROGRESS.json")["phases"][0]["items"][0]["state"], "failed")
        since = task["waiting"]["since"]
        time.sleep(1.1)
        self.run_tool("done", "A-101", "BUILDER-A", "mended", "--files", "pcbx/area.py")
        task = self.task("A-101")
        self.assertEqual(task["waiting"]["what"], "verification")
        self.assertGreater(task["waiting"]["since"], since)          # the wait counts from the moment it started waiting
        self.run_tool("verify", "A-101", "CHECKER", "pass", "now it passes, and the quick run is at the floor")
        self.run_tool("move", "A-101", "BUILDER-A")
        self.assertEqual(self.task("A-101")["status"], "complete")

    def test_a_small_change_of_the_plugin_is_cross_checked_by_a_builder(self):
        folder = self.root / "pcbx" / "plugin" / "pcbx_kicad"
        folder.mkdir(parents=True)
        (folder / "dialog.py").write_text("NAME = None\n", encoding="utf-8")
        self.add(task_id="C-101", role="BUILDER-C", stakes="small")
        self.run_tool("workcopy", "BUILDER-C")
        copy = self.root / "work" / "BUILDER-C" / "tree"
        (copy / "pcbx" / "plugin" / "pcbx_kicad" / "dialog.py").write_text("NAME = 'values'\n", encoding="utf-8")
        self.run_tool("claim", "C-101", "BUILDER-C")
        self.run_tool("done", "C-101", "BUILDER-C", "the controls have names", "--files", "pcbx/plugin/pcbx_kicad/dialog.py")
        self.assertEqual(self.task("C-101")["waiting"]["for"], "any other role")     # KiCad alone loads the plugin (D-049)
        self.run_tool("verify", "C-101", "BUILDER-A", "pass", "the plugin's tests pass on the candidate")
        self.run_tool("move", "C-101", "BUILDER-C")
        self.assertEqual(self.task("C-101")["status"], "complete")
        self.assertEqual((self.root / "pcbx" / "plugin" / "pcbx_kicad" / "dialog.py").read_text(encoding="utf-8"), "NAME = 'values'\n")

    def test_one_shared_queue_from_the_second_checkers_first_heartbeat(self):
        self.run_tool("add", "B-201", "BUILDER-B", "regions", "--phase", "F2", "--item", "F2-1", "--kind", "build", "--size", "M",
                      "--stakes", "feature")
        self.candidate(role="BUILDER-B", text="VALUE = 3\n")
        self.run_tool("claim", "B-201", "BUILDER-B")
        self.run_tool("done", "B-201", "BUILDER-B", "ready", "--files", "pcbx/area.py")
        self.assertEqual(self.task("B-201")["waiting"]["for"], "CHECKER")          # CHECKER-2 has not started: all is the CHECKER's
        self.run_tool("add", "K-001", "CHECKER", "the judge", "--phase", "F4", "--stakes", "feature", ok=False)
        self.run_tool("heartbeat", "CHECKER-2", "new chat - reading START and STATE", "--new-chat")
        self.run_tool("verify", "B-201", "CHECKER", "fail", "the region is in two pieces")
        self.run_tool("done", "B-201", "BUILDER-B", "mended", "--files", "pcbx/area.py")
        task = self.task("B-201")                                                  # the owner's order no. 19: ONE queue ...
        self.assertEqual((task["waiting"]["for"], task["verifying"]["by"]), ("CHECKERS", "CHECKER"))   # ... a repair back to its checker
        self.assertIn("A REPAIR", (self.root / "swarm" / "inbox" / "CHECKER.md").read_text(encoding="utf-8"))
        self.assertIn("a checker verifies it", self.run_tool("verify", "B-201", "BUILDER-C", "pass", "x", ok=False))
        self.assertIn("being verified by CHECKER", self.run_tool("verify", "B-201", "CHECKER-2", "pass", "x", ok=False))
        self.run_tool("give-back", "B-201", "CHECKER-2", "x", ok=False)            # its taker or the coordinator
        self.run_tool("give-back", "B-201", "CHECKER", "the night is mine until morning")
        self.assertIn("B-201", self.run_tool("take", "CHECKER-2"))
        self.run_tool("verify", "B-201", "CHECKER-2", "pass", "one piece, the neck carries its current; the quick run at the floor")
        self.run_tool("move", "B-201", "BUILDER-B")
        self.assertEqual(self.task("B-201")["status"], "complete")

        self.add()                                                                 # A-101, phase F1: the same one queue
        self.candidate(role="BUILDER-A", text="VALUE = 4\n")
        self.run_tool("claim", "A-101", "BUILDER-A")
        self.run_tool("done", "A-101", "BUILDER-A", "ready", "--files", "pcbx/area.py")
        task = self.task("A-101")
        self.assertEqual((task["waiting"]["for"], "verifying" in task, "checker" in task), ("CHECKERS", False, False))
        for name in ("CHECKER", "CHECKER-2"):
            self.assertIn("THE SHARED QUEUE", (self.root / "swarm" / "inbox" / f"{name}.md").read_text(encoding="utf-8"))
        self.run_tool("verify", "A-101", "CHECKER-2", "fail", "a task nobody took: either checker may give the verdict")
        self.run_tool("done", "A-101", "BUILDER-A", "mended", "--files", "pcbx/area.py")
        self.assertEqual(self.task("A-101")["verifying"]["by"], "CHECKER-2")

        self.run_tool("add", "K-001", "CHECKER", "the judge", "--phase", "F4", "--stakes", "feature")    # the other checker verifies it
        self.run_tool("claim", "K-001", "CHECKER")
        self.run_tool("done", "K-001", "CHECKER", "announced, the floor judged again")
        self.assertEqual(self.task("K-001")["waiting"]["for"], "CHECKER-2")
        self.run_tool("verify", "K-001", "CHECKER", "pass", "x", ok=False)
        self.run_tool("take", "CHECKER", "K-001", ok=False)
        self.run_tool("verify", "K-001", "CHECKER-2", "pass", "the fifteen tests, the floor's rows the same")
        self.assertEqual(self.task("K-001")["status"], "complete")
        self.run_tool("run-start", "CHECKER-2", "quick", ok=False)                 # timed runs stay the CHECKER's ONE queue

    def test_rules_of_adding_and_claiming(self):
        self.run_tool("add", "K-001", "CHECKER", "baseline", "--phase", "SETUP", "--stakes", "feature", ok=False)
        self.run_tool("add", "K-001", "CHECKER", "baseline", "--phase", "SETUP", "--stakes", "none", "--kind", "bench")
        self.run_tool("add", "A-102", "BUILDER-A", "x", "--phase", "F1", "--by", "BUILDER-B", ok=False)
        self.run_tool("add", "A-102", "BUILDER-A", "sub-task", "--phase", "F1", "--by", "BUILDER-A", "--depends", "K-001")
        self.run_tool("claim", "A-102", "BUILDER-A", ok=False)
        self.run_tool("claim", "K-001", "BUILDER-A", ok=False)
        self.run_tool("claim", "K-001", "CHECKER")
        self.run_tool("done", "K-001", "CHECKER", "floor written")
        self.assertEqual(self.task("K-001")["status"], "complete")
        self.run_tool("claim", "A-102", "BUILDER-A")
        # the owner's order no. 30 (no builder sits idle): a builder's OWN record said done does not hold its next task
        self.run_tool("add", "A-103", "BUILDER-A", "the next step", "--phase", "F1", "--depends", "A-102")
        self.run_tool("add", "B-201", "BUILDER-B", "another's step", "--phase", "F1", "--depends", "A-102")
        self.assertIn("not complete yet", self.run_tool("claim", "A-103", "BUILDER-A", ok=False))     # claimed is not done
        self.assertIn("not complete yet", self.run_tool("claim", "B-201", "BUILDER-B", ok=False))     # for nobody
        self.candidate()
        self.run_tool("done", "A-102", "BUILDER-A", "ready", "--files", "pcbx/area.py")
        self.assertEqual(self.task("A-102")["status"], "done")
        said = self.run_tool("claim", "A-103", "BUILDER-A")
        self.assertIn("CLAIMED on its own A-102", said)
        self.assertIn("--built-on", said)
        self.assertEqual(self.task("A-103")["status"], "claimed")
        # D-105: ANOTHER role's record said done does not hold it either - built on those bytes, and the claim says whose
        said = self.run_tool("claim", "B-201", "BUILDER-B")
        self.assertIn("CLAIMED on BUILDER-A's A-102", said)
        self.assertIn("--built-on", said)
        self.assertEqual(self.task("B-201")["status"], "claimed")
        self.assertNotIn("its own", self.task("B-201")["history"][-1]["text"])
        # both kinds at once: its own record and another role's, each named
        self.run_tool("add", "B-202", "BUILDER-B", "its own step", "--phase", "F1")
        self.run_tool("claim", "B-202", "BUILDER-B")
        copy_b = self.candidate("BUILDER-B")
        (copy_b / "pcbx" / "power.py").write_text("VALUE = 3\n", encoding="utf-8")
        self.run_tool("done", "B-202", "BUILDER-B", "ready", "--files", "pcbx/power.py")
        self.run_tool("add", "B-203", "BUILDER-B", "on both", "--phase", "F1", "--depends", "A-102,B-202")
        said = self.run_tool("claim", "B-203", "BUILDER-B")
        self.assertIn("CLAIMED on its own B-202 and BUILDER-A's A-102", said)
        # a record that FAILED its check holds a NEW claim (it is open again); a claim made before the fail stays
        self.run_tool("add", "B-204", "BUILDER-B", "after the fail", "--phase", "F1", "--depends", "A-102")
        self.run_tool("verify", "A-102", "CHECKER", "fail", "a row below")
        self.assertEqual(self.task("A-102")["status"], "failed")
        self.assertIn("not complete yet", self.run_tool("claim", "B-204", "BUILDER-B", ok=False))
        self.assertEqual((self.task("A-103")["status"], self.task("B-201")["status"]), ("claimed", "claimed"))


    def test_a_verdict_in_two_parts_moves_the_code_and_keeps_the_switch_later(self):
        start = (self.root / "knowledge" / "improvements.yaml").read_bytes()
        self.add(switch="V2-AREA")
        self.candidate()
        self.run_tool("claim", "A-101", "BUILDER-A")
        self.run_tool("done", "A-101", "BUILDER-A", "ready. ROWS: a.route", "--files", "pcbx/area.py")
        self.run_tool("verify", "A-101", "CHECKER", "fail", "x", "--switch-later", "a.route", ok=False)        # part 1 is a PASS
        self.assertEqual(self.task("A-101")["status"], "done")
        self.run_tool("verify", "A-101", "CHECKER", "pass", "read; 12 tests with the switch on; off: 17 quick boards byte-identical",
                      "--switch-later", "a.route with the PC alone")
        self.assertIn("PART 1 OF TWO", self.run_tool("inbox", "BUILDER-A"))
        self.assertIn("stays OFF", self.run_tool("move", "A-101", "BUILDER-A", "--dry"))
        self.run_tool("move", "A-101", "BUILDER-A")
        self.assertEqual((self.root / "pcbx" / "area.py").read_text(encoding="utf-8"), "VALUE = 2\n")
        self.assertEqual((self.root / "knowledge" / "improvements.yaml").read_bytes(), start)     # the code is in, the switch is off
        task = self.task("A-101")
        self.assertEqual(task["status"], "complete")
        self.assertEqual((task["switch_waits"]["switch"], task["switch_waits"]["for"], task["switch_waits"]["checker"]),
                         ("V2-AREA", "a.route with the PC alone", "CHECKER"))
        self.assertIn("NOT kept yet", self.run_tool("inbox", "COORDINATOR"))
        status = self.run_tool("status")
        self.assertIn("wait for their rows", status)
        self.assertIn("V2-AREA", status)
        self.run_tool("keep", "A-101", "BUILDER-A", "yes", "x", ok=False)                          # never by its own role
        self.run_tool("keep", "A-101", "BUILDER-B", "yes", "x", ok=False)                          # a checker's
        self.run_tool("keep", "A-101", "CHECKER", "perhaps", "x", ok=False)
        self.run_tool("run-start", "CHECKER", "the night")
        self.assertIn("timed run", self.run_tool("keep", "A-101", "CHECKER", "yes", "x", ok=False))
        self.run_tool("run-end", "CHECKER")
        self.run_tool("keep", "A-101", "CHECKER-2", "yes", "a.route alone: 39 open, the floor's 39")
        self.assertEqual((self.root / "knowledge" / "improvements.yaml").read_bytes(),
                         b"# switches\r\nkept: [L-722, L-702, V2-AREA]\r\nreverted: [L-701]\r\n")
        task = self.task("A-101")
        self.assertNotIn("switch_waits", task)
        self.assertEqual((task["switch_verdict"]["kept"], task["switch_verdict"]["by"]), (True, "CHECKER-2"))
        self.assertIn("KEPT V2-AREA", self.run_tool("inbox", "COORDINATOR"))
        self.assertIn("no switch that waits", self.run_tool("keep", "A-101", "CHECKER", "yes", "again", ok=False))

        self.add("B-201", "BUILDER-B", item="F1-2", switch="V2-REGION")                             # ... and a switch that is NOT kept
        self.candidate("BUILDER-B", "VALUE = 20\n")
        self.run_tool("claim", "B-201", "BUILDER-B")
        self.run_tool("done", "B-201", "BUILDER-B", "ready", "--files", "pcbx/area.py")
        self.run_tool("verify", "B-201", "CHECKER", "pass", "read; off byte-identical", "--switch-later", "b.route")
        self.run_tool("move", "B-201", "BUILDER-B")
        self.run_tool("keep", "B-201", "CHECKER", "no", "b.route alone: 41 open against the floor's 39")
        self.assertNotIn(b"V2-REGION", (self.root / "knowledge" / "improvements.yaml").read_bytes())
        self.assertEqual(self.task("B-201")["switch_verdict"]["kept"], False)
        self.assertIn("NOT KEPT", self.run_tool("inbox", "BUILDER-B"))
        self.assertEqual((self.root / "pcbx" / "area.py").read_text(encoding="utf-8"), "VALUE = 20\n")     # the code stays

    def test_a_change_with_no_switch_is_stamped_whole(self):
        self.add()
        self.candidate()
        self.run_tool("claim", "A-101", "BUILDER-A")
        self.run_tool("done", "A-101", "BUILDER-A", "ready", "--files", "pcbx/area.py")
        self.assertIn("no switch", self.run_tool("verify", "A-101", "CHECKER", "pass", "x", "--switch-later", "a.route", ok=False))
        self.assertIn("a checker's PASS", self.run_tool("verify", "A-101", "BUILDER-B", "pass", "x", "--switch-later", "a", ok=False))
        self.run_tool("verify", "A-101", "CHECKER", "pass", "its rows read")
        self.run_tool("move", "A-101", "BUILDER-A")
        self.assertNotIn("switch_waits", self.task("A-101"))

    def test_a_checker_takes_the_oldest_free_verification(self):
        self.run_tool("heartbeat", "CHECKER-2", "new chat - reading START and STATE", "--new-chat")
        for task_id in ("A-101", "A-102", "A-103"):
            self.add(task_id)
            self.run_tool("claim", task_id, "BUILDER-A")
            self.run_tool("done", task_id, "BUILDER-A", "ready")
            time.sleep(1.1)                                                        # the queue's order is the waits' order
        self.assertIn("the oldest A-101", self.run_tool("heartbeat", "CHECKER", "between two rows"))    # the free checker is told
        self.run_tool("take", "BUILDER-B", ok=False)                               # a checker's
        self.assertIn("A-101", self.run_tool("take", "CHECKER-2"))                 # the OLDEST, whatever its phase
        self.assertIn("A-102", self.run_tool("take", "CHECKER"))                   # ... and the next one for the other
        self.assertIn("being verified by CHECKER-2", self.run_tool("take", "CHECKER", "A-101", ok=False))
        self.assertIn("being verified by CHECKER-2", self.run_tool("verify", "A-101", "CHECKER", "pass", "x", ok=False))
        status = self.run_tool("status")
        self.assertIn("THE VERIFICATION QUEUE", status)
        self.assertIn("A-101 CHECKER-2", status)
        self.assertIn("A-103 FREE", status)
        self.run_tool("verify", "A-102", "CHECKER", "pass", "measured")
        self.assertEqual(self.task("A-102")["status"], "complete")
        self.run_tool("give-back", "A-101", "CHECKER-2", "I build bench/auto.py tonight")
        self.assertNotIn("verifying", self.task("A-101"))
        taken = self.run_tool("take", "CHECKER", "A-103")                          # by name, past the oldest: it is said
        self.assertIn("the oldest free one is A-101", taken)
        self.run_tool("take", "CHECKER-2", "A-103", ok=False)
        self.assertIn("A-101", self.run_tool("take", "CHECKER-2"))
        self.assertIn("no verification waits that is free", self.run_tool("take", "CHECKER-2", ok=False))

    def test_status_names_a_task_that_waits_too_long_and_the_figures_of_the_day(self):
        from datetime import datetime, timedelta
        self.add()
        self.run_tool("claim", "A-101", "BUILDER-A")
        self.run_tool("done", "A-101", "BUILDER-A", "ready")
        self.assertNotIn("OVER 1.5 h", self.run_tool("status"))
        tasks = self.json("TASKS.json")
        task = next(task for task in tasks["tasks"] if task["id"] == "A-101")
        earlier = (datetime.now().astimezone() - timedelta(hours=2)).replace(microsecond=0).isoformat()
        task["waiting"]["since"] = earlier
        for entry in task["history"]:
            if entry["event"] == "done":
                entry["time"] = earlier
        (self.root / "swarm" / "TASKS.json").write_text(json.dumps(tasks), encoding="utf-8")
        status = self.run_tool("status")
        self.assertIn("OVER 1.5 h FOR A VERDICT", status)
        self.assertIn("A-101 (CHECKER, 2.0 h)", status)
        self.run_tool("verify", "A-101", "CHECKER", "pass", "measured")
        status = self.run_tool("status")
        self.assertNotIn("OVER 1.5 h FOR A VERDICT", status)
        self.assertIn("verdicts of the last 24 h: 1, median wait 120 min, longest 2.0 h, over 1.5 h: 1", status)


    def auto_on(self):
        (self.root / "swarm" / "AUTO.json").write_text(json.dumps({"move_at_stamp": True}), encoding="utf-8")

    @staticmethod
    def three(a=1, b=1, c=1) -> bytes:
        """Three values with two lines between them: changes of two of them merge, a change of one twice does not."""
        return f"A = {a}\n# -\n# -\nB = {b}\n# -\n# -\nC = {c}\n".encode("utf-8")

    def git_start(self, text="A = 1\n# -\n# -\nB = 1\n# -\n# -\nC = 1\n"):
        """The scratch root as a git repository with a three-line pcbx/area.py: the base of a merge is found in its history."""
        def git(*arguments):
            return subprocess.run(["git", "-C", str(self.root), *arguments], capture_output=True, text=True,
                                  stdin=subprocess.DEVNULL, creationflags=NO_WINDOW)
        if git("init", "-q").returncode != 0:
            self.skipTest("no git")
        git("config", "user.name", "test")
        git("config", "user.email", "test@test.local")
        git("config", "core.autocrlf", "false")
        (self.root / ".git" / "info" / "exclude").write_text("/boards/\n/swarm/\n/work/\n", encoding="utf-8")
        (self.root / "pcbx" / "area.py").write_bytes(text.encode("utf-8"))
        git("add", "-A")
        git("commit", "-q", "-m", "start")
        return git

    def test_the_tool_moves_at_the_stamp_and_tries_again(self):
        self.auto_on()
        self.add(switch="V2-AREA")
        self.add("B-201", "BUILDER-B", item="F1-2")
        self.candidate("BUILDER-A", "VALUE = 2\n")
        self.candidate("BUILDER-B", "VALUE = 20\n")
        for task_id, role in (("A-101", "BUILDER-A"), ("B-201", "BUILDER-B")):
            self.run_tool("claim", task_id, role)
            self.run_tool("done", task_id, role, "ready. TESTS: tests/test_x.py", "--files", "pcbx/area.py")
        self.run_tool("hold", "B-201", ok=False)                                                   # a hold says why
        self.run_tool("hold", "B-201", "the night's copy is laid on the tree's bytes")
        self.assertIn("HELD", self.run_tool("status"))
        self.run_tool("verify", "B-201", "CHECKER", "pass", "measured")                             # stamped first, but held
        self.assertEqual(self.task("B-201")["status"], "verified")
        self.assertIn("HELD", self.task("B-201")["move_waits"]["why"])
        self.assertIn("NOT MOVED", self.run_tool("inbox", "BUILDER-B"))
        line = self.run_tool("verify", "A-101", "CHECKER", "pass", "measured")                      # the stamp IS the move
        self.assertIn("complete", line)
        task = self.task("A-101")
        self.assertEqual((task["status"], task["moved"]["auto"], task["moved"]["by"]), ("complete", True, "BUILDER-A"))
        self.assertEqual((self.root / "pcbx" / "area.py").read_text(encoding="utf-8"), "VALUE = 2\n")
        self.assertIn(b"V2-AREA", (self.root / "knowledge" / "improvements.yaml").read_bytes())
        self.assertIn("by the tool at its stamp", self.run_tool("inbox", "COORDINATOR"))
        self.assertIn("no stamp", self.run_tool("move", "A-101", "BUILDER-A", ok=False))             # nothing is left to move
        self.run_tool("hold", "B-201", "--off")                                                    # the hold lifted: tried at once
        task = self.task("B-201")
        self.assertEqual(task["status"], "verified")                                               # ... and the tree changed under it
        self.assertIn("CONFLICT", task["move_waits"]["why"])
        said = self.run_tool("inbox", "COORDINATOR")
        self.assertEqual(said.count("CONFLICT at the move of B-201"), 1)
        self.run_tool("hold", "B-201", "once more")
        self.run_tool("hold", "B-201", "--off")                                                    # tried again: the same reason
        self.assertNotIn("CONFLICT at the move of B-201", self.run_tool("inbox", "COORDINATOR"))    # ... is said only once

    def test_a_stamp_during_a_timed_run_moves_at_its_end(self):
        self.auto_on()
        self.add()
        self.candidate()
        self.run_tool("claim", "A-101", "BUILDER-A")
        self.run_tool("done", "A-101", "BUILDER-A", "ready", "--files", "pcbx/area.py")
        self.run_tool("run-start", "CHECKER", "the night")
        self.run_tool("verify", "A-101", "CHECKER", "pass", "read in the night")
        task = self.task("A-101")
        self.assertEqual(task["status"], "verified")
        self.assertIn("timed run", task["move_waits"]["why"])
        self.assertEqual((self.root / "pcbx" / "area.py").read_text(encoding="utf-8"), "VALUE = 1\n")
        self.run_tool("run-end", "CHECKER")
        self.assertEqual(self.task("A-101")["status"], "complete")
        self.assertEqual((self.root / "pcbx" / "area.py").read_text(encoding="utf-8"), "VALUE = 2\n")

    def test_without_the_coordinators_switch_nothing_moves_by_itself(self):
        self.add()
        self.candidate()
        self.run_tool("claim", "A-101", "BUILDER-A")
        self.run_tool("done", "A-101", "BUILDER-A", "ready", "--files", "pcbx/area.py")
        self.run_tool("verify", "A-101", "CHECKER", "pass", "measured")
        self.assertEqual(self.task("A-101")["status"], "verified")
        self.assertIn("move it with `move`", self.run_tool("inbox", "BUILDER-A"))

    def test_a_clean_merge_moves_with_its_tests_and_a_sync_merges(self):
        git = self.git_start()
        self.add()
        self.add("B-201", "BUILDER-B", item="F1-2")
        self.add("B-202", "BUILDER-B", item="F1-2")
        copy_a = self.candidate("BUILDER-A")
        copy_b = self.candidate("BUILDER-B")
        (copy_a / "pcbx" / "area.py").write_bytes(self.three(a=2))              # bytes: write_text would make CRLF of it
        (copy_b / "pcbx" / "area.py").write_bytes(self.three(c=3))
        self.run_tool("workcopy", "BUILDER-B", "--name", "second")
        second = self.root / "work" / "BUILDER-B" / "second"
        (second / "pcbx" / "area.py").write_bytes(self.three(b=7))
        for task_id, role in (("A-101", "BUILDER-A"), ("B-201", "BUILDER-B")):
            self.run_tool("claim", task_id, role)
            self.run_tool("done", task_id, role, "ready", "--files", "pcbx/area.py")
            self.run_tool("verify", task_id, "CHECKER", "pass", "measured")
        self.run_tool("move", "A-101", "BUILDER-A")
        self.assertIn("CLEAN", self.run_tool("move", "B-201", "BUILDER-B", ok=False))               # a clean merge wants its tests
        self.assertEqual((self.root / "pcbx" / "area.py").read_bytes(), self.three(a=2))
        into = self.root / "merged_out"
        self.assertIn("MERGED three ways", self.run_tool("move", "B-201", "BUILDER-B", "--dry", "--merged-into", str(into)))
        self.assertEqual((into / "pcbx" / "area.py").read_bytes(), self.three(a=2, c=3))
        self.run_tool("move", "B-201", "BUILDER-B", "--tests", "test_area 12 of 12 on the merged bytes")
        self.assertEqual((self.root / "pcbx" / "area.py").read_bytes(), self.three(a=2, c=3))
        moved = self.task("B-201")["moved"]
        self.assertEqual(list(moved["merged"]), ["pcbx/area.py"])
        self.assertIn("12 of 12", moved["tests"])
        self.assertIn("merged three ways by the tool", git("log", "--oneline", "-n", "1").stdout)
        self.assertEqual((copy_b / "pcbx" / "area.py").read_bytes(), self.three(c=3))     # the builder's copy is his
        # ... and a copy with its own change is synced by a merge, not left to the builder's hand
        report = json.loads(self.run_tool("workcopy", "BUILDER-B", "--name", "second", "--sync"))
        self.assertEqual((report["merged"], report["conflicts"]), (["pcbx/area.py"], []))
        self.assertEqual((second / "pcbx" / "area.py").read_bytes(), self.three(a=2, b=7, c=3))
        self.assertEqual((second / "pcbx" / "area.py.before_sync").read_bytes(), self.three(b=7))
        self.run_tool("claim", "B-202", "BUILDER-B")
        self.run_tool("done", "B-202", "BUILDER-B", "ready", "--from", str(second), "--files", "pcbx/area.py")
        self.run_tool("verify", "B-202", "CHECKER", "pass", "measured")
        self.run_tool("move", "B-202", "BUILDER-B")                                                # on the tree's bytes: a plain move
        self.assertEqual((self.root / "pcbx" / "area.py").read_bytes(), self.three(a=2, b=7, c=3))
        self.assertTrue(copy_a.exists())

    def test_a_record_built_on_another_is_merged_over_that_records_bytes(self):
        self.git_start()
        self.add()
        self.add("B-201", "BUILDER-B", item="F1-2")
        self.add("B-202", "BUILDER-B", item="F1-2")
        first = self.candidate("BUILDER-B")                                                       # B-201 ...
        (first / "pcbx" / "area.py").write_bytes(self.three(b=5))
        self.run_tool("workcopy", "BUILDER-B", "--name", "second")
        second = self.root / "work" / "BUILDER-B" / "second"
        (second / "pcbx" / "area.py").write_bytes(self.three(b=6))                         # ... and B-202, developed from it:
        copy_a = self.candidate("BUILDER-A")                                                      # the SAME line changed again
        (copy_a / "pcbx" / "area.py").write_bytes(self.three(a=2))
        self.run_tool("claim", "A-101", "BUILDER-A")
        self.run_tool("done", "A-101", "BUILDER-A", "ready", "--files", "pcbx/area.py")
        self.run_tool("claim", "B-201", "BUILDER-B")
        self.run_tool("done", "B-201", "BUILDER-B", "ready", "--files", "pcbx/area.py")
        self.run_tool("claim", "B-202", "BUILDER-B")
        self.run_tool("done", "B-202", "BUILDER-B", "ready", "--from", str(second), "--files", "pcbx/area.py", "--built-on", "B-9", ok=False)
        self.run_tool("done", "B-202", "BUILDER-B", "ready", "--from", str(second), "--files", "pcbx/area.py", "--built-on", "B-201")
        for task_id in ("A-101", "B-201", "B-202"):
            self.run_tool("verify", task_id, "CHECKER", "pass", "measured")
        self.run_tool("move", "A-101", "BUILDER-A")
        # the child before its parent is THE ORDER, not a conflict of bytes: the parent moves first, the stamp stands
        said = self.run_tool("move", "B-202", "BUILDER-B", "--tests", "green on the merged bytes", ok=False)
        self.assertIn("B-201 moves first", said)
        self.assertNotIn("CONFLICT", said)
        self.assertNotIn("CONFLICT", self.run_tool("inbox", "COORDINATOR", "--peek"))
        self.assertEqual(self.task("B-202")["status"], "verified")
        self.run_tool("move", "B-201", "BUILDER-B", "--tests", "green on the merged bytes")
        self.assertEqual((self.root / "pcbx" / "area.py").read_bytes(), self.three(a=2, b=5))
        # over its OWN base B-202 would meet B-201's line (B = 1 -> 5 against B = 1 -> 6); over B-201's bytes it is clean
        self.run_tool("move", "B-202", "BUILDER-B", "--tests", "green on the merged bytes")
        self.assertEqual((self.root / "pcbx" / "area.py").read_bytes(), self.three(a=2, b=6))
        self.assertTrue(first.exists())

    def test_a_child_waits_for_its_parent_also_where_no_file_of_theirs_meets(self):
        """D-105 (C-743 on C-742, 12-10): records are built on records that are not in the tree yet, and the child's tests
        are red on a tree without its parent - so it never moves before it, whatever files the two hold."""
        (self.root / "pcbx" / "more.py").write_bytes(self.three())
        self.git_start()
        copies = {}
        for task_id, name in (("B-201", "first"), ("B-202", "second")):
            self.add(task_id, "BUILDER-B", item="F1-2")
            self.run_tool("workcopy", "BUILDER-B", "--name", name)
            copies[name] = self.root / "work" / "BUILDER-B" / name
        (copies["first"] / "pcbx" / "more.py").write_bytes(self.three(b=5))          # the parent: more.py
        (copies["second"] / "pcbx" / "area.py").write_bytes(self.three(c=3))         # the child: area.py alone - a plain move
        self.run_tool("claim", "B-201", "BUILDER-B")
        self.run_tool("done", "B-201", "BUILDER-B", "ready", "--from", str(copies["first"]), "--files", "pcbx/more.py")
        self.run_tool("claim", "B-202", "BUILDER-B")
        self.run_tool("done", "B-202", "BUILDER-B", "ready", "--from", str(copies["second"]), "--files", "pcbx/area.py",
                      "--built-on", "B-201")
        self.run_tool("verify", "B-202", "CHECKER", "pass", "measured")                     # the child is stamped FIRST
        for words in ((), ("--dry",)):
            said = self.run_tool("move", "B-202", "BUILDER-B", *words, ok=False)
            self.assertIn("B-201 moves first", said)
            self.assertNotIn("CONFLICT", said)
        self.assertEqual((self.root / "pcbx" / "area.py").read_bytes(), self.three())      # nothing of it is in the tree
        self.assertEqual(self.task("B-202")["status"], "verified")
        self.assertNotIn("CONFLICT", self.run_tool("inbox", "COORDINATOR", "--peek"))
        self.run_tool("verify", "B-201", "CHECKER", "pass", "measured")
        self.run_tool("move", "B-201", "BUILDER-B")
        self.run_tool("move", "B-202", "BUILDER-B")                                       # ... and behind it, as stamped
        self.assertEqual(((self.root / "pcbx" / "more.py").read_bytes(), (self.root / "pcbx" / "area.py").read_bytes()),
                         (self.three(b=5), self.three(c=3)))
        self.assertEqual(self.task("B-202")["status"], "complete")

    def test_a_task_claimed_on_two_records_waits_for_both(self):
        """BUILDER-C's reading of 978bf54: `built_on` names ONE record - the other record a task was claimed on stands in
        its `depends_on`, and it holds the move as well (C-743: claimed on C-737 and C-742)."""
        (self.root / "pcbx" / "more.py").write_bytes(self.three())
        (self.root / "pcbx" / "third.py").write_bytes(self.three())
        self.git_start()
        self.add()                                                                          # A-101, BUILDER-A's: area.py
        self.add("B-201", "BUILDER-B", item="F1-2")                                          # B-201: more.py
        self.run_tool("add", "B-202", "BUILDER-B", "on both", "--phase", "F1", "--item", "F1-2", "--depends", "A-101,B-201")
        copy_a = self.candidate("BUILDER-A")
        (copy_a / "pcbx" / "area.py").write_bytes(self.three(a=2))
        copies = {}
        for name in ("first", "second"):
            self.run_tool("workcopy", "BUILDER-B", "--name", name)
            copies[name] = self.root / "work" / "BUILDER-B" / name
        (copies["first"] / "pcbx" / "more.py").write_bytes(self.three(b=5))
        (copies["second"] / "pcbx" / "third.py").write_bytes(self.three(c=3))
        self.run_tool("claim", "A-101", "BUILDER-A")
        self.run_tool("done", "A-101", "BUILDER-A", "ready", "--files", "pcbx/area.py")
        self.run_tool("claim", "B-201", "BUILDER-B")
        self.run_tool("done", "B-201", "BUILDER-B", "ready", "--from", str(copies["first"]), "--files", "pcbx/more.py")
        self.assertIn("CLAIMED on its own B-201 and BUILDER-A's A-101", self.run_tool("claim", "B-202", "BUILDER-B"))
        self.run_tool("done", "B-202", "BUILDER-B", "ready", "--from", str(copies["second"]), "--files", "pcbx/third.py",
                      "--built-on", "B-201")
        for task_id in ("B-202", "B-201"):
            self.run_tool("verify", task_id, "CHECKER", "pass", "measured")
        self.assertIn("B-201 moves first", self.run_tool("move", "B-202", "BUILDER-B", ok=False))
        self.run_tool("move", "B-201", "BUILDER-B")
        self.assertIn("A-101 moves first", self.run_tool("move", "B-202", "BUILDER-B", ok=False))      # the OTHER record
        self.assertEqual((self.root / "pcbx" / "third.py").read_bytes(), self.three())
        self.run_tool("verify", "A-101", "CHECKER", "pass", "measured")
        self.run_tool("move", "A-101", "BUILDER-A")
        self.run_tool("move", "B-202", "BUILDER-B")
        self.assertEqual((self.root / "pcbx" / "third.py").read_bytes(), self.three(c=3))

    def test_the_base_of_a_merge_is_the_nearest_record_up_the_line_that_holds_the_file(self):
        """BUILDER-C's finding of 12-09 (B-418, built on B-416, held files of B-414 two records up): `built_on` is walked up
        to the nearest record that holds the file - over the record's own old base the merge met that record's line."""
        (self.root / "pcbx" / "more.py").write_bytes(self.three())
        self.git_start()
        self.add()
        copies = {}
        for task_id, name in (("B-201", "first"), ("B-202", "second"), ("B-203", "third")):
            self.add(task_id, "BUILDER-B", item="F1-2")
            self.run_tool("workcopy", "BUILDER-B", "--name", name)
            copies[name] = self.root / "work" / "BUILDER-B" / name
        (copies["first"] / "pcbx" / "more.py").write_bytes(self.three(b=5))          # B-201: more.py
        (copies["second"] / "pcbx" / "area.py").write_bytes(self.three(c=3))         # B-202, built on it: area.py alone
        (copies["third"] / "pcbx" / "more.py").write_bytes(self.three(b=6))          # B-203, built on B-202: B-201's line again
        self.run_tool("workcopy", "BUILDER-A")
        (self.root / "work" / "BUILDER-A" / "tree" / "pcbx" / "more.py").write_bytes(self.three(a=2))    # the tree changes under all
        self.run_tool("claim", "A-101", "BUILDER-A")
        self.run_tool("done", "A-101", "BUILDER-A", "ready", "--files", "pcbx/more.py")
        for task_id, name, path, parent in (("B-201", "first", "pcbx/more.py", ""), ("B-202", "second", "pcbx/area.py", "B-201"),
                                            ("B-203", "third", "pcbx/more.py", "B-202")):
            self.run_tool("claim", task_id, "BUILDER-B")
            self.run_tool("done", task_id, "BUILDER-B", "ready", "--from", str(copies[name]), "--files", path,
                          *(("--built-on", parent) if parent else ()))
        for task_id in ("A-101", "B-201", "B-202", "B-203"):
            self.run_tool("verify", task_id, "CHECKER", "pass", "measured")
        self.run_tool("move", "A-101", "BUILDER-A")
        self.run_tool("move", "B-201", "BUILDER-B", "--tests", "green on the merged bytes")
        self.run_tool("move", "B-202", "BUILDER-B")                                               # area.py: a plain move
        self.assertEqual((self.root / "pcbx" / "more.py").read_bytes(), self.three(a=2, b=5))
        # B-202 does not hold more.py. Over B-203's OWN base its line B would meet B-201's (1 -> 5 against 1 -> 6);
        # over B-201's bytes, two records up the line, only its own change is left
        self.assertIn("MERGED three ways", self.run_tool("move", "B-203", "BUILDER-B", "--dry"))
        self.run_tool("move", "B-203", "BUILDER-B", "--tests", "green on the merged bytes")
        self.assertEqual((self.root / "pcbx" / "more.py").read_bytes(), self.three(a=2, b=6))

    def test_the_same_bytes_said_again_keep_their_place_whatever_their_base(self):
        """BUILDER-C's B-418 of 12-09: a copy synced after its parent's move and said `done` again with THE SAME BYTES (new
        bases: its move is a plain one then) keeps its wait and the checker that took it."""
        self.git_start()
        self.run_tool("heartbeat", "CHECKER-2", "new chat - reading START and STATE", "--new-chat")
        self.add("B-201", "BUILDER-B", item="F1-2")
        self.add("B-202", "BUILDER-B", item="F1-2")
        first = self.candidate("BUILDER-B")
        (first / "pcbx" / "area.py").write_bytes(self.three(b=5))
        self.run_tool("workcopy", "BUILDER-B", "--name", "second")
        second = self.root / "work" / "BUILDER-B" / "second"
        (second / "pcbx" / "area.py").write_bytes(self.three(b=5, c=3))               # developed from B-201's bytes
        self.run_tool("claim", "B-201", "BUILDER-B")
        self.run_tool("done", "B-201", "BUILDER-B", "ready", "--files", "pcbx/area.py")
        time.sleep(1.1)
        self.run_tool("claim", "B-202", "BUILDER-B")
        self.run_tool("done", "B-202", "BUILDER-B", "ready", "--from", str(second), "--files", "pcbx/area.py", "--built-on", "B-201")
        self.assertIn("B-201", self.run_tool("take", "CHECKER"))
        self.run_tool("verify", "B-201", "CHECKER", "pass", "measured")
        self.run_tool("move", "B-201", "BUILDER-B")
        self.assertIn("B-202", self.run_tool("take", "CHECKER-2"))
        before = self.task("B-202")
        time.sleep(1.1)
        report = json.loads(self.run_tool("workcopy", "BUILDER-B", "--name", "second", "--sync"))
        self.assertEqual(report["conflicts"], [])
        self.assertEqual((second / "pcbx" / "area.py").read_bytes(), self.three(b=5, c=3))      # the bytes are its own still
        said = self.run_tool("done", "B-202", "BUILDER-B", "ready, synced", "--from", str(second), "--files", "pcbx/area.py",
                             "--built-on", "B-201")
        self.assertIn("keeps its place", said)
        after = self.task("B-202")
        self.assertNotEqual(after["files"][0]["base"], before["files"][0]["base"])               # the base is the tree's now
        self.assertEqual(after["files"][0]["sha256"], before["files"][0]["sha256"])
        self.assertEqual((after["finished_at"], after["waiting"], after["verifying"]),
                         (before["finished_at"], before["waiting"], before["verifying"]))
        self.assertEqual(after["history"][-1]["event"], "done again: the same bytes")
        self.assertIn("stays yours", self.run_tool("inbox", "CHECKER-2"))
        self.run_tool("verify", "B-202", "CHECKER-2", "pass", "measured")
        self.run_tool("move", "B-202", "BUILDER-B")                                               # a plain move
        self.assertEqual((self.root / "pcbx" / "area.py").read_bytes(), self.three(b=5, c=3))

    def test_a_small_record_is_laid_and_its_tests_run(self):
        self.add(stakes="small")
        copy = self.candidate()
        (copy / "tests").mkdir(exist_ok=True)
        (copy / "tests" / "__init__.py").write_text("", encoding="utf-8")
        (copy / "tests" / "test_value.py").write_text(
            "import unittest\nfrom pcbx import area\n\n\nclass T(unittest.TestCase):\n    def test_value(self):\n"
            "        self.assertEqual(area.VALUE, 2)\n", encoding="utf-8")
        (self.root / "pcbx" / "__init__.py").write_text("", encoding="utf-8")
        (copy / "pcbx" / "__init__.py").write_text("", encoding="utf-8")
        self.run_tool("claim", "A-101", "BUILDER-A")
        self.run_tool("crosscheck", "A-101", "BUILDER-B", ok=False)                                 # only a record said done
        self.run_tool("done", "A-101", "BUILDER-A", "the value is two.\nROWS: none\nTESTS: tests/test_value.py", "--files",
                      "pcbx/area.py", "tests/__init__.py", "tests/test_value.py")
        self.run_tool("crosscheck", "A-101", "BUILDER-A", ok=False)                                 # never by its own role
        report = json.loads(self.run_tool("crosscheck", "A-101", "BUILDER-B"))
        self.assertTrue(report["ok"], report)
        self.assertEqual(report["tests"]["tests/test_value.py"]["exit"], 0)
        self.assertEqual(report["engine_path"], ["pcbx/area.py"])
        self.assertIn("engine's path", report["reader"])                                          # D-091: a checker's
        self.assertEqual(self.task("A-101")["status"], "done")                                      # it stamps nothing
        report = json.loads(self.run_tool("crosscheck", "A-101", "BUILDER-B", "--stamp"))
        self.assertEqual((report["stamped"], self.task("A-101")["status"]), ("", "done"))         # ... nor with --stamp
        (copy / "tests" / "test_value.py").write_text("raise SystemExit(3)\n", encoding="utf-8")
        self.assertIn("changed since", self.run_tool("crosscheck", "A-101", "BUILDER-B", ok=False))

    def test_tests_are_named_on_a_line_that_begins_with_the_word(self):
        """Rule 2.12: `TESTS:` and `ROWS:` begin a line of their own - a sentence that holds the word names nothing, and
        `done` says so at once (BUILDER-C's finding of 12-09)."""
        import importlib.util
        previous = os.environ.get("PCBX_SWARM_ROOT")
        os.environ["PCBX_SWARM_ROOT"] = str(self.root)
        try:
            spec = importlib.util.spec_from_file_location("swarm_tool_under_test", str(TOOL))
            tool = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(tool)
        finally:
            if previous is None:
                os.environ.pop("PCBX_SWARM_ROOT", None)
            else:
                os.environ["PCBX_SWARM_ROOT"] = previous
        self.assertEqual(tool.named_tests("... the small bus of the tests: clock +0.27 mm ..."), [])
        self.assertEqual(tool.named_tests("a sentence. TESTS: x.py and run_tests.py\n  TESTS: tests\\test_real.py, b.py."),
                         ["tests/test_real.py"])                                                   # a test is test_<name>.py
        self.assertEqual(tool.named_tests("tests: lower.py\nTESTS: none"), [])
        # what stands behind a name is put aside: a colon, a count, a test's own id (BUILDER-C's reading of 12-09)
        self.assertEqual(tool.named_tests("TESTS: tests/test_a.py: 12 green; tests/test_b.py: 5 green"),
                         ["tests/test_a.py", "tests/test_b.py"])
        self.assertEqual(tool.named_tests("TESTS: tests/test_a.py (60), `pcbx/tune/tests/test_b.py` (24)."),
                         ["tests/test_a.py", "pcbx/tune/tests/test_b.py"])
        self.assertEqual(tool.named_tests("TESTS: tests/test_a.py::TestX::test_y tests/test_b.py"),
                         ["tests/test_a.py", "tests/test_b.py"])
        self.assertEqual(tool.named_tests("TESTS: run_tests.py --quick --only test_tune_groups"), [])
        self.assertEqual(tool.named_tests("TESTS: tests.test_a pcbx.tune.tests.test_tune_groups"), [])
        self.assertEqual(tool.tests_line("TESTS: None (a text)."), (True, [], True))
        self.assertEqual(tool.tests_line("the tests: none"), (False, [], False))
        self.add(stakes="small")
        self.candidate()
        self.run_tool("claim", "A-101", "BUILDER-A")
        said = self.run_tool("done", "A-101", "BUILDER-A", "ready - the tests: all fine, rows: none", "--files", "pcbx/area.py")
        self.assertIn("NOTE: no line of this text BEGINS with `TESTS:`", said)
        self.assertIn("NOTE: no line of this text BEGINS with `ROWS:`", said)
        first = self.task("A-101")
        # a line that names nothing, or a file that is nowhere, is refused BEFORE anything is written
        for line, why in (("TESTS: tests.test_area", "names no test file"),
                          ("TESTS: run_tests.py --quick", "names no test file"),
                          ("TESTS: tests/test_arae.py", "neither in your copy")):
            said = self.run_tool("done", "A-101", "BUILDER-A", "ready.\nROWS: none\n" + line, "--files", "pcbx/area.py", ok=False)
            self.assertIn(why, said)
        self.assertEqual(self.task("A-101"), first)
        # the SAME bytes with the line set right: the record keeps its place in the queue
        time.sleep(1.1)
        said = self.run_tool("done", "A-101", "BUILDER-A", "ready.\nROWS: none\nTESTS: none", "--files", "pcbx/area.py")
        self.assertNotIn("NOTE:", said)
        self.assertIn("TESTS read: none", said)
        self.assertIn("keeps its place", said)
        again = self.task("A-101")
        self.assertEqual((again["finished_at"], again["waiting"]), (first["finished_at"], first["waiting"]))
        self.assertEqual(again["history"][-1]["event"], "done again: the same bytes")
        self.assertIn("TESTS: none", again["result"])
        # ... a test of the tree is named and said back; other bytes are a new `done`
        (self.root / "tests").mkdir()
        (self.root / "tests" / "test_area.py").write_text("import unittest\n", encoding="utf-8")
        said = self.run_tool("done", "A-101", "BUILDER-A", "ready.\nROWS: none\nTESTS: tests/test_area.py: 1 green", "--files",
                             "pcbx/area.py")
        self.assertIn("TESTS read: 1 file(s): tests/test_area.py", said)
        (self.root / "work" / "BUILDER-A" / "tree" / "pcbx" / "area.py").write_text("VALUE = 3\n", encoding="utf-8")
        said = self.run_tool("done", "A-101", "BUILDER-A", "ready.\nROWS: none\nTESTS: none", "--files", "pcbx/area.py")
        self.assertNotIn("keeps its place", said)
        last = self.task("A-101")
        self.assertEqual(last["history"][-1]["event"], "done")
        self.assertGreater(last["finished_at"], first["finished_at"])

    def test_a_pause_is_no_wait(self):
        """The owner's pauses (swarm/STOP.txt: `stop` ... `resume` in EVENTS.jsonl) are taken out of every wait of a
        task: three of them took 8.7 hours of 12-09 and every wait read hours too long."""
        import importlib.util
        from datetime import datetime, timedelta
        previous = os.environ.get("PCBX_SWARM_ROOT")
        os.environ["PCBX_SWARM_ROOT"] = str(self.root)
        try:
            spec = importlib.util.spec_from_file_location("swarm_tool_under_test_pauses", str(TOOL))
            tool = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(tool)
        finally:
            if previous is None:
                os.environ.pop("PCBX_SWARM_ROOT", None)
            else:
                os.environ["PCBX_SWARM_ROOT"] = previous
        base = datetime.now().astimezone().replace(microsecond=0) - timedelta(hours=10)
        stamp = lambda minutes: (base + timedelta(minutes=minutes)).isoformat()                     # noqa: E731
        lines = [{"time": stamp(60), "event": "stop"}, {"time": stamp(180), "event": "resume"},
                 {"time": stamp(200), "event": "heartbeat"}, {"time": stamp(240), "event": "stop"},
                 {"time": stamp(250), "event": "stop"}, {"time": stamp(300), "event": "resume"}]
        (self.root / "swarm" / "EVENTS.jsonl").write_text("".join(json.dumps(line) + "\n" for line in lines), encoding="utf-8")
        self.assertEqual(len(tool.pauses()), 2)                                                     # 60-180 and 240-300
        self.assertEqual(round(tool.waited_s(stamp(0), stamp(360))), (360 - 120 - 60) * 60)
        self.assertEqual(round(tool.waited_s(stamp(100), stamp(170))), 0)                           # wholly inside a pause
        self.assertEqual(round(tool.waited_s(stamp(170), stamp(200))), 20 * 60)
        self.assertEqual(tool.waited_s("", stamp(10)), float("inf"))
        task = {"history": [{"event": "done", "time": stamp(30)}, {"event": "verified pass", "time": stamp(330)}]}
        self.assertEqual([round(value) for value in tool.verdict_waits([task])], [120])             # 300 minutes, 180 of them paused
        with open(self.root / "swarm" / "EVENTS.jsonl", "a", encoding="utf-8") as handle:           # a pause that still stands
            handle.write(json.dumps({"time": stamp(420), "event": "stop"}) + "\n")
        self.assertEqual(len(tool.pauses()), 3)
        self.assertEqual(round(tool.waited_s(stamp(400))), 20 * 60)                                 # ... counts to its start only

    def test_data_text_or_a_new_test_needs_no_second_reader(self):
        """The owner's order no. 22 (D-091): a small record of only data, text or a NEW test is stamped by the program on
        its green tests; a changed existing test keeps its reader; red tests are the program's fail."""
        (self.root / "docs").mkdir()
        (self.root / "docs" / "guide.md").write_text("old\n", encoding="utf-8")
        (self.root / "tests").mkdir()
        (self.root / "tests" / "__init__.py").write_text("", encoding="utf-8")
        (self.root / "tests" / "test_old.py").write_text("import unittest\n", encoding="utf-8")
        for task_id in ("C-101", "C-102", "C-103", "C-104"):
            self.add(task_id=task_id, role="BUILDER-C", stakes="small")
            self.run_tool("claim", task_id, "BUILDER-C")
        self.run_tool("workcopy", "BUILDER-C")
        copy = self.root / "work" / "BUILDER-C" / "tree"
        scene_test = ("import json\nimport unittest\nfrom pathlib import Path\n\n\nclass T(unittest.TestCase):\n"
                      "    def test_scene(self):\n"
                      "        scene = Path(__file__).resolve().parent.parent / 'bench' / 'scenes' / '{name}' / 'scene.json'\n"
                      "        self.assertEqual(json.loads(scene.read_text(encoding='utf-8'))['nets'], 2)\n")
        (copy / "docs" / "guide.md").write_text("new\n", encoding="utf-8")
        for name, nets in (("s1", 2), ("s2", 3)):
            (copy / "bench" / "scenes" / name).mkdir(parents=True)
            (copy / "bench" / "scenes" / name / "scene.json").write_text(json.dumps({"nets": nets}), encoding="utf-8")
            (copy / "tests" / f"test_scene_{name}.py").write_text(scene_test.format(name=name), encoding="utf-8")
        (copy / "tests" / "test_old.py").write_text("import unittest\n\n\nclass T(unittest.TestCase):\n"
                                                      "    def test_it(self):\n        self.assertTrue(True)\n", encoding="utf-8")
        # text, new data and a new test, green: no reader - and only --stamp stamps
        self.run_tool("done", "C-101", "BUILDER-C", "a scene and its guide.\nROWS: none\nTESTS: tests/test_scene_s1.py", "--files",
                      "docs/guide.md", "bench/scenes/s1/scene.json", "tests/test_scene_s1.py")
        report = json.loads(self.run_tool("crosscheck", "C-101", "BUILDER-A"))
        self.assertTrue(report["ok"], report)
        self.assertTrue(report["reader"].startswith("none"), report)
        self.assertEqual(self.task("C-101")["status"], "done")
        report = json.loads(self.run_tool("crosscheck", "C-101", "BUILDER-A", "--stamp"))
        task = self.task("C-101")
        self.assertEqual((report["stamped"], task["status"], task["verified"]["by"]), ("pass", "verified", "BUILDER-A"))
        self.assertIn("NO SECOND READER", task["verified"]["note"])
        self.assertIn("1 text, 1 new test, 1 data", task["verified"]["note"])
        # an existing test changed: green, but a reader stamps it
        self.run_tool("done", "C-102", "BUILDER-C", "the old test tests.\nTESTS: tests/test_old.py", "--files", "tests/test_old.py")
        report = json.loads(self.run_tool("crosscheck", "C-102", "BUILDER-A", "--stamp"))
        self.assertTrue(report["ok"], report)
        self.assertEqual(report["stamped"], "")
        self.assertIn("an existing test is changed", report["not_stamped"])
        self.assertEqual(self.task("C-102")["status"], "done")
        self.run_tool("verify", "C-102", "BUILDER-A", "pass", "read: the old test now tests")
        # new data whose new test is red: the program's fail, it waits for repair
        self.run_tool("done", "C-103", "BUILDER-C", "a second scene.\nTESTS: tests/test_scene_s2.py", "--files",
                      "bench/scenes/s2/scene.json", "tests/test_scene_s2.py")
        report = json.loads(self.run_tool("crosscheck", "C-103", "BUILDER-A", "--stamp"))
        task = self.task("C-103")
        self.assertEqual((report["stamped"], task["status"], task["waiting"]["what"]), ("fail", "failed", "repair"))
        self.assertIn("NOT green", task["verified"]["note"])
        # text alone has nothing to run; data without a named test keeps its reader
        (copy / "docs" / "note.md").write_text("a note\n", encoding="utf-8")
        self.run_tool("done", "C-104", "BUILDER-C", "a note.", "--files", "docs/note.md")
        report = json.loads(self.run_tool("crosscheck", "C-104", "BUILDER-A", "--stamp"))
        self.assertEqual((report["stamped"], self.task("C-104")["status"]), ("pass", "verified"))
        self.assertIn("text alone", self.task("C-104")["verified"]["note"])

    def test_the_program_runs_the_records_own_tests_and_counts_them(self):
        """BUILDER-C's reading of 12-09: the record's own new test runs whatever its line says; green is a module that RAN
        a test; a text that a test of the tree reads (or bench/FROZEN.json pins) keeps its reader; nothing is exported
        where nothing runs, and a scratch stays only where a test was red."""
        (self.root / "docs").mkdir()
        (self.root / "docs" / "guide.md").write_text("the table: 42\n", encoding="utf-8")
        (self.root / "docs" / "plain.md").write_text("old\n", encoding="utf-8")
        (self.root / "bench").mkdir()
        (self.root / "bench" / "pinned.md").write_text("old\n", encoding="utf-8")
        (self.root / "bench" / "FROZEN.json").write_text(json.dumps({"files": {"bench/pinned.md": "0" * 64}}), encoding="utf-8")
        (self.root / "tests").mkdir()
        (self.root / "tests" / "__init__.py").write_text("", encoding="utf-8")
        (self.root / "tests" / "test_old.py").write_text("import unittest\n\n\nclass T(unittest.TestCase):\n"
                                                           "    def test_it(self):\n        self.assertTrue(True)\n", encoding="utf-8")
        (self.root / "tests" / "test_guide.py").write_text(
            "import unittest\nfrom pathlib import Path\n\n\nclass T(unittest.TestCase):\n    def test_the_guide(self):\n"
            "        guide = Path(__file__).resolve().parent.parent / 'docs' / 'guide.md'\n"
            "        self.assertIn('42', guide.read_text(encoding='utf-8'))\n", encoding="utf-8")
        for task_id in ("C-101", "C-102", "C-103", "C-104", "C-105"):
            self.add(task_id=task_id, role="BUILDER-C", stakes="small")
            self.run_tool("claim", task_id, "BUILDER-C")
        self.run_tool("workcopy", "BUILDER-C")
        copy = self.root / "work" / "BUILDER-C" / "tree"
        scene_test = ("import json\nimport unittest\nfrom pathlib import Path\n\n\nclass T(unittest.TestCase):\n"
                      "    def test_scene(self):\n"
                      "        scene = Path(__file__).resolve().parent.parent / 'bench' / 'scenes' / '{name}' / 'scene.json'\n"
                      "        self.assertEqual(json.loads(scene.read_text(encoding='utf-8'))['nets'], 2)\n")
        skipped_test = ("import unittest\n\n\n@unittest.skip('the program this test needs is not on this PC')\n"
                        "class T(unittest.TestCase):\n    def test_scene(self):\n        self.fail('never reached')\n")
        for name, nets in (("s1", 3), ("s2", 2), ("s3", 2)):
            (copy / "bench" / "scenes" / name).mkdir(parents=True)
            (copy / "bench" / "scenes" / name / "scene.json").write_text(json.dumps({"nets": nets}), encoding="utf-8")
        (copy / "tests" / "test_scene_s1.py").write_text(scene_test.format(name="s1"), encoding="utf-8")       # RED: 3 nets
        (copy / "tests" / "test_scene_s2.py").write_text(skipped_test, encoding="utf-8")
        (copy / "tests" / "test_scene_s3.py").write_text(scene_test.format(name="s3"), encoding="utf-8")       # green
        # its own new test is red and its line names an old green one: BOTH run - the program's fail, the scratch stays
        self.run_tool("done", "C-101", "BUILDER-C", "a scene.\nROWS: none\nTESTS: tests/test_old.py", "--files",
                      "bench/scenes/s1/scene.json", "tests/test_scene_s1.py")
        report = json.loads(self.run_tool("crosscheck", "C-101", "BUILDER-A", "--stamp"))
        self.assertEqual(list(report["tests"]), ["tests/test_old.py", "tests/test_scene_s1.py"])
        self.assertEqual(report["own_new_tests"], ["tests/test_scene_s1.py"])
        self.assertEqual((report["stamped"], self.task("C-101")["status"]), ("fail", "failed"))
        self.assertTrue(Path(report["scratch"]).is_dir(), report["scratch"])
        # a module whose tests are all skipped ran nothing: no stamp and no fail - a reader looks; nothing was red, no scratch
        self.run_tool("done", "C-102", "BUILDER-C", "a scene.\nROWS: none\nTESTS: tests/test_scene_s2.py", "--files",
                      "bench/scenes/s2/scene.json", "tests/test_scene_s2.py")
        report = json.loads(self.run_tool("crosscheck", "C-102", "BUILDER-A", "--stamp"))
        self.assertEqual((report["stamped"], report["ok"], self.task("C-102")["status"]), ("", False, "done"))
        self.assertIn("tests/test_scene_s2.py ran no test (1 run, 1 skipped)", report["not_stamped"])
        ran = report["tests"]["tests/test_scene_s2.py"]
        self.assertEqual((ran["exit"], ran["ran"], ran["skipped"]), (0, 1, 1))
        self.assertIn("removed", report["scratch"])
        self.assertFalse((self.root / "work" / "BUILDER-A" / "crosscheck" / "C-102").exists())
        # green with `TESTS: none` on its line: its own new test ran all the same, and the stamp says what ran
        self.run_tool("done", "C-103", "BUILDER-C", "a scene.\nROWS: none\nTESTS: none", "--files",
                      "bench/scenes/s3/scene.json", "tests/test_scene_s3.py")
        report = json.loads(self.run_tool("crosscheck", "C-103", "BUILDER-A", "--stamp"))
        task = self.task("C-103")
        self.assertEqual((report["stamped"], task["status"]), ("pass", "verified"))
        self.assertIn("tests/test_scene_s3.py (Ran 1, skipped 0) green", task["verified"]["note"])
        # a text that a test of the tree names keeps its reader - and where nothing runs nothing is exported
        (copy / "docs" / "guide.md").write_text("the table: 41\n", encoding="utf-8")
        self.run_tool("done", "C-104", "BUILDER-C", "the guide, one figure.\nROWS: none\nTESTS: none", "--files", "docs/guide.md")
        report = json.loads(self.run_tool("crosscheck", "C-104", "BUILDER-A", "--stamp"))
        self.assertEqual((report["stamped"], self.task("C-104")["status"]), ("", "done"))
        self.assertIn("the test tests/test_guide.py names it", report["not_stamped"])
        self.assertEqual(report["exported"], 0)
        self.assertFalse((self.root / "work" / "BUILDER-A" / "crosscheck" / "C-104").exists())
        # ... so does a text that bench/FROZEN.json pins; a text nobody reads is the program's still
        (copy / "bench" / "pinned.md").write_text("new\n", encoding="utf-8")
        (copy / "docs" / "plain.md").write_text("new\n", encoding="utf-8")
        self.run_tool("done", "C-105", "BUILDER-C", "two texts.\nROWS: none\nTESTS: none", "--files", "docs/plain.md", "bench/pinned.md")
        report = json.loads(self.run_tool("crosscheck", "C-105", "BUILDER-A", "--stamp"))
        self.assertIn("bench/pinned.md: bench/FROZEN.json pins its bytes", report["not_stamped"])
        self.run_tool("done", "C-105", "BUILDER-C", "one text.\nROWS: none\nTESTS: none", "--files", "docs/plain.md")
        report = json.loads(self.run_tool("crosscheck", "C-105", "BUILDER-A", "--stamp"))
        self.assertEqual((report["stamped"], self.task("C-105")["status"]), ("pass", "verified"))
        self.assertIn("text alone has no test", self.task("C-105")["verified"]["note"])


class TestJobsAndRuns(Scratch):
    def wait_for_end(self, name, seconds=30):
        deadline = time.time() + seconds
        while time.time() < deadline:
            ended = [job for job in self.json("JOBS.json").get("ended", []) if job["name"] == name]
            if ended:
                return ended[-1]
            time.sleep(0.3)
        self.fail(f"the job {name} wrote no END within {seconds} s")

    def test_no_job_starts_into_a_quiet_slot(self):
        from datetime import datetime, timedelta
        self.run_tool("slot-ask", "BUILDER-A", "b303's row alone", ok=False)                       # the benchmark is one queue
        in_five = (datetime.now() + timedelta(minutes=5)).strftime("%H:%M")
        text = self.run_tool("slot-ask", "CHECKER", "esc_rev1.route alone", "--at", in_five)
        self.assertIn(in_five, text)
        self.assertIn("QUIET SLOT at " + in_five, self.run_tool("inbox", "BUILDER-A"))
        self.assertIn("QUIET SLOT asked for " + in_five, self.run_tool("status"))
        self.run_tool("slot-ask", "CHECKER", "another", ok=False)                                  # one slot at a time
        code = ["--", sys.executable, "-c", "print('x')"]
        self.assertIn("QUIET SLOT", self.run_tool("job", "BUILDER-A", "tests", *code, ok=False))    # ten minutes before: no new job
        self.run_tool("job", "BUILDER-A", "long", "--expect-min", "30", *code, ok=False)           # ... nor one that would run into it
        self.run_tool("job", "BUILDER-A", "short", "--expect-min", "1", *code)                     # one that ends before it may
        self.run_tool("slot-drop", "BUILDER-A", "x", ok=False)
        self.run_tool("slot-drop", "CHECKER", "the row came out the tree's bytes after all")
        self.assertIn("GIVEN UP", self.run_tool("inbox", "BUILDER-A"))
        self.run_tool("job", "BUILDER-A", "tests", *code)                                          # jobs start again
        self.run_tool("slot-drop", "CHECKER", "none", ok=False)

    def test_a_slot_begins_with_its_run_and_is_forgotten_when_nobody_begins_it(self):
        from datetime import datetime, timedelta
        code = ["--", sys.executable, "-c", "print('x')"]
        in_five = (datetime.now() + timedelta(minutes=5)).strftime("%H:%M")
        self.run_tool("slot-ask", "CHECKER", "two rows alone", "--at", in_five, "--minutes", "10")
        self.run_tool("run-start", "CHECKER", "the slot: two rows alone", "--expect-min", "10")
        self.assertFalse((self.root / "swarm" / "SLOT.json").exists())                             # the slot has begun
        self.run_tool("run-end", "CHECKER")
        self.run_tool("job", "BUILDER-A", "after", *code)
        stale = {"label": "a slot nobody began", "by": "CHECKER", "minutes": 15,
                 "at": (datetime.now().astimezone() - timedelta(minutes=25)).replace(microsecond=0).isoformat()}
        (self.root / "swarm" / "SLOT.json").write_text(json.dumps(stale), encoding="utf-8")
        self.run_tool("job", "BUILDER-A", "later", *code)                                          # twenty minutes late: forgotten
        self.assertFalse((self.root / "swarm" / "SLOT.json").exists())
        far = self.run_tool("slot-ask", "COORDINATOR", "the next full hour")                        # no --at: a full hour, ten minutes ahead
        slot = self.json("SLOT.json")
        self.assertTrue(slot["at"][14:19] == "00:00", slot["at"])
        self.assertIn(slot["at"][11:16], far)

    def test_no_job_and_no_copy_start_into_a_full_disk(self):
        """2026-12-10: the working drive stood at zero free for twenty minutes - jobs came out red by the disk, not by
        their code. A job is refused under DISK_MIN_GB free, a new work copy under twice that; a sync and a delete
        are never refused (they are how room is made)."""
        full = {"PCBX_SWARM_DISK_MIN_GB": "10000000"}                   # no disk has ten million GB free
        said = self.run_tool("job", "BUILDER-A", "x", "--", sys.executable, "-c", "print(1)", ok=False, environment=full)
        self.assertIn("GB free", said)
        self.assertIn("workcopy <ROLE> --name N --delete", said)
        self.assertEqual(self.json("JOBS.json").get("jobs") or {}, {})
        said = self.run_tool("workcopy", "BUILDER-A", "--name", "new", ok=False, environment=full)
        self.assertIn("a work copy", said)
        self.assertFalse((self.root / "work" / "BUILDER-A" / "new").exists())
        self.run_tool("workcopy", "BUILDER-A", "--name", "new")                              # with room: as ever
        self.run_tool("workcopy", "BUILDER-A", "--name", "new", "--sync", environment=full)
        self.run_tool("workcopy", "BUILDER-A", "--name", "new", "--delete", environment=full)
        self.assertFalse((self.root / "work" / "BUILDER-A" / "new").exists())

    def test_a_job_runs_hidden_with_start_and_end(self):
        self.run_tool("job", "BUILDER-A", "hello", "--task", "A-101", "--expect-min", "1", "--",
                      sys.executable, "-c", "print('PROGRESS 2/5 rows'); print('hello')")
        ended = self.wait_for_end("hello")
        self.assertEqual(ended["exit"], 0)
        self.assertEqual(ended["progress"], "2/5 rows")
        log = Path(ended["log"]).read_text(encoding="utf-8")
        self.assertIn("=== START BUILDER-A_hello_", log)
        self.assertIn("| exit 0 |", log)
        self.assertEqual(self.json("JOBS.json")["jobs"], {})
        # a name the runner sets itself may stand in --env too (it lost the job before START); the id stays the runner's
        self.run_tool("job", "BUILDER-A", "envjob", "--env", "PYTHONIOENCODING=utf-8", "PCBX_JOB_ID=mine", "MY_VALUE=7", "--",
                      sys.executable, "-c",
                      "import os; print(os.environ['MY_VALUE'], os.environ['PCBX_JOB_ID'].startswith('BUILDER-A_envjob_'))")
        ended = self.wait_for_end("envjob")
        self.assertEqual(ended["exit"], 0)
        self.assertIn("7 True", Path(ended["log"]).read_text(encoding="utf-8"))

    def test_more_jobs_at_once_are_refused(self):
        """The owner's order no. 37 (2026-12-10): more jobs at once finish LATER on the PC's 12 threads (22 at once did
        four jobs' worth). Eight at once in all, two of one role, three of a checker; a timed run's own job is none of them."""
        sleep = ("--", sys.executable, "-c", "import time; time.sleep(120)")
        self.run_tool("job", "BUILDER-A", "one", *sleep)
        self.run_tool("job", "BUILDER-A", "two", *sleep)
        said = self.run_tool("job", "BUILDER-A", "three", *sleep, ok=False)                    # the role's third
        self.assertIn("2 of them yours", said)
        self.assertIn("ONE job", said)
        for name in ("k1", "k2", "k3"):                                                    # a checker has three
            self.run_tool("job", "CHECKER", name, *sleep)
        self.run_tool("job", "CHECKER", "k4", *sleep, ok=False)
        few = {"PCBX_SWARM_JOBS_AT_ONCE": "5"}                                              # five run: the PC's cap
        self.assertIn("5 jobs run", self.run_tool("job", "BUILDER-B", "late", *sleep, ok=False, environment=few))
        self.run_tool("job", "BUILDER-B", "sixth", *sleep)                                   # eight at once: there is room
        for job_id, job in list(self.json("JOBS.json")["jobs"].items()):
            self.run_tool("job-end", job_id, job["owner"], "test over")
        for name in ("one", "two", "k1", "k2", "k3", "sixth"):
            self.wait_for_end(name)

    def test_a_job_is_ended_by_its_owner_only(self):
        self.run_tool("job", "BUILDER-B", "sleeper", "--", sys.executable, "-c", "import time; time.sleep(120)")
        job_id = next(iter(self.json("JOBS.json")["jobs"]))
        self.run_tool("job-end", job_id, "BUILDER-A", "not mine", ok=False)
        self.run_tool("job-end", job_id, "BUILDER-B", "test over")
        ended = self.wait_for_end("sleeper")
        self.assertIn("ended on request", ended["why"])
        self.assertLess(ended["seconds"], 60)

    def test_a_timed_run_has_the_pc_alone(self):
        self.run_tool("run-start", "BUILDER-A", "mine", ok=False)
        self.run_tool("run-start", "CHECKER", "quick set after A-101", "--expect-min", "12")
        self.assertIn("TIMED RUN", self.run_tool("job", "BUILDER-A", "tests", "--", sys.executable, "-c", "pass", ok=False))
        self.assertIn("TIMED RUN STARTED", self.run_tool("inbox", "BUILDER-C"))
        self.run_tool("job", "CHECKER", "row", "--timed", "--", sys.executable, "-c", "pass")
        self.wait_for_end("row")
        self.run_tool("run-end", "CHECKER", "all rows at the floor")
        self.assertIn("TIMED RUN ENDED", self.run_tool("inbox", "BUILDER-C"))
        self.run_tool("job", "BUILDER-A", "tests", "--", sys.executable, "-c", "pass")
        self.wait_for_end("tests")

    def test_a_run_does_not_start_while_other_jobs_run(self):
        self.run_tool("job", "BUILDER-B", "long", "--", sys.executable, "-c", "import time; time.sleep(60)")
        self.assertIn("not alone", self.run_tool("run-start", "CHECKER", "quick", ok=False))
        self.run_tool("job-end", next(iter(self.json("JOBS.json")["jobs"])), "BUILDER-B", "test over")
        self.wait_for_end("long")
        self.run_tool("run-start", "CHECKER", "quick")

    def test_stop_starts_nothing_new(self):
        self.run_tool("stop", "the owner's word")
        self.assertIn("STOP", self.run_tool("job", "BUILDER-A", "tests", "--", sys.executable, "-c", "pass", ok=False))
        self.assertIn("STOP", self.run_tool("status"))
        self.assertIn("handover", self.run_tool("inbox", "BUILDER-A"))
        self.run_tool("resume")
        self.run_tool("job", "BUILDER-A", "tests", "--", sys.executable, "-c", "pass")
        self.wait_for_end("tests")

    def test_wait_returns_early_and_beats(self):
        self.run_tool("heartbeat", "BUILDER-C", "C-002: the dashboard")
        first = self.json("HEARTBEAT.json")["BUILDER-C"]["time"]
        time.sleep(1.1)
        started = time.time()
        self.assertIn("nothing new", self.run_tool("wait", "BUILDER-C", "--seconds", "3", "--for", "STAMP"))
        self.assertGreater(time.time() - started, 2.5)
        beat = self.json("HEARTBEAT.json")["BUILDER-C"]
        self.assertGreater(beat["time"], first)
        self.assertEqual((beat["state"], beat["waits_for"], beat["task"]), ("waiting", "STAMP", "C-002: the dashboard"))
        self.run_tool("send", "BUILDER-C", "CHECKER", "CHECKER to BUILDER-C - C-002 PASS")
        started = time.time()
        self.assertIn("UNREAD: 1 message", self.run_tool("wait", "BUILDER-C", "--seconds", "60"))
        self.assertLess(time.time() - started, 20)
        self.run_tool("inbox", "BUILDER-C")
        self.run_tool("job", "BUILDER-C", "short", "--", sys.executable, "-c", "import time; time.sleep(4)")
        self.assertIn("JOB ENDED: BUILDER-C_short_", self.run_tool("wait", "BUILDER-C", "--seconds", "60"))

    def test_bench_queue(self):
        self.assertEqual(self.run_tool("bench-request", "BUILDER-A", "A-101", "area model").strip(), "BQ-001")
        self.assertEqual(json.loads(self.run_tool("bench-next"))["id"], "BQ-001")
        self.assertEqual(json.loads(self.run_tool("bench-next")), {"busy": "BQ-001"})
        self.run_tool("bench-finish", "BQ-001", "done", "at the floor", "--score", "78.1")
        self.assertEqual(json.loads(self.run_tool("bench-next")), None)


if __name__ == "__main__":
    unittest.main()
