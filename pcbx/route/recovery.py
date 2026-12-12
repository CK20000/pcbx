"""
pcbx.route.recovery - what the router does about a connection it could not make, and what it writes down
(task B-304; HR-OUT-04, knowledge/recovery.yaml).

    blocker = blocker_class(router, net, reason)           one of the classes of recovery.yaml
    first, second = fixes(blocker)                         the two cheapest steps of its recipe: (name, cost, needs)
    summary = recover(router, base, nets=None, run=None, time_left=None)
                                                           the retry list at the end: again, with a neck, with rip-up
    rows = open_rows(router, classes, tries, connectivity) one row per open connection for open_nets.csv
    log_open(run, router, classes, tries, connectivity)    the same rows written through pcbx.run.Run.open_net
    read = cuts(router, rows)                              B-336: the cut of the open rows a nudge could answer

Steps the engine applies itself: `rip_up_reroute` / `reroute_hemming_net` (pcbx.route.ripup), `neck_down` (leave a pad
at the minimum width for at most 2 mm - HR-MFG-02 - and widen after), a plain retry once other nets have moved. Every
neck is a row of deviations.csv (kind `neck`, the width, the nominal width, the step). A step marked `needs: user`,
`needs: placer` or `needs: profile` in recovery.yaml is NEVER applied here: it appears as a proposed fix in
open_nets.csv, and `apply_step` refuses it.

THE GROUP RIP-UP (task B-329, switch V2-ROUTE-GROUP-RIPUP; `_group_ripups`, before the nets of a pass are answered one by
one): the retry list answers each open net ALONE - `ripup.rip_and_reroute` takes what lies across its way up, lays the
net and lays the blockers again, and keeps that only where fewer connections of THAT net and its blockers are open. A
blocker that cannot be laid again is then one connection lost for one won: undone - for every net it boxes in, one
after the other (the floor, 2026-12-10: end_boxed_in is 539 open rows; video_4layer.route with a backend took 25 of its
26 rip-ups back). With the switch the open nets of a pass are first grouped by the FIRST rippable net across their
way (`ripup.blockers`, one search a net); a group of two or more has its turn, the largest first: its blocker is taken
up ONCE, the group's nets are laid - the shortest first - and the blocker again (`ripup.rip_group`), kept only where
fewer connections of ALL these nets are open, else the board is as it was. The bound is work: GROUP_NETS_MOST nets
asked and GROUPS_A_PASS groups tried in a pass, no group twice the same way; the list's own clock is read between two
attempts, never inside one. Each attempt is a row of the summary (`group_ripups`) and a line of the log; a kept one
is a row of `ripped` too (`group`: its nets). The switch is asked where two or more nets wait - the grouping costs
a search a net, which a run with the switch off does not pay.

THE CUT OF AN OPEN ROW (task B-336; no switch - a reading, no copper): the confined route says of every connection it
leaves open WHERE room is missing (`hemmed_by`, `at`, `layer`, `needed_mm`, `room_mm` - swarm/INTERFACES.md B.6), and
pcbx.nudge answers exactly that. The board-level stage said a class and a sentence only. `cuts(router, rows)` reads the
same for the rows of `open_rows` whose class is end_boxed_in or short_of_room: the WIDEST way between the two pieces of
the net on every layer both have copper on (pcbx.power.room.throat on the router's own fields, within CUT_REACH_MM of
the two ends) - its narrowest place is the cut, and what stands on both sides of it is named as the nudge takes it
(`part:<ref>`, `net:<name>`, `hole`, `edge`, `keepout`, `region:<net>`). Where the two pieces share no layer there (a
pad on each side of the board) an end_boxed_in row is read OUT OF THE END that is shut in: the widest way from it to
CUT_REACH_MM away on a layer of its own (the cut then names that end: `end`). The bound is work: the CUTS_MOST nearest
rows.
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
GROUP_RIPUP = "V2-ROUTE-GROUP-RIPUP"                       # B-329: one blocker taken up once for all the nets it boxes in
GROUPS_A_PASS = 4                                          # ASSUMED: groups tried in one pass of the retry list
GROUP_NETS_MOST = 40                                       # ASSUMED: open nets asked for their blocker in one pass (a search each)
CUT_CLASSES = ("end_boxed_in", "short_of_room")            # B-336: the classes of an open row whose cut the stage names
CUTS_MOST = 40                                             # ASSUMED: open rows asked for their cut in one run, the nearest first
CUT_REACH_MM = 5.0                                         # ASSUMED: the cut is looked for this far round the two ends (and as far
#                                                            as their gap is wide): the place a nudge can answer lies between them
CUT_NAMES = 4                                              # what stands at the cut, nearest first: at most this many names
CUT_FACTS = ("open_cuts", "open_cuts_read")                # run.json's keys of the reading. It is of the OWN router's board the
#                                                            judge accepted: a run that ends on another board has none of them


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
    if text.startswith("closed by HR-SI-06") or text.startswith("closed under "):     # B-311 / D-059: the pad stands under a
        return "placement_infeasible"                      # crystal - the part has to move, no route can help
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
    and, only where a group rip-up was made (B-329, V2-ROUTE-GROUP-RIPUP - the module text), "group_ripups": [{"for",
    "took_up", "kept", "open_before", "open_after"}]; a kept one is in "ripped" as {"for": its first net, "nets", "open",
    "group": all its nets}.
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
    grouped: set = set()                                   # B-329: the groups that had their turn, (blocker, its nets)
    for _pass in range(passes):
        waiting = [net for net, result in router.results.items() if result.get("open") and (nets is None or net in nets)]
        if not waiting:
            break
        progress = False
        if len(waiting) >= 2 and _group_ripups(router, base, waiting, summary, grouped, time_left, run, stage):
            progress = True                                # B-329 (V2-ROUTE-GROUP-RIPUP): a group's blocker was taken up once
            waiting = [net for net in waiting if (router.results.get(net) or {}).get("open")]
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


def _group_ripups(router, base, waiting: Sequence[str], summary: dict, grouped: set,
                  time_left: Optional[Callable[[], float]] = None, run=None, stage: str = "route") -> int:
    """B-329 (the module text; switch V2-ROUTE-GROUP-RIPUP, asked here - where two or more nets wait): the open nets of a
    pass grouped by the first rippable net across their way, and that net taken up ONCE for a group of two or more.
    `grouped`: the caller's set of the groups that had their turn - none is tried twice the same way.
    -> how many attempts were kept (the summary has every attempt: `group_ripups`; a kept one in `ripped` too)."""
    from .. import improve
    if len(waiting) < 2 or not improve.on(GROUP_RIPUP):
        return 0
    behind: Dict[str, List[str]] = {}                      # the blocker -> the open nets it is the first blocker of
    asked = 0
    for net in waiting:
        if asked >= GROUP_NETS_MOST or (time_left is not None and time_left() <= 0):
            break
        reason = ((router.results.get(net) or {}).get("reasons") or [""])[0]
        if blocker_class(router, net, reason) == "power_no_corridor":
            continue                                       # no track can be that wide: nothing a rip-up cures
        asked += 1
        first = ripup_module.blockers(router, net, base, limit=1)
        if first:
            behind.setdefault(first[0], []).append(net)
    pads = router.board.net_pads()

    def span(net: str) -> float:
        xs = [pad.pos[0] for pad in pads.get(net, [])]
        ys = [pad.pos[1] for pad in pads.get(net, [])]
        return (max(xs) - min(xs)) + (max(ys) - min(ys)) if xs else 0.0

    groups = sorted(((blocker, sorted(members, key=lambda name: (span(name), name))) for blocker, members in behind.items()
                     if len(members) >= 2), key=lambda entry: (-len(entry[1]), entry[0]))
    groups = [(blocker, members) for blocker, members in groups if (blocker, tuple(members)) not in grouped]
    kept = 0
    for blocker, members in groups[:GROUPS_A_PASS]:
        if time_left is not None and time_left() <= 0:
            break
        grouped.add((blocker, tuple(members)))
        still = [net for net in members if (router.results.get(net) or {}).get("open")]
        if len(still) < 2:
            continue                                       # an earlier group of this pass joined them: no group is left
        done = ripup_module.rip_group(router, still, [blocker], base)
        for net in still:
            summary["tries"][net] = summary["tries"].get(net, 0) + 1
            if net not in summary["tried"]:
                summary["tried"].append(net)
        row = {"for": list(still), "took_up": list(done["took_up"]), "kept": bool(done["kept"]),
               "open_before": done["open_before"], "open_after": done["open_after"]}
        summary.setdefault("group_ripups", []).append(row)
        if done["kept"]:
            kept += 1
            summary["ripped"].append({"for": still[0], "nets": list(done["took_up"]), "open": [done["open_before"], done["open_after"]],
                                      "group": list(still)})
            for net in still:
                if not (router.results.get(net) or {}).get("open") and net not in summary["closed"]:
                    summary["closed"].append(net)
        if run is not None and hasattr(run, "log"):
            run.log(f"retry list: {blocker} lies first across the way of {len(still)} open nets ({', '.join(still[:6])}) - taken up "
                    f"once for all of them, they were laid first and it again: "
                    + (f"{done['open_before']} -> {done['open_after']} connections open, kept" if done["kept"] else
                       f"not kept ({done['reason'] or 'nothing could be taken up'})") + f" ({GROUP_RIPUP})")
    return kept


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
    from . import pairs as pairs_module                   # (asked here: pcbx.route.pairs is built on modules that read this one)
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
            waiting = (held.get(entry["a"]) or held.get(entry["b"])                  # B-317: or an end a crystal's keep-out
                       or pairs_module.ruled(router, net, [entry["a"], entry["b"]]))   # closes - the rule's sentence (D-059)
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


def cuts(router, rows: Sequence[dict], most: int = CUTS_MOST, names: int = CUT_NAMES) -> dict:
    """B-336 - THE CUT OF AN OPEN ROW OF THE BOARD-LEVEL STAGE (module text). For every row of `rows` (`open_rows`) whose
    class is one of CUT_CLASSES, the nearest first and at most `most` of them:
        row["cut"] = {"hemmed_by": [name, ...] nearest first, "at": [x, y], "layer", "needed_mm", "room_mm"}
    - the keys of an open row of the confined route. WHERE THE TWO PIECES SHARE NO LAYER near the gap (a pad on each
    side of the board) and the class is end_boxed_in, the cut is the narrowest place on the widest way OUT of the end
    that is shut in tighter, on a layer of its own (`_way_out`: to the rim of CUT_REACH_MM round it), and the cut says
    which end: "end". A row gets NO cut, and the reason is counted, where the router holds its two ends in one piece
    (KiCad's fill parts them: no room is missing), where an end is not in the router's pieces (a pad it holds back),
    where no way joins the pieces and no end is shut in, and where the widest way fits the track after all (room is not
    what is missing).
    A READING: nothing is laid, taken or moved - the router's own book of forced cells is put back as it was. Ask it
    only of a board that IS the router's (its fields are that board's copper).
    -> {"asked": rows of the classes, "named": rows that got a cut, "out_of_an_end": those of them read out of one
        end, "left_out": rows past `most`, "no_cut": {why: n}}"""
    from ..power import room as room_module
    asked = sorted((row for row in rows if row.get("blocker_class") in CUT_CLASSES),
                   key=lambda row: (float(row.get("gap_mm") or 0.0), str(row.get("net")), str(row.get("end_a")), str(row.get("end_b"))))
    account = {"asked": len(asked), "named": 0, "out_of_an_end": 0, "left_out": max(0, len(asked) - int(most)), "no_cut": {}}
    if not asked:
        return account
    forced = set(router.forced)                            # Router.cells books every end as a place to start or end
    pieces: Dict[str, list] = {}
    try:
        for row in asked[:int(most)]:
            try:
                why, cut = _cut_of(router, room_module, row, pieces, int(names))
            except Exception as error:                     # the explanation must not cost the result
                why, cut = f"could not be read ({type(error).__name__})", None
            if cut is None:
                account["no_cut"][why] = account["no_cut"].get(why, 0) + 1
            else:
                row["cut"] = cut
                account["named"] += 1
                account["out_of_an_end"] += 1 if "end" in cut else 0
    finally:
        router.forced.clear()
        router.forced.update(forced)
    account["no_cut"] = dict(sorted(account["no_cut"].items()))
    return account


def _spots(group: dict, name: str, shared) -> List[Tuple[float, float]]:
    """Where the end of an open row called `name` stands in a piece of the router: the pad's or via's centre, both ends
    of a track."""
    found: List[Tuple[float, float]] = []
    for item in group["items"]:
        if _name(item, shared) != name:
            continue
        kind = type(item).__name__
        if kind == "Pad":
            found.append((float(item.pos[0]), float(item.pos[1])))
        elif kind == "Via":
            found.append((float(item.x), float(item.y)))
        elif kind == "Track":
            found += [(float(item.start[0]), float(item.start[1])), (float(item.end[0]), float(item.end[1]))]
    return found


def _cut_of(router, room_module, row: dict, pieces: Dict[str, list], names: int) -> Tuple[str, Optional[dict]]:
    """(why there is none, the cut) of one open row - `cuts`. `pieces`: {net: (the router's groups with the names of
    their items, the pad names several pads share)}, kept from row to row of a net."""
    import numpy as np
    net = row["net"]
    if net not in pieces:
        counts: Dict[str, int] = {}
        for pad in router.board.net_pads().get(net, []):
            counts[pad.name] = counts.get(pad.name, 0) + 1
        shared = frozenset(name for name, count in counts.items() if count > 1)
        pieces[net] = ([(group, {_name(item, shared) for item in group["items"]}) for group in router.groups(net)], shared)
    groups, shared = pieces[net]
    first = next((group for group, known in groups if row["end_a"] in known), None)
    second = next((group for group, known in groups if row["end_b"] in known), None)
    if first is None or second is None:
        return "an end is not in the router's own pieces", None
    if first is second:
        return "the router holds both ends in one piece: KiCad's fill parts them, no room is missing", None
    spots = _spots(first, row["end_a"], shared) + _spots(second, row["end_b"], shared)
    reach = max(CUT_REACH_MM, float(row.get("gap_mm") or 0.0))
    window = router.grid.window(min(x for x, _y in spots) - reach, min(y for _x, y in spots) - reach,
                                max(x for x, _y in spots) + reach, max(y for _x, y in spots) + reach)
    if window is None:
        return "its ends lie outside the router's grid", None
    iy0, iy1, ix0, ix1 = window
    allowed = np.zeros(router.grid.shape, dtype=bool)
    allowed[iy0:iy1, ix0:ix1] = True
    parameters = router.parameters(net)
    clearance = float(parameters["clearance"])
    ours, theirs = router.cells(first), router.cells(second)
    best = None
    for number, layer in enumerate(router.layers):
        if layer not in parameters["allowed"]:
            continue
        starts = sorted({(key[1], key[2]) for key in ours if key[0] == number and iy0 <= key[1] < iy1 and ix0 <= key[2] < ix1})
        goals = sorted({(key[1], key[2]) for key in theirs if key[0] == number and iy0 <= key[1] < iy1 and ix0 <= key[2] < ix1})
        if not starts or not goals:
            continue
        half = float(parameters["widths"][number]) / 2.0
        found = room_module.throat(router.fields, router.board, net, number, clearance, half, starts, goals, allowed=allowed,
                                   most=names)
        if found is None:
            continue
        if best is None or (found["room_half_mm"] if found["room_half_mm"] is not None else float("inf")) > \
                (best["room_half_mm"] if best["room_half_mm"] is not None else float("inf")):
            best = found                                   # the layer on which the widest way is widest (confined._cut)
    shut = None
    if best is None and row.get("blocker_class") == "end_boxed_in":
        # the two pieces share no layer near the gap (a pad on each side of the board): the class says an END is shut
        # in - the cut is then the narrowest place on the widest way OUT of that end on a layer of its own
        ways = [(name, _way_out(router, room_module, net, cells, _spots(group, name, shared), parameters, names))
                for name, group, cells in ((row["end_a"], first, ours), (row["end_b"], second, theirs))]
        closed = [(found["room_half_mm"], name, found) for name, found in ways if found is not None and not found["open"]]
        if closed:
            _room, shut, best = min(closed, key=lambda entry: (entry[0], entry[1]))      # the end that is shut in tighter
        elif any(found is not None for _name_, found in ways):
            return "the widest way out of each end fits the track: room is not what is missing", None
    if best is None:
        return "its two pieces share no layer near the gap, or no way joins them there", None
    if best["open"]:
        return "the widest way between its pieces fits the track: room is not what is missing", None
    cut = {"hemmed_by": list(best["between"]), "at": best["at"], "layer": best["layer"],
           "needed_mm": best["needed_mm"], "room_mm": best["room_mm"]}
    if shut is not None:
        cut["end"] = shut                                  # (one key more than the confined route's: WHICH end is shut in)
    return "", cut


def _way_out(router, room_module, net: str, cells: dict, spots: Sequence[Tuple[float, float]], parameters: dict,
             names: int) -> Optional[dict]:
    """The widest way OUT of an end of a net: from the copper of its piece near the end to the rim of a window of
    CUT_REACH_MM round it, on every allowed layer the piece has copper on - the layer on which it is widest
    (pcbx.power.room.throat's answer: its narrowest place, the room there, what stands on both sides). None: the piece
    itself reaches the rim on a layer (the end is not shut in there), or it has no copper in the window."""
    import numpy as np
    if not spots:
        return None
    window = router.grid.window(min(x for x, _y in spots) - CUT_REACH_MM, min(y for _x, y in spots) - CUT_REACH_MM,
                                max(x for x, _y in spots) + CUT_REACH_MM, max(y for _x, y in spots) + CUT_REACH_MM)
    if window is None:
        return None
    iy0, iy1, ix0, ix1 = window
    if iy1 - iy0 < 3 or ix1 - ix0 < 3:
        return None
    allowed = np.zeros(router.grid.shape, dtype=bool)
    allowed[iy0:iy1, ix0:ix1] = True
    rim = sorted({(iy, ix) for iy in (iy0, iy1 - 1) for ix in range(ix0, ix1)}
                 | {(iy, ix) for ix in (ix0, ix1 - 1) for iy in range(iy0, iy1)})
    on_the_rim = set(rim)
    clearance = float(parameters["clearance"])
    best = None
    for number, layer in enumerate(router.layers):
        if layer not in parameters["allowed"]:
            continue
        starts = sorted({(key[1], key[2]) for key in cells if key[0] == number and iy0 <= key[1] < iy1 and ix0 <= key[2] < ix1})
        if not starts:
            continue
        if any(cell in on_the_rim for cell in starts):
            return None                                    # its own copper leads out of the window on this layer
        half = float(parameters["widths"][number]) / 2.0
        found = room_module.throat(router.fields, router.board, net, number, clearance, half, starts, rim, allowed=allowed,
                                   most=names)
        if found is None or found["at"] is None:
            continue
        if best is None or found["room_half_mm"] > best["room_half_mm"]:
            best = found
    return best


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
