"""
A PLACE ROW ENDS ON ITS BOARD WITHIN ITS TIME (pcbx.place.run - task A-121, D-065; behind V2-PLACE-NEVER-NO-BOARD).

The night of 2026-12-09, system76_launch.place: 361 parts placed, the placed board ACCEPTED by the judge at 2705 s
(its judgements took 143, 153 and 353 s); the last stage began with 882 s and held back 60 - a guess from KiCad's check
of the board before a part was placed -, was refused at 3486 s with 114 s left and gave back the board it was given;
then the judge was asked ONCE MORE about that very board (the accepted file's bytes, under the stage's promise) - a
judgement of 235 s - and the runner ended the run in it: no board after an hour.

With B-510's scene (pcbx/tests/test_place_prejudge.py: the fixture place_loop with five parts placed, the placed board
accepted with a block's track and a manual spoke; a real pcbx.run.Run; the judge and the last stage stand in), in a
folder of its own:

  * A LAST STAGE THAT GIVES THE BOARD BACK ends the run on the placed board as it was accepted, AT ONCE: nobody asks
    the judge (a judgement nobody planned is an error of the test), `Run.finish()` takes the kept verdict, the rows and
    the count of the last stage stand - they are this board's -, run.json says it (`returned_accepted_placement`:
    `last_stage`, `judged_again` false) and reads the refusal: how much of the copper the judge named is the blocks'
    own and how much the last stage's (`refusal_read`);
  * with the switch off that judgement is asked, as ever; and with it on it is asked still where the board given back
    is NOT the accepted one byte for byte, and a refusal the run keeps is read as it always was;
  * THE PLAN OF THE LAST STAGE (`_plan_of_the_last_stage`): the placement's own judge measured what one judgement of
    the placed board takes (`_prejudge` notes the longest); the number is handed on (`options["judgement_s"]`), and
    where an accepted board stands and the time left does not hold the stage's end - 3 judgements + 30 s, at most half
    of the limit - beside a minute for copper, the stage is NOT STARTED: the accepted placed board is the result, its
    open connections counted and their rows written here; without an accepted board, without a limit or without a
    measured judgement the stage runs as ever;
  * THE STAGE's SIDE (pcbx.route.run._known_judgement): told that number, the clock holds back as after a judgement of
    its own - 1089 s for 353 s where the check of the input gave 60 -, and without the key nothing moves. As BUILDER-B
    asked for his file: anything but a positive number is `not told` (an option never raises in the stage), ONE log
    line and `judgement_told_s` in run.json say whose number set what is held back, and once the stage has learnt its
    own first judgement the LARGER of the two rounds stands.
"""
import shutil
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from pcbx import improve
from pcbx.board import Board
from pcbx.place import run as run_module
from pcbx.route import run as route_run
from pcbx.run import Run, sha256_of
from pcbx.tests import test_place_prejudge as harness

SWITCH = run_module.NEVER_NO_BOARD
OUT = harness.ROOT / "pcbx" / "_runs" / "a" / "never_no_board_test"
CLASSES, PROMISED = harness.CLASSES, harness.PROMISED
THE_RESULT_IS = harness.THE_RESULT_IS


def switch(on: bool):
    """V2-PLACE-NEVER-NO-BOARD on or off for a block, whatever the tree keeps and the caller tries."""
    real = improve.on
    return mock.patch.object(improve, "on", side_effect=lambda name: on if name == SWITCH else real(name))


class Scene(harness.TestNeverWithoutABoard):
    """B-510's scene and its helpers (`a_run`, `accept`, `not_accepted`, `the_last_stage`, `stage`), in a folder of its
    own. None of its tests is taken: they run where they stand."""

    @classmethod
    def setUpClass(cls):
        shutil.rmtree(OUT, ignore_errors=True)
        with mock.patch.object(harness, "OUT", OUT):
            super().setUpClass()

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(OUT, ignore_errors=True)


for _name in [name for name in dir(harness.TestNeverWithoutABoard) if name.startswith("test_")]:
    setattr(Scene, _name, None)                              # (not callable: no loader takes it for a test)


class TestAPlaceRowEndsOnItsBoard(Scene):
    def refused_before(self, run: Run) -> dict:
        """The last stage's own last judgement, as its settle asks it before it gives the board back: a refusal that
        names four pieces of copper - one of them the block's track on the accepted board."""
        refusal = {"ok": False, "by": "a judge that follows a script", "kind": "gate",
                   "breaks": [{"rule": "HR-PWR-01", "findings": 3, "detail": "3 conductor(s) too small for their current",
                               "uuids": [self.joint, "aaaa", "bbbb"], "nets": ["GND", "+3V3"], "items_capped": False,
                               "rows": [{"text": "+3V3 on F.Cu", "uuids": ["cccc"]}]}]}
        routed = run.scratch("result_1") / run.work.pcb_path.name
        shutil.copyfile(self.placed, routed)
        with mock.patch("pcbx.gate.judge", harness.Gate(refusal)):
            verdict = run.judge(routed, new_items={"tracks": ["aaaa", "bbbb", "cccc"], "vias": [], "zones": []},
                                moved_parts=sorted(self.PLACES), classes=CLASSES, currents={}, declared_regions=[],
                                profile="jlcpcb", planes=PROMISED)
        self.assertIs(verdict["ok"], False)
        return refusal

    def test_a_last_stage_that_gives_the_board_back_ends_on_the_accepted_board_and_nobody_is_asked(self):
        run = self.a_run("given_back", report=True)
        accepted = self.accept(run)
        self.refused_before(run)
        summary = self.the_last_stage(run, None)             # out of time: the board it was given, under its promise
        self.assertIsNone(self.kept_for_the_candidate(run))  # nobody has judged that - as the files stood, a judgement
        rows = [(row["net"], row["end_a"], row["end_b"]) for row in run.open_nets]
        gate = harness.Gate()                                # none is planned: a judgement here is an error of the test
        with switch(True), mock.patch("pcbx.gate.judge", gate):
            self.assertIs(run_module._the_accepted_board_instead(run, accepted, CLASSES, summary), True)
            result = run.finish()
        self.assertEqual(gate.asked, [])
        candidate = run._candidate
        self.assertEqual((candidate["board"], candidate["planes"], candidate["new_items"]["tracks"]),
                         (accepted["board"], None, sorted([self.spoke, self.joint])))
        self.assertEqual(result.exit_code, 1)                # a board with open connections - never exit 3, never none
        published = run.out / f"{run.stem}.kicad_pcb"
        self.assertEqual(sha256_of(published), sha256_of(self.accepted))
        self.assertFalse((run.out / "REFUSED.md").exists())
        record = result.run
        self.assertEqual(record["gate"], {"ok": True, "breaks": []})
        said = record["returned_accepted_placement"]
        self.assertEqual((said["last_stage"], said["judged_again"], said["open_rows"]),
                         ("gave the board back", False, "as the last stage left them"))
        self.assertEqual((said["parts_placed"], said["tracks"], said["vias"], said["manual_spokes"],
                          said["judgements_of_the_last_stage"]), (5, 2, 0, ["C2.1"], 5))
        self.assertIn("HR-PWR-01: 3 conductor(s) too small for their current", said["why"])
        # THE REFUSAL, READ (the card's third point): four pieces named, one of them copper of the blocks
        self.assertEqual(said["refusal_read"], [{"rule": "HR-PWR-01", "findings": 3, "copper_named": 4, "of_the_blocks": 1,
                                                 "of_the_last_stage": 3, "named_in_full": True, "nets": ["+3V3", "GND"]}])
        # the rows and the count of the last stage stand: it counted them on its fill of this very board
        self.assertEqual([(row["net"], row["end_a"], row["end_b"]) for row in run.open_nets], rows)
        self.assertEqual(said["connections_open"], self.open_placed)
        log = (run.out / "log.txt").read_text(encoding="utf-8")
        self.assertEqual(log.count(THE_RESULT_IS), 1, log)
        self.assertIn("the last stage gave back the board it was given (HR-PWR-01", log)
        self.assertIn("are not judged a second time (A-121)", log)
        self.assertIn(THE_RESULT_IS + " BEFORE THE LAST STAGE", (run.out / "report.md").read_text(encoding="utf-8"))
        self.assertEqual(sum("the copper of the last stage" in line for line in (run.out / "deviations.csv").read_text(
            encoding="utf-8").splitlines()), 1)

    def test_a_last_stage_that_asked_no_judge_says_that_its_time_ended(self):
        run = self.a_run("given_back_unjudged")
        accepted = self.accept(run)
        summary = self.the_last_stage(run, None)
        with switch(True), mock.patch("pcbx.gate.judge", harness.Gate()):
            self.assertIs(run_module._the_accepted_board_instead(run, accepted, CLASSES, summary), True)
        said = run.facts["returned_accepted_placement"]
        self.assertEqual((said["why"], said["refusal_read"]), ("its time ended before a board with its copper was judged", []))

    def test_with_the_switch_off_the_judge_is_asked_about_those_bytes_as_ever(self):
        run = self.a_run("off")
        accepted = self.accept(run)
        summary = self.the_last_stage(run, None)
        gate = harness.Gate(harness.ACCEPTED_BY_THE_GATE)
        with switch(False), mock.patch("pcbx.gate.judge", gate):
            self.assertIs(run_module._the_accepted_board_instead(run, accepted, CLASSES, summary), False)
        self.assertEqual([(entry["board"].parent.name, entry["planes"]) for entry in gate.asked], [("input", PROMISED)])
        self.assertNotIn("returned_accepted_placement", run.facts)

    def test_a_board_given_back_that_is_not_the_accepted_one_is_judged_as_ever(self):
        run = self.a_run("other_bytes")
        accepted = self.accept(run)
        summary = self.the_last_stage(run, None)
        shutil.copyfile(self.placed, run._candidate["board"])    # the placement alone: other bytes than the accepted board
        gate = harness.Gate(harness.REFUSED_AT_THE_END)
        with switch(True), mock.patch("pcbx.gate.judge", gate):
            self.assertIs(run_module._the_accepted_board_instead(run, accepted, CLASSES, summary), True)
        self.assertEqual(len(gate.asked), 1)                     # B-510's own way: judged once, then the accepted board
        self.assertNotIn("last_stage", run.facts["returned_accepted_placement"])

    def test_a_refusal_the_run_keeps_is_read_as_ever(self):
        run = self.a_run("kept_refusal")
        accepted = self.accept(run)
        summary = self.the_last_stage(run, harness.REFUSED_AT_THE_END)       # judged and refused: not `returned_unchanged`
        with switch(True), mock.patch("pcbx.gate.judge", harness.Gate()):
            self.assertIs(run_module._the_accepted_board_instead(run, accepted, CLASSES, summary), True)
        said = run.facts["returned_accepted_placement"]
        self.assertNotIn("last_stage", said)
        self.assertEqual(said["open_rows"], "written again for this board")

    # ------------------------------------------------------------------------------- the plan of the last stage
    def planned(self, left, judged, accepted=True, limit=3600.0):
        lines, facts = [], {}
        run = SimpleNamespace(time_left=lambda: left, log=lines.append, fact=lambda **named: facts.update(named))
        options = {} if limit is None else {"time_limit": limit}
        plan = run_module._plan_of_the_last_stage(run, options, judged, {"board": "x"} if accepted else None)
        return plan, options, lines, facts

    def test_the_stage_is_told_what_a_judgement_takes(self):
        plan, options, lines, facts = self.planned(3000.0, {"judged_in_s": 300.0})
        self.assertEqual(plan, {"judgement_s": 300.0, "left_s": 3000.0, "needed_for_its_end_s": 930.0, "start": True, "said": ""})
        self.assertEqual((options["judgement_s"], facts["plan_of_the_last_stage"]), (300.0, plan))
        self.assertIn("one judgement of this board took 300 s: of the 3000 s left it holds back 930 s for its end", lines[0])
        # at most half of the limit, as the stage counts it
        plan, _options, _lines, _facts = self.planned(900.0, {"judged_in_s": 300.0}, limit=1000.0)
        self.assertEqual((plan["needed_for_its_end_s"], plan["start"]), (500.0, True))

    def test_a_stage_the_time_left_cannot_hold_is_not_started(self):
        plan, options, lines, _facts = self.planned(882.0, {"judged_in_s": 353.0})      # the night's numbers
        self.assertEqual((plan["start"], plan["needed_for_its_end_s"], options["judgement_s"]), (False, 1089.0, 353.0))
        self.assertEqual(plan["said"], "the last stage is not started: 882 s of the time limit are left and its own end needs "
                                       "1089 s - one judgement of this board took 353 s, and the end is the last judgement, a "
                                       "mend and a second one")
        self.assertEqual(lines, [plan["said"] + " (A-121)"])
        # a minute for copper beside the end is the least: 989 s hold 930 + 59
        self.assertIs(self.planned(989.0, {"judged_in_s": 300.0})[0]["start"], False)
        self.assertIs(self.planned(990.0, {"judged_in_s": 300.0})[0]["start"], True)
        # without an accepted placed board there is nothing to end on: the stage runs, and it is told the number
        plan, options, _lines, _facts = self.planned(882.0, {"judged_in_s": 353.0}, accepted=False)
        self.assertEqual((plan["start"], options["judgement_s"]), (True, 353.0))

    def test_nothing_is_planned_without_a_limit_or_without_a_measured_judgement(self):
        for left, judged, limit in ((882.0, {"judged_in_s": 353.0}, None), (882.0, {}, 3600.0), (882.0, None, 3600.0),
                                    (882.0, {"judged_in_s": 0.0}, 3600.0)):
            plan, options, lines, facts = self.planned(left, judged, limit=limit)
            self.assertEqual((plan, "judgement_s" in options, lines, facts), (None, False, [], {}))

    def test_the_placements_own_judge_notes_what_a_judgement_takes(self):
        """`_prejudge` notes the longest judgement ON THE RUN - in no fact, in none of its notes, and it asks NO SWITCH
        for it (B-510 is in force without one: test_place_prejudge holds that nothing of the loop is asked on its way,
        and that an error in a switch is not the end of the run)."""
        run = harness.Scripted(self.input, OUT / "noted", [harness.ACCEPTED])
        with mock.patch("pcbx.gate.before_state", side_effect=OSError("no judge in this test")), \
                mock.patch.object(improve, "_used", []):
            _board, _laid, _moved, notes = run_module._prejudge(run, self.input, self.placed, {"tracks": [], "vias": []},
                                                                sorted(self.PLACES), {"nets": {}}, {}, "jlcpcb",
                                                                keep=("U1", "U2"))
            self.assertNotIn(SWITCH, improve.used())
        self.assertNotIn("judged_in_s", notes)
        self.assertIsInstance(run._judged_in_s, float)
        self.assertGreaterEqual(run._judged_in_s, 0.0)

    # ------------------------------------------------------------------------------- the stage, end to end
    def staged(self, name: str, left: float, on: bool, verdict=None, on_the_placed: str = "accepted"):
        """`_stage` on the scene with a time limit of an hour, `left` seconds of it left when the last stage would
        begin, and a judgement of the placed board measured at 300 s (noted on the run, as `_prejudge` notes it: the
        scene's `_prejudge` stands in and measures nothing) -> (the run, how often the last stage began)."""
        run = self.a_run(name, report=True)
        run.options["time_limit"] = 3600.0
        run._judged_in_s = 300.0
        with switch(on), mock.patch.object(Run, "time_left", return_value=left), \
                mock.patch.object(run_module.kicad, "refill_zones", side_effect=lambda source, target: shutil.copyfile(source, target)), \
                mock.patch.object(self, "the_last_stage", wraps=self.the_last_stage) as last:
            self.stage(run, verdict if verdict is not None else harness.ACCEPTED_BY_THE_GATE, on_the_placed=on_the_placed)
        return run, last.call_count

    def test_the_stage_is_not_started_and_the_run_ends_on_the_accepted_board(self):
        run, begun = self.staged("not_started", 800.0, True)
        self.assertEqual(begun, 0)
        self.assertEqual(run.options["judgement_s"], 300.0)
        candidate = run._candidate
        self.assertEqual((candidate["planes"], candidate["new_items"]["tracks"]), (None, sorted([self.spoke, self.joint])))
        self.assertEqual(sha256_of(candidate["board"]), sha256_of(self.accepted))
        with mock.patch("pcbx.gate.judge", harness.Gate()):      # finish() pays for no judgement
            result = run.finish()
        self.assertEqual(result.exit_code, 1)
        published = run.out / f"{run.stem}.kicad_pcb"
        self.assertEqual(sha256_of(published), sha256_of(self.accepted))
        record = result.run
        said = record["returned_accepted_placement"]
        self.assertEqual((said["last_stage"], said["judged_again"], said["open_rows"], said["refusal_read"]),
                         ("not started", False, "written for this board", []))
        self.assertIn("the last stage is not started: 800 s of the time limit are left and its own end needs 930 s", said["why"])
        self.assertEqual(record["plan_of_the_last_stage"]["start"], False)
        # the open connections are the accepted board's own, each with its row (HR-OUT-04)
        self.assertEqual((record["connections_open"], len(run.open_nets)), (self.open_accepted, self.open_accepted))
        for row in run.open_nets:
            self.assertTrue(row["blocker_class"] and row["fix_1"] and row["fix_2"], row)
            self.assertIn("not laid: the last stage is not started", row["blocker"])
        self.assertFalse(any({row["end_a"], row["end_b"]} == {"C2.1", "C3.1"} for row in run.open_nets))
        self.assertIsNotNone(run.rows_for_open)                  # a net only KiCad's report names would get its row
        log = (run.out / "log.txt").read_text(encoding="utf-8")
        self.assertEqual(log.count(THE_RESULT_IS), 1, log)
        self.assertIn(THE_RESULT_IS + " BEFORE THE LAST STAGE", (run.out / "report.md").read_text(encoding="utf-8"))

    def test_with_time_for_its_end_the_stage_runs_and_is_told_the_number(self):
        run, begun = self.staged("started", 3000.0, True)
        self.assertEqual((begun, run.options["judgement_s"]), (1, 300.0))
        self.assertEqual(run.facts["placement"]["the_judge_on_the_blocks"]["judged_in_s"], 300.0)     # run.json says it
        self.assertNotIn("returned_accepted_placement", run.facts)
        self.assertEqual(run.facts["plan_of_the_last_stage"]["start"], True)
        self.assertEqual(run._candidate["board"].parent.name, "result_3")      # the stage's own board, as it ended

    def test_with_the_switch_off_the_stage_runs_as_ever_and_is_told_nothing(self):
        run, begun = self.staged("off_staged", 800.0, False)
        self.assertEqual(begun, 1)
        self.assertNotIn("judgement_s", run.options)
        self.assertNotIn("plan_of_the_last_stage", run.facts)
        self.assertNotIn("judged_in_s", run.facts["placement"]["the_judge_on_the_blocks"])     # off: run.json as it was

    def test_without_an_accepted_board_the_stage_runs_whatever_is_left(self):
        run, begun = self.staged("no_accepted", 800.0, True, verdict=harness.REFUSED_AT_THE_END, on_the_placed="refused")
        self.assertEqual((begun, run.options["judgement_s"]), (1, 300.0))
        self.assertEqual(run.facts["plan_of_the_last_stage"]["start"], True)       # (what follows is B-512's end, as ever)
        self.assertNotIn("returned_accepted_placement", run.facts)


class TestTheStageIsTold(unittest.TestCase):
    """pcbx.route.run._known_judgement: the stage's own side of the plan - and what BUILDER-B asked of it (2026-12-10):
    anything but a positive number is `not told`; ONE log line and `judgement_told_s` in run.json; the larger of the
    two rounds stands once the stage has learnt its own first judgement."""

    def scene(self, limit):
        lines, facts = [], {}
        run = SimpleNamespace(options={"time_limit": limit}, log=lines.append, fact=lambda **told: facts.update(told))
        clock = route_run._Clock(run)
        clock.hold_back(8.0)                                 # KiCad's check of the input took 8 s
        return clock, run, lines, facts

    def test_it_holds_back_as_after_a_judgement_of_its_own(self):
        clock, run, lines, facts = self.scene(3600.0)
        self.assertEqual(clock.reserve, 60.0)                # the guess: 20 s + five checks
        self.assertEqual(route_run._known_judgement(clock, {"judgement_s": 353.0}, run), 353.0)
        self.assertEqual(clock.reserve, 1089.0)              # 30 s + three judgements
        self.assertEqual(facts, {"judgement_told_s": 353.0})
        self.assertEqual(len(lines), 1)
        self.assertIn("told that one judgement of this board took 353 s before this stage", lines[0])
        self.assertIn("1089 s are held back for the end from the start, where the check of the input gave 60 s", lines[0])
        clock, run, lines, facts = self.scene(1000.0)        # at most half of the limit
        self.assertEqual(route_run._known_judgement(clock, {"judgement_s": 353}), 353.0)        # (nobody to tell: silent)
        self.assertEqual((clock.reserve, lines, facts), (500.0, [], {}))

    def test_anything_but_a_positive_number_is_not_told(self):
        clock, run, lines, facts = self.scene(3600.0)
        self.assertIsNone(route_run._known_judgement(clock, {"time_limit": 3600.0}, run))       # no key
        for told in (None, 0, 0.0, -5.0, "353", b"353", [353.0], {"s": 353.0}, True, False, float("nan"), float("inf"),
                     -float("inf"), 10 ** 400, object()):
            with self.subTest(told=repr(told)[:30]):
                self.assertIsNone(route_run._known_judgement(clock, {"judgement_s": told}, run))
        self.assertEqual((clock.reserve, lines, facts), (60.0, [], {}))

    def test_one_line_and_the_fact_also_where_the_number_moves_nothing(self):
        clock, run, lines, facts = self.scene(3600.0)        # a judgement the guess already covers: 30 + 3 x 5 < 60
        self.assertEqual(route_run._known_judgement(clock, {"judgement_s": 5.0}, run), 5.0)
        self.assertEqual((clock.reserve, facts), (60.0, {"judgement_told_s": 5.0}))
        self.assertEqual(len(lines), 1)
        self.assertIn("took 5 s before this stage", lines[0])
        self.assertIn("the 60 s held back by the check of the input cover it and stand", lines[0])
        clock, run, lines, facts = self.scene(None)          # no time limit: no end to hold anything back for
        self.assertEqual(route_run._known_judgement(clock, {"judgement_s": 353.0}, run), 353.0)
        self.assertEqual((clock.reserve, facts), (0.0, {"judgement_told_s": 353.0}))
        self.assertEqual(len(lines), 1)
        self.assertIn("without a time limit nothing is held back", lines[0])

    def test_the_larger_of_the_two_rounds_stands(self):
        clock, run, lines, facts = self.scene(3600.0)
        route_run._known_judgement(clock, {"judgement_s": 353.0}, run)
        clock.learn(235.0)                                   # the stage's own first judgement took less: what was told stands
        self.assertEqual(clock.reserve, 1089.0)
        clock.learn(400.0)                                   # ... and more: its own stands
        self.assertEqual(clock.reserve, 1230.0)
        clock, run, lines, facts = self.scene(3600.0)
        route_run._known_judgement(clock, {"judgement_s": 100.0}, run)
        self.assertEqual(clock.reserve, 330.0)
        clock.learn(353.0)
        self.assertEqual(clock.reserve, 1089.0)


if __name__ == "__main__":
    unittest.main()
