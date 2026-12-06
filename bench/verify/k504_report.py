"""K-504 - THE NEW BASELINE (the owner's order of 2026-12-03 19:46, D-310): results/loop_baseline.md from the run's files.

    python bench/verify/k504_report.py --look        print the report, write nothing
    python bench/verify/k504_report.py               write results/loop_baseline.md and results/loop_baseline.json
    python bench/verify/k504_report.py --end-line    print the lines for the coordinator ('K-504 runs ended'), write nothing
        [--run k504_baseline] [--job JOB_ID] [--kept tmp/checker-b/k504_kept] [--notes FILE.json]
        [--out results/loop_baseline.md] [--json results/loop_baseline.json]

The run: ONE full run of the 39 rows, three side by side, on a snapshot of the tree with phase 3 complete (B-334 =
B-303R in force), B-323 and B-510 in it, `kept: [L-722, L-725, L-734]`, nothing tried. NO VERDICT hangs on it: it is
the state every later round of the improvement loop is read against.

What stands beside each row (the task's accept):
  (1) NOTHING KEPT - the row in `batch1_off` (the frozen tree of 2026-12-02, every switch off); the 27 rows that run
      did not hold stand beside K-501 (`k501_all.rejudged`: K-501's boards on the judge of K-223, an earlier tree).
  (2) THE LAST JUDGED SAMPLE ON A KEPT STATE - the off side of the second judged step (`step2_<row>_off`: the moved
      tree with kept L-722, L-725), else the row in `batch1_on_three` (L-722, L-725, L-726 on the frozen tree; L-726
      is reverted since). A row that has neither was last judged in (1); that sample is then its last one.
  (3) for the route rows of the second step that have a side b (`step2_<row>_b`: L-734 + L-733 on the kept state):
      that side too - L-734 is kept since, L-733 acted on no side, so b is the nearest sample of today's kept list.
THE SPREAD A ROW HAS SHOWN: every judged sample of the row since K-501 is read (K-501, its repeats, batch 1, the
side-by-side pairs, the second step). Samples with NOTHING TRIED that ran the SAME state (the same engine and
knowledge fingerprints) are one group; the spread is the largest difference inside one group - in routed %, in DRC
errors, in hard-rule breaks. A row whose groups hold one sample each has shown no spread: it counts as 0 and the
table says 'one sample a state'.
WORSE: a row is worse than a sample when its routed % is lower, its DRC errors are more, its hard-rule breaks are
more, it has no board where the sample has one, or its result is not valid where the sample's was (the frozen
script's own rule for `compare`). BEYOND THE SPREAD: lower by more than the row's spread in routed %, more by more
than its spread in DRC errors or hard rules, no board, or not valid. Such a row is NAMED - it gets one side-by-side
pair before the owner is told (the coordinator's rule in the task's accept).

It reads results/runs/, tmp/checker-b/jobs/ (the job's own END line), the kept state's kept.json and the load log
tmp/checker-b/loop_load_fine.csv; it calls the frozen `bench/score.py acceptance` on the run's summary. It runs no
row and judges nothing. No number in the report is typed.
"""
from __future__ import annotations

import argparse
import csv
import datetime
import hashlib
import json
import subprocess
import sys
from pathlib import Path
from typing import Dict, List, Optional, Tuple

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from bench import loop_rows                          # noqa: E402  (read only: numbers, time_bound, manifest_rows)

RUNS = ROOT / "results" / "runs"
REPORT = ROOT / "results" / "loop_baseline.md"
DATA = ROOT / "results" / "loop_baseline.json"
SCRATCH = ROOT / "tmp" / "checker-b"
JOBS = SCRATCH / "jobs"
LOAD = SCRATCH / "loop_load_fine.csv"
PARTS = ("engine", "judge", "knowledge", "judge_inputs")
SINCE = "2026-12-02T11:00"                 # K-501 and every run after it: the samples a row's spread is read from
NOTHING_KEPT = ("batch1_off", "k501_all.rejudged", "k501_all")
WHAT = {"batch1_off": "batch1_off (the frozen tree, every switch off)",
        "k501_all.rejudged": "K-501 (k501_all, judged again on K-223's judge; an earlier tree)",
        "k501_all": "K-501 (k501_all; an earlier tree, an earlier judge)",
        "batch1_on_three": "batch1_on_three (L-722, L-725, L-726 on the frozen tree)"}


def read(path: Path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def table(head: List[str], rows: List[List[object]]) -> List[str]:
    lines = ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
    for row in rows:
        lines.append("| " + " | ".join("-" if cell is None or cell == "" else str(cell) for cell in row) + " |")
    return lines


def moment(text) -> Optional[datetime.datetime]:
    try:
        return datetime.datetime.fromisoformat(str(text)).replace(tzinfo=None)
    except (TypeError, ValueError):
        return None


def end_line(path: Path) -> Optional[dict]:
    """The last `END {...}` line of a log, or None."""
    try:
        lines = Path(path).read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return None
    for line in reversed(lines):
        if line.startswith("END "):
            try:
                return json.loads(line[4:])
            except ValueError:
                return None
    return None


# ------------------------------------------------------------------------------------------------ runs and samples
def run_facts(run_id: str) -> dict:
    """What a run folder says about its state: when, what was tried, the four fingerprints, where the state came from."""
    info = read(RUNS / run_id / "run.json") or {}
    summary_run = (read(RUNS / run_id / "summary.json") or {}).get("run") or {}
    prints = info.get("fingerprint_start") or info.get("fingerprint_end") or summary_run.get("fingerprint") or {}
    state = info.get("state") if isinstance(info.get("state"), dict) else {}
    return {"run": run_id, "started": str(info.get("started") or ""), "finished": str(info.get("finished") or ""),
            "try": info.get("try") or None, "jobs": info.get("jobs"), "dry_run": bool(info.get("dry_run")),
            "rejudged_from": info.get("rejudged_from"), "label": info.get("label"),
            "prints": {name: str((prints.get(name) or {}).get("sha256") or "")[:12] for name in PARTS},
            "from": state.get("from") or "", "seconds": info.get("seconds")}


def sample(run_id: str, row_id: str, facts: Optional[dict] = None) -> Optional[dict]:
    """One judged sample of a row: the judge's numbers, how the engine ended, what it cost. None when the run did
    not run the row."""
    folder = RUNS / run_id
    record = read(folder / row_id / "row.json")
    if not record:
        return None
    numbers = loop_rows.numbers(folder, row_id)
    score = read(folder / row_id / "score.json") or {}
    engine = read(folder / row_id / "out" / "run.json") or {}
    gate = engine.get("gate") if isinstance(engine.get("gate"), dict) else {}
    refused = [f"{item.get('rule')}: {str(item.get('detail'))[:110]}" for item in gate.get("breaks") or []
               if isinstance(item, dict)] if gate.get("ok") is False else []
    facts = facts or run_facts(run_id)
    return {"run": run_id, "row": row_id, "scored": bool(numbers.get("scored")), "score": numbers.get("score"),
            "unconnected": numbers.get("unconnected"), "routed_pct": numbers.get("routed_pct"),
            "drc_errors": numbers.get("drc_errors"), "hard_rule_breaks": numbers.get("hard_rule_breaks"),
            "invalid": list(score.get("invalid") or []), "exit_code": record.get("exit_code"),
            "seconds": record.get("seconds"), "limit": record.get("time_limit_s"),
            "ended_at_limit": bool(record.get("ended_at_limit") or record.get("over_limit")),
            "ended": record.get("ended"), "error": record.get("error"),
            "peak_mb": record.get("peak_memory_mb"), "board": str(score.get("board_sha256") or "")[:12],
            "checkpoint": engine.get("returned_checkpoint"), "refused": refused,
            "on": list(numbers.get("switched_on") or []), "met": list(numbers.get("switches_met") or []),
            "try": facts.get("try"), "state": (facts["prints"].get("engine"), facts["prints"].get("knowledge")),
            "judge": facts["prints"].get("judge"), "started": facts.get("started")}


def earlier_runs(new_run: str) -> List[dict]:
    """Every run since K-501 that can hold a sample: no dry run, no view, no folder of boards judged again, not the
    new run itself. Oldest first."""
    found = []
    for folder in sorted(RUNS.iterdir()):
        name = folder.name
        if not folder.is_dir() or name == new_run or name.endswith("_view") or name.endswith(".rejudged"):
            continue
        facts = run_facts(name)
        if not facts["started"] or facts["started"] < SINCE or facts["dry_run"]:
            continue
        found.append(facts)
    return sorted(found, key=lambda facts: facts["started"])


def samples_of(row_id: str, runs: List[dict]) -> List[dict]:
    out = []
    for facts in runs:
        one = sample(facts["run"], row_id, facts)
        if one is not None:
            out.append(one)
    return out


def spread_of(samples: List[dict]) -> dict:
    """The largest difference between two NOTHING-TRIED samples of ONE state, in routed %, DRC errors, hard rules."""
    groups: Dict[Tuple[str, str], List[dict]] = {}
    for one in samples:
        if not one["try"]:
            groups.setdefault(one["state"], []).append(one)
    best = {"routed_pct": 0.0, "drc_errors": 0, "hard_rule_breaks": 0, "no_board": False, "basis": [], "groups": len(groups),
            "samples": len(samples), "nothing_tried": sum(len(group) for group in groups.values()), "known": False}
    for state, group in groups.items():
        if len(group) < 2:
            continue
        best["known"] = True
        scored = [one for one in group if one["scored"]]
        if scored and len(scored) < len(group):
            best["no_board"] = True
        for name in ("routed_pct", "drc_errors", "hard_rule_breaks"):
            values = [one[name] for one in scored if isinstance(one[name], (int, float))]
            if len(values) >= 2 and max(values) - min(values) > best[name]:
                best[name] = round(max(values) - min(values), 2) if name == "routed_pct" else max(values) - min(values)
        best["basis"].append(f"{len(group)} of state {state[0]}/{state[1]} ({', '.join(one['run'] for one in group)})")
    return best


def spread_text(spread: dict) -> str:
    if not spread["known"]:
        return f"0 (one sample a state; {spread['nothing_tried']} with nothing tried, {spread['samples']} in all)"
    return (f"routed {spread['routed_pct']:.2f}, DRC {spread['drc_errors']}, hard {spread['hard_rule_breaks']}"
            + (", a no-board end" if spread["no_board"] else "")
            + f" ({spread['nothing_tried']} with nothing tried, {spread['samples']} in all)")


def worse(new: dict, old: Optional[dict], spread: dict) -> Tuple[List[str], List[str]]:
    """(in what `new` is worse than `old`, in what it is worse BEYOND the row's spread)."""
    if old is None or not old["scored"]:
        return [], []
    if not new["scored"]:
        return ["no board"], ([] if spread["no_board"] else ["no board"])
    found, beyond = [], []
    if new["invalid"] and not old["invalid"]:
        text = "the result is NOT VALID (" + "; ".join(map(str, new["invalid"]))[:120] + ")"
        found.append(text)
        beyond.append(text)
    lost = (old["routed_pct"] or 0) - (new["routed_pct"] or 0)
    if lost > 0:
        found.append(f"routed % {old['routed_pct']:.2f} -> {new['routed_pct']:.2f}")
        if lost > spread["routed_pct"] + 1e-9:
            beyond.append(f"routed % {old['routed_pct']:.2f} -> {new['routed_pct']:.2f} (spread {spread['routed_pct']:.2f})")
    for name, word in (("drc_errors", "DRC errors"), ("hard_rule_breaks", "hard rules")):
        more = (new[name] or 0) - (old[name] or 0)
        if more > 0:
            found.append(f"{word} {old[name]} -> {new[name]}")
            if more > spread[name]:
                beyond.append(f"{word} {old[name]} -> {new[name]} (spread {spread[name]})")
    return found, beyond


def moved(new: dict, old: Optional[dict]) -> str:
    """How the row ends otherwise than a sample: the differences in words, or 'the same board' / 'the same numbers'."""
    if old is None:
        return "-"
    if not new["scored"] and not old["scored"]:
        return "no board, as there (exit " + str(new["exit_code"]) + (")" if new["exit_code"] == old["exit_code"] else f", there {old['exit_code']})")
    if not new["scored"]:
        return f"NO BOARD (there S {old['score']})"
    if not old["scored"]:
        return f"A BOARD (there none, exit {old['exit_code']})"
    if new["board"] and new["board"] == old["board"]:
        return "the same board, byte for byte"
    parts = []
    if new["score"] != old["score"]:
        parts.append(f"S {(new['score'] or 0) - (old['score'] or 0):+.3f}")
    if new["unconnected"] != old["unconnected"]:
        parts.append(f"open {old['unconnected']} -> {new['unconnected']}")
    if new["drc_errors"] != old["drc_errors"]:
        parts.append(f"DRC {old['drc_errors']} -> {new['drc_errors']}")
    if new["hard_rule_breaks"] != old["hard_rule_breaks"]:
        parts.append(f"hard {old['hard_rule_breaks']} -> {new['hard_rule_breaks']}")
    if bool(new["invalid"]) != bool(old["invalid"]):
        parts.append("valid " + ("yes -> NO" if new["invalid"] else "no -> yes"))
    return "; ".join(parts) if parts else "another board, the same numbers"


def cells(one: Optional[dict]) -> List[object]:
    """S / open / routed % / DRC / hard of a sample, for a table."""
    if one is None:
        return ["not run", "", "", "", ""]
    if not one["scored"]:
        return [f"NO BOARD (exit {one['exit_code']})", "", "", "", ""]
    return [f"{one['score']:.3f}", one["unconnected"], f"{one['routed_pct']:.2f}", one["drc_errors"], one["hard_rule_breaks"]]


def how_it_ended(one: dict) -> str:
    if one.get("error"):
        return "THE RUNNER: " + str(one["error"])[:120]
    if one.get("ended") == "memory":
        return "ended for memory"
    if one["refused"]:
        return "the gate refused the result (" + "; ".join(one["refused"])[:200] + ")"
    if one["ended_at_limit"]:
        return "ended at its limit"
    if one["checkpoint"]:
        return "it returned its checkpoint"
    if one["checkpoint"] is False:
        return "last board accepted"
    return "-"


def mean39(samples: Dict[str, Optional[dict]], rows: List[str]) -> float:
    """The mean of the rows' scores as the frozen script takes it: a row without a board counts 0."""
    return sum((samples[row]["score"] or 0.0) if samples.get(row) and samples[row]["scored"] else 0.0 for row in rows) / len(rows)


# ------------------------------------------------------------------------------------------------ the job, the load
def job_of(job_id: Optional[str], name: str = "k504_run") -> dict:
    """The job tool's own record of the run's job: job.json and the END line of its log.txt (the newest job of the
    name when no id is given)."""
    folder = None
    if job_id:
        folder = JOBS / job_id
    elif JOBS.is_dir():
        candidates = sorted(path for path in JOBS.iterdir() if path.is_dir() and f"_{name}_" in path.name)
        folder = candidates[-1] if candidates else None
    if folder is None or not folder.is_dir():
        return {}
    job = read(folder / "job.json") or {}
    return {"id": folder.name, "job": job, "end": end_line(folder / "log.txt")}


def load_over(started: Optional[datetime.datetime], finished: Optional[datetime.datetime]) -> Optional[dict]:
    try:
        with LOAD.open(encoding="ascii") as handle:
            lines = [dict(row, when=moment(row["time"])) for row in csv.DictReader(handle)]
    except OSError:
        return None
    if not started or not finished:
        return None
    inside = [line for line in lines if line["when"] and started <= line["when"] <= finished]
    cpu = [(float(line["cpu_pct_mean"]), float(line.get("seconds_since_last") or 0) or 1.0) for line in inside
           if line.get("cpu_pct_mean") not in ("", "None", None)]
    if not cpu:
        return {"lines": len(inside)}
    number = lambda name: [float(line[name]) for line in inside if str(line.get(name, "")).replace(".", "", 1).isdigit()]  # noqa: E731
    others = [int(float(line["other_jobs"])) for line in inside if str(line.get("other_jobs", "")).isdigit()]
    ram, commit = number("ram_free_mb"), number("commit_free_mb")
    return {"lines": len(inside), "cpu_mean": round(sum(value * weight for value, weight in cpu) / sum(weight for _, weight in cpu), 1),
            "cpu_max": max(value for value, _ in cpu), "ram_free_min_mb": min(ram) if ram else None,
            "commit_free_min_mb": min(commit) if commit else None,
            "other_jobs_mean": round(sum(others) / len(others), 2) if others else None,
            "other_jobs_max": max(others) if others else None}


def kept_list(kept: Path) -> Optional[str]:
    """The lines `kept:` / `reverted:` of the kept state's knowledge/improvements.yaml, as they stand in the copy."""
    try:
        lines = (kept / "engine" / "knowledge" / "improvements.yaml").read_text(encoding="utf-8").splitlines()
    except OSError:
        return None
    wanted = [line.strip() for line in lines if line.strip().startswith(("kept:", "reverted:", "overrides:"))]
    return "; ".join(wanted) or None


# ------------------------------------------------------------------------------------------------ the report
def build(args) -> Tuple[List[str], dict]:
    run_id = args.run
    folder = RUNS / run_id
    manifest = loop_rows.manifest_rows()
    rows = [row["id"] for row in manifest]
    by_id = {row["id"]: row for row in manifest}
    summary = read(folder / "summary.json") or {}
    info = read(folder / "run.json") or {}
    facts = run_facts(run_id)
    runs = earlier_runs(run_id)
    new = {row: sample(run_id, row, facts) for row in rows}
    ran = [row for row in rows if new[row] is not None]
    notes = (read(Path(args.notes) if Path(args.notes).is_absolute() else ROOT / args.notes) or {}) if args.notes else {}
    out: List[str] = ["# The new baseline (K-504): one full run of the 39 rows on the tree with phase 3 complete", ""]
    out += ["The owner's order of 2026-12-03 19:46 (D-310): the improvement loop is halted until phase 3 is complete (B-334: B-303R in "
            "force; K-302), B-323 and B-510 are in the tree and ONE full run of the 39 rows on that state is the new baseline. This file "
            "holds what that run measured. **No verdict hangs on it**: it is the state every later round is read against, and the loop "
            "goes on only on the owner's word.", ""]
    data: dict = {"run": run_id, "made": datetime.datetime.now().astimezone().isoformat(timespec="seconds"), "rows": {}}
    if not ran:
        out += [f"**The run `{run_id}` has no judged row yet** (results/runs/{run_id}/ holds no row.json).", ""]
        return out, data

    # ---- the run
    job = job_of(args.job)
    end = job.get("end") or {}
    job_json = job.get("job") or {}
    prints = facts["prints"]
    summary_run = summary.get("run") or {}
    out += ["## The run", ""]
    out.append(f"- Run `{run_id}`: {len(ran)} of {len(rows)} rows judged, {sum(1 for row in ran if new[row]['scored'])} with a board and a score; "
               f"`--jobs {facts['jobs']}`; started {facts['started'][:19].replace('T', ' ')}, finished {facts['finished'][:19].replace('T', ' ') or 'NOT YET'}"
               + (f"; {float(info.get('seconds') or 0):.0f} s" if info.get("seconds") else "") + ".")
    if job:
        out.append(f"- The job: `{job['id']}` - started {str(job_json.get('started') or '')[:19].replace('T', ' ')}, "
                   + (f"ended {str(job_json.get('ended') or end.get('finished') or '')[:19].replace('T', ' ')} ({job_json.get('why') or end.get('why') or '-'}), "
                      f"exit {job_json.get('exit_code') if job_json.get('exit_code') is not None else end.get('exit')}, {job_json.get('seconds') or end.get('seconds')} s, "
                      f"peak {job_json.get('peak_mb')} MB in its process tree ({job_json.get('peak_committed_mb')} MB committed)"
                      if job_json.get("ended") or end else "NOT ENDED YET")
                   + ("; the tool's END line is there" if end else "; NO END LINE: the job is incomplete") + ".")
    else:
        out.append("- The job: no folder of a job `k504_run` in tmp/checker-b/jobs/ (give `--job JOB_ID`).")
    resumed = [item for item in info.get("resumed") or [] if isinstance(item, dict)]
    if resumed:                                               # a run that was cut (an outage, a stop) and went on with --resume
        first = info.get("fingerprint_start") or {}
        parts_text = []
        for item in resumed:
            then = item.get("fingerprint") or {}
            other = [name for name in PARTS if (then.get(name) or {}).get("sha256") != (first.get(name) or {}).get("sha256")]
            parts_text.append(f"{str(item.get('time') or '')[:19].replace('T', ' ')} with {len(item.get('rows_kept') or [])} judged rows kept, "
                              + ("the same state as at the start" if not other else "ANOTHER STATE THAN AT THE START in " + ", ".join(other)))
        out.append(f"- **THE RUN WAS CUT AND RESUMED {len(resumed)} time(s)** (`--resume`: a row that had its row.json is kept, every other row "
                   "is run from its start on a snapshot taken again): " + "; ".join(parts_text) + ".")
    out.append(f"- The state it executed (the runner's fingerprints, a snapshot of the tree): engine {prints['engine'] or '-'}, judge {prints['judge'] or '-'}, "
               f"knowledge {prints['knowledge'] or '-'}, judge inputs {prints['judge_inputs'] or '-'}; "
               + ("ONE STATE from the first row to the last" if summary_run.get("one_state") else
                  ("NOT ONE STATE: " + ", ".join(summary_run.get("parts_changed") or []) if summary_run else "the summary is not written yet"))
               + f"; the human references it was scored against: stamp {summary_run.get('baseline') or info.get('baseline') or '-'}, "
               f"{summary_run.get('baseline_stale', info.get('baseline_stale', '-'))!s} of them judged by another judge"
               + (f" ({len(info.get('baseline_judged_again') or [])} were judged again first)" if info.get("baseline_judged_again") else "") + ".")
    tried = sorted({name for row in ran for name in new[row]["on"]})
    out.append(f"- Tried: {'NOTHING (`try` of run.json is empty; no row had a switch on)' if not facts['try'] and not tried else 'SOMETHING WAS ON: try=' + str(facts['try']) + ', rows had on: ' + ', '.join(tried)}.")
    kept = (ROOT / args.kept) if args.kept and not Path(args.kept).is_absolute() else (Path(args.kept) if args.kept else None)
    kept_json = read(kept / "kept.json") if kept else None
    if kept_json:
        same = bool(kept_json.get("kept_is_the_run"))
        out.append(f"- The kept state (evidence; never to be changed): `{args.kept}` - copied {str(kept_json.get('time') or '')[:19].replace('T', ' ')} from the run's snapshot; "
                   + ("it IS the state of the run (the four fingerprints)" if same else "IT IS NOT THE STATE OF THE RUN")
                   + (f"; its knowledge/improvements.yaml says `{kept_list(kept)}`" if kept_list(kept) else "") + ".")
    else:
        out.append(f"- The kept state: NOT THERE (`{args.kept}` holds no kept.json).")
    memory = summary_run.get("memory") or info.get("memory") or {}
    if memory:
        out.append(f"- Memory (the runner's watch): the largest row tree {memory.get('peak_memory_mb')} MB; rows above its bound: {', '.join(memory.get('rows_above_limit') or []) or 'none'}; "
                   f"rows ended for memory: {', '.join(memory.get('rows_ended') or []) or 'none'}; the PC short of memory by something outside the run: "
                   f"{memory.get('short_outside') if not isinstance(memory.get('short_outside'), list) else len(memory.get('short_outside'))} time(s); least free {memory.get('free_min_mb')} MB.")
    load = load_over(moment(facts["started"]), moment(facts["finished"]) or datetime.datetime.now())
    if load and load.get("cpu_mean") is not None:
        out.append(f"- The load (tmp/checker-b/loop_load_fine.csv, {load['lines']} lines inside the run): CPU {load['cpu_mean']} % on average, {load['cpu_max']} % at most; "
                   f"RAM free at least {load['ram_free_min_mb']} MB, commit free at least {load['commit_free_min_mb']} MB; jobs of other chats beside it "
                   f"{load['other_jobs_mean']} on average, {load['other_jobs_max']} at most.")
    else:
        out.append("- The load: no line of tmp/checker-b/loop_load_fine.csv lies inside the run.")
    out.append("")
    out += list(notes.get("head") or []) + ([""] if notes.get("head") else [])

    # ---- the references of each row
    nothing: Dict[str, Optional[dict]] = {}
    last: Dict[str, Optional[dict]] = {}
    side_b: Dict[str, Optional[dict]] = {}
    second: Dict[str, Optional[dict]] = {}
    spreads: Dict[str, dict] = {}
    for row in rows:
        nothing[row] = next((one for one in (sample(name, row) for name in NOTHING_KEPT if name != run_id) if one is not None), None)
        last[row] = next((one for one in (sample(name, row) for name in (f"step2_{row}_off", "batch1_on_three") if name != run_id)
                          if one is not None), None)
        second[row] = sample(f"step2_{row}_off2", row)
        side_b[row] = sample(f"step2_{row}_b", row)
        spreads[row] = spread_of(samples_of(row, runs))
    last_or_only = {row: last[row] or nothing[row] for row in rows}

    # ---- the totals
    out += ["## The mean of the 39 rows", ""]
    new_mean = mean39(new, rows)
    out.append(f"- **This run: {summary.get('total_score') if summary else 'NO SUMMARY YET'}** (the frozen `bench/score.py total`; {summary.get('rows_scored', '-')} of "
               f"{summary.get('rows_total', '-')} rows with a score; by stage: {json.dumps(summary.get('stage_scores') or {})}; the human originals over the scored rows: "
               f"{summary.get('human_total_score', '-')}). Added up here from the rows' score.json, a row without a board counting 0: {new_mean:.3f} over {len(rows)} rows.")
    with_nothing = [row for row in rows if nothing[row] is not None]
    out.append(f"- Nothing kept, the same sum: {mean39(nothing, rows):.3f} - {sum(1 for row in rows if nothing[row] and nothing[row]['run'] == 'batch1_off')} rows of `batch1_off` "
               f"and {sum(1 for row in rows if nothing[row] and nothing[row]['run'] != 'batch1_off')} rows of K-501 ({len(with_nothing)} of {len(rows)} rows have such a sample). "
               f"THIS RUN AGAINST IT: {new_mean - mean39(nothing, rows):+.3f} on the mean of the {len(rows)}.")
    out.append(f"- Each row's last judged sample (on a kept state where it has one: {sum(1 for row in rows if last[row])} rows; else the sample above), the same sum: "
               f"{mean39(last_or_only, rows):.3f}. THIS RUN AGAINST IT: {new_mean - mean39(last_or_only, rows):+.3f} on the mean of the {len(rows)}.")
    judges = sorted({one["judge"] for one in list(nothing.values()) + list(last.values()) if one and one["judge"]})
    out.append("- One judge? " + (f"every sample beside the run was judged by the run's judge {prints['judge']}" if judges == [prints["judge"]] else
                                 f"THE SAMPLES BESIDE THE RUN WERE JUDGED BY {', '.join(judges) or '-'}, THE RUN BY {prints['judge'] or '-'} - a difference may be the judge's") + ".")
    out.append("")

    # ---- acceptance
    out += ["## `bench/score.py acceptance` on the run's summary", ""]
    if (folder / "summary.json").is_file():
        called = subprocess.run([sys.executable, str(ROOT / "bench" / "score.py"), "acceptance", str(folder / "summary.json")],
                                cwd=str(ROOT), capture_output=True, text=True)
        try:
            verdict = json.loads(called.stdout)
        except ValueError:
            verdict = None
        if verdict is None:
            out += [f"The call failed (exit {called.returncode}): `{(called.stderr or called.stdout).strip()[-300:]}`", ""]
        else:
            data["acceptance"] = verdict
            for stage, found in verdict.items():
                extra = "; ".join(f"{key}: {json.dumps(value)}" for key, value in found.items() if key not in ("pass", "boards", "needed"))
                out.append(f"- **{stage}: {'PASS' if found.get('pass') else 'NOT PASSED'}** - {len(found.get('boards') or [])} rows meet the stage's limit, "
                           f"{found.get('needed')} needed ({', '.join(found.get('boards') or []) or 'none'})" + (f"; {extra}" if extra else "") + ".")
            out += ["", f"Repeat: `python bench/score.py acceptance results/runs/{run_id}/summary.json`.", ""]
    else:
        out += ["No summary.json yet: the run has not ended.", ""]

    # ---- table 1: the 39 rows
    out += ["## The 39 rows of this run", ""]
    body = []
    for row in rows:
        one = new[row]
        if one is None:
            body.append([f"`{row}`", "NOT RUN YET"] + [""] * 10)
            continue
        clock = loop_rows.time_bound(folder, by_id[row])
        body.append([f"`{row}`"] + cells(one) + ["yes" if one["scored"] and not one["invalid"] else ("-" if not one["scored"] else "NO: " + "; ".join(map(str, one["invalid"]))[:80]),
                                                  one["exit_code"], f"{round(one['seconds'] or 0)} of {one['limit']}", round(one["peak_mb"] or 0),
                                                  how_it_ended(one), "; ".join(clock)[:150], one["board"]])
    out += table(["Row", "S", "Open", "Routed %", "DRC errors", "Hard rules", "Valid", "Exit", "Seconds of the limit", "Peak MB", "How it ended",
                  "The clock's signs", "Board sha256"], body)
    out.append("")

    # ---- table 2: beside nothing kept, beside the last judged sample
    out += ["## Each row beside `nothing kept` and beside its last judged sample on a kept state", "",
            "S / open / routed % / DRC errors / hard rules. `Nothing kept`: `batch1_off` (B1), else K-501 judged again (K5). `Last sample`: the off side of the second "
            "step (S2), else `batch1_on_three` (ON3); a row with neither was last judged in the column before.", ""]
    body = []
    named: List[str] = []
    inside: List[str] = []
    otherwise: List[str] = []
    for row in rows:
        one = new[row]
        if one is None:
            body.append([f"`{row}`", "NOT RUN YET"] + [""] * 8)
            continue
        base, recent = nothing[row], last[row]
        reference = recent or base
        tag = lambda sample_: "-" if sample_ is None else {"batch1_off": "B1", "batch1_on_three": "ON3"}.get(sample_["run"], "S2" if sample_["run"].startswith("step2_") else "K5")  # noqa: E731
        found, beyond = worse(one, reference, spreads[row])
        also = []
        if side_b[row] is not None:
            found_b, beyond_b = worse(one, side_b[row], spreads[row])
            if beyond_b:
                beyond = beyond + [f"against side b (L-734 on): {text}" for text in beyond_b]
            elif found_b:
                also.append("worse than side b (L-734 on) inside its spread: " + "; ".join(found_b))
        flag = ("**NAMED: " + "; ".join(beyond) + "**") if beyond else (("worse inside its spread: " + "; ".join(found)) if found else "")
        if beyond:
            named.append(f"`{row}` - {'; '.join(beyond)} [last sample: {reference['run'] if reference else '-'}; the row's spread: {spread_text(spreads[row])}]")
        elif found or also:
            inside.append(f"`{row}` - {'; '.join(found + also)} [last sample: {reference['run'] if reference else '-'}; the row's spread: {spread_text(spreads[row])}]")
        change = moved(one, reference)
        if reference is not None and change not in ("the same board, byte for byte", "another board, the same numbers") and not change.startswith("no board, as there"):
            otherwise.append(f"`{row}`: {change} (against {reference['run']})")
        score_text = lambda sample_: "-" if sample_ is None else ("NO BOARD" if not sample_["scored"] else "/".join(str(cell) for cell in cells(sample_)))  # noqa: E731
        delta = lambda sample_: "-" if sample_ is None else f"{((one['score'] or 0.0) if one['scored'] else 0.0) - ((sample_['score'] or 0.0) if sample_['scored'] else 0.0):+.3f}"  # noqa: E731
        body.append([f"`{row}`", score_text(one), f"{tag(base)}: {score_text(base)}", delta(base), moved(one, base),
                     f"{tag(recent)}: {score_text(recent)}" if recent else "-", delta(recent) if recent else "-", moved(one, recent) if recent else "-",
                     spread_text(spreads[row]), flag + ("; " if flag and also else "") + "; ".join(also)])
        data["rows"][row] = {"new": one, "nothing_kept": base, "last_sample": recent, "side_b": side_b[row], "second_off": second[row],
                             "spread": spreads[row], "worse": found, "worse_beyond_spread": beyond,
                             "time_bound": loop_rows.time_bound(folder, by_id[row])}
    out += table(["Row", "This run", "Nothing kept", "dS", "Against it", "Last sample on a kept state", "dS", "Against it", "The row's spread (one state, nothing tried)",
                  "Worse than its last sample?"], body)
    out.append("")

    # ---- the rows of the second step that have more than one sample of their state
    extra = [row for row in rows if new[row] is not None and (second[row] is not None or side_b[row] is not None)]
    if extra:
        out += ["### Rows the second step sampled more than once", "",
                "`off2`: a second run of the kept state with nothing tried, started in the same second as `off`. `b`: L-734 + L-733 on that state - L-734 is kept "
                "since (D-301), L-733 acted on no side.", ""]
        body = []
        for row in extra:
            body.append([f"`{row}`", "/".join(str(cell) for cell in cells(new[row])), "/".join(str(cell) for cell in cells(last[row])) if last[row] else "-",
                         "/".join(str(cell) for cell in cells(second[row])) if second[row] else "-",
                         "/".join(str(cell) for cell in cells(side_b[row])) if side_b[row] else "-",
                         moved(new[row], side_b[row]) if side_b[row] else "-"])
        out += table(["Row", "This run", "S2 off", "S2 off2", "S2 b (L-734 + L-733)", "This run against b"], body)
        out.append("")

    # ---- what moved, what is worse
    out += ["## Rows that end otherwise than their last judged sample", ""]
    out += [f"- {text}" for text in otherwise] or ["- None: every row ends as its last judged sample did."]
    same = [row for row in ran if (last_or_only[row] is not None and new[row]["board"] and new[row]["board"] == last_or_only[row]["board"])]
    out += ["", f"{len(same)} of {len(ran)} rows published the board of their last judged sample byte for byte"
            + (": " + ", ".join(f"`{row}`" for row in same) if same else "") + ".", ""]
    out += ["## Rows worse than their last judged sample in routed %, DRC errors or hard rules", ""]
    out.append("**NAMED - worse beyond the spread the row has shown** (each gets one side-by-side pair before the owner is told):")
    out += [f"- {text}" for text in named] or ["- none"]
    out += ["", "Worse, inside the spread the row has shown:"]
    out += [f"- {text}" for text in inside] or ["- none"]
    out.append("")

    # ---- time
    bound = [(row, loop_rows.time_bound(folder, by_id[row])) for row in ran]
    bound = [(row, reasons) for row, reasons in bound if reasons]
    out += ["## Rows bound by time", "", f"{len(bound)} of {len(ran)} rows (the rule of bench/loop_rows.py: at its limit, at 90 % of a limit or a budget, a block out of its time):", ""]
    out += [f"- `{row}`: {'; '.join(reasons)[:260]}" for row, reasons in bound] or ["- none"]
    out.append("")
    # a row OVER its limit (my finding of 2026-12-04 at B-305's second look: since M1 a run that ends by its clock ends
    # 2 to 4 s later, and one probe under load ended 7 s over a limit of 60 s; bench/score.py counts over_time from the
    # first second) - every such row is named with its seconds
    over = [(row, float(new[row]["seconds"]), float(new[row]["limit"])) for row in ran
            if new[row].get("seconds") and new[row].get("limit") and float(new[row]["seconds"]) > float(new[row]["limit"])]
    out += [f"Over its time limit (bench/score.py counts `over_time` from the first second; the seconds are the row's own, as the "
            f"runner measured its process): {len(over)} of {len(ran)} rows.", ""]
    out += [f"- `{row}`: {seconds:.1f} s of {limit:.0f} s ({seconds - limit:+.1f} s)" for row, seconds, limit in over] or ["- none"]
    out.append("")
    out += list(notes.get("tail") or []) + ([""] if notes.get("tail") else [])
    out += [f"Made {data['made']} by `python bench/verify/k504_report.py` from results/runs/{run_id}/ and the runs since K-501 "
            f"({len(runs)} run folders read for the samples).", ""]
    data.update({"mean": {"summary": summary.get("total_score"), "added_here": round(new_mean, 3), "nothing_kept": round(mean39(nothing, rows), 3),
                          "last_samples": round(mean39(last_or_only, rows), 3)},
                 "fingerprint": prints, "job": job.get("id"), "named": named, "worse_inside_spread": inside, "otherwise": otherwise,
                 "time_bound": {row: reasons for row, reasons in bound}, "rows_judged": len(ran),
                 "over_limit": {row: round(seconds - limit, 1) for row, seconds, limit in over},
                 "rows_scored": sum(1 for row in ran if new[row]["scored"]), "one_state": summary_run.get("one_state"),
                 "resumed": len(resumed)})
    return out, data


def end_lines(data: dict) -> List[str]:
    """What the coordinator gets when the run has ended: the facts in a few lines, the NAMED rows first."""
    mean = data.get("mean") or {}
    prints = data.get("fingerprint") or {}
    lines = [f"K-504 runs ended - run {data.get('run')}, job {data.get('job') or '-'}: {data.get('rows_judged')} of 39 rows judged, {data.get('rows_scored')} with a board; "
             f"THE MEAN OF THE 39: {mean.get('summary')} (nothing kept, batch1_off / K-501: {mean.get('nothing_kept')}; the rows' last judged samples: {mean.get('last_samples')}); "
             f"one state: {data.get('one_state')}; engine {prints.get('engine')}, judge {prints.get('judge')}, knowledge {prints.get('knowledge')}, judge inputs {prints.get('judge_inputs')}"
             + (f"; THE RUN WAS CUT AND RESUMED {data.get('resumed')} time(s)" if data.get("resumed") else "") + "."]
    named = data.get("named") or []
    lines.append("NAMED (worse than its last judged sample beyond the row's spread - one side-by-side pair each): " + (" | ".join(named) if named else "NONE") + ".")
    inside = data.get("worse_inside_spread") or []
    lines.append("Worse inside its spread: " + (" | ".join(inside) if inside else "none") + ".")
    acceptance = data.get("acceptance") or {}
    lines.append("bench/score.py acceptance: " + ("; ".join(f"{stage} {'PASS' if found.get('pass') else 'NOT PASSED'} ({len(found.get('boards') or [])} of {found.get('needed')} needed)"
                                                            for stage, found in acceptance.items()) or "not called") + ".")
    lines.append(f"Bound by time: {len(data.get('time_bound') or {})} rows ({', '.join(data.get('time_bound') or {}) or 'none'}).")
    over = data.get("over_limit") or {}
    lines.append("Over its time limit: " + (", ".join(f"{row} {seconds:+.1f} s" for row, seconds in over.items()) if over else "no row") + ".")
    lines.append(rejudge_cost())
    return lines


def rejudge_cost(job_id: str = "K-501_k501_rejudge_20261202-201545") -> str:
    """What a rejudge of the 39 rows takes (the coordinator asked for it in the END line): the last one that ran,
    read from the job tool's own record - K-501's boards judged again on K-223's judge."""
    job = read(JOBS / job_id / "job.json") or {}
    if not job.get("seconds"):
        return f"A rejudge of the 39 rows: NOT MEASURED HERE (no record of job {job_id})."
    return (f"A rejudge of the 39 rows (`bench/run_benchmark.py rejudge RUN --jobs 3`): {float(job['seconds']):.0f} s and a peak of "
            f"{float(job.get('peak_mb') or 0):.0f} MB when K-501's 39 rows were judged again (job {job_id}, "
            f"{str(job.get('started') or '')[:16].replace('T', ' ')}).")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--run", default="k504_baseline")
    parser.add_argument("--job", help="the job id of the run (default: the newest tmp/checker-b/jobs/*_k504_run_*)")
    parser.add_argument("--kept", default="tmp/checker-b/k504_kept")
    parser.add_argument("--notes", help="a JSON file {'head': [..], 'tail': [..]}: sentences of CHECKER-B")
    parser.add_argument("--out", default=str(REPORT))
    parser.add_argument("--json", default=str(DATA))
    parser.add_argument("--look", action="store_true", help="print the report, write nothing")
    parser.add_argument("--end-line", action="store_true", help="print the lines for the coordinator, write nothing")
    args = parser.parse_args(argv)
    lines, data = build(args)
    text = "\n".join(lines)
    if args.end_line:
        print("\n".join(end_lines(data)))
        return 0
    if args.look:
        sys.stdout.write(text)
        return 0
    target = Path(args.out) if Path(args.out).is_absolute() else ROOT / args.out
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8", newline="\n")
    data_target = Path(args.json) if Path(args.json).is_absolute() else ROOT / args.json
    data_target.write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    print(f"written: {target.relative_to(ROOT).as_posix()} ({len(lines)} lines; sha256 {hashlib.sha256(text.encode('utf-8')).hexdigest()[:12]}) and "
          f"{data_target.relative_to(ROOT).as_posix()}")
    print("\n".join(end_lines(data)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
