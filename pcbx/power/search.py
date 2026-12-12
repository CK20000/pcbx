"""
pcbx.power.search - the cheapest way and the WIDEST way across ONE layer (F2, B-202; the cut of B-304 and B-203).

    path = cheapest_path(cost, starts, goals)       [(iy, ix), ...] from a start cell to the nearest goal cell, or None
        cost     float32 [ny, nx]: what a step INTO a cell costs per cell of length; a value <= 0 is a closed cell
        starts   [(iy, ix), ...]   cells the corridor may start from (the tree as it stands)
        goals    [(iy, ix), ...]   cells it has to reach (terminals not joined yet); a goal cell is open whatever
                                   `cost` says of it - a terminal is where a branch has to end

    found = widest_path(room, starts, goals)        the way whose NARROWEST cell is as wide as can be, or None
        room     float32 [ny, nx]: how wide a cell is (the half width a corridor centred on it may have, mm; it may
                 be negative: the cell lies in copper); -inf: the cell does not exist for this search
        -> {"path": [(iy, ix), ...], "bottleneck": the least `room` on the way between its two ends (inf when the
            ends touch), "at": (iy, ix) the cell that has it (the throat) or None}
    Among ways with the same narrowest cell the shortest is taken. This is what says WHERE room is missing and how
    much: a connection that needs half a width h has no way exactly when bottleneck < h, the throat is the place to
    widen, and h - bottleneck is what is missing on each side.

Why not pcbx.route.search: that search knows open and closed cells and one cost per layer. A region's corridor is
chosen among rails that want the same room: a cell near another rail's terminals, or one another rail already asked
for, has to cost more without being closed (knowledge/research/power_regions.md: the skeleton stays with its net,
room goes first to the net that needs it). So this is Dijkstra's search with a cost per cell, on one layer, without
vias. Eight directions; a diagonal step needs both cells beside it open (no squeezing through a corner), as the
router's search has it. Ties are broken by the cell index, so the same input gives the same path. The kernel is
compiled by numba on first use and cached beside this file.
"""
from __future__ import annotations

import heapq
from typing import List, Optional, Sequence, Tuple

import numpy as np
from numba import njit

Cell = Tuple[int, int]
_DY = np.array([-1, 1, 0, 0, -1, -1, 1, 1], dtype=np.int64)
_DX = np.array([0, 0, -1, 1, -1, 1, -1, 1], dtype=np.int64)
_DIAGONAL = 1.4142135623730951


@njit(cache=True)
def _dijkstra(cost, starts, goal, dy_of, dx_of):
    """-> (the cells of the cheapest path from a start to the first goal reached, as flat indexes from the start;
    the number of cells taken off the heap). An empty path: no goal can be reached."""
    ny, nx = cost.shape
    size = ny * nx
    dist = np.full(size, np.inf, dtype=np.float64)
    prev = np.full(size, -1, dtype=np.int64)
    heap = [(0.0, np.int64(0))]
    heap.pop()
    for number in range(starts.shape[0]):
        index = np.int64(starts[number, 0]) * nx + np.int64(starts[number, 1])
        if dist[index] > 0.0:
            dist[index] = 0.0
            heapq.heappush(heap, (0.0, index))
    found = np.int64(-1)
    taken = 0
    while len(heap) > 0:
        here, index = heapq.heappop(heap)
        if here > dist[index]:
            continue
        taken += 1
        iy = index // nx
        ix = index - iy * nx
        if goal[iy, ix] != 0:
            found = index
            break
        for move in range(8):
            jy = iy + dy_of[move]
            jx = ix + dx_of[move]
            if jy < 0 or jy >= ny or jx < 0 or jx >= nx:
                continue
            into = cost[jy, jx]
            is_goal = goal[jy, jx] != 0
            if not (into > 0.0) and not is_goal:
                continue
            step = 1.0
            if dy_of[move] != 0 and dx_of[move] != 0:
                if not (cost[iy, jx] > 0.0) or not (cost[jy, ix] > 0.0):
                    continue                              # no squeezing through a corner
                step = 1.4142135623730951
            price = into if into > 0.0 else 1.0           # a closed goal cell is entered at the plain price
            there = here + step * price
            other = jy * nx + jx
            if there < dist[other]:
                dist[other] = there
                prev[other] = index
                heapq.heappush(heap, (there, other))
    if found < 0:
        return np.empty(0, dtype=np.int64), taken
    count = 0
    index = found
    while index >= 0:
        count += 1
        index = prev[index]
    path = np.empty(count, dtype=np.int64)
    index = found
    while index >= 0:
        count -= 1
        path[count] = index
        index = prev[index]
    return path, taken


def cheapest_path(cost: np.ndarray, starts: Sequence[Cell], goals: Sequence[Cell],
                  stats: Optional[dict] = None) -> Optional[List[Cell]]:
    """The cheapest path from any start cell to the nearest goal cell (module text), or None. `stats` gets
    `expanded`: the cells the search took up."""
    if not len(starts) or not len(goals):
        return None
    grid = np.ascontiguousarray(cost, dtype=np.float32)
    ny, nx = grid.shape
    goal = np.zeros((ny, nx), dtype=np.uint8)
    inside = [(int(iy), int(ix)) for iy, ix in goals if 0 <= iy < ny and 0 <= ix < nx]
    if not inside:
        return None
    for iy, ix in inside:
        goal[iy, ix] = 1
    begin = np.array(sorted({(int(iy), int(ix)) for iy, ix in starts if 0 <= iy < ny and 0 <= ix < nx}), dtype=np.int64).reshape(-1, 2)
    if not len(begin):
        return None
    path, taken = _dijkstra(grid, begin, goal, _DY, _DX)
    if stats is not None:
        stats["expanded"] = stats.get("expanded", 0) + int(taken)
    if not len(path):
        return None
    return [(int(index) // nx, int(index) % nx) for index in path]


@njit(cache=True)
def _widest(room, starts, goal, dy_of, dx_of):
    """-> (the cells of the widest way from a start to the first goal reached, as flat indexes from the start; the
    number of cells taken off the heap). The heap is ordered by the narrowest cell of the way so far (widest first),
    then by its length. Start and goal cells do not narrow a way; a diagonal step is as wide as the narrower of the
    two cells beside it (no squeezing through a corner)."""
    ny, nx = room.shape
    size = ny * nx
    wide = np.full(size, -np.inf, dtype=np.float64)
    far = np.full(size, np.inf, dtype=np.float64)
    prev = np.full(size, -1, dtype=np.int64)
    done = np.zeros(size, dtype=np.uint8)
    is_start = np.zeros(size, dtype=np.uint8)
    heap = [(0.0, 0.0, np.int64(0))]
    heap.pop()
    for number in range(starts.shape[0]):
        index = np.int64(starts[number, 0]) * nx + np.int64(starts[number, 1])
        if is_start[index] == 0:
            is_start[index] = 1
            wide[index] = np.inf
            far[index] = 0.0
            heapq.heappush(heap, (-np.inf, 0.0, index))
    found = np.int64(-1)
    taken = 0
    while len(heap) > 0:
        _key, length, index = heapq.heappop(heap)
        if done[index] != 0:
            continue
        done[index] = 1
        taken += 1
        iy = index // nx
        ix = index - iy * nx
        if goal[iy, ix] != 0 and is_start[index] == 0:
            found = index
            break
        here = wide[index]
        for move in range(8):
            jy = iy + dy_of[move]
            jx = ix + dx_of[move]
            if jy < 0 or jy >= ny or jx < 0 or jx >= nx:
                continue
            other = jy * nx + jx
            if done[other] != 0:
                continue
            through = np.float64(room[jy, jx])
            if goal[jy, jx] != 0:
                through = np.inf                           # an end does not narrow the way
            elif through == -np.inf:
                continue                                  # no cell of this search
            step = 1.0
            if dy_of[move] != 0 and dx_of[move] != 0:
                beside = min(np.float64(room[iy, jx]), np.float64(room[jy, ix]))
                if beside == -np.inf:
                    continue
                through = min(through, beside)
                step = 1.4142135623730951
            narrowest = min(here, through)
            there = length + step
            if narrowest > wide[other] + 1e-9 or (narrowest > wide[other] - 1e-9 and there < far[other] - 1e-9):
                wide[other] = narrowest
                far[other] = there
                prev[other] = index
                heapq.heappush(heap, (-narrowest, there, other))
    if found < 0:
        return np.empty(0, dtype=np.int64), taken, -np.inf
    count = 0
    index = found
    while index >= 0:
        count += 1
        index = prev[index]
    path = np.empty(count, dtype=np.int64)
    index = found
    while index >= 0:
        count -= 1
        path[count] = index
        index = prev[index]
    return path, taken, wide[found]


def widest_path(room: np.ndarray, starts: Sequence[Cell], goals: Sequence[Cell], stats: Optional[dict] = None) -> Optional[dict]:
    """The way from any start cell to a goal cell whose narrowest cell is as wide as can be (module text), or None
    when no goal can be reached at all. `stats` gets `expanded`."""
    if not len(starts) or not len(goals):
        return None
    grid = np.ascontiguousarray(room, dtype=np.float32)
    ny, nx = grid.shape
    begin_cells = sorted({(int(iy), int(ix)) for iy, ix in starts if 0 <= iy < ny and 0 <= ix < nx})
    begin_set = set(begin_cells)
    goal_cells = [(int(iy), int(ix)) for iy, ix in goals if 0 <= iy < ny and 0 <= ix < nx and (int(iy), int(ix)) not in begin_set]
    if not begin_cells or not goal_cells:
        return None
    goal = np.zeros((ny, nx), dtype=np.uint8)
    for iy, ix in goal_cells:
        goal[iy, ix] = 1
    begin = np.array(begin_cells, dtype=np.int64).reshape(-1, 2)
    path, taken, bottleneck = _widest(grid, begin, goal, _DY, _DX)
    if stats is not None:
        stats["expanded"] = stats.get("expanded", 0) + int(taken)
    if not len(path):
        return None
    cells = [(int(index) // nx, int(index) % nx) for index in path]
    least, at = float("inf"), None
    for iy, ix in cells[1:-1]:                            # the two ends do not narrow the way
        value = float(grid[iy, ix])
        if value < least:
            least, at = value, (iy, ix)
    # (the search's own figure counts the cells beside a diagonal step as well: it is the one that is reported)
    return {"path": cells, "bottleneck": float(bottleneck), "at": at}
