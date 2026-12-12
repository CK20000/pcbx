"""
pcbx.place.metrics - numbers of a placement: wire length and density.

    points = metrics.net_points(model)                      {net: (n, 2) array of pad centres} of the placed parts
    metrics.hpwl(model, weights=None)                       {"total": mm, "weighted": mm, "nets": n, "by_net": {...}}
    metrics.hpwl_many(model, "C12", xs, ys, rot, side)      wire length of the part's nets for every candidate place
    metrics.mst_length(points)                              rectilinear minimum spanning tree, mm (ACCEPTANCE E16 b)
    metrics.density(model, cell_mm=2.0)                     share of each grid cell covered by courtyards, per side
    metrics.pin_density(model, cell_mm=2.0)                 pads with a net per grid cell
    metrics.utilisation(model)                              {"F": share of the board under courtyards, "B": ...}

Wire length is the half-perimeter of the bounding box of a net's pad centres (HPWL): the usual lower bound of the
routed length of a net and what the placement objective uses in its third tier (knowledge/preferences.yaml
placement.objective_tiers). `weights` maps a net to a factor (preferences.yaml placement.weights.wire_length_per_mm
through the net's class); a net that is missing has the weight 1. Only parts that have a place count: a pad of a
part that still lies off the board is no end of a wire yet.
"""
from __future__ import annotations

from typing import Dict, Iterable, Optional, Sequence

import numpy as np
import shapely
from shapely.strtree import STRtree

from .model import Model


def placed_refs(model: Model) -> set:
    """Parts whose pads lie on the board: fixed parts and movable parts that have been placed."""
    return {ref for ref, part in model.parts.items() if model.is_placed(ref) or (part.fixed and part.on_board)}


def net_points(model: Model, placed: Optional[Iterable[str]] = None, skip: Sequence[str] = ()) -> Dict[str, np.ndarray]:
    """{net: (n, 2) array of pad centres} over the parts in `placed` (default: every part that has a place)."""
    placed = placed_refs(model) if placed is None else set(placed)
    points: Dict[str, list] = {}
    for ref in placed:
        if ref in skip:
            continue
        for pad in model.part(ref).fp.pads:
            if pad.net:
                points.setdefault(pad.net, []).append(pad.pos)
    return {net: np.array(found, dtype=float) for net, found in points.items()}


def hpwl(model: Model, weights: Optional[Dict[str, float]] = None, placed: Optional[Iterable[str]] = None) -> dict:
    """Half-perimeter wire length of every net with at least two placed pads."""
    weights = weights or {}
    by_net: Dict[str, float] = {}
    total = weighted = 0.0
    for net, found in net_points(model, placed).items():
        if len(found) < 2:
            continue
        length = float(np.ptp(found[:, 0]) + np.ptp(found[:, 1]))
        by_net[net] = round(length, 4)
        total += length
        weighted += length * float(weights.get(net, 1.0))
    return {"total": round(total, 3), "weighted": round(weighted, 3), "nets": len(by_net), "by_net": by_net}


def hpwl_many(model: Model, ref: str, xs, ys, rot: Optional[float] = None, side: Optional[str] = None,
              weights: Optional[Dict[str, float]] = None, placed: Optional[Iterable[str]] = None,
              others: Optional[Dict[str, np.ndarray]] = None) -> np.ndarray:
    """Weighted wire length of the nets of one part for each candidate place (the part at that place, every
    other placed part where it is). The array is only comparable between places of the same part.
    `others`: net_points(model, placed, skip=(ref,)) when the caller has it already (many poses of one part)."""
    xs = np.asarray(xs, dtype=float).reshape(-1)
    ys = np.asarray(ys, dtype=float).reshape(-1)
    weights = weights or {}
    shape = model.shape(ref, rot, side)
    if others is None:
        others = net_points(model, placed, skip=(ref,))
    mine: Dict[str, list] = {}
    for pad in shape.pads:
        if pad.net:
            mine.setdefault(pad.net, []).append(pad.pos)
    total = np.zeros(xs.size)
    for net, offsets in mine.items():
        offsets = np.array(offsets, dtype=float)
        low_x, high_x = xs + offsets[:, 0].min(), xs + offsets[:, 0].max()
        low_y, high_y = ys + offsets[:, 1].min(), ys + offsets[:, 1].max()
        found = others.get(net)
        if found is not None and len(found):
            low_x, high_x = np.minimum(low_x, found[:, 0].min()), np.maximum(high_x, found[:, 0].max())
            low_y, high_y = np.minimum(low_y, found[:, 1].min()), np.maximum(high_y, found[:, 1].max())
        elif len(offsets) < 2:
            continue                                  # nothing to connect to yet
        total += ((high_x - low_x) + (high_y - low_y)) * float(weights.get(net, 1.0))
    return total


def mst_length(points, rectilinear: bool = True) -> float:
    """Length of the minimum spanning tree of some points (Prim; Manhattan distances when `rectilinear`)."""
    points = np.asarray(points, dtype=float).reshape(-1, 2)
    count = len(points)
    if count < 2:
        return 0.0
    in_tree = np.zeros(count, dtype=bool)
    in_tree[0] = True
    best = _distances(points, points[0], rectilinear)
    total = 0.0
    for _ in range(count - 1):
        best_masked = np.where(in_tree, np.inf, best)
        nearest = int(np.argmin(best_masked))
        total += float(best_masked[nearest])
        in_tree[nearest] = True
        best = np.minimum(best, _distances(points, points[nearest], rectilinear))
    return total


def _distances(points: np.ndarray, origin: np.ndarray, rectilinear: bool) -> np.ndarray:
    delta = np.abs(points - origin)
    return delta.sum(axis=1) if rectilinear else np.hypot(delta[:, 0], delta[:, 1])


# ============================================================================================= density
def _grid(model: Model, cell_mm: float):
    if model.outline is not None:
        x0, y0, x1, y1 = model.outline.bounds
    else:
        x0, y0, x1, y1 = model.board.bounds()
    columns = max(1, int(np.ceil((x1 - x0) / cell_mm - 1e-9)))
    rows = max(1, int(np.ceil((y1 - y0) / cell_mm - 1e-9)))
    return x0, y0, columns, rows


def density(model: Model, cell_mm: float = 2.0, placed: Optional[Iterable[str]] = None) -> dict:
    """Courtyard cover per grid cell and side: {"F": array[rows, columns] in 0..1, "B": ..., "board": share of
    each cell that is board, "x0", "y0", "cell_mm"}. A cell's cover is courtyard area in the cell / cell area
    (overlapping courtyards count twice: a value above 1 shows a pile)."""
    x0, y0, columns, rows = _grid(model, cell_mm)
    column_index, row_index = np.meshgrid(np.arange(columns), np.arange(rows))
    cells = shapely.box(x0 + column_index.ravel() * cell_mm, y0 + row_index.ravel() * cell_mm,
                        x0 + (column_index.ravel() + 1) * cell_mm, y0 + (row_index.ravel() + 1) * cell_mm)
    placed = placed_refs(model) if placed is None else set(placed)
    out = {"x0": x0, "y0": y0, "cell_mm": cell_mm, "columns": columns, "rows": rows}
    cell_area = cell_mm * cell_mm
    for side in ("F", "B"):
        courts = []
        for ref in placed:
            poly = model.courts_now(model.part(ref)).get(side)
            if poly is not None and not poly.is_empty:
                courts.append(poly)
        cover = np.zeros(columns * rows)
        if courts:
            courts_array = np.empty(len(courts), dtype=object)
            courts_array[:] = courts
            cell_ids, court_ids = STRtree(courts_array).query(cells, predicate="intersects")
            shared = shapely.area(shapely.intersection(cells[cell_ids], courts_array[court_ids]))
            np.add.at(cover, cell_ids, shared)
        out[side] = (cover / cell_area).reshape(rows, columns)
    if model.outline is not None:
        out["board"] = (shapely.area(shapely.intersection(cells, model.outline)) / cell_area).reshape(rows, columns)
    else:
        out["board"] = np.ones((rows, columns))
    return out


def pin_density(model: Model, cell_mm: float = 2.0, placed: Optional[Iterable[str]] = None) -> dict:
    """Pads that have a net per grid cell: {"pads": array[rows, columns], "x0", "y0", "cell_mm"}. A through-hole
    pad counts once. This is the demand side of a congestion estimate: every such pad needs a way out."""
    x0, y0, columns, rows = _grid(model, cell_mm)
    placed = placed_refs(model) if placed is None else set(placed)
    xs, ys = [], []
    for ref in placed:
        for pad in model.part(ref).fp.pads:
            if pad.net:
                xs.append(pad.pos[0])
                ys.append(pad.pos[1])
    grid, _y_edges, _x_edges = np.histogram2d(ys, xs, bins=[rows, columns],
                                              range=[[y0, y0 + rows * cell_mm], [x0, x0 + columns * cell_mm]])
    return {"pads": grid, "x0": x0, "y0": y0, "cell_mm": cell_mm, "columns": columns, "rows": rows}


def utilisation(model: Model, placed: Optional[Iterable[str]] = None) -> Dict[str, float]:
    """Share of the board area under courtyards, per side (union of the courtyards inside the outline)."""
    from shapely.ops import unary_union
    placed = placed_refs(model) if placed is None else set(placed)
    out: Dict[str, float] = {}
    board_area = model.outline.area if model.outline is not None else 0.0
    for side in ("F", "B"):
        courts = [model.courts_now(model.part(ref)).get(side) for ref in placed]
        courts = [poly for poly in courts if poly is not None and not poly.is_empty]
        if not courts or board_area <= 0:
            out[side] = 0.0
            continue
        covered = unary_union(courts).intersection(model.outline).area
        out[side] = round(covered / board_area, 4)
    return out
