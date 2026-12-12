"""
pcbx.power.planner - the SKELETONS of the power regions of one copper layer (F2-2, task B-202; the method:
knowledge/research/power_regions.md section 3, decision D-017 - skeleton first, width first, KiCad fills).

Nothing here knows a board. A rail brings
    its terminals   the places its region has to reach (vias, through-hole pads) as grid cells, each with the
                    current of what hangs on it, the copper group it belongs to and the radius of its own copper;
    its room        float32 [ny, nx]: the half width (mm) a corridor centred on a cell may have against everything
                    that is NOT a rail of this plan (pcbx.power.room.capacity; <= 0 closed, -inf no cell);
    its widths      width(amps) -> mm, the least width of copper that carries a current (IPC-2152, through the
                    rules engine); `floor`, the least width of any copper of it; `clearance` to the other rails;
                    `thin`, the thinnest piece the fill keeps (the last resort lays nothing thinner).

`Plan(step, rails).run()` gives every rail a TREE over its terminals, rooted in the terminal with the largest current:
  * WIDTH FIRST. A branch is as wide as the current through it needs - the sum of the terminals behind it, never
    above the rail's own current (what the judge reads at a neck is the smaller of the two sums on its sides, D-025:
    never more than this) - and a branch is only laid where that width FITS. A terminal is joined at a place from
    which the tree can take its current all the way back to the root; a branch never runs beside another branch of
    its rail that cannot take it (the two would grow together into one neck that carries both).
  * A NECK only at an end. Foreign copper stands close to many vias (under an IC every second via is another
    net's): up to `neck_mm` beyond half its own width from its terminal's centre a branch may be as narrow as the
    terminal's own copper, and so may the trunk at the root - the reach the CHECKER's measure carries_its_current
    grants an end (K-004: a via's pad and its spokes lie between it and the copper). More is joined on a neck only
    while the width the CURRENT itself asks for is there (small sinks side by side share their necks).
  * ONE SINK PER COPPER GROUP. Terminals that copper joins elsewhere (two vias of one pad, pads joined on another
    layer) are one sink: the first one joined brings the group's current, the others are covered at the least width.
  * RAILS TAKE TURNS. The rails are laid one after the other - the rail with the LONGEST WAY PER TERMINAL first
    (`order="long"`: its terminals lie far apart and few, so it needs a clear way across the layer; a rail of many
    terminals close together finds its way among the others and has copper elsewhere to fall back on). Measured on
    the owner's H743, six rails on one layer, 97 vias: long 95 joined and no copper group left without its rail,
    wide (the widest copper first) 95 and one group left, compact (the closest together first) 93 and two - the
    designer's own six regions hold 76. A terminal that finds no way
    looks again with the other rails' corridors open at a price; the branches in its way are taken up with all
    that hangs behind them, it is joined, and what was taken up is joined again - elsewhere. A place that was fought
    over costs more every time (`history`), a terminal may ask for this `rips_per_terminal` times and the plan
    `rips` times: the search ends, and the same input gives the same plan.
  * THE RESCUE. What stayed open after that asks once more, each terminal alone (`_rescue`): its way is laid THROUGH
    the corridors of the other rails - at the width its current asks for, then at the thinnest the fill keeps - and
    what was taken up looks for another way without taking anything up; a terminal that was taken up and found
    none may go through once itself. The step is kept only where fewer copper groups (then fewer terminals) are
    left without their rail than before; otherwise the plan goes back to what it was: the rescue can only make the
    plan better (`plan.rescued` steps kept; `rescue=False` leaves it out).
  * THE LAST RESORT. A terminal that found no way at the width its current asks for is joined all the same, by the
    WIDEST way there is to its tree - as narrow as that way is, down to the rail's least width: a region reaches
    every via its copper can reach at all (F2-2's own measure), and the piece that is too thin for its current is
    a NECK that is said (`necked`; the chain has `neck: True` and its widths) - on the way to the tree and, where the
    tree has no room for the current on top, on the way back to the root.
What cannot be joined even so stays open with a reason; the caller turns it into a cut (pcbx.power.room.throat).

    plan = Plan(step, rails, neck_mm=0.5, rips=64, rips_per_terminal=2, rip_cost=6.0)
    plan.run()
    plan.trees[i].chains()   [{"cells": [(iy, ix), ...] root side first, "amps", "half_mm", "neck"}]
    plan.trees[i].joined     {terminal index: the current it brought}
    plan.open                [(rail index, terminal index, reason)]
    plan.necked              [(rail index, terminal index)] joined by the last resort: narrower than their current asks
    plan.rips                how often branches were taken up
    plan.rescued             how many steps of the rescue were kept
"""
from __future__ import annotations

import math
from collections import deque
from typing import Callable, Dict, List, Optional, Sequence, Tuple

import numpy as np
from scipy import ndimage

from .search import cheapest_path, widest_path

Cell = Tuple[int, int]
EPS = 1e-6
NO_WAY = "no way to its tree at {width:g} mm"
NO_SLACK = "its tree passes it but cannot take its current back to the root"


class Terminal:
    """A place a rail's region has to reach. `amps`: the current of the copper group it belongs to (None: not known);
    `group`: what names that group (terminals of one group are joined by copper elsewhere); `radius`: of its own
    copper there, mm (the land of a via, half the smaller side of a pad)."""
    __slots__ = ("name", "cell", "at", "amps", "group", "radius")

    def __init__(self, name: str, cell: Cell, at: Tuple[float, float], amps: Optional[float] = None, group=None,
                 radius: float = 0.0):
        self.name, self.cell, self.at = name, (int(cell[0]), int(cell[1])), (float(at[0]), float(at[1]))
        self.amps = None if amps is None else float(amps)
        self.group = name if group is None else group
        self.radius = float(radius)


class Rail:
    """One supply net on the layer (module text)."""

    def __init__(self, net: str, terminals: Sequence[Terminal], room: np.ndarray, width: Callable[[float], float], floor: float,
                 clearance: float, amps: Optional[float] = None, thin: Optional[float] = None,
                 asked: Optional[Callable[[float], float]] = None):
        self.net = net
        self.terminals = list(terminals)
        self.room = np.ascontiguousarray(room, dtype=np.float32)
        self.floor = float(floor)
        # the thinnest copper the last resort may lay: what the FILL keeps (a zone is no track - the least width of
        # the net's conductors does not bind its fill); the rail's least width where none is given
        self.thin = min(float(thin), self.floor) if thin else self.floor
        self.clearance = float(clearance)
        self.amps = float(amps) if amps else None
        self._width = width
        self._half: Dict[float, float] = {}
        self._least: Dict[float, float] = {}
        # F2-3 (B-203, D-025): TWO WIDTHS. `width(amps)` is what a piece is DRAWN with (the rules engine: IPC-2152,
        # never below the project's least width for the net's conductors - `half`, `least`: what the planner lays,
        # unchanged); `asked(amps)` is what the CURRENT ALONE asks for - what a neck is JUDGED against and reported
        # with. Without `asked` the drawn width is the asked one, as it was
        self._asked_of = asked
        self._asked: Dict[float, float] = {}

    def half(self, amps: float) -> float:
        """Half the width (mm) of copper of this rail that carries `amps` - never below half the least width."""
        key = round(max(0.0, float(amps or 0.0)), 6)
        if self.amps is not None:
            key = min(key, round(self.amps, 6))
        if key not in self._half:
            self._half[key] = max(float(self._width(key)) if key > 0.0 else 0.0, self.floor) / 2.0
        return self._half[key]

    def least(self, amps: float) -> float:
        """Half the width (mm) the CURRENT asks for (IPC-2152 alone, without the least width of the rail's copper):
        what a neck has to have at the very least."""
        key = round(max(0.0, float(amps or 0.0)), 6)
        if self.amps is not None:
            key = min(key, round(self.amps, 6))
        if key not in self._least:
            self._least[key] = (float(self._width(key)) if key > 0.0 else 0.0) / 2.0
        return self._least[key]

    def asked(self, amps: float) -> float:
        """The width (mm) the CURRENT asks for (IPC-2152 through the rules engine, D-025; 0 for no current; never more
        than the rail's own current asks) - what a neck is judged against: without the least width of the net's
        conductors, which is a rule for tracks. Nothing is drawn by it."""
        key = round(max(0.0, float(amps or 0.0)), 6)
        if self.amps is not None:
            key = min(key, round(self.amps, 6))
        if key not in self._asked:
            self._asked[key] = float((self._asked_of or self._width)(key)) if key > 0.0 else 0.0
        return self._asked[key]


class Tree:
    """The skeleton of one rail: cells with a way back to the root."""

    def __init__(self, rail: Rail):
        self.rail = rail
        self.root: Optional[int] = None                   # the index of the root terminal
        self.parent: Dict[Cell, Optional[Cell]] = {}      # cell -> the next cell towards the root (None: the root's cell)
        self.flow: Dict[Cell, float] = {}                 # cell -> A of the terminals behind it (the cell itself included)
        self.narrow: Dict[Cell, float] = {}               # a neck: cell -> the half width (mm) that fits there
        self.order: List[Cell] = []                       # the cells, every parent before its children
        self.at: Dict[Cell, List[int]] = {}               # cell -> the terminals joined there
        self.joined: Dict[int, float] = {}                # terminal -> the current it brought (0: its group was there already)
        self.brought: Dict[object, int] = {}              # copper group -> the terminal that brought its current

    def copy(self) -> "Tree":
        """The tree as it stands, to come back to (the rail itself is shared)."""
        twin = Tree(self.rail)
        twin.root = self.root
        twin.parent, twin.flow, twin.narrow = dict(self.parent), dict(self.flow), dict(self.narrow)
        twin.order = list(self.order)
        twin.at = {cell: list(indices) for cell, indices in self.at.items()}
        twin.joined, twin.brought = dict(self.joined), dict(self.brought)
        return twin

    # ------------------------------------------------------------------ reading
    def kids(self) -> Dict[Cell, List[Cell]]:
        out: Dict[Cell, List[Cell]] = {}
        for cell in self.order:
            parent = self.parent[cell]
            if parent is not None:
                out.setdefault(parent, []).append(cell)
        return out

    def carried(self, cell: Cell) -> float:
        """The current (A) through the piece from this cell to its parent - never above the rail's own."""
        flow = self.flow[cell]
        return flow if self.rail.amps is None else min(flow, self.rail.amps)

    def half(self, cell: Cell) -> float:
        """Half the width (mm) of the copper at a cell."""
        if cell in self.narrow:
            return self.narrow[cell]
        return self.rail.half(self.carried(cell))

    def chains(self) -> List[dict]:
        """The tree as pieces of one width: [{"cells", "amps", "half_mm", "neck"}], each from the root's side on; a
        piece ends at a junction, at a terminal, where the current changes and where a neck begins or ends. A neck
        has `halves` as well, one per cell: `half_mm` is its narrowest place."""
        if self.root is None:
            return []
        kids = self.kids()
        out: List[dict] = []
        stack = [self.rail.terminals[self.root].cell]
        while stack:
            start = stack.pop()
            for child in sorted(kids.get(start, ())):
                cells = [start, child]
                amps, neck, half = self.carried(child), child in self.narrow, self.half(child)
                here = child
                while True:
                    below = kids.get(here, ())
                    if len(below) != 1 or self.at.get(here):
                        break
                    following = below[0]
                    if (following in self.narrow) != neck or abs(self.carried(following) - amps) > 1e-9:
                        break
                    if neck:
                        half = min(half, self.half(following))
                    cells.append(following)
                    here = following
                chain = {"cells": cells, "amps": amps, "half_mm": half, "neck": neck}
                if neck:                                  # a neck is as wide as each of its places lets it be
                    chain["halves"] = [self.half(cells[1])] + [self.half(cell) for cell in cells[1:]]
                out.append(chain)
                stack.append(here)
        out.sort(key=lambda chain: (chain["cells"][0], chain["cells"][1]))
        return out

    # ------------------------------------------------------------------ writing
    def start(self, index: int) -> None:
        terminal = self.rail.terminals[index]
        self.root = index
        self.parent[terminal.cell] = None
        self.flow[terminal.cell] = 0.0
        self.order.append(terminal.cell)
        self.at[terminal.cell] = [index]
        self.joined[index] = float(terminal.amps or 0.0)
        self.brought[terminal.group] = index

    def reflow(self) -> None:
        """The current behind every cell, from the terminals that are joined (the root is the source: its own current
        is behind nothing)."""
        own: Dict[Cell, float] = {}
        for index, amps in self.joined.items():
            if index != self.root:
                cell = self.rail.terminals[index].cell
                own[cell] = own.get(cell, 0.0) + amps
        kids = self.kids()
        for cell in reversed(self.order):
            self.flow[cell] = own.get(cell, 0.0) + sum(self.flow[child] for child in kids.get(cell, ()))

    def attach(self, index: int, path: Sequence[Cell], amps: float, narrow: Optional[Dict[Cell, float]] = None) -> None:
        """Join a terminal: `path` runs from its cell to a cell of the tree (its last cell); `amps` is what it brings."""
        previous = path[-1]
        for cell in reversed(list(path[:-1])):
            self.parent[cell] = previous
            self.flow[cell] = 0.0
            self.order.append(cell)
            previous = cell
        if narrow:
            self.narrow.update(narrow)
        terminal = self.rail.terminals[index]
        self.at.setdefault(terminal.cell, []).append(index)
        self.joined[index] = float(amps)
        self.brought.setdefault(terminal.group, index)
        self.reflow()

    def _remove(self, cell: Cell, kids: Dict[Cell, List[Cell]]) -> List[int]:
        """Take a cell off with everything behind it; of the root's cell only what is behind it. -> terminals lost"""
        stack = list(kids.get(cell, ())) if self.parent.get(cell) is None else [cell]
        gone = set()
        while stack:
            here = stack.pop()
            if here in gone or here not in self.parent:
                continue
            gone.add(here)
            stack.extend(kids.get(here, ()))
        lost: List[int] = []
        for here in gone:
            lost += self.at.pop(here, [])
            del self.parent[here]
            del self.flow[here]
            self.narrow.pop(here, None)
        if gone:
            self.order = [here for here in self.order if here not in gone]
        for index in lost:
            self.joined.pop(index, None)
            group = self.rail.terminals[index].group
            if self.brought.get(group) == index:
                del self.brought[group]
        return lost

    def take_up(self, cell: Cell) -> List[int]:
        """Take up the branch at `cell` with all that hangs behind it. A terminal whose group lost the one that brought
        its current goes with it (its own piece is only as wide as nothing needs). -> the terminals to join again"""
        if cell not in self.parent:
            return []
        lost = self._remove(cell, self.kids())
        again = True
        while again:
            again = False
            for index in sorted(self.joined):
                terminal = self.rail.terminals[index]
                if index != self.root and terminal.group not in self.brought and terminal.cell in self.parent:
                    lost += self._remove(terminal.cell, self.kids())
                    if index in self.joined:              # it stood on the root's cell: it is simply joined no more
                        self.at[terminal.cell] = [other for other in self.at.get(terminal.cell, []) if other != index]
                        del self.joined[index]
                        lost.append(index)
                    again = True
                    break
        self.reflow()
        return sorted(set(lost))

    def prune(self) -> int:
        """Take off what leads nowhere: cells behind which no terminal is joined. -> cells removed"""
        count: Dict[Cell, int] = {}
        for cell in self.order:
            parent = self.parent[cell]
            if parent is not None:
                count[parent] = count.get(parent, 0) + 1
        dead = set()
        for cell in reversed(self.order):                 # children before their parents
            parent = self.parent[cell]
            if parent is None or count.get(cell, 0) or self.at.get(cell):
                continue
            dead.add(cell)
            count[parent] -= 1
        for cell in dead:
            del self.parent[cell]
            del self.flow[cell]
            self.narrow.pop(cell, None)
            self.at.pop(cell, None)
        if dead:
            self.order = [cell for cell in self.order if cell not in dead]
            self.reflow()
        return len(dead)


class Plan:
    """The trees of the rails of one layer (module text). `step`: the cell in mm; `neck_mm`: how far beyond half its
    width from its own terminal (and from the root) a branch may be narrower than its current asks; `rips`: how often the plan may take
    branches of other rails up; `rips_per_terminal`: how often one terminal may ask for it; `rip_cost`: what a cell
    of another rail's corridor costs the search, in cells; `neck_cost`: a cell of a neck; `margin_cells`: cells
    added to the clearance between two rails (their corridors are measured between cell centres); `spine`: how much
    dearer a cell is that has no room for the rail's whole current (0: every cell that fits costs the same); `rescue`,
    `rescue_depth`: the rescue of what stayed open, and how many levels deep one step of it may go (module text);
    `order`: whose turn comes first - compact | wide | long (`_rank`)."""

    def __init__(self, step: float, rails: Sequence[Rail], neck_mm: float = 0.5, rips: int = 64, rips_per_terminal: int = 2,
                 rip_cost: float = 6.0, neck_cost: float = 2.0, margin_cells: int = 1, spine: float = 1.0, rescue: bool = True,
                 rescue_depth: int = 2, order: str = "long"):
        self.step = float(step)
        self.rails = list(rails)
        self.shape = self.rails[0].room.shape if self.rails else (0, 0)
        for rail in self.rails:
            if rail.room.shape != self.shape:
                raise ValueError(f"the room of {rail.net} has the shape {rail.room.shape}, the plan {self.shape}")
        self.neck_mm, self.neck_cost, self.spine = float(neck_mm), float(neck_cost), float(spine)
        self.rips_max, self.rips_per_terminal, self.rip_cost = int(rips), int(rips_per_terminal), float(rip_cost)
        self.gap = max([rail.clearance for rail in self.rails] or [0.0]) + int(margin_cells) * self.step
        self.trees = [Tree(rail) for rail in self.rails]
        self.history = np.zeros(self.shape, dtype=np.float32)
        self.open: List[Tuple[int, int, str]] = []
        self.necked: List[Tuple[int, int]] = []
        self.rips = 0
        self.rescue, self.rescued, self.rescue_depth = bool(rescue), 0, int(rescue_depth)
        if order not in ("compact", "wide", "long"):
            raise ValueError(f"the order of the rails is compact, wide or long, not {order!r}")
        self.order = order
        self._copper: List[Optional[np.ndarray]] = [None] * len(self.rails)
        self._room: List[Optional[np.ndarray]] = [None] * len(self.rails)
        self._discs: Dict[int, np.ndarray] = {}
        self._why: Dict[Tuple[int, int], str] = {}

    # ------------------------------------------------------------------ the copper of the rails as it is planned
    def _disc(self, cells: int) -> np.ndarray:
        if cells not in self._discs:
            yy, xx = np.mgrid[-cells:cells + 1, -cells:cells + 1]
            self._discs[cells] = (yy * yy + xx * xx) <= cells * cells
        return self._discs[cells]

    def _window(self, cell: Cell, cells: int) -> Tuple[int, int, int, int]:
        ny, nx = self.shape
        return max(0, cell[0] - cells), min(ny, cell[0] + cells + 1), max(0, cell[1] - cells), min(nx, cell[1] + cells + 1)

    def copper(self, number: int) -> np.ndarray:
        """bool [ny, nx]: the cells the corridors of a rail cover, each cell of its tree with the width it has there."""
        if self._copper[number] is None:
            mask = np.zeros(self.shape, dtype=bool)
            tree = self.trees[number]
            for cell in tree.order:
                cells = int(math.ceil(tree.half(cell) / self.step - 1e-9))
                y0, y1, x0, x1 = self._window(cell, cells)
                disc = self._disc(cells)
                mask[y0:y1, x0:x1] |= disc[y0 - cell[0] + cells:y1 - cell[0] + cells, x0 - cell[1] + cells:x1 - cell[1] + cells]
            self._copper[number] = mask
        return self._copper[number]

    def room(self, number: int) -> np.ndarray:
        """float32 [ny, nx]: the room of a rail with the corridors of the OTHER rails as they stand now taken off (their
        copper, the clearance between two rails and the margin)."""
        if self._room[number] is None:
            others = None
            for other in range(len(self.rails)):
                if other != number and self.trees[other].order:
                    mask = self.copper(other)
                    others = mask if others is None else (others | mask)
            room = self.rails[number].room
            if others is not None and others.any():
                away = ndimage.distance_transform_edt(~others).astype(np.float32) * np.float32(self.step)
                room = np.minimum(room, away - np.float32(self.gap))
            self._room[number] = room
        return self._room[number]

    def _touch(self, number: int) -> None:
        """The tree of a rail changed: its copper, and the room of every other rail, are read again when asked."""
        self._copper[number] = None
        for other in range(len(self.rails)):
            if other != number:
                self._room[other] = None

    # ------------------------------------------------------------------ the order of things
    def _spread(self, number: int) -> int:
        cells = [terminal.cell for terminal in self.rails[number].terminals]
        if not cells:
            return 0
        return (max(c[0] for c in cells) - min(c[0] for c in cells)) + (max(c[1] for c in cells) - min(c[1] for c in cells))

    def _rank(self, number: int) -> tuple:
        """The turn of a rail: `long` - the longest way per terminal first (the module text says why); `wide` - the
        widest copper first, then the closest together; `compact` - the rails whose terminals lie closest together
        first."""
        rail = self.rails[number]
        if self.order == "wide":                          # its whole current; where that is not known, its largest terminal's
            most = rail.amps if rail.amps is not None else max((terminal.amps or 0.0 for terminal in rail.terminals), default=0.0)
            return (-round(rail.half(most), 6), self._spread(number), rail.net)
        if self.order == "long":
            return (-round(self._spread(number) / max(1, len(rail.terminals)), 6), rail.net)
        return (self._spread(number), rail.net)

    def _root(self, number: int) -> int:
        """The terminal a rail's tree starts from: the largest current; among equals the one nearest to the middle of
        the terminals; then by name."""
        terminals = self.rails[number].terminals
        my = sum(terminal.cell[0] for terminal in terminals) / len(terminals)
        mx = sum(terminal.cell[1] for terminal in terminals) / len(terminals)
        return min(range(len(terminals)), key=lambda index: (-(terminals[index].amps or 0.0),
                                                              round(math.hypot(terminals[index].cell[0] - my, terminals[index].cell[1] - mx), 6),
                                                              terminals[index].name))

    def _sequence(self, number: int, root: int) -> List[int]:
        """The other terminals in the order they are joined: always the one nearest to those that are in already."""
        terminals = self.rails[number].terminals
        inside = [root]
        waiting = [index for index in range(len(terminals)) if index != root]
        out: List[int] = []
        nearest = {index: math.hypot(terminals[index].cell[0] - terminals[root].cell[0], terminals[index].cell[1] - terminals[root].cell[1])
                   for index in waiting}
        while waiting:
            best = min(waiting, key=lambda index: (round(nearest[index], 6), terminals[index].name))
            waiting.remove(best)
            out.append(best)
            inside.append(best)
            for index in waiting:
                away = math.hypot(terminals[index].cell[0] - terminals[best].cell[0], terminals[index].cell[1] - terminals[best].cell[1])
                if away < nearest[index]:
                    nearest[index] = away
        return out

    # ------------------------------------------------------------------ one terminal
    def _root_neck(self, number: int) -> Tuple[Cell, float]:
        """(the root's cell, the half width the trunk may shrink to within `neck_mm` of it)."""
        rail, tree = self.rails[number], self.trees[number]
        root = rail.terminals[tree.root]
        return root.cell, max(rail.floor, 2.0 * root.radius) / 2.0

    def _valid(self, number: int, added: float, room: np.ndarray) -> List[Cell]:
        """The cells of a rail's tree where `added` A more can be joined: every cell from there back to the root has
        room for its current with `added` on top (a neck never has; near the root the trunk may be a neck itself)."""
        rail, tree = self.rails[number], self.trees[number]
        root_cell, root_half = self._root_neck(number)
        good = set()
        for cell in tree.order:                           # a parent before its children
            parent = tree.parent[cell]
            if parent is None:
                good.add(cell)
                continue
            if parent not in good:
                continue
            if added <= 0.0:
                good.add(cell)
                continue
            need = rail.half(tree.flow[cell] + added)
            near_root = math.hypot(cell[0] - root_cell[0], cell[1] - root_cell[1]) * self.step <= self.neck_mm + need + EPS
            if cell in tree.narrow and not near_root:
                # the neck of a terminal: more is joined on it only while the CURRENT's own width is there (many
                # small sinks side by side under an IC share their necks; a neck never carries what it is too thin for)
                if tree.narrow[cell] >= rail.least(tree.flow[cell] + added) - EPS:
                    good.add(cell)
                continue
            if near_root:
                need = min(need, root_half)
            if float(room[cell]) >= need - EPS:
                good.add(cell)
        return [cell for cell in tree.order if cell in good]

    def _cost(self, number: int, index: int, need: float, room: np.ndarray, soft: bool) -> np.ndarray:
        """float32 [ny, nx] for pcbx.power.search.cheapest_path: 1 where a corridor of half the width `need` fits, the
        neck's price within `neck_mm` of the terminal (and of the root) where only its own copper's width fits, 0
        elsewhere; `soft`: the cells that only another rail's corridor closes cost `rip_cost`, more where rails have
        fought before."""
        rail, tree = self.rails[number], self.trees[number]
        terminal = rail.terminals[index]
        cost = (room >= need - EPS).astype(np.float32)
        if self.spine > 0.0:
            # a branch laid today may be a trunk tomorrow: among the ways that fit, the one with room for the rail's
            # whole current is the cheaper (the middle of a wide corridor before the squeeze past a via)
            trunk = max(rail.half(rail.amps if rail.amps is not None else 0.0), need)
            tight = np.clip((np.float32(trunk) - room) / np.float32(trunk), 0.0, 1.0)
            cost = cost * (1.0 + np.float32(self.spine) * tight.astype(np.float32))
        reach = self.neck_mm + need                       # an end may be thin this far from its terminal's centre
        cells = int(math.ceil(reach / self.step))
        for cell, own, land in ((terminal.cell, max(rail.floor, 2.0 * terminal.radius) / 2.0, terminal.radius),
                                (self._root_neck(number)[0], self._root_neck(number)[1], 0.0)):
            y0, y1, x0, x1 = self._window(cell, cells)
            yy, xx = np.mgrid[y0:y1, x0:x1]
            away = np.hypot(yy - cell[0], xx - cell[1]) * self.step
            view = cost[y0:y1, x0:x1]
            neck = (away <= reach + EPS) & (view <= 0.0) & (room[y0:y1, x0:x1] >= min(own, need) - EPS)
            view[neck] = self.neck_cost
            if land > 0.0:                                # the terminal's own copper: its cells are the rail's
                view[(away <= land + EPS) & (view <= 0.0) & np.isfinite(room[y0:y1, x0:x1])] = self.neck_cost
        if soft:
            fought = (cost <= 0.0) & (rail.room >= need - EPS)
            cost[fought] = self.rip_cost * (1.0 + self.history[fought])
        return cost

    def _take_up_for(self, number: int, path: Sequence[Cell], need: float) -> List[Tuple[int, int]]:
        """Take up what the other rails have within their clearance of a new corridor. -> [(rail, terminal)] to join again"""
        mask = np.zeros(self.shape, dtype=bool)
        for cell in path:
            mask[cell] = True
        away = ndimage.distance_transform_edt(~mask).astype(np.float32) * np.float32(self.step)
        victims: List[Tuple[int, int]] = []
        for other, tree in enumerate(self.trees):
            if other == number or not tree.order:
                continue
            hit = [cell for cell in tree.order if float(away[cell]) < need + self.gap + tree.half(cell) - EPS]
            if not hit:
                continue
            lost: List[int] = []
            for cell in hit:
                lost += tree.take_up(cell)
            tree.prune()
            victims += [(other, index) for index in sorted(set(lost))]
            self._touch(other)
        for cell in path:
            self.history[cell] += 1.0
        self.rips += 1
        return victims

    def _join(self, number: int, index: int, soft: bool) -> Optional[List[Tuple[int, int]]]:
        """Join one terminal to its rail's tree. -> None: no way; else the terminals of other rails that were taken up
        for it (`soft`) and have to be joined again."""
        rail, tree = self.rails[number], self.trees[number]
        terminal = rail.terminals[index]
        added = 0.0 if terminal.group in tree.brought else float(terminal.amps or 0.0)
        room = self.room(number)
        valid = self._valid(number, added, room)
        if terminal.cell in tree.parent:                  # the tree runs through it already
            if terminal.cell in set(valid):
                tree.attach(index, [terminal.cell], added)
                self._touch(number)
                return []
            self._why[(number, index)] = NO_SLACK
            return None
        need = rail.half(added)
        cost = self._cost(number, index, need, room, soft)
        good = set(valid)
        beside: List[Cell] = []
        nearer = 0.0
        for cell in tree.order:
            if cell in good:
                continue
            cost[cell] = 0.0                              # the tree itself is entered at a place that takes the current, nowhere else
            # ... and a branch does not run so close BESIDE a branch of its rail that the two grow together into one
            # piece of copper too thin for both currents: two centre lines d apart make copper d + both half widths
            # wide, and that has to be the width the sum asks for (small currents side by side always are)
            apart = 2.0 * rail.least(tree.flow[cell] + added) - tree.half(cell) - need
            if apart > EPS:
                beside.append(cell)
                nearer = max(nearer, apart)
        if beside:
            mask = np.zeros(self.shape, dtype=bool)
            for cell in beside:
                mask[cell] = True
            away = ndimage.distance_transform_edt(~mask).astype(np.float32) * np.float32(self.step)
            cost[away < nearer - EPS] = 0.0
        path = cheapest_path(cost, [terminal.cell], valid)
        if path is None:
            self._why[(number, index)] = NO_WAY.format(width=2.0 * need)
            return None
        victims: List[Tuple[int, int]] = []
        if soft:
            victims = self._take_up_for(number, path, need)
            room = self.room(number)
        narrow = {cell: max(min(float(room[cell]), need), self.step / 2.0) for cell in path[:-1] if float(room[cell]) < need - EPS}
        tree.attach(index, path, added, narrow)
        self._touch(number)
        return victims

    def _join_as_wide_as_it_goes(self, number: int, index: int) -> bool:
        """The last resort (module text): the widest way from a terminal to its rail's tree among the corridors as they
        stand - nothing is taken up for it. False: no way at the rail's least width."""
        rail, tree = self.rails[number], self.trees[number]
        if tree.root is None:
            return False
        terminal = rail.terminals[index]
        added = 0.0 if terminal.group in tree.brought else float(terminal.amps or 0.0)
        room = self.room(number)
        least = rail.thin / 2.0
        if terminal.cell in tree.parent:
            path: List[Cell] = [terminal.cell]
        else:
            found = widest_path(room, [terminal.cell], tree.order)
            if found is None or found["bottleneck"] < least - EPS:
                return False
            path = list(found["path"])
        need = rail.half(added)
        narrow = {cell: max(min(float(room[cell]), need), least) for cell in path[:-1] if float(room[cell]) < need - EPS}
        tree.attach(index, path, added, narrow)
        cell: Optional[Cell] = path[-1]                   # the way back to the root carries `added` more now:
        while cell is not None and tree.parent.get(cell) is not None:
            wanted = rail.half(tree.carried(cell))        # where it has no room for that, it is a neck as well
            if cell not in tree.narrow and float(room[cell]) < wanted - EPS:
                tree.narrow[cell] = max(min(float(room[cell]), wanted), least)
            cell = tree.parent[cell]
        self._touch(number)
        self.necked.append((number, index))
        return True

    # ------------------------------------------------------------------ the rescue of what stayed open
    def _state(self) -> tuple:
        return [tree.copy() for tree in self.trees], self.history.copy(), list(self.necked), self.rips

    def _back_to(self, state: tuple) -> None:
        self.trees, self.history, self.necked, self.rips = state[0], state[1], list(state[2]), state[3]
        self._copper = [None] * len(self.rails)
        self._room = [None] * len(self.rails)

    def _unjoined(self) -> List[Tuple[int, int]]:
        """What is not joined: first the terminals that only the region can join (their copper group is not on the
        tree), then those other copper joins to their rail already."""
        musts: List[Tuple[int, int]] = []
        covers: List[Tuple[int, int]] = []
        for number, rail in enumerate(self.rails):
            tree = self.trees[number]
            if tree.root is None:
                continue
            for index, terminal in enumerate(rail.terminals):
                if index not in tree.joined:
                    (covers if terminal.group in tree.brought else musts).append((number, index))
        return musts + covers

    def _score(self) -> Tuple[int, int]:
        """(copper groups that nothing joins to their rail, terminals not joined): the smaller the better."""
        groups = 0
        terminals = 0
        for number, rail in enumerate(self.rails):
            tree = self.trees[number]
            if tree.root is None:
                continue
            groups += len({terminal.group for index, terminal in enumerate(rail.terminals)
                           if index not in tree.joined and terminal.group not in tree.brought})
            terminals += sum(1 for index in range(len(rail.terminals)) if index not in tree.joined)
        return groups, terminals

    def _through(self, number: int, index: int) -> Optional[List[Tuple[int, int]]]:
        """A way for a terminal to its tree THROUGH the corridors of the other rails, at the thinnest width the rail's
        fill keeps: what stands in it is taken up. -> the terminals taken up, None where there is no such way."""
        rail, tree = self.rails[number], self.trees[number]
        terminal = rail.terminals[index]
        if tree.root is None or terminal.cell in tree.parent:
            return None
        added = 0.0 if terminal.group in tree.brought else float(terminal.amps or 0.0)
        least = rail.thin / 2.0
        cost = self._cost(number, index, least, self.room(number), True)
        path = cheapest_path(cost, [terminal.cell], list(tree.order))
        if path is None:
            return None
        victims = self._take_up_for(number, path, least)
        room = self.room(number)
        need = rail.half(added)
        narrow = {cell: max(min(float(room[cell]), need), least) for cell in path[:-1] if float(room[cell]) < need - EPS}
        tree.attach(index, path, added, narrow)
        cell: Optional[Cell] = path[-1]
        while cell is not None and tree.parent.get(cell) is not None:
            wanted = rail.half(tree.carried(cell))
            if cell not in tree.narrow and float(room[cell]) < wanted - EPS:
                tree.narrow[cell] = max(min(float(room[cell]), wanted), least)
            cell = tree.parent[cell]
        self._touch(number)
        if narrow:
            self.necked.append((number, index))
        return victims

    def _settle(self) -> None:
        """Everything that is not joined looks for its way once more, nothing is taken up for it."""
        for number, index in self._unjoined():
            if index in self.trees[number].joined:
                continue
            if self._join(number, index, soft=False) is None:
                self._join_as_wide_as_it_goes(number, index)

    def _deeper(self, victims: Sequence[Tuple[int, int]], depth: int) -> None:
        """The terminals that were taken up and found no way go through the others' corridors themselves, and what
        THEY take up may do the same - `depth` levels deep. Nothing is judged here: the step that began it is kept
        or taken back as a whole (`_rescue`)."""
        if depth < 1:
            return
        wanted = set(victims)
        for other, lost in [pair for pair in self._unjoined() if pair in wanted]:
            if lost in self.trees[other].joined:
                continue
            again = self._through(other, lost)
            if again is not None:
                self._settle()
                self._deeper(again, depth - 1)

    def _rescue(self, rounds: int = 3) -> int:
        """What stayed open asks once more, each terminal alone: its way is laid through the other rails' corridors
        (first at the width its current asks for, then at the thinnest), what was taken up looks for another way -
        and the step is KEPT only where fewer copper groups (then fewer terminals) are left without their rail than
        before; else the plan goes back to what it was. -> the steps kept"""
        kept = 0
        for _round in range(rounds):
            better = False
            for number, index in self._unjoined():
                if index in self.trees[number].joined:
                    continue
                before = self._score()
                for thin in (False, True):
                    state = self._state()
                    victims = self._through(number, index) if thin else self._join(number, index, soft=True)
                    if victims is not None:
                        self._settle()
                        if self._score() >= before:       # what was taken up and found no way asks the same
                            self._deeper(victims, self.rescue_depth - 1)
                        if self._score() < before:
                            kept += 1
                            better = True
                            break
                    self._back_to(state)
            if not better:
                break
        return kept

    # ------------------------------------------------------------------ all of it
    def run(self) -> "Plan":
        """Lay the trees (module text). The plan can be run once."""
        queue: deque = deque()
        for number in sorted(range(len(self.rails)), key=self._rank):
            if not self.rails[number].terminals:
                continue
            root = self._root(number)
            self.trees[number].start(root)
            self._touch(number)
            queue.extend((number, index) for index in self._sequence(number, root))
        asked: Dict[Tuple[int, int], int] = {}
        left = self.rips_max
        waiting: List[Tuple[int, int]] = []
        while queue:
            number, index = queue.popleft()
            if index in self.trees[number].joined:
                continue
            victims = self._join(number, index, soft=False)
            if victims is None and left > 0 and asked.get((number, index), 0) < self.rips_per_terminal:
                asked[(number, index)] = asked.get((number, index), 0) + 1
                victims = self._join(number, index, soft=True)
                if victims:
                    left -= 1
            if victims is None:
                waiting.append((number, index))
            else:
                queue.extend(victims)
        for _round in range(2):                           # the list of what stayed open, once more: room may have come free
            still: List[Tuple[int, int]] = []
            for number, index in waiting:
                if index in self.trees[number].joined:
                    continue
                if self._join(number, index, soft=False) is None:
                    still.append((number, index))
            if len(still) == len(waiting):
                break
            waiting = still
        seen = set()
        for number, index in waiting:
            if (number, index) in seen or index in self.trees[number].joined:
                continue
            seen.add((number, index))
            self._join_as_wide_as_it_goes(number, index)  # joined on a neck: said in `necked` and by its chain
        self.rescued = self._rescue() if self.rescue else 0
        for number, index in self._unjoined():
            self.open.append((number, index, NO_WAY.format(width=self.rails[number].thin)))
        self.open.sort()
        self.necked = sorted(set(self.necked))
        return self
