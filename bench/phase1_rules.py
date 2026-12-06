"""
bench/phase1_rules.py - the batch data for the verification of phase 1 (CHECKER-B, task K-102).

    python bench/phase1_rules.py run [--boards a,b] [--jobs 1] [--resume] [--live] [--task K-102]
                                     [--timeout 1800] [--keep-work] [--load "what else ran on the PC"]
    python bench/phase1_rules.py report [--load TEXT]      the two result files again, from the records
    python bench/phase1_rules.py status

`run` takes ONE snapshot of the engine and the judge (bench/run_benchmark.py, INTERFACES 5.9) and starts, per
board, `python -m pcbx.checker.batch rules-data-board ...` inside it: `pcbx rules` on the human original of the
board (the `reference` of its manifest rows; esc_revB besides), the classes, the widths and via counts against
the frozen bench/reference_calc.py, KiCad's DRC of the original under its own rules and under the rules of the
copy. The human originals are read where they lie and hashed before and after; everything KiCad or pcbx writes
goes to tmp/checker-b/phase1_rules/<board>/ (removed afterwards).

Results (the area of CHECKER-B):
    results/phase1_rules/<board>/data.json      the record of the board, with the small text files of the run
    results/phase1_rules/run.json               what was run, from which state of the code, when
    results/phase1_rules_data.json, results/phase1_rules_data.md

NO verdict is made here: the limits of ACCEPTANCE.md section 8 'Rules' are applied by CHECKER-V (task K-101).
This is no benchmark: it does not take the benchmark lock and writes no score.
"""
from __future__ import annotations

import argparse
import concurrent.futures
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Dict, List, Optional

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from bench import run_benchmark as runner                         # noqa: E402

OUT = runner.RESULTS / "phase1_rules"
DATA_JSON = runner.RESULTS / "phase1_rules_data.json"
DATA_MD = runner.RESULTS / "phase1_rules_data.md"
WORK = runner.SCRATCH / "phase1_rules"
STATE_NAME = "phase1_rules"
# the owner's board that is in no benchmark row but belongs to the verification of phase 1 (task K-102)
EXTRA_BOARDS = {"esc_revB": "boards/esc_revB/foc_g431_rev1.kicad_pcb"}
BOARD_LIMIT_S = 3 * 3600          # one board with its three KiCad jobs is ended after this long


def board_list(bench: runner.Bench, only: Optional[List[str]] = None) -> List[dict]:
    """[{"board", "path"}]: the boards of the manifest in its order (the human original of each), then the extra
    boards. `only`: names to keep."""
    found: Dict[str, str] = {}
    for row in bench.rows():
        found.setdefault(row["board"], row["reference"])
    for name, path in EXTRA_BOARDS.items():
        found.setdefault(name, path)
    if only:
        unknown = [name for name in only if name not in found]
        if unknown:
            raise SystemExit(f"no such board: {unknown[0]} (known: {', '.join(found)})")
    return [{"board": name, "path": path} for name, path in found.items() if not only or name in only]


def run_board(bench: runner.Bench, entry: dict, timeout: float, keep_work: bool) -> dict:
    """One board inside the state `bench.engine_root`. Returns {"board", "seconds", "exit_code", "record": bool}."""
    name = entry["board"]
    keep = OUT / name
    if keep.exists():
        shutil.rmtree(keep)
    keep.mkdir(parents=True)
    work = WORK / name
    root = bench.engine_root
    command = [runner.PYTHON, "-m", "pcbx.checker.batch", "rules-data-board", name, str(ROOT / entry["path"]),
               "--work", str(work), "--keep", str(keep), "--out", str(keep / "data.json"),
               "--reference-calc", str(root / "bench" / "reference_calc.py"),
               "--preferences", str(root / "knowledge" / "preferences.yaml"), "--timeout", str(timeout)]
    started = time.time()
    exit_code: Optional[int] = None
    with open(keep / "batch.log", "w", encoding="utf-8", errors="replace") as log:
        # in a job object of its own (D-209): at the limit the board's process and what it started are ended through
        # the job's handle, nothing else
        process, job = runner.start_in_job(command, cwd=str(root), stdout=log, stderr=subprocess.STDOUT, env=bench.env,
                                           creationflags=runner.NO_WINDOW | runner.NEW_GROUP)
        runner.note_pid(process.pid, f"phase1 rules data: {name}", command, bench.env)
        try:
            exit_code = process.wait(timeout=BOARD_LIMIT_S)
        except subprocess.TimeoutExpired:
            runner.end_process_tree(process, job)
        finally:
            runner.close_job(job)
    if not keep_work:
        shutil.rmtree(work, ignore_errors=True)
    return {"board": name, "seconds": round(time.time() - started, 1), "exit_code": exit_code,
            "record": (keep / "data.json").is_file()}


def write_report(bench: runner.Bench, boards: List[dict], meta: dict) -> int:
    """results/phase1_rules_data.json and .md from the records, written by the batch package of the same state."""
    records = [str(OUT / entry["board"] / "data.json") for entry in boards
               if (OUT / entry["board"] / "data.json").is_file()]
    if not records:
        print("no record of any board")
        return 2
    runner.write_json(OUT / "meta.json", meta)
    command = [runner.PYTHON, "-m", "pcbx.checker.batch", "rules-data-report", *records, "--out-json", str(DATA_JSON),
               "--out-md", str(DATA_MD), "--meta", str(OUT / "meta.json")]
    done = subprocess.run(command, cwd=str(bench.engine_root), capture_output=True, text=True, env=bench.env,
                          creationflags=runner.NO_WINDOW, encoding="utf-8", errors="replace")
    print(((done.stdout or "") + (done.stderr or "")).strip()[-900:], flush=True)
    return done.returncode


def meta_of(info: dict, boards: List[dict], load: str) -> dict:
    """The head of the result files: what was run, from which state, with what else on the PC."""
    versions = {}
    for entry in boards:
        record = runner.read_json(OUT / entry["board"] / "data.json") or {}
        versions = ((record.get("engine") or {}).get("versions") or {})
        if versions:
            break
    fingerprint = info.get("fingerprint") or {}
    state = info.get("state") or {}
    parts = ", ".join(f"{name} {values['sha256'][:12]} ({values['files']} files)"
                      for name, values in fingerprint.items() if name != "judge_inputs")
    where = (f"snapshot `{state.get('root')}` taken {state.get('taken')}" if state.get("snapshot")
             else "the working tree as it was during the run (no snapshot)")
    return {"started": info.get("started"), "finished": info.get("finished"),
            "boards_note": "the 21 boards of bench/manifest.json (the human original of each) and esc_revB, the "
                           "owner's revised ESC that is in no benchmark row",
            "command": "python -m pcbx rules <board.kicad_pcb> --out <run folder> --no-images",
            "rules_limit_s": info.get("timeout_s"),
            "engine": f"pcbx {versions.get('pcbx', '-')}, KiCad {versions.get('kicad', '-')}",
            "state": f"{where}; {parts}; jobs {info.get('jobs')}",
            "load": load or info.get("load") or "nothing else of CHECKER-B",
            "kept": "results/phase1_rules/<board>/", "fingerprint": fingerprint, "jobs": info.get("jobs"),
            "resumed": info.get("resumed") or []}


def run(only: Optional[List[str]], jobs: int, resume: bool, snapshot: bool, timeout: float, keep_work: bool,
        load: str) -> int:
    bench = runner.Bench()
    boards = board_list(bench, only)
    OUT.mkdir(parents=True, exist_ok=True)
    with runner.engine_state(bench, STATE_NAME, snapshot) as (state, parts):
        fingerprint = runner.fingerprint(parts)
        earlier = runner.read_json(OUT / "run.json") or {}
        same_state = all((earlier.get("fingerprint") or {}).get(name) == fingerprint[name]
                         for name in ("engine", "judge", "knowledge"))
        if resume and earlier and not same_state:
            print("the code changed since the run that is to be continued: every board is run again", flush=True)
        keep_done = resume and bool(earlier) and same_state
        todo = [entry for entry in boards
                if not (keep_done and (OUT / entry["board"] / "data.json").is_file())]
        info = {"what": "batch data of phase 1 (task K-102)", "role": runner.ROLE,
                "started": earlier.get("started") if keep_done else runner.now(), "finished": None,
                "state": state, "fingerprint": fingerprint, "jobs": jobs, "timeout_s": timeout, "load": load,
                "boards": [entry["board"] for entry in board_list(bench)],
                "resumed": (list(earlier.get("resumed", [])) + [runner.now()]) if keep_done else []}
        runner.write_json(OUT / "run.json", info)
        print(f"phase 1 batch data: {len(todo)} of {len(boards)} boards to run, jobs {jobs}, "
              + (f"snapshot {state['root']}" if snapshot else "the working tree"), flush=True)
        done: List[str] = []
        running: List[str] = []

        def one(entry: dict) -> dict:
            running.append(entry["board"])
            try:
                return run_board(bench, entry, timeout, keep_work)
            finally:
                running.remove(entry["board"])
                done.append(entry["board"])

        text = lambda: (f"pcbx rules batch: {len(done)}/{len(todo)} boards done"         # noqa: E731
                        + (f", running {', '.join(running)}" if running else ""))
        with runner.Beat(text, prefix="K-102"), \
                concurrent.futures.ThreadPoolExecutor(max_workers=max(1, jobs)) as pool:
            for result in pool.map(one, todo):
                record = runner.read_json(OUT / result["board"] / "data.json") or {}
                rules_run = record.get("run") or {}
                facts = record.get("drc") or {}
                print(f"  {result['board']:24s} " + (
                    f"pcbx rules exit {rules_run.get('exit_code')} in {rules_run.get('seconds')} s; widths "
                    f"{len(record.get('widths') or [])}; DRC errors {(facts.get('own') or {}).get('errors')} -> "
                    f"{(facts.get('copy') or {}).get('errors')}, additional {len(facts.get('additional') or [])}; "
                    f"all {result['seconds']} s" if result["record"] else
                    f"NO RECORD (exit {result['exit_code']}, {result['seconds']} s): see "
                    f"{runner.relative(OUT / result['board'] / 'batch.log')}"), flush=True)
        info["finished"] = runner.now()
        info["without_record"] = [entry["board"] for entry in boards
                                  if not (OUT / entry["board"] / "data.json").is_file()]
        runner.write_json(OUT / "run.json", info)
        code = write_report(bench, board_list(bench), meta_of(info, board_list(bench), load))
    return code


def report(load: str) -> int:
    bench = runner.Bench()
    info = runner.read_json(OUT / "run.json")
    if not info:
        print("no run yet: python bench/phase1_rules.py run")
        return 2
    boards = board_list(bench)
    return write_report(bench, boards, meta_of(info, boards, load))


def status() -> int:
    info = runner.read_json(OUT / "run.json")
    if not info:
        print("no run yet")
        return 0
    names = info.get("boards") or []
    have = [name for name in names if (OUT / name / "data.json").is_file()]
    print(f"phase 1 batch data: started {info.get('started')}, finished {info.get('finished')}, jobs {info.get('jobs')}, "
          f"{len(have)} of {len(names)} boards have a record")
    for name in names:
        record = runner.read_json(OUT / name / "data.json")
        if record is None:
            print(f"  {name:24s} -")
            continue
        rules_run = record.get("run") or {}
        facts = record.get("drc") or {}
        print(f"  {name:24s} exit {rules_run.get('exit_code')}  {rules_run.get('seconds')} s  DRC "
              f"{(facts.get('own') or {}).get('errors')} -> {(facts.get('copy') or {}).get('errors')}  additional "
              f"{len(facts.get('additional') or [])}")
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("run")
    p.add_argument("--boards", help="names, comma separated (default: all)")
    p.add_argument("--jobs", type=int, default=1)
    p.add_argument("--resume", action="store_true", help="boards that have their record from the same state are kept")
    p.add_argument("--live", action="store_true", help="the working tree, not a snapshot of it")
    p.add_argument("--task", default="K-102", help="the claimed task: the heartbeats begin with this id")
    p.add_argument("--timeout", type=float, default=1800.0, help="limit of one `pcbx rules` in seconds")
    p.add_argument("--keep-work", action="store_true")
    p.add_argument("--load", default="", help="what else ran on the PC meanwhile (printed in the result files)")
    p = sub.add_parser("report")
    p.add_argument("--load", default="")
    sub.add_parser("status")
    args = parser.parse_args(argv)
    if args.command == "run":
        runner.TASK = args.task or ""
        only = [name.strip() for name in args.boards.split(",") if name.strip()] if args.boards else None
        return run(only, args.jobs, args.resume, not args.live, args.timeout, args.keep_work, args.load)
    if args.command == "report":
        return report(args.load)
    return status()


if __name__ == "__main__":
    sys.exit(main())
