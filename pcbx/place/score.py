"""
pcbx.place.score - how good a place is for a part: rules first, then wire length, then room.

    plan = candidates.Plan(project, classes)            # model + classes + blocks + the limits below
    plan.targets("C303")                                 # [Target]: which pads it has to be near, and how near
    s = score.places(plan, "C303", xs, ys, rot=90, side="F")     # Scores for many places of one rotation / side
    s.rules, s.close, s.wire, s.room, s.reject           # arrays, one entry per place
    order = score.order(scores)                          # best first

The objective is the owner's (knowledge/preferences.yaml placement.objective_tiers, docs/TASK_BRIEF.md "The tool"
item 4): routability, then rules, then wire length. For one part and many candidate places that is, in this order:

    reject   a place that breaks a hard rule a judge measures on the placement itself:
               a sensitive part nearer than 3.0 mm to noisy copper - switch nodes, inductors of converters, USB
               and video copper (HR-SI-05, check E6); both ways: the sensitive part and the noisy part
               a switching part of a converter under the main controller, on the other side (check E19)
               pad copper on a pad of another part on the same side (same net - another net is illegal anyway;
               ASSUMED: two parts are not soldered onto one pad, KiCad's DRC has no finding for it)
    rules    cost of the rule distances, per mm over the limit and weighted as in preferences.yaml placement.weights:
               decoupling capacitor to its supply pin        1.0 mm   x 20     (check E4, copper to copper)
               bulk / input / output capacitor to its pin    3.0 mm   x 8      (E4)
               crystal leg to the oscillator pin             5.0 mm   x 15     (E5 a; pad centre to pad centre,
                                                                               |dx| + |dy|: room for the track)
               load capacitor to the crystal pad             1.0 mm   x 15     (E5 c)
               switch pin to inductor pad                    3.0 mm   x 15     (E7 a; |dx| + |dy| of pad centres)
               hot loop of a converter, area                          x 4 / mm2   (E7 b)
               commutation loop of a half bridge, area               x 2 / mm2   (E8 a)
               gate-source resistor to the gate pad          3.0 mm   x 15     (E17; weight ASSUMED = switch node)
               gate resistor to the gate pad                 3.0 mm   x 15     (not judged; limit and weight ASSUMED)
               snubber to its FET                            5.0 mm   x 15     (E17; weight ASSUMED)
               sensitive part to noisy copper, preferred     8.0 mm   x 4      (E6; the preferred distance)
    close    sum of those distances themselves, mm: inside the limit nearer is still better
    wire     half-perimeter wire length of the part's nets, weighted by net class (placement.weights.wire_length_per_mm)
    room     courtyard area of the main controller and of the connectors inside the part's courtyard grown by
             1 mm, mm2: the free space the owner keeps round them (preferences.yaml
             placement.weights.free_space_around_mcu_mm, docs/TASK_BRIEF.md "Keep free space around the MCU and
             the connectors"); routability proper is the business of pcbx.congestion and pcbx.escape
    near     |dx| + |dy| from a pad of the part to the nearest pad it connects to on a part of its block, the
             smallest over its signal nets, mm: of places that are equal so far, the one next to a pin the part
             belongs to (the owner places block by block: a block stays together)
    crowd    courtyard area of ALL other parts inside the part's courtyard grown by 1 mm, mm2: the density round
             the place; the last word between places that are equal in everything else

Two places are equal in a tier when they fall into the same bin (rules 0.05, close 0.05 mm, wire 2 % of the best -
placement.tier_tolerance -, room 0.01 mm2, near 0.25 mm, crowd 0.05 mm2); the next tier decides between equals.
Limits of a board file (knowledge/boards/<stem>.yaml `placement`) replace the defaults.

The distances are measured the way the judges measure them (pcbx/checker/checks_place.py, checks_power.py):
copper to copper in the view from above for E4 / E5 c / E17, pad position to pad position for E7 a, the polygon
through the pad positions for the loops (a loop that crosses itself counts both lobes).

Nothing here moves a part or writes a board.
"""
from __future__ import annotations

import itertools
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np
import shapely
from scipy.spatial import cKDTree
from shapely.ops import unary_union
from shapely.strtree import STRtree

from .. import knowledge
from . import metrics
from .legal import _moved

ROOM_GROW_MM = 1.0           # the part's courtyard is grown by this for the "room" term (placement.weights.free_space_around_mcu_mm)
ASSUMED_GATE_WEIGHT = "switch_node_over_limit_per_mm"     # gate parts have no weight of their own in preferences.yaml
LOOP_CHOICES_MAX = 32        # a loop is tried pad by pad up to this many combinations, then group centres are taken
TIERS = ("reject", "rules", "close", "wire", "room", "near", "crowd")
ARRAYS = TIERS + ("over",)   # what a Scores carries per place; `over` is the part of `rules` that is over a limit


@dataclass
class Target:
    """One rule distance of a part: pads of the part that have to be near pads of another part."""
    kind: str                      # decoupling | bulk | crystal_leg | load_cap | switch_node | pulldown | gate | snubber | bridge_node
    pads: List[str]                # pad numbers of the part itself
    other: str                     # the part it has to be near
    other_pads: List[str]          # pad numbers there
    limit_mm: float
    weight: float                  # cost per mm over the limit
    metric: str = "gap"            # 'gap': copper to copper | 'manhattan': |dx| + |dy| of the pad positions
    source: str = ""               # where limit and weight come from
    net: str = ""
    also: List[Tuple[str, List[str]]] = field(default_factory=list)     # (part, pads) that will do as well

    def everything(self) -> List[Tuple[str, List[str]]]:
        return [(self.other, self.other_pads)] + list(self.also)


@dataclass
class Loop:
    """A loop whose area costs: corners are (part, pad numbers); the part being placed is one or two of them."""
    kind: str                      # hot_loop | commutation_loop
    corners: List[Tuple[str, List[str]]]
    weight: float                  # cost per mm2
    source: str = ""
    each_pad: bool = False         # True: a corner with several pads is tried pad by pad and the smallest loop
    #                                counts (E7 b); False: the centre of area of the pads is the corner (E8 a)


@dataclass
class Limits:
    """The numbers of knowledge/preferences.yaml placement (and of the board file) the scoring uses."""
    decoupling_mm: float = 1.0
    bulk_mm: float = 3.0
    switch_node_mm: float = 3.0
    crystal_leg_mm: float = 5.0
    load_cap_mm: float = 1.0
    gate_mm: float = 3.0
    snubber_mm: float = 5.0
    sensitive_min_mm: float = 3.0
    sensitive_preferred_mm: float = 8.0
    weights: Dict[str, float] = field(default_factory=dict)
    wire: Dict[str, float] = field(default_factory=dict)
    tier_tolerance: float = 0.02
    sources: Dict[str, str] = field(default_factory=dict)

    @classmethod
    def load(cls, board_file: Optional[dict] = None) -> "Limits":
        kb = knowledge.load()
        placement = kb.pref["placement"]
        distances, weights = placement["distances_mm"], placement["weights"]
        limits = cls(
            decoupling_mm=float(distances["decoupling_to_pin_max"]), bulk_mm=float(distances["bulk_cap_to_pin_max"]),
            switch_node_mm=float(distances["buck_switch_node_max"]), crystal_leg_mm=float(distances["crystal_leg_max"]),
            load_cap_mm=float(distances["crystal_load_cap_to_crystal_max"]),
            gate_mm=float(kb.hard_param("HR-PWR-03", "pulldown_to_gate_pad_max_mm")),
            snubber_mm=float(kb.hard_param("HR-PWR-03", "snubber_to_fet_max_mm")),
            sensitive_min_mm=float(kb.hard_param("HR-SI-05", "sensitive_to_noisy_min_mm")),
            sensitive_preferred_mm=float(distances["sensitive_to_noisy_preferred"]),
            weights={key: float(value) for key, value in weights.items() if isinstance(value, (int, float))},
            wire={key: float(value) for key, value in weights["wire_length_per_mm"].items()},
            tier_tolerance=float(placement.get("tier_tolerance", 0.02)))
        limits.sources = {"defaults": "knowledge/preferences.yaml placement.distances_mm / weights; "
                                      "knowledge/hard_rules.yaml HR-SI-05, HR-PWR-03"}
        own = (board_file or {}).get("placement") or {}
        for key, name in (("decoupling_to_pin_max_mm", "decoupling_mm"), ("bulk_cap_to_pin_max_mm", "bulk_mm"),
                          ("sensitive_to_noisy_min_mm", "sensitive_preferred_mm")):
            if isinstance(own.get(key), (int, float)):
                # a board may ask for more than the default; the hard minimum of HR-SI-05 stays what it is
                setattr(limits, name, float(own[key]))
                limits.sources[name] = "board file `placement." + key + "`"
        return limits


class Scores:
    """The tiers of many places of one part. All arrays have one entry per place."""

    def __init__(self, count: int):
        self.reject = np.zeros(count, dtype=bool)
        self.rules = np.zeros(count)
        self.close = np.zeros(count)
        self.wire = np.zeros(count)
        self.room = np.zeros(count)
        self.near = np.zeros(count)
        self.crowd = np.zeros(count)
        self.over = np.zeros(count)                   # cost of the distances over their limits alone (no loops, no
        #                                               preferred distance): 0 = the place keeps every limit
        self.detail: Dict[str, np.ndarray] = {}       # per target: the measured distance (mm) or area (mm2)

    def __len__(self) -> int:
        return len(self.rules)

    def tiers(self, index: int) -> dict:
        return {"reject": bool(self.reject[index]), "rules": round(float(self.rules[index]), 3),
                "close": round(float(self.close[index]), 3), "wire": round(float(self.wire[index]), 3),
                "room": round(float(self.room[index]), 3), "near": round(float(self.near[index]), 3),
                "crowd": round(float(self.crowd[index]), 3), "over": round(float(self.over[index]), 3)}

    def measured(self, index: int) -> Dict[str, float]:
        """Every distance / area that went into the tiers of one place: {'decoupling:U1:0': 0.42, ...}."""
        return {key: round(float(values[index]), 3) for key, values in self.detail.items()
                if not np.isnan(values[index])}

    @staticmethod
    def joined(parts: Sequence["Scores"]) -> "Scores":
        out = Scores(sum(len(part) for part in parts))
        for name in ARRAYS:
            setattr(out, name, np.concatenate([getattr(part, name) for part in parts]) if parts else np.zeros(0))
        keys = sorted({key for part in parts for key in part.detail})
        for key in keys:
            out.detail[key] = np.concatenate([part.detail.get(key, np.full(len(part), np.nan)) for part in parts])
        return out


def bins(scores: Scores, tolerance: float = 0.02, least_wire: Optional[float] = None) -> np.ndarray:
    """(n, 7) integer keys: reject, rules, close, wire, room, near, crowd - equal keys = equal in that tier."""
    if least_wire is None:
        usable = ~scores.reject
        least_wire = float(scores.wire[usable].min()) if usable.any() else 0.0
    wire_bin = max(tolerance * least_wire, 0.05)
    return np.column_stack([scores.reject.astype(np.int64),
                            np.round(scores.rules / 0.05).astype(np.int64),
                            np.round(scores.close / 0.05).astype(np.int64),
                            np.round(scores.wire / wire_bin).astype(np.int64),
                            np.round(scores.room / 0.01).astype(np.int64),
                            np.round(scores.near / 0.25).astype(np.int64),
                            np.round(scores.crowd / 0.05).astype(np.int64)])


def order(scores: Scores, tolerance: float = 0.02) -> np.ndarray:
    """Indexes of the places, best first (a stable sort: equal places keep the order they came in)."""
    keys = bins(scores, tolerance)
    return np.lexsort((np.arange(len(scores)),) + tuple(keys[:, column] for column in range(keys.shape[1] - 1, -1, -1)))


# ============================================================================================= what a part is scored against
def pads_there(plan, alternatives: Sequence[Tuple[str, Sequence[str]]]):
    """(copper, positions) of the named pads of the parts that have a place: a list of polygons and an (n, 2)
    array; (None, None) when none of them is placed."""
    shapes, points = [], []
    for other, numbers in alternatives:
        part = plan.model.parts.get(other)
        if part is None or not plan.is_placed(other):
            continue
        wanted = {str(number) for number in numbers}
        for pad in part.fp.pads:
            if pad.number in wanted and pad.copper_layers:
                polygon = pad.polygon()
                if not polygon.is_empty:
                    shapes.append(polygon)
                    points.append(pad.pos)
    if not shapes:
        return None, None
    return shapes, np.array(points, dtype=float)


class Nearest:
    """The distance from many copies of a shape to a fixed set of shapes (the nearest of them counts): exact
    distances only for the pairs whose boxes say they can be the nearest (CASE-014: prefilter first)."""

    def __init__(self, shapes):
        pieces = []
        for shape in shapes:
            pieces.extend(shape.geoms if hasattr(shape, "geoms") else [shape])
        pieces = [piece for piece in pieces if not piece.is_empty]
        self.pieces = np.empty(len(pieces), dtype=object)
        self.pieces[:] = pieces
        self.bounds = shapely.bounds(self.pieces) if len(pieces) else np.zeros((0, 4))

    def distance(self, moved) -> np.ndarray:
        if len(self.pieces) == 1:
            return shapely.distance(moved, self.pieces[0])
        own, there = shapely.bounds(moved), self.bounds
        dx = np.maximum(np.maximum(own[:, None, 0] - there[None, :, 2], there[None, :, 0] - own[:, None, 2]), 0.0)
        dy = np.maximum(np.maximum(own[:, None, 1] - there[None, :, 3], there[None, :, 1] - own[:, None, 3]), 0.0)
        boxes = np.hypot(dx, dy)                               # a lower bound of every distance
        first = np.argmin(boxes, axis=1)
        best = shapely.distance(moved, self.pieces[first])
        rows, columns = np.nonzero(boxes < best[:, None])
        other = columns != first[rows]
        rows, columns = rows[other], columns[other]
        if rows.size:
            np.minimum.at(best, rows, shapely.distance(moved[rows], self.pieces[columns]))
        return best


def _own(shape, numbers: Sequence[str]):
    """(copper, positions) of the named pads of the part itself, the part at (0, 0)."""
    wanted = {str(number) for number in numbers}
    pads = [pad for pad in shape.pads if pad.number in wanted and pad.poly is not None]
    if not pads:
        return None, None
    polygons = [pad.poly for pad in pads]
    return (unary_union(polygons) if len(polygons) > 1 else polygons[0]), np.array([pad.pos for pad in pads], dtype=float)


class Job:
    """What the scoring of one part needs from the rest of the board, worked out once for all its poses."""

    def __init__(self, plan, ref: str):
        self.ref = ref
        self.targets = []                 # (Target, Nearest of the other pads, their positions)
        for target in plan.targets(ref):
            shapes, points = pads_there(plan, target.everything())
            if shapes is not None:
                self.targets.append((target, Nearest(shapes), points))
        self.loops = []                   # (Loop, [("own", pad numbers) | ("there", positions)])
        for loop in plan.loops(ref):
            corners = []
            for corner_ref, numbers in loop.corners:
                if corner_ref == ref:
                    corners.append(("own", list(numbers)))
                    continue
                shapes, points = pads_there(plan, [(corner_ref, numbers)])
                if shapes is None:
                    corners = None
                    break
                if not loop.each_pad:
                    centre = unary_union(shapes).centroid
                    points = np.array([[centre.x, centre.y]])
                corners.append(("there", points))
            if corners:
                self.loops.append((loop, corners))
        # [(own pad numbers | None, Nearest of the copper to stay away from, label)]
        self.apart = [(numbers, Nearest([copper]), label) for numbers, copper, label in plan.keep_apart(ref)]
        self.under = plan.under_controller(ref)       # None | what check E19 needs
        self.placed = plan.placed()
        self.others = metrics.net_points(plan.model, self.placed, skip=(ref,))
        self.links = []                   # (pad numbers of the part, positions of the pads of that net it is to be near)
        for net, (numbers, others) in plan.links(ref).items():
            points = [pad.pos for other in others for pad in plan.model.parts[other].fp.pads if pad.net == net]
            if points:
                self.links.append((numbers, cKDTree(np.array(points, dtype=float))))


# ============================================================================================= the tiers of places
def _manhattan(xs, ys, offsets, points) -> np.ndarray:
    best = np.full(xs.size, np.inf)
    for own_x, own_y in offsets:
        for there_x, there_y in points:
            best = np.minimum(best, np.abs(xs + own_x - there_x) + np.abs(ys + own_y - there_y))
    return best


def _triangle(ax, ay, bx, by, cx, cy) -> np.ndarray:
    return 0.5 * np.abs((bx - ax) * (cy - ay) - (cx - ax) * (by - ay))


def polygon_area(px: np.ndarray, py: np.ndarray) -> np.ndarray:
    """Area of the closed path through the points in their order, one polygon per row. A path that crosses itself
    counts every lobe, as the judges' loop_area does (shapely.make_valid of the polygon): four corners are worked
    out directly, longer paths go through shapely."""
    area = 0.5 * np.abs(np.sum(px * np.roll(py, -1, axis=1) - np.roll(px, -1, axis=1) * py, axis=1))
    if px.shape[1] < 4:
        return area
    if px.shape[1] > 4:
        try:
            polygons = shapely.polygons(shapely.linearrings(np.stack([px, py], axis=2)))
        except shapely.errors.GEOSException:
            return area
        invalid = ~shapely.is_valid(polygons)
        if invalid.any():
            area = area.copy()
            area[invalid] = shapely.area(shapely.make_valid(polygons[invalid]))
        return area
    for a, b, c, d in ((0, 1, 2, 3), (1, 2, 3, 0)):                 # edge a-b against the opposite edge c-d
        rx, ry = px[:, b] - px[:, a], py[:, b] - py[:, a]
        sx, sy = px[:, d] - px[:, c], py[:, d] - py[:, c]
        qx, qy = px[:, c] - px[:, a], py[:, c] - py[:, a]
        denominator = rx * sy - ry * sx
        with np.errstate(divide="ignore", invalid="ignore"):
            t = (qx * sy - qy * sx) / denominator
            u = (qx * ry - qy * rx) / denominator
        crossing = (np.abs(denominator) > 1e-12) & (t > 1e-9) & (t < 1 - 1e-9) & (u > 1e-9) & (u < 1 - 1e-9)
        if crossing.any():
            t = np.where(crossing, t, 0.0)
            cross_x, cross_y = px[:, a] + t * rx, py[:, a] + t * ry
            lobes = _triangle(cross_x, cross_y, px[:, b], py[:, b], px[:, c], py[:, c]) + \
                _triangle(cross_x, cross_y, px[:, d], py[:, d], px[:, a], py[:, a])
            area = np.where(crossing, lobes, area)
    return area


def _loop_area(shape, loop: Loop, corners, xs, ys) -> Optional[np.ndarray]:
    """Area of the loop for each candidate place of the part (its own corners move with it)."""
    choices = []
    for kind, value in corners:
        if kind == "own":
            geometry, offsets = _own(shape, value)
            if geometry is None:
                return None
            if not loop.each_pad:
                centre = geometry.centroid
                offsets = np.array([[centre.x, centre.y]])
            choices.append([("own", tuple(point)) for point in offsets])
        else:
            choices.append([("there", tuple(point)) for point in value])
    combinations = 1
    for entry in choices:
        combinations *= len(entry)
    if combinations > LOOP_CHOICES_MAX:
        choices = [[(entry[0][0], tuple(np.mean([point for _kind, point in entry], axis=0)))] for entry in choices]
    best = None
    for combination in itertools.product(*choices):
        px = np.column_stack([xs + point[0] if kind == "own" else np.full(xs.size, point[0]) for kind, point in combination])
        py = np.column_stack([ys + point[1] if kind == "own" else np.full(ys.size, point[1]) for kind, point in combination])
        area = polygon_area(px, py)
        best = area if best is None else np.minimum(best, area)
    return best


def _under(under: dict, shape, xs, ys) -> np.ndarray:
    """Places check E19 refuses: a switching part of a converter inside the box of the controller's pads on the
    other side of the board (the part's own position counts, as in the check)."""
    if under["mode"] == "part":
        if shape.side == under["side"]:
            return np.zeros(xs.size, dtype=bool)
        x0, y0, x1, y1 = under["box"]
        return (xs >= x0) & (xs <= x1) & (ys >= y0) & (ys <= y1)
    positions = np.array([pad.pos for pad in shape.pads], dtype=float)
    if not len(positions):
        return np.zeros(xs.size, dtype=bool)
    x0, y0 = positions[:, 0].min(), positions[:, 1].min()
    x1, y1 = positions[:, 0].max(), positions[:, 1].max()
    out = np.zeros(xs.size, dtype=bool)
    for there_x, there_y, side in under["parts"]:
        if side != shape.side:
            out |= (there_x >= xs + x0) & (there_x <= xs + x1) & (there_y >= ys + y0) & (there_y <= ys + y1)
    return out


def places(plan, ref: str, xs, ys, rot: Optional[float] = None, side: Optional[str] = None,
           with_room: bool = True, job: Optional[Job] = None) -> Scores:
    """The tiers of many places of one part at one rotation and side (None keeps what the part has).
    `job`: Job(plan, ref) when the caller scores several rotations of the part - it is the same for all."""
    xs = np.asarray(xs, dtype=float).reshape(-1)
    ys = np.asarray(ys, dtype=float).reshape(-1)
    model, limits = plan.model, plan.limits
    shape = model.shape(ref, rot, side)
    scores = Scores(xs.size)
    if not xs.size:
        return scores
    job = job if job is not None else Job(plan, ref)
    for index, (target, there, points) in enumerate(job.targets):
        own, offsets = _own(shape, target.pads)
        if own is None:
            continue
        if target.metric == "manhattan":
            distance = _manhattan(xs, ys, offsets, points)
        else:
            distance = there.distance(_moved(own, xs, ys))
        scores.detail[f"{target.kind}:{target.other}:{index}"] = distance
        scores.over += target.weight * np.maximum(distance - target.limit_mm, 0.0)
        scores.close += distance
    scores.rules += scores.over
    for index, (loop, corners) in enumerate(job.loops):
        area = _loop_area(shape, loop, corners, xs, ys)
        if area is None:
            continue
        scores.detail[f"{loop.kind}:{index}"] = area
        scores.rules += loop.weight * area
    # sensitive parts and noisy copper keep apart (HR-SI-05: 3.0 mm; preferred 8.0 mm)
    nearest = None
    for numbers, against, _label in job.apart:
        own = shape.copper if numbers is None else _own(shape, numbers)[0]
        if own is None:
            continue
        distance = against.distance(_moved(own, xs, ys))
        nearest = distance if nearest is None else np.minimum(nearest, distance)
    if nearest is not None:
        scores.detail["sensitive_noisy"] = nearest
        scores.reject |= nearest < limits.sensitive_min_mm - 1e-6
        scores.rules += limits.weights.get("sensitive_under_preferred_per_mm", 4.0) * \
            np.maximum(limits.sensitive_preferred_mm - nearest, 0.0)
    if job.under is not None:
        scores.reject |= _under(job.under, shape, xs, ys)
    scores.reject |= _on_a_pad(plan, ref, shape, xs, ys)
    scores.wire = metrics.hpwl_many(model, ref, xs, ys, shape.rot, shape.side, weights=plan.net_weight,
                                    others=job.others)
    if with_room:
        scores.room, scores.crowd = _room(plan, ref, shape, xs, ys)
    if job.links:
        nearest = np.full(xs.size, np.inf)
        for numbers, tree in job.links:
            _geometry, offsets = _own(shape, numbers)
            for own_x, own_y in (offsets if offsets is not None else []):
                distance, _index = tree.query(np.column_stack([xs + own_x, ys + own_y]), p=1)
                nearest = np.minimum(nearest, distance)
        scores.near = np.where(np.isfinite(nearest), nearest, 0.0)
    return scores


def _on_a_pad(plan, ref: str, shape, xs, ys) -> np.ndarray:
    """Places where pad copper of the part lies on pad copper of another part on a common layer. A part without
    a body (a net tie: its pads are meant to lie on other pads - the Kelvin taps of a shunt) is left out, as the
    part being placed and as the other one."""
    out = np.zeros(xs.size, dtype=bool)
    model = plan.model
    scene = model.scene()
    group = scene.pads
    if group is None or not len(group) or not model.parts[ref].has_body:
        return out
    me = scene.owners.get(ref, -1)
    solid = getattr(group, "_solid_owner", None)
    if solid is None:
        solid = np.array([name not in model.parts or model.parts[name].has_body for name in group.owner], dtype=bool)
        group._solid_owner = solid
    for mask in shape.groups:
        cand, obstacle = group.near(_moved(shape.union_of(mask), xs, ys), 0.0)
        keep = (group.owner_id[obstacle] != me) & ((group.mask[obstacle] & mask) != 0) & solid[obstacle]
        out[cand[keep]] = True
    return out


def _room(plan, ref: str, shape, xs, ys) -> Tuple[np.ndarray, np.ndarray]:
    """(room, crowd), mm2: courtyard area of other parts inside the part's courtyard grown by ROOM_GROW_MM, on
    the same side. room: of the main controller and the connectors - the free space the owner keeps round them
    (for the controller or a connector itself: of every other part); crowd: of every other part."""
    room, crowd = np.zeros(xs.size), np.zeros(xs.size)
    scene = plan.model.scene()
    me = scene.owners.get(ref, -1)
    everything = ref in plan.keep_free
    wanted = np.array(sorted(scene.owners[name] for name in plan.keep_free if name in scene.owners and name != ref),
                      dtype=np.int64)
    for side, court in shape.courts_full.items():
        group = scene.court.get(side)
        if group is None or not len(group):
            continue
        grown = _moved(court.buffer(ROOM_GROW_MM, join_style="mitre"), xs, ys)
        cand, obstacle = group.near(grown, 0.0)
        keep = group.owner_id[obstacle] != me
        cand, obstacle = cand[keep], obstacle[keep]
        if not cand.size:
            continue
        full = np.empty(len(group), dtype=object)
        full[:] = group.full
        shared = shapely.area(shapely.intersection(grown[cand], full[obstacle]))
        np.add.at(crowd, cand, shared)
        free = np.ones(cand.size, dtype=bool) if everything else np.isin(group.owner_id[obstacle], wanted)
        np.add.at(room, cand[free], shared[free])
    return room, crowd


def here(plan, ref: str, job: Optional[Job] = None) -> Scores:
    """The tiers of the place a part has now (one entry)."""
    fp = plan.model.part(ref).fp
    return places(plan, ref, [fp.x], [fp.y], job=job)
