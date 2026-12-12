"""
B-100 - the command line, the run folder and the pictures (swarm/INTERFACES.md 3 and 5.6).

  * exit codes 0 / 1 / 2 / 3 / 4, each produced by a real run of `pcbx route` with a stand-in stage;
  * --out default <project folder>/pcbx_out/<command>_<stamp>/, the project is copied to <out>/work first,
    the input files are byte-identical afterwards (HR-OUT-01), a run that wrote to its input is exit 4;
  * a board is published only through the judge: a candidate with a new open net is refused (exit 3,
    REFUSED.md, candidate in refused/, no result board);
  * open connections without a row in open_nets.csv are a bug of the engine, not a result (HR-OUT-04);
  * earlier run folders inside the project folder are not copied into the next working copy;
  * board_image draws all copper layers of the H743 in under 20 s.

The stand-in stages use the human-routed and the stripped copy of boards/ecc83_tube_amp; the judge is KiCad's
DRC after a refill (pcbx.gate.drc_filled) - the CHECKER's gate is tested with the engine, not here.
Needs KiCad (pcbx.kicad.find).
"""
import csv
import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import time
import unittest
import uuid
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

from pcbx import cli, gate, kicad, report, run as run_module
from pcbx.run import InputError, Run

ROOT = Path(__file__).resolve().parents[2]
ROUTED = ROOT / "boards" / "ecc83_tube_amp"                           # the human layout: nothing open
STRIPPED = ROOT / "bench" / "boards" / "ecc83_tube_amp" / "route"     # the same board without tracks and vias
STEM = "ecc83-pp"                                                     # 20 connections, 14 open after a fill
OPEN_NETS = ("Net-(P2-P1)", "Net-(P3-P1)")
TMP = ROOT / "tmp" / "builder"


def sha(path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


# ----------------------------------------------------------------------------------- stand-in stages
def stage_routes_everything(run: Run) -> None:
    """Puts the human-routed board forward: 20 connections, none open."""
    candidate = run.scratch("stage") / f"{STEM}.kicad_pcb"
    shutil.copyfile(ROUTED / f"{STEM}.kicad_pcb", candidate)
    run.fact(backend="stand-in", seed=run.options.get("seed", 0))
    run.connections(20, 0, [])
    run.candidate(candidate, new_items={"tracks": ["11111111-2222-3333-4444-555555555555"], "vias": [], "zones": []})


def stage_leaves_all_open(run: Run) -> None:
    """Changes nothing and logs every connection KiCad reports open with its blocker and two fixes."""
    verdict = gate.drc_filled(run.work.pcb_path, run.scratch("stage_drc"))
    run.connections(20, verdict["unconnected"], verdict["unconnected_by_net"])
    for net in sorted(verdict["unconnected_by_net"]):
        run.open_net(net, "slow_digital", 11.0, "P2.1", "R1.1", "F.Cu", "F.Cu", "ends_free_no_path",
                     "stand-in stage routes nothing", "rip_up_reroute", 2, "other_layer_pair", 2, tries=1)
    run.deviation("stand-in", "R1", "nudge", item="R1", value=0.2, limit=1.0, reason="example row")
    run.candidate(run.work.pcb_path)


def stage_forgets_open_rows(run: Run) -> None:
    """Claims that one net is open and logs no row; KiCad finds 14 open items on 8 nets."""
    run.connections(20, 1, [OPEN_NETS[0]])
    run.candidate(run.work.pcb_path)


def stage_strips_the_board(run: Run) -> None:
    """Puts a board forward that has lost its routing: every net of the input opens."""
    candidate = run.scratch("stage") / f"{STEM}.kicad_pcb"
    shutil.copyfile(STRIPPED / f"{STEM}.kicad_pcb", candidate)
    run.connections(20, 14, [])
    run.candidate(candidate)


def stage_crashes(run: Run) -> None:
    raise ZeroDivisionError("stand-in stage")


def stage_writes_its_input(run: Run) -> None:
    with open(run.project.pcb_path, "ab") as handle:
        handle.write(b"\n")
    run.candidate(run.work.pcb_path)


def stage_rejects_the_input(run: Run) -> None:
    raise InputError("the board has no outline")


def stage_only_reads(run: Run) -> None:
    """Like `pcbx rules`: the board is the input, byte for byte."""
    run.candidate(run.work.pcb_path, unchanged=True)


def stage_asks_two_switches(run: Run) -> None:
    """An engine with two changes of the improvement loop behind their switches (INTERFACES 10.1)."""
    from pcbx import improve
    run.fact(switch_on=improve.on("L-990"), switch_off=improve.on("L-991"))
    run.candidate(run.work.pcb_path, unchanged=True)


JUDGED_EARLY = {"mode": "same"}


def stage_judges_early(run: Run) -> None:
    """Asks the judge about the routed board, then about ANOTHER board (the input without copper: 14 items open),
    then names the FIRST one as the candidate - as it was judged ("same"), with a byte more ("changed"), with other
    new items ("other items") or with a moved part ("moved parts"). The route stage does the first: it falls back to
    the board the judge accepted after the critical nets when the board with all the copper is refused to the end.
    "same planes" / "other planes": the judge is asked with the ground planes the run promised (D-194) and the
    candidate is named with the same promise, or with another."""
    first = run.scratch("stage") / f"{STEM}.kicad_pcb"
    shutil.copyfile(ROUTED / f"{STEM}.kicad_pcb", first)
    items = {"tracks": ["11111111-2222-3333-4444-555555555555"], "vias": [], "zones": []}
    mode = JUDGED_EARLY["mode"]
    planes = {"plane_layers": ["B.Cu"], "frees": False} if mode in ("same planes", "other planes") else None
    run.fact(early_ok=bool(run.judge(first, new_items=items, planes=planes)["ok"]))
    other = run.scratch("other") / f"{STEM}.kicad_pcb"
    shutil.copyfile(STRIPPED / f"{STEM}.kicad_pcb", other)
    run.fact(other_open=run.judge(other, new_items={"tracks": [], "vias": [], "zones": []})["drc"]["after"]["unconnected"])
    if mode == "changed":
        with open(first, "ab") as handle:
            handle.write(b"\n")
    if mode == "other items":
        items = {"tracks": ["99999999-2222-3333-4444-555555555555"], "vias": [], "zones": []}
    if mode == "other planes":
        planes = {"plane_layers": ["F.Cu"], "frees": False}
    run.connections(20, 0, [])
    run.candidate(first, new_items=items, moved_parts=["R1"] if mode == "moved parts" else (), planes=planes)


class CliCase(unittest.TestCase):
    def setUp(self):
        self.tmp = TMP / f"test_cli_{uuid.uuid4().hex[:8]}"
        self.tmp.mkdir(parents=True)
        self.addCleanup(shutil.rmtree, self.tmp, True)
        patcher = mock.patch.object(gate, "_checker", lambda: None)      # judge: KiCad DRC after a refill
        patcher.start()
        self.addCleanup(patcher.stop)

    def project(self, source: Path, name: str = "proj") -> Path:
        folder = self.tmp / name
        shutil.copytree(source, folder)
        return folder / f"{STEM}.kicad_pro"

    def call(self, stage, argv):
        """pcbx route ... with a stand-in stage -> (exit code, stdout, stderr)."""
        out, err = io.StringIO(), io.StringIO()
        target = f"{__name__}:{stage.__name__}"
        with mock.patch.dict(cli.STAGES, {"route": target, "rules": target}), redirect_stdout(out), redirect_stderr(err):
            try:
                code = cli.main([str(a) for a in argv])
            except SystemExit as leave:
                code = leave.code
        return code, out.getvalue(), err.getvalue()


class ExitCodes(CliCase):
    def test_exit_0_result_is_a_copy_with_its_project_files(self):
        pro = self.project(STRIPPED)
        before = {path: sha(path) for path in pro.parent.iterdir() if path.is_file()}
        out = self.tmp / "out0"
        code, stdout, stderr = self.call(stage_routes_everything, ["route", pro, "--out", out, "--seed", "7"])
        self.assertEqual(code, 0, stderr)
        # pcbx's one line of the result: on stdout as v1.0.0 printed it - on stderr once stdout holds the ONE JSON
        # document (task C-604, switch V2-JSON-STDOUT; what stands on stdout then: pcbx/tests/test_cli_json.py)
        self.assertIn("20 connections, 0 open", stderr if cli.json_on() else stdout)
        for name in (f"{STEM}.kicad_pcb", f"{STEM}.kicad_pro", f"{STEM}.kicad_sch", "report.md", "run.json",
                     "deviations.csv", "open_nets.csv", "before.png", "after.png", "work"):
            self.assertTrue((out / name).exists(), name)
        self.assertEqual(sha(out / f"{STEM}.kicad_pcb"), sha(ROUTED / f"{STEM}.kicad_pcb"))
        self.assertFalse((out / "REFUSED.md").exists())
        run = json.loads((out / "run.json").read_text(encoding="utf-8"))
        self.assertEqual(run["schema"], 1)
        self.assertEqual(run["command"], "route")
        self.assertEqual(run["result"], f"{STEM}.kicad_pcb")
        self.assertEqual(run["input_sha256"], sha(pro.with_suffix(".kicad_pcb")))
        self.assertEqual((run["connections_total"], run["connections_open"], run["nets_open"]), (20, 0, []))
        self.assertEqual(run["new_items"]["tracks"], ["11111111-2222-3333-4444-555555555555"])
        self.assertEqual((run["backend"], run["seed"], run["exit_code"]), ("stand-in", 7, 0))
        self.assertEqual(run["gate"], "drc only")
        self.assertTrue(run["gate_detail"]["ok"])
        self.assertEqual(run["gate_detail"]["drc"]["before"]["unconnected"], 14)
        self.assertEqual(run["gate_detail"]["drc"]["after"]["unconnected"], 0)
        self.assertEqual(run["versions"]["kicad"], kicad.find().version)
        self.assertRegex(run["started"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d[+-]\d\d:\d\d$")
        self.assertTrue(run["input_unchanged"])
        # nothing beside the input was written, and the input is byte-identical (HR-OUT-01)
        self.assertEqual({path: sha(path) for path in pro.parent.iterdir() if path.is_file()}, before)
        self.assertEqual(sorted(p.name for p in pro.parent.iterdir() if p.is_dir()), [])
        text = (out / "report.md").read_text(encoding="utf-8")
        self.assertIn("## Gate", text)
        self.assertIn("**passed**", text)

    def test_exit_1_open_connections_are_logged_with_blocker_and_two_fixes(self):
        pro = self.project(STRIPPED)
        out = self.tmp / "out1"
        code, stdout, stderr = self.call(stage_leaves_all_open, ["route", pro, "--out", out, "--no-images"])
        self.assertEqual(code, 1, stderr)
        rows = list(csv.DictReader(open(out / "open_nets.csv", encoding="utf-8", newline="")))
        self.assertEqual(len(rows), 8)                                   # the 8 nets KiCad reports open
        self.assertTrue(set(OPEN_NETS) <= {row["net"] for row in rows})
        self.assertEqual(list(rows[0].keys()), list(run_module.OPEN_COLUMNS))
        for row in rows:
            self.assertTrue(row["blocker_class"] and row["blocker"] and row["fix_1"] and row["fix_2"])
        deviations = list(csv.DictReader(open(out / "deviations.csv", encoding="utf-8", newline="")))
        self.assertEqual(list(deviations[0].keys()), list(run_module.DEVIATION_COLUMNS))
        self.assertEqual((deviations[0]["kind"], deviations[0]["value"], deviations[0]["limit"]), ("nudge", "0.2", "1"))
        run = json.loads((out / "run.json").read_text(encoding="utf-8"))
        self.assertEqual((run["exit_code"], run["connections_open"], run["deviations"]), (1, 14, 1))
        self.assertEqual(run["nets_open"], sorted(row["net"] for row in rows))
        self.assertTrue((out / f"{STEM}.kicad_pcb").is_file())           # a valid result: the best state reached
        self.assertFalse((out / "before.png").exists())

    def test_exit_2_input_cannot_be_used_one_line_no_traceback(self):
        pro = self.project(STRIPPED)
        cases = [
            (["route", self.tmp / "nothing_here.kicad_pro"], "no such file"),
            (["route", pro.parent / f"{STEM}.kicad_sym"], "no such file"),
            (["route", pro, "--out", pro.parent], "--out may not be the project folder"),
            (["route", pro, "--time-limit", "0"], "--time-limit"),
        ]
        text_file = self.tmp / "notes.txt"
        text_file.write_text("not a board", encoding="utf-8")
        cases.append((["route", text_file], "not a KiCad project"))
        broken = self.tmp / "broken"
        broken.mkdir()
        (broken / "b.kicad_pcb").write_text("(kicad_pcb (version 20241229", encoding="utf-8")
        cases.append((["route", broken / "b.kicad_pcb"], "b.kicad_pcb"))
        occupied = self.tmp / "occupied"
        occupied.mkdir()
        (occupied / "mine.txt").write_text("keep", encoding="utf-8")
        cases.append((["route", pro, "--out", occupied], "not empty"))
        for argv, expected in cases:
            code, stdout, stderr = self.call(stage_routes_everything, argv)
            self.assertEqual(code, 2, f"{argv}: {stderr}")
            self.assertIn(expected, stderr)
            self.assertNotIn("Traceback", stderr)
            self.assertEqual(len(stderr.strip().splitlines()), 1, stderr)
        self.assertEqual((occupied / "mine.txt").read_text(encoding="utf-8"), "keep")
        self.assertEqual(sorted(p.name for p in pro.parent.iterdir() if p.is_dir()), [])     # no run folder was made
        code, _stdout, stderr = self.call(stage_routes_everything, ["route"])                # usage error
        self.assertEqual(code, 2)
        code, _stdout, stderr = self.call(stage_rejects_the_input, ["route", pro, "--out", self.tmp / "out2"])
        self.assertEqual(code, 2)
        self.assertIn("the board has no outline", stderr)
        self.assertNotIn("Traceback", stderr)
        self.assertFalse((self.tmp / "out2" / f"{STEM}.kicad_pcb").exists())

    def test_exit_2_holdout_boards_are_refused(self):
        folder = self.tmp / "_holdout" / "x"                 # a stand-in: the real holdout boards are never touched
        shutil.copytree(STRIPPED, folder)
        code, _stdout, stderr = self.call(stage_routes_everything, ["route", folder / f"{STEM}.kicad_pro"])
        self.assertEqual(code, 2)
        self.assertIn("holdout", stderr)
        self.assertFalse((folder / "pcbx_out").exists())

    def test_exit_2_stage_that_is_not_built(self):
        pro = self.project(STRIPPED)
        with mock.patch.dict(cli.STAGES, {"route": "pcbx.no_such_stage_module:command"}):
            err = io.StringIO()
            with redirect_stderr(err):
                code = cli.main(["route", str(pro)])
        self.assertEqual(code, 2)
        self.assertIn("no 'route' stage", err.getvalue())
        self.assertFalse((pro.parent / "pcbx_out").exists())

    def test_exit_3_a_candidate_that_opens_nets_is_refused(self):
        pro = self.project(ROUTED)
        out = self.tmp / "out3"
        code, stdout, stderr = self.call(stage_strips_the_board, ["route", pro, "--out", out])
        self.assertEqual(code, 3, stderr)
        self.assertFalse((out / f"{STEM}.kicad_pcb").exists())           # no result board
        self.assertTrue((out / "REFUSED.md").is_file())
        self.assertTrue((out / "refused" / f"{STEM}.kicad_pcb").is_file())
        self.assertTrue((out / "refused" / f"{STEM}.kicad_pro").is_file())
        run = json.loads((out / "run.json").read_text(encoding="utf-8"))
        self.assertEqual((run["exit_code"], run["result"]), (3, None))
        rules = {entry["rule"] for entry in run["gate_detail"]["breaks"]}
        self.assertEqual(rules, {"HR-OUT-02"})
        self.assertGreaterEqual(len(run["gate_detail"]["new_open_nets"]), 3)
        self.assertIn("HR-OUT-02", (out / "REFUSED.md").read_text(encoding="utf-8"))
        self.assertFalse((out / "after.png").exists())

    def test_exit_4_internal_error_with_traceback(self):
        pro = self.project(STRIPPED)
        out = self.tmp / "out4"
        code, _stdout, stderr = self.call(stage_crashes, ["route", pro, "--out", out, "--no-images"])
        self.assertEqual(code, 4)
        self.assertIn("ZeroDivisionError", stderr)
        self.assertIn("Traceback", stderr)
        run = json.loads((out / "run.json").read_text(encoding="utf-8"))
        self.assertEqual((run["exit_code"], run["result"]), (4, None))
        self.assertIn("ZeroDivisionError", (out / "error.txt").read_text(encoding="utf-8"))
        self.assertFalse((out / f"{STEM}.kicad_pcb").exists())

    def test_exit_4_open_nets_without_a_row_are_not_a_result(self):
        pro = self.project(STRIPPED)
        out = self.tmp / "out5"
        code, _stdout, stderr = self.call(stage_forgets_open_rows, ["route", pro, "--out", out, "--no-images"])
        self.assertEqual(code, 4)
        self.assertIn("HR-OUT-04", stderr)
        self.assertIn("8 open nets have no row", stderr)                 # KiCad's list, not the stage's claim
        self.assertFalse((out / f"{STEM}.kicad_pcb").exists())           # nothing was published

    def test_exit_4_a_stage_that_wrote_its_input_is_caught(self):
        pro = self.project(STRIPPED)
        out = self.tmp / "out6"
        code, _stdout, stderr = self.call(stage_writes_its_input, ["route", pro, "--out", out, "--no-images"])
        self.assertEqual(code, 4)
        self.assertIn("HR-OUT-01", stderr)


class RunFolder(CliCase):
    def test_default_out_folder_and_work_copy(self):
        pro = self.project(STRIPPED)
        code, stdout, stderr = self.call(stage_only_reads, ["rules", pro])
        self.assertEqual(code, 0, stderr)
        folders = sorted((pro.parent / "pcbx_out").iterdir())
        self.assertEqual(len(folders), 1)
        out = folders[0]
        self.assertRegex(out.name, r"^rules_\d{8}_\d{6}$")
        self.assertTrue((out / "work" / f"{STEM}.kicad_pcb").is_file())                    # the project was copied first
        self.assertEqual(sha(out / "work" / f"{STEM}.kicad_pcb"), sha(pro.with_suffix(".kicad_pcb")))
        self.assertEqual(sha(out / f"{STEM}.kicad_pcb"), sha(pro.with_suffix(".kicad_pcb")))
        run = json.loads((out / "run.json").read_text(encoding="utf-8"))
        self.assertEqual(run["gate"], "not needed: the board is byte-identical to the input")
        self.assertFalse((out / "before.png").exists())                                     # rules lays no copper
        # a second run does not drag the first one into its working copy
        time.sleep(1.1)
        code, _stdout, stderr = self.call(stage_only_reads, ["rules", pro])
        self.assertEqual(code, 0, stderr)
        folders = sorted((pro.parent / "pcbx_out").iterdir())
        self.assertEqual(len(folders), 2)
        copied = [p.relative_to(folders[1] / "work").as_posix() for p in (folders[1] / "work").rglob("*") if p.is_file()]
        self.assertEqual(sorted(copied), sorted(f"{STEM}{suffix}" for suffix in (".kicad_pcb", ".kicad_pro", ".kicad_sch")))

    def test_a_board_without_a_project_file_is_a_project_too(self):
        folder = self.tmp / "bare"
        shutil.copytree(ROOT / "bench" / "boards" / "synth_led_2layer" / "route", folder)
        self.assertFalse((folder / "synth_led_2layer.kicad_pro").exists())
        out = self.tmp / "bare_out"
        code, _stdout, stderr = self.call(stage_only_reads, ["rules", folder / "synth_led_2layer.kicad_pro", "--out", out])
        self.assertEqual(code, 0, stderr)
        self.assertTrue((out / "synth_led_2layer.kicad_pcb").is_file())
        self.assertTrue((out / "synth_led_2layer.kicad_sch").is_file())

    def test_same_out_folder_again_replaces_the_earlier_run(self):
        pro = self.project(STRIPPED)
        out = self.tmp / "again"
        code, _stdout, stderr = self.call(stage_leaves_all_open, ["route", pro, "--out", out, "--no-images"])
        self.assertEqual(code, 1, stderr)
        (out / "keep_me.txt").write_text("the user's own note", encoding="utf-8")
        code, _stdout, stderr = self.call(stage_only_reads, ["rules", pro, "--out", out])
        self.assertEqual(code, 0, stderr)
        run = json.loads((out / "run.json").read_text(encoding="utf-8"))
        self.assertEqual(run["command"], "rules")
        self.assertEqual(list(csv.DictReader(open(out / "open_nets.csv", encoding="utf-8", newline=""))), [])
        self.assertTrue((out / "keep_me.txt").is_file())                 # only files the earlier run listed are removed

    def test_run_json_names_the_switches_of_the_improvement_loop(self):
        pro = self.project(STRIPPED)
        out = self.tmp / "loop"
        kept_file = self.tmp / "improvements.yaml"
        kept_file.write_text("kept: [L-992]\nreverted: []\noverrides: {}\n", encoding="utf-8")
        environment = {"PCBX_TRY": "L-990", "PCBX_IMPROVEMENTS_FILE": str(kept_file)}
        with mock.patch.dict(os.environ, environment):
            code, _stdout, stderr = self.call(stage_asks_two_switches, ["rules", pro, "--out", out, "--no-images"])
        self.assertEqual(code, 0, stderr)
        run = json.loads((out / "run.json").read_text(encoding="utf-8"))
        self.assertEqual(run["improvements"]["kept"], ["L-992"])
        self.assertEqual(run["improvements"]["trying"], ["L-990"])
        self.assertTrue({"L-990", "L-991"} <= set(run["improvements"]["used"]))
        self.assertNotIn("L-992", run["improvements"]["used"])          # kept, but this engine never asked for it
        self.assertEqual((run["switch_on"], run["switch_off"]), (True, False))
        # without the loop (nothing kept, nothing tried) the entry is there and empty
        out = self.tmp / "no_loop"
        empty_file = self.tmp / "none.yaml"
        with mock.patch.dict(os.environ, {"PCBX_TRY": "", "PCBX_IMPROVEMENTS_FILE": str(empty_file)}):
            code, _stdout, stderr = self.call(stage_only_reads, ["rules", pro, "--out", out, "--no-images"])
        self.assertEqual(code, 0, stderr)
        run = json.loads((out / "run.json").read_text(encoding="utf-8"))
        self.assertEqual((run["improvements"]["kept"], run["improvements"]["trying"]), ([], []))

    def test_a_board_reaches_the_run_folder_only_through_the_judge(self):
        pro = self.project(STRIPPED)
        run = Run.start("route", pro, out=self.tmp / "direct", options={"images": False})
        with self.assertRaises(run_module.RunError):
            run.candidate(pro.with_suffix(".kicad_pcb"))                 # the input itself is never a candidate
        with self.assertRaises(run_module.RunError):
            run.open_net("N1", "slow_digital", 1.0, "R1.1", "R2.1", "F.Cu", "F.Cu", "ends_free_no_path", "x", "fix", 1, "", 0)
        with self.assertRaises(run_module.RunError):
            run.deviation("route", "N1", "made_up_kind")
        routed = run.scratch("x") / "c.kicad_pcb"
        shutil.copyfile(ROUTED / f"{STEM}.kicad_pcb", routed)
        run.candidate(routed, unchanged=True)                            # claims "unchanged" but is not the input
        with self.assertRaises(run_module.RunError):
            run.finish()
        self.assertFalse((run.out / f"{STEM}.kicad_pcb").exists())

    def test_a_verdict_belongs_to_the_bytes_and_the_arguments_it_was_given_for(self):
        """Run keeps every verdict of Run.judge by the sha256 of the judged board and the judge's arguments, and
        finish() takes one over only for exactly these (coordinator, 2026-12-01 16:25: 'a verdict belongs to the bytes
        it was given for'). Counted here: a board judged EARLIER in the run - another board was judged after it - is
        published without a second judgement; the same board with one byte more is judged again; so is the same board
        named with other new items, and with a moved part. Nothing reaches the run folder without a verdict of its own.
        The ground planes a run promised (D-194, B-317) are an argument of the judge like the others: the same promise
        is the same judgement, another promise is judged again - and every call carries the promise it was made with."""
        real = gate.judge
        for mode, judgements in (("same", 2), ("changed", 3), ("other items", 3), ("moved parts", 3), ("same planes", 2),
                                 ("other planes", 3)):
            name = mode.replace(" ", "_")
            pro = self.project(STRIPPED, f"proj_{name}")
            out = self.tmp / f"out_{name}"
            with mock.patch.dict(JUDGED_EARLY, {"mode": mode}), mock.patch.object(gate, "judge", side_effect=real) as counted:
                code, _stdout, stderr = self.call(stage_judges_early, ["route", pro, "--out", out])
            self.assertEqual(code, 0, f"{mode}: {stderr[-400:]}")
            self.assertEqual(counted.call_count, judgements, mode)
            handed = [call.kwargs.get("planes") for call in counted.call_args_list]
            pour = {"plane_layers": ["B.Cu"], "frees": False}
            self.assertEqual(handed, {"same planes": [pour, None], "other planes": [pour, None, {"plane_layers": ["F.Cu"], "frees": False}]}
                             .get(mode, [None] * judgements), mode)
            run = json.loads((out / "run.json").read_text(encoding="utf-8"))
            self.assertEqual((run["early_ok"], run["other_open"]), (True, 14), mode)        # the LAST judgement was of another board
            self.assertTrue(run["gate_detail"]["ok"], mode)                                 # the published board has its own verdict
            self.assertEqual(run["gate_detail"]["drc"]["after"]["unconnected"], 0, mode)
            self.assertTrue((out / f"{STEM}.kicad_pcb").is_file(), mode)

    def test_module_entry_point(self):
        done = subprocess.run([sys.executable, "-m", "pcbx", "--version"], cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(done.returncode, 0)
        self.assertRegex(done.stdout.strip(), r"^pcbx \d+\.\d+")
        done = subprocess.run([sys.executable, "-m", "pcbx", "route", str(self.tmp / "none.kicad_pro")], cwd=ROOT,
                              capture_output=True, text=True)
        self.assertEqual(done.returncode, 2)
        self.assertNotIn("Traceback", done.stderr)


class WithTheCheckersGate(unittest.TestCase):
    """The same path with the CHECKER's gate as the judge (skipped in a build that has none)."""

    def setUp(self):
        checker = gate._checker()
        if checker is None or not callable(getattr(checker, "gate", None)):
            self.skipTest("pcbx.checker.gate is not in this build")
        self.tmp = TMP / f"test_cli_{uuid.uuid4().hex[:8]}"
        self.tmp.mkdir(parents=True)
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def call(self, stage, source, out):
        shutil.copytree(source, self.tmp / "proj")
        err = io.StringIO()
        with mock.patch.dict(cli.STAGES, {"route": f"{__name__}:{stage.__name__}"}), redirect_stdout(io.StringIO()), \
                redirect_stderr(err):
            code = cli.main(["route", str(self.tmp / "proj" / f"{STEM}.kicad_pro"), "--out", str(out), "--no-images"])
        return code, err.getvalue(), json.loads((out / "run.json").read_text(encoding="utf-8"))

    def test_a_good_result_passes_and_is_published(self):
        code, stderr, run = self.call(stage_routes_everything, STRIPPED, self.tmp / "out")
        self.assertEqual(code, 0, stderr)
        self.assertEqual(run["gate"], {"ok": True, "breaks": []})
        self.assertEqual(run["gate_detail"]["by"], "pcbx.checker.gate")
        self.assertEqual((run["connections_open"], run["nets_open"]), (0, []))
        self.assertTrue((self.tmp / "out" / f"{STEM}.kicad_pcb").is_file())

    def test_a_result_that_opens_nets_is_refused(self):
        code, stderr, run = self.call(stage_strips_the_board, ROUTED, self.tmp / "out")
        self.assertEqual(code, 3, stderr)
        self.assertFalse(run["gate"]["ok"])
        self.assertIn("HR-OUT-02", {entry["rule"] for entry in run["gate"]["breaks"]})
        self.assertFalse((self.tmp / "out" / f"{STEM}.kicad_pcb").exists())
        self.assertTrue((self.tmp / "out" / "refused" / f"{STEM}.kicad_pcb").is_file())


class WhatTheRunPromisedReachesTheJudge(unittest.TestCase):
    """Owner's rulings D-190 / D-194 (task B-317): pcbx.gate.judge hands the ground planes the run promised to the
    CHECKER's gate, {"plane_layers": [...], "frees": False}. Counted with a stand-in checker - no KiCad run."""

    def setUp(self):
        self.tmp = TMP / f"test_cli_{uuid.uuid4().hex[:8]}"
        self.tmp.mkdir(parents=True)
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.board = STRIPPED / f"{STEM}.kicad_pcb"

    def judge_with(self, takes_planes: bool, **arguments):
        import types
        seen = []

        def filled(board, work_dir=None, **_more):
            return {"errors_by_type": {}, "unconnected": 0, "unconnected_by_net": {}, "filled_board": str(board), "report": ""}

        if takes_planes:
            def stand_in(before_board, after_board, classes=None, currents=None, new_items=None, moved_parts=(), profile=None,
                         declared_regions=(), before_drc=None, after_drc=None, planes="nothing handed in"):
                seen.append(planes)
                return {"ok": True, "breaks": []}
        else:
            def stand_in(before_board, after_board, classes=None, currents=None, new_items=None, moved_parts=(), profile=None,
                         declared_regions=(), before_drc=None, after_drc=None):
                seen.append("a gate without the argument")
                return {"ok": True, "breaks": []}
        checker = types.SimpleNamespace(drc=types.SimpleNamespace(run=filled), gate=stand_in, regress=None)
        with mock.patch.object(gate, "_checker", lambda: checker), mock.patch.dict(gate._before_cache, {}, clear=True):
            verdict = gate.judge(self.board, self.board, work_dir=self.tmp / f"gate_{len(list(self.tmp.iterdir()))}", **arguments)
        return verdict, seen

    def test_the_promise_is_handed_in_as_it_was_made_and_never_frees(self):
        verdict, seen = self.judge_with(True, planes={"plane_layers": ["In1.Cu", "In6.Cu"], "frees": False})
        self.assertEqual(seen, [{"plane_layers": ["In1.Cu", "In6.Cu"], "frees": False}])
        self.assertEqual(verdict["planes_handed_in"], {"plane_layers": ["In1.Cu", "In6.Cu"], "frees": False})
        self.assertEqual((verdict["ok"], verdict["kind"]), (True, "gate"))
        verdict, seen = self.judge_with(True, planes={"plane_layers": []})         # a run that promises nothing says so:
        self.assertEqual(seen, [{"plane_layers": [], "frees": False}])               # the judge does not measure a set of its own
        self.assertEqual(verdict["planes_handed_in"], {"plane_layers": [], "frees": False})

    def test_a_call_without_a_promise_hands_in_nothing(self):
        verdict, seen = self.judge_with(True)
        self.assertEqual(seen, ["nothing handed in"])
        self.assertIsNone(verdict["planes_handed_in"])

    def test_a_gate_that_does_not_take_planes_is_asked_as_before(self):
        verdict, seen = self.judge_with(False, planes={"plane_layers": ["B.Cu"], "frees": False})
        self.assertEqual(seen, ["a gate without the argument"])
        self.assertIsNone(verdict["planes_handed_in"])                               # the verdict says that nothing was held


class Pictures(unittest.TestCase):
    def test_board_image_of_the_h743_all_copper_layers_under_20_s(self):
        from PIL import Image
        from pcbx.board import Board
        TMP.mkdir(parents=True, exist_ok=True)
        png = TMP / f"test_image_{uuid.uuid4().hex[:8]}.png"
        self.addCleanup(lambda: png.unlink(missing_ok=True))
        started = time.time()
        report.board_image(ROOT / "boards" / "h743_fc" / "H743_FC.kicad_pcb", png)
        seconds = time.time() - started
        self.assertLess(seconds, 20.0)
        with Image.open(png) as image:
            self.assertEqual(image.format, "PNG")
            width, height = image.size
            self.assertGreater(width, 2000)
            colours = {colour for _count, colour in image.convert("RGB").getcolors(maxcolors=1 << 24)}
        board = Board.load(ROOT / "boards" / "h743_fc" / "H743_FC.kicad_pcb")
        self.assertEqual(len(board.copper_layers), 8)
        for layer in board.copper_layers:                    # every layer has its panel: its colour is in the picture
            self.assertIn(report.LAYER_COLOURS[layer], colours, layer)

    def test_board_image_layers_and_highlight(self):
        from PIL import Image
        TMP.mkdir(parents=True, exist_ok=True)
        png = TMP / f"test_image_{uuid.uuid4().hex[:8]}.png"
        self.addCleanup(lambda: png.unlink(missing_ok=True))
        board_path = ROUTED / f"{STEM}.kicad_pcb"
        report.board_image(board_path, png, layers=["F.Cu"])
        with Image.open(png) as image:
            plain = {colour for _count, colour in image.convert("RGB").getcolors(maxcolors=1 << 24)}
        self.assertNotIn(report.LAYER_COLOURS["B.Cu"], plain)
        self.assertNotIn(report.HIGHLIGHT, plain)
        report.board_image(board_path, png, layers=["F.Cu"], highlight=["GND"])
        with Image.open(png) as image:
            marked = {colour for _count, colour in image.convert("RGB").getcolors(maxcolors=1 << 24)}
        self.assertIn(report.HIGHLIGHT, marked)
        with self.assertRaises(ValueError):
            report.board_image(board_path, png, layers=["In9.Cu"])


if __name__ == "__main__":
    unittest.main()
