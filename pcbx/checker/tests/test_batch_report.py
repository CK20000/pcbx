"""
Tests of pcbx.checker.batch (CHECKER-B): the tables and reports over many judged boards.

No test here starts KiCad. Scratch: ES/tmp/checker-b/batch_*; results/ is only read.
"""
from __future__ import annotations

import json
import shutil
import sys
import unittest
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

from pcbx.checker.batch import other, report                      # noqa: E402


def check_json(failing=True) -> dict:
    """A check.json as INTERFACES 5.8 describes it, with the cases the counting must get right."""
    return {"schema": 1, "board": "boards/x/x.kicad_pcb", "checker_version": "0.9.0",
            "judge_inputs": {"classes": "results/judge/x/classes.json", "classes_sha256": "ab" * 32,
                             "currents": "results/judge/x/currents.json", "currents_sha256": "cd" * 32},
            "kicad": {"errors": 2, "errors_by_type": {"clearance": 2}, "unconnected": 1, "parity": 0, "version": "9.0.6"},
            "checks": [
                {"id": "E1", "name": "ground under fast nets", "applicable": True, "items": [
                    {"item": "/SPI1_SCK", "value": 1.58, "limit": 2.6, "unit": "mm", "pass": True, "note": ""},
                    {"item": "/SPI3_MISO", "value": 5.5, "limit": 3.13, "unit": "mm", "pass": not failing, "note": "In4"},
                    {"item": "/USB_DP", "value": 0.0, "limit": 1.8, "unit": "mm", "pass": True, "note": ""}]},
                {"id": "E2", "name": "fast nets on layers without a reference", "applicable": False, "items": [
                    {"item": "/SPI1_SCK", "value": 0.0, "limit": 0.0, "unit": "mm", "pass": True}]},
                {"id": "E4", "name": "decoupling distance", "applicable": True, "items": [
                    {"item": "C101 - U101.11", "value": None, "limit": 1.0, "unit": "mm", "pass": None, "note": "not routed"},
                    {"item": "C102 | U101.19", "value": 0.4, "limit": 1.0, "unit": "mm", "pass": True}]},
                {"id": "E12", "name": "power rail in one piece", "applicable": True, "items": []},
                {"id": "E10", "name": "track width for the current", "applicable": True, "items": [
                    {"item": "/VBAT", "value": 1.2, "limit": 1.0, "unit": "ratio", "pass": True}]}],
            "hard_rules": [], "totals": {"items": 6, "passed": 4 if failing else 5}}


def manifest_row(board, stage, **more) -> dict:
    row = {"id": f"{board}.{stage}", "board": board, "stage": stage, "tier": 1, "time_limit_s": 600 if stage == "route" else 1200,
           "reference": f"boards/{board}/{board}.kicad_pcb", "reference_sha256": "12" * 32, "human_has_routing": True,
           "footprints": 40, "nets": 57, "copper_layers": 2, "connections_total": 136, "inherent_errors": {}}
    row.update(more)
    return row


def score_json(row, score=70.0, check=False, **more) -> dict:
    data = {"row": row["id"], "board": row["board"], "stage": row["stage"], "score": score, "routed_pct": 100.0,
            "placed_pct": 100.0, "unconnected": 0, "drc_errors": 0, "drc_errors_by_type": {}, "drc_errors_not_scored": {},
            "parity": 0, "vias": 46, "track_mm": 971.53, "engineering_score": 87.5 if check else None,
            "critical_passed": 3 if check else None, "critical_total": 4 if check else None, "check_present": check,
            "invalid": [], "kicad_version": "9.0.6"}
    data.update(more)
    return data


def tables_are_regular(text: str) -> bool:
    """Every row of every markdown table has as many cells as its header."""
    width = None
    for line in text.splitlines():
        if line.startswith("|"):
            cells = line.replace("\\|", "").count("|")
            if width is None:
                width = cells
            elif cells != width:
                return False
        else:
            width = None
    return True


class FrozenChecks(unittest.TestCase):
    def test_weights_and_critical_marks_are_read_from_the_frozen_script(self):
        checks = report.frozen_checks()
        self.assertEqual(len(checks), 21)
        self.assertEqual(checks["E1"], (10, True))
        self.assertEqual(checks["E4"], (10, False))
        self.assertEqual(checks["E21"], (0, False))
        self.assertEqual(sum(weight for weight, _critical in checks.values()), 112)
        self.assertEqual(sorted(checks), sorted(report.CHECK_NAMES))      # a name for every check, and no other
        self.assertEqual(report.frozen_checks(ROOT / "no_such_file.py"), {})

    def test_items_are_counted_as_the_frozen_script_counts_them(self):
        from bench import score                                           # the judge's own reader, for comparison
        scratch = ROOT / "tmp" / "checker-b" / f"batch_{uuid.uuid4().hex[:8]}"
        scratch.mkdir(parents=True)
        try:
            for failing in (True, False):
                path = scratch / "check.json"
                path.write_text(json.dumps(check_json(failing)), encoding="utf-8")
                judged = score.read_check(path)["per_check"]
                mine = report.check_counts(check_json(failing))
                self.assertEqual({key: {k: mine[key][k] for k in ("passed", "total", "applicable")} for key in mine}, judged)
        finally:
            shutil.rmtree(scratch, ignore_errors=True)
        counts = report.check_counts(check_json())
        self.assertEqual((counts["E1"]["passed"], counts["E1"]["total"]), (2, 3))
        self.assertEqual(counts["E2"]["applicable"], False)               # "applicable": false -> its items do not count
        self.assertEqual((counts["E4"]["passed"], counts["E4"]["total"]), (1, 2))        # "pass": null is a failure
        self.assertEqual(counts["E12"]["applicable"], False)              # a check without an item does not apply

    def test_every_failed_item_is_listed_with_its_numbers(self):
        failed = report.failed_items(check_json())
        self.assertEqual([(item["check"], item["item"]) for item in failed],
                         [("E1", "/SPI3_MISO"), ("E4", "C101 - U101.11")])
        self.assertEqual((failed[0]["value"], failed[0]["limit"], failed[0]["unit"], failed[0]["note"]),
                         (5.5, 3.13, "mm", "In4"))
        self.assertIsNone(failed[1]["value"])                             # not measurable: fails, value missing
        self.assertEqual(report.failed_items(check_json(failing=False))[0]["check"], "E4")
        self.assertEqual(report.failed_items(None), [])

    def test_two_check_files_with_the_same_items_and_results_have_the_same_digest(self):
        first, second = check_json(), check_json()
        second["generated"], second["board"] = "later", "another path"
        self.assertEqual(report.check_digest(first), report.check_digest(second))
        self.assertNotEqual(report.check_digest(first), report.check_digest(check_json(failing=False)))
        self.assertEqual(report.check_digest(None), "")


class BaselineReport(unittest.TestCase):
    def entries(self):
        a_route, a_place = manifest_row("alpha", "route"), manifest_row("alpha", "place")
        b_route = manifest_row("beta", "route", human_has_routing=False, inherent_errors={"courtyards_overlap": 4})
        return [{"row": a_route, "score": score_json(a_route, 83.2, check=True), "check": check_json()},
                {"row": b_route, "score": score_json(b_route, 15.0, routed_pct=0.0, unconnected=10, vias=0, track_mm=0.0,
                                                     drc_errors_not_scored={"lib_footprint_mismatch": 3}), "check": None},
                {"row": a_place, "score": score_json(a_place, 80.7, check=True, drc_errors=1,
                                                     drc_errors_by_type={"clearance": 1}), "check": check_json()}]

    def test_the_report_has_every_row_every_number_and_every_failed_item(self):
        text = report.baseline_report(self.entries(), notes={"alpha": "a board of the owner"},
                                      generated="2026-12-01T06:00:00+05:30")
        self.assertTrue(tables_are_regular(text))
        self.assertIn("Rows: 3 (2 `route`, 1 `place`) of 2 boards; with `score.json`: 3; with `check.json`: 2.", text)
        self.assertIn("**59.633**", text)                                 # (83.2 + 15.0 + 80.7) / 3
        self.assertIn("Over the 2 rows whose original is routed: 81.950", text)
        self.assertIn("No engineering checks yet** for 1 boards", text)
        self.assertIn("| `beta.route` | 1 | 2 | 0 | 10 | 0 | 0 | 0 | - | - | 15 |", text)
        self.assertIn("| `alpha.route` | 1 | 2 | 100 | 0 | 0 | 46 | 971.5 | 3/4 | 87.5 | 83.2 |", text)
        self.assertIn("### alpha - a board of the owner", text)
        self.assertIn("**the original has no routing**", text)            # beta
        self.assertIn("| - inherent errors of the benchmark input | courtyards_overlap 4 |", text)
        self.assertIn("| - errors of types that are not scored | lib_footprint_mismatch 3 |", text)
        self.assertIn("| - by type | - | clearance 1 |", text)            # alpha: route, place
        self.assertIn("Engineering checks of `alpha.route`, `alpha.place` (the same items and results for these rows):", text)
        self.assertIn("| E1 | ground under fast nets | 10 | yes | 3 | 2 | 1 |", text)
        self.assertIn("| E2 | fast nets on layers without a reference | 8 | yes | not applicable | - | - |", text)
        self.assertIn("Failed items (2):", text)
        self.assertIn("| E1 | /SPI3_MISO | 5.5 | 3.13 | mm | In4 |", text)
        self.assertIn("| E4 | C101 - U101.11 | - | 1 | mm | not routed |", text)
        self.assertIn("Engineering checks of `beta.route`: **not judged** - no `check.json`.", text)
        self.assertIn("| E1 | Ground under fast nets | 10 | yes | 1 | 3 | 1 | alpha 1 |", text)      # section 3: one per board
        self.assertIn("| alpha | abababababababab | cdcdcdcdcdcdcdcd |", text)                          # section 5
        self.assertEqual(text.count("\n## "), 7)
        self.assertIn("## 7. The human originals judged by the hard-rule gate, as a run from their route input", text)
        self.assertIn("Not judged yet. `python bench/run_benchmark.py human-gate`", text)       # no gate.json anywhere
        self.assertIn("| Hard rules broken, judged as a run from the route input (section 7; not scored) | "
                      "- (not judged as a run) | - (not judged as a run) |", text)

    def test_a_cell_with_a_bar_does_not_break_a_table(self):
        check = check_json(failing=False)
        check["checks"][2]["items"][1]["pass"] = False                    # the item "C102 | U101.19"
        row = manifest_row("alpha", "route")
        text = report.baseline_report([{"row": row, "score": score_json(row, check=True), "check": check}])
        self.assertIn("C102 \\| U101.19", text)
        self.assertTrue(tables_are_regular(text))

    def test_rows_that_differ_are_reported_one_by_one_and_a_missing_score_is_said(self):
        entries = self.entries()
        entries[2]["check"] = check_json(failing=False)
        entries[1]["score"] = None
        text = report.baseline_report(entries, findings="- the notes say 0 errors, KiCad says 1", others="judged elsewhere")
        self.assertIn("Engineering checks of `alpha.route`:", text)
        self.assertIn("Engineering checks of `alpha.place`:", text)
        self.assertIn("| `beta.route` | 1 | 2 | - | - | - | - | - | - | - | NOT JUDGED |", text)
        self.assertIn("with `score.json`: 2", text)
        self.assertIn("- the notes say 0 errors, KiCad says 1", text)
        self.assertIn("judged elsewhere", text)
        self.assertTrue(tables_are_regular(text))

    def test_a_check_json_of_an_incomplete_checker_is_said_to_be_one(self):
        entries = self.entries()
        self.assertEqual(report.incomplete(entries[0]["check"]), [])     # it does not say: taken as complete
        self.assertNotIn("incomplete checker", report.baseline_report(entries))
        for entry in (entries[0], entries[2]):
            entry["check"] = dict(entry["check"], complete=False, checks_missing=["E10", "E8", "E9"])
        self.assertEqual(report.incomplete(entries[0]["check"]), ["E8", "E9", "E10"])
        self.assertEqual(report.incomplete(dict(check_json(), complete=True, checks_missing=[])), [])
        text = report.baseline_report(entries)
        self.assertIn("**Judged by an incomplete checker**: the `check.json` of 2 rows says `\"complete\": false` "
                      "(checks not yet in the checker: E8, E9, E10)", text)
        self.assertIn("**The checker was not complete when this was judged** - missing: E8, E9, E10.", text)

    def test_the_stored_baseline_gives_a_report_whose_total_is_the_mean_of_its_scores(self):
        entries = report.load_baseline()
        self.assertEqual(len(entries), 39)
        scored = [entry for entry in entries if entry["score"]]
        if len(scored) != 39:
            self.skipTest("results/baseline is being rebuilt")
        text = report.baseline_report(entries)
        self.assertTrue(tables_are_regular(text))
        mean = sum(entry["score"]["score"] for entry in scored) / 39
        self.assertIn(f"**{mean:.3f}**", text)
        self.assertEqual(text.count("\n### "), 21)                        # one section per board
        for entry in entries:
            self.assertIn(f"`{entry['row']['id']}`", text)


class HumanAsARun(unittest.TestCase):
    """Section 7: gate.json - the verdict of the hard-rule gate on a human original judged as a run (K-210, N-023d)."""

    BROKEN = {"ok": False, "broken": ["HR-OUT-03", "HR-SI-08"], "rules_applicable": 16, "inherited_total": 11,
              "not_judged": [{"rule": "HR-SI-04", "findings": None, "detail": "the fill could not be read"}],
              "breaks": [{"rule": "HR-OUT-03", "findings": 1, "detail": "starved_thermal 0 -> 1"},
                         {"rule": "HR-SI-08", "findings": 2, "detail": "region +12V @ In1.Cu | 37 track(s) " + "x" * 600}],
              "hard_rules": [{"id": "HR-SI-08", "status": "fail", "detail": "2 finding(s)"}],
              "changes": {"tracks": 608, "vias": 246}, "vias_through_zones": {"region +12V @ In1.Cu": 76,
                                                                               "region +3V3 @ In1.Cu": 20},
              "literal_rule": {"vias": 114, "tracks": 38, "areas_changed": 3,
                               "by_region": {"+12V @ In1.Cu": {"vias": 76, "tracks": 38},
                                             "+3V3 @ In1.Cu": {"vias": 20, "tracks": 0}},
                               "area_changed": ["+12V @ In1.Cu"], "would_refuse": True},
              "zone_cuts": {"zones_compared": 3, "cut": 1, "tolerance_mm2": 0.1},
              "region_necks": {"nets_judged": 3, "below_width": 2, "broken": 0},
              "ground_planes": {"plane_layers": ["In2.Cu"], "kept": ["In2.Cu"], "lost": []},
              "time": "2026-12-01T15:28:10+05:30"}
    CLEAN = {"ok": True, "broken": [], "rules_applicable": 9, "inherited_total": 0, "not_judged": [], "breaks": [],
             "hard_rules": [{"id": "HR-SI-08", "status": "not_applicable", "detail": ""}],
             "changes": {"tracks": 12, "vias": 0}, "vias_through_zones": {}, "literal_rule": None, "zone_cuts": None,
             "region_necks": None, "ground_planes": None, "time": "2026-12-01T15:27:00+05:30"}

    def entries(self):
        a_route, a_place = manifest_row("alpha", "route"), manifest_row("alpha", "place")
        b_route, c_route = manifest_row("beta", "route"), manifest_row("gamma", "route")
        return [{"row": a_route, "score": score_json(a_route), "check": None, "gate": self.BROKEN},
                {"row": b_route, "score": score_json(b_route), "check": None, "gate": self.CLEAN},
                {"row": a_place, "score": score_json(a_place), "check": None, "gate": dict(self.BROKEN, row="alpha.place")},
                {"row": c_route, "score": score_json(c_route), "check": None, "gate": None}]

    def test_one_line_per_board_with_what_the_gate_said(self):
        text = "\n".join(report.baseline_gate_section(self.entries()))
        self.assertTrue(tables_are_regular(text))
        self.assertIn("- Judged: 2 of 3 boards (not judged: gamma). The gate passes 1: beta.", text)
        self.assertIn("| alpha | NOT OK | HR-OUT-03, HR-SI-08 | 16 | HR-SI-04 | 11 | 608 / 246 | fail | 96 | 1 of 3 | 0 | "
                      "none | 2026-12-01T15:28 |", text)
        self.assertIn("| beta | ok | - | 9 | - | 0 | 12 / 0 | not_applicable | - | - | - | - | 2026-12-01T15:27 |", text)
        self.assertEqual(text.count("| alpha | NOT OK"), 1)               # the place row has the same verdict: one line
        self.assertIn("| alpha | HR-OUT-03 | 1 | starved_thermal 0 -> 1 |", text)
        self.assertIn("region +12V @ In1.Cu \\| 37 track(s)", text)       # a bar in the gate's text does not break the table
        cut = next(line for line in text.splitlines() if line.startswith("| alpha | HR-SI-08 |"))
        self.assertLess(len(cut), 480)                                    # a long text is cut at 420 characters

    def test_the_literal_rule_stands_once_and_only_where_the_gate_reported_it(self):
        text = "\n".join(report.baseline_gate_section(self.entries()))
        self.assertEqual(text.count("The literal rule, once, for comparison"), 1)
        self.assertIn("| alpha | 114 | 38 | +12V @ In1.Cu 76 vias + 38 tracks; +3V3 @ In1.Cu 20 vias | 3 | yes |", text)
        self.assertNotIn("| beta | - | - |", text)                        # beta's gate reported no literal numbers
        older = [dict(entry, gate=self.CLEAN if entry["gate"] else None) for entry in self.entries()]
        self.assertIn("did not report the literal-rule numbers", "\n".join(report.baseline_gate_section(older)))

    def test_the_cell_of_a_row_names_the_broken_rules(self):
        self.assertEqual(report.gate_word(None), "- (not judged as a run)")
        self.assertEqual(report.gate_word(self.CLEAN), "none")
        self.assertEqual(report.gate_word(self.BROKEN), "HR-OUT-03, HR-SI-08; not judged: HR-SI-04")
        self.assertEqual(report.gate_word({"ok": False, "broken": []}), "gate not ok, no rule named")
        text = report.baseline_report(self.entries())
        self.assertIn("| Hard rules broken, judged as a run from the route input (section 7; not scored) | "
                      "HR-OUT-03, HR-SI-08; not judged: HR-SI-04 | HR-OUT-03, HR-SI-08; not judged: HR-SI-04 |", text)
        self.assertTrue(tables_are_regular(text))

    def test_the_verdict_is_read_from_the_file_beside_the_reference(self):
        folder = ROOT / "tmp" / "checker-b" / f"batch_{uuid.uuid4().hex[:8]}"
        try:
            row = manifest_row("alpha", "route")
            (folder / row["id"]).mkdir(parents=True)
            (folder / row["id"] / "gate.json").write_text(json.dumps(self.CLEAN), encoding="utf-8")
            entry = report.load_baseline(folder, rows=[row])[0]
            self.assertEqual((entry["gate"]["ok"], entry["score"], entry["check"]), (True, None, None))
        finally:
            shutil.rmtree(folder, ignore_errors=True)


class RunTables(unittest.TestCase):
    def summary(self, label, scores) -> dict:
        rows = []
        for row_id, values in scores.items():
            base = {"row": row_id, "board": row_id.split(".")[0], "stage": row_id.split(".")[1], "tier": 1,
                    "human": {"score": 70.0, "routed_pct": 100.0, "drc_errors": 0, "vias": 40, "eng_score": None}}
            if values is None:
                base.update({"score": 0.0, "missing": True, "routed_pct": None, "unconnected": None, "drc_errors": None,
                             "vias": None, "eng_score": None, "critical": "-", "time_s": None, "invalid": ["no result"],
                             "human": None})
            else:
                base.update({"score": values[0], "missing": False, "routed_pct": values[1], "placed_pct": 100.0,
                             "unconnected": values[2], "drc_errors": values[3], "vias": 50, "eng_score": 80.0,
                             "critical": "4/5", "time_s": values[4], "invalid": [], "hard_rule_breaks": 0,
                             "over_time": values[4] > 600})
            rows.append(base)
        return {"label": label, "time": "2026-12-02T10:00:00+05:30", "note": "jobs 3", "rows": rows}

    ROWS = ("a.route", "b.route", "c.route")

    def test_a_run_is_shown_beside_the_human_numbers(self):
        summary = self.summary("own", {"a.route": (88.0, 100.0, 0, 0, 120.0), "b.route": (41.0, 80.0, 12, 3, 700.0),
                                       "c.route": None})
        text = report.run_table(summary, title="Run X", limits={"a.route": 600, "b.route": 600, "c.route": 600},
                                reasons={"c.route": "exit code 4, no board"})
        self.assertTrue(tables_are_regular(text))
        self.assertIn("## Run X", text)
        self.assertIn("Rows shown: 3; with a result: 2; 100 % routed, 0 DRC errors, valid and inside the time limit: 1.", text)
        self.assertIn("Mean score of these rows: **43.000** (human 70.000 over the 2 rows", text)   # (88 + 41 + 0) / 3
        self.assertIn("| `a.route` | 100 (100) | - | 0 | 0 (0) | 50 (40) | 80 (-) | 4/5 | 120 | 600 | 88 (70) |  |", text)
        self.assertIn("over the time limit", text)
        self.assertIn("NO RESULT (exit code 4, no board)", text)
        only = report.run_table(summary, rows=["a.route"])
        self.assertIn("Rows shown: 1;", only)
        self.assertNotIn("b.route", only)

    def test_the_default_backend_follows_from_the_numbers(self):
        own = self.summary("own", {"a.route": (90.0, 100.0, 0, 0, 100.0), "b.route": (60.0, 90.0, 5, 0, 300.0),
                                   "c.route": (30.0, 50.0, 20, 4, 600.0)})
        free = self.summary("freerouting", {"a.route": (92.0, 100.0, 0, 0, 50.0), "b.route": (88.0, 100.0, 0, 1, 200.0),
                                            "c.route": None})
        stats = report.backend_stats({"own": own, "freerouting": free}, self.ROWS)
        self.assertEqual((stats["own"]["mean_score"], stats["freerouting"]["mean_score"]), (60.0, 60.0))   # no result = 0
        self.assertEqual((stats["freerouting"]["with_result"], stats["freerouting"]["routed_100"]), (2, 2))
        self.assertEqual((stats["own"]["drc_errors"], stats["freerouting"]["drc_errors"]), (4, 1))
        # equal mean scores: the rows that count for the stage limit decide, then DRC errors, then time
        chosen, why = report.recommend(report.backend_stats({"own": own, "freerouting": free}, self.ROWS,
                                                            {"own": ["a.route"], "freerouting": []}))
        self.assertEqual(chosen, "own")
        self.assertIn("within 0.5 points", why)
        chosen, _why = report.recommend(stats)                            # nothing counted: fewer DRC errors
        self.assertEqual(chosen, "freerouting")
        # a clear lead in mean score decides alone
        better = self.summary("own", {"a.route": (90.0, 100.0, 0, 0, 100.0), "b.route": (80.0, 100.0, 0, 9, 300.0),
                                      "c.route": (40.0, 60.0, 20, 9, 600.0)})
        chosen, why = report.recommend(report.backend_stats({"own": better, "freerouting": free}, self.ROWS))
        self.assertEqual(chosen, "own")
        self.assertIn("highest mean score over the 3 rows: 70.000 (next: 60.000)", why)
        self.assertEqual(report.recommend({}), (None, "no backend was run"))

    def test_the_backend_table_has_every_row_every_backend_and_the_recommendation(self):
        own = self.summary("own", {"a.route": (90.0, 100.0, 0, 0, 100.0), "b.route": (60.0, 90.0, 5, 0, 300.0),
                                   "c.route": (30.0, 50.0, 20, 4, 600.0)})
        free = self.summary("freerouting", {"a.route": (92.0, 100.0, 0, 0, 50.0), "b.route": (88.0, 100.0, 0, 1, 200.0),
                                            "c.route": None})
        text = report.backend_table({"own": own, "freerouting": free}, self.ROWS,
                                    {"own": ["a.route"], "freerouting": ["a.route"]}, title="Router benchmark")
        self.assertTrue(tables_are_regular(text))
        self.assertIn("| `c.route` | 100 / 0 / 40 / - / 70 | 50 / 20 / 4 / 50 / 80 / 600 / 30 | NO RESULT |", text)
        self.assertIn("| Mean score over the rows (no result = 0) | **60.000** | **60.000** |", text)
        self.assertIn("| Rows that count for the stage limit (bench/score.py acceptance) | 1 | 1 |", text)
        self.assertIn("| Rows where it has the highest score of the columns (a tie counts for each) | 1 | 2 |", text)
        self.assertIn("**Recommended default backend: freerouting**", text)       # equal score and count: 1 DRC error < 4
        self.assertIn("Rule of the recommendation (fixed before the runs)", text)
        # a tie counts for each of the backends that share the highest score; a row nobody has a result for counts for none
        tie = self.summary("tie", {"a.route": (92.0, 100.0, 0, 0, 50.0), "b.route": (10.0, 20.0, 80, 0, 200.0), "c.route": None})
        stats = report.backend_stats({"own": own, "freerouting": free, "tie": tie}, list(self.ROWS) + ["d.route"])
        self.assertEqual([stats[name]["highest"] for name in ("own", "freerouting", "tie")], [1, 2, 1])

    def test_a_backend_that_handed_out_a_result_with_a_broken_hard_rule_is_not_the_default(self):
        # the coordinator's ruling D-190 (K-301, run 2): hard rules come before scores; the score is not adjusted
        own = self.summary("own", {"a.route": (90.0, 100.0, 0, 0, 100.0), "b.route": (60.0, 90.0, 5, 0, 300.0),
                                   "c.route": (30.0, 50.0, 20, 4, 600.0)})
        best = self.summary("best", {"a.route": (92.0, 100.0, 0, 0, 50.0), "b.route": (64.0, 100.0, 0, 1, 200.0),
                                     "c.route": (27.0, 50.0, 20, 0, 590.0)})
        best["rows"][1]["hard_rule_breaks"] = 1
        best["rows"][2]["hard_rule_breaks"] = 2
        runs = {"own": own, "best": best}
        stats = report.backend_stats(runs, self.ROWS)
        self.assertEqual((stats["own"]["refused"], stats["best"]["refused"]), ([], ["b.route", "c.route"]))
        self.assertEqual(report.recommend(stats)[0], "best")            # the rule alone: 61.0 against 60.0
        chosen, sentence = report.recommend_default(stats)
        self.assertEqual(chosen, "own")
        self.assertIn("**Recommended default backend: own.** By the rule fixed before the runs the first is `best`", sentence)
        self.assertIn("`best` handed out 2 results that the judge of the benchmark refuses for a hard rule "
                      "(`b.route`, `c.route`)", sentence)
        self.assertIn("coordinator's ruling D-190", sentence)
        self.assertIn("Among the backends without such a result: `own` - highest mean score over the 3 rows: 60.000 "
                      "(the only backend without such a result).", sentence)
        refused = {"best": {"b.route": [{"rule": "HR-SI-06", "detail": "4 new track(s) under a crystal: X3", "engine_ok": True}],
                            "c.route": [{"rule": "HR-SI-01", "detail": "no ground plane", "engine_ok": False},
                                        {"rule": "HR-PWR-01", "detail": "a neck", "engine_ok": False}]}}
        text = report.backend_table(runs, self.ROWS, refused=refused)
        self.assertTrue(tables_are_regular(text))
        self.assertIn("100 / 0 / 1 / 50 / 80 / 200 / 64 **REFUSED BY A HARD RULE (HR-SI-06)** |", text)
        self.assertIn("**REFUSED BY A HARD RULE (HR-SI-01, HR-PWR-01)** |", text)
        self.assertIn("| Results the judge refuses for a hard rule | 0 | 2 |", text)
        self.assertIn("| Hard-rule breaks, summed | 0 | 3 |", text)
        self.assertIn("| Mean score over the rows (no result = 0) | **60.000** | **61.000** |", text)   # not adjusted
        self.assertIn("**Refused by a hard rule.**", text)
        self.assertIn("- `best` `b.route` - HR-SI-06: 4 new track(s) under a crystal: X3 (the engine's own last gate call "
                      "had accepted this board).", text)
        self.assertIn("- `best` `c.route` - HR-SI-01: no ground plane; HR-PWR-01: a neck.", text)
        self.assertIn("**Recommended default backend: own.**", text)
        self.assertIn("Added by the coordinator's ruling D-190", text)
        # without the names of the rules the row is marked all the same
        text = report.backend_table(runs, self.ROWS)
        self.assertIn("**REFUSED BY A HARD RULE (1 broken)**", text)
        self.assertIn("- `best` `c.route`: 2 hard rule(s) broken (the check.json of the row names them).", text)
        # every backend with such a result: no default
        own["rows"][0]["hard_rule_breaks"] = 1
        chosen, sentence = report.recommend_default(report.backend_stats(runs, self.ROWS))
        self.assertIsNone(chosen)
        self.assertIn("**Recommended default backend: none** - every backend handed out a result", sentence)
        # a first backend without such a result: the sentence as before
        chosen, sentence = report.recommend_default(report.backend_stats({"own": self.summary("own", {
            "a.route": (90.0, 100.0, 0, 0, 100.0)})}, ["a.route"]))
        self.assertEqual((chosen, sentence.startswith("**Recommended default backend: own** - highest mean score")),
                         ("own", True))
        self.assertEqual(report.recommend_default({})[0], None)


class ListsAtTheirCap(unittest.TestCase):
    """KiCad's DRC lists are cut off (ACCEPTANCE_NOTES N-018): 499 unconnected items, 199 errors of a type."""

    summary = RunTables.summary
    ROWS = RunTables.ROWS
    VIDEO = {"unconnected_full": True, "open_true": 1345, "errors_at_cap": []}
    WIDTHS = {"unconnected_full": False, "open_true": None, "errors_at_cap": ["track_width"]}

    def test_a_run_table_marks_the_rows_at_a_cap(self):
        summary = self.summary("own", {"a.route": (15.0, 0.0, 499, 0, 500.0), "b.route": (41.0, 80.0, 12, 204, 300.0),
                                       "c.route": (88.0, 100.0, 0, 0, 100.0)})
        summary["run"] = {"caps": {"a.route": self.VIDEO, "b.route": self.WIDTHS}}
        text = report.run_table(summary)
        self.assertTrue(tables_are_regular(text))
        self.assertIn("| `a.route` | 0 (100) | - | at least 499 (KiCad's connectivity: 1345, not scored) | 0 (0) |", text)
        self.assertIn("| `b.route` | 80 (100) | - | 12 | at least 204 (0) |", text)
        self.assertIn("| `c.route` | 100 (100) | - | 0 | 0 (0) |", text)
        self.assertIn("ACCEPTANCE_NOTES N-018", text)
        self.assertIn("`a.route`: the list of unconnected items is full; KiCad's connectivity counts 1345", text)
        self.assertIn("`b.route`: error types at their cap: track_width", text)
        shown = report.run_table(summary, rows=["c.route"])               # the note names only rows that are shown
        self.assertNotIn("N-018", shown)

    def test_a_summary_without_the_runners_note_is_marked_by_its_count(self):
        summary = self.summary("own", {"a.route": (15.0, 0.0, 499, 0, 500.0), "c.route": (88.0, 100.0, 0, 0, 100.0)})
        text = report.run_table(summary)
        self.assertIn("| `a.route` | 0 (100) | - | at least 499 (the list is full) | 0 (0) |", text)
        self.assertIn("KiCad's connectivity was not asked", text)

    def test_the_backend_table_marks_them_per_backend(self):
        own = self.summary("own", {"a.route": (15.0, 0.0, 499, 0, 500.0), "b.route": (60.0, 90.0, 5, 0, 300.0),
                                   "c.route": (30.0, 50.0, 20, 4, 600.0)})
        free = self.summary("freerouting", {"a.route": (40.0, 30.0, 350, 199, 550.0), "b.route": (88.0, 100.0, 0, 1, 200.0),
                                            "c.route": None})
        own["run"] = {"caps": {"a.route": self.VIDEO}}
        text = report.backend_table({"own": own, "freerouting": free}, self.ROWS,
                                    caps=None)
        self.assertTrue(tables_are_regular(text))
        self.assertIn("0 / at least 499 (KiCad's connectivity: 1345, not scored) / 0 / 50 / 80 / 500 / 15", text)
        self.assertIn("`own a.route`: the list of unconnected items is full; KiCad's connectivity counts 1345", text)
        text = report.backend_table({"own": own, "freerouting": free}, self.ROWS,
                                    caps={"own": {"a.route": self.VIDEO}, "freerouting": {"a.route": self.WIDTHS}})
        self.assertIn("30 / 350 / at least 199 / 50 / 80 / 550 / 40", text)
        self.assertIn("`freerouting a.route`: error types at their cap: track_width", text)

    def test_a_row_that_divides_by_a_list_at_its_cap_is_said_with_the_count_of_the_input(self):
        # connections_total of the manifest is KiCad's list on the unrouted input: 499 of the 1345 of a.route
        own = self.summary("own", {"a.route": (30.5, 3.01, 484, 0, 3561.0), "b.route": (60.0, 90.0, 5, 0, 300.0),
                                   "c.route": (30.0, 50.0, 20, 4, 600.0)})
        free = self.summary("freerouting", {"a.route": (15.0, 0.0, 499, 0, 588.0), "b.route": (88.0, 100.0, 0, 1, 200.0),
                                            "c.route": None})
        best = self.summary("best", {"a.route": None, "b.route": (88.0, 100.0, 0, 1, 200.0), "c.route": None})
        runs = {"own": own, "freerouting": free, "best": best}
        totals = {"a.route": 499, "b.route": 496, "c.route": 20}
        text = report.backend_table(runs, self.ROWS, totals=totals, input_opens={"a.route": {"open": 1345}},
                                    caps={"freerouting": {"a.route": dict(self.VIDEO, open_true=1012)}})
        self.assertTrue(tables_are_regular(text))
        self.assertIn("**`a.route`: the routed % of this row reads too low in every column.**", text)
        self.assertIn("(`connections_total` of the manifest: 499), and that list is cut off at 499", text)
        self.assertIn("KiCad's own connectivity counts 1345 missing connections on that input", text)
        self.assertIn("`own` 484 open, 861 of 1345 closed (64.01 % against 3.01 % in the table)", text)
        self.assertIn("`freerouting` 1012 open, 333 of 1345 closed (24.76 % against 0 % in the table)", text)
        self.assertIn("`best` no result", text)
        self.assertIn("NOT scored", text)
        self.assertNotIn("`b.route`: the routed %", text)               # 496 is a whole list
        # a result at the cap whose board was not counted: no number is made up
        text = report.backend_table(runs, self.ROWS, totals=totals, input_opens={"a.route": {"open": 1345}})
        self.assertIn("`freerouting` at least 499 open (the list of the result is full and its board was not counted)",
                      text)
        # the input was not counted: the row is still named
        text = report.backend_table(runs, self.ROWS, totals=totals)
        self.assertIn("**`a.route`: the routed % of this row reads too low in every column.**", text)
        self.assertIn("was not counted (`python -m pcbx.checker.batch input-opens`)", text)
        # without the totals of the manifest the table is as before
        self.assertNotIn("reads too low in every column", report.backend_table(runs, self.ROWS))


class RouterBenchmark(unittest.TestCase):
    """results/router_benchmark.md (task K-301): the full runs per backend, the external backends alone with their
    K-300 numbers, and the rows of one run that were measured twice."""

    summary = RunTables.summary
    ROWS = RunTables.ROWS
    LIMITS = {"a.route": 600, "b.route": 1800, "c.route": 600}

    @staticmethod
    def info(run_id, backend, engine="e" * 64, judge="f" * 64, **more) -> dict:
        prints = {"engine": {"sha256": engine, "files": 289}, "judge": {"sha256": judge, "files": 15},
                  "knowledge": {"sha256": "a1" * 32, "files": 73}, "judge_inputs": {"sha256": "b2" * 32, "files": 134}}
        data = {"run_id": run_id, "backend": backend, "jobs": 3, "started": "2026-12-02T01:30:00+05:30",
                "finished": "2026-12-02T03:10:00+05:30", "seconds": 6000.0, "baseline": "7ea3588632a9",
                "rows": list(RouterBenchmark.ROWS), "fingerprint_start": prints, "fingerprint_end": prints,
                "memory": {"free_min_mb": 2890.4, "rows_ended": []}, "parts_changed": [], "tree_moved_on": [],
                "input_touched": [],
                "records": {"a.route": {"row": "a.route", "scored": True, "ended_at_limit": False, "peak_memory_mb": 412.6,
                                        "peak_memory_step": "route (pcbx)"},
                            "b.route": {"row": "b.route", "scored": True, "ended_at_limit": True, "peak_memory_mb": 1890.2,
                                        "peak_memory_step": "check (pcbx)"},
                            "c.route": {"row": "c.route", "scored": False, "ended_at_limit": False, "peak_memory_mb": None}}}
        data.update(more)
        return data

    def runs(self) -> dict:
        own = self.summary("own", {"a.route": (90.0, 100.0, 0, 0, 100.0), "b.route": (60.0, 90.0, 5, 0, 300.0),
                                   "c.route": (30.0, 50.0, 20, 4, 600.0)})
        best = self.summary("best", {"a.route": (92.0, 100.0, 0, 0, 50.0), "b.route": (88.0, 100.0, 0, 1, 200.0),
                                     "c.route": None})
        return {"own": {"summary": own, "info": self.info("route_own", "own")},
                "best": {"summary": best, "info": self.info("route_best", "best")}}

    def test_the_state_of_every_run_is_taken_from_its_run_json(self):
        moved = self.info("route_best", "best", engine="9" * 64, parts_changed=["engine"], tree_moved_on=["judge"],
                          input_touched=["b.route"], memory={"free_min_mb": 900.0, "rows_ended": ["b.route"]})
        text = "\n".join(report.run_states({"own": self.info("route_own", "own"), "best": moved}))
        self.assertTrue(tables_are_regular(text))
        self.assertIn("| Run folder | `results/runs/route_own` | `results/runs/route_best` |", text)
        self.assertIn("| Engine (the snapshot the run used) | `eeeeeeeeeeee` | `999999999999` |", text)
        self.assertIn("| Wall time min | 100 | 100 |", text)
        self.assertIn("| Rows with a score | 2 of 3 | 2 of 3 |", text)
        self.assertIn("| Rows the runner ended at limit + 60 s | 1 of 3 | 1 of 3 |", text)
        self.assertIn("| Highest memory of one row MB | 1890 (`b.route`, check (pcbx)) |", text)
        self.assertIn("| Least free memory of the PC MB | 2890 | 900 |", text)
        self.assertIn("| Rows ended for memory | none | `b.route` |", text)
        line = [line for line in text.splitlines() if line.startswith("| Changed while the run was going")][0]
        self.assertIn("| nothing |", line)
        self.assertIn("NOT ONE STATE: engine changed", line)
        self.assertIn("1 rows touched their input folder (HR-OUT-01): b.route", line)
        self.assertIn("the working tree moved on beside the snapshot (judge) - the run did not see it", line)
        unfinished = self.info("route_x", "own", finished=None)
        self.assertIn("NOT FINISHED", "\n".join(report.run_states({"own": unfinished})))

    def test_rows_measured_twice_show_both_results_and_second_minus_first(self):
        first = self.summary("best", {"a.route": (92.0, 100.0, 0, 0, 50.0), "b.route": (88.0, 96.0, 4, 1, 1200.0),
                                      "c.route": None})
        second = self.summary("best", {"a.route": (92.0, 100.0, 0, 0, 58.0), "b.route": (85.5, 93.5, 7, 0, 1260.0),
                                       "c.route": None})
        text = "\n".join(report.run_to_run(first, second, self.ROWS, self.LIMITS))
        self.assertTrue(tables_are_regular(text))
        self.assertIn("| `a.route` | 600 | 100 / 0 / 0 / 50 / 80 / 50 / 92 | 100 / 0 / 0 / 50 / 80 / 58 / 92 | "
                      "0 / 0 / 0 / 0 / 0 / +8 / 0 |", text)
        self.assertIn("| `b.route` | 1800 | 96 / 4 / 1 / 50 / 80 / 1200 / 88 | 93.5 / 7 / 0 / 50 / 80 / 1260 / 85.5 | "
                      "-2.5 / +3 / -1 / 0 / 0 / +60 / -2.5 |", text)
        self.assertIn("| `c.route` | 600 | NO RESULT | NO RESULT | not comparable |", text)
        self.assertIn("Largest difference between the two runs over the 2 rows that have a result in both: routed % "
                      "-2.5 (`b.route`); unconnected +3 (`b.route`); DRC -1 (`b.route`); time s +60 (`b.route`); "
                      "S -2.5 (`b.route`).", text)
        same = "\n".join(report.run_to_run(first, first, ["a.route"]))
        self.assertIn("none - every number is the same", same)

    def external(self) -> dict:
        def entry(row_id, routed, unconnected, errors, vias, seconds, missing=False):
            if missing:
                return {"row": row_id, "missing": True, "score": 0.0, "time_s": seconds}
            return {"row": row_id, "missing": False, "routed_pct": routed, "unconnected": unconnected,
                    "drc_errors": errors, "vias": vias, "time_s": seconds, "score": 50.0, "invalid": []}
        return {"names": ["fastroute", "freerouting"],
                "rows": list(self.ROWS),
                "adopted": {"fastroute": {"a.route": entry("a.route", 100.0, 0, 0, 2, 7.0),
                                          "b.route": entry("b.route", 40.0, 499, 3, 11, 500.0),
                                          "c.route": entry("c.route", None, None, None, None, 60.0, missing=True)},
                            "freerouting": {"a.route": entry("a.route", 100.0, 0, 0, 3, 11.0),
                                            "b.route": entry("b.route", 90.0, 12, 0, 31, 480.0)}},
                "caps": {"fastroute b.route": {"unconnected_full": True, "open_true": 640, "errors_at_cap": []}},
                "info": {"run_id": "external_first", "started": "2026-12-01T13:00:00+05:30",
                         "finished": "2026-12-01T14:00:00+05:30",
                         "fingerprint": {"engine": {"sha256": "c3" * 32}}, "backends_fingerprint": {"sha256": "d4" * 32}},
                "later_info": {"run_id": "external_later", "regated_from": "external_first",
                               "started": "2026-12-01T22:12:00+05:30", "finished": "2026-12-01T22:42:00+05:30",
                               "fingerprint": {"engine": {"sha256": "e5" * 32}},
                               "backends_fingerprint": {"sha256": "f6" * 32}},
                "from_later": 3}

    def test_the_external_backends_alone_stand_in_the_order_of_their_mean_routed_share(self):
        text = "\n".join(report.external_section(self.external(), self.ROWS, full_runs=["freerouting"]))
        self.assertTrue(tables_are_regular(text))
        header = text.splitlines()[0]
        self.assertLess(header.index("freerouting alone (full run: section 2)"), header.index("fastroute alone:"))
        self.assertIn("| `a.route` | 100 / 0 / 0 / 3 / 11 | 100 / 0 / 0 / 2 / 7 |", text)
        self.assertIn("| `b.route` | 90 / 12 / 0 / 31 / 480 | 40 / at least 499 (KiCad's connectivity: 640, not scored) "
                      "/ 3 / 11 / 500 |", text)
        self.assertIn("| `c.route` | not run | no board |", text)
        self.assertIn("| Rows with an adopted board | 2 of 3 | 2 of 3 |", text)
        self.assertIn("| Mean routed % over the rows (no board = 0) | 63.33 | 46.67 |", text)      # 190 / 3, 140 / 3
        self.assertIn("| Rows 100 % routed with 0 DRC errors | 1 | 1 |", text)
        self.assertIn("| Unconnected items, summed | 12 | 499 |", text)
        self.assertIn("`fastroute b.route`: the list of unconnected items is full", text)

    def test_the_document_has_the_runs_the_table_the_external_numbers_the_twice_run_rows_and_the_notes(self):
        runs = self.runs()
        again = {"summary": self.summary("best", {"a.route": (91.0, 100.0, 0, 0, 61.0), "b.route": None, "c.route": None}),
                 "info": self.info("route_best_again", "best", rows=["a.route"], jobs=1)}
        text = report.router_benchmark(runs, self.ROWS, limits=self.LIMITS,
                                       counted={"own": ["a.route"], "best": ["a.route", "b.route"]},
                                       external=self.external(), twice={"best": again},
                                       notes="- B-313: not in the snapshot.", load="four other chats, 40 % CPU",
                                       humans={"c.route": {"score": 71.5, "routed_pct": 100.0, "drc_errors": 2,
                                                           "vias": 9, "eng_score": 66.0}})
        self.assertTrue(tables_are_regular(text))
        headings = [line for line in text.splitlines() if line.startswith("#")]
        self.assertEqual(headings, ["# Router benchmark: `pcbx route` per backend on the route rows", "## 1. The runs",
                                    "## 2. Per row and backend",
                                    "## 3. The external backends alone (task K-300) - NOT full runs",
                                    "## 4. Run to run: 1 row of `best` measured twice", "## 5. Notes"])
        self.assertIn("Backends run in full: `own`, `best`.", text)
        self.assertIn("**Load on the PC - every time and every result here was measured under it.** four other chats", text)
        self.assertIn("All runs measured the same engine state and were judged by the same judge.", text)
        self.assertIn("| Row (time limit s) | Human: routed % / DRC / vias / eng / S |", text)
        self.assertIn("| `b.route` (1800) | 100 / 0 / 40 / - / 70 | 90 / 5 / 0 / 50 / 80 / 300 / 60 | "
                      "100 / 0 / 1 / 50 / 80 / 200 / 88 |", text)
        self.assertIn("| `c.route` (600) | 100 / 0 / 40 / - / 70 | 50 / 20 / 4 / 50 / 80 / 600 / 30 | NO RESULT |", text)
        self.assertIn("| Rows that count for the stage limit (bench/score.py acceptance) | 1 | 2 |", text)
        self.assertIn("**Recommended default backend: ", text)
        self.assertIn("Backends WITHOUT a full run: `fastroute`, `freerouting`.", text)
        self.assertIn("3 calls are taken from the later run `external_later`", text)
        self.assertIn("no router ran again", text)
        self.assertIn("from the same engine state and with the same judge", text)
        self.assertIn("| `a.route` | 600 | 100 / 0 / 0 / 50 / 80 / 50 / 92 | 100 / 0 / 0 / 50 / 80 / 61 / 91 | "
                      "0 / 0 / 0 / 0 / 0 / +11 / -1 |", text)
        self.assertTrue(text.rstrip().endswith("- B-313: not in the snapshot."))

    def test_a_run_to_run_section_says_which_rows_their_limit_cut_and_which_of_them_were_measured_once(self):
        first = self.summary("best", {"a.route": (90.0, 100.0, 0, 0, 100.0), "b.route": (60.0, 90.0, 5, 0, 1750.0),
                                      "c.route": (30.0, 50.0, 20, 4, 590.0)})
        second = self.summary("best", {"a.route": (90.0, 100.0, 0, 0, 120.0)})
        lines = report._limit_sentence(first, second, ["a.route"], self.LIMITS, "best")
        self.assertEqual(len(lines), 2)
        self.assertIn("What these rows used of their time limit in the two runs: 17 to 20 %.", lines[0])
        self.assertIn("None of them was cut by its limit: this section shows how far rows that end by themselves repeat.",
                      lines[0])
        self.assertIn("The rows of `best` that their limit did cut - `b.route`, `c.route` - were measured once", lines[0])
        # a row measured twice that its limit cut is named; no other row cut: said as well
        second = self.summary("best", {"b.route": (61.0, 91.0, 4, 0, 1790.0), "c.route": (30.0, 50.0, 20, 4, 600.0)})
        lines = report._limit_sentence(first, second, ["b.route", "c.route"], self.LIMITS, "best")
        self.assertIn("97 to 100 %. Cut by their limit (95 % of it or more): `b.route`, `c.route`.", lines[0])
        self.assertIn("No other row of `best` was cut by its limit.", lines[0])
        self.assertEqual(report._limit_sentence(first, second, ["b.route"], None, "best"), [])
        self.assertEqual(report._limit_sentence(first, {"rows": []}, ["zzz.route"], self.LIMITS, "best"), [])

    def test_the_copper_taken_off_after_a_refusal_is_counted_per_row_and_for_the_rule_asked(self):
        taken = {"own": {"a.route": [],
                         "b.route": [{"round": 1, "items": 251, "nets": ["/GND"], "by": "the nets named", "rules": ["HR-PWR-01"]},
                                     {"round": 2, "items": 460, "nets": ["/GND", "/3V3"], "by": "the nets named",
                                      "rules": ["HR-OUT-02", "HR-PWR-01"]},
                                     {"round": 3, "items": 12, "nets": ["/USB_DP"], "by": "the copper named", "rules": ["HR-SI-02"]}],
                         "c.route": None},
                 "best": {"a.route": [], "b.route": [{"round": 1, "items": 30, "nets": ["/X"], "by": "", "rules": ["HR-SI-08"]}],
                          "c.route": []}}
        text = "\n".join(report.taken_off_section(taken, self.ROWS))
        self.assertTrue(tables_are_regular(text))
        self.assertIn("| `a.route` | 0 | 0 |", text)
        self.assertIn("| `b.route` | 723 in 3 / 711 / 251 (HR-OUT-02, HR-PWR-01, HR-SI-02) | 30 in 1 / 0 / 0 (HR-SI-08) |", text)
        self.assertIn("| `c.route` | no run.json | 0 |", text)
        self.assertIn("| **All rows** | **723 in 3 / 711 / 251** | **30 in 1 / 0 / 0** |", text)
        whole = report.router_benchmark(self.runs(), self.ROWS, taken=taken, notes="- a note")
        headings = [line for line in whole.splitlines() if line.startswith("## ")]
        self.assertEqual(headings[-2:], ["## 3. Copper the route stage took off again after a refusal of the judge",
                                         "## 4. Notes"])
        self.assertIn("723 in 3 / 711 / 251", whole)

    def test_runs_of_different_states_and_a_reference_without_a_result_are_said(self):
        runs = self.runs()
        runs["best"]["info"] = self.info("route_best", "best", engine="9" * 64)
        runs["best"]["summary"]["rows"][2]["human"] = None
        runs["own"]["summary"]["rows"][2] = dict(runs["best"]["summary"]["rows"][2])        # c.route: no result at all
        again = {"summary": runs["best"]["summary"], "info": self.info("route_best_again", "best", judge="1" * 64,
                                                                      rows=["a.route"])}
        text = report.router_benchmark(runs, self.ROWS, twice={"best": again},
                                       humans={"c.route": {"score": 71.5, "routed_pct": 100.0, "drc_errors": 2,
                                                           "vias": 9, "eng_score": 66.0}})
        self.assertIn("**CAUTION: the runs did not all measure the same code** - engine `999999999999`, `eeeeeeeeeeee`", text)
        self.assertIn("| `c.route` | 100 / 2 / 9 / 66 / 71.5 | NO RESULT | NO RESULT |", text)
        self.assertIn("**NOT the same code**: engine `eeeeeeeeeeee` against `999999999999`, judge `111111111111` "
                      "against `ffffffffffff`", text)
        self.assertNotIn("## 3. The external backends", text)
        self.assertNotIn("Notes", text)

    def test_the_external_numbers_are_read_from_the_run_folders_and_a_regated_call_replaces_the_first(self):
        scratch = ROOT / "tmp" / "checker-b" / f"batch_{uuid.uuid4().hex[:8]}"
        try:
            rows = [manifest_row("alpha", "route"), manifest_row("beta", "route")]
            manifest = scratch / "manifest.json"
            manifest.parent.mkdir(parents=True)
            manifest.write_text(json.dumps({"rows": rows}), encoding="utf-8")
            first, later, baseline = scratch / "first", scratch / "later", scratch / "baseline"

            def call(run_dir, backend, row, routed, unconnected, seconds, **record):
                folder = run_dir / backend / row["id"]
                folder.mkdir(parents=True)
                (folder / "row.json").write_text(json.dumps(dict({"backend": backend, "row": row["id"],
                                                                  "seconds": seconds}, **record)), encoding="utf-8")
                (folder / "score.json").write_text(json.dumps(score_json(row, score=40.0, routed_pct=routed,
                                                                         unconnected=unconnected, vias=7)),
                                                   encoding="utf-8")

            described = [{"name": "freerouting", "available": True}, {"name": "ghost", "available": False}]
            for run_dir, more in ((first, {}), (later, {"regated_from": "first"})):
                run_dir.mkdir(parents=True)
                (run_dir / "run.json").write_text(json.dumps(dict({
                    "run_id": run_dir.name, "rows": [row["id"] for row in rows], "backends": described,
                    "run_backends": ["freerouting", "ghost"]}, **more)), encoding="utf-8")
            call(first, "freerouting", rows[0], 60.0, 40, 300.0)
            call(first, "freerouting", rows[1], 80.0, 20, 200.0)
            call(later, "freerouting", rows[0], 90.0, 10, 340.0, regated=True)        # judged again by the later gate
            call(later, "freerouting", rows[1], 10.0, 90, 200.0)                      # merely kept: the first run's stands
            for row in rows:
                (baseline / row["id"]).mkdir(parents=True)
                (baseline / row["id"] / "score.json").write_text(json.dumps(score_json(row, score=80.0)), encoding="utf-8")
            alone = report.external_alone(first, later=later, baseline_dir=baseline, manifest=manifest)
            self.assertEqual((alone["names"], alone["rows"], alone["from_later"]),
                             (["freerouting"], ["alpha.route", "beta.route"], 1))
            adopted = alone["adopted"]["freerouting"]
            self.assertEqual([(adopted[row["id"]]["routed_pct"], adopted[row["id"]]["unconnected"],
                               adopted[row["id"]]["time_s"]) for row in rows], [(90.0, 10, 340.0), (80.0, 20, 200.0)])
            self.assertEqual(alone["later_info"]["regated_from"], "first")
            only = report.external_alone(first, baseline_dir=baseline, manifest=manifest)
            self.assertEqual((only["adopted"]["freerouting"]["alpha.route"]["routed_pct"], only["from_later"]), (60.0, 0))
        finally:
            shutil.rmtree(scratch, ignore_errors=True)

    def test_the_broken_hard_rules_of_a_result_are_read_from_the_files_of_its_row(self):
        scratch = ROOT / "tmp" / "checker-b" / f"batch_{uuid.uuid4().hex[:8]}"
        try:
            row_dir = scratch / "run" / "a.route"
            (row_dir / "out").mkdir(parents=True)
            self.assertEqual(report.broken_rules(row_dir), [])            # no check.json: nothing is made up
            rules = [{"id": "HR-OUT-02", "status": "pass", "detail": "open connections 89 -> 22"},
                     {"id": "HR-SI-06", "status": "fail", "detail": "4 new track(s)\n  under a crystal: X3 " + "x" * 80},
                     {"id": "HR-SI-05", "status": "not_applicable", "detail": "no part placed"}]
            (row_dir / "out" / "check.json").write_text(json.dumps({"hard_rules": rules}), encoding="utf-8")
            found = report.broken_rules(row_dir, detail_limit=40)
            self.assertEqual(found, [{"rule": "HR-SI-06", "detail": "4 new track(s) under a crystal: X3 xxxxx ...",
                                      "engine_ok": None}])                 # run.json is missing: no word of the engine
            (row_dir / "out" / "run.json").write_text(json.dumps({"gate": {"ok": True, "breaks": []}}), encoding="utf-8")
            self.assertEqual([entry["engine_ok"] for entry in report.broken_rules(row_dir)], [True])
            self.assertEqual(len(report.broken_rules(row_dir)[0]["detail"]), 35 + 80)
        finally:
            shutil.rmtree(scratch, ignore_errors=True)


class OtherBoards(unittest.TestCase):
    def setUp(self):
        self.scratch = ROOT / "tmp" / "checker-b" / f"batch_{uuid.uuid4().hex[:8]}"
        self.boards = self.scratch / "boards"
        sibling = self.boards / "h743_fc"
        (sibling / "libs").mkdir(parents=True)
        for name, content in (("H743_FC.kicad_pcb", "(the master board)"), ("H743_FC.kicad_pro", "{sibling rules}"),
                              ("H743_FC.kicad_dru", "(sibling dru)"), ("H743_FC.kicad_sch", "(schematic)"),
                              ("fp-lib-table", "(table)"), ("libs/parts.kicad_sym", "(symbols)")):
            (sibling / name).write_text(content, encoding="utf-8")
        (sibling / "H743_FC-backups").mkdir()
        (sibling / "H743_FC-backups" / "old.zip").write_text("zip", encoding="utf-8")
        bare = self.boards / "h743_fc_checkpoints" / "pre_routing"
        bare.mkdir(parents=True)
        (bare / "H743_FC.kicad_pcb").write_text("(pre routing)", encoding="utf-8")
        ruled = self.boards / "h743_fc_checkpoints" / "routed_61_open"
        ruled.mkdir(parents=True)
        (ruled / "old_name.kicad_pcb").write_text("(61 open)", encoding="utf-8")
        (ruled / "old_name.kicad_dru").write_text("(the rules of that day)", encoding="utf-8")
        (self.boards / "h743_fc_checkpoints" / "_holdout").mkdir()
        variant = self.boards / "esc_revB"
        variant.mkdir()
        for name in ("esc.kicad_pcb", "esc.kicad_pro", "esc.kicad_sch", "inverter.kicad_sch"):
            (variant / name).write_text(f"(own {name})", encoding="utf-8")

    def tearDown(self):
        shutil.rmtree(self.scratch, ignore_errors=True)

    def test_the_boards_that_are_in_no_row_are_found_and_the_holdout_folder_is_not_entered(self):
        found = other.other_boards(self.boards)
        self.assertEqual([entry["name"] for entry in found],
                         ["esc_revB", "h743_fc_checkpoints/pre_routing", "h743_fc_checkpoints/routed_61_open"])
        self.assertEqual([entry["context"] for entry in found],
                         ["own project", "sibling's project", "sibling's project, own rules"])
        self.assertEqual([entry["sibling"] for entry in found], ["esc_rev1", "h743_fc", "h743_fc"])
        real = other.other_boards()
        self.assertEqual(len({entry["name"] for entry in real}), len(real))
        self.assertFalse([entry for entry in real if "_holdout" in Path(entry["board"]).parts])
        rows = {row["reference"] for row in report.manifest_rows()}
        self.assertFalse([entry for entry in real if report.relative(entry["board"]) in rows])     # really in no row

    def test_a_bare_board_is_judged_beside_the_project_files_of_its_sibling(self):
        entry = other.other_boards(self.boards)[1]
        board = other.prepare(entry, self.scratch / "work", self.boards)
        self.assertEqual(board.name, "H743_FC.kicad_pcb")
        self.assertEqual(board.read_text(encoding="utf-8"), "(pre routing)")              # the checkpoint, not the master
        self.assertEqual(sorted(path.relative_to(board.parent).as_posix() for path in board.parent.rglob("*") if path.is_file()),
                         ["H743_FC.kicad_dru", "H743_FC.kicad_pcb", "H743_FC.kicad_pro", "H743_FC.kicad_sch",
                          "fp-lib-table", "libs/parts.kicad_sym"])
        self.assertEqual((board.parent / "H743_FC.kicad_dru").read_text(encoding="utf-8"), "(sibling dru)")
        self.assertEqual((self.boards / "h743_fc" / "H743_FC.kicad_pcb").read_text(encoding="utf-8"), "(the master board)")

    def test_a_boards_own_rules_file_wins_and_an_own_project_is_used_whole(self):
        ruled, variant = other.other_boards(self.boards)[2], other.other_boards(self.boards)[0]
        board = other.prepare(ruled, self.scratch / "work", self.boards)
        self.assertEqual((board.parent / "H743_FC.kicad_dru").read_text(encoding="utf-8"), "(the rules of that day)")
        self.assertEqual((board.parent / "H743_FC.kicad_pro").read_text(encoding="utf-8"), "{sibling rules}")
        self.assertEqual(board.read_text(encoding="utf-8"), "(61 open)")
        board = other.prepare(variant, self.scratch / "work", self.boards)                # the scratch is made anew
        self.assertEqual(sorted(path.name for path in board.parent.iterdir()),
                         ["esc.kicad_pcb", "esc.kicad_pro", "esc.kicad_sch", "inverter.kicad_sch"])

    def test_the_section_says_what_was_judged_with_what_and_what_could_not_be(self):
        records = [{"name": "h743_fc_checkpoints/routed_61_open", "sibling": "h743_fc", "judge_inputs": True,
                    "context": "sibling's project, own rules", "exit_code": 1, "check": dict(check_json(), kicad={
                        "errors": 0, "errors_by_type": {}, "unconnected": 61, "parity": 0})},
                   {"name": "esc_revB", "sibling": "esc_rev1", "judge_inputs": False, "context": "own project",
                    "exit_code": 2, "check": None, "log": "pcbx check: KiCad could not load the board"}]
        text = other.section(records)
        self.assertTrue(tables_are_regular(text))
        self.assertIn("| `h743_fc_checkpoints/routed_61_open` | h743_fc | sibling's project, own rules | 61 | 0 | 0 | 4/6 | "
                      "E1 1, E4 1 |  |", text)
        self.assertIn("NOT JUDGED (exit 2): pcbx check: KiCad could not load the board", text)
        self.assertNotIn("not complete", text)
        records[0]["check"] = dict(records[0]["check"], complete=False, checks_missing=["E8", "E21"])
        records[0]["judge_inputs"] = False
        text = other.section(records)
        self.assertIn("The checker was not complete when these boards were judged (`\"complete\": false`; missing: E8, E21)", text)
        self.assertIn("h743_fc (no judge inputs)", text)
        self.assertIn("\"no judge inputs\": the net classes and currents of the sibling did not exist yet", text)
        self.assertEqual(other.section([]), "Not judged yet.")


if __name__ == "__main__":
    unittest.main()
