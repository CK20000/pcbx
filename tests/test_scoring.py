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
        boards = {r["board"] for r in rows}
        for needed in ("h743_fc", "esc_rev1", "automation", "public_motormonster", "public_devobordo",
                       "public_rp2040_minimal", "video_4layer", "foc_g431"):
            self.assertIn(needed, boards)
        self.assertEqual(sum(1 for r in rows if r["stage"] == "route"), 21)
        self.assertEqual(sum(1 for r in rows if r["stage"] == "place"), 18)
        held = json.loads((ROOT / "boards" / "holdout.json").read_text(encoding="utf-8"))["picked"]
        for name in held:
            self.assertFalse(any(name.split("/")[-1] in b for b in boards), "a holdout board is in the benchmark")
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
        text = (ROOT / "ACCEPTANCE.md").read_text(encoding="utf-8")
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


if __name__ == "__main__":
    unittest.main()
