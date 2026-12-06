"""
bench/verify/b302_backends.py - CHECKER-B's own measurement of the external routing backends
(pcbx/route/backends/<name>.py, pcbx/ext/): task B-302, and the numbers "with one backend" of task B-308.

    python bench/verify/b302_backends.py call --backend fastroute --row synth_g4_6layer.route --limit 300 [--task B-308]
        ONE call of the backend's run() on a copy of a bench route input, as INTERFACES 7 describes it, in a process
        of its own; the engine's layer plan; what is measured is listed below
    python bench/verify/b302_backends.py quick [--limit 150]       every backend on public_devobordo.route and
                                                                   stickhub.route (the accept text of B-302)
    python bench/verify/b302_backends.py protected [--limit 120]   CASE-011 through every backend: my own track and via
                                                                   on a net handed to run() as protected (stickhub.route)
    python bench/verify/b302_backends.py limits [--limit 45]       CASE-012: every backend with a time limit its router
                                                                   cannot meet - does run() come back, and what is left?
    python bench/verify/b302_backends.py ext                       pcbx/ext: MANIFEST.json, LICENSES.md, ROUTER_SURVEY.md
    python bench/verify/b302_backends.py report --verdict pass|fail --summary "..."

Nothing of the BUILDER's tests is used and no benchmark number is the proof (INTERFACES 10, rule 3). Per call:

  * the copy of the stage folder is hashed before the plan, after the plan and after run(): a backend works on a
    copy of its own and leaves its input as it was;
  * the wall-clock seconds of the call against the time limit it was given (CASE-012);
  * the result contract of INTERFACES 7 (ok, routed_nets, failed_nets, seconds, notes) and what else comes back;
  * the three boards - input, the router's own result (result["raw"]), the adopted board at out_path - are
    measured by KiCad here: DRC errors per type, the open connections by KiCad's own connectivity, the fill of
    every supply and ground zone (area, pieces), and the new tracks and vias counted from the files;
  * vias of other nets that stand in the fill of a supply PLANE (outline >= 0.80 of the board on a layer the plan
    calls power_regions) in the raw result and in the adopted board, and what the gate said (result["adoption"],
    result["stripped_nets"], result["notes"]).

Data: results/verify_data/<task>/call_<backend>_<row>.json; scratch: tmp/checker-b/verify_b302/.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Dict, List, Optional

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
for folder in (str(ROOT), str(HERE)):
    if folder not in sys.path:
        sys.path.insert(0, folder)

# shapely, pcbx.board, pcbx.checker.drc and pcbx.checker.batch.opens are imported where they are used (`heavy()`):
# while a router runs, the measuring process holds little - the memory limit of the job (D-206) is for the router.

SCRATCH = ROOT / "tmp" / "checker-b" / "verify_b302"
MANIFEST = ROOT / "bench" / "manifest.json"
BACKENDS = ("freerouting", "fastroute", "kicadroutingtools", "trouting")
QUICK_ROWS = ("public_devobordo.route", "stickhub.route")
BOARD_WIDE = 0.80
CONTRACT = {"ok": bool, "routed_nets": list, "failed_nets": list, "seconds": (int, float), "notes": list}
# ONE router thread / one set-up at a time: the quiet rule of the PC (D-203 / D-206 of 2026-12-02 - one heavy job per
# chat). The backends' own defaults are 3 (freerouting max_threads, fastroute threads, trouting jobs): the numbers
# here are those of one thread and say so. The work folders are kept for the raw board.
OPTIONS = {"backend_options": {"freerouting": {"max_threads": 1, "keep_work": True},
                               "fastroute": {"threads": 1, "keep_work": True},
                               "trouting": {"jobs": 1, "keep_work": True},
                               "kicadroutingtools": {"keep_work": True}}}
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

PLAN_CHILD = r"""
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
json.dump(answer, open(sys.argv[2], "w", encoding="utf-8"), indent=1, default=str)
"""

RUN_CHILD = r"""
import hashlib, json, sys, time, traceback
job = json.load(open(sys.argv[1], encoding="utf-8"))
answer = {"result": None, "error": None, "available": None, "files": {}}
started = time.time()
try:
    from pcbx.route import backends
    from pcbx.route.backends import _adopt
    module = backends.load(job["backend"])
    for name, path in (("backend", module.__file__), ("_adopt", _adopt.__file__)):
        answer["files"][name] = hashlib.sha256(open(path, "rb").read()).hexdigest()
    import os
    folder = os.path.dirname(_adopt.__file__)
    answer["files"]["backends"] = {name: hashlib.sha256(open(os.path.join(folder, name), "rb").read()).hexdigest()[:12]
                                   for name in sorted(os.listdir(folder))
                                   if os.path.isfile(os.path.join(folder, name))}
    for name in ("NAME", "LICENSE", "VERSION"):
        answer[name.lower()] = getattr(module, name, None)
    available, why = module.available()
    answer["available"] = [bool(available), str(why)]
    if available and not job.get("only_available"):
        run_started = time.time()
        answer["result"] = module.run(job["board"], job["out"], job.get("nets"), job.get("protected") or [],
                                      job.get("rules"), job.get("layer_plan"), job["time_limit_s"], job["log"])
        answer["run_seconds"] = round(time.time() - run_started, 1)
except Exception:
    answer["error"] = traceback.format_exc(limit=8)
answer["seconds"] = round(time.time() - started, 1)
json.dump(answer, open(job["answer"], "w", encoding="utf-8"), indent=1, default=str)
"""


def now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S%z")


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def folder_hashes(folder: Path) -> Dict[str, str]:
    return {path.relative_to(folder).as_posix(): sha256_of(path) for path in sorted(folder.rglob("*")) if path.is_file()}


def folder_changes(before: Dict[str, str], after: Dict[str, str]) -> Dict[str, List[str]]:
    return {"changed": sorted(name for name in before if name in after and before[name] != after[name]),
            "removed": sorted(name for name in before if name not in after),
            "added": sorted(name for name in after if name not in before)}


def write_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=1, default=str), encoding="utf-8", newline="\n")


def read_json(path: Path, default=None):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def row_of(row_id: str) -> dict:
    rows = read_json(MANIFEST)["rows"]
    found = [row for row in rows if row["id"] == row_id]
    if not found:
        raise SystemExit(f"no benchmark row {row_id}")
    return found[0]


def child(code: str, arguments: List[str], timeout: float) -> dict:
    """A Python process of its own in ES, in a Windows job object of its own (bench/run_benchmark.start_in_job: the
    process is put into the job before it runs, so the real interpreter the venv's launcher starts, the router and
    KiCad's jobs are all in it). At the limit the JOB is ended through its handle - the child and what it started,
    nothing else, and no process is looked up (D-209).
    Every two seconds the RAM the child and everything below it HOLD is read (the runner's own reading of working
    sets, K-216): the largest value is what D-203 / D-206 bound - not the committed memory tools/job.py counted.
    -> {"exit_code" (None when it was ended), "seconds", "ended", "tail", "peak_working_set_mb"}"""
    from bench import run_benchmark as runner
    started = time.time()
    process, job = runner.start_in_job([sys.executable, "-c", code, *arguments], cwd=str(ROOT), stdout=subprocess.PIPE,
                                       stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace",
                                       creationflags=NO_WINDOW)
    created = runner.process_created(process.pid)
    peak, ended, output = 0.0, False, ""
    try:
        while True:
            try:
                output, _ = process.communicate(timeout=2.0)
                break
            except subprocess.TimeoutExpired:
                try:
                    peak = max(peak, runner.tree_memory_mb(process.pid, created=created))
                except Exception:                                # a reading that fails never ends a measurement
                    pass
                if time.time() - started > timeout:
                    runner.end_child(process, job)
                    output, _ = process.communicate()
                    ended = True
                    break
    finally:
        runner.close_job(job)
    return {"exit_code": None if ended else process.returncode, "seconds": round(time.time() - started, 1),
            "ended": ended, "tail": (output or "")[-600:], "peak_working_set_mb": round(peak, 1)}


def supply_zones(filled: Board, roles: Dict[str, str]) -> List[dict]:
    """Every zone with a net on a layer the plan calls power_regions or gnd_plane, as KiCad filled it; on a power
    layer: a PLANE when its outline covers 0.80 of the board outline or more, else a REGION."""
    outline_area = filled.outline.area if filled.outline is not None else 0.0
    found = []
    for zone in filled.zones:
        if not zone.net or zone.is_rule_area:
            continue
        for layer in zone.layers:
            role = roles.get(layer)
            if role not in ("power_regions", "gnd_plane"):
                continue
            fill = zone.fill(layer)
            if fill is None or fill.is_empty:
                continue
            cover = zone.outline.area / outline_area if outline_area else 0.0
            kind = "ground" if role == "gnd_plane" else ("plane" if cover >= BOARD_WIDE else "region")
            found.append({"uuid": zone.uuid, "net": zone.net, "layer": layer, "role": role, "kind": kind,
                          "cover": round(cover, 3), "area": round(fill.area, 3), "pieces": zone.pieces(layer), "fill": fill})
    return found


def measure(board_path: Path, work: Path, roles: Dict[str, str], project_of: Optional[Path] = None) -> dict:
    """What KiCad says about one board: DRC errors per type, open connections by its connectivity, the supply and
    ground zones after its fill; and the tracks and vias counted from the file. `project_of`: the board whose
    project (.kicad_pro, .kicad_dru) the board is judged under - a backend returns a board file alone, and without
    its project KiCad would judge it by its own defaults."""
    from pcbx.board import Board
    from pcbx.checker import drc
    from pcbx.checker.batch import opens
    run = drc.run(board_path, parity=False, refill=True, work_dir=work, context_of=project_of)
    filled_path = Path(run["filled_board"])
    filled = Board.load(filled_path)
    plain = Board.load(board_path)
    return {"errors_by_type": run["errors_by_type"], "errors": sum(run["errors_by_type"].values()),
            "open": opens.kicad_open_count(filled_path, fill=False)["open"],
            "tracks": len(plain.tracks), "vias": len(plain.vias),
            "zones": supply_zones(filled, roles), "_board": plain}


def new_vias(before: Board, after: Board) -> list:
    known = {via.uuid for via in before.vias}
    return [via for via in after.vias if via.uuid not in known]


def in_planes(vias: list, zones: List[dict]) -> Dict[str, int]:
    """New vias of OTHER nets that stand in the fill (as it was before) of each supply plane / region."""
    from shapely.geometry import Point
    counted: Dict[str, int] = {}
    for zone in zones:
        if zone["kind"] not in ("plane", "region"):
            continue
        key = f"{zone['kind']} {zone['net']} on {zone['layer']}"
        counted[key] = sum(1 for via in vias if via.net != zone["net"] and zone["fill"].contains(Point(via.pos)))
    return counted


def zone_changes(before: List[dict], after: List[dict]) -> List[dict]:
    index = {(zone["uuid"], zone["layer"]): zone for zone in after}
    changes = []
    for zone in before:
        other = index.get((zone["uuid"], zone["layer"]))
        entry = {"net": zone["net"], "layer": zone["layer"], "kind": zone["kind"], "cover": zone["cover"],
                 "area_before": zone["area"], "pieces_before": zone["pieces"],
                 "area_after": None if other is None else other["area"],
                 "pieces_after": None if other is None else other["pieces"]}
        if other is None or abs(other["area"] - zone["area"]) > 1e-3 or other["pieces"] != zone["pieces"]:
            changes.append(entry)
    return changes


def protected_stub(board: Path) -> Optional[dict]:
    """CASE-011: one track and one via of my own written into the input copy - 'copper that is there already' - on a
    net with three pads or more, the net then handed to run() as protected. -> {"net", "track", "via"} or None."""
    import b308_gate                                              # the search for a clean place (my own code)
    case = b308_gate.Case.__new__(b308_gate.Case)
    from pcbx.project import Project
    from pcbx.route.exact import Exact
    import random
    case.project = Project.open(board)
    case.board = case.project.board()
    case.rules = case.project.rules()
    case.exact = Exact(case.board, case.rules)
    case.top, case.bottom = case.board.copper_layers[0], case.board.copper_layers[-1]
    case.rng = random.Random(302)
    counts: Dict[str, int] = {}
    for pad in case.board.pads():
        if pad.net:
            counts[pad.net] = counts.get(pad.net, 0) + 1
    zone_nets = {zone.net for zone in case.board.copper_zones}
    for net in sorted((net for net, count in counts.items() if count >= 3 and net not in zone_nets
                       and not net.startswith("unconnected-")), key=lambda net: (-counts[net], net)):
        stub = case.stub(lambda point, radius: True, net=net)
        if stub is not None:
            written = board.parent.parent / "with_stub" / board.name
            b308_gate.shared.board_with(board, written, [stub["track"], stub["via"]])
            shutil.copyfile(written, board)                       # the input copy now holds my track and my via
            shutil.rmtree(written.parent, ignore_errors=True)
            return {"net": net, "pads_of_the_net": counts[net], "track": stub["track"], "via": stub["via"]}
    return None


def same_copper(before: Board, after: Board, net: str, stub: dict) -> dict:
    """What became of the copper of the protected net: my track and my via as they were? any new item of the net?"""
    def one(items, uuid):
        return next((item for item in items if item.uuid == uuid), None)
    track_before, track_after = one(before.tracks, stub["track"]["uuid"]), one(after.tracks, stub["track"]["uuid"])
    via_before, via_after = one(before.vias, stub["via"]["uuid"]), one(after.vias, stub["via"]["uuid"])

    def track_facts(track):
        return None if track is None else [round(value, 4) for value in (*track.start, *track.end, track.width)] + [track.layer, track.net]

    def via_facts(via):
        return None if via is None else [round(via.x, 4), round(via.y, 4), round(via.size, 4), round(via.drill, 4), via.net]
    known = {item.uuid for item in before.tracks} | {item.uuid for item in before.vias}
    return {"track_as_it_was": track_before is not None and track_facts(track_before) == track_facts(track_after),
            "via_as_it_was": via_before is not None and via_facts(via_before) == via_facts(via_after),
            "new_items_of_the_protected_net": sum(1 for item in list(after.tracks) + list(after.vias)
                                                  if item.net == net and item.uuid not in known),
            "new_items_of_other_nets": sum(1 for item in list(after.tracks) + list(after.vias)
                                           if item.net != net and item.uuid not in known)}


def call(backend: str, row_id: str, limit: int, task: str, protect: bool = False, kind: str = "") -> dict:
    """`kind`: '' for an ordinary call, 'limit' for the call with a time limit the router cannot meet (CASE-012 -
    its data file carries the word, so that it stands beside the ordinary call of the same backend and row)."""
    row = row_of(row_id)
    tag = ("_protected" if protect else "") + (f"_{kind}" if kind else "")
    home = SCRATCH / f"{backend}_{row_id}{tag}"
    if home.exists():
        shutil.rmtree(home)
    stage = (ROOT / row["input"]).parent
    in_dir, out_dir = home / "in", home / "out"
    shutil.copytree(stage, in_dir)
    out_dir.mkdir(parents=True)
    board, result_board = in_dir / Path(row["input"]).name, out_dir / Path(row["input"]).name
    record = {"made": now(), "task": task, "backend": backend, "row": row_id, "time_limit_s": limit, "kind": kind,
              "options": dict(OPTIONS["backend_options"].get(backend) or {}),
              "input_sha256": sha256_of(board), "manifest_input_sha256": row.get("input_sha256")}
    stub = protected_stub(board) if protect else None
    if protect:
        record["protected"] = None if stub is None else {"net": stub["net"], "pads_of_the_net": stub["pads_of_the_net"],
                                                         "input_with_my_copper_sha256": sha256_of(board)}
    hashes_start = folder_hashes(in_dir)
    plan_run = child(PLAN_CHILD, [str(board), str(home / "plan.json")], 900)
    plan = read_json(home / "plan.json", {})
    record["plan"] = {"ok": bool(plan.get("ok")), "seconds": plan.get("seconds"), "error": plan.get("error"),
                      "process": plan_run["exit_code"]}
    layer_plan = plan.get("layer_plan")
    roles = {layer["name"]: layer["role"] for layer in (layer_plan or {}).get("layers", [])}
    record["roles"] = roles
    record["supply_nets_of_the_plan"] = (layer_plan or {}).get("supply_nets")
    hashes_planned = folder_hashes(in_dir)
    record["input_after_the_plan"] = folder_changes(hashes_start, hashes_planned)
    job = {"backend": backend, "board": str(board), "out": str(result_board), "nets": None,
           "protected": [stub["net"]] if stub else [], "rules": OPTIONS, "layer_plan": layer_plan, "time_limit_s": limit, "log": str(home / "backend.log"),
           "answer": str(home / "answer.json")}
    write_json(home / "job.json", job)
    print(f"{backend} on {row_id}: run() with a limit of {limit} s ...", flush=True)
    run = child(RUN_CHILD, [str(home / "job.json")], limit + 180)
    answer = read_json(home / "answer.json", {})
    result = answer.get("result") or {}
    record.update({"process": run, "available": answer.get("available"), "license": answer.get("license"),
                   "version": answer.get("version"), "files": answer.get("files"), "error": answer.get("error"),
                   "run_seconds": answer.get("run_seconds"),
                   "over_limit_s": None if answer.get("run_seconds") is None else round(answer["run_seconds"] - limit, 1)})
    record["input_after_run"] = folder_changes(hashes_planned, folder_hashes(in_dir))
    record["contract"] = {key: (key in result and isinstance(result[key], kind)) for key, kind in CONTRACT.items()}
    record["result"] = {"ok": result.get("ok"), "routed_nets": len(result.get("routed_nets") or []),
                        "failed_nets": len(result.get("failed_nets") or []), "seconds": result.get("seconds"),
                        "seconds_check": result.get("seconds_check"), "keys": sorted(result),
                        "seconds_router": result.get("seconds_router"), "timed_out": result.get("timed_out"),
                        "stripped_nets": list(result.get("stripped_nets") or [])[:40],
                        "stripped_nets_count": len(result.get("stripped_nets") or []),
                        "breaks": [str(text)[:260] for text in (result.get("breaks") or [])][:6],
                        "notes": [str(note)[:420] for note in (result.get("notes") or [])][:12],
                        "adoption": {key: value for key, value in (result.get("adoption") or {}).items() if key != "history"},
                        "history": [{"round": entry.get("round"),
                                     "breaks": [str(text)[:230] for text in entry.get("breaks", [])][:4]}
                                    for entry in (result.get("adoption") or {}).get("history", [])][:8]}
    record["out_board_exists"] = result_board.is_file()
    # the three boards as KiCad measures them
    facts: Dict[str, dict] = {}
    try:
        facts["input"] = measure(board, home / "kicad_input", roles)
        keep = ROOT / "results" / "verify_data" / task / "boards" / f"{backend}_{row_id}{tag}"
        if keep.exists():
            shutil.rmtree(keep)
        raw = Path(str(result.get("raw") or ""))
        if result.get("raw") and raw.is_file():
            kept = keep / "raw" / board.name               # the boards themselves stay beside the data
            kept.parent.mkdir(parents=True)
            shutil.copyfile(raw, kept)
            facts["raw"] = measure(kept, home / "kicad_raw", roles, project_of=board)
        if result_board.is_file():
            kept = keep / "adopted" / board.name
            kept.parent.mkdir(parents=True)
            shutil.copyfile(result_board, kept)
            record["project_files_beside_the_adopted_board"] = sorted(
                path.name for path in out_dir.iterdir() if path.is_file() and path.name != board.name)
            facts["adopted"] = measure(kept, home / "kicad_adopted", roles, project_of=board)
        if stub is not None:
            record["protected"]["raw"] = (same_copper(facts["input"]["_board"], facts["raw"]["_board"], stub["net"], stub)
                                          if "raw" in facts else None)
            record["protected"]["adopted"] = (same_copper(facts["input"]["_board"], facts["adopted"]["_board"], stub["net"], stub)
                                              if "adopted" in facts else None)
        before_zones = facts["input"]["zones"]
        for name in ("raw", "adopted"):
            if name not in facts:
                continue
            added = new_vias(facts["input"]["_board"], facts[name]["_board"])
            facts[name]["new_vias"] = len(added)
            facts[name]["new_tracks"] = facts[name]["tracks"] - facts["input"]["tracks"]
            facts[name]["new_vias_of_other_nets_in_a_supply_zone"] = in_planes(added, before_zones)
            facts[name]["zone_changes"] = zone_changes(before_zones, facts[name]["zones"])
        record["kicad"] = {name: {key: value for key, value in entry.items() if key not in ("_board", "zones")}
                           for name, entry in facts.items()}
        record["supply_zones_of_the_input"] = [{key: value for key, value in zone.items() if key not in ("fill", "uuid")}
                                               for zone in before_zones]
    except Exception as error:                            # said, not hidden: the call itself is recorded above
        record["kicad_error"] = f"{type(error).__name__}: {str(error)[:300]}"
    write_json(ROOT / "results" / "verify_data" / task / f"call_{backend}_{row_id}{tag}.json", record)
    shutil.rmtree(home, ignore_errors=True)
    kicad = record.get("kicad", {})
    print(f"  RAM held by the call and everything below it, at most: {run.get('peak_working_set_mb')} MB", flush=True)
    print(f"  available {record['available']}; run() {record['run_seconds']} s of {limit} s; ok {record['result']['ok']}; "
          f"contract {all(record['contract'].values())}; input after run: {record['input_after_run']}", flush=True)
    for name in ("input", "raw", "adopted"):
        if name in kicad:
            entry = kicad[name]
            print(f"  {name:8s} open {entry['open']}  errors {entry['errors']}  tracks {entry['tracks']}  vias {entry['vias']}"
                  + (f"  new vias of other nets in a supply zone: {entry['new_vias_of_other_nets_in_a_supply_zone']}"
                     if "new_vias" in entry else ""), flush=True)
    print(f"  stripped at the gate: {record['result']['stripped_nets_count']} nets; "
          + " | ".join("; ".join(entry["breaks"])[:200] for entry in record["result"]["history"] if entry["breaks"])[:420],
          flush=True)
    for note in record["result"]["notes"][:6]:
        print(f"  note: {note[:260]}", flush=True)
    if protect:
        print(f"  protected: {record.get('protected')}", flush=True)
    return record


def ext() -> int:
    """pcbx/ext as it is on disk: every file of MANIFEST.json with its size and sha256 (hashed here), files that
    are in no list, the four programs of LICENSES.md against the constants of the backend modules, the licence
    texts, and the routers ROUTER_SURVEY.md names as looked at."""
    import re
    folder = ROOT / "pcbx" / "ext"
    manifest = read_json(folder / "MANIFEST.json", {})
    listed = manifest.get("files") or {}
    equal, wrong, missing = 0, [], []
    for name, entry in listed.items():
        path = folder / name
        if not path.is_file():
            missing.append(name)
        elif path.stat().st_size == entry.get("size") and sha256_of(path) == entry.get("sha256"):
            equal += 1
        else:
            wrong.append(name)
    on_disk = sorted(path.relative_to(folder).as_posix() for path in folder.rglob("*")
                     if path.is_file() and "__pycache__" not in path.parts)
    unlisted = [name for name in on_disk if name not in listed]
    licences = (folder / "LICENSES.md").read_text(encoding="utf-8")
    programs = []
    for name in BACKENDS:
        source = (ROOT / "pcbx" / "route" / "backends" / f"{name}.py").read_text(encoding="utf-8")
        constants = {key: (re.search(rf'^{key} = "([^"]*)"', source, flags=re.M) or [None, None])[1]
                     for key in ("NAME", "LICENSE", "VERSION")}
        line = next((text for text in licences.splitlines() if text.startswith(f"| `{name}` |")), "")
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        texts = sorted(path.name for path in (folder / name).glob("*") if path.is_file()
                       and path.name.upper().startswith(("LICENSE", "LICENCE", "COPYING", "NOTICE")))
        body = " ".join((folder / name / text).read_text(encoding="utf-8", errors="replace")[:3000] for text in texts)
        kind = ("GPL-3" if "GNU GENERAL PUBLIC LICENSE" in body and "Version 3" in body else
                "MIT" if "Permission is hereby granted, free of charge" in body else "not recognised")
        programs.append({"backend": name, "module": constants, "row_found": bool(line),
                         "version_in_the_row": bool(constants["VERSION"]) and constants["VERSION"] in (cells[1] if len(cells) > 1 else ""),
                         "licence_in_the_row": cells[2] if len(cells) > 2 else None,
                         "licence_equal_to_the_module": len(cells) > 2 and cells[2] == constants["LICENSE"],
                         "source_url": bool(re.search(r"https://\S+", cells[3] if len(cells) > 3 else "")),
                         "tag_or_commit": bool(re.search(r"`[0-9a-f]{40}`", cells[3] if len(cells) > 3 else "")),
                         "sha256_of_the_download": bool(re.search(r"\b[0-9a-f]{64}\b", cells[5] if len(cells) > 5 else "")),
                         "licence_texts": texts, "licence_text_is": kind,
                         "text_fits_the_licence": kind != "not recognised" and kind in str(constants["LICENSE"])})
    survey = (folder / "ROUTER_SURVEY.md").read_text(encoding="utf-8")
    start = survey.index("## Routers looked at")
    section = survey[start:survey.index("\n## ", start + 5)]
    looked = [[cell.strip() for cell in line.strip().strip("|").split("|")] for line in section.splitlines()
              if line.startswith("|") and not line.startswith("|---")]
    record = {"made": now(), "manifest": {"listed": len(listed), "equal_size_and_sha256": equal, "wrong": wrong,
                                          "missing": missing, "on_disk": len(on_disk), "in_no_list": unlisted},
              "programs": programs,
              "survey": {"columns": looked[0] if looked else [], "routers": len(looked) - 1 if looked else 0,
                         "rows": [[cell[:160] for cell in row] for row in looked[1:]]}}
    write_json(ROOT / "results" / "verify_data" / "B-302" / "ext.json", record)
    print(f"MANIFEST.json: {len(listed)} files listed, {equal} with the stated size and sha256, {len(wrong)} different, "
          f"{len(missing)} missing; {len(on_disk)} files on disk, in no list: {unlisted}")
    for program in programs:
        print(f"  {program['backend']:18s} module {program['module']}  row {program['row_found']}  version in the row "
              f"{program['version_in_the_row']}  licence equal {program['licence_equal_to_the_module']}  url "
              f"{program['source_url']}  commit {program['tag_or_commit']}  download sha256 {program['sha256_of_the_download']}  "
              f"texts {program['licence_texts']} = {program['licence_text_is']}")
    print(f"ROUTER_SURVEY.md 'Routers looked at': {record['survey']['routers']} routers, columns {record['survey']['columns']}")
    return 0


def calls_of(task: str = "B-302") -> List[dict]:
    folder = ROOT / "results" / "verify_data" / task
    return [record for record in (read_json(path, {}) for path in sorted(folder.glob("call_*.json"))) if record]


def clean_result(record: dict) -> Dict[str, object]:
    """Is the adopted board of a call no worse than its input, by KiCad's own measure? (CASE-035: the gate is pcbx's,
    not the router's: no net lost, no new DRC error, no zone in more pieces.)"""
    kicad = record.get("kicad") or {}
    first, kept = kicad.get("input") or {}, kicad.get("adopted")
    if kept is None:
        return {"adopted": False, "open": f"{first.get('open')} (nothing adopted)", "errors_more": {}, "pieces_more": []}
    more = {kind: f"{(first.get('errors_by_type') or {}).get(kind, 0)} -> {count}"
            for kind, count in (kept.get("errors_by_type") or {}).items()
            if count > (first.get("errors_by_type") or {}).get(kind, 0)}
    pieces = [f"{zone['net']} {zone['layer']} {zone['pieces_before']} -> {zone['pieces_after']}"
              for zone in kept.get("zone_changes", []) if (zone.get("pieces_after") or 0) > zone["pieces_before"]]
    return {"adopted": True, "open": f"{first.get('open')} -> {kept.get('open')}", "errors_more": more, "pieces_more": pieces,
            "open_more": (kept.get("open") or 0) > (first.get("open") or 0)}


def report(verdict: str, summary: str) -> int:
    import b308_gate
    table = b308_gate.table
    data = ROOT / "results" / "verify_data" / "B-302"
    calls = calls_of()
    limited = [record for record in calls if record.get("kind") == "limit"]
    plain = [record for record in calls if "protected" not in record and record not in limited]
    guarded = [record for record in calls if "protected" in record]
    files = read_json(data / "ext.json", {})
    locked = read_json(b308_gate.DATA / "locked.json", {})
    rails = read_json(b308_gate.DATA / "rails.json", {})
    evidence = ROOT / "results" / "verify" / "B-302.md"
    contract_ok = [record for record in calls if record.get("contract") and all(record["contract"].values())]
    untouched = [record for record in calls if not any((record.get("input_after_run") or {"x": [1]}).values())]
    in_time = [record for record in calls if record.get("over_limit_s") is not None and record["over_limit_s"] <= 0]
    clean = [clean_result(record) for record in calls]
    worse = [record for record, facts in zip(calls, clean)
             if facts["adopted"] and (facts["errors_more"] or facts["pieces_more"] or facts.get("open_more"))]
    options_text = "; ".join(sorted({f"{record['backend']} {json.dumps(record.get('options') or {}, sort_keys=True)}"
                                     for record in calls}))
    claim = next((task.get("verifying") or {} for task in (read_json(ROOT / "swarm" / "TASKS.json", {}) or {}).get("tasks", [])
                  if task.get("id") == "B-302"), {})
    lines = ["# B-302 - the external routing backends and their adoption gate: verification by CHECKER-B", "",
             f"Written {now()} by `python bench/verify/b302_backends.py report`. Task B-302 (BUILDER-B); verifier CHECKER-B "
             f"(claimed {str(claim.get('since') or '-')[:19]}, before any of the measurements below; "
             "owner's instruction of 2026-12-01 09:58, INTERFACES 10). Accept text: INTERFACES 7; each backend: "
             "available(), run() on a copy, adoption gate (CASE-011, CASE-035); quick test on public_devobordo.route and "
             "stickhub.route with numbers; routers that cannot run here are listed with the reason.", "",
             f"**Verdict: {verdict.upper()}** - {summary}", "",
             "**How it was measured.** With `bench/verify/b302_backends.py` and `bench/verify/b308_gate.py` - nothing of "
             "the BUILDER's tests, and no benchmark number as proof (INTERFACES 10, rule 3; what my benchmark run saw "
             "stands at the end, marked as a second observation). Every call is `backends.load(NAME).run(board, out, "
             "nets=None, protected, rules, layer_plan, time_limit_s, log)` in a process of its own on a copy of a bench "
             "route input, with the engine's layer plan and ONE router thread / one set-up at a time (`backend_options` "
             f"of the calls: {options_text}; the backends' own defaults are 3 - the PC's quiet rule D-203 / D-206 of "
             "2026-12-02 allows one heavy job per chat, so the numbers are those of one thread). Every measuring job "
             "ran through `tools/job.py` with a time and a memory limit (D-207). The copy of the stage folder "
             "is hashed before and after; the seconds of run() are taken inside the process; the input, the router's own "
             "result (`result['raw']`) and the adopted board at `out` are measured by KiCad here, each under the project "
             "of the input (DRC errors per type, open connections by KiCad's connectivity, the fill of every supply and "
             "ground zone).", "",
             "## The accept text, point by point", ""]
    backends_seen = sorted({record["backend"] for record in calls})
    points = [
        ["INTERFACES 7: NAME, LICENSE, available() -> (bool, why), run(...) -> {ok, routed_nets, failed_nets, seconds, notes}",
         f"{len(calls)} calls of run() ({', '.join(backends_seen)})",
         f"{len(contract_ok)} of {len(calls)} results carry the five keys with their types; every result also carries "
         "`adoption` (the gate's record) where copper came to the gate: "
         + str(sum(1 for record in calls if (record.get('result') or {}).get('adoption'))) + f" of {len(calls)}; without one: "
         + ("; ".join(f"{record['backend']} on {record['row']} at {record['time_limit_s']} s "
                      f"({' | '.join((record.get('result') or {}).get('notes') or [])[:110]})" for record in calls
                      if not (record.get('result') or {}).get('adoption')) or "none")],
        ["each backend: available()", "asked in the process of every call",
         "; ".join(sorted({f"{record['backend']}: {record.get('available')}" for record in calls}))[:700]],
        ["run() on a copy", "sha256 of every file of the copied stage folder before and after run()",
         f"{len(untouched)} of {len(calls)} calls left the folder exactly as it was"
         + ("" if len(untouched) == len(calls) else ": " + "; ".join(
             f"{record['backend']} {record['row']} {record.get('input_after_run')}" for record in calls
             if record not in untouched)[:500])],
        ["the time limit of the call (CASE-012)", "seconds of run() inside the process against `time_limit_s`",
         f"{len(in_time)} of {len(calls)} calls came back inside their limit; the closest "
         + str(round(-max([record.get("over_limit_s") if record.get("over_limit_s") is not None else -9e9
                           for record in calls], default=0), 1)) + " s before it"],
        ["adoption gate, CASE-011 (locked / protected copper comes back as it was)",
         f"`protected`: my own track and via on a net handed over as protected, {len(guarded)} calls; `b308_gate.py locked`: "
         f"{len(locked.get('rows', []))} candidates put to the gate",
         "; ".join(f"{record['backend']}: track as it was {((record.get('protected') or {}).get('adopted') or {}).get('track_as_it_was')}, "
                   f"via {((record.get('protected') or {}).get('adopted') or {}).get('via_as_it_was')}, new items of the net "
                   f"{((record.get('protected') or {}).get('adopted') or {}).get('new_items_of_the_protected_net')}"
                   for record in guarded) + ". Gate candidates as expected: "
         + f"{sum(1 for row in locked.get('rows', []) if b308_gate.as_expected(row) == 'yes')} of {len(locked.get('rows', []))}"],
        ["adoption gate, CASE-035 (the verdict is pcbx's: no net lost, no new DRC error, every rail one piece)",
         f"KiCad on input and adopted board of every call; `b308_gate.py rails`: "
         f"{sum(len(entry['rows']) for entry in rails.get('boards', []))} candidates put to the gate",
         f"adopted boards worse than their input by KiCad's measure (more open connections, a new error type count, "
         f"a zone in more pieces): {len(worse)} of {sum(1 for facts in clean if facts['adopted'])}. Gate candidates as "
         f"expected: {sum(1 for entry in rails.get('boards', []) for row in entry['rows'] if b308_gate.as_expected(row) == 'yes')} "
         f"of {sum(len(entry['rows']) for entry in rails.get('boards', []))}"],
        ["quick test on public_devobordo.route and stickhub.route with numbers", "`quick`", "the table below"],
        ["routers that cannot run here are listed with the reason", "`ext`: ROUTER_SURVEY.md, section 'Routers looked at'",
         f"{(files.get('survey') or {}).get('routers')} routers in the list, each with what it is, whether it runs here "
         "and whether it is kept (below)"],
        ["licences (INTERFACES 7: pcbx/ext/LICENSES.md lists name, version, licence, source, SHA-256 of the download)",
         "`ext`", f"MANIFEST.json: {(files.get('manifest') or {}).get('equal_size_and_sha256')} of "
         f"{(files.get('manifest') or {}).get('listed')} listed files with the stated size and sha256 (hashed here); "
         f"the four programs: see below"],
    ]
    lines += table(["Accept point", "Measured by", "Result"], points) + [""]
    lines += ["## The calls", ""]
    lines += table(["Backend", "Row", "Limit s", "run() s", "RAM held, MB", "ok", "Input: open / errors",
                    "Raw: open / errors / new vias",
                    "Adopted: open / errors / new vias", "Taken off at the gate", "Input folder after run()", "`_common.py`"],
                   [[record["backend"], record["row"] + (" (protected: " + str((record.get("protected") or {}).get("net")) + ")"
                                                         if "protected" in record else "")
                     + (" (a limit it cannot meet)" if record in limited else ""),
                     record["time_limit_s"], record.get("run_seconds"),
                     (record.get("process") or {}).get("peak_working_set_mb", "not read"),
                     (record.get("result") or {}).get("ok"),
                     f"{((record.get('kicad') or {}).get('input') or {}).get('open')} / {((record.get('kicad') or {}).get('input') or {}).get('errors')}",
                     "-" if "raw" not in (record.get("kicad") or {}) else
                     f"{record['kicad']['raw']['open']} / {record['kicad']['raw']['errors']} / {record['kicad']['raw'].get('new_vias')}",
                     "nothing adopted" if "adopted" not in (record.get("kicad") or {}) else
                     f"{record['kicad']['adopted']['open']} / {record['kicad']['adopted']['errors']} / {record['kicad']['adopted'].get('new_vias')}",
                     f"{(record.get('result') or {}).get('stripped_nets_count')} nets"
                     + ("; " + " / ".join("; ".join(entry["breaks"])[:120] for entry in (record.get("result") or {}).get("history", [])
                                          if entry["breaks"])[:260] if (record.get("result") or {}).get("history") else ""),
                     "unchanged" if record in untouched else str(record.get("input_after_run"))[:160],
                     str(((record.get("files") or {}).get("backends") or {}).get("_common.py"))] for record in calls]) + [""]
    lines += ["RAM held: the largest sum of the working sets of the call's process and everything below it, read every "
              "2 s (the runner's own reading, K-216); 'not read' in the calls made before the reading was added (09:52). "
              "The measuring script itself (about 60 MB while a router runs) is not in the number.", ""]
    if limited:
        lines += ["## A limit the router cannot meet (CASE-012)", "",
                  "The same call with a time limit far below what the router needs for the board: does run() come back "
                  "inside its limit, with what, and is the input left alone?", ""]
        lines += table(["Backend", "Row", "Limit s", "run() s", "Over the limit s", "ok", "The router was ended at its limit",
                        "Seconds of the router", "A board came back", "Adopted: open / errors", "Notes"],
                       [[record["backend"], record["row"], record["time_limit_s"], record.get("run_seconds"),
                         record.get("over_limit_s"), (record.get("result") or {}).get("ok"),
                         (record.get("result") or {}).get("timed_out"), (record.get("result") or {}).get("seconds_router"),
                         record.get("out_board_exists"),
                         "nothing adopted" if "adopted" not in (record.get("kicad") or {}) else
                         f"{record['kicad']['adopted']['open']} / {record['kicad']['adopted']['errors']}",
                         " | ".join((record.get("result") or {}).get("notes") or [])[:260]] for record in limited]) + [""]
        ended_notes = [f"{record['backend']} on {record['row']}, limit {record['time_limit_s']} s"
                       f"{' (protected)' if 'protected' in record else ''}: '{note[:150]}' "
                       f"(`_common.py` {((record.get('files') or {}).get('backends') or {}).get('_common.py')})"
                       for record in calls for note in ((record.get("result") or {}).get("notes") or [])
                       if "was ended" in note]
        lines += ["All four come back inside 45 s with the input folder untouched. Two give their router about ten "
                  "seconds, which it keeps by itself, and adopt what the gate lets through; two do not start the router "
                  "and say so. In none of the four did `_common.run_program` have to END a router. That path - a router "
                  "ended at its share of the time through the Windows job it was put into at its start, BUILDER-B's "
                  "change of 09:53 - is seen in these calls of the tables above:", ""]
        lines += [f"- {text}" for text in ended_notes] or ["- none"]
        lines += [""]
    if guarded:
        lines += ["## CASE-011 through every backend", "",
                  "One track and one via of mine are written into the input copy on a net with three pads or more; the net "
                  "is handed to run() as `protected`. Afterwards, counted from the board files:", ""]
        lines += table(["Backend", "Row", "Protected net (pads)", "In the router's own result", "In the adopted board"],
                       [[record["backend"], record["row"],
                         f"{(record.get('protected') or {}).get('net')} ({(record.get('protected') or {}).get('pads_of_the_net')})",
                         str((record.get("protected") or {}).get("raw")), str((record.get("protected") or {}).get("adopted"))]
                        for record in guarded]) + [""]
    for title, entries in (("CASE-011 at the gate (`b308_gate.py locked`)", [locked] if locked else []),
                           ("CASE-035 at the gate (`b308_gate.py rails`)", rails.get("boards", []))):
        rows = [row for entry in entries for row in entry.get("rows", [])]
        if rows:
            lines += [f"## {title}", "",
                      f"`_adopt.py` at the measurement: `{str((locked if 'locked' in title else rails).get('adopt_sha256'))[:16]}`.", ""]
            lines += table(["Candidate", "Expected", "The gate", "As expected", "KiCad on the two boards"],
                           [[row.get("title", ""), row.get("expect", "-"), b308_gate.gate_cell(row), b308_gate.as_expected(row),
                             b308_gate.kicad_cell(row)] for row in rows]) + [""]
    programs = files.get("programs") or []
    lines += ["## pcbx/ext", "",
              f"MANIFEST.json lists {(files.get('manifest') or {}).get('listed')} files: "
              f"{(files.get('manifest') or {}).get('equal_size_and_sha256')} have the stated size and sha256, "
              f"{len((files.get('manifest') or {}).get('wrong') or [])} differ, {len((files.get('manifest') or {}).get('missing') or [])} "
              f"are missing; on disk and in no list: {', '.join((files.get('manifest') or {}).get('in_no_list') or []) or 'none'}.", ""]
    lines += table(["Backend", "NAME / LICENSE / VERSION of the module", "Row in LICENSES.md", "Version in the row",
                    "Licence equal to the module's", "Source URL", "Tag / commit", "SHA-256 of the download",
                    "Licence text in the folder", "The text is"],
                   [[program["backend"], " / ".join(str(program["module"].get(key)) for key in ("NAME", "LICENSE", "VERSION")),
                     program["row_found"], program["version_in_the_row"], program["licence_equal_to_the_module"],
                     program["source_url"], program["tag_or_commit"], program["sha256_of_the_download"],
                     ", ".join(program["licence_texts"]), program["licence_text_is"]] for program in programs]) + [""]
    survey = files.get("survey") or {}
    if survey.get("rows"):
        lines += ["ROUTER_SURVEY.md, 'Routers looked at' (as written by the BUILDER; cells cut to 160 characters):", ""]
        lines += table(survey["columns"], survey["rows"]) + [""]
    seen = []
    for name in BACKENDS:
        rows = [read_json(path, {}) for path in sorted((ROOT / "results" / "runs" / "external_k300_v2" / name).glob("*/row.json"))]
        if rows:
            seen.append([name, len(rows), sum(1 for row in rows if row.get("input_changed")),
                         sum(1 for row in rows if row.get("over_budget")), sum(1 for row in rows if row.get("ended_at_limit")),
                         sum(1 for row in rows if row.get("board"))])
    if seen:
        lines += ["## Second observation - not the proof", "",
                  "My benchmark run `external_k300_v2` (task K-300, 2026-12-01 08:30 to 10:50, a snapshot of 08:30, the PC "
                  "loaded) called the same four backends on all 21 route rows. Counted from its row.json files:", ""]
        lines += table(["Backend", "Calls", "Input folder changed", "Longer than the budget", "Ended by the harness (budget + 60 s)",
                        "Came back with a board"], seen) + [""]
        pairs = []
        for name in BACKENDS:
            for row_id in QUICK_ROWS:
                row = read_json(ROOT / "results" / "runs" / "external_k300_v2" / name / row_id / "row.json", {})
                if row:
                    pairs.append([name, row_id, row.get("budget_s"), row.get("seconds"), row.get("adopted")])
        if pairs:
            lines += ["The two rows of the quick test in that run (budget 600 s, three router threads / set-ups, the "
                      "backends' defaults):", ""]
            lines += table(["Backend", "Row", "Budget s", "Seconds", "What was adopted"], pairs) + [""]
    hashes = sorted({f"{record['backend']}.py {str((record.get('files') or {}).get('backend'))[:12]}" for record in calls}
                    | {f"_adopt.py {str((record.get('files') or {}).get('_adopt'))[:12]}" for record in calls})
    folders = [record.get("files", {}).get("backends") or {} for record in calls]
    names = sorted({name for folder in folders for name in folder})
    moved = [name for name in names if len({folder.get(name) for folder in folders}) > 1]
    lines += ["## Which files were measured", "", "sha256 of the modules each call imported: " + "; ".join(hashes) + ".", "",
              f"Every file of `pcbx/route/backends/` as the {len(calls)} calls found it (sha256, first 12) - "
              + ("the same in every call:" if not moved else
                 f"NOT the same in every call ({', '.join(moved)} moved between calls; first / last call shown):"), ""]
    lines += table(["File", "sha256 / 12"] + (["last call"] if moved else []),
                   [[f"`{name}`", folders[0].get(name)] + ([folders[-1].get(name)] if moved else []) for name in names]) + [""]
    by_common = {}
    for record in calls:
        seen_common = ((record.get("files") or {}).get("backends") or {}).get("_common.py")
        by_common.setdefault(seen_common, []).append(record["made"][11:16])
    lines += ["`_common.py` moved twice in the tree while this verification ran (BUILDER-B, on the coordinator's orders "
              "of the day): e5d693bbb148 at 09:34:51 (the id of every router is written down when it starts) and "
              "3fed0c952595 at 09:53:48 (a router is ended at its limit through its job object alone, D-209). "
              "Which calls saw which: "
              + "; ".join(f"`{name}` - {len(times)} calls made {min(times)} to {max(times)}"
                          for name, times in sorted(by_common.items(), key=lambda item: min(item[1]))) + ".", ""]
    devobordo_krt = next((record for record in plain if record["backend"] == "kicadroutingtools"
                          and record["row"] == "public_devobordo.route"), {})
    devobordo_trouting = next((record for record in plain if record["backend"] == "trouting"
                               and record["row"] == "public_devobordo.route"), {})
    krt_job = read_json(ROOT / "tmp" / "checker-b" / "jobs" / "b302_krt_1.json", {}) or {}

    def raw_open(name: str):
        record = next((entry for entry in plain if entry["backend"] == name and entry["row"] == "stickhub.route"), {})
        facts = record.get("kicad") or {}
        return (facts.get("raw") or {}).get("open"), (facts.get("adopted") or {}).get("open")

    lines += ["## Findings that are not breaks", "",
              f"- **trouting writes no board for public_devobordo.route in {devobordo_trouting.get('time_limit_s')} s** "
              f"(one set-up at a time): run() comes back after {devobordo_trouting.get('run_seconds')} s with ok "
              f"{(devobordo_trouting.get('result') or {}).get('ok')} and the note "
              f"'{' | '.join((devobordo_trouting.get('result') or {}).get('notes') or [])[:120]}'; the input stands. "
              "In my benchmark run of 2026-12-01 it also came back without an adopted result at 600 s with three "
              "set-ups (the table above). The accept asks for the quick test with numbers; this is the number.",
              f"- **kicadroutingtools holds more than 1 GB on public_devobordo.route**: "
              f"{(devobordo_krt.get('process') or {}).get('peak_working_set_mb')} MB at most in the call's own tree "
              f"(its job {krt_job.get('peak_mb')} MB with the measuring script and KiCad's jobs; "
              f"{krt_job.get('peak_committed_mb')} MB committed - `tmp/checker-b/jobs/b302_krt_1.json`) - above the 1 GB a chat's "
              "job may hold under D-203 / D-206; the call ran on the coordinator's word D-213. Whoever runs this "
              "backend, or `--backend best`, beside other work needs that room.",
              "- **The gate takes much of the routers' copper off again** (the column 'Taken off at the gate'): on "
              f"stickhub.route freerouting leaves {raw_open('freerouting')[0]} connections open and the adopted board "
              f"{raw_open('freerouting')[1]}, trouting {raw_open('trouting')[0]} and {raw_open('trouting')[1]}. That is "
              "the gate doing what CASE-035 asks (crystals, lost nets, new DRC errors); how much it costs is a number "
              "for the loop, not for this accept.",
              "- The numbers are those of ONE router thread / one set-up at a time and of a loaded PC; the backends' "
              "defaults are three.", "",
              "## What was not measured", "",
              "- The backends at their defaults (three threads / set-ups) and on the other 19 route rows: my benchmark "
              "runs K-300 / K-301 hold those (`results/router_benchmark_external_k301.md`), on earlier states of the files.",
              "- `available()` answering False (a program taken away) - not provoked.",
              "- The gate beyond CASE-011 and CASE-035: supply planes and regions, necks, thermals are the tasks B-308, "
              "B-312 and B-314 with verifications of their own.",
              "- `pcbx route --backend NAME` as a command (B-305, B-310).",
              "- The end of a router by `run_program` for freerouting, fastroute and trouting: these three ended by "
              "themselves in every call here; the path is seen for kicadroutingtools (above) and in BUILDER-B's tests "
              "`test_backend_programs.AtItsLimit`, which I did not run.", "",
              "## Files", "", "- the measurements: `bench/verify/b302_backends.py` (call | quick | protected | limits | ext | "
              "report), `bench/verify/b308_gate.py` (locked | rails)",
              "- their data: `results/verify_data/B-302/` (call_<backend>_<row>[_protected|_limit].json, ext.json, the "
              "boards under boards/), `results/verify_data/B-308/locked.json`, `rails.json`",
              "- to repeat, each as one job: `python bench\\verify\\b302_backends.py ext`, `quick --limit 150`, `protected "
              "--limit 120`, `limits --limit 45`, `python bench\\verify\\b308_gate.py locked`, `rails`, then `report`", ""]
    evidence.parent.mkdir(parents=True, exist_ok=True)
    evidence.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8", newline="\n")
    print(f"written: {evidence.relative_to(ROOT).as_posix()} ({len(lines)} lines); {len(calls)} calls, contract "
          f"{len(contract_ok)}, input untouched {len(untouched)}, in time {len(in_time)}, adopted worse than input {len(worse)}")
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("call")
    p.add_argument("--backend", required=True, choices=BACKENDS)
    p.add_argument("--row", required=True)
    p.add_argument("--limit", type=int, default=300)
    p.add_argument("--task", default="B-302")
    p.add_argument("--protect", action="store_true", help="CASE-011: my own track and via on a net handed over as protected")
    p = sub.add_parser("quick")
    p.add_argument("--limit", type=int, default=150)
    p.add_argument("--backends", default=",".join(BACKENDS))
    p = sub.add_parser("protected")
    p.add_argument("--limit", type=int, default=120)
    p.add_argument("--row", default="stickhub.route")
    p.add_argument("--backends", default=",".join(BACKENDS))
    p = sub.add_parser("limits")
    p.add_argument("--limit", type=int, default=45)
    p.add_argument("--row", default="stickhub.route")
    p.add_argument("--backends", default=",".join(BACKENDS))
    sub.add_parser("ext")
    p = sub.add_parser("report")
    p.add_argument("--verdict", default="not decided")
    p.add_argument("--summary", default="")
    args = parser.parse_args(argv)
    if args.command == "report":
        return report(args.verdict, args.summary)
    if args.command == "call":
        call(args.backend, args.row, args.limit, args.task, protect=args.protect)
        return 0
    if args.command == "quick":
        for backend in args.backends.split(","):
            for row_id in QUICK_ROWS:
                call(backend, row_id, args.limit, "B-302")
        return 0
    if args.command == "protected":
        for backend in args.backends.split(","):
            call(backend, args.row, args.limit, "B-302", protect=True)
        return 0
    if args.command == "limits":
        for backend in args.backends.split(","):
            call(backend, args.row, args.limit, "B-302", kind="limit")
        return 0
    if args.command == "ext":
        return ext()
    return 2


if __name__ == "__main__":
    sys.exit(main())
