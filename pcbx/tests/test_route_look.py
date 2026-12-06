"""
B-350 (switch L-724) - THE LOOK: the route stage judges the board as it stands ONCE while the other nets are still
being laid, so that its last judgement comes early enough to be answered (pcbx.route.run._left_with_a_look, _look).

K-504, video_4layer.route (limit 3600 s): the judge accepted the board with the critical nets after 454 s (one
judgement took 73 s, 249 s were held back for the end), the other nets were laid for 49 minutes, and the ONE judgement
of the board with them - 94 s, begun 45 s late because the search of the net in work ran on past the clock - was
refused with 109 s left where one more judgement asks for 161 s. The run published its checkpoint: 1019 of 1458
connections open. What is held back for the end is learned from the judgement of the board with the critical nets
(`_Clock.learn`); the board with the other nets takes longer, and nobody had asked the judge about it in time.

With the switch, at ONE moment - the first time the laying asks for its time (between two nets) and six rounds of the
checkpoint's judgement or fewer are left for copper - the board as it stands is judged once, on a COPY: if two rounds
are still left, the other nets have been laid for two rounds by then, and the run's copper is not the checkpoint's any
more. Where one of the three does not hold the moment has passed and no look comes later in that run (CHECKER-V2's
finding of 2026-12-05 on the first form, a window: it made the look on automation.place, esc_rev1.route and
esc_rev1.place as well - rows that are handed their other nets with 6.4, 7.2 and 5.8 rounds left).

Tested here:
  THE MOMENT (`_left_with_a_look`; stand-ins for the clock and for the look):
   * a run without a time limit, without a checkpoint or without its measured round is handed `clock.left` ITSELF,
     and the switch is not asked;
   * the look comes when six rounds are left, once in a run, and what the laying is told then is the clock AFTER it;
   * at that moment the other nets must have been laid for two rounds, the board must not be the checkpoint still and
     two rounds must be left (the look is paid out of the copper's time): where one does not hold the moment has
     PASSED - no look comes later in the run, and the switch is not asked;
   * with the switch off the moment passes: asked once, nothing done.
  THE LOOK (`_look`; stand-ins for KiCad's fill and for the judge):
   * the board is written as it stands, read back as a copy; the copy gets the teardrop flags, KiCad fills it and the
     judge is asked once, with the run's items, regions and promise, in a folder of its own; the judgement is counted;
   * a board the judge accepts, with no more open connections than the checkpoint, IS the checkpoint from then on -
     with what the router knew then, as a copy - and 30 s + 3 rounds of THIS judgement are held back;
   * a board the judge refuses changes nothing but what is held back: 30 s + 4.5 rounds (the last judgement and two
     answers); nothing is taken off, the router is asked for nothing;
   * an accepted board with more open connections, or without KiCad's count, is not the checkpoint;
   * what is held back never shrinks and is at most half of the limit;
   * a look that fails costs its seconds and nothing else; what run.json gets (`look`) is plain data.
  ON A REAL BOARD (pcbx.board.Board; stand-ins for KiCad's fill and the judge):
   * the run's board is the same bytes before and after the look, its flags and its list of them are untouched;
   * the copy the judge sees has the flag on the pads the run's track ends on, and NOT on a pad the run flagged
     earlier and no track of the run ends on any more.
  THROUGH THE STAGE (`python -m pcbx route` on synth_led_2layer, with KiCad and the real judge; the board is small and
  its copper is laid in seconds, so the test brings the moment about: the clock says "far more than six rounds" at the
  first asking of the laying and its own seconds from the second on, and LOOK_AT is so large that those are "six
  rounds or fewer"):
   * an accepted look is the checkpoint, and a run refused at its end publishes THAT board - more copper than the
     critical nets, with its teardrop flags, KiCad's own count agreeing, every lost net with its row and the words of
     the look in the row, the log and report.md;
   * a refused look changes not one byte of what the run publishes (against the same run with the switch off);
   * with the constants as they are the moment never comes on this board: the switch is not even asked.
  THE SWITCHES THESE THREE STAND ON (B-377) - they count judgements, and two switches of pcbx.improve add one each:
   * L-724, the look: set by each test for its own run (`trying`), whatever the process was started with;
   * L-702, the second router (B-352, pcbx.route.backends._second; kept since 2026-12-06, D-439): in force, the command
     asks for a second run behind EVERY end of the own router on a board of two copper layers that has an open
     connection or a via - an accepted end, and the refused end that fell back to the look's board too. It is one run
     of the stage in a process of its own (`--backend best`; the judge, the clock and the constants of a test do not
     reach it, PCBX_TRY and PCBX_IMPROVEMENTS_FILE do), and THIS run's judge is asked about that board once more, work
     "gate_second", only where it passed its own gate and has fewer open connections, or as many and fewer vias.
     The first test takes L-702 AS THE ENGINE HAS IT and holds with it in force and without: which of the two it was
     is read from what the run says of itself (`improvements` and `second_router` of run.json). The other two compare
     runs of the OWN router and take L-702 OUT for their runs (`alone`).
"""
import json
import os
import shutil
import unittest
import uuid
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from pcbx import cli, improve
from pcbx.board import Board
from pcbx.route import recovery, run as route_run, teardrops
from pcbx.run import Run

ROOT = Path(route_run.__file__).resolve().parents[2]         # the engine whose pcbx is under test, wherever this file lies
TMP = ROOT / "tmp" / "builder" / f"test_route_look_{uuid.uuid4().hex[:8]}"
ROUND = 73.0                                                 # one judgement of the board with the critical nets (video_4layer)
SECOND_ROUTER = "L-702"                                      # B-352's switch: a second router's run behind the own router's end


def tearDownModule():
    shutil.rmtree(TMP, ignore_errors=True)


def scratch(name: str) -> Path:
    """As pcbx.run.Run.scratch: the folder is there when it is named."""
    folder = TMP / name
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def verdict(ok: bool, unconnected=580, breaks=()) -> dict:
    return {"ok": ok, "breaks": list(breaks), "drc": {"after": {"errors": 0, "errors_by_type": {}, "unconnected": unconnected}}}


class Track:
    def __init__(self, identity: str, net: str = "SIG"):
        self.uuid, self.net = identity, net


class Via:
    def __init__(self, identity: str, net: str = "SIG"):
        self.uuid, self.net = identity, net


class Pad:
    def __init__(self, name: str):
        self.name = name


class Clock:
    """A stand-in for pcbx.route.run._Clock: the time left for copper is what the test says it is."""

    def __init__(self, left: float, reserve: float = 249.0):
        self.now, self.reserve = float(left), float(reserve)

    def left(self) -> float:
        return self.now


class Wall:
    """The wall clock pcbx.route.run reads (its `time`), set by the test."""

    def __init__(self, now: float = 50000.0):
        self.now = now

    def time(self) -> float:
        return self.now


class TheMomentOfTheLook(unittest.TestCase):
    def setUp(self):
        self.wall = Wall()
        self.began = self.wall.now                                         # the laying of the other nets begins
        self.run = mock.MagicMock()
        self.run.options = {"time_limit": 3600.0}
        self.clock = Clock(2800.0)
        self.router = SimpleNamespace(laid=[Track("t1"), Via("v1"), Track("t2")])       # t2: laid since the checkpoint
        self.checkpoint = {"new_items": {"tracks": ["t1"], "vias": ["v1"], "zones": []}, "judgement": 2, "items": 2}
        self.state = {"clock": self.clock, "checkpoint": self.checkpoint}
        self.board, self.pristine = mock.Mock(name="the run's board"), mock.Mock(name="the input")
        self.looks, self.asked, self.on = [], [], {"L-724"}

        def looked(*arguments):
            self.looks.append(arguments)
            self.clock.now -= 300.0                                        # the look took its seconds, and more is held back

        def switch(change):
            self.asked.append(change)
            return change in self.on

        patches = [mock.patch.object(route_run, "time", self.wall), mock.patch.object(route_run, "_look", side_effect=looked),
                   mock.patch("pcbx.improve.on", side_effect=switch)]
        for patch in patches:
            patch.start()
        self.addCleanup(lambda: [patch.stop() for patch in patches])

    def hand(self, early="the checkpoint's"):
        """pcbx.route.run.lay: what the laying of the other nets is handed for its clock."""
        early = {"longest": ROUND} if early == "the checkpoint's" else early
        self.ask = route_run._left_with_a_look(self.run, self.router, self.board, self.pristine, {"c": 1}, {"a": 2}, "jlcpcb",
                                               ("U1",), self.state, early)
        return self.ask

    def at(self, left: float, laying_for: float = 1000.0) -> float:
        """The laying asks for its time: `left` s are left for copper, the other nets have been laid for `laying_for` s."""
        self.clock.now = left
        self.wall.now = self.began + laying_for
        return self.ask()

    def test_a_run_without_a_time_limit_is_handed_its_clock_itself(self):
        for options in ({"time_limit": None}, {}, {"time_limit": 0}):
            self.run.options = options
            self.assertEqual(self.hand(), self.clock.left)                 # the very method: nothing stands between
        self.assertEqual((self.looks, self.asked), ([], []))

    def test_without_a_checkpoint_or_its_measured_round_the_clock_itself_is_handed(self):
        self.assertEqual(self.hand(early=None), self.clock.left)           # the judge was not asked after the critical nets
        self.assertEqual(self.hand(early={"longest": 0.0}), self.clock.left)
        del self.state["checkpoint"]                                       # ... or it refused that board to the end
        self.assertEqual(self.hand(), self.clock.left)
        self.assertEqual((self.looks, self.asked), ([], []))

    def test_the_look_comes_when_six_rounds_are_left_for_copper_and_once_in_a_run(self):
        self.assertNotEqual(self.hand(), self.clock.left)
        self.assertEqual(self.at(2800.0), 2800.0)
        self.assertEqual(self.at(6 * ROUND + 0.1), 6 * ROUND + 0.1)        # 438 s are six rounds: not yet
        self.assertEqual((self.looks, self.asked), ([], []))               # ... and the switch was not asked
        self.assertEqual(self.at(6 * ROUND), 6 * ROUND - 300.0)            # THE MOMENT: the laying is told the clock AFTER the look
        self.assertEqual(self.asked, ["L-724"])
        self.assertEqual(self.looks, [(self.run, self.router, self.board, self.pristine, {"c": 1}, {"a": 2}, "jlcpcb", ("U1",),
                                       self.state, 6 * ROUND)])
        self.run.stage.assert_called_once_with("the look")                 # its seconds have their own line in run.json
        self.assertEqual(self.at(4 * ROUND), 4 * ROUND)                    # the same window again: once in a run
        self.assertEqual((len(self.looks), self.asked), (1, ["L-724"]))

    def test_a_moment_less_than_two_rounds_behind_the_checkpoint_passes_and_no_look_comes_later(self):
        """K-504: automation.place, esc_rev1.route and esc_rev1.place are handed their other nets with 6.4, 7.2 and 5.8
        rounds left - the moment comes 0.4, 1.2 and 0 rounds into the laying. A window would have made the look there
        two rounds later (CHECKER-V2: at 4.4, 5.2 and 3.8 rounds left); the moment asks those rows nothing."""
        for rounds_at_the_start in (6.4, 7.2, 5.8):
            self.setUp()
            self.hand()
            behind = max(0.0, rounds_at_the_start - 6.0) * ROUND           # how long the laying has gone on at six rounds
            self.assertEqual(self.at(min(6.0, rounds_at_the_start) * ROUND, laying_for=behind), min(6.0, rounds_at_the_start) * ROUND)
            self.assertEqual(self.at((rounds_at_the_start - 2.0) * ROUND, laying_for=2 * ROUND), (rounds_at_the_start - 2.0) * ROUND)
            self.assertEqual(self.at(3 * ROUND, laying_for=(rounds_at_the_start - 3.0) * ROUND), 3 * ROUND)
            self.assertEqual((self.looks, self.asked), ([], []), rounds_at_the_start)   # no look, and the switch is not named
        self.setUp()
        self.hand()
        self.assertEqual(self.at(6 * ROUND, laying_for=2 * ROUND - 0.1), 6 * ROUND)       # 0.1 s short of two rounds: passed
        self.assertEqual((self.looks, self.asked), ([], []))
        self.setUp()
        self.hand()
        self.at(6 * ROUND, laying_for=2 * ROUND)                           # two rounds of laying at the moment: the look
        self.assertEqual((len(self.looks), self.asked), (1, ["L-724"]))

    def test_a_moment_at_which_the_board_is_the_checkpoint_still_passes(self):
        self.router.laid = [Track("t1"), Via("v1")]                        # nothing was laid since the judge accepted it
        self.hand()
        self.assertEqual(self.at(5 * ROUND), 5 * ROUND)
        self.router.laid = [Track("t1"), Via("v1"), Track("t9")]           # copper comes later: the moment has been
        self.assertEqual(self.at(4 * ROUND), 4 * ROUND)
        self.assertEqual((self.looks, self.asked), ([], []))
        self.setUp()
        self.router.laid = [Track("t1")]                                   # copper TAKEN UP since the checkpoint is a change
        self.hand()
        self.at(5 * ROUND)
        self.assertEqual((len(self.looks), self.asked), (1, ["L-724"]))

    def test_a_moment_with_fewer_than_two_rounds_left_passes_and_a_clock_that_is_over_asks_for_nothing(self):
        for left in (2 * ROUND - 0.1, 30.0, 0.0, -45.0):                   # the net in work ran from above six rounds to here
            self.setUp()
            self.hand()
            self.assertEqual(self.at(left), left)
            self.assertEqual((self.looks, self.asked), ([], []), left)
        self.setUp()
        self.hand()
        self.at(2 * ROUND)                                                 # two rounds: the look can be paid out of them
        self.assertEqual(len(self.looks), 1)

    def test_with_the_switch_off_the_moment_passes_and_it_was_asked_once(self):
        self.on = set()
        self.hand()
        self.assertEqual(self.at(5 * ROUND), 5 * ROUND)
        self.assertEqual((self.looks, self.asked), ([], ["L-724"]))
        self.assertEqual(self.at(4 * ROUND), 4 * ROUND)
        self.assertEqual((self.looks, self.asked), ([], ["L-724"]))        # at the moment and nowhere else
        self.run.stage.assert_not_called()


class TheLook(unittest.TestCase):
    def setUp(self):
        self.wall = Wall()
        self.verdict = verdict(True, unconnected=580)
        self.run = mock.MagicMock()
        self.run.options = {"time_limit": 3600.0, "seed": 0}
        self.run.scratch.side_effect = scratch
        self.run.seconds.return_value = 2913.4

        def judged(*_arguments, **_named):
            self.wall.now += 95.0                                          # the round of the board as it has grown
            return self.verdict

        self.run.judge.side_effect = judged
        self.clock = Clock(6 * ROUND, reserve=249.0)                       # 30 s + 3 x 73 s, learned at the checkpoint
        # the run's board: three tracks and a via of this run, a region of its own, copper the input brought
        self.t1, self.t2, self.t3, self.v1 = Track("t1"), Track("t2"), Track("t3"), Via("v1")
        self.pad_a, self.pad_b, self.pad_c = Pad("U1.1"), Pad("U1.2"), Pad("U1.3")
        self.board = mock.Mock(name="the run's board")
        self.board.path = Path("somewhere") / "filled" / "video.kicad_pcb"
        self.board.save.side_effect = lambda path: Path(path)
        self.board.tracks, self.board.vias = [Track("in-1"), self.t1, self.t2, self.t3], [Via("in-2"), self.v1]
        self.board.pads.return_value = [self.pad_a, self.pad_b, self.pad_c]
        self.board.copper_zones = [SimpleNamespace(net="+5V", name="pcbx region +5V", layers=["In2.Cu"], uuid="z-region"),
                                   SimpleNamespace(net="GND", name="", layers=["In1.Cu"], uuid="z-input")]
        self.router = mock.Mock(name="the run's router")
        self.router.laid = [self.t1, self.t2, self.v1, self.t3]
        self.router.results = {"A": {"open": 0, "reasons": []}, "B": {"open": 1, "reasons": ["no path"]}}
        # the copy: the same board read from the file - other objects, the same uuids, the pads in the same order
        self.twin_a, self.twin_b, self.twin_c = Pad("U1.1"), Pad("U1.2"), Pad("U1.3")
        self.side = mock.Mock(name="the copy")
        self.side.tracks = [Track("in-1"), Track("t1"), Track("t2"), Track("t3")]
        self.side.vias = [Via("in-2"), Via("v1")]
        self.side.pads.return_value = [self.twin_a, self.twin_b, self.twin_c]
        self.side.save.side_effect = lambda path: Path(path)
        self.earlier = {"target": "result_1/video.kicad_pcb", "new_items": {"tracks": ["t1"], "vias": [], "zones": []},
                        "declared": [], "results": {"A": {"open": 0}}, "judgement": 2, "items": 1,
                        "verdict": verdict(True, unconnected=1019)}
        self.flagged = [self.pad_b, self.v1]                               # what the run flagged at its first settling
        self.state = {"clock": self.clock, "asked": 2, "planes": {"plane_layers": ["In1.Cu"], "frees": False},
                      "checkpoint": self.earlier, "flagged": self.flagged}
        self.pristine = SimpleNamespace(dir=Path("in"), name="video")
        patches = [mock.patch.object(route_run, "time", self.wall),
                   mock.patch.object(route_run.Board, "load", side_effect=lambda path: self.side),
                   mock.patch.object(route_run.kicad, "copy_project_context"),
                   mock.patch.object(route_run.kicad, "refill_zones"),
                   mock.patch.object(route_run.teardrops_module, "flag", return_value={"items": []}),
                   mock.patch.object(route_run.teardrops_module, "unflag", return_value=[])]
        _wall, self.load, self.context, self.refill, self.flag, self.unflag = [patch.start() for patch in patches]
        self.addCleanup(lambda: [patch.stop() for patch in patches])

    def look(self) -> dict:
        return route_run._look(self.run, self.router, self.board, self.pristine, {"c": 1}, {"a": 2}, "jlcpcb", ("U1",),
                               self.state, 6 * ROUND)

    def test_the_board_is_written_as_it_stands_and_a_copy_of_it_is_flagged_filled_and_judged_once(self):
        record = self.look()
        self.board.save.assert_called_once_with(TMP / "look_board" / "video.kicad_pcb")
        self.load.assert_called_once_with(TMP / "look_board" / "video.kicad_pcb")
        mine, via = self.side.tracks[1:], self.side.vias[1:]               # the run's copper ON THE COPY
        # HR-MFG-04 on the copy: the flags the run set earlier are found there (the pad by its place, the via by its uuid)
        self.unflag.assert_called_once_with(self.side, [self.twin_b, self.side.vias[1]], mine, {"c": 1})
        self.flag.assert_called_once_with(self.side, mine, via, {"c": 1})
        self.side.save.assert_called_once_with(TMP / "look_laid" / "video.kicad_pcb")
        self.context.assert_called_once_with(Path("in"), TMP / "look_laid", "video", "video", with_schematic=False)
        self.refill.assert_called_once_with(TMP / "look_laid" / "video.kicad_pcb", TMP / "look" / "video.kicad_pcb")
        self.run.judge.assert_called_once_with(
            TMP / "look" / "video.kicad_pcb", new_items={"tracks": ["t1", "t2", "t3"], "vias": ["v1"], "zones": ["z-region"]},
            moved_parts=("U1",), classes={"c": 1}, currents={"a": 2}, declared_regions=["+5V @ In2.Cu"], profile="jlcpcb",
            planes={"plane_layers": ["In1.Cu"], "frees": False}, work="gate_look")      # a folder of its own
        self.assertEqual((self.state["asked"], record["judgement"]), (3, 3))            # a judgement of the run
        # THE RUN'S BOARD AND ROUTER ARE NOT TOUCHED: the board was written and its pads were listed, nothing else
        self.assertEqual([call[0] for call in self.board.mock_calls], ["save", "pads"])
        self.assertEqual(self.router.mock_calls, [])
        self.assertIs(self.state["flagged"], self.flagged)
        self.assertEqual(self.flagged, [self.pad_b, self.v1])
        self.assertEqual(self.router.laid, [self.t1, self.t2, self.v1, self.t3])

    def test_a_board_the_judge_accepts_is_the_checkpoint_from_then_on(self):
        self.state["spokes_at_checkpoint"] = {"kept": True, "when": "when the checkpoint was made"}    # B-325's record
        record = self.look()
        self.assertEqual(self.state["spokes_at_checkpoint"], {"kept": True, "when": "when the checkpoint was made",
                                                              "replaced_by_the_look": True})    # ... of a checkpoint that is not the run's any more
        checkpoint = self.state["checkpoint"]
        self.assertIsNot(checkpoint, self.earlier)
        self.assertEqual({key: checkpoint[key] for key in ("target", "new_items", "declared", "judgement", "items", "look")},
                         {"target": TMP / "look" / "video.kicad_pcb",
                          "new_items": {"tracks": ["t1", "t2", "t3"], "vias": ["v1"], "zones": ["z-region"]},
                          "declared": ["+5V @ In2.Cu"], "judgement": 3, "items": 4, "look": True})
        self.assertIs(checkpoint["verdict"], self.verdict)
        self.assertEqual(checkpoint["results"], {"A": {"open": 0, "reasons": []}, "B": {"open": 1, "reasons": ["no path"]}})
        self.assertIsNot(checkpoint["results"]["B"], self.router.results["B"])          # what the router knew THEN: it goes on
        self.assertEqual((checkpoint["when"], checkpoint["holds"]),
                         ("at the look, 2913 s into the run", "the critical nets and the other nets laid until the look"))
        self.assertNotIn("with_spokes", checkpoint)                        # its spokes are looked for only at a fall-back
        self.assertEqual(self.clock.reserve, 30.0 + 3.0 * 95.0)            # the last judgement and one answer, by THIS board's round
        self.assertEqual({key: record[key] for key in ("at_s", "left_for_copper_s", "items", "held_back_before_s", "ok", "rules",
                                                       "open", "open_at_checkpoint", "seconds", "held_back_s", "checkpoint")},
                         {"at_s": 2913.4, "left_for_copper_s": 438.0, "items": 4, "held_back_before_s": 249.0, "ok": True,
                          "rules": [], "open": 580, "open_at_checkpoint": 1019, "seconds": 95.0, "held_back_s": 315.0,
                          "checkpoint": True})
        said = self.run.log.call_args.args[0]
        self.assertIn("the look (judgement 3 of the run, 438 s left for copper, 4 items): the judge accepts the board as it "
                      "stands - 580 connections open where the checkpoint of judgement 2 has 1019: it is the checkpoint from "
                      "now on; one judgement of this board takes 95 s, 315 s are held back for the end (249 s before)", said)
        self.assertIn("accepted: the checkpoint since then", record["said"])

    def test_a_board_the_judge_refuses_changes_nothing_but_what_is_held_back_for_the_end(self):
        self.verdict = verdict(False, breaks=[{"rule": "HR-SI-02", "findings": 3, "detail": "3 fast net(s) with new track"},
                                              {"rule": "HR-SI-08", "findings": 1, "detail": "plane +5V @ In2.Cu: cut"}])
        self.state["spokes_at_checkpoint"] = {"kept": True}
        record = self.look()
        self.assertIs(self.state["checkpoint"], self.earlier)              # what the run falls back to is what it was
        self.assertEqual(self.earlier["judgement"], 2)
        self.assertEqual(self.state["spokes_at_checkpoint"], {"kept": True})            # ... with the spokes recorded for it
        self.assertEqual(self.clock.reserve, 30.0 + 4.5 * 95.0)            # the last judgement and TWO answers to it
        self.assertEqual((record["ok"], record["checkpoint"], record["rules"], record["held_back_s"], record["judgement"]),
                         (False, False, ["HR-SI-02", "HR-SI-08"], 457.5, 3))
        self.assertEqual(self.router.mock_calls, [])                       # nothing is taken off: the router is asked for nothing
        self.assertEqual([call[0] for call in self.board.mock_calls], ["save", "pads"])
        self.assertNotIn("taken_off", self.state)
        said = self.run.log.call_args.args[0]
        self.assertIn("the judge refuses the board as it stands (HR-SI-02 (3): 3 fast net(s) with new track; HR-SI-08 (1): "
                      "plane +5V @ In2.Cu: cut) - nothing is taken off now, the checkpoint stays the board of judgement 2", said)
        self.assertIn("458 s are held back for the end (249 s before)", said)
        self.assertIn("refused (HR-SI-02, HR-SI-08)", record["said"])

    def test_an_accepted_board_that_is_not_known_to_have_no_more_open_connections_is_not_the_checkpoint(self):
        for counted in (1020, None):
            self.setUp()
            self.verdict = verdict(True, unconnected=counted)
            record = self.look()
            self.assertIs(self.state["checkpoint"], self.earlier, counted)
            self.assertEqual((record["ok"], record["checkpoint"], record["open"]), (True, False, counted))
            self.assertEqual(self.clock.reserve, 30.0 + 3.0 * 95.0)        # accepted: held back as for an accepted board
            self.assertIn("the checkpoint stays the board of judgement 2", self.run.log.call_args.args[0])
        self.setUp()
        self.verdict = verdict(True, unconnected=1019)                     # as many: the board with more copper is taken
        self.look()
        self.assertTrue(self.state["checkpoint"]["look"])

    def test_what_is_held_back_never_shrinks_and_is_at_most_half_of_the_limit(self):
        self.clock.reserve = 600.0
        self.look()
        self.assertEqual(self.clock.reserve, 600.0)                        # 315 s would be less than before
        self.setUp()
        self.run.options["time_limit"] = 400.0
        self.clock.reserve = 100.0
        self.verdict = verdict(False, breaks=[{"rule": "HR-OUT-03", "findings": 1, "detail": "starved"}])
        self.look()
        self.assertEqual(self.clock.reserve, 200.0)                        # 457.5 s asked for, half of 400 s given

    def test_a_look_that_fails_costs_its_seconds_and_nothing_else(self):
        self.refill.side_effect = RuntimeError("KiCad did not answer")
        record = self.look()                                               # ... and does not end the run
        self.run.judge.assert_not_called()
        self.assertIs(self.state["checkpoint"], self.earlier)
        self.assertEqual((self.clock.reserve, self.state["asked"]), (249.0, 2))
        self.assertEqual((record["failed"], record["held_back_before_s"]), ("RuntimeError: KiCad did not answer", 249.0))
        self.assertNotIn("ok", record)
        self.assertIn("the look could not be made (RuntimeError: KiCad did not answer): the run goes on as it was",
                      self.run.log.call_args.args[0])
        self.assertEqual(self.router.mock_calls, [])

    def test_what_run_json_gets_is_plain_data(self):
        for self.verdict in (verdict(True), verdict(False, breaks=[{"rule": "HR-SI-02", "findings": 1, "detail": "x"}])):
            self.state["checkpoint"] = self.earlier
            record = self.look()
            self.assertIs(self.state["look"], record)
            self.assertEqual(json.loads(json.dumps(record)), record)
            self.assertEqual(sorted(record), ["at_s", "checkpoint", "held_back_before_s", "held_back_s", "items", "judgement",
                                              "left_for_copper_s", "ok", "open", "open_at_checkpoint", "rules", "said", "seconds"])


HEAD = """(kicad_pcb
	(version 20241229)
	(generator "pcbnew")
	(generator_version "9.0")
	(general (thickness 1.6) (legacy_teardrops no))
	(paper "A4")
	(layers
		(0 "F.Cu" signal)
		(2 "B.Cu" signal)
		(25 "Edge.Cuts" user)
		(27 "Margin" user)
		(31 "F.CrtYd" user "F.Courtyard")
		(35 "F.Fab" user)
	)
	(setup (pad_to_mask_clearance 0))
	(net 0 "")
	(net 1 "SIG")
	(net 2 "GND")
"""
NETS = {"SIG": 1, "GND": 2}
CLASSES = {"nets": {"SIG": {"class": "slow_digital"}, "GND": {"class": "gnd"}}}


def tiny_board(folder: Path) -> Board:
    """A 10 x 10 mm two-layer board (corner 10, 10): R1 (12, 15) and R2 (17, 15) with two 0.6 mm pads each, 1 mm apart -
    R1.2 and R2.1 are SIG, the outer pads GND - and R3 (15, 12) with one pad of SIG."""
    text = HEAD
    parts = (("R1", 12.0, 15.0, (("1", -0.5, "GND"), ("2", 0.5, "SIG"))),
             ("R2", 17.0, 15.0, (("1", -0.5, "SIG"), ("2", 0.5, "GND"))),
             ("R3", 15.0, 12.0, (("1", 0.0, "SIG"),)))
    for number, (ref, x, y, pads) in enumerate(parts):
        tail = f"{number:02d}"
        text += f"""	(footprint "T:P" (layer "F.Cu") (uuid "00000000-0000-4000-8000-0000000000{tail}") (at {x} {y})
		(property "Reference" "{ref}" (at 0 -1 0) (layer "F.Fab") (uuid "00000000-0000-4000-8000-0000000001{tail}") (effects (font (size 1 1) (thickness 0.15))))
		(property "Value" "P" (at 0 1 0) (layer "F.Fab") (uuid "00000000-0000-4000-8000-0000000002{tail}") (effects (font (size 1 1) (thickness 0.15))))
		(attr smd)
"""
        for index, (pad, dx, net) in enumerate(pads):
            text += (f'		(pad "{pad}" smd rect (at {dx} 0) (size 0.6 0.6) (layers "F.Cu") (net {NETS[net]} "{net}") '
                     f'(uuid "00000000-0000-4000-8000-00000000{index + 3:02d}{tail}"))\n')
        text += "	)\n"
    text += """	(gr_rect (start 10 10) (end 20 20) (stroke (width 0.1) (type solid)) (fill no) (layer "Edge.Cuts") (uuid "00000000-0000-4000-8000-000000000999"))
)
"""
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "tiny.kicad_pcb"
    path.write_text(text, encoding="utf-8")
    board = Board.load(path)
    board.seed_uuids(0)
    return board


class OnARealBoardTheLookChangesNothingOfTheRun(unittest.TestCase):
    def setUp(self):
        self.folder = TMP / f"real_{uuid.uuid4().hex[:6]}"
        self.board = tiny_board(self.folder / "filled")
        self.track = self.board.add_track("SIG", "F.Cu", (12.5, 15.0), (16.5, 15.0), 0.2)       # R1.2 - R2.1: copper of the run
        # at its first settling the run flagged R3.1 - a track of SIG ended there, and was taken up since
        self.earlier_flag = self.board.pad("R3.1")
        self.assertTrue(teardrops.switch(self.board, self.earlier_flag, True))
        self.judged = []

        def judge(target, **named):
            self.judged.append((Path(target), Path(target).read_bytes(), named))
            return verdict(True, unconnected=0)

        self.run = mock.MagicMock()
        self.run.options = {"time_limit": 3600.0, "seed": 0}
        self.run.scratch.side_effect = lambda name: self.made(self.folder / "scratch" / name)
        self.run.seconds.return_value = 2913.4
        self.run.judge.side_effect = judge
        self.router = SimpleNamespace(laid=[self.track], results={"SIG": {"open": 0, "reasons": []}})
        self.earlier = {"target": "result_0/tiny.kicad_pcb", "new_items": {"tracks": [], "vias": [], "zones": []}, "declared": [],
                        "results": {}, "judgement": 1, "items": 0, "verdict": verdict(True, unconnected=1)}
        self.flagged = [self.earlier_flag]
        self.state = {"clock": Clock(6 * ROUND), "asked": 1, "planes": None, "checkpoint": self.earlier, "flagged": self.flagged}
        patches = [mock.patch.object(route_run.kicad, "copy_project_context"),
                   # KiCad's fill, as far as this test goes: the board it was given
                   mock.patch.object(route_run.kicad, "refill_zones", side_effect=lambda laid, target: shutil.copyfile(laid, target))]
        for patch in patches:
            patch.start()
        self.addCleanup(lambda: [patch.stop() for patch in patches])

    @staticmethod
    def made(folder: Path) -> Path:
        folder.mkdir(parents=True, exist_ok=True)
        return folder

    def test_the_runs_board_is_the_same_bytes_and_the_copy_carries_the_flags_the_judge_asks_for(self):
        before = self.board.dumps()
        record = route_run._look(self.run, self.router, self.board, SimpleNamespace(dir=self.folder, name="tiny"), CLASSES, {},
                                 "jlcpcb", (), self.state, 6 * ROUND)
        self.assertNotIn("failed", record, record)
        # THE RUN'S BOARD: not one byte, its flags where they were, its list of them the same list
        self.assertEqual(self.board.dumps(), before)
        self.assertTrue(teardrops.is_on(self.board.pad("R3.1")))
        self.assertFalse(teardrops.is_on(self.board.pad("R1.2")) or teardrops.is_on(self.board.pad("R2.1")))
        self.assertIs(self.state["flagged"], self.flagged)
        self.assertEqual(self.flagged, [self.earlier_flag])
        self.assertEqual(self.router.laid, [self.track])
        written = self.folder / "scratch" / "look_board" / "tiny.kicad_pcb"
        self.assertEqual(written.read_bytes(), before.encode("utf-8"))    # written as it stands
        # THE COPY the judge saw: the flag on both pads the run's track ends on, off where no track of the run ends any more
        (target, judged_bytes, named), = self.judged
        self.assertEqual(target, self.folder / "scratch" / "look" / "tiny.kicad_pcb")
        copy = Board.load(target)
        self.assertEqual({name: teardrops.is_on(copy.pad(name)) for name in ("R1.1", "R1.2", "R2.1", "R2.2", "R3.1")},
                         {"R1.1": False, "R1.2": True, "R2.1": True, "R2.2": False, "R3.1": False})
        self.assertEqual(judged_bytes, (self.folder / "scratch" / "look_laid" / "tiny.kicad_pcb").read_bytes())
        self.assertEqual([item.uuid for item in copy.tracks], [self.track.uuid])          # the same copper, under the same uuid
        self.assertEqual(named["new_items"], {"tracks": [self.track.uuid], "vias": [], "zones": []})
        self.assertEqual(named["work"], "gate_look")
        # accepted, and no more open than the checkpoint (0 against 1): that copy is the checkpoint now
        checkpoint = self.state["checkpoint"]
        self.assertEqual((checkpoint["target"], checkpoint["items"], checkpoint["judgement"], checkpoint["look"]),
                         (target, 1, 2, True))

    def test_a_pad_the_copy_does_not_have_in_its_place_is_left_as_it_is(self):
        """`_twins`: a pad is found by its place among the pads, a via by its uuid - and where the copy is not the board
        pad for pad nothing is taken for a twin."""
        copy = tiny_board(self.folder / "another")
        self.assertEqual(route_run._twins(self.board, copy, [self.earlier_flag]), [copy.pad("R3.1")])
        via = self.board.add_via("SIG", (15.0, 15.0), 0.6, 0.3)
        self.assertEqual(route_run._twins(self.board, copy, [via, self.earlier_flag]), [copy.pad("R3.1")])   # no via of that uuid
        fewer = SimpleNamespace(pads=lambda: copy.pads()[:-1], vias=[])
        self.assertEqual(route_run._twins(self.board, fewer, [self.earlier_flag]), [])


def source_of(name: str) -> Path:
    return sorted((ROOT / "bench" / "boards" / name / "route").glob("*.kicad_pcb"))[0]


def trying(with_the_look: bool, alone: bool = False) -> dict:
    """PCBX_TRY for one side: what the process was started with, and L-724 or not; `alone`: without L-702 as well."""
    set_here = ("L-724", SECOND_ROUTER) if alone else ("L-724",)
    others = [part.strip() for part in os.environ.get("PCBX_TRY", "").split(",") if part.strip() and part.strip() not in set_here]
    return {"PCBX_TRY": ",".join(others + (["L-724"] if with_the_look else []))}


def own_router_alone() -> dict:
    """The environment of a run WITHOUT L-702 where the engine keeps it: the improvements file in force less that id in
    `kept`, as a scratch file (pcbx.improve reads PCBX_IMPROVEMENTS_FILE). What else is kept, and every override, stays."""
    import yaml
    in_force_now = improve._path()
    state = (yaml.safe_load(in_force_now.read_text(encoding="utf-8")) or {}) if in_force_now.is_file() else {}
    state["kept"] = [change for change in state.get("kept") or [] if str(change) != SECOND_ROUTER]
    target = scratch("improvements") / "own_router_alone.yaml"
    target.write_text(yaml.safe_dump(state, sort_keys=False), encoding="utf-8")
    return {improve.ENV_FILE: str(target)}


def in_force(run: dict) -> list:
    """The switches in force in a run of the stage, as its run.json names them: the kept ones and PCBX_TRY's."""
    return list(run["improvements"]["kept"]) + list(run["improvements"]["trying"])


def second_router(run: dict) -> dict:
    """What a run says of L-702's second run (run.json `second_router`, written whenever that run was started: asked,
    kept "own" or "second", why); {} where none was started - the switch off, or nothing a second run could win."""
    return run.get("second_router") or {}


class ThroughTheStage(unittest.TestCase):
    """`python -m pcbx route` on synth_led_2layer (9 connections; +9V and GND are the critical nets), with KiCad and the
    real judge. Its rounds take seconds and its copper is laid in seconds, so the moment is brought about by the test:
    the clock says "far more than six rounds" at the first asking of the laying and its own seconds from the second on,
    which LOOK_AT = 1e6 makes "six rounds or fewer"; no waiting (LOOK_NOT_BEFORE 0). The moment is then the second asking
    of the clock - behind the first of the other nets, the board no longer being the checkpoint.

    `alone`: the run of the OWN ROUTER ALONE - L-702 is taken out for that run (`own_router_alone`), whatever the engine
    keeps. The two tests that compare runs of the own router ask for it. With L-702 in force no run of this class is
    spared a second run (the own router's board has 4 vias here): measured 2026-12-06, each of the four started one,
    81 to 133 s beside a full pass, and where nothing was open its board came back with 0 open and 4 vias against 0 and
    4 - the own router's board stayed the result by a tie."""
    NAME = "synth_led_2layer"

    def route(self, with_the_look: bool, judge=None, moment: bool = True, settle_rounds=None,
              alone: bool = False) -> SimpleNamespace:
        import contextlib
        import io
        folder = TMP / f"{self.NAME}_{uuid.uuid4().hex[:6]}"
        out, err = io.StringIO(), io.StringIO()
        with contextlib.ExitStack() as stack:
            stack.enter_context(mock.patch.dict(os.environ, {**trying(with_the_look, alone),
                                                             **(own_router_alone() if alone else {})}))
            stack.enter_context(mock.patch.object(improve, "_used", []))
            if moment:
                # the clock of the laying: "far more than six rounds" at its first asking (before the first of the other
                # nets), its own seconds from the second on - which LOOK_AT = 1e6 makes "six rounds or fewer": THE moment
                real_left, real_hand, seen = route_run._Clock.left, route_run._left_with_a_look, {"laying": False, "asked": 0}

                def hand(*arguments):
                    seen["laying"] = True
                    return real_hand(*arguments)

                def left(clock):
                    value = real_left(clock)
                    if seen["laying"]:
                        seen["asked"] += 1
                        if seen["asked"] == 1:
                            return value + 1e9
                    return value

                stack.enter_context(mock.patch.object(route_run._Clock, "left", left))
                stack.enter_context(mock.patch.object(route_run, "_left_with_a_look", hand))
                stack.enter_context(mock.patch.object(route_run, "LOOK_AT", 1e6))
                stack.enter_context(mock.patch.object(route_run, "LOOK_NOT_BEFORE", 0.0))
            if judge is not None:
                stack.enter_context(mock.patch.object(Run, "judge", judge))
            if settle_rounds is not None:
                stack.enter_context(mock.patch.object(route_run, "SETTLE_ROUNDS", settle_rounds))
            stack.enter_context(contextlib.redirect_stdout(out))
            stack.enter_context(contextlib.redirect_stderr(err))
            try:
                code = cli.main(["route", str(source_of(self.NAME)), "--out", str(folder), "--time-limit", "900"])
            except SystemExit as leave:
                code = leave.code
        run = json.loads((folder / "run.json").read_text(encoding="utf-8")) if (folder / "run.json").is_file() else {}
        log = (folder / "log.txt").read_text(encoding="utf-8") if (folder / "log.txt").is_file() else ""
        return SimpleNamespace(code=code, folder=folder, run=run, log=log, said=out.getvalue() + err.getvalue(),
                               board=folder / f"{self.NAME}.kicad_pcb")

    def test_an_accepted_look_is_the_checkpoint_and_a_run_refused_at_its_end_publishes_that_board(self):
        from pcbx.tests import test_route_run as whole_runs
        real, asked = Run.judge, []

        def judge(self, board_path, **arguments):
            answer = real(self, board_path, **arguments)
            asked.append(arguments.get("work"))
            if "gate_look" not in asked[:-1]:
                return answer                                              # the checkpoint and the look: the real judge
            return {**answer, "ok": False, "breaks": [{"rule": "HR-TEST", "detail": "refused on purpose by the test", "findings": 1,
                                                       "items": ["refused on purpose"], "nets": [], "uuids": [], "parts": []}]}

        side = self.route(True, judge=judge, settle_rounds=1)
        run = side.run
        # THE SWITCHES THIS TEST STANDS ON (it counts the askings of the judge): L-724, tried here, and L-702 AS THE
        # ENGINE HAS IT - the module's text says what each adds
        self.assertIn("L-724", in_force(run))
        second = second_router(run)
        # the checkpoint, the look, the end - refused, nobody to blame: nothing is taken off
        self.assertEqual(asked[:3], [None, "gate_look", None], side.said[-800:])
        if SECOND_ROUTER not in in_force(run):
            self.assertEqual((asked[3:], second), ([], {}), side.said[-800:])           # ... and nobody is asked behind it
        else:
            # L-702: the second run's board, where it comes before this run's judge, is refused like everything behind
            # the look - ONE more asking, and only where the run itself says so. Whatever the second run came to, the
            # own router's board - the look's - stays the result: that is what the lines below read
            refused = "this run's judge refuses its board (HR-TEST: refused on purpose by the test)"
            judged = second.get("why") == refused
            self.assertEqual(asked[3:], ["gate_second"] if judged else [], (second, side.said[-800:]))
            self.assertEqual(second.get("kept", "own"), "own", second)
            if judged:
                self.assertIn(f"second router: {refused} - the own router's board stays the result", side.log)
        rows = whole_runs.Route("test_route_from_python_is_the_same_path").check_folder(self.NAME, side.code, side.folder, run,
                                                                                         side.said)
        look = run["look"]
        self.assertEqual((look["ok"], look["checkpoint"], look["judgement"]), (True, True, 2))
        self.assertEqual((side.code, run["returned_checkpoint"], run["returned_unchanged"]), (1, True, False))
        self.assertEqual(run["checkpoint"], {"judgement": 2, "items": look["items"], "look": True})
        board = Board.load(side.board)
        laid = {item.uuid for item in list(board.tracks) + list(board.vias)}
        self.assertEqual(len(laid), look["items"])                         # exactly the copper of the board the look saw
        nets = {item.net for item in list(board.tracks) + list(board.vias)}
        self.assertTrue(nets - {"+9V", "GND"}, nets)                       # ... MORE than the critical nets
        self.assertEqual(run["connections_open"], look["open"])            # KiCad's count of the look is the count published
        self.assertLess(look["open"], look["open_at_checkpoint"])
        self.assertGreater(run["connections_open"], 0)
        self.assertEqual({row["net"] for row in rows}, set(run["nets_open"]))
        lost = [row for row in rows if row["blocker"].startswith(recovery.TAKEN_OFF)]
        self.assertTrue(lost)
        for row in lost:
            self.assertIn("the result is the board the judge accepted at the look, ", row["blocker"])
        self.assertIn("the look (judgement 2 of the run", side.log)
        self.assertIn("it is the checkpoint from now on", side.log)
        self.assertIn("the result is the board of judgement 2 (the critical nets and the other nets laid until the look, "
                      f"{look['items']} items)", side.log)
        report = (side.folder / "report.md").read_text(encoding="utf-8")
        self.assertIn("the result is the board it accepted at judgement 2 (at the look, ", report)
        self.assertIn("(the look, judgement 2) and accepted: the checkpoint since then", report)
        self.assertIn("L-724", run["improvements"]["used"])
        self.assertIn("the look", run["times"])

    def test_a_refused_look_changes_not_one_byte_of_what_the_run_publishes(self):
        real = Run.judge

        def judge(self, board_path, **arguments):
            answer = real(self, board_path, **arguments)
            if arguments.get("work") != "gate_look":
                return answer
            return {**answer, "ok": False, "breaks": [{"rule": "HR-TEST", "detail": "refused on purpose by the test", "findings": 1,
                                                       "items": ["refused on purpose"], "nets": [], "uuids": [], "parts": []}]}

        # THE SWITCHES: L-724 off and on; L-702 OUT for both runs (`alone`) - two runs of the OWN router are compared, to
        # the judgement and to the byte, and a second router's board that is the result would bring its own of both
        off = self.route(False, alone=True)                                # the moment comes, the switch is asked and is off
        on = self.route(True, judge=judge, alone=True)
        self.assertEqual((off.code, on.code), (0, 0), on.said[-800:])
        self.assertNotIn(SECOND_ROUTER, in_force(off.run) + in_force(on.run))
        self.assertEqual((second_router(off.run), second_router(on.run)), ({}, {}))
        self.assertNotIn("look", off.run)
        self.assertNotIn("the look", off.log)
        self.assertIn("L-724", off.run["improvements"]["used"])
        look = on.run["look"]
        self.assertEqual((look["ok"], look["checkpoint"], look["rules"], look["judgement"]), (False, False, ["HR-TEST"], 2))
        self.assertIn("the judge refuses the board as it stands (HR-TEST (1): refused on purpose by the test) - nothing is "
                      "taken off now", on.log)
        self.assertEqual(on.board.read_bytes(), off.board.read_bytes())    # THE SAME BOARD, byte for byte
        self.assertEqual(on.run["new_items"], off.run["new_items"])
        self.assertEqual((on.run["connections_open"], on.run["returned_checkpoint"]), (0, False))
        self.assertEqual(on.run["checkpoint"], off.run["checkpoint"])      # the board after the critical nets, as it was
        self.assertEqual(on.run["settle_rounds"], off.run["settle_rounds"] + 1)         # one judgement more: the look
        self.assertEqual(on.run["time_held_back_s"], look["held_back_s"])
        self.assertGreaterEqual(look["held_back_s"], look["held_back_before_s"])
        self.assertEqual((on.folder / "open_nets.csv").read_bytes(), (off.folder / "open_nets.csv").read_bytes())

    def test_with_the_constants_as_they_are_the_moment_never_comes_on_this_board(self):
        side = self.route(True, moment=False, alone=True)                  # the switch is on - and is not even asked
        self.assertNotIn(SECOND_ROUTER, in_force(side.run))                # (L-702 out: the own router's run alone is read)
        self.assertEqual(side.code, 0, side.said[-800:])
        self.assertNotIn("look", side.run)
        self.assertNotIn("L-724", side.run["improvements"]["used"])
        self.assertNotIn("the look", side.run["times"])
        self.assertEqual(side.run["checkpoint"], {"judgement": 1, "items": side.run["checkpoint"]["items"]})


if __name__ == "__main__":
    unittest.main()
