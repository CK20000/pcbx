"""
pcbx.place.measure - the measure of the block loop, kept between two tries (task B-504R).

    fields = Kept(board, classes, rules, layer_plan, cell_mm=1.0, blocks=None)      # pcbx.congestion.Congestion, once
    fields.again()                                                                  # ... of the board as it stands NOW
    fields.sites()                                                                  # what a measure keeps of it

After every try of a block the loop asks pcbx.congestion how many via sites are left and which pads have none
(pcbx.place.loop.Measure, HR-METHOD-06). A fresh Congestion draws the whole board on its raster and takes, for
every raster point and every layer, the distance to the nearest copper; then it lays every connection on the grid
twice. Measured on video_4layer (312 x 107 mm, 4 layers, 5.6 million raster points a layer) with twelve parts on the
board: 21 s a measure - 7 s the raster, 14 s the connections, nearly all of them in the search for a way round an
obstacle, cell by cell in Python - and the loop measures two or three times per block. With 0.8 of its time limit
gone the loop gave the measure up; 31 of the 36 blocks of that board were placed without it (B-504, D-208).

`Kept` is a Congestion that gives THE SAME NUMBERS as a fresh one of the same board - every array, cell for cell,
every list, the cost to the last bit - and is cheap after the first time:

  the raster    is kept. `again()` looks at what changed since the last time - the pose of every footprint, the
                tracks and the vias - and draws only the cells a change can reach, by Congestion's own code
                (`_what_lies_there`) run on a window of the grid. Why that is the same raster: every mask of the
                estimate is a threshold on a distance (to copper, to a hole, to the edge, into a supply region), and
                the largest of those distances is `margin`. A point farther than `margin` from everything that
                changed keeps its masks; a point of a window that is farther than `margin` from the window's rim sees
                within the window everything nearer than `margin`, so the distance it finds there is the true one
                wherever the true one is below its threshold, and not below it wherever the true one is not. The
                window is therefore the changed boxes grown by `margin` twice: the inner part (grown once) is written
                back, the rim is thrown away. The raster points of a window are the points of the whole raster (the
                same coordinates, bit for bit: slices of `xs` and `ys`).
  the frame     is looked at every time: the numbers of the rules, the grid, the layers, every zone, the outline, the
                copper drawings, the list of the footprints. When any of it is not what it was, everything is drawn
                again, as a fresh Congestion does.
  the ways      of the connections are laid by Congestion's own `_route`, in its order, twice. What it asks for every
                connection - the prices of the borders in its box (`_prices`), the least loaded way with at most two
                bends (`_best_way`), the search for a way round an obstacle (`_search`) - is the same arithmetic,
                the same sums in the same order, the same heap order, compiled by numba (as pcbx.route.search is,
                DECISIONS.md D-002): on video_4layer nearly every connection needs the search, 1 100 searches a measure.
  the rest      (`_capacity`, `_demand`, `_judge`) is Congestion's own code, run again in full.

Nothing of pcbx.congestion is changed, and nothing here knows a board by name. The proof is a comparison, not this
text: pcbx/tests/test_place_measure.py moves parts, lays and lifts tracks and vias, and compares every array with a
fresh Congestion each time; tmp/builder-c/b504r/rows_measure.py does it after every try of every block of the place
rows.
"""
from __future__ import annotations

import copy
import math
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np
from numba import njit
from scipy import ndimage

from .. import congestion

Box = Tuple[float, float, float, float]
Cells = Tuple[int, int, int, int]              # x_low, x_high, y_low, y_high: columns and rows, the high ends excluded

FULL_SHARE = 0.6                               # windows that cover this share of the grid: draw everything instead
TOL = 1e-12                                    # the tolerance of Congestion._search (the same number, the same places)


class Sites:
    """What a measure keeps of the estimate (pcbx.place.loop.Loop._regions asks it): the grid and the via sites of
    every cell as they were at that measure. `via_capacity` is the array of that measure - `Kept.again()` makes a
    new one and leaves this one as it is."""
    __slots__ = ("x0", "y0", "nx", "ny", "cell", "on_board", "via_capacity")

    def __init__(self, fields):
        self.x0, self.y0, self.nx, self.ny, self.cell = fields.x0, fields.y0, fields.nx, fields.ny, fields.cell
        self.on_board, self.via_capacity = fields.on_board, fields.via_capacity


# ---------------------------------------------------------------------- the search, compiled
SPAN = 1 << 16                                 # a grid is narrower and lower than this (a cell is a millimetre)


@njit(cache=True)
def _cheapest(price_x, price_y, start_x, start_y, goal_x, goal_y, step_cost):
    """Congestion._search on its two price arrays, step for step: -> (found, what the goal cost, the cells of the
    way from the start to the goal as x and y). The heap holds what the search holds, (spent, steps, (x, y)), as
    two numbers: `spent`, and steps, x and y packed into one whole number that has their order. Every entry is
    unlike every other (a cell is pushed again only with a smaller sum), so the order they leave any heap in is
    the order of their tuples."""
    height, width = price_x.shape
    best = np.full((height, width), np.inf)
    come = np.full((height, width), -1, dtype=np.int64)                 # the cell a cell was reached from: y * width + x
    room = 4 * height * width + 16
    spent = np.empty(room, dtype=np.float64)
    rest = np.empty(room, dtype=np.int64)                               # (steps * SPAN + x) * SPAN + y
    best[start_y, start_x] = 0.0
    spent[0] = 0.0
    rest[0] = start_x * SPAN + start_y
    size = 1
    while size > 0:
        now, packed = spent[0], rest[0]                                 # the smallest entry leaves the heap
        size -= 1
        if size > 0:
            last_spent, last_rest = spent[size], rest[size]
            index = 0
            while True:                                                 # the last entry sinks from the top
                child = 2 * index + 1
                if child >= size:
                    break
                other = child + 1
                if other < size and (spent[other] < spent[child] or (spent[other] == spent[child] and rest[other] < rest[child])):
                    child = other
                if spent[child] < last_spent or (spent[child] == last_spent and rest[child] < last_rest):
                    spent[index], rest[index] = spent[child], rest[child]
                    index = child
                else:
                    break
            spent[index], rest[index] = last_spent, last_rest
        y = packed % SPAN
        x = (packed // SPAN) % SPAN
        count = packed // (SPAN * SPAN)
        if x == goal_x and y == goal_y:
            break
        if now > best[y, x] + TOL:
            continue
        for direction in range(4):                                      # right, left, down, up: the order of the search
            if direction == 0:
                if x + 1 >= width:
                    continue
                other_x, other_y, step = x + 1, y, price_x[y, x]
            elif direction == 1:
                if x <= 0:
                    continue
                other_x, other_y, step = x - 1, y, price_x[y, x - 1]
            elif direction == 2:
                if y + 1 >= height:
                    continue
                other_x, other_y, step = x, y + 1, price_y[y, x]
            else:
                if y <= 0:
                    continue
                other_x, other_y, step = x, y - 1, price_y[y - 1, x]
            total = now + step + step_cost
            if total < best[other_y, other_x] - TOL:
                best[other_y, other_x] = total
                come[other_y, other_x] = y * width + x
                if size >= room:                                        # never met (a cell is reached at most four
                    more = 2 * room                                     # times): the heap grows rather than fails
                    grown_spent = np.empty(more, dtype=np.float64)
                    grown_rest = np.empty(more, dtype=np.int64)
                    grown_spent[:room] = spent
                    grown_rest[:room] = rest
                    spent, rest, room = grown_spent, grown_rest, more
                new_rest = ((count + 1) * SPAN + other_x) * SPAN + other_y
                index = size
                size += 1
                while index > 0:                                        # the new entry rises from the bottom
                    parent = (index - 1) // 2
                    if total < spent[parent] or (total == spent[parent] and new_rest < rest[parent]):
                        spent[index], rest[index] = spent[parent], rest[parent]
                        index = parent
                    else:
                        break
                spent[index], rest[index] = total, new_rest
    empty = np.empty(0, dtype=np.int64)
    if come[goal_y, goal_x] < 0 and not (goal_x == start_x and goal_y == start_y):
        return False, 0.0, empty, empty
    length = 1
    x, y = goal_x, goal_y
    while not (x == start_x and y == start_y):
        back = come[y, x]
        x, y = back % width, back // width
        length += 1
    way_x = np.empty(length, dtype=np.int64)
    way_y = np.empty(length, dtype=np.int64)
    x, y = goal_x, goal_y
    for index in range(length - 1, -1, -1):
        way_x[index], way_y[index] = x, y
        if index:
            back = come[y, x]
            x, y = back % width, back // width
    return True, best[goal_y, goal_x], way_x, way_y


@njit(cache=True)
def _price_fields(use_x, use_y, cap_x, cap_y, inside, own, cost, x_low, x_high, y_low, y_high, ax, ay, bx, by,
                  blocked, full, overfull_cost):
    """Congestion._prices (with Congestion._share in it) for the cells x_low .. x_high, y_low .. y_high: the price of
    every border as the nets of layer set `own` see it - the same sums, quotients and comparisons, cell by cell
    instead of array by array. `inside[outer, inner]`: the nets of set `inner` must stay inside set `outer`
    (`inside_of`, in its order). -> (price_x, price_y)."""
    height, width = y_high - y_low + 1, x_high - x_low + 1
    sets = use_x.shape[0]
    price_x = np.empty((height, width))
    price_y = np.empty((height, width))
    for row in range(height):
        y = y_low + row
        for column in range(width):
            x = x_low + column
            worst_x, worst_y, first = 0.0, 0.0, True
            for outer in range(sets):
                if not inside[outer, own]:
                    continue
                load_x, load_y = 0.0, 0.0
                for inner in range(sets):
                    if inside[outer, inner]:
                        load_x += use_x[inner, y, x]
                        load_y += use_y[inner, y, x]
                room_x, room_y = cap_x[outer, y, x], cap_y[outer, y, x]
                share_x = load_x / (room_x if room_x > blocked else blocked)
                share_y = load_y / (room_y if room_y > blocked else blocked)
                if first:
                    worst_x, worst_y, first = share_x, share_y, False
                else:
                    if share_x > worst_x:
                        worst_x = share_x
                    if share_y > worst_y:
                        worst_y = share_y
            room_x, room_y = cap_x[own, y, x], cap_y[own, y, x]
            after = worst_x + cost / (room_x if room_x > blocked else blocked)
            over = after - full
            price = after + overfull_cost * (over if over > 0.0 else 0.0)
            price_x[row, column] = price if price < 1e9 else 1e9
            after = worst_y + cost / (room_y if room_y > blocked else blocked)
            over = after - full
            price = after + overfull_cost * (over if over > 0.0 else 0.0)
            price_y[row, column] = price if price < 1e9 else 1e9
    for end in range(2):                                    # the four borders of an end cell cost nothing
        x = (ax if end == 0 else bx) - x_low
        y = (ay if end == 0 else by) - y_low
        price_x[y, x] = 0.0
        price_y[y, x] = 0.0
        if x > 0:
            price_x[y, x - 1] = 0.0
        if y > 0:
            price_y[y - 1, x] = 0.0
    return price_x, price_y


@njit(cache=True)
def _simple_way(price_x, price_y, ax, ay, bx, by):
    """Congestion._best_way on its two price arrays (the two cells in the arrays' own coordinates): of every way with
    at most two bends the one that np.lexsort puts first - the smallest price rounded to six places, then the
    shortest, then the fewest bends, then the first. -> (which: below `width` the column of the middle run, else
    `width` + its row; the price as it is, not rounded)."""
    height, width = price_x.shape
    along_x = np.zeros((height, width))                     # along_x[y, k]: the borders left of column k in row y
    for y in range(height):
        total = 0.0
        for k in range(1, width):
            total = price_x[y, k - 1] if k == 1 else total + price_x[y, k - 1]
            along_x[y, k] = total
    along_y = np.zeros((height, width))
    for x in range(width):
        total = 0.0
        for k in range(1, height):
            total = price_y[k - 1, x] if k == 1 else total + price_y[k - 1, x]
            along_y[k, x] = total
    pick = -1
    best_round, best_total, best_length, best_bends = 0.0, 0.0, 0, 0
    for index in range(width + height):
        if index < width:                                   # along the row of a to column m, down it to the row of b
            m = index
            total = abs(along_x[ay, m] - along_x[ay, ax]) + abs(along_y[by, m] - along_y[ay, m]) \
                + abs(along_x[by, bx] - along_x[by, m])
            length = abs(m - ax) + abs(m - bx) + abs(ay - by)
            bends = (1 if m != ax else 0) + (1 if m != bx else 0) + (1 if ay != by else 0)
        else:                                               # down the column of a to row r, along it to the column of b
            r = index - width
            total = abs(along_y[r, ax] - along_y[ay, ax]) + abs(along_x[r, bx] - along_x[r, ax]) \
                + abs(along_y[by, bx] - along_y[r, bx])
            length = abs(r - ay) + abs(r - by) + abs(ax - bx)
            bends = (1 if r != ay else 0) + (1 if r != by else 0) + (1 if ax != bx else 0)
        rounded = np.rint(total * 1e6) / 1e6                # np.round(totals, 6)
        better = pick < 0
        if not better:
            if rounded != best_round:
                better = rounded < best_round
            elif length != best_length:
                better = length < best_length
            elif bends != best_bends:
                better = bends < best_bends
        if better:
            pick, best_round, best_total, best_length, best_bends = index, rounded, total, length, bends
    return pick, best_total


# ---------------------------------------------------------------------- the estimate that is kept
def _bounds(shapes) -> Optional[Box]:
    """The box of some shapes (None: none of them has an extent)."""
    boxes = [shape.bounds for shape in shapes if shape is not None and not shape.is_empty]
    if not boxes:
        return None
    return (min(box[0] for box in boxes), min(box[1] for box in boxes),
            max(box[2] for box in boxes), max(box[3] for box in boxes))


class Kept(congestion.Congestion):
    """pcbx.congestion.Congestion of a board that changes a little at a time: `again()` gives the estimate of the
    board as it stands now - the same numbers as a fresh Congestion (see the module text). What the last `again()`
    did is in `drawn`: {"windows": n, "cells": the cells drawn again, "everything": bool, "why": str}."""

    full_share = FULL_SHARE                    # windows that cover this share of the grid: everything is drawn instead

    def __init__(self, board, classes: Optional[dict], rules: Optional[dict], layer_plan: Optional[dict],
                 cell_mm: float = 1.0, blocks: Optional[dict] = None, limits: Optional[dict] = None,
                 supply_regions=True):
        self._given = (board, classes, rules, layer_plan, float(cell_mm), supply_regions)
        self._own_limits = limits or {}
        self.drawn = {"windows": 0, "cells": 0, "everything": True, "why": "the first time"}
        super().__init__(board, classes, rules, layer_plan, cell_mm=cell_mm, blocks=blocks, limits=limits,
                         supply_regions=supply_regions)
        self._seen = self._look(None)

    def same(self, board, classes, rules, layer_plan, cell_mm: float = 1.0, supply_regions=True) -> bool:
        """Was this estimate made of these very objects? (The loop asks before it calls `again()`.)"""
        given = self._given
        return (board is given[0] and classes is given[1] and rules is given[2] and layer_plan is given[3]
                and float(cell_mm) == given[4] and supply_regions == given[5])

    def sites(self) -> Sites:
        return Sites(self)

    # ------------------------------------------------------------------ the ways of the connections
    def _box(self, a, b, margin: int):
        """The cells of the box of two cells grown by `margin`, as Congestion._prices cuts it."""
        (ax, ay), (bx, by) = a, b
        return (max(min(ax, bx) - margin, 0), min(max(ax, bx) + margin, self.nx - 1),
                max(min(ay, by) - margin, 0), min(max(ay, by) + margin, self.ny - 1))

    def _fields(self, a, b, own: int, cost: float, margin: int):
        """Congestion._prices, compiled: (price_x, price_y, x_low, y_low)."""
        if getattr(self, "_inside_of", None) is not self.inside_of:         # a new list with every `_route`
            count = len(self.sets)
            inside = np.zeros((count, count), dtype=np.bool_)
            for outer, inner_sets in enumerate(self.inside_of):
                inside[outer, inner_sets] = True
            self._inside, self._inside_of = inside, self.inside_of
        x_low, x_high, y_low, y_high = self._box(a, b, margin)
        price_x, price_y = _price_fields(self.use_x, self.use_y, self.set_cap_x, self.set_cap_y, self._inside, own,
                                         float(cost), x_low, x_high, y_low, y_high, a[0], a[1], b[0], b[1],
                                         congestion.BLOCKED, congestion.FULL, congestion.OVERFULL_COST)
        return price_x, price_y, x_low, y_low

    def _best_way(self, a, b, own: int, cost: float):
        """Congestion._best_way, compiled: the least loaded way with at most two bends."""
        if a == b:
            return [a, b], 0.0
        price_x, price_y, x_low, y_low = self._fields(a, b, own, cost, congestion.DETOUR_CELLS)
        ax, ay, bx, by = a[0] - x_low, a[1] - y_low, b[0] - x_low, b[1] - y_low
        width = price_x.shape[1]
        pick, total = _simple_way(price_x, price_y, ax, ay, bx, by)
        if pick < width:
            path = [(ax, ay), (pick, ay), (pick, by), (bx, by)]
        else:
            path = [(ax, ay), (ax, pick - width), (bx, pick - width), (bx, by)]
        out = []
        for x, y in path:                     # drop the points that repeat (an L has one bend, a straight run none)
            point = (x + x_low, y + y_low)
            if not out or out[-1] != point:
                out.append(point)
        return (out if len(out) > 1 else [out[0], out[0]]), float(total)

    def _search(self, a, b, own: int, cost: float):
        """Congestion._search, compiled: the cheapest way from cell a to cell b with any number of bends."""
        price_x, price_y, x_low, y_low = self._fields(a, b, own, cost, congestion.SEARCH_CELLS)
        if max(price_x.shape) >= SPAN:                         # a grid of 65 km: the search as it is written there
            return congestion.Congestion._search(self, a, b, own, cost)
        found, total, way_x, way_y = _cheapest(price_x, price_y, a[0] - x_low, a[1] - y_low, b[0] - x_low, b[1] - y_low,
                                               congestion.STEP_COST)
        if not found:
            return None
        price = float(total) - congestion.STEP_COST * (len(way_x) - 1)
        return [(int(x) + x_low, int(y) + y_low) for x, y in zip(way_x, way_y)], price

    # ------------------------------------------------------------------ what stands on the board
    def _frame(self) -> Tuple[tuple, list]:
        """(key, the objects the key names): everything the raster is made of besides the footprints' poses, the
        tracks and the vias. When the key is not what it was, everything is drawn again. The objects are kept so
        that none of them can make room for another one with its number (`id`) while the key is in use."""
        board = self.board
        zones, alive = [], [board.outline, getattr(board, "root", None)]
        for zone in board.zones:
            fills = zone._read_fills() if getattr(zone, "node", None) is not None else getattr(zone, "_fills", None)
            alive += [zone, fills, zone.outline_pts]
            zones.append((id(zone), id(getattr(zone, "_fp", None)), zone.net, tuple(zone.layers),
                          repr(sorted(zone.keepout.items())) if zone.keepout is not None else None,
                          zone.clearance, zone.min_thickness, id(zone.outline_pts), len(zone.outline_pts or ()),
                          id(fills), bool(zone.teardrop)))
        drawings = []
        for drawing in board.copper_graphics:
            alive += [drawing, drawing.get("shape")]
            drawings.append((id(drawing), id(drawing.get("shape")), drawing.get("layer"), drawing.get("owner")))
        numbers = (self.width, self.clearance, self.via_diameter, self.via_drill, self.hole_to_copper,
                   self.hole_to_hole, self.edge, self.pitch, self.via_pitch)
        grid = (self.x0, self.y0, self.nx, self.ny, self.fine, self.step, tuple(self.layers), tuple(self.signal),
                tuple(sorted(self.role.items())),
                tuple(sorted((name, tuple(nets)) for name, nets in self.supply_planes.items())),
                tuple((number, net, id(zone)) for number, net, zone in self.regions), tuple(self.region_nets),
                tuple(self._region_width(net, self.layers[number]) for number, net, _zone in self.regions),
                self.region_rule)
        key = (id(board), tuple(id(fp) for fp in board.footprints), id(board.outline), tuple(zones), tuple(drawings),
               numbers, grid, id(getattr(board, "root", None)))
        return key, alive

    @staticmethod
    def _box_of(fp) -> Optional[Box]:
        """The box of everything a footprint draws on the raster where it stands: its pads, their holes, its own
        rule areas."""
        shapes = [pad.polygon() for pad in fp.pads]
        shapes += [pad.hole() for pad in fp.pads if pad.drill]
        shapes += [zone.outline for zone in getattr(fp, "zones", ())]
        return _bounds(shapes)

    def _look(self, before: Optional[dict]) -> dict:
        """What stands on the board now. `before`: what stood there the last time - what has not changed is taken
        from it as it is."""
        board = self.board
        parts = []
        old_parts = before["parts"] if before is not None and len(before["parts"]) == len(board.footprints) else None
        for number, fp in enumerate(board.footprints):
            pose = fp.pose
            old = old_parts[number] if old_parts is not None else None
            if old is not None and old[0] is fp and old[1] == pose:
                parts.append(old)
            else:
                parts.append((fp, pose, self._box_of(fp), bool(fp.moved)))
        tracks: Dict[int, tuple] = {}
        old_tracks = before["tracks"] if before is not None else {}
        for track in board.tracks:
            old = old_tracks.get(id(track))
            shape = track.shape
            if old is not None and old[0] is track and old[1] == track.layer and old[2] is shape:
                tracks[id(track)] = old
            else:
                tracks[id(track)] = (track, track.layer, shape, _bounds([shape]))
        vias: Dict[int, tuple] = {}
        old_vias = before["vias"] if before is not None else {}
        for via in board.vias:
            old = old_vias.get(id(via))
            shape, hole, layers = via.shape, via.hole(), tuple(via.layers)
            if old is not None and old[0] is via and old[1] == layers and old[2] is shape and old[3] is hole:
                vias[id(via)] = old
            else:
                vias[id(via)] = (via, layers, shape, hole, _bounds([shape, hole]))
        owned: Dict[str, List[Box]] = {}
        for drawing in board.copper_graphics:               # a footprint's own copper drawings: left out once it is moved
            owner, shape = drawing.get("owner"), drawing.get("shape")
            if owner is not None and shape is not None and not shape.is_empty:
                owned.setdefault(owner, []).append(shape.bounds)
        frame, alive = self._frame()
        return {"frame": frame, "alive": alive, "parts": parts, "tracks": tracks, "vias": vias, "owned": owned}

    def _changed(self, before: dict, now: dict) -> Optional[List[Box]]:
        """The boxes of everything that is drawn otherwise than the last time (None: draw everything)."""
        if before["frame"] != now["frame"] or len(before["parts"]) != len(now["parts"]):
            return None
        boxes: List[Optional[Box]] = []
        for old, new in zip(before["parts"], now["parts"]):
            if old is new:
                continue
            if old[0] is not new[0]:
                return None
            boxes += [old[2], new[2]]
            if old[3] != new[3]:                             # moved for the first time, or back where the file has it:
                boxes += now["owned"].get(new[0].ref, [])    # its copper drawings go, or come back
        for kind in ("tracks", "vias"):
            old_items, new_items = before[kind], now[kind]
            for key, old in old_items.items():
                new = new_items.get(key)
                if new is not old:
                    boxes.append(old[-1])
                    if new is not None:
                        boxes.append(new[-1])
            for key, new in new_items.items():
                if key not in old_items:
                    boxes.append(new[-1])
        return [box for box in boxes if box is not None]

    # ------------------------------------------------------------------ the windows
    def margin_mm(self) -> float:
        """The farthest a change of the board reaches into the masks of the raster: the largest distance any of
        them is a threshold on (see `Congestion._what_lies_there`), and three raster steps."""
        half = self.step / 2.0
        reach = [self.clearance + self.width / 2.0 + half,                                   # copper to a track
                 self.clearance + self.via_diameter / 2.0 + half,                            # copper to a via
                 max(self.hole_to_hole + self.via_drill / 2.0, self.hole_to_copper + self.via_diameter / 2.0) + half,
                 self.hole_to_copper + self.width / 2.0 + half,                              # a hole to a track
                 self.edge + self.via_diameter / 2.0 + half,                                 # the rim of a window is an
                 self.edge + self.width / 2.0 + half]                                        # edge to what is drawn in it
        for number, net, zone in self.regions:
            own = float(zone.clearance or 0.0)
            if self.region_rule == "literal":
                reach.append(float(zone.clearance or self.clearance) + self.via_diameter / 2.0 + half)
                continue
            antipad = self.via_diameter / 2.0 + max(own, self.clearance) + half
            width = self._region_width(net, self.layers[number]) or 0.0
            ring = antipad + width + float(zone.min_thickness or 0.0) + self.step            # measured a step short
            fill = max(own, self.clearance) + half                                           # what the fill leaves
            reach.append(ring + fill)
        return max(reach) + 3.0 * self.step

    def _cells(self, box: Box, grow: float) -> Optional[Cells]:
        """The cells a box grown by `grow` mm touches (None: none of the grid)."""
        cell = self.cell
        x_low = max(int(math.floor((box[0] - grow - self.x0) / cell)), 0)
        x_high = min(int(math.floor((box[2] + grow - self.x0) / cell)) + 1, self.nx)
        y_low = max(int(math.floor((box[1] - grow - self.y0) / cell)), 0)
        y_high = min(int(math.floor((box[3] + grow - self.y0) / cell)) + 1, self.ny)
        if x_low >= x_high or y_low >= y_high:
            return None
        return x_low, x_high, y_low, y_high

    def _joined(self, pieces: Sequence[Cells], apart: int) -> List[Cells]:
        """Cell boxes that lie within `apart` cells of each other become one box: every box grown by half of that is
        marked on the grid, what hangs together there is one group, and a group's box is the box of its members.
        (The boxes of two groups may still overlap; each is drawn by itself, from the board as it stands.)"""
        pieces = sorted(set(pieces))
        if len(pieces) < 2:
            return list(pieces)
        grow = (apart + 1) // 2
        marked = np.zeros((self.ny, self.nx), dtype=bool)
        for x_low, x_high, y_low, y_high in pieces:
            marked[max(y_low - grow, 0):y_high + grow, max(x_low - grow, 0):x_high + grow] = True
        groups, _count = ndimage.label(marked)
        boxes: Dict[int, Cells] = {}
        for x_low, x_high, y_low, y_high in pieces:
            group = int(groups[y_low, x_low])
            old = boxes.get(group)
            boxes[group] = (x_low, x_high, y_low, y_high) if old is None else \
                (min(old[0], x_low), max(old[1], x_high), min(old[2], y_low), max(old[3], y_high))
        return [boxes[group] for group in sorted(boxes)]

    def _draw_again(self, cells: Cells, rim: int) -> None:
        """Draw the cells of one box again: Congestion's own `_what_lies_there` on the box grown by `rim` cells -
        a copy of this object whose grid is that window - and the masks of the box itself written back."""
        x_low, x_high, y_low, y_high = cells
        fine = self.fine
        left, right = max(x_low - rim, 0), min(x_high + rim, self.nx)
        top, bottom = max(y_low - rim, 0), min(y_high + rim, self.ny)
        piece = copy.copy(self)
        piece.x0, piece.y0 = self.x0 + left * self.cell, self.y0 + top * self.cell
        piece.nx, piece.ny = right - left, bottom - top
        piece.xs, piece.ys = self.xs[left * fine:right * fine], self.ys[top * fine:bottom * fine]
        congestion.Congestion._what_lies_there(piece)
        rows = slice(y_low * fine, y_high * fine)
        columns = slice(x_low * fine, x_high * fine)
        rows_there = slice((y_low - top) * fine, (y_high - top) * fine)
        columns_there = slice((x_low - left) * fine, (x_high - left) * fine)
        self.via_free[rows, columns] = piece.via_free[rows_there, columns_there]
        self.free_track[:, rows, columns] = piece.free_track[:, rows_there, columns_there]
        for net, free in self.via_free_of.items():
            free[rows, columns] = piece.via_free_of[net][rows_there, columns_there]
        for net, free in self.via_free_through.items():
            free[rows, columns] = piece.via_free_through[net][rows_there, columns_there]

    # ------------------------------------------------------------------ the estimate again
    def again(self) -> "Kept":
        """The estimate of the board as it stands now (see the module text)."""
        self._limits(self._own_limits)
        self._grid()
        now = self._look(self._seen)
        boxes = self._changed(self._seen, now)
        margin = self.margin_mm()
        rim = int(math.ceil(margin / self.cell)) + 1
        pieces: List[Cells] = []
        why = ""
        if boxes is None:
            why = "the frame of the board is not what it was"
        else:
            found = [self._cells(box, margin) for box in boxes]
            pieces = self._joined([cells for cells in found if cells is not None], 2 * rim)
            covered = sum((min(cells[1] + rim, self.nx) - max(cells[0] - rim, 0))
                          * (min(cells[3] + rim, self.ny) - max(cells[2] - rim, 0)) for cells in pieces)
            if covered >= self.full_share * self.nx * self.ny:
                why = "what changed reaches most of the board"
        if why:
            self._what_lies_there()
            self.drawn = {"windows": 0, "cells": self.nx * self.ny, "everything": True, "why": why}
        else:
            for cells in pieces:
                self._draw_again(cells, rim)
            self.drawn = {"windows": len(pieces), "everything": False, "why": "",
                          "cells": sum((cells[1] - cells[0]) * (cells[3] - cells[2]) for cells in pieces)}
        self._seen = now
        self._capacity()
        self._demand()
        self._route()
        self._judge()
        return self
