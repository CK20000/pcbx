"""
bench/external_routers.py - the external routers ALONE on the route rows of the benchmark (CHECKER-B, task K-300).

    python bench/external_routers.py run [--backends a,b] [--rows a,b] [--budget 600] [--jobs N] [--run-id ID]
                                         [--resume] [--live] [--task K-300] [--options FILE.json]
    python bench/external_routers.py table [--run-id ID] [--out results/router_benchmark_external.md]
                                           [--later-run ID2 --first-title TEXT --later-title TEXT]
    python bench/external_routers.py status [--run-id ID]
    python bench/external_routers.py load --run-id ID --text "what else the PC did during the run"   (the table says it)
    python bench/external_routers.py regate --from ID --run-id ID2 [--backends a,b] [--rows a,b] [--jobs N]
                                            [--gate-time S] [--live] [--task K-300]

`--later-run`: a second run (`run --rows ... --run-id ID2`) that measured some rows again from a later state of the
code. The table uses its numbers for those rows and shows both sets in a section of their own, each with the hashes
of the code it measured.

`regate` (the coordinator's ruling D-145): NO router is run. The raw boards the run ID kept
(<backend>/<row>/raw/<stem>.kicad_pcb) go through the adoption gate of the state of now, each in a process of its
own in a snapshot; the adopted board is judged by the frozen script as in `run`; the judgement of the raw board is
copied (the same file). A call of ID that left no raw board keeps its row. The run folder ID2 has the layout of a
`run`, so `table --run-id ID --later-run ID2` shows the two gates on the SAME routing. The time the gate gets for
a board is what the earlier call had left of its budget (budget less the router's own seconds, 60 s at least), or
`--gate-time`. The one call of the gate is BUILDER-B's (REGATE_CALL below).

PRELIMINARY numbers, before `pcbx route` exists: which open-source router is worth what on the same boards. The
acceptance run of the routing stage is K-301 (`pcbx route --backend NAME` through bench/run_benchmark.py).

What one (backend, row) job does:

    1. the row's frozen `route` stage folder is copied to results/runs/<run>/<backend>/<row>/in/
    2. in a process of its own, started in the snapshot of pcbx/ that the whole run executes (INTERFACES 5.9):
           pcbx.route.backends.load(NAME).run(board_path=<in>/<stem>.kicad_pcb, out_path=<row>/out/<stem>.kicad_pcb,
               nets=None, protected=[], rules=<the same for every backend>, layer_plan=<the same for every backend>,
               time_limit_s=<budget>, log_path=<row>/backend.log)                 (the contract of INTERFACES 7)
       budget = min(time limit of the row, --budget); the process tree is ended at the budget + 60 s.
       --options FILE gives what every backend gets: {"rules": {"backend_options": {NAME: {...}}}, "layer_plan":
       "engine"}. "engine" = the engine's derived layer plan of the row (pcbx.layerplan.plan on the classifier's
       output), made once per row outside every budget and handed to every backend alike.
       The backend's own adoption gate decides what is at out_path ("adopted"); when it rejects the candidate
       nothing is adopted and the adopted board is the input. The board as the router returned it ("raw") is judged
       too when the backend says where it is (result["raw"]; needs backend_options[NAME].keep_work = true).
    3. the frozen bench/score.py judges each board as a result of the row: KiCad fills, runs its DRC with parity,
       counts unconnected items, errors above the inherent ones, vias. No check.json: the engineering part (E) and
       the critical-net part (C) of the score are 0 for every backend alike - compare routed %, DRC errors, vias.

Nothing here is an engine: the harness copies, starts, times and has the frozen script judge. The table is made
by `python -m pcbx.checker.batch external-table`.
"""
from __future__ import annotations

import argparse
import concurrent.futures
import json
import os
import shutil
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))

from bench import run_benchmark as runner                         # noqa: E402

DEFAULT_BUDGET_S = 600
TABLE = runner.RESULTS / "router_benchmark_external.md"

# started with `python -c` in the snapshot folder, so `pcbx` is the snapshot's; the job comes as a JSON file
_BACKEND_CALL = r"""
import json, sys, time, traceback
job = json.load(open(sys.argv[1], encoding="utf-8"))
started = time.time()
result = {"ok": False, "routed_nets": [], "failed_nets": [], "notes": []}
try:
    from pcbx.route import backends
    module = backends.load(job["backend"])
    available, why = module.available()
    if not available:
        result.update(not_available=str(why), notes=["not available: " + str(why)])
    else:
        result = module.run(job["board"], job["out"], job.get("nets"), job.get("protected") or [], job.get("rules"),
                            job.get("layer_plan"), job["time_limit_s"], job["log"])
        result["license"] = str(getattr(module, "LICENSE", ""))
        result["version"] = str(getattr(module, "VERSION", ""))
except Exception:
    result.update(ok=False, error=traceback.format_exc(limit=8), notes=["the backend raised an exception"])
result["seconds_call"] = round(time.time() - started, 1)
with open(job["result"], "w", encoding="utf-8") as handle:
    json.dump(result, handle, indent=1, default=str)
"""

# asked once per run, in the snapshot: which backends exist and can run on this PC
_DESCRIBE = "import json; from pcbx.route import backends; print(json.dumps(backends.describe()))"

# the layer plan every backend gets for a row: the engine's own derived plan (BUILDER-B, inbox 2026-12-01 06:53:
# "with None the routers lay tracks into the planes and the gate takes them off again"). Made once per row, in
# the snapshot, outside every backend's budget.
_PLAN_CALL = r"""
import json, sys, time, traceback
started = time.time()
answer = {"ok": False, "layer_plan": None}
try:
    from pcbx import classify, layerplan
    from pcbx.project import Project
    project = Project.open(sys.argv[1])
    answer.update(ok=True, layer_plan=layerplan.plan(project, classify.classify_nets(project)))
except Exception:
    answer["error"] = traceback.format_exc(limit=6)
answer["seconds"] = round(time.time() - started, 1)
with open(sys.argv[2], "w", encoding="utf-8") as handle:
    json.dump(answer, handle, indent=1, default=str)
"""

# The adoption gate ALONE on a board a router returned in an earlier run (the coordinator's ruling D-145 for the
# second set of K-300: the routers are not run again; their raw boards go through the gate of B-312, so that
# 'gate before the owner's rule' and 'gate with it' are compared on the SAME routing). Started with `python -c` in
# the snapshot; the job is a JSON file: {"backend", "before": the frozen input (a copy), "raw": the router's own
# board, "out": where the adopted board goes, "rules": what the router's call of the earlier run was given (the
# options of each backend), "layer_plan": the engine's plan of the state that runs, "time_limit_s", "work": a
# scratch folder, "log", "result"}. The call must leave in `result` a dict of the shape
# of a backend's result (INTERFACES 7: ok, routed_nets, failed_nets, stripped_nets, new_items, adoption, notes)
# and the adopted board at job["out"] - or no board when nothing can be adopted.
# THE CALL ITSELF IS BUILDER-B'S: REGATE_CALL holds its lines (indented four blanks, they stand inside a `try`).
# While it is None `regate` starts nothing. BUILDER-B named it when B-312 was done (inbox 2026-12-01 22:03, files
# final: _adopt.py 3dc00ebb): "a board that a router returned EARLIER, through the gate exactly as a backend's
# run() ends" - the new copper is found by comparing the raw board with the input (uuids the input does not have);
# nothing is written at out_path when the gate rejects; time_limit_s is the time the gate may take in all.
REGATE_CALL: Optional[str] = """
    from pcbx.route.backends import _adopt
    # the options of the earlier call were the ROUTER's too (threads ...): adopt_raw refuses what it does not know
    # ("unknown option(s) threads", trial of 2026-12-01 22:09), so only the gate's own options are handed on
    rules = dict(job.get("rules") or {})
    given = dict((rules.get("backend_options") or {}).get(job["backend"]) or {})
    rules["backend_options"] = {job["backend"]: {key: value for key, value in given.items() if key in _adopt.RAW_DEFAULTS}}
    result = _adopt.adopt_raw(job["before"], job["raw"], job["out"], nets=None, protected=[], rules=rules,
                              layer_plan=job.get("layer_plan"), time_limit_s=job["time_limit_s"], log_path=job["log"],
                              name=job["backend"])
"""
_REGATE_FRAME = r"""
import json, sys, time, traceback
job = json.load(open(sys.argv[1], encoding="utf-8"))
started = time.time()
result = {"ok": False, "notes": []}
try:
%(call)s
except Exception:
    result = {"ok": False, "error": traceback.format_exc(limit=8), "notes": ["the call of the gate raised an exception"]}
result["seconds_call"] = round(time.time() - started, 1)
with open(job["result"], "w", encoding="utf-8") as handle:
    json.dump(result, handle, indent=1, default=str)
"""


def layer_plan_of(bench: runner.Bench, run_dir: Path, row: dict, board: Path) -> dict:
    """{"ok", "layer_plan", "seconds", "error"} for a row - the same plan for every backend: made once from the
    frozen input by `pcbx.layerplan.plan(project, pcbx.classify.classify_nets(project))` and kept in the run folder."""
    path = run_dir / "_plans" / f"{row['id']}.json"
    answer = runner.read_json(path)
    if answer is None:
        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            subprocess.run([runner.PYTHON, "-c", _PLAN_CALL, str(board), str(path)], cwd=str(bench.engine_root),
                           capture_output=True, text=True, env=bench.env, timeout=600, creationflags=runner.NO_WINDOW)
        except (OSError, subprocess.TimeoutExpired) as error:
            runner.write_json(path, {"ok": False, "layer_plan": None, "error": f"{type(error).__name__}: {error}"})
        answer = runner.read_json(path) or {"ok": False, "layer_plan": None, "error": "no answer of the plan call"}
    return answer


def describe(bench: runner.Bench) -> List[dict]:
    """[{"name", "license", "available", "why"}] of the backends of the state that is executed (never "own")."""
    done = subprocess.run([runner.PYTHON, "-c", _DESCRIBE], cwd=str(bench.engine_root), capture_output=True, text=True,
                          env=bench.env, timeout=300, creationflags=runner.NO_WINDOW, encoding="utf-8", errors="replace")
    try:
        found = json.loads((done.stdout or "").strip().splitlines()[-1])
    except (ValueError, IndexError):
        raise SystemExit("pcbx.route.backends.describe() gave no answer: " + ((done.stderr or done.stdout or "")[-400:]))
    return [entry for entry in found if entry.get("name") != "own"]


def budget_of(row: dict, budget: float) -> int:
    return int(min(row["time_limit_s"], budget))


def short(result: dict) -> dict:
    """What row.json keeps of a backend's result dict: counts and the first sentences, never the lists."""
    kept = {key: result.get(key) for key in ("ok", "seconds", "seconds_router", "seconds_check", "seconds_call", "program",
                                             "version", "license", "not_available", "backend", "timed_out")
            if key in result}
    kept["routed_nets"] = len(result.get("routed_nets") or [])
    kept["failed_nets"] = len(result.get("failed_nets") or [])
    kept["stripped_nets"] = len(result.get("stripped_nets") or [])
    new_items = result.get("new_items") or {}
    kept["new_tracks"], kept["new_vias"] = len(new_items.get("tracks") or []), len(new_items.get("vias") or [])
    kept["notes"] = [" ".join(str(note).split())[:240] for note in (result.get("notes") or [])[:4]]
    adoption = result.get("adoption")
    if isinstance(adoption, dict):                    # the backend's own gate: what it took off, and why first
        history = adoption.get("history") or []
        first = (history[0].get("breaks") if history and isinstance(history[0], dict) else None) or []
        kept["adoption"] = {key: adoption.get(key) for key in ("ok", "rounds", "stripped_items", "opens",
                                                               "errors_before", "errors_after")}
        kept["adoption"]["first_breaks"] = [str(text)[:160] for text in first[:3]]
    elif adoption is not None:
        kept["adoption"] = str(adoption)[:200]
    if result.get("error"):
        kept["error"] = " | ".join(str(result["error"]).strip().splitlines()[-4:])[-500:]
    return kept


def run_job(bench: runner.Bench, run_dir: Path, backend: str, row: dict, budget: float, options: dict,
            keep_work: bool = False) -> dict:
    """One backend on one row. Returns the record that is written to <backend>/<row>/row.json."""
    row_dir = run_dir / backend / row["id"]
    if row_dir.exists():
        runner.remove_tree(row_dir)           # waits for a reader of the old files (see run_benchmark.remove_tree)
    row_dir.mkdir(parents=True)
    log = row_dir / "log.txt"
    log.write_text(f"backend {backend}  row {row['id']}  run {run_dir.name}  started {runner.now()}\n", encoding="utf-8")
    in_dir, out_dir = row_dir / "in", row_dir / "out"
    input_board = runner.copy_stage(row, in_dir)
    out_dir.mkdir()
    result_board = out_dir / input_board.name
    limit = budget_of(row, budget)
    layer_plan = options.get("layer_plan")
    plan_note = None
    if layer_plan == "engine":                        # the engine's derived plan, the same for every backend
        plan = layer_plan_of(bench, run_dir, row, input_board)
        layer_plan = plan.get("layer_plan")
        if not plan.get("ok"):
            plan_note = "no layer plan (the engine's plan call failed): " + str(plan.get("error") or "")[-200:]
    job = {"backend": backend, "board": str(input_board), "out": str(result_board), "nets": None, "protected": [],
           "rules": options.get("rules"), "layer_plan": layer_plan, "time_limit_s": limit,
           "log": str(row_dir / "backend.log"), "result": str(row_dir / "result.json")}
    runner.write_json(row_dir / "job.json", job)
    facts: dict = {}
    code, seconds, ended = runner.run_logged([runner.PYTHON, "-c", _BACKEND_CALL, str(row_dir / "job.json")], log,
                                             f"{backend} run()", limit + runner.GRACE_S, bench.env,
                                             cwd=bench.engine_root, facts=facts)
    result = runner.read_json(row_dir / "result.json") or {}
    record = {"backend": backend, "row": row["id"], "budget_s": limit, "exit_code": code, "seconds": round(seconds, 1),
              "ended_at_limit": ended, "over_budget": seconds > limit, "result": short(result), "board": False,
              "scored": False, "raw_scored": False, "adopted": "the board at out_path"}
    if plan_note:
        record["layer_plan"] = plan_note
    if ended:
        record["alive_at_limit"] = facts.get("alive_at_limit", [])
    changes = runner.input_changes(row, in_dir)
    touched = [change for change in changes if not change.startswith("added: ")]
    added = [change for change in changes if change.startswith("added: ")]
    if touched:                                       # the input copy itself was changed or removed (HR-OUT-01)
        record["input_changed"] = touched[:20]
        with open(log, "a", encoding="utf-8") as handle:
            handle.write(f"--- FINDING (HR-OUT-01): the backend changed its input: {'; '.join(touched[:8])}\n")
    if added:                                         # files written beside the input: said, not a changed input
        record["input_added"] = added[:20]
    if (not result_board.is_file() and result.get("ok") is False and code == 0 and not result.get("error")
            and not result.get("not_available")):
        # the backend came back without an adopted result - its gate rejected the candidate, or it did not route:
        # the board stays as it was, so the adopted result of this call IS the input (BUILDER-B: "ok False, no
        # file at out_path (adopted result = the input)"). Its notes say which of the two it was.
        shutil.copyfile(ROOT / row["input"], result_board)            # the frozen input itself
        record["adopted"] = "nothing: the call came back without an adopted result, the adopted board is the input"
    record["board"] = result_board.is_file()
    boards = [("adopted", result_board, row_dir / "score.json")]
    raw = result.get("raw")
    if raw and Path(str(raw)).is_file():
        kept = row_dir / "raw" / input_board.name     # the router's own result, before the gate took copper off
        kept.parent.mkdir()
        shutil.copyfile(str(raw), kept)
        boards.append(("raw", kept, row_dir / "raw" / "score.json"))
    for name, board, score_path in boards:
        if not board.is_file():
            continue
        command = runner.score_command(row, board, None, seconds, score_path, human=False)
        scored, _seconds, _ended = runner.run_logged(command, log, f"score ({name})", 3600, bench.env)
        ok = scored == 0 and score_path.is_file()
        record["scored" if name == "adopted" else "raw_scored"] = ok
        if not ok and score_path.exists():
            runner.remove_file(score_path)
    if not record["board"]:
        with open(log, "a", encoding="utf-8") as handle:
            handle.write("--- no adopted board: the row has no score for this backend and counts 0\n")
    if not keep_work:
        shutil.rmtree(in_dir, ignore_errors=True)
        for folder in out_dir.iterdir():              # the backend's scratch beside the result
            if folder.is_dir():
                shutil.rmtree(folder, ignore_errors=True)
    runner.write_json(row_dir / "row.json", record)
    return record


def run(backends: Optional[List[str]], rows: Optional[str], budget: float, jobs: int, run_id: str, resume: bool,
        snapshot: bool, options: dict, keep_work: bool = False) -> int:
    """Every chosen backend over the chosen route rows. One state for the whole run; one benchmark at a time."""
    bench = runner.Bench()
    chosen_rows = bench.select(rows=rows, stage="route")
    if not chosen_rows:
        print("no route row selected")
        return 2
    run_dir = runner.RUNS / run_id
    runner.acquire_lock(run_id)
    try:
        run_dir.mkdir(parents=True, exist_ok=True)
        with runner.engine_state(bench, run_id, snapshot) as (state, parts):
            found = describe(bench)
            names = [entry["name"] for entry in found if backends is None or entry["name"] in backends]
            unknown = sorted(set(backends or []) - {entry["name"] for entry in found})
            if unknown:
                print(f"no such backend: {', '.join(unknown)} (found: {', '.join(entry['name'] for entry in found)})")
                return 2
            earlier = (runner.read_json(run_dir / "run.json") or {}) if resume else {}
            root = bench.engine_root                  # what exactly was benchmarked: the backends and their programs
            backend_files = dict(runner.tree_files(root / "pcbx" / "route" / "backends", base=root),
                                 **runner.tree_files(root / "pcbx" / "ext", base=root))
            info = {"run_id": run_id, "kind": "external routers alone (K-300, preliminary)", "started":
                    earlier.get("started") or runner.now(), "budget_s": budget, "jobs": jobs, "state": state,
                    "rows": [row["id"] for row in chosen_rows], "backends": found, "run_backends": names,
                    "options": options, "fingerprint": runner.fingerprint(parts), "role": runner.ROLE,
                    "backends_fingerprint": runner.fingerprint({"backends": backend_files})["backends"],
                    "resumed": list(earlier.get("resumed", [])) + ([runner.now()] if earlier else [])}
            runner.write_json(run_dir / "run.json", info)
            print(f"external routers {run_id}: {len(names)} backends x {len(chosen_rows)} rows, budget "
                  f"min(row limit, {budget:.0f} s), jobs {jobs}" + (f", snapshot {state['root']}" if snapshot else
                                                                    ", the working tree"), flush=True)
            for entry in found:
                print(f"  backend {entry['name']:20s} {'available' if entry['available'] else 'NOT available: ' + entry['why']}",
                      flush=True)
            for name in names:
                available = next(entry for entry in found if entry["name"] == name)["available"]
                todo = [row for row in chosen_rows
                        if not (resume and (run_dir / name / row["id"] / "row.json").is_file())]
                done: List[str] = []
                if not available:                     # listed with its reason, not run
                    continue

                def one(row: dict, backend: str = name) -> dict:
                    try:
                        return run_job(bench, run_dir, backend, row, budget, options, keep_work)
                    finally:
                        done.append(row["id"])

                text = lambda backend=name: f"external routers: {backend} {len(done)}/{len(todo)} rows"   # noqa: E731
                with runner.Beat(text, prefix=run_id), \
                        concurrent.futures.ThreadPoolExecutor(max_workers=max(1, jobs)) as pool:
                    for record in pool.map(one, todo):
                        score = runner.read_json(run_dir / name / record["row"] / "score.json") or {}
                        print(f"  {name:18s} {record['row']:30s} " + (
                            f"routed {score.get('routed_pct')} %  unconnected {score.get('unconnected')}  "
                            f"DRC {score.get('drc_errors')}  vias {score.get('vias')}  {record['seconds']} s"
                            if record["scored"] else
                            f"NO ADOPTED BOARD ({'; '.join(record['result'].get('notes') or [])[:120] or 'exit ' + str(record['exit_code'])})"),
                            flush=True)
                summary = runner.total(bench, run_dir / name, f"external router alone: {name}",
                                       f"K-300 preliminary; budget min(row limit, {budget:.0f} s); jobs {jobs}; no "
                                       f"check.json", latest=False)
                if summary is not None:
                    runner.write_json(run_dir / name / "summary.json", summary)
            info["finished"] = runner.now()
            runner.write_json(run_dir / "run.json", info)
        return 0
    finally:
        runner.release_lock()


def latest_run() -> Optional[str]:
    runs = sorted((path.parent.name for path in runner.RUNS.glob("external_*/run.json")))
    return runs[-1] if runs else None


# --------------------------------------------------------------------------------------------- the gate alone, again
KEPT_FILES = ("row.json", "score.json", "open_true.json", "log.txt")


def regate_job(bench: runner.Bench, run_dir: Path, source_dir: Path, backend: str, row: dict,
               gate_time: Optional[float] = None, keep_work: bool = False, options: Optional[dict] = None) -> dict:
    """The gate of the state that runs, on the raw board `backend` left for `row` in the run `source_dir`; the
    adopted board is judged by the frozen script as in `run`. Returns the record written to <backend>/<row>/row.json.
    A call of the earlier run that left no raw board keeps its row as it is (`regated: false`).
    The raw board is the same file as in the earlier run: its judgement is copied, not made again.
    `options`: those of the earlier run - the gate gets the same `rules` (the options of each backend) the router's
    call had, and the layer plan of the state of now."""
    source_row = source_dir / backend / row["id"]
    earlier = runner.read_json(source_row / "row.json") or {}
    raw_kept = source_row / "raw" / Path(row["input"]).name
    row_dir = run_dir / backend / row["id"]
    if row_dir.exists():
        runner.remove_tree(row_dir)           # waits for a reader of the old files (see run_benchmark.remove_tree)
    row_dir.mkdir(parents=True)
    if not raw_kept.is_file():
        for name in KEPT_FILES:
            if (source_row / name).is_file():
                shutil.copyfile(source_row / name, row_dir / name)
        record = dict(earlier, regated=False, kept_from=source_dir.name,
                      why_not_regated="the call of that run left no raw board: its row is kept as it was")
        runner.write_json(row_dir / "row.json", record)
        return record
    log = row_dir / "log.txt"
    log.write_text(f"backend {backend}  row {row['id']}  run {run_dir.name}  started {runner.now()}\n"
                   f"--- the raw board of {source_dir.name} through the gate again; no router is started\n", encoding="utf-8")
    in_dir, out_dir = row_dir / "in", row_dir / "out"
    input_board = runner.copy_stage(row, in_dir)
    out_dir.mkdir()
    result_board = out_dir / input_board.name
    raw_board = row_dir / "raw" / input_board.name
    raw_board.parent.mkdir()
    shutil.copyfile(raw_kept, raw_board)
    for name in ("score.json", "open_true.json"):
        if (raw_kept.parent / name).is_file():
            shutil.copyfile(raw_kept.parent / name, raw_board.parent / name)
    router_s = float((earlier.get("result") or {}).get("seconds_router") or 0.0)
    budget = int(earlier.get("budget_s") or budget_of(row, DEFAULT_BUDGET_S))
    limit = int(gate_time) if gate_time else max(60, int(budget - router_s))      # what the earlier call had left
    plan = layer_plan_of(bench, run_dir, row, input_board)
    job = {"backend": backend, "before": str(input_board), "raw": str(raw_board), "out": str(result_board),
           "rules": (options or {}).get("rules"), "layer_plan": plan.get("layer_plan"), "time_limit_s": limit,
           "work": str(out_dir / "work"),
           "log": str(row_dir / "gate.log"), "result": str(row_dir / "result.json")}
    runner.write_json(row_dir / "job.json", job)
    facts: dict = {}
    code, seconds, ended = runner.run_logged([runner.PYTHON, "-c", _REGATE_FRAME % {"call": REGATE_CALL},
                                              str(row_dir / "job.json")], log, f"{backend} gate", limit + runner.GRACE_S,
                                             bench.env, cwd=bench.engine_root, facts=facts)
    result = runner.read_json(row_dir / "result.json") or {}
    record = {"backend": backend, "row": row["id"], "regated": True, "regated_from": source_dir.name,
              "raw_sha256": runner.sha256_of(raw_board), "budget_s": budget, "seconds_router": round(router_s, 1),
              "gate_budget_s": limit, "exit_code": code, "seconds_gate": round(seconds, 1),
              "seconds": round(router_s + seconds, 1), "ended_at_limit": ended, "over_budget": router_s + seconds > budget,
              "result": short(result), "board": False, "scored": False,
              "raw_scored": (raw_board.parent / "score.json").is_file(), "adopted": "the board at out_path"}
    if not plan.get("ok"):
        record["layer_plan"] = "no layer plan (the engine's plan call failed): " + str(plan.get("error") or "")[-200:]
    if ended:
        record["alive_at_limit"] = facts.get("alive_at_limit", [])
    touched = [change for change in runner.input_changes(row, in_dir) if not change.startswith("added: ")]
    if touched:                                       # the copy of the input itself was changed (HR-OUT-01)
        record["input_changed"] = touched[:20]
        with open(log, "a", encoding="utf-8") as handle:
            handle.write(f"--- FINDING (HR-OUT-01): the gate changed its input: {'; '.join(touched[:8])}\n")
    if runner.sha256_of(raw_board) != runner.sha256_of(raw_kept):
        record["raw_changed"] = True                  # the gate wrote into the router's board: said, and it counts
        with open(log, "a", encoding="utf-8") as handle:
            handle.write("--- FINDING: the gate changed the raw board it was given\n")
    if (not result_board.is_file() and result.get("ok") is False and code == 0 and not result.get("error")):
        shutil.copyfile(ROOT / row["input"], result_board)            # nothing adopted: the adopted board is the input
        record["adopted"] = "nothing: the gate adopted nothing of the raw board, the adopted board is the input"
    record["board"] = result_board.is_file()
    if record["board"]:
        score_path = row_dir / "score.json"
        command = runner.score_command(row, result_board, None, record["seconds"], score_path, human=False)
        scored, _seconds, _ended = runner.run_logged(command, log, "score (adopted)", 3600, bench.env)
        record["scored"] = scored == 0 and score_path.is_file()
        if not record["scored"] and score_path.exists():
            runner.remove_file(score_path)
    else:
        with open(log, "a", encoding="utf-8") as handle:
            handle.write("--- no adopted board: the row has no score for this backend and counts 0\n")
    if not keep_work:
        shutil.rmtree(in_dir, ignore_errors=True)
        for folder in out_dir.iterdir():
            if folder.is_dir():
                shutil.rmtree(folder, ignore_errors=True)
    runner.write_json(row_dir / "row.json", record)
    return record


def regate(source: str, run_id: str, backends: Optional[List[str]], rows: Optional[str], jobs: int,
           gate_time: Optional[float], snapshot: bool, keep_work: bool = False) -> int:
    """Every raw board of the run `source` through the gate of the state of now: a new run folder `run_id` with the
    same layout, so that `table --run-id <source> --later-run <run_id>` shows both gates on the same routing."""
    if REGATE_CALL is None:
        print("the call of the gate alone is not known yet (BUILDER-B names it when B-312 is done): nothing was started")
        return 2
    bench = runner.Bench()
    source_dir = runner.RUNS / source
    earlier = runner.read_json(source_dir / "run.json")
    if not earlier:
        print(f"no run {source}")
        return 2
    if source == run_id:
        print("the new run needs its own --run-id: the earlier run is not written")
        return 2
    names = [name for name in earlier.get("run_backends") or [] if backends is None or name in backends]
    unknown = sorted(set(backends or []) - set(earlier.get("run_backends") or []))
    if unknown:
        print(f"not a backend of {source}: {', '.join(unknown)}")
        return 2
    measured = set(earlier.get("rows") or [])
    chosen_rows = [row for row in bench.select(rows=rows, stage="route") if row["id"] in measured]
    if not chosen_rows:
        print(f"no row of {source} selected")
        return 2
    run_dir = runner.RUNS / run_id
    runner.acquire_lock(run_id)
    try:
        run_dir.mkdir(parents=True, exist_ok=True)
        with runner.engine_state(bench, run_id, snapshot) as (state, parts):
            root = bench.engine_root
            backend_files = dict(runner.tree_files(root / "pcbx" / "route" / "backends", base=root),
                                 **runner.tree_files(root / "pcbx" / "ext", base=root))
            info = {"run_id": run_id, "kind": f"external routers: the raw boards of {source} through the gate again "
                                              "(K-300, second set, D-145)", "regated_from": source,
                    "started": runner.now(), "budget_s": earlier.get("budget_s"), "gate_time_s": gate_time, "jobs": jobs,
                    "state": state, "rows": [row["id"] for row in chosen_rows], "backends": earlier.get("backends") or [],
                    "run_backends": names, "options": earlier.get("options") or {},
                    "fingerprint": runner.fingerprint(parts), "role": runner.ROLE,
                    "backends_fingerprint": runner.fingerprint({"backends": backend_files})["backends"],
                    "source": {"fingerprint": earlier.get("fingerprint"), "started": earlier.get("started"),
                               "finished": earlier.get("finished"), "load": earlier.get("load"),
                               "backends_fingerprint": earlier.get("backends_fingerprint")}}
            runner.write_json(run_dir / "run.json", info)
            print(f"external routers {run_id}: the raw boards of {source} through the gate again - {len(names)} backends x "
                  f"{len(chosen_rows)} rows, gate time "
                  + (f"{gate_time:.0f} s" if gate_time else "what the earlier call had left of its budget (60 s at least)")
                  + f", jobs {jobs}" + (f", snapshot {state['root']}" if snapshot else ", the working tree"), flush=True)
            for name in names:
                todo = [row for row in chosen_rows if (source_dir / name / row["id"] / "row.json").is_file()]
                done: List[str] = []

                def one(row: dict, backend: str = name) -> dict:
                    try:
                        return regate_job(bench, run_dir, source_dir, backend, row, gate_time, keep_work,
                                          earlier.get("options") or {})
                    finally:
                        done.append(row["id"])

                text = lambda backend=name: f"external routers, gate again: {backend} {len(done)}/{len(todo)} rows"   # noqa: E731
                with runner.Beat(text, prefix=run_id), \
                        concurrent.futures.ThreadPoolExecutor(max_workers=max(1, jobs)) as pool:
                    for record in pool.map(one, todo):
                        score = runner.read_json(run_dir / name / record["row"] / "score.json") or {}
                        before = runner.read_json(source_dir / name / record["row"] / "score.json") or {}
                        print(f"  {name:18s} {record['row']:30s} " + (
                            "kept (no raw board in the earlier run)" if not record.get("regated") else
                            f"routed {before.get('routed_pct')} -> {score.get('routed_pct')} %  unconnected "
                            f"{before.get('unconnected')} -> {score.get('unconnected')}  DRC {before.get('drc_errors')} -> "
                            f"{score.get('drc_errors')}  gate {record['seconds_gate']} s"
                            if record["scored"] else
                            f"NO ADOPTED BOARD ({'; '.join(record['result'].get('notes') or [])[:120] or 'exit ' + str(record['exit_code'])})"),
                            flush=True)
                summary = runner.total(bench, run_dir / name, f"external router alone, its raw boards of {source} through "
                                       f"the gate again: {name}", f"K-300 second set; no router was run; no check.json; "
                                       f"jobs {jobs}", latest=False)
                if summary is not None:
                    runner.write_json(run_dir / name / "summary.json", summary)
            info["finished"] = runner.now()
            runner.write_json(run_dir / "run.json", info)
        return 0
    finally:
        runner.release_lock()


def count_capped(run_dir: Path) -> List[str]:
    """For every judged board of the run whose list of unconnected items is full (499; ACCEPTANCE_NOTES N-018):
    KiCad's own count of the open connections, kept as open_true.json beside the score (shown in the table, not
    scored). Returns the scores that were counted now."""
    scores = sorted(run_dir.glob("*/*/score.json")) + sorted(run_dir.glob("*/*/raw/score.json"))
    todo = []
    for path in scores:
        score = runner.read_json(path) or {}
        cap = runner.cap_of_score(score)
        kept = runner.read_json(path.with_name("open_true.json")) or {}
        if cap and cap["unconnected_full"] and not (kept.get("board_sha256") == score.get("board_sha256")
                                                     and "open" in kept):
            todo.append(path)
    for index in range(0, len(todo), 6):
        subprocess.run([runner.PYTHON, "-m", "pcbx.checker.batch", "open-count", *map(str, todo[index:index + 6])],
                       cwd=str(ROOT), capture_output=True, text=True, creationflags=runner.NO_WINDOW, timeout=3600)
    return [runner.relative(path) for path in todo]


def table(run_id: Optional[str], out: Optional[str], later: Optional[str] = None, first_title: str = "",
          later_title: str = "") -> int:
    """results/router_benchmark_external.md from a run; `later`: a second run that measured some rows again from a
    later state of the code - both sets of numbers are shown (`first_title` / `later_title` name the two states)."""
    run_id = run_id or latest_run()
    if not run_id or not (runner.RUNS / run_id / "run.json").is_file():
        print("no run of the external routers")
        return 2
    if later and not (runner.RUNS / later / "run.json").is_file():
        print(f"no run {later}")
        return 2
    counted = count_capped(runner.RUNS / run_id) + (count_capped(runner.RUNS / later) if later else [])
    if counted:
        print(f"open connections counted by KiCad's connectivity for {len(counted)} boards at the cap of the DRC list")
    command = [runner.PYTHON, "-m", "pcbx.checker.batch", "external-table", str(runner.RUNS / run_id),
               "--out", str(out or TABLE)]
    if later:
        command += ["--later", str(runner.RUNS / later), "--first-title", first_title, "--later-title", later_title]
    done = subprocess.run(command, cwd=str(ROOT), capture_output=True, text=True, creationflags=runner.NO_WINDOW)
    print(((done.stdout or "") + (done.stderr or "")).strip()[-800:])
    return done.returncode


def status(run_id: Optional[str]) -> int:
    run_id = run_id or latest_run()
    if not run_id:
        print("no run of the external routers")
        return 0
    run_dir = runner.RUNS / run_id
    info = runner.read_json(run_dir / "run.json") or {}
    print(f"{run_id}: started {info.get('started')}, finished {info.get('finished')}, budget {info.get('budget_s')} s, "
          f"jobs {info.get('jobs')}, {len(info.get('rows') or [])} rows")
    for name in info.get("run_backends") or []:
        records = [runner.read_json(path) or {} for path in sorted((run_dir / name).glob("*/row.json"))]
        print(f"  {name:20s} rows done {len(records)}, with an adopted board {sum(1 for r in records if r.get('scored'))}, "
              f"ended at the limit {sum(1 for r in records if r.get('ended_at_limit'))}")
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("run")
    p.add_argument("--backends", help="names, comma separated (default: every backend that is available)")
    p.add_argument("--rows", help="route rows, comma separated (default: all 21)")
    p.add_argument("--budget", type=float, default=DEFAULT_BUDGET_S)
    p.add_argument("--jobs", type=int, default=1)
    p.add_argument("--run-id")
    p.add_argument("--resume", action="store_true", help="continue --run-id: jobs that have their row.json are kept")
    p.add_argument("--live", action="store_true", help="the working tree, not a snapshot of it")
    p.add_argument("--keep-work", action="store_true")
    p.add_argument("--task", default="", help="the claimed task: the heartbeats begin with this id")
    p.add_argument("--options", help="JSON file: {\"rules\": ..., \"layer_plan\": ...} passed to every backend alike")
    p = sub.add_parser("table")
    p.add_argument("--run-id")
    p.add_argument("--out")
    p.add_argument("--later-run", dest="later_run", help="a second run that measured some rows again from a later state")
    p.add_argument("--first-title", dest="first_title", default="")
    p.add_argument("--later-title", dest="later_title", default="")
    p = sub.add_parser("status")
    p.add_argument("--run-id")
    p = sub.add_parser("load", help="say in run.json what else the PC did during the run; the table prints it")
    p.add_argument("--run-id", required=True)
    p.add_argument("--text", required=True)
    p = sub.add_parser("regate", help="the raw boards of an earlier run through the gate of now; no router is run")
    p.add_argument("--from", dest="source", required=True, help="the run whose raw boards are taken")
    p.add_argument("--run-id", required=True)
    p.add_argument("--backends")
    p.add_argument("--rows")
    p.add_argument("--jobs", type=int, default=1)
    p.add_argument("--gate-time", dest="gate_time", type=float, default=None,
                   help="seconds for the gate of every board (default: what the earlier call had left of its budget)")
    p.add_argument("--live", action="store_true", help="the working tree, not a snapshot of it")
    p.add_argument("--keep-work", action="store_true")
    p.add_argument("--task", default="", help="the claimed task: the heartbeats begin with this id")
    args = parser.parse_args(argv)
    if args.command == "regate":
        runner.TASK = args.task or ""
        names = [name.strip() for name in args.backends.split(",") if name.strip()] if args.backends else None
        return regate(args.source, args.run_id, names, args.rows, args.jobs, args.gate_time, not args.live, args.keep_work)
    if args.command == "load":
        path = runner.RUNS / args.run_id / "run.json"
        info = runner.read_json(path)
        if not info:
            print(f"no run {args.run_id}")
            return 2
        info["load"] = " ".join(args.text.split())
        runner.write_json(path, info)
        print(f"{args.run_id}: load noted ({len(info['load'])} characters)")
        return 0
    if args.command == "run":
        runner.TASK = args.task or ""
        options = (runner.read_json(args.options) or {}) if args.options else {}
        if args.resume and not args.run_id:
            print("--resume needs --run-id")
            return 2
        run_id = args.run_id or datetime.now().strftime("external_%Y%m%d_%H%M%S")
        names = [name.strip() for name in args.backends.split(",") if name.strip()] if args.backends else None
        return run(names, args.rows, args.budget, args.jobs, run_id, args.resume, not args.live, options, args.keep_work)
    if args.command == "table":
        return table(args.run_id, args.out, args.later_run, args.first_title, args.later_title)
    return status(args.run_id)


if __name__ == "__main__":
    sys.exit(main())
