"""
pcbx.tune.shape - the GEOMETRY of a meander as a pure function (F4-2, task C-610; swarm/INTERFACES.md B.7;
knowledge/research/length_tuning.md section 3 (5) to (7)).

    found = meander(stretch, room, add_mm, values, side=None, style="bumps")
    values = values_for(context, layer, width_mm, pair=None)        the one place that asks the registry
    added(amplitude, chamfer) / amplitude_for(extra, chamfer) / bump(base, amplitude, chamfer)      one bump

`meander` reads and writes NO board, no router, no file and no clock: numbers in, numbers out, the same input the
same output. WHICH net, WHICH stretch, the room a stretch has on the board, the exact check of the result against the
board and the laying are the wiring's (pcbx.tune.meander, task B-402).

    stretch   {"start": [x, y], "end": [x, y], "width_mm": w} - ONE straight piece of a track, board coordinates.
              For style "together" it is the CENTRE LINE of a pair, with "gap_mm": the pair's gap, copper to copper.
    room      where the meander's CENTRE LINE may lie, its edge included: a shapely Polygon / MultiPolygon, or a list
              of corner lists. The caller has taken off it what the copper needs; this function tests its own
              points and the pieces between them against `room` and nothing else. The stretch lies in it.
    add_mm    the length to add, > 0.
    values    the registry's meander values as numbers (`values_for`): leg_gap_mm, amplitude_max_mm, chamfer_mm,
              segment_min_mm, amplitude_min_mm, amplitude_step, amplitude_refine - every one of them: this module
              holds no number of its own in their place, and values without one of them are refused.
    side      +1: the side of the vector (-dy, dx) of start -> end (its left where y points up), -1: the other side,
              None: the side on which more fits (a tie: +1). All bumps of one meander stand on one side.
    style     "bumps": bumps with legs up to amplitude_max_mm, as many as are needed and fit;
              "pair": ONE line of a pair - low bumps WITHOUT legs, every top and every piece of the run between two
              bumps at least segment_min_mm long (3 track widths), no higher than amplitude_max_mm (under one gap)
              and no lower than amplitude_min_mm (the rise as long as the track is wide);
              "together": BOTH lines of a pair bent as one - the bumps are those of the centre line, made wide enough
              that the inner line keeps every measure; `lines` are the two lines, the gap kept between them.

    -> {"ok": the length added is the length asked for, within 0.005 mm,
        "points": [[x, y], ...] the polyline that replaces the stretch: first = start, last = end, every coordinate
                  rounded to 1e-6 mm BEFORE the length is taken, no two points the same, corners of 45 degrees only,
        "added_mm": length_of_points(points) - length_of_points([start, end])      (pcbx.tune.length_of_points),
        "bumps": n, "amplitude_mm": the largest, "side": +1 | -1,
        "missing_mm": add_mm - added_mm (0 where ok), "why": None | what stops it, in words,
        "room_request": None | {"rect": [x0, y0, x1, y1], "needed_mm": missing_mm} - what F4 asks of the nudge (F5):
                  the rectangle beside the stretch that the meander for the WHOLE length takes in free room, from
                  where its first bump stands - with that much room this stretch holds the length. None where room
                  would not help: the stretch is too short for these bumps, or no bumps add just that length,
        "room_tests": how often the room was asked (the work this call did),
        "lowest_mm": only where `add_mm` is less than the lowest bump adds: what that bump adds (B-418 - the tuner
                  asks for exactly that where the net then still stands inside),
        "lines": [[...], [...]] for style "together": the line on the +1 side of the centre line and the other}

NOT ALL FITS: it returns THE MOST THAT FITS (ok false, added_mm < add_mm, `why` says how much and what stops it) -
never a silent skip, never a partial meander handed over as whole. NOTHING fits: `points` is the stretch's two ends,
added_mm 0. It never adds more than add_mm + 0.005.

A BUMP is plain track: from the run a corner of 45 degrees, a leg, a corner, the top, and back the same way. With the
amplitude a, the corner cut c (`chamfer_mm`) and the gap g between its legs (`leg_gap_mm`, centre line to centre
line: the coupling rule of the meander's own legs) it takes g + 2 c of the run and adds
        2 a - (8 - 4 sqrt(2)) c  =  2 a - 2.343 c                 (for a <= 2 c the legs are gone: a (2 sqrt(2) - 2)).
WHAT THE VALUES DECIDE:
  spacing    the two legs of a bump stand g apart, the legs of two neighbouring bumps g apart again (g - 2 c of the
             run between their feet); the first bump begins segment_min_mm from the stretch's start, the last ends
             as far before its end. Where g is less than two corner cuts and the shortest piece, THAT is the legs'
             distance: the top between a bump's upper corners is a piece like every other;
  corners    every corner turns by 45 degrees - no acute corner, no right angle; a corner piece is c sqrt(2) long, and
             where that is less than segment_min_mm the corner cut is made as much larger;
  pieces     no piece of the result is shorter than segment_min_mm: a leg is either gone (a <= 2 c) or at least that
             long (a >= 2 c + segment_min_mm) - an amplitude between the two is not laid;
  amplitude  at most amplitude_max_mm, at least amplitude_min_mm, and as much of that as the room at the bump's place
             holds: from the largest the amplitude steps down by amplitude_step until the bump lies in the room, then
             the step between is halved amplitude_refine times - a fixed number of questions to the room for every
             place (a budget in work, not in seconds). Where the bumps found so are short of the length, the room
             is asked for just what is missing: every place the room stops, for the bump that adds its even share of
             it - and those that hold theirs once more, for what the others could not take;
  places     a bump stands where the room holds one: along the stretch from its start, the next place right behind
             the bump before it; where no bump lies in the room the place slides on by the shortest piece
             (segment_min_mm). A place is asked for its room only when it is needed, and first for the feet of a
             bump alone - what every bump that is laid shares of its first and last rise: one question passes a
             place that has no room at all.
THE LENGTH IS MET EXACTLY: a place's bump adds one of the lengths its room and the values allow (without legs, or with
them), or the place stays empty; what a row of places can add is reckoned as the sums of those lengths - EVERY choice
of bumps, not one way of sharing. Places are taken along the stretch until they hold the length asked for. Then,
from the last place back, a place stays empty where those before it hold what is left, and a bump is given the range
that takes most; what is asked for is shared among these bumps as evenly as their ranges allow (the level of water
in vessels of different depth) - solved, not stepped. Where NO choice of bumps on the places there are adds the
length exactly, the most that stays under it is laid and `why` says what is left.
A PAIR BENT TOGETHER (style "together"): a line that runs d/2 beside the centre line (d = gap + width) loses
d tan(22.5) at a piece between two corners that turn towards it and gains as much between two that turn away - over a
whole bump both lines come out as long as the centre line. So the centre line's corner cut is made large enough that
the inner line's corner piece is still segment_min_mm long, its legs far enough apart that the inner lines' legs
keep leg_gap_mm, and the run between two bumps long enough for the inner line.
"""
from __future__ import annotations

import math
from typing import Callable, Dict, List, Optional, Sequence, Tuple

from shapely.geometry import LineString, MultiLineString, Polygon
from shapely.geometry.base import BaseGeometry
from shapely.ops import unary_union
from shapely.prepared import prep

from .length import length_of_points

ROOT2 = math.sqrt(2.0)
CORNERS = 8.0 - 4.0 * ROOT2           # 2.343: what the four corners of a bump with legs take back, in corner cuts
LEGLESS = 2.0 * ROOT2 - 2.0           # 0.828: what a bump without legs adds, per millimetre of its amplitude
MITRE = math.tan(math.radians(22.5))  # 0.414: a line d/2 beside a corner of 45 degrees is d/2 * this shorter or longer there
EQUAL_MM = 0.005                      # `ok`: the length added is the length asked for within this (INTERFACES B.7)
TOUCH_MM = 1e-6                       # the room's edge is part of it: one nanometre, the rounding of the points
STYLES = ("bumps", "pair", "together")
NUMBERS = ("leg_gap_mm", "amplitude_max_mm", "chamfer_mm", "segment_min_mm", "amplitude_min_mm", "amplitude_step",
           "amplitude_refine")
Pt = Tuple[float, float]
Span = Tuple[float, float]             # (least, most): the amplitudes that are laid, the lengths a bump adds, sums of them


# --------------------------------------------------------------------------------------------- one bump
def added(amplitude: float, chamfer: float) -> float:
    """The length a bump of this amplitude adds to its run (module text)."""
    corner = min(float(chamfer), float(amplitude) / 2.0)
    return 2.0 * float(amplitude) - CORNERS * corner


def amplitude_for(extra: float, chamfer: float) -> float:
    """The amplitude of the bump that adds exactly `extra` (the inverse of `added`)."""
    edge = added(2.0 * chamfer, chamfer)                  # a bump whose legs are just gone
    if extra >= edge:
        return (float(extra) + CORNERS * float(chamfer)) / 2.0
    return float(extra) / LEGLESS


def bump(base: float, amplitude: float, chamfer: float) -> List[Pt]:
    """The corner points of one bump in its own frame: along the run from (0, 0) to (base, 0), out to `amplitude`.
    A bump no higher than two corner cuts has no legs: up at 45 degrees, the top, down again."""
    corner = min(float(chamfer), float(amplitude) / 2.0)
    if amplitude - 2.0 * corner <= 1e-9:
        points = [(0.0, 0.0), (2.0 * corner, amplitude), (base - 2.0 * corner, amplitude), (base, 0.0)]
    else:
        points = [(0.0, 0.0), (corner, corner), (corner, amplitude - corner), (2.0 * corner, amplitude),
                  (base - 2.0 * corner, amplitude), (base - corner, amplitude - corner), (base - corner, corner), (base, 0.0)]
    out: List[Pt] = []
    for point in points:
        if not out or math.hypot(point[0] - out[-1][0], point[1] - out[-1][1]) > 1e-9:
            out.append(point)
    return out


# --------------------------------------------------------------------------------------------- the frame of a stretch
class _Frame:
    """A straight stretch and the frame along it: u from its start towards its end, v across (the +1 side)."""

    def __init__(self, start: Sequence[float], end: Sequence[float]):
        self.start = (round(float(start[0]), 6), round(float(start[1]), 6))
        self.end = (round(float(end[0]), 6), round(float(end[1]), 6))
        dx, dy = self.end[0] - self.start[0], self.end[1] - self.start[1]
        self.length = math.hypot(dx, dy)
        self.along = (dx / self.length, dy / self.length) if self.length > 0.0 else (1.0, 0.0)
        self.across = (-self.along[1], self.along[0])

    def at(self, u: float, v: float) -> Pt:
        return (round(self.start[0] + u * self.along[0] + v * self.across[0], 6),
                round(self.start[1] + u * self.along[1] + v * self.across[1], 6))


def _as_room(room) -> BaseGeometry:
    """`room` as one shapely geometry: a geometry as it is, a list of corner lists as the union of their polygons."""
    if isinstance(room, BaseGeometry):
        return room
    rings = [ring for ring in (room or []) if len(ring) >= 3]
    return unary_union([Polygon([(float(x), float(y)) for x, y in ring]) for ring in rings]) if rings else Polygon()


def _clean(points: Sequence[Pt]) -> List[Pt]:
    """The points without one that repeats the point before it."""
    out: List[Pt] = []
    for point in points:
        if not out or point != out[-1]:
            out.append(point)
    return out


def _beside(points: Sequence[Pt], distance: float) -> List[Pt]:
    """The line that runs `distance` beside a polyline on its +1 side (negative: on the other), its corners mitred:
    every piece of it is parallel to its piece of the polyline, `distance` away."""
    normals = []
    for start, end in zip(points, points[1:]):
        length = math.hypot(end[0] - start[0], end[1] - start[1])
        normals.append((-(end[1] - start[1]) / length, (end[0] - start[0]) / length))
    out: List[Pt] = []
    for index, point in enumerate(points):
        before = normals[index - 1] if index > 0 else normals[0]
        after = normals[index] if index < len(normals) else normals[-1]
        scale = distance / (1.0 + before[0] * after[0] + before[1] * after[1])
        out.append((round(point[0] + scale * (before[0] + after[0]), 6), round(point[1] + scale * (before[1] + after[1]), 6)))
    return out


# --------------------------------------------------------------------------------------------- the measures of a style
def _number(values: dict, name: str) -> float:
    """One of the caller's numbers (`values_for`): this module holds none of its own in its place."""
    if values.get(name) is None:
        raise ValueError(f'values names no "{name}": the numbers `values_for` gives are asked ({", ".join(NUMBERS)})')
    return float(values[name])


def _measures(stretch: dict, values: dict, style: str) -> dict:
    """The measures a style lays its bumps by, from the values (module text): corner cut, base and run between two
    bumps, the run kept at both ends, and the amplitudes that are laid (`legal`: [(least, most), ...])."""
    width = float(stretch["width_mm"])
    least = _number(values, "segment_min_mm")
    highest = _number(values, "amplitude_max_mm")
    floor = _number(values, "amplitude_min_mm")
    step = _number(values, "amplitude_step")
    refine = int(_number(values, "amplitude_refine"))
    if not least > 0.0:
        raise ValueError(f"segment_min_mm {least:g}: a length above 0 is asked")
    if not 0.0 < step < 1.0:
        raise ValueError(f"amplitude_step {step:g}: a ratio between 0 and 1 is asked")
    if style == "pair":                                   # low bumps without legs: every amplitude up to the largest is one
        if not floor > 0.0:
            raise ValueError('style "pair": an amplitude_min_mm above 0 is asked - the rise of a bump without legs has no '
                             'other shortest length')
        return {"chamfer": highest, "base": least + 2.0 * highest, "between": least, "ends": least, "highest": highest,
                "legal": [(floor, highest)] if floor <= highest + 1e-12 else [], "step": step, "refine": refine, "spread": 0.0,
                "width": width, "least": least, "beside": 0.0}
    chamfer, gap, spread, beside = _number(values, "chamfer_mm"), _number(values, "leg_gap_mm"), 0.0, 0.0
    if style == "together":                               # the centre line of a pair: wide enough for its inner line
        beside = (float(stretch["gap_mm"]) + width) / 2.0
        spread = 2.0 * beside * MITRE
        gap += 2.0 * beside
    # a corner piece (the corner cut times root 2) and the top of a bump - what is left of the leg gap between its two
    # upper corners - are pieces like every other: the corner cut is at least the shortest piece over root 2, the legs
    # stand at least two corner cuts and the shortest piece apart (the registry's own values give exactly that)
    chamfer = max(chamfer, (least + spread) / ROOT2)
    gap = max(gap, 2.0 * chamfer + least + spread)
    low = max(floor, least / ROOT2)
    legal = [(low, min(2.0 * chamfer, highest)), (max(low, 2.0 * chamfer + least), highest)]
    return {"chamfer": chamfer, "base": gap + 2.0 * chamfer, "between": gap - 2.0 * chamfer,
            "ends": least + spread / 2.0, "highest": highest, "legal": [(a, b) for a, b in legal if a <= b + 1e-12],
            "step": step, "refine": refine, "spread": spread, "width": width, "least": least, "beside": beside}


def _down(value: float, legal: Sequence[Span]) -> float:
    """The largest amplitude that is laid and no larger than `value`; 0.0 where there is none."""
    for least, most in reversed(legal):
        if value >= least - 1e-12:
            return min(value, most)
    return 0.0


def _up(value: float, legal: Sequence[Span]) -> Optional[float]:
    """The smallest amplitude that is laid and no smaller than `value`; None where there is none."""
    for least, most in legal:
        if value <= most + 1e-12:
            return max(value, least)
    return None


def _largest(fits: Callable[[float], bool], most: float, measures: dict) -> float:
    """The largest amplitude no larger than `most` that is laid and whose bump lies in the room; 0.0 where none does.
    From the largest down by `step`, then the step between the last that did not fit and the first that does is
    halved `refine` times (a half that is no amplitude that is laid: the first one above it): a fixed number of
    questions."""
    legal = measures["legal"]
    steps: List[float] = []
    value = most
    lowest = legal[0][0] if legal else 0.0
    while legal and value >= lowest - 1e-12:
        laid = _down(value, legal)
        if laid > 0.0 and (not steps or laid < steps[-1] - 1e-9):
            steps.append(laid)
        value *= measures["step"]
    if legal and (not steps or lowest < steps[-1] - 1e-9) and lowest <= most + 1e-12:
        steps.append(lowest)
    failed: Optional[float] = None
    for candidate in steps:
        if fits(candidate):
            found = candidate
            for _round in range(measures["refine"] if failed is not None else 0):
                middle = _down((found + failed) / 2.0, legal)
                if middle <= found + 1e-9:                # the middle is no amplitude that is laid: the first one above it
                    above = _up((found + failed) / 2.0, legal)
                    if above is None or above >= failed - 1e-9:
                        break
                    middle = above
                if fits(middle):
                    found = middle
                else:
                    failed = middle
            return found
        failed = candidate
    return 0.0


def _level(bounds: Sequence[Span], amount: float) -> float:
    """The level at which vessels hold `amount` together where each holds the level, but no less than its `least`
    and no more than its `most`: the most even share. `amount` lies between the sum of the least and of the most."""
    def held(level: float) -> float:
        return sum(min(max(level, least), most) for least, most in bounds)

    marks = sorted({mark for pair in bounds for mark in pair})
    below = marks[0]
    for mark in marks[1:]:
        if held(mark) >= amount:                          # between two marks no vessel changes: a straight line
            rise = held(mark) - held(below)
            return below + (amount - held(below)) / rise * (mark - below) if rise > 0.0 else below
        below = mark
    return marks[-1]


def _holds(sums: Sequence[Span], value: float) -> bool:
    return any(least - 1e-9 <= value <= most + 1e-9 for least, most in sums)


def _reachable(before: Sequence[Span], ranges: Sequence[Span], limit: float) -> List[Span]:
    """The sums that are reached with one place more, as intervals: those reached before it (the place stays empty),
    and each of them with a length of one of the place's ranges added - nothing above `limit`."""
    found = list(before)
    for low, high in ranges:
        for least, most in before:
            top = min(most + high, limit)
            if least + low <= top + 1e-9:
                found.append((min(least + low, top), top))
    merged: List[Span] = []
    for least, most in sorted(found):
        if merged and least <= merged[-1][1] + 1e-9:
            merged[-1] = (merged[-1][0], max(merged[-1][1], most))
        else:
            merged.append((least, most))
    return merged


def _split(reached: Sequence[Sequence[Span]], ranges: Sequence[Sequence[Span]]) -> Dict[int, float]:
    """What the bump of each place adds so that together they add the largest sum that is reached (module text, THE
    LENGTH IS MET EXACTLY). reached[k]: the sums the first k places reach; ranges[i]: what a bump at place i can add.
    -> {place: the length its bump adds} - a place that is not named stays empty."""
    total = reached[-1][-1][1]
    left = total
    bounds: Dict[int, Span] = {}
    for index in range(len(ranges) - 1, -1, -1):
        before = reached[index]
        if _holds(before, left):
            continue                                      # the places before this one hold it: it stays empty
        best: Optional[Tuple[float, Span]] = None
        for low, high in ranges[index]:                   # the range - without legs, with them - that takes most
            for least, most in before:
                top = min(high, left - least)
                if top >= max(low, left - most) - 1e-8 and (best is None or top > best[0]):
                    best = (top, (low, high))
        if best is not None:
            bounds[index] = best[1]
            left -= best[0]
    if not bounds:
        return {}
    level = _level(list(bounds.values()), total)          # ... and shared as evenly as these ranges allow
    return {index: min(max(level, low), high) for index, (low, high) in bounds.items()}


# --------------------------------------------------------------------------------------------- one side of a stretch
def _one_side(frame: _Frame, inside: Callable[[Sequence[Pt]], bool], feet_inside: Callable[[Sequence[Sequence[Pt]]], bool],
              add: float, measures: dict, side: int) -> dict:
    """The meander of one side: where its bumps stand, how high each may be in the room, and what each adds so that
    together they add the length asked for (module text). The places are found along the stretch one after the other,
    each only when it is needed: where no bump lies in the room the place slides on by the shortest piece. A place
    is first asked for the FEET of a bump - the first and the last rise, as far as every bump that is laid shares
    them: ONE question passes a place that has no room at all.
    -> {"points", "bumps", "amplitude", "places": how many were found, "most": their largest amplitudes, "passed": how
        often a place slid on, "said": why the length is not met exactly ("" where the room or the stretch stops it)}"""
    chamfer, base, legal = measures["chamfer"], measures["base"], measures["legal"]
    last = frame.length - measures["ends"] - base
    foot = min(chamfer, legal[0][0])                      # how far up the rise of every bump that is laid is the same

    def shape(position: float, amplitude: float) -> List[Pt]:
        return _clean([frame.at(position + u, side * v) for u, v in bump(base, amplitude, chamfer)])

    def feet(position: float) -> List[List[Pt]]:
        return [[frame.at(position, 0.0), frame.at(position + foot, side * foot)],
                [frame.at(position + base - foot, side * foot), frame.at(position + base, 0.0)]]

    def gain(amplitude: float) -> float:
        return added(amplitude, chamfer)

    def room_at(position: float, most: float) -> float:   # the largest amplitude that is laid and lies in the room there
        return _largest(lambda amplitude: inside(shape(position, amplitude)), most, measures)

    places: List[float] = []                              # where a bump may stand, in their order along the stretch
    most: List[float] = []                                # ... and the largest amplitude the room holds there
    cursor = [measures["ends"]]
    passed = [0]                                          # how often a place slid on: no bump lay in the room there

    def one_more() -> bool:
        """The next place along the stretch where a bump lies in the room; False where the stretch ends first."""
        position = cursor[0]
        while position <= last + 1e-9:
            amplitude = room_at(position, measures["highest"]) if feet_inside(feet(position)) else 0.0
            if amplitude > 0.0:
                places.append(position)
                most.append(amplitude)
                cursor[0] = position + base + measures["between"]
                return True
            position += measures["least"]
            passed[0] += 1
        cursor[0] = position
        return False

    def ranges(index: int) -> List[Span]:
        """What a bump at this place can add: the lengths of the amplitudes that are laid, up to the place's largest."""
        return [(gain(least), gain(min(highest, most[index]))) for least, highest in legal if most[index] >= least - 1e-12]

    stopped: set = set()                                  # the places whose room refused more than the steps found
    asked_at: Optional[float] = None                      # what was missing when the room was last asked for more
    while True:                                           # (a round lowers or raises a place for good, or it is the last)
        reached: List[List[Span]] = [[(0.0, 0.0)]]
        for index in range(len(places)):
            reached.append(_reachable(reached[-1], ranges(index), add))
        while not _holds(reached[-1], add) and one_more():                         # a place more, until they hold the length
            reached.append(_reachable(reached[-1], ranges(len(places) - 1), add))
        gains = _split(reached, [ranges(index) for index in range(len(places))])
        chosen = {index: amplitude_for(extra, chamfer) for index, extra in gains.items()}
        changed = False
        for index, amplitude in chosen.items():           # a room with something IN it: lower is not always inside
            if amplitude < most[index] - 1e-9 and not inside(shape(places[index], amplitude)):
                most[index] = room_at(places[index], amplitude)
                changed = True
        left = add - sum(gains.values())
        open_places = [index for index in range(len(places))
                       if index not in stopped and 0.0 < most[index] < measures["highest"] - 1e-9]
        if not changed and left > 1e-9 and open_places and (asked_at is None or left < asked_at - 1e-9):
            # short of the length, and the steps found the room only to within a share of a step: every place the room
            # stops is asked for the bump that adds its even share of what is missing - a room that holds just what
            # is needed is used. A place that refuses is not asked again; the others are, for what it could not take.
            asked_at = left
            for index in open_places:
                more = _up(amplitude_for(gain(most[index]) + left / len(open_places), chamfer), legal)
                if more is not None and more <= measures["highest"] + 1e-12 and inside(shape(places[index], more)):
                    most[index] = more
                    changed = True
                else:
                    stopped.add(index)
        if not changed:
            break
    said = ""
    if left > 1e-9 and sum(gain(amplitude) for amplitude in most) > add + 1e-9:
        # neither the room nor the stretch: no choice of bumps on these places adds exactly what is asked for
        lowest = gain(legal[0][0])
        said = f"what is left to add ({left:.4g} mm) is " + (
            f"less than the lowest bump adds ({lowest:.4g} mm)" if left < lowest - 1e-9 else
            f"no length the {len(places)} bump(s) that have a place here can add")
        if len(legal) > 1:
            said += (f" - a bump adds up to {gain(legal[0][1]):.4g} mm without legs or {gain(legal[1][0]):.4g} mm and more with "
                     f"them: a leg shorter than {measures['least']:g} mm is not laid")
    points: List[Pt] = [frame.start]
    for index in sorted(chosen):
        if chosen[index] > 0.0:
            points += shape(places[index], chosen[index])
    points.append(frame.end)
    laid = [amplitude for amplitude in chosen.values() if amplitude > 0.0]
    return {"points": _clean(points), "bumps": len(laid), "amplitude": max(laid) if laid else 0.0,
            "places": len(places), "most": list(most), "passed": passed[0], "said": said}


# --------------------------------------------------------------------------------------------- the call
def meander(stretch: dict, room, add_mm: float, values: dict, side: Optional[int] = None, style: str = "bumps") -> dict:
    """The meander that adds `add_mm` to a straight stretch inside `room` (module text; swarm/INTERFACES.md B.7)."""
    if style not in STYLES:
        raise ValueError(f"style {style!r}: one of {', '.join(STYLES)} is asked")
    if side not in (None, 1, -1):
        raise ValueError(f"side {side!r}: +1, -1 or None is asked")
    add = float(add_mm)
    if not add > 0.0:
        raise ValueError(f"add_mm {add_mm!r}: a length above 0 is asked")
    if style == "together" and stretch.get("gap_mm") is None:
        raise ValueError('style "together": the stretch is the centre line of a pair and names its "gap_mm"')
    frame = _Frame(stretch["start"], stretch["end"])
    measures = _measures(stretch, values, style)
    whole = _as_room(room)
    tests = [0]
    result = {"ok": False, "points": [list(frame.start), list(frame.end)], "added_mm": 0.0, "bumps": 0, "amplitude_mm": 0.0,
              "side": side if side in (1, -1) else 1, "missing_mm": round(add, 6), "why": None, "room_request": None,
              "room_tests": 0}
    if style == "together":
        result["lines"] = [[list(point) for point in _beside([frame.start, frame.end], offset)]
                           for offset in (measures["beside"], -measures["beside"])] if frame.length > 0.0 else []

    def request(of_side: int) -> Optional[dict]:
        """The rectangle beside the stretch that the meander for the WHOLE length takes in free room, from where its
        first bump stands: with that much room this stretch holds the length. None where free room would not help -
        the stretch is too short for these bumps, or no bumps add just that length."""
        free = [(added(least, measures["chamfer"]), added(most, measures["chamfer"])) for least, most in measures["legal"]]
        if result["missing_mm"] <= EQUAL_MM or not free or frame.length <= 0.0:
            return None
        reached: List[List[Span]] = [[(0.0, 0.0)]]
        while not _holds(reached[-1], add):               # a bump more, until they add the length
            reached.append(_reachable(reached[-1], free, add))
            along = (len(reached) - 1) * measures["base"] + (len(reached) - 2) * measures["between"]
            if reached[-1] == reached[-2] or along > frame.length - 2.0 * measures["ends"] + 1e-9:
                return None
        gains = _split(reached, [free] * (len(reached) - 1))
        height = max(amplitude_for(extra, measures["chamfer"]) for extra in gains.values())
        first, along = measures["ends"], len(gains) * measures["base"] + (len(gains) - 1) * measures["between"]
        corners = [frame.at(first, 0.0), frame.at(first + along, 0.0), frame.at(first, of_side * height),
                   frame.at(first + along, of_side * height)]
        xs, ys = [point[0] for point in corners], [point[1] for point in corners]
        return {"rect": [min(xs), min(ys), max(xs), max(ys)], "needed_mm": result["missing_mm"]}

    def nothing(why: str, ask: bool = True) -> dict:
        """The stretch as it was, with the reason - and what to ask of the nudge (`ask`: where room is what lacks)."""
        result.update(why=why, room_tests=tests[0])
        result["room_request"] = request(result["side"]) if ask else None
        return result

    if frame.length <= 0.0:
        return nothing("the stretch has no length")
    if whole.is_empty:
        return nothing("the room is empty")
    held = prep(whole.buffer(TOUCH_MM, join_style=2))     # the edge is part of the room: the rounding of the points
    near = prep(whole.buffer(2.0 * TOUCH_MM, join_style=2))                        # ... and of a part of a piece, rounded again

    def inside(points: Sequence[Pt]) -> bool:
        tests[0] += 1
        return bool(held.covers(LineString(points)))

    def feet_inside(lines: Sequence[Sequence[Pt]]) -> bool:
        tests[0] += 1
        return bool(near.covers(MultiLineString([list(line) for line in lines])))

    if not inside([frame.start, frame.end]):
        return nothing("the stretch itself does not lie in the room it was given", ask=False)
    if not measures["legal"]:
        return nothing(f"no amplitude is laid with these values: the largest ({measures['highest']:g} mm) is under the smallest "
                       f"a bump needs")
    needs = measures["base"] + 2.0 * measures["ends"]
    if frame.length < needs - 1e-9:
        return nothing(f"the stretch is {frame.length:.4g} mm long: one bump with the run at both its ends needs {needs:.4g} mm")
    smallest = added(measures["legal"][0][0], measures["chamfer"])
    if add < smallest - 1e-9:
        result["lowest_mm"] = smallest                        # B-418: said as a number too (the docstring's `lowest_mm`) -
        #                                                       as it is reckoned: asked for again, it is not `less` by a rounding
        return nothing(f"{add:.4g} mm is less than the lowest bump adds ({smallest:.4g} mm with these values)")

    found = {}
    for one in ([side] if side in (1, -1) else [1, -1]):
        tried = _one_side(frame, inside, feet_inside, add, measures, one)
        tried["added"] = length_of_points(tried["points"]) - length_of_points([frame.start, frame.end])
        found[one] = tried
        if abs(add - tried["added"]) <= EQUAL_MM:
            break                                         # all of it on this side: the other cannot add more
    best = max(found, key=lambda one: (round(found[one]["added"], 6), one))        # more fits; a tie: +1
    plan = found[best]
    gained = max(0.0, round(plan["added"], 6))
    result.update(side=best, room_tests=tests[0])
    if gained > add + EQUAL_MM:                           # (it cannot be: the split never passes the length - and is not trusted)
        return nothing(f"the bumps found add {gained:.4g} mm where {add:.4g} mm are asked for - a fault of pcbx.tune.shape: "
                       f"nothing is laid", ask=False)
    if plan["bumps"] == 0 or gained <= 0.0:
        return nothing("no bump lies in the room beside the stretch: " + (
            f"on the side asked for ({best:+d})" if side in (1, -1) else "on neither side") +
            f" is there room for the lowest one ({measures['legal'][0][0]:.4g} mm high over {measures['base']:.4g} mm of the run)")
    result.update(points=[list(point) for point in plan["points"]], added_mm=gained, bumps=plan["bumps"],
                  amplitude_mm=round(plan["amplitude"], 6), missing_mm=round(max(0.0, add - gained), 6))
    result["ok"] = abs(add - gained) <= EQUAL_MM
    if result["ok"]:
        result["missing_mm"] = 0.0                            # a whole answer misses nothing (CHECKER-2 on C-610: not 0.000001)
    if style == "together":
        result["lines"] = [[list(point) for point in _clean(_beside(plan["points"], offset))]
                           for offset in (measures["beside"], -measures["beside"])]
    if not result["ok"]:
        standing = [amplitude for amplitude in plan["most"] if amplitude > 0.0]
        lowest = min(standing)
        what = []                                         # what of the room stops them
        if lowest < measures["highest"] - 1e-9:
            what.append(f"the lowest {lowest:.4g} mm high where {measures['highest']:g} mm may be laid")
        if len(standing) < plan["places"]:
            what.append("a place where something in the room stands in the bump's way is left out")
        if plan["passed"]:
            what.append("part of the stretch has no room for one beside it")
        if plan["said"]:                                  # no choice of bumps on these places adds just that
            why = plan["said"]
        elif what:
            why = (f"the room beside the stretch stops them: along its {frame.length:.4g} mm {len(standing)} bump(s) lie in the "
                   f"room, " + " and ".join(what))
        else:                                             # every place holds a bump of the largest amplitude
            why = (f"the stretch stops them: its {frame.length:.4g} mm hold {plan['bumps']} bump(s) of the largest amplitude "
                   f"({measures['highest']:g} mm), each {measures['base']:.4g} mm of the run")
        result["why"] = f"{gained:.4g} of the {add:.4g} mm asked for fit - " + why
        result["room_request"] = request(best)
    return result


# --------------------------------------------------------------------------------------------- the registry's values
def values_for(context, layer: str, width_mm: float, pair: Optional[dict] = None) -> dict:
    """The registry's meander values for a track of this width on this layer, as numbers - THE ONE PLACE that asks
    pcbx.params for them (INTERFACES B.7). `pair`: None for a single line (style "bumps"); {"gap_mm": the pair's gap}
    for ONE LINE of a pair (style "pair": low bumps without legs, under one gap high, every straight piece three
    track widths); {"gap_mm": ..., "together": True} for the centre line of a pair bent as one (style "together":
    the leg gap of a pair's line - `meander` widens it by what its two lines need).
    -> {"leg_gap_mm", "amplitude_max_mm", "chamfer_mm", "segment_min_mm", "amplitude_min_mm", "amplitude_step",
        "amplitude_refine", "said": {value: where it comes from, in words}, "records": the registry's records read}"""
    from .. import params
    from . import values as _declared  # noqa: F401 - the numbers of this package are declared there
    width = round(float(width_mm), 4)

    def read(name: str, **scope):
        return params.resolve(f"tune.{name}", context, **scope)

    step, refine = read("amplitude_step"), read("amplitude_refine")
    found = {"amplitude_step": float(step.value), "amplitude_refine": int(refine.value)}
    said = {"amplitude_step": step.reason, "amplitude_refine": refine.reason}
    if pair and not pair.get("together"):                 # ONE LINE of a pair: low bumps without legs
        gap = float(pair["gap_mm"])
        widths, gaps = read("pair_bump_widths"), read("pair_bump_gaps")
        top = round(float(widths.value) * width, 6)
        # the largest hundredth of a millimetre still UNDER the gap's share; a rise as long as the track is wide
        highest = max(0.0, math.floor((float(gaps.value) * gap - gap - 1e-9) * 100.0) / 100.0)
        floor = math.ceil(width / ROOT2 * 1e6 - 1e-9) / 1e6
        found.update(leg_gap_mm=top, amplitude_max_mm=highest, chamfer_mm=highest, segment_min_mm=top, amplitude_min_mm=floor)
        said.update(
            leg_gap_mm=f"{top:g} mm: a line of a pair gets bumps without legs - the run between two of them is as long as a top",
            amplitude_max_mm=f"{highest:g} mm: under {float(gaps.value) - 1.0:g} of the pair's gap of {gap:g} mm "
                             f"(tune.pair_bump_gaps) - {gaps.reason}",
            chamfer_mm="a bump without legs has no corner cut of its own: it rises at 45 degrees to its amplitude",
            segment_min_mm=f"{top:g} mm: {float(widths.value):g} track widths of {width:g} mm (tune.pair_bump_widths) - "
                           f"{widths.reason}",
            amplitude_min_mm=f"{floor:g} mm: the rise of a bump without legs is a piece of track like every other - at 45 degrees "
                             f"it is the amplitude times root 2 long, and no piece is shorter than the track is wide ({width:g} mm)")
        records = [widths, gaps, step, refine]
    else:                                                 # a single line, or the centre line of a pair bent as one
        leg_gap = read("leg_gap", layer=layer, width=width, pair=bool(pair))
        highest, cut, lowest = read("amplitude_max", layer=layer), read("chamfer_widths"), read("amplitude_min")
        chamfer = round(float(cut.value) * width, 6)
        found.update(leg_gap_mm=float(leg_gap.value), amplitude_max_mm=float(highest.value), chamfer_mm=chamfer,
                     segment_min_mm=width, amplitude_min_mm=float(lowest.value))
        said.update(
            leg_gap_mm=leg_gap.reason, amplitude_max_mm=highest.reason, amplitude_min_mm=lowest.reason,
            chamfer_mm=f"{chamfer:g} mm: {float(cut.value):g} track width(s) of {width:g} mm (tune.chamfer_widths) - {cut.reason}",
            segment_min_mm=f"{width:g} mm: the track's own width - no piece of a meander is shorter than the track is wide "
                           f"(tune.chamfer_widths: {cut.reason})")
        records = [leg_gap, highest, cut, lowest, step, refine]
    found = {name: found[name] for name in NUMBERS}       # in the order `meander` names them
    found["said"] = {name: said[name] for name in NUMBERS}
    found["records"] = [record.as_dict() for record in records]
    return found
