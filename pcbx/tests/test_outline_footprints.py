"""
C-001 (FIX-1) - the outline that footprints help to close: switch V2-OUTLINE-FP.

v1's record (results/holdout/final_evaluation.md, K-701): `pcbx all` refused a board with exit code 5 - "the outline
on Edge.Cuts does not close: it is open between (80.1300, 53.9000) and (89.3700, 53.9000) mm, a gap of 9.2400 mm; 9
drawings of footprints on Edge.Cuts move with their parts and are not asked". KiCad reads that outline as closed: it
counts what footprints draw on Edge.Cuts, and there a USB connector (J15) draws its cut-out into the board's edge.

  * pcbx.geom.along_ring / on_ring: is a drawing a piece of a loop - not one that only crosses or touches it;
  * Board.outline_found() with the switch ON: where the board's own drawings close no loop, the footprints' drawings
    are counted; the outline they close together is the board's ("carried_by" names the footprints on it); where they
    close nothing of the board's own the outline stays open and the gap named is the one all drawings leave;
  * Board.outline_carriers(): the footprints with a drawing on the outer loop - none where the board's own drawings
    close that loop (a part's cut-out inside the board moves with its part, as before);
  * the placement model never moves a carrier: it is fixed with the reason "outline", `move` refuses it;
  * `pcbx place` and `pcbx all` go on to the placement's first step on such a board and say in ONE line of log.txt
    and report.md which part carries the outline; a board with NO outline at all still stops with the owner's
    sentence, exit code 5 - and so does a board whose carrier does not meet the gap;
  * the board of the record itself (bench/boards/tinytapeout_rp2040): one closed outline of 104.5 x 81.0 mm, J15;
  * WITH THE SWITCH OFF every answer is v1's, word for word;
  * one whole run of `pcbx place` (not with PCBX_QUICK=1): the carrier stands where the input has it, the board that
    is published has one closed outline.

Needs KiCad for the commands (pcbx.kicad.find, asked by every run's start); only the whole run starts KiCad jobs.
"""
import contextlib
import json
import os
import shutil
import unittest
import uuid
from pathlib import Path
from unittest import mock

import pcbx
from pcbx import cli, geom, improve, run as run_module
from pcbx.board import Board
from pcbx.place import run as place_run
from pcbx.place.model import Model, PlaceError
from pcbx.plugin import outline as plugin_outline
from pcbx.project import Project
from pcbx.tests.test_no_outline import INPUTS, SENTENCE, Reached, fixture_with, fp_line, fp_rect, gr_line, gr_rect, sha

PACKAGE = Path(pcbx.__file__).resolve().parent
ROOT = PACKAGE.parent
TMP = ROOT / "tmp" / "builder-c"
SWITCH = "V2-OUTLINE-FP"
QUICK = os.environ.get("PCBX_QUICK") == "1"
WHOLE_RUN_S = 300.0             # --time-limit of the one whole run: an upper bound for a busy PC
RECORD = ROOT / "bench" / "boards" / "tinytapeout_rp2040" / "place" / "tinytapeout-demo.kicad_pcb"
# v1's own words for that board (results/holdout/final_evaluation.md, the engine's second line): never read from the code
RECORD_SAID = ("the outline on Edge.Cuts does not close: it is open between (80.1300, 53.9000) and (89.3700, 53.9000) mm, "
               "a gap of 9.2400 mm; 9 drawings of footprints on Edge.Cuts move with their parts and are not asked")

# Where the parts of the fixture place_small lie (the one line of each footprint that says so; each stands once in the file)
C1 = "\t\t(at 126 115)\n"                # a capacitor in the middle of the board: movable
C2 = "\t\t(at 150 105)\n"                # a capacitor that lies BESIDE the board (the fixture's outline ends at x = 140)
X1 = "\t\t(at 130 108)\n"                # a part without a courtyard, on the board: movable

# THE BOARD'S OWN DRAWINGS with a gap of 4 mm in the upper edge, from (124, 100) to (128, 100): five lines that close no loop
OPEN_EDGE = (gr_line(100, 100, 124, 100, 1) + gr_line(128, 100, 140, 100, 2) + gr_line(140, 100, 140, 130, 3)
             + gr_line(140, 130, 100, 130, 4) + gr_line(100, 130, 100, 100, 5))
# ... and what C1 draws on Edge.Cuts in its own frame (it lies at (126, 115)): a cut-out of 4 x 2 mm into that edge,
# on the board (124, 100) -> (124, 102) -> (128, 102) -> (128, 100)
NOTCH = fp_line(-2, -15, -2, -13, 1) + fp_line(-2, -13, 2, -13, 2) + fp_line(2, -13, 2, -15, 3)
# the same cut-out 0.5 mm to the right: it meets neither end of the gap
NOTCH_BESIDE_THE_GAP = fp_line(-1.5, -15, -1.5, -13, 1) + fp_line(-1.5, -13, 2.5, -13, 2) + fp_line(2.5, -13, 2.5, -15, 3)
CLOSED = ("one closed outline of 40.000 x 30.000 mm, closed with 3 drawings of footprints on Edge.Cuts - C1 carries a "
          "piece of the outline and is not moved")


@contextlib.contextmanager
def the_switch(on: bool):
    """V2-OUTLINE-FP on or off for a piece of a test, WHATEVER THE TREE HAS KEPT (as pcbx/tests/test_backend_adopt.py
    does it for L-702): PCBX_TRY with or without the name, and - for 'off' - pcbx.improve reads a scratch copy of the
    improvements file in force whose `kept` does not name it. Both are as they were afterwards."""
    import yaml
    had_try, had_file = os.environ.get(improve.ENV_TRY), os.environ.get(improve.ENV_FILE)
    tried = [name.strip() for name in (had_try or "").split(",") if name.strip() and name.strip() != SWITCH]
    scratch = None
    if on:
        tried.append(SWITCH)
    else:
        source = Path(had_file) if had_file else improve.FILE
        raw = (yaml.safe_load(source.read_text(encoding="utf-8")) or {}) if source.is_file() else {}
        raw["kept"] = [name for name in raw.get("kept") or [] if str(name) != SWITCH]
        scratch = TMP / f"improvements_without_the_switch_{uuid.uuid4().hex[:8]}.yaml"
        scratch.parent.mkdir(parents=True, exist_ok=True)
        scratch.write_text(yaml.safe_dump(raw), encoding="utf-8")
        os.environ[improve.ENV_FILE] = str(scratch)
    if tried:
        os.environ[improve.ENV_TRY] = ",".join(tried)
    else:
        os.environ.pop(improve.ENV_TRY, None)
    try:
        yield
    finally:
        for name, value in ((improve.ENV_TRY, had_try), (improve.ENV_FILE, had_file)):
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value
        if scratch is not None:
            with contextlib.suppress(OSError):
                scratch.unlink()


def drawn_by(board_file: Path, part: str, drawing: str) -> Path:
    """`drawing` (fp_* items) put into the footprint of the fixture whose place is the line `part`."""
    text = board_file.read_bytes().decode("utf-8")
    assert text.count(part) == 1, "the fixture is not as this test knows it"
    board_file.write_bytes(text.replace(part, part + drawing).encode("utf-8"))
    return board_file


def rectangle(x0, y0, x1, y1):
    """The boundary of a rectangle, as the loop of `geom.chain_loops` has it."""
    (loop,) = geom.chain_loops([[(x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0)]])
    return loop.exterior


def ends_of(found: dict):
    return sorted([found["gap_mm"]["from"], found["gap_mm"]["to"]])


class TmpCase(unittest.TestCase):
    def setUp(self):
        self.tmp = TMP / f"test_outline_footprints_{uuid.uuid4().hex[:8]}"
        self.tmp.mkdir(parents=True)
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def board_file(self, name: str, edge: str, *drawings) -> Path:
        """The fixture's project in a folder of its own: `edge` in place of its outline, and (part, drawing) pairs."""
        board_file = fixture_with(self.tmp / name / "project", edge)
        for part, drawing in drawings:
            drawn_by(board_file, part, drawing)
        return board_file

    def notch(self, name: str = "notch") -> Path:
        return self.board_file(name, OPEN_EDGE, (C1, NOTCH))


# =================================================================================== is a drawing a piece of a loop?
class APieceOfALoop(unittest.TestCase):
    RING = None

    def setUp(self):
        self.ring = rectangle(0, 0, 10, 10)

    def test_a_drawing_along_the_loop_shares_its_own_length_with_it(self):
        for line, length in (([(2, 0), (6, 0)], 4.0), ([(10, 3), (10, 9.5)], 6.5), ([(0, 0), (10, 0), (10, 10)], 20.0)):
            with self.subTest(line=line):
                self.assertAlmostEqual(geom.along_ring(line, self.ring), length, delta=0.03)      # + the round ends: 2 x 0.01 mm
                self.assertTrue(geom.on_ring(line, self.ring))

    def test_a_drawing_that_crosses_or_touches_the_loop_is_no_piece_of_it(self):
        cases = {"it crosses the loop": [(5, -3), (5, 3)], "it ends on the loop": [(5, 0), (5, 5)],
                 "it starts in a corner and leaves": [(10, 10), (14, 14)], "it lies inside": [(2, 2), (8, 2)],
                 "it lies beside the loop, 0.03 mm away": [(2, -0.03), (6, -0.03)]}
        for name, line in cases.items():
            with self.subTest(name):
                self.assertLess(geom.along_ring(line, self.ring), 0.05)
                self.assertFalse(geom.on_ring(line, self.ring))

    def test_the_lattice_of_the_chaining_is_the_distance_that_counts(self):
        """`chain_loops` snaps the end points of the lines to a lattice of 0.01 mm: a line that became a piece of the
        loop lies within that distance of it."""
        self.assertTrue(geom.on_ring([(2, 0.004), (6, -0.004)], self.ring))
        self.assertFalse(geom.on_ring([(2, 0.02), (6, 0.02)], self.ring))

    def test_a_short_drawing_counts_with_half_of_itself_a_long_one_with_half_a_millimetre(self):
        self.assertTrue(geom.on_ring([(3, 0), (3.3, 0)], self.ring))                 # 0.3 mm long, all of it on the loop
        self.assertFalse(geom.on_ring([(9.9, 0), (10, 0), (10.3, -0.3)], self.ring))  # 0.1 of its 0.52 mm
        long_one = [(9.6, 10), (30, 10)]                                             # 0.4 of its 20.4 mm
        self.assertGreater(geom.along_ring(long_one, self.ring), 0.39)
        self.assertFalse(geom.on_ring(long_one, self.ring))
        self.assertTrue(geom.on_ring([(9.4, 10), (30, 10)], self.ring))              # 0.6 mm of it

    def test_what_is_no_line_is_no_piece(self):
        for line in ([], [(1, 0)], [(1, 0), (1, 0)]):
            with self.subTest(line=line):
                self.assertEqual(geom.along_ring(line, self.ring), 0.0)
                self.assertFalse(geom.on_ring(line, self.ring))


# =================================================================================== the board file, the switch ON
class ThePartsDrawingsAreCounted(TmpCase):
    def test_a_cut_out_drawn_by_a_part_closes_the_board_s_own_open_edge(self):
        board = Board.load(self.notch())
        with the_switch(True):
            found = board.outline_found()
            self.assertIsNone(run_module.need_outline(board))                    # no stop (a board of no run: nothing said)
            self.assertEqual([fp.ref for fp in board.outline_carriers()], ["C1"])
        self.assertEqual(found, {"found": "one", "detail": CLOSED, "items": 8, "loops": 1, "carried_by": ["C1"]})
        json.dumps(found)
        self.assertAlmostEqual(board.outline.area, 1200.0 - 8.0, places=6)       # pcbx's own reading: the board less the cut-out
        self.assertEqual(board.outline.bounds, (100.0, 100.0, 140.0, 130.0))
        self.assertEqual((len(board.edge_lines), len(board.part_edge_lines)), (8, 3))
        self.assertEqual([fp.ref for fp in board.part_edge_owners], ["C1", "C1", "C1"])

    def test_with_the_switch_off_the_same_board_is_refused_in_v1_s_words(self):
        board = Board.load(self.notch())
        with the_switch(False):
            found = board.outline_found()
            with self.assertRaises(run_module.NoOutline) as stopped:
                run_module.need_outline(board)
        self.assertEqual((found["found"], found["items"], found["loops"]), ("not_closed", 5, 0))
        self.assertEqual(ends_of(found), [[124.0, 100.0], [128.0, 100.0]])
        self.assertAlmostEqual(found["gap_mm"]["length"], 4.0, places=6)
        self.assertEqual(found["detail"], "the outline on Edge.Cuts does not close: it is open between (124.0000, 100.0000) and "
                                          "(128.0000, 100.0000) mm, a gap of 4.0000 mm; 3 drawings of footprints on Edge.Cuts "
                                          "move with their parts and are not asked")
        self.assertNotIn("carried_by", found)
        self.assertTrue(str(stopped.exception).startswith(SENTENCE))

    def test_a_cut_out_that_does_not_meet_the_gap_leaves_the_outline_open_and_the_gap_named_is_the_real_one(self):
        board = Board.load(self.board_file("beside_the_gap", OPEN_EDGE, (C1, NOTCH_BESIDE_THE_GAP)))
        with the_switch(True):
            found = board.outline_found()
            with self.assertRaises(run_module.NoOutline) as stopped:
                run_module.need_outline(board)
        self.assertEqual((found["found"], found["items"], found["loops"]), ("not_closed", 8, 0))     # all drawings were read
        self.assertEqual(ends_of(found), [[124.0, 100.0], [124.5, 100.0]])           # the board's end and the part's
        self.assertAlmostEqual(found["gap_mm"]["length"], 0.5, places=6)
        self.assertIn("a gap of 0.5000 mm (4 ends are open, these two are the nearest)", found["detail"])
        self.assertTrue(found["detail"].endswith("; 3 drawings of footprints on Edge.Cuts were counted and do not close it"))
        self.assertNotIn("not asked", found["detail"])
        self.assertNotIn("carried_by", found)
        self.assertEqual(stopped.exception.found, found)
        with the_switch(True):
            self.assertEqual(board.outline_carriers(), [])                           # no outline: nothing carries one

    def test_a_part_s_own_loop_beside_the_board_s_open_outline_closes_nothing_of_it(self):
        """v1's test of the same board (test_no_outline: 'the board's own open outline is named whatever a part
        draws'): the part's little rectangle is a closed loop, and it is not the board."""
        board = Board.load(self.board_file("own_loop", INPUTS["not_closed"], (C2, fp_rect(-1, -0.5, 1, 0.5, 1))))
        with the_switch(True):
            found = board.outline_found()
            with self.assertRaises(run_module.NoOutline):
                run_module.need_outline(board)
        self.assertEqual((found["found"], found["items"], found["loops"]), ("not_closed", 4, 0))
        self.assertEqual(ends_of(found), [[100.0, 100.0], [100.0, 100.05]])
        self.assertTrue(found["detail"].endswith("a gap of 0.0500 mm; 1 drawing of footprints on Edge.Cuts was counted and "
                                                 "does not close it"), found["detail"])

    def test_a_second_loop_of_another_part_beside_the_board_is_said_and_no_stop(self):
        board = Board.load(self.board_file("two", OPEN_EDGE, (C1, NOTCH), (C2, fp_rect(-1, -0.5, 1, 0.5, 4))))
        with the_switch(True):
            found = board.outline_found()
            self.assertIsNone(run_module.need_outline(board))
        self.assertEqual((found["found"], found["items"], found["loops"], found["carried_by"]), ("several_loops", 9, 2, ["C1"]))
        self.assertEqual(found["detail"],
                         "2 closed loops on Edge.Cuts lie beside each other, none inside another: 40.000 x 30.000 mm at "
                         "(100.000, 100.000), 2.000 x 1.000 mm at (149.000, 104.500), the largest closed with 4 drawings of "
                         "footprints on Edge.Cuts - C1 carries a piece of the outline and is not moved")
        self.assertAlmostEqual(board.outline.area, 1192.0, places=6)                 # the largest is the board, as before

    def test_two_parts_carry_the_outline_and_one_of_them_with_a_short_piece_of_a_long_line(self):
        """The cut-out is 0.4 mm wide: C1 draws its two sides, X1 its bottom - a line of 24 mm of which 0.4 mm lie
        on the loop, too little to be called a piece of it. The loop does not stand on C1's drawings alone, so every
        footprint that draws along it keeps its place."""
        edge = (gr_line(100, 100, 125.8, 100, 1) + gr_line(126.2, 100, 140, 100, 2) + gr_line(140, 100, 140, 130, 3)
                + gr_line(140, 130, 100, 130, 4) + gr_line(100, 130, 100, 100, 5))
        sides = fp_line(-0.2, -15, -0.2, -13, 1) + fp_line(0.2, -13, 0.2, -15, 2)
        bottom = fp_line(-16, -6, 8, -6, 3)                                          # X1 lies at (130, 108): (114, 102) -> (138, 102)
        board = Board.load(self.board_file("short_piece", edge, (C1, sides), (X1, bottom)))
        long_line = next(line for line, fp in zip(board.part_edge_lines, board.part_edge_owners) if fp.ref == "X1")
        self.assertFalse(geom.on_ring(long_line, board.outline.exterior))
        self.assertEqual([fp.ref for fp in board.outline_carriers()], ["C1", "X1"])   # in the order of the file
        with the_switch(True):
            found = board.outline_found()
        self.assertEqual((found["found"], found["carried_by"]), ("one", ["C1", "X1"]))
        self.assertTrue(found["detail"].endswith("closed with 3 drawings of footprints on Edge.Cuts - C1, X1 carry pieces of "
                                                 "the outline and are not moved"), found["detail"])
        self.assertAlmostEqual(board.outline.area, 1200.0 - 0.8, places=6)

    def test_a_board_with_no_outline_at_all_is_still_no_item(self):
        with the_switch(True):
            bare = Board.load(self.board_file("bare", INPUTS["no_item"])).outline_found()
            loose = Board.load(self.board_file("loose", INPUTS["no_item"], (C2, fp_line(-1, 0, 1, 0, 1)))).outline_found()
        self.assertEqual(bare, {"found": "no_item", "detail": "there is no item on Edge.Cuts", "items": 0, "loops": 0})
        self.assertEqual(loose, {"found": "no_item", "items": 0, "loops": 0,
                                 "detail": "there is no item of the board itself on Edge.Cuts; 1 drawing of footprints on "
                                           "Edge.Cuts closes no loop"})

    def test_a_footprint_that_carries_the_whole_outline_is_named(self):
        """Where the board itself draws nothing a footprint's loop was the board's in v1 already (a template): the
        answer is v1's, and with the switch on it names the footprint - which keeps its place."""
        board = Board.load(self.board_file("whole", INPUTS["no_item"], (C2, fp_rect(-30, -20, 30, 20, 1))))
        with the_switch(False):
            before = board.outline_found()
        with the_switch(True):
            found = board.outline_found()
        said = "one closed outline of 60.000 x 40.000 mm; drawn in footprints - the board itself has no item on Edge.Cuts"
        self.assertEqual(before, {"found": "one", "detail": said, "items": 1, "loops": 1})
        self.assertEqual(found, {"found": "one", "detail": said + "; C2 carries a piece of the outline and is not moved",
                                 "items": 1, "loops": 1, "carried_by": ["C2"]})
        self.assertEqual([fp.ref for fp in board.outline_carriers()], ["C2"])

    def test_the_board_s_own_closed_outline_is_asked_alone_as_before(self):
        """A part's cut-out INSIDE a board that closes by its own drawings moves with its part: nothing changes."""
        board = Board.load(self.board_file("inside", gr_rect(100, 100, 140, 130, 1), (C1, fp_rect(-0.5, 3, 0.5, 4, 1))))
        answers = []
        for state in (False, True):
            with the_switch(state):
                answers.append(board.outline_found())
                self.assertIsNone(run_module.need_outline(board))
        self.assertEqual(answers[0], answers[1])
        self.assertEqual(answers[1], {"found": "one", "items": 1, "loops": 1,
                                      "detail": "one closed outline of 40.000 x 30.000 mm; 1 drawing of footprints on Edge.Cuts "
                                                "moves with its part and is not asked"})
        self.assertEqual(board.outline_carriers(), [])
        self.assertEqual(len(board.outline.interiors), 1)                            # the cut-out, where the part lies now


# =================================================================================== the placer never moves a carrier
class ACarrierKeepsItsPlace(TmpCase):
    def test_the_model_fixes_the_carrier_and_refuses_to_move_it(self):
        project = Project.open(self.notch())
        with the_switch(True):
            model = Model.open(project)
            part = model.parts["C1"]
            self.assertTrue(part.fixed)
            self.assertEqual(part.reasons, ["outline"])
            self.assertNotIn("C1", model.movable)
            self.assertEqual(model.summary()["fixed_by"].get("outline"), 1)
            with self.assertRaises(PlaceError) as refused:
                model.move("C1", 127.0, 115.0)
            self.assertEqual(str(refused.exception), "C1 is fixed (outline): it is not moved")
            with self.assertRaises(PlaceError):
                model.move("C1", rot=90.0, check=False)                              # a turn would turn its drawings too
        fp = model.board.fp("C1")
        self.assertEqual(fp.pose, (126.0, 115.0, 0.0, "F"))
        self.assertFalse(fp.moved)

    def test_without_the_switch_the_model_is_v1_s(self):
        """v1 stops such a board before a model is made; the model itself knows no such reason."""
        project = Project.open(self.notch("off"))
        with the_switch(False):
            model = Model.open(project)
        self.assertFalse(model.parts["C1"].fixed)
        self.assertEqual(model.parts["C1"].reasons, [])
        self.assertNotIn("outline", model.summary()["fixed_by"])

    def test_a_part_whose_cut_out_lies_inside_the_board_stays_movable(self):
        board_file = self.board_file("inside", gr_rect(100, 100, 140, 130, 1), (C1, fp_rect(-0.5, 3, 0.5, 4, 1)))
        with the_switch(True):
            model = Model.open(Project.open(board_file))
        self.assertFalse(model.parts["C1"].fixed)
        self.assertNotIn("outline", model.summary()["fixed_by"])

    def test_a_footprint_that_carries_the_whole_outline_is_fixed_wherever_it_lies(self):
        board_file = self.board_file("whole", INPUTS["no_item"], (C2, fp_rect(-30, -20, 30, 20, 1)))
        with the_switch(True):
            model = Model.open(Project.open(board_file))
        self.assertIn("outline", model.parts["C2"].reasons)
        self.assertTrue(model.parts["C2"].fixed)


# =================================================================================== the commands
class TheCommands(TmpCase):
    def test_place_and_all_go_on_to_the_first_step_and_say_who_carries_the_outline(self):
        for command in ("place", "all"):
            with self.subTest(command):
                board_file = self.notch(f"go_{command}")
                out = self.tmp / f"go_{command}" / "out"
                with the_switch(True), \
                        mock.patch.object(place_run.classify_module, "classify_nets", side_effect=Reached("the first step")):
                    result = cli.run_command(command, board_file, out=out, options={"images": False})
                self.assertEqual(result.exit_code, 4)                            # the stand-in's own end, not the outline's
                self.assertEqual(result.run["error"], "Reached: the first step")
                self.assertNotIn("no_outline", result.run)
                log = (out / "log.txt").read_text(encoding="utf-8")
                self.assertEqual(log.count("Edge.Cuts: " + CLOSED), 1, log)      # ... said, in one line
                self.assertNotIn(SENTENCE, log)

    def test_the_line_stands_once_in_the_log_and_in_the_report(self):
        board_file = self.notch("said")
        with the_switch(True):
            run = run_module.Run.start("place", board_file, out=self.tmp / "said" / "out", options={"images": False}, images=False)
            self.assertIsNone(run_module.need_outline(run.work.board()))
            result = run.finish()
        log = (result.out / "log.txt").read_text(encoding="utf-8")
        report = (result.out / "report.md").read_text(encoding="utf-8")
        self.assertEqual(log.count("Edge.Cuts: " + CLOSED), 1, log)
        self.assertEqual(report.count("Edge.Cuts: " + CLOSED), 1, report)
        self.assertIn("Edge.Cuts: " + CLOSED + ".", report.splitlines())
        self.assertNotIn(SENTENCE, log + report)
        self.assertNotIn("no_outline", result.run)
        self.assertEqual(result.exit_code, 0)

    def test_with_the_switch_off_the_same_board_stops_as_in_v1(self):
        board_file = self.notch("off")
        before = {path.name: sha(path) for path in board_file.parent.iterdir() if path.is_file()}
        first_step = AssertionError("the placement's first step was reached")
        with the_switch(False), mock.patch.object(place_run.classify_module, "classify_nets", side_effect=first_step):
            result = cli.run_command("all", board_file, out=self.tmp / "off" / "out", options={"images": False})
        self.assertEqual(result.exit_code, 5)
        said = result.run["no_outline"]
        self.assertEqual((said["message"], said["found"], said["items"]), (SENTENCE, "not_closed", 5))
        self.assertTrue(said["detail"].endswith("3 drawings of footprints on Edge.Cuts move with their parts and are not asked"))
        self.assertEqual(result.run["moved_parts"], [])
        self.assertEqual({path.name: sha(path) for path in board_file.parent.iterdir() if path.is_file()}, before)

    def test_a_board_with_no_outline_at_all_still_stops_with_the_owner_s_sentence(self):
        """... with the switch on: nothing is drawn on Edge.Cuts, nothing is placed, and the plugin may offer its
        dialog for a size (pcbx.plugin.outline: an outline is drawn only where the board has none at all)."""
        first_step = AssertionError("the placement's first step was reached")
        for command in ("place", "all"):
            with self.subTest(command):
                board_file = self.board_file(f"bare_{command}", INPUTS["no_item"])
                out = self.tmp / f"bare_{command}" / "out"
                with the_switch(True), mock.patch.object(place_run.classify_module, "classify_nets", side_effect=first_step):
                    result = cli.run_command(command, board_file, out=out, options={"images": False})
                    asked = plugin_outline.ask(board_file)
                self.assertEqual(result.exit_code, 5)
                self.assertEqual(result.run["no_outline"], {"message": SENTENCE, "found": "no_item",
                                                            "detail": "there is no item on Edge.Cuts", "items": 0, "loops": 0})
                log = (out / "log.txt").read_text(encoding="utf-8")
                self.assertTrue(any(line.endswith("  " + SENTENCE) for line in log.splitlines()), log)
                self.assertIn(SENTENCE, (out / "report.md").read_text(encoding="utf-8").splitlines())
                self.assertEqual(result.run["moved_parts"], [])
                self.assertFalse((out / board_file.name).exists())                   # no result board
                self.assertIs(asked["can_draw"], True)                               # the size dialog is offered
                self.assertEqual(asked["found"], "no_item")

    def test_a_carrier_that_does_not_meet_the_gap_stops_with_the_sentence_and_the_real_gap(self):
        board_file = self.board_file("beside_the_gap", OPEN_EDGE, (C1, NOTCH_BESIDE_THE_GAP))
        first_step = AssertionError("the placement's first step was reached")
        with the_switch(True), mock.patch.object(place_run.classify_module, "classify_nets", side_effect=first_step):
            result = cli.run_command("place", board_file, out=self.tmp / "beside_the_gap" / "out", options={"images": False})
            asked = plugin_outline.ask(board_file)
        self.assertEqual(result.exit_code, 5)
        said = result.run["no_outline"]
        self.assertEqual((said["message"], said["found"], said["items"]), (SENTENCE, "not_closed", 8))
        self.assertAlmostEqual(said["gap_mm"]["length"], 0.5, places=6)
        self.assertEqual(sorted(set(said) - {"gap_mm"}), ["detail", "found", "items", "loops", "message"])
        self.assertIs(asked["can_draw"], False)                                      # an open outline is the user's to mend
        self.assertIn("mend them in KiCad", asked["why_not"])

    def test_the_plugin_draws_no_second_outline_on_a_board_that_closes_with_a_part(self):
        board_file = self.notch("plugin")
        with the_switch(True):
            asked = plugin_outline.ask(board_file)
            with self.assertRaises(plugin_outline.OutlineRefused) as refused:
                plugin_outline.draw(board_file, 80, 50, out=self.tmp / "plugin" / "drawn")
        self.assertEqual((asked["found"], asked["can_draw"]), ("one", False))
        self.assertEqual(str(refused.exception), "the board has a closed outline on Edge.Cuts already: nothing is drawn")
        self.assertFalse((self.tmp / "plugin" / "drawn").exists())


# =================================================================================== the board of the record
class TheBoardOfTheRecord(unittest.TestCase):
    """bench/boards/tinytapeout_rp2040 - v1's holdout board, a regression row of v2 (read only)."""

    @classmethod
    def setUpClass(cls):
        if not RECORD.is_file():
            raise AssertionError(f"the row's input is missing: {RECORD}")
        cls.board = Board.load(RECORD)

    def test_with_the_switch_off_it_is_refused_in_the_words_of_the_record(self):
        with the_switch(False):
            found = self.board.outline_found()
            with self.assertRaises(run_module.NoOutline):
                run_module.need_outline(self.board)
        self.assertEqual(found["detail"], RECORD_SAID)
        self.assertEqual((found["found"], found["items"], found["loops"], found["gap_mm"]["length"]), ("not_closed", 11, 0, 9.24))

    def test_with_the_switch_on_it_has_one_closed_outline_and_j15_carries_it(self):
        with the_switch(True):
            found = self.board.outline_found()
            self.assertIsNone(run_module.need_outline(self.board))
            carriers = self.board.outline_carriers()
        self.assertEqual(found, {"found": "one", "items": 20, "loops": 1, "carried_by": ["J15"],
                                 "detail": "one closed outline of 104.500 x 81.000 mm, closed with 9 drawings of footprints on "
                                           "Edge.Cuts - J15 carries a piece of the outline and is not moved"})
        self.assertEqual([(fp.ref, fp.lib_id) for fp in carriers], [("J15", "TinyTapeout:GCT_USB4500-03-0-A_REVA")])
        self.assertEqual({fp.ref for fp in self.board.part_edge_owners}, {"J15"})
        self.assertEqual(len(self.board.part_edge_lines), 9)
        shape = self.board.outline
        self.assertEqual(shape.bounds, (56.5, 53.5, 161.0, 134.5))
        self.assertEqual(len(shape.interiors), 0)
        self.assertAlmostEqual(shape.area, 8395.275, delta=0.01)                     # the board less the connector's cut-out

    @unittest.skipIf(QUICK, "PCBX_QUICK=1: the placement model of a board with 309 footprints")
    def test_its_model_holds_j15_for_the_outline(self):
        with the_switch(True):
            model = Model(Board.load(RECORD))
            reasons = list(model.parts["J15"].reasons)
            with self.assertRaises(PlaceError) as refused:
                model.move("J15", 90.0, 60.0)
        self.assertIn("outline", reasons)
        self.assertTrue(model.parts["J15"].fixed)
        self.assertIn("J15 is fixed (", str(refused.exception))
        self.assertEqual(model.summary()["fixed_by"].get("outline"), 1)


# =================================================================================== one whole run
class InAWholeRun(TmpCase):
    @unittest.skipIf(QUICK, "PCBX_QUICK=1: one whole run of `pcbx place` (the judge asks KiCad)")
    def test_pcbx_place_places_the_board_and_leaves_the_carrier_where_it_is(self):
        board_file = self.notch("whole")
        before = board_file.read_bytes()
        out = self.tmp / "whole" / "out"
        with the_switch(True):
            result = cli.run_command("place", board_file, out=out, options={"images": False, "time_limit": WHOLE_RUN_S})
            log = (out / "log.txt").read_text(encoding="utf-8") if (out / "log.txt").is_file() else ""
            said = (f"`pcbx place` ended with exit code {result.exit_code} "
                    f"({result.run.get('error') or result.run.get('message') or 'no error named'})\n" + log[-4000:])
            self.assertEqual(board_file.read_bytes(), before, "the input was written")
            self.assertIn(result.exit_code, (0, 1), said)       # 1: what the blocks leave open is `pcbx route`'s to finish
            record = json.loads((out / "run.json").read_text(encoding="utf-8"))
            self.assertNotIn("no_outline", record)
            self.assertEqual(log.count("Edge.Cuts: " + CLOSED), 1, said)
            self.assertIn(SWITCH, record["improvements"]["used"])
            self.assertTrue(record.get("result"), "the run names no result board\n" + said)
            published = Board.load(out / record["result"])
            given = Board.load(board_file)
            carrier = published.fp("C1")
            self.assertEqual(carrier.pose, given.fp("C1").pose)                      # never moved
            self.assertNotIn("C1", [str(entry.get("ref") if isinstance(entry, dict) else entry) for entry in record["moved_parts"]])
            self.assertTrue(record["moved_parts"], "the run moved no part at all\n" + said)      # ... and others were placed
            found = published.outline_found()
            self.assertEqual((found["found"], found["carried_by"]), ("one", ["C1"]))
            self.assertAlmostEqual(published.outline.area, 1192.0, places=6)
            self.assertEqual(sorted(fp.ref for fp in published.footprints), sorted(fp.ref for fp in given.footprints))


if __name__ == "__main__":
    unittest.main()
