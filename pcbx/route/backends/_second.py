"""
pcbx.route.backends._second - a second router's whole run beside the own router's, and which of the two boards is
the result (BUILDER-B, task B-352; a helper of the route stage, not a backend; behind the switch L-702 of
pcbx.improve, the one of B-318 and B-318R).

    kept = opinion(run, own_board, own_open, classes, currents, profile, planes, judgement_s=..., rows_for=...)

Called by the command `pcbx route` (pcbx.route.run.command) when the OWN router has ended: `lay` has returned - its
router and its fields are gone -, its board is settled, reported and named the candidate. What happens:

  1. Nothing at all on a board that has not exactly two copper layers - the switch is not even asked, so a run on
     any other board never names it. Then `improve.on("L-702")`; off: nothing.
  2. Nothing where the own board has no open connection and no via (there is nothing a second router could win),
     and nothing where the time the run has left does not hold a second run (`room`: at least MIN_SECOND_S, and at
     least half the seconds the own run has taken - a row that used most of its time on the own router, K-504's
     automation.route with 756 s left behind 2844, starts none): the own board stays.
  3. A SECOND RUN of the stage on the run's own INPUT, in a process of its own: `python -m pcbx route <input>
     --backend best --time-limit <what is left less what this run still needs>` into the scratch folder `second`
     of the run (a short name: the child's own scratch lies below it, and paths grow long). It is the run CHECKER-B measured in K-301 and the one of B-318R's rows: the critical nets by the
     engine, the other nets by the external routers in their order (`best`), their copper held to the engine's own
     judgement (L-702 is on in the child: it has this process's PCBX_TRY), the own retry list, the judge. The child
     ends itself at its limit; one that still runs GRACE_S later is ended with everything it started
     (`_common.run_program`, CASE-046). The child never asks for a second opinion itself: its backend is not `own`.
  4. The second board is KEPT only when ALL of this holds: the child published a board its own gate passed; that
     board has FEWER OPEN CONNECTIONS than the own board or, WITH AS MANY, FEWER VIAS (both counted here, the same
     way for both boards: pcbx.route.connectivity after KiCad's fill, every via of the board); and THIS run's judge,
     asked about that very file with what the child declared (`run.judge` - the engine's own judgement, in a
     scratch folder of its own), accepts it.
  5. Kept: the run's open connections, its count, its deviations and its facts become those of the second run (read
     from the child's open_nets.csv, deviations.csv and run.json), one deviation row and one section of the report
     say that the second router's board is the result and what the own router's was, and
     -> {"board", "new_items", "declared", "summary"}: the caller names THAT board the candidate in the own board's
     place, with what the child declared to its judge.
     Not kept, for whatever reason: ONE log line says why, nothing of the run is touched, -> None: the own board
     stays the candidate.

An error anywhere in here never costs the own board: it is logged and None comes back. The run's bookkeeping is
changed only at the very end, after the judge has accepted the second board.

`start` and `count` are seams for the tests (pcbx.tests.test_backend_second): the child's run and the counting of a
board, without KiCad.
"""
from __future__ import annotations

import csv
import json
import os
import sys
import time
from pathlib import Path
from typing import Callable, Dict, List, Optional, Sequence

from . import _common

SWITCH = "L-702"
COPPER_LAYERS = 2              # the boards the second router is asked on (B-352, accept (1))
MIN_SECOND_S = 120.0           # ASSUMED: a second run with less than this is not started - the stage's own steps
#                                before the other nets took 20 to 170 s on K-504's two-layer rows, and the first
#                                external router is not started with less than 60 s (_order.json)
KEEP_BACK_S = 30.0             # ASSUMED: kept back for this run's own end beside two judgements (`room`)
JUDGEMENTS_KEPT = 2.0          # ASSUMED: this run's judge is asked once about the second board; one in reserve
ELAPSED_SHARE = 0.5            # ASSUMED: a second run is started only with at least this share of the seconds the own
#                                run has taken - with less it cannot be expected to end with a better board: a
#                                question of TIME alone (B-010: what a run holds in memory decides nothing here)
SECOND_DEFAULT_S = 900.0       # a run without --time-limit: the second run's own limit (as BACKEND_DEFAULT_S)
GRACE_S = 60.0                 # after its own limit the child is ended with what it started
SUMMARY_KEYS = ("critical_nets", "locked", "regions", "retried", "necks", "ripped", "spokes_guarded", "inherited_items",
                "settle_rounds", "taken_off", "mended", "spokes", "declared_regions", "teardrop_flags", "supply_regions",
                "supply_planes", "ground_planes", "islands_kept", "returned_unchanged", "returned_checkpoint", "checkpoint",
                "zones_judged", "grid_step_mm", "backend_result",
                "spokes_of_the_input")         # C-611: the vias of C-609 on a kept second board, in the row's own run.json
OPEN_COLUMNS = ("net", "class", "gap_mm", "end_a", "end_b", "layer_a", "layer_b", "blocker_class", "blocker", "fix_1",
                "fix_1_cost", "fix_2", "fix_2_cost", "tries")


def counts(board) -> Dict[str, int]:
    """{"open": open connections after KiCad's fill, "vias": every via of the board} of a loaded board."""
    from ..connectivity import Connectivity
    return {"open": int(sum(Connectivity(board).by_net().values())), "vias": len(board.vias)}


def better(own: Dict[str, int], second: Dict[str, int]) -> bool:
    """Is the second board the better one: fewer open connections, or as many and fewer vias?"""
    return (int(second["open"]), int(second["vias"])) < (int(own["open"]), int(own["vias"]))


def room(time_left: Optional[float], judgement_s: float, elapsed_s: float = 0.0) -> Optional[float]:
    """The limit of the second run in seconds, or None when the time left does not hold one. `time_left`: seconds
    of this run's --time-limit that are left (None: no limit); `judgement_s`: what one judgement of this run took;
    `elapsed_s`: the seconds this run has taken so far."""
    if time_left is None:
        return SECOND_DEFAULT_S
    limit = float(time_left) - KEEP_BACK_S - JUDGEMENTS_KEPT * max(0.0, float(judgement_s)) - GRACE_S
    return limit if limit >= max(MIN_SECOND_S, ELAPSED_SHARE * max(0.0, float(elapsed_s))) else None


def _start_child(run, out: Path, limit_s: float) -> dict:
    """The second run in a process of its own. -> _common.run_program's outcome."""
    from ... import ROOT                                     # the folder that holds the pcbx package
    options = run.options
    command = [sys.executable, "-m", "pcbx", "route", str(run.project.pro_path if run.project.pro_path.is_file()
                                                           else run.project.pcb_path),
               "--out", str(out), "--backend", "best", "--time-limit", f"{limit_s:.0f}",
               "--seed", str(int(options.get("seed") or 0)), "--profile", str(options.get("profile") or "jlcpcb"),
               "--no-images"]
    from .. import grid as grid_module
    environment = dict(os.environ)
    environment["PYTHONPATH"] = str(ROOT) + os.pathsep + environment.get("PYTHONPATH", "")
    # B-010 / D-034: the child's --time-limit is what this run's clock has left - a time that was measured. Its CELL
    # follows this run's own limit all the same: one cell for everything a row builds, its second run included
    environment[grid_module.CELL_LIMIT_ENV] = grid_module.handed_limit(run)
    return _common.run_program(command, Path(ROOT), environment, out.parent / "second.out.txt", limit_s + GRACE_S)


def carry_failed(run, fact: dict, record: dict) -> List[dict]:
    """B-335: the backends whose program CRASHED in the second run (`backend_failed` of its run.json) are named in
    THIS run - in `second_router.backend_failed`, at the top of this run's run.json and in one line of its log -
    whether the second board is kept or not: the row was measured without that router. -> the rows ([]: none)."""
    failed = [dict(row) for row in record.get("backend_failed") or []]
    if failed:
        fact["backend_failed"] = failed
        run.fact(backend_failed=failed)
        run.log("second router: BACKEND FAILED - " + "; ".join(f"{row.get('name')} (exit {row.get('exit')}) - "
                                                                 f"{str(row.get('last'))[:200]}" for row in failed)
                + " - the second run was measured without " + ("it" if len(failed) == 1 else "them"))
    return failed


def _rows(path: Path, columns: Sequence[str]) -> List[dict]:
    if not path.is_file():
        return []
    with open(path, newline="", encoding="utf-8-sig") as handle:
        return [{column: row.get(column, "") for column in columns} for row in csv.DictReader(handle)]


def opinion(run, own_board, own_open: int, classes, currents, profile, planes, judgement_s: float = 0.0,
            rows_for: Optional[Callable] = None, start: Optional[Callable] = None,
            count: Optional[Callable] = None) -> Optional[dict]:
    """See the module's text. `own_board`: the own router's settled board, loaded; `own_open`: its open connections
    as the stage counted them; `classes`, `currents`, `profile`, `planes`: what the stage hands its judge;
    `judgement_s`: what one judgement of this run took; `rows_for(board, nets)`: the stage's way to write the rows
    of open nets KiCad names and no row has. -> what `run.candidate` is to be called with instead, or None."""
    try:
        return _opinion(run, own_board, int(own_open), classes, currents, profile, planes, float(judgement_s or 0.0),
                        rows_for, start or _start_child, count or counts)
    except Exception as error:                               # whatever goes wrong here: the own board is the result
        run.log(f"second router: {type(error).__name__}: {str(error)[:200]} - the own router's board stays the result")
        return None


def _opinion(run, own_board, own_open: int, classes, currents, profile, planes, judgement_s: float, rows_for,
             start: Callable, count: Callable) -> Optional[dict]:
    if len(own_board.copper_layers) != COPPER_LAYERS:
        return None                                          # the switch is not asked: such a run never names it
    from ... import improve
    if not improve.on(SWITCH):
        return None
    own = {"open": own_open, "vias": len(own_board.vias)}
    if own["open"] == 0 and own["vias"] == 0:
        run.log("second router: not asked - the own router's board has no open connection and no via")
        return None
    elapsed = float(run.seconds())
    limit = room(run.time_left(), judgement_s, elapsed)
    if limit is None:
        run.log(f"second router: not asked - {max(run.time_left() or 0.0, 0.0):.0f} s of the time limit are left and a second "
                f"run needs {max(MIN_SECOND_S, ELAPSED_SHARE * elapsed):.0f} s (at least {MIN_SECOND_S:.0f} s and half the "
                f"{elapsed:.0f} s this run has taken) beside the {KEEP_BACK_S + GRACE_S + JUDGEMENTS_KEPT * judgement_s:.0f} s "
                f"this run keeps for its own end: the own router's board stays the result")
        return None
    out = run.scratch("second")                              # <run folder>/work/pcbx_out/second: the child's run folder
    run.log(f"second router: `best` on the same input, {limit:.0f} s (the own router's board: {own['open']} open, "
            f"{own['vias']} vias)")
    started = time.time()
    outcome = start(run, out, limit)
    seconds = round(time.time() - started, 1)
    fact = {"asked": True, "limit_s": round(limit, 1), "seconds": seconds, "own": dict(own), "kept": "own"}

    def stays(why: str) -> None:
        fact["why"] = why
        run.fact(second_router=fact)
        run.log(f"second router: {why} - the own router's board stays the result ({seconds:.0f} s)")

    if not outcome.get("started", True) or outcome.get("timed_out"):
        stays("its run was ended at its limit" if outcome.get("timed_out") else
              f"its run could not be started ({outcome.get('error')})")
        return None
    record_path = out / "run.json"
    if not record_path.is_file():
        stays(f"its run left no run.json (exit code {outcome.get('exit_code')})")
        return None
    record = json.loads(record_path.read_text(encoding="utf-8"))
    carry_failed(run, fact, record)                          # B-335: a backend of the second run that crashed is named HERE
    gate = record.get("gate")
    board_path = out / str(record.get("result") or "")
    if record.get("exit_code") not in (0, 1) or not record.get("result") or not board_path.is_file() \
            or not (isinstance(gate, dict) and gate.get("ok")):
        stays(f"its run published no board its own gate passed (exit code {record.get('exit_code')})")
        return None
    from ...board import Board
    second_board = Board.load(board_path)
    second = dict(count(second_board))
    fact.update(second=dict(second), backend=(record.get("backend_result") or {}).get("backend"))
    if not better(own, second):
        stays(f"its board has {second['open']} open and {second['vias']} vias, the own router's {own['open']} and "
              f"{own['vias']}: not fewer open and, with as many, not fewer vias")
        return None
    new_items = {key: list((record.get("new_items") or {}).get(key) or []) for key in ("tracks", "vias", "zones")}
    declared = list(record.get("declared_regions") or [])
    rows = _rows(out / "open_nets.csv", OPEN_COLUMNS)
    deviations = _rows(out / "deviations.csv", ("time", "stage", "net_or_part", "kind", "item", "other", "value", "limit",
                                                "reason", "recovery_step"))
    total = record.get("connections_total")
    if not isinstance(total, int):
        stays("its run.json names no count of the connections")
        return None
    # the engine's own judgement of that very file, by THIS run's judge, in a scratch folder of its own
    verdict = run.judge(board_path, new_items=new_items, moved_parts=(), classes=classes, currents=currents,
                        declared_regions=declared, profile=profile, planes=planes, work="gate_second")
    if not verdict.get("ok"):
        said = "; ".join(f"{entry.get('rule')}: {str(entry.get('detail', ''))[:100]}" for entry in verdict.get("breaks", [])[:2])
        stays(f"this run's judge refuses its board ({said})")
        return None
    # ---- kept: from here on nothing can fail half way - the run's bookkeeping becomes the second run's
    nets_open = sorted({row["net"] for row in rows})
    for net in sorted({row["net"] for row in run.open_nets}):
        run.closed_net(net)
    for row in rows:
        run.open_nets.append(dict(row))
    run.connections(total, second["open"], nets_open)
    if rows_for is not None:
        run.rows_for_open = lambda nets: rows_for(second_board, nets)
    own_deviations = len(run.deviations)
    del run.deviations[:]
    run.deviations.extend(dict(row) for row in deviations)
    fact.update(kept="second", why=f"its board has {second['open']} open and {second['vias']} vias, the own router's "
                                   f"{own['open']} and {own['vias']}",
                own_deviations=own_deviations)
    summary = {key: record[key] for key in SUMMARY_KEYS if key in record}
    run.fact(second_router=fact, **summary)
    run.deviation("route", "*", "other", item="the second router's board is the result", value=f"{second['open']} open, "
                  f"{second['vias']} vias", limit=f"{own['open']} open, {own['vias']} vias",
                  reason=f"a second router (`best`, held to the engine's own judgement) ran on the same input for {seconds:.0f} s; "
                         f"its board has fewer open connections or, with as many, fewer vias than the own router's, and "
                         f"this run's judge accepts it (L-702)")
    report = getattr(run, "report", None)
    try:                                                     # a section that cannot be written never costs the board
        if report is not None:
            report.heading("A second router's board is the result (L-702)", level=3)
            report.table(("Board", "Open connections after KiCad's fill", "Vias"),
                         [("the own router's (described above; NOT the result)", str(own["open"]), str(own["vias"])),
                          ("the second router's - `best`, held to the engine's own judgement (THE RESULT)",
                           str(second["open"]), str(second["vias"]))])
            report.text(f"The second run took {seconds:.0f} s of the {limit:.0f} s it was given; its own folder with its log "
                        f"and its report: `work/pcbx_out/second`. The open connections, the deviations and the facts of this "
                        f"run are those of the second run.")
    except Exception as error:
        run.log(f"second router: the report's section was not written ({type(error).__name__}: {str(error)[:120]})")
    run.log(f"second router: its board is the result - {second['open']} open and {second['vias']} vias where the own router's "
            f"has {own['open']} and {own['vias']} ({seconds:.0f} s; this run's judge accepts it)")
    return {"board": board_path, "new_items": new_items, "declared": declared, "summary": dict(summary, second_router=fact)}
