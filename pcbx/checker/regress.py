"""
pcbx.checker.regress - "the output may not be worse than the input": the three no_regress comparisons of the gate.

    compare_opens(before, after)                  -> {"new_open_nets", "closed_nets", "ok", ...}      HR-OUT-02
    compare_errors(before, after)                 -> {"added", "removed", "ok", ...}                  HR-OUT-03
    compare_regions(before_check, after_check, declared=())  -> {"changed", "ok", ...}                HR-SI-08

Why per net, per type and per region (the owner's notes):
  * CASE-001 - an IMU2_CS track cut the 3V3_MCU link; the total of open connections stayed at 76, so nothing
    looked wrong (sources/FC/H743_FC/ROUTING_LESSONS.md:20). Totals hide regressions: opens are compared per net.
  * HR-OUT-03 - the number of DRC errors may not rise "per violation type": two clearance errors fewer do not pay
    for one new short.
  * CASE-024 - a re-route kept every region in one piece but removed a 0.45 mm bridge of the 10 V region and
    5 mm2 of the battery region (sources/FC/H743_FC/FAILURE_LOG.md:115): filled areas are compared, to 0.01 mm2,
    not only piece counts.

Pure functions on plain data: nothing here calls KiCad. The inputs come from pcbx.checker.drc.run() and from
the E12 check (pcbx.checker.checks_current), or are given directly.
"""
from __future__ import annotations

from typing import Dict, Iterable, List, Mapping, Optional, Sequence

from . import limits


# --------------------------------------------------------------------------------------------- opens per net
def opens_of(result) -> Dict[str, int]:
    """Open connections per net out of whatever the caller has:
       - the dict of pcbx.checker.drc.run()                      (key 'unconnected_by_net')
       - a plain {net: count} mapping
       - KiCad's DRC report dict                                 (key 'unconnected_items' holding the list)
       - a list of nets, one entry per open connection."""
    if result is None:
        return {}
    if isinstance(result, Mapping):
        if "unconnected_by_net" in result:
            return {str(net): int(count) for net, count in result["unconnected_by_net"].items() if int(count) > 0}
        if isinstance(result.get("unconnected_items"), list):
            from .drc import opens_by_net
            return opens_by_net(result)
        return {str(net): int(count) for net, count in result.items() if int(count) > 0}
    counts: Dict[str, int] = {}
    for net in result:
        counts[str(net)] = counts.get(str(net), 0) + 1
    return counts


def list_is_cut_off(result) -> bool:
    """Is this a drc.run() result whose list of unconnected items stands at the cap of KiCad's report (499)?"""
    return isinstance(result, Mapping) and bool((result.get("capped") or {}).get("unconnected"))


def opens_from_copper(result) -> Optional[Dict[str, int]]:
    """Open connections per net read from the copper of the filled board of a drc.run() result (N-018: KiCad's
    report lists at most 499 unconnected items; nets beyond that read 0 and "come back" as new opens once a router
    has closed others). None when the result names no filled board that is still there."""
    from pathlib import Path
    path = result.get("filled_board") if isinstance(result, Mapping) else None
    if not path or not Path(str(path)).is_file():
        return None
    from .checks_current import open_connections
    from .context import Context
    return open_connections(Context(path, filled_board=path, drc=dict(result)))


def compare_opens(before, after) -> dict:
    """Compare the open connections of two states PER NET (HR-OUT-02).

    new_open_nets   nets with MORE open connections after than before - a net that was closed and is open now,
                    and also a net that was open and lost a further link (CASE-001: both look the same in the
                    total). Sorted. Any entry makes ok False.
    closed_nets     nets with FEWER open connections after than before (what the step achieved).
    fully_closed_nets   the nets of closed_nets that have no open connection left.
    by_net          {net: [before, after]} for every net whose count changed.
    total_before, total_after, ok
    from            where the counts come from. When one of the two is a drc.run() result whose list is cut off
                    at KiCad's cap (N-018), BOTH states are counted from the copper of their filled boards; when
                    those boards are not there any more the lists are compared as they are and `reliable` is
                    False - a net may then look worse only because the cut-off list did not name it before.
    """
    old, new = opens_of(before), opens_of(after)
    source, reliable = "KiCad's list of unconnected items", True
    if list_is_cut_off(before) or list_is_cut_off(after):
        counted = opens_from_copper(before), opens_from_copper(after)
        if counted[0] is not None and counted[1] is not None:
            old, new = counted
            source = "the copper itself (KiCad's list is cut off at 499: N-018)"
        else:
            source, reliable = "KiCad's list of unconnected items, cut off at 499 (N-018)", False
    worse, better, done, changed = [], [], [], {}
    for net in sorted(set(old) | set(new)):
        b, a = old.get(net, 0), new.get(net, 0)
        if a == b:
            continue
        changed[net] = [b, a]
        if a > b:
            worse.append(net)
        else:
            better.append(net)
            if a == 0:
                done.append(net)
    return {"new_open_nets": worse, "closed_nets": better, "fully_closed_nets": done, "by_net": changed,
            "total_before": sum(old.values()), "total_after": sum(new.values()), "ok": not worse,
            "from": source, "reliable": reliable}


# --------------------------------------------------------------------------------------------- errors per type
def errors_of(result) -> Dict[str, int]:
    """DRC errors per violation type from a drc.run() result (key 'errors_by_type') or a plain {type: count}."""
    if result is None:
        return {}
    if isinstance(result, Mapping) and "errors_by_type" in result:
        result = result["errors_by_type"]
    return {str(kind): int(count) for kind, count in dict(result).items() if int(count) > 0}


def capped_types(state) -> set:
    """Violation types whose count in a drc.run() result (or check.json) is at the cap of KiCad's report."""
    if not isinstance(state, Mapping):
        return set()
    capped = state.get("capped")
    if capped is None and isinstance(state.get("kicad"), Mapping):
        capped = state["kicad"].get("capped")
    return set((capped or {}).get("types") or [])


def compare_errors(before, after, types: Optional[Iterable[str]] = None,
                   not_repeated: Iterable[str] = ()) -> dict:
    """Compare KiCad's DRC errors of two states PER VIOLATION TYPE (HR-OUT-03: pcbx adds no DRC error).

    added      {type: [before, after]} for every type with more errors after than before; any entry makes ok False
    removed    {type: [before, after]} for every type with fewer
    undecided  types whose count is at the cap of KiCad's report before AND after (199, clearance 499: the list
               is cut off, N-018): more or fewer cannot be told from the report. Not counted as added.
    types      when given, only these violation types are compared
    not_repeated  (task K-027) violation types whose count KiCad does not repeat on ONE saved board once the board
               has such errors (pcbx.checker.drc.NOT_REPEATED_TYPES: `invalid_outline` on a malformed outline -
               8, 8, 9, 8, 8, 9 in six checks of one file). Such a type is NOT COMPARED where the state before has
               errors of it already: more or fewer cannot be told from KiCad's own wander. A count that differs
               then stands in
    not_compared  {type: [before, after]} - neither added nor removed, and no reason for ok False. Where the state
               before has NONE of it the type is compared like every other: none repeats (a sound outline counts 0
               in every check), and a result that has some has more. By default nothing is handed in.
    A type at its cap after and below it before has more errors: it is in `added` like any other.
    """
    old, new = errors_of(before), errors_of(after)
    cut_before, cut_after = capped_types(before), capped_types(after)
    wanted = None if types is None else set(types)
    apart = {str(kind) for kind in not_repeated or ()}
    added, removed, undecided, not_compared = {}, {}, [], {}
    for kind in sorted(set(old) | set(new)):
        if wanted is not None and kind not in wanted:
            continue
        b, a = old.get(kind, 0), new.get(kind, 0)
        if kind in apart and b > 0:
            if a != b:
                not_compared[kind] = [b, a]
        elif kind in cut_before and kind in cut_after:
            undecided.append(kind)
        elif a > b:
            added[kind] = [b, a]
        elif a < b:
            removed[kind] = [b, a]
    return {"added": added, "removed": removed, "undecided": undecided, "not_compared": not_compared,
            "total_before": sum(old.values()), "total_after": sum(new.values()),
            "new_errors": sum(a - b for b, a in added.values()), "ok": not added}


# --------------------------------------------------------------------------------------------- supply regions
def region_key(net: str, layer: str) -> str:
    return f"{net} @ {layer}"


def regions_of(check) -> Dict[str, dict]:
    """The supply regions of an E12 result, by key '<net> @ <layer>'.

    Accepts the whole check.json dict, the E12 check dict, a list of region dicts or a {key: region} mapping.
    A region is {"net", "layer", "pieces", "area_mm2", "pads": [names], "vias": [ids], "zones": [names]}
    (what pcbx.checker.checks_current writes into the E12 entry under "regions")."""
    if check is None:
        return {}
    regions = None
    if isinstance(check, Mapping):
        if "checks" in check:
            for entry in check["checks"]:
                if entry.get("id") == "E12":
                    regions = entry.get("regions", [])
                    break
            else:
                regions = []
        elif "regions" in check:
            regions = check["regions"]
        elif check and all(isinstance(value, Mapping) and "pieces" in value for value in check.values()):
            regions = list(check.values())
        else:
            regions = []
    else:
        regions = list(check)
    out: Dict[str, dict] = {}
    for region in regions:
        key = region.get("key") or region_key(region.get("net", ""), region.get("layer", ""))
        out[key] = region
    return out


def _declared(region: dict, key: str, declared: Sequence) -> bool:
    net, layer = region.get("net", ""), region.get("layer", "")
    zones = set(region.get("zones", []) or []) | set(region.get("zone_uuids", []) or [])
    for entry in declared:
        if isinstance(entry, (tuple, list)) and len(entry) == 2:
            if entry[0] == net and entry[1] == layer:
                return True
            continue
        if entry in (key, net, f"{net}|{layer}") or entry in zones:
            return True
    return False


def compare_regions(before_check, after_check, declared: Iterable = (), area_tolerance_mm2: Optional[float] = None) -> dict:
    """Compare the supply regions on the power layers of two states (HR-SI-08).

    A region is the filled copper of one supply net on one power layer, as KiCad filled it. It is CHANGED when it
    has another number of pieces, lost a pad or a via it held, or its filled area differs by more than
    0.01 mm2 (hard rule HR-SI-08, area_tolerance_mm2), or when it appeared or disappeared.

    declared   the regions the step was MEANT to change: region keys '<net> @ <layer>', net names, (net, layer)
               pairs or zone names. A declared region may change its area and its pads and vias.
               More pieces than before is never allowed, declared or not: a rail stays one connected piece.

    Returns {"changed": [{"region", "net", "layer", "what": [text], "pieces": [b, a], "area_mm2": [b, a],
                          "pads_lost": [...], "vias_lost": [...], "declared": bool, "blocking": bool}],
             "ok": bool, "regions_before": n, "regions_after": n, "area_tolerance_mm2": 0.01}
    """
    tolerance = (limits.hard_param("HR-SI-08", "area_tolerance_mm2") if area_tolerance_mm2 is None
                 else area_tolerance_mm2)
    declared = list(declared or ())
    old, new = regions_of(before_check), regions_of(after_check)
    changed: List[dict] = []
    for key in sorted(set(old) | set(new)):
        b, a = old.get(key), new.get(key)
        region = a or b
        entry = {"region": key, "net": region.get("net", ""), "layer": region.get("layer", ""), "what": [],
                 "pieces": [b.get("pieces") if b else None, a.get("pieces") if a else None],
                 "area_mm2": [round(b.get("area_mm2", 0.0), 4) if b else None,
                              round(a.get("area_mm2", 0.0), 4) if a else None],
                 "pads_lost": [], "vias_lost": []}
        more_pieces = False
        if b is None:
            entry["what"].append(f"new region: {a.get('pieces')} piece(s), {a.get('area_mm2', 0.0):.2f} mm2")
            more_pieces = (a.get("pieces") or 0) > 1
            if a.get("islands") is not None:
                entry["islands"] = [None, int(a["islands"])]
        elif a is None:
            entry["what"].append(f"region gone (was {b.get('pieces')} piece(s), {b.get('area_mm2', 0.0):.2f} mm2)")
            entry["pads_lost"] = sorted(b.get("pads", []) or [])
            entry["vias_lost"] = sorted(b.get("vias", []) or [])
        else:
            pieces_b, pieces_a = int(b.get("pieces") or 0), int(a.get("pieces") or 0)
            if pieces_a != pieces_b:
                entry["what"].append(f"pieces {pieces_b} -> {pieces_a}")
                more_pieces = pieces_a > pieces_b
            area_b, area_a = float(b.get("area_mm2") or 0.0), float(a.get("area_mm2") or 0.0)
            if abs(area_a - area_b) > tolerance + 1e-9:
                entry["what"].append(f"area {area_b:.2f} -> {area_a:.2f} mm2 ({area_a - area_b:+.2f})")
            if a.get("islands") is not None and b.get("islands") is not None:
                entry["islands"] = [int(b["islands"]), int(a["islands"])]
                if int(a["islands"]) > int(b["islands"]):
                    entry["what"].append(f"islands (pieces that hold no pad and no via of the net) "
                                         f"{b['islands']} -> {a['islands']}")
            entry["pads_lost"] = sorted(set(b.get("pads", []) or []) - set(a.get("pads", []) or []))
            entry["vias_lost"] = sorted(set(b.get("vias", []) or []) - set(a.get("vias", []) or []))
            if entry["pads_lost"]:
                entry["what"].append(f"{len(entry['pads_lost'])} pad(s) no longer in the region: "
                                     + ", ".join(entry["pads_lost"][:4]))
            if entry["vias_lost"]:
                entry["what"].append(f"{len(entry['vias_lost'])} via(s) no longer in the region")
        if not entry["what"]:
            continue
        lands = [int(side.get("lands_alone") or 0) if side else None for side in (b, a)]
        if any(lands):
            # N-023q: pieces that are nothing but the land of a via or pad of the net - not among "pieces"
            entry["lands_alone"] = lands
            entry["lands_alone_mm2"] = [float(side.get("lands_alone_mm2") or 0.0) if side else None for side in (b, a)]
        bars = [int(side.get("spokes_alone") or 0) if side else None for side in (b, a)]
        if any(bars):
            # N-023s: pieces that are nothing but relief spokes between pads of the net - not among "pieces" either
            entry["spokes_alone"] = bars
            entry["spokes_alone_mm2"] = [float(side.get("spokes_alone_mm2") or 0.0) if side else None for side in (b, a)]
        entry["declared"] = _declared(region, key, declared)
        entry["blocking"] = bool(more_pieces or not entry["declared"])
        changed.append(entry)
    return {"changed": changed, "ok": not any(entry["blocking"] for entry in changed),
            "regions_before": len(old), "regions_after": len(new), "area_tolerance_mm2": tolerance}
