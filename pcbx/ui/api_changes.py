"""
pcbx.ui.api_changes - /api/ext/changes?run=X: what a run changed against YOUR board (round UI-2, A-824; five reviewers
asked for a "what changed" list, also before 'Put into the open board').

    GET /api/ext/changes?run=<run> -> {"summary": "11 parts moved, 38 tracks and 2 vias added, nothing removed",
        "parts": [{"ref", "moved_mm", "rotated", "turned_deg", "flipped", "added", "removed"}],
        "tracks": {"added", "removed", "by_net": {net: {"added", "removed"}}}, "vias": {"added", "removed"},
        "zones": {"refilled": [plain names], "added", "removed"}, "rules_changed": bool, "rules": [what],
        "drc": {"new", "already_there", "before", "after"}, "details": [...]}
    changes(before_path, after_path, run_dir=None) -> the same, for any two boards (api_push uses it before a push)

BEFORE is the user's board as it is saved now (what the result would replace), AFTER the run's result board. A track
or via counts as the same when its net, layer(s), ends and width agree to 1 um; a part moved when it lies more than
1 um away, turned when its angle differs, flipped when its side does. Zones are matched by net, layers and name; one
whose saved fill differs is "filled again". The rules changed when the run's project file has other net classes or
design rules than yours. KiCad's errors: per kind, the run's check after against before (run.json): an error of a
kind that was there before counts as already there.
"""
from __future__ import annotations

import json
import math
import threading
from collections import Counter
from pathlib import Path
from typing import Dict, List, Optional

EPS_MM = 0.001
_lock = threading.Lock()
_cache: Dict[tuple, dict] = {}


def _r(value: float) -> float:
    return round(float(value), 3)


def _track_key(track) -> tuple:
    ends = sorted([(_r(track.start[0]), _r(track.start[1])), (_r(track.end[0]), _r(track.end[1]))])
    mid = (_r(track.mid[0]), _r(track.mid[1])) if track.kind == "arc" and track.mid is not None else None
    return (track.net or "", track.layer, tuple(ends), mid, _r(track.width))


def _via_key(via) -> tuple:
    return (via.net or "", _r(via.x), _r(via.y), _r(via.size), _r(via.drill), tuple(via.layer_pair or ()))


def _zone_key(zone) -> tuple:
    return (zone.net or "", tuple(zone.layers or ()), zone.name or "")


def _zone_name(zone) -> str:
    layers = "/".join(zone.layers or ())
    return f"{zone.net or 'no net'} on {layers}" + (f" ({zone.name})" if zone.name else "")


def _plural(count: int, word: str, many: Optional[str] = None) -> str:
    return f"{count} {word if count == 1 else (many or word + 's')}"


def _parts(before, after) -> List[dict]:
    old = {fp.ref: fp for fp in before.footprints}
    new = {fp.ref: fp for fp in after.footprints}
    rows = []
    for ref in sorted(set(old) | set(new), key=_natural):
        a, b = old.get(ref), new.get(ref)
        if a is None:
            rows.append({"ref": ref, "added": True, "removed": False, "moved_mm": None, "rotated": False,
                         "turned_deg": None, "flipped": False})
            continue
        if b is None:
            rows.append({"ref": ref, "added": False, "removed": True, "moved_mm": None, "rotated": False,
                         "turned_deg": None, "flipped": False})
            continue
        moved = math.hypot(b.x - a.x, b.y - a.y)
        turned = ((b.rot - a.rot + 180.0) % 360.0) - 180.0
        flipped = a.side != b.side
        if moved <= EPS_MM and abs(turned) < 0.01 and not flipped:
            continue
        rows.append({"ref": ref, "added": False, "removed": False, "moved_mm": round(moved, 2),
                     "rotated": abs(turned) >= 0.01, "turned_deg": round(turned, 1) if abs(turned) >= 0.01 else 0.0,
                     "flipped": flipped})
    return rows


def _natural(ref: str):
    import re
    return [(0, int(piece), "") if piece.isdigit() else (1, 0, piece) for piece in re.findall(r"\d+|\D+", ref or "")]


def _copper(before, after) -> dict:
    old, new = Counter(_track_key(track) for track in before.tracks), Counter(_track_key(track) for track in after.tracks)
    added, removed = new - old, old - new
    by_net: Dict[str, Dict[str, int]] = {}
    for key, count in added.items():
        by_net.setdefault(key[0] or "no net", {"added": 0, "removed": 0})["added"] += count
    for key, count in removed.items():
        by_net.setdefault(key[0] or "no net", {"added": 0, "removed": 0})["removed"] += count
    old_vias, new_vias = Counter(_via_key(via) for via in before.vias), Counter(_via_key(via) for via in after.vias)
    vias_added, vias_removed = new_vias - old_vias, old_vias - new_vias
    return {"tracks": {"added": sum(added.values()), "removed": sum(removed.values()),
                       "by_net": dict(sorted(by_net.items(), key=lambda item: (-item[1]["added"] - item[1]["removed"], item[0])))},
            "vias": {"added": sum(vias_added.values()), "removed": sum(vias_removed.values())}}


def _zones(before, after) -> dict:
    def table(board) -> Dict[tuple, list]:
        found: Dict[tuple, list] = {}
        for zone in board.zones:
            if zone.is_rule_area or zone.teardrop or zone.footprint is not None:
                continue
            found.setdefault(_zone_key(zone), []).append(zone)
        return found
    old, new = table(before), table(after)
    refilled, added, removed = [], [], []
    for key in sorted(set(old) | set(new)):
        a, b = old.get(key, []), new.get(key, [])
        for zone in b[len(a):]:
            added.append(_zone_name(zone))
        for zone in a[len(b):]:
            removed.append(_zone_name(zone))
        for first, second in zip(a, b):
            if any(abs(first.filled_area(layer) - second.filled_area(layer)) > 0.01 for layer in second.layers):
                refilled.append(_zone_name(second))
    return {"refilled": refilled, "added": added, "removed": removed}


def _rules(before_path: Path, after_path: Path) -> List[str]:
    """What the run's project has other than yours: net classes, design rules (custom rules file)."""
    changed = []

    def project(path: Path) -> dict:
        try:
            return json.loads(path.with_suffix(".kicad_pro").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
    a, b = project(before_path), project(after_path)
    if a and b:
        if (a.get("net_settings") or {}) != (b.get("net_settings") or {}):
            changed.append("net classes")
        if ((a.get("board") or {}).get("design_settings") or {}) != ((b.get("board") or {}).get("design_settings") or {}):
            changed.append("design rules (Board Setup)")

    def custom(path: Path) -> str:
        try:
            return path.with_suffix(".kicad_dru").read_text(encoding="utf-8")
        except OSError:
            return ""
    if custom(before_path) != custom(after_path):
        changed.append("custom rules")
    return changed


def _drc(run_dir: Optional[Path]) -> dict:
    """KiCad's errors after the run, split into new and already there (per kind, from run.json)."""
    answer = {"new": None, "already_there": None, "before": None, "after": None}
    if run_dir is None:
        return answer
    try:
        record = json.loads((Path(run_dir) / "run.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return answer
    drc = ((record.get("gate_detail") or {}) if isinstance(record.get("gate_detail"), dict) else {}).get("drc") or {}
    before, after = drc.get("before") or {}, drc.get("after") or {}
    if not isinstance(after.get("errors"), int):
        return answer
    kinds_before, kinds_after = before.get("errors_by_type") or {}, after.get("errors_by_type") or {}
    if kinds_after or kinds_before:
        new = sum(max(0, count - int(kinds_before.get(kind, 0))) for kind, count in kinds_after.items())
    else:
        new = max(0, after["errors"] - int(before.get("errors") or 0))
    answer.update({"new": new, "already_there": after["errors"] - new, "before": before.get("errors"),
                   "after": after["errors"]})
    return answer


def summary_of(found: dict) -> str:
    """'11 parts moved, 38 tracks and 2 vias added, nothing removed' - one plain sentence."""
    parts = found["parts"]
    moved = [row for row in parts if not row["added"] and not row["removed"]]
    added_parts = [row["ref"] for row in parts if row["added"]]
    removed_parts = [row["ref"] for row in parts if row["removed"]]
    bits = []
    if moved:
        bits.append(f"{_plural(len(moved), 'part')} moved")
    if added_parts:
        bits.append(f"{', '.join(added_parts)} added")
    tracks, vias = found["tracks"], found["vias"]
    copper = [_plural(tracks["added"], "track") if tracks["added"] else "", _plural(vias["added"], "via") if vias["added"] else ""]
    copper = [bit for bit in copper if bit]
    if copper:
        bits.append(" and ".join(copper) + " added")
    gone = [_plural(tracks["removed"], "track") if tracks["removed"] else "", _plural(vias["removed"], "via") if vias["removed"] else ""]
    gone = [bit for bit in gone if bit] + removed_parts
    bits.append((" and ".join(gone) + " removed") if gone else "nothing removed")
    if found["zones"]["refilled"]:
        bits.append(f"{_plural(len(found['zones']['refilled']), 'zone')} filled again")
    if found["zones"]["added"]:
        bits.append(f"{_plural(len(found['zones']['added']), 'zone')} added")
    if found["zones"]["removed"]:
        bits.append(f"{_plural(len(found['zones']['removed']), 'zone')} removed")
    if found.get("rules"):
        bits.append(f"{' and '.join(found['rules'])} changed")
    zones = found["zones"]
    if not moved and not added_parts and not copper and not gone and not any(zones.values()) and not found.get("rules"):
        return "Nothing changed: the result is your board as it was."
    text = ", ".join(bits)
    return text[:1].upper() + text[1:]


def changes(before_path, after_path, run_dir=None) -> dict:
    """What `after_path` changes against `before_path` (see the module text)."""
    from ..board import Board
    before_path, after_path = Path(before_path), Path(after_path)
    stamp = []
    for path in (before_path, after_path, Path(run_dir) / "run.json" if run_dir else None):
        try:
            stat = path.stat() if path is not None else None
            stamp.append((str(path), stat.st_mtime_ns, stat.st_size) if stat else None)
        except OSError:
            stamp.append((str(path), None, None))
    key = tuple(stamp)
    with _lock:
        cached = _cache.get(key)
    if cached is not None:
        return json.loads(json.dumps(cached))
    before, after = Board.load(before_path), Board.load(after_path)
    found = {"parts": _parts(before, after)}
    found.update(_copper(before, after))
    found["zones"] = _zones(before, after)
    found["rules"] = _rules(before_path, after_path)
    found["rules_changed"] = bool(found["rules"])
    found["drc"] = _drc(Path(run_dir) if run_dir else None)
    found["summary"] = summary_of(found)
    found["details"] = [f"before: {before_path}", f"after: {after_path}"]
    with _lock:
        _cache[key] = json.loads(json.dumps(found))
        while len(_cache) > 16:
            _cache.pop(next(iter(_cache)))
    return found


def get(board, query) -> dict:
    """What run `run` changed against the user's board as it is saved now."""
    from . import runs
    board = Path(board)
    name = (query.get("run") or query.get("name") or [""])[0] if isinstance(query, dict) else ""
    if not name:
        raise ValueError("name the run: /api/ext/changes?run=<run>")
    run_dir = runs.out_root(board) / name
    if not run_dir.is_dir():
        raise ValueError(f"there is no run {name}")
    results = sorted(run_dir.glob("*.kicad_pcb"))
    if not results:
        raise ValueError("this run left no board, so nothing changed")
    found = changes(board, results[0], run_dir)
    drc = found["drc"]
    if isinstance(drc.get("after"), int):
        if drc["after"] == 0:
            found["drc_text"] = "KiCad's design check: no errors."
        else:
            new = f"{_plural(drc['new'], 'new error')}" if drc["new"] else "no new error"
            there = (f"{drc['already_there']} {'was' if drc['already_there'] == 1 else 'were'} already on your board "
                     f"before the run") if drc["already_there"] else ""
            found["drc_text"] = f"KiCad's design check: {new}" + (f"; {there}" if there else "") + "."
    try:
        record = json.loads((run_dir / "run.json").read_text(encoding="utf-8"))
        from ..kfile import sha256_of
        if record.get("input_sha256") and Path(record.get("input") or "").name == board.name \
                and sha256_of(board) != record["input_sha256"]:
            found["details"].append("your board was saved again after this run started: compared with it as it is now")
    except Exception:
        pass
    return found
