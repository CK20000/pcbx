# tests/test_cleanup_tool.py - the guards of tools/cleanup.py (the owner's clean-up order of 2026-12-02 22:47; D-266).
#
# Every test builds a small ES of its own below tmp/coordinator/cleanup/test_roots/ (PCBX_CLEANUP_ROOT) - with a live
# .venv, a tree copy that holds a JUNCTION to it, swarm/JOBS.json, swarm/RUNNING.json, swarm/refresher - and runs the
# tool on it. PCBX_CLEANUP_FILE names another file of the tool to test (a candidate before it is installed).

import importlib.util
import io
import json
import os
import shutil
import stat
import sys
import unittest
import uuid

HERE = os.path.dirname(os.path.abspath(__file__))
ES = os.path.abspath(os.environ.get("PCBX_CLEANUP_TEST_ES") or os.path.join(HERE, ".."))
TOOL_FILE = os.environ.get("PCBX_CLEANUP_FILE") or os.path.join(ES, "tools", "cleanup.py")
SCRATCH = os.path.join(ES, "tmp", "coordinator", "cleanup", "test_roots")


def load_tool():
    specification = importlib.util.spec_from_file_location("cleanup_under_test", TOOL_FILE)
    module = importlib.util.module_from_spec(specification)
    specification.loader.exec_module(module)
    return module


def make_junction(target, link):
    import _winapi
    _winapi.CreateJunction(target, link)


def write(path, text="x" * 100):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(text)


def count_files(path):
    total = 0
    for _folder, _directories, files in os.walk(path):
        total += len(files)
    return total


@unittest.skipUnless(sys.platform == "win32", "junctions are a Windows thing")
class CleanupGuards(unittest.TestCase):
    def setUp(self):
        self.tool = load_tool()
        self.root = os.path.join(SCRATCH, "root_" + uuid.uuid4().hex[:10])
        os.makedirs(self.root)
        os.environ["PCBX_CLEANUP_ROOT"] = self.root
        # the live tree
        for index in range(5):
            write(os.path.join(self.root, ".venv", "Lib", "module_%d.py" % index))
        write(os.path.join(self.root, "bench", "score.py"))
        write(os.path.join(self.root, "swarm", "refresher", "refresh.ps1"))
        write(os.path.join(self.root, "swarm", "JOBS.json"), json.dumps({"jobs": []}))
        write(os.path.join(self.root, "swarm", "RUNNING.json"), "{}")
        # a tree copy of BUILDER-C with junctions into the live tree
        self.copy = os.path.join(self.root, "tmp", "builder-c", "engine_x")
        for index in range(4):
            write(os.path.join(self.copy, "pcbx", "file_%d.py" % index))
        make_junction(os.path.join(self.root, ".venv"), os.path.join(self.copy, ".venv"))
        make_junction(os.path.join(self.root, "bench"), os.path.join(self.copy, "bench"))
        write(os.path.join(self.root, "tmp", "builder-c", "report.md"))
        write(os.path.join(self.root, "tmp", "builder", "runs", "kept", "run.json"))
        self.lines = []

    def tearDown(self):
        os.environ.pop("PCBX_CLEANUP_ROOT", None)
        self.tool.normal_priority()
        # the scratch root is removed with the tool's own link-safe delete
        errors = []
        self.tool.remove_tree(self.root, self.tool.Pace(100000, 0), errors)

    def plan(self, role, paths, **flags):
        entries = [dict({"path": path, "why": "test"}, **flags) for path in paths]
        path = os.path.join(self.root, "tmp", "coordinator", "cleanup", "plan_%s.json" % role)
        write(path, json.dumps({"role": role, "written": "test", "entries": entries, "keep": ["report.md"]}))

    def run_tool(self, role, dry=False):
        return self.tool.command_run(self.root, role, dry, self.lines.append)

    def text(self):
        return "\n".join(self.lines)

    def test_a_copy_goes_and_what_its_junctions_point_to_stays(self):
        self.plan("BUILDER-C", ["tmp/builder-c/engine_x"])
        self.assertEqual(self.run_tool("BUILDER-C"), 0)
        self.assertFalse(os.path.lexists(self.copy))
        self.assertEqual(count_files(os.path.join(self.root, ".venv")), 5)
        self.assertTrue(os.path.exists(os.path.join(self.root, "bench", "score.py")))
        self.assertIn("2 links", self.text())
        self.assertTrue(os.path.exists(os.path.join(self.root, "tmp", "builder-c", "report.md")))

    def test_an_entry_that_is_itself_a_junction_is_removed_as_a_link(self):
        self.plan("BUILDER-C", ["tmp/builder-c/engine_x/.venv"])
        self.assertEqual(self.run_tool("BUILDER-C"), 0)
        self.assertFalse(os.path.lexists(os.path.join(self.copy, ".venv")))
        self.assertEqual(count_files(os.path.join(self.root, ".venv")), 5)
        self.assertTrue(os.path.exists(os.path.join(self.copy, "pcbx", "file_0.py")))

    def test_a_path_through_a_junction_is_refused(self):
        self.plan("BUILDER-C", ["tmp/builder-c/engine_x/.venv/Lib"])
        self.run_tool("BUILDER-C")
        self.assertEqual(count_files(os.path.join(self.root, ".venv")), 5)
        self.assertIn("a link lies on the way", self.text())

    def test_another_chats_area_is_refused(self):
        self.plan("BUILDER-C", ["tmp/builder/runs/kept", "results/runs/x", "pcbx", ".venv"])
        self.run_tool("BUILDER-C")
        self.assertTrue(os.path.exists(os.path.join(self.root, "tmp", "builder", "runs", "kept", "run.json")))
        self.assertEqual(count_files(os.path.join(self.root, ".venv")), 5)
        self.assertEqual(self.text().count("outside the area of BUILDER-C"), 4)

    def test_the_root_of_an_area_and_dotted_paths_are_refused(self):
        self.plan("BUILDER-C", ["tmp/builder-c", "tmp/builder-c/../builder/runs", "tmp/builder-c/engine_x/../../builder"])
        self.run_tool("BUILDER-C")
        self.assertTrue(os.path.exists(self.copy))
        self.assertTrue(os.path.exists(os.path.join(self.root, "tmp", "builder", "runs", "kept", "run.json")))
        self.assertIn("removed 0 bytes", self.text())

    def test_the_owners_folder_is_never_touched(self):
        self.assertTrue(self.tool.never_named("swarm/refresher"))
        self.assertTrue(self.tool.never_named("swarm/refresher/refresh.ps1"))
        self.assertTrue(self.tool.never_named("boards/_holdout/a"))
        self.assertFalse(self.tool.never_named("swarm/inbox"))
        self.plan("COORDINATOR", ["swarm/refresher", "swarm/refresher/refresh.ps1"])
        self.run_tool("COORDINATOR")
        self.assertTrue(os.path.exists(os.path.join(self.root, "swarm", "refresher", "refresh.ps1")))

    def test_what_a_running_job_names_stays(self):
        write(
            os.path.join(self.root, "swarm", "JOBS.json"),
            json.dumps({"jobs": [{"id": "j1", "owner": "BUILDER-C", "log": "tmp\\builder-c\\engine_x\\pcbx\\job.log", "command": "python x"}]}),
        )
        self.plan("BUILDER-C", ["tmp/builder-c/engine_x/pcbx", "tmp/builder-c/engine_x"])
        self.run_tool("BUILDER-C")
        self.assertTrue(os.path.exists(os.path.join(self.copy, "pcbx", "file_0.py")))
        self.assertIn("a running job names it", self.text())

    def test_a_job_in_a_folder_whose_name_only_begins_the_same_names_nothing(self):
        write(
            os.path.join(self.root, "swarm", "JOBS.json"),
            json.dumps({"jobs": [{"id": "j1", "owner": "BUILDER-C", "log": "tmp\\builder-c\\engine_xt\\job.log", "command": "python x"}]}),
        )
        self.plan("BUILDER-C", ["tmp/builder-c/engine_x"])
        self.assertEqual(self.run_tool("BUILDER-C"), 0)
        self.assertFalse(os.path.lexists(self.copy))
        self.assertEqual(count_files(os.path.join(self.root, ".venv")), 5)

    def test_under_a_judged_run_only_marked_entries_go(self):
        write(os.path.join(self.root, "swarm", "RUNNING.json"), json.dumps({"label": "K-503", "by": "CHECKER-B"}))
        self.plan("BUILDER-C", ["tmp/builder-c/engine_x"])
        self.run_tool("BUILDER-C")
        self.assertTrue(os.path.exists(self.copy))
        self.assertIn("waits for the gap", self.text())
        self.plan("BUILDER-C", ["tmp/builder-c/engine_x"], under_run=True)
        self.run_tool("BUILDER-C")
        self.assertFalse(os.path.lexists(self.copy))
        self.assertEqual(count_files(os.path.join(self.root, ".venv")), 5)

    def test_a_dry_run_deletes_nothing_and_says_what_would_go(self):
        self.plan("BUILDER-C", ["tmp/builder-c/engine_x"])
        self.assertEqual(self.run_tool("BUILDER-C", dry=True), 0)
        self.assertTrue(os.path.exists(os.path.join(self.copy, "pcbx", "file_3.py")))
        self.assertIn("WOULD GO", self.text())
        self.assertIn("END cleanup BUILDER-C DRY exit 0", self.text())

    def test_the_log_has_its_end_line_and_the_area_before_and_after(self):
        self.plan("BUILDER-C", ["tmp/builder-c/engine_x"])
        self.run_tool("BUILDER-C")
        logs = [name for name in os.listdir(os.path.join(self.root, "tmp", "builder-c")) if name.startswith("cleanup_")]
        self.assertEqual(len(logs), 1)
        with open(os.path.join(self.root, "tmp", "builder-c", logs[0]), encoding="utf-8") as handle:
            text = handle.read()
        self.assertIn("the area before:", text)
        self.assertIn("the area after:", text)
        self.assertTrue(text.strip().splitlines()[-1].startswith("END cleanup BUILDER-C exit 0"))
        self.assertIn("removed 400 bytes", text)
        self.assertIn("4 files, 2 links, 1 entries", text)

    def test_a_read_only_file_goes_too(self):
        path = os.path.join(self.copy, "pcbx", "file_0.py")
        os.chmod(path, stat.S_IREAD)
        self.plan("BUILDER-C", ["tmp/builder-c/engine_x"])
        self.assertEqual(self.run_tool("BUILDER-C"), 0)
        self.assertFalse(os.path.lexists(self.copy))

    def test_the_plan_of_another_role_is_refused(self):
        path = os.path.join(self.root, "tmp", "coordinator", "cleanup", "plan_BUILDER-C.json")
        write(path, json.dumps({"role": "BUILDER-A", "entries": [{"path": "tmp/builder-c/engine_x"}]}))
        with self.assertRaises(SystemExit):
            self.run_tool("BUILDER-C")
        self.assertTrue(os.path.exists(self.copy))

    def test_measure_enters_no_link_and_not_the_owners_folder(self):
        size, files = self.tool.command_measure(self.root, self.lines.append)
        # 5 (.venv) + 1 (bench) + 4 (copy) + 1 (report) + 1 (builder run) + 2 (swarm files) = 14; the junctions add nothing
        self.assertEqual(files, 14)
        self.assertIn("2 links", self.text())

    def test_background_priority_is_taken_and_given_back(self):
        self.assertTrue(self.tool.background_priority())
        self.assertTrue(self.tool.normal_priority())

    def test_show_deletes_nothing(self):
        self.plan("BUILDER-C", ["tmp/builder-c/engine_x", "tmp/builder/runs/kept"])
        self.assertEqual(self.tool.command_show(self.root, "BUILDER-C", self.lines.append), 0)
        self.assertTrue(os.path.exists(self.copy))
        self.assertIn("GOES", self.text())
        self.assertIn("KEPT", self.text())
        self.assertIn("STAYS: report.md", self.text())


if __name__ == "__main__":
    unittest.main()
