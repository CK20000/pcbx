"""
pcbx.route.search - the multi-layer search of the own router (task B-301).

    path = find_path(passable, via_ok, sources, targets, layer_cost=..., via_cost=..., prefer=...)
        passable   uint8 [layers, ny, nx] from pcbx.route.grid.Fields.passable: where the centre line may run
        via_ok     uint8 [ny, nx] from Fields.via_ok / ViaField.ok: where a through via may be
        sources    [(layer, iy, ix), ...] cells of the copper the connection starts from
        targets    [(layer, iy, ix), ...] cells of the copper it has to reach
        -> int32 [n, 3] (layer, iy, ix) from a source to a target, or None
    pieces = polyline(path)      -> [("track", layer, [(iy, ix), ...corner cells...]) | ("via", (iy, ix), layer_a, layer_b)]

The search runs with margin 0 (HR-TOOL-01, CASE-010): it adds nothing to the limits the fields were asked with. It
only proposes: the caller turns the path into tracks and vias and gives them to pcbx.route.exact before anything
is written.

A* over (layer, iy, ix): eight directions on a layer, a via to any other layer where `via_ok` allows one. The
estimate of what is left is the eight-direction walk to the NEAREST target cell (computed once per search): with the
pads of a net far apart the search still runs towards one of them instead of flooding the board. A diagonal
step needs both cells beside it free (no squeezing through a corner). Costs: the length in cells times the cost of
the layer, more across the preferred direction of a layer, `turn_cost` for a change of direction, `via_cost` per
via. Source and target cells are open whatever the fields say - a pad is where a connection has to start; the exact
check judges the piece that leaves it. The kernel is compiled by numba on first use and cached beside this file.
"""
from __future__ import annotations

from typing import List, Optional, Sequence, Tuple

import numpy as np
from numba import njit

SQRT2 = 1.4142135623730951
MOVES = np.array([[0, 1], [1, 1], [1, 0], [1, -1], [0, -1], [-1, -1], [-1, 0], [-1, 1]], dtype=np.int32)   # (dy, dx)


@njit(cache=True)
def _push(heap_key, heap_node, size, key, node):
    index = size
    heap_key[index] = key
    heap_node[index] = node
    while index > 0:
        parent = (index - 1) // 2
        if heap_key[parent] <= heap_key[index]:
            break
        heap_key[parent], heap_key[index] = heap_key[index], heap_key[parent]
        heap_node[parent], heap_node[index] = heap_node[index], heap_node[parent]
        index = parent
    return size + 1


@njit(cache=True)
def _pop(heap_key, heap_node, size):
    key, node = heap_key[0], heap_node[0]
    size -= 1
    heap_key[0] = heap_key[size]
    heap_node[0] = heap_node[size]
    index = 0
    while True:
        left = 2 * index + 1
        if left >= size:
            break
        right = left + 1
        small = left
        if right < size and heap_key[right] < heap_key[left]:
            small = right
        if heap_key[index] <= heap_key[small]:
            break
        heap_key[small], heap_key[index] = heap_key[index], heap_key[small]
        heap_node[small], heap_node[index] = heap_node[index], heap_node[small]
        index = small
    return key, node, size


@njit(cache=True)
def _to_nearest_target(target):
    """float32 [ny, nx]: the length in cells of the shortest eight-direction walk from a cell to the nearest target
    cell on any layer, obstacles ignored (two passes with the steps 1 and sqrt 2: exact for that walk). No route is
    shorter, so it is an admissible estimate of what is left - also when the targets lie far apart, where the
    distance to the box round all of them is 0 over most of the board and the search floods it."""
    layers, ny, nx = target.shape
    far = np.float32(1.0e9)
    left = np.full((ny, nx), far, dtype=np.float32)
    any_target = False
    for layer in range(layers):
        for iy in range(ny):
            for ix in range(nx):
                if target[layer, iy, ix]:
                    left[iy, ix] = 0.0
                    any_target = True
    if not any_target:
        return left, False
    diagonal = np.float32(SQRT2)
    for iy in range(ny):
        for ix in range(nx):
            value = left[iy, ix]
            if iy > 0:
                value = min(value, left[iy - 1, ix] + 1.0)
                if ix > 0:
                    value = min(value, left[iy - 1, ix - 1] + diagonal)
                if ix < nx - 1:
                    value = min(value, left[iy - 1, ix + 1] + diagonal)
            if ix > 0:
                value = min(value, left[iy, ix - 1] + 1.0)
            left[iy, ix] = value
    for iy in range(ny - 1, -1, -1):
        for ix in range(nx - 1, -1, -1):
            value = left[iy, ix]
            if iy < ny - 1:
                value = min(value, left[iy + 1, ix] + 1.0)
                if ix > 0:
                    value = min(value, left[iy + 1, ix - 1] + diagonal)
                if ix < nx - 1:
                    value = min(value, left[iy + 1, ix + 1] + diagonal)
            if ix < nx - 1:
                value = min(value, left[iy, ix + 1] + 1.0)
            left[iy, ix] = value
    return left, True


@njit(cache=True)
def _astar(passable, via_ok, sources, target, layer_cost, via_cost, prefer, across_cost, turn_cost, moves, max_nodes):
    layers, ny, nx = passable.shape
    plane = ny * nx
    total = layers * plane
    cost = np.full(total, np.inf, dtype=np.float32)
    parent = np.full(total, -1, dtype=np.int32)
    came = np.full(total, -1, dtype=np.int8)
    closed = np.zeros(total, dtype=np.uint8)
    # the walk to the nearest target cell on the cheapest layer: an admissible estimate of what is left
    left, any_target = _to_nearest_target(target)
    if not any_target:
        return np.zeros((0, 3), dtype=np.int32), 0
    cheapest = layer_cost[0]
    for layer in range(1, layers):
        if layer_cost[layer] < cheapest:
            cheapest = layer_cost[layer]
    # room for every source cell at once: the sources are pushed without a look at the capacity (a net with large
    # pads and a long trunk has more than 65 536 of them - public_motormonster Vdrive, 2026-12-01: access violation)
    capacity = max(1 << 16, 2 * sources.shape[0] + 16)
    heap_key = np.empty(capacity, dtype=np.float64)
    heap_node = np.empty(capacity, dtype=np.int64)
    size = 0
    for index in range(sources.shape[0]):
        layer, iy, ix = sources[index, 0], sources[index, 1], sources[index, 2]
        if layer < 0 or layer >= layers or iy < 0 or iy >= ny or ix < 0 or ix >= nx:
            continue                                      # a cell outside the arrays is no source (the kernel has no bounds check)
        node = (layer * ny + iy) * nx + ix
        if cost[node] > 0.0:
            cost[node] = 0.0
            estimate = left[iy, ix] * cheapest
            size = _push(heap_key, heap_node, size, estimate, node)
    expanded = 0
    found = -1
    while size > 0:
        key, node, size = _pop(heap_key, heap_node, size)
        if closed[node]:
            continue
        closed[node] = 1
        layer = node // plane
        rest = node - layer * plane
        iy = rest // nx
        ix = rest - iy * nx
        if target[layer, iy, ix]:
            found = node
            break
        expanded += 1
        if max_nodes > 0 and expanded > max_nodes:
            break
        here = cost[node]
        last = came[node]
        scale = layer_cost[layer]
        for move in range(8):
            dy, dx = moves[move, 0], moves[move, 1]
            jy, jx = iy + dy, ix + dx
            if jy < 0 or jy >= ny or jx < 0 or jx >= nx:
                continue
            if not passable[layer, jy, jx] and not target[layer, jy, jx]:
                continue
            step = 1.0
            if dy != 0 and dx != 0:
                if not passable[layer, iy, jx] or not passable[layer, jy, ix]:
                    continue
                step = SQRT2
            if prefer[layer] == 1 and dy != 0:
                step *= 1.0 + (across_cost if dx == 0 else 0.5 * across_cost)
            elif prefer[layer] == 2 and dx != 0:
                step *= 1.0 + (across_cost if dy == 0 else 0.5 * across_cost)
            new = here + step * scale
            if last >= 0 and last != move:
                new += turn_cost
            other = (layer * ny + jy) * nx + jx
            if new < cost[other] and not closed[other]:
                cost[other] = new
                parent[other] = node
                came[other] = move
                estimate = left[jy, jx] * cheapest
                if size + 1 >= capacity:
                    capacity *= 2
                    bigger_key = np.empty(capacity, dtype=np.float64)
                    bigger_node = np.empty(capacity, dtype=np.int64)
                    bigger_key[:size] = heap_key[:size]
                    bigger_node[:size] = heap_node[:size]
                    heap_key, heap_node = bigger_key, bigger_node
                size = _push(heap_key, heap_node, size, new + estimate, other)
        if via_ok[iy, ix]:
            for other_layer in range(layers):
                if other_layer == layer:
                    continue
                if not passable[other_layer, iy, ix] and not target[other_layer, iy, ix]:
                    continue
                other = (other_layer * ny + iy) * nx + ix
                new = here + via_cost
                if new < cost[other] and not closed[other]:
                    cost[other] = new
                    parent[other] = node
                    came[other] = -1
                    estimate = left[iy, ix] * cheapest
                    if size + 1 >= capacity:
                        capacity *= 2
                        bigger_key = np.empty(capacity, dtype=np.float64)
                        bigger_node = np.empty(capacity, dtype=np.int64)
                        bigger_key[:size] = heap_key[:size]
                        bigger_node[:size] = heap_node[:size]
                        heap_key, heap_node = bigger_key, bigger_node
                    size = _push(heap_key, heap_node, size, new + estimate, other)
    if found < 0:
        return np.zeros((0, 3), dtype=np.int32), expanded
    length = 0
    node = found
    while node >= 0:
        length += 1
        node = parent[node]
    path = np.zeros((length, 3), dtype=np.int32)
    node = found
    index = length - 1
    while node >= 0:
        layer = node // plane
        rest = node - layer * plane
        path[index, 0] = layer
        path[index, 1] = rest // nx
        path[index, 2] = rest - (rest // nx) * nx
        index -= 1
        node = parent[node]
    return path, expanded


def find_path(passable: np.ndarray, via_ok: np.ndarray, sources: Sequence[Tuple[int, int, int]],
              targets: Sequence[Tuple[int, int, int]], layer_cost: Optional[Sequence[float]] = None, via_cost: float = 20.0,
              prefer: Optional[Sequence[int]] = None, across_cost: float = 0.0, turn_cost: float = 0.3,
              margin_cells: int = 80, max_nodes: int = 0, stats: Optional[dict] = None) -> Optional[np.ndarray]:
    """The cheapest path from any source cell to any target cell, or None. The search first stays in the box of
    the sources and targets grown by `margin_cells`, then takes the whole grid."""
    if not len(sources) or not len(targets):
        return None
    layers, ny, nx = passable.shape
    source_cells = np.asarray(sources, dtype=np.int32).reshape(-1, 3)
    target_cells = np.asarray(targets, dtype=np.int32).reshape(-1, 3)
    costs = np.ones(layers, dtype=np.float32) if layer_cost is None else np.asarray(layer_cost, dtype=np.float32)
    wishes = np.zeros(layers, dtype=np.int8) if prefer is None else np.asarray(prefer, dtype=np.int8)
    both = np.vstack([source_cells, target_cells])
    windows = []
    if margin_cells > 0:
        y0, y1 = max(0, int(both[:, 1].min()) - margin_cells), min(ny, int(both[:, 1].max()) + margin_cells + 1)
        x0, x1 = max(0, int(both[:, 2].min()) - margin_cells), min(nx, int(both[:, 2].max()) + margin_cells + 1)
        if (y1 - y0) * (x1 - x0) < 0.7 * ny * nx:
            windows.append((y0, y1, x0, x1))
    windows.append((0, ny, 0, nx))
    for y0, y1, x0, x1 in windows:
        free = np.ascontiguousarray(passable[:, y0:y1, x0:x1])
        vias = np.ascontiguousarray(via_ok[y0:y1, x0:x1])
        goal = np.zeros(free.shape, dtype=np.uint8)
        shift = np.array([0, y0, x0], dtype=np.int32)
        inside = target_cells - shift
        # a cell outside the arrays is no target (a negative index would mark a cell on the other side of the grid)
        inside = inside[(inside[:, 0] >= 0) & (inside[:, 0] < layers) & (inside[:, 1] >= 0) & (inside[:, 1] < y1 - y0)
                        & (inside[:, 2] >= 0) & (inside[:, 2] < x1 - x0)]
        goal[inside[:, 0], inside[:, 1], inside[:, 2]] = 1
        start = np.ascontiguousarray(source_cells - shift)
        path, expanded = _astar(free, vias, start, goal, costs, np.float32(via_cost), wishes, np.float32(across_cost),
                                np.float32(turn_cost), MOVES, int(max_nodes))
        if stats is not None:
            stats["expanded"] = stats.get("expanded", 0) + int(expanded)
            # (B-356's plain lines) did THIS search end at `max_nodes` and not at the end of what it can reach? The last
            # search of a call is the one that decides - the whole grid, where the box found nothing
            stats["gave_up"] = bool(max_nodes > 0 and int(expanded) > int(max_nodes) and not len(path))
        if len(path):
            return path + shift
    return None


def polyline(path: np.ndarray) -> List[tuple]:
    """The path as pieces: ("track", layer, [(iy, ix), ...]) with only the corner cells kept, and
    ("via", (iy, ix), layer_from, layer_to) where the layer changes."""
    pieces: List[tuple] = []
    if path is None or len(path) == 0:
        return pieces
    run: List[Tuple[int, int]] = [(int(path[0][1]), int(path[0][2]))]
    layer = int(path[0][0])
    for index in range(1, len(path)):
        new_layer, iy, ix = int(path[index][0]), int(path[index][1]), int(path[index][2])
        if new_layer != layer:
            if len(run) > 1:
                pieces.append(("track", layer, _corners(run)))
            pieces.append(("via", (iy, ix), layer, new_layer))
            layer, run = new_layer, [(iy, ix)]
        else:
            run.append((iy, ix))
    if len(run) > 1:
        pieces.append(("track", layer, _corners(run)))
    return pieces


def _corners(cells: List[Tuple[int, int]]) -> List[Tuple[int, int]]:
    kept = [cells[0]]
    for index in range(1, len(cells) - 1):
        before = (cells[index][0] - cells[index - 1][0], cells[index][1] - cells[index - 1][1])
        after = (cells[index + 1][0] - cells[index][0], cells[index + 1][1] - cells[index][1])
        if before != after:
            kept.append(cells[index])
    kept.append(cells[-1])
    return kept
