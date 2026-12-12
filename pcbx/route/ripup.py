"""
pcbx.route.ripup - rip-up and re-route (task B-304; HR-TOOL-04, HR-METHOD-08, CASE-016, CASE-017).

    nets = blockers(router, net, base)                 the nets whose unlocked copper lies across the way of `net`
    done = rip_and_reroute(router, net, base, depth)   take them up, lay `net`, lay them again; kept only when fewer
                                                       connections are open afterwards, else the board is as before
    done = rip_group(router, nets, victims, base)      B-329: take the victims up ONCE for ALL of `nets`, lay those, lay
                                                       the victims again - the same rule for what is kept
    base = Base(router)                                the fields as they are now: what later copper may be ripped back to
    uuids = pieces_of(router, board, blamed)           the laid copper that hangs on the blamed items without passing a pad
    uuids = branches_of(router, board, blamed)         the blamed items and only what then hangs on nothing (B-303R)
    uuids = hanging(router, board)                     the router's own copper that hangs on nothing as the board stands (L-732)

Which nets block: the search is run once more on the fields as they were BEFORE the general nets were laid (`base` -
pads, locked copper, critical nets). Where that path crosses cells that are closed today, the net of the copper
nearest to the cell is a blocker. Only copper this router laid and that is not locked can be taken up; locked copper
(critical nets, the human's routing) is never ripped. Rip-up removes the items of a net by identity - never by a
rectangle. A rip-up that does not lower the number of open connections is undone as a whole (Board.mark / undo).
"""
from __future__ import annotations

from typing import Dict, List, Optional, Sequence, Set, Tuple

import numpy as np

from .search import find_path


class Base:
    """A snapshot of the distance fields: the board without the copper that may be ripped."""

    def __init__(self, router):
        fields = router.fields
        self.d1, self.n1, self.d2 = fields.d1.copy(), fields.n1.copy(), fields.d2.copy()
        self.h1, self.hn1, self.h2 = fields.h1.copy(), fields.hn1.copy(), fields.h2.copy()
        self.laid = len(router.laid)

    def passable(self, router, net: str, halves: Sequence[float], clearance: float, allowed: Sequence[str]) -> np.ndarray:
        fields = router.fields
        kept = (fields.d1, fields.n1, fields.d2, fields.h1, fields.hn1, fields.h2)
        fields.d1, fields.n1, fields.d2, fields.h1, fields.hn1, fields.h2 = self.d1, self.n1, self.d2, self.h1, self.hn1, self.h2
        try:
            return fields.passable(net, halves, clearance, 0.0, allowed)
        finally:
            fields.d1, fields.n1, fields.d2, fields.h1, fields.hn1, fields.h2 = kept


def rippable(router, base: Base) -> Dict[str, List[object]]:
    """{net: [items]} of the copper laid after `base` that is not locked."""
    out: Dict[str, List[object]] = {}
    for item in router.laid[base.laid:]:
        if not item.locked:
            out.setdefault(item.net, []).append(item)
    return out


def blockers(router, net: str, base: Base, limit: int = 6) -> List[str]:
    """The nets, nearest first along the way, whose rippable copper closes the path `net` would take on the board
    without it. [] when the net has no way even then (its blocker is not something a rip-up cures)."""
    groups = router.groups(net)
    if len(groups) < 2:
        return []
    parameters = router.parameters(net)
    halves = [width / 2.0 for width in parameters["widths"]]
    free = base.passable(router, net, halves, parameters["clearance"], parameters["allowed"])
    vias = router.fields.via_ok(net, parameters["via"][0], parameters["via"][1], parameters["clearance"], 0.0, router.in_pad)
    groups.sort(key=lambda group: -len(group["items"]))
    sources = router.cells(groups[0])
    targets = {key: point for group in groups[1:] for key, point in router.cells(group).items()}
    path = find_path(free, vias, list(sources), list(targets), router.layer_cost, via_cost=24.0, prefer=router.prefer,
                     across_cost=0.3, turn_cost=0.4, max_nodes=1_500_000)
    if path is None:
        return []
    now = router.fields.passable(net, halves, parameters["clearance"], 0.0, parameters["allowed"])
    names = {number: name for name, number in router.fields.nets.items()}
    candidates = rippable(router, base)
    found: List[str] = []
    for layer, iy, ix in path:
        if now[layer, iy, ix]:
            continue
        owner = names.get(int(router.fields.n1[layer, iy, ix]))
        if owner == net:
            owner = None
        if owner is None:                                  # the nearest copper is its own: look for the next one round the cell
            window = router.fields.n1[layer, max(0, iy - 3):iy + 4, max(0, ix - 3):ix + 4]
            for number in np.unique(window):
                name = names.get(int(number))
                if name and name != net and name in candidates and name not in found:
                    found.append(name)
            continue
        if owner in candidates and owner not in found:
            found.append(owner)
    return found[:limit]


def open_count(router, nets: Sequence[str]) -> int:
    return sum(max(0, len(router.groups(net)) - 1) for nets_ in [nets] for net in nets_)


def refresh(router) -> None:
    """After copper was removed or an undo: every index is built again from the board."""
    router.exact.rebuild()
    router.fields.rebuild()
    if router.connectivity is not None:
        router.connectivity.rebuild()
    router._groups.clear()
    router.forced.clear()
    live = {item.uuid: item for item in list(router.board.tracks) + list(router.board.vias)}
    router.laid[:] = [live[item.uuid] for item in router.laid if item.uuid in live]     # the objects of the board as it is now
    for guard in router.guards:
        if hasattr(guard, "invalidate"):
            guard.invalidate()
        if hasattr(guard, "unrelease"):                  # a pad whose own connection went hangs on its pour again
            guard.unrelease()


def rip_and_reroute(router, net: str, base: Base, depth: int = 6, route=None) -> dict:
    """Take up the nets that block `net` (at most `depth`), lay `net`, lay them again.
    -> {"ok", "ripped": [nets], "kept": bool, "open_before", "open_after", "reason"}"""
    route = route or (lambda name: router.route_net(name))
    victims = blockers(router, net, base, depth)
    if not victims:
        return {"ok": False, "ripped": [], "kept": False, "reason": "no rippable net lies across its way"}
    candidates = rippable(router, base)
    everybody = [net] + victims
    before = open_count(router, everybody)
    mark = router.board.mark()
    laid_before = list(router.laid)
    results_before = {name: router.results.get(name) for name in everybody}
    for victim in victims:
        for item in candidates.get(victim, []):
            router.board.remove(item)
            router.laid.remove(item)
    refresh(router)
    route(net)
    for victim in victims:
        route(victim)
    after = open_count(router, everybody)
    if after < before:
        return {"ok": open_count(router, [net]) == 0, "ripped": victims, "kept": True, "open_before": before, "open_after": after, "reason": ""}
    router.board.undo(mark)                                # all or nothing: the board is the one at the mark
    router.laid[:] = laid_before
    for name, result in results_before.items():
        if result is None:
            router.results.pop(name, None)
        else:
            router.results[name] = result
    refresh(router)
    return {"ok": False, "ripped": victims, "kept": False, "open_before": before, "open_after": after,
            "reason": f"taking up {', '.join(victims)} left {after} connections open instead of {before}: undone"}


def rip_group(router, nets: Sequence[str], victims: Sequence[str], base: Base, route=None) -> dict:
    """B-329 (the caller's switch V2-ROUTE-GROUP-RIPUP): take the rippable copper of `victims` up ONCE for ALL of `nets`,
    lay `nets` in the order given, lay the victims again. `rip_and_reroute` answers one open net and counts that net
    and its victims: a victim that cannot be laid again is one connection lost for one won, the attempt is undone -
    for every net it boxes in, one by one. Counted for the whole group the same victim is one lost for several won.
    KEPT only where fewer connections of all these nets are open afterwards; else the board, the router's books and
    its indexes are as they were (all or nothing - the rule of `rip_and_reroute`). Never locked copper, never copper
    laid before `base`.
    -> {"for": [nets], "took_up": [the victims that had rippable copper], "kept", "open_before", "open_after", "reason"}"""
    route = route or (lambda name: router.route_net(name))
    candidates = rippable(router, base)
    taken = [victim for victim in victims if candidates.get(victim) and victim not in nets]
    row = {"for": list(nets), "took_up": list(taken), "kept": False, "open_before": None, "open_after": None, "reason": ""}
    if not taken or not nets:
        return dict(row, reason="no rippable net lies across their way")
    everybody = list(nets) + taken
    before = open_count(router, everybody)
    mark = router.board.mark()
    laid_before = list(router.laid)
    results_before = {name: router.results.get(name) for name in everybody}
    for victim in taken:
        for item in candidates.get(victim, []):
            router.board.remove(item)
            router.laid.remove(item)
    refresh(router)
    for net in nets:
        route(net)
    for victim in taken:
        route(victim)
    after = open_count(router, everybody)
    if after < before:
        return dict(row, kept=True, open_before=before, open_after=after)
    router.board.undo(mark)                                # all or nothing: the board is the one at the mark
    router.laid[:] = laid_before
    for name, result in results_before.items():
        if result is None:
            router.results.pop(name, None)
        else:
            router.results[name] = result
    refresh(router)
    return dict(row, open_before=before, open_after=after,
                reason=f"taking up {', '.join(taken)} for {len(nets)} nets left {after} connections open instead of {before}: undone")


def pieces_of(router, board, blamed: Set[str]) -> Set[str]:
    """The copper to take off for the items a break names: each named item with everything of its net that this run
    laid and that copper joins to it WITHOUT passing a pad - the piece from pad to pad. Nothing that stays is left
    with a dangling end, and the other connections of the net keep their copper. Two laid items are joined where an
    end of one (a track's end, a via's centre) lies on the other - at its end or anywhere along it - on a common
    layer; a point inside a pad of the net joins nothing (the pad does, and the pad stays). -> uuids"""
    import shapely
    layers = list(board.copper_layers)
    by_net: Dict[str, List[object]] = {}
    for item in router.laid:
        by_net.setdefault(item.net, []).append(item)
    doomed: Set[str] = set()
    for net, items in by_net.items():
        if not any(item.uuid in blamed for item in items):
            continue
        pads = [(pad, {layer: pad.polygon(layer) for layer in pad.copper_layers}) for pad in board.net_pads().get(net, [])]

        def at_a_pad(point, on: Sequence[str]) -> bool:
            spot = shapely.Point(point)
            return any(layer in shapes and shapes[layer] is not None and shapes[layer].distance(spot) < 1e-4
                       for _pad, shapes in pads for layer in on)

        def span(item) -> Sequence[str]:                     # the layers an item has copper on
            if type(item).__name__ == "Track":
                return [item.layer]
            first, last = item.layer_pair or (layers[0], layers[-1])
            lo, hi = sorted((layers.index(first), layers.index(last)))
            return layers[lo:hi + 1]

        def ends(item):
            return [tuple(item.start), tuple(item.end)] if type(item).__name__ == "Track" else [(item.x, item.y)]

        def lies_on(point, item) -> bool:
            if type(item).__name__ == "Via":
                return abs(point[0] - item.x) < 1e-3 and abs(point[1] - item.y) < 1e-3
            (ax, ay), (bx, by) = item.start, item.end
            if not (min(ax, bx) - 1e-3 <= point[0] <= max(ax, bx) + 1e-3 and min(ay, by) - 1e-3 <= point[1] <= max(ay, by) + 1e-3):
                return False
            length = ((bx - ax) ** 2 + (by - ay) ** 2) ** 0.5
            if length < 1e-9:
                return abs(point[0] - ax) < 1e-3 and abs(point[1] - ay) < 1e-3
            return abs((bx - ax) * (point[1] - ay) - (by - ay) * (point[0] - ax)) / length < 1e-3

        spans = [set(span(item)) for item in items]
        group = list(range(len(items)))

        def find(number: int) -> int:
            while group[number] != number:
                group[number] = group[group[number]]
                number = group[number]
            return number

        for first, item in enumerate(items):
            for point in ends(item):
                shared = None
                for second, other in enumerate(items):
                    if second == first or not (spans[first] & spans[second]) or find(first) == find(second):
                        continue
                    if not lies_on(point, other):
                        continue
                    if shared is None:
                        shared = at_a_pad(point, sorted(spans[first]))
                    if not shared:
                        group[find(first)] = find(second)
        wanted = {find(number) for number, item in enumerate(items) if item.uuid in blamed}
        doomed |= {item.uuid for number, item in enumerate(items) if find(number) in wanted}
    return doomed


def _what_stays(board, net: str, items: List[object], laid_uuids: Set[str], first: Sequence[int], covered: bool) -> List[bool]:
    """The reading of branches_of and hanging for ONE net. `items`: laid items of the net (the copper looked at);
    `first`: the numbers of those that go to begin with. -> per item, does it STAY when everything that is then left
    with an end on nothing has gone, again and again:
      a track  one of whose ends lies on no pad of its net, on no other copper of the net (laid by this run and still
               there, or brought by the board) and in no zone of the net;
      a via    that joins copper on fewer than two layers (KiCad calls it dangling), or nothing but zones;
      a rest   that hangs on nothing at all any more.
    `covered` (B-324, switch L-732): a track that lies WHOLLY on another item of the run - both its ends on the same
    one - is not held by that item at either end. KiCad reads it so: a segment whose two ends hit the same other
    item is dangling unless something else holds an end (esc_rev1, 2026-12-02: after a take-off by branch two segments
    of 3V3 lay on a longer trunk with nothing at their far end - KiCad named both, track_dangling 0 -> 2)."""
    import shapely
    from shapely.ops import unary_union

    def is_track(item) -> bool:
        return type(item).__name__ == "Track"

    def lies_on(point, item) -> bool:
        if not is_track(item):
            return abs(point[0] - item.x) < 1e-3 and abs(point[1] - item.y) < 1e-3
        (ax, ay), (bx, by) = item.start, item.end
        if not (min(ax, bx) - 1e-3 <= point[0] <= max(ax, bx) + 1e-3 and min(ay, by) - 1e-3 <= point[1] <= max(ay, by) + 1e-3):
            return False
        length = ((bx - ax) ** 2 + (by - ay) ** 2) ** 0.5
        if length < 1e-9:
            return abs(point[0] - ax) < 1e-3 and abs(point[1] - ay) < 1e-3
        return abs((bx - ax) * (point[1] - ay) - (by - ay) * (point[0] - ax)) / length < 1e-3

    pads = [{layer: pad.polygon(layer) for layer in pad.copper_layers} for pad in board.net_pads().get(net, [])]
    brought = [item for item in list(board.tracks) + list(board.vias) if item.net == net and item.uuid not in laid_uuids]
    zones = [zone for zone in board.copper_zones if zone.net == net]
    fills: Dict[str, object] = {}

    def fixed(point, layer: str) -> bool:
        """A pad of the net, or copper of the net that the board brought (a track, an arc, a via), at `point` on
        `layer` - the point lies IN that copper, as KiCad joins it."""
        spot = shapely.Point(point)
        if any(shapes.get(layer) is not None and shapes[layer].distance(spot) < 1e-4 for shapes in pads):
            return True
        return any(layer in other.layers and other.shape.distance(spot) < 1e-4 for other in brought)

    def in_zone(point, layer: str) -> bool:
        if layer not in fills:
            shapes = []
            for zone in zones:
                if layer not in zone.layers:
                    continue
                shape = zone.fill(layer)
                if shape is None or shape.is_empty:
                    shape = zone.outline                 # a region this run created: KiCad has not filled it yet
                if shape is not None and not shape.is_empty:
                    shapes.append(shape)
            fills[layer] = unary_union(shapes) if shapes else None
        return fills[layer] is not None and fills[layer].distance(shapely.Point(point)) < 1e-4

    count = len(items)
    spans = [set(item.layers) for item in items]
    # a track: per end (held by a pad or the board's copper, in a zone, the other items of the run that lie there);
    # a via: the same per layer of its span, the others being the tracks that lie on its centre
    joints: List[List[tuple]] = []
    for number, item in enumerate(items):
        if is_track(item):
            layer = item.layer
            ends = [[other for other in range(count) if other != number and layer in spans[other] and lies_on(point, items[other])]
                    for point in (tuple(item.start), tuple(item.end))]
            if covered:                                   # L-732: what lies under BOTH ends holds neither
                under = set(ends[0]) & set(ends[1])
                if under:
                    ends = [[other for other in others if other not in under] for others in ends]
            joints.append([(fixed(point, layer), in_zone(point, layer), others)
                           for point, others in zip((tuple(item.start), tuple(item.end)), ends)])
        else:
            point = (item.x, item.y)
            joints.append([(fixed(point, layer), in_zone(point, layer),
                            [other for other in range(count) if other != number and is_track(items[other])
                             and items[other].layer == layer and lies_on(point, items[other])])
                           for layer in sorted(spans[number])])
    alive = [True] * count
    for number in first:
        alive[number] = False
    changed = True
    while changed:
        changed = False
        for number, item in enumerate(items):
            if not alive[number]:
                continue
            here = [(pinned, zoned, any(alive[other] for other in others)) for pinned, zoned, others in joints[number]]
            if is_track(item):
                hangs = any(not (pinned or zoned or joined) for pinned, zoned, joined in here)
            else:
                hangs = sum(1 for pinned, zoned, joined in here if pinned or zoned or joined) < 2 \
                    or not any(pinned or joined for pinned, _zoned, joined in here)
            if hangs:
                alive[number] = False
                changed = True
    # what is left of these pieces and hangs on nothing at all any more (two tracks that only hold each other)
    touches: List[Set[int]] = [set() for _ in range(count)]
    for number in range(count):
        for _pinned, _zoned, others in joints[number]:
            for other in others:
                touches[number].add(other)
                touches[other].add(number)
    seen: Set[int] = set()
    for start in range(count):
        if not alive[start] or start in seen:
            continue
        members, stack, grounded = [start], [start], False
        seen.add(start)
        while stack:
            number = stack.pop()
            grounded = grounded or any(pinned or zoned for pinned, zoned, _others in joints[number])
            for other in touches[number]:
                if alive[other] and other not in seen:
                    seen.add(other)
                    members.append(other)
                    stack.append(other)
        if not grounded:
            for number in members:
                alive[number] = False
    return alive


def branches_of(router, board, blamed: Set[str], counted: Optional[dict] = None) -> Set[str]:
    """B-303R: the copper to take off for the items a break names - each named item, and after it only
    what is left with an end on NOTHING, again and again until nothing dangles (`_what_stays` says what an end on
    nothing is). So a supply tree keeps its trunk and its other stubs. `pieces_of` takes the whole piece from pad to
    pad, and a tree with T-junctions is ONE piece (K-501: esc_rev1 170 items of 11 nets where the judge names 49;
    stickhub 61 items of 3 nets where KiCad names 3). NEVER more than `pieces_of` takes: only copper of those pieces
    is looked at. A zone of the net holds an end that lies in its fill - or in its outline where it has no fill yet (a
    region this run created). With L-732 (B-324) a track that lies wholly on another item is not held by it.
    `counted` (a dict) gets {"named": the named items that were this run's, "dangling": taken with them, "piece": what
    `pieces_of` would have taken}.
    -> uuids"""
    whole = pieces_of(router, board, blamed)
    by_net: Dict[str, List[object]] = {}
    for item in router.laid:
        if item.uuid in whole:
            by_net.setdefault(item.net, []).append(item)
    laid_uuids = {item.uuid for item in router.laid}
    doomed: Set[str] = set()
    named = 0
    covered = False
    if by_net:                                               # asked only where copper of this run is named
        from .. import improve
        covered = bool(improve.on("L-732"))
    for net, items in by_net.items():
        first = [number for number, item in enumerate(items) if item.uuid in blamed]
        named += len(first)
        alive = _what_stays(board, net, items, laid_uuids, first, covered)
        doomed |= {item.uuid for number, item in enumerate(items) if not alive[number]}
    if counted is not None:
        counted.update(named=named, dangling=len(doomed) - named, piece=len(whole))
    return doomed


def hanging(router, board, skip: Optional[Set[str]] = None) -> Set[str]:
    """B-324 (switch L-732): the copper THIS ROUTER laid that hangs on nothing as the board stands - of every net, by
    the reading of `_what_stays` with nothing named: a track with an end on no pad, on no other copper of its net and
    in no zone of its net; a via that joins fewer than two layers; what only holds each other; a track that lies
    wholly on another with nothing else at one end. A pad escape whose route was never joined to it is such copper
    (pcbx.route.recovery.neck_down lays the neck first; when the route then fails, or a later try leaves the pad at
    another point, the neck stays: esc_rev1 has three of 0.05 - 0.15 mm, and KiCad's track_dangling 0 -> 3 was one
    break of K-501's judgement 4 there). Copper the board brought is never looked at (it holds ends, it is no item
    here); `skip`: uuids of laid copper that is not the router's own (the blocks a placement brought along).
    -> uuids"""
    skip = skip or set()
    by_net: Dict[str, List[object]] = {}
    for item in router.laid:
        by_net.setdefault(item.net, []).append(item)
    laid_uuids = {item.uuid for item in router.laid}
    out: Set[str] = set()
    for net, items in by_net.items():
        alive = _what_stays(board, net, items, laid_uuids, (), True)
        out |= {item.uuid for number, item in enumerate(items) if not alive[number] and item.uuid not in skip}
    return out
