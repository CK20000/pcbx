"""
Tests of pcbx.checker.drc, pcbx.checker.regress and the exit-code convention (task K-201).

Cases of the owner's notes reproduced here with the CHECKER's own code:
    CASE-001  a fix that opens another net is not a fix           compare_opens, and the gate rejects the step
    CASE-004  a failed check is exit code 1, not a crash          cli_check: 0 / 1 / 2, no traceback
    CASE-024  "one piece" was not enough: area was lost           compare_regions
    CASE-025  61 open connections (48 nets) after place-all-then-route; 326 before routing
    CASE-031  the rules DRC enforces are in the .kicad_dru        0 errors with it, more than 500 without

Tests that start KiCad are skipped with `run_tests.py --quick` (PCBX_QUICK=1).
"""
from __future__ import annotations

import ast
import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import unittest
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

import pcbx.checker as checker                                   # noqa: E402
from pcbx.board import Board                                     # noqa: E402
from pcbx.checker import drc, gate, regress                      # noqa: E402

QUICK = os.environ.get("PCBX_QUICK") == "1"
CHECKPOINTS = ROOT / "boards" / "h743_fc_checkpoints"
MASTER = ROOT / "boards" / "h743_fc" / "H743_FC.kicad_pcb"
LED = ROOT / "boards" / "synth_led_2layer" / "synth_led_2layer.kicad_pcb"


class Work:
    """A scratch folder in ES/tmp/checker that is removed afterwards."""

    def __enter__(self) -> Path:
        self.path = ROOT / "tmp" / "checker" / f"test_{uuid.uuid4().hex[:8]}"
        self.path.mkdir(parents=True)
        return self.path

    def __exit__(self, *_exc):
        shutil.rmtree(self.path, ignore_errors=True)


def listing(folder: Path):
    return sorted((p.relative_to(folder).as_posix(), p.stat().st_size, p.stat().st_mtime_ns)
                  for p in folder.rglob("*") if p.is_file())


def open_item(net: str, a: str = "Pad 1", b: str = "Pad 2") -> dict:
    return {"description": "Missing connection between items", "severity": "error", "type": "unconnected_items",
            "items": [{"description": f"{a} [{net}] of R1 on F.Cu", "uuid": "a", "pos": {"x": 1.0, "y": 2.0}},
                      {"description": f"{b} [{net}] of R2 on F.Cu", "uuid": "b", "pos": {"x": 3.0, "y": 4.0}}]}


# ============================================================================================ pure functions
class OpensPerNet(unittest.TestCase):
    def test_counts_sum_to_kicads_count(self):
        report = {"unconnected_items": [open_item("/A"), open_item("/A"), open_item("GND"), open_item("/B")]}
        counts = drc.opens_by_net(report)
        self.assertEqual(counts, {"/A": 2, "/B": 1, "GND": 1})
        self.assertEqual(sum(counts.values()), len(report["unconnected_items"]))

    def test_excluded_items_are_not_counted(self):
        excluded = dict(open_item("/A"), excluded=True)
        self.assertEqual(drc.opens_by_net({"unconnected_items": [excluded, open_item("/B")]}), {"/B": 1})

    def test_net_names_with_brackets_and_escapes(self):
        # the board file spells a slash inside a label as {slash}; KiCad's message shows the plain slash
        names = {"/BUS[3]": "/BUS[3]", "/A/B": "/A{slash}B", "GND": "GND", "Net-(U1-IN+)": "Net-(U1-IN+)"}
        report = {"unconnected_items": [
            open_item("/BUS[3]"), open_item("/A/B"), open_item("Net-(U1-IN+)"),
            {"items": [{"description": "Zone 'pour [GND]' [/A/B] on F.Cu, priority 2", "uuid": "z1"},
                       {"description": "Pad 3 [/A/B] of U1 on F.Cu", "uuid": "p3"}]}]}
        self.assertEqual(drc.opens_by_net(report, names=names),
                         {"/A{slash}B": 2, "/BUS[3]": 1, "Net-(U1-IN+)": 1})
        self.assertEqual(drc.unescape("/A{slash}B{space}C"), "/A/B C")

    def test_an_item_nobody_can_name_is_still_counted(self):
        report = {"unconnected_items": [{"items": [{"description": "something new", "uuid": "x"}]}]}
        self.assertEqual(drc.opens_by_net(report, names={"GND": "GND"}), {drc.UNKNOWN_NET: 1})

    def test_the_uuid_of_an_item_names_its_net_exactly(self):
        board = Board.load(LED)
        track = board.tracks[0]
        pad = next(p for p in board.pads() if p.net and p.net != track.net)
        report = {"unconnected_items": [
            {"items": [{"description": "not readable", "uuid": track.uuid}, {"description": "", "uuid": "?"}]},
            {"items": [{"description": "not readable", "uuid": pad.node.value("uuid")}]}]}
        counts = drc.opens_by_net(report, board=board)
        self.assertEqual(counts, dict(sorted({track.net: 1, pad.net: 1}.items())))

    def test_net_names_are_read_from_the_board_file(self):
        names = drc.net_names_of_file(LED)
        self.assertEqual(sorted(names.values()), sorted(Board.load(LED).nets()))

    def test_scored_types_equal_the_frozen_scoring_script(self):
        tree = ast.parse((ROOT / "bench" / "score.py").read_text(encoding="utf-8"))
        frozen = None
        for node in ast.walk(tree):
            if isinstance(node, ast.Assign) and getattr(node.targets[0], "id", "") == "SCORED_TYPES":
                frozen = frozenset(ast.literal_eval(node.value.args[0]))
        self.assertIsNotNone(frozen)
        self.assertEqual(drc.SCORED_TYPES, frozen)

    def test_k_027_the_types_kicad_does_not_repeat_are_one_list_and_none_of_them_is_scored(self):
        self.assertEqual(drc.NOT_REPEATED_TYPES, frozenset({"invalid_outline"}))
        self.assertFalse(drc.NOT_REPEATED_TYPES & drc.SCORED_TYPES)
        # the copies: the engine's (pcbx.power.regions) and the feature measures' (bench/features) - one list
        for file, name in (("pcbx/power/regions.py", "NOT_OF_COPPER"), ("bench/features/measures.py", "NOT_REPEATED_TYPES")):
            found = None
            for node in ast.walk(ast.parse((ROOT / file).read_text(encoding="utf-8"))):
                if isinstance(node, ast.Assign) and getattr(node.targets[0], "id", "") == name:
                    found = frozenset(ast.literal_eval(node.value))
            self.assertEqual(found, drc.NOT_REPEATED_TYPES, f"{file} {name}")


class CompareOpens(unittest.TestCase):
    def test_case_001_same_total_one_net_closed_another_newly_open(self):
        # the IMU2_CS track closed its own net and cut the 3V3_MCU link: 76 before, 76 after
        before = {"unconnected_items": [open_item("/IMU2_CS")] + [open_item("/OTHER")] * 75}
        after = {"unconnected_items": [open_item("/3V3_MCU")] + [open_item("/OTHER")] * 75}
        result = regress.compare_opens(before, after)
        self.assertEqual((result["total_before"], result["total_after"]), (76, 76))
        self.assertEqual(result["new_open_nets"], ["/3V3_MCU"])
        self.assertEqual(result["closed_nets"], ["/IMU2_CS"])
        self.assertEqual(result["fully_closed_nets"], ["/IMU2_CS"])
        self.assertFalse(result["ok"])

    def test_a_net_that_was_open_and_lost_a_further_link_is_caught(self):
        # mid-routing the supply net still had open ends of its own: its count goes up, it does not appear
        result = regress.compare_opens({"/3V3_MCU": 2, "/IMU2_CS": 1}, {"/3V3_MCU": 3})
        self.assertEqual(result["new_open_nets"], ["/3V3_MCU"])
        self.assertEqual(result["by_net"], {"/3V3_MCU": [2, 3], "/IMU2_CS": [1, 0]})
        self.assertFalse(result["ok"])

    def test_progress_without_regression_is_ok(self):
        result = regress.compare_opens({"unconnected_by_net": {"/A": 3, "/B": 1}},
                                       {"unconnected_by_net": {"/A": 1}})
        self.assertTrue(result["ok"])
        self.assertEqual(result["new_open_nets"], [])
        self.assertEqual(result["closed_nets"], ["/A", "/B"])
        self.assertEqual(result["fully_closed_nets"], ["/B"])

    def test_all_input_forms_are_read(self):
        as_list = ["/A", "/A", "/B"]
        self.assertEqual(regress.opens_of(as_list), {"/A": 2, "/B": 1})
        self.assertEqual(regress.opens_of({"/A": 2, "/B": 0}), {"/A": 2})
        self.assertEqual(regress.opens_of(None), {})
        self.assertTrue(regress.compare_opens(as_list, {"/A": 2, "/B": 1})["ok"])

    def test_n_018_a_list_cut_off_at_499_is_not_compared_as_it_is(self):
        # KiCad lists 499 unconnected items of each state. The input's list does not reach net /Z9; after the run
        # closed /A, /Z9 moves into the list: by the lists it "became open". The copper says otherwise.
        g4 = ROOT / "boards" / "synth_g4_6layer" / "synth_g4_6layer.kicad_pcb"
        cut = {"unconnected": True, "types": []}
        with Work() as work:
            board = Board.load(g4)
            board.strip_routing()
            unrouted = board.save(work / "before.kicad_pcb")
            board.add_track("/AIN1", "F.Cu", (106.0, 108.0), (113.0, 108.0), 0.2)       # J2.1 - R3.1: one net closed
            routed = board.save(work / "after.kicad_pcb")
            before = {"unconnected": 499, "unconnected_by_net": {"/A": 2, "GND": 497}, "capped": cut,
                      "filled_board": unrouted}
            after = {"unconnected": 499, "unconnected_by_net": {"/Z9": 2, "GND": 497}, "capped": cut,
                     "filled_board": routed}
            as_they_are = regress.compare_opens(before["unconnected_by_net"], after["unconnected_by_net"])
            self.assertEqual(as_they_are["new_open_nets"], ["/Z9"])               # what fooled a gate (B-308)
            result = regress.compare_opens(before, after)
            self.assertTrue(result["ok"])
            self.assertEqual(result["new_open_nets"], [])
            self.assertEqual(result["closed_nets"], ["/AIN1"])
            self.assertIn("the copper itself", result["from"])
            self.assertTrue(result["reliable"])
            self.assertEqual(result["total_before"] - result["total_after"], 1)
            # the other way round the copper shows the net that a run opened although no list names it
            self.assertEqual(regress.compare_opens(after, before)["new_open_nets"], ["/AIN1"])
            # without the filled boards the lists are all there is: compared as they are, and said so
            blind = regress.compare_opens(dict(before, filled_board=None), dict(after, filled_board=None))
            self.assertFalse(blind["reliable"])
            self.assertIn("cut off", blind["from"])
            # and the gate does not decide HR-OUT-02 on such numbers alone: not judged, verdict not ok
            verdict = gate(None, None, None, None, {}, before_drc=dict(before, filled_board=None, errors_by_type={}),
                           after_drc=dict(after, filled_board=None, errors_by_type={}))
            status = {rule["id"]: rule for rule in verdict["hard_rules"]}
            self.assertEqual(status["HR-OUT-02"]["status"], "not_applicable")
            self.assertIn("NOT JUDGED", status["HR-OUT-02"]["detail"])
            self.assertFalse(verdict["ok"])
            self.assertEqual([entry["rule"] for entry in verdict["not_judged"]], ["HR-OUT-02"])
            self.assertEqual(verdict["breaks"], [])


class CompareErrors(unittest.TestCase):
    def test_errors_are_compared_per_type(self):
        # two clearance errors fewer do not pay for one new short (HR-OUT-03: per violation type)
        result = regress.compare_errors({"errors_by_type": {"clearance": 3}},
                                        {"errors_by_type": {"clearance": 1, "shorting_items": 1}})
        self.assertFalse(result["ok"])
        self.assertEqual(result["added"], {"shorting_items": [0, 1]})
        self.assertEqual(result["removed"], {"clearance": [3, 1]})
        self.assertEqual(result["new_errors"], 1)
        self.assertTrue(regress.compare_errors({"clearance": 3}, {"clearance": 3})["ok"])
        self.assertTrue(regress.compare_errors({"clearance": 3}, {"clearance": 4}, types=["track_width"])["ok"])

    def test_k_027_a_type_kicad_does_not_repeat_is_not_compared_where_the_input_has_it_already(self):
        # buspirate5: six checks of ONE saved board count `invalid_outline` 8, 8, 9, 8, 8, 9 (its outline is malformed)
        before, after = {"invalid_outline": 8, "clearance": 3}, {"invalid_outline": 9, "clearance": 3}
        plain = regress.compare_errors(before, after)                      # nothing handed in: compared like any other
        self.assertEqual((plain["ok"], plain["added"], plain["not_compared"]), (False, {"invalid_outline": [8, 9]}, {}))
        apart = regress.compare_errors(before, after, not_repeated=drc.NOT_REPEATED_TYPES)
        self.assertEqual((apart["ok"], apart["added"], apart["removed"], apart["new_errors"]), (True, {}, {}, 0))
        self.assertEqual(apart["not_compared"], {"invalid_outline": [8, 9]})
        self.assertEqual((apart["total_before"], apart["total_after"]), (11, 12))         # KiCad's totals stay KiCad's
        fewer = regress.compare_errors(after, before, not_repeated=drc.NOT_REPEATED_TYPES)
        self.assertEqual((fewer["removed"], fewer["not_compared"]), ({}, {"invalid_outline": [9, 8]}))
        gone = regress.compare_errors(before, {"clearance": 3}, not_repeated=drc.NOT_REPEATED_TYPES)
        self.assertEqual((gone["removed"], gone["not_compared"]), ({}, {"invalid_outline": [8, 0]}))
        # a count that is the same is not named, and a type beside it is compared as ever
        mixed = regress.compare_errors({"invalid_outline": 8, "clearance": 3}, {"invalid_outline": 8, "clearance": 4},
                                       not_repeated=drc.NOT_REPEATED_TYPES)
        self.assertEqual((mixed["ok"], mixed["added"], mixed["not_compared"]), (False, {"clearance": [3, 4]}, {}))
        # FROM NONE TO SOME IT IS COMPARED: a sound outline counts 0 in every check - a result with one has one more
        broken = regress.compare_errors({"clearance": 3}, {"invalid_outline": 1, "clearance": 3},
                                        not_repeated=drc.NOT_REPEATED_TYPES)
        self.assertEqual((broken["ok"], broken["added"], broken["not_compared"]), (False, {"invalid_outline": [0, 1]}, {}))


def region(net, layer, pieces, area, pads=("U1.1", "U1.2"), vias=("10.0000,10.0000",)):
    return {"net": net, "layer": layer, "pieces": pieces, "area_mm2": area, "pads": list(pads), "vias": list(vias),
            "zones": [f"L4_{net.strip('/')}"]}


class CompareRegions(unittest.TestCase):
    def test_case_024_equal_pieces_but_a_smaller_region(self):
        before = [region("/10V_RAW", "In3.Cu", 1, 41.30), region("/VBAT", "In3.Cu", 1, 120.00)]
        after = [region("/10V_RAW", "In3.Cu", 1, 40.80), region("/VBAT", "In3.Cu", 1, 120.00)]
        result = regress.compare_regions(before, after)
        self.assertFalse(result["ok"])
        self.assertEqual([c["region"] for c in result["changed"]], ["/10V_RAW @ In3.Cu"])
        self.assertEqual(result["changed"][0]["pieces"], [1, 1])
        self.assertIn("area 41.30 -> 40.80 mm2 (-0.50)", result["changed"][0]["what"])
        # the step declared that it changes this region: reported, not blocking
        for declared in (["/10V_RAW @ In3.Cu"], ["/10V_RAW"], [("/10V_RAW", "In3.Cu")], ["L4_10V_RAW"]):
            declared_result = regress.compare_regions(before, after, declared=declared)
            self.assertTrue(declared_result["ok"], declared)
            self.assertEqual(len(declared_result["changed"]), 1)
        self.assertFalse(regress.compare_regions(before, after, declared=["/VBAT"])["ok"])

    def test_area_tolerance_is_the_hard_rule_value(self):
        before, same = [region("/5V", "In3.Cu", 1, 50.000)], [region("/5V", "In3.Cu", 1, 50.009)]
        result = regress.compare_regions(before, same)
        self.assertTrue(result["ok"])
        self.assertEqual(result["changed"], [])
        self.assertEqual(result["area_tolerance_mm2"], 0.01)
        self.assertFalse(regress.compare_regions(before, [region("/5V", "In3.Cu", 1, 50.02)])["ok"])

    def test_more_pieces_is_never_allowed_even_when_declared(self):
        before, after = [region("/3V3", "In3.Cu", 1, 30.0)], [region("/3V3", "In3.Cu", 2, 30.0)]
        result = regress.compare_regions(before, after, declared=["/3V3"])
        self.assertFalse(result["ok"])
        self.assertIn("pieces 1 -> 2", result["changed"][0]["what"])

    def test_a_lost_pad_or_via_is_a_change(self):
        before = [region("/3V3", "In3.Cu", 1, 30.0)]
        after = [region("/3V3", "In3.Cu", 1, 30.0, pads=("U1.1",), vias=())]
        result = regress.compare_regions(before, after)
        self.assertFalse(result["ok"])
        self.assertEqual(result["changed"][0]["pads_lost"], ["U1.2"])
        self.assertEqual(result["changed"][0]["vias_lost"], ["10.0000,10.0000"])

    def test_regions_are_found_inside_a_check_json(self):
        check = {"checks": [{"id": "E1", "items": []},
                            {"id": "E12", "items": [], "regions": [region("/3V3", "In3.Cu", 1, 30.0)]}]}
        self.assertEqual(list(regress.regions_of(check)), ["/3V3 @ In3.Cu"])
        gone = regress.compare_regions(check, {"checks": []})
        self.assertFalse(gone["ok"])
        self.assertTrue(gone["changed"][0]["what"][0].startswith("region gone"))


class GateOnKiCadNumbers(unittest.TestCase):
    """The gate decides HR-OUT-02 / HR-OUT-03 / HR-SI-07 / HR-MFG-05 from two DRC results (no KiCad needed here)."""

    def drc_result(self, folder: Path, name: str, opens: dict, errors: dict, violations=()) -> dict:
        report = folder / f"{name}.json"
        report.write_text(json.dumps({"violations": list(violations), "unconnected_items": []}), encoding="utf-8")
        return {"errors": sum(errors.values()), "errors_by_type": errors, "unconnected": sum(opens.values()),
                "unconnected_by_net": opens, "parity": 0, "report": report}

    def test_case_001_the_gate_rejects_a_step_that_opens_another_net(self):
        with Work() as work:
            before = self.drc_result(work, "before", {"/IMU2_CS": 1, "/OTHER": 75}, {})
            after = self.drc_result(work, "after", {"/3V3_MCU": 1, "/OTHER": 75}, {})
            verdict = gate(None, None, None, None, {}, before_drc=before, after_drc=after)
            self.assertFalse(verdict["ok"])
            self.assertEqual(verdict["new_open_nets"], ["/3V3_MCU"])
            self.assertEqual([b["rule"] for b in verdict["breaks"]], ["HR-OUT-02"])
            status = {rule["id"]: rule["status"] for rule in verdict["hard_rules"]}
            self.assertEqual(status["HR-OUT-02"], "fail")
            self.assertEqual(status["HR-OUT-03"], "pass")

    def test_an_added_drc_error_is_rejected_per_type(self):
        with Work() as work:
            before = self.drc_result(work, "before", {}, {"clearance": 2})
            after = self.drc_result(work, "after", {}, {"clearance": 1, "tracks_crossing": 1})
            verdict = gate(None, None, None, None, {}, before_drc=before, after_drc=after)
            self.assertFalse(verdict["ok"])
            self.assertEqual([b["rule"] for b in verdict["breaks"]], ["HR-OUT-03"])
            self.assertEqual(verdict["drc"]["errors_added"], {"tracks_crossing": [0, 1]})

    def test_k_027_the_gate_on_kicads_numbers_alone_reads_a_count_that_does_not_repeat_the_same_way(self):
        with Work() as work:
            before = self.drc_result(work, "before", {}, {"invalid_outline": 8})
            after = self.drc_result(work, "after", {}, {"invalid_outline": 9})
            verdict = gate(None, None, None, None, {}, before_drc=before, after_drc=after)
            self.assertEqual(verdict["breaks"], [])
            self.assertEqual(verdict["drc"]["errors_not_compared"], {"invalid_outline": [8, 9]})
            said = next(rule["detail"] for rule in verdict["hard_rules"] if rule["id"] == "HR-OUT-03")
            self.assertIn("not compared", said)
            self.assertNotIn("Edge.Cuts", said)                            # no board to look at: nothing said of it
            sound = self.drc_result(work, "sound", {}, {})
            broken = gate(None, None, None, None, {}, before_drc=sound, after_drc=after)
            self.assertEqual([b["rule"] for b in broken["breaks"]], ["HR-OUT-03"])
            self.assertEqual(broken["drc"]["errors_added"], {"invalid_outline": [0, 9]})

    def test_a_keepout_finding_blames_only_new_copper(self):
        finding = {"type": "items_not_allowed", "severity": "error", "description": "Items not allowed",
                   "items": [{"description": "Track [/X] on F.Cu", "uuid": "new-1", "pos": {"x": 1, "y": 2}},
                             {"description": "Rule area GROMMET_4", "uuid": "area"}]}
        old = dict(finding, items=[dict(finding["items"][0], uuid="old-1"), finding["items"][1]])
        with Work() as work:
            before = self.drc_result(work, "before", {}, {"items_not_allowed": 2}, [old, old])
            after = self.drc_result(work, "after", {}, {"items_not_allowed": 2}, [old, finding])
            verdict = gate(None, None, None, None, {"tracks": ["new-1"]}, before_drc=before, after_drc=after)
            self.assertFalse(verdict["ok"])
            self.assertEqual([b["rule"] for b in verdict["breaks"]], ["HR-SI-07"])
            self.assertEqual(verdict["inherited_total"], 1)
            # the same finding on copper that was there before the run is inherited, not a break
            clean = gate(None, None, None, None, {"tracks": ["other"]}, before_drc=before, after_drc=after)
            self.assertTrue(clean["ok"])
            self.assertEqual(clean["inherited_total"], 2)


class ExitCodes(unittest.TestCase):
    def test_the_three_exit_codes_are_fixed(self):
        self.assertEqual((checker.EXIT_PASS, checker.EXIT_FAIL, checker.EXIT_CANNOT_RUN), (0, 1, 2))

    def test_a_missing_board_is_exit_2_with_one_line_and_no_traceback(self):
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            code = checker.cli_check([str(ROOT / "tmp" / "checker" / "no_such_board.kicad_pcb")])
        self.assertEqual(code, 2)
        self.assertNotIn("Traceback", stderr.getvalue())
        self.assertEqual(len(stderr.getvalue().strip().splitlines()), 1)

    def test_a_file_that_is_no_board_is_exit_2(self):
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            code = checker.cli_check([str(ROOT / "ACCEPTANCE.md")])
        self.assertEqual(code, 2)
        self.assertNotIn("Traceback", stderr.getvalue())

    def test_a_holdout_board_is_refused_with_exit_2(self):
        held = ROOT / "boards" / "_holdout" / "x" / "x.kicad_pcb"       # the path alone is refused; nothing is opened
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            code = checker.cli_check([str(held)])
        self.assertEqual(code, 2)

    def test_a_namespace_is_accepted_like_an_argument_list(self):
        import argparse
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            code = checker.cli_check(argparse.Namespace(project=str(ROOT / "tmp" / "checker" / "nothing.kicad_pro")))
        self.assertEqual(code, 2)

    def test_run_and_gate_are_the_functions_of_the_interface(self):
        self.assertTrue(callable(checker.run) and callable(checker.gate))
        self.assertTrue(callable(checker.run.cli_check) and callable(checker.cli_check))


# ============================================================================================ with KiCad
@unittest.skipIf(QUICK, "starts KiCad")
class NumbersOfTheNotes(unittest.TestCase):
    def test_case_025_routed_61_open_and_pre_routing(self):
        routed = CHECKPOINTS / "routed_61_open" / "H743_FC.kicad_pcb"
        with Work() as work:
            result = drc.run(routed, parity=False, work_dir=work / "routed")
            self.assertEqual((result["unconnected"], result["errors"]), (61, 0))
            self.assertEqual(sum(result["unconnected_by_net"].values()), 61)
            self.assertEqual(len(result["unconnected_by_net"]), 48)       # "61 open connections, 48 nets"
            self.assertNotIn(drc.UNKNOWN_NET, result["unconnected_by_net"])
            # the per-net count read from KiCad's messages equals the count by item uuid
            by_uuid = drc.opens_by_net(drc.load_report(result), board=Board.load(result["filled_board"]))
            self.assertEqual(by_uuid, result["unconnected_by_net"])
            # the fill it was saved with gives the same number: the checkpoint was saved filled
            as_saved = drc.run(routed, parity=False, refill=False, work_dir=work / "as_saved")
            self.assertEqual(as_saved["unconnected"], 61)
            self.assertEqual(as_saved["filled_board"].read_bytes(), routed.read_bytes())

            # pre_routing with the rule files of the routed checkpoint beside it (as the case says)
            project = work / "pre"
            project.mkdir()
            shutil.copyfile(CHECKPOINTS / "pre_routing" / "H743_FC.kicad_pcb", project / "H743_FC.kicad_pcb")
            for suffix in (".kicad_pro", ".kicad_dru"):
                shutil.copyfile(routed.with_suffix(suffix), project / f"H743_FC{suffix}")
            pre = drc.run(project / "H743_FC.kicad_pcb", parity=False, work_dir=work / "pre_run")
            self.assertEqual((pre["unconnected"], pre["errors"]), (326, 0))
            self.assertEqual(sum(pre["unconnected_by_net"].values()), 326)
            # routing closed nets and opened none: 326 -> 61 is progress per net as well
            progress = regress.compare_opens(pre, result)
            self.assertTrue(progress["ok"], progress["new_open_nets"])

    def test_case_031_clean_only_with_its_rules_file(self):
        before = listing(MASTER.parent)
        with Work() as work:
            result = drc.run(MASTER, work_dir=work / "with")
            self.assertEqual((result["errors"], result["unconnected"], result["parity"]), (0, 0, 0))
            self.assertEqual(result["unconnected_by_net"], {})
            self.assertTrue(result["refilled"])
            self.assertGreater(result["zones_filled"], 0)
            self.assertTrue(result["filled_board"].is_file() and result["report"].is_file())
            # nothing was written beside the owner's board (HR-OUT-01): KiCad saw only copies
            self.assertEqual(listing(MASTER.parent), before)

            bare = work / "bare"
            bare.mkdir()
            shutil.copyfile(MASTER, bare / MASTER.name)
            shutil.copyfile(MASTER.with_suffix(".kicad_pro"), bare / "H743_FC.kicad_pro")
            without = drc.run(bare / MASTER.name, parity=False, work_dir=work / "without")
            self.assertGreater(without["errors"], 500)
            self.assertGreater(without["scored_errors"], 0)
            self.assertIsNone(without["parity"])                          # not checked: says so instead of 0

    def test_the_scratch_folder_is_removed_by_cleanup(self):
        result = drc.run(LED, parity=False)
        self.assertTrue(result["work_dir_owned"] and Path(result["work_dir"]).is_dir())
        drc.cleanup(result)
        self.assertFalse(Path(result["work_dir"]).exists())
        with self.assertRaises(drc.DrcError):
            drc.run(LED, work_dir=LED.parent)                             # never the folder of the board


@unittest.skipIf(QUICK, "starts KiCad")
class StepsOnARealBoard(unittest.TestCase):
    """CASE-001 with KiCad as the judge: a step that closes one net and opens another is rejected."""

    def without_net(self, folder: Path, net: str) -> Path:
        board = Board.load(LED)
        for track in [t for t in board.tracks if t.net == net]:
            board.remove(track)
        folder.mkdir(parents=True)
        shutil.copyfile(LED.with_suffix(".kicad_sch"), folder / LED.with_suffix(".kicad_sch").name)
        return board.save(folder / LED.name)

    def test_case_001_with_kicad(self):
        # The synthetic LED board is not clean as designed: its tracks of Net-(D1-A) and MID each run through a
        # GND pad (2 shorting_items, 2 tracks_crossing, 2 solder_mask_bridge). Removing +9V changes none of them.
        with Work() as work:
            before_board = self.without_net(work / "before", "Net-(D1-A)")
            after_board = self.without_net(work / "after", "MID")
            before = drc.run(before_board, work_dir=work / "drc_before")
            after = drc.run(after_board, work_dir=work / "drc_after")
            self.assertEqual(before["unconnected_by_net"], {"Net-(D1-A)": 1})
            self.assertEqual(after["unconnected_by_net"], {"MID": 2})
            result = regress.compare_opens(before, after)
            self.assertEqual(result["new_open_nets"], ["MID"])
            self.assertEqual(result["fully_closed_nets"], ["Net-(D1-A)"])
            verdict = gate(before_board, after_board, None, None, {}, before_drc=before, after_drc=after)
            self.assertFalse(verdict["ok"])
            self.assertEqual([b["rule"] for b in verdict["breaks"]], ["HR-OUT-02"])

            # a step that only closes connections is accepted; here the gate runs KiCad itself on both boards
            open_board = self.without_net(work / "open", "+9V")
            repaired = gate(open_board, LED, None, None, {}, work_dir=work / "gate")
            self.assertTrue(repaired["ok"], repaired["breaks"])
            self.assertEqual(repaired["closed_nets"], ["+9V"])
            self.assertEqual(repaired["drc"]["before"]["unconnected"], 3)
            self.assertEqual(repaired["drc"]["after"]["unconnected"], 0)
            self.assertEqual(repaired["drc"]["after"]["errors_by_type"],
                             {"shorting_items": 2, "solder_mask_bridge": 2, "tracks_crossing": 2})
            # and the other way round it is the regression the rule is about
            broken = gate(LED, open_board, None, None, {}, work_dir=work / "gate2")
            self.assertFalse(broken["ok"])
            self.assertEqual(broken["new_open_nets"], ["+9V"])

    def test_case_004_a_failed_check_is_exit_code_1_not_a_crash(self):
        with Work() as work:
            damaged = self.without_net(work / "damaged", "MID")
            done = subprocess.run([sys.executable, "-m", "pcbx.checker", str(damaged), "--out", str(work / "out")],
                                  cwd=str(ROOT), capture_output=True, text=True, timeout=600)
            self.assertEqual(done.returncode, 1, done.stderr[-400:])
            self.assertNotIn("Traceback", done.stderr)
            self.assertIn("TOTAL", done.stdout)
            check = json.loads((work / "out" / "check.json").read_text(encoding="utf-8"))
            self.assertGreater(check["kicad"]["unconnected"], 0)
            self.assertIn("MID", check["kicad"]["unconnected_by_net"])
            self.assertIn("totals", check)
            self.assertFalse((work / "out" / "check_work").exists())      # the scratch of the run is removed


if __name__ == "__main__":
    unittest.main()
