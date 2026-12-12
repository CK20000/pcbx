"""
pcbx.checker.copper - the judge's own tracing of routed copper: how long is the copper path between two pads?

    copper.path_length(context, net, pad_a, pad_b)   -> mm along the tracks of the net, or None when the tracks do
                                                        not join the two pads (joined by a zone, or not at all)
    copper.track_path(context, net, pad_a, pad_b)    -> (mm, track pieces, vias) of that path
    copper.TrackGraph(context, net)                  -> the graph itself (nodes = track ends, via and pad hubs)
    copper.net_copper(context, net).distance(pads_a, pads_b)
                                                     -> mm of the shortest way through ALL copper of the net - pads,
                                                        tracks, vias and KiCad's zone fills on every layer

Used by E5 (routed length of a crystal leg), E8 (shortest copper path round the commutation loop), E9 (the sense
tracks of a shunt) and E18 (the way round a ground split). KiCad's DRC decides whether a net is connected; this
only measures along copper that is there.

Tracks (TrackGraph):
  * a track piece is an edge of its own length (an arc of its arc length);
  * a track end lying on the body of another track of the same layer joins it there (KiCad connects anywhere
    along a track): the other track is split at that point;
  * every track end inside the land of a via of the net, on a layer the via spans, hangs on the via (length 0);
  * every track end inside a pad of the net, on a layer the pad has copper on, hangs on the pad (length 0),
    and so does a via of the net that stands in the pad.

All copper (NetCopper): the copper of the net is drawn on a grid of 0.1 mm per layer; a step goes to one of the 8
neighbours or makes a knight's move (a straight line at any angle then comes out at most 2.7 % too long); the
layers are joined at every via and plated hole of the net by the length of the barrel between them (the stack-up).
The search starts in a window round the pads and widens it until no way outside can be shorter.
"""
from __future__ import annotations

import heapq
import math
from typing import Dict, List, Optional, Tuple

import numpy as np
import shapely
from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import dijkstra
from shapely.geometry import Point
from shapely.ops import unary_union

from .context import Context

Node = Tuple
JOIN_TOLERANCE = 0.002          # mm: a track end this close to another track's centre line lies on it


class TrackGraph:
    def __init__(self, context: Context, net: str):
        self.context = context
        self.net = net
        self.edges: Dict[Node, List[Tuple[Node, float]]] = {}
        # what an edge is made of: (layer, (x, y), (x, y), width) of the piece of track between its two nodes
        self.pieces: Dict[Tuple[Node, Node], Tuple[str, Tuple[float, float], Tuple[float, float], float]] = {}
        self.vias = list(context.vias_of(net))
        tracks = context.tracks_of(net)
        ends: List[Tuple[Node, Tuple[float, float], str]] = []
        for track in tracks:
            a, b = self._node(track.start, track.layer), self._node(track.end, track.layer)
            self._edge(a, b, track.length, (track.layer, tuple(track.start), tuple(track.end), track.width))
            ends.append((a, track.start, track.layer))
            ends.append((b, track.end, track.layer))
        # a track end on the body of another straight track of the same layer
        for node, point, layer in ends:
            for track in tracks:
                if track.layer != layer or track.kind != "segment":
                    continue
                (x1, y1), (x2, y2) = track.start, track.end
                length = math.hypot(x2 - x1, y2 - y1)
                if length <= 1e-9:
                    continue
                along = ((point[0] - x1) * (x2 - x1) + (point[1] - y1) * (y2 - y1)) / length
                if along <= JOIN_TOLERANCE or along >= length - JOIN_TOLERANCE:
                    continue
                across = abs((point[0] - x1) * (y2 - y1) - (point[1] - y1) * (x2 - x1)) / length
                if across <= JOIN_TOLERANCE:
                    self._edge(node, self._node(track.start, layer), along,
                               (layer, tuple(point), tuple(track.start), track.width))
                    self._edge(node, self._node(track.end, layer), length - along,
                               (layer, tuple(point), tuple(track.end), track.width))
        # vias: every track end inside the land, on a layer the via spans
        for index, via in enumerate(self.vias):
            hub = ("via", index)
            radius = via.size / 2.0 + 1e-6
            layers = set(via.layers)
            for node, point, layer in ends:
                if layer in layers and math.hypot(point[0] - via.x, point[1] - via.y) <= radius:
                    self._edge(hub, node, 0.0)
        self._ends = ends

    @staticmethod
    def _node(point, layer: str) -> Node:
        return (round(point[0], 4), round(point[1], 4), layer)

    def _edge(self, a: Node, b: Node, length: float, piece=None) -> None:
        self.edges.setdefault(a, []).append((b, length))
        self.edges.setdefault(b, []).append((a, length))
        if piece is not None:
            self.pieces[(a, b)] = piece
            self.pieces[(b, a)] = piece

    def attach_pad(self, pad) -> Node:
        """A hub node for a pad: every track end inside its copper, on one of its layers, hangs on it."""
        hub = ("pad", pad.name)
        if hub in self.edges and any(True for _ in self.edges[hub]):
            return hub
        self.edges.setdefault(hub, [])
        shape = pad.polygon().buffer(1e-4)
        layers = set(pad.copper_layers)
        for node, point, layer in self._ends:
            if layer in layers and shape.contains(Point(point)):
                self._edge(hub, node, 0.0)
        # a via of the net standing in the pad joins it as well (a tap that leaves the pad on another layer)
        for index, via in enumerate(self.vias):
            if layers & set(via.layers) and shape.contains(Point(via.x, via.y)):
                self._edge(hub, ("via", index), 0.0)
        return hub

    def shortest(self, start: Node, goal: Node) -> Optional[float]:
        found = self.shortest_path(start, goal)
        return None if found is None else found[0]

    def shortest_path(self, start: Node, goal: Node):
        """(length, pieces, vias) of the shortest way along the tracks, or None. pieces: the track pieces passed,
        each (layer, (x, y), (x, y), width), from `start` to `goal`; vias: the vias passed."""
        if start not in self.edges or goal not in self.edges:
            return None
        best = {start: 0.0}
        before: Dict[Node, Node] = {}
        queue = [(0.0, 0, start)]
        counter = 1
        while queue:
            distance, _order, node = heapq.heappop(queue)
            if node == goal:
                pieces, vias = [], []
                while node != start:
                    previous = before[node]
                    piece = self.pieces.get((previous, node))
                    if piece is not None:
                        pieces.append(piece)
                    if node[0] == "via":
                        vias.append(self.vias[node[1]])
                    node = previous
                return distance, pieces[::-1], vias[::-1]
            if distance > best.get(node, math.inf):
                continue
            for other, length in self.edges.get(node, ()):
                candidate = distance + length
                if candidate < best.get(other, math.inf) - 1e-12:
                    best[other] = candidate
                    before[other] = node
                    heapq.heappush(queue, (candidate, counter, other))
                    counter += 1
        return None


def path_length(context: Context, net: str, pad_a, pad_b, graph: Optional[TrackGraph] = None) -> Optional[float]:
    """Length (mm) of the shortest path along the tracks of `net` between two pads; 0.0 when the two pads touch;
    None when the tracks do not join them."""
    if pad_a.polygon().distance(pad_b.polygon()) <= 1e-6 and set(pad_a.copper_layers) & set(pad_b.copper_layers):
        return 0.0
    graph = graph or TrackGraph(context, net)
    return graph.shortest(graph.attach_pad(pad_a), graph.attach_pad(pad_b))


def track_path(context: Context, net: str, pad_a, pad_b, graph: Optional[TrackGraph] = None):
    """The shortest path along the tracks of `net` from pad_a to pad_b: (length, pieces, vias), or None when the
    tracks do not join the two pads. pieces: (layer, (x, y), (x, y), width) in the order from pad_a to pad_b."""
    graph = graph or TrackGraph(context, net)
    return graph.shortest_path(graph.attach_pad(pad_a), graph.attach_pad(pad_b))


def net_copper(context: Context, nets) -> "NetCopper":
    """The copper of a net (or of several nets as one conductor), made once per judged board."""
    key = nets if isinstance(nets, str) else tuple(sorted(nets))
    cache = context.__dict__.setdefault("_net_copper", {})
    if key not in cache:
        cache[key] = NetCopper(context, nets)
    return cache[key]


# ============================================================================================ copper as a raster
# The path through POURED copper: tracks alone do not join the pads of a power net on a board that is built of
# zones. NetCopper holds every piece of copper of a net per layer; distance() is the length of the shortest way
# through that copper from one group of pads to another, vias and plated holes included.
RESOLUTION = 0.1                 # mm per cell
MARGIN_MIN = 6.0                 # mm around the pads in the first window
# moves on the grid: the 8 neighbours and the 8 knight moves (the longest error of a straight line drops from
# 8.2 % to 2.7 %); (dy, dx, cells that must be copper as well: the move passes through them)
MOVES = [((0, 1), ()), ((1, 0), ()), ((1, 1), ()), ((1, -1), ()),
         ((1, 2), ((0, 1), (1, 1))), ((2, 1), ((1, 0), (1, 1))),
         ((1, -2), ((0, -1), (1, -1))), ((2, -1), ((1, 0), (1, -1)))]


def _polygons(geometry) -> list:
    if geometry is None or geometry.is_empty:
        return []
    if geometry.geom_type == "Polygon":
        return [geometry]
    return [part for part in getattr(geometry, "geoms", []) for part in _polygons(part)]


class NetCopper:
    """Every piece of copper of one net - or of several nets taken as one conductor - per copper layer."""

    def __init__(self, context: Context, nets, extra_shapes=None):
        """extra_shapes: {layer: [shapes]} that count as copper of the conductor as well (a part that ties two
        ground nets together, for example)."""
        self.context = context
        self.nets = {nets} if isinstance(nets, str) else set(nets)
        board = context.board
        self.layers: List[str] = list(board.copper_layers)
        shapes: Dict[str, list] = {layer: [] for layer in self.layers}
        for layer, parts in (extra_shapes or {}).items():
            if layer in shapes:
                shapes[layer].extend(parts)
        self.links: List[Tuple[float, float, List[str]]] = []
        for fp in board.footprints:
            for pad in fp.pads:
                if pad.net not in self.nets:
                    continue
                layers = [layer for layer in pad.copper_layers if layer in shapes]
                polygon = pad.polygon()
                for layer in layers:
                    shapes[layer].append(polygon)
                if len(layers) > 1:
                    self.links.append((pad.pos[0], pad.pos[1], layers))
        for track in board.tracks:
            if track.net in self.nets and track.layer in shapes:
                shapes[track.layer].append(track.shape)
        for via in board.vias:
            if via.net in self.nets:
                layers = [layer for layer in via.layers if layer in shapes]
                for layer in layers:
                    shapes[layer].append(via.shape)
                if len(layers) > 1:
                    self.links.append((via.x, via.y, layers))
        for zone in board.copper_zones:
            if zone.net in self.nets:
                for layer in zone.layers:
                    if layer in shapes:
                        fill = zone.fill(layer)
                        if not fill.is_empty:
                            shapes[layer].append(fill)
        self.shapes = {layer: unary_union(parts) if parts else None for layer, parts in shapes.items()}
        x0, y0, x1, y1 = board.bounds()
        self.bounds = (x0 - 1.0, y0 - 1.0, x1 + 1.0, y1 + 1.0)

    # ------------------------------------------------------------------------------------------ raster
    def _masks(self, window, resolution: float):
        x0, y0, x1, y1 = window
        nx = max(1, int(math.ceil((x1 - x0) / resolution)))
        ny = max(1, int(math.ceil((y1 - y0) / resolution)))
        masks = np.zeros((len(self.layers), ny, nx), dtype=bool)
        for index, layer in enumerate(self.layers):
            self._paint(masks[index], self.shapes[layer], window, resolution)
        return masks, nx, ny

    @staticmethod
    def _paint(mask, geometry, window, resolution: float) -> None:
        """Set the cells whose centre lies in the geometry."""
        x0, y0, _x1, _y1 = window
        ny, nx = mask.shape
        for polygon in _polygons(geometry):
            bx0, by0, bx1, by1 = polygon.bounds
            i0 = max(0, int(math.floor((bx0 - x0) / resolution)))
            i1 = min(nx, int(math.ceil((bx1 - x0) / resolution)) + 1)
            j0 = max(0, int(math.floor((by0 - y0) / resolution)))
            j1 = min(ny, int(math.ceil((by1 - y0) / resolution)) + 1)
            if i0 >= i1 or j0 >= j1:
                continue
            xs = x0 + (np.arange(i0, i1) + 0.5) * resolution
            ys = y0 + (np.arange(j0, j1) + 0.5) * resolution
            grid_x, grid_y = np.meshgrid(xs, ys)
            shapely.prepare(polygon)
            mask[j0:j1, i0:i1] |= shapely.contains_xy(polygon, grid_x, grid_y)

    def _graph(self, masks, nx: int, ny: int, window, resolution: float):
        layers, size = masks.shape[0], nx * ny
        index = np.arange(layers * size, dtype=np.int64).reshape(layers, ny, nx)
        rows, cols, costs = [], [], []
        for (dy, dx), between in MOVES:
            ys0, ys1 = (0, ny - dy), (dy, ny)
            if dx >= 0:
                xs0, xs1 = (0, nx - dx), (dx, nx)
            else:
                xs0, xs1 = (-dx, nx), (0, nx + dx)
            if ys0[1] <= ys0[0] or xs0[1] <= xs0[0]:
                continue
            a = masks[:, ys0[0]:ys0[1], xs0[0]:xs0[1]]
            ok = a & masks[:, ys1[0]:ys1[1], xs1[0]:xs1[1]]
            for by, bx in between:
                ok = ok & masks[:, ys0[0] + by:ys0[1] + by, xs0[0] + bx:xs0[1] + bx]
            rows.append(index[:, ys0[0]:ys0[1], xs0[0]:xs0[1]][ok])
            cols.append(index[:, ys1[0]:ys1[1], xs1[0]:xs1[1]][ok])
            costs.append(np.full(int(ok.sum()), resolution * math.hypot(dy, dx)))
        # between the layers: at every via and plated hole of the net, the barrel has the length of the stack
        x0, y0, _x1, _y1 = window
        stackup = self.context.board.stackup
        for x, y, link_layers in self.links:
            i, j = int((x - x0) / resolution), int((y - y0) / resolution)
            if not (0 <= i < nx and 0 <= j < ny):
                continue
            present = [self.layers.index(layer) for layer in link_layers if layer in self.layers]
            present = [layer for layer in sorted(present) if masks[layer, j, i]]
            for upper, lower in zip(present, present[1:]):
                rows.append(np.array([index[upper, j, i]]))
                cols.append(np.array([index[lower, j, i]]))
                costs.append(np.array([max(1e-6, float(stackup.distance(self.layers[upper], self.layers[lower])))]))
        if not rows:
            return None
        rows, cols, costs = np.concatenate(rows), np.concatenate(cols), np.concatenate(costs)
        return csr_matrix((costs, (rows, cols)), shape=(layers * size, layers * size))

    def _cells(self, masks, nx: int, ny: int, window, resolution: float, ends) -> np.ndarray:
        """Indices of the copper cells of a group of pads: `ends` = pads, or (shape, layers) tuples."""
        size = nx * ny
        found = []
        for end in ends:
            if isinstance(end, tuple):
                shape, layers = end
            else:
                shape, layers = end.polygon(), end.copper_layers
            for layer in layers:
                if layer not in self.layers:
                    continue
                number = self.layers.index(layer)
                own = np.zeros((ny, nx), dtype=bool)
                self._paint(own, shape, window, resolution)
                own &= masks[number]
                if not own.any():                  # a pad smaller than a cell: the cell of its centre
                    centre = shape.centroid
                    i, j = int((centre.x - window[0]) / resolution), int((centre.y - window[1]) / resolution)
                    if 0 <= i < nx and 0 <= j < ny and masks[number, j, i]:
                        own[j, i] = True
                found.append(number * size + np.flatnonzero(own))
        return np.unique(np.concatenate(found)) if found else np.array([], dtype=np.int64)

    def distance(self, sources, targets, resolution: float = RESOLUTION, give_up: Optional[float] = None
                 ) -> Optional[float]:
        """Length (mm) of the shortest way through the copper from one group of pads to the other: 0.0 when they
        touch, None when the copper does not join them. Measured from copper edge to copper edge.
        sources, targets: pads, or (shape, [layers]) tuples.
        give_up: when no way of at most this length exists the answer is math.inf (the search does not go on to
        find out how much longer the way is, or whether there is one at all)."""
        sources, targets = list(sources), list(targets)
        ends = []
        for end in sources + targets:
            shape = end[0] if isinstance(end, tuple) else end.polygon()
            ends.append(shape.bounds)
        if not sources or not targets:
            return None
        bx0, by0 = min(b[0] for b in ends), min(b[1] for b in ends)
        bx1, by1 = max(b[2] for b in ends), max(b[3] for b in ends)
        margin = max(MARGIN_MIN, 0.5 * math.hypot(bx1 - bx0, by1 - by0))
        while True:
            window = (max(self.bounds[0], bx0 - margin), max(self.bounds[1], by0 - margin),
                      min(self.bounds[2], bx1 + margin), min(self.bounds[3], by1 + margin))
            whole = window == self.bounds
            value = self._distance_in(window, sources, targets, resolution)
            if value is not None and (whole or value <= 2.0 * margin):
                return value                         # a way that leaves the window is longer than 2 x margin
            if whole:
                return None
            if give_up is not None and 2.0 * margin >= give_up and (value is None or value > give_up):
                return math.inf                      # every way inside is longer, every way outside as well
            margin = max(2.0 * margin, (value or 0.0) / 2.0 + 1.0)

    def _distance_in(self, window, sources, targets, resolution: float) -> Optional[float]:
        masks, nx, ny = self._masks(window, resolution)
        start = self._cells(masks, nx, ny, window, resolution, sources)
        goal = self._cells(masks, nx, ny, window, resolution, targets)
        if not len(start) or not len(goal):
            return None
        if len(np.intersect1d(start, goal)):
            return 0.0
        graph = self._graph(masks, nx, ny, window, resolution)
        if graph is None:
            return None
        distances = dijkstra(graph, directed=False, indices=start, min_only=True)
        best = float(np.min(distances[goal]))
        if not math.isfinite(best):
            return None
        # the cells are the centres of squares: the two half cells at the ends belong to the pads themselves
        return max(0.0, best - resolution)
