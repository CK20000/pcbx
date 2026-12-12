"""
CARRIED OVER FROM v1 BY C-803 (pcbx v2): v1's task B-328, its builder's test file of 2026-12-03 as it was left (11
tests green there with its run.py; its rows were never run). ONE THING IS CHANGED: the switch has its v2 name,
V2-L737 (v1: L-737 - the swarm tool keeps a `V2-` name, the coordinator's word of 2026-12-09).

B-328 (switch V2-L737) - the settle's round that takes ALL new copper off is counted at what an emptied board's
judgement takes: pcbx.route.run._settle, _all_off_seconds, _all_off_said.

Without an accepted board to fall back to, the tree calls a round the LAST one - everything the run laid goes - when
less than two rounds as long as the longest are left (left < 3.0 * longest + 40.0). But the board that is judged then
has none of the run's copper, and its fill and judgement take what one check of the input took: foc_g431.route,
2026-12-03 under 97 % load - 742 s asked (3 x 234 + 40), 683 s left at the first refusal, all 283 items of 25 nets went
for three named breaks, and the judgement of the emptied board took 21 s; esc_rev1.route - 862 s asked, 721 s left, 117
items for 2 named, the emptied board judged in 18 s. Tested here is the decision, with stand-ins for KiCad, the judge,
the take-off and the clock (a judgement of the board with copper takes 234 s, a check of the input 16 s - foc's):
  * with the switch off the tree's rule, word for word, and the switch is not even asked where it cannot decide (an
    accepted board to fall back to, no time limit, time enough for two rounds);
  * with it, between the new threshold (1.5 x longest + 20 + 1.5 x check + 20 = 415 s) and the old one (742 s) a NORMAL
    round is asked - the copper the judge names goes, not everything - and the log and run.json say so;
  * under the new threshold the round is the last one, as before;
  * where a round with copper no longer fits (371 s) but the judgement of the emptied board does (44 s), the all-off
    round is asked - the tree returns the input there;
  * where not even that fits, the refusal stands as before;
  * a board whose own judgement is as quick as its input's check keeps the tree's thresholds;
  * what a bought round took is written down when its judgement is back, and the end's spokes say that price where the
    time for them is not there.

No KiCad is needed.
"""
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from pcbx.route import run as route_run

LONGEST, CHECK = 234.0, 16.0                 # foc_g431.route under load: a round with copper, a check of the input
NORMAL = 1.5 * LONGEST + 20.0                # 371 s
EMPTY = 1.5 * CHECK + 20.0                   # 44 s
REFUSED = {"ok": False, "breaks": [{"rule": "HR-OUT-03", "findings": 2, "detail": "track_dangling 0 -> 2", "uuids": ["a", "b"]}]}
ACCEPTED = {"ok": True, "breaks": []}


class TheRoundThatTakesEverythingOff(unittest.TestCase):
    def setUp(self):
        self.now = 1000.0                                                 # the stand-in clock: only a judgement takes time
        self.limit_ends = None                                            # when the time limit ends, on that clock
        self.judged = []
        self.takes = []
        self.verdicts = [REFUSED, ACCEPTED]
        self.judgement_takes = [LONGEST, CHECK]                           # the board with copper, then the emptied board
        self.run = mock.Mock()
        self.run.scratch.side_effect = lambda name: Path("scratch") / name
        self.run.time_left.side_effect = lambda: None if self.limit_ends is None else self.limit_ends - self.now
        self.run.judge.side_effect = self.judge
        self.router = mock.Mock()
        self.router.laid = []                                             # (the sweep, the mend and the flags have nothing to do)
        self.board = mock.Mock()
        self.board.path.name = "b.kicad_pcb"
        self.board.copper_zones = []
        self.board.save.side_effect = lambda path: Path(path)
        self.state = {"clock": SimpleNamespace(check_seconds=CHECK, left_for_mending=lambda: 1.0e9)}
        patches = [mock.patch.object(route_run.time, "time", side_effect=lambda: self.now),
                   mock.patch.object(route_run.teardrops_module, "unflag", return_value=[]),
                   mock.patch.object(route_run.teardrops_module, "flag", return_value={"items": []}),
                   mock.patch.object(route_run.kicad, "copy_project_context"),
                   mock.patch.object(route_run.kicad, "refill_zones"),
                   mock.patch.object(route_run, "_new_items", return_value={"tracks": ["a", "b", "c"], "vias": [], "zones": []}),
                   mock.patch.object(route_run, "_spokes", return_value={"pads": [], "items": 0, "answered": False}),
                   mock.patch.object(route_run, "_take_off", side_effect=self.take_off)]
        for patch in patches:
            patch.start()
        self.addCleanup(lambda: [patch.stop() for patch in patches])

    def judge(self, *_arguments, **_named):
        self.now += self.judgement_takes[min(len(self.judged), len(self.judgement_takes) - 1)]
        self.judged.append(self.now)
        return self.verdicts[min(len(self.judged) - 1, len(self.verdicts) - 1)]

    def take_off(self, *_arguments, last=False, until=None, fall_back=False, **_named):
        self.takes.append({"last": last, "until": until, "fall_back": fall_back, "at": self.now})
        return {"items": 3 if last else 2, "nets": ["A"], "by": "everything" if last else "what the judge names"}

    def settle(self, left_at_the_refusal, on=True):
        """One call of the settle; `left_at_the_refusal`: the seconds of the time limit that are left when the first
        judgement - of the board with copper, refused - is back (None: a run without a time limit)."""
        if left_at_the_refusal is not None:
            self.limit_ends = self.now + self.judgement_takes[0] + left_at_the_refusal
        with mock.patch("pcbx.improve.on", side_effect=lambda change: on and change == "V2-L737") as asked:
            result = route_run._settle(self.run, self.router, self.board, mock.Mock(), None, {}, {}, {}, "jlcpcb", (), self.state)
        self.asked = [call.args[0] for call in asked.call_args_list]
        return result

    def said(self) -> str:
        return " | ".join(str(call.args[0]) for call in self.run.log.call_args_list)

    # ---------------------------------------------------------------------------------------- the tree's rule
    def test_with_the_switch_off_a_late_first_refusal_empties_the_run_as_the_tree_does(self):
        result = self.settle(683.0, on=False)                             # foc: 683 s left, 742 s asked for two rounds
        self.assertEqual([take["last"] for take in self.takes], [True])   # everything the run laid goes
        self.assertEqual(self.asked, ["V2-L737"])                           # asked: here it could decide
        self.assertTrue(result["verdict"]["ok"])
        self.assertNotIn("all_off_guard", self.state)
        self.assertNotIn("V2-L737", self.said())
        self.assertEqual(self.takes[0]["until"], self.takes[0]["at"] + 683.0 - NORMAL)   # as the tree counts it

    def test_the_switch_is_not_asked_where_it_cannot_decide(self):
        self.settle(800.0)                                                # time for two rounds of 371 s: a normal round anyway
        self.assertEqual(([take["last"] for take in self.takes], self.asked), ([False], []))
        self.setUp()
        self.settle(None)                                                 # no time limit
        self.assertEqual(([take["last"] for take in self.takes], self.asked), ([False], []))
        self.setUp()
        self.state["checkpoint"] = {"target": "accepted before"}          # a board to fall back to: never the all-off round
        self.settle(683.0)
        self.assertEqual(([(take["last"], take["fall_back"]) for take in self.takes], self.asked), ([(False, True)], []))
        self.assertNotIn("all_off_guard", self.state)

    # ---------------------------------------------------------------------------------------- with the switch
    def test_between_the_new_and_the_old_threshold_a_normal_round_is_asked(self):
        """Accept (1) - on the tree's file this fails: everything is taken off there."""
        self.judgement_takes = [LONGEST, 120.0]                           # the board with the named copper off: judged in 120 s
        result = self.settle(683.0)
        self.assertEqual([take["last"] for take in self.takes], [False])  # the copper the judge names, not everything
        self.assertTrue(result["verdict"]["ok"])
        self.assertEqual(self.takes[0]["until"], self.takes[0]["at"] + 683.0 - NORMAL - EMPTY)   # the all-off round has to fit after it
        event, = self.state["all_off_guard"]
        self.assertEqual((event["what"], event["left_s"], event["longest_s"], event["tree_asks_s"], event["asked_s"]),
                         ("a normal round where the tree's rule takes everything off", 683.0, 234.0, 742.0, NORMAL + EMPTY))
        self.assertEqual((event["seconds"], event["accepted"]), (120.0, True))            # what the round it bought took
        self.assertNotIn("decided_at", event)
        self.assertIn("V2-L737: 683 s of the time limit are left - less than the 742 s of two rounds as long as the longest (234 s), "
                      "enough for one of them and the judgement of the emptied board after it (371 + 44 s): the copper the judge "
                      "names goes, not everything the run laid", self.said())

    def test_just_at_the_new_threshold_a_normal_round_and_just_under_it_the_last_one(self):
        self.settle(NORMAL + EMPTY)
        self.assertEqual([take["last"] for take in self.takes], [False])
        self.setUp()
        self.settle(NORMAL + EMPTY - 1.0)
        self.assertEqual([take["last"] for take in self.takes], [True])   # the last round, as the tree's rule has it
        self.assertNotIn("all_off_guard", self.state)                     # nothing to say: the tree does the same
        self.assertEqual(self.takes[0]["until"], self.takes[0]["at"] + NORMAL + EMPTY - 1.0 - NORMAL)

    def test_a_second_refusal_after_the_bought_round_still_gets_its_all_off_round(self):
        self.verdicts = [REFUSED, REFUSED, ACCEPTED]
        self.judgement_takes = [LONGEST, 200.0, CHECK]
        self.settle(683.0)                                                # 683 -> a normal round (200 s) -> 483 s left: one more
        self.assertEqual([take["last"] for take in self.takes], [False, False])
        self.assertEqual([(event["seconds"], event["accepted"]) for event in self.state["all_off_guard"]], [(200.0, False), (CHECK, True)])
        self.setUp()
        self.verdicts = [REFUSED, REFUSED, ACCEPTED]
        self.judgement_takes = [LONGEST, 230.0, CHECK]
        result = self.settle(620.0)                                       # 620 -> a normal round (230 s) -> 390 s left: under 415,
        self.assertEqual([take["last"] for take in self.takes], [False, True])   # over 371 - everything goes, as the tree's last round
        self.assertEqual((result["verdict"]["ok"], result["out_of_time"]), (True, False))
        self.assertEqual([event["what"] for event in self.state["all_off_guard"]],
                         ["a normal round where the tree's rule takes everything off"])
        self.assertEqual((self.state["all_off_guard"][0]["seconds"], self.state["all_off_guard"][0]["accepted"]), (230.0, False))

    def test_a_bought_round_that_took_longer_than_the_first_still_leaves_the_all_off_round(self):
        self.verdicts = [REFUSED, REFUSED, ACCEPTED]
        self.judgement_takes = [LONGEST, 300.0, CHECK]                    # the longest round is 300 s now: one more takes 470 s
        result = self.settle(683.0)                                       # 383 s left: no round with copper fits, the all-off round does
        self.assertEqual([take["last"] for take in self.takes], [False, True])
        self.assertEqual((result["verdict"]["ok"], result["out_of_time"]), (True, False))
        self.assertEqual([event["what"] for event in self.state["all_off_guard"]],
                         ["a normal round where the tree's rule takes everything off",
                          "the all-off round where the tree's rule returns the input"])

    def test_where_a_round_with_copper_no_longer_fits_the_all_off_round_is_asked(self):
        """Accept (2): the tree returns the input there."""
        result = self.settle(200.0)                                       # under 371 s, over 44 s
        self.assertEqual([take["last"] for take in self.takes], [True])
        self.assertEqual((result["verdict"]["ok"], result["out_of_time"]), (True, False))
        event, = self.state["all_off_guard"]
        self.assertEqual((event["what"], event["seconds"], event["accepted"]),
                         ("the all-off round where the tree's rule returns the input", CHECK, True))
        self.assertIn("V2-L737: 200 s of the time limit are left - a round with copper no longer fits (371 s), the judgement of the "
                      "emptied board does (44 s): everything the run laid goes and the judge is asked once more", self.said())
        # the tree, and the switch off: no time for another fill and judgement - the refusal stands, the input is returned
        self.setUp()
        result = self.settle(200.0, on=False)
        self.assertEqual((self.takes, result["verdict"]["ok"], result["out_of_time"]), ([], False, True))
        self.assertIn("refused by the judge and 200 s of the time limit left (one more judgement takes about 371 s): the input is "
                      "returned without the copper of this run", self.said())

    def test_where_not_even_the_emptied_boards_judgement_fits_the_refusal_stands(self):
        result = self.settle(EMPTY - 1.0)
        self.assertEqual((self.takes, result["verdict"]["ok"], result["out_of_time"]), ([], False, True))
        self.assertIn("refused by the judge and 43 s of the time limit left (one more judgement takes about 44 s): the input is "
                      "returned without the copper of this run", self.said())
        self.assertNotIn("all_off_guard", self.state)

    def test_a_board_judged_as_quickly_as_its_input_keeps_the_trees_thresholds(self):
        self.state["clock"].check_seconds = 400.0                         # the first KiCad call of a run can be the slowest
        self.settle(683.0)
        self.assertEqual([take["last"] for take in self.takes], [True])   # never more than a round with copper: 742 s, as the tree
        self.setUp()
        self.state["clock"].check_seconds = 0.0                           # no measure of an emptied board's judgement
        self.settle(683.0)
        self.assertEqual([take["last"] for take in self.takes], [True])
        self.assertNotIn("all_off_guard", self.state)


class ThePriceIsSaidWhereItIsPaid(unittest.TestCase):
    """Accept (3): a normal round the guard buys can cost the seconds the end's spokes (L-722) then lack."""

    def left_without_the_time(self, state):
        run = mock.Mock()
        run.time_left.return_value = 100.0
        settled = {"verdict": {"ok": True, "breaks": [], "drc": {"after": {"errors_by_type": {"starved_thermal": 2}, "unconnected": 18}},
                               "after_report": "none.json", "after_filled_board": "none.kicad_pcb"},
                   "target": "accepted.kicad_pcb", "longest": LONGEST}
        with mock.patch("pcbx.improve.on", return_value=False):
            result = route_run._spoke_the_rest(run, mock.Mock(), mock.Mock(), mock.Mock(), None, {}, {}, {}, "jlcpcb", (), state, settled)
        self.assertIsNone(result)
        return state["spokes_left"], run.log.call_args.args[0]

    def test_the_spokes_say_what_the_bought_rounds_took(self):
        events = [{"judgement": 1, "what": "a normal round where the tree's rule takes everything off", "seconds": 240.0, "accepted": True},
                  {"judgement": 2, "what": "the all-off round where the tree's rule returns the input", "seconds": 20.0, "accepted": True}]
        left, said = self.left_without_the_time({"asked": 2, "all_off_guard": events})
        price = " - 240 s went into 1 round(s) the settle asked where the tree's rule takes everything off (V2-L737)"
        self.assertEqual(left["why"], "100 s of the time limit were left and the spokes with one more judgement take about 371 s" + price)
        self.assertEqual((left["kept"], left["rounds_bought_s"]), (False, 240.0))
        self.assertTrue(said.endswith("the board stands as it is" + price), said)

    def test_without_a_bought_round_the_words_are_the_trees(self):
        left, said = self.left_without_the_time({"asked": 2})
        self.assertEqual(left["why"], "100 s of the time limit were left and the spokes with one more judgement take about 371 s")
        self.assertNotIn("rounds_bought_s", left)
        self.assertTrue(said.endswith("the board stands as it is"), said)


if __name__ == "__main__":
    unittest.main()
