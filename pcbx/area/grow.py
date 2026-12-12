"""
pcbx.area.grow - GROWING an area that is not proven (task A-103, F1-3; the method: knowledge/research/
areas_and_routability.md section 3, step 5: "(c) grow the polygon by the deficit on the cut's side").

    asked = wanted(failing, shape, cell_mm)        # what the failing list of a proof asks of the area's edge
    asked = wanted(failing, shape, cell_mm, every_side=True)     # the second rung: every side by the largest lack
    bigger, added_mm2 = grown(shape, asked, within=board_outline, keep_off=[the other areas])
    area_on(area, bigger)                          # the same area on the grown ground

WHAT GROWS, AND BY HOW MUCH - read from the failing list (pcbx.area.prove.Proof.failing):

  * A CUT THAT THE AREA'S OWN EDGE NARROWS (the router names `area` on a side of the throat, swarm/INTERFACES.md
    B.6 - or it names ONE side only and the throat lies nearer to the edge than the connection is wide): the SIDE
    of the polygon nearest to the throat moves out by what the connection lacks there - its track and two
    clearances less the room it has - rounded up to the router's cell, and one cell more (what the router measured
    is true to one cell).
  * A NET THAT FOUND NO EXIT (the edge of its layer is full, pcbx.area.pins): every side moves out by half of what
    one exit takes - every side of the polygon gets longer by that much at both of its ends.
  * NEITHER OF THE TWO (every cut lies between parts or copper further in) - and, as the SECOND RUNG, where moving
    the sides at the cuts left as much failing as before (`every_side=True`): every side moves out by the largest
    lack, so that a way round what blocks may open. This is the one step that is a try and not a calculation;
    whether it helped is what the router says next.
  * A CONDUCTOR WIDER THAN THE AREA'S LONGEST SIDE asks for nothing (`not_asked`): what a growth answers is a track
    that lacks part of its width at a cut, or a place on the edge. A net that needs 84 mm of copper for its 25 A
    wants a region; an area grown until such a conductor could cross its edge would be another area (measured on
    esc_rev1, 2026-12-07: every side out by 42 mm was tried for one).
  * A FAILING CONNECTION THAT NAMES NO WIDTH asks for nothing either (a rule the router keeps, a pair it does not
    build, copper the judge's reading took back): nobody knows what more ground would add for it (the same board:
    every side out by one cell, and the whole area routed again for it).
  * A CONNECTION THAT ENDS ON A PAD A HARD RULE CLOSES (`closed_by_rule`: a foreign pad under a crystal, HR-SI-06)
    asks for nothing, whatever cut the router measured on its way: no room opens such a pad (task A-116; on the
    CHECKER's StickHub scene the one side that was grown belonged to such a row - a second route of the area for it).

The area grows over free ground only: never over the board's outline (`within`), never onto another area
(`keep_off`), and it stays ONE polygon with the area as it was inside it. Growing moves no part.

Pure geometry: no board is read, nothing is written. How often an area is grown is `area.grow.steps`
(pcbx.area.values); whether a growth stands is the proof's own decision (pcbx.area.prove).
"""
from __future__ import annotations

import math
from typing import Dict, List, Optional, Sequence, Tuple

from shapely.geometry import JOIN_STYLE, LineString, Point, Polygon
from shapely.geometry.polygon import orient
from shapely.ops import unary_union

from .model import COORD_DIGITS, Area

NO_EXIT = "no_exit"                              # the reason of a net without an exit (pcbx.area.prove.Proof.failing)
CLOSED_BY_RULE = "closed_by_rule"                # ... and of a connection that ends on a pad a hard rule closes (D-059)
OWN_EDGE = "area"                                # how the router names the area's own edge in `hemmed_by` (B.6)
RESOLUTION_MM = 10.0 ** -COORD_DIGITS            # KiCad's last digit: nearer than this, a point is on a line


def _up(lack_mm: float, cell_mm: float) -> float:
    """A lack rounded UP to whole cells of the router, and one cell more."""
    cells = math.ceil(round(max(float(lack_mm), 0.0) / float(cell_mm), COORD_DIGITS))
    return round((cells + 1) * float(cell_mm), COORD_DIGITS)


def _side_of(ring: Sequence[Tuple[float, float]], at: Sequence[float]) -> int:
    """The side of a closed ring nearest to a point: the index of its first corner (the lower one where two sides
    are equally near - a throat in a corner)."""
    point = Point(float(at[0]), float(at[1]))
    return min(range(len(ring) - 1),
               key=lambda index: (round(LineString([ring[index], ring[index + 1]]).distance(point), COORD_DIGITS), index))


def wanted(failing: Sequence[dict], shape, cell_mm: float, every_side: bool = False) -> dict:
    """What the failing list of a proof asks of the edge of `shape` (see the module text) ->
    {"sides": [{"side": [[ax, ay], [bx, by]], "near": [x, y], "by_mm", "for": [nets]}], "around_mm", "why",
    "not_asked": [nets whose conductor is wider than the area's longest side]}.
    `every_side`: no side alone - every side by the largest lack of the list (the second rung). Nothing is asked
    ("sides": [], "around_mm": 0.0) by an empty list, and by a list of which every entry is `not_asked`, names no
    width at all (`needed_mm` null or 0) or ends on a pad a hard rule closes (`reason` closed_by_rule)."""
    ring = [(float(x), float(y)) for x, y in shape.exterior.coords]
    edge = LineString(ring)
    longest = max(math.hypot(bx - ax, by - ay) for (ax, ay), (bx, by) in zip(ring, ring[1:]))
    sides: Dict[int, dict] = {}
    more_edge, rest = 0.0, 0.0
    exitless: List[str] = []
    beyond: List[str] = []
    asking = unnamed = closed = 0
    for entry in failing:
        if entry.get("reason") == CLOSED_BY_RULE:          # its end is closed by a rule, not by room
            closed += 1
            continue
        cut = entry.get("cut") or {}
        needed = float(cut.get("needed_mm") or 0.0)
        at = cut.get("at")
        if needed <= 0.0:                                  # the row names no width: what a growth would add is not known
            unnamed += 1
            continue
        if needed > longest + RESOLUTION_MM:               # no track at a cut, no place on the edge: a region's net
            if str(entry.get("net")) not in beyond:
                beyond.append(str(entry.get("net")))
            continue
        asking += 1
        if entry.get("reason") == NO_EXIT:
            more_edge = max(more_edge, _up(needed / 2.0, cell_mm))
            exitless.append(str(entry.get("net")))
            continue
        lack = _up(needed - float(cut.get("room_mm") or 0.0), cell_mm)
        if every_side:
            rest = max(rest, lack)
            continue
        names = list(entry.get("hemmed_by") or [])
        # the edge narrows the cut: the router says so - or it names one side alone, and the other is the edge itself
        # (the throat lies nearer to it than the connection is wide)
        at_the_edge = at is not None and (OWN_EDGE in names or (
            len(names) < 2 and edge.distance(Point(float(at[0]), float(at[1]))) <= needed))
        if at_the_edge:
            index = _side_of(ring, at)
            (ax, ay), (bx, by) = ring[index], ring[index + 1]
            if math.hypot(bx - ax, by - ay) >= needed:     # a side shorter than the path is wide is no side to move
                side = sides.setdefault(index, {"side": [[ax, ay], [bx, by]], "near": [float(at[0]), float(at[1])],
                                                "by_mm": 0.0, "for": []})
                if lack > side["by_mm"]:
                    side["by_mm"], side["near"] = lack, [float(at[0]), float(at[1])]
                if str(entry.get("net")) not in side["for"]:
                    side["for"].append(str(entry.get("net")))
                continue
        rest = max(rest, lack)
    around = more_edge
    why = []
    if every_side and asking:
        around = max(more_edge, rest)
        why.append("every side moves out by the largest lack - a way round what blocks may open")
    else:
        if sides:
            why.append(f"{len(sides)} side{'s' if len(sides) > 1 else ''} of the area narrow{'' if len(sides) > 1 else 's'} "
                       f"a cut: each moves out by what its cut lacks")
        if more_edge > 0.0:
            why.append(f"{len(exitless)} net{'s' if len(exitless) > 1 else ''} found no exit on the edge: every side "
                       f"moves out by half of what an exit takes")
        if not sides and more_edge <= 0.0 and rest > 0.0:
            around = rest
            why.append("no cut lies at the area's edge: every side moves out by the largest lack - a way round what "
                       "blocks may open")
    if beyond:
        why.append(f"nothing is asked for {', '.join(beyond[:6])}{' ...' if len(beyond) > 6 else ''}: a conductor wider "
                   f"than the area's longest side ({longest:.2f} mm) is no track that a growth gives room - such a net "
                   f"wants a region")
    if unnamed:
        why.append(f"{unnamed} failing connection{'s name' if unnamed > 1 else ' names'} no width that is lacking: a "
                   f"growth has nothing to add for {'them' if unnamed > 1 else 'it'}")
    if closed:
        why.append(f"{closed} failing connection{'s end' if closed > 1 else ' ends'} on a pad that a hard rule closes: "
                   f"no room opens such a pad, nothing is asked for {'them' if closed > 1 else 'it'}")
    return {"sides": [sides[index] for index in sorted(sides)], "around_mm": round(around, COORD_DIGITS),
            "why": "; ".join(why), "not_asked": beyond}


def grown(shape, asked: dict, within=None, keep_off: Sequence = ()) -> Tuple[Optional[Polygon], float]:
    """`shape` with the sides of `asked` moved out and its `around_mm` added on every side - over free ground only:
    inside `within` (the board's outline), off every shape of `keep_off` (the other areas), in one piece with the
    area as it was, its holes as they were. -> (the grown polygon, the mm2 it gained); (None, 0.0) where there is
    no ground to grow on."""
    outer = Polygon(shape.exterior)
    turn = 1.0 if shape.exterior.is_ccw else -1.0
    pieces = [outer]
    reaches = []
    for side in asked.get("sides") or []:
        (ax, ay), (bx, by) = side["side"]
        length = math.hypot(bx - ax, by - ay)
        reach = float(side["by_mm"])
        if length <= 0.0 or reach <= 0.0:
            continue
        # outward is to the right of the way round a counter-clockwise ring
        nx, ny = turn * (by - ay) / length, -turn * (bx - ax) / length
        pieces.append(Polygon([(ax, ay), (bx, by), (bx + nx * reach, by + ny * reach), (ax + nx * reach, ay + ny * reach)]))
        reaches.append(reach)
    bigger = unary_union(pieces)
    around = float(asked.get("around_mm") or 0.0)
    if around > 0.0:
        bigger = bigger.buffer(around, join_style=JOIN_STYLE.mitre)       # a corner stays a corner
        reaches.append(around)
    if not reaches:
        return None, 0.0
    if within is not None:
        bigger = bigger.intersection(unary_union([within, outer]))        # the area as it was is never cut
    blocked = [other.difference(outer) for other in keep_off or ()]
    blocked.extend(Polygon(hole) for hole in shape.interiors)             # its holes stay holes
    if blocked:
        bigger = bigger.difference(unary_union(blocked))
    if bigger.geom_type != "Polygon":                      # ground that does not touch the area is not the area's
        inside = shape.representative_point()
        parts = [part for part in getattr(bigger, "geoms", ()) if part.geom_type == "Polygon" and part.covers(inside)]
        if not parts:
            return None, 0.0
        bigger = parts[0]
    bigger = orient(bigger.simplify(RESOLUTION_MM), sign=turn)            # no corner on a straight side
    bigger = _as_an_area_holds_it(bigger, shape, turn)
    if bigger is None:
        return None, 0.0
    added = bigger.area - shape.area
    if added < min(reaches) ** 2:                          # less than a square of the smallest step: no ground at all
        return None, 0.0
    return bigger, round(added, 3)


def _as_an_area_holds_it(bigger, shape, turn: float):
    """The grown ground as an AREA holds it: its corners as the area file writes them (COORD_DIGITS), ONE VALID polygon
    that still covers the area as it was. Cutting the ground of other parts out of a grown polygon can leave a ring
    that touches itself or a hole on the edge (the CHECKER's measure on the H743's memory block, 2026-12-07: the proof
    ended as an input error on a polygon of its own making); such a polygon is mended once (the pieces that only
    touch fall apart, the one the area stands on is kept) - and where that does not give a polygon the area can
    have there is no ground to grow on: None."""
    def written(polygon):
        return Polygon(_ring_of(polygon.exterior), [_ring_of(hole) for hole in polygon.interiors])

    found = written(bigger)
    if not found.is_valid:
        mended = found.buffer(0)
        inside = shape.representative_point()
        parts = [part for part in getattr(mended, "geoms", [mended]) if part.geom_type == "Polygon" and part.covers(inside)]
        if not parts:
            return None
        found = written(orient(parts[0], sign=turn))
    if not found.is_valid or found.is_empty or not found.buffer(RESOLUTION_MM).covers(shape):
        return None
    return orient(found, sign=turn)


def _ring_of(ring) -> List[List[float]]:
    """A shapely ring as the corner list of an area: without its closing point, from its first corner in the
    order (x, y) - the same polygon always gives the same list."""
    corners = [[round(float(x), COORD_DIGITS) + 0.0, round(float(y), COORD_DIGITS) + 0.0] for x, y in list(ring.coords)[:-1]]
    first = corners.index(min(corners))
    return corners[first:] + corners[:first]


def area_on(area: Area, shape) -> Area:
    """The same area on the grown ground: every field of `area`, the polygon and the holes of `shape`."""
    data = area.to_dict()
    data["polygon"] = _ring_of(shape.exterior)
    data["holes"] = [_ring_of(hole) for hole in shape.interiors]
    return Area.from_dict(data)


__all__ = ["CLOSED_BY_RULE", "NO_EXIT", "OWN_EDGE", "wanted", "grown", "area_on"]
