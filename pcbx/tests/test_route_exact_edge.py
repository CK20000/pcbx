"""Tests of the exact check's edge (BUILDER-B, task B-366; the repair behind the switch L-762): copper at the board's
edge is measured against the Edge.Cuts lines AS THE FILE HAS THEM - KiCad's own measure - not against the outline polygon,
whose corners `pcbx.geom.chain_loops` snaps to 0.01 mm.

    python -m unittest pcbx.tests.test_route_exact_edge            (PCBX_QUICK=1 leaves out the runs with KiCad)

The board: a rectangle of four Edge.Cuts lines, corner (10, 10), 20 mm high; its RIGHT edge stands at x = `right`, which
the tests put off the 0.01 mm lattice - 30.006 (the outline has it at 30.01: beside the line, AWAY from the copper) or
30.004 (the outline has it at 30.00: beside the line, TOWARDS the copper). A project file beside it sets the board's
copper-to-edge clearance to 0.3 mm. video_4layer, where it was found (2026-12-06): the edge at x = 173.609, the outline at
173.61, a +5V track 0.0090 mm from the line passed a clearance of 0.01 mm and KiCad refused the board for it.
"""
import json
import os
import shutil
import unittest
import uuid
from pathlib import Path
from unittest import mock

from pcbx import improve
from pcbx.board import Board
from pcbx.project import Project
from pcbx.route.exact import Exact

ROOT = Path(__file__).resolve().parents[2]
TMP = ROOT / "tmp" / "builder-b" / f"test_route_exact_edge_{uuid.uuid4().hex[:8]}"
QUICK = os.environ.get("PCBX_QUICK") == "1"
SWITCH = "L-762"
CLEARANCE = 0.3
WIDTH = 0.2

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
	)
	(setup (pad_to_mask_clearance 0))
	(net 0 "")
	(net 1 "S")
"""


def tearDownModule():
    shutil.rmtree(TMP, ignore_errors=True)


def edge(number: int, start, end) -> str:
    return (f'\t(gr_line (start {start[0]} {start[1]}) (end {end[0]} {end[1]}) (stroke (width 0.1) (type solid)) '
            f'(layer "Edge.Cuts") (uuid "00000000-0000-4000-8000-00000000e{number:03d}"))\n')


def board_with(right: float, tracks=(), name: str = "edge", left: float = 10, clearance: float = CLEARANCE,
               more: str = "", as_rect: bool = False) -> Path:
    """The rectangle with its right edge at x = `right` (and its left at `left`), four lines - or ONE gr_rect from
    (left, left) to (right, 30) with `as_rect`; `tracks`: the x of vertical tracks of net S laid on F.Cu; `more`:
    further items of the board file; `clearance`: the copper-to-edge clearance the project file asks."""
    text = HEAD
    corners = [(left, 10), (right, 10), (right, 30), (left, 30)]
    if as_rect:
        text += (f'\t(gr_rect (start {left} {left}) (end {right} 30) (stroke (width 0.1) (type solid)) (fill no) '
                 f'(layer "Edge.Cuts") (uuid "00000000-0000-4000-8000-00000000e100"))\n')
    else:
        for number in range(4):
            text += edge(number, corners[number], corners[(number + 1) % 4])
    text += more
    for number, x in enumerate(tracks):
        text += (f'\t(segment (start {x} 15) (end {x} 25) (width {WIDTH}) (layer "F.Cu") (net 1) '
                 f'(uuid "00000000-0000-4000-8000-00000000f{number:03d}"))\n')
    text += ")\n"
    folder = TMP / f"{name}_{uuid.uuid4().hex[:6]}"
    folder.mkdir(parents=True)
    path = folder / "edge.kicad_pcb"
    path.write_text(text, encoding="utf-8")
    project = {"board": {"design_settings": {"rules": {"min_copper_edge_clearance": clearance}}},
               "meta": {"filename": "edge.kicad_pro", "version": 1}}
    (folder / "edge.kicad_pro").write_text(json.dumps(project, indent=1), encoding="utf-8")
    return path


def centre_for(right: float, gap: float) -> float:
    """The x of a vertical track whose COPPER stands `gap` mm from the edge line at x = `right`."""
    return round(right - gap - WIDTH / 2.0, 6)


class switched:
    """PCBX_TRY for a piece of a test, and as it was afterwards."""

    def __init__(self, on: bool):
        self.on = on

    def __enter__(self):
        self.had = os.environ.get(improve.ENV_TRY)
        if self.on:
            os.environ[improve.ENV_TRY] = SWITCH
        else:
            os.environ.pop(improve.ENV_TRY, None)

    def __exit__(self, *_):
        if self.had is None:
            os.environ.pop(improve.ENV_TRY, None)
        else:
            os.environ[improve.ENV_TRY] = self.had


def asked(path: Path) -> list:
    """The switches the exact check asks about when it is built for this board (PCBX_TRY names L-762)."""
    seen = []
    real = improve.on

    def recording(change_id):
        seen.append(change_id)
        return real(change_id)

    with switched(True), mock.patch.object(improve, "on", recording):
        project = Project.open(path)
        Exact(project.board(), project.rules())
    return seen


def at_the_edge(path: Path, candidate: dict, on: bool) -> list:
    """The `copper_edge_clearance` problems the exact check names for one candidate, with the switch on or off."""
    with switched(on):
        project = Project.open(path)
        exact = Exact(project.board(), project.rules())
    return [problem for problem in exact.check([candidate]) if problem["type"] == "copper_edge_clearance"]


def named(path: Path, x: float, on: bool, kind: str = "track") -> list:
    """The same for a vertical track (or a via) of net S at x."""
    if kind == "via":
        candidate = {"kind": "via", "net": "S", "at": (x, 20.0), "size": WIDTH, "drill": 0.1, "layers": ("F.Cu", "B.Cu")}
    else:
        candidate = {"kind": "track", "net": "S", "layer": "F.Cu", "start": (x, 15.0), "end": (x, 25.0), "width": WIDTH}
    return at_the_edge(path, candidate, on)


class TheRulesOfTheBoard(unittest.TestCase):
    def test_the_board_asks_the_clearance_the_tests_count_with(self):
        rules = Project.open(board_with(30.006)).rules()
        self.assertAlmostEqual(float(rules.board["edge_clearance"]), CLEARANCE, places=9)

    def test_the_outline_has_the_corner_on_its_lattice_and_the_file_has_it_where_it_is(self):
        board = Board.load(board_with(30.006))
        self.assertAlmostEqual(board.outline.bounds[2], 30.01, places=9)
        self.assertAlmostEqual(max(x for line in board.edge_lines for x, _y in line), 30.006, places=9)


class CopperAtTheEdge(unittest.TestCase):
    """The line stands beside the outline's edge by 0.004 mm; copper 0.002 mm inside or outside the clearance."""

    def test_copper_nearer_the_line_than_the_clearance_is_named(self):
        path = board_with(30.006)                                  # the outline: 30.01 - 0.004 mm farther than the line
        x = centre_for(30.006, CLEARANCE - 0.002)
        problems = named(path, x, on=True)
        self.assertEqual(len(problems), 1)
        self.assertAlmostEqual(problems[0]["value"], CLEARANCE - 0.002, places=5)
        self.assertAlmostEqual(problems[0]["limit"], CLEARANCE, places=9)

    def test_copper_the_clearance_from_the_line_is_not_named(self):
        path = board_with(30.006)
        self.assertEqual(named(path, centre_for(30.006, CLEARANCE), on=True), [])
        self.assertEqual(named(path, centre_for(30.006, CLEARANCE + 0.002), on=True), [])

    def test_copper_kicad_takes_is_not_refused_where_the_outline_lies_nearer(self):
        path = board_with(30.004)                                  # the outline: 30.00 - 0.004 mm nearer than the line
        self.assertEqual(named(path, centre_for(30.004, CLEARANCE + 0.002), on=True), [])
        self.assertEqual(len(named(path, centre_for(30.004, CLEARANCE - 0.002), on=True)), 1)

    def test_a_via_is_measured_the_same_way(self):
        path = board_with(30.006)
        self.assertEqual(len(named(path, centre_for(30.006, CLEARANCE - 0.002), on=True, kind="via")), 1)
        self.assertEqual(named(path, centre_for(30.006, CLEARANCE + 0.002), on=True, kind="via"), [])

    def test_with_the_switch_off_the_outline_is_the_measure_as_it_was(self):
        self.assertEqual(named(board_with(30.006), centre_for(30.006, CLEARANCE - 0.002), on=False), [])      # passed: the finding
        self.assertEqual(len(named(board_with(30.004), centre_for(30.004, CLEARANCE + 0.002), on=False)), 1)  # refused: too strict

    def test_the_other_edges_are_measured_as_before(self):
        path = board_with(30.006)
        for on in (False, True):
            with switched(on):
                project = Project.open(path)
                exact = Exact(project.board(), project.rules())
            near = {"kind": "track", "net": "S", "layer": "F.Cu", "start": (10.0 + CLEARANCE + WIDTH / 2.0 - 0.002, 15.0),
                    "end": (10.0 + CLEARANCE + WIDTH / 2.0 - 0.002, 25.0), "width": WIDTH}
            clear = dict(near, start=(10.0 + CLEARANCE + WIDTH / 2.0 + 0.002, 15.0), end=(10.0 + CLEARANCE + WIDTH / 2.0 + 0.002, 25.0))
            self.assertEqual([problem["type"] for problem in exact.check([near])], ["copper_edge_clearance"], on)
            self.assertEqual(exact.check([clear]), [], on)


class TheTasksOwnWords(unittest.TestCase):
    """Accept (2) of B-366: an edge line at x.xx4 and a track 0.006 mm beside it - video_4layer's case in small. The
    board asks 0.01 mm; its LEFT edge stands at 10.004, which the outline has at 10.00: away from the copper."""

    def test_a_track_six_micrometres_from_the_line_is_named(self):
        path = board_with(30, left=10.004, clearance=0.01)
        x = round(10.004 + 0.006 + WIDTH / 2.0, 6)                 # copper 0.006 mm from the line, 0.010 from the outline
        problems = named(path, x, on=True)
        self.assertEqual(len(problems), 1)
        self.assertAlmostEqual(problems[0]["value"], 0.006, places=5)
        self.assertAlmostEqual(problems[0]["limit"], 0.01, places=9)

    def test_as_it_was_it_passes_by_four_micrometres_that_are_not_there(self):
        path = board_with(30, left=10.004, clearance=0.01)
        self.assertEqual(named(path, round(10.004 + 0.006 + WIDTH / 2.0, 6), on=False), [])

    def test_a_track_the_clearance_from_the_line_is_taken(self):
        path = board_with(30, left=10.004, clearance=0.01)
        self.assertEqual(named(path, round(10.004 + 0.010 + WIDTH / 2.0, 6), on=True), [])


class TheLinesTheOutlineIsMadeOf(unittest.TestCase):
    def test_a_rectangle_drawn_as_one_item_is_measured_at_its_own_side(self):
        # ONE gr_rect from (10.004, 10.004) to (30, 30). Its points begin and end at the corner (30, 10.004), which the
        # outline has at (30, 10.00): the outline's lower side leans from (10.004, 10.004) to (30, 10.00) - at x = 24 it
        # stands at y = 10.0012, 0.0028 mm beside the drawn side
        path = board_with(30, left=10.004, as_rect=True)

        def along(y: float) -> dict:
            return {"kind": "track", "net": "S", "layer": "F.Cu", "start": (24.0, y), "end": (28.0, y), "width": WIDTH}

        near = along(round(10.004 + CLEARANCE - 0.001 + WIDTH / 2.0, 6))   # copper 0.299 mm from the drawn side
        self.assertEqual(at_the_edge(path, near, on=False), [])            # ... and 0.3018 from the outline's
        problems = at_the_edge(path, near, on=True)
        self.assertEqual(len(problems), 1)
        self.assertAlmostEqual(problems[0]["value"], CLEARANCE - 0.001, places=5)
        self.assertEqual(at_the_edge(path, along(round(10.004 + CLEARANCE + 0.001 + WIDTH / 2.0, 6)), on=True), [])

    def test_a_line_that_closes_no_loop_is_left_out_as_it_was(self):
        # a loose Edge.Cuts line inside the board, its end points off the lattice: the outline is not made of it
        loose = edge(200, (19.996, 15.004), (19.996, 25.004))
        path = board_with(30, more=loose)
        self.assertNotIn(SWITCH, asked(path))
        for on in (False, True):
            self.assertEqual(named(path, 20.2, on=on), [], on)     # 0.104 mm beside the loose line: not the board's edge


class WhichBoardsAskTheSwitch(unittest.TestCase):
    def test_a_board_whose_lines_end_on_the_lattice_does_not_ask_it(self):
        self.assertNotIn(SWITCH, asked(board_with(30.0)))
        self.assertNotIn(SWITCH, asked(board_with(30.01)))

    def test_a_board_with_an_end_point_off_the_lattice_asks_it(self):
        self.assertIn(SWITCH, asked(board_with(30.006)))

    def test_on_the_lattice_the_answers_are_the_same_on_and_off(self):
        path = board_with(30.0)
        for gap, count in ((CLEARANCE - 0.002, 1), (CLEARANCE + 0.002, 0)):
            x = centre_for(30.0, gap)
            self.assertEqual(len(named(path, x, on=False)), count)
            self.assertEqual(len(named(path, x, on=True)), count)


@unittest.skipIf(QUICK, "slow: KiCad checks six small boards")
class KiCadMeasuresToTheLine(unittest.TestCase):
    """KiCad's own check of a board that HOLDS the track: it names what the repaired check names, and nothing else."""

    def kicad(self, path: Path) -> int:
        from pcbx.checker import drc as checker_drc
        result = checker_drc.run(path, parity=False, refill=False, work_dir=TMP / f"kicad_{uuid.uuid4().hex[:6]}")
        return int((result.get("errors_by_type") or {}).get("copper_edge_clearance", 0))

    def test_kicad_names_the_copper_the_repaired_check_names(self):
        for right, gap, wanted in ((30.006, CLEARANCE - 0.002, 1), (30.006, CLEARANCE + 0.002, 0),
                                   (30.004, CLEARANCE - 0.002, 1), (30.004, CLEARANCE + 0.002, 0)):
            x = centre_for(right, gap)
            self.assertEqual(self.kicad(board_with(right, tracks=[x], name="kicad")), wanted, (right, gap))
            self.assertEqual(len(named(board_with(right), x, on=True)), wanted, (right, gap))

    def test_kicad_names_the_track_of_the_tasks_own_words(self):
        for gap, wanted in ((0.006, 1), (0.012, 0)):
            x = round(10.004 + gap + WIDTH / 2.0, 6)
            board = board_with(30, tracks=[x], name="kicad", left=10.004, clearance=0.01)
            self.assertEqual(self.kicad(board), wanted, gap)
            self.assertEqual(len(named(board_with(30, left=10.004, clearance=0.01), x, on=True)), wanted, gap)


if __name__ == "__main__":
    unittest.main()
