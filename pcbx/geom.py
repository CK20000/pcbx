"""
pcbx.geom - geometry helpers shared by the board model, the router, the placer and the checker.

Units are millimetres in KiCad board coordinates (X to the right, Y DOWN). Angles are degrees as KiCad shows
them: positive = counter-clockwise on the screen. Because Y points down the rotation of a footprint-local vector
is  x' = x*cos(a) + y*sin(a),  y' = -x*sin(a) + y*cos(a)  (convention taken from kicad_plugin/twinlib/
kicad_pcb.py `_rot`, which was verified against pcbnew there; verified again by tests/test_board_geometry.py).

Curves are approximated by polylines whose largest deviation (sagitta) is ARC_ERROR_MM.
"""
from __future__ import annotations

import math
from typing import Iterable, List, Optional, Sequence, Tuple

from shapely.geometry import LineString, MultiPolygon, Point, Polygon, box
from shapely.ops import polygonize, unary_union

ARC_ERROR_MM = 0.001
Pt = Tuple[float, float]


def rot(x: float, y: float, angle_deg: float) -> Pt:
    """Rotate a vector by a KiCad angle (see the module text for the sign)."""
    if not angle_deg:
        return x, y
    a = math.radians(angle_deg)
    c, s = math.cos(a), math.sin(a)
    return x * c + y * s, -x * s + y * c


def transform(points: Iterable[Pt], dx: float, dy: float, angle_deg: float) -> List[Pt]:
    """Rotate by a KiCad angle about the origin, then translate."""
    if not angle_deg:
        return [(x + dx, y + dy) for x, y in points]
    a = math.radians(angle_deg)
    c, s = math.cos(a), math.sin(a)
    return [(x * c + y * s + dx, -x * s + y * c + dy) for x, y in points]


def segments_for(radius: float, sweep_rad: float = 2 * math.pi, error: float = ARC_ERROR_MM) -> int:
    """How many chords an arc of `radius` needs so that no chord deviates more than `error`."""
    if radius <= error:
        return 4
    step = 2 * math.acos(max(-1.0, 1.0 - error / radius))
    return max(2, int(math.ceil(abs(sweep_rad) / step)))


def quad_segs(radius: float, error: float = ARC_ERROR_MM) -> int:
    """The quad_segs argument of shapely's buffer for a round end of `radius`."""
    return max(4, min(64, int(math.ceil(segments_for(radius, 2 * math.pi, error) / 4.0))))


def circle(cx: float, cy: float, radius: float) -> Polygon:
    return Point(cx, cy).buffer(radius, quad_segs=quad_segs(radius))


def arc_centre(start: Pt, mid: Pt, end: Pt) -> Optional[Tuple[float, float, float]]:
    """(cx, cy, r) of the circle through three points, or None when they lie on a line."""
    (x1, y1), (x2, y2), (x3, y3) = start, mid, end
    d = 2.0 * (x1 * (y2 - y3) + x2 * (y3 - y1) + x3 * (y1 - y2))
    if abs(d) < 1e-12:
        return None
    ux = ((x1 * x1 + y1 * y1) * (y2 - y3) + (x2 * x2 + y2 * y2) * (y3 - y1) + (x3 * x3 + y3 * y3) * (y1 - y2)) / d
    uy = ((x1 * x1 + y1 * y1) * (x3 - x2) + (x2 * x2 + y2 * y2) * (x1 - x3) + (x3 * x3 + y3 * y3) * (x2 - x1)) / d
    return ux, uy, math.hypot(x1 - ux, y1 - uy)


def arc_points(start: Pt, mid: Pt, end: Pt, error: float = ARC_ERROR_MM) -> List[Pt]:
    """Polyline along the arc from `start` through `mid` to `end` (end points exact)."""
    centre = arc_centre(start, mid, end)
    if centre is None:
        return [start, end]
    cx, cy, radius = centre
    a0 = math.atan2(start[1] - cy, start[0] - cx)
    a1 = math.atan2(mid[1] - cy, mid[0] - cx)
    a2 = math.atan2(end[1] - cy, end[0] - cx)

    def ccw(a, b):
        return (b - a) % (2 * math.pi)
    if ccw(a0, a1) <= ccw(a0, a2) and not (start == end):
        sweep = ccw(a0, a2)
    elif start == end:
        sweep = 2 * math.pi
    else:
        sweep = -((a0 - a2) % (2 * math.pi))
    n = segments_for(radius, sweep, error)
    points = [start]
    for i in range(1, n):
        angle = a0 + sweep * i / n
        points.append((cx + radius * math.cos(angle), cy + radius * math.sin(angle)))
    points.append(end)
    return points


def arc_length(start: Pt, mid: Pt, end: Pt) -> float:
    centre = arc_centre(start, mid, end)
    if centre is None:
        return math.hypot(end[0] - start[0], end[1] - start[1])
    pts = arc_points(start, mid, end, error=0.0002)
    return sum(math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(pts, pts[1:]))


def bezier_points(p0: Pt, p1: Pt, p2: Pt, p3: Pt, steps: int = 24) -> List[Pt]:
    out = []
    for i in range(steps + 1):
        t = i / steps
        u = 1 - t
        out.append((u ** 3 * p0[0] + 3 * u * u * t * p1[0] + 3 * u * t * t * p2[0] + t ** 3 * p3[0],
                    u ** 3 * p0[1] + 3 * u * u * t * p1[1] + 3 * u * t * t * p2[1] + t ** 3 * p3[1]))
    return out


def stroke(points: Sequence[Pt], width: float) -> Polygon:
    """A track or a drawn line: the polyline widened by width / 2 with round ends."""
    if len(points) == 1 or (len(points) == 2 and points[0] == points[1]):
        return circle(points[0][0], points[0][1], width / 2.0)
    return LineString(points).buffer(width / 2.0, quad_segs=quad_segs(width / 2.0))


# --------------------------------------------------------------------------------------------- pad outlines (local)
def rect_like(w: float, h: float, radius: float = 0.0, chamfer: float = 0.0,
              chamfered: Sequence[str] = ()) -> Polygon:
    """Rectangle w x h centred on the origin; corners rounded with `radius`, or cut by `chamfer` at the corners
    named in `chamfered` (top_left, top_right, bottom_left, bottom_right - 'top' is the smaller Y)."""
    hw, hh = w / 2.0, h / 2.0
    radius = max(0.0, min(radius, hw, hh))
    chamfer = max(0.0, min(chamfer, hw, hh))
    corners = (("top_left", -hw, -hh, 1, 1), ("top_right", hw, -hh, -1, 1),
               ("bottom_right", hw, hh, -1, -1), ("bottom_left", -hw, hh, 1, -1))
    pts: List[Pt] = []
    for index, (name, cx, cy, sx, sy) in enumerate(corners):
        if name in chamfered and chamfer > 0:
            a, b = (cx + sx * chamfer, cy), (cx, cy + sy * chamfer)
            pts.extend((b, a) if index in (0, 2) else (a, b))
        elif radius > 0:
            ox, oy = cx + sx * radius, cy + sy * radius          # centre of the corner circle
            start = {0: math.pi, 1: 1.5 * math.pi, 2: 0.0, 3: 0.5 * math.pi}[index]
            n = max(2, segments_for(radius, math.pi / 2))
            for i in range(n + 1):
                angle = start + (math.pi / 2) * i / n
                pts.append((ox + radius * math.cos(angle), oy + radius * math.sin(angle)))
        else:
            pts.append((cx, cy))
    return Polygon(pts)


def oval(w: float, h: float) -> Polygon:
    """Stadium (KiCad 'oval' pad, slot hole) centred on the origin."""
    if abs(w - h) < 1e-9:
        return circle(0.0, 0.0, w / 2.0)
    if w > h:
        half = (w - h) / 2.0
        return LineString([(-half, 0.0), (half, 0.0)]).buffer(h / 2.0, quad_segs=quad_segs(h / 2.0))
    half = (h - w) / 2.0
    return LineString([(0.0, -half), (0.0, half)]).buffer(w / 2.0, quad_segs=quad_segs(w / 2.0))


def trapezoid(w: float, h: float, dx: float, dy: float) -> Polygon:
    """KiCad trapezoid pad: (rect_delta dx dy)."""
    hw, hh, tx, ty = w / 2.0, h / 2.0, dx / 2.0, dy / 2.0
    return Polygon([(-hw - ty, hh + tx), (hw + ty, hh - tx), (hw - ty, -hh + tx), (-hw + ty, -hh - tx)])


def place(shape, dx: float, dy: float, angle_deg: float):
    """Rotate a shapely geometry by a KiCad angle about the origin, then translate (affine, exact)."""
    from shapely import affinity
    if angle_deg:
        a = math.radians(angle_deg)
        c, s = math.cos(a), math.sin(a)
        return affinity.affine_transform(shape, [c, s, -s, c, dx, dy])
    if dx or dy:
        return affinity.translate(shape, dx, dy)
    return shape


def mirror_x(shape):
    """Mirror a geometry left-right about the Y axis (x -> -x)."""
    from shapely import affinity
    return affinity.scale(shape, xfact=-1.0, yfact=1.0, origin=(0, 0))


# --------------------------------------------------------------------------------------------- outlines
def chain_loops(lines: Sequence[Sequence[Pt]], tolerance: float = 0.01) -> List[Polygon]:
    """Closed polygons from loose polylines whose end points meet within `tolerance` (board outline from
    Edge.Cuts graphics). Lines that close on themselves become polygons directly."""
    snapped = []
    for line in lines:
        if len(line) < 2:
            continue
        pts = [(round(x / tolerance) * tolerance, round(y / tolerance) * tolerance) for x, y in (line[0], line[-1])]
        body = list(line[1:-1])
        snapped.append(LineString([pts[0]] + body + [pts[1]]))
    polygons = [p for p in polygonize(unary_union(snapped)) if p.area > 1e-6] if snapped else []
    return polygons


def outline_from(polygons: Sequence[Polygon]) -> Optional[Polygon]:
    """The board shape: the largest loop as the exterior, every loop inside it as a cut-out."""
    if not polygons:
        return None
    ordered = sorted(polygons, key=lambda p: p.area, reverse=True)
    outer = Polygon(ordered[0].exterior)
    holes = [p for p in ordered[1:] if outer.contains(p.representative_point())]
    # polygonize returns the ring BETWEEN nested loops as well as the inner faces; keep faces that are holes
    result = outer
    for hole in holes:
        inner = Polygon(hole.exterior)
        if inner.area < result.area and result.contains(inner.representative_point()):
            candidate = result.difference(inner)
            if isinstance(candidate, Polygon):
                result = candidate
            elif isinstance(candidate, MultiPolygon):
                result = max(candidate.geoms, key=lambda g: g.area)
    return result


# How many open ends `read_outline` compares pair by pair for the gap it names (ASSUMED: a drawing with more loose
# ends than this gets the nearest pair of its first ends; the answer "not_closed" does not depend on it).
OPEN_ENDS_ASKED = 400


def read_outline(lines: Sequence[Sequence[Pt]], tolerance: float = 0.01) -> dict:
    """Is there ONE closed board outline in these Edge.Cuts lines (task B-372: `pcbx place` and `pcbx all` place no
    part without one)? The loops are `chain_loops`' own - the same lattice of `tolerance`, the same faces -, so the
    answer is "one" exactly where `outline_from` gives the board's shape and drops no loop for it.
    -> {"found", "detail", "items", "loops"} and, for "not_closed", "gap_mm":

      "one"            one closed loop that lies in no other: loops inside it are its cut-outs, loose lines beside it
                       are left out as they are today
      "no_item"        nothing is drawn on Edge.Cuts
      "not_closed"     no loop closes: "gap_mm" = {"from": [x, y], "to": [x, y], "length": mm} names the two open
                       ends that lie nearest to each other, as the file has them
      "several_loops"  two or more closed loops none of which lies in another (`outline_from` takes the largest for
                       the board and drops the others without a word)
      "no_area"        what is drawn closes and holds no area (a rectangle of no height, a circle of no radius)

    "items" counts the lines given - one per drawing on Edge.Cuts -, "loops" the closed loops that lie in no other;
    "detail" is one sentence for the user, in mm."""
    items = len(lines)
    if not items:
        return {"found": "no_item", "detail": "there is no item on Edge.Cuts", "items": 0, "loops": 0}

    def size(loop) -> str:
        x0, y0, x1, y1 = loop.bounds
        return f"{x1 - x0:.3f} x {y1 - y0:.3f} mm"

    filled = sorted((Polygon(face.exterior) for face in chain_loops(lines, tolerance)), key=lambda p: p.area, reverse=True)
    outer: List[Polygon] = []
    for loop in filled:
        point = loop.representative_point()
        if not any(other.contains(point) for other in outer):
            outer.append(loop)
    if len(outer) == 1:
        inside = len(filled) - 1
        detail = f"one closed outline of {size(outer[0])}"
        if inside:
            detail += f", {inside} closed loop{'s' if inside != 1 else ''} inside it"
        return {"found": "one", "detail": detail, "items": items, "loops": 1}
    if outer:
        named = ", ".join(f"{size(loop)} at ({loop.bounds[0]:.3f}, {loop.bounds[1]:.3f})" for loop in outer[:4])
        detail = (f"{len(outer)} closed loops on Edge.Cuts lie beside each other, none inside another: {named}"
                  + (" ..." if len(outer) > 4 else ""))
        return {"found": "several_loops", "detail": detail, "items": items, "loops": len(outer)}

    # no loop closes: the ends no other line meets on the lattice (a line that closes on itself has none)
    ends: dict = {}
    for index, line in enumerate(lines):
        if len(line) < 2:
            continue
        first, last = line[0], line[-1]
        keys = [(round(x / tolerance), round(y / tolerance)) for x, y in (first, last)]
        if keys[0] == keys[1]:
            continue
        for key, point in zip(keys, (first, last)):
            ends.setdefault(key, []).append((index, (float(point[0]), float(point[1]))))
    open_ends = sorted(met[0] for met in ends.values() if len(met) == 1)
    if not open_ends:
        detail = f"what is drawn on Edge.Cuts ({items} item{'s' if items != 1 else ''}) closes and holds no area"
        return {"found": "no_area", "detail": detail, "items": items, "loops": 0}
    best = None
    asked = open_ends[:OPEN_ENDS_ASKED]
    for position, (line_a, a) in enumerate(asked):
        for line_b, b in asked[position + 1:]:
            rank = (line_a == line_b, math.hypot(a[0] - b[0], a[1] - b[1]))      # the two ends of ONE line only where
            if best is None or rank < best[0]:                                   # no pair of two lines is there
                best = (rank, a, b)
    if best is None:                                    # one open end alone: the nearest end of another line
        line_a, a = open_ends[0]
        others = [point for met in ends.values() for index, point in met if index != line_a] or [a]
        b = min(others, key=lambda point: math.hypot(a[0] - point[0], a[1] - point[1]))
        best = ((False, 0.0), a, b)
    _rank, a, b = best
    length = math.hypot(a[0] - b[0], a[1] - b[1])
    detail = (f"the outline on Edge.Cuts does not close: it is open between ({a[0]:.4f}, {a[1]:.4f}) and "
              f"({b[0]:.4f}, {b[1]:.4f}) mm, a gap of {length:.4f} mm")
    if len(open_ends) > 2:
        detail += f" ({len(open_ends)} ends are open, these two are the nearest)"
    gap = {"from": [round(a[0], 6), round(a[1], 6)], "to": [round(b[0], 6), round(b[1], 6)], "length": round(length, 6)}
    return {"found": "not_closed", "detail": detail, "items": items, "loops": 0, "gap_mm": gap}


# A drawing is a piece of a loop where at least this share of it runs along the loop - of its first RING_PIECE_MM
# where it is longer (task C-001). A drawing that only crosses or touches the loop shares about twice the lattice
# with it (0.02 mm), one that is a piece of it its whole length: the two numbers stand far from both.
RING_PIECE_SHARE = 0.5
RING_PIECE_MM = 1.0


def along_ring(line: Sequence[Pt], ring, tolerance: float = 0.01) -> float:
    """How much of `ring` - mm of its length - runs along `line`, within `tolerance` of it (task C-001). `ring` is
    the boundary of a loop of `chain_loops`: the end points of its lines were snapped to the lattice of `tolerance`,
    so a line that is a piece of the loop lies within that distance of it and gets about its own length here."""
    if len(line) < 2:
        return 0.0
    path = LineString(line)
    if not path.length > 0.0:
        return 0.0
    return float(ring.intersection(path.buffer(tolerance, quad_segs=4)).length)


def on_ring(line: Sequence[Pt], ring, tolerance: float = 0.01) -> bool:
    """Is `line` a piece of `ring` (see `along_ring`): RING_PIECE_SHARE of it - of its first RING_PIECE_MM, where
    it is longer - runs along the ring?"""
    if len(line) < 2:
        return False
    length = LineString(line).length
    return length > 0.0 and along_ring(line, ring, tolerance) >= RING_PIECE_SHARE * min(length, RING_PIECE_MM)


def polygon_from_ring(points: Sequence[Pt]):
    """A valid polygon from a KiCad point list. KiCad stores filled zone areas 'fractured' (holes joined to the
    outline by zero-width slits); buffer(0) turns such a ring into a polygon with real holes."""
    if len(points) < 3:
        return Polygon()
    poly = Polygon(points)
    if not poly.is_valid:
        poly = poly.buffer(0)
    return poly


def ring_area(points: Sequence[Pt]) -> float:
    """Shoelace area of a ring (exact for KiCad's fractured polygons: the slits add nothing)."""
    total = 0.0
    n = len(points)
    for i in range(n):
        x1, y1 = points[i]
        x2, y2 = points[(i + 1) % n]
        total += x1 * y2 - x2 * y1
    return abs(total) / 2.0
