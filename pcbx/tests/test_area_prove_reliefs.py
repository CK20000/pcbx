"""
`pcbx area prove` ANSWERS A NEWLY STARVED THERMAL RELIEF AS `pcbx area place` DOES (task A-117): ONE question for
both commands - pcbx.area.reliefs.kicads_word - and one way of saying it (pcbx.area.cli `_reliefs_left`,
`_reliefs_mended`).

WITHOUT KiCad (stand-ins for the comparison and for the mend):
  * the one question: KiCad is asked about the board against its input, and only where it names a starved relief the
    input does not have the mend is asked (`settle`); the mend's own question is the SAME question - a proof's exits
    are set apart in both, `area place` hands none; what KiCad cannot answer the caller hears;
  * what the commands say: the pads that are left go into the refusal with the reason that is true of each; the
    mended ones are a warning - for the PLACED board the sentence `area place` said before this task, byte for byte.
WITH KiCad (not PCBX_QUICK): devobordo's RP2040 block where `pcbx area place` set its 22 parts, with five tracks
straight from the controller's bottom pads to the area's edge laid by hand (a fan's stubs, measured 12-08: the
board on which the proof with the bundle escape was refused) - KiCad names Y1.4 of GND starved, 2 -> 3; the question
answers it with one spoke track, KiCad names it no more and nothing new, and the board is the written one plus that
track.
"""
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from pcbx import kicad
from pcbx.area import cli as cli_module
from pcbx.area import place as place_module
from pcbx.area import reliefs
from pcbx.board import Board
from pcbx.project import Project

ROOT = Path(__file__).resolve().parent.parent.parent
TMP = ROOT / "tmp"
QUICK = os.environ.get("PCBX_QUICK") == "1"
TYPE = reliefs.TYPE
DEVOBORDO = ROOT / "bench" / "boards" / "public_devobordo" / "place" / "devboard.kicad_pro"
# where `pcbx area place` set the 22 parts of the block U1_mcu in the square (39.33, 68.23) .. (56.07, 84.97)
POSES = {
    "C1": (44.5, 73.75, 0.0, "B"),
    "C2": (50.25, 72.5, 0.0, "B"),
    "C3": (48.5, 73.5, 0.0, "B"),
    "C4": (50.6, 74.35, -90.0, "B"),
    "C5": (48.05, 71.95, 90.0, "B"),
    "C6": (43.1, 74.75, 180.0, "B"),
    "C7": (45.45, 74.75, 0.0, "B"),
    "C8": (50.6, 71.5, 90.0, "F"),
    "C9": (49.6, 71.5, 90.0, "F"),
    "C10": (48.5, 79.5, 0.0, "B"),
    "C11": (48.6, 71.5, 90.0, "F"),
    "C12": (48.65, 81.2, -90.0, "B"),
    "C15": (44.0, 81.25, -90.0, "B"),
    "C16": (47.0, 80.5, 0.0, "B"),
    "D3": (43.5, 69.5, 0.0, "F"),
    "D4": (53.5, 76.75, 90.0, "B"),
    "R3": (49.0, 70.0, -90.0, "B"),
    "R4": (48.5, 69.5, -90.0, "F"),
    "R5": (47.0, 81.5, 0.0, "B"),
    "R8": (43.75, 69.5, 0.0, "B"),
    "R9": (51.75, 76.0, 0.0, "B"),
    "Y1": (42.95, 82.55, 180.0, "F")
}
EDGE_Y = 84.9685                  # the area's lower edge
PAD_Y = 80.0375                   # the controller's bottom row
STUBS = (("GPIO12", 45.1), ("GPIO13", 45.5), ("GPIO14", 45.9), ("GPIO15", 46.3), ("GND", 46.7))


class TestTheOneQuestion(unittest.TestCase):
    def setUp(self):
        TMP.mkdir(parents=True, exist_ok=True)
        self.folder = tempfile.TemporaryDirectory(dir=TMP)
        self.out = Path(self.folder.name)
        self.board = self.out / "board.kicad_pcb"
        self.calls = []
        self.lines = []

    def tearDown(self):
        self.folder.cleanup()

    def ask(self, answers, exits=None, told=None):
        answers = list(answers)

        def drc_compare(out, label, before, after, exits=None, again=None):
            self.calls.append({"out": Path(out), "label": label, "before": before, "after": Path(after), "exits": exits,
                               "again": again})
            return answers[len(self.calls) - 1]

        def settle(out, name, input_board, board_path, asked, again, ready, log=None, compare=None):
            self.settled = {"out": Path(out), "name": name, "input": input_board, "board": Path(board_path), "asked": asked,
                            "again": again, "ready": ready, "log": log}
            return compare(out, name, input_board, board_path, again=again), told     # the mend asks KiCad once more

        with mock.patch("pcbx.area.runfolder.drc_compare", side_effect=drc_compare), \
                mock.patch.object(reliefs, "settle", side_effect=settle) as settled:
            answer = reliefs.kicads_word(self.out, "area_x.prove", "the input", self.board, "what settle reads",
                                         log=self.lines.append, exits=exits)
        return answer, settled

    def test_where_nothing_is_starved_kicad_is_asked_once_and_no_mend_is_asked(self):
        first = {"ok": True, "added": {}, "reports": ["a", "b"]}
        pins = [{"net": "A", "layer": "F.Cu", "at": [1.0, 2.0]}]
        (asked, told), settled = self.ask([first], exits=pins)
        self.assertIs(asked, first)
        self.assertIsNone(told)
        self.assertFalse(settled.called)
        self.assertEqual(len(self.calls), 1)
        call = self.calls[0]
        self.assertEqual((call["out"], call["label"], call["before"], call["after"], call["exits"]),
                         (self.out, "area_x.prove", "the input", self.board, pins))
        # KiCad's fill of the result is kept where a mend would read it
        self.assertEqual(call["again"]["filled"], reliefs.filled_copy(self.out, "board.kicad_pcb"))

    def test_another_type_of_error_is_no_reason_for_a_mend(self):
        first = {"ok": False, "added": {"clearance": [0, 2]}}
        (asked, told), settled = self.ask([first])
        self.assertEqual((asked, told, settled.called), (first, None, False))

    def test_a_newly_starved_relief_is_mended_and_the_mend_asks_the_same_question(self):
        first = {"ok": False, "added": {TYPE: [2, 3]}}
        second = {"ok": True, "added": {}}
        mended = {"kept": True, "mended": [{"pad": "Y1.4"}], "still": []}
        pins = [{"net": "A", "layer": "F.Cu", "at": [1.0, 2.0]}]
        (asked, told), settled = self.ask([first, second], exits=pins, told=mended)
        self.assertIs(asked, second)                                       # KiCad's word on the board that STANDS
        self.assertIs(told, mended)
        self.assertTrue(settled.called)
        self.assertEqual((self.settled["out"], self.settled["name"], self.settled["input"], self.settled["board"]),
                         (self.out, "area_x.prove", "the input", self.board))
        self.assertIs(self.settled["asked"], first)
        self.assertEqual(self.settled["ready"], "what settle reads")
        self.settled["log"]("a word of the mend")
        self.assertEqual(self.lines, ["a word of the mend"])
        # two questions, both with the proof's exits set apart, both with the one `again` (the input is asked once)
        self.assertEqual([call["exits"] for call in self.calls], [pins, pins])
        self.assertIs(self.calls[0]["again"], self.calls[1]["again"])
        self.assertIs(self.settled["again"], self.calls[0]["again"])

    def test_area_place_hands_no_exits_and_none_is_set_apart(self):
        first = {"ok": False, "added": {TYPE: [0, 1]}}
        (asked, told), _settled = self.ask([first, {"ok": True, "added": {}}], told={"kept": True})
        self.assertEqual([call["exits"] for call in self.calls], [None, None])
        self.assertEqual((asked["ok"], told), (True, {"kept": True}))

    def test_what_kicad_cannot_answer_the_caller_hears(self):
        with mock.patch("pcbx.area.runfolder.drc_compare", side_effect=RuntimeError("no KiCad")):
            with self.assertRaises(RuntimeError):
                reliefs.kicads_word(self.out, "area_x", "the input", self.board, "ready")


class TestWhatTheCommandsSay(unittest.TestCase):
    MENDED = {"kept": True, "still": [], "mended": [{"pad": "U2.8", "how": "to a pad"}]}
    LEFT = {"kept": False, "mended": [],
            "still": [{"pad": "Y1.4", "net": "GND", "layer": "F.Cu", "why": "no answer was found for it"}]}

    def test_the_sentence_of_area_place_is_what_it_was(self):
        warnings = []
        cli_module._reliefs_mended("two", self.MENDED, warnings, "placed", "they are copper of the placement, not locked")
        self.assertEqual(warnings, [
            "area two: 1 starved thermal reliefs of the placed board are mended with copper (U2.8): KiCad counted fewer "
            "spokes at them than the project asks for, and the input has no such finding - `thermal_reliefs.mended` names "
            "each track and via; they are copper of the placement, not locked"])

    def test_the_proof_says_it_of_the_routed_board(self):
        warnings = []
        cli_module._reliefs_mended("mcu", dict(self.MENDED, mended=[{"pad": "Y1.4", "how": "to a pad"}]), warnings, "routed",
                                   "they are copper of the proof, held with the area")
        self.assertEqual(len(warnings), 1)
        self.assertIn("area mcu: 1 starved thermal reliefs of the routed board are mended with copper (Y1.4)", warnings[0])
        self.assertTrue(warnings[0].endswith("they are copper of the proof, held with the area"))

    def test_a_spoke_along_the_pours_own_is_said_once_more(self):
        warnings = []
        along = dict(self.MENDED, mended=[{"pad": "C4.1", "how": reliefs.ALONG}, {"pad": "U2.8", "how": "to a pad"}])
        cli_module._reliefs_mended("two", along, warnings, "placed", "x")
        self.assertEqual(len(warnings), 2)
        self.assertIn("the manual spoke of C4.1 lies along the pour's own spoke", warnings[1])

    def test_nothing_mended_and_nothing_is_said(self):
        for thermal in (None, self.LEFT):
            warnings = []
            cli_module._reliefs_mended("two", thermal, warnings, "routed", "x")
            self.assertEqual(warnings, [])

    def test_a_refusal_names_the_pads_that_are_left_with_their_reason(self):
        refused = {"code": "refused", "added": {TYPE: [2, 3]}, "message": "KiCad's DRC names errors"}
        cli_module._reliefs_left(refused, self.LEFT)
        self.assertEqual(refused["pads"], ["Y1.4"])
        self.assertEqual(refused["message"], "KiCad's DRC names errors - starved thermal reliefs that are not mended: "
                                             "Y1.4 (GND, F.Cu): no answer was found for it")
        for thermal in (None, self.MENDED):                                # nothing is left: the refusal is as it was
            plain = {"code": "refused", "message": "m"}
            cli_module._reliefs_left(plain, thermal)
            self.assertEqual(plain, {"code": "refused", "message": "m"})

    def test_both_commands_ask_the_one_question(self):
        source = Path(cli_module.__file__).read_text(encoding="utf-8")
        self.assertEqual(source.count("reliefs.kicads_word("), 2)          # `area place` and `area prove`
        self.assertIn("exits=proof.pins)", source)                         # ... the proof's with its exits set apart
        self.assertNotIn("drc_compare(", source)                           # no question of a command goes round it
        self.assertEqual(source.count("_reliefs_left(refused, thermal)"), 2)
        self.assertEqual(source.count("_reliefs_mended(one.id, thermal, warnings,"), 2)


@unittest.skipIf(QUICK, "PCBX_QUICK: KiCad fills and checks devobordo's board three times")
class TestDevobordosCrystal(unittest.TestCase):
    """The relief the proof with a fan starved on devobordo's RP2040 block (measured 2026-12-08): Y1.4 of GND has two
    spokes on the placed board and one where a track runs past it to the area's edge."""

    def test_the_starved_relief_is_mended_and_kicad_names_it_no_more(self):
        TMP.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=TMP) as folder:
            out = Path(folder) / "out"
            (out / "input").mkdir(parents=True)
            (out / kicad.RUN_MARKER).write_text("a run folder of pcbx\n", encoding="utf-8")
            project = Project.open(DEVOBORDO)
            kicad.copy_project_context(project.dir, out / "input", project.name)
            board = Board.load(project.pcb_path)
            for ref, (x, y, rot, side) in POSES.items():                   # where `area place` set the block
                board.move_footprint(ref, x, y, rot, side)
            placed = board.save(out / "input" / project.pcb_path.name)     # the proof's input: KiCad's own code moved them
            board = Board.load(placed)
            board.seed_uuids("a117")
            for net, x in STUBS:                                           # the proof's copper: five ends ON the edge
                board.add_track(net, "F.Cu", (x, PAD_Y), (x, EDGE_Y), 0.2)
            kicad.copy_project_context(out / "input", out, project.name)
            written = board.save(out / project.pcb_path.name)
            as_written = written.read_bytes()
            pins = [{"net": net, "layer": "F.Cu", "at": [x, EDGE_Y]} for net, x in STUBS]
            ready = place_module.prepare(Project.open(out / "input" / "devboard.kicad_pro").copy_to(out / "work"))
            lines = []
            asked, told = reliefs.kicads_word(out, "area_U1_mcu.prove", placed, written, ready, log=lines.append,
                                              exits=pins)
            self.assertIsNotNone(told, asked)                              # KiCad named a starved relief the input lacks
            self.assertEqual((told["starved"], told["kept"], told["left"], told["still"], told["why"]),
                             (1, True, [], [], ""), (told, lines))
            self.assertEqual([(row["pad"], row["net"], row["layer"]) for row in told["mended"]], [("Y1.4", "GND", "F.Cu")])
            row = told["mended"][0]
            self.assertGreaterEqual(row["tracks"] + row["vias"], 1)
            # KiCad's word on the board that stands: nothing the input does not have, not one connection more open
            self.assertEqual((asked["ok"], asked["added"]), (True, {}))
            self.assertEqual(asked["errors"][1], asked["errors"][0])
            report = json.loads((out / "area_U1_mcu.prove.drc_after.json").read_text(encoding="utf-8"))
            before = json.loads((out / "area_U1_mcu.prove.drc_before.json").read_text(encoding="utf-8"))
            self.assertEqual(reliefs.counts(report).get(TYPE, 0), reliefs.counts(before).get(TYPE, 0))
            # the board: as it was written, and the mend's copper of GND on it
            kept = reliefs.scratch_of(out) / "as_written" / written.name
            self.assertEqual(kept.read_bytes(), as_written)
            mended, first = Board.load(written), Board.load(kept)
            known = {track.uuid for track in first.tracks}
            new = [track for track in mended.tracks if track.uuid not in known]
            self.assertEqual(len(new), row["tracks"])
            self.assertEqual({track.net for track in new}, {"GND"})
            self.assertEqual(len(mended.vias) - len(first.vias), row["vias"])
            self.assertTrue(any("mended" in line and "Y1.4" in line for line in lines), lines)


if __name__ == "__main__":
    unittest.main()
