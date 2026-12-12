"""
pcbx.nudge - the smallest move that opens a path (F5-1, task A-501; the method: knowledge/research/
placement_and_adjustment.md section 3, decision D-016; swarm/INTERFACES.md A.6).

    from pcbx import nudge

    answer = nudge.widen(model, between=["part:C12", "net:/SCK"], needed_mm=0.45, layer="F.Cu", at=(101.2, 57.9),
                         room_mm=0.24)
    answer["ok"]                 True: the cut now holds what the path needs
    answer["moves"]              [{"what": "part", "id": "C12", "how": "moved" | "turned", "from": [x, y, rot, side],
                                   "to": [x, y, rot, side], "mm": 0.25, "why": "..."}]
    answer["refused"]            [{"what", "id", "why"}]: what bounds the cut and was not moved - each with its reason
    answer["relaid"]             nets whose copper ends on a pad that moved: the caller lays them again
    answer["needed_mm"], ["room_before_mm"], ["deficit_mm"], ["gained_mm"], ["room_after_mm"], ["said"]

THE CUT. An open connection has a narrowest place - the throat - between two features: pads of a part, copper of
another net, the board edge, a hole. There the free width `room_mm` is below what the connection needs, `needed_mm`
= its track + two clearances. The DEFICIT is the difference: by that much, and no more, something has to give way
(Maley's separation: between two features at least the width of what passes). The router names the cut (B.6: `at`,
`layer`, `needed_mm`, `room_mm`, `hemmed_by` - `widen(model, between=hemmed_by[:2], ...)` is the call); so do the
fan-out (`unserved.first_failed`), the power regions (`uncovered.cut`) and the length tuner (`room_request`).

THE DEFICIT IS MEASURED ON THE COPPER where it can be (`clearance_mm` given: the clearance of the net that has to
pass). The router reads its room on a raster of 0.05 mm - up to 0.03 mm short, and at a corner of the outline now
here, now there (the CHECKER's scenes of 2026-12-07: the fixture's capacitor moved by 0.04 mm) - and a deficit read
short costs a whole grid step of the move. So between a part and what stands beside it - copper of another net,
the board's edge - the gap that IS there is the exact distance of the two shapes at the cut, and the gap the path
NEEDS is its track, its clearance to the part and the other side's own clearance (to copper the same; to the
board's edge the edge clearance): the deficit is their difference, and `room_before_mm` says it in the router's own
measure (`needed_mm` less the deficit). `gap_mm` in the answer holds the two numbers. Without `clearance_mm`, and
for a side that has no shape here, the room is the caller's (`room_mm`) as before.

PATH FIRST, SPACE SECOND (the owner's recipe, knowledge/recovery.yaml). What this call moves is a PART: a two-pad
part that bounds the cut and may move at all -

    turned    by a half turn in place, where that alone opens the cut (recipe `rotate_passive_180`: about its own
              centre - offered only where the two pads then stand on each other's old places, so that the part
              itself does not move)
    moved     by the SHORTEST move on the placer's fine grid that opens the cut by the deficit and leads to a place
              the part may take (recipe `move_passive`): a whole number of grid steps along X and along Y - a part
              that stood on the grid stands on it afterwards -, never farther than `nudge.passive_max`, never back
              towards the other feature. Every such move is looked at and its gain is measured; of two moves of one
              length the one that leads more nearly straight away from the feature is taken

cheapest first by the costs of knowledge/recovery.yaml, then the shorter move. Copper of another net is not moved
here: it is laid again by the router (recipe `reroute_hemming_net`) - such a feature is named in `refused` with that
word, so that the caller's ladder takes its next step.

WHAT GIVES WAY AND WHAT NEVER DOES. A move is taken only where the placement model calls the new place legal
(pcbx.place.legal: courtyards, clearances, holes, keep-outs, the board edge, the part's AREA - `model.keep_in` -
with the placer's margin). A part that keeps its place is never moved: locked, a connector, a mounting hole, a part
on the edge or one that carries the outline (`model.parts[key].fixed`, with its reasons) - nor a part whose footprint
draws on Edge.Cuts at all (a cut-out of its own: the placer may carry it along, a nudge moves no edge). With a
placement `plan` (pcbx.place.candidates.Plan) no rule distance gives way either: the part does not end farther over a
limit than it stood, breaks no hard rule of the placement, and no part of its block that is measured against it does.

The model is changed only with `apply=True` (the default) and only by `Model.move`: the caller's `model.mark()` /
`model.take_back(mark)` takes a nudge back like every other move. The same call gives the same move: no random
number, no clock.

Behind the switch V2-NUDGE (pcbx.improve). Values: pcbx.nudge.values (the registry).
"""
from __future__ import annotations

import math
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np
import shapely
from shapely import affinity
from shapely.geometry import LineString, Point
from shapely.ops import nearest_points, unary_union

from .. import improve, knowledge, params
from ..place import score as score_module
from . import values as _values  # noqa: F401  (the declarations of the nudge's values happen at import)

SWITCH = "V2-NUDGE"
PASSIVE_PADS = 2                  # "a passive": a part of two pads (the owner's recipe speaks of two-pad parts)
SAME_PLACE_MM = 0.0005            # two places KiCad would save as one (it keeps nanometres; the judge's own tolerance)
EPS = 1e-9
RECIPE_OF = {"turned": "rotate_passive_180", "moved": "move_passive"}
NOT_MOVED_HERE = {
    "net": "copper of a net is not moved by the nudge: the router lays it again away from the cut (recovery step "
           "reroute_hemming_net)",
    "track": "a track is not moved by this call: the router lays its net again (recovery step reroute_hemming_net)",
    "via": "a via is not shifted by this call (recovery step shift_neighbour_vias is the router's)",
    "edge": "the board edge does not move",
    "hole": "a hole does not move",
    "keepout": "a keep-out does not move",
    "region": "a supply region is not reshaped by the nudge (recovery step reshape_region is the power regions')",
    "area": "the edge of an area does not move here: growing the area is the proof's own step",
    "check": "this is a rule, not a thing that stands in the way",
    "throat": "the throat's own place: where the path has to pass (the other side of the cut was not named)",
}


class NudgeError(ValueError):
    """A call that cannot be used (the message says what): an unknown feature, a need that is no length."""


class _Feature:
    """One side of a cut."""
    __slots__ = ("name", "kind", "key", "shape", "movable", "why")

    def __init__(self, name: str, kind: str, key: Optional[str] = None, shape=None, movable: bool = False, why: str = ""):
        self.name, self.kind, self.key, self.shape, self.movable, self.why = name, kind, key, shape, movable, why


def _part_copper(model, key: str, layer: Optional[str], only_pad: Optional[str] = None):
    """The copper (and the holes) of a part on a layer, where the model has the part now; every layer when none is
    named. None when it has nothing there."""
    solid = []
    for pad in model.parts[key].fp.pads:
        if only_pad is not None and str(pad.number) != only_pad:
            continue
        layers = pad.copper_layers or ()
        if layers and (layer is None or layer in layers):
            solid.append(pad.polygon())
        hole = pad.hole()
        if hole is not None:
            solid.append(hole)
    solid = [shape for shape in solid if shape is not None and not shape.is_empty]
    return unary_union(solid) if solid else None


def _net_copper(model, net: str, layer: Optional[str]):
    board = model.board
    solid = [track.shape for track in board.tracks if track.net == net and (layer is None or track.layer == layer)]
    solid += [via.shape for via in board.vias if via.net == net and (layer is None or layer in via.layers)]
    solid = [shape for shape in solid if shape is not None and not shape.is_empty]
    return unary_union(solid) if solid else None


def _edge_drawings(model, key: str) -> int:
    """How many drawings on Edge.Cuts the part's footprint carries (a cut-out of its own, a piece of the outline):
    they move with the part, so a nudge of the part would move the board's edge."""
    fp = model.parts[key].fp
    return sum(1 for owner in (getattr(model.board, "part_edge_owners", None) or []) if owner is fp)


def _feature(model, name: str, layer: Optional[str]) -> _Feature:
    """A feature as the callers name it: part:<ref>, pad:<ref>.<number>, net:<name>, track:<uuid>, via:<uuid>, edge,
    hole, keepout, region:<net>, area, check:<what> - and `throat`: the place of the cut itself (`at`), for a cut of
    which the router names one side alone (the other is the board's edge clearance, a rule, nothing that has a name)."""
    kind, _, rest = str(name).partition(":")
    if kind in ("part", "pad"):
        key, pad = (rest.rsplit(".", 1) + [None])[:2] if kind == "pad" else (rest, None)
        if key not in model.parts:
            raise NudgeError(f"{name}: the board has no part {key}")
        part = model.parts[key]
        shape = _part_copper(model, key, layer, pad)
        if shape is None:                                 # nothing of it on that layer: its copper on every layer
            shape = _part_copper(model, key, None, pad)
        if part.fixed:
            return _Feature(name, "part", key, shape, False, f"it keeps its place ({', '.join(part.reasons)})")
        if not part.on_board:
            return _Feature(name, "part", key, shape, False, "it has no place on the board")
        drawn = _edge_drawings(model, key)
        if drawn:                                         # a cut-out of its own is no reason for the placement model
            return _Feature(name, "part", key, shape, False,
                            f"it carries {drawn} drawings of the board's edge, which would move with it: the board edge "
                            f"does not move")
        if len(part.fp.pads) != PASSIVE_PADS:
            return _Feature(name, "part", key, shape, False,
                            f"a part of {len(part.fp.pads)} pads is not nudged: moving it is the placer's step "
                            f"(recovery steps move_support_part, move_ic_block)")
        return _Feature(name, "part", key, shape, True)
    if kind == "net":
        return _Feature(name, "net", None, _net_copper(model, rest, layer), False, NOT_MOVED_HERE["net"])
    if kind in ("track", "via"):
        items = model.board.tracks if kind == "track" else model.board.vias
        found = [item.shape for item in items if item.uuid == rest]
        return _Feature(name, kind, None, found[0] if found else None, False, NOT_MOVED_HERE[kind])
    if kind == "edge":
        outline = model.outline
        return _Feature(name, "edge", None, outline.boundary if outline is not None else None, False, NOT_MOVED_HERE["edge"])
    if kind in NOT_MOVED_HERE:
        return _Feature(name, kind, None, None, False, NOT_MOVED_HERE[kind])
    raise NudgeError(f"{name!r} names no feature (part:<ref>, pad:<ref>.<n>, net:<name>, track:<uuid>, via:<uuid>, "
                     f"edge, hole, keepout, region:<net>, area, throat)")


WALL_MM = 100.0                   # half the length of the line that stands for a side nobody named: longer than any part


def _against(other: _Feature, at: Optional[Sequence[float]], shape=None):
    """What a part is measured against: the other feature's shape - or A WALL THROUGH THE THROAT'S OWN PLACE, where
    the feature has no shape this module can read (the side of a cut the router did not name, a hole, a keep-out, a
    region, an area's edge) and for the board's edge whose throat is known: the straight line through `at`, at right
    angles to the shortest way from `at` to the part. Against a mere point a move ALONG the cut would count as a gain
    - the part slides past the point and the cut is as narrow as before (measured on the narrow neck of
    fixtures/a/nudge_narrow: 0.45 mm sideways for nothing); against the wall only a move away from the cut gains."""
    # the board's edge is ONE ring round the whole board: a part in a neck is as near to the other side of it, and
    # against the ring a move away from this cut loses there what it gains here - no move opens anything (found on
    # fixtures/a/nudge_proof when BUILDER-B's router began to name `edge` on a cut, B-305). Where the throat's place
    # is known the wall through it stands for the stretch of the edge that bounds THIS cut; the far side of the neck
    # is the legality check's (the edge clearance of the part's pads)
    here_alone = other.kind == "edge" and at is not None
    if other.shape is not None and not other.shape.is_empty and not here_alone:
        return other.shape
    if at is None:
        return None
    point = Point(float(at[0]), float(at[1]))
    if shape is None or shape.is_empty:
        return point
    try:
        nx, ny = _normal(shape, point)
    except NudgeError:                                     # the throat lies on the part's own centre: the point it is
        return point
    return LineString([(point.x - ny * WALL_MM, point.y + nx * WALL_MM), (point.x + ny * WALL_MM, point.y - nx * WALL_MM)])


COPPER_KINDS = ("part", "pad", "net", "track", "via")     # features whose shape is copper: the net's own clearance holds to them


def _clearance_of(model, feature: _Feature, clearance_mm: float) -> Optional[float]:
    """What a track of the passing net keeps from this side of a cut: its own clearance from copper, the board's
    edge clearance from the edge - None for a side this module cannot measure (a hole, a keep-out, a region, an area's
    edge, the throat's own place)."""
    if feature.kind in COPPER_KINDS:
        return float(clearance_mm)
    if feature.kind == "edge":
        return float(model.edge_clearance)
    return None


def _local(other: _Feature, beside, at: Optional[Sequence[float]], reach: float):
    """The stretch of a feature that makes the narrow place with the shape `beside`: what of it lies within `reach` of
    that shape - of several such stretches (a part in a neck has the edge above it and below it) the one nearest to
    the throat's place `at`, else the nearest to the shape itself. None where the feature has no shape here or stands
    farther off than `reach` everywhere."""
    shape = other.shape
    if shape is None or shape.is_empty or beside is None or beside.is_empty:
        return None
    # round the HULL of the shape: the two pads of a part are one body here - between them nothing passes, and round
    # each pad alone the stretch of an edge 0.85 mm away falls into two pieces (rounded pad corners)
    near = shape.intersection(beside.convex_hull.buffer(reach))
    if near.is_empty:
        return None
    pieces = [piece for piece in getattr(near, "geoms", [near]) if not piece.is_empty]
    if not pieces:
        return None
    aim = Point(float(at[0]), float(at[1])) if at is not None else beside
    return min(pieces, key=lambda piece: (round(float(piece.distance(aim)), 6), round(float(piece.distance(beside)), 6), piece.wkt))


def _measured_gap(model, features: Sequence[_Feature], needed: float, clearance_mm: float,
                  at: Optional[Sequence[float]]) -> Optional[dict]:
    """The cut between a part and what stands beside it, MEASURED ON THE COPPER (see the module text) ->
    {"have": mm between the two shapes at the cut, "needed": mm a track of the passing net needs between them,
     "part": the feature that is the part, "local": the stretch of the other side at the cut (None: it stands farther
     off than the path needs - the cut holds)}; None where it cannot be measured here."""
    part = next((feature for feature in features if feature.kind in ("part", "pad")
                 and feature.shape is not None and not feature.shape.is_empty), None)
    if part is None:
        return None
    other = features[1] if part is features[0] else features[0]
    own = _clearance_of(model, other, clearance_mm)
    track = needed - 2.0 * float(clearance_mm)
    if own is None or track <= EPS or other.shape is None or other.shape.is_empty:
        return None
    gap = track + float(clearance_mm) + own
    local = _local(other, part.shape, at, gap)
    have = float(part.shape.distance(local)) if local is not None else gap
    return {"have": have, "needed": gap, "part": part, "local": local}


def narrow_places(model, needed_mm: float, clearance_mm: float, layer: Optional[str] = None,
                  at: Optional[Sequence[float]] = None, between: Optional[Sequence[Sequence[float]]] = None) -> List[dict]:
    """The places where a two-pad part that may move stands nearer to the BOARD'S EDGE than a path of `needed_mm`
    (its track and two clearances of `clearance_mm`) can pass - measured on the copper. For a connection whose cut the
    router names by the edge alone: on its raster a part 0.04 mm off a grid place is not named, and the cut is read
    at the nearest corner of the outline (the CHECKER's scenes of 2026-12-07). `between`: the two ends of the open
    connection - a place that lies behind either end is no place on its way.
    -> [{"part", "lack_mm", "have_mm", "needed_mm", "at": [x, y]}]: the part nearest to `at` first; of one part's
    places (a part in a neck has the edge on two sides) the one that lacks least, of two that lack the same the one
    whose stretch of the edge lies nearer to `at`; [] where the model has no outline or no such place."""
    outline = model.outline
    track = float(needed_mm) - 2.0 * float(clearance_mm)
    if outline is None or track <= EPS:
        return []
    gap = track + float(clearance_mm) + float(model.edge_clearance)
    edge = outline.boundary
    aim = Point(float(at[0]), float(at[1])) if at is not None else None
    found = []
    for key in sorted(model.parts):
        part = model.parts[key]
        if part.fixed or not part.on_board or part.duplicate or len(part.fp.pads) != PASSIVE_PADS \
                or _edge_drawings(model, key):
            continue
        copper = _part_copper(model, key, layer)
        if copper is None:
            continue
        near = edge.intersection(copper.convex_hull.buffer(gap))       # one stretch per side: the pads are one body
        for piece in [piece for piece in getattr(near, "geoms", [near]) if not piece.is_empty]:
            have = float(copper.distance(piece))
            if gap - have <= EPS:
                continue
            mine, theirs = nearest_points(copper, piece)
            place = ((mine.x + theirs.x) / 2.0, (mine.y + theirs.y) / 2.0)
            if between is not None and len(between) == 2:
                (ax, ay), (bx, by) = (float(between[0][0]), float(between[0][1])), (float(between[1][0]), float(between[1][1]))
                length2 = (bx - ax) ** 2 + (by - ay) ** 2
                along = ((place[0] - ax) * (bx - ax) + (place[1] - ay) * (by - ay)) / length2 if length2 > EPS else 0.5
                if along < 0.0 or along > 1.0:                 # behind one of the two ends: not on the way between them
                    continue
            found.append({"part": key, "lack_mm": round(gap - have, 4), "have_mm": round(have, 4), "needed_mm": round(gap, 4),
                          "at": [round(place[0], 4), round(place[1], 4)],
                          "far": round(float(copper.distance(aim)), 4) if aim is not None else 0.0,
                          "near": round(float(piece.distance(aim)), 4) if aim is not None else 0.0})
    found.sort(key=lambda entry: (entry["far"], entry["lack_mm"], entry["near"], entry["part"], entry["at"]))
    return [{key: entry[key] for key in ("part", "lack_mm", "have_mm", "needed_mm", "at")} for entry in found]


def _normal(shape, against) -> Tuple[float, float]:
    """The unit vector that leads `shape` straight away from `against`: along the shortest line between the two;
    where they touch or overlap, from centre to centre."""
    mine, theirs = nearest_points(shape, against)
    dx, dy = mine.x - theirs.x, mine.y - theirs.y
    if math.hypot(dx, dy) <= EPS:
        centre, other = shape.centroid, against.centroid
        dx, dy = centre.x - other.x, centre.y - other.y
    length = math.hypot(dx, dy)
    if length <= EPS:
        raise NudgeError("the two features lie on each other centre on centre: no direction leads out of the cut")
    return dx / length, dy / length


def _cost_of(recipe: str) -> float:
    """The cost of a recovery step in knowledge/recovery.yaml (the cheapest row that names it)."""
    found = [float(step.get("cost", 0.0)) for steps in (knowledge.load().recovery.get("recipes") or {}).values()
             for step in steps or [] if step.get("do") == recipe]
    if not found:
        raise NudgeError(f"knowledge/recovery.yaml has no step {recipe}")
    return min(found)


def _copper_nets(model, key: str) -> List[str]:
    """The nets whose laid copper ends on a pad of the part: a track end or a via of the pad's own net inside the
    pad, on a layer the pad has copper on. They have to be laid again when the part moves."""
    board = model.board
    hit = set()
    for pad in model.parts[key].fp.pads:
        layers = set(pad.copper_layers or ())
        if not pad.net or not layers or pad.net in hit:
            continue
        points = [(track.start, track.layer) for track in board.tracks if track.net == pad.net]
        points += [(track.end, track.layer) for track in board.tracks if track.net == pad.net]
        points += [((via.x, via.y), layer) for via in board.vias if via.net == pad.net for layer in via.layers]
        points = [(x, y) for (x, y), layer in points if layer in layers]
        if not points:
            continue
        xs, ys = np.array([x for x, _y in points], dtype=float), np.array([y for _x, y in points], dtype=float)
        if bool(shapely.intersects_xy(pad.polygon(), xs, ys).any()):
            hit.add(pad.net)
    return sorted(hit)


def _others_over(plan, key: str) -> Dict[str, float]:
    """The cost over their limits of the placed parts of the part's block (the parts that may be measured against
    it), as they stand: {part: cost} - infinite where a hard rule of the placement is broken."""
    block = plan.block.get(plan.block_of.get(key, ""))
    found: Dict[str, float] = {}
    for other in (block["parts"] if block is not None else []):
        if other == key or other not in plan.model.parts or not plan.is_placed(other):
            continue
        scores = score_module.here(plan, other)
        found[other] = math.inf if bool(scores.reject[0]) else float(scores.over[0])
    return found


def _swaps_on_a_half_turn(fp) -> bool:
    """A half turn 'about its own centre' (the owner's recipe): the part has exactly two pads and, turned by 180
    degrees about its own position, each pad stands on the other's old place - the part stays where it is and only
    its two nets change sides. A two-pad part whose position is not the middle of its pads would MOVE by such a turn:
    that is no half turn in place, and it is not offered."""
    if len(fp.pads) != PASSIVE_PADS:
        return False
    (ax, ay), (bx, by) = fp.pads[0].pos, fp.pads[1].pos
    return math.hypot(2.0 * fp.x - ax - bx, 2.0 * fp.y - ay - by) <= SAME_PLACE_MM


def _candidates(model, feature: _Feature, against, deficit: float, limit: float, step: float, turn: bool,
                layer: Optional[str]) -> List[dict]:
    """The moves of one part that would open the cut by the deficit, cheapest first: [{how, cost, mm, off, pose, gain}]
    - measured on the copper alone; whether a place is legal is asked afterwards.
    A move is a whole number of grid steps along X and along Y, never farther than `limit` and never back towards
    the other feature; EVERY such move is looked at and the gain of each is measured (a round pad, a corner: the gain
    is not the length of the move), so the first one in the list that is legal is the SHORTEST move that opens the
    cut - straight away from the feature where the grid has a place there (`off`: how far it turns off that way)."""
    part = model.parts[feature.key]
    x, y, rot, side = part.pose
    shape = feature.shape
    room = float(shape.distance(against))
    found = []
    if turn and _swaps_on_a_half_turn(part.fp):
        turned = affinity.rotate(shape, 180.0, origin=(x, y))
        gain = float(turned.distance(against)) - room
        if gain >= deficit - EPS:
            found.append({"how": "turned", "cost": _cost_of(RECIPE_OF["turned"]), "mm": 0.0, "off": 0.0,
                          "pose": (x, y, rot + 180.0, side), "gain": gain, "dx": 0.0, "dy": 0.0})
    nx, ny = _normal(shape, against)
    cost = _cost_of(RECIPE_OF["moved"])
    steps = int(math.floor(limit / step + EPS))
    for column in range(-steps, steps + 1):
        for row in range(-steps, steps + 1):
            dx, dy = round(column * step, 4), round(row * step, 4)
            moved = math.hypot(dx, dy)
            # a move gains at most its own length, and one that leads back towards the feature gains nothing
            if moved < deficit - EPS or moved > limit + EPS or dx * nx + dy * ny <= EPS:
                continue
            gain = float(affinity.translate(shape, dx, dy).distance(against)) - room
            if gain >= deficit - EPS:
                off = math.degrees(math.acos(max(-1.0, min(1.0, (dx * nx + dy * ny) / moved))))
                found.append({"how": "moved", "cost": cost, "mm": round(moved, 4), "off": round(off, 3),
                              "pose": (round(x + dx, 4), round(y + dy, 4), rot, side), "gain": gain, "dx": dx, "dy": dy})
    return sorted(found, key=lambda entry: (entry["cost"], entry["mm"], entry["off"], entry["dx"], entry["dy"]))


def widen(model, between: Sequence[str], needed_mm: float, layer: Optional[str] = None, apply: bool = True, *,
          at: Optional[Sequence[float]] = None, room_mm: Optional[float] = None, plan=None,
          context: Optional[params.Context] = None, clearance_mm: Optional[float] = None) -> dict:
    """Open the cut between two features to `needed_mm` by the smallest legal move of a part that bounds it (see the
    module text). `between`: the two features as the callers name them; `layer`: the copper layer the path runs on
    (None: every layer); `at`: the throat's place (needed where a feature has no shape this module reads); `room_mm`:
    the free width the caller measured there (None: copper to copper of the two features, measured here);
    `clearance_mm`: the clearance of the net that has to pass - with it the deficit is MEASURED ON THE COPPER where
    the two sides have shapes (a part and copper, a part and the board's edge), and `room_mm` only stands in where
    they have none; `plan`: the placement plan, so that no rule distance gives way; `context`: the run's
    params.Context. -> the answer dict of the module text. NudgeError for a call that cannot be used."""
    if not improve.on(SWITCH):
        raise NudgeError(f"the nudge is a change of v2 behind the switch {SWITCH}: it is neither kept nor tried "
                         f"(PCBX_TRY={SWITCH})")
    names = [str(name) for name in between]
    if len(names) != 2:
        raise NudgeError(f"a cut lies between TWO features, not {len(names)}")
    try:
        needed = float(needed_mm)
    except (TypeError, ValueError) as error:
        raise NudgeError(f"needed_mm {needed_mm!r} is no length") from error
    if not math.isfinite(needed) or needed <= 0.0:
        raise NudgeError(f"needed_mm {needed_mm!r} is no length above 0")
    context = context if context is not None else params.Context(board=model.board)
    limit = float(params.resolve("nudge.passive_max", context).value)
    step = float(params.resolve("nudge.step", context).value)
    margin = float(params.resolve("nudge.margin", context).value)
    turn_allowed = bool(params.resolve("nudge.rotate_passive", context).value)
    features = [_feature(model, name, layer) for name in names]
    measured = None
    if all(feature.shape is not None and not feature.shape.is_empty for feature in features):
        measured = float(features[0].shape.distance(features[1].shape))
    room = float(room_mm) if room_mm is not None else measured
    exact = _measured_gap(model, features, needed, clearance_mm, at) if clearance_mm is not None else None
    if exact is not None:                                      # the cut as the copper has it, said in the router's measure
        room = needed - (exact["needed"] - exact["have"])
    answer = {"between": names, "layer": layer, "at": [float(at[0]), float(at[1])] if at is not None else None,
              "needed_mm": round(needed, 4), "room_before_mm": None if room is None else round(room, 4),
              "gap_mm": None if exact is None else {"have": round(exact["have"], 4), "needed": round(exact["needed"], 4)},
              "deficit_mm": None, "ok": False, "applied": False, "gained_mm": 0.0, "room_after_mm": None,
              "moves": [], "refused": [], "relaid": [], "limit_mm": limit, "said": ""}
    if room is None:
        raise NudgeError(f"the room between {names[0]} and {names[1]} is not known: give room_mm (the free width the "
                         f"caller measured), or features this module can measure")
    deficit = needed - room
    answer["deficit_mm"] = round(max(deficit, 0.0), 4)
    if deficit <= EPS:
        answer.update(ok=True, room_after_mm=round(room, 4),
                      said=f"the cut holds {room:.3f} mm, the path needs {needed:.3f} mm: nothing has to move")
        return answer
    if deficit > limit + EPS:
        said = (f"{deficit:.3f} mm are missing, more than a part is nudged ({limit:g} mm): no move is tried")
        for feature in features:
            answer["refused"].append({"what": feature.kind, "id": feature.name, "why": feature.why or said})
        answer["said"] = said
        return answer
    choices = []
    for index, feature in enumerate(features):
        other = features[1 - index]
        if not feature.movable:
            answer["refused"].append({"what": feature.kind, "id": feature.name, "why": feature.why})
            continue
        against = None
        if exact is not None and exact["local"] is not None:   # measured on the copper: against the stretch at the cut
            against = exact["local"] if feature is exact["part"] else exact["part"].shape
        if against is None:
            against = _against(other, at, feature.shape)
        if against is None or feature.shape is None:
            answer["refused"].append({"what": feature.kind, "id": feature.name,
                                      "why": f"what it is to move away from ({other.name}) has no shape here and no "
                                             f"place was given (at=)"})
            continue
        two_pads = len(model.parts[feature.key].fp.pads) == PASSIVE_PADS
        found = _candidates(model, feature, against, deficit, limit, step, turn_allowed and two_pads, layer)
        if not found:
            answer["refused"].append({"what": "part", "id": feature.name,
                                      "why": f"no move of up to {limit:g} mm opens the cut by {deficit:.3f} mm"})
        # which of them the placement model calls legal: the moves of one part asked at once (its rotation and side stay)
        moved = [entry for entry in found if entry["how"] == "moved"]
        if moved:
            answers = model.legal_many(feature.key, [entry["pose"][0] for entry in moved], [entry["pose"][1] for entry in moved],
                                       margin=margin).ok
            for entry, legal in zip(moved, answers):
                entry["legal"] = bool(legal)
        choices.extend(dict(entry, feature=feature) for entry in found)
    choices.sort(key=lambda entry: (entry["cost"], entry["mm"], entry["off"], entry["feature"].key, entry["dx"], entry["dy"]))
    before_over: Dict[str, Tuple[float, bool, Dict[str, float]]] = {}
    taken, why_not = None, {}
    for entry in choices:
        key = entry["feature"].key
        x, y, rot, side = entry["pose"]
        if not entry.get("legal", True):
            if key not in why_not:                       # said once, of the shortest move that would open the cut
                why_not[key] = (f"the nearest place that opens the cut is not legal - "
                                f"{model.legal(key, x, y, rot, side, margin=margin).text(2)}")
            continue
        if entry["how"] == "turned":
            verdict = model.legal(key, x, y, rot, side, margin=margin)
            if not verdict.ok:
                why_not.setdefault(key, f"a half turn in place is not legal - {verdict.text(2)}")
                continue
        if plan is not None:
            if key not in before_over:
                here = score_module.here(plan, key)
                before_over[key] = (float(here.over[0]), bool(here.reject[0]), _others_over(plan, key))
            over, rejected, others = before_over[key]
            there = score_module.places(plan, key, [x], [y], rot=rot, side=side)
            if bool(there.reject[0]) and not rejected:
                why_not.setdefault(key, "the place that opens the cut breaks a hard rule of the placement")
                continue
            if float(there.over[0]) > over + EPS:
                why_not.setdefault(key, f"the place that opens the cut puts it farther over a rule distance "
                                        f"({float(there.over[0]):.3f} against {over:.3f})")
                continue
            mark = model.mark()
            model.move(key, x, y, rot, side, check=False)
            after = _others_over(plan, key)
            model.take_back(mark)
            worse = sorted(other for other, value in after.items() if value > others.get(other, 0.0) + EPS)
            if worse:
                why_not.setdefault(key, f"the place that opens the cut puts {', '.join(worse[:4])} over a rule distance")
                continue
        taken = entry
        break
    if taken is None:
        for key, why in sorted(why_not.items()):
            answer["refused"].append({"what": "part", "id": f"part:{key}", "why": why})
        answer["said"] = (f"{deficit:.3f} mm are missing between {names[0]} and {names[1]}; no part that bounds the cut "
                          f"can give them: " + "; ".join(f"{entry['id']} - {entry['why']}" for entry in answer["refused"]))
        return answer
    feature = taken["feature"]
    key = feature.key
    origin = model.parts[key].pose
    x, y, rot, side = taken["pose"]
    relaid = _copper_nets(model, key)
    other = next((name for name in names if name != feature.name), names[1 - names.index(feature.name)])
    why = (f"{deficit:.3f} mm were missing for a path of {needed:.3f} mm between {feature.name} and {other}"
           + (f" on {layer}" if layer else "") + f": {key} is {taken['how']}"
           + (f" by {taken['mm']:.3f} mm ({taken['dx']:+g} mm along X, {taken['dy']:+g} mm along Y)" if taken["how"] == "moved"
              else " by a half turn in place"))
    if apply:
        model.move(key, x, y, rot, side, margin=margin)
        placed = model.parts[key].pose
    else:
        placed = (x, y, float(model.shape(key, rot, side).rot), side)
    answer["moves"].append({"what": "part", "id": key, "how": taken["how"],
                            "from": [round(float(origin[0]), 4), round(float(origin[1]), 4), float(origin[2]), origin[3]],
                            "to": [round(float(placed[0]), 4), round(float(placed[1]), 4), float(placed[2]), placed[3]],
                            "mm": taken["mm"], "why": why})
    answer.update(ok=True, applied=bool(apply), gained_mm=round(float(taken["gain"]), 4),
                  room_after_mm=round(room + float(taken["gain"]), 4), relaid=relaid, said=why)
    return answer


def _gives_way(plan, model, key: str, pose: tuple, before_over: Dict[str, tuple]) -> str:
    """Why a place of a part lets a rule distance give way - "" where it lets none (the three questions `widen` asks
    of a place with a placement plan: the part does not break a hard rule of the placement it kept, does not end
    farther over a limit than it stood, and puts no placed part of its block over one). `before_over`: the caller's
    memory of how the part and its block stand now."""
    x, y, rot, side = pose
    if key not in before_over:
        here = score_module.here(plan, key)
        before_over[key] = (float(here.over[0]), bool(here.reject[0]), _others_over(plan, key))
    over, rejected, others = before_over[key]
    there = score_module.places(plan, key, [x], [y], rot=rot, side=side)
    if bool(there.reject[0]) and not rejected:
        return "the place breaks a hard rule of the placement"
    if float(there.over[0]) > over + EPS:
        return f"the place puts it farther over a rule distance ({float(there.over[0]):.3f} against {over:.3f})"
    mark = model.mark()
    model.move(key, x, y, rot, side, check=False)
    after = _others_over(plan, key)
    model.take_back(mark)
    worse = sorted(other for other, value in after.items() if value > others.get(other, 0.0) + EPS)
    if worse:
        return f"the place puts {', '.join(worse[:4])} over a rule distance"
    return ""


def out_of(model, key: str, apply: bool = True, *, plan=None, context: Optional[params.Context] = None) -> dict:
    """THE SHORTEST MOVE OF A TWO-PAD PART TO A PLACE IT MAY STAND ON (task A-115, D-059) - for a part of a GIVEN
    placement that stands where the placement model refuses it: a pad of a foreign net inside a crystal's keep-out
    (pcbx.place.legal, kind `crystal`: no track may be laid to it there, HR-SI-06). No cut is measured here - there
    is none: the pad is closed by a rule, not by room.

    The moves are `widen`'s own (the owner's recipes): a HALF TURN in place first, where the part's two pads then
    stand on each other's old places and that alone makes the place legal (the foreign pad leaves the keep-out, the
    ground pad enters it); else the SHORTEST move by whole steps of the placer's fine grid along X and Y, never
    farther than `nudge.passive_max` - of two moves of one length the one with the smaller step along X, then along
    Y, in that fixed order. A move is taken only to a place the placement model calls legal with the nudge's margin
    (every kind: courtyards, clearances, keep-outs, the board edge, the part's AREA, every crystal's keep-out); with a
    placement `plan` no rule distance gives way. A part that keeps its place is not moved, nor a part of more than
    two pads (`refused` says why). Where nothing is taken `refused` names the cause that occurred, never another: `no
    place within <limit> mm is legal for it` (with the model's reason against the half turn where that was asked), or
    `every legal place ... lets a rule distance give way` with the reason of the first place asked - only where a
    legal place WAS refused so.
    -> {"part", "ok": it stands on a legal place now (or did before), "applied", "was": why its place was refused
        ("" where it was legal), "moves": [as `widen`'s], "refused": [{"what", "id", "why"}], "relaid": the nets whose
        copper ends on its pads - the caller lays them again, "limit_mm", "said"}. NudgeError for a call that cannot
        be used. The model is changed only with `apply=True`, and only by `Model.move`."""
    if not improve.on(SWITCH):
        raise NudgeError(f"the nudge is a change of v2 behind the switch {SWITCH}: it is neither kept nor tried "
                         f"(PCBX_TRY={SWITCH})")
    if key not in model.parts:
        raise NudgeError(f"{key!r} is no part of this board")
    context = context if context is not None else params.Context(board=model.board)
    limit = float(params.resolve("nudge.passive_max", context).value)
    step = float(params.resolve("nudge.step", context).value)
    margin = float(params.resolve("nudge.margin", context).value)
    turn_allowed = bool(params.resolve("nudge.rotate_passive", context).value)
    part = model.parts[key]
    x, y, rot, side = part.pose
    stood = model.legal(key)
    answer = {"part": key, "ok": bool(stood.ok), "applied": False, "was": "" if stood.ok else stood.text(3), "moves": [],
              "refused": [], "relaid": [], "limit_mm": limit, "said": ""}
    if stood.ok:
        answer["said"] = f"{key} stands on a legal place: nothing has to move"
        return answer
    feature = _feature(model, f"part:{key}", None)
    two_pads = len(part.fp.pads) == PASSIVE_PADS
    if not feature.movable or not two_pads:
        why = feature.why if not feature.movable else (f"a part of {len(part.fp.pads)} pads is not nudged: moving it is the "
                                                       f"placer's step (recovery steps move_support_part, move_ic_block)")
        answer["refused"].append({"what": "part", "id": f"part:{key}", "why": why})
        answer["said"] = f"{key} stands where it may not ({answer['was']}) and is not moved: {why}"
        return answer
    choices = []                                               # the places the placement model calls LEGAL - no other
    turn_refused, turn_not_asked = "", ""                      # why the half turn in place is none of them (both "": it is one)
    if not turn_allowed:
        turn_not_asked = "nudge.rotate_passive is off"
    elif not _swaps_on_a_half_turn(part.fp):
        turn_not_asked = "its two pads would not stand on each other's places"
    else:
        turned = model.legal(key, x, y, rot + 180.0, side, margin=margin)
        if turned.ok:
            choices.append({"how": "turned", "cost": _cost_of(RECIPE_OF["turned"]), "mm": 0.0, "dx": 0.0, "dy": 0.0,
                            "pose": (x, y, rot + 180.0, side)})
        else:                                                  # the model's own reason: the refusal tells it
            turn_refused = turned.text(3) or "the placement model refuses it"
    cost = _cost_of(RECIPE_OF["moved"])
    steps = int(math.floor(limit / step + EPS))
    moved = []
    for column in range(-steps, steps + 1):
        for row in range(-steps, steps + 1):
            dx, dy = round(column * step, 4), round(row * step, 4)
            far = math.hypot(dx, dy)
            if far <= EPS or far > limit + EPS:
                continue
            moved.append({"how": "moved", "cost": cost, "mm": round(far, 4), "dx": dx, "dy": dy,
                          "pose": (round(x + dx, 4), round(y + dy, 4), rot, side)})
    if moved:                                                  # which of them the placement model calls legal, asked at once
        legal = model.legal_many(key, [entry["pose"][0] for entry in moved], [entry["pose"][1] for entry in moved],
                                 margin=margin).ok
        choices += [entry for entry, fine in zip(moved, legal) if bool(fine)]
    choices.sort(key=lambda entry: (entry["cost"], entry["mm"], abs(entry["dx"]), abs(entry["dy"]), entry["dx"], entry["dy"]))
    before_over: Dict[str, tuple] = {}
    taken, gave_way = None, []                                 # the legal places a rule distance refused, in the order asked
    for entry in choices:
        if plan is not None:
            gives = _gives_way(plan, model, key, entry["pose"], before_over)
            if gives:
                gave_way.append((entry, gives))
                continue
        taken = entry
        break
    if taken is None:
        # TWO CAUSES, NEVER MIXED (the CHECKER's finding on StickHub's D1 and D10, 12-08): no place is legal - or legal
        # places exist and each lets a rule distance give way, said with the reason of the first one asked. A reason
        # is never left empty, and why the half turn was no choice is told with either
        if gave_way:
            first, reason = gave_way[0]
            where = "the half turn in place" if first["how"] == "turned" else f"{first['mm']:.3f} mm away"
            why = (f"every legal place within {limit:g} mm lets a rule distance give way ({len(gave_way)} asked) - the "
                   f"first, {where}: {reason}")
            if turn_refused:
                why += f"; the half turn in place is not legal ({turn_refused})"
        else:
            why = f"no place within {limit:g} mm is legal for it"
            if turn_refused:
                why += f", and the half turn in place is not legal either ({turn_refused})"
        if turn_not_asked:
            why += f" (a half turn in place is not asked: {turn_not_asked})"
        answer["refused"].append({"what": "part", "id": f"part:{key}", "why": why})
        answer["said"] = f"{key} stands where it may not ({answer['was']}): {why}"
        return answer
    px, py, prot, pside = taken["pose"]
    relaid = _copper_nets(model, key)
    why = (f"{key} stood where it may not ({answer['was']}): it is {taken['how']}"
           + (f" by {taken['mm']:.3f} mm ({taken['dx']:+g} mm along X, {taken['dy']:+g} mm along Y)" if taken["how"] == "moved"
              else " by a half turn in place"))
    if apply:
        model.move(key, px, py, prot, pside, margin=margin)
        placed = model.parts[key].pose
    else:
        placed = (px, py, float(model.shape(key, prot, pside).rot), pside)
    answer["moves"].append({"what": "part", "id": key, "how": taken["how"],
                            "from": [round(float(x), 4), round(float(y), 4), float(rot), side],
                            "to": [round(float(placed[0]), 4), round(float(placed[1]), 4), float(placed[2]), placed[3]],
                            "mm": taken["mm"], "why": why})
    answer.update(ok=True, applied=bool(apply), relaid=relaid, said=why)
    return answer


__all__ = ["SWITCH", "NudgeError", "narrow_places", "out_of", "widen"]
