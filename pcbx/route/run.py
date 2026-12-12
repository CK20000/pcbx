"""
pcbx.route.run - `python -m pcbx route <project>` end to end (task B-305; swarm/INTERFACES.md 3, 5.6, 7).

    command(run)                                        the stage (cli.STAGES["route"]): works on run.work, a COPY
    lay(run, moved_parts=(), laid=None)                 the same for a stage that placed parts first (`pcbx all`); the
                                                        copper its blocks brought along is copper of this run (`laid`)
    route(project_copy, classes, rules, options) -> RunResult      from Python (pcbx.route.route)

What the stage does, in this order:
  1. classes, currents, layer plan and rules of the copy (pcbx.classify, pcbx.rules) - written to the run folder -
     and the net classes / custom rules of pcbx into the copy's project files (they are published with the result);
  2. KiCad fills and checks the input the way the judge will (pcbx.gate.before_state): the router reads from that
     fill what the pours already join, which thermal spokes it must leave free, and where the supply regions and
     planes of the inner layers are (ACCEPTANCE_NOTES N-021). Every fill of the stage is made under the rules of
     the INPUT project - the rules the result is judged under; the router itself obeys the rules of the copy, which
     ask for the same or more. A text of the board on a copper layer is kept clear by its letters, as KiCad draws
     and checks them, not by the box round them (task C-702, `_letters`). On that fill the stage also measures
     which of the ground planes its layer plan relies on it can PROMISE the judge (pcbx.rules.planes.commitment,
     `commitment` of layer_plan.json): every judgement of the run is asked with them - a promised layer has to be
     a ground plane on the result and frees nothing (owner's rulings D-190 / D-194, task B-317). What KiCad ADDED
     to the board when it loaded it - the properties a footprint of an older file lacks, each under a random uuid -
     gets a uuid of its own on the stage's copy of that fill, so that the same input and the same edits end with
     the same bytes (task B-333, `_own_identities`);
  3. the copper the input brings along is protected: the router only ever takes up what it laid itself;
  4. the critical nets, in their order, locked (pcbx.route.critical) - and then the judge is asked for the first time
     (steps 6 to 7 below, once): what it refuses of them is taken off while there is time, the board it accepts is
     the CHECKPOINT the run can fall back to, and the time that judgement took sets what is held back for the end;
  5. the other nets: the own router (pcbx.route.backends.own.lay: short nets first, then the retry list - again, a
     neck at the pad, rip-up of what lies across the way) - or the backend named with --backend on a copy of the
     board as it is then, with the critical nets protected; what it leaves open goes to the own router's retry list;
     with a time limit and a checkpoint, behind the switch L-724 (task B-350): when the time left for copper has fallen
     to LOOK_AT rounds of the checkpoint's judgement, the board AS IT STANDS is judged once, on a copy (THE LOOK,
     `_left_with_a_look` / `_look`) - the run's copper is not touched. A board the judge accepts there is the
     checkpoint from then on, and the time THAT judgement took sets what is held back for the end;
  6. teardrop flags on the pads and vias the new signal tracks end on (HR-MFG-04, pcbx.route.teardrops);
  7. KiCad fills the board and the JUDGE is asked (pcbx.run.Run.judge - the hard-rule gate of the checker). Copper
     the judge refuses is taken off again - but a pad KiCad calls starved (HR-OUT-03) first gets a track to its pour
     that KiCad counts as a spoke (`_spokes`, pcbx.place.mend) - the piece, from pad to pad, of the copper the judge
     names (`_pieces_of`);
     for an open net the piece KiCad's report names (pcbx.route.backends._adopt); else the nets the judge names - and
     the judge is asked again: a refused candidate costs connections, not the whole result. A board that is refused
     to the end (no time for another judgement, or SETTLE_ROUNDS used up) is not published: the result is then the
     checkpoint of step 4 - the best state the judge accepted - and only without one the board as it came;
  8. what is still open is counted on the fill that was judged (pcbx.route.connectivity - KiCad's own count, also
     where KiCad's report stops at 499 entries) and every open connection gets its row in open_nets.csv with
     blocker class and two fixes (HR-OUT-04);
  9. the candidate goes to pcbx.run.Run.finish: published with report.md, run.json, the CSVs and the pictures.

`--time-limit` is kept: a share of it is held back for the last fill, the judge and the report (measured on the
check of the input), the copper is laid in the rest, and the best state reached is written.
`--nets a,b` lays only these nets. `--backend NAME` (default: own) - an unknown name is exit code 2.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import sys
import threading
import time
from pathlib import Path
from typing import Callable, Dict, Iterable, List, Optional, Sequence, Set, Tuple

from .. import classify as classify_module, gate as gate_module, kicad, layerplan as layerplan_module, rules as rules_module
from ..board import Board
from ..designrules import Rules
from ..project import Project
from ..rules import currents as currents_module, planes as planes_module
from ..run import InputError, Run, sha256_of, write_json
from . import grid as grid_module, power as power_module, recovery as recovery_module, ripup as ripup_module, teardrops as teardrops_module
from .core import Router, plane_losses
from .critical import route_critical
from . import deadline as deadline_module          # B-321 (switch V2-ROUTE-DEADLINE): the stage's own deadline

DEFAULT_BACKEND = "own"         # which backend lays the general nets by default is decided from full benchmarks (task K-301)
# B-365 (BUILDER-B; behind L-761): where the plan gives the board two signal layers beside planes and the row names no
# router, the general nets go to this router - WITH ITS OWN PASSES AND ITS OWN GUARDS, as a row that names it has
# them; then the own retry list, with the look for its end (`_flow_by_the_plan`). Two forms before this one asked more
# of the router, and their own rows spoke against both (2026-12-06): held to its first pass it left 57 connections
# more open and the list won 36 back (43.584, D-424); with the guard under the fast tracks as wide as the ground
# zone's clearance asks (`guard_zone_clearance`, an option of the backends that stays, off) its first pass left 11
# more open and its second made the board worse (44.236, D-428) - the row of the night that named it had 48.55
FLOW_BACKEND = "fastroute"
FLOW_SETTINGS = {}                 # nothing is asked of the router beyond its own settings (D-424, D-428)
FLOW_NEEDS = ("L-702", "L-724", "L-762")     # the judge's question at the adoption, the look, the edge as the file has it
SETTLE_ROUNDS = 5               # how often refused copper is taken off and the judge is asked again
MEND_ROUNDS = 3                 # how often nets the fill left open are joined again before the judge is asked
READ_ROUNDS = 3                 # ASSUMED (B-303R): how often one settle reads KiCad's fill as the judge will read it, and
#                                 takes copper back for it, before the judge is asked
WAY_ITEMS = 2                   # ASSUMED (B-303R): for a way through a pour that got narrower, the nearest pieces of copper
#                                 that go at one reading (what reaches a side on rings: all the copper within the rings)
CRITICAL_SHARE = 0.5            # of the time for copper: the critical nets may use this much, the rest is for the others
BACKEND_SHARE = 0.75            # of what is left then: an external backend gets this much, the retry list the rest
BACKEND_DEFAULT_S = 900.0       # an external backend without --time-limit
EARLY_WORTH = 4.0               # ASSUMED: the judge is asked after the critical nets only when the time left for copper is
#                                 this many checks of the input (KiCad's fill and DRC) or more
# B-350 (L-724), THE LOOK: one judgement of the board as it stands while the other nets are still being laid, counted
# in rounds of the checkpoint's judgement (`_left_with_a_look`, `_look`)
LOOK_AT = 6.0                   # ASSUMED: its ONE moment is the first asking of the clock with this many of them or fewer left
LOOK_NOT_BEFORE = 2.0           # ASSUMED: ... and it is made only if the other nets have then been laid for this many of them
LOOK_ROOM = 2.0                 # ASSUMED: ... and this many are still left for copper (the look is paid out of them)
LOOK_REFUSED = 4.5              # ASSUMED: held back after a look the judge REFUSED: 30 s and this many rounds of the look's own
#                                 judgement - the last judgement and two answers to it; an accepted one asks for 3 (_Clock.learn)
# Memory (coordinator's rule D-148 of v1: a process that passes 3 GB is ended, and the engine itself needs the bound). The
# bound by construction is the cell of the fields (pcbx.route.core.grid_step: about 1.3 GB on the largest board). This
# is the second line: above this working set the stage lays no more copper and settles what it has, like a time limit.
# v2 has NO MEMORY RULE (the owner's order, swarm/DECISIONS.md D-004; task B-010): behind NO_MEMORY_BOUND the working
# set is measured for the report and never acted on - the stage is bounded by its time alone.
MEMORY_LIMIT_MB = 2500.0        # ASSUMED margin below the 3 GB of D-148; environment PCBX_MEMORY_LIMIT_MB overrides it
NO_MEMORY_BOUND = "V2-NO-MEMORY-BOUND"       # the switch of B-010 (pcbx.route.grid has the same name for the cell)
LIVE_EVERY_S = 60.0             # B-807: the page's live picture - the board as the router has it, written this often
LIVE_FOLDER = "route_live"      # ... into <out>/work/pcbx_out/route_live/<stem>.kicad_pcb (scratch: never a result)
LIVE_WATCH_S = 15.0             # ... and a watch thread looks this often whether the router has asked the clock lately
# hard rules whose breaks KiCad's report or the fill explains item by item: BUILDER-B's adoption gate names the copper
DRC_RULES = ("HR-OUT-02", "HR-OUT-03", "HR-SI-07", "HR-SI-08", "HR-MFG-01", "HR-MFG-02", "HR-MFG-03", "HR-MFG-05")
_NAME_CHARS = r"[\w/+\-~{}().#$]"


def working_set_mb(peak: bool = False) -> Optional[float]:
    """The physical memory (MB) this process holds now (`peak`: the most it ever held); None where it cannot be read."""
    try:
        if sys.platform == "win32":
            import ctypes
            import ctypes.wintypes

            class Counters(ctypes.Structure):
                _fields_ = [("cb", ctypes.wintypes.DWORD), ("PageFaultCount", ctypes.wintypes.DWORD),
                            ("PeakWorkingSetSize", ctypes.c_size_t), ("WorkingSetSize", ctypes.c_size_t),
                            ("QuotaPeakPagedPoolUsage", ctypes.c_size_t), ("QuotaPagedPoolUsage", ctypes.c_size_t),
                            ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t), ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                            ("PagefileUsage", ctypes.c_size_t), ("PeakPagefileUsage", ctypes.c_size_t)]
            counters = Counters()
            counters.cb = ctypes.sizeof(Counters)
            kernel, psapi = ctypes.WinDLL("kernel32"), ctypes.WinDLL("psapi")
            kernel.GetCurrentProcess.restype = ctypes.wintypes.HANDLE
            psapi.GetProcessMemoryInfo.argtypes = [ctypes.wintypes.HANDLE, ctypes.POINTER(Counters), ctypes.wintypes.DWORD]
            if not psapi.GetProcessMemoryInfo(kernel.GetCurrentProcess(), ctypes.byref(counters), counters.cb):
                return None
            return (counters.PeakWorkingSetSize if peak else counters.WorkingSetSize) / (1024.0 * 1024.0)
        import resource
        most = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss       # the peak, not the present value: the careful side
        return most / (1024.0 * 1024.0) if sys.platform == "darwin" else most / 1024.0
    except Exception:
        return None


def _cell(run: Run, board: Board, clock: "_Clock", made: tuple) -> float:
    """B-010: the cell (mm) of the stage's fields. NO_MEMORY_BOUND off: v1's - 0.05 mm, doubled until the fields fit
    the cell budget of memory. On: chosen by TIME alone (pcbx.route.grid.grid_step) - 0.05 mm on every board
    without a time limit and on every board of the proven size, a coarser one only where the run's time limit does
    not hold the passes of the search the fine cell asks for. THE TIME IS THE RUN'S OWN LIMIT (--time-limit), a
    number of the command line - not what the clock has left at this moment: the same board under the same limit
    gets the same cell in every run, however long the steps before took (swarm/DECISIONS.md D-034: only the row's
    outer limit is a clock; nothing inside a result is counted in seconds that were measured). The three numbers of
    the estimate are read from the registry (`grid.*`, pcbx.route.values; the owner's value lies above them) where
    every other caller of the grid reads them (pcbx.route.grid.numbers / run_limit: the placer's router of a block,
    the fan-out, a region - ONE cell for everything a run builds on a board), and a cell coarser than 0.05 mm is
    said in the log with the numbers that asked for it. `made`: (project, classes, currents, plan, rules, profile)
    of the stage; its project names the owner's file."""
    from .. import improve
    if not improve.on(NO_MEMORY_BOUND):
        return grid_module.grid_step(board)
    numbers = grid_module.numbers(made[0])                  # of the stage's project: the registry's, the owner's above
    seconds = grid_module.cell_limit(run)                   # its own --time-limit; a second run: its first run's
    cell = grid_module.grid_step(board, seconds=1.0e9 if seconds is None else seconds,      # (1e9: this run has no limit)
                                 passes=numbers["passes"], search_s=numbers["search_s"], exponent=numbers["exponent"])
    if cell > grid_module.GRID_STEP_MM + 1e-9:
        fine = grid_module.cell_layers(board, grid_module.GRID_STEP_MM)
        count = grid_module.connections_of(board)
        one = grid_module.pass_seconds(fine, count, numbers["search_s"], numbers["exponent"])
        run.log(f"route: the cell of the fields is {cell:g} mm, not {grid_module.GRID_STEP_MM:g} mm - chosen by TIME alone "
                f"(B-010, no memory bound): one plain pass of the search over {count} connections on {fine / 1e6:.1f} M "
                f"cell-layers takes about {one:.0f} s at the fine cell, the copper of a stage takes {numbers['passes']:g} of "
                f"them or more, and the run's time limit is {seconds:.0f} s"
                + (" (the limit of the run that started this one as its second run)"
                   if os.environ.get(grid_module.CELL_LIMIT_ENV, "").strip() else ""))
    return cell


class _Clock:
    """The time for laying copper: --time-limit less what the end of the run needs (the last fill, the judge with
    KiCad's DRC and the checks, the report). Without a limit there is no end. v1: the clock also ends the laying of
    copper when the process holds more memory than MEMORY_LIMIT_MB (`memory_over`): the stage then settles what it
    has - a result with open connections, not a PC without memory. v2 (NO_MEMORY_BOUND, B-010): there is no limit
    (`memory_limit` None) - `memory_over` reads what the process holds for the report and always answers no."""

    def __init__(self, run: Run):
        self.run = run
        self.reserve = 0.0
        self.check_seconds = 0.0                          # what KiCad's fill and DRC of the input took (hold_back)
        self.critical_until: Optional[float] = None
        from .. import improve
        self.memory_limit: Optional[float]
        if improve.on(NO_MEMORY_BOUND):                    # B-010: measured, never acted on (PCBX_MEMORY_LIMIT_MB is not read)
            self.memory_limit = None
        else:
            try:
                self.memory_limit = float(os.environ.get("PCBX_MEMORY_LIMIT_MB") or MEMORY_LIMIT_MB)
            except ValueError:
                self.memory_limit = MEMORY_LIMIT_MB
        self.memory_peak = 0.0
        self.memory_stopped_at: Optional[float] = None
        self._memory_read = 0.0
        self.closed: Optional[str] = None                 # B-315: why no more copper is laid (no judgement of the board fits)
        self.live: Optional[dict] = None                  # B-807: the live picture's snapshot (keep_live)

    def keep_live(self, path: Path, current: Callable[[], object]) -> None:
        """B-807 (the owner's order 49: a route run's picture stood still for its whole length): from now on the board
        the stage works on (`current()`, read when the picture is written: a stage that swaps its board shows the new
        one) is written to `path` about every LIVE_EVERY_S seconds - when the router asks the clock between two nets -
        and at the end of each stage (`snapshot(force=True)`); where the router asks nothing for twice that long (one
        long net, a judgement) a watch thread writes it. Scratch only: the text of the model as it stands, written
        beside and moved over the last one, so the page never reads half a file; nothing of the run reads it, and a
        snapshot that fails is let go. Its seconds are counted (`live_summary`, route_live/live.json beside it)."""
        self.live = {"path": Path(path), "current": current, "at": 0.0, "spent": 0.0, "count": 0, "failed": 0,
                     "by_watch": 0, "lock": threading.Lock(), "stop": threading.Event()}
        self.snapshot(force=True)
        try:
            threading.Thread(target=self._watch_live, args=(self.live,), name="pcbx-live-picture", daemon=True).start()
        except Exception:                                  # no watch: the pictures come when the router asks the clock
            pass

    def _watch_live(self, live: dict) -> None:
        try:
            while not live["stop"].wait(LIVE_WATCH_S):
                if time.time() - live["at"] >= 2.0 * LIVE_EVERY_S and self._write_live(live, wait=False):
                    live["by_watch"] += 1
        except Exception:
            pass

    def snapshot(self, force: bool = False) -> None:
        live = self.live
        if live is None or live["stop"].is_set():
            return
        if not force and time.time() - live["at"] < LIVE_EVERY_S:
            return
        self._write_live(live, wait=force)

    def _write_live(self, live: dict, wait: bool) -> bool:
        if not live["lock"].acquire(blocking=wait):
            return False
        try:
            live["at"] = time.time()
            started = time.perf_counter()
            try:
                board = live["current"]()
                if board is not None:
                    part = live["path"].with_name(live["path"].name + ".part")
                    part.write_bytes(board.dumps().encode("utf-8"))
                    os.replace(part, live["path"])
                    live["count"] += 1
            except Exception as error:                     # a picture for the page is never a reason for the run to fail:
                live["failed"] += 1                        # the first failure is one line of the log, the rest are counted
                if live["failed"] == 1:
                    try:
                        self.run.log(f"live picture: the snapshot for the page was not written ({type(error).__name__}: "
                                     f"{str(error)[:120]}) - the routing goes on; later failures are only counted")
                    except Exception:
                        pass
            live["spent"] += time.perf_counter() - started
            return True
        except Exception:
            return False
        finally:
            live["lock"].release()

    def end_live(self) -> None:
        """The last picture (the board as settled), and the watch ends."""
        if self.live is not None and not self.live["stop"].is_set():
            self.snapshot(force=True)
            self.live["stop"].set()

    def live_summary(self) -> Optional[dict]:
        live = self.live
        if live is None:
            return None
        return {"every_s": LIVE_EVERY_S, "written": live["count"], "by_watch": live["by_watch"], "failed": live["failed"],
                "seconds": round(live["spent"], 3), "file": f"work/pcbx_out/{LIVE_FOLDER}/{live['path'].name}"}

    def memory_over(self) -> bool:
        """Does the process hold more memory than the limit? Read at most once a second; once over, it stays over.
        Without a limit (v2, NO_MEMORY_BOUND) the answer is always no; the peak is still read for the report."""
        if self.memory_stopped_at is not None:
            return True
        now = time.time()
        if now - self._memory_read < 1.0:
            return False
        self._memory_read = now
        held = working_set_mb()
        if held is None:
            return False
        self.memory_peak = max(self.memory_peak, held)
        if self.memory_limit is not None and held > self.memory_limit:
            self.memory_stopped_at = held
            self.run.log(f"memory: the process holds {held:.0f} MB, more than the {self.memory_limit:.0f} MB the stage may take: "
                         f"no more copper is laid, what is there is settled and published")
            return True
        return False

    def hold_back(self, check_seconds: float) -> None:
        """`check_seconds`: what KiCad's fill and DRC of the input took. Kept back: about five such checks (a
        routed board takes longer than an empty one; one repair round is paid for), at most half of the limit."""
        self.check_seconds = float(check_seconds)
        limit = self.run.options.get("time_limit")
        if limit:
            self.reserve = min(0.5 * float(limit), 20.0 + 5.0 * float(check_seconds))

    def learn(self, round_seconds: float) -> None:
        """`round_seconds`: what one judgement of the board WITH copper took (flags, save, KiCad's fill, the judge) -
        measured, where hold_back() could only guess from the empty input (video_4layer: 115 s against a guess of
        65 s). Kept back from now on: the last judgement, and room for ONE more after refused copper was taken off -
        the stage asks for 1.5 judgements + 20 s before it starts another round (`_settle`), so 3 judgements + 30 s
        (measured on video_4layer with 2.2: 95 s were left where 141 s were asked for, and the copper of nine minutes
        went back to the checkpoint) - at most half of the limit, never less than before."""
        limit = self.run.options.get("time_limit")
        if limit and round_seconds > 0:
            self.reserve = max(self.reserve, min(0.5 * float(limit), 30.0 + 3.0 * float(round_seconds)))

    def hold_for_a_judgement(self, seconds: float) -> None:
        """B-315 (D-065): `seconds` is what ONE judgement of this board is COUNTED to take (pcbx.route.sized) - known
        before any has come back, where hold_back() could only guess from KiCad's check of the empty input. Held back
        from then on: one and a half such judgements with what the end of a run needs, at most half of the limit -
        mending (it may use a third of what is held back) stops while one judgement still fits. learn() takes over
        with what the first judgement really took."""
        limit = self.run.options.get("time_limit")
        if limit and seconds > 0:
            self.reserve = max(self.reserve, min(0.5 * float(limit), 1.5 * (float(seconds) + END_OF_RUN_S)))

    def worth_asking_early(self) -> bool:
        """Is there time to ask the judge once after the critical nets and to lay copper afterwards? With a limit so
        short that one judgement eats the time for copper the stage settles once, at the end, as before B-311
        (CHECKER-B, 2026-12-01: `--time-limit 60` on public_devobordo left 78 connections open without the early
        judgement and 92 to 94 with it)."""
        left = self.left()
        return left >= 1e8 or left >= EARLY_WORTH * max(self.check_seconds, 1.0)

    def left(self) -> float:
        self.snapshot()                                   # B-807: the live picture, about once a minute
        if self.memory_over() or self.closed is not None:      # (B-315: closed - nothing more is laid)
            return 0.0
        left = self.run.time_left()
        return 1e9 if left is None else left - self.reserve

    def left_for_critical(self) -> float:
        if self.critical_until is None:
            return self.left()
        return min(self.left(), self.critical_until - time.time())

    def left_for_mending(self) -> float:
        """Mending comes out of the time held back: it may run while two thirds of that are still there."""
        self.snapshot()                                   # B-807
        if self.memory_over() or self.closed is not None:
            return 0.0
        left = self.run.time_left()
        return 1e9 if left is None else left - self.reserve * (2.0 / 3.0)

    def start_critical(self) -> None:
        left = self.left()
        self.critical_until = None if left >= 1e8 else time.time() + CRITICAL_SHARE * max(left, 0.0)


def _known_judgement(clock: _Clock, options: dict, run=None) -> Optional[float]:
    """A-121 (the key is set by pcbx.place.run alone, and only with its switch V2-PLACE-NEVER-NO-BOARD on: without it no
    byte of the stage moves): the stage is TOLD what one judgement of this very board took before it began - the
    placement's own judge had been asked about the placed board - where hold_back() can only guess from KiCad's check
    of the run's INPUT, the board before a part was placed (system76_launch.place, 2026-12-09: 60 s held back where a
    judgement took 143 to 353 s; refused at 3486 s of 3600, no time for a mend). It is learnt as a judgement of the
    stage's own is (`learn`): the last judgement and room for one more after refused copper was taken off.
    -> the seconds the stage was told, None where it was told nothing. As BUILDER-B asked (2026-12-10 01:04):
    (1) ANYTHING BUT A POSITIVE NUMBER IS `not told` - an option never raises in the stage; (2) ONE log line says what
    the stage was told and what it holds back for it, and run.json has the number (`judgement_told_s`), so a row shows
    whose number set what is held back; (3) the stage's own first judgement is learnt after it as ever
    (`clock.learn(early["longest"])`): `learn` never lowers what is held back, so THE LARGER OF THE TWO ROUNDS STANDS."""
    told = options.get("judgement_s")
    if isinstance(told, bool) or not isinstance(told, (int, float)):
        return None
    try:
        told = float(told)
    except (OverflowError, ValueError):
        return None
    if not 0.0 < told < float("inf"):                       # (a NaN compares false: not told)
        return None
    before = clock.reserve
    clock.learn(told)
    if run is not None:
        run.fact(judgement_told_s=round(told, 1))
        if clock.reserve > before:
            holds = (f"{clock.reserve:.0f} s are held back for the end from the start, where the check of the input gave "
                     f"{before:.0f} s")
        elif clock.run.options.get("time_limit"):
            holds = f"the {before:.0f} s held back by the check of the input cover it and stand"
        else:
            holds = "without a time limit nothing is held back"
        run.log(f"route: told that one judgement of this board took {told:.0f} s before this stage (the placement's own "
                f"judge): {holds} (A-121)")
    return told


_ID_IN_A_FILE = re.compile(r'\((?:uuid|tstamp)\s+"?([0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12})"?\s*\)')


def _own_identities(run: Run, written, loaded=None) -> dict:
    """B-333: what KiCad ADDED when it loaded a board gets an identity of its own. KiCad 9 gives a footprint
    the properties it lacks - a board of KiCad 7 has no "Datasheet" and no "Description" - and each of them a RANDOM
    uuid. Every later file of the run inherits them, the result too, and the uuids of new copper hang on them through
    the sha256 of the file the stage loads (Board.seed_uuids): the same input and the same edits ended with other
    bytes (public_rp2040_minimal.route: 68 lines of the filled copy, every track and via of the result).
    Mended on the stage's OWN copy of the filled board (`written`) - never on the user's file, never on the judge's
    `before`. `loaded` is THE FILE KiCad LOADED to make that fill: the run's input where the board is the input (None:
    the run's input), the placed board where parts were placed first (`pcbx all`) - the copper a placement laid
    stands in that file and is no addition of KiCad (held against the user's input it was counted on every place
    row: found after the first build, 2026-12-04). A footprint property whose uuid the loaded file does not hold
    gets the uuid sha256("pcbx property:<the footprint's own id>:<the property's name>"), shaped as a uuid (a
    footprint keeps its id: KiCad writes a tstamp of the input as the uuid). A uuid of KiCad's file that the loaded
    file does not hold and that is no footprint property is counted, said and left as it is. Where KiCad added
    nothing the file is NOT written and nothing is said: its bytes, and with them every uuid of the run, are what
    they were.
    -> {"derived": n, "left": n}; said in the log and in run.json (`added_on_load`) when either is not 0"""
    import hashlib
    import uuid as uuid_module
    from .. import sexpr
    written = Path(written)
    loaded = Path(run.project.pcb_path if loaded is None else loaded)
    known = {found.lower() for found in _ID_IN_A_FILE.findall(loaded.read_text(encoding="utf-8", errors="replace"))}
    if {found.lower() for found in _ID_IN_A_FILE.findall(written.read_text(encoding="utf-8", errors="replace"))} <= known:
        return {"derived": 0, "left": 0}                    # (two readings of text: no tree is built for a board of today)
    document = sexpr.load(written)
    made: Set[str] = set()
    for footprint in document.root.children("footprint"):
        own = str(footprint.value("uuid") or footprint.value("tstamp") or "")
        for entry in footprint.children("property"):
            holder = entry.child("uuid")
            if holder is None or str(holder.value() or "").lower() in known:
                continue
            name, again = str(entry.value() or ""), 0
            while True:                                      # (one name twice in one footprint: KiCad allows none; held all the same)
                words = f"pcbx property:{own}:{name}" + (f":{again}" if again else "")
                derived = str(uuid_module.UUID(bytes=hashlib.sha256(words.encode("utf-8")).digest()[:16], version=4))
                if derived not in known and derived not in made:
                    break
                again += 1
            holder.set_atoms(sexpr.Q(derived))
            made.add(derived)
    left = sum(1 for holder in document.root.walk("uuid")
               if str(holder.value() or "").lower() not in known and str(holder.value() or "") not in made)
    if made:
        sexpr.dump(document, written)
    said = (f"KiCad added {len(made)} footprint propert{'y' if len(made) == 1 else 'ies'} when it loaded the board (the file it "
            f"loaded has none of them): each got a uuid derived from its footprint and its name, on the stage's own copy" if made else "")
    if left:
        said += ("; " if said else "") + (f"{left} more uuid(s) of KiCad's file are not in the file it loaded and are no footprint "
                                          f"property - left as they are (where KiCad made them up, this run's bytes do not repeat)")
    run.log(said)
    run.fact(added_on_load={"derived": len(made), "left": left})
    return {"derived": len(made), "left": left}


def command(run: Run) -> None:
    ended: dict = {}
    # B-321 (switch V2-ROUTE-DEADLINE): under the watch of the stage's own deadline (pcbx.route.deadline). Without a time
    # limit, and with the switch off, this is `lay(run, ended=ended)` and nothing else
    deadline_module.under_watch(run, lay, deadline_module.AsItCame(run), ended=ended)
    if ended:
        # B-352 (behind L-702, asked only on a board with two copper layers): the own router has ended - `lay` has
        # returned, its router and its fields are gone - and its board is named the candidate. A second router (`best`,
        # its copper held to the engine's own judgement) gets a whole run of its own on the same input inside the time
        # this run has left; ITS board is named the candidate instead only when it has fewer open connections or, with
        # as many, fewer vias, and this run's judge accepts it (pcbx.route.backends._second)
        import gc
        from .backends import _second
        gc.collect()
        classes = ended["classes"]
        second = _second.opinion(run, rows_for=lambda a_board, nets: _rows_kicad_names(run, a_board, classes, nets), **ended)
        if second is not None:
            run.candidate(second["board"], new_items=second["new_items"], classes=classes, currents=ended["currents"],
                          declared_regions=second["declared"], profile=ended["profile"], planes=ended["planes"])
            # B-336 (CHECKER-2's finding on pw_foc_drive.route): the cuts of the open rows were read on the OWN router's
            # fields - of the second router's board they say nothing. They leave run.json, and the log says so
            if [key for key in recovery_module.CUT_FACTS if run.facts.pop(key, None) is not None]:
                run.log("the cuts of the open rows were read on the own router's board and the result is the second router's: "
                        "run.json names none (B-336)")
            if getattr(run, "length_tuning", None) is not None:      # B-402: the groups' lengths on the board that IS the result
                from ..tune import stage as tune_stage
                tune_stage.account_of(run, run.length_tuning, second["board"])


def lay(run: Run, moved_parts: Sequence[str] = (), laid: Optional[Iterable[str]] = None,
        ended: Optional[dict] = None, ways_out: Optional[Iterable[str]] = None, closure: Optional[dict] = None, watch=None) -> dict:
    """Route the board of run.work and name the candidate. `moved_parts`: references a placement stage moved before
    (they go to the judge with the candidate). `laid`: uuids of tracks and vias on that board that are copper of THIS
    run although another stage laid them (the blocks of `pcbx place` / `pcbx all`); None = whatever the board has and
    the run's input has not. They are declared to the judge with the rest and taken off when it names them; locked as
    they are, the retry list leaves them where they lie. `ended` (B-352): a dict that gets - for `pcbx route` with the
    own router and every net asked for - what a second router's run needs once this function has ended (`command`).
    `ways_out` (B-309): the uuids among `laid` that are a WAY OUT of a pin laid before the router - the stub and via of
    a bundle escape (A-110), of a fan-out. Copper of this run like the rest of `laid`; but (1) before a judgement that
    is not the last, those no net has taken yet are set aside and laid again after it - the judge sees the board as
    it would be published then - and (2) the LAST settle sweeps those nobody took with the router's own copper that
    hangs on nothing (a via that joins fewer than two layers, the stub that then ends on nothing). A block's copper
    is never set aside and never swept.
    `closure` (B-307; else options["closure"]; switch V2-ROUTE-CLOSURE): {"keep_in": polygon | None, "closed": [{"layer":
    name | None, "polygon"}], "exits": [{"net", "at", "layer", "width_mm"}]} - THE BOARD-LEVEL JOB BETWEEN PROVEN AREAS
    (pcbx.route.closure): `laid` is then the areas' copper, LOCKED - the board's for the router (never ripped up, fitted,
    swept or taken off), this run's for the judge; no pass lays a track into a closed polygon of its layer or a via into
    one of any layer; an exit is the end of the area's copper, where it is met; no second router is asked; the summary
    has `closure: {exits, inside, through, unserved, blamed, locked, taken_off, open, second_router}`. B-326 (D-099): an
    exit nobody met is no pin of the result - the judge is shown, and the stage publishes, the board LESS THE STUBS OF
    THE EXITS THAT ARE NOT MET (`_less_the_unmet`; the stage's own board keeps them while nets are still laid), and
    `closure.exits[].taken_off` names what of the areas' copper is therefore not on the result.
    `watch` (B-321, switch V2-ROUTE-DEADLINE): the watch of the stage's deadline (pcbx.route.deadline.Watch) that
    `pcbx route` begins for a run with a time limit. The clock carries it: the fills and the judgements of this stage
    are made under it, and what gives the board back as it came is read for it before any copper is laid.
    -> a summary dict (also in run.json through run.fact)."""
    project = run.work
    options = run.options
    backend = options.get("backend") or DEFAULT_BACKEND
    seed = int(options.get("seed") or 0)
    # the manufacturing profile is the owner's choice for the board - `manufacturing:` of knowledge/boards/<stem>.yaml or
    # of <stem>.pcbx.yaml (the H743: via_in_pad true) - else the profile of the command line. The judge takes the same.
    owner = classify_module.user_file(project)[0].get("manufacturing")
    owner = dict(owner) if isinstance(owner, dict) else None
    profile = (owner or {}).get("profile") or options.get("profile") or "jlcpcb"
    judged_as = owner or profile
    # B-358 (BUILDER-B): the owner's word has a third value, `tabs` (N-029) - pcbx.route.tabs reads it: behind L-756 a
    # via of the run may stand in a tab of its own net; with the switch off `tabs` is no via in a pad at all
    from . import tabs as tabs_module
    in_pad, in_tabs = tabs_module.read(owner)
    module = _backend(backend)                              # an unknown name ends the run before any work (exit code 2)
    run.fact(backend=backend, seed=seed)
    clock = _Clock(run)
    name = project.pcb_path.name

    # 1. what the board is and what its nets need; the input's own rules are kept beside a copy for KiCad's fills
    with run.stage("rules"):
        pristine = project.copy_to(run.scratch("input"))
        classes = options.get("classes") or classify_module.classify_nets(project)
        currents = currents_module.estimate(project, classes)
        plan = layerplan_module.plan(project, classes)
        rules = options.get("rules") or rules_module.derive(project, classes, currents, profile, plan=plan)
        rules_module.emit(project, rules)
        loose = [text for text in rules_module.in_force(project, rules) if text.startswith("LOOSENED")]
        if loose:
            raise RuntimeError("the rules of the copy are looser than the project's: " + "; ".join(loose[:3]))
        run.wrote(write_json(run.out / "classes.json", classes))
        run.wrote(currents_module.write(currents, run.out / "currents.yaml"))
        run.wrote(layerplan_module.write(plan, run.out / "layer_plan.json"))
        run.wrote(write_json(run.out / "rules.json", rules))

    # B-303 (F3-3; switch V2-FANOUT-FIRST, which presupposes V2-FANOUT-INWARD): THE INWARD FAN-OUT BEFORE THE ROUTER.
    # pcbx.fanout.first gives the supply and ground pins of every IC their stub and via under the body on a copy of the
    # board (with V2-POWER-REGIONS on, F2's regions are shaped from these vias), and the stage fills and routes THAT
    # file. Its copper is copper of this run - declared to the judge, taken off when it names it, in no net's result and
    # so never ripped up. The working copy and `pristine` stay the board as it came. None (a switch is off, chosen nets
    # only, nothing was laid): the stage is what it was, byte for byte
    from ..fanout import first as fanout_first
    fanned = fanout_first.before_the_router(run, project, pristine, classes, currents, plan, rules, seed, in_pad)

    # 2. KiCad's fill and check of the input, as the judge takes them
    with run.stage("fill and check of the input"):
        before = gate_module.before_state(run.project.pcb_path, run.scratch("gate"))
        clock.hold_back(float(before.get("seconds") or 0.0))
        _known_judgement(clock, options, run)                   # A-121: what one judgement of this board took before the stage
        filled = run.scratch("filled") / name
        if fanned is None and sha256_of(project.pcb_path) == run.input_sha256:
            shutil.copyfile(before["filled_board"], filled)         # the board is the input: the judge's fill is the fill
            loaded = run.project.pcb_path                           # (B-333: ... and the input is the file KiCad loaded for it)
        else:
            # parts were placed first: the fill of that board (... the placed board, with the copper of its blocks);
            # B-303: or the fan-out was laid first - the fill of the board that carries it
            loaded = pristine.pcb_path if fanned is None else fanned["board"]
            kicad.refill_zones(loaded, filled)
        _own_identities(run, filled, loaded)                        # B-333: what KiCad added on load, under uuids of its own
        board = Board.load(filled)
        if fanned is not None:                                      # B-303: KiCad decides - a via that stands on a cut-off
            fanout_first.on_the_fill(run, board, fanned)            # island of THIS fill goes before the router is built
        # D-194: what of the ground planes the plan relies on the engine promises the judge - measured the judge's way
        # on the judge's own fill of the run's INPUT (a board with parts placed first has another fill: the input's is read;
        # B-357: where the caller says `promise_on: "placed"`, the fill of the placed board WITHOUT the run's own copper
        # decides a layer on which it is the smaller)
        judged_input = (board if fanned is None and sha256_of(project.pcb_path) == run.input_sha256
                        else Board.load(before["filled_board"]))
        plan["commitment"] = _promise(plan, classes, judged_input, board, options,
                                      lambda: _placed_without_its_copper(run, pristine, board, laid), run.log)
        layerplan_module.write(plan, run.out / "layer_plan.json")
        board.seed_uuids(seed)
        _letters(run, board)                                    # C-702: the letters of a text on copper, not its box
    # B-307 (V2-ROUTE-CLOSURE): THE BOARD-LEVEL JOB BETWEEN PROVEN AREAS - the closure is read before the router is built.
    # None (no closure was handed in): the stage as it was
    given = closure if closure is not None else options.get("closure")
    shut, closure_module = None, None
    if given is not None:
        from . import closure as closure_module
        shut = closure_module.read(board, closure_module.asked(options, given))
    in_force = Project.open(project.pcb_path)                      # the copy's rules after emit(): what the router obeys
    # B-010 (NO_MEMORY_BOUND): the cell of the fields by TIME alone - the run's own limit; with the switch off it is
    # v1's cell (the memory budget)
    cell = _cell(run, board, clock, (project, classes, currents, plan, rules, profile))
    router = Router(board, Rules(board, in_force.pro, in_force.dru), rules, plan, step=cell, in_pad=in_pad, log=run.log)
    # B-807: the page's live picture - the board this stage works on, about once a minute and at the end of each stage
    # (`lambda: board` reads the name when the picture is written: where the stage takes another board, that one)
    clock.keep_live(run.scratch(LIVE_FOLDER) / name, lambda: board)
    if in_tabs:                                             # B-358: the pads the checker's one function calls a tab
        router.exact.tabs = tabs_module.pads(board)         # (its own numbers: the owner's file names the word alone)
        run.log(f"route: the owner's file says `via_in_pad: tabs` - a via of the run may stand in {len(router.exact.tabs)} "
                f"pad(s) of this board, each for its own net (N-029, L-756)")
    if shut is not None:                                    # B-307: under a closure EVERY router of the stage is the closure's
        closure_module.lay_over(router, shut)               # (pcbx.route.closure.Router) - the proven areas shut for every
        module, ended = None, None                          # pass, their exits the ends of their copper; own router only:
        run.log(closure_module.begun(router))               # no backend, no second router's run
    _lattice_vias_said(run, router)                         # B-356 (L-754): a via below its class's size is a row of deviations.csv
    crystals = router.keep_out_crystals(classes)            # HR-SI-06: nothing of another net under a crystal
    # D-059, asked only where the board has a crystal: a pad of ANOTHER net that stands under a crystal is closed by
    # HR-SI-06 - the rule keeps no exception in any stage. B-317 (no switch, no copper changes): such a pad is FOUND, and
    # a connection that stays open on it says `closed by HR-SI-06: pad <ref.pad> inside the keep-out of <crystal>`
    # (placement_infeasible: the part has to move) where it said 'no path'. B-311 (behind V2-ROUTE-PAIR-LEGS): it is
    # HELD BACK as well (Router.held) - no search starts from it or arrives at it, nothing is laid to it
    closed_by_rule: List[dict] = []
    if crystals:
        from .. import improve
        from . import pairs as pairs_module
        if improve.on(pairs_module.SWITCH):
            closed_by_rule = pairs_module.hold_under_crystals(router, classes)
        else:
            closed_by_rule = pairs_module.closed_pads(router, classes)
            pairs_module.say_closed(router, closed_by_rule)
        if closed_by_rule:
            run.log(f"route: {len(closed_by_rule)} pad(s) of {len({row['net'] for row in closed_by_rule})} net(s) stand "
                    f"under a crystal (HR-SI-06, D-059): {closed_by_rule[0]['said']}"
                    + (" - they are not connected" if improve.on(pairs_module.SWITCH) else
                       " - a connection that stays open there says so"))
    keep_noise_off = _noise_keeper() if moved_parts else None      # B-351 (L-750, BUILDER-C's pcbx.place.placer.keep_noise_off - it asks
    if keep_noise_off is not None:                          # the switch itself, only where a sensitive part is among the parts
        kept_off = keep_noise_off(router, classes, moved_parts)     # placed): HR-SI-05, noisy copper stays 3.0 mm off their pads
        if kept_off:
            run.log(f"route: {router.noise_off.said}")
    router.need_reference(classes)                          # HR-SI-02: fast nets over reference copper, and it stays whole
    islands = router.keep_islands(_isolated_zones(before))  # HR-OUT-03: a fill KiCad calls isolated is not parted
    if islands:
        run.log(f"route: {islands} piece(s) of zone fill hang on nothing on the input (KiCad: isolated_copper) - copper of other "
                f"nets goes round them: every part of a parted piece would count as an error more (HR-OUT-03)")
    if shut is not None:                                    # B-307: under a closure the copper another stage laid is the
        # areas' - LOCKED: the board's for the router; only the ways out (B-309) go on as `laid`
        laid = closure_module.lock(router, _brought_along(run, board, laid), ways_out)
    brought = _brought_along(run, board, laid)              # copper of this run that another stage laid: declared, never ripped
    if fanned is not None:                                  # B-303: ... and the fan-out laid before the router
        brought = fanout_first.with_its_copper(brought, board, fanned)
    if brought:
        router.laid.extend(brought)
        router.guard_reference(brought)
        whose = "the blocks of the placement"
        if fanned is not None:                              # B-303: said as what it is
            fan = sum(1 for item in brought if item.uuid in fanned["uuids"])
            whose = "the fan-out before the router" if fan == len(brought) else f"{whose}, {fan} of them the fan-out before the router"
        run.log(f"route: {len(brought)} tracks and vias of {len({item.net for item in brought})} nets were laid before this stage "
                f"({whose}): copper of this run - declared to the judge, taken off when it names them")
    planes_before = list(router.planes)
    # K-221: `plane_layers` is what carries (HR-SI-01, N-023g) and frees nothing; `width_planes` are the layers the engine's
    # own widths took a plane factor from (rules.json `planes`) - the judge grants the factor on these and on no other
    promised = {"plane_layers": list(plan["commitment"]["layers"]), "frees": False,
                "width_planes": _width_planes(rules, plan, run.log)}
    plane_areas = _width_plane_areas(rules, promised["width_planes"], run.log)
    if plane_areas:                                         # B-333 (switch V2-GATE-PLANE-AREA): the other half of the plane factor
        promised["layers"] = plane_areas
    run.log("route: ground planes the plan relies on: " + (", ".join(plan["commitment"]["relied"]) or "none")
            + "; promised to the judge (each has to be a ground plane on the result, none frees a layer under a crystal): "
            + (", ".join(promised["plane_layers"]) or "none"))
    for note in plan["commitment"]["notes"]:
        run.log(f"route: {note}")
    if router.connectivity is not None:                     # what was open before any copper of this run (per net: HR-OUT-02)
        opens_before = dict(router.connectivity.by_net())
    else:
        from .connectivity import Connectivity
        opens_before = dict(Connectivity(board).by_net())
    inherited = len(board.tracks) + len(board.vias) - len(brought)
    total = _connections_needed(project.pcb_path, board)
    if watch is not None:                                   # B-321 (V2-ROUTE-DEADLINE): the clock carries the watch, and what
        clock.watch = watch                                 # gives the board back AS IT CAME is read now - on the judge's
        watch.give_back.know(judged_input, router.connectivity if judged_input is board else None, classes, total)      # fill of the INPUT
    pads = board.net_pads()
    routable = [net for net, members in pads.items() if net and len(members) > 1]
    wanted = [net for net in (options.get("nets") or []) if net in pads]
    unknown = [net for net in (options.get("nets") or []) if net not in pads]
    if unknown:
        raise InputError("--nets names nets the board does not have: " + ", ".join(unknown[:8]))
    run.log(f"route: {total} connections, {len(routable)} nets, {len(router.regions)} supply regions and "
            f"{len(router.planes)} planes on inner layers, {router.spokes} thermal spokes guarded, {crystals} crystals kept free, "
            f"grid {router.grid.step:g} mm ({router.grid.nx} x {router.grid.ny} cells, {len(router.layers)} layers), "
            f"time for copper {'unlimited' if clock.left() >= 1e8 else f'{clock.left():.0f} s'}")

    # 3b. B-362 (L-759): the pads the board brings starved get their manual spokes before any copper of the run is laid -
    # the judgement that makes the checkpoint judges them with the critical nets, and no judgement is spent on them at
    # the end (asked only where KiCad's report of the input, or the placement's own note, names such a pad)
    first_copper: Dict[tuple, set] = {}                      # (B-327: {(pad, layer): the uuids of its spoke of this step})
    first = _spoke_first(run, router, before, pristine, sha256_of(project.pcb_path) == run.input_sha256, classes, first_copper)

    # 4. the critical nets, locked
    with run.stage("critical nets"):
        clock.start_critical()
        critical = route_critical(router, classes, time_left=clock.left_for_critical, only=wanted or None)
        for net, result in critical["nets"].items():
            router.results[net] = result
        if router.island_zones:
            from .. import improve
            if improve.on("L-756"):
                # B-358 (BUILDER-B; behind L-756, asked only on a board whose input brings such zones): a zone whose
                # fill STILL hangs on nothing behind the critical nets gets the via that ties it to its net - where
                # the board's profile lets a via stand and the judge's own reading of the net asks no more than fit
                # (pcbx.route.islands); no track is laid. Behind the power stage: what that stage ties itself is
                # tied, what it laid and took back is gone, and the judge reads each net with the copper it keeps
                from . import islands as islands_module
                run.fact(islands_tied=islands_module.tie(router, log=run.log))
    clock.snapshot(force=True)                              # B-807: the live picture at the end of the stage
    # 4b. the judge, asked early (a board of 312 mm showed why, 2026-12-01: one judgement took 115 s where 65 s were
    # held back, the board was refused at the limit and nothing was left but the input). After the critical nets the
    # board is filled and judged once: what the judge refuses is taken off while there is time, the board it accepts
    # is the state the run can fall back to, and the time one judgement really takes sets what is held back
    same_board = sha256_of(project.pcb_path) == run.input_sha256           # else parts were placed first: another "before"
    state = {"in_force": in_force, "in_pad": in_pad, "opens_before": opens_before, "clock": clock, "planes": promised,
             "brought": {item.uuid for item in brought},      # (L-732: copper another stage laid is never swept)
             "ways_out": {str(uuid) for uuid in ways_out or ()}       # (B-309: ... but a way out nobody took, at the end;
                         | (set(fanned["uuids"]) if fanned is not None else set())}     # B-303: the fan-out's own are such)
    if first is not None:                                   # B-362 (L-759): run.json says it; a pad served there is not served twice
        state["spokes_first"] = first
        if first["pads"]:
            state["spoked"] = set(first["pads"])
            state["spoked_on"] = {(row["pad"], row["layer"]) for row in first.get("spokes") or ()}      # (the book by layer)
            state["spokes_first_served"] = set(state["spoked_on"])        # (B-327: what the FIRST step served - `_once_more`)
            state["spokes_first_copper"] = first_copper                   # (... and with which copper - `_first_spoke_now`)
    early: Optional[dict] = None
    if router.laid and not clock.worth_asking_early():
        run.log(f"the judge is not asked after the critical nets: {max(clock.left(), 0.0):.0f} s are left for copper and one check "
                f"of the input took {clock.check_seconds:.0f} s - the board is settled once, at the end")
    elif router.laid:
        with run.stage("settle the critical nets"):
            aside = _ways_out_aside(run, router, board, state)      # B-309: not the judge's business before the last settle
            early = _settle(run, router, board, pristine, before if same_board else None, classes, currents, plan, judged_as,
                            moved_parts, state)
            router, board = early["router"], early["board"]
            # B-324 (switch V2-ROUTE-SPOKES-AT-CHECKPOINT; it presupposes L-722): the starved pads of the board the judge
            # has just accepted - the pads the INPUT brought starved - get their manual spokes HERE, the ways out still set
            # aside, and not at the run's end (`_spokes_at_the_checkpoint`): the checkpoint below is made of what comes back
            early = _spokes_at_the_checkpoint(run, router, board, pristine, before if same_board else None, classes, currents,
                                              plan, judged_as, moved_parts, state, early)
            router, board = early["router"], early["board"]
            _ways_out_back(run, router, board, state, aside)        # ... and there again for the nets still to come
            clock.learn(early["longest"])
            if early["verdict"].get("ok"):
                state["checkpoint"] = {"target": early["target"], "new_items": early["new_items"], "declared": early["declared"],
                                       "results": {net: dict(result) for net, result in router.results.items()},
                                       "judgement": state["asked"], "items": len(router.laid), "verdict": early["verdict"]}
                run.log(f"checkpoint: the judge accepts the board with the critical nets ({len(router.laid)} items; one judgement "
                        f"takes {early['longest']:.0f} s, {clock.reserve:.0f} s are held back for the end)")
                # B-325 (L-733): what a fall-back publishes - a COPY of that board with the spokes of its starved pads,
                # judged once. The run's own board and router are not touched by it, and its seconds come out of the room
                # the clock holds back above what the end needs (the last judgement and the spokes' own: 2.5 judgements +
                # 20 s) - where that room does not hold one fill and one judgement the copy is not made here
                floor = 20.0 + 2.5 * float(early["longest"])
                side = _spokes_for_the_checkpoint(run, router, pristine, classes, currents, judged_as, moved_parts, state,
                                                  state["checkpoint"], need=float(early["longest"]),
                                                  room=(clock.reserve - floor) if options.get("time_limit") else None,
                                                  moment="when the checkpoint was made")
                if side is not None and side.get("seconds") and options.get("time_limit"):
                    clock.reserve = max(clock.reserve - float(side["seconds"]), min(clock.reserve, floor))
    clock.snapshot(force=True)                              # B-807
    # 5. the other nets and the retry list
    general = {"routed_nets": [], "failed_nets": [], "tries": {}, "closed": [], "necks": 0, "ripped": [], "seconds": 0.0}
    with run.stage("other nets"):
        rest = [net for net in (wanted or routable) if net not in critical["nets"]]
        retry_also = [net for kind, net in critical["order"] if kind == "power" and critical["nets"][net].get("open")]
        from .backends import own as own_module
        # B-365 (behind L-761; asked only where the row names no router and the plan gives the board two signal layers
        # beside planes): the general nets go to FLOW_BACKEND (its own passes), then to the own retry list
        flow = _flow_by_the_plan(run, options, plan) if module is None and not wanted and shut is None else None
        handed = rules
        if flow is not None:
            backend, module, handed = flow["backend"], flow["module"], flow["rules"](rules)
            run.fact(backend=backend, flow=flow["fact"])
        if module is not None and not wanted and not state.get("not_judged") and not state.get("deadline"):      # (B-315, and B-321: a closed run hands nothing out)
            # B-318 (None unless L-702): the gate of the backend plans by what ONE call of the judge takes - the run's own
            # judgements so far, not a settle round with its flags, save and fill (royalblue: 25 s against 103 s)
            judged_in = float(run.times.get("gate") or 0.0) / state["asked"] if state.get("asked") else 0.0
            ask = _engine_question(run, router, board, before if same_board else None, classes, currents, judged_as, moved_parts,
                                   state["planes"], judged_in)
            board, router = _through_backend(run, module, board, router, in_force, pristine, rest, critical, handed, plan, clock,
                                             classes, in_pad, ask=ask)
            if clock.left() > 0:
                base = ripup_module.Base(router)
                # B-365: behind the FLOW's router the retry list is handed the clock WITH THE LOOK (B-350's
                # `_left_with_a_look`, on the board and the router that came back); a row that named its router keeps
                # `clock.left`, as it was
                left = clock.left if flow is None else _left_with_a_look(run, router, board, pristine, classes, currents,
                                                                         judged_as, moved_parts, state, early)
                recovered = recovery_module.recover(router, base, nets=rest + retry_also, run=run, time_left=left)
                general.update(tries=recovered["tries"], closed=recovered["closed"], necks=recovered["necks"], ripped=recovered["ripped"])
                if recovered.get("group_ripups"):           # (B-329, V2-ROUTE-GROUP-RIPUP: only where one was made)
                    general["group_ripups"] = list(recovered["group_ripups"])
        else:
            # B-350 (L-724): the clock the laying asks between two nets is where the look comes (`_left_with_a_look` -
            # clock.left itself where no look can come: no time limit, no checkpoint)
            general = own_module.lay(router, rest, _left_with_a_look(run, router, board, pristine, classes, currents, judged_as,
                                                                   moved_parts, state, early),
                                     run=run, retry_also=retry_also)
    clock.snapshot(force=True)                              # B-807
    reasons: Dict[str, str] = {}
    if wanted:
        reasons = {net: "not asked for: --nets names other nets" for net in routable if net not in wanted}

    # 5b. B-402 (BUILDER-C; behind its own switch V2-MEANDERS - read here without asking it, so that a run with it off loads
    # nothing of pcbx.tune and names no switch): the shorter nets of every high-speed group get their meanders BEFORE the
    # judge is asked - on the run's own copper, with the router's exact index; the router's books follow what was
    # replaced (pcbx.tune.stage, INTERFACES B.7 R4). None where there is nothing to tune
    tuning = None
    from .. import improve as improve_module
    if ("V2-MEANDERS" in improve_module.active()["kept"] + improve_module.active()["trying"]
            and not state.get("not_judged")):         # (R8, B-315: a run that publishes none of its copper tunes nothing)
        from ..tune import stage as tune_stage
        tuning = tune_stage.after_the_nets(run, router, board, project, classes, rules, plan, clock.left, wanted, brought)

    # 5c. B-314 (D-064; behind V2-POUR-STITCH, asked only where this run has copper and time): the via debt of the
    # pours - a layer change of a net with a current that has fewer vias than the judge will ask for (N-019c: the
    # vias between one piece of copper and the rest count together; the areas' proofs put that count off to the board
    # job) - is paid with vias IN the pieces' own fill before the judge is asked. Out of the time held back, as the
    # mend is; a run that is closed (B-315: no judgement of the board fits; B-321: its deadline has come) lays nothing here either
    if router.laid and not state.get("not_judged") and not state.get("deadline") and clock.left_for_mending() > 0:
        from ..power import stitch as stitch_module
        if stitch_module.on():
            with run.stage("pour stitching"):
                paid = stitch_module.stitch(router, deadline=time.perf_counter() + clock.left_for_mending())
            if paid["rows"]:
                met = sum(1 for row in paid["rows"] if row["met"])
                first_left = paid["left"][0] if paid["left"] else None
                run.log(f"pour stitching: {len(paid['rows'])} layer change(s) of pours had fewer vias than their current "
                        f"needs - {paid['added']} via(s) added in the pieces' own fill, {met} debt(s) met"
                        + (f"; still owed: {first_left['net']} at ({first_left['at'][0]:.2f}, {first_left['at'][1]:.2f}), "
                           f"{first_left['have']} of {first_left['needs']} via(s)" if first_left else "")
                        + f" ({paid['seconds']:.1f} s; V2-POUR-STITCH)")
                run.fact(pour_stitching={"rows": paid["rows"], "left": paid["left"], "added": paid["added"],
                                         "rounds": paid["rounds"], "seconds": paid["seconds"]})

    clock.snapshot(force=True)                              # B-807
    # 6. - 8. the judge, and what it refuses taken off again
    with run.stage("settle"):
        checkpoint = state.get("checkpoint")
        # (B-350: `early` is the settling of the checkpoint made after the critical nets. A checkpoint the LOOK made is a
        # copy of the board with flags of its own: the run's own board is settled here in any case, with its mend, and
        # that copy is only what the run falls back to)
        state["last"] = True                                   # B-309: the router is done - a way out nobody took goes (_sweep)
        if checkpoint is not None and not checkpoint.get("look") and {item.uuid for item in router.laid} == \
                set(checkpoint["new_items"]["tracks"]) | set(checkpoint["new_items"]["vias"]) \
                and not _ways_out_left(router, board, state):
            settled = dict(early, out_of_time=False)           # nothing was laid since the judge accepted the board: it stands
        elif _refused_with_no_time_left(early, checkpoint, router):
            # B-319: THE SAME BOARD IS NOT JUDGED A SECOND TIME (lumenpnp_mobo.route, 2026-12-08: 1562 s, and 1285 s
            # more for the same answer): the refusal stands and the board is returned as it came
            settled = early
            run.log("the board is not judged again: nothing was laid since the judge refused it and no time is left for "
                    "another judgement - it is returned as it came (B-319)")
        else:                                                  # (B-309: ... and no way out hangs that nobody took)
            settled = _settle(run, router, board, pristine, before if same_board else None, classes, currents, plan, judged_as,
                              moved_parts, state)
            router, board = settled["router"], settled["board"]    # a mend pass goes on on the board KiCad filled
        # B-321: asked only where there is something to do - a run without a starved thermal on its accepted board does
        # not name the switch as used, its run.json is what it was
        if settled["verdict"].get("ok") and _starved_left(settled["verdict"]):
            from .. import improve
            if improve.on("L-722"):
                spoked = _spoke_the_rest(run, router, board, pristine, before if same_board else None, classes, currents,
                                         plan, judged_as, moved_parts, state, settled,
                                         longest=float((early or {}).get("longest") or 0.0))
                if spoked is not None:
                    settled = spoked
                    router, board = settled["router"], settled["board"]
    clock.end_live()                                        # B-807: the board as settled; what the pictures cost goes
    try:                                                    # beside them (scratch), not into run.json
        if clock.live_summary() is not None:
            write_json(run.scratch(LIVE_FOLDER) / "live.json", clock.live_summary())
    except Exception:
        pass
    target, verdict = settled["target"], settled["verdict"]
    # a board the judge refuses to the end is not published. With an accepted board from before (the checkpoint after
    # the critical nets) THAT is the result - the best state reached; without one, and out of time, the board as it came
    fell_back = not verdict.get("ok") and checkpoint is not None
    unchanged = not verdict.get("ok") and checkpoint is None and bool(settled["out_of_time"])
    came_less: Optional[dict] = None                           # B-326: the board as it came less the stubs of unmet exits
    with run.stage("open connections"):
        from .connectivity import Connectivity
        said = "; ".join(f"{entry['rule']}: {str(entry.get('detail', ''))[:120]}" for entry in verdict.get("breaks", [])[:2])
        if fell_back:
            # B-325 (L-733): the checkpoint WITH its spokes - the copy made when it was accepted, or made now out of the
            # time the clock held back and the end did not use (the search is over: nothing is taken from it)
            if checkpoint.get("with_spokes") is None and not checkpoint.get("spokes_judged"):
                left = run.time_left()
                longest = max(float(settled.get("longest") or 0.0), float((early or {}).get("longest") or 0.0))
                _spokes_for_the_checkpoint(run, router, pristine, classes, currents, judged_as, moved_parts, state, checkpoint,
                                           need=1.25 * longest, room=None if left is None else left - END_OF_RUN_S,
                                           moment="when the run fell back")
            published = checkpoint.get("with_spokes") or checkpoint
            target = published["target"]
            final = Board.load(target)
            why = ("the time limit ended before" if settled["out_of_time"] else f"after {settled['rounds']} judgements no")
            lost = {net: f"{recovery_module.TAKEN_OFF}: {why} board with this copper passed the judge ({said}); the result is the "
                         f"board the judge accepted {checkpoint.get('when') or 'after the critical nets'}" for net in routable}
            reasons = {**lost, **reasons}                       # a net that was not asked for keeps that reason
            router.results.clear()
            router.results.update(checkpoint["results"])        # what the router knew when that board was judged
            settled["new_items"], settled["declared"] = published["new_items"], checkpoint["declared"]
            run.log(f"the result is the board of judgement {checkpoint['judgement']} ({checkpoint.get('holds') or 'the critical nets'}, "
                    f"{checkpoint['items']} items): "
                    f"{why} board with the copper laid afterwards passed the judge ({said[:300]})"
                    + (f" - published WITH the manual spokes of {len(published['pads'])} of its starved pads (judgement "
                       f"{published['judgement']})" if published is not checkpoint else ""))
        elif unchanged:
            # the time limit ended on a board the judge refused: nothing of this run is published. The result is the
            # board as it came - a valid result with every connection it lacks logged, not exit code 3
            final = Board.load(run.scratch("filled") / name if fanned is None        # (B-303: ... without the fan-out)
                               else fanout_first.as_it_came(run, fanned, pristine, before, same_board))
            reasons = {net: f"{recovery_module.TAKEN_OFF}: the time limit ended before a board with this copper passed the judge ({said})"
                       for net in routable}
            router.results.clear()
            came = {item.uuid for item in brought}              # the blocks another stage laid are in the board as it came
            came |= set(_locked(router))                        # (B-307: ... and the copper of the proven areas)
            settled["new_items"] = {"tracks": [item.uuid for item in final.tracks if item.uuid in came],
                                    "vias": [item.uuid for item in final.vias if item.uuid in came], "zones": []}
            settled["declared"] = []
            if shut is not None and not same_board:             # B-326 (D-099): no exit is met on the board as it came -
                came_less = _came_less_the_unmet(run, router, pristine, final, settled["new_items"], state)
                if came_less is not None:                       # it goes back without the stubs of the areas' exits
                    final, settled["new_items"] = Board.load(came_less["target"]), came_less["new_items"]
            if state.get("not_judged"):                         # B-315: no judgement of this board fits - THAT is the reason
                reasons = {net: f"{recovery_module.TAKEN_OFF}: {state['not_judged']}" for net in routable}
        else:
            final = Board.load(target)
        connectivity = Connectivity(final)
        by_net = connectivity.by_net()
        rows = recovery_module.open_rows(router, classes, general.get("tries"), connectivity=connectivity, reasons=reasons)
        _name_the_cuts(run, router, rows, verdict)           # B-336: the CUT of an open row, as the confined route names it -
        #                                                      read on the router's fields: only where the judge ACCEPTED its board
        for row in rows:
            run.open_net(row["net"], row["class"], row["gap_mm"], row["end_a"], row["end_b"], row["layer_a"], row["layer_b"],
                         row["blocker_class"], row["blocker"], row["fix_1"], row["fix_1_cost"], row["fix_2"], row["fix_2_cost"],
                         tries=row["tries"])
        run.connections(total, sum(by_net.values()), sorted(by_net))
        run.rows_for_open = lambda nets: _rows_kicad_names(run, final, classes, nets)
        if tuning is not None:                              # B-402: the groups' lengths on the board that is published
            tune_stage.account(run, tuning, final, by_net, project)
            run.length_tuning = tuning                      # (`command` makes the account anew for a second router's board)
    losses = plane_losses(planes_before, final)
    summary = {"critical_nets": len(critical["nets"]), "locked": critical["locked"], "regions": critical["regions"],
               "retried": len(general.get("tries", {})), "necks": general.get("necks", 0), "ripped": len(general.get("ripped", [])),
               **({"group_ripups": general["group_ripups"]} if general.get("group_ripups") else {}),      # B-329: each attempt
               "spokes_guarded": router.spokes, "inherited_items": inherited, "settle_rounds": settled["rounds"],
               "taken_off": settled["taken_off"], "mended": settled["mended"], "spokes": settled.get("spokes") or [],
               "declared_regions": settled["declared"],
               "teardrop_flags": settled["flags"],
               **({"closed_by_rule": closed_by_rule} if closed_by_rule else {}),              # B-317 / D-059: only where a pad is closed
               "supply_regions": sorted(f"{zone.net} @ {layer}" for zone in router.regions for layer in zone.layers),
               "supply_planes": losses, "time_held_back_s": round(clock.reserve, 1) if options.get("time_limit") else None,
               "ground_planes": {"relied": list(plan["commitment"]["relied"]), "promised": list(promised["plane_layers"])},
               "islands_kept": islands,
               **({"length_tuning": tuning["summary"]} if tuning is not None else {}),     # B-402 (V2-MEANDERS)
               **({"spokes_of_the_input": state["spokes_left"]} if state.get("spokes_left") else {}),
               **({"spokes_first": state["spokes_first"]} if state.get("spokes_first") else {}),     # B-362 (L-759)
               **({"spokes_early": state["spokes_early"]} if state.get("spokes_early") else {}),     # B-324: asked at the checkpoint
               **({"spokes_of_the_checkpoint": state["spokes_at_checkpoint"]} if state.get("spokes_at_checkpoint") else {}),
               **({"swept": state["swept"]} if state.get("swept") else {}),
               **({"all_off_guard": [{key: value for key, value in event.items() if key != "decided_at"}
                                     for event in state["all_off_guard"]]} if state.get("all_off_guard") else {}),   # B-328 (V2-L737)
               **({"look": state["look"]} if state.get("look") else {}),      # B-350 (L-724): only where the look was made
               **({"judgement_sized": dict(state["sized"])} if state.get("sized") else {}),      # B-315: the count, where one was made
               **({"deadline": dict(state["deadline"])} if state.get("deadline") else {}),      # B-321: a call left at the deadline
               "returned_unchanged": unchanged, "returned_checkpoint": fell_back,
               **({"returned_why": _why_returned(run, verdict, state)} if unchanged else {}),      # B-508: for the run's one line
               "checkpoint": None if checkpoint is None else {"judgement": checkpoint["judgement"], "items": checkpoint["items"],
                                                              **({"look": True} if checkpoint.get("look") else {})},
               "zones_judged": _zones_judged((checkpoint.get("with_spokes") or checkpoint)["verdict"] if fell_back
                                             else verdict if verdict.get("ok") else {}),
               "grid_step_mm": router.grid.step,
               "memory": {"peak_working_set_mb": round(max(clock.memory_peak, working_set_mb(peak=True) or 0.0)),
                          "limit_mb": clock.memory_limit,
                          "stopped_at_mb": None if clock.memory_stopped_at is None else round(clock.memory_stopped_at)}}
    if shut is not None:                                    # B-307: the exits, what lies inside, what the judge named
        summary["closure"] = closure_module.said(router, final, connectivity, rows)
    run.fact(**summary)
    settled["fell_back"], settled["checkpoint"], settled["zones_judged"] = fell_back, checkpoint, summary["zones_judged"]
    settled["spokes_left"] = state.get("spokes_left")
    settled["spokes_first"] = state.get("spokes_first")
    settled["look"] = state.get("look")
    settled["not_judged"] = state.get("not_judged")           # B-315
    settled["deadline"] = state.get("deadline")               # B-321 (V2-ROUTE-DEADLINE)
    _report(run, router, critical, general, plan, total, by_net, backend, settled, losses, clock)
    if unchanged and same_board:
        run.candidate(project.pcb_path, unchanged=True)      # byte for byte the input: no judge is needed for it
    elif unchanged:                                          # parts were placed before: the placed board without copper of this run
        run.candidate(pristine.pcb_path if came_less is None else came_less["target"],      # (B-326: under a closure)
                      new_items=settled["new_items"], moved_parts=moved_parts, classes=classes,
                      currents=currents, declared_regions=[], profile=judged_as, planes=promised)
    else:
        run.candidate(target, new_items=settled["new_items"], moved_parts=moved_parts, classes=classes, currents=currents,
                      declared_regions=settled["declared"], profile=judged_as, planes=promised)
    if ended is not None and module is None and not wanted and not moved_parts and laid is None and same_board \
            and not state.get("deadline"):                  # (B-321: a run that ended on its deadline begins no second run)
        # B-352: what `command` hands a second router's run once this function has ended (pcbx.route.backends._second)
        ended.update(own_board=final, own_open=sum(by_net.values()), classes=classes, currents=currents, profile=judged_as,
                     planes=promised, judgement_s=float(settled.get("longest") or (early or {}).get("longest") or 0.0))
    return summary


def _letters(run: Run, board: Board) -> int:
    """The texts of the board on copper layers as KiCad draws them - their letters, not the boxes round them (task
    C-702, `Board.use_text_outlines`) - before the fields and the exact check are built from the board. On
    pic_programmer the box of the text '1=>>' closed the lanes of /VPP{slash}MCLR: a track 1.02 mm from the box lies
    2.34 mm from the letters, and KiCad's own DRC measures to the letters. KiCad is asked about the run's INPUT - one
    job per board file, read from ES/tmp afterwards; the texts keep their uuids through every fill and every save of
    the run - and a text whose outline does not lie in its box on `board` keeps the box. A board without text on
    copper asks nothing. When KiCad cannot be asked the boxes stay: they refuse some copper KiCad would accept, never
    the other way round. -> the number of texts that got their outline."""
    if not any(drawing.get("kind") == "text" and drawing.get("owner") is None for drawing in board.copper_graphics):
        return 0
    try:
        outlines = kicad.text_outlines(run.project.pcb_path)
    except (kicad.KiCadError, OSError, ValueError) as error:
        run.log(f"route: KiCad gave no outlines of the texts on copper ({type(error).__name__}: {str(error)[:200]}) - "
                f"their boxes are kept clear instead of their letters")
        return 0
    count = board.use_text_outlines(outlines)
    if count:
        run.log(f"route: {count} text(s) of the board on copper are kept clear by their letters, not by the boxes round them")
    return count


def _noise_keeper():
    """BUILDER-C's `keep_noise_off` of pcbx.place.placer (B-351, switch L-750: HR-SI-05, noisy copper stays off the pads
    of a sensitive part that was placed) - or None where the placer of this tree has no such name yet. This file may
    stand in a tree before B-351's placer.py does (the coordinator, 2026-12-06 03:59); a place flow there is what it
    was before that line came."""
    try:
        from ..place.placer import keep_noise_off
    except ImportError:
        return None
    return keep_noise_off


def _lattice_vias_said(run: Run, router: Router) -> int:
    """B-356 (switch L-754; pcbx.route.core says where it acts): the vias of this run are smaller than their net class's
    where the cell of the board is doubled and the class's via stands between two rows of the lattice. That changes
    something outside a net - one row of deviations.csv for each size (`Router.vias_on_the_lattice`). A router that
    fitted nothing, or a core.py that knows no such thing, says nothing. -> rows written"""
    rows = 0
    for fitted in getattr(router, "vias_on_the_lattice", list)():
        was, now = fitted["class_mm"], fitted["laid_mm"]
        run.deviation("route", "the vias of this run", "other", item="via below its net class's size",
                      value=f"{now[0]:g} / {now[1]:g} mm", limit=f"{was[0]:g} / {was[1]:g} mm",
                      reason=f"{was[0]:g} -> {now[0]:g} mm, the drill as it is: the cell of this board is doubled to "
                             f"{router.grid.step:g} mm and a via of the class's size stands between two rows of that lattice; "
                             f"the smaller one is no smaller than the board's own least via",
                      recovery_step="route the board on the fine grid, or give the net class the smaller via")
        rows += 1
    return rows


def _brought_along(run: Run, board: Board, laid: Optional[Iterable[str]]) -> List[object]:
    """The tracks and vias of `board` that are copper of this run although another stage laid them before `lay` was
    called (BUILDER-C's place - route - lock loop saves the copper of its blocks, locked, into the board of run.work):
    those `laid` names by uuid, or - `laid` None - those the board has and the run's input has not (the comparison
    the judge makes). An input that is the board itself brought nothing. -> the items, in the order of the board."""
    items = list(board.tracks) + list(board.vias)
    if laid is not None:
        wanted = {str(uuid) for uuid in laid}
        return [item for item in items if item.uuid in wanted]
    if sha256_of(run.work.pcb_path) == run.input_sha256:
        return []
    source = Board.load(run.project.pcb_path)
    known = {item.uuid for item in list(source.tracks) + list(source.vias)}
    return [item for item in items if item.uuid not in known]


def _connections_needed(board_path: Path, board: Board) -> int:
    """The connections the netlist needs, as KiCad counts them: the unconnected items of the board without tracks, vias
    and zone fills (ACCEPTANCE section 2, column Connections). Pads of one footprint that share a number count each -
    KiCad joins them only through copper - which Board.connections_total leaves out."""
    try:
        from .connectivity import Connectivity
        bare = Board.load(board_path)
        bare.strip_routing()
        return int(Connectivity(bare).open_count())
    except Exception:                                       # the count of the pads is the fallback
        return int(board.connections_total())


# --------------------------------------------------------------------------------------------- backends
def _flow_by_the_plan(run: Run, options: dict, plan: dict) -> Optional[dict]:
    """B-365 (BUILDER-B), behind the switch L-761: THE FLOW FOR A BOARD WITH TWO SIGNAL LAYERS BESIDE PLANES. On such a
    board (video_4layer: 1458 connections on F.Cu and B.Cu) the own router lays what its time holds net by net and
    leaves two thirds open; the vendored router FLOW_BACKEND joins half of the board in ten minutes. Two rows measured
    it (2026-12-06, tmp/builder-b/t1_video/ROW_F2B.md): 955 open connections brought to 360 in three passes, and 325
    open of KiCad's 499 at the end where the own router alone publishes its checkpoint with all 499. So the general
    nets go to that router as a row that names it has it - its own passes, its own guards (FLOW_SETTINGS is empty) -,
    its copper is held to the engine's own judgement at the adoption (L-702), and the own retry list gets the time
    that is left, with the look for its end (L-724). TWO THINGS WERE TRIED ON TOP AND ARE OUT, each by its own row
    (tmp/builder-b/b365/EVIDENCE.md): the router held to its first pass (57 connections more open, 36 won back: D-424)
    and the guard under the fast tracks as wide as the ground zone's clearance asks (it saved two fast nets at the
    adoption and cost the router 11 connections in its first pass and all its second and third won: D-428).
    ASKED ONLY where the row names no router and no nets, and the plan gives the board exactly two layers that carry
    signals and planes on every other one. Where the switch is on and one of FLOW_NEEDS is off, or the router is not
    there, the flow does not act and one line of the log says why.
    -> None: the own router lays the general nets, as it did. Else {"backend", "module", "rules": a function that
    lays the flow's settings over `backend_options` of the rules handed to the backend (the run's own rules and its
    rules.json are not touched), "fact": what run.json says of it}."""
    if options.get("backend") or options.get("nets"):
        return None
    layers = [layer for layer in (plan or {}).get("layers") or [] if isinstance(layer, dict)]
    signals = [str(layer.get("name")) for layer in layers if layer.get("role") in ("signal", "signal_no_fast")]
    planes = [layer for layer in layers if layer.get("role") in ("gnd_plane", "power_regions")]
    if len(signals) != 2 or not planes or len(signals) + len(planes) != len(layers):
        return None
    from .. import improve
    if not improve.on("L-761"):
        return None
    off = [switch for switch in FLOW_NEEDS if not improve.on(switch)]
    if off:
        run.log(f"route: the plan gives the board two signal layers beside planes ({', '.join(signals)}), but "
                f"{', '.join(off)} {'is' if len(off) == 1 else 'are'} off - the flow of L-761 ({FLOW_BACKEND}, then the own "
                f"retry list) needs the judge's question at the adoption (L-702), the look (L-724) and "
                f"the edge as the file has it (L-762): it does not act on this run, the own router lays the general nets")
        return None
    module = _backend(FLOW_BACKEND)
    usable, why = module.available()
    if not usable:
        run.log(f"route: the flow of L-761 does not act on this run - {FLOW_BACKEND} is not available ({why}): the own "
                f"router lays the general nets")
        return None
    run.log(f"route: two signal layers beside planes ({', '.join(signals)}) and no router named - the general nets go to "
            f"{FLOW_BACKEND} with its own passes, then to the own retry list with the look for its end (L-761)")

    def handed(rules: dict) -> dict:
        given = dict((rules or {}).get("backend_options") or {})
        given[FLOW_BACKEND] = dict(given.get(FLOW_BACKEND) or {}, **FLOW_SETTINGS)
        return dict(rules or {}, backend_options=given)

    return {"backend": FLOW_BACKEND, "module": module, "rules": handed,
            "fact": {"switch": "L-761", "signal_layers": signals, "settings": dict(FLOW_SETTINGS)}}


def backend_failed(name: str, result: dict) -> List[dict]:
    """B-335: the backends of one call whose PROGRAM CRASHED - `failed` of `best` (one row a backend), or the one
    backend's own `crashed` (no session file with an error exit, a process that left no result, one that raised) -
    as [{"name", "exit", "last"}]; [] where none did. Freerouting failed so from noon of 2026-12-10 on a runner's long
    paths, `best` fell to the next router without a word, and rows were measured without it: what crashes is NAMED -
    `backend_failed` at the top of run.json and one line of the log."""
    failed = [{"name": str(row.get("name")), "exit": row.get("exit"), "last": str(row.get("last") or "")[:200]}
              for row in result.get("failed") or []]
    crashed = result.get("crashed")
    if not failed and crashed:
        failed = [{"name": str(result.get("backend") or name), "exit": crashed.get("exit"),
                   "last": str(crashed.get("last") or "")[:200]}]
    return failed


def _backend(name: str):
    """The module of an external backend, None for the own router. InputError for a name that is no backend."""
    from . import backends
    if name == "own":
        return None
    if name == "best":                                      # every external backend on the same board, the best adopted result
        best = getattr(backends, "best", None)
        if not callable(best):
            raise InputError("--backend best: this build of pcbx has no pcbx.route.backends.best")
        return _Best(best)
    try:
        return backends.load(name)
    except backends.BackendError as error:
        raise InputError(f"--backend {name}: {error}") from error


def _engine_question(run: Run, router: Router, board: Board, before: Optional[dict], classes: dict, currents: dict, profile,
                     moved_parts: Sequence[str], planes: Optional[dict], judgement_s: float):
    """Task B-318 (BUILDER-B's adoption gate; behind the switch L-702 of pcbx.improve): the question this stage puts to
    its judge at its end, as a callable for the gate of an external router - None while the switch is off.

        ask(candidate path, {"tracks": [uuid], "vias": [uuid]}, checked=None)   the uuids: the ROUTER's copper on that board

    -> the verdict of Run.judge for that board: the copper this run laid before the backend is counted in, the ground
    planes the run promised are handed in (D-194). A refusal carries `take_off` - of the uuids asked about, what this
    stage's own take-off would take for it: the copper the breaks name; for a promised ground plane that was lost only
    the pieces that bring it back (`_takers_to_free`); nothing for HR-MFG-04 (the teardrop flags are set by this stage
    after the take-over). The gate takes the pieces of `take_off` off: one blame for both stages.
    ask.seconds: what one call of the judge takes on this board - `judgement_s` (the mean of the run's judgements so
    far) and then the longest of the asks; ask.asked: how often the question was put.
    B-318R: `checked` - the gate's own fill and check of that candidate (a pcbx.checker.drc.run result) - goes on to
    Run.judge, which uses it instead of a fill and a check of its own where its inputs are the candidate's as it stands.
    ask.context_of - the board whose project this judgement is made under, the run's input (None where the run names
    no project) - and ask.parity say how this judge asks KiCad, so that the gate can make its own round the same way."""
    from .. import improve
    if not improve.on("L-702"):
        return None
    from types import SimpleNamespace
    own = _new_items(router, board)
    declared = sorted({f"{zone.net} @ {layer}" for zone in board.copper_zones if (zone.name or "").startswith("pcbx region")
                       for layer in zone.layers})

    def would_take(verdict: dict, candidate: Path, asked: Set[str]) -> List[str]:
        chosen: Set[str] = set()
        read = None                                         # the candidate board, read only when a plane was lost
        for entry in verdict.get("breaks", []):
            if entry.get("rule") == "HR-MFG-04":
                continue
            named = {str(uuid) for uuid in entry.get("uuids") or []}
            if named & asked and entry.get("rule") == "HR-SI-01" and (verdict.get("ground_planes") or {}).get("lost"):
                if read is None:
                    laid = Board.load(candidate)
                    known = [item for item in list(laid.tracks) + list(laid.vias)]
                    read = (laid, SimpleNamespace(laid=known, rules_json=router.rules_json, parameters=router.parameters))
                on_board = {item.uuid for item in read[1].laid}
                fewer = _takers_to_free(read[1], read[0], before, verdict, entry, named & on_board, only=asked)
                if fewer is not None:
                    named = fewer
            chosen |= named & asked
        return sorted(chosen)

    def ask(candidate, items: dict, checked: Optional[dict] = None) -> dict:
        started = time.time()
        asked = {str(uuid) for key in ("tracks", "vias") for uuid in items.get(key, ())}
        both = {"tracks": list(own["tracks"]) + [str(uuid) for uuid in items.get("tracks", ())],
                "vias": list(own["vias"]) + [str(uuid) for uuid in items.get("vias", ())], "zones": list(own["zones"])}
        verdict = run.judge(Path(candidate), new_items=both, moved_parts=moved_parts, classes=classes, currents=currents,
                            declared_regions=declared, profile=profile, planes=planes, checked=checked)
        if not verdict.get("ok"):
            verdict = dict(verdict, take_off=would_take(verdict, Path(candidate), asked))      # a copy: Run keeps its verdicts
        ask.seconds = max(ask.seconds, time.time() - started)
        ask.asked += 1
        said = "; ".join(f"{entry['rule']} ({entry.get('findings', '?')})" for entry in verdict.get("breaks", [])[:8])
        run.log(f"the adoption gate asks the judge about the router's board (ask {ask.asked}, {time.time() - started:.0f} s): "
                + ("accepted" if verdict.get("ok") else f"refused - {said}; {len(verdict['take_off'])} of the router's "
                                                        f"{len(asked)} items would be taken off")
                + ("; KiCad was not asked again - the gate's own fill and check of this board were read"
                   if (verdict.get("after_checked") or {}).get("used") else ""))
        return verdict

    ask.seconds = float(judgement_s)
    ask.asked = 0
    # B-318R: the project this judgement is made under - the run's input; a run that names none: None, and the gate
    # asks KiCad beside the copy's project as it always did (pcbx.route.backends._adopt.the_judges_way)
    ask.context_of = getattr(getattr(run, "project", None), "pcb_path", None)
    ask.parity = True                              # ... and KiCad holds the board against its schematic where it has one
    return ask


class _Best:
    """pcbx.route.backends.best in the shape of a backend module (NAME, available, run)."""
    NAME = "best"

    def __init__(self, function):
        self.function = function

    def available(self) -> Tuple[bool, str]:
        return True, "the best adopted result of the external backends (pcbx.route.backends.best)"

    def run(self, board_path, out_path, nets, protected, rules, layer_plan, time_limit_s, log_path, judge=None) -> dict:
        if judge is None:
            return self.function(board_path, out_path, nets, protected, rules, layer_plan, time_limit_s, log_path)
        return self.function(board_path, out_path, nets, protected, rules, layer_plan, time_limit_s, log_path, judge=judge)


def _through_backend(run: Run, module, board: Board, router: Router, in_force: Project, pristine: Project, nets: List[str],
                     critical: dict, rules: dict, plan: dict, clock: _Clock, classes: dict, in_pad: bool,
                     ask=None) -> Tuple[Board, Router]:
    """The general nets through an external backend (INTERFACES 7). It gets a COPY of the board as it is - the
    critical nets laid and locked, beside the copy's project files - with those nets protected, and brings back a
    board that passed the adoption gate (BUILDER-B: no net worse, no new DRC error, rails in one piece) or nothing.
    `ask` (B-318, None unless the switch L-702 is on): the stage's own question for the backend's adoption gate
    (`_engine_question`), handed to a backend whose run() takes `judge`.
    -> (board, router) to go on with: the backend's board with a router of its own, or what came in."""
    name = module.NAME
    usable, why = module.available()
    if not usable:
        run.log(f"backend {name} is not available ({why}): the own router lays the general nets")
        from .backends import own as own_module
        own_module.lay(router, nets, clock.left, run=run)
        return board, router
    scratch = run.scratch(f"backend_{name}")
    given = board.save(scratch / "in" / board.path.name)
    kicad.copy_project_context(in_force.dir, given.parent, in_force.name, in_force.name, with_schematic=False)
    out = scratch / "out" / board.path.name
    out.parent.mkdir(parents=True, exist_ok=True)
    left = clock.left()
    limit = BACKEND_DEFAULT_S if left >= 1e8 else max(30.0, BACKEND_SHARE * left)
    protected = sorted(set(critical["nets"]) | {net for net in board.net_pads() if net and net not in nets})
    started = time.time()
    try:
        more = {}
        if ask is not None:                                 # B-318: only a backend that takes the question gets it
            import inspect
            try:
                takes = "judge" in inspect.signature(module.run).parameters
            except (TypeError, ValueError):
                takes = False
            if takes:
                more["judge"] = ask
        result = module.run(given, out, list(nets), protected, rules, plan, limit, scratch / "log.txt", **more)
    except Exception as error:                              # a backend that raises has brought nothing
        result = {"ok": False, "notes": [f"{type(error).__name__}: {error}"],
                  "crashed": {"exit": None, "last": f"{type(error).__name__}: {error}"[:200], "what": "it raised"}}
    notes = "; ".join(str(note) for note in (result.get("notes") or [])[:3])
    run.fact(backend_result={"ok": bool(result.get("ok")), "seconds": round(time.time() - started, 1), "limit_s": round(limit, 1),
                             "backend": result.get("backend", name), "tried": result.get("tried"),
                             "routed_nets": len(result.get("routed_nets") or []), "failed_nets": len(result.get("failed_nets") or []),
                             "stripped_nets": len(result.get("stripped_nets") or []), "notes": (result.get("notes") or [])[:6]})
    failed = backend_failed(name, result)
    if failed:                                              # B-335: a backend whose PROGRAM CRASHED is said loudly - at the
        run.fact(backend_failed=failed)                     # top of run.json and in one line of the log
        run.log("BACKEND FAILED: " + "; ".join(f"{row['name']} (exit {row['exit']}) - {row['last']}" for row in failed)
                + " - this run is measured without " + ("it" if len(failed) == 1 else "them"))
    taken, added = None, []
    if result.get("ok") and out.is_file():
        taken = Board.load(out)
        known = {item.uuid for item in list(board.tracks) + list(board.vias)}
        added = [item for item in list(taken.tracks) + list(taken.vias) if item.uuid not in known]
    if not added:
        run.log(f"backend {name} brought nothing to take over ({notes[:300]}): the own router lays the nets")
        from .backends import own as own_module
        own_module.lay(router, nets, clock.left, run=run)
        return board, router
    taken.seed_uuids(f"{run.options.get('seed') or 0}:after {name}")
    other = _router_on(run, taken, router, in_force, classes, in_pad, added=added)
    for net in nets:
        open_now = max(0, len(other.groups(net)) - 1)
        other.results[net] = {"net": net, "connections": open_now, "routed": 0, "open": open_now, "tries": 1, "items": [],
                              "reasons": [f"no path: left open by the backend {name}"] if open_now else []}
    run.log(f"backend {name}: {len(added)} items taken over, {len(result.get('routed_nets') or [])} nets joined, "
            f"{len(result.get('failed_nets') or [])} still open ({notes[:200]})")
    return taken, other


def _router_on(run: Run, board: Board, earlier: Router, in_force: Project, classes: dict, in_pad: bool, added: Sequence[object] = ()) -> Router:
    """A router on a board that was written and read again (KiCad filled it, or a backend brought it back): the same
    rules, and everything the earlier router knew - what the run laid (found again by uuid), the results per net,
    the pads held back, the crystals kept free, the reference under the fast nets, the isolated fills kept whole."""
    _letters(run, board)
    router = Router(board, Rules(board, in_force.pro, in_force.dru), earlier.rules_json, earlier.plan,
                    step=earlier.grid.step, in_pad=in_pad, log=run.log)       # (B-010: one cell for the whole run - the first router's)
    router.exact.tabs = dict(getattr(earlier.exact, "tabs", None) or {})    # B-358: the tabs of the board, as first read
    by_uuid = {item.uuid: item for item in list(board.tracks) + list(board.vias)}
    router.laid.extend(by_uuid[item.uuid] for item in earlier.laid if item.uuid in by_uuid)
    router.laid.extend(added)
    router.results.update(earlier.results)
    router.capacity.update(earlier.capacity)
    router.held.update(earlier.held)
    if getattr(earlier, "closed_by_rule", None):           # B-317: the pads a crystal's keep-out closes, as first found
        router.closed_by_rule = {net: dict(pads) for net, pads in earlier.closed_by_rule.items()}
    router.keep_out_crystals(classes)
    if getattr(earlier, "noise_off", None) is not None:    # B-351 (L-750): repeated from what the earlier router keeps - the
        from ..place.placer import keep_noise_off            # switch is not asked again
        keep_noise_off(router, classes, repeat=earlier)
    router.need_reference(classes)
    router.guard_reference(router.laid)
    router.keep_islands(earlier.island_zones)             # the isolated fills of the input, as they are on this board
    if getattr(earlier, "closure", None) is not None:      # B-307: under a closure the closure's router on every board -
        from . import closure as closure_module           # the closure laid over it, the areas' copper locked
        closure_module.carry(router, earlier)
    # the guard of the pours (CASE-005, B-313 (e)) and the release of a pad go on with the new router. They had stayed
    # behind with the first one since the judge is asked after the critical nets (B-311): the nets laid afterwards
    # cut pads off their pours and squeezed them unseen (h743_fc, 2026-12-02: '/GND 1 -> 7' at the last judgement,
    # 254 items of 23 nets taken off for it)
    before = next((guard for guard in earlier.guards if isinstance(guard, power_module.Pours)), None)
    if before is not None:
        pours = power_module.Pours(router)
        pours.released |= before.released
        pours.refused |= before.refused
        pours.unrelease()                                 # a pad whose own copper is not on this board hangs on its pour again
        router.guards = [guard for guard in router.guards if not isinstance(guard, power_module.Pours)] + [pours]
        router.release = lambda net, pad: power_module.release(router, pours, net, pad)
    return router


def _isolated_zones(before: Optional[dict]) -> Set[str]:
    """The uuids of the zones KiCad's DRC report of the INPUT names under `isolated_copper` (the judge's own check of
    the input, pcbx.gate.before_state): their fill hangs on nothing there - for Router.keep_islands. A report that
    is not there or cannot be read names none."""
    path = Path(str((before or {}).get("report") or ""))
    if not path.is_file():
        return set()
    try:
        report = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return set()
    return {str(item.get("uuid")) for entry in report.get("violations", []) if entry.get("type") == "isolated_copper"
            and not entry.get("excluded") for item in entry.get("items", []) if item.get("uuid")}


# --------------------------------------------------------------------------------------------- the judge, asked early
def _locked(router) -> dict:
    """B-307: uuid -> "Track" | "Via" of the copper of the proven areas (pcbx.route.closure) - {} without a closure."""
    locked = getattr(router, "locked", None)
    return locked if isinstance(locked, dict) else {}


def _of_the_closure(router, pieces) -> list:
    """B-307: what of these pieces would enter a closed polygon - asked where an exact check is not the router's own."""
    return router.edge_problems(pieces) if getattr(router, "closure", None) else []


def _new_items(router: Router, board: Board) -> dict:
    live = {item.uuid for item in list(board.tracks) + list(board.vias)}
    locked = _locked(router)                                # B-307: in no `laid`, and declared all the same
    return {"tracks": [item.uuid for item in router.laid if type(item).__name__ == "Track" and item.uuid in live]
                      + [uuid for uuid, kind in locked.items() if kind == "Track" and uuid in live],
            "vias": [item.uuid for item in router.laid if type(item).__name__ == "Via" and item.uuid in live]
                    + [uuid for uuid, kind in locked.items() if kind == "Via" and uuid in live],
            "zones": [zone.uuid for zone in board.copper_zones if (zone.name or "").startswith("pcbx region")]}


def _width_planes(rules: dict, plan: dict, log) -> List[str]:
    """The layers the run's own gate grants the plane factor on: those rules.json sized its widths with (K-221) - and,
    with the switch V2-WIDTH-PLANES (B-211; v1's B-359 / L-731), none that carries NO ground on the judge's fill of the run's input
    (`commitment.evidence`): a rules.json derived before, or handed in, may still name such a layer, and the gate then
    says of copper sized with it what the judge will say."""
    from .. import improve
    planes = list(rules.get("planes") or [])
    if not planes or not improve.on(planes_module.SWITCH):
        return planes
    evidence = (plan.get("commitment") or {}).get("evidence") or {}
    empty = [layer for layer in planes if layer in evidence and float(evidence[layer].get("ground_fill") or 0.0) <= 0.0]
    if empty:
        log(f"route: {', '.join(empty)} - named by rules.json as a plane beside its conductors - carries no ground on the input: "
            f"the run's own gate grants no plane factor on it (V2-WIDTH-PLANES)")
    return [layer for layer in planes if layer not in empty]


GATE_PLANE_AREA = "V2-GATE-PLANE-AREA"                      # B-333


def _width_plane_areas(rules: dict, width_planes: Sequence[str], log=None) -> Dict[str, dict]:
    """B-333 (switch V2-GATE-PLANE-AREA; off: {} and nothing is said - the promise is the old one, key for key).
    The AREA of each plane the run's own gate grants the plane factor on, as rules.json sized its widths with it.
    IPC-2152's plane factor has two parts - the distance to the plane and its area (the frozen calculator: 0.94 from
    20 in2, 0.89 from 40 in2). rules.json sizes with both (`plane_area_in2`: PLANE_AREA_SHARE of the fillable area of
    the layer - pcbx.rules.planes.plane_area_in2: "the least ground copper a ground plane layer has ... the judge takes
    the measured fill ..., which is at least that"). The promise named the layers alone (K-221), so
    checks_current.plane_of found no `ground_mm2`, the calculator took the area factor as 1.0, and the run's own gate
    and its own readings (small_on_the_fill, the necks of the pours, the count of a judgement) asked MORE width than
    the run's rules laid and than the benchmark's judge asks of the same board.
    system76_launch.route, night 3 (2026-12-10), all four sides, v1.0.0 among them: rules 0.92 mm for 3 A on F.Cu
    (In1.Cu at 0.48 mm, 46.46 in2 -> 0.89 -> 0.9177 mm), the judge the same (N-001b: In1.Cu's largest piece,
    50.2 in2), the run's own reading 1.0128 mm - `0.920 mm for 3 A (mesh), needs 1.013 mm (HR-PWR-01)`: 259 items of
    +3V6 and GND laid at the rules' width and taken off again, 201 of the row's 762 open connections.
    Named ONLY where the calculator gives the area a factor: below 20 in2 the factor is 1.0 with or without an area,
    and the promise stays what it was, key for key - there the switch is not even asked (pcbx.improve.used names it
    on the boards it acts on, and on no other).
    -> {layer: {"ground_mm2": mm2}} - the form of the judge's own planes.json (`layers`), which Context.planes carries
    to checks_current.plane_of; the mm2 are never read back as less than the rules' in2 (the judge divides by the same
    number: an area of exactly 20 or 40 in2 stays on its side of the step). {}: nothing to name, or the calculator
    could not be asked - the promise is the old one."""
    known = rules.get("plane_area_in2") or {}
    if not known or not width_planes:
        return {}
    import math
    from .. import improve
    try:
        from ..checker import checks_current
        per_in2 = float(checks_current.MM2_PER_IN2)
        factors_of = checks_current.reference_calc().ipc2152_modifiers
        out: Dict[str, dict] = {}
        for layer in width_planes:
            area = float(known.get(layer) or 0.0)
            if area <= 0.0 or factors_of(1.0, 35.0, 1.6, area, 1.0)["m_plane_area"] >= 1.0:
                continue                                     # no factor for an area this small: nothing to name
            mm2 = area * per_in2
            while mm2 / per_in2 < area:
                mm2 = math.nextafter(mm2, math.inf)
            out[layer] = {"ground_mm2": mm2}
    except Exception as error:                               # the promise without an area is the old one: nothing is lost
        if improve.on(GATE_PLANE_AREA) and log is not None:
            log(f"route: the area of the width planes was not named to the run's own gate ({type(error).__name__}: "
                f"{str(error)[:160]}) (V2-GATE-PLANE-AREA)")
        return {}
    if not out or not improve.on(GATE_PLANE_AREA):
        return {}
    if log is not None:
        log("route: the run's own gate is told the area of " + ", ".join(f"{layer} ({float(known[layer]):g} in2)" for layer in out)
            + " - what rules.json sized its widths with: the plane factor of IPC-2152 is the plane's distance AND its area, "
              "and without the area the gate asks more width than the rules laid (V2-GATE-PLANE-AREA)")
    return out


def _promise(plan: dict, classes: dict, judged_input: Board, board: Board, options: dict,
             bare: Optional[Callable[[], Board]] = None, said: Optional[Callable[[str], None]] = None) -> dict:
    """D-194: what of the ground planes the plan relies on the engine promises the judge (pcbx.rules.planes.commitment),
    measured the judge's way on the judge's own fill of the run's INPUT - `judged_input`; `board` is the fill of the board
    the stage routes, the same object where no parts were placed first.
    B-357 (BUILDER-C's task, switch L-755; the lines here are plain and act only where the caller's options say
    `promise_on: "placed"`): the input of a place flow comes with its parts outside the board, and its fill shows ground
    where the placed board has the pads of its parts. There the share of the board WITH ITS PARTS PLACED AND WITHOUT THE
    COPPER OF THIS RUN (`bare()`: `_placed_without_its_copper`; the coordinator's ruling of 2026-12-06 03:17) decides a
    layer on which it is the SMALLER of the two - a promise is given up for what no take-off cures, the pads of the
    parts, and not for copper of the run's own blocks, which the gate names and the take-off answers. It can only take
    a promise away: a layer that is no plane on the input is not promised newly, whatever the placed board shows. Where
    the placed share decided, the words say whose number it is - the layer's `basis` in the evidence and its note
    (layer_plan.json, the log's 'route: ...' line, report.md): '... with ground with the parts placed (a % on the input
    as the board came - the smaller decides, L-755)'.
    Without the option, or where the board is the input: `commitment(plan, ground_shares(the input))`, as before - and
    `bare` is not called.
    AN ERROR IN MEASURING THE PLACED BOARD NEVER COSTS THE RUN ITS BOARD (BUILDER-C's pair ecc83_tube_amp.place of
    2026-12-06 04:20: an accepted placement stood there and the run left nothing): whatever `bare()` or the measure of
    its board raises is caught here, `said` (the caller's log) gets one sentence of it, and the input alone decides, as
    before - the switch did not act on that run, and the sentence says so."""
    ground = planes_module.ground_nets_of(classes)
    shares = planes_module.ground_shares(judged_input, ground)
    came: Dict[str, float] = {}                             # layer -> its share on the input, where the placed board's decides
    if judged_input is not board and (options or {}).get("promise_on") == "placed":
        try:
            measured = planes_module.ground_shares(bare() if bare is not None else board, ground)
        except Exception as error:                          # a measurement that fails does not cost the run its board
            measured = {}
            if said is not None:
                said(f"route: the board with its parts placed could not be measured without the copper of this run "
                     f"({type(error).__name__}: {' '.join(str(error).split())[:300]}) - the promise to the judge is made on "
                     f"the input alone, as before: L-755 did not act on this run")
        for layer, share in measured.items():
            if share < shares.get(layer, 0.0):
                came[layer], shares[layer] = shares.get(layer, 0.0), share
    promise = planes_module.commitment(plan, shares)
    for layer, on_input in came.items():
        written = f"KiCad fills {shares[layer] * 100:.1f} % of the fillable board area with ground on the input"
        now = (f"KiCad fills {shares[layer] * 100:.1f} % of the fillable board area with ground with the parts placed "
               f"({on_input * 100:.1f} % on the input as the board came - the smaller decides, L-755)")
        record = (promise.get("evidence") or {}).get(layer)
        if record is not None:
            record["basis"] = str(record.get("basis", "")).replace(written, now)
        promise["notes"] = [note.replace(written, now).replace(" is no ground plane on the input - ", " is no ground plane with the parts placed - ")
                            if note.startswith(f"{layer} (") else note for note in promise.get("notes") or []]
    return promise


def _placed_without_its_copper(run: Run, pristine: Project, board: Board, laid: Optional[Iterable[str]]) -> Board:
    """B-357 (L-755; the coordinator's ruling of 2026-12-06 03:17): the board with its parts placed and WITHOUT the copper
    of this run - the tracks and vias of the blocks -, as KiCad fills it: what the promise of a place flow is measured
    on beside the input. `board` is the stage's own fill of the placed board (with that copper), `pristine` the placed
    board with its project files, `laid` what `lay` was told of the run's copper on it.
    Where the placed board brings no copper of the run (`_brought_along` finds none) it IS `board`, and nothing is
    filled again. Else those items are taken out of a copy of the placed board (scratch `placed_bare`, the project's
    files beside it), KiCad fills that copy once (scratch `placed_bare_filled`) and the fill is loaded.
    The bare board is LOADED FROM THE PLACED BOARD ITSELF and saved over the copy's file: a Board never writes over the
    file it was loaded from (HR-OUT-01) - loaded from the copy, this ended every place flow whose blocks bring copper
    with an internal error (BUILDER-C's pair of 2026-12-06 04:20). `pristine` is read, never written."""
    brought = _brought_along(run, board, laid)
    if not brought:
        return board
    gone = {item.uuid for item in brought}
    copy = pristine.copy_to(run.scratch("placed_bare"))
    bare = Board.load(pristine.pcb_path)
    for item in [item for item in list(bare.tracks) + list(bare.vias) if item.uuid in gone]:
        bare.remove(item)
    bare.save(copy.pcb_path)
    filled = run.scratch("placed_bare_filled") / copy.pcb_path.name
    kicad.refill_zones(copy.pcb_path, filled)
    return Board.load(filled)


ZONE_KEYS = ("literal_rule", "vias_through_zones", "zone_cuts", "region_necks", "ground_planes", "refills_without_vias")


def _zones_judged(verdict: dict, limit: int = 4000) -> dict:
    """What the judge measured on the supply zones and the ground planes of the published board (HR-SI-08 as the
    owner refined it, ACCEPTANCE_NOTES N-023: the necks, the copper lost outside the antipads, the ground planes that
    stayed planes - and `literal_rule`, what the earlier rule would have said, N-023e), for run.json. A long list is
    cut to its count and its first entries: run.json is read by people."""
    def short(value):
        if len(json.dumps(value, default=str)) <= limit:
            return value
        if isinstance(value, list):
            return {"count": len(value), "first": [short(entry) for entry in value[:5]]}
        if isinstance(value, dict):
            return {key: (short(entry) if isinstance(entry, (list, dict)) else entry) for key, entry in list(value.items())[:40]}
        return str(value)[:limit]
    return {key: short(verdict[key]) for key in ZONE_KEYS if key in verdict}


def _refused_with_no_time_left(early: Optional[dict], checkpoint: Optional[dict], router) -> bool:
    """B-319: did the judgement after the critical nets come back REFUSED with no time for another (`out_of_time`), is
    there no accepted board to fall back to, and was nothing laid since? Then the last settle has the same board to
    show the judge and no time to do it: it is not asked again."""
    if checkpoint is not None or not early or not early.get("out_of_time") or (early.get("verdict") or {}).get("ok"):
        return False
    new = early.get("new_items") or {}
    return {item.uuid for item in router.laid} == set(new.get("tracks") or ()) | set(new.get("vias") or ())


def _a_judgement_fits(run: Run, router: Router, target: Path, classes: dict, currents: dict, state: dict) -> bool:
    """B-315 (D-065): does ONE judgement of this board fit? Asked by `_settle` before the first judgement of a run has
    come back - until then the stage knows of a judgement only what KiCad's check of the EMPTY input took. The work
    the judge will do on the necks of the pours is COUNTED once a run (pcbx.route.sized.size: the sides at the full
    width, the thinnings each asks, ONE thinning of each piece measured) ON THE FILL THE JUDGE WILL READ - `target`,
    KiCad's fill of the board with the copper of this run, which `_settle` has just made - and kept in state["sized"]
    (run.json: `judgement_sized`). NOT on the stage's working board: its zone fill is the INPUT's, and on a board
    whose pours lie on the layers the run routes on the two have little in common - the run's tracks cut a pour to
    pieces and join its pads (automation.route, two layers, 2026-12-08: on the input's fill the ground pour is ONE
    piece of 22 804 vertices with 20 pads to search, 1081 s by the count, for a judgement v1.0.0 makes in 42 s; with
    its first settle at the end of a limit of 900 s the board went back as it came). A count that fails costs nothing:
    the stage goes on as it did before. Without a time limit, and on a board with no side at the full width,
    everything fits.
    What it is held against: the time the limit leaves - or what the stage held back for its end before anything was
    counted, where that is more (a judgement that the old guess covers is asked as it always was, late or not). Once
    a judgement was found to fit, a later round of the same settle - a reading or a mend has taken its time - asks
    again with that old guess ON TOP of what is left: the judge may then end as late as the stage's end always could.
    B-319: where the count is two numbers (the judge searches the sides of a piece together: at least and at most,
    `bounds`), the judgement is asked only where even the MOST fits - between the two the count cannot promise that it
    comes back in time, and it is not asked (state["not_judged"] says both numbers; `judgement_sized.sure` is false).
    -> True: it fits; the count is what the clock holds back for one judgement from now on (`hold_for_a_judgement`).
       False: it does not. state["not_judged"] says why, the clock is closed (no more copper is laid), the log has
       the line with the numbers; `lay` returns the board as it came (`returned_unchanged`) - never no board."""
    left = run.time_left()
    if left is None:
        return True
    clock = state["clock"]
    sized = state.get("sized")
    if sized is None:
        from . import sized as sized_module
        try:
            context = power_module.judge_context(Board.load(target), classes, currents, state.get("planes"))
            sized = sized_module.size(context, room=max(left, clock.reserve))
            sized["said"] = sized_module.said(sized) if sized["pieces"] else ""
            sized["held_back_s"] = round(clock.reserve, 1)       # what the stage held back before anything was counted
            sized["counted_on"] = "KiCad's fill of the board with the copper of this run"
        except Exception as error:                               # noqa: BLE001 - a count that fails costs nothing
            run.log(f"a judgement was not sized before it is asked ({type(error).__name__}: {str(error)[:200]})")
            sized = {}
        state["sized"] = sized
        left = run.time_left()
    if not sized or not sized["pieces"]:
        return True
    counted = float(sized["seconds"]["judgement"])
    # B-319: where the judge searches the sides of a piece together the count is TWO numbers, at least and at most
    # (`bounds`, pcbx.route.sized.together_bounds). A judgement is asked only where even the MOST fits: one that does not
    # come back in time leaves the row without a board (D-065). lumenpnp_mobo.route with K-022, 2026-12-08: counted 314
    # to 3943 s with 1229 s left and asked on the least - back after 1562 s, refused, the row ended after 3423 s
    from . import sized as sized_count
    most = sized_count.most(sized, "judgement")
    held = float(sized["held_back_s"])
    room = max(left, held) if "fits" not in sized else max(left, 0.0) + held
    if most <= room:
        if "fits" not in sized:
            sized["fits"] = True
            clock.hold_for_a_judgement(counted)
            about = f"at about {counted:.0f} s" if most <= counted + 0.5 else f"between {counted:.0f} and {most:.0f} s"
            run.log(f"one judgement of this board is counted {about} before the first is asked - {sized['said']}; "
                    f"{max(left, 0.0):.0f} s of the limit are left, {clock.reserve:.0f} s are held back from now on (B-315)")
        return True
    sized["fits"] = False
    sized["sure"] = counted > room                          # even the least does not fit: certain
    if sized["sure"]:
        least = "at least " if sized.get("at_least") else "about "
        why = (f"no judgement of a board with copper of this run fits the time limit: one takes {least}{counted:.0f} s by the "
               f"count ({sized['sides']} sides of pours at the full width of their net's current, each searched for its widest "
               f"way) and {max(left, 0.0):.0f} s were left")
    else:                                                   # B-319: between the two the count cannot promise it
        why = (f"a judgement of a board with copper of this run is not sure to fit the time limit: one takes between "
               f"{counted:.0f} and {most:.0f} s by the count ({sized['sides']} sides of pours at the full width of their net's "
               f"current, the sides of a piece searched together) and {max(left, 0.0):.0f} s were left - a judgement that does "
               f"not come back in time leaves no board, so none is asked")
    sized["why"] = state["not_judged"] = why
    clock.closed = state["not_judged"]
    run.log(f"{state['not_judged']} - {sized['said']}. No copper of this run is published and none is laid any more: the "
            f"board is returned as it came (B-315)")
    return False


def _the_reading_fits(run: Run, state: dict) -> bool:
    """B-315 (D-065): does the reading of the fill before the judge (`_read_as_the_judge`) fit, with one judgement
    after it - as counted (state["sized"], `_a_judgement_fits`)? Without a count, without a side at the full width
    and without a limit: yes. Where it does not, the NECKS are not read (`_read_as_the_judge(with_necks=False)`: the
    run's own copper still is) and the log says so, once a run, with the numbers."""
    sized, left = state.get("sized"), run.time_left()
    if not sized or not sized.get("pieces") or left is None:
        return True
    from . import sized as sized_count
    need = sized_count.most(sized, "reading") + sized_count.most(sized, "judgement")       # (B-319: both at most)
    if need <= max(left, float(sized["held_back_s"])):
        return True
    if not sized.get("reading_left_out"):
        sized["reading_left_out"] = True
        up_to = "up to " if sized.get("bounds") else ""
        run.log(f"the necks of the pours are not read before the judge is asked (the run's own copper is): that reading "
                f"and one judgement after it are counted at {up_to}{need:.0f} s and {max(left, 0.0):.0f} s of the limit are left - "
                f"{sized['said']} (B-315)")
    return False


def _settle(run: Run, router: Router, board: Board, pristine: Project, before: Optional[dict], classes: dict, currents: dict,
            plan: dict, profile, moved_parts: Sequence[str], state: dict) -> dict:
    """Fill; join again what the fill left open (`_mend`); ask the judge; take refused copper off; ask again (at most
    SETTLE_ROUNDS + 1 judgements in one call). The stage settles TWICE - after the critical nets and at the end - so
    what has to last from one call to the next lives in `state`: {"in_force", "in_pad", "opens_before": {net: n} of
    the board before any copper, "clock", "planes": what the run promised the judge (D-194)} from the caller, and "step"
    (scratch folders), "flagged" / "flags"
    (teardrops), "taken_off", "mended", "spokes" / "spoked" (the manual spokes laid for pads KiCad called starved, and
    the pads that have one), "asked" (judgements of the run), "checkpoint" (a board the judge accepted earlier: with
    one, the last round does not take everything off, and a refusal nobody can be blamed for takes nothing off - the
    caller falls back to it instead), "clear_of" (B-341, only with L-742: {net: [(x, y, layer)]} - the places KiCad named
    when copper of the net went for a finding that names no copper; the mend lays the net again only clear of them),
    and those of v1's B-354 (carried over by C-802; only with V2-L752): "laid_again" (the nets the mend laid again once
    although they were no more open than on the input), "laid_again_now" (the copper of that laying until the judge
    has spoken: a refusal takes it off first), "again_fits" (whether the two judgements such a laying may cost still
    fit) and "longest_round".
    -> {"target": the filled board that was judged last, "verdict", "new_items", "declared", "rounds", "taken_off",
    "mended", "spokes", "flags", "router", "board" (as they are at the end), "out_of_time", "longest": seconds of the longest
    round of this call - flags, save, KiCad's fill and the judge}."""
    name = board.path.name
    flagged: List[object] = state.setdefault("flagged", [])   # pads and vias whose teardrop flag this run set on `board`
    taken_off: List[dict] = state.setdefault("taken_off", [])
    mended: List[dict] = state.setdefault("mended", [])
    spokes: List[dict] = state.setdefault("spokes", [])       # manual spokes laid for pads KiCad called starved
    for key in ("flags", "asked", "step"):
        state.setdefault(key, 0)
    fall_back = state.get("checkpoint") is not None
    target, verdict, new_items = None, {"ok": False, "breaks": []}, {"tracks": [], "vias": [], "zones": []}
    declared: List[str] = []
    asked, mends, reads = 0, 0, 0
    longest, out_of_time = 0.0, False
    while True:
        round_started = time.time()
        # B-315 (D-065): a run that was closed - no judgement of its board fits (`_a_judgement_fits`, below) - is not
        # settled again: nothing is filled, the board goes back as it came
        if state.get("not_judged"):
            verdict = {"ok": False, "breaks": [{"rule": "the time limit", "detail": state["not_judged"]}]}
            out_of_time = True
            break
        if state.get("deadline"):                               # B-321 (V2-ROUTE-DEADLINE): nor is a run whose deadline has
            verdict, out_of_time = deadline_module.left_verdict(state), True      # come - a fill or a judgement was left
            break
        _sweep_before_kicad(run, router, board, state)          # L-732 (B-324): asked only when the run's copper has changed
        tracks = [item for item in router.laid if type(item).__name__ == "Track"]
        vias = [item for item in router.laid if type(item).__name__ == "Via"]
        if _locked(router):                                     # B-307: the areas' copper is new copper for the judge too
            tracks += [item for item in board.tracks if item.uuid in _locked(router)]
            vias += [item for item in board.vias if item.uuid in _locked(router)]
        flagged = teardrops_module.unflag(board, flagged, tracks, classes)
        fresh = teardrops_module.flag(board, tracks, vias, classes)["items"]
        flagged += fresh
        state["flags"] += len(fresh)
        step = state["step"]
        state["step"] += 1
        laid = board.save(run.scratch(f"laid_{step}") / name)
        kicad.copy_project_context(pristine.dir, laid.parent, pristine.name, pristine.name, with_schematic=False)
        target = run.scratch(f"result_{step}") / name
        # (B-321, V2-ROUTE-DEADLINE: this fill and the judgement below are made under the watch of the stage's deadline -
        #  one that has not come back when the limit is near is left, and the settle ends as it ends out of time)
        if not deadline_module.in_time(state, "KiCad's fill of the board with the copper of this run", kicad.refill_zones,
                                       laid, target)[0]:       # under the input's rules: the fill the judge will see
            verdict, out_of_time = deadline_module.left_verdict(state), True
            break
        # B-315 (D-065): before the FIRST judgement of a run has come back the stage knows of a judgement only what
        # KiCad's check of the empty input took. What the judge will spend on the necks of the pours is counted HERE, on
        # the fill it will read (`_a_judgement_fits`) - and where ONE judgement does not fit, no copper of this run can
        # ever be judged: nothing is read, nothing more is laid, the board goes back as it came (lumenpnp_mobo.route,
        # 2026-12-08: the row ran into the runner's limit inside its first reading of the fill and had no board at all)
        if not state["asked"] and router.laid:
            came, fits = deadline_module.in_time(state, "the count of what one judgement of this board costs", _a_judgement_fits,
                                                 run, router, target, classes, currents, state)      # (B-321: under the watch)
            if not (came and fits):
                verdict = ({"ok": False, "breaks": [{"rule": "the time limit", "detail": state["not_judged"]}]} if came
                           else deadline_module.left_verdict(state))
                out_of_time = True
                break
        # B-303R: that fill is read as the judge will read it BEFORE the judge is asked - the necks of the
        # input's pours that got narrower (HR-PWR-01 b), the copper of this run that is too small on this fill (a, c) -
        # and the copper to blame goes with what then dangles; KiCad fills again. Read only on a board whose input
        # has zone fill of a net with a current (`pours`, known after the first reading), at most READ_ROUNDS times
        # for one settling, and not for the one judgement of _spoke_the_rest
        if before is not None and router.laid and state.get("pours", True) and reads < READ_ROUNDS and not state.get("ask_once") \
                and state["clock"].left_for_mending() > 0:      # (as the mend: out of the time held back, while two thirds are there)
            reads += 1
            # (B-315: the necks of the pours are read only where their count leaves room for one judgement after it;
            #  the run's own copper - too narrow, too few vias - is read in any case: that costs the judge's graph alone)
            if _read_as_the_judge(run, router, board, target, before, classes, currents, state,
                                  with_necks=_the_reading_fits(run, state)):
                continue
        if mends < MEND_ROUNDS and router.laid and state["clock"].left_for_mending() > 0 and not state.get("ask_once"):
            # B-354 (V2-L752): a net the mend lays again ONCE costs two judgements more where the judge refuses that copper
            # too. It is laid only where they fit and the settling still has what it has today behind them: early in
            # this call (two rounds are left after them) and with the time for five rounds as long as the longest so far
            left_now = run.time_left()
            state["again_fits"] = asked + 3 <= SETTLE_ROUNDS and (
                left_now is None or left_now >= 5.0 * max(longest, state.get("longest_round", 0.0)) + 40.0)
            again = _mend(run, router, target, classes, state, len(mended))
            if again is not None:                            # copper was added on the board KiCad just filled: fill it again
                board, router = again["board"], again["router"]
                flagged = []                                 # a board read again: which flags are this run's is in the file only
                mended.append({"nets": again["nets"], "items": again["items"], "joined": again["joined"],
                               **({"rejoined": again["rejoined"]} if again.get("rejoined") else {})})      # (B-330)
                mends += 1
                continue
        declared = sorted({f"{zone.net} @ {layer}" for zone in board.copper_zones if (zone.name or "").startswith("pcbx region")
                           for layer in zone.layers})
        new_items = _new_items(router, board)
        # B-326 (D-099; under a closure only): THE JUDGE IS SHOWN THE BOARD LESS THE STUBS OF THE EXITS NOBODY HAS MET
        # (`_less_the_unmet`: a copy, filled once more - the stage's own board keeps them for the nets still to come).
        # What this settle returns, and what a refusal is answered on, is the board that was judged
        if _locked(router):
            less = _less_the_unmet(run, router, board, pristine, laid, target, new_items, classes, state, flagged, step)
            if less is None:                                 # (B-321: its fill was left at the stage's deadline)
                verdict, out_of_time = deadline_module.left_verdict(state), True
                break
            laid, target, new_items = less
        came, verdict = deadline_module.in_time(state, "the judgement that was asked", run.judge, target, new_items=new_items,
                                                moved_parts=moved_parts, classes=classes, currents=currents,
                                                declared_regions=declared, profile=profile, planes=state.get("planes"))
        if not came:                                         # B-321 (V2-ROUTE-DEADLINE): it did not come back - no board was
            verdict, out_of_time = deadline_module.left_verdict(state), True      # judged, the settle ends out of time
            break
        asked += 1
        state["asked"] += 1
        for event in state.get("all_off_guard") or []:        # V2-L737: what the round it bought has taken, to its judgement
            if "decided_at" in event:
                event["seconds"] = round(time.time() - event.pop("decided_at"), 1)
                event["accepted"] = bool(verdict["ok"])
        longest = max(longest, time.time() - round_started)
        state["longest_round"] = max(state.get("longest_round", 0.0), longest)
        if verdict["ok"]:
            state.pop("laid_again_now", None)                # (B-354: what was laid again is in an accepted board)
            break
        said = "; ".join(f"{entry['rule']} ({entry.get('findings', '?')}): {str(entry.get('detail', ''))[:170]}"
                         for entry in verdict.get("breaks", [])[:5])
        run.log(f"the judge refuses the board (judgement {state['asked']} of the run): {said[:900]}")
        if asked > SETTLE_ROUNDS or state.get("ask_once"):     # ask_once (_spoke_the_rest): the caller has a board to keep
            break
        left = run.time_left()
        normal = 1.5 * longest + 20.0                        # one more fill and judgement of a board with copper
        empty = _all_off_seconds(run, state, left, longest, fall_back)   # B-328 (V2-L737): None unless asked and on
        if left is not None and left < (normal if empty is None else empty):
            out_of_time = True                               # no time for another fill and judgement: the refusal stands
            run.log(f"refused by the judge and {max(left, 0.0):.0f} s of the time limit left (one more judgement takes about "
                    f"{(normal if empty is None else empty):.0f} s): "
                    + ("the board the judge accepted before is the result" if fall_back else
                       "the input is returned without the copper of this run"))
            break
        again_now = state.pop("laid_again_now", None)
        if again_now:
            # B-354 (V2-L752): the board is refused with copper the mend laid again once. That copper goes FIRST, before
            # anybody is blamed - where the gate can blame nothing the refusal would stand and the run fall back to its
            # checkpoint, with a board behind it that the judge accepts today. The board judged next is that board
            back = _laid_again_off(run, router, board, again_now, said)
            if back["items"]:
                taken_off.append({"round": state["asked"] - 1, "items": back["items"], "nets": back["nets"], "by": back["by"],
                                  "rules": sorted({entry["rule"] for entry in verdict.get("breaks", [])})})
                continue
        # without a board to fall back to, the last judgement that fits is asked about the board with ALL new copper off
        last = not fall_back and (asked == SETTLE_ROUNDS or (left is not None and left < 3.0 * longest + 40.0))
        if empty is not None:                                # V2-L737: that judgement is of an EMPTIED board - `empty`, not `normal`
            last = asked == SETTLE_ROUNDS or left < normal + empty
            _all_off_said(run, state, left, longest, normal, empty, last)
        # what the adoption gate may take for naming copper: the time left less one more judgement of this stage
        # (with V2-L737 in a round that is not the last: less the judgement of the emptied board that has to fit after it)
        until = None if left is None else time.time() + left - normal - (empty if empty is not None and not last else 0.0)
        blamed = verdict
        if not last:
            # a pad KiCad calls starved gets a spoke of its own before anything is taken off for it
            spoked = _spokes(run, router, before, verdict, classes, state)
            if spoked["pads"]:
                spokes.append({"round": state["asked"] - 1, "pads": spoked["pads"], "items": spoked["items"]})
            if spoked["answered"]:
                blamed = dict(verdict, breaks=[entry for entry in verdict.get("breaks", []) if entry.get("rule") != "HR-OUT-03"])
                if not blamed["breaks"]:
                    continue                                 # fill and ask again: the spokes are the answer
        removed = _take_off(run, router, board, pristine, laid, before, plan, blamed, new_items, last=last, until=until,
                            fall_back=fall_back, reaches=state.setdefault("cut_reaches", {}), state=state)
        if not removed["items"]:
            break                                            # nothing new is left to blame: the refusal stands
        taken_off.append({"round": state["asked"] - 1, "items": removed["items"], "nets": removed["nets"], "by": removed["by"],
                          "rules": sorted({entry["rule"] for entry in verdict.get("breaks", [])})})
        if removed.get("clear_of"):                          # B-341 (L-742): these nets go to the mend with the places KiCad named
            taken_off[-1]["clear_of"] = sorted(removed["clear_of"])
            kept_clear = state.setdefault("clear_of", {})
            for net, places in removed["clear_of"].items():
                kept_clear[net] = sorted({tuple(place) for place in kept_clear.get(net, [])} | {tuple(place) for place in places},
                                         key=repr)
        state.setdefault("refused_for_current", set()).update(removed.get("for_current") or [])
    state["flagged"] = flagged
    return {"target": target, "verdict": verdict, "new_items": new_items, "declared": declared, "rounds": state["asked"],
            "taken_off": taken_off, "mended": mended, "spokes": spokes, "flags": state["flags"], "router": router, "board": board,
            "out_of_time": out_of_time, "longest": longest}


def _less_the_unmet(run: Run, router: Router, board: Board, pristine: Project, laid: Path, target: Path, new_items: dict,
                    classes: dict, state: dict, flagged: Sequence[object], step) -> Optional[Tuple[Path, Path, dict]]:
    """B-326 (D-099; asked only under a closure that has copper of proven areas - pcbx.route.closure, (h)): THE BOARD THE
    JUDGE IS SHOWN IS THE STAGE'S BOARD LESS THE STUBS OF THE EXITS NOBODY HAS MET. `target`: the stage's board as KiCad
    has just filled it, `laid`: as the stage wrote it. The stubs are found on that fill (`closure.unmet_stubs`).
    Nothing hangs: the two files and the items as they are - nothing is written, KiCad is not asked again (a board
    whose exits are all met is settled byte for byte as before).
    Else a COPY of the board as it was written loses them - the stage's own board and router keep them: a net laid
    later may still meet the exit, and pcbx.board lays nothing back under the uuid it had -, gets the teardrop flags of
    a board without them (HR-MFG-04, as the copy of the look) and is filled by KiCad: what the judge is shown, and what
    the stage publishes when this judgement is its last, is a board as KiCad filled it. One fill more for a judgement.
    -> (the copy as it was written, the copy filled, `new_items` less the stubs) - for the judge, and for what a
    refusal takes off (`_take_off` asks KiCad about the board that was judged); None: that fill was left at the
    stage's deadline (B-321)."""
    from . import closure as closure_module
    stubs = set(closure_module.unmet_stubs(router, Board.load(target)))
    state["judged_less"] = bool(stubs)                        # (`_take_off`: the adoption gate's "before" is then a bare board)
    if not stubs:
        return laid, target, new_items
    side = Board.load(laid)                                  # as the stage wrote it: its pads in the order of `board`
    for item in [item for item in list(side.tracks) + list(side.vias) if item.uuid in stubs]:
        side.remove(item)
    mine = ({item.uuid for item in router.laid} | set(_locked(router))) - stubs
    tracks = [item for item in side.tracks if item.uuid in mine]
    vias = [item for item in side.vias if item.uuid in mine]
    teardrops_module.unflag(side, _twins(board, side, flagged), tracks, classes)
    teardrops_module.flag(side, tracks, vias, classes)
    name = board.path.name
    less = side.save(run.scratch(f"laid_{step}_less") / name)
    kicad.copy_project_context(pristine.dir, less.parent, pristine.name, pristine.name, with_schematic=False)
    judged = run.scratch(f"result_{step}_less") / name
    if not deadline_module.in_time(state, "KiCad's fill of the board without the stubs of the exits nobody has met",
                                   kicad.refill_zones, less, judged)[0]:
        return None
    exits = {number for uuid in stubs for number in router.closure["stubs"].get(uuid, ())}
    run.log(f"under the closure {len(exits)} exit(s) of the proven areas are met by nothing as the board stands: the judge is "
            f"shown the board without their stubs ({len(stubs)} piece(s) of the areas' copper; the stage's own board keeps "
            f"them, D-099)")
    return less, judged, {**new_items, "tracks": [uuid for uuid in new_items["tracks"] if uuid not in stubs],
                          "vias": [uuid for uuid in new_items["vias"] if uuid not in stubs]}


def _came_less_the_unmet(run: Run, router: Router, pristine: Project, came: Board, new_items: dict, state: dict) -> Optional[dict]:
    """B-326 (D-099): a run under a closure that ends without a board the judge accepted returns the board AS IT CAME -
    and on that board NO exit is met: the stubs of every area end in the air, and the judge of the result counts each
    (the board would be refused for the areas' own copper). It is returned LESS THESE STUBS: a copy of `came` without
    them, filled by KiCad.
    -> {"target": that file, "new_items": `new_items` less the stubs}; None - nothing hangs, the fill was left or not
    begun at the stage's deadline (B-321), or it failed: the board goes back as it came, whatever the judge says."""
    from . import closure as closure_module
    try:
        stubs = set(closure_module.unmet_stubs(router, came))
        if not stubs:
            return None
        side = Board.load(came.path)
        for item in [item for item in list(side.tracks) + list(side.vias) if item.uuid in stubs]:
            side.remove(item)
        name = came.path.name
        less = side.save(run.scratch("came_less") / name)
        kicad.copy_project_context(pristine.dir, less.parent, pristine.name, pristine.name, with_schematic=False)
        target = run.scratch("came_less_filled") / name
        if not deadline_module.in_time(state, "KiCad's fill of the board as it came, without the stubs of its exits",
                                       kicad.refill_zones, less, target)[0]:
            return None
    except Exception as error:                               # KiCad, a file: the board as it came is still a result
        run.log(f"the board as it came could not be written without the stubs of its exits ({type(error).__name__}: "
                f"{str(error)[:200]}): it goes back with them")
        return None
    run.log(f"under the closure the board goes back as it came, and no exit of the proven areas is met on it: it is returned "
            f"without their stubs ({len(stubs)} piece(s) of the areas' copper, D-099)")
    return {"target": target, "new_items": {**new_items, "tracks": [uuid for uuid in new_items["tracks"] if uuid not in stubs],
                                            "vias": [uuid for uuid in new_items["vias"] if uuid not in stubs]}}


def _all_off_seconds(run: Run, state: dict, left: Optional[float], longest: float, fall_back: bool) -> Optional[float]:
    """B-328 of v1 (carried over by C-803), behind the switch V2-L737 of pcbx.improve: what the settle keeps free for the
    round that takes ALL new copper off - the judgement of an EMPTIED board. The tree counts that round like every
    other, at the longest round so far (`last` where left < 3.0 * longest + 40.0: two rounds of 1.5 * longest + 20 s).
    But a board without the run's copper is the input again, and its fill and judgement take what one check of the
    input took (`clock.check_seconds`, measured at the start of the run): foc_g431.route, 2026-12-03 under 97 % load -
    742 s asked, 683 s left at the first refusal, all 283 items of 25 nets went for three named breaks, and the
    judgement of the emptied board took 21 s, not 234; esc_rev1.route - 862 s asked, 721 s left, 117 items for 2
    named, the emptied board judged in 18 s.
    Asked only where it can decide: a time limit, no accepted board to fall back to, less left than the tree's rule
    wants for two rounds, and not for the one judgement of `_spoke_the_rest`.
    -> None: the tree's rule stands (not asked, or the switch is off); else the seconds kept for the all-off round:
    1.5 * check + 20, never more than a round with copper (a board whose own judgement is as quick as its input's
    check keeps the tree's thresholds)."""
    if left is None or fall_back or state.get("ask_once") or left >= 3.0 * longest + 40.0:
        return None
    from .. import improve
    if not improve.on("V2-L737"):
        return None
    check = float(getattr(state.get("clock"), "check_seconds", 0.0) or 0.0)
    if check <= 0.0:
        return None                                          # no measure of an emptied board's judgement: the tree's rule
    return min(1.5 * check + 20.0, 1.5 * longest + 20.0)


def _all_off_said(run: Run, state: dict, left: float, longest: float, normal: float, empty: float, last: bool) -> None:
    """V2-L737: where the switch decides otherwise than the tree's rule, the log and run.json (`all_off_guard`) say it -
    a normal round where the tree takes everything off, or the all-off round where the tree returns the input. What
    such a round then takes is written to its entry when its judgement is back (`seconds`, `accepted`): the price the
    end's spokes may have to pay (`_spoke_the_rest`)."""
    tree_asks = 3.0 * longest + 40.0
    if not last:
        what = "a normal round where the tree's rule takes everything off"
        run.log(f"V2-L737: {left:.0f} s of the time limit are left - less than the {tree_asks:.0f} s of two rounds as long as the "
                f"longest ({longest:.0f} s), enough for one of them and the judgement of the emptied board after it "
                f"({normal:.0f} + {empty:.0f} s): the copper the judge names goes, not everything the run laid")
    elif left < normal:
        what = "the all-off round where the tree's rule returns the input"
        run.log(f"V2-L737: {left:.0f} s of the time limit are left - a round with copper no longer fits ({normal:.0f} s), the "
                f"judgement of the emptied board does ({empty:.0f} s): everything the run laid goes and the judge is asked once more")
    else:
        return                                               # the last round, as the tree's rule has it
    state.setdefault("all_off_guard", []).append({"judgement": state.get("asked"), "what": what, "left_s": round(left, 1),
                                                   "longest_s": round(longest, 1), "tree_asks_s": round(tree_asks, 1),
                                                   "asked_s": round(normal + empty, 1), "decided_at": time.time()})


def _ways_out_unused(router: Router, board: Board, state: dict) -> Set[str]:
    """B-309: the uuids of the WAYS OUT (`state["ways_out"]`: stubs and vias laid before the router for pins - a bundle
    escape, the fan-out before the router) that hang on nothing as the board stands: no net has taken them."""
    ways = set(state.get("ways_out") or ())
    if not ways:
        return set()
    return ripup_module.hanging(router, board, skip=set(state.get("brought") or ()) - ways) & ways


def _ways_out_left(router: Router, board: Board, state: dict) -> bool:
    """B-309: does a way out hang that nobody took? A checkpoint the judge accepted does not simply stand then: the
    board is settled once more, and that last settle sweeps it (_sweep)."""
    return bool(_ways_out_unused(router, board, state))


def _ways_out_aside(run: Run, router: Router, board: Board, state: dict) -> List[dict]:
    """B-309: BEFORE A JUDGEMENT THAT IS NOT THE LAST the ways out no net has taken yet are SET ASIDE - off the board and
    out of the router - so that the judge is shown the board as it would be published if the run ended there (the last
    settle sweeps them: `_sweep`). A project that calls via_dangling an error would else have every way out taken off
    after the critical nets, before the nets they were laid for are routed (BUILDER-A's measure of 2026-12-07 on
    public_rp2040_minimal.place: 39 vias named, the copper of 39 nets off). `_ways_out_back` lays them again.
    -> what was set aside - the candidates of a Transaction, the vias first, each with `was` (its uuid)."""
    if state.get("last"):
        return []
    unused = _ways_out_unused(router, board, state)
    aside: List[dict] = []
    for item in list(board.vias) + list(board.tracks):          # the vias first: a stub is laid again onto its via
        if item.uuid not in unused:
            continue
        if type(item).__name__ == "Via":
            aside.append({"kind": "via", "net": item.net, "at": (item.x, item.y), "size": item.size, "drill": item.drill,
                          "layers": tuple(item.layer_pair), "was": item.uuid})
        elif getattr(item, "kind", "") != "arc":                # (a way out is straight; an arc stays where it is)
            aside.append({"kind": "track", "net": item.net, "layer": item.layer, "start": tuple(item.start), "end": tuple(item.end),
                          "width": item.width, "was": item.uuid})
    if not aside:
        return []
    # B-309R: the pieces of ONE way out - a via and the stubs that end on it - come back together or not at all
    way_of = list(range(len(aside)))

    def first_of(number: int) -> int:
        while way_of[number] != number:
            way_of[number] = way_of[way_of[number]]
            number = way_of[number]
        return number
    seen_at: Dict[tuple, int] = {}
    for number, row in enumerate(aside):
        for point in ([row["at"]] if row["kind"] == "via" else [row["start"], row["end"]]):
            key = (row["net"], round(float(point[0]), 4), round(float(point[1]), 4))
            if key in seen_at:
                way_of[first_of(number)] = first_of(seen_at[key])
            else:
                seen_at[key] = number
    for number, row in enumerate(aside):
        row["way"] = first_of(number)
    gone = {row["was"] for row in aside}
    for item in [item for item in list(board.vias) + list(board.tracks) if item.uuid in gone]:
        board.remove(item)
    ripup_module.refresh(router)
    state["ways_out_since"] = {item.uuid for item in router.laid}     # B-309R: the run's copper at this moment
    for key in ("brought", "ways_out"):
        state[key] = set(state.get(key) or ()) - gone
    run.log(f"route: {len(aside)} tracks and vias of ways out that no net has taken yet are set aside for this judgement - the "
            f"judge sees the board as it would be published now; they are laid again after it")
    return aside


def _ways_out_back(run: Run, router: Router, board: Board, state: dict, aside: Sequence[dict]) -> int:
    """B-309: what `_ways_out_aside` set aside is laid again - on the router and board as the settle left them (a mend
    reads the board anew). B-309R: A WAY OUT COMES BACK AS IT STOOD, AND WHOLE (its via with its stubs), unless the exact
    check names copper that was laid SINCE it was set aside - only then it fits no more, and the log says the check's
    own words. What the check names of the things that were there before (a pad, a fill the pour has flowed into the
    room it left, a region, a guard of the router) was there when the caller laid his way out: it is his copper as it
    was, and the judge's to name - as it would be without `ways_out`. (CHECKER-2's case, public_motormonster.route
    2026-12-07: 12 of 27 items 'fit no more' although nothing had been laid at their places - each was asked alone
    of a router built on the fill WITHOUT them; the via of NT1.1 came back without its stub, was of no use and was
    swept: 41 open against 40.) They are ways out as before, under the uuids of this laying. -> items laid again"""
    if not aside:
        return 0
    from .core import Transaction
    back: List[object] = []
    dropped = 0
    since = state.get("ways_out_since")
    new = set() if since is None else {item.uuid for item in router.laid} - set(since)
    ways: Dict[object, List[dict]] = {}
    for number, row in enumerate(aside):
        ways.setdefault(row.get("way", ("alone", number)), []).append(row)
    words: List[str] = []
    forgiven: List[str] = []
    for rows in ways.values():                                   # (in the order they were set aside: the vias first)
        candidates = [{key: value for key, value in row.items() if key not in ("was", "way")} for row in rows]
        problems = router._problems([dict(candidate) for candidate in candidates])
        in_the_way = [problem for problem in problems if since is None or problem.get("other_uuid") in new]
        if in_the_way:
            dropped += len(rows)
            first = in_the_way[0]
            words.append(f"{rows[0]['net']}: {first.get('type')} against {first.get('other')} at {first.get('at')}")
            continue
        if problems:
            forgiven.append(f"{rows[0]['net']}: {problems[0].get('type')} against {problems[0].get('other')}")
        transaction = Transaction(router)
        items = list(transaction.lay([dict(candidate) for candidate in candidates]))
        transaction.commit()
        back += items
    uuids = {item.uuid for item in back}
    for key in ("brought", "ways_out"):
        state[key] = set(state.get(key) or ()) | uuids
    if back:
        router.guard_reference(back)
    run.log(f"route: {len(back)} tracks and vias of ways out are laid again for the nets still to come"
            + ((f"; {dropped} fit no more (copper was laid there meanwhile) and are left out - {'; '.join(words[:4])}"
                + (" ..." if len(words) > 4 else "")) if dropped else "")
            + (f"; {len(forgiven)} way(s) out came back as they stood although the exact check names what was there before "
               f"they were set aside ({'; '.join(forgiven[:3])}{' ...' if len(forgiven) > 3 else ''}): the caller's copper, "
               f"the judge's to name" if forgiven else ""))
    return len(back)


def _sweep_before_kicad(run: Run, router: Router, board: Board, state: dict) -> int:
    """L-732 (B-324), the place in the settle: before the board goes to KiCad, the router's own copper that hangs on
    nothing is swept off (_sweep) - a pad escape whose route was never joined to it, what a take-off left with an end
    in the air. KiCad calls each a track_dangling error (HR-OUT-03), and with B-303R that was all that stood between
    esc_rev1 and the judge, twice (2026-12-02). The board is looked at only when the run's copper has changed since
    the last look, and not for the one judgement of _spoke_the_rest; the switch is asked there and nowhere else.
    (B-309: ... and once more at the last settle of a run that brought ways out: those nobody took go then.)
    -> items taken off"""
    if not router.laid or state.get("ask_once"):
        return 0
    last = bool(state.get("last") and state.get("ways_out"))     # (B-309: the last settle looks once more - the ways out)
    copper = hash((last, tuple(sorted(item.uuid for item in router.laid))))
    if state.get("swept_for") == copper:
        return 0
    from .. import improve
    whole = bool(improve.on("L-732"))
    # B-309: a way out nobody took goes at the last settle WHATEVER L-732 SAYS - the stage that laid it asks for that
    # under its own switch; the router's own hanging copper goes only with L-732, as before
    swept = _sweep(run, router, board, state, None if whole else set(state["ways_out"])) if (whole or last) else 0
    state["swept_for"] = hash((last, tuple(sorted(item.uuid for item in router.laid)))) if swept else copper
    return swept


def _pads_as_joined(router: Router, net: str) -> Set[frozenset]:
    """The pads of a net as its copper joins them now (Router.groups): one frozenset per group that holds a pad, a pad
    by its name and its place. Copper can go without a connection lost exactly when every group of two pads or more
    is still there afterwards - taking copper off can only part a group, never join two."""
    return {frozenset((pad.name, float(pad.pos[0]), float(pad.pos[1])) for pad in group["pads"])
            for group in router.groups(net) if group.get("pads")}


def _sweep(run: Run, router: Router, board: Board, state: dict, only: Optional[Set[str]] = None) -> int:
    """L-732 (B-324): the copper THIS ROUTER laid that hangs on nothing as the board stands is taken off
    (pcbx.route.ripup.hanging: a track with an end on no pad, on no other copper of its net and in no zone of its net;
    a via that joins fewer than two layers; what only holds each other; a track that lies wholly on another with
    nothing else at one end). Copper of the input is never swept, and neither is copper another stage of this run
    brought along (`state["brought"]`: the blocks of a placement - the judge names those when they hang).
    NO CONNECTION IS LOST BY IT - and that is read, not assumed: `hanging` reads exact points, the router joins its
    pads as KiCad does (pcbx.route.connectivity: copper that touches). A net whose pads are not joined exactly as
    before once the copper is off (`_pads_as_joined`) gets its copper back and is left as it was - the pads are
    compared, not the number of pieces: a loose piece that goes and a pad that is parted would leave that number as
    it was. Each net gets its row in deviations.csv, and run.json says what went (`swept`).
    B-309: A WAY OUT of a pin that was laid before the router (`state["ways_out"]`: a bundle escape, the fan-out before
    the router) is brought along too - and is swept all the same once the router is done (`state["last"]`, the last
    settle): a via nobody took joins fewer than two layers, its stub then ends on nothing. Before that it stays - the
    nets that will take it are not laid yet. `only`: uuids - nothing else goes (a run without L-732: its ways out).
    -> items taken off"""
    started = time.time()
    skip = set(state.get("brought") or ())
    if state.get("last"):
        skip -= set(state.get("ways_out") or ())
    uuids = ripup_module.hanging(router, board, skip=skip)
    if only is not None:
        uuids &= set(only)
    if not uuids:
        return 0
    by_uuid = {item.uuid: item for item in router.laid}
    nets: Dict[str, List[object]] = {}
    for uuid in sorted(uuids):                                # one order in every process (sets of strings have none)
        nets.setdefault(by_uuid[uuid].net, []).append(by_uuid[uuid])
    joined_before = {net: _pads_as_joined(router, net) for net in nets}
    mark, laid_before = board.mark(), list(router.laid)
    for items in nets.values():
        for item in items:
            board.remove(item)
    ripup_module.refresh(router)
    kept = []
    for net in sorted(nets):
        joined_now = _pads_as_joined(router, net)
        if any(len(pads) > 1 and pads not in joined_now for pads in joined_before[net]):
            kept.append(net)
    if kept:                                                 # the two readings differ on these nets: their copper stays
        board.undo(mark)
        router.laid[:] = laid_before
        ripup_module.refresh(router)
        for net in kept:
            run.log(f"sweep {net}: {len(nets[net])} item(s) hang on nothing by their exact ends, but pads of the net would be parted "
                    f"without them - left as they are")
            del nets[net]
        if nets:
            by_uuid = {item.uuid: item for item in router.laid}
            for items in nets.values():
                for item in items:
                    board.remove(by_uuid[item.uuid])
            ripup_module.refresh(router)
    if not nets:
        return 0
    gone = {item.uuid for items in nets.values() for item in items}
    for net, items in sorted(nets.items()):
        result = router.results.get(net)
        if result and result.get("items"):
            result["items"] = [item for item in result["items"] if getattr(item, "uuid", None) not in gone]
        tracks = [item for item in items if type(item).__name__ == "Track"]
        run.deviation("route", net, "other", item=f"{len(items)} items",
                      reason=f"laid and left with an end on nothing ({len(tracks)} track(s), "
                             f"{sum(item.length for item in tracks):.2f} mm, {len(items) - len(tracks)} via(s)): taken off before "
                             f"KiCad fills the board - KiCad would call each a dangling track",
                      recovery_step="leave_open_and_log")
    state.setdefault("swept", []).append({"round": state.get("asked", 0), "items": len(gone),
                                          "nets": {net: len(items) for net, items in sorted(nets.items())}})
    run.log(f"swept before KiCad fills the board: {len(gone)} item(s) of this run that hang on nothing - "
            + ", ".join(f"{net} {len(items)}" for net, items in sorted(nets.items())[:12])
            + f" ({time.time() - started:.1f} s)")
    return len(gone)


def _read_as_the_judge(run: Run, router: Router, board: Board, target: Path, before: dict, classes: dict, currents: dict,
                       state: dict, with_necks: bool = True) -> int:
    """B-303R: KiCad has just filled the board (`target`). Before the judge is asked, the board is read on THAT
    fill exactly as the judge is about to read it for HR-PWR-01, with the judge's own functions (pcbx.route.power):
      (b) the necks of the input's zone fills that got narrower (narrower_on_the_fill: measured_necks and neck_on
          against KiCad's fill of the input), for the nets with a current that have zone fill on the input
          (`state["pours"]`, found here the first time; none: this board is not read again) - the copper of other
          nets that is to blame goes: all of it where it took the fill at a side's rings or lies across a way (the
          judge's own search), the first WAY_ITEMS pieces where only the room it took or the place between two
          parts is known;
      (a), (c) the track pieces and the layer changes of this run that are too small for their current
          (small_on_the_fill) - these nets are not laid the same way again (`state["refused_for_current"]`).
    Everything goes with what then dangles (ripup.branches_of), each net with its reason; the caller has KiCad fill
    again. The kept run of 2026-12-02 (esc_rev1): the first judgement (141 s) named 31 items for 12 necks - every piece
    of new copper within 1.2 mm of a pour piece that is a neck's side - and 111 items went with what dangled (137 by
    piece); read here on the same board (39 s), 22 items are to blame, 19 of them among the judge's 31, and 87 go.
    `with_necks` False (B-315: the count of the necks does not fit, `_the_reading_fits`): (b) is left out - the judge's
    measurement of every pour's necks is what costs - and (a), (c) are read all the same.
    -> items taken off (0: nothing to take - the judge is asked)"""
    started = time.time()
    try:
        reference = state.get("fills_of_the_input")
        if reference is None:
            filled_input = Board.load(Path(str(before["filled_board"])))
            reference = {(str(zone.uuid), layer): zone.fill(layer) for zone in filled_input.copper_zones if zone.net
                         for layer in zone.layers}
            reference = state["fills_of_the_input"] = {key: fill for key, fill in reference.items()
                                                       if fill is not None and not fill.is_empty}
            with_current = (currents or {}).get("nets") or {}
            state["pours"] = sorted({zone.net for zone in filled_input.copper_zones if zone.net in with_current
                                     and any((str(zone.uuid), layer) in reference for layer in zone.layers)})
        if not state.get("pours"):
            return 0                                         # no pour of a net with a current: nothing KiCad's fill can change
        filled = Board.load(target)
        context = power_module.judge_context(filled, classes, currents, state.get("planes"))
        necks = power_module.narrower_on_the_fill(router, filled, reference, classes, currents, state.get("planes"),
                                                  nets=set(state["pours"]),
                                                  remembered=state.setdefault("necks_were", {}),
                                                  context=context) if with_necks else {}
        small = power_module.small_on_the_fill(router, context)
    except Exception as error:                               # a reading that fails costs nothing: the judge is asked
        run.log(f"the fill was not read before the judge ({type(error).__name__}: {str(error)[:200]})")
        return 0
    doomed: Set[str] = set()
    why: Dict[str, str] = {}
    count = {"necks": 0, "small": 0}
    for _net, entries in sorted(necks.items()):
        for entry in entries:
            count["necks"] += 1
            every = entry["how"] in ("took the copper", "lies across the way")
            for item in (entry["items"] if every else entry["items"][:WAY_ITEMS]):
                doomed.add(item.uuid)
                why.setdefault(item.net, entry["said"])
    for_current: Set[str] = set()
    for net, entries in sorted(small.items()):
        for entry in entries:
            count["small"] += 1
            for_current.add(net)
            for item in entry["items"]:
                doomed.add(item.uuid)
                why.setdefault(item.net, "its own copper is too small for the current the judge reads: " + entry["said"])
    if not doomed:
        if count["necks"]:
            first = next(iter(sorted(necks.items())))[1][0]["said"]
            run.log(f"read before the judge is asked ({time.time() - started:.0f} s): {count['necks']} neck(s) of {len(necks)} net(s) "
                    f"are narrower than on the input and no copper of this run is to blame - {first[:200]}")
        return 0
    counted: dict = {}
    uuids = ripup_module.branches_of(router, board, doomed, counted) | doomed
    by_uuid = {item.uuid: item for item in router.laid}
    nets: Set[str] = set()
    for uuid in sorted(uuids):                               # one order in every process (sets of strings have none)
        item = by_uuid.get(uuid)
        if item is not None:
            nets.add(item.net)
            board.remove(item)
    ripup_module.refresh(router)
    for net in sorted(nets):
        open_now = max(0, len(router.groups(net)) - 1)
        earlier = router.results.get(net) or {}
        router.results[net] = {"net": net, "connections": earlier.get("connections", open_now), "routed": 0, "open": open_now,
                               "tries": earlier.get("tries", 1), "items": [],
                               "reasons": [f"{recovery_module.TAKEN_OFF}: {why.get(net, 'it squeezes a pour')}"]}
        run.deviation("route", net, "other", item=f"{sum(1 for uuid in uuids if uuid in by_uuid and by_uuid[uuid].net == net)} items",
                      reason=f"laid, read as the judge will read it, taken off again ({why.get(net, 'it squeezes a pour')[:200]})",
                      recovery_step="leave_open_and_log")
    state.setdefault("refused_for_current", set()).update(for_current & nets)      # (d): not laid the same way again
    how = (f"read before the judge was asked: {count['necks']} neck(s) of {len(necks)} net(s) narrower than on the input, "
           f"{count['small']} piece(s) of this run's copper too small for their current - the copper to blame "
           f"({counted.get('named', len(doomed))} items) and what then dangles ({counted.get('dangling', 0)}; their pieces from pad to "
           f"pad: {counted.get('piece', '?')})")
    state.setdefault("taken_off", []).append({"round": state.get("asked", 0), "items": len(uuids), "nets": sorted(nets), "by": how,
                                              "rules": ["HR-PWR-01"]})
    run.log(f"{how}: {len(uuids)} items of {len(nets)} nets taken off ({time.time() - started:.0f} s) - "
            f"{next(iter(why.values()))[:220]}")
    return len(uuids)


def _has_its_spoke(state: dict, served: Set[str], pad, layer) -> bool:
    """Does this starved relief have its manual spoke of this run already? KiCad counts a thermal relief PER LAYER: a
    through-hole pad of a supply net is starved on each layer on which its pour leaves it one spoke, and a track on one
    layer is no spoke on another. The book (`state["spoked"]`) is kept by the pad's NAME - and with L-759 its first
    step gave a pad ONE spoke and booked it for good (B-327; tinytapeout_rp2040.place, night 3, 2026-12-10: J9.19 and
    J9.4 got their spoke on B.Cu before the critical nets, their reliefs on In2.Cu and F.Cu stayed at one spoke of
    two, and the end step - which gives every layer its spoke where the book is empty, 32 -> 0 on the other side of
    the pair - read `it has its manual spoke of this run already`: two errors more than the input has).
    WITH L-759 THE BOOK IS READ BY (PAD, LAYER) - `state["spoked_on"]`, which `_book_spoke` keeps beside the names in
    any case. L-759 is asked only where the two readings differ: for a pad that has its spoke on ANOTHER layer and
    none on this one. WITH L-759 OFF the answer is the pad's name, in every case, as it was: the kept path cannot
    change by this (a book kept by a name alone - no layer known - is read by the name with L-759 too)."""
    if pad.name not in served:
        return False
    by_layer = state.get("spoked_on") or set()
    if (pad.name, layer) in by_layer or not any(name == pad.name for name, _layer in by_layer):
        return True                                         # served on THIS layer - or booked by its name alone, as it was
    from .. import improve
    return not improve.on("L-759")                          # served on ANOTHER layer: by its name without L-759, as it was


def _once_more(state: dict, pad, layer) -> bool:
    """B-327, the second half: A PAD THE FIRST STEP SERVED THAT KICAD STILL COUNTS STARVED goes to the end step once more.
    L-759's first step lays a pad's spoke BEFORE the critical nets, and by its own rule that spoke `goes by a
    judgement's own answer` where the judge names it - while the book kept the pad for good (esc_rev1.place, night 3,
    2026-12-10: TP13.1 on F.Cu - its spoke laid at 1420 s, 0.5 mm of GND; the judgements of 1559 to 1611 s took copper
    of GND off for its current; the RESULT HAS NO TRACK AT THE PAD, and the checkpoint's step and the end step both read
    `it has its manual spoke of this run already and KiCad still counts it starved` - one DRC error, where the other
    side of the pair laid the same spoke at its end: 1 -> 0). So the end step looks at such a pad as at one it has not
    served: it lays ITS spoke on the board as it stands and its own rule decides (fewer starved, nothing else more;
    else everything of the step goes). What became of the first spoke is read on the board the judge accepted
    (`_first_spoke_now`) and said with the pad: GONE - the new spoke stands in its place, and where the step is not
    kept the pad has none (the first step's own rule, said now instead of hidden); it STANDS and KiCad does not count
    it as the second - the new one is laid beside it where it is another track (the same track is `there already`:
    nothing is laid). True: this (pad, layer) is one the first step served and the end step has not served again with
    a spoke that was kept. Without L-759 no first step has served anything: always False, nothing is asked."""
    first = state.get("spokes_first_served") or ()
    return (pad.name, layer) in first and (pad.name, layer) not in (state.get("spoked_again") or ())


def _copper_on(board) -> Optional[set]:
    """The uuids of the tracks and vias of a board - or None where they cannot be read."""
    try:
        return {item.uuid for item in list(board.tracks) + list(board.vias)}
    except Exception:
        return None


FIRST_SPOKE = {                 # B-327: what a line about a pad says of the spoke L-759's first step laid for it
    "gone": " - its manual spoke of the first step is not on the board any more: a judgement's answer took it off (B-327)",
    "stands": " - its manual spoke of the first step stands, and KiCad does not count it as the second (B-327)",
    "not known": " - it had a manual spoke of the first step, and KiCad still counts it starved (B-327)",
}
EARLIER = "of an earlier asking of this step"       # ... and of one THIS step laid in its place earlier in the run (the checkpoint's)


def _first_spoke_now(state: dict, pad, layer, standing: Optional[set]) -> str:
    """B-327: what became of the spoke that serves this relief in the book - L-759's first step's, or the one
    `_spoke_the_rest` laid in its place and kept - "gone": none of its copper is on the board the judge accepted (a
    judgement's answer took it off: the first step's own rule, and what happens to any spoke laid early); "stands":
    some of it is; "not known": its copper is not in the book (`state["spokes_first_copper"]`) or the board's copper
    could not be read."""
    copper = (state.get("spokes_first_copper") or {}).get((pad.name, layer))
    if not copper or standing is None:
        return "not known"
    return "stands" if set(copper) & standing else "gone"


def _first_step_row(state: dict, pad, layer, became: str, earlier: bool = False) -> dict:
    """B-327: what a row of `spokes_of_the_input` says of the spoke that served this relief in the book - what became of
    it and the uuids of the copper it was: a reader can look for them in the result's file himself (the end step may lay
    the SAME geometry anew where that spoke had gone: only the uuid tells the two apart). `earlier`: it was not the
    first step's any more but one this step had laid in its place earlier in the run (`served_again_before`)."""
    copper = (state.get("spokes_first_copper") or {}).get((pad.name, layer)) or ()
    return {"first_step": became, "first_step_tracks": sorted(str(uuid) for uuid in copper),
            **({"served_again_before": True} if earlier else {})}


def _in_its_place(became: str, earlier: bool = False) -> str:
    """B-327: the end of the log line about a spoke `_spoke_the_rest` lays for a relief the book had as served."""
    words = {"gone": " - in the place of its manual spoke of the first step, which a judgement's answer took off (B-327)",
             "stands": " - beside its manual spoke of the first step, which KiCad does not count as the second (B-327)"}.get(
        became, " - it had a manual spoke of the first step and KiCad still counted it starved (B-327)")
    return words.replace("of the first step", EARLIER) if earlier else words


def _book_spoke(state: dict, served: Set[str], name: str, layer) -> None:
    """A manual spoke stands for this pad on this layer: into the book of names (as always) and of (pad, layer)."""
    served.add(str(name))
    state.setdefault("spoked_on", set()).add((str(name), layer))


def _spokes(run: Run, router: Router, before: Optional[dict], verdict: dict, classes: dict, state: dict) -> dict:
    """HR-OUT-03 for `starved_thermal`, answered with copper before any copper is taken off. KiCad calls a pad starved
    that its pour reaches with fewer spokes than the board's rule wants, and the input had no such finding. What
    caused it is often nowhere near the pad - a pour cut somewhere else, or only KiCad's count changed while the
    copper at the pad stayed the same (BUILDER-B measured both on 2026-12-01) - so taking copper off cures it by
    luck and costs connections: multichannel_mixer lost 95, then 10, then all 488 items of its run for ONE pad. A
    designer draws a track from the pad to its pour instead, and KiCad counts a track that leaves the pad and ends
    on the fill of that zone as a spoke. pcbx.place.mend.Spokes (BUILDER-C, B-502) finds such a track on the board
    KiCad filled for the judge and checks it with the exact check; here it is laid as copper of this run - at the
    width the net's current asks for (a track beside a pour's own spoke is a second way: the judge reads it at the
    net's whole current, N-011), or not at all where that width has no room. A real second way is tried first (to
    a pad of the net beside it, or out of the pad where the pour has no spoke); a track along the pour's own spoke -
    what a designer draws at a pin with one way out - is the last thing tried and gets its row in deviations.csv, as
    in pcbx.place. A pad whose spokes end on an island of the pour is not helped by a track to that island, and a pad
    that got its spoke and is named again has copper to blame: both are left to the take-off. Measured with KiCad 9.0.6 on esc_rev1 (2026-12-01, tmp/builder/spoke_replay.py):
    pad Q10.3 of GND on B.Cu, one spoke after a gate track parted its pour - a track of 1.75 mm out of the pad, and
    KiCad counts 12 starved pads again, as on the input, where taking the gate's connection off was the remedy before.
    With L-747 (B-348; asked here - where the net's whole current had no track for a pad that has a current of its own
    in rules.json, `pad_amps`): that pad is asked once more as `_spoke_the_rest` asks the pads the input brings starved -
    `_spoke_by_pad`, kind by kind. A SHORT track from the pad onto the piece of pour its own spokes reach is the pad's
    connection and gets the width of the pad's own current (N-011c: the judge measures it with the pour's spokes, never
    as a conductor of the net); a track to another pad, a longer one or one onto another island of the pour stays a
    conductor at the net's current. K-504, foc_g431.route: C37.1 sinks 0 A on GND with 35 A - 154.74 mm, no track is
    that wide; it was left to the take-off at two judgements, the last board was refused for that one pad and the run
    published its checkpoint (127 connections open where the refused board had about 98). A pad without a current of
    its own, a pad whose track passes at the net's width and every run with the switch off: all above, word for word.
    Clause (7) of B-348, the same switch: a track the mend draws that is no spoke ONLY for its length - C37.1's at the
    first refusal: 2.500 mm outside the pad where 2.5 mm is the limit - is ended nearer to the pad (`_ended_nearer`) and
    is then the pad's connection; asked of `_spoke_by_pad` here (`nearer`) and, since B-371, by `_spoke_the_rest` for a
    pad it would leave without a track.
    B-371, the same switch - BY KiCad's REPORT WHERE ITS COUNT CANNOT SAY IT. With L-759 the pads the input brings starved
    have their spokes before the first judgement (state["spokes_first"]): KiCad counts fewer starved reliefs than on the
    input on every board of the run, and a pad THIS RUN's copper starves is not "more". foc_g431.route, 2026-12-06: 11
    on the input, 1 on the boards of the run - C37.1, which the input's report does not name; this function returned at
    its first question, L-747 was never asked and the pad was published starved (15 points / (1 + 1)). So there - the
    input's pads served first, a starved relief on the judged board, the switch on - the findings the judged board's
    report has and the input's has not (by the items they name: pcbx.place.mend.key_of) are asked as above. The
    take-off is told nothing new: `answered` stays False (such a verdict has no HR-OUT-03 for them). Without L-759's
    spokes the count decides, word for word as before.
    -> {"pads": [the pads that got a spoke], "items": tracks laid, "answered": starved pads were the only new errors
    of KiCad's report and every one of them has its spoke now - nothing needs to be taken off for HR-OUT-03}"""
    nothing = {"pads": [], "items": 0, "answered": False}
    counts = verdict.get("drc") or {}
    had = (counts.get("before") or {}).get("errors_by_type") or {}
    have = (counts.get("after") or {}).get("errors_by_type") or {}
    more = {kind for kind, count in have.items() if count > had.get(kind, 0)}
    by_report = False                                       # B-371: asked by what KiCad's report names newly, not by its count
    if "starved_thermal" not in more:
        # B-371, behind the switch L-747: the count says nothing where L-759 laid the input's spokes first (above)
        if not (have.get("starved_thermal") and (state.get("spokes_first") or {}).get("pads")):
            return nothing
        from .. import improve
        if not improve.on("L-747"):
            return nothing
        by_report = True
    try:
        from ..place import mend as mend_module
        from .core import MAX_TRACK_MM, Transaction
        paths = ((before or {}).get("report") or verdict.get("before_report"), verdict.get("after_report"))
        reports = [json.loads(Path(str(path)).read_text(encoding="utf-8")) for path in paths]
        named: List[dict] = []
        if by_report:                                       # by the items a finding names, whatever the counts are
            known = {mend_module.key_of(entry) for entry in mend_module.errors_of(reports[0])}
            named = [entry for entry in mend_module.errors_of(reports[1])
                     if entry.get("type") == "starved_thermal" and mend_module.key_of(entry) not in known]
            if not named:
                return nothing                              # every starved pad of this board is one the input brought
        filled = Board.load(verdict["after_filled_board"])
        spokes = mend_module.Spokes(filled, router.rules, classes)
        fresh = named if by_report else \
            [entry for entry in mend_module.new_findings(*reports) if entry.get("type") == "starved_thermal"]
    except Exception as error:                              # a helper of another module, a report that is not there
        run.log(f"no manual spokes for the starved pads ({type(error).__name__}: {str(error)[:200]}): the take-off is next")
        return nothing
    served: Set[str] = state.setdefault("spoked", set())
    pads: List[str] = []
    items, left = 0, 0
    for entry in _in_fixed_order(fresh):                    # B-342: in pcbx's own order, never as KiCad's report came
        try:
            pad, layer, zone = mend_module.starved_pad(entry, spokes.pads, filled)
            if pad is None or _has_its_spoke(state, served, pad, layer) or "isolated island" in str(entry.get("description", "")):
                # no pad; a pad that has its spoke already; or spokes that end on an island of the pour (the pour was
                # parted round the pad: a track to that island is no cure) - copper is to blame, the take-off is next
                left += 1
                continue
            amps = (router.rules_json["nets"].get(pad.net) or {}).get("amps")
            done, pieces = None, []
            for along in (False, True):                     # a real second way first; along the pour's own spoke last
                done = spokes.mend(pad, layer, zone, allow_along=along)
                pieces = [dict(piece) for piece in done["pieces"]] if done else []
                if pieces and amps:
                    needs = max(float(rules_module.width_for(router.rules_json, pad.net, piece["layer"], float(amps)))
                                for piece in pieces)
                    pieces = [dict(piece, width=max(float(piece["width"]), needs)) for piece in pieces] if needs <= MAX_TRACK_MM else []
                if pieces and not router._problems(pieces):
                    break
                pieces = []
            by_pad = ""                                     # L-747: what was asked of the pad's own connection (for the log)
            if not pieces and amps and pad.name in ((router.rules_json["nets"].get(pad.net) or {}).get("pad_amps") or {}):
                # B-348, behind the switch L-747 - asked HERE (B-371: and at this function's first question, and by
                # `_spoke_the_rest` for a pad it would leave): where the net's whole current had no track
                # for a pad rules.json gives a current of its own. The short track from the pad onto the piece of pour
                # its own spokes reach is the PAD's connection (N-011c): `_spoke_by_pad` asks it for the pad's current,
                # kind by kind, as `_spoke_the_rest` does for the pads the input brings starved
                from .. import improve
                if improve.on("L-747"):
                    done, pieces, wants, own, manual, _tried, why_not, wanted_for = _spoke_by_pad(router, spokes, filled, pad, layer, zone,
                                                                                                    nearer=True)
                    if pieces:
                        ended = manual and len(pieces) == 1 and tuple(pieces[0]["end"]) != tuple(done["pieces"][0]["end"])
                        by_pad = (f" of {max(float(piece['width']) for piece in pieces):g} mm (rules.json asks {wants:g} mm for "
                                  f"{wanted_for}, {own:g} A" + (": read as the pad's connection" if manual else "")
                                  + (", ended nearer to the pad than pcbx.place.mend drew it" if ended else "") + "; L-747)")
                    else:
                        by_pad = " - nor as the pad's own connection (L-747): " + (
                            "; ".join(f"{how}: {text}" for how, text in sorted(why_not.items()))
                            or "pcbx.place.mend finds no track from the pad to its pour")
            if not pieces:
                left += 1
                run.log(f"starved thermal relief of {pad.name} ({pad.net}, {layer}): no track from the pad to its pour passes the "
                        f"exact check" + (" at the width its current asks for" if amps else "") + by_pad)
                continue
            transaction = Transaction(router)
            transaction.lay(pieces)
            laid = transaction.commit()
        except Exception as error:                          # a helper of another module: this pad is left to the take-off
            left += 1
            run.log(f"no manual spoke for a starved pad ({type(error).__name__}: {str(error)[:200]})")
            continue
        _book_spoke(state, served, pad.name, layer)
        if done.get("to"):
            _book_spoke(state, served, str(done["to"]), layer)
        pads.append(pad.name)
        items += len(laid)
        where = f"to {done['to']}" if done.get("to") else done["how"]
        run.log(f"starved thermal relief of {pad.name} ({pad.net}, {layer}): a manual spoke {where}, {len(laid)} track(s){by_pad} - "
                f"nothing is taken off for it"
                + (" (KiCad's report names the pad newly; its count is not above the input's, whose pads have their spokes - "
                   "B-371)" if by_report else ""))
        if done["how"] == "along the pour's spoke":
            run.deviation("route", pad.name, "other", item="manual spoke along the pour's own spoke", other=pad.net,
                          reason="the pad has one way out of its pour and KiCad wants two spokes (starved_thermal, "
                                 "HR-OUT-03): the track is counted as the second, the copper is hardly more than one",
                          recovery_step="join the pad to its capacitor by a track, or give it a solid zone connection")
    return {"pads": pads, "items": items, "answered": bool(pads) and not left and more == {"starved_thermal"}}


def _starved_left(verdict: dict) -> int:
    """The starved thermal reliefs KiCad counts on a judged board (the judge's DRC numbers of the result)."""
    after = ((verdict.get("drc") or {}).get("after") or {}).get("errors_by_type") or {}
    return int(after.get("starved_thermal") or 0)


END_OF_RUN_S = 15.0                # ASSUMED (B-325): what a run that has fallen back still needs after its last judgement - the open
#                                    connections, the images, the report (measured on foc_g431: 1.3 + 2.9 s and the report)
MANUAL_SPOKE_BEYOND_GAP_MM = 2.0   # N-011c (ASSUMED there): a track from a pad onto its pour that runs no farther from the
#                                    pad's copper than the zone's thermal gap plus this is a manual spoke of that pad


def _thermal_gap(board: Board, zone_uuid) -> float:
    """The thermal gap (mm) of the zone a finding of KiCad names, as the board has it; 0.0 where it has none."""
    try:
        return max((float(zone.thermal_gap or 0.0) for zone in board.copper_zones if str(zone.uuid) == str(zone_uuid)), default=0.0)
    except Exception:
        return 0.0


def _reads_as_spoke(piece: dict, pad, layer: str, gap: float, fill) -> bool:
    """N-011c: is this track piece a MANUAL SPOKE of `pad` - part of the pad's connection to its pour, asked for the
    pad's current - and not a conductor of the net? It starts in the pad's copper; what of it lies outside that
    copper is no longer than the zone's thermal gap plus MANUAL_SPOKE_BEYOND_GAP_MM; and it ends on the piece of
    `fill` (the zone's fill on the layer) that the pad's own spokes reach - a track onto ANOTHER island of the pour
    joins two pieces of copper and is a conductor. When in doubt: no - a conductor is asked for more."""
    try:
        from shapely.geometry import LineString, Point
        shape = pad.polygon(layer)
        if shape is None or fill is None or float(shape.distance(Point(piece["start"]))) > 1e-3:
            return False
        outside = float(LineString([piece["start"], piece["end"]]).difference(shape).length)
        if not 1e-3 < outside <= float(gap) + MANUAL_SPOKE_BEYOND_GAP_MM - 1e-3:
            return False
        foot = Point(piece["end"])
        parts = list(fill.geoms) if hasattr(fill, "geoms") else [fill]
        return any(float(part.distance(foot)) <= 1e-3 and float(part.distance(shape)) <= 1e-2 for part in parts)
    except Exception:
        return False


def _outside_the_pad(piece: dict, pad, layer: str) -> Optional[float]:
    """mm of a track piece that lie outside the copper of `pad` on `layer` - how far the piece reaches from the pad along
    the track (N-011b measures a neck at a pad so). None where it cannot be read."""
    try:
        from shapely.geometry import LineString
        shape = pad.polygon(layer)
        return None if shape is None else float(LineString([piece["start"], piece["end"]]).difference(shape).length)
    except Exception:
        return None


ENDED_NEARER_MARGIN_MM = 0.05      # L-747 (ASSUMED): how far below N-011c's limit a track that is too long for a manual spoke is ended
#                                    first - a clear margin where the judge's own measure of the same track may differ in its last digits


def _ended_nearer(piece: dict, pad, layer: str, gap: float, fill) -> Optional[dict]:
    """L-747 (B-348 clause (7), from the second reading of 2026-12-05): a track pcbx.place.mend offers from `pad` onto its
    pour that is no manual spoke ONLY FOR ITS LENGTH, ended nearer to the pad - the same start and direction, its foot at
    the longest length `_reads_as_spoke` takes: the zone's thermal gap + MANUAL_SPOKE_BEYOND_GAP_MM less
    ENDED_NEARER_MARGIN_MM first, then the mend's own shorter steps (beyond the gap, then inside it).
    Why: the mend ends such a track where its end lies well inside the pour, in steps beyond the gap, and one of its
    steps is the gap + 2.0 mm - N-011c's limit to the micrometre. foc_g431.route, C37.1 at the first refusal: (125.98,
    64.64) -> (128.955, 64.64), 2.500 mm outside the pad with a gap of 0.5 mm, its foot on the pad's own piece of pour.
    The judge reads a track up to the limit + 1e-6 with the pad; `_reads_as_spoke` says no from the limit - 0.001 on
    ('when in doubt: no' - that margin stays: a track the judge measures a hair longer is a conductor of the net), so the
    net's 35 A were asked of it and the pad was left to the take-off - while the same track ended anywhere from 0.25 to
    2.4 mm outside the pad reads as the pad's spoke and passes the exact check.
    -> the piece with its new end, or None: the track is not too long (it is no spoke for another reason - its foot on
    another island of the pour, its start outside the pad), or no nearer end stands on the pad's own piece of pour."""
    import math
    from ..place import mend as mend_module
    outside = _outside_the_pad(piece, pad, layer)
    limit = float(gap) + MANUAL_SPOKE_BEYOND_GAP_MM
    if outside is None or outside <= limit - 1e-3:
        return None
    (ax, ay), (bx, by) = piece["start"], piece["end"]
    length = math.hypot(bx - ax, by - ay)
    if length < 1e-6:
        return None
    inside = length - outside                               # what of the track lies in the pad's own copper
    ux, uy = (bx - ax) / length, (by - ay) / length
    first = limit - ENDED_NEARER_MARGIN_MM
    steps = [first] + [float(gap) + step for step in sorted(mend_module.STEPS_MM, reverse=True) if float(gap) + step < first - 1e-9] \
        + [float(gap) * share for share in sorted(mend_module.IN_GAP, reverse=True)]
    for beyond in steps:
        if beyond < 1e-3:                                   # (a zone without a thermal gap: nothing inside it)
            continue
        ended = dict(piece, end=(round(ax + ux * (inside + beyond), 6), round(ay + uy * (inside + beyond), 6)))
        if _reads_as_spoke(ended, pad, layer, gap, fill):
            return ended
    return None


def _spoke_by_pad(router: Router, spokes, filled: Board, pad, layer: str, zone, by_neck: bool = False, nearer: bool = False) -> tuple:
    """The track that gives `pad` one more spoke, at the width rules.json gives the connection it is (N-011c) - asked
    of pcbx.place.mend.Spokes kind by kind: to a pad of the net beside it, a spoke of its own, along the pour's own
    spoke; a kind that does not fit is skipped for the next. A SHORT track from the pad onto the piece of pour its
    own spokes reach is part of the PAD's connection - the judge asks the pad's current of the pour's spokes and the
    track together - and gets the width of the pad's own current (`pad_amps`). A track to another pad, or a longer
    one, is a conductor of the net: it closes a mesh and gets the width of the net's whole current (N-011) - or is
    not laid where that is wider than a track can be. On a net without a current: its least width. Never narrower
    than pcbx.place.mend found it (the pour's own spoke width where the pad allows it).
    `by_neck` (B-321R, switch L-734): the width rules.json gives THE PAD'S CONNECTION, in this order - the pad's own
    current where it has one (`pad_amps`, as before); else the pad's NECK where rules.json names one (`neck`, N-016
    (5): a pad that is narrower than the width its current needs - the piece that serves it alone may be as narrow as
    the pad over at most `length_mm` from it), for a short track onto the pour that reaches no farther than that from
    the pad; and only then the net's current. Without it a pad that has no current of its own is asked for its
    net's whole current: foc_g431, GND with 35 A - 154.74 mm, no track is that wide, and C14.2, C10.2, U5.5 and U9.2
    stayed starved where rules.json lets their connection be 0.95, 1.325, 0.6 and 0.6 mm (CHECKER-V2, 2026-12-02).
    `nearer` (B-348, switch L-747 - asked by `_spokes`, and since B-371 by `_spoke_the_rest` for a pad it would leave
    without a track): a track of a kind other than "to a pad" that is no manual spoke only for its length is ENDED
    NEARER to the pad (`_ended_nearer`) and is then the pad's connection; without it such a track is a conductor of the
    net, as before.
    -> (what Spokes.mend found, the pieces at their width - [] when no kind fits -, the width rules.json asks, the
    current it is asked for, True: read as the pad's connection, the kinds that did not fit, {kind: why it did not
    fit - the reason that is true of it}, what the width was asked for: "the pad's own current" | "the pad's neck" |
    "the net's current" | "the net's least width")"""
    from .core import MAX_TRACK_MM
    row = router.rules_json["nets"].get(pad.net) or {}
    amps = row.get("amps")
    own = (row.get("pad_amps") or {}).get(pad.name, amps) if amps else None     # what this pad can source or sink
    has_own = bool(amps) and pad.name in (row.get("pad_amps") or {})
    neck = (row.get("neck") or {}).get(pad.name) if by_neck and amps and not has_own else None
    gap = _thermal_gap(filled, zone)
    done, pieces, asked, current, manual = None, [], 0.0, None, False
    tried: Set[str] = set()
    why: Dict[str, str] = {}
    by = ""
    for _kind in range(3):                                  # a real second way first; along the pour's own spoke last
        done = spokes.mend(pad, layer, zone, allow_along=True, skip=sorted(tried))
        if not done or done["how"] in tried:
            pieces = []
            break
        pieces = [dict(piece) for piece in done["pieces"]]
        manual = done["how"] != "to a pad" and len(pieces) == 1 and \
            _reads_as_spoke(pieces[0], pad, layer, gap, spokes.fill(pad.net, layer, zone))
        if nearer and not manual and done["how"] != "to a pad" and len(pieces) == 1:
            ended = _ended_nearer(pieces[0], pad, layer, gap, spokes.fill(pad.net, layer, zone))
            if ended is not None:                           # L-747: too long by its last step only - the same track, ended nearer
                pieces, manual = [ended], True
        if amps:
            current = float(own) if manual and own is not None else float(amps)
            asked = max(float(rules_module.width_for(router.rules_json, pad.net, piece["layer"], current)) for piece in pieces)
            by = "the pad's own current" if manual and has_own else "the net's current"
            if neck is not None and manual:                 # L-734: the piece that serves this pad alone, within its neck
                reach = _outside_the_pad(pieces[0], pad, layer)
                if reach is not None and reach <= float(neck.get("length_mm") or 0.0) + 1e-9:
                    asked, by = float(neck["width_mm"]), "the pad's neck"
        else:                                               # no current in rules.json: the least width it gives the net
            asked = max(float((row.get("width_min_mm") or {}).get(piece["layer"]) or 0.0) for piece in pieces)
            by = "the net's least width"
        pieces = [dict(piece, width=max(float(piece["width"]), asked)) for piece in pieces] if asked <= MAX_TRACK_MM else []
        if not pieces:
            why[done["how"]] = (f"rules.json asks {asked:g} mm for {by}" + (f" ({current:g} A)" if amps and by != "the pad's neck" else "")
                                + f" - no track is that wide (at most {MAX_TRACK_MM:g} mm)")
        else:
            problems = router._problems(pieces)
            if not problems:
                break
            kinds = sorted({str(problem.get("type")) for problem in problems if isinstance(problem, dict)})
            why[done["how"]] = (f"a track of {max(float(piece['width']) for piece in pieces):g} mm ({by}) does not pass the exact check"
                                + (f" ({', '.join(kinds[:4])})" if kinds else ""))
        tried.add(done["how"])
        pieces = []
    return done, pieces, asked, current, manual, tried, why, by


# KiCad's words for a pad in its report: 'Pad 2 [GND] of C6 on F.Cu' for a pad on one side, 'PTH pad 8 [GND] of J5' for a
# through-hole pad - with a small p (J5.8 of public_devobordo stayed without its name, CHECKER-V2 2026-12-03)
_STARVED_PAD = re.compile(r"[Pp]ad (\S+) \[(.*)\] of (\S+)")


def _named_in(entry: dict) -> str:
    """The pad a `starved_thermal` finding of KiCad names, as REF.NUMBER - "" where none of its items is a pad."""
    for item in entry.get("items") or []:
        found = _STARVED_PAD.search(str(item.get("description", "")))
        if found:
            return f"{found.group(3)}.{found.group(1)}"
    return ""


def _in_fixed_order(entries: Iterable[dict]) -> List[dict]:
    """B-342: KiCad's findings in an order of pcbx's own before they are walked - by the pad a finding names, then by
    that pad's place, then by the finding's own words. KiCad lists the violations of one board in an order that is its
    own from run to run (2026-12-05, esc_rev1.route: K-504's run and a second run of the same state laid the ten manual
    spokes of one round as ... C31.2, R6.2, C3.2 ... and as ... C31.2, C3.2, R6.2 ...); the manual spokes were laid as
    the list came, and a row that lays two or more published the same copper under another sha256 - or other copper
    where one spoke takes another's room. A finding that names no pad comes behind those that do. Nothing is dropped
    and nothing is added: the same findings, each once, in ONE order whatever order they came in."""
    def key(entry: dict) -> tuple:
        name, place = "", (float("inf"), float("inf"))
        items = [item for item in entry.get("items") or [] if isinstance(item, dict)]
        for item in items:
            found = _STARVED_PAD.search(str(item.get("description", "")))
            if found:
                name = f"{found.group(3)}.{found.group(1)}"
                try:
                    x, y = float(item["pos"]["x"]), float(item["pos"]["y"])
                    if x == x and y == y:                          # (never NaN: an order has to be an order)
                        place = (round(x, 4), round(y, 4))
                except (KeyError, TypeError, ValueError):
                    pass                                           # a pad KiCad gives no place: by its name and words alone
                break
        return (0 if name else 1, name, place, str(entry.get("description", "")),
                tuple(str(item.get("description", "")) for item in items), tuple(str(item.get("uuid", "")) for item in items))

    return sorted(entries, key=key)


def _starved_names(verdict: dict) -> List[str]:
    """The pads KiCad calls starved on a judged board, by name, read from its report - [] where that cannot be read."""
    try:
        report = json.loads(Path(str(verdict["after_report"])).read_text(encoding="utf-8"))
        names = [_named_in(entry) for entry in report.get("violations") or []
                 if entry.get("type") == "starved_thermal" and str(entry.get("severity", "")).lower() == "error"
                 and not entry.get("excluded")]
        return sorted({name for name in names if name})
    except Exception:
        return []


def _spoke_the_rest(run: Run, router: Router, board: Board, pristine: Project, before: Optional[dict], classes: dict,
                    currents: dict, plan: dict, profile, moved_parts: Sequence[str], state: dict, settled: dict,
                    longest: float = 0.0) -> Optional[dict]:
    """B-321, behind the switch L-722 of pcbx.improve: the starved thermal reliefs that are
    LEFT on the board the judge accepted get their manual spokes, and the board is judged once more.
    Why: the gate asks only that a type of error is not more frequent than on the input (HR-OUT-03), and `_spokes`
    answers the pads that are starved NEWLY. The pads the stripped input brings starved stay so - and the benchmark
    counts every one of them: drc = 1 / (1 + errors), 15 points. K-301 run 1 and K-501: public_devobordo.route 2
    starved thermals = 10.0 points, public_rp2040_minimal.route 2 = 10.0, foc_g431.route 11 = 13.75. The designers'
    boards have none: their tracks reach those pads. KiCad counts a track that leaves the pad and ends on its pour as
    a spoke (pcbx.place.mend.Spokes), and the judge reads a manual spoke with its pad's connection (N-011c).
    What is done: every starved pad KiCad names on the accepted board gets a track to its pour, found as in `_spokes`
    (a real second way first, along the pour's own spoke last - that one with its row in deviations.csv; a kind that
    does not fit is skipped for the next). WIDTH, never below what rules.json gives the connection: a short track
    from the pad onto its pour is part of the PAD's connection (N-011c, built into the judge after K-301: the pad's
    current is asked of the pour's spokes and the track together) and gets the width of the pad's own current
    (`pad_amps`); a track to another pad of the net is a conductor and gets the width of the net's current (N-011) -
    or is not laid where that is wider than a track can be; a net without a current its least width. Then ONE
    judgement (`ask_once`: no mend pass, nothing taken off). The new board is the result only
    when the gate accepts it, KiCad counts fewer starved thermals, no error type more and not one connection more
    open; else - also when that judgement fails - the spokes go and the accepted board stands as it was. The
    judgement is paid out of what the run holds back for the end: 1.5 judgements + 20 s have to be left, as for every
    other round (`longest`: the longest judgement of the run, where the caller knows one longer than `settled`'s).
    state["spokes_left"] says what was done, also where nothing was: {"kept", "spokes": [{"pad", "net", "layer",
    "how", "width_mm", "rules_mm": what rules.json asks for "amps", "read_as", "tracks"}], "without": [why a pad got none],
    "errors_before" / "errors_after": KiCad's errors by type, "open_before" / "open_after": KiCad's unconnected
    items, "seconds": the spokes with their judgement, "why"} - run.json `spokes_of_the_input` and the report.
    With L-734 (B-321R, asked here - where a starved pad is left on an accepted board and L-722 is on): `_spoke_by_pad`
    asks the pad's NECK where the pad has no current of its own (foc_g431: four pads of GND that were asked for 35 A),
    a spoke says what its width was asked for (`asked_for`), and EVERY starved pad that is left without a spoke is
    named with the reason that is true of it, in the log and in `without` ("PAD: reason"): its spokes end on an
    island of its pour; no track is as wide as rules.json asks; a track of that width does not pass the exact check;
    the time was not there; its spoke went again with the judgement.
    With L-747 (B-371 - clause (7) of B-348 in one more place; asked here, where a pad that has a current of its own
    in rules.json would be LEFT without a track): that pad is asked once more with `nearer` - a track that is no manual
    spoke only for its length is ended nearer to the pad and is the pad's connection, at the width of the pad's own
    current. foc_g431.route with L-759, 2026-12-06: C37.1 sinks 0 A on GND with 35 A; the run's own copper starves it,
    this step asked it on the accepted board and left it for 'the net's current (35 A)' - its track 2.500 mm outside
    the pad where 2.5 mm is the limit. A pad that gets a track without the switch keeps exactly that track; the spoke
    says `ended_nearer` in run.json, and a pad that is left all the same says that the nearer end was asked.
    With V2-ISLAND-VIA (C-609 = v1's B-355; asked here, where a starved pad's spokes 'end on an island'): the piece of
    its pour that hangs on this pad alone gets ONE via of the net onto the net's copper on another layer
    (pcbx.route.islands.join_pad) - inside this step's mark, judged by the ONE judgement below with the manual spokes
    and gone with them where that says no. Where no via stands the pad is left as before, and the line says why.
    Measured by hand on the floor's boards (2026-12-07): public_devobordo.route J5.8 and aioc.place J2.5, each the
    row's one DRC error. A board without such a pad, and every run with the switch off: all above, word for word.
    With L-759 (B-327, 2026-12-10 - no switch of its own: without L-759 no first step has served a pad and not one line
    of this is reached): a pad the FIRST step served on this layer that KiCad still names starved here is asked as a pad
    this step has not served (`_once_more`). What became of the first step's spoke is read on the accepted board's
    tracks (`_first_spoke_now`): `gone` - a judgement's answer took it off, as the first step's own rule lets it -,
    `stands`, or `not known`; the row of such a pad says it as `first_step`, and every line about the pad says it in
    words. Kept by this step's own rule: the relief is in state["spoked_again"], the book has the copper that serves
    it now, and it is not asked a third time WHILE ONE OF ITS SPOKES STANDS - a spoke this step laid at the checkpoint
    can go with a later judgement's answer as the first step's can, and then the relief is asked again (the row says
    `served_again_before`, the lines say `of an earlier asking of this step`). Not kept: a pad whose spoke stands keeps
    that one; a pad whose spoke had gone has none - said, not hidden.
    THE FILES ARE THIS BOARD'S, OR NOTHING IS READ (B-325's repair, 2026-12-03): the accepted verdict may be older than
    the last judgement written into the judge's folder (nothing was laid since the checkpoint, and another board was
    judged in between), and then the report and the fill it names are that other board's. `Run.holds_the_files_of`
    is asked first; where it says no, no pad is looked for and the log and `spokes_of_the_input` say why.
    -> the result of that judgement in the form of `_settle`, or None: the accepted board stands."""
    verdict = settled["verdict"]
    counted = (verdict.get("drc") or {}).get("after") or {}
    had = dict(counted.get("errors_by_type") or {})
    starved = _starved_left(verdict)
    if not verdict.get("ok") or starved <= 0:
        return None
    lines: List[dict] = []
    without: List[str] = []
    from .. import improve
    by_neck = bool(improve.on("L-734"))                     # B-321R: asked where this step has a starved pad before it

    def stands(why: str, now: Optional[dict] = None, open_now=None, seconds: float = 0.0) -> None:
        state["spokes_left"] = {"kept": False, "spokes": lines, "without": sorted(set(without)), "errors_before": had,
                                "errors_after": had if now is None else now, "open_before": counted.get("unconnected"),
                                "open_after": counted.get("unconnected") if now is None else open_now,
                                "seconds": round(seconds, 1), "why": why}

    if not run.holds_the_files_of(settled.get("target"), verdict):
        # the verdict is older than what the judge's folder holds (another board was judged there after this one): the
        # report and the fill it names are not this board's - no pad is looked for in them
        stands("KiCad's report and fill of the accepted board are not in the judge's folder any more (another board was judged "
               "there after it): no pad is looked for in another board's report")
        run.log(f"{starved} starved thermal relief(s) are left on the accepted board, and the judge's folder holds the report of a "
                f"board that was judged after it: no spokes are looked for in another board's report - the board stands as it is")
        return None
    left = run.time_left()
    need = 1.5 * max(float(settled.get("longest") or 0.0), float(longest or 0.0)) + 20.0
    if left is not None and left < need:
        named = _starved_names(verdict) if by_neck else []
        without += [f"{name}: the time for the spokes and one more judgement was not there" for name in named]
        # B-328 (V2-L737): the price of the rounds the settle asked instead of taking everything off - said where it is paid
        bought = [event for event in state.get("all_off_guard") or [] if str(event.get("what", "")).startswith("a normal round")]
        price = sum(float(event.get("seconds") or 0.0) for event in bought)
        paid = (f" - {price:.0f} s went into {len(bought)} round(s) the settle asked where the tree's rule takes everything off "
                f"(V2-L737)") if bought else ""
        stands(f"{max(left, 0.0):.0f} s of the time limit were left and the spokes with one more judgement take about {need:.0f} s"
               + paid)
        if bought:
            state["spokes_left"]["rounds_bought_s"] = round(price, 1)
        run.log(f"{starved} starved thermal relief(s) are left on the accepted board; {max(left, 0.0):.0f} s of the time limit are "
                f"left and the spokes with one more judgement take about {need:.0f} s: the board stands as it is"
                + (f" - left without a spoke: {', '.join(named)}" if named else "") + paid)
        return None
    try:
        from ..place import mend as mend_module
        from .core import Transaction
        report = json.loads(Path(str(verdict["after_report"])).read_text(encoding="utf-8"))
        filled = Board.load(verdict["after_filled_board"])
        spokes = mend_module.Spokes(filled, router.rules, classes)
        entries = [entry for entry in mend_module.errors_of(report) if entry.get("type") == "starved_thermal"]
    except Exception as error:                              # a helper of another module, a report that is not there
        stands(f"KiCad's report of the accepted board could not be read for its pads ({type(error).__name__}: {str(error)[:200]})")
        run.log(f"no manual spokes for the starved pads that are left ({type(error).__name__}: {str(error)[:200]})")
        return None
    served: Set[str] = state.setdefault("spoked", set())
    mark = board.mark()
    pads: List[str] = []
    on_layers: List[Tuple[str, object]] = []                # (pad, layer) of every spoke of this step: the book by layer
    once_more: List[Tuple[str, object]] = []                # B-327: those of them the FIRST step had served before
    became_of: Dict[Tuple[str, object], str] = {}           # ... and what became of that first spoke (`_first_spoke_now`)
    again_copper: Dict[Tuple[str, object], set] = {}        # ... and the copper this step lays for them (the book, where kept)
    earlier_names: Set[str] = set()                         # ... those of them this step had served once more before
    standing: Optional[set] = None                          # the tracks of the accepted board, read where such a pad is met
    standing_read = False
    by_via: Set[str] = set()                                # C-609: those of `pads` that got a via, no spoke (V2-ISLAND-VIA)
    along_spoke: List[Tuple[str, str]] = []                 # (pad, net) of the spokes that lie along the pour's own spoke
    items = 0
    started = time.time()
    for entry in _in_fixed_order(entries):                  # B-342: in pcbx's own order, never as KiCad's report came
        who = ""                                            # the pad's name once it is known (L-734: every pad is named)
        ended = ""                                          # B-371: what the log says where L-747's nearer end was asked
        revisit = False                                     # B-327: the first step served this pad and KiCad still counts it starved
        earlier = False                                     # ... and this step once more already, with a spoke that has gone too
        became = ""                                         # ... what became of that spoke: "gone" | "stands" | "not known"
        beside = ""                                         # ... and what every line about such a pad says of it
        try:
            pad, layer, zone = mend_module.starved_pad(entry, spokes.pads, filled)
            who = "" if pad is None else str(pad.name)
            island = None                                   # C-609: what was asked of a via for a pad whose spokes end on an island
            has = pad is not None and _has_its_spoke(state, served, pad, layer)      # (B-327: by pad AND layer with L-759)
            revisit = bool(has and _once_more(state, pad, layer))    # (B-327: the first step's spoke did not hold to here)
            earlier = bool(has and not revisit and (pad.name, layer) in (state.get("spoked_again") or ()))
            if revisit or earlier:                          # what became of the spoke that serves it: read on the board
                if not standing_read:
                    standing, standing_read = _copper_on(filled), True
                became = _first_spoke_now(state, pad, layer, standing)
            if earlier and became == "gone":                # the spoke THIS step laid in its place earlier (at the checkpoint)
                revisit = True                              # has gone too: never a third while one stands - but none does
            else:
                earlier = False
            if revisit:                                     # asked as a pad this step has not served
                has = False
                beside = FIRST_SPOKE[became].replace("of the first step", EARLIER) if earlier else FIRST_SPOKE[became]
                became_of[(pad.name, layer)] = became
            if pad is not None and not has and "isolated island" in str(entry.get("description", "")) \
                    and improve.on("V2-ISLAND-VIA"):
                # C-609 (v1's B-355), behind the switch V2-ISLAND-VIA - asked HERE, where the spokes of a pad end on a piece
                # of its pour that hangs on this pad alone: a track onto that piece joins it to nothing more, ONE via of the
                # net inside it, onto the net's copper on another layer, does (pcbx.route.islands.join_pad; measured by hand
                # on the floor's boards, 2026-12-07: public_devobordo.route J5.8 and aioc.place J2.5 - KiCad names the pad
                # no more, nothing new, every hard rule of the judge passes). The via lies inside this step's mark: the ONE
                # judgement below decides for it as it does for the manual spokes, and it goes with them where that says no
                from . import islands as islands_module
                island = islands_module.join_pad(router, filled, pad, layer)
                if island["vias"]:
                    via = island["vias"][0]
                    entry_of_net = router.rules_json["nets"].get(pad.net) or {}
                    own = (entry_of_net.get("pad_amps") or {}).get(pad.name)
                    pads.append(pad.name)
                    on_layers.append((pad.name, layer))
                    by_via.add(pad.name)
                    items += len(island["vias"])
                    lines.append({"pad": pad.name, "net": pad.net, "layer": layer,
                                  "how": f"a via of the net at {float(via.x):g}, {float(via.y):g} in the piece of its pour that "
                                         f"hangs on this pad alone",
                                  "width_mm": round(float(via.size), 4), "rules_mm": round(float(via.size), 4),
                                  "amps": own if own is not None else entry_of_net.get("amps"), "read_as": "a via, no spoke",
                                  "tracks": 0, "vias": len(island["vias"]),
                                  **({"asked_for": "a piece of its pour on this pad alone"} if by_neck else {}),
                                  **(_first_step_row(state, pad, layer, became, earlier) if revisit else {})})
                    if revisit:
                        once_more.append((pad.name, layer))
                        again_copper[(pad.name, layer)] = {uuid for uuid in (getattr(item, "uuid", None) for item in island["vias"])
                                                           if uuid is not None}
                        if earlier:
                            earlier_names.add(pad.name)
                    run.log(f"starved thermal relief of {pad.name} ({pad.net}, {layer}), as the input brought it: its spokes end "
                            f"on a piece of its pour that hangs on this pad alone - {len(island['vias'])} via(s) of {pad.net} "
                            f"({float(via.size):g} / {float(via.drill):g} mm) at "
                            + ", ".join(f"({float(x):g}, {float(y):g})" for x, y in island["at"])
                            + " join(s) that piece to the net's copper on another layer (V2-ISLAND-VIA)" + beside)
                    continue
            if pad is None or has or "isolated island" in str(entry.get("description", "")):
                if by_neck:                                 # the reason that is true of THIS pad, in the log and in run.json
                    told = str(entry.get("description", ""))[:120]
                    who = who or _named_in(entry) or "a pad pcbx cannot find"
                    reason = ("pcbx finds no pad of the board for KiCad's finding" if pad is None else
                              "it has its manual spoke of this run already and KiCad still counts it starved" if has else
                              "its spokes end on an island of its pour - one more track onto that island joins it to nothing more")
                    if island is not None:                  # C-609: the via was asked too, and why none stands
                        reason += f"; no via joins it to the net either (V2-ISLAND-VIA): {island['why']}"
                    reason += beside
                    without.append(f"{who}: {reason}")
                    run.log(f"starved thermal relief of {who}, as the input brought it: left without a spoke - {reason} (KiCad: {told})")
                else:
                    without.append("a pad whose spokes end on an island of its pour, or that has its manual spoke already")
                continue                                    # no pad, a pad that has its spoke, or spokes that end on an island
            amps = (router.rules_json["nets"].get(pad.net) or {}).get("amps")
            done, pieces, asked, current, manual, tried, why_not, asked_for = _spoke_by_pad(router, spokes, filled, pad, layer, zone,
                                                                                            by_neck=by_neck)
            if not pieces and amps and pad.name in ((router.rules_json["nets"].get(pad.net) or {}).get("pad_amps") or {}) \
                    and improve.on("L-747"):
                # B-371, behind the switch L-747 (clause (7) of B-348, one more place): a pad with a current of its own
                # that this step would leave is asked once more, with `nearer` - as `_spokes` asks it at a refusal. A pad
                # that has its track by now keeps exactly that track: the switch is not asked for it
                second = _spoke_by_pad(router, spokes, filled, pad, layer, zone, by_neck=by_neck, nearer=True)
                if second[1]:
                    done, pieces, asked, current, manual, tried, why_not, asked_for = second
                    ended = " - ended nearer to the pad than pcbx.place.mend drew it (L-747)"
                else:
                    ended = " - nor with its track ended nearer to the pad (L-747)"
            if not pieces and by_neck:
                reason = ("; ".join(f"{how}: {text}" for how, text in sorted(why_not.items())) or
                          "pcbx.place.mend finds no track from the pad to its pour") + ended + beside
                without.append(f"{pad.name}: {reason}")
                run.log(f"starved thermal relief of {pad.name} ({pad.net}, {layer}), as the input brought it: left without a spoke - {reason}")
                continue
            if not pieces:
                without.append(f"{pad.name}: no track from the pad to its pour passes the exact check{ended}{beside}")
                run.log(f"starved thermal relief of {pad.name} ({pad.net}, {layer}), as the input brought it: no track from the pad "
                        f"to its pour passes the exact check" + (" at the width its current asks for" if amps else "")
                        + (f" (tried: {', '.join(sorted(tried))})" if tried else "") + ended + beside)
                continue
            transaction = Transaction(router)
            try:
                transaction.lay(pieces)
            except Exception:
                transaction.rollback()                      # nothing of a spoke that could not be laid whole stays
                raise
            laid = transaction.commit()
        except Exception as error:                          # a helper of another module: this pad stays as it is
            if by_neck:
                without.append(f"{who or 'a pad pcbx could not read'}: its spoke could not be laid ({type(error).__name__}: {str(error)[:120]})")
            else:
                without.append(f"a pad whose spoke could not be laid ({type(error).__name__})")
            run.log(f"no manual spoke for {who if by_neck and who else 'a starved pad'} ({type(error).__name__}: {str(error)[:200]})")
            continue
        if not laid:                                        # Transaction.lay lays a piece once: this track is there already
            without.append(f"{pad.name}: the track from the pad to its pour is there already{beside}")
            if by_neck or revisit:                          # (B-327: such a pad is said in any case - the SAME track was found)
                run.log(f"starved thermal relief of {pad.name} ({pad.net}, {layer}), as the input brought it: left without a spoke - "
                        f"the track from the pad to its pour is there already{beside}")
            continue
        pads.append(pad.name)
        on_layers.append((pad.name, layer))
        if revisit:                                         # (B-327: booked where the step is kept, said with the pad below)
            once_more.append((pad.name, layer))
            again_copper[(pad.name, layer)] = {uuid for uuid in (getattr(item, "uuid", None) for item in laid) if uuid is not None}
            if earlier:
                earlier_names.add(pad.name)
        items += len(laid)
        if done["how"] == "along the pour's spoke":
            along_spoke.append((pad.name, pad.net))
        where = f"to {done['to']}" if done.get("to") else done["how"]
        width = max(float(piece["width"]) for piece in pieces)
        read_as = "the pad's connection" if manual else "a conductor of the net"
        lines.append({"pad": pad.name, "net": pad.net, "layer": layer, "how": where, "width_mm": round(width, 4),
                      "rules_mm": round(asked, 4), "amps": current if amps else None, "read_as": read_as, "tracks": len(laid),
                      **({"asked_for": asked_for} if by_neck else {}), **({"ended_nearer": True} if ended else {}),
                      **(_first_step_row(state, pad, layer, became, earlier) if revisit else {})})
        run.log(f"starved thermal relief of {pad.name} ({pad.net}, {layer}), as the input brought it: a manual spoke {where}, "
                f"{len(laid)} track(s) of {width:g} mm (rules.json asks {asked:g} mm"
                + (f": the neck it gives this pad, N-016 (5), {read_as})" if by_neck and asked_for == "the pad's neck" else
                   f" for {current:g} A, {read_as})" if amps else ")") + ended
                + (_in_its_place(became, earlier) if revisit else ""))
    if not pads:
        stands("no pad got a spoke - " + "; ".join(sorted(set(without))[:6]))
        return None
    state["ask_once"] = True
    again, failed = None, ""
    try:
        again = _settle(run, router, board, pristine, before, classes, currents, plan, profile, moved_parts, state)
    except Exception as error:                              # a step that fails does not cost the run its accepted board
        failed = f"{type(error).__name__}: {str(error)[:200]}"
    finally:
        state.pop("ask_once", None)
    seconds = time.time() - started
    now, open_now, open_had = had, counted.get("unconnected"), counted.get("unconnected")
    if again is not None:
        after = (again["verdict"].get("drc") or {}).get("after") or {}
        now, open_now = dict(after.get("errors_by_type") or {}), after.get("unconnected")
    still = int(now.get("starved_thermal") or 0)
    worse = sorted(kind for kind, count in now.items() if count > had.get(kind, 0))
    if again is None:
        why = f"the judgement of the board with them failed ({failed})"
    elif not again["verdict"].get("ok"):
        why = ("the fill or the judgement of the board with them was left at the stage's deadline"      # (B-321: no judge refused it)
               if deadline_module.ended_on_it({"deadline": state.get("deadline")}, again["verdict"]) else
               "the judge refuses the board with them")
    elif worse:
        why = "more errors of " + ", ".join(worse[:4])
    elif still >= starved:
        why = f"KiCad counts {still} starved thermal relief(s) as before"
    elif open_now is None or open_had is None:
        why = "KiCad's count of the open connections is missing"
    elif open_now > open_had:
        why = f"{open_now} connections are open instead of {open_had}"
    else:
        why = ""
    if why:
        board.undo(mark)
        ripup_module.refresh(router)
        if again is not None:
            settled["rounds"] = state.get("asked", settled.get("rounds"))    # that judgement was asked: run.json counts it
        first_now: Dict[str, str] = {}                      # B-327: what the pads the first step had served have NOW, by name
        worst = {"gone": 0, "not known": 1, "stands": 2}    # (a pad met on two layers: the worse of the two is said)
        for key in once_more:
            what = became_of.get(key, "not known")
            first_now[key[0]] = min(first_now.get(key[0], what), what, key=lambda word: worst[word])
        left_with = {"stands": " - its manual spoke of the first step stands (B-327)",
                     "gone": " - its manual spoke of the first step had gone with a judgement's answer: the pad has none (B-327)",
                     "not known": " - it had a manual spoke of the first step (B-327)"}
        if by_neck:                                         # these pads are left without a spoke too: by name, with why
            without += [f"{name}: its {'via' if name in by_via else 'spoke'} went again ({why})"
                        + ("" if name not in first_now else left_with[first_now[name]].replace("of the first step", EARLIER)
                           if name in earlier_names else left_with[first_now[name]]) for name in pads]
        stands(why, now, open_now, seconds)
        run.log(f"the manual spokes for {len(pads)} pad(s) the input brought starved go again ({why}): the board the judge accepted stands"
                + (f" - left without a spoke: {', '.join(pads)}" if by_neck else ""))
        if first_now:                                       # said in any case, by what the board holds
            by_word = {word: sorted(name for name, what in first_now.items() if what == word) for word in worst}
            run.log(f"{len(first_now)} of them had a manual spoke {'of the first step' if not earlier_names else 'from earlier in this run'} (B-327)"
                    + (f"; it stands as it stood for {', '.join(by_word['stands'][:6])}" if by_word["stands"] else "")
                    + (f"; it had gone with a judgement's answer for {', '.join(by_word['gone'][:6])} - no spoke stands for such a pad now"
                       if by_word["gone"] else "")
                    + (f"; what became of it is not known for {', '.join(by_word['not known'][:6])}" if by_word["not known"] else ""))
        return None
    served.update(pads)
    for name, on_layer in on_layers:
        _book_spoke(state, served, name, on_layer)
    if once_more:                                           # B-327: kept - these reliefs are not asked a third time
        state.setdefault("spoked_again", set()).update(once_more)
        book = state.setdefault("spokes_first_copper", {})      # ... and the book has the copper that serves each of them NOW:
        for key in once_more:                                   # the first spoke where it stands, with what was laid here -
            stood = set(book.get(key) or ()) if became_of.get(key) == "stands" else set()
            book[key] = stood | set(again_copper.get(key) or ())       # (none known: `not known`, never asked a third time)
        gone_for = sorted({name for name, on_layer in once_more if became_of.get((name, on_layer)) == "gone"})
        run.log(f"{len(once_more)} relief(s) the first step had served and KiCad still counted starved got the end step's spoke or "
                f"via, and it is kept ({', '.join(name for name, _layer in once_more[:6])}"
                + (f"; {'the first step' if not earlier_names else 'an earlier step'}'s spoke had gone with a judgement's answer for "
                   f"{', '.join(gone_for[:6])}" if gone_for else "") + "; B-327)")
    for name, net in along_spoke:                           # as `_spokes` says it, for the spokes that stay
        run.deviation("route", name, "other", item="manual spoke along the pour's own spoke", other=net,
                      reason="the pad has one way out of its pour and KiCad wants two spokes (starved_thermal): the track is "
                             "counted as the second, the copper is hardly more than one",
                      recovery_step="join the pad to its capacitor by a track, or give it a solid zone connection")
    state["spokes_left"] = {"kept": True, "spokes": lines, "without": sorted(set(without)), "errors_before": had,
                            "errors_after": now, "open_before": open_had, "open_after": open_now, "seconds": round(seconds, 1),
                            "why": f"the gate accepts the board, starved thermal reliefs {starved} -> {still}, no error type and "
                                   f"no open connection more"}
    state.setdefault("spokes", []).append({"round": state["asked"] - 1, "pads": pads, "items": items, "of_the_input": True})
    run.log(f"manual spokes for {len(pads)} pad(s) the input brought starved: KiCad counts {still} starved thermal relief(s) "
            f"instead of {starved}, the judge accepts the board - it is the result")
    return dict(again, spokes=state["spokes"])


SPOKES_AT_CHECKPOINT = "V2-ROUTE-SPOKES-AT-CHECKPOINT"      # B-324


def _spokes_at_the_checkpoint(run: Run, router: Router, board: Board, pristine: Project, before: Optional[dict], classes: dict,
                              currents: dict, plan: dict, profile, moved_parts: Sequence[str], state: dict, early: dict) -> dict:
    """B-324, behind the switch V2-ROUTE-SPOKES-AT-CHECKPOINT (it presupposes L-722): THE STARVED PADS OF THE ACCEPTED BOARD
    GET THEIR MANUAL SPOKES WHEN THE CHECKPOINT IS MADE - `_spoke_the_rest`, the step of the run's end, asked on the board
    the judge has just accepted with the critical nets: the pads the input brought starved (and any the critical nets
    starved that `_spokes` did not answer).
    Why: at the end that step is paid out of what the run holds back - 1.5 judgements + 20 s OF THE BOARD WITH ALL ITS
    COPPER have to be left - and the clock holds back by the judgement of the checkpoint (3 judgements + 30 s,
    `_Clock.learn`), which the last settle of the fuller board uses up. system76_launch.route (the CHECKER, 2026-12-09):
    v1.0.0's judgement took 292 s, half the limit was held back, no other net was laid and the step ran on the
    checkpoint (4 pads, accepted with 0 starved thermals at 1487 s, 29 % routed). With K-022's judgement of 107 s the
    tree lays the other nets until 1450 s (54 % routed), its last settle ends at 1750 s and the step says `50 s of the
    time limit are left and the spokes with one more judgement take about 321 s: the board stands as it is` - 4 DRC
    errors where v1.0.0 has none. Holding back more would not mend it at a known price (the last judgement is twice the
    checkpoint's there). Asking the step HERE does: one fill and one judgement of the board at its SMALLEST - what
    v1.0.0 paid - and the spokes are in the checkpoint, so in every board the run can still end with.
    What stays as it was: the step itself (`_spoke_the_rest`: its time check, its ONE judgement, spokes that go again
    where that says no - the accepted board then stands, and the run's end asks once more as before); a checkpoint
    without a starved pad; every run with the switch off - where no pad is starved the switch is not even asked.
    -> `early` as it came, or the settle of the board WITH its spokes (the form of `_settle`).
    state["spokes_early"] (run.json `spokes_early`): {"kept", "starved_before", "starved_after", "seconds"}; what the
    step did pad by pad is in `spokes_of_the_input`, as ever."""
    verdict = early.get("verdict") or {}
    starved = _starved_left(verdict)
    if not verdict.get("ok") or starved <= 0:
        return early
    from .. import improve
    if not (improve.on(SPOKES_AT_CHECKPOINT) and improve.on("L-722")):
        return early
    started = time.time()
    spoked = _spoke_the_rest(run, router, board, pristine, before, classes, currents, plan, profile, moved_parts, state, early,
                             longest=float(early.get("longest") or 0.0))
    kept = spoked is not None
    still = _starved_left(spoked["verdict"]) if kept else starved
    state["spokes_early"] = {"kept": kept, "starved_before": starved, "starved_after": still,
                             "seconds": round(time.time() - started, 1)}
    if kept:
        run.log(f"the checkpoint is made of the board WITH these spokes ({starved} -> {still} starved thermal relief(s)): they were "
                f"asked before the other nets are laid, while one judgement of the board is at its shortest ({SPOKES_AT_CHECKPOINT})")
        return spoked
    run.log(f"the spokes for the {starved} starved pad(s) of the checkpoint were asked before the other nets and are not kept: the "
            f"checkpoint is the board as the judge accepted it, and the run's end asks once more ({SPOKES_AT_CHECKPOINT})")
    return early


def _spoke_first(run: Run, router: Router, before: Optional[dict], pristine: Project, same_board: bool, classes: dict,
                 copper: Optional[dict] = None) -> Optional[dict]:
    """B-362, behind the switch L-759 (it presupposes L-722): THE PADS THE BOARD BRINGS STARVED GET THEIR MANUAL SPOKES
    FIRST - before any copper of the run is laid, on the board that goes on.
    Why: `_spoke_the_rest` (L-722 / L-734) serves these pads on the LAST board the judge accepts and pays one more
    judgement for them out of the end's time. A run that has no such time, or falls back to its checkpoint, publishes
    them starved, and the benchmark counts every one (15 points / (1 + errors)) - K-504: foc_g431.route falls back with
    its 11 (one judgement takes 182 s there), esc_rev1.place stands with TP13.1 ('217 s of the time limit are left and
    the spokes with one more judgement take about 226 s'). The pads are known before the first net is laid: KiCad's
    report of the board the stage starts from names them.
    How: on KiCad's fill of that board every starved pad gets the track `_spoke_by_pad` gives it (the width rules.json
    gives the pad's connection; L-734's neck), laid through the router's transaction as copper of this run and LOCKED as
    the critical nets are: the fields and the exact check know it, the retry list leaves it, the judge is told of it as
    of every item, and the judgement that makes the checkpoint judges it with the critical nets. No judgement is spent
    on the spokes; a spoke the judge names goes by that judgement's own answer. A pad that is left starved, or comes
    new, is `_spokes`' and `_spoke_the_rest`'s as before - a pad served here is not served twice (`state["spoked"]`).
    The board: where the stage's board is the run's input, the judge's own fill and report of it (`before`). Where parts
    were placed first the judge's `before` is the board as it came, so KiCad fills and checks the placed board once
    here (pcbx.gate.drc_filled, seconds - only where the placement's own note names pads that may starve:
    run.json `placement.thermal_reliefs`).
    Asked only where there is such a pad to look for: L-759 first, then L-722, then L-734 for the width.
    `copper` (B-327; the caller's own dict, not for run.json): filled with {(pad, layer): {uuid of each track laid for
    that relief}} - a spoke of this step can go again with a judgement's answer (above), and the book has to know which
    copper it was (`_first_spoke_now`).
    -> None: nothing was asked, or a switch is off (the run is what it was); else what run.json says as
    `spokes_first`: {"when", "on": which board, "starved": pads KiCad named, "pads": [the pads that got a spoke],
    "spokes": [as `spokes_of_the_input`], "without": ["PAD: why"], "items": tracks laid, "seconds"}."""
    if same_board:
        named = int(((before or {}).get("errors_by_type") or {}).get("starved_thermal") or 0)
        if named <= 0 or not (before or {}).get("report") or not (before or {}).get("filled_board"):
            return None
    else:
        facts = getattr(run, "facts", None)
        note = ((facts.get("placement") or {}).get("thermal_reliefs") or {}) if isinstance(facts, dict) else {}
        if not note.get("may_starve_after_the_placement"):
            return None
    from .. import improve
    if not improve.on("L-759") or not improve.on("L-722"):
        return None
    by_neck = bool(improve.on("L-734"))
    started = time.time()
    out = {"when": "before the critical nets", "on": "the input" if same_board else "the board with its parts placed",
           "starved": 0, "pads": [], "spokes": [], "without": [], "items": 0, "seconds": 0.0}
    try:
        from ..place import mend as mend_module
        from .core import Transaction
        if same_board:
            report_path, filled_path = before["report"], before["filled_board"]
        else:
            checked = gate_module.drc_filled(pristine.pcb_path, run.scratch("spokes_first"))
            report_path, filled_path = checked["report"], checked["filled_board"]
        report = json.loads(Path(str(report_path)).read_text(encoding="utf-8"))
        filled = Board.load(filled_path)
        spokes = mend_module.Spokes(filled, router.rules, classes)
        entries = [entry for entry in mend_module.errors_of(report) if entry.get("type") == "starved_thermal"]
    except Exception as error:                              # a helper of another module, a report that is not there
        out.update(why=f"KiCad's report of {out['on']} could not be read for its pads ({type(error).__name__}: {str(error)[:200]})",
                   seconds=round(time.time() - started, 1))
        run.log(f"no manual spokes before the critical nets ({type(error).__name__}: {str(error)[:200]})")
        return out
    out["starved"] = len(entries)
    for entry in _in_fixed_order(entries):                  # B-342: in pcbx's own order, never as KiCad's report came
        who = ""
        try:
            pad, layer, zone = mend_module.starved_pad(entry, spokes.pads, filled)
            who = "" if pad is None else str(pad.name)
            # (B-327: a pad that has its spoke on ANOTHER layer is served on this one too - KiCad counts a relief per
            #  layer; only the same pad on the same layer has its spoke already)
            has = pad is not None and any(row["pad"] == pad.name and row["layer"] == layer for row in out["spokes"])
            if pad is None or has or "isolated island" in str(entry.get("description", "")):
                who = who or _named_in(entry) or "a pad pcbx cannot find"
                reason = ("pcbx finds no pad of the board for KiCad's finding" if pad is None else
                          "it has its manual spoke of this run already" if has else
                          "its spokes end on an island of its pour - one more track onto that island joins it to nothing more")
                out["without"].append(f"{who}: {reason}")
                run.log(f"starved thermal relief of {who}, as {out['on']} brought it: no spoke before the critical nets - {reason}")
                continue
            amps = (router.rules_json["nets"].get(pad.net) or {}).get("amps")
            done, pieces, asked, current, manual, tried, why_not, asked_for = _spoke_by_pad(router, spokes, filled, pad, layer, zone,
                                                                                            by_neck=by_neck)
            if not pieces:
                reason = "; ".join(f"{how}: {text}" for how, text in sorted(why_not.items())) or \
                    ("no track from the pad to its pour passes the exact check" + (f" (tried: {', '.join(sorted(tried))})" if tried else ""))
                out["without"].append(f"{pad.name}: {reason}")
                run.log(f"starved thermal relief of {pad.name} ({pad.net}, {layer}), as {out['on']} brought it: no spoke before the "
                        f"critical nets - {reason}")
                continue
            transaction = Transaction(router)
            try:
                transaction.lay(pieces)
            except Exception:
                transaction.rollback()                      # nothing of a spoke that could not be laid whole stays
                raise
            laid = transaction.commit()
        except Exception as error:                          # a helper of another module: this pad stays as it is
            out["without"].append(f"{who or 'a pad pcbx could not read'}: its spoke could not be laid ({type(error).__name__}: "
                                  f"{str(error)[:120]})")
            run.log(f"no manual spoke before the critical nets for {who or 'a starved pad'} ({type(error).__name__}: {str(error)[:200]})")
            continue
        if not laid:                                        # Transaction.lay lays a piece once: this track is there already
            out["without"].append(f"{pad.name}: the track from the pad to its pour is there already")
            run.log(f"starved thermal relief of {pad.name} ({pad.net}, {layer}), as {out['on']} brought it: no spoke before the "
                    f"critical nets - the track from the pad to its pour is there already")
            continue
        for item in laid:                                   # as the critical nets: the retry list leaves them where they lie
            router.board.set_locked(item, True)
        if copper is not None:                              # (B-327: which copper stands for this relief)
            copper.setdefault((pad.name, layer), set()).update(
                uuid for uuid in (getattr(item, "uuid", None) for item in laid) if uuid is not None)
        if pad.name not in out["pads"]:                     # (a pad served on two layers is one pad)
            out["pads"].append(pad.name)
        out["items"] += len(laid)
        where = f"to {done['to']}" if done.get("to") else done["how"]
        width = max(float(piece["width"]) for piece in pieces)
        read_as = "the pad's connection" if manual else "a conductor of the net"
        out["spokes"].append({"pad": pad.name, "net": pad.net, "layer": layer, "how": where, "width_mm": round(width, 4),
                              "rules_mm": round(asked, 4), "amps": current if amps else None, "read_as": read_as,
                              "tracks": len(laid), "asked_for": asked_for})
        if done["how"] == "along the pour's spoke":         # as `_spokes` says it
            run.deviation("route", pad.name, "other", item="manual spoke along the pour's own spoke", other=pad.net,
                          reason="the pad has one way out of its pour and KiCad wants two spokes (starved_thermal): the track is "
                                 "counted as the second, the copper is hardly more than one",
                          recovery_step="join the pad to its capacitor by a track, or give it a solid zone connection")
        run.log(f"starved thermal relief of {pad.name} ({pad.net}, {layer}), as {out['on']} brought it: a manual spoke {where}, "
                f"{len(laid)} track(s) of {width:g} mm (rules.json asks {asked:g} mm"
                + (f": the neck it gives this pad, N-016 (5), {read_as})" if asked_for == "the pad's neck" else
                   f" for {current:g} A, {read_as})" if amps else ")")
                + " - laid before the critical nets (L-759)")
    out["seconds"] = round(time.time() - started, 1)
    run.log(f"manual spokes before the critical nets (L-759): {len(out['pads'])} of the {len(entries)} pad(s) KiCad calls starved on "
            f"{out['on']} got a track to their pour ({out['items']} track(s), locked); they are judged with the board at every "
            f"judgement" + (f" - without a spoke: {'; '.join(out['without'][:6])}" if out["without"] else ""))
    return out


def _keep_judged_files(run: Run, target, verdict: dict) -> dict:
    """B-325: KiCad's report and fill of the board a verdict was given for (`target`), copied into a scratch folder of
    their own. Why: the verdict names them by path, in the judge's scratch folder, and the next judgement written into
    that folder puts its own in their place (pcbx.run.Run.judge). Whoever reads them LATER than the next judgement
    keeps them first - the checkpoint, whose spokes may be looked for when the run falls back, many judgements later.
    Kept only while they ARE that board's (`Run.holds_the_files_of`).
    -> {"after_report": path, "after_filled_board": path} of the copies; {} where they are another board's by now or
    one could not be copied (logged)."""
    kept: Dict[str, str] = {}
    try:
        if not run.holds_the_files_of(target, verdict):
            run.log("KiCad's report and fill of the checkpoint are not kept beside it: the judge's folder holds another board's")
            return {}
        folder = run.scratch("checkpoint_judged")
        for key in ("after_report", "after_filled_board"):
            source = Path(str(verdict[key]))
            kept[key] = str(shutil.copyfile(source, folder / source.name))
    except (OSError, KeyError) as error:
        run.log(f"KiCad's report and fill of the checkpoint could not be kept beside it ({type(error).__name__}: {str(error)[:160]})")
        return {}
    return kept


def _spokes_for_the_checkpoint(run: Run, router: Router, pristine: Project, classes: dict, currents: dict, profile,
                               moved_parts: Sequence[str], state: dict, checkpoint: dict, need: float, room: Optional[float],
                               moment: str) -> Optional[dict]:
    """B-325, behind the switch L-733 (it presupposes L-722): what a run PUBLISHES when it falls back to its checkpoint
    carries the manual spokes B-321 would lay on that board.
    Why: `_spoke_the_rest` works on the board of the LAST judgement, and only when that one is accepted. A run that
    lays the other nets, is refused to the end and returns its checkpoint publishes a board that never saw the step -
    K-501: foc_g431.route 11 -> 11 and esc_rev1.route 12 -> 12 starved thermals, where a run whose clock left the
    other nets no time got 11 -> 4 on the same board (2026-12-02). Both rows end by their clock; on a quiet PC they
    return their checkpoint, and L-722 and L-734 gave them nothing.
    How: on a COPY of the board the judge accepted (`checkpoint["target"]`). The starved pads KiCad names on it get
    the track `_spoke_by_pad` gives them - asked of pcbx.place.mend.Spokes on the judge's fill of that board, its
    exact check standing in for the router's -, KiCad fills the copy and the judge is asked ONCE. The copy is what a
    fall-back publishes (`checkpoint["with_spokes"]`) only if the gate accepts it, KiCad counts fewer starved
    thermals, no error type more and not one connection more open (B-321's rule); else the checkpoint is what it was.
    THE RUN'S OWN BOARD, ROUTER AND RESULTS ARE NOT TOUCHED: a run that does not fall back lays and publishes what it
    did without the switch, and `_spoke_the_rest` serves its last board as before. NOR ARE THE FILES ITS VERDICTS NAME:
    a verdict names KiCad's report and fill of its board by path, in the judge's scratch folder, and the next
    judgement in that folder writes its own over them. So the copy is judged in a folder of its own
    (`Run.judge(work=...)`), and what the judge saw of the checkpoint is kept beside it when it is made
    (`_keep_judged_files`) and read from there at either moment. Found by the probe of 2026-12-03 (rp2040, three nets,
    no time limit): judged in the run's one folder, the copy's report - no starved pad - became the report of the
    checkpoint's own verdict, the run ended on that verdict, and `_spoke_the_rest` laid nothing on its last board (6
    starved thermals published where L-722 alone leaves none); and at the fall-back the folder holds the report of the
    refused last board, not the checkpoint's.
    What it costs, and who pays: one fill and one judgement (`need`: the caller's measure of them, seconds). They are
    never taken from the search: the copy is made only where `room` holds them - at the checkpoint the room the clock
    holds back above what the end needs, at the fall-back what the clock held back and the end did not use (`room`
    None: a run without a time limit). Where it does not, nothing is made, the checkpoint keeps its starved pads and
    the log says the seconds that were missing (`moment` says which of the two it was).
    Asked only where the accepted board has a starved thermal left: L-733 first, then L-722 (a run with L-733 off asks
    L-722 where it always did), then L-734 for the width (`_spoke_by_pad`).
    state["spokes_at_checkpoint"] (run.json `spokes_of_the_checkpoint`) says what was done, in the form of
    `spokes_of_the_input`, with "when" and - where the room was too small - "missing_s".
    -> None: nothing was asked; else {"kept": bool, "seconds": what it took}; when kept, checkpoint["with_spokes"] =
    {"target": the filled copy, "verdict", "new_items": the checkpoint's and the spokes, "pads", "judgement"}."""
    verdict = checkpoint["verdict"]
    counted = (verdict.get("drc") or {}).get("after") or {}
    had = dict(counted.get("errors_by_type") or {})
    starved = _starved_left(verdict)
    if not verdict.get("ok") or starved <= 0:
        return None
    from .. import improve
    if not (improve.on("L-733") and improve.on("L-722")):
        return None
    by_neck = bool(improve.on("L-734"))
    started = time.time()
    lines: List[dict] = []
    without: List[str] = []
    pads: List[str] = []

    def record(kept: bool, why: str, now: Optional[dict] = None, open_now=None, **more) -> dict:
        seconds = time.time() - started
        state["spokes_at_checkpoint"] = {"kept": kept, "when": moment, "spokes": lines, "without": sorted(set(without)),
                                         "errors_before": had, "errors_after": had if now is None else now,
                                         "open_before": counted.get("unconnected"),
                                         "open_after": counted.get("unconnected") if now is None else open_now,
                                         "seconds": round(seconds, 1), "why": why, **more}
        return {"kept": kept, "seconds": seconds}

    kept = checkpoint.get("judged_files")
    if kept is None:                                        # the first moment: the checkpoint's judgement is the run's latest
        kept = checkpoint["judged_files"] = _keep_judged_files(run, checkpoint["target"], verdict)
    if room is not None and room < need:
        missing = need - max(room, 0.0)
        run.log(f"{starved} starved thermal relief(s) on the checkpoint: the copy with their spokes is not made {moment} - one fill "
                f"and one judgement take about {need:.0f} s and {max(room, 0.0):.0f} s can be paid without taking time from the "
                f"search ({missing:.0f} s are missing): the checkpoint keeps its starved pads")
        out = record(False, f"{moment}: one fill and one judgement take about {need:.0f} s, {max(room, 0.0):.0f} s could be paid "
                            f"without taking time from the search", missing_s=round(missing, 1))
        return dict(out, seconds=0.0)
    if not kept:
        return record(False, "KiCad's report and fill of the checkpoint were not kept beside it, and what the judge's folder holds "
                             "is another board's: no spokes are looked for")
    try:
        from types import SimpleNamespace
        from ..place import mend as mend_module
        report = json.loads(Path(str(kept["after_report"])).read_text(encoding="utf-8"))
        filled = Board.load(kept["after_filled_board"])
        spokes = mend_module.Spokes(filled, router.rules, classes)
        entries = [entry for entry in mend_module.errors_of(report) if entry.get("type") == "starved_thermal"]
        side = Board.load(checkpoint["target"])
        side.seed_uuids(f"{run.options.get('seed') or 0}:checkpoint spokes")
        checked = SimpleNamespace(rules_json=router.rules_json,       # (B-307: ... and no spoke into a closed polygon)
                                  _problems=lambda pieces: spokes.exact.check(pieces) or _of_the_closure(router, pieces))
        added: List[object] = []
        for entry in _in_fixed_order(entries):              # B-342: in pcbx's own order, never as KiCad's report came
            pad, layer, zone = mend_module.starved_pad(entry, spokes.pads, filled)
            if pad is None or "isolated island" in str(entry.get("description", "")):
                without.append(f"{_named_in(entry) or 'a pad pcbx cannot find'}: " + (
                    "pcbx finds no pad of the board for KiCad's finding" if pad is None else
                    "its spokes end on an island of its pour - one more track onto that island joins it to nothing more"))
                continue
            amps = (router.rules_json["nets"].get(pad.net) or {}).get("amps")
            done, pieces, asked, current, manual, _tried, why_not, asked_for = _spoke_by_pad(checked, spokes, filled, pad, layer, zone,
                                                                                             by_neck=by_neck)
            if not pieces:
                without.append(f"{pad.name}: " + ("; ".join(f"{how}: {text}" for how, text in sorted(why_not.items()))
                                                  or "pcbx.place.mend finds no track from the pad to its pour"))
                continue
            tracks = [side.add_track(piece["net"], piece["layer"], tuple(piece["start"]), tuple(piece["end"]), float(piece["width"]))
                      for piece in pieces]
            added += tracks
            pads.append(pad.name)
            where = f"to {done['to']}" if done.get("to") else done["how"]
            lines.append({"pad": pad.name, "net": pad.net, "layer": layer, "how": where,
                          "width_mm": round(max(float(piece["width"]) for piece in pieces), 4), "rules_mm": round(asked, 4),
                          "amps": current if amps else None, "read_as": "the pad's connection" if manual else "a conductor of the net",
                          "tracks": len(tracks), "asked_for": asked_for})
        if not pads:
            return record(False, "no pad got a spoke - " + "; ".join(sorted(set(without))[:6]))
        teardrops_module.flag(side, added, [], classes)
        name = Path(str(checkpoint["target"])).name
        laid = side.save(run.scratch("checkpoint_spokes_laid") / name)
        kicad.copy_project_context(pristine.dir, laid.parent, pristine.name, pristine.name, with_schematic=False)
        target = run.scratch("checkpoint_spokes") / name
        deadline_module.within(state, "KiCad's fill of the checkpoint with its spokes", kicad.refill_zones, laid, target)      # (B-321: under the watch)
        new_items = {"tracks": [str(uuid) for uuid in checkpoint["new_items"].get("tracks", ())] + [str(item.uuid) for item in added],
                     "vias": [str(uuid) for uuid in checkpoint["new_items"].get("vias", ())],
                     "zones": [str(uuid) for uuid in checkpoint["new_items"].get("zones", ())]}
        checkpoint["spokes_judged"] = True                   # asked once: a second moment does not ask again
        again = deadline_module.within(state, "the judgement of the checkpoint with its spokes", run.judge, target,      # (B-321)
                                       new_items=new_items, moved_parts=moved_parts, classes=classes, currents=currents,
                                       declared_regions=checkpoint.get("declared") or [], profile=profile,
                                       planes=state.get("planes"),
                                       work="gate_checkpoint_spokes")     # a folder of its own: the run's verdicts keep their files
        state["asked"] = state.get("asked", 0) + 1               # a judgement of the run: run.json counts it
    except Exception as error:                              # a helper of another module, a report that is not there, KiCad
        run.log(f"no manual spokes for the checkpoint ({type(error).__name__}: {str(error)[:200]}): it stands as it is")
        return record(False, f"the copy of the checkpoint with its spokes could not be made or judged ({type(error).__name__}: "
                             f"{str(error)[:200]})")
    after = (again.get("drc") or {}).get("after") or {}
    now, open_now, open_had = dict(after.get("errors_by_type") or {}), after.get("unconnected"), counted.get("unconnected")
    still = int(now.get("starved_thermal") or 0)
    worse = sorted(kind for kind, count in now.items() if count > had.get(kind, 0))
    if not again.get("ok"):
        why = "the judge refuses the board with them"
    elif worse:
        why = "more errors of " + ", ".join(worse[:4])
    elif still >= starved:
        why = f"KiCad counts {still} starved thermal relief(s) as before"
    elif open_now is None or open_had is None:
        why = "KiCad's count of the open connections is missing"
    elif open_now > open_had:
        why = f"{open_now} connections are open instead of {open_had}"
    else:
        why = ""
    if why:
        without += [f"{name}: its spoke was not kept ({why})" for name in pads]
        run.log(f"the manual spokes for {len(pads)} starved pad(s) of the checkpoint are not kept ({why}): a fall-back publishes the "
                f"checkpoint as it is")
        return record(False, why, now, open_now)
    out = record(True, f"the gate accepts the checkpoint with its spokes, starved thermal reliefs {starved} -> {still}, no error type "
                       f"and no open connection more", now, open_now)
    checkpoint["with_spokes"] = {"target": target, "verdict": again, "new_items": new_items, "pads": pads, "judgement": state["asked"]}
    run.log(f"the checkpoint has its spokes on a copy, made {moment} ({', '.join(pads)}): KiCad counts {still} starved thermal "
            f"relief(s) instead of {starved}, the judge accepts it - a fall-back publishes that board ({out['seconds']:.0f} s)")
    return out


# --------------------------------------------------------------------------------------------- the look (B-350, L-724)
def _twins(board: Board, side: Board, items: Iterable[object]) -> List[object]:
    """The pads and vias of `side` - a board read from what `board` wrote - that ARE `items` of `board`: a pad by its
    place among the pads (the file keeps their order), a via by its uuid. An item without a twin is left out."""
    pads, theirs = board.pads(), side.pads()
    pad_of = {id(pad): twin for pad, twin in zip(pads, theirs)} if len(pads) == len(theirs) else {}
    via_of = {via.uuid: via for via in side.vias}
    found = [pad_of.get(id(item)) if type(item).__name__ == "Pad" else via_of.get(getattr(item, "uuid", None)) for item in items]
    return [item for item in found if item is not None]


def _left_with_a_look(run: Run, router: Router, board: Board, pristine: Project, classes: dict, currents: dict, profile,
                      moved_parts: Sequence[str], state: dict, early: Optional[dict]) -> Callable[[], float]:
    """B-350, behind the switch L-724: the clock the laying of the other nets asks between two nets - with THE LOOK.
    Why: the stage asks the judge twice - after the critical nets (the checkpoint) and at the end - and what it holds
    back for the end is learned from the FIRST (`_Clock.learn`: 30 s and 3 rounds of that judgement). A board with the
    other nets takes longer to judge than the board with the critical nets (K-504, video_4layer.route: 73 s at the
    checkpoint, 94 s at the end; .place 1.47 times), and the search of the net in work runs on past the clock (45 s
    there). The ONE judgement of the board with the other nets was refused 52 s (.place: 23 s) too late to be answered,
    the run fell back to its checkpoint, and the copper of 49 minutes was not published.
    How: what is returned here is `clock.left` with ONE moment added - the first time the laying asks for its time and
    LOOK_AT rounds of the checkpoint's judgement, or fewer, are left for copper. At that moment, and at no other of the
    run, the board as it stands is judged once (`_look`), on a copy - if
      * LOOK_ROOM rounds are still left (a clock that is over - the time, the memory - asks for nothing; a look the
        copper's time could not pay for is not made),
      * the other nets have been laid for LOOK_NOT_BEFORE rounds by then (a run with little time for copper, or one
        that is handed its other nets with fewer than LOOK_AT rounds left, settles once, at its end, as it did), and
      * the run's copper is not the checkpoint's any more.
    Where one of the three does not hold the moment has passed: no look comes later in that run. (CHECKER-V2,
    2026-12-05: a window - the first asking at which the three hold - made the look on five rows of K-504 where the
    moment makes it on the two it was built for; esc_rev1.place, whose copper ends by itself, would have paid a
    judgement out of its end.)
    The switch is asked at that moment, where the three hold, and nowhere else: a run in which it never comes does not
    name it, and with the switch off the moment passes and nothing is done.
    -> `clock.left` ITSELF where no look can come (no time limit, no checkpoint, no measured round): such a run is
    handed what it was always handed."""
    clock: _Clock = state["clock"]
    checkpoint = state.get("checkpoint")
    round_s = float((early or {}).get("longest") or 0.0)
    if not run.options.get("time_limit") or checkpoint is None or round_s <= 0.0:
        return clock.left
    accepted = set(checkpoint["new_items"]["tracks"]) | set(checkpoint["new_items"]["vias"])
    started = time.time()
    over: List[bool] = []                                   # the moment has been: once in a run, whatever came of it

    def left() -> float:
        now = clock.left()
        if over or now > LOOK_AT * round_s:
            return now
        over.append(True)                                   # THE moment
        if now < LOOK_ROOM * round_s or time.time() - started < LOOK_NOT_BEFORE * round_s:
            return now                                      # too near the end, or too near the checkpoint: no look in this run
        if {item.uuid for item in router.laid} == accepted:
            return now                                      # the board is the checkpoint still: the judge has seen it
        from .. import improve
        if not improve.on("L-724"):
            return now
        with run.stage("the look"):
            _look(run, router, board, pristine, classes, currents, profile, moved_parts, state, now)
        return clock.left()

    return left


def _look(run: Run, router: Router, board: Board, pristine: Project, classes: dict, currents: dict, profile,
          moved_parts: Sequence[str], state: dict, left: float) -> dict:
    """B-350 (L-724), the look itself: ONE judgement of the board as it stands - the critical nets and what is laid of
    the others - while copper is still being laid. `left`: the time for copper at that moment.
    THE RUN'S BOARD, ROUTER AND RESULTS ARE NOT TOUCHED, and nothing is taken off for a refusal. The board is written
    as it stands and read back as a COPY; the copy gets the teardrop flags the judge asks of every board (HR-MFG-04:
    off where the run's copper ends no more, on where it ends now - `_twins` finds the pads and vias the run flagged
    earlier), KiCad fills it under the input's rules and the judge is asked in a folder of its own
    (`Run.judge(work=...)`: the run's verdicts keep their files, as for the copy of `_spokes_for_the_checkpoint`).
    What comes of it:
      * the judge ACCEPTS the board and KiCad counts no more open connections on it than on the checkpoint: it IS the
        checkpoint from now on (state["checkpoint"], marked "look" and with the words a fall-back says of it) - what
        the run falls back to holds the other nets laid until now. The run's own board is still settled at the end,
        with its mend; the spokes of this checkpoint's starved pads are looked for only if the run falls back to it
        (B-325; what was recorded of the earlier checkpoint's spokes is marked "replaced_by_the_look");
      * the judge REFUSES it: the board and the checkpoint stay what they are - the end will have to answer it;
      * either way the round of THIS judgement, of the board as it has grown, sets what is held back for the end:
        30 s and 3 rounds after an accepted look (the last judgement and one answer, as `_Clock.learn`), 30 s and
        LOOK_REFUSED rounds after a refused one (the last judgement and two answers) - at most half of the limit, never
        less than before.
    A look that fails (KiCad, a file, the judge) costs its seconds and nothing else.
    -> state["look"] (run.json `look`): {"at_s", "left_for_copper_s", "items", "held_back_before_s", "judgement", "ok",
    "rules": the hard rules of a refusal, "open" / "open_at_checkpoint": KiCad's counts, "seconds": the round,
    "held_back_s", "checkpoint": is the look's board the checkpoint now, "said": one sentence for report.md} - or, for
    a look that failed, {"at_s", "left_for_copper_s", "items", "held_back_before_s", "failed", "seconds", "said"}."""
    clock: _Clock = state["clock"]
    limit = float(run.options.get("time_limit") or 0.0)
    earlier = state.get("checkpoint") or {}
    held_before = clock.reserve
    started = time.time()
    record = state["look"] = {"at_s": round(run.seconds(), 1), "left_for_copper_s": round(left, 1), "items": len(router.laid),
                              "held_back_before_s": round(held_before, 1)}
    try:
        name = board.path.name
        side = Board.load(board.save(run.scratch("look_board") / name))    # written as it stands, read back as a COPY
        unused = set() if state.get("last") else _ways_out_unused(router, board, state)      # B-309: the ways out no net
        for item in [item for item in list(side.tracks) + list(side.vias) if item.uuid in unused]:      # has taken yet are
            side.remove(item)                                              # not on the copy the judge is shown
        if _locked(router):                                  # B-326 (D-099): nor are the stubs of the exits nobody has met
            from . import closure as closure_module          # yet - found on the fill the stage's board carries (a fill
            stubs = set(closure_module.unmet_stubs(router, side))      # of the look's own would be a second run of KiCad)
            for item in [item for item in list(side.tracks) + list(side.vias) if item.uuid in stubs]:
                side.remove(item)
            unused = unused | stubs
        mine = ({item.uuid for item in router.laid} | set(_locked(router))) - unused      # (B-307: ... and the areas' copper)
        tracks = [item for item in side.tracks if item.uuid in mine]
        vias = [item for item in side.vias if item.uuid in mine]
        teardrops_module.unflag(side, _twins(board, side, state.get("flagged") or ()), tracks, classes)
        teardrops_module.flag(side, tracks, vias, classes)                # HR-MFG-04, on the copy
        laid = side.save(run.scratch("look_laid") / name)
        kicad.copy_project_context(pristine.dir, laid.parent, pristine.name, pristine.name, with_schematic=False)
        target = run.scratch("look") / name
        deadline_module.within(state, "KiCad's fill of the board for the look", kicad.refill_zones, laid, target)      # (B-321: under the watch)
        declared = sorted({f"{zone.net} @ {layer}" for zone in board.copper_zones if (zone.name or "").startswith("pcbx region")
                           for layer in zone.layers})
        new_items = _new_items(router, board)
        if unused:                                           # (B-309: ... and are not declared to it)
            new_items = {**new_items, "tracks": [uuid for uuid in new_items["tracks"] if uuid not in unused],
                         "vias": [uuid for uuid in new_items["vias"] if uuid not in unused]}
        verdict = deadline_module.within(state, "the judgement of the look", run.judge, target, new_items=new_items,      # (B-321)
                                         moved_parts=moved_parts, classes=classes, currents=currents,
                                         declared_regions=declared, profile=profile, planes=state.get("planes"),
                                         work="gate_look")   # a folder of its own: the run's verdicts keep their files
        state["asked"] = state.get("asked", 0) + 1           # a judgement of the run: run.json counts it
    except Exception as error:                               # nothing of the run depends on the look
        record.update(failed=f"{type(error).__name__}: {str(error)[:200]}", seconds=round(time.time() - started, 1))
        record["said"] = f"a look at the board with the other nets, {record['at_s']:.0f} s into the run, could not be made"
        run.log(f"the look could not be made ({record['failed']}): the run goes on as it was, {clock.reserve:.0f} s are held "
                f"back for the end as before")
        return record
    seconds = time.time() - started
    ok = bool(verdict.get("ok"))
    if limit > 0:
        clock.reserve = max(clock.reserve, min(0.5 * limit, 30.0 + (3.0 if ok else LOOK_REFUSED) * seconds))
    counted = ((verdict.get("drc") or {}).get("after") or {}).get("unconnected")
    had = (((earlier.get("verdict") or {}).get("drc") or {}).get("after") or {}).get("unconnected")
    better = ok and counted is not None and had is not None and counted <= had
    record.update(judgement=state["asked"], ok=ok, rules=sorted({str(entry.get("rule")) for entry in verdict.get("breaks", [])}),
                  open=counted, open_at_checkpoint=had, seconds=round(seconds, 1), held_back_s=round(clock.reserve, 1),
                  checkpoint=better)
    head = f"the look (judgement {state['asked']} of the run, {max(left, 0.0):.0f} s left for copper, {len(router.laid)} items): "
    tail = (f"; one judgement of this board takes {seconds:.0f} s, {clock.reserve:.0f} s are held back for the end "
            f"({held_before:.0f} s before)")
    told = (f"{record['at_s']:.0f} s into the run the board with the other nets laid until then was judged once (the look, "
            f"judgement {state['asked']})")
    if better:
        state["checkpoint"] = {"target": target, "new_items": new_items, "declared": declared,
                               "results": {net: dict(result) for net, result in router.results.items()},
                               "judgement": state["asked"], "items": len(router.laid), "verdict": verdict, "look": True,
                               "when": f"at the look, {record['at_s']:.0f} s into the run",
                               "holds": "the critical nets and the other nets laid until the look"}
        if state.get("spokes_at_checkpoint"):                # (B-325's record is of the checkpoint this one replaces)
            state["spokes_at_checkpoint"]["replaced_by_the_look"] = True
        run.log(head + f"the judge accepts the board as it stands - {counted} connections open where the checkpoint of judgement "
                       f"{earlier.get('judgement')} has {had}: it is the checkpoint from now on" + tail)
        record["said"] = told + " and accepted: the checkpoint since then"
    elif ok:
        run.log(head + f"the judge accepts the board as it stands, but KiCad's count of its open connections ({counted}) is not "
                       f"known to be at most the checkpoint's ({had}): the checkpoint stays the board of judgement "
                       f"{earlier.get('judgement')}" + tail)
        record["said"] = told + " and accepted, with no fewer open connections than the checkpoint: that one stayed"
    else:
        said = "; ".join(f"{entry.get('rule')} ({entry.get('findings', '?')}): {str(entry.get('detail', ''))[:170]}"
                         for entry in verdict.get("breaks", [])[:5])
        run.log(head + f"the judge refuses the board as it stands ({said[:900]}) - nothing is taken off now, the checkpoint "
                       f"stays the board of judgement {earlier.get('judgement')}, and the end keeps room for the last "
                       f"judgement and two answers to it" + tail)
        record["said"] = told + f" and refused ({', '.join(record['rules']) or 'no rule named'}): more time was held back for the end"
    return record


def _parted_pours(filled: Board, worse: Sequence[str], now: Dict[str, int], opens_before: Dict[str, int], state: dict) -> List[str]:
    """B-330 (V2-POUR-REJOIN): the nets of `worse` whose pour the copper of this run parted - a zone of the net stands on
    the board and the net has MORE open connections on KiCad's fill than before any copper was laid - and that were not
    asked before in this run (state["rejoin_asked"]: ONE call a net. What a second call could join the first has
    joined; a piece whose join could not pay its count stays as it is; and every call that lays a via costs a fill of
    the board more before the judge is asked - foc_g431.route, 12-10: the second call of a run found two pieces it had
    just given up, 33 s for nothing).
    The switch is asked only where such a net is: without one, and with the switch off, [] - the mend is what it was."""
    zoned = {zone.net for zone in filled.copper_zones if zone.net}
    asked = state.get("rejoin_asked") or set()
    nets = [net for net in worse if net in zoned and now.get(net, 0) > opens_before.get(net, 0) and net not in asked]
    if not nets:
        return []
    from ..power import stitch as stitch_module
    return nets if stitch_module.rejoin_on() else []


def _rejoin_pours(run: Run, mender: Router, nets: Sequence[str], state: dict) -> dict:
    """B-330: pcbx.power.stitch.rejoin on the mend's router (it stands on the board KiCad filled last), out of the
    mend's own time, every piece said in the log - joined by a via, joined and taken back (the count of its layer
    change found no place), or why not. A net is asked ONCE in a run (state["rejoin_asked"]). A helper that fails is
    said and costs the mend nothing: its tracks are asked as before.
    -> the result of `rejoin` ({"rows", "uuids", "added", "joined", "stitched", "seconds"})."""
    from ..power import stitch as stitch_module
    state.setdefault("rejoin_asked", set()).update(nets)
    left = state["clock"].left_for_mending()
    try:
        done = stitch_module.rejoin(mender, nets, deadline=None if left >= 1e8 else time.perf_counter() + max(left, 0.0))
    except Exception as error:                               # the judge's graph, the exact check: another module
        run.log(f"mend: the parted pours of {', '.join(list(nets)[:6])} could not be joined by vias "
                f"({type(error).__name__}: {str(error)[:160]}; V2-POUR-REJOIN)")
        ripup_module.refresh(mender)
        return {"rows": [], "uuids": set(), "added": 0, "joined": {}, "stitched": None, "seconds": 0.0}
    for net in nets:
        rows = [row for row in done["rows"] if row["net"] == net]
        got = [row for row in rows if row["at"]]
        back = [row for row in rows if row.get("taken_back")]
        stitched = [row for row in (done["stitched"] or {}).get("rows") or [] if row["net"] == net]
        left_out = [row for row in rows if not row["at"]]
        run.log(f"mend {net}: {len(rows)} piece(s) of its pour had no way to the rest of the net - {len(got)} joined again by a via in "
                f"the piece's own fill" + (" at " + ", ".join(f"({row['at'][0]:g}, {row['at'][1]:g})" for row in got[:6]) if got else "")
                + (f"; {sum(len(row['added']) for row in stitched)} via(s) more for the count of those layer changes" if stitched else "")
                + (f"; {len(back)} joined and taken back: the count of the layer change found no place" if back else "")
                + (f"; left: {'; '.join(('the piece of ' + (', '.join(row['pads'][:3]) or 'no pad') + ' - ' + row['said']) for row in left_out[:3])}"
                   if left_out else "") + " (V2-POUR-REJOIN)")
    return done


def _mend(run: Run, router: Router, target: Path, classes: dict, state: dict, number: int) -> Optional[dict]:
    """The per-net check after the fill (HR-OUT-02): a net that has more open connections on the board KiCad just
    filled than it had before any copper was laid - a pour was cut by new tracks - or that the router counted as
    joined, is joined by copper of its own: on a router built on that filled board, so that it sees what the pours
    really join now. With V2-L752 (B-354) also, ONCE in a run, a net that lost its copper for a finding of KiCad that names
    no copper and is no more open than on the input (state["clear_of"] / state["laid_again"]).
    With V2-POUR-REJOIN (B-330; asked only where a net with a pour has more open than before the run): the pieces of
    that pour the run's copper cut off are joined again by VIAS first (`_rejoin_pours`), also where the net's tracks
    were refused for its current - "rejoined" in what is returned and in run.json's `mended` row.
    -> {"board", "router", "nets", "items", "joined"} when copper was added, else None."""
    from .connectivity import Connectivity
    from . import power as power_module
    from .critical import kelvin_pads
    filled = Board.load(target)
    now = Connectivity(filled).by_net()
    opens_before = state["opens_before"]
    worse = sorted(net for net, count in now.items()
                   if net and (count > opens_before.get(net, 0) or not (router.results.get(net) or {"open": 1}).get("open")))
    # B-354 (V2-L752): a net whose copper went for a finding of KiCad that names NO copper (`_take_off` handed it over with
    # the places KiCad named: state["clear_of"], L-742) is as open as on the input and not counted as joined - the
    # choice above does not take it, and nobody lays it again. K-504, multichannel_mixer.route: 31 items of +12V,
    # /CH1/OUT and GND went for ONE starved thermal at 145 s of 1800, the board without them was accepted and the run
    # ended at 215 s with 6 connections open. Such a net is taken ONCE in a run and laid only clear of those places (the
    # guard below); what the judge says of that copper is the judge's - and where it refuses the board again, that
    # copper goes first (`_settle`, `_laid_again_off`). A net the rules below would not lay anyway - its open
    # connections all held back, refused for its current, its last mend joined nothing - is not such a net, nor is
    # any where the two judgements this may cost no longer fit (state["again_fits"]): the switch is not asked for it
    # and it keeps its one time
    again: List[str] = []
    handed = sorted(net for net, places in (state.get("clear_of") or {}).items()
                    if places and now.get(net) and net not in worse and net not in state.get("laid_again", ())
                    and net not in (state.get("refused_for_current") or ()) and net not in state.get("mend_gave_nothing", ())
                    and not _only_held(router, filled, net, now[net])) if state.get("again_fits") else []
    if handed:
        from .. import improve
        if improve.on("V2-L752"):
            again = handed
            state.setdefault("laid_again", set()).update(handed)
            worse = sorted(set(worse) | set(handed))
            run.log(f"mend: {', '.join(handed[:8])} lost copper for a finding of KiCad that names none and "
                    f"{'is' if len(handed) == 1 else 'are'} no more open than on the input - laid again once, clear of the "
                    f"places KiCad named (V2-L752)")
    worse = [net for net in worse if not _only_held(router, filled, net, now[net])]
    # B-330 (V2-POUR-REJOIN; asked only where a net that has a pour has more open connections than before the run): the
    # pieces of such a pour that the run's copper cut off are joined again by VIAS before any track is asked for - also
    # for a net whose tracks the judge refused for its current (below): a pour is joined to its net by vias
    parted = _parted_pours(filled, worse, now, opens_before, state)
    # (d) a net whose copper the judge refused for its current (HR-PWR-01) in this run is not laid the same way again:
    #     h743_fc, 2026-12-01 - /5V_BEC laid and refused three times, each time a judgement of 100 to 150 s
    refused = state.get("refused_for_current") or set()
    for net in [net for net in worse if net in refused]:
        run.log(f"mend {net}: {now[net]} open after KiCad's fill ({opens_before.get(net, 0)} before the run) - not laid again: "
                f"the judge refused its copper for its current (HR-PWR-01) in this run")
    worse = [net for net in worse if net not in refused]
    # B-303R: a net whose last mend joined NOTHING is not mended again in this run. K-501: the mend laid ground
    # and took it back three times in one settle before the judge was asked - esc_rev1 35 items each time, 0 of 13
    # joined in the second and third round, 110 s a round; foc_g431 -2, 0 and -1 of 8 to 10
    fruitless: Set[str] = state.setdefault("mend_gave_nothing", set())
    for net in [net for net in worse if net in fruitless]:
        run.log(f"mend {net}: {now[net]} open after KiCad's fill ({opens_before.get(net, 0)} before the run) - not laid "
                f"again: its last mend joined nothing")
    worse = [net for net in worse if net not in fruitless]
    if not worse and not parted:
        return None
    filled.seed_uuids(f"{run.options.get('seed') or 0}:mend {number}")
    mender = _router_on(run, filled, router, state["in_force"], classes, state["in_pad"])
    pours = power_module.Pours(mender)
    mender.guards = [pours]
    mender.release = lambda net, pad: power_module.release(mender, pours, net, pad)
    # B-341 (L-742): a net whose copper went for a finding of KiCad that names NO copper is laid again only clear of the
    # places KiCad named - `_take_off` handed them over (state["clear_of"]: empty without the switch). K-504,
    # pw_foc_drive.place: the same three items of 3V3 taken off and laid back three times, the same refusal each time;
    # automation.place: /f4/MOTORS/M1 off and back twice, judgements 5 and 6 on copper that had just been refused
    clear = {net: places for net, places in (state.get("clear_of") or {}).items() if net in worse and places}
    if clear:
        mender.guards = [pours, _ClearOf(clear, KICAD_REACH_MM)]
    kelvin = kelvin_pads(filled, classes, mender.rules_json)
    had = {item.uuid for item in mender.laid}
    joined = 0
    clock = state["clock"]
    rejoined = _rejoin_pours(run, mender, parted, state) if parted else None      # B-330: vias first
    if rejoined is not None:
        joined += sum(rejoined["joined"].values())
    for net in worse:
        if clock.left_for_mending() <= 0:
            break
        entry = mender.rules_json["nets"].get(net) or {}
        before = max(0, len(mender.groups(net)) - 1)
        if not before and rejoined is not None and rejoined["joined"].get(net):
            continue                                         # (B-330: the vias joined it whole - no track is asked, and the
        #                                                      net is not booked as one whose mend gave nothing)
        if entry.get("amps"):
            result = power_module.route_power_net(mender, pours, net, kelvin.get(net))
        else:
            result = mender.route_net(net)
        after = max(0, len(mender.groups(net)) - 1)
        joined += max(0, before - after)
        if after >= before:
            fruitless.add(net)                               # (read by the next round)
        else:
            fruitless.discard(net)
        run.log(f"mend {net}: {now[net]} open after KiCad's fill ({opens_before.get(net, 0)} before the run), "
                f"{before - after} of {before} joined by its own copper" + (f"; {result['reasons'][0][:140]}" if result.get("reasons") else ""))
        if net in clear:
            run.log(f"mend {net}: laid again only clear of the {len(clear[net])} place(s) KiCad named in the report of the refused "
                    f"board ({KICAD_REACH_MM:g} mm round each; L-742)")
    if clear:
        mender.guards = [pours]                              # the guard is the mend's own: a later step's copper is not its matter
    fresh = [item for item in mender.laid if item.uuid not in had]      # the judge-fit may also have laid a piece again, wider
    gone = had - {item.uuid for item in mender.laid}                    # ... or taken copper back
    if again:                                                # B-354: remembered until the judge has spoken (`_settle`)
        state["laid_again_now"] = sorted(item.uuid for item in fresh if item.net in again)
    if not fresh and not gone:
        return None
    for item in fresh:
        filled.set_locked(item, True)                        # what repairs a pour is not taken up again by a later step
    if rejoined is not None and rejoined["rows"]:            # B-330: said in run.json where a pour was asked (`mended`)
        return {"board": filled, "router": mender, "nets": sorted(set(worse) | set(parted)), "items": len(fresh), "joined": joined,
                "rejoined": {"rows": rejoined["rows"], "vias": rejoined["added"], "joined": dict(rejoined["joined"]),
                             "stitched": (rejoined["stitched"] or {}).get("added", 0), "seconds": rejoined["seconds"]}}
    return {"board": filled, "router": mender, "nets": worse, "items": len(fresh), "joined": joined}


def _only_held(router: Router, board: Board, net: str, open_now: int) -> bool:
    """Is every open connection of the net one the router holds back on purpose (Kelvin sense pads)?"""
    held = router.held.get(net) or {}
    return bool(held) and open_now <= len(held)


_pieces_of = ripup_module.pieces_of       # the piece of laid copper from pad to pad (pcbx.route.ripup)


def _with_what_dangles(router: Router, board: Board, blamed: Set[str], counted: dict) -> Set[str]:
    """What goes with the copper a break NAMES (B-303R): the named items and only what is then left with an end on
    nothing (pcbx.route.ripup.branches_of) - not the whole piece from pad to pad (`_pieces_of`): a supply tree with
    T-junctions is ONE piece, and K-501's esc_rev1 lost 170 items of 11 nets at its first judgement where the judge
    named 49. `counted` gets the numbers of branches_of. Nothing named: nothing goes. -> uuids"""
    if blamed:
        return ripup_module.branches_of(router, board, blamed, counted)
    return _pieces_of(router, board, blamed)


def _laid_again_off(run: Run, router: Router, board: Board, uuids: Sequence[str], said: str) -> dict:
    """B-354 (V2-L752): the copper the mend laid again once - for a net that had gone for a finding of KiCad that names no
    copper - stands in a board the judge refuses. It goes again before anybody is blamed: what is left is the board
    that was to be judged without it. -> {"items": n, "nets": [...], "by": words for the record}"""
    by_uuid = {item.uuid: item for item in router.laid}
    nets: Set[str] = set()
    count = 0
    for uuid in sorted(uuids):                               # one order in every process
        item = by_uuid.get(uuid)
        if item is not None:
            nets.add(item.net)
            board.remove(item)
            count += 1
    if not count:
        return {"items": 0, "nets": [], "by": ""}
    ripup_module.refresh(router)
    for net in sorted(nets):
        open_now = max(0, len(router.groups(net)) - 1)
        earlier = router.results.get(net) or {}
        router.results[net] = {"net": net, "connections": earlier.get("connections", open_now), "routed": 0, "open": open_now,
                               "tries": earlier.get("tries", 1), "items": [],
                               "reasons": [f"{recovery_module.TAKEN_OFF}: laid again once clear of the places KiCad named, and "
                                           f"the judge refused the board again ({said})"]}
    run.log(f"refused by the judge ({said[:300]}): {count} items of {len(nets)} nets that the mend had laid again once "
            f"({', '.join(sorted(nets)[:8])}; V2-L752) taken off again, before anybody else is blamed")
    for net in sorted(nets):
        run.deviation("route", net, "other", item="laid again once by the mend",
                      reason=f"laid again clear of the places KiCad named, refused by the judge again, taken off ({said[:200]})",
                      recovery_step="leave_open_and_log")
    return {"items": count, "nets": sorted(nets), "by": "what the mend had laid again once (V2-L752)"}


def _take_off(run: Run, router: Router, board: Board, pristine: Project, laid: Path, before: Optional[dict], plan: dict,
              verdict: dict, new_items: dict, last: bool, until: Optional[float] = None, fall_back: bool = False,
              reaches: Optional[Dict[tuple, float]] = None, state: Optional[dict] = None) -> dict:
    """Take the copper off that a refusal names. -> {"items": n, "nets": [...], "by": how the copper was found}
    `until` (a time.time() value): when the adoption gate has to be done with naming copper.
    `state` (the settle's; B-341, read only with the switch L-742 on): where copper was brought along (state["brought"]:
    the blocks of a placement) the adoption gate is asked against the board WITHOUT this run's copper (`_named_by_kicad`
    with `brought`), and what goes for a finding of KiCad that names no copper - the gate's piece or the nearest copper -
    is handed to the mend with the places KiCad named: "clear_of": {net: [(x, y, layer)]} in what is returned.

    A break of pcbx.checker.gate says itself what its findings blame: `uuids` (copper of this run), `nets`, `parts`.
      * copper it names goes with its PIECE (`_pieces_of`: from pad to pad) - not with its whole net;
      * the takers of a ground plane the run promised and lost (HR-SI-01, N-023g): as many pieces as give back what the
        plane lacks, the largest first (`_takers_to_free`) - not every track and via on the layer;
      * a break of a rule that KiCad's report or the fill explains and that names no copper (an open net - HR-OUT-02 -
        names the victim, not what cut its pour) is handed to the adoption gate BUILDER-B wrote for what a router
        brings back (`_named_by_kicad`: the connected piece of each culprit);
      * nets it names without copper lose the copper this run laid on them; a break that names nothing is read as
        text (`items`, in an earlier gate `all`, else `detail`): the nets, then the nets of the parts, it mentions;
      * `last`: everything this run laid (asked for when there is no earlier accepted board to fall back to);
      * a neck of an input pour that is narrower now and for which the judge names no copper (K-219: `nets` hold
        the squeezed net then): never that net - the copper of other nets near the neck (`_cutters`; `reaches`
        remembers how far it looked for each neck), and nobody where there is none;
      * no copper can be blamed at all: with `fall_back` (a board the judge accepted earlier in this run exists - the
        checkpoint) NOTHING is taken off and the refusal stands - the caller falls back to that board, which has the
        critical nets; without one, everything this run laid goes."""
    breaks = verdict.get("breaks", [])
    said = "; ".join(f"{entry['rule']}: {str(entry.get('detail', ''))[:160]}" for entry in breaks[:3])
    by_uuid = {item.uuid: item for item in router.laid}
    nets = {item.net for item in router.laid}
    if getattr(router, "closure", None):                       # B-307: copper of a proven area the judge names STAYS (it is
        from . import closure as closure_module                # in no `laid`): said under closure.blamed, and the refusal is
        closure_module.blamed(router, breaks)                  # read as one that names no copper of the stage
    doomed: Set[str] = set()
    ways: List[str] = []
    for_current: Set[str] = set()                              # nets whose OWN copper was too small for its current
    clear_of: Dict[str, list] = {}                             # B-341: nets that go to the mend with the places KiCad named
    unexplained = False                                        # ... and whether that path of B-341 is walked at all (L-742)
    if state is not None:
        from .. import improve
        unexplained = bool(improve.on("L-742"))
    if not last:
        blamed: Set[str] = set()
        named: Set[str] = set()
        named_parts: Set[str] = set()
        texts: List[str] = []
        for_the_report: List[dict] = []
        for entry in breaks:
            copper = {uuid for uuid in entry.get("uuids") or [] if uuid in by_uuid}
            told = {str(net) for net in entry.get("nets") or []} & nets
            if entry["rule"] == "HR-PWR-01":
                # K-219 (N-025): a finding about a zone of the INPUT names the copper of OTHER nets that squeezed its
                # neck - or, where the pour was parted farther away, no copper at all and the squeezed net in `nets`.
                # That net is never taken off for it (h743_fc, 2026-12-02: 251 items of /GND went, and then everything
                # else); the copper of other nets near the neck is (`_cutters`); where there is none nobody is blamed
                own = _refused_for_their_current(entry, nets)
                for_current |= own                              # (d): these are not laid the same way again
                told &= own
                if not copper:
                    copper = _cutters(router, entry, reaches if reaches is not None else {})
                    if copper:
                        ways.append("the copper of other nets near a neck the judge names no copper for")
                if not copper and not told:
                    continue
            if copper and entry["rule"] == "HR-SI-01":
                # a ground plane the run promised and took below 80 %: the judge names every taker - as much goes as
                # the plane lacks, the largest pieces first, not the whole pour side (D-194, task B-317)
                fewer = _takers_to_free(router, board, before, verdict, entry, copper)
                if fewer is not None and len(fewer) < len(copper):
                    ways.append(f"{len(fewer)} of the {len(copper)} takers of a ground plane the run promised: as much as the plane lacks")
                    copper = fewer
            if copper:
                blamed |= copper
            elif entry["rule"] in DRC_RULES:
                for_the_report.append(entry)
            elif told:
                named |= told
            else:
                named_parts |= {str(ref) for ref in entry.get("parts") or []}
                texts.append(str(entry.get("detail", "")) + " ; "
                             + " ; ".join(str(item) for item in entry.get("items") or entry.get("all") or []))
        if blamed:
            counted: dict = {}
            doomed |= _with_what_dangles(router, board, blamed, counted)
            ways.append("the pieces of the copper the judge names" if not counted else
                        f"the copper the judge names ({counted['named']} items) and what then dangles ({counted['dangling']}; "
                        f"their pieces from pad to pad: {counted['piece']})")
        if for_the_report:
            # (B-326: where the judged board is the stage's LESS THE STUBS of unmet exits, the board as it came has copper
            #  the judged one has not - the gate would end `locked copper: n missing` as it does once block copper is gone:
            #  its "before" is the judged board without the copper of the run, as for a board with zones of the run)
            found = _named_by_kicad(run, pristine, laid, before, plan, new_items, router.rules_json, until,
                                    brought=(unexplained and bool(state.get("brought")))
                                    or bool(state is not None and state.get("judged_less")))
            beside = set() if found else _beside_kicads_findings(router, before, verdict)
            if found:
                doomed |= found
                ways.append("the piece KiCad's report names")
            elif beside:
                # a finding of KiCad that is new and that nobody could explain (a pad whose thermal relief KiCad calls
                # incomplete where no spoke was lost: the pour beside it was cut by a track 1.5 mm away - esc_rev1,
                # 2026-12-01): the piece of this run's copper nearest to the place KiCad names
                doomed |= _pieces_of(router, board, beside)
                ways.append("the copper nearest to the place KiCad names")
            else:                                            # the adoption gate could not help: the nets these breaks name
                named |= {str(net) for entry in for_the_report for net in entry.get("nets") or []} & nets
                texts += [str(entry.get("detail", "")) for entry in for_the_report if not entry.get("nets")]
            if unexplained and (found or beside):
                # B-341 (2): this copper goes for a finding that names none - the router knows no reason to lay it another
                # way, and the mend laid the same again (K-504: 3V3 three times on pw_foc_drive.place). The places KiCad
                # named go with its nets to the mend, which lays them again only clear of those places
                handed = (set(found) if found else _pieces_of(router, board, beside)) & set(by_uuid)
                places = _places_kicad_names(before, verdict)
                for net in sorted({by_uuid[uuid].net for uuid in handed} if places else ()):
                    clear_of[net] = list(places)
        text = " | ".join(texts)
        if text:
            named |= {net for net in nets if any(re.search(rf"(?<!{_NAME_CHARS}){re.escape(form)}(?!{_NAME_CHARS})", text)
                                                 for form in {net, net.replace("{slash}", "/")})}    # KiCad's own texts unescape the name
        if named:
            doomed |= {item.uuid for item in router.laid if item.net in named}
            ways.append("the nets the judge names")
        if not doomed and (named_parts or text):             # a part is named (a shunt's sense pair, a crystal): its nets
            parts = {fp.ref: {pad.net for pad in fp.pads if pad.net} for fp in board.footprints
                     if fp.ref and (fp.ref in named_parts or re.search(rf"(?<![\w.]){re.escape(fp.ref)}(?![\w.])", text))}
            ground = {net for net, record in router.rules_json["nets"].items() if record.get("class") == "gnd"}
            named = {net for found in parts.values() for net in found} & nets - ground
            doomed |= {item.uuid for item in router.laid if item.net in named}
            ways.append(f"the nets of the parts the judge names ({', '.join(sorted(parts)[:6])})")
    if not doomed and fall_back and not last:
        # multichannel_mixer, 2026-12-01: one starved pad that no copper explained took all 488 items of the run off,
        # the 124 of the accepted checkpoint among them - the board the judge accepted before is the better answer
        run.log(f"refused by the judge ({said[:300]}): no copper of this run can be blamed - nothing more is taken off, the "
                f"board the judge accepted before is the result")
        return {"items": 0, "nets": [], "by": "nothing could be blamed: the accepted board from before stands", "for_current": []}
    if not doomed:
        doomed, ways = set(by_uuid), ["everything the run laid (no copper could be blamed)" if not last else
                                      "everything the run laid (the last judgement that fits, and no accepted board to fall back to)"]
    how = " + ".join(ways)
    nets: Set[str] = set()
    for uuid in sorted(doomed):                              # one order in every process (sets of strings have none)
        item = by_uuid.get(uuid)
        if item is not None:
            nets.add(item.net)
            board.remove(item)
    ripup_module.refresh(router)
    for net in sorted(nets):
        open_now = max(0, len(router.groups(net)) - 1)
        earlier = router.results.get(net) or {}
        router.results[net] = {"net": net, "connections": earlier.get("connections", open_now), "routed": 0, "open": open_now,
                               "tries": earlier.get("tries", 1), "items": [],
                               "reasons": [f"{recovery_module.TAKEN_OFF}: the judge refused the board with this copper ({said})"]}
    run.log(f"refused by the judge ({said[:300]}): {len(doomed)} items of {len(nets)} nets taken off again - {how}")
    clear_of = {net: places for net, places in clear_of.items() if net in nets}
    if clear_of:
        run.log(f"{len(clear_of)} of these nets went for a finding of KiCad that names no copper ({', '.join(sorted(clear_of)[:8])}): "
                f"the mend lays them again only clear of the {max(len(places) for places in clear_of.values())} place(s) KiCad "
                f"named in that report (L-742)")
    for net in sorted(nets):
        run.deviation("route", net, "other", item=f"{sum(1 for uuid in doomed if uuid in by_uuid and by_uuid[uuid].net == net)} items",
                      reason=f"laid, refused by the judge, taken off again ({said[:200]})", recovery_step="leave_open_and_log")
    return {"items": len(doomed), "nets": sorted(nets), "by": how, "for_current": sorted(for_current & nets), "clear_of": clear_of}


PLANE_MARGIN = 0.002            # ASSUMED: a lost plane is brought back to its minimum share plus this (0.2 points): what KiCad's
#                                 fill gives back is an estimate, calibrated on what the judge measured, not KiCad's own fill
_UNREFERENCED = re.compile(r"^(?P<net>.+) (?P<length>[\d.]+) mm on (?P<layer>[\w.]+)(?P<lost> \(the plane beside it is no ground plane in the result\))?")


def _takers_to_free(router: Router, board: Board, before: Optional[dict], verdict: dict, entry: dict, copper: Set[str],
                    only: Optional[Set[str]] = None) -> Optional[Set[str]]:
    """HR-SI-01 for a ground plane the run PROMISED and took below 80 % (ACCEPTANCE_NOTES N-023g; D-194, task B-317).
    The judge names every track and via of other nets of the run that takes ground of the plane - the whole pour side
    of a two-layer board (public_rp2040_minimal with an external router: 99 items), every via through an inner plane.
    To have the plane back it is enough to take off as much as it LACKS. `ground_planes` of the verdict says what the
    layer measures on the result and on the input and what it needs (`measured`, `minimum`); so:
      * what a taker takes is its copper grown by the clearance the fill keeps from it, as far as it lies in the ground
        of the layer on the judge's fill of the INPUT (`before`; without one: its whole grown shape);
      * the area all the named copper covers together, against the ground the judge says the layer lost, gives the scale
        of this estimate (slivers below the zone's minimum width and cut-off islands are lost on top of the shapes);
      * pieces - from pad to pad, `_pieces_of` - go one by one until the layer is back at its minimum plus PLANE_MARGIN by
        that estimate: copper that is not locked first, then the piece that covers most, of equals the one laid last.
    The next judgement measures what KiCad's fill really gave back and names what is left if it was not enough.
    A finding WITHOUT the remark that the plane was lost blames a fast net's own tracks on a layer that never had a
    plane beside it: those go in full, as before.
    `only`: the uuids that may be chosen (the adoption gate of an external router asks about the router's copper,
    `_engine_question`): a piece without one of them stays where it is and counts as standing.
    -> the uuids to take off for this break, or None when the verdict does not say what the planes measure or the
    choice would be everything (then everything the break names goes, as before)."""
    from shapely.ops import unary_union
    said = verdict.get("ground_planes") or {}
    lost = [layer for layer in said.get("lost") or [] if layer in board.copper_layers]
    measured = said.get("measured") or {}
    if not lost or any((measured.get(layer) or {}).get("input") is None or (measured.get(layer) or {}).get("result") is None
                       for layer in lost):
        return None
    minimum = float(said.get("minimum") or planes_module.PLANE_AREA_SHARE)
    by_uuid = {item.uuid: item for item in router.laid}
    order = {item.uuid: number for number, item in enumerate(router.laid)}
    plain = set()                                           # (net, layer) of the findings that blame the fast net itself
    for text in entry.get("items") or []:
        found = _UNREFERENCED.match(str(text))
        if found and not found.group("lost"):
            plain.add((found.group("net"), found.group("layer")))
    own = {uuid for uuid in copper if type(by_uuid[uuid]).__name__ == "Track"
           and ((by_uuid[uuid].net, by_uuid[uuid].layer) in plain
                or (by_uuid[uuid].net.replace("{slash}", "/"), by_uuid[uuid].layer) in plain)}
    if not copper - own:
        return None
    ground_nets = {net for net, record in router.rules_json["nets"].items() if record.get("class") == "gnd"}
    filled = None
    if before is not None and Path(str(before.get("filled_board") or "")).is_file():
        filled = Board.load(before["filled_board"])         # the ground as it was before any copper of this run
    clearances: Dict[str, float] = {}
    shapes: Dict[str, Dict[str, object]] = {}               # layer -> {uuid: what the item takes of the layer's ground}
    fillable: Dict[str, float] = {}
    for layer in lost:
        fillable[layer] = planes_module.fillable_area(board, layer)
        zones = [zone for zone in (filled or board).copper_zones if zone.net in ground_nets and layer in zone.layers]
        keeps = max([float(zone.clearance or 0.0) for zone in zones] or [0.0])
        ground = None
        if filled is not None:
            fills = [zone.fill(layer) for zone in zones]
            fills = [fill for fill in fills if fill is not None and not fill.is_empty]
            ground = unary_union(fills) if fills else None
        shapes[layer] = {}
        for uuid in sorted(copper):
            item = by_uuid[uuid]
            if layer not in item.layers or item.net in ground_nets:
                continue
            if item.net not in clearances:
                clearances[item.net] = float(router.parameters(item.net)["clearance"])
            grown = item.shape.buffer(max(keeps, clearances[item.net]))
            if filled is not None:
                grown = grown.intersection(ground) if ground is not None else None
            if grown is not None and not grown.is_empty:
                shapes[layer][uuid] = grown
        if fillable[layer] <= 0.0 or not shapes[layer]:
            return None
    pieces: List[dict] = []
    seen: Set[str] = set()
    for uuid in sorted(copper - own):
        if uuid in seen:
            continue
        members = (_pieces_of(router, board, {uuid}) or {uuid}) & copper
        seen |= members
        if only is not None and not members & only:
            continue                                        # not copper that was asked about: it stands
        pieces.append({"uuids": members, "locked": any(getattr(by_uuid[member], "locked", False) for member in members),
                       "laid": max(order[member] for member in members),
                       "covers": {layer: sum(shapes[layer][member].area for member in members if member in shapes[layer])
                                  for layer in lost}})
    standing = set(copper) - own                            # what is still on the board in this estimate
    scale: Dict[str, float] = {}
    for layer in lost:
        covered = unary_union(list(shapes[layer].values())).area
        took = (float(measured[layer]["input"]) - float(measured[layer]["result"])) * fillable[layer]
        scale[layer] = min(3.0, max(0.5, took / covered)) if covered > 0.0 else 1.0

    def share(layer: str) -> float:
        left = [shapes[layer][uuid] for uuid in standing if uuid in shapes[layer]]
        covered = unary_union(left).area if left else 0.0
        return float(measured[layer]["input"]) - scale[layer] * covered / fillable[layer]

    chosen: Set[str] = set()
    while True:
        short = {layer: minimum + PLANE_MARGIN - share(layer) for layer in lost}
        layer = max(short, key=lambda name: short[name])
        if short[layer] <= 0.0:
            break
        useful = [piece for piece in pieces if piece["covers"][layer] > 0.0]
        if not useful:
            return None                                     # nothing that is left gives ground back there: all of it goes
        best = max(useful, key=lambda piece: (not piece["locked"], round(piece["covers"][layer], 2), piece["laid"]))
        pieces.remove(best)
        chosen |= best["uuids"]
        standing -= best["uuids"]
    if not chosen or not pieces:
        return None                                         # every piece would go: nothing is spared, as before
    return own | chosen


CUT_REACH_MM = 5.0              # ASSUMED: how far from a squeezed neck the copper that parted its pour is looked for at first
_NECK_PLACE = re.compile(r" on (?P<layer>[\w.]+) at \((?P<x>-?[\d.]+), (?P<y>-?[\d.]+)\): ")


def _refused_for_their_current(entry: dict, nets: Set[str]) -> Set[str]:
    """The nets among `nets` that an HR-PWR-01 break names for copper of their OWN - a track piece too narrow for the
    current the judge reads for it, a layer change with too few vias, a neck of a zone this run drew. The texts of the
    judge begin with the net they are about ('<net> on F.Cu at (x, y): 0.800 mm for 3 A (mesh), needs 0.930 mm'); a
    finding about a zone of the input ('<net> neck in the fill towards pad ... (zone of the input, ...: narrower now;
    squeezed by track of <other> ...)') is about that zone, and the copper it names squeezed it."""
    found: Set[str] = set()
    for text in entry.get("items") or []:
        text = str(text)
        if "(zone of the input" in text:
            continue
        named = [net for net in nets if text.startswith(net + " ")]
        if named:
            found.add(max(named, key=len))                  # '/5V' and '/5V_BEC' both begin '/5V_BEC on ...': the longer is meant
    return found


def _cutters(router: Router, entry: dict, reaches: Dict[tuple, float]) -> Set[str]:
    """For the findings of an HR-PWR-01 break about a zone of the INPUT whose neck is narrower now and for which the
    judge names NO copper ('...; no copper of another net of this run lies within R mm of it on <layer>'): the pour
    was parted somewhere else, and this neck is its widest way to the pad now (h743_fc, 2026-12-02: the F.Cu pour of
    /GND in nine pieces after the critical nets, the neck towards pad D103.1 0.369 mm where the input had 0.659 mm,
    the copper that did it 3 to 7 mm away). -> the copper of OTHER nets this run laid on the neck's layer (a via on
    any) within reach of the neck's place: CUT_REACH_MM at first, twice as far each time the same neck is named
    again - `reaches`: {(the neck as the judge names it, layer): mm}, kept by the caller from one judgement to the
    next. Never copper of the squeezed net: it did not part its own pour."""
    import shapely
    names = sorted((net for net in router.board.net_pads() if net), key=len, reverse=True)
    found: Set[str] = set()
    for text in entry.get("items") or []:
        text = str(text)
        if "(zone of the input" not in text or "no copper of another net" not in text:
            continue
        place = _NECK_PLACE.search(text)
        if place is None:
            continue
        what, layer = text[:place.start()], place.group("layer")
        squeezed = next((net for net in names if what.startswith(net + " ")), None)
        spot = shapely.Point(float(place.group("x")), float(place.group("y")))
        key = (what, layer)
        reach = reaches[key] = 2.0 * reaches[key] if key in reaches else CUT_REACH_MM
        for item in router.laid:
            if item.net == squeezed:
                continue
            if type(item).__name__ == "Track":
                if item.layer != layer:
                    continue
                distance = shapely.LineString([item.start, item.end]).distance(spot) - item.width / 2.0
            else:
                distance = shapely.Point(item.x, item.y).distance(spot) - item.size / 2.0
            if distance <= reach:
                found.add(item.uuid)
    return found


def _named_by_kicad(run: Run, pristine: Project, laid: Path, before: Optional[dict], plan: dict, new_items: dict,
                    rules: Optional[dict] = None, until: Optional[float] = None, brought: bool = False) -> Set[str]:
    """The new copper behind breaks that KiCad's report and fill explain item by item - found by the adoption gate
    BUILDER-B wrote for what a router brings back (pcbx.route.backends._adopt.salvage: the connected piece of each
    culprit, from pad to pad). -> the uuids it took off its copy; an empty set when it could not help.

    The gate is asked for that and nothing else:
      * `rules` (rules.json of this run) are the widths it judges the necks of the supply regions by - the ones the
        router laid its vias by (without them it derives its own, or holds the regions to the rule as it was written
        before the owner's decision and takes every via in a region off);
      * its manufacturing limits are NOT asked (check_manufacturing=False): they are the defaults of the knowledge
        base, while the limits of this board are the owner's (`manufacturing:` of <stem>.pcbx.yaml - the H743 allows a
        via in a pad) and the judge of the stage has them: h743_fc, 2026-12-01 - 362 items of 28 nets went for "81 new
        vias with the hole in an SMD pad" that the judge had accepted;
      * `until`: it keeps to the time the stage has left for it;
      * `brought` (B-341, True only with the switch L-742 and where copper was brought along - the blocks of a placement):
        its "before" is the laid board without the copper of the run, as when the run made zones. The board as it came
        holds the blocks' LOCKED copper: once a take-off has removed one item of it the gate ends "locked copper: n
        missing", not salvageable, after its first check, and the copper it named stays - K-504: asked at 16
        judgements, it named copper and took none at 6, all of them on automation.place and pw_foc_drive.place after
        block copper had gone; the take-off fell to the nearest copper there, of any net."""
    try:
        from .backends import _adopt
        items = {"tracks": list(new_items["tracks"]), "vias": list(new_items["vias"])}
        start = pristine.pcb_path
        if new_items.get("zones") or brought:
            # the gate compares the zones of the two boards: its "before" is this board without the copper of the run
            # (the supply regions the run created stay - they are judged by pcbx.checker.gate, not here)
            bare = Board.load(laid)
            wanted = set(items["tracks"]) | set(items["vias"])
            for item in [item for item in list(bare.tracks) + list(bare.vias) if item.uuid in wanted]:
                bare.remove(item)
            start = bare.save(run.scratch("adopt") / f"{laid.parent.name}_before" / laid.name)
            kicad.copy_project_context(pristine.dir, start.parent, pristine.name, pristine.name, with_schematic=False)
            before = None
        saved = _adopt.salvage(start, laid, items, None, plan, work=run.scratch("adopt") / laid.parent.name,
                               rounds=6, before=before, log=run.log, check_manufacturing=False, deadline=until,
                               rules=rules)
        kept = set(saved["new_items"]["tracks"]) | set(saved["new_items"]["vias"])
        return (set(items["tracks"]) | set(items["vias"])) - kept
    except Exception as error:                              # a helper of another module: the nets the judge names are next
        run.log(f"the adoption gate could not name the copper: {type(error).__name__}: {error}")
        return set()


KICAD_REACH_MM = 3.0            # ASSUMED: how far from the place of a finding of KiCad the copper that caused it is looked for


def _beside_kicads_findings(router: Router, before: Optional[dict], verdict: dict, reach: float = KICAD_REACH_MM) -> Set[str]:
    """For the errors of KiCad's report of the judged board that the report of the input does not have (the same type
    on the same items): the copper this run laid that lies nearest to the place of each - a pad, track or via KiCad
    names, not a zone (its place is a corner of its outline) - within `reach` mm, on the layer KiCad names when it
    names one. -> uuids (an empty set when a report is missing or nothing lies that near). The last resort for a
    finding nobody could explain; the copper goes with its piece (`_pieces_of`)."""
    import shapely

    def violations(path) -> List[dict]:
        try:
            data = json.loads(Path(str(path)).read_text(encoding="utf-8"))
        except (OSError, ValueError, TypeError):
            return []
        return [entry for entry in data.get("violations", []) if entry.get("severity") == "error" and not entry.get("excluded")]

    def key(entry: dict) -> tuple:
        return (entry.get("type"), tuple(sorted(str(item.get("uuid") or item.get("description")) for item in entry.get("items", []))))

    after = violations(verdict.get("after_report"))
    if not after:
        return set()
    known = {key(entry) for entry in violations((before or {}).get("report") or verdict.get("before_report"))}
    found: Set[str] = set()
    for entry in after:
        if key(entry) in known:
            continue
        named = re.search(r"layer ([\w.]+)", str(entry.get("description", "")))
        for item in entry.get("items", []):
            said = str(item.get("description", ""))
            position = item.get("pos") or {}
            if said.startswith("Zone") or "x" not in position or "y" not in position:
                continue
            layer = named.group(1) if named else (re.search(r" on ([\w.]+)", said) or [None, None])[1]
            spot = shapely.Point(float(position["x"]), float(position["y"]))
            best = (reach, None)
            for copper in router.laid:
                if type(copper).__name__ == "Track":
                    if layer and copper.layer != layer:
                        continue
                    distance = shapely.LineString([copper.start, copper.end]).distance(spot) - copper.width / 2.0
                else:
                    distance = shapely.Point(copper.x, copper.y).distance(spot) - copper.size / 2.0
                if distance < best[0]:
                    best = (distance, copper.uuid)
            if best[1] is not None:
                found.add(best[1])
    return found


def _places_kicad_names(before: Optional[dict], verdict: dict) -> List[tuple]:
    """B-341 (L-742): the places of the errors KiCad's report of the judged board has and the report of the input has
    not (the same type on the same items) - of every pad, track or via such an error names, not of a zone (its place is
    a corner of its outline) - each with the layer KiCad names for it, or None where it names none. Read as
    `_beside_kicads_findings` reads them. -> [(x, y, layer)], each once, in one order; [] when a report is missing."""
    def violations(path) -> List[dict]:
        try:
            data = json.loads(Path(str(path)).read_text(encoding="utf-8"))
        except (OSError, ValueError, TypeError):
            return []
        return [entry for entry in data.get("violations", []) if entry.get("severity") == "error" and not entry.get("excluded")]

    def key(entry: dict) -> tuple:
        return (entry.get("type"), tuple(sorted(str(item.get("uuid") or item.get("description")) for item in entry.get("items", []))))

    after = violations(verdict.get("after_report"))
    if not after:
        return []
    known = {key(entry) for entry in violations((before or {}).get("report") or verdict.get("before_report"))}
    places: Set[tuple] = set()
    for entry in after:
        if key(entry) in known:
            continue
        named = re.search(r"layer ([\w.]+)", str(entry.get("description", "")))
        for item in entry.get("items", []):
            said = str(item.get("description", ""))
            position = item.get("pos") or {}
            if said.startswith("Zone") or "x" not in position or "y" not in position:
                continue
            layer = named.group(1) if named else (re.search(r" on ([\w.]+)", said) or [None, None])[1]
            places.add((round(float(position["x"]), 4), round(float(position["y"]), 4), layer))
    return sorted(places, key=repr)


class _ClearOf:
    """B-341 (L-742): a guard for the router of the mend (`Router.guards`: problems(net, candidates) -> [problem, ...]).
    A net whose copper went for a finding of KiCad that names no copper is laid again only CLEAR OF THE PLACES KiCad
    named: a track of it on the layer of a place (on any layer where KiCad named none), or a via of it, that comes
    nearer to the place than `reach` - from the copper's edge, as `_beside_kicads_findings` measures - is a problem AT
    THAT PLACE. `Router.connect` closes the cells round a problem for this net and searches again; where no way is
    left the connection stays open, and the judge is asked about the board without it.
    `places`: {net: [(x, y, layer or None)]} - nets that are not in it are not asked about."""

    def __init__(self, places: Dict[str, Sequence[tuple]], reach: float = KICAD_REACH_MM):
        self.places = {net: [tuple(place) for place in spots] for net, spots in places.items()}
        self.reach = float(reach)

    def problems(self, net: str, candidates: Sequence[dict]) -> List[dict]:
        import shapely
        found: List[dict] = []
        for x, y, layer in self.places.get(net) or ():
            spot = shapely.Point(x, y)
            for index, candidate in enumerate(candidates):
                if candidate["kind"] == "track":
                    if layer and candidate["layer"] != layer:
                        continue
                    half = float(candidate["width"]) / 2.0
                    distance = shapely.LineString([candidate["start"], candidate["end"]]).distance(spot) - half
                else:                                            # a via stands on every layer
                    half = float(candidate["size"]) / 2.0
                    distance = shapely.Point(candidate["at"]).distance(spot) - half
                if distance < self.reach:
                    # `close`: so far round the place the cells are closed - a track whose centre line runs along the
                    # edge of that square keeps `reach` from the place with its own edge
                    found.append({"type": "kicad_place", "index": index, "at": (x, y),
                                  "layer": layer if candidate["kind"] == "track" else None,
                                  "value": round(max(distance, 0.0), 4), "limit": self.reach, "close": self.reach + half,
                                  "other": "a place KiCad named in the report of the refused board"})
                    break                                        # one problem a place: its cells are closed once
        return found


def _name_the_cuts(run: Run, router: Router, rows: List[dict], verdict: dict) -> None:
    """B-336: the open rows of the classes a nudge could answer (end_boxed_in, short_of_room) get their CUT - what hems
    the connection, where, on which layer, what a track needs there and what room there is (pcbx.route.recovery.cuts:
    row["cut"], the keys of the confined route's open rows). A reading: no copper, no board byte. run.json, only where
    a row of these classes is open: `open_cuts` [{net, end_a, end_b, class, hemmed_by, at, layer, needed_mm, room_mm}]
    and `open_cuts_read` {asked, named, left_out, no_cut: {why: n}, seconds}; the closure's `open` rows carry the same
    (pcbx.route.closure.said). The reading must not cost the result: a fault is said in the log and nothing is named.
    READ ONLY WHERE THE RESULT IS THE ROUTER'S BOARD - `verdict`: the judge's word on it. A board the judge refused to
    the end is not the result (that is the checkpoint, the board as it came, or - exit 3 - none at all): nothing is
    read, no key is written. And where ANOTHER board becomes the result after the stage has ended (`command`: a second
    router's; pcbx.route.deadline.AsItCame) the keys are taken out again (recovery.CUT_FACTS)."""
    if not verdict.get("ok"):
        return
    started = time.time()
    try:
        read = recovery_module.cuts(router, rows)
    except Exception as error:
        run.log(f"the cuts of the open rows could not be read: {type(error).__name__}: {str(error)[:200]} (B-336)")
        return
    if not read["asked"]:
        return
    named = [{"net": row["net"], "end_a": row["end_a"], "end_b": row["end_b"], "class": row["blocker_class"], **row["cut"]}
             for row in rows if row.get("cut")]
    read["seconds"] = round(time.time() - started, 2)
    run.fact(open_cuts=named, open_cuts_read=read)
    run.log(f"the cut of {read['named']} of {read['asked']} open connection(s) a nudge could answer is named "
            f"(run.json `open_cuts`; {read['left_out']} past the first {recovery_module.CUTS_MOST}, {read['seconds']:.1f} s; B-336)")


def _rows_kicad_names(run: Run, final: Board, classes: dict, nets: Sequence[str]) -> None:
    """Rows of open_nets.csv for nets that only KiCad's report lists as open (pcbx.route.connectivity counted them
    joined): a disagreement of the two counts is a fault of the tool, written down as one (HR-OUT-04)."""
    first, second = recovery_module.fixes("tool_fault")
    pads = final.net_pads()
    for net in nets:
        members = pads.get(net, [])
        ends = [pad.name for pad in members[:2]] + ["?", "?"]
        layers = [pad.copper_layers[0] if pad.copper_layers else "" for pad in members[:2]] + ["", ""]
        run.open_net(net, (classes.get("nets", {}).get(net) or {}).get("class", ""), 0.0, ends[0], ends[1], layers[0], layers[1],
                     "tool_fault", "KiCad's DRC lists this net as unconnected after its fill; the count of the copper "
                     "(pcbx.route.connectivity) found it joined", recovery_module._fix_text(first), first[1],
                     recovery_module._fix_text(second), second[1], tries=0)


# --------------------------------------------------------------------------------------------- report.md
def _promised_said(plan: dict) -> str:
    """One cell of report.md: the layers the plan relies on as ground planes and what of them every judgement of the
    run was asked with (D-194)."""
    held = plan.get("commitment") or {}
    if not held.get("relied"):
        return "none: the layer plan relies on no layer as a ground plane"
    shown = []
    for layer in held["relied"]:
        entry = held["evidence"][layer]
        shown.append(f"{layer} {'promised' if entry['promised'] else 'NOT promised'} ({entry['ground_fill'] * 100:.1f} % ground on the input)")
    return ("; ".join(shown) + " - a promised layer has to be a ground plane (80 %) on the result and frees no layer under a "
            f"crystal; an inner plane of a derived plan is promised from {held['margin'] * 100:.0f} % on (ASSUMED)")


def _report(run: Run, router: Router, critical: dict, general: dict, plan: dict, total: int, by_net: Dict[str, int],
            backend: str, settled: dict, losses: List[dict], clock: _Clock) -> None:
    kinds: Dict[str, int] = {}
    for kind, _net in critical["order"]:
        kinds[kind] = kinds.get(kind, 0) + 1
    open_now = sum(by_net.values())
    tracks = settled["new_items"]["tracks"]
    vias = settled["new_items"]["vias"]
    verdict = settled["verdict"]
    limit = run.options.get("time_limit")
    run.report.heading("Routing")
    run.report.table(("What", "Value"), [
        ("Connections", f"{total} needed, {open_now} open after KiCad's fill ({total - open_now} joined)"),
        ("Critical nets, laid first and locked", ", ".join(f"{count} {kind}" for kind, count in kinds.items()) or "none"),
        ("Copper laid", f"{len(tracks)} tracks, {len(vias)} vias; {critical['locked']} items of the critical nets locked"),
        ("Supply regions created", ", ".join(settled["declared"]) or "none"),
        ("Backend for the other nets", backend),
        ("Retry list", f"{len(general.get('tries', {}))} nets tried again, {len(general.get('closed', []))} closed, "
                       f"{general.get('necks', 0)} necks, {len(general.get('ripped', []))} rip-ups kept"),
        ("Thermal spokes guarded", str(router.spokes)),
        ("Teardrop flags set (HR-MFG-04)", str(settled["flags"])),
        ("Joined again after KiCad's fill", "nothing to mend" if not settled["mended"] else
         "; ".join(f"{entry['joined']} connections of {len(entry['nets'])} nets ({', '.join(entry['nets'][:4])}"
                   f"{' ...' if len(entry['nets']) > 4 else ''}) with {entry['items']} items" for entry in settled["mended"])),
        ("The judge", f"asked {settled['rounds']} time(s); " + (deadline_module.said(settled) if deadline_module.ended_on_it(settled, verdict) else      # B-321
                                                              "not asked - " + settled["not_judged"] if settled.get("not_judged") else
                                                              "accepted" if verdict.get("ok") else
                                                              f"REFUSED the board with all the copper: the result is the board it "
                                                              f"accepted at judgement {settled['checkpoint']['judgement']} ("
                                                              f"{settled['checkpoint'].get('when') or 'after the critical nets'}, "
                                                              f"{settled['checkpoint']['items']} items)"
                                                              if settled.get("fell_back") else
                                                              "REFUSED - the time limit left no room to mend the board: the input "
                                                              "is returned without the copper of this run" if settled.get("out_of_time")
                                                              else "REFUSED")
                      + (f"; {sum(entry['items'] for entry in settled['taken_off'])} items of "
                         f"{len({net for entry in settled['taken_off'] for net in entry['nets']})} nets taken off again" if settled["taken_off"] else "")),
        ("Time", "no limit" if not limit else f"limit {float(limit):g} s, {clock.reserve:.0f} s of it held back for the last fill and the judge"
                 + (f" - {settled['look']['said']}" if (settled.get("look") or {}).get("said") else "")),
        ("Search grid", f"{router.grid.step:g} mm, {router.grid.nx} x {router.grid.ny} cells on {len(router.layers)} layers"
                        + ("" if router.grid.step <= 0.05 + 1e-9 else
                           " (coarser than 0.05 mm: the board is large - memory bound of the fields)" if clock.memory_limit is not None else
                           " (coarser than 0.05 mm: the board is large and the time limit does not hold the passes of the search "
                           "the fine cell asks for - chosen by time alone, V2-NO-MEMORY-BOUND)")),
        ("Memory", f"at most {max(clock.memory_peak, working_set_mb(peak=True) or 0.0):.0f} MB held by the process "
                   + ("(measured only: there is no limit, V2-NO-MEMORY-BOUND)" if clock.memory_limit is None else
                      f"(limit for laying copper {clock.memory_limit:.0f} MB)"
                      + ("" if clock.memory_stopped_at is None else f" - STOPPED laying copper at {clock.memory_stopped_at:.0f} MB"))),
        ("Layer plan", plan["source"]),
        ("Ground planes promised to the judge", _promised_said(plan))])
    if (plan.get("commitment") or {}).get("notes"):
        run.report.bullets(list(plan["commitment"]["notes"]))
    if router.regions or losses:
        run.report.heading("Supply regions and planes of the inner layers (HR-SI-08)", level=3)
        regions = sorted(f"{zone.net} @ {layer}" for zone in router.regions for layer in zone.layers)
        if regions:
            run.report.text(f"Regions - no track of another net is laid in or beside the fill (the zone's own clearance); a via of "
                            f"another net only where it does not touch the fill, or where copper of the region as wide as its net's "
                            f"current needs plus the zone's minimum thickness lies all round its antipad (HR-SI-08 as refined, N-023): "
                            f"{', '.join(f'`{entry}`' for entry in regions[:24])}{' ...' if len(regions) > 24 else ''}.")
        if losses:
            run.report.text("Board-wide planes - through vias of other nets pass unless the antipad would join two gaps of the plane "
                            "(a row of vias may not cut it, N-023f); no track of another net is laid in the fill. The area each "
                            "plane lost to the antipads of new vias:")
            run.report.table(("Plane", "Filled before mm2", "Filled after mm2", "Lost mm2", "Pieces before", "Pieces after"),
                             [(row["plane"], f"{row['before_mm2']:.2f}", f"{row['after_mm2']:.2f}", f"{row['lost_mm2']:.2f}",
                               str(row["pieces_before"]), str(row["pieces_after"])) for row in losses])
        literal = (settled.get("zones_judged") or {}).get("literal_rule")
        if literal is not None:
            run.report.text("What the rule as it stood before the owner's refinement would have said of this board (reported, "
                            f"not judged - N-023e): `{json.dumps(literal, default=str)[:700]}`")
    first = settled.get("spokes_first")
    if first:                                               # B-362 (L-759): the spokes laid before any other copper of the run
        run.report.text(f"Starved thermal reliefs on {first['on']}, before any copper of this run: {first['starved']}. "
                        + (f"{len(first['spokes'])} of them got a manual spoke first - a track of its net from the pad to its "
                           f"pour, which KiCad counts as a spoke -, laid before the critical nets and judged with the board at "
                           f"every judgement ({first['seconds']:g} s; no judgement of their own)." if first["spokes"] else
                           "None of them got a manual spoke.")
                        + (" Without a spoke: " + "; ".join(first["without"][:6]) + "." if first.get("without") else ""))
        if first["spokes"]:
            run.report.table(("Pad", "Net", "Layer", "Spoke", "Width mm", "rules.json asks mm", "For"),
                             [(row["pad"], row["net"], row["layer"], row["how"], f"{row['width_mm']:g}",
                               f"{float(row.get('rules_mm') or 0.0):g}",
                               (f"{row['amps']:g} A, {row.get('read_as', 'a conductor of the net')}" if row.get("amps") is not None
                                else "no current in rules.json")) for row in first["spokes"]])
    left = settled.get("spokes_left")
    if left:                                                # L-722: the starved thermal reliefs the input brought
        before, after = left["errors_before"].get("starved_thermal", 0), left["errors_after"].get("starved_thermal", 0)
        run.report.text(f"Starved thermal reliefs the input brought, on the board the judge had accepted: {before}. "
                        + (f"{len(left['spokes'])} of them got a manual spoke - a track of its net from the pad to its pour, "
                           f"which KiCad counts as a spoke -, the board was judged once more ({left['seconds']:g} s with the "
                           f"spokes) and is the result: KiCad counts {after} now." if left["kept"] else
                           f"The board stands as it was accepted: {left['why']}.")
                        + (" Without a spoke: " + "; ".join(left["without"][:6]) + "."
                           if left.get("without") and left["spokes"] else ""))
        if left["spokes"]:
            run.report.table(("Pad", "Net", "Layer", "Spoke", "Width mm", "rules.json asks mm", "For", "Kept"),
                             [(row["pad"], row["net"], row["layer"], row["how"], f"{row['width_mm']:g}",
                               f"{float(row.get('rules_mm') or 0.0):g}",
                               (f"{row['amps']:g} A, {row.get('read_as', 'a conductor of the net')}" if row.get("amps") is not None
                                else "no current in rules.json"),
                               "yes" if left["kept"] else "no") for row in left["spokes"]])
    if settled["taken_off"]:
        run.report.text("Copper the judge refused and the run took off again (the nets are rows of `open_nets.csv`):")
        run.report.bullets([f"round {entry['round'] + 1}: {entry['items']} items of {len(entry['nets'])} nets ({', '.join(entry['nets'][:8])}"
                            f"{' ...' if len(entry['nets']) > 8 else ''}) - {', '.join(entry['rules'])}; found by {entry['by']}"
                            for entry in settled["taken_off"]])
    still = [(net, result) for net, result in sorted(router.results.items()) if result.get("open") and net in by_net]
    if still:
        run.report.text("Open after the retry list (each connection is a row of `open_nets.csv` with its blocker and two fixes):")
        run.report.bullets([f"`{net}`: {(result.get('reasons') or ['not reached'])[0][:160]}" for net, result in still[:40]])


# --------------------------------------------------------------------------------------------- from Python
def route(project_copy, classes: Optional[dict] = None, rules: Optional[dict] = None, options: Optional[dict] = None):
    """Route a project from Python (INTERFACES 3): the same path the command line takes. `project_copy` (a
    pcbx.project.Project or a path) is the input of the run - it is only read, the run works on its own copy in
    <out>/work; `classes` / `rules` are used as given when not None; options["out"] names the run folder.
    -> pcbx.run.RunResult (exit code 2 for an input that cannot be used: InputError is raised only before the run
    folder exists)."""
    from .. import cli
    options = dict(options or {})
    out = options.pop("out", None)
    if classes is not None:
        options["classes"] = classes
    if rules is not None:
        options["rules"] = rules
    path = Path(getattr(project_copy, "pcb_path", project_copy))
    return cli.run_command("route", path, out, options)


# B-303 (2026-12-07): the two names pcbx.area.place calls for a thermal relief it starved (A-113, BUILDER-A), under
# public names. The names with the underscore stay: nothing that calls them breaks.
spoke_by_pad = _spoke_by_pad
in_fixed_order = _in_fixed_order


STAGE_SAID = {"critical nets": "the critical nets", "other nets": "the other nets", "settle": "the last settling",
              "settle the critical nets": "the settling of the critical nets"}      # B-508: a stage of run.times, in a sentence


def _why_returned(run: Run, verdict: dict, state: dict) -> str:
    """B-508 (the owner's first hour, B-506: `pcbx route --time-limit 600` on his esc_rev1 printed `244 connections, 160
    open; exit 1` - his own board had come back with nothing laid, and only report.md said so): WHY the result of this
    run is the board as it came, in one sentence for the run's one line and its document (run.json `returned_why`,
    written only by a run that returns its input): the judge's refusal - or what kept the judge from being asked -,
    what was left of the time limit, and under a time limit the stage of the run that took most of it (`the critical
    nets alone took 444 s of 600`). `verdict`: the last settle's; said from what the run has measured, nothing guessed."""
    limit, left = run.options.get("time_limit"), run.time_left()
    first = (verdict.get("breaks") or [{}])[0]
    asked = int(state.get("asked") or 0)
    if first.get("rule") == "the time limit" and first.get("detail"):     # no board of this run was judged: the count of
        why = str(first["detail"])                                        # B-315 or the stage's deadline (B-321) says it whole
    elif not asked or not first:
        why = "the time limit ended before the judge was asked about a board with this run's copper"
    else:
        times = {1: "once", 2: "twice"}.get(asked, f"{asked} times")
        why = f"the judge refused the board with this run's copper {times} ({first.get('rule')}: {str(first.get('detail', ''))[:140]})"
        if left is not None:
            why += f" and {max(left, 0.0):.0f} s of the time limit were left - too little for one more judgement"
    stages = {name: float(seconds) for name, seconds in run.times.items() if name != "gate"}      # (the judge's own time lies
    if limit and stages:                                                                           # inside the settlings)
        name, seconds = max(stages.items(), key=lambda stage: stage[1])
        why += f"; {STAGE_SAID.get(name, f'the stage `{name}`')} alone took {seconds:.0f} s of {float(limit):.0f}"
    return why
