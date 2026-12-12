"""
tools/dashboard/eta.py - ETAs that are measured, not guessed (the owner's order of 2026-12-06, no. 3, point 2).

Every ETA comes from RECORDS, and every ETA is a RANGE: LIKELY (the median of the records) - LATE (their 80th
percentile: four of five like it took no longer).

TASKS
  * how long tasks of the same kind and size really took. The start data are v1's task records, read only:
    D:\\vector\\ES\\swarm\\TASKS.json - 200 tasks with `claimed_at`, `finished_at` and their verdicts. v1's tasks carry
    no kind and no size, so both are DERIVED, and the page's notes say how (`v1_kind`, `size_of`):
        kind    CHECKER-B's tasks are `bench`, the other checkers' `test`; the coordinator's `doc` where the title
                names a document, else `tool`; a builder's task is `fix` where its id ends in a letter (a repair:
                B-506R) or its title says fix / repair / mend, `design` where it says research or survey, else `build`
        size    from the hours between claim and finish, by the limits v2's builders use when they set a size
                honestly: S up to 2 h, M up to 6 h, L up to 24 h, XL more
    v2's own finished tasks are added as they come (swarm/TASKS.json), with the kind and size their builder gave
    them, and count V2_WEIGHT times: they are the newer truth;
  * where a task stands now: a claimed task has used part of its time already - only records LONGER than what it
    has used are asked (what is left of each), and a task that has outlived every record says so.

THE WAITS (`waits`), each measured:
  * the verification queue - from `finished_at` to the first verdict at or after it (v1's tasks, then v2's);
  * failed checks - the share of verdicts that were `fail` (v1's tasks, then v2's): with that chance an open task
    draws a repair (small work and one more wait for a verdict) on top;
  * the PC busy with a benchmark - the timed runs of swarm/EVENTS.jsonl (`run_start` to `run_end`) as a share of
    the time since the first event; while a run is on, a role that says it waits for the PC starts its own work
    only at the run's expected end.

JOBS (`job_eta`)
  * the job's own progress: the last `PROGRESS done/total` line of its log - what is left = time used x
    (total - done) / done;
  * without such a line: its starter's expected time, corrected by how long v2's ended jobs really took against
    theirs (`seconds` over `expect_s` of the `job_end` events);
  * the late end of both = the likely one x the SCATTER of jobs: the 80th percentile of that same ratio over its
    median once v2 has JOB_RECORDS_MIN ended jobs; until then the scatter of v1's job records - how far a job that
    was run again and again strayed from its own median (D:\\vector\\ES\\tmp\\<role>\\jobs\\*\\job.json, read once in the
    background and kept in the dashboard's own folder: v1's jobs had a limit, not an expectation, so only their
    scatter is taken).

THE PC's SPEED (`SPEED_STEPS`; D-074, task C-728). The owner changed the PC's speed on 2026-12-08 14:32: from that
minute it is about 1.3 times as fast as before. A recorded MACHINE time that ENDED before a step is read at today's
speed - divided by the factor of every step between its end and now - wherever such a time is measured from: the
ratio time taken / time expected of v2's ended jobs (the ETA of a running job without a PROGRESS line, and the
scatter of jobs), and the hours the recorded timed runs took (said beside the hours they really had the PC - that
figure enters no ETA: a role that waits for the PC gets its start from the run's own expected end). NOT read so: the
task records (claim to finish is mostly a builder's own time, not the CPU's - no factor is honest there) and a job's
own PROGRESS rate (it measures itself). A reading of a moment before a step knows nothing of it. The page's notes say
which step is in force and since when.

THE FINISH OF v2 is the same range over all open work: each role works its tasks one after the other, the roles
side by side; DRAWS times every open task is given one of its records at random (a fixed seed per state of the task
list: the same state shows the same range) and the last role's end is taken.

THE HISTORY (`eta_history.jsonl` in the dashboard's own folder, never in swarm/): the FIRST estimate a task gets in
each of its states is written down with its range, and so is the moment it is complete. From the two the page shows,
task by task, whether the estimate came true - early, inside its range, late - and how often. THE METHOD IS
CORRECTED FROM IT (`correction`): once CORRECT_FROM estimates of tasks in work are judged, every range of work still
to do is multiplied by the median of (time it really took / time the likely end allowed), and the page says so.
"""
from __future__ import annotations

import hashlib
import json
import os
import random
import re
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from . import data

V1_TASKS = Path(os.environ.get("PCBX_DASH_V1_TASKS") or r"D:\vector\ES\swarm\TASKS.json")
# v1's job folders, each named (the v1 folder is never walked as a whole): <folder>\<job>\job.json
V1_JOB_FOLDERS = tuple(Path(part) for part in os.environ.get("PCBX_DASH_V1_JOBS", "").split(";") if part) or tuple(
    Path(r"D:\vector\ES\tmp") / name / "jobs"
    for name in ("builder", "builder-b", "builder-c", "checker", "checker-v2", "checker-b", "coordinator"))
SIZE_LIMITS_H = (("S", 2.0), ("M", 6.0), ("L", 24.0))       # v2's own limits (swarm/FILES.md); longer is XL
V2_WEIGHT = 3                   # a finished task of v2 counts as this many records of v1
MIN_RECORDS = 5                 # fewer records of one kind and size than this: the size alone is asked, then all
LIKELY, LATE = 0.50, 0.80       # the two ends of every range: the median, and the 80th percentile
DRAWS = 400                     # draws for the finish of the whole
OPEN = ("todo", "claimed", "failed", "done", "verified")
MOVE_H = 0.05                   # a stamped task's move where fewer than MIN_RECORDS moves are measured (ASSUMED 3 min)
ASSUMED_MOVE = "stamped: only its builder's move is left"       # the basis of such an ASSUMED move: it is no estimate - the
#                                 owner's order no. 34 (2026-12-10): 83 of them stood in the picture as a line at `0 time`
JOB_RECORDS_MIN = 8             # from this many ended jobs of v2 on, their own ratio is the scatter of a job
JOB_GROUP_MIN = 3               # v1's scatter: a job name that ran at least this often ...
JOB_GROUP_SECONDS = 5.0         # ... with a median of at least this many seconds
CORRECT_FROM = 4                # judged estimates of tasks in work from which the method is corrected
CORRECTION_LIMITS = (0.5, 3.0)  # the correction never halves more than once nor more than triples a range
# THE PC's SPEED (D-074): (since when, how many times as fast as before it, the source). One row a change of the
# owner's setting, the oldest first; a recorded machine time that ended before a row is divided by its factor.
SPEED_STEPS = (
    ("2026-12-08T14:32:00+05:30", 1.3, "D-074: turbo on - about 3.25 GHz instead of 2.5 GHz on all cores"),
)
DOCUMENT_WORDS = ("readme", "report", "brief", "document", "notes", "docs")
FIX_WORDS = re.compile(r"\b(fix|fixed|repair|repaired|mend|mended|bug)\b")
DESIGN_WORDS = ("research", "survey", "study")


# --------------------------------------------------------------------------------------------- the task records
def size_of(hours: float) -> str:
    for name, limit in SIZE_LIMITS_H:
        if hours <= limit:
            return name
    return "XL"


def v1_kind(task: dict) -> str:
    """The kind of a v1 task, derived (the module text says how)."""
    role, title, task_id = str(task.get("role", "")), str(task.get("title", "")).lower(), str(task.get("id", ""))
    if role.startswith("CHECKER-B"):
        return "bench"
    if role.startswith("CHECKER"):
        return "test"
    if role == "COORDINATOR":
        return "doc" if any(word in title for word in DOCUMENT_WORDS) else "tool"
    if re.search(r"\d[A-Z]$", task_id) or FIX_WORDS.search(title):
        return "fix"
    if any(word in title for word in DESIGN_WORDS):
        return "design"
    return "build"


def _hours(earlier, later, quiet=None) -> Optional[float]:
    """The hours from `earlier` to `later`; `quiet` (C-735): the owner's pauses and the PC's off hours
    (data.quiet_times) - what of them lies between the two is taken out: they are nobody's work and nobody's wait."""
    start = earlier if isinstance(earlier, datetime) else data.parse_time(earlier)
    end = later if isinstance(later, datetime) else data.parse_time(later)
    if start is None or end is None:
        return None
    return data.seconds_between(start, end, quiet) / 3600.0


def v1_records(path: Optional[Path] = None) -> List[dict]:
    """v1's finished tasks as records {"id", "kind", "size", "work_h", "wait_h" (or None), "verdicts", "fails",
    "from": "v1"}."""
    raw = data.read_json(path or V1_TASKS, {}) or {}
    records = []
    for task in raw.get("tasks", []) if isinstance(raw, dict) else []:
        work = _hours(task.get("claimed_at"), task.get("finished_at"))
        if work is None or work <= 0:
            continue
        wait = None
        verdicts = [entry for entry in task.get("verifications") or [] if isinstance(entry, dict)]
        for entry in sorted(verdicts, key=lambda entry: str(entry.get("time", ""))):
            step = _hours(task.get("finished_at"), entry.get("time"))
            if step is not None and step >= 0:
                wait = step
                break
        records.append({"id": task.get("id", ""), "kind": v1_kind(task), "size": size_of(work), "work_h": round(work, 4),
                        "wait_h": None if wait is None else round(wait, 4), "verdicts": len(verdicts),
                        "fails": sum(1 for entry in verdicts if entry.get("result") == "fail"), "from": "v1"})
    return records


def v2_records(tasks: List[dict], quiet=None) -> List[dict]:
    """v2's own finished tasks, with the kind and size their builder gave them. `quiet` (C-735): a pause or the PC's
    off hours between claim and finish, or between finish and verdict, is taken out of the record."""
    records = []
    for task in tasks:
        work = _hours(task.get("claimed_at"), task.get("finished_at"), quiet)
        if work is None or work <= 0 or task.get("status") not in ("done", "verified", "complete", "failed"):
            continue
        verdicts = [entry for entry in task.get("verifications") or [] if isinstance(entry, dict)]
        wait = _hours(task.get("finished_at"), (task.get("verified") or {}).get("time"), quiet)
        move = None                                             # THE MOVE, MEASURED: from the pass stamp to the tree
        if task.get("status") == "complete" and task.get("files") and (task.get("moved") or {}).get("time"):
            move = _hours((task.get("verified") or {}).get("time"), task["moved"]["time"], quiet)
        records.append({"id": task.get("id", ""), "kind": task.get("kind", "build"), "size": task.get("size", "M"),
                        "work_h": round(work, 4), "wait_h": None if wait is None or wait < 0 else round(wait, 4),
                        "move_h": None if move is None or move < 0 else round(move, 4),
                        "verdicts": len(verdicts), "fails": sum(1 for entry in verdicts if entry.get("result") == "fail"),
                        "from": "v2"})
    return records


def moves_of(records: List[dict]) -> List[float]:
    """The moves that are measured (v2's own: hours from a pass stamp to the move into the tree, the pauses out)."""
    return [float(record["move_h"]) for record in records if record.get("move_h") is not None]


def cached_v1_records(root) -> List[dict]:
    """v1's records, read once and kept in the dashboard's own folder (v1's file is frozen: its size and time are the key)."""
    try:
        info = os.stat(V1_TASKS)
        key = f"2|{V1_TASKS}|{info.st_size}|{info.st_mtime_ns}"
    except OSError:
        return []
    cache_file = data.own_folder(root) / "v1_records.json"
    cached = data.read_json(cache_file, None)
    if isinstance(cached, dict) and cached.get("key") == key and isinstance(cached.get("records"), list):
        return cached["records"]
    records = v1_records()
    _keep(cache_file, {"key": key, "records": records})
    return records


def _keep(path: Path, content) -> None:
    """Write a file of the dashboard's OWN folder (never one of the swarm's)."""
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(content), encoding="utf-8")
    except OSError:
        pass


# --------------------------------------------------------------------------------------------- one task
def percentile(values: List[float], share: float) -> Optional[float]:
    """The value below which `share` of the records lie (nearest rank)."""
    if not values:
        return None
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, max(0, int(share * (len(ordered) - 1) + 0.5)))]        # (a half goes up)


def pool_for(kind: str, size: str, records: List[dict], field: str = "work_h") -> Tuple[List[float], str]:
    """The records a task of this kind and size is estimated from, and what they are, in words."""
    def values(chosen) -> List[float]:
        out = []
        for record in chosen:
            if record.get(field) is not None:
                out.extend([float(record[field])] * (V2_WEIGHT if record.get("from") == "v2" else 1))
        return out

    same = values(record for record in records if record["kind"] == kind and record["size"] == size)
    if len(same) >= MIN_RECORDS:
        return same, f"{len(same)} records of kind {kind}, size {size}"
    sized = values(record for record in records if record["size"] == size)
    if len(sized) >= MIN_RECORDS:
        return sized, f"{len(sized)} records of size {size} (only {len(same)} of kind {kind})"
    everything = values(records)
    return everything, f"all {len(everything)} records (only {len(sized)} of size {size})"


def left_of(task: dict, records: List[dict], now: datetime, quiet=None) -> Tuple[List[float], str]:
    """What is left of a task until it is COMPLETE, as a list of hours - one for each record that can still come
    true - and the basis in words."""
    status = task.get("status", "todo")
    kind, size = task.get("kind", "build"), task.get("size", "M")
    waits_, wait_basis = pool_for(kind, size, records, "wait_h")
    moves = moves_of(records)                                  # order no. 34: a move is MEASURED, not assumed, from
    measured = len(moves) >= MIN_RECORDS                       # MIN_RECORDS moves on - most take seconds, some wait hours
    typical_move = (percentile(moves, LIKELY) or MOVE_H) if measured else MOVE_H      # (a merge to test, a hold, a timed run)
    if status == "verified":
        if not measured:
            return [MOVE_H], ASSUMED_MOVE
        stamped = _hours((task.get("waiting") or {}).get("since"), now, quiet) or 0.0
        longer = [value - stamped for value in moves if value > stamped]
        if not longer:
            return [max(MOVE_H, 0.25 * stamped)], f"stamped: it waits longer for its move than every one of the {len(moves)} moves measured"
        return longer, f"stamped: its move into the tree, measured on {len(moves)} moves of v2"
    if status == "done":
        waited = _hours((task.get("waiting") or {}).get("since"), now, quiet) or 0.0      # (C-735: no pause in it)
        longer = [value - waited for value in waits_ if value > waited]
        if not longer:
            return [max(MOVE_H, 0.25 * waited)], f"it waits longer for its verdict than every record ({wait_basis})"
        return [value + typical_move for value in longer], f"the wait for a verdict: {wait_basis}"
    works, basis = pool_for(kind, size, records)
    if status == "failed":                                   # a repair is small work, then a verdict again
        works, basis = pool_for("fix", "S", records)
        basis = "a repair: " + basis
    used = 0.0
    if status == "claimed":
        used = _hours(task.get("claimed_at"), now, quiet) or 0.0
    longer = [value - used for value in works if value > used]
    typical_wait = percentile(waits_, LIKELY) or 0.0
    if not longer:
        return [max(0.25 * used, 0.1) + typical_wait], f"it has taken longer than every record ({basis})"
    return [value + typical_wait for value in longer], basis + (f"; {used:.1f} h used" if used else "")


# --------------------------------------------------------------------------------------------- the waits
def waits(records: List[dict], raw: dict, now: datetime) -> dict:
    """The three waits, measured (module text): {"verdict": {likely_h, late_h, records}, "failed_checks": {fails,
    verdicts, share}, "pc": {busy_h, span_h, share, runs, free_in_h, busy_at_todays_speed_h: what the same runs
    take on the PC of `now` (THE PC's SPEED) - a figure beside the fact, it enters no ETA}}."""
    waited = []
    for record in records:
        if record.get("wait_h") is not None:
            waited.extend([float(record["wait_h"])] * (V2_WEIGHT if record.get("from") == "v2" else 1))
    verdicts = sum(int(record.get("verdicts") or 0) * (V2_WEIGHT if record.get("from") == "v2" else 1) for record in records)
    fails = sum(int(record.get("fails") or 0) * (V2_WEIGHT if record.get("from") == "v2" else 1) for record in records)
    quiet = data._quiet(raw)                              # C-735: a pause and the PC's off hours are no part of any span
    busy, today, runs, started, first = 0.0, 0.0, 0, None, None
    for event in raw.get("events", []):
        stamp = data.parse_time(event.get("time"))
        if stamp is None:
            continue
        first = first or stamp
        if event.get("event") == "run_start":
            started = stamp
        elif event.get("event") == "run_end" and started is not None:
            took = max(0.0, data.seconds_between(started, stamp, quiet))
            busy += took
            today += at_todays_speed(took, stamp, now)         # a run that ended before a speed step: shorter today
            runs += 1
            started = None
    free_in = None
    timed = raw.get("running") if isinstance(raw.get("running"), dict) else None
    if timed:
        since = data.parse_time(timed.get("started")) or started
        if since is not None:
            busy += max(0.0, data.seconds_between(since, now, quiet))
            today += max(0.0, data.seconds_between(since, now, quiet))    # the run that is on is not over: as it is
            runs += 1
        expected = data.parse_time(timed.get("expected_end"))
        free_in = max(0.0, (expected - now).total_seconds() / 3600.0) if expected is not None else None
    span = data.seconds_between(first, now, quiet) if first is not None else 0.0
    return {"verdict": {"likely_h": _rounded(percentile(waited, LIKELY)), "late_h": _rounded(percentile(waited, LATE)), "records": len(waited)},
            "failed_checks": {"fails": fails, "verdicts": verdicts, "share": round(fails / verdicts, 3) if verdicts else 0.0},
            "pc": {"busy_h": round(busy / 3600.0, 2), "span_h": round(span / 3600.0, 2),
                   "share": round(busy / span, 3) if span > 0 else 0.0, "runs": runs,
                   "free_in_h": None if free_in is None else round(free_in, 2),
                   "busy_at_todays_speed_h": round(today / 3600.0, 2)}}


def _rounded(value: Optional[float], digits: int = 2) -> Optional[float]:
    return None if value is None else round(value, digits)


# --------------------------------------------------------------------------------------------- the PC's speed
def _steps_until(now: Optional[datetime]) -> List[Tuple[datetime, float, str]]:
    """The speed steps that have begun by `now` (None: none - nobody asked for a speed), the oldest first."""
    if now is None:
        return []
    found = []
    for since, factor, source in SPEED_STEPS:
        began = data.parse_time(since)
        if began is not None and data._is_number(factor) and factor > 0 and began <= now:
            found.append((began, float(factor), str(source)))
    return sorted(found, key=lambda step: step[0])


def speed_since(ended, now: Optional[datetime]) -> float:
    """How many times as fast the PC is at `now` as it was when a machine time ENDED at `ended` (a time or its text):
    the product of the factors of the steps between the two. 1.0 where the end cannot be read, and for `now` None."""
    stamp = ended if isinstance(ended, datetime) else data.parse_time(ended)
    if stamp is None:
        return 1.0
    factor = 1.0
    for began, step, _source in _steps_until(now):
        if stamp < began:
            factor *= step
    return factor


def at_todays_speed(seconds: float, ended, now: Optional[datetime]) -> float:
    """A recorded machine time as the PC of `now` would take it (module text: THE PC's SPEED)."""
    return float(seconds) / speed_since(ended, now)


def speed_in_force(now: Optional[datetime]) -> Optional[dict]:
    """The speed step in force at `now`: {"since", "factor", "source", "steps": how many have begun} - None before the
    first."""
    steps = _steps_until(now)
    if not steps:
        return None
    began, factor, source = steps[-1]
    return {"since": data.iso(began), "factor": factor, "source": source, "steps": len(steps)}


# --------------------------------------------------------------------------------------------- the jobs
def _ended_jobs(events: List[dict], quiet=None):
    """(seconds, expected seconds, when it ended) of v2's jobs that ended by themselves (swarm/EVENTS.jsonl `job_end`).
    `quiet` (C-735): a job that ran across a pause or the PC's sleep - what of them lies in its time is taken out."""
    for event in events:
        if event.get("event") != "job_end" or event.get("text"):         # `text` = it was ended, lost or could not start
            continue
        seconds, expected = event.get("seconds"), event.get("expect_s")
        if data._is_number(seconds) and data._is_number(expected) and expected > 0 and seconds > 0:
            ended = data.parse_time(event.get("time"))
            if quiet and ended is not None:
                counted = data.seconds_between(ended - timedelta(seconds=float(seconds)), ended, quiet)
                seconds = counted if counted and counted > 0 else seconds
            yield float(seconds), float(expected), event.get("time")


def job_ratios(events: List[dict], now: Optional[datetime] = None, quiet=None) -> List[float]:
    """seconds / expected seconds of v2's jobs that ended by themselves - the seconds of a job that ended before a
    speed step read at the speed of `now` (None: as they were recorded)."""
    return [at_todays_speed(seconds, ended, now) / expected for seconds, expected, ended in _ended_jobs(events, quiet)]


def v1_job_scatter_of(rows: List[list]) -> dict:
    """From v1's job records [[name, seconds], ...]: how far a job that ran again and again strayed from its own
    median -> {"late_factor": the 80th percentile of seconds / the group's median, "jobs", "groups"}."""
    groups: Dict[str, List[float]] = {}
    for name, seconds in rows:
        groups.setdefault(re.sub(r"(?:[_-]\d+)+$", "", str(name)), []).append(float(seconds))
    strayed, used = [], 0
    for values in groups.values():
        middle = percentile(values, 0.5)
        if len(values) >= JOB_GROUP_MIN and middle is not None and middle >= JOB_GROUP_SECONDS:
            strayed.extend(value / middle for value in values)
            used += 1
    factor = percentile(strayed, LATE)
    return {"late_factor": round(max(1.0, factor), 3) if factor else None, "jobs": len(strayed), "groups": used}


def read_v1_jobs(folders=None) -> List[list]:
    """[[name, seconds], ...] of v1's jobs that ended by themselves: one job.json per job folder, each folder named."""
    rows = []
    for folder in folders or V1_JOB_FOLDERS:
        try:
            with os.scandir(folder) as scan:
                names = sorted(entry.name for entry in scan if entry.is_dir())
        except OSError:
            continue
        for name in names:
            record = data.read_json(Path(folder) / name / "job.json", None)
            if isinstance(record, dict) and data._is_number(record.get("seconds")) and record["seconds"] > 0 \
                    and str(record.get("why", "")).startswith("ended by itself"):
                rows.append([str(record.get("name") or name), float(record["seconds"])])
    return rows


def warm_v1_jobs(root) -> dict:
    """Read v1's job records ONCE (some thousand small files: the server does it in the background) and keep their
    scatter in the dashboard's own folder. -> the scatter."""
    cache_file = data.own_folder(root) / "v1_job_scatter.json"
    cached = data.read_json(cache_file, None)
    if isinstance(cached, dict) and cached.get("folders") == [str(folder) for folder in V1_JOB_FOLDERS]:
        return cached
    scatter = dict(v1_job_scatter_of(read_v1_jobs()), folders=[str(folder) for folder in V1_JOB_FOLDERS])
    _keep(cache_file, scatter)
    return scatter


def job_scatter(root, events: List[dict], now: Optional[datetime] = None, quiet=None) -> dict:
    """The scatter of a job's run time and where it is measured from: {"late_factor", "ratio_likely", "from"}. `now`:
    the jobs that ended before a speed step are read at the speed of that moment (None: as recorded); `quiet`: see
    `_ended_jobs`."""
    ratios = job_ratios(events, now, quiet)
    middle = percentile(ratios, LIKELY)
    slower = sum(1 for _seconds, _expected, ended in _ended_jobs(events) if speed_since(ended, now) != 1.0)
    read_so = f"; {slower} of them ended before the PC's speed step and are read at today's speed" if slower else ""
    if len(ratios) >= JOB_RECORDS_MIN and middle:
        return {"late_factor": round(max(1.0, percentile(ratios, LATE) / middle), 3), "ratio_likely": round(middle, 3),
                "from": f"{len(ratios)} ended jobs of v2 (time taken over time expected: median {middle:.2f}{read_so})"}
    cached = data.read_json(data.own_folder(root) / "v1_job_scatter.json", None)
    if isinstance(cached, dict) and cached.get("late_factor"):
        return {"late_factor": cached["late_factor"], "ratio_likely": round(middle, 3) if middle else None,
                "from": f"the scatter of {cached.get('jobs')} runs of {cached.get('groups')} repeated jobs of v1"
                        + (f"; {len(ratios)} ended jobs of v2 so far" if ratios else "")}
    return {"late_factor": None, "ratio_likely": round(middle, 3) if middle else None,
            "from": "no job records yet (v1's are read in the background)"}


def job_eta(job: dict, now: datetime, scatter: dict) -> dict:
    """The range of a running job's end: {"likely", "late", "basis"} (module text). `job` as data.jobs_now gives it."""
    used = float(job.get("running_s") or 0.0)
    progress = job.get("progress") or {}
    factor = scatter.get("late_factor")
    if progress.get("done") and progress.get("total") and progress["total"] >= progress["done"]:
        left = used * (progress["total"] - progress["done"]) / progress["done"]
        basis = f"its own progress: {progress['done']} of {progress['total']} {progress.get('unit', '')} in {data.said_age(used)}".rstrip()
    elif job.get("expect_s"):
        total = float(job["expect_s"]) * (scatter.get("ratio_likely") or 1.0)
        left = max(0.0, total - used)
        basis = "its starter's expected time" + (f" x {scatter['ratio_likely']:.2f} (how v2's ended jobs kept theirs)"
                                                 if scatter.get("ratio_likely") else "")
        if used > total:
            left = 0.25 * used
            basis += "; it is past that: a quarter of the time it has used is taken as left"
    else:
        return {"likely": "", "late": "", "basis": "no PROGRESS line and no expected time: nothing to measure from"}
    late = left * factor if factor else None
    return {"likely": data.iso(now + timedelta(seconds=left)),
            "late": data.iso(now + timedelta(seconds=late)) if late is not None else "",
            "basis": basis + (f"; late = x {factor:.2f} ({scatter['from']})" if factor else f"; no late end yet: {scatter['from']}")}


# --------------------------------------------------------------------------------------------- the history
def history_file(root) -> Path:
    return data.own_folder(root) / "eta_history.jsonl"


def read_history(root, tasks: Optional[List[dict]] = None, quiet=None) -> dict:
    """The history, task by task and summed: {"estimates", "completed", "judged", "in_range", "early", "late",
    "tasks": [{"task", "title", "completed", "estimates": [{"status", "at", "likely", "late", "outcome", "basis"}]}],
    "correction": {...}, "moved": {"estimates": how many judged estimates had a pause in their time (their deadline
    moved by it), "not_late_now": of them late by the clock alone and not marked late, "late_all_the_same": of them
    late even so - the owner's order no. 33}, "assumed": how many ASSUMED moves of stamped tasks (ASSUMED_MOVE) are
    left out of the judged ones - the owner's order no. 34}. An estimate is judged when its task is complete: `early` (before the likely end),
    `in range`, or `late` (after the late end). `quiet` (C-735): THE PAUSES AND THE PC's OFF HOURS BETWEEN AN
    ESTIMATE AND ITS TASK's END COUNT AGAINST NO ESTIMATE - the end is held against the range as if they had not
    been (an estimate that was `late` only because a pause lay in its time is judged again on every reading); such
    an estimate says `paused_s` and `counted_s`: what was taken out, and the seconds it really took."""
    lines = data.read_lines(history_file(root))
    titles = {task.get("id"): str(task.get("title", ""))[:100] for task in tasks or []}
    completed = {line["task"]: line.get("at", "") for line in lines if line.get("event") == "completed" and line.get("task")}
    by_task: Dict[str, dict] = {}
    counts = {"in range": 0, "early": 0, "late": 0}
    moved = {"estimates": 0, "not_late_now": 0, "late_all_the_same": 0, "assumed": 0}
    ratios = []
    estimates = 0
    for line in lines:
        if line.get("event") != "estimate" or not line.get("task"):
            continue
        estimates += 1
        entry = by_task.setdefault(line["task"], {"task": line["task"], "title": titles.get(line["task"], ""),
                                                   "completed": completed.get(line["task"], ""), "estimates": []})
        outcome = ""
        end, at = data.parse_time(completed.get(line["task"])), data.parse_time(line.get("at"))
        likely, late = data.parse_time(line.get("likely")), data.parse_time(line.get("late"))
        paused = 0.0
        assumed = line.get("status") == "verified" and str(line.get("basis", "")) == ASSUMED_MOVE
        if assumed:                                             # order no. 34: an ASSUMED move (3 minutes for every stamped
            moved["assumed"] += 1 if end is not None else 0     # task) is no estimate - it is not judged and is no dot
        elif end is not None and likely is not None and late is not None:
            by_the_clock = "early" if end < likely else "in range" if end <= late else "late"
            if quiet and at is not None and end > at:
                paused = max(0.0, (end - at).total_seconds() - (data.seconds_between(at, end, quiet) or 0.0))
                end = end - timedelta(seconds=paused)
            outcome = "early" if end < likely else "in range" if end <= late else "late"
            counts[outcome] += 1
            if paused > 0.0:                                    # the owner's order no. 33: a pause MOVES the deadline - how
                moved["estimates"] += 1                         # many deadlines it moved, and how many of them would have
                moved["not_late_now"] += 1 if by_the_clock == "late" and outcome != "late" else 0      # been `late` by the clock
                moved["late_all_the_same"] += 1 if outcome == "late" else 0
            if line.get("status") == "claimed" and at is not None and likely > at and end > at:
                ratios.append((end - at).total_seconds() / (likely - at).total_seconds())
        entry["estimates"].append({"status": line.get("status", ""), "at": line.get("at", ""), "likely": line.get("likely", ""),
                                   "late": line.get("late", ""), "outcome": outcome, "basis": line.get("basis", "")})
        if assumed:
            entry["estimates"][-1]["assumed"] = True
        if paused > 0.0:                                    # (only where a pause was taken out: the others are what they were)
            entry["estimates"][-1].update(paused_s=round(paused), counted_s=round((end - at).total_seconds()))
    assumed_moves = moved.pop("assumed")
    return {"estimates": estimates, "completed": len(completed), "judged": sum(counts.values()),
            "in_range": counts["in range"], "early": counts["early"], "late": counts["late"], "moved": moved,
            "assumed": assumed_moves,
            "tasks": [by_task[name] for name in sorted(by_task)], "correction": correction(ratios)}


def correction(ratios: List[float]) -> dict:
    """How the method is corrected from its own history: {"factor", "judged", "applied", "said"}. `ratios`: for every
    judged estimate of a task in work, the time it really took over the time its likely end allowed."""
    middle = percentile(ratios, 0.5)
    if len(ratios) < CORRECT_FROM or middle is None:
        return {"factor": 1.0, "judged": len(ratios), "applied": False,
                "said": f"not corrected yet: {len(ratios)} of {CORRECT_FROM} estimates of tasks in work are judged"}
    factor = round(max(CORRECTION_LIMITS[0], min(CORRECTION_LIMITS[1], middle)), 3)
    return {"factor": factor, "judged": len(ratios), "applied": True,
            "said": f"corrected: work still to do x {factor:.2f} - the median of time really taken over time the likely end "
                    f"allowed, from {len(ratios)} judged estimates of tasks in work"}


def remember_estimates(root, per_task: List[dict], tasks: List[dict], now: datetime) -> None:
    """Write down the FIRST estimate a task gets in each state it passes, and the moment it is complete."""
    path = history_file(root)
    lines = data.read_lines(path)
    seen = {(line.get("task"), line.get("status")) for line in lines if line.get("event") == "estimate"}
    ended = {line.get("task") for line in lines if line.get("event") == "completed"}
    estimated = {line.get("task") for line in lines if line.get("event") == "estimate"}
    new = []
    for entry in per_task:
        if (entry["id"], entry["status"]) not in seen and entry["status"] != "todo":
            new.append({"event": "estimate", "task": entry["id"], "status": entry["status"], "at": data.iso(now),
                        "kind": entry["kind"], "size": entry["size"], "likely": entry["likely"], "late": entry["late"],
                        "basis": entry["basis"]})
    for task in tasks:
        if task.get("status") == "complete" and task.get("id") in estimated and task.get("id") not in ended:
            new.append({"event": "completed", "task": task["id"], "at": task.get("completed_at") or data.iso(now)})
    if new:
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            with open(path, "a", encoding="utf-8", newline="\n") as handle:
                for line in new:
                    handle.write(json.dumps(line, ensure_ascii=False) + "\n")
        except OSError:
            pass


# --------------------------------------------------------------------------------------------- the whole
def estimate(root, raw: dict, now: datetime, remember: bool = True) -> dict:
    """-> {"finish", "tasks", "by_role", "records", "waits", "jobs", "job_scatter", "history", "speed": the speed step
    in force | None, "notes"} (module text)."""
    records = cached_v1_records(root) if remember else v1_records()
    quiet = data._quiet(raw)                              # C-735: the owner's pauses and the PC's off hours - in no time
    own = v2_records(raw["tasks"], quiet)
    records = records + own
    measured = waits(records, raw, now)
    past = read_history(root, raw["tasks"], quiet)
    factor = past["correction"]["factor"] if past["correction"]["applied"] else 1.0
    fail_share = measured["failed_checks"]["share"]
    repairs, _repair_basis = pool_for("fix", "S", records)
    typical_wait = measured["verdict"]["likely_h"] or 0.0
    pc_wait = {}
    if measured["pc"]["free_in_h"]:
        for role, beat in (raw.get("heartbeat") or {}).items():
            if isinstance(beat, dict) and beat.get("state") == "waiting" and str(beat.get("waits_for", "")).upper() == "PC":
                pc_wait[role] = measured["pc"]["free_in_h"]
    # a task marked LATER (after v2.0.0: the coordinator's hand, the owner's order no. 35) counts in no ETA of this version
    open_tasks = [task for task in raw["tasks"] if task.get("status") in OPEN and not task.get("later")]
    order = {"verified": 0, "done": 1, "claimed": 2, "failed": 3, "todo": 4}
    per_task, by_role = [], {}
    cumulative: Dict[str, Tuple[float, float]] = {role: (hours, hours) for role, hours in pc_wait.items()}
    for _position, task in sorted(enumerate(open_tasks), key=lambda item: (order.get(item[1].get("status"), 5), item[0])):
        left, basis = left_of(task, records, now, quiet)
        role = task.get("role", "")
        works_on = task.get("status") in ("claimed", "failed", "todo")        # the role's own time; a wait runs beside it
        if works_on and factor != 1.0:
            left = [hours * factor for hours in left]
            basis += f"; corrected x {factor:.2f}"
        likely, late = percentile(left, LIKELY) or 0.0, percentile(left, LATE) or 0.0
        before = cumulative.get(role, (0.0, 0.0)) if works_on else (0.0, 0.0)
        ends = (before[0] + likely, before[1] + late)
        if works_on:
            cumulative[role] = ends
        per_task.append({"id": task.get("id", ""), "role": role, "status": task.get("status", ""), "kind": task.get("kind", ""),
                         "size": task.get("size", ""), "title": str(task.get("title", ""))[:120],
                         "left_likely_h": round(likely, 2), "left_late_h": round(late, 2),
                         "likely": data.iso(now + timedelta(hours=ends[0])), "late": data.iso(now + timedelta(hours=ends[1])),
                         "basis": basis, "_left": left, "_works_on": works_on, "_ends": ends,
                         "_may_fail": task.get("status") in ("claimed", "todo") and task.get("stakes") != "none"})
    # A RECORD DOES NOT MOVE BEFORE THE RECORD IT IS BUILT ON, nor before an open record it depends on (the swarm tool holds
    # that order): its end is not earlier than theirs and one move more. BUILDER-C's reading of 2026-12-10 - the median
    # move says seconds, so a `done` record built on one that was not in the tree was promised too early.
    by_id = {entry["id"]: entry for entry in per_task}
    parents_of = {task.get("id", ""): [name for name in dict.fromkeys([task.get("built_on") or ""] + list(task.get("depends_on") or []))
                                        if name in by_id and name != task.get("id")] for task in open_tasks}
    all_moves = moves_of(records)
    one_move = ((percentile(all_moves, LIKELY) or MOVE_H, percentile(all_moves, LATE) or MOVE_H)
                if len(all_moves) >= MIN_RECORDS else (MOVE_H, MOVE_H))
    for _pass in range(6):                                   # (a line of records settles in as many passes as it is long)
        settled = True
        for entry in per_task:
            parents = [by_id[name] for name in parents_of.get(entry["id"], [])]
            if not parents:
                continue
            last = max(parents, key=lambda parent: parent["_ends"][1])
            floor = (max(parent["_ends"][0] for parent in parents) + one_move[0], last["_ends"][1] + one_move[1])
            if floor[0] > entry["_ends"][0] + 1e-6 or floor[1] > entry["_ends"][1] + 1e-6:
                entry["_ends"] = (max(entry["_ends"][0], floor[0]), max(entry["_ends"][1], floor[1]))
                entry["_behind"] = last["id"]
                settled = False
        if settled:
            break
    for entry in per_task:
        behind = entry.pop("_behind", "")
        if behind:
            likely, late = entry["_ends"]
            entry.update(likely=data.iso(now + timedelta(hours=likely)), late=data.iso(now + timedelta(hours=late)),
                         basis=entry["basis"] + f"; it moves behind {behind}, which is not in the tree yet")
            if not entry["_works_on"]:                      # a record that only waits: what is left of it IS that wait
                entry.update(left_likely_h=round(likely, 2), left_late_h=round(late, 2))
                entry["_left"] = [max(hours, likely) for hours in entry["_left"]]
    state = "|".join(f"{entry['id']}:{entry['status']}" for entry in per_task)
    dice = random.Random(int(hashlib.sha256(state.encode("utf-8")).hexdigest()[:12], 16))
    ends_drawn, late_roles = [], {}
    for _draw in range(DRAWS if per_task else 0):
        sums: Dict[str, float] = dict(pc_wait)
        tail = 0.0
        for entry in per_task:
            hours = dice.choice(entry["_left"])
            if entry["_may_fail"] and repairs and dice.random() < fail_share:      # a failed check: a repair and one more wait
                hours += dice.choice(repairs) * factor + typical_wait
            if entry["_works_on"]:
                sums[entry["role"]] = sums.get(entry["role"], 0.0) + hours
            else:
                tail = max(tail, hours)
        last_role = max(sums, key=sums.get) if sums else ""
        late_roles[last_role] = late_roles.get(last_role, 0) + 1
        ends_drawn.append(max(max(sums.values(), default=0.0), tail))
    for role in sorted({entry["role"] for entry in per_task}):
        likely, late = cumulative.get(role, (0.0, 0.0))
        by_role[role] = {"open": sum(1 for entry in per_task if entry["role"] == role),
                         "likely": data.iso(now + timedelta(hours=likely)), "late": data.iso(now + timedelta(hours=late)),
                         "left_likely_h": round(likely, 1), "left_late_h": round(late, 1),
                         "waits_for_pc_h": pc_wait.get(role)}
    planned_end = (raw["progress"] or {}).get("planned_end", "")
    # The owner's order no. 33 (2026-12-10): A PAUSE MOVES THE DEADLINE. The plan's end is held as it was written
    # (`planned_end`) and beside it moved by every hour that counts in no time since the swarm's start - his pauses and the
    # PC's off hours (`planned_end_moved`, `paused_h`): `later than planned` is said against the moved end alone.
    began, planned_at = data.parse_time((raw["progress"] or {}).get("started")), data.parse_time(planned_end)
    paused_s = 0.0
    if quiet and began is not None and now > began:
        paused_s = max(0.0, (now - began).total_seconds() - (data.seconds_between(began, now, quiet) or 0.0))
    moved_end = data.iso(planned_at + timedelta(seconds=paused_s)) if planned_at is not None else planned_end
    finish = {"likely": "", "late": "", "planned_end": planned_end, "planned_end_moved": moved_end,
              "paused_h": round(paused_s / 3600.0, 2), "late_role": "", "open_tasks": len(per_task),
              "method": f"each open task draws one record of its kind and size ({DRAWS} draws), and with the measured chance "
                        f"of a failed check ({fail_share:.0%}) a repair on top; a role works its tasks one after the other, the "
                        f"roles side by side; likely = the median end, late = 4 of 5 draws end sooner"}
    if ends_drawn:
        finish["likely"] = data.iso(now + timedelta(hours=percentile(ends_drawn, LIKELY)))
        finish["late"] = data.iso(now + timedelta(hours=percentile(ends_drawn, LATE)))
        finish["late_role"] = max(late_roles, key=late_roles.get) if late_roles else ""
    for entry in per_task:
        entry.pop("_left"), entry.pop("_works_on"), entry.pop("_may_fail"), entry.pop("_ends")
    if remember:
        remember_estimates(root, per_task, raw["tasks"], now)
        past = read_history(root, raw["tasks"], quiet)
    scatter = job_scatter(root, raw.get("events", []), now, quiet)
    jobs = {job["job"]: job_eta(job, now, scatter) for job in data.jobs_now(raw, now)}
    speed = speed_in_force(now)
    v1_count = sum(1 for record in records if record["from"] == "v1")
    notes = [
        f"ETAs are measured from {v1_count} task records of v1 (D:\\vector\\ES\\swarm\\TASKS.json, read only) and {len(own)} "
        f"finished tasks of v2 (each counted {V2_WEIGHT} times).",
        "v1's tasks carry no kind and no size - derived: CHECKER-B = bench, other checkers = test, the coordinator = doc "
        "(the title names a document) or tool, a builder's task = fix (a repair id such as B-506R, or fix / repair / mend "
        "in the title), design (research, survey) or build; size from the hours between claim and finish - S up to 2 h, "
        "M up to 6 h, L up to 24 h, XL more.",
        "A range is likely (the median of the records) - late (the 80th percentile). A claimed task asks only records "
        "longer than the time it has used; a task that has outlived every record says so.",
        (f"A stamped task's move into the tree is measured on {len(moves_of(own))} moves of v2 (from the pass stamp to the "
         f"tree; likely {percentile(moves_of(own), LIKELY) or 0.0:.2f} h - late {percentile(moves_of(own), LATE) or 0.0:.2f} h); "
         f"until 2026-12-10 it was ASSUMED at 3 minutes - those {past.get('assumed', 0)} figures are no estimates and are "
         f"left out of the history's judgement and its picture.")
        if len(moves_of(own)) >= MIN_RECORDS else
        "A stamped task's move is ASSUMED at 3 minutes until five moves are measured - such a figure is no estimate and "
        "is left out of the history's judgement.",
        f"The waits, measured: a verdict comes after {measured['verdict']['likely_h']} h (likely) - {measured['verdict']['late_h']} h "
        f"(late) over {measured['verdict']['records']} records; {measured['failed_checks']['fails']} of "
        f"{measured['failed_checks']['verdicts']} verdicts were a failed check ({fail_share:.0%}); timed benchmark runs have had "
        f"the PC for {measured['pc']['busy_h']} h of the {measured['pc']['span_h']} h since the swarm's first event "
        f"({measured['pc']['share']:.0%}, {measured['pc']['runs']} runs).",
        f"A job's range: its own PROGRESS lines, else its starter's expected time; the late end from {scatter['from']}.",
        "The history: " + past["correction"]["said"] + ".",
    ]
    if quiet:
        hours = sum((end - start).total_seconds() for start, end in quiet) / 3600.0
        notes.append(
            f"The owner's pauses and the PC's off hours ({hours:.1f} h in {len(quiet)} stretches since the swarm's first "
            f"event; swarm/EVENTS.jsonl: `stop` ... `resume`, and every gap of more than {data.OFF_GAP_S // 60} minutes "
            f"without an event) count in no measured time: a task's work and its wait for a verdict, the PC's busy share, "
            f"a job's time - and an estimate is judged with the pauses in its time taken out.")
    if speed is not None:
        notes.append(
            f"The PC's speed: since {speed['since'][:16].replace('T', ' ')} it is {speed['factor']:g} times as fast as before "
            f"({speed['source']}). Recorded MACHINE times that ended before that are read at today's speed (divided by the "
            f"factor): the time taken over time expected of v2's ended jobs - the ETA of a running job without a PROGRESS "
            f"line and the scatter of jobs - and the timed runs, which at today's speed take "
            f"{measured['pc']['busy_at_todays_speed_h']} h where they had the PC for {measured['pc']['busy_h']} h. The task "
            f"records (a builder's own time) and a job's own PROGRESS rate are not read so.")
    return {"finish": finish, "tasks": per_task, "by_role": by_role, "records": {"v1": v1_count, "v2": len(own)},
            "waits": measured, "jobs": jobs, "job_scatter": scatter, "history": past, "speed": speed, "notes": notes}
