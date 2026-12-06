"""
pcbx.route.backends._thermals - keep the thermal spokes of pads in copper pours (BUILDER-B; a helper).

    regions = spoke_regions(filled_board, margin=None)       where KiCad's fill has thermal spokes now
    text    = add_keepouts(dsn_text, regions)                 the same as (keepout ...) areas of a Specctra design

Why. A pad in a pour of its own net is joined to it by thermal spokes. KiCad's DRC reports `starved_thermal`
(severity error in KiCad's defaults) when fewer spokes than the board's `min_resolved_spokes` (default 2) are left,
or when the spokes end on an island of the fill. The external routers do not model that: Freerouting 2.6.0 counts
ONE spoke as a connection; on public_devobordo it took the board from 3 to 14 such errors in 120 s of routing
(pcbx/_runs/b/quick, 2026-12-01), and HR-OUT-03 forbids every one of them. A track that runs through a spoke, or
closer to it than the zone clearance, removes it at the next fill.

What is done about it. The spokes are read from KiCad's OWN fill of the board before the run (never rebuilt from
pad angles and gap settings - KiCad is the judge of a fill, sources/FC/H743_FC/FAILURE_LOG.md:113): for every pad
of a zone's net, the fill inside the ring between the pad and the pad grown by (almost) the thermal gap is the
spokes. A ring that is mostly copper is a solid connection and needs no protection.

  guards(regions, keep=2)   For the copy the router works on: the `keep` most open spokes of every pad become short
                            LOCKED tracks of the pad's own net, from the pad centre out through the spoke. A router
                            keeps its clearance to locked copper of another net, so these spokes survive; the tracks
                            exist only in the routing copy, never in the result. They are as wide as the spoke plus
                            twice the difference between the zone clearance and the net-class clearance (KiCad's fill
                            keeps the ZONE clearance to a foreign track), cut back where a foreign pad is too close.
  add_keepouts(dsn, ...)    The same idea as (keepout ...) polygons of a Specctra design. Measured 2026-12-01: neither
                            fastroute 0.1.14 nor Freerouting 2.6.0 kept its tracks out of such polygons reliably
                            (5 tracks inside 6 pad-free 2 x 2 mm boxes; 34 tracks inside spoke keep-outs), so pcbx
                            does not rely on it. Kept for routers that do.
  _adopt uses spoke_regions to name the nets whose new copper took a spoke (the gate strips only those).
"""
from __future__ import annotations

import math
from typing import Dict, List, Optional, Sequence, Tuple

from shapely.geometry import LineString, MultiPolygon, Polygon
from shapely.ops import unary_union

SOLID_SHARE = 0.6            # more of the ring filled than this: a solid connection, not spokes
DEFAULT_GAP_MM = 0.5         # KiCad's default thermal gap, used when the zone names none
MIN_AREA_MM2 = 0.002         # slivers of the intersection below this are not spokes
RING_INSET_MM = 0.04         # how far inside the thermal gap the ring that is searched for spokes ends
REACH_MM = 0.15              # how far past the end of the spoke bar a guard track runs into the pour


def _polygons(shape) -> List[Polygon]:
    if shape is None or shape.is_empty:
        return []
    if isinstance(shape, Polygon):
        return [shape]
    if isinstance(shape, MultiPolygon):
        return list(shape.geoms)
    return [part for part in getattr(shape, "geoms", []) if isinstance(part, Polygon)]


def thermal_gap(zone) -> float:
    """The thermal gap of a zone as its file has it ((fill ... (thermal_gap x))); KiCad's default otherwise."""
    try:
        fill = zone.node.child("fill")
        value = fill.fvalue("thermal_gap", 0.0) if fill is not None else 0.0
        return float(value) if value and value > 0.0 else DEFAULT_GAP_MM
    except Exception:
        return DEFAULT_GAP_MM


def spoke_regions(filled_board, margin: Optional[float] = None, nets: Optional[Sequence[str]] = None) -> List[dict]:
    """The thermal spokes KiCad's fill has on `filled_board` (a pcbx Board of a file KiCad just filled).

    margin   growth of each spoke in mm (None: the clearance of its zone + 0.02)
    nets     only zones of these nets (None: every zone with a net)
    -> [{"pad": "C5.2", "net": "GND", "layer": "F.Cu", "spokes": n,
         "bars":  [polygon per spoke: KiCad's fill between the pad and the thermal gap],
         "parts": [polygon per spoke: the bar grown by the margin, the pads of the layer cut out],
         "shape": the union of the parts (the keep-out), "gap": thermal gap, "clearance": zone clearance}]
    """
    wanted = None if nets is None else set(nets)
    pads_by_net: Dict[str, list] = {}
    for pad in filled_board.pads():
        if pad.net:
            pads_by_net.setdefault(pad.net, []).append(pad)
    found: List[dict] = []
    for zone in filled_board.copper_zones:
        if not zone.net or zone.teardrop or (wanted is not None and zone.net not in wanted):
            continue
        if str(zone.connect_pads or "") in ("yes", "no"):            # solid, or no pad connection at all
            continue
        gap = thermal_gap(zone)
        grow = (float(zone.clearance or 0.0) + 0.02) if margin is None else float(margin)
        outline = zone.outline
        for layer in zone.layers:
            fill = zone.fill(layer)
            if fill is None or fill.is_empty:
                continue
            layer_pads = [pad for pads in pads_by_net.values() for pad in pads if pad.on_layer(layer)]
            for pad in pads_by_net.get(zone.net, []):
                if not pad.on_layer(layer):
                    continue
                shape = pad.polygon(layer)
                if shape is None or shape.is_empty or (outline is not None and not outline.intersects(shape)):
                    continue
                # the ring ends short of the gap: at the gap itself the pour runs all round the pad and would
                # join the spokes into one piece
                ring = shape.buffer(max(0.05, gap - RING_INSET_MM)).difference(shape.buffer(0.005))
                if ring.is_empty or not fill.intersects(ring):
                    continue
                spokes = [part for part in _polygons(fill.intersection(ring)) if part.area >= MIN_AREA_MM2]
                if not spokes:
                    continue
                if sum(part.area for part in spokes) > SOLID_SHARE * ring.area:
                    continue
                px, py = pad.pos
                reach = max(pad.w, pad.h) + gap + grow + 1.0
                near = [other.polygon(layer).buffer(0.03) for other in layer_pads
                        if abs(other.pos[0] - px) <= reach + max(other.w, other.h)
                        and abs(other.pos[1] - py) <= reach + max(other.w, other.h)]
                pads_here = unary_union(near) if near else None
                foreign = [other.polygon(layer) for other in layer_pads
                           if other.net != zone.net and abs(other.pos[0] - px) <= reach + max(other.w, other.h)
                           and abs(other.pos[1] - py) <= reach + max(other.w, other.h)]
                foreign_pads = unary_union(foreign) if foreign else None
                parts, axes = [], []
                for bar in spokes:
                    grown = bar.buffer(grow, join_style=2)
                    parts.append(grown.difference(pads_here) if pads_here is not None else grown)
                    axes.append(_axis((px, py), bar, foreign_pads))
                found.append({"pad": pad.name, "net": zone.net, "layer": layer, "spokes": len(spokes),
                              "bars": spokes, "parts": parts, "axes": axes, "pos": (px, py), "gap": gap,
                              "clearance": float(zone.clearance or 0.0), "shape": unary_union(parts)})
    return found


def _axis(centre: Tuple[float, float], bar: Polygon, foreign_pads) -> dict:
    """The centre line of one spoke: from the pad centre through the middle of the bar to its far end.
    -> {"start", "end", "width": the bar's own width, "free": distance from the line to the nearest pad of another
        net on the layer (mm; a large number when there is none)}"""
    cx, cy = centre
    mx, my = bar.centroid.x, bar.centroid.y
    length = math.hypot(mx - cx, my - cy)
    if length < 1e-6:
        return {"start": centre, "end": centre, "width": 0.0, "free": 0.0}
    dx, dy = (mx - cx) / length, (my - cy) / length
    along = [(x - cx) * dx + (y - cy) * dy for x, y in bar.exterior.coords]
    across = [-(x - cx) * dy + (y - cy) * dx for x, y in bar.exterior.coords]
    far, near = max(along), min(along)
    width = max(across) - min(across)
    end = (cx + dx * (far + REACH_MM), cy + dy * (far + REACH_MM))
    line = LineString([centre, end])
    free = float(line.distance(foreign_pads)) if foreign_pads is not None and not foreign_pads.is_empty else 99.0
    return {"start": (round(cx, 4), round(cy, 4)), "end": (round(end[0], 4), round(end[1], 4)),
            "width": round(width, 4), "free": round(free, 4), "length": round(far - near, 4)}


def guards(regions: Sequence[dict], keep: int = 2, class_clearance: float = 0.2, existing: Sequence[object] = (),
           min_width: float = 0.1) -> List[dict]:
    """Locked tracks that hold the thermal spokes for the copy a router works on.

    regions          from spoke_regions() of the board as KiCad filled it before the run
    keep             spokes guarded per pad and layer: the `keep` most open ones (a pad that has no more than
                     `keep` gets all of them guarded). 0: none.
    class_clearance  the clearance a router keeps to the guard (the net-class clearance of the board, mm)
    existing         tracks and vias already on the board: a guard that would come closer to copper of another
                     net than the clearance is left out
    -> [{"net", "layer", "start", "end", "width", "pad"}]
    """
    if keep <= 0:
        return []
    made: List[dict] = []
    others = [(item, item.shape) for item in existing]
    for region in regions:
        axes = [axis for axis in region.get("axes", []) if axis["width"] > 0.0]
        axes.sort(key=lambda axis: (-axis["free"], -axis["length"], axis["end"]))
        for axis in axes[:keep]:
            wanted = axis["width"] + 2.0 * max(0.0, region["clearance"] - class_clearance)
            room = 2.0 * (axis["free"] - class_clearance - 0.01)
            width = round(min(wanted, room), 3)
            if width < min_width:
                continue
            shape = LineString([axis["start"], axis["end"]]).buffer(width / 2.0 + class_clearance)
            if any(item.net != region["net"] and region["layer"] in item.layers and other.intersects(shape)
                   for item, other in others):
                continue
            made.append({"net": region["net"], "layer": region["layer"], "start": axis["start"], "end": axis["end"],
                         "width": width, "pad": region["pad"]})
    return made


def _resolution(dsn_text: str) -> float:
    """File units per mm of a design file ((resolution um 10) -> 10000)."""
    from . import _specctra
    root = _specctra.parse(dsn_text)
    node = root.child("resolution")
    atoms = node.atoms() if node is not None else []
    unit = {"um": 1000.0, "mm": 1.0, "mil": 1.0 / 0.0254, "inch": 1.0 / 25.4}.get(str(atoms[0]) if atoms else "um", 1000.0)
    per_unit = float(atoms[1]) if len(atoms) > 1 else 1.0
    return unit * per_unit


def add_keepouts(dsn_text: str, regions: Sequence[dict], prefix: str = "pcbx_spoke") -> Tuple[str, int]:
    """Write the regions into the (structure ...) of a design file as (keepout "name" (polygon layer 0 ...)).
    Outlines only: a hole in a region is filled (a keep-out with a hole would be read as solid by some tools,
    CASE-008 - here solid is the safe side). -> (text, number of polygons written)"""
    from . import _specctra
    if not regions:
        return dsn_text, 0
    root = _specctra.parse(dsn_text)
    structure = root.child("structure")
    if structure is None:
        raise _specctra.SpecctraError("the design file has no (structure ...) section")
    scale = _resolution(dsn_text)
    lines: List[str] = []
    count = 0
    for region in regions:
        for part in _polygons(region["shape"]):
            ring = part.simplify(0.005, preserve_topology=True).exterior
            coordinates = list(ring.coords)
            if len(coordinates) < 4:
                continue
            count += 1
            numbers = " ".join(f"{int(round(x * scale))} {int(round(-y * scale))}" for x, y in coordinates)
            lines.append(f'    (keepout "{prefix}_{count}" (polygon {_specctra.quote(region["layer"])} 0 {numbers}))')
    if not lines:
        return dsn_text, 0
    insert_at = structure.end - 1                             # before the closing parenthesis of (structure
    return dsn_text[:insert_at] + "\n" + "\n".join(lines) + "\n  " + dsn_text[insert_at:], count
