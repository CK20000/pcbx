"""
python -m pcbx.checker.batch <command>      (CHECKER-B; run from the ES folder)

    baseline-report [--baseline DIR] [--out results/baseline/REPORT.md] [--findings FILE] [--others DIR]
        results/baseline/REPORT.md from the score.json / check.json of every benchmark row (task K-210).
        --findings: the hand-written section 4 (default results/baseline/FINDINGS.md when it exists);
        --others:   the folder `other-boards` wrote (default results/baseline/other).
    other-boards [--out results/baseline/other] [--only name,name] [--jobs N]
        `python -m pcbx.checker` on the owner's boards that are in no benchmark row (esc_revB, the H743 checkpoints),
        each in a scratch project with the rules of its benchmark sibling.
    run-table SUMMARY.json [--stage route|place] [--title TEXT] [--out FILE]
        one benchmark run per row beside the human reference.
    backend-table NAME=SUMMARY.json [NAME=SUMMARY.json ...] [--stage route] [--title TEXT] [--out FILE]
        the same rows run once per routing backend, the totals and the recommended default (task K-301).
    router-benchmark NAME=RUN_DIR [NAME=RUN_DIR ...] [--external RUN_DIR [--external-later RUN_DIR2]
                     [--external-table FILE.md]] [--twice NAME=RUN_DIR ...] [--notes FILE.md] [--load TEXT]
                     [--input-opens results/input_open_true.json] [--out results/router_benchmark.md]
        results/router_benchmark.md (task K-301): the full `pcbx route` runs per backend side by side - the state of
        every run from its run.json, the table of backend-table with the time limits, the external backends alone
        with their K-300 numbers (marked as such), the rows of a run that were measured twice (--twice: the run
        folder of the second measurement of NAME), the notes of a file as they are. A row whose denominator is at
        the cap of KiCad's list (connections_total 499) gets a note with the counts of --input-opens (only read).
    weakness RUN_DIR [--manifest FILE] [--baseline DIR] [--score-py FILE]
        results/runs/<run>/weakness.md and weakness.json: where the score of the run is lost - per part of the score,
        per row, per check, the ten worst items, blocker classes, deviation kinds, rows at their time limit (K-212).
        The runner calls it after every run; the three paths are given because it runs from a snapshot of pcbx/.
    external-table RUN_DIR [--later RUN_DIR2 --first-title T --later-title T] [--out results/router_benchmark_external.md]
        the external routers alone on the route rows (bench/external_routers.py, task K-300): PRELIMINARY table.
        --later: a second run that measured some rows again from a later state of the code; its numbers are used
        for those rows, both sets are shown in a section of their own.
    open-count SCORE.json [SCORE.json ...] [--force]
        for every score whose list of unconnected items is full (499, ACCEPTANCE_NOTES N-018): what KiCad's own
        connectivity counts on the judged board after KiCad's fill, kept as open_true.json beside the score. The
        tables show it beside the scored number, marked as not scored. Scores below the cap are left alone.
    input-opens [--stage route] [--out results/input_open_true.json] [--force]
        for every row of the manifest whose `connections_total` is at that cap - the frozen score divides by the
        unconnected items KiCad's DRC lists on the unrouted input - what KiCad's connectivity counts on that input
        after KiCad's fill. Kept in one file and used again while the manifest names the same input.
    rules-data-board ID BOARD.kicad_pcb --work DIR --out FILE [--keep DIR] [--reference-calc FILE]
                     [--preferences FILE] [--timeout S] [--no-drc]
        the data of phase 1 for ONE board (task K-102): `pcbx rules` on the human original, classes, widths and
        vias against bench/reference_calc.py, KiCad's DRC under its own rules and under the rules of the copy.
        bench/phase1_rules.py calls it once per board from a snapshot.
    rules-data-report RECORD.json [RECORD.json ...] --out-json FILE --out-md FILE [--meta FILE]
                      [--violation-limit N]
        results/phase1_rules_data.json and .md from the records of the boards, in the order given. No verdict.

Without --out the text is printed (first 100 lines). Nothing here computes a score or a check.
"""
from __future__ import annotations

import argparse
import concurrent.futures
import subprocess
import sys
from pathlib import Path
from typing import Dict, List, Optional

from ... import ROOT
from . import opens, other, report, rules_data, weakness

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def emit(text: str, out: Optional[str]) -> None:
    if out:
        path = Path(out)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="\n")
        print(f"written: {report.relative(path)} ({len(text.splitlines())} lines)")
    else:
        lines = text.splitlines()
        print("\n".join(lines[:100]) + (f"\n... ({len(lines) - 100} more lines)" if len(lines) > 100 else ""))


def registry_notes() -> Dict[str, str]:
    return {entry.get("name"): entry.get("note", "") for entry in report.read_json(ROOT / "boards" / "registry.json") or []}


def stage_rows(stage: Optional[str]) -> List[dict]:
    return [row for row in report.manifest_rows() if stage is None or row["stage"] == stage]


def counted_rows(summary_path: str, stage: str) -> Optional[List[str]]:
    """The rows that count for the stage limit, from the frozen script: `bench/score.py acceptance SUMMARY`."""
    done = subprocess.run([sys.executable, str(ROOT / "bench" / "score.py"), "acceptance", str(summary_path)],
                          cwd=str(ROOT), capture_output=True, text=True, creationflags=NO_WINDOW)
    try:
        import json
        return list(json.loads(done.stdout)[stage]["boards"])
    except (ValueError, KeyError, TypeError):
        return None


def run_reasons(summary_path: str) -> Dict[str, str]:
    """Why a row has no score: from the runner's run.json beside the summary (exit code, limit, refusal)."""
    run = report.read_json(Path(summary_path).with_name("run.json")) or {}
    reasons = {}
    for row_id, record in (run.get("records") or {}).items():
        if record.get("scored"):
            continue
        if record.get("error"):
            reasons[row_id] = str(record["error"])[:100]
        elif record.get("refused"):
            reasons[row_id] = "refused by the gate: " + str(record["refused"])[:100]
        elif record.get("ended_at_limit"):
            reasons[row_id] = "ended at the time limit + 60 s"
        else:
            reasons[row_id] = f"exit code {record.get('exit_code')}, " + ("a board, but no score" if record.get("board")
                                                                         else "no board")
    return reasons


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="python -m pcbx.checker.batch", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("baseline-report")
    p.add_argument("--baseline", default=str(ROOT / "results" / "baseline"))
    p.add_argument("--out")
    p.add_argument("--findings")
    p.add_argument("--others")
    p = sub.add_parser("other-boards")
    p.add_argument("--out", default=str(ROOT / "results" / "baseline" / "other"))
    p.add_argument("--only", default="")
    p.add_argument("--jobs", type=int, default=1)
    p = sub.add_parser("run-table")
    p.add_argument("summary")
    p.add_argument("--stage", choices=("route", "place"))
    p.add_argument("--title", default="")
    p.add_argument("--out")
    p = sub.add_parser("backend-table")
    p.add_argument("runs", nargs="+", help="NAME=SUMMARY.json")
    p.add_argument("--stage", choices=("route", "place"), default="route")
    p.add_argument("--title", default="")
    p.add_argument("--out")
    p = sub.add_parser("router-benchmark")
    p.add_argument("runs", nargs="+", help="NAME=RUN_DIR")
    p.add_argument("--external")
    p.add_argument("--external-later", dest="external_later")
    p.add_argument("--external-table", dest="external_table", help="the file that holds the whole external table")
    p.add_argument("--twice", action="append", default=[], help="NAME=RUN_DIR of the second measurement")
    p.add_argument("--notes")
    p.add_argument("--load", default="")
    p.add_argument("--input-opens", dest="input_opens", default=str(ROOT / "results" / opens.INPUT_FILE),
                   help="the file `input-opens` wrote (only read)")
    p.add_argument("--stage", choices=("route", "place"), default="route")
    p.add_argument("--out")
    p = sub.add_parser("weakness")
    p.add_argument("run_dir")
    p.add_argument("--manifest")
    p.add_argument("--baseline")
    p.add_argument("--score-py", dest="score_py")
    p = sub.add_parser("external-table")
    p.add_argument("run_dir")
    p.add_argument("--out")
    p.add_argument("--later")
    p.add_argument("--first-title", dest="first_title", default="")
    p.add_argument("--later-title", dest="later_title", default="")
    p = sub.add_parser("open-count")
    p.add_argument("scores", nargs="+")
    p.add_argument("--force", action="store_true")
    p = sub.add_parser("input-opens")
    p.add_argument("--stage", choices=("route", "place"), default="route")
    p.add_argument("--out", default=str(ROOT / "results" / opens.INPUT_FILE))
    p.add_argument("--force", action="store_true")
    p = sub.add_parser("rules-data-board")
    p.add_argument("board_id")
    p.add_argument("board")
    p.add_argument("--work", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--keep")
    p.add_argument("--reference-calc", dest="reference_calc")
    p.add_argument("--preferences")
    p.add_argument("--timeout", type=float, default=rules_data.RULES_TIMEOUT_S)
    p.add_argument("--no-drc", dest="no_drc", action="store_true")
    p = sub.add_parser("rules-data-report")
    p.add_argument("records", nargs="+")
    p.add_argument("--out-json", dest="out_json", required=True)
    p.add_argument("--out-md", dest="out_md", required=True)
    p.add_argument("--meta")
    p.add_argument("--violation-limit", dest="violation_limit", type=int)
    args = parser.parse_args(argv)

    if args.command == "open-count":
        for name in args.scores:
            data = opens.true_opens(name, force=args.force)
            if data is None:
                print(f"{name}: the list of unconnected items is not full (or no readable score)")
            elif "open" in data:
                print(f"{name}: listed {data['listed']}, KiCad's connectivity {data['open']} (not scored)")
            else:
                print(f"{name}: listed {data['listed']}, no count: {data.get('missing')}")
        return 0

    if args.command == "input-opens":
        rows = stage_rows(args.stage)
        found = opens.input_opens(rows, ROOT, args.out, force=args.force)
        if not found:
            print(f"no {args.stage} row of the manifest has its connections_total at the cap ({opens.CAP_OPEN})")
        for row_id, data in found.items():
            if "open" in data:
                print(f"{row_id}: listed {data['listed']}, KiCad's connectivity on the unrouted input {data['open']} "
                      f"(not scored; {data.get('filled')} of {data.get('zones')} zones filled)")
            else:
                print(f"{row_id}: listed {data['listed']}, no count: {data.get('missing')}")
        print(f"kept: {report.relative(Path(args.out))}")
        return 0

    if args.command == "rules-data-board":
        record = rules_data.board_data(args.board_id, args.board, args.work, keep_dir=args.keep,
                                       reference_path=args.reference_calc, preferences_path=args.preferences,
                                       rules_timeout=args.timeout, run_drc=not args.no_drc)
        rules_data.write_json(args.out, record)
        run = record.get("run") or {}
        facts = record.get("drc") or {}
        print(f"{args.board_id}: pcbx rules exit {run.get('exit_code')} in {run.get('seconds')} s; "
              f"{len(record.get('widths') or [])} net x layer widths; DRC errors "
              f"{(facts.get('own') or {}).get('errors')} -> {(facts.get('copy') or {}).get('errors')}, "
              f"{len(facts.get('additional') or [])} additional; input changes "
              f"{len(record.get('input_changes') or []) + len(record.get('input_changes_after_drc') or [])}")
        return 0

    if args.command == "rules-data-report":
        records = []
        for name in args.records:
            record = rules_data.read_json(name)
            if record is None:
                print(f"no readable record {name}")
                return 2
            records.append(record)
        data = rules_data.merge(records, rules_data.read_json(args.meta, {}) if args.meta else {})
        rules_data.write_json(args.out_json, data)
        text = rules_data.markdown(data, violation_limit=args.violation_limit)
        path = Path(args.out_md)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="\n")
        print(f"written: {args.out_json} and {args.out_md} ({len(records)} boards, {len(text.splitlines())} lines)")
        return 0

    if args.command == "external-table":
        if not (Path(args.run_dir) / "run.json").is_file():
            print(f"no run.json in {args.run_dir}")
            return 2
        if args.later and not (Path(args.later) / "run.json").is_file():
            print(f"no run.json in {args.later}")
            return 2
        emit(report.external_table(args.run_dir, later=args.later, first_title=args.first_title,
                                   later_title=args.later_title), args.out)
        return 0

    if args.command == "weakness":
        run_dir = Path(args.run_dir)
        if not (run_dir / "summary.json").is_file():
            print(f"no summary.json in {args.run_dir}: not a finished run")
            return 2
        # default paths are those of the folder the run lies in (results/runs/<run> -> results/baseline), not of
        # pcbx.ROOT: inside a snapshot ROOT is the snapshot
        home = run_dir.resolve().parents[2]
        data = weakness.write(run_dir, args.manifest or home / "bench" / "manifest.json",
                              args.baseline or run_dir.resolve().parents[1] / "baseline",
                              args.score_py or home / "bench" / "score.py")
        print(f"written: {run_dir / 'weakness.md'} - {data['rows_run']} rows, mean score {data['total_score']}, "
              f"missing {data['lost']['total']} points: "
              + ", ".join(f"{name} {points}" for name, points in list(data["lost"]["per_metric"].items())[:4]))
        return 0

    if args.command == "baseline-report":
        baseline = Path(args.baseline)
        entries = report.load_baseline(baseline)
        findings_path = Path(args.findings) if args.findings else baseline / "FINDINGS.md"
        findings = findings_path.read_text(encoding="utf-8") if findings_path.is_file() else ""
        others = other.section(other.load(Path(args.others) if args.others else baseline / "other"))
        emit(report.baseline_report(entries, findings=findings, others=others, notes=registry_notes()), args.out)
        missing = [entry["row"]["id"] for entry in entries if not entry["score"]]
        if missing:
            print(f"NOT JUDGED: {len(missing)} rows without score.json: {', '.join(missing[:8])}")
        return 1 if missing else 0

    if args.command == "other-boards":
        wanted = {name.strip() for name in args.only.split(",") if name.strip()}
        entries = [entry for entry in other.other_boards() if not wanted or entry["name"] in wanted
                   or entry["name"].split("/")[-1] in wanted]
        if not entries:
            print("no board selected")
            return 2
        out_root = Path(args.out)
        failed = 0
        with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, args.jobs)) as pool:
            for record in pool.map(lambda entry: other.judge(entry, out_root / entry["name"]), entries):
                check = record.get("check")
                if check:
                    kicad = check.get("kicad") or {}
                    counts = report.check_counts(check)
                    print(f"  {record['name']:44s} unconnected {kicad.get('unconnected')}  errors {kicad.get('errors')}  "
                          f"parity {kicad.get('parity')}  items passed {sum(c['passed'] for c in counts.values())}/"
                          f"{sum(c['total'] for c in counts.values())}  {record['seconds']} s", flush=True)
                else:
                    failed += 1
                    print(f"  {record['name']:44s} NOT JUDGED (exit {record.get('exit_code')}): "
                          f"{' '.join(str(record.get('log') or '').split())[-200:]}", flush=True)
        print(f"other boards: {len(entries) - failed} of {len(entries)} judged in {report.relative(out_root)}")
        return 1 if failed else 0

    if args.command == "run-table":
        summary = report.read_json(args.summary)
        if summary is None:
            print(f"no summary {args.summary}")
            return 2
        rows = stage_rows(args.stage)
        emit(report.run_table(summary, title=args.title, rows=[row["id"] for row in rows],
                              limits={row["id"]: row["time_limit_s"] for row in rows},
                              reasons=run_reasons(args.summary)), args.out)
        return 0

    if args.command == "backend-table":
        summaries, counted = {}, {}
        for item in args.runs:
            name, _, path = item.partition("=")
            summary = report.read_json(path)
            if not name or summary is None:
                print(f"not NAME=SUMMARY.json or no such summary: {item}")
                return 2
            summaries[name] = summary
            rows = counted_rows(path, args.stage)
            if rows is not None:
                counted[name] = rows
        rows = [row["id"] for row in stage_rows(args.stage)]
        emit(report.backend_table(summaries, rows, counted if len(counted) == len(summaries) else None,
                                  title=args.title), args.out)
        return 0

    if args.command == "router-benchmark":
        def run_of(item: str) -> Optional[tuple]:
            name, _, folder = item.partition("=")
            summary = report.read_json(Path(folder) / "summary.json")
            info = report.read_json(Path(folder) / "run.json")
            if not name or summary is None or info is None:
                print(f"not NAME=RUN_DIR, or no summary.json / run.json in it: {item}")
                return None
            return name, folder, {"summary": summary, "info": info}

        runs, counted, twice, taken, refused = {}, {}, {}, {}, {}
        for item in args.runs:
            found = run_of(item)
            if found is None:
                return 2
            runs[found[0]] = found[2]
            taken[found[0]] = {}
            refused[found[0]] = {}
            for row_id in found[2]["info"].get("rows") or []:       # `taken_off` of every row's own run.json
                row_run = report.read_json(Path(found[1]) / row_id / "out" / "run.json")
                taken[found[0]][row_id] = None if row_run is None else list(row_run.get("taken_off") or [])
                broken = report.broken_rules(Path(found[1]) / row_id)        # the hard rules its check.json names
                if broken:
                    refused[found[0]][row_id] = broken
            rows = counted_rows(str(Path(found[1]) / "summary.json"), args.stage)
            if rows is not None:
                counted[found[0]] = rows
        for item in args.twice:
            found = run_of(item)
            if found is None:
                return 2
            if found[0] not in runs:
                print(f"--twice {item}: {found[0]} is not one of the runs")
                return 2
            twice[found[0]] = found[2]
        external = None
        if args.external:
            for folder in (args.external, args.external_later):
                if folder and not (Path(folder) / "run.json").is_file():
                    print(f"no run.json in {folder}")
                    return 2
            external = report.external_alone(args.external, later=args.external_later)
            if args.external_table:
                external["table"] = report.relative(Path(args.external_table))
        notes = ""
        if args.notes:
            if not Path(args.notes).is_file():
                print(f"no notes file {args.notes}")
                return 2
            notes = Path(args.notes).read_text(encoding="utf-8")
        rows = stage_rows(args.stage)
        humans = {}
        for row in rows:                                  # the reference of a row that no run has a result for
            human = report.read_json(ROOT / "results" / "baseline" / row["id"] / "score.json")
            if human:
                humans[row["id"]] = {"score": human.get("score"), "routed_pct": human.get("routed_pct"),
                                     "drc_errors": human.get("drc_errors"), "vias": human.get("vias"),
                                     "eng_score": human.get("engineering_score")}
        emit(report.router_benchmark(runs, [row["id"] for row in rows],
                                     limits={row["id"]: row["time_limit_s"] for row in rows},
                                     counted=counted if len(counted) == len(runs) else None, external=external,
                                     twice=twice, notes=notes, load=args.load, humans=humans, taken=taken,
                                     totals={row["id"]: row.get("connections_total") for row in rows},
                                     input_opens=opens.read_input_opens(args.input_opens, rows),
                                     refused=refused), args.out)
        return 0
    return 2


if __name__ == "__main__":
    sys.exit(main())
