"""
pcbx.route.recovery - what the router does about a connection it could not make, and what it writes down
(task B-304; HR-OUT-04, knowledge/recovery.yaml).

    blocker = blocker_class(router, net, reason)           one of the classes of recovery.yaml
    first, second = fixes(blocker)                         the two cheapest steps of its recipe: (name, cost, needs)
    summary = recover(router, base, nets=None, run=None, time_left=None)
                                                           the retry list at the end: again, with a neck, with rip-up
    rows = open_rows(router, classes, tries, connectivity) one row per open connection for open_nets.csv
    log_open(run, router, classes, tries, connectivity)    the same rows written through pcbx.run.Run.open_net

Steps the engine applies itself: `rip_up_reroute` / `reroute_hemming_net` (pcbx.route.ripup), `neck_down` (leave a pad
at the minimum width for at most 2 mm - HR-MFG-02 - and widen after), a plain retry once other nets have moved. Every
neck is a row of deviations.csv (kind `neck`, the width, the nominal width, the step). A step marked `needs: user`,
`needs: placer` or `needs: profile` in recovery.yaml is NEVER applied here: it appears as a proposed fix in
open_nets.csv, and `apply_step` refuses it.
"""
from __future__ import annotations

import math
from typing import Callable, Dict, List, Optional, Sequence, Tuple

from .. import knowledge
from . import power as power_module
from . import ripup as ripup_module

APPLIED_HERE = ("rip_up_reroute", "reroute_hemming_net", "neck_down")
NOT_A_FIX = ("leave_open_and_log", "leave_rest_and_log", "stop_and_report", "self_test")
NECK_LENGTH_MM = 2.0
# task B-367, behind pcbx.improve.on("L-763") (off by default): the nets a routing backend left open are asked once,
# plainly, before the retry list takes anything up (`_ask_first`)
ASK_FIRST = "L-763"
LEFT_BY_A_BACKEND = "no path: left open by the backend"    # what pcbx.route.run._through_backend says of such a net


class RecoveryError(ValueError):
    pass


def recipes() -> dict:
    return knowledge.load().recovery


def blocker_class(router, net: str, reason: str) -> str:
    """The class of recovery.yaml that the reason of a failed connection belongs to."""
    text = reason or ""
    if text.startswith("open after KiCad's fill"):         # copper of the net is there; a pour that was to join it is cut
        has_pour = any(zone.net == net for zone in router.board.copper_zones)
        return "cuts_ground_pour" if has_pour else "tool_fault"
    if text.startswith("sense line of shunt"):             # held back for its pair: the parts are too far apart for one
        return "placement_infeasible"
    if text.startswith(TAKEN_OFF):                         # laid, then refused by the judge: the rule says what was missing
        for rule, name in GATE_CLASS:
            if rule in text:
                return name
        return "short_of_room"
    if "wider than a track can be" in text:
        return "power_no_corridor"
    if "pour_cut" in text or "pour_squeezed" in text:     # ... or would leave a pad less of its pour than its current needs
        return "cuts_ground_pour"
    if "exact check: region" in text:
        return "splits_power_region"
    if "exact check" in text:
        return "short_of_room"                             # a path was found; what it lacks is room, by a known amount
    if "no copper of" in text:
        return "no_via_site_reachable"
    if "no path" in text:
        return "end_boxed_in" if _boxed_in(router, net) else "ends_free_no_path"
    return "ends_free_no_path"


def _boxed_in(router, net: str, area_mm2: float = 4.0) -> bool:
    """Is one end of the net shut in: the free cells it can reach on its own layers are a small island without a via
    site?"""
    from scipy import ndimage
    parameters = router.parameters(net)
    free = router.fields.passable(net, [width / 2.0 for width in parameters["widths"]], parameters["clearance"], 0.0, parameters["allowed"])
    vias = router.fields.via_ok(net, parameters["via"][0], parameters["via"][1], parameters["clearance"], 0.0, router.in_pad)
    cell = router.grid.step ** 2
    for group in router.groups(net):
        for (layer, iy, ix) in list(router.cells(group))[:1]:
            reach = int(8.0 / router.grid.step)
            y0, x0 = max(0, iy - reach), max(0, ix - reach)
            window = free[layer, y0:iy + reach + 1, x0:ix + reach + 1].astype(bool).copy()
            window[iy - y0, ix - x0] = True
            labels, _count = ndimage.label(window)
            island = labels == labels[iy - y0, ix - x0]
            touches_border = island[0, :].any() or island[-1, :].any() or island[:, 0].any() or island[:, -1].any()
            if not touches_border and island.sum() * cell < area_mm2 and not (island & (vias[y0:iy + reach + 1, x0:ix + reach + 1] != 0)).any():
                return True
    return False


def fixes(blocker: str) -> List[Tuple[str, float, Optional[str]]]:
    """The two cheapest steps of the recipe of a blocker class: [(name, cost, needs), (name, cost, needs)]."""
    steps = [step for step in recipes()["recipes"].get(blocker, []) if step["do"] not in NOT_A_FIX]
    steps = sorted(steps, key=lambda step: (float(step["cost"]), int(step.get("step", 0))))
    if len(steps) < 2:
        steps += [step for step in recipes()["recipes"].get(blocker, []) if step["do"] in NOT_A_FIX]
    steps = (steps + steps)[:2] if steps else [{"do": "leave_open_and_log", "cost": 0}] * 2
    return [(step["do"], float(step["cost"]), step.get("needs")) for step in steps]


def apply_step(router, base, net: str, step: str) -> dict:
    """Apply one recovery step to a net. Steps that need the user, the placer or another manufacturing profile are
    refused - they are proposals, never actions of the router."""
    known = {entry["do"]: entry for entries in recipes()["recipes"].values() for entry in entries}
    if step in known and known[step].get("needs"):
        raise RecoveryError(f"step '{step}' needs: {known[step]['needs']} - it is proposed in open_nets.csv, not applied")
    if step not in APPLIED_HERE:
        raise RecoveryError(f"step '{step}' is not one the router applies itself ({', '.join(APPLIED_HERE)})")
    if step == "neck_down":
        return neck_down(router, net)
    limits = recipes()["limits"]
    return ripup_module.rip_and_reroute(router, net, base, depth=int(limits.get("rip_up_depth_max", 6)))


def neck_down(router, net: str) -> dict:
    """Leave the pads of the open ends at the minimum width for at most 2 mm, then join the ends of the necks at the
    nominal width. -> {"ok", "necks": [tracks], "items"}"""
    parameters = router.parameters(net)
    nominal = parameters["widths"]
    entry = router.rules_json["nets"].get(net) or {}
    least = [float(entry["stub_width_mm"][layer]) if entry.get("stub_width_mm") else
             max(float(router.rules.for_net(net, layer).track_width_min or 0.0), 0.1) for layer in router.layers]
    if not any(low < wide - 1e-9 for low, wide in zip(least, nominal)):
        return {"ok": False, "necks": [], "items": [], "reason": "the net is already laid at its minimum width"}
    start = len(router.laid)
    escaped: Dict[int, dict] = {}
    groups = router.groups(net)
    for group in groups:
        if len(group["items"]) != 1 or not group["pads"]:
            continue                                       # only a pad that is still alone gets a neck
        pad = group["pads"][0]
        width = min(least[router.fields.layer_index[layer]] for layer in pad.copper_layers if layer in router.fields.layer_index)
        cells = power_module.neck_escape(router, net, pad, {"width_mm": width, "length_mm": NECK_LENGTH_MM}, nominal)
        if cells:
            escaped[id(group)] = cells
    necks = [item for item in router.laid[start:] if type(item).__name__ == "Track"]
    if not escaped:
        return {"ok": False, "necks": [], "items": [], "reason": "no pad of the net can leave by a neck"}
    result = router.route_net(net)
    return {"ok": result["open"] == 0, "necks": necks, "items": router.laid[start:], "reason": "; ".join(result["reasons"][:1])}


# --------------------------------------------------------------------------------------------- the retry list
def recover(router, base, nets: Optional[Sequence[str]] = None, run=None, time_left: Optional[Callable[[], float]] = None,
            stage: str = "route") -> dict:
    """The nets that are still open, again: a plain retry (other nets have moved), a neck at the pads, rip-up of what
    lies across the way. `retry_passes_at_end` passes (recovery.yaml). -> {"tried", "closed", "necks", "ripped", "tries"}
    B-367 (L-763, off by default): nets that have only a backend's sentence are asked once before the passes (`_ask_first`)
    and not asked again in them while no rip-up has been kept since."""
    limits = recipes()["limits"]
    passes = int(limits.get("retry_passes_at_end", 2))
    per_net = int(limits.get("rip_ups_per_net_max", 3))
    depth = int(limits.get("rip_up_depth_max", 6))
    summary = {"tried": [], "closed": [], "necks": 0, "ripped": [], "tries": {}}
    rips: Dict[str, int] = {}
    asked = _ask_first(router, nets, summary, time_left, run)    # B-367 (L-763): {} unless a backend left nets open
    if asked is None:
        return summary                                     # the clock ended the asking
    for _pass in range(passes):
        waiting = [net for net, result in router.results.items() if result.get("open") and (nets is None or net in nets)]
        if not waiting:
            break
        progress = False
        for net in waiting:
            if time_left is not None and time_left() <= 0:
                return summary
            reason = (router.results[net].get("reasons") or [""])[0]
            blocker = blocker_class(router, net, reason)
            if blocker == "power_no_corridor":
                continue                                   # no track can be that wide: the row in open_nets.csv says what would help
            summary["tries"][net] = summary["tries"].get(net, 0) + 1
            if net not in summary["tried"]:
                summary["tried"].append(net)
            before = router.results[net]["open"]
            if asked.get(net) == len(summary["ripped"]):   # B-367 (L-763): asked behind the backend and no rip-up kept since -
                result = router.results[net]               #    the board has only gained copper: the same question
            else:
                result = router.route_net(net)             # 1. again: what was in the way may be gone
                if net in asked:
                    asked[net] = len(summary["ripped"])
            if result["open"] and blocker in ("short_of_room", "end_boxed_in"):
                necked = neck_down(router, net)            # 2. a neck at the pad
                for track in necked["necks"]:
                    summary["necks"] += 1
                    if run is not None:
                        nominal = router.parameters(net)["widths"][router.fields.layer_index[track.layer]]
                        run.deviation(stage, net, "neck", item=track.uuid, other=track.layer, value=track.width, limit=nominal,
                                      reason=f"no room for {nominal:g} mm at the pad: {track.length:.2f} mm at the minimum width",
                                      recovery_step="neck_down")
                result = router.results.get(net, result)
            if router.results[net]["open"] and rips.get(net, 0) < per_net:
                rips[net] = rips.get(net, 0) + 1           # 3. take up what lies across the way
                ripped = ripup_module.rip_and_reroute(router, net, base, depth=depth)
                if ripped["kept"]:
                    summary["ripped"].append({"for": net, "nets": ripped["ripped"], "open": [ripped["open_before"], ripped["open_after"]]})
            if router.results[net]["open"] < before:
                progress = True
            if not router.results[net]["open"]:
                summary["closed"].append(net)
        if not progress:
            break
    return summary


def _ask_first(router, nets: Optional[Sequence[str]], summary: dict, time_left: Optional[Callable[[], float]] = None,
               run=None) -> Optional[Dict[str, int]]:
    """Task B-367, behind pcbx.improve.on("L-763") (off by default): the nets a routing backend left open are asked ONCE,
    plainly, short ones first, BEFORE the retry list takes anything up.

    Behind a backend the stage calls `recover` and nothing else (pcbx.route.run): a net the backend left open has its
    sentence 'left open by the backend' and has never been asked by this router - and `recover` does for each open net
    at once again -> a neck -> a rip-up, in the order the nets were written down. A first ask takes seconds, a rip-up
    with its putting back half a minute (video_4layer.route with fastroute, 2026-12-06: 2.6 s and 27 s; in 874 s the list
    reached 55 of 164 nets, took 25 of its 26 rip-ups back and never asked 109 nets, 77 of whose 235 connections had
    both ends free). With the own backend this does not arise: Router.route_all has asked every net, short ones first,
    before the list starts - there no net has the backend's sentence, the switch is not asked and nothing is different.

    The order is that of Router.route_all (the span of the pads, then the name). What is asked here is counted as a
    try of the net and stands in summary["tried"] / ["closed"]. In the passes such a net is not asked 'again' while
    no rip-up has been kept since its last ask: until then the board has only gained copper and the question is the
    same; its neck and its rip-up come as ever.
    -> {net: how many rip-ups were kept when it was last asked} ({} where nothing was asked); None when the clock ended
    the asking."""
    first = [net for net, result in router.results.items() if result.get("open") and (nets is None or net in nets)
             and str((result.get("reasons") or [""])[0]).startswith(LEFT_BY_A_BACKEND)]
    if not first:
        return {}
    from .. import improve
    if not improve.on(ASK_FIRST):
        return {}
    pads = router.board.net_pads()

    def span(net: str) -> float:
        xs = [pad.pos[0] for pad in pads.get(net, [])]
        ys = [pad.pos[1] for pad in pads.get(net, [])]
        return (max(xs) - min(xs)) + (max(ys) - min(ys)) if xs else 0.0

    asked: Dict[str, int] = {}
    closed = 0
    for net in sorted(first, key=lambda name: (span(name), name)):
        if time_left is not None and time_left() <= 0:
            asked = None
            break
        summary["tries"][net] = summary["tries"].get(net, 0) + 1
        if net not in summary["tried"]:
            summary["tried"].append(net)
        result = router.route_net(net)
        asked[net] = len(summary["ripped"])
        if not result["open"]:
            summary["closed"].append(net)
            closed += 1
    if run is not None and hasattr(run, "log"):
        reached = len(first) if asked is not None else sum(1 for net in first if net in summary["tried"])
        run.log(f"retry list: {reached} of the {len(first)} nets the backend left open were asked once, short ones first, before "
                f"anything is taken up ({ASK_FIRST}): {closed} joined"
                + ("" if asked is not None else " - the clock ended the asking"))
    return asked


# --------------------------------------------------------------------------------------------- open_nets.csv
NOT_TRIED = "not routed: the run ended before this net was tried"
TAKEN_OFF = "taken off again"                              # "... : <rule id> <what the judge found>" (pcbx.route.run)
# the blocker class of copper the judge refused, by the hard rule it broke (first match)
GATE_CLASS = (("HR-OUT-02", "cuts_ground_pour"), ("HR-SI-08", "splits_power_region"), ("HR-SI-01", "reference_missing"),
              ("HR-SI-02", "reference_missing"), ("HR-PWR-01", "power_no_corridor"), ("HR-SI-03", "ends_free_no_path"),
              ("HR-SI-06", "ends_free_no_path"), ("HR-SI-07", "ends_free_no_path"), ("HR-PWR-02", "order_reversed"),
              ("HR-MFG-03", "no_via_site_reachable"), ("HR-MFG-05", "no_via_site_reachable"))
JOINED_BUT_OPEN = "open after KiCad's fill: the router had joined this net, the fill of the result does not"


def open_rows(router, classes: Optional[dict] = None, tries: Optional[Dict[str, int]] = None, connectivity=None,
              reasons: Optional[Dict[str, str]] = None) -> List[dict]:
    """One row per connection that is open on the board as it is: net, class, gap_mm, end_a, end_b, layer_a, layer_b,
    blocker_class, blocker, fix_1, fix_1_cost, fix_2, fix_2_cost, tries (INTERFACES 5.6). The connections come from
    `connectivity` (pcbx.route.connectivity.Connectivity of the board KiCad filled last - the count that goes into
    run.json, N-018), else from the connectivity the router was made with, else from the groups of the router.
    `reasons`: {net: text} for nets the router has no result for (not asked for, out of time)."""
    rows: List[dict] = []
    nets = (classes or {}).get("nets", {})
    tries = tries or {}
    reasons = reasons or {}
    names = [net for net, pads in router.board.net_pads().items() if net and len(pads) > 1]
    if connectivity is not None:
        names = [net for net in connectivity.by_net() if net]
    for net in sorted(names):
        opens = _opens(router, net, connectivity)
        if not opens:
            continue
        result = router.results.get(net) or {}
        if result.get("reasons"):
            reason = result["reasons"][0]
        elif net in reasons:
            reason = reasons[net]
        elif result:                                       # the router has a result without a reason: it counted the net as joined
            reason = JOINED_BUT_OPEN
        else:
            reason = NOT_TRIED
        blocker = blocker_class(router, net, reason)
        first, second = fixes(blocker)
        held = getattr(router, "held", {}).get(net) or {}
        for entry in opens:
            why, kind, one, two = reason, blocker, first, second
            waiting = held.get(entry["a"]) or held.get(entry["b"])
            if waiting:                                    # a pad the router holds back (a Kelvin sense line): its own reason
                why, kind = waiting, blocker_class(router, net, waiting)
                one, two = fixes(kind)
            rows.append({"net": net, "class": nets.get(net, {}).get("class", ""), "gap_mm": round(entry["gap_mm"], 3),
                         "end_a": entry["a"], "end_b": entry["b"], "layer_a": entry["layer_a"], "layer_b": entry["layer_b"],
                         "blocker_class": kind, "blocker": why, "fix_1": _fix_text(one), "fix_1_cost": one[1],
                         "fix_2": _fix_text(two), "fix_2_cost": two[1], "tries": int(tries.get(net, result.get("tries", 0) or 0))})
    return rows


def _fix_text(fix: Tuple[str, float, Optional[str]]) -> str:
    return fix[0] + (f" (needs: {fix[2]})" if fix[2] else "")


def _name(item, shared=frozenset()) -> str:
    """The name of an end of an open connection. `shared`: pad names that several pads of the net carry (the shell
    pads of a connector all have one number) - such a pad is named with its place, or two open connections between
    them are one and the same row of open_nets.csv (public_rp2040_minimal, 2026-12-02: 'J3.6 - J3.6' twice, 39 rows
    for 40 open connections; Run.open_net keeps one row for a pair of end names)."""
    kind = type(item).__name__
    if kind == "Pad":
        return f"{item.name} at ({item.pos[0]:g}, {item.pos[1]:g})" if item.name in shared else item.name
    if kind == "Via":
        return f"via ({item.x:g}, {item.y:g})"
    if kind == "Track":
        return f"track end ({item.end[0]:g}, {item.end[1]:g})"
    return str(item)[:40]


def _opens(router, net: str, connectivity=None) -> List[dict]:
    connectivity = connectivity if connectivity is not None else router.connectivity
    counts: Dict[str, int] = {}
    for pad in router.board.net_pads().get(net, []):
        counts[pad.name] = counts.get(pad.name, 0) + 1
    shared = frozenset(name for name, count in counts.items() if count > 1)
    if connectivity is not None:
        found = []
        for entry in connectivity.opens(net):
            found.append({"a": _name(entry["a"], shared), "b": _name(entry["b"], shared),
                          "layer_a": entry.get("layer_a") or "", "layer_b": entry.get("layer_b") or "",
                          "gap_mm": float(entry.get("gap_mm") or 0.0)})
        return found
    groups = router.groups(net)
    found = []
    for group in groups[1:]:
        best = None
        for pad in group["pads"]:
            for other in groups[0]["pads"]:
                gap = math.hypot(pad.pos[0] - other.pos[0], pad.pos[1] - other.pos[1])
                if best is None or gap < best[0]:
                    best = (gap, other, pad)
        if best:
            found.append({"a": _name(best[1], shared), "b": _name(best[2], shared), "layer_a": best[1].copper_layers[0],
                          "layer_b": best[2].copper_layers[0], "gap_mm": best[0]})
    return found


def log_open(run, router, classes: Optional[dict] = None, tries: Optional[Dict[str, int]] = None, connectivity=None,
             reasons: Optional[Dict[str, str]] = None) -> List[dict]:
    """Write the rows of open_rows through the run (HR-OUT-04: every open connection has its row, blocker class and
    two fixes). -> the rows"""
    rows = open_rows(router, classes, tries, connectivity=connectivity, reasons=reasons)
    for row in rows:
        run.open_net(row["net"], row["class"], row["gap_mm"], row["end_a"], row["end_b"], row["layer_a"], row["layer_b"],
                     row["blocker_class"], row["blocker"], row["fix_1"], row["fix_1_cost"], row["fix_2"], row["fix_2_cost"],
                     tries=row["tries"])
    return rows
