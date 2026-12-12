"""
B-348 (switch L-747) - the settle's manual spoke for a pad KiCad calls starved NEWLY, where the net's whole current
has no track and the pad has a current of its own: pcbx.route.run._spokes asks pcbx.route.run._spoke_by_pad.

`_spokes` answers a `starved_thermal` the input does not have with a track from the pad to its pour BEFORE anything
is taken off for it, and it asked every such track for the NET's whole current (N-011). Since N-011c the judge reads
a short track from a pad onto the piece of pour its own spokes reach as part of the PAD's connection, and
`_spoke_the_rest` (L-722) gives that track the width of the pad's own current - `_spokes` was never brought to that
rule. K-504, foc_g431.route: C37.1, the ground pin of a crystal's load capacitor, sinks 0 A on GND with 35 A (154.74
mm: no track is that wide). The pad was left to the take-off at two judgements, the last board of the run was refused
for that one pad, and the run published its checkpoint with 127 connections open where the refused board had about
98. The same sentence of the log stands for U6.4 on foc_g431.place and for U17.2 on automation.place (GND 2 A there,
the pad 0.02 A).

What is tested here is the decision, with stand-ins for KiCad's two reports (files, in KiCad's words), for
pcbx.place.mend.Spokes (BUILDER-C's, tested with KiCad in test_placer.py) and for the router's exact check:
  * with the switch on, a pad that has a current of its own gets the short track at the width that current asks for -
    never narrower than pcbx.place.mend found it - where the net's whole current had no track: because no track is
    that wide, or because a track that wide does not pass the exact check. The log says what the width was asked
    for; a spoke along the pour's own spoke gets its row in deviations.csv, as it always did;
  * a track to another pad, a longer track and a track onto another island of the pour stay conductors of the net:
    nothing is laid, and the log names every kind with the reason that is true of it; a helper that fails leaves the
    pad to the take-off;
  * the switch is asked there and nowhere else;
  * NOTHING ELSE CHANGES: a pad without a current of its own is asked as before (also where rules.json names a neck
    for it and L-734 is on); a pad whose track passes at the net's width gets that track; a net without a current;
    and with the switch off the pad is left to the take-off with the sentence the log always had.

ON THE FILE BEFORE THE CHANGE (pcbx/route/run.py b7a6ea0847f7, B-342's) the six tests of the first three points are
red; the four of the last point are green there by their nature - they say what stays as it was.

CLAUSE (7) OF B-348 (2026-12-05, the same switch; the last class of this file). The row of that day gave C37.1 its spoke
at the THIRD judgement, not at the first: at the first refusal pcbx.place.mend drew its track along the pour's spoke
from (125.98, 64.64) to (128.955, 64.64) - 2.500 mm of it outside the pad, where the zone's thermal gap (0.5 mm) + 2.0 mm
is N-011c's limit for a manual spoke. The judge takes such a track with the pad up to the limit + 1e-6;
`_reads_as_spoke` says no from the limit - 0.001 on, and that margin stays. So `_spoke_by_pad`, asked by `_spokes` under
L-747 and by nobody else (`nearer`), ENDS A TRACK THAT IS NO SPOKE ONLY FOR ITS LENGTH NEARER TO THE PAD - the limit less
0.05 mm first, then the mend's own shorter steps - and asks it as the pad's connection. Three tests with the numbers of
that reading (job_b348_read_kinds_20261205-134807), red on the draft of the morning (run.py 3f4d921e9431).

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

ROOT = Path(__file__).resolve().parents[2]
TMP = ROOT / "tmp" / "builder" / f"test_spokes_width_{uuid.uuid4().hex[:8]}"
STARVED = "starved thermal relief of C37.1 (GND, F.Cu): "
NO_TRACK = STARVED + "no track from the pad to its pour passes the exact check"
THE_OLD_SENTENCE = NO_TRACK + " at the width its current asks for"
NOR_BY_THE_PAD = THE_OLD_SENTENCE + " - nor as the pad's own connection (L-747): "
TOO_WIDE = "rules.json asks 154.74 mm for the net's current (35 A) - no track is that wide (at most 3 mm)"
NOTHING = {"pads": [], "items": 0, "answered": False}
ITS_SPOKE = {"pads": ["C37.1"], "items": 1, "answered": True}


def setUpModule():
    TMP.mkdir(parents=True, exist_ok=True)
    (TMP / "before.json").write_text(json.dumps({"violations": []}), encoding="utf-8")
    (TMP / "after.json").write_text(json.dumps({"violations": [
        {"type": "starved_thermal", "severity": "error",
         "description": "Thermal relief connection to zone incomplete (layer F.Cu; zone min spoke count 2; actual 1)",
         "items": [{"description": "Zone [GND] on F.Cu, B.Cu and 2 more, priority 0", "pos": {"x": 107.0, "y": 43.24}, "uuid": "z"},
                   {"description": "Pad 1 [GND] of C37 on F.Cu", "pos": {"x": 125.98, "y": 64.64}, "uuid": "p"}]}]}),
        encoding="utf-8")


def tearDownModule():
    shutil.rmtree(TMP, ignore_errors=True)


def track(end, width: float = 0.3) -> dict:
    """A track of GND on F.Cu from the middle of the pad to `end`, as pcbx.place.mend gives it (the pour's 0.3 mm)."""
    return {"kind": "track", "net": "GND", "layer": "F.Cu", "start": (0.5, 0.5), "end": tuple(end), "width": width}


class TheSettlesSpokeForAPadWithACurrentOfItsOwn(unittest.TestCase):
    """The board model: the pad C37.1 of GND, 1 x 1 mm with its corner at the origin; the piece of pour its own spoke
    reaches lies to its right (x 0.9 .. 5.0); GND carries 35 A and C37.1 sinks 0 A of them. pcbx.place.mend offers a
    track to the next pad first (to x = 4.0) and then a spoke of the pad's own (to x = 2.0: 1.0 mm outside the pad)."""

    def setUp(self):
        self.on = {"L-747"}                                  # the switches that are on; every ask is kept in self.asked
        self.asked = []
        switches = mock.patch("pcbx.improve.on", side_effect=self.switch)
        switches.start()
        self.addCleanup(switches.stop)
        self.run = mock.Mock()
        self.router = mock.Mock()
        self.router.rules_json = {"nets": {"GND": {"amps": 35.0, "pad_amps": {"C37.1": 0.0}}}}
        self.router._problems.return_value = []              # the exact check passes whatever it is asked
        pad = self.pad = mock.Mock()
        pad.name, pad.net = "C37.1", "GND"
        pad.polygon.return_value = box(0.0, 0.0, 1.0, 1.0)
        self.kinds = {"to a pad": {"how": "to a pad", "to": "C36.2", "pieces": [track((4.0, 0.5))]},
                      "own spoke": {"how": "own spoke", "to": "", "pieces": [track((2.0, 0.5))]},
                      "along the pour's spoke": {"how": "along the pour's spoke", "to": "", "pieces": [track((1.4, 0.5))]}}
        self.offered = ["to a pad", "own spoke"]             # what pcbx.place.mend finds at this pad, the first first
        self.mends = []                                      # (allow_along, skip) of every call - skip None: `_spokes` itself
        self.spokes = mock.Mock()
        self.spokes.fill.return_value = box(0.9, 0.3, 5.0, 0.7)
        self.spokes.mend.side_effect = self.mend
        self.transaction = mock.Mock()
        self.transaction.commit.return_value = [object()]
        self.filled = mock.Mock()                            # the board KiCad filled for the judge (no zone it can read: gap 0)
        for patch in (mock.patch("pcbx.place.mend.Spokes", return_value=self.spokes),
                      mock.patch("pcbx.place.mend.starved_pad", return_value=(pad, "F.Cu", "z")),
                      mock.patch("pcbx.route.core.Transaction", return_value=self.transaction),
                      mock.patch.object(route_run.Board, "load", return_value=self.filled)):
            patch.start()
            self.addCleanup(patch.stop)

    def switch(self, change: str) -> bool:
        self.asked.append(change)
        return change in self.on

    def mend(self, _pad, _layer, _zone, allow_along=True, skip=None):
        self.mends.append((allow_along, None if skip is None else tuple(skip)))
        for how in self.offered:
            if how in (skip or ()) or (how == "along the pour's spoke" and not allow_along):
                continue
            return dict(self.kinds[how], pieces=[dict(piece) for piece in self.kinds[how]["pieces"]])
        return None

    def widths(self, small: float = 0.1, large: float = 154.74):
        """rules.json's answer: `small` mm for a current below 1 A, `large` mm for one above."""
        return mock.patch.object(route_run.rules_module, "width_for",
                                 side_effect=lambda _rules, _net, _layer, amps: small if amps < 1.0 else large)

    def ask(self) -> dict:
        """`_spokes` on a board the judge refused: KiCad counts ONE starved thermal relief, the input none."""
        refused = {"ok": False, "drc": {"before": {"errors_by_type": {}}, "after": {"errors_by_type": {"starved_thermal": 1}}},
                   "before_report": str(TMP / "before.json"), "after_report": str(TMP / "after.json"),
                   "after_filled_board": str(TMP / "filled.kicad_pcb")}
        self.state = {}
        return route_run._spokes(self.run, self.router, None, refused, {}, self.state)

    def said(self) -> str:
        """The last line of the log."""
        return str(self.run.log.call_args_list[-1].args[0])

    def laid(self) -> list:
        return [(piece["end"], piece["width"]) for piece in self.transaction.lay.call_args[0][0]]

    def currents_asked(self, width_for) -> list:
        return [call[0][3] for call in width_for.call_args_list]

    # ------------------------------------------------------------------ the change (red on the file before it)
    def test_a_small_current_of_its_own_on_a_net_with_a_large_one_gets_its_spoke_at_the_pads_width(self):
        with self.widths() as width_for:                     # foc_g431.route: C37.1 sinks 0 A, GND carries 35 A
            done = self.ask()
        self.assertEqual(done, ITS_SPOKE)                    # ... and it was the only new error: nothing is to be taken off
        self.assertEqual(self.laid(), [((2.0, 0.5), 0.3)])   # 0.1 mm asked: the pour's own 0.3 mm stay
        self.assertIs(self.router._problems.call_args[0][0], self.transaction.lay.call_args[0][0])   # the exact check passed THAT track
        self.assertEqual(self.currents_asked(width_for), [35.0, 35.0, 35.0, 0.0])
        # `_spokes` asks as it always did (a real second way, then along the spoke) - then `_spoke_by_pad`, kind by kind
        self.assertEqual(self.mends, [(False, None), (True, None), (True, ()), (True, ("to a pad",))])
        self.assertEqual(self.asked, ["L-747"])
        self.assertEqual(self.state["spoked"], {"C37.1"})
        self.assertEqual(self.said(), STARVED + "a manual spoke own spoke, 1 track(s) of 0.3 mm (rules.json asks 0.1 mm for the pad's "
                                                "own current, 0 A: read as the pad's connection; L-747) - nothing is taken off for it")
        self.transaction.commit.assert_called_once_with()
        self.run.deviation.assert_not_called()               # a spoke of the pad's own is a real second way

    def test_where_a_track_of_the_nets_width_has_no_room_the_pads_width_is_tried(self):
        self.router.rules_json = {"nets": {"GND": {"amps": 2.0, "pad_amps": {"C37.1": 0.02}}}}       # automation.place: U17.2
        self.offered = ["own spoke"]
        self.router._problems.side_effect = lambda pieces: [{"type": "clearance"}] if max(piece["width"] for piece in pieces) > 1.0 else []
        with self.widths(small=0.25, large=1.2) as width_for:
            done = self.ask()
        self.assertEqual(done, ITS_SPOKE)
        self.assertEqual(self.laid(), [((2.0, 0.5), 0.3)])   # 0.25 mm asked: the pour's own 0.3 mm stay
        self.assertEqual(self.currents_asked(width_for), [2.0, 2.0, 0.02])
        self.assertEqual([max(piece["width"] for piece in call[0][0]) for call in self.router._problems.call_args_list], [1.2, 1.2, 0.3])
        self.assertIn("1 track(s) of 0.3 mm (rules.json asks 0.25 mm for the pad's own current, 0.02 A: read as the pad's connection; "
                      "L-747) - nothing is taken off for it", self.said())

    def test_a_track_to_another_pad_a_longer_one_and_one_onto_another_island_stay_conductors_of_the_net(self):
        islands = MultiPolygon([box(0.9, 0.3, 1.4, 0.7), box(1.8, 0.3, 5.0, 0.7)])        # the pad's own piece ends at 1.4
        sliver = MultiPolygon([box(0.9, 0.3, 1.05, 0.7), box(1.8, 0.3, 5.0, 0.7)])        # ... or 0.05 mm beyond the pad
        for how, end, fill in (("to a pad", (4.0, 0.5), None),                             # nothing but a track to the next pad
                               ("own spoke", (3.6, 0.5), sliver),                          # 2.6 mm beyond the pad, and no nearer end
                               #                                                             stands on the pad's own piece (clause (7))
                               ("own spoke", (2.0, 0.5), islands)):                        # its foot stands on the other island
            self.offered = [how]
            self.kinds[how] = dict(self.kinds[how], pieces=[track(end)])
            self.spokes.fill.return_value = box(0.9, 0.3, 5.0, 0.7) if fill is None else fill
            self.transaction.reset_mock()
            self.asked, self.mends = [], []
            with self.widths() as width_for:
                done = self.ask()
            self.assertEqual(done, NOTHING, (how, end))
            self.transaction.lay.assert_not_called()
            self.assertEqual(self.currents_asked(width_for), [35.0, 35.0, 35.0], (how, end))     # asked as a conductor each time
            self.assertEqual(self.asked, ["L-747"], (how, end))
            self.assertEqual(self.said(), NOR_BY_THE_PAD + f"{how}: {TOO_WIDE}", (how, end))

    def test_a_spoke_along_the_pours_own_spoke_gets_its_row_in_deviations_csv(self):
        self.offered = ["along the pour's spoke"]            # the pad has one way out of its pour
        with self.widths():
            done = self.ask()
        self.assertEqual(done, ITS_SPOKE)
        self.assertEqual(self.laid(), [((1.4, 0.5), 0.3)])
        self.assertEqual(self.mends, [(False, None), (True, None), (True, ())])
        self.assertIn("a manual spoke along the pour's spoke, 1 track(s) of 0.3 mm (rules.json asks 0.1 mm for the pad's own current, 0 A",
                      self.said())
        self.run.deviation.assert_called_once()
        named = self.run.deviation.call_args
        self.assertEqual((named[0], named[1]["item"], named[1]["other"]),
                         (("route", "C37.1", "other"), "manual spoke along the pour's own spoke", "GND"))

    def test_a_helper_that_fails_leaves_the_pad_to_the_take_off(self):
        self.offered = ["own spoke"]
        self.spokes.fill.side_effect = RuntimeError("no fill of GND on F.Cu")
        with self.widths():
            done = self.ask()
        self.assertEqual(done, NOTHING)
        self.transaction.lay.assert_not_called()
        self.assertEqual(self.said(), "no manual spoke for a starved pad (RuntimeError: no fill of GND on F.Cu)")
        self.assertNotIn("C37.1", self.state["spoked"])

    def test_the_switch_is_asked_where_the_nets_current_had_no_track_for_such_a_pad_and_nowhere_else(self):
        self.on = set()                                      # off: asked all the same - run.json names it among `used`
        with self.widths():
            self.ask()
        self.assertEqual(self.asked, ["L-747"])

    # ------------------------------------------------------------------ what stays as it was (green before and after)
    def test_with_the_switch_off_the_pad_is_left_to_the_take_off_with_the_sentence_the_log_always_had(self):
        self.on = set()
        with self.widths() as width_for:
            done = self.ask()
        self.assertEqual(done, NOTHING)
        self.transaction.lay.assert_not_called()
        self.router._problems.assert_not_called()            # 154.74 mm: no track is that wide - nothing to check
        self.assertEqual(self.mends, [(False, None), (True, None)])
        self.assertEqual(self.currents_asked(width_for), [35.0, 35.0])
        self.assertEqual(self.said(), THE_OLD_SENTENCE)
        self.assertEqual(self.state["spoked"], set())

    def test_a_pad_without_a_current_of_its_own_is_asked_as_before(self):
        self.on = {"L-747", "L-734"}                         # ... also where rules.json names a neck for it and L-734 is on
        self.router.rules_json = {"nets": {"GND": {"amps": 35.0, "pad_amps": {"C36.2": 0.03},
                                                   "neck": {"C37.1": {"width_mm": 0.6, "length_mm": 2.0}}}}}
        with self.widths() as width_for:
            done = self.ask()
        self.assertEqual(done, NOTHING)
        self.transaction.lay.assert_not_called()
        self.assertEqual(self.mends, [(False, None), (True, None)])           # pcbx.place.mend is asked as it always was
        self.assertEqual(self.currents_asked(width_for), [35.0, 35.0])        # ... and rules.json for the net's whole current
        self.assertEqual(self.asked, [])                                      # no switch is asked for this pad
        self.assertEqual(self.said(), THE_OLD_SENTENCE)

    def test_a_pad_whose_track_passes_at_the_nets_width_gets_that_track_as_before(self):
        self.router.rules_json = {"nets": {"GND": {"amps": 2.0, "pad_amps": {"C37.1": 0.02}}}}
        self.offered = ["own spoke"]
        with self.widths(small=0.25, large=0.5) as width_for:
            done = self.ask()
        self.assertEqual(done, ITS_SPOKE)
        self.assertEqual(self.laid(), [((2.0, 0.5), 0.5)])   # the net's 2 A: 0.5 mm, as `_spokes` always laid it
        self.assertEqual(self.currents_asked(width_for), [2.0])
        self.assertEqual(self.mends, [(False, None)])
        self.assertEqual(self.asked, [])                     # the switch is not asked: such a row keeps its board, on or off
        self.assertEqual(self.said(), STARVED + "a manual spoke own spoke, 1 track(s) - nothing is taken off for it")

    def test_a_net_without_a_current_is_asked_as_before(self):
        self.router.rules_json = {"nets": {"GND": {"amps": 0, "pad_amps": {"C37.1": 0.0}}}}
        self.router._problems.return_value = [{"type": "clearance"}]
        with self.widths() as width_for:
            done = self.ask()
        self.assertEqual(done, NOTHING)
        width_for.assert_not_called()
        self.assertEqual(self.asked, [])
        self.assertEqual(self.said(), NO_TRACK)


class ATrackThatIsNoSpokeOnlyForItsLengthIsEndedNearer(unittest.TestCase):
    """B-348 clause (7), the numbers of the reading of 2026-12-05 13:48 (foc_g431.route, the board of the first
    refusal): C37.1 is 0.95 mm along x and 0.9 mm along y at (125.98, 64.64); the zone KiCad names has a thermal gap of
    0.5 mm, so a manual spoke may run 2.5 mm beyond the pad; pcbx.place.mend offers the track to C36.2 first and then one
    along the pour's own spoke to (128.955, 64.64), 0.9 mm wide - 2.500 mm of it outside the pad, its foot on the pad's
    own piece of pour."""
    setUp = TheSettlesSpokeForAPadWithACurrentOfItsOwn.setUp
    switch = TheSettlesSpokeForAPadWithACurrentOfItsOwn.switch
    mend = TheSettlesSpokeForAPadWithACurrentOfItsOwn.mend
    widths = TheSettlesSpokeForAPadWithACurrentOfItsOwn.widths
    ask = TheSettlesSpokeForAPadWithACurrentOfItsOwn.ask
    said = TheSettlesSpokeForAPadWithACurrentOfItsOwn.said

    def the_first_refusal(self, fill=None):
        self.pad.polygon.return_value = box(125.505, 64.19, 126.455, 65.09)
        self.filled.copper_zones = [SimpleNamespace(uuid="z", thermal_gap=0.5)]
        self.spokes.fill.return_value = box(126.3, 64.3, 130.0, 65.0) if fill is None else fill
        here = {"kind": "track", "net": "GND", "layer": "F.Cu", "start": (125.98, 64.64), "width": 0.9}
        self.kinds = {"to a pad": {"how": "to a pad", "to": "C36.2", "pieces": [dict(here, end=(126.815, 64.59))]},
                      "along the pour's spoke": {"how": "along the pour's spoke", "to": "", "pieces": [dict(here, end=(128.955, 64.64))]}}
        self.offered = ["to a pad", "along the pour's spoke"]

    def laid_end(self) -> tuple:
        pieces = self.transaction.lay.call_args[0][0]
        self.assertEqual(len(pieces), 1)
        self.assertEqual((pieces[0]["start"], pieces[0]["width"]), ((125.98, 64.64), 0.9))    # the same track, the pour's width
        return pieces[0]["end"]

    def test_the_track_of_the_first_refusal_is_ended_nearer_and_is_the_pads_spoke(self):
        self.the_first_refusal()
        with self.widths() as width_for:
            done = self.ask()
        self.assertEqual(done, ITS_SPOKE)                    # the spoke comes at THIS refusal: nothing is taken off for the pad
        end = self.laid_end()
        self.assertAlmostEqual(end[0], 128.905, places=6)    # 2.45 mm outside the pad: the limit of 2.5 mm less 0.05 mm
        self.assertAlmostEqual(end[1], 64.64, places=6)
        self.assertEqual([call[0][3] for call in width_for.call_args_list], [35.0, 35.0, 35.0, 0.0])
        self.assertIn("a manual spoke along the pour's spoke, 1 track(s) of 0.9 mm (rules.json asks 0.1 mm for the pad's own current, "
                      "0 A: read as the pad's connection, ended nearer to the pad than pcbx.place.mend drew it; L-747) - nothing is "
                      "taken off for it", self.said())
        self.run.deviation.assert_called_once()              # along the pour's own spoke: its row in deviations.csv, as always

    def test_where_the_nearer_end_finds_no_pour_of_the_pads_own_the_mends_shorter_steps_are_taken(self):
        # the pad's own piece of pour ends 1.145 mm beyond the pad; the mend's foot stood on another piece, beyond a moat
        self.the_first_refusal(fill=MultiPolygon([box(126.3, 64.3, 127.6, 65.0), box(128.0, 64.3, 130.0, 65.0)]))
        with self.widths():
            done = self.ask()
        self.assertEqual(done, ITS_SPOKE)
        end = self.laid_end()                                # 2.45, 2.1 and 1.7 mm stand on the other piece, 1.3 mm in the moat:
        self.assertAlmostEqual(end[0], 127.455, places=6)    # the gap + 0.5 mm = 1.0 mm outside the pad is the first on its own
        self.assertAlmostEqual(end[1], 64.64, places=6)

    def test_it_is_ended_nearer_only_where_it_is_asked(self):
        self.the_first_refusal()
        self.offered = ["along the pour's spoke"]
        with self.widths():
            as_the_other_steps_ask = route_run._spoke_by_pad(self.router, self.spokes, self.filled, self.pad, "F.Cu", "z")
            as_the_settle_asks = route_run._spoke_by_pad(self.router, self.spokes, self.filled, self.pad, "F.Cu", "z", nearer=True)
        _done, pieces, _asked, current, manual, _tried, why_not, _by = as_the_other_steps_ask
        self.assertEqual((pieces, current, manual), ([], 35.0, False))       # `_spoke_the_rest`, the checkpoint: a conductor, as before
        self.assertIn("rules.json asks 154.74 mm for the net's current (35 A)", why_not["along the pour's spoke"])
        _done, pieces, asked, current, manual, _tried, _why_not, by = as_the_settle_asks
        self.assertEqual((len(pieces), asked, current, manual, by), (1, 0.1, 0.0, True, "the pad's own current"))
        self.assertAlmostEqual(pieces[0]["end"][0], 128.905, places=6)


if __name__ == "__main__":
    unittest.main()
