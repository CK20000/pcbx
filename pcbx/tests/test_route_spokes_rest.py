"""
B-321 (switch L-722) - the starved thermal reliefs that are LEFT on the board the judge accepted
get their manual spokes and the board is judged once more: pcbx.route.run._spoke_the_rest.

The step is a decision round a board the judge has accepted, so what is tested here is the decision - with stand-ins
for KiCad's report, for pcbx.place.mend (BUILDER-C's, tested there) and for the judgement:
  * nothing is done where no starved thermal is left, where the board was refused, or where the time for one more
    judgement is not there (by the longest judgement of the run) - and run.json says why;
  * the board with the spokes is the result when the judge accepts it and KiCad counts fewer starved thermals and
    nothing else more;
  * else the spokes go again and the accepted board stands: a refusal, the same count, another error type more, one
    connection more open, a count of open connections that is missing, a judgement that fails;
  * the judgement is asked ONCE (`ask_once`): `_settle` takes nothing off and mends nothing for it;
  * no spoke is narrower than rules.json asks: a short track from the pad onto the piece of pour its own spokes
    reach is the PAD's connection (N-011c) and is asked for the pad's current, a track to another pad, a longer one
    or one onto another island of the pour is a conductor and is asked for the net's; a kind that does not fit is
    skipped for the next; a spoke along the pour's own spoke gets its row in deviations.csv when it stays, and only
    then.

B-327 (inside L-759, no switch of its own): the book of served pads is read by (pad, layer) with L-759, and a pad its
FIRST step served that KiCad still names starved here is asked once more by this step - whose rule keeps it or not, never
a third time. What became of the first step's spoke is read on the accepted board (`gone`: a judgement's answer took it
off - esc_rev1.place, night 3; `stands`; `not known`) and said in the row (`first_step`) and in every line about the pad.

B-321R (switch L-734, on top of L-722; the last class of this file) - the width rules.json gives THE PAD'S
CONNECTION: the pad's own current where it has one, else the pad's NECK where rules.json names one (N-016 (5)), and
only then the net's; and every starved pad that is left without a spoke is named with the reason that is true of
it, in the log and in run.json. With the switch off everything above stands word for word.

No KiCad is needed.
"""
import json
import shutil
import unittest
import uuid
from pathlib import Path
from unittest import mock

from pcbx.route import run as route_run

ROOT = Path(__file__).resolve().parents[2]
TMP = ROOT / "tmp" / "builder" / f"test_spokes_rest_{uuid.uuid4().hex[:8]}"


def setUpModule():
    TMP.mkdir(parents=True, exist_ok=True)
    (TMP / "report.json").write_text(json.dumps({"violations": [
        {"type": "starved_thermal", "severity": "error", "description": "Thermal relief connection to zone incomplete (layer F.Cu)",
         "items": [{"description": "Zone [GND] on F.Cu", "uuid": "z"}, {"description": "Pad 2 [GND] of C6 on F.Cu", "uuid": "p"}]},
        {"type": "silk_over_copper", "severity": "error", "description": "silk", "items": []}]}), encoding="utf-8")


def tearDownModule():
    shutil.rmtree(TMP, ignore_errors=True)


def verdict(ok: bool, starved: int, unconnected=18, **more) -> dict:
    by_type = {"silk_over_copper": 1, **more}
    if starved:
        by_type["starved_thermal"] = starved
    return {"ok": ok, "breaks": [], "drc": {"after": {"errors": sum(by_type.values()), "errors_by_type": by_type, "unconnected": unconnected}},
            "after_report": str(TMP / "report.json"), "after_filled_board": str(TMP / "filled.kicad_pcb")}


class TheStarvedThermalsThatAreLeft(unittest.TestCase):
    def setUp(self):
        # The step as B-321 built it: the one switch it asks (L-734, B-321R - the last class of this file) is OFF here,
        # whatever knowledge/improvements.yaml keeps on the day (the class read the kept list until B-334, and four of
        # its tests were red on the tree from the hour L-734 was kept)
        switches = mock.patch("pcbx.improve.on", return_value=False)
        switches.start()
        self.addCleanup(switches.stop)
        self.run = mock.Mock()
        self.run.time_left.return_value = 500.0
        self.router = mock.Mock()
        self.router.rules_json = {"nets": {}}
        self.router._problems.return_value = []
        self.board = mock.Mock()
        self.state = {"asked": 2}
        pad = self.pad = mock.Mock()
        pad.name, pad.net = "C6.2", "GND"
        self.found = {"how": "to a pad", "to": "C14.2",
                      "pieces": [{"kind": "track", "net": "GND", "layer": "F.Cu", "start": (1.0, 1.0), "end": (2.0, 1.0), "width": 0.3}]}
        spokes = mock.Mock()
        spokes.mend.side_effect = lambda *_arguments, **_named: self.found
        transaction = mock.Mock()
        transaction.commit.return_value = [object()]
        self.patches = [mock.patch("pcbx.place.mend.Spokes", return_value=spokes),
                        mock.patch("pcbx.place.mend.starved_pad", return_value=(pad, "F.Cu", "z")),
                        mock.patch("pcbx.route.core.Transaction", return_value=transaction),
                        mock.patch.object(route_run.Board, "load", return_value=mock.Mock()),
                        mock.patch.object(route_run.ripup_module, "refresh")]
        self.spokes, self.starved_pad, self.transaction, _load, self.refresh = [patch.start() for patch in self.patches]
        self.addCleanup(lambda: [patch.stop() for patch in self.patches])

    def ask(self, settled: dict, again=None, longest: float = 0.0, fails: bool = False):
        def judged(*_arguments):
            self.assertTrue(self.state.get("ask_once"))               # one judgement: nothing mended, nothing taken off
            if fails:
                raise RuntimeError("kicad-cli ended with code 3")
            self.state["asked"] += 1
            return {"verdict": again, "target": "new", "router": self.router, "board": self.board, "longest": 12.0}
        with mock.patch.object(route_run, "_settle", side_effect=judged) as settle:
            result = route_run._spoke_the_rest(self.run, self.router, self.board, mock.Mock(), None, {}, {}, {}, "jlcpcb", (), self.state,
                                               settled, longest=longest)
        self.assertNotIn("ask_once", self.state)
        return result, settle

    def test_nothing_is_done_without_a_starved_thermal_a_verdict_or_the_time(self):
        for settled in ({"verdict": verdict(True, 0), "longest": 12.0}, {"verdict": verdict(False, 2), "longest": 12.0}):
            result, settle = self.ask(settled)
            self.assertIsNone(result)
            settle.assert_not_called()
            self.assertNotIn("spokes_left", self.state)                   # nothing to say: run.json is what it was
        self.run.time_left.return_value = 30.0                            # 1.5 judgements + 20 s are 38 s
        result, settle = self.ask({"verdict": verdict(True, 2), "longest": 12.0})
        self.assertIsNone(result)
        settle.assert_not_called()
        self.board.mark.assert_not_called()
        left = self.state.pop("spokes_left")                              # ... and run.json says why nothing was done
        self.assertEqual((left["kept"], left["spokes"], left["seconds"]), (False, [], 0.0))
        self.assertIn("30 s of the time limit were left", left["why"])
        self.assertEqual(left["errors_after"], left["errors_before"])
        self.run.time_left.return_value = None                            # no limit: there is always time
        result, settle = self.ask({"verdict": verdict(True, 2), "longest": 12.0}, again=verdict(True, 0))
        self.assertIsNotNone(result)

    def test_the_time_is_counted_by_the_longest_judgement_of_the_run(self):
        self.run.time_left.return_value = 100.0                           # enough for the last judgement of 12 s ...
        result, settle = self.ask({"verdict": verdict(True, 2), "longest": 12.0}, longest=60.0)   # ... not for one of 60 s
        self.assertIsNone(result)
        settle.assert_not_called()
        self.assertIn("about 110 s", self.state["spokes_left"]["why"])
        result, settle = self.ask({"verdict": verdict(True, 2), "longest": 12.0}, again=verdict(True, 0), longest=50.0)
        settle.assert_called_once()                                       # 1.5 x 50 + 20 = 95 s fit into 100 s
        self.assertIsNotNone(result)

    def test_fewer_starved_thermals_and_nothing_else_more_is_the_result(self):
        result, settle = self.ask({"verdict": verdict(True, 2), "longest": 12.0}, again=verdict(True, 1))
        settle.assert_called_once()
        self.assertEqual(result["target"], "new")
        self.assertEqual(self.state["spokes"], [{"round": 2, "pads": ["C6.2"], "items": 1, "of_the_input": True}])
        self.assertEqual(result["spokes"], self.state["spokes"])
        self.assertEqual(self.state["spoked"], {"C6.2"})
        self.board.undo.assert_not_called()
        self.run.deviation.assert_not_called()                            # a track to another pad is a real second way
        left = self.state["spokes_left"]                                  # what run.json and the report say of it
        self.assertTrue(left["kept"])
        self.assertEqual((left["errors_before"]["starved_thermal"], left["errors_after"]["starved_thermal"]), (2, 1))
        self.assertEqual((left["open_before"], left["open_after"]), (18, 18))
        self.assertEqual(left["spokes"], [{"pad": "C6.2", "net": "GND", "layer": "F.Cu", "how": "to C14.2", "width_mm": 0.3,
                                          "rules_mm": 0.0, "amps": None, "read_as": "a conductor of the net", "tracks": 1}])

    def test_a_pad_served_on_another_layer_gets_its_spoke_on_this_one_with_l_759_and_none_without(self):
        """B-327: KiCad counts a thermal relief per layer. The book of served pads is read by (pad, layer) with L-759 -
        whose first step serves a pad before the critical nets - and by the pad's name without it, as it was."""
        settled = {"verdict": verdict(True, 1), "longest": 12.0}
        self.state.update(spoked={"C6.2"}, spoked_on={("C6.2", "B.Cu")})      # every switch off (this class): the kept path
        result, settle = self.ask(settled, again=verdict(True, 0))
        self.assertIsNone(result)                                             # served for good, by its name
        settle.assert_not_called()
        self.assertEqual(self.state["spoked_on"], {("C6.2", "B.Cu")})
        with mock.patch("pcbx.improve.on", side_effect=lambda change: change == "L-759"):
            self.state = {"asked": 2, "spoked": {"C6.2"}, "spoked_on": {("C6.2", "B.Cu")}}
            result, settle = self.ask(settled, again=verdict(True, 0))        # the report names the pad on F.Cu: another relief
            settle.assert_called_once()
            self.assertIsNotNone(result)
            self.assertEqual(self.state["spoked_on"], {("C6.2", "B.Cu"), ("C6.2", "F.Cu")})
            self.state = {"asked": 2, "spoked": {"C6.2"}, "spoked_on": {("C6.2", "F.Cu")}}
            result, settle = self.ask(settled, again=verdict(True, 0))        # ... and on the layer it has its spoke: left
            self.assertIsNone(result)
            settle.assert_not_called()

    @staticmethod
    def served_by_the_first_step(copper=("first-spoke",)) -> dict:
        """The state as `lay` leaves it where L-759's first step laid C6.2's spoke on F.Cu before the critical nets
        (`copper`: the uuids of the tracks it laid for that relief - the book's own, not in run.json)."""
        return {"asked": 2, "spoked": {"C6.2"}, "spoked_on": {("C6.2", "F.Cu")}, "spokes_first_served": {("C6.2", "F.Cu")},
                "spokes_first_copper": {("C6.2", "F.Cu"): set(copper)} if copper else {}}

    @staticmethod
    def the_accepted_board_holds(*uuids) -> None:
        """The tracks of the board the judge accepted, as the step loads it (`Board.load` is this class's stand-in)."""
        tracks = []
        for name in uuids:
            track = mock.Mock()
            track.uuid = name
            tracks.append(track)
        route_run.Board.load.return_value.tracks = tracks
        route_run.Board.load.return_value.vias = []

    def logged(self) -> str:
        return " | ".join(str(call.args[0]) for call in self.run.log.call_args_list)

    def test_a_first_spoke_that_a_judgement_took_off_is_laid_anew_at_the_end_and_never_a_third_time(self):
        """B-327, the second half (esc_rev1.place, night 3: TP13.1's spoke of the first step went with a judgement's
        answer, the book kept the pad, the result had no track at it). The end step serves such a pad as one it has not
        served; the board says that the first spoke is gone, and the log and the row say it."""
        settled = {"verdict": verdict(True, 1), "longest": 12.0}
        with mock.patch("pcbx.improve.on", side_effect=lambda change: change == "L-759"):
            self.state = self.served_by_the_first_step()
            self.the_accepted_board_holds("a track of the critical nets")     # ... and not the first step's
            result, settle = self.ask(settled, again=verdict(True, 0))
            settle.assert_called_once()
            self.assertIsNotNone(result)                                      # 1 -> 0 and nothing more: the step's own rule
            self.board.undo.assert_not_called()
            self.assertEqual(self.state["spoked_again"], {("C6.2", "F.Cu")})
            row = self.state["spokes_left"]["spokes"][0]
            self.assertEqual((row["first_step"], row["first_step_tracks"]), ("gone", ["first-spoke"]))      # by uuid: a reader
            #                                                                   can look for it in the result's file himself
            self.assertNotIn("ended_nearer", row)                             # that word is L-747's, and no nearer end was asked
            self.assertIn("in the place of its manual spoke of the first step, which a judgement's answer took off (B-327)", self.logged())
            self.assertIn("and it is kept (C6.2; the first step's spoke had gone with a judgement's answer for C6.2; B-327)", self.logged())
            self.run.reset_mock()
            self.run.time_left.return_value = 500.0
            result, settle = self.ask(settled, again=verdict(True, 0))        # KiCad names it once more: served by this step
            self.assertIsNone(result)
            settle.assert_not_called()
            self.transaction.return_value.lay.assert_called_once()            # ... the one spoke of the first asking, no third

    def test_a_first_spoke_that_stands_and_is_not_counted_gets_the_end_steps_beside_it(self):
        settled = {"verdict": verdict(True, 1), "longest": 12.0}
        with mock.patch("pcbx.improve.on", side_effect=lambda change: change == "L-759"):
            self.state = self.served_by_the_first_step()
            self.the_accepted_board_holds("first-spoke", "a track of the critical nets")
            result, settle = self.ask(settled, again=verdict(True, 0))
        settle.assert_called_once()
        self.assertIsNotNone(result)
        self.assertEqual(self.state["spokes_left"]["spokes"][0]["first_step"], "stands")
        self.assertEqual(self.state["spoked_again"], {("C6.2", "F.Cu")})
        self.assertIn("beside its manual spoke of the first step, which KiCad does not count as the second (B-327)", self.logged())
        self.assertIn("and it is kept (C6.2; B-327)", self.logged())

    def test_where_that_spoke_is_not_kept_the_log_says_what_the_pad_has(self):
        settled = {"verdict": verdict(True, 1), "longest": 12.0, "rounds": 2}
        on = {"L-759"}
        with mock.patch("pcbx.improve.on", side_effect=lambda change: change in on):
            # the first spoke stands: the pad keeps it, and may be asked where the step comes again
            self.state = self.served_by_the_first_step()
            self.the_accepted_board_holds("first-spoke")
            result, settle = self.ask(settled, again=verdict(True, 1))        # KiCad counts the pad starved as before
            settle.assert_called_once()
            self.assertIsNone(result)
            self.board.undo.assert_called_once_with(self.board.mark.return_value)     # back to the END step's own mark, no further
            self.assertNotIn("spoked_again", self.state)
            self.assertEqual((self.state["spoked"], self.state["spoked_on"]), ({"C6.2"}, {("C6.2", "F.Cu")}))     # the book as it was
            self.assertIn("1 of them had a manual spoke of the first step (B-327); it stands as it stood for C6.2", self.logged())
            result, settle = self.ask(settled, again=verdict(True, 0))        # not kept is not served: asked again, kept now
            settle.assert_called_once()
            self.assertIsNotNone(result)
            self.assertEqual(self.state["spoked_again"], {("C6.2", "F.Cu")})
            # the first spoke had gone: the pad has NONE - said in the log, and with L-734 in `without`
            on.add("L-734")
            self.run.reset_mock()
            self.run.time_left.return_value = 500.0
            self.state = self.served_by_the_first_step()
            self.the_accepted_board_holds()
            result, settle = self.ask(settled, again=verdict(True, 1))
            self.assertIsNone(result)
            self.assertIn("1 of them had a manual spoke of the first step (B-327); it had gone with a judgement's answer for C6.2 - no "
                          "spoke stands for such a pad now", self.logged())
            self.assertEqual(self.state["spokes_left"]["without"],
                             ["C6.2: its spoke went again (KiCad counts 1 starved thermal relief(s) as before) - its manual spoke of the "
                              "first step had gone with a judgement's answer: the pad has none (B-327)"])

    def test_the_same_track_as_the_first_steps_is_there_already_and_no_judgement_is_asked(self):
        self.transaction.return_value.commit.return_value = []                # Transaction.lay lays a piece once
        with mock.patch("pcbx.improve.on", side_effect=lambda change: change == "L-759"):
            self.state = self.served_by_the_first_step()
            self.the_accepted_board_holds("first-spoke")
            result, settle = self.ask({"verdict": verdict(True, 1), "longest": 12.0})
        self.assertIsNone(result)
        settle.assert_not_called()
        self.assertNotIn("spoked_again", self.state)
        told = "the track from the pad to its pour is there already - its manual spoke of the first step stands, and KiCad does not " \
               "count it as the second (B-327)"
        self.assertIn(f"C6.2: {told}", self.state["spokes_left"]["why"])
        self.assertIn(f"left without a spoke - {told}", self.logged())        # said without L-734 too: the SAME track was found

    def test_a_spoke_this_step_laid_in_its_place_that_goes_too_is_laid_once_more_never_while_one_stands(self):
        """A spoke laid at the checkpoint is as exposed to a later judgement's answer as the first step's: the book has the
        copper that serves the relief NOW, and the relief is asked again only where none of it stands."""
        settled = {"verdict": verdict(True, 1), "longest": 12.0}
        again_spoke = mock.Mock()
        again_spoke.uuid = "again-spoke"
        self.transaction.return_value.commit.return_value = [again_spoke]
        with mock.patch("pcbx.improve.on", side_effect=lambda change: change == "L-759"):
            self.state = self.served_by_the_first_step()
            self.the_accepted_board_holds()                                   # the first step's spoke had gone
            result, _settle = self.ask(settled, again=verdict(True, 0))       # the checkpoint's asking: laid anew, kept
            self.assertIsNotNone(result)
            self.assertEqual(self.state["spokes_first_copper"], {("C6.2", "F.Cu"): {"again-spoke"}})      # what serves it now
            self.the_accepted_board_holds("again-spoke")                      # it stands: KiCad naming the pad changes nothing
            result, settle = self.ask(settled, again=verdict(True, 0))
            self.assertIsNone(result)
            settle.assert_not_called()
            self.the_accepted_board_holds("some other track")                 # a later judgement's answer took it off too
            self.run.reset_mock()
            self.run.time_left.return_value = 500.0
            result, settle = self.ask(settled, again=verdict(True, 0))
            settle.assert_called_once()
            self.assertIsNotNone(result)
            row = self.state["spokes_left"]["spokes"][0]
            self.assertEqual((row["first_step"], row["first_step_tracks"], row["served_again_before"]), ("gone", ["again-spoke"], True))
            self.assertIn("in the place of its manual spoke of an earlier asking of this step, which a judgement's answer took off "
                          "(B-327)", self.logged())
            self.assertEqual(self.transaction.return_value.lay.call_count, 2)     # the checkpoint's and this one: no third between

    def test_what_became_of_the_first_spoke_is_read_on_the_board_or_said_as_not_known(self):
        pad = self.pad
        book = {"spokes_first_copper": {("C6.2", "F.Cu"): {"a", "b"}}}
        self.assertEqual(route_run._first_spoke_now(book, pad, "F.Cu", {"b", "z"}), "stands")       # one of its tracks is enough
        self.assertEqual(route_run._first_spoke_now(book, pad, "F.Cu", {"z"}), "gone")
        self.assertEqual(route_run._first_spoke_now(book, pad, "F.Cu", set()), "gone")
        self.assertEqual(route_run._first_spoke_now(book, pad, "F.Cu", None), "not known")          # the board could not be read
        self.assertEqual(route_run._first_spoke_now(book, pad, "B.Cu", {"a"}), "not known")         # no copper booked for that layer
        self.assertEqual(route_run._first_spoke_now({}, pad, "F.Cu", {"a"}), "not known")
        self.assertEqual(sorted(route_run.FIRST_SPOKE), ["gone", "not known", "stands"])
        board = mock.Mock()
        self.assertIsNone(route_run._copper_on(board))                        # (a stand-in's `tracks` is no list)
        board.tracks, board.vias = [mock.Mock(uuid="a"), mock.Mock(uuid="b")], [mock.Mock(uuid="v")]
        self.assertEqual(route_run._copper_on(board), {"a", "b", "v"})        # a relief can be served by a via
        # in the step: a book without the copper (a state of a tree before this) - served all the same, and said so
        with mock.patch("pcbx.improve.on", side_effect=lambda change: change == "L-759"):
            self.state = self.served_by_the_first_step(copper=())
            self.the_accepted_board_holds("first-spoke")
            result, _settle = self.ask({"verdict": verdict(True, 1), "longest": 12.0}, again=verdict(True, 0))
        self.assertIsNotNone(result)
        self.assertEqual(self.state["spokes_left"]["spokes"][0]["first_step"], "not known")
        self.assertIn("it had a manual spoke of the first step and KiCad still counted it starved (B-327)", self.logged())

    def test_no_first_step_no_second_asking(self):
        """Without L-759 no first step has served a pad: `spokes_first_served` is not in the state, a pad that has its spoke
        is left as it was, and no switch is asked for it (the class's setUp answers every switch with off)."""
        self.state.update(spoked={"C6.2"}, spoked_on={("C6.2", "F.Cu")})
        with mock.patch("pcbx.improve.on", return_value=False) as asked:
            result, settle = self.ask({"verdict": verdict(True, 1), "longest": 12.0}, again=verdict(True, 0))
        self.assertIsNone(result)
        settle.assert_not_called()
        self.transaction.assert_not_called()
        self.assertEqual([call.args[0] for call in asked.call_args_list], ["L-734"])     # the one switch the step asks, as before
        self.assertNotIn("spoked_again", self.state)
        self.assertEqual(self.state["spokes_left"]["without"],
                         ["a pad whose spokes end on an island of its pour, or that has its manual spoke already"])
        self.assertFalse(route_run._once_more(self.state, self.pad, "F.Cu"))
        self.assertFalse(route_run._once_more({"spokes_first_served": {("C6.2", "B.Cu")}}, self.pad, "F.Cu"))     # another layer
        self.assertTrue(route_run._once_more({"spokes_first_served": {("C6.2", "F.Cu")}}, self.pad, "F.Cu"))
        self.assertFalse(route_run._once_more({"spokes_first_served": {("C6.2", "F.Cu")}, "spoked_again": {("C6.2", "F.Cu")}},
                                              self.pad, "F.Cu"))

    def test_such_a_pad_on_an_island_of_its_pour_is_asked_of_the_via_and_says_what_it_has_where_none_stands(self):
        report = json.loads((TMP / "report.json").read_text(encoding="utf-8"))
        report["violations"][0]["description"] = "Thermal relief connection to zone incomplete " \
            "(layer F.Cu; 1 spokes connected to isolated island)"                 # KiCad's own words for such a pad
        (TMP / "island_once_more.json").write_text(json.dumps(report), encoding="utf-8")
        settled = {"verdict": dict(verdict(True, 1), after_report=str(TMP / "island_once_more.json")), "longest": 12.0}
        with mock.patch("pcbx.improve.on", side_effect=lambda change: change in ("L-759", "L-734")):       # no via asked
            self.state = self.served_by_the_first_step()
            self.the_accepted_board_holds("first-spoke")
            result, settle = self.ask(settled)
        self.assertIsNone(result)
        settle.assert_not_called()
        self.assertEqual(self.state["spokes_left"]["without"],
                         ["C6.2: its spokes end on an island of its pour - one more track onto that island joins it to nothing more"
                          + route_run.FIRST_SPOKE["stands"]])
        via = mock.Mock(x=1.0, y=1.5, size=0.6, drill=0.3)
        joined = {"vias": [via], "at": [(1.0, 1.5)], "why": ""}
        with mock.patch("pcbx.improve.on", side_effect=lambda change: change in ("L-759", "V2-ISLAND-VIA")), \
                mock.patch("pcbx.route.islands.join_pad", return_value=joined) as join_pad:
            self.state = self.served_by_the_first_step()
            self.the_accepted_board_holds()                                   # the first spoke had gone
            result, settle = self.ask(settled, again=verdict(True, 0))
        join_pad.assert_called_once()
        settle.assert_called_once()
        self.assertIsNotNone(result)
        row = self.state["spokes_left"]["spokes"][0]
        self.assertEqual((row["read_as"], row["vias"], row["first_step"], row["first_step_tracks"]),
                         ("a via, no spoke", 1, "gone", ["first-spoke"]))
        self.assertEqual(self.state["spoked_again"], {("C6.2", "F.Cu")})
        self.transaction.assert_not_called()                                  # a via, no track

    def test_else_the_spokes_go_and_the_accepted_board_stands(self):
        for again, why in ((verdict(False, 0), "the judge refuses"),                  # the judge refuses the board with them
                           (verdict(True, 2), "2 starved thermal relief(s) as before"),   # KiCad counts as many as before
                           (verdict(True, 1, track_dangling=1), "more errors of track_dangling"),   # another type of error more
                           (verdict(True, 1, unconnected=19), "19 connections are open instead of 18"),   # one connection more open
                           (verdict(True, 1, unconnected=None), "count of the open connections is missing")):
            self.board.reset_mock()
            self.refresh.reset_mock()
            self.run.reset_mock()
            self.state = {"asked": 2}
            settled = {"verdict": verdict(True, 2), "longest": 12.0, "rounds": 2}
            result, settle = self.ask(settled, again=again)
            settle.assert_called_once()
            self.assertIsNone(result, again)
            self.board.undo.assert_called_once_with(self.board.mark.return_value)
            self.refresh.assert_called_once_with(self.router)
            self.assertNotIn("spokes", self.state)
            self.assertNotIn("spoked", {key for key, value in self.state.items() if value})    # no pad counts as served
            self.assertFalse(self.state["spokes_left"]["kept"])
            self.assertIn(why, self.state["spokes_left"]["why"])
            self.assertEqual(settled["rounds"], 3)                        # the judgement was asked: the run counts it
            self.run.deviation.assert_not_called()

    def test_a_judgement_that_fails_does_not_cost_the_accepted_board(self):
        settled = {"verdict": verdict(True, 2), "longest": 12.0, "rounds": 2}
        result, settle = self.ask(settled, fails=True)
        settle.assert_called_once()
        self.assertIsNone(result)                                         # no exception: the accepted board is the result
        self.board.undo.assert_called_once_with(self.board.mark.return_value)
        self.refresh.assert_called_once_with(self.router)
        left = self.state["spokes_left"]
        self.assertFalse(left["kept"])
        self.assertIn("failed (RuntimeError: kicad-cli ended with code 3)", left["why"])
        self.assertEqual(left["errors_after"], left["errors_before"])
        self.assertEqual(settled["rounds"], 2)                            # no verdict came: no judgement to count

    def test_a_pad_without_a_track_that_passes_gets_none_and_no_judgement_is_asked(self):
        self.router._problems.return_value = [{"type": "clearance"}]
        result, settle = self.ask({"verdict": verdict(True, 2), "longest": 12.0})
        self.assertIsNone(result)
        settle.assert_not_called()
        self.transaction.assert_not_called()
        self.assertIn("C6.2: no track", self.state["spokes_left"]["why"])

    def test_a_track_that_is_there_already_is_no_spoke_and_no_judgement_is_asked(self):
        self.transaction.return_value.commit.return_value = []            # Transaction.lay lays a piece once
        result, settle = self.ask({"verdict": verdict(True, 2), "longest": 12.0})
        self.assertIsNone(result)
        settle.assert_not_called()
        self.assertIn("C6.2: the track from the pad to its pour is there already", self.state["spokes_left"]["why"])

    def test_a_spoke_that_cannot_be_laid_whole_leaves_nothing(self):
        self.transaction.return_value.lay.side_effect = RuntimeError("no such net")
        result, settle = self.ask({"verdict": verdict(True, 2), "longest": 12.0})
        self.assertIsNone(result)
        settle.assert_not_called()
        self.transaction.return_value.rollback.assert_called_once_with()
        self.transaction.return_value.commit.assert_not_called()
        self.assertIn("could not be laid (RuntimeError)", self.state["spokes_left"]["why"])

    def test_a_spoke_of_a_net_with_a_current_is_as_wide_as_the_rules_ask(self):
        self.router.rules_json = {"nets": {"GND": {"amps": 2.0}}}
        with mock.patch.object(route_run.rules_module, "width_for", return_value=0.8) as width_for:
            result, _settle = self.ask({"verdict": verdict(True, 2), "longest": 12.0}, again=verdict(True, 0))
        self.assertIsNotNone(result)
        width_for.assert_called_once_with(self.router.rules_json, "GND", "F.Cu", 2.0)
        laid = self.transaction.return_value.lay.call_args[0][0]
        self.assertEqual([piece["width"] for piece in laid], [0.8])            # HR-PWR-01: not the pour's 0.3 mm
        spoke = self.state["spokes_left"]["spokes"][0]
        self.assertEqual((spoke["width_mm"], spoke["rules_mm"], spoke["amps"]), (0.8, 0.8, 2.0))

    def test_a_spoke_of_a_net_without_a_current_is_never_below_the_least_width_of_rules_json(self):
        self.router.rules_json = {"nets": {"GND": {"amps": 0, "width_min_mm": {"F.Cu": 0.4, "B.Cu": 0.2}}}}
        with mock.patch.object(route_run.rules_module, "width_for") as width_for:
            result, _settle = self.ask({"verdict": verdict(True, 2), "longest": 12.0}, again=verdict(True, 0))
        self.assertIsNotNone(result)
        width_for.assert_not_called()                                     # no current: the row's own least width
        laid = self.transaction.return_value.lay.call_args[0][0]
        self.assertEqual([piece["width"] for piece in laid], [0.4])
        spoke = self.state["spokes_left"]["spokes"][0]
        self.assertEqual((spoke["width_mm"], spoke["rules_mm"], spoke["amps"]), (0.4, 0.4, None))
        self.found = dict(self.found, pieces=[dict(self.found["pieces"][0], width=0.5)])     # a spoke that is wider stays so
        self.state = {"asked": 2}
        result, _settle = self.ask({"verdict": verdict(True, 2), "longest": 12.0}, again=verdict(True, 0))
        spoke = self.state["spokes_left"]["spokes"][0]
        self.assertEqual((spoke["width_mm"], spoke["rules_mm"]), (0.5, 0.4))

    def on_a_net_of_35_amps(self, end=(2.0, 0.5), fill=None):
        """GND with 35 A - no track is that wide -, the pad a capacitor's with 0.03 A; pcbx.place.mend offers a track to
        the next pad first and then a spoke of the pad's own, 0.3 mm wide, from the pad (1 x 1 mm) to `end` on `fill`."""
        from shapely.geometry import box
        self.router.rules_json = {"nets": {"GND": {"amps": 35.0, "pad_amps": {"C6.2": 0.03}}}}
        self.pad.polygon.return_value = box(0.0, 0.0, 1.0, 1.0)
        to_a_pad = dict(self.found)
        own = {"how": "own spoke", "to": "",
               "pieces": [{"kind": "track", "net": "GND", "layer": "F.Cu", "start": (0.5, 0.5), "end": end, "width": 0.3}]}
        instance = self.spokes.return_value
        instance.fill.return_value = box(0.9, 0.3, 5.0, 0.7) if fill is None else fill
        instance.mend.side_effect = lambda _pad, _layer, _zone, allow_along=True, skip=(): \
            to_a_pad if "to a pad" not in skip else own if "own spoke" not in skip else None
        return mock.patch.object(route_run.rules_module, "width_for",
                                 side_effect=lambda _rules, _net, _layer, amps: 0.25 if amps < 1.0 else 154.74)

    def test_a_short_track_onto_the_pour_is_asked_for_the_pads_current_and_a_track_to_a_pad_for_the_nets(self):
        with self.on_a_net_of_35_amps() as width_for:
            result, _settle = self.ask({"verdict": verdict(True, 2), "longest": 12.0}, again=verdict(True, 0))
        self.assertIsNotNone(result)
        self.assertEqual([call[0][3] for call in width_for.call_args_list], [35.0, 0.03])     # the track to a pad, then the spoke
        laid = self.transaction.return_value.lay.call_args[0][0]
        self.assertEqual([(piece["end"], piece["width"]) for piece in laid], [((2.0, 0.5), 0.3)])   # 0.25 mm asked, the pour's 0.3 stay
        spoke = self.state["spokes_left"]["spokes"][0]
        self.assertEqual((spoke["how"], spoke["width_mm"], spoke["rules_mm"], spoke["amps"], spoke["read_as"]),
                         ("own spoke", 0.3, 0.25, 0.03, "the pad's connection"))

    def test_a_longer_track_or_one_onto_another_island_of_the_pour_is_a_conductor_of_the_net(self):
        from shapely.geometry import MultiPolygon, box
        islands = MultiPolygon([box(0.9, 0.3, 1.4, 0.7), box(1.8, 0.3, 5.0, 0.7)])        # the pad's own piece ends at 1.4
        for named in ({"end": (3.6, 0.5)},                                             # 2.6 mm beyond the pad: no spoke
                      {"fill": islands}):                                              # its foot stands on the other island
            self.state = {"asked": 2}
            self.transaction.reset_mock()
            with self.on_a_net_of_35_amps(**named) as width_for:
                result, settle = self.ask({"verdict": verdict(True, 2), "longest": 12.0})
            self.assertIsNone(result, named)
            settle.assert_not_called()
            self.assertEqual([call[0][3] for call in width_for.call_args_list], [35.0, 35.0], named)   # both asked as conductors
            self.transaction.assert_not_called()
            self.assertIn("C6.2: no track", self.state["spokes_left"]["why"])

    def test_a_spoke_along_the_pours_own_spoke_gets_its_deviation_row_when_it_stays_and_only_then(self):
        self.found = dict(self.found, how="along the pour's spoke", to="")
        result, _settle = self.ask({"verdict": verdict(True, 2), "longest": 12.0}, again=verdict(True, 2))   # not better: it goes
        self.assertIsNone(result)
        self.run.deviation.assert_not_called()
        self.state = {"asked": 2}
        result, _settle = self.ask({"verdict": verdict(True, 2), "longest": 12.0}, again=verdict(True, 0))
        self.assertIsNotNone(result)
        self.run.deviation.assert_called_once()
        stage, pad, kind = self.run.deviation.call_args[0]
        self.assertEqual((stage, pad, kind, self.run.deviation.call_args[1]["other"]), ("route", "C6.2", "other", "GND"))
        self.assertEqual(self.state["spokes_left"]["spokes"][0]["how"], "along the pour's spoke")


class ThePadsOwnCurrentElseItsNeckElseTheNets(unittest.TestCase):
    """B-321R (switch L-734): pcbx.route.run._spoke_by_pad asked the net's whole current of a pad that has no current
    of its own - foc_g431, 2026-12-02 (CHECKER-V2, D-258): GND carries 35 A, that is 154.74 mm, no track is that wide,
    and C14.2, C10.2, U5.5 and U9.2 stayed starved although rules.json gives exactly these pads a neck (0.95, 1.325,
    0.6, 0.6 mm over at most 2.0 mm from the pad). The same board model as above: GND with 35 A, pcbx.place.mend
    offers a track to the next pad first and then a spoke of the pad's own (0.3 mm, 1.0 mm long outside the pad)."""
    setUp = TheStarvedThermalsThatAreLeft.setUp
    ask = TheStarvedThermalsThatAreLeft.ask
    on_a_net_of_35_amps = TheStarvedThermalsThatAreLeft.on_a_net_of_35_amps

    def with_the_switch(self, on: bool = True, starved: int = 2, **named):
        with mock.patch("pcbx.improve.on", side_effect=lambda change: on and change == "L-734") as asked:
            result, settle = self.ask({"verdict": verdict(True, starved), "longest": 12.0}, **named)
        self.asked = asked
        return result, settle

    def said(self) -> str:
        return " | ".join(str(call.args[0]) for call in self.run.log.call_args_list)

    def test_the_pads_own_current_where_it_has_one(self):
        with self.on_a_net_of_35_amps() as width_for:                     # C6.2 can sink 0.03 A ...
            self.router.rules_json["nets"]["GND"]["neck"] = {"C6.2": {"width_mm": 0.9, "length_mm": 2.0}}   # ... a neck too: the current first
            result, _settle = self.with_the_switch(again=verdict(True, 0))
        self.assertIsNotNone(result)
        self.assertEqual([call[0][3] for call in width_for.call_args_list], [35.0, 0.03])     # the track to a pad, then the spoke
        laid = self.transaction.return_value.lay.call_args[0][0]
        self.assertEqual([(piece["end"], piece["width"]) for piece in laid], [((2.0, 0.5), 0.3)])   # 0.25 mm asked, the pour's 0.3 stay
        spoke = self.state["spokes_left"]["spokes"][0]
        self.assertEqual((spoke["rules_mm"], spoke["amps"], spoke["read_as"], spoke["asked_for"]),
                         (0.25, 0.03, "the pad's connection", "the pad's own current"))

    def test_else_the_pads_neck_where_rules_json_names_one(self):
        necks = {"nets": {"GND": {"amps": 35.0, "pad_amps": {"C7.2": 0.03}, "neck": {"C6.2": {"width_mm": 0.6, "length_mm": 2.0}}}}}
        with self.on_a_net_of_35_amps():
            self.router.rules_json = necks                                # C6.2: no current of its own, a neck of 0.6 mm
            result, _settle = self.with_the_switch(again=verdict(True, 0))
        self.assertIsNotNone(result)
        laid = self.transaction.return_value.lay.call_args[0][0]
        self.assertEqual([(piece["end"], piece["width"]) for piece in laid], [((2.0, 0.5), 0.6)])   # the neck's 0.6 mm, not the pour's 0.3
        spoke = self.state["spokes_left"]["spokes"][0]
        self.assertEqual((spoke["how"], spoke["width_mm"], spoke["rules_mm"], spoke["read_as"], spoke["asked_for"]),
                         ("own spoke", 0.6, 0.6, "the pad's connection", "the pad's neck"))
        self.assertIn("1 track(s) of 0.6 mm (rules.json asks 0.6 mm: the neck it gives this pad, N-016 (5)", self.said())
        # without the switch the pad is asked for its net's 35 A, as the tree asks: no track is that wide, no spoke
        self.state = {"asked": 2}
        self.transaction.reset_mock()
        with self.on_a_net_of_35_amps() as width_for:
            self.router.rules_json = necks
            result, settle = self.with_the_switch(on=False)
        self.assertIsNone(result)
        settle.assert_not_called()
        self.transaction.assert_not_called()
        self.assertEqual([call[0][3] for call in width_for.call_args_list], [35.0, 35.0])
        self.assertIn("C6.2: no track", self.state["spokes_left"]["why"])

    def test_and_only_then_the_nets(self):
        with self.on_a_net_of_35_amps() as width_for:
            self.router.rules_json = {"nets": {"GND": {"amps": 35.0, "pad_amps": {}, "neck": {"C7.2": {"width_mm": 0.6, "length_mm": 2.0}}}}}
            result, settle = self.with_the_switch()                       # no current and no neck of ITS own
        self.assertIsNone(result)
        settle.assert_not_called()
        self.transaction.assert_not_called()
        self.assertEqual([call[0][3] for call in width_for.call_args_list], [35.0, 35.0])
        wide = "rules.json asks 154.74 mm for the net's current (35 A) - no track is that wide (at most 3 mm)"
        self.assertEqual(self.state["spokes_left"]["without"], [f"C6.2: own spoke: {wide}; to a pad: {wide}"])
        self.assertIn(f"starved thermal relief of C6.2 (GND, F.Cu), as the input brought it: left without a spoke - own spoke: {wide}",
                      self.said())

    def test_the_neck_holds_only_as_far_from_the_pad_as_rules_json_lets_it(self):
        with self.on_a_net_of_35_amps():                                  # the spoke lies 1.0 mm outside the pad
            self.router.rules_json = {"nets": {"GND": {"amps": 35.0, "neck": {"C6.2": {"width_mm": 0.6, "length_mm": 0.8}}}}}
            result, settle = self.with_the_switch()
        self.assertIsNone(result)
        settle.assert_not_called()
        self.assertIn("own spoke: rules.json asks 154.74 mm for the net's current (35 A)", self.state["spokes_left"]["without"][0])

    def test_every_pad_that_is_left_is_named_with_the_reason_that_is_true_of_it(self):
        # no track passes the exact check: what was asked and what the check named
        self.router._problems.return_value = [{"type": "clearance"}, {"type": "hole"}, {"type": "clearance"}]
        result, _settle = self.with_the_switch()
        self.assertIsNone(result)
        reason = "to a pad: a track of 0.3 mm (the net's least width) does not pass the exact check (clearance, hole)"
        self.assertEqual(self.state["spokes_left"]["without"], [f"C6.2: {reason}"])
        self.assertIn(f"starved thermal relief of C6.2 (GND, F.Cu), as the input brought it: left without a spoke - {reason}", self.said())
        self.router._problems.return_value = []
        # the time for one more judgement is not there: the pads by name, from KiCad's report
        self.state = {"asked": 2}
        self.run.reset_mock()
        self.run.time_left.return_value = 30.0
        result, _settle = self.with_the_switch()
        self.assertIsNone(result)
        self.assertEqual(self.state["spokes_left"]["without"], ["C6.2: the time for the spokes and one more judgement was not there"])
        self.assertIn("the board stands as it is - left without a spoke: C6.2", self.said())
        self.run.time_left.return_value = 500.0
        # the judge refuses the board with the spokes: they go again, and the pads are named
        self.state = {"asked": 2}
        self.run.reset_mock()
        self.run.time_left.return_value = 500.0
        result, _settle = self.with_the_switch(again=verdict(False, 2))
        self.assertIsNone(result)
        left = self.state["spokes_left"]
        self.assertEqual((left["kept"], left["without"]), (False, ["C6.2: its spoke went again (the judge refuses the board with them)"]))
        self.assertIn("the board the judge accepted stands - left without a spoke: C6.2", self.said())

    def test_a_pad_whose_spokes_end_on_an_island_of_its_pour_is_named_too(self):
        """J5.8 of foc_g431 (CHECKER-V2, 2026-12-02): its reason stood in run.json alone, and without its name."""
        report = json.loads((TMP / "report.json").read_text(encoding="utf-8"))
        report["violations"][0]["description"] = "Thermal relief connection to zone incomplete " \
            "(layer F.Cu; 1 spokes connected to isolated island)"                 # KiCad's own words for such a pad
        (TMP / "island.json").write_text(json.dumps(report), encoding="utf-8")
        for on in (True, False):
            self.state = {"asked": 2}
            self.run.reset_mock()
            self.run.time_left.return_value = 500.0
            with mock.patch("pcbx.improve.on", side_effect=lambda change, on=on: on and change == "L-734"):
                result, settle = self.ask({"verdict": dict(verdict(True, 2), after_report=str(TMP / "island.json")), "longest": 12.0})
            self.assertIsNone(result)
            settle.assert_not_called()
            self.transaction.assert_not_called()
            without = self.state["spokes_left"]["without"]
            if on:
                self.assertEqual(without, ["C6.2: its spokes end on an island of its pour - one more track onto that island joins it to "
                                           "nothing more"])
                self.assertIn("starved thermal relief of C6.2, as the input brought it: left without a spoke - its spokes end on an island",
                              self.said())
            else:                                                         # as the tree says it: no name, no line in the log
                self.assertEqual(without, ["a pad whose spokes end on an island of its pour, or that has its manual spoke already"])
                self.run.log.assert_not_called()

    def test_a_through_hole_pad_is_named_too(self):
        """KiCad calls a pad on one side 'Pad 2 [GND] of C6 on F.Cu' and a through-hole pad 'PTH pad 8 [GND] of J5' -
        with a small p. J5.8 of public_devobordo (CHECKER-V2, 2026-12-03): where pcbx reads the pad's name from KiCad's
        words - the time for the spokes was not there, or no pad of the board is found for the finding - the pad was
        left without its name in the log and in run.json."""
        report = json.loads((TMP / "report.json").read_text(encoding="utf-8"))
        report["violations"][0]["items"][1]["description"] = "PTH pad 8 [GND] of J5"
        (TMP / "through_hole.json").write_text(json.dumps(report), encoding="utf-8")
        settled = {"verdict": dict(verdict(True, 2), after_report=str(TMP / "through_hole.json")), "longest": 12.0}
        self.assertEqual(route_run._named_in(report["violations"][0]), "J5.8")
        self.assertEqual(route_run._starved_names(settled["verdict"]), ["J5.8"])
        # the time for the spokes and one more judgement is not there: the pad by its name, from KiCad's report
        self.run.time_left.return_value = 30.0
        with mock.patch("pcbx.improve.on", side_effect=lambda change: change == "L-734"):
            result, _settle = self.ask(settled)
        self.assertIsNone(result)
        self.assertEqual(self.state["spokes_left"]["without"], ["J5.8: the time for the spokes and one more judgement was not there"])
        self.assertIn("the board stands as it is - left without a spoke: J5.8", self.said())
        # pcbx.place.mend finds no pad of the board for the finding: named all the same
        self.state = {"asked": 2}
        self.run.reset_mock()
        self.run.time_left.return_value = 500.0
        self.starved_pad.return_value = (None, None, None)
        with mock.patch("pcbx.improve.on", side_effect=lambda change: change == "L-734"):
            result, _settle = self.ask(settled)
        self.assertIsNone(result)
        self.assertEqual(self.state["spokes_left"]["without"], ["J5.8: pcbx finds no pad of the board for KiCad's finding"])
        self.assertIn("starved thermal relief of J5.8, as the input brought it: left without a spoke - pcbx finds no pad", self.said())

    def test_the_switch_is_asked_only_where_a_starved_pad_is_left_on_an_accepted_board(self):
        result, _settle = self.with_the_switch(starved=0)
        self.assertIsNone(result)
        self.asked.assert_not_called()
        with mock.patch("pcbx.improve.on") as asked:
            result, _settle = self.ask({"verdict": verdict(False, 2), "longest": 12.0})        # a board the judge refused
        self.assertIsNone(result)
        asked.assert_not_called()
        result, _settle = self.with_the_switch(on=False, again=verdict(True, 0))
        self.assertIsNotNone(result)
        self.asked.assert_called_once_with("L-734")
        self.assertNotIn("asked_for", self.state["spokes_left"]["spokes"][0])          # run.json is what it was without the switch


if __name__ == "__main__":
    unittest.main()
