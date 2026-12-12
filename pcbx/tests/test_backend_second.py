"""Tests of pcbx.route.backends._second (BUILDER-B, task B-352; behind the switch L-702): a second router's whole run
beside the own router's, and which of the two boards is the result.

    python -m unittest pcbx.tests.test_backend_second            (PCBX_QUICK=1 leaves out the runs through the stage)

Without KiCad: which board is the better one, the time that holds a second run, when the switch is asked, every way
the OWN board stays (and that nothing of the run is touched then), what becomes of the run when the second board is
kept, and the command of the second run - with stand-ins for the run, the boards and the child's folder.
With KiCad (class TheStageAsksForIt): `pcbx route` on boards of bench/boards with the switch on and the second run
replaced by a folder made beforehand - the stage's own call, this run's real judge, what is published.
"""
import contextlib
import csv
import io
import json
import os
import shutil
import sys
import unittest
import uuid
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from pcbx.route.backends import _common, _second

ROOT = Path(__file__).resolve().parents[2]
TMP = ROOT / "tmp" / "builder-b" / f"test_backend_second_{uuid.uuid4().hex[:8]}"
QUICK = os.environ.get("PCBX_QUICK") == "1"
TWO = ["F.Cu", "B.Cu"]
OWN_ROWS = [{"net": "A", "class": "slow_digital", "gap_mm": 1.0, "end_a": "R1.1", "end_b": "R2.1", "layer_a": "F.Cu",
             "layer_b": "F.Cu", "blocker_class": "short_of_room", "blocker": "no path", "fix_1": "x", "fix_1_cost": 1,
             "fix_2": "y", "fix_2_cost": 2, "tries": 1},
            {"net": "B", "class": "slow_digital", "gap_mm": 2.0, "end_a": "R3.1", "end_b": "R4.1", "layer_a": "F.Cu",
             "layer_b": "B.Cu", "blocker_class": "short_of_room", "blocker": "no path", "fix_1": "x", "fix_1_cost": 1,
             "fix_2": "y", "fix_2_cost": 2, "tries": 2}]
SECOND_ROWS = [{"net": "C", "class": "analog", "gap_mm": "3.5", "end_a": "U1.2", "end_b": "C4.1", "layer_a": "B.Cu",
                "layer_b": "B.Cu", "blocker_class": "end_boxed_in", "blocker": "no path: left open by the backend freerouting",
                "fix_1": "p", "fix_1_cost": "1", "fix_2": "q", "fix_2_cost": "2", "tries": "1"}]
SECOND_DEVIATIONS = [{"time": "t", "stage": "route", "net_or_part": "C", "kind": "other", "item": "", "other": "", "value": "",
                      "limit": "", "reason": "left open by the backend", "recovery_step": ""}]
SUMMARY = {"critical_nets": 2, "locked": 11, "settle_rounds": 3, "taken_off": [], "mended": [], "declared_regions": ["VCC @ In2.Cu"],
           "ground_planes": {"relied": [], "promised": []}, "returned_unchanged": False, "returned_checkpoint": False,
           "checkpoint": {"judgement": 1, "items": 11}, "zones_judged": {}, "grid_step_mm": 0.05,
           "backend_result": {"ok": True, "backend": "freerouting"},
           # C-611: what the child's last stage said of the pads the input brought starved (C-609's via for a piece of
           # pour that hangs on one pad) - the row's own run.json shows the same rows where the child's board is kept
           "spokes_of_the_input": [{"pad": "J5.8", "net": "GND", "layer": "B.Cu", "vias": 1, "at": [[101.6, 77.47]]}]}


def tearDownModule():
    shutil.rmtree(TMP, ignore_errors=True)


@contextlib.contextmanager
def the_switch_off():
    """L-702 (`_second.SWITCH`) OFF for a piece of a test, WHATEVER THE TREE HAS KEPT (B-378).
    Taking an id out of PCBX_TRY alone leaves a KEPT id on, and L-702 stands in `kept` of knowledge/improvements.yaml
    since 2026-12-06 14:43: the tests that said 'off' that way saw the switch on.
    So: PCBX_TRY without it, AND pcbx.improve reads a scratch copy of the improvements file in force whose `kept`
    does not name it (PCBX_IMPROVEMENTS_FILE, the module's own door for tests; a child process inherits it). Both
    are as they were afterwards. As pcbx/tests/test_route_exact_mask.py does it for L-726 (B-360)."""
    import yaml
    from pcbx import improve
    switch = _second.SWITCH
    had_try, had_file = os.environ.get(improve.ENV_TRY), os.environ.get(improve.ENV_FILE)
    source = Path(had_file) if had_file else improve.FILE
    raw = (yaml.safe_load(source.read_text(encoding="utf-8")) or {}) if source.is_file() else {}
    raw["kept"] = [name for name in raw.get("kept") or [] if str(name) != switch]
    scratch = TMP / f"improvements_without_the_switch_{uuid.uuid4().hex[:8]}.yaml"
    scratch.parent.mkdir(parents=True, exist_ok=True)
    scratch.write_text(yaml.safe_dump(raw), encoding="utf-8")
    still = [name.strip() for name in (had_try or "").split(",") if name.strip() and name.strip() != switch]
    os.environ[improve.ENV_FILE] = str(scratch)
    if still:
        os.environ[improve.ENV_TRY] = ",".join(still)
    else:
        os.environ.pop(improve.ENV_TRY, None)
    try:
        yield
    finally:
        for name, value in ((improve.ENV_TRY, had_try), (improve.ENV_FILE, had_file)):
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value
        try:
            scratch.unlink()
        except OSError:
            pass


class Report:
    def __init__(self):
        self.said = []

    def heading(self, text, level=2):
        self.said.append(("heading", text))

    def table(self, head, rows):
        self.said.append(("table", list(rows)))

    def text(self, text):
        self.said.append(("text", text))


class StandInRun:
    """What pcbx.route.backends._second uses of pcbx.run.Run (class TheStandInIsTheRun holds the two together)."""

    def __init__(self, left=1000.0, verdict=None, taken=100.0):
        self.folder = TMP / f"run_{uuid.uuid4().hex[:6]}"
        self.taken = taken
        self.options = {"seed": 3, "profile": "jlcpcb", "time_limit": 1800.0}
        self.project = SimpleNamespace(pro_path=self.folder / "in" / "b.kicad_pro", pcb_path=self.folder / "in" / "b.kicad_pcb")
        self.open_nets = [dict(row) for row in OWN_ROWS]
        self.deviations = [{"time": "t0", "stage": "route", "net_or_part": "A", "kind": "other", "item": "", "other": "",
                            "value": "", "limit": "", "reason": "laid, refused by the judge, taken off again", "recovery_step": ""}]
        self.facts, self.logged, self.judged, self.connected = {}, [], [], None
        self.rows_for_open = "the stage's own"
        self.report = Report()
        self.left = left
        self.verdict = verdict if verdict is not None else {"ok": True, "breaks": []}

    def time_left(self):
        return self.left

    def seconds(self):
        return self.taken

    def log(self, text):
        self.logged.append(text)

    def fact(self, **facts):
        self.facts.update(facts)

    def scratch(self, name):
        path = self.folder / "work" / "pcbx_out" / name
        path.mkdir(parents=True, exist_ok=True)
        return path

    def closed_net(self, net, end_a=None, end_b=None):
        self.open_nets = [row for row in self.open_nets if row["net"] != net]

    def connections(self, total, open_count, nets_open=()):
        self.connected = (total, open_count, list(nets_open))

    def deviation(self, stage, net_or_part, kind, item="", other="", value="", limit="", reason="", recovery_step=""):
        row = {"time": "now", "stage": stage, "net_or_part": net_or_part, "kind": kind, "item": item, "other": other,
               "value": value, "limit": limit, "reason": reason, "recovery_step": recovery_step}
        self.deviations.append(row)
        return row

    def judge(self, board_path, **arguments):
        self.judged.append((Path(board_path), arguments))
        return self.verdict

    def untouched(self) -> bool:
        return (self.open_nets == OWN_ROWS and len(self.deviations) == 1 and self.deviations[0]["time"] == "t0"
                and self.connected is None and self.rows_for_open == "the stage's own" and not self.report.said)


def child(exit_code=0, gate_ok=True, result="b.kicad_pcb", record=True, outcome=None):
    """A stand-in for the second run: it leaves the folder a finished `pcbx route` leaves. -> (start, calls)"""
    calls = []

    def start(run, out, limit_s):
        calls.append((out, limit_s))
        out.mkdir(parents=True, exist_ok=True)
        if record:
            (out / "b.kicad_pcb").write_text("(kicad_pcb the second board)", encoding="utf-8")
            data = dict(SUMMARY, schema=1, command="route", exit_code=exit_code, result=result, connections_total=40,
                        connections_open=1, nets_open=["C"], gate={"ok": gate_ok, "breaks": []} if gate_ok is not None else "drc only",
                        new_items={"tracks": ["t1", "t2"], "vias": ["v1"], "zones": ["z1"]})
            (out / "run.json").write_text(json.dumps(data), encoding="utf-8")
            for name, rows in (("open_nets.csv", SECOND_ROWS), ("deviations.csv", SECOND_DEVIATIONS)):
                with open(out / name, "w", newline="", encoding="utf-8") as handle:
                    writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
                    writer.writeheader()
                    writer.writerows(rows)
        return outcome or {"exit_code": exit_code, "seconds": 12.0, "timed_out": False, "started": True, "error": ""}

    return start, calls


def board(vias: int, layers=None):
    return SimpleNamespace(copper_layers=list(layers or TWO), vias=[object()] * vias)


def ask(run, own_vias=10, own_open=2, second=(1, 10), start=None, switch=True, layers=None, judgement_s=10.0, rows_for=None):
    """opinion() with the switch as given and the second board counted as `second` = (open, vias)."""
    start = start or child()[0]
    loaded = board(second[1])
    with mock.patch("pcbx.improve.on", return_value=switch) as asked, mock.patch("pcbx.board.Board.load", return_value=loaded):
        kept = _second.opinion(run, board(own_vias, layers), own_open, {"nets": "classes"}, {"nets": "currents"}, "jlcpcb",
                               {"plane_layers": [], "frees": False}, judgement_s=judgement_s, rows_for=rows_for, start=start,
                               count=lambda _board: {"open": second[0], "vias": second[1]})
    return kept, asked, loaded


class WhichBoardIsBetter(unittest.TestCase):
    def test_fewer_open_connections_or_as_many_and_fewer_vias(self):
        own = {"open": 6, "vias": 82}
        self.assertTrue(_second.better(own, {"open": 0, "vias": 44}))
        self.assertTrue(_second.better(own, {"open": 5, "vias": 200}))        # connections come before vias
        self.assertTrue(_second.better(own, {"open": 6, "vias": 81}))
        self.assertFalse(_second.better(own, {"open": 6, "vias": 82}))        # the same counts: the own board stays
        self.assertFalse(_second.better(own, {"open": 6, "vias": 90}))
        self.assertFalse(_second.better(own, {"open": 7, "vias": 0}))         # one more open is never bought with vias


class TheTimeThatHoldsASecondRun(unittest.TestCase):
    def test_what_is_left_less_what_this_run_keeps_for_its_own_end(self):
        kept = _second.KEEP_BACK_S + _second.GRACE_S
        self.assertEqual(_second.room(1000.0, 20.0), 1000.0 - kept - _second.JUDGEMENTS_KEPT * 20.0)
        self.assertEqual(_second.room(None, 20.0), _second.SECOND_DEFAULT_S)   # no --time-limit: its own bound
        need = _second.MIN_SECOND_S + kept + _second.JUDGEMENTS_KEPT * 20.0
        self.assertEqual(_second.room(need, 20.0), _second.MIN_SECOND_S)
        self.assertIsNone(_second.room(need - 0.5, 20.0))                      # not enough for a second run
        self.assertIsNone(_second.room(-5.0, 20.0))

    def test_at_least_half_the_seconds_the_own_run_has_taken(self):
        kept = _second.KEEP_BACK_S + _second.GRACE_S + _second.JUDGEMENTS_KEPT * 86.0
        # K-504's automation.route: 2844 s of 3600 s taken, a judgement of 86 s - no second run in the 494 s that are free
        self.assertIsNone(_second.room(3600.0 - 2844.0, 86.0, elapsed_s=2844.0))
        self.assertEqual(3600.0 - 2844.0 - kept, 494.0)
        # multichannel_mixer.route: 220 s of 1800 s taken - a second run of 1450 s
        self.assertEqual(_second.room(1800.0 - 220.0, 20.0, elapsed_s=220.0), 1450.0)
        self.assertEqual(_second.room(1000.0, 0.0, elapsed_s=2.0 * 910.0), 910.0)          # exactly half: started
        self.assertIsNone(_second.room(1000.0, 0.0, elapsed_s=2.0 * 910.0 + 1.0))
        self.assertEqual(_second.room(None, 0.0, elapsed_s=1.0e6), _second.SECOND_DEFAULT_S)   # no limit: nothing to weigh


class WhenTheSwitchIsAsked(unittest.TestCase):
    def test_not_on_a_board_that_has_not_two_copper_layers(self):
        for layers in (["F.Cu", "In1.Cu", "In2.Cu", "B.Cu"], ["F.Cu"], ["F.Cu", "In1.Cu", "In2.Cu", "In3.Cu", "In4.Cu", "B.Cu"]):
            run = StandInRun()
            start, calls = child()
            kept, asked, _loaded = ask(run, start=start, layers=layers)
            self.assertIsNone(kept)
            asked.assert_not_called()                                          # such a run never names the switch
            self.assertEqual((calls, run.logged, run.facts), ([], [], {}))
            self.assertTrue(run.untouched())

    def test_asked_once_on_two_layers_and_nothing_happens_while_it_is_off(self):
        run = StandInRun()
        start, calls = child()
        kept, asked, _loaded = ask(run, start=start, switch=False)
        self.assertIsNone(kept)
        asked.assert_called_once_with("L-702")
        self.assertEqual((calls, run.logged, run.facts), ([], [], {}))
        self.assertTrue(run.untouched())


class TheOwnBoardStays(unittest.TestCase):
    def stays(self, run, kept, word: str, started: int, calls: list, judged: int = 0):
        self.assertIsNone(kept)
        self.assertTrue(run.untouched(), "nothing of the run is touched")
        self.assertEqual(len(calls), started)
        self.assertEqual(len(run.judged), judged)
        self.assertEqual(len(run.logged), 2 if started else 1, run.logged)
        self.assertIn(word, run.logged[-1])
        if started:
            self.assertIn("the own router's board stays the result", run.logged[-1])
            self.assertEqual(run.facts["second_router"]["kept"], "own")
            self.assertIn(word, run.facts["second_router"]["why"])

    def test_with_more_open_connections_or_as_many_and_no_fewer_vias(self):
        for second in ((3, 0), (2, 10), (2, 11)):
            run = StandInRun()
            start, calls = child()
            kept, _asked, _loaded = ask(run, own_open=2, own_vias=10, second=second, start=start)
            self.stays(run, kept, "not fewer open", 1, calls)
            self.assertEqual(run.facts["second_router"]["second"], {"open": second[0], "vias": second[1]})

    def test_when_the_second_run_published_no_board_its_own_gate_passed(self):
        for made in (dict(exit_code=3), dict(gate_ok=False), dict(result=None), dict(gate_ok=None), dict(exit_code=4)):
            run = StandInRun()
            start, calls = child(**made)
            kept, _asked, _loaded = ask(run, second=(0, 0), start=start)
            self.stays(run, kept, "published no board its own gate passed", 1, calls)
        run = StandInRun()
        start, calls = child(record=False)
        kept, _asked, _loaded = ask(run, second=(0, 0), start=start)
        self.stays(run, kept, "left no run.json", 1, calls)

    def test_when_the_second_runs_record_names_no_count(self):
        run = StandInRun()
        start, calls = child()

        def without_count(a_run, out, limit_s):
            outcome = start(a_run, out, limit_s)
            record = json.loads((out / "run.json").read_text(encoding="utf-8"))
            del record["connections_total"]
            (out / "run.json").write_text(json.dumps(record), encoding="utf-8")
            return outcome

        kept, _asked, _loaded = ask(run, second=(0, 0), start=without_count)
        self.stays(run, kept, "names no count of the connections", 1, calls)       # ... and the judge is not asked for it

    def test_when_the_second_run_was_ended_at_its_limit_or_never_started(self):
        for outcome, word in (({"exit_code": None, "seconds": 900.0, "timed_out": True, "started": True, "error": ""}, "ended at its limit"),
                              ({"exit_code": None, "seconds": 0.0, "timed_out": False, "started": False, "error": "OSError: no"},
                               "could not be started")):
            run = StandInRun()
            start, calls = child(outcome=outcome)             # even with a whole folder left behind: it is not read
            kept, _asked, _loaded = ask(run, second=(0, 0), start=start)
            self.stays(run, kept, word, 1, calls)

    def test_when_this_runs_judge_refuses_the_second_board(self):
        refusal = {"ok": False, "breaks": [{"rule": "HR-SI-01", "detail": "2 fast net(s) laid on a layer without a plane beside it"}]}
        run = StandInRun(verdict=refusal)
        start, calls = child()
        kept, _asked, _loaded = ask(run, second=(0, 0), start=start)
        self.stays(run, kept, "this run's judge refuses its board (HR-SI-01", 1, calls, judged=1)

    def test_when_the_rows_time_does_not_hold_a_second_run(self):
        run = StandInRun(left=_second.MIN_SECOND_S + _second.KEEP_BACK_S + _second.GRACE_S + 19.0)
        start, calls = child()
        kept, _asked, _loaded = ask(run, second=(0, 0), start=start, judgement_s=10.0)
        self.stays(run, kept, "not asked", 0, calls)
        self.assertIn("of the time limit are left", run.logged[0])
        self.assertEqual(run.facts, {})

    def test_when_the_own_run_took_more_than_twice_what_is_left(self):
        run = StandInRun(left=756.0, taken=2844.0)
        start, calls = child()
        kept, _asked, _loaded = ask(run, second=(0, 0), start=start, judgement_s=86.0)
        self.stays(run, kept, "not asked", 0, calls)
        self.assertIn("half the 2844 s this run has taken", run.logged[0])

    def test_when_there_is_nothing_to_win(self):
        run = StandInRun()
        start, calls = child()
        kept, _asked, _loaded = ask(run, own_open=0, own_vias=0, second=(0, 0), start=start)
        self.stays(run, kept, "no open connection and no via", 0, calls)

    def test_when_anything_in_here_fails(self):
        run = StandInRun()

        def start(_run, _out, _limit):
            raise RuntimeError("the program is not there")

        kept, _asked, _loaded = ask(run, second=(0, 0), start=start)
        self.assertIsNone(kept)
        self.assertTrue(run.untouched())
        self.assertIn("RuntimeError: the program is not there - the own router's board stays the result", run.logged[-1])


class TheSecondBoardIsKept(unittest.TestCase):
    def test_with_fewer_open_connections_and_with_as_many_and_fewer_vias(self):
        for second in ((1, 44), (2, 9), (0, 300)):
            run = StandInRun()
            start, calls = child()
            named = []
            kept, _asked, loaded = ask(run, own_open=2, own_vias=10, second=second, start=start,
                                       rows_for=lambda a_board, nets: named.append((a_board, list(nets))))
            out = run.folder / "work" / "pcbx_out" / "second"
            self.assertEqual(kept["board"], out / "b.kicad_pcb")
            self.assertEqual(kept["new_items"], {"tracks": ["t1", "t2"], "vias": ["v1"], "zones": ["z1"]})   # what the child declared
            self.assertEqual(kept["declared"], ["VCC @ In2.Cu"])
            # this run's judge was asked ONCE, about that very file, with what the child declared and what the stage
            # hands its judge - in a scratch folder of its own
            self.assertEqual(len(run.judged), 1)
            path, arguments = run.judged[0]
            self.assertEqual(path, out / "b.kicad_pcb")
            self.assertEqual(arguments, {"new_items": kept["new_items"], "moved_parts": (), "classes": {"nets": "classes"},
                                         "currents": {"nets": "currents"}, "declared_regions": ["VCC @ In2.Cu"],
                                         "profile": "jlcpcb", "planes": {"plane_layers": [], "frees": False}, "work": "gate_second"})
            # the run's open connections, their count, its deviations and its facts are the second run's
            self.assertEqual(run.open_nets, SECOND_ROWS)
            self.assertEqual(run.connected, (40, second[0], ["C"]))
            self.assertEqual(run.deviations[0], SECOND_DEVIATIONS[0])
            self.assertEqual(len(run.deviations), 2)
            last = run.deviations[-1]
            self.assertEqual((last["kind"], last["item"]), ("other", "the second router's board is the result"))
            self.assertEqual((last["value"], last["limit"]), (f"{second[0]} open, {second[1]} vias", "2 open, 10 vias"))
            fact = run.facts["second_router"]
            self.assertEqual((fact["kept"], fact["own"], fact["second"], fact["backend"], fact["own_deviations"]),
                             ("second", {"open": 2, "vias": 10}, {"open": second[0], "vias": second[1]}, "freerouting", 1))
            for key, value in SUMMARY.items():
                self.assertEqual(run.facts[key], value, key)
                self.assertEqual(kept["summary"][key], value, key)
            self.assertEqual(kept["summary"]["second_router"], fact)
            # an open net KiCad names and no row has is written from the SECOND board
            run.rows_for_open(["D"])
            self.assertEqual(named, [(loaded, ["D"])])
            self.assertEqual([kind for kind, _said in run.report.said], ["heading", "table", "text"])
            self.assertIn("its board is the result", run.logged[-1])
            self.assertEqual(len(calls), 1)

    def test_a_section_of_the_report_that_cannot_be_written_does_not_cost_the_board(self):
        run = StandInRun()
        run.report = object()                                 # nothing of a report: every call on it fails
        kept, _asked, _loaded = ask(run, own_open=2, own_vias=10, second=(0, 3))
        self.assertEqual(kept["board"].name, "b.kicad_pcb")
        self.assertEqual(run.open_nets, SECOND_ROWS)
        self.assertEqual(run.facts["second_router"]["kept"], "second")
        self.assertIn("the report's section was not written", run.logged[-2])
        self.assertIn("its board is the result", run.logged[-1])

    def test_the_second_run_gets_the_time_that_is_left_less_what_this_run_keeps(self):
        run = StandInRun(left=1500.0)
        start, calls = child()
        ask(run, second=(0, 0), start=start, judgement_s=18.0)
        out, limit = calls[0]
        self.assertEqual(out, run.folder / "work" / "pcbx_out" / "second")
        self.assertEqual(limit, 1500.0 - _second.KEEP_BACK_S - _second.GRACE_S - _second.JUDGEMENTS_KEPT * 18.0)
        self.assertEqual(run.facts["second_router"]["limit_s"], round(limit, 1))


class TheSecondRunsCommand(unittest.TestCase):
    def test_the_stage_again_with_best_on_the_runs_input_and_ended_after_its_limit(self):
        run = StandInRun()
        run.project.pro_path.parent.mkdir(parents=True, exist_ok=True)
        run.project.pro_path.write_text("{}", encoding="utf-8")
        out = run.scratch("second")
        seen = {}

        def program(command, cwd, env, output_path, limit_s):
            seen.update(command=[str(part) for part in command], cwd=Path(cwd), env=dict(env), output=Path(output_path), limit=limit_s)
            return {"exit_code": 1, "seconds": 3.0, "timed_out": False, "started": True, "error": ""}

        had = os.environ.get("PCBX_TRY")
        os.environ["PCBX_TRY"] = "L-702,L-742"
        try:
            with mock.patch.object(_common, "run_program", program):
                outcome = _second._start_child(run, out, 700.4)
        finally:
            if had is None:
                os.environ.pop("PCBX_TRY", None)
            else:
                os.environ["PCBX_TRY"] = had
        self.assertEqual(outcome["exit_code"], 1)
        self.assertEqual(seen["command"], [sys.executable, "-m", "pcbx", "route", str(run.project.pro_path), "--out", str(out),
                                           "--backend", "best", "--time-limit", "700", "--seed", "3", "--profile", "jlcpcb",
                                           "--no-images"])
        self.assertEqual(seen["limit"], 700.4 + _second.GRACE_S)              # ended with what it started, a minute later
        self.assertEqual(seen["output"], out.parent / "second.out.txt")
        self.assertEqual(seen["cwd"], ROOT)
        self.assertEqual(seen["env"]["PCBX_TRY"], "L-702,L-742")              # the child has this process's switches
        self.assertTrue(seen["env"]["PYTHONPATH"].startswith(str(ROOT)))

    def test_a_board_without_a_project_file_is_named_by_its_board(self):
        run = StandInRun()
        seen = {}
        with mock.patch.object(_common, "run_program", lambda command, *rest: seen.update(command=list(command)) or {}):
            _second._start_child(run, run.scratch("second"), 300.0)
        self.assertEqual(seen["command"][4], str(run.project.pcb_path))


class TheStandInIsTheRun(unittest.TestCase):
    def test_everything_the_stand_in_has_the_run_has(self):
        from pcbx.run import DEVIATION_COLUMNS, DEVIATION_KINDS, OPEN_COLUMNS, Run
        real = Run("route", SimpleNamespace(name="b"), TMP / "frame", {})
        for name in ("time_left", "seconds", "log", "fact", "scratch", "closed_net", "connections", "deviation", "judge",
                     "candidate"):
            self.assertTrue(callable(getattr(real, name)), name)
        self.assertEqual((real.open_nets, real.deviations, real.rows_for_open), ([], [], None))
        self.assertTrue(hasattr(real, "report") and hasattr(real, "options") and hasattr(real, "project"))
        self.assertEqual(tuple(_second.OPEN_COLUMNS), tuple(OPEN_COLUMNS))
        self.assertEqual(tuple(SECOND_DEVIATIONS[0]), tuple(DEVIATION_COLUMNS))
        self.assertIn("other", DEVIATION_KINDS)
        import inspect
        self.assertIn("work", inspect.signature(Run.judge).parameters)          # a judgement in a scratch folder of its own
        from pcbx.report import Report as RealReport
        for name in ("heading", "table", "text"):
            self.assertTrue(callable(getattr(RealReport, name)), name)


def run_command(argv):
    from pcbx import cli
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        try:
            code = cli.main([str(a) for a in argv])
        except SystemExit as leave:
            code = leave.code
    return code, out.getvalue(), err.getvalue()


def source_of(name: str) -> Path:
    return sorted((ROOT / "bench" / "boards" / name / "route").glob("*.kicad_pcb"))[0]


class TheStageAsksForIt(unittest.TestCase):
    """With KiCad: `pcbx route` itself. The second run is a folder made beforehand (a finished run of the same input),
    so no external router is needed; the judge is this run's real one."""

    @classmethod
    def setUpClass(cls):
        cls.had = os.environ.get("PCBX_TRY")
        # B-378: L-702 is KEPT since 2026-12-06 14:43 - 'PCBX_TRY without the id' is not 'off' any more (the run made
        # before started a second run of its own, and the 'off' test saw one). For the whole class pcbx.improve reads a
        # file that does not keep the switch: OFF is off, ON is PCBX_TRY as `route` sets it
        off = contextlib.ExitStack()
        off.enter_context(the_switch_off())
        cls.addClassCleanup(off.close)
        os.environ.pop("PCBX_TRY", None)
        code, out, err = run_command(["route", source_of("synth_unknown_parts"), "--out", TMP / "made_before", "--no-images",
                                      "--time-limit", "600"])
        cls.made = TMP / "made_before"
        cls.record = json.loads((cls.made / "run.json").read_text(encoding="utf-8")) if (cls.made / "run.json").is_file() else {}
        cls.said = (out + err)[-600:]

    @classmethod
    def tearDownClass(cls):
        if cls.had is None:
            os.environ.pop("PCBX_TRY", None)
        else:
            os.environ["PCBX_TRY"] = cls.had

    def route(self, name: str, switch: bool, start=None, counted=None):
        folder = TMP / f"{name}_{uuid.uuid4().hex[:6]}"
        calls = []

        def stand_in(run, out, limit_s):
            calls.append(limit_s)
            shutil.copytree(self.made, out, dirs_exist_ok=True)       # a finished run of the same input, as the child leaves it
            return {"exit_code": 0, "seconds": 1.0, "timed_out": False, "started": True, "error": ""}

        if switch:
            os.environ["PCBX_TRY"] = "L-702"
        try:
            with mock.patch.object(_second, "_start_child", start or stand_in), \
                    mock.patch.object(_second, "counts", counted or _second.counts):
                code, out, err = run_command(["route", source_of(name), "--out", folder, "--no-images", "--time-limit", "600"])
        finally:
            os.environ.pop("PCBX_TRY", None)
        record = json.loads((folder / "run.json").read_text(encoding="utf-8")) if (folder / "run.json").is_file() else {}
        return code, folder, record, calls, (out + err)[-600:]

    def test_off_the_run_is_what_it_was_and_no_second_run_is_started(self):
        self.assertIn(self.record.get("exit_code"), (0, 1), self.said)
        code, folder, record, calls, said = self.route("synth_unknown_parts", switch=False)
        self.assertIn(code, (0, 1), said)
        self.assertEqual(calls, [])
        self.assertNotIn("second_router", record)
        self.assertEqual((folder / "synth_unknown_parts.kicad_pcb").read_bytes(),
                         (self.made / "synth_unknown_parts.kicad_pcb").read_bytes())      # the same board as without the call

    @unittest.skipIf(QUICK, "slow: two more runs through the stage with KiCad")
    def test_on_the_second_board_is_published_when_it_is_the_better_one_and_this_runs_judge_accepts_it(self):
        self.assertIn(self.record.get("exit_code"), (0, 1), self.said)
        own_vias = len(self.record["new_items"]["vias"])
        self.assertGreater(own_vias, 0, "the own router lays vias on this board: there is something to win")
        # the folder made beforehand holds the very board the own router lays: counted with one via fewer it is 'better',
        # and this run's real judge is asked about that real board
        as_it_is = _second.counts

        def fewer(a_board):
            real = as_it_is(a_board)
            return {"open": real["open"], "vias": real["vias"] - 1}

        code, folder, record, calls, said = self.route("synth_unknown_parts", switch=True, counted=fewer)
        self.assertIn(code, (0, 1), said)
        self.assertEqual(len(calls), 1)
        self.assertGreaterEqual(calls[0], _second.MIN_SECOND_S)
        fact = record["second_router"]
        self.assertEqual((fact["kept"], fact["own"]["vias"], fact["second"]["vias"]), ("second", own_vias, own_vias - 1), said)
        self.assertEqual(record["gate"], {"ok": True, "breaks": []})
        self.assertIn("L-702", record["improvements"]["used"])
        self.assertEqual((folder / "synth_unknown_parts.kicad_pcb").read_bytes(),
                         (folder / "work" / "pcbx_out" / "second" / "synth_unknown_parts.kicad_pcb").read_bytes())
        self.assertEqual(record["new_items"], self.record["new_items"])        # what the second run declared
        log = (folder / "log.txt").read_text(encoding="utf-8")
        self.assertIn("second router: its board is the result", log)
        self.assertIn("A second router's board is the result (L-702)", (folder / "report.md").read_text(encoding="utf-8"))
        with open(folder / "deviations.csv", newline="", encoding="utf-8") as handle:
            self.assertIn("the second router's board is the result", [row["item"] for row in csv.DictReader(handle)])

    @unittest.skipIf(QUICK, "slow: one more run through the stage with KiCad")
    def test_on_the_own_board_is_published_when_the_second_is_not_better(self):
        code, folder, record, calls, said = self.route("synth_unknown_parts", switch=True)      # the same board: not better
        self.assertIn(code, (0, 1), said)
        self.assertEqual(len(calls), 1)
        self.assertEqual(record["second_router"]["kept"], "own")
        self.assertIn("not fewer open", record["second_router"]["why"])
        self.assertEqual((folder / "synth_unknown_parts.kicad_pcb").read_bytes(),
                         (self.made / "synth_unknown_parts.kicad_pcb").read_bytes())
        self.assertNotIn("A second router's board is the result", (folder / "report.md").read_text(encoding="utf-8"))

    @unittest.skipIf(QUICK, "slow: one more run through the stage with KiCad")
    def test_a_board_with_six_copper_layers_never_names_the_switch(self):
        # (run.json's `used` is the list of this PROCESS - the runs of the other tests are in it; what THIS run asks
        #  is counted at the switch itself)
        from pcbx import improve
        with mock.patch("pcbx.improve.on", wraps=improve.on) as asked:
            code, folder, record, calls, said = self.route("synth_led_6layer", switch=True)
        self.assertIn(code, (0, 1), said)
        self.assertEqual(calls, [])
        self.assertNotIn("second_router", record)
        self.assertNotIn(mock.call("L-702"), asked.call_args_list)
        with mock.patch("pcbx.improve.on", wraps=improve.on) as asked:          # ... and a board with two layers does
            self.route("synth_led_2layer", switch=False)
        self.assertEqual(asked.call_args_list.count(mock.call("L-702")), 1)


if __name__ == "__main__":
    unittest.main()
