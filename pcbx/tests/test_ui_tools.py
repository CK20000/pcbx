"""Tests of the Tools panels' endpoints (task B-805): pcbx/ui/api_power.py, api_fanout.py, api_lengths.py over
pcbx/ui/tooljobs.py - plans as views, a hidden job to its end, its picture, stop, refusals.

    .venv\\Scripts\\python.exe -m unittest pcbx.tests.test_ui_tools
"""
import json
import shutil
import tempfile
import time
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

from pcbx.ui import api_fanout, api_lengths, api_power, tooljobs

ES2 = Path(__file__).resolve().parents[2]
SOURCE = ES2 / "boards" / "public_devobordo"
PANELS = ES2 / "pcbx" / "ui" / "static" / "panels"


def _wait(fetch, limit=240.0):
    started = time.time()
    while True:
        answer = fetch()
        if answer.get("state") not in ("working", "starting", "running") or time.time() - started > limit:
            return answer
        time.sleep(1.0)


@unittest.skipUnless((SOURCE / "devboard.kicad_pcb").is_file(), "no devobordo board")
class ToolsOnACopy(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        project = Path(cls.tmp.name) / "devobordo"
        shutil.copytree(SOURCE, project, ignore=shutil.ignore_patterns("pcbx_out"))
        cls.board = project / "devboard.kicad_pcb"

    @classmethod
    def tearDownClass(cls):
        for row in tooljobs.jobs(cls.board, "tune"):
            if row["state"] in ("starting", "running"):
                tooljobs.stop(cls.board, "tune", row["name"])
        time.sleep(1.0)
        cls.tmp.cleanup()

    def _plan(self, module):
        plan = _wait(lambda: module.get(self.board, {"what": ["plan"]}))
        self.assertEqual(plan["state"], "done", plan.get("error"))
        for key in ("intro", "lines", "tiles", "tables", "actions", "jobs"):
            self.assertIn(key, plan)
        json.dumps(plan)
        return plan

    def test_power_plan_says_why_a_two_layer_board_has_nothing_to_build(self):
        plan = self._plan(api_power)
        tiles = {t["label"]: t["value"] for t in plan["tiles"]}
        self.assertEqual(tiles["Copper layers"], "2")
        self.assertEqual(tiles["As regions"], "0")
        build = next(a for a in plan["actions"] if a["do"] == "build")
        self.assertTrue(build["disabled"])
        self.assertTrue(any("no supply region to build" in line["text"] or "no supply rail" in line["text"]
                            for line in plan["lines"]))
        self.assertEqual(sorted(t["title"] for t in plan["tables"]), ["Layers", "Rails"])
        shown = json.dumps(plan["lines"]) + json.dumps([t["rows"] for t in plan["tables"]])
        self.assertNotIn("v1", shown)                                            # engine words stay out
        self.assertNotIn("designer", shown)

    def test_fanout_plan_has_a_row_and_a_reason_per_ic(self):
        plan = self._plan(api_fanout)
        ics = next(t for t in plan["tables"] if t["title"] == "ICs")
        self.assertGreaterEqual(len(ics["rows"]), 1)
        self.assertTrue(all(row[-1] for row in ics["rows"]))                     # every decision has its reason
        self.assertEqual(api_fanout._plan_words({"in_pad": ["no"], "refs": ["U1, U3"]}),
                         ["table", "--no-in-pad", "--ref", "U1,U3"])

    def test_lengths_job_runs_hidden_to_its_end_with_a_picture(self):
        plan = self._plan(api_lengths)
        groups = next(t for t in plan["tables"] if t["title"] == "Groups")
        self.assertGreaterEqual(len(groups["rows"]), 1)
        name = api_lengths.post(self.board, {"do": "kicad"})["name"]
        with self.assertRaises(tooljobs.ToolError):                              # one job of a tool at a time
            api_lengths.post(self.board, {"do": "kicad"})
        row = _wait(lambda: api_lengths.get(self.board, {"what": ["job"], "name": [name]}))
        self.assertEqual(row["state"], "done", row.get("log"))
        self.assertTrue(Path(row["result_board"]).is_file())
        self.assertIn(str(self.board.parent / "pcbx_out" / "tools"), row["folder"])
        lengths = next(t for t in row["view"]["tables"] if t["title"] == "Lengths")
        self.assertGreater(len(lengths["rows"]), 10)
        self.assertNotIn("{slash}", json.dumps(lengths["rows"]))
        jobs = api_lengths.get(self.board, {"what": ["jobs"]})["jobs"]
        self.assertEqual(jobs[0]["name"], name)
        svg = api_lengths.get(self.board, {"what": ["picture"], "name": [name]})["svg"]
        ET.fromstring(svg)
        board_svg = api_lengths.get(self.board, {"what": ["picture"]})["svg"]
        ET.fromstring(board_svg)

    def test_a_running_job_can_be_stopped(self):
        name = api_lengths.post(self.board, {"do": "run"})["name"] if not any(
            r["state"] in ("starting", "running") for r in tooljobs.jobs(self.board, "tune")) else None
        if name is None:
            self.skipTest("another tune job is running")
        answer = api_lengths.post(self.board, {"do": "stop", "name": name})
        row = api_lengths.get(self.board, {"what": ["job"], "name": [name]})
        if answer["stopped"]:
            self.assertEqual(row["state"], "stopped")
        else:
            self.assertIn(row["state"], ("done", "failed"))                    # it was quicker than the stop

    def test_refusals_are_plain_sentences(self):
        with self.assertRaises(tooljobs.ToolError):
            api_power.post(self.board, {"do": "explode"})
        with self.assertRaises(tooljobs.ToolError):
            api_power.get(self.board, {"what": ["job"], "name": ["no_such_job"]})
        with self.assertRaises(tooljobs.ToolError):
            api_power.get(self.board, {"what": ["job"], "name": ["../../etc"]})


class Views(unittest.TestCase):
    def test_judge_line_and_generic_view(self):
        verdict = tooljobs.judge_line({"errors": 2, "errors_new": {"clearance": 1}, "unconnected": 0,
                                       "length_violations": 0, "length_violations_before": 3})
        self.assertEqual(verdict["level"], "stop")
        self.assertIn("KiCad's design check of the result: 2 errors (1 new)", verdict["text"])
        self.assertIn("nets outside their length: 3 before, 0 now", verdict["text"])
        self.assertNotIn("judged", verdict["text"])
        same = tooljobs.judge_line({"errors": 0, "unconnected": 32, "unconnected_before": 32})
        self.assertEqual(same["level"], "warn")                                  # open before and after: not red
        self.assertIn("32 connections not made yet (as before)", same["text"])
        view = tooljobs.generic_view({"parts": 3, "said": "a long sentence " * 4, "rows": [{"a": 1, "b": "x"}],
                                      "judge": {"errors": 0, "unconnected": 0}})
        self.assertEqual(view["tiles"][0]["label"], "parts")
        self.assertEqual(view["lines"][0]["level"], "ok")
        self.assertEqual(view["tables"][0]["head"], ["a", "b"])

    def test_every_panel_registers_itself(self):
        for name in ("power", "fanout", "lengths"):
            text = (PANELS / f"{name}.js").read_text(encoding="utf-8")
            self.assertIn(f'id: "{name}"', text)
            self.assertIn(f'base: "/api/ext/{name}"', text)
            self.assertIn("window.pcbx.panel(PANEL)", text)
            self.assertIn("window.pcbxPanels", text)
            self.assertNotRegex(text, r"#[0-9a-fA-F]{6}")                          # the page's colours only


class HonestOutcomes(unittest.TestCase):
    """B-823 (round UI-2): a job that ended is not "done" when it achieved nothing; Power shows the run's numbers."""

    def test_a_fan_out_of_0_of_6_pins_is_not_done(self):
        answer = {"totals": {"parts": 1, "pins": 6, "served": 0, "vias": 0, "unserved": 6, "kept": 0},
                  "parts": [{"ref": "U2", "unserved": [{"pad": f"U2.{n}", "net": "+3V3", "reason": "x",
                                                        "first_failed": {"test": "edge", "by": "board edge"}}
                                                       for n in (1, 14, 15, 16, 31, 32)]}],
                  "judge": {"errors": 0, "unconnected": 32, "unconnected_before": 32},
                  "parameters": [{"key": "fanout.exposed_factor", "value": 4.0, "unit": "ratio", "reason": "r"}]}
        outcome = api_fanout._outcome(answer)
        self.assertEqual(outcome["level"], "stop")
        self.assertIn("0 of 6 pins got a via", outcome["text"])
        self.assertIn("U2 is not inside the board yet", outcome["text"])
        self.assertIn("place it first", outcome["text"])
        view = api_fanout._job_view(answer, {})
        tiles = {t["label"]: t for t in view["tiles"]}
        self.assertEqual(tiles["Pins with a via"]["value"], "0 of 6")
        self.assertEqual(tiles["Pins with a via"]["tone"], "stop")
        self.assertFalse(any(t["label"].startswith("totals") for t in view["tiles"]))
        self.assertTrue(view["details"] and "fanout.exposed_factor" in view["details"][0])   # codes: folded
        answer["totals"].update(served=6, vias=6, unserved=0)
        answer["parts"][0]["unserved"] = []
        self.assertEqual(api_fanout._outcome(answer)["level"], "ok")
        answer["totals"].update(served=4, unserved=2)
        self.assertEqual(api_fanout._outcome(answer)["level"], "warn")

    def test_finished_jobs_carry_their_outcome_and_the_panels_show_it(self):
        with tempfile.TemporaryDirectory() as tmp:
            board = Path(tmp) / "b.kicad_pcb"
            board.write_text("(kicad_pcb)", encoding="utf-8")
            folder = tooljobs.tools_root(board) / "fanout" / "run_1"
            folder.mkdir(parents=True)
            tooljobs._write(folder / "job.json", {"name": "run_1", "state": "done", "started": 1.0, "finished": 9.0})
            tooljobs._write(folder / "answer.json", {"ok": True, "result": {"totals": {"pins": 6, "served": 0}}})
            row = tooljobs.jobs(board, "fanout", api_fanout._outcome)[0]
            self.assertEqual(row["outcome"]["level"], "stop")
            self.assertIsNone(tooljobs.jobs(board, "fanout")[0]["outcome"])
        for name in ("power", "fanout", "lengths"):
            text = (PANELS / f"{name}.js").read_text(encoding="utf-8")
            self.assertIn('stop: "not done"', text)
            self.assertIn("badgeHtml(j)", text)
            self.assertIn('<summary>Details</summary>', text)
            self.assertIn("await loadJobs();                     // the Jobs table follows the job", text)

    def test_power_shows_the_numbers_the_last_run_used(self):
        with tempfile.TemporaryDirectory() as tmp:
            board = Path(tmp) / "b.kicad_pcb"
            run = Path(tmp) / "pcbx_out" / "all_20261212_120000"
            run.mkdir(parents=True)
            (run / "currents.yaml").write_text(
                "nets:\n"
                "  +3V3: {amps: 1.0, basis: part, voltage_v: 3.3,\n"
                "         source: 'U1 AMS1117-3.3: output rating 1 A (parts.yaml: x1117 family datasheet)'}\n"
                "  +5V: {amps: 1.0, basis: sum of loads, voltage_v: 5.0, source: 'sum of the loads: U1 1 A'}\n"
                "  GND: {amps: 1.0, basis: sum of loads, voltage_v: 0.0, source: largest supply current}\n",
                encoding="utf-8")
            (run / "layer_plan.json").write_text(json.dumps({"layers": [
                {"name": "F.Cu", "role": "signal"}, {"name": "In1.Cu", "role": "gnd_plane"},
                {"name": "In2.Cu", "role": "power_regions", "supply_zones": ["+3V3"], "supply_planes": ["+3V3"]},
                {"name": "B.Cu", "role": "signal_no_fast"}]}), encoding="utf-8")
            (run / "rules.json").write_text(json.dumps({
                "netclasses": [{"name": "p", "track_width": 0.2, "nets": ["+3V3", "+5V"]}],
                "custom_rules": [{"condition": "A.NetName == '+5V'", "layer": "In1.Cu",
                                  "constraints": [["track_width", {"min": "0.29mm", "opt": "0.29mm"}]]}]}),
                encoding="utf-8")
            self.assertEqual(api_power.last_run(board), run)
            view = api_power.with_run({"lines": [], "tiles": [], "tables": []}, api_power.run_numbers(run),
                                      [{"net": "+3V3", "as": "track"}])
        rails = next(t for t in view["tables"] if t["title"] == "Rails")
        by_net = {row[0]: row for row in rails["rows"]}
        self.assertEqual(set(by_net), {"+3V3", "+5V"})                        # ground is not a rail
        self.assertEqual(by_net["+3V3"][1:5], ["1 A", "U1 AMS1117-3.3: output rating 1 A", "region", "In2.Cu"])
        self.assertEqual(by_net["+5V"][2], "sum of the loads: U1 1 A")
        self.assertEqual(by_net["+5V"][4], "F.Cu, B.Cu")
        self.assertEqual(by_net["+5V"][5], "0.2 mm")
        self.assertIn("last run", rails["note"])
        layers = next(t for t in view["tables"] if t["title"] == "Layers")
        self.assertEqual(layers["rows"][2][:3], ["In2.Cu", "supply regions", "+3V3"])
        self.assertTrue(any("differently from your last run" in l["text"] for l in view["lines"]))
        self.assertTrue(any("pcbx.yaml" in d for d in view["details"]))       # the file name only in Details


if __name__ == "__main__":
    unittest.main()
