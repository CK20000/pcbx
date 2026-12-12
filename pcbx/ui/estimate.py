"""
pcbx.ui.estimate - the time limit a run of this board needs, with its reason, and the time it is expected to take
(the owner's order no. 49; task A-803).

    estimate.estimate(board_path, "route" | "place" | "all" | "check" | "rules")
        -> {"time_limit_s", "expected_s", "why", "label", "index", "limits", "low_s", "high_s", "need_s", "rows",
            "size", "command"}

THE SAME CALCULATION AS THE PLUGIN'S BOX (pcbx/plugin/pcbx_kicad/time_limit.py and its time_limit_rows.json: the
benchmark's measured rows): the rows of this size are those of the same command whose connections or parts lie within
a factor 1.5 of this board's; the limit is the smallest choice of the box that is not below the longest of them. The
board is counted here by pcbx.board, as the plugin counts KiCad's board object: per net its pads less one, summed;
its footprints; its copper layers - no pcbnew.

expected_s: the MEDIAN time of the rows of this size that ended with a board - what such a board usually takes
(ASSUMED as the page's "expected"; the limit itself covers the longest of them). `check` and `rules` take no time
limit (runs.TIMED): they neither place nor route.

ROUND UI-2 (A-822, 20 reviewers: "the preselected 5 min is too short, so the first run stops before routing is done";
"expected about 1 min" took 5): the benchmark rows were measured with v1's engine and are too short for today's runs.
The estimate now reads REAL runs first, in this order:
    1. this board's own earlier runs (its pcbx_out),
    2. the runs of the round UI review (estimate_rows.json beside this file: 25 runs on 8 boards, see rows_from_runs),
    3. the benchmark rows as before - never below the size floor (SIZE_FLOOR) where no real run is of this size.
A run that was cut by time (its last stage skipped for time, a hurried placement, stopped at the limit, or open
connections after most of its limit) says "this limit was too short": the next limit is preselected. A finished run
says how long such a board takes: `expected_s` is the median of the finished runs, `about` its words.
"""
from __future__ import annotations

import importlib.util
import json
import statistics
import threading
from pathlib import Path
from typing import Dict, List, Optional

TIME_LIMIT_FILE = Path(__file__).resolve().parents[1] / "plugin" / "pcbx_kicad" / "time_limit.py"
PAGE_ROWS_FILE = Path(__file__).resolve().with_name("estimate_rows.json")
TIMED = ("route", "place", "all")
UNTIMED = ("check", "rules")
CLASS = {"route": "route", "place": "all", "all": "all"}     # place and all both place AND route
MARGIN = 1.25                  # ASSUMED: a run may take a quarter longer than the longest finished run of its size
CUT_SHARE = 0.6                # a run with open connections that used this share of its limit ran out of time
CONNECTIONS_BAND = 1.5         # a run is "of this size": connections within this factor ...
PARTS_BAND = 2.0               # ... and parts within this one
# ASSUMED, from the 25 runs of the round UI review (estimate_rows.json): the least a place-and-route run of today's
# engine needs - 60 s and 10 s a connection (tube preamp, 21 connections: 3.5 to 5.3 min when it finished; LED driver,
# 9 connections: 1.5 to 2.6 min). Used only where no real run of this size is known.
SIZE_FLOOR = (60.0, 10.0)
FLOOR_CAP_S = 3600.0           # the floor alone never preselects "no limit": beyond an hour it has no measured run
_module = None
_lock = threading.Lock()
_page_rows = None


def time_limit_module():
    """pcbx_kicad.time_limit, loaded from its file: the package pcbx_kicad itself imports wx and pcbnew (it is
    KiCad's plugin), its time_limit module does not."""
    global _module
    with _lock:
        if _module is None:
            spec = importlib.util.spec_from_file_location("pcbx_ui_time_limit", TIME_LIMIT_FILE)
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            _module = module
    return _module


def size_of(board) -> dict:
    """What the estimate needs of a board (pcbx.board), counted as time_limit.size_of counts KiCad's board object."""
    pads = {}
    for fp in board.footprints:
        for pad in fp.pads:
            if pad.net:
                pads[pad.net] = pads.get(pad.net, 0) + 1
    return {"connections": sum(count - 1 for count in pads.values() if count > 1),
            "parts": len(board.footprints), "layers": len(board.copper_layers)}


def _limits(module) -> list:
    return [{"seconds": seconds, "label": label} for seconds, label in module.LIMITS]


# ------------------------------------------------------------------------------------------- real runs
def row_of_run(run: dict, size: Optional[dict] = None, name: str = "", stopped: str = "") -> Optional[dict]:
    """One measured row from a run's run.json: did it finish, was it cut by time, how long did it take, under which
    limit. None for a run that says nothing about time (no limit, stopped by the user, not a timed command).
    `stopped`: the text of the run's STOPPED_BY_YOU.txt, when there is one."""
    command = CLASS.get(str(run.get("command") or ""))
    limit = (run.get("options") or {}).get("time_limit") or run.get("time_limit")
    seconds = run.get("seconds")
    if command is None or not limit or seconds is None:
        return None
    if stopped and "time limit" not in stopped:
        return None                                   # the user stopped it: it says nothing about the time it needs
    placement = run.get("placement") or {}
    last = (run.get("returned_accepted_placement") or {}).get("last_stage")
    open_count = run.get("connections_open")
    placed, to_place = placement.get("placed"), placement.get("to_place")
    finished = (open_count == 0 and not (isinstance(placed, int) and isinstance(to_place, int) and placed < to_place)
                and run.get("exit_code") in (0, None))
    cut = bool(stopped) or last == "not started" or bool(placement.get("placed_in_a_hurry")) or \
        (not finished and float(seconds) >= CUT_SHARE * float(limit))
    size = size or {}
    return {"row": name, "command": command, "connections": int(size.get("connections") or run.get("connections_total") or 0),
            "parts": int(size.get("parts") or to_place or 0), "layers": int(size.get("layers") or 0),
            "limit_s": float(limit), "seconds": round(float(seconds), 1), "finished": bool(finished), "cut": bool(cut),
            "open": open_count, "total": run.get("connections_total")}


def rows_from_runs(run_files, root: Optional[Path] = None, names: Optional[Dict[str, str]] = None) -> List[dict]:
    """Rows of estimate_rows.json from run folders' run.json files; the size is that of the run's input board as it
    is now (pcbx.board, size_of). `names`: {a folder's part of the path: the board's plain name}."""
    from ..board import Board
    root = Path(root) if root else Path(__file__).resolve().parents[2]
    sizes: Dict[str, dict] = {}
    rows = []
    for path in sorted(Path(item) for item in run_files):
        try:
            run = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        source = Path(run.get("input") or "")
        source = source if source.is_absolute() else root / source
        if str(source) not in sizes:
            try:
                sizes[str(source)] = size_of(Board.load(source))
            except Exception:
                sizes[str(source)] = {}
        stop_file = path.parent / "STOPPED_BY_YOU.txt"
        stopped = stop_file.read_text(encoding="utf-8", errors="replace") if stop_file.is_file() else ""
        who = next((part for part in path.parts if len(part) == 3 and part[0] == "P" and part[1:].isdigit()),
                   path.parent.parent.parent.name)
        row = row_of_run(run, sizes[str(source)], name=f"{who} {path.parent.name}", stopped=stopped)
        if row is None:
            continue
        row["board"] = next((plain for key, plain in (names or {}).items() if key in str(path)), "")
        rows.append(row)
    return rows


def page_rows() -> List[dict]:
    """The runs of the round UI review (estimate_rows.json) - [] where the file is not there."""
    global _page_rows
    if _page_rows is None:
        try:
            _page_rows = list(json.loads(PAGE_ROWS_FILE.read_text(encoding="utf-8"))["rows"])
        except (OSError, ValueError, KeyError):
            _page_rows = []
    return _page_rows


def own_rows(board_path) -> List[dict]:
    """This board's own earlier runs (its pcbx_out folder), newest first."""
    from . import runs
    folder = runs.out_root(board_path)
    rows = []
    try:
        files = sorted(folder.glob("*/run.json"), key=lambda path: path.stat().st_mtime, reverse=True)
    except OSError:
        return []
    for path in files[:40]:
        try:
            run = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        stop_file = path.parent / runs.STOPPED_FILE
        stopped = stop_file.read_text(encoding="utf-8", errors="replace") if stop_file.is_file() else ""
        row = row_of_run(run, None, name=path.parent.name, stopped=stopped)
        if row is not None:
            row["own"] = True
            rows.append(row)
    return rows


def of_this_size(rows: List[dict], command: str, size: dict) -> List[dict]:
    """The rows of the same kind of run whose board is of this size: connections within CONNECTIONS_BAND and parts
    within PARTS_BAND (a board's own run counts by its connections alone: its parts are the board's)."""
    kind = CLASS[command]
    connections = max(1, int(size.get("connections") or 0))
    parts = max(1, int(size.get("parts") or 0))
    near = []
    for row in rows:
        if row.get("command") != kind:
            continue
        theirs = max(1, int(row.get("connections") or 0))
        if not connections / CONNECTIONS_BAND <= theirs <= connections * CONNECTIONS_BAND:
            continue
        if not row.get("own") and not parts / PARTS_BAND <= max(1, int(row.get("parts") or 0)) <= parts * PARTS_BAND:
            continue
        near.append(row)
    return near


def floor_s(size: dict, command: str = "all") -> float:
    """The least time a place-and-route run of this size takes today (SIZE_FLOOR); 0 for route alone (no such
    measure: route keeps the benchmark's rows and its own runs)."""
    if CLASS.get(command) != "all":
        return 0.0
    return min(FLOOR_CAP_S, SIZE_FLOOR[0] + SIZE_FLOOR[1] * int(size.get("connections") or 0))


def _choice(limits, need: float):
    """The smallest limit not below `need`; 'no limit' beyond the largest."""
    for index, (seconds, label) in enumerate(limits):
        if seconds is not None and need <= seconds:
            return index, seconds, label
    index = next((number for number, (seconds, _label) in enumerate(limits) if seconds is None), len(limits) - 1)
    return index, limits[index][0], limits[index][1]


def about(seconds: Optional[float], low: Optional[float] = None, high: Optional[float] = None) -> str:
    """'about 4 minutes', 'about 2 to 5 minutes', 'up to 3 minutes', 'under a minute' - in whole minutes, never
    '0 minutes'. With `low` and `high` the span of the runs is said; else the one time."""
    def words(value: float) -> str:
        count = int(round(value / 60.0))
        return "under a minute" if value < 45 else ("1 minute" if count <= 1 else f"{count} minutes")
    if low is not None and high is not None and words(low) != words(high):
        first, last = words(low), words(high)
        if first == "under a minute":
            return f"up to {last}"
        return f"about {first.split(' ')[0]} to {last}"
    value = seconds if seconds is not None else high if high is not None else low
    if value is None:
        return ""
    said = words(value)
    return said if said == "under a minute" else f"about {said}"


def estimate(board_path, command: str = "place", board=None) -> dict:
    """The time limit this board needs for `command`, with its reason (see the module text). Raises ValueError for
    a command pcbx does not have."""
    from ..board import Board
    module = time_limit_module()
    if command not in TIMED + UNTIMED:
        raise ValueError(f"unknown command {command!r}: one of {', '.join(TIMED + UNTIMED)}")
    board = board if board is not None else Board.load(Path(board_path))
    size = size_of(board)
    answer = {"command": command, "size": size, "limits": _limits(module), "time_limit_s": None, "expected_s": None,
              "label": "no limit", "index": None, "low_s": None, "high_s": None, "need_s": None, "rows": [],
              "about": "", "basis": "", "details": []}
    if command in UNTIMED:
        answer["why"] = "This step neither places nor routes: it reads the board and asks KiCad's checks; no time limit."
        return answer
    head = f"This board: {size['connections']} connections, {size['parts']} parts, {size['layers']} copper layers. "
    own = of_this_size(own_rows(board_path), command, size) if board_path else []
    seen = {row["row"] for row in own}
    page = [row for row in of_this_size(page_rows(), command, size) if row["row"].split(" ")[-1] not in seen]
    real = own + page                                   # a reviewer's run of THIS board is counted once
    found = module.estimate(command, size)
    if found is None and not real:
        index = next((number for number, (seconds, _label) in enumerate(module.LIMITS) if seconds is None), None)
        answer.update({"index": index,
                       "why": head + "No run of a board this size is known: no limit is preselected."})
        return answer
    limits = module.LIMITS
    if real:
        finished = [row for row in real if row["finished"]]
        cut = [row for row in real if row["cut"]]
        need = max([row["seconds"] * MARGIN for row in finished] + [row["limit_s"] + 1.0 for row in cut]
                   + [floor_s(size, command) if not own else 0.0])
        index, seconds, label = _choice(limits, need)
        times = [row["seconds"] for row in finished]
        expected = round(statistics.median(times), 1) if times else None
        whose = ("earlier runs of this board and boards this size" if own and page else
                 "earlier runs of this board" if own else "runs of boards this size")
        count = len(real)
        if finished:
            said = [f"{len(finished)} of {count} {whose} finished ({about(None, min(times), max(times))})"]
        else:
            said = [f"none of {count} {whose} finished"]
        short = [row for row in cut if not row["finished"]]
        hurried = [row for row in cut if row["finished"]]
        if short:
            said.append(f"{len(short)} ran out of time with a limit of {module.minutes(max(row['limit_s'] for row in short))}")
        if hurried:
            said.append(f"{len(hurried)} {'was' if len(hurried) == 1 else 'were'} cut short (a step skipped for time) "
                        f"with a limit of {module.minutes(max(row['limit_s'] for row in hurried))}")
        sentence = "; ".join(said) + f": {label} is preselected."
        why = head + sentence[:1].upper() + sentence[1:]
        if expected is not None:
            why += f" Expect {about(expected, min(times), max(times))}; the run ends as soon as it is done."
        else:
            longest_run = max(row["seconds"] for row in real)
            why += (f" No run of this size has finished yet (the longest ran {module.minutes(longest_run)}), so pcbx "
                    f"cannot say how long it takes.")
        answer.update({"time_limit_s": seconds, "label": label, "index": index, "need_s": round(need, 1),
                       "low_s": min(times) if times else None, "high_s": max(times) if times else None,
                       "rows": [row["row"] for row in real], "why": why, "expected_s": expected,
                       "about": about(expected, min(times), max(times)) if times else "",
                       "basis": "own" if own else "page",
                       "details": [f"{row['row']}: limit {row['limit_s']:.0f} s, took {row['seconds']:.0f} s, "
                                   f"{'finished' if row['finished'] else 'not finished'}{', cut by time' if row['cut'] else ''}"
                                   for row in real]})
        return answer
    near = {row["row"]: row for row in module.rows()}
    done = [float(near[name]["seconds"]) for name in found["rows"] if name in near and near[name].get("board")]
    need = max(float(found["need_s"] or 0.0), floor_s(size, command))
    index, seconds, label = _choice(limits, need) if found["need_s"] is not None else (found["index"], found["seconds"], found["label"])
    expected = max(round(statistics.median(done), 1), floor_s(size, command) / MARGIN) if done else None
    answer.update({"time_limit_s": seconds, "label": label, "index": index,
                   "low_s": found["low_s"], "high_s": found["high_s"], "need_s": round(need, 1),
                   "rows": found["rows"], "expected_s": round(expected, 1) if expected else None,
                   "about": about(expected) if expected else "", "basis": "benchmark",
                   "why": head + f"No run of a board this size is known here; from pcbx's test boards and its size: "
                                 f"{label} is preselected.",
                   "details": [found["sentence"], f"size floor: {floor_s(size, command):.0f} s (place and route: "
                                                  f"60 s + 10 s a connection)"]})
    if expected:
        answer["why"] += f" Expect {about(expected)}; the run ends as soon as it is done."
    return answer


def main(argv: Optional[list] = None) -> int:
    import json
    import sys
    argv = list(sys.argv[1:] if argv is None else argv)
    if len(argv) not in (1, 2):
        print("usage: python -m pcbx.ui.estimate <board.kicad_pcb> [route|place|all|check|rules]", file=sys.stderr)
        return 2
    print(json.dumps(estimate(argv[0], argv[1] if len(argv) > 1 else "place"), indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
