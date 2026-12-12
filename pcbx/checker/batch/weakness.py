"""
pcbx.checker.batch.weakness - where the score of a benchmark run is lost (CHECKER-B; task K-212, INTERFACES 5.9).

    data = analyse(run_dir, manifest, baseline_dir, score_py)     results/runs/<run>/weakness.json
    text = markdown(data)                                         results/runs/<run>/weakness.md
    python -m pcbx.checker.batch weakness RUN_DIR [--manifest F] [--baseline DIR] [--score-py F]

The improvement loop takes its hypotheses from this file (INTERFACES 10.1, step 1): the weakest metric, the rows and
the checks that cost most, the most common blocker of an open connection, the kinds of deviation, the rows that ran
into their time limit.

Nothing is judged here. The row score is  S = 100 x (0.50 R + 0.15 D + 0.20 E + 0.10 C + 0.05 V)  (ACCEPTANCE 7);
the frozen script wrote the five parts of every row into its score.json. "Lost points" of a part in a row are
100 x weight x (1 - part): they add up to 100 - S. A row without a result loses 100 points ("no result"), an
invalid result too ("invalid"). Averaged over the rows of the run they are the points missing from the total.
Inside E and C the loss is split over the checks exactly as the script weighs them:
    E:  weight of the check x (items failed / items of the check) / sum of the weights of the checks that apply
    C:  critical items failed in the check / critical items of the row
An item's cost is what its row would gain if this one item passed. Blocker classes and deviation kinds are the
engine's own words (open_nets.csv, deviations.csv), counted - not checked.
"""
from __future__ import annotations

from pathlib import Path
from typing import Dict, List, Optional

from .report import (CHECK_NAMES, cap_info, cap_lines, check_sort_key, error_cell, fmt, frozen_checks, frozen_weights,
                     manifest_rows, now, open_cell, read_json, relative, table)

PARTS = ("routed", "drc", "engineering", "critical", "vias")
PART_NAMES = {"routed": "R - routed % (x placed % in a place row)", "drc": "D - DRC errors: 1 / (1 + errors)",
              "engineering": "E - engineering score", "critical": "C - critical-net checks",
              "vias": "V - vias against the human count", "no_result": "no result (the run wrote no board)",
              "invalid": "invalid result (ACCEPTANCE 3)"}
NEAR_LIMIT = 0.98            # a run that used 98 % of its limit "ran to its limit"
WORST_ITEMS = 10
NOT_CHECKED = "no check.json"     # the name under which a result that was not checked loses all of E and C
MEMORY_ROW_MB = 3072         # a row whose process tree is above this is listed in the report - nothing else
#                              follows from it (pcbx v2: no memory rule); the limit of a v1 run wins


def _add(counts: dict, key, amount=1) -> None:
    counts[key] = counts.get(key, 0) + amount


def _sorted_counts(counts: dict) -> dict:
    return dict(sorted(counts.items(), key=lambda pair: (-pair[1], str(pair[0]))))


def row_losses(score: Optional[dict], weights: Dict[str, float]) -> Dict[str, float]:
    """Points a row lost, per part of the score; they add up to 100 - S."""
    if not score:
        return {"no_result": 100.0}
    if score.get("invalid"):
        return {"invalid": 100.0}
    parts = score.get("score_parts") or {}
    return {name: round(100.0 * weights.get(name, 0.0) * (1.0 - float(parts.get(name, 0.0))), 4) for name in PARTS}


def check_losses(score: dict, weights: Dict[str, float], checks: Dict[str, tuple]) -> Dict[str, float]:
    """Points of a row's score lost in each check (E and C together), as the frozen script weighs the checks.
    A row whose result has no check.json loses all of E and C under the name "no check.json"."""
    if not score.get("check_present"):
        return {NOT_CHECKED: round(100.0 * (weights.get("engineering", 0.0) + weights.get("critical", 0.0)), 4)}
    per_check = {check_id: entry for check_id, entry in (score.get("per_check") or {}).items()
                 if entry.get("applicable") and entry.get("total")}
    weight_sum = sum(checks.get(check_id, (0, False))[0] for check_id in per_check)
    critical_total = sum(entry["total"] for check_id, entry in per_check.items() if checks.get(check_id, (0, False))[1])
    lost: Dict[str, float] = {}
    for check_id, entry in per_check.items():
        weight, critical = checks.get(check_id, (0, False))
        failed = entry["total"] - entry["passed"]
        points = 0.0
        if weight_sum:
            points += 100.0 * weights.get("engineering", 0.0) * weight * (failed / entry["total"]) / weight_sum
        if critical and critical_total:
            points += 100.0 * weights.get("critical", 0.0) * failed / critical_total
        if points:
            lost[check_id] = round(points, 4)
    return lost


def item_costs(score: dict, check: Optional[dict], weights: Dict[str, float], checks: Dict[str, tuple]) -> List[dict]:
    """Every failed item of a row's check.json with what the row's score would gain if this one item passed."""
    if not check or not score.get("check_present"):
        return []
    per_check = {check_id: entry for check_id, entry in (score.get("per_check") or {}).items()
                 if entry.get("applicable") and entry.get("total")}
    weight_sum = sum(checks.get(check_id, (0, False))[0] for check_id in per_check)
    critical_total = sum(entry["total"] for check_id, entry in per_check.items() if checks.get(check_id, (0, False))[1])
    items = []
    for entry in check.get("checks", []):
        check_id = entry.get("id")
        if check_id not in per_check or not entry.get("applicable", True):
            continue
        weight, critical = checks.get(check_id, (0, False))
        cost = 0.0
        if weight_sum:
            cost += 100.0 * weights.get("engineering", 0.0) * weight / (weight_sum * per_check[check_id]["total"])
        if critical and critical_total:
            cost += 100.0 * weights.get("critical", 0.0) / critical_total
        for item in entry.get("items", []):
            if item.get("pass") is not True:
                items.append({"check": check_id, "item": item.get("item"), "value": item.get("value"),
                              "limit": item.get("limit"), "unit": item.get("unit"), "note": item.get("note") or "",
                              "cost": round(cost, 4)})
    return items


def why_no_result(record: dict) -> str:
    if record.get("error"):
        return str(record["error"])[:120]
    if record.get("ended") == "memory":
        numbers = record.get("memory") or {}
        return (f"ended: memory - the PC ran out of memory (process tree {fmt(numbers.get('tree_mb'), 0)} MB, "
                f"{fmt(numbers.get('free_mb'), 0)} MB free)")
    if record.get("refused"):
        return "refused by the hard-rule gate: " + str(record["refused"])[:120]
    if record.get("ended_at_limit"):
        return "ended at the time limit + 60 s"
    if record.get("board") and not record.get("scored"):
        return f"a board was written (exit {record.get('exit_code')}) but the judge gave no score"
    if not record:
        return "the row was not run"
    return f"exit code {record.get('exit_code')}, no board"


def analyse(run_dir, manifest=None, baseline_dir=None, score_py=None) -> dict:
    """Everything weakness.md shows, as data (weakness.json). `run_dir`: results/runs/<run>."""
    run_dir = Path(run_dir)
    summary = read_json(run_dir / "summary.json") or {}
    run = read_json(run_dir / "run.json") or {}
    weights, checks = frozen_weights(score_py), frozen_checks(score_py)
    rows_manifest = {row["id"]: row for row in manifest_rows(manifest)}
    chosen = [row_id for row_id in (run.get("rows") or [row.get("row") for row in summary.get("rows", [])])
              if row_id in rows_manifest] or list(rows_manifest)
    records = run.get("records") or {}
    data: dict = {"schema": 1, "generated": now(), "run_id": run.get("run_id") or run_dir.name,
                  "label": summary.get("label") or run.get("label"), "time": summary.get("time"),
                  "note": summary.get("note"), "full": len(chosen) == len(rows_manifest), "rows_total": len(rows_manifest),
                  "rows_run": len(chosen), "weights": weights, "try": run.get("try"), "jobs": run.get("jobs"),
                  "notes": []}
    if not weights or not checks:
        data["notes"].append("the weights of the frozen bench/score.py could not be read: nothing is attributed")
    lost_metric: Dict[str, float] = {}
    gap_human: Dict[str, float] = {}
    gap_rows = 0
    per_check: Dict[str, dict] = {}
    drc_types: Dict[str, int] = {}
    drc_rows: Dict[str, List[str]] = {}
    blockers: Dict[str, int] = {}
    open_classes: Dict[str, int] = {}
    kinds: Dict[str, int] = {}
    steps: Dict[str, int] = {}
    exit_codes: Dict[str, int] = {}
    gate_breaks: Dict[str, int] = {}
    rows, items, at_limit, unlogged, refused, touched, switch = [], [], [], [], [], [], {"told": 0, "used": 0}
    memory_rows: List[dict] = []
    open_reporting = open_total = deviation_reporting = deviation_total = 0
    seconds_total = limits_total = 0.0
    for row_id in chosen:
        row = rows_manifest[row_id]
        row_dir = run_dir / row_id
        score = read_json(row_dir / "score.json")
        record = read_json(row_dir / "row.json") or records.get(row_id) or {}
        human = read_json(Path(baseline_dir) / row_id / "score.json") if baseline_dir else None
        losses = row_losses(score, weights)
        for name, points in losses.items():
            _add(lost_metric, name, points)
        entry = {"row": row_id, "stage": row["stage"], "tier": row["tier"], "score": (score or {}).get("score", 0.0),
                 "human": (human or {}).get("score"), "lost": losses, "lost_total": round(sum(losses.values()), 3),
                 "status": "ok", "why": "", "routed_pct": (score or {}).get("routed_pct"),
                 "placed_pct": (score or {}).get("placed_pct") if row["stage"] == "place" else None,
                 "unconnected": (score or {}).get("unconnected"), "drc_errors": (score or {}).get("drc_errors"),
                 "vias": (score or {}).get("vias"), "human_vias": ((score or {}).get("human") or {}).get("vias"),
                 "engineering_score": (score or {}).get("engineering_score"),
                 "seconds": record.get("seconds"), "limit": row.get("time_limit_s"), "exit_code": record.get("exit_code"),
                 "cap": cap_info(row_dir / "score.json")}      # KiCad's lists are cut off (ACCEPTANCE_NOTES N-018)
        if not score:
            entry.update(status="no result", why=why_no_result(record))
        elif score.get("invalid"):
            entry.update(status="invalid", why="; ".join(str(problem) for problem in score["invalid"])[:160])
        else:
            if human and human.get("score_parts") and not human.get("invalid"):
                gap_rows += 1
                for name in PARTS:
                    _add(gap_human, name, 100.0 * weights.get(name, 0.0) *
                         (float(human["score_parts"].get(name, 0.0)) - float(score["score_parts"].get(name, 0.0))))
            lost_checks = check_losses(score, weights, checks)
            entry["lost_checks"] = lost_checks
            for check_id, entry_check in (score.get("per_check") or {}).items():
                if not entry_check.get("applicable"):
                    continue
                total = per_check.setdefault(check_id, {"rows": 0, "items": 0, "failed": 0, "lost": 0.0, "where": {}})
                total["rows"] += 1
                total["items"] += entry_check["total"]
                total["failed"] += entry_check["total"] - entry_check["passed"]
            for check_id, points in lost_checks.items():
                total = per_check.setdefault(check_id, {"rows": 0, "items": 0, "failed": 0, "lost": 0.0, "where": {}})
                total["lost"] += points
                total["where"][row_id] = points
            for item in item_costs(score, read_json(row_dir / "out" / "check.json"), weights, checks):
                items.append(dict(item, row=row_id))
            for kind, count in (score.get("drc_errors_by_type") or {}).items():
                _add(drc_types, kind, count)
                drc_rows.setdefault(kind, []).append(row_id)
        seconds = record.get("seconds")
        if isinstance(seconds, (int, float)):
            seconds_total += seconds
            limits_total += row.get("time_limit_s") or 0
            if record.get("ended_at_limit") or seconds >= NEAR_LIMIT * (row.get("time_limit_s") or float("inf")):
                at_limit.append({"row": row_id, "seconds": seconds, "limit": row.get("time_limit_s"),
                                 "ended": bool(record.get("ended_at_limit")), "routed_pct": entry["routed_pct"],
                                 "alive": record.get("alive_at_limit")})
                entry["at_limit"] = True
        if record:
            _add(exit_codes, str(record.get("exit_code")))
        if record.get("peak_memory_mb") is not None or record.get("ended") == "memory":
            memory_rows.append({"row": row_id, "peak_mb": record.get("peak_memory_mb"),
                                "step": record.get("peak_memory_step"), "ended": record.get("ended") == "memory",
                                "numbers": record.get("memory") if record.get("ended") == "memory" else None})
        if record.get("refused"):
            refused.append({"row": row_id, "why": str(record["refused"])[:200]})
        if record.get("input_changed"):
            touched.append({"row": row_id, "files": record["input_changed"][:5]})
        engine = record.get("engine") or {}
        gate = engine.get("gate")
        if isinstance(gate, dict):
            for rule in gate.get("breaks") or []:
                _add(gate_breaks, str(rule))
        improvements = engine.get("improvements")
        if isinstance(improvements, dict) and data["try"]:
            switch["told"] += 1
            switch["used"] += int(data["try"] in (improvements.get("used") or []))
        open_nets = record.get("open_nets")
        if isinstance(open_nets, dict):
            open_reporting += 1
            open_total += open_nets.get("rows", 0)
            for name, count in (open_nets.get("by_blocker_class") or {}).items():
                _add(blockers, name, count)
            for name, count in (open_nets.get("by_class") or {}).items():
                _add(open_classes, name, count)
            judged = ((read_json(row_dir / "out" / "check.json") or {}).get("kicad") or {}).get("unconnected_by_net")
            if isinstance(judged, dict) and len(open_nets.get("names") or []) < 300:
                missing = sorted(set(judged) - set(open_nets.get("names") or []))
                if missing:
                    unlogged.append({"row": row_id, "nets": len(missing), "first": missing[:5]})
        deviations = record.get("deviations")
        if isinstance(deviations, dict):
            deviation_reporting += 1
            deviation_total += deviations.get("rows", 0)
            for name, count in (deviations.get("by_kind") or {}).items():
                _add(kinds, name, count)
            for name, count in (deviations.get("by_recovery_step") or {}).items():
                _add(steps, name, count)
        rows.append(entry)
    count = max(1, len(chosen))
    data["total_score"] = round(sum(entry["score"] or 0.0 for entry in rows) / count, 3)
    humans = [entry["human"] for entry in rows if entry["human"] is not None]
    data["human_total"] = round(sum(humans) / len(humans), 3) if humans else None
    data["lost"] = {"total": round(100.0 - data["total_score"], 3),
                    "per_metric": {name: round(points / count, 3) for name, points in
                                   sorted(lost_metric.items(), key=lambda pair: -pair[1])}}
    data["lost_vs_human"] = {"rows": gap_rows, "per_metric": {name: round(gap_human.get(name, 0.0) / gap_rows, 3)
                                                              for name in PARTS} if gap_rows else {}}
    data["rows"] = sorted(rows, key=lambda entry: (-entry["lost_total"], entry["row"]))
    data["checks"] = [{"check": check_id,
                       "name": "the result was not checked: all of E and C" if check_id == NOT_CHECKED
                       else CHECK_NAMES.get(check_id, ""),
                       "weight": checks.get(check_id, (None, None))[0], "critical": checks.get(check_id, (None, None))[1],
                       "rows": len(total["where"]) if check_id == NOT_CHECKED else total["rows"],
                       "items": total["items"], "failed": total["failed"],
                       "lost": round(total["lost"] / count, 3),
                       "worst_rows": [name for name, _points in sorted(total["where"].items(), key=lambda pair: -pair[1])[:4]]}
                      for check_id, total in sorted(per_check.items(), key=lambda pair: (-pair[1]["lost"],
                                                                                         check_sort_key(pair[0])))]
    data["worst_items"] = sorted(items, key=lambda item: (-item["cost"], item["row"], check_sort_key(item["check"]),
                                                          str(item["item"])))[:WORST_ITEMS]
    data["failed_items"] = len(items)
    data["drc"] = {"by_type": _sorted_counts(drc_types), "rows": {kind: names[:8] for kind, names in drc_rows.items()}}
    data["open_nets"] = {"rows_reporting": open_reporting, "connections": open_total,
                         "by_blocker_class": _sorted_counts(blockers), "by_class": _sorted_counts(open_classes),
                         "not_logged": unlogged}
    data["deviations"] = {"rows_reporting": deviation_reporting, "total": deviation_total,
                          "by_kind": _sorted_counts(kinds), "by_recovery_step": _sorted_counts(steps)}
    data["caps"] = {entry["row"]: entry["cap"] for entry in data["rows"] if entry.get("cap")}
    data["timing"] = {"at_limit": at_limit, "seconds_total": round(seconds_total, 1), "limits_total": limits_total}
    watched = run.get("memory") if isinstance(run.get("memory"), dict) else {}
    limit = watched.get("row_limit_mb") or MEMORY_ROW_MB
    memory_rows.sort(key=lambda entry: (-(entry["peak_mb"] or 0.0), entry["row"]))
    data["memory"] = {"measured": bool(watched.get("measured")) or bool(memory_rows), "row_limit_mb": limit,
                      "free_limit_mb": watched.get("free_limit_mb"), "short_s": watched.get("short_s"),
                      "sample_s": watched.get("sample_s"), "free_min_mb": watched.get("free_min_mb"),
                      "rows_measured": sum(1 for entry in memory_rows if entry["peak_mb"] is not None),
                      "largest": memory_rows[:5],
                      "above": [entry for entry in memory_rows if (entry["peak_mb"] or 0.0) > limit],
                      "ended": [entry for entry in memory_rows if entry["ended"]],
                      "short_outside": list(watched.get("short_outside") or [])}
    data["process"] = {"exit_codes": _sorted_counts(exit_codes), "refused": refused, "input_touched": touched,
                       "gate_breaks": _sorted_counts(gate_breaks), "switch": switch if data["try"] else None,
                       "one_state": not run.get("parts_changed"), "parts_changed": run.get("parts_changed") or [],
                       "baseline_stale": len(run.get("baseline_stale") or [])}
    return data


# --------------------------------------------------------------------------------------------- markdown
def _counts_table(counts: dict, first: str, total: Optional[int] = None) -> List[str]:
    whole = total if total is not None else sum(counts.values())
    return table([first, "Count", "Share"],
                 [[name, count, f"{100.0 * count / whole:.0f} %" if whole else "-"] for name, count in counts.items()], "lrr")


def first_look(data: dict) -> List[str]:
    """The three or four places a hypothesis should start from - read off the numbers above, nothing more."""
    hints = []
    metric = next(iter(data["lost"]["per_metric"].items()), None)
    if metric:
        hints.append(f"The largest loss is **{PART_NAMES.get(metric[0], metric[0])}**: {metric[1]:.2f} of the "
                     f"{data['lost']['total']:.2f} points that are missing from 100.")
    silent = [entry for entry in data["rows"] if entry["status"] != "ok"]
    if silent:
        hints.append(f"{len(silent)} rows have no usable result (each costs {100.0 / max(1, data['rows_run']):.2f} points "
                     f"of the total): " + ", ".join(f"`{entry['row']}` ({entry['why'][:60]})" for entry in silent[:5])
                     + (" ..." if len(silent) > 5 else "") + ".")
    if data["checks"] and data["checks"][0]["lost"] > 0:
        check = data["checks"][0]
        if check["check"] == NOT_CHECKED:
            hints.append(f"**{check['rows']} results were not checked** (no check.json: the judge inputs of the board "
                         f"or the checker are missing): all of E and C is lost there - {check['lost']:.2f} points.")
        else:
            hints.append(f"The check that costs most is **{check['check']} {check['name']}**: {check['lost']:.2f} "
                         f"points, {check['failed']} of {check['items']} items fail" +
                         (f", most in `{check['worst_rows'][0]}`" if check["worst_rows"] else "") + ".")
    blockers = data["open_nets"]["by_blocker_class"]
    if blockers:
        name, count = next(iter(blockers.items()))
        hints.append(f"The most common blocker of an open connection is **{name}**: {count} of "
                     f"{data['open_nets']['connections']} rows of open_nets.csv.")
    if data["timing"]["at_limit"]:
        hints.append(f"{len(data['timing']['at_limit'])} rows ran to their time limit: "
                     + ", ".join(f"`{entry['row']}`" for entry in data["timing"]["at_limit"][:6]) + ".")
    memory = data.get("memory") or {}
    if memory.get("ended"):
        hints.append(f"**{len(memory['ended'])} rows were ended because the PC ran out of memory** (their process "
                     f"tree was above {memory['row_limit_mb']} MB): "
                     + ", ".join(f"`{entry['row']}`" for entry in memory["ended"][:6]) + " - section 11.")
    elif memory.get("above"):
        hints.append(f"{len(memory['above'])} rows held more than {memory['row_limit_mb']} MB of memory: "
                     + ", ".join(f"`{entry['row']}` {fmt(entry['peak_mb'], 0)} MB" for entry in memory["above"][:6])
                     + " - section 11.")
    full = {name: cap for name, cap in (data.get("caps") or {}).items() if cap.get("unconnected_full")}
    if full:
        hints.append(f"{len(full)} rows are at the cap of KiCad's list of unconnected items (499; ACCEPTANCE_NOTES "
                     "N-018): their Routed % reads too low and cannot show progress below 100 %. Open connections by "
                     "KiCad's own connectivity (not scored): "
                     + ", ".join(f"`{name}` {cap['open_true'] if cap.get('open_true') is not None else '?'}"
                                 for name, cap in sorted(full.items())) + ".")
    return hints or ["Nothing stands out: no points are missing."]


def markdown(data: dict) -> str:
    weights = data.get("weights") or {}
    lines = [f"# Weakness report of run {data['run_id']}", "",
             f"{data.get('label') or ''} - {data.get('time') or ''}. Written {data['generated']} by "
             "`python -m pcbx.checker.batch weakness` (CHECKER-B) from the score.json, row.json and check.json of the "
             "rows. Nothing is judged here: the numbers are those of the frozen `bench/score.py` and of `pcbx check`; "
             "blocker classes and deviation kinds are the engine's own words, counted.", "",
             f"Rows of the run: {data['rows_run']} of {data['rows_total']}"
             + ("" if data["full"] else " - **not a full benchmark: it decides nothing**")
             + f". Mean score of these rows: **{data['total_score']:.3f}**"
             + (f" (human {data['human_total']:.3f})" if data.get("human_total") is not None else "")
             + f"; missing from 100: **{data['lost']['total']:.3f}** points."
             + (f" Jobs {data['jobs']}." if data.get("jobs") else "")
             + (f" Tried: `PCBX_TRY={data['try']}`." if data.get("try") else ""), ""]
    if data.get("note"):
        lines += [f"Note of the run: {data['note']}", ""]
    for note in data.get("notes") or []:
        lines += [f"**{note}**", ""]
    lines += ["## 1. Where to look first", ""] + [f"- {hint}" for hint in first_look(data)] + [""]

    lines += ["## 2. Lost points per part of the score", "",
              "S = 100 x (0.50 R + 0.15 D + 0.20 E + 0.10 C + 0.05 V). Lost = mean over the rows of the run of "
              "100 x weight x (1 - part); a row without a result or with an invalid one loses all 100. \"Behind the "
              "human\" = the same difference against the human original of the row (negative: pcbx is ahead).", ""]
    gap = data["lost_vs_human"]["per_metric"]
    lines += table(["Part", "Weight", "Lost points", "Share of what is missing", "Behind the human"],
                   [[PART_NAMES.get(name, name), fmt(weights.get(name)), f"{points:.3f}",
                     f"{100.0 * points / data['lost']['total']:.0f} %" if data["lost"]["total"] else "-",
                     f"{gap[name]:+.3f}" if name in gap else "-"]
                    for name, points in data["lost"]["per_metric"].items()], "lrrrr") + [""]
    if gap:
        lines += [f"\"Behind the human\" is the mean over the {data['lost_vs_human']['rows']} rows that have a valid "
                  "result and a human reference.", ""]

    lines += ["## 3. Lost points per row", "", "Sorted by what the row loses. Time: seconds of the pcbx run / limit.", ""]
    body = []
    for entry in data["rows"]:
        lost = entry["lost"]
        what = entry["status"] if entry["status"] != "ok" else ""
        if entry["why"]:
            what += f": {entry['why']}"
        if entry.get("at_limit"):
            what = (what + "; " if what else "") + "ran to its time limit"
        body.append([f"`{entry['row']}`", fmt(entry["score"], 3), fmt(entry["human"], 3), f"{entry['lost_total']:.2f}"]
                    + [f"{lost[name]:.2f}" if name in lost else "-" for name in PARTS]
                    + [fmt(entry["routed_pct"]), open_cell(entry["unconnected"], entry.get("cap")),
                       error_cell(entry["drc_errors"], entry.get("cap")),
                       f"{fmt(entry['seconds'], 0)} / {fmt(entry['limit'], 0)}", what])
    lines += table(["Row", "Score", "Human", "Lost", "R", "D", "E", "C", "V", "Routed %", "Unconnected", "DRC errors",
                    "Time s", "What"], body, "lrrrrrrrrrrrrl") + [""]
    lines += cap_lines(data.get("caps") or {})

    lines += ["## 4. Lost points per engineering check", "",
              "The loss of E and C split over the checks as the frozen script weighs them (mean over the rows of the "
              "run). \"no check.json\": a result that was not checked loses all of E and C.", ""]
    if data["checks"]:
        lines += table(["Check", "What", "Weight", "Critical", "Rows it applies to", "Items", "Failed", "Lost points",
                        "Costs most in"],
                       [[check["check"], check["name"], fmt(check["weight"]), fmt(check["critical"]), check["rows"],
                         check["items"], check["failed"], f"{check['lost']:.3f}",
                         ", ".join(f"`{name}`" for name in check["worst_rows"]) or "-"] for check in data["checks"]],
                       "llrlrrrrl") + [""]
    else:
        lines += ["No row of this run has a check.json with an applicable check.", ""]

    lines += [f"## 5. The {WORST_ITEMS} worst items", "",
              f"Of {data['failed_items']} failed items: those whose row would gain most if this one item passed.", ""]
    if data["worst_items"]:
        lines += table(["Row", "Check", "Item", "Value", "Limit", "Unit", "Note", "Costs (points of the row)"],
                       [[f"`{item['row']}`", item["check"], item["item"], fmt(item["value"], 3), fmt(item["limit"], 3),
                         item["unit"] or "", item["note"], f"{item['cost']:.3f}"] for item in data["worst_items"]],
                       "lllrrllr") + [""]
    else:
        lines += ["None (no failed item, or no check.json in the run folders).", ""]

    lines += ["## 6. DRC errors by type (scored types, above the inherent ones)", ""]
    if data["drc"]["by_type"]:
        capped = {}                                           # type: rows whose list of that type is full
        for name, cap in (data.get("caps") or {}).items():
            for kind in cap.get("errors_at_cap") or []:
                capped.setdefault(kind, []).append(name)
        lines += table(["Type", "Errors", "Rows"],
                       [[kind, f"at least {count}" if kind in capped else count,
                         ", ".join(f"`{name}`" + (" (list full)" if name in capped.get(kind, []) else "")
                                   for name in data["drc"]["rows"].get(kind, []))]
                        for kind, count in data["drc"]["by_type"].items()], "lrl") + [""]
    else:
        lines += ["None.", ""]

    opens = data["open_nets"]
    lines += ["## 7. Open connections: blocker classes (open_nets.csv of the runs)", "",
              f"{opens['rows_reporting']} rows wrote an open_nets.csv; together {opens['connections']} open connections.", ""]
    if opens["by_blocker_class"]:
        lines += _counts_table(opens["by_blocker_class"], "Blocker class (knowledge/recovery.yaml)") + [""]
        lines += _counts_table(opens["by_class"], "Net class of the open connection") + [""]
    if opens["not_logged"]:
        lines += ["**Open nets that KiCad lists and open_nets.csv does not** (HR-OUT-04: every open net is logged with "
                  "its blocker and two fixes):", ""]
        lines += table(["Row", "Nets not logged", "First"], [[f"`{entry['row']}`", entry["nets"], ", ".join(entry["first"])]
                                                             for entry in opens["not_logged"]], "lrl") + [""]

    deviations = data["deviations"]
    lines += ["## 8. Deviations by kind (deviations.csv of the runs)", "",
              f"{deviations['rows_reporting']} rows wrote a deviations.csv; together {deviations['total']} deviations.", ""]
    if deviations["by_kind"]:
        lines += _counts_table(deviations["by_kind"], "Kind") + [""]
        lines += _counts_table(deviations["by_recovery_step"], "Recovery step") + [""]

    timing = data["timing"]
    lines += ["## 9. Rows that ran to their time limit", "",
              f"Run time of all rows: {timing['seconds_total']:.0f} s of {timing['limits_total']:.0f} s of limits. A row "
              f"is listed when it used at least {NEAR_LIMIT:.0%} of its limit or was ended at the limit + 60 s. "
              "\"Still running\": the processes below the run when the runner ended it (python.exe = KiCad's own "
              "Python or pcbx itself, kicad-cli.exe, java.exe = an external router) - a run that hangs in a child "
              "shows here.", ""]
    if timing["at_limit"]:
        lines += table(["Row", "Seconds", "Limit", "Ended by the runner", "Routed %", "Still running when it was ended"],
                       [[f"`{entry['row']}`", fmt(entry["seconds"], 0), fmt(entry["limit"], 0), fmt(entry["ended"]),
                         fmt(entry["routed_pct"]), ", ".join(entry.get("alive") or []) or ("nothing" if entry["ended"] else "-")]
                        for entry in timing["at_limit"]], "lrrlrl") + [""]
    else:
        lines += ["None.", ""]

    process = data["process"]
    lines += ["## 10. The runs themselves", "",
              "- Exit codes of pcbx (0 done, 1 done with open connections or failed checks, 2 input unusable, 3 refused "
              "by the hard-rule gate, 4 internal error, None = ended by the runner): "
              + (", ".join(f"{code}: {count} rows" for code, count in process["exit_codes"].items()) or "-") + "."]
    if process["refused"]:
        lines += [f"- Refused by the gate ({len(process['refused'])}): "
                  + "; ".join(f"`{entry['row']}` {entry['why'][:100]}" for entry in process["refused"][:6]) + "."]
    if process["gate_breaks"]:
        lines += ["- Hard rules the engine's own gate reported: "
                  + ", ".join(f"{rule} {count}" for rule, count in process["gate_breaks"].items()) + "."]
    if process["input_touched"]:
        lines += [f"- **HR-OUT-01 finding**: {len(process['input_touched'])} rows touched their input folder: "
                  + "; ".join(f"`{entry['row']}` ({', '.join(entry['files'][:2])})" for entry in process["input_touched"][:6]) + "."]
    if process["switch"] is not None:
        lines += [f"- `PCBX_TRY={data['try']}`: the switch was asked in {process['switch']['used']} of "
                  f"{process['switch']['told']} rows whose run.json reports `improvements`."]
    if not process["one_state"]:
        lines += [f"- **NOT ONE STATE**: {', '.join(process['parts_changed'])} changed while the run was going."]
    if process["baseline_stale"]:
        lines += [f"- The human reference of {process['baseline_stale']} rows was not judged by the checker of this run."]

    memory = data.get("memory") or {}
    lines += ["", "## 11. Memory", ""]
    if not memory.get("measured"):
        lines += ["Not measured in this run.", ""]
    else:
        if memory.get("free_limit_mb") is not None:           # a run of v1: its runner could end a row for memory
            rule = (f"(DECISIONS D-148). Only such a row is ended, and only when the PC's free memory has been below "
                    f"{fmt(memory.get('free_limit_mb'))} MB for {fmt(memory.get('short_s'))} s (task K-216).")
        else:                                                  # pcbx v2 (K-006): measured for the report, never acted on
            rule = ("- a threshold of this report alone: the runner starts, delays and ends nothing because of memory "
                    "(pcbx v2: no memory rule).")
        lines += [f"The process tree of every step of a row - the row's python, its KiCad jobs, an external router - "
                  f"was measured every {fmt(memory.get('sample_s'))} s (working set, added up); the peak of "
                  f"{memory['rows_measured']} rows is in their row.json (`peak_memory_mb`). A row is listed when its "
                  f"peak is above {memory['row_limit_mb']} MB {rule} Least free memory of the PC seen during the run: "
                  f"{fmt(memory.get('free_min_mb'), 0)} MB.", ""]
        if memory["above"] or memory["ended"]:
            listed = {entry["row"]: entry for entry in memory["above"] + memory["ended"]}

            def held(entry: dict) -> str:
                """What held the memory of a row that was ended: the largest processes of its tree, in MB."""
                numbers = entry.get("numbers") or {}
                if not entry["ended"]:
                    return "-"
                if not numbers.get("processes"):
                    return "not recorded"
                return (", ".join(f"{process.get('name')} {fmt(process.get('mb'), 0)}" for process in numbers["processes"])
                        + f" ({numbers.get('processes_in_tree')} processes)")

            lines += table(["Row", "Peak MB", "In the step", "Ended for memory", "Tree MB / free MB when it was ended",
                            "The largest processes of its tree then, MB"],
                           [[f"`{entry['row']}`", fmt(entry["peak_mb"], 0), entry.get("step") or "-", fmt(entry["ended"]),
                             f"{fmt((entry.get('numbers') or {}).get('tree_mb'), 0)} / "
                             f"{fmt((entry.get('numbers') or {}).get('free_mb'), 0)}" if entry["ended"] else "-",
                             held(entry)]
                            for entry in listed.values()], "lrllrl") + [""]
        else:
            lines += [f"No row above {memory['row_limit_mb']} MB. The largest: "
                      + (", ".join(f"`{entry['row']}` {fmt(entry['peak_mb'], 0)} MB" for entry in memory["largest"]
                                   if entry["peak_mb"] is not None) or "-") + ".", ""]
        if memory["short_outside"]:
            lines += [f"**The PC was short of memory {len(memory['short_outside'])} time(s) by something outside the "
                      "run** (no row of the run was above the limit, so none was ended): the times of this run were "
                      "measured under that.", ""]
            lines += table(["From", "To", "Least free MB", "Largest row of the run then", "Its MB"],
                           [[str(episode.get("from"))[:19], str(episode.get("to"))[:19], fmt(episode.get("free_min_mb"), 0),
                             f"`{episode.get('largest_row')}`" if episode.get("largest_row") else "-",
                             fmt(episode.get("largest_row_mb"), 0)] for episode in memory["short_outside"]], "llrlr") + [""]
    return "\n".join(lines).rstrip() + "\n"


def write(run_dir, manifest=None, baseline_dir=None, score_py=None) -> dict:
    """weakness.json and weakness.md into the run folder. Returns the data."""
    import json
    run_dir = Path(run_dir)
    data = analyse(run_dir, manifest, baseline_dir, score_py)
    (run_dir / "weakness.json").write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")
    (run_dir / "weakness.md").write_text(markdown(data), encoding="utf-8", newline="\n")
    return data


__all__ = ["analyse", "markdown", "write", "row_losses", "check_losses", "item_costs", "first_look", "relative"]
