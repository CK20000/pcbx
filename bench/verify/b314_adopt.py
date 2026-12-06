"""
bench/verify/b314_adopt.py - verification of B-314 (BUILDER-B: the adoption gate's finer blame - for a cut ground
pour and a starved thermal only the copper between the cut-off piece and the rest is taken off; new copper of other
nets under a crystal is taken off before the KiCad run, HR-SI-06; and the proof that a backend inside `pcbx route`
gets the run's rules.json) by CHECKER-B.

My own measurement; nothing of the BUILDER's drivers, tests or fixtures is used. The 'before' is my own too: the run
results/runs/external_k300_owner, in which my harness (bench/external_routers.py regate) put the raw boards of my
run external_k300_v2 through the gate of B-312 (2026-12-01 22:12 - 22:42). The 'after' asks the gate that is in the
tree now about the SAME raw boards with the SAME call (nets=None, protected=[], the engine's layer plan of the input,
600 s for the gate).

    python bench/verify/b314_adopt.py adopt ROW BACKEND [--limit 600] [--nocrystal]
            one raw board through `pcbx.route.backends._adopt.adopt_raw`: what the call returns; the input, its
            copy and the raw board unchanged; then, on the adopted board: the new tracks and vias counted from the
            files; `pcbx.gate.judge` (the judge, pcbx.checker.gate, asked as point (10) of the B-312 report asked it:
            classes, currents, the owner's manufacturing profile, the new items by uuid) - open connections before /
            after by KiCad's DRC, error types with more errors, breaks by rule, new open nets; KiCad's own count of
            the open connections on the judge's fill; and MY count of new copper of another net under a crystal
            (the crystals and ground nets of the judge inputs results/judge/<board>/classes.json; a track by its
            centre line, a via by its land, the courtyard grown by 0.2 mm, every layer).
            --nocrystal: the same call with rules that name no crystal - what the crystal check costs in open
            connections (accept point 3).
    python bench/verify/b314_adopt.py before
            my crystal count on the twelve boards the gate of B-312 adopted (results/runs/external_k300_owner/
            <backend>/<row>/out/) and on the twelve raw boards - no KiCad run.
    python bench/verify/b314_adopt.py dsn BOARD [--limit 600]
            the FIRST sentence of the accept text: `python -m pcbx route <tier 1 route input> --backend freerouting`
            with PCBX_KEEP_BACKEND_WORK=1 on a copy; the DSN the router got, class by class against the run's own
            rules.json (the width of every net) and its layer_plan.json (the layers a net may use).
    python bench/verify/b314_adopt.py table
            the twelve boards, before / after, from the data files.

Data: results/verify_data/B-314/*.json; scratch: tmp/checker-b/verify_b314/. One process per command; KiCad runs in
`adopt` and `dsn`.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Dict, List, Optional

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
for folder in (str(ROOT), str(HERE), str(ROOT / "bench")):
    if folder not in sys.path:
        sys.path.insert(0, folder)

DATA = ROOT / "results" / "verify_data" / "B-314"
SCRATCH = ROOT / "tmp" / "checker-b" / "verify_b314"
RAW_RUN = ROOT / "results" / "runs" / "external_k300_v2"          # my run: the boards as the routers returned them
BEFORE_RUN = ROOT / "results" / "runs" / "external_k300_owner"    # my run: the same raw boards through the gate of B-312
JUDGE_INPUTS = ROOT / "results" / "judge"
BACKENDS = ROOT / "pcbx" / "route" / "backends"
UNDER_TEST = ("pcbx/route/backends/_adopt.py", "pcbx/route/backends/_thermals.py", "pcbx/route/backends/_necks.py",
              "pcbx/route/backends/_common.py", "pcbx/tests/test_backend_adopt.py", "pcbx/gate.py",
              "pcbx/checker/gate.py")
TWELVE = (("h743_fc.route", "freerouting"), ("public_motormonster.route", "freerouting"),
          ("video_4layer.route", "fastroute"), ("automation.route", "freerouting"), ("automation.route", "fastroute"),
          ("automation.route", "kicadroutingtools"), ("foc_g431.route", "freerouting"),
          ("foc_g431.route", "kicadroutingtools"), ("royalblue54l_feather.route", "freerouting"),
          ("synth_g4_6layer.route", "fastroute"), ("multichannel_mixer.route", "freerouting"),
          ("pic_programmer.route", "freerouting"))
WATCHED = ("HR-OUT-02", "HR-OUT-03", "HR-SI-08", "HR-MFG-01", "HR-MFG-02", "HR-MFG-03")     # accept point (4)
CRYSTAL_GROWTH_MM = 0.2                                # knowledge/hard_rules.yaml HR-SI-06 (the judge's measure)


def now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S%z")


def sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def write_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(data, indent=1, ensure_ascii=False, default=str), encoding="utf-8")
    temporary.replace(path)


def read_json(path: Path, default=None):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def under_test() -> Dict[str, str]:
    return {name: sha256(ROOT / name)[:12] for name in UNDER_TEST if (ROOT / name).is_file()}


def load() -> dict:
    """What ran on the PC beside this measurement (D-240: the load is written beside a number): the jobs of the
    chats as swarm/JOBS.json lists them - how many, and the sum of their memory bounds. Read only."""
    listed = (read_json(ROOT / "swarm" / "JOBS.json") or {}).get("jobs") or []
    listed = list(listed.values()) if isinstance(listed, dict) else listed
    return {"time": now(), "jobs_running": len(listed),
            "sum_max_mb": round(sum(float(entry.get("max_mb") or 0.0) for entry in listed)),
            "jobs": sorted(f"{entry.get('owner')} {entry.get('task')}" for entry in listed)}


def manifest_row(row_id: str) -> dict:
    rows = json.loads((ROOT / "bench" / "manifest.json").read_text(encoding="utf-8"))["rows"]
    return next(row for row in rows if row["id"] == row_id)


def folder_hashes(folder: Path) -> Dict[str, str]:
    return {path.relative_to(folder).as_posix(): sha256(path) for path in sorted(folder.rglob("*")) if path.is_file()}


def copper_ids(board_path: Path) -> Dict[str, set]:
    from pcbx.board import Board
    board = Board.load(Path(board_path))
    return {"tracks": {track.uuid for track in board.tracks}, "vias": {via.uuid for via in board.vias}}


# --------------------------------------------------------------------------------------------- my crystal count
def under_crystals(board_path: Path, input_path: Path, board_name: str) -> dict:
    """New copper of another net under a crystal, counted my way on a board file - no KiCad run.

    The crystals and the ground nets are those of the JUDGE INPUTS (results/judge/<board>/classes.json), not the
    gate's own (pcbx.classify). Allowed under a crystal: its own nets, the ground nets, copper without a net. New =
    a track or via whose uuid the row's input does not have. A track counts when its centre line runs inside the
    crystal's courtyard grown by 0.2 mm, a via when its land reaches into it - on every copper layer."""
    from shapely.geometry import LineString, Point
    from pcbx.board import Board
    classes = read_json(JUDGE_INPUTS / board_name / "classes.json") or {}
    listed = classes.get("crystals") or []
    ground = set(classes.get("ground_nets") or ())
    board = Board.load(Path(board_path))
    had = copper_ids(input_path)
    found = {"crystals_listed": [entry.get("ref") for entry in listed], "crystals_measured": [], "tracks": 0, "vias": 0,
             "per_crystal": {}, "items": []}
    for entry in listed:
        try:
            footprint = board.fp(entry.get("ref"))
            area = None if footprint.dnp else footprint.courtyard()
        except Exception:                                   # a crystal of the classes the board does not hold
            area = None
        if area is None or area.is_empty:
            continue
        area = area.buffer(CRYSTAL_GROWTH_MM)
        allowed = set(entry.get("nets") or ()) | ground | {""}
        found["crystals_measured"].append(entry.get("ref"))
        tracks = [track for track in board.tracks if track.uuid not in had["tracks"] and (track.net or "") not in allowed
                  and LineString(track.points).intersection(area).length > 1e-6]
        vias = [via for via in board.vias if via.uuid not in had["vias"] and (via.net or "") not in allowed
                and Point(via.x, via.y).buffer(via.size / 2.0).intersects(area)]
        found["tracks"] += len(tracks)
        found["vias"] += len(vias)
        if tracks or vias:
            found["per_crystal"][entry.get("ref")] = {"tracks": len(tracks), "vias": len(vias),
                                                      "nets": sorted({item.net for item in tracks + vias})[:8],
                                                      "layers": sorted({track.layer for track in tracks})}
            found["items"] += [item.uuid for item in tracks + vias][:40]
    found["findings"] = found["tracks"] + found["vias"]
    return found


# --------------------------------------------------------------------------------------------- one raw board
def stored_before(row_id: str, backend: str) -> dict:
    """What my run external_k300_owner has for the same raw board under the gate of B-312."""
    folder = BEFORE_RUN / backend / row_id
    record = read_json(folder / "row.json") or {}
    result = record.get("result") or {}
    adoption = result.get("adoption") if isinstance(result.get("adoption"), dict) else {}
    score = read_json(folder / "score.json") or {}
    return {"run": BEFORE_RUN.name, "found": bool(record), "ok": result.get("ok"), "opens": adoption.get("opens"),
            "rounds": adoption.get("rounds"), "stripped_items": adoption.get("stripped_items"),
            "stripped_nets": len(result.get("stripped_nets") or []) if isinstance(result.get("stripped_nets"), list)
            else result.get("stripped_nets"),
            "new_tracks": result.get("new_tracks"), "new_vias": result.get("new_vias"),
            "gate_budget_s": record.get("gate_budget_s"), "seconds_gate": record.get("seconds_gate"),
            "raw_sha256": record.get("raw_sha256"), "unconnected_scored": score.get("unconnected"),
            "drc_errors_scored": score.get("drc_errors"), "adopted": record.get("adopted"),
            "first_breaks": [str(text)[:240] for text in (adoption.get("first_breaks") or [])][:3]}


def adopt(row_id: str, backend: str, limit: float, nocrystal: bool) -> int:
    import b306_exact as shared
    from pcbx import classify, gate as engine_gate, layerplan
    from pcbx.checker.batch import opens
    from pcbx.project import Project
    from pcbx.route.backends import _adopt
    from pcbx.rules import currents as currents_module
    row = manifest_row(row_id)
    source = ROOT / row["input"]
    raw_kept = RAW_RUN / backend / row_id / "raw" / source.name
    tag = f"{row_id}.{backend}" + (".nocrystal" if nocrystal else "")
    work = SCRATCH / tag
    shutil.rmtree(work, ignore_errors=True)
    board = work / "in" / source.name
    shared.board_with(source, board, [])                      # the input and its project files, an untouched copy
    raw = work / "raw" / source.name
    raw.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(raw_kept, raw)
    out_path = work / "out" / source.name
    out_path.parent.mkdir(parents=True, exist_ok=True)
    frozen_before, copy_before = folder_hashes(source.parent), folder_hashes(work / "in")
    call_rules = {"crystals": [], "ground_nets": []} if nocrystal else {}
    out = {"row": row_id, "backend": backend, "variant": "nocrystal" if nocrystal else "", "made": now(),
           "under_test_sha256": under_test(), "gate_limit_s": limit, "rules_of_the_call": call_rules,
           "raw_board": raw_kept.relative_to(ROOT).as_posix(), "raw_sha256": sha256(raw_kept),
           "input_is_the_frozen_input": sha256(board) == row.get("input_sha256"),
           "before": stored_before(row_id, backend), "load_at_start": load()}
    out["raw_is_the_board_of_the_before"] = out["before"].get("raw_sha256") == out["raw_sha256"]
    project = Project.open(board)
    classes = classify.classify_nets(project)
    plan = layerplan.plan(project, classes)
    started = time.time()
    error = None
    try:
        result = _adopt.adopt_raw(board, raw, out_path, nets=None, protected=[], rules=call_rules, layer_plan=plan,
                                  time_limit_s=limit, log_path=str(work / "gate.log"), name=backend)
    except Exception as problem:                               # the gate itself failing is a finding
        result, error = {}, f"{type(problem).__name__}: {str(problem)[:400]}"
    out["seconds_adopt_raw"] = round(time.time() - started, 1)
    out["error"] = error
    out["load_after_the_gate"] = load()
    adoption = result.get("adoption") if isinstance(result.get("adoption"), dict) else {}
    out["gate"] = {"ok": result.get("ok"), "opens": adoption.get("opens"), "rounds": adoption.get("rounds"),
                   "stripped_items": adoption.get("stripped_items"),
                   "stripped_nets": len(result.get("stripped_nets") or []),
                   "new_tracks": len((result.get("new_items") or {}).get("tracks") or []),
                   "new_vias": len((result.get("new_items") or {}).get("vias") or []),
                   "timed_out": result.get("timed_out"), "seconds_check": result.get("seconds_check"),
                   "first_breaks": [str(text)[:400] for text in (adoption.get("first_breaks") or [])][:6],
                   "breaks": [str(text)[:400] for text in (result.get("breaks") or [])][:8],
                   "notes": [str(note)[:700] for note in (result.get("notes") or [])][:14],
                   "adoption_keys": sorted(adoption)}
    try:
        out["gate_log_tail"] = (work / "gate.log").read_text(encoding="utf-8", errors="replace").splitlines()[-40:]
    except OSError:
        out["gate_log_tail"] = []
    out["unchanged"] = {"frozen_input_folder": folder_hashes(source.parent) == frozen_before,
                        "copy_of_the_input": folder_hashes(work / "in") == copy_before,
                        "raw_board": sha256(raw) == out["raw_sha256"] and sha256(raw_kept) == out["raw_sha256"]}
    out["adopted_board_written"] = out_path.is_file()
    name = f"adopt_{row_id}_{backend}" + ("_nocrystal" if nocrystal else "")
    if not out_path.is_file():
        write_json(DATA / f"{name}.json", out)
        print(f"{tag}: NO ADOPTED BOARD; gate ok {result.get('ok')}; {out['seconds_adopt_raw']} s; "
              f"{'; '.join(out['gate']['notes'])[:300]}" + (f"; ERROR {error}" if error else ""), flush=True)
        return 0
    out["adopted_sha256"] = sha256(out_path)
    # ---- the adopted board, from the files
    before_ids, raw_ids, after_ids = copper_ids(board), copper_ids(raw), copper_ids(out_path)
    new_items = {"tracks": sorted(after_ids["tracks"] - before_ids["tracks"]),
                 "vias": sorted(after_ids["vias"] - before_ids["vias"]), "zones": []}
    out["mine"] = {"raw_new_tracks": len(raw_ids["tracks"] - before_ids["tracks"]),
                   "raw_new_vias": len(raw_ids["vias"] - before_ids["vias"]),
                   "adopted_new_tracks": len(new_items["tracks"]), "adopted_new_vias": len(new_items["vias"]),
                   "copper_of_the_input_gone": len(before_ids["tracks"] - after_ids["tracks"])
                   + len(before_ids["vias"] - after_ids["vias"]),
                   "adopted_copper_not_of_the_raw_board": len((after_ids["tracks"] - before_ids["tracks"]) - raw_ids["tracks"])
                   + len((after_ids["vias"] - before_ids["vias"]) - raw_ids["vias"])}
    out["crystals_mine"] = {"adopted": under_crystals(out_path, board, row["board"]),
                            "raw": under_crystals(raw, board, row["board"])}
    # ---- the judge, asked as point (10) of the B-312 report asked it (tmp/builder-b/judge_adopted.py: the same call)
    owner = classify.user_file(project)[0].get("manufacturing")
    owner = dict(owner) if isinstance(owner, dict) else None
    judged_as = owner or (owner or {}).get("profile") or "jlcpcb"
    currents = currents_module.estimate(project, classes)
    started = time.time()
    judge_error = None
    try:
        verdict = engine_gate.judge(board, out_path, classes=classes, currents=currents, new_items=new_items,
                                    moved_parts=(), profile=judged_as, declared_regions=[], work_dir=work / "judge")
    except Exception as problem:
        verdict, judge_error = {}, f"{type(problem).__name__}: {str(problem)[:400]}"
    by_rule: Dict[str, int] = {}
    for entry in verdict.get("breaks") or []:
        by_rule[str(entry.get("rule"))] = by_rule.get(str(entry.get("rule")), 0) + int(entry.get("findings") or 1)
    said = verdict.get("drc") or {}
    before_drc, after_drc = said.get("before") or {}, said.get("after") or {}
    more = {key: [int((before_drc.get("errors_by_type") or {}).get(key, 0)), int(value)]
            for key, value in (after_drc.get("errors_by_type") or {}).items()
            if int(value) > int((before_drc.get("errors_by_type") or {}).get(key, 0))}
    out["judge"] = {"error": judge_error, "ok": verdict.get("ok"), "by": verdict.get("by"), "kind": verdict.get("kind"),
                    "judged_as": judged_as, "seconds": round(time.time() - started, 1),
                    "breaks_by_rule": by_rule,
                    "watched_rules_broken": sorted(rule for rule in by_rule if rule in WATCHED),
                    "hr_si_06_findings": by_rule.get("HR-SI-06", 0),
                    "new_open_nets": list(verdict.get("new_open_nets") or [])[:20],
                    "new_open_nets_count": len(verdict.get("new_open_nets") or []),
                    "open_connections": [before_drc.get("unconnected"), after_drc.get("unconnected")],
                    "errors": [before_drc.get("errors"), after_drc.get("errors")],
                    "error_types_with_more": more,
                    "inherited": len(verdict.get("inherited") or []),
                    "first_details": {str(entry.get("rule")): str(entry.get("detail"))[:300]
                                      for entry in (verdict.get("breaks") or [])[:10]}}
    filled = verdict.get("after_filled_board")
    if filled and Path(filled).is_file():
        try:
            out["kicad_open_count_adopted"] = opens.kicad_open_count(Path(filled), fill=False).get("open")
        except Exception as problem:
            out["kicad_open_count_adopted"] = f"{type(problem).__name__}: {str(problem)[:160]}"
    shutil.rmtree(work / "judge", ignore_errors=True)
    shutil.rmtree(work / "raw", ignore_errors=True)
    write_json(DATA / f"{name}.json", out)
    gate_opens = adoption.get("opens")
    print(f"{tag}: gate ok {result.get('ok')}, opens {gate_opens}, rounds {adoption.get('rounds')}, "
          f"{adoption.get('stripped_items')} items off, {out['seconds_adopt_raw']} s | before (B-312's gate, my run): "
          f"ok {out['before'].get('ok')}, opens {out['before'].get('opens')} | judge: ok {verdict.get('ok')}, open "
          f"{before_drc.get('unconnected')} -> {after_drc.get('unconnected')}, breaks {by_rule}, new open nets "
          f"{len(verdict.get('new_open_nets') or [])}, KiCad's own count {out.get('kicad_open_count_adopted')} | my crystal "
          f"count: raw {out['crystals_mine']['raw']['findings']}, adopted {out['crystals_mine']['adopted']['findings']}"
          + (f" | ERROR {error}" if error else "") + (f" | JUDGE ERROR {judge_error}" if judge_error else ""), flush=True)
    return 0


# --------------------------------------------------------------------------------------------- the boards of before
def before() -> int:
    """My crystal count on what the gate of B-312 adopted (my run external_k300_owner) and on the raw boards."""
    rows = []
    for row_id, backend in TWELVE:
        row = manifest_row(row_id)
        source = ROOT / row["input"]
        adopted = BEFORE_RUN / backend / row_id / "out" / source.name
        raw = RAW_RUN / backend / row_id / "raw" / source.name
        entry = {"row": row_id, "backend": backend, "before": stored_before(row_id, backend),
                 "adopted_board": adopted.relative_to(ROOT).as_posix() if adopted.is_file() else None}
        entry["raw"] = under_crystals(raw, source, row["board"]) if raw.is_file() else None
        entry["adopted"] = under_crystals(adopted, source, row["board"]) if adopted.is_file() else None
        rows.append(entry)
        print(f"{row_id:28s} {backend:18s} crystals {entry['raw']['crystals_measured'] if entry['raw'] else '-'}: raw "
              f"{entry['raw']['findings'] if entry['raw'] else '-'}, adopted under B-312's gate "
              f"{entry['adopted']['findings'] if entry['adopted'] else '-'} "
              f"{json.dumps(entry['adopted']['per_crystal']) if entry['adopted'] else ''}", flush=True)
    counted = [entry for entry in rows if entry["adopted"]]
    total = sum(entry["adopted"]["findings"] for entry in counted)
    boards_with = sum(1 for entry in counted if entry["adopted"]["findings"])
    print(f"adopted under B-312's gate: {total} findings of mine on {boards_with} of {len(counted)} boards")
    write_json(DATA / "before_crystals.json", {"made": now(), "rows": rows, "findings": total, "boards_with_findings": boards_with})
    return 0


# --------------------------------------------------------------------------------------------- the DSN of a run
def dsn_words(text: str) -> List[str]:
    return re.findall(r'\(|\)|"[^"]*"|[^\s()"]+', text.replace('(string_quote ")', "(string_quote)"))


def dsn_tree(text: str) -> list:
    root: list = []
    stack: List[list] = []
    current = root
    for word in dsn_words(text):
        if word == "(":
            new: list = []
            current.append(new)
            stack.append(current)
            current = new
        elif word == ")":
            current = stack.pop()
        else:
            current.append(word[1:-1] if word.startswith('"') else word)
    return root[0] if root else []


def child(node: list, name: str) -> list:
    return next((part for part in node if isinstance(part, list) and part and part[0] == name), [])


def children(node: list, name: str) -> List[list]:
    return [part for part in node if isinstance(part, list) and part and part[0] == name]


def dsn(board_name: str, limit: float, reuse: bool = False) -> int:
    row = next(entry for entry in json.loads((ROOT / "bench" / "manifest.json").read_text(encoding="utf-8"))["rows"]
               if entry["board"] == board_name and entry["stage"] == "route")
    source = ROOT / row["input"]
    work = SCRATCH / f"dsn_{board_name}"
    out_dir = work / "out"
    board = work / "in" / source.name
    started = time.time()
    if reuse and (out_dir / "rules.json").is_file():
        # a LOOK at a run folder that is there already (no engine run): never the measurement of a verdict
        done = subprocess.CompletedProcess([], 0, "(the run folder of an earlier call was read again)", "")
    else:
        shutil.rmtree(work, ignore_errors=True)
        shutil.copytree(source.parent, work / "in")
        environment = dict(os.environ)
        environment["PCBX_KEEP_BACKEND_WORK"] = "1"
        done = subprocess.run([sys.executable, "-m", "pcbx", "route", str(board), "--backend", "freerouting", "--out",
                               str(out_dir), "--time-limit", str(int(limit))], cwd=str(ROOT), env=environment,
                              capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=limit + 600)
    out = {"board": board_name, "row": row["id"], "tier": row.get("tier"), "made": now(), "under_test_sha256": under_test(),
           "read_again_without_a_run": bool(reuse and done.stdout.startswith("(the run folder")),
           "command": f"python -m pcbx route <copy of {row['input']}> --backend freerouting --out <dir> --time-limit {int(limit)}",
           "exit_code": done.returncode, "seconds": round(time.time() - started, 1),
           "output_tail": (done.stdout + done.stderr).splitlines()[-12:]}
    rules = read_json(out_dir / "rules.json") or {}
    plan = read_json(out_dir / "layer_plan.json") or {}
    found = sorted(out_dir.rglob("*.dsn"), key=lambda path: path.stat().st_mtime)
    out["dsn_files"] = [path.relative_to(work).as_posix() for path in found]
    out["rules_json"] = (out_dir / "rules.json").is_file()
    if not found or not rules:
        write_json(DATA / f"dsn_{board_name}.json", out)
        print(f"dsn {board_name}: exit {done.returncode}, {len(found)} DSN file(s), rules.json {bool(rules)} - nothing to compare")
        return 1
    text = found[0].read_text(encoding="utf-8", errors="replace")
    tree = dsn_tree(text)
    resolution = child(tree, "resolution")
    # (unit um) names the unit of every number of the file; (resolution um 10) only says how fine it may be written
    unit = (child(tree, "unit")[1:] or [resolution[1] if len(resolution) > 1 else "um"])[0]
    per_unit = float(resolution[2]) if len(resolution) > 2 else 1.0
    to_mm = {"um": 0.001, "mm": 1.0, "mil": 0.0254, "inch": 25.4}.get(str(unit), 0.001)
    structure, network = child(tree, "structure"), child(tree, "network")
    layers = [part[1] for part in children(structure, "layer")]
    board_width = next((float(part[1]) * to_mm for part in child(structure, "rule") if isinstance(part, list)
                        and part and part[0] == "width"), None)
    by_net: Dict[str, dict] = {}
    classes_seen = []
    for node in children(network, "class"):
        nets = [word for word in node[2:] if isinstance(word, str)]
        rule = child(node, "rule")
        width = next((float(part[1]) * to_mm for part in rule if isinstance(part, list) and part and part[0] == "width"), None)
        use_layer = child(child(node, "circuit"), "use_layer")[1:] or None
        classes_seen.append({"class": node[1], "nets": len(nets), "width_mm": width, "use_layer": use_layer})
        for net in nets:
            by_net[net] = {"class": node[1], "width_mm": width, "use_layer": use_layer}
    out["dsn"] = {"file": found[0].relative_to(work).as_posix(), "sha256": sha256(found[0])[:12], "unit": unit,
                  "per_unit": per_unit, "layers": layers, "board_width_mm": board_width, "classes": classes_seen[:60],
                  "nets_in_classes": len(by_net)}
    # ---- net by net against the run's own rules.json: the width of every layer the net may use, and those layers.
    # A net in a class `pcbx_skip_*` is not the router's: the backend names those classes in
    # --router.autorouter.ignore_net_classes (the engine routed these nets before, their copper stands as fixed wires).
    rule_nets = rules.get("nets") or {}
    per_layer_of_class = {}
    for node in children(network, "class"):
        widths = {}
        for part in children(node, "layer_rule"):
            inner = child(part, "rule")
            value = next((float(piece[1]) * to_mm for piece in inner if isinstance(piece, list) and piece and piece[0] == "width"), None)
            for layer_name in [word for word in part[1:] if isinstance(word, str)]:
                widths[layer_name] = value
        per_layer_of_class[node[1]] = widths
    # which classes the router was told to leave alone: its own report of its settings, and its command line as the
    # backend logged it
    ignored: List[str] = []

    def named_in(value) -> None:
        if isinstance(value, dict):
            for key, inner in value.items():
                if key == "ignore_net_classes" and isinstance(inner, list):
                    for name in inner:
                        if str(name) not in ignored:
                            ignored.append(str(name))
                else:
                    named_in(inner)
        elif isinstance(value, list):
            for inner in value:
                named_in(inner)

    for report_file in sorted(out_dir.rglob("freerouting_report.json")):
        named_in(read_json(report_file) or {})
    command_lines = []
    for log_file in sorted(out_dir.rglob("*freerouting.out.txt")):
        try:
            said = re.findall(r"--router\.autorouter\.ignore_net_classes=(\S+)", log_file.read_text(encoding="utf-8", errors="replace"))
        except OSError:
            said = []
        command_lines += said[:1]
    compared, width_wrong, layer_wrong, not_in_dsn, skipped, rows_of_nets = 0, [], [], [], [], []
    for net, entry in sorted(rule_nets.items()):
        if not isinstance(entry, dict):
            continue
        got = by_net.get(net)
        if got is None:
            not_in_dsn.append(net)
            continue
        if str(got["class"]).startswith("pcbx_skip"):
            skipped.append(net)
            rows_of_nets.append({"net": net, "class_of_rules_json": entry.get("class"), "dsn_class": got["class"],
                                 "routed_by_the_backend": False})
            continue
        compared += 1
        allowed_in_dsn = list(got["use_layer"]) if got["use_layer"] is not None else list(layers)
        wanted_layers = entry.get("layers_allowed")
        if wanted_layers is not None and sorted(allowed_in_dsn) != sorted(wanted_layers):
            layer_wrong.append({"net": net, "rules_json": wanted_layers, "dsn": allowed_in_dsn})
        wanted_width = entry.get("width_mm")
        differs = {}
        for layer_name in (wanted_layers or allowed_in_dsn):
            want = wanted_width.get(layer_name) if isinstance(wanted_width, dict) else wanted_width
            have = per_layer_of_class.get(got["class"], {}).get(layer_name, got["width_mm"])
            if want is None or have is None or abs(float(want) - float(have)) > 0.0015:
                differs[layer_name] = [want, None if have is None else round(float(have), 4)]
        if differs:
            width_wrong.append({"net": net, "dsn_class": got["class"], "rules_json_mm -> dsn_mm": differs})
        rows_of_nets.append({"net": net, "class_of_rules_json": entry.get("class"), "dsn_class": got["class"],
                             "routed_by_the_backend": True, "width_rules_json_mm": wanted_width,
                             "width_dsn_mm": None if got["width_mm"] is None else round(got["width_mm"], 4),
                             "width_per_layer_dsn_mm": per_layer_of_class.get(got["class"], {}),
                             "layers_allowed_rules_json": wanted_layers, "use_layer_dsn": got["use_layer"]})
    out["compared"] = {"nets_of_rules_json": len(rule_nets), "nets_compared": compared,
                       "nets_in_a_skip_class": skipped, "skip_classes_the_router_was_told_to_ignore": ignored,
                       "ignore_net_classes_on_the_command_line": sorted(set(command_lines)),
                       "skip_classes_of_the_dsn": sorted({got["class"] for got in by_net.values()
                                                          if str(got["class"]).startswith("pcbx_skip")}),
                       "nets_of_rules_json_not_in_a_dsn_class": not_in_dsn[:40],
                       "nets_not_in_a_dsn_class": len(not_in_dsn),
                       "width_differs": width_wrong[:40], "width_differs_count": len(width_wrong),
                       "layers_differ": layer_wrong[:40], "layers_differ_count": len(layer_wrong),
                       "nets": rows_of_nets[:200],
                       "widths_of_rules_json_seen": sorted({json.dumps(entry.get("width_mm"), sort_keys=True)
                                                            for entry in rule_nets.values() if isinstance(entry, dict)})[:12],
                       "layer_plan_keys": sorted(plan.keys())[:20]}
    write_json(DATA / f"dsn_{board_name}.json", out)
    print(f"dsn {board_name}: exit {done.returncode}, {out['seconds']} s; DSN {out['dsn']['file']} ({len(classes_seen)} classes, "
          f"{len(by_net)} nets in classes); against rules.json: {compared} nets the backend routes compared - width differs on "
          f"{len(width_wrong)}, layers differ on {len(layer_wrong)}; {len(skipped)} nets in skip classes (ignored classes on the "
          f"router's command line: {ignored}); {len(not_in_dsn)} nets of rules.json in no class of the DSN", flush=True)
    return 0


# --------------------------------------------------------------------------------------------- the table
def table() -> int:
    lines = ["| Row / backend | B-312's gate (my run): adopted, open | This gate: adopted, open (gate; judge's DRC; KiCad's count) "
             "| Rounds, items off | Watched rules broken (judge) | New open nets | HR-SI-06 findings (judge) | Under a crystal "
             "(mine): raw / adopted | Without the crystal check: open | Gate s |", "|---|---|---|---|---|---|---|---|---|---|"]
    worse, missing = [], []
    for row_id, backend in TWELVE:
        data = read_json(DATA / f"adopt_{row_id}_{backend}.json")
        free = read_json(DATA / f"adopt_{row_id}_{backend}_nocrystal.json") or {}
        if not data:
            missing.append(f"{row_id} / {backend}")
            continue
        before_entry, gate, judge = data.get("before") or {}, data.get("gate") or {}, data.get("judge") or {}
        before_open = (before_entry.get("opens") or [None, None])[-1] if before_entry.get("ok") else None
        after_open = (gate.get("opens") or [None, None])[-1] if gate.get("ok") else None
        if isinstance(before_open, int) and isinstance(after_open, int) and after_open > before_open:
            worse.append(f"{row_id} / {backend}: {before_open} -> {after_open}")
        crystals = data.get("crystals_mine") or {}
        lines.append(
            f"| {row_id} / {backend} | {'adopted' if before_entry.get('ok') else 'REJECTED'}, "
            f"{before_open if before_open is not None else (before_entry.get('opens') or ['-'])[0]} | "
            f"{'adopted' if gate.get('ok') else 'REJECTED'}, {after_open}; {(judge.get('open_connections') or [None, None])[-1]}; "
            f"{data.get('kicad_open_count_adopted')} | {gate.get('rounds')}, {gate.get('stripped_items')} | "
            f"{', '.join(judge.get('watched_rules_broken') or []) or 'none'} | {judge.get('new_open_nets_count')} | "
            f"{judge.get('hr_si_06_findings')} | {(crystals.get('raw') or {}).get('findings')} / "
            f"{(crystals.get('adopted') or {}).get('findings')} | "
            f"{((free.get('gate') or {}).get('opens') or ['-', '-'])[-1] if free else '-'} | {data.get('seconds_adopt_raw')} |")
    print("\n".join(lines))
    print(f"\nboards with MORE open connections than under B-312's gate: {worse or 'none'}; not measured yet: {missing or 'none'}")
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("adopt")
    p.add_argument("row")
    p.add_argument("backend")
    p.add_argument("--limit", type=float, default=600.0)
    p.add_argument("--nocrystal", action="store_true")
    sub.add_parser("before")
    p = sub.add_parser("dsn")
    p.add_argument("board")
    p.add_argument("--limit", type=float, default=600.0)
    p.add_argument("--reuse", action="store_true", help="a look at the run folder of an earlier call, no engine run")
    sub.add_parser("table")
    args = parser.parse_args(argv)
    if args.command == "adopt":
        return adopt(args.row, args.backend, args.limit, args.nocrystal)
    if args.command == "before":
        return before()
    if args.command == "dsn":
        return dsn(args.board, args.limit, args.reuse)
    return table()


if __name__ == "__main__":
    sys.exit(main())
