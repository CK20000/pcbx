"""
pcbx.power.grow - a region grows from its tree into the room no rail needs (F2-3, task B-203; the method:
knowledge/research/power_regions.md section 3 - skeleton first, width first, KiCad fills).

The planner (pcbx.power.planner) lays the SKELETON of a rail: every branch at the width its current asks for, a neck
where no more fits. A designer draws a region as a polygon that takes the room there is - its necks are as wide as the
board lets them be (the owner's H743: the narrowest place of his 5V region is 0.73 mm where the skeleton's was 0.37).
`grown` does that for the regions of one layer, on the grid of the fields. Nothing here knows a board:

    bodies = grown(step, masks, rooms, gap, limits, keeps, turns)

    masks    bool [ny, nx] per rail: its copper as the plan drew it (empty: the rail has no region - it does not grow)
    rooms    float32 [ny, nx] per rail: the half width (mm) a conductor of the rail centred on a cell may have against
             everything that is NO rail of the plan (pcbx.power.room.capacity)
    gap      mm kept between the copper of two rails (the planner's own: the larger clearance and its margin)
    limits   mm per rail: how far it may grow from what was planned
    keeps    mm per rail: half of the thinnest piece KiCad's fill keeps
    turns    the order in which the rails take a ring of cells in every round (the first has the first pick)

HOW A REGION GROWS
  * by its CENTRES: a cell becomes a centre where a piece the fill keeps fits round it (`room >= keep`) - so what is
    grown is never a film the fill would drop, and it is reached THROUGH such cells from the planned copper, one ring
    of cells a round: a region never jumps a wall of foreign copper, and what is grown hangs on the tree;
  * the copper of a rail is its planned copper - untouched - and every cell within `keep` of a GROWN centre;
  * every cell of that piece round a centre is the rail's own copper already, or lies where copper of it may lie
    (`room >= 0`) at `gap` or more from the copper of every other rail, planned or grown: the regions keep their
    clearance by construction - KiCad's zone priorities have nothing to decide - and a rail grows on its free side
    although another rail runs beside it on the other;
  * all rails grow at the same time; in a round each takes one ring, in the order of `turns` - a cell two of them
    could have goes to the first.
The same input gives the same regions: nothing here depends on a clock or on the order of a set.

    polygon_of(mask, grid) -> the cells of a mask as one shapely geometry (their squares, joined)
"""
from __future__ import annotations

from typing import List, Sequence

import numpy as np
import shapely
from scipy import ndimage

CROSS = np.array([[0, 1, 0], [1, 1, 1], [0, 1, 0]], dtype=bool)
SQUARE = np.ones((3, 3), dtype=bool)


def _disc(cells: int) -> np.ndarray:
    span = np.arange(-cells, cells + 1)
    return (span[:, None] ** 2 + span[None, :] ** 2) <= cells * cells + cells         # a round disc on the raster


def grown(step: float, masks: Sequence[np.ndarray], rooms: Sequence[np.ndarray], gap: float, limits: Sequence[float],
          keeps: Sequence[float], turns: Sequence[int]) -> List[np.ndarray]:
    """The copper of every rail after it has grown into the room no rail needs (module text) -> bool [ny, nx] per rail."""
    count = len(masks)
    masks = [np.asarray(mask, dtype=bool) for mask in masks]
    rooms = [np.asarray(room) for room in rooms]
    bodies = [mask.copy() for mask in masks]                               # the copper: what was planned, and what grows
    centres = [np.zeros(mask.shape, dtype=bool) for mask in masks]         # the middles of what was GROWN
    discs = [_disc(max(0, int(np.floor(float(keep) / step + 1e-9)))) for keep in keeps]
    alive = [bool(mask.any()) and float(limit) > 0.0 for mask, limit in zip(masks, limits)]
    rounds = int(max([float(limit) for limit, lives in zip(limits, alive) if lives] or [0.0]) / step + 1e-9)
    for number in range(1, rounds + 1):
        any_taken = False
        for rail in turns:
            if not alive[rail] or number * step > float(limits[rail]) + 1e-9:
                continue
            others = np.zeros(masks[rail].shape, dtype=bool)
            for other in range(count):
                if other != rail:
                    others |= bodies[other]
            may = rooms[rail] >= 0.0                                         # where copper of this rail may lie at all ...
            if others.any():
                may &= ndimage.distance_transform_edt(~others) * step >= gap     # ... and keeps the gap to the other rails' copper
            # a centre: a piece the fill keeps fits round it, and all of that piece is its own copper or may become it
            fits = ndimage.binary_erosion(may | bodies[rail], structure=discs[rail]) & (rooms[rail] >= float(keeps[rail]))
            seeds = centres[rail] | masks[rail]
            ring = ndimage.binary_dilation(seeds, structure=CROSS if number % 2 else SQUARE) & fits & ~seeds
            if ring.any():
                centres[rail] |= ring
                bodies[rail] |= ndimage.binary_dilation(ring, structure=discs[rail])
                any_taken = True
            else:
                alive[rail] = False                               # nothing left to take: it stands as it is
        if not any_taken:
            break
    return bodies


def polygon_of(mask: np.ndarray, grid):
    """The cells of a mask as one geometry: the squares of the cells, row by row in runs, joined."""
    mask = np.asarray(mask, dtype=bool)
    if not mask.any():
        return shapely.Polygon()
    half = grid.step / 2.0
    padded = np.zeros((mask.shape[0], mask.shape[1] + 2), dtype=np.int8)
    padded[:, 1:-1] = mask
    edges = np.diff(padded, axis=1)
    rows, starts = np.nonzero(edges == 1)
    rows_end, ends = np.nonzero(edges == -1)                    # (row-major both: the n-th start pairs with the n-th end)
    # the edges in HALF cells, as whole numbers first: two squares that share an edge then share it to the last bit
    x0 = (2 * (starts + grid.ix0) - 1) * half
    x1 = (2 * (ends - 1 + grid.ix0) + 1) * half
    y0 = (2 * (rows + grid.iy0) - 1) * half
    y1 = (2 * (rows + grid.iy0) + 1) * half
    return shapely.union_all(shapely.box(x0, y0, x1, y1))
