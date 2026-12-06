"""
pcbx.route.topology - the order of a fan-out at its two ends, checked before any geometric search (CASE-006).

    order_conflicts(ends_a, ends_b) -> [(net, net), ...]     the pairs that must cross
    layer_changes(conflicts) -> [net, ...]                   a small set of nets that, moved to another layer, removes
                                                             every crossing
    row_order(points) -> [name, ...]                         names of points in their order along the row they form

A dense fan-out (a bus from an MCU to a connector, SPI4 of the H743) fails on pin order, not on space: two nets
whose order at one end is the reverse of their order at the other end cross on a single layer whatever the room.
`ends_a` and `ends_b` give the nets in their order along each end: a sequence of names, or {name: position}.
"""
from __future__ import annotations

import math
from typing import Dict, List, Mapping, Sequence, Tuple, Union

Order = Union[Sequence[str], Mapping[str, float]]


def _rank(ends: Order) -> Dict[str, float]:
    if isinstance(ends, Mapping):
        return {str(name): float(value) for name, value in ends.items()}
    return {str(name): float(index) for index, name in enumerate(ends)}


def order_conflicts(ends_a: Order, ends_b: Order) -> List[Tuple[str, str]]:
    """The pairs of nets whose order at end A is the reverse of their order at end B. Nets that are at one end
    only are ignored. Four nets in reversed order give all six pairs; the same order gives none."""
    first, second = _rank(ends_a), _rank(ends_b)
    names = [name for name in first if name in second]
    names.sort(key=lambda name: (first[name], name))
    pairs = []
    for index, one in enumerate(names):
        for other in names[index + 1:]:
            if first[one] == first[other] or second[one] == second[other]:
                continue
            if (first[one] - first[other]) * (second[one] - second[other]) < 0:
                pairs.append((one, other))
    return pairs


def layer_changes(conflicts: Sequence[Tuple[str, str]]) -> List[str]:
    """Nets to move to another layer so that no crossing pair stays on one layer: the net in most pairs first
    (a greedy cover - small, not proven smallest)."""
    left = [tuple(pair) for pair in conflicts]
    chosen: List[str] = []
    while left:
        count: Dict[str, int] = {}
        for one, other in left:
            count[one] = count.get(one, 0) + 1
            count[other] = count.get(other, 0) + 1
        worst = max(sorted(count), key=lambda name: count[name])
        chosen.append(worst)
        left = [pair for pair in left if worst not in pair]
    return chosen


def row_order(points: Mapping[str, Tuple[float, float]]) -> List[str]:
    """The names of the points in their order along the straight line that fits them best (the row of pads of one
    end of a fan-out). The direction is the one in which x grows, or y for a vertical row."""
    names = sorted(points)
    if len(names) < 2:
        return names
    mean_x = sum(points[name][0] for name in names) / len(names)
    mean_y = sum(points[name][1] for name in names) / len(names)
    sxx = sum((points[name][0] - mean_x) ** 2 for name in names)
    syy = sum((points[name][1] - mean_y) ** 2 for name in names)
    sxy = sum((points[name][0] - mean_x) * (points[name][1] - mean_y) for name in names)
    angle = 0.5 * math.atan2(2.0 * sxy, sxx - syy)
    ux, uy = math.cos(angle), math.sin(angle)
    if ux < -1e-9 or (abs(ux) <= 1e-9 and uy < 0):
        ux, uy = -ux, -uy
    return sorted(names, key=lambda name: ((points[name][0] - mean_x) * ux + (points[name][1] - mean_y) * uy, name))
