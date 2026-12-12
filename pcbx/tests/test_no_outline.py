"""
B-372 - no board outline: `pcbx place` and `pcbx all` stop with the owner's sentence instead of placing (the owner's
order of 2026-12-06 11:16, D-427; swarm/INTERFACES.md 3).

  * pcbx.geom.read_outline decides "one closed outline" with the loops of geom.chain_loops: the four inputs of the
    task (no item on Edge.Cuts, a gap above the chaining lattice, two closed loops beside each other, no area) and
    what stays an outline (cut-outs inside it, a gap below the lattice, a loose line beside it);
  * Board.outline_found() reads the same from a board file - the board's OWN drawings first: a part's cut-out drawn
    in its footprint moves with the part and is no second outline, wherever the part lies;
  * `pcbx place` and `pcbx all` on the fixture place_small with its outline taken off / opened / doubled / flattened:
    exit code 5, the sentence as the first line printed and in log.txt, report.md and run.json (key `no_outline`),
    no part moved, no result board, the input untouched - and the placement's first step is never reached; what
    fails while that record is written ends as a bug does (exit code 4), not with a traceback out of the command;
  * a board with one closed outline goes on to the placement's first step as before - and so does a board with a
    SECOND closed loop beside its outline (task B-376): it is said in one line of log.txt and report.md, the largest
    loop is the board as it always was, and there is no stop;
  * `pcbx route` and `pcbx rules` are not asked: the outline is asked for in ONE place of the package.

Needs KiCad (pcbx.kicad.find, asked by every run's start); no KiCad job is started and nothing is placed.
"""
import hashlib
import inspect
import io
import json
import math
import re
import shutil
import unittest
import uuid
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

import pcbx
from pcbx import cli, geom, kicad, run as run_module
from pcbx.board import Board
from pcbx.place import run as place_run
from pcbx.project import Project

PACKAGE = Path(pcbx.__file__).resolve().parent                      # the engine under test: its fixtures, its scratch
FIXTURE = PACKAGE / "tests" / "fixtures" / "c" / "place_small.kicad_pcb"     # ONE drawing on Edge.Cuts: a gr_rect of 40 x 30 mm
TMP = PACKAGE.parent / "tmp" / "builder"
SENTENCE = "draw a closed board outline on Edge.Cuts first"         # the owner's, word for word - never read from the code here
NAMESPACE = uuid.UUID("b3720000-0000-4000-8000-000000000372")


def sha(path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


# ----------------------------------------------------------------------------------- lines, as the reader hands them on
def sides(x0, y0, x1, y1):
    """A rectangle as four lines, end to end (four gr_line)."""
    return [[(x0, y0), (x1, y0)], [(x1, y0), (x1, y1)], [(x1, y1), (x0, y1)], [(x0, y1), (x0, y0)]]


def ring(x0, y0, x1, y1):
    """A rectangle as ONE line that closes on itself (what the reader makes of a gr_rect)."""
    return [[(x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0)]]


def round_ring(cx, cy, radius, steps=24):
    points = [(cx + radius * math.cos(2 * math.pi * i / steps), cy + radius * math.sin(2 * math.pi * i / steps)) for i in range(steps)]
    return [points + [points[0]]]


def board_of(lines):
    """pcbx's own reading of the board's shape (what `Board.outline` returns): None where nothing closes."""
    return geom.outline_from(geom.chain_loops(lines))


# ----------------------------------------------------------------------------------- board files
def gr_line(x1, y1, x2, y2, n) -> str:
    return (f"\t(gr_line\n\t\t(start {x1} {y1})\n\t\t(end {x2} {y2})\n\t\t(stroke\n\t\t\t(width 0.1)\n\t\t\t(type solid)\n\t\t)\n"
            f"\t\t(layer \"Edge.Cuts\")\n\t\t(uuid \"{uuid.uuid5(NAMESPACE, f'line {n}')}\")\n\t)\n")


def gr_rect(x1, y1, x2, y2, n) -> str:
    return (f"\t(gr_rect\n\t\t(start {x1} {y1})\n\t\t(end {x2} {y2})\n\t\t(stroke\n\t\t\t(width 0.1)\n\t\t\t(type solid)\n\t\t)\n"
            f"\t\t(fill no)\n\t\t(layer \"Edge.Cuts\")\n\t\t(uuid \"{uuid.uuid5(NAMESPACE, f'rect {n}')}\")\n\t)\n")


# The four inputs of the task, as what stands on Edge.Cuts in place of the fixture's rectangle; the key is what pcbx finds.
INPUTS = {
    "no_item": "",
    "not_closed": (gr_line(100, 100, 140, 100, 1) + gr_line(140, 100, 140, 130, 2) + gr_line(140, 130, 100, 130, 3)
                   + gr_line(100, 130, 100, 100.05, 4)),                          # 0.05 mm short of the first corner
    "several_loops": gr_rect(100, 100, 140, 130, 1) + gr_rect(150, 100, 160, 110, 2),
    "no_area": gr_rect(100, 100, 140, 100, 1),                                    # a rectangle of no height
}


# Where pcbx stops: no closed outline at all. Two loops beside each other are SAID and are no stop (task B-376) - the run
# goes on with the largest loop, as the engine has always read such a board.
STOPS = ("no_item", "not_closed", "no_area")
SAID_OF_TWO = "2 closed loops beside each other on Edge.Cuts - the largest is taken as the board, as before"


def fixture_with(folder: Path, edge: str) -> Path:
    """A copy of the fixture's project in `folder` whose ONE drawing on Edge.Cuts is replaced by `edge` (KiCad's text;
    "" takes it off). Every other byte of the board is the fixture's. -> the board file."""
    project = Project.open(FIXTURE).copy_to(folder)
    text = project.pcb_path.read_bytes().decode("utf-8")
    assert "\r" not in text and text.count('(layer "Edge.Cuts")') == 1, "the fixture is not as this test knows it"
    marker = text.index('(layer "Edge.Cuts")')
    start = text.rindex("\n\t(gr_rect\n", 0, marker) + 1
    end = text.index("\n\t)\n", marker) + len("\n\t)\n")
    project.pcb_path.write_bytes((text[:start] + edge + text[end:]).encode("utf-8"))
    return project.pcb_path


def fp_rect(x1, y1, x2, y2, n) -> str:
    """A rectangle on Edge.Cuts drawn in a footprint, in the footprint's own frame."""
    return (f"\t\t(fp_rect\n\t\t\t(start {x1} {y1})\n\t\t\t(end {x2} {y2})\n\t\t\t(stroke\n\t\t\t\t(width 0.1)\n\t\t\t\t(type solid)\n\t\t\t)\n"
            f"\t\t\t(fill no)\n\t\t\t(layer \"Edge.Cuts\")\n\t\t\t(uuid \"{uuid.uuid5(NAMESPACE, f'fp rect {n}')}\")\n\t\t)\n")


def fp_line(x1, y1, x2, y2, n) -> str:
    return (f"\t\t(fp_line\n\t\t\t(start {x1} {y1})\n\t\t\t(end {x2} {y2})\n\t\t\t(stroke\n\t\t\t\t(width 0.1)\n\t\t\t\t(type solid)\n\t\t\t)\n"
            f"\t\t\t(layer \"Edge.Cuts\")\n\t\t\t(uuid \"{uuid.uuid5(NAMESPACE, f'fp line {n}')}\")\n\t\t)\n")


PARKED = "\t\t(at 150 105)\n"            # the one part of the fixture that lies BESIDE the board (the outline ends at x = 140)


def with_a_part_s_drawing(board_file: Path, drawing: str) -> Path:
    """`drawing` (fp_* items) put into the footprint of the fixture that lies beside the board, at (150, 105)."""
    text = board_file.read_bytes().decode("utf-8")
    assert text.count(PARKED) == 1, "the fixture is not as this test knows it"
    board_file.write_bytes(text.replace(PARKED, PARKED + drawing).encode("utf-8"))
    return board_file


def stage_does_nothing(run) -> None:
    """A stand-in stage for `route` and `rules`: the frame of the command line alone."""


class Reached(Exception):
    """The placement's first step, standing in."""


class TmpCase(unittest.TestCase):
    def setUp(self):
        self.tmp = TMP / f"test_no_outline_{uuid.uuid4().hex[:8]}"
        self.tmp.mkdir(parents=True)
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def call(self, argv):
        """python -m pcbx ... -> (exit code, stdout, stderr)."""
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            try:
                code = cli.main([str(a) for a in argv])
            except SystemExit as leave:
                code = leave.code
        return code, out.getvalue(), err.getvalue()


# =================================================================================== the deciding function
class ReadOutline(unittest.TestCase):
    def test_no_item_on_edge_cuts(self):
        found = geom.read_outline([])
        self.assertEqual(found, {"found": "no_item", "detail": "there is no item on Edge.Cuts", "items": 0, "loops": 0})
        self.assertIsNone(board_of([]))

    def test_one_closed_outline_of_four_lines_or_of_one_ring(self):
        for lines in (sides(100, 100, 140, 130), ring(100, 100, 140, 130)):
            found = geom.read_outline(lines)
            self.assertEqual((found["found"], found["loops"], found["items"]), ("one", 1, len(lines)), found)
            self.assertIn("40.000 x 30.000 mm", found["detail"])
            self.assertNotIn("gap_mm", found)
            self.assertAlmostEqual(board_of(lines).area, 1200.0, places=6)

    def test_loops_inside_the_outline_are_its_cut_outs_not_a_second_outline(self):
        lines = ring(100, 100, 140, 130) + ring(105, 105, 110, 110) + round_ring(125, 115, 3.0)
        found = geom.read_outline(lines)
        self.assertEqual((found["found"], found["loops"], found["items"]), ("one", 1, 3), found)
        self.assertIn("2 closed loops inside it", found["detail"])
        board = board_of(lines)
        self.assertEqual(len(board.interiors), 2)                                # ... as pcbx reads the board today
        self.assertLess(board.area, 1200.0 - 25.0 - 27.0)

    def test_a_gap_above_the_lattice_is_named_with_its_place_in_mm(self):
        lines = sides(100, 100, 140, 130)
        lines[3] = [(100, 130), (100, 100.05)]                                   # 0.05 mm short of the first corner
        found = geom.read_outline(lines)
        self.assertEqual((found["found"], found["loops"], found["items"]), ("not_closed", 0, 4), found)
        gap = found["gap_mm"]
        self.assertEqual(sorted([gap["from"], gap["to"]]), [[100.0, 100.0], [100.0, 100.05]])
        self.assertAlmostEqual(gap["length"], 0.05, places=6)
        self.assertIn("(100.0000, 100.0500)", found["detail"])
        self.assertIn("(100.0000, 100.0000)", found["detail"])
        self.assertIn("a gap of 0.0500 mm", found["detail"])
        self.assertIsNone(board_of(lines))                                       # pcbx's own reading has no board there
        json.dumps(found)                                                        # ... and it goes into run.json as it is

    def test_a_gap_below_the_lattice_closes_as_chain_loops_reads_it(self):
        lines = sides(100, 100, 140, 130)
        lines[3] = [(100, 130), (100, 100.004)]                                  # the same point of the 0.01 mm lattice
        self.assertEqual(geom.read_outline(lines)["found"], "one")
        self.assertIsNotNone(board_of(lines))

    def test_three_sides_the_gap_is_the_missing_side(self):
        found = geom.read_outline(sides(100, 100, 140, 130)[:3])
        self.assertEqual(found["found"], "not_closed")
        self.assertEqual(sorted([found["gap_mm"]["from"], found["gap_mm"]["to"]]), [[100.0, 100.0], [100.0, 130.0]])
        self.assertAlmostEqual(found["gap_mm"]["length"], 30.0, places=6)

    def test_one_line_alone_is_open_from_end_to_end(self):
        found = geom.read_outline([[(100, 100), (125, 100)]])
        self.assertEqual((found["found"], found["items"]), ("not_closed", 1))
        self.assertAlmostEqual(found["gap_mm"]["length"], 25.0, places=6)

    def test_the_gap_named_is_between_two_lines_not_the_two_ends_of_a_loose_one(self):
        lines = sides(100, 100, 140, 130)
        lines[3] = [(100, 130), (100, 101.0)]                                    # a gap of 1 mm in the outline ...
        lines.append([(300, 300), (300.3, 300)])                                 # ... and a loose stub of 0.3 mm far away
        found = geom.read_outline(lines)
        self.assertEqual(found["found"], "not_closed")
        self.assertAlmostEqual(found["gap_mm"]["length"], 1.0, places=6)
        self.assertEqual(sorted([found["gap_mm"]["from"], found["gap_mm"]["to"]]), [[100.0, 100.0], [100.0, 101.0]])
        self.assertIn("4 ends are open", found["detail"])

    def test_two_closed_loops_beside_each_other(self):
        lines = ring(100, 100, 140, 130) + ring(150, 100, 160, 110)
        found = geom.read_outline(lines)
        self.assertEqual((found["found"], found["loops"], found["items"]), ("several_loops", 2, 2), found)
        self.assertNotIn("gap_mm", found)
        self.assertIn("40.000 x 30.000 mm at (100.000, 100.000)", found["detail"])
        self.assertIn("10.000 x 10.000 mm at (150.000, 100.000)", found["detail"])
        self.assertAlmostEqual(board_of(lines).area, 1200.0, places=6)           # today: the larger is the board, the other is dropped

    def test_a_loop_cut_in_two_by_a_line_is_two_loops(self):
        lines = sides(100, 100, 140, 130) + [[(125, 100), (125, 130)]]
        found = geom.read_outline(lines)
        self.assertEqual((found["found"], found["loops"]), ("several_loops", 2), found)
        self.assertAlmostEqual(board_of(lines).area, 750.0, places=6)            # today: the larger half alone is the board

    def test_what_closes_and_holds_no_area(self):
        cases = {
            "a rectangle of no height": [[(140.0, 100.0), (140.0, 100.0), (100.0, 100.0), (100.0, 100.0), (140.0, 100.0)]],
            "a rectangle of no size": [[(103.0, 103.0)] * 5],
            "a circle of no radius: the reader hands on a line of no point": [[]],
            "a line and the same line back": [[(100, 100), (140, 100)], [(140, 100), (100, 100)]],
        }
        for name, lines in cases.items():
            with self.subTest(name):
                found = geom.read_outline(lines)
                self.assertEqual((found["found"], found["loops"], found["items"]), ("no_area", 0, len(lines)), found)
                self.assertNotIn("gap_mm", found)
                self.assertIn("holds no area", found["detail"])
                self.assertIsNone(board_of(lines))

    def test_a_loose_line_beside_one_closed_outline_is_no_refusal(self):
        lines = ring(100, 100, 140, 130) + [[(160, 100), (160, 110)]]
        found = geom.read_outline(lines)
        self.assertEqual((found["found"], found["loops"], found["items"]), ("one", 1, 2), found)
        self.assertAlmostEqual(board_of(lines).area, 1200.0, places=6)


# =================================================================================== the board file
class TheBoardFile(TmpCase):
    def test_the_fixture_has_one_closed_outline_and_need_outline_is_silent(self):
        board = Board.load(FIXTURE)
        found = board.outline_found()
        self.assertEqual((found["found"], found["loops"], found["items"]), ("one", 1, 1), found)
        self.assertIn("40.000 x 30.000 mm", found["detail"])
        self.assertIsNone(run_module.need_outline(board))
        self.assertAlmostEqual(board.outline.area, 1200.0, places=6)

    def test_the_four_inputs_read_from_a_file(self):
        for name, edge in INPUTS.items():
            with self.subTest(name):
                board = Board.load(fixture_with(self.tmp / name, edge))
                found = board.outline_found()
                self.assertEqual(found["found"], name, found)
                self.assertEqual("gap_mm" in found, name == "not_closed")
                if name == "several_loops":
                    self.assertAlmostEqual(board.outline.area, 1200.0, places=6)      # today: the larger, the other dropped
                else:
                    self.assertIsNone(board.outline)
                if name not in STOPS:
                    self.assertIsNone(run_module.need_outline(board))                 # named, and no stop (a board of no run: nothing said)
                    continue
                with self.assertRaises(run_module.NoOutline) as stopped:
                    run_module.need_outline(board)
                self.assertEqual(stopped.exception.found, found)
                self.assertTrue(str(stopped.exception).startswith(SENTENCE))

    def test_the_gap_of_the_file_is_where_the_file_has_it(self):
        found = Board.load(fixture_with(self.tmp / "gap", INPUTS["not_closed"])).outline_found()
        self.assertEqual(sorted([found["gap_mm"]["from"], found["gap_mm"]["to"]]), [[100.0, 100.0], [100.0, 100.05]])
        self.assertAlmostEqual(found["gap_mm"]["length"], 0.05, places=6)
        self.assertEqual(found["items"], 4)


class WhatFootprintsDrawOnEdgeCuts(TmpCase):
    """A part's own cut-out moves with its part: the board's OWN drawings on Edge.Cuts are asked first."""

    def test_a_part_s_cut_out_beside_the_board_is_no_second_outline(self):
        board_file = with_a_part_s_drawing(fixture_with(self.tmp / "beside", gr_rect(100, 100, 140, 130, 1)), fp_rect(-1, -0.5, 1, 0.5, 1))
        board = Board.load(board_file)
        found = board.outline_found()
        self.assertEqual((found["found"], found["loops"], found["items"]), ("one", 1, 1), found)
        self.assertIn("40.000 x 30.000 mm", found["detail"])
        self.assertIn("1 drawing of footprints on Edge.Cuts moves with its part and is not asked", found["detail"])
        self.assertIsNone(run_module.need_outline(board))
        self.assertEqual(len(board.part_edge_lines), 1)
        self.assertEqual(geom.read_outline(board.edge_lines)["found"], "several_loops")      # ... which all the lines alone would be
        self.assertAlmostEqual(board.outline.area, 1200.0, places=6)                         # pcbx's own reading: the board's loop

    def test_the_board_s_own_open_outline_is_named_whatever_a_part_draws(self):
        board_file = with_a_part_s_drawing(fixture_with(self.tmp / "open", INPUTS["not_closed"]), fp_rect(-1, -0.5, 1, 0.5, 1))
        found = Board.load(board_file).outline_found()
        self.assertEqual((found["found"], found["items"]), ("not_closed", 4), found)          # not "one" for the part's loop
        self.assertEqual(sorted([found["gap_mm"]["from"], found["gap_mm"]["to"]]), [[100.0, 100.0], [100.0, 100.05]])

    def test_where_the_board_draws_nothing_a_part_s_loose_line_is_no_item(self):
        board_file = with_a_part_s_drawing(fixture_with(self.tmp / "loose", INPUTS["no_item"]), fp_line(-1, 0, 1, 0, 1))
        board = Board.load(board_file)
        found = board.outline_found()
        self.assertEqual(found, {"found": "no_item", "items": 0, "loops": 0,
                                 "detail": "there is no item of the board itself on Edge.Cuts; 1 drawing of footprints on Edge.Cuts "
                                           "closes no loop"})
        self.assertIsNone(board.outline)
        with self.assertRaises(run_module.NoOutline):
            run_module.need_outline(board)

    def test_where_the_board_draws_nothing_a_footprint_s_loop_is_read_as_today(self):
        """A footprint that carries the outline (a template): its loop is the board's, as `Board.outline` reads it."""
        board_file = with_a_part_s_drawing(fixture_with(self.tmp / "carried", INPUTS["no_item"]), fp_rect(-30, -20, 30, 20, 1))
        board = Board.load(board_file)
        found = board.outline_found()
        self.assertEqual((found["found"], found["loops"], found["items"]), ("one", 1, 1), found)
        self.assertIn("60.000 x 40.000 mm", found["detail"])
        self.assertIn("drawn in footprints - the board itself has no item on Edge.Cuts", found["detail"])
        self.assertAlmostEqual(board.outline.area, 2400.0, places=6)
        two = with_a_part_s_drawing(fixture_with(self.tmp / "carried_two", INPUTS["no_item"]),
                                    fp_rect(-30, -20, 30, 20, 1) + fp_rect(40, -5, 50, 5, 2))
        self.assertEqual(Board.load(two).outline_found()["found"], "several_loops")


# =================================================================================== the commands
class TheCommandsStop(TmpCase):
    def test_the_exit_code_is_its_own_and_the_sentence_is_the_owner_s(self):
        self.assertEqual(run_module.NO_OUTLINE_SENTENCE, SENTENCE)
        self.assertEqual(run_module.EXIT_NO_OUTLINE, 5)
        others = (run_module.EXIT_OK, run_module.EXIT_OPEN, run_module.EXIT_INPUT, run_module.EXIT_REFUSED, run_module.EXIT_BUG)
        self.assertNotIn(run_module.EXIT_NO_OUTLINE, others)
        self.assertEqual(sorted(run_module.EXIT_MEANING), [0, 1, 2, 3, 4, 5])

    def test_place_and_all_stop_before_the_first_step_on_each_of_the_four_inputs(self):
        for command in ("place", "all"):
            for name in STOPS:
                edge = INPUTS[name]
                with self.subTest(command=command, found=name):
                    board_file = fixture_with(self.tmp / f"{command}_{name}" / "project", edge)
                    before = {path.name: sha(path) for path in board_file.parent.iterdir() if path.is_file()}
                    out = self.tmp / f"{command}_{name}" / "out"
                    first_step = AssertionError("the placement's first step was reached")
                    with mock.patch.object(place_run.classify_module, "user_file", side_effect=first_step), \
                            mock.patch.object(place_run.classify_module, "classify_nets", side_effect=first_step):
                        code, stdout, stderr = self.call([command, board_file.with_suffix(".kicad_pro"), "--out", out, "--no-images"])
                    self.assertEqual(code, 5, stderr)
                    printed = stderr.splitlines()
                    self.assertEqual(printed[0], SENTENCE)                       # the FIRST line printed, word for word
                    self.assertEqual(len(printed), 2, stderr)
                    if cli.json_on():                                            # task C-604: the ONE JSON document, alone
                        self.assertEqual((json.loads(stdout)["exit_code"], stdout.count("\n")), (5, 1))
                    else:
                        self.assertEqual(stdout, "")
                    self.assertNotIn("Traceback", stderr)

                    run = json.loads((out / "run.json").read_text(encoding="utf-8"))
                    said = run["no_outline"]
                    self.assertEqual((run["exit_code"], run["command"], run["result"]), (5, command, None))
                    self.assertEqual((said["message"], said["found"]), (SENTENCE, name))
                    self.assertEqual("gap_mm" in said, name == "not_closed")
                    self.assertEqual(sorted(set(said) - {"gap_mm"}), ["detail", "found", "items", "loops", "message"])
                    self.assertIn(said["detail"], printed[1])                    # the second line: what was found
                    self.assertTrue(printed[1].startswith(f"pcbx {command}: "), printed[1])
                    self.assertEqual(run["moved_parts"], [])
                    self.assertEqual(run["new_items"], {"tracks": [], "vias": [], "zones": []})
                    self.assertIs(run["input_unchanged"], True)
                    self.assertIn(SENTENCE, run["error"])

                    log = (out / "log.txt").read_text(encoding="utf-8")
                    report = (out / "report.md").read_text(encoding="utf-8")
                    self.assertTrue(any(line.endswith("  " + SENTENCE) for line in log.splitlines()), log)
                    self.assertIn(SENTENCE, report.splitlines())                 # a line of its own, word for word
                    self.assertIn(said["detail"], log)
                    self.assertIn(said["detail"], report)
                    self.assertIn("exit code 5", log)

                    # nothing of a result: the run's own record (with the marker every run folder has) and the working copy
                    # as it was copied
                    self.assertEqual(sorted(path.name for path in out.iterdir()),
                                     sorted([kicad.RUN_MARKER, "log.txt", "report.md", "run.json", "work"]))
                    self.assertEqual(run["files"], ["report.md"])
                    self.assertEqual(sha(out / "work" / board_file.name), before[board_file.name])      # no part was moved
                    self.assertFalse((out / "work" / "pcbx_out").exists())                               # no stage has worked there
                    self.assertEqual({path.name: sha(path) for path in board_file.parent.iterdir() if path.is_file()}, before)

    def test_two_loops_beside_each_other_go_on_to_the_first_step(self):
        for command in ("place", "all"):
            with self.subTest(command):
                board_file = fixture_with(self.tmp / f"two_{command}" / "project", INPUTS["several_loops"])
                out = self.tmp / f"two_{command}" / "out"
                with mock.patch.object(place_run.classify_module, "classify_nets", side_effect=Reached("the first step")):
                    result = cli.run_command(command, board_file, out=out, options={"images": False})
                self.assertEqual(result.exit_code, 4)                            # the stand-in's own end, not the outline's
                self.assertEqual(result.run["error"], "Reached: the first step")
                self.assertNotIn("no_outline", result.run)
                log = (out / "log.txt").read_text(encoding="utf-8")
                self.assertEqual(log.count(SAID_OF_TWO), 1, log)                 # ... said, in one line
                self.assertNotIn(SENTENCE, log)

    def test_two_loops_beside_each_other_are_said_once_in_the_log_and_in_the_report(self):
        """The frame alone: the run is started, the outline is asked for as pcbx.place.run._stage asks, and the run
        ends with nothing put forward - its log.txt and its report.md have the line once."""
        board_file = fixture_with(self.tmp / "said" / "project", INPUTS["several_loops"])
        run = run_module.Run.start("place", board_file, out=self.tmp / "said" / "out", options={"images": False}, images=False)
        self.assertIsNone(run_module.need_outline(run.work.board()))
        result = run.finish()
        log = (result.out / "log.txt").read_text(encoding="utf-8")
        report = (result.out / "report.md").read_text(encoding="utf-8")
        self.assertEqual(log.count(SAID_OF_TWO), 1, log)
        self.assertEqual(report.count(SAID_OF_TWO), 1, report)
        sizes = "(40.000 x 30.000 mm at (100.000, 100.000), 10.000 x 10.000 mm at (150.000, 100.000))"
        self.assertIn(SAID_OF_TWO + " " + sizes, log)
        self.assertIn(SAID_OF_TWO + " " + sizes + ".", report.splitlines())
        self.assertNotIn(SENTENCE, log + report)
        self.assertNotIn("no_outline", result.run)
        self.assertEqual(result.exit_code, 0)

    def test_from_python_the_result_says_it_and_nothing_is_raised(self):
        board_file = fixture_with(self.tmp / "python" / "project", INPUTS["no_item"])
        first_step = AssertionError("the placement's first step was reached")
        patched = mock.patch.object(place_run.classify_module, "classify_nets", side_effect=first_step)
        patched.start()
        self.addCleanup(patched.stop)
        result = cli.run_command("place", board_file, out=self.tmp / "python" / "out", options={"images": False})
        self.assertEqual(result.exit_code, 5)
        self.assertEqual(result.run["no_outline"], {"message": SENTENCE, "found": "no_item", "detail": "there is no item on Edge.Cuts",
                                                    "items": 0, "loops": 0})
        self.assertEqual(json.loads((result.out / "run.json").read_text(encoding="utf-8"))["no_outline"], result.run["no_outline"])
        again = place_run.place(board_file, options={"out": self.tmp / "python" / "out_all", "all": True, "images": False})
        self.assertEqual((again.exit_code, again.run["command"], again.run["no_outline"]["found"]), (5, "all", "no_item"))

    def test_what_fails_while_the_record_is_written_is_a_bug_like_any_other(self):
        """The input's files are compared once more before the record is written (HR-OUT-01): where they changed
        meanwhile the run ends as every such run does - exit code 4, error.txt -, never with a traceback out of
        the command and never as this stop."""
        board_file = fixture_with(self.tmp / "changed" / "project", INPUTS["no_item"])
        first_step = AssertionError("the placement's first step was reached")
        changed = run_module.RunError("input files changed during the run (HR-OUT-01): place_small.kicad_pcb")
        with mock.patch.object(place_run.classify_module, "classify_nets", side_effect=first_step), \
                mock.patch.object(run_module.Run, "_check_input_unchanged", side_effect=changed):
            code, stdout, stderr = self.call(["place", board_file, "--out", self.tmp / "changed" / "out", "--no-images"])
        self.assertEqual(code, 4, stderr)
        self.assertIn("input files changed during the run", stderr)
        self.assertNotEqual(stderr.splitlines()[0], SENTENCE)
        run = json.loads((self.tmp / "changed" / "out" / "run.json").read_text(encoding="utf-8"))
        self.assertEqual(run["exit_code"], 4)
        self.assertNotIn("no_outline", run)
        self.assertTrue((self.tmp / "changed" / "out" / "error.txt").is_file())


class ABoardWithOneOutlineGoesOn(TmpCase):
    def test_the_placement_s_first_step_is_reached_as_before(self):
        project = Project.open(FIXTURE).copy_to(self.tmp / "one" / "project")
        out = self.tmp / "one" / "out"
        with mock.patch.object(place_run.classify_module, "classify_nets", side_effect=Reached("the first step")):
            result = cli.run_command("place", project.pcb_path, out=out, options={"images": False})
        self.assertEqual(result.exit_code, 4)                                    # the stand-in's own end, not the outline's
        self.assertEqual(result.run["error"], "Reached: the first step")
        self.assertNotIn("no_outline", result.run)
        self.assertNotIn(SENTENCE, (out / "log.txt").read_text(encoding="utf-8"))
        self.assertNotIn("closed loops beside each other", (out / "log.txt").read_text(encoding="utf-8"))
        self.assertFalse((out / "report.md").exists())


class OnePlaceAndNoOtherCommand(TmpCase):
    def test_the_outline_is_asked_for_in_one_place_of_the_package(self):
        calls = []
        for path in sorted(PACKAGE.rglob("*.py")):
            inside = path.relative_to(PACKAGE).parts
            if inside[0] in ("tests", "ext", "_runs") or "__pycache__" in inside:
                continue
            for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
                if re.search(r"\bneed_outline\(", line) and not line.lstrip().startswith("def "):
                    calls.append(("/".join(inside), line.split("#")[0].strip()))
        # the commands that MOVE PARTS ask it, each before its first step and through the one function (pcbx.run:
        # nobody makes that check again): `pcbx place` and `pcbx all` (pcbx.place.run) - and, in v2, `pcbx area place`
        # / `area prove` (pcbx.area.cli, tasks A-102 and A-103) and `pcbx nudge open` (pcbx.nudge.cli, task A-501),
        # each with the exit code 5 `no_outline`. A fourth caller is a new command that moves parts: it is named here
        self.assertEqual(calls, [("area/cli.py", "need_outline(project.board())"),
                                 ("nudge/cli.py", "need_outline(project.board())"),
                                 ("place/run.py", "need_outline(project.board())")])
        first = [line.strip() for line in inspect.getsource(place_run._stage).splitlines()[:3]]
        self.assertEqual(first[1], "project = run.work")
        self.assertTrue(first[2].startswith("need_outline(project.board())"), first)       # before the stage's first step
        self.assertEqual({name: target for name, target in cli.STAGES.items() if target.startswith("pcbx.place.run:")},
                         {"place": "pcbx.place.run:command_place", "all": "pcbx.place.run:command_all"})

    def test_route_and_rules_are_not_asked_by_the_frame_of_the_command_line(self):
        board_file = fixture_with(self.tmp / "other" / "project", INPUTS["no_item"])
        for command in ("route", "rules"):
            with self.subTest(command):
                with mock.patch.dict(cli.STAGES, {command: f"{__name__}:stage_does_nothing"}):
                    result = cli.run_command(command, board_file, out=self.tmp / "other" / f"out_{command}", options={"images": False})
                self.assertEqual(result.exit_code, 0)
                self.assertNotIn("no_outline", result.run)
                self.assertNotIn(SENTENCE, (result.out / "log.txt").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
