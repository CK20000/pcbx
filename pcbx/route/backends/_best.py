"""
pcbx.route.backends._best - one call that tries the external routers and hands back the best adopted board
(BUILDER-B, task B-310; a helper, not a backend).

    result = best(board_path, out_path, nets, protected, rules, layer_plan, time_limit_s, log_path, names=None)

The arguments are those of a backend's `run()`; `time_limit_s` is the limit of the WHOLE call. What happens:

  1. The backends to try come from `_order.json` beside this file - data taken from the benchmark of the external
     routers (CHECKER-B, K-300), not code: their order, the share of the time left each one gets, the shortest
     limit a router can do anything with, the boards it is made for. `names` overrides it: a list of backend
     names, or of entries like those of the file.
  2. Every backend starts from the SAME input board, in a process of its own (`_worker.py`), through its `run()`
     and the adoption gate. Its `run()` is given its share of the time less 8 s for starting the process; a
     process that is still running when the share is over is ended with its children, and the next backend gets
     its turn (CASE-046: a router that overruns is ended, it does not hold the job). So the whole call keeps
     `time_limit_s`. The time a backend leaves unused goes to the ones after it.
  3. The result with the fewest open connections after KiCad's fill wins - the gate's own number
     (`adoption["opens"]`); ties: fewer new items taken off at the gate, then fewer vias, then the earlier
     backend. A result with no open connection among the nets asked for ends the search.
  4. The winner's board is copied to `out_path`. When no backend closes a single connection, `out_path` is a byte
     copy of the input.
  5. B-318, behind the switch of BUILDER-B's loop task (pcbx.improve) and only with `judge` - the engine's own
     question, as a backend's run() gets it: the backends run in processes of their own and cannot be handed a
     callable, so the WINNER is put to it here (`_adopt.salvage(..., ask=judge)`: the gate checks the board once
     more, asks, takes off the pieces of the router's copper the engine's judge names, checks again). The time
     for it is kept back from the backends' shares (`_hold_reserve`). A winner that cannot be held is kept as
     the gate adopted it.

-> the winner's `run()` result (ok, routed_nets, failed_nets, seconds, notes, new_items, stripped_nets, adoption,
   ...) with "backend": its name (None when nothing was improved), "seconds": the whole call, and
   "tried": [{"backend", "ok", "open_before", "open_after", "vias", "stripped_items", "seconds", "time_limit_s",
              "why"}] - one entry per backend of the order, in order, also for those that were not started. A backend
          whose program CRASHED (no session file with an error exit, a process that left no result, one that
          raised - B-335) carries `crashed: {exit, last, what}` in its entry, and the result names them all in
          `failed: [{name, exit, last}]` (the key is there only when one failed); `best` goes on to the next.
   `ok` is False only when `out_path` could not be written.

One line per backend goes to `log_path` (open before / after, vias, seconds, why it lost); each backend's own log
is `<log stem>.<backend>.log` beside it.

The order file is made from a benchmark run of the backends (one folder per backend and row with the judge's
`score.json`, as CHECKER-B's K-300 writes them):

    python -m pcbx.route.backends._best --from-run results/runs/<run id> [--write]

sorts the backends by their mean routed share over the rows of the run (ties: fewer new DRC errors, then fewer
vias) and, with --write, rewrites `_order.json`; what each backend needs (least time, layers, share) is kept from
the file as it is.
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import time
from pathlib import Path
from typing import Callable, Dict, Iterable, List, Optional, Sequence, Union

from ...board import Board
from . import _common

NAME = "best"
ORDER_FILE = Path(__file__).with_name("_order.json")
START_S = 8.0                  # of a backend's share: starting its process and loading the board; run() gets the rest
TAIL_S = 3.0                   # kept back for copying the winner
DEFAULTS = {"keep_work": False}


def order(names: Optional[Sequence[Union[str, dict]]] = None) -> List[dict]:
    """The backends to try, in order: [{"name", "share", "min_time_s", "max_copper_layers", ...}].
    From `_order.json`; with `names`, those backends in the caller's order (a name takes its entry of the file,
    an entry is taken as it is)."""
    data = json.loads(ORDER_FILE.read_text(encoding="utf-8"))
    known = {entry["name"]: dict(entry) for entry in data.get("order", [])}
    if names is None:
        return [dict(entry) for entry in data.get("order", [])]
    chosen = []
    for item in names:
        if isinstance(item, dict):
            chosen.append(dict(item))
        else:
            chosen.append(dict(known.get(item, {"name": str(item)})))
    return chosen


def _in_process(job: dict, limit_s: float, work: Path) -> dict:
    """Run one backend in a process of its own; end it after `limit_s`. -> its result dict, with "ended": True
    when the process had to be ended or left no result."""
    from ... import ROOT                                     # the folder that holds the pcbx package
    job_path = work / "job.json"
    job_path.write_text(json.dumps(job, default=str), encoding="utf-8")
    environment = dict(os.environ)
    environment["PYTHONPATH"] = str(ROOT) + os.pathsep + environment.get("PYTHONPATH", "")
    outcome = _common.run_program([sys.executable, "-m", "pcbx.route.backends._worker", str(job_path)], Path(ROOT),
                                  environment, work / "worker.out.txt", limit_s)
    result_path = Path(job["result_path"])
    if outcome["timed_out"] or not result_path.is_file():
        reason = (f"ended after {outcome['seconds']:.0f} s: it was still running when its share of the time was over"
                  if outcome["timed_out"] else
                  f"its process left no result (exit {outcome['exit_code']}): "
                  + " | ".join(_common.tail(work / "worker.out.txt", 2, 160)))
        ended = {"ok": False, "ended": True, "seconds": outcome["seconds"], "notes": [reason], "routed_nets": [],
                 "failed_nets": []}
        if not outcome["timed_out"]:                         # B-335: the process went by itself and left nothing - a crash
            ended["crashed"] = {"exit": outcome["exit_code"], "last": (_common.tail(work / "worker.out.txt", 1, 200) or [""])[-1],
                                "what": "its process left no result"}
        return ended
    return json.loads(result_path.read_text(encoding="utf-8"))


def _score(result: dict) -> tuple:
    adoption = result.get("adoption") or {}
    opens = adoption.get("opens") or [None, None]
    new_items = result.get("new_items") or {}
    return opens[1], int(adoption.get("stripped_items") or 0), len(new_items.get("vias") or [])


HOLD_ANSWERS = 3.0             # ASSUMED: the winner's hold in judgements of the engine - two answers, and three
#                                checks of the gate that take about a third of one each (`_adopt.ASK_FIRST`)
HOLD_SHARE = 0.15              # ASSUMED: of the limit, while the engine has not said how long it judges
HOLD_SHARE_MAX = 0.30          # ASSUMED: the hold never keeps more of the limit back


def _hold_reserve(judge, time_limit_s: float) -> float:
    """B-318: seconds of the whole call kept back for putting the winner to the engine's judge (0 without one,
    or with the switch off)."""
    from . import _adopt
    if judge is None or not _adopt.held_to_the_engine():
        return 0.0
    known = float(getattr(judge, "seconds", 0.0) or 0.0)
    wanted = HOLD_ANSWERS * known if known else HOLD_SHARE * float(time_limit_s)
    return min(wanted, HOLD_SHARE_MAX * float(time_limit_s))


def _hold(winner: dict, winner_board: Path, board_path: Path, wanted: Sequence[str], protected, layer_plan, rules,
          judge, work: Path, deadline: float, log) -> Optional[dict]:
    """B-318: the winner put to the engine's own question. -> the winner's result with the held board
    ("held_board": its path) and what the asks did, or None when the board stays as the gate adopted it."""
    from . import _adopt
    items = winner.get("new_items") or {}
    if not (items.get("tracks") or items.get("vias")):
        return None
    try:
        saved = _adopt.salvage(board_path, winner_board, items, protected, layer_plan, work=work / "held",
                               rounds=_adopt.ASKS + 1, before=None, log=log, deadline=deadline, rules=rules,
                               ask=judge)
    except Exception as error:                           # the hold must not cost the winner
        log(f"the winner could not be put to the engine's judge: {type(error).__name__}: {str(error)[:200]}")
        return None
    asked = saved.get("asked") or []
    if not saved.get("ok") or not any(entry.get("taken_off") for entry in asked):
        if asked:
            log("the engine's judge at the winner: " + _adopt.asked_note(asked))
        return dict(winner, asked=asked) if asked and saved.get("ok") else None
    verdict = saved["verdict"]
    held = dict(winner)
    held["held_board"] = str(saved["board"])
    held["new_items"] = saved["new_items"]
    kept = set(saved["new_items"]["tracks"]) | set(saved["new_items"]["vias"])
    final = Board.load(saved["board"])
    held["routed_nets"], held["failed_nets"] = _adopt.net_results(
        wanted, verdict, {item.net for item in list(final.tracks) + list(final.vias) if item.uuid in kept})
    held["stripped_nets"] = sorted(set(winner.get("stripped_nets") or []) | set(saved["stripped_nets"]))
    adoption = dict(winner.get("adoption") or {})
    adoption["opens"] = [(adoption.get("opens") or [None, None])[0], verdict["after"]["unconnected"]]
    adoption["stripped_items"] = int(adoption.get("stripped_items") or 0) + int(saved["stripped_items"])
    adoption["errors_after"] = verdict["after"]["errors_by_type"]
    adoption["asked"] = asked
    held["adoption"] = adoption
    held["asked"] = asked
    held["notes"] = list(winner.get("notes") or []) + [_adopt.asked_note(asked)]
    log("the engine's judge at the winner: " + _adopt.asked_note(asked))
    return held


def best(board_path, out_path, nets, protected, rules, layer_plan, time_limit_s, log_path=None,
         names: Optional[Sequence[Union[str, dict]]] = None, runner: Optional[Callable] = None,
         judge=None) -> dict:
    """Try the external backends on `board_path` and write the best adopted board to `out_path` (see the module
    text). `runner(job, limit_s, work) -> result dict` replaces the process of its own (for tests)."""
    started = time.time()
    board_path, out_path = Path(board_path), Path(out_path)
    if board_path.resolve() == out_path.resolve():
        raise _common.BackendError("best() never writes over the board it was given (HR-OUT-01)")
    settings = _common.options(NAME, DEFAULTS, rules)
    log = _common.Log(log_path, NAME)
    runner = runner or _in_process
    notes: List[str] = []
    tried: List[dict] = []
    result = {"ok": False, "backend": None, "routed_nets": [], "failed_nets": [], "seconds": 0.0, "notes": notes,
              "new_items": {"tracks": [], "vias": []}, "stripped_nets": [], "tried": tried}
    if out_path.exists():
        out_path.unlink()
    work = out_path.parent / f"{out_path.stem}.best_work"
    shutil.rmtree(work, ignore_errors=True)
    hold_s = _hold_reserve(judge, time_limit_s)          # B-318: 0 without the engine's question
    try:
        board = Board.load(board_path)
        wanted = _common.wanted_nets(board, nets, protected)
        result["failed_nets"] = list(wanted)
        layers = len(board.copper_layers)
        entries = order(names)
        log(f"{board_path.name}: {len(wanted)} net(s) to route, limit {float(time_limit_s):.0f} s, order: "
            + ", ".join(entry["name"] for entry in entries))
        winner, winner_board, open_before = None, None, None
        rows: Dict[str, dict] = {}
        able: List[dict] = []
        for entry in entries:                                # who can run at all, before the time is shared out
            name = entry["name"]
            row = {"backend": name, "ok": False, "open_before": None, "open_after": None, "vias": 0,
                   "stripped_items": 0, "seconds": 0.0, "time_limit_s": 0.0, "why": ""}
            rows[name] = row
            tried.append(row)
            if not wanted:
                row["why"] = "not started: no net to route"
            elif entry.get("max_copper_layers") and layers > int(entry["max_copper_layers"]):
                row["why"] = (f"not started: made for boards of up to {entry['max_copper_layers']} copper layers, "
                              f"this one has {layers}")
            elif not entry.get("module"):
                try:
                    from . import load
                    available, why_not = load(name).available()
                except Exception as error:
                    available, why_not = False, f"{type(error).__name__}: {error}"
                if not available:
                    row["why"] = f"not started: {why_not}"
            if row["why"]:
                log(f"{name}: {row['why']}")
            else:
                able.append(entry)
        for position, entry in enumerate(able):
            name, row = entry["name"], rows[entry["name"]]
            if winner is not None and not winner.get("failed_nets"):
                row["why"] = f"not started: {winner['backend']} left no net open"
                log(f"{name}: {row['why']}")
                continue
            left = float(time_limit_s) - (time.time() - started) - TAIL_S - hold_s
            later = len(able) - position - 1
            least = max(float(entry.get("min_time_s") or 0.0), 20.0)
            share = float(entry.get("share") or 1.0 / (later + 1))
            budget = min(left, left if later == 0 else max(least, share * left))
            if budget < least:
                row["why"] = f"not started: {max(left, 0.0):.0f} s of the limit left, it needs at least {least:.0f} s"
                log(f"{name}: {row['why']}")
                continue
            stage = work / name
            stage.mkdir(parents=True, exist_ok=True)
            stage_out = stage / "out" / board_path.name
            own_log = (Path(log_path).with_name(f"{Path(log_path).stem}.{name}.log") if log_path
                       else stage / "backend.log")
            job = {"name": name, "module": entry.get("module"), "board_path": str(board_path),
                   "out_path": str(stage_out), "nets": None if nets is None else list(nets),
                   "protected": list(protected or []), "rules": rules, "layer_plan": layer_plan,
                   "time_limit_s": round(budget - START_S, 1), "log_path": str(own_log),
                   "result_path": str(stage / "result.json")}
            row["time_limit_s"] = job["time_limit_s"]
            turn_started = time.time()
            try:
                answer = runner(job, budget, stage)
            except Exception as error:                       # a broken backend must not take the others down
                answer = {"ok": False, "notes": [f"{type(error).__name__}: {str(error)[:200]}"],
                          "crashed": {"exit": None, "last": f"{type(error).__name__}: {str(error)[:200]}", "what": "it raised"}}
            row["seconds"] = round(time.time() - turn_started, 1)
            if answer.get("traceback") and not answer.get("crashed"):       # (the worker caught what the backend raised)
                answer["crashed"] = {"exit": None, "last": str((answer.get("notes") or ["it raised"])[0])[:200],
                                     "what": "it raised in its process"}
            if answer.get("crashed"):                        # B-335: said loudly - `failed` of the result, the log's own line
                row["crashed"] = dict(answer["crashed"])
                log(f"{name}: FAILED ({row['crashed'].get('what')}, exit {row['crashed'].get('exit')}) - "
                    f"{str(row['crashed'].get('last'))[:200]}")
            opens_before, opens_after, stripped, vias = None, None, 0, 0
            if answer.get("adoption"):
                opens_before = (answer["adoption"].get("opens") or [None, None])[0]
                opens_after, stripped, vias = _score(answer)
            if open_before is None and opens_before is not None:
                open_before = opens_before
            row.update({"ok": bool(answer.get("ok")), "open_after": opens_after, "vias": vias,
                        "stripped_items": stripped})
            adopted = bool(answer.get("ok")) and stage_out.is_file() and opens_after is not None \
                and opens_before is not None and opens_after < opens_before
            if not adopted:
                if answer.get("ended"):
                    row["why"] = "; ".join(answer.get("notes") or ["ended"])[:240] + " (CASE-046)"
                elif not answer.get("ok"):
                    row["why"] = "no adopted board: " + "; ".join(answer.get("notes") or ["no reason given"])[:240]
                else:
                    row["why"] = "it closed no connection"
                log(f"{name}: open {opens_before} -> {opens_after}, {row['seconds']:.0f} s of {budget:.0f} s - {row['why']}")
                continue
            answer["backend"] = name
            overtaken = None
            if winner is None or _score(answer) < _score(winner):
                if winner is not None:
                    overtaken = winner["backend"]
                    rows[overtaken]["why"] = _lost_to(_score(winner), _score(answer), name)
                winner, winner_board = answer, stage_out
                row["why"] = "best so far"
            else:
                row["why"] = _lost_to(_score(answer), _score(winner), winner["backend"])
            log(f"{name}: open {opens_before} -> {opens_after}, {vias} via(s), {stripped} item(s) taken off at the "
                f"gate, {row['seconds']:.0f} s of {budget:.0f} s - {row['why']}")
            if overtaken is not None:
                # the last line of every backend says how it ended: one that led and is beaten by a later one would
                # keep "best so far" as its last word (CHECKER-B's verification of B-310, 2026-12-01)
                log(f"{overtaken}: {rows[overtaken]['why']}")
        for row in tried:
            row["open_before"] = open_before
        out_path.parent.mkdir(parents=True, exist_ok=True)
        if winner is None:
            shutil.copyfile(board_path, out_path)
            notes.append("no backend closed a connection: the board is returned as it was - "
                         + "; ".join(f"{row['backend']}: {row['why']}" for row in tried)[:600])
            log("no backend improved the board; it is returned unchanged")
        else:
            if hold_s > 0.0:                                 # B-318: the winner before the engine's judge
                held = _hold(winner, Path(winner_board), board_path, wanted, protected, layer_plan, rules, judge,
                             work, started + float(time_limit_s) - TAIL_S, log)
                if held is not None:
                    winner_board = Path(held.pop("held_board", winner_board))
                    winner = held
                    rows[winner["backend"]].update(open_after=_score(winner)[0], stripped_items=_score(winner)[1])
            shutil.copyfile(winner_board, out_path)
            rows[winner["backend"]]["why"] = "the winner"
            kept = {key: value for key, value in winner.items() if key not in ("tried", "work_dir", "raw", "candidate")}
            result.update(kept)
            result["notes"] = notes = list(winner.get("notes") or [])
            notes.append(f"{winner['backend']} was the best of {sum(1 for row in tried if row['time_limit_s'])} "
                         f"backend(s) tried: open {open_before} -> {_score(winner)[0]}")
            log(f"winner: {winner['backend']}, open {open_before} -> {_score(winner)[0]}")
        result["tried"] = tried
        failed = [{"name": row["backend"], "exit": row["crashed"].get("exit"), "last": str(row["crashed"].get("last") or "")[:200]}
                  for row in tried if row.get("crashed")]
        if failed:                                           # B-335: the backends whose program CRASHED, for the run's
            result["failed"] = failed                        # own `backend_failed` (the key is there only then)
        result["ok"] = True
        return result
    except (_common.BackendError, OSError, ValueError) as error:
        notes.append(f"{type(error).__name__}: {str(error).strip()[:400]}")
        log(f"failed: {type(error).__name__}: {str(error).strip()[:200]}")
        if out_path.exists():
            out_path.unlink()
        result["ok"] = False
        return result
    finally:
        result["seconds"] = round(time.time() - started, 1)
        if not settings.get("keep_work"):
            shutil.rmtree(work, ignore_errors=True)


def _lost_to(mine: tuple, theirs: tuple, name: str) -> str:
    """Why a result with the score `mine` lost to `name` with the score `theirs` (open, stripped, vias)."""
    if mine[0] != theirs[0]:
        return f"lost to {name}: {mine[0]} open against {theirs[0]}"
    if mine[1] != theirs[1]:
        return f"lost to {name}: as many open, {mine[1]} item(s) taken off at the gate against {theirs[1]}"
    if mine[2] != theirs[2]:
        return f"lost to {name}: as many open and taken off, {mine[2]} via(s) against {theirs[2]}"
    return f"lost to {name}: the same result, and {name} comes first in the order"


# --------------------------------------------------------------------------------------------- the order as data
def order_from_run(run_dir, current: Optional[dict] = None) -> dict:
    """The content of `_order.json` from a benchmark run of the backends: `run_dir/<backend>/<row>/score.json`
    with "routed_pct", "drc_errors" and "vias" (the frozen judge's numbers of the adopted board). Backends are
    sorted by their mean routed share (ties: fewer DRC errors, then fewer vias); only rows that every backend of
    the run has are counted, so that the means are of the same boards. What a backend needs is taken from
    `current` (default: the file as it is)."""
    run_dir = Path(run_dir)
    current = current if current is not None else json.loads(ORDER_FILE.read_text(encoding="utf-8"))
    needs = {entry["name"]: {key: value for key, value in entry.items() if key != "name"}
             for entry in current.get("order", [])}
    scores: Dict[str, Dict[str, dict]] = {}
    for folder in sorted(path for path in run_dir.iterdir() if path.is_dir() and not path.name.startswith("_")):
        for row in sorted(path for path in folder.iterdir() if path.is_dir()):
            file = row / "score.json"
            if file.is_file():
                data = json.loads(file.read_text(encoding="utf-8"))
                if data.get("routed_pct") is not None:
                    scores.setdefault(folder.name, {})[row.name] = data
    if not scores:
        raise ValueError(f"no <backend>/<row>/score.json with a routed_pct below {run_dir}")
    common = sorted(set.intersection(*(set(rows) for rows in scores.values())))
    if not common:
        raise ValueError(f"the backends of {run_dir} have no row in common")
    table = []
    for name, rows in scores.items():
        routed = sum(float(rows[row]["routed_pct"]) for row in common) / len(common)
        errors = sum(int(rows[row].get("drc_errors") or 0) for row in common)
        vias = sum(int(rows[row].get("vias") or 0) for row in common)
        table.append({"name": name, "mean_routed_pct": round(routed, 2), "drc_errors": errors, "vias": vias})
    table.sort(key=lambda entry: (-entry["mean_routed_pct"], entry["drc_errors"], entry["vias"], entry["name"]))
    entries = []
    for position, entry in enumerate(table):
        need = dict(needs.get(entry["name"], {}))
        need.setdefault("min_time_s", 60)
        # the last one gets all the time that is left: its 1.0 is its PLACE, not a need of the backend - one that
        # moves up from the last place takes the usual half again (measured 2026-12-01: fastroute went from fourth
        # to third and would have kept the whole rest for itself)
        kept = float(need.get("share") or 0.5)
        need["share"] = 1.0 if position == len(table) - 1 else (kept if 0.0 < kept < 1.0 else 0.5)
        entries.append(dict({"name": entry["name"]}, **need))
    return {"schema": 1, "what": current.get("what", ""),
            "source": f"{run_dir.as_posix()}: mean routed share of the adopted boards over {len(common)} row(s) that "
                      f"every backend has - " + ", ".join(f"{entry['name']} {entry['mean_routed_pct']:.1f} %"
                                                          for entry in table),
            "measured": table, "rows": common, "fields": current.get("fields", {}), "order": entries}


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if "--from-run" not in argv:
        print(__doc__)
        return 2
    made = order_from_run(argv[argv.index("--from-run") + 1])
    for entry in made["measured"]:
        print(f"{entry['name']:<20} {entry['mean_routed_pct']:6.2f} % routed, {entry['drc_errors']} DRC error(s), "
              f"{entry['vias']} vias over {len(made['rows'])} rows")
    if "--write" in argv:
        with open(ORDER_FILE, "w", encoding="utf-8", newline="\n") as handle:
            json.dump(made, handle, indent=1)
            handle.write("\n")
        print(f"written: {ORDER_FILE}")
    else:
        print("order:", ", ".join(entry["name"] for entry in made["order"]), "(--write rewrites _order.json)")
    return 0


if __name__ == "__main__":
    sys.exit(main())

