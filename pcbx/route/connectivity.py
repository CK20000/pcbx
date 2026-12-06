"""
pcbx.route.connectivity - which copper is joined and which connections are open, without calling KiCad (written by
BUILDER-B for BUILDER-A's router core, task B-307; signatures as BUILDER-A asked for them on 2026-12-01).

    connectivity = Connectivity(board)          uses the zone fills saved in the board (the caller refills first)
    connectivity.components(net) -> [[items]]   groups of Pad / Track / Via objects and ("zone", uuid, layer, piece)
                                                tuples that are one piece of copper
    connectivity.opens(net=None) -> [{"net", "a", "b", "pos_a", "pos_b", "layer_a", "layer_b", "gap_mm"}]
                                                one entry per missing connection, shortest first
    connectivity.open_count() -> int            connectivity.by_net() -> {net: n}      (nets with n > 0)
    connectivity.add(item)   connectivity.remove(item)   connectivity.rebuild()
    connectivity.graph(net) -> {item_id: [item_id, ...]}     which copper of the net touches which (the same test)
    connectivity.item(item_id) -> Pad / Track / Via or the ("zone", uuid, layer, piece) tuple
    connectivity.item_id(item) -> the id of an object of the board in this picture (None: not in it)
    connectivity.shape(item_or_id) -> shapely geometry of its copper (a zone piece: the filled polygon)
    connectivity.bridges(net) -> [{"item", "sides": [[pads], [pads], ...]}]
                                                tracks and vias whose removal parts pads of the net from each
                                                other, with the pads of every part (for the current a neck carries)

Joining rules - KiCad's own (connectivity_algo.cpp of KiCad 9, CN_VISITOR), which is what its DRC counts:

    two items of one net on a common copper layer are joined when their COPPER TOUCHES - not when an end point sits
    on a centre: a track end that overlaps a pad's corner is joined to that pad;
    a via joins the layers it spans, a through-hole pad all its layers;
    a piece of a zone's fill is joined to every pad, via and track of the zone's net on that layer whose copper
    touches the piece (a pad with thermal relief by its spokes; a pad the zone does not connect keeps its gap
    and is not touched), and to other zone pieces of the net it touches on the same layer (two zones of one net
    with different priorities abut exactly: joined);
    a via or pad that leaves unused layers out (`remove_unused_layers`) counts on its inner layers with its hole
    only - against tracks, pads and vias; against a zone's fill KiCad takes its whole land.

Open connections as KiCad counts them: for every net, the number of pieces less one - "pieces" being the groups
above, tracks and vias without a pad included, zone fill that holds nothing not (measured with KiCad 9.0.6 on the
synthetic board: one island, two islands on each other, three in a chain - the count stays; a via in the fill
makes it a piece; two abutting zones with a via each are ONE piece). `opens()` names one connection per missing
link: the minimum spanning set between the pieces of a net, measured between their anchors (pad and via centres,
track ends) - what KiCad draws as ratsnest.

KiCad's DRC report is no full reference: it lists at most 499 unconnected items (video_4layer, unrouted: 499 in
the report, 1345 by KiCad's own connectivity - pcbnew `GetUnconnectedCount` - and 1345 here).

Exact shapes, as in pcbx.route.exact: a track is its centre line with half its width, a via and a round pad a
point with a radius, oval / rectangular / rounded pads a line or rectangle with a radius; two items touch when the
distance of the centre geometries is not above the sum of the radii (tolerance 1e-6 mm). A piece of zone fill is
its saved polygon; an item touches it when the polygon comes within the item's radius of its centre geometry
(shapely.dwithin on the prepared polygon - the same answer as the distance, eight times as fast on a plane with
a thousand holes).

The index: one table of items with a shapely STRtree for the neighbour search. `add` and `remove` change the
neighbour lists of the items they touch and mark only that net for a new count (about 0.1 ms per item).

The order of every answer is that of the board file: every item gets its number when it is put in (pads by
footprint, tracks, vias, pieces of fill; `add` goes on counting), and pieces, the items of a piece, the neighbours
in `graph` and the sides of a bridge come in that order. Items are kept under id(item) in Python sets; walked as
the sets give them, the order followed the memory addresses of the process, and a caller that takes the first of
two equals answered differently on two ways into the same code (found at the adoption gate, 2026-12-01).
"""
from __future__ import annotations

from typing import Dict, List, Optional, Tuple

import numpy as np
import shapely
from shapely.geometry import LineString, Point

from .exact import _hole_geometry, _pad_geometry, _track_geometry

EPS = 1e-6
Pt = Tuple[float, float]


class _Node:
    """One piece of copper: a pad, a track, a via or one piece of a zone's fill."""
    __slots__ = ("item", "net", "geom", "radius", "mask", "anchors", "layer", "neighbours", "holes", "hole_geom",
                 "zone", "order")

    def __init__(self, item, net, geometry, radius, mask, anchors, layer, holes=None, zone=False, hole_geom=None):
        self.item = item
        self.net = net
        self.geom = geometry                  # centre geometry (a zone piece: the filled polygon, prepared)
        self.radius = float(radius)
        self.mask = mask                      # bit n set: on copper layer n
        self.anchors = anchors                # [(x, y)] for the ratsnest
        self.layer = layer                    # the layer to name in an open connection
        self.neighbours: set = set()
        self.holes = holes                    # {layer bit: radius} where only the hole counts (unused layers removed)
        self.hole_geom = hole_geom            # the hole's centre geometry when it is not `geom` (a pad's slot)
        self.zone = zone                      # a piece of a zone's fill
        self.order = 0                        # its number in the order it was put in (the order of the board file)


class Connectivity:
    """Joined copper and open connections of a board, by KiCad's rules (see the module text)."""

    def __init__(self, board):
        self.board = board
        self.rebuild()

    # ------------------------------------------------------------------ building
    def rebuild(self) -> None:
        """Build everything from the board as it is now (after an undo, or after KiCad filled the zones)."""
        board = self.board
        self.copper_layers = list(board.copper_layers)
        self._bit = {layer: 1 << number for number, layer in enumerate(self.copper_layers)}
        self._nodes: Dict[object, _Node] = {}             # key -> node
        self._by_net: Dict[str, set] = {}
        self._cache: Dict[str, List[List[object]]] = {}
        self._count = 0                                   # nodes put in so far: the next node's `order`
        for fp in board.footprints:
            for pad in fp.pads:
                self._make_pad(pad)
        for track in board.tracks:
            self._make_track(track)
        for via in board.vias:
            self._make_via(via)
        self._make_zones(board)
        self._join_all()

    @staticmethod
    def _key(item):
        return item if isinstance(item, (tuple, int)) else id(item)

    def _put(self, key, node: _Node) -> None:
        node.order = self._count
        self._count += 1
        self._nodes[key] = node
        self._by_net.setdefault(node.net, set()).add(key)

    def _ordered(self, keys) -> List[object]:
        """Keys in the order their nodes were put in. The keys of pads, tracks and vias are id(item) - memory
        addresses - and they are kept in sets: walked as they come, the order of every answer would follow the
        addresses of a process (foc_g431, 2026-12-01: the same filled board gave its pieces in another order on
        two ways into the adoption gate, and the gate kept another one of two equal parts). In this order every
        answer is the same for the same board file."""
        nodes = self._nodes
        return sorted(keys, key=lambda key: nodes[key].order)

    def _make_pad(self, pad) -> None:
        layers = [layer for layer in pad.copper_layers if layer in self._bit]
        if not pad.net or not layers:
            return
        geometry, radius = _pad_geometry(pad, layers[0])
        if geometry is None or geometry.is_empty:
            return
        mask = 0
        for layer in layers:
            mask |= self._bit[layer]
        holes = hole_geometry = None
        if getattr(pad, "remove_unused", False) and pad.drill and min(pad.drill) > 0 and len(layers) > 2:
            hole_geometry, hole_radius, _ = _hole_geometry(pad)
            holes = {self._bit[layer]: hole_radius for layer in layers[1:-1]}
        self._put(id(pad), _Node(pad, pad.net, geometry, radius, mask, [tuple(pad.pos)], layers[0], holes,
                                 hole_geom=hole_geometry))

    def _make_track(self, track) -> Optional[_Node]:
        if not track.net or track.layer not in self._bit:
            return None
        geometry = LineString(track.points) if track.kind == "arc" else _track_geometry(track.start, track.end)
        node = _Node(track, track.net, geometry, track.width / 2.0, self._bit[track.layer],
                     [tuple(track.start), tuple(track.end)], track.layer)
        self._put(id(track), node)
        return node

    def _make_via(self, via) -> Optional[_Node]:
        layers = [layer for layer in via.layers if layer in self._bit]
        if not via.net or not layers:
            return None
        if len(layers) == 2:                                  # the two ends of its span: every layer between
            first, last = self.copper_layers.index(layers[0]), self.copper_layers.index(layers[1])
            layers = self.copper_layers[min(first, last):max(first, last) + 1]
        mask = 0
        for layer in layers:
            mask |= self._bit[layer]
        holes = None
        if getattr(via, "remove_unused", False) and len(layers) > 2:
            holes = {self._bit[layer]: via.drill / 2.0 for layer in layers[1:-1]}
        node = _Node(via, via.net, Point(via.x, via.y), via.size / 2.0, mask, [(via.x, via.y)], layers[0], holes)
        self._put(id(via), node)
        return node

    def _make_zones(self, board) -> None:
        """One node per piece of fill (one saved outline per piece, as KiCad counts them). The polygons are built
        in one go from the point lists; KiCad saves a piece with holes as ONE ring with slits, which buffer(0)
        turns into a polygon with real holes (as pcbx.geom.polygon_from_ring does)."""
        entries, rings = [], []
        for zone in board.copper_zones:
            if not zone.net or zone.teardrop:
                continue
            for layer in zone.layers:
                if layer not in self._bit:
                    continue
                for number, ring in enumerate(zone.fill_rings(layer)):
                    if len(ring) >= 3:
                        entries.append((zone, layer, number, ring[0]))
                        rings.append(np.asarray(ring, dtype=float))
        if not entries:
            return
        polygons = np.array([shapely.polygons(shapely.linearrings(ring)) for ring in rings], dtype=object)
        invalid = ~shapely.is_valid(polygons)
        if invalid.any():
            polygons[invalid] = shapely.buffer(polygons[invalid], 0)
        shapely.prepare(polygons)
        for (zone, layer, number, first), piece in zip(entries, polygons):
            if piece is None or piece.is_empty:
                continue
            key = ("zone", zone.uuid, layer, number)
            self._put(key, _Node(key, zone.net, piece, 0.0, self._bit[layer], [(float(first[0]), float(first[1]))],
                                 layer, zone=True))

    @staticmethod
    def _touch(a: _Node, b: _Node, distance: Optional[float] = None) -> bool:
        """Do two nodes of one net touch on a common layer? `distance`: of their centre geometries, when known."""
        common = a.mask & b.mask
        if not common:
            return False
        if a.zone or b.zone:
            # against a zone's fill KiCad takes the whole pad or via even on a layer it leaves out when unused
            # (checkZoneItemConnection: FLASHING::ALWAYS_FLASHED) - the fill is what makes the layer a used one
            first, second = (a, b) if a.zone else (b, a)
            return bool(shapely.dwithin(first.geom, second.geom, second.radius + EPS))
        if distance is None:
            distance = shapely.distance(a.geom, b.geom)
        if a.holes is None and b.holes is None:
            return distance <= a.radius + b.radius + EPS
        bit = 1
        while bit <= common:
            if common & bit:
                hole_a, hole_b = bool(a.holes and bit in a.holes), bool(b.holes and bit in b.holes)
                ra = a.holes[bit] if hole_a else a.radius
                rb = b.holes[bit] if hole_b else b.radius
                gap = distance
                if (hole_a and a.hole_geom is not None) or (hole_b and b.hole_geom is not None):
                    gap = shapely.distance(a.hole_geom if hole_a and a.hole_geom is not None else a.geom,
                                           b.hole_geom if hole_b and b.hole_geom is not None else b.geom)
                if gap <= ra + rb + EPS:
                    return True
            bit <<= 1
        return False

    def _join_all(self) -> None:
        """Find every pair of touching nodes of one net: boxes first (one bulk tree query), then copper against
        copper by the exact distance of the centre geometries and everything against zone fill by the prepared
        polygons of the pieces."""
        keys = list(self._nodes)
        nodes = [self._nodes[key] for key in keys]
        self._tree = None
        self._tree_keys = keys
        self._added: List[object] = []                    # keys added since the tree was built
        if not nodes:
            return
        bounds = np.array([node.geom.bounds for node in nodes], dtype=float)
        radius = np.array([node.radius for node in nodes], dtype=float)
        boxes = shapely.box(bounds[:, 0] - radius, bounds[:, 1] - radius, bounds[:, 2] + radius, bounds[:, 3] + radius)
        self._tree = shapely.STRtree(boxes)
        first, second = self._tree.query(boxes, predicate="intersects")
        keep = first < second
        first, second = first[keep], second[keep]
        if len(first) == 0:
            return
        net_of: Dict[str, int] = {}
        net_ids = np.array([net_of.setdefault(node.net, len(net_of)) for node in nodes], dtype=np.int64)
        masks = np.array([node.mask for node in nodes], dtype=np.int64)
        keep = (net_ids[first] == net_ids[second]) & ((masks[first] & masks[second]) != 0)
        first, second = first[keep], second[keep]
        if len(first) == 0:
            return
        is_zone = np.array([node.zone for node in nodes], dtype=bool)
        with_zone = is_zone[first] | is_zone[second]

        plain_a, plain_b = first[~with_zone], second[~with_zone]
        if len(plain_a):
            geoms = np.array([node.geom for node in nodes], dtype=object)
            distances = shapely.distance(geoms[plain_a], geoms[plain_b])
            for a, b, distance in zip(plain_a.tolist(), plain_b.tolist(), distances.tolist()):
                if self._touch(nodes[a], nodes[b], distance):
                    nodes[a].neighbours.add(keys[b])
                    nodes[b].neighbours.add(keys[a])

        zone_a, zone_b = first[with_zone], second[with_zone]
        if len(zone_a):
            swap = ~is_zone[zone_a]                        # the piece of fill first: its polygon is prepared
            zone_a, zone_b = np.where(swap, zone_b, zone_a), np.where(swap, zone_a, zone_b)
            pieces = np.array([nodes[i].geom for i in zone_a.tolist()], dtype=object)
            against = np.array([nodes[i].geom for i in zone_b.tolist()], dtype=object)
            touching = shapely.dwithin(pieces, against, radius[zone_b] + EPS)
            for a, b, joined in zip(zone_a.tolist(), zone_b.tolist(), touching.tolist()):
                if joined:
                    nodes[a].neighbours.add(keys[b])
                    nodes[b].neighbours.add(keys[a])

    # ------------------------------------------------------------------ keeping in step
    def add(self, item) -> None:
        """After board.add_track / add_via: put the Track or Via into the picture."""
        node = self._make_track(item) if hasattr(item, "start") else self._make_via(item)
        if node is None:
            return
        key = id(item)
        minx, miny, maxx, maxy = node.geom.bounds
        reach = node.radius
        candidates = []
        if self._tree is not None:
            for row in self._tree.query(shapely.box(minx - reach, miny - reach, maxx + reach, maxy + reach)):
                candidates.append(self._tree_keys[row])
        candidates += self._added
        for other_key in candidates:
            other = self._nodes.get(other_key)
            if other is None or other is node or other.net != node.net or not (other.mask & node.mask):
                continue
            if self._touch(node, other):
                node.neighbours.add(other_key)
                other.neighbours.add(key)
        self._added.append(key)
        self._cache.pop(node.net, None)

    def remove(self, item) -> None:
        """After board.remove: take the Track or Via (or any item of the picture) out."""
        key = self._key(item)
        node = self._nodes.pop(key, None)
        if node is None:
            return
        for other_key in node.neighbours:
            other = self._nodes.get(other_key)
            if other is not None:
                other.neighbours.discard(key)
        self._by_net.get(node.net, set()).discard(key)
        if key in self._added:
            self._added.remove(key)
        self._cache.pop(node.net, None)

    # ------------------------------------------------------------------ answers
    def nets(self) -> List[str]:
        return sorted(net for net, keys in self._by_net.items() if keys)

    def _groups_all(self, net: str) -> List[List[object]]:
        """The connected groups of a net as lists of keys, zone fill that holds nothing included. The groups come
        in the order of their first node, the nodes of a group as a walk from that node finds them with the
        neighbours taken in their order (`_ordered`): the same lists in every process."""
        nodes = self._nodes
        left = set(self._by_net.get(net, ()))
        groups: List[List[object]] = []
        for start in self._ordered(left):
            if start not in left:
                continue
            left.discard(start)
            group, stack = [start], [start]
            while stack:
                for other in self._ordered(nodes[stack.pop()].neighbours):
                    if other in left:
                        left.discard(other)
                        group.append(other)
                        stack.append(other)
            groups.append(group)
        return groups

    def _groups(self, net: str) -> List[List[object]]:
        """The pieces of a net as lists of keys (cached until the net changes). Zone fill that holds no pad, track
        or via is no piece - one island or several that lie on each other: KiCad draws no ratsnest line to it."""
        cached = self._cache.get(net)
        if cached is None:
            cached = [group for group in self._groups_all(net)
                      if not all(self._nodes[key].zone for key in group)]
            self._cache[net] = cached
        return cached

    def components(self, net: str) -> List[List[object]]:
        """The pieces of copper of a net: lists of Pad / Track / Via objects and ("zone", uuid, layer, piece) tuples."""
        return [[self._nodes[key].item for key in group] for group in self._groups(net)]

    def by_net(self) -> Dict[str, int]:
        """{net: open connections} for the nets that have any."""
        counts = {}
        for net in self._by_net:
            pieces = len(self._groups(net))
            if pieces > 1:
                counts[net] = pieces - 1
        return dict(sorted(counts.items()))

    def open_count(self) -> int:
        return sum(self.by_net().values())

    def opens(self, net: Optional[str] = None) -> List[dict]:
        """One entry per missing connection: the minimum spanning set between the pieces of a net, by the distance
        of their anchors (pad and via centres, track ends), shortest first."""
        out: List[dict] = []
        for name in ([net] if net is not None else self.nets()):
            groups = self._groups(name)
            if len(groups) < 2:
                continue
            anchors = []                                   # per group: (points array, node per point)
            for group in groups:
                points, owners = [], []
                for key in group:
                    node = self._nodes[key]
                    if node.zone:
                        continue                           # a pour is joined through what stands on it
                    for point in node.anchors:
                        points.append(point)
                        owners.append(node)
                anchors.append((np.array(points, dtype=float), owners))
            links = []
            for i in range(len(groups)):
                pi, oi = anchors[i]
                for j in range(i + 1, len(groups)):
                    pj, oj = anchors[j]
                    delta = pi[:, None, :] - pj[None, :, :]
                    squared = (delta ** 2).sum(axis=2)
                    at = int(squared.argmin())
                    a, b = divmod(at, len(pj))
                    links.append((float(squared[a, b]) ** 0.5, i, j, oi[a], oj[b], tuple(pi[a]), tuple(pj[b])))
            links.sort(key=lambda link: link[0])
            parent = list(range(len(groups)))

            def find(index: int) -> int:
                while parent[index] != index:
                    parent[index] = parent[parent[index]]
                    index = parent[index]
                return index

            for gap, i, j, node_a, node_b, pos_a, pos_b in links:
                ri, rj = find(i), find(j)
                if ri == rj:
                    continue
                parent[ri] = rj
                out.append({"net": name, "a": node_a.item, "b": node_b.item,
                            "pos_a": (round(pos_a[0], 4), round(pos_a[1], 4)),
                            "pos_b": (round(pos_b[0], 4), round(pos_b[1], 4)),
                            "layer_a": node_a.layer, "layer_b": node_b.layer, "gap_mm": round(gap, 4)})
        out.sort(key=lambda entry: (entry["gap_mm"], entry["net"]))
        return out

    # ------------------------------------------------------------------ the copper of a net as a graph
    def item_id(self, item):
        """The id of a Pad, Track, Via or zone-piece tuple in this picture; None when it is not part of it. Ids
        are valid for this Connectivity object and as long as the board's objects live."""
        key = self._key(item)
        return key if key in self._nodes else None

    def item(self, item_id):
        """The object behind an id of `graph` / `item_id`: a Pad, a Track, a Via, or ("zone", uuid, layer, piece)."""
        return self._nodes[item_id].item

    def graph(self, net: str) -> Dict[object, List[object]]:
        """{item_id: [item_id, ...]} over the pads, tracks, vias and filled zone pieces of `net`: two ids are
        listed with each other when their copper touches on a common layer (KiCad's rule, see the module text).
        Zone fill that holds nothing is in the graph, although it is no piece for the count of open connections.
        Ids and neighbours come in the order of the board file (`_ordered`)."""
        return {key: self._ordered(self._nodes[key].neighbours) for key in self._ordered(self._by_net.get(net, ()))}

    def shape(self, item):
        """The copper of an item (or item id) as a shapely geometry: a zone piece is its filled polygon, everything
        else its centre geometry widened by its radius (the whole land, also on a layer where only the hole
        counts)."""
        node = self._nodes[self._key(item)]
        return node.geom if node.zone or node.radius <= 0.0 else node.geom.buffer(node.radius)

    def bridges(self, net: str, kinds: Tuple[str, ...] = ("track", "via")) -> List[dict]:
        """The necks of a net: every track or via (`kinds`; "zone" and "pad" may be named too) whose removal
        leaves pads of the net in two or more separate parts.
        -> [{"item": Track / Via, "sides": [[Pad, ...], [Pad, ...], ...]}], one list of pads per part, the part
        with the most pads first (equal ones by pad name); parts without a pad are not listed. All the current
        between the sides flows through the item."""
        wanted = set(kinds)
        out: List[dict] = []
        for group in self._groups_all(net):
            if len(group) < 3:
                continue
            members = set(group)
            for key in self._cut_nodes(group):
                node = self._nodes[key]
                if self._kind(node) not in wanted:
                    continue
                sides: List[List[object]] = []
                seen = {key}
                for start in self._ordered(node.neighbours):
                    if start in seen or start not in members:
                        continue
                    seen.add(start)
                    stack, pads = [start], []
                    while stack:
                        current = self._nodes[stack.pop()]
                        if self._kind(current) == "pad":
                            pads.append(current.item)
                        for other in self._ordered(current.neighbours):
                            if other not in seen and other in members:
                                seen.add(other)
                                stack.append(other)
                    if pads:
                        sides.append(pads)
                if len(sides) >= 2:
                    sides.sort(key=lambda side: (-len(side), min(pad.name for pad in side)))
                    out.append({"item": node.item, "sides": sides})
        return out

    @staticmethod
    def _kind(node: _Node) -> str:
        if node.zone:
            return "zone"
        if hasattr(node.item, "number"):
            return "pad"
        return "track" if hasattr(node.item, "start") else "via"

    def _cut_nodes(self, group: List[object]) -> List[object]:
        """The nodes of one connected group whose removal disconnects it (Tarjan's low-link, without recursion)."""
        order: Dict[object, int] = {}
        low: Dict[object, int] = {}
        cut = set()
        root = group[0]
        order[root] = low[root] = 0
        counter = 1
        root_children = 0
        stack = [(root, None, iter(self._ordered(self._nodes[root].neighbours)))]
        while stack:
            key, parent, neighbours = stack[-1]
            advanced = False
            for other in neighbours:
                if other not in order:
                    order[other] = low[other] = counter
                    counter += 1
                    if key == root:
                        root_children += 1
                    stack.append((other, key, iter(self._ordered(self._nodes[other].neighbours))))
                    advanced = True
                    break
                if other != parent:
                    low[key] = min(low[key], order[other])
            if advanced:
                continue
            stack.pop()
            if parent is not None:
                low[parent] = min(low[parent], low[key])
                if parent != root and low[key] >= order[parent]:
                    cut.add(parent)
        if root_children > 1:
            cut.add(root)
        return [key for key in group if key in cut]
