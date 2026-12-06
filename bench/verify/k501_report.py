"""K-501: results/place_benchmark.md - the full benchmark of `pcbx all` (place rows) and `pcbx route` (route rows).

    python bench/verify/k501_report.py [--run k501_all] [--again k501_again] [--before route_own]
                                       [--load tmp/checker-b/k501_load.csv] [--out results/place_benchmark.md]

Read-only on the run folders; it runs no row and judges nothing. Every number is taken from summary.json, run.json,
row.json, score.json and the engine's own run.json of the rows. The table of the 39 rows is made by
`python -m pcbx.checker.batch run-table` (the same tool as for every run), the E8 section by bench/verify/k501_e8.py,
the list of time-bound rows by the rule of bench/loop_rows.py (90 % of a limit or a budget, or more).
"""
import collections
import csv
import datetime
import json
import pathlib
import re
import subprocess
import sys
import time

ROOT = pathlib.Path(__file__).resolve().parents[2]
RUNS = ROOT / "results" / "runs"
PYTHON = sys.executable
NEAR = 0.9


def read(path):
    try:
        return json.loads(pathlib.Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def short(fingerprint, name):
    return str(((fingerprint or {}).get(name) or {}).get("sha256", ""))[:12] or "-"


def rows_of(summary):
    return {entry["row"]: entry for entry in (summary or {}).get("rows", [])}


def time_bound(folder, row):
    """The rule of bench/loop_rows.py, kept in step with it: why a row counts as bound by time."""
    record = read(folder / row["id"] / "row.json") or {}
    reasons = []
    limit = float(record.get("time_limit_s") or row.get("time_limit_s") or 0)
    seconds = record.get("seconds")
    if record.get("ended_at_limit") or record.get("over_limit"):
        reasons.append("ended at its limit")
    elif limit and isinstance(seconds, (int, float)) and seconds >= NEAR * limit:
        reasons.append(f"{seconds:.0f} of {limit:.0f} s")
    if record.get("ended") == "memory":
        reasons.append("ended for memory")
    placement = read(folder / row["id"] / "out" / "placement.json") or {}
    out, near = [], []
    for block in placement.get("blocks") or []:
        route = block.get("route") or {}
        if route.get("out_of_time"):
            out.append(str(block.get("id")))
        elif route.get("budget_s") and isinstance(route.get("seconds"), (int, float)) \
                and route["seconds"] >= NEAR * float(route["budget_s"]):
            near.append(f"{block.get('id')} {route['seconds']:.0f} of {float(route['budget_s']):.0f} s")
    if out:
        reasons.append("block out of its time: " + ", ".join(out))
    if near:
        reasons.append("block at 90 % of its budget or more: " + ", ".join(near))
    loop = placement.get("loop") or {}
    if loop.get("time_limit_s") and isinstance(loop.get("seconds"), (int, float)) \
            and loop["seconds"] >= NEAR * float(loop["time_limit_s"]):
        reasons.append(f"the blocks' stage {loop['seconds']:.0f} of {float(loop['time_limit_s']):.0f} s")
    return reasons


def mean(values):
    values = [value for value in values if isinstance(value, (int, float))]
    return sum(values) / len(values) if values else None


DIGITS = {"routed_pct": 2, "time_s": 0, "score": 3, "eng_score": 2}
# what the coordinator told CHECKER-B about rows of k501_all - quoted in the table as told, not as measured here
TOLD = {
    "video_4layer.place": "its exit 3 is the GATE's count, not the placement - two bars of thermal spokes of 0.5 mm2 were "
                          "counted as pieces of the +5V plane (ACCEPTANCE_NOTES N-023s; task K-223). The row is run once more "
                          "for the loop's baseline when K-223 and B-504R are in the tree.",
    "royalblue54l_feather.place": "its exit 3 is the placement's (task B-509).",
}


def number(value, digits=3):
    return "-" if value is None else (f"{value:.{digits}f}" if isinstance(value, float) else str(value))


def shown(entry, name):
    """A number of a summary row as the tables show it: per cent with two decimals, seconds whole, S with three."""
    value = (entry or {}).get(name)
    if isinstance(value, (int, float)) and not isinstance(value, bool) and name in DIGITS:
        return f"{float(value):.{DIGITS[name]}f}"
    return number(value)


def main(argv):
    def option(name, default):
        return argv[argv.index(name) + 1] if name in argv else default

    run_id = option("--run", "k501_all")
    again_id = option("--again", "k501_again")
    before_id = option("--before", "route_own")
    load_path = pathlib.Path(option("--load", str(ROOT / "tmp" / "checker-b" / "k501_load.csv")))
    out = pathlib.Path(option("--out", str(ROOT / "results" / "place_benchmark.md")))
    folder = RUNS / run_id
    summary_path = pathlib.Path(option("--summary", str(folder / "summary.json")))   # another file: a look while it runs
    summary, info = read(summary_path), read(folder / "run.json") or {}
    if summary is None:
        print(f"{summary_path} is not there: the run has not ended")
        return 1
    manifest = json.loads((ROOT / "bench" / "manifest.json").read_text(encoding="utf-8"))["rows"]
    rows = rows_of(summary)
    run = summary.get("run") or {}
    memory = run.get("memory") or info.get("memory") or {}
    # the summary carries a count of the times the PC was short of memory, run.json the list of them
    episodes = (info.get("memory") or {}).get("short_outside")
    episodes = episodes if isinstance(episodes, list) else []
    short_count = memory.get("short_outside")
    short_count = len(short_count) if isinstance(short_count, list) else int(short_count or 0)
    # the frozen summary's `human_total_score` covers only the rows that have a result; the human total over all the
    # rows is read from the references themselves (results/baseline/<row>/score.json)
    human_all = [(read(ROOT / "results" / "baseline" / row["id"] / "score.json") or {}).get("score") for row in manifest]
    human_all = [value for value in human_all if isinstance(value, (int, float))]
    scored_rows = [row for row in rows.values() if isinstance(row.get("score"), (int, float)) and not row.get("missing")]
    lines = ["# Place + route benchmark: `pcbx all` on the place rows, `pcbx route` on the route rows (task K-501)", ""]
    lines.append(f"Written {time.strftime('%Y-%m-%dT%H:%M:%S')}+05:30 by `python bench/verify/k501_report.py` (CHECKER-B). ONE "
                 f"full run of `bench/run_benchmark.py`: the engine runs `pcbx route` on the frozen route input of each of the "
                 f"21 route rows (the human placement, every track and via removed) and `pcbx all` on the frozen place input "
                 f"of each of the 18 place rows (the parts beside the board, no copper) inside the row's time limit; the "
                 f"frozen `bench/score.py` judges what comes back with the judge of that state, beside the human original of "
                 f"the same board (the baseline of K-222). Human numbers stand in brackets. Nothing was adjusted.")
    lines.append("")

    # ---- 1. the run
    lines += ["## 1. The run", "", "| | |", "|---|---|",
              f"| Run folder | `results/runs/{run_id}` |",
              f"| Label | {summary.get('label')} |",
              f"| Started / finished | {info.get('started')} / {info.get('finished')} |",
              f"| Wall time | {number((info.get('seconds') or 0) / 60.0, 1)} min |",
              f"| Rows side by side | {run.get('jobs')} |",
              f"| Backend of the route stage | {run.get('backend') or 'the engine default (`own`)'} |",
              f"| Engine (the snapshot the run executed) | `{short(run.get('fingerprint'), 'engine')}` |",
              f"| Judge | `{short(run.get('fingerprint'), 'judge')}` |",
              f"| Knowledge | `{short(run.get('fingerprint'), 'knowledge')}` |",
              f"| Inputs of the judge | `{short(run.get('fingerprint'), 'judge_inputs')}` |",
              f"| One state from the first row to the last | {'yes' if run.get('one_state') else 'NO: ' + ', '.join(run.get('parts_changed') or [])} |",
              f"| Human references not of this judge | {run.get('baseline_stale')} |",
              f"| Rows with a result | {summary.get('rows_scored')} of {summary.get('rows_total')} |",
              f"| **Total score** (mean of S over the 39 rows, a row without a result counts 0) | **{summary.get('total_score')}** "
              f"(human over the same {len(human_all)} rows: {sum(human_all) / max(1, len(human_all)):.3f}) |",
              f"| Mean of S over the {len(scored_rows)} rows with a result | "
              f"{sum(row['score'] for row in scored_rows) / max(1, len(scored_rows)):.3f} (human on those rows: "
              f"{summary.get('human_total_score')} - what the frozen summary calls `human_total_score`) |",
              f"| By stage | " + ", ".join(f"{stage} {value}" for stage, value in (summary.get('stage_scores') or {}).items()) + " |",
              f"| Largest process tree of a row | {memory.get('peak_memory_mb')} MB |",
              f"| Rows above {memory.get('row_limit_mb', 3072)} MB | {', '.join(memory.get('rows_above_limit') or []) or 'none'} |",
              f"| Rows ended because the PC ran out of memory | {', '.join(str(entry.get('row', entry)) if isinstance(entry, dict) else str(entry) for entry in (memory.get('rows_ended') or [])) or 'none'} |",
              f"| Least free memory of the PC during the run | {memory.get('free_min_mb')} MB |",
              f"| Times the PC was short of memory by something outside the run | {short_count}"
              + ("".join(f"; {str(episode.get('from'))[11:19]} - {str(episode.get('to'))[11:19]} (least "
                         f"{episode.get('free_min_mb')} MB free, largest row then `{episode.get('largest_row')}` with "
                         f"{episode.get('largest_row_mb')} MB)" for episode in episodes)) + " |"]
    samples = []
    if load_path.is_file():
        with open(load_path, newline="", encoding="ascii", errors="replace") as handle:
            for entry in csv.DictReader(handle):
                try:
                    samples.append((entry["time"], float(entry["cpu_pct"]), float(entry["free_mb"])))
                except (KeyError, ValueError):
                    continue
        started, finished = str(info.get("started"))[:19], str(info.get("finished"))[:19]
        samples = [sample for sample in samples if started <= sample[0] <= finished]
    if samples:
        cpu = [sample[1] for sample in samples]
        free = [sample[2] for sample in samples]
        lines.append(f"| Load of the PC while the run was going ({len(samples)} looks of mine, irregular) | CPU {min(cpu):.0f} - "
                     f"{max(cpu):.0f} %, mean {sum(cpu) / len(cpu):.0f} %; free memory {min(free):.0f} - {max(free):.0f} MB |")
    lines += ["", "The PC (15.8 GB of memory, 12 logical processors) was shared with five other chats; beside the run they ran "
              "jobs of their own under the start gate in force at the hour (D-203 / D-221, from 15:03 D-230, from 16:26 "
              "D-236: a job of at most 600 MB that leaves 2 GB free; one job a chat, two from 16:26). A row's limit is "
              "wall-clock time: every time and every result here was measured under that load.", ""]

    # ---- 2. the rows
    table_file = ROOT / "tmp" / "checker-b" / f"{run_id}_table.md"
    table_file.parent.mkdir(parents=True, exist_ok=True)
    made = subprocess.run([PYTHON, "-m", "pcbx.checker.batch", "run-table", str(summary_path), "--title",
                           "2. The 39 rows", "--out", str(table_file)], cwd=str(ROOT), capture_output=True, text=True)
    if made.returncode == 0 and table_file.is_file():
        lines += table_file.read_text(encoding="utf-8").rstrip("\n").splitlines() + [""]
    else:
        lines += ["## 2. The 39 rows", "", f"`run-table` failed: {(made.stderr or made.stdout)[-300:]}", ""]
    # the table shows the human reference of every quantity but the open connections (it has their routed %):
    # they are read from the references themselves
    human_open = {}
    for row in manifest:
        reference = read(ROOT / "results" / "baseline" / row["id"] / "score.json") or {}
        human_open[row["id"]] = (reference.get("unconnected"), reference.get("connections_total"))
    open_rows = [f"`{row_id}` {value[0]} of {value[1]}" for row_id, value in human_open.items() if value[0]]
    lines += [f"Unconnected of the human references (the table gives their routed %; KiCad's count in the baseline of "
              f"K-222): 0 on {sum(1 for value in human_open.values() if value[0] == 0)} of the {len(human_open)} rows"
              + ("; open connections of the others: " + ", ".join(open_rows) if open_rows else "") + ". A human reference "
              "has no run time.", ""]

    # ---- 3. by stage
    lines += ["## 3. By stage", "",
              "| Stage | Rows | With a result | 100 % routed | 0 DRC errors | 100 % routed, 0 DRC errors, no hard rule broken, "
              "inside the limit | A hard rule broken | Exit 0 / 1 / other | Mean S over all rows of the stage, a row without "
              "a result counts 0 (human over all its rows) | Mean S over the rows with a result (human on those rows) |",
              "|---|---|---|---|---|---|---|---|---|---|"]
    for stage in ("route", "place"):
        chosen = [row for row in manifest if row["stage"] == stage]
        entries = [rows.get(row["id"]) or {} for row in chosen]
        scored = [entry for entry in entries if entry and not entry.get("missing")]
        records = [read(folder / row["id"] / "row.json") or {} for row in chosen]
        exits = collections.Counter(record.get("exit_code") for record in records)
        clean = [entry for entry in scored if entry.get("routed_pct") == 100.0 and not entry.get("drc_errors")
                 and not entry.get("hard_rule_breaks") and not entry.get("over_time") and not entry.get("invalid")]
        humans = [(entry.get("human") or {}).get("score") for entry in scored]
        humans_stage = [(read(ROOT / "results" / "baseline" / row["id"] / "score.json") or {}).get("score") for row in chosen]
        lines.append(f"| {stage} | {len(chosen)} | {len(scored)} | {sum(1 for entry in scored if entry.get('routed_pct') == 100.0)} | "
                     f"{sum(1 for entry in scored if not entry.get('drc_errors'))} | {len(clean)} | "
                     f"{sum(1 for entry in scored if entry.get('hard_rule_breaks'))} | {exits.get(0, 0)} / {exits.get(1, 0)} / "
                     f"{sum(count for code, count in exits.items() if code not in (0, 1))} | "
                     f"{number(mean([entry.get('score', 0.0) for entry in entries]))} ({number(mean(humans_stage))}) | "
                     f"{number(mean([entry.get('score', 0.0) for entry in scored]))} ({number(mean(humans))}) |")
    lines.append("")
    refused = []
    for row in manifest:
        record = read(folder / row["id"] / "row.json") or {}
        engine = record.get("engine") or {}
        gate = engine.get("gate") or {}
        entry = rows.get(row["id"]) or {}
        notes = []
        if not record:
            notes.append("not run")
        elif not record.get("scored"):
            notes.append("NO SCORE: " + str(record.get("error") or ("ended for memory" if record.get("ended") == "memory"
                                                                   else f"exit {record.get('exit_code')}"))
                         + (" - the engine refused its own candidate and published no board (REFUSED.md in the row's out "
                            "folder)" if record.get("exit_code") == 3 else ""))
        if gate and gate.get("ok") is False:
            notes.append("the engine's own gate refused: " + ", ".join(str(item.get("rule", item)) if isinstance(item, dict) else str(item)
                                                                       for item in (gate.get("breaks") or [])[:6]))
        if entry.get("hard_rule_breaks"):
            check = read(folder / row["id"] / "out" / "check.json") or {}
            failed = [str(rule.get("id")) for rule in check.get("hard_rules", []) if rule.get("status") == "fail"]
            notes.append(f"the judge (`pcbx check` with the judge inputs, against the row's input): "
                         f"{entry.get('hard_rule_breaks')} hard rule(s) broken - {', '.join(failed) or 'see check.json'}"
                         + (" - although the engine's own gate had accepted the board" if gate.get("ok") is True else ""))
        if entry.get("invalid"):
            notes.append("invalid: " + "; ".join(str(item) for item in entry["invalid"][:3]))
        if record.get("exit_code") not in (0, 1, None):
            notes.append(f"exit code {record.get('exit_code')}")
        engine_run = read(folder / row["id"] / "out" / "run.json") or {}
        if engine_run.get("returned_unchanged"):
            notes.append("the engine returned the input unchanged")
        elif engine_run.get("returned_checkpoint"):
            notes.append("the engine returned its last checkpoint the judge had accepted (what it laid after it was refused or "
                         "ran out of time)")
        if notes:
            refused.append(f"- `{row['id']}`: " + "; ".join(notes))
    if refused:
        lines += ["Rows with a refusal, a broken hard rule, a returned checkpoint, an exit code other than 0 / 1 or no score:",
                  ""] + refused + [""]
    told = [f"- `{row_id}`: {text}" for row_id, text in TOLD.items() if run_id == "k501_all" and row_id in rows]
    if told:
        lines += ["What the coordinator wrote about two of these rows (2026-12-02 16:54; BUILDER-C's measurement and the "
                  "coordinator's reading - NOT measured by this benchmark, which reports the row as it came):", ""] + told + [""]

    # ---- 4. E8
    section = subprocess.run([PYTHON, str(ROOT / "bench" / "verify" / "k501_e8.py"), "--run", run_id], cwd=str(ROOT),
                             capture_output=True, text=True)
    text = section.stdout.replace("## esc_rev1.place:", "## 4. esc_rev1.place:")
    lines += text.rstrip("\n").splitlines() + [""]

    # ---- 5. time-bound rows
    bound = {row["id"]: time_bound(folder, row) for row in manifest}
    bound = {row_id: reasons for row_id, reasons in bound.items() if reasons}
    lines += ["## 5. Rows bound by time", "",
              f"A row counts as bound by time when it ended at its limit, used {NEAR:.0%} of it or more, or - a place row - "
              f"had a block out of its routing time or within 10 % of its budget, or the blocks' stage within 10 % of its "
              f"share. Such a row depends on the load of the PC; a second run of it need not give the same result "
              f"(section 7). {len(bound)} of {len(manifest)} rows:", ""]
    lines += [f"- `{row_id}`: {'; '.join(reasons)}" for row_id, reasons in bound.items()] or ["- none"]
    lines.append("")

    # the seconds of every row: the engine's step (what the limit is held against), the judging after it, and the
    # wall time of the row from its start to its score - read from the stamps of the row's log.txt
    stamp = re.compile(r"(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2})")
    lines += ["Seconds of each row (the engine's step is what the limit is held against; judging = `pcbx check` with the "
              "judge inputs and the frozen score after it; wall = from the row's start to its score, as the stamps of "
              "its `log.txt` say):", "",
              "| Row | Engine s | Limit s | % of the limit | Judging s | Wall s | Largest process tree MB | Bound by time |",
              "|---|---:|---:|---:|---:|---:|---:|---|"]
    sums = {"engine": 0.0, "wall": 0.0, "judging": 0.0}
    for row in manifest:
        record = read(folder / row["id"] / "row.json") or {}
        seconds, limit = record.get("seconds"), record.get("time_limit_s") or row.get("time_limit_s")
        try:
            stamps = stamp.findall((folder / row["id"] / "log.txt").read_text(encoding="utf-8", errors="replace"))
        except OSError:
            stamps = []
        wall = None
        if len(stamps) >= 2:
            wall = (datetime.datetime.fromisoformat(stamps[-1]) - datetime.datetime.fromisoformat(stamps[0])).total_seconds()
        judging = None                                    # a row the engine refused has no judging step
        if isinstance(wall, float) and isinstance(seconds, (int, float)) and record.get("check"):
            judging = max(0.0, wall - seconds)
        if isinstance(wall, float) and isinstance(seconds, (int, float)):
            wall = max(wall, float(seconds))              # the stamps are whole seconds
        sums["engine"] += seconds or 0.0
        sums["wall"] += wall or 0.0
        sums["judging"] += judging or 0.0
        lines.append(f"| `{row['id']}` | {number(float(seconds), 0) if isinstance(seconds, (int, float)) else '-'} | {limit} | "
                     f"{(str(round(100.0 * seconds / limit)) if isinstance(seconds, (int, float)) and limit else '-')} | "
                     f"{number(float(judging), 0) if judging is not None else '-'} | "
                     f"{number(float(wall), 0) if wall is not None else '-'} | {record.get('peak_memory_mb', '-')} | "
                     f"{'yes' if row['id'] in bound else ''} |")
    lines += [f"| **all {len(manifest)} rows** | {sums['engine']:.0f} | | | {sums['judging']:.0f} | {sums['wall']:.0f} | | "
              f"{len(bound)} rows |", "",
              f"The run took {number((info.get('seconds') or 0) / 60.0, 1)} min with {run.get('jobs')} rows side by side: "
              f"{sums['wall'] / 3600.0:.2f} row-hours in {(info.get('seconds') or 0) / 3600.0:.2f} hours "
              f"({sums['wall'] / max(1.0, float(info.get('seconds') or 0)):.2f} rows at work on average).", ""]

    # ---- 6. the route rows against the router benchmark
    before = rows_of(read(RUNS / before_id / "summary.json"))
    before_run = (read(RUNS / before_id / "summary.json") or {}).get("run") or {}
    if before:
        lines += [f"## 6. The route rows against K-301 (`{before_id}`: the same rows and limits, the engine before the repairs)", "",
                  f"K-301 ran engine `{short(before_run.get('fingerprint'), 'engine')}` with the judge "
                  f"`{short(before_run.get('fingerprint'), 'judge')}`; this run engine `{short(run.get('fingerprint'), 'engine')}` "
                  f"with the judge `{short(run.get('fingerprint'), 'judge')}`. The two judges differ (K-221): a difference of S "
                  f"is the engine's AND the judge's; routed %, open connections, DRC errors and vias are KiCad's counts.", "",
                  "| Row | Routed % K-301 -> now | Open | DRC errors | Vias | Hard rules broken | S K-301 -> now | Seconds |",
                  "|---|---|---|---|---|---|---|---|"]
        better = worse = same = 0
        for row in manifest:
            if row["stage"] != "route":
                continue
            old, new = before.get(row["id"]) or {}, rows.get(row["id"]) or {}

            def pair(name):
                first, second = shown(old, name), shown(new, name)
                return first if first == second else f"{first} -> {second}"

            if (new.get("routed_pct") or 0) > (old.get("routed_pct") or 0):
                better += 1
            elif (new.get("routed_pct") or 0) < (old.get("routed_pct") or 0):
                worse += 1
            else:
                same += 1
            lines.append(f"| `{row['id']}` | {pair('routed_pct')} | {pair('unconnected')} | {pair('drc_errors')} | {pair('vias')} | "
                         f"{pair('hard_rule_breaks')} | {pair('score')} | {pair('time_s')} |")
        lines += ["", f"Routed %: higher on {better} rows, lower on {worse}, the same on {same}. Mean S of the 21 route rows: "
                  f"{number(mean([(before.get(row['id']) or {}).get('score', 0.0) for row in manifest if row['stage'] == 'route']))} -> "
                  f"{number(mean([(rows.get(row['id']) or {}).get('score', 0.0) for row in manifest if row['stage'] == 'route']))}.", ""]

    # ---- 7. run to run
    again = rows_of(read(RUNS / again_id / "summary.json"))
    again_info = read(RUNS / again_id / "run.json") or {}
    again_rows = [row_id for row_id in (again_info.get("rows") or []) if row_id in rows]
    kept = read(ROOT / "tmp" / "checker-b" / "k501_kept" / "engine_copy.json") or {}
    if not again_rows:
        lines += ["## 7. Run to run: not yet measured", "",
                  "No row of this run has been measured a second time yet. Three rows are to be run once more on the same "
                  "state (`public_rp2040_minimal.place`: a block ran past its budget; `esc_rev1.route`: at 93 % of its limit, "
                  "returned its checkpoint; `royalblue54l_feather.route`: ended at 47 % of its limit) - decided with the "
                  "coordinator 2026-12-02 16:58 / 17:05: later, as the first thing of the improvement loop's first judged "
                  "run, so that the verifications that waited for this run could start at once.",
                  "",
                  "The runner removes its snapshot when a run ends, so the state of this run was kept before it ended: "
                  "`tmp/checker-b/k501_kept/` (the engine, the judge and the knowledge base as the snapshot held them"
                  + (f": {', '.join(name + ' ' + str(kept['copy'][name]) for name in ('engine', 'judge', 'knowledge'))}"
                     if isinstance(kept.get("copy"), dict) else "")
                  + "; the judge inputs and the human references as they were). Until the repeats are measured, how far a "
                  "row moves between two runs of one state is not known for this benchmark, and D-219's 0.1 points for the "
                  "total stay ASSUMED.", ""]
    if again_rows:
        again_run = (read(RUNS / again_id / "summary.json") or {}).get("run") or {}
        same_state = all(short(again_run.get("fingerprint"), name) == short(run.get("fingerprint"), name)
                         for name in ("engine", "judge", "knowledge", "judge_inputs"))
        later = bool((again_info.get("state") or {}).get("from"))
        lines += [f"## 7. Run to run: {len(again_rows)} rows measured twice (`{again_id}`)", "",
                  ("The same rows once more, later, started from the kept copy of this run's state "
                   f"(`{(again_info.get('state') or {}).get('from')}`), side by side, " if later
                   else "The same rows once more at the end of the run, side by side, ") +
                  f"{'on the same state (the four fingerprints are equal)' if same_state else 'ON ANOTHER STATE - the fingerprints differ'}"
                  f": {again_info.get('started')} - {again_info.get('finished')}.", "",
                  "| Row | Routed % first / again | Open | DRC errors | Vias | Hard rules broken | Engineering score | S | Seconds | "
                  "Time-bound (first; again) |", "|---|---|---|---|---|---|---|---|---|---|"]
        spread = []
        for row_id in again_rows:
            first, second = rows.get(row_id) or {}, again.get(row_id) or {}
            row = next(entry for entry in manifest if entry["id"] == row_id)

            def both(name):
                return f"{shown(first, name)} / {shown(second, name)}"

            if isinstance(first.get("score"), (int, float)) and isinstance(second.get("score"), (int, float)):
                spread.append(abs(first["score"] - second["score"]))
            lines.append(f"| `{row_id}` | {both('routed_pct')} | {both('unconnected')} | {both('drc_errors')} | {both('vias')} | "
                         f"{both('hard_rule_breaks')} | {both('eng_score')} | {both('score')} | {both('time_s')} | "
                         f"{'; '.join(time_bound(folder, row)) or '-'}; {'; '.join(time_bound(RUNS / again_id, row)) or '-'} |")
        if spread:
            lines += ["", f"Largest difference of S between the two measurements of one row: {max(spread):.3f}; if every one of "
                      f"the 39 rows moved that much the same way the total would move by {max(spread):.3f}, one row alone moves "
                      f"it by {max(spread) / 39:.3f}.", ""]
    out.write_text("\n".join(lines).rstrip("\n") + "\n", encoding="utf-8", newline="\n")
    print(f"written: {out} ({len(lines)} lines)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
