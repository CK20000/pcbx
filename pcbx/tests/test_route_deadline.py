"""
B-321 (v2; switch V2-ROUTE-DEADLINE) - the route stage's own DEADLINE: a run with a time limit ends with a board
whatever its thread is doing when the limit comes.
  * pcbx.route.deadline.Watch: a call made under the watch is LEFT when the limit is near (PastTheDeadline raised in
    the stage's thread), one asked later is not begun; a call that comes back as it is being left keeps what it
    returned; where the stage has not ended `over` seconds after the limit the END IS TAKEN OVER - `give_back` is
    called in the watch's own thread and the process is ended with its exit code; a stage that ended first is left
    alone; a thread that learns of the take-over parks itself;
  * `begin` / `under_watch`: no watch without a time limit (the switch is not even asked) or with the switch off -
    `lay` is then called as it always was; with one, `lay` gets `watch=` and the watch is ended behind it;
  * `own_process` / `lead_of`: the watch counts as a runner does, and takes the end over, ONLY in the run's own process
    - a fact of the command line (`python -m pcbx route ...`), not of the process's age. A call from Python (this test
    run is one) is counted by the run's own clock and its host is never ended (the CHECKER's finding of 2026-12-09: a
    limit of 1 s in a test process 86.7 s old);
  * `in_time` / `within` / `left_verdict` / `ended_on_it` / `said`: what the stage asks of the module;
  * `AsItCame`: the board as it came through Run.finish(), with the rows of the connections it lacks as they were
    read before any copper - by pcbx.route.recovery.open_rows itself;
  * pcbx.route.run._settle: its fill, its count and its judgement are made under the watch; a settle that is left
    ends as one that is out of time, and a run whose deadline has come is not settled again; without a watch the
    settle is what it was; `command` lays under the watch.
A clock the test moves by hand. The stage's thread is a thread OF THE TEST (the watch tells the thread that began
it - never unittest's own). No KiCad; a board file of a few bytes.
"""
import tempfile
import threading
import time
import types
import unittest
from pathlib import Path
from unittest import mock

from pcbx.route import deadline
from pcbx.route import recovery
from pcbx.route import run as route_run

WAIT = 20.0                     # seconds a test waits for another thread at most (they answer in milliseconds)
JUDGEMENT = "the judgement that was asked"


class Parked(Exception):
    """The thread would be parked for good here (pcbx.route.deadline.Watch.park): a test ends it instead."""


class Clock:
    """The seconds of the limit that are left - moved by the test."""

    def __init__(self, left: float = 1000.0):
        self.left = left

    def __call__(self) -> float:
        return self.left


class Stage:
    """A thread that stands for the stage's own: it begins the watch - so it is the thread the watch tells -, does
    `work(watch)` and keeps what came of it (`result`, or `error`: PastTheDeadline and Parked too)."""

    def __init__(self, clock: Clock, give_back=None, takes_over: bool = True):
        self.lines, self.given, self.ended = [], [], []
        self.gave, self.out, self.parked = threading.Event(), threading.Event(), threading.Event()
        self.result, self.error, self.ident, self.thread = None, None, None, None

        def give(record: dict) -> int:
            self.given.append((record, threading.get_ident()))
            return 1 if give_back is None else give_back(record)

        def end(code: int) -> None:
            self.ended.append(code)
            self.gave.set()

        def park() -> None:
            self.parked.set()
            raise Parked()

        self.watch = deadline.Watch(clock, give, 1800.0, log=self.lines.append, near=30.0, over=20.0, poll=0.005,
                                    idle=0.005, end=end, takes_over=takes_over)
        self.watch.park = park

    def run(self, work) -> "Stage":
        def body() -> None:
            self.ident = threading.get_ident()
            self.watch.start()
            try:
                self.result = work(self.watch)
            except BaseException as error:                   # noqa: BLE001 - PastTheDeadline is what the test looks for
                self.error = error
            finally:
                self.out.set()

        self.thread = threading.Thread(target=body, daemon=True)
        self.thread.start()
        return self

    def close(self) -> None:
        """Nothing of this stage outlives its test: the watch's thread is stopped and both threads are waited for."""
        self.watch._stop.set()
        for thread in (self.watch._thread, self.thread):
            if thread is not None:
                thread.join(WAIT)


def until(condition, seconds: float = WAIT) -> bool:
    ends = time.time() + seconds
    while time.time() < ends:
        if condition():
            return True
        time.sleep(0.002)
    return bool(condition())


class ACallUnderTheWatch(unittest.TestCase):
    def stage(self, clock: Clock, give_back=None) -> Stage:
        stage = Stage(clock, give_back)
        self.addCleanup(stage.close)
        return stage

    def test_far_from_the_limit_a_call_is_the_call(self):
        stage = self.stage(Clock(1000.0)).run(lambda watch: watch.within("a fill", lambda a, b=0: a + b, 3, b=4))
        self.assertTrue(stage.out.wait(WAIT))
        self.assertEqual((stage.result, stage.error), ((True, 7), None))
        self.assertIsNone(stage.watch.told)
        self.assertEqual(stage.lines, [])

    def test_a_call_asked_when_the_limit_is_near_is_not_begun(self):
        begun = []

        def work(watch):
            return [watch.within("KiCad's fill", begun.append, 1), watch.within(JUDGEMENT, begun.append, 2)]

        stage = self.stage(Clock(12.0)).run(work)            # near: the last 30 s
        self.assertTrue(stage.out.wait(WAIT))
        self.assertEqual((stage.result, stage.error), ([(False, None), (False, None)], None))
        self.assertEqual(begun, [])
        told = stage.watch.told                              # the FIRST call that was not begun is the one that is told
        self.assertEqual((told["while"], told["begun"], told["left_s"], told["limit_s"]), ("KiCad's fill", False, 12.0, 1800.0))
        self.assertIn("KiCad's fill was not begun: 12 s before the time limit of 1800 s", told["said"])
        self.assertIn("V2-ROUTE-DEADLINE", told["said"])
        self.assertEqual(len(stage.lines), 1)
        self.assertEqual(stage.given, [])

    def test_a_call_still_running_when_the_limit_is_near_is_left(self):
        clock, inside = Clock(1000.0), threading.Event()

        def judgement():
            inside.set()
            while True:                                      # Python instructions all the way: it is left between two
                time.sleep(0.002)

        stage = self.stage(clock).run(lambda watch: watch.within(JUDGEMENT, judgement))
        self.assertTrue(inside.wait(WAIT))
        self.assertFalse(stage.out.is_set())
        clock.left = 25.0
        self.assertTrue(stage.out.wait(WAIT))
        self.assertEqual((stage.result, stage.error), ((False, None), None))
        told = stage.watch.told
        self.assertEqual((told["while"], told["begun"], told["left_s"]), (JUDGEMENT, True, 25.0))
        self.assertIn(f"{JUDGEMENT} had not come back 25 s before the time limit of 1800 s and was left there", told["said"])
        self.assertIsNone(stage.watch.taken_over)
        self.assertEqual((stage.given, stage.ended), ([], []))
        self.assertFalse(stage.parked.is_set())

    def test_after_a_call_was_left_no_other_is_begun(self):
        clock, inside, begun = Clock(1000.0), threading.Event(), []

        def judgement():
            inside.set()
            while True:
                time.sleep(0.002)

        def work(watch):
            first = watch.within(JUDGEMENT, judgement)
            return [first, watch.within("another fill", begun.append, 1)]

        stage = self.stage(clock).run(work)
        self.assertTrue(inside.wait(WAIT))
        clock.left = 25.0
        self.assertTrue(stage.out.wait(WAIT))
        self.assertEqual(stage.result, [(False, None), (False, None)])
        self.assertEqual(begun, [])
        self.assertEqual(stage.watch.told["while"], JUDGEMENT)       # ... and the first one stays the one that is told

    def test_a_call_that_comes_back_as_it_is_being_left_keeps_what_it_returned(self):
        clock, inside, go, told = Clock(1000.0), threading.Event(), threading.Event(), []

        def judgement():
            inside.set()
            go.wait(WAIT)
            return 7

        def tell(thread, exception):                         # the telling is kept instead of made: nothing is raised
            told.append((thread, exception))
            return True

        with mock.patch.object(deadline, "_raise_in", side_effect=tell):
            stage = self.stage(clock).run(lambda watch: watch.within(JUDGEMENT, judgement))
            self.assertTrue(inside.wait(WAIT))
            clock.left = 25.0
            self.assertTrue(until(lambda: bool(told)))
            go.set()
            self.assertTrue(stage.out.wait(WAIT))
            stage.close()
        self.assertEqual((stage.result, stage.error), ((True, 7), None))
        self.assertEqual(told, [(stage.ident, deadline.PastTheDeadline), (stage.ident, None)])     # raised, and taken back
        self.assertIsNone(stage.watch.told)

    def test_the_end_is_taken_over_where_the_stage_has_not_ended(self):
        clock, inside, stuck = Clock(1000.0), threading.Event(), threading.Event()

        def work(_watch):
            inside.set()
            stuck.wait()                                     # ONE call Python cannot leave: a lock, as the wait for KiCad is
            return "came back"

        stage = self.stage(clock).run(work)
        self.addCleanup(stuck.set)
        self.assertTrue(inside.wait(WAIT))
        clock.left = -25.0                                   # `over`: 20 s after the limit
        self.assertTrue(stage.gave.wait(WAIT))
        self.assertEqual(stage.ended, [1])                   # the process ends with what `give_back` answered
        record, thread = stage.given[0]
        self.assertNotEqual(thread, stage.ident)             # ... called in the watch's own thread
        self.assertEqual((record["taken_over"], record["while"], record["first"], record["left_s"]), (True, None, None, -25.0))
        self.assertIn("the stage had not ended 25 s after the time limit of 1800 s: the board goes back as it came", record["said"])
        self.assertEqual(stage.watch.taken_over, record)
        self.assertFalse(stage.out.is_set())                 # the stage's thread is still inside its call ...
        stuck.set()
        self.assertTrue(stage.out.wait(WAIT))                # ... and is stopped where it stands when the call comes back
        self.assertIsInstance(stage.error, deadline.PastTheDeadline)
        self.assertIsNone(stage.result)

    def test_a_call_that_never_came_back_is_named_and_its_thread_parks_itself(self):
        clock, inside, stuck = Clock(1000.0), threading.Event(), threading.Event()

        def judgement():
            inside.set()
            stuck.wait()
            return "a verdict"

        stage = self.stage(clock).run(lambda watch: watch.within(JUDGEMENT, judgement))
        self.addCleanup(stuck.set)
        self.assertTrue(inside.wait(WAIT))
        clock.left = 25.0                                    # it is told to leave - and cannot hear it
        self.assertTrue(until(lambda: stage.watch._raised))
        self.assertFalse(stage.out.is_set())
        clock.left = -25.0
        self.assertTrue(stage.gave.wait(WAIT))
        record = stage.given[0][0]
        self.assertEqual((record["taken_over"], record["while"], record["first"]), (True, JUDGEMENT, None))
        self.assertIn(f"({JUDGEMENT} had not come back)", record["said"])
        stuck.set()
        self.assertTrue(stage.out.wait(WAIT))
        self.assertTrue(stage.parked.is_set())               # the call's answer is not used: the thread does nothing more
        self.assertIsInstance(stage.error, Parked)
        self.assertIsNone(stage.result)

    def test_in_a_process_that_is_not_the_runs_own_the_end_is_never_taken_over(self):
        clock = Clock()
        stage = Stage(clock, takes_over=False)
        inside, back = threading.Event(), threading.Event()

        def judgement():
            inside.set()
            back.wait(WAIT)                                  # ONE call that does not come back: nothing reaches this thread
            return "judged"

        stage.run(lambda watch: (watch.within(JUDGEMENT, judgement), watch.within("KiCad's fill", lambda: "filled")))
        try:
            self.assertTrue(inside.wait(WAIT))
            clock.left = -25.0                               # 25 s after the limit: past `over`
            stage.watch._thread.join(WAIT)
            self.assertFalse(stage.watch._thread.is_alive())                     # the watch has ended - and nothing else has
            self.assertEqual((stage.given, stage.ended, stage.watch.taken_over), ([], [], None))
            self.assertFalse(stage.parked.is_set())
            back.set()                                       # the call comes back at last: the stage goes on by itself
            self.assertTrue(stage.out.wait(WAIT))
            self.assertIsNone(stage.error)
            first, later = stage.result
            self.assertEqual(first, (True, "judged"))                            # nothing was raised for it: it came back
            self.assertEqual(later, (False, None))                               # and no other call is begun
            self.assertEqual((stage.given, stage.ended), ([], []))
        finally:
            back.set()
            stage.close()

    def test_a_stage_that_ended_first_is_not_taken_over(self):
        clock = Clock(1000.0)
        stage = self.stage(clock).run(lambda watch: watch.end())
        self.assertTrue(stage.out.wait(WAIT))
        self.assertIsNone(stage.error)
        clock.left = -500.0
        stage.watch._thread.join(WAIT)
        self.assertFalse(stage.watch._thread.is_alive())
        self.assertEqual((stage.given, stage.ended), ([], []))
        self.assertIsNone(stage.watch.taken_over)

    def test_a_board_that_cannot_be_given_back_still_ends_the_process(self):
        clock, inside, stuck = Clock(1000.0), threading.Event(), threading.Event()

        def give_back(_record):
            raise RuntimeError("no room on the disk")

        def work(_watch):
            inside.set()
            stuck.wait()

        stage = self.stage(clock, give_back).run(work)
        self.addCleanup(stuck.set)
        self.assertTrue(inside.wait(WAIT))
        clock.left = -25.0
        self.assertTrue(stage.gave.wait(WAIT))
        self.assertEqual(stage.ended, [deadline.EXIT_NOT_GIVEN_BACK])
        self.assertIn("the board could not be given back at the deadline (RuntimeError: no room on the disk)", stage.lines[-1])

    def test_a_thread_that_learns_of_the_take_over_parks_itself(self):
        watch = deadline.Watch(Clock(1000.0), lambda _record: 1, 1800.0)       # (no thread is begun)

        def park():
            raise Parked()

        watch.park = park
        watch.taken_over = {"said": "the stage had not ended"}
        begun = []
        self.assertRaises(Parked, watch.within, "a fill", begun.append, 1)
        self.assertRaises(Parked, watch.end)
        self.assertEqual(begun, [])
        self.assertFalse(watch._stop.is_set())


class TheWatchOfARun(unittest.TestCase):
    @staticmethod
    def run_with(limit) -> types.SimpleNamespace:
        return types.SimpleNamespace(options={} if limit is None else {"time_limit": limit}, time_left=lambda: 1000.0,
                                     log=lambda _line: None)

    def test_without_a_time_limit_the_switch_is_not_even_asked(self):
        with mock.patch("pcbx.improve.on", side_effect=AssertionError("asked")):
            self.assertIsNone(deadline.begin(self.run_with(None), lambda _record: 1))

    def test_with_the_switch_off_there_is_no_watch(self):
        with mock.patch("pcbx.improve.on", return_value=False) as asked:
            self.assertIsNone(deadline.begin(self.run_with(1800.0), lambda _record: 1))
        asked.assert_called_once_with("V2-ROUTE-DEADLINE")

    def test_with_it_a_call_is_left_in_the_last_twentieth_of_the_limit_and_thirty_seconds_before_it_at_most(self):
        for limit, near in ((60.0, 3.0), (600.0, 30.0), (1800.0, 30.0), (7200.0, 30.0)):
            with mock.patch("pcbx.improve.on", return_value=True):
                watch = deadline.begin(self.run_with(limit), lambda _record: 1)
            try:
                self.assertEqual((watch.limit, round(watch.near, 6), watch.over), (limit, near, 20.0))
                self.assertTrue(watch._thread.is_alive())
            finally:
                watch.end()
                watch._thread.join(WAIT)
            self.assertFalse(watch._thread.is_alive())

    def test_the_runs_own_process_is_a_fact_of_the_command_line(self):
        entry = types.SimpleNamespace(__spec__=types.SimpleNamespace(name="pcbx.__main__"))       # python -m pcbx ...
        script = types.SimpleNamespace(__spec__=None)                                             # python some_script.py
        tests = types.SimpleNamespace(__spec__=types.SimpleNamespace(name="unittest.__main__"))   # python -m unittest ...
        own = deadline.own_process
        self.assertTrue(own(entry, ["D:/engine/pcbx/__main__.py", "route", "board.kicad_pro", "--time-limit", "1800"]))
        self.assertFalse(own(entry, ["D:/engine/pcbx/__main__.py", "all", "board.kicad_pro", "--time-limit", "1800"]))
        self.assertFalse(own(entry, ["D:/engine/pcbx/__main__.py", "place", "route"]))             # the command, not a word behind it
        self.assertFalse(own(entry, ["D:/engine/pcbx/__main__.py"]))
        self.assertFalse(own(script, ["some_script.py", "route", "board.kicad_pro"]))             # a script that calls the stage
        self.assertFalse(own(tests, ["python -m unittest", "pcbx.tests.test_route_run"]))
        self.assertFalse(own(types.SimpleNamespace(), ["pcbx", "route"]))
        self.assertFalse(own())                              # THIS process: a test run, whatever its age

    def test_the_watch_counts_as_the_runs_runner_does_from_the_start_of_the_process(self):
        run = types.SimpleNamespace(seconds=lambda: 100.0)   # the run's clock began 100 s ago ...
        yes, no = (lambda: True), (lambda: False)
        self.assertAlmostEqual(deadline.lead_of(run, created=lambda: 1000.0, now=lambda: 1130.0, own=yes), 30.0)   # ... the process 130
        self.assertEqual(deadline.lead_of(run, created=lambda: None, now=lambda: 1130.0, own=yes), 0.0)            # it cannot be read
        self.assertAlmostEqual(deadline.lead_of(run, created=lambda: 1000.0, now=lambda: 1381.0, own=yes), 281.0)  # a slow start is a
        self.assertAlmostEqual(deadline.lead_of(run, created=lambda: 1000.0, now=lambda: 3100.0, own=yes), 2000.0)  # lead, however long
        self.assertEqual(deadline.lead_of(run, created=lambda: 2000.0, now=lambda: 1130.0, own=yes), 0.0)          # a clock that was set back
        self.assertEqual(deadline.lead_of(types.SimpleNamespace(), created=lambda: 1000.0, now=lambda: 1130.0, own=yes), 0.0)

    def test_the_age_of_a_process_that_is_not_the_runs_own_is_no_lead(self):
        run = types.SimpleNamespace(seconds=lambda: 0.2)
        for age in (0.5, 30.0, 86.7, 179.0, 281.0):          # 86.7 s: the test process of the CHECKER's finding (2026-12-09)
            self.assertEqual(deadline.lead_of(run, created=lambda: 1000.0, now=lambda age=age: 1000.2 + age, own=lambda: False), 0.0)
        self.assertEqual(deadline.lead_of(run), 0.0)         # this very process: a test run is nobody's `pcbx route`

    def test_the_creation_of_this_process_is_read(self):
        born = deadline.process_created()
        if born is None:
            self.skipTest("the creation of the process cannot be read on this system: the watch counts by the run's clock")
        self.assertLess(born, time.time())
        self.assertGreater(born, time.time() - 30 * 86400.0)
        lead = deadline.lead_of(types.SimpleNamespace(seconds=lambda: 0.0), own=lambda: True)     # were this process a run's own:
        self.assertGreater(lead, 0.0)                                                             # its age

    def test_begin_hands_the_watch_the_runners_clock_in_the_runs_own_process(self):
        run = self.run_with(1800.0)
        with mock.patch("pcbx.improve.on", return_value=True), mock.patch.object(deadline, "own_process", return_value=True), \
                mock.patch.object(deadline, "lead_of", return_value=30.0) as lead:
            watch = deadline.begin(run, lambda _record: 1)
        try:
            lead.assert_called_once_with(run)
            self.assertEqual((watch.lead, watch.time_left()), (30.0, 970.0))      # the run's 1000 s less the lead
            self.assertTrue(watch.takes_over)
        finally:
            watch.end()
            watch._thread.join(WAIT)

    def test_a_call_from_python_is_counted_by_the_runs_own_clock_and_its_host_is_never_ended(self):
        # the CHECKER's finding: `command` called by a test with a limit of 1 s, in a process 86.7 s old. The limit is past by
        # the run's clock too (the stage is slow): the watch must not give anything back, and must not end this process
        given, ended, real = [], [], deadline.Watch
        run = types.SimpleNamespace(options={"time_limit": 1.0}, time_left=lambda: -30.0, seconds=lambda: 31.0, log=lambda _line: None)

        def harmless(*args, **named):                        # the watch `begin` makes, with an end that ends nothing
            return real(*args, end=ended.append, **named)

        with mock.patch("pcbx.improve.on", return_value=True), \
                mock.patch.object(deadline, "process_created", return_value=time.time() - 31.0 - 86.7), \
                mock.patch.object(deadline, "Watch", side_effect=harmless):
            watch = deadline.begin(run, lambda record: given.append(record) or 1)
            try:
                self.assertEqual((watch.lead, watch.takes_over, watch.time_left()), (0.0, False, -30.0))
                watch._thread.join(WAIT)                     # past the limit and past `over`: its thread has nothing more to do
                self.assertFalse(watch._thread.is_alive())
                self.assertEqual((given, watch.taken_over, ended), ([], None, []))
                self.assertEqual(watch.within("KiCad's fill", lambda: "filled"), (False, None))    # calls are still left
                self.assertIn("was not begun: 30 s after the time limit of 1 s nothing that can take long", watch.told["said"])
                self.assertNotIn("counted as a runner counts it", watch.told["said"])
            finally:
                watch.end()

    def test_a_lead_is_said_with_the_moment(self):
        watch = deadline.Watch(Clock(12.0), lambda _record: 1, 1800.0, lead=30.0)       # (no thread is begun)
        self.assertEqual(watch.within("KiCad's fill", lambda: "filled"), (False, None))
        self.assertIn("KiCad's fill was not begun: 12 s before the time limit of 1800 s (counted as a runner counts it, from the "
                      "start of the process: 30 s before the run's own clock) nothing that can take long is begun any more",
                      watch.told["said"])
        self.assertEqual(watch.told["lead_s"], 30.0)

    def test_without_a_watch_lay_is_called_as_it_always_was(self):
        seen, ended = [], {}

        def lay(run, **named):
            seen.append((run, named))
            return {"critical_nets": 3}

        run = self.run_with(None)
        self.assertEqual(deadline.under_watch(run, lay, lambda _record: 1, ended=ended), {"critical_nets": 3})
        self.assertEqual(seen, [(run, {"ended": ended})])
        self.assertIs(seen[0][1]["ended"], ended)

    def test_with_one_lay_gets_it_and_it_is_ended_behind_lay(self):
        seen = []

        def lay(run, **named):
            seen.append(named)
            self.assertTrue(named["watch"]._thread.is_alive())
            return "the summary"

        with mock.patch("pcbx.improve.on", return_value=True):
            self.assertEqual(deadline.under_watch(self.run_with(1800.0), lay, lambda _record: 1, ended={}), "the summary")
        watch = seen[0]["watch"]
        self.assertEqual(sorted(seen[0]), ["ended", "watch"])
        watch._thread.join(WAIT)
        self.assertFalse(watch._thread.is_alive())           # nothing is watched once `lay` has ended

    def test_a_lay_that_fails_in_its_own_way_fails_as_before_and_the_watch_is_ended(self):
        seen = []

        def lay(_run, **named):
            seen.append(named["watch"])
            raise ValueError("the board has no nets")

        with mock.patch("pcbx.improve.on", return_value=True):
            self.assertRaises(ValueError, deadline.under_watch, self.run_with(1800.0), lay, lambda _record: 1)
        seen[0]._thread.join(WAIT)
        self.assertFalse(seen[0]._thread.is_alive())

    def test_a_lay_the_watch_stops_is_parked(self):
        watch = types.SimpleNamespace(calls=[])
        watch.park = lambda: watch.calls.append("parked")
        watch.end = lambda: watch.calls.append("ended")

        def lay(_run, **_named):
            raise deadline.PastTheDeadline()

        with mock.patch.object(deadline, "begin", return_value=watch):
            self.assertIsNone(deadline.under_watch(self.run_with(1800.0), lay, lambda _record: 1))
        self.assertEqual(watch.calls, ["parked"])            # (the real `park` never returns: nothing comes after it)


class Watching:
    """A stand-in for the watch the stage's clock carries: it leaves the calls named in `leave`."""

    def __init__(self, *leave: str):
        self.leave, self.made, self.told = set(leave), [], None

    def within(self, what: str, call, *args, **kwargs):
        if what in self.leave or self.told is not None:
            if self.told is None:
                self.told = {"said": f"{what} had not come back 30 s before the time limit of 1800 s and was left there",
                             "while": what, "begun": True, "left_s": 30.0, "limit_s": 1800.0}
            return False, None
        self.made.append(what)
        return True, call(*args, **kwargs)


class WhatTheStageAsksOfIt(unittest.TestCase):
    @staticmethod
    def state(watch=None) -> dict:
        clock = types.SimpleNamespace(closed=None)
        if watch is not None:
            clock.watch = watch
        return {"clock": clock}

    def test_without_a_watch_the_call_is_the_call(self):
        for state in ({}, self.state()):
            self.assertEqual(deadline.in_time(state, "a fill", lambda a, b=0: a + b, 3, b=4), (True, 7))
            self.assertEqual(deadline.within(state, "a fill", lambda a, b=0: a + b, 3, b=4), 7)
            self.assertNotIn("deadline", state)

    def test_a_call_that_is_left_closes_the_clock_and_is_said_once(self):
        watch = Watching(JUDGEMENT)
        state = self.state(watch)
        self.assertEqual(deadline.in_time(state, "KiCad's fill", lambda: "filled"), (True, "filled"))
        self.assertNotIn("deadline", state)
        self.assertEqual(deadline.in_time(state, JUDGEMENT, lambda: "a verdict"), (False, None))
        self.assertEqual(state["deadline"], watch.told)
        self.assertIsNot(state["deadline"], watch.told)
        self.assertEqual(state["clock"].closed, watch.told["said"])          # no more copper is laid
        first = dict(state["deadline"])
        self.assertEqual(deadline.in_time(state, "another fill", lambda: "filled"), (False, None))
        self.assertEqual(state["deadline"], first)
        self.assertEqual(deadline.left_verdict(state),
                         {"ok": False, "breaks": [{"rule": "the time limit", "detail": first["said"]}]})

    def test_within_says_it_as_a_failure_of_the_call(self):
        state = self.state(Watching("the judgement of the look"))
        with self.assertRaises(deadline.Left) as left:
            deadline.within(state, "the judgement of the look", lambda: "a verdict")
        self.assertEqual(str(left.exception), state["deadline"]["said"])
        self.assertIsInstance(left.exception, Exception)     # a look that could not be made: its own `except` takes it
        self.assertNotIsInstance(deadline.PastTheDeadline(), Exception)

    def test_the_sentence_of_the_report(self):
        record = {"said": "the judgement that was asked had not come back and was left there"}
        left = {"ok": False, "breaks": [{"rule": "the time limit", "detail": record["said"]}]}
        refused = {"ok": False, "breaks": [{"rule": "HR-PWR-01", "detail": "a neck"}]}
        self.assertTrue(deadline.ended_on_it({"deadline": record}, left))
        self.assertFalse(deadline.ended_on_it({"deadline": record}, refused))        # the judge's own word stands
        self.assertFalse(deadline.ended_on_it({"deadline": record}, {"ok": True, "breaks": []}))
        self.assertFalse(deadline.ended_on_it({"deadline": None}, left))
        self.assertFalse(deadline.ended_on_it({}, left))
        self.assertEqual(deadline.said({"deadline": record}),
                         record["said"] + ": the input is returned without the copper of this run")
        checkpoint = {"judgement": 1, "items": 437}
        self.assertEqual(deadline.said({"deadline": record, "fell_back": True, "checkpoint": checkpoint}),
                         record["said"] + ": the result is the board the judge accepted at judgement 1 (after the critical "
                                          "nets, 437 items)")
        self.assertEqual(deadline.said({"deadline": record, "fell_back": False, "checkpoint": checkpoint}),
                         record["said"] + ": the input is returned without the copper of this run")


class Pad:
    """(the name pcbx.route.recovery asks of an end of an open connection)"""

    def __init__(self, name: str, x: float, y: float):
        self.name, self.pos = name, (x, y)


class Run:
    """What AsItCame asks of pcbx.run.Run."""

    def __init__(self, folder: Path):
        board = folder / "in" / "board.kicad_pcb"
        board.parent.mkdir(parents=True)
        board.write_bytes(b"(kicad_pcb the board as it came)")
        self.project = types.SimpleNamespace(pcb_path=board)
        self.folder, self.calls, self.facts, self.exit_code = folder, [], {}, 1
        self.open_nets = [{"net": "A ROW OF THE STAGE"}]
        self.rows_for_open = lambda _nets: None

    def scratch(self, name: str) -> Path:
        path = self.folder / "scratch" / name
        path.mkdir(parents=True, exist_ok=True)
        return path

    def open_net(self, net, net_class, gap_mm, end_a, end_b, layer_a, layer_b, blocker_class, blocker, fix_1, fix_1_cost,
                 fix_2, fix_2_cost, tries=1):
        self.open_nets.append({"net": net, "class": net_class, "gap_mm": gap_mm, "end_a": end_a, "end_b": end_b,
                               "blocker_class": blocker_class, "blocker": blocker, "fix_1": fix_1, "fix_2": fix_2, "tries": tries})

    def connections(self, total, open_count, nets_open=()):
        self.calls.append(("connections", total, open_count, list(nets_open)))

    def checks_failed(self, count):
        self.calls.append(("checks_failed", count))

    def fact(self, **facts):
        self.facts.update(facts)

    def candidate(self, board_path, unchanged=False):
        self.calls.append(("candidate", Path(board_path), unchanged))

    def finish(self):
        self.calls.append(("finish",))
        return types.SimpleNamespace(exit_code=self.exit_code)

    def abort(self, error, exit_code):
        self.calls.append(("abort", type(error).__name__, exit_code))
        return types.SimpleNamespace(exit_code=exit_code)


class TheBoardAsItCame(unittest.TestCase):
    RECORD = {"said": "the stage had not ended 20 s after the time limit of 1800 s: the board goes back as it came",
              "while": JUDGEMENT, "taken_over": True, "left_s": -20.0, "limit_s": 1800.0, "first": None}

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.run_ = Run(Path(folder.name))
        pads = {"GND": [Pad("C1.2", 0.0, 0.0), Pad("C2.2", 4.0, 0.0), Pad("U1.3", 4.0, 3.0)],
                "+5V": [Pad("C1.1", 0.0, 1.0), Pad("U1.8", 9.0, 1.0)]}
        self.board = types.SimpleNamespace(net_pads=lambda: pads, copper_zones=[])
        entry = lambda net, a, b, gap: {"net": net, "a": pads[net][a], "b": pads[net][b], "layer_a": "F.Cu", "layer_b": "F.Cu",
                                        "gap_mm": gap}
        self.opens = {"+5V": [entry("+5V", 0, 1, 9.0)], "GND": [entry("GND", 1, 2, 3.0), entry("GND", 0, 1, 4.0)]}
        self.connectivity = types.SimpleNamespace(by_net=lambda: {net: len(found) for net, found in self.opens.items()},
                                                  opens=lambda net=None: list(self.opens.get(net, [])))
        self.classes = {"nets": {"GND": {"class": "ground"}, "+5V": {"class": "power"}}}

    def candidate(self) -> Path:
        named = [call for call in self.run_.calls if call[0] == "candidate"]
        self.assertEqual(len(named), 1)
        self.assertIs(named[0][2], True)                     # unchanged: no judge is needed for it
        return named[0][1]

    def test_it_goes_back_with_the_rows_of_the_connections_it_lacked_when_the_run_began(self):
        back = deadline.AsItCame(self.run_)
        back.know(self.board, self.connectivity, self.classes, 9)
        self.opens.clear()                                   # the router has laid copper since: what was READ is what counts
        self.assertEqual(back(dict(self.RECORD)), 1)
        rows = self.run_.open_nets
        self.assertEqual([(row["net"], row["class"], row["end_a"], row["end_b"], row["gap_mm"]) for row in rows],
                         [("+5V", "power", "C1.1", "U1.8", 9.0), ("GND", "ground", "C2.2", "U1.3", 3.0),
                          ("GND", "ground", "C1.2", "C2.2", 4.0)])
        for row in rows:                                     # each with its reason, a class of blocker and two fixes
            self.assertEqual(row["blocker"], f"{recovery.TAKEN_OFF}: {self.RECORD['said']}")
            self.assertTrue(row["blocker_class"] and row["fix_1"] and row["fix_2"])
        self.assertIn(("connections", 9, 3, ["+5V", "GND"]), self.run_.calls)
        self.assertNotIn(("checks_failed", 1), self.run_.calls)
        came = self.candidate()
        self.assertNotEqual(came, self.run_.project.pcb_path)        # a copy: the input itself is never the candidate
        self.assertEqual(came.read_bytes(), self.run_.project.pcb_path.read_bytes())
        self.assertEqual(self.run_.calls[-1], ("finish",))
        self.assertIsNone(self.run_.rows_for_open)
        facts = self.run_.facts
        self.assertEqual((facts["returned_unchanged"], facts["returned_checkpoint"], facts["checkpoint"]), (True, False, None))
        self.assertEqual(facts["deadline"], self.RECORD)

    def test_before_the_board_was_read_it_goes_back_without_rows_and_never_with_exit_code_0(self):
        back = deadline.AsItCame(self.run_)
        self.assertEqual(back(dict(self.RECORD)), 1)
        self.assertEqual(self.run_.open_nets, [])
        self.assertEqual([call[0] for call in self.run_.calls], ["checks_failed", "candidate", "finish"])
        self.assertTrue(self.run_.facts["deadline"]["rows"].startswith("not written: the deadline came before"))
        self.assertEqual(self.candidate().read_bytes(), self.run_.project.pcb_path.read_bytes())

    def test_rows_that_cannot_be_written_do_not_cost_the_board(self):
        back = deadline.AsItCame(self.run_)
        back.know(self.board, self.connectivity, self.classes, 9)
        with mock.patch.object(recovery, "open_rows", side_effect=RuntimeError("no recipe")):
            self.assertEqual(back(dict(self.RECORD)), 1)
        self.assertEqual([call[0] for call in self.run_.calls], ["checks_failed", "candidate", "finish"])
        self.assertEqual(self.run_.facts["deadline"]["rows"], "not written (RuntimeError: no recipe)")

    def test_a_connectivity_is_made_where_none_is_handed_in(self):
        back = deadline.AsItCame(self.run_)
        with mock.patch("pcbx.route.connectivity.Connectivity", return_value=self.connectivity) as made:
            back.know(self.board, None, self.classes, 9)
        made.assert_called_once_with(self.board)
        self.assertEqual(back.known["read"].by_net(), {"+5V": 1, "GND": 2})
        self.assertEqual(len(back.known["read"].opens()), 3)

    def test_a_reading_that_fails_never_costs_the_run_its_start(self):
        back = deadline.AsItCame(self.run_)

        def opens(_net=None):
            raise ValueError("a piece of copper without an anchor")

        back.know(self.board, types.SimpleNamespace(by_net=lambda: {"GND": 1}, opens=opens), self.classes, 9)
        self.assertIsNone(back.known)                        # ... `lay` goes on; and should the watch ever need it:
        self.assertEqual(back(dict(self.RECORD)), 1)
        self.assertEqual([call[0] for call in self.run_.calls], ["checks_failed", "candidate", "finish"])
        self.assertEqual(self.run_.facts["deadline"]["rows"],
                         "not written: the board's connections could not be read (ValueError: a piece of copper without an anchor)")

    def test_a_board_that_cannot_be_published_ends_as_a_run_that_failed(self):
        back = deadline.AsItCame(self.run_)

        def finish():
            raise RuntimeError("input files changed during the run")

        self.run_.finish = finish
        self.assertEqual(back(dict(self.RECORD)), deadline.EXIT_NOT_GIVEN_BACK)
        self.assertEqual(self.run_.calls[-1], ("abort", "RuntimeError", deadline.EXIT_NOT_GIVEN_BACK))


class Reached(Exception):
    """The settle went on to its own work."""


class TheSettleUnderTheWatch(unittest.TestCase):
    """`_settle` with stand-ins for what it does around its fill, its count and its judgement."""

    FILL = "KiCad's fill of the board with the copper of this run"
    COUNT = "the count of what one judgement of this board costs"

    def setUp(self):
        self.calls = []
        self.run_ = types.SimpleNamespace(options={"time_limit": 1800.0}, time_left=lambda: 500.0, log=lambda _line: None,
                                          scratch=lambda name: Path("scratch") / name, judge=self.judge)
        self.clock = route_run._Clock(self.run_)
        self.clock.reserve = 100.0
        self.state = {"clock": self.clock, "asked": 0}
        self.router = types.SimpleNamespace(laid=[object()])
        self.board = types.SimpleNamespace(path=Path("board.kicad_pcb"), copper_zones=[],
                                           save=lambda path: (self.calls.append("saved"), Path(path))[1])
        self.verdict = {"ok": True, "breaks": []}

    def judge(self, target, **named):
        self.calls.append(("judged", target, named))
        return self.verdict

    def settle(self, count=None) -> dict:
        pristine = types.SimpleNamespace(dir=Path("input"), name="board")
        items = {"tracks": ["t1"], "vias": [], "zones": []}

        def counted(*_asked):
            self.calls.append("counted")
            return True

        with mock.patch.object(route_run.kicad, "refill_zones", side_effect=lambda laid, target: self.calls.append("filled")), \
                mock.patch.object(route_run.kicad, "copy_project_context"), \
                mock.patch.object(route_run, "_sweep_before_kicad", side_effect=lambda *_asked: self.calls.append("swept")), \
                mock.patch.object(route_run.teardrops_module, "unflag", return_value=[]), \
                mock.patch.object(route_run.teardrops_module, "flag", return_value={"items": []}), \
                mock.patch.object(route_run, "_a_judgement_fits", side_effect=count or counted), \
                mock.patch.object(route_run, "_read_as_the_judge", side_effect=AssertionError("read")), \
                mock.patch.object(route_run, "_mend", return_value=None), \
                mock.patch.object(route_run, "_new_items", return_value=items):
            return route_run._settle(self.run_, self.router, self.board, pristine, None, {}, {}, {}, "jlcpcb", (), self.state)

    def left(self, settled: dict, what: str) -> None:
        said = self.state["deadline"]["said"]
        self.assertEqual(self.state["deadline"]["while"], what)
        self.assertTrue(settled["out_of_time"])
        self.assertEqual(settled["verdict"], {"ok": False, "breaks": [{"rule": "the time limit", "detail": said}]})
        self.assertEqual((settled["rounds"], self.state["asked"]), (0, 0))     # no board was judged
        self.assertEqual(self.clock.closed, said)            # no more copper is laid ...
        self.assertEqual(self.clock.left(), 0.0)

    def test_without_a_watch_the_settle_is_what_it_was(self):
        settled = self.settle()
        target = Path("scratch") / "result_0" / "board.kicad_pcb"
        self.assertEqual(self.calls[:4], ["swept", "saved", "filled", "counted"])
        self.assertEqual(self.calls[4], ("judged", target, {"new_items": {"tracks": ["t1"], "vias": [], "zones": []},
                                                            "moved_parts": (), "classes": {}, "currents": {},
                                                            "declared_regions": [], "profile": "jlcpcb", "planes": None}))
        self.assertEqual(len(self.calls), 5)
        self.assertIs(settled["verdict"], self.verdict)
        self.assertEqual((settled["rounds"], settled["out_of_time"], settled["target"]), (1, False, target))
        self.assertNotIn("deadline", self.state)
        self.assertIsNone(self.clock.closed)

    def test_a_count_that_does_not_fit_ends_the_settle_as_before(self):
        watch = self.clock.watch = Watching()

        def does_not_fit(*_asked):
            self.state["not_judged"] = "no judgement of a board with copper of this run fits the time limit"
            return False

        settled = self.settle(count=does_not_fit)
        self.assertEqual(self.calls, ["swept", "saved", "filled"])   # (no mend and no judgement behind it)
        self.assertEqual(watch.made, [self.FILL, self.COUNT])        # both were made under the watch, and came back
        self.assertTrue(settled["out_of_time"])
        self.assertEqual(settled["verdict"]["breaks"][0], {"rule": "the time limit", "detail": self.state["not_judged"]})
        self.assertNotIn("deadline", self.state)

    def test_a_fill_that_is_left_ends_the_settle_out_of_time(self):
        self.clock.watch = Watching(self.FILL)
        settled = self.settle()
        self.assertEqual(self.calls, ["swept", "saved"])     # nothing is counted, mended or judged on a fill that is not there
        self.left(settled, self.FILL)

    def test_a_count_that_is_left_ends_it_too(self):
        self.clock.watch = Watching(self.COUNT)
        settled = self.settle()
        self.assertEqual(self.calls, ["swept", "saved", "filled"])
        self.left(settled, self.COUNT)
        self.assertNotIn("not_judged", self.state)

    def test_a_judgement_that_is_left_ends_it_and_no_board_was_judged(self):
        watch = self.clock.watch = Watching(JUDGEMENT)
        settled = self.settle()
        self.assertEqual(self.calls, ["swept", "saved", "filled", "counted"])
        self.assertEqual(watch.made, [self.FILL, self.COUNT])
        self.left(settled, JUDGEMENT)
        self.assertEqual(settled["target"], Path("scratch") / "result_0" / "board.kicad_pcb")
        self.assertEqual(settled["new_items"], {"tracks": ["t1"], "vias": [], "zones": []})

    def test_a_run_whose_deadline_has_come_is_not_settled_again(self):
        self.clock.watch = Watching(JUDGEMENT)
        first = self.settle()
        del self.calls[:]
        again = self.settle()
        self.assertEqual(self.calls, [])                     # nothing is swept, saved or filled
        self.assertTrue(again["out_of_time"])
        self.assertEqual(again["verdict"], first["verdict"])
        self.assertEqual((again["rounds"], again["target"], again["longest"]), (0, None, 0.0))

    def test_under_a_watch_that_leaves_nothing_the_settle_is_what_it_was(self):
        watch = self.clock.watch = Watching()
        settled = self.settle()
        self.assertEqual(watch.made, [self.FILL, self.COUNT, JUDGEMENT])
        self.assertIs(settled["verdict"], self.verdict)
        self.assertEqual((settled["rounds"], settled["out_of_time"]), (1, False))
        self.assertNotIn("deadline", self.state)


class TheCommandLaysUnderTheWatch(unittest.TestCase):
    def test_without_a_time_limit_lay_is_called_as_it_always_was(self):
        run = types.SimpleNamespace(options={})
        with mock.patch.object(route_run, "lay", return_value={}) as lay, \
                mock.patch("pcbx.improve.on", side_effect=AssertionError("asked")):
            route_run.command(run)
        lay.assert_called_once_with(run, ended={})

    def test_with_the_switch_off_too(self):
        run = types.SimpleNamespace(options={"time_limit": 1800.0})
        with mock.patch.object(route_run, "lay", return_value={}) as lay, mock.patch("pcbx.improve.on", return_value=False):
            route_run.command(run)
        lay.assert_called_once_with(run, ended={})

    def test_with_it_lay_gets_the_watch_and_what_gives_the_board_back(self):
        run = types.SimpleNamespace(options={"time_limit": 1800.0}, time_left=lambda: 1000.0, log=lambda _line: None)
        with mock.patch.object(route_run, "lay", return_value={}) as lay, mock.patch("pcbx.improve.on", return_value=True):
            route_run.command(run)
        (asked_run,), named = lay.call_args
        self.assertIs(asked_run, run)
        self.assertEqual(sorted(named), ["ended", "watch"])
        watch = named["watch"]
        self.assertIsInstance(watch, deadline.Watch)
        self.assertIsInstance(watch.give_back, deadline.AsItCame)
        self.assertIs(watch.give_back.run, run)
        watch._thread.join(WAIT)
        self.assertFalse(watch._thread.is_alive())


if __name__ == "__main__":
    unittest.main()
