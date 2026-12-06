"""
pcbx.route.backends._necks - what a supply zone still carries once a router's vias stand in it (BUILDER-B; a
helper of the adoption gate `_adopt.py`, task B-312).

The owner's rule (HR-SI-08 as refined on 2026-12-01, ACCEPTANCE_NOTES N-023): a via of another net may pass through
a supply region when the region stays one piece, keeps its pads and vias, and "its narrowest part still carries
its net's current". Two measurements on KiCad's own fills, both pure geometry (no KiCad call here):

    region_necks(...)   N-023b (5) with the blame of N-023c. For every piece of a region's fill that is the ONLY way
                        between two or more sides of its net (pcbx.route.connectivity: taken out, the net falls
                        apart), each side with the current that has to cross - the smaller sum of the pad currents
                        on either side, at most the net's current (N-011 / N-016; `pcbx.rules.pad_amps`):
                          (a) the copper that reaches the side: what crosses rings of 0.03 ... 0.6 mm round its
                              pads and vias (the spokes of a thermal relief add up);
                          (b) the widest way through the fill to the other sides that carry current.
                        Both against the IPC-2152 width of rules.json for that current (`pcbx.rules.width_for`).
                        A neck below its width is INHERITED when the same neck - the same pads, vias and track
                        ends - is as narrow (to 0.01 mm) on the fill of the input: the designer's own outline. It
                        BREAKS the rule when new copper of another net bounds it; that copper is named, and only
                        that (the vias at the narrowest place, found again after their antipads are given back,
                        so that a second fence behind the first is named in the same round).
    between(...)        N-023f (6) "no cut": the copper a zone lost between the two fills outside the antipads of
                        the run's vias of other nets (land + zone clearance, grown by the zone's minimum thickness -
                        the thin webs KiCad prunes), and the new copper that stands between two parts of the
                        zone: the fence that cut a part off or parted the fill in two. The lost copper is
                        counted in connected parts (N-023p): a part nowhere wider than 0.01 mm is a seam of
                        the file and no copper, a part of at most the tolerance (0.1 mm2) is a pocket between
                        antipads - reported -, a part above it is a cut.

The measure mirrors the judge's (pcbx/checker/checks_current.py: sides_of_piece, ring_neck, fill_groups,
widest_way, pinch; rings 0.03 ... 0.6 mm) so that the gate of the backends and the engine's gate call the same
copper a neck. The judge is CHECKER-V's and is not imported: this module must not depend on the checker's inside.
"""
from __future__ import annotations

import math
from typing import Callable, Dict, List, Optional, Sequence, Set, Tuple

import shapely
from shapely.geometry import LineString, Point
from shapely.ops import nearest_points, unary_union

from ... import rules as rules_module
from ._thermals import _polygons

RINGS = (0.03, 0.1, 0.2, 0.3, 0.45, 0.6)     # mm from a pad or via: where the copper that reaches it is measured (N-019b)
NECK_TOLERANCE_MM = 0.01                     # N-023b: "not narrower than before (to 0.01 mm)"
NECK_STEPS = 12                              # halvings of the search for the widest way: 2.33 mm -> 0.0006 mm - the
#                                              judge's ruler (the widths that are compared are searched to 0.001 mm,
#                                              ten times finer than the tolerance: ACCEPTANCE_NOTES, "The ruler")
ROUNDS = 6                                   # how often the narrowest place is looked for again after giving copper back
SLACK_MM = 0.1                               # how much further than its antipad an item is still "at" a place
TINY_MM2 = 1e-4                              # slivers of two fills of the same zone that are no copper
SEAM_MM = 0.01                               # N-023p (i): a part of the difference of two fills that is nowhere wider
#                                              than this is a seam of the file, no copper (KiCad writes a piece of
#                                              fill with its holes as one ring, each hole hung on the outline by a
#                                              slit; two fills have different slits)
SLIVER_MM2 = 0.02                            # a lost part smaller than this parts nothing and names nobody
POCKET_SHOWN_MM2 = 0.01                      # a pocket smaller than this is not worth a line in the notes
TOUCH_MM = 0.02                              # two shapes this close share a boundary


# --------------------------------------------------------------------------------------------- the judge's measure
def ring_neck(shape, polygon, others=None) -> Optional[float]:
    """The narrowest total width (mm) of fill that reaches a group of pads and vias: the copper that crosses rings
    round it (the spokes of a thermal relief add up). The rings stay inside the gap to the other sides; None when
    another side is so near that there is no room for a ring."""
    limit = RINGS[-1]
    if others is not None and not others.is_empty:
        limit = min(limit, 0.8 * float(shape.distance(others)))
    distances = [distance for distance in RINGS if distance <= limit]
    if not distances:
        return None
    x0, y0, x1, y1 = shape.bounds
    reach = distances[-1] + 0.5
    local = shapely.clip_by_rect(polygon, x0 - reach, y0 - reach, x1 + reach, y1 + reach)
    if local.is_empty:
        return 0.0
    return float(min(shape.buffer(distance).boundary.intersection(local).length for distance in distances))


def thinned(polygon, width: float) -> list:
    """The parts of a fill where a conductor of `width` has room: the fill drawn in by half that width."""
    return _polygons(polygon.buffer(-width / 2.0))


def joined(parts: Sequence[object], mine, rest, width: float) -> bool:
    """Is one of the parts of a thinned fill reached by both sides? (A side reaches a part when it lies within
    half the width the fill was thinned by.)"""
    grown_mine, grown_rest = mine.buffer(width / 2.0 + 0.05), rest.buffer(width / 2.0 + 0.05)
    return any(part.intersects(grown_mine) and part.intersects(grown_rest) for part in parts)


def widest_way(polygon, mine, rest, below: float, steps: int = NECK_STEPS, at_below: Optional[list] = None) -> float:
    """Width (mm) of the widest way through the fill between two groups of terminals, searched between 0 and
    `below` (`at_below`: the fill already thinned by `below`, when the caller has it)."""
    if joined(thinned(polygon, below) if at_below is None else at_below, mine, rest, below):
        return below
    low, high = 0.0, below
    for _step in range(steps):
        middle = (low + high) / 2.0
        if joined(thinned(polygon, middle), mine, rest, middle):
            low = middle
        else:
            high = middle
    return low


def fill_groups(polygon, shapes: list, width: float) -> List[List[int]]:
    """Which of the shapes are joined by copper at least `width` wide -> lists of indices into `shapes`; a shape
    the thinned fill does not reach at all is in no list (the ring round it measures its own connection)."""
    parts = thinned(polygon, width)
    parent = list(range(len(shapes)))

    def find(item: int) -> int:
        while parent[item] != item:
            parent[item] = parent[parent[item]]
            item = parent[item]
        return item

    seen = set()
    grown = [shape.buffer(width / 2.0 + 0.05) for shape in shapes]
    for part in parts:
        members = [index for index, shape in enumerate(grown) if part.intersects(shape)]
        seen.update(members)
        for other in members[1:]:
            parent[find(other)] = find(members[0])
    groups: Dict[int, List[int]] = {}
    for index in sorted(seen):
        groups.setdefault(find(index), []).append(index)
    return list(groups.values())


def pinch(polygon, mine, rest, width: float) -> Optional[Tuple[float, float]]:
    """Where a fill is narrowest between two groups of terminals: thinned by a little more than its widest way the
    fill falls apart between them; the point half-way between the part that still reaches the one group and the
    part that reaches the other. None when that cannot be told."""
    step = max(0.04, 0.05 * width)
    parts = thinned(polygon, width + step)
    reach = (width + step) / 2.0 + 0.05
    grown_mine, grown_rest = mine.buffer(reach), rest.buffer(reach)
    first = [part for part in parts if part.intersects(grown_mine)]
    second = [part for part in parts if part.intersects(grown_rest)]
    if any(part in second for part in first):
        return None                                          # still joined at this width
    here = unary_union(first) if first else mine
    there = unary_union(second) if second else rest
    if here.is_empty or there.is_empty:
        return None
    a, b = nearest_points(here, there)
    return (a.x + b.x) / 2.0, (a.y + b.y) / 2.0


def first_narrow(polygon, mine, rest, width: float) -> Optional[Tuple[float, float]]:
    """Where the way from one group of terminals FIRST gets narrower than a little more than `width`: the fill is
    thinned until it falls apart; the point half-way between what the group still reaches and the nearest part it
    does not reach (the other group, when nothing else is left). With several narrow places in a row - a fence
    behind a fence - this is the first one as seen from the group, where `pinch` would name a place in the middle
    with no fence near it. None when the group still reaches the other one at this width."""
    step = max(0.04, 0.05 * width)
    parts = thinned(polygon, width + step)
    reach = (width + step) / 2.0 + 0.05
    grown_mine, grown_rest = mine.buffer(reach), rest.buffer(reach)
    first = [part for part in parts if part.intersects(grown_mine)]
    if any(part.intersects(grown_rest) for part in first):
        return None
    others = [part for part in parts if not part.intersects(grown_mine)]
    here = unary_union(first) if first else mine
    there = unary_union(others) if others else rest
    if here.is_empty or there.is_empty:
        return None
    a, b = nearest_points(here, there)
    return (a.x + b.x) / 2.0, (a.y + b.y) / 2.0


# --------------------------------------------------------------------------------------------- sides of a piece
def net_amps(rules: Optional[dict], net: str) -> float:
    entry = ((rules or {}).get("nets") or {}).get(net)
    return float(entry.get("amps") or 0.0) if entry else 0.0


def side_sum(rules: dict, net: str, pads: Sequence[object]) -> float:
    """Sum of the pad currents: the pads of one part count once, with the largest of them (N-011); a part that is
    not populated carries nothing (N-022e). The same sum whatever order the pads come in (they are handed over
    as a walk through sets finds them)."""
    parts: Dict[str, float] = {}
    for pad in pads:
        if getattr(pad.fp, "dnp", False):
            continue
        amps = rules_module.pad_amps(rules, net, pad.name) or 0.0
        parts[pad.fp.ref] = max(parts.get(pad.fp.ref, 0.0), amps)
    return float(math.fsum(parts.values()))


def _walk(graph: Dict[object, List[object]], start, without=None) -> Set[object]:
    seen = {start}
    stack = [start]
    while stack:
        for other in graph.get(stack.pop(), ()):
            if other != without and other not in seen:
                seen.add(other)
                stack.append(other)
    return seen


def piece_sides(connectivity, graph: Dict[object, List[object]], key, rules: dict, net: str) -> List[dict]:
    """What a piece of fill joins: the things that hang on it, grouped by what still hangs together when the piece
    is taken out. [{"terminals": [ids], "amps": the current the fill has to pass to this side, "pads": [names]}]"""
    terminals = list(graph.get(key, ()))
    whole = _walk(graph, key)
    everything = [connectivity.item(ident) for ident in whole if hasattr(connectivity.item(ident), "number")]
    total = net_amps(rules, net)
    sides, seen = [], set()
    for start in terminals:
        if start in seen:
            continue
        there = _walk(graph, start, without=key)
        seen |= there
        mine = [connectivity.item(ident) for ident in there if hasattr(connectivity.item(ident), "number")]
        names = {id(pad) for pad in mine}
        rest = [pad for pad in everything if id(pad) not in names]
        sides.append({"terminals": [ident for ident in terminals if ident in there],
                      "amps": min(total, side_sum(rules, net, mine), side_sum(rules, net, rest)),
                      "pads": sorted(pad.name for pad in mine)})
    return sides


def terminal_shape(connectivity, ident, layer: str, piece):
    """The copper of a pad, via, track end or other piece of fill that hangs on a piece of fill."""
    item = connectivity.item(ident)
    if isinstance(item, tuple):
        return connectivity.shape(ident)
    if hasattr(item, "number"):
        shape = item.polygon(layer)
        return shape if not shape.is_empty else item.polygon()
    if hasattr(item, "start"):
        radius = max(item.width / 2.0, 0.05)
        ends = [Point(point).buffer(radius) for point in (item.start, item.end)
                if piece.distance(Point(point)) <= item.width / 2.0 + 1e-3]
        if ends:
            return unary_union(ends)
        shared = LineString([item.start, item.end]).intersection(piece.buffer(item.width / 2.0))
        spot = shared.representative_point() if not shared.is_empty else Point(item.start)
        return spot.buffer(radius)
    return item.shape


def side_name(connectivity, side: dict) -> str:
    first = connectivity.item(side["terminals"][0])
    if isinstance(first, tuple):
        text = "another zone"
    elif hasattr(first, "number"):
        text = f"pad {first.name}"
    elif hasattr(first, "start"):
        text = "a track end"
    else:
        text = f"the via at ({first.x:.3f}, {first.y:.3f})"
    return text + (f" and {len(side['terminals']) - 1} more" if len(side["terminals"]) > 1 else "")


# --------------------------------------------------------------------------------------------- blame
def give_back(polygon, source, back: Sequence[object], remaining: Sequence[object], reach: float, thickness: float):
    """The fill as it would stand without the items `back`: the copper `source` (the fill of the input, or the
    zone's outline where the input had none) holds under their antipads - land + clearance, grown by the minimum
    thickness - is given back, less the antipads of the new items that stay. An estimate of KiCad's refill; KiCad's
    own fill of the stripped candidate decides in the next round of the gate."""
    if source is None or source.is_empty or not back:
        return polygon
    gain = source.intersection(unary_union([item.shape.buffer(reach + thickness + 0.02) for item in back]))
    if remaining and not gain.is_empty:
        minx, miny, maxx, maxy = gain.bounds
        near = [item.shape.buffer(reach) for item in remaining
                if not (item.shape.bounds[2] < minx - reach or item.shape.bounds[0] > maxx + reach
                        or item.shape.bounds[3] < miny - reach or item.shape.bounds[1] > maxy + reach)]
        if near:
            gain = gain.difference(unary_union(near))
    if gain.is_empty:
        return polygon
    return unary_union([polygon, gain])


def _places(items: Sequence[object], limit: int = 4) -> str:
    texts = []
    for item in items[:limit]:
        if hasattr(item, "start"):
            texts.append(f"track of {item.net} at ({(item.start[0] + item.end[0]) / 2.0:.2f}, "
                         f"{(item.start[1] + item.end[1]) / 2.0:.2f})")
        else:
            texts.append(f"via of {item.net} at ({item.x:.2f}, {item.y:.2f})")
    return ", ".join(texts) + (f" and {len(items) - limit} more" if len(items) > limit else "")


def region_necks(before_filled, after_filled, kinds: Dict[tuple, str], new_copper: Sequence[object], rules: dict,
                 connectivity, reach_of: Callable[[object], float]) -> dict:
    """N-023b (5) / N-023c for every REGION of `kinds` on KiCad's fill of the candidate (see the module text).

    connectivity   pcbx.route.connectivity.Connectivity(after_filled)
    reach_of       zone -> the clearance its fill keeps to copper of other nets (mm)

    -> {"judged": pieces of fill that are the only way between sides, "below": necks below their width,
        "breaks": [{"net", "layer", "detail", "uuids": [...]}], "culprits": uuids,
        "inherited": [text], "no_current": [nets of regions without a current in rules.json]}"""
    nets = (rules or {}).get("nets") or {}
    out = {"judged": 0, "below": 0, "breaks": [], "culprits": set(), "inherited": [], "no_current": []}
    old_zone = {zone.uuid: zone for zone in before_filled.copper_zones}
    graphs: Dict[str, dict] = {}
    for zone in after_filled.copper_zones:
        if not zone.net or zone.teardrop:
            continue
        entry = nets.get(zone.net)
        for layer in zone.layers:
            if kinds.get((zone.net, layer)) != "region":
                continue
            if not entry or not entry.get("amps") or layer not in (entry.get("width_min_mm") or {}):
                if zone.net not in out["no_current"]:
                    out["no_current"].append(zone.net)
                continue
            old = old_zone.get(zone.uuid)
            old_parts = _polygons(old.fill(layer)) if old is not None else []
            reach, thickness = float(reach_of(zone)), float(zone.min_thickness or 0.0)
            foreign = [item for item in new_copper if item.net != zone.net and layer in item.layers]
            if zone.net not in graphs:
                graphs[zone.net] = connectivity.graph(zone.net)
            graph = graphs[zone.net]
            for number in range(len(zone.fill_rings(layer))):
                key = ("zone", zone.uuid, layer, number)
                if connectivity.item_id(key) is None:
                    continue
                sides = piece_sides(connectivity, graph, key, rules, zone.net)
                carrying = [side for side in sides if side["amps"] > 0]
                if len(sides) < 2 or not carrying:
                    continue                                 # the piece joins nothing that needs its copper
                polygon = connectivity.shape(key)
                out["judged"] += 1
                _piece_necks(out, zone, layer, polygon, sides, carrying, old_parts, foreign, rules, connectivity,
                             reach, thickness)
    return out


def _piece_necks(out: dict, zone, layer: str, polygon, sides: List[dict], carrying: List[dict], old_parts: list,
                 foreign: Sequence[object], rules: dict, connectivity, reach: float, thickness: float) -> None:
    net = zone.net
    for side in sides:
        side["shape"] = unary_union([terminal_shape(connectivity, ident, layer, polygon) for ident in side["terminals"]])
    for side in carrying:
        side["width"] = float(rules_module.width_for(rules, net, layer, side["amps"]))
        side["name"] = side_name(connectivity, side)
    there = [part for part in old_parts if part.intersects(polygon)]
    was_fill = None if not there else (there[0] if len(there) == 1 else unary_union(there))
    source = was_fill if was_fill is not None else zone.outline          # what may be given back under an antipad
    near = [item for item in foreign if item.shape.distance(polygon) <= reach + thickness + SLACK_MM
            or (was_fill is not None and item.shape.distance(was_fill) <= reach)]

    def broken(said: str, items: Sequence[object]) -> None:
        out["breaks"].append({"net": net, "layer": layer, "uuids": sorted({item.uuid for item in items}),
                              "detail": said + f" - bounded by {len(items)} new item(s) of other nets: " + _places(items)})
        out["culprits"] |= {item.uuid for item in items}

    # (a) the copper that reaches a side
    for side in carrying:
        others = unary_union([other["shape"] for other in sides if other is not side])
        ring = ring_neck(side["shape"], polygon, others)
        if ring is None or ring >= side["width"] - 1e-9:
            continue
        out["below"] += 1
        was = ring_neck(side["shape"], was_fill, others) if was_fill is not None else None
        said = (f"region {net} on {layer}: the copper that reaches {side['name']} is {ring:.3f} mm wide for "
                f"{side['amps']:g} A, needs {side['width']:.3f} mm")
        if was is not None and ring >= was - NECK_TOLERANCE_MM:
            out["inherited"].append(said + f"; {was:.3f} mm in the fill of the input: the zone's own outline")
            continue
        at_side = [item for item in near if item.shape.distance(side["shape"]) <= RINGS[-1] + reach + SLACK_MM]
        if at_side and was is None:
            rest = [item for item in near if all(item is not other for other in at_side)]
            without = ring_neck(side["shape"], give_back(polygon, source, at_side, rest, reach, thickness), others)
            if without is None or ring >= without - NECK_TOLERANCE_MM:
                at_side = []
        if not at_side:
            out["inherited"].append(said + ("" if was is None else f"; {was:.3f} mm in the fill of the input")
                                    + ": no new copper of another net bounds it (N-023c)")
            continue
        broken(said + ("" if was is None else f"; {was:.3f} mm in the fill of the input"), at_side)

    # (b) the widest way inside the fill between the sides that carry current
    if len(carrying) < 2:
        return
    full = float(rules_module.width_for(rules, net, layer))
    groups = fill_groups(polygon, [side["shape"] for side in carrying], full)
    if len(groups) < 2 and sum(len(group) for group in groups) == len(carrying):
        return                                               # no neck below the width the net's current needs
    main = max(groups, key=lambda members: sum(carrying[index]["amps"] for index in members)) if groups else []
    thin: Dict[float, list] = {}
    for index, side in enumerate(carrying):
        if index in main:
            continue
        rest_sides = unary_union([other["shape"] for position, other in enumerate(carrying) if position != index])
        below = min(side["width"], full)
        width_key = round(below, 4)
        if width_key not in thin:
            thin[width_key] = thinned(polygon, below)
        way = widest_way(polygon, side["shape"], rest_sides, below, at_below=thin[width_key])
        if way >= below - 1e-9:
            continue
        out["below"] += 1
        was = widest_way(was_fill, side["shape"], rest_sides, below) if was_fill is not None else None
        said = (f"region {net} on {layer}: the way through the fill towards {side['name']} is {way:.3f} mm wide for "
                f"{side['amps']:g} A, needs {side['width']:.3f} mm")
        if was is not None and way >= was - NECK_TOLERANCE_MM:
            out["inherited"].append(said + f"; {was:.3f} mm in the fill of the input: the zone's own outline")
            continue
        target = below if was is None else was
        bound: List[object] = []
        left = list(near)
        current, now = polygon, way
        for _round in range(ROUNDS):
            spot = first_narrow(current, side["shape"], rest_sides, now)
            if spot is None:
                break
            point = Point(spot)
            here = [item for item in left if item.shape.distance(point) <= reach + thickness + now / 2.0 + 0.3]
            if not here:
                break
            bound += here
            left = [item for item in left if all(item is not other for other in here)]
            current = give_back(polygon, source, bound, left, reach, thickness)
            now = widest_way(current, side["shape"], rest_sides, below, steps=7)
            if now >= target - NECK_TOLERANCE_MM:
                break
        if now < target - NECK_TOLERANCE_MM and near:
            # looking at the narrowest place did not find what made it: ask for every new item of another net at
            # this piece whether the way needs its antipad back - what is left is a smallest set that mends it
            best = widest_way(give_back(polygon, source, near, [], reach, thickness), side["shape"], rest_sides,
                              below)
            if best > way + NECK_TOLERANCE_MM:
                goal = min(target, best) - NECK_TOLERANCE_MM
                needed = list(near)
                for item in sorted(near, key=lambda other: (any(other is found for found in bound), other.uuid)):
                    trial = [other for other in needed if other is not item]
                    stay = [other for other in near if all(other is not kept for kept in trial)]
                    restored = give_back(polygon, source, trial, stay, reach, thickness)
                    if joined(thinned(restored, goal), side["shape"], rest_sides, goal):
                        needed = trial
                bound, now = needed, goal
            elif was is not None:
                bound = list(near)                           # narrower than in the input and no single item to name
            else:
                bound = []                                   # as narrow without the new copper: it did not make it
        # the way of the input was searched up to the width the current needs: a wider one reads "at least"
        it_was = "" if was is None else (f"; {'at least ' if was >= below - 1e-9 else ''}{was:.3f} mm in the "
                                         f"fill of the input")
        if not bound:
            out["inherited"].append(said + it_was + ": no new copper of another net at its narrowest place (N-023c)")
            continue
        broken(said + it_was, bound)


# --------------------------------------------------------------------------------------------- no cut (N-023f)
def seam(part) -> bool:
    """Is a part of the difference of two fills nowhere wider than SEAM_MM? Then it is a seam of the file and
    no copper (N-023p; the judge's test: drawn in by half that width nothing is left)."""
    return part.buffer(-SEAM_MM / 2.0).is_empty


def between(fill_before, fill_after, foreign: Sequence[object], reach: float, thickness: float,
            tolerance: float = 0.0, antipad: Optional[Callable[[object], object]] = None,
            held: Sequence[object] = ()) -> dict:
    """What a zone lost between two fills, and which new copper of other nets stands BETWEEN its parts.

    fill_before, fill_after   KiCad's fill of the zone on one layer in the input and in the candidate
    foreign                   the new copper of other nets on that layer
    reach, thickness          the zone's clearance and its minimum thickness
    tolerance                 mm2 a connected part of lost copper may have before it is a cut (N-023f / N-023p)
    antipad                   via -> what the via may take out of the zone before the webs are pruned (the judge's
                              measure: its land with the larger of the zone's clearance and the clearance the rules
                              in force ask between the two nets, and its hole with the hole clearance); default:
                              the land grown by `reach`
    held                      the copper of the pads and vias of the net that the input's fill held: a whole piece
                              that is gone and held one of them is point (2) of the rule, not a cut (N-023m c)

    The copper the zone lost OUTSIDE the antipads of the new vias - land + `reach`, grown by `thickness`: the thin
    webs KiCad prunes - falls into connected parts, and each is judged by itself (N-023p: a sum grows with the
    number of vias, a fence leaves one large part). A part nowhere wider than 0.01 mm is a seam of the file and
    no copper (`seam`). A part of at most `tolerance` is a POCKET - an island KiCad deleted between the antipads
    of a few vias: reported in `pockets`, no cut, nobody is named for it. A part above `tolerance` is a CUT:
    `parts`, and `gone` is their area.

    Who did it: everything the fill lost falls into connected components; inside one, the grown antipads of the
    new vias form pieces, and a piece that touches
    two different things - two pieces of the fill that is left, a piece of it and a lost part, two lost parts -
    stands between them: its vias are the fence. A via whose antipad touches one thing only (it stands in the
    middle of the fill that is left, or inside a part that was fenced off and deleted) parts nothing and is not
    named, and neither is a via of such a piece that still stands in whole copper (the fill that is left lies all
    round its antipad: with a minimum thickness of 0.8 mm the grown antipads of vias 2 mm apart run together).
    So a row of vias along a neck is named in one go, and the vias inside a lost island are left alone.
    A track is named when it lies at a lost part, or at two pieces of the fill.

    Not a cut: a WHOLE piece of the input's fill that is gone with no new copper of another net at it. KiCad keeps
    every piece of a zone that is connected to nothing, and deletes the pieces without a pad or via as soon as one
    piece of the zone is connected (public_motormonster, +12V on In1.Cu: 5 pieces in the unrouted input, 4 of them
    islands of 1.56 mm2 together, 1 piece once the net has its first via). Nothing fenced such a piece off: it
    was an island of the designer's own outline. Its area is given as `islands`. The LARGEST piece of the input's
    fill is never such an island: the body of a zone may not vanish (ACCEPTANCE_NOTES N-023m, as the judge reads it).

    -> {"gone": mm2 of the parts above the tolerance, "parts": [those parts: the cuts],
        "pockets": [mm2 of every lost part of at most the tolerance, the largest first],
        "cut": uuids of what cut copper off, "split": uuids of what lies between two pieces of the fill that
        is left, "islands": [mm2 of every whole piece of the input's fill that KiCad removed as an island]}"""
    out = {"gone": 0.0, "parts": [], "pockets": [], "cut": set(), "split": set(), "islands": []}
    if fill_before is None or fill_before.is_empty:
        return out
    nothing_left = fill_after is None or fill_after.is_empty
    whole = fill_before if nothing_left else fill_before.difference(fill_after)
    if whole.is_empty:
        return out
    if whole.area <= tolerance:
        return out                                           # no part of it can be above the tolerance
    remaining = [] if nothing_left else _polygons(fill_after)
    margin = reach + thickness
    grow = max(thickness, 0.01)
    room = antipad if antipad is not None else (lambda via: via.shape.buffer(reach))
    minx, miny, maxx, maxy = whole.bounds
    far = margin + 1.0
    vias = [item for item in foreign if not hasattr(item, "start")
            and not (item.x + item.size < minx - far or item.x - item.size > maxx + far
                     or item.y + item.size < miny - far or item.y - item.size > maxy + far)]
    tracks = [item for item in foreign if hasattr(item, "start")]
    rooms = {id(via): room(via) for via in vias}
    grown = {key: shape.buffer(grow) for key, shape in rooms.items()}
    holes = unary_union(list(grown.values())) if vias else None
    outside = whole if holes is None else whole.difference(holes)
    parts = [part for part in _polygons(outside) if not seam(part)]
    pieces_before = _polygons(fill_before)
    if not nothing_left and len(pieces_before) > 1 and parts:
        body = max(pieces_before, key=lambda piece: piece.area)
        whole_gone = [piece for piece in pieces_before
                      if piece is not body and piece.intersection(fill_after).area <= max(TINY_MM2, 0.001 * piece.area)]
        with_pads = [piece for piece in whole_gone if any(piece.buffer(0.01).intersects(shape) for shape in held)]
        removed = [piece for piece in whole_gone if all(piece is not other for other in with_pads)
                   and not any(item.shape.distance(piece) <= margin + SLACK_MM for item in foreign)]
        if removed or with_pads:
            islands = [piece.buffer(0.01) for piece in removed + with_pads]
            parts = [part for part in parts if not any(piece.covers(part.representative_point()) for piece in islands)]
            out["islands"] = [round(float(piece.area), 3) for piece in removed]
    # N-023p (ii): the tolerance holds for each connected part - a pocket is reported, a part above it is a cut
    out["pockets"] = sorted((round(float(part.area), 4) for part in parts if part.area <= tolerance), reverse=True)
    parts = [part for part in parts if part.area > tolerance]
    out["gone"] = float(sum(part.area for part in parts))
    out["parts"] = parts
    big = [part for part in parts if part.area > SLIVER_MM2]
    for track in tracks:
        if any(track.shape.distance(part) <= reach + SLACK_MM for part in big):
            out["cut"].add(track.uuid)
        if len(remaining) >= 2 and sum(1 for piece in remaining
                                       if track.shape.distance(piece) <= reach + SLACK_MM) >= 2:
            out["split"].add(track.uuid)
    if holes is None:
        return out
    in_copper: Dict[int, bool] = {}

    def stands_in_copper(via) -> bool:
        """Is the fill that is left all round the antipad of the via (90 % of a ring just outside it)?"""
        if id(via) not in in_copper:
            shape = rooms[id(via)].buffer(0.06)
            ring = shape.exterior if shape.geom_type == "Polygon" else shape.convex_hull.exterior
            covered = 0.0 if nothing_left else ring.intersection(fill_after).length
            in_copper[id(via)] = covered >= 0.9 * ring.length
        return in_copper[id(via)]

    for component in _polygons(whole):
        here = [part for part in big if component.intersects(part)]
        sides = [index for index, piece in enumerate(remaining) if component.distance(piece) <= TOUCH_MM]
        if not here and len(sides) < 2:
            continue                                         # an antipad in the middle of the fill: nothing parted
        for piece in _polygons(component.intersection(holes)):
            if piece.area <= TINY_MM2:
                continue
            at_parts = [part for part in here if piece.distance(part) <= TOUCH_MM]
            at_fill = [index for index in sides if piece.distance(remaining[index]) <= TOUCH_MM]
            cut = bool(at_parts) and (bool(at_fill) or len(at_parts) >= 2)
            split = len(at_fill) >= 2
            if not cut and not split:
                continue
            members = {via.uuid for via in vias if grown[id(via)].intersects(piece) and not stands_in_copper(via)}
            if cut:
                out["cut"] |= members
            if split:
                out["split"] |= members
    return out


def bound(parts: Sequence[object], foreign: Sequence[object], reach: float) -> Set[str]:
    """uuids of the new copper of other nets that lies at lost parts of a fill (closer than `reach`): the last
    resort when nothing could be told to stand between two things."""
    found: Set[str] = set()
    for part in parts:
        if part.area <= SLIVER_MM2:
            continue
        band = part.buffer(reach + SLACK_MM)
        shapely.prepare(band)
        found |= {item.uuid for item in foreign if band.intersects(item.shape)}
    return found
