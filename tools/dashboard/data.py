"""
tools/dashboard/data.py - what the progress dashboard of pcbx v2 shows, read from the swarm's files.

THE DASHBOARD READS; IT NEVER WRITES A FILE OF THE SWARM (the owner's order of 2026-12-06, swarm/OWNER_ORDERS.md no. 3).
Every file under <root>/swarm and <root>/results is opened for reading only. What the dashboard keeps for itself -
the ETA history, the times at which the refresher's log was seen to change - lies in its own folder
<root>/work/BUILDER-C/dashboard (`own_folder`), never in swarm/. tests/test_dashboard_v2.py proves both: the
SHA-256 and the modification time of every swarm file are the same before and after N refreshes.

    snapshot(root, now=None) -> dict      everything one refresh of the page shows (JSON-ready), see `snapshot`

Where each part comes from (formats: swarm/FILES.md):
    overview    swarm/PROGRESS.json (percent, items, the five days), swarm/TASKS.json (the tasks behind each item)
    live work   swarm/HEARTBEAT.json (state, waits_for, since), swarm/JOBS.json + each running job's log (its last
                `PROGRESS n/m unit` line, `expected_end`), swarm/RUNNING.json (a timed run has the PC), and the PC's
                CPU and memory as TOTALS asked of Windows - no process is listed, no program is named
    queue       swarm/TASKS.json `waiting` {for, what, since}: the age counts from `since`, the moment the task
                started to wait - never from the first `done`; `what: repair` is a failed check. A task that waits
                for its VERDICT (`what: verification`) is amber from WAIT_AMBER_S and red from WAIT_RED_S (D-080, the
                owner's order no. 15: no task waits more than 1.5 hours for its verdict), and the row says WHAT it
                waits for where the files say it: swarm/RUNNING.json (a timed run is on - its own rows, where the
                run's label names the task), results/auto/alone.json (a row that has to run with the PC alone: a
                quiet slot) and results/auto/night_plan.json (a row on the night's plan) - bench/auto.py writes the
                two (K-031, K-033); an absent or unreadable one is no error. They are read as `_auto_rows` says.
    verdicts    the task records' history: every `verified ...` of the last 24 hours against the `done` before it -
                how many, the median wait, the longest, how many waited longer than WAIT_RED_S: one line of figures
    switch waits   a task whose record has `switch_waits` {switch, since, for} (the two-part stamp of D-080: the code
                is in the tree, its switch is not kept yet) stands APART - it is no waiting task, it has no colour
                and no alert
    benchmark   results/floor.json (v1.0.0's numbers per row; a row with `result: false` has no valid board), the
                lines of results/history.jsonl that hold `rows` (the CHECKER's comparisons with the floor; the
                runner's own lines without rows are counted and skipped), results/features.json - and THE RUN THAT IS
                GOING: the newest folder of results/runs with a run.json and no summary.json while a job of the
                CHECKER runs, its rows from <row>/score.json as they are judged. A score.json is read ONCE: only a
                file whose time or size changed is opened again (a run of 45 rows costs a few file-status questions
                per refresh, not 45 readings)
    alerts      a role silent for more than 15 minutes; a task that waits longer than WAIT_RED_S for its verdict
                (`<task> waits 1 h 40 for <checker>`); a job past its expected end; a row below v1.0.0's floor
                (results/floor.json against the newest line of results/history.jsonl - "not yet" while they are
                missing - and against the rows of the run that is going); the refresher not running
    the pictures   `charts` (task C-733, the owner's order no. 20: a picture at a glance, every table folded under
                its chart): the series of the page's rings, radar, bars, dots and columns. ONE SOURCE - each series is
                made from the very part of this snapshot its table is drawn from (`overview`, `live`, `benchmark`,
                `eta`), so a chart and its table cannot say two things; the page draws and reckons nothing
    the refresher   the owner's script lives in swarm/refresher/ - HIS folder. The dashboard asks Windows ONLY for
                the modification times of swarm/refresher/refresher.log and swarm/refresher/state.json (os.stat):
                it opens neither and lists nothing there. The script's period is MEASURED: the dashboard notes
                every new modification time of the log it sees (in its own folder); the period is the median step
                between them, and "not running" is no change for longer than REFRESHER_LATE_FACTOR periods.
    the pauses  C-735 (the owner's word of 2026-12-09): THE OWNER'S PAUSES AND THE PC's OFF HOURS COUNT IN NO WAIT, NO
                AGE AND NO MEASURED DURATION. `quiet_times` reads them from swarm/EVENTS.jsonl - `stop` ... `resume` as
                tools/swarm.py `pauses()` does (its `status` counts none either), and every gap of more than
                OFF_GAP_S between two events (the PC was off or asleep, a STOP or none) - and `seconds_between(...,
                quiet)` takes them out: of the queue's ages (their colours and alerts with them), the verdicts'
                waits, a switch's wait, a role's `working for`, a job's running time and its lateness, and in
                tools/dashboard/eta.py of a task's measured work and wait, the PC's busy share, a job's time
                against its expected one, and THE JUDGEMENT OF AN ESTIMATE (one that was `late` only because a
                pause lay in its time is judged with the pause out). A role's HEARTBEAT AGE and the 24 hours of
                the verdicts' line stay clock time: they say when, not how long somebody waited. `pauses_said`:
                the one line of the page - `paused today: 8.8 h (3 pauses) - not counted in any wait`.
"""
from __future__ import annotations

import ctypes
import json
import os
import re
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, List, Optional

ROLES = ("COORDINATOR", "BUILDER-A", "BUILDER-B", "BUILDER-C", "CHECKER", "CHECKER-2")
STARTED_LATER = ("CHECKER-2",)  # a role the owner starts after the swarm's own start (D-051, 2026-12-07): it is shown
#                                 like every role, and no alert names it before its first heartbeat
FEATURES = ("F1", "F2", "F3", "F4", "F5", "F6")
REFRESH_S = 10                  # the owner's order (2026-12-07; 30 s before): the page reads anew every 10 s - nothing
#                                 is read more often
SILENT_S = 15 * 60              # the owner's order: an alert for "a role silent > 15 min"
LOG_TAIL_BYTES = 20000          # how much of a job's log is read for its last PROGRESS line (as tools/swarm.py reads it)
REFRESHER_SEEN_KEPT = 40        # how many modification times of the refresher's log are remembered
REFRESHER_LATE_FACTOR = 2.5     # "not running": no change for this many measured periods (one missed turn is no alarm)
REFRESHER_MIN_STEPS = 2         # the period is called measured from this many steps on
OWN_FOLDER = ("work", "BUILDER-C", "dashboard")
WAIT_AMBER_S = 60 * 60          # D-080 (the owner's order no. 15): a task that waits for its verdict is amber from an hour
WAIT_RED_S = 90 * 60            # ... and red from an hour and a half - then it is an alert
FIGURES_SPAN_S = 24 * 3600      # the line of figures counts the verdicts of the last 24 hours
OFF_GAP_S = 10 * 60             # C-735: longer than this without ANY event of any role - the PC was off or asleep
AUTO_ROWS = (("alone.json", "a quiet slot (the PC alone)"), ("night_plan.json", "the night's plan"))   # results/auto/<file>, said as
AUTO_ROWS_SHOWN = 4             # at most this many rows of one file are named in a row of the queue
WAITS_SAID = {
    "PC": "the PC (a timed benchmark run has it alone)", "STAMP": "a stamp (its work waits to be verified)",
    "COORDINATOR": "the coordinator", "BUILDER-A": "BUILDER-A", "BUILDER-B": "BUILDER-B", "BUILDER-C": "BUILDER-C",
    "CHECKER": "the CHECKER", "CHECKER-2": "CHECKER-2", "OWNER": "the owner"}
WAITING_SAID = {"verification": "waits to be verified", "move": "stamped - waits for its builder to move it",
                "repair": "waiting for repair (a check failed)"}


# --------------------------------------------------------------------------------------------- reading, never writing
def own_folder(root) -> Path:
    """The dashboard's own folder: its history and caches. Never under swarm/."""
    return Path(root).joinpath(*OWN_FOLDER)


def read_bytes(path) -> Optional[bytes]:
    """The bytes of a file, or None where there is none (a writer that holds it for a moment is waited for)."""
    for _attempt in range(6):
        try:
            with open(path, "rb") as handle:
                return handle.read()
        except FileNotFoundError:
            return None
        except OSError:
            time.sleep(0.05)
    return None


def read_json(path, default=None):
    raw = read_bytes(path)
    if raw is None:
        return default
    try:
        return json.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return default


def read_lines(path) -> List[dict]:
    """A .jsonl file as a list of objects; a line that is no JSON object (two writers at one instant) is left out."""
    raw = read_bytes(path)
    rows = []
    for line in (raw or b"").decode("utf-8", errors="replace").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if isinstance(row, dict):
            rows.append(row)
    return rows


def read_tail(path, size: int = LOG_TAIL_BYTES) -> str:
    try:
        with open(path, "rb") as handle:
            handle.seek(0, 2)
            end = handle.tell()
            handle.seek(max(0, end - size))
            return handle.read().decode("utf-8", errors="replace")
    except OSError:
        return ""


def parse_time(text) -> Optional[datetime]:
    try:
        stamp = datetime.fromisoformat(str(text))
    except (TypeError, ValueError):
        return None
    return stamp if stamp.tzinfo is not None else stamp.astimezone()


def seconds_between(earlier, later: datetime, quiet=None) -> Optional[float]:
    """The seconds from `earlier` to `later`. `quiet` (C-735): the times that count in no wait - `quiet_times(...)["all"]`,
    [(start, end)] - what of them lies between the two moments is taken out."""
    stamp = parse_time(earlier) if not isinstance(earlier, datetime) else earlier
    if stamp is None:
        return None
    seconds = (later - stamp).total_seconds()
    if quiet and seconds > 0:
        seconds -= sum(max(0.0, (min(later, end) - max(stamp, start)).total_seconds()) for start, end in quiet)
    return seconds


def quiet_times(events: List[dict], now: datetime) -> dict:
    """C-735 - THE TIMES THAT COUNT IN NO WAIT, NO AGE AND NO MEASURED DURATION (the owner's word of 2026-12-09: three
    pauses took 8.8 hours of one day, the laptop was off inside two of them, and every figure reckoned from the clock
    counted them as waiting or working time):
      "pauses"  [(start, end)] - swarm/STOP.txt stood: EVENTS.jsonl `stop` ... `resume`, read as tools/swarm.py
                `pauses()` reads them (a `stop` opens one unless one is open, the next `resume` closes it; one that is
                open ends `now`);
      "off"     [(start, end)] - every gap of more than OFF_GAP_S between two events that follow each other, whoever
                wrote them: the PC was off or asleep, whether a STOP stood or not (the time since the LAST event is no
                such gap: the page is read, so the PC is on);
      "all"     the two merged, oldest first - what `seconds_between(..., quiet)` takes out.
    Datetimes; an event after `now` is not read."""
    stamps, pauses, opened = [], [], None
    for event in events:
        stamp = parse_time(event.get("time")) if isinstance(event, dict) else None
        if stamp is None or stamp > now:
            continue
        stamps.append(stamp)
        if event.get("event") == "stop" and opened is None:
            opened = stamp
        elif event.get("event") == "resume" and opened is not None:
            pauses.append((opened, stamp))
            opened = None
    if opened is not None:
        pauses.append((opened, now))
    stamps.sort()
    off = [(first, second) for first, second in zip(stamps, stamps[1:]) if (second - first).total_seconds() > OFF_GAP_S]
    merged: List[tuple] = []
    for start, end in sorted(pauses + off):
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    return {"pauses": pauses, "off": off, "all": merged, "open": opened is not None}


def _quiet(raw: dict) -> list:
    """The merged quiet times of a reading (`snapshot` reckons them once: raw["quiet"]) - [] where none were reckoned."""
    return (raw.get("quiet") or {}).get("all") or []


def pauses_said(quiet: dict, now: datetime) -> dict:
    """C-735 - ONE LINE for the page: what of TODAY (the day of `now`) counts in no wait.
    {"today_h": hours of today that count in no wait, "pauses": how many pauses lie in today, "off_h": of them the
    hours the PC was off or asleep (inside a pause or not), "open": a pause stands now, "said": the line ('' on a day
    without any), "periods": [{"kind": "pause" | "off", "from", "to", "hours"}] of today, oldest first}."""
    midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)

    def today(periods) -> List[tuple]:
        return [(max(start, midnight), min(end, now)) for start, end in periods if end > midnight and start < now]

    def hours(periods) -> float:
        return sum((end - start).total_seconds() for start, end in periods) / 3600.0

    pauses, off, both = today(quiet.get("pauses") or []), today(quiet.get("off") or []), today(quiet.get("all") or [])
    periods = sorted([{"kind": "pause", "from": iso(start), "to": iso(end), "hours": round((end - start).total_seconds() / 3600.0, 2)}
                      for start, end in pauses]
                     + [{"kind": "off", "from": iso(start), "to": iso(end), "hours": round((end - start).total_seconds() / 3600.0, 2)}
                        for start, end in off], key=lambda entry: (entry["from"], entry["kind"]))
    out = {"today_h": round(hours(both), 2), "pauses": len(pauses), "off_h": round(hours(off), 2),
           "open": bool(quiet.get("open")), "said": "", "periods": periods}
    if not both:
        return out
    paused, outside = hours(pauses), max(0.0, hours(both) - hours(pauses))
    said = (f"paused today: {paused:.1f} h ({len(pauses)} pause{'s' if len(pauses) != 1 else ''}"
            + (", one stands now" if out["open"] else "") + ")") if pauses else "no pause today"
    if outside > 0.005:
        said += f", and {outside:.1f} h more with the PC off or asleep outside {'them' if pauses else 'any pause'}"
    said += " - not counted in any wait"
    if off:
        said += (". The PC was off or asleep (no event of any role for more than "
                 f"{OFF_GAP_S // 60} minutes): "
                 + ", ".join(f"{start.strftime('%H:%M')}-{end.strftime('%H:%M')}" for start, end in off))
    out["said"] = said + "."
    return out


def iso(stamp: Optional[datetime]) -> str:
    return "" if stamp is None else stamp.replace(microsecond=0).isoformat()


def load(root) -> dict:
    """Every file the dashboard reads, as it is at this moment."""
    root = Path(root)
    swarm = root / "swarm"
    tasks = read_json(swarm / "TASKS.json", {}) or {}
    jobs = read_json(swarm / "JOBS.json", {}) or {}
    stop = read_bytes(swarm / "STOP.txt")
    timed = read_json(swarm / "RUNNING.json", None)
    history = read_lines(root / "results" / "history.jsonl")
    return {
        "heartbeat": read_json(swarm / "HEARTBEAT.json", {}) or {},
        "tasks": [task for task in tasks.get("tasks", []) if isinstance(task, dict)] if isinstance(tasks, dict) else [],
        "jobs": jobs.get("jobs", {}) if isinstance(jobs, dict) else {},
        "ended": jobs.get("ended", []) if isinstance(jobs, dict) else [],
        "running": timed,
        "progress": read_json(swarm / "PROGRESS.json", {}) or {},
        "stop": stop.decode("utf-8", errors="replace").strip() if stop else "",
        "events": read_lines(swarm / "EVENTS.jsonl"),
        "floor": read_json(root / "results" / "floor.json", None),
        "history": history,
        "features": read_json(root / "results" / "features.json", None),
        "auto": {name: read_json(root / "results" / "auto" / name, None) for name, _said in AUTO_ROWS},
        "quick_runs": quick_runs_since(root, history),
        "live_run": running_run(root, jobs.get("jobs", {}) if isinstance(jobs, dict) else {}),
        "live_runs": running_runs(root, jobs.get("jobs", {}) if isinstance(jobs, dict) else {},
                                  since=str(timed.get("started") or "") if isinstance(timed, dict) else ""),
    }


# --------------------------------------------------------------------------------------------- the run that is going
_scores_seen: Dict[str, tuple] = {}     # path of a score.json -> ((time of its last write, its size), what was picked)


def _picked_score(path) -> Optional[dict]:
    """The numbers of one judged row (results/runs/<run>/<row>/score.json), None while the file is not there. The
    file is read once: it is opened again only when its time or its size has changed."""
    try:
        status = os.stat(path)
    except OSError:
        return None
    stamp = (status.st_mtime_ns, status.st_size)
    seen = _scores_seen.get(str(path))
    if seen is not None and seen[0] == stamp:
        return seen[1]
    score = read_json(path, None)
    picked = None
    if isinstance(score, dict):
        picked = {"score": score.get("score"), "routed_pct": score.get("routed_pct"), "placed_pct": score.get("placed_pct"),
                  "drc_errors": score.get("drc_errors"), "hard_breaks": score.get("hard_rule_breaks"),
                  "time_s": score.get("time_s"), "invalid": [str(reason) for reason in score.get("invalid") or []]}
    _scores_seen[str(path)] = (stamp, picked)
    return picked


STALE_RUN_S = 3 * 3600          # nothing written in a run's folder for this long: what an interrupted run left behind, no run
_summaries_seen: Dict[str, tuple] = {}  # path of a summary.json -> ((time of its last write, its size), what was picked)


def _picked_summary(path) -> Optional[dict]:
    """What the quick set's trend needs of one run's summary.json - {"time", "label", "rows": {row: its numbers}} of
    the rows that left a result -, read once: the file is opened again only when its time or its size has changed."""
    try:
        status = os.stat(path)
    except OSError:
        return None
    stamp = (status.st_mtime_ns, status.st_size)
    seen = _summaries_seen.get(str(path))
    if seen is not None and seen[0] == stamp:
        return seen[1]
    summary = read_json(path, None)
    picked = None
    if isinstance(summary, dict) and isinstance(summary.get("rows"), list):
        rows = {str(row.get("row")): {"score": row.get("score"), "routed_pct": row.get("routed_pct"), "drc_errors": row.get("drc_errors"),
                                      "hard_breaks": row.get("hard_rule_breaks")}
                for row in summary["rows"] if isinstance(row, dict) and row.get("row") and not row.get("missing")}
        info = read_json(os.path.join(os.path.dirname(str(path)), "run.json"), None)     # the rows the run was ASKED for: a summary
        asked = [str(name) for name in (info.get("rows") or [])] if isinstance(info, dict) else []     # lists all of the benchmark's
        picked = {"time": str(summary.get("time") or ""), "label": str(summary.get("label") or ""), "rows": rows,
                  "asked": asked or sorted(rows)}
    _summaries_seen[str(path)] = (stamp, picked)
    return picked


def quick_runs_since(root, history: List[dict]) -> List[dict]:
    """THE QUICK SET's RUNS THAT NO COMPARISON HOLDS (the owner's order no. 31: the trend stood still at the last line
    of results/history.jsonl while the quick set ran on - since D-080 a quick run is held against the tree's boards
    BYTE FOR BYTE and writes no comparison). The runs of results/runs that ended (summary.json) after the newest quick
    comparison, were asked for exactly the quick set's rows (their run.json) and are no run a comparison names ->
    [{"time", "label", "run", "asked": the rows, "rows": {row: numbers} of those that left a result}], oldest first. Only
    summaries written after that comparison are opened, each once."""
    quick = [line for line in history if str(line.get("set", "")).lower() == "quick" and _rows_of(line)]
    if not quick:
        return []
    wanted, after = set(_rows_of(quick[-1])), parse_time(quick[-1].get("time"))
    named = {str(line.get("run_id") or "").replace(".rejudged", "") for line in history}
    found = []
    try:
        with os.scandir(Path(root) / "results" / "runs") as scan:
            folders = [(entry.name, entry.path) for entry in scan if entry.is_dir()]
    except OSError:
        return []
    for name, folder in folders:
        if name.replace(".rejudged", "") in named:
            continue
        path = os.path.join(folder, "summary.json")
        try:
            written = os.stat(path).st_mtime
        except OSError:
            continue
        if after is not None and written < after.timestamp():
            continue
        picked = _picked_summary(path)
        if picked and set(picked["asked"]) == wanted:           # the rows it was asked for: one that left no result is a lost row
            found.append(dict(picked, run=name))
    return sorted(found, key=lambda entry: entry["time"])




def _changed_last(folder) -> float:
    """The newest modification time (seconds) of a run's folder: the folder, its run.json, its rows' folders and their logs."""
    try:
        newest = os.stat(folder).st_mtime
        with os.scandir(folder) as scan:
            entries = list(scan)
    except OSError:
        return 0.0
    for entry in entries:
        try:
            newest = max(newest, entry.stat().st_mtime)
        except OSError:
            continue
        if entry.is_dir():
            for name in ("log.txt", "log.pcbx.out"):
                try:
                    newest = max(newest, os.stat(os.path.join(entry.path, name)).st_mtime)
                except OSError:
                    pass
    return newest


def _pid_alive(pid) -> bool:
    """Is the runner that wrote a RUNNING.json still there? Windows is asked for THIS ONE process, the swarm's own runner
    (as tools/swarm.py asks for its jobs); no process is listed."""
    try:
        pid = int(pid)
    except (TypeError, ValueError):
        return False
    if pid <= 0:
        return False
    if os.name != "nt":
        try:
            os.kill(pid, 0)
            return True
        except OSError:
            return False
    try:
        handle = ctypes.windll.kernel32.OpenProcess(0x1000, False, pid)          # PROCESS_QUERY_LIMITED_INFORMATION
        if not handle:
            return False
        try:
            code = ctypes.c_ulong()
            asked = ctypes.windll.kernel32.GetExitCodeProcess(handle, ctypes.byref(code))
            return bool(asked) and code.value == 259                                # STILL_ACTIVE
        finally:
            ctypes.windll.kernel32.CloseHandle(handle)
    except (OSError, AttributeError):
        return False


def _going_in(runs) -> Optional[str]:
    """The folder of the run that is going in one results/runs: the newest that has a run.json and no summary.json (the
    runner writes the summary when a run ends) and in which something was written in the last STALE_RUN_S - a folder
    an interrupted run left behind days ago is no run that is going (the owner's order no. 31, 2026-12-09: the page
    showed `b010_alone_video_place, since Tue 08` for a day and a half)."""
    try:
        with os.scandir(runs) as scan:
            folders = [entry.path for entry in scan if entry.is_dir()]
    except OSError:
        return None
    open_ones = []
    for folder in folders:
        try:
            written = os.stat(os.path.join(folder, "run.json")).st_mtime_ns
        except OSError:
            continue
        if not os.path.exists(os.path.join(folder, "summary.json")):
            open_ones.append((written, folder))
    for _written, folder in sorted(open_ones, reverse=True):     # the newest first: staleness is asked of as few as need be
        if time.time() - _changed_last(folder) <= STALE_RUN_S:
            return folder
    return None


def _run_read(folder) -> Optional[dict]:
    """One run's folder as the page shows it: {"run", "label", "started", "jobs", "try", "engine", "rows_total",
    "rows_judged", "rows": [{"row", "state": judged | no result | running | not yet, and for a judged row its numbers}]},
    the rows in the run's own order."""
    info = read_json(os.path.join(folder, "run.json"), None)
    if not isinstance(info, dict):
        return None
    rows = []
    for row_id in [str(name) for name in info.get("rows") or []]:
        row_folder = os.path.join(folder, row_id)
        picked = _picked_score(os.path.join(row_folder, "score.json"))
        if picked is not None:
            rows.append(dict({"row": row_id, "state": "judged"}, **picked))
        elif os.path.exists(os.path.join(row_folder, "row.json")):
            rows.append({"row": row_id, "state": "no result"})          # the row ended and left no board to judge
        else:
            began = None
            try:
                began = os.stat(row_folder).st_ctime            # when the runner made the row's folder: the row began
            except OSError:
                pass
            rows.append({"row": row_id, "state": "running" if began is not None else "not yet", "began_s": began})
    state = info.get("state") if isinstance(info.get("state"), dict) else {}
    return {"run": str(info.get("run_id") or os.path.basename(folder)), "label": str(info.get("label") or ""),
            "started": str(info.get("started") or ""), "jobs": info.get("jobs"), "try": info.get("try") or "",
            "engine": os.path.basename(str(state.get("engine_source") or "").replace("\\", "/").rstrip("/")),
            "rows_total": len(rows), "rows_judged": sum(1 for row in rows if row["state"] in ("judged", "no result")),
            "rows": rows}


def running_run(root, jobs: dict) -> Optional[dict]:
    """The benchmark run that is going IN THE TREE's results/runs, or None (`_going_in`), while a job of the CHECKER runs
    - a folder an interrupted run left behind is no run that is going. -> `_run_read` without its "engine"."""
    if not any(isinstance(job, dict) and job.get("owner") == "CHECKER" for job in jobs.values()):
        return None
    folder = _going_in(Path(root) / "results" / "runs")
    read = _run_read(folder) if folder else None
    if read is not None:
        read.pop("engine", None)
    return read


def running_runs(root, jobs: dict, since: str = "") -> List[dict]:
    """THE RUNS IN THE CHECKERS' RUNNER ROOTS (work/<CHECKER*>/runner*/results/runs): a night's pairs run side by side,
    each side in a root of its own and each row a run of its own - the tree's results/runs holds none of them. GOING in
    a root is one run at most: the one its RUNNING.json names (the runner's own sign, and its process still there), else
    `_going_in`; never one with a summary or one in which nothing was written for STALE_RUN_S. `since` (the start of the
    timed run that is on): the runs of these roots that started after it and HAVE ENDED come too, so a night's pairs
    stay on the page as they end. Only while a job of a checker runs.
    -> [`_run_read` + {"root": the runner root's name, "side": off | on | v1.0.0 | the engine's name, "going"}], by root."""
    if not any(isinstance(job, dict) and str(job.get("owner", "")).startswith("CHECKER") for job in jobs.values()):
        return []
    found = []
    for role in ROLES:
        if not role.startswith("CHECKER"):
            continue
        try:
            with os.scandir(Path(root) / "work" / role) as scan:
                runners = sorted(entry.path for entry in scan if entry.is_dir() and entry.name.startswith("runner"))
        except OSError:
            continue
        for runner in runners:
            runs = os.path.join(runner, "results", "runs")
            named = read_json(os.path.join(runs, "RUNNING.json"), None)
            going = None
            if isinstance(named, dict) and named.get("run_id"):
                going = os.path.join(runs, str(named["run_id"]))
                if (not os.path.isfile(os.path.join(going, "run.json")) or os.path.exists(os.path.join(going, "summary.json"))
                        or time.time() - _changed_last(going) > STALE_RUN_S
                        or ("pid" in named and not _pid_alive(named.get("pid")))):       # a runner that was ended left its sign behind
                    going = None
            elif named is None:
                going = _going_in(runs)
            folders = [going] if going else []
            began = parse_time(since) if since else None
            if began is not None:                               # what of THIS timed run has ended in this root: a root keeps
                ended = []                                      # every night's runs - a summary written before the run began
                try:                                            # is not opened (one stat a folder, BUILDER-C's reading)
                    with os.scandir(runs) as scan:
                        for entry in scan:
                            if not entry.is_dir() or entry.path == going:
                                continue
                            try:
                                if os.stat(os.path.join(entry.path, "summary.json")).st_mtime >= began.timestamp():
                                    ended.append(entry.path)
                            except OSError:
                                continue
                except OSError:
                    ended = []
                folders = sorted(ended) + folders
            for folder in folders:
                read = _run_read(folder)
                if read is None or (folder != going and str(read.get("started") or "") < since):
                    continue
                engine = read.get("engine") or ""
                side = ("v1.0.0" if engine.startswith("v1.") else "on" if read.get("try") else
                        "off" if re.fullmatch(r"v_[a-z0-9]+", engine) or not engine else engine)
                found.append(dict(read, root=os.path.basename(runner), side=side, going=folder == going))
    return found


# --------------------------------------------------------------------------------------------- the PC: totals only
class _MemoryStatus(ctypes.Structure):
    _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong), ("ullTotalPhys", ctypes.c_ulonglong),
                ("ullAvailPhys", ctypes.c_ulonglong), ("ullTotalPageFile", ctypes.c_ulonglong),
                ("ullAvailPageFile", ctypes.c_ulonglong), ("ullTotalVirtual", ctypes.c_ulonglong),
                ("ullAvailVirtual", ctypes.c_ulonglong), ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]


_cpu_before = None              # (idle, busy + idle) of the look before: the CPU share is the step between two looks
CPU_FIRST_LOOK_S = 0.3          # the very first look has no look before it: it measures over this short time once


def _cpu_times():
    """(idle, total) processor time of the whole PC in 100 ns units, asked of Windows (GetSystemTimes) - or None."""
    if os.name != "nt":
        return None
    idle, kernel, user = ctypes.c_ulonglong(), ctypes.c_ulonglong(), ctypes.c_ulonglong()
    if not ctypes.windll.kernel32.GetSystemTimes(ctypes.byref(idle), ctypes.byref(kernel), ctypes.byref(user)):
        return None
    return idle.value, kernel.value + user.value           # the kernel time holds the idle time


def pc_totals() -> dict:
    """CPU, memory and the working drive of the PC as TOTALS: {"cpu_percent", "ram_percent", "ram_used_gb",
    "ram_total_gb", "disk_percent" (used), "disk_free_gb", "disk_total_gb"}; a value
    that cannot be asked is None. The CPU share is measured between this look and the one before it (the page's
    10 s); the first look of a server measures over CPU_FIRST_LOOK_S once. No process is listed and no program is
    named."""
    global _cpu_before
    out = {"cpu_percent": None, "ram_percent": None, "ram_used_gb": None, "ram_total_gb": None,
           "disk_percent": None, "disk_free_gb": None, "disk_total_gb": None}
    try:                                                  # the drive the swarm works on, as totals (it stood at zero
        import shutil                                     # free for twenty minutes on 2026-12-10: jobs came out red)
        drive = shutil.disk_usage(Path(__file__).resolve().anchor)
        out.update(disk_percent=round(100.0 * drive.used / drive.total, 1) if drive.total else None,
                   disk_free_gb=round(drive.free / 2 ** 30, 1), disk_total_gb=round(drive.total / 2 ** 30, 1))
    except (OSError, ValueError):
        pass
    if os.name != "nt":
        return out
    try:
        status = _MemoryStatus()
        status.dwLength = ctypes.sizeof(_MemoryStatus)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
            total, free = status.ullTotalPhys, status.ullAvailPhys
            out.update(ram_percent=round(100.0 * (total - free) / total, 1) if total else None,
                       ram_used_gb=round((total - free) / 2 ** 30, 1), ram_total_gb=round(total / 2 ** 30, 1))
        if _cpu_before is None:
            _cpu_before = _cpu_times()
            time.sleep(CPU_FIRST_LOOK_S)
        now = _cpu_times()
        if now is not None and _cpu_before is not None and now[1] > _cpu_before[1]:
            idle, total = now[0] - _cpu_before[0], now[1] - _cpu_before[1]
            out["cpu_percent"] = round(max(0.0, min(100.0, 100.0 * (total - idle) / total)), 1)
        if now is not None:
            _cpu_before = now
    except (OSError, AttributeError, ValueError):
        pass
    return out


# --------------------------------------------------------------------------------------------- the refresher's sign of life
def refresher(root, now: datetime, remember: bool = True) -> dict:
    """Is the owner's refresher running? ONLY the modification times of its two files are asked (os.stat).
    -> {"log_changed", "state_changed" (ISO or ""), "age_s", "period_s" (measured, or None), "steps", "running":
    True | False | None (None: not measurable yet), "said"}. The times at which the log was seen to change are kept
    in the dashboard's own folder; `remember=False` asks without noting anything."""
    folder = Path(root) / "swarm" / "refresher"
    times = {}
    for name in ("refresher.log", "state.json"):
        try:
            times[name] = os.stat(folder / name).st_mtime
        except OSError:
            times[name] = None
    seen_file = own_folder(root) / "refresher_seen.json"
    seen = read_json(seen_file, [])
    seen = [float(value) for value in seen if isinstance(value, (int, float))] if isinstance(seen, list) else []
    log_time = times["refresher.log"]
    if log_time is not None and (not seen or abs(seen[-1] - log_time) > 0.5):
        seen = (seen + [log_time])[-REFRESHER_SEEN_KEPT:]
        if remember:
            try:
                seen_file.parent.mkdir(parents=True, exist_ok=True)
                seen_file.write_text(json.dumps(seen), encoding="utf-8")
            except OSError:
                pass
    steps = sorted(b - a for a, b in zip(seen, seen[1:]) if b - a > 1.0)
    period = steps[len(steps) // 2] if len(steps) >= REFRESHER_MIN_STEPS else None
    out = {"log_changed": iso(datetime.fromtimestamp(log_time).astimezone()) if log_time else "",
           "state_changed": iso(datetime.fromtimestamp(times["state.json"]).astimezone()) if times["state.json"] else "",
           "age_s": None, "period_s": round(period, 1) if period else None, "steps": len(steps), "running": None}
    if log_time is None:
        out.update(running=False, said="its log swarm/refresher/refresher.log is not there")
        return out
    age = now.timestamp() - log_time
    out["age_s"] = round(age, 1)
    if period is None:
        out["said"] = (f"its log last changed {said_age(age)} ago; the script's period is not measured yet "
                       f"({len(steps)} of {REFRESHER_MIN_STEPS} steps seen)")
    elif age > REFRESHER_LATE_FACTOR * period:
        out.update(running=False, said=f"its log has not changed for {said_age(age)}; it changes every "
                                       f"{said_age(period)} when the script runs (measured over {len(steps)} steps)")
    else:
        out.update(running=True, said=f"its log changed {said_age(age)} ago (it changes every {said_age(period)})")
    return out


def said_age(seconds: Optional[float]) -> str:
    if seconds is None:
        return "?"
    seconds = max(0.0, float(seconds))
    if seconds < 90:
        return f"{seconds:.0f} s"
    if seconds < 5400:
        return f"{seconds / 60:.0f} min"
    if seconds < 48 * 3600:
        return f"{seconds / 3600:.1f} h"
    return f"{seconds / 86400:.1f} days"


def said_wait(seconds: Optional[float]) -> str:
    """A wait as the owner reads it: `55 min`, `1 h 40`, `11 h 05`."""
    if seconds is None:
        return "?"
    minutes = int(max(0.0, float(seconds)) // 60)
    return f"{minutes} min" if minutes < 60 else f"{minutes // 60} h {minutes % 60:02d}"


# --------------------------------------------------------------------------------------------- jobs
def job_progress(log_path) -> Optional[dict]:
    """The last `PROGRESS <done>/<total> <unit>` line of a job's log -> {"done", "total", "unit", "percent"}."""
    found = re.findall(r"(?m)^PROGRESS\s+(\d+)\s*/\s*(\d+)[ \t]*([^\r\n]*)", read_tail(log_path))
    if not found:
        return None
    done, total, unit = int(found[-1][0]), int(found[-1][1]), found[-1][2].strip()
    return {"done": done, "total": total, "unit": unit, "percent": round(100.0 * done / total, 1) if total else None}


def jobs_now(raw: dict, now: datetime) -> List[dict]:
    """The running jobs, oldest first: owner, task, since when, expected end and whether it is past, progress."""
    out = []
    for job_id, job in sorted(raw["jobs"].items(), key=lambda item: str(item[1].get("started", ""))):
        expected, started = parse_time(job.get("expected_end")), parse_time(job.get("started"))
        running_s = seconds_between(job.get("started"), now, _quiet(raw))
        late_s = (now - expected).total_seconds() if expected is not None else None
        if late_s is not None and started is not None and running_s is not None and _quiet(raw):
            late_s = running_s - (expected - started).total_seconds()      # C-735: what a pause took of its time is no lateness
        out.append({"job": job_id, "owner": job.get("owner", ""), "name": job.get("name", ""), "task": job.get("task", ""),
                    "started": job.get("started", ""), "running_s": round(running_s) if running_s is not None else None,
                    "expected_end": job.get("expected_end", ""), "expect_s": job.get("expect_s") or None,
                    "late_s": round(late_s) if late_s is not None and late_s > 0 else 0,
                    "timed": bool(job.get("timed")), "progress": job_progress(job.get("log", ""))})
    return out


# --------------------------------------------------------------------------------------------- live work
def live(raw: dict, now: datetime) -> dict:
    """Each role's state, task, heartbeat age, its running jobs, and why it waits."""
    jobs = jobs_now(raw, now)
    timed = raw["running"] if isinstance(raw["running"], dict) else None
    waiting_tasks: Dict[str, List[dict]] = {}
    for task in raw["tasks"]:
        wait = task.get("waiting") or {}
        if wait.get("what") == "verification":
            waiting_tasks.setdefault(task.get("owner") or task.get("role"), []).append(task)
    roles = []
    for role in ROLES:
        beat = raw["heartbeat"].get(role) or {}
        age = seconds_between(beat.get("time"), now)
        state = beat.get("state") or "no heartbeat yet"
        waits_for = (beat.get("waits_for") or "").upper()
        why = ""
        if state == "waiting":
            why = "waits for " + WAITS_SAID.get(waits_for, waits_for or "something it did not name")
            if waits_for == "PC" and timed:
                why += f": {timed.get('label', '')}"
            elif waits_for == "STAMP" and waiting_tasks.get(role):
                oldest = min(waiting_tasks[role], key=lambda task: str(task["waiting"].get("since", "")))
                why += f": {oldest['id']} waits for {oldest['waiting'].get('for', '?')} since " \
                       f"{said_age(seconds_between(oldest['waiting'].get('since'), now, _quiet(raw)))}"
        elif state == "stopped":
            why = "stopped (a pause, or a new chat is being started)"
        progress = beat.get("progress") if isinstance(beat.get("progress"), dict) else None
        roles.append({
            "role": role, "state": state, "waits_for": waits_for, "why": why, "task": str(beat.get("task") or ""),
            "task_id": beat.get("task_id") or "", "heartbeat": beat.get("time") or "",
            "heartbeat_age_s": round(age) if age is not None else None,
            "silent": bool(age is not None and age > SILENT_S and state != "stopped"),
            "state_since_s": _rounded(seconds_between(beat.get("since"), now, _quiet(raw))),      # (C-735: no pause in it)
            "chat_started": beat.get("chat_started") or "", "chats": beat.get("chats") or 0,
            "progress": progress, "eta": beat.get("eta") or "",
            "jobs": [job for job in jobs if job["owner"] == role]})
    return {"roles": roles, "jobs": jobs, "pc": pc_totals(),
            "timed_run": {"label": timed.get("label", ""), "by": timed.get("by", ""), "started": timed.get("started", ""),
                          "expected_end": timed.get("expected_end", ""), "expect_s": timed.get("expect_s") or None,
                          "running_s": _rounded(seconds_between(timed.get("started"), now, _quiet(raw)))} if timed else None,
            "stop": raw["stop"]}


def _rounded(value: Optional[float]) -> Optional[int]:
    return None if value is None else int(round(value))


# --------------------------------------------------------------------------------------------- the verification queue
def _auto_rows(document) -> List[dict]:
    """The rows of results/auto/alone.json or night_plan.json as [{"row": name, "tasks": [task ids]}] - read
    forgivingly, because bench/auto.py is written after this reader (K-031, K-033): a document {"rows": [...]} or a
    bare list; an entry {"row": "<board>.<stage>", "tasks": ["B-303", ...]} (also "task": one id, or "candidates":
    the ids) or the row's name alone; or {"rows": {"<row>": {...}}}. Whatever else stands there is no row."""
    listed = document.get("rows") if isinstance(document, dict) else document
    if isinstance(listed, dict):
        listed = [dict(entry if isinstance(entry, dict) else {}, row=name) for name, entry in listed.items()]
    rows = []
    for entry in listed if isinstance(listed, list) else []:
        if isinstance(entry, str):
            entry = {"row": entry}
        if not isinstance(entry, dict) or not entry.get("row"):
            continue
        named = entry.get("tasks") or entry.get("candidates") or entry.get("task") or []
        named = [named] if isinstance(named, str) else named if isinstance(named, list) else []
        rows.append({"row": str(entry["row"]), "tasks": [str(task) for task in named]})
    return rows


def _names_the_task(label: str, task_id: str) -> bool:
    """Does a timed run's label name this task? `second window: c613 (tinytapeout_rp2040.route), b303 (...)` names
    C-613 and B-303 - with or without the hyphen, in either case, never as a part of a longer number."""
    head, _hyphen, number = task_id.partition("-")
    if not head or not number:
        return False
    return re.search(rf"(?<![A-Za-z0-9]){re.escape(head)}-?{re.escape(number)}(?![A-Za-z0-9])", label, flags=re.IGNORECASE) is not None


def waits_for_what(task: dict, raw: dict) -> str:
    """WHAT a task that waits for its verdict waits for, where the swarm's files say it (module text) - '' where
    they say nothing: then it waits for its checker's reading and no file knows more."""
    task_id = str(task.get("id", ""))
    said = []
    timed = raw["running"] if isinstance(raw.get("running"), dict) else None
    label = str(timed.get("label", "")) if timed else ""
    if timed and _names_the_task(label, task_id):
        said.append(f"its rows run now - the timed run that is on: {label[:160]}")
    for name, word in AUTO_ROWS:
        rows = [entry["row"] for entry in _auto_rows((raw.get("auto") or {}).get(name)) if task_id in entry["tasks"]]
        if rows:
            more = f" and {len(rows) - AUTO_ROWS_SHOWN} more" if len(rows) > AUTO_ROWS_SHOWN else ""
            said.append(f"{word}: {', '.join(rows[:AUTO_ROWS_SHOWN])}{more} (results/auto/{name})")
    if timed and not said:
        said.append(f"the PC - a timed run has it alone: {label[:160]}")
    return "; ".join(said)


def queue(raw: dict, now: datetime) -> List[dict]:
    """What waits for whom, oldest first. The age counts from `waiting.since` - the moment the task started to wait
    for THIS (a stamp, a move, a repair) -, not from its first `done`. A task that waits for its VERDICT has a
    `level`: 'amber' from WAIT_AMBER_S, 'red' from WAIT_RED_S (D-080), and `for_what`: what it waits for where the
    files say it (`waits_for_what`); a stamped task that waits for its move and a failed one that waits for its
    repair have neither."""
    out = []
    for task in raw["tasks"]:
        wait = task.get("waiting") or {}
        if not wait:
            continue
        what = wait.get("what", "")
        verdict = (task.get("verified") or {}) if what == "repair" else {}
        age = seconds_between(wait.get("since"), now, _quiet(raw))        # C-735: a pause and the PC's off hours are no wait
        level = ""
        if what == "verification" and age is not None:
            level = "red" if age >= WAIT_RED_S else "amber" if age >= WAIT_AMBER_S else ""
        out.append({"id": task.get("id", ""), "title": task.get("title", ""), "owner": task.get("owner") or task.get("role", ""),
                    "stakes": task.get("stakes", ""), "status": task.get("status", ""), "waits_for": wait.get("for", ""),
                    "what": what, "said": WAITING_SAID.get(what, what), "since": wait.get("since", ""),
                    "age_s": _rounded(age), "age_said": said_wait(age), "level": level,
                    "for_what": waits_for_what(task, raw) if what == "verification" else "",
                    "taken_by": str((task.get("verifying") or {}).get("by") or ""),       # the checker that took it (order no. 19)
                    "failed_by": verdict.get("by", ""), "failed_note": str(verdict.get("note", ""))[:300]})
    out.sort(key=lambda entry: str(entry["since"]))
    return out


def verdict_figures(raw: dict, now: datetime) -> dict:
    """ONE LINE OF FIGURES (D-080): the verdicts of the last 24 hours, from the task records' history - each
    `verified ...` against the `done` before it: {"span_h", "verdicts", "passes", "fails", "median_s", "longest_s",
    "longest_task", "over_limit": how many waited longer than WAIT_RED_S, "limit_s", "said": the line}."""
    waited = []
    for task in raw["tasks"]:
        done_at = None
        for event in task.get("history") or []:
            if not isinstance(event, dict):
                continue
            name, stamp = str(event.get("event", "")), parse_time(event.get("time"))
            if stamp is None:
                continue
            if name == "done":
                done_at = stamp
            elif name.startswith("verified") and done_at is not None and 0 <= (now - stamp).total_seconds() <= FIGURES_SPAN_S:
                waited.append((max(0.0, seconds_between(done_at, stamp, _quiet(raw)) or 0.0), str(task.get("id", "")), name))
    figures = {"span_h": FIGURES_SPAN_S // 3600, "verdicts": len(waited),
               "passes": sum(1 for _wait, _task, name in waited if name.endswith("pass")),
               "fails": sum(1 for _wait, _task, name in waited if name.endswith("fail")),
               "median_s": None, "longest_s": None, "longest_task": "", "over_limit": 0, "limit_s": WAIT_RED_S}
    if not waited:
        figures["said"] = f"The last {figures['span_h']} hours: no verdict."
        return figures
    ordered = sorted(wait for wait, _task, _name in waited)
    middle = len(ordered) // 2
    median = ordered[middle] if len(ordered) % 2 else (ordered[middle - 1] + ordered[middle]) / 2.0
    longest, longest_task, _name = max(waited, key=lambda entry: entry[0])
    over = sum(1 for wait in ordered if wait > WAIT_RED_S)
    figures.update(median_s=_rounded(median), longest_s=_rounded(longest), longest_task=longest_task, over_limit=over)
    figures["said"] = (f"The last {figures['span_h']} hours: {len(waited)} verdict{'s' if len(waited) != 1 else ''} "
                       f"({figures['passes']} pass, {figures['fails']} fail) - median wait {said_wait(median)}, longest "
                       f"{said_wait(longest)} ({longest_task}), {over} over {said_wait(WAIT_RED_S)}.")
    return figures


def switch_waits(raw: dict, now: datetime) -> List[dict]:
    """The tasks whose code is in the tree while their switch is not kept yet (`switch_waits` {switch, since, for} in
    the record - the two-part stamp of D-080), oldest first. They stand APART from the queue: no waiting task."""
    out = []
    for task in raw["tasks"]:
        held = task.get("switch_waits")
        if not isinstance(held, dict) or not held:
            continue
        rows = held.get("for")
        rows = ", ".join(str(row) for row in rows) if isinstance(rows, (list, tuple)) else str(rows or "")
        out.append({"id": task.get("id", ""), "title": task.get("title", ""), "owner": task.get("owner") or task.get("role", ""),
                    "status": task.get("status", ""), "switch": str(held.get("switch") or task.get("switch") or ""),
                    "since": held.get("since", ""), "age_s": _rounded(seconds_between(held.get("since"), now, _quiet(raw))),
                    "rows": rows, "said": f"switch waits for {rows or 'its rows'}"})
    out.sort(key=lambda entry: str(entry["since"]))
    return out


# --------------------------------------------------------------------------------------------- the bookmarks
MARK_ORDER = ("repair", "verdict", "verify", "read", "move", "work", "switch")     # the order of a worker's bookmarks
MARK_LINE = 260                 # a line of a bookmark's detail is cut here: the detail is read at a glance


def _cut(words, size: int = MARK_LINE) -> str:
    words = " ".join(str(words or "").split())
    return words if len(words) <= size else words[:size - 1].rstrip() + "…"


def _for_short(for_what: str) -> str:
    """What a record waits for with the timed run's NAME in place of its whole label (`NIGHT 3`, not three lines)."""
    return re.sub(r"(the timed run that is on|a timed run has it alone): ([^:;]*)[^;]*",
                  lambda found: f"{found.group(1)} ({found.group(2).split('(')[0].strip()[:40]})", for_what or "")


def marks(raw: dict, now: datetime, queue_part: List[dict], switch_part: List[dict]) -> Dict[str, List[dict]]:
    """THE BOOKMARKS UNDER EACH WORKER (the owner's order no. 32 of 2026-12-09: instead of the verification queue and the
    switch list, 'a bunch of bookmarks under each worker, going to detail only when clicked'). {role: [bookmark]}, a
    bookmark {"kind", "id", "label", "age_said", "level", "head": the task's title, "lines": its detail, a few short
    lines}. The kinds: `work` a task the role has claimed; `repair` its record failed a check; `verdict` its record
    waits for its verdict (`level` amber from an hour, red from an hour and a half - D-080; the age without the
    pauses); `verify` a record a checker has taken; `read` a small record that waits for the coordinator's reading;
    `move` its record is stamped and not yet in the tree; `switch` its record is in the tree and its switch waits for
    its rows. Made from the very `queue` and `switch_waits` of this snapshot: a bookmark and they cannot say two things."""
    out: Dict[str, List[dict]] = {role: [] for role in ROLES}

    def add(role, kind, entry_id, age_said, level, head, lines):
        if role in out:
            out[role].append({"kind": kind, "id": entry_id, "label": entry_id, "age_said": age_said, "level": level,
                              "head": _cut(head, 200), "lines": [_cut(line) for line in lines if line]})

    for task in raw["tasks"]:
        if task.get("status") == "claimed" and task.get("owner") in out:
            used = seconds_between(task.get("claimed_at"), now, _quiet(raw))
            add(task["owner"], "work", str(task.get("id", "")), "", "", task.get("title", ""),
                [f"claimed {said_age(used)} ago" if used is not None else "claimed",
                 " · ".join(part for part in (str(task.get("phase") or ""), str(task.get("kind") or ""),
                                              "size " + str(task.get("size")) if task.get("size") else "",
                                              "stakes " + str(task.get("stakes")) if task.get("stakes") else "") if part)])
    for entry in queue_part:
        since = f"since {entry['since'][11:16]} · {entry['age_said']} (pauses not counted)" if entry.get("since") else ""
        if entry["what"] == "verification":
            taken = entry.get("taken_by") or ""
            small = entry.get("waits_for") not in ("CHECKERS",) + tuple(role for role in ROLES if role.startswith("CHECKER"))
            whom = (f"taken by {taken}" if taken else f"a small record: {entry.get('waits_for') or 'another role'} reads it" if small
                    else "free - no checker has taken it yet")
            lines = [f"waits for its verdict - {whom}", since, ("for " + _for_short(entry["for_what"])) if entry.get("for_what") else ""]
            add(entry["owner"], "verdict", entry["id"], entry["age_said"], entry["level"], entry["title"], lines)
            if taken:
                add(taken, "verify", entry["id"], entry["age_said"], entry["level"], entry["title"],
                    [f"{entry['owner']}'s record ({entry['stakes']}) - taken to verify", since])
            elif small:
                add("COORDINATOR", "read", entry["id"], entry["age_said"], entry["level"], entry["title"],
                    [f"{entry['owner']}'s small record waits for {entry.get('waits_for') or 'another role'} - the coordinator's "
                     f"cross-check where its card names nobody else (D-083)", since])
        elif entry["what"] == "repair":
            add(entry["owner"], "repair", entry["id"], entry["age_said"], "", entry["title"],
                [f"failed a check by {entry.get('failed_by') or '?'} - waits for its repair", since, entry.get("failed_note", "")])
        elif entry["what"] == "move":
            add(entry["owner"], "move", entry["id"], entry["age_said"], "", entry["title"],
                ["stamped - waits for its move into the tree", since])
    for entry in switch_part:
        add(entry["owner"], "switch", entry["id"], "", "", entry["title"],
            [f"the switch {entry['switch']} is off: the code is in the tree since {said_age(entry['age_s'])}",
             "it waits for " + (entry.get("rows") or "its rows")])
    for role in out:
        out[role].sort(key=lambda mark: MARK_ORDER.index(mark["kind"]))        # (a stable sort: the oldest wait first)
    return out


# --------------------------------------------------------------------------------------------- the overview
def overview(raw: dict, now: datetime) -> dict:
    """v2 overall % and per feature, the items behind them, the five days with today's position."""
    progress = raw["progress"]
    by_id = {task.get("id"): task for task in raw["tasks"]}
    phases = []
    for phase in progress.get("phases", []):
        items = []
        counts = {"complete": 0, "verified": 0, "done": 0, "failed": 0, "claimed": 0, "todo": 0, "closed": 0}
        for item in phase.get("items", []):
            linked = [by_id[task_id] for task_id in item.get("task_ids", []) if task_id in by_id]
            for task in linked:
                counts[task.get("status", "todo")] = counts.get(task.get("status", "todo"), 0) + 1
            items.append({"id": item.get("id", ""), "text": item.get("text", ""), "state": item.get("state", "todo"),
                          "tasks_total": item.get("tasks_total", len(linked)), "tasks_complete": item.get("tasks_complete", 0),
                          "tasks": [{"id": task.get("id"), "status": task.get("status"), "role": task.get("role"),
                                     "title": str(task.get("title", ""))[:140]} for task in linked]})
        phases.append({"id": phase.get("id", ""), "name": phase.get("name", ""), "weight": phase.get("weight", 0),
                       "owner": phase.get("owner", ""), "percent": phase.get("percent", 0.0),
                       "percent_tasks": phase.get("percent_tasks", 0.0), "status": phase.get("status", "todo"),
                       "items_done": phase.get("items_done", 0), "items_total": phase.get("items_total", len(items)),
                       "feature": phase.get("id") in FEATURES, "tasks": counts, "items": items})
    started, planned_end = parse_time(progress.get("started")), parse_time(progress.get("planned_end"))
    fraction = None
    if started is not None and planned_end is not None and planned_end > started:
        fraction = max(0.0, min(1.0, (now - started).total_seconds() / (planned_end - started).total_seconds()))
    today = now.date().isoformat()
    days = [{"day": day.get("day"), "date": day.get("date", ""), "plan": day.get("plan", ""),
             "today": day.get("date") == today} for day in progress.get("days", [])]
    return {"title": progress.get("title", "pcbx v2"), "overall_percent": progress.get("overall_percent", 0.0),
            "overall_percent_tasks": progress.get("overall_percent_tasks", 0.0),
            "items_done": progress.get("items_done", 0), "items_total": progress.get("items_total", 0),
            "updated": progress.get("updated", ""), "phases": phases,
            "timeline": {"started": iso(started), "planned_end": iso(planned_end), "now_fraction": fraction, "days": days}}


# --------------------------------------------------------------------------------------------- the benchmark
def _worse_without_a_band(base: Optional[dict], last: Optional[dict]) -> str:
    """Why `last` is worse than the floor's `base` by a measure that has NO band - or "" where it is not, or cannot
    be said. D-033 (2026-12-07; knowledge/research/measures.md): hard-rule breaks and DRC errors, EACH FOR ITSELF -
    one more of either is worse, and a gain on the one never buys back a loss on the other (a row with a hard-rule
    break less and a DRC error more IS worse: the lexical reading of D-022 called it better). Both are named where
    both are worse. A measure that cannot be read on one side says nothing."""
    if not isinstance(base, dict) or not isinstance(last, dict):
        return ""
    found = []
    for key, word in (("hard_breaks", "hard-rule breaks"), ("drc_errors", "DRC errors")):
        if _is_number(base.get(key)) and _is_number(last.get(key)) and last[key] > base[key]:
            found.append(f"{word}: {last[key]} against {base[key]} of the floor")
    return "; ".join(found)


def benchmark(raw: dict) -> dict:
    """Score per row against v1.0.0's floor, the quick set over time, each feature test, the run that is going -
    "not yet" while the CHECKER's files are missing. A row is BELOW THE FLOOR when the newest comparison that holds
    it says so (`below_floor` of its line in results/history.jsonl: the CHECKER's verdict by bench/floor.py - D-033:
    any of hard-rule breaks, DRC errors and routed % worse, routed % beyond its measured band). That verdict is NEVER
    overruled here: a row the comparison calls above the floor or the same is shown so. A row whose SCORE fell beyond
    its band while the three hold is named by the comparison (`score_fell` of the line) and shown so - named, no
    verdict. The page's own rule (_worse_without_a_band: more hard-rule breaks or more DRC errors, each for itself -
    for these two there is no band) speaks only where the comparison left a row `not compared`, and for a judged row
    of the run that is going: its verdict on routed % is the CHECKER's comparison, which comes when the run has ended."""
    floor = raw["floor"] if isinstance(raw["floor"], dict) else None
    floor_rows = (floor or {}).get("rows") or {}
    newest: Dict[str, dict] = {}
    compared = 0
    for line in raw["history"]:
        held = _rows_of(line)
        compared += 1 if held else 0
        for row_id, row in held.items():
            if isinstance(row, dict):
                state = ("below" if row_id in (line.get("below_floor") or []) else
                         "above" if row_id in (line.get("above_floor") or []) else
                         "not compared" if row_id in (line.get("not_compared") or []) else "same")
                newest[row_id] = dict(row, _time=line.get("time", ""), _label=line.get("label", ""), _set=line.get("set", ""),
                                      _state=state, _score_fell=row_id in (line.get("score_fell") or []))
    rows = []
    for row_id in sorted(set(floor_rows) | set(newest)):
        base, last = floor_rows.get(row_id), newest.get(row_id)
        below, why = False, ""
        if base and last:
            if last["_state"] == "below":
                below, why = True, "the run's own comparison says so"
            elif last["_state"] == "not compared":              # above / same: the comparison's verdict stands
                why = _worse_without_a_band(base, last)
                below = bool(why)
        no_board = isinstance(base, dict) and base.get("result") is False
        rows.append({"row": row_id, "floor": base, "latest": {key: value for key, value in (last or {}).items() if not key.startswith("_")} or None,
                     "run": (last or {}).get("_label", ""), "time": (last or {}).get("_time", ""), "below": below, "why": why,
                     "state": (last or {}).get("_state", ""), "score_fell": bool((last or {}).get("_score_fell")),
                     "floor_note": f"v1.0.0 left no valid board: {base.get('why') or 'no reason given'}" if no_board else ""})
    quick = [{"time": line.get("time", ""), "label": line.get("label", ""), "engine": line.get("engine", ""),
              "rows": len(_rows_of(line)), "below_floor": len(line.get("below_floor") or []),
              "above_floor": len(line.get("above_floor") or []), "not_compared": len(line.get("not_compared") or []),
              "score": _mean([row.get("score") for row in _rows_of(line).values() if isinstance(row, dict)])}
             for line in raw["history"] if str(line.get("set", "")).lower() == "quick" and _rows_of(line)]
    for run in raw.get("quick_runs") or []:                    # the quick runs no comparison holds (`quick_runs_since`).
        counts = {"below": 0, "above": 0, "same": 0}          # NO VERDICT is made here: a row whose three numbers are the
        for row_id in run["asked"]:                             # newest comparison's stands as it stood THERE; one whose
            numbers, last = run["rows"].get(row_id), newest.get(row_id) or {}      # numbers moved is below only by the page's
            if numbers is None:                                 # own rule (more DRC errors or hard-rule breaks than the
                continue                                        # floor - no band), else `not compared`; a row that left
            if last and all(numbers.get(key) == last.get(key) for key in ("score", "routed_pct", "drc_errors")):    # no result too
                if last["_state"] in counts:
                    counts[last["_state"]] += 1
            elif _worse_without_a_band(floor_rows.get(row_id), numbers):
                counts["below"] += 1
        held = sum(counts.values())
        quick.append({"time": run["time"], "label": run["label"], "engine": "", "rows": len(run["asked"]),
                      "below_floor": counts["below"], "above_floor": counts["above"], "not_compared": len(run["asked"]) - held,
                      "score": _mean([numbers.get("score") for numbers in run["rows"].values()]), "run": run["run"],
                      "lost": len(run["asked"]) - len(run["rows"]), "uncompared": True})
    running = raw.get("live_run") if isinstance(raw.get("live_run"), dict) else None
    if running is not None:
        running = dict(running, rows=[dict(row) for row in running["rows"]])
        for row in running["rows"]:
            base = floor_rows.get(row["row"])
            row["floor"] = base if isinstance(base, dict) else None
            row["why"] = _worse_without_a_band(base, row) if row["state"] == "judged" else ""
            row["below"] = bool(row["why"])
    sides = []                                                  # the runs in the checkers' runner roots: a night's pairs
    for run in raw.get("live_runs") or []:
        for row in run.get("rows") or []:
            base = floor_rows.get(row["row"]) if isinstance(floor_rows.get(row["row"]), dict) else {}
            sides.append({"run": run.get("run", ""), "root": run.get("root", ""), "side": run.get("side", ""), "row": row["row"],
                          "state": row["state"] if run.get("going") or row["state"] in ("judged", "no result") else "no result",
                          "started": run.get("started", ""), "began_s": row.get("began_s"), "time_s": row.get("time_s"),
                          "routed_pct": row.get("routed_pct"), "drc_errors": row.get("drc_errors"), "score": row.get("score"),
                          "floor_time_s": base.get("time_s"), "floor_routed_pct": base.get("routed_pct")})
    return {"floor": "not yet" if floor is None else {"engine": floor.get("engine", ""), "run": floor.get("run", ""), "rows": len(floor_rows),
                                                      "rows_missing": len(floor.get("rows_missing") or [])},
            "runs": len(raw["history"]), "compared": compared, "rows": rows, "quick": quick,
            "features": feature_tests(raw["features"]), "running": running, "sides": sides}


def feature_tests(document):
    """results/features.json as the page shows it: "not yet", or {"written", "run", "engine", "ok", "features": {F1:
    {"state": pass | fail | could_not_run | no_scenes, "scenes", "negative_scenes", "enough_scenes", "tests": [{"test",
    "what", "expect", "state", "pass": True | False | None, "measure", "detail", "seconds"}]}}}.
    The CHECKER's form (bench/features/run.py): a feature is {"state", "scenes", "negative_scenes", "enough_scenes",
    "results": [one record per scene]} - a scene's `pass` is "it ended AS EXPECTED" (a negative scene that fails is
    as expected), None where it could not run, which is never a pass. The first form of swarm/FILES.md - a feature is
    a list of {"test", "pass", "measure", "detail"} - is read too."""
    if not isinstance(document, dict) or not isinstance(document.get("features"), dict):
        return "not yet"
    features = {}
    for name in sorted(document["features"]):
        entry = document["features"][name]
        if isinstance(entry, dict):
            tests = []
            for record in entry.get("results") or []:
                if not isinstance(record, dict):
                    continue
                measures = [one for one in record.get("measures") or [] if isinstance(one, dict)]
                state = str(record.get("state") or "")
                tests.append({"test": str(record.get("id") or ""), "what": str(record.get("what") or ""), "expect": record.get("expect"),
                              "state": state, "pass": None if state == "could_not_run" else bool(record.get("as_expected")),
                              "measure": (f"{sum(1 for one in measures if one.get('state') == 'pass')} of {len(measures)} "
                                          f"measures pass") if measures else "",
                              "detail": str(record.get("why") or ""), "seconds": record.get("seconds")})
            features[name] = {"state": str(entry.get("state") or ""), "scenes": entry.get("scenes", len(tests)),
                              "negative_scenes": entry.get("negative_scenes", 0),
                              "enough_scenes": bool(entry.get("enough_scenes")), "tests": tests}
        elif isinstance(entry, list):
            tests = [{"test": str(one.get("test") or ""), "what": "", "expect": None, "state": "",
                      "pass": one.get("pass") if one.get("pass") in (True, False) else None,
                      "measure": "" if one.get("measure") is None else str(one.get("measure")),
                      "detail": str(one.get("detail") or ""), "seconds": None} for one in entry if isinstance(one, dict)]
            state = ("no_scenes" if not tests else "could_not_run" if any(test["pass"] is None for test in tests)
                     else "pass" if all(test["pass"] for test in tests) else "fail")
            features[name] = {"state": state, "scenes": len(tests), "negative_scenes": 0, "enough_scenes": None, "tests": tests}
    return {"written": str(document.get("written") or document.get("time") or ""), "run": str(document.get("run") or ""),
            "engine": str(document.get("engine") or ""), "ok": document.get("ok"), "features": features}


def _mean(values) -> Optional[float]:
    numbers = [float(value) for value in values if isinstance(value, (int, float))]
    return round(sum(numbers) / len(numbers), 3) if numbers else None


def _rows_of(line: dict) -> dict:
    """The rows of one line of results/history.jsonl ({} for a line of v1's form, which holds totals and no rows)."""
    rows = line.get("rows")
    return rows if isinstance(rows, dict) else {}


def _is_number(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


# --------------------------------------------------------------------------------------------- the alerts
def alerts(raw: dict, now: datetime, live_part: dict, bench: dict, refresher_part: dict,
           queue_part: Optional[List[dict]] = None) -> List[dict]:
    """The alerts at the top of the page, the worst first: {"level": "red" | "amber" | "note", "kind", "text"}.
    `queue_part`: the verification queue - every task of it that is red (`<task> waits 1 h 40 for <checker>`; what
    it waits for stands in its row of the queue)."""
    found = []
    if raw["stop"]:
        found.append({"level": "note", "kind": "stop", "text": f"STOP.txt stands: {raw['stop'][:200]}"})
    for entry in live_part["roles"]:
        if entry["silent"]:
            found.append({"level": "red", "kind": "silent", "text": f"{entry['role']} is silent for "
                          f"{said_age(entry['heartbeat_age_s'])} (state '{entry['state']}', last: {entry['task'][:90]})"})
        elif entry["heartbeat_age_s"] is None and entry["role"] not in STARTED_LATER:
            found.append({"level": "amber", "kind": "silent", "text": f"{entry['role']} has no heartbeat yet"})
    for job in live_part["jobs"]:
        if job["late_s"]:
            found.append({"level": "amber", "kind": "job_late", "text": f"job {job['job']} is {said_age(job['late_s'])} "
                          f"past its expected end ({str(job['expected_end'])[11:16]}; running for {said_age(job['running_s'])})"})
    for job in raw["ended"][-12:]:
        if str(job.get("why", "")).startswith("LOST") and (seconds_between(job.get("ended"), now) or 1e9) < 6 * 3600:
            found.append({"level": "amber", "kind": "job_lost", "text": f"job {job.get('job')} is LOST: its runner is gone "
                          f"and wrote no END line ({str(job.get('ended', ''))[11:16]})"})
    for row in bench["rows"]:
        if row["below"]:
            found.append({"level": "red", "kind": "below_floor", "text": f"row {row['row']} is below v1.0.0's floor "
                          f"({row['why']}; run {row['run'] or row['time']})"})
    going = bench.get("running") or {}
    for row in going.get("rows") or []:
        if row.get("below"):
            found.append({"level": "red", "kind": "below_floor", "text": f"row {row['row']} of the run that is going "
                          f"({going.get('run')}) is below v1.0.0's floor so far ({row['why']}); the run's own comparison "
                          f"follows when it has ended"})
    if refresher_part.get("running") is False:
        found.append({"level": "red", "kind": "refresher", "text": "the refresher is not running: " + refresher_part.get("said", "")})
    for entry in queue_part or []:                          # D-080: no task waits more than 1.5 hours for its verdict - the
        #                                                     oldest first, below the other red alerts (a row, a role)
        if entry.get("level") == "red":
            found.append({"level": "red", "kind": "verdict_wait",
                          "text": f"{entry['id']} waits {entry['age_said']} for {entry['waits_for'] or 'its checker'}"})
    order = {"red": 0, "amber": 1, "note": 2}
    found.sort(key=lambda entry: order.get(entry["level"], 3))
    return found


# --------------------------------------------------------------------------------------------- the pictures
ROW_CLASSES = ("below", "above", "same", "no board", "not compared", "not run")     # how a row of the benchmark's table stands


def row_class(row: dict) -> str:
    """How the benchmark's table calls one of its rows (a row of `benchmark`), in ONE word for the pictures: `below`
    the floor (the table's red line); `not run` - no comparison holds the row yet; `above` and `not compared` as the
    comparison says; `no board` - the comparison does not call it below and the row left no board to judge (neither
    did v1.0.0); else `same`: at the floor."""
    if row.get("below"):
        return "below"
    latest = row.get("latest")
    if not latest:
        return "not run"
    if row.get("state") in ("above", "not compared"):
        return row["state"]
    if latest.get("score") is None and latest.get("routed_pct") is None:
        return "no board"
    return "same"


def _share(part, whole) -> float:
    return round(float(part) / float(whole), 4) if whole else 0.0


def _number_or_none(value):
    return value if _is_number(value) else None


def _hours(earlier: datetime, later: datetime) -> float:
    return round(max(0.0, (later - earlier).total_seconds()) / 3600.0, 3)


def charts(overview_part: dict, live_part: dict, bench: dict, eta_part: dict, now: datetime) -> dict:
    """The series of the page's pictures (task C-733, the owner's order no. 20: a picture at a glance, the tables
    folded under their charts). ONE SOURCE: every series is made HERE from the very part of the snapshot its table is
    drawn from - `overview_part` (with its `finish`), `live_part`, `bench`, `eta_part` - so a chart and its table
    cannot say two things; the page draws them and reckons nothing but places on the screen.
    -> {"overall":  the ring - percent, percent by tasks, items, the finish range and whether its late end is inside
                    the plan,
        "features": the radar - F1 to F6, each with its items done, in work (doing or under repair) and the two
                    shares; `weakest` marks the feature(s) with the least share done,
        "phases":   the phases that are no feature, as bars,
        "days":     the five days as ONE bar - every place a share of the bar from its start to its end (the later of
                    the planned end, the finish's late end and now): the days, now, the planned end, the finish band,
        "roles":    a bar a role - the hours of work left, likely to late, its state and, where it waits, the ONE word
                    it waits for,
        "estimates": the dots - every judged estimate as (hours estimated, hours it really took) with its outcome, and
                    the counts,
        "waits":    the three measured waits as figures,
        "rows":     the pie - how many rows of the benchmark's table stand `below`, `above`, `same`, `no board`, `not
                    compared`, `not run` (`row_class`), the rows below by name,
        "routed":   the paired marks - routed % of every row, v1.0.0's floor against now, sorted by the floor's,
        "quick":    the stacked columns - every comparison of the quick set: rows above, the same, below, not compared,
        "feature_tests": the bars - the scenes of every feature as expected, not as expected, could not run,
        "going":    the run that is going - rows ended of all, and every row with its state and its time | None}"""
    finish = overview_part.get("finish") or {}
    likely, late = parse_time(finish.get("likely")), parse_time(finish.get("late"))
    planned = parse_time(finish.get("planned_end_moved") or finish.get("planned_end"))     # (moved by the pauses: order no. 33)
    overall = {"percent": overview_part.get("overall_percent", 0.0), "percent_tasks": overview_part.get("overall_percent_tasks", 0.0),
               "items_done": overview_part.get("items_done", 0), "items_total": overview_part.get("items_total", 0),
               "likely": finish.get("likely", ""), "late": finish.get("late", ""), "planned_end": finish.get("planned_end", ""),
               "planned_end_moved": finish.get("planned_end_moved", ""), "paused_h": finish.get("paused_h", 0.0),
               "open_tasks": finish.get("open_tasks", 0),
               "in_time": None if late is None or planned is None else late <= planned}
    # ---------------------------------------------------------------- the features (radar) and the other phases (bars)
    features, phases = [], []
    for phase in overview_part.get("phases", []):
        total, done = phase.get("items_total", 0), phase.get("items_done", 0)
        in_work = sum(1 for item in phase.get("items", []) if item.get("state") in ("doing", "failed"))
        entry = {"id": phase.get("id", ""), "name": phase.get("name", ""), "percent": phase.get("percent", 0.0),
                 "percent_tasks": phase.get("percent_tasks", 0.0), "items_done": done, "items_total": total, "in_work": in_work,
                 "done_share": _share(done, total), "reached_share": _share(min(total, done + in_work), total), "weakest": False}
        (features if phase.get("feature") else phases).append(entry)
    shares = sorted({entry["done_share"] for entry in features})
    for entry in features if len(shares) > 1 else ():           # (all alike: no feature is the weak one)
        entry["weakest"] = entry["done_share"] == shares[0]
    # ---------------------------------------------------------------- the five days as one bar
    timeline = overview_part.get("timeline") or {}
    started = parse_time(timeline.get("started"))
    planned_end = parse_time(timeline.get("planned_end_moved") or timeline.get("planned_end"))      # moved by the pauses (order no. 33)
    days = {"started": timeline.get("started", ""), "planned_end": timeline.get("planned_end", ""),
            "end": timeline.get("planned_end_moved") or timeline.get("planned_end", ""),     # (the bar's end: set below)
            "planned_end_moved": timeline.get("planned_end_moved", ""), "paused_h": timeline.get("paused_h", 0.0),
            "now_fraction": None, "planned_fraction": None, "likely_fraction": None, "late_fraction": None, "days": []}
    if started is not None and planned_end is not None and planned_end > started:
        end = max([planned_end, now] + ([late] if late is not None else []))
        span = (end - started).total_seconds()

        def place(stamp: datetime) -> float:
            return round(max(0.0, min(1.0, (stamp - started).total_seconds() / span)), 4)

        days.update(end=iso(end), now_fraction=place(now), planned_fraction=place(planned_end),
                    likely_fraction=None if likely is None else place(likely), late_fraction=None if late is None else place(late))
        for day in timeline.get("days", []):
            try:
                first = datetime.fromisoformat(str(day.get("date"))).replace(tzinfo=started.tzinfo)
            except (TypeError, ValueError):
                continue
            days["days"].append({"day": day.get("day"), "date": day.get("date", ""), "plan": day.get("plan", ""),
                                 "today": bool(day.get("today")), "from": place(max(first, started)),
                                 "to": place(min(first + timedelta(days=1), end))})
    # ---------------------------------------------------------------- a bar a role
    by_role = eta_part.get("by_role") or {}
    beats = {entry.get("role"): entry for entry in live_part.get("roles", [])}
    roles = []
    for role in list(ROLES) + sorted(set(by_role) - set(ROLES)):
        left, beat = by_role.get(role) or {}, beats.get(role) or {}
        waits = beat.get("state") == "waiting"
        roles.append({"role": role, "open": left.get("open", 0), "likely_h": left.get("left_likely_h"), "late_h": left.get("left_late_h"),
                      "likely": left.get("likely", ""), "late": left.get("late", ""),
                      "state": "silent" if beat.get("silent") else str(beat.get("state") or ""),
                      "why": (str(beat.get("waits_for") or "") or "?") if waits else ""})
    # ---------------------------------------------------------------- how the estimates came true
    history = eta_part.get("history") or {}
    points = []
    for entry in history.get("tasks", []):
        completed = parse_time(entry.get("completed"))
        for estimate in entry.get("estimates", []):
            at, likely_at, late_at = (parse_time(estimate.get(key)) for key in ("at", "likely", "late"))
            if not estimate.get("outcome") or completed is None or at is None or likely_at is None or late_at is None:
                continue
            points.append({"task": entry.get("task", ""), "status": estimate.get("status", ""), "outcome": estimate["outcome"],
                           "estimated_h": _hours(at, likely_at), "late_h": _hours(at, late_at),
                           # C-735: the time it really took - the pauses in it taken out (eta.read_history `counted_s`)
                           "real_h": (round(max(0.0, float(estimate["counted_s"])) / 3600.0, 3)
                                      if _is_number(estimate.get("counted_s")) else _hours(at, completed))})
    correction = history.get("correction") or {}
    estimates = {"points": points, "estimates": history.get("estimates", 0), "judged": history.get("judged", 0),
                 "in_range": history.get("in_range", 0), "early": history.get("early", 0), "late": history.get("late", 0),
                 "moved": history.get("moved") or {},              # the deadlines a pause moved (eta.read_history, order no. 33)
                 "assumed": history.get("assumed", 0),             # ASSUMED moves left out: no estimates (order no. 34)
                 "corrected": bool(correction.get("applied")), "factor": correction.get("factor")}
    measured = eta_part.get("waits") or {}
    verdict, failed, pc = measured.get("verdict") or {}, measured.get("failed_checks") or {}, measured.get("pc") or {}
    waits_part = {"verdict_likely_h": verdict.get("likely_h"), "verdict_late_h": verdict.get("late_h"), "verdict_records": verdict.get("records", 0),
                  "failed_share": failed.get("share", 0.0), "fails": failed.get("fails", 0), "verdicts": failed.get("verdicts", 0),
                  "pc_share": pc.get("share", 0.0), "pc_busy_h": pc.get("busy_h", 0), "pc_span_h": pc.get("span_h", 0),
                  "pc_runs": pc.get("runs", 0), "pc_free_in_h": pc.get("free_in_h")}
    # ---------------------------------------------------------------- the benchmark: the pie, routed % row by row
    table = bench.get("rows") or []
    counts = {name: 0 for name in ROW_CLASSES}
    routed = []
    for row in table:
        word = row_class(row)
        counts[word] += 1
        routed.append({"row": row.get("row", ""), "class": word, "floor": _number_or_none((row.get("floor") or {}).get("routed_pct")),
                       "now": _number_or_none((row.get("latest") or {}).get("routed_pct")), "why": row.get("why", "")})
    routed.sort(key=lambda entry: (entry["floor"] is None, -(entry["floor"] or 0.0), entry["row"]))
    rows = {"floor": bench.get("floor") != "not yet", "total": len(table), "counts": counts,
            "below_rows": [row.get("row", "") for row in table if row_class(row) == "below"],
            "score_fell": sum(1 for row in table if row.get("score_fell"))}
    quick = []
    for line in bench.get("quick") or []:
        held, below = line.get("rows", 0), line.get("below_floor", 0)
        above, apart = line.get("above_floor", 0), line.get("not_compared", 0)
        quick.append({"time": line.get("time", ""), "label": line.get("label", ""), "rows": held, "below": below, "above": above,
                      "not_compared": apart, "same": max(0, held - below - above - apart), "score": line.get("score")})
    tests = bench.get("features")
    feature_tests = "not yet"
    if isinstance(tests, dict):
        listed = []
        for name, feature in (tests.get("features") or {}).items():
            scenes = feature.get("tests") or []
            listed.append({"feature": name, "state": feature.get("state", ""), "scenes": feature.get("scenes", len(scenes)),
                           "as_expected": sum(1 for scene in scenes if scene.get("pass") is True),
                           "not_as_expected": sum(1 for scene in scenes if scene.get("pass") is False),
                           "could_not_run": sum(1 for scene in scenes if scene.get("pass") is None),
                           "negative_scenes": feature.get("negative_scenes", 0), "enough_scenes": feature.get("enough_scenes")})
        feature_tests = {"run": tests.get("run", ""), "written": tests.get("written", ""), "ok": tests.get("ok"), "features": listed}
    going = None
    running = bench.get("running")
    if isinstance(running, dict):
        held = running.get("rows") or []
        going = {"run": running.get("run", ""), "label": running.get("label", ""), "started": running.get("started", ""),
                 "rows_total": running.get("rows_total", len(held)), "rows_done": running.get("rows_judged", 0),
                 "judged": sum(1 for row in held if row.get("state") == "judged"),
                 "no_result": sum(1 for row in held if row.get("state") == "no result"),
                 "running": sum(1 for row in held if row.get("state") == "running"),
                 "not_yet": sum(1 for row in held if row.get("state") == "not yet"),
                 "below": sum(1 for row in held if row.get("below")),
                 "rows": [{"row": row.get("row", ""), "state": row.get("state", ""), "below": bool(row.get("below")),
                           "time_s": _number_or_none(row.get("time_s")), "floor_time_s": _number_or_none((row.get("floor") or {}).get("time_s")),
                           "score": _number_or_none(row.get("score")), "floor_score": _number_or_none((row.get("floor") or {}).get("score"))}
                          for row in held]}
    pairs = []                                                  # a night's pairs: every side that runs now, row by row
    for side in bench.get("sides") or []:
        started = parse_time(side.get("started"))
        used = _number_or_none(side.get("time_s"))
        if used is None and side.get("state") == "running":      # since the ROW began (its folder), else since the run did
            if _is_number(side.get("began_s")):
                used = max(0.0, now.timestamp() - side["began_s"])
            elif started is not None:
                used = max(0.0, (now - started).total_seconds())
        pairs.append({"row": side.get("row", ""), "side": side.get("side", ""), "root": side.get("root", ""),
                      "state": side.get("state", ""), "used_s": _rounded(used), "floor_time_s": _number_or_none(side.get("floor_time_s")),
                      "routed_pct": _number_or_none(side.get("routed_pct")), "floor_routed_pct": _number_or_none(side.get("floor_routed_pct")),
                      "drc_errors": _number_or_none(side.get("drc_errors"))})
    pairs.sort(key=lambda entry: (entry["row"], {"off": 0, "on": 1}.get(entry["side"], 2), entry["side"]))
    return {"overall": overall, "features": features, "phases": phases, "days": days, "roles": roles, "estimates": estimates,
            "waits": waits_part, "rows": rows, "routed": routed, "quick": quick, "feature_tests": feature_tests, "going": going,
            "pairs": pairs}


# --------------------------------------------------------------------------------------------- one refresh
def _charts_or_why(overview_part: dict, live_part: dict, bench: dict, eta_part: dict, now: datetime) -> dict:
    """C-734 (BUILDER-B's reading of C-733): the series of the pictures - or, where ONE series meets a value it does not
    expect, {"error": "<the exception>"}. The tables are drawn from the parts themselves: a reading without its
    pictures is a page with one line in their place and its tables open - not no page at all."""
    try:
        return charts(overview_part, live_part, bench, eta_part, now)
    except Exception as error:                              # whatever a series trips over: the page keeps its tables
        return {"error": f"{type(error).__name__}: {error}"}


def snapshot(root, now: Optional[datetime] = None, remember: bool = True) -> dict:
    """Everything one refresh of the page shows:
    {"generated", "root", "refresh_s", "alerts", "overview", "live", "queue", "verdicts", "switch_waits", "benchmark",
    "refresher", "eta", "notes", "charts": the series of the page's pictures (`charts`) - or {"error"} where they could
    not be made (`_charts_or_why`): the tables' parts come all the same, "pauses": what of today counts in no wait
    (`pauses_said`, C-735)}.
    `now` is the moment the ages are counted to (tests give one); `remember=False` leaves the dashboard's own folder
    untouched as well."""
    from . import eta as eta_module
    root = Path(root)
    now = now or datetime.now().astimezone()
    raw = load(root)
    raw["quiet"] = quiet_times(raw["events"], now)            # C-735: the pauses and the PC's off hours - in no wait
    live_part = live(raw, now)
    bench = benchmark(raw)
    refresher_part = refresher(root, now, remember=remember)
    eta_part = eta_module.estimate(root, raw, now, remember=remember)
    overview_part = overview(raw, now)
    overview_part["finish"] = eta_part["finish"]
    moved_end = parse_time(eta_part["finish"].get("planned_end_moved"))       # order no. 33: a pause moves the deadline - the
    began = parse_time(overview_part["timeline"].get("started"))             # timeline's place of `now` is held against it
    if moved_end is not None and began is not None and moved_end > began:
        overview_part["timeline"].update(
            planned_end_moved=iso(moved_end), paused_h=eta_part["finish"].get("paused_h", 0.0),
            now_fraction=max(0.0, min(1.0, (now - began).total_seconds() / (moved_end - began).total_seconds())))
    queue_part = queue(raw, now)
    switch_part = switch_waits(raw, now)
    bookmarks = marks(raw, now, queue_part, switch_part)        # the owner's order no. 32: under each worker, not in tables
    for part in live_part["roles"]:
        part["marks"] = bookmarks.get(part["role"], [])
    try:                                                        # the page's own file: a browser that holds an older page
        page = str(os.stat(Path(__file__).with_name("page.html")).st_mtime_ns)      # loads it again (no stale page, order no. 31)
    except OSError:
        page = ""
    return {"generated": iso(now), "root": str(root), "refresh_s": REFRESH_S, "page": page,
            "alerts": alerts(raw, now, live_part, bench, refresher_part, queue_part),
            "overview": overview_part, "live": live_part, "queue": queue_part, "verdicts": verdict_figures(raw, now),
            "switch_waits": switch_part, "benchmark": bench,
            "refresher": refresher_part, "eta": eta_part, "notes": eta_part["notes"], "pauses": pauses_said(raw["quiet"], now),
            "charts": _charts_or_why(overview_part, live_part, bench, eta_part, now)}
