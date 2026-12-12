"""
Tests of pcbx.checker.batch.weakness (CHECKER-B, task K-212): where the score of a run is lost.

A run folder with four rows whose numbers were worked out by hand: a good result, a result that was not checked
and ran to its time limit, a row refused by the gate (no result), an invalid result. No KiCad; scratch in
ES/tmp/checker-b/batch_*.
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import unittest
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

from pcbx.checker.batch import weakness                           # noqa: E402

WEIGHTS = {"routed": 0.50, "drc": 0.15, "engineering": 0.20, "critical": 0.10, "vias": 0.05}
CHECKS = {"E1": (10, True), "E4": (10, False), "E16": (4, False)}


def write(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data), encoding="utf-8")


def score(row, value, parts, **more) -> dict:
    data = {"row": row, "score": value, "score_parts": parts, "invalid": [], "routed_pct": 100.0 * parts["routed"],
            "placed_pct": 100.0, "unconnected": 0, "drc_errors": 0, "drc_errors_by_type": {}, "vias": 50,
            "engineering_score": None, "check_present": False, "per_check": {}, "human": {"vias": 40}}
    data.update(more)
    return data


class RunFolder:
    """results/runs/<run> with four rows, its manifest and the human baseline of two of them."""

    def __init__(self):
        self.home = ROOT / "tmp" / "checker-b" / f"batch_{uuid.uuid4().hex[:8]}"
        self.run = self.home / "results" / "runs" / "BQ-042"
        self.baseline = self.home / "results" / "baseline"
        self.manifest = self.home / "bench" / "manifest.json"
        rows = [{"id": "a.route", "board": "a", "stage": "route", "tier": 1, "time_limit_s": 600},
                {"id": "b.route", "board": "b", "stage": "route", "tier": 2, "time_limit_s": 600},
                {"id": "c.place", "board": "c", "stage": "place", "tier": 2, "time_limit_s": 3600},
                {"id": "d.place", "board": "d", "stage": "place", "tier": 1, "time_limit_s": 1200}]
        write(self.manifest, {"schema": 1, "rows": rows})
        # a.route: checked; E1 3 of 4 (critical, weight 10), E4 8 of 10 (weight 10): E = 0.775, C = 0.75; S = 92.0
        write(self.run / "a.route" / "score.json", score(
            "a.route", 92.0, {"routed": 1.0, "drc": 1.0, "engineering": 0.775, "critical": 0.75, "vias": 0.8},
            check_present=True, engineering_score=77.5, per_check={
                "E1": {"passed": 3, "total": 4, "applicable": True}, "E4": {"passed": 8, "total": 10, "applicable": True},
                "E16": {"passed": 0, "total": 0, "applicable": False}}))
        write(self.run / "a.route" / "out" / "check.json", {"kicad": {"unconnected_by_net": {}}, "checks": [
            {"id": "E1", "applicable": True, "items": [
                {"item": "/SCK", "value": 0.2, "limit": 1.0, "unit": "mm", "pass": True},
                {"item": "/MISO", "value": 5.5, "limit": 3.13, "unit": "mm", "pass": False, "note": "In4"},
                {"item": "/MOSI", "value": 0.0, "limit": 1.0, "unit": "mm", "pass": True},
                {"item": "/USB_DP", "value": 0.1, "limit": 1.2, "unit": "mm", "pass": True}]},
            {"id": "E4", "applicable": True, "items":
                [{"item": f"C{n} - U1.{n}", "value": 0.5, "limit": 1.0, "unit": "mm", "pass": True} for n in range(8)]
                + [{"item": "C8 - U1.8", "value": 1.6, "limit": 1.0, "unit": "mm", "pass": False},
                   {"item": "C9 - U1.9", "value": None, "limit": 1.0, "unit": "mm", "pass": False}]},
            {"id": "E16", "applicable": False, "items": []}]})
        write(self.run / "a.route" / "row.json", {
            "row": "a.route", "exit_code": 0, "seconds": 100.0, "board": True, "scored": True, "check": True,
            "engine": {"backend": "own", "improvements": {"kept": [], "trying": ["L-704"], "used": ["L-704"]},
                       "gate": {"ok": True, "breaks": []}},
            "deviations": {"rows": 3, "by_kind": {"neck": 2, "nudge": 1}, "by_recovery_step": {"neck_down": 2, "move_passive": 1}}})
        # b.route: not checked (E = C = 0), 1 clearance error (D = 0.5), 80 % routed, ran to its limit; S = 50.5
        write(self.run / "b.route" / "score.json", score(
            "b.route", 50.5, {"routed": 0.8, "drc": 0.5, "engineering": 0.0, "critical": 0.0, "vias": 0.6},
            unconnected=15, drc_errors=1, drc_errors_by_type={"clearance": 1}))
        write(self.run / "b.route" / "out" / "check.json", {"kicad": {"unconnected_by_net": {"/A": 9, "/B": 4, "/C": 2}}})
        write(self.run / "b.route" / "row.json", {
            "row": "b.route", "exit_code": 1, "seconds": 598.0, "board": True, "scored": True, "check": False,
            "engine": {"improvements": {"kept": [], "trying": ["L-704"], "used": []},
                       "gate": {"ok": False, "breaks": ["HR-SI-08", "HR-MFG-01"]}},
            "open_nets": {"rows": 15, "by_blocker_class": {"ends_free_no_path": 12, "end_boxed_in": 3},
                          "by_class": {"slow_digital": 13, "power_rail": 2}, "names": ["/A", "/B"]},
            "deviations": {"rows": 5, "by_kind": {"nudge": 5}, "by_recovery_step": {"path_first_room_second": 5}}})
        # c.place: refused by the gate - no board, no score
        write(self.run / "c.place" / "row.json", {"row": "c.place", "exit_code": 3, "seconds": 40.0, "board": False,
                                                  "scored": False, "refused": "# REFUSED HR-SI-08: rail +5V in two pieces"})
        # d.place: a result that moved a fixed part: invalid, score 0
        write(self.run / "d.place" / "score.json", score(
            "d.place", 0.0, {"routed": 1.0, "drc": 1.0, "engineering": 0.0, "critical": 0.0, "vias": 1.0},
            invalid=["fixed part J1 moved (0.500 mm)"]))
        write(self.run / "d.place" / "row.json", {"row": "d.place", "exit_code": 0, "seconds": 700.0, "board": True,
                                                  "scored": True, "input_changed": ["changed: d.kicad_pcb"]})
        write(self.run / "summary.json", {"label": "L-704: via cost 25", "time": "2026-12-02T10:00:00+05:30",
                                          "note": "full benchmark; jobs 3", "rows": []})
        write(self.run / "run.json", {"run_id": "BQ-042", "rows": [row["id"] for row in rows], "jobs": 3, "try": "L-704",
                                      "parts_changed": [], "baseline_stale": []})
        write(self.baseline / "a.route" / "score.json", score(
            "a.route", 96.0, {"routed": 1.0, "drc": 1.0, "engineering": 0.8, "critical": 1.0, "vias": 1.0}))
        write(self.baseline / "b.route" / "score.json", score(
            "b.route", 70.0, {"routed": 1.0, "drc": 1.0, "engineering": 0.0, "critical": 0.0, "vias": 1.0}))
        self.score_py = self.home / "score.py"
        self.score_py.write_text(f"WEIGHTS = {WEIGHTS!r}\nCHECKS = {CHECKS!r}\n", encoding="utf-8")

    def analyse(self) -> dict:
        return weakness.analyse(self.run, self.manifest, self.baseline, self.score_py)

    def remove(self) -> None:
        shutil.rmtree(self.home, ignore_errors=True)


class Losses(unittest.TestCase):
    def test_lost_points_of_a_row_add_up_to_what_is_missing_from_100(self):
        parts = {"routed": 0.8, "drc": 0.5, "engineering": 0.0, "critical": 0.0, "vias": 0.6}
        lost = weakness.row_losses({"score_parts": parts, "invalid": []}, WEIGHTS)
        self.assertEqual(lost, {"routed": 10.0, "drc": 7.5, "engineering": 20.0, "critical": 10.0, "vias": 2.0})
        self.assertAlmostEqual(sum(lost.values()), 100.0 - 50.5)
        self.assertEqual(weakness.row_losses(None, WEIGHTS), {"no_result": 100.0})
        self.assertEqual(weakness.row_losses({"score_parts": parts, "invalid": ["netlist changed"]}, WEIGHTS),
                         {"invalid": 100.0})

    def test_the_loss_of_e_and_c_is_split_over_the_checks_as_the_script_weighs_them(self):
        row = {"check_present": True, "per_check": {"E1": {"passed": 3, "total": 4, "applicable": True},
                                                      "E4": {"passed": 8, "total": 10, "applicable": True},
                                                      "E16": {"passed": 0, "total": 0, "applicable": False}}}
        lost = weakness.check_losses(row, WEIGHTS, CHECKS)
        self.assertEqual(lost, {"E1": 5.0, "E4": 2.0})        # E1: 2.5 of E + 2.5 of C;  E4: 2.0 of E
        self.assertAlmostEqual(sum(lost.values()), 100 * 0.20 * (1 - 0.775) + 100 * 0.10 * (1 - 0.75))
        self.assertEqual(weakness.check_losses({"check_present": False}, WEIGHTS, CHECKS), {"no check.json": 30.0})
        self.assertEqual(weakness.check_losses({"check_present": True, "per_check": {}}, WEIGHTS, CHECKS), {})


class Analysis(unittest.TestCase):
    def setUp(self):
        self.folder = RunFolder()
        self.data = self.folder.analyse()

    def tearDown(self):
        self.folder.remove()

    def test_the_parts_of_the_score(self):
        data = self.data
        self.assertEqual((data["rows_run"], data["rows_total"], data["full"]), (4, 4, True))
        self.assertEqual(data["total_score"], 35.625)                     # (92.0 + 50.5 + 0 + 0) / 4
        self.assertEqual(data["lost"]["total"], 64.375)
        self.assertEqual(data["lost"]["per_metric"], {"no_result": 25.0, "invalid": 25.0, "engineering": 6.125,
                                                      "critical": 3.125, "routed": 2.5, "drc": 1.875, "vias": 0.75})
        self.assertAlmostEqual(sum(data["lost"]["per_metric"].values()), data["lost"]["total"])
        self.assertEqual(data["human_total"], 83.0)                       # the two rows that have a reference
        self.assertEqual(data["lost_vs_human"], {"rows": 2, "per_metric": {"routed": 5.0, "drc": 3.75, "engineering": 0.25,
                                                                           "critical": 1.25, "vias": 1.5}})

    def test_the_rows_in_the_order_of_their_loss(self):
        rows = self.data["rows"]
        self.assertEqual([(row["row"], row["status"], row["lost_total"]) for row in rows],
                         [("c.place", "no result", 100.0), ("d.place", "invalid", 100.0), ("b.route", "ok", 49.5),
                          ("a.route", "ok", 8.0)])
        self.assertIn("refused by the hard-rule gate: # REFUSED HR-SI-08", rows[0]["why"])
        self.assertEqual(rows[1]["why"], "fixed part J1 moved (0.500 mm)")
        self.assertEqual(rows[3]["lost"], {"routed": 0.0, "drc": 0.0, "engineering": 4.5, "critical": 2.5, "vias": 1.0})

    def test_the_checks_and_the_worst_items(self):
        checks = {check["check"]: check for check in self.data["checks"]}
        self.assertEqual(list(checks), ["no check.json", "E1", "E4"])     # by lost points
        self.assertEqual((checks["E1"]["lost"], checks["E1"]["items"], checks["E1"]["failed"], checks["E1"]["rows"]),
                         (1.25, 4, 1, 1))
        self.assertEqual((checks["E4"]["lost"], checks["E4"]["failed"]), (0.5, 2))
        self.assertEqual((checks["no check.json"]["lost"], checks["no check.json"]["rows"]), (7.5, 1))
        self.assertEqual(checks["no check.json"]["worst_rows"], ["b.route"])
        items = self.data["worst_items"]
        self.assertEqual(self.data["failed_items"], 3)
        self.assertEqual([(item["row"], item["check"], item["item"], item["cost"]) for item in items],
                         [("a.route", "E1", "/MISO", 5.0), ("a.route", "E4", "C8 - U1.8", 1.0),
                          ("a.route", "E4", "C9 - U1.9", 1.0)])
        self.assertAlmostEqual(sum(item["cost"] for item in items), 7.0)   # = what a.route loses in E and C

    def test_blockers_deviations_errors_time_and_the_runs(self):
        data = self.data
        self.assertEqual(data["open_nets"]["by_blocker_class"], {"ends_free_no_path": 12, "end_boxed_in": 3})
        self.assertEqual(data["open_nets"]["by_class"], {"slow_digital": 13, "power_rail": 2})
        self.assertEqual((data["open_nets"]["rows_reporting"], data["open_nets"]["connections"]), (1, 15))
        self.assertEqual(data["open_nets"]["not_logged"], [{"row": "b.route", "nets": 1, "first": ["/C"]}])   # HR-OUT-04
        self.assertEqual(data["deviations"]["by_kind"], {"nudge": 6, "neck": 2})
        self.assertEqual(data["deviations"]["total"], 8)
        self.assertEqual(data["drc"], {"by_type": {"clearance": 1}, "rows": {"clearance": ["b.route"]}})
        self.assertEqual([(entry["row"], entry["seconds"], entry["limit"]) for entry in data["timing"]["at_limit"]],
                         [("b.route", 598.0, 600)])                        # 598 s of 600 s; 700 s of 1200 s is not
        self.assertEqual(data["timing"]["seconds_total"], 1438.0)
        process = data["process"]
        self.assertEqual(process["exit_codes"], {"0": 2, "1": 1, "3": 1})
        self.assertEqual(process["gate_breaks"], {"HR-MFG-01": 1, "HR-SI-08": 1})
        self.assertEqual(process["switch"], {"told": 2, "used": 1})        # PCBX_TRY=L-704 was asked in 1 of 2 rows
        self.assertEqual([entry["row"] for entry in process["refused"]], ["c.place"])
        self.assertEqual([entry["row"] for entry in process["input_touched"]], ["d.place"])

    def test_the_report_says_where_to_look_first(self):
        text = weakness.markdown(self.data)
        self.assertIn("# Weakness report of run BQ-042", text)
        self.assertIn("L-704: via cost 25 - 2026-12-02T10:00:00+05:30.", text)
        self.assertIn("Mean score of these rows: **35.625** (human 83.000); missing from 100: **64.375** points. Jobs 3. "
                      "Tried: `PCBX_TRY=L-704`.", text)
        self.assertIn("- The largest loss is **no result (the run wrote no board)**: 25.00 of the 64.38 points", text)
        self.assertIn("- 2 rows have no usable result (each costs 25.00 points of the total): `c.place`", text)
        self.assertIn("- **1 results were not checked** (no check.json", text)
        self.assertIn("- The most common blocker of an open connection is **ends_free_no_path**: 12 of 15", text)
        self.assertIn("- 1 rows ran to their time limit: `b.route`.", text)
        self.assertIn("| E - engineering score | 0.2 | 6.125 | 10 % | +0.250 |", text)
        self.assertIn("| `a.route` | 92 | 96 | 8.00 | 0.00 | 0.00 | 4.50 | 2.50 | 1.00 | 100 | 0 | 0 | 100 / 600 |  |", text)
        self.assertIn("| `a.route` | E1 | /MISO | 5.5 | 3.13 | mm | In4 | 5.000 |", text)
        self.assertIn("| ends_free_no_path | 12 | 80 % |", text)
        self.assertIn("| nudge | 6 | 75 % |", text)
        self.assertIn("| clearance | 1 | `b.route` |", text)
        self.assertIn("| `b.route` | 1 | /C |", text)
        self.assertIn("| `b.route` | 598 | 600 | no | 80 |", text)
        self.assertIn("**HR-OUT-01 finding**: 1 rows touched their input folder: `d.place`", text)
        self.assertIn("`PCBX_TRY=L-704`: the switch was asked in 1 of 2 rows", text)
        self.assertIn("Hard rules the engine's own gate reported: HR-MFG-01 1, HR-SI-08 1.", text)
        self.assertNotIn("NOT ONE STATE", text)
        for line in text.splitlines():                                    # every table row is complete
            if line.startswith("| `") and "|---" not in line:
                self.assertTrue(line.rstrip().endswith("|"), line)

    def test_a_run_of_some_rows_is_said_to_decide_nothing(self):
        run = json.loads((self.folder.run / "run.json").read_text(encoding="utf-8"))
        run.update(rows=["a.route", "b.route"], parts_changed=["engine"], baseline_stale=["a.route"])
        write(self.folder.run / "run.json", run)
        data = self.folder.analyse()
        self.assertEqual((data["rows_run"], data["full"], data["total_score"]), (2, False, 71.25))
        text = weakness.markdown(data)
        self.assertIn("Rows of the run: 2 of 4 - **not a full benchmark: it decides nothing**", text)
        self.assertIn("**NOT ONE STATE**: engine changed while the run was going.", text)
        self.assertIn("The human reference of 1 rows was not judged by the checker of this run.", text)

    def test_a_row_that_was_ended_at_its_limit_shows_what_was_still_running(self):
        path = self.folder.run / "b.route" / "row.json"
        record = json.loads(path.read_text(encoding="utf-8"))
        record.update(exit_code=None, seconds=661.4, ended_at_limit=True, alive_at_limit=["java.exe", "python.exe"])
        write(path, record)
        data = self.folder.analyse()
        entry = data["timing"]["at_limit"][0]
        self.assertEqual((entry["row"], entry["ended"], entry["alive"]), ("b.route", True, ["java.exe", "python.exe"]))
        self.assertEqual(data["process"]["exit_codes"], {"0": 2, "3": 1, "None": 1})
        self.assertIn("| `b.route` | 661 | 600 | yes | 80 | java.exe, python.exe |", weakness.markdown(data))

    def test_a_run_without_memory_numbers_says_that_nothing_was_measured(self):
        self.assertEqual(self.data["memory"]["measured"], False)          # the run folder of 2026-12-01 has none
        text = weakness.markdown(self.data)
        self.assertIn("## 11. Memory", text)
        self.assertIn("Not measured in this run.", text)

    def test_rows_above_the_memory_limit_and_a_row_that_was_ended_are_listed(self):
        peaks = {"a.route": (412.6, "pcbx route"), "b.route": (5120.4, "pcbx route"), "d.place": (3300.0, "check (pcbx)")}
        for row_id, (peak, step) in peaks.items():
            path = self.folder.run / row_id / "row.json"
            record = json.loads(path.read_text(encoding="utf-8"))
            record.update(peak_memory_mb=peak, peak_memory_step=step)
            write(path, record)
        ended = {"what": "memory", "tree_mb": 7800.0, "free_mb": 310.0, "row_limit_mb": 3072, "free_limit_mb": 1024,
                 "short_for_s": 10.4, "step": "pcbx all", "processes_in_tree": 4,
                 "processes": [{"name": "python.exe", "mb": 7400.2}, {"name": "kicad-cli.exe", "mb": 390.6}]}
        write(self.folder.run / "c.place" / "row.json", {"row": "c.place", "exit_code": 1, "seconds": 55.0, "board": False,
                                                         "scored": False, "ended": "memory", "memory": ended,
                                                         "peak_memory_mb": 7800.0, "peak_memory_step": "pcbx all"})
        run = json.loads((self.folder.run / "run.json").read_text(encoding="utf-8"))
        run["memory"] = {"measured": True, "sample_s": 2.0, "row_limit_mb": 3072, "free_limit_mb": 1024, "short_s": 10.0,
                         "free_min_mb": 310.0, "rows_ended": [dict(ended, row="c.place")],
                         "short_outside": [{"from": "2026-12-02T10:11:00+05:30", "to": "2026-12-02T10:11:40+05:30",
                                            "free_min_mb": 640.0, "largest_row": "a.route", "largest_row_mb": 412.6}]}
        write(self.folder.run / "run.json", run)
        data = self.folder.analyse()
        memory = data["memory"]
        self.assertEqual((memory["measured"], memory["rows_measured"]), (True, 4))
        self.assertEqual([entry["row"] for entry in memory["above"]], ["c.place", "b.route", "d.place"])     # largest first
        self.assertEqual([entry["row"] for entry in memory["ended"]], ["c.place"])
        entry = next(entry for entry in data["rows"] if entry["row"] == "c.place")
        self.assertEqual(entry["why"], "ended: memory - the PC ran out of memory (process tree 7800 MB, 310 MB free)")
        text = weakness.markdown(data)
        self.assertIn("**1 rows were ended because the PC ran out of memory** (their process tree was above 3072 MB): "
                      "`c.place` - section 11.", text)
        self.assertIn("| `c.place` | 7800 | pcbx all | yes | 7800 / 310 | python.exe 7400, kicad-cli.exe 391 (4 processes) |",
                      text)                                             # what held the memory, by name
        self.assertIn("| `b.route` | 5120 | pcbx route | no | - | - |", text)
        self.assertIn("| `d.place` | 3300 | check (pcbx) | no | - | - |", text)
        self.assertNotIn("| `a.route` | 413 | pcbx route |", text)         # below the limit: not in the table of rows
        self.assertIn("**The PC was short of memory 1 time(s) by something outside the run**", text)
        self.assertIn("| 2026-12-02T10:11:00 | 2026-12-02T10:11:40 | 640 | `a.route` | 413 |", text)
        self.assertIn("Least free memory of the PC seen during the run: 310 MB.", text)

    def test_a_run_of_v2_says_that_memory_is_measured_and_nothing_is_ended_for_it(self):
        """pcbx v2 (K-006): the runner has no memory limit; its run.json carries the peaks and no limit. The report
        lists the large rows as before and says that nothing follows from the numbers."""
        for row_id, peak in (("a.route", 412.6), ("b.route", 5120.4)):
            path = self.folder.run / row_id / "row.json"
            record = json.loads(path.read_text(encoding="utf-8"))
            record.update(peak_memory_mb=peak, peak_memory_step="pcbx route")
            write(path, record)
        run = json.loads((self.folder.run / "run.json").read_text(encoding="utf-8"))
        run["memory"] = {"measured": True, "sample_s": 2.0, "samples": 400, "peak_memory_mb": 5120.4, "peak_row": "b.route",
                         "rows_peak_mb": {"a.route": 412.6, "b.route": 5120.4}, "free_min_mb": 310.0,
                         "acts": "none: measured for the report only - no gate, no cap, no limit, no emergency stop"}
        write(self.folder.run / "run.json", run)
        data = self.folder.analyse()
        memory = data["memory"]
        self.assertEqual((memory["measured"], memory["rows_measured"], memory["free_limit_mb"]), (True, 2, None))
        self.assertEqual([entry["row"] for entry in memory["above"]], ["b.route"])
        self.assertEqual((memory["ended"], memory["short_outside"]), ([], []))
        text = weakness.markdown(data)
        self.assertIn("A row is listed when its peak is above 3072 MB - a threshold of this report alone: the runner "
                      "starts, delays and ends nothing because of memory (pcbx v2: no memory rule). Least free memory "
                      "of the PC seen during the run: 310 MB.", text)
        self.assertNotIn("Only such a row is ended", text)
        self.assertNotIn("ran out of memory", text)
        self.assertIn("| `b.route` | 5120 | pcbx route | no | - | - |", text)
        self.assertIn("1 rows held more than 3072 MB of memory: `b.route` 5120 MB - section 11.", text)

    def test_a_run_whose_rows_stay_below_the_limit_names_the_largest(self):
        for row_id, peak in (("a.route", 412.6), ("b.route", 950.0)):
            path = self.folder.run / row_id / "row.json"
            record = json.loads(path.read_text(encoding="utf-8"))
            record.update(peak_memory_mb=peak, peak_memory_step="pcbx route")
            write(path, record)
        text = weakness.markdown(self.folder.analyse())
        self.assertIn("No row above 3072 MB. The largest: `b.route` 950 MB, `a.route` 413 MB.", text)
        self.assertNotIn("ran out of memory", text)

    def test_the_command_writes_both_files_into_the_run_folder(self):
        done = subprocess.run([sys.executable, "-m", "pcbx.checker.batch", "weakness", str(self.folder.run),
                               "--manifest", str(self.folder.manifest), "--baseline", str(self.folder.baseline),
                               "--score-py", str(self.folder.score_py)], cwd=str(ROOT), capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertIn("missing 64.375 points", done.stdout)
        stored = json.loads((self.folder.run / "weakness.json").read_text(encoding="utf-8"))
        self.assertEqual(stored["lost"], self.data["lost"])
        self.assertTrue((self.folder.run / "weakness.md").read_text(encoding="utf-8").startswith("# Weakness report of run BQ-042"))
        done = subprocess.run([sys.executable, "-m", "pcbx.checker.batch", "weakness", str(self.folder.home)],
                              cwd=str(ROOT), capture_output=True, text=True)
        self.assertEqual(done.returncode, 2)                              # not a run folder


class StoredDryRun(unittest.TestCase):
    """Task K-212 "tested on the dry run": the stripped inputs judged as results (results/runs/dryrun_k202)."""

    def test_the_dry_run_loses_what_its_summary_says_and_most_of_it_in_routing(self):
        run_dir = ROOT / "results" / "runs" / "dryrun_k202"
        summary_path = run_dir / "summary.json"
        if not summary_path.is_file() or len(list(run_dir.glob("*/score.json"))) != 39:
            self.skipTest("results/runs/dryrun_k202 is not there any more")
        summary = json.loads(summary_path.read_text(encoding="utf-8"))
        data = weakness.analyse(run_dir, ROOT / "bench" / "manifest.json", ROOT / "results" / "baseline",
                                ROOT / "bench" / "score.py")
        self.assertEqual((data["rows_run"], data["full"]), (39, True))
        self.assertAlmostEqual(data["total_score"], summary["total_score"], places=3)      # 19.337
        self.assertAlmostEqual(sum(data["lost"]["per_metric"].values()), 100.0 - summary["total_score"], places=2)
        self.assertEqual(next(iter(data["lost"]["per_metric"])), "routed")                # nothing is routed
        self.assertEqual(data["weights"], WEIGHTS)                        # read from the frozen script
        self.assertEqual(len(data["rows"]), 39)
        self.assertTrue(all(row["status"] == "ok" for row in data["rows"]))
        text = weakness.markdown(data)
        self.assertIn("The largest loss is **R - routed %", text)
        self.assertEqual(text.count("\n| `"), 39)                         # one line per row; no items, no limits hit


class ListsAtTheirCap(unittest.TestCase):
    """KiCad's DRC lists are cut off (ACCEPTANCE_NOTES N-018): the report says which rows are at a cap, shows what
    KiCad's connectivity counts (open_true.json beside the score) and writes 'at least' before a full error count."""

    def setUp(self):
        self.folder = RunFolder()
        run = self.folder.run
        write(run / "b.route" / "score.json", dict(score(
            "b.route", 7.5, {"routed": 0.0, "drc": 0.005, "engineering": 0.0, "critical": 0.0, "vias": 0.6},
            unconnected=499, drc_errors=204, drc_errors_by_type={"track_width": 199, "clearance": 5}), board_sha256="aa"))
        write(run / "b.route" / "open_true.json", {"open": 1345, "listed": 499, "board_sha256": "aa"})
        self.data = self.folder.analyse()

    def tearDown(self):
        self.folder.remove()

    def test_the_rows_at_a_cap_are_named_with_kicads_count(self):
        self.assertEqual(self.data["caps"], {"b.route": {"unconnected_full": True, "open_true": 1345,
                                                         "errors_at_cap": ["track_width"]}})
        hints = " ".join(weakness.first_look(self.data))
        self.assertIn("1 rows are at the cap of KiCad's list of unconnected items", hints)
        self.assertIn("`b.route` 1345", hints)
        text = weakness.markdown(self.data)
        self.assertIn("| 0 | at least 499 (KiCad's connectivity: 1345, not scored) | at least 204 |", text)
        self.assertIn("`b.route`: the list of unconnected items is full; KiCad's connectivity counts 1345; error types "
                      "at their cap: track_width", text)
        self.assertIn("| track_width | at least 199 | `b.route` (list full) |", text)
        self.assertIn("| clearance | 5 | `b.route` |", text)

    def test_a_count_of_another_board_is_not_shown(self):
        write(self.folder.run / "b.route" / "open_true.json", {"open": 1345, "listed": 499, "board_sha256": "zz"})
        data = self.folder.analyse()
        self.assertIsNone(data["caps"]["b.route"]["open_true"])
        self.assertIn("at least 499 (the list is full)", weakness.markdown(data))


if __name__ == "__main__":
    unittest.main()
