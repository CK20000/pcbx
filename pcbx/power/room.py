"""
pcbx.power.room - how much room copper of a net has on a layer, and WHERE it is missing (F2-2 / F2-3, tasks B-202 and
B-203; the cut of an open connection in pcbx.route.confined, B-304).

    cap = capacity(fields, net, layer, clearance)        float32 [ny, nx], mm
    cut = throat(fields, board, net, layer, clearance, half, starts, goals, allowed=None, limit=None)
    names = around(fields, board, net, layer, cell, reach)

`fields` is a pcbx.route.grid.Fields - v1's exact distances of a board state. `capacity` asks them ONE question for
every width at once: how wide may a conductor of `net` be whose centre line runs through this cell - the half width,
so that `capacity(...) >= half` is exactly `fields.passable(net, half, clearance)` (tested cell by cell: the two may
never drift apart). Negative: the cell lies in or beside copper of another net; -inf: outside the board.

`throat` is the cut of a connection that found no way: the WIDEST way between two pieces of a net on one layer
(pcbx.power.search.widest_path on the capacity), its narrowest cell and what stands on both sides of it:
    {"layer", "at": [x, y], "room_half_mm": the half width that fits there, "needed_half_mm": half,
     "room_mm": the free width between what stands on both sides (0 when even the widest way runs through copper),
     "needed_mm": 2 * (half + clearance), "missing_mm": needed_mm - room_mm, "between": [name, ...] nearest first,
     "open": does the connection fit after all (room_half_mm >= half)}
or None where the two pieces cannot be joined on this layer at all (the layer's own shape, `allowed`).
The names are the ones the nudge takes (swarm/INTERFACES.md A.6): `part:<ref>` for a pad of a part, `net:<name>`
for a track or via of a net, `hole`, `edge`, `keepout`, `region:<net>`.
"""
from __future__ import annotations

import math
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np
from shapely.geometry import LineString, Point

from .search import widest_path

Cell = Tuple[int, int]
TOL = 1e-6


def capacity(fields, net: str, layer: int, clearance: float) -> np.ndarray:
    """float32 [ny, nx]: the half width (mm) a conductor of `net` centred on each cell of copper layer number
    `layer` may have - against copper and holes of other nets, the board's edge, rule areas and the supply regions
    and planes of other nets, each with its own clearance (the limits of Fields.passable, one by one). Where nothing
    stands within the reach of the fields the answer is their reach less the clearance: more is not known."""
    clearance = float(clearance)
    cap = np.minimum(fields.foreign(net, layer), np.float32(fields.reach)) - np.float32(clearance)
    cap = np.minimum(cap, fields.foreign_hole(net) - np.float32(fields.hole_clearance))
    cap = np.minimum(cap, fields.edge - np.float32(fields.edge_clearance))
    if layer in fields.keep_track:
        cap = np.minimum(cap, fields.keep_track[layer])
    net_id = fields.nets.get(net or "", -2)
    for area in getattr(fields, "_areas_by_layer", {}).get(layer, ()):
        if area.kind == "ground" or area.net_id == net_id:
            continue
        iy0, iy1, ix0, ix1 = area.window
        view = cap[iy0:iy1, ix0:ix1]
        np.minimum(view, area.outside - np.float32(max(clearance, area.clearance)), out=view)
    cap = cap.astype(np.float32)
    cap[~fields.inside] = -np.inf
    return cap


def _features(board, layer_name: str, other: str, at: Tuple[float, float], reach: float) -> List[Tuple[float, str]]:
    """(distance, name) of the copper of net `other` within `reach` of a point on a layer: every PART a pad of which
    stands there as `part:<ref>`, and `net:<other>` where a track or via of it does."""
    spot = Point(at)
    found: Dict[str, float] = {}
    for pad in board.net_pads().get(other, []) if other else []:
        if layer_name not in pad.copper_layers or abs(pad.pos[0] - at[0]) > reach + 12.0 or abs(pad.pos[1] - at[1]) > reach + 12.0:
            continue
        shape = pad.polygon(layer_name)
        if shape is None or shape.is_empty:
            continue
        distance = float(shape.distance(spot))
        if distance <= reach + TOL:
            name = f"part:{pad.fp.ref}"
            found[name] = min(found.get(name, distance), distance)
    name = f"net:{other}" if other else "copper"
    for track in board.tracks:
        if track.net != other or track.layer != layer_name:
            continue
        (ax, ay), (bx, by) = track.start, track.end
        grow = reach + float(track.width)
        if max(ax, bx) < at[0] - grow or min(ax, bx) > at[0] + grow or max(ay, by) < at[1] - grow or min(ay, by) > at[1] + grow:
            continue
        distance = float(LineString([track.start, track.end]).distance(spot)) - float(track.width) / 2.0
        if distance <= reach + TOL:
            found[name] = min(found.get(name, distance), distance)
    for via in board.vias:
        if via.net != other or layer_name not in via.layers:
            continue
        distance = math.hypot(via.x - at[0], via.y - at[1]) - float(via.size) / 2.0
        if distance <= reach + TOL:
            found[name] = min(found.get(name, distance), distance)
    return sorted((distance, name) for name, distance in found.items())


def around(fields, board, net: str, layer: int, cell: Cell, reach: float, clearance: Optional[float] = None,
           within: Optional[float] = None) -> List[str]:
    """What stands within `reach` (mm) of a cell on a layer and is not copper of `net`, nearest first: `part:<ref>`,
    `net:<name>` (or `copper` for copper without a net), then `hole`, `edge`, `keepout`, `region:<net>` where one of
    those limits is nearer than `reach`. With `clearance` (to copper) and `within` (a half width, mm) each of the four
    limits is held by ITS OWN bound instead - the half width it leaves a conductor at this cell: its distance less
    its own clearance (the board's edge keeps its edge clearance, a hole its hole clearance, a supply region the
    larger of the two clearances, a rule area none) - and named where that bound is below `within`: the edge is named
    wherever it is what bounds the room, also where its clearance is the larger one and it stands further off than
    `reach` (BUILDER-A's finding of 2026-12-07: a cut between a part and the board's edge named the part alone)."""
    grid = fields.grid
    iy, ix = int(cell[0]), int(cell[1])
    at = grid.xy(ix, iy)
    layer_name = fields.layers[layer]
    own = fields.nets.get(net or "", -2)
    names = {number: name for name, number in fields.nets.items()}
    cells = int(math.ceil(reach / grid.step)) + 1
    y0, y1 = max(0, iy - cells), min(grid.ny, iy + cells + 1)
    x0, x1 = max(0, ix - cells), min(grid.nx, ix + cells + 1)
    ids = fields.n1[layer, y0:y1, x0:x1]
    found: List[Tuple[float, str]] = []
    nearest, nearest_at = int(fields.n1[layer, iy, ix]), float(fields.d1[layer, iy, ix])
    for number in sorted(int(value) for value in np.unique(ids)):
        if number == own or number not in names:
            continue
        mine = _features(board, layer_name, names[number], at, reach)
        if not mine and number == nearest and nearest_at <= reach + TOL:
            # copper the fields know and the board's pads, tracks and vias do not show (a graphic on copper, a fill)
            mine = [(max(nearest_at, 0.0), f"net:{names[number]}" if names[number] else "copper")]
        found += mine
    out: List[str] = []
    for _distance, name in sorted(found):
        if name not in out:
            out.append(name)
    slack = None if clearance is None or within is None else float(within)       # what a limit's own bound is held against
    holes = float(fields.h2[iy, ix]) if int(fields.hn1[iy, ix]) == own else float(fields.h1[iy, ix])
    if holes < (reach if slack is None else slack + float(fields.hole_clearance)) - TOL:
        out.append("hole")
    if not bool(fields.inside[iy, ix]) or float(fields.edge[iy, ix]) < (reach if slack is None else slack + float(fields.edge_clearance)) - TOL:
        out.append("edge")
    if layer in fields.keep_track and float(fields.keep_track[layer][iy, ix]) < (reach if slack is None else slack) - TOL:
        out.append("keepout")
    for area in getattr(fields, "_areas_by_layer", {}).get(layer, ()):
        if area.kind == "ground" or area.net_id == own:
            continue
        ay0, ay1, ax0, ax1 = area.window
        bound = reach if slack is None else slack + max(float(clearance), float(area.clearance))
        if ay0 <= iy < ay1 and ax0 <= ix < ax1 and float(area.outside[iy - ay0, ix - ax0]) < bound - TOL:
            name = f"region:{names.get(area.net_id, '?')}"
            if name not in out:
                out.append(name)
    return out


def throat(fields, board, net: str, layer: int, clearance: float, half: float, starts: Sequence[Cell], goals: Sequence[Cell],
           allowed: Optional[np.ndarray] = None, limit: Optional[np.ndarray] = None, limit_name: str = "area",
           most: int = 8) -> Optional[dict]:
    """The cut of a connection of `net` on one layer (module text): `starts` and `goals` are (iy, ix) cells of its two
    pieces there, `half` half the width it needs. `allowed`: bool [ny, nx] of the cells that exist for it (None: the
    board); `limit`: float32 [ny, nx], one more bound on the half width per cell (an area's own edge; -inf: no cell) -
    where it is what narrows the throat, `limit_name` is the first of `between`."""
    if not len(starts) or not len(goals):
        return None
    cap = capacity(fields, net, layer, clearance)
    of_fields = cap
    if limit is not None:
        cap = np.minimum(cap, limit.astype(np.float32))
    if allowed is not None:
        cap = cap.copy() if cap is of_fields else cap
        cap[~allowed] = -np.inf
    found = widest_path(cap, starts, goals)
    if found is None:
        return None
    half, clearance = float(half), float(clearance)
    needed = 2.0 * (half + clearance)
    if found["at"] is None:                               # the two pieces touch: nothing lies between them
        return {"layer": fields.layers[layer], "at": None, "room_half_mm": None, "needed_half_mm": round(half, 4),
                "room_mm": round(needed, 4), "needed_mm": round(needed, 4), "missing_mm": 0.0, "between": [], "open": True}
    iy, ix = found["at"]
    room_half = float(found["bottleneck"])
    room = max(0.0, 2.0 * (room_half + clearance))
    # a limit - the edge, a hole, a rule area, a region, the bound that was handed in - is a SIDE of the throat where
    # its own bound is within one cell of the room that is there
    nearly = room_half + fields.grid.step
    names = around(fields, board, net, layer, (iy, ix), half + clearance + fields.grid.step, clearance=clearance, within=nearly)
    if limit is not None and limit_name not in names:
        bound = float(limit[iy, ix])
        if bound < float(of_fields[iy, ix]) - TOL:
            names.insert(0, limit_name)                   # the bound that was handed in is the nearer one there
        elif bound < nearly - TOL:
            names.insert(min(1, len(names)), limit_name)  # ... or it is the other side
    x, y = fields.grid.xy(ix, iy)
    return {"layer": fields.layers[layer], "at": [x, y], "room_half_mm": round(room_half, 4), "needed_half_mm": round(half, 4),
            "room_mm": round(room, 4), "needed_mm": round(needed, 4), "missing_mm": round(max(0.0, needed - room), 4),
            "between": names[:most], "open": room_half >= half - TOL}
