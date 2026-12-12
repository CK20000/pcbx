"""
B-342 - THE MANUAL SPOKES ARE LAID IN AN ORDER OF pcbx's OWN: pcbx.route.run._in_fixed_order.

KiCad lists the violations of one board in an order that is its own from run to run. The three places of
pcbx.route.run that lay manual spokes walked that list as it came (`_spokes`: the pads that are starved newly, at a
refusal; `_spoke_the_rest`: the pads the input brought starved, L-722; `_spokes_for_the_checkpoint`: the same on the
copy of the checkpoint, L-733), so a row that lays two or more spokes published the same copper in another order -
another sha256 - or other copper where one spoke takes another's room. Found on 2026-12-05: esc_rev1.route, the ten
pads of one round came as ... C31.2, R6.2, C3.2 ... in K-504's run and as ... C31.2, C3.2, R6.2 ... in a second run
of the same state.

What is tested, with stand-ins for KiCad's report, for pcbx.place.mend (BUILDER-C's, tested there), for the
transaction and for the judgement:
  * `_in_fixed_order`: the same findings in ANY order come out in ONE order - by the pad a finding names, then by that
    pad's place, then by the finding's own words; nothing is dropped, nothing is added; a finding that names no pad
    comes behind those that do; a place that cannot be read does not stop it;
  * each of the three places lays the SAME ITEMS IN THE SAME ORDER for two reports that hold the same findings in two
    orders - and says the same in run.json.
On the tree's file of before B-342 the three classes of the places are red (the items come as the report lists them)
and the first class cannot find the helper.

No KiCad is needed.
"""
import itertools
import json
import shutil
import unittest
import uuid
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from pcbx.route import run as route_run

ROOT = Path(__file__).resolve().parents[2]
TMP = ROOT / "tmp" / "builder" / f"test_spokes_order_{uuid.uuid4().hex[:8]}"

# (reference, pad, net, x, y): five pads as KiCad names them on esc_rev1 - the places are made up for the test
PADS = [("C31", "2", "GND", 141.2, 77.4), ("R6", "2", "GND", 133.5, 61.7), ("C3", "2", "GND", 128.0, 70.1),
        ("U2", "19", "GND", 150.3, 88.8), ("TP13", "1", "GND", 160.0, 95.5)]
BY_NAME = ["C3.2", "C31.2", "R6.2", "TP13.1", "U2.19"]


def finding(ref: str, number: str, net: str, x: float, y: float, layer: str = "F.Cu", said: str = "") -> dict:
    """One `starved_thermal` violation as KiCad's report holds it: the zone first, then the pad with its place."""
    return {"type": "starved_thermal", "severity": "error",
            "description": said or f"Thermal relief connection to zone incomplete (layer {layer}; zone min spoke count 2; actual 1)",
            "pos": {"x": x, "y": y},
            "items": [{"description": f"Zone [{net}] on {layer}", "pos": {"x": 100.0, "y": 50.0}, "uuid": f"zone-{net}-{layer}"},
                      {"description": f"Pad {number} [{net}] of {ref} on {layer}", "pos": {"x": x, "y": y}, "uuid": f"pad-{ref}-{number}"}]}


AS_ONE_RUN_LISTED_THEM = [finding(*pad) for pad in PADS]                         # ... C31.2, R6.2, C3.2 ...
AS_ANOTHER_RUN_LISTED_THEM = [AS_ONE_RUN_LISTED_THEM[index] for index in (0, 2, 1, 4, 3)]   # ... C31.2, C3.2, R6.2 ...
SILK = {"type": "silk_over_copper", "severity": "error", "description": "silk", "items": []}


def setUpModule():
    TMP.mkdir(parents=True, exist_ok=True)
    (TMP / "filled.kicad_pcb").write_text("(kicad_pcb)", encoding="utf-8")
    (TMP / "before.json").write_text(json.dumps({"violations": []}), encoding="utf-8")


def tearDownModule():
    shutil.rmtree(TMP, ignore_errors=True)


def report(listed) -> str:
    """KiCad's report of a judged board with these violations, in this order -> its path."""
    path = TMP / f"report_{uuid.uuid4().hex[:8]}.json"
    path.write_text(json.dumps({"violations": list(listed) + [SILK]}), encoding="utf-8")
    return str(path)


def pad_of(entry: dict):
    """The stand-in for pcbx.place.mend.starved_pad: the pad a finding names, at the place KiCad gives it."""
    item = entry["items"][1]
    words = item["description"].split()                                    # Pad 2 [GND] of C31 on F.Cu
    return SimpleNamespace(name=f"{words[4]}.{words[1]}", net=words[2].strip("[]"),
                           pos=(float(item["pos"]["x"]), float(item["pos"]["y"])))


def starved_pad(entry, pads, filled):
    return pad_of(entry), "F.Cu", "zone"


def piece_of(pad) -> dict:
    """The track pcbx.place.mend.Spokes finds for a pad: out of the pad, 1.5 mm - the pad can be read from it."""
    return {"kind": "track", "net": pad.net, "layer": "F.Cu", "start": tuple(pad.pos), "end": (pad.pos[0], pad.pos[1] + 1.5), "width": 0.3}


def mended(pad, *_arguments, **_named) -> dict:
    return {"how": "to a pad", "to": "", "pieces": [piece_of(pad)]}


def names_of(starts) -> list:
    """The pads a list of laid pieces belongs to, by the place each piece starts at."""
    by_place = {(pad[3], pad[4]): f"{pad[0]}.{pad[1]}" for pad in PADS}
    return [by_place[tuple(start)] for start in starts]


def verdict(ok: bool, listed, starved=None, unconnected=18) -> dict:
    count = len(listed) if starved is None else starved
    by_type = {"silk_over_copper": 1}
    if count:
        by_type["starved_thermal"] = count
    return {"ok": ok, "breaks": [], "drc": {"before": {"errors_by_type": {"silk_over_copper": 1}},
                                            "after": {"errors": sum(by_type.values()), "errors_by_type": by_type, "unconnected": unconnected}},
            "after_report": report(listed), "after_filled_board": str(TMP / "filled.kicad_pcb")}


class TheOrderIsPcbxsOwn(unittest.TestCase):
    """`_in_fixed_order`: one order for the same findings, whatever order KiCad's report lists them in."""

    @staticmethod
    def names(entries) -> list:
        return [route_run._named_in(entry) for entry in entries]

    def test_the_same_findings_in_any_order_come_out_in_one_order(self):
        first = route_run._in_fixed_order(AS_ONE_RUN_LISTED_THEM)
        self.assertEqual(self.names(first), BY_NAME)                       # by the pad a finding names
        self.assertEqual(route_run._in_fixed_order(AS_ANOTHER_RUN_LISTED_THEM), first)
        for order in itertools.permutations(AS_ONE_RUN_LISTED_THEM):      # all 120 orders of the five
            self.assertEqual(route_run._in_fixed_order(order), first)

    def test_nothing_is_dropped_and_nothing_is_added(self):
        twice = AS_ONE_RUN_LISTED_THEM + [dict(AS_ONE_RUN_LISTED_THEM[1])]   # KiCad names R6.2 a second time: both stay
        out = route_run._in_fixed_order(twice)
        self.assertEqual(sorted(map(id, out)), sorted(map(id, twice)))
        self.assertEqual(self.names(out), ["C3.2", "C31.2", "R6.2", "R6.2", "TP13.1", "U2.19"])
        self.assertEqual(route_run._in_fixed_order([]), [])
        self.assertEqual(route_run._in_fixed_order(iter(AS_ANOTHER_RUN_LISTED_THEM)),      # any iterable, read once
                         route_run._in_fixed_order(AS_ONE_RUN_LISTED_THEM))
        self.assertEqual(self.names(AS_ONE_RUN_LISTED_THEM), ["C31.2", "R6.2", "C3.2", "U2.19", "TP13.1"])   # the list itself is not touched

    def test_a_finding_that_names_no_pad_comes_behind_those_that_do(self):
        of_a_zone = {"type": "starved_thermal", "severity": "error", "description": "Thermal relief connection to zone incomplete (layer B.Cu)",
                     "items": [{"description": "Zone [GND] on B.Cu", "uuid": "zone-GND-B.Cu"}]}
        bare = {"type": "starved_thermal", "severity": "error", "description": "A finding without items"}
        for order in itertools.permutations([of_a_zone, bare] + AS_ONE_RUN_LISTED_THEM[:2]):
            out = route_run._in_fixed_order(order)
            self.assertEqual(self.names(out), ["C31.2", "R6.2", "", ""])
            self.assertEqual([entry["description"][:9] for entry in out[2:]], ["A finding", "Thermal r"])   # among themselves by their words

    def test_two_findings_of_one_pad_keep_one_order(self):
        front = finding("J1", "1", "GND", 10.0, 10.0, layer="F.Cu")      # a through-hole pad, starved on both sides
        back = finding("J1", "1", "GND", 10.0, 10.0, layer="B.Cu")
        self.assertEqual(route_run._in_fixed_order([front, back]), [back, front])     # the same pad and place: by the words
        self.assertEqual(route_run._in_fixed_order([back, front]), [back, front])

    def test_the_place_decides_where_two_findings_name_the_same_pad(self):
        left = finding("C1", "1", "GND", 10.0, 20.0)                      # one name at three places (a panel of one board)
        low = finding("C1", "1", "GND", 10.0, 25.0)
        right = finding("C1", "1", "GND", 30.0, 20.0)
        for order in itertools.permutations([left, low, right]):
            self.assertEqual(route_run._in_fixed_order(order), [left, low, right])     # by x, then by y

    def test_a_place_that_cannot_be_read_does_not_stop_it(self):
        without = finding("C9", "1", "GND", 0.0, 0.0)
        del without["items"][1]["pos"]
        words = finding("C9", "1", "GND", 0.0, 0.0)
        words["items"][1]["pos"] = {"x": "left", "y": None}
        listed = finding("C9", "1", "GND", 5.0, 5.0)
        for order in itertools.permutations([without, words, listed]):
            out = route_run._in_fixed_order(order)
            self.assertIs(out[0], listed)                                  # a pad with a place before one without
            self.assertEqual(len(out), 3)
        other = finding("C2", "1", "GND", 1.0, 1.0)
        self.assertEqual(self.names(route_run._in_fixed_order([without, other])), ["C2.1", "C9.1"])     # the name still decides first


class TheSettleLaysItsSpokesInThatOrder(unittest.TestCase):
    """`_spokes`: the pads KiCad calls starved NEWLY at a refusal get their manual spokes."""

    def lay(self, listed):
        laid = []
        transaction = mock.Mock()
        transaction.lay.side_effect = lambda pieces: laid.extend(tuple(piece["start"]) for piece in pieces)
        transaction.commit.return_value = [object()]
        spokes = mock.Mock()
        spokes.pads = {}
        spokes.mend.side_effect = mended
        router = mock.Mock()
        router.rules_json = {"nets": {}}
        router._problems.return_value = []
        state = {}
        with mock.patch("pcbx.place.mend.Spokes", return_value=spokes), mock.patch("pcbx.place.mend.starved_pad", starved_pad), \
                mock.patch("pcbx.route.core.Transaction", return_value=transaction), \
                mock.patch.object(route_run.Board, "load", return_value=mock.Mock()):
            done = route_run._spokes(mock.Mock(), router, {"report": str(TMP / "before.json")}, verdict(False, listed), {}, state)
        return done, laid, state

    def test_two_orders_of_the_same_findings_lay_the_same_items_in_the_same_order(self):
        one, laid_one, state_one = self.lay(AS_ONE_RUN_LISTED_THEM)
        other, laid_other, state_other = self.lay(AS_ANOTHER_RUN_LISTED_THEM)
        self.assertEqual(laid_other, laid_one)                             # the same items in the same order
        self.assertEqual(names_of(laid_one), BY_NAME)                      # ... every pad its spoke, in pcbx's own order
        self.assertEqual((one["pads"], one["items"]), (BY_NAME, 5))
        self.assertEqual(other, one)                                       # ... and run.json says the same
        self.assertEqual(state_other, state_one)

    def test_every_order_of_three_gives_the_one_order(self):
        three = AS_ONE_RUN_LISTED_THEM[:3]
        wanted = self.lay(three)[1]
        self.assertEqual(names_of(wanted), ["C3.2", "C31.2", "R6.2"])
        for order in itertools.permutations(three):
            self.assertEqual(self.lay(order)[1], wanted)


class TheSpokesOfTheInputAreLaidInThatOrder(unittest.TestCase):
    """`_spoke_the_rest` (L-722): the pads the input brought starved, on the board the judge accepted."""

    def lay(self, listed):
        switches = mock.patch("pcbx.improve.on", return_value=False)      # the step as B-321 built it (L-734 off)
        switches.start()
        self.addCleanup(switches.stop)
        laid = []
        transaction = mock.Mock()
        transaction.lay.side_effect = lambda pieces: laid.extend(tuple(piece["start"]) for piece in pieces)
        transaction.commit.return_value = [object()]
        spokes = mock.Mock()
        spokes.mend.side_effect = mended
        run = mock.Mock()
        run.time_left.return_value = 500.0
        router = mock.Mock()
        router.rules_json = {"nets": {}}
        router._problems.return_value = []
        board = mock.Mock()
        state = {"asked": 2}
        accepted = verdict(True, listed)
        again = verdict(True, [], starved=0)                               # the judge accepts the board with the spokes
        patches = [mock.patch("pcbx.place.mend.Spokes", return_value=spokes),
                   mock.patch("pcbx.place.mend.starved_pad", starved_pad),
                   mock.patch("pcbx.route.core.Transaction", return_value=transaction),
                   mock.patch.object(route_run.Board, "load", return_value=mock.Mock()),
                   mock.patch.object(route_run.ripup_module, "refresh"),
                   mock.patch.object(route_run, "_settle",
                                     return_value={"verdict": again, "target": "new", "router": router, "board": board, "longest": 12.0})]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)
        result = route_run._spoke_the_rest(run, router, board, mock.Mock(), None, {}, {}, {}, "jlcpcb", (), state,
                                           {"verdict": accepted, "longest": 12.0})
        return result, laid, state

    def test_two_orders_of_the_same_findings_lay_the_same_items_in_the_same_order(self):
        result_one, laid_one, state_one = self.lay(AS_ONE_RUN_LISTED_THEM)
        result_other, laid_other, state_other = self.lay(AS_ANOTHER_RUN_LISTED_THEM)
        self.assertIsNotNone(result_one)
        self.assertEqual(laid_other, laid_one)                             # the same items in the same order
        self.assertEqual(names_of(laid_one), BY_NAME)                      # ... every pad its spoke, in pcbx's own order
        said_one = [line["pad"] for line in state_one["spokes_left"]["spokes"]]
        said_other = [line["pad"] for line in state_other["spokes_left"]["spokes"]]
        self.assertEqual(said_one, BY_NAME)                                # run.json `spokes_of_the_input` names them so
        self.assertEqual(said_other, said_one)
        self.assertEqual(state_other["spokes"], state_one["spokes"])       # ... and `spokes` its pads

    def test_every_order_of_three_gives_the_one_order(self):
        three = AS_ONE_RUN_LISTED_THEM[:3]
        wanted = self.lay(three)[1]
        self.assertEqual(names_of(wanted), ["C3.2", "C31.2", "R6.2"])
        for order in itertools.permutations(three):
            self.assertEqual(self.lay(order)[1], wanted)


class TheSpokesOfTheCheckpointAreLaidInThatOrder(unittest.TestCase):
    """`_spokes_for_the_checkpoint` (L-733 on L-722): the same pads, on the copy of the checkpoint a fall-back publishes."""

    def lay(self, listed):
        laid = []
        accepted = verdict(True, listed)
        accepted["after_filled_board"] = str(TMP / "judged_fill.kicad_pcb")
        (TMP / "judged_fill.kicad_pcb").write_text("(kicad_pcb)", encoding="utf-8")
        run = mock.Mock()
        run.options = {"seed": 0}
        run.scratch.side_effect = lambda name: (TMP / name).mkdir(parents=True, exist_ok=True) or (TMP / name)
        run.holds_the_files_of.return_value = True
        run.judge.return_value = verdict(True, [], starved=0)
        router = mock.Mock()
        router.rules_json = {"nets": {}}
        router.closure = None                                               # as pcbx.route.core.Router has it where no area is closed (B-307: `_of_the_closure` asks it)
        state = {"asked": 3, "planes": {"plane_layers": ["In1.Cu"]}}
        checkpoint = {"verdict": accepted, "target": str(TMP / "result_2" / "b.kicad_pcb"), "declared": [],
                      "new_items": {"tracks": ["t1"], "vias": [], "zones": []}, "judgement": 3, "items": 1}
        spokes = mock.Mock()
        spokes.mend.side_effect = mended
        spokes.exact.check.return_value = []
        filled, side = mock.Mock(name="the judge's fill"), mock.Mock(name="the copy")

        def add_track(net, layer, start, end, width):
            laid.append(tuple(start))
            return mock.Mock(uuid=f"spoke-{len(laid)}")

        side.add_track.side_effect = add_track
        side.save.side_effect = lambda path: Path(path)
        patches = [mock.patch("pcbx.place.mend.Spokes", return_value=spokes),
                   mock.patch("pcbx.place.mend.starved_pad", starved_pad),
                   mock.patch.object(route_run.Board, "load", side_effect=lambda path: filled if "judged_fill" in str(path) else side),
                   mock.patch.object(route_run.kicad, "copy_project_context"),
                   mock.patch.object(route_run.kicad, "refill_zones"),
                   mock.patch.object(route_run.teardrops_module, "flag", return_value={"items": []}),
                   mock.patch("pcbx.improve.on", side_effect=lambda change: change in ("L-722", "L-733"))]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)
        result = route_run._spokes_for_the_checkpoint(run, router, mock.Mock(), {}, {}, "jlcpcb", (), state, checkpoint,
                                                      need=12.0, room=None, moment="when the checkpoint was made")
        return result, laid, state, checkpoint

    def test_two_orders_of_the_same_findings_lay_the_same_items_in_the_same_order(self):
        result_one, laid_one, state_one, checkpoint_one = self.lay(AS_ONE_RUN_LISTED_THEM)
        result_other, laid_other, state_other, checkpoint_other = self.lay(AS_ANOTHER_RUN_LISTED_THEM)
        self.assertIsNotNone(result_one)
        self.assertEqual(laid_other, laid_one)                             # the same items in the same order
        self.assertEqual(names_of(laid_one), BY_NAME)                      # ... every pad its spoke, in pcbx's own order
        said_one = [line["pad"] for line in state_one["spokes_at_checkpoint"]["spokes"]]
        said_other = [line["pad"] for line in state_other["spokes_at_checkpoint"]["spokes"]]
        self.assertEqual(said_one, BY_NAME)                                # run.json `spokes_of_the_checkpoint` names them so
        self.assertEqual(said_other, said_one)

    def test_every_order_of_three_gives_the_one_order(self):
        three = AS_ONE_RUN_LISTED_THEM[:3]
        wanted = self.lay(three)[1]
        self.assertEqual(names_of(wanted), ["C3.2", "C31.2", "R6.2"])
        for order in itertools.permutations(three):
            self.assertEqual(self.lay(order)[1], wanted)


if __name__ == "__main__":
    unittest.main()
