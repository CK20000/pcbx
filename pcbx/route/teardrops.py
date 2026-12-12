"""
pcbx.route.teardrops - the teardrop flags of the pads and vias new signal tracks end on (HR-MFG-04; BUILDER-A).

    done = flag(board, new_tracks, new_vias, classes)
        -> {"pads": [names], "vias": n, "ends": n, "cleared": n, "items": [the pads and vias whose flag was set here]}
    unflag(board, items, new_tracks, classes)    take the flag back where no new signal track ends any more
    is_on(item) -> bool         the pad or via has `(teardrops ... (enabled yes))` in its node
    switch(board, item, on)     set or clear the flag of one pad or via; -> True when the file changed

The rule (knowledge/hard_rules.yaml): pads and vias at the ends of the SIGNAL tracks pcbx lays have their teardrop
flags set with KiCad's defaults (length ratio 0.5, at most 1.0 mm; width ratio 1.0, at most 2.0 mm), so that
KiCad's fill builds the teardrops. Supply nets, ground and switch nodes get none: a new via of such a net keeps
its flag off. pcbx draws no teardrop itself - KiCad does, from the flag, when it fills the zones.

What is at an end, as the judge reads it (pcbx.checker.gate.rule_mfg_04): a via of the track's net whose land
holds the end point on a layer the via spans - any via of the net, also one the input brought; else a pad of the
net with copper on the track's layer whose shape covers the end point.

Only the nodes of the board model are edited (pcbx.sexpr): what KiCad needs is the flag in the file.
"""
from __future__ import annotations

import math
from typing import Dict, Iterable, List

from shapely.geometry import Point

from .. import knowledge, sexpr

SIGNAL_CLASSES = ("gate_drive", "current_sense", "analog", "clock_crystal", "high_speed", "diff_pair", "slow_digital")
QUIET_CLASSES = ("gnd", "power_rail", "high_current", "switch_node")       # these get no teardrop


def parameters() -> List[list]:
    """The children of a `(teardrops ...)` node as KiCad 9 writes them, with the values of HR-MFG-04."""
    value = {"best_length_ratio": 0.5, "max_length_mm": 1.0, "best_width_ratio": 1.0, "max_width_mm": 2.0}
    try:
        for key in value:
            value[key] = float(knowledge.load().hard_param("HR-MFG-04", key))
    except Exception:                                       # the defaults above are KiCad's own
        pass
    return [["best_length_ratio", value["best_length_ratio"]], ["max_length", value["max_length_mm"]],
            ["best_width_ratio", value["best_width_ratio"]], ["max_width", value["max_width_mm"]],
            ["curved_edges", "no"], ["filter_ratio", 0.9], ["enabled", "yes"], ["allow_two_segments", "yes"],
            ["prefer_zone_connections", "yes"]]


def is_on(item) -> bool:
    node = getattr(item, "node", None)
    tear = node.child("teardrops") if node is not None else None
    enabled = tear.child("enabled") if tear is not None else None
    return enabled is not None and str(enabled.value()).lower() in ("yes", "true")


def switch(board, item, on: bool = True) -> bool:
    """Set (or clear) the teardrop flag of a pad or via in its node. A `(teardrops ...)` node that is there keeps
    its other values. -> True when something was written."""
    node = item.node
    existing = node.child("teardrops")
    if is_on(item) == bool(on):
        return False
    if existing is not None:
        enabled = existing.child("enabled")
        if enabled is not None:
            enabled.set_atoms("yes" if on else "no")
        elif on:
            existing.set("enabled", "yes")
        return True
    if not on:
        return False
    style, newline = board.doc.style, board.doc.newline
    # in front of the uuid, where KiCad writes it; the white space of that child is the indentation of this node's children
    index, lead = len(node.items), None
    for position, child in enumerate(node.items):
        if isinstance(child, sexpr.Node) and child.head in ("uuid", "tstamp"):
            index, lead = position, node.ws[position]
            break
    if lead is None or newline not in lead:
        level = 3 if type(item).__name__ == "Pad" else 2
    else:
        level = lead.split(newline)[-1].count(style) if style else 2
    child = sexpr.build(["teardrops"] + parameters(), indent=level, style=style, newline=newline)
    node.insert(index, child, newline + style * level)
    return True


def flag(board, new_tracks: Iterable[object], new_vias: Iterable[object], classes: dict) -> dict:
    """HR-MFG-04 on the copper a run laid: the flag on every pad and via a new signal track ends on; off on every new
    via of a supply, ground or switch-node net. `classes` = classes.json (the class of every net)."""
    nets = (classes or {}).get("nets", {})

    def kind(net: str) -> str:
        return (nets.get(net) or {}).get("class") or ""

    done = {"pads": [], "vias": 0, "ends": 0, "cleared": 0, "items": []}
    for item in ends(board, new_tracks, classes):
        done["ends"] += 1
        if switch(board, item, True):
            done["items"].append(item)
            if type(item).__name__ == "Pad":
                done["pads"].append(item.name)
            else:
                done["vias"] += 1
    for via in new_vias:
        if kind(via.net) in QUIET_CLASSES and switch(board, via, False):
            done["cleared"] += 1
    done["pads"] = sorted(set(done["pads"]))
    return done


def ends(board, new_tracks: Iterable[object], classes: dict) -> List[object]:
    """The pads and vias the ends of the new SIGNAL tracks lie on, one entry per end (an item can come twice)."""
    nets = (classes or {}).get("nets", {})
    vias_of: Dict[str, List[object]] = {}
    for via in board.vias:
        vias_of.setdefault(via.net, []).append(via)
    pads_of = board.net_pads()
    found: List[object] = []
    for track in new_tracks:
        if ((nets.get(track.net) or {}).get("class") or "") not in SIGNAL_CLASSES:
            continue
        for end in (track.start, track.end):
            for via in vias_of.get(track.net, []):
                if track.layer in via.layers and math.hypot(end[0] - via.x, end[1] - via.y) <= via.size / 2.0 + 1e-6:
                    found.append(via)
                    break
            else:
                spot = Point(end)
                for pad in pads_of.get(track.net, []):
                    if track.layer in pad.copper_layers and pad.polygon().covers(spot):
                        found.append(pad)
                        break
    return found


def unflag(board, items: Iterable[object], new_tracks: Iterable[object], classes: dict) -> List[object]:
    """Of the pads and vias whose flag `flag` set (`items`), those no new signal track ends on any more lose the
    `(teardrops ...)` node again - copper was taken off after the flags were written. -> the items that keep it."""
    needed = {id(item) for item in ends(board, new_tracks, classes)}
    kept = []
    for item in items:
        if id(item) in needed:
            kept.append(item)
            continue
        node = getattr(item, "node", None)
        tear = node.child("teardrops") if node is not None else None
        if tear is not None:
            node.remove(tear)
    return kept
