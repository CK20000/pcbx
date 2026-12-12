"""
Tests of `python -m pcbx route` end to end (pcbx.route.run, task B-305; swarm/INTERFACES.md 3, 5.6, 7).

What is measured, on benchmark route inputs (the human placement, all copper removed):
  * the run folder of INTERFACES 5.6: result board, report.md, run.json, both CSV files, before / after pictures,
    classes.json, currents.yaml, rules.json, layer_plan.json; exit code 0 with nothing open, 1 with open
    connections, 2 for an input that cannot be used;
  * the input is never written (every file of the input folder has the hash it had before - HR-OUT-01);
  * KiCad's own verdict on the published board, taken again by the test: no unconnected item, no DRC error more
    than the input had (the judge's numbers in run.json are not taken on trust);
  * HR-OUT-04: every open connection has its row with blocker class and two fixes - with --nets (the other nets
    stay open), with a time limit that leaves no time for copper, and after the judge refused copper;
  * the safety net: copper the judge refuses is taken off again and the run ends with a published board and exit
    code 1, not with exit code 3 (measured with stubs laid 0.1 mm wide - HR-MFG-02 - by a patched width function);
  * HR-MFG-04: the pads and vias new signal tracks end on carry their teardrop flag in the published file;
  * the same input and seed give the same board, byte for byte;
  * ACCEPTANCE_NOTES N-018 in the run frame: where KiCad's report is cut at 499 items the count of the copper stands.

The slow test runs every tier 1 route row with its limit of 600 s.

THE SWITCH SOME OF THESE TESTS STAND ON (B-377): L-702, the second router (B-352, pcbx.route.backends._second; kept
since 2026-12-06, D-439). In force, the command asks a second run of the stage for its board behind every end of the
own router on a board of two copper layers that has an open connection or a via - a process of its own (`--backend
best`), which nothing a test has patched reaches - and this run's judge is asked about that board once more (work
"gate_second") where it is the better one; accepted, IT is the result, with the second run's facts. The tests that put
a fault into the own router's run or read what its settling did (two judgements, the checkpoint, what was taken off,
the copper to the byte) therefore run THE OWN ROUTER ALONE: `Route.route(..., alone=True)` takes L-702 out for that
run, and each says so and reads it from run.json. The runs as the engine has it are the tier 1 rows; the fall back to
a checkpoint WITH the second router's asking is pcbx.tests.test_route_look's.
"""
from __future__ import annotations

import csv
import gzip
import hashlib
import io
import json
import os
import shutil
import sys
import time
import unittest
import uuid
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

from pcbx import classify, cli, gate, kicad, layerplan, rules as rules_module
from pcbx.board import Board
from pcbx.project import Project
from pcbx.route import recovery, teardrops
from pcbx.rules import currents as currents_module, planes
from pcbx.run import KICAD_LIST_LIMIT, Run, RunError

ROOT = Path(__file__).resolve().parents[2]
TMP = ROOT / "tmp" / "builder" / f"test_route_run_{uuid.uuid4().hex[:8]}"
QUICK = os.environ.get("PCBX_QUICK") == "1"
FIXTURES = Path(__file__).resolve().parent / "fixtures" / "a" / "k301"       # three results of K-301 as published
FILES = ("report.md", "run.json", "deviations.csv", "open_nets.csv", "before.png", "after.png", "classes.json",
         "currents.yaml", "rules.json", "layer_plan.json", "log.txt")
OPEN_COLUMNS = ["net", "class", "gap_mm", "end_a", "end_b", "layer_a", "layer_b", "blocker_class", "blocker",
                "fix_1", "fix_1_cost", "fix_2", "fix_2_cost", "tries"]
TIER_1 = {"public_devobordo": 136, "ecc83_tube_amp": 20, "synth_g4_6layer": 33, "synth_led_2layer": 9, "synth_led_6layer": 9,
          "synth_unknown_parts": 8, "pw_test1": 10, "pw_test2": 8, "public_rp2040_minimal": 148}      # row: connections (ACCEPTANCE 2)
TIER_1_LIMIT_S = 600
SCORED_TYPES = set("""clearance shorting_items tracks_crossing track_width track_angle track_segment_length annular_width
drill_out_of_range microvia_drill_out_of_range hole_clearance hole_to_hole holes_co_located copper_edge_clearance
items_not_allowed zones_intersect isolated_copper starved_thermal via_dangling track_dangling connection_width copper_sliver
length_out_of_range skew_out_of_range too_many_vias diff_pair_gap_out_of_range diff_pair_uncoupled_length_too_long
solder_mask_bridge creepage courtyards_overlap pth_inside_courtyard npth_inside_courtyard""".split())      # ACCEPTANCE section 4


def tearDownModule():
    shutil.rmtree(TMP, ignore_errors=True)


def source_of(name: str) -> Path:
    return sorted((ROOT / "bench" / "boards" / name / "route").glob("*.kicad_pcb"))[0]


def sha_of_folder(folder: Path) -> dict:
    return {path.relative_to(folder).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
            for path in sorted(folder.rglob("*")) if path.is_file()}


def run_command(argv):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        try:
            code = cli.main([str(a) for a in argv])
        except SystemExit as leave:
            code = leave.code
    return code, out.getvalue(), err.getvalue()


def folder_that_is_not_there() -> Path:
    return TMP / f"not_there_{uuid.uuid4().hex[:6]}" / "missing.kicad_pcb"


def rows_of(path: Path) -> list:
    with open(path, newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


SECOND_ROUTER = "L-702"                                      # B-352's switch: a second router's run behind the own router's end


def own_router_alone() -> dict:
    """The environment of a run WITHOUT L-702 where the engine keeps it: the improvements file in force less that id in
    `kept`, as a scratch file (pcbx.improve reads PCBX_IMPROVEMENTS_FILE), and PCBX_TRY without it. What else is kept or
    tried, and every override, stays."""
    import yaml
    from pcbx import improve
    in_force_now = improve._path()
    state = (yaml.safe_load(in_force_now.read_text(encoding="utf-8")) or {}) if in_force_now.is_file() else {}
    state["kept"] = [change for change in state.get("kept") or [] if str(change) != SECOND_ROUTER]
    target = TMP / "improvements" / "own_router_alone.yaml"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(yaml.safe_dump(state, sort_keys=False), encoding="utf-8")
    tried = [part.strip() for part in os.environ.get("PCBX_TRY", "").split(",") if part.strip() and part.strip() != SECOND_ROUTER]
    return {improve.ENV_FILE: str(target), "PCBX_TRY": ",".join(tried)}


class Route(unittest.TestCase):
    def route(self, name: str, *extra, out: str = "", alone: bool = False) -> tuple:
        """`pcbx route` on a route row of the bench. `alone`: THE OWN ROUTER ALONE - L-702 is taken out for this run
        (`own_router_alone`), whatever the engine keeps; the module's text says which tests ask for it and why."""
        source = source_of(name)
        folder = TMP / (out or f"{name}_{uuid.uuid4().hex[:6]}")
        before = sha_of_folder(source.parent)
        started = time.time()
        if alone:
            with mock.patch.dict(os.environ, own_router_alone()):
                code, stdout, stderr = run_command(["route", source, "--out", folder, *extra])
        else:
            code, stdout, stderr = run_command(["route", source, "--out", folder, *extra])
        seconds = time.time() - started
        self.assertEqual(sha_of_folder(source.parent), before, f"{name}: the input changed (HR-OUT-01)")
        run = json.loads((folder / "run.json").read_text(encoding="utf-8")) if (folder / "run.json").is_file() else {}
        return code, folder, run, stdout + stderr, seconds

    def own_router_was_alone(self, run: dict) -> None:
        """A run asked for with `alone`: L-702 was not in force in it and it says nothing of a second run."""
        self.assertNotIn(SECOND_ROUTER, run["improvements"]["kept"] + run["improvements"]["trying"])
        self.assertNotIn("second_router", run)

    def check_folder(self, name: str, code: int, folder: Path, run: dict, said: str) -> list:
        """What every finished route run has (exit code 0 or 1). -> the rows of open_nets.csv"""
        source = source_of(name)
        self.assertIn(code, (0, 1), f"{name}: {said[-800:]}")
        for file_name in FILES + (source.name,):
            self.assertTrue((folder / file_name).is_file(), f"{name}: {file_name}")
        self.assertEqual((run["command"], run["exit_code"], run["result"], run["schema"]), ("route", code, source.name, 1), name)
        self.assertEqual(run["input_sha256"], hashlib.sha256(source.read_bytes()).hexdigest(), name)
        self.assertTrue(run["input_unchanged"], name)
        self.assertEqual(run["gate"], {"ok": True, "breaks": []}, name)
        self.assertEqual(run["gate_detail"]["by"], "pcbx.checker.gate", name)
        for key in ("backend", "seed", "connections_total", "connections_open", "nets_open", "new_items", "moved_parts",
                    "deviations", "improvements", "versions", "seconds", "times", "grid_step_mm", "memory", "checkpoint",
                    "returned_checkpoint", "returned_unchanged", "zones_judged"):
            self.assertIn(key, run, name)
        self.assertEqual(sorted(run["memory"]), ["limit_mb", "peak_working_set_mb", "stopped_at_mb"], name)
        self.assertEqual(sorted(run["improvements"]), ["kept", "trying", "used"], name)
        self.assertEqual(code, 0 if run["connections_open"] == 0 else 1, name)
        # HR-OUT-04: every open net has its rows; a row has a blocker class of recovery.yaml and two fixes
        rows = rows_of(folder / "open_nets.csv")
        with open(folder / "open_nets.csv", newline="", encoding="utf-8") as handle:
            self.assertEqual(next(csv.reader(handle)), OPEN_COLUMNS, name)
        self.assertTrue(set(run["nets_open"]) <= {row["net"] for row in rows}, name)
        classes = set(recovery.recipes()["recipes"])
        for row in rows:
            self.assertIn(row["blocker_class"], classes, row)
            self.assertTrue(row["blocker"] and row["fix_1"] and row["fix_2"], row)
        if run["connections_open"] < KICAD_LIST_LIMIT:
            self.assertEqual(len(rows) >= run["connections_open"], True, name)
        # the result is a board KiCad's own check agrees with: no error more than the input, the open count of run.json
        staged = folder / "work" / "test_stage" / source.name            # beside the INPUT's project files, as the judge does
        kicad.copy_project_context(source.parent, staged.parent, source.stem, source.stem)
        shutil.copyfile(folder / source.name, staged)
        after = gate.drc_filled(staged, folder / "work" / "test_drc")
        before = gate.drc_filled(source, folder / "work" / "test_drc_before")
        for kind, count in after["errors_by_type"].items():
            if kind in SCORED_TYPES:                             # what copper decides (ACCEPTANCE 4); library comparisons are not
                self.assertLessEqual(count, before["errors_by_type"].get(kind, 0), f"{name}: new DRC errors of type {kind}")
        if after["unconnected"] < KICAD_LIST_LIMIT:
            self.assertEqual(after["unconnected"], run["connections_open"], name)
            listed = sorted(net for net, count in after["unconnected_by_net"].items() if count)       # KiCad's report: plain names
            self.assertEqual(listed, sorted(net.replace("{slash}", "/") for net in run["nets_open"]), name)
        # what the run laid is on the board and is all that was added
        board, original = Board.load(folder / source.name), Board.load(source)
        had = {item.uuid for item in list(original.tracks) + list(original.vias)}
        added = {item.uuid for item in list(board.tracks) + list(board.vias)} - had
        self.assertEqual(added, set(run["new_items"]["tracks"]) | set(run["new_items"]["vias"]), name)
        self.assertEqual({fp.ref: (round(fp.x, 4), round(fp.y, 4), fp.rot, fp.side) for fp in board.footprints},
                         {fp.ref: (round(fp.x, 4), round(fp.y, 4), fp.rot, fp.side) for fp in original.footprints}, name)
        # HR-MFG-04: a pad or via a new signal track ends on has its teardrop flag
        classes_json = json.loads((folder / "classes.json").read_text(encoding="utf-8"))
        new_tracks = [track for track in board.tracks if track.uuid in added]
        for item in teardrops.ends(board, new_tracks, classes_json):
            self.assertTrue(teardrops.is_on(item), f"{name}: no teardrop flag on {item}")
        report = (folder / "report.md").read_text(encoding="utf-8")
        for heading in ("## Gate", "## Routing", "## Open nets", "## Times"):
            self.assertIn(heading, report, name)
        # D-194 (B-317): the ground planes the layer plan relies on, what of them the run promised - and the judgement
        # the board was published on was asked with exactly that promise
        plan = json.loads((folder / "layer_plan.json").read_text(encoding="utf-8"))
        held = plan["commitment"]
        self.assertEqual(held["relied"], layerplan.carrying(plan), name)
        self.assertEqual(sorted(held["evidence"]), sorted(held["relied"]), name)
        self.assertEqual(held["layers"], [layer for layer in held["relied"] if held["evidence"][layer]["promised"]], name)
        self.assertEqual(run["ground_planes"], {"relied": held["relied"], "promised": held["layers"]}, name)
        sized_with = json.loads((folder / "rules.json").read_text(encoding="utf-8"))["planes"]      # the planes of the engine's widths
        self.assertEqual(run["gate_detail"]["planes_handed_in"],
                         {"plane_layers": held["layers"], "frees": False, "width_planes": sized_with}, name)
        self.assertIn("| Ground planes promised to the judge |", report, name)
        return rows

    # ------------------------------------------------------------------ whole runs
    def test_a_board_is_routed_judged_and_published_and_the_same_input_gives_the_same_board(self):
        # THE OWN ROUTER ALONE (L-702 out): two judgements, the checkpoint and the copper to the byte are the own
        # router's. In the kept state they are the result on this board only while the second router's board is not the
        # better one - measured 2026-12-06: 0 open and 4 vias against 0 and 4, a tie
        code, folder, run, said, _seconds = self.route("synth_led_2layer", alone=True)
        self.own_router_was_alone(run)
        rows = self.check_folder("synth_led_2layer", code, folder, run, said)
        self.assertEqual((code, run["connections_total"], run["connections_open"], run["nets_open"], rows), (0, 9, 0, [], []))
        self.assertEqual((run["backend"], run["seed"]), ("own", 0))
        self.assertEqual(run["grid_step_mm"], 0.05)                                  # a small board: the fine grid (D-148)
        self.assertIsNone(run["memory"]["stopped_at_mb"])
        if run["memory"]["limit_mb"] is None:               # v2 (B-010, V2-NO-MEMORY-BOUND): no limit - measured only
            self.assertGreater(run["memory"]["peak_working_set_mb"], 0)
        else:
            self.assertLess(run["memory"]["peak_working_set_mb"], run["memory"]["limit_mb"])
        # the judge was asked early: the board with the critical nets is the state the run could fall back to
        self.assertEqual(run["checkpoint"], {"judgement": 1, "items": run["checkpoint"]["items"]})
        self.assertGreater(run["checkpoint"]["items"], 0)
        self.assertEqual((run["returned_checkpoint"], run["returned_unchanged"], run["settle_rounds"]), (False, False, 2))
        self.assertGreaterEqual(len(run["new_items"]["tracks"]), 9)
        self.assertEqual(run["critical_nets"], 2)                                    # +9V and GND: laid first and locked
        board = Board.load(folder / "synth_led_2layer.kicad_pcb")
        self.assertTrue(all(zone.is_filled for zone in board.copper_zones))          # published as KiCad filled it
        self.assertGreater(run["teardrop_flags"], 0)
        again_code, again_folder, again, _said, _seconds = self.route("synth_led_2layer", alone=True)
        self.assertEqual(again_code, 0)
        self.assertEqual((again_folder / "synth_led_2layer.kicad_pcb").read_bytes(), (folder / "synth_led_2layer.kicad_pcb").read_bytes())
        self.assertEqual(again["new_items"], run["new_items"])

    def test_a_six_layer_board_with_a_supply_plane_and_the_area_the_plane_lost(self):
        real = gate.judge
        with mock.patch.object(gate, "judge", side_effect=real) as asked:
            code, folder, run, said, _seconds = self.route("synth_led_6layer")
        self.check_folder("synth_led_6layer", code, folder, run, said)
        self.assertEqual((code, run["connections_total"], run["connections_open"]), (0, 9, 0))
        # D-194: the plan relies on the inner ground plane and on the outer pour under the signal layer In4.Cu; both
        # are planes on the input with room for the vias, both are promised - in EVERY judgement of the run
        self.assertEqual(run["ground_planes"], {"relied": ["In1.Cu", "B.Cu"], "promised": ["In1.Cu", "B.Cu"]})
        self.assertGreaterEqual(asked.call_count, 1)
        sized_with = json.loads((folder / "rules.json").read_text(encoding="utf-8"))["planes"]
        self.assertEqual(sized_with, ["In1.Cu"])                                    # the widths take a plane factor from the inner plane only
        self.assertEqual([call.kwargs.get("planes") for call in asked.call_args_list],
                         [{"plane_layers": ["In1.Cu", "B.Cu"], "frees": False, "width_planes": ["In1.Cu"]}] * asked.call_count)
        held = json.loads((folder / "layer_plan.json").read_text(encoding="utf-8"))["commitment"]
        self.assertGreaterEqual(held["evidence"]["In1.Cu"]["ground_fill"], held["margin"])
        self.assertIn("In1.Cu promised", (folder / "report.md").read_text(encoding="utf-8"))
        self.assertEqual([row["plane"] for row in run["supply_planes"]], ["+9V @ In2.Cu"])
        row = run["supply_planes"][0]
        self.assertGreater(row["lost_mm2"], 0.0)                                     # vias of other nets pass through the plane
        self.assertEqual((row["pieces_before"], row["pieces_after"]), (1, 1))        # and it stays one piece (HR-SI-08, N-021)
        report = (folder / "report.md").read_text(encoding="utf-8")
        self.assertIn("| +9V @ In2.Cu |", report)
        self.assertIn("Lost mm2", report)
        # what the judge measured on the zones travels into run.json and the report (N-023; the literal rule: N-023e)
        zones = run["zones_judged"]
        self.assertIn("literal_rule", zones)
        self.assertIn("N-023e", report)
        if "zone_cuts" in zones:                                                     # the judge's own words (CHECKER-V, K-215)
            self.assertEqual(zones["zone_cuts"].get("cut"), 0)
        if "ground_planes" in zones:
            self.assertEqual(zones["ground_planes"].get("lost"), [])

    def test_with_nets_only_those_are_laid_and_every_other_open_connection_has_its_row(self):
        code, folder, run, said, _seconds = self.route("synth_led_2layer", "--nets", "MID")
        rows = self.check_folder("synth_led_2layer", code, folder, run, said)
        self.assertEqual(code, 1)
        board = Board.load(folder / "synth_led_2layer.kicad_pcb")
        self.assertEqual({track.net for track in board.tracks} | {via.net for via in board.vias}, {"MID"})
        self.assertNotIn("MID", run["nets_open"])
        self.assertEqual(run["connections_open"], 9 - 2)                             # MID has two connections
        for row in rows:
            self.assertTrue(row["blocker"].startswith("not asked for"), row)

    def check_given_back(self, name: str, code: int, folder: Path, run: dict, said: str) -> list:
        """What a route run has that ENDED ON THE STAGE'S DEADLINE before a board of its own was judged (B-321, switch
        V2-ROUTE-DEADLINE): THE BOARD AS IT CAME, byte for byte, with every row and the reason - and neither a judge's
        word nor after.png (a result that is the input has none: pcbx.run.Run.finish). -> the rows of open_nets.csv"""
        source = source_of(name)
        self.assertEqual(code, 1, f"{name}: {said[-800:]}")
        for file_name in FILES + (source.name,):
            self.assertEqual((folder / file_name).is_file(), file_name != "after.png", f"{name}: {file_name}")
        self.assertEqual((folder / source.name).read_bytes(), source.read_bytes(), name)
        self.assertEqual((run["command"], run["exit_code"], run["result"], run["schema"]), ("route", code, source.name, 1), name)
        self.assertEqual(run["input_sha256"], hashlib.sha256(source.read_bytes()).hexdigest(), name)
        self.assertTrue(run["input_unchanged"], name)
        self.assertEqual((run["returned_unchanged"], run["returned_checkpoint"], run["checkpoint"]), (True, False, None), name)
        self.assertIn("V2-ROUTE-DEADLINE", run["deadline"]["said"], name)
        self.assertEqual(run["deadline"]["limit_s"], run["options"]["time_limit"], name)
        rows = rows_of(folder / "open_nets.csv")
        with open(folder / "open_nets.csv", newline="", encoding="utf-8") as handle:
            self.assertEqual(next(csv.reader(handle)), OPEN_COLUMNS, name)
        self.assertTrue(set(run["nets_open"]) <= {row["net"] for row in rows}, name)
        classes = set(recovery.recipes()["recipes"])
        for row in rows:
            self.assertIn(row["blocker_class"], classes, row)
            self.assertTrue(row["blocker"] and row["fix_1"] and row["fix_2"], row)
        return rows

    def test_a_time_limit_without_time_for_copper_still_ends_with_a_valid_result_and_all_rows(self):
        code, folder, run, said, _seconds = self.route("pw_test2", "--time-limit", "1")
        if run.get("deadline"):
            # B-321 (switch V2-ROUTE-DEADLINE on): the limit was over before the stage could settle, and no fill and no
            # judgement is BEGUN after it - the result is the board as it came, at once, with every row and that reason
            rows = self.check_given_back("pw_test2", code, folder, run, said)
            for row in rows:
                self.assertTrue(row["blocker"].startswith(recovery.TAKEN_OFF) and run["deadline"]["while"] in row["blocker"], row)
        else:
            rows = self.check_folder("pw_test2", code, folder, run, said)
            for row in rows:
                self.assertEqual(row["blocker"], recovery.NOT_TRIED, row)
        self.assertEqual((code, run["connections_total"], run["connections_open"]), (1, 8, 8))
        self.assertEqual(run["new_items"], {"tracks": [], "vias": [], "zones": []})
        self.assertEqual(len(rows), 8)
        self.assertEqual(run["options"]["time_limit"], 1.0)

    def test_with_a_limit_too_short_for_it_the_judge_is_not_asked_after_the_critical_nets(self):
        """CHECKER-B's finding of 2026-12-01 (`--time-limit 60` on public_devobordo: 78 connections open before B-311,
        92 to 94 with the judgement after the critical nets): the early judgement is worth its time only when several
        checks of the input still fit into the time for copper. Otherwise the stage settles once, at the end."""
        from pcbx.route import run as route_run

        class Stub:
            def __init__(self, limit, left):
                self.options, self._left = {"time_limit": limit}, left

            def time_left(self):
                return self._left

            def log(self, text):
                pass

        clock = route_run._Clock(Stub(60.0, 45.0))
        clock.hold_back(6.0)                                # one check of the input took 6 s: 30 of the 60 s are held back
        self.assertEqual((clock.reserve, clock.check_seconds), (30.0, 6.0))
        self.assertFalse(clock.worth_asking_early())        # 15 s for copper: less than four checks
        clock = route_run._Clock(Stub(600.0, 540.0))
        clock.hold_back(6.0)                                # 50 s held back, 490 s for copper
        self.assertTrue(clock.worth_asking_early())
        clock = route_run._Clock(Stub(None, None))          # no limit: always
        clock.hold_back(6.0)
        self.assertTrue(clock.worth_asking_early())
        self.assertEqual(route_run.EARLY_WORTH, 4.0)

    def test_d148_above_the_memory_limit_no_more_copper_is_laid_and_the_run_still_ends_with_a_valid_result(self):
        """Coordinator's rule D-148 (memory counts as load; the engine itself needs the bound). The first bound is the
        cell of the fields (test_route_core: grid_step). The second is measured here: the stage reads what the process
        holds, and above its limit - set to 1 MB through the environment for this test - it lays no copper, settles
        and publishes. Every open connection has its row: exit code 1, a result, not a PC without memory.
        v2 (task B-010, switch V2-NO-MEMORY-BOUND: the owner's order 'no memory rules at all'): THE SAME RUN, the same
        1 MB in the environment - and the stage lays every connection, as if nothing had been said: there is no
        limit, the working set is measured for the report and never acted on."""
        from pcbx import improve
        # THE OWN ROUTER ALONE (L-702 out): the limit is this stage's, and what is read is that IT lays nothing. A second
        # run inherits the limit and its own stage stops as well, but its external routers are still handed their least
        # time (pcbx.route.run._through_backend: 30 s) - what they would bring is not this test's
        with mock.patch.dict(os.environ, {"PCBX_MEMORY_LIMIT_MB": "1"}):
            code, folder, run, said, _seconds = self.route("pw_test2", alone=True)
        self.own_router_was_alone(run)
        rows = self.check_folder("pw_test2", code, folder, run, said)
        if improve.on("V2-NO-MEMORY-BOUND"):                 # v2: no memory rule - the board is routed as without the variable
            self.assertEqual((code, run["connections_total"], run["connections_open"]), (0, 8, 0))
            self.assertEqual(rows, [])
            self.assertGreater(len(run["new_items"]["tracks"]), 0)
            self.assertEqual(run["memory"]["limit_mb"], None)
            self.assertEqual(run["memory"]["stopped_at_mb"], None)
            self.assertGreater(run["memory"]["peak_working_set_mb"], 1)        # ... and still measured
            report = (folder / "report.md").read_text(encoding="utf-8")
            self.assertNotIn("STOPPED laying copper", report)
            self.assertIn("measured only: there is no limit", report)
            self.assertNotIn("memory: the process holds", (folder / "log.txt").read_text(encoding="utf-8"))
            return
        self.assertEqual((code, run["connections_total"], run["connections_open"]), (1, 8, 8))
        self.assertEqual(run["new_items"], {"tracks": [], "vias": [], "zones": []})
        self.assertEqual(len(rows), 8)
        for row in rows:
            self.assertEqual(row["blocker"], recovery.NOT_TRIED, row)
        self.assertEqual(run["memory"]["limit_mb"], 1.0)
        self.assertGreater(run["memory"]["stopped_at_mb"], 1.0)
        self.assertIn("STOPPED laying copper", (folder / "report.md").read_text(encoding="utf-8"))
        self.assertIn("memory: the process holds", (folder / "log.txt").read_text(encoding="utf-8"))

    def test_a_board_refused_to_the_end_falls_back_to_the_board_the_judge_accepted_after_the_critical_nets(self):
        """video_4layer, 2026-12-01: copper for 18 minutes, one judgement of 115 s at the very end, refused, no time
        for a second one - and the INPUT was returned. Since then the judge is asked once after the critical nets:
        that board is the state to fall back to. Measured here with a judge that says no to every later board (the
        first judgement is the real one): the result is the board of judgement 1 - published with ITS verdict,
        every connection laid afterwards open again with a row, exit code 1; not the input, not exit code 3."""
        real, asked = Run.judge, []

        def judge(self, board_path, **arguments):
            verdict = real(self, board_path, **arguments)
            asked.append(bool(verdict["ok"]))
            if len(asked) == 1:
                return verdict
            return {**verdict, "ok": False, "breaks": [{"rule": "HR-TEST", "detail": "refused on purpose by the test", "findings": 1,
                                                        "items": ["refused on purpose"], "nets": [], "uuids": [], "parts": []}]}

        # THE OWN ROUTER ALONE (L-702 out): the askings of the judge are counted below, and with L-702 in force the
        # second router's board - laid by a process this judge does not reach, with nothing open - is one more, refused
        # like the rest. pcbx.tests.test_route_look reads that case as the engine has it, with the look
        with mock.patch.object(Run, "judge", judge), mock.patch("pcbx.route.run.SETTLE_ROUNDS", 1):
            code, folder, run, said, _seconds = self.route("synth_led_2layer", alone=True)
        self.own_router_was_alone(run)
        rows = self.check_folder("synth_led_2layer", code, folder, run, said)       # the gate of run.json is ok: the real verdict
        self.assertEqual(asked[0], True)
        self.assertEqual(len(asked), 2)                                              # the checkpoint and the end: nobody can be blamed for
        #                                                                              this refusal, so nothing is taken off and nobody is asked again
        self.assertEqual(code, 1)
        self.assertEqual((run["returned_checkpoint"], run["returned_unchanged"], run["checkpoint"]["judgement"]), (True, False, 1))
        board = Board.load(folder / "synth_led_2layer.kicad_pcb")
        laid = {item.uuid for item in list(board.tracks) + list(board.vias)}
        self.assertEqual(len(laid), run["checkpoint"]["items"])                      # exactly the copper of the checkpoint
        nets = {item.net for item in list(board.tracks) + list(board.vias)}
        self.assertTrue("+9V" in nets and nets <= {"+9V", "GND"}, nets)              # the critical nets, nothing else
        self.assertGreater(run["connections_open"], 0)
        self.assertEqual({row["net"] for row in rows}, set(run["nets_open"]))
        for row in rows:
            self.assertTrue(row["blocker"].startswith(recovery.TAKEN_OFF), row)
            self.assertIn("the board the judge accepted after the critical nets", row["blocker"])
        report = (folder / "report.md").read_text(encoding="utf-8")
        self.assertIn("the result is the board it accepted at judgement 1", report)

    def test_refused_copper_goes_with_its_piece_from_pad_to_pad_not_with_its_net(self):
        """What the gate names (`uuids` of a break) is taken off with everything this run laid that copper joins to it
        without passing a pad (pcbx.route.run._pieces_of): the other connections of the net keep their copper, and
        nothing that stays has a dangling end. Before, the whole net went (public_motormonster: 214 items)."""
        from pcbx.designrules import Rules
        from pcbx.route.core import Router, Transaction
        from pcbx.route.run import _pieces_of
        from pcbx.tests.test_route_core import tiny_board
        board = tiny_board([("P1", 12, 12, "A"), ("P2", 16, 12, "A"), ("P3", 16, 17, "A"), ("P4", 12, 17, "A")], "pieces")
        self.addCleanup(shutil.rmtree, Path(board.path).parent, True)
        router = Router(board, Rules(board, None, None))

        def lay(*points):
            transaction = Transaction(router)
            transaction.lay([{"kind": "track", "net": "A", "layer": "F.Cu", "start": start, "end": end, "width": 0.2}
                             for start, end in zip(points, points[1:])])
            return [item.uuid for item in transaction.commit()]

        first = lay((12.0, 12.0), (14.0, 12.0), (16.0, 12.0))            # P1 - P2 in two pieces
        second = lay((16.0, 12.0), (16.0, 17.0))                         # P2 - P3: joined to the first only through the pad P2
        branch = lay((12.0, 17.0), (12.0, 14.5), (14.0, 14.5), (14.0, 12.0))   # P4 to the MIDDLE of P1 - P2: a T
        self.assertEqual(_pieces_of(router, board, {second[0]}), set(second))
        self.assertEqual(_pieces_of(router, board, {first[0]}), set(first) | set(branch))     # the T has no pad in it: one piece
        self.assertEqual(_pieces_of(router, board, {branch[1]}), set(first) | set(branch))
        self.assertEqual(_pieces_of(router, board, set()), set())
        self.assertEqual(_pieces_of(router, board, {"not a uuid of this run"}), set())

    def test_of_the_takers_of_a_lost_ground_plane_only_as_much_goes_as_the_plane_lacks(self):
        """A ground plane the run promised and took below 80 % (HR-SI-01, N-023g; D-194): the judge names EVERY track and
        via of other nets on the layer. pcbx.route.run._takers_to_free takes of them the pieces that bring the layer back
        to 80 % + PLANE_MARGIN by the shares the judge measured - the largest first, locked copper last - and always the
        tracks of a fast net the judge blames for themselves. Four connections on a 100 mm2 board whose ground was at
        85 %; grown by the clearance of 0.2 mm they cover 5.08, 2.08, 1.18 and (locked) 5.08 mm2 - 13.43 mm2 together,
        which is the scale for what the judge says the layer lost."""
        from pcbx.designrules import Rules
        from pcbx.route.core import Router, Transaction
        from pcbx.route.run import PLANE_MARGIN, _takers_to_free
        from pcbx.tests.test_route_core import tiny_board
        board = tiny_board([("P1", 11, 11, "A"), ("P2", 19, 11, "A"), ("P3", 11, 13, "B"), ("P4", 14, 13, "B"),
                            ("P5", 11, 15, "WALL"), ("P6", 12.5, 15, "WALL"), ("P7", 11, 17, "WALL2"), ("P8", 19, 17, "WALL2")], "takers")
        self.addCleanup(shutil.rmtree, Path(board.path).parent, True)
        router = Router(board, Rules(board, None, None))

        def lay(net, start, end):
            transaction = Transaction(router)
            transaction.lay([{"kind": "track", "net": net, "layer": "F.Cu", "start": start, "end": end, "width": 0.2}])
            return {item.uuid for item in transaction.commit()}

        long, middle, short = lay("A", (11.0, 11.0), (19.0, 11.0)), lay("B", (11.0, 13.0), (14.0, 13.0)), lay("WALL", (11.0, 15.0), (12.5, 15.0))
        held = lay("WALL2", (11.0, 17.0), (19.0, 17.0))
        for item in router.laid:
            if item.uuid in held:
                item.locked = True                                                  # a critical net: laid first and locked
        everything = long | middle | short | held
        lost = "X 5.00 mm on B.Cu (the plane beside it is no ground plane in the result) - named: the 4 track(s) / via(s) / zone(s)"

        def chosen(result_share, items=(lost,), copper=None):
            verdict = {"ground_planes": {"lost": ["F.Cu"], "minimum": 0.80, "measured": {"F.Cu": {"result": result_share, "input": 0.85}}}}
            return _takers_to_free(router, board, None, verdict, {"rule": "HR-SI-01", "items": list(items)}, set(copper or everything))

        self.assertEqual(PLANE_MARGIN, 0.002)
        self.assertEqual(chosen(0.78), long)                       # 78.0 -> 80.2 %: the longest track alone gives it back (80.7 %)
        self.assertEqual(chosen(0.755), long | middle)             # two pieces; the short one and the locked one stay
        self.assertEqual(chosen(0.74), long | middle | short)      # the three free pieces; the locked one - a critical net - stays
        self.assertIsNone(chosen(0.78, copper=held | short))       # the free piece is not enough and the locked one is the last: all
        self.assertIsNone(chosen(0.70))                            # nothing short of everything brings it back: all, as before
        # a finding without the remark blames the fast net's own tracks on a layer that never had a plane: they go in full
        own = "B 3.00 mm on F.Cu"
        self.assertEqual(chosen(0.78, items=(lost, own)), long | middle)
        self.assertEqual(chosen(0.78, items=(own,), copper=middle), None)      # nothing but its own tracks is named: as before
        # a verdict that does not say what the planes measure: everything it names goes, as before
        self.assertIsNone(_takers_to_free(router, board, None, {}, {"rule": "HR-SI-01", "items": [lost]}, set(everything)))
        self.assertIsNone(_takers_to_free(router, board, None, {"ground_planes": {"lost": ["F.Cu"], "measured": {}}},
                                          {"rule": "HR-SI-01", "items": [lost]}, set(everything)))
        self.assertIsNone(_takers_to_free(router, board, None, {"ground_planes": {"lost": [], "measured": {}}},
                                          {"rule": "HR-SI-01", "items": [lost]}, set(everything)))
        unknown = {"ground_planes": {"lost": ["F.Cu"], "minimum": 0.80, "measured": {"F.Cu": {"result": 0.78, "input": None}}}}
        self.assertIsNone(_takers_to_free(router, board, None, unknown, {"rule": "HR-SI-01", "items": [lost]}, set(everything)))

    def test_b318_the_stage_puts_its_own_question_for_the_gate_of_an_external_router(self):
        """Task B-318 (BUILDER-B's adoption gate, behind the switch L-702): pcbx.route.run._engine_question gives the
        gate of a backend the judgement this stage makes at its end - Run.judge with the copper the run laid before
        the backend counted in and the promised ground planes handed in. A refusal says in `take_off` what this
        stage's own take-off would take OF THE ROUTER'S COPPER: what the breaks name, never for HR-MFG-04 (the teardrop
        flags come after the take-over), never the engine's own copper. Counted with a stand-in for the judge."""
        from types import SimpleNamespace
        from pcbx.route.run import _engine_question
        Track = type("Track", (), {})
        own = Track()
        own.uuid, own.net = "e1", "A"
        board = SimpleNamespace(tracks=[own], vias=[], copper_zones=[])
        router = SimpleNamespace(laid=[own], rules_json={"nets": {}}, parameters=lambda net: {"clearance": 0.2})
        promise = {"plane_layers": ["B.Cu"], "frees": False, "width_planes": []}
        refusal = {"ok": False, "breaks": [
            {"rule": "HR-MFG-04", "uuids": ["r1", "r2"], "findings": 2, "detail": "no teardrop flag"},
            {"rule": "HR-SI-07", "uuids": ["r2", "e1"], "findings": 1, "detail": "a stub"},
            {"rule": "HR-OUT-02", "uuids": [], "nets": ["A"], "findings": 1, "detail": "net A: 0 -> 1 unconnected items"}]}
        answers, put, logged = [refusal, {"ok": True, "breaks": []}], [], []

        def judge(path, **arguments):
            put.append((path, arguments))
            return answers[len(put) - 1]

        run = SimpleNamespace(judge=judge, log=logged.append)
        with mock.patch("pcbx.improve.on", return_value=False):
            self.assertIsNone(_engine_question(run, router, board, None, {}, {}, "jlcpcb", (), promise, 12.0))
        with mock.patch("pcbx.improve.on", return_value=True) as switch:
            ask = _engine_question(run, router, board, None, {"nets": {}}, {"nets": {}}, "jlcpcb", ("R1",), promise, 12.0)
        switch.assert_called_once_with("L-702")
        self.assertEqual((ask.seconds, ask.asked), (12.0, 0))
        verdict = ask("candidate.kicad_pcb", {"tracks": ["r1", "r2"], "vias": ["r3"]})
        self.assertEqual(verdict["take_off"], ["r2"])                 # HR-SI-07 names r2 and the engine's own e1; HR-MFG-04 is not acted on
        self.assertNotIn("take_off", refusal)                         # the verdict Run keeps for these bytes is not written into
        self.assertEqual(verdict["breaks"], refusal["breaks"])
        path, arguments = put[0]
        self.assertEqual(path, Path("candidate.kicad_pcb"))
        self.assertEqual(arguments["new_items"], {"tracks": ["e1", "r1", "r2"], "vias": ["r3"], "zones": []})
        self.assertEqual((arguments["planes"], arguments["profile"], arguments["moved_parts"]), (promise, "jlcpcb", ("R1",)))
        self.assertEqual(ask.asked, 1)
        self.assertIn("1 of the router's 3 items would be taken off", logged[0])
        again = ask("candidate.kicad_pcb", {"tracks": ["r1"], "vias": ["r3"]})
        self.assertTrue(again["ok"])
        self.assertNotIn("take_off", again)
        self.assertEqual(ask.asked, 2)
        self.assertGreaterEqual(ask.seconds, 12.0)

    def test_a_finding_of_kicad_that_nobody_explains_names_the_nearest_copper_of_the_run(self):
        """pcbx.route.run._beside_kicads_findings, the last resort of the take-off: an error of KiCad's report that the
        input's report does not have (same type, same items) names the copper this run laid nearest to its place -
        the pad, never the zone's corner - on the layer KiCad names, within 3 mm. esc_rev1, 2026-12-01: 'Thermal relief
        connection to zone incomplete' at pad Q10.3 on B.Cu, where the adoption gate found no lost spoke; the gate
        track 1.5 mm away had cut the pour. Here with two reports written by hand."""
        from types import SimpleNamespace
        from pcbx.route.run import _beside_kicads_findings
        folder = TMP / f"beside_{uuid.uuid4().hex[:6]}"
        folder.mkdir(parents=True)

        def report(name: str, entries) -> Path:
            path = folder / name
            path.write_text(json.dumps({"violations": [
                {"type": kind, "severity": "error", "description": text,
                 "items": [{"description": said, "pos": {"x": x, "y": y}, "uuid": item} for said, x, y, item in items]}
                for kind, text, items in entries]}), encoding="utf-8")
            return path

        zone = ("Zone [GND] on F.Cu, B.Cu and 2 more, priority 0", 12.0, 12.0, "zone-1")
        old = ("starved_thermal", "Thermal relief connection to zone incomplete (layer B.Cu; zone min spoke count 2; actual 1)",
               [zone, ("Pad 2 [GND] of C4 on B.Cu", 30.0, 30.0, "pad-c4")])
        new = ("starved_thermal", "Thermal relief connection to zone incomplete (layer B.Cu; zone min spoke count 2; actual 1)",
               [zone, ("Pad 3 [GND] of Q10 on B.Cu", 20.0, 20.0, "pad-q10")])
        before = {"report": report("before.json", [old])}
        verdict = {"after_report": str(report("after.json", [old, new]))}

        def track(name, layer, start, end, width=0.3):
            return type("Track", (), {"uuid": name, "net": "G", "layer": layer, "start": start, "end": end, "width": width})()

        via = type("Via", (), {"uuid": "via-far", "net": "G", "x": 25.0, "y": 20.0, "size": 0.6})()
        laid = [track("near-the-zone-corner", "B.Cu", (12.0, 12.2), (13.0, 12.2)),          # beside the zone's corner: not asked
                track("on-the-other-layer", "F.Cu", (20.0, 20.5), (21.0, 20.5)),             # nearer, but not on the layer KiCad names
                track("the-one", "B.Cu", (18.2, 19.0), (18.2, 21.0)),                        # 1.65 mm from the pad's place
                track("farther", "B.Cu", (22.5, 19.0), (22.5, 21.0)), via,
                track("beside-the-old-finding", "B.Cu", (30.5, 30.0), (31.0, 30.0))]          # the input had that finding already
        self.assertEqual(_beside_kicads_findings(SimpleNamespace(laid=laid), before, verdict), {"the-one"})
        self.assertEqual(_beside_kicads_findings(SimpleNamespace(laid=laid[:2]), before, verdict), set())      # nothing within reach
        self.assertEqual(_beside_kicads_findings(SimpleNamespace(laid=laid), before, {"after_report": str(before["report"])}), set())
        self.assertEqual(_beside_kicads_findings(SimpleNamespace(laid=laid), None, {}), set())               # no report: no answer

    def test_a_text_on_copper_is_kept_clear_by_its_letters_not_by_its_box(self):
        """Task C-702 in the stage (`pcbx.route.run._letters`, called before the fields and the exact check are built):
        a text of the board on a copper layer is copper where its letters are, as KiCad draws and checks them, not
        in the whole box round them (pic_programmer: the box of '1=>>' closed the lanes of a net that KiCad accepts
        2.3 mm from the letters). Here KiCad is asked about a board with the text 'I I' on F.Cu: the place between
        the two letters is closed for a track with the box and open with the letters; a text KiCad cannot be asked
        about keeps its box, and the log says so."""
        from types import SimpleNamespace
        from pcbx.designrules import Rules
        from pcbx.route.core import Router
        from pcbx.route.run import _letters
        from pcbx.tests.test_route_core import HEAD
        folder = TMP / f"letters_{uuid.uuid4().hex[:6]}"
        folder.mkdir(parents=True)
        path = folder / "letters.kicad_pcb"
        path.write_text(HEAD + """	(gr_text "I I" (at 15 15 0) (layer "F.Cu") (uuid "00000000-0000-4000-8000-000000000777")
		(effects (font (size 3 3) (thickness 0.3)))
	)
	(gr_rect (start 10 10) (end 20 20) (stroke (width 0.1) (type solid)) (fill no) (layer "Edge.Cuts") (uuid "00000000-0000-4000-8000-000000000999"))
)
""", encoding="utf-8")
        logged = []
        run = SimpleNamespace(project=SimpleNamespace(pcb_path=path), log=logged.append)

        def text_of(board):
            return next(drawing for drawing in board.copper_graphics if drawing.get("kind") == "text")

        def open_between_the_letters(board) -> bool:
            router = Router(board, Rules(board, None, None))
            ix, iy = router.grid.cell(15.0, 15.0)
            return bool(router.fields.passable("A", 0.1, 0.2)[router.layers.index("F.Cu")][iy, ix])

        boxed, lettered = Board.load(path), Board.load(path)
        self.assertEqual(_letters(run, lettered), 1)
        self.assertTrue(text_of(lettered).get("exact"))
        self.assertLess(text_of(lettered)["shape"].area, 0.5 * text_of(boxed)["shape"].area)
        self.assertTrue(text_of(boxed)["shape"].buffer(0.02).contains(text_of(lettered)["shape"]))
        self.assertFalse(open_between_the_letters(boxed))
        self.assertTrue(open_between_the_letters(lettered))
        self.assertEqual(len(logged), 1)
        self.assertIn("1 text(s) of the board on copper are kept clear by their letters", logged[0])
        # KiCad cannot be asked: the box stays - it refuses some copper KiCad would accept, never the other way round
        again = Board.load(path)
        with mock.patch("pcbx.kicad.text_outlines", side_effect=kicad.KiCadError("no KiCad today")):
            self.assertEqual(_letters(run, again), 0)
        self.assertFalse(text_of(again).get("exact"))
        self.assertIn("boxes are kept", logged[-1])
        # a board without text on copper asks nothing
        from pcbx.tests.test_route_core import tiny_board
        bare = tiny_board([("P1", 12, 12, "A"), ("P2", 16, 12, "A")], "no_text")
        self.addCleanup(shutil.rmtree, Path(bare.path).parent, True)
        with mock.patch("pcbx.kicad.text_outlines", side_effect=AssertionError("KiCad was asked for nothing")):
            self.assertEqual(_letters(run, bare), 0)

    def test_copper_another_stage_laid_before_is_named_as_copper_of_this_run(self):
        """`pcbx.route.run._brought_along`: the tracks and vias the board of run.work has and the run's input has not
        (the blocks BUILDER-C's place - route - lock loop saved before it called `lay`), or the ones `laid` names. A
        board that is the input brought nothing - the input is not even read again."""
        from types import SimpleNamespace
        from pcbx.route.run import _brought_along
        from pcbx.run import sha256_of
        from pcbx.tests.test_route_core import tiny_board
        source = tiny_board([("P1", 12, 12, "A"), ("P2", 16, 12, "A"), ("P3", 16, 17, "B"), ("P4", 12, 17, "B")], "brought")
        self.addCleanup(shutil.rmtree, Path(source.path).parent, True)
        source.add_track("A", "F.Cu", (12.0, 12.0), (14.0, 12.0), 0.2)               # copper the input brings along
        input_path = source.save(Path(source.path).parent / "in" / "tiny.kicad_pcb")
        placed = Board.load(input_path)
        placed.seed_uuids("blocks")
        track = placed.add_track("B", "F.Cu", (16.0, 17.0), (12.0, 17.0), 0.2, locked=True)
        via = placed.add_via("A", (14.0, 12.0), 0.6, 0.3, locked=True)
        work_path = placed.save(Path(source.path).parent / "work" / "tiny.kicad_pcb")
        run = SimpleNamespace(project=SimpleNamespace(pcb_path=input_path), work=SimpleNamespace(pcb_path=work_path),
                              input_sha256=sha256_of(input_path))
        board = Board.load(work_path)
        self.assertEqual({item.uuid for item in _brought_along(run, board, None)}, {track.uuid, via.uuid})
        self.assertEqual([item.uuid for item in _brought_along(run, board, [via.uuid, "no item of this board"])], [via.uuid])
        self.assertEqual(_brought_along(run, board, []), [])                          # the caller says: nothing
        same = SimpleNamespace(project=SimpleNamespace(pcb_path=folder_that_is_not_there()), work=SimpleNamespace(pcb_path=input_path),
                               input_sha256=sha256_of(input_path))
        self.assertEqual(_brought_along(same, Board.load(input_path), None), [])

    def test_copper_a_placement_stage_laid_goes_when_the_judge_refuses_it_and_the_run_is_published(self):
        """BUILDER-C's `pcbx place` / `pcbx all` save the copper of their blocks, locked, into the board of run.work
        and then call `lay`. That copper is copper of this run: in `router.laid`, declared to the judge and taken off
        when the judge names it. Measured with a block track put in on purpose - 0.1 mm wide from pad to pad, which
        HR-MFG-02 refuses: the stage takes it off, joins the net with copper of its own and publishes; before, the
        track was 'inherited', nobody could take it off, and the run ended with exit code 3."""
        import shapely
        from pcbx.route import run as route_run
        laid_by_the_block = {}

        def blocks_first(run):
            board = run.work.board()
            pads = board.net_pads()
            others = [(pad, pad.polygon(pad.copper_layers[0])) for members in pads.values() for pad in members]
            for net in sorted(pads):
                on_top = [pad for pad in pads[net] if "F.Cu" in pad.copper_layers]
                for first, second in ((a, b) for number, a in enumerate(on_top) for b in on_top[number + 1:]):
                    line = shapely.LineString([first.pos, second.pos])
                    if not 3.0 <= line.length <= 30.0:
                        continue
                    if all(pad.net == net or shape is None or shape.distance(line) >= 0.5 for pad, shape in others):
                        track = board.add_track(net, "F.Cu", first.pos, second.pos, 0.1, locked=True)
                        laid_by_the_block.update(net=net, uuid=track.uuid, ends=(first.name, second.name))
                        saved = board.save(run.scratch("blocks") / run.work.pcb_path.name)
                        shutil.copyfile(saved, run.work.pcb_path)          # the placed board with its blocks is the board of run.work
                        return route_run.lay(run)
            raise AssertionError("no two pads of a net with a free straight line between them")

        with mock.patch("pcbx.route.run.command", blocks_first):
            code, folder, run, said, _seconds = self.route("synth_led_2layer")
        self.assertIn(code, (0, 1), said[-1500:])
        self.assertTrue(laid_by_the_block, said[-600:])
        self.check_folder("synth_led_2layer", code, folder, run, said)
        self.assertTrue(run["taken_off"], "the judge accepted a 0.1 mm track of several mm")
        self.assertIn(laid_by_the_block["net"], {net for entry in run["taken_off"] for net in entry["nets"]})
        board = Board.load(folder / "synth_led_2layer.kicad_pcb")
        self.assertNotIn(laid_by_the_block["uuid"], {item.uuid for item in board.tracks})
        self.assertFalse([track for track in board.tracks if track.width < 0.2 - 1e-9 and track.length >= 2.0])
        log = (folder / "log.txt").read_text(encoding="utf-8")
        self.assertIn("were laid before this stage", log)

    def test_a_refusal_nobody_can_be_blamed_for_takes_nothing_off_when_an_accepted_board_exists(self):
        """`_take_off` with no copper to blame: without an earlier accepted board everything this run laid goes (the
        bare board is the only safe answer); WITH one - the checkpoint after the critical nets - nothing is taken off
        and the refusal stands, so that the stage falls back to that board. multichannel_mixer, 2026-12-01: one
        starved pad no copper explained took all 488 items off, the 124 of the accepted checkpoint among them."""
        from types import SimpleNamespace
        from pcbx.designrules import Rules
        from pcbx.route import run as route_run
        from pcbx.route.core import Router, Transaction
        from pcbx.tests.test_route_core import tiny_board
        verdict = {"breaks": [{"rule": "HR-OUT-03", "findings": 1, "detail": "1 violation type(s) with more DRC errors than in "
                               "the input: starved_thermal 0 -> 1", "items": [], "nets": [], "uuids": [], "parts": []}]}

        def stage():
            board = tiny_board([("P1", 12, 12, "A"), ("P2", 18, 12, "A")], "nobody")
            self.addCleanup(shutil.rmtree, Path(board.path).parent, True)
            router = Router(board, Rules(board, None, None))
            transaction = Transaction(router)
            transaction.lay([{"kind": "track", "net": "A", "layer": "F.Cu", "start": (12.0, 12.0), "end": (18.0, 12.0), "width": 0.2}])
            transaction.commit()
            logged = []
            run = SimpleNamespace(log=logged.append, deviation=lambda *args, **kwargs: None)
            return board, router, run, logged

        with mock.patch("pcbx.route.run._named_by_kicad", return_value=set()), \
                mock.patch("pcbx.route.run._beside_kicads_findings", return_value=set()):
            board, router, run, logged = stage()
            removed = route_run._take_off(run, router, board, None, None, None, {}, verdict, {}, last=False, fall_back=True)
            self.assertEqual((removed["items"], removed["nets"]), (0, []))
            self.assertEqual(len(board.tracks), 1)
            self.assertIn("the board the judge accepted before is the result", logged[-1])
            board, router, run, logged = stage()
            removed = route_run._take_off(run, router, board, None, None, None, {}, verdict, {}, last=False)
            self.assertEqual((removed["items"], removed["nets"]), (1, ["A"]))
            self.assertEqual(len(board.tracks), 0)
            self.assertIn("everything the run laid", removed["by"])

    def test_a_pad_kicad_calls_starved_gets_a_spoke_before_anything_is_taken_off(self):
        """`pcbx.route.run._spokes`: for a `starved_thermal` the input does not have, a track from the pad to its pour
        that KiCad counts as a spoke (pcbx.place.mend.Spokes, BUILDER-C) is laid as copper of this run - a real
        second way first, a track along the pour's own spoke last and with its row in deviations.csv, at the width
        the net's current asks for - and nothing is taken off for it. Here what the stage does with what the module
        answers (the module is tested with KiCad in test_placer.py; the two together on the ESC's pad Q10.3 by
        tmp/builder/spoke_replay.py: 13 starved pads -> 12, as on the input): the reports and the board are files,
        the answer of `Spokes.mend` is given."""
        from types import SimpleNamespace
        from pcbx.designrules import Rules
        from pcbx.route import run as route_run
        from pcbx.route.core import Router
        from pcbx.tests.test_route_core import tiny_board
        board = tiny_board([("P1", 12, 12, "A"), ("P2", 18, 12, "A"), ("P3", 12, 17, "B"), ("P4", 18, 17, "B")], "starved")
        folder = Path(board.path).parent
        self.addCleanup(shutil.rmtree, folder, True)
        few = "Thermal relief connection to zone incomplete (layer F.Cu; zone min spoke count 2; actual 1)"
        island = "Thermal relief connection to zone incomplete (layer F.Cu; 3 spokes connected to isolated island)"

        def report(name: str, pads, said: str = few) -> str:
            path = folder / name
            path.write_text(json.dumps({"violations": [
                {"type": "starved_thermal", "severity": "error", "description": said,
                 "items": [{"description": "Zone [A] on F.Cu", "pos": {"x": 10.0, "y": 10.0}, "uuid": "zone-a"},
                           {"description": f"Pad 1 [A] of {ref} on F.Cu", "pos": {"x": x, "y": 12.0}, "uuid": f"pad-{ref}"}]}
                for ref, x in pads]}), encoding="utf-8")
            return str(path)

        def counts(starved: int, **others) -> dict:
            return {"before": {"errors_by_type": {}}, "after": {"errors_by_type": dict(others, starved_thermal=starved)}}

        before = {"report": report("before.json", [])}
        two = {"drc": counts(2), "after_report": report("two.json", [("P1", 12.0), ("P2", 18.0)]), "after_filled_board": str(board.path)}
        one = dict(two, drc=counts(1), after_report=report("one.json", [("P1", 12.0)]))
        other = dict(two, drc=counts(1), after_report=report("other.json", [("P2", 18.0)]))
        asked, along_passes = [], [False]

        class Spokes:
            def __init__(self, filled, rules, classes=None):
                self.pads = {}

            def mend(self, pad, layer, zone, allow_along=True):
                asked.append((pad.name, allow_along))
                x = float(pad.pos[0])
                piece = {"kind": "track", "net": "A", "layer": "F.Cu", "start": (x, 12.0), "end": (x, 13.5), "width": 0.2}
                if pad.name == "P1.1":
                    return {"how": "own spoke", "to": "", "pieces": [piece]}
                if allow_along and along_passes[0]:
                    return {"how": "along the pour's spoke", "to": "", "pieces": [piece]}
                return None                                                              # P2: no track passes

        def starved_pad(entry, pads, filled):
            name = entry["items"][1]["description"].split(" of ")[1].split(" ")[0]
            return filled.pad(f"{name}.1"), "F.Cu", "zone-a"

        def route(rules_json=None):
            router = Router(Board.load(board.path), Rules(board, None, None), rules_json)
            logged, rows = [], []
            run = SimpleNamespace(log=logged.append, deviation=lambda *args, **kwargs: rows.append((args, kwargs)))
            return router, run, logged, rows

        with mock.patch("pcbx.place.mend.Spokes", Spokes), mock.patch("pcbx.place.mend.starved_pad", starved_pad), \
                mock.patch("pcbx.place.mend.new_findings", lambda before_report, after_report: list(after_report["violations"])):
            # 1. two starved pads: one gets its spoke, one has no room - copper was laid, but the take-off is still asked
            router, run, logged, rows = route()
            state = {}
            done = route_run._spokes(run, router, before, two, {}, state)
            self.assertEqual((done["pads"], done["items"], done["answered"]), (["P1.1"], 1, False))
            self.assertEqual([(item.net, item.width, tuple(item.end)) for item in router.laid], [("A", 0.2, (12.0, 13.5))])
            self.assertEqual(state["spoked"], {"P1.1"})
            self.assertEqual(asked, [("P1.1", False), ("P2.1", False), ("P2.1", True)])   # a real second way first, along last
            self.assertEqual(rows, [])
            # ... and a pad that has its spoke and is named again is left to the take-off: no second spoke
            again = route_run._spokes(run, router, before, one, {}, state)
            self.assertEqual((again["pads"], again["answered"], len(router.laid)), ([], False, 1))
            # 2. the only new error is one starved pad and it gets its spoke: answered - nothing is to be taken off
            router, run, logged, rows = route()
            done = route_run._spokes(run, router, before, one, {}, {})
            self.assertEqual((done["pads"], done["answered"]), (["P1.1"], True))
            self.assertIn("nothing is taken off for it", logged[-1])
            # ... not answered when KiCad has another kind of new error as well
            router, run, logged, rows = route()
            self.assertFalse(route_run._spokes(run, router, before, dict(one, drc=counts(1, clearance=1)), {}, {})["answered"])
            # 3. only a track along the pour's own spoke passes: it is laid, and deviations.csv says what it is
            along_passes[0] = True
            router, run, logged, rows = route()
            done = route_run._spokes(run, router, before, other, {}, {})
            self.assertEqual((done["pads"], done["answered"], len(rows)), (["P2.1"], True, 1))
            self.assertEqual((rows[0][0][:3], rows[0][1]["item"]), (("route", "P2.1", "other"), "manual spoke along the pour's own spoke"))
            along_passes[0] = False
            # 4. a net with a current: the spoke is laid at the width the net's whole current asks for (0.5 mm here)
            wide = {"nets": {"A": {"class": "power_rail", "amps": 2.0, "pad_amps": {}, "clearance_mm": 0.2,
                                   "width_mm": {"F.Cu": 0.5, "B.Cu": 0.5}, "width_min_mm": {"F.Cu": 0.5, "B.Cu": 0.5},
                                   "stub_width_mm": {"F.Cu": 0.2, "B.Cu": 0.2}, "neck": {},
                                   "via": {"diameter": 0.6, "drill": 0.3, "count": 1}, "layers_allowed": ["F.Cu", "B.Cu"]}}}
            router, run, logged, rows = route(wide)
            with mock.patch("pcbx.rules.width_for", return_value=0.5):
                done = route_run._spokes(run, router, before, one, {}, {})
            self.assertEqual((done["pads"], [item.width for item in router.laid]), (["P1.1"], [0.5]))
            # ... and not at all where that width is more than a track can be
            router, run, logged, rows = route(wide)
            with mock.patch("pcbx.rules.width_for", return_value=83.7):
                done = route_run._spokes(run, router, before, one, {}, {})
            self.assertEqual((done["pads"], router.laid), ([], []))
            self.assertIn("at the width its current asks for", logged[-1])
            # 5. spokes that end on an island of the pour: a track to that island is no cure - the module is not asked
            del asked[:]
            router, run, logged, rows = route()
            cut = dict(one, after_report=report("island.json", [("P1", 12.0)], island))
            self.assertEqual(route_run._spokes(run, router, before, cut, {}, {}), {"pads": [], "items": 0, "answered": False})
            # 6. no starved pad more than the input has: nothing is asked either
            same = dict(one, drc={"before": {"errors_by_type": {"starved_thermal": 1}}, "after": {"errors_by_type": {"starved_thermal": 1}}})
            self.assertEqual(route_run._spokes(run, router, before, same, {}, {}), {"pads": [], "items": 0, "answered": False})
            self.assertEqual(asked, [])
        # 7. a report that is not there: nothing is laid, the log says why, the take-off is next
        router, run, logged, rows = route()
        gone = dict(one, after_report=str(folder / "missing.json"))
        self.assertEqual(route_run._spokes(run, router, before, gone, {}, {})["pads"], [])
        self.assertIn("no manual spokes", logged[-1])

    def test_b313_d_the_nets_the_judge_refused_for_copper_of_their_own_are_read_from_its_texts(self):
        """`pcbx.route.run._refused_for_their_current`: every finding of HR-PWR-01 begins with the net it is about - a
        track piece too narrow for the current the judge reads, a layer change with too few vias, a neck of a zone
        this run drew. A finding about a zone of the INPUT names the copper of other nets that squeezed it (K-219,
        N-025): its nets were not refused for a current of their own. The texts are the judge's (h743_fc, 2026-12-01)."""
        from pcbx.route.run import _refused_for_their_current
        entry = {"rule": "HR-PWR-01", "items": [
            "/5V_BEC on F.Cu at (163.90, 93.50): 0.800 mm for 3 A (mesh), needs 0.930 mm",
            "/GND neck in the fill towards pad D103.1 on F.Cu at (156.95, 88.26): 0.276 mm for 3 A, needs 0.930 mm (zone of the "
            "input, its narrowest neck was 0.703 of the width needed: narrower now; squeezed by track of /SPI1_SCK at (156.60, 88.70))",
            "/Power/BUCK2_SW at (171.20, 95.10): 1 via(s) of 0.300 mm drill for 2.5 A (the only way), needs 2",
            "/10V_VTX neck in the fill towards pad C5.1 on In3.Cu at (150.00, 90.00): 0.400 mm for 2 A, needs 0.650 mm (zone of this run)"]}
        nets = {"/5V", "/5V_BEC", "/GND", "/SPI1_SCK", "/Power/BUCK2_SW", "/10V_VTX", "/OTHER"}
        self.assertEqual(_refused_for_their_current(entry, nets), {"/5V_BEC", "/Power/BUCK2_SW", "/10V_VTX"})
        self.assertEqual(_refused_for_their_current(entry, {"/GND", "/SPI1_SCK"}), set())
        self.assertEqual(_refused_for_their_current({"rule": "HR-PWR-01"}, nets), set())

    def test_b313_e_for_a_squeezed_neck_the_copper_the_judge_names_goes_and_its_net_is_not_refused_for_a_current(self):
        """`_take_off` on an HR-PWR-01 break as the judge writes it since K-219: for the neck of a zone of the input
        that is narrower now, `uuids` hold the copper of OTHER nets at the neck - that copper goes with its piece,
        the squeezed net keeps its own, and nobody is remembered as refused for a current (d). A finding about a net's
        own copper in the same break does make that net one."""
        from types import SimpleNamespace
        from pcbx.designrules import Rules
        from pcbx.route import run as route_run
        from pcbx.route.core import Router, Transaction
        from pcbx.tests.test_route_core import tiny_board
        neck = ("A neck in the fill towards pad P9.1 on F.Cu at (15.00, 14.60): 0.276 mm for 3 A, needs 0.930 mm (zone of the "
                "input, wide enough at this place on the input: narrower now; squeezed by track of B at (15.00, 15.00))")
        mesh = "A on F.Cu at (16.50, 12.00): 0.200 mm for 3 A (mesh), needs 0.930 mm"

        def stage():
            board = tiny_board([("P1", 12, 12, "A"), ("P2", 18, 12, "A"), ("P3", 12, 15, "B"), ("P4", 18, 15, "B")], "necks")
            self.addCleanup(shutil.rmtree, Path(board.path).parent, True)
            router = Router(board, Rules(board, None, None))

            def lay(net, *points):
                transaction = Transaction(router)
                transaction.lay([{"kind": "track", "net": net, "layer": "F.Cu", "start": start, "end": end, "width": 0.2}
                                 for start, end in zip(points, points[1:])])
                return [item.uuid for item in transaction.commit()]

            own = lay("A", (12.0, 12.0), (15.0, 12.0), (18.0, 12.0))         # copper of the squeezed net: one piece, two items
            other = lay("B", (12.0, 15.0), (18.0, 15.0))                      # what squeezed its pour
            return board, router, own, other

        def take_off(board, router, entry):
            run = SimpleNamespace(log=lambda text: None, deviation=lambda *args, **kwargs: None)
            return route_run._take_off(run, router, board, None, None, None, {}, {"breaks": [entry]}, {}, last=False)

        # 1. the neck alone: the squeezing copper goes, the squeezed net keeps its own, nobody is refused for a current
        board, router, own, other = stage()
        removed = take_off(board, router, {"rule": "HR-PWR-01", "findings": 1, "uuids": list(other), "nets": ["B"], "items": [neck]})
        self.assertEqual((removed["nets"], removed["items"], removed["for_current"]), (["B"], 1, []))
        self.assertEqual({item.uuid for item in board.tracks}, set(own))
        # 2. a piece of the squeezed net is too narrow as well: its piece goes too, and that net is refused for its current
        board, router, own, other = stage()
        removed = take_off(board, router, {"rule": "HR-PWR-01", "findings": 2, "uuids": [own[1]] + list(other), "nets": ["A", "B"],
                                           "items": [mesh, neck]})
        self.assertEqual((removed["nets"], removed["items"], removed["for_current"]), (["A", "B"], 3, ["A"]))
        self.assertEqual(list(board.tracks), [])
        # 3. no neck among the findings: as before
        board, router, own, other = stage()
        removed = take_off(board, router, {"rule": "HR-PWR-01", "findings": 1, "uuids": [own[1]], "nets": ["A"], "items": [mesh]})
        self.assertEqual((removed["nets"], removed["items"], removed["for_current"]), (["A"], 2, ["A"]))
        self.assertEqual({item.uuid for item in board.tracks}, set(other))
        # 4. another rule names the same copper: nobody is refused for a current
        board, router, own, other = stage()
        removed = take_off(board, router, {"rule": "HR-MFG-02", "findings": 1, "uuids": [own[1]], "nets": ["A"], "items": [mesh]})
        self.assertEqual((removed["nets"], removed["for_current"]), (["A"], []))

    def test_b313_d_a_net_the_judge_refused_for_its_current_is_not_laid_again_by_the_mend(self):
        """`_mend` joins again what KiCad's fill left open - but not a net whose copper the judge refused for its current
        (HR-PWR-01) earlier in this run: the same search would lay the same copper, and every judgement of the H743
        costs 100 to 150 s (/5V_BEC was laid and refused three times on 2026-12-01). The log says why it stays open."""
        from types import SimpleNamespace
        from pcbx.route import run as route_run
        from pcbx.tests.test_route_core import tiny_board
        board = tiny_board([("P1", 12, 12, "A"), ("P2", 16, 12, "A"), ("P3", 12, 17, "B"), ("P4", 16, 17, "B")], "refused")
        self.addCleanup(shutil.rmtree, Path(board.path).parent, True)
        logged = []
        run = SimpleNamespace(log=logged.append, options={})
        router = SimpleNamespace(results={}, held={})

        class Laid(Exception):
            pass

        def router_on(*args, **kwargs):
            raise Laid()

        with mock.patch("pcbx.route.run._router_on", router_on):
            # A is open and was not open before the run (0): it would be laid again ...
            with self.assertRaises(Laid):
                route_run._mend(run, router, board.path, {}, {"opens_before": {"B": 1}, "in_force": None, "in_pad": False}, 0)
            # ... unless the judge refused its copper for its current in this run
            state = {"opens_before": {"B": 1}, "in_force": None, "in_pad": False, "refused_for_current": {"A"}}
            self.assertIsNone(route_run._mend(run, router, board.path, {}, state, 0))
        self.assertEqual(len(logged), 1)
        self.assertIn("mend A", logged[0])
        self.assertIn("not laid again", logged[0])
        self.assertIn("HR-PWR-01", logged[0])

    def test_a_squeezed_neck_the_judge_names_no_copper_for_never_costs_the_squeezed_net(self):
        """The judge since K-219 (N-025): the neck of a pour of the INPUT that is narrower now is a finding of
        HR-PWR-01, with the copper of other nets beside it in `uuids` - or, where the pour was parted farther away,
        with no copper at all and the squeezed net in `nets`. The stage used to take the copper of the nets a break
        names: on h743_fc that cost 251 items of /GND (2026-12-02), which had squeezed nothing. Now the squeezed net
        keeps its copper; the copper of other nets on that layer near the neck goes - 5 mm at first, twice as far
        each time the same neck is named again - and when there is none, nobody is blamed."""
        from types import SimpleNamespace
        from pcbx.designrules import Rules
        from pcbx.route import run as route_run
        from pcbx.route.core import Router, Transaction
        from pcbx.tests.test_route_core import tiny_board
        said = ("A neck in the fill towards pad P9.1 on F.Cu at (15.00, 13.00): 0.369 mm for 3 A, needs 0.930 mm (zone of the "
                "input, 0.659 mm at this place on the input: narrower now; no copper of another net of this run lies within "
                "0.86 mm of it on F.Cu)")
        entry = {"rule": "HR-PWR-01", "findings": 1, "uuids": [], "nets": ["A"], "items": [said],
                 "detail": "1 conductor(s) too small for their current: " + said}
        board = tiny_board([("P1", 12, 12, "A"), ("P2", 18, 12, "A"), ("P3", 12, 15, "B"), ("P4", 18, 15, "B"),
                            ("P5", 12, 19, "WALL"), ("P6", 18, 19, "WALL")], "cutters")
        self.addCleanup(shutil.rmtree, Path(board.path).parent, True)
        router = Router(board, Rules(board, None, None))

        def lay(net, layer, start, end):
            transaction = Transaction(router)
            transaction.lay([{"kind": "track", "net": net, "layer": layer, "start": start, "end": end, "width": 0.2}])
            return transaction.commit()[0].uuid

        own = lay("A", "F.Cu", (12.0, 12.0), (18.0, 12.0))          # copper of the squeezed net, 0.9 mm from the neck
        near = lay("B", "F.Cu", (12.0, 15.0), (18.0, 15.0))         # 1.9 mm from the neck
        far = lay("WALL", "F.Cu", (12.0, 19.0), (18.0, 19.0))       # 5.9 mm
        below = lay("WALL2", "B.Cu", (12.0, 13.0), (18.0, 13.0))    # under the neck, on the other layer
        run = SimpleNamespace(log=lambda text: None, deviation=lambda *args, **kwargs: None)
        reaches = {}

        def take_off(**more):
            return route_run._take_off(run, router, board, None, None, None, {}, {"breaks": [entry]}, {}, last=False,
                                       reaches=reaches, **more)

        removed = take_off()
        self.assertEqual((removed["nets"], removed["items"]), (["B"], 1))
        self.assertIn("near a neck the judge names no copper for", removed["by"])
        self.assertEqual(reaches, {("A neck in the fill towards pad P9.1", "F.Cu"): 5.0})
        removed = take_off()                                         # the same neck again: twice as far
        self.assertEqual((removed["nets"], removed["items"], list(reaches.values())), (["WALL"], 1, [10.0]))
        self.assertEqual({item.uuid for item in board.tracks}, {own, below})
        removed = take_off(fall_back=True)                           # nothing of another net is left on that layer: nobody is blamed
        self.assertEqual((removed["nets"], removed["items"]), ([], 0))
        self.assertEqual({item.uuid for item in board.tracks}, {own, below})
        removed = take_off()                                         # ... and without an accepted board to fall back to: everything
        self.assertEqual(removed["items"], 2)
        self.assertEqual(list(board.tracks), [])
        # where the judge DOES name what squeezed the neck, exactly that copper goes - and the squeezed net stays as well
        own = lay("A", "F.Cu", (12.0, 12.0), (18.0, 12.0))
        near = lay("B", "F.Cu", (12.0, 15.0), (18.0, 15.0))
        far = lay("WALL", "F.Cu", (12.0, 19.0), (18.0, 19.0))
        named = dict(entry, uuids=[near], nets=["B"], items=[said.replace(
            "no copper of another net of this run lies within 0.86 mm of it on F.Cu", "squeezed by track of B at (15.00, 15.00)")])
        removed = route_run._take_off(run, router, board, None, None, None, {}, {"breaks": [named]}, {}, last=False, reaches={})
        self.assertEqual((removed["nets"], removed["items"]), (["B"], 1))
        self.assertEqual({item.uuid for item in board.tracks}, {own, far})

    def test_an_input_that_cannot_be_used_is_exit_code_2(self):
        source = source_of("synth_led_2layer")
        for extra, text in ((("--backend", "no_such_router"), "no routing backend"), (("--nets", "NO_SUCH_NET"), "--nets names nets")):
            folder = TMP / f"refused_{uuid.uuid4().hex[:6]}"
            code, _stdout, stderr = run_command(["route", source, "--out", folder, *extra])
            self.assertEqual(code, 2, stderr[-400:])
            self.assertIn(text, stderr)
            self.assertNotIn("Traceback", stderr)
            self.assertFalse((folder / source.name).exists())                        # no result board
        code, _stdout, stderr = run_command(["route", TMP / "nothing_here.kicad_pro", "--out", TMP / "nothing"])
        self.assertEqual(code, 2, stderr[-400:])

    def test_copper_the_judge_refuses_is_taken_off_again_and_the_run_is_published(self):
        """The safety net of the stage, measured with a fault put in on purpose: stubs of a supply net laid at the
        least width of the rules (0.1 mm here) over more than 2 mm break HR-MFG-02. The judge refuses the board, the
        copper that broke the rule is taken off, the judge is asked again - exit code 1 with rows, not exit code 3."""
        from pcbx import rules as rules_module

        def narrow(router, net, amps):
            entry = router.rules_json["nets"].get(net)
            if not entry or amps is None or not entry["amps"] or amps >= entry["amps"] - 1e-12:
                return router.parameters(net)["widths"] if not entry else [float(entry["width_mm"][layer]) for layer in router.layers]
            return [float(rules_module.width_for(router.rules_json, net, layer, amps)) for layer in router.layers]

        # THE OWN ROUTER ALONE (L-702 out): the narrow stubs are patched into this process only - a second run would lay
        # the board without them, and its board, with nothing open, would be the result
        with mock.patch("pcbx.route.power._widths", narrow):
            code, folder, run, said, _seconds = self.route("synth_led_2layer", alone=True)
        self.own_router_was_alone(run)
        rows = self.check_folder("synth_led_2layer", code, folder, run, said)
        self.assertEqual(code, 1)
        self.assertGreaterEqual(run["settle_rounds"], 2)
        self.assertTrue(run["taken_off"])
        self.assertIn("HR-MFG-02", run["taken_off"][0]["rules"])
        stripped = {net for entry in run["taken_off"] for net in entry["nets"]}
        self.assertIn("+9V", stripped)                                               # the supply nets: only they have stubs
        self.assertTrue(stripped <= {"+9V", "GND"}, stripped)
        self.assertEqual({row["net"] for row in rows}, stripped)
        for row in rows:
            self.assertTrue(row["blocker"].startswith(recovery.TAKEN_OFF), row)
            self.assertEqual(row["blocker_class"], "short_of_room", row)
        deviations = rows_of(folder / "deviations.csv")
        self.assertTrue(any(row["net_or_part"] == "+9V" and row["kind"] == "other" and "refused by the judge" in row["reason"] for row in deviations))
        board = Board.load(folder / "synth_led_2layer.kicad_pcb")
        self.assertFalse([track for track in board.tracks if track.width < 0.2 - 1e-9 and track.length >= 2.0])

    def test_the_adoption_gate_only_names_copper_with_the_rules_of_the_run_and_inside_the_time_the_stage_has(self):
        """A break that KiCad's report explains and that names no copper (an open net, HR-OUT-02) goes to the adoption
        gate of the external routers (pcbx.route.backends._adopt.salvage) - to NAME the copper, nothing else:
          * without its manufacturing pre-check: those limits are the defaults of the knowledge base, the limits of the
            board are the owner's and the judge of the stage has them. h743_fc, 2026-12-01 (the owner's file allows a
            via in a pad): 176, 362 and 6 items went in three judgements of one run for "new via(s) with the hole in
            an SMD pad" that the judge had accepted;
          * with the rules.json of this run (the widths the router laid its vias in the supply regions by);
          * with a deadline when the run has a time limit - the time left less one more judgement of the stage.
        Measured with a judge that refuses the first board with such a break, and a stand-in for the gate that keeps
        what it was asked and takes the new copper of one net off."""
        for extra, limited in ((("--time-limit", "600"), True), ((), False)):
            real, asked, calls = Run.judge, [], []

            def judge(self, board_path, **arguments):
                verdict = real(self, board_path, **arguments)
                asked.append(bool(verdict["ok"]))
                if len(asked) > 1:
                    return verdict
                return {**verdict, "ok": False, "breaks": [{"rule": "HR-OUT-02", "detail": "1 net(s) with more open connections than in "
                                                            "the input (said on purpose by the test)", "findings": 1,
                                                            "items": ["said on purpose"], "nets": [], "uuids": [], "parts": []}]}

            def salvage(before_path, candidate_path, new_items, protected=None, layer_plan=None, **arguments):
                calls.append({"arguments": arguments, "time": time.time()})
                board = Board.load(candidate_path)
                net_of = {item.uuid: item.net for item in list(board.tracks) + list(board.vias)}
                victim = sorted(net_of[uuid] for uuid in new_items["tracks"])[0]
                return {"ok": True, "new_items": {kind: [uuid for uuid in new_items[kind] if net_of[uuid] != victim]
                                                  for kind in ("tracks", "vias")}}

            started = time.time()
            # THE OWN ROUTER ALONE (L-702 out): what was taken off and by whom is read from the own router's run
            with mock.patch.object(Run, "judge", judge), mock.patch("pcbx.route.backends._adopt.salvage", salvage):
                code, folder, run, said, _seconds = self.route("synth_led_2layer", *extra, alone=True)
            self.own_router_was_alone(run)
            self.check_folder("synth_led_2layer", code, folder, run, said)
            self.assertEqual(len(calls), 1, said[-600:])
            given = calls[0]["arguments"]
            self.assertIs(given["check_manufacturing"], False)
            rules = json.loads((folder / "rules.json").read_text(encoding="utf-8"))
            self.assertEqual(sorted(given["rules"]["nets"]), sorted(rules["nets"]))
            self.assertTrue(given["rules"]["nets"])
            if limited:
                self.assertIsNotNone(given["deadline"])
                self.assertGreater(given["deadline"], calls[0]["time"])                  # there was time for it ...
                self.assertLess(given["deadline"], started + 600.0 - 20.0)               # ... and one more judgement is kept back
            else:
                self.assertIsNone(given["deadline"])
            self.assertEqual(run["taken_off"][0]["by"], "the piece KiCad's report names")
            self.assertEqual(len(run["taken_off"][0]["nets"]), 1)
            self.assertEqual(asked[:2], [True, True])                                    # the real verdicts: ok before and after

    def test_the_general_nets_through_an_external_backend_and_the_critical_nets_by_the_own_router(self):
        """INTERFACES 7: `--backend NAME` hands the general nets to an external router on a COPY of the board as it is
        after the critical stage; what it brings back passed the adoption gate, and the judge of the run judges the
        whole board as always. (`--backend best` goes the same way through pcbx.route.backends.best.)"""
        from pcbx.route import backends
        usable, why = backends.load("freerouting").available()
        if not usable:
            self.skipTest(f"freerouting cannot run here: {why}")
        code, folder, run, said, _seconds = self.route("pw_test2", "--backend", "freerouting", "--time-limit", "300")
        self.check_folder("pw_test2", code, folder, run, said)
        self.assertEqual((run["backend"], run["backend_result"]["ok"]), ("freerouting", True))
        self.assertEqual((code, run["connections_open"]), (0, 0))
        board = Board.load(folder / "test2.kicad_pcb")
        classes = json.loads((folder / "classes.json").read_text(encoding="utf-8"))["nets"]
        supply = [track for track in board.tracks if classes[track.net]["class"] in ("power_rail", "gnd")]
        signal = [track for track in board.tracks if classes[track.net]["class"] not in ("power_rail", "gnd")]
        self.assertTrue(supply and all(track.locked for track in supply))           # laid first by the own router, locked for the backend
        self.assertTrue(signal)                                                      # the backend's copper, taken over
        log = (folder / "log.txt").read_text(encoding="utf-8")
        self.assertIn("backend freerouting:", log)

    def test_route_from_python_is_the_same_path(self):
        from pcbx import route as route_package
        source = source_of("synth_unknown_parts")
        before = sha_of_folder(source.parent)
        result = route_package.route(Project.open(source), None, None, {"out": TMP / "from_python", "images": False})
        self.assertEqual((result.exit_code, result.run["connections_total"], result.run["connections_open"]), (0, 8, 0))
        self.assertTrue((result.out / source.name).is_file())
        self.assertFalse((result.out / "after.png").exists())                         # images: False
        self.assertEqual(sha_of_folder(source.parent), before)

    # ------------------------------------------------------------------ the run frame
    def frame(self) -> Run:
        return Run.start("route", source_of("synth_led_2layer"), out=TMP / f"frame_{uuid.uuid4().hex[:6]}", images=False)

    def test_n018_the_count_of_the_copper_stands_where_kicads_report_is_cut(self):
        run = self.frame()
        run.connections(1345, 1345, ["A", "B", "C"])
        run._take_kicads_count({"A": 400, "B": KICAD_LIST_LIMIT - 400})               # the report stops at 499 entries
        self.assertEqual((run._connections["open"], run._connections["nets_open"]), (1345, ["A", "B", "C"]))
        self.assertIn("open_count_by", run.facts)
        run = self.frame()
        run.connections(20, 7, ["A", "B", "C"])
        run._take_kicads_count({"A": 3, "D": 2})                                       # a whole report: KiCad's count is reported
        self.assertEqual((run._connections["open"], run._connections["nets_open"]), (5, ["A", "D"]))
        self.assertNotIn("open_count_by", run.facts)

    def test_an_open_net_only_kicad_names_gets_its_row_from_the_stage_or_the_run_fails(self):
        run = self.frame()
        with self.assertRaises(RunError):
            run._check_open_rows(["MID"])                                              # HR-OUT-04: no row, no result
        asked = []

        def write(nets):
            asked.extend(nets)
            run.open_net(nets[0], "slow_digital", 0.0, "R1.2", "R2.2", "F.Cu", "F.Cu", "tool_fault", "counts disagree",
                         "self_test", 0, "self_test", 0, tries=0)
        run.rows_for_open = write
        run._check_open_rows(["MID"])
        self.assertEqual(asked, ["MID"])
        run._check_open_rows(["MID"])                                                  # the row is there now: nobody is asked again
        self.assertEqual(asked, ["MID"])

    def test_the_owners_file_beside_the_project_travels_into_the_working_copy(self):
        """<stem>.pcbx.yaml is where the owner's values go (the header of currents.yaml says so): the stages read
        it beside the copy they work on, and it is input that may not change."""
        source = source_of("pw_test2")
        folder = TMP / f"owner_{uuid.uuid4().hex[:6]}"
        shutil.copytree(source.parent, folder / "in")
        (folder / "in" / f"{source.stem}.pcbx.yaml").write_text("currents:\n  '+5V': {amps: 4.0}\n", encoding="utf-8")
        code, _stdout, stderr = run_command(["rules", folder / "in" / source.name, "--out", folder / "out"])
        self.assertEqual(code, 0, stderr[-600:])
        import yaml
        currents = yaml.safe_load((folder / "out" / "currents.yaml").read_text(encoding="utf-8"))
        self.assertEqual((currents["nets"]["+5V"]["amps"], currents["nets"]["+5V"]["basis"]), (4.0, "user"))
        self.assertTrue(currents["user_file"])
        run = Run.start("route", folder / "in" / source.name, out=folder / "frame", images=False)
        self.assertTrue((run.work.dir / f"{source.stem}.pcbx.yaml").is_file())
        self.assertIn(folder / "in" / f"{source.stem}.pcbx.yaml", run._input_hashes)

    # ------------------------------------------------------------------ the tier 1 rows of the benchmark
    @unittest.skipIf(QUICK, "slow: every tier 1 route row with its limit of 600 s (about 15 minutes)")
    def test_every_tier_1_route_row(self):
        complete = []
        for name, connections in TIER_1.items():
            code, folder, run, said, seconds = self.route(name, "--time-limit", TIER_1_LIMIT_S)
            self.check_folder(name, code, folder, run, said)
            # one line per row for whoever compares two states of the engine (the run folders are removed afterwards)
            print(f"tier 1 row {name}: exit {code}, {run['connections_open']} of {run['connections_total']} open, "
                  f"judge {'ok' if (run.get('gate') or {}).get('ok') else 'REFUSED'}, {run.get('settle_rounds', 0)} judgements, "
                  f"{sum(entry['items'] for entry in run.get('taken_off') or [])} items taken off, {seconds:.0f} s",
                  file=sys.stderr, flush=True)
            self.assertEqual(run["connections_total"], connections, name)
            self.assertLess(seconds, TIER_1_LIMIT_S, f"{name}: {seconds:.0f} s")
            # B-311 / N-023: no supply plane or region of a tier 1 row in more pieces, none cut (the judge's own count)
            for row in run["supply_planes"]:
                self.assertLessEqual(row["pieces_after"], row["pieces_before"], f"{name}: {row}")
            cuts = run["zones_judged"].get("zone_cuts") or {}
            self.assertEqual(cuts.get("cut", 0), 0, f"{name}: {str(cuts)[:300]}")
            self.assertEqual((run["zones_judged"].get("ground_planes") or {}).get("lost", []), [], name)
            if code == 0:
                complete.append(name)
        for name in ("ecc83_tube_amp", "synth_g4_6layer", "synth_led_2layer", "synth_led_6layer", "synth_unknown_parts", "pw_test1", "pw_test2"):
            self.assertIn(name, complete)


# ------------------------------------------------------------------------- the engine's own call (D-190 / D-194, B-317)
def published(name: str) -> tuple:
    """A result board of K-301 as it was published (fixtures/a/k301/<name>: the board, gzip, and what the run declared)
    -> (the bench input, the unpacked result, the record of the run)."""
    fixture = FIXTURES / name
    record = json.loads((fixture / "run.json").read_text(encoding="utf-8"))
    source = source_of(name)
    result = TMP / f"published_{name}_{uuid.uuid4().hex[:6]}" / source.name
    result.parent.mkdir(parents=True)
    result.write_bytes(gzip.decompress(sorted(fixture.glob("*.kicad_pcb.gz"))[0].read_bytes()))
    assert hashlib.sha256(result.read_bytes()).hexdigest() == record["sha256"], name
    return source, result, record


class TheEnginesOwnCall(unittest.TestCase):
    """The engine's last gate call is never milder than the benchmark's judge on a ground plane its own layer plan
    relied on (owner's rulings D-190 / D-194). Measured on three results of K-301 as they were published: the call the
    engine makes TODAY - classes, currents and layer plan of the input as this build derives them, the copper the run
    declared, and the ground planes the plan promises - on a board another build laid."""

    def call(self, name: str):
        """-> (commitment of the plan, judge(planes, board=None, new_items=None) -> verdict, what the call was made of)"""
        from types import SimpleNamespace
        if gate._checker() is None or not callable(getattr(gate._checker(), "gate", None)):
            self.skipTest("pcbx.checker.gate is not in this build")
        source, result, record = published(name)
        folder = result.parent
        project = Project.open(source).copy_to(folder / "work")
        classes = classify.classify_nets(project)
        currents = currents_module.estimate(project, classes)
        plan = layerplan.plan(project, classes)
        owner = classify.user_file(project)[0].get("manufacturing")
        judged_as = dict(owner) if isinstance(owner, dict) else record["profile"]
        profile = (owner.get("profile") if isinstance(owner, dict) else None) or record["profile"]
        sized_with = rules_module.derive(project, classes, currents, profile, plan=plan)["planes"]     # the planes of the engine's widths
        before = gate.before_state(source, folder / "gate")
        held = planes.commitment(plan, planes.ground_shares(Board.load(before["filled_board"]), planes.ground_nets_of(classes)))

        def judge(layers, board=None, new_items=None):
            return gate.judge(source, board or result, classes=classes, currents=currents, new_items=new_items or record["new_items"],
                              moved_parts=record["moved_parts"], profile=judged_as, declared_regions=record["declared_regions"],
                              work_dir=folder / "gate",
                              planes={"plane_layers": list(layers), "frees": False, "width_planes": list(sized_with)})
        return held, judge, SimpleNamespace(source=source, result=result, record=record, folder=folder, classes=classes,
                                            before=before, project=project)

    @unittest.skipIf(QUICK, "slow: the judge on a published board (KiCad fills and checks two boards)")
    def test_a_pour_side_under_a_signal_layer_that_a_run_took_below_80_percent_is_caught(self):
        """public_rp2040_minimal of K-301 run 2 (`--backend best`): F.Cu is a pure signal layer over the pour of B.Cu.
        KiCad fills 84.8 % of B.Cu with ground on the input; the external router laid 47 % of the tracks on it and left
        73.2 %. The run's own call measured the planes on its RESULT, found none and said ok; the benchmark's judge,
        which knows B.Cu as a plane of the designer, named HR-SI-01 four times. The call of today holds B.Cu."""
        held, judge, case = self.call("public_rp2040_minimal")
        self.assertEqual((held["relied"], held["layers"]), (["B.Cu"], ["B.Cu"]))
        self.assertAlmostEqual(held["evidence"]["B.Cu"]["ground_fill"], 0.848, places=3)
        verdict = judge(held["layers"])
        self.assertFalse(verdict["ok"])
        self.assertEqual(verdict["planes_handed_in"], {"plane_layers": ["B.Cu"], "frees": False, "width_planes": []})
        breaks = {entry["rule"]: entry for entry in verdict["breaks"]}
        self.assertIn("HR-SI-01", breaks, sorted(breaks))
        self.assertEqual(breaks["HR-SI-01"]["findings"], 4)                        # the four of the benchmark's judge
        self.assertIn("the plane beside it is no ground plane in the result", breaks["HR-SI-01"]["detail"])
        said = verdict["ground_planes"]
        self.assertEqual((said["plane_layers"], said["kept"], said["lost"]), (["B.Cu"], [], ["B.Cu"]))
        self.assertAlmostEqual(said["measured"]["B.Cu"]["result"], 0.732, places=3)
        self.assertAlmostEqual(said["measured"]["B.Cu"]["input"], 0.848, places=3)
        # what the judge names is the copper of the run that took the ground: 99 tracks and vias, the whole pour side
        named = set(breaks["HR-SI-01"]["uuids"])
        declared = set(case.record["new_items"]["tracks"]) | set(case.record["new_items"]["vias"])
        self.assertEqual(len(named), 99)
        self.assertTrue(named <= declared)
        # THE ANSWER OF THE STAGE (pcbx.route.run._takers_to_free): not all of them - the pieces that give back what the
        # plane lacks, the largest first, measured on the judge's fill of the input. Taken off, filled and judged again:
        # B.Cu is a ground plane, HR-SI-01 is gone, and most of the copper the judge named is still on the board
        from types import SimpleNamespace
        from pcbx.route.run import _pieces_of, _takers_to_free
        board = Board.load(case.result)
        rules = Project.open(case.source).rules()
        router = SimpleNamespace(laid=[item for item in list(board.tracks) + list(board.vias) if item.uuid in declared],
                                 rules_json={"nets": {net: {"class": entry.get("class")} for net, entry in case.classes["nets"].items()}},
                                 parameters=lambda net: {"clearance": float(rules.for_net(net).clearance)})
        fewer = _takers_to_free(router, board, case.before, verdict, breaks["HR-SI-01"], set(named))
        self.assertIsNotNone(fewer)
        doomed, everything = _pieces_of(router, board, fewer), _pieces_of(router, board, named)
        self.assertLess(len(fewer), 0.6 * len(named), (len(fewer), len(named)))                  # 51 of the 99 on 2026-12-02
        self.assertLess(len(doomed), 0.5 * len(everything), (len(doomed), len(everything)))        # 72 of 192 items in pieces
        for item in list(router.laid):
            if item.uuid in doomed:
                board.remove(item)
        lighter = board.save(case.folder / "lighter" / case.source.name)
        left = {key: [uuid for uuid in case.record["new_items"][key] if uuid not in doomed] for key in ("tracks", "vias", "zones")}
        again = judge(held["layers"], board=lighter, new_items=left)
        self.assertNotIn("HR-SI-01", {entry["rule"] for entry in again["breaks"]})
        self.assertEqual(again["ground_planes"]["lost"], [])
        self.assertGreaterEqual(again["ground_planes"]["measured"]["B.Cu"]["result"], 0.80)
        print(f"rp2040 of run 2: {len(fewer)} of 99 named items chosen, {len(doomed)} of {len(everything)} items in their pieces taken off; "
              f"B.Cu {verdict['ground_planes']['measured']['B.Cu']['result']:.4f} -> {again['ground_planes']['measured']['B.Cu']['result']:.4f}; "
              f"breaks left: {sorted(entry['rule'] for entry in again['breaks'])}", file=sys.stderr)

    @unittest.skipIf(QUICK, "slow: the judge on a published board of 8 layers (KiCad fills and checks two boards, twice)")
    def test_an_inner_plane_the_plan_cannot_keep_is_not_promised_and_the_run_is_not_refused_for_it(self):
        """royalblue54l_feather of K-301 run 1 (own router): In1.Cu and In6.Cu are the plan's ground planes, 81.8 % of
        ground on the input - 78.1 % as the designer routed the board, whose judge set holds no plane. The run's 34 vias
        of other nets left 79.2 %. A call that held the run to both layers refuses the board (HR-SI-01, the planes
        named as lost); the plan does not promise an inner plane below 86 % on the input, and the call the engine
        makes passes the board as the benchmark's judge did."""
        held, judge, _case = self.call("royalblue54l_feather")
        self.assertEqual((held["relied"], held["layers"]), (["In1.Cu", "In6.Cu"], []))
        for layer in held["relied"]:
            self.assertAlmostEqual(held["evidence"][layer]["ground_fill"], 0.818, places=3)
            self.assertIn("not promised", held["evidence"][layer]["basis"])
        verdict = judge(held["layers"])
        self.assertTrue(verdict["ok"], verdict["breaks"])
        self.assertEqual(verdict["planes_handed_in"], {"plane_layers": [], "frees": False, "width_planes": []})
        strict = judge(held["relied"])                                               # the promise the engine does NOT make
        self.assertFalse(strict["ok"])
        breaks = {entry["rule"]: entry for entry in strict["breaks"]}
        self.assertEqual(sorted(breaks), ["HR-SI-01"])
        self.assertEqual(breaks["HR-SI-01"]["findings"], 7)
        self.assertIn("the 34 track(s) / via(s) / zone(s) of other nets of this run that take the ground of the plane",
                      breaks["HR-SI-01"]["detail"])
        said = strict["ground_planes"]
        self.assertEqual(said["lost"], ["In1.Cu", "In6.Cu"])
        for layer in said["lost"]:
            self.assertAlmostEqual(said["measured"][layer]["result"], 0.792, places=3)
            self.assertAlmostEqual(said["measured"][layer]["input"], 0.818, places=3)

    @unittest.skipIf(QUICK, "slow: the judge on a published board of 290 parts (KiCad fills and checks two boards)")
    def test_no_layer_is_freed_under_a_crystal_by_a_plane_the_run_itself_measured(self):
        """video_4layer of K-301 run 2: In1.Cu, 83.7 % of ground on the input and 80.6 % on the result, counted as a
        ground plane in the run's own call and freed B.Cu under the crystal X3 - four tracks of Net-(U20-VCC) lie
        there. The benchmark's judge knows no plane on this board (76.6 % as designed) and names them (HR-SI-06).
        The call of today promises In1.Cu to nobody and frees nothing: the same four tracks are named."""
        held, judge, _case = self.call("video_4layer")
        self.assertEqual((held["relied"], held["layers"]), (["In1.Cu"], []))
        self.assertAlmostEqual(held["evidence"]["In1.Cu"]["ground_fill"], 0.837, places=3)
        verdict = judge(held["layers"])
        self.assertFalse(verdict["ok"])
        breaks = {entry["rule"]: entry for entry in verdict["breaks"]}
        self.assertIn("HR-SI-06", breaks, sorted(breaks))
        self.assertEqual(breaks["HR-SI-06"]["nets"], ["Net-(U20-VCC)"])
        self.assertEqual(len(breaks["HR-SI-06"]["uuids"]), 4)
        self.assertIn("X3", breaks["HR-SI-06"]["detail"])
        self.assertIn("B.Cu", breaks["HR-SI-06"]["detail"])


if __name__ == "__main__":
    unittest.main()
