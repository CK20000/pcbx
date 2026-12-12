"""
Tests of bench/external_routers.py (CHECKER-B, task K-300): the external routers alone on the route rows.

The backends here are stand-ins in a scratch tree (a tiny `pcbx.route.backends` with the contract of INTERFACES 7);
the frozen judge is replaced by a stub that writes a score file - no KiCad, no router, nothing outside
ES/tmp/checker-b. The real backends are measured by the task itself, not by a test.
"""
from __future__ import annotations

import contextlib
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from bench import external_routers as external                   # noqa: E402
from bench import run_benchmark as runner                         # noqa: E402
from bench.tests.test_runner import Sandbox, fake_score, quiet    # noqa: E402

BACKENDS_INIT = '''
import importlib
NAMES = ["good", "handsout", "refuses", "raises", "sleeps", "missing_program"]
def load(name):
    return importlib.import_module(__name__ + "." + name)
def describe():
    rows = []
    for name in NAMES:
        module = load(name)
        ok, why = module.available()
        rows.append({"name": name, "license": module.LICENSE, "available": ok, "why": why})
    return [{"name": "own", "license": "own", "available": True, "why": ""}] + rows
'''

BACKEND = '''
import json, shutil, time
from pathlib import Path
NAME = "{name}"
LICENSE = "MIT"
VERSION = "1.2.3"
def available():
    return {available}
def run(board_path, out_path, nets, protected, rules, layer_plan, time_limit_s, log_path):
    Path(log_path).write_text("log of {name}", encoding="utf-8")
    seen = dict(nets=nets, protected=protected, rules=rules, layer_plan=layer_plan, time_limit_s=time_limit_s)
    (Path(out_path).parent / "seen.json").write_text(json.dumps(seen), encoding="utf-8")
{body}
'''

BODIES = {
    "good": ("(True, 'good 1.2.3')", """
    shutil.copyfile(board_path, out_path)
    return {"ok": True, "routed_nets": ["/A", "/B", "/C"], "failed_nets": ["/D"], "seconds": 4.2, "seconds_router": 3.0,
            "notes": ["routed 3 of 4 nets"], "stripped_nets": ["/E"], "new_items": {"tracks": ["t"] * 7, "vias": ["v"] * 2},
            "adoption": {"ok": True, "rounds": 1, "stripped_items": 5, "opens": [9, 2], "history": [
                {"round": 0, "breaks": ["HR-OUT-03 no new DRC error: clearance 0 -> 2"], "culprits": ["/E"]}]}}"""),
    "handsout": ("(True, 'hands out its raw board')", """
    shutil.copyfile(board_path, out_path)
    raw = Path(out_path).parent / "work" / "candidate.kicad_pcb"
    raw.parent.mkdir()
    shutil.copyfile(board_path, raw)
    return {"ok": True, "routed_nets": ["/A"], "failed_nets": [], "seconds": 1.0, "notes": [], "raw": str(raw)}"""),
    "refuses": ("(True, 'its gate refuses everything')", """
    return {"ok": False, "routed_nets": [], "failed_nets": ["/A", "/B"], "seconds": 2.0,
            "notes": ["the gate rejected the candidate: HR-SI-08 rail +5V in two pieces"]}"""),
    "raises": ("(True, 'breaks')", """
    raise RuntimeError("the session file has no routes section")"""),
    "sleeps": ("(True, 'never comes back')", """
    time.sleep(120)"""),
    "missing_program": ("(False, 'needs Java 25 or later; java on the PATH is 17')", """
    return {}"""),
}


def fake_engine(folder: Path) -> Path:
    """A folder that looks like a snapshot to `python -c`: pcbx/route/backends with the stand-in backends."""
    package = folder / "pcbx" / "route" / "backends"
    package.mkdir(parents=True)
    (folder / "pcbx" / "__init__.py").write_text("", encoding="utf-8")
    (folder / "pcbx" / "route" / "__init__.py").write_text("", encoding="utf-8")
    # the engine's layer plan (asked once per row): stand-ins that count how often they are asked
    (folder / "pcbx" / "project.py").write_text(
        "class Project:\n    @staticmethod\n    def open(path):\n        return str(path)\n", encoding="utf-8")
    (folder / "pcbx" / "classify.py").write_text("def classify_nets(project):\n    return {'nets': {}}\n", encoding="utf-8")
    (folder / "pcbx" / "layerplan.py").write_text(
        "from pathlib import Path\n"
        "def plan(project, classes):\n"
        "    row = Path(project).parent.parent.name\n"
        "    with open(Path(__file__).with_name('asked_' + row + '.txt'), 'a') as handle:      # one file per row\n"
        "        handle.write('asked\\n')\n"
        "    return {'schema': 1, 'reference_layers': ['In1.Cu'], 'source': 'derived: stand-in'}\n", encoding="utf-8")
    (package / "__init__.py").write_text(BACKENDS_INIT, encoding="utf-8")
    for name, (available, body) in BODIES.items():
        (package / f"{name}.py").write_text(BACKEND.format(name=name, available=available, body=body), encoding="utf-8")
    return folder


class ExternalRouters(unittest.TestCase):
    ROWS = "synth_led_2layer.route,synth_unknown_parts.route"

    def setUp(self):
        self.sandbox = Sandbox()
        self.box = self.sandbox.__enter__()
        self.engine = fake_engine(self.box / "engine")
        self.saved = (runner.engine_state, runner.score_command, runner.GRACE_S)
        self.scored = []

        @contextlib.contextmanager
        def state(bench, name, snapshot=True):
            bench.engine_root = self.engine
            try:
                yield {"snapshot": bool(snapshot), "root": "the stand-in", "files": 9}, {
                    "engine": {"pcbx/x.py": "abc"}, "judge": {}, "knowledge": {}, "judge_inputs": {}}
            finally:
                bench.engine_root = runner.ROOT

        def score_stub(row, board, check, seconds, out, human):
            self.scored.append((row["id"], Path(board).parent.name, seconds, check))
            write = "import sys; open(sys.argv[1], 'w').write(sys.argv[2])"
            return [sys.executable, "-c", write, str(out), json.dumps(fake_score(row["id"], score=42.0, routed=75.0,
                                                                                unconnected=2, drc=1))]

        runner.engine_state, runner.score_command = state, score_stub

    def tearDown(self):
        runner.engine_state, runner.score_command, runner.GRACE_S = self.saved
        self.sandbox.__exit__(None, None, None)

    def run_it(self, backends, **kwargs):
        options = kwargs.pop("options", {"rules": {"backend_options": {"good": {"seed": 3}}}, "layer_plan": None})
        code, text = quiet(external.run, backends, kwargs.pop("rows", self.ROWS), kwargs.pop("budget", 120.0),
                           kwargs.pop("jobs", 2), kwargs.pop("run_id", "external_t"), kwargs.pop("resume", False),
                           True, options)
        return code, text, runner.RUNS / "external_t"

    def test_a_backend_is_called_through_the_contract_with_the_budget_of_the_row(self):
        code, text, run_dir = self.run_it(["good"])
        self.assertEqual(code, 0, text)
        row_dir = run_dir / "good" / "synth_led_2layer.route"
        seen = runner.read_json(row_dir / "out" / "seen.json")
        self.assertEqual(seen, {"nets": None, "protected": [], "rules": {"backend_options": {"good": {"seed": 3}}},
                                "layer_plan": None, "time_limit_s": 120})          # min(600 s of the row, 120 s)
        job = runner.read_json(row_dir / "job.json")
        self.assertTrue(job["board"].endswith("synth_led_2layer.kicad_pcb"))
        self.assertTrue(job["out"].endswith(str(Path("out") / "synth_led_2layer.kicad_pcb")))
        record = runner.read_json(row_dir / "row.json")
        self.assertEqual((record["budget_s"], record["exit_code"], record["board"], record["scored"], record["raw_scored"]),
                         (120, 0, True, True, False))
        result = record["result"]
        self.assertEqual((result["ok"], result["routed_nets"], result["failed_nets"], result["stripped_nets"],
                          result["new_tracks"], result["new_vias"], result["version"], result["license"]),
                         (True, 3, 1, 1, 7, 2, "1.2.3", "MIT"))
        self.assertEqual(result["adoption"], {"ok": True, "rounds": 1, "stripped_items": 5, "opens": [9, 2],
                                              "errors_before": None, "errors_after": None,
                                              "first_breaks": ["HR-OUT-03 no new DRC error: clearance 0 -> 2"]})
        self.assertEqual(sorted(self.scored)[0][:2], ("synth_led_2layer.route", "out"))
        self.assertIsNone(sorted(self.scored)[0][3])                               # no check.json: the script alone
        self.assertFalse((row_dir / "in").exists())
        self.assertEqual((row_dir / "backend.log").read_text(encoding="utf-8"), "log of good")
        self.assertIn("(in work/CHECKER/bench/tests/", (row_dir / "log.txt").read_text(encoding="utf-8"))    # started in the state
        info = runner.read_json(run_dir / "run.json")
        self.assertEqual((info["budget_s"], info["jobs"], info["run_backends"]), (120.0, 2, ["good"]))
        self.assertEqual([entry["name"] for entry in info["backends"]],
                         ["good", "handsout", "refuses", "raises", "sleeps", "missing_program"])     # never "own"
        self.assertTrue((run_dir / "good" / "summary.json").is_file())
        self.assertFalse(runner.LOCK.exists())
        self.assertEqual({call[1] for call in self.sandbox.swarm.named("heartbeat")}, {"CHECKER"})
        self.assertTrue(self.sandbox.swarm.named("heartbeat")[0][2].startswith("external_t: external routers: good"))

    def test_the_budget_is_the_smaller_of_the_row_limit_and_the_common_budget(self):
        self.assertEqual(external.budget_of({"time_limit_s": 600}, 600), 600)
        self.assertEqual(external.budget_of({"time_limit_s": 3600}, 600), 600)
        self.assertEqual(external.budget_of({"time_limit_s": 600}, 900), 600)

    def test_a_backend_that_refuses_raises_or_cannot_run_is_listed_with_its_reason(self):
        code, text, run_dir = self.run_it(["refuses", "raises", "missing_program"], rows="synth_led_2layer.route")
        self.assertEqual(code, 0, text)
        refused = runner.read_json(run_dir / "refuses" / "synth_led_2layer.route" / "row.json")
        # its gate rejected the candidate: nothing is adopted, the adopted board IS the frozen input - and is judged
        self.assertEqual((refused["board"], refused["scored"], refused["result"]["ok"]), (True, True, False))
        self.assertTrue(refused["adopted"].startswith("nothing: the call came back without an adopted result"))
        adopted = run_dir / "refuses" / "synth_led_2layer.route" / "out" / "synth_led_2layer.kicad_pcb"
        self.assertEqual(runner.sha256_of(adopted), runner.Bench().select(rows="synth_led_2layer.route")[0]["input_sha256"])
        self.assertIn("HR-SI-08 rail +5V in two pieces", refused["result"]["notes"][0])
        raised = runner.read_json(run_dir / "raises" / "synth_led_2layer.route" / "row.json")
        self.assertIn("RuntimeError: the session file has no routes section", raised["result"]["error"])
        self.assertEqual((raised["board"], raised["scored"]), (False, False))      # a call that broke adopts nothing
        self.assertFalse((run_dir / "missing_program").exists())          # not available: not run ...
        self.assertIn("NOT available: needs Java 25 or later", text)      # ... and said why
        self.assertIn("NO ADOPTED BOARD", text)
        self.assertEqual([entry[0] for entry in self.scored], ["synth_led_2layer.route"])        # the refused one
        self.assertEqual(quiet(external.run, ["no_such_router"], None, 600.0, 1, "external_u", False, True, {})[0], 2)

    def test_every_backend_gets_the_same_layer_plan_of_the_engine_made_once_per_row(self):
        code, text, run_dir = self.run_it(["good", "handsout"], options={
            "rules": {"backend_options": {"good": {"keep_work": True}}}, "layer_plan": "engine"})
        self.assertEqual(code, 0, text)
        plan = {"schema": 1, "reference_layers": ["In1.Cu"], "source": "derived: stand-in"}
        for name in ("good", "handsout"):
            for row_id in self.ROWS.split(","):
                self.assertEqual(runner.read_json(run_dir / name / row_id / "out" / "seen.json")["layer_plan"], plan)
        stored = runner.read_json(run_dir / "_plans" / "synth_led_2layer.route.json")
        self.assertEqual((stored["ok"], stored["layer_plan"]), (True, plan))
        asked = {path.name[len("asked_"):-len(".txt")]: len(path.read_text(encoding="utf-8").split())
                 for path in (self.engine / "pcbx").glob("asked_*.txt")}
        self.assertEqual(asked, {row_id: 1 for row_id in self.ROWS.split(",")})     # once per row, not once per backend
        (self.engine / "pcbx" / "layerplan.py").write_text("def plan(project, classes):\n    raise ValueError('no stackup')\n",
                                                           encoding="utf-8")
        code, text, run_dir = self.run_it(["good"], rows="synth_unknown_parts.route", run_id="external_v", options={
            "layer_plan": "engine"})                                      # the plan call breaks: said, run without one
        record = runner.read_json(runner.RUNS / "external_v" / "good" / "synth_unknown_parts.route" / "row.json")
        self.assertIn("no layer plan (the engine's plan call failed)", record["layer_plan"])
        self.assertIn("ValueError: no stackup", record["layer_plan"])
        self.assertIsNone(runner.read_json(runner.RUNS / "external_v" / "good" / "synth_unknown_parts.route" / "out" /
                                           "seen.json")["layer_plan"])

    def test_the_raw_board_is_judged_too_when_the_backend_hands_it_out(self):
        code, text, run_dir = self.run_it(["handsout"], rows="synth_led_2layer.route")
        self.assertEqual(code, 0, text)
        row_dir = run_dir / "handsout" / "synth_led_2layer.route"
        record = runner.read_json(row_dir / "row.json")
        self.assertEqual((record["scored"], record["raw_scored"]), (True, True))
        self.assertEqual(sorted(entry[1] for entry in self.scored), ["out", "raw"])
        self.assertTrue((row_dir / "raw" / "synth_led_2layer.kicad_pcb").is_file())
        self.assertFalse((row_dir / "out" / "work").exists())             # the backend's scratch beside the result goes

    def test_a_backend_that_does_not_come_back_is_ended_and_the_run_can_be_resumed(self):
        runner.GRACE_S = 3 - 120                                          # ended 3 s after the start, not 180 s
        code, text, run_dir = self.run_it(["sleeps"], rows="synth_led_2layer.route")
        self.assertEqual(code, 0, text)
        record = runner.read_json(run_dir / "sleeps" / "synth_led_2layer.route" / "row.json")
        self.assertEqual((record["exit_code"], record["ended_at_limit"], record["board"]), (None, True, False))
        self.assertIsInstance(record["alive_at_limit"], list)
        runner.GRACE_S = self.saved[2]
        code, text, run_dir = self.run_it(["good"], rows=self.ROWS)       # the first part of a run ...
        first = (run_dir / "good" / "synth_led_2layer.route" / "row.json").stat().st_mtime_ns
        (run_dir / "good" / "synth_unknown_parts.route" / "row.json").unlink()        # ... one job was interrupted
        del self.scored[:]
        code, text, run_dir = self.run_it(["good"], rows=self.ROWS, resume=True)
        self.assertEqual(code, 0, text)
        self.assertEqual([entry[0] for entry in self.scored], ["synth_unknown_parts.route"])     # only what was missing
        self.assertEqual((run_dir / "good" / "synth_led_2layer.route" / "row.json").stat().st_mtime_ns, first)
        self.assertEqual(len(runner.read_json(run_dir / "run.json")["resumed"]), 1)

    def test_the_table_names_every_backend_every_row_and_what_could_not_be_done(self):
        from pcbx.checker.batch import report
        from pcbx.checker.tests.test_batch_report import tables_are_regular
        self.run_it(["good", "handsout", "refuses", "missing_program"])
        run_dir = runner.RUNS / "external_t"
        for row_id in self.ROWS.split(","):                               # the human reference of the two rows
            runner.write_json(runner.BASELINE / row_id / "score.json", fake_score(row_id, score=57.0, drc=6, vias=3))
        text = report.external_table(run_dir, baseline_dir=runner.BASELINE)
        self.assertTrue(tables_are_regular(text))
        self.assertIn("# External routers alone on the route rows of the benchmark - PRELIMINARY", text)
        self.assertIn("min(time limit of the row, 120 s)", text)
        self.assertIn("Rows side by side: 2.", text)
        self.assertIn('`good`: {"seed": 3}', text)                        # the options each backend was given
        self.assertIn("| good | MIT | yes | good 1.2.3 | 2 of 2 | 2 | 0 | 0 | 0 | 0 | 75.0 | 4 | 2 |", text)
        self.assertIn("| refuses | MIT | yes | its gate refuses everything | 2 of 2 | 2 | 2 |", text)   # both = the input
        self.assertIn("| missing_program | MIT | no: needs Java 25 or later; java on the PATH is 17 | - |", text)
        self.assertIn("| raises | MIT | yes, but not run in this run | breaks |", text)
        self.assertIn("| `synth_led_2layer.route` | 9 | 2 | 100 / 0 / 6 / 3 | 75 / 2 / 1 / 10 /", text)
        self.assertIn("(= input) |", text)                                # refuses: nothing adopted, the board is the input
        self.assertIn("| `synth_led_2layer.route` | not handed out | 75 / 2 / 1 / 10 | 3 | 1 | 1 | open 9 -> 2; 1 rounds, "
                      "5 new items taken off: HR-OUT-03 no new DRC error: clearance 0 -> 2 |", text)
        self.assertIn("| `synth_led_2layer.route` | 75 / 2 / 1 / 10 | 75 / 2 / 1 / 10 | 1 | 0 | 0 |", text)      # handsout: raw
        self.assertIn("| refuses | `synth_led_2layer.route` | nothing adopted: the board is the input | the gate rejected "
                      "the candidate: HR-SI-08", text)
        self.assertIn("the numbers above point to **", text)
        self.assertIn("the acceptance run of the routing stage: that is `pcbx route --backend NAME`", text)

    def test_rows_run_again_from_a_later_state_are_used_and_both_sets_of_numbers_are_shown(self):
        from pcbx.checker.batch import report
        from pcbx.checker.tests.test_batch_report import tables_are_regular
        self.run_it(["good", "refuses"])
        first = runner.RUNS / "external_t"
        # the later state: the same backends, one row, another judgement (80 % routed, no error)
        saved = runner.score_command

        def better(row, board, check, seconds, out, human):
            write = "import sys; open(sys.argv[1], 'w').write(sys.argv[2])"
            return [sys.executable, "-c", write, str(out), json.dumps(fake_score(row["id"], score=55.0, routed=80.0,
                                                                                unconnected=1, drc=0))]

        runner.score_command = better
        try:
            code, _text = quiet(external.run, ["good", "refuses"], "synth_led_2layer.route", 120.0, 2, "external_t2",
                                False, True, {"rules": {"backend_options": {"good": {"seed": 3}}}, "layer_plan": None})
        finally:
            runner.score_command = saved
        self.assertEqual(code, 0)
        later = runner.RUNS / "external_t2"
        text = report.external_table(first, baseline_dir=runner.BASELINE, later=later,
                                     first_title="gate before N-021", later_title="gate after N-021")
        self.assertTrue(tables_are_regular(text))
        self.assertIn("**Two states of the code.** 1 rows were run again for every backend from a later state: "
                      "`synth_led_2layer.route`.", text)
        self.assertIn("First: run `external_t`", text)
        self.assertIn("- gate before N-021. Later: run `external_t2`", text)
        self.assertIn("| `synth_led_2layer.route` | 9 | 2 | - | 80 / 1 / 0 / 10 /", text)       # the later numbers, marked
        self.assertIn("\u2020 from the later run (gate after N-021).", text)
        self.assertIn("| `synth_unknown_parts.route` | 8 | 2 | - | 75 / 2 / 1 / 10 /", text)     # the first run stays
        self.assertNotIn("| `synth_unknown_parts.route` | 8 | 2 | - | 75 / 2 / 1 / 10 / 0 \u2020", text)
        # the totals of section 1 are those of the mixed set: (80 + 75) / 2 and 1 + 2 unconnected, 0 + 1 errors
        self.assertIn("| good | MIT | yes | good 1.2.3 | 2 of 2 | 2 | 0 | 0 | 1 | 0 | 77.5 | 3 | 1 |", text)
        self.assertIn("## 6. The rows that were run twice: both sets of numbers", text)
        self.assertIn("First = gate before N-021 (run `external_t`", text)
        section = text[text.index("## 6."):]
        self.assertIn("| `synth_led_2layer.route` | good | 75 / 2 / 1 / 10 /", section)
        self.assertIn("| 80 / 1 / 0 / 10 /", section)
        self.assertNotIn("synth_unknown_parts.route", section)
        # without a later run nothing of this appears
        plain = report.external_table(first, baseline_dir=runner.BASELINE)
        self.assertNotIn("Two states of the code", plain)
        self.assertNotIn("## 6.", plain)
        self.assertNotIn("\u2020", plain)
        # what else the PC did during the run is said in the table once it is noted in run.json (`load`)
        self.assertNotIn("Load on the PC", plain)
        code, said = quiet(external.main, ["load", "--run-id", first.name, "--text", "shared with five chats,\n  CPU at 100 %"])
        self.assertEqual(code, 0, said)
        self.assertEqual(runner.read_json(first / "run.json")["load"], "shared with five chats, CPU at 100 %")
        loaded = report.external_table(first, baseline_dir=runner.BASELINE)
        self.assertIn("**Load on the PC - every time and every result here was measured under it.** shared with five "
                      "chats, CPU at 100 %", loaded)
        self.assertEqual(quiet(external.main, ["load", "--run-id", "no_such_run", "--text", "x"])[0], 2)

    # ------------------------------------------------------------------ the gate alone on the raw boards of a run
    GATE_ADOPTS = '''
    import shutil
    from pathlib import Path
    Path(job["log"]).write_text("log of the gate", encoding="utf-8")
    Path(job["work"]).mkdir(parents=True, exist_ok=True)
    seen = {key: job[key] for key in ("backend", "rules", "layer_plan", "time_limit_s")}
    (Path(job["out"]).parent / "seen.json").write_text(json.dumps(seen), encoding="utf-8")
    shutil.copyfile(job["raw"], job["out"])
    result = {"ok": True, "routed_nets": ["/A"], "failed_nets": [], "stripped_nets": ["/B", "/C"],
              "new_items": {"tracks": ["t"] * 4, "vias": []}, "notes": ["2 nets taken off"],
              "adoption": {"ok": True, "rounds": 2, "stripped_items": 3, "opens": [5, 1], "history": []}}
'''
    GATE_ADOPTS_NOTHING = '''
    result = {"ok": False, "routed_nets": [], "failed_nets": ["/A"], "notes": ["nothing of the raw board passes: HR-SI-08"]}
'''
    GATE_RAISES = '''
    raise RuntimeError("the candidate has no outline")
'''

    def regate(self, call, **kwargs):
        saved = external.REGATE_CALL
        external.REGATE_CALL = call
        try:
            return quiet(external.regate, kwargs.pop("source", "external_t"), kwargs.pop("run_id", "external_t2"),
                         kwargs.pop("backends", None), kwargs.pop("rows", self.ROWS), kwargs.pop("jobs", 2),
                         kwargs.pop("gate_time", None), True)
        finally:
            external.REGATE_CALL = saved

    def test_the_gate_alone_starts_nothing_while_its_call_is_not_known(self):
        self.run_it(["handsout"])
        code, text = self.regate(None)
        self.assertEqual(code, 2)
        self.assertIn("the call of the gate alone is not known yet", text)
        self.assertFalse((runner.RUNS / "external_t2").exists())
        self.assertFalse(runner.LOCK.exists())
        self.assertEqual(self.regate(self.GATE_ADOPTS, source="no_such_run")[0], 2)
        self.assertEqual(self.regate(self.GATE_ADOPTS, run_id="external_t")[0], 2)       # never into the earlier run
        self.assertEqual(self.regate(self.GATE_ADOPTS, backends=["good"])[0], 2)         # not a backend of that run

    def test_the_raw_boards_of_an_earlier_run_go_through_the_gate_again_and_no_router_is_run(self):
        given = {"backend_options": {"handsout": {"keep_work": True}}}
        self.run_it(["good", "handsout", "refuses"], options={"rules": given, "layer_plan": "engine"})
        first = runner.RUNS / "external_t"
        scored_before = len(self.scored)
        (self.engine / "pcbx" / "route" / "backends" / "handsout.py").write_text("raise SystemExit('a router was started')",
                                                                                 encoding="utf-8")
        code, text = self.regate(self.GATE_ADOPTS)
        self.assertEqual(code, 0, text)
        later = runner.RUNS / "external_t2"
        for row_id in self.ROWS.split(","):
            stem = row_id.split(".")[0]
            row_dir = later / "handsout" / row_id
            record = runner.read_json(row_dir / "row.json")
            self.assertEqual((record["regated"], record["regated_from"], record["exit_code"], record["board"],
                              record["scored"], record["raw_scored"]), (True, "external_t", 0, True, True, True), text)
            self.assertEqual((record["budget_s"], record["gate_budget_s"], record["seconds_router"]), (120, 120, 0.0))
            self.assertEqual(record["seconds"], record["seconds_gate"])                   # the router's 0 s + the gate
            result = record["result"]
            self.assertEqual((result["ok"], result["stripped_nets"], result["new_tracks"], result["adoption"]["rounds"]),
                             (True, 2, 4, 2))
            # the raw board is the earlier run's own file, and its judgement came with it
            self.assertEqual((row_dir / "raw" / f"{stem}.kicad_pcb").read_bytes(),
                             (first / "handsout" / row_id / "raw" / f"{stem}.kicad_pcb").read_bytes())
            self.assertEqual(record["raw_sha256"], runner.sha256_of(first / "handsout" / row_id / "raw" / f"{stem}.kicad_pcb"))
            self.assertEqual((row_dir / "raw" / "score.json").read_bytes(),
                             (first / "handsout" / row_id / "raw" / "score.json").read_bytes())
            self.assertTrue((row_dir / "out" / f"{stem}.kicad_pcb").is_file())
            seen = runner.read_json(row_dir / "out" / "seen.json")
            self.assertEqual(seen, {"backend": "handsout", "time_limit_s": 120, "rules": given, "layer_plan": {
                "schema": 1, "reference_layers": ["In1.Cu"], "source": "derived: stand-in"}})     # the plan of the state of
            # now, and the rules (the options of each backend) the router's call of the earlier run was given
            self.assertEqual((row_dir / "gate.log").read_text(encoding="utf-8"), "log of the gate")
            self.assertFalse((row_dir / "in").exists())
            self.assertFalse((row_dir / "out" / "work").exists())
            log = (row_dir / "log.txt").read_text(encoding="utf-8")
            self.assertIn("the raw board of external_t through the gate again; no router is started", log)
            self.assertIn("handsout gate", log)
            # a call that left no raw board keeps its row, byte for byte in its judgement
            for name in ("good", "refuses"):
                kept = runner.read_json(later / name / row_id / "row.json")
                earlier = runner.read_json(first / name / row_id / "row.json")
                self.assertEqual((kept["regated"], kept["kept_from"]), (False, "external_t"))
                self.assertEqual({key: kept[key] for key in earlier}, earlier)
                self.assertEqual((later / name / row_id / "score.json").read_bytes(),
                                 (first / name / row_id / "score.json").read_bytes())
        # only the two adopted boards of the gate were judged: no raw board again, no kept row again
        self.assertEqual(sorted(entry[:2] for entry in self.scored[scored_before:]),
                         [("synth_led_2layer.route", "out"), ("synth_unknown_parts.route", "out")])
        info = runner.read_json(later / "run.json")
        self.assertEqual((info["regated_from"], info["run_backends"], info["rows"], info["budget_s"]),
                         ("external_t", ["good", "handsout", "refuses"], self.ROWS.split(","), 120.0))
        self.assertEqual(info["source"]["fingerprint"], runner.read_json(first / "run.json")["fingerprint"])
        self.assertIn("the gate again", info["kind"])
        self.assertTrue(info["finished"])
        for name in ("good", "handsout", "refuses"):
            self.assertTrue((later / name / "summary.json").is_file())
        self.assertFalse(runner.LOCK.exists())
        self.assertTrue(self.sandbox.swarm.named("heartbeat")[-1][2].startswith("external_t2: external routers, gate again"))
        self.assertIn("routed 75.0 -> 75.0 %", text)                     # per board: before -> after the gate of now
        self.assertIn("kept (no raw board in the earlier run)", text)
        # the time the gate gets can be given
        code, text = self.regate(self.GATE_ADOPTS, run_id="external_t3", rows="synth_led_2layer.route",
                                 backends=["handsout"], gate_time=77.0)
        self.assertEqual(code, 0, text)
        third = runner.RUNS / "external_t3" / "handsout" / "synth_led_2layer.route"
        self.assertEqual(runner.read_json(third / "out" / "seen.json")["time_limit_s"], 77)
        self.assertEqual(runner.read_json(third / "row.json")["gate_budget_s"], 77)
        self.assertFalse((runner.RUNS / "external_t3" / "good").exists())

    def test_a_gate_that_adopts_nothing_leaves_the_input_and_one_that_breaks_leaves_no_board(self):
        self.run_it(["handsout"], rows="synth_led_2layer.route")
        code, text = self.regate(self.GATE_ADOPTS_NOTHING, rows="synth_led_2layer.route")
        self.assertEqual(code, 0, text)
        row_dir = runner.RUNS / "external_t2" / "handsout" / "synth_led_2layer.route"
        record = runner.read_json(row_dir / "row.json")
        self.assertTrue(record["adopted"].startswith("nothing: the gate adopted nothing of the raw board"))
        self.assertEqual((record["board"], record["scored"]), (True, True))
        row = next(row for row in runner.Bench().rows() if row["id"] == "synth_led_2layer.route")
        self.assertEqual((row_dir / "out" / "synth_led_2layer.kicad_pcb").read_bytes(),
                         (ROOT / row["input"]).read_bytes())               # the adopted board IS the frozen input
        self.assertEqual(record["result"]["notes"], ["nothing of the raw board passes: HR-SI-08"])
        code, text = self.regate(self.GATE_RAISES, rows="synth_led_2layer.route", run_id="external_t3")
        self.assertEqual(code, 0, text)
        row_dir = runner.RUNS / "external_t3" / "handsout" / "synth_led_2layer.route"
        record = runner.read_json(row_dir / "row.json")
        self.assertEqual((record["board"], record["scored"], record["raw_scored"]), (False, False, True))
        self.assertIn("RuntimeError: the candidate has no outline", record["result"]["error"])
        self.assertIn("NO ADOPTED BOARD", text)
        self.assertIn("no adopted board: the row has no score for this backend and counts 0",
                      (row_dir / "log.txt").read_text(encoding="utf-8"))

    def test_the_table_puts_the_two_gates_side_by_side_on_the_same_routing(self):
        from pcbx.checker.batch import report
        from pcbx.checker.tests.test_batch_report import tables_are_regular
        self.run_it(["good", "handsout", "refuses"])
        first, saved = runner.RUNS / "external_t", runner.score_command

        def better(row, board, check, seconds, out, human):               # what the later gate adopts is judged better
            write = "import sys; open(sys.argv[1], 'w').write(sys.argv[2])"
            return [sys.executable, "-c", write, str(out), json.dumps(fake_score(row["id"], score=55.0, routed=80.0,
                                                                                unconnected=1, drc=0))]

        runner.score_command = better
        try:
            code, said = self.regate(self.GATE_ADOPTS, gate_time=90.0)
        finally:
            runner.score_command = saved
        self.assertEqual(code, 0, said)
        later = runner.RUNS / "external_t2"
        quiet(external.main, ["load", "--run-id", "external_t2", "--text", "four other chats at work"])
        text = report.external_table(first, baseline_dir=runner.BASELINE, later=later,
                                     first_title="gate before N-021", later_title="gate with the owner's rule")
        self.assertTrue(tables_are_regular(text))
        self.assertIn("**Two gates on the same routing.** No router was run a second time. 2 of the 6 calls of the first "
                      "run kept the board as the router returned it (raw)", text)
        self.assertIn("- gate before N-021. Later: run `external_t2`", text)
        self.assertIn("The later gate had for each board 90 s;", text)
        self.assertIn("BOTH REST ON THE ROUTING OF THE FIRST RUN", text)
        self.assertIn("**Load on the PC while the later gate ran.** four other chats at work", text)
        self.assertNotIn("Two states of the code", text)
        self.assertIn("\u2020 the raw board of the first run through the later gate (gate with the owner's rule).", text)
        # sections 1 to 5: the later gate where a raw board went through it, the first run elsewhere
        self.assertIn("| handsout | MIT | yes | hands out its raw board | 2 of 2 | 2 | 0 | 0 | 2 | 0 | 80.0 | 2 | 0 |", text)
        self.assertIn("| good | MIT | yes | good 1.2.3 | 2 of 2 | 2 | 0 | 0 | 0 | 0 | 75.0 | 4 | 2 |", text)
        section = text[text.index("## 6. The two gates on the same routing"):]
        self.assertIn("First gate = gate before N-021 (run `external_t`", section)
        self.assertIn("| handsout | 2 of 2 | 75 -> 80 | 0 -> 0 | 0 -> 2 | 0 -> 0 | 4 -> 2 | 2 -> 0 | 20 -> 20 | 0 -> 0 | "
                      "0 -> 4 | 42 -> 55 |", section)
        self.assertIn("| good | 0 of 2 | 75 -> 75 | 0 -> 0 | 0 -> 0 | 0 -> 0 | 4 -> 4 | 2 -> 2 | 20 -> 20 | 0 -> 0 | "
                      "2 -> 2 | 42 -> 42 | 0 |", section)
        self.assertIn("| refuses | 0 of 2 | 75 -> 75 | 0 -> 0 | 0 -> 0 | 0 -> 0 | 4 -> 4 | 2 -> 2 | 20 -> 20 | 2 -> 2 | "
                      "0 -> 0 | 42 -> 42 | 0 |", section)
        self.assertIn("| `synth_led_2layer.route` | handsout | 75 / 2 / 1 / 10 /", section)
        self.assertRegex(section, r"\| 75 / 2 / 1 / 10 \| \d+ / 120 \| open 5 -> 1; 2 rounds, 3 new items taken off \|")
        self.assertIn("0 of the 2 later gates took longer than the first call had left of its budget", section)
        self.assertNotIn("| `synth_led_2layer.route` | good |", section)   # no raw board: not a call of this table


if __name__ == "__main__":
    unittest.main()
