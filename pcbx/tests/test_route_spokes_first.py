"""
B-362 (switch L-759) - THE PADS THE BOARD BRINGS STARVED GET THEIR MANUAL SPOKES FIRST: pcbx.route.run._spoke_first.

`_spoke_the_rest` (L-722 / L-734) serves the starved thermal reliefs the input brings on the LAST board the judge
accepts and pays one more judgement for them out of the end's time. K-504: foc_g431.route falls back to its checkpoint
with its 11 (one judgement takes 182 s there), esc_rev1.place stands with TP13.1 - '217 s of the time limit are left
and the spokes with one more judgement take about 226 s'. With the switch the pads KiCad's report of the board names
get their track BEFORE any copper of the run is laid: the judgement that makes the checkpoint judges it with the
critical nets, and no judgement is spent on the spokes.

The step is a decision before the first net, so what is tested here is the decision - with stand-ins for KiCad's
report, for pcbx.place.mend (BUILDER-C's, tested there), for the router's transaction and for KiCad's check of a
placed board:
  * nothing is asked and nothing is read where the input's report counts no starved thermal - not one switch;
  * with L-759 off, or L-722 off, nothing is done (asked, and no);
  * with them on every starved pad of the input's report gets the track `_spoke_by_pad` gives it, found on the
    judge's own fill of the input, laid through the router's transaction and LOCKED; no judgement is asked; what
    run.json says (`spokes_first`) names the pads, the tracks, what rules.json asked and the board they were found on;
    the log's lines end on '(L-759)';
  * a pad whose spokes end on an island of its pour, a pad pcbx.place.mend finds no track for and a pad whose track
    cannot be laid get none - each is named with its reason, and the pads after it are served;
  * a report that cannot be read costs nothing but its line;
  * where parts were placed first the judge's `before` is the board as it came: KiCad fills and checks the placed
    board ONCE (pcbx.gate.drc_filled, in a folder of its own) - and only where the placement's own note names a pad
    that may starve; without such a note nothing is asked;
  * L-734 decides the width as in `_spoke_the_rest` (the pad's neck where rules.json names one).

No KiCad is needed.
"""
import json
import shutil
import unittest
import uuid
from pathlib import Path
from unittest import mock

from pcbx import improve
from pcbx.route import run as route_run

ROOT = Path(route_run.__file__).resolve().parents[2]         # the engine whose pcbx is under test, wherever this file lies
TMP = ROOT / "tmp" / "builder" / f"test_spokes_first_{uuid.uuid4().hex[:8]}"


def starved(ref: str, pad: str, key: str, island: bool = False) -> dict:
    return {"type": "starved_thermal", "severity": "error",
            "description": "Thermal relief connection to zone incomplete (layer F.Cu)" + (" - isolated island" if island else ""),
            "items": [{"description": "Zone [GND] on F.Cu", "uuid": "z"},
                      {"description": f"Pad {pad} [GND] of {ref} on F.Cu", "uuid": key}]}


def setUpModule():
    TMP.mkdir(parents=True, exist_ok=True)
    silk = {"type": "silk_over_copper", "severity": "error", "description": "silk", "items": []}
    (TMP / "two.json").write_text(json.dumps({"violations": [starved("C6", "2", "p6"), silk, starved("C9", "1", "p9")]}), encoding="utf-8")
    (TMP / "island.json").write_text(json.dumps({"violations": [starved("C6", "2", "p6", island=True), starved("C9", "1", "p9")]}),
                                     encoding="utf-8")


def tearDownModule():
    shutil.rmtree(TMP, ignore_errors=True)


def before(report: str = "two.json", count: int = 2) -> dict:
    by_type = {"silk_over_copper": 1}
    if count:
        by_type["starved_thermal"] = count
    return {"errors_by_type": by_type, "unconnected": 18, "report": TMP / report, "filled_board": TMP / "filled.kicad_pcb"}


class TheStarvedPadsOfTheInputFirst(unittest.TestCase):
    def setUp(self):
        self.on, self.asked = {"L-759", "L-722"}, []

        def switch(change):
            self.asked.append(change)
            return change in self.on
        self.run = mock.Mock()
        self.run.facts = {}
        self.run.scratch.side_effect = lambda name: TMP / name
        self.router = mock.Mock()
        self.router.rules_json = {"nets": {}}
        self.router._problems.return_value = []
        self.pristine = mock.Mock()
        self.pristine.pcb_path = TMP / "input" / "board.kicad_pcb"
        self.pads = {}
        for key, name in (("p6", "C6.2"), ("p9", "C9.1")):
            pad = mock.Mock()
            pad.name, pad.net = name, "GND"
            self.pads[key] = pad
        self.found = {"C6.2": {"how": "to a pad", "to": "C14.2",
                               "pieces": [{"kind": "track", "net": "GND", "layer": "F.Cu", "start": (1.0, 1.0), "end": (2.0, 1.0), "width": 0.3}]},
                      "C9.1": {"how": "to a pad", "to": "C10.1",
                               "pieces": [{"kind": "track", "net": "GND", "layer": "F.Cu", "start": (5.0, 1.0), "end": (6.0, 1.0), "width": 0.3}]}}
        spokes = mock.Mock()
        spokes.mend.side_effect = lambda pad, *_arguments, **_named: self.found.get(pad.name)
        self.laid = []

        def transaction_of(_router):
            transaction = mock.Mock()
            transaction.commit.side_effect = lambda: [mock.Mock(name="a laid track")]
            self.laid.append(transaction)
            return transaction
        self.filled = mock.Mock(name="the filled board")
        self.patches = [mock.patch.object(improve, "on", side_effect=switch),
                        mock.patch("pcbx.place.mend.Spokes", return_value=spokes),
                        mock.patch("pcbx.place.mend.starved_pad",
                                   side_effect=lambda entry, _pads, _board: (self.pads.get(entry["items"][1]["uuid"]), "F.Cu", "z")),
                        mock.patch("pcbx.route.core.Transaction", side_effect=transaction_of),
                        mock.patch.object(route_run.Board, "load", return_value=self.filled),
                        mock.patch.object(route_run.gate_module, "drc_filled"),
                        mock.patch.object(route_run, "_settle")]
        (_on, self.spokes, self.starved_pad, self.transaction, self.load, self.drc_filled, self.settle) = [patch.start() for patch in self.patches]
        self.addCleanup(lambda: [patch.stop() for patch in self.patches])

    def first(self, before_state, same_board: bool = True):
        return route_run._spoke_first(self.run, self.router, before_state, self.pristine, same_board, {"nets": {}})

    def logged(self) -> list:
        return [str(call.args[0]) for call in self.run.log.call_args_list]

    def test_the_step_hands_out_which_copper_it_laid_for_which_relief(self):
        """B-327: a spoke of this step can go again with a judgement's answer (the step's own rule) - the book has to know
        which copper stood for which relief (`copper`: the caller's dict, nothing of it goes into run.json)."""
        book: dict = {}
        out = route_run._spoke_first(self.run, self.router, before(), self.pristine, True, {"nets": {}}, book)
        self.assertEqual(out["pads"], ["C6.2", "C9.1"])
        locked = [call.args[0] for call in self.router.board.set_locked.call_args_list]      # the tracks the step laid, in its order
        self.assertEqual(len(locked), 2)
        self.assertEqual(book, {("C6.2", "F.Cu"): {locked[0].uuid}, ("C9.1", "F.Cu"): {locked[1].uuid}})
        self.assertEqual(json.loads(json.dumps(out)), out)                    # run.json's part is plain data, as it was
        self.assertEqual(sorted(out), ["items", "on", "pads", "seconds", "spokes", "starved", "when", "without"])

    def test_nothing_is_asked_where_the_input_counts_no_starved_thermal(self):
        for state in (before(count=0), {}, None, {"errors_by_type": {"starved_thermal": 2}}):      # (the last: no report to read)
            with self.subTest(before=state):
                self.assertIsNone(self.first(state))
        self.assertEqual(self.asked, [])                                      # not one switch: run.json is what it was
        self.load.assert_not_called()
        self.transaction.assert_not_called()
        self.run.log.assert_not_called()

    def test_with_a_switch_off_nothing_is_done(self):
        self.on = {"L-722"}
        self.assertIsNone(self.first(before()))
        self.assertEqual(self.asked, ["L-759"])
        self.on = {"L-759"}
        self.assertIsNone(self.first(before()))
        self.assertEqual(self.asked, ["L-759", "L-759", "L-722"])
        self.load.assert_not_called()
        self.transaction.assert_not_called()
        self.run.log.assert_not_called()

    def test_the_starved_pads_of_the_input_get_their_spokes_before_any_copper_of_the_run(self):
        out = self.first(before())
        self.assertEqual(self.asked, ["L-759", "L-722", "L-734"])
        self.load.assert_called_once_with(TMP / "filled.kicad_pcb")           # the judge's own fill of the input
        self.spokes.assert_called_once_with(self.filled, self.router.rules, {"nets": {}})
        self.assertEqual((out["when"], out["on"], out["starved"]), ("before the critical nets", "the input", 2))
        self.assertEqual((out["pads"], out["items"], out["without"]), (["C6.2", "C9.1"], 2, []))
        self.assertEqual(out["spokes"][0], {"pad": "C6.2", "net": "GND", "layer": "F.Cu", "how": "to C14.2", "width_mm": 0.3,
                                            "rules_mm": 0.0, "amps": None, "read_as": "a conductor of the net", "tracks": 1,
                                            "asked_for": out["spokes"][0]["asked_for"]})
        self.assertEqual(len(self.laid), 2)                                   # one transaction for each pad
        for transaction, name in zip(self.laid, ("C6.2", "C9.1")):
            transaction.lay.assert_called_once()
            self.assertEqual([dict(piece, width=None) for piece in transaction.lay.call_args.args[0]],
                             [dict(piece, width=None) for piece in self.found[name]["pieces"]])
            transaction.commit.assert_called_once()
            transaction.rollback.assert_not_called()
        self.assertEqual(self.router.board.set_locked.call_count, 2)          # locked, as the critical nets are
        self.assertTrue(all(call.args[1] is True for call in self.router.board.set_locked.call_args_list))
        self.settle.assert_not_called()                                       # no judgement is spent on them
        self.drc_filled.assert_not_called()                                   # the board is the input: its report is there
        lines = self.logged()
        self.assertEqual(len([line for line in lines if "a manual spoke to C" in line and line.endswith("(L-759)")]), 2, lines)
        self.assertIn("manual spokes before the critical nets (L-759): 2 of the 2 pad(s) KiCad calls starved on the input", lines[-1])
        self.assertEqual(json.loads(json.dumps(out)), out)                    # plain data for run.json
        self.run.deviation.assert_not_called()                                # a track to another pad is a real second way

    def test_a_spoke_along_the_pours_own_spoke_gets_its_row(self):
        self.found["C6.2"] = dict(self.found["C6.2"], how="along the pour's spoke", to=None)
        out = self.first(before())
        self.assertEqual(out["spokes"][0]["how"], "along the pour's spoke")
        self.run.deviation.assert_called_once()
        self.assertEqual(self.run.deviation.call_args.args[:3], ("route", "C6.2", "other"))

    def test_an_island_a_pad_without_a_track_and_a_track_that_cannot_be_laid_are_named_and_the_others_served(self):
        out = self.first(before("island.json"))                              # C6.2: its spokes end on an island of its pour
        self.assertEqual((out["starved"], out["pads"]), (2, ["C9.1"]))
        self.assertEqual(len(out["without"]), 1)
        self.assertTrue(out["without"][0].startswith("C6.2: its spokes end on an island of its pour"), out["without"])
        self.found["C9.1"] = None                                             # pcbx.place.mend finds no track for it
        out = self.first(before())
        self.assertEqual(out["pads"], ["C6.2"])
        self.assertTrue(out["without"][0].startswith("C9.1: "), out["without"])
        self.found["C9.1"] = {"how": "to a pad", "to": "C10.1", "pieces": self.found["C6.2"]["pieces"]}
        self.laid.clear()
        broken = mock.Mock()
        broken.lay.side_effect = RuntimeError("the board says no")
        good = mock.Mock()
        good.commit.return_value = [mock.Mock()]
        with mock.patch("pcbx.route.core.Transaction", side_effect=[broken, good]):
            out = self.first(before())
        broken.rollback.assert_called_once()                                  # nothing of a spoke that could not be laid whole stays
        self.assertEqual(out["pads"], ["C9.1"])
        self.assertIn("C6.2: its spoke could not be laid (RuntimeError: the board says no)", out["without"])
        self.assertEqual(out["items"], 1)

    def test_a_pad_starved_on_two_layers_gets_its_spoke_on_each(self):
        """B-327 - tinytapeout_rp2040.place, night 3 (2026-12-10): J9.19 and J9.4, through-hole pads of GND, were starved
        on four layers; this step gave each ONE spoke and booked the PAD - and their reliefs on In2.Cu and F.Cu stayed at
        one spoke of two to the end. KiCad counts a relief per layer: the pad is served on each layer KiCad names, the
        same pad on the SAME layer once - and no switch more is asked for it."""
        twice = [dict(starved("C6", "2", "p6"), on="B.Cu"), dict(starved("C6", "2", "p6"), on="In2.Cu"),
                 dict(starved("C6", "2", "p6"), on="B.Cu"), starved("C9", "1", "p9")]
        (TMP / "layers.json").write_text(json.dumps({"violations": twice}), encoding="utf-8")
        self.starved_pad.side_effect = lambda entry, _pads, _board: (self.pads.get(entry["items"][1]["uuid"]), entry.get("on", "F.Cu"), "z")
        out = self.first(before("layers.json", count=4))
        self.assertEqual(self.asked, ["L-759", "L-722", "L-734"])
        self.assertEqual((out["pads"], out["items"]), (["C6.2", "C9.1"], 3))    # two PADS, three reliefs served
        self.assertEqual(sorted((row["pad"], row["layer"]) for row in out["spokes"]),
                         [("C6.2", "B.Cu"), ("C6.2", "In2.Cu"), ("C9.1", "F.Cu")])
        self.assertEqual(out["without"], ["C6.2: it has its manual spoke of this run already"])     # B.Cu the second time
        self.assertEqual(len(self.laid), 3)
        self.assertIn("2 of the 4 pad(s) KiCad calls starved", self.logged()[-1])

    def test_a_report_that_cannot_be_read_costs_nothing_but_its_line(self):
        out = self.first(before("not_there.json"))
        self.assertEqual((out["pads"], out["items"], out["spokes"]), ([], 0, []))
        self.assertIn("could not be read for its pads", out["why"])
        self.transaction.assert_not_called()
        self.assertIn("no manual spokes before the critical nets", self.logged()[-1])

    def test_where_parts_were_placed_first_the_placed_board_is_checked_once_and_only_where_the_placement_names_a_pad(self):
        for facts in ({}, {"placement": {}}, {"placement": {"thermal_reliefs": None}},
                      {"placement": {"thermal_reliefs": {"may_starve_after_the_placement": []}}}):
            with self.subTest(facts=facts):
                self.run.facts = facts
                self.assertIsNone(self.first(before(), same_board=False))     # the judge's `before` is the board as it came: not read
        self.assertEqual(self.asked, [])
        self.drc_filled.assert_not_called()
        self.run.facts = {"placement": {"thermal_reliefs": {"may_starve_after_the_placement": ["TP13.1 on F.Cu"]}}}
        self.on = set()
        self.assertIsNone(self.first(before(), same_board=False))             # the switch is off: KiCad is not asked either
        self.drc_filled.assert_not_called()
        self.on = {"L-759", "L-722", "L-734"}
        self.drc_filled.return_value = {"errors_by_type": {"starved_thermal": 2}, "report": TMP / "two.json",
                                        "filled_board": TMP / "spokes_first" / "board.kicad_pcb"}
        out = self.first(before("not_there.json", count=0), same_board=False)
        self.drc_filled.assert_called_once_with(self.pristine.pcb_path, TMP / "spokes_first")      # once, in a folder of its own
        self.load.assert_called_once_with(TMP / "spokes_first" / "board.kicad_pcb")
        self.assertEqual((out["on"], out["starved"], out["pads"]), ("the board with its parts placed", 2, ["C6.2", "C9.1"]))
        self.assertIn("on the board with its parts placed", self.logged()[-1])

    def test_l734_gives_the_pad_its_neck(self):
        self.router.rules_json = {"nets": {"GND": {"amps": 35.0, "pad_amps": {}, "width_mm": {"F.Cu": 154.74}, "width_min_mm": {"F.Cu": 154.74},
                                                   "neck": {"C6.2": {"width_mm": 0.6, "length_mm": 2.5}}}}}
        asked = []
        real = route_run._spoke_by_pad

        def by_pad(*arguments, **named):
            asked.append(named.get("by_neck"))
            return real(*arguments, **named)
        with mock.patch.object(route_run, "_spoke_by_pad", side_effect=by_pad):
            self.on = {"L-759", "L-722"}
            self.first(before())
            self.on = {"L-759", "L-722", "L-734"}
            self.first(before())
        self.assertEqual(asked, [False, False, True, True])                   # as `_spoke_the_rest` asks it


class TheBookOfServedPadsIsByPadAndLayer(unittest.TestCase):
    """B-327: `_has_its_spoke` / `_book_spoke`, the one book `_spokes` and `_spoke_the_rest` read - with L-759 a pad
    served on one layer is still served on another; with L-759 off the book is read by the pad's name, as it was."""

    def test_l_759_decides_only_for_a_pad_that_has_its_spoke_on_another_layer(self):
        pad = mock.Mock()
        pad.name = "J9.19"
        state, served, asked, on = {}, set(), [], set()

        def switch(change):
            asked.append(change)
            return change in on
        with mock.patch.object(improve, "on", side_effect=switch):
            self.assertFalse(route_run._has_its_spoke(state, served, pad, "B.Cu"))            # in no book
            route_run._book_spoke(state, served, "J9.19", "B.Cu")
            self.assertEqual((served, state["spoked_on"]), ({"J9.19"}, {("J9.19", "B.Cu")}))
            self.assertTrue(route_run._has_its_spoke(state, served, pad, "B.Cu"))             # on this layer: served
            self.assertEqual(asked, [])                                                       # ... whatever L-759 says
            self.assertTrue(route_run._has_its_spoke(state, served, pad, "In2.Cu"))           # on another, L-759 off: by its name
            on.add("L-759")
            self.assertFalse(route_run._has_its_spoke(state, served, pad, "In2.Cu"))          # on: KiCad counts that layer by itself
            self.assertEqual(asked, ["L-759", "L-759"])
            other = mock.Mock()
            other.name = "C6.2"
            by_name = {"spoked": {"C6.2"}}                                                    # a book kept by the name alone
            self.assertTrue(route_run._has_its_spoke(by_name, by_name["spoked"], other, "F.Cu"))
            self.assertEqual(len(asked), 2)                                                   # ... is read as it was: nothing asked

    def test_what_the_first_step_served_is_in_the_book_by_layer(self):
        source = Path(route_run.__file__).read_text(encoding="utf-8")
        self.assertIn('state["spoked_on"] = {(row["pad"], row["layer"]) for row in first.get("spokes") or ()}', source)
        # ... and what the FIRST step served is kept by itself: the end step asks such a pad once more (`_once_more`)
        self.assertIn('state["spokes_first_served"] = set(state["spoked_on"])', source)
        self.assertIn('state["spokes_first_copper"] = first_copper', source)              # ... with the copper of each relief
        self.assertEqual(source.count('state["spokes_first_served"] ='), 1)       # set in ONE place: where L-759's step has run


if __name__ == "__main__":
    unittest.main()
