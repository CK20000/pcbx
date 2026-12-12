"""
pcbx.route.ends - the END PIECE of a connection as KiCad counts it (BUILDER-B, task B-325; switch
V2-ROUTE-NO-DANGLING-END).

WHAT KICAD COUNTS. Its DRC calls a track segment dangling (`track_dangling`) when it finds no neighbour at one of the
segment's two end points: CONNECTIVITY_DATA::TestTrackEndpointDangling and `getMinDist`, connectivity_data.cpp of
KiCad 9, read on 2026-12-09. For every item whose copper touches the segment:

    hit at an end     the item's copper comes nearer to that END POINT than half the SEGMENT'S width
    one end hit       the item is counted at that end
    both ends hit     a zone's fill, a pad, a via: the segment is not dangling, whatever else stands there;
                      a track: counted at ONE end only - the end that lies nearer to the nearer of that track's own
                      two END POINTS; where they are equally near, the segment's far end (its `end`)
    dangling          one of the segment's two ends is left without a count

A piece of some length is hit at one end by each neighbour, and the count is what one expects. A SHORT piece is hit
at both ends: by the run that brought it, which is counted at the end they share, and by the track it arrives on - on
that track's BODY, a T - which is counted where ITS nearer end point happens to be nearer. Where that is the shared
end too, the far end has no count: KiCad calls a piece dangling that is joined at both ends, and a gate that holds
KiCad's count against the input's refuses the board for it (BUILDER-A, 2026-12-09: rp2040_mcu and tight_rp2040_mcu
of the fifteen areas, each for ONE piece of GND - (97.3, 105.6) -> (97.35, 105.6), 0.05 mm at width 0.15, the last
cell of a run onto the middle of a track that lies at 45 degrees).

"Shorter than half the width" is not the bound. A track of half width h hits BOTH ends of a piece of half width a as
soon as both lie within h + a of its centre line - with two tracks of one width, anywhere within a whole WIDTH of
it. Which end the count then falls on is decided by where that track's own end points lie, far from the place.

WHAT THIS MODULE DOES, AND WHERE. `mended` is asked by pcbx.route.core.Router.connect - the one place where a path
becomes pieces that are laid (v1's stage, the confined round, the pairs' legs and the power stage all go through it)
- for candidates that passed the exact check, before they are written. For each end of the connection, as long as
KiCad's count would leave the far end of the END PIECE without a neighbour although copper of the net stands there:

    NOT LAID          where the far end lies IN copper of the net (inside it, not on its rim) and the end of the
                      piece before it lies in the copper of everything that stands at the far end: the run ends
                      there, joined at its whole width - the end piece added nothing but the count
    DRAWN IN          else, where the piece before it is a track of the same layer and width: that piece is drawn
                      on to the far end (one piece instead of two; its line turns by what the end piece was long)
    LEFT AS IT IS     else - and where what then stands at the end is not counted at both ends either

An end that is ONE cell (the exit of an area: `connect` is given one point, and the exit counts as reached by a track
that ENDS on it) is never left out, only drawn in. An end in the air - an exit as it normally is - is KiCad's to
call dangling and is not touched.

No copper appears where none was asked for: a piece not laid is a piece less, and the core lays a drawn-in piece only
where the exact check finds nothing against it (else the candidates stand as they were). The piece before it joins
the same copper by KiCad's own rule - copper that touches is joined (pcbx.route.connectivity, connectivity_algo.cpp).

THE SWITCH is asked only where there is something to mend: a run in which no end piece is counted wrongly never asks
it. OFF: the candidates as they were.

    count(start, end, half, neighbours) -> {"start", "end", "at_start", "at_end"}       KiCad's count for one piece
    uncounted(board) -> [{"track", "end", "at", "joined"}]      the pieces of a board KiCad's count calls dangling
    loose_ends(board, among) -> [uuid]                          the copper of `among` that hangs on nothing (B-326)
    loose_pieces(board, among, at=None) -> [{"uuid", "round", "at", "after", "points"}]      ... with what each piece hung
                                                   on; `at`: the walk begun only at these points (the exits of areas)
    mended(router, net, candidates, on_a_point) -> the candidates with their end pieces mended, or None (nothing
                                                   to mend / the switch is off)

What it does not see: a board's graphics on copper (taken as a pad: never mended); the fill of a zone on a board that
did not come filled (there the router joins nothing to fill); arcs (the router lays none - an arc is a neighbour, by
its two end points, and is not judged itself).
"""
from __future__ import annotations

import math
from typing import List, Optional, Sequence, Tuple

import shapely
from shapely.geometry import LineString, Point

from .. import improve

SWITCH = "V2-ROUTE-NO-DANGLING-END"
NM = 1e-6                    # KiCad's unit, in mm
EPS = 5e-7                   # half of it: two distances nearer than this are one distance to KiCad
STEPS = 3                    # an end is mended at most this often (a run that ends in several short pieces)
ON_A_POINT_MM = 1e-4         # an end nearer than this to a point lies ON it (pcbx.route.confined._touching's measure)
Pt = Tuple[float, float]
Neighbour = Tuple[str, object, float, Optional[Tuple[Pt, Pt]]]     # (kind, centre geometry, radius, a track's two end points)


def _apart_nm(first: Pt, second: Pt) -> float:
    """The distance of two points as KiCad has them: on whole nanometres."""
    return math.hypot(round(first[0] / NM) - round(second[0] / NM), round(first[1] / NM) - round(second[1] / NM))


def _same(first: Pt, second: Pt) -> bool:
    return abs(first[0] - second[0]) < NM and abs(first[1] - second[1]) < NM


def _stands(point: Point, here: Pt, other_end: Pt, geometry, ends) -> bool:
    """Does a neighbour that hits the end point `here` of a piece STAND there? A pad, a via, fill: yes. A track: where
    it comes nearest to that point with its BODY, or with an end of its own that lies nearer to that point than to
    the piece's other end. The run that brings a short piece reaches the piece's far end too - with the round cap
    of the end they share, or of an end just behind it - and no copper stands at the far end for that."""
    if ends is None:
        return True
    found = shapely.shortest_line(point, geometry).coords[-1]
    nearest = (float(found[0]), float(found[1]))
    for tip in ends:
        if _same(nearest, tip):
            return _apart_nm(tip, here) < _apart_nm(tip, other_end)
    return True


def count(start: Pt, end: Pt, half: float, neighbours: Sequence[Neighbour]) -> dict:
    """KiCad's count for a straight piece of track (half its width: `half`) among the copper that touches it:
    {"start": a neighbour is counted at its start, "end": ... at its end, "at_start" / "at_end": copper STANDS at
    that end (`_stands`), counted there or not}. The piece is dangling for KiCad when "start" or "end" is False; it is
    joined there all the same when "at_..." of that end is True."""
    first, last = Point(start), Point(end)
    said = {"start": False, "end": False, "at_start": False, "at_end": False}
    for kind, geometry, radius, ends in neighbours:
        reach = radius + half - EPS
        hit_start = bool(shapely.distance(first, geometry) < reach)
        hit_end = bool(shapely.distance(last, geometry) < reach)
        said["at_start"] = said["at_start"] or (hit_start and _stands(first, start, end, geometry, ends))
        said["at_end"] = said["at_end"] or (hit_end and _stands(last, end, start, geometry, ends))
        if hit_start and hit_end:
            if kind != "Track" or ends is None:               # fill, a pad, a via: not dangling whatever else
                said["start"] = said["end"] = True
            elif min(_apart_nm(start, ends[0]), _apart_nm(start, ends[1])) < min(_apart_nm(end, ends[0]), _apart_nm(end, ends[1])):
                said["start"] = True
            else:
                said["end"] = True
        elif hit_start:
            said["start"] = True
        elif hit_end:
            said["end"] = True
    return said


def uncounted(board, connectivity=None) -> List[dict]:
    """The straight track pieces of a board that KiCad's count calls dangling, in the order of the board file:
    [{"track", "end": "start" | "end" (the end KiCad names), "at": that point, "joined": bool}]. `joined`: copper of
    the net STANDS at that end and is counted at the other one - the piece is joined at both ends and called dangling
    (what `mended` is for); False: the end is in the air (a stub, an exit of an area)."""
    from .connectivity import Connectivity
    picture = connectivity if connectivity is not None else Connectivity(board)
    out: List[dict] = []
    for track in board.tracks:
        node = picture._nodes.get(id(track))
        if node is None or track.kind == "arc" or _same(tuple(track.start), tuple(track.end)):
            continue
        neighbours: List[Neighbour] = []
        for key in picture._ordered(node.neighbours):
            other = picture._nodes[key]
            kind = "Zone" if other.zone else type(other.item).__name__
            ends = (tuple(other.item.start), tuple(other.item.end)) if kind == "Track" else None
            neighbours.append((kind, other.geom, other.radius, ends))
        said = count(tuple(track.start), tuple(track.end), track.width / 2.0, neighbours)
        if said["start"] and said["end"]:
            continue
        name = "start" if not said["start"] else "end"
        out.append({"track": track, "end": name, "at": tuple(track.start if name == "start" else track.end),
                    "joined": bool(said["at_" + name])})
    return out


def loose_ends(board, among, connectivity=None) -> List[str]:
    """THE COPPER OF `among` (uuids of tracks and vias on `board`) THAT HANGS ON NOTHING, found by taking it off piece
    by piece (B-326, D-099; the contract of BUILDER-A's pcbx.area.join.loose_ends, kept under pcbx/route so that the
    route stage imports nothing of pcbx.area): a TRACK with an end at which no copper of its net stands - no pad, no
    via, no other track that is still there, no fill (`count`: "at_start" / "at_end"; the round end of the run that
    brings a short piece is no copper standing at its far end) - and a VIA whose remaining neighbours lie on fewer than
    two layers (KiCad's `via_dangling`: connected on one layer only). What a piece hung on is looked at again, round by
    round, until nothing of `among` hangs: THE STUB OF AN EXIT NOBODY MET GOES BACK TO THE FIRST PAD, VIA OR JUNCTION
    IT LEFT FROM, and nothing between two things that hold it is ever parted. Copper that is not in `among` is never
    named and holds what ends on it; `board` is not changed.
    -> the uuids in the order they went - round by round, in the order of the board file within a round (the same
    board, the same answer, whatever the order of `among`)."""
    return [piece["uuid"] for piece in loose_pieces(board, among, connectivity)]


def loose_pieces(board, among, connectivity=None, at=None) -> List[dict]:
    """`loose_ends` WITH WHAT EACH PIECE HUNG ON, in the order they went:
    [{"uuid", "round": 1, 2, ..., "at": [(x, y)] - the end points of the track at which it hung when it went (a via,
    a track without length: its place), "after": [uuid] - the pieces that had touched it there and went before it
    ([] in the first round), "points": [numbers of the points of `at` it hangs behind] ([] without `at`)}].

    BEHIND WHAT WENT a piece goes too when nothing stands at one of its ends - or when KICAD'S OWN COUNT (`count`)
    then leaves one of its ends without a neighbour: a nub of a few microns that lies in the end cap of the piece
    before it is counted at ONE end only, and the judge reads KiCad's count (the GND stub of BUILDER-A's area J2_conn,
    2026-12-09: 93.75,79.7 - 93.75505,79.69495, 0.007 mm, between the run and the piece that ended on the exit - the
    body of the run STANDS at its far end, and KiCad calls it dangling all the same once the last piece is off).

    `at` (B-326, the exits of proven areas: [{"net", "layer", "at": (x, y), "reach": mm}]): THE WALK BEGINS AT THESE
    POINTS ONLY, and there by KiCad's count as well as by what stands. A track of `among`, of the point's net and
    layer, begins it with an end ON the point - or within `reach` of it with the point on its centre line: a stub that
    ran on to the next grid point beyond an edge on no grid line - where no copper stands or KiCad counts no
    neighbour: a hair laid from that grid point back onto the run holds nothing, the two hold each other in the air.
    A via of `among` at the point begins it when it joins fewer than two layers. Copper of `among` that hangs anywhere
    else is not named then, and what only touches a piece that went, at an end that is held, stays."""
    from .connectivity import Connectivity
    picture = connectivity if connectivity is not None else Connectivity(board)
    wanted = {str(uuid) for uuid in among}
    nodes = picture._nodes
    asked = [key for key in picture._ordered(nodes)
             if not nodes[key].zone and type(nodes[key].item).__name__ in ("Track", "Via") and str(nodes[key].item.uuid) in wanted]
    points = None if at is None else list(at)
    gone: dict = {}                                         # key -> the numbers of the points it hangs behind
    out: List[dict] = []
    number = 0
    while True:
        number += 1
        went = []
        for key in asked:
            if key in gone:
                continue
            if points is not None and number == 1:
                found = _begins(picture, key, points)
            else:
                found = _free(picture, key, gone, behind_only=points is not None)
            if found is not None:
                went.append((key, found))
        if not went:
            return out
        for key, (ends_free, after, begun) in went:
            behind = sorted(set(begun) | {point for other in after for point in gone[other]})
            out.append({"uuid": str(nodes[key].item.uuid), "round": number, "at": ends_free,
                        "after": [str(nodes[other].item.uuid) for other in after], "points": behind})
        for key, (_ends_free, after, begun) in went:        # (after the round: what went in it held nothing of the round)
            gone[key] = set(begun) | {point for other in after for point in gone.get(other, ())}


def _hangs(picture, key, gone) -> bool:
    """Does this track or via hang on nothing, with the pieces of `gone` taken off (`loose_ends`)?"""
    return _free(picture, key, gone) is not None


def _seen(other) -> Neighbour:
    kind = "Zone" if other.zone else type(other.item).__name__
    return (kind, other.geom, other.radius, (tuple(other.item.start), tuple(other.item.end)) if kind == "Track" else None)


def _hit(here: Pt, other, half: float) -> bool:
    """Does the copper of this neighbour come nearer to the end point `here` than half the piece's width (KiCad's hit)?"""
    return bool(shapely.distance(Point(here), other.geom) < other.radius + half - EPS)


def _layers_joined(node, live) -> int:
    layers = set()
    for other in live:
        mask = other.mask & node.mask                         # the layers on which the two can meet
        if mask:
            layers.add(mask & -mask)                          # one layer for each neighbour: its first, as KiCad names it
    return len(layers)


def _free(picture, key, gone, behind_only: bool = False) -> Optional[Tuple[List[Pt], List[object], List[int]]]:
    """A track or via that hangs with the pieces of `gone` taken off -> (the points at which it hangs, the keys of
    `gone` that touched it there, []); None: it does not hang. A track hangs where nothing stands at an end, and -
    behind a piece that went - where KiCad's count leaves an end without a neighbour. `behind_only` (a walk that
    began at given points): only what hangs at an end a piece that went had touched."""
    nodes = picture._nodes
    node = nodes[key]
    around = picture._ordered(node.neighbours)
    live = [nodes[other] for other in around if other not in gone]
    went = [other for other in around if other in gone]
    if behind_only and not went:
        return None
    if type(node.item).__name__ == "Via":
        return ([(float(node.item.x), float(node.item.y))], went, []) if _layers_joined(node, live) < 2 else None
    start, end = tuple(node.item.start), tuple(node.item.end)
    if _same(start, end):
        return None if live else ([start], went, [])
    half = node.item.width / 2.0
    said = count(start, end, half, [_seen(other) for other in live])
    nothing_stands = [name for name in ("start", "end") if not said["at_" + name]]
    uncounted = [name for name in ("start", "end") if not said[name]] if went else []
    ends_free = [name for name in ("start", "end") if name in nothing_stands or name in uncounted]
    if not ends_free:
        return None
    places = [start if name == "start" else end for name in ends_free]
    touched = [other for other in went if any(_hit(place, nodes[other], half) for place in places)]
    if not touched and (behind_only or not nothing_stands):
        return None                                         # (KiCad's count alone moves nothing that no piece that went had touched)
    return places, touched, []


def _begins(picture, key, points: Sequence[dict]) -> Optional[Tuple[List[Pt], List[object], List[int]]]:
    """Does the walk begin with this track or via - at one of `points` (`loose_pieces`)? -> (its ends there, [], the
    numbers of those points); None: it does not."""
    nodes = picture._nodes
    node = nodes[key]
    item = node.item
    live = [nodes[other] for other in picture._ordered(node.neighbours)]
    if type(item).__name__ == "Via":
        here = (float(item.x), float(item.y))
        numbers = [number for number, point in enumerate(points)
                   if item.net == point["net"] and point["layer"] in item.layers and _apart(here, point["at"]) < ON_A_POINT_MM]
        return ([here], [], numbers) if numbers and _layers_joined(node, live) < 2 else None
    if getattr(item, "kind", "") == "arc":
        return None
    start, end = tuple(item.start), tuple(item.end)
    mine = [(number, point) for number, point in enumerate(points) if item.net == point["net"] and item.layer == point["layer"]]
    if not mine:
        return None
    if _same(start, end):
        numbers = [number for number, point in mine if _apart(start, point["at"]) < ON_A_POINT_MM]
        return ([start], [], numbers) if numbers and not live else None
    said = count(start, end, item.width / 2.0, [_seen(other) for other in live])
    places, numbers = [], []
    line = LineString([start, end])
    for name, here in (("start", start), ("end", end)):
        if said[name] and said["at_" + name]:
            continue                                        # KiCad counts a neighbour there and copper stands there: it is met
        for number, point in mine:
            apart = _apart(here, point["at"])
            on_it = apart < ON_A_POINT_MM or (apart <= float(point.get("reach") or 0.0) + 1e-9
                                              and float(line.distance(Point(point["at"]))) < ON_A_POINT_MM)
            if on_it:
                numbers.append(number)
                if here not in places:
                    places.append(here)
    return (places, [], sorted(set(numbers))) if numbers else None


def _apart(first: Pt, second) -> float:
    return math.hypot(float(first[0]) - float(second[0]), float(first[1]) - float(second[1]))


# ---------------------------------------------------------------------- the candidates of one connection
def _shape(candidate: dict) -> Tuple[object, float]:
    """(centre geometry, radius) of a candidate, as pcbx.route.exact has it."""
    if candidate["kind"] == "track":
        start, end = tuple(candidate["start"]), tuple(candidate["end"])
        return (Point(start) if _same(start, end) else LineString([start, end])), candidate["width"] / 2.0
    return Point(tuple(candidate["at"])), candidate["size"] / 2.0


def _on_layer(router, candidate: dict, layer: str) -> bool:
    if candidate["kind"] == "track":
        return candidate["layer"] == layer
    first, last = candidate.get("layers") or (router.layers[0], router.layers[-1])
    low, high = sorted((router.layers.index(first), router.layers.index(last)))
    return low <= router.layers.index(layer) <= high


def _turned(pieces: Sequence[dict]) -> List[dict]:
    """The candidates the other way round: the last one first, every track from its end to its start."""
    out: List[dict] = []
    for piece in reversed(pieces):
        piece = dict(piece)
        if piece["kind"] == "track":
            piece["start"], piece["end"] = piece["end"], piece["start"]
        out.append(piece)
    return out


def _beside(router, pieces: Sequence[dict], index: int) -> List[Neighbour]:
    """The other candidates of the connection whose copper touches candidate `index` (a track)."""
    geometry, half = _shape(pieces[index])
    layer = pieces[index]["layer"]
    left, low, right, high = geometry.bounds
    out: List[Neighbour] = []
    for number, other in enumerate(pieces):
        if number == index or not _on_layer(router, other, layer):
            continue
        reach = half + (other["width"] if other["kind"] == "track" else other["size"]) / 2.0
        xs, ys = ((other["start"][0], other["end"][0]), (other["start"][1], other["end"][1])) if other["kind"] == "track" \
            else ((other["at"][0],), (other["at"][1],))
        if min(xs) > right + reach or max(xs) < left - reach or min(ys) > high + reach or max(ys) < low - reach:
            continue                                          # (far away: most pieces of a long path)
        shape, radius = _shape(other)
        if shapely.distance(geometry, shape) < radius + half - EPS:
            if other["kind"] == "track":
                out.append(("Track", shape, radius, (tuple(other["start"]), tuple(other["end"]))))
            else:
                out.append(("Via", shape, radius, None))
    return out


def _around(router, net: str, candidate: dict) -> List[Neighbour]:
    """The copper of the net ON THE BOARD that touches a track candidate: pads, tracks, vias and the fill of regions,
    from the index of the exact check (pcbx.route.exact - what the router wrote is in it as soon as it is written)."""
    exact = router.exact
    number = exact._index.get(candidate["layer"])
    if number is None:
        return []
    geometry, half = _shape(candidate)
    out: List[Neighbour] = []
    for table in exact._copper:
        rows, gaps = table.near(geometry, half, number, number)
        for row, gap in zip(rows, gaps):
            row = int(row)
            if table.net[row] != net or gap >= half - EPS:
                continue
            kind, shape, ends = table.kind[row], table.geoms[row], None
            if kind == "Track":
                points = list(shape.coords)
                ends = ((float(points[0][0]), float(points[0][1])), (float(points[-1][0]), float(points[-1][1])))
            elif kind not in ("Pad", "Via", "Zone"):
                kind = "Pad"                                  # a graphic on copper: never a reason to mend
            out.append((kind, shape, float(table.radius[row]), ends))
    return out


def _fills(router, net: str, candidate: dict) -> List[Neighbour]:
    """The pieces of KiCad's fill of the net's zones that touch a track candidate (a board that came filled: there a
    small piece of fill is copper a connection may end in, pcbx.route.core.Router.cells)."""
    connectivity = router.connectivity
    if connectivity is None:
        return []
    bit = connectivity._bit.get(candidate["layer"])
    if not bit:
        return []
    geometry, half = _shape(candidate)
    out: List[Neighbour] = []
    for key in connectivity._ordered(connectivity._by_net.get(net, ())):
        node = connectivity._nodes[key]
        if node.zone and node.mask & bit and shapely.dwithin(node.geom, geometry, half):
            out.append(("Zone", node.geom, 0.0, None))
    return out


def _counted_last(router, net: str, pieces: Sequence[dict], with_fill: bool) -> Tuple[dict, List[Neighbour]]:
    """(KiCad's count for the last candidate - a track -, the board's copper around it)."""
    piece = pieces[-1]
    around = _around(router, net, piece)
    if with_fill:
        around = around + _fills(router, net, piece)
    said = count(tuple(piece["start"]), tuple(piece["end"]), piece["width"] / 2.0,
                 around + _beside(router, pieces, len(pieces) - 1))
    return said, around


def _mend_last(router, net: str, pieces: List[dict], on_a_point: bool) -> Optional[List[dict]]:
    """The candidates with their LAST piece mended (see the module text), or None: nothing to mend, or no mend that
    KiCad would count at both ends. `on_a_point`: the run has to END ON the far end's point - no piece is left out."""
    changed = False
    for _step in range(STEPS):
        if len(pieces) < 2 or pieces[-1]["kind"] != "track":
            break
        piece = pieces[-1]
        start, end, half = tuple(piece["start"]), tuple(piece["end"]), piece["width"] / 2.0
        said, around = _counted_last(router, net, pieces, with_fill=False)
        if said["end"] or not said["start"]:
            break                                             # counted at its far end; or nothing brings it: not this case
        said, around = _counted_last(router, net, pieces, with_fill=True)      # asked only here: the fill of a whole net is walked
        if said["end"]:
            break
        far, near = Point(end), Point(start)
        # the board's copper that STANDS at the far end: what the end piece joins the run to
        held = [entry for entry in around
                if shapely.distance(far, entry[1]) < entry[2] + half - EPS and _stands(far, end, start, entry[1], entry[3])]
        if not held:
            break                                             # the far end is in the air (the exit of an area): KiCad is right
        before = pieces[-2]
        if before["kind"] == "track":
            follows = before["layer"] == piece["layer"] and _same(tuple(before["end"]), start)
        else:
            follows = _on_layer(router, before, piece["layer"]) and _same(tuple(before["at"]), start)
        if (follows and not on_a_point and all(shapely.distance(near, entry[1]) <= entry[2] - NM for entry in held)
                and any(shapely.distance(far, entry[1]) <= entry[2] - NM for entry in held)):
            pieces, changed = list(pieces[:-1]), True          # NOT LAID: the piece before it ends the run, in the same copper
            continue
        if (follows and before["kind"] == "track" and abs(before["width"] - piece["width"]) < 1e-9
                and not _same(tuple(before["start"]), end)):
            drawn = dict(before)
            drawn["end"] = piece["end"]
            pieces, changed = list(pieces[:-2]) + [drawn], True                # DRAWN IN: one piece to the far end
            continue
        return None
    if not changed:
        return None
    if pieces[-1]["kind"] == "track" and len(pieces) > 1:      # what stands at the end now is counted at both ends, or nothing is mended
        said, _around_it = _counted_last(router, net, pieces, with_fill=True)
        if not (said["start"] and said["end"]):
            return None
    return pieces


def mended(router, net: str, candidates: Sequence[dict], on_a_point: Tuple[bool, bool] = (False, False)) -> Optional[List[dict]]:
    """The candidates of one connection, in the order of the path, with an end piece that KiCad would count as
    dangling not laid or drawn into the piece before it (see the module text) - or None: there is nothing to mend
    (the common case: nothing is asked, not even the switch), or the switch is off.
    `on_a_point` (the path's start, its end): that end of the connection is ONE point the run has to end ON - the
    exit of an area, which is reached by a track that ends on it (pcbx.route.confined): there a piece is drawn in,
    never left out."""
    if len(candidates) < 2:
        return None
    pieces = list(candidates)
    changed = False
    after = _mend_last(router, net, pieces, on_a_point[1])                 # where the path arrives
    if after is not None:
        pieces, changed = after, True
    after = _mend_last(router, net, _turned(pieces), on_a_point[0])        # where it starts: the same, the other way round
    if after is not None:
        pieces, changed = _turned(after), True
    if not changed or not improve.on(SWITCH):
        return None
    return pieces
