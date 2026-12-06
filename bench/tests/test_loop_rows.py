"""
Tests of bench/loop_rows.py `view`: the OFF -> ON table of the improvement loop for ONE switch and for a SET of
switches (`--try L-722,L-701`: the confirmation run of a kept set, or one ON run of all the switches of a batch).

Everything lies in a scratch folder under ES/tmp/checker-b; results/ is never touched. The frozen scoring script is
replaced by a stand-in (a mean over the fake manifest's rows): the view's bookkeeping is under test, not the score.
"""
from __future__ import annotations

import contextlib
import io
import json
import shutil
import subprocess
import sys
import unittest
import uuid
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from bench import loop_rows                                         # noqa: E402

ROWS = [{"id": "a.route", "time_limit_s": 600}, {"id": "b.route", "time_limit_s": 600},
        {"id": "c.place", "time_limit_s": 1200}, {"id": "d.route", "time_limit_s": 600}]
PRINT = {name: {"sha256": name + "-1"} for name in ("engine", "judge", "knowledge", "judge_inputs")}


def fake_frozen(*arguments: str) -> subprocess.CompletedProcess:
    """`bench/score.py total ...` and `... compare BEFORE AFTER`, reduced to what the view reads of them."""
    if arguments[0] == "total":
        out = Path(arguments[arguments.index("--out") + 1])
        scores = []
        for source in arguments[1:arguments.index("--label")]:
            path = Path(source)
            files = [path] if path.is_file() else sorted(path.glob("*/score.json"))
            scores += [json.loads(file.read_text(encoding="utf-8")).get("score") or 0.0 for file in files]
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps({"total_score": round(sum(scores) / len(ROWS), 3), "rows_total": len(ROWS),
                                   "rows_scored": len(scores)}), encoding="utf-8")
        return subprocess.CompletedProcess(arguments, 0, "", "")
    before = json.loads(Path(arguments[1]).read_text(encoding="utf-8"))["total_score"]
    after = json.loads(Path(arguments[2]).read_text(encoding="utf-8"))["total_score"]
    answer = {"decision": "KEEP" if after > before else "REVERT", "reason": "stand-in", "total_before": before,
              "total_after": after}
    return subprocess.CompletedProcess(arguments, 0, json.dumps(answer), "")


class Folders(unittest.TestCase):
    def setUp(self):
        self.scratch = ROOT / "tmp" / "checker-b" / f"test_loop_rows_{uuid.uuid4().hex[:8]}"
        self.scratch.mkdir(parents=True)
        self.addCleanup(shutil.rmtree, self.scratch, True)
        patches = [mock.patch.object(loop_rows, "frozen", fake_frozen),
                   mock.patch.object(loop_rows, "manifest_rows", lambda: [dict(row) for row in ROWS])]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)

    def run_folder(self, name: str, rows: dict, try_id=None, fingerprint=None) -> Path:
        """A run folder: {row id: (score, open connections, switches the engine asked for)}."""
        folder = self.scratch / name
        for row_id, (score, unconnected, used) in rows.items():
            (folder / row_id).mkdir(parents=True)
            loop_rows.write(folder / row_id / "score.json", {
                "score": score, "routed_pct": 100.0 - unconnected, "unconnected": unconnected, "drc_errors": 0,
                "hard_rule_breaks": 0, "vias": 10, "engineering_score": 50.0})
            loop_rows.write(folder / row_id / "row.json", {
                "seconds": 100.0, "exit_code": 0, "time_limit_s": 600,
                "engine": {"improvements": {"kept": [], "trying": loop_rows.switch_ids(try_id), "used": list(used)}}})
        total = round(sum(score for score, _open, _used in rows.values()) / len(ROWS), 3)
        loop_rows.write(folder / "summary.json", {"total_score": total, "rows_total": len(ROWS), "rows_scored": len(rows),
                                                  "run": {"fingerprint": fingerprint or PRINT, "jobs": 3}})
        loop_rows.write(folder / "run.json", {"run_id": name, "rows": list(rows), "try": try_id,
                                              "fingerprint_start": fingerprint or PRINT,
                                              "fingerprint_end": fingerprint or PRINT})
        return folder

    def view(self, *arguments: str):
        out = self.scratch / f"view_{uuid.uuid4().hex[:6]}"
        printed = io.StringIO()
        with contextlib.redirect_stdout(printed):
            code = loop_rows.main(["view", "--label", "a view", "--id", out.name, "--out", str(out), *arguments])
        data = json.loads((out / "view.json").read_text(encoding="utf-8")) if (out / "view.json").is_file() else None
        table = (out / "table.md").read_text(encoding="utf-8") if (out / "table.md").is_file() else ""
        return code, data, table, printed.getvalue()


class TheIdsOfTry(unittest.TestCase):
    def test_one_id_a_set_and_nothing(self):
        self.assertEqual(loop_rows.switch_ids("L-722"), ["L-722"])
        self.assertEqual(loop_rows.switch_ids("L-722,L-701"), ["L-722", "L-701"])
        self.assertEqual(loop_rows.switch_ids(None), [])
        self.assertEqual(loop_rows.switch_ids(""), [])

    def test_only_the_ids_that_were_switched_on_count_as_met(self):
        # the engine names every switch its code came past - also L-723, which this run did not switch on
        measured = {"switches_met": ["L-723", "L-701"]}
        self.assertEqual(loop_rows.met_of(["L-722", "L-701"], measured), ["L-701"])
        self.assertEqual(loop_rows.met_of(["L-722"], measured), [])
        self.assertEqual(loop_rows.met_of([], measured), [])
        self.assertEqual(loop_rows.met_of(["L-722"], {}), [])


class OneSwitch(Folders):
    def test_the_table_says_yes_or_no_per_row(self):
        kept = self.run_folder("kept", {row["id"]: (50.0, 10, []) for row in ROWS})
        off = self.run_folder("off", {"a.route": (50.0, 10, ["L-722"]), "c.place": (40.0, 20, [])})
        on = self.run_folder("on", {"a.route": (55.0, 8, ["L-722"]), "c.place": (40.0, 20, ["L-723"])}, try_id="L-722")
        code, data, table, _printed = self.view("--kept", str(kept), "--new", str(on), "--twice-off", str(off))
        self.assertEqual(code, 0)
        rows = {entry["row"]: entry for entry in data["rows"]}
        self.assertTrue(rows["a.route"]["met_the_switch"])
        self.assertFalse(rows["c.place"]["met_the_switch"])                 # L-723 was met, but it is not the switch
        self.assertNotIn("met_the_switch", rows["d.route"])                 # carried: not run here
        self.assertIn("| Met the switch |", table)
        self.assertNotIn("The set, switch by switch", table)
        self.assertIn("Rows that were run and never met the switch L-722: c.place.", table)
        pair = {item["row"]: item for item in data["off_on"]["rows"]}
        self.assertEqual(pair["a.route"]["score_difference"], 5.0)
        self.assertEqual(data["off_on"]["rows_per_switch"], {"L-722": ["a.route"]})
        self.assertTrue(data["off_on"]["same_snapshot"])
        line = next(text for text in table.splitlines() if text.startswith("| `a.route` | 50.0 -> 55.0"))
        self.assertIn("| yes |", line)
        line = next(text for text in table.splitlines() if text.startswith("| `c.place` | 40.0 -> 40.0"))
        self.assertIn("| NO |", line)

    def test_the_try_id_of_the_run_is_taken_when_none_is_given(self):
        kept = self.run_folder("kept", {row["id"]: (50.0, 10, []) for row in ROWS})
        on = self.run_folder("on", {"a.route": (55.0, 8, ["L-722"])}, try_id="L-722")
        code, data, _table, _printed = self.view("--kept", str(kept), "--new", str(on))
        self.assertEqual(code, 0)
        self.assertTrue(next(entry for entry in data["rows"] if entry["row"] == "a.route")["met_the_switch"])


class ASetOfSwitches(Folders):
    def setUp(self):
        super().setUp()
        self.kept = self.run_folder("kept", {row["id"]: (50.0, 10, []) for row in ROWS})
        self.off = self.run_folder("off", {"a.route": (50.0, 10, []), "b.route": (60.0, 5, []), "c.place": (40.0, 20, [])})
        self.on = self.run_folder("on", {"a.route": (55.0, 8, ["L-722"]),
                                         "b.route": (58.0, 6, ["L-722", "L-701", "L-723"]),
                                         "c.place": (40.0, 20, ["L-723"])}, try_id="L-722,L-701")

    def test_every_row_names_the_ids_of_the_set_it_met(self):
        code, data, table, _printed = self.view("--kept", str(self.kept), "--new", str(self.on), "--try", "L-722,L-701",
                                                "--twice-off", str(self.off))
        self.assertEqual(code, 0)
        rows = {entry["row"]: entry for entry in data["rows"]}
        self.assertEqual(rows["a.route"]["switches_met_of_the_set"], ["L-722"])
        self.assertEqual(rows["b.route"]["switches_met_of_the_set"], ["L-722", "L-701"])
        self.assertEqual(rows["c.place"]["switches_met_of_the_set"], [])
        self.assertTrue(rows["a.route"]["met_the_switch"])
        self.assertTrue(rows["b.route"]["met_the_switch"])
        self.assertFalse(rows["c.place"]["met_the_switch"])
        self.assertEqual(data["off_on"]["switches"], ["L-722", "L-701"])
        self.assertEqual(data["off_on"]["rows_per_switch"], {"L-722": ["a.route", "b.route"], "L-701": ["b.route"]})
        self.assertIn("| Switches of the set it met |", table)
        self.assertIn("with the switches L-722, L-701", table)
        line = next(text for text in table.splitlines() if text.startswith("| `a.route` |"))
        self.assertIn("| L-722 |", line)
        line = next(text for text in table.splitlines() if text.startswith("| `b.route` |"))
        self.assertIn("| L-722, L-701 |", line)
        self.assertIn("| unconnected, routed_pct |", line)                   # 5 -> 6 open: worse with the set on
        line = next(text for text in table.splitlines() if text.startswith("| `c.place` |"))
        self.assertIn("| NONE |", line)
        self.assertIn("- `L-722`: met on 2 of 3 rows (a.route, b.route); the only switch of the set on a.route", table)
        self.assertIn("- `L-701`: met on 1 of 3 rows (b.route)", table)
        self.assertIn("Rows that met two or more switches of the set", table)
        self.assertIn("b.route (L-722, L-701)", table)
        self.assertIn("Rows that were run and never met a switch of the set L-722,L-701: c.place.", table)

    def test_the_set_of_the_run_is_taken_when_none_is_given(self):
        code, data, table, _printed = self.view("--kept", str(self.kept), "--new", str(self.on), "--twice-off", str(self.off))
        self.assertEqual(code, 0)
        self.assertEqual(data["off_on"]["switches"], ["L-722", "L-701"])
        self.assertIn("| Switches of the set it met |", table)

    def test_no_row_with_two_switches_is_said_too(self):
        on = self.run_folder("on_apart", {"a.route": (55.0, 8, ["L-722"]), "b.route": (61.0, 5, ["L-701"])},
                             try_id="L-722,L-701")
        code, data, table, _printed = self.view("--kept", str(self.kept), "--new", str(on), "--twice-off", str(self.off))
        self.assertEqual(code, 0)
        self.assertIn("No row met two switches of the set: every difference belongs to one switch.", table)
        self.assertEqual(data["off_on"]["rows_per_switch"], {"L-722": ["a.route"], "L-701": ["b.route"]})

    def test_a_control_that_met_one_id_of_the_set_voids_the_claim(self):
        on = self.run_folder("on_control", {"a.route": (55.0, 8, ["L-722"]), "d.route": (50.0, 10, ["L-701"])},
                             try_id="L-722,L-701")
        code, data, table, printed = self.view("--kept", str(self.kept), "--new", str(on), "--controls", "d.route")
        self.assertEqual(code, 2)
        self.assertTrue(data["claim_void"])
        self.assertTrue(data["controls"][0]["met_the_switch"])
        self.assertIn("THE CLAIM 'THE CARRIED ROWS CANNOT MOVE' IS VOID", table)
        self.assertIn("control d.route: NOT OK", printed)

    def test_a_control_that_met_only_a_switch_outside_the_set_is_ok(self):
        on = self.run_folder("on_control_ok", {"a.route": (55.0, 8, ["L-722"]), "d.route": (50.0, 10, ["L-723"])},
                             try_id="L-722,L-701")
        code, data, _table, _printed = self.view("--kept", str(self.kept), "--new", str(on), "--controls", "d.route")
        self.assertEqual(code, 0)
        self.assertFalse(data["claim_void"])
        self.assertFalse(data["controls"][0]["met_the_switch"])

    def test_another_snapshot_on_the_off_side_is_said(self):
        other = dict(PRINT, engine={"sha256": "engine-2"})
        off = self.run_folder("off_other", {"a.route": (50.0, 10, [])}, fingerprint=other)
        code, data, table, _printed = self.view("--kept", str(self.kept), "--new", str(self.on), "--twice-off", str(off))
        self.assertEqual(code, 0)
        self.assertFalse(data["off_on"]["same_snapshot"])
        self.assertIn("NOT EQUAL (engine)", table)
        self.assertEqual(sorted(data["off_on"]["rows_without_off"]), ["b.route", "c.place"])


if __name__ == "__main__":
    unittest.main()
