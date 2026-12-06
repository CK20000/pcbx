"""K-503 - the loop's first batch (the night of 2026-12-02): results/loop_batch_1.md from the runs' own files.

    python bench/verify/k503_report.py --look      print the report, write nothing
    python bench/verify/k503_report.py             write results/loop_batch_1.md (start it as a job of K-503 when no
                                                   other job of K-503 is going: the file is the task's output and
                                                   every job of the task hashes it at its start and at its end)

What is read: results/loop_batch_1.json (the batch's steps in the order they were run: which job, which run, which
switches, the minutes of run-start / run-end, the coordinator's verdicts as they were said - kept by CHECKER-B),
the run folders in results/runs/, the views of bench/loop_rows.py, the jobs' folders in tmp/checker-b/jobs/ (job.json
and the END lines). No number in the report is typed: a step whose files are not there yet is said to be not run.
The verdicts are the coordinator's; this file holds what was measured.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path
from typing import Dict, List, Optional

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import judged_diff                                   # noqa: E402
from bench import loop_rows                          # noqa: E402

RUNS = ROOT / "results" / "runs"
BATCH = ROOT / "results" / "loop_batch_1.json"
REPORT = ROOT / "results" / "loop_batch_1.md"
JOBS = ROOT / "tmp" / "checker-b" / "jobs"
PARTS = ("engine", "judge", "knowledge", "judge_inputs")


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


def job_facts(job_id: Optional[str], runner_log: Optional[str] = None) -> dict:
    """What the job tool and the runner wrote about one job: times, exit code, peak memory, the two END lines."""
    if not job_id:
        return {}
    folder = JOBS / job_id
    job = read(folder / "job.json") or {}
    tool_end = end_line(folder / "log.txt")
    logs = [runner_log] if runner_log else []
    if job.get("log"):
        logs += [job["log"], str(job["log"]).replace("_job.log", ".log")]
    runner_end = None
    for name in logs:
        runner_end = end_line(ROOT / name)
        if runner_end and "fingerprint" in runner_end:
            break
    return {"job": job_id, "found": bool(job), "started": job.get("started"), "ended": job.get("ended"),
            "why": job.get("why"), "exit": job.get("exit_code"), "seconds": job.get("seconds"),
            "peak_mb": job.get("peak_mb"), "tool_end": tool_end, "runner_end": runner_end,
            "changed": job.get("changed_while_running")}


def job_sentence(facts: dict) -> str:
    if not facts:
        return "no job named"
    if not facts.get("found"):
        return f"job `{facts['job']}` - its folder is not there"
    if not facts.get("ended"):
        return f"job `{facts['job']}` - started {facts.get('started')}, NOT ENDED when this was written"
    text = (f"job `{facts['job']}` ({str(facts['started'])[11:]} - {str(facts['ended'])[11:]}, {facts.get('why')}, exit "
            f"{facts.get('exit')}, {facts.get('seconds')} s, peak {facts.get('peak_mb')} MB")
    runner = facts.get("runner_end") or {}
    prints = runner.get("fingerprint") or {}
    if prints:
        text += "; the runner's END line: " + ", ".join(f"{name.replace('_', ' ')} {prints.get(name)}" for name in PARTS)
    else:
        text += "; NO END line of the runner with its fingerprints"
    return text + ")"


def prints_of(run_id: str) -> Dict[str, str]:
    info = read(RUNS / run_id / "run.json") or {}
    end = info.get("fingerprint_end") or info.get("fingerprint_start") or {}
    return {name: str((end.get(name) or {}).get("sha256") or "")[:12] for name in PARTS}


def manifest() -> List[dict]:
    return json.loads((ROOT / "bench" / "manifest.json").read_text(encoding="utf-8"))["rows"]


def asked_rows(run_id: str) -> List[dict]:
    info = read(RUNS / run_id / "run.json") or {}
    named = set(info.get("rows") or [])
    return [row for row in manifest() if row["id"] in named]


def pair(first, second) -> str:
    return f"{first}" if first == second else f"{first} -> {second}"


def switches_asked(run_id: str, row_id: str) -> List[str]:
    record = read(RUNS / run_id / row_id / "row.json") or {}
    return list((((record.get("engine") or {}).get("improvements") or {}).get("used")) or [])


def section_state(batch: dict, steps: List[dict]) -> List[str]:
    lines = ["## 1. The state the batch judges, and its runs", ""]
    for note in batch.get("state") or []:
        lines.append(f"- {note}")
    if batch.get("state"):
        lines.append("")
    rows = []
    for step in steps:
        run_id = step.get("run")
        facts = job_facts(step.get("job"), step.get("runner_log"))
        prints = prints_of(run_id) if run_id and (RUNS / run_id / "run.json").is_file() else {}
        if not prints:
            prints = {name: ((facts.get("runner_end") or {}).get("fingerprint") or {}).get(name) for name in PARTS}
        info = read(RUNS / run_id / "run.json") if run_id else None
        rows.append([step.get("what") or step.get("kind"), f"`{run_id}`" if run_id else "-",
                     step.get("try") or ("-" if step.get("kind") != "on" else "?"),
                     len((info or {}).get("rows") or []) or "-",
                     prints.get("engine"), prints.get("judge"), prints.get("knowledge"), prints.get("judge_inputs"),
                     (info or {}).get("baseline"),
                     f"`{step.get('job')}`" if step.get("job") else "not started",
                     (f"{str(facts.get('started'))[11:]} - {str(facts.get('ended'))[11:]}" if facts.get("ended")
                      else ("running" if facts.get("found") else "-")),
                     facts.get("exit"), facts.get("peak_mb")])
    lines += table(["Step", "Run", "PCBX_TRY", "Rows", "Engine", "Judge", "Knowledge", "Judge inputs",
                    "Human references", "Job", "From - to", "Exit", "Peak MB"], rows)
    lines += ["", "The four fingerprints are the runner's (sha256 over the files of pcbx/ without checker/, pcbx/checker/, "
              "knowledge/, results/judge/, first 12); 'Human references' is the fingerprint of the stamps the references "
              "of the run's rows were judged with. A pair OFF / ON is of one snapshot and one judge only when all five "
              "are equal.", ""]
    windows = batch.get("run_windows") or []
    if windows:
        lines += ["Judged-run windows (`run-start` / `run-end`, as the swarm tool stamped them):", ""]
        lines += table(["run-start", "run-end", "What ran in it"],
                       [[window.get("start"), window.get("end") or "open", window.get("what")] for window in windows])
        lines.append("")
    return lines


def section_judge(steps: List[dict]) -> List[str]:
    lines = ["## 2. The human references and K-501 on the judge of K-223", ""]
    baseline = next((step for step in steps if step.get("kind") == "baseline"), None)
    rejudge = next((step for step in steps if step.get("kind") == "rejudge"), None)
    if baseline is None:
        lines += ["The references were not judged again.", ""]
    else:
        facts = job_facts(baseline.get("job"), baseline.get("runner_log"))
        kept = ROOT / (baseline.get("kept_references") or "")
        lines += [f"**The 39 human references** (`bench/run_benchmark.py baseline --force --jobs 3`): {job_sentence(facts)}."]
        if baseline.get("kept_references") and kept.is_dir():
            result = judged_diff.compare(kept, ROOT / "results" / "baseline", baseline=True)
            stamps = (read(ROOT / "results" / "baseline" / "baseline.json") or {}).get("rows", {})
            judges = sorted({str(stamp.get("judge") or "")[:12] for stamp in stamps.values()})
            lines += [f"Against the references as they were before (kept in `{baseline['kept_references']}`): "
                      f"**{result['same']} of {result['rows']} the same** in every repeatable number of score.json, every "
                      f"check item, KiCad's counts and the status of every hard rule; different: {len(result['moved'])}"
                      + (" (" + "; ".join(f"{row}: {', '.join(what[:4])}" for row, what in result["moved"][:6]) + ")"
                         if result["moved"] else "")
                      + f"; the mean human score over {result['rows']} rows {result['mean_old']:.3f} -> "
                      f"{result['mean_new']:.3f}. The stamps of `results/baseline/baseline.json` now name the judge(s) "
                      f"{', '.join(judges)} on {len(stamps)} rows. Repeat: `python bench/verify/judged_diff.py --old "
                      f"{baseline['kept_references']} --new results/baseline --baseline`."]
        for note in baseline.get("notes") or []:
            lines.append(note)
        lines.append("")
    if rejudge is None:
        lines += ["K-501 was not judged again.", ""]
    else:
        facts = job_facts(rejudge.get("job"), rejudge.get("runner_log"))
        source, target = rejudge.get("of") or "k501_all", rejudge.get("run") or "k501_all.rejudged"
        lines += [f"**Run `{source}` judged again** (`bench/run_benchmark.py rejudge {source} --jobs 3` -> "
                  f"`results/runs/{target}/`): {job_sentence(facts)}."]
        if (RUNS / target / "summary.json").is_file():
            before, after = read(RUNS / source / "summary.json") or {}, read(RUNS / target / "summary.json") or {}
            result = judged_diff.compare(RUNS / source, RUNS / target)
            lost = (read(RUNS / target / "run.json") or {}).get("lost") or []
            lines += [f"Total {before.get('total_score')} -> **{after.get('total_score')}** over {after.get('rows_total')} "
                      f"rows ({after.get('rows_scored')} scored; route {(after.get('stage_scores') or {}).get('route')}, "
                      f"place {(after.get('stage_scores') or {}).get('place')}; human {after.get('human_total_score')}). Row "
                      f"by row: **{result['same']} rows the same** in every repeatable number, check item and hard rule "
                      f"status; different: {len(result['moved'])}"
                      + (" (" + "; ".join(f"{row}: {', '.join(what[:4])}" for row, what in result["moved"][:6]) + ")"
                         if result["moved"] else "")
                      + f"; a hard rule with the same status and another text: {len(result['texts'])}"
                      + (f" ({', '.join(result['texts'][:8])})" if result["texts"] else "")
                      + f"; no result on either side: {', '.join(result['no_result']) or 'none'} (a row that published no "
                      f"board has none again); rows that could not be judged again: {len(lost)}. Repeat: `python "
                      f"bench/verify/judged_diff.py --old results/runs/{source} --new results/runs/{target}`."]
        for note in rejudge.get("notes") or []:
            lines.append(note)
        lines.append("")
    return lines


def section_repeats(steps: List[dict]) -> List[str]:
    lines = ["## 3. K-501's three rows a second time on the same state (D-219: what two runs of one state differ by)", ""]
    step = next((item for item in steps if item.get("kind") == "repeats"), None)
    if step is None or not (RUNS / str(step.get("run")) / "run.json").is_file():
        lines += ["Not run yet.", ""]
        return lines
    run_id, source = step["run"], step.get("of") or "k501_all"
    facts = job_facts(step.get("job"), step.get("runner_log"))
    first, second = prints_of(source), prints_of(run_id)
    lines += [f"Run `{run_id}` from the kept state of `{source}` (the old judge on purpose): {job_sentence(facts)}. The "
              f"four fingerprints of the two runs: "
              + ("equal." if first == second else "**NOT equal: " + ", ".join(
                  f"{name} {first.get(name)} / {second.get(name)}" for name in PARTS if first.get(name) != second.get(name)) + ".**"),
              ""]
    rows = []
    for row in asked_rows(run_id):
        old, new = loop_rows.numbers(RUNS / source, row["id"]), loop_rows.numbers(RUNS / run_id, row["id"])
        difference = (round(float(new["score"]) - float(old["score"]), 3)
                      if isinstance(old.get("score"), (int, float)) and isinstance(new.get("score"), (int, float)) else None)
        rows.append([f"`{row['id']}`", pair(old.get("score"), new.get("score"))
                     + (f" ({difference:+.3f})" if difference is not None else ""),
                     pair(old.get("routed_pct"), new.get("routed_pct")), pair(old.get("unconnected"), new.get("unconnected")),
                     pair(old.get("drc_errors"), new.get("drc_errors")),
                     pair(old.get("hard_rule_breaks"), new.get("hard_rule_breaks")), pair(old.get("vias"), new.get("vias")),
                     f"{old.get('seconds')} / {new.get('seconds')}",
                     "; ".join(loop_rows.time_bound(RUNS / source, row)) or "-",
                     "; ".join(loop_rows.time_bound(RUNS / run_id, row)) or "-"])
    lines += table(["Row", f"S {source} -> {run_id}", "Routed %", "Open", "DRC errors", "Hard rules", "Vias",
                    "Seconds", "Time-bound then", "Time-bound now"], rows)
    for note in step.get("notes") or []:
        lines += ["", note]
    lines.append("")
    return lines


def section_off(steps: List[dict]) -> List[str]:
    lines = ["## 4. The common OFF run: every switch off on the frozen snapshot", ""]
    step = next((item for item in steps if item.get("kind") == "off"), None)
    if step is None or not (RUNS / str(step.get("run")) / "run.json").is_file():
        lines += ["Not run yet.", ""]
        return lines
    run_id, history = step["run"], step.get("history") or "k501_all.rejudged"
    facts = job_facts(step.get("job"), step.get("runner_log"))
    summary = read(RUNS / run_id / "summary.json") or {}
    lines += [f"Run `{run_id}`: {job_sentence(facts)}. It is the BEFORE of every change of the batch (D-242); the column "
              f"`{history}` is history - another snapshot.", ""]
    rows, per_switch = [], {}
    for row in asked_rows(run_id):
        now_numbers, then = loop_rows.numbers(RUNS / run_id, row["id"]), loop_rows.numbers(RUNS / history, row["id"])
        asked = switches_asked(run_id, row["id"])
        for switch in asked:
            per_switch.setdefault(switch, []).append(row["id"])
        if not now_numbers.get("ran"):
            rows.append([f"`{row['id']}`", "not judged yet"] + [""] * 9)
            continue
        rows.append([f"`{row['id']}`", now_numbers.get("score") if now_numbers.get("scored") else "NO RESULT (0)",
                     then.get("score") if then.get("scored") else "no result", now_numbers.get("routed_pct"),
                     now_numbers.get("unconnected"), now_numbers.get("drc_errors"), now_numbers.get("hard_rule_breaks"),
                     now_numbers.get("exit_code"), now_numbers.get("seconds"),
                     "; ".join(loop_rows.time_bound(RUNS / run_id, row)) or "-", ", ".join(asked) or "-"])
    lines += table(["Row", "S", f"S in {history}", "Routed %", "Open", "DRC errors", "Hard rules", "Exit", "Seconds",
                    "Time-bound", "Switches its engine asked for"], rows)
    lines += ["", "A switch a row's engine asked for is a place in the code the row came past (`pcbx.improve.on` notes the "
              "id also when the switch is off): the rows a change CAN move, measured. Per switch: "
              + ("; ".join(f"`{switch}` {len(rows_met)} rows ({', '.join(rows_met)})" for switch, rows_met in sorted(per_switch.items()))
                 or "no row's engine asked for a switch") + ".", ""]
    if summary:
        lines += [f"Over its own rows the runner's summary says: total {summary.get('total_score')} over "
                  f"{summary.get('rows_total')} rows, {summary.get('rows_scored')} scored.", ""]
    for note in step.get("notes") or []:
        lines += [note, ""]
    return lines


def section_on(steps: List[dict], number: int) -> List[str]:
    lines = [f"## {number}. The ON runs: each against the OFF run on the same snapshot", ""]
    on_steps = [item for item in steps if item.get("kind") == "on"]
    if not on_steps:
        lines += ["None run yet.", ""]
        return lines
    for step in on_steps:
        run_id, view_id = step.get("run"), step.get("view")
        lines += [f"### `{run_id}` - PCBX_TRY={step.get('try')}" + (f" ({step.get('what')})" if step.get("what") else ""), ""]
        if not run_id or not (RUNS / run_id / "run.json").is_file():
            lines += ["Not run yet.", ""]
            continue
        facts = job_facts(step.get("job"), step.get("runner_log"))
        lines += [f"{job_sentence(facts)}.", ""]
        view = read(RUNS / str(view_id) / "view.json") if view_id else None
        if view is None:
            lines += ["No view made yet (`bench/loop_rows.py view --twice-off`).", ""]
            continue
        off_on = view.get("off_on") or {}
        unequal = [name for name, equal in (off_on.get("parts_equal") or {}).items() if not equal]
        count = len(off_on.get("rows") or [])
        lines += [f"View `results/runs/{view_id}/table.md`. OFF = `{off_on.get('off_run')}`, ON = `{off_on.get('on_run')}`; "
                  "the four fingerprints of the two runs are "
                  + ("equal" if off_on.get("same_snapshot") else f"**NOT EQUAL ({', '.join(unequal)})**")
                  + f". Sum of the differences of S over the {count} rows: **{off_on.get('sum_of_score_differences'):+.3f}** "
                  f"(over 39 rows: {float(off_on.get('sum_of_score_differences') or 0.0) / 39:+.3f})."
                  + (f" No OFF side for: {', '.join(off_on['rows_without_off'])}." if off_on.get("rows_without_off") else ""), ""]
        rows = []
        for item in off_on.get("rows") or []:
            off, on = item.get("off") or {}, item.get("on") or {}
            rows.append([f"`{item['row']}`",
                         pair(off.get("score"), on.get("score"))
                         + (f" ({item['score_difference']:+.3f})" if item.get("score_difference") is not None else ""),
                         pair(off.get("routed_pct"), on.get("routed_pct")), pair(off.get("unconnected"), on.get("unconnected")),
                         pair(off.get("drc_errors"), on.get("drc_errors")),
                         pair(off.get("hard_rule_breaks"), on.get("hard_rule_breaks")),
                         f"{off.get('seconds')} / {on.get('seconds')}",
                         f"{'; '.join(item.get('time_bound_off') or []) or '-'}; {'; '.join(item.get('time_bound_on') or []) or '-'}",
                         ", ".join(item.get("switches_met") or []) or ("NONE" if item.get("met_the_switch") is False else "-"),
                         ", ".join(item.get("worse_in") or []) or "-"])
        lines += table(["Row", "S off -> on", "Routed %", "Open", "DRC errors", "Hard rules", "Seconds off / on",
                        "Time-bound (off; on)", "Switches met", "Worse in"], rows)
        per_switch = off_on.get("rows_per_switch") or {}
        if len(per_switch) > 1:
            lines += ["", "Per switch of the set: " + "; ".join(
                f"`{switch}` met on {len(rows_met)} of {count} rows" + (f" ({', '.join(rows_met)})" if rows_met else "")
                for switch, rows_met in per_switch.items()) + "."]
        same_load = view.get("compare_same_load") or {}
        if "decision" in same_load:
            lines += ["", f"`bench/score.py compare` over all 39 rows, the kept state with these rows' OFF numbers against "
                      f"the same with their ON numbers: {same_load.get('total_before')} -> {same_load.get('total_after')}, "
                      f"{same_load.get('decision')} - {same_load.get('reason')}."]
        for note in step.get("notes") or []:
            lines += ["", note]
        lines.append("")
    return lines


def section_verdicts(batch: dict, number: int) -> List[str]:
    lines = [f"## {number}. The coordinator's verdicts, as they were said", ""]
    verdicts = batch.get("verdicts") or []
    if not verdicts:
        lines += ["None said yet.", ""]
        return lines
    lines += table(["Change", "Verdict", "Said", "In the coordinator's words"],
                   [[item.get("id"), item.get("verdict"), item.get("time"), item.get("text")] for item in verdicts])
    lines.append("")
    return lines


def report(look: bool) -> int:
    batch = read(BATCH)
    if batch is None:
        print(f"no {BATCH}")
        return 2
    steps = batch.get("steps") or []
    lines = ["# The loop's first batch (K-503), the night of 2026-12-02: what was run and what it says", "",
             f"Written {time.strftime('%Y-%m-%dT%H:%M:%S%z')} by `python bench/verify/k503_report.py` from "
             "`results/loop_batch_1.json`, the run folders, the views of `bench/loop_rows.py` and the jobs' END lines. "
             "CHECKER-B ran and scored; the verdicts are the coordinator's (D-243, D-245, D-248). Every row a change "
             "can move is run with the switch OFF and ON on the same snapshot, and those two are compared (D-242); a "
             "number of K-501 beside them is history.", ""]
    for note in batch.get("head") or []:
        lines += [note, ""]
    lines += section_state(batch, steps)
    lines += section_judge(steps)
    lines += section_repeats(steps)
    lines += section_off(steps)
    lines += section_on(steps, 5)
    lines += section_verdicts(batch, 6)
    not_done = batch.get("not_done") or []
    lines += ["## 7. What was not run or not measured", ""]
    lines += [f"- {note}" for note in not_done] or ["Nothing is named yet."]
    text = "\n".join(lines).rstrip("\n") + "\n"
    if look:
        print(text)
        return 0
    REPORT.write_text(text, encoding="utf-8", newline="\n")
    print(f"written: {REPORT} ({len(text.splitlines())} lines)")
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--look", action="store_true")
    args = parser.parse_args(argv)
    return report(args.look)


if __name__ == "__main__":
    sys.exit(main())
