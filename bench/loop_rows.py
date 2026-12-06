"""The improvement loop on the rows a change can move: ONE state over all 39 rows made of two runs.

    python bench/loop_rows.py view --kept RUN --new RUN --id VIEW --label "L-720: the pair width" [--try L-720]
                              [--controls ROW,ROW] [--twice-off RUN] [--register]
    python bench/loop_rows.py timebound RUN
    python bench/loop_rows.py artefacts --try L-720 --out DIR [--rows ROW,...] [--state FOLDER]

WHY (coordinator 2026-12-02 11:50 / 11:57, D-219): a full run of the 39 rows takes about seven hours and the loop
closes on 2026-12-03 12:00. A change is therefore judged on every row it CAN move; a row it cannot move keeps the
number of the state in force; the total is taken over all 39. This file does the bookkeeping of that - it runs no
benchmark row and judges nothing: the numbers are the runner's score.json files, the total and the KEEP / REVERT
comparison are made by the frozen bench/score.py.

view      results/runs/VIEW/ becomes a run folder made of two: every row the NEW run was asked to run comes from it
          (a row it ran that has no score counts 0 - it does NOT keep the old number), every other row is copied
          from the KEPT run (which may be a view itself). Rows named as --controls were run in the new run only to
          show that they do not move: they keep the kept number, and the view says whether each of them met the
          switch (row.json -> engine.improvements.used) and whether its DRC errors, hard rules, routed % and open
          connections are the kept state's. A control that met the switch or moved VOIDS the claim 'the carried
          rows cannot move': the view is written, marked void, and the exit code is 2.
          --twice-off RUN: a run of time-bound moved rows with the switch OFF in the same small run layout (their
          BEFORE under the same load, condition 4): the view's table shows that number beside K-501's, and the
          comparison file compare_same_load.json judges the moved rows against it.
          --try may name a SET (L-722,L-701 - the confirmation run of a kept set, or one ON run of all the switches
          of a batch): the table then says per row WHICH ids of the set the row met, and per id the rows that met
          it. Such a run says what the set does on a row; where a row met two ids only a single-switch run parts
          them.
          --register: the history line and results/latest.json (then the view is the newest full state and the
          coordinator's verdict applies to it like to any loop run). Without it nothing outside the view's folder
          is written.
timebound which rows of a run were bound by time - the list that decides what a candidate costs and which rows need
          their BEFORE measured again: at or over the limit, 90 % of the limit or more, a block of the placer out of
          its time or within 10 % of its budget.
artefacts the starting artefacts of rows with the switch off and on (the engine's first stage, `pcbx rules`, on a
          copy of each row's input): rules.json, classes.json, layer_plan.json, currents.yaml byte for byte -
          condition 2 for a rules or knowledge change. It runs engine code: start it as ONE job through
          tools/job.py.

Every table says 'n rows run, m carried' and per row the run it comes from (condition 6).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Dict, List, Optional

ROOT = Path(__file__).resolve().parents[1] if Path(__file__).resolve().parent.name == "bench" else Path(__file__).resolve().parents[2]
RUNS = ROOT / "results" / "runs"
PYTHON = sys.executable
SCORE = ROOT / "bench" / "score.py"
MANIFEST = ROOT / "bench" / "manifest.json"
NEAR = 0.9                                   # 'time-bound': this share of a limit or a budget, or more (ASSUMED)
ARTEFACTS = ("rules.json", "classes.json", "layer_plan.json", "currents.yaml")
SAME = ("drc_errors", "hard_rule_breaks", "routed_pct", "unconnected")


def read(path: Path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def write(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")


def now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S") + "+05:30"


def manifest_rows() -> List[dict]:
    return json.loads(MANIFEST.read_text(encoding="utf-8"))["rows"]


def run_dir(name: str) -> Path:
    path = Path(name)
    return path if path.is_dir() else RUNS / name


def source_of(folder: Path, row_id: str) -> str:
    """The run that MEASURED this row of `folder`: the folder itself, or - in a view - the run it was carried from."""
    carried = read(folder / row_id / "carried.json")
    return str(carried["from"]) if carried and carried.get("from") else folder.name


# ------------------------------------------------------------------------------------------------ time-bound
def time_bound(folder: Path, row: dict) -> List[str]:
    """Why a row of a run counts as bound by time - an empty list when it is not."""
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


def command_timebound(name: str) -> int:
    folder = run_dir(name)
    rows = manifest_rows()
    bound = {}
    for row in rows:
        if not (folder / row["id"] / "row.json").is_file():
            continue
        reasons = time_bound(folder, row)
        if reasons:
            bound[row["id"]] = reasons
    present = sum(1 for row in rows if (folder / row["id"] / "row.json").is_file())
    print(f"{folder.name}: {len(bound)} of {present} rows bound by time (at {NEAR:.0%} of a limit or a budget, or more)")
    for row_id, reasons in bound.items():
        print(f"  {row_id:34s} {'; '.join(reasons)}")
    return 0


# ------------------------------------------------------------------------------------------------------ view
def numbers(folder: Path, row_id: str) -> dict:
    score = read(folder / row_id / "score.json") or {}
    record = read(folder / row_id / "row.json") or {}
    engine = record.get("engine") or {}
    return {"scored": bool(score), "score": score.get("score"), "routed_pct": score.get("routed_pct"),
            "unconnected": score.get("unconnected"), "drc_errors": score.get("drc_errors"),
            "hard_rule_breaks": score.get("hard_rule_breaks"), "vias": score.get("vias"),
            "engineering_score": score.get("engineering_score"), "seconds": record.get("seconds"),
            "exit_code": record.get("exit_code"), "ran": bool(record),
            "switches_met": list((engine.get("improvements") or {}).get("used") or []),
            "switched_on": list((engine.get("improvements") or {}).get("trying") or [])}


def frozen(*arguments: str) -> subprocess.CompletedProcess:
    return subprocess.run([PYTHON, str(SCORE), *arguments], cwd=str(ROOT), capture_output=True, text=True)


def switch_ids(try_id: Optional[str]) -> List[str]:
    """The ids of --try: one loop task, or a set of them with commas between (the runner's PCBX_TRY)."""
    return [part.strip() for part in (try_id or "").split(",") if part.strip()]


def met_of(try_ids: List[str], measured: dict) -> List[str]:
    """The ids of the set that the row's engine really asked for (row.json -> engine.improvements.used). The engine
    names every switch its code came past, also one that was off: only the ids that were switched on count here."""
    return [name for name in try_ids if name in (measured.get("switches_met") or [])]


def command_view(arguments) -> int:
    kept, new = run_dir(arguments.kept), run_dir(arguments.new)
    view = RUNS / arguments.id if arguments.out is None else Path(arguments.out)
    if view.exists():
        print(f"{view} exists already - a view is made once; choose another --id")
        return 1
    rows = manifest_rows()
    known = {row["id"] for row in rows}
    new_info = read(new / "run.json") or {}
    asked = [row_id for row_id in (new_info.get("rows") or []) if row_id in known]
    if not asked:
        print(f"{new / 'run.json'} names no rows: not a run folder")
        return 1
    try_id = arguments.try_id or new_info.get("try")
    try_ids = switch_ids(try_id)
    one_switch = len(try_ids) <= 1
    controls = [name.strip() for name in (arguments.controls or "").split(",") if name.strip()]
    wrong = [name for name in controls if name not in asked]
    if wrong:
        print(f"control rows that the new run did not run: {wrong}")
        return 1
    moved = [row_id for row_id in asked if row_id not in controls]
    twice_off = run_dir(arguments.twice_off) if arguments.twice_off else None

    table, provenance = [], {}
    for row in rows:
        row_id = row["id"]
        from_new = row_id in moved
        origin = new if from_new else kept
        if (origin / row_id).is_dir():
            shutil.copytree(origin / row_id, view / row_id)
        else:
            (view / row_id).mkdir(parents=True)
        source = source_of(origin, row_id)
        if not from_new:
            write(view / row_id / "carried.json", {"from": source, "copied_from": origin.name, "time": now(),
                                                    "control": row_id in controls})
        before, after = numbers(kept, row_id), numbers(view, row_id)
        entry = {"row": row_id, "from": source, "run_here": from_new, "control": row_id in controls,
                 "before": before, "after": after,
                 "time_bound_before": time_bound(kept, row), "time_bound_after": time_bound(view, row)}
        if from_new and try_ids:
            entry["switches_met_of_the_set"] = met_of(try_ids, after)
            entry["met_the_switch"] = bool(entry["switches_met_of_the_set"])
        if twice_off is not None and from_new and (twice_off / row_id / "row.json").is_file():
            entry["before_same_load"] = dict(numbers(twice_off, row_id), run=twice_off.name)
        table.append(entry)
        provenance[row_id] = {"from": source, "run_here": from_new, "control": row_id in controls, "scored": after["scored"]}

    # the controls: run in the new run with the switch on - they must not have met it and must not have moved
    checks = []
    for row_id in controls:
        measured, kept_numbers = numbers(new, row_id), numbers(kept, row_id)
        met = bool(met_of(try_ids, measured))
        different = {name: [kept_numbers.get(name), measured.get(name)] for name in SAME
                     if kept_numbers.get(name) != measured.get(name)}
        checks.append({"row": row_id, "ran": measured["ran"], "scored": measured["scored"], "met_the_switch": met,
                       "switched_on": measured["switched_on"], "different": different,
                       "score": [kept_numbers.get("score"), measured.get("score")],
                       "time_bound": time_bound(new, next(row for row in rows if row["id"] == row_id)),
                       "ok": measured["ran"] and measured["scored"] and not met and not different})
    void = [check["row"] for check in checks if not check["ok"]]

    carried = [entry["row"] for entry in table if not entry["run_here"]]
    lost = [entry["row"] for entry in table if entry["run_here"] and not entry["after"]["scored"]]
    never_met = [entry["row"] for entry in table if entry.get("met_the_switch") is False]
    note = (f"{len(moved)} rows run in {new.name}" + (f" with PCBX_TRY={try_id}" if try_id else "")
            + f", {len(carried)} carried from {kept.name}"
            + (f" ({len(controls)} of them run as controls: {'ok' if not void else 'CLAIM VOID - ' + ', '.join(void)})"
               if controls else " (NO control rows)")
            + (f"; no score, counted 0: {', '.join(lost)}" if lost else ""))
    total = frozen("total", str(view), "--label", arguments.label, "--note", note[:600], "--out", str(view / "summary.json"))
    summary = read(view / "summary.json")
    if total.returncode != 0 or summary is None:
        print(f"bench/score.py total failed ({total.returncode}): {(total.stderr or total.stdout)[-400:]}")
        return 1
    new_summary = read(new / "summary.json") or {}
    summary["run"] = {"run_id": view.name, "kind": "run", "try": try_id, "made_of": {"kept": kept.name, "new": new.name},
                      "rows_run": moved, "rows_carried": len(carried), "controls": checks, "claim_void": bool(void),
                      "dry_run": False, "fingerprint": (new_summary.get("run") or {}).get("fingerprint"),
                      "jobs": (new_summary.get("run") or {}).get("jobs"), "role": "CHECKER-B"}
    write(view / "summary.json", summary)
    write(view / "run.json", {"run_id": view.name, "label": arguments.label, "kind": "run", "try": try_id, "dry_run": False,
                               "rows": [row["id"] for row in rows], "full": True, "role": "CHECKER-B",
                               "made_of": {"kept": kept.name, "new": new.name, "twice_off": twice_off.name if twice_off else None},
                               "rows_run": moved, "controls": controls, "claim_void": bool(void), "made": now(),
                               "fingerprint_start": new_info.get("fingerprint_start"),
                               "fingerprint_end": new_info.get("fingerprint_end")})
    write(view / "provenance.json", provenance)

    compared = None
    if (kept / "summary.json").is_file():
        answer = frozen("compare", str(kept / "summary.json"), str(view / "summary.json"))
        try:
            compared = json.loads(answer.stdout)
        except ValueError:
            compared = {"raw": (answer.stdout or answer.stderr)[-600:]}
        write(view / "compare.json", compared)
    same_load = None
    if twice_off is not None:
        # BEFORE of the moved rows under the load of the small run: the kept state with those rows replaced
        scratch = view / "_before_same_load"
        paths = [str(kept / row["id"] / "score.json") for row in rows
                 if not (twice_off / row["id"] / "row.json").is_file() and (kept / row["id"] / "score.json").is_file()]
        paths += [str(twice_off / row["id"] / "score.json") for row in rows if (twice_off / row["id"] / "score.json").is_file()]
        made = frozen("total", *paths, "--label", f"{kept.name} with the rows of {twice_off.name} (switch off, the small "
                      f"run's load)", "--out", str(scratch / "summary.json"))
        if made.returncode == 0:
            answer = frozen("compare", str(scratch / "summary.json"), str(view / "summary.json"))
            try:
                same_load = json.loads(answer.stdout)
            except ValueError:
                same_load = {"raw": (answer.stdout or answer.stderr)[-600:]}
            write(view / "compare_same_load.json", same_load)

    # D-242 (2026-12-02 18:19): every moved row is run OFF and ON on the SAME snapshot in the same judged run and the
    # verdict compares those two - the kept state's number of the row is history. The two runs side by side:
    off_on = None
    if twice_off is not None:
        off_print = ((read(twice_off / "summary.json") or {}).get("run") or {}).get("fingerprint") or {}
        on_print = (new_summary.get("run") or {}).get("fingerprint") or {}
        parts_equal = {name: bool(off_print.get(name)) and (off_print.get(name) or {}).get("sha256")
                       == (on_print.get(name) or {}).get("sha256") for name in ("engine", "judge", "knowledge", "judge_inputs")}
        pairs = []
        for entry in table:
            if not entry["run_here"]:
                continue
            off, on = entry.get("before_same_load"), entry["after"]
            row = next(item for item in rows if item["id"] == entry["row"])
            worse = []
            if off:
                for name in ("drc_errors", "hard_rule_breaks", "unconnected"):
                    if isinstance(off.get(name), (int, float)) and isinstance(on.get(name), (int, float)) and on[name] > off[name]:
                        worse.append(name)
                if isinstance(off.get("routed_pct"), (int, float)) and isinstance(on.get("routed_pct"), (int, float)) \
                        and on["routed_pct"] < off["routed_pct"]:
                    worse.append("routed_pct")
                if off.get("scored") and not on.get("scored"):
                    worse.append("no score")
            difference = (round(float(on["score"]) - float(off["score"]), 3)
                          if off and isinstance(off.get("score"), (int, float)) and isinstance(on.get("score"), (int, float)) else None)
            pairs.append({"row": entry["row"], "off": off, "on": on, "score_difference": difference, "worse_in": worse,
                          "time_bound_off": time_bound(twice_off, row) if off else [],
                          "time_bound_on": entry["time_bound_after"], "met_the_switch": entry.get("met_the_switch"),
                          "switches_met": entry.get("switches_met_of_the_set")})
        off_on = {"off_run": twice_off.name, "on_run": new.name, "same_snapshot": all(parts_equal.values()),
                  "parts_equal": parts_equal, "rows": pairs,
                  "rows_without_off": [pair["row"] for pair in pairs if not pair["off"]],
                  "sum_of_score_differences": round(sum(pair["score_difference"] or 0.0 for pair in pairs), 3),
                  "switches": try_ids,
                  "rows_per_switch": {name: [pair["row"] for pair in pairs if name in (pair["switches_met"] or [])]
                                      for name in try_ids}}

    lines = [f"# {arguments.label}", "",
             f"Made {now()} by `bench/loop_rows.py view`. **{len(moved)} rows run** in `{new.name}`"
             + (f" with the {'switch' if one_switch else 'switches'} {', '.join(try_ids)}" if try_ids else "")
             + f", **{len(carried)} carried** from `{kept.name}`"
             + (f"; {len(controls)} of the carried rows were run as controls" if controls else "; NO control rows") + ".",
             "", f"Total over {summary.get('rows_total')} rows: **{summary.get('total_score')}**"
             + (f" (the kept state: {compared.get('total_before')}; bench/score.py compare: {compared.get('decision')} - "
                f"{compared.get('reason')})" if isinstance(compared, dict) and "decision" in compared else "") + ".", ""]
    if same_load and "decision" in same_load:
        lines += [f"Against the kept state with the moved rows measured again under the small run's load "
                  f"(`{twice_off.name}`, switch off): {same_load.get('total_before')} -> {same_load.get('total_after')}, "
                  f"{same_load.get('decision')} - {same_load.get('reason')}.", ""]
    if off_on:
        unequal = [name for name, equal in off_on["parts_equal"].items() if not equal]
        lines += ["## The moved rows: switch OFF -> ON on the same snapshot (D-242)", "",
                  f"OFF = `{off_on['off_run']}` (no switch), ON = `{off_on['on_run']}`"
                  + (f" (PCBX_TRY={try_id})" if try_id else "") + ". The four fingerprints of the two runs are "
                  + ("equal: one snapshot." if off_on["same_snapshot"] else
                     f"**NOT EQUAL ({', '.join(unequal)}): the OFF side is not the BEFORE of this ON side.**")
                  + f" Sum of the differences of S over the {len(off_on['rows'])} moved rows: "
                  f"{off_on['sum_of_score_differences']:+.3f} (over {len(rows)} rows: "
                  f"{off_on['sum_of_score_differences'] / max(1, len(rows)):+.3f})."
                  + (f" NO OFF SIDE for: {', '.join(off_on['rows_without_off'])}." if off_on["rows_without_off"] else ""), "",
                  "| Row | S off -> on (difference) | Routed % | Open | DRC errors | Hard rules | Vias | Seconds off / on | "
                  f"Time-bound (off; on) | {'Met the switch' if one_switch else 'Switches of the set it met'} | Worse in |",
                  "|---|---|---|---|---|---|---|---|---|---|---|"]
        for item in off_on["rows"]:
            off, on = item["off"] or {}, item["on"]

            def both(name: str) -> str:
                return f"{off.get(name)} -> {on.get(name)}" if item["off"] else f"- -> {on.get(name)}"

            if item["met_the_switch"] is None:
                met_text = "-"
            elif one_switch:
                met_text = "yes" if item["met_the_switch"] else "NO"
            else:
                met_text = ", ".join(item["switches_met"] or []) or "NONE"
            lines.append(f"| `{item['row']}` | {both('score')}"
                         + (f" ({item['score_difference']:+.3f})" if item["score_difference"] is not None else "")
                         + f" | {both('routed_pct')} | {both('unconnected')} | {both('drc_errors')} | {both('hard_rule_breaks')} | "
                         f"{both('vias')} | {off.get('seconds')} / {on.get('seconds')} | "
                         f"{'; '.join(item['time_bound_off']) or '-'}; {'; '.join(item['time_bound_on']) or '-'} | "
                         f"{met_text} | {', '.join(item['worse_in']) or '-'} |")
        if not one_switch:
            alone = {name: [pair["row"] for pair in off_on["rows"] if (pair["switches_met"] or []) == [name]]
                     for name in try_ids}
            shared = [f"{pair['row']} ({', '.join(pair['switches_met'])})" for pair in off_on["rows"]
                      if len(pair["switches_met"] or []) > 1]
            lines += ["", "The set, switch by switch (a row counts for a switch when its engine asked for it):", ""]
            for name in try_ids:
                rows_met = off_on["rows_per_switch"][name]
                lines.append(f"- `{name}`: met on {len(rows_met)} of {len(off_on['rows'])} rows"
                             + (f" ({', '.join(rows_met)})" if rows_met else "")
                             + (f"; the only switch of the set on {', '.join(alone[name])}" if alone[name] else ""))
            lines += ["", ("Rows that met two or more switches of the set - the difference is the set's, a single-switch "
                           f"run parts them: {'; '.join(shared)}." if shared else
                           "No row met two switches of the set: every difference belongs to one switch.")]
        lines += ["", "## All 39 rows against the kept state (history)", ""]
    if void:
        lines += [f"**THE CLAIM 'THE CARRIED ROWS CANNOT MOVE' IS VOID**: control {', '.join(void)} met the switch or "
                  f"moved - the carried rows have to be run before a verdict.", ""]
    if lost:
        lines += [f"Rows that were run and have no score (counted 0): {', '.join(lost)}.", ""]
    if never_met:
        lines += [f"Rows that were run and never met {'the switch' if one_switch else 'a switch of the set'} {try_id}: "
                  f"{', '.join(never_met)}.", ""]
    for check in checks:
        lines.append(f"- control `{check['row']}`: {'ok' if check['ok'] else 'NOT OK'} - met the switch: "
                     f"{'YES' if check['met_the_switch'] else 'no'}; "
                     + ("DRC errors, hard rules, routed %, open connections as kept" if not check["different"]
                        else "differs: " + ", ".join(f"{name} {pair[0]} -> {pair[1]}" for name, pair in check["different"].items()))
                     + f"; score {check['score'][0]} -> {check['score'][1]}"
                     + (f"; time-bound: {'; '.join(check['time_bound'])}" if check["time_bound"] else ""))
    lines += ["", "| Row | Measured by | Score kept -> now | Routed % | Open | DRC errors | Hard rules | Seconds | Time-bound |",
              "|---|---|---|---|---|---|---|---|---|"]
    for entry in table:
        before, after = entry["before"], entry["after"]

        def pair(name: str) -> str:
            first, second = before.get(name), after.get(name)
            return f"{first}" if first == second else f"{first} -> {second}"

        kind = "run here" if entry["run_here"] else ("carried, control" if entry["control"] else "carried")
        bound = "; ".join(entry["time_bound_after"]) or "-"
        same = entry.get("before_same_load")
        lines.append(f"| `{entry['row']}` | `{entry['from']}` ({kind}) | {pair('score')}"
                     + (f" (same load, switch off: {same.get('score')})" if same else "")
                     + f" | {pair('routed_pct')} | {pair('unconnected')} | {pair('drc_errors')} | {pair('hard_rule_breaks')} | "
                     f"{pair('seconds')} | {bound} |")
    (view / "table.md").write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    write(view / "view.json", {"label": arguments.label, "note": note, "rows": table, "controls": checks, "claim_void": bool(void),
                               "compare": compared, "compare_same_load": same_load, "off_on": off_on})

    print(f"{view.name}: {note}")
    print(f"  total {summary.get('total_score')} over {summary.get('rows_total')} rows ({summary.get('rows_scored')} scored)"
          + (f"; against {kept.name}: {compared.get('total_before')} -> {compared.get('total_after')}, {compared.get('decision')} "
             f"({compared.get('reason')})" if isinstance(compared, dict) and "decision" in compared else ""))
    for check in checks:
        print(f"  control {check['row']}: {'ok' if check['ok'] else 'NOT OK'} (met the switch: {check['met_the_switch']}; "
              f"different: {check['different'] or 'nothing'})")
    if arguments.register:
        if void:
            print("  NOT registered: the claim is void")
        else:
            sys.path.insert(0, str(ROOT))
            from bench import run_benchmark as runner                         # the runner's own history and latest.json
            fingerprint = (summary["run"].get("fingerprint") or {})
            runner.append_history(summary, view.name, "run", arguments.label, {
                "jobs": summary["run"].get("jobs"), "backend": None, "dry_run": False, "try": try_id, "snapshot": True,
                "one_state": False, "made_of": {"kept": kept.name, "new": new.name}, "rows_run": len(moved),
                "rows_carried": len(carried), "engine": str((fingerprint.get("engine") or {}).get("sha256", ""))[:12],
                "judge": str((fingerprint.get("judge") or {}).get("sha256", ""))[:12]})
            runner.write_json(runner.LATEST, summary)
            print(f"  registered: a line in {runner.HISTORY.name}, {runner.LATEST.name} is this view")
    print(f"  written: {view / 'table.md'}")
    return 2 if void else 0


# ------------------------------------------------------------------------------------------------- artefacts
def sha(path: Path) -> Optional[str]:
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError:
        return None


def command_artefacts(arguments) -> int:
    state = Path(arguments.state).resolve() if arguments.state else ROOT
    out = Path(arguments.out)
    rows = manifest_rows()
    wanted = [name.strip() for name in (arguments.rows or "").split(",") if name.strip()]
    if wanted:
        rows = [row for row in rows if row["id"] in wanted]
    result, different = {}, []
    for row in rows:
        source = (ROOT / row["input"]).parent
        stem = Path(row["input"]).stem
        hashes = {}
        for mode in ("off", "on"):
            work = out / row["id"] / mode
            if work.exists():
                shutil.rmtree(work)
            shutil.copytree(source, work / "in")
            project = work / "in" / f"{stem}.kicad_pro"
            target = project if project.is_file() else work / "in" / f"{stem}.kicad_pcb"
            environment = dict(os.environ, PYTHONPATH=str(state))
            environment.pop("PCBX_TRY", None)
            if mode == "on":
                environment["PCBX_TRY"] = arguments.try_id
            done = subprocess.run([PYTHON, "-m", "pcbx", "rules", str(target), "--out", str(work / "out"), "--no-images"],
                                  cwd=str(state), env=environment, capture_output=True, text=True)
            hashes[mode] = {name: sha(work / "out" / name) for name in ARTEFACTS}
            hashes[mode]["exit"] = done.returncode
            engine = read(work / "out" / "run.json") or {}
            hashes[mode]["switches_met"] = list((engine.get("improvements") or {}).get("used") or [])
        moved = [name for name in ARTEFACTS if hashes["off"].get(name) != hashes["on"].get(name)]
        missing = [name for name in ARTEFACTS if hashes["off"].get(name) is None or hashes["on"].get(name) is None]
        result[row["id"]] = {"different": moved, "missing": missing, "exit": [hashes["off"]["exit"], hashes["on"]["exit"]],
                             "met_the_switch": bool(met_of(switch_ids(arguments.try_id), hashes["on"])), "sha256": hashes}
        if moved or missing:
            different.append(row["id"])
        print(f"  {row['id']:34s} " + ("the same four artefacts" if not moved and not missing else
                                        f"DIFFERENT: {', '.join(moved) or '-'}; missing: {', '.join(missing) or '-'}")
              + f"; the first stage met the switch: {result[row['id']]['met_the_switch']}", flush=True)
    write(out / "artefacts.json", {"try": arguments.try_id, "state": str(state), "time": now(), "artefacts": list(ARTEFACTS),
                                    "rows": result, "rows_that_differ": different})
    print(f"{arguments.try_id}: the starting artefacts differ on {len(different)} of {len(rows)} rows"
          + (f": {', '.join(different)}" if different else "") + f" ({out / 'artefacts.json'})")
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="loop_rows.py", description=__doc__.split("\n\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("view")
    p.add_argument("--kept", required=True)
    p.add_argument("--new", required=True)
    p.add_argument("--id", required=True)
    p.add_argument("--label", required=True)
    p.add_argument("--try", dest="try_id")
    p.add_argument("--controls")
    p.add_argument("--twice-off", dest="twice_off")
    p.add_argument("--out")
    p.add_argument("--register", action="store_true")
    p = sub.add_parser("timebound")
    p.add_argument("run")
    p = sub.add_parser("artefacts")
    p.add_argument("--try", dest="try_id", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--rows")
    p.add_argument("--state")
    arguments = parser.parse_args(argv)
    if arguments.command == "view":
        return command_view(arguments)
    if arguments.command == "timebound":
        return command_timebound(arguments.run)
    return command_artefacts(arguments)


if __name__ == "__main__":
    sys.exit(main())
