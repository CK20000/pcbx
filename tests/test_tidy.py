"""Tests of tools/tidy.py - the copies of tasks that are in the tree are listed for deletion (D-083 point 3, D-072).

Every test works in a scratch root (PCBX_SWARM_ROOT), as the tests of tools/swarm.py do: ES2/swarm is never touched.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import unittest
from pathlib import Path

from tests.test_swarm_v2 import NO_WINDOW, ROOT, Scratch

TIDY = ROOT / "tools" / "tidy.py"


class TestTidy(Scratch):
    def tidy(self, *arguments):
        done = subprocess.run([sys.executable, str(TIDY), *arguments], capture_output=True, text=True, encoding="utf-8",
                              errors="replace", stdin=subprocess.DEVNULL, creationflags=NO_WINDOW,
                              env=dict(os.environ, PCBX_SWARM_ROOT=str(self.root)))
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        return json.loads(done.stdout)

    def add(self, task_id, role="BUILDER-A"):
        self.run_tool("add", task_id, role, "the area model", "--phase", "F1", "--item", "F1-1", "--kind", "build", "--size", "M",
                      "--stakes", "feature")

    def copy_with(self, role, name, text):
        self.run_tool("workcopy", role, "--name", name)
        copy = self.root / "work" / role / name
        (copy / "pcbx" / "area.py").write_text(text, encoding="utf-8")
        return copy

    def why(self, told, name):
        return "".join(reason for folder, reason in told["not_listed"].items() if Path(folder).name.lower() == name)

    def test_a_moved_tasks_copies_are_listed_and_nothing_else(self):
        self.add("A-101")
        self.add("A-102")
        first = self.copy_with("BUILDER-A", "a101", "VALUE = 2\n")
        self.run_tool("claim", "A-101", "BUILDER-A")
        self.run_tool("done", "A-101", "BUILDER-A", "ready", "--from", str(first), "--files", "pcbx/area.py")
        self.run_tool("verify", "A-101", "CHECKER", "pass", "measured")
        self.run_tool("move", "A-101", "BUILDER-A")
        self.run_tool("workcopy", "CHECKER", "--name", "v_a101b")                     # the checker's copy of the same task
        self.run_tool("workcopy", "BUILDER-A")                                       # the standing copy `tree`
        self.run_tool("workcopy", "BUILDER-A", "--name", "a1017")                    # no copy of A-101: another number
        held = self.copy_with("BUILDER-A", "a101c", "VALUE = 3\n")                   # named for A-101, but A-102's candidate
        self.run_tool("claim", "A-102", "BUILDER-A")
        self.run_tool("done", "A-102", "BUILDER-A", "ready", "--from", str(held), "--files", "pcbx/area.py")

        told = self.tidy("--hours", "6", "--quiet-hours", "0", "--dry")              # in the tree for minutes: too early
        self.assertEqual(told["listed"], [])
        self.assertIn("less than 6 h", self.why(told, "a101"))
        told = self.tidy("--hours", "0", "--dry")                                    # ... and written minutes ago (D-072: 12 h)
        self.assertEqual(told["listed"], [])
        self.assertIn("something in it changed", self.why(told, "a101"))
        told = self.tidy("--hours", "0", "--quiet-hours", "0", "--dry")              # the builders' copies only
        self.assertEqual([Path(entry["folder"]).name.lower() for entry in told["listed"]], ["a101"])
        self.assertIn("open task A-102", self.why(told, "a101c"))
        told = self.tidy("--hours", "0", "--quiet-hours", "0", "--roles", "BUILDER-A,CHECKER", "--dry")
        self.assertEqual(sorted(Path(entry["folder"]).name.lower() for entry in told["listed"]), ["a101", "v_a101b"])
        self.assertFalse((self.root / "swarm" / "DELETE_LIST.txt").exists())          # a dry run writes nothing

        (self.root / "swarm" / "DELETE_LIST.txt").write_bytes(b"D:\\gone\\before")     # an older line without its line end
        told = self.tidy("--hours", "0", "--quiet-hours", "0", "--roles", "BUILDER-A,CHECKER")
        raw = (self.root / "swarm" / "DELETE_LIST.txt").read_bytes()
        self.assertNotIn(b"\r", raw)                                                  # LF line ends only
        lines = [line.lower() for line in raw.decode("utf-8").splitlines()]
        self.assertEqual(lines[0], "d:\\gone\\before")                                 # ... and no path joined to another
        self.assertEqual(sorted(Path(line).name for line in lines[1:]), ["a101", "v_a101b"])
        self.assertTrue(all(Path(line).is_absolute() for line in lines))
        self.assertEqual(self.tidy("--hours", "0", "--quiet-hours", "0", "--roles", "BUILDER-A,CHECKER")["listed"], [])
        self.assertTrue(first.exists())                                               # it deletes nothing itself

    def test_nothing_is_listed_beside_a_timed_run_or_while_a_switch_waits(self):
        self.run_tool("add", "A-101", "BUILDER-A", "the area model", "--phase", "F1", "--item", "F1-1", "--kind", "build",
                      "--size", "M", "--stakes", "feature", "--switch", "V2-AREA")
        copy = self.copy_with("BUILDER-A", "a101", "VALUE = 2\n")
        self.run_tool("claim", "A-101", "BUILDER-A")
        self.run_tool("done", "A-101", "BUILDER-A", "ready", "--from", str(copy), "--files", "pcbx/area.py")
        self.run_tool("verify", "A-101", "CHECKER", "pass", "part 1", "--switch-later", "a.route alone")
        self.run_tool("move", "A-101", "BUILDER-A")
        told = self.tidy("--hours", "0", "--quiet-hours", "0", "--dry")
        self.assertEqual(told["listed"], [])
        self.assertIn("still waits for its rows", self.why(told, "a101"))
        # the disk of 2026-12-10: with --waiting-switches-too a waiting switch holds no copy - its bytes are in the tree
        told = self.tidy("--hours", "0", "--quiet-hours", "0", "--dry", "--waiting-switches-too")
        self.assertEqual([Path(entry["folder"]).name.lower() for entry in told["listed"]], ["a101"])
        self.run_tool("keep", "A-101", "CHECKER", "yes", "a.route at the floor")
        self.run_tool("run-start", "CHECKER", "the night")
        self.assertIn("nothing_done", self.tidy("--hours", "0", "--quiet-hours", "0"))
        self.run_tool("run-end", "CHECKER")
        told = self.tidy("--hours", "0", "--quiet-hours", "0", "--dry")
        self.assertEqual([Path(entry["folder"]).name.lower() for entry in told["listed"]], ["a101"])

    def test_evidence_unrecorded_work_and_a_closed_tasks_copy_are_never_listed(self):
        self.add("A-101")
        self.add("A-102")
        self.add("A-103")
        first = self.copy_with("BUILDER-A", "a101", "VALUE = 2\n")
        (first / "proof.json").write_text("{}", encoding="utf-8")
        self.run_tool("claim", "A-101", "BUILDER-A")
        self.run_tool("done", "A-101", "BUILDER-A", "ready", "--from", str(first), "--files", "pcbx/area.py")
        self.run_tool("verify", "A-101", "CHECKER", "pass", "measured", "--evidence", str(first / "proof.json"))
        self.run_tool("move", "A-101", "BUILDER-A")
        more = self.copy_with("BUILDER-A", "a101b", "VALUE = 2\n")                    # a later copy that holds other work too
        (more / "pcbx" / "extra.py").write_text("NEW = 1\n", encoding="utf-8")
        self.run_tool("workcopy", "BUILDER-A", "--name", "a101c")                    # ... and one an open card names
        self.run_tool("add", "A-104", "BUILDER-A", "go on from work\\BUILDER-A\\a101c", "--phase", "F1", "--item", "F1-1",
                      "--kind", "build", "--size", "M", "--stakes", "feature")
        self.copy_with("BUILDER-A", "a103", "VALUE = 5\n")
        self.run_tool("close", "A-103", "dropped")
        second = self.copy_with("BUILDER-A", "a102", "VALUE = 4\n")                   # the plain case beside them
        self.run_tool("claim", "A-102", "BUILDER-A")
        self.run_tool("done", "A-102", "BUILDER-A", "ready", "--from", str(second), "--files", "pcbx/area.py")
        self.run_tool("verify", "A-102", "CHECKER", "pass", "measured")
        self.run_tool("move", "A-102", "BUILDER-A")
        told = self.tidy("--hours", "0", "--quiet-hours", "0", "--dry")
        self.assertEqual([Path(entry["folder"]).name.lower() for entry in told["listed"]], ["a102"])
        self.assertIn("the evidence of A-101 lies in it", self.why(told, "a101"))
        self.assertIn("no record names: pcbx/extra.py", self.why(told, "a101b"))
        self.assertIn("the open task A-104 names it", self.why(told, "a101c"))
        self.assertEqual(self.why(told, "a103"), "")                                  # a closed task's copy is no candidate at all
        self.assertNotIn("a103", [Path(entry["folder"]).name.lower() for entry in told["listed"]])

    def test_newer_bytes_in_a_recorded_file_and_a_copy_another_record_is_built_on(self):
        """BUILDER-C's reading of 12-09: a recorded path passes only with the record's BYTES; the copy of a record that an
        open task is `built_on` is the base of that task's merge (D-082) and is not listed; the copy's role is told."""
        self.add("A-101")
        self.add("A-102")
        first = self.copy_with("BUILDER-A", "a101", "VALUE = 2\n")
        self.run_tool("claim", "A-101", "BUILDER-A")
        self.run_tool("done", "A-101", "BUILDER-A", "ready", "--from", str(first), "--files", "pcbx/area.py")
        self.run_tool("verify", "A-101", "CHECKER", "pass", "measured")
        self.run_tool("move", "A-101", "BUILDER-A")
        (first / "pcbx" / "area.py").write_text("VALUE = 7\n", encoding="utf-8")       # the builder goes on in the same file
        told = self.tidy("--hours", "0", "--quiet-hours", "0", "--dry")
        self.assertEqual(told["listed"], [])
        self.assertIn("no record names: pcbx/area.py (newer bytes than its record's)", self.why(told, "a101"))
        (first / "pcbx" / "area.py").write_text("VALUE = 2\n", encoding="utf-8")       # the record's bytes again
        child = self.copy_with("BUILDER-A", "a102", "VALUE = 3\n")                     # an open record built on A-101
        self.run_tool("claim", "A-102", "BUILDER-A")
        self.run_tool("done", "A-102", "BUILDER-A", "ready", "--from", str(child), "--files", "pcbx/area.py", "--built-on", "A-101")
        told = self.tidy("--hours", "0", "--quiet-hours", "0", "--dry")
        self.assertEqual(told["listed"], [])
        self.assertIn("the open task A-102 is built on A-101", self.why(told, "a101"))
        self.run_tool("verify", "A-102", "CHECKER", "pass", "measured")
        self.run_tool("move", "A-102", "BUILDER-A")                                   # the child is in the tree ...
        self.add("A-103")
        third = self.copy_with("BUILDER-A", "a103", "VALUE = 4\n")                     # ... and a record built on IT is open:
        self.run_tool("claim", "A-103", "BUILDER-A")                                  # the line is walked up
        self.run_tool("done", "A-103", "BUILDER-A", "ready", "--from", str(third), "--files", "pcbx/area.py", "--built-on", "A-102")
        told = self.tidy("--hours", "0", "--quiet-hours", "0", "--dry")
        self.assertEqual(told["listed"], [])
        self.assertIn("the open task A-103 is built on A-102:", self.why(told, "a102"))
        self.assertIn("the open task A-103 is built on A-101 through A-102:", self.why(told, "a101"))
        self.run_tool("verify", "A-103", "CHECKER", "pass", "measured")
        self.run_tool("move", "A-103", "BUILDER-A")
        self.run_tool("inbox", "BUILDER-A")
        told = self.tidy("--hours", "0", "--quiet-hours", "0")
        self.assertEqual(sorted(Path(entry["folder"]).name.lower() for entry in told["listed"]), ["a101", "a102", "a103"])
        self.assertEqual({entry["told"] for entry in told["listed"]}, {"BUILDER-A"})
        inbox = self.run_tool("inbox", "BUILDER-A")
        self.assertEqual(inbox.count("is LISTED in swarm\\DELETE_LIST.txt"), 3)        # one line for each listed copy


if __name__ == "__main__":
    unittest.main()
