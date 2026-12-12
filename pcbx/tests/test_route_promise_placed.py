"""
B-357 (BUILDER-C's task, switch L-755) - BUILDER-A's part: the promise of a place flow (pcbx.route.run._promise and
_placed_without_its_copper).

The route stage promises the judge the ground planes the layer plan relies on (D-194) from the judge's own fill of the
run's INPUT. The input of a place flow comes with its parts outside the board: its fill shows ground where the placed
board has the pads of its parts. Where the caller's options say `promise_on: "placed"` (BUILDER-C sets it behind
L-755), the share of the board with its parts placed AND WITHOUT THE COPPER OF THE RUN decides a layer on which it is
the SMALLER one - it can only take a promise away - and the words of the evidence and of the note say whose number it
is. (The coordinator's ruling of 2026-12-06 03:17: a promise is given up for what no take-off cures - the pads of the
parts -, not for copper of the run's own blocks, which the gate names and the take-off answers.)

Tested here (stand-ins for the filled boards: `ground_shares` answers what the test says for each):
  * without the option the input alone decides - the result is `commitment(plan, shares of the input)`, value for
    value; the placed board is not measured and its bare form is not even made;
  * where the board is the input (no parts were placed) nothing else is measured, option or not;
  * with the option the bare placed board is measured - NOT the stage's own fill with the blocks' copper - and its
    smaller share decides: an inner plane with 92 % on the input and 83 % with the parts placed is not promised (below
    the 86 % margin), its evidence carries 0.83 and the words '... with ground with the parts placed (92.0 % on the
    input as the board came - the smaller decides, L-755)', and so does its note; a layer whose placed share is the
    larger one keeps the input's number and words;
  * a layer that is no plane on the input (0.0 %) is NOT promised newly by 90 % with the parts placed;
  * a layer the placed board takes below 80 % is 'no ground plane with the parts placed' in its note;
  * the result is plain data (json);
  * THE BARE PLACED BOARD: where the placed board brings no copper of the run it is the stage's own fill and KiCad is
    not asked again; where it does, those items - and no other - are taken out of a copy of the placed board, KiCad
    fills the copy once, and that fill is what is measured.

THE MEND OF 2026-12-06 04:30 (BUILDER-C's pair ecc83_tube_amp.place OFF | ON: with L-755 on, the first place flow whose
blocks bring copper ended with 'internal error: BoardError: pcbx never writes over the board it loaded' - the bare
board was loaded from the copy's file and saved to it; no test here walked the function with a real board):
  * WITH A REAL BOARD FROM A FILE (class WithARealBoard; KiCad's fill is a copy of the file, and once KiCad's own): the
    bare board is loaded from the placed board itself and saved over the copy's file; it holds the copper the input
    brought and nothing of the run's; the placed board's file is not written, the stage's board keeps its copper; where
    nothing is named, what the input did not bring is the copper of the run;
  * AN ERROR IN MEASURING THE PLACED BOARD NEVER COSTS THE RUN ITS BOARD: whatever `bare()` or the measure of its board
    raises, `_promise` answers what the input alone gives, as before, and `said` gets one line that names the error
    and ends 'L-755 did not act on this run'.
"""
import json
import os
import shutil
import types
import unittest
from pathlib import Path
from unittest import mock

from pcbx import kicad
from pcbx.board import Board, BoardError
from pcbx.project import Project
from pcbx.route import run as route_run
from pcbx.rules import planes as planes_module
from pcbx.tests import test_route_core
from pcbx.tests.test_route_core import tiny_board

QUICK = os.environ.get("PCBX_QUICK") == "1"

PLAN = {"source": "derived from the board", "layers": [
    {"name": "F.Cu", "role": "signal", "reference": "In1.Cu"},
    {"name": "In1.Cu", "role": "gnd_plane"},
    {"name": "In2.Cu", "role": "power_regions"},
    {"name": "In3.Cu", "role": "signal_no_fast"},
    {"name": "In4.Cu", "role": "gnd_plane"},
    {"name": "B.Cu", "role": "signal", "reference": "In4.Cu"}]}
CLASSES = {"ground_nets": ["GND"], "nets": {"AGND": {"class": "gnd"}}}
INPUT, STAGE, BARE = object(), object(), object()        # the judge's fill of the input, the stage's fill, the bare placed board
WORDS = "with ground with the parts placed ({:.1f} % on the input as the board came - the smaller decides, L-755)"
NOT_MEASURED = "route: the board with its parts placed could not be measured without the copper of this run ({})"
DID_NOT_ACT = " - the promise to the judge is made on the input alone, as before: L-755 did not act on this run"
PLAN_OF_TWO = {"source": "derived from the board", "layers": [
    {"name": "F.Cu", "role": "signal", "reference": "B.Cu"},
    {"name": "B.Cu", "role": "gnd_plane"}]}
CLASSES_OF_TINY = {"ground_nets": ["WALL"], "nets": {}}


def tearDownModule():
    shutil.rmtree(test_route_core.TMP, ignore_errors=True)


class ThePromiseOfAPlaceFlow(unittest.TestCase):
    def promise(self, on_input: dict, placed: dict, options: dict, board=STAGE):
        asked, made = [], []

        def shares(which, ground):
            asked.append(which)
            self.assertEqual(set(ground), {"GND", "AGND"})                    # the ground nets as the judge reads them
            self.assertIsNot(which, STAGE)                                    # the stage's fill has the blocks' copper: never measured
            return dict(on_input if which is INPUT else placed)

        def bare():
            made.append(True)
            return BARE
        with mock.patch.object(route_run.planes_module, "ground_shares", side_effect=shares):
            return route_run._promise(PLAN, CLASSES, INPUT, board, options, bare), asked, made

    def failing(self, bare, shares, said="a log"):
        """`_promise` with the option, a `bare` and a measure of the test's own -> (the promise, the lines said)."""
        lines = []
        with mock.patch.object(route_run.planes_module, "ground_shares", side_effect=shares):
            promise = route_run._promise(PLAN, CLASSES, INPUT, STAGE, {"promise_on": "placed"}, bare,
                                         lines.append if said else None)
        return promise, lines

    def test_a_bare_board_that_cannot_be_made_costs_the_run_nothing_the_input_decides_and_the_log_says_so(self):
        on_input = {"In1.Cu": 0.92, "In4.Cu": 0.95}

        def bare():
            raise BoardError("pcbx never writes over the board it loaded; give another path (HR-OUT-01)")
        promise, lines = self.failing(bare, lambda which, _ground: dict(on_input))
        self.assertEqual(promise, planes_module.commitment(PLAN, dict(on_input)))       # as without the switch, value for value
        self.assertEqual(promise["layers"], ["In1.Cu", "In4.Cu"])
        self.assertEqual(lines, [NOT_MEASURED.format("BoardError: pcbx never writes over the board it loaded; give another "
                                                     "path (HR-OUT-01)") + DID_NOT_ACT])

    def test_a_measure_of_the_bare_board_that_fails_costs_the_run_nothing_either(self):
        on_input = {"In1.Cu": 0.92, "In4.Cu": 0.95}

        def shares(which, _ground):
            if which is BARE:
                raise ValueError("a fill that is\n   no polygon")
            return dict(on_input)
        promise, lines = self.failing(lambda: BARE, shares)
        self.assertEqual(promise, planes_module.commitment(PLAN, dict(on_input)))
        self.assertEqual(lines, [NOT_MEASURED.format("ValueError: a fill that is no polygon") + DID_NOT_ACT])     # one line, one row

    def test_without_a_log_the_error_costs_nothing_all_the_same(self):
        on_input = {"In1.Cu": 0.92, "In4.Cu": 0.95}

        def bare():
            raise kicad.KiCadError("KiCad did not answer")
        promise, lines = self.failing(bare, lambda which, _ground: dict(on_input), said=None)
        self.assertEqual(promise, planes_module.commitment(PLAN, dict(on_input)))
        self.assertEqual(lines, [])

    def test_an_error_of_the_inputs_own_measure_is_not_swallowed(self):
        def shares(which, _ground):
            raise ValueError("the input cannot be read")
        with self.assertRaises(ValueError):                                   # only the placed board's measure is caught
            self.failing(lambda: BARE, shares)

    def test_without_the_option_the_input_alone_decides_as_before(self):
        on_input = {"In1.Cu": 0.92, "In4.Cu": 0.95}
        for options in ({}, {"promise_on": "input"}, {"promise_on": None}, None):
            with self.subTest(options=options):
                promise, asked, made = self.promise(on_input, {"In1.Cu": 0.10, "In4.Cu": 0.10}, options)
                self.assertEqual(promise, planes_module.commitment(PLAN, dict(on_input)))
                self.assertEqual(promise["layers"], ["In1.Cu", "In4.Cu"])
                self.assertEqual((asked, made), ([INPUT], []))                # the placed board is neither measured nor made

    def test_where_the_board_is_the_input_nothing_else_is_measured(self):
        on_input = {"In1.Cu": 0.92, "In4.Cu": 0.95}
        promise, asked, made = self.promise(on_input, {"In1.Cu": 0.10, "In4.Cu": 0.10}, {"promise_on": "placed"}, board=INPUT)
        self.assertEqual(promise, planes_module.commitment(PLAN, dict(on_input)))
        self.assertEqual((asked, made), ([INPUT], []))

    def test_with_the_option_the_smaller_share_decides_and_the_words_say_whose_number_it_is(self):
        on_input, placed = {"In1.Cu": 0.92, "In4.Cu": 0.95}, {"In1.Cu": 0.83, "In4.Cu": 0.97}
        promise, asked, made = self.promise(on_input, placed, {"promise_on": "placed"})
        self.assertEqual((asked, made), ([INPUT, BARE], [True]))              # the bare placed board, made once
        self.assertEqual(promise["layers"], ["In4.Cu"])                       # 83 % is below the margin of an inner plane
        self.assertEqual(promise["relied"], ["In1.Cu", "In4.Cu"])
        inner = promise["evidence"]["In1.Cu"]
        self.assertEqual((inner["promised"], inner["ground_fill"]), (False, 0.83))
        self.assertIn("KiCad fills 83.0 % of the fillable board area " + WORDS.format(92.0), inner["basis"])
        self.assertNotIn("with ground on the input", inner["basis"])
        notes = [note for note in promise["notes"] if note.startswith("In1.Cu (")]
        self.assertEqual(len(notes), 1, promise["notes"])
        self.assertIn("KiCad fills 83.0 % of the fillable board area " + WORDS.format(92.0), notes[0])
        self.assertNotIn("with ground on the input", notes[0])
        plain = planes_module.commitment(PLAN, dict(on_input))
        self.assertEqual(promise["evidence"]["In4.Cu"], plain["evidence"]["In4.Cu"])     # the larger placed share changes nothing
        self.assertIn("KiCad fills 95.0 % of the fillable board area with ground on the input", promise["evidence"]["In4.Cu"]["basis"])
        self.assertEqual(json.loads(json.dumps(promise)), promise)             # plain data

    def test_a_layer_that_is_no_plane_on_the_input_is_not_promised_newly(self):
        on_input, placed = {"In1.Cu": 0.0, "In4.Cu": 0.95}, {"In1.Cu": 0.90, "In4.Cu": 0.95}
        promise, _asked, _made = self.promise(on_input, placed, {"promise_on": "placed"})
        self.assertEqual(promise, planes_module.commitment(PLAN, dict(on_input)))       # the placed board decides nothing here
        self.assertEqual(promise["layers"], ["In4.Cu"])
        self.assertEqual(promise["evidence"]["In1.Cu"]["ground_fill"], 0.0)
        self.assertIn("never a plane: KiCad fills 0.0 % of the fillable board area with ground on the input", promise["evidence"]["In1.Cu"]["basis"])

    def test_a_layer_the_placed_board_takes_below_a_plane_is_no_plane_with_the_parts_placed(self):
        on_input, placed = {"In1.Cu": 0.90, "In4.Cu": 0.95}, {"In1.Cu": 0.70, "In4.Cu": 0.95}
        promise, _asked, _made = self.promise(on_input, placed, {"promise_on": "placed"})
        self.assertEqual(promise["layers"], ["In4.Cu"])
        inner = promise["evidence"]["In1.Cu"]
        self.assertEqual((inner["promised"], inner["ground_fill"]), (False, 0.7))
        self.assertTrue(inner["basis"].startswith("never a plane: KiCad fills 70.0 % of the fillable board area " + WORDS.format(90.0)),
                        inner["basis"])
        note = next(note for note in promise["notes"] if note.startswith("In1.Cu ("))
        self.assertIn(" is no ground plane with the parts placed - KiCad fills 70.0 % of the fillable board area " + WORDS.format(90.0), note)
        self.assertNotIn("on the input -", note)

    def test_without_a_bare_board_handed_in_the_stages_own_fill_stands_for_it(self):
        with mock.patch.object(route_run.planes_module, "ground_shares",
                               side_effect=lambda which, _ground: {"In1.Cu": 0.92 if which is INPUT else 0.83, "In4.Cu": 0.95}) as shares:
            promise = route_run._promise(PLAN, CLASSES, INPUT, STAGE, {"promise_on": "placed"})
        self.assertEqual([call.args[0] for call in shares.call_args_list], [INPUT, STAGE])
        self.assertEqual(promise["layers"], ["In4.Cu"])


class ThePlacedBoardWithoutItsCopper(unittest.TestCase):
    def setUp(self):
        self.run = mock.Mock()
        self.run.scratch.side_effect = lambda name: Path("scratch") / name
        self.pristine = mock.Mock()
        self.pristine.pcb_path = Path("input") / "board.kicad_pcb"           # the placed board with its project files
        self.copy = mock.Mock()
        self.copy.pcb_path = Path("scratch") / "placed_bare" / "board.kicad_pcb"
        self.pristine.copy_to.return_value = self.copy
        self.stage = mock.Mock(name="the stage's fill")

    def item(self, identity: str):
        item = mock.Mock()
        item.uuid = identity
        return item

    def test_a_placed_board_without_copper_of_the_run_is_the_stages_own_fill(self):
        with mock.patch.object(route_run, "_brought_along", return_value=[]) as brought, \
                mock.patch.object(route_run.kicad, "refill_zones") as refill, mock.patch.object(route_run.Board, "load") as load:
            found = route_run._placed_without_its_copper(self.run, self.pristine, self.stage, None)
        self.assertIs(found, self.stage)
        brought.assert_called_once_with(self.run, self.stage, None)
        refill.assert_not_called()                                            # KiCad is not asked again
        load.assert_not_called()
        self.pristine.copy_to.assert_not_called()

    def test_the_copper_of_the_blocks_is_taken_out_of_a_copy_and_kicad_fills_it_once(self):
        of_the_run = [self.item("t1"), self.item("v1")]
        bare = mock.Mock(name="the copy of the placed board")
        bare.tracks = [self.item("t0"), self.item("t1")]                      # t0: copper the input brought
        bare.vias = [self.item("v0"), self.item("v1")]
        filled = mock.Mock(name="the fill of the bare board")
        with mock.patch.object(route_run, "_brought_along", return_value=of_the_run) as brought, \
                mock.patch.object(route_run.kicad, "refill_zones") as refill, \
                mock.patch.object(route_run.Board, "load", side_effect=[bare, filled]) as load:
            found = route_run._placed_without_its_copper(self.run, self.pristine, self.stage, ["t1", "v1"])
        brought.assert_called_once_with(self.run, self.stage, ["t1", "v1"])
        self.pristine.copy_to.assert_called_once_with(Path("scratch") / "placed_bare")
        self.assertEqual(sorted(call.args[0].uuid for call in bare.remove.call_args_list), ["t1", "v1"])     # those and no other
        bare.save.assert_called_once_with(self.copy.pcb_path)
        refill.assert_called_once_with(self.copy.pcb_path, Path("scratch") / "placed_bare_filled" / "board.kicad_pcb")
        self.assertEqual([call.args[0] for call in load.call_args_list],                 # loaded from the placed board itself -
                         [self.pristine.pcb_path, Path("scratch") / "placed_bare_filled" / "board.kicad_pcb"])     # never from the
        self.assertNotEqual(self.pristine.pcb_path, self.copy.pcb_path)       # file it is saved to (HR-OUT-01)
        self.assertIs(found, filled)
        self.stage.remove.assert_not_called()                                 # the stage's own board is not touched


class ARun:
    """What `_placed_without_its_copper` and `_brought_along` ask of a Run: its scratch folders, its log, its input."""

    def __init__(self, folder: Path, source: Path, work: Path):
        self.folder, self.lines = folder, []
        self.project = types.SimpleNamespace(pcb_path=source)                 # the run's input
        self.work = types.SimpleNamespace(pcb_path=work)                      # the board the stage was handed
        self.input_sha256 = route_run.sha256_of(source)

    def scratch(self, name: str) -> Path:
        path = self.folder / "pcbx_out" / name
        path.mkdir(parents=True, exist_ok=True)
        return path

    def log(self, text: str) -> None:
        self.lines.append(text)


class WithARealBoard(unittest.TestCase):
    """The function walked with boards from files (the mend of 2026-12-06 04:30): an input that brings one track, the
    placed board = that input + two tracks and a via of the run's blocks, in a folder of its own."""

    def setUp(self):
        first = tiny_board([("P1", 12, 13, "A"), ("P2", 18, 17, "A"), ("P3", 12, 17, "B"), ("P4", 18, 13, "B")], "placed")
        folder = first.path.parent
        self.kept = first.add_track("WALL", "F.Cu", (11, 11), (19, 11), 0.2).uuid          # copper the input brings
        self.input_path = first.save(folder / "input" / "tiny.kicad_pcb")
        placed = Board.load(self.input_path)
        placed.seed_uuids(1)
        of_the_run = [placed.add_track("A", "F.Cu", (12, 13), (15, 13), 0.2), placed.add_track("A", "B.Cu", (15, 13), (18, 17), 0.2),
                      placed.add_via("A", (15, 13), 0.6, 0.3)]
        self.laid = [item.uuid for item in of_the_run]
        self.placed_path = placed.save(folder / "placed" / "tiny.kicad_pcb")
        self.pristine = Project.open(self.placed_path)
        self.stage = Board.load(self.placed_path)                             # stands for the stage's own fill of the placed board
        self.run = ARun(folder / "out", self.input_path, self.placed_path)
        self.copy = folder / "out" / "pcbx_out" / "placed_bare" / "tiny.kicad_pcb"
        self.filled = folder / "out" / "pcbx_out" / "placed_bare_filled" / "tiny.kicad_pcb"
        self.fills = []

    def fill(self, source, target, timeout: float = 900.0) -> dict:
        """KiCad's fill, stood in for: the board has no zone, the fill of it is the file."""
        self.fills.append((Path(source), Path(target)))
        Path(target).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
        return {}

    def copper(self, board) -> list:
        return sorted(item.uuid for item in list(board.tracks) + list(board.vias))

    def test_the_copper_of_the_run_is_taken_out_of_a_copy_and_the_placed_board_is_not_written(self):
        before = self.placed_path.read_bytes()
        with mock.patch.object(route_run.kicad, "refill_zones", side_effect=self.fill):
            bare = route_run._placed_without_its_copper(self.run, self.pristine, self.stage, self.laid)
        self.assertEqual(self.fills, [(self.copy, self.filled)])              # KiCad fills the copy, once
        self.assertEqual(self.copper(bare), [self.kept])                      # what the input brought, nothing of the run
        self.assertEqual(Path(bare.path).resolve(), self.filled.resolve())
        self.assertEqual(self.placed_path.read_bytes(), before)               # the placed board is read, never written
        self.assertEqual(self.copper(self.stage), sorted([self.kept] + self.laid))       # the stage's board keeps its copper
        saved = self.copy.read_text(encoding="utf-8")
        self.assertIn(self.kept, saved)
        for uuid in self.laid:
            self.assertNotIn(uuid, saved)
        self.assertEqual(self.run.lines, [])

    def test_where_nothing_is_named_what_the_input_did_not_bring_is_the_copper_of_the_run(self):
        with mock.patch.object(route_run.kicad, "refill_zones", side_effect=self.fill):
            bare = route_run._placed_without_its_copper(self.run, self.pristine, self.stage, None)
        self.assertEqual(self.copper(bare), [self.kept])
        self.assertEqual(self.fills, [(self.copy, self.filled)])

    def test_a_placed_board_that_brings_none_of_the_runs_copper_is_the_stages_fill_and_nothing_is_filled(self):
        with mock.patch.object(route_run.kicad, "refill_zones", side_effect=self.fill):
            bare = route_run._placed_without_its_copper(self.run, self.pristine, self.stage, [])
        self.assertIs(bare, self.stage)
        self.assertEqual(self.fills, [])
        self.assertFalse(self.copy.exists())

    def promise(self):
        judged_input = Board.load(self.input_path)
        promise = route_run._promise(PLAN_OF_TWO, CLASSES_OF_TINY, judged_input, self.stage, {"promise_on": "placed"},
                                     lambda: route_run._placed_without_its_copper(self.run, self.pristine, self.stage, self.laid),
                                     self.run.log)
        return promise, planes_module.commitment(PLAN_OF_TWO, planes_module.ground_shares(judged_input, {"WALL"}))

    def test_through_the_promise_the_bare_board_is_measured_and_nothing_is_said(self):
        with mock.patch.object(route_run.kicad, "refill_zones", side_effect=self.fill):
            promise, on_the_input = self.promise()
        self.assertEqual(promise, on_the_input)                               # no zone on this board: both fills show no ground
        self.assertEqual(self.fills, [(self.copy, self.filled)])
        self.assertEqual(self.run.lines, [])                                  # measured: nothing to say

    def test_a_fill_that_fails_costs_the_run_nothing_the_input_decides_and_the_log_says_so(self):
        with mock.patch.object(route_run.kicad, "refill_zones", side_effect=kicad.KiCadError("KiCad could not fill\n  the board")):
            promise, on_the_input = self.promise()
        self.assertEqual(promise, on_the_input)
        self.assertEqual(self.run.lines, [NOT_MEASURED.format("KiCadError: KiCad could not fill the board") + DID_NOT_ACT])

    @unittest.skipIf(QUICK, "KiCad fills a board: not in the quick run")
    def test_with_kicads_own_fill(self):
        promise, on_the_input = self.promise()
        self.assertEqual(self.run.lines, [])                                  # KiCad filled the copy: nothing failed
        self.assertEqual(promise, on_the_input)
        bare = Board.load(self.filled)
        self.assertEqual([(track.net, track.layer) for track in bare.tracks], [("WALL", "F.Cu")])
        self.assertEqual(len(bare.vias), 0)


if __name__ == "__main__":
    unittest.main()
