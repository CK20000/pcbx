"""
pcbx.checker.checks_misc - ground pours, return vias, manufacturing, route quality: E13, E14, E15, E16
(ACCEPTANCE.md section 6).

    E13  ground pours on signal layers       HR-SI-04
         per ground zone on a layer that also carries signal tracks: (a) zone clearance >= 0.2 mm; (b) filled
         islands below 1.0 mm2: 0; (c) largest distance from a point of the fill (1 mm grid) to a ground via or
         ground pad of the same piece of fill, <= 10 mm
    E14  return via at a layer change        preferences.yaml routing.stitch_via_radius_mm
         per via of a fast net that changes the reference plane: distance to the nearest ground via, <= 1.0 mm
    E15  manufacturing (four items)          HR-MFG-01, HR-MFG-02, HR-MFG-03
         (a) longest continuous run of track narrower than the net's class width, < 2.0 mm; (b) smallest via
         diameter and drill, >= 0.40 / 0.20 mm or the smallest via of the human reference when that is smaller;
         (c) vias whose hole overlaps an SMD pad, <= the human reference; (d) tracks narrower than the minimum of
         the rules in force: 0
    E16  route quality                       preferences.yaml net_classes, the 3 x / 25 mm rule
         per signal net: (a) vias on the net, <= the via budget of its class or the human reference when larger;
         (b) routed length / rectilinear minimum spanning tree of its pads, <= 3.0 - or at most 25 mm over

How the words are read:

  * E13 "a layer that also carries signal tracks": at least one track of a net of a signal class on that layer.
    "Ground via or ground pad of the fill": a via or pad of a ground net whose copper touches that piece of fill.
    An "island" is a piece that none touches (KiCad's own meaning); in (c) such a piece counts as 99 mm away.
  * E14 "reference plane" of a layer: the ground plane layers of the judge input (planes.json) that are its direct
    neighbours (a plane layer is its own reference). A via "changes the reference plane" when the layers on which
    tracks of its net end at it have no reference plane in common - going to a layer without any reference
    included. The distance is centre to centre, to a via of any ground net. Not applicable on a board without a
    ground plane layer. Beside the items the check counts, per net class, the layer changes of ALL signal nets
    and those without a ground via within the limit (`by_class`, not scored).
  * E15 "class width": pcbx.designrules track_width of the net on that layer (the width KiCad lays: custom rule
    or net class); "minimum of the rules in force": its track_width_min. A "continuous run": narrow track pieces
    of one net on one layer that share end points.
  * E16 (a) is an item only for a class with a via budget; the human reference is the value of the same item in
    the human check.json.

An item of a net that is not completely routed has the value None and fails.

A TAB ON ITS OWN POUR (ACCEPTANCE_NOTES N-029, D-413; task K-515) is measured here too, for the gate and for the
engine alike - tab_pad, tab_pads, via_in_pad_of: under the profile's `via_in_pad: tabs` a via of the run may have its
hole on an SMD pad when it is of the pad's own net, the pad's smaller side is at least 3.0 mm (`tab_min_side_mm`) and
the pad lies to at least 0.9 in zone fill of its own net on its layer (HR-MFG-03, pcbx.checker.gate.rule_mfg_03).
E15 is not touched by it: it never asked the profile and counts a result's vias in SMD pads against the human
reference's own count.
"""
from __future__ import annotations

import math
from typing import Dict, List, Mapping, Optional, Tuple, Union

import numpy as np
import shapely
from shapely.geometry import Point
from shapely.ops import unary_union
from shapely.strtree import STRtree

from . import CheckerError, copper, limits
from .checks_place import HUMAN_TOLERANCE
from .context import Context

POUR_CLEARANCE_MIN = float(limits.hard_param("HR-SI-04", "pour_clearance_min_mm"))       # 0.20 mm
ISLAND_AREA_MIN = float(limits.hard_param("HR-SI-04", "island_area_min_mm2"))            # 1.0 mm2
POUR_REACH_MAX = 10.0                                                                    # mm, ACCEPTANCE E13 (c)
GRID = 1.0                                                                               # mm, ACCEPTANCE E13 (c)
FAR = 99.0                                                                               # mm: "no ground via at all"
RETURN_VIA_MAX = float(limits.pref("routing", "stitch_via_radius_mm"))                   # 1.0 mm
VIA_DIAMETER_MIN = float(limits.hard_param("HR-MFG-01", "via_diameter_min_mm"))          # 0.40 mm
VIA_DRILL_MIN = float(limits.hard_param("HR-MFG-01", "via_drill_min_mm"))                # 0.20 mm
NECK_RUN_MAX = float(limits.hard_param("HR-MFG-02", "neck_run_max_mm"))                  # 2.0 mm
DETOUR_MAX = 3.0                                                                         # ACCEPTANCE E16 (b)
DETOUR_SLACK = 25.0                                                                      # mm, ACCEPTANCE E16 (b)
TAB_MIN_SIDE_MM = 3.0                                                                    # mm, ACCEPTANCE_NOTES N-029
TAB_IN_FILL = 0.9                                                                        # share, ACCEPTANCE_NOTES N-029


# --------------------------------------------------------------------------------------------- E13
def signal_layers(context: Context) -> set:
    return {track.layer for track in context.board.tracks if context.is_signal(track.net)}


def pour_findings(context: Context, zone, layer: str, ground_vias: list, ground_pads: list):
    """A ground pour on one layer as E13 and hard rule HR-SI-04 see it: (clearance in force, pieces of the fill,
    [(reach, spot)] per piece, islands, islands below 1.0 mm2). An island is a piece of fill that no ground via
    and no ground pad touches (N-020a)."""
    clearance = zone.clearance if zone.clearance is not None else context.rules.for_net(zone.net, layer).clearance
    pieces = copper._polygons(zone.fill(layer))
    reached = [piece_reach(piece, layer, ground_vias, ground_pads) for piece in pieces]
    islands = [piece for piece, (reach, _spot) in zip(pieces, reached) if reach >= FAR]
    small = [piece for piece in islands if piece.area < ISLAND_AREA_MIN]
    return clearance, pieces, reached, islands, small


def check_e13(context: Context) -> dict:
    name = "ground pours on signal layers"
    ground = context.ground_nets
    carrying = signal_layers(context)
    zones = [zone for zone in context.board.copper_zones if zone.net in ground]
    if not zones:
        return {"name": name, "items": [], "note": "not applicable: the board has no ground zone"}
    ground_vias = [via for via in context.board.vias if via.net in ground]
    ground_pads = [pad for fp in context.board.footprints if not fp.dnp for pad in fp.pads if pad.net in ground]
    labels: Dict[str, int] = {}
    items = []
    for zone in sorted(zones, key=lambda entry: (entry.name or "", entry.net, str(entry.uuid))):
        for layer in zone.layers:
            if layer not in carrying:
                continue
            label = f"{zone.name or zone.net + ' pour'} @ {layer}"
            labels[label] = labels.get(label, 0) + 1
            if labels[label] > 1:
                label = f"{label} #{labels[label]}"
            clearance, pieces, reached, islands, small = pour_findings(context, zone, layer, ground_vias, ground_pads)
            items.append({"item": f"{label} clearance", "value": round(float(clearance), 4), "limit": POUR_CLEARANCE_MIN,
                          "unit": "mm", "pass": bool(clearance >= POUR_CLEARANCE_MIN - 1e-9), "note": "", "kind": "clearance"})
            if not pieces:
                continue
            items.append({"item": f"{label} islands", "value": len(small), "limit": 0, "unit": "islands",
                          "pass": not small, "kind": "islands",
                          "note": f"{len(pieces)} pieces, {len(islands)} without a ground via or pad"
                                  + (f", {len(small)} of them below {ISLAND_AREA_MIN:g} mm2 (the smallest "
                                     f"{min(piece.area for piece in small):.3f} mm2)" if small else "")})
            worst, where = max(reached, key=lambda entry: entry[0])
            items.append({"item": f"{label} stitching", "value": round(worst, 2), "limit": POUR_REACH_MAX, "unit": "mm",
                          "pass": bool(worst <= POUR_REACH_MAX + 1e-9), "kind": "stitching",
                          "note": (f"farthest point of the fill at ({where[0]:.1f}, {where[1]:.1f})" if where else "")
                                  + ("; a piece without a ground via or pad" if worst >= FAR else "")})
    return {"name": name, "items": items, "signal_layers": sorted(carrying, key=context.layers.index)}


def piece_reach(piece, layer: str, vias: list, pads: list) -> Tuple[float, Optional[Tuple[float, float]]]:
    """Largest distance (mm) from a grid point of a piece of fill to a ground via or pad that touches it."""
    x0, y0, x1, y1 = piece.bounds
    xs = np.arange(math.floor(x0 / GRID) * GRID, x1 + GRID, GRID)
    ys = np.arange(math.floor(y0 / GRID) * GRID, y1 + GRID, GRID)
    grid_x, grid_y = np.meshgrid(xs, ys)
    shapely.prepare(piece)
    inside = shapely.intersects_xy(piece, grid_x, grid_y)          # a point on the edge is a point of the fill
    points = np.column_stack([grid_x[inside], grid_y[inside]])
    if not len(points):                                   # a piece narrower than the grid: its middle
        spot = piece.representative_point()
        points = np.array([[spot.x, spot.y]])
    anchors = [(via.x, via.y) for via in vias if layer in via.layers and piece.intersects(via.shape)]
    anchors += [pad.pos for pad in pads if layer in pad.copper_layers and piece.intersects(pad.polygon())]
    if not anchors:
        return FAR, (float(points[0][0]), float(points[0][1]))
    anchors = np.array(anchors, dtype=float)
    nearest = np.full(len(points), np.inf)
    for start in range(0, len(anchors), 256):             # in blocks: points x anchors can be large
        block = anchors[start:start + 256]
        distance = np.hypot(points[:, None, 0] - block[None, :, 0], points[:, None, 1] - block[None, :, 1])
        nearest = np.minimum(nearest, distance.min(axis=1))
    index = int(np.argmax(nearest))
    return float(nearest[index]), (float(points[index][0]), float(points[index][1]))


# --------------------------------------------------------------------------------------------- E14
def references(context: Context, layer: str) -> frozenset:
    """The reference planes of a layer: the ground plane layers beside it; a plane layer is its own reference."""
    planes = set(context.plane_layers)
    if layer in planes:
        return frozenset([layer])
    return frozenset(other for other in context.neighbours(layer) if other in planes)


def via_layers(context: Context, net: str) -> List[Tuple[object, List[str]]]:
    """Every via of a net with the layers on which copper of the net arrives at it: track ends in its land, and
    the layer of an SMD pad it stands in."""
    tracks = context.tracks_of(net)
    ends: Dict[str, list] = {}
    for track in tracks:
        ends.setdefault(track.layer, []).extend([track.start, track.end])
    arrays = {layer: np.array(points, dtype=float) for layer, points in ends.items()}
    pads = [pad for fp in context.board.footprints if not fp.dnp for pad in fp.pads if pad.net == net]
    out = []
    for via in context.vias_of(net):
        joined = set()
        for layer in via.layers:
            points = arrays.get(layer)
            if points is not None and np.any(np.hypot(points[:, 0] - via.x, points[:, 1] - via.y) <= via.size / 2.0 + 1e-6):
                joined.add(layer)
        spot = Point(via.x, via.y)
        for pad in pads:
            if pad.smd and pad.polygon().contains(spot):
                joined.update(layer for layer in pad.copper_layers if layer in via.layers)
        out.append((via, [layer for layer in context.layers if layer in joined]))
    return out


def changes_reference(context: Context, layers: List[str]) -> bool:
    if len(layers) < 2:
        return False
    common = None
    for layer in layers:
        mine = references(context, layer)
        common = mine if common is None else common & mine
    return not common


def check_e14(context: Context) -> dict:
    name = "return via at a layer change"
    if not context.plane_layers:
        return {"name": name, "items": [], "note": "not applicable: the board has no ground plane layer", "by_class": {}}
    ground = context.ground_nets
    ground_vias = np.array([[via.x, via.y] for via in context.board.vias if via.net in ground], dtype=float).reshape(-1, 2)

    def to_ground(via) -> float:
        if not len(ground_vias):
            return FAR
        return float(np.hypot(ground_vias[:, 0] - via.x, ground_vias[:, 1] - via.y).min())

    fast = set(context.fast_nets)
    items = []
    by_class: Dict[str, Dict[str, int]] = {}
    for net in sorted(set(context.signal_nets) | fast):
        counts = by_class.setdefault(context.net_class(net) or "?", {"vias": 0, "change_the_reference": 0,
                                                                     "without_ground_via": 0})
        if net in fast and not context.is_routed(net):
            entry = context.unrouted_item(net, limit=RETURN_VIA_MAX)
            entry["net"] = net
            items.append(entry)
            continue
        for via, layers in via_layers(context, net):
            counts["vias"] += 1
            if not changes_reference(context, layers):
                continue
            counts["change_the_reference"] += 1
            distance = to_ground(via)
            if distance > RETURN_VIA_MAX + 1e-9:
                counts["without_ground_via"] += 1
            if net in fast:
                items.append({"item": f"{net} @ ({via.x:.2f}, {via.y:.2f})", "value": round(min(distance, FAR), 3),
                              "limit": RETURN_VIA_MAX, "unit": "mm", "pass": bool(distance <= RETURN_VIA_MAX + 1e-9),
                              "net": net, "note": " -> ".join(layers) + ("; no ground via on the board" if distance >= FAR else ""),
                              "at": [round(via.x, 3), round(via.y, 3)]})
    return {"name": name, "items": items, "by_class": {key: value for key, value in sorted(by_class.items()) if value["vias"]},
            "plane_layers": list(context.plane_layers)}


# --------------------------------------------------------------------------------------------- E15
def narrow_runs(context: Context, with_tracks: bool = False) -> List[dict]:
    """Runs of track narrower than the class width of their net: [{net, layer, length_mm, pieces, width_mm}].
    with_tracks: each run also has "tracks", its track objects (the gate asks which of them a run laid)."""
    by_key: Dict[Tuple[str, str], list] = {}
    for track in context.board.tracks:
        if not track.net:
            continue
        wanted = context.rules.for_net(track.net, track.layer).track_width
        if track.width < wanted - 1e-6:
            by_key.setdefault((track.net, track.layer), []).append(track)
    runs = []
    for (net, layer), tracks in by_key.items():
        parent = list(range(len(tracks)))

        def find(item: int) -> int:
            while parent[item] != item:
                parent[item] = parent[parent[item]]
                item = parent[item]
            return item

        at: Dict[Tuple[float, float], int] = {}
        for number, track in enumerate(tracks):
            for point in (track.start, track.end):
                key = (round(point[0], 4), round(point[1], 4))
                if key in at:
                    parent[find(number)] = find(at[key])
                else:
                    at[key] = number
        groups: Dict[int, list] = {}
        for number, track in enumerate(tracks):
            groups.setdefault(find(number), []).append(track)
        for members in groups.values():
            runs.append({"net": net, "layer": layer, "length_mm": round(sum(track.length for track in members), 3),
                         "pieces": len(members), "width_mm": min(track.width for track in members),
                         "at": [round(members[0].start[0], 2), round(members[0].start[1], 2)]})
            if with_tracks:
                runs[-1]["tracks"] = list(members)
    return sorted(runs, key=lambda run: -run["length_mm"])


def vias_in_pads(context: Context, with_vias: bool = False) -> List[dict]:
    """Vias whose hole overlaps an SMD pad on a layer the via reaches; each with `centre_inside` and
    `hole_inside` (the two narrower ways of counting a via in a pad). with_vias: each entry also has "via",
    the via object (the gate asks which of them a run laid), and "pads", EVERY such pad the hole overlaps as
    objects, the one that `pad` names first (N-029: the gate asks whether each of them is a tab)."""
    pads = [pad for fp in context.board.footprints if not fp.dnp for pad in fp.pads if pad.smd and pad.copper_layers]
    if not pads:
        return []
    shapes = [pad.polygon() for pad in pads]
    tree = STRtree(shapes)
    found = []
    for via in context.board.vias:
        hole = via.hole()
        hits = [int(hit) for hit in tree.query(hole, predicate="intersects")
                if set(pads[int(hit)].copper_layers) & set(via.layers)]
        if hits:
            pad, shape = pads[hits[0]], shapes[hits[0]]
            found.append({"at": [round(via.x, 3), round(via.y, 3)], "net": via.net, "pad": pad.name,
                          "centre_inside": bool(shape.contains(Point(via.x, via.y))),
                          "hole_inside": bool(shape.contains(hole))})
            if with_vias:
                found[-1]["via"] = via
                found[-1]["pads"] = [pads[hit] for hit in hits]
    return found


# --------------------------------------------------------------------------------------------- a tab on its own pour
def via_in_pad_of(profile) -> Union[bool, str]:
    """The word `via_in_pad` of a manufacturing profile - a mapping that may hold the key (the owner's
    `manufacturing:` of his board file, the design minima of a profile.json, the gate's own profile) or None, a
    profile that says nothing: False (also where nothing is said), True, or "tabs" (ACCEPTANCE_NOTES N-029: a via in
    an SMD pad that is a tab on its own pour - tab_pad). ANY OTHER VALUE IS AN ERROR OF THE PROFILE (CheckerError),
    not 'true': until K-515 the gate and the engine read every word as true."""
    if profile is None:
        return False
    if not isinstance(profile, Mapping):
        raise CheckerError(f"profile: a mapping or None is read for via_in_pad, not {type(profile).__name__} "
                           f"({profile!r})")
    value = profile.get("via_in_pad")
    if value is None or value is False:
        return False
    if value is True:
        return True
    if isinstance(value, str) and value == "tabs":
        return "tabs"
    raise CheckerError(f"profile: via_in_pad is {value!r} - it is false, true or tabs (ACCEPTANCE_NOTES N-029)")


def tab_min_side_of(profile) -> float:
    """`tab_min_side_mm` of a manufacturing profile (a mapping or None): the smaller side a pad must have to be a tab
    - 3.0 mm where the profile says nothing (N-029). A value that is no length above 0 is an error of the profile."""
    value = profile.get("tab_min_side_mm") if isinstance(profile, Mapping) else None
    if value is None:
        return TAB_MIN_SIDE_MM
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value <= 0:
        raise CheckerError(f"profile: tab_min_side_mm is {value!r} - it is a length in mm above 0 "
                           f"(ACCEPTANCE_NOTES N-029: {TAB_MIN_SIDE_MM:g})")
    return float(value)


def net_fill(board, net: str) -> dict:
    """{layer: the zone fill of `net` on that layer} as the board file holds it: zone.fill(layer) of every copper
    zone of the net, as pcbx.checker.copper.CopperGraph reads it. A layer without fill has no entry. Asks KiCad
    nothing and keeps no state."""
    parts: Dict[str, list] = {}
    for zone in board.copper_zones:
        if zone.net == net:
            for layer in zone.layers:
                fill = zone.fill(layer)
                if not fill.is_empty:
                    parts.setdefault(layer, []).append(fill)
    return {layer: unary_union(pieces) if len(pieces) > 1 else pieces[0] for layer, pieces in parts.items()}


def pad_in_fill(pad, fill) -> float:
    """The share of a pad's copper that lies in `fill` - {layer: geometry}, e.g. net_fill of its own net: the smallest
    over the copper layers of the pad, 0.0 where a layer of the pad has no fill. The pad's own outline is measured:
    a via that stands in the pad already takes nothing from it."""
    shares = []
    for layer in pad.copper_layers:
        shape = pad.polygon(layer)
        there = fill.get(layer) if isinstance(fill, Mapping) else None
        if there is None or there.is_empty or shape.is_empty or shape.area <= 0.0:
            return 0.0
        shares.append(float(shape.intersection(there).area / shape.area))
    return min(shares) if shares else 0.0


def _large_enough(pad, min_side_mm: float) -> bool:
    """The half of tab_pad that needs no fill: an SMD pad with a net whose smaller side is at least `min_side_mm`."""
    return bool(pad.smd and pad.net and pad.copper_layers and min(pad.w, pad.h) >= float(min_side_mm) - 1e-9)


def tab_pad(pad, fill, min_side_mm: float = TAB_MIN_SIDE_MM, in_fill: float = TAB_IN_FILL) -> bool:
    """ACCEPTANCE_NOTES N-029 (D-413) - THE ONE MEASURE OF A TAB, for the gate (HR-MFG-03 under `via_in_pad: tabs`)
    and for the engine: an SMD pad with a net whose smaller side is at least `min_side_mm` and that lies to at least
    `in_fill` in `fill` - {layer: the zone fill of the pad's OWN net}, which the caller brings (net_fill; tab_pads
    does it for a whole board). Geometry alone: whether a via may stand in a tab is the caller's question - only a
    via of the pad's own net may (pcbx.checker.gate.rule_mfg_03)."""
    return _large_enough(pad, min_side_mm) and pad_in_fill(pad, fill) >= float(in_fill) - 1e-9


def tab_pads(board, min_side_mm: float = TAB_MIN_SIDE_MM, in_fill: float = TAB_IN_FILL) -> list:
    """The tabs of a board (tab_pad) with the fill the board file holds, parts that are not fitted left out: the pads
    themselves, in the order of the board - two pads of a footprint can carry one number, so ask by the object, not
    by its name. Asks KiCad nothing and keeps no state; a board whose zones are not filled has no tab."""
    fills: Dict[str, dict] = {}
    found = []
    for fp in board.footprints:
        if fp.dnp:
            continue
        for pad in fp.pads:
            if not _large_enough(pad, min_side_mm):          # no tab whatever the fill: none is built for it
                continue
            if pad.net not in fills:
                fills[pad.net] = net_fill(board, pad.net)
            if tab_pad(pad, fills[pad.net], min_side_mm, in_fill):
                found.append(pad)
    return found


def check_e15(context: Context) -> dict:
    name = "manufacturing"
    board = context.board
    items = []
    # (a) narrow runs
    runs = narrow_runs(context)
    longest = runs[0] if runs else None
    total = sum(run["length_mm"] for run in runs)
    by_net: Dict[str, float] = {}
    for run in runs:
        by_net[run["net"]] = round(by_net.get(run["net"], 0.0) + run["length_mm"], 3)
    items.append({"item": "longest run of narrow track", "value": longest["length_mm"] if longest else 0.0,
                  "limit": NECK_RUN_MAX, "unit": "mm", "pass": bool(not longest or longest["length_mm"] < NECK_RUN_MAX),
                  "note": (f"{longest['net']} on {longest['layer']}, {longest['width_mm']:g} mm wide; " if longest else "")
                          + f"{total:.2f} mm of narrow track in {len(runs)} runs",
                  "narrow_mm": round(total, 3), "runs": len(runs),
                  "by_net": dict(sorted(by_net.items(), key=lambda entry: -entry[1])[:12])})
    # (b) the smallest via
    vias = list(board.vias)
    if vias:
        diameter, drill = min(via.size for via in vias), min(via.drill for via in vias)
        limit_d, limit_h, note = VIA_DIAMETER_MIN, VIA_DRILL_MIN, ""
        human_d, human_h = context.human("E15", "smallest via"), context.human("E15", "smallest via", "drill_mm")
        if human_d is not None and float(human_d) < limit_d:
            limit_d, note = float(human_d), f"human reference {float(human_d):g} mm"
        if human_h is not None and float(human_h) < limit_h:
            limit_h = float(human_h)
            note = (note + ", " if note else "human reference ") + f"drill {float(human_h):g} mm"
        items.append({"item": "smallest via", "value": diameter, "limit": limit_d, "unit": "mm", "drill_mm": drill,
                      "limit_drill_mm": limit_h, "pass": bool(diameter >= limit_d - 1e-9 and drill >= limit_h - 1e-9),
                      "note": f"{diameter:g} / {drill:g} mm" + (f"; {note}" if note else ""), "vias": len(vias)})
    else:
        items.append({"item": "smallest via", "value": None, "limit": VIA_DIAMETER_MIN, "unit": "mm", "drill_mm": None,
                      "limit_drill_mm": VIA_DRILL_MIN, "pass": True, "note": "no via on the board", "vias": 0})
    # (c) vias in SMD pads: at most as many as the human reference has
    in_pads = vias_in_pads(context)
    if context.has_reference:
        human = context.human("E15", "vias in SMD pads")
        limit = None if human is None else math.floor(float(human) * HUMAN_TOLERANCE + 1e-9)
        note = "" if human is None else f"human reference {int(human)}"
    else:
        limit, note = len(in_pads), "this is the reference"
    if limit is not None:
        items.append({"item": "vias in SMD pads", "value": len(in_pads), "limit": limit, "unit": "vias",
                      "pass": bool(len(in_pads) <= limit), "note": note,
                      "centres_inside": sum(1 for entry in in_pads if entry["centre_inside"]),
                      "holes_inside": sum(1 for entry in in_pads if entry["hole_inside"]), "where": in_pads[:60]})
    # (d) below the minimum of the rules in force
    below = [track for track in board.tracks if track.net
             and track.width < context.rules.for_net(track.net, track.layer).track_width_min - 1e-6]
    items.append({"item": "tracks below the minimum width", "value": len(below), "limit": 0, "unit": "tracks",
                  "pass": not below,
                  "note": (f"{sum(track.length for track in below):.2f} mm, the narrowest {min(track.width for track in below):g} mm "
                           f"({below[0].net})" if below else "")})
    by_width: Dict[str, dict] = {}
    for track in board.tracks:
        if track.net and track.width < context.rules.for_net(track.net, track.layer).track_width - 1e-6:
            entry = by_width.setdefault(f"{track.width:g}", {"mm": 0.0, "pieces": 0, "longest_piece_mm": 0.0})
            entry["mm"] = round(entry["mm"] + track.length, 3)
            entry["pieces"] += 1
            entry["longest_piece_mm"] = round(max(entry["longest_piece_mm"], track.length), 3)
    return {"name": name, "items": items, "narrow_runs": runs[:40],
            "narrow_by_width": dict(sorted(by_width.items(), key=lambda entry: float(entry[0])))}


# --------------------------------------------------------------------------------------------- E16
def rectilinear_mst(points: List[Tuple[float, float]]) -> float:
    """Length of the rectilinear minimum spanning tree of the points (Prim, Manhattan distances)."""
    if len(points) < 2:
        return 0.0
    xy = np.array(points, dtype=float)
    reached = np.zeros(len(xy), dtype=bool)
    nearest = np.full(len(xy), np.inf)
    reached[0] = True
    last, total = 0, 0.0
    for _step in range(len(xy) - 1):
        distance = np.abs(xy[:, 0] - xy[last, 0]) + np.abs(xy[:, 1] - xy[last, 1])
        nearest = np.where(reached, np.inf, np.minimum(nearest, distance))
        last = int(np.argmin(nearest))
        total += float(nearest[last])
        reached[last] = True
    return total


def check_e16(context: Context) -> dict:
    name = "route quality"
    items = []
    pads_of = context.board.net_pads()
    for net in context.signal_nets:
        class_name = context.net_class(net)
        budget = limits.via_budget(class_name) if class_name else None
        routed = context.is_routed(net)
        if budget is not None:
            item = f"{net} vias"
            limit, note = budget, f"budget of {class_name}"
            human = context.human("E16", item)
            if human is not None and float(human) > limit:
                limit, note = int(float(human)), f"human reference {int(float(human))} (budget {budget})"
            if routed:
                count = len(context.vias_of(net))
                items.append({"item": item, "value": count, "limit": limit, "unit": "vias", "pass": bool(count <= limit),
                              "note": note, "kind": "vias", "net": net})
            else:
                entry = context.unrouted_item(net, limit=limit, unit="vias")
                entry.update(item=item, kind="vias", net=net)
                items.append(entry)
        tree = rectilinear_mst([pad.pos for pad in pads_of.get(net, []) if not pad.fp.dnp])
        if tree <= 1e-6:
            continue
        item = f"{net} detour"
        if not routed:
            entry = context.unrouted_item(net, limit=DETOUR_MAX, unit="ratio")
            entry.update(item=item, kind="detour", net=net)
            items.append(entry)
            continue
        length = sum(track.length for track in context.tracks_of(net))
        ratio = length / tree
        items.append({"item": item, "value": round(ratio, 3), "limit": DETOUR_MAX, "unit": "ratio",
                      "pass": bool(ratio <= DETOUR_MAX + 1e-9 or length - tree <= DETOUR_SLACK + 1e-9),
                      "note": f"{length:.2f} mm routed, tree {tree:.2f} mm"
                              + (f"; {length - tree:.1f} mm over, within the {DETOUR_SLACK:g} mm allowed"
                                 if ratio > DETOUR_MAX and length - tree <= DETOUR_SLACK else ""),
                      "kind": "detour", "net": net, "routed_mm": round(length, 3), "tree_mm": round(tree, 3)})
    return {"name": name, "items": items}


CHECKS = {"E13": check_e13, "E14": check_e14, "E15": check_e15, "E16": check_e16}
