"""
B-371 (switch L-747, amended) - clause (7) of B-348 in two more places of pcbx.route.run: a pad that THIS RUN's own copper
starves gets its track ended nearer to the pad and laid as the pad's own connection

  (a) by `_spoke_the_rest`, on the board the judge accepted last: a pad with a current of its own that the step would
      LEAVE is asked once more with `nearer`;
  (c) by `_spokes`, at a refusal, where KiCad's COUNT of starved reliefs cannot name it: with L-759 the pads the input
      brings starved have their spokes before the first judgement (state["spokes_first"]), KiCad counts fewer starved
      reliefs than on the input, and `_spokes` returned at its first question. There the findings the judged board's
      report has and the input's has not are asked.

The row that showed it: foc_g431.route with L-759, 2026-12-06 (tmp/builder/runs/b362_row_foc_on). KiCad's errors 11 -> 1;
the one left is C37.1 - GND carries 35 A, the pad sinks 0 A -, starved by the run's copper at every judgement. `_spokes`
was called at the refusal of judgement 1 and returned (1 is not more than 11), `_spoke_the_rest` asked the pad on the
accepted board and logged

    starved thermal relief of C37.1 (GND, F.Cu), as the input brought it: left without a spoke - along the pour's
    spoke: rules.json asks 154.74 mm for the net's current (35 A) - no track is that wide (at most 3 mm); to a pad: ...

- the sentence the second test of the first class reads word for word. The board model is that of B-348's clause (7)
(pcbx/tests/test_route_spokes_width.py, the reading of 2026-12-05 13:48): C37.1 is 0.95 x 0.9 mm at (125.98, 64.64), the
zone's thermal gap 0.5 mm, pcbx.place.mend offers the track to C36.2 first and then one along the pour's own spoke to
(128.955, 64.64), 0.9 mm wide - 2.500 mm of it outside the pad, where 2.5 mm is N-011c's limit for a manual spoke.

What is tested is the decision, with stand-ins for KiCad's reports (files, in KiCad's words), for pcbx.place.mend.Spokes
and the router's exact check, and for the judgement. With the switch off, without L-759's spokes, for a pad that has no
current of its own and for a pad that gets its track anyway, every line reads what it read: the tests that say so are
green on the file before the change by their nature; the others are red there (pcbx/route/run.py 543858ece867, B-362's).

No KiCad is needed.
"""
import json
import shutil
import unittest
import uuid
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from shapely.geometry import MultiPolygon, box

from pcbx.route import run as route_run
from pcbx.route.core import MAX_TRACK_MM

ROOT = Path(__file__).resolve().parents[2]
TMP = ROOT / "tmp" / "builder" / f"test_spokes_nearer_places_{uuid.uuid4().hex[:8]}"
TOO_WIDE = f"rules.json asks 154.74 mm for the net's current (35 A) - no track is that wide (at most {MAX_TRACK_MM:g} mm)"
THE_ROWS_SENTENCE = ("starved thermal relief of C37.1 (GND, F.Cu), as the input brought it: left without a spoke - "
                     f"along the pour's spoke: {TOO_WIDE}; to a pad: {TOO_WIDE}")
NOR_NEARER = " - nor with its track ended nearer to the pad (L-747)"
ENDED_NEARER = " - ended nearer to the pad than pcbx.place.mend drew it (L-747)"
BY_THE_REPORT = ("nothing is taken off for it (KiCad's report names the pad newly; its count is not above the input's, whose "
                 "pads have their spokes - B-371)")
NOTHING = {"pads": [], "items": 0, "answered": False}


def starved(reference: str, number: str, pad_uuid: str, layer: str = "F.Cu", at=(125.98, 64.64)) -> dict:
    """A `starved_thermal` finding in KiCad's words: the zone first, then the pad."""
    return {"type": "starved_thermal", "severity": "error",
            "description": f"Thermal relief connection to zone incomplete (layer {layer}; zone min spoke count 2; actual 1)",
            "items": [{"description": "Zone [GND] on F.Cu, B.Cu and 2 more, priority 0", "pos": {"x": 107.0, "y": 43.24}, "uuid": "z"},
                      {"description": f"Pad {number} [GND] of {reference} on {layer}", "pos": {"x": at[0], "y": at[1]},
                       "uuid": pad_uuid}]}


C37 = starved("C37", "1", "pad-c37-1")
C10 = starved("C10", "2", "pad-c10-2", layer="B.Cu", at=(118.2, 71.3))
C14 = starved("C14", "2", "pad-c14-2", layer="B.Cu", at=(121.4, 58.9))


def setUpModule():
    TMP.mkdir(parents=True, exist_ok=True)
    for name, findings in (("none.json", []),                        # a board without a starved pad
                           ("input.json", [C10, C14]),               # the input: two pads it brings starved
                           ("c37.json", [C37]),                      # the run's board: the input's are cured, C37.1 is new
                           ("c10.json", [C10]),                      # ... or one of the input's is still named, nothing new
                           ("c10_c37.json", [C10, C37])):            # ... or both
        (TMP / name).write_text(json.dumps({"violations": findings}), encoding="utf-8")


def tearDownModule():
    shutil.rmtree(TMP, ignore_errors=True)


class TheBoardOfTheRow(unittest.TestCase):
    """What both classes stand on: the pad, what pcbx.place.mend offers at it, the pour, rules.json and the switches."""

    def setUp(self):
        self.on = {"L-734", "L-747"}                         # the switches that are on; every ask is kept in self.asked
        self.asked = []
        switches = mock.patch("pcbx.improve.on", side_effect=self.switch)
        switches.start()
        self.addCleanup(switches.stop)
        self.run = mock.Mock()
        self.run.time_left.return_value = 500.0
        self.router = mock.Mock()
        self.router.rules_json = {"nets": {"GND": {"amps": 35.0, "pad_amps": {"C37.1": 0.0}}}}
        self.router._problems.return_value = []              # the exact check passes whatever it is asked
        self.board = mock.Mock()
        pad = self.pad = mock.Mock()
        pad.name, pad.net = "C37.1", "GND"
        pad.polygon.return_value = box(125.505, 64.19, 126.455, 65.09)
        self.offer(along_to=128.955)
        self.spokes = mock.Mock()
        self.spokes.fill.return_value = box(126.3, 64.3, 130.0, 65.0)
        self.spokes.mend.side_effect = self.mend
        self.transaction = mock.Mock()
        self.transaction.commit.return_value = [object()]
        self.filled = mock.Mock()                            # the board KiCad filled for the judge
        self.filled.copper_zones = [SimpleNamespace(uuid="z", thermal_gap=0.5)]
        patches = [mock.patch("pcbx.place.mend.Spokes", return_value=self.spokes),
                   mock.patch("pcbx.place.mend.starved_pad", return_value=(pad, "F.Cu", "z")),
                   mock.patch("pcbx.route.core.Transaction", return_value=self.transaction),
                   mock.patch.object(route_run.Board, "load", return_value=self.filled),
                   mock.patch.object(route_run.ripup_module, "refresh")]
        _spokes, self.starved_pad, _transaction, self.load, _refresh = [patch.start() for patch in patches]
        self.addCleanup(lambda: [patch.stop() for patch in patches])

    def switch(self, change: str) -> bool:
        self.asked.append(change)
        return change in self.on

    def offer(self, along_to: float) -> None:
        """pcbx.place.mend at this pad: the track to C36.2 first, then one along the pour's own spoke to x = `along_to`."""
        here = {"kind": "track", "net": "GND", "layer": "F.Cu", "start": (125.98, 64.64), "width": 0.9}
        self.kinds = {"to a pad": {"how": "to a pad", "to": "C36.2", "pieces": [dict(here, end=(126.815, 64.59))]},
                      "along the pour's spoke": {"how": "along the pour's spoke", "to": "", "pieces": [dict(here, end=(along_to, 64.64))]}}
        self.offered = ["to a pad", "along the pour's spoke"]

    def mend(self, _pad, _layer, _zone, allow_along=True, skip=None):
        for how in self.offered:
            if how in (skip or ()) or (how == "along the pour's spoke" and not allow_along):
                continue
            return dict(self.kinds[how], pieces=[dict(piece) for piece in self.kinds[how]["pieces"]])
        return None

    def widths(self):
        """rules.json's answer: 0.1 mm for a current below 1 A, 154.74 mm for one above."""
        return mock.patch.object(route_run.rules_module, "width_for",
                                 side_effect=lambda _rules, _net, _layer, amps: 0.1 if amps < 1.0 else 154.74)

    def said(self) -> str:
        return " | ".join(str(call.args[0]) for call in self.run.log.call_args_list)

    def laid(self) -> list:
        return [(piece["start"], tuple(round(value, 6) for value in piece["end"]), piece["width"])
                for piece in self.transaction.lay.call_args[0][0]]


class TheRestAsksAPadItWouldLeaveOnceMoreWithItsTrackEndedNearer(TheBoardOfTheRow):
    """(a) `_spoke_the_rest`: the accepted board has ONE starved relief, C37.1's (KiCad's report c37.json)."""

    def ask(self, again=None, starved_left: int = 1):
        def accepted(count: int) -> dict:
            by_type = {"starved_thermal": count} if count else {}
            return {"ok": True, "breaks": [], "drc": {"after": {"errors": count, "errors_by_type": by_type, "unconnected": 113}},
                    "after_report": str(TMP / "c37.json"), "after_filled_board": str(TMP / "filled.kicad_pcb")}

        def judged(*_arguments):
            self.assertTrue(self.state.get("ask_once"))               # one judgement: nothing mended, nothing taken off
            self.state["asked"] += 1
            return {"verdict": accepted(again), "target": "new", "router": self.router, "board": self.board, "longest": 270.0}

        self.state = {"asked": 2}
        with mock.patch.object(route_run, "_settle", side_effect=judged) as settle, self.widths() as width_for:
            result = route_run._spoke_the_rest(self.run, self.router, self.board, mock.Mock(), None, {}, {}, {}, "jlcpcb", (),
                                               self.state, {"verdict": accepted(starved_left), "longest": 270.0})
        self.currents = [call[0][3] for call in width_for.call_args_list]
        return result, settle

    # ------------------------------------------------------------------ the change (red on the file before it)
    def test_a_pad_the_runs_own_copper_starved_gets_the_nearer_track_on_the_accepted_board(self):
        result, settle = self.ask(again=0)
        self.assertIsNotNone(result)                         # the board with the track is the result
        settle.assert_called_once()                          # ... after ONE judgement
        self.assertEqual(self.laid(), [((125.98, 64.64), (128.905, 64.64), 0.9)])    # 2.45 mm outside the pad: the limit less 0.05
        self.assertEqual(self.currents, [35.0, 35.0, 35.0, 0.0])    # as the step always asked - then once more: the pad's 0 A
        spoke = self.state["spokes_left"]["spokes"][0]
        self.assertEqual((spoke["pad"], spoke["how"], spoke["width_mm"], spoke["rules_mm"], spoke["amps"], spoke["read_as"]),
                         ("C37.1", "along the pour's spoke", 0.9, 0.1, 0.0, "the pad's connection"))
        self.assertIs(spoke["ended_nearer"], True)
        self.assertEqual(spoke["asked_for"], "the pad's own current")
        self.assertIn("starved thermal relief of C37.1 (GND, F.Cu), as the input brought it: a manual spoke along the pour's spoke, "
                      "1 track(s) of 0.9 mm (rules.json asks 0.1 mm for 0 A, the pad's connection)" + ENDED_NEARER, self.said())
        self.assertEqual(self.state["spoked"], {"C37.1"})
        self.run.deviation.assert_called_once()              # along the pour's own spoke and it stays: its row in deviations.csv
        self.assertEqual(self.asked.count("L-747"), 1)

    def test_with_the_switch_off_the_pad_is_left_with_the_sentence_of_the_row(self):
        self.on = {"L-734"}
        result, settle = self.ask(again=0)
        self.assertIsNone(result)
        settle.assert_not_called()
        self.transaction.lay.assert_not_called()
        self.assertEqual(self.currents, [35.0, 35.0])        # both kinds as conductors of the net, and nothing more
        self.assertEqual(str(self.run.log.call_args_list[0].args[0]), THE_ROWS_SENTENCE)      # foc_g431.route, 08:51:23
        self.assertEqual(self.state["spokes_left"]["without"], ["C37.1: " + THE_ROWS_SENTENCE.split("left without a spoke - ")[1]])
        self.assertEqual(self.asked.count("L-747"), 1)       # asked where such a pad would be left - and it is off

    def test_where_no_nearer_end_makes_it_the_pads_spoke_the_pad_is_left_and_the_log_says_it_was_asked(self):
        # the track is not too long (1.5 mm outside the pad); its foot stands on ANOTHER island of the pour, beyond a moat
        self.offer(along_to=127.955)
        self.spokes.fill.return_value = MultiPolygon([box(126.3, 64.3, 127.0, 65.0), box(127.5, 64.3, 130.0, 65.0)])
        result, settle = self.ask(again=0)
        self.assertIsNone(result)
        settle.assert_not_called()
        self.transaction.lay.assert_not_called()
        self.assertEqual(self.currents, [35.0, 35.0, 35.0, 35.0])    # asked twice, a conductor of the net both times
        self.assertIn(THE_ROWS_SENTENCE + NOR_NEARER, self.said())
        self.assertTrue(self.state["spokes_left"]["without"][0].endswith(NOR_NEARER))

    def test_the_board_with_the_nearer_track_is_the_result_only_if_the_judgement_makes_it_better(self):
        result, settle = self.ask(again=1)                   # KiCad counts one starved relief as before: the track goes again
        self.assertIsNone(result)
        settle.assert_called_once()
        self.board.undo.assert_called_once()
        left = self.state["spokes_left"]
        self.assertEqual((left["kept"], left["without"]),
                         (False, ["C37.1: its spoke went again (KiCad counts 1 starved thermal relief(s) as before)"]))
        self.run.deviation.assert_not_called()               # no row for a spoke that did not stay

    # ------------------------------------------------------------------ what stays as it was (green before the change too)
    def test_the_switch_is_not_asked_for_a_pad_that_gets_its_track_anyway(self):
        self.offer(along_to=127.955)                         # 1.5 mm outside the pad, on the pad's own piece: a manual spoke as it is
        result, _settle = self.ask(again=0)
        self.assertIsNotNone(result)
        self.assertEqual(self.laid(), [((125.98, 64.64), (127.955, 64.64), 0.9)])    # the track as pcbx.place.mend drew it
        self.assertNotIn("L-747", self.asked)
        self.assertNotIn("ended_nearer", self.state["spokes_left"]["spokes"][0])    # run.json is what it was
        self.assertNotIn("L-747", self.said())

    def test_the_switch_is_not_asked_for_a_pad_without_a_current_of_its_own(self):
        self.router.rules_json = {"nets": {"GND": {"amps": 35.0}}}       # no `pad_amps`, no neck: the net's 35 A decide
        result, settle = self.ask(again=0)
        self.assertIsNone(result)
        settle.assert_not_called()
        self.assertNotIn("L-747", self.asked)
        self.assertEqual(str(self.run.log.call_args_list[0].args[0]), THE_ROWS_SENTENCE)
        self.router.rules_json = {"nets": {}}                # a net without a current: its track is laid as before
        self.run.reset_mock()
        self.run.time_left.return_value = 500.0
        result, _settle = self.ask(again=0)
        self.assertIsNotNone(result)
        self.assertEqual(self.laid(), [((125.98, 64.64), (126.815, 64.59), 0.9)])    # the first kind the mend offers, as it drew it
        self.assertNotIn("L-747", self.asked)


class TheSettleAsksWhatKiCadsReportNamesNewly(TheBoardOfTheRow):
    """(c) `_spokes` at a refusal. The input's report (input.json) names C10.2 and C14.2; L-759 laid their spokes first."""

    def ask(self, after: str = "c37.json", had: int = 2, have: int = 1, first=("C10.2", "C14.2"), before: str = "input.json"):
        refused = {"ok": False, "drc": {"before": {"errors_by_type": {"starved_thermal": had} if had else {}},
                                        "after": {"errors_by_type": {"starved_thermal": have} if have else {}}},
                   "before_report": str(TMP / before), "after_report": str(TMP / after),
                   "after_filled_board": str(TMP / "filled.kicad_pcb")}
        self.state = {"spokes_first": {"pads": list(first)}, "spoked": set(first)} if first else {}
        with self.widths() as width_for:
            done = route_run._spokes(self.run, self.router, None, refused, {}, self.state)
        self.currents = [call[0][3] for call in width_for.call_args_list]
        return done

    # ------------------------------------------------------------------ the change (red on the file before it)
    def test_a_pad_this_runs_copper_starves_gets_its_nearer_track_though_kicad_counts_fewer_than_on_the_input(self):
        done = self.ask()                                    # 1 starved relief where the input has 2: not "more"
        self.assertEqual(done, {"pads": ["C37.1"], "items": 1, "answered": False})    # the take-off is told nothing new
        self.assertEqual(self.laid(), [((125.98, 64.64), (128.905, 64.64), 0.9)])
        self.assertEqual(self.currents, [35.0, 35.0, 35.0, 0.0])
        self.assertIn("a manual spoke along the pour's spoke, 1 track(s) of 0.9 mm (rules.json asks 0.1 mm for the pad's own current, "
                      "0 A: read as the pad's connection, ended nearer to the pad than pcbx.place.mend drew it; L-747) - "
                      + BY_THE_REPORT, self.said())
        self.assertEqual(self.state["spoked"], {"C10.2", "C14.2", "C37.1"})
        self.run.deviation.assert_called_once()
        self.assertEqual(self.starved_pad.call_args[0][0], C37)

    def test_only_the_pad_that_is_new_is_asked_where_one_of_the_inputs_is_still_named(self):
        done = self.ask(after="c10_c37.json", have=2)        # 2 where the input has 2: C10.2 as the input brought it, C37.1 new
        self.assertEqual(done, {"pads": ["C37.1"], "items": 1, "answered": False})
        self.assertEqual([call[0][0] for call in self.starved_pad.call_args_list], [C37])

    def test_a_new_pad_on_a_net_without_a_current_gets_its_spoke_as_the_settle_always_laid_it(self):
        self.router.rules_json = {"nets": {}}
        done = self.ask()
        self.assertEqual(done, {"pads": ["C37.1"], "items": 1, "answered": False})
        self.assertEqual(self.laid(), [((125.98, 64.64), (126.815, 64.59), 0.9)])    # the real second way, as the mend drew it
        self.assertIn("a manual spoke to C36.2, 1 track(s) - " + BY_THE_REPORT, self.said())

    def test_with_the_switch_off_the_count_decides_and_no_board_is_read(self):
        self.on = {"L-734"}
        self.assertEqual(self.ask(), NOTHING)
        self.assertEqual(self.asked, ["L-747"])              # asked where L-759's spokes stand and a starved relief is left
        self.load.assert_not_called()
        self.transaction.lay.assert_not_called()
        self.run.log.assert_not_called()

    def test_where_every_starved_pad_is_one_the_input_brought_no_board_is_read(self):
        self.assertEqual(self.ask(after="c10.json"), NOTHING)
        self.assertEqual(self.asked, ["L-747"])
        self.load.assert_not_called()
        self.starved_pad.assert_not_called()
        self.run.log.assert_not_called()

    def test_reports_that_cannot_be_read_leave_everything_as_it_is(self):
        self.assertEqual(self.ask(after="not_there.json"), NOTHING)
        self.assertIn("no manual spokes for the starved pads (FileNotFoundError", self.said())
        self.transaction.lay.assert_not_called()

    # ------------------------------------------------------------------ what stays as it was (green before the change too)
    def test_without_the_inputs_spokes_laid_first_the_count_decides_as_before(self):
        self.assertEqual(self.ask(first=None), NOTHING)      # L-759 off, or no pad served: 1 is not more than 2
        self.assertEqual(self.asked, [])                     # ... and the switch is not asked
        self.load.assert_not_called()
        self.run.log.assert_not_called()

    def test_a_board_without_a_starved_relief_asks_nothing(self):
        self.assertEqual(self.ask(after="none.json", have=0), NOTHING)
        self.assertEqual(self.asked, [])
        self.load.assert_not_called()

    def test_where_kicad_counts_more_than_on_the_input_every_line_is_the_old_one(self):
        for first in (None, ("C10.2", "C14.2")):
            self.run.reset_mock()
            self.transaction.reset_mock()
            done = self.ask(before="none.json", had=0, first=first)     # the input has none, the board one: HR-OUT-03
            self.assertEqual(done, {"pads": ["C37.1"], "items": 1, "answered": True}, first)
            self.assertEqual(self.laid(), [((125.98, 64.64), (128.905, 64.64), 0.9)])
            self.assertTrue(self.said().endswith("ended nearer to the pad than pcbx.place.mend drew it; L-747) - nothing is taken off "
                                                 "for it"), self.said())


if __name__ == "__main__":
    unittest.main()
