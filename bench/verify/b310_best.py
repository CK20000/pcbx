"""
bench/verify/b310_best.py - CHECKER-B's own measurement for the verification of task B-310:
`pcbx.route.backends.best(...)` (BUILDER-B: pcbx/route/backends/_best.py, _worker.py, _order.json).

    python bench/verify/b310_best.py signature             point 1: the call; when it was agreed and when it was built
    python bench/verify/b310_best.py order                 point 8: _order.json against my own K-300 run, no name in the code
    python bench/verify/b310_best.py probes [--only S1,S8] points 2 - 6: what best() does with stand-in backends
    python bench/verify/b310_best.py real [--rows a,b] [--limits 600,300]      point 7: the two boards with the real routers
    python bench/verify/b310_best.py report --verdict V --summary S [--history H]   -> results/verify/B-310.md

The accept text (swarm/TASKS.json, B-310), point by point:
  1. signature agreed with BUILDER-A (inbox) before building
  2. each backend through its run() and the adoption gate on a COPY
  3. the time limit is kept for the whole call (CASE-046: a backend that overruns is ended with everything it started)
  4. the result with the fewest open connections wins (ties: fewer items stripped at the gate, then fewer vias)
  5. a log line per backend (open before / after, vias, seconds, why it lost)
  6. a board no backend improves comes back unchanged
  7. test on public_devobordo.route and synth_g4_6layer.route with numbers
  8. the order of the backends is data (results of K-300), not code

Nothing of the BUILDER's tests or fixtures is used. The stand-in backends are my own (bench/verify/b310_probes.py):
best() takes them through its documented entry form {"name", "module"}. Where a stand-in replays a routed board it
is a real adopted board with the real run() result of a real backend, kept by my K-300 run - used as a fixture; the
numbers the verdict rests on (open connections by KiCad, vias, items taken off) are measured again here.

Data: results/verify_data/B-310/*.json; scratch: tmp/checker-b/verify_b310/ (removed scenario by scenario).
"""
from __future__ import annotations

import argparse
import ast
import ctypes
import hashlib
import inspect
import json
import os
import re
import shutil
import sys
import time
from pathlib import Path
from typing import Dict, List, Optional

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

DATA = ROOT / "results" / "verify_data" / "B-310"
SCRATCH = ROOT / "tmp" / "checker-b" / "verify_b310"
EVIDENCE = ROOT / "results" / "verify" / "B-310.md"
K300 = ROOT / "results" / "runs" / "external_k300_v2"
# what K-300 says of the backends NOW: its second set (the raw boards of v2 through the gate of B-312, D-145;
# every backend has all 21 rows there, regated or kept) - the order of the backends has to be THIS data
K300_LATEST = ROOT / "results" / "runs" / "external_k300_owner"
BACKENDS = ROOT / "pcbx" / "route" / "backends"
UNDER_TEST = ("_best.py", "_worker.py", "_order.json", "__init__.py", "_common.py")
PROBE_MODULE = "bench.verify.b310_probes"
REAL_NAMES = ("kicadroutingtools", "freerouting", "trouting", "fastroute")


def now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S%z")


def sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


MEASURED = {name: sha256(BACKENDS / name) for name in UNDER_TEST}      # the files this process imports


def write_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        json.dump(data, handle, indent=1, default=str)
        handle.write("\n")


def read_json(path: Path, default=None):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def manifest_row(row_id: str) -> dict:
    manifest = json.loads((ROOT / "bench" / "manifest.json").read_text(encoding="utf-8"))
    return next(row for row in manifest["rows"] if row["id"] == row_id)


def stage_copy(row_id: str, target: Path) -> Path:
    """A copy of the row's frozen stage folder; -> the board file of the copy."""
    row = manifest_row(row_id)
    source = (ROOT / row["input"]).parent
    shutil.rmtree(target, ignore_errors=True)
    shutil.copytree(source, target)
    return target / Path(row["input"]).name


def folder_hashes(folder: Path) -> Dict[str, str]:
    return {path.relative_to(folder).as_posix(): sha256(path) for path in sorted(folder.rglob("*")) if path.is_file()}


def alive(pid: int) -> bool:
    """Is a process with this id still running? (Windows: its exit code is STILL_ACTIVE.)"""
    if os.name != "nt":
        try:
            os.kill(pid, 0)
            return True
        except OSError:
            return False
    handle = ctypes.windll.kernel32.OpenProcess(0x1000, False, int(pid))       # PROCESS_QUERY_LIMITED_INFORMATION
    if not handle:
        return False
    try:
        code = ctypes.c_ulong()
        ctypes.windll.kernel32.GetExitCodeProcess(handle, ctypes.byref(code))
        return code.value == 259
    finally:
        ctypes.windll.kernel32.CloseHandle(handle)


# --------------------------------------------------------------------------------------------- my own numbers
def kicad_count(board: Path, context: Optional[Path], key: str) -> dict:
    """KiCad's own numbers of a board: zones filled by KiCad, DRC under the project of `context` (the input of the
    row; None: the board's own folder). Cached by the bytes of the two files."""
    from pcbx.checker import drc
    cache_path = DATA / "counts.json"
    cache = read_json(cache_path, {}) or {}
    digest = sha256(board) + ":" + (sha256(context) if context else "own")
    if digest in cache:
        return cache[digest]
    work = SCRATCH / "drc" / key
    shutil.rmtree(work, ignore_errors=True)
    started = time.time()
    result = drc.run(board, parity=False, refill=True, work_dir=work, context_of=context)
    entry = {"unconnected": result["unconnected"], "errors": result["errors"],
             "errors_by_type": dict(result["errors_by_type"]), "scored_errors": result.get("scored_errors"),
             "capped": result.get("capped"), "seconds": round(time.time() - started, 1), "counted": now(),
             "board": Path(board).relative_to(ROOT).as_posix()}
    shutil.rmtree(work, ignore_errors=True)
    cache = read_json(cache_path, {}) or {}
    cache[digest] = entry
    write_json(cache_path, cache)
    return entry


def copper_ids(board_path: Path) -> Dict[str, set]:
    """The uuids of the tracks and of the vias of a board file (the foundation's reader, not the code under test)."""
    from pcbx.board import Board
    board = Board.load(board_path)
    return {"tracks": {track.uuid for track in board.tracks}, "vias": {via.uuid for via in board.vias}}


def stored_call(backend: str, row_id: str) -> dict:
    """One kept call of my K-300 run as a replay fixture, with my own numbers of its adopted board."""
    folder = K300 / backend / row_id
    row = manifest_row(row_id)
    name = Path(row["input"]).name
    out, raw = folder / "out" / name, folder / "raw" / name
    result = read_json(folder / "result.json") or {}
    adoption = result.get("adoption") or {}
    entry = {"backend": backend, "row": row_id, "board": out.relative_to(ROOT).as_posix(),
             "result": (folder / "result.json").relative_to(ROOT).as_posix(), "board_sha256": sha256(out),
             "gate_opens": adoption.get("opens"), "gate_stripped_items": adoption.get("stripped_items"),
             "result_vias": len((result.get("new_items") or {}).get("vias") or [])}
    counted = kicad_count(out, ROOT / row["input"], f"{backend}_{row_id}")
    ids = copper_ids(out)
    entry.update({"my_open": counted["unconnected"], "my_vias": len(ids["vias"]), "my_tracks": len(ids["tracks"])})
    if raw.is_file():
        raw_ids = copper_ids(raw)
        entry["my_taken_off"] = len((raw_ids["tracks"] | raw_ids["vias"]) - (ids["tracks"] | ids["vias"]))
    else:
        entry["my_taken_off"] = None
    return entry


# --------------------------------------------------------------------------------------------- one call of best()
def call_best(tag: str, row_id: str, entries, limit: float, parts: Optional[dict] = None, nets=None,
              order_file: Optional[Path] = None, out_is_input: bool = False, rules: Optional[dict] = None,
              layer_plan: Optional[dict] = None) -> dict:
    """best() on a fresh copy of the row's stage folder. -> everything that was observed from outside."""
    from pcbx.route import backends
    from pcbx.route.backends import _best
    work = SCRATCH / tag
    shutil.rmtree(work, ignore_errors=True)
    board = stage_copy(row_id, work / "in")
    hashes_before = folder_hashes(work / "in")
    records = work / "records"
    plan_path = work / "plan.json"
    write_json(plan_path, {"record_dir": str(records), "parts": parts or {}})
    os.environ["B310_PLAN"] = str(plan_path)
    out = board if out_is_input else work / "out" / board.name
    log = work / "best.log"
    if rules is None:
        rules = {"backend_options": {"best": {"keep_work": True}}}
    original_order = _best.ORDER_FILE
    if order_file is not None:
        _best.ORDER_FILE = Path(order_file)                 # my process only: best() reads the order when it is called
    started = time.time()
    error = None
    result: dict = {}
    try:
        result = backends.best(str(board), str(out), nets, [], rules, layer_plan, limit, str(log), names=entries)
    except Exception as problem:                             # reported, never hidden
        error = f"{type(problem).__name__}: {problem}"
    finally:
        _best.ORDER_FILE = original_order
    wall = round(time.time() - started, 2)
    hashes_after = folder_hashes(work / "in")
    calls = {}
    pids: Dict[str, List[int]] = {}
    if records.is_dir():
        for path in sorted(records.glob("*.call.json")):
            calls[path.name[:-len(".call.json")]] = read_json(path)
        for path in sorted(records.glob("*.pids.txt")):
            pids[path.name[:-len(".pids.txt")]] = [int(line) for line in path.read_text(encoding="utf-8").split() if line]
    stage_boards = {}
    work_dir = out.parent / f"{out.stem}.best_work"
    if work_dir.is_dir():
        for stage in sorted(path for path in work_dir.iterdir() if path.is_dir()):
            candidate = stage / "out" / board.name
            if candidate.is_file():
                stage_boards[stage.name] = {"path": candidate, "sha256": sha256(candidate)}
    observed = {
        "tag": tag, "row": row_id, "made": now(), "limit_s": limit, "wall_s": wall, "error": error,
        "input_untouched": hashes_before == hashes_after, "input_files": len(hashes_before),
        "input_sha256": hashes_before.get(board.name), "out_exists": out.is_file() and not out_is_input,
        "out_sha256": sha256(out) if out.is_file() else None, "backend": result.get("backend"),
        "ok": result.get("ok"), "seconds": result.get("seconds"), "tried": result.get("tried"),
        "notes": [str(note)[:400] for note in (result.get("notes") or [])][:6],
        "result_keys": sorted(result), "calls": calls, "pids": pids,
        "log_lines": log.read_text(encoding="utf-8").splitlines() if log.is_file() else [],
        "stage_boards": {name: entry["sha256"] for name, entry in stage_boards.items()},
        "entries": [entry if isinstance(entry, str) else entry.get("name") for entry in (entries or [])],
        # what every started stand-in was handed as its board: the caller's input itself, or a copy of it?
        "handed_the_input_itself": [name for name, call in calls.items() if call and call["board_path"] == str(board)],
        "handed_input_bytes": all(call["board_sha256"] == hashes_before.get(board.name) for call in calls.values() if call),
        "under_test_sha256": MEASURED,
    }
    observed["_paths"] = {"work": work, "board": board, "out": out, "stage_boards": stage_boards}
    return observed


def finish(observed: dict, keep: bool = False) -> dict:
    """Drop the paths (not JSON) and the scratch of a scenario."""
    paths = observed.pop("_paths", None)
    if paths and not keep:
        shutil.rmtree(paths["work"], ignore_errors=True)
    return observed


def probe(name: str, kind: str, share: Optional[float] = None, **part) -> tuple:
    entry = {"name": name, "module": PROBE_MODULE, "min_time_s": 20}
    if share is not None:
        entry["share"] = share
    return entry, dict(part, kind=kind)


def replay(name: str, stored: dict, share: Optional[float] = None, edit: Optional[dict] = None) -> tuple:
    return probe(name, "replay", share, board=str(ROOT / stored["board"]), result=str(ROOT / stored["result"]),
                 edit=edit or {})


def log_check(observed: dict) -> dict:
    """Accept point 5: the log says per backend open before / after, vias, seconds and why it lost. `why_in_log`:
    the reason the result gives for the backend in `tried` (its last word) stands on a line of the log that names
    the backend - for the winner: the line 'winner: <name>'.
    HOW 'a log line per backend' IS READ: the log is written as the call goes, so a backend that leads when it
    comes back cannot have on that line why it loses LATER. Since the repair of 2026-12-01 (_best.py 66068bf8) such
    a backend has a second line ('<name>: lost to <winner>: ...'). The four facts are looked for in ALL the lines
    of a backend, and `lines` says how many it has; the first verification read them from its last line only."""
    lines = observed["log_lines"]
    rows = {}
    for row in observed.get("tried") or []:
        name = row["backend"]
        # a line of the log is `HH:MM:SS  best  +  1.2s  <text>`; a backend's own lines begin their text with its name
        mine = [line for line in lines if re.search(rf"\+\s*\d+\.\d+s\s+{re.escape(name)}: ", line)]
        text = mine[-1] if mine else ""
        started = bool(row.get("time_limit_s"))
        why = str(row.get("why") or "")
        if why == "the winner":
            why_in_log = any(f"winner: {name}" in line for line in lines)
        else:
            why_in_log = bool(why) and any(why[:40] in line for line in mine)
        rows[name] = {
            "lines": len(mine), "started": started,
            "has_open": any(re.search(r"open \S+ -> \S+", line) for line in mine),
            "has_seconds": any(re.search(r"\d+ s of \d+ s", line) for line in mine),
            "has_vias": any(re.search(r"\d+ via\(s\),", line) for line in mine),
            "why_in_log": why_in_log, "last_line": text[text.find(name):][:200] if text else "",
            "first_line": mine[0][mine[0].find(name):][:200] if mine else "",
            "why": why,
        }
    return rows


# --------------------------------------------------------------------------------------------- point 1
def signature() -> int:
    from pcbx.route import backends
    from pcbx.route.backends import _best
    wanted = ["board_path", "out_path", "nets", "protected", "rules", "layer_plan", "time_limit_s", "log_path", "names"]
    public = list(inspect.signature(backends.best).parameters)
    private = list(inspect.signature(_best.best).parameters)
    defaults = {name: parameter.default for name, parameter in inspect.signature(backends.best).parameters.items()
                if parameter.default is not inspect.Parameter.empty}
    interfaces = (ROOT / "swarm" / "INTERFACES.md").read_text(encoding="utf-8")
    line = next((text for text in interfaces.splitlines() if "pcbx.route.backends.best(" in text), "")
    messages = []
    pattern = re.compile(r"^## (\S+) \| from (\S+)")
    for inbox in ("BUILDER-A", "BUILDER-B", "COORDINATOR"):
        current = None
        for text in (ROOT / "swarm" / "inbox" / f"{inbox}.md").read_text(encoding="utf-8").splitlines():
            match = pattern.match(text)
            if match:
                current = (match.group(1), match.group(2))
            elif current and "best(" in text and ("B-310" in text or "backends.best" in text or "names=" in text):
                where = text.find("best(")
                messages.append({"inbox": inbox, "time": current[0], "from": current[1],
                                 "text": text[max(0, where - 220): where + 330]})
    stat = (BACKENDS / "_best.py").stat()
    task = next(task for task in read_json(ROOT / "swarm" / "TASKS.json")["tasks"] if task["id"] == "B-310")
    data = {"made": now(), "public_parameters": public, "private_parameters": private, "defaults": defaults,
            "as_interfaces_7": public == wanted, "interfaces_line": line.strip(),
            "best_py_created": time.strftime("%Y-%m-%dT%H:%M:%S%z", time.localtime(stat.st_ctime)),
            "best_py_written": time.strftime("%Y-%m-%dT%H:%M:%S%z", time.localtime(stat.st_mtime)),
            "task_added": task.get("added_at"), "task_claimed": task.get("claimed_at"),
            "task_finished": task.get("finished_at"), "messages": messages[:14], "under_test_sha256": MEASURED}
    write_json(DATA / "signature.json", data)
    print("public best():", public, "defaults", defaults)
    print("as INTERFACES 7:", data["as_interfaces_7"], "| _best.best() has also:", [name for name in private if name not in public])
    print("task added", data["task_added"], "claimed", data["task_claimed"], "| _best.py created", data["best_py_created"])
    for message in messages[:14]:
        print(f"  {message['time'][11:19]} {message['from']:<11} -> {message['inbox']:<11} ... {message['text'][:230]}")
    return 0


# --------------------------------------------------------------------------------------------- point 8
def order() -> int:
    from pcbx.route.backends import _best
    scores: Dict[str, Dict[str, dict]] = {}
    source = K300_LATEST if K300_LATEST.is_dir() else K300
    for backend in sorted(path.name for path in source.iterdir() if path.is_dir() and not path.name.startswith("_")):
        for row in sorted(path for path in (source / backend).iterdir() if path.is_dir()):
            score = read_json(row / "score.json")
            if score and score.get("routed_pct") is not None:
                scores.setdefault(backend, {})[row.name] = score
    common = sorted(set.intersection(*(set(rows) for rows in scores.values())))
    mine = []
    for backend, rows in scores.items():
        mine.append({"name": backend,
                     "mean_routed_pct": round(sum(float(rows[row]["routed_pct"]) for row in common) / len(common), 2),
                     "drc_errors": sum(int(rows[row].get("drc_errors") or 0) for row in common),
                     "vias": sum(int(rows[row].get("vias") or 0) for row in common)})
    mine.sort(key=lambda entry: (-entry["mean_routed_pct"], entry["drc_errors"], entry["vias"], entry["name"]))
    file = read_json(BACKENDS / "_order.json")
    in_file = [entry["name"] for entry in file["order"]]
    used = [entry["name"] for entry in _best.order()]
    # no backend name in the code: every string constant of _best.py and _worker.py outside the docstrings
    literal_hits = {}
    for name in ("_best.py", "_worker.py"):
        tree = ast.parse((BACKENDS / name).read_text(encoding="utf-8"))
        docstrings = set()
        for node in ast.walk(tree):
            if isinstance(node, (ast.Module, ast.FunctionDef, ast.ClassDef)) and node.body \
                    and isinstance(node.body[0], ast.Expr) and isinstance(node.body[0].value, ast.Constant) \
                    and isinstance(node.body[0].value.value, str):
                docstrings.add(id(node.body[0].value))
        hits = []
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in docstrings:
                for backend in REAL_NAMES + ("own",):
                    if backend in node.value.lower():
                        hits.append({"line": node.lineno, "text": node.value[:80]})
        literal_hits[name] = hits
    data = {"made": now(), "run": source.relative_to(ROOT).as_posix(), "rows_in_common": len(common), "mine": mine,
            "my_order": [entry["name"] for entry in mine], "file_order": in_file, "file_measured": file.get("measured"),
            "order_used_by_best": used, "file_source": file.get("source"),
            "same_order": [entry["name"] for entry in mine] == in_file == used,
            "same_numbers": [(entry["name"], entry["mean_routed_pct"]) for entry in mine]
            == [(entry["name"], entry["mean_routed_pct"]) for entry in file.get("measured") or []],
            "backend_names_in_code": literal_hits, "file_entries": file["order"], "under_test_sha256": MEASURED}
    write_json(DATA / "order.json", data)
    print(f"my means over {len(common)} rows of {data['run']}:",
          ", ".join(f"{entry['name']} {entry['mean_routed_pct']}" for entry in mine))
    print("order in _order.json:", in_file, "| used by best():", used, "| same order:", data["same_order"],
          "| same numbers:", data["same_numbers"])
    print("backend names in the code of _best.py / _worker.py:", literal_hits)
    return 0


# --------------------------------------------------------------------------------------------- points 2 - 6
def scenario_winner(only) -> List[dict]:
    """S1 / S1r: the fewest open connections win; a tie on the open connections goes to the fewer items taken off."""
    made = []
    row_id = "stickhub.route"
    stored = {name: stored_call(name, row_id) for name in REAL_NAMES}
    orders = {"S1": ["fastroute", "trouting", "freerouting", "kicadroutingtools"],
              "S1r": ["kicadroutingtools", "freerouting", "trouting", "fastroute"]}
    for tag, names in orders.items():
        if only and tag not in only:
            continue
        entries, parts = [], {}
        for name in names:
            entry, part = replay(f"{name}_replay", stored[name])
            entries.append(entry)
            parts[entry["name"]] = part
        observed = call_best(tag, row_id, entries, 150.0, parts)
        paths = observed["_paths"]
        input_count = kicad_count(paths["board"], None, f"{tag}_input")
        out_count = kicad_count(paths["out"], paths["board"], f"{tag}_out") if observed["out_exists"] else None
        ranked = sorted(names, key=lambda name: (stored[name]["my_open"], stored[name]["my_taken_off"] or 0,
                                                 stored[name]["my_vias"], names.index(name)))
        observed.update({"what": "four real adopted boards of my K-300 run replayed; the winner by my own numbers",
                         "stored": stored, "my_open_before": input_count["unconnected"],
                         "my_open_of_out": out_count["unconnected"] if out_count else None,
                         "expected_winner": f"{ranked[0]}_replay",
                         "out_is_winner_board": observed["out_sha256"] == stored[ranked[0]]["board_sha256"],
                         "log_check": log_check(observed)})
        made.append(finish(observed))
    return made


def scenario_ties(only) -> List[dict]:
    """S3: as many open and as many taken off -> fewer vias. S4: everything equal -> the earlier one."""
    made = []
    row_id = "stickhub.route"
    krt, free = stored_call("kicadroutingtools", row_id), stored_call("freerouting", row_id)
    cases = {
        # constructed: the krt board (15 open, 70 vias) is said to have had 85 items taken off, like freerouting's
        "S3": [("more_vias", krt, {"stripped_items": 85}), ("fewer_vias", free, None)],
        "S3r": [("fewer_vias", free, None), ("more_vias", krt, {"stripped_items": 85})],
        "S4": [("first", free, None), ("second", free, None)],
        "S4r": [("second", free, None), ("first", free, None)],
    }
    expected = {"S3": "fewer_vias", "S3r": "fewer_vias", "S4": "first", "S4r": "second"}
    for tag, members in cases.items():
        if only and tag not in only:
            continue
        entries, parts = [], {}
        for name, stored, edit in members:
            entry, part = replay(name, stored, edit=edit)
            entries.append(entry)
            parts[name] = part
        observed = call_best(tag, row_id, entries, 120.0, parts)
        observed.update({"what": "ties: constructed from two real adopted boards with 15 open connections each "
                                 "(S3: the number of items taken off of one of them is set to the other's 85)",
                         "expected_winner": expected[tag], "members": [(name, stored["backend"], edit)
                                                                      for name, stored, edit in members],
                         "log_check": log_check(observed)})
        made.append(finish(observed))
    return made


def scenario_zero(only) -> List[dict]:
    """S5: a result that leaves nothing open ends the search - the later backends are not started."""
    if only and "S5" not in only:
        return []
    row_id = "synth_led_2layer.route"
    stored = {name: stored_call(name, row_id) for name in ("kicadroutingtools", "freerouting", "trouting")}
    entries, parts = [], {}
    for name in ("trouting", "freerouting", "kicadroutingtools"):
        entry, part = replay(f"{name}_replay", stored[name])
        entries.append(entry)
        parts[entry["name"]] = part
    observed = call_best("S5", row_id, entries, 120.0, parts)
    paths = observed["_paths"]
    out_count = kicad_count(paths["out"], paths["board"], "S5_out") if observed["out_exists"] else None
    observed.update({"what": "trouting's board (3 open) first, then freerouting's (0 open), then kicadroutingtools' (0 "
                             "open): the search must end at the first board with nothing open",
                     "stored": stored, "expected_winner": "freerouting_replay",
                     "my_open_of_out": out_count["unconnected"] if out_count else None,
                     "log_check": log_check(observed)})
    return [finish(observed)]


def scenario_unchanged(only) -> List[dict]:
    """S6: nobody improves the board. S7: no net to route. S11: the input is never written over."""
    made = []
    row_id = "stickhub.route"
    if not only or "S6" in only:
        before = manifest_row(row_id)["unconnected_filled"]
        members = [probe("same", "same", open_before=before), probe("worse", "worse", open_before=before),
                   probe("raises", "raise"), probe("no_board", "no_board", open_before=before), probe("exits", "exit")]
        observed = call_best("S6", row_id, [entry for entry, _part in members], 150.0,
                             {entry["name"]: part for entry, part in members})
        observed.update({"what": "five stand-ins that improve nothing: the same board, a claim of more open "
                                 "connections, an exception, a claimed result without a board, a process that ends "
                                 "without a result", "expect_unchanged": True,
                         "out_is_input_bytes": observed["out_sha256"] == observed["input_sha256"],
                         "log_check": log_check(observed)})
        made.append(finish(observed))
    if not only or "S7" in only:
        members = [probe("never_started", "same", open_before=0)]
        observed = call_best("S7", row_id, [entry for entry, _part in members], 60.0,
                             {entry["name"]: part for entry, part in members}, nets=[])
        observed.update({"what": "nets = []: nothing to route", "expect_unchanged": True,
                         "out_is_input_bytes": observed["out_sha256"] == observed["input_sha256"],
                         "log_check": log_check(observed)})
        made.append(finish(observed))
    if not only or "S11" in only:
        members = [probe("same", "same", open_before=0)]
        observed = call_best("S11", row_id, [entry for entry, _part in members], 60.0,
                             {entry["name"]: part for entry, part in members}, out_is_input=True)
        observed.update({"what": "out_path = board_path: best() must refuse (HR-OUT-01)", "expect_error": True})
        made.append(finish(observed))
    if not only or "S13" in only:
        # what best() does with a result that did NOT go through a gate: the stand-in hands back the unrouted input
        # and says that nothing is open any more
        before = manifest_row(row_id)["unconnected_filled"]
        members = [probe("claims_all_routed", "claim", open_before=before),
                   probe("after_it", "same", open_before=before)]
        observed = call_best("S13", row_id, [entry for entry, _part in members], 120.0,
                             {entry["name"]: part for entry, part in members})
        paths = observed["_paths"]
        out_count = kicad_count(paths["out"], paths["board"], "S13_out") if observed["out_exists"] else None
        observed.update({"what": "a stand-in whose run() calls no gate: it returns the unrouted input board and a "
                                 f"result that says open {before} -> 0",
                         "my_open_of_out": out_count["unconnected"] if out_count else None,
                         "out_is_input_bytes": observed["out_sha256"] == observed["input_sha256"],
                         "log_check": log_check(observed)})
        made.append(finish(observed))
    return made


def scenario_time(only) -> List[dict]:
    """S8: a backend that overruns its share is ended with everything it started, the next one gets its turn, the
    whole call keeps the limit. S9: the last backend overruns. S10: a limit too short to start anything."""
    made = []
    row_id = "synth_led_2layer.route"
    stored = stored_call("kicadroutingtools", row_id)
    if not only or "S8" in only:
        sleeper, sleeper_part = probe("sleeper", "sleep", share=0.5)
        good, good_part = replay("kicadroutingtools_replay", stored)
        observed = call_best("S8", row_id, [sleeper, good], 90.0, {"sleeper": sleeper_part, good["name"]: good_part})
        time.sleep(1.0)
        started = [pid for pids in observed["pids"].values() for pid in pids]
        worker = (observed["calls"].get("sleeper") or {}).get("pid")
        observed.update({"what": "limit 90 s; the first stand-in starts a child that starts a grandchild and sleeps "
                                 "900 s; the second replays a routed board",
                         "expected_winner": good["name"], "sleeper_worker_pid": worker,
                         "sleeper_worker_alive_after": alive(worker) if worker else None,
                         "started_pids": started, "started_alive_after": [pid for pid in started if alive(pid)],
                         "within_limit": observed["wall_s"] <= 90.0, "log_check": log_check(observed)})
        made.append(finish(observed))
    if not only or "S9" in only:
        sleeper, sleeper_part = probe("sleeper", "sleep")
        observed = call_best("S9", row_id, [sleeper], 45.0, {"sleeper": sleeper_part})
        time.sleep(1.0)
        started = [pid for pids in observed["pids"].values() for pid in pids]
        worker = (observed["calls"].get("sleeper") or {}).get("pid")
        observed.update({"what": "limit 45 s; the only (= the last) stand-in sleeps 900 s", "expect_unchanged": True,
                         "out_is_input_bytes": observed["out_sha256"] == observed["input_sha256"],
                         "sleeper_worker_pid": worker, "sleeper_worker_alive_after": alive(worker) if worker else None,
                         "started_pids": started, "started_alive_after": [pid for pid in started if alive(pid)],
                         "within_limit": observed["wall_s"] <= 45.0, "log_check": log_check(observed)})
        made.append(finish(observed))
    if not only or "S10" in only:
        good, good_part = replay("kicadroutingtools_replay", stored)
        observed = call_best("S10", row_id, [good], 15.0, {good["name"]: good_part})
        observed.update({"what": "limit 15 s: less than the 20 s a backend needs at least - nothing may be started",
                         "expect_unchanged": True,
                         "out_is_input_bytes": observed["out_sha256"] == observed["input_sha256"],
                         "within_limit": observed["wall_s"] <= 15.0, "log_check": log_check(observed)})
        made.append(finish(observed))
    return made


def scenario_order_file(only) -> List[dict]:
    """S12: with names=None the order is whatever the data file says at the moment of the call."""
    made = []
    row_id = "synth_led_2layer.route"
    stored = {name: stored_call(name, row_id) for name in ("trouting", "fastroute")}
    for tag, names in (("S12", ["trouting", "fastroute"]), ("S12r", ["fastroute", "trouting"])):
        if only and tag not in only:
            continue
        entries, parts = [], {}
        for name in names:
            entry, part = replay(f"{name}_replay", stored[name])
            entries.append(entry)
            parts[entry["name"]] = part
        order_file = SCRATCH / f"{tag}_order.json"
        write_json(order_file, {"schema": 1, "what": "a copy for the verification of B-310", "order": entries})
        observed = call_best(tag, row_id, None, 120.0, parts, order_file=order_file)
        observed.update({"what": "names=None; the order file (a copy of mine, never the BUILDER's file) lists two "
                                 "stand-ins in this order: " + ", ".join(entry["name"] for entry in entries),
                         "file_order": [entry["name"] for entry in entries],
                         "tried_order": [row["backend"] for row in observed.get("tried") or []],
                         "started_order": sorted(observed["calls"], key=lambda name: observed["calls"][name]["started"])})
        order_file.unlink()
        made.append(finish(observed))
    return made


def probes(only: Optional[List[str]]) -> int:
    SCRATCH.mkdir(parents=True, exist_ok=True)
    scenarios: List[dict] = []
    for function in (scenario_winner, scenario_ties, scenario_zero, scenario_unchanged, scenario_time,
                     scenario_order_file):
        for observed in function(only):
            scenarios.append(observed)
            winner = observed.get("backend")
            print(f"{observed['tag']:<5} {observed['row']:<24} limit {observed['limit_s']:>5.0f} s  wall "
                  f"{observed['wall_s']:>6.1f} s  winner {winner!s:<26} input untouched {observed['input_untouched']}  "
                  + (f"error {observed['error']}" if observed["error"] else
                     "; ".join(f"{row['backend']}: {row['open_before']} -> {row['open_after']} ({row['why'][:60]})"
                               for row in observed.get("tried") or [])), flush=True)
    stored = read_json(DATA / "probes.json", {}) or {}
    kept = {entry["tag"]: entry for entry in stored.get("scenarios", [])}
    for observed in scenarios:
        kept[observed["tag"]] = observed
    write_json(DATA / "probes.json", {"made": now(), "under_test_sha256": MEASURED, "scenarios": list(kept.values())})
    return 0


# --------------------------------------------------------------------------------------------- point 7
def real(rows: List[str], limits: List[float], load: str) -> int:
    """The two boards of the accept text with the real routers in the order of the data file."""
    from pcbx.route.backends import _best
    SCRATCH.mkdir(parents=True, exist_ok=True)
    stored = read_json(DATA / "real.json", {}) or {}
    calls = {entry["row"]: entry for entry in stored.get("calls", [])}
    for row_id, limit in zip(rows, limits):
        tag = "real_" + row_id.replace(".", "_")
        plan = read_json(K300 / "_plans" / f"{row_id}.json") or {}
        observed = call_best(tag, row_id, None, limit, rules={"backend_options": {"best": {"keep_work": True}}},
                             layer_plan=plan.get("layer_plan"))
        paths = observed["_paths"]
        input_count = kicad_count(paths["board"], None, f"{tag}_input")
        per_backend = {}
        for name, entry in paths["stage_boards"].items():
            counted = kicad_count(entry["path"], paths["board"], f"{tag}_{name}")
            ids = copper_ids(entry["path"])
            result = read_json(entry["path"].parent.parent / "result.json") or {}
            adoption = result.get("adoption") or {}
            new_errors = {kind: count - input_count["errors_by_type"].get(kind, 0)
                          for kind, count in counted["errors_by_type"].items()
                          if count > input_count["errors_by_type"].get(kind, 0)}
            per_backend[name] = {"my_open": counted["unconnected"], "my_vias": len(ids["vias"]),
                                 "my_tracks": len(ids["tracks"]), "my_new_errors_by_type": new_errors,
                                 "gate_opens": adoption.get("opens"), "gate_stripped_items": adoption.get("stripped_items"),
                                 "has_adoption": bool(adoption), "board_sha256": entry["sha256"]}
        out_count = kicad_count(paths["out"], paths["board"], f"{tag}_out") if observed["out_exists"] else None
        improved = {name: entry for name, entry in per_backend.items() if entry["my_open"] < input_count["unconnected"]}
        order_names = [entry["name"] for entry in _best.order()]
        ranked = sorted(improved, key=lambda name: (improved[name]["my_open"], improved[name]["gate_stripped_items"] or 0,
                                                    improved[name]["my_vias"], order_names.index(name)))
        observed.update({"what": "the real routers in the order of _order.json", "load": load,
                         "layer_plan_available": bool(plan), "my_open_before": input_count["unconnected"],
                         "my_errors_before": input_count["errors_by_type"], "per_backend": per_backend,
                         "my_open_of_out": out_count["unconnected"] if out_count else None,
                         "my_errors_of_out": out_count["errors_by_type"] if out_count else None,
                         "expected_winner": ranked[0] if ranked else None,
                         "out_is_winner_board": bool(ranked) and observed["out_sha256"] == per_backend[ranked[0]]["board_sha256"],
                         "within_limit": observed["wall_s"] <= limit, "log_check": log_check(observed)})
        calls[row_id] = finish(observed)
        print(f"{row_id}: limit {limit:.0f} s, wall {observed['wall_s']:.1f} s, winner {observed['backend']}, my count of "
              f"out {observed['my_open_of_out']} (input {observed['my_open_before']}); "
              + "; ".join(f"{row['backend']}: {row['open_before']} -> {row['open_after']}, {row['seconds']} s ({row['why'][:70]})"
                          for row in observed.get("tried") or []), flush=True)
        write_json(DATA / "real.json", {"made": now(), "under_test_sha256": MEASURED, "calls": list(calls.values())})
    return 0


# --------------------------------------------------------------------------------------------- the evidence file
def table(header: List[str], rows: List[List[object]]) -> List[str]:
    out = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    return out + ["| " + " | ".join(str(cell).replace("|", "/").replace("\n", " ") for cell in row) + " |" for row in rows]


def tried_cell(observed: dict) -> str:
    return "; ".join(f"{row['backend']}: {row['open_before']} -> {row['open_after']}, {row['vias']} vias, "
                     f"{row['stripped_items']} taken off, {row['seconds']} s of {row['time_limit_s']} s - {row['why']}"
                     for row in observed.get("tried") or []) or "-"


def report(verdict: str, summary: str, history: str = "") -> int:
    sig = read_json(DATA / "signature.json")
    ordered = read_json(DATA / "order.json")
    probed = read_json(DATA / "probes.json")
    reals = read_json(DATA / "real.json")
    lines = ["# B-310 - pcbx.route.backends.best(): verification by CHECKER-B (own measurement)", ""]
    if history:
        lines += [f"**History.** {history}", ""]
    lines += [f"Written {now()} by `python bench/verify/b310_best.py report`. Task B-310 (BUILDER-B); verified by "
              "CHECKER-B (owner's instruction of 2026-12-01 09:58: the router backends are CHECKER-B's to verify). "
              "Files under test: `pcbx/route/backends/_best.py`, `_worker.py`, `_order.json`, called through the shared "
              "`pcbx/route/backends/__init__.py`.", "",
              "**How it was measured.** Nothing of the BUILDER's tests or fixtures was used and its report was not the "
              "source of any number. `bench/verify/b310_best.py` calls `pcbx.route.backends.best()` on fresh copies of "
              "the frozen stage folders and looks from outside: the wall clock of the whole call, the SHA-256 of every "
              "file of the input folder before and after, the bytes of the board that came back, the log file, the "
              "processes that were started. The stand-in backends are my own module `bench/verify/b310_probes.py`, "
              "given to `best()` in its documented entry form `{\"name\", \"module\"}`; each writes down what it was "
              "called with. A stand-in that replays a routed board hands back a real adopted board with the real "
              "`run()` result of a real backend, kept by my K-300 run (`results/runs/external_k300_v2`) - a fixture; "
              "the open connections of every such board were counted again here by KiCad (zones filled, DRC under the "
              "project of the row's input: `pcbx.checker.drc.run`), its vias and the items the gate took off from the "
              "board files (raw board against adopted board, by uuid).", "",
              f"**Verdict: {verdict.upper()}** - {summary}", ""]
    # ---- point 1
    lines += ["## 1. The call, and when it was agreed (accept point 1)", ""]
    if sig:
        lines += [f"- `pcbx.route.backends.best` takes `{', '.join(sig['public_parameters'])}` (defaults: "
                  f"{sig['defaults']}); the same names in the same order as `swarm/INTERFACES.md` 7: "
                  f"**{'yes' if sig['as_interfaces_7'] else 'NO'}**. `_best.best` has one more, `runner`, which the "
                  "public function does not pass on.",
                  f"- Task B-310 added {sig['task_added']}, claimed {sig['task_claimed']}, finished "
                  f"{sig['task_finished']}; `_best.py` created {sig['best_py_created']} (file system), last written "
                  f"{sig['best_py_written']}.",
                  "- Messages in the inboxes that carry the call (time, from, inbox):", ""]
        lines += table(["Time", "From", "Inbox", "Text around the call"],
                       [[message["time"][11:19], message["from"], message["inbox"], message["text"]]
                        for message in sig["messages"]]) + [""]
    else:
        lines += ["Not measured.", ""]
    # ---- point 8
    lines += ["## 2. The order is data (accept point 8)", ""]
    if ordered:
        lines += [f"My own means from `{ordered['run']}` (`<backend>/<row>/score.json`, the frozen judge's numbers of the "
                  f"adopted boards; {ordered['rows_in_common']} rows that every backend has; ties: fewer DRC errors, "
                  "then fewer vias):", ""]
        lines += table(["Backend", "Mean routed %", "DRC errors (sum)", "Vias (sum)"],
                       [[entry["name"], entry["mean_routed_pct"], entry["drc_errors"], entry["vias"]]
                        for entry in ordered["mine"]]) + [""]
        lines += [f"- order by my numbers: {', '.join(ordered['my_order'])}; order in `_order.json`: "
                  f"{', '.join(ordered['file_order'])}; order `best()` uses with `names=None`: "
                  f"{', '.join(ordered['order_used_by_best'])} - the same: **{'yes' if ordered['same_order'] else 'NO'}**; "
                  f"the means in the file are mine to two decimals: **{'yes' if ordered['same_numbers'] else 'NO'}**.",
                  "- backend names among the string constants of the code (docstrings left out): "
                  + "; ".join(f"`{name}`: {len(hits)}" + ("" if not hits else " (" + ", ".join(
                      f"line {hit['line']}: {hit['text']!r}" for hit in hits[:4]) + ")")
                      for name, hits in ordered["backend_names_in_code"].items()) + ".",
                  "- what each entry of the file carries beside the name: "
                  + "; ".join(f"{entry['name']}: " + ", ".join(f"{key} {value}" for key, value in entry.items()
                                                                if key != "name") for entry in ordered["file_entries"]) + ".",
                  ""]
        for scenario in (probed or {}).get("scenarios", []):
            if scenario["tag"] in ("S12", "S12r"):
                lines += [f"- {scenario['tag']}: {scenario['what']} -> tried in the order "
                          f"{', '.join(scenario['tried_order'])}; started in the order "
                          f"{', '.join(scenario['started_order'])}; winner {scenario['backend']}."]
        lines += [""]
    else:
        lines += ["Not measured.", ""]
    # ---- the scenarios
    lines += ["## 3. What best() does with stand-in backends (accept points 2 to 6)", ""]
    if probed:
        rows = []
        for scenario in probed["scenarios"]:
            rows.append([scenario["tag"], scenario["row"], scenario["what"], scenario["limit_s"], scenario["wall_s"],
                         scenario.get("backend"), scenario.get("expected_winner", "-"),
                         "yes" if scenario["input_untouched"] else "NO",
                         scenario.get("error") or tried_cell(scenario)])
        lines += table(["Scenario", "Row", "What", "Limit s", "Wall clock s", "Winner (`backend`)", "Expected by my numbers",
                        "Input folder untouched", "Per backend: open before -> after, vias, taken off, seconds - why "
                                                  "(or the error)"], rows) + [""]
        by_tag = {scenario["tag"]: scenario for scenario in probed["scenarios"]}
        first = by_tag.get("S1")
        if first:
            lines += ["The four replayed boards of `stickhub.route`, with my own numbers beside the gate's:", ""]
            lines += table(["Backend of the kept call", "Open by KiCad, counted here", "Open after, as the gate said",
                            "Items taken off, raw against adopted board", "Taken off, as the gate said",
                            "Vias in the board", "Vias in the result"],
                           [[name, entry["my_open"], (entry["gate_opens"] or [None, None])[1], entry["my_taken_off"],
                             entry["gate_stripped_items"], entry["my_vias"], entry["result_vias"]]
                            for name, entry in first["stored"].items()]) + [""]
            lines += [f"Open connections of the input by my count: {first['my_open_before']}; of the board that came "
                      f"back in S1: {first['my_open_of_out']}; it is the winner's board byte for byte: "
                      f"{'yes' if first['out_is_winner_board'] else 'NO'}.", ""]
        details = []
        for tag in ("S6", "S7", "S9", "S10"):
            scenario = by_tag.get(tag)
            if scenario:
                details.append(f"{tag}: the board that came back is the input byte for byte: "
                               f"{'yes' if scenario.get('out_is_input_bytes') else 'NO'}, `backend` {scenario.get('backend')}, "
                               f"`ok` {scenario.get('ok')}")
        if details:
            lines += ["Unchanged boards - " + "; ".join(details) + ".", ""]
        for tag in ("S8", "S9"):
            scenario = by_tag.get(tag)
            if scenario:
                lines += [f"{tag} - {scenario['what']}: wall clock {scenario['wall_s']} s of {scenario['limit_s']} s "
                          f"(within the limit: {'yes' if scenario['within_limit'] else 'NO'}); the stand-in's worker "
                          f"process {scenario['sleeper_worker_pid']} alive afterwards: "
                          f"{scenario['sleeper_worker_alive_after']}; processes it started: {scenario['started_pids']}, "
                          f"alive afterwards: {scenario['started_alive_after'] or 'none'}.", ""]
        logs = []
        for scenario in probed["scenarios"]:
            for name, check in (scenario.get("log_check") or {}).items():
                logs.append([scenario["tag"], name, check["lines"], "yes" if check["started"] else "no",
                             "yes" if check["has_open"] else "-", "yes" if check["has_vias"] else "-",
                             "yes" if check["has_seconds"] else "-", check["why"],
                             "yes" if check["why_in_log"] else "NO", check["last_line"]])
        lines += ["The log (accept point 5): the lines of each backend in the log file of the call, what they hold "
                  "between them, and whether the reason the result gives for the backend (`tried[].why`, its last "
                  "word) stands on a line of the log that names it (for the winner: the line `winner: <name>`). The "
                  "log is written as the call goes: a backend that leads when it comes back gets its reason for "
                  "losing on a SECOND line, when a later one beats it - so 'a log line per backend' is read as: "
                  "the lines of a backend say the four things (the first verification read its last line only).", ""]
        lines += table(["Scenario", "Backend", "Lines", "Started", "open a -> b", "vias", "seconds of its share",
                        "Why (as in `tried`)", "That reason is in the log", "Its last line in the log"], logs) + [""]
        sample = by_tag.get("S1") or probed["scenarios"][0]
        lines += ["The log of S1 as written:", "", "```"] + [line[:220] for line in sample["log_lines"]] + ["```", ""]
    else:
        lines += ["Not measured.", ""]
    # ---- the real routers
    lines += ["## 4. The two boards of the accept text with the real routers (accept point 7; points 2 to 5 on them)", ""]
    if reals and reals.get("calls"):
        for call in reals["calls"]:
            lines += [f"**{call['row']}** - measured {call['made']}; {call.get('load') or 'load not recorded'}. Limit "
                      f"{call['limit_s']} s, wall clock of the whole call {call['wall_s']} s (within the limit: "
                      f"{'yes' if call['within_limit'] else 'NO'}); input folder untouched ({call['input_files']} files): "
                      f"{'yes' if call['input_untouched'] else 'NO'}; open connections of the input by my count "
                      f"{call['my_open_before']}; winner `{call['backend']}`, expected by my numbers "
                      f"`{call['expected_winner']}`; the board that came back has {call['my_open_of_out']} open by my "
                      f"count and is the winner's adopted board byte for byte: "
                      f"{'yes' if call['out_is_winner_board'] else 'NO'}.", ""]
            rows = []
            for row in call.get("tried") or []:
                mine = (call.get("per_backend") or {}).get(row["backend"], {})
                rows.append([row["backend"], row["time_limit_s"], row["seconds"], row["open_before"], row["open_after"],
                             mine.get("my_open", "-"), row["vias"], mine.get("my_vias", "-"), row["stripped_items"],
                             "yes" if mine.get("has_adoption") else "-", mine.get("my_new_errors_by_type", "-"), row["why"]])
            lines += table(["Backend", "Limit given to run() s", "Seconds", "Open before", "Open after (`tried`)",
                            "Open after, counted here", "Vias (`tried`)", "Vias in its board", "Taken off at the gate",
                            "Result carries the gate's block", "DRC types with more errors than the input (my count)",
                            "Why"], rows) + [""]
            lines += ["Its log:", "", "```"] + [line[:220] for line in call["log_lines"]] + ["```", ""]
    else:
        lines += ["Not measured yet.", ""]
    lines += ["## 5. Which files were measured", ""]
    seen = {}
    for label, data in (("signature.json", sig), ("order.json", ordered), ("probes.json", probed), ("real.json", reals)):
        if data:
            seen[label] = data.get("under_test_sha256") or {}
    lines += table(["Data file"] + list(UNDER_TEST),
                   [[label] + [f"`{hashes.get(name, '')[:8]}`" for name in UNDER_TEST] for label, hashes in seen.items()])
    lines += ["", "As they are when this report is written: "
              + ", ".join(f"`{name}` `{sha256(BACKENDS / name)[:8]}`" for name in UNDER_TEST) + ".", "",
              "## 6. Files", "",
              "- the measurement: `bench/verify/b310_best.py`, the stand-ins: `bench/verify/b310_probes.py`",
              "- its data: `results/verify_data/B-310/` (`signature.json`, `order.json`, `probes.json`, `real.json`, "
              "`counts.json`)", ""]
    EVIDENCE.parent.mkdir(parents=True, exist_ok=True)
    EVIDENCE.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8", newline="\n")
    print(f"written: {EVIDENCE.relative_to(ROOT).as_posix()} ({len(lines)} lines)")
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("signature")
    sub.add_parser("order")
    p = sub.add_parser("probes")
    p.add_argument("--only", default="", help="scenario tags, comma separated (default: all)")
    p = sub.add_parser("real")
    p.add_argument("--rows", default="public_devobordo.route,synth_g4_6layer.route")
    p.add_argument("--limits", default="600,300")
    p.add_argument("--load", default="", help="what else ran on the PC (printed with the numbers)")
    p = sub.add_parser("report")
    p.add_argument("--verdict", default="not decided")
    p.add_argument("--summary", default="")
    p.add_argument("--history", default="")
    args = parser.parse_args(argv)
    if args.command == "signature":
        return signature()
    if args.command == "order":
        return order()
    if args.command == "probes":
        return probes([tag.strip() for tag in args.only.split(",") if tag.strip()] or None)
    if args.command == "real":
        return real([row.strip() for row in args.rows.split(",") if row.strip()],
                    [float(value) for value in args.limits.split(",")], args.load)
    return report(args.verdict, args.summary, args.history)


if __name__ == "__main__":
    sys.exit(main())
