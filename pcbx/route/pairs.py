"""
pcbx.route.pairs - a differential pair laid AS A PAIR where v1's routine cannot take it, and the report of a
connection a crystal's keep-out closes (task B-311, the coordinator's D-059; switch V2-ROUTE-PAIR-LEGS).

    results = route_in_legs(router, pair)          # in place of pcbx.route.critical.route_pair(router, pair)
    rows = closed_pads(router, classes); say_closed(router, rows)      # B-317, no switch: the ends HR-SI-06 closes are
                                                   # FOUND and their open connections say the rule (no copper changes)
    rows = hold_under_crystals(router, classes)    # B-311: ... and are held back, so that nothing is laid to them
    report(router)                                 # what was done with each pair, for the caller's result

WHY. pcbx.route.critical.route_pair lays the two nets of a pair with the geometry rules.json solved for the pair's
impedance, and keeps the second net beside the first only where the net has exactly two ends. Two things it cannot do
were measured on the CHECKER's area stickhub_hub (2026-12-07, 24 rows `no path`):
  1. A SOLUTION NO PAD TAKES. On a two-layer board of 1.51 mm, 90 ohm asks 2.195 mm of track with 1.21 mm between -
     the pads the pair ends on are 0.3 and 0.4 mm wide. A track cannot end on a pad it is wider than: beside a
     fine-pitch pin it lies on the neighbours, on a two-pad part it lies on the other pad. `geometry` gives such a
     pair THE WIDTH OF ITS NET CLASS and the clearance of its nets as the gap - the nearest to the target that can be
     laid: with a track of the class width no gap reaches 90 ohm there, and the smallest gap comes nearest. What the
     impedance is with it is computed and SAID (`z_diff_ohm`), with the solution beside it. A pair whose solution its
     pads take is laid with its solution, as v1 lays it.
  2. A PART IN EACH LINE. An ESD diode, a series resistor, a choke: each net has three ends or more, and v1's routine
     keeps nothing beside anything. `stations` matches the ends of the two nets in twos - an end of P with the end of N
     that lies nearest to it: the two pins of the hub, the two pads of the connector, the two parts in the lines - and
     `legs` joins the stations by the shortest tree. EACH LEG IS LAID AS A PAIR, v1's own way: P first, without a via
     where that can be done, then N inside a corridor beside the copper P got for this leg (pcbx.route.critical._corridor:
     width + gap + a few cells; free round its own two ends, where it leaves the pair); where it cannot be kept
     beside, it is laid free, as v1 does. The longest leg first: it needs the most room.
     What is still open after the legs is laid NET BY NET (critical.without_via_first) - as v1's stage lays it in its
     pass of the other nets; an area has no pass after this one. `as_nets` of the report names those nets.
A pair WITHOUT a part in its lines (two ends a net), and one whose ends do not match in twos, is laid by v1's own
routine - with the geometry of 1.: nothing of v1's way is written a second time, and such a pair is laid as it was.

HR-SI-06 (D-059, 2026-12-07): nothing of another net lies under a crystal, and the rule has no exception for a pad
that stands there. A connection whose end is such a pad is NOT LAID and is REPORTED - `closed by HR-SI-06: pad D2.2
inside the keep-out of Y1` (BUILDER-A's words, pcbx.place.crystal.said) - instead of `no path`: it is closed by the
rule, not by the search, and it stays open in the count until the placer has moved the part out (PATH FIRST, SPACE
SECOND). `hold_under_crystals` holds such a pad back the way v1 holds the sense pad of a shunt (Router.held: no search
starts from it or arrives at it), so no search is spent on it either. WHICH PAD: its anchor (the point a track has to
end on) lies inside the crystal's courtyard grown as the rule grows it - on its edge is outside -, the pad's net is
none of the crystal's nets and no ground, and the pad has copper on a layer the keep-out counts on: EVERY layer (the
judge frees the layers beyond a ground plane only by its own plane set; the planes a run hands in free none, N-028 -
v1's Router.keep_out_crystals closes every layer for that reason). A net of one pad needs no track and is not asked.
The same rule is read for the placer by pcbx.place.crystal (BUILDER-A, A-115): where the tree has that module, its
`closes` is the test that decides here too (`_the_placers_reading`).

ONE MORE TRY, NEVER INSTEAD (D-077, 2026-12-08). In the round of an AREA (pcbx.route.confined.route) the pair in
legs is a try of the proof: the plain round is routed first, the round once more with the try on a fresh board, and
the try stands only where fewer connections fail AND KiCad counts no error more (pcbx.area.tries, BUILDER-A). What the
proof is handed, by name, with the try's name `TRY`:
    asks(result) -> [str]      the open rows of a PLAIN round that the try could close, as "<net>: <end> - <end>": the
                               rows of a line of a pair that round laid (`pair_lines` of its result - said while the
                               switch is on) and that no rule closed; [] where there is none - the try is not run
    with routing(): ...        inside it an area's round lays its pairs in legs and holds the closed pads back
                               (`in_a_try()` is what confined asks); OUTSIDE it the round is the plain one, whatever
                               the switch says. The board-level stage lays no pair in legs either way.

    geometry(router, pair) -> {"p", "n", "width_mm", "gap_mm", "laid_as": "its solution" | "the width of its net
                               class", "said", "solution": {"width_mm", "gap_mm", "target_ohm", "z_diff_ohm"},
                               "narrowest_pad_mm", "z_diff_ohm": with the geometry that is laid (None: no stack-up)}
    report(router) -> [{... the keys of geometry (`p` is the line that LED: a second chance of pcbx.route.confined lays the
                        pair again with the line that stayed open in front) ..., "stations": [{"p": [pads], "n": [pads], "at", "apart_mm"}],
                        "legs": [{"between": [a, b], "length_mm", "p": "pair" | "joined" | "open", "n": "beside" |
                                  "free" | "joined" | "open"}], "as_nets": [nets laid one by one afterwards]}]
"""
from __future__ import annotations

import contextlib
import math
from typing import Dict, List, Optional, Sequence, Tuple

from .. import improve
from . import critical as critical_module

SWITCH = "V2-ROUTE-PAIR-LEGS"
TRY = "pair_legs"               # the try's name in the proof's record (D-077: rounds[].tries[].name)
RULED = "placement_infeasible"  # the class of an open row a rule closed (HR-SI-06): no try of the router closes it
CLOSED_BY_CRYSTAL = "closed by HR-SI-06: pad {pad} inside the keep-out of {crystal}"
CLOSED_UNDER_CRYSTAL = ("closed under {crystal}: pad {pad} stands under it on {layers}, and the router keeps every layer under a "
                        "crystal free (HR-SI-06 itself counts {counted})")
FREE_ROUND_AN_END_MM = 2.0      # v1's own (critical.route_pair): the second net is free this far round its own pads
Pt = Tuple[float, float]


# ------------------------------------------------------------------------------------- one more try, never instead (D-077)
_inside = 0                     # how many `routing()` are open: inside one an area's round is laid with the try


@contextlib.contextmanager
def routing():
    """D-077: the round of an area that is routed inside this lays its pairs in legs and holds the pads a rule closes
    back; outside it the round is the plain one, whatever V2-ROUTE-PAIR-LEGS says - a helper is one more try of the
    proof (pcbx.area.tries), never instead of its plain round."""
    global _inside
    _inside += 1
    try:
        yield
    finally:
        _inside -= 1


def in_a_try() -> bool:
    """Is an area's round laid with the pair in legs: the switch is on AND the caller opened `routing()`."""
    return _inside > 0 and bool(improve.on(SWITCH))


def asks(result: Optional[dict]) -> List[str]:
    """D-077: the failing rows of a PLAIN round (the result of pcbx.route.confined.route) that the pair in legs could
    close - the open rows of a line of a pair that round laid (`pair_lines`: said by the round while the switch is
    on) which no rule closed, each as "<net>: <end> - <end>". [] where there is none: the try is not run."""
    found = result or {}
    lines = {net for pair in found.get("pair_lines") or () for net in pair}
    return [f"{row.get('net')}: {' - '.join(str(end) for end in row.get('ends') or ())}"
            for row in found.get("open") or () if row.get("net") in lines and row.get("reason") != RULED]


# --------------------------------------------------------------------------------------------- the geometry that is laid
def _impedance(pair: dict, width: float, gap: float) -> Optional[float]:
    """Zdiff of the pair's own stack-up (the entry of rules.json carries h, er, t and its formula) with another width
    and gap; None where the entry has no stack-up (no reference layer, a board file without one)."""
    from ..rules import impedance
    try:
        h, er, t = float(pair["h_mm"]), float(pair["er"]), float(pair.get("t_mm") or 0.035)
    except (KeyError, TypeError, ValueError):
        return None
    formula = pair.get("formula")
    try:
        if formula == impedance.FORMULAS.get("stripline_zdiff"):
            return round(float(impedance.stripline_zdiff(width, gap, h, t, er)), 2)
        if formula == impedance.FORMULAS.get("microstrip_zdiff"):
            return round(float(impedance.microstrip_zdiff(width, gap, h, t, er)), 2)
    except (ValueError, ZeroDivisionError, OverflowError):
        return None
    return None


def geometry(router, pair: dict) -> dict:
    """The width and the gap this pair is laid with (the module text, 1.)."""
    first, second = pair["p"], pair["n"]
    width, gap = float(pair["width_mm"]), float(pair["gap_mm"])
    pads = [pad for net in (first, second) for pad in router.board.net_pads().get(net, []) if pad.copper_layers]
    narrowest = min((min(float(pad.w), float(pad.h)) for pad in pads), default=None)
    index = router.fields.layer_index
    widths = [float(value) for value in router.parameters(first)["widths"]]
    of_class = widths[index[pair["layer"]]] if pair.get("layer") in index else min(widths)
    out = {"p": first, "n": second, "width_mm": width, "gap_mm": gap, "laid_as": "its solution", "said": "",
           "solution": {"width_mm": width, "gap_mm": gap, "target_ohm": pair.get("target_ohm"), "z_diff_ohm": pair.get("z_diff_ohm")},
           "narrowest_pad_mm": None if narrowest is None else round(narrowest, 4), "z_diff_ohm": pair.get("z_diff_ohm")}
    if narrowest is None or width <= narrowest + 1e-9 or of_class >= width - 1e-9:
        return out                                        # its pads take it (or its class is as wide: v1's own case)
    entry = router.rules_json["nets"].get(first) or {}
    between = max(float(entry.get("clearance_mm") or 0.0), float(router.rules.clearance(first, second)))
    ohm = _impedance(pair, of_class, between)
    target = pair.get("target_ohm")
    out.update(width_mm=of_class, gap_mm=round(between, 4), laid_as="the width of its net class", z_diff_ohm=ohm,
               said=(f"pair {first} / {second}: laid {of_class:g} mm wide with {between:g} mm between the two (the width of its "
                     f"net class, the clearance of its nets), not the {width:g} / {gap:g} mm of its "
                     f"{'?' if target is None else format(float(target), 'g')} ohm solution - a track cannot end on a pad it is "
                     f"wider than, and the narrowest pad of the pair is {narrowest:g} mm"
                     + ("" if ohm is None else f"; with what is laid the pair has {ohm:g} ohm")))
    return out


# --------------------------------------------------------------------------------------------- stations and legs
def _centre(group: dict) -> Optional[Pt]:
    pads = list(group.get("pads") or [])
    if not pads:
        return None
    return (sum(float(pad.pos[0]) for pad in pads) / len(pads), sum(float(pad.pos[1]) for pad in pads) / len(pads))


def stations(router, pair: dict) -> List[dict]:
    """The ends of the two nets matched in twos, nearest first - [{"p": [pad names], "n": [pad names], "p_pad", "n_pad":
    one pad of each (the handle the leg is laid by), "at": the point between the two, "apart_mm"}], in the order of
    their place (x, then y). [] where the two nets do not have the same number of ends, have fewer than two, or an
    end is copper without a pad: then it is no pair of legs, and the caller lays the pair as v1 does."""
    ends = {net: [group for group in router.groups(net)] for net in (pair["p"], pair["n"])}
    first, second = ends[pair["p"]], ends[pair["n"]]
    if len(first) != len(second) or len(first) < 2:
        return []
    centres = {net: [_centre(group) for group in ends[net]] for net in ends}
    if any(point is None for points in centres.values() for point in points):
        return []
    ways = sorted((math.hypot(a[0] - b[0], a[1] - b[1]), i, j)
                  for i, a in enumerate(centres[pair["p"]]) for j, b in enumerate(centres[pair["n"]]))
    taken_p, taken_n, found = set(), set(), []
    for distance, i, j in ways:
        if i in taken_p or j in taken_n:
            continue
        taken_p.add(i)
        taken_n.add(j)
        a, b = centres[pair["p"]][i], centres[pair["n"]][j]
        found.append({"p": sorted(pad.name for pad in first[i]["pads"]), "n": sorted(pad.name for pad in second[j]["pads"]),
                      "p_pad": first[i]["pads"][0], "n_pad": second[j]["pads"][0],
                      "at": (round((a[0] + b[0]) / 2.0, 4), round((a[1] + b[1]) / 2.0, 4)), "apart_mm": round(distance, 4)})
    return sorted(found, key=lambda station: (station["at"], station["p"]))


def legs(found: Sequence[dict]) -> List[Tuple[int, int]]:
    """The stations joined by the shortest tree (Prim's, from the first station; equal lengths by their numbers) -
    [(a, b)] numbers into `found`, THE LONGEST LEG FIRST."""
    count = len(found)
    if count < 2:
        return []

    def length(a: int, b: int) -> float:
        return math.hypot(found[a]["at"][0] - found[b]["at"][0], found[a]["at"][1] - found[b]["at"][1])

    inside, tree = {0}, []
    while len(inside) < count:
        best = min((round(length(a, b), 6), a, b) for a in sorted(inside) for b in range(count) if b not in inside)
        tree.append((best[1], best[2], best[0]))
        inside.add(best[2])
    return [(a, b) for a, b, _length in sorted(tree, key=lambda leg: (-leg[2], leg[0], leg[1]))]


# --------------------------------------------------------------------------------------------- laying
def _joined(group: dict, pad) -> bool:
    return any(member is pad for member in group.get("pads") or ())


def _one(router, net: str, start_pad, end_pad, parameters: dict, closed) -> dict:
    """One connection of `net` FROM THE PAD of one station TO THE PAD of the next - the pair runs through the pad of the
    part in its line, it does not branch off before it: without a via where that can be done, then with (v1's order
    for a fast net). -> Router.connect's answer; {"ok": True, "items": [], "joined": True} where the two pads are one
    piece of copper already."""
    if _joined(router.group_of(net, start_pad), end_pad):
        return {"ok": True, "items": [], "tries": 0, "joined": True}
    sources, targets = router.cells({"items": [start_pad]}), router.cells({"items": [end_pad]})
    done = router.connect(net, sources, targets, parameters, closed=closed, via_cost=critical_module.NO_VIA)
    tries = int(done.get("tries") or 0)
    if not done["ok"]:
        done = router.connect(net, sources, targets, parameters, closed=closed)
        done["tries"] = int(done.get("tries") or 0) + tries
    return done


def route_in_legs(router, pair: dict) -> List[dict]:
    """The two nets of a pair, laid as the module text says: with the geometry its pads take; where a part sits in each
    line, leg by leg as a pair, and what is then open net by net; where the pair has no such part (two ends a net) or
    its ends do not match in twos, by v1's own routine with that geometry - nothing of v1's way is done twice.
    -> [result of P, result of N], each {"net", "connections", "routed", "open", "tries", "reasons", "items"} as
    pcbx.route.critical.route_pair gives them (`router.results` has them too); what was done is kept for `report`."""
    laid = geometry(router, pair)
    if laid["said"]:
        router.log(laid["said"])
    nets = (pair["p"], pair["n"])
    found = stations(router, pair)
    entry = dict(laid, stations=[{"p": station["p"], "n": station["n"], "at": list(station["at"]), "apart_mm": station["apart_mm"]}
                                 for station in found], legs=[], as_nets=[])
    router.__dict__.setdefault("pair_reports", []).append(entry)
    as_laid = dict(pair, width_mm=laid["width_mm"], gap_mm=laid["gap_mm"])
    if len(found) < 3:                                    # no part in the lines: v1's routine is the pair routine
        return critical_module.route_pair(router, as_laid)
    index = router.fields.layer_index
    before = {net: max(0, len(router.groups(net)) - 1) for net in nets}
    items: Dict[str, List[object]] = {net: [] for net in nets}
    reasons: Dict[str, List[str]] = {net: [] for net in nets}
    tries = {net: 0 for net in nets}
    width, gap = float(laid["width_mm"]), float(laid["gap_mm"])
    parameters = {}
    for net in nets:
        own = dict(router.parameters(net))
        widths = list(own["widths"])
        if pair.get("layer") in index:
            layer = index[pair["layer"]]
            widths[layer] = max(width, float(widths[layer]))      # never below the class width (HR-MFG-02, as v1's routine)
            width = widths[layer]
        own["widths"] = widths
        parameters[net] = own
    for a, b in legs(found):
        row = {"between": [found[a]["p"][0], found[b]["p"][0]], "p": "open", "n": "open",
               "length_mm": round(math.hypot(found[a]["at"][0] - found[b]["at"][0], found[a]["at"][1] - found[b]["at"][1]), 4)}
        first = _one(router, pair["p"], found[a]["p_pad"], found[b]["p_pad"], parameters[pair["p"]], None)
        tries[pair["p"]] += int(first.get("tries") or 0)
        if first["ok"]:
            items[pair["p"]] += list(first["items"])
            row["p"] = "joined" if first.get("joined") else "pair"
        else:
            reasons[pair["p"]].append(f"{found[b]['p'][0]}: {first['reason']}")
        beside = [item for item in first.get("items") or [] if type(item).__name__ == "Track"] if first["ok"] else []
        closed = None
        if beside:
            closed = critical_module._corridor(router, beside, width + gap + critical_module.PAIR_CORRIDOR_CELLS * router.grid.step)
            reach = int(FREE_ROUND_AN_END_MM / router.grid.step)
            for station in (found[a], found[b]):          # free round its own two ends of this leg: there it leaves the pair
                ix, iy = router.grid.cell(*station["n_pad"].pos)
                closed[:, max(0, iy - reach):iy + reach + 1, max(0, ix - reach):ix + reach + 1] = False
        second = _one(router, pair["n"], found[a]["n_pad"], found[b]["n_pad"], parameters[pair["n"]], closed)
        tries[pair["n"]] += int(second.get("tries") or 0)
        kept_beside = bool(second["ok"]) and closed is not None
        if not second["ok"] and closed is not None:       # it cannot be kept beside the first: free, as v1 lays it then
            second = _one(router, pair["n"], found[a]["n_pad"], found[b]["n_pad"], parameters[pair["n"]], None)
            tries[pair["n"]] += int(second.get("tries") or 0)
        if second["ok"]:
            items[pair["n"]] += list(second["items"])
            row["n"] = "joined" if second.get("joined") else ("beside" if kept_beside else "free")
        else:
            reasons[pair["n"]].append(f"{found[b]['n'][0]}: {second['reason']}")
        entry["legs"].append(row)
    results = []
    for net in nets:
        if len(router.groups(net)) > 1:                   # what the legs left open: the net by itself, as v1's stage would
            again = critical_module.without_via_first(router, net, True, parameters[net]["widths"])
            items[net] += list(again.get("items") or [])
            tries[net] += int(again.get("tries") or 0)
            reasons[net] = list(again.get("reasons") or []) or reasons[net]
            entry["as_nets"].append(net)
        left = max(0, len(router.groups(net)) - 1)
        if not left:
            reasons[net] = []
        result = {"net": net, "connections": before[net], "routed": max(0, before[net] - left), "open": min(before[net], left),
                  "tries": tries[net], "reasons": reasons[net], "items": items[net]}
        if net == pair["n"] and any(row["n"] == "beside" for row in entry["legs"]):
            result["beside"] = pair["p"]
        router.results[net] = result
        results.append(result)
    return results


def report(router) -> List[dict]:
    """What `route_in_legs` did with each pair of this router, in the order they were first laid; a pair that was laid
    twice (the second chance of an area takes copper up and lays it again) is told as it was laid LAST."""
    last: Dict[Tuple[str, ...], dict] = {}
    for entry in router.__dict__.get("pair_reports") or []:
        last[tuple(sorted((entry["p"], entry["n"])))] = entry      # (a second chance may have turned the pair round: `p` led)
    return [dict(entry) for entry in last.values()]


# --------------------------------------------------------------------------------------------- HR-SI-06: closed by the rule
def _the_placers_reading():
    """pcbx.place.crystal (BUILDER-A's A-115) where the tree has it: the SAME rule read for the placer - `closes(area,
    allowed, net, anchor, pad_layers, counted_layers)`, `layers_of(board_layers, side)`, `growth_mm()`. Asked from inside
    the functions below, so that one test decides in both places and no package is turned round; None in a tree that
    does not have the module yet - then the lines below are the reading (the same words, the same test)."""
    try:
        from ..place import crystal
    except ImportError:
        return None
    return crystal if all(hasattr(crystal, name) for name in ("closes", "layers_of", "growth_mm")) else None


def crystal_keep_outs(router, classes: Optional[dict]) -> List[dict]:
    """[{"ref", "shape": the courtyard grown as HR-SI-06 grows it, "allowed": the nets that may lie there, "layers": the
    layers the keep-out counts on}] for the crystals of pcbx.classify that stand on the board. THE LAYERS ARE ALL OF
    THEM, on purpose: the judge frees the layers beyond a ground plane only by ITS OWN plane set, and the planes a run
    hands in free none (ACCEPTANCE_NOTES N-028) - v1's Router.keep_out_crystals closes every layer for the same reason."""
    from .. import knowledge
    placer = _the_placers_reading()
    try:
        growth = float(placer.growth_mm()) if placer is not None else float(knowledge.load().hard_param("HR-SI-06", "courtyard_growth_mm"))
    except Exception:
        growth = 0.2
    classes = classes or {}
    ground = set(classes.get("ground_nets") or [])
    found = []
    for entry in classes.get("crystals") or []:
        try:
            footprint = router.board.fp(entry.get("ref"))
            area = footprint.courtyard() if footprint is not None else None
        except Exception:
            footprint, area = None, None
        if area is None or area.is_empty or getattr(footprint, "dnp", False):
            continue
        order = list(router.layers) if footprint.side == "F" else list(reversed(router.layers))
        counted = list(placer.layers_of(list(router.layers), footprint.side)) if placer is not None else order
        found.append({"ref": str(entry.get("ref")), "shape": area.buffer(growth),
                      "allowed": set(entry.get("nets") or []) | ground | {""}, "layers": counted})
    return found


def closed_by_a_crystal(pad, keep_outs: Sequence[dict]) -> Optional[Tuple[str, str]]:
    """(the sentence, the crystal) for a pad no track of its net may end on because it stands under a crystal - None for
    every other pad. See the module text: the pad's ANCHOR inside the grown courtyard (on its edge is outside), its net
    foreign to the crystal. A pad that has copper on no layer of `layers` (a caller that counts fewer than all) gets
    the other sentence: v1's router keeps every layer under a crystal free."""
    from shapely.geometry import Point
    if not pad.net or not pad.copper_layers:
        return None
    placer = _the_placers_reading()
    at = (float(pad.pos[0]), float(pad.pos[1]))
    anchor = Point(at)
    for entry in keep_outs:
        if pad.net in entry["allowed"] or not entry["shape"].contains(anchor):
            continue
        counts = bool(set(pad.copper_layers) & set(entry["layers"]))
        if placer is not None:                            # the placer's own test of the same pad: one reading for both
            counts = bool(placer.closes(entry["shape"], entry["allowed"], pad.net, at, list(pad.copper_layers), list(entry["layers"])))
        if counts:
            return CLOSED_BY_CRYSTAL.format(pad=pad.name, crystal=entry["ref"]), entry["ref"]
        return (CLOSED_UNDER_CRYSTAL.format(pad=pad.name, crystal=entry["ref"], layers=", ".join(pad.copper_layers),
                                            counted=", ".join(entry["layers"])), entry["ref"])
    return None


def closed_pads(router, classes: Optional[dict], nets: Optional[Sequence[str]] = None, is_end=None) -> List[dict]:
    """Every pad of `nets` (None: every net with two pads or more) that a crystal's keep-out closes - FOUND, nothing is
    changed. `is_end(pad)`: only the pads the caller offers to the search (an area: the pads that are ends in it). A pad
    the router holds back already (the sense pad of a shunt) keeps its own reason and is not named.
    -> [{"net", "pad", "crystal", "said"}], by net and pad."""
    keep_outs = crystal_keep_outs(router, classes)
    rows: List[dict] = []
    if not keep_outs:
        return rows
    pads_of = router.board.net_pads()
    wanted = sorted(net for net in (pads_of if nets is None else nets) if net and len(pads_of.get(net, [])) > 1)
    for net in wanted:
        for pad in sorted(pads_of.get(net, []), key=lambda item: item.name):
            if is_end is not None and not is_end(pad):
                continue
            if pad.name in (router.held.get(net) or {}):
                continue
            closing = closed_by_a_crystal(pad, keep_outs)
            if closing is None:
                continue
            said, crystal = closing
            rows.append({"net": net, "pad": pad.name, "crystal": crystal, "said": said})
    return rows


def say_closed(router, rows: Sequence[dict]) -> None:
    """B-317 (D-059's first sentence, no switch, NO COPPER CHANGES): the pads of `closed_pads` are remembered on the router
    - `router.closed_by_rule`: {net: {pad name: its sentence}} - and nothing of the search changes. A connection that
    STAYS OPEN and ends on such a pad then carries the rule's sentence as its reason instead of the search's `no path`:
    pcbx.route.confined's failing rows and pcbx.route.recovery.open_rows read it (`ruled`)."""
    known = router.__dict__.setdefault("closed_by_rule", {})
    for row in rows:
        known.setdefault(row["net"], {})[row["pad"]] = row["said"]


def ruled(router, net: str, ends: Sequence[str]) -> Optional[str]:
    """The rule's sentence for an open connection of `net` between the ends named - where one of them is a pad a
    crystal's keep-out closes (`say_closed`) -, else None. Where BOTH ends are closed: the sentence of each, joined
    by '; ' in the order of the ends (as the rows of the area proof say them, A-115)."""
    known = (getattr(router, "closed_by_rule", None) or {}).get(net) or {}
    return "; ".join(dict.fromkeys(known[name] for name in ends if name in known)) or None


def hold_under_crystals(router, classes: Optional[dict], nets: Optional[Sequence[str]] = None, is_end=None) -> List[dict]:
    """B-311 (behind V2-ROUTE-PAIR-LEGS): every pad of `closed_pads` is HELD BACK with its sentence (Router.held, as v1
    holds the sense pad of a shunt): no search starts from it or arrives at it - the connection is NOT LAID - and the
    caller reports it with that sentence, open in the count. -> the rows of `closed_pads`."""
    rows = closed_pads(router, classes, nets, is_end)
    say_closed(router, rows)
    for row in rows:
        router.held.setdefault(row["net"], {})[row["pad"]] = row["said"]
    if rows:
        router._groups.clear()                            # (the groups are read again without the pads that are held)
    return rows
