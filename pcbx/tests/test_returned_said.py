"""
THE RUN'S ONE LINE SAYS WHEN THE INPUT IS RETURNED UNCHANGED, AND WHY (task B-508; no switch).

The owner's first hour, rehearsed (B-506): `pcbx route --time-limit 600` on his esc_rev1 printed `pcbx route: 244
connections, 160 open; ... exit 1` - his own board had come back and nothing of the run was in it (the judge had
refused twice and no time was left for another judgement). report.md said so; the one line and the JSON document's
first error did not.

* THE ROUTE STAGE'S SENTENCE (pcbx.route.run._why_returned -> run.json `returned_why`, written only by a run that
  returns its input): the refusal and how often, what was left of the time limit, and the stage that took most of the
  limit (`the critical nets alone took 444 s of 600`; the judge's own time lies inside the settlings and is not named);
  a run no board of which was judged says the reason the stage gave (the count of B-315, the stage's deadline);
* THE LINE (pcbx.cli.summary_line, `returned_said`): `the input is returned unchanged: <why>;` - for `route` from
  `returned_why`, for `place` / `all` whose input itself came back from `returned_as_it_came.why`, for the route stage's
  deadline from `deadline.said`; after `pcbx all` a route stage that gave back the PLACED board says that; a run
  that kept copper prints the bytes it printed before;
* THE DOCUMENT (cli.main with the one document on): its first error begins with the same sentence and carries
  `returned_unchanged: true`; a run that kept copper has the error it had; v1's printing (the switch off) has the line;
* THE RUN ITSELF (class TheRunItself; KiCad fills and checks - left out under PCBX_QUICK=1): `pcbx route` on the
  benchmark's small board with a judge that refuses and a limit that ends with the refusal - the board is the input
  byte for byte, run.json has `returned_why`, the line and the document's error say it.
"""
import hashlib
import io
import json
import os
import re
import shutil
import types
import unittest
import uuid
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

from pcbx import cli
from pcbx.route import run as route_run
from pcbx.run import Run

ROOT = Path(__file__).resolve().parents[2]
SMALL = ROOT / "bench" / "boards" / "synth_led_2layer" / "route"      # the benchmark's small two-layer board, placed
STEM = "synth_led_2layer"
TMP = ROOT / "tmp" / "builder" / f"test_returned_said_{uuid.uuid4().hex[:8]}"
QUICK = os.environ.get("PCBX_QUICK") == "1"

REFUSAL = {"ok": False, "breaks": [{"rule": "HR-OUT-03", "findings": 1,
                                    "detail": "1 violation type(s) with more DRC errors than in the input: track_dangling 0 -> 2"}]}
TIMES = {"before image": 0.457, "rules": 7.664, "fill and check of the input": 6.225, "critical nets": 273.328, "gate": 336.524,
         "settle the critical nets": 157.961, "other nets": 0.112, "settle": 68.306}
WHY = ("the judge refused the board with this run's copper twice (HR-OUT-03: 1 violation type(s) with more DRC errors than in "
       "the input: track_dangling 0 -> 2) and 79 s of the time limit were left - too little for one more judgement; the "
       "critical nets alone took 273 s of 600")
RETURNED = {"connections_total": 244, "connections_open": 160, "nets_open": ["A", "B", "C"], "seconds": 524.4,
            "gate": "not needed: the board is byte-identical to the input", "returned_unchanged": True, "returned_why": WHY}
KEPT = {"connections_total": 244, "connections_open": 84, "nets_open": ["A", "B"], "seconds": 512.3, "gate": {"ok": True},
        "returned_unchanged": False, "returned_checkpoint": True}


def stage_run(limit=600.0, left=79.4, times=None):
    """What `_why_returned` asks of pcbx.run.Run."""
    return types.SimpleNamespace(options={"time_limit": limit}, time_left=lambda: left, times=dict(TIMES if times is None else times))


def line_of(command: str, run: dict, code: int = 1) -> str:
    return cli.summary_line(command, types.SimpleNamespace(run=run, exit_code=code, out="out"))


class TheRouteStagesSentence(unittest.TestCase):
    def test_the_refusal_the_time_left_and_the_stage_that_took_most(self):
        self.assertEqual(route_run._why_returned(stage_run(), REFUSAL, {"asked": 2}), WHY)
        once = route_run._why_returned(stage_run(left=-3.0), REFUSAL, {"asked": 1})
        self.assertIn("copper once (HR-OUT-03: ", once)
        self.assertIn(" and 0 s of the time limit were left - too little for one more judgement; ", once)
        self.assertIn("copper 3 times (", route_run._why_returned(stage_run(), REFUSAL, {"asked": 3}))

    def test_the_judges_own_time_is_inside_the_settlings_and_other_stages_are_named_as_they_are(self):
        self.assertGreater(TIMES["gate"], TIMES["critical nets"])                 # the longest entry - and not the one named
        self.assertTrue(route_run._why_returned(stage_run(), REFUSAL, {"asked": 2}).endswith(
            "; the critical nets alone took 273 s of 600"))
        settled = route_run._why_returned(stage_run(times={"settle": 400.2, "critical nets": 90.0}), REFUSAL, {"asked": 2})
        self.assertTrue(settled.endswith("; the last settling alone took 400 s of 600"), settled)
        other = route_run._why_returned(stage_run(times={"pour stitching": 301.0, "gate": 500.0}), REFUSAL, {"asked": 2})
        self.assertTrue(other.endswith("; the stage `pour stitching` alone took 301 s of 600"), other)
        self.assertNotIn("alone took", route_run._why_returned(stage_run(times={}), REFUSAL, {"asked": 2}))

    def test_a_run_no_board_of_which_was_judged_says_the_stages_own_reason(self):
        counted = ("no judgement of a board with copper of this run fits the time limit: one takes about 781 s by the count "
                   "(74 sides of pours at the full width of their net's current, each searched for its widest way) and 868 s were left")
        verdict = {"ok": False, "breaks": [{"rule": "the time limit", "detail": counted}]}
        self.assertEqual(route_run._why_returned(stage_run(limit=1800.0, left=120.0), verdict, {"asked": 0}),
                         counted + "; the critical nets alone took 273 s of 1800")
        nothing = route_run._why_returned(stage_run(), {"ok": False, "breaks": []}, {"asked": 0})
        self.assertTrue(nothing.startswith("the time limit ended before the judge was asked about a board with this run's copper; "))

    def test_nothing_is_said_of_a_limit_the_run_did_not_have(self):
        said = route_run._why_returned(stage_run(limit=None, left=None), REFUSAL, {"asked": 2})
        self.assertEqual(said, "the judge refused the board with this run's copper twice (HR-OUT-03: 1 violation type(s) with "
                               "more DRC errors than in the input: track_dangling 0 -> 2)")


class TheLine(unittest.TestCase):
    def test_a_route_that_returned_its_input_says_so_with_the_reason(self):
        self.assertEqual(line_of("route", RETURNED),
                         f"pcbx route: 244 connections, 160 open; the input is returned unchanged: {WHY}; 524.4 s; exit 1 -> out")

    def test_a_run_that_kept_copper_prints_the_bytes_it_printed_before(self):
        self.assertEqual(line_of("route", KEPT), "pcbx route: 244 connections, 84 open; gate ok; 512.3 s; exit 1 -> out")
        self.assertEqual(cli.returned_said("route", KEPT), "")
        done = dict(KEPT, connections_open=0, returned_checkpoint=False, returned_why="A LEFTOVER NOBODY MAY PRINT")
        self.assertEqual(line_of("route", done, 0), "pcbx route: 244 connections, 0 open; gate ok; 512.3 s; exit 0 -> out")
        self.assertEqual(line_of("rules", {"seconds": 3.2}, 0), "pcbx rules: 3.2 s; exit 0 -> out")

    def test_place_and_all_say_the_reason_of_their_own_stage(self):
        came = {"said": "NOTHING OF THIS RUN IS IN THE RESULT", "why": "HR-PLACE-02: 3 courtyards overlap"}
        placed = {"seconds": 88.0, "returned_unchanged": True, "returned_as_it_came": came}
        self.assertEqual(line_of("place", placed),
                         "pcbx place: the input is returned unchanged: HR-PLACE-02: 3 courtyards overlap; 88.0 s; exit 1 -> out")
        self.assertEqual(cli.returned_said("all", dict(placed, returned_why=WHY)),         # the input itself came back
                         "the input is returned unchanged: HR-PLACE-02: 3 courtyards overlap")
        # after `pcbx all` a route stage that gave back the board it was given gave back the PLACED board
        self.assertEqual(cli.returned_said("all", RETURNED), f"the placed board is returned without the copper of this run: {WHY}")

    def test_the_stages_deadline_and_a_run_that_names_no_reason(self):
        left = {"said": "the stage had not ended 20 s after the time limit of 1800 s: the board goes back as it came"}
        self.assertEqual(cli.returned_said("route", {"returned_unchanged": True, "deadline": left}),
                         "the input is returned unchanged: " + left["said"])
        self.assertEqual(cli.returned_said("route", {"returned_unchanged": True}), "the input is returned unchanged")
        self.assertEqual(line_of("route", {"seconds": 1.0, "returned_unchanged": True}),
                         "pcbx route: the input is returned unchanged; 1.0 s; exit 1 -> out")
        long = cli.returned_said("route", {"returned_unchanged": True, "returned_why": "x" * 900})
        self.assertEqual(len(long), len("the input is returned unchanged: ") + 400)          # one line stays one line


class TheDocument(unittest.TestCase):
    def said_by(self, run: dict, document: bool):
        """`pcbx route` with the run's result given -> (exit code, stdout, stderr)."""
        result = types.SimpleNamespace(run=run, exit_code=1, out=Path("no_such_run_folder"))
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.object(cli, "json_on", return_value=document), mock.patch.object(cli, "run_command", return_value=result), \
                redirect_stdout(out), redirect_stderr(err):
            code = cli.main(["route", "board.kicad_pro"])
        return code, out.getvalue(), err.getvalue()

    def test_the_documents_first_error_begins_with_the_sentence(self):
        code, printed, errors = self.said_by(RETURNED, document=True)
        document = json.loads(printed)
        self.assertEqual((code, document["exit_code"], document["ok"], len(printed.splitlines())), (1, 1, False, 1))
        self.assertEqual(document["errors"], [{
            "code": "open", "message": f"the input is returned unchanged: {WHY}; 160 of 244 connections are open, on 3 nets "
                                       "(open_nets.csv says the blocker and two fixes for each)",
            "connections_open": 160, "nets": 3, "returned_unchanged": True}])
        self.assertEqual(document["result"]["run"]["returned_why"], WHY)
        self.assertIn(f"pcbx route: 244 connections, 160 open; the input is returned unchanged: {WHY}; 524.4 s; exit 1", errors)

    def test_a_run_that_kept_copper_has_the_error_it_had(self):
        code, printed, errors = self.said_by(KEPT, document=True)
        self.assertEqual(json.loads(printed)["errors"], [{
            "code": "open", "message": "84 of 244 connections are open, on 2 nets (open_nets.csv says the blocker and two fixes "
                                       "for each)", "connections_open": 84, "nets": 2}])
        self.assertEqual(errors, "pcbx route: 244 connections, 84 open; gate ok; 512.3 s; exit 1 -> no_such_run_folder\n")
        self.assertEqual(code, 1)

    def test_v1s_printing_has_the_line(self):
        code, printed, errors = self.said_by(RETURNED, document=False)
        self.assertEqual((code, errors), (1, ""))
        self.assertEqual(printed, f"pcbx route: 244 connections, 160 open; the input is returned unchanged: {WHY}; 524.4 s; "
                                  "exit 1 -> no_such_run_folder\n")


@unittest.skipIf(QUICK, "calls KiCad")
class TheRunItself(unittest.TestCase):
    """`pcbx route` on the benchmark's small board with a judge that refuses what it is shown and a time limit that ends
    with that refusal: the stage gives its input back - and the run says so in its line, its document and run.json."""

    @classmethod
    def setUpClass(cls):
        TMP.mkdir(parents=True)
        cls.addClassCleanup(shutil.rmtree, TMP, True)
        shutil.copytree(SMALL, TMP / "project")
        cls.source = TMP / "project" / f"{STEM}.kicad_pcb"
        cls.out = TMP / "out"
        judge = Run.judge

        def refuses(self, *asked, **named):
            verdict = dict(judge(self, *asked, **named))
            verdict.update(ok=False, breaks=[{"rule": "HR-TEST", "findings": 1, "detail": "refused by the test"}])
            self.options["time_limit"] = self.seconds() + 0.5                       # nothing more fits into what is left
            return verdict

        printed, errors = io.StringIO(), io.StringIO()
        with mock.patch.object(Run, "judge", refuses), mock.patch.object(cli, "json_on", return_value=True), \
                redirect_stdout(printed), redirect_stderr(errors):
            cls.code = cli.main(["route", str(cls.source.with_suffix(".kicad_pro")), "--out", str(cls.out), "--time-limit", "600",
                                 "--no-images"])
        cls.printed, cls.errors = printed.getvalue(), errors.getvalue()
        cls.run_json = json.loads((cls.out / "run.json").read_text(encoding="utf-8"))

    def test_the_board_is_the_input_and_run_json_says_why(self):
        run = self.run_json
        self.assertEqual(self.code, 1, self.errors[-800:])
        self.assertEqual((run["returned_unchanged"], run["returned_checkpoint"], run["checkpoint"]), (True, False, None))
        self.assertEqual(hashlib.sha256((self.out / self.source.name).read_bytes()).hexdigest(),
                         hashlib.sha256(self.source.read_bytes()).hexdigest())      # byte for byte the board as it came
        self.assertRegex(run["returned_why"],
                         r"^the judge refused the board with this run's copper (once|twice|\d+ times) \(HR-TEST: refused by the test\) "
                         r"and 0 s of the time limit were left - too little for one more judgement; .+ alone took \d+ s of \d+$")

    def test_the_line_and_the_document_say_it(self):
        why = self.run_json["returned_why"]
        line = [said for said in self.errors.splitlines() if said.startswith("pcbx route:")]
        self.assertEqual(len(line), 1, self.errors[-800:])
        total, still_open = self.run_json["connections_total"], self.run_json["connections_open"]
        self.assertTrue(line[0].startswith(f"pcbx route: {total} connections, {still_open} open; the input is returned unchanged: {why}; "),
                        line[0])
        self.assertIsNotNone(re.search(r"; \d+(\.\d+)? s; exit 1 -> ", line[0]), line[0])
        document = json.loads(self.printed)
        self.assertEqual((document["exit_code"], document["ok"], len(document["errors"])), (1, False, 1))
        error = document["errors"][0]
        self.assertTrue(error["message"].startswith(f"the input is returned unchanged: {why}; {still_open} of {total} connections "
                                                    "are open, on "), error["message"])
        self.assertIs(error["returned_unchanged"], True)
        self.assertEqual(document["result"]["run"]["returned_why"], why)


if __name__ == "__main__":
    unittest.main()
