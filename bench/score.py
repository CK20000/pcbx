"""
bench/score.py - the scoring script of the benchmark.  FROZEN (hash in bench/FROZEN.json; ACCEPTANCE.md section 3).

    python bench/score.py row ROW_ID --board OUT.kicad_pcb [--check check.json] [--seconds N] [--out score.json]
    python bench/score.py human ROW_ID [--check check.json] [--out score.json]     the human original of a row
    python bench/score.py total FOLDER_OR_FILES... --label TEXT [--out summary.json] [--latest results/latest.json]
    python bench/score.py compare BEFORE.json AFTER.json                           keep / revert rule
    python bench/score.py acceptance SUMMARY.json                                  stage limits of ACCEPTANCE.md
    python bench/score.py verify                                                   frozen files unchanged?

What it does for one row (ACCEPTANCE.md section 3):
  1. takes the project files (rules, schematic, libraries) from the FROZEN benchmark folder of the row - never
     from the folder of the result - and puts the board to be judged beside them in a scratch folder;
  2. has KiCad fill every zone and run its design rules check with schematic parity (kicad-cli);
  3. counts unconnected items, DRC errors of the scored types above the inherent errors of the input, vias and
     track length (from the judged file), and checks that the netlist and the fixed parts are untouched and
     that nothing lies outside the board;
  4. takes the critical-net checks and the engineering checks from the checker's check.json;
  5. writes score.json.
KiCad's DRC is part of every score; without KiCad there is no score.

The script uses its own frozen copy of the pcbx foundation (bench/frozen/pcbx_snapshot), so later changes of
the engine cannot change the judge.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import shutil
import sys
import uuid
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE / "frozen"))

from pcbx_snapshot import holdout, kicad                 # noqa: E402
from pcbx_snapshot.board import Board                    # noqa: E402

MANIFEST = HERE / "manifest.json"                # v1's 39 rows
MANIFEST_V2 = HERE / "manifest_v2.json"          # pcbx v2 (K-001, announced 2026-12-07): the rows v2 adds - v1's two holdout
#                                                  boards, seen now, and the new boards. Read behind v1's rows; no
#                                                  formula, weight, limit or rule of this script is touched by it
FROZEN = HERE / "FROZEN.json"
BASELINE = ROOT / "results" / "baseline"
if holdout.final_evaluation():
    # the final evaluation (CHECKER, once): the two holdout boards have their own inputs and reference scores
    MANIFEST = Path(os.environ.get("PCBX_BENCH_MANIFEST") or MANIFEST)
    MANIFEST_V2 = MANIFEST.with_name("no_manifest_v2.json")          # ... and the one manifest
    BASELINE = Path(os.environ.get("PCBX_BASELINE_DIR") or BASELINE)

# ---------------------------------------------------------------------------------------------- frozen definitions
# DRC violation types that copper and placement decide. Only these are scored, only at severity "error", and
# only above the count the benchmark input already has with its zones unfilled (inherent errors).
SCORED_TYPES = frozenset({
    "clearance", "shorting_items", "tracks_crossing", "track_width", "track_angle", "track_segment_length",
    "annular_width", "drill_out_of_range", "microvia_drill_out_of_range", "hole_clearance", "hole_to_hole",
    "holes_co_located", "copper_edge_clearance", "items_not_allowed", "zones_intersect", "isolated_copper",
    "starved_thermal", "via_dangling", "track_dangling", "connection_width", "copper_sliver",
    "length_out_of_range", "skew_out_of_range", "too_many_vias", "diff_pair_gap_out_of_range",
    "diff_pair_uncoupled_length_too_long", "solder_mask_bridge", "creepage",
    "courtyards_overlap", "pth_inside_courtyard", "npth_inside_courtyard"})

# engineering checks: id -> (weight, critical)
CHECKS = {
    "E1": (10, True), "E2": (8, True), "E3": (6, True), "E4": (10, False), "E5": (6, True), "E6": (6, False),
    "E7": (6, False), "E8": (8, True), "E9": (6, True), "E10": (10, True), "E11": (5, False), "E12": (6, True),
    "E13": (3, False), "E14": (3, False), "E15": (5, False), "E16": (4, False), "E17": (3, False),
    "E18": (3, False), "E19": (2, False), "E20": (2, False), "E21": (0, False)}

WEIGHTS = {"routed": 0.50, "drc": 0.15, "engineering": 0.20, "critical": 0.10, "vias": 0.05}
ROUTE_STAGE_NUDGE_MAX_MM = 1.0          # knowledge/recovery.yaml limits.passive_move_max_mm
FIXED_TOLERANCE_MM = 0.001
OUTSIDE_TOLERANCE_MM = 0.01
STAGE_LIMITS = {"route": {"boards_min": 4}, "place": {"boards_min": 3}}

# pcbx v2 (K-007, announced 2026-12-07): ROWS AT THE CAP OF KiCad's LIST. KiCad's DRC report lists at most 499
# unconnected items (ACCEPTANCE_NOTES N-018). On a board with more connections the list of the unrouted input AND the
# list of a result are both cut off there, and "routed %" stops telling. A row that carries `connections_true` in its
# manifest entry - the NEW rows whose input list is full; v1's rows never: their floor is v1's count - is counted by
# KiCad's connectivity on both sides: total = the missing connections of the unrouted input (zones unfilled, as
# `connections_total` is), open = the missing connections of the judged board after KiCad's fill, both pcbnew's
# GetUnconnectedCount, which has no cap. The formula routed = 1 - open / total is untouched.
CAP_OPEN = 499
_OPEN_COUNT = r"""
import sys, json, pcbnew
board = pcbnew.LoadBoard(sys.argv[1])
if board is None:
    print("RESULT " + json.dumps({"error": "KiCad could not load the board"})); sys.exit(3)
zones = board.Zones()
if sys.argv[2] == "fill":
    pcbnew.ZONE_FILLER(board).Fill(zones)
board.BuildConnectivity()
print("RESULT " + json.dumps({"open": board.GetConnectivity().GetUnconnectedCount(False)}))
"""


def now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def sha256_of(path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def manifest() -> dict:
    """The rows of the benchmark: v1's manifest and, behind its rows, the rows of bench/manifest_v2.json."""
    data = json.loads(MANIFEST.read_text(encoding="utf-8"))
    if MANIFEST_V2.is_file():
        data["rows"] = data["rows"] + json.loads(MANIFEST_V2.read_text(encoding="utf-8"))["rows"]
    return data


def open_connections(board_path, fill: bool = True) -> int:
    """The missing connections of a board as KiCad's connectivity counts them - no cap (K-007). `fill`: KiCad fills
    every zone in memory first (a judged board: what its planes join counts as joined); False: the board as it is
    saved (an unrouted input, zones unfilled: every connection the netlist needs). The file is only read."""
    output = kicad.run_python(_OPEN_COUNT, [str(board_path), "fill" if fill else "as-saved"], timeout=1800.0)
    line = next((text for text in output.splitlines() if text.startswith("RESULT ")), None)
    if line is None:
        raise SystemExit(f"KiCad's connectivity gave no count for {Path(board_path).name}: {output[-300:]}")
    data = json.loads(line[7:])
    if "error" in data:
        raise SystemExit(f"{Path(board_path).name}: {data['error']}")
    return int(data["open"])


def find_row(row_id: str) -> dict:
    for row in manifest()["rows"]:
        if row["id"] == row_id:
            return row
    raise SystemExit(f"no benchmark row {row_id!r} (bench/manifest.json, bench/manifest_v2.json)")


# ---------------------------------------------------------------------------------------------- judging one board
def _pad_net_map(board: Board) -> dict:
    counts: dict = {}
    for fp in board.footprints:
        for pad in fp.pads:
            key = (fp.ref, pad.number, pad.net or "")
            counts[key] = counts.get(key, 0) + 1
    return counts


def _integrity(row: dict, reference: Board, judged: Board) -> dict:
    """Netlist untouched, fixed parts where they were, nothing outside the board."""
    problems = []
    if _pad_net_map(reference) != _pad_net_map(judged):
        problems.append("the netlist changed (footprints, pads or pad nets differ from the benchmark input)")
    by_ref = {}
    for fp in judged.footprints:
        by_ref.setdefault(fp.ref, []).append(fp)
    moved, nudged, worst_move = 0, 0, 0.0
    seen: dict = {}
    for fp in reference.footprints:
        index = seen.get(fp.ref, 0)
        seen[fp.ref] = index + 1
        others = by_ref.get(fp.ref, [])
        if index >= len(others):
            continue
        other = others[index]
        distance = math.hypot(other.x - fp.x, other.y - fp.y)
        turned = abs(((other.rot - fp.rot + 180.0) % 360.0) - 180.0) > 0.01
        changed = distance > FIXED_TOLERANCE_MM or turned or other.side != fp.side
        if fp.locked and changed:
            moved += 1
            if moved <= 3:
                problems.append(f"fixed part {fp.ref} moved ({distance:.3f} mm)")
        elif changed and row["stage"] == "route":
            nudged += 1
            worst_move = max(worst_move, distance)
    if row["stage"] == "route" and worst_move > ROUTE_STAGE_NUDGE_MAX_MM + 1e-6:
        problems.append(f"a part moved {worst_move:.3f} mm in a route-stage run (allowed: {ROUTE_STAGE_NUDGE_MAX_MM} mm)")
    outline = judged.outline
    unplaced, copper_outside = 0, 0
    locked_refs = {fp.ref for fp in reference.footprints if fp.locked}
    movable = sum(1 for fp in judged.footprints if fp.ref not in locked_refs)
    if outline is not None:
        from shapely.geometry import Point
        zone = outline.buffer(OUTSIDE_TOLERANCE_MM)
        for fp in judged.footprints:
            # a movable part with a connected pad outside the board outline is not placed
            if fp.ref not in locked_refs and any(not zone.contains(Point(pad.pos)) for pad in fp.pads if pad.net):
                unplaced += 1
        for via in judged.vias:
            if not zone.contains(Point(via.x, via.y)):
                copper_outside += 1
        for track in judged.tracks:
            if not (zone.contains(Point(track.start)) and zone.contains(Point(track.end))):
                copper_outside += 1
    if copper_outside:
        problems.append(f"{copper_outside} tracks or vias lie outside the board outline")
    return {"problems": problems, "fixed_moved": moved, "nudged_parts": nudged,
            "worst_nudge_mm": round(worst_move, 4), "unplaced_parts": unplaced, "movable_parts": movable,
            "parts": len(judged.footprints), "copper_outside": copper_outside,
            "outline_closed": outline is not None}


def judge(row: dict, board_path: Path, keep_work: bool = False) -> dict:
    """KiCad's numbers and the integrity checks for one board judged as a result of benchmark row `row`."""
    board_path = Path(board_path)
    if not board_path.is_file():
        raise SystemExit(f"no board file {board_path}")
    holdout.guard(board_path)
    input_path = ROOT / row["input"]
    context = input_path.parent
    stem = input_path.stem
    work = ROOT / "tmp" / f"judge_{uuid.uuid4().hex[:10]}"
    try:
        for stage_dir in (work, work / "filled"):
            stage_dir.mkdir(parents=True)
            for path in sorted(context.rglob("*")):
                if path.is_file() and path.suffix.lower() != ".kicad_pcb":
                    target = stage_dir / path.relative_to(context)
                    target.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(path, target)
        shutil.copyfile(board_path, work / f"{stem}.kicad_pcb")
        filled = work / "filled" / f"{stem}.kicad_pcb"
        fill = kicad.refill_zones(work / f"{stem}.kicad_pcb", filled)
        has_schematic = (work / "filled" / f"{stem}.kicad_sch").is_file()
        report = kicad.drc(filled, parity=has_schematic)
        summary = kicad.drc_summary(report)
        judged = Board.load(filled)
        reference = Board.load(input_path)
        integrity = _integrity(row, reference, judged)
        inherent = row.get("inherent_errors", {})
        scored_by_type = {}
        for kind, count in summary["errors_by_type"].items():
            if kind in SCORED_TYPES:
                extra = count - int(inherent.get(kind, 0))
                if extra > 0:
                    scored_by_type[kind] = extra
        other = {kind: count for kind, count in summary["errors_by_type"].items() if kind not in SCORED_TYPES}
        unconnected, total, listed = summary["unconnected"], row["connections_total"], None
        if row.get("connections_true"):                    # a row at the cap of KiCad's list (K-007): KiCad's connectivity
            listed = unconnected                            # what the list shows, kept beside it - cut off at 499
            unconnected = open_connections(filled, fill=True)
            total = int(row["connections_true"])
        return {"kicad_version": summary["kicad_version"], "zones": fill.get("zones"), "zones_filled": fill.get("filled"),
                "unconnected": unconnected, "connections_total": total, "unconnected_listed": listed,
                "drc_errors": sum(scored_by_type.values()), "drc_errors_by_type": scored_by_type,
                "drc_errors_all": summary["errors"], "drc_errors_all_by_type": summary["errors_by_type"],
                "drc_errors_not_scored": other, "drc_inherent": inherent,
                "drc_warnings": summary["warnings"], "parity": summary["parity"],
                "vias": len(judged.vias), "tracks": len(judged.tracks),
                "track_mm": round(judged.track_length(), 2), "copper_zones": len(judged.copper_zones),
                "integrity": integrity}
    finally:
        if not keep_work:
            shutil.rmtree(work, ignore_errors=True)


def read_check(path) -> dict:
    """Engineering score and critical-net checks from the checker's check.json (swarm/INTERFACES.md section 6)."""
    if not path:
        return {"present": False, "engineering_score": None, "critical_passed": None, "critical_total": None,
                "per_check": {}, "hard_rule_breaks": None}
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    per_check, weighted, weight_sum, crit_pass, crit_total = {}, 0.0, 0.0, 0, 0
    for check in data.get("checks", []):
        check_id = check.get("id")
        if check_id not in CHECKS:
            continue
        weight, critical = CHECKS[check_id]
        items = check.get("items", []) if check.get("applicable", True) else []
        total = len(items)
        passed = sum(1 for item in items if item.get("pass") is True)
        per_check[check_id] = {"passed": passed, "total": total, "applicable": total > 0}
        if total > 0:
            weighted += weight * passed / total
            weight_sum += weight
            if critical:
                crit_pass += passed
                crit_total += total
    breaks = sum(1 for rule in data.get("hard_rules", []) if rule.get("status") == "fail")
    return {"present": True, "engineering_score": round(100.0 * weighted / weight_sum, 2) if weight_sum else None,
            "critical_passed": crit_pass, "critical_total": crit_total, "per_check": per_check,
            "hard_rule_breaks": breaks, "judge_inputs": data.get("judge_inputs")}


def board_score(row: dict, judged: dict, check: dict, human_vias) -> dict:
    """The score of one row, 0..100 (ACCEPTANCE.md section 7)."""
    total = max(1, int(judged.get("connections_total") or row["connections_total"]))     # the judge's own total on a row
    routed = min(1.0, max(0.0, 1.0 - judged["unconnected"] / total))                    # at KiCad's cap (K-007), else the row's
    integrity = judged["integrity"]
    placed = 1.0
    if row["stage"] == "place" and integrity["movable_parts"]:
        placed = 1.0 - integrity["unplaced_parts"] / integrity["movable_parts"]
    routed_eff = routed * placed
    drc = 1.0 / (1.0 + judged["drc_errors"])
    # a board on which no check applies has nothing to violate: full marks, but only when the checker ran
    if check["present"] and check["engineering_score"] is None:
        engineering = 1.0
    else:
        engineering = (check["engineering_score"] or 0.0) / 100.0
    if check.get("critical_total"):
        critical = check["critical_passed"] / check["critical_total"]
    else:
        critical = 1.0 if check["present"] else 0.0
    vias = 1.0
    if human_vias is not None:
        vias = min(1.0, (human_vias + 5.0) / (judged["vias"] + 5.0))
    vias_eff = vias * routed_eff
    parts = {"routed": routed_eff, "drc": drc, "engineering": engineering, "critical": critical, "vias": vias_eff}
    score = 100.0 * sum(WEIGHTS[key] * value for key, value in parts.items())
    invalid = list(integrity["problems"])
    if invalid:
        score = 0.0
    return {"score": round(score, 3), "parts": {k: round(v, 4) for k, v in parts.items()},
            "routed_pct": round(100.0 * routed, 2), "placed_pct": round(100.0 * placed, 2), "invalid": invalid}


def human_reference(row_id: str):
    path = BASELINE / row_id / "score.json"
    if path.is_file():
        return json.loads(path.read_text(encoding="utf-8"))
    return None


def score_row(row_id: str, board_path: Path, check_path=None, seconds=None, is_human: bool = False) -> dict:
    row = find_row(row_id)
    if sha256_of(ROOT / row["input"]) != row["input_sha256"]:
        raise SystemExit(f"the benchmark input of {row_id} is not the frozen file (bench/manifest.json)")
    judged = judge(row, board_path)
    check = read_check(check_path)
    human = None if is_human else human_reference(row_id)
    human_vias = None
    if is_human:
        human_vias = judged["vias"] if row.get("human_has_routing") else None
    elif human is not None and row.get("human_has_routing"):
        human_vias = human.get("vias")
    result = board_score(row, judged, check, human_vias)
    out = {"schema": 1, "row": row_id, "board": row["board"], "stage": row["stage"], "tier": row["tier"],
           "is_human": is_human, "time": now(), "board_file": str(board_path), "board_sha256": sha256_of(board_path),
           "score": result["score"], "score_parts": result["parts"], "invalid": result["invalid"],
           "routed_pct": result["routed_pct"], "placed_pct": result["placed_pct"],
           "unconnected": judged["unconnected"], "connections_total": judged["connections_total"],
           "unconnected_listed": judged.get("unconnected_listed"),
           "connections_counted_by": "KiCad's connectivity (K-007: the row's input list is at the cap of 499)"
           if judged.get("unconnected_listed") is not None else "KiCad's DRC list of unconnected items",
           "drc_errors": judged["drc_errors"], "drc_errors_by_type": judged["drc_errors_by_type"],
           "drc_errors_not_scored": judged["drc_errors_not_scored"], "drc_errors_all": judged["drc_errors_all"],
           "parity": judged["parity"], "vias": judged["vias"], "tracks": judged["tracks"],
           "track_mm": judged["track_mm"], "copper_zones": judged["copper_zones"],
           "engineering_score": check["engineering_score"], "critical_passed": check["critical_passed"],
           "critical_total": check["critical_total"], "per_check": check["per_check"],
           "hard_rule_breaks": check["hard_rule_breaks"], "check_present": check["present"],
           "time_s": seconds, "time_limit_s": row["time_limit_s"],
           "over_time": bool(seconds is not None and seconds > row["time_limit_s"]),
           "integrity": judged["integrity"], "kicad_version": judged["kicad_version"],
           "human": None if human is None else {k: human.get(k) for k in (
               "score", "routed_pct", "unconnected", "drc_errors", "vias", "track_mm", "engineering_score",
               "critical_passed", "critical_total")}}
    return out


# ---------------------------------------------------------------------------------------------- totals
def collect(paths) -> dict:
    scores = {}
    for entry in paths:
        entry = Path(entry)
        files = sorted(entry.rglob("score.json")) if entry.is_dir() else [entry]
        for path in files:
            data = json.loads(path.read_text(encoding="utf-8"))
            if "row" in data:
                scores[data["row"]] = data
    return scores


def summarise(scores: dict, label: str, note: str = "") -> dict:
    rows, per_stage = [], {}
    human_scores = []
    for row in manifest()["rows"]:
        data = scores.get(row["id"])
        entry = {"row": row["id"], "board": row["board"], "stage": row["stage"], "tier": row["tier"]}
        if data is None:
            entry.update({"score": 0.0, "missing": True, "routed_pct": None, "unconnected": None, "drc_errors": None,
                          "vias": None, "eng_score": None, "critical": "-", "time_s": None, "invalid": ["no result"],
                          "hard_rule_breaks": None, "human": None})
        else:
            critical = "-" if not data.get("critical_total") else f"{data['critical_passed']}/{data['critical_total']}"
            human = data.get("human")
            entry.update({"score": data["score"], "missing": False, "routed_pct": data["routed_pct"],
                          "placed_pct": data.get("placed_pct"), "unconnected": data["unconnected"],
                          "drc_errors": data["drc_errors"], "vias": data["vias"],
                          "eng_score": data["engineering_score"], "critical": critical, "time_s": data.get("time_s"),
                          "invalid": data.get("invalid", []), "hard_rule_breaks": data.get("hard_rule_breaks"),
                          "over_time": data.get("over_time", False), "per_check": data.get("per_check", {}),
                          "human": None if human is None else {
                              "score": human.get("score"), "routed_pct": human.get("routed_pct"),
                              "drc_errors": human.get("drc_errors"), "vias": human.get("vias"),
                              "eng_score": human.get("engineering_score")}})
            if human is not None and human.get("score") is not None:
                human_scores.append(human["score"])
        rows.append(entry)
        per_stage.setdefault(row["stage"], []).append(entry["score"])
    total = sum(r["score"] for r in rows) / len(rows) if rows else 0.0
    return {"schema": 1, "time": now(), "label": label, "note": note, "total_score": round(total, 3),
            "human_total_score": round(sum(human_scores) / len(human_scores), 3) if human_scores else None,
            "stage_scores": {stage: round(sum(v) / len(v), 3) for stage, v in per_stage.items()},
            "rows_scored": sum(1 for r in rows if not r["missing"]), "rows_total": len(rows), "rows": rows,
            "boards": rows}                 # the dashboard reads "boards"


def compare(before: dict, after: dict) -> dict:
    """Keep / revert rule of the improvement loop (docs/TASK_BRIEF.md "Self-improvement loop", step 4):
    keep only if the total score improves and no board gets worse on DRC, routed % or a hard rule."""
    old = {r["row"]: r for r in before["rows"]}
    worse = []
    for row in after["rows"]:
        prior = old.get(row["row"])
        if prior is None or prior.get("missing"):
            continue
        if row.get("missing"):
            worse.append(f"{row['row']}: no result any more")
            continue
        if (row["drc_errors"] or 0) > (prior["drc_errors"] or 0):
            worse.append(f"{row['row']}: DRC errors {prior['drc_errors']} -> {row['drc_errors']}")
        if (row["routed_pct"] or 0.0) < (prior["routed_pct"] or 0.0) - 1e-9:
            worse.append(f"{row['row']}: routed {prior['routed_pct']} % -> {row['routed_pct']} %")
        if (row.get("hard_rule_breaks") or 0) > (prior.get("hard_rule_breaks") or 0):
            worse.append(f"{row['row']}: hard-rule breaks {prior.get('hard_rule_breaks')} -> {row.get('hard_rule_breaks')}")
        if row.get("invalid") and not prior.get("invalid"):
            worse.append(f"{row['row']}: result became invalid ({row['invalid'][0]})")
    improved = after["total_score"] > before["total_score"]
    return {"keep": bool(improved and not worse), "total_before": before["total_score"],
            "total_after": after["total_score"], "improved": improved, "worse": worse,
            "decision": "KEEP" if (improved and not worse) else "REVERT",
            "reason": ("total score improved and no board got worse" if (improved and not worse) else
                       ("the total score did not improve" if not improved else "a board got worse: " + "; ".join(worse[:5])))}


def acceptance(summary: dict) -> dict:
    """Stage limits of ACCEPTANCE.md section 8 that a benchmark summary can decide (route, place + route)."""
    def clean(row):
        return (not row.get("missing") and not row.get("invalid") and row["routed_pct"] == 100.0
                and row["drc_errors"] == 0 and not row.get("over_time"))

    def checks_pass(row, ids):
        per = row.get("per_check") or {}
        for check_id in ids:
            entry = per.get(check_id)
            if entry is None:
                return False                      # the checker did not report the check: not a pass
            if entry["applicable"] and entry["passed"] != entry["total"]:
                return False
        return True

    with_human_routing = {r["id"] for r in manifest()["rows"] if r.get("human_has_routing")}
    route_ok = [r["row"] for r in summary["rows"] if r["stage"] == "route" and r["row"] in with_human_routing
                and clean(r) and checks_pass(r, ("E1", "E2", "E3"))]
    place_ok = []
    for r in summary["rows"]:
        if r["stage"] != "place" or not clean(r) or r.get("placed_pct") != 100.0:
            continue
        human = r.get("human") or {}
        if r["eng_score"] is None or human.get("eng_score") is None:
            continue
        if r["eng_score"] + 1e-9 >= human["eng_score"]:
            place_ok.append(r["row"])
    esc = next((r for r in summary["rows"] if r["row"] == "esc_rev1.place"), None)
    esc_loop = None
    if esc is not None and not esc.get("missing"):
        esc_loop = (esc.get("per_check") or {}).get("E8")
    return {"route": {"pass": len(route_ok) >= STAGE_LIMITS["route"]["boards_min"], "boards": route_ok,
                      "needed": STAGE_LIMITS["route"]["boards_min"]},
            "place": {"pass": len(place_ok) >= STAGE_LIMITS["place"]["boards_min"], "boards": place_ok,
                      "needed": STAGE_LIMITS["place"]["boards_min"], "esc_loop_check_E8": esc_loop,
                      "esc_counts": "esc_rev1.place" in place_ok}}


# ---------------------------------------------------------------------------------------------- frozen files
def frozen_files() -> list:
    """What `freeze` pins. pcbx v2: v1's acceptance document (docs/ACCEPTANCE.md in the v2 tree), the guard's list
    of the holdout (boards/holdout_hashes.json), this script, the reference calculations, both manifests and the
    list of v2's boards, the frozen snapshot. v1 also pinned HOLDOUT.md (in v2 it carries a log that grows) and
    boards/holdout.json (in v2 read by nobody before the final evaluation): these two are not pinned any more."""
    files = [ROOT / "docs" / "ACCEPTANCE.md", ROOT / "boards" / "holdout_hashes.json", HERE / "score.py",
             HERE / "reference_calc.py", MANIFEST]
    files += [path for path in (MANIFEST_V2, HERE / "boards_v2.json") if path.is_file()]
    files += sorted(p for p in (HERE / "frozen").rglob("*") if p.is_file() and "__pycache__" not in p.parts)
    return files


def verify() -> int:
    recorded = json.loads(FROZEN.read_text(encoding="utf-8"))["files"]
    bad = 0
    for relative, digest in recorded.items():
        path = ROOT / relative
        if not path.is_file() or sha256_of(path) != digest:
            print("CHANGED or MISSING:", relative)
            bad += 1
    for row in manifest()["rows"]:
        for item in row["files"]:
            path = ROOT / item["path"]
            if not path.is_file() or sha256_of(path) != item["sha256"]:
                print("CHANGED or MISSING:", item["path"])
                bad += 1
    count = len(recorded) + sum(len(r["files"]) for r in manifest()["rows"])
    print(f"{count} frozen files checked, {bad} changed or missing")
    return 1 if bad else 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("row", "human"):
        p = sub.add_parser(name)
        p.add_argument("row_id")
        if name == "row":
            p.add_argument("--board", required=True)
            p.add_argument("--seconds", type=float)
        p.add_argument("--check")
        p.add_argument("--out")
    p = sub.add_parser("total")
    p.add_argument("paths", nargs="+")
    p.add_argument("--label", required=True)
    p.add_argument("--note", default="")
    p.add_argument("--out")
    p.add_argument("--latest")
    p = sub.add_parser("compare")
    p.add_argument("before")
    p.add_argument("after")
    p = sub.add_parser("acceptance")
    p.add_argument("summary")
    sub.add_parser("verify")
    sub.add_parser("freeze")
    args = parser.parse_args(argv)

    if args.command in ("row", "human"):
        if args.command == "human":
            row = find_row(args.row_id)
            result = score_row(args.row_id, ROOT / row["reference"], args.check, None, is_human=True)
        else:
            result = score_row(args.row_id, Path(args.board), args.check, args.seconds)
        if args.out:
            Path(args.out).parent.mkdir(parents=True, exist_ok=True)
            Path(args.out).write_text(json.dumps(result, indent=1), encoding="utf-8")
        print(json.dumps({k: result[k] for k in ("row", "score", "routed_pct", "unconnected", "drc_errors", "vias",
                                                  "engineering_score", "critical_passed", "critical_total",
                                                  "invalid")}, indent=1))
        return 0
    if args.command == "total":
        summary = summarise(collect(args.paths), args.label, args.note)
        for target in (args.out, args.latest):
            if target:
                Path(target).parent.mkdir(parents=True, exist_ok=True)
                Path(target).write_text(json.dumps(summary, indent=1), encoding="utf-8")
        print(f"total {summary['total_score']} over {summary['rows_total']} rows ({summary['rows_scored']} scored); "
              f"stages {summary['stage_scores']}; human {summary['human_total_score']}")
        return 0
    if args.command == "compare":
        result = compare(json.loads(Path(args.before).read_text(encoding="utf-8")),
                         json.loads(Path(args.after).read_text(encoding="utf-8")))
        print(json.dumps(result, indent=1))
        return 0 if result["keep"] else 1
    if args.command == "acceptance":
        print(json.dumps(acceptance(json.loads(Path(args.summary).read_text(encoding="utf-8"))), indent=1))
        return 0
    if args.command == "verify":
        return verify()
    if args.command == "freeze":
        if FROZEN.exists():
            raise SystemExit("bench/FROZEN.json exists: the benchmark is frozen already")
        files = {path.relative_to(ROOT).as_posix(): sha256_of(path) for path in frozen_files()}
        FROZEN.write_text(json.dumps({"frozen_at": now(), "files": files}, indent=1), encoding="utf-8")
        print(f"frozen: {len(files)} files")
        return 0
    return 2


if __name__ == "__main__":
    sys.exit(main())
