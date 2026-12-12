"""
Task B-357, behind pcbx.improve.on("L-755") (off by default): A RUN THAT PLACES TELLS ITS LAST STAGE TO PROMISE A GROUND
PLANE ONLY WHERE IT IS ONE ON THE PLACED BOARD AS WELL (pcbx.place.run._promise_on_the_placed_board).

    python -m unittest pcbx.tests.test_place_promise -v

The last stage promises the judge the ground planes of its layer plan that it can keep and measures that on the fill of
the run's INPUT (D-194). The input of a run that places has its movable parts outside the board; their pads take the
ground of a plane wherever they are placed. video_4layer.place of K-504: In1.Cu 94.5 % on the input - promised -, about
83.7 % with its 177 parts placed, below 80 % with every net laid; the one judgement at the end named all 27 fast nets
(HR-SI-01) and the board with every net was lost. On the designer's placement of the same board (83.7 %) the stage
promises nothing, and the judge's own set of the board holds no plane.

* TestTheSwitch: the function alone - off: nothing is set and nothing said; on: `options["promise_on"] = "placed"` and
  one line of the log; the switch is asked only where parts were placed and the plan relies on a ground plane; an error
  is not the end of a run.
* TestTheHandOver: `_stage` of `pcbx all` on the fixture place_loop with everything but the hand-over standing in (the
  machinery of pcbx.tests.test_place_prejudge.TestNeverWithoutABoard, built in a folder of its own): the option is in the
  run's options AT THE MOMENT pcbx.route.run.lay is called, and only with the switch on.

What the stage does with the option is the stage's own (pcbx.route.run.lay): it is not tested here.
"""
import os
import shutil
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from pcbx import improve
from pcbx.place import run as run_module
from pcbx.tests import test_place_prejudge as prejudge        # the MODULE: its test classes are not to be found here again

ROOT = Path(__file__).resolve().parent.parent.parent
OUT = ROOT / "pcbx" / "_runs" / "c" / "promise_test"
NOTHING_KEPT = OUT / "nothing_kept.yaml"
SWITCH = "L-755"
# video_4layer as pcbx.layerplan derives it: an inner ground plane under the one layer for fast nets
PLANE = {"layers": [{"name": "F.Cu", "role": "signal", "reference": "In1.Cu"}, {"name": "In1.Cu", "role": "gnd_plane"},
                    {"name": "In2.Cu", "role": "power_regions"}, {"name": "B.Cu", "role": "signal_no_fast"}],
         "power_layer": "In2.Cu"}
# a two-layer board with its pour side under a pure signal layer (public_rp2040_minimal)
POUR = {"layers": [{"name": "F.Cu", "role": "signal", "reference": "B.Cu"}, {"name": "B.Cu", "role": "mixed"}], "power_layer": None}
# no ground the plan relies on (automation, stickhub ...): nothing is promised, with the switch or without
NO_GROUND = {"layers": [{"name": "F.Cu", "role": "signal"}, {"name": "B.Cu", "role": "signal"}], "power_layer": None}
TWO_POURS = {"layers": [{"name": "F.Cu", "role": "mixed", "reference": "B.Cu"}, {"name": "B.Cu", "role": "mixed", "reference": "F.Cu"}],
             "power_layer": None}


def switched(state: bool):
    """The switch L-755 on or off for a block of code. OFF MEANS OFF also on a tree that keeps the switch: the question
    is then asked with a file that keeps nothing (as pcbx/tests/test_place_planes.py asks)."""
    if state:
        return mock.patch.dict(os.environ, {"PCBX_TRY": SWITCH})
    NOTHING_KEPT.parent.mkdir(parents=True, exist_ok=True)
    if not NOTHING_KEPT.is_file():
        NOTHING_KEPT.write_text("kept: []\nreverted: []\noverrides: {}\n", encoding="utf-8")
    return mock.patch.dict(os.environ, {"PCBX_TRY": "", "PCBX_IMPROVEMENTS_FILE": str(NOTHING_KEPT)})


class TestTheSwitch(unittest.TestCase):
    def ask(self, state: bool, plan=PLANE, moved=("U1", "C2"), options=None):
        options = {} if options is None else options
        said = []
        with switched(state):
            did = run_module._promise_on_the_placed_board(options, plan, list(moved), said.append)
        return did, options, said

    def test_the_switch_is_the_one_of_the_task(self):
        self.assertEqual(run_module.PROMISE_ON_THE_PLACED_BOARD, SWITCH)

    def test_off_nothing_is_set_and_nothing_is_said(self):
        did, options, said = self.ask(False)
        self.assertEqual((did, options, said), (False, {}, []))

    def test_on_the_option_goes_to_the_last_stage_and_the_log_says_why(self):
        did, options, said = self.ask(True)
        self.assertIs(did, True)
        self.assertEqual(options, {"promise_on": "placed"})
        self.assertEqual(len(said), 1)
        self.assertIn(SWITCH, said[0])
        self.assertIn("2 parts were placed", said[0])
        self.assertIn("on the placed board as well", said[0])

    def test_what_else_the_options_hold_stays_as_it_is(self):
        held = {"time_limit": 600.0, "seed": 3, "classes": {"nets": {}}}
        did, options, _said = self.ask(True, options=dict(held))
        self.assertIs(did, True)
        self.assertEqual(options, {**held, "promise_on": "placed"})
        did, options, _said = self.ask(False, options=dict(held))
        self.assertEqual((did, options), (False, held))

    def test_a_pour_side_under_a_signal_layer_is_ground_the_plan_relies_on(self):
        self.assertEqual(self.ask(True, plan=POUR)[:2], (True, {"promise_on": "placed"}))

    def test_the_switch_is_asked_only_where_parts_were_placed_and_the_plan_relies_on_a_ground_plane(self):
        # where nothing can move the switch is not even asked: `used` of run.json stays as it is on such a run
        with mock.patch.object(run_module.improve, "on", side_effect=AssertionError("the switch is asked")) as asked:
            for plan, moved in ((PLANE, ()), (NO_GROUND, ("U1",)), (TWO_POURS, ("U1",)), (None, ("U1",)), ({}, ("U1",))):
                options, said = {}, []
                self.assertIs(run_module._promise_on_the_placed_board(options, plan, list(moved), said.append), False)
                self.assertEqual((options, said), ({}, []))
        self.assertEqual(asked.call_count, 0)
        with mock.patch.object(run_module.improve, "on", return_value=True) as asked:
            self.assertIs(run_module._promise_on_the_placed_board({}, PLANE, ["U1"]), True)        # no log: none is asked for
        asked.assert_called_once_with(SWITCH)

    def test_the_question_is_recorded_as_asked_where_it_is_asked(self):
        with switched(False), mock.patch.object(improve, "_used", []):
            run_module._promise_on_the_placed_board({}, NO_GROUND, ["U1"])
            self.assertNotIn(SWITCH, improve.used())
            run_module._promise_on_the_placed_board({}, PLANE, ["U1"])
            self.assertIn(SWITCH, improve.used())

    def test_an_error_is_not_the_end_of_a_run(self):
        for where in ("the switch", "the plan"):
            options, said = {"seed": 0}, []
            if where == "the switch":
                broken = mock.patch.object(run_module.improve, "on", side_effect=OSError("improvements.yaml cannot be read"))
            else:
                broken = mock.patch.object(run_module.layerplan_module, "carrying", side_effect=KeyError("name"))
            with switched(True), broken:
                did = run_module._promise_on_the_placed_board(options, PLANE, ["U1"], said.append)
            self.assertIs(did, False, where)
            self.assertEqual(options, {"seed": 0}, where)                    # the stage reads the input as before
            self.assertEqual(len(said), 1, where)
            self.assertIn("NOT SAID", said[0], where)
            self.assertIn(SWITCH, said[0], where)
            self.assertIn("OSError" if where == "the switch" else "KeyError", said[0], where)


class TestTheHandOver(unittest.TestCase):
    """`_stage` of `pcbx all` with a placer, a judge and a last stage that stand in: what the run's options hold at the
    moment the last stage is called."""

    @classmethod
    def setUpClass(cls):
        shutil.rmtree(OUT / "stage", ignore_errors=True)

        class Machinery(prejudge.TestNeverWithoutABoard):                    # a local class: no loader finds its tests
            pass

        with mock.patch.object(prejudge, "OUT", OUT / "stage"):                # ... and it builds in a folder of its own
            Machinery.setUpClass()
        cls.machinery = Machinery("test_a_last_stage_that_ends_on_an_accepted_board_is_left_as_it_ended")

    def stage(self, name: str, state: bool, plan: dict) -> dict:
        """-> what the last stage saw: the run's options and the parts handed to it, the run, what `_stage` returned."""
        helper = self.machinery
        run = helper.a_run(name)
        seen = {"run": run, "calls": 0}
        result = SimpleNamespace(
            outcome=SimpleNamespace(model=SimpleNamespace(thermal=None), parts=lambda: [],
                                    as_dict=lambda: {"placed": 5, "to_place": 5, "unplaced": [], "over_a_limit": [],
                                                     "break_a_hard_rule": []}),
            as_dict=lambda: {}, laid={"tracks": [helper.joint], "vias": []}, moved=sorted(helper.PLACES), blocks=[], fan_out=[],
            corridors=[], seconds=1.0)

        class Placed:
            def __init__(self, *arguments, **named):
                pass

            def run(self):
                return result

            def save(self, path):
                shutil.copyfile(helper.accepted, path)
                return Path(path)

        def prejudged(run, project, placed, laid, moved, classes, currents, judged_as, seed=0, keep=(), rules=None):
            accepted = helper.accept(run)
            notes = {"judgements": 2, "accepted": True, "nets_taken_off": [], "parts_taken_back": [],
                     "all_block_copper_taken_off": False, "anchors_not_taken_back": [], "last_resort": [],
                     "manual_spokes": [{"pad": "C2.1", "net": "+3V3", "layer": "F.Cu", "how": "a spoke of its own", "to": None,
                                        "tracks": 1}]}
            return accepted["board"], {"tracks": list(accepted["new_items"]["tracks"]), "vias": []}, list(moved), notes

        def last_stage(run, moved_parts=()):
            seen["calls"] += 1
            seen["options"] = dict(run.options)                               # as they are when the stage is called
            seen["moved"] = list(moved_parts)
            return helper.the_last_stage(run, prejudge.ACCEPTED_BY_THE_GATE)

        with switched(state), mock.patch.object(improve, "_used", []), \
                mock.patch.object(run_module.currents_module, "estimate", return_value={}), \
                mock.patch.object(run_module.currents_module, "write", side_effect=lambda currents, path: Path(path)), \
                mock.patch.object(run_module.layerplan_module, "plan", return_value=plan), \
                mock.patch.object(run_module.layerplan_module, "write", side_effect=lambda plan, path: Path(path)), \
                mock.patch.object(run_module.rules_module, "emit"), \
                mock.patch.object(run_module, "blocks_of", return_value={"order": [], "blocks": [], "corridors": [], "fixed": []}), \
                mock.patch.object(run_module.poses_module, "judged", return_value=False), \
                mock.patch.object(run_module.placer_module, "Placer", Placed), \
                mock.patch.object(run_module, "_silk", side_effect=lambda run, project, placed, moved: placed), \
                mock.patch.object(run_module, "_prejudge", side_effect=prejudged), \
                mock.patch("pcbx.route.run.lay", side_effect=last_stage), \
                mock.patch("pcbx.gate.judge", prejudge.Gate()):
            seen["summary"] = run_module._stage(run, finish=True)
            seen["asked"] = improve.used()
        seen["log"] = (run.out / "log.txt").read_text(encoding="utf-8")
        return seen

    def test_on_the_last_stage_is_called_with_the_option(self):
        seen = self.stage("on", True, PLANE)
        self.assertEqual(seen["calls"], 1)
        self.assertEqual(seen["options"].get("promise_on"), "placed")
        self.assertEqual(seen["moved"], sorted(self.machinery.PLACES))        # the parts that stand moved, as before
        self.assertEqual(seen["log"].count(f"({SWITCH};"), 1)
        self.assertIn("5 parts were placed", seen["log"])
        self.assertIn(SWITCH, seen["asked"])
        self.assertEqual(seen["summary"]["settle_rounds"], 5)                 # the stage's own summary comes back as it was

    def test_off_the_last_stage_is_called_as_before(self):
        seen = self.stage("off", False, PLANE)
        self.assertEqual(seen["calls"], 1)
        self.assertNotIn("promise_on", seen["options"])
        self.assertNotIn(SWITCH, seen["log"])
        self.assertEqual(seen["moved"], sorted(self.machinery.PLACES))
        self.assertEqual(seen["summary"]["settle_rounds"], 5)

    def test_a_board_whose_plan_relies_on_no_ground_asks_no_switch(self):
        seen = self.stage("no_ground", True, NO_GROUND)
        self.assertEqual(seen["calls"], 1)
        self.assertNotIn("promise_on", seen["options"])
        self.assertNotIn(SWITCH, seen["asked"])
        self.assertNotIn(SWITCH, seen["log"])

    def test_the_two_runs_differ_in_the_option_and_the_line_of_the_log_alone(self):
        on, off = self.stage("on_again", True, POUR), self.stage("off_again", False, POUR)
        differ = {key for key in set(on["options"]) | set(off["options"]) if on["options"].get(key) != off["options"].get(key)}
        self.assertEqual(differ, {"promise_on"})
        self.assertEqual(on["summary"], off["summary"])
        candidates = [seen["run"]._candidate for seen in (on, off)]
        self.assertEqual(candidates[0]["planes"], candidates[1]["planes"])    # what the stage promised is the stage's own


if __name__ == "__main__":
    unittest.main()
