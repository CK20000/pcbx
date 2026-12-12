"""
pcbx.checker.checks_current - the checks of what the copper carries: E10, E11, E12 (ACCEPTANCE.md section 6).

    E10  track width for the current        HR-PWR-01
         one item per net with a current in the judge inputs: the smallest ratio width / required width over its
         track pieces and over the necks of its filled zones; passes at 1.0 and above
    E11  vias for the current               HR-PWR-01
         one item per layer change of such a net that carries current - a group of its vias within 2 mm of each
         other that is the only way, or (N-019c) all the vias that join one piece of copper to the rest of the
         net -: vias in the group / via_count for that current; passes at 1.0 and above
    E12  power rail in one piece            HR-SI-08
         one item per supply net and power layer (an inner layer with supply zones of two or more nets): every
         zone of the net on that layer is filled in 1 piece (value: the pieces of its worst zone), and every pad
         and via of the net inside a zone outline is in the fill

The numbers come from bench/reference_calc.py: ipc2152_width_mm (mode revised, dT 10 K) and via_count (18 um
plating, 10 K).

The inputs of the required width (ACCEPTANCE_NOTES N-010): copper thickness of the piece's layer and board
thickness from the stack-up; the plane is the nearest ground plane layer of the judge input planes.json OTHER than
the piece's own layer (distance from the stack-up, area = the filled ground of that layer as stored in
planes.json); a board without such a layer has no plane factors.

The current of a piece of copper (ACCEPTANCE_NOTES N-011): the judge inputs give the net's current and, per pad,
the current that pad can source or sink (`pads`; a pad without an entry: the net's current). The copper of a net
is read as a graph - pads, track pieces (cut where another track, a pad or a via joins them), vias, pieces of
zone fill - and
  * a track piece whose removal splits that graph (a bridge) carries the smaller of the two sums of pad currents
    on its sides, at most the net's current; the pads of one part count once, with the largest of them;
  * with 0 A the piece only has to be as wide as the project's own minimum for the net (pcbx.designrules);
  * a bridge that serves one pad may be as narrow as that pad (its smaller dimension, not below the project's
    minimum) while it ends within 2.0 mm of the pad along the copper (N-016 point 5) - along the track, from
    where the copper touches the pad (N-011b);
  * every other track piece (a mesh) carries the net's current;
  * a MANUAL SPOKE is no conductor of its own (N-011c): a track piece with one end in a pad and the other on the
    piece of zone fill that the pad's own spokes reach, no farther from the pad's copper than the zone's thermal
    gap plus 2.0 mm. It is copper of the pad's connection to its pour and is measured with the pour's spokes;
  * a joint is counted once (N-011b): where a track piece touches a pad, a via or the copper of a track segment at
    both its ends and no place without copper lies between them - the far end of a short piece whose round cap
    reaches its neighbour, the chords of an arc, a last piece into a pad or a via -, the second touch is no
    second way: the piece is in series and carries the bridge current. A real ring - copper round a place without
    copper - stays a mesh;
  * a group of vias is judged the same way: the group is taken out, the sums of what then falls apart are
    compared. Vias that are one of several ways are not judged alone (N-019c): parallel vias share the current.
    A piece of copper (what hangs together without any via) is taken out; all vias that join it to one part of
    what is left are one group, however far apart, and carry the smaller of the pad-current sums of that part
    and of the rest. A via that only doubles a joint inside one piece is not measured.
A zone fill is judged where it is the only way between two sides of the net (taken out, the net falls apart
there): each side then needs, for the smaller of the pad-current sums on the two sides, (a) enough copper
reaching it - what crosses a ring at 0.03 to 0.6 mm round its pads, vias and track ends, so that the spokes of
a thermal relief add up - and (b) a way of that width through the fill to the other sides (how far the fill can
be thinned before they fall apart). Fill that only doubles a connection the net has anyway (a pour beside a
plane) is not measured: what the current does in a mesh of copper is not decided by a sum of pad currents.
NECK_CURRENT = "net" judges every side with the net's current instead.
"""
from __future__ import annotations

import heapq
import importlib.util
import math
from typing import Dict, List, Optional, Tuple

import numpy as np
import shapely
import shapely.ops
import shapely.prepared
from shapely.geometry import LineString, Point, Polygon
from shapely.ops import unary_union
from shapely.strtree import STRtree

from .. import ROOT
from . import copper
from .context import Context

DT_K = 10.0                      # ACCEPTANCE E10 / E11: "dT 10 K"
PLATING_UM = 18.0                # ACCEPTANCE E11: "18 um plating"
GROUP_DISTANCE = 2.0             # mm: "a group of vias of the net within 2 mm"
MM2_PER_IN2 = 645.16
JOIN = 0.002                     # mm: a point this close to a track's centre line lies on it
RINGS = (0.03, 0.1, 0.2, 0.3, 0.45, 0.6)      # mm from a pad / via: where the copper that reaches it is measured
NECK_AT_PAD = 2.0                # mm: a bridge to one pad may be as narrow as the pad this far from it (N-016)
IN_FILL = 0.9                    # share of a track piece inside fill of its own net from which it counts as fill
CLOSED_MM2 = 0.001               # N-011b: mm2 without copper between a track piece and what it touches at both its
#                                  ends, up to which the copper between them counts as closed (30 um x 30 um: no
#                                  such hole can be made; the round ends are drawn as 64-gons)
NECK_CURRENT = "sides"           # "sides": Kirchhoff bound for a neck as for a bridge; "net": always the net's current
SPOKE_BEYOND_GAP = 2.0           # mm (N-011c, ASSUMED): a manual spoke runs no farther from its pad's copper than the
#                                  thermal gap of the zone plus this; a longer piece lies in parallel with the pour
_CALC = None


def reference_calc():
    """bench/reference_calc.py, the frozen calculator (loaded by path: bench/ is not a package of pcbx)."""
    global _CALC
    if _CALC is None:
        path = ROOT / "bench" / "reference_calc.py"
        spec = importlib.util.spec_from_file_location("pcbx_reference_calc", path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        _CALC = module
    return _CALC


# --------------------------------------------------------------------------------------------- required width
def plane_of(context: Context, layer: str) -> Tuple[Optional[str], Optional[float], Optional[float]]:
    """(plane layer, distance mm, area in2) for a piece of copper on `layer` (N-010), or (None, None, None). The
    planes are Context.width_planes: the plane set of the checks, and in an engine's own call of the gate only the
    layers its rules sized its widths with (N-028).
    THE AREA: `layers[<plane>].ground_mm2` of the planes handed in - the benchmark's judge reads it from planes.json,
    where it was measured. AN ENGINE'S OWN CALL (`"frees": False`) may name it itself (B-333: what its rules sized
    with) and is granted THE SMALLER of that figure and the ground copper the judged board has on the layer
    (Context.coverage, task K-037): a plane the run did not leave whole gives the factor of what is left of it, a
    layer without ground none - the call never gets more area than it named, and never more than is there."""
    planes = [plane for plane in getattr(context, "width_planes", context.plane_layers) if plane != layer]
    if not planes:
        return None, None, None
    stackup = context.board.stackup
    plane = min(planes, key=lambda name: (round(float(stackup.distance(layer, name)), 6), context.layers.index(name)))
    area = plane_area(context, plane)[2]
    return plane, float(stackup.distance(layer, plane)), (area / MM2_PER_IN2 if area else None)


def plane_area(context: Context, plane: str) -> Tuple[Optional[float], Optional[float], Optional[float]]:
    """(named, measured, granted) in mm2: the ground area of the plane layer `plane` that counts for the widths (the
    area factor of IPC-2152, N-010) - the one place it is decided; `plane_of` takes the third figure and the verdict of
    an engine's own call says all three (gate: ground_planes["width_plane_areas"], task K-037).
        named     `layers[<plane>].ground_mm2` of the planes handed in; None (and no area at all) where there is none
        measured  the ground copper the judged board has on the layer inside its outline (Context.coverage) - asked
                  ONLY in an engine's own call (`"frees": False`); None for the benchmark's judge, whose planes.json
                  holds a measure already, and for a stand-in that cannot measure
        granted   the smaller of the two; `named` where nothing was measured"""
    named = ((context.planes.get("layers") or {}).get(plane) or {}).get("ground_mm2")
    if not named:
        return None, None, None
    named = float(named)
    if context.planes.get("frees", True) is not False:
        return named, None, named
    measure = getattr(context, "coverage", None)
    measured = ((measure() or {}).get(plane) or {}).get("ground_mm2") if callable(measure) else None
    if measured is None:
        return named, None, named
    return named, float(measured), min(named, float(measured))


def required_width(context: Context, net: str, layer: str, amps: float) -> Tuple[float, dict]:
    """(mm, inputs) a piece of copper of `net` on `layer` needs for `amps`. 0 A: the project's own minimum."""
    cache = context.__dict__.setdefault("_required_width", {})
    key = (layer, round(amps, 6), net if amps <= 0 else None)
    if key not in cache:
        if amps <= 0:
            width = float(context.rules.for_net(net, layer).track_width_min)
            cache[key] = (width, {"amps": 0.0, "basis": "the project's own minimum track width for the net"})
        else:
            stackup = context.board.stackup
            plane, distance, area = plane_of(context, layer)
            inputs = {"amps": amps, "dt_k": DT_K, "t_cu_um": round(stackup.copper_thickness(layer) * 1000.0, 3),
                      "board_mm": round(float(stackup.board_thickness), 4), "plane": plane,
                      "plane_dist_mm": None if distance is None else round(distance, 4),
                      "plane_area_in2": None if area is None else round(area, 4), "mode": "revised"}
            result = reference_calc().ipc2152_width_mm(amps, DT_K, inputs["t_cu_um"], inputs["board_mm"],
                                                       area, distance, mode="revised")
            cache[key] = (float(result["width_mm"]), inputs)
    return cache[key]


# --------------------------------------------------------------------------------------------- the copper graph
class CopperGraph:
    """The copper of one net as a graph. Nodes: ("pad", name) | ("via", index) | ("piece", index) | ("point",
    layer, x, y). Edges: track pieces (real) and contacts (two things that touch)."""

    def __init__(self, context: Context, net: str):
        self.context, self.net = context, net
        board = context.board
        self.amps = context.net_current(net) or 0.0
        self.nodes: List[tuple] = []
        self.index: Dict[tuple, int] = {}
        self.adjacent: List[List[Tuple[int, int]]] = []          # node -> [(other node, edge id)]
        self.edges: List[dict] = []                              # {"a", "b", "track": None | (layer, p, q, width, length)}
        self.pads = [(fp, pad) for fp in board.footprints if not fp.dnp for pad in fp.pads if pad.net == net]
        self.vias = list(context.vias_of(net))
        self.pieces: List[Tuple[str, object, object]] = []       # (layer, polygon, zone)
        for zone in board.copper_zones:
            if zone.net != net:
                continue
            for layer in zone.layers:
                for polygon in copper._polygons(zone.fill(layer)):
                    self.pieces.append((layer, polygon, zone))
        self.pad_amps: Dict[int, float] = {}
        self.pad_part: Dict[int, str] = {}
        self.point_width: Dict[int, float] = {}                 # widest track that ends at a point
        self.pad_node: List[int] = []                           # node of self.pads[i] (two pads can share a name)
        self.pad_of: Dict[int, object] = {}
        for number, (fp, pad) in enumerate(self.pads):
            node = self._node(("pad", pad.name, number))
            self.pad_node.append(node)
            self.pad_of[node] = pad
            self.pad_amps[node] = context.pad_current(net, pad.name)
            self.pad_part[node] = fp.ref
        for number in range(len(self.vias)):
            self._node(("via", number))
        for number in range(len(self.pieces)):
            self._node(("piece", number))
        self._tracks()
        self._contacts()
        self._bridges = None
        self._components = None
        self._fills = None
        self._bodies = None
        self._spokes = None

    # ------------------------------------------------------------------ building
    def _node(self, key: tuple) -> int:
        if key not in self.index:
            self.index[key] = len(self.nodes)
            self.nodes.append(key)
            self.adjacent.append([])
        return self.index[key]

    def _edge(self, a: int, b: int, track=None, uuid=None) -> None:
        if a == b:
            return
        number = len(self.edges)
        self.edges.append({"a": a, "b": b, "track": track, "uuid": uuid})
        self.adjacent[a].append((b, number))
        self.adjacent[b].append((a, number))

    def _point(self, layer: str, point, width: float = 0.0) -> int:
        node = self._node(("point", layer, round(float(point[0]), 4), round(float(point[1]), 4)))
        self.point_width[node] = max(self.point_width.get(node, 0.0), float(width))
        return node

    def _tracks(self) -> None:
        """Track pieces. KiCad joins two things when the anchor of one - a track end with its round cap, a via
        with its land, the centre of a pad - reaches the copper of the other. Every track is cut where such an
        anchor reaches its copper, and the anchor is joined to the cut. An arc is taken as its chords.

        A joint is made ONCE (ACCEPTANCE_NOTES N-011b, on BUILDER-A's observation of 2026-12-01 20:48): the round
        end of a track piece that reaches the copper of the segment its own run of track leads into is no second
        way beside the run (_ends_that_join); a pad or a via that several points of one run touch is joined to
        the run at one of them (_contacts, _joined_once). What decides is the copper: touching twice is a second
        way only where a place without copper lies between (_closed)."""
        by_layer: Dict[str, list] = {}                       # layer -> [(start, end, width, length factor, uuid)]
        for track in self.context.tracks_of(self.net):
            points = track.points
            chords = sum(math.dist(a, b) for a, b in zip(points, points[1:]))
            factor = track.length / chords if chords > 1e-9 else 1.0
            for a, b in zip(points, points[1:]):
                if math.dist(a, b) > 1e-9:
                    by_layer.setdefault(track.layer, []).append((tuple(a), tuple(b), float(track.width), factor,
                                                                 str(track.uuid) if track.uuid else None))
        joins: List[Tuple[int, int]] = []
        reaches: List[dict] = []                             # per segment: the track ends that reach its copper
        fills_on: Dict[str, List[int]] = {}
        for number, (layer, _polygon, _zone) in enumerate(self.pieces):
            fills_on.setdefault(layer, []).append(number)
        for layer, group in by_layer.items():
            marks, owners, reach = [], [], []
            for start, end, width, _factor, _uuid in group:
                for point in (start, end):
                    marks.append(point)
                    owners.append(self._point(layer, point, width))
                    reach.append(width / 2.0)                        # the round end of a track
            pads_here = [(self.pad_node[number], pad.polygon()) for number, (_fp, pad) in enumerate(self.pads)
                         if layer in pad.copper_layers]
            for number, via in enumerate(self.vias):
                if layer in via.layers:
                    marks.append((via.x, via.y))
                    owners.append(self.index[("via", number)])
                    reach.append(via.size / 2.0)
            reach = np.array(reach, dtype=float)
            points = np.array(marks, dtype=float).reshape(-1, 2)
            pad_tree = STRtree([polygon for _node, polygon in pads_here]) if pads_here else None
            lines = [LineString([start, end]) for start, end, _width, _factor, _uuid in group]
            line_tree = STRtree(lines)
            for position, ((x1, y1), (x2, y2), width, factor, uuid) in enumerate(group):
                length = math.hypot(x2 - x1, y2 - y1)
                cuts = {0.0: [], round(length, 4): []}
                line = lines[position]
                # a pad the track runs over: joined where the track is nearest to the middle of the pad
                for hit in pad_tree.query(line.buffer(width / 2.0), predicate="intersects") if pad_tree is not None else ():
                    node, polygon = pads_here[int(hit)]
                    where = float(line.project(polygon.centroid))
                    if polygon.distance(line.interpolate(where)) > width / 2.0:
                        where = float(line.project(shapely.ops.nearest_points(line, polygon)[0]))
                    where = 0.0 if where <= JOIN else (round(length, 4) if where >= length - JOIN else round(where, 4))
                    cuts.setdefault(where, []).append(node)
                # another track that crosses it without an end on it
                for hit in line_tree.query(line, predicate="crosses"):
                    crossing = line.intersection(lines[int(hit)])
                    if int(hit) != position and crossing.geom_type == "Point":
                        where = round(float(line.project(crossing)), 4)
                        if JOIN < where < length - JOIN:
                            cuts.setdefault(where, [])
                along = ((points[:, 0] - x1) * (x2 - x1) + (points[:, 1] - y1) * (y2 - y1)) / length
                across = np.abs((points[:, 0] - x1) * (y2 - y1) - (points[:, 1] - y1) * (x2 - x1)) / length
                foot = np.clip(along, 0.0, length)
                away = np.hypot(across, along - foot)
                hit = away <= width / 2.0 + reach + JOIN
                hit[2 * position] = hit[2 * position + 1] = False                # its own two ends
                ends_here = []                                       # (how far from the centre line, where, track end)
                for mark in np.flatnonzero(hit):
                    where = float(foot[mark])
                    where = 0.0 if where <= JOIN else (round(length, 4) if where >= length - JOIN else round(where, 4))
                    owner = owners[int(mark)]
                    if self.nodes[owner][0] == "point":              # the end of another track piece
                        cuts.setdefault(where, [])
                        ends_here.append((float(away[mark]), where, owner))
                    else:
                        cuts.setdefault(where, []).append(owner)
                # a piece of fill the track runs over without ending in it joins it where they overlap
                for number in fills_on.get(layer, ()):
                    polygon = self.pieces[number][1]
                    if polygon.distance(Point(x1, y1)) <= width / 2.0 or polygon.distance(Point(x2, y2)) <= width / 2.0:
                        continue                             # an end reaches it: joined there (_contacts)
                    shared = line.intersection(polygon.buffer(width / 2.0))
                    if shared.is_empty:
                        continue
                    where = round(float(line.project(shared.representative_point())), 4)
                    cuts.setdefault(min(max(where, 0.0), round(length, 4)), []).append(self.index[("piece", number)])
                ordered = sorted(cuts)
                nodes = {}
                for where in ordered:
                    spot = (x1 + (x2 - x1) * where / length, y1 + (y2 - y1) * where / length)
                    nodes[where] = (self._point(layer, spot, width), spot)
                    joins += [(nodes[where][0], owner) for owner in cuts[where]]
                if ends_here:
                    reaches.append({"line": ((x1, y1), (x2, y2)), "width": width, "key": (layer, position),
                                    "own": {nodes[where][0] for where in ordered},
                                    "ends": [(distance, nodes[where][0], owner) for distance, where, owner in ends_here]})
                for first, second in zip(ordered, ordered[1:]):
                    if second - first <= 1e-6:
                        continue
                    self._edge(nodes[first][0], nodes[second][0], uuid=uuid,
                               track=(layer, nodes[first][1], nodes[second][1], width, (second - first) * factor))
        # every track piece is known now: which of the track ends that reach a segment are joints of their own
        self._closed_known: Dict[tuple, bool] = {}
        for entry in reaches:
            joins += self._ends_that_join(entry)
        self.terminal_joins: List[Tuple[int, int]] = []          # (pad or via, point of a track): joined in _contacts
        for node, owner in joins:
            if self.nodes[owner][0] in ("pad", "via"):
                self.terminal_joins.append((owner, node))
            else:
                self._edge(node, owner)

    def _closed(self, number: int, shape, key) -> bool:
        """Track piece `number` touches the thing `shape` (a pad, a via, the copper of a track segment) at both
        its ends. Is the copper between them closed - no place without copper between the piece and the thing?
        Then touching it twice is one joint, not two ways. Measured on the copper itself: the ring from one end
        along the piece to the other end, to the nearest point of the thing, through it and back, less the copper
        of the piece, of the round ends at its two points and of the thing, leaves at most CLOSED_MM2."""
        known = self._closed_known.get((number, key))
        if known is None:
            edge = self.edges[number]
            _layer, start, end, width, _length = edge["track"]
            near_start = shapely.ops.nearest_points(shape, Point(start))[0]
            near_end = shapely.ops.nearest_points(shape, Point(end))[0]
            ring = [tuple(start), tuple(end), (near_end.x, near_end.y), (near_start.x, near_start.y)]
            known = True
            if len({(round(x, 6), round(y, 6)) for x, y in ring}) >= 3:
                region = Polygon(ring)
                if not region.is_valid:
                    region = region.buffer(0)
                if not region.is_empty and region.area > 1e-9:
                    copper_here = unary_union([
                        shape, LineString([start, end]).buffer(width / 2.0, 16),
                        Point(start).buffer(max(self.point_width.get(edge["a"], 0.0), width) / 2.0, 16),
                        Point(end).buffer(max(self.point_width.get(edge["b"], 0.0), width) / 2.0, 16)])
                    known = bool(region.difference(copper_here).area <= CLOSED_MM2)
            self._closed_known[(number, key)] = known
        return known

    def _ends_that_join(self, entry: dict) -> List[Tuple[int, int]]:
        """Of the track ends whose round caps reach the copper of ONE segment, those that are joints of their own:
        [(point on the segment, track end)].

        An end that hangs on the segment through track pieces with closed copper between them and the segment -
        the far end of a short piece that runs into it, the chords of an arc - only repeats the joint those
        pieces make: no contact. Of the ends of one such run that does not hang on the segment (a track that
        stops short of it, a track laid along it) the nearest is joined, once."""
        (x1, y1), (x2, y2) = entry["line"]
        length = math.hypot(x2 - x1, y2 - y1)
        half, own = entry["width"] / 2.0, entry["own"]
        shape = LineString([(x1, y1), (x2, y2)]).buffer(half, 16)

        def near(node: int) -> bool:
            _kind, _layer, x, y = self.nodes[node]
            along = min(max(((x - x1) * (x2 - x1) + (y - y1) * (y2 - y1)) / length, 0.0), length)
            return math.hypot(x - (x1 + (x2 - x1) * along / length),
                              y - (y1 + (y2 - y1) * along / length)) <= half + self.point_width.get(node, 0.0) / 2.0 + JOIN

        kept, settled = [], set()
        for _distance, cut, end in sorted(entry["ends"]):
            if end in settled or end in own:
                continue
            run, stack, hangs_on_it = {end}, [end], False
            while stack:
                node = stack.pop()
                for other, number in self.adjacent[node]:
                    if self.edges[number]["track"] is None or other in run:
                        continue
                    if not (other in own or (self.nodes[other][0] == "point" and near(other))):
                        continue                                 # this piece leaves the copper of the segment
                    if not self._closed(number, shape, ("segment",) + entry["key"]):
                        continue                                 # a place without copper between them: a way of its own
                    if other in own:
                        hangs_on_it = True
                    else:
                        run.add(other)
                        stack.append(other)
            settled |= run
            if not hangs_on_it:
                kept.append((cut, end))
        return kept

    def _joined_once(self, points: Dict[int, float], shape, key) -> List[int]:
        """Of the points of track that touch ONE pad or via ({point: how far from its middle}), those it is joined
        at: one per run of track pieces with closed copper between them and the pad or via, the point nearest its
        middle. The other points of the run reach it through the run."""
        kept, settled = [], set()
        for _distance, start in sorted((distance, node) for node, distance in points.items()):
            if start in settled:
                continue
            kept.append(start)
            run, stack = {start}, [start]
            while stack:
                node = stack.pop()
                for other, number in self.adjacent[node]:
                    if self.edges[number]["track"] is None or other in run or other not in points:
                        continue
                    if self._closed(number, shape, key):
                        run.add(other)
                        stack.append(other)
            settled |= run
        return kept

    def _contacts(self) -> None:
        """What touches what: a track end reaches as far as its round cap (half its width), a via as far as its
        land; a pad or a piece of fill is touched where that reach meets its copper. A pad or a via that several
        points of one run of track touch is joined to that run once, at the point nearest its middle
        (_joined_once): the other points reach it through the run, not beside it."""
        points: Dict[str, List[Tuple[int, float, float]]] = {}
        for node, key in enumerate(self.nodes):
            if key[0] == "point":
                points.setdefault(key[1], []).append((node, key[2], key[3]))
        arrays = {}
        for layer, entries in points.items():
            ids = np.array([entry[0] for entry in entries])
            xy = np.array([[entry[1], entry[2]] for entry in entries])
            arrays[layer] = (ids, xy, shapely.points(xy[:, 0], xy[:, 1]),
                             np.array([self.point_width.get(entry[0], 0.0) / 2.0 for entry in entries]))
        pieces_on: Dict[str, List[int]] = {}
        for number, (layer, _polygon, _zone) in enumerate(self.pieces):
            pieces_on.setdefault(layer, []).append(number)
        trees = {layer: STRtree([self.pieces[number][1] for number in numbers]) for layer, numbers in pieces_on.items()}

        def pieces_touching(layer: str, shape) -> List[int]:
            if layer not in trees:
                return []
            numbers = pieces_on[layer]
            return [numbers[int(hit)] for hit in trees[layer].query(shape, predicate="intersects")]

        pad_shapes = [pad.polygon() for _fp, pad in self.pads]
        pad_tree = STRtree(pad_shapes) if pad_shapes else None
        cut_at: Dict[int, List[int]] = {}                       # pad or via -> the points _tracks cut for it
        for terminal, point in self.terminal_joins:
            cut_at.setdefault(terminal, []).append(point)
        self.touching: Dict[int, set] = {}                      # pad or via -> every point of track that touches it

        def join_once(node: int, points: Dict[int, float], middle, shape) -> None:
            for other in cut_at.get(node, ()):
                if other not in points:
                    points[other] = math.hypot(self.nodes[other][2] - middle[0], self.nodes[other][3] - middle[1])
            if points:
                self.touching[node] = set(points)
                for other in self._joined_once(points, shape, ("terminal", node)):
                    self._edge(node, other)

        for number, (_fp, pad) in enumerate(self.pads):
            node = self.pad_node[number]
            polygon = pad_shapes[number]
            middle = (polygon.centroid.x, polygon.centroid.y)
            points: Dict[int, float] = {}
            for layer in pad.copper_layers:
                if layer in arrays:
                    ids, xy, spots, half = arrays[layer]
                    near = shapely.distance(polygon, spots) <= half + 1e-3
                    for other, (x, y) in zip(ids[near], xy[near]):
                        points[int(other)] = math.hypot(x - middle[0], y - middle[1])
                for piece in pieces_touching(layer, polygon.buffer(1e-3)):
                    self._edge(node, self.index[("piece", piece)])
            join_once(node, points, middle, polygon)
        for number, via in enumerate(self.vias):
            node = self.index[("via", number)]
            points = {}
            for layer in via.layers:
                if layer in arrays:
                    ids, xy, _spots, half = arrays[layer]
                    away = np.hypot(xy[:, 0] - via.x, xy[:, 1] - via.y)
                    near = away <= via.size / 2.0 + half + 1e-6
                    for other, distance in zip(ids[near], away[near]):
                        points[int(other)] = float(distance)
                for piece in pieces_touching(layer, via.shape):
                    self._edge(node, self.index[("piece", piece)])
            join_once(node, points, (via.x, via.y), Point(via.x, via.y).buffer(via.size / 2.0, 16))
            for hit in pad_tree.query(via.shape, predicate="intersects") if pad_tree is not None else ():
                pad = self.pads[int(hit)][1]
                if set(pad.copper_layers) & set(via.layers):
                    self._edge(node, self.pad_node[int(hit)])
        if pad_tree is not None:                             # pads that touch on a common layer
            for first, shape in enumerate(pad_shapes):
                for hit in pad_tree.query(shape.buffer(1e-3), predicate="intersects"):
                    second = int(hit)
                    if second > first and set(self.pads[first][1].copper_layers) & set(self.pads[second][1].copper_layers):
                        self._edge(self.pad_node[first], self.pad_node[second])
        if len(self.vias) > 1:                               # lands that overlap on a common layer
            xy = np.array([[via.x, via.y] for via in self.vias])
            size = np.array([via.size for via in self.vias])
            for first in range(len(self.vias) - 1):
                near = np.flatnonzero(np.hypot(xy[first + 1:, 0] - xy[first, 0], xy[first + 1:, 1] - xy[first, 1])
                                      <= (size[first + 1:] + size[first]) / 2.0)
                for offset in near:
                    second = first + 1 + int(offset)
                    if set(self.vias[first].layers) & set(self.vias[second].layers):
                        self._edge(self.index[("via", first)], self.index[("via", second)])
        for number, (layer, polygon, _zone) in enumerate(self.pieces):
            # fills of two zones of the net that meet (a zone of higher priority cuts its outline out of the other)
            for other in pieces_touching(layer, polygon.buffer(0.002)):
                if other > number:
                    self._edge(self.index[("piece", number)], self.index[("piece", other)])
            if layer not in arrays:
                continue
            ids, _xy, spots, half = arrays[layer]
            shapely.prepare(polygon)
            for other in ids[shapely.distance(polygon, spots) <= half + 1e-3]:
                self._edge(self.index[("piece", number)], int(other))

    # ------------------------------------------------------------------ sums of pad currents
    def side_sum(self, nodes) -> float:
        """Sum of the pad currents among `nodes`: the pads of one part count once, with the largest of them."""
        parts: Dict[str, float] = {}
        for node in nodes:
            if node in self.pad_amps:
                ref = self.pad_part[node]
                parts[ref] = max(parts.get(ref, 0.0), self.pad_amps[node])
        return float(sum(parts.values()))

    def reach(self, start: int, without_nodes=(), without_edge: Optional[int] = None) -> set:
        """Every node that can be reached from `start` when some nodes or one edge are taken out."""
        blocked = set(without_nodes)
        seen = {start}
        stack = [start]
        while stack:
            node = stack.pop()
            for other, edge in self.adjacent[node]:
                if edge == without_edge or other in blocked or other in seen:
                    continue
                seen.add(other)
                stack.append(other)
        return seen

    def bridges(self) -> set:
        """Edge ids whose removal splits the graph (Tarjan, without recursion)."""
        if self._bridges is not None:
            return self._bridges
        count = len(self.nodes)
        found = [-1] * count
        low = [0] * count
        bridges = set()
        clock = 0
        for root in range(count):
            if found[root] != -1:
                continue
            found[root] = low[root] = clock
            clock += 1
            stack = [(root, -1, iter(self.adjacent[root]))]
            while stack:
                node, came_by, neighbours = stack[-1]
                advanced = False
                for other, edge in neighbours:
                    if edge == came_by:
                        continue
                    if found[other] == -1:
                        found[other] = low[other] = clock
                        clock += 1
                        stack.append((other, edge, iter(self.adjacent[other])))
                        advanced = True
                        break
                    low[node] = min(low[node], found[other])
                if advanced:
                    continue
                stack.pop()
                if stack:
                    parent = stack[-1][0]
                    low[parent] = min(low[parent], low[node])
                    if low[node] > found[parent]:
                        bridges.add(came_by)
        self._bridges = bridges
        return bridges

    def components(self) -> Tuple[List[int], Dict[int, List[int]]]:
        """(component number of every node, {component: its pad nodes})."""
        if self._components is None:
            label = [-1] * len(self.nodes)
            pads: Dict[int, List[int]] = {}
            for root in range(len(self.nodes)):
                if label[root] != -1:
                    continue
                for node in self.reach(root):
                    label[node] = root
                    if node in self.pad_amps:
                        pads.setdefault(root, []).append(node)
            self._components = (label, pads)
        return self._components

    def small_side(self, edge: int) -> set:
        """The nodes on the smaller side of a bridge: both sides are walked in turn until one is complete."""
        entry = self.edges[edge]
        sides = [{entry["a"]}, {entry["b"]}]
        stacks = [[entry["a"]], [entry["b"]]]
        while True:
            for which in (0, 1):
                if not stacks[which]:
                    return sides[which]
                node = stacks[which].pop()
                for other, number in self.adjacent[node]:
                    if number != edge and other not in sides[which]:
                        sides[which].add(other)
                        stacks[which].append(other)

    def in_fill(self, edge: int) -> bool:
        """Does a track piece lie in zone fill of its own net (IN_FILL of its length or more)? Then it is no
        conductor of its own: the copper there is the fill."""
        if self._fills is None:
            by_layer: Dict[str, list] = {}
            for layer, polygon, _zone in self.pieces:
                by_layer.setdefault(layer, []).append(polygon)
            self._fills = {layer: unary_union(parts) for layer, parts in by_layer.items()}
        layer, start, end, _width, _length = self.edges[edge]["track"]
        fill = self._fills.get(layer)
        if fill is None:
            return False
        line = LineString([start, end])
        return line.length > 0 and line.intersection(fill).length >= IN_FILL * line.length

    def manual_spokes(self) -> Dict[int, Tuple[int, int, int]]:
        """ACCEPTANCE_NOTES N-011c: the track pieces that are MANUAL SPOKES of a pad -
        {edge: (pad node, piece node, node of the piece's end on the fill)}.

        One end of the piece lies in the copper of a pad; the other lies on zone fill of the net - the same connected
        piece of copper that the pad's own copper reaches (the spokes the pour gives the pad; fills of several zones
        of the net that meet are one piece of copper); and what of the piece lies outside the pad's copper is no
        longer than the thermal gap of that zone plus SPOKE_BEYOND_GAP (as N-011b measures a neck at a pad: from
        where the copper of the pad ends). KiCad counts such a track as one more spoke of the pad.
        It is part of the pad's connection to its pour - measured with the pour's spokes (measured_necks) - and no
        conductor of the net (piece_verdict): it can never carry more than its pad does. A longer piece, a piece to
        another piece of fill, or one that leaves a via stays what it was."""
        if self._spokes is not None:
            return self._spokes
        found: Dict[int, Tuple[int, int, int]] = {}
        pieces_at: Dict[int, set] = {}                       # node -> the pieces of fill that touch it
        fill_of: Dict[int, int] = {}                         # piece -> the copper it is one piece of: fills of zones
        for number in range(len(self.pieces)):               # of the net that meet are ONE piece of copper
            node = self.index[("piece", number)]
            for other, edge in self.adjacent[node]:
                if self.edges[edge]["track"] is None:
                    pieces_at.setdefault(other, set()).add(node)
            if node not in fill_of:
                fill_of[node] = node
                stack = [node]
                while stack:
                    current = stack.pop()
                    for other, edge in self.adjacent[current]:
                        if self.nodes[other][0] == "piece" and other not in fill_of and self.edges[edge]["track"] is None:
                            fill_of[other] = node
                            stack.append(other)
        pads_at: Dict[int, List[int]] = {}                   # point of track -> the pads whose copper it touches
        for terminal, points in getattr(self, "touching", {}).items():
            if terminal in self.pad_of and terminal in pieces_at:
                for point in points:
                    pads_at.setdefault(point, []).append(terminal)
        if pads_at:
            shapes: Dict[int, object] = {}
            for number, edge in enumerate(self.edges):
                if edge["track"] is None:
                    continue
                _layer, start, end, _width, length = edge["track"]
                for near, far, first, last in ((edge["a"], edge["b"], start, end), (edge["b"], edge["a"], end, start)):
                    on_fill = pieces_at.get(far)
                    if not on_fill or number in found:
                        continue
                    for pad in sorted(pads_at.get(near, ())):
                        reached = {fill_of[piece] for piece in pieces_at[pad]}       # the copper the pad's own spokes reach
                        common = sorted(piece for piece in on_fill if fill_of[piece] in reached)
                        if not common:
                            continue
                        if pad not in shapes:
                            shapes[pad] = self.pad_of[pad].polygon()
                        polygon = shapes[pad]
                        if polygon.distance(Point(first)) > JOIN or polygon.distance(Point(last)) <= JOIN:
                            continue                         # the end is not IN the pad, or the whole piece is
                        line = LineString([first, last])
                        outside = float(line.difference(polygon).length) * (length / line.length if line.length > 0 else 1.0)
                        mine = [piece for piece in common if piece in pieces_at[pad]]
                        piece = (mine or common)[0]           # the piece the pad itself touches, where the foot stands on it
                        gap = float(getattr(self.pieces[self.nodes[piece][1]][2], "thermal_gap", 0.0) or 0.0)
                        if outside <= gap + SPOKE_BEYOND_GAP + 1e-6:
                            found[number] = (pad, piece, far)
                            break
        self._spokes = found
        return found

    def edge_current(self, edge: int) -> Tuple[float, str]:
        """(amps, why) a track piece has to carry (N-011)."""
        if edge not in self.bridges():
            return self.amps, "mesh"
        side = self.small_side(edge)
        label, pads = self.components()
        everything = pads.get(label[self.edges[edge]["a"]], [])
        here = self.side_sum(node for node in everything if node in side)
        there = self.side_sum(node for node in everything if node not in side)
        return min(self.amps, here, there), "bridge"

    def neck_at_a_pad(self, edge: int) -> Optional[Tuple[object, float]]:
        """(pad, mm) when a bridge serves one pad and ends within NECK_AT_PAD of it along the copper: the pad and
        how far from it the far end of the piece is (N-016 point 5). None otherwise. The way is measured along
        the track pieces, and the pad is reached at the first point of track whose copper touches it (N-011b: the
        pad is joined to a run of track at ONE point, but it begins where its copper begins)."""
        if edge not in self.bridges():
            return None
        entry = self.edges[edge]
        side = self.small_side(edge)
        label, pads = self.components()
        everything = pads.get(label[entry["a"]], [])
        best = None
        for mine, start in ((side, entry["a"] if entry["a"] in side else entry["b"]),
                            (None, entry["b"] if entry["a"] in side else entry["a"])):
            served = [node for node in everything if (node in side) == (mine is not None)]
            if len(served) != 1:
                continue
            # along the copper from the end of the piece on this side to the one pad
            far = {start: 0.0}
            queue = [(0.0, start)]
            at_the_pad = self.touching.get(served[0], set()) | {served[0]}        # every point that touches its copper
            while queue:
                distance, node = heapq.heappop(queue)
                if node in at_the_pad:
                    node = served[0]
                    total = distance + entry["track"][4]
                    if best is None or total < best[1]:
                        best = (self.pad_of[node], total)
                    break
                if distance > far.get(node, math.inf):
                    continue
                for other, number in self.adjacent[node]:
                    if number == edge:
                        continue
                    step = self.edges[number]["track"][4] if self.edges[number]["track"] else 0.0
                    if distance + step <= NECK_AT_PAD and distance + step < far.get(other, math.inf):
                        far[other] = distance + step
                        heapq.heappush(queue, (distance + step, other))
        if best is None or best[1] > NECK_AT_PAD + 1e-6:
            return None
        return best

    # ------------------------------------------------------------------ via groups
    def via_groups(self) -> List[List[int]]:
        """Vias of the net within GROUP_DISTANCE of each other, chained: [[via index, ...], ...]."""
        count = len(self.vias)
        parent = list(range(count))

        def find(item: int) -> int:
            while parent[item] != item:
                parent[item] = parent[parent[item]]
                item = parent[item]
            return item

        if count > 1:
            xy = np.array([[via.x, via.y] for via in self.vias])
            for first in range(count - 1):
                near = np.flatnonzero(np.hypot(xy[first + 1:, 0] - xy[first, 0], xy[first + 1:, 1] - xy[first, 1])
                                      <= GROUP_DISTANCE + 1e-9)
                for offset in near:
                    parent[find(first + 1 + int(offset))] = find(first)
        groups: Dict[int, List[int]] = {}
        for number in range(count):
            groups.setdefault(find(number), []).append(number)
        return sorted(groups.values())

    def group_current(self, group: List[int]) -> Tuple[float, str]:
        """(amps, why) the vias of a group carry together (N-011)."""
        members = {self.index[("via", number)] for number in group}
        neighbours = sorted({other for node in members for other, _edge in self.adjacent[node]} - members)
        if not neighbours:
            return 0.0, "joins nothing"
        if len(neighbours) == 1:
            return 0.0, "dead end"
        # do the neighbours still hang together without the group? Walk from the first until all are met.
        wanted = set(neighbours[1:])
        seen = {neighbours[0]}
        stack = [neighbours[0]]
        while stack and wanted:
            node = stack.pop()
            for other, _edge in self.adjacent[node]:
                if other in members or other in seen:
                    continue
                seen.add(other)
                wanted.discard(other)
                stack.append(other)
        if not wanted:
            return self.amps, "one of several ways"
        return self.split_current(members, neighbours), "the only way"

    def split_current(self, members: set, neighbours) -> float:
        """What can flow through `members` when they are the only way between the parts the net falls into
        without them (N-011): the largest of min(part, rest) over the parts, never more than the net's current."""
        parts, done = [], set()
        for node in neighbours:
            if node in done:
                continue
            side = self.reach(node, without_nodes=members)
            done |= side
            parts.append(side)
        sums = [self.side_sum(side) for side in parts]
        total = sum(sums)
        return min(self.amps, max(min(value, total - value) for value in sums))

    def bodies(self) -> Tuple[List[int], Dict[int, set]]:
        """The pieces of copper of the net: what hangs together without any via (a through-hole pad joins its
        layers). (body of every node, -1 for a via; {body: its nodes})."""
        if self._bodies is None:
            via_nodes = {self.index[("via", number)] for number in range(len(self.vias))}
            label = [-1] * len(self.nodes)
            members: Dict[int, set] = {}
            for root in range(len(self.nodes)):
                if root in via_nodes or label[root] != -1:
                    continue
                reached = self.reach(root, without_nodes=via_nodes)
                members[root] = reached
                for node in reached:
                    label[node] = root
            self._bodies = (label, members)
        return self._bodies

    def judged_via_groups(self) -> Tuple[List[dict], int]:
        """The layer changes E11 judges: ([{"vias": [index], "amps", "why", "pads": [names]}], groups without current).

        N-011: the vias of the net within 2 mm of each other, chained, are a group; a group that is the only way
        between two parts of the net carries the bridge current; one that carries nothing is no item.
        N-019c: a group that is one of several ways is not judged alone with the net's current. Parallel vias share
        the current: a piece of copper (what hangs together without any via) is taken out, and all the vias that
        join it to ONE part of what is left are one group, however far apart they lie. Their current is what can
        flow between that part and the rest: the smaller of the two sums of pad currents, at most the net's
        current. A via that only doubles a joint inside one piece joins nothing and is not measured."""
        found: Dict[frozenset, dict] = {}
        idle = 0
        several: List[List[int]] = []
        for group in self.via_groups():
            current, why = self.group_current(group)
            if why == "one of several ways":
                several.append(group)
            elif current > 0:
                found[frozenset(group)] = {"vias": list(group), "amps": current, "why": why, "pads": []}
            else:
                idle += 1
        if several:
            parallel = {number for group in several for number in group}
            label, members = self.bodies()
            everything = set(range(len(self.nodes)))
            attached: Dict[int, set] = {}
            for number in range(len(self.vias)):
                for other, _edge in self.adjacent[self.index[("via", number)]]:
                    if label[other] != -1:
                        attached.setdefault(label[other], set()).add(number)
            judged: set = set()
            for body in sorted(attached):
                if not attached[body] & parallel:
                    continue
                seen: set = set()
                for number in sorted(attached[body]):
                    start = self.index[("via", number)]
                    if start in seen:
                        continue
                    part = self.reach(start, without_nodes=members[body])
                    seen |= part
                    vias = {other for other in attached[body] if self.index[("via", other)] in part}
                    if not vias & parallel:
                        continue                               # an only-way group: judged above as it is
                    current = min(self.amps, self.side_sum(part), self.side_sum(everything - part))
                    if current <= 0:
                        continue
                    judged |= vias
                    key = frozenset(vias)
                    if key not in found or found[key]["amps"] < current:
                        pads = sorted(str(self.nodes[node][1]) for node in members[body]
                                      if self.pad_amps.get(node, 0.0) > 0)
                        found[key] = {"vias": sorted(vias), "amps": current,
                                      "why": "all vias between one piece of copper and the rest", "pads": pads}
            idle += sum(1 for group in several if not judged.intersection(group))
        groups = sorted(found.values(), key=lambda entry: entry["vias"])
        return groups, idle


def copper_graph(context: Context, net: str) -> CopperGraph:
    cache = context.__dict__.setdefault("_copper_graphs", {})
    if net not in cache:
        cache[net] = CopperGraph(context, net)
    return cache[net]


def open_connections(context: Context, nets=None) -> Dict[str, int]:
    """Open connections per net read from the copper itself: the number of groups its pads fall into, less one.
    For a board whose list of unconnected items in KiCad's report is cut off at 499 (N-018). On the boards
    measured the graph agrees with KiCad's connectivity net for net."""
    out: Dict[str, int] = {}
    for net, pads in context.board.net_pads().items():
        if not net or len(pads) < 2 or (nets is not None and net not in nets):
            continue
        _label, parts = CopperGraph(context, net).components()
        if len(parts) > 1:
            out[net] = len(parts) - 1
    return dict(sorted(out.items()))


# --------------------------------------------------------------------------------------------- necks of a zone fill
def terminal_shape(graph: CopperGraph, node: int, layer: str):
    """The copper of a pad, via or track end that hangs on a piece of fill, or None."""
    key = graph.nodes[node]
    if key[0] == "pad":
        return graph.pad_of[node].polygon()
    if key[0] == "via":
        return graph.vias[key[1]].shape
    if key[0] == "point":
        return Point(key[2], key[3]).buffer(max(graph.point_width.get(node, 0.0) / 2.0, 0.05))
    return graph.pieces[key[1]][1]                           # the fill of another zone of the net that meets this one


def sides_of_piece(graph: CopperGraph, piece_node: int) -> List[dict]:
    """What a piece of fill joins: the things that hang on it, grouped by what still hangs together when the
    piece is taken out. [{"terminals": [nodes], "amps": the current the fill has to pass to this side}]"""
    terminals = sorted({other for other, _edge in graph.adjacent[piece_node]})
    label, pads = graph.components()
    everything = pads.get(label[piece_node], [])
    sides, seen = [], set()
    for node in terminals:
        if node in seen:
            continue
        reached = graph.reach(node, without_nodes={piece_node})
        seen |= reached
        here = graph.side_sum(pad for pad in everything if pad in reached)
        there = graph.side_sum(pad for pad in everything if pad not in reached)
        sides.append({"terminals": [other for other in terminals if other in reached],
                      "amps": min(graph.amps, here, there)})
    return sides


def ring_neck(shape, polygon, others=None) -> Optional[float]:
    """The narrowest total width (mm) of fill that reaches a group of pads: the copper crossing rings round it.
    The rings stay inside the gap to the other sides of the piece; None when another side is so near that there
    is no room for a ring (the two are joined directly)."""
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


LOCATED = ("at", "_side", "_rest", "_below", "_piece")        # what measured_necks(..., locate=True) adds to a neck


def located_necks(context: Context, graph: CopperGraph) -> List[dict]:
    """measured_necks(context, graph, locate=True), measured ONCE per graph (K-022): HR-SI-08 (5) and HR-PWR-01 (b)
    ask for the same necks of the same graph, and HR-PWR-01 asked twice. Copies are handed out: the gate writes
    the place it finds into a neck."""
    cached = graph.__dict__.get("_located")
    if cached is None or cached[0] != NECK_CURRENT:
        cached = (NECK_CURRENT, measured_necks(context, graph, locate=True))
        graph.__dict__["_located"] = cached
    return [dict(neck) for neck in cached[1]]


def zone_necks(context: Context, graph: CopperGraph) -> List[dict]:
    """The necks of every piece of fill that is the only way between two or more sides of the net:
    [{layer, ratio, width_mm, required_mm, amps, where, kind}]. With NECK_CURRENT "net" every side counts with the
    net's current. Measured once per graph (E10 and the hard-rule gate ask for the same necks)."""
    cached = graph.__dict__.get("_necks")
    if cached is not None and cached[0] == NECK_CURRENT:
        return [dict(neck) for neck in cached[1]]
    located = graph.__dict__.get("_located")
    if located is not None and located[0] == NECK_CURRENT:
        # K-022: the gate has measured this graph already, with the places - the same necks without them
        found = [{key: value for key, value in neck.items() if key not in LOCATED} for neck in located[1]]
    else:
        found = measured_necks(context, graph)
    graph.__dict__["_necks"] = (NECK_CURRENT, [dict(neck) for neck in found])
    return found


def pinch(polygon, mine, rest, width: float, kept: Optional[dict] = None) -> Optional[Tuple[float, float]]:
    """Where a fill is narrowest between two groups of terminals: thinned by a little more than its widest way
    the fill falls apart between them; the point half-way between the part that still reaches the one group and
    the part that reaches the other. None when that cannot be told.

    `kept` (K-022): a dict of the caller's in which the thinned fill is kept per (piece, width) - many necks of one
    piece end at the same width, and the erosion of a board-wide pour is what this function costs."""
    step = max(0.04, 0.05 * width)
    if kept is None:
        parts = copper._polygons(polygon.buffer(-(width + step) / 2.0))
    else:
        key = (id(polygon), width + step)
        if key not in kept:
            kept[key] = (polygon, copper._polygons(polygon.buffer(-(width + step) / 2.0)))     # the piece is held: its id stays its own
        parts = kept[key][1]
    reach = (width + step) / 2.0 + 0.05
    grown_mine, grown_rest = mine.buffer(reach), rest.buffer(reach)
    first = [part for part in parts if part.intersects(grown_mine)]
    second = [part for part in parts if part.intersects(grown_rest)]
    if any(part in second for part in first):
        return None                                   # still joined at this width
    here = unary_union(first) if first else mine
    there = unary_union(second) if second else rest
    if here.is_empty or there.is_empty:
        return None
    a, b = shapely.ops.nearest_points(here, there)
    return round((a.x + b.x) / 2.0, 2), round((a.y + b.y) / 2.0, 2)


def steps_for(below: float, ruler: float) -> int:
    """How often the search between 0 and `below` is halved so that the width it finds is exact to `ruler` mm:
    at least the 7 halvings of E10, at most 16."""
    if ruler <= 0 or below <= ruler:
        return 7
    return max(7, min(16, int(math.ceil(math.log2(below / ruler)))))


def neck_on(neck: dict, fill, ruler: Optional[float] = None) -> Optional[float]:
    """The same neck - the same two groups of pads, vias and track ends - measured on ANOTHER fill of its zone
    (hard rule HR-SI-08, ACCEPTANCE_NOTES N-023: the fill of the input; the fill of the result without the run's
    vias of other nets). `neck` comes from measured_necks(..., locate=True). mm; a neck inside the fill is only
    measured up to the width its current needs. None when that fill does not reach the place.

    `ruler` (mm): how exactly the widest way through the fill is searched. None: the 7 halvings of E10 (0.018 mm
    on a width of 2.3 mm). The gate COMPARES widths - result against input, with against without the run's vias -
    to 0.01 mm and therefore measures all of them, the result's own fill included, with a ruler of 0.001 mm: a
    comparison is never finer than its ruler. (The copper that reaches a side - "fill at ..." - is a length on
    rings and needs no search.)"""
    parts = [part for part in copper._polygons(fill) if part.intersects(neck["_piece"])] if fill is not None else []
    if not parts:
        return None
    polygon = unary_union(parts) if len(parts) > 1 else parts[0]
    if neck["kind"].startswith("fill at"):
        return ring_neck(neck["_side"], polygon, neck["_rest"])
    steps = 7 if ruler is None else steps_for(neck["_below"], ruler)
    return widest_way(polygon, neck["_side"], neck["_rest"], neck["_below"], steps)


def necks_on(pairs: list, ruler: Optional[float] = None) -> List[Optional[float]]:
    """neck_on() for MANY necks (K-022): [(neck, fill)] -> [mm | None], the same numbers neck by neck.
    The parts of a fill that meet a piece are found and united once per (fill, piece) - by the OBJECTS: hand in the
    same fill object for the necks of one zone and layer -, and the necks inside one such polygon with one `_below`
    are searched together (widest_ways: each erosion of the piece once). `fill at ...` is the length on rings, neck
    by neck, as in neck_on. A neck whose fill is None, or does not reach its place, gets None."""
    found: List[Optional[float]] = [None] * len(pairs)
    polygons: Dict[Tuple[int, int], object] = {}
    together: Dict[tuple, List[int]] = {}
    for position, (neck, fill) in enumerate(pairs):
        if fill is None:
            continue
        key = (id(fill), id(neck["_piece"]))
        if key not in polygons:
            parts = [part for part in copper._polygons(fill) if part.intersects(neck["_piece"])]
            polygons[key] = (unary_union(parts) if len(parts) > 1 else parts[0]) if parts else None
        polygon = polygons[key]
        if polygon is None:
            continue
        if neck["kind"].startswith("fill at"):
            found[position] = ring_neck(neck["_side"], polygon, neck["_rest"])
            continue
        steps = 7 if ruler is None else steps_for(neck["_below"], ruler)
        together.setdefault(key + (neck["_below"], steps), []).append(position)
    for key, positions in together.items():
        widths = widest_ways(polygons[key[:2]], [(pairs[position][0]["_side"], pairs[position][0]["_rest"]) for position in positions],
                             key[2], key[3])
        for position, width in zip(positions, widths):
            found[position] = width
    return found


def measured_necks(context: Context, graph: CopperGraph, locate: bool = False) -> List[dict]:
    """The measurement behind zone_necks. `locate` (the hard-rule gate): a neck below its width also gets "at" -
    the place where it is narrowest - and what neck_on() needs to measure the same neck on another fill
    ("_side", "_rest", "_below", "_piece": geometry, not for check.json).

    ACCEPTANCE_NOTES N-011c: the manual spokes of a pad (CopperGraph.manual_spokes) count as copper of the piece of
    fill they end on - the pad's current is asked of the pour's spokes and these tracks together; such a neck
    carries "manual_spokes": how many."""
    found = []
    spokes_of: Dict[int, list] = {}                   # piece node -> [(edge, pad node, node of its end on the fill)]
    for edge, (pad, piece, foot) in graph.manual_spokes().items():
        spokes_of.setdefault(piece, []).append((edge, pad, foot))
    for number, (layer, polygon, zone) in enumerate(graph.pieces):
        piece_node = graph.index[("piece", number)]
        sides = sides_of_piece(graph, piece_node)
        if len(sides) < 2:
            continue                                  # the fill joins nothing that is not joined without it
        touching = {other for other, _edge in graph.adjacent[piece_node]}
        spokes = [entry for entry in spokes_of.get(piece_node, []) if entry[1] in touching]
        if spokes:
            # N-011c: a manual spoke is copper of its pad's connection to this piece of fill - measured with the
            # spokes the pour gives the pad. Its end on the fill is the foot of the spoke, not a thing that hangs on
            # the fill (unless another track goes on from there). (A spoke whose pad hangs on ANOTHER piece of the
            # same copper - the fill of a second zone that meets this one - changes nothing here: its foot is a
            # track end on this piece like any other.)
            laid = {edge for edge, _pad, _foot in spokes}
            copper_of = []
            for edge in sorted(laid):
                _layer, start, end, width, _length = graph.edges[edge]["track"]
                copper_of.append(LineString([start, end]).buffer(width / 2.0))
            with_spokes = unary_union([polygon] + copper_of)
            if with_spokes.geom_type == "Polygon":
                polygon = with_spokes
            feet = {foot for _edge, _pad, foot in spokes
                    if all(other in laid for _node, other in graph.adjacent[foot] if graph.edges[other]["track"] is not None)}
            for side in sides:
                kept = [node for node in side["terminals"] if node not in feet]
                side["manual_spokes"] = sum(1 for _edge, pad, _foot in spokes if pad in side["terminals"])
                side["terminals"] = kept or side["terminals"]
        if NECK_CURRENT == "net":
            for side in sides:
                side["amps"] = graph.amps
        carrying = [side for side in sides if side["amps"] > 0]
        for side in carrying:
            side["shape"] = unary_union([terminal_shape(graph, node, layer) for node in side["terminals"]])
            side["width"], _inputs = required_width(context, graph.net, layer, side["amps"])
            first = graph.nodes[side["terminals"][0]]
            side["name"] = ("a track end" if first[0] == "point" else "another zone" if first[0] == "piece"
                            else f"{first[0]} {first[1]}") + (
                f" and {len(side['terminals']) - 1} more" if len(side["terminals"]) > 1 else "")
            side["where"] = (round(side["shape"].centroid.x, 2), round(side["shape"].centroid.y, 2))
        for side in carrying:
            # (a) the copper that reaches this side
            others = unary_union([terminal_shape(graph, node, layer) for other in sides if other is not side
                                  for node in other["terminals"]])
            neck = ring_neck(side["shape"], polygon, others)
            if neck is None:
                continue
            found.append({"layer": layer, "ratio": neck / side["width"], "width_mm": neck, "required_mm": side["width"],
                          "amps": side["amps"], "why": "fill, the only way", "kind": f"fill at {side['name']}",
                          "where": side["where"], "zone": str(zone.uuid)})
            if side.get("manual_spokes"):
                found[-1].update(manual_spokes=side["manual_spokes"],
                                 why=f"fill and {side['manual_spokes']} manual spoke(s), the only way")
            if locate and neck < side["width"] - 1e-9:
                found[-1].update(at=side["where"], _side=side["shape"], _rest=others, _below=side["width"], _piece=polygon)
        # (b) the widest way inside the fill between the sides that carry current
        if len(carrying) < 2:
            continue
        full, _inputs = required_width(context, graph.net, layer, graph.amps)
        at_full = copper._polygons(polygon.buffer(-full / 2.0))      # K-022: the piece thinned by the net's width, ONCE for (b)
        clusters = fill_groups(polygon, [side["shape"] for side in carrying], full, parts=at_full)
        if len(clusters) < 2 and sum(len(cluster) for cluster in clusters) == len(carrying):
            continue                                  # no neck below the width the net's current needs
        main = max(clusters, key=lambda members: sum(carrying[index]["amps"] for index in members)) if clusters else []
        thinned: Dict[float, list] = {}
        thinned_at: Dict[float, float] = {}           # the exact width each of them was thinned by
        rows = []                                     # in the order of the sides: a finished entry, or what is searched
        for index, side in enumerate(carrying):
            if index in main:
                continue
            rest = unary_union([other["shape"] for position, other in enumerate(carrying) if position != index])
            entry = {"layer": layer, "required_mm": side["width"], "amps": side["amps"], "why": "fill, the only way",
                     "kind": f"neck in the fill towards {side['name']}", "where": side["where"], "zone": str(zone.uuid)}
            if side.get("manual_spokes"):
                entry.update(manual_spokes=side["manual_spokes"],
                             why=f"fill and {side['manual_spokes']} manual spoke(s), the only way")
            key = round(side["width"], 3)
            if side["width"] < full - 1e-6:
                if key not in thinned:
                    thinned[key] = copper._polygons(polygon.buffer(-side["width"] / 2.0))
                    thinned_at[key] = side["width"]
                if joined(thinned[key], side["shape"], rest, side["width"]):
                    rows.append((dict(entry, ratio=1.0, width_mm=side["width"], at_least=True), None, None, None))
                    continue
            rows.append((entry, side, rest, min(side["width"], full)))
        # K-022: the sides that are searched share the erosions of their piece (widest_ways: the same search for each,
        # level by level) - it was one search a side, 1 + 7 erosions of the WHOLE piece each: 221 ground pads without a
        # pad current on lumenpnp_mobo, each a side at the net's 29 A, thinned a board-wide pour thousands of times
        searched: Dict[float, List[int]] = {}
        for position, (_entry, side, _rest, below) in enumerate(rows):
            if side is not None:
                searched.setdefault(below, []).append(position)
        widths: Dict[int, float] = {}
        for below, positions in searched.items():
            # the search begins with the piece thinned by `below` itself - and that erosion is made already where
            # `below` is the net's width (the clusters) or the very width a side was tried with above: handed on
            first = at_full if below == full else thinned.get(round(below, 3)) if thinned_at.get(round(below, 3)) == below else None
            widths.update(zip(positions, widest_ways(polygon, [(rows[position][1]["shape"], rows[position][2])
                                                               for position in positions], below, first=first)))
        pinched: dict = {}
        for position, (entry, side, rest, below) in enumerate(rows):
            if side is None:
                found.append(entry)
                continue
            neck = widths[position]
            found.append(dict(entry, ratio=neck / side["width"], width_mm=neck))
            if locate and neck < side["width"] - 1e-9:
                found[-1].update(at=pinch(polygon, side["shape"], rest, neck, kept=pinched) or side["where"], _side=side["shape"],
                                 _rest=rest, _below=below, _piece=polygon)
    return found


def fill_groups(polygon, shapes: list, width: float, parts: Optional[list] = None) -> List[List[int]]:
    """Which of the shapes are joined by copper at least `width` wide: the fill is thinned by that width and the
    shapes that reach the same remaining part belong together. -> lists of indices into `shapes`; a shape the
    thinned fill does not reach at all is in no list (the ring round it measures its own connection).
    `parts` (K-022): the thinned fill - copper._polygons(polygon.buffer(-width / 2.0)) - where the caller has it and
    goes on using it; None: it is made here."""
    if parts is None:
        parts = copper._polygons(polygon.buffer(-width / 2.0))
    parent = list(range(len(shapes)))

    def find(item: int) -> int:
        while parent[item] != item:
            parent[item] = parent[parent[item]]
            item = parent[item]
        return item

    reached = set()
    grown = [shape.buffer(width / 2.0 + 0.05) for shape in shapes]
    for part in parts:
        members = [index for index, shape in enumerate(grown) if part.intersects(shape)]
        reached.update(members)
        for other in members[1:]:
            parent[find(other)] = find(members[0])
    groups: Dict[int, List[int]] = {}
    for index in sorted(reached):
        groups.setdefault(find(index), []).append(index)
    return list(groups.values())


def joined(parts: list, mine, rest, width: float) -> bool:
    """Is one of the parts of a thinned fill reached by both sides? (A side reaches a part when it lies within
    half the width the fill was thinned by.)"""
    grown_mine, grown_rest = mine.buffer(width / 2.0 + 0.05), rest.buffer(width / 2.0 + 0.05)
    return any(part.intersects(grown_mine) and part.intersects(grown_rest) for part in parts)


def widest_way(polygon, mine, rest, below: float, steps: int = 7) -> float:
    """Width (mm) of the widest way through the fill between two groups of terminals, searched between 0 and
    `below`."""
    if joined(copper._polygons(polygon.buffer(-below / 2.0)), mine, rest, below):
        return below
    low, high = 0.0, below
    for _step in range(steps):
        middle = (low + high) / 2.0
        if joined(copper._polygons(polygon.buffer(-middle / 2.0)), mine, rest, middle):
            low = middle
        else:
            high = middle
    return low


def widest_ways(polygon, sides: list, below: float, steps: int = 7, first: Optional[list] = None) -> List[float]:
    """widest_way() for MANY sides of one piece at one `below` (K-022): [(mine, rest)] -> [mm], the same numbers.
    Every side is searched exactly as widest_way searches it - the same halving, the same test on the same thinned
    fill - but level by level: the sides that ask for the same width at a level share ONE erosion of the piece, and
    it is dropped before the next is made (one thinned pour in memory at a time). An erosion is a pure function of
    the piece and the width, so nothing a side is told can differ from what widest_way tells it.
    `first`: the parts of the piece thinned by `below` itself - copper._polygons(polygon.buffer(-below / 2.0)) -
    where the caller has made that erosion already (measured_necks has: for its clusters); None: it is made here."""
    if not sides:
        return []
    found: List[Optional[float]] = [None] * len(sides)
    bounds: Dict[int, Tuple[float, float]] = {}
    parts = first if first is not None else copper._polygons(polygon.buffer(-below / 2.0))
    for index, (mine, rest) in enumerate(sides):
        if joined(parts, mine, rest, below):
            found[index] = below
        else:
            bounds[index] = (0.0, below)
    for _step in range(steps):
        asked: Dict[float, List[int]] = {}
        for index, (low, high) in bounds.items():
            asked.setdefault((low + high) / 2.0, []).append(index)
        for middle, members in asked.items():
            parts = copper._polygons(polygon.buffer(-middle / 2.0))
            for index in members:
                mine, rest = sides[index]
                low, high = bounds[index]
                bounds[index] = (middle, high) if joined(parts, mine, rest, middle) else (low, middle)
    for index, (low, _high) in bounds.items():
        found[index] = low
    return found


# --------------------------------------------------------------------------------------------- fills in parallel
def clusters(graph: CopperGraph) -> Tuple[Dict[int, int], Dict[int, float]]:
    """What hangs together WITHOUT any zone fill of the net: ({node: cluster}, {cluster: sum of its pad currents})."""
    blocked = {node for node, key in enumerate(graph.nodes) if key[0] == "piece"}
    cluster_of: Dict[int, int] = {}
    sums: Dict[int, float] = {}
    for node in range(len(graph.nodes)):
        if node in blocked or node in cluster_of:
            continue
        reached = graph.reach(node, without_nodes=blocked)
        for other in reached:
            cluster_of[other] = node
        sums[node] = graph.side_sum(reached)
    return cluster_of, sums


def fills_in_parallel(context: Context, graph: CopperGraph, limit_mm: float = 40.0, adopt_mm: float = 5.0) -> List[dict]:
    """Zone fills of one net that join the SAME two groups of pads on several layers (measurement for
    ACCEPTANCE_NOTES N-017). For every pair of clusters - what hangs together without the fills - that both
    carry current: per layer the widest way through the fill between them, the width that layer needs for the
    current the two can exchange, the ratio, and the sum of the ratios over the layers.

    [{"a": name, "b": name, "amps", "layers": {layer: {"neck_mm", "required_mm", "ratio"}}, "sum_of_ratios"}]"""
    cluster_of, sums = clusters(graph)
    # regions: fills of the net on one layer that meet are one region
    piece_nodes = [graph.index[("piece", number)] for number in range(len(graph.pieces))]
    region_of: Dict[int, int] = {}
    for node in piece_nodes:
        if node in region_of:
            continue
        stack = [node]
        region_of[node] = node
        while stack:
            current = stack.pop()
            for other, _edge in graph.adjacent[current]:
                if graph.nodes[other][0] == "piece" and other not in region_of:
                    region_of[other] = node
                    stack.append(other)
    # a via that hangs on fills only belongs to the nearest group of pads within `adopt_mm`: it is how that
    # group reaches the fills of the other layers
    live = {cluster: unary_union([graph.pad_of[node].polygon() for node, owner in cluster_of.items()
                                  if owner == cluster and node in graph.pad_of])
            for cluster, total in sums.items() if total > 0}
    adopted: Dict[int, int] = {}
    for node, key in enumerate(graph.nodes):
        if key[0] != "via" or sums.get(cluster_of.get(node, -1), 0.0) > 0:
            continue
        via = graph.vias[key[1]]
        near = [(shape.distance(Point(via.x, via.y)), cluster) for cluster, shape in live.items()]
        if near and min(near)[0] <= adopt_mm:
            adopted[node] = min(near)[1]
    regions: Dict[int, dict] = {}
    for number, node in enumerate(piece_nodes):
        layer, polygon, _zone = graph.pieces[number]
        region = regions.setdefault(region_of[node], {"layer": layer, "polygons": [], "terminals": {}})
        region["polygons"].append(polygon)
        for other, _edge in graph.adjacent[node]:
            if graph.nodes[other][0] == "piece":
                continue
            owner = cluster_of[other] if sums.get(cluster_of[other], 0.0) > 0 else adopted.get(other)
            if owner is not None:
                region["terminals"].setdefault(owner, []).append(other)
    for region in regions.values():
        region["shape"] = unary_union(region["polygons"])

    def name(cluster: int) -> str:
        pads = sorted(graph.nodes[node][1] for node, owner in cluster_of.items() if owner == cluster and node in graph.pad_amps)
        return ", ".join(pads[:3]) + (f" and {len(pads) - 3} more" if len(pads) > 3 else "")

    pairs: Dict[Tuple[int, int], dict] = {}
    for region in regions.values():
        live = sorted(cluster for cluster in region["terminals"] if sums.get(cluster, 0.0) > 0)
        for position, first in enumerate(live):
            for second in live[position + 1:]:
                amps = min(graph.amps, sums[first], sums[second])
                layer = region["layer"]
                needed, _inputs = required_width(context, graph.net, layer, amps)
                mine = unary_union([terminal_shape(graph, node, layer) for node in region["terminals"][first]])
                rest = unary_union([terminal_shape(graph, node, layer) for node in region["terminals"][second]])
                neck = widest_way(region["shape"], mine, rest, min(needed, limit_mm), steps=10)
                entry = pairs.setdefault((first, second), {"a": name(first), "b": name(second), "amps": amps, "layers": {}})
                known = entry["layers"].get(layer)
                if known is None or neck > known["neck_mm"]:
                    entry["layers"][layer] = {"neck_mm": round(neck, 3), "required_mm": round(needed, 3),
                                              "ratio": round(neck / needed, 4) if needed > 0 else None}
    out = []
    for entry in pairs.values():
        entry["sum_of_ratios"] = round(sum(value["ratio"] or 0.0 for value in entry["layers"].values()), 4)
        out.append(entry)
    return sorted(out, key=lambda entry: (-entry["amps"], entry["sum_of_ratios"]))


# --------------------------------------------------------------------------------------------- E10
def piece_verdict(context: Context, graph: CopperGraph, number: int) -> Optional[dict]:
    """What E10 says about ONE track piece (edge `number` of the graph): {"ratio", "layer", "width_mm",
    "required_mm", "amps", "why", "kind": "track", "where", "uuid", "neck": bool}; None for a piece that is part
    of a zone fill of its own net (N-019a: judged with the fill) and for a manual spoke (N-011c: judged with the
    spokes the pour gives its pad). The hard-rule gate judges the pieces a run laid with the same function."""
    layer, start, end, width, _length = graph.edges[number]["track"]
    if graph.in_fill(number) or number in graph.manual_spokes():
        return None                                   # N-011c: a manual spoke is judged with its pad's spokes
    net = graph.net
    current, why = graph.edge_current(number)
    needed, _inputs = required_width(context, net, layer, current)
    at_pad = False
    if width < needed and current > 0:
        neck = graph.neck_at_a_pad(number)                  # N-016: as narrow as the pad it serves, for 2 mm
        if neck is not None:
            pad, _reach = neck
            floor, _inputs = required_width(context, net, layer, 0.0)
            allowed = max(min(pad.w, pad.h), floor)
            if allowed < needed:
                needed, why, at_pad = allowed, f"neck at pad {pad.name}", True
    ratio = width / needed if needed > 0 else math.inf
    return {"ratio": ratio, "layer": layer, "width_mm": width, "required_mm": needed, "amps": current, "why": why,
            "kind": "track", "where": (round((start[0] + end[0]) / 2.0, 2), round((start[1] + end[1]) / 2.0, 2)),
            "uuid": graph.edges[number]["uuid"], "neck": at_pad}


def check_e10(context: Context) -> dict:
    name = "track width for the current"
    items = []
    for net in context.nets_with_current():
        amps = context.net_current(net)
        if not context.is_routed(net):
            entry = context.unrouted_item(net, limit=1.0, unit="ratio")
            entry["amps"] = amps
            items.append(entry)
            continue
        graph = copper_graph(context, net)
        worst = None
        # with the net's current every piece has its smallest possible ratio: the narrowest first, and no piece
        # further down the list can be worse than the worst one found
        order = []
        for number, edge in enumerate(graph.edges):
            if edge["track"] is not None:
                needed, _inputs = required_width(context, net, edge["track"][0], graph.amps)
                order.append((edge["track"][3] / needed if needed > 0 else math.inf, number))
        order.sort()
        pieces, bridges = len(order), sum(1 for _ratio, number in order if number in graph.bridges())
        covered = necks_at_pads = 0
        for lowest, number in order:
            if worst is not None and lowest >= worst["ratio"]:
                break
            verdict = piece_verdict(context, graph, number)
            if verdict is None:
                if graph.in_fill(number):
                    covered += 1                      # this copper is part of a zone fill: judged with the fill
                continue                              # (a manual spoke: judged with the spokes of its pad, N-011c)
            if verdict.pop("neck"):
                necks_at_pads += 1
            if worst is None or verdict["ratio"] < worst["ratio"]:
                worst = verdict
        necks = zone_necks(context, graph)
        for neck in necks:                            # a neck that is only known to be wide enough comes last
            if not neck.get("at_least") and (worst is None or neck["ratio"] < worst["ratio"]):
                worst = neck
        if worst is None and necks:
            worst = necks[0]
        if worst is None:
            items.append({"item": net, "value": None, "limit": 1.0, "unit": "ratio", "pass": True, "amps": amps,
                          "note": "no track and no zone fill between its pads: nothing to measure"})
            continue
        value = round(min(worst["ratio"], 99.0), 3)
        items.append({"item": net, "value": value, "limit": 1.0, "unit": "ratio", "pass": bool(worst["ratio"] >= 1.0 - 1e-6),
                      "amps": amps,
                      "note": f"{worst['kind']} on {worst['layer']} at ({worst['where'][0]}, {worst['where'][1]}): "
                              f"{worst['width_mm']:.3f} mm for {worst['amps']:g} A ({worst['why']}), needs "
                              f"{worst['required_mm']:.3f} mm",
                      "worst": {key: (round(value_, 4) if isinstance(value_, float) else value_) for key, value_ in worst.items()},
                      "track_pieces": pieces, "bridges": bridges, "zone_necks": len(necks),
                      "track_pieces_in_fill": covered, "necks_at_pads": necks_at_pads})
        if graph.manual_spokes():                     # N-011c: named only where there are any
            items[-1]["manual_spokes"] = len(graph.manual_spokes())
    return {"name": name, "items": items, "neck_current": NECK_CURRENT,
            "definition": "current of a track piece: the net's current, or for a bridge the smaller sum of the pad "
                          "currents on its two sides (N-011; a joint is counted once, N-011b); width from "
                          "bench/reference_calc.py with the plane of N-010; zone fills by their necks"}


# --------------------------------------------------------------------------------------------- E11
def check_e11(context: Context) -> dict:
    name = "vias for the current"
    calc = reference_calc()
    items = []
    idle = 0
    taken: set = set()
    for net in context.nets_with_current():
        amps = context.net_current(net)
        graph = copper_graph(context, net)
        if not graph.vias:
            continue
        if not context.is_routed(net):
            entry = context.unrouted_item(net, limit=1.0, unit="ratio")
            entry["amps"] = amps
            items.append(entry)
            continue
        groups, without = graph.judged_via_groups()
        idle += without
        for group in groups:
            current, why = group["amps"], group["why"]
            vias = [graph.vias[number] for number in group["vias"]]
            drill = min(via.drill for via in vias)
            needed = int(calc.via_count(current, drill, PLATING_UM, DT_K))
            x = sum(via.x for via in vias) / len(vias)
            y = sum(via.y for via in vias) / len(vias)
            ratio = len(vias) / needed
            label = f"{net} @ ({x:.1f}, {y:.1f})"
            if label in taken:
                label += f" [{len(vias)} vias]"
            taken.add(label)
            if group["pads"]:
                why += "; the piece holds " + ", ".join(group["pads"][:3]) + (
                    f" and {len(group['pads']) - 3} more" if len(group["pads"]) > 3 else "")
            items.append({"item": label, "value": round(ratio, 3), "limit": 1.0, "unit": "ratio",
                          "pass": bool(ratio >= 1.0 - 1e-9), "net": net, "vias": len(vias), "needed": needed,
                          "amps": round(current, 4), "drill_mm": drill,
                          "note": f"{len(vias)} via(s) of {drill:g} mm drill for {current:g} A ({why}): {needed} needed",
                          "at": [round(x, 3), round(y, 3)]})
    items.sort(key=lambda entry: (entry.get("net", entry["item"]), entry.get("at", [0.0, 0.0]), entry["item"]))
    return {"name": name, "items": items, "groups_without_current": idle,
            "definition": "group: vias of the net within 2 mm of each other, chained, when they are the only way "
                          "between two parts of the net: the current is what falls apart when the group is taken "
                          "out (N-011). Vias that are one of several ways share the current (N-019c): a piece of "
                          "copper (what hangs together without a via) is taken out, all vias that join it to one "
                          "part of what is left are one group, at any distance, with the smaller pad-current sum "
                          "of the two sides. A group that carries nothing is no item"}


# --------------------------------------------------------------------------------------------- E12
POWER_LAYERS_FROM = ("the board itself: inner layers with supply zones of two or more nets, supply nets from the "
                     "judge input classes.json (N-021a) - never from a layer plan")


def power_layers(context: Context) -> List[str]:
    """The power layers of E12: inner layers with supply zones of two or more nets. Found on the board itself with
    the words of the frozen sentence; a layer plan the engine wrote is not asked (ACCEPTANCE_NOTES N-021a: the
    human reference and a result of pcbx are judged on the same item list, and nobody moves the judge by naming
    a layer differently)."""
    supply = context.supply_nets
    nets_on: Dict[str, set] = {}
    for zone in context.board.copper_zones:
        if zone.net in supply:
            for layer in zone.layers:
                nets_on.setdefault(layer, set()).add(zone.net)
    return [layer for layer in context.layers if context.is_inner(layer) and len(nets_on.get(layer, ())) >= 2]


def via_id(via) -> str:
    return f"{via.x:.3f},{via.y:.3f}"


def supply_layers(context: Context) -> List[str]:
    """Inner layers that carry a zone of a supply net: where hard rule HR-SI-08 looks (N-021b) - the power layers
    of E12 and the layers with one board-wide supply plane."""
    supply = context.supply_nets
    used = {layer for zone in context.board.copper_zones if zone.net in supply for layer in zone.layers}
    return [layer for layer in context.layers if context.is_inner(layer) and layer in used]


LAND_ALONE_SLACK_MM = 0.001       # a piece "inside the land grown by the clearance": to a thousandth of a millimetre


def lands_alone(pieces: list, lands: list, clearance: float) -> List[int]:
    """ACCEPTANCE_NOTES N-023q: the pieces of a zone's fill that are nothing but the land of a via or the copper of a
    pad of the zone's own net. KiCad takes a zone out of a zone of lower priority by its fill (as it stands before
    its islands are removed), grown by the clearance between the two; where that fill keeps a hole round a via of
    the LOWER zone's own net, the lower zone fills what the clearance leaves of the hole - the via's land
    (measured, K-218: 0.27 mm2 under a 0.6 mm via; four pieces of 0.32 mm2 under a row of vias). Such a piece
    HOLDS the via or pad and lies WHOLLY INSIDE its copper grown by the zone's clearance. It is no piece of the
    rail: E12 does not count it, and point (1) of HR-SI-08 does not when none of it was fill of the zone before.

    `lands`: the copper of the vias and pads of the net on the layer. -> the indexes of those pieces. A zone's
    largest piece is never one: a fill that is all lands keeps its largest piece as the piece of the rail."""
    found = []
    if len(pieces) < 2 or not lands:
        return found
    largest = max(range(len(pieces)), key=lambda index: pieces[index].area)
    for index, piece in enumerate(pieces):
        if index == largest:
            continue
        near = piece.buffer(0.01)
        for land in lands:
            if near.intersects(land) and land.buffer(float(clearance) + LAND_ALONE_SLACK_MM).covers(piece):
                found.append(index)
                break
    return found


def spokes_alone(pieces: list, lands: list, clearance: float, gap: float, skip=()) -> List[int]:
    """ACCEPTANCE_NOTES N-023s: the pieces of a zone's fill that are nothing but thermal relief spokes between pads (or
    vias) of the zone's own net. Where two pads of the net stand close together - pins 7 and 8 of a DIP on a +5V plane,
    2.54 mm apart - the gaps of their two reliefs meet, and KiCad keeps the two spokes that face each other as a bar
    of copper of its own between the pads (measured on video_4layer, K-223: 0.528 mm2, 0.337 x 1.798 mm, on the refused
    board of K-501's place row and on the designer's own layout alike). The plane is not cut by it: each of the two
    pads keeps its other spokes into the plane. Such a piece is no piece and no island of HR-SI-08 point (1) when ALL
    of this holds:
      (a) it touches the copper of at least one pad or via of the net;
      (b) it lies wholly inside the copper of the pads and vias it touches, grown by the zone's thermal relief gap and
          its clearance - it is nothing but relief spokes;
      (c) every pad or via it touches has copper of the fill's MAIN piece (the largest) at it - a spoke of its own into
          the plane, so that no pad hangs on the bar alone.
    A piece that holds fill beyond (b), or one of whose pads has no spoke of its own (c), stays a piece; so does the
    largest piece of a fill, always.

    `lands`: the copper of the pads and vias of the net on the layer; `gap`: the zone's thermal relief gap (0 when the
    zone names none: then (b) asks for the clearance alone); `skip`: indexes that are something else already (the
    lands alone of N-023q). -> the indexes of those pieces."""
    found: List[int] = []
    if len(pieces) < 2 or not lands:
        return found
    largest = max(range(len(pieces)), key=lambda index: pieces[index].area)
    reach = float(gap or 0.0) + float(clearance or 0.0) + LAND_ALONE_SLACK_MM
    main = None
    for index, piece in enumerate(pieces):
        if index == largest or index in skip:
            continue
        near = piece.buffer(0.01)
        touched = [land for land in lands if near.intersects(land)]
        if not touched:                                                               # (a)
            continue
        if not unary_union([land.buffer(reach) for land in touched]).covers(piece):   # (b)
            continue
        if main is None:
            main = shapely.prepared.prep(pieces[largest])
        if all(main.intersects(land.buffer(0.01)) for land in touched):               # (c)
            found.append(index)
    return found


def _lands_of(context: Context, net: str, layer: str) -> list:
    """The copper of the pads and vias of a net on a layer (the pads of parts that are fitted)."""
    pads = [pad.polygon() for fp in context.board.footprints if not fp.dnp for pad in fp.pads
            if pad.net == net and layer in pad.copper_layers]
    return pads + [via.shape for via in context.vias_of(net) if layer in via.layers]


def _zone_clearance(context: Context, zone, net: str, layer: str) -> float:
    """The clearance a zone keeps: its own setting, else the one the rules in force ask for its net."""
    if zone.clearance is not None:
        return float(zone.clearance)
    try:
        return float(context.rules.for_net(net, layer).clearance)
    except Exception:                                 # noqa: BLE001 - a board model without rules: no growth
        return 0.0


def fill_pieces(context: Context, net: str, layer: str, zones: Optional[list] = None) -> Tuple[list, list]:
    """The fill of the zones of a net on a layer (all of them, or the ones given), as KiCad made it:
    (the pieces of the rail, the pieces that are lands alone - N-023q), each list the largest first."""
    if zones is None:
        zones = [zone for zone in context.board.copper_zones if zone.net == net and layer in zone.layers]
    fills = [zone.fill(layer) for zone in zones]
    fills = [part for part in fills if part is not None and not part.is_empty]
    if not fills:
        return [], []
    pieces = copper._polygons(unary_union(fills))
    clearance = max(_zone_clearance(context, zone, net, layer) for zone in zones)
    alone = set(lands_alone(pieces, _lands_of(context, net, layer), clearance))
    rail = sorted((piece for index, piece in enumerate(pieces) if index not in alone), key=lambda piece: -piece.area)
    lands = sorted((piece for index, piece in enumerate(pieces) if index in alone), key=lambda piece: -piece.area)
    return rail, lands


def _zone_gap(zones) -> float:
    """The thermal relief gap of the zones of a net on a layer: the largest any of them names (0.0 when none does)."""
    return max((float(zone.thermal_gap) for zone in zones if getattr(zone, "thermal_gap", None) is not None), default=0.0)


def fill_parts(context: Context, net: str, layer: str, zones: Optional[list] = None) -> dict:
    """The fill of the zones of a net on a layer as HR-SI-08 point (1) counts it: {"rail": the pieces that count,
    "lands_alone": the pieces that are the land of a via or pad alone (N-023q), "spokes_alone": the pieces that are
    nothing but relief spokes between pads of the net (N-023s)} - each list the largest first. (`fill_pieces` and the
    scored check E12 keep the count of N-023q alone: N-023s does not change E12.)"""
    if zones is None:
        zones = [zone for zone in context.board.copper_zones if zone.net == net and layer in zone.layers]
    fills = [zone.fill(layer) for zone in zones]
    fills = [part for part in fills if part is not None and not part.is_empty]
    if not fills:
        return {"rail": [], "lands_alone": [], "spokes_alone": []}
    pieces = copper._polygons(unary_union(fills))
    own_lands = _lands_of(context, net, layer)
    clearance = max(_zone_clearance(context, zone, net, layer) for zone in zones)
    alone = set(lands_alone(pieces, own_lands, clearance))
    bars = set(spokes_alone(pieces, own_lands, clearance, _zone_gap(zones), skip=alone))

    def largest_first(wanted) -> list:
        return sorted((piece for index, piece in enumerate(pieces) if wanted(index)), key=lambda piece: -piece.area)

    return {"rail": largest_first(lambda index: index not in alone and index not in bars),
            "lands_alone": largest_first(lambda index: index in alone),
            "spokes_alone": largest_first(lambda index: index in bars)}


def regions(context: Context, layers: Optional[List[str]] = None, with_islands: bool = False) -> List[dict]:
    """The supply zones as KiCad filled them, one entry per net and layer: on the power layers of E12 (default),
    or on the layers given. `with_islands` (the hard-rule gate, N-023a): each entry also says how many of its
    pieces hold no pad and no via of the net.

    "pieces" are the pieces of the RAIL: a piece that is nothing but the land of a via or the copper of a pad of
    the net (lands_alone, N-023q) is counted under "lands_alone" instead; "area_mm2" is all the copper.

    With `with_islands` - the count of HR-SI-08 point (1) - a piece that is nothing but relief spokes between pads of
    the net (spokes_alone, N-023s) is no piece and no island either: it is counted under "spokes_alone" (with
    "spokes_alone_mm2" and, for each, its area and the pads it lies between under "spokes_alone_at"). The entries of the
    scored check E12 (without `with_islands`) are as they were: N-023s does not change E12 (K-223 reports where a bar
    lies on one of E12's power layers - where its value would move)."""
    if layers is None:
        cache = context.__dict__.get("_regions")
        if cache is not None:
            return cache
        found = regions(context, power_layers(context))
        context._regions = found
        return found
    supply = context.supply_nets
    out = []
    for layer in layers:
        by_net: Dict[str, list] = {}
        for zone in context.board.copper_zones:
            if zone.net in supply and layer in zone.layers:
                by_net.setdefault(zone.net, []).append(zone)
        for net in sorted(by_net):
            zones = by_net[net]
            fills = [zone.fill(layer) for zone in zones]
            fill = unary_union([part for part in fills if not part.is_empty]) if any(not part.is_empty for part in fills) else None
            every_piece = copper._polygons(fill)
            own_lands = _lands_of(context, net, layer)
            clearance = max(_zone_clearance(context, zone, net, layer) for zone in zones)
            alone = set(lands_alone(every_piece, own_lands, clearance))
            # N-023s, the gate's count only: bars of relief spokes between pads of the net are no piece
            bars = set(spokes_alone(every_piece, own_lands, clearance, _zone_gap(zones), skip=alone)) if with_islands else set()
            pieces = [piece for index, piece in enumerate(every_piece) if index not in alone and index not in bars]
            lands = [piece for index, piece in enumerate(every_piece) if index in alone]
            per_zone = []
            for zone, part in zip(zones, fills):
                zone_pieces = copper._polygons(part)
                per_zone.append(len(zone_pieces) - len(lands_alone(zone_pieces, own_lands,
                                                                   _zone_clearance(context, zone, net, layer))))
            outline = unary_union([zone.outline for zone in zones])
            held_pads, lost_pads, held_vias, lost_vias = [], [], [], []
            for fp in context.board.footprints:
                if fp.dnp:
                    continue
                for pad in fp.pads:
                    if pad.net != net or layer not in pad.copper_layers or not outline.contains(Point(pad.pos)):
                        continue
                    touching = fill is not None and fill.intersects(pad.polygon().buffer(0.01))
                    (held_pads if touching else lost_pads).append(pad.name)
            for via in context.vias_of(net):
                if layer not in via.layers or not outline.contains(Point(via.x, via.y)):
                    continue
                touching = fill is not None and fill.intersects(via.shape.buffer(0.01))
                (held_vias if touching else lost_vias).append(via_id(via))
            out.append({"key": f"{net} @ {layer}", "net": net, "layer": layer, "pieces": len(pieces),
                        "zone_count": len(zones), "pieces_of_the_worst_zone": max(per_zone) if min(per_zone) > 0 else 0,
                        "area_mm2": round(sum(piece.area for piece in every_piece), 4),
                        "piece_areas_mm2": sorted((round(piece.area, 3) for piece in pieces), reverse=True),
                        "pads": sorted(held_pads), "vias": sorted(held_vias), "pads_not_in_fill": sorted(lost_pads),
                        "vias_not_in_fill": sorted(lost_vias),
                        "zones": sorted({zone.name for zone in zones if zone.name}),
                        "zone_uuids": sorted(str(zone.uuid) for zone in zones if zone.uuid)})
            if lands:
                # only where there is one: no key is added to an entry of a board without such a piece
                out[-1]["lands_alone"] = len(lands)
                out[-1]["lands_alone_mm2"] = round(sum(piece.area for piece in lands), 4)
            if bars:
                # N-023s: reported, with its area and the pads (or vias) it lies between - no piece, no island, no break
                found_bars = []
                names = [(pad.name, pad.polygon()) for fp in context.board.footprints if not fp.dnp for pad in fp.pads
                         if pad.net == net and layer in pad.copper_layers]
                names += [("via " + via_id(via), via.shape) for via in context.vias_of(net) if layer in via.layers]
                for index in sorted(bars, key=lambda index: -every_piece[index].area):
                    near = every_piece[index].buffer(0.01)
                    found_bars.append({"mm2": round(every_piece[index].area, 4),
                                       "at": [round(every_piece[index].centroid.x, 3), round(every_piece[index].centroid.y, 3)],
                                       "between": sorted(name for name, shape in names if near.intersects(shape))})
                out[-1]["spokes_alone"] = len(bars)
                out[-1]["spokes_alone_mm2"] = round(sum(entry["mm2"] for entry in found_bars), 4)
                out[-1]["spokes_alone_at"] = found_bars
            if with_islands:
                islands = 0
                for piece in pieces:
                    near = piece.buffer(0.01)
                    if not any(near.intersects(shape) for shape in own_lands):
                        islands += 1
                out[-1]["islands"] = islands
    return out


def check_e12(context: Context) -> dict:
    name = "power rail in one piece"
    layers = power_layers(context)
    found = regions(context)
    if not layers:
        return {"name": name, "items": [], "regions": [], "power_layers": [], "power_layers_from": POWER_LAYERS_FROM,
                "note": "not applicable: no inner layer carries supply zones of two or more nets"}
    items = []
    for region in found:
        outside = len(region["pads_not_in_fill"]) + len(region["vias_not_in_fill"])
        value = region["pieces_of_the_worst_zone"]
        shown = []
        if value != 1:
            shown.append("pieces " + " + ".join(f"{area:g}" for area in region["piece_areas_mm2"][:6]) + " mm2"
                         if value else "a zone is not filled")
        if region["zone_count"] > 1:
            shown.append(f"{region['zone_count']} zones")
        if region.get("lands_alone"):
            shown.append(f"{region['lands_alone']} land(s) of its own vias or pads in the hole of another zone, "
                         f"{region['lands_alone_mm2']:g} mm2: no piece of the rail (N-023q)")
        if outside:
            shown.append("not in the fill: " + ", ".join((region["pads_not_in_fill"] + region["vias_not_in_fill"])[:6]))
        items.append({"item": region["key"], "value": value, "limit": 1, "unit": "pieces",
                      "pass": bool(value == 1 and outside == 0), "note": "; ".join(shown),
                      "area_mm2": region["area_mm2"], "not_in_fill": outside,
                      "pads": len(region["pads"]), "vias": len(region["vias"])})
    return {"name": name, "items": items, "regions": found, "power_layers": layers,
            "power_layers_from": POWER_LAYERS_FROM}


CHECKS = {"E10": check_e10, "E11": check_e11, "E12": check_e12}
