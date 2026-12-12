"""
Tests of B-010 (FIX-2): the router has NO MEMORY RULE (switch V2-NO-MEMORY-BOUND; the owner's order "no memory rules at
all", swarm/DECISIONS.md D-004). What is measured:

  * THE CELL OF THE FIELDS (pcbx.route.grid.grid_step) - with the switch off v1's cell budget stands, to the number;
    with it the cell is 0.05 mm on every board that names no time, on every board of the proven size at any time, and
    above that size it is the TIME that decides: the cell is doubled only while the time for copper does not hold
    `grid.passes` plain passes of the search at that cell. Nothing in that decision reads how much memory there is.
  * THE NUMBERS OF THAT ESTIMATE are the registry's (`grid.search_s`, `grid.search_exponent`, `grid.passes`), each with
    its reason, and they stand within the factor their reason names of the measurement they come from
    (video_4layer at 0.05 mm: 302 connections in 392 s).
  * THE STAGE'S CLOCK (pcbx.route.run._Clock) - with the switch off a process above its limit lays no more copper; with
    it there is no limit: the working set is read for the report, whatever the process holds and whatever
    PCBX_MEMORY_LIMIT_MB says.
  * THE STAGE'S CELL (pcbx.route.run._cell) on a real project: the fine cell, the registry's numbers read through the
    run's context, and a coarser cell said in the log with the numbers that asked for it.

The whole run above a limit of 1 MB is pcbx.tests.test_route_run's (it holds for both states of the switch).
"""
from __future__ import annotations

import gc
import os
import shutil
import unittest
import uuid
from pathlib import Path
from unittest import mock

import shapely
import yaml

from pcbx import improve, params
from pcbx import run as run_module
from pcbx.project import Project
from pcbx.route import grid as grid_module
from pcbx.route import run as route_run
from pcbx.route import values as route_values          # noqa: F401 - declares grid.*
from pcbx.route.grid import CELL_LAYER_BUDGET, GRID_STEP_MM, cell_layers, connections_of, grid_step, pass_seconds
from pcbx.run import Run

ROOT = Path(__file__).resolve().parents[2]
TMP = ROOT / "tmp" / "builder" / f"test_no_memory_bound_{uuid.uuid4().hex[:8]}"
SWITCH = "V2-NO-MEMORY-BOUND"


def tearDownModule():
    shutil.rmtree(TMP, ignore_errors=True)


def state(on: bool) -> dict:
    """The environment in which the switch is ON or OFF, whatever the engine keeps and whatever the caller tries: the
    improvements file in force with the id put into `kept` or taken out of it, as a scratch file, and PCBX_TRY
    without it. Every other switch stays as it is."""
    in_force = improve._path()
    kept_now = (yaml.safe_load(in_force.read_text(encoding="utf-8")) or {}) if in_force.is_file() else {}
    kept_now["kept"] = [change for change in kept_now.get("kept") or [] if str(change) != SWITCH] + ([SWITCH] if on else [])
    target = TMP / "improvements" / f"{'on' if on else 'off'}_{uuid.uuid4().hex[:6]}.yaml"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(yaml.safe_dump(kept_now, sort_keys=False), encoding="utf-8")
    tried = [part.strip() for part in os.environ.get("PCBX_TRY", "").split(",") if part.strip() and part.strip() != SWITCH]
    return {improve.ENV_FILE: str(target), "PCBX_TRY": ",".join(tried)}


class Sized:
    """A board as grid_step reads it: an outline, copper layers, nets with pads."""

    def __init__(self, width: float, height: float, layers: int, connections: int = 0):
        self.outline = shapely.box(0.0, 0.0, width, height)
        self.copper_layers = [f"L{number}" for number in range(layers)]
        self._connections = connections

    def net_pads(self) -> dict:
        nets = {f"/N{number}": ["a", "b"] for number in range(self._connections)}      # one connection a net
        nets[""] = ["x", "y", "z"]                                                     # pads without a net: no connection
        nets["/ALONE"] = ["a"]                                                         # a net of one pad: none either
        return nets


class Stub:
    """What the stage's clock asks of a run."""

    def __init__(self, limit, left):
        self.options, self._left, self.said = {"time_limit": limit}, left, []

    def time_left(self):
        return self._left

    def log(self, text):
        self.said.append(text)


SMALL = (36.0, 36.0, 8)              # h743_fc: 4.2 M cell-layers at 0.05 mm
PROVEN = (135.0, 70.0, 4)            # libresolar_bms_c1: 15.2 M - the largest board v1 searches at 0.05 mm
VIDEO = (312.0, 107.0, 4)            # video_4layer: 53.4 M
HUGE = (500.0, 400.0, 6)             # 480 M


class TheCell(unittest.TestCase):
    def test_with_the_switch_off_the_cell_budget_of_v1_stands_to_the_number(self):
        with mock.patch.dict(os.environ, state(False)):
            self.assertFalse(improve.on(SWITCH))
            for size, expected in ((SMALL, 0.05), ((109.5, 65.0, 4), 0.05), (PROVEN, 0.05), (VIDEO, 0.1), (HUGE, 0.4), ((10.0, 10.0, 2), 0.05)):
                self.assertEqual(grid_step(Sized(*size)), expected, size)
                # ... and a time changes nothing there: v1 never looked at one
                self.assertEqual(grid_step(Sized(*size, connections=5000), seconds=1.0), expected, size)
                self.assertEqual(grid_step(Sized(*size, connections=5000), seconds=1.0e9), expected, size)

    def test_without_a_time_every_board_gets_the_fine_cell_however_large(self):
        with mock.patch.dict(os.environ, state(True)):
            self.assertTrue(improve.on(SWITCH))
            for size in (SMALL, PROVEN, VIDEO, HUGE):
                board = Sized(*size, connections=100000)
                self.assertEqual(grid_step(board), GRID_STEP_MM, size)                      # no time named
                self.assertEqual(grid_step(board, seconds=None), GRID_STEP_MM, size)
                self.assertEqual(grid_step(board, seconds=1.0e9), GRID_STEP_MM, size)       # the clock's word for 'no limit'
                self.assertEqual(grid_step(board, seconds=1.0e8), GRID_STEP_MM, size)

    def test_a_board_of_the_proven_size_keeps_the_fine_cell_at_any_time(self):
        """The 28 boards of the benchmark that v1 searches at 0.05 mm keep that cell under every limit: for them the
        switch changes nothing (their rows of the floor were measured so)."""
        with mock.patch.dict(os.environ, state(True)):
            for size in (SMALL, (109.5, 65.0, 4), (120.0, 75.0, 4), PROVEN):
                self.assertLessEqual(cell_layers(Sized(*size), GRID_STEP_MM), CELL_LAYER_BUDGET, size)
                for seconds in (0.0, 1.0, 60.0, 1800.0, 7200.0):
                    self.assertEqual(grid_step(Sized(*size, connections=100000), seconds=seconds), GRID_STEP_MM, (size, seconds))

    def test_above_the_proven_size_the_time_decides_and_the_edge_is_the_passes_of_the_search(self):
        with mock.patch.dict(os.environ, state(True)):
            board = Sized(*VIDEO, connections=1458)
            fine = cell_layers(board, GRID_STEP_MM)
            self.assertGreater(fine, CELL_LAYER_BUDGET)
            one = pass_seconds(fine, 1458)                                   # one plain pass at 0.05 mm
            self.assertEqual(connections_of(board), 1458)
            self.assertEqual(grid_step(board, seconds=3484.0), 0.1)          # video_4layer.route as the floor has it
            self.assertEqual(grid_step(board, seconds=7200.0), 0.1)          # ... and with the whole limit of its place row
            self.assertEqual(grid_step(board, seconds=grid_module.PASSES * one * 1.001), GRID_STEP_MM)      # the time holds the passes
            self.assertEqual(grid_step(board, seconds=grid_module.PASSES * one * 0.999), 0.1)               # ... and just does not
            # the caller's own numbers decide: fewer connections, fewer passes asked, a faster search
            self.assertEqual(grid_step(board, seconds=3484.0, connections=100), GRID_STEP_MM)
            self.assertEqual(grid_step(board, seconds=3484.0, passes=1.0), GRID_STEP_MM)
            self.assertEqual(grid_step(board, seconds=3484.0, search_s=grid_module.SEARCH_S / 10.0), GRID_STEP_MM)
            self.assertEqual(grid_step(board, seconds=3484.0, passes=1.6), 0.1)

    def test_the_cell_is_doubled_no_further_than_the_time_asks(self):
        with mock.patch.dict(os.environ, state(True)):
            board = Sized(*HUGE, connections=2000)
            cells = {step: cell_layers(board, step) for step in (0.05, 0.1, 0.2, 0.4)}
            self.assertGreater(cells[0.2], CELL_LAYER_BUDGET)
            self.assertLessEqual(cells[0.4], CELL_LAYER_BUDGET)
            self.assertEqual(grid_step(board, seconds=10.0), 0.4)            # no time for any pass: down to the proven size, as v1
            for step in (0.2, 0.1, 0.05):
                enough = grid_module.PASSES * pass_seconds(cells[step], 2000)
                self.assertEqual(grid_step(board, seconds=enough * 1.001), step, step)
                self.assertEqual(grid_step(board, seconds=enough * 0.999), step * 2.0, step)

    def test_nothing_in_the_decision_reads_memory(self):
        def never(*_args, **_kwargs):
            raise AssertionError("the cell of the fields asked how much memory the process holds")

        with mock.patch.dict(os.environ, {**state(True), "PCBX_MEMORY_LIMIT_MB": "1"}), \
                mock.patch.object(route_run, "working_set_mb", never):
            self.assertEqual(grid_step(Sized(*VIDEO, connections=1458)), GRID_STEP_MM)
            self.assertEqual(grid_step(Sized(*VIDEO, connections=1458), seconds=3484.0), 0.1)
            self.assertEqual(grid_step(Sized(*HUGE, connections=10)), GRID_STEP_MM)

    def test_connections_are_pads_less_one_of_every_net_with_two_pads_or_more(self):
        class Nets:
            def net_pads(self):
                return {"": [1, 2, 3], "/A": [1], "/B": [1, 2], "/C": [1, 2, 3, 4]}

        self.assertEqual(connections_of(Nets()), 1 + 3)


class Standing:
    """A project as a run names it, without a folder: it has no owner's file."""
    name = "standing"
    dir = None


def made(limit, command: str = "place"):
    """A run as pcbx.cli makes one for a command - Run(command, project, out, options) - without its folder."""
    return Run(command, Standing(), TMP / "never_made", {} if limit is None else {"time_limit": limit})


def ended(run) -> None:
    """What `finish`, `abort` and the stop for no outline do first: the run has ended."""
    run._finished = True


class TheRun(unittest.TestCase):
    """The cell of every caller that names no time follows THE RUN THIS PROCESS WORKS ON - read from the run each
    time, kept nowhere (the CHECKER's reading of B-010 and its question of 2026-12-07 11:46: a second run in one
    process must not inherit the first one's limit)."""

    def test_a_run_s_own_limit_is_the_time_of_every_caller_that_names_none(self):
        """The placer's router of a block, the fan-out's fields, a region's - every caller of grid_step that names no
        time - stand on the cell the route stage has under the run's --time-limit."""
        board = Sized(*VIDEO, connections=1458)
        with mock.patch.dict(os.environ, state(True)):
            with mock.patch.object(run_module, "standing", lambda: None):
                self.assertEqual(grid_module.run_limit(), (None, None))
                self.assertEqual(grid_step(board), GRID_STEP_MM)                    # no run stands: no limit, the fine cell
            run = made(3600.0)
            try:
                self.assertIs(run_module.standing(), run)
                self.assertEqual(grid_module.run_limit()[0], 3600.0)
                self.assertEqual(grid_step(board), 0.1)                             # no time named: the run's
                self.assertEqual(grid_step(board, seconds=1.0e9), GRID_STEP_MM)     # a caller's own word stands above it
                self.assertEqual(grid_step(board, seconds=36000.0), GRID_STEP_MM)
                self.assertEqual(grid_step(board, passes=1.0), GRID_STEP_MM)        # ... and its own number
                self.assertEqual(grid_step(Sized(*PROVEN, connections=5000)), GRID_STEP_MM)     # the proven size: any limit
            finally:
                ended(run)
            self.assertIsNot(run_module.standing(), run)
            run = made(7200.0)                                                      # video_4layer.place: its row's limit
            try:
                self.assertEqual(grid_step(board), 0.1)                             # the cell of the floor's blocks
            finally:
                ended(run)
        with mock.patch.dict(os.environ, state(False)):                             # switch off: v1's budget, whatever a run says
            run = made(1.0e9)
            try:
                self.assertEqual(grid_step(board), 0.1)
                self.assertEqual(grid_step(Sized(*HUGE)), 0.4)
            finally:
                ended(run)

    def test_a_second_run_in_one_process_does_not_inherit_the_first_one_s_limit(self):
        board = Sized(*VIDEO, connections=1458)
        runs = []
        with mock.patch.dict(os.environ, state(True)):
            try:
                first = made(3600.0, "route")
                runs.append(first)
                self.assertEqual(grid_step(board), 0.1)
                second = made(None, "place")                                        # made later, WITHOUT a limit - the first never ended
                runs.append(second)
                self.assertIs(run_module.standing(), second)
                self.assertEqual(grid_module.run_limit(), (None, None))
                self.assertEqual(grid_step(board), GRID_STEP_MM)                    # the second run's own word: no limit
                third = made(36000.0, "all")                                        # ten hours hold the passes
                runs.append(third)
                self.assertEqual(grid_module.run_limit()[0], 36000.0)
                self.assertEqual(grid_step(board), GRID_STEP_MM)
                fourth = made(3000.0, "fanout")                                     # ... and fifty minutes do not
                runs.append(fourth)
                self.assertEqual(grid_step(board), 0.1)
                ended(fourth)
                self.assertIs(run_module.standing(), third)                         # the run made last that has NOT ended
                self.assertEqual(grid_step(board), GRID_STEP_MM)
                ended(third)
                ended(second)
                self.assertIs(run_module.standing(), first)
                self.assertEqual(grid_step(board), 0.1)
            finally:
                for run in runs:
                    ended(run)
            self.assertNotIn(run_module.standing(), runs)

    def test_a_run_that_nobody_holds_any_more_is_gone_and_its_limit_with_it(self):
        board = Sized(*VIDEO, connections=1458)
        with mock.patch.dict(os.environ, state(True)):
            before = run_module.standing()
            run = made(3600.0)
            self.assertEqual(grid_step(board), 0.1)
            self.assertIn(run, grid_module._NUMBERS_OF)                             # its numbers were read once
            del run                                                                 # a test that never ended its run
            gc.collect()
            self.assertIs(run_module.standing(), before)
            self.assertEqual([one for one in grid_module._NUMBERS_OF if one.out == TMP / "never_made" and not one._finished], [])

    def test_the_grid_keeps_no_limit_of_its_own(self):
        """Nothing a run said is state of the module: what `run_limit` answers is read from the run each time."""
        kept = [name for name, value in vars(grid_module).items()
                if isinstance(value, (int, float)) and not isinstance(value, bool) and "LIMIT" in name.upper()]
        self.assertEqual(kept, [])
        with mock.patch.dict(os.environ, state(True)):
            run = made(3600.0)
            try:
                self.assertEqual(grid_module.run_limit()[0], 3600.0)
                run.options["time_limit"] = 900.0                                   # (no command does this: the run is what is read)
                self.assertEqual(grid_module.run_limit()[0], 900.0)
            finally:
                ended(run)


class TheSecondRun(unittest.TestCase):
    """A command's SECOND RUN (pcbx.route.backends._second, L-702) is a command with a run of its own, started with what
    the first run's clock has left as its --time-limit: a time that was measured. Its CELL follows the first run's own
    limit all the same - handed down in the environment (the CHECKER's reading of B-010, 2026-12-07 12:38; D-034)."""

    OF_THE_STAGE = (Standing(), {}, {}, {}, {"nets": {}}, "jlcpcb")

    def test_without_a_handed_limit_the_run_s_own_decides(self):
        with mock.patch.dict(os.environ, state(True)):
            os.environ.pop(grid_module.CELL_LIMIT_ENV, None)
            self.assertEqual(grid_module.cell_limit(Stub(3600.0, 100.0)), 3600.0)
            self.assertIsNone(grid_module.cell_limit(Stub(None, None)))
            self.assertIsNone(grid_module.cell_limit(None))
            self.assertEqual(grid_module.handed_limit(Stub(3600.0, 1.0)), "3600.0")     # the limit, never what is left of it
            self.assertEqual(grid_module.handed_limit(Stub(None, None)), "none")

    def test_a_handed_limit_decides_the_cell_of_the_second_run_whatever_its_own_limit(self):
        board = Sized(*VIDEO, connections=1458)
        holds = grid_module.PASSES * pass_seconds(cell_layers(board, GRID_STEP_MM), 1458) * 1.05     # just holds the passes
        cases = ((repr(holds), 300.0, GRID_STEP_MM),          # the first run's limit holds them; the remainder alone would not
                 (repr(holds * 0.9), holds * 2.0, 0.1),       # ... and the other way round: the first run's cell, not a finer one
                 ("none", 300.0, GRID_STEP_MM),               # the first run had no limit
                 ("", 300.0, 0.1), ("soon", 300.0, 0.1))      # nothing handed, or no number: the run's own limit
        for handed, own, cell in cases:
            with mock.patch.dict(os.environ, {**state(True), grid_module.CELL_LIMIT_ENV: handed}):
                run = Stub(own, own)
                self.assertEqual(route_run._cell(run, board, route_run._Clock(run), self.OF_THE_STAGE), cell, (handed, own))
                standing = made(own)                          # ... and every caller that names no time, in that process
                try:
                    self.assertEqual(grid_step(board), cell, (handed, own))
                finally:
                    ended(standing)

    def test_the_first_run_hands_its_own_limit_to_the_second_and_a_second_hands_on_what_it_was_handed(self):
        from types import SimpleNamespace
        from pcbx.route.backends import _second
        seen = {}

        def program(command, cwd, environment, output, limit):
            seen.update(command=[str(part) for part in command], environment=dict(environment))
            return {"started": True, "exit_code": 0, "timed_out": False, "seconds": 0.0}

        project = SimpleNamespace(pro_path=TMP / "none.kicad_pro", pcb_path=TMP / "none.kicad_pcb")
        for limit, handed in ((3600.0, "3600.0"), (None, "none")):
            run = SimpleNamespace(options={} if limit is None else {"time_limit": limit}, project=project)
            with mock.patch.dict(os.environ, state(True)), mock.patch.object(_second._common, "run_program", program):
                os.environ.pop(grid_module.CELL_LIMIT_ENV, None)
                _second._start_child(run, TMP / "second" / "out", 417.0)
            self.assertEqual(seen["environment"][grid_module.CELL_LIMIT_ENV], handed, limit)
            self.assertEqual(seen["command"][seen["command"].index("--time-limit") + 1], "417")       # its CLOCK: the remainder
        run = SimpleNamespace(options={"time_limit": 417.0}, project=project)
        with mock.patch.dict(os.environ, {**state(True), grid_module.CELL_LIMIT_ENV: "3600.0"}), \
                mock.patch.object(_second._common, "run_program", program):
            _second._start_child(run, TMP / "second" / "out", 100.0)
        self.assertEqual(seen["environment"][grid_module.CELL_LIMIT_ENV], "3600.0")


class TheNumbers(unittest.TestCase):
    def test_the_three_numbers_are_the_registry_s_each_with_its_reason(self):
        context = params.Context()
        for key, constant in (("grid.search_s", grid_module.SEARCH_S), ("grid.search_exponent", grid_module.SEARCH_EXPONENT),
                              ("grid.passes", grid_module.PASSES)):
            self.assertTrue(params.is_declared(key), key)
            record = params.resolve(key, context)
            self.assertEqual(record.value, constant, key)                    # the default of grid_step IS the registry's value
            self.assertTrue(record.reason.strip() and record.origin in params.ORIGINS, key)
        self.assertEqual(params.problems(context.records()), [])

    def test_the_estimate_stands_within_its_factor_of_what_was_measured(self):
        """The eight measurements of 2026-12-07 (the router alone, every fourth net): (million cell-layers, connections,
        seconds of searching). The reason of `grid.search_s` says: each within a factor of 2.2 of the line."""
        measured = ((4.21, 48, 10.2), (1.07, 48, 3.3), (11.47, 79, 52.1), (2.88, 79, 37.0), (12.06, 15, 13.3), (3.03, 15, 3.5),
                    (13.41, 302, 109.4), (53.45, 302, 391.6))
        for cells, connections, seconds in measured:
            estimate = pass_seconds(cells * 1.0e6, connections)
            self.assertLess(max(estimate / seconds, seconds / estimate), 2.2, (cells, connections, seconds, estimate))
        # video_4layer.route, the row the decision is about: 1 458 connections on 53.4 M cell-layers at 0.05 mm
        self.assertAlmostEqual(pass_seconds(53.45e6, 1458), 2242.0, delta=40.0)


class TheClock(unittest.TestCase):
    def test_with_the_switch_off_a_process_above_its_limit_lays_no_more_copper(self):
        with mock.patch.dict(os.environ, {**state(False), "PCBX_MEMORY_LIMIT_MB": "1"}), \
                mock.patch.object(route_run, "working_set_mb", lambda peak=False: 300.0):
            run = Stub(600.0, 500.0)
            clock = route_run._Clock(run)
            self.assertEqual(clock.memory_limit, 1.0)
            self.assertEqual(clock.left(), 0.0)
            self.assertEqual(clock.left_for_mending(), 0.0)
            self.assertEqual(clock.memory_stopped_at, 300.0)
            self.assertTrue(any("memory: the process holds" in line for line in run.said))
        with mock.patch.dict(os.environ, state(False)):
            os.environ.pop("PCBX_MEMORY_LIMIT_MB", None)
            self.assertEqual(route_run._Clock(Stub(None, None)).memory_limit, route_run.MEMORY_LIMIT_MB)
            self.assertEqual(route_run.MEMORY_LIMIT_MB, 2500.0)              # (BUILDER-A's placer reads both names with its switch off)

    def test_with_the_switch_there_is_no_limit_whatever_the_process_holds(self):
        held = {"mb": 300.0}
        with mock.patch.dict(os.environ, {**state(True), "PCBX_MEMORY_LIMIT_MB": "1"}), \
                mock.patch.object(route_run, "working_set_mb", lambda peak=False: held["mb"]):
            run = Stub(600.0, 500.0)
            clock = route_run._Clock(run)
            self.assertIsNone(clock.memory_limit)                            # PCBX_MEMORY_LIMIT_MB is not read
            self.assertFalse(clock.memory_over())
            self.assertEqual(clock.left(), 500.0)                            # the time alone
            self.assertEqual(clock.memory_peak, 300.0)                       # measured for the report
            held["mb"] = 64000.0                                             # far above anything v1 allowed
            clock._memory_read = 0.0                                         # (read at most once a second)
            self.assertFalse(clock.memory_over())
            self.assertEqual(clock.memory_peak, 64000.0)
            self.assertIsNone(clock.memory_stopped_at)
            clock.hold_back(6.0)
            self.assertEqual(clock.left(), 500.0 - clock.reserve)
            self.assertEqual(clock.left_for_mending(), 500.0 - clock.reserve * (2.0 / 3.0))
            self.assertEqual(run.said, [])                                   # nothing is said, nothing is stopped
            self.assertEqual(route_run._Clock(Stub(None, None)).left(), 1e9)     # without a limit there is no end


class TheStage(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        source = sorted((ROOT / "bench" / "boards" / "pw_test2" / "route").glob("*.kicad_pcb"))[0]
        folder = TMP / "pw_test2"
        shutil.copytree(source.parent, folder)
        cls.project = Project.open(folder / source.name)
        cls.board = cls.project.board()
        cls.made = (cls.project, {}, {}, {}, {"nets": {}}, "jlcpcb")

    def cell(self, run, clock):
        return route_run._cell(run, self.board, clock, self.made)

    def test_off_the_stage_takes_v1_s_cell(self):
        with mock.patch.dict(os.environ, state(False)):
            run = Stub(600.0, 500.0)
            self.assertEqual(self.cell(run, route_run._Clock(run)), grid_step(self.board))
            with mock.patch.object(grid_module, "cell_layers", lambda board, step: 53.4e6 * (0.05 / step) ** 2):
                self.assertEqual(self.cell(run, route_run._Clock(run)), 0.1)         # a board of video_4layer's size: the cell budget
            self.assertEqual(run.said, [])

    def test_on_a_small_board_gets_the_fine_cell_and_nothing_is_said(self):
        with mock.patch.dict(os.environ, state(True)):
            for limit, left in ((None, None), (600.0, 500.0), (1.0, 0.5)):
                run = Stub(limit, left)
                self.assertEqual(self.cell(run, route_run._Clock(run)), GRID_STEP_MM, (limit, left))
                self.assertEqual(run.said, [])

    def test_on_a_large_board_the_time_decides_and_a_coarser_cell_is_said_with_its_numbers(self):
        connections = connections_of(self.board)
        self.assertGreater(connections, 0)
        with mock.patch.dict(os.environ, state(True)), \
                mock.patch.object(grid_module, "cell_layers", lambda board, step: 53.4e6 * (0.05 / step) ** 2), \
                mock.patch.object(grid_module, "connections_of", lambda board: 1458):
            run = Stub(None, None)
            self.assertEqual(self.cell(run, route_run._Clock(run)), GRID_STEP_MM)       # no limit: the fine cell, 53 M cell-layers or not
            self.assertEqual(run.said, [])
            run = Stub(3600.0, 3484.0)
            self.assertEqual(self.cell(run, route_run._Clock(run)), 0.1)                # video_4layer.route's limit
            self.assertEqual(len(run.said), 1)
            for words in ("0.1 mm, not 0.05 mm", "TIME alone", "1458 connections", "53.4 M", "time limit is 3600 s"):
                self.assertIn(words, run.said[0])
            self.assertNotIn("emory limit", run.said[0])
            run = Stub(36000.0, 30000.0)                                             # ten hours: the passes fit
            self.assertEqual(self.cell(run, route_run._Clock(run)), GRID_STEP_MM)
            self.assertEqual(run.said, [])

    def test_on_the_cell_follows_the_run_s_limit_and_not_what_the_clock_has_left(self):
        """D-034: nothing inside a result is counted in seconds that were measured. The same board under the same
        --time-limit gets the same cell whether the steps before the router took a second or an hour."""
        one = pass_seconds(53.4e6, 1458)
        limit = grid_module.PASSES * one * 1.01                                  # the limit just holds the passes
        with mock.patch.dict(os.environ, state(True)), \
                mock.patch.object(grid_module, "cell_layers", lambda board, step: 53.4e6 * (0.05 / step) ** 2), \
                mock.patch.object(grid_module, "connections_of", lambda board: 1458):
            cells = set()
            for left in (limit, limit * 0.9, limit * 0.5, 1.0, -50.0):               # however much of it is left
                run = Stub(limit, left)
                cells.add(self.cell(run, route_run._Clock(run)))
            self.assertEqual(cells, {GRID_STEP_MM})
            run = Stub(limit * 0.98, limit * 0.98)                                   # a limit that does not hold them
            self.assertEqual(self.cell(run, route_run._Clock(run)), 0.1)

    def test_a_real_run_stands_from_its_start_to_its_end(self):
        """pcbx.run.Run.start makes the run of a command; `abort` (as `finish`) ends it - from then on it is no
        longer the run this process works on and nothing inherits its limit."""
        with mock.patch.dict(os.environ, state(True)):
            run = Run.start("route", self.project.pcb_path, TMP / f"run_{uuid.uuid4().hex[:6]}", options={"time_limit": 3600.0},
                            images=False)
            try:
                self.assertIs(run_module.standing(), run)
                self.assertEqual(grid_module.run_limit()[0], 3600.0)
            finally:
                run.abort(RuntimeError("the test ends the run"), exit_code=2)
            self.assertIsNot(run_module.standing(), run)
            later = Run.start("route", self.project.pcb_path, TMP / f"run_{uuid.uuid4().hex[:6]}", options={}, images=False)
            try:
                self.assertIs(run_module.standing(), later)
                self.assertEqual(grid_module.run_limit(), (None, None))             # a run without a limit: none
            finally:
                later.abort(RuntimeError("the test ends the run"), exit_code=2)

    def test_on_the_owner_s_value_of_a_number_is_taken(self):
        """`grid.passes` is a value of the registry: the owner's word lies above it (INTERFACES C.3). With 1 pass asked
        the fine cell fits video_4layer.route's time; with the registry's 6 it does not."""
        from pcbx.params import values as params_values
        real = params_values.owner_values

        def with_the_owner(project):
            parameters, source, user, files = real(project)
            return {**parameters, "grid.passes": 1.0}, "the owner's value in a test", user, files

        with mock.patch.dict(os.environ, state(True)), \
                mock.patch.object(grid_module, "cell_layers", lambda board, step: 53.4e6 * (0.05 / step) ** 2), \
                mock.patch.object(grid_module, "connections_of", lambda board: 1458):
            run = Stub(3600.0, 3484.0)
            self.assertEqual(self.cell(run, route_run._Clock(run)), 0.1)
            with mock.patch.object(params_values, "owner_values", with_the_owner):
                run = Stub(3600.0, 3484.0)
                self.assertEqual(self.cell(run, route_run._Clock(run)), GRID_STEP_MM)

    def test_on_the_stage_and_every_other_caller_stand_on_one_cell_also_with_the_owner_s_numbers(self):
        """ONE cell for everything a run builds on a board: the stage (`_cell`) and a caller that names no time (the
        placer's router of a block, the fan-out's fields, a region's: `grid_step(board)`) read the run's limit and the
        three numbers in one place - also where the owner's file of the project gives a number of its own."""
        folder = TMP / f"owner_{uuid.uuid4().hex[:6]}"
        shutil.copytree(self.project.dir, folder)
        owned = Project.open(folder / self.project.pcb_path.name)
        (folder / f"{owned.name}.pcbx.yaml").write_text("parameters:\n  grid.passes: 1\n", encoding="utf-8")
        registry = {"passes": grid_module.PASSES, "search_s": grid_module.SEARCH_S, "exponent": grid_module.SEARCH_EXPONENT}
        with mock.patch.dict(os.environ, state(True)), \
                mock.patch.object(grid_module, "cell_layers", lambda board, step: 53.4e6 * (0.05 / step) ** 2), \
                mock.patch.object(grid_module, "connections_of", lambda board: 1458):
            for project, numbers, cell in ((self.project, registry, 0.1), (owned, {**registry, "passes": 1.0}, GRID_STEP_MM)):
                run = Run("place", project, TMP / "never_made", {"time_limit": 3600.0})
                try:
                    self.assertEqual(grid_module.run_limit(), (3600.0, numbers))
                    self.assertEqual(grid_step(self.board), cell)                   # a block's router, a fan-out, a region
                    stage = Stub(3600.0, 3484.0)
                    of_the_stage = (project, {}, {}, {}, {"nets": {}}, "jlcpcb")
                    self.assertEqual(route_run._cell(stage, self.board, route_run._Clock(stage), of_the_stage), cell)   # the route stage
                finally:
                    ended(run)

    def test_on_an_owner_s_file_that_cannot_be_read_is_said_by_the_stage_and_stops_no_other_caller(self):
        folder = TMP / f"broken_{uuid.uuid4().hex[:6]}"
        shutil.copytree(self.project.dir, folder)
        broken = Project.open(folder / self.project.pcb_path.name)
        (folder / f"{broken.name}.pcbx.yaml").write_text("parameters: [1, 2]\n", encoding="utf-8")
        registry = {"passes": grid_module.PASSES, "search_s": grid_module.SEARCH_S, "exponent": grid_module.SEARCH_EXPONENT}
        with mock.patch.dict(os.environ, state(True)):
            run = Run("place", broken, TMP / "never_made", {"time_limit": 3600.0})
            try:
                self.assertEqual(grid_module.run_limit(), (3600.0, registry))       # the registry's own numbers
                self.assertEqual(grid_step(self.board), GRID_STEP_MM)
                stage = Stub(3600.0, 3484.0)
                with self.assertRaises(params.ParamError):                          # the stage reads the file and says it
                    route_run._cell(stage, self.board, route_run._Clock(stage), (broken, {}, {}, {}, {"nets": {}}, "jlcpcb"))
            finally:
                ended(run)


if __name__ == "__main__":
    unittest.main()
