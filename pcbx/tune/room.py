"""
pcbx.tune.room - the ROOM of a stretch of track: where the centre line of a meander may lie beside it (F4-2, task
B-402; swarm/INTERFACES.md B.7; switch V2-LENGTH-TUNE).

    free = beside(exact, board, track, reach, leg_gap, pads=None)      what pcbx.tune.shape.meander takes as `room`
    zone = window(start, end, reach)                                  the rectangle beside a stretch, flat at its ends
    rows = keep_away(exact, net, layer, width, zone)                  what a track of the net keeps its centre line from
    rows = own_copper(board, track, leg_gap, pads=None)               ... and the net's own other copper
    free = less(free, at, radius)                                     the room without a disc round a point
    shape = grown(geometry, distance)                                 a geometry grown as the room grows them

THE ROOM IS READ FROM THE EXACT INDEX ITSELF (pcbx.route.exact.Exact - the check that judges every meander before it
is laid), so that the room and the judge measure ONE geometry: every row `Exact.check` holds a track against - copper
of other nets with the clearance of the two items (net classes, custom rules, a pad's own override), a supply region
with the larger of that and the zone's clearance, the holes of other nets with the hole clearance, the outline's
lines and the graphics on the Margin layer with the edge clearance, a rule area that forbids tracks - is a centre
geometry with the distance the CENTRE LINE of the track has to keep from it (the row's radius + its limit + half the
track's width). Each is grown by that distance and taken off the window round the stretch. A grown shape is a
polygon; shapely draws its round parts with straight pieces whose ENDS lie on the true circle, so every distance is
grown by 1 / cos(half a piece) more: the pieces' middles lie on the circle then, the polygon holds the true shape,
and the room errs to the safe side by under half a percent of a distance.

THE NET'S OWN OTHER COPPER is no matter of the exact check (copper of one net never clashes) - it is the wiring's
rule (INTERFACES B.7 R2, the two rules of the first writing): a bump keeps the LEG GAP, centre line to centre line,
from every other track of its net on the layer, and land radius + half a width + half a leg gap from the net's vias
and pads there. The stretch's own line is part of its room whatever stands beside it: it lies where it lies - with
a hair of room to each side (twice what the grown shapes are grown too much: a few micrometres), so that a neighbour
at exactly its distance on one side does not close the line off from the room on the other.

WHAT THE ROOM DOES NOT KNOW: a solder-mask bridge (the switch L-726 of the exact check: copper of a second net under
a drawn opening) and whatever the exact check learns later. So THE EXACT CHECK STAYS THE JUDGE of every meander
(pcbx.tune.meander): where it refuses one, `less` takes a disc round the place it names off the room and the shape
is asked again.

This module reads the tables of pcbx.route.exact.Exact (`_copper`, `_holes` and their `near`, `_pair`, `_edge_cuts`,
`_margin`, `_edge_clearance`, `_hole_clearance`, `_hole_to_hole`, `_reach`, `_index`) and its public `areas` and
`outline`; it changes none of them.
"""
from __future__ import annotations

import math
from typing import List, Optional, Sequence, Tuple

from shapely.geometry import LineString, Point
from shapely.ops import unary_union

ARC_PIECES = 8            # straight pieces shapely draws a quarter circle of a grown shape with: 11.25 degrees each (enough
#                           for a room that the exact check judges again; shapely's own 16 doubles the corners of every room)
OUTSIDE = 1.0 / math.cos(math.pi / (4.0 * ARC_PIECES))    # by how much a distance is grown so that the polygon holds the circle
Pt = Tuple[float, float]


def grown(geometry, distance: float):
    """`geometry` grown by `distance`, as a polygon that HOLDS the true grown shape (module text)."""
    return geometry.buffer(float(distance) * OUTSIDE, quad_segs=ARC_PIECES)


_grown = grown


def window(start: Pt, end: Pt, reach: float):
    """The rectangle beside a stretch: `reach` to each side of its line, flat at both its ends - a meander never
    passes the ends of its stretch."""
    return LineString([(float(start[0]), float(start[1])), (float(end[0]), float(end[1]))]).buffer(float(reach), cap_style=2)


def keep_away(exact, net: str, layer: str, width: float, zone) -> List[tuple]:
    """[(centre geometry, distance)]: what a track of `net`, `width` wide, on `layer` has to keep its CENTRE LINE away
    from inside `zone`, each with the distance - the rows `Exact.check` holds such a track against (module text)."""
    number = exact._index.get(layer)
    if number is None:
        return []
    half = float(width) / 2.0
    net = net or ""
    rows: List[tuple] = []
    for table in exact._copper:                           # copper of other nets, a supply region
        if not len(table):
            continue
        found, gaps = table.near(zone, half + exact._reach, number, number)
        for position in range(len(found)):
            row = int(found[position])
            other = table.net[row]
            if other == net and net:
                continue
            kind = table.kind[row]
            if kind == "Zone":
                limit = max(exact._pair(net, "Track", other, "Zone", layer, 0.0), table.extra[row])
            else:
                limit = exact._pair(net, "Track", other, kind, layer, table.extra[row] if kind == "Pad" else 0.0)
            if float(gaps[position]) < limit + half:
                rows.append((table.geoms[row], table.radius[row] + limit + half))
    for table in exact._holes:                            # the wall of a hole of another net
        if not len(table):
            continue
        found, gaps = table.near(zone, half + max(exact._reach, exact._hole_to_hole), number, number)
        for position in range(len(found)):
            row = int(found[position])
            other = table.net[row]
            if other == net and net:
                continue
            limit = max(exact._hole_clearance, table.extra[row])
            if float(gaps[position]) < limit + half:
                rows.append((table.geoms[row], table.radius[row] + limit + half))
    if exact._edge is not None:                           # the outline's lines and the Margin graphics
        distance = exact._edge_clearance + half
        if exact._edge_cuts is not None:
            lines = exact._edge_cuts.intersection(zone.buffer(distance + 0.01))
            if not lines.is_empty:
                rows.append((lines, distance))
        for stroke, stroke_half in exact._margin:         # a Margin graphic is its drawn line: half the stroke more
            if stroke.distance(zone) < distance + stroke_half:
                rows.append((stroke, distance + stroke_half))
    for outline, _bounds, numbers, tracks, _vias, _name in exact.areas:      # a rule area that forbids tracks here
        if tracks and number in numbers and outline.distance(zone) < half:
            rows.append((outline, half))
    return rows


def own_copper(board, track, leg_gap: float, pads: Optional[Sequence[object]] = None) -> List[tuple]:
    """[(geometry, distance)] of the net's own other copper on the track's layer, with the distance the centre line
    of a bump keeps from it: the leg gap from every other track of its net (centre line to centre line), land radius
    + half a width + half a leg gap from its vias and its pads (module text). `pads`: the net's pads where the
    caller has them (`board.net_pads()[net]`)."""
    net, layer, width = track.net, track.layer, float(track.width)
    gap = float(leg_gap)
    rows: List[tuple] = []
    for other in board.tracks:
        if other.net == net and other is not track and other.layer == layer:
            points = [(float(x), float(y)) for x, y in other.points]
            line = LineString(points) if len(points) > 1 and points[0] != points[-1] else Point(points[0])
            rows.append((line, gap))
    for via in board.vias:
        if via.net == net and layer in via.layers:
            rows.append((Point(float(via.x), float(via.y)), float(via.size) / 2.0 + width / 2.0 + gap / 2.0))
    for pad in (board.net_pads().get(net, []) if pads is None else pads):
        if layer in pad.copper_layers:
            rows.append((pad.polygon(layer), width / 2.0 + gap / 2.0))
    return rows


def beside(exact, board, track, reach: float, leg_gap: float, pads: Optional[Sequence[object]] = None):
    """The room of a straight track: where the centre line of a meander that replaces it may lie - `reach` to each
    side of it (the largest amplitude), inside the board, less what `keep_away` and `own_copper` name, each grown
    by its distance; and the track's own line with its hair of room. -> a shapely Polygon / MultiPolygon (it may be
    the line's hair alone)."""
    start, end = (float(track.start[0]), float(track.start[1])), (float(track.end[0]), float(track.end[1]))
    line = LineString([start, end])
    if not float(reach) > 0.0:
        return line.buffer(1e-6, cap_style=2)
    zone = window(start, end, reach)
    free = zone
    if exact.outline is not None:
        free = free.intersection(exact.outline)
    rows = keep_away(exact, track.net, track.layer, float(track.width), zone) + own_copper(board, track, leg_gap, pads)
    blocks = [_grown(geometry, distance) for geometry, distance in rows if distance > 0.0]
    if blocks and not free.is_empty:
        free = free.difference(unary_union(blocks))
    # THE STRETCH'S OWN LINE, with a hair to each side: a shape is grown by a little more than its distance (module
    # text), so a neighbour that stands at EXACTLY its distance from the track - what a router leaves - would close
    # the line off from the room on its OTHER side too. The line counts with twice that surplus to each side: what
    # rises from it is in the room at once, and a bump towards such a neighbour still ends in its grown shape
    surplus = max((distance for _geometry, distance in rows), default=0.0) * (OUTSIDE - 1.0)
    spine = line.buffer(2.0 * surplus + 1e-6, cap_style=2)     # (always a polygon: a room is polygons, nothing else)
    return spine if free.is_empty else unary_union([free, spine])


def less(free, at: Pt, radius: float):
    """The room without a disc of `radius` round `at` (a place the exact check refused a meander at). The stretch's
    own line is not given back here: the caller unites it again where it needs it."""
    return free.difference(_grown(Point(float(at[0]), float(at[1])), radius))
