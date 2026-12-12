"""
pcbx.route.deadline - the route stage's own DEADLINE (v2's task B-321; switch V2-ROUTE-DEADLINE)

Why. `--time-limit` is kept by COUNTING: the stage holds back what its end needs, and it sizes a judgement before it
asks for one (pcbx.route.sized, B-315). A count is made once, from what was measured at that moment.
lumenpnp_mobo.route, 2026-12-08 (the CHECKER's run b315_rows, the PC loaded): one judgement was counted at 737 s with
1128 s of the limit left, it was asked - and the PC slowed after the count (one thinning took 2.1 s when it was
counted, 5.8 to 9.7 s in the minutes after). The judgement did not come back, the runner ended the process at the
limit + 60 s (INTERFACES 5.9), and the row had NO BOARD. No count mends that: nothing in the stage asks a clock INSIDE
a call - KiCad's fill, a thinning of the judge - and one such call takes a minute on a large board (the ground pour of
lumenpnp_mobo thinned once at 50 mm: 63.5 s with the PC loaded; KiCad's fill and check of that input: 97 s).

What. A WATCH: one thread beside the stage's own, begun for `pcbx route` with a time limit (pcbx.route.run.command ->
`under_watch`). It does nothing until the limit is near. Then, in this order:

  1. A CALL IS LEFT. From `near` seconds before the limit (the last twentieth of the limit, 30 s at most) a call the
     stage makes through `in_time` / `within` - KiCad's fill of the board, the count of what a judgement costs and
     the judgement itself in `_settle`; the fill and the judgement of the look and of the copy of the checkpoint:
     calls that change nothing of the stage's own board and router - is LEFT: PastTheDeadline is raised in the
     stage's thread at its next Python instruction and the call answers (False, None); one that is asked later is
     not begun. The stage then ends as it always ended out of time: with the board the judge accepted earlier (the
     checkpoint) where it has one, else with the board as it came - every row of open_nets.csv, the report, and the
     reason (run.json `deadline`).
  2. THE END IS TAKEN OVER. `over` seconds after the limit (20 s) the stage's function has still not ended - its
     thread sits in ONE call that does not come back, or its own end is too slow. The watch raises PastTheDeadline
     in that thread wherever it is (`under_watch` catches it and parks the thread for good), gives the board back
     IN ITS OWN THREAD (`AsItCame`: the board as it came, with the rows of the connections it lacks - read when the
     run began -, through Run.finish(), about 3 s) and ends the process with that exit code (os._exit: a thread
     inside a call cannot be waited for). A checkpoint is lost in this case, and only in this one.

Both moments lie inside the 60 s the runner grants after the limit, with what follows them: `near` leaves the stage's
own end its time before the watch takes over (MEASURED 2026-12-08, the PC loaded: the stage 'open connections' of a
board that goes back took 24.6 s on lumenpnp_mobo and 18.5 s on system76_launch, 31 s and 27 s to the exit), `over`
leaves the board as it came 40 s where it needs 3.

THE WATCH COUNTS AS THE RUNNER DOES - FROM THE START OF THE PROCESS (`lead_of`). The run's own clock (pcbx.run.Run)
begins only when the interpreter has started, pcbx is imported and the board is read; the runner's began when it
started the process. MEASURED 2026-12-09 on RP2040_minimal beside seven other jobs: 30 s lie between the two - a
watch on the run's clock would have taken the end over 50 s after the runner's limit, ten seconds before the
runner ends the process, and later still on a large board. So the watch's `time_left` is the run's less that lead:
its two moments come that much earlier on the run's clock, and run.json `deadline` says the lead (`lead_s`). The
stage's own planning is not touched - it holds back by its own clock, as it always did.

ONLY IN THE RUN'S OWN PROCESS (`own_process`) - and that is a FACT OF THE COMMAND LINE, not of the process's age: the
interpreter was started as `python -m pcbx route ...`, the way a runner starts a row (bench.run_benchmark). A test, a
script, a host that calls the stage from Python (`command`, `lay`) is another process's guest: its limit is counted
by the run's own clock - no lead -, calls are left as in (1), and THE END IS NEVER TAKEN OVER (2): the watch does not
end a process that is not the run's. (The CHECKER, 2026-12-09: a test with a limit of 1 s, in a test process 86.7 s
old - an age taken for a runner's lead read "86 s after the limit", gave the input back and ended the test run with
os._exit. An age says nothing about who started a process.)

What it does NOT do. It ends no call that keeps the interpreter's lock through all of that time (shapely 2 releases it
while it thins, and so does the wait for KiCad: the watch's thread runs beside both). It watches `lay` and nothing
after it: Run.finish() - the board is published there - and a second router's run (pcbx.route.backends._second) are
as they were. It is not begun for a stage that calls `lay` after placing parts (`pcbx place`, `pcbx all`): the
board as it came is not what those have to give back. And a KiCad the left call had started is not ended by it: it
ends by itself, or with the process.

With the switch off, and for a run without a time limit, there is no thread and nothing is asked: `in_time` is the
call itself.

    under_watch(run, lay, give_back, **named)   `lay(run, **named)` under the watch (pcbx.route.run.command)
    begin(run, give_back) -> Watch | None       None: no time limit (the switch is not asked), or the switch is off
    own_process()                               is this process the run's own (`python -m pcbx route ...`)?
    lead_of(run), process_created()             the seconds the run's own process had lived when the run's clock began
    in_time(state, what, call, *a, **k)         -> (True, what `call` returned) | (False, None): left, or not begun;
                                                state["deadline"] says it and the clock is closed (no more copper)
    within(state, what, call, *a, **k)          -> what `call` returned; raises Left where in_time answers False
    left_verdict(state)                         the verdict of a settle whose fill or judgement was left
    ended_on_it(settled, verdict), said(settled)   did the run's last settle end so; the sentence of report.md
    AsItCame(run)                               `give_back`: .know(...) in the stage's thread before any copper,
                                                called by the watch in its own - the exit code of Run.finish()
"""
from __future__ import annotations

import ctypes
import os
import shutil
import sys
import threading
import time
from types import SimpleNamespace
from typing import Callable, Dict, List, Optional, Tuple

SWITCH = "V2-ROUTE-DEADLINE"
NEAR_SHARE = 0.05               # ASSUMED: a call is left in the last twentieth of the limit (3 s of `--time-limit 60`) ...
NEAR_MOST_S = 30.0              # ... and 30 s before it at most: what the stage's own end took on the two largest boards
#                                 with the PC loaded (MEASURED 2026-12-08: 24.6 s and 18.5 s in the stage, 31 s and 27 s to
#                                 the exit). No row of the floor ends this near its limit (the nearest: 64 s before it)
OVER_S = 20.0                   # ASSUMED: the end is taken over this long after the limit. The runner ends the process 60 s
#                                 after it (INTERFACES 5.9; bench.run_benchmark.GRACE_S): 40 s are left for a board as it
#                                 came, which takes about 3 s - and for Run.finish() of a stage that ended by itself
POLL_S = 0.25                   # how often the watch looks once the limit is near ...
IDLE_S = 60.0                   # ... and before that (it wakes for the moment the limit is near, whatever this says)
LOCK_WAIT_S = 2.0               # how long the watch waits for its own lock before it takes the end over without it
OWN_ENTRY = "pcbx.__main__"     # the interpreter's entry in a run's own process: `python -m pcbx <command> ...`
OWN_COMMAND = "route"           # ... and the command the watch is for
EXIT_NOT_GIVEN_BACK = 4         # pcbx.run.EXIT_BUG: the board could not be given back either (error.txt says why)


class PastTheDeadline(BaseException):
    """Raised by the watch IN THE STAGE'S THREAD: the call it is in is left (`Watch.within` answers False), or - once
    the watch has taken the end over - the thread is to stop where it is (`under_watch` parks it). No Exception: the
    `except Exception` of a judge, of a look, of a run that ends with exit code 4 does not take it for a failure."""


class Left(Exception):
    """A call under the watch was left at the stage's deadline, or was not begun (`within`). An ordinary exception:
    who made the call treats it as he treats any failure of that call (a look that could not be made costs its
    seconds and nothing else)."""


def _raise_in(thread: int, exception: Optional[type]) -> bool:
    """Raise `exception` (a class) in the thread with the identity `thread` at its next Python instruction; None takes
    back one that was raised there and has not been met yet. -> True where exactly one thread was told."""
    told = ctypes.pythonapi.PyThreadState_SetAsyncExc(ctypes.c_ulong(thread),
                                                      None if exception is None else ctypes.py_object(exception))
    if told > 1:                                             # more than one thread under one identity: never seen -
        ctypes.pythonapi.PyThreadState_SetAsyncExc(ctypes.c_ulong(thread), None)       # nobody is told
        return False
    return told == 1


def process_created() -> Optional[float]:
    """When this process was created, in the seconds of time.time(); None where it cannot be read (pcbx.route.run.
    working_set_mb reads the process's memory the same way)."""
    try:
        if sys.platform == "win32":
            import ctypes.wintypes
            kernel = ctypes.WinDLL("kernel32")
            kernel.GetCurrentProcess.restype = ctypes.wintypes.HANDLE
            kernel.GetProcessTimes.argtypes = [ctypes.wintypes.HANDLE] + [ctypes.POINTER(ctypes.wintypes.FILETIME)] * 4
            created, ended, in_kernel, in_user = (ctypes.wintypes.FILETIME() for _ in range(4))
            if not kernel.GetProcessTimes(kernel.GetCurrentProcess(), ctypes.byref(created), ctypes.byref(ended),
                                          ctypes.byref(in_kernel), ctypes.byref(in_user)):
                return None
            ticks = (created.dwHighDateTime << 32) | created.dwLowDateTime     # 100 ns since 1601-01-01
            return ticks / 1e7 - 11644473600.0
    except Exception:                                        # noqa: BLE001
        return None
    return None


def own_process(main=None, argv: Optional[List[str]] = None) -> bool:
    """IS THIS PROCESS THE RUN'S OWN - started as `python -m pcbx route ...`, the way a runner starts a row
    (bench.run_benchmark)? A fact of the command line: the interpreter's entry (`__main__`) is pcbx's own and the
    command it was given is `route`. A test, a script, a host that calls the stage from Python is not - however young
    the process is. (`main`, `argv`: sys.modules["__main__"] and sys.argv.)"""
    try:
        main = sys.modules.get("__main__") if main is None else main
        argv = sys.argv if argv is None else argv
        entry = getattr(getattr(main, "__spec__", None), "name", None)
        command = next((str(word) for word in list(argv)[1:] if not str(word).startswith("-")), None)
        return entry == OWN_ENTRY and command == OWN_COMMAND
    except Exception:                                        # noqa: BLE001
        return False


def lead_of(run, created: Callable[[], Optional[float]] = process_created, now: Callable[[], float] = time.time,
            own: Callable[[], bool] = own_process) -> float:
    """The seconds the run's own process had lived when the run's clock began. A RUNNER COUNTS THE LIMIT FROM THE START
    OF THE PROCESS (bench.run_benchmark ends it at the limit + 60 s of ITS clock); the run's own clock begins only when
    the interpreter has started, pcbx is imported and the board is read (pcbx.run.Run.start) - 30 s on a small board
    with the PC loaded (MEASURED 2026-12-09, RP2040_minimal beside seven jobs). The watch counts as the runner does: its
    two moments come this much earlier on the run's clock. 0.0 in a process that is not the run's own (`own_process` -
    its age is no lead, whatever it is) and where the process's creation cannot be read."""
    try:
        if not own():
            return 0.0
        born = created()
        if born is None:
            return 0.0
        lead = (now() - float(run.seconds())) - float(born)
    except Exception:                                        # noqa: BLE001
        return 0.0
    return lead if lead > 0.0 else 0.0


def _when(left: float) -> str:
    return f"{left:.0f} s before the time limit" if left >= 0.0 else f"{-left:.0f} s after the time limit"


class Watch:
    """The watch of ONE run. `time_left()` -> the seconds of the limit that are left (negative after it);
    `give_back(record)` -> an exit code: called in the watch's thread when it takes the end over; `limit`: the time
    limit, seconds; `log(line)`. `near` / `over`: the two moments, seconds before and after the limit; `end(code)`:
    what ends the process (os._exit; a test hands in its own). `takes_over` False: the process is not the run's own
    (`own_process`) - calls are left, the end is never taken over and nothing is ended.
        told        None, or the first call that was left or not begun: {"said", "while", "begun", "left_s", "limit_s"}
        taken_over  None, or what `give_back` was handed: {"said", "while", "taken_over": True, "left_s", "limit_s",
                    "first": `told`}
    PastTheDeadline is raised by the watch alone, never by hand: at most once to leave a call (taken back where the
    call came back first) and ONCE to stop the stage's thread when the end is taken over. A thread that learns of the
    take-over in any other way parks itself (`within`, `end`), so that one exception is all `under_watch` ever has to
    catch."""

    def __init__(self, time_left: Callable[[], float], give_back: Callable[[dict], int], limit: float,
                 log: Optional[Callable[[str], None]] = None, near: Optional[float] = None, over: float = OVER_S,
                 poll: float = POLL_S, idle: float = IDLE_S, end: Callable[[int], None] = os._exit, lead: float = 0.0,
                 takes_over: bool = True):
        self.time_left = time_left
        self.give_back = give_back
        self.limit = float(limit)
        self.near = min(NEAR_MOST_S, NEAR_SHARE * self.limit) if near is None else float(near)
        self.over = float(over)
        self.lead = float(lead)                              # `time_left` is the runner's: this much less than the run's own
        self.takes_over = bool(takes_over)                   # False: a guest in another's process - nothing is ever ended
        self.told: Optional[dict] = None
        self.taken_over: Optional[dict] = None
        self._log = log or (lambda _line: None)
        self._poll, self._idle = float(poll), float(idle)
        self._end = end
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._in: Optional[str] = None                       # the call under the watch the stage's thread is in
        self._raised = False                                 # PastTheDeadline was raised for it and has not been met
        self._stage: Optional[int] = None                    # the identity of the stage's thread
        self._thread: Optional[threading.Thread] = None

    # ------------------------------------------------------------------------------------ the stage's thread
    def start(self) -> "Watch":
        """Called in the stage's thread: THAT thread is the one the watch tells."""
        self._stage = threading.get_ident()
        self._thread = threading.Thread(target=self._watch, name="pcbx route: the stage's deadline", daemon=True)
        self._thread.start()
        return self

    def within(self, what: str, call: Callable, *args, **kwargs) -> Tuple[bool, object]:
        """`call(*args, **kwargs)` under the watch - a call that changes nothing of the stage's own board and router.
        -> (True, what it returned); (False, None) where the limit was near: the call was left when that moment came
        (`told["begun"]` true), or it was asked after it and was not begun. A call that comes back just as it is being
        left keeps what it returned."""
        if self.taken_over is not None:                      # the end is the watch's: this thread does nothing more
            self.park()
        if self._is_near():
            self._tell(what, begun=False)
            return False, None
        try:
            with self._lock:
                self._in = what
            try:
                result = call(*args, **kwargs)
            finally:
                with self._lock:                             # from here on the watch raises nothing for this call ...
                    self._in = None
                    if self._raised and self.taken_over is None:
                        self._raised = False                 # ... and what it raised and this thread has not met yet is
                        _raise_in(self._stage, None)         # taken back (never the one that takes the end over)
        except PastTheDeadline:
            with self._lock:
                self._in = None
                taken = self.taken_over is not None
                if not taken:
                    self._raised = False
            if taken:                                        # not this call alone: the whole end
                self.park()
            self._tell(what, begun=True)
            return False, None
        if self.taken_over is not None:
            self.park()
        return True, result

    def end(self) -> None:
        """The stage's function has ended - its candidate is named, or it failed in a way of its own: nothing more is
        watched. Where the watch has taken the end over, this thread is parked instead: the process ends with what the
        watch gives back."""
        with self._lock:
            if self.taken_over is None:
                self._stop.set()
                return
        self.park()

    def park(self) -> None:
        """Never returns: this thread does nothing more until the watch has ended the process."""
        while True:
            try:
                time.sleep(0.5)
            except PastTheDeadline:                          # (raised once more: it is where it should be)
                pass

    def _counted(self) -> str:
        return "" if self.lead <= 0.0 else (f" (counted as a runner counts it, from the start of the process: {self.lead:.0f} s "
                                            f"before the run's own clock)")

    def _is_near(self) -> bool:
        left = self.time_left()
        return left is not None and left <= self.near

    def _tell(self, what: str, begun: bool) -> None:
        if self.told is not None:
            return
        left = float(self.time_left())
        said = (f"{what} had not come back {_when(left)} of {self.limit:g} s{self._counted()} and was left there" if begun else
                f"{what} was not begun: {_when(left)} of {self.limit:g} s{self._counted()} nothing that can take long is "
                f"begun any more")
        self.told = {"said": said + " (the stage's deadline, V2-ROUTE-DEADLINE)", "while": what, "begun": bool(begun),
                     "left_s": round(left, 1), "limit_s": self.limit, "lead_s": round(self.lead, 1)}
        self._log(f"the time limit: {self.told['said']} - nothing that was not judged is published")

    # ------------------------------------------------------------------------------------ the watch's own thread
    def _watch(self) -> None:
        while True:                                          # until the limit is near: nothing
            left = self.time_left()
            if left is None:
                return
            if left <= self.near:
                break
            if self._stop.wait(max(min(left - self.near, self._idle), 0.01)):
                return
        while True:                                          # 1. near the limit: the call the stage's thread is in is left
            left = float(self.time_left())
            if left <= -self.over:
                break
            if self._lock.acquire(timeout=self._poll):       # (the watch never waits for the stage's thread for good)
                try:
                    if self._stop.is_set():
                        return
                    if self._in is not None and not self._raised:
                        self._raised = _raise_in(self._stage, PastTheDeadline)
                finally:
                    self._lock.release()
            if self._stop.wait(max(min(self._poll, left + self.over), 0.01)):
                return
        if not self.takes_over:                              # a process that is not the run's own is never ended: the stage's
            return                                           # thread ends when its call comes back - every later one is not begun
        held = self._lock.acquire(timeout=LOCK_WAIT_S)       # 2. `over` seconds after it: the end is taken over - with
        try:                                                 # the lock or, where it is not given, without it
            if self._stop.is_set():
                return                                       # (the stage ended this very moment: its end stands)
            left = float(self.time_left())
            inside = self._in or (self.told or {}).get("while")
            record = {"said": f"the stage had not ended {_when(left)} of {self.limit:g} s{self._counted()}"
                              + (f" ({inside} had not come back)" if self._in else "")
                              + ": the board goes back as it came (the stage's deadline, V2-ROUTE-DEADLINE)",
                      "while": inside, "taken_over": True, "left_s": round(left, 1), "limit_s": self.limit,
                      "lead_s": round(self.lead, 1), "first": dict(self.told) if self.told else None}
            self.taken_over = record
            _raise_in(self._stage, PastTheDeadline)          # wherever that thread is: `under_watch` parks it
        finally:
            if held:
                self._lock.release()
        code = EXIT_NOT_GIVEN_BACK
        try:
            self._log(f"the time limit: {record['said']}")
            code = int(self.give_back(dict(record)))
        except BaseException as error:                       # noqa: BLE001 - whatever it is, the process ends here
            try:
                self._log(f"the board could not be given back at the deadline ({type(error).__name__}: {str(error)[:200]})")
            except Exception:                                # noqa: BLE001
                pass
        for stream in (sys.stdout, sys.stderr):
            try:
                stream.flush()
            except Exception:                                # noqa: BLE001
                pass
        self._end(code)


def begin(run, give_back: Callable[[dict], int]) -> Optional[Watch]:
    """The watch of `run`, begun in the calling thread - or None: the run has no time limit (the switch is not even
    asked), or the switch is off. In a process that is not the run's own (`own_process`) the watch counts by the
    run's clock and takes nothing over: no host is ended by it."""
    limit = run.options.get("time_limit")
    if not limit:
        return None
    from .. import improve
    if not improve.on(SWITCH):
        return None
    own = own_process()                                      # a fact of the command line: `python -m pcbx route ...`
    lead = lead_of(run) if own else 0.0                      # there the watch counts as the run's runner does ...
    return Watch(lambda: run.time_left() - lead, give_back, float(limit), log=run.log, lead=lead, takes_over=own).start()


def under_watch(run, lay: Callable, give_back: Callable[[dict], int], **named):
    """`lay(run, **named)` under the watch of the stage's deadline - with `watch=` handed to it. Without a watch: the
    call as it always was. -> what `lay` returned; where the watch has taken the end over this never returns."""
    watch = begin(run, give_back)
    if watch is None:
        return lay(run, **named)
    try:
        try:
            summary = lay(run, watch=watch, **named)
        except PastTheDeadline:
            raise
        except BaseException:                                # it failed in a way of its own: nothing more is watched
            watch.end()
            raise
        watch.end()
        return summary
    except PastTheDeadline:                                  # raised ONCE by the watch when it takes the end over - in `lay`,
        watch.park()                                         # or at the very call of `end`: this thread does nothing more


def in_time(state: dict, what: str, call: Callable, *args, **kwargs) -> Tuple[bool, object]:
    """`call(*args, **kwargs)` under the watch the stage's clock carries (`state["clock"].watch`; none: the call
    itself, as it always was). -> (True, what it returned), or (False, None): the limit was near and the call was left,
    or not begun. Then state["deadline"] has the watch's record (run.json `deadline`) and the clock is closed - no
    more copper is laid; every later call under the watch answers (False, None) at once."""
    clock = state.get("clock")
    watch = getattr(clock, "watch", None)
    if watch is None:
        return True, call(*args, **kwargs)
    came, result = watch.within(what, call, *args, **kwargs)
    if not came and not state.get("deadline"):
        state["deadline"] = dict(watch.told)
        clock.closed = state["deadline"]["said"]
    return came, result


def within(state: dict, what: str, call: Callable, *args, **kwargs):
    """As `in_time`, for a caller that treats a call that was left as any failure of it: -> what `call` returned;
    raises Left."""
    came, result = in_time(state, what, call, *args, **kwargs)
    if not came:
        raise Left(state["deadline"]["said"])
    return result


def left_verdict(state: dict) -> dict:
    """The verdict a settle ends with when its fill or its judgement was left: no board was judged."""
    return {"ok": False, "breaks": [{"rule": "the time limit", "detail": state["deadline"]["said"]}]}


def ended_on_it(settled: dict, verdict: dict) -> bool:
    """Did the run's LAST settle end on the deadline - its fill or its judgement was left, or it was not begun because a
    call had been left before (`left_verdict`)? Not so where the last board was judged and a later call alone was
    left (the copy of the checkpoint, the one judgement of the spokes): then the judge's own word stands."""
    record = settled.get("deadline")
    breaks = verdict.get("breaks") or []
    return bool(record) and not verdict.get("ok") and bool(breaks) and breaks[0].get("detail") == record["said"]


def said(settled: dict) -> str:
    """The sentence of report.md ("The judge") for a run whose last settle ended on the deadline (`ended_on_it`)."""
    checkpoint = settled.get("checkpoint") if settled.get("fell_back") else None
    if checkpoint:
        return (f"{settled['deadline']['said']}: the result is the board the judge accepted at judgement "
                f"{checkpoint['judgement']} ({checkpoint.get('when') or 'after the critical nets'}, {checkpoint['items']} items)")
    return f"{settled['deadline']['said']}: the input is returned without the copper of this run"


class _Read:
    """The open connections of a board AS THEY WERE READ ONCE - what pcbx.route.recovery.open_rows asks of a
    connectivity (`by_net`, `opens`). The router's own connectivity follows the copper it lays; this does not."""

    def __init__(self, connectivity):
        self._by_net: Dict[str, int] = dict(connectivity.by_net())
        self._opens: Dict[str, List[dict]] = {net: list(connectivity.opens(net)) for net in self._by_net}

    def by_net(self) -> Dict[str, int]:
        return dict(self._by_net)

    def opens(self, net: Optional[str] = None) -> List[dict]:
        if net is not None:
            return list(self._opens.get(net, []))
        return [entry for name in self._opens for entry in self._opens[name]]


class AsItCame:
    """`give_back` of the watch for `pcbx route`: THE BOARD AS IT CAME, published through Run.finish() by a thread
    that is not the stage's. What it needs of the board is read by `know` in the stage's own thread before any copper
    of the run is laid; called before that (the deadline came while the input was still being read), the board goes
    back without rows and the run counts one failed check - never exit code 0 for a board nothing is known of."""

    def __init__(self, run):
        self.run = run
        self.known: Optional[dict] = None
        self.unread = "the deadline came before the stage had read the board's connections"

    def know(self, board, connectivity, classes: Optional[dict], total: int) -> None:
        """`board`: KiCad's fill of the run's INPUT as a Board; `connectivity`: its connectivity as it is NOW, with no
        copper of the run (None: made here); `total`: the connections the netlist needs. What the watch may need one
        day never costs the run its start: a reading that fails is said in the rows' place (`unread`)."""
        try:
            if connectivity is None:
                from .connectivity import Connectivity
                connectivity = Connectivity(board)
            self.known = {"board": board, "read": _Read(connectivity), "classes": classes, "total": int(total)}
        except Exception as error:                           # noqa: BLE001
            self.known, self.unread = None, f"the board's connections could not be read ({type(error).__name__}: {str(error)[:160]})"

    def __call__(self, record: dict) -> int:
        try:
            return self._give(dict(record))
        except BaseException as error:                       # noqa: BLE001 - the process ends after this, whatever it was
            return int(self.run.abort(error, EXIT_NOT_GIVEN_BACK).exit_code)

    def _give(self, record: dict) -> int:
        from . import recovery as recovery_module
        run, known, rows = self.run, self.known, None
        run.open_nets = []                                   # whatever rows the stage had written: the result is the input
        run.rows_for_open = None                             # ... and nothing more is asked of the stage for it
        if known is not None:
            try:
                reasons = {net: f"{recovery_module.TAKEN_OFF}: {record['said']}" for net in known["read"].by_net()}
                rows = recovery_module.open_rows(SimpleNamespace(board=known["board"], results={}, held={}), known["classes"],
                                                 None, connectivity=known["read"], reasons=reasons)
            except Exception as error:                       # noqa: BLE001 - a board without rows is still a board
                record["rows"] = f"not written ({type(error).__name__}: {str(error)[:160]})"
        if rows is None:
            record.setdefault("rows", f"not written: {self.unread}")
            run.checks_failed(1)
        else:
            for row in rows:
                run.open_net(row["net"], row["class"], row["gap_mm"], row["end_a"], row["end_b"], row["layer_a"], row["layer_b"],
                             row["blocker_class"], row["blocker"], row["fix_1"], row["fix_1_cost"], row["fix_2"], row["fix_2_cost"],
                             tries=row["tries"])
            by_net = known["read"].by_net()                  # (the nets as the rows name them: Run.finish holds one against
            run.connections(known["total"], sum(by_net.values()), sorted({row["net"] for row in rows}))      # the other)
        came = run.scratch("as_it_came") / run.project.pcb_path.name
        shutil.copyfile(run.project.pcb_path, came)          # a copy of the input itself: byte for byte, whatever the stage did
        for key in recovery_module.CUT_FACTS:                # B-336: cuts the stage read on a board of its own are none of
            run.facts.pop(key, None)                         # the board as it came
        run.fact(returned_unchanged=True, returned_checkpoint=False, checkpoint=None, deadline=record)
        run.candidate(came, unchanged=True)
        return int(run.finish().exit_code)
