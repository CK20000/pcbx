"""
Tests of pcbx.checker.batch.rules_data (CHECKER-B, task K-102): the data of phase 1 for many boards.

The arithmetic is checked against the reference cases of ACCEPTANCE.md section 8 (bench/reference_calc.py, frozen);
the reading of rules_report.md against a report written here in the format `pcbx rules` uses; the comparison of two
DRC reports against reports written by hand. One test starts KiCad (skipped with PCBX_QUICK=1): the same board
under its own rules and beside a rules file that asks for more. Scratch in ES/tmp/checker-b/batch_*.
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import unittest
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

from pcbx.checker.batch import rules_data                         # noqa: E402

QUICK = os.environ.get("PCBX_QUICK") == "1"
REFERENCE = rules_data.load_reference(ROOT / "bench" / "reference_calc.py")

REPORT = """# Rules - demo

Manufacturing profile `jlcpcb`, temperature rise 10 K, board 1.6 mm thick, outline 1.997 in2. Layers counted as a plane beside a conductor: In1.Cu (plane area for the area factor: In1.Cu 2.0 in2 = 80 % of the fillable area of the layer). Written by pcbx 0.1.0.

Formula (IPC-2152):

    via: I_via = current whose chart area equals pi (d + t) t of the barrel (18 um plating); count = ceil(I / I_via)

## Widths and vias of the 2 nets with a current

| Net | Class | I (A) | Basis | Layer | Cu (um) | Plane, distance (mm) | dT_eff (K) | A (mil2) | IPC width (mm) | Project min / preferred (mm) | Trunk (mm) | Laid (mm) | Stub (mm) | Vias |
|---|---|---:|---|---|---:|---|---:|---:|---:|---|---:|---:|---:|---|
| `+5V` | power_rail | 3 | part | F.Cu, B.Cu | 35 | In1.Cu, 0.2 | 24.454 | 51.49 | 0.9492 | 0.2 / 0.4 | **0.95** | 0.95 | 0.2 | 3 x 0.6/0.3 (1.381 A each) |
| `+5V` | power_rail | 3 | part | In2.Cu | 35 | none | 10.51 | 108.72 | 2.004 | 0.2 / 0.4 | **2.01** | 2.01 | 0.2 | 3 x 0.6/0.3 (1.381 A each) |
| `/a\\|b` | high_current | 20 | user | F.Cu | 70 | none | 9.914 | 3587.62 | 33.0655 | 0.2 / 0.4 | **33.07** | 33.07 | 0.2 | 13 x 0.8/0.4 (1.606 A each) |

## Findings

- board as designed: track of +5V 0.3 mm < 0.95 mm required at (10.000, 20.000) on F.Cu (4 pieces, 9.0 mm narrower; 3 A, IPC-2152)
- board as designed: track of +5V_USB 0.3 mm < 0.5 mm required at (55.000, 20.000) on B.Cu (1 pieces)

## The board as it is, under these rules

KiCad's DRC of the unchanged board, zones filled by KiCad: 3 errors and 0 unconnected items under the project's own rules; 5 errors and 1 unconnected items under the rules of the copy.

| Violation | Net | Layer | Place (mm) | Measured (KiCad) | Item | Rule of pcbx |
|---|---|---|---|---|---|---|
| track_width | `Net-(D1-K)` | B.Cu | (125.065, 53.505) | Track width (min width 0.9800 mm; actual 0.6000 mm) | Track [Net-(D1-K)] on B.Cu, length 0.5600 mm | `pcbx width Net-(D1-K)` |
| clearance | `GND`, `+5V` | F.Cu | (12.5, 7.25) | Clearance violation (0.3 mm; actual 0.2 mm) | Track [GND] on F.Cu | `pcbx clearance +5V` |
"""


def line_of(start: str) -> int:
    """The 1-based line of REPORT that begins with `start`."""
    return next(number for number, line in enumerate(REPORT.splitlines(), start=1) if line.startswith(start))


class Scratch:
    def __init__(self):
        self.home = ROOT / "tmp" / "checker-b" / f"batch_{uuid.uuid4().hex[:8]}"
        self.home.mkdir(parents=True)

    def write(self, name: str, text: str) -> Path:
        path = self.home / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def close(self) -> None:
        shutil.rmtree(self.home, ignore_errors=True)


def inputs(current, dt, copper, board=1.6, plane_layer=None, area=None, distance=None, mode="revised", width=None):
    result = REFERENCE.ipc2152_width_mm(current, dt, copper, board, area, distance, mode)
    return {"current_a": current, "dt_k": dt, "t_cu_um": copper, "board_mm": board, "plane_layer": plane_layer,
            "plane_dist_mm": distance, "plane_area_in2": area, "mode": mode,
            "dt_eff_k": round(result["dt_eff_k"], 3), "area_mil2": round(result["area_mil2"], 2),
            "ipc_width_mm": round(result["width_mm"], 4) if width is None else width, "extrapolated": False}


def net(amps, layers, via=None, trunk=None):
    """A net of rules.json: `layers` = {layer: inputs}."""
    return {"class": "power_rail", "amps": amps,
            "width_mm": {layer: trunk or 1.0 for layer in layers},
            "width_min_mm": {layer: trunk or 1.0 for layer in layers},
            "stub_width_mm": {layer: 0.2 for layer in layers},
            "width_inputs": {layer: given for layer, given in layers.items() if given is not None},
            "via": via or {"diameter": 0.6, "drill": 0.3, "count": 3, "amps_per_via": 1.381,
                           "smallest": {"diameter": 0.4, "drill": 0.2}, "count_smallest": 3}}


class Cells(unittest.TestCase):
    def test_a_pipe_inside_code_or_escaped_does_not_end_a_cell(self):
        self.assertEqual(rules_data.split_cells("| `a|b` | c\\|d | e |"), ["`a|b`", "c|d", "e"])
        self.assertEqual(rules_data.split_cells("| one | | three |"), ["one", "", "three"])

    def test_printed_number_is_the_value_rounded_to_the_printed_digits(self):
        self.assertTrue(rules_data.printed_equal("**0.95**", 0.9492))
        self.assertTrue(rules_data.printed_equal("24.454", 24.4539))
        self.assertTrue(rules_data.printed_equal("35", 35.0))
        self.assertFalse(rules_data.printed_equal("0.95", 0.96))
        self.assertFalse(rules_data.printed_equal("3", 3.6))
        self.assertIsNone(rules_data.printed_equal("none", 1.0))
        self.assertIsNone(rules_data.printed_equal("1.0", None))

    def test_percent(self):
        self.assertEqual(rules_data.percent(1.05, 1.0), 5.0)
        self.assertEqual(rules_data.percent(0.9, 1.0), -10.0)
        self.assertIsNone(rules_data.percent(None, 1.0))
        self.assertIsNone(rules_data.percent(1.0, 0.0))


class Report(unittest.TestCase):
    def setUp(self):
        self.scratch = Scratch()
        self.report = rules_data.parse_report(self.scratch.write("rules_report.md", REPORT))

    def tearDown(self):
        self.scratch.close()

    def test_head(self):
        self.assertEqual(self.report["dt_k"], 10.0)
        self.assertEqual(self.report["board_mm"], 1.6)
        self.assertEqual(self.report["plating_um"], 18.0)
        self.assertEqual(self.report["plane_area_in2"], {"In1.Cu": 2.0})          # the outline area is no plane

    def test_width_lines(self):
        rows = self.report["widths"]
        self.assertEqual([(row["net"], row["layers"]) for row in rows],
                         [("+5V", ["F.Cu", "B.Cu"]), ("+5V", ["In2.Cu"]), ("/a|b", ["F.Cu"])])
        self.assertEqual(rows[0]["cells"]["IPC width (mm)"], "0.9492")
        self.assertEqual(rows[0]["cells"]["Trunk (mm)"], "**0.95**")

    def test_violation_lines_and_findings(self):
        first, second = self.report["violations"]
        self.assertEqual((first["type"], first["nets"], first["layer"], first["place"]),
                         ("track_width", ["Net-(D1-K)"], "B.Cu", (125.065, 53.505)))
        self.assertEqual(second["nets"], ["GND", "+5V"])
        self.assertEqual(len(self.report["findings"]), 2)
        self.assertTrue(self.report["findings"][0]["text"].startswith("board as designed: track of +5V 0.3 mm"))
        self.assertEqual(self.report["drc_sentence"], {"own_errors": 3, "own_unconnected": 0, "copy_errors": 5,
                                                       "copy_unconnected": 1})

    def test_a_report_that_is_not_there(self):
        report = rules_data.parse_report(self.scratch.home / "none.md")
        self.assertIn("missing", report)
        self.assertEqual((report["widths"], report["violations"], report["findings"]), ([], [], []))


class Widths(unittest.TestCase):
    """ACCEPTANCE 8: W5 = 3 A, 10 K, 35 um, plane 2.0 in2 at 0.2 mm -> 0.9492 mm; W8 = 20 A, 30 K, 70 um,
    universal -> 10.8830 mm."""

    def setUp(self):
        self.scratch = Scratch()
        self.report = rules_data.parse_report(self.scratch.write("rules_report.md", REPORT))

    def tearDown(self):
        self.scratch.close()

    def rules(self, **nets):
        return {"dt_k": 10.0, "board_mm": 1.6, "plane_area_in2": {"In1.Cu": 2.0}, "nets": nets}

    def test_the_reference_cases_agree_with_themselves(self):
        w5 = inputs(3.0, 10.0, 35.0, plane_layer="In1.Cu", area=2.0, distance=0.2)
        w8 = inputs(20.0, 30.0, 70.0, mode="universal")
        self.assertAlmostEqual(w5["ipc_width_mm"], 0.9492, places=4)
        self.assertAlmostEqual(w8["ipc_width_mm"], 10.8830, places=4)
        rows = rules_data.width_facts({"dt_k": None, "plane_area_in2": {"In1.Cu": 2.0},
                                       "nets": {"A": net(3.0, {"F.Cu": w5}), "B": net(20.0, {"F.Cu": w8})}}, REFERENCE)
        self.assertEqual([row["net"] for row in rows], ["A", "B"])
        for row in rows:
            self.assertLess(abs(row["difference_percent"]), 0.01)
            self.assertEqual(row["notes"], [])
        self.assertAlmostEqual(rows[0]["reference"]["width_mm"], 0.9492, places=4)
        self.assertAlmostEqual(rows[0]["reference"]["dt_eff_k"], 24.454, places=2)
        self.assertEqual(rows[1]["inputs"]["mode"], "universal")

    def test_a_width_that_is_off_shows_its_difference(self):
        wrong = inputs(3.0, 10.0, 35.0, plane_layer="In1.Cu", area=2.0, distance=0.2, width=1.0441)   # 10 % more
        rows = rules_data.width_facts(self.rules(**{"+5V": net(3.0, {"F.Cu": wrong}, trunk=0.5)}), REFERENCE)
        self.assertAlmostEqual(rows[0]["difference_percent"], 10.0, delta=0.05)
        self.assertAlmostEqual(rows[0]["trunk_against_reference_percent"], (0.5 - 0.9492) / 0.9492 * 100, delta=0.05)
        summary = rules_data.width_summary(rows)
        self.assertEqual((summary["rows"], summary["rows_above_5_percent"], summary["trunk_below_reference"],
                          summary["trunk_below_reference_by_more_than_5_percent"]), (1, 1, 1, 1))

    def test_a_width_far_below_a_micrometre_differs_from_its_own_rounding(self):
        # 0.025 A: the reference is 0.00038 mm; stated with four decimals it is 0.0004 mm - 5.7 % more, 0.00002 mm
        tiny = inputs(0.025, 10.0, 35.0)
        self.assertEqual(tiny["ipc_width_mm"], 0.0004)
        rows = rules_data.width_facts(self.rules(V=net(0.025, {"F.Cu": tiny}, trunk=0.1)), REFERENCE)
        self.assertAlmostEqual(rows[0]["difference_percent"], 5.675, delta=0.01)
        self.assertAlmostEqual(rows[0]["difference_mm"], 0.00002, delta=0.000006)
        self.assertTrue(rows[0]["stated_is_reference_rounded"])
        off = inputs(0.025, 10.0, 35.0, width=0.0005)
        rows += rules_data.width_facts(self.rules(W=net(0.025, {"F.Cu": off}, trunk=0.1)), REFERENCE)
        self.assertFalse(rows[1]["stated_is_reference_rounded"])
        summary = rules_data.width_summary(rows)
        self.assertEqual((summary["rows_above_5_percent"], summary["rows_above_5_percent_stated_is_reference_rounded"]),
                         (2, 1))
        self.assertAlmostEqual(summary["largest_difference_mm"], 0.00012, delta=0.00001)
        self.assertEqual(summary["trunk_below_reference"], 0)

    def test_nets_without_a_current_are_left_out_and_missing_inputs_are_said(self):
        rules = self.rules(SIG={"class": "slow_digital", "amps": None, "width_mm": {"F.Cu": 0.2}, "width_inputs": {}},
                           PWR=net(1.0, {"F.Cu": None, "B.Cu": inputs(1.0, 10.0, 35.0)}))
        rows = rules_data.width_facts(rules, REFERENCE)
        self.assertEqual([(row["net"], row["layer"]) for row in rows], [("PWR", "F.Cu"), ("PWR", "B.Cu")])
        self.assertEqual(rows[0]["notes"], ["rules.json states no inputs for this layer"])
        self.assertIsNone(rows[0]["difference_percent"])
        self.assertEqual(rules_data.width_summary(rows)["rows_without_reference"], 1)

    def test_inputs_that_contradict_the_head_are_noted(self):
        given = inputs(2.0, 20.0, 35.0, board=1.0, plane_layer="In3.Cu", area=1.0, distance=0.2)
        rows = rules_data.width_facts(self.rules(X=net(3.0, {"F.Cu": given})), REFERENCE)
        notes = " | ".join(rows[0]["notes"])
        self.assertIn("current of the inputs 2.0 A, of the net 3.0 A", notes)
        self.assertIn("dT of the inputs 20.0 K, of the head 10.0 K", notes)
        self.assertIn("board of the inputs 1.0 mm, of the head 1.6 mm", notes)
        self.assertIn("plane In3.Cu of the inputs is not among the planes of the head", notes)
        self.assertLess(abs(rows[0]["difference_percent"]), 0.05)          # the arithmetic itself still agrees

    def test_the_line_of_the_report_is_read_back_and_recomputed(self):
        with_plane = inputs(3.0, 10.0, 35.0, plane_layer="In1.Cu", area=2.0, distance=0.2)
        without = inputs(3.0, 10.0, 35.0)
        rules = self.rules(**{"+5V": net(3.0, {"F.Cu": with_plane, "B.Cu": with_plane, "In2.Cu": without, "In3.Cu": without},
                                         trunk=0.95)})
        rows = {row["layer"]: row for row in rules_data.width_facts(rules, REFERENCE, self.report)}
        self.assertEqual(rows["F.Cu"]["report"]["differs"], [])
        self.assertEqual(rows["F.Cu"]["report"]["line"], rows["B.Cu"]["report"]["line"])
        self.assertLess(abs(rows["F.Cu"]["report"]["difference_percent"]), 0.01)
        self.assertAlmostEqual(rows["F.Cu"]["report"]["reference_width_mm"], 0.9492, places=4)
        # In2.Cu: the report prints trunk 2.01, rules.json (here) 0.95 -> the columns that differ are named
        self.assertEqual(rows["In2.Cu"]["report"]["differs"], ["Trunk (mm)", "Laid (mm)"])
        self.assertLess(abs(rows["In2.Cu"]["report"]["difference_percent"]), 0.02)
        self.assertIsNone(rows["In3.Cu"]["report"])
        self.assertIn("rules_report.md has no line for this net and layer", rows["In3.Cu"]["notes"])

    def test_a_report_line_with_another_plane_distance_differs(self):
        given = inputs(3.0, 10.0, 35.0, plane_layer="In1.Cu", area=2.0, distance=0.3)
        rules = self.rules(**{"+5V": net(3.0, {"F.Cu": given}, trunk=0.95)})
        row = rules_data.width_facts(rules, REFERENCE, self.report)[0]
        self.assertIn("Plane, distance (mm)", row["report"]["differs"])
        self.assertIn("IPC width (mm)", row["report"]["differs"])

    def test_layers_with_the_same_values_share_a_line(self):
        same = inputs(3.0, 10.0, 35.0)
        other = inputs(3.0, 10.0, 17.5)
        rows = rules_data.width_facts(self.rules(P=net(3.0, {"F.Cu": same, "In1.Cu": other, "B.Cu": same})), REFERENCE)
        groups = rules_data.grouped_widths(rows)
        self.assertEqual([group["layers"] for group in groups], [["F.Cu", "B.Cu"], ["In1.Cu"]])


class Vias(unittest.TestCase):
    """ACCEPTANCE 8: V1 0.2 mm drill, 18 um, 10 K, 3 A -> 3 vias of 1.122 A; V4 0.4 mm, 18 um, 20 K, 20 A -> 9."""

    def test_counts_and_current_per_via(self):
        rules = {"dt_k": 10.0, "nets": {
            "A": net(3.0, {}, via={"diameter": 0.4, "drill": 0.2, "count": 3, "amps_per_via": 1.122,
                                    "smallest": {"diameter": 0.4, "drill": 0.2}, "count_smallest": 3}),
            "B": net(3.0, {}, via={"diameter": 0.6, "drill": 0.3, "count": 2, "amps_per_via": 1.5,
                                    "smallest": {"diameter": 0.4, "drill": 0.2}, "count_smallest": 2}),
            "S": {"class": "slow_digital", "amps": None, "via": {"diameter": 0.6, "drill": 0.3, "count": 1}}}}
        rows = rules_data.via_facts(rules, REFERENCE, plating_um=18.0)
        self.assertEqual([row["net"] for row in rows], ["A", "B"])
        self.assertEqual((rows[0]["reference"]["count"], rows[0]["count_difference"]), (3, 0))
        self.assertLess(abs(rows[0]["amps_per_via_difference_percent"]), 0.1)
        self.assertEqual((rows[1]["reference"]["count"], rows[1]["count_difference"]), (3, -1))       # V3
        self.assertAlmostEqual(rows[1]["amps_per_via_difference_percent"], (1.5 - 1.381) / 1.381 * 100, delta=0.1)
        self.assertEqual(rows[1]["smallest"]["count_difference"], -1)
        summary = rules_data.via_summary(rows)
        self.assertEqual((summary["counts_compared"], summary["counts_that_differ"],
                          summary["smallest_counts_that_differ"]), (2, 1, 1))

    def test_temperature_rise_of_the_rules_is_used(self):
        rules = {"dt_k": 20.0, "nets": {"A": net(20.0, {}, via={"diameter": 0.8, "drill": 0.4, "count": 9,
                                                                 "amps_per_via": 2.245})}}
        row = rules_data.via_facts(rules, REFERENCE, plating_um=18.0)[0]
        self.assertEqual(row["reference"]["count"], 9)                                                # V4
        self.assertLess(abs(row["amps_per_via_difference_percent"]), 0.1)
        self.assertIsNone(row["smallest"])

    def test_a_via_without_a_drill_is_noted_not_raised(self):
        rules = {"dt_k": 10.0, "nets": {"A": net(1.0, {}, via={"diameter": 0.6, "count": 1})}}
        row = rules_data.via_facts(rules, REFERENCE)[0]
        self.assertIsNone(row["reference"])
        self.assertTrue(row["notes"])


def violation(kind, *items, severity="error", description="x"):
    return {"type": kind, "severity": severity, "description": description,
            "items": [{"uuid": uid, "description": text, "pos": {"x": x, "y": y}} for uid, text, x, y in items]}


class Violations(unittest.TestCase):
    def setUp(self):
        self.scratch = Scratch()
        self.report = rules_data.parse_report(self.scratch.write("rules_report.md", REPORT))

    def tearDown(self):
        self.scratch.close()

    def test_only_in_counts(self):
        a = violation("track_width", ("u1", "Track [A] on F.Cu", 1, 1))
        b = violation("clearance", ("u2", "Track [A] on F.Cu", 2, 2), ("u3", "Pad 1 [B] of R1 on F.Cu", 2, 3))
        b_swapped = violation("clearance", ("u3", "Pad 1 [B] of R1 on F.Cu", 2, 3), ("u2", "Track [A] on F.Cu", 2, 2),
                              description="another clearance value")
        self.assertEqual(rules_data.only_in([a, b], [b_swapped]), [a])            # same items, any order, any text
        self.assertEqual(rules_data.only_in([a, a, b], [a]), [a, b])              # counted
        self.assertEqual(rules_data.only_in([a], [a, a]), [])
        other_type = violation("track_dangling", ("u1", "Track [A] on F.Cu", 1, 1))
        self.assertEqual(rules_data.only_in([other_type], [a]), [other_type])

    def test_the_board_itself_has_a_new_uuid_at_every_load(self):
        # 'PCB' (a board without an outline) is the same violation in both reports although KiCad names it by
        # another uuid each time; the uuids of the board file tell which ids mean something
        own = violation("invalid_outline", ("44dfccd6", "PCB", 0.0, 0.0))
        copy = violation("invalid_outline", ("980c4d9e", "PCB", 0.0, 0.0))
        track = violation("track_width", ("u1", "Track [A] on F.Cu", 1, 1))
        self.assertEqual(rules_data.only_in([copy, track], [own]), [copy, track])              # by uuid alone: all new
        self.assertEqual(rules_data.only_in([copy, track], [own], known={"u1"}), [track])
        self.assertEqual(rules_data.only_in([own], [copy], known={"u1"}), [])
        board = self.scratch.write("b.kicad_pcb", '(kicad_pcb (segment (uuid "11111111-2222-3333-4444-555555555555"))\n'
                                                  '(via (tstamp 66666666-7777-8888-9999-aaaaaaaaaaaa)))')
        self.assertEqual(rules_data.uuids_of_file(board), {"11111111-2222-3333-4444-555555555555",
                                                           "66666666-7777-8888-9999-aaaaaaaaaaaa"})
        self.assertEqual(rules_data.uuids_of_file(self.scratch.home / "none.kicad_pcb"), set())

    def test_items_without_a_uuid_are_told_apart_by_text_and_place(self):
        first = violation("isolated_copper", ("", "Zone [GND] on In1.Cu", 5.0, 5.0))
        second = violation("isolated_copper", ("", "Zone [GND] on In1.Cu", 9.0, 5.0))
        self.assertEqual(rules_data.only_in([first, second], [first]), [second])

    def test_describe(self):
        entry = violation("clearance", ("u2", "Track [/a/b] on In2.Cu, length 3.0000 mm", 12.5, 7.25),
                          ("u3", "PTH pad 1 [GND] of J1", 12.6, 7.3), description="Clearance violation")
        row = rules_data.describe(entry, {"u2": "{slash}a{slash}b"}, {"GND": "GND", "/a/b": "{slash}a{slash}b"})
        self.assertEqual(row["nets"], ["/a/b", "GND"])            # by uuid first, by KiCad's text for the pad
        self.assertEqual((row["layer"], row["place"], row["measured"]), ("In2.Cu", [12.5, 7.25], "Clearance violation"))
        self.assertEqual(len(row["places"]), 2)

    def test_named_in_the_table_by_type_net_and_place(self):
        row = {"type": "track_width", "nets": ["Net-(D1-K)"], "layers": ["B.Cu"], "places": [[125.0655, 53.5049]]}
        self.assertEqual(rules_data.named_in_report(row, self.report), {"where": "table", "line": line_of("| track_width")})
        elsewhere = dict(row, places=[[125.1, 53.505]])
        self.assertEqual(rules_data.named_in_report(elsewhere, self.report)["where"], "no")
        other_type = dict(row, type="clearance")
        self.assertEqual(rules_data.named_in_report(other_type, self.report)["where"], "no")
        other_net = dict(row, nets=["GND"])
        self.assertEqual(rules_data.named_in_report(other_net, self.report)["where"], "no")
        second_item = {"type": "clearance", "nets": ["+5V", "GND"], "layers": ["F.Cu"], "places": [[1.0, 1.0], [12.5, 7.25]]}
        self.assertEqual(rules_data.named_in_report(second_item, self.report)["where"], "table")

    def test_one_row_of_the_table_names_one_violation(self):
        # two tracks of one net end at the same place on two layers; the report lists both, the B.Cu row first
        report = {"findings": [], "violations": [
            {"line": 10, "type": "track_width", "nets": ["N"], "layer": "B.Cu", "place": (5.0, 5.0)},
            {"line": 11, "type": "track_width", "nets": ["N"], "layer": "In2.Cu", "place": (5.0, 5.0)}]}
        inner = {"type": "track_width", "nets": ["N"], "layers": ["In2.Cu"], "places": [[5.0, 5.0]]}
        bottom = {"type": "track_width", "nets": ["N"], "layers": ["B.Cu"], "places": [[5.0, 5.0]]}
        used: set = set()
        self.assertEqual(rules_data.named_in_report(inner, report, used), {"where": "table", "line": 11})
        self.assertEqual(rules_data.named_in_report(bottom, report, used), {"where": "table", "line": 10})
        self.assertEqual(used, {10, 11})
        # a third violation there: every row is taken - it is still named, and the answer says the row is shared
        self.assertEqual(rules_data.named_in_report(dict(inner), report, used),
                         {"where": "table", "line": 11, "shared": True})
        # a row of another layer is taken when there is no other, and the answer says which layer the row names
        top = {"type": "track_width", "nets": ["N"], "layers": ["F.Cu"], "places": [[5.0, 5.0]]}
        self.assertEqual(rules_data.named_in_report(top, report, set()),
                         {"where": "table", "line": 10, "other_layer": "B.Cu"})

    def test_named_by_a_finding_only(self):
        row = {"type": "track_width", "nets": ["+5V"], "layers": ["F.Cu"], "places": [[13.0, 24.0]]}
        named = rules_data.named_in_report(row, self.report)
        self.assertEqual((named["where"], named["count"], named["same_layer"]), ("finding", 1, True))
        self.assertEqual(named["nearest_place_mm"], 5.0)                       # (10, 20) -> (13, 24)
        self.assertEqual(named["lines"], [line_of("- board as designed: track of +5V 0.3")])
        usb = {"type": "track_width", "nets": ["+5V_USB"], "layers": ["F.Cu"], "places": [[55.0, 20.0]]}
        named = rules_data.named_in_report(usb, self.report)
        self.assertEqual((named["where"], named["lines"], named["same_layer"]),
                         ("finding", [line_of("- board as designed: track of +5V_USB")], False))
        self.assertEqual(rules_data.named_in_report(dict(row, nets=["5V"]), self.report)["where"], "no")


BOARD = """(kicad_pcb (version 20241229) (generator "pcbnew")
  (net 0 "")
  (net 1 "GND")
  (net 2 "+5V")
  (net 3 "/a{slash}b")
  (net 4 "unconnected-(U1-Pad3)")
  (footprint "R" (pad "1" smd rect (net 2 "+5V")))
)
"""


class Classes(unittest.TestCase):
    def setUp(self):
        self.scratch = Scratch()
        self.board = self.scratch.write("demo.kicad_pcb", BOARD)

    def tearDown(self):
        self.scratch.close()

    def test_counts_against_the_board_file(self):
        classes = {"nets": {"GND": {"class": "gnd", "reason": "ground: net name GND", "evidence": ["net name GND"],
                                    "confidence": "high"},
                            "+5V": {"class": "power_rail", "reason": " ", "evidence": [], "confidence": "low"},
                            "/a/b": {"class": "mystery", "reason": "r", "evidence": ["e"], "confidence": "low"},
                            "GHOST": {"class": "analog", "reason": "r", "evidence": ["e"], "confidence": "high"}},
                   "findings": ["one"]}
        path = self.scratch.write("classes.json", json.dumps(classes))
        facts = rules_data.class_facts(self.board, path, ["gnd", "power_rail", "analog"])
        self.assertEqual((facts["board_file"], facts["classes_json"], facts["classified"], facts["with_reason"]),
                         (4, 4, 2, 1))
        self.assertEqual(facts["not_classified"], ["unconnected-(U1-Pad3)"])
        self.assertEqual(facts["not_on_board"], ["GHOST"])
        self.assertEqual(facts["not_of_the_eleven"], ["/a/b"])
        self.assertEqual(facts["no_reason"], ["+5V"])
        self.assertEqual(facts["no_evidence"], ["+5V"])
        self.assertEqual(facts["per_class"], {"analog": 1, "gnd": 1, "mystery": 1, "power_rail": 1})
        self.assertEqual(facts["confidence"], {"high": 2, "low": 2})
        self.assertEqual(facts["findings_of_classify"], 1)

    def test_no_classes_file(self):
        facts = rules_data.class_facts(self.board, self.scratch.home / "none.json", ["gnd"])
        self.assertEqual(facts["board_file"], 4)
        self.assertIsNone(facts["classes_json"])
        self.assertIn("missing", facts)

    def test_the_eleven_of_the_knowledge_base(self):
        names = rules_data.eleven(ROOT / "knowledge" / "preferences.yaml")
        self.assertEqual(len(names), 11)
        self.assertEqual(names[0], "gnd")
        self.assertIn("diff_pair", names)


class InputFolder(unittest.TestCase):
    def setUp(self):
        self.scratch = Scratch()

    def tearDown(self):
        self.scratch.close()

    def test_changes_of_a_folder(self):
        self.scratch.write("p/a.kicad_pcb", "one")
        self.scratch.write("p/sub/b.kicad_sch", "two")
        self.scratch.write("p/_holdout/secret.kicad_pcb", "never read")
        before = rules_data.folder_state(self.scratch.home / "p")
        self.assertEqual(sorted(before), ["a.kicad_pcb", "sub/b.kicad_sch"])       # the holdout folder is not entered
        self.assertEqual(rules_data.state_changes(before, rules_data.folder_state(self.scratch.home / "p")), [])
        self.scratch.write("p/a.kicad_pcb", "ONE")
        (self.scratch.home / "p" / "sub" / "b.kicad_sch").unlink()
        self.scratch.write("p/fp-info-cache", "x")
        after = rules_data.folder_state(self.scratch.home / "p")
        self.assertEqual(rules_data.state_changes(before, after),
                         ["changed: a.kicad_pcb", "removed: sub/b.kicad_sch", "new: fp-info-cache"])


def fake_run(report_text: str, rules: dict, classes: dict, exit_code: int = 0):
    """Stands in for `pcbx rules`: writes a run folder the way the command does."""
    def run_rules(board, out_dir, log, timeout=0.0, extra=()):
        out_dir = Path(out_dir)
        out_dir.mkdir(parents=True)
        shutil.copyfile(board, out_dir / Path(board).name)
        (out_dir / "rules_report.md").write_text(report_text, encoding="utf-8")
        (out_dir / "rules.json").write_text(json.dumps(rules), encoding="utf-8")
        (out_dir / "classes.json").write_text(json.dumps(classes), encoding="utf-8")
        (out_dir / "run.json").write_text(json.dumps({"versions": {"pcbx": "0.0", "kicad": "9"}, "exit_code": exit_code}),
                                          encoding="utf-8")
        Path(log).write_text("pcbx rules: done\n", encoding="utf-8")
        return {"command": "python -m pcbx rules demo", "exit_code": exit_code, "seconds": 1.5, "ended_at_limit": False,
                "limit_s": timeout, "log_tail": ["pcbx rules: done"]}
    return run_rules


class OneBoard(unittest.TestCase):
    def setUp(self):
        self.scratch = Scratch()
        self.board = self.scratch.write("project/demo.kicad_pcb", BOARD)
        self.real = rules_data.run_rules
        with_plane = inputs(3.0, 10.0, 35.0, plane_layer="In1.Cu", area=2.0, distance=0.2)
        self.rules = {"profile": "jlcpcb", "dt_k": 10.0, "board_mm": 1.6, "planes": ["In1.Cu"],
                      "plane_area_in2": {"In1.Cu": 2.0}, "netclasses": [], "custom_rules": [{"name": "r"}],
                      "findings": ["f1", "f2"], "drc": {"before": {"errors": 3}, "after": {"errors": 5}, "new": 2},
                      "nets": {"+5V": net(3.0, {"F.Cu": with_plane, "B.Cu": with_plane}, trunk=0.95),
                               "GND": {"class": "gnd", "amps": None, "width_inputs": {}}}}
        self.classes = {"nets": {name: {"class": "gnd", "reason": "r", "evidence": ["e"], "confidence": "high"}
                                 for name in ("GND", "+5V", "/a/b", "unconnected-(U1-Pad3)")}}

    def tearDown(self):
        rules_data.run_rules = self.real
        self.scratch.close()

    def test_a_record_without_kicad(self):
        rules_data.run_rules = fake_run(REPORT, self.rules, self.classes)
        record = rules_data.board_data("demo", self.board, self.scratch.home / "work", keep_dir=self.scratch.home / "keep",
                                       reference_path=ROOT / "bench" / "reference_calc.py",
                                       preferences_path=ROOT / "knowledge" / "preferences.yaml", run_drc=False)
        self.assertEqual(record["run"]["exit_code"], 0)
        self.assertEqual((record["input_changes"], record["copy_board_identical"]), ([], True))
        self.assertEqual((record["nets"]["board_file"], record["nets"]["classified"], record["nets"]["with_current"],
                          record["nets"]["rules_json"]), (4, 4, 1, 2))
        self.assertEqual([(row["net"], row["layer"]) for row in record["widths"]], [("+5V", "F.Cu"), ("+5V", "B.Cu")])
        self.assertEqual(record["widths"][0]["report"]["differs"], [])
        self.assertEqual(record["vias"][0]["reference"]["count"], 3)
        self.assertEqual(record["engine"]["custom_rules_written"], 1)
        self.assertEqual(record["pcbx_own_drc"]["new"], 2)
        self.assertIsNone(record["drc"])
        self.assertEqual(record["report"]["violation_lines"], 2)
        kept = sorted(path.name for path in (self.scratch.home / "keep").iterdir())
        self.assertEqual(kept, ["classes.json", "pcbx_rules.log", "rules.json", "rules_report.md", "run.json"])
        data = rules_data.merge([record], {"started": "t0", "finished": "t1"})
        self.assertEqual(data["boards"][0]["widths_summary"]["rows"], 2)
        text = rules_data.markdown(data)
        self.assertIn("| demo | 0 | 1.5 |", text)
        self.assertIn("`+5V`", text)
        self.assertIn("F.Cu, B.Cu", text)
        self.assertIn("This file holds no verdict", text)
        for word in ("PASS", "FAIL", "passed", "failed", "accepted", "rejected"):
            self.assertNotIn(word, text)

    def test_an_input_the_command_changed_is_reported(self):
        inner = fake_run(REPORT, self.rules, self.classes)

        def run_and_touch(board, out_dir, log, timeout=0.0, extra=()):
            result = inner(board, out_dir, log, timeout, extra)
            (Path(board).parent / "fp-info-cache").write_text("left behind", encoding="utf-8")
            return result

        rules_data.run_rules = run_and_touch
        record = rules_data.board_data("demo", self.board, self.scratch.home / "work", run_drc=False)
        self.assertEqual(record["input_changes"], ["new: fp-info-cache"])
        text = rules_data.markdown(rules_data.merge([record]))
        self.assertIn("NO: 1 files", text)
        self.assertIn("input folder new: fp-info-cache", text)

    def test_a_run_that_failed_still_gives_a_record(self):
        def nothing(board, out_dir, log, timeout=0.0, extra=()):
            Path(log).write_text("Traceback ...\nValueError: boom\n", encoding="utf-8")
            return {"command": "python -m pcbx rules demo", "exit_code": 1, "seconds": 0.4, "ended_at_limit": False,
                    "limit_s": timeout, "log_tail": ["Traceback ...", "ValueError: boom"]}

        rules_data.run_rules = nothing
        record = rules_data.board_data("demo", self.board, self.scratch.home / "work", run_drc=False)
        self.assertEqual(record["run"]["exit_code"], 1)
        self.assertEqual((record["widths"], record["vias"]), ([], []))
        self.assertIn("no readable rules.json: no widths, no vias", record["notes"])
        self.assertIn("the run folder holds no copy of the board", record["notes"])
        self.assertIsNone(record["nets"]["classes_json"])
        text = rules_data.markdown(rules_data.merge([record]))
        self.assertIn("| demo | 1 | 0.4 |", text)
        self.assertIn("ValueError: boom", text)

    def test_no_board_file(self):
        record = rules_data.board_data("ghost", self.scratch.home / "none.kicad_pcb", self.scratch.home / "work")
        self.assertIsNone(record["run"])
        self.assertTrue(record["notes"][0].startswith("no board file"))
        self.assertIn("| ghost |", rules_data.markdown(rules_data.merge([record])))


class Markdown(unittest.TestCase):
    def record(self, additional):
        own = {"errors": 3, "errors_by_type": {"clearance": 3}, "warnings": 1, "warnings_by_type": {"x": 1},
               "unconnected": 0, "unconnected_by_net": {}}
        copy = {"errors": 3 + len(additional), "errors_by_type": {"clearance": 3, "track_width": len(additional)},
                "warnings": 1, "warnings_by_type": {"x": 1}, "unconnected": 2, "unconnected_by_net": {"GND": 2}}
        return {"board": "demo", "run": {"exit_code": 0, "seconds": 2.0}, "nets": {"board_file": 4},
                "widths": [], "vias": [], "notes": [], "input_changes": [], "input_changes_after_drc": [],
                "drc": {"own": own, "copy": copy, "additional": additional, "gone": [], "missing": None,
                        "named": {"table": 1, "finding": 1, "no": len(additional) - 2},
                        "own_has": {"kicad_pro": True, "kicad_dru": False},
                        "copy_has": {"kicad_pro": True, "kicad_dru": True}},
                "pcbx_own_drc": {"before": {"errors": 3}, "after": {"errors": 3 + len(additional)}, "new": len(additional)}}

    def additional(self, count):
        rows = []
        for index in range(count):
            named = ({"where": "table", "line": 27} if index == 0 else
                     {"where": "finding", "lines": [19, 20, 21, 22], "count": 4, "same_layer": False,
                      "nearest_place_mm": 1.25} if index == 1 else {"where": "no"})
            rows.append({"type": "track_width", "nets": ["+5V"], "layer": "F.Cu", "layers": ["F.Cu"],
                         "place": [10.0 + index, 20.0], "places": [[10.0 + index, 20.0]],
                         "measured": "Track width (min 0.95 mm; actual 0.3 mm)", "items": ["Track [+5V] on F.Cu"],
                         "named": named, "warning_under_own_rules": index == 2})
        return rows

    def test_every_additional_violation_is_listed(self):
        text = rules_data.markdown(rules_data.merge([self.record(self.additional(4))]))
        self.assertIn("| demo | project | project + rules | 3 | 7 | 4 | 1 | 1 | 2 | 0 | 0 | 2 | 1 | 1 | 3 | 7 | 4 |", text)
        self.assertIn("| demo | track_width | 0 | 4 | +4 | yes |", text)
        self.assertIn("| demo | clearance | 3 | 3 | 0 | yes |", text)
        self.assertEqual(text.count("| demo | track_width | `+5V` | F.Cu |"), 4)
        self.assertIn("(10, 20) | Track width (min 0.95 mm; actual 0.3 mm) | Track [+5V] on F.Cu | no | table, line 27 |", text)
        self.assertIn("finding, line 19, 20, 21 (+1 more); another layer; nearest place printed 1.25 mm away", text)
        self.assertIn("| yes | no |", text)                                 # the third: a warning before, not named
        self.assertIn("`GND` 0 -> 2", text)

    def test_a_limit_says_what_it_leaves_out(self):
        text = rules_data.markdown(rules_data.merge([self.record(self.additional(5))]), violation_limit=2)
        self.assertEqual(text.count("| demo | track_width | `+5V` | F.Cu |"), 2)
        self.assertIn("`demo`: 3 of 5 left out here (all are in the .json)", text)

    def test_counts_at_the_cap_of_kicads_report_read_at_least(self):
        record = self.record(self.additional(3))
        record["drc"]["copy"]["errors_by_type"] = {"clearance": 499, "track_width": 199, "via_dangling": 198}
        record["drc"]["copy"]["errors"] = 896
        record["drc"]["copy"]["unconnected"] = 499
        record["drc"]["own"]["errors_by_type"] = {"clearance": 498}
        record["drc"]["own"]["errors"] = 498
        record["drc"]["own"]["warnings_by_type"] = {"lib_footprint_mismatch": 150, "silk_overlap": 199}
        self.assertEqual(rules_data.capped_types(record["drc"]["copy"]), ["clearance", "track_width", "unconnected"])
        self.assertEqual(rules_data.capped_types(record["drc"]["own"]), ["silk_overlap"])       # a warning: no error count
        self.assertEqual(rules_data.capped_types(None), [])
        data = rules_data.merge([record])
        self.assertEqual(data["boards"][0]["drc"]["at_cap"],
                         {"own": ["silk_overlap"], "copy": ["clearance", "track_width", "unconnected"]})
        text = rules_data.markdown(data)
        self.assertIn("| demo | project | project + rules | 498 | at least 896 | at least 3 | 1 | 1 | 1 | 0 | 0 | at least 499 |",
                      text)
        self.assertIn("| demo | clearance | 498 | at least 499 | +1 (a list is full) | yes |", text)
        self.assertIn("| demo | track_width | 0 | at least 199 | +199 (a list is full) | yes |", text)
        self.assertIn("| demo | via_dangling | 0 | 198 | +198 | yes |", text)

    def test_a_board_whose_drc_could_not_run(self):
        record = self.record([])
        record["drc"] = {"own": None, "copy": None, "additional": [], "gone": [], "named": {"table": 0, "finding": 0, "no": 0},
                         "missing": "DRC under the board's own rules: KiCad crashed"}
        text = rules_data.markdown(rules_data.merge([record]))
        self.assertIn("| demo | - | - | - | - | - | - | - | - | - | - | - | - | - | 3 | 3 | 0 |", text)
        self.assertIn("- `demo`: DRC under the board's own rules: KiCad crashed", text)


@unittest.skipIf(QUICK, "starts KiCad")
class SameBoardTwoRuleSets(unittest.TestCase):
    """boards/synth_led_2layer under its own rules (none: KiCad's defaults) and beside a rules file that asks for
    tracks of 5 mm: every track of the board is an additional track_width error, nothing is gone."""

    def setUp(self):
        self.scratch = Scratch()
        source = ROOT / "boards" / "synth_led_2layer" / "synth_led_2layer.kicad_pcb"
        self.board = self.scratch.home / "original" / source.name
        self.board.parent.mkdir(parents=True)
        shutil.copyfile(source, self.board)
        self.copy = self.scratch.home / "copy"
        self.copy.mkdir()
        (self.copy / (source.stem + ".kicad_dru")).write_text(
            '(version 1)\n(rule "pcbx width test"\n  (condition "A.Type == \'track\'")\n'
            '  (constraint track_width (min 5mm)))\n', encoding="utf-8")

    def tearDown(self):
        self.scratch.close()

    def test_additional_violations_with_net_layer_and_place(self):
        before = rules_data.folder_state(self.board.parent)
        facts = rules_data.drc_facts(self.board, self.copy, self.scratch.home / "work", {"violations": [], "findings": []})
        self.assertIsNone(facts["missing"])
        self.assertEqual(facts["own_has"], {"kicad_pro": False, "kicad_dru": False})
        self.assertEqual(facts["copy_has"], {"kicad_pro": False, "kicad_dru": True})
        self.assertEqual(facts["own"]["errors_by_type"].get("track_width", 0), 0)
        count = facts["copy"]["errors_by_type"].get("track_width", 0)
        self.assertGreater(count, 0)
        self.assertEqual(facts["copy"]["errors"] - facts["own"]["errors"], len(facts["additional"]) - len(facts["gone"]))
        self.assertEqual(facts["additional_by_type"], {"track_width": count})
        self.assertEqual(facts["named"], {"table": 0, "finding": 0, "no": count})
        first = facts["additional"][0]
        self.assertTrue(first["net"])
        self.assertIn(".Cu", first["layer"])
        self.assertEqual(len(first["place"]), 2)
        self.assertIn("5.0000 mm", first["measured"])
        self.assertEqual(rules_data.state_changes(before, rules_data.folder_state(self.board.parent)), [])
        # the same violation, named by a report: found in its table by type, net and place
        report = {"findings": [], "violations": [{"line": 7, "type": "track_width", "nets": [first["net"]],
                                                  "layer": first["layer"], "place": tuple(first["place"])}]}
        self.assertEqual(rules_data.named_in_report(first, report), {"where": "table", "line": 7})


@unittest.skipUnless(os.name == "nt", "a Windows job object")
class ACommandAndWhatItStarted(unittest.TestCase):
    """DECISIONS.md D-209: `pcbx rules` is started in a job object of its own and, at its limit, ended through that
    job - the command and everything it started, nothing looked up, nothing else touched."""

    def test_what_the_command_started_ends_with_it(self):
        import subprocess
        import time
        scratch = ROOT / "tmp" / "checker-b" / f"batch_job_{uuid.uuid4().hex[:8]}"
        scratch.mkdir(parents=True)
        beat = scratch / "beat.txt"
        grandchild = ("import sys, time\n"
                      "while True:\n"
                      "    open(sys.argv[1], 'a').write('x')\n"
                      "    time.sleep(0.1)\n")
        child = ("import subprocess, sys, time\n"
                 f"subprocess.Popen([sys.executable, '-c', {grandchild!r}, sys.argv[1]])\n"
                 "time.sleep(60)\n")
        process, job = rules_data._start_in_job([sys.executable, "-c", child, str(beat)])
        try:
            self.assertIsNotNone(job)
            deadline = time.time() + 60.0
            while time.time() < deadline and not (beat.is_file() and beat.stat().st_size > 0):
                time.sleep(0.1)
            self.assertGreater(beat.stat().st_size, 0)                    # the grandchild runs ...
            rules_data._end_job(process, job)
            self.assertIsNotNone(process.poll())                          # ... the command has ended ...
            time.sleep(1.0)
            written = beat.stat().st_size
            time.sleep(1.5)
            self.assertEqual(beat.stat().st_size, written)                # ... and what it started with it
        finally:
            from pcbx import kicad
            kicad.end_child(process, job)
            kicad.close_job(job)
            shutil.rmtree(scratch, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
