"""
CARRIED OVER FROM v1 BY C-802 (pcbx v2): v1's task B-354, its builder's test file of 2026-12-05 as it was left (green
there with its run.py, never run on a row). ONE THING IS CHANGED: the switch has its v2 name, V2-L752 (v1: L-752 - the
swarm tool keeps a `V2-` name, the coordinator's word of 2026-12-09). The fixtures it reads
(pcbx.tests.test_route_unexplained, B-341's) are byte for byte v1's in this tree.

B-354 (switch V2-L752, on top of L-742) - a net that lost its copper for a finding of KiCad that names NO copper is laid
again ONCE by the mend, clear of the places KiCad named, although it is not more open than on the input
(pcbx.route.run._mend).

K-504, multichannel_mixer.route: judgement 2 at 145 s of 1800 is refused for ONE starved thermal; `_take_off` takes 31
items of +12V, /CH1/OUT and GND (the adoption gate's piece), the board without them is accepted at 210 s and the run
ends at 215 s with 6 connections open. With L-742 those nets are handed to the mend with the places KiCad named
(state["clear_of"]) - and `_mend` does not take them: it takes a net that has MORE open connections than on the input
or that the router counts as joined, and a net that merely lost its copper is neither (with L-742 the row published
K-504's bytes). h743_fc.route and public_motormonster.route lose 7 and 3 connections the same way.

Tested here - no KiCad: small boards, a real router, reports written by hand, stand-ins for KiCad's fill, the judge and
the adoption gate (the fixtures of pcbx.tests.test_route_unexplained, B-341's):
  * THE CHOICE (`_mend`): a net of state["clear_of"] that is as open as on the input is not taken today; with the switch
    it is laid again, clear of the place, and stands in state["laid_again"]; when its copper has gone a second time it
    is NOT taken again and the switch is not asked again; a net refused for its current, or whose last mend joined
    nothing, is not laid and the switch is not asked for it; where nothing
    was handed over, or the handed net is not open, or the choice of today takes the net anyway, the switch is not
    asked;
  * THE CIRCLE (`_settle` as a whole): with L-742 alone the mixer's figure - one take-off, no mend, the board accepted
    WITHOUT the connection; with V2-L752 as well - one take-off, one mend clear of the place, the board accepted WITH
    it; and where the judge refuses the second laying too, THAT copper goes first (whatever the gate could blame),
    nothing is laid a third time and the run ends as it does today, two judgements later; where two more judgements
    do not fit (the time, or late in the settling) the net is left as today and the switch is not asked.
"""
import json
import shutil
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from pcbx.board import Board
from pcbx.designrules import Rules
from pcbx.route import run as route_run
from pcbx.route.core import Router, Transaction
from pcbx.tests.test_route_core import tiny_board
from pcbx.tests.test_route_unexplained import edge_distance, reports


def these(*switches):
    """pcbx.improve.on with exactly these switches on; `.asked` of what it returns lists what was asked."""
    asked = []

    def switch(name):
        asked.append(name)
        return name in switches

    patch = mock.patch("pcbx.improve.on", side_effect=switch)
    patch.asked = asked
    return patch


class TheChoiceOfTheMend(unittest.TestCase):
    """`_mend` on a small board whose net A had ONE open connection when the stage began, was joined by this run and has
    no copper now - a take-off removed it for a finding that names no copper, and handed the net over with the place."""

    def setUp(self):
        self.board = tiny_board([("P1", 11, 15, "A"), ("P2", 19, 15, "A")], "laid_again")
        self.addCleanup(shutil.rmtree, Path(self.board.path).parent, True)
        self.router = Router(self.board, Rules(self.board, None, None))
        self.router.results["A"] = {"net": "A", "connections": 1, "routed": 0, "open": 1, "tries": 1, "items": [],
                                    "reasons": ["taken off again: the judge refused the board with this copper"]}
        self.logged = []
        self.run = SimpleNamespace(log=self.logged.append, options={})
        self.place = (15.0, 15.0, "F.Cu")

    def state(self, **more) -> dict:
        return dict({"opens_before": {"A": 1}, "in_force": SimpleNamespace(pro=None, dru=None), "in_pad": False,
                     "clock": SimpleNamespace(left_for_mending=lambda: 100.0), "again_fits": True}, **more)

    def mend(self, state: dict, *switches):
        with these(*switches) as asked:
            again = route_run._mend(self.run, self.router, self.board.path, {}, state, 0)
        return again, asked.call_args_list

    def test_as_open_as_on_the_input_it_is_not_taken_today(self):
        state = self.state(clear_of={"A": [self.place]})
        again, asked = self.mend(state, "L-742")
        self.assertIsNone(again)                                           # the mixer's +12V: handed over, and left
        self.assertEqual([call.args[0] for call in asked], ["V2-L752"])      # asked - there is such a net - and off
        self.assertNotIn("laid_again", state)

    def test_with_the_switch_it_is_laid_again_once_and_clear_of_the_place(self):
        state = self.state(clear_of={"A": [self.place]})
        again, asked = self.mend(state, "L-742", "V2-L752")
        self.assertEqual((again["nets"], again["joined"]), (["A"], 1))
        self.assertEqual(state["laid_again"], {"A"})
        mender = again["router"]
        # what was laid is remembered until the judge has spoken: a refusal takes exactly this off first (`_settle`)
        self.assertEqual(state["laid_again_now"], sorted(item.uuid for item in mender.laid if item.net == "A"))
        self.assertTrue(state["laid_again_now"])
        self.assertEqual(len(mender.groups("A")), 1)
        on_its_layer = [item for item in mender.laid if type(item).__name__ == "Via" or item.layer == "F.Cu"]
        self.assertGreaterEqual(min(edge_distance(item, self.place) for item in on_its_layer), route_run.KICAD_REACH_MM - 1e-6)
        self.assertTrue([line for line in self.logged if "laid again once, clear of the places KiCad named (V2-L752)" in line])
        self.assertTrue([line for line in self.logged if "only clear of the 1 place(s) KiCad named" in line])     # L-742's guard
        # the copper goes a second time (the judge refused it again): the net is NOT taken again, the switch is not asked
        for item in list(mender.laid):
            again["board"].remove(item)
        route_run.ripup_module.refresh(mender)
        mender.results["A"] = dict(self.router.results["A"])
        with these("L-742", "V2-L752") as second:
            self.assertIsNone(route_run._mend(self.run, mender, self.board.path, {}, state, 1))
        self.assertEqual(second.call_args_list, [])

    def test_a_net_refused_for_its_current_is_not_laid(self):
        # nor a net whose last mend joined nothing: neither would be laid, so the switch is not asked for them and
        # they keep their one time
        for more in ({"refused_for_current": {"A"}}, {"mend_gave_nothing": {"A"}}):
            state = self.state(clear_of={"A": [self.place]}, **more)
            again, asked = self.mend(state, "L-742", "V2-L752")
            self.assertIsNone(again, more)
            self.assertEqual(asked, [], more)
            self.assertNotIn("laid_again", state, more)
            self.assertFalse([line for line in self.logged if "V2-L752" in line], more)

    def test_the_switch_is_not_asked_where_there_is_no_such_net(self):
        for state in (self.state(),                                        # nothing was handed over
                      self.state(clear_of={"B": [self.place]}),            # another net was
                      self.state(clear_of={"A": []}),                      # no place came with it
                      self.state(clear_of={"A": [self.place]}, laid_again={"A"}),           # it had its one time
                      self.state(clear_of={"A": [self.place]}, again_fits=False)):          # the two judgements do not fit
            again, asked = self.mend(state, "L-742", "V2-L752")
            self.assertIsNone(again, state)
            self.assertEqual(asked, [], state)
        # a net the choice of today takes anyway (more open than on the input) is laid as before, and nobody is asked
        state = self.state(clear_of={"A": [self.place]}, opens_before={"A": 0})
        again, asked = self.mend(state, "L-742", "V2-L752")
        self.assertEqual((again["nets"], again["joined"]), (["A"], 1))
        self.assertNotIn("V2-L752", [call.args[0] for call in asked])        # (the laying itself asks switches of its own)
        self.assertNotIn("laid_again", state)


class TheCircleWithANetThatWasOpenOnTheInput(unittest.TestCase):
    """`_settle` as a whole (stand-ins for KiCad's fill and for the judge): net A was OPEN when the stage began, this run
    joined it, and its copper starves the pad P3 - the judge refuses the board (HR-OUT-03, no copper named) as long as
    copper of A lies nearer than 1 mm to the pad; the adoption gate names nothing, the nearest copper goes."""

    PAD = (15.0, 16.0)

    def setUp(self):
        self.board = tiny_board([("P1", 11, 15, "A"), ("P2", 19, 15, "A"), ("P3", self.PAD[0], self.PAD[1], "B"),
                                 ("P4", 11, 19, "WALL"), ("P5", 12.5, 19, "WALL")], "circle_open")
        self.folder = Path(self.board.path).parent
        self.addCleanup(shutil.rmtree, self.folder, True)
        self.router = Router(self.board, Rules(self.board, None, None))
        transaction = Transaction(self.router)                             # the run's copper: A the straight way, past P3
        transaction.lay([
            {"kind": "track", "net": "A", "layer": "F.Cu", "start": (11.0, 15.0), "end": (19.0, 15.0), "width": 0.2},
            {"kind": "track", "net": "WALL", "layer": "F.Cu", "start": (11.0, 19.0), "end": (12.5, 19.0), "width": 0.2}])
        self.own = {item.uuid for item in transaction.commit()}
        self.judged = []
        self.logged = []
        self.always_starved = False
        self.verdict_files = reports(self.folder / "reports", new_pads=[("P3",) + self.PAD])
        self.run = SimpleNamespace(log=self.logged.append, deviation=lambda *args, **kwargs: None, options={},
                                   scratch=self.scratch, time_left=lambda: None, judge=self.judge)
        self.pristine = SimpleNamespace(dir=self.folder, name="tiny", pcb_path=self.board.path)

    def scratch(self, name: str) -> Path:
        folder = self.folder / "scratch" / name
        folder.mkdir(parents=True, exist_ok=True)
        return folder

    def judge(self, target, **_asked) -> dict:
        """The judge's stand-in: KiCad calls P3 starved while copper of A on its layer lies nearer to it than 1 mm -
        or, with `always_starved`, as long as A has any copper at all."""
        board = Board.load(target)
        of_a = [item for item in list(board.tracks) + list(board.vias) if item.net == "A"]
        near = [item for item in of_a if (type(item).__name__ == "Via" or item.layer == "F.Cu") and edge_distance(item, self.PAD) < 1.0]
        self.judged.append({"copper_of_a": len(of_a), "near": len(near)})
        if not (of_a if self.always_starved else near):
            return {"ok": True, "breaks": []}
        return dict(self.verdict_files, ok=False, breaks=[
            {"rule": "HR-OUT-03", "findings": 1, "detail": "1 violation type(s) with more DRC errors than in the input: "
             "starved_thermal 0 -> 1", "items": [], "nets": [], "uuids": [], "parts": []}])

    def settle(self, *switches) -> dict:
        self.router.laid = [item for item in list(self.board.tracks) + list(self.board.vias) if item.uuid in self.own]
        state = {"in_force": SimpleNamespace(pro=None, dru=None), "in_pad": False, "opens_before": {"A": 1, "WALL": 1},
                 "clock": SimpleNamespace(left_for_mending=lambda: 100.0), "planes": None, "brought": set(),
                 "checkpoint": {"judgement": 0}}

        def fill(laid, target):
            Path(target).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(laid, target)

        with these(*switches) as asked, mock.patch("pcbx.route.run.kicad.refill_zones", side_effect=fill), \
                mock.patch("pcbx.route.run.kicad.copy_project_context"), \
                mock.patch.object(route_run.teardrops_module, "unflag", return_value=[]), \
                mock.patch.object(route_run.teardrops_module, "flag", return_value={"items": []}), \
                mock.patch("pcbx.route.run._named_by_kicad", return_value=set()):
            settled = route_run._settle(self.run, self.router, self.board, self.pristine, None, {}, {}, {}, "jlcpcb", (), state)
        return dict(settled, state=state, asked=[call.args[0] for call in asked.call_args_list])

    def test_with_l_742_alone_the_net_goes_and_nobody_lays_it_again(self):
        settled = self.settle("L-742")
        self.assertTrue(settled["verdict"]["ok"])
        self.assertEqual((len(settled["taken_off"]), len(settled["mended"])), (1, 0))             # the mixer's figure
        self.assertEqual(settled["taken_off"][0]["clear_of"], ["A"])
        self.assertEqual([entry["near"] > 0 for entry in self.judged], [True, False])
        self.assertEqual(self.judged[-1]["copper_of_a"], 0)                # accepted WITHOUT the connection
        self.assertEqual(len(settled["router"].groups("A")), 2)
        self.assertNotIn("laid_again", settled["state"])
        self.assertEqual(settled["asked"].count("V2-L752"), 1)             # asked once, where there was such a net - and off

    def test_with_l_752_as_well_one_mend_clear_of_the_place_brings_it_back(self):
        settled = self.settle("L-742", "V2-L752")
        self.assertTrue(settled["verdict"]["ok"])
        self.assertEqual((len(settled["taken_off"]), len(settled["mended"])), (1, 1))
        self.assertEqual([entry["near"] > 0 for entry in self.judged], [True, False])             # as many judgements as before
        self.assertGreater(self.judged[-1]["copper_of_a"], 0)              # accepted WITH the connection
        self.assertEqual(len(settled["router"].groups("A")), 1)
        self.assertEqual(settled["state"]["laid_again"], {"A"})
        self.assertNotIn("laid_again_now", settled["state"])               # the judge has spoken: accepted
        on_its_layer = [item for item in settled["router"].laid if item.net == "A"
                        and (type(item).__name__ == "Via" or item.layer == "F.Cu")]
        self.assertGreaterEqual(min(edge_distance(item, self.PAD) for item in on_its_layer), route_run.KICAD_REACH_MM - 1e-6)
        json.dumps(settled["taken_off"])
        json.dumps(settled["mended"])

    def test_where_the_second_laying_is_refused_too_it_goes_again_and_nothing_is_laid_a_third_time(self):
        self.always_starved = True                                         # no way of A passes this judge
        settled = self.settle("L-742", "V2-L752")
        self.assertTrue(settled["verdict"]["ok"])
        self.assertEqual((len(settled["taken_off"]), len(settled["mended"])), (2, 1))             # off, laid again, off
        self.assertEqual([entry["copper_of_a"] > 0 for entry in self.judged], [True, True, False])  # two judgements more than today
        self.assertEqual(len(settled["router"].groups("A")), 2)            # the row ends as it does today
        self.assertEqual(settled["state"]["laid_again"], {"A"})
        # the second time it is not the gate that finds the copper (here it could blame nothing, and the refusal would
        # stand with a checkpoint behind it): what the mend had laid again goes first
        self.assertEqual(settled["taken_off"][1]["by"], "what the mend had laid again once (V2-L752)")
        self.assertEqual(settled["taken_off"][1]["nets"], ["A"])
        self.assertNotIn("laid_again_now", settled["state"])
        self.assertTrue([line for line in self.logged if "that the mend had laid again once (A; V2-L752) taken off again" in line])
        self.assertEqual(settled["asked"].count("V2-L752"), 1)

    def test_where_two_more_judgements_do_not_fit_the_net_is_left_as_today(self):
        self.run.time_left = lambda: 30.0                                  # a judgement more, not the three it may take
        settled = self.settle("L-742", "V2-L752")
        self.assertTrue(settled["verdict"]["ok"])
        self.assertEqual((len(settled["taken_off"]), len(settled["mended"])), (1, 0))
        self.assertFalse(settled["state"]["again_fits"])
        self.assertNotIn("laid_again", settled["state"])
        self.assertNotIn("V2-L752", settled["asked"])
        self.assertEqual(self.judged[-1]["copper_of_a"], 0)

    def test_without_l_742_nothing_is_handed_over_and_the_switch_is_not_asked(self):
        settled = self.settle("V2-L752")
        self.assertTrue(settled["verdict"]["ok"])
        self.assertEqual((len(settled["taken_off"]), len(settled["mended"])), (1, 0))
        self.assertNotIn("clear_of", settled["state"])
        self.assertNotIn("V2-L752", settled["asked"])


if __name__ == "__main__":
    unittest.main()
