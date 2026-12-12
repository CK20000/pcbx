"""
pcbx.checker.checks_si - the signal-integrity checks E1, E2, E3 (ACCEPTANCE.md section 6).

    E1  ground under fast nets                   HR-SI-02   one item per fast net
        value: length (mm) of its tracks without ground copper under the full track width on at least one of the
               two neighbouring copper layers (2-layer board: the other side), sampled every 0.05 mm
        pass:  value <= 0.4 mm x via ends + max(1.0 mm, 10 % of the routed length)
        not applicable when the board has no ground zone at all
    E2  fast nets on layers without a reference  HR-SI-01   one item per fast net
        value: length (mm) of its tracks on copper layers that have no ground plane layer as a direct neighbour
        pass:  value = 0;  not applicable when the board has no ground plane layer
        (the ground plane layers are a judge input of the board: ACCEPTANCE_NOTES.md N-001, context.plane_layers)
    E3  parallel runs on adjacent signal layers  HR-SI-03   one item per signal net
        value: its longest run (mm) beside the tracks of another net on a neighbouring layer with no plane between,
               at least one of the two an inner layer, parallel within 8 degrees, centre lines at most 0.6 mm apart
               (the run of a pair of nets = the length over which the one runs beside the other, as in the notes)
        pass:  value <= 3.0 mm;  applicable to boards with at least one inner signal layer

How the owner measured the same things: sources/FC/H743_FC/analysis/REV_B_LOG.md:175 ("a point of a track counts
as 'with ground' when filled ground copper (plane or pour) lies under the full track width on at least one of the
two neighbouring layers; sampled every 0.05 mm. About 0.4 mm per via end is unavoidable") and :177 ("other net on
the other of the two layers, parallel within 8 degrees, centre lines not more than 0.6 mm apart"). The fast-net
table of the Rev B board (:180) is reproduced by pcbx/checker/tests/test_checks_si.py (CASE-027, 028, 029).

Each check is a function of a pcbx.checker.context.Context and returns {"name", "items": [...], ...}; an item
is {"item", "value", "limit", "unit", "pass", "note"} plus detail keys for people.
"""
from __future__ import annotations

import math
from typing import Dict, List, Optional, Tuple

import numpy as np
import shapely
from shapely.strtree import STRtree

from . import limits
from .context import Context

SAMPLE_STEP = float(limits.hard_param("HR-SI-02", "sample_step_mm"))                     # 0.05 mm
VIA_END_ALLOWANCE = float(limits.hard_param("HR-SI-02", "allowance_per_via_end_mm"))     # 0.4 mm
BASE_ALLOWANCE = float(limits.hard_param("HR-SI-02", "allowance_base_mm"))               # 1.0 mm
LENGTH_FRACTION = float(limits.hard_param("HR-SI-02", "allowance_fraction_of_length"))   # 0.10
UNREFERENCED_MAX = float(limits.hard_param("HR-SI-01", "fast_net_mm_on_unreferenced_layer_max"))   # 0.0 mm
PARALLEL_MAX = float(limits.hard_param("HR-SI-03", "max_parallel_mm"))                   # 3.0 mm
PARALLEL_ANGLE = float(limits.hard_param("HR-SI-03", "parallel_angle_deg"))              # 8 degrees
PARALLEL_OFFSET = float(limits.hard_param("HR-SI-03", "centre_offset_max_mm"))           # 0.6 mm


# --------------------------------------------------------------------------------------------- sampling
def sample_polyline(points, step: float = SAMPLE_STEP) -> Tuple[np.ndarray, np.ndarray, float]:
    """Mid-points of equal pieces of at most `step` along a polyline.
    Returns (positions n x 2, unit tangents n x 2, length of one piece). An empty polyline gives n = 0."""
    pts = np.asarray(points, dtype=float)
    if len(pts) < 2:
        return np.zeros((0, 2)), np.zeros((0, 2)), 0.0
    deltas = np.diff(pts, axis=0)
    lengths = np.hypot(deltas[:, 0], deltas[:, 1])
    total = float(lengths.sum())
    if total <= 1e-9:
        return np.zeros((0, 2)), np.zeros((0, 2)), 0.0
    count = max(1, int(math.ceil(total / step - 1e-9)))
    piece = total / count
    stations = (np.arange(count) + 0.5) * piece
    ends = np.cumsum(lengths)
    index = np.minimum(np.searchsorted(ends, stations, side="left"), len(lengths) - 1)
    starts = ends - lengths
    safe = np.where(lengths[index] > 1e-12, lengths[index], 1.0)
    tangents = deltas[index] / safe[:, None]
    positions = pts[index] + tangents * (stations - starts[index])[:, None]
    return positions, tangents, piece


def eroded_ground(context: Context, layer: str, width: float):
    """The part of the ground copper of a layer over which a disc of the given diameter lies completely:
    a sample of a track of that width has ground under its full width exactly when its centre is inside."""
    cache = context.__dict__.setdefault("_eroded_ground", {})
    key = (layer, round(width, 4))
    if key not in cache:
        copper = context.ground_copper(layer)
        shrunk = copper if copper.is_empty else copper.buffer(-width / 2.0, quad_segs=8)
        shapely.prepare(shrunk)
        cache[key] = shrunk
    return cache[key]


def via_ends(context: Context, net: str, tracks=None) -> int:
    """Track ends of a net at a via of the net: how often a track of the net leaves a via land. Each such end
    lies over the via's own clearance hole in the planes (REV_B_LOG.md:176).

    An end counts when it lies on the land of a via that spans the track's layer and the other end of the track
    lies outside that land. Stubs that lie wholly inside a via land (the H743 has 0.016 to 0.071 mm pieces
    there) are not exits of their own."""
    vias = context.vias_of(net)
    if not vias:
        return 0
    count = 0
    for track in (context.tracks_of(net) if tracks is None else tracks):
        for end, other in ((track.start, track.end), (track.end, track.start)):
            for via in vias:
                radius = via.size / 2.0 + 1e-6
                if (track.layer in via.layers and math.hypot(end[0] - via.x, end[1] - via.y) <= radius
                        and math.hypot(other[0] - via.x, other[1] - via.y) > radius):
                    count += 1
                    break
    return count


# --------------------------------------------------------------------------------------------- E1
def unreferenced_length(context: Context, net: str, tracks=None) -> Tuple[float, Dict[str, List[float]]]:
    """Length of the tracks of a net without ground copper under the full track width on a neighbouring layer.
    Returns (mm, {layer: [track length, length without ground]}).

    "Under the full track width": the copper of the track at a sample - a disc of the track's width - lies inside
    the filled ground copper of the layer above or of the layer below. This is the owner's measure: beside a via
    it gives clearance-hole radius + half a track width, the "about 0.4 mm per via end" of REV_B_LOG.md:176
    (0.2 mm via land + 0.12 mm plane clearance + 0.075 mm = 0.395 mm)."""
    total = 0.0
    by_layer: Dict[str, List[float]] = {}
    for track in (context.tracks_of(net) if tracks is None else tracks):       # `tracks`: only these (the gate)
        positions, tangents, piece = sample_polyline(track.points)
        entry = by_layer.setdefault(track.layer, [0.0, 0.0])
        entry[0] += track.length
        if not len(positions):
            continue
        points = shapely.points(positions)
        covered = np.zeros(len(positions), dtype=bool)
        for layer in context.neighbours(track.layer):
            copper = eroded_ground(context, layer, track.width)
            if not copper.is_empty:
                covered |= shapely.covers(copper, points)
        missing = float((~covered).sum()) * piece
        entry[1] += missing
        total += missing
    return total, by_layer


def e1_measure(context: Context, net: str, tracks=None) -> dict:
    """E1 of one net (or of some of its tracks): {"missing", "allowance", "length", "via_ends", "by_layer"}."""
    chosen = context.tracks_of(net) if tracks is None else list(tracks)
    length = sum(track.length for track in chosen)
    missing, by_layer = unreferenced_length(context, net, chosen)
    ends = via_ends(context, net, chosen)
    return {"missing": missing, "length": length, "via_ends": ends, "by_layer": by_layer,
            "allowance": VIA_END_ALLOWANCE * ends + max(BASE_ALLOWANCE, LENGTH_FRACTION * length)}


def check_e1(context: Context) -> dict:
    name = "ground under fast nets"
    if not context.has_ground_zone:
        return {"name": name, "items": [], "note": "not applicable: the board has no ground zone"}
    items = []
    for net in context.fast_nets:
        if not context.is_routed(net):
            items.append(context.unrouted_item(net))
            continue
        length = sum(track.length for track in context.tracks_of(net))
        missing, by_layer = unreferenced_length(context, net)
        ends = via_ends(context, net)
        allowance = VIA_END_ALLOWANCE * ends + max(BASE_ALLOWANCE, LENGTH_FRACTION * length)
        items.append({"item": net, "value": round(missing, 2), "limit": round(allowance, 2), "unit": "mm",
                      "pass": bool(missing <= allowance + 1e-9),
                      "note": f"routed {length:.2f} mm, {ends} via ends",
                      "length_mm": round(length, 2), "via_ends": ends,
                      "by_layer": {layer: [round(v[0], 2), round(v[1], 2)] for layer, v in sorted(by_layer.items())}})
    return {"name": name, "items": items,
            "sum_mm": round(sum(item["value"] or 0.0 for item in items), 2)}


# --------------------------------------------------------------------------------------------- E2
def check_e2(context: Context) -> dict:
    name = "fast nets on layers without a reference"
    planes = context.plane_layers
    report = context.planes_report()
    if not planes:
        return {"name": name, "items": [], "note": "not applicable: the board has no ground plane layer",
                "plane_layers": [], "planes": report}
    unreferenced = [layer for layer in context.layers if not context.has_plane_neighbour(layer)]
    items = []
    for net in context.fast_nets:
        if not context.is_routed(net):
            items.append(context.unrouted_item(net, limit=UNREFERENCED_MAX))
            continue
        by_layer: Dict[str, float] = {}
        for track in context.tracks_of(net):
            by_layer[track.layer] = by_layer.get(track.layer, 0.0) + track.length
        value = sum(length for layer, length in by_layer.items() if layer in unreferenced)
        shown = ", ".join(f"{layer} {by_layer[layer]:.2f}" for layer in unreferenced if by_layer.get(layer, 0.0) > 0)
        items.append({"item": net, "value": round(value, 2), "limit": UNREFERENCED_MAX, "unit": "mm",
                      "pass": bool(round(value, 2) <= UNREFERENCED_MAX), "note": shown,
                      "by_layer": {layer: round(length, 2) for layer, length in sorted(by_layer.items())}})
    return {"name": name, "items": items, "plane_layers": planes, "unreferenced_layers": unreferenced,
            "planes": report}


# --------------------------------------------------------------------------------------------- E3
def coupled_layer_pairs(context: Context) -> List[Tuple[str, str]]:
    """Neighbouring copper layers with no plane between them (neither is a ground plane layer), at least one of
    the two an inner layer."""
    planes = set(context.plane_layers)
    pairs = []
    for upper, lower in zip(context.layers, context.layers[1:]):
        if upper in planes or lower in planes:
            continue
        if context.is_inner(upper) or context.is_inner(lower):
            pairs.append((upper, lower))
    return pairs


def has_inner_signal_layer(context: Context) -> bool:
    planes = set(context.plane_layers)
    return any(context.is_inner(layer) and layer not in planes for layer in context.layers)


class _LayerTracks:
    """The centre lines of the tracks of a layer as straight pieces, for neighbour queries."""

    def __init__(self, context: Context, layer: str):
        lines, self.nets, directions, starts, lengths = [], [], [], [], []
        ground = context.ground_nets
        for track in context.board.tracks:
            if track.layer != layer or track.net in ground or not track.net:
                continue
            points = track.points
            for a, b in zip(points, points[1:]):
                length = math.hypot(b[0] - a[0], b[1] - a[1])
                if length <= 1e-9:
                    continue
                lines.append((a, b))
                self.nets.append(track.net)
                directions.append(((b[0] - a[0]) / length, (b[1] - a[1]) / length))
                starts.append(a)
                lengths.append(length)
        self.directions = np.asarray(directions, dtype=float).reshape(-1, 2)
        self.starts = np.asarray(starts, dtype=float).reshape(-1, 2)
        self.lengths = np.asarray(lengths, dtype=float)
        self.geoms = shapely.linestrings(np.asarray(lines, dtype=float).reshape(-1, 2, 2)) if lines else np.array([])
        self.tree = STRtree(self.geoms) if len(self.geoms) else None


def parallel_runs(context: Context, net: str, layer_tracks: Dict[str, _LayerTracks],
                  pairs: List[Tuple[str, str]], tracks=None) -> Dict[Tuple[str, str, str], float]:
    """{(other net, own layer, other layer): mm} - how far the tracks of `net` run beside each other net.

    A sample of an own track is "beside" another net when a track piece of that net on the other layer of a
    coupled pair lies within 0.6 mm of it (centre line to centre line, the foot of the perpendicular on the
    piece) and runs within 8 degrees of the own direction. The run of a pair of nets is the length of all such
    samples: this is the number of the owner's analysis (Rev A: SPI2_MISO beside UART6_TX 14.76 mm, in two
    stretches of 9.35 and 5.43 mm; Rev B: SPI3_MISO beside FLASH_CS 3.72 mm - REV_B_LOG.md:164, :189)."""
    cos_limit = math.cos(math.radians(PARALLEL_ANGLE))
    partner: Dict[str, List[str]] = {}
    for upper, lower in pairs:
        partner.setdefault(upper, []).append(lower)
        partner.setdefault(lower, []).append(upper)
    runs: Dict[Tuple[str, str, str], float] = {}
    for track in (context.tracks_of(net) if tracks is None else tracks):       # `tracks`: only these (the gate)
        others = partner.get(track.layer)
        if not others:
            continue
        positions, tangents, piece = sample_polyline(track.points)
        if not len(positions):
            continue
        points = shapely.points(positions)
        for other_layer in others:
            data = layer_tracks[other_layer]
            if data.tree is None:
                continue
            sample_index, line_index = data.tree.query(points, predicate="dwithin", distance=PARALLEL_OFFSET)
            if not len(sample_index):
                continue
            dots = np.abs(np.einsum("ij,ij->i", tangents[sample_index], data.directions[line_index]))
            # beside, not ahead: the foot of the perpendicular from the sample lies on the other track piece
            along = np.einsum("ij,ij->i", positions[sample_index] - data.starts[line_index], data.directions[line_index])
            beside_piece = (along >= -piece / 2.0) & (along <= data.lengths[line_index] + piece / 2.0)
            keep = (dots >= cos_limit) & beside_piece
            beside: Dict[str, set] = {}
            for sample, line in zip(sample_index[keep], line_index[keep]):
                other_net = data.nets[line]
                if other_net != net:
                    beside.setdefault(other_net, set()).add(int(sample))
            for other_net, samples in beside.items():
                key = (other_net, track.layer, other_layer)
                runs[key] = runs.get(key, 0.0) + len(samples) * piece
    return runs


def check_e3(context: Context) -> dict:
    name = "parallel runs on adjacent signal layers"
    if not has_inner_signal_layer(context):
        return {"name": name, "items": [], "note": "not applicable: the board has no inner signal layer"}
    pairs = coupled_layer_pairs(context)
    layers = sorted({layer for pair in pairs for layer in pair})
    layer_tracks = {layer: _LayerTracks(context, layer) for layer in layers}
    items, worst = [], []
    for net in context.signal_nets:
        if not context.is_routed(net):
            items.append(context.unrouted_item(net, limit=PARALLEL_MAX))
            continue
        runs = parallel_runs(context, net, layer_tracks, pairs) if pairs else {}
        if runs:
            (other, own_layer, other_layer), value = max(runs.items(), key=lambda entry: (entry[1], entry[0]))
            value = float(value)
            note = f"beside {other} ({own_layer} / {other_layer})"
        else:
            other, value, note = None, 0.0, ""
        item = {"item": net, "value": round(value, 2), "limit": PARALLEL_MAX, "unit": "mm",
                "pass": bool(value <= PARALLEL_MAX + 1e-9), "note": note}
        if other is not None:
            item["other_net"] = other
            item["layers"] = [own_layer, other_layer]
        items.append(item)
        if value > PARALLEL_MAX + 1e-9:
            worst.append((net, other, round(value, 2)))
    return {"name": name, "items": items, "layer_pairs": [list(pair) for pair in pairs],
            "runs_over_limit": sorted(worst, key=lambda entry: -entry[2])[:50]}


CHECKS = {"E1": check_e1, "E2": check_e2, "E3": check_e3}
