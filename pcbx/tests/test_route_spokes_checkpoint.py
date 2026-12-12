"""
B-324 (switch V2-ROUTE-SPOKES-AT-CHECKPOINT; it presupposes L-722) - the pads the input brought starved get their manual
spokes WHEN THE CHECKPOINT IS MADE, not at the run's end (pcbx.route.run._spokes_at_the_checkpoint).

system76_launch.route, 2026-12-09: with a quick judge the run lays copper until the time it held back is used up by
its last settle, and the step of the end (`_spoke_the_rest`: 1.5 judgements + 20 s of the board with all its copper)
finds 50 s where it needs 321 - 4 starved thermals published where v1.0.0 has none. Asked on the checkpoint the step
costs one judgement of the board at its smallest, and the spokes are in every board the run can still end with.

What is held here, with stand-ins (no board, no KiCad, no clock - the mend moves a step, it plans no time):
  * a checkpoint without a starved pad, or a board the judge did not accept: nothing is asked - not even the switch;
  * with the switch off, or without L-722: the step is not asked;
  * with both: `_spoke_the_rest` is asked ONCE, with the stage's own arguments and the checkpoint's settle; what it
    gives back is what the checkpoint is made of; where it gives nothing the accepted board stands; run.json says which;
  * `lay` asks it behind the settle of the critical nets, before the ways out are laid back and before the checkpoint
    is made.
    python -m unittest pcbx.tests.test_route_spokes_checkpoint
"""
import inspect
import types
import unittest
from unittest import mock

from pcbx.route import run as route_run

SWITCH = "V2-ROUTE-SPOKES-AT-CHECKPOINT"


def settled(starved: int, ok: bool = True, longest: float = 107.0, **more) -> dict:
    """A settle as `_settle` gives it: the judge's verdict with KiCad's count of starved thermal reliefs."""
    errors = {"starved_thermal": starved} if starved else {}
    return {"verdict": {"ok": ok, "breaks": [], "drc": {"after": {"errors_by_type": errors, "unconnected": 765}}},
            "longest": longest, "router": "the router", "board": "the board", "target": "result_0/board.kicad_pcb", **more}


class TheSpokesAtTheCheckpoint(unittest.TestCase):
    def setUp(self):
        self.lines = []
        self.run = types.SimpleNamespace(log=self.lines.append)
        self.state = {}
        self.asked = []

    def ask(self, early: dict, on=(), step=None):
        """`_spokes_at_the_checkpoint` with the switches of `on` and `_spoke_the_rest` standing in (`step`: what it gives)."""
        def switch(change: str) -> bool:
            self.asked.append(change)
            return change in on

        with mock.patch("pcbx.improve.on", side_effect=switch), \
                mock.patch.object(route_run, "_spoke_the_rest", return_value=step) as rest:
            out = route_run._spokes_at_the_checkpoint(self.run, "router", "board", "pristine", "before", {"nets": {}}, {"GND": 3.0},
                                                      {"layers": []}, "jlcpcb", ("U1",), self.state, early)
        return out, rest

    def test_the_switch_has_its_v2_name(self):
        self.assertEqual(route_run.SPOKES_AT_CHECKPOINT, SWITCH)

    def test_a_checkpoint_without_a_starved_pad_asks_nothing_not_even_the_switch(self):
        early = settled(0)
        out, rest = self.ask(early, on=(SWITCH, "L-722"))
        self.assertIs(out, early)
        rest.assert_not_called()
        self.assertEqual(self.asked, [])                     # run.json's `used` is what it was
        self.assertEqual((self.state, self.lines), ({}, []))

    def test_a_board_the_judge_did_not_accept_asks_nothing(self):
        early = settled(4, ok=False)
        out, rest = self.ask(early, on=(SWITCH, "L-722"))
        self.assertIs(out, early)
        rest.assert_not_called()
        self.assertEqual(self.asked, [])

    def test_with_the_switch_off_the_step_stays_at_the_runs_end(self):
        early = settled(4)
        out, rest = self.ask(early, on=("L-722",))
        self.assertIs(out, early)
        rest.assert_not_called()
        self.assertEqual(self.asked, [SWITCH])               # asked where there is something to do, and off
        self.assertEqual((self.state, self.lines), ({}, []))

    def test_without_l_722_there_is_no_step_to_ask(self):
        early = settled(4)
        out, rest = self.ask(early, on=(SWITCH,))
        self.assertIs(out, early)
        rest.assert_not_called()
        self.assertEqual(self.asked, [SWITCH, "L-722"])

    def test_with_it_the_step_is_asked_once_on_the_accepted_board_and_the_checkpoint_is_made_of_what_comes_back(self):
        early = settled(4, longest=107.0)
        spoked = settled(0, longest=131.0, spokes=[{"pads": ["C17.2", "C19.2", "LM4.4", "U14.3"]}])
        out, rest = self.ask(early, on=(SWITCH, "L-722"), step=spoked)
        self.assertIs(out, spoked)
        rest.assert_called_once_with(self.run, "router", "board", "pristine", "before", {"nets": {}}, {"GND": 3.0}, {"layers": []},
                                     "jlcpcb", ("U1",), self.state, early, longest=107.0)
        said = self.state["spokes_early"]
        self.assertEqual((said["kept"], said["starved_before"], said["starved_after"]), (True, 4, 0))
        self.assertGreaterEqual(said["seconds"], 0.0)
        self.assertEqual(len(self.lines), 1)
        self.assertIn("the checkpoint is made of the board WITH these spokes (4 -> 0 starved thermal relief(s))", self.lines[0])
        self.assertIn(SWITCH, self.lines[0])

    def test_spokes_that_went_again_leave_the_accepted_board_as_the_checkpoint(self):
        early = settled(4)
        out, rest = self.ask(early, on=(SWITCH, "L-722"), step=None)
        self.assertIs(out, early)
        self.assertEqual(rest.call_count, 1)
        said = self.state["spokes_early"]
        self.assertEqual((said["kept"], said["starved_before"], said["starved_after"]), (False, 4, 4))
        self.assertEqual(len(self.lines), 1)
        self.assertIn("are not kept: the checkpoint is the board as the judge accepted it, and the run's end asks once more", self.lines[0])

    def test_some_pads_served_and_some_left_is_kept_and_said(self):
        out, _rest = self.ask(settled(5), on=(SWITCH, "L-722"), step=settled(1))
        self.assertEqual(_starved(out), 1)
        self.assertEqual((self.state["spokes_early"]["starved_before"], self.state["spokes_early"]["starved_after"]), (5, 1))


def _starved(a_settle: dict) -> int:
    return route_run._starved_left(a_settle["verdict"])


class WhereLayAsksIt(unittest.TestCase):
    def test_behind_the_settle_of_the_critical_nets_before_the_ways_out_come_back_and_before_the_checkpoint_is_made(self):
        source = inspect.getsource(route_run.lay)
        settle = source.index("early = _settle(")
        spokes = source.index("early = _spokes_at_the_checkpoint(")
        back = source.index("_ways_out_back(run, router, board, state, aside)")
        made = source.index('state["checkpoint"] = {')
        self.assertTrue(settle < spokes < back < made, (settle, spokes, back, made))
        self.assertEqual(source.count("_spokes_at_the_checkpoint("), 1)

    def test_run_json_says_it_only_where_it_was_asked(self):
        source = inspect.getsource(route_run.lay)
        self.assertIn('**({"spokes_early": state["spokes_early"]} if state.get("spokes_early") else {})', source)


if __name__ == "__main__":
    unittest.main()
