"""
The frozen judge: bench/score.py, bench/reference_calc.py, bench/FROZEN.json.

  * nothing frozen has changed (hashes);
  * the score formula, the keep / revert rule and the stage limits behave as ACCEPTANCE.md says;
  * the reference calculations give the numbers printed in ACCEPTANCE.md and the numbers of the owner's notes;
  * one real row is judged with KiCad: the human original is complete and clean, the stripped input is not,
    a board with a moved fixed part is invalid.
"""
import json
import os
import shutil
import sys
import unittest
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "bench"))

import reference_calc as rc            # noqa: E402
import score                           # noqa: E402

QUICK = os.environ.get("PCBX_QUICK") == "1"


def row(name, stage="route", routed=100.0, errors=0, eng=80.0, human_eng=75.0, breaks=0, invalid=None, **more):
    entry = {"row": f"{name}.{stage}", "board": name, "stage": stage, "tier": 1, "score": 50.0, "missing": False,
             "routed_pct": routed, "placed_pct": 100.0, "unconnected": 0, "drc_errors": errors, "vias": 10,
             "eng_score": eng, "critical": "5/5", "time_s": 10, "invalid": invalid or [], "hard_rule_breaks": breaks,
             "over_time": False,
             "per_check": {"E1": {"passed": 3, "total": 3, "applicable": True},
                           "E2": {"passed": 0, "total": 0, "applicable": False},
                           "E3": {"passed": 2, "total": 2, "applicable": True}},
             "human": {"score": 60.0, "routed_pct": 100.0, "drc_errors": 0, "vias": 12, "eng_score": human_eng}}
    entry.update(more)
    return entry


class Frozen(unittest.TestCase):
    def test_nothing_frozen_has_changed(self):
        self.assertTrue((ROOT / "bench" / "FROZEN.json").is_file(), "the benchmark has not been frozen yet")
        self.assertEqual(score.verify(), 0)

    def test_manifest_covers_the_boards_of_the_task(self):
        rows = score.manifest()["rows"]
        v1_rows = json.loads((ROOT / "bench" / "manifest.json").read_text(encoding="utf-8"))["rows"]
        self.assertEqual([r["id"] for r in rows[:len(v1_rows)]], [r["id"] for r in v1_rows])      # v1's rows first
        boards = {r["board"] for r in v1_rows}
        for needed in ("h743_fc", "esc_rev1", "automation", "public_motormonster", "public_devobordo",
                       "public_rp2040_minimal", "video_4layer", "foc_g431"):
            self.assertIn(needed, boards)
        self.assertEqual(sum(1 for r in v1_rows if r["stage"] == "route"), 21)
        self.assertEqual(sum(1 for r in v1_rows if r["stage"] == "place"), 18)
        # pcbx v2 (K-001): behind them the rows of bench/manifest_v2.json - v1's two holdout boards, seen now, and the
        # new boards; a route and a place row each
        added = rows[len(v1_rows):]
        for needed in ("sensor_board", "tinytapeout_rp2040", "aioc", "buspirate5", "corne_cherry", "cynthion",
                       "hackrf_one", "libresolar_bms_c1", "lumenpnp_mobo", "system76_launch"):
            self.assertEqual(sorted(r["stage"] for r in added if r["board"] == needed), ["place", "route"], needed)
        self.assertEqual(len({r["id"] for r in rows}), len(rows))                                  # no row twice
        # no holdout board is in the benchmark: no file of a row carries a hash of the guard's list (the record of
        # the draw, boards/holdout.json, is read by nobody before the final evaluation - this test included)
        held = set(json.loads((ROOT / "boards" / "holdout_hashes.json").read_text(encoding="utf-8"))["sha256"])
        self.assertTrue(held)
        for r in rows:
            carried = {r["input_sha256"], r["reference_sha256"]} | {item["sha256"] for item in r["files"]}
            self.assertFalse(carried & held, f"{r['id']}: a holdout board is in the benchmark")
            self.assertFalse(any(name in r["id"] for name in ("librevna", "bitaxe")), r["id"])
        for r in rows:
            self.assertGreater(r["connections_total"], 0)
            self.assertGreaterEqual(r["connections_total"], r["unconnected_filled"])


class Formula(unittest.TestCase):
    def test_board_score(self):
        bench_row = {"stage": "route", "connections_total": 100}
        judged = {"unconnected": 0, "drc_errors": 0, "vias": 20,
                  "integrity": {"problems": [], "unplaced_parts": 0, "movable_parts": 10, "parts": 12}}
        check = {"present": True, "engineering_score": 80.0, "critical_passed": 9, "critical_total": 10}
        result = score.board_score(bench_row, judged, check, human_vias=20)
        self.assertAlmostEqual(result["score"], 100 * (0.50 + 0.15 + 0.20 * 0.8 + 0.10 * 0.9 + 0.05), places=3)
        judged["drc_errors"] = 1                                    # one error costs half of D
        self.assertAlmostEqual(score.board_score(bench_row, judged, check, 20)["score"], 95.0 - 7.5, places=3)
        judged.update(drc_errors=0, unconnected=10, vias=45)        # 90 % routed, twice the human's vias
        expected = 100 * (0.50 * 0.9 + 0.15 + 0.16 + 0.09 + 0.05 * (25 / 50) * 0.9)
        self.assertAlmostEqual(score.board_score(bench_row, judged, check, 20)["score"], expected, places=3)
        judged["integrity"]["problems"] = ["fixed part J1 moved (2.000 mm)"]
        self.assertEqual(score.board_score(bench_row, judged, check, 20)["score"], 0.0)

    def test_place_rows_need_the_parts_on_the_board(self):
        bench_row = {"stage": "place", "connections_total": 50}
        judged = {"unconnected": 0, "drc_errors": 0, "vias": 5,
                  "integrity": {"problems": [], "unplaced_parts": 5, "movable_parts": 10, "parts": 14}}
        check = {"present": False, "engineering_score": None, "critical_passed": None, "critical_total": None}
        result = score.board_score(bench_row, judged, check, None)
        self.assertEqual(result["placed_pct"], 50.0)
        self.assertAlmostEqual(result["score"], 100 * (0.50 * 0.5 + 0.15 + 0.05 * 0.5), places=3)

    def test_check_json_is_weighted_as_frozen(self):
        path = ROOT / "tmp" / f"check_{uuid.uuid4().hex[:8]}.json"
        path.parent.mkdir(exist_ok=True)
        items = lambda passed, total: [{"item": str(i), "pass": i < passed} for i in range(total)]     # noqa: E731
        path.write_text(json.dumps({"checks": [
            {"id": "E1", "applicable": True, "items": items(3, 4)},          # weight 10, critical
            {"id": "E4", "applicable": True, "items": items(1, 2)},          # weight 10
            {"id": "E12", "applicable": True, "items": items(2, 2)},         # weight 6, critical
            {"id": "E8", "applicable": False, "items": items(0, 3)},         # not applicable: ignored
            {"id": "E21", "applicable": True, "items": items(0, 5)},         # weight 0
            {"id": "X9", "applicable": True, "items": items(0, 5)}],         # unknown id: ignored
            "hard_rules": [{"id": "HR-SI-08", "status": "fail"}, {"id": "HR-OUT-02", "status": "pass"}]}),
            encoding="utf-8")
        try:
            check = score.read_check(path)
        finally:
            path.unlink()
        self.assertAlmostEqual(check["engineering_score"], 100 * (10 * 0.75 + 10 * 0.5 + 6 * 1.0) / 26, places=2)
        self.assertEqual((check["critical_passed"], check["critical_total"]), (5, 6))
        self.assertEqual(check["hard_rule_breaks"], 1)
        self.assertEqual(sum(w for w, _ in score.CHECKS.values()), 112)

    def test_keep_or_revert(self):
        before = {"total_score": 50.0, "rows": [row("a"), row("b", errors=1), row("c", routed=90.0)]}
        better = {"total_score": 51.0, "rows": [row("a"), row("b", errors=0), row("c", routed=95.0)]}
        self.assertTrue(score.compare(before, better)["keep"])
        same = {"total_score": 50.0, "rows": before["rows"]}
        self.assertFalse(score.compare(before, same)["keep"])
        for worse_row, word in ((row("a", errors=1), "DRC"), (row("a", routed=99.0), "routed"),
                                (row("a", breaks=1), "hard-rule"), (row("a", invalid=["x"]), "invalid")):
            after = {"total_score": 60.0, "rows": [worse_row, row("b", errors=0), row("c", routed=95.0)]}
            decision = score.compare(before, after)
            self.assertFalse(decision["keep"], word)
            self.assertIn(word, " ".join(decision["worse"]))

    def test_stage_limits(self):
        names = ("public_devobordo", "ecc83_tube_amp", "pic_programmer", "stickhub")     # rows with human routing
        good = [row(n) for n in names]
        last = names[3]
        self.assertTrue(score.acceptance({"rows": good})["route"]["pass"])
        self.assertFalse(score.acceptance({"rows": good[:3] + [row(last, errors=1)]})["route"]["pass"])
        self.assertFalse(score.acceptance({"rows": good[:3] + [row(last, routed=99.9)]})["route"]["pass"])
        failing_e3 = row(last)
        failing_e3["per_check"]["E3"] = {"passed": 1, "total": 2, "applicable": True}
        self.assertFalse(score.acceptance({"rows": good[:3] + [failing_e3]})["route"]["pass"])
        missing_e1 = row(last)
        del missing_e1["per_check"]["E1"]
        self.assertFalse(score.acceptance({"rows": good[:3] + [missing_e1]})["route"]["pass"])
        # a board the designer never routed cannot count towards the route limit
        self.assertFalse(score.acceptance({"rows": good[:3] + [row("pw_test1")]})["route"]["pass"])
        place = [row(n, "place", eng=80.0, human_eng=80.0) for n in "abc"]
        self.assertTrue(score.acceptance({"rows": place})["place"]["pass"])
        self.assertFalse(score.acceptance({"rows": place[:2] + [row("c", "place", eng=79.9, human_eng=80.0)]})["place"]["pass"])
        self.assertFalse(score.acceptance({"rows": place[:2] + [row("c", "place", placed_pct=97.0)]})["place"]["pass"])


class RowsAtTheCap(unittest.TestCase):
    """pcbx v2, K-007: KiCad's DRC report lists at most 499 unconnected items. A NEW row whose unrouted input fills
    that list carries `connections_true`, and the judge counts both sides by KiCad's connectivity; the formula
    routed = 1 - open / total is the same. v1's rows never carry the key: their floor is v1's count."""

    CHECK = {"present": True, "engineering_score": 80.0, "critical_passed": 9, "critical_total": 10}
    INTEGRITY = {"problems": [], "unplaced_parts": 0, "movable_parts": 10, "parts": 12}

    def test_the_judges_own_total_is_the_denominator_where_the_judge_counted_by_connectivity(self):
        bench_row = {"stage": "route", "connections_total": 499}
        listed = {"unconnected": 499, "drc_errors": 0, "vias": 20, "integrity": self.INTEGRITY}       # the list, full on both sides
        self.assertEqual(score.board_score(bench_row, listed, self.CHECK, 20)["routed_pct"], 0.0)   # 1500 needed, 300 open: 0 %
        counted = dict(listed, unconnected=300, connections_total=1500, unconnected_listed=300)     # KiCad's connectivity
        result = score.board_score(bench_row, counted, self.CHECK, 20)
        self.assertEqual(result["routed_pct"], 80.0)
        self.assertAlmostEqual(result["score"], 100 * (0.50 * 0.8 + 0.15 + 0.20 * 0.8 + 0.10 * 0.9 + 0.05 * 0.8), places=3)
        v1_row = {"stage": "route", "connections_total": 100}                                        # a row of v1: as ever
        self.assertEqual(score.board_score(v1_row, dict(listed, unconnected=25), self.CHECK, 20)["routed_pct"], 75.0)

    def test_only_the_new_rows_at_the_cap_carry_the_true_count_and_no_row_of_v1(self):
        v1_rows = json.loads((ROOT / "bench" / "manifest.json").read_text(encoding="utf-8"))["rows"]
        self.assertFalse([r["id"] for r in v1_rows if "connections_true" in r])                      # v1's floor is v1's count
        boards = {b["name"]: b["group"] for b in json.loads((ROOT / "bench" / "boards_v2.json").read_text(encoding="utf-8"))["boards"]}
        for r in json.loads((ROOT / "bench" / "manifest_v2.json").read_text(encoding="utf-8"))["rows"]:
            at_cap = r["connections_total"] >= score.CAP_OPEN
            if boards[r["board"]] == "new" and at_cap:
                self.assertGreaterEqual(r.get("connections_true", 0), score.CAP_OPEN, r["id"])      # the list was full: at least 499
            else:
                self.assertNotIn("connections_true", r, r["id"])                                      # v1's holdout rows, small boards


class TheClockOfNewRows(unittest.TestCase):
    """pcbx v2, swarm/DECISIONS.md D-028 (with K-007): a row of a NEW board runs under route 1800 s, place 3600 s at
    most - half of tier 3's clock - so that a full run fits a night. The rows whose floor v1 measured keep theirs."""

    CLOCK = {"route": 1800, "place": 3600}
    TIERS = {1: {"route": 600, "place": 1200}, 2: {"route": 1800, "place": 3600}, 3: {"route": 3600, "place": 7200}}

    def test_the_manifests_carry_the_clocks(self):
        for r in json.loads((ROOT / "bench" / "manifest.json").read_text(encoding="utf-8"))["rows"]:
            self.assertEqual(r["time_limit_s"], self.TIERS[r["tier"]][r["stage"]], r["id"])           # v1's rows: their tier's
        boards = {b["name"]: b["group"] for b in json.loads((ROOT / "bench" / "boards_v2.json").read_text(encoding="utf-8"))["boards"]}
        for r in json.loads((ROOT / "bench" / "manifest_v2.json").read_text(encoding="utf-8"))["rows"]:
            tier_clock = self.TIERS[r["tier"]][r["stage"]]
            if boards[r["board"]] == "new":
                self.assertEqual(r["time_limit_s"], min(tier_clock, self.CLOCK[r["stage"]]), r["id"])
                self.assertEqual(r.get("time_limit_tier_s", r["time_limit_s"]), tier_clock, r["id"])  # what the tier alone gives
            else:
                self.assertEqual(r["time_limit_s"], tier_clock, r["id"])                              # v1's holdout boards
                self.assertNotIn("time_limit_tier_s", r, r["id"])

    def test_the_tool_gives_a_new_row_its_clock_when_it_builds_it(self):
        sys.path.insert(0, str(ROOT / "tools"))
        import make_benchmark as tool
        self.assertEqual((tool.NEW_CLOCK, tool.TIERS), (self.CLOCK, self.TIERS))
        self.assertEqual([tool.time_limit({"group": "new"}, 3, stage) for stage in ("route", "place")], [1800, 3600])
        self.assertEqual([tool.time_limit({"group": "new"}, 1, stage) for stage in ("route", "place")], [600, 1200])
        self.assertEqual([tool.time_limit({"group": "regression"}, 3, stage) for stage in ("route", "place")], [3600, 7200])
        self.assertEqual(tool.time_limit({"group": "public"}, 3, "place"), 7200)                       # v1's registry groups


class ReferenceCalculations(unittest.TestCase):
    def test_numbers_of_the_sources(self):
        self.assertAlmostEqual(rc.ipc2152_area_mil2(10.0, 20.0), 513.1, delta=0.2)          # smps.us example
        self.assertAlmostEqual(rc.via_current_a(0.20, 18.0, 10.0), 1.12, delta=0.01)        # FINDINGS.md:95
        self.assertAlmostEqual(rc.via_current_a(0.20, 20.0, 10.0), 1.19, delta=0.01)
        self.assertAlmostEqual(rc.microstrip_zdiff(0.30, 0.18, 0.2234, 0.035, 4.25), 90.0, delta=0.2)   # LAYOUT_NOTES.md:79
        self.assertAlmostEqual(rc.sheet_conductance_s(35, 0.1) / rc.sheet_conductance_s(35) - 1, 0.37, delta=0.01)
        self.assertAlmostEqual(rc.sheet_conductance_s(35, 0.3) / rc.sheet_conductance_s(35) - 1, 1.12, delta=0.01)
        self.assertEqual(rc.spacing_mm(48.0, "outer_masked"), 0.13)
        self.assertEqual(rc.spacing_mm(230.0, "outer_bare"), 1.25)
        self.assertAlmostEqual(rc.spacing_mm(600.0, "inner"), 0.25 + 100 * 0.0025)

    def test_table_printed_in_acceptance(self):
        text = (ROOT / "docs" / "ACCEPTANCE.md").read_text(encoding="utf-8")       # its place in the v2 tree
        table = rc.reference_table()
        for case in table["widths"]:
            self.assertIn(f"**{case['width_mm']:.4f}**", text, case["id"])
        for case in table["vias"]:
            self.assertIn(f"**{case['via_current_a']}**", text, case["id"])
        for case in table["impedances"]:
            self.assertIn(f"**{case['ohm']}**", text, case["id"])

    def test_modifiers(self):
        mods = rc.ipc2152_modifiers(3.0, 35.0, 1.6, 2.0, 0.2)
        self.assertAlmostEqual(mods["m_cu"], -0.0318 * 1.0986 + 0.9128, places=3)
        self.assertAlmostEqual(mods["m_plane_dist"], 0.0031 * (0.2 / 0.0254) + 0.4054, places=4)
        self.assertEqual(mods["m_plane_area"], 1.0)
        self.assertEqual(rc.ipc2152_modifiers(3.0, 105.0, 1.778, None, None)["m_cu"], 1.0)
        self.assertAlmostEqual(rc.ipc2152_modifiers(3.0, 105.0, 1.778, None, None)["m_board"], 1.0, places=2)
        wide = rc.ipc2152_width_mm(3.0, 10.0, 35.0, mode="universal")["width_mm"]
        narrow = rc.ipc2152_width_mm(3.0, 10.0, 35.0, plane_area_in2=2.0, plane_dist_mm=0.2)["width_mm"]
        self.assertLess(narrow, wide)
        self.assertEqual(rc.via_count(3.0, 0.2), 3)


@unittest.skipIf(QUICK, "runs KiCad four times")
class JudgeWithKiCad(unittest.TestCase):
    ROW = "public_devobordo.route"

    def test_human_stripped_and_tampered(self):
        bench_row = score.find_row(self.ROW)
        human = score.score_row(self.ROW, ROOT / bench_row["reference"], is_human=True)
        self.assertEqual((human["routed_pct"], human["unconnected"], human["drc_errors"], human["invalid"]),
                         (100.0, 0, 0, []))
        self.assertAlmostEqual(human["score"], 70.0, places=2)             # R, D and V full; no check.json
        stripped = score.score_row(self.ROW, ROOT / bench_row["input"])
        self.assertEqual(stripped["unconnected"], bench_row["unconnected_filled"])
        self.assertLess(stripped["score"], 30.0)
        self.assertEqual(stripped["vias"], 0)
        # a fixed part moved by 2 mm: invalid
        sys.path.insert(0, str(ROOT))
        from pcbx.board import Board
        board = Board.load(ROOT / bench_row["reference"])
        fixed = next(fp for fp in board.footprints if fp.locked)
        board.move_footprint(fixed.ref, fixed.x + 2.0, fixed.y)
        work = ROOT / "tmp" / f"tamper_{uuid.uuid4().hex[:8]}"
        try:
            out = board.save(work / "devboard.kicad_pcb")
            tampered = score.score_row(self.ROW, out)
        finally:
            shutil.rmtree(work, ignore_errors=True)
        self.assertEqual(tampered["score"], 0.0)
        self.assertIn("fixed part", tampered["invalid"][0])

    def test_a_row_with_connections_true_is_counted_by_kicads_connectivity_on_both_sides(self):
        """K-007 on a real board: the same row judged as v1 does and - told a true total - by KiCad's connectivity.
        The human original has nothing open either way; on the stripped input the list and the connectivity each
        give their own count, and the judge keeps the list's beside it."""
        v1_row = score.find_row(self.ROW)
        total = score.open_connections(ROOT / v1_row["input"], fill=False)                           # no cap, zones unfilled
        self.assertGreater(total, 0)
        told = dict(v1_row, connections_true=total)
        human = score.judge(told, ROOT / v1_row["reference"])
        self.assertEqual((human["unconnected"], human["unconnected_listed"], human["connections_total"]), (0, 0, total))
        stripped = score.judge(told, ROOT / v1_row["input"])
        self.assertEqual(stripped["unconnected_listed"], v1_row["unconnected_filled"])               # what the list shows
        self.assertEqual(stripped["unconnected"], score.open_connections(ROOT / v1_row["input"], fill=True))
        self.assertLessEqual(stripped["unconnected"], total)                                         # planes join some
        as_v1 = score.judge(v1_row, ROOT / v1_row["input"])                                          # without the key: v1's way
        self.assertEqual((as_v1["unconnected"], as_v1["connections_total"], as_v1["unconnected_listed"]),
                         (v1_row["unconnected_filled"], v1_row["connections_total"], None))


if __name__ == "__main__":
    unittest.main()
