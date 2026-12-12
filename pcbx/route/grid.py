"""
pcbx.route.grid - the obstacle fields of the own router (task B-301).

    grid = Grid(bounds, step=0.05)              cell centres on multiples of `step`
    mask = rasterise(polygon, grid)             cells whose centre lies in the polygon, holes honoured (CASE-008)
    fields = Fields(board, rules, exact)        built once per board state, then indexed (CASE-003)
    free = fields.passable(net, half_width, clearance)      uint8 [layer, iy, ix]
    vias = ViaField(fields, net, size, drill, clearance)    .ok [iy, ix], .free(xs, ys), .at(x, y)
    fields.add_track(...), fields.add_via(...)  new copper of the router; fields.rebuild() after a rip-up
    via_passes_region(outside, depth, antipad, width, thickness)    THE rule for a via of another net at a supply
    via_passes_plane(solid, antipad, thickness, step)               region / in a plane (N-023): one function each for
                                                                    the router, the escape check and pcbx.congestion

What a field holds. For every copper layer and every cell centre the EXACT distance (mm) to the nearest copper and
the net of that copper (`d1`, `n1`), and the distance to the nearest copper of any OTHER net than that one (`d2`).
The distance from a cell to the nearest copper that is foreign to net N is then `d2` where `n1` is N and `d1`
elsewhere - one pair of arrays serves every net, and nothing is rasterised again inside a search. The same pair
exists for the walls of the drilled holes (all layers at once); one array holds the distance to the board edge
and the Margin graphics, one per layer the distance to the rule areas that forbid tracks, one the distance to
those that forbid vias and one the distance to the SMD pads (a via may not sit in a pad).

No hidden margin (HR-TOOL-01, CASE-010). The copper is not rasterised: every piece is the centre geometry and radius
that pcbx.route.exact uses (a track is a line with half its width, a round pad a point, a rectangle a box with a
corner radius), and the distance of a cell centre to it is computed exactly. A cell is free for a track when that
distance is at least half the width plus the clearance - a lane exactly one track wide has its centre line free.
Distances are kept up to `reach`; beyond it a cell counts as far from everything.

Zone fills are no obstacle (KiCad fills a pour again round new copper) - with two exceptions of ACCEPTANCE_NOTES
N-021 / N-023 (HR-SI-08 as the owner refined it on 2026-12-01) that `Fields(..., regions=, planes=, grounds=,
rules_json=)` takes. They are kept per zone and layer (`Fields.areas`), not in the copper fields:
  * a TRACK of another net stays out of the saved fill of a supply REGION and of a board-wide supply PLANE, by the
    larger of its own clearance and the zone's clearance (N-023i: a track takes nothing from beside a supply zone);
  * a VIA of another net passes a REGION where it does not touch the fill at all, or where copper of the region at
    least as wide as the width its net's whole current needs (rules.json) plus the zone's minimum thickness lies
    all round its antipad - the sufficient condition of N-023: no neck is made, nothing is cut. Without rules.json
    the width is not known and no via passes a region;
  * a VIA of another net passes a supply PLANE or a GROUND PLANE (`grounds`) unless its antipad would join two gaps
    of the plane - two holes, or a hole and the edge: that is how a row of vias cuts a plane in two (N-023f);
  * every via laid changes these fields for the next one (`add_via`).
"""
from __future__ import annotations

import functools
import math
import os
import weakref
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

import numpy as np
import shapely
from scipy import ndimage

INF = np.float32(1e6)
TOL = 1e-6                       # the tolerance of the exact check
Pt = Tuple[float, float]
GRID_STEP_MM = 0.05              # the cell of the fields (knowledge/preferences.yaml routing.grid_mm coarse)
# v1 (the kept state until NO_MEMORY_BOUND is kept): memory grows with the board - the fields, the passable map and the
# search keep 60 to 100 bytes per cell and copper layer (measured 2026-12-01 on public_motormonster, 109.5 x 65 mm, 4
# layers, 11.4 M cell-layers at 0.05 mm: 0.67 to 1.18 GB of working set while routing). The cell is doubled until
# cells x layers fits this budget, so that one route process stays far below the 3 GB a process may take on the
# owner's PC (coordinator's rule D-148 of v1): video_4layer (312 x 107 mm, 4 layers) has 53.4 M cell-layers at 0.05 mm
# and gets a 0.1 mm grid (13.4 M).
# v2 (task B-010, the owner's order 'no memory rules at all', swarm/DECISIONS.md D-004; behind NO_MEMORY_BOUND):
# MEMORY ASKS FOR NOTHING. Measured on 2026-12-07 on video_4layer at 0.05 mm: the fields are built in 9 to 13 s (0.1 mm:
# 4 to 6 s) and the router holds 1.1 GB (peak 1.8 GB while it searches), not the 3 to 5 GB v1 feared. What the fine cell
# costs is TIME: the same 302 connections of that board took 392 s of searching instead of 109 s, and 282 instead of
# 294 were laid (13 searches instead of 7 gave up at their cell count); h743_fc 10.2 s against 3.3 s, sensor_board
# 13.3 s against 3.5 s, public_motormonster 52 s against 37 s (55 against 62 laid) - `grid_step` and `pass_seconds`
# below. The number stays as the size up to which the 0.05 mm cell is PROVEN IN TIME: the 28 boards of the benchmark
# that v1 searches at 0.05 mm all lie under it (the largest: libresolar_bms_c1 15.2 M, hackrf_one 14.5 M,
# tinytapeout_rp2040 13.6 M), under the time limits of their rows; four lie above (system76_launch 60.9 M,
# video_4layer 53.4 M, corne_cherry 23.9 M, lumenpnp_mobo 22.8 M).
CELL_LAYER_BUDGET = 16_000_000
NO_MEMORY_BOUND = "V2-NO-MEMORY-BOUND"        # the switch of B-010 (pcbx.route.run has the same name for the stage's clock)
# What one plain pass of the search over a board's connections takes, measured on the owner's PC on 2026-12-07 with
# the router alone on the route inputs of four boards (h743_fc, public_motormonster, sensor_board, video_4layer: every
# fourth net, at 0.05 and at 0.1 mm - eight measurements between 1.1 M and 53.4 M cell-layers,
# work/BUILDER-B/scratch/b010_fit): seconds per connection = SEARCH_S x (million cell-layers) ^ SEARCH_EXPONENT, the
# least-squares line through the eight; each lies within a factor of 2.2 of it. The registry has the three numbers as
# `grid.search_s`, `grid.search_exponent` and `grid.passes` (pcbx.route.values): the stage reads them there.
SEARCH_S = 0.107                 # MEASURED: seconds of search per connection on fields of one million cell-layers
SEARCH_EXPONENT = 0.67           # MEASURED: ... and how that grows with the cell-layers (half the cell: 1.4 to 3.8 times)
PASSES = 6.0                     # MEASURED on video_4layer.route in the floor: critical and other nets took 3 139 s at
#                                  0.1 mm, 5.9 times a plain pass (0.36 s x 1 458 connections), and the limit ended them.
#                                  (The other three rows: 0.8, 2.9 and 17 - a board's own difficulty; an estimate.)


_NUMBERS_OF = weakref.WeakKeyDictionary()     # a run -> the three numbers of its project, read once (`run_limit`)
CELL_LIMIT_ENV = "PCBX_CELL_LIMIT_S"          # a command hands ITS --time-limit to the second run it starts: `cell_limit`


def cell_limit(run=None) -> Optional[float]:
    """The time LIMIT that decides the cell for `run` (None: no limit): its own --time-limit - or, in a process that a
    command started as its SECOND RUN (pcbx.route.backends._second: `pcbx route --backend best` with what the first
    run's clock has left as its limit), the --time-limit of the command that started it, handed down in the
    environment (CELL_LIMIT_ENV: seconds, or `none`). The second run's clock runs on the remainder, a time that was
    measured; its CELL follows the row's own limit like everything else the row builds (D-034; the CHECKER's reading
    of 2026-12-07 12:38). A value that is no number is not taken."""
    handed = os.environ.get(CELL_LIMIT_ENV, "").strip().lower()
    if handed == "none":
        return None
    if handed:
        try:
            return float(handed) if float(handed) > 0.0 else None
        except ValueError:
            pass
    limit = run.options.get("time_limit") if run is not None else None
    return float(limit) if limit else None


def handed_limit(run) -> str:
    """What a command writes into CELL_LIMIT_ENV of the second run it starts: the limit that decides ITS cell."""
    limit = cell_limit(run)
    return "none" if limit is None else repr(float(limit))


def numbers(project=None) -> Dict[str, float]:
    """The three numbers of the estimate - {"passes", "search_s", "exponent"} - as the registry has them for
    `project` (`grid.passes`, `grid.search_s`, `grid.search_exponent` of pcbx.route.values): the owner's value in the
    project's user file lies above the registry's own (INTERFACES C.3). None, or a stand-in without a folder: the
    registry's own. The route stage and every other caller read them HERE, so they cannot differ."""
    from .. import params
    from ..params import values as params_values
    from . import values as _declared                       # noqa: F401 - declares grid.*
    parameters, source = {}, "the owner's values"
    if project is not None:
        parameters, source, _user, _files = params_values.owner_values(project)
    context = params.Context(project=project, owner=parameters, owner_source=source)
    return {name: float(params.resolve(f"grid.{key}", context).value)
            for name, key in (("passes", "passes"), ("search_s", "search_s"), ("exponent", "search_exponent"))}


def run_limit() -> Tuple[Optional[float], Optional[Dict[str, float]]]:
    """(seconds, numbers) of THE RUN THIS PROCESS WORKS ON - pcbx.run.standing(): the run made last that has not
    ended. `seconds`: its --time-limit, a number of the command line (D-034: never a time that was measured; in a
    command's second run the limit of that command: `cell_limit`); `numbers`: `numbers(its project)`, read once a
    run. (None, None): no run stands, or the run has no limit.

    Every caller of `grid_step` that names no time of its own - the placer's router of a block, the fan-out's
    fields, a region's, a backend's router - gets its cell from this: ONE cell for everything a run builds on a
    board (B-010; the CHECKER's reading of 2026-12-07: asked by the route stage alone, the placer's blocks of a
    large board would have been searched at 0.05 mm under the limit that gives the last stage 0.1 mm).
    NOTHING IS KEPT BETWEEN RUNS: the limit is read from the run itself each time, a run that has ended is not
    asked, and a second run in one process answers for itself. An owner's file that cannot be read is said by the
    stage that reads it (pcbx.classify, pcbx.params); the cell then stands on the registry's own numbers."""
    from .. import run as run_module
    standing = run_module.standing()
    limit = cell_limit(standing) if standing is not None else None
    if not limit:
        return None, None
    found = _NUMBERS_OF.get(standing)
    if found is None:
        from .. import params
        try:
            found = numbers(standing.work if standing.work is not None else standing.project)
        except (params.ParamError, ValueError, OSError):
            found = numbers(None)
        _NUMBERS_OF[standing] = found
    return float(limit), dict(found)


def cell_layers(board, step: float) -> float:
    """Cells x copper layers of the fields of `board` on a grid of `step` mm."""
    outline = board.outline
    minx, miny, maxx, maxy = outline.bounds if outline is not None and not outline.is_empty else board.bounds()
    return ((maxx - minx) / step + 5) * ((maxy - miny) / step + 5) * max(1, len(board.copper_layers))


def connections_of(board) -> int:
    """How many connections the nets of `board` need at most: pads less one per net with two pads or more (what is
    joined already is not looked at - the careful side for a time)."""
    return sum(len(members) - 1 for net, members in board.net_pads().items() if net and len(members) > 1)


def pass_seconds(cells: float, connections: int, search_s: float = SEARCH_S, exponent: float = SEARCH_EXPONENT) -> float:
    """Seconds ONE plain pass of the search over `connections` connections takes on fields of `cells` cell-layers
    (the measurement above: an estimate within a factor of two on the owner's PC)."""
    return float(connections) * float(search_s) * (max(float(cells), 1.0) / 1.0e6) ** float(exponent)


def grid_step(board, base: float = GRID_STEP_MM, budget: int = CELL_LAYER_BUDGET, seconds: Optional[float] = None,
              connections: Optional[int] = None, passes: Optional[float] = None, search_s: Optional[float] = None,
              exponent: Optional[float] = None) -> float:
    """The cell size (mm) of the fields for a board. The grid only proposes (HR-TOOL-01: the exact check decides), so
    a coarser grid costs lanes, never correctness.

    v1 (NO_MEMORY_BOUND off): `base`, doubled until cells x copper layers is within `budget` - the memory bound.

    v2 (NO_MEMORY_BOUND, task B-010): THE CELL IS CHOSEN BY TIME ALONE. `seconds`: the time LIMIT the caller works
    under (the route stage: the run's --time-limit, a number of the command line - never a time that was measured,
    so that the same board under the same limit gets the same cell: D-034); None: the limit of the run this
    process works on (`run_limit`), no limit where none stands; 1e8 and more: no limit.
    `connections`: how many it has to lay (None: `connections_of(board)`). `passes`, `search_s`, `exponent`: the
    numbers of the estimate (None: those of the run whose limit is taken, else the registry's own - PASSES,
    SEARCH_S, SEARCH_EXPONENT).
      * without a time the cell is `base` on every board, however large;
      * with a time the cell is `base` wherever the fine cell is proven in time (cells x layers within `budget`:
        the 28 boards of the benchmark that v1 searches at 0.05 mm) - and above that size as well when the limit
        holds `passes` plain passes of the search over the connections at that cell (`pass_seconds`);
      * else it is doubled until one of the two holds (video_4layer.route under its limit of 3 600 s: a pass at
        0.05 mm is about 2 200 s and six of them do not fit; 0.1 mm lies within the proven size).
    Nothing here reads how much memory there is or how much the process holds."""
    from .. import improve
    step = float(base)
    if not improve.on(NO_MEMORY_BOUND):
        while cell_layers(board, step) > budget and step < 64 * base:
            step *= 2.0
        return round(step, 6)
    of_the_run: Dict[str, float] = {}
    if seconds is None:
        seconds, found = run_limit()                          # the run this process works on: its limit, its numbers
        of_the_run = found or {}
    if seconds is None or float(seconds) >= 1.0e8:
        return round(step, 6)
    passes = of_the_run.get("passes", PASSES) if passes is None else passes
    search_s = of_the_run.get("search_s", SEARCH_S) if search_s is None else search_s
    exponent = of_the_run.get("exponent", SEARCH_EXPONENT) if exponent is None else exponent
    count = connections_of(board) if connections is None else int(connections)
    while step < 64 * base:
        cells = cell_layers(board, step)
        if cells <= budget or float(passes) * pass_seconds(cells, count, search_s, exponent) <= float(seconds):
            break
        step *= 2.0
    return round(step, 6)


class Grid:
    """Cell centres at x0 + ix * step, y0 + iy * step; x0 and y0 are multiples of `step`."""

    def __init__(self, bounds: Sequence[float], step: float = 0.05, margin: float = 0.0):
        self.step = float(step)
        minx, miny, maxx, maxy = bounds
        self.ix0 = int(math.floor((minx - margin) / self.step))
        self.iy0 = int(math.floor((miny - margin) / self.step))
        self.nx = int(math.ceil((maxx + margin) / self.step)) - self.ix0 + 1
        self.ny = int(math.ceil((maxy + margin) / self.step)) - self.iy0 + 1
        self.x0, self.y0 = self.ix0 * self.step, self.iy0 * self.step
        self.shape = (self.ny, self.nx)

    def cell(self, x: float, y: float) -> Tuple[int, int]:
        """(ix, iy) of the cell whose centre is nearest to the point (may lie outside the grid)."""
        return int(round(x / self.step)) - self.ix0, int(round(y / self.step)) - self.iy0

    def xy(self, ix: int, iy: int) -> Pt:
        return round((ix + self.ix0) * self.step, 6), round((iy + self.iy0) * self.step, 6)

    def inside(self, ix: int, iy: int) -> bool:
        return 0 <= ix < self.nx and 0 <= iy < self.ny

    def window(self, minx: float, miny: float, maxx: float, maxy: float) -> Optional[Tuple[int, int, int, int]]:
        """(iy0, iy1, ix0, ix1), half open, of the cells whose centres lie in the box; None when it misses the grid."""
        ix0 = max(0, int(math.ceil(minx / self.step - 1e-9)) - self.ix0)
        iy0 = max(0, int(math.ceil(miny / self.step - 1e-9)) - self.iy0)
        ix1 = min(self.nx, int(math.floor(maxx / self.step + 1e-9)) - self.ix0 + 1)
        iy1 = min(self.ny, int(math.floor(maxy / self.step + 1e-9)) - self.iy0 + 1)
        if ix0 >= ix1 or iy0 >= iy1:
            return None
        return iy0, iy1, ix0, ix1

    def centres(self, window: Tuple[int, int, int, int]):
        iy0, iy1, ix0, ix1 = window
        xs = (np.arange(ix0, ix1) + self.ix0) * self.step
        ys = (np.arange(iy0, iy1) + self.iy0) * self.step
        return np.meshgrid(xs, ys)


def rasterise(polygon, grid: Grid) -> np.ndarray:
    """bool [ny, nx]: the cells whose centre lies inside the polygon. Holes of the polygon stay free (CASE-008)."""
    mask = np.zeros(grid.shape, dtype=bool)
    if polygon is None or polygon.is_empty:
        return mask
    window = grid.window(*polygon.bounds)
    if window is None:
        return mask
    iy0, iy1, ix0, ix1 = window
    xs, ys = grid.centres(window)
    mask[iy0:iy1, ix0:ix1] = shapely.contains_xy(polygon, xs, ys)
    return mask


# --------------------------------------------------------------------------------------------- exact distances
def _to_segment(xs, ys, ax: float, ay: float, bx: float, by: float):
    dx, dy = bx - ax, by - ay
    length2 = dx * dx + dy * dy
    if length2 < 1e-18:
        return np.hypot(xs - ax, ys - ay)
    t = np.clip(((xs - ax) * dx + (ys - ay) * dy) / length2, 0.0, 1.0)
    return np.hypot(xs - (ax + t * dx), ys - (ay + t * dy))


def distance_to(geometry, xs, ys):
    """Exact distance (mm) of the points to a centre geometry: 0 inside a polygon."""
    kind = geometry.geom_type
    if kind == "Point":
        return np.hypot(xs - geometry.x, ys - geometry.y)
    if kind in ("LineString", "LinearRing"):
        coords = np.asarray(geometry.coords)
        best = _to_segment(xs, ys, coords[0][0], coords[0][1], coords[1][0], coords[1][1])
        for index in range(1, len(coords) - 1):
            best = np.minimum(best, _to_segment(xs, ys, coords[index][0], coords[index][1], coords[index + 1][0], coords[index + 1][1]))
        return best
    if kind == "Polygon":
        best = distance_to(geometry.exterior, xs, ys)
        for ring in geometry.interiors:
            best = np.minimum(best, distance_to(ring, xs, ys))
        best = np.where(shapely.contains_xy(geometry, xs, ys), 0.0, best)
        return best
    parts = list(getattr(geometry, "geoms", []))
    if not parts:
        return np.full(np.shape(xs), float(INF))
    best = distance_to(parts[0], xs, ys)
    for part in parts[1:]:
        best = np.minimum(best, distance_to(part, xs, ys))
    return best


# --------------------------------------------------------------------------------------------- supply zones (N-023)
class _Area:
    """One supply region, supply plane or ground plane on one layer, as the fields keep it (ACCEPTANCE_NOTES N-023).

    kind        "region" | "plane" | "ground"
    window      (iy0, iy1, ix0, ix1): the box of the saved fill grown by the reach of the fields; the arrays below
                cover this window only (a region is small, and memory counts)
    outside     float32: distance (mm) of a cell to the fill KiCad saved, <= 0 inside - where a track may run
    depth       region: float32, how deep (mm) a cell lies in the region's copper - to the nearest edge or hole of
                the fill and to the antipad of every via laid since; None for a plane
    solid       plane / ground: bool, the copper that is left when the webs narrower than the zone's minimum
                thickness are gone (KiCad prunes them) and the antipads of the vias laid since are cut out; else None
    width       region: the width (mm) the whole current of its net needs on this layer (rules.json); None when it
                is not known - then no via of another net passes the region
    arcs        plane / ground: {ring radius in cells: uint8 counts} - see _arc_counts
    """
    __slots__ = ("zone", "net", "net_id", "number", "kind", "clearance", "thickness", "width", "window", "outside",
                 "depth", "solid", "arcs")

    def __init__(self, zone, net_id: int, number: int, kind: str, window, outside):
        self.zone, self.net, self.net_id, self.number, self.kind = zone, zone.net, net_id, number, kind
        self.clearance = float(zone.clearance or 0.0)
        self.thickness = float(zone.min_thickness or 0.0)
        self.width: Optional[float] = None
        self.window, self.outside = window, outside
        self.depth: Optional[np.ndarray] = None
        self.solid: Optional[np.ndarray] = None
        self.arcs: Dict[int, np.ndarray] = {}


@functools.lru_cache(maxsize=64)
def _ring(cells: int) -> Tuple[Tuple[int, int], ...]:
    """The cells (dy, dx) of a closed ring of radius `cells` round (0, 0), in order round it: neighbours in the list
    share an EDGE, so that no chain of cells that touch by edge or corner gets from inside the ring to outside it
    without a cell of the ring (where the circle steps diagonally the outer corner cell is part of the ring)."""
    count = max(16, int(math.ceil(2.0 * math.pi * cells * 2.0)))
    circle: List[Tuple[int, int]] = []
    for number in range(count):
        angle = 2.0 * math.pi * number / count
        cell = (int(round(cells * math.sin(angle))), int(round(cells * math.cos(angle))))
        if not circle or cell != circle[-1]:
            circle.append(cell)
    while len(circle) > 1 and circle[-1] == circle[0]:
        circle.pop()
    out: List[Tuple[int, int]] = []
    for number, (y0, x0) in enumerate(circle):
        y1, x1 = circle[(number + 1) % len(circle)]
        out.append((y0, x0))
        if y0 != y1 and x0 != x1:                         # a diagonal step: the corner farther from the centre joins the two
            first, second = (y0, x1), (y1, x0)
            out.append(first if first[0] ** 2 + first[1] ** 2 >= second[0] ** 2 + second[1] ** 2 else second)
    return tuple(out)


@functools.lru_cache(maxsize=64)
def _within(cells: int) -> np.ndarray:
    """bool [2 * cells + 1, 2 * cells + 1]: the cells the ring of radius `cells` encloses (the ring itself is not
    among them) - what a via whose antipad lies inside that ring takes out of a plane."""
    size = 2 * cells + 1
    wall = np.zeros((size, size), dtype=bool)
    for dy, dx in _ring(cells):
        wall[cells + dy, cells + dx] = True
    labels, _count = ndimage.label(~wall)                 # edge neighbours: the ring is closed for them
    inside = labels == labels[cells, cells]
    inside.setflags(write=False)
    return inside


def _arc_counts(solid: np.ndarray, cells: int, box: Optional[Tuple[int, int, int, int]] = None) -> np.ndarray:
    """uint8, for every cell of `solid` (or of its part `box` = (y0, y1, x0, x1)): how many separate stretches of
    the ring of radius `cells` round that cell are NOT solid copper while another part of the ring is. 0: the ring
    is all copper or holds none; 1: a disc there would touch one gap (a hole, the edge) at one place - it only
    makes that gap larger; 2 or more: it would join two gaps, or one gap at two places - a way through the copper
    is closed (the cell is no site for a via whose antipad is that disc). Outside the array there is no copper."""
    ring = _ring(cells)
    height, width = solid.shape
    y0, y1, x0, x1 = box if box is not None else (0, height, 0, width)
    rows, columns = y1 - y0, x1 - x0
    padded = np.zeros((rows + 2 * cells, columns + 2 * cells), dtype=bool)
    from_y0, from_y1 = max(0, y0 - cells), min(height, y1 + cells)
    from_x0, from_x1 = max(0, x0 - cells), min(width, x1 + cells)
    if from_y0 < from_y1 and from_x0 < from_x1:
        padded[from_y0 - (y0 - cells):from_y1 - (y0 - cells), from_x0 - (x0 - cells):from_x1 - (x0 - cells)] = \
            solid[from_y0:from_y1, from_x0:from_x1]
    views = [padded[cells + dy:cells + dy + rows, cells + dx:cells + dx + columns] for dy, dx in ring]
    counts = np.zeros((rows, columns), dtype=np.uint8)
    for number in range(len(ring)):                      # a change from copper to no copper along the ring opens a stretch
        counts += views[number] & ~views[(number + 1) % len(ring)]
    return counts


def ring_cells(radius: float, step: float) -> int:
    """The radius in cells of the smallest ring that lies outside a disc of `radius` mm on a grid of `step` mm: a
    cell of a ring of n cells is at least n - 0.71 cells from the centre. (One cell more than needed costs copper the
    model takes for gone: on the 0.1 mm grid of video_4layer a pocket of 0.12 mm2 between three vias went unseen,
    2026-12-01.)"""
    return max(2, int(math.ceil(radius / step + 0.71 - 1e-9)))


def via_passes_region(outside, depth, antipad: float, width: Optional[float], thickness: float):
    """THE rule for a via of another net at a supply REGION (ACCEPTANCE_NOTES N-023), cell by cell - the router
    (Fields.via_ok, Fields.zone_verdict), the escape check and the estimate of pcbx.congestion all ask this function.

    outside     distance (mm) of the via's centre to the region's fill, <= 0 inside it (array or number)
    depth       how deep (mm) the centre lies in the region's copper: the distance to the nearest edge or hole of the
                fill and to the antipad of every via that stands in it already
    antipad     the radius (mm) the via takes out of the fill: half its land + max(clearance of its net, the zone's)
    width       the width (mm) the whole current of the region's net needs on this layer (rules.json `width_mm`, not
                below `width_min_mm`); None = not known - then no via passes that touches the fill
    thickness   the zone's minimum thickness (mm): copper narrower than that KiCad does not fill

    True where the via does not touch the fill at all, or where copper at least `width` + `thickness` wide lies all
    round its antipad (sufficient: no neck is made, nothing is cut)."""
    passes = np.asarray(outside) >= antipad - TOL
    if width is not None:
        passes = passes | (np.asarray(depth) >= antipad + width + thickness - TOL)
    return passes


def via_passes_plane(solid: np.ndarray, antipad: float, thickness: float, step: float) -> np.ndarray:
    """THE rule for a via of another net in a supply PLANE or a GROUND PLANE (N-023f), cell by cell: bool, True where
    the antipad (radius `antipad` mm, grown by half the zone's minimum `thickness`) touches at most ONE gap of the
    plane's copper at one place - a second one would close a way through the copper (a row of vias cuts a plane so).
    `solid`: bool, the plane's copper on a grid of `step` mm without the webs narrower than `thickness` and without
    the antipads of the vias that stand in it already. (Fields keeps the counts per ring: Fields._arcs.)"""
    return _arc_counts(solid, ring_cells(antipad + thickness / 2.0, step)) <= 1


class Fields:
    """The distance fields of one board state (see the module text). Layers are indexed in stack order."""

    def __init__(self, board, rules, exact=None, step: Optional[float] = None, reach: float = 1.0, regions: Sequence[object] = (),
                 planes: Sequence[Tuple[object, str]] = (), grounds: Sequence[Tuple[object, str]] = (),
                 rules_json: Optional[dict] = None):
        """`regions`: the supply zones that are regions on an inner layer (ACCEPTANCE_NOTES N-021 / N-023) - the same
        zones the exact check was given; `planes`: (zone, layer name) of a board-wide supply plane; `grounds`: (zone,
        layer name) of a ground plane; `rules_json`: the result of pcbx.rules.derive - the width a region's net needs
        (without it no via of another net passes a region). What a track and a via of another net may do there: the
        module text. `step`: the cell in mm; None = grid_step(board): 0.05 mm (v1: coarser on a board so large that
        the fields would not fit the memory budget; v2, NO_MEMORY_BOUND: coarser only where the time limit of the
        run this process works on does not hold the passes of the search - `grid_step`, `run_limit`)."""
        from .exact import Exact
        step = grid_step(board) if step is None else float(step)
        self.board, self.rules = board, rules
        self.regions = list(regions)
        self.planes = list(planes)
        self.grounds = list(grounds)
        self.rules_json = rules_json
        self._area_cache: Dict[tuple, tuple] = {}         # (zone uuid, layer, radius) -> (window, distance): a fill does not change
        self._depth_cache: Dict[tuple, np.ndarray] = {}   # (zone uuid, layer) -> depth in the saved fill
        self._pair_clearance: Dict[tuple, float] = {}
        self.areas: List[_Area] = []
        self.exact = exact if exact is not None else Exact(board, rules, regions=[zone.uuid for zone in self.regions])
        self.layers = list(board.copper_layers)
        self.layer_index = {name: number for number, name in enumerate(self.layers)}
        self.reach = float(reach)
        outline = board.outline
        bounds = outline.bounds if outline is not None and not outline.is_empty else board.bounds()
        self.grid = Grid(bounds, step, margin=2 * step)
        self.nets: Dict[str, int] = {"": 0}
        limits = rules.board
        self.hole_clearance = float(limits.get("hole_clearance") or 0.0)
        self.hole_to_hole = float(limits.get("hole_to_hole") or 0.0)
        self.edge_clearance = float(limits.get("edge_clearance") or 0.0)
        self.extras: List[list] = []                      # copper that is in the fields only: [geometry, radius, net, lo, hi, cache]
        self.rebuild()

    # ------------------------------------------------------------------ building
    def net_id(self, net: str) -> int:
        number = self.nets.get(net or "")
        if number is None:
            number = self.nets[net] = len(self.nets)
        return number

    def rebuild(self) -> None:
        """All fields from the board as the exact check sees it now (after a rip-up, or when in doubt)."""
        grid, count = self.grid, len(self.layers)
        shape3 = (count, grid.ny, grid.nx)
        self.d1 = np.full(shape3, INF, dtype=np.float32)
        self.n1 = np.full(shape3, -1, dtype=np.int32)
        self.d2 = np.full(shape3, INF, dtype=np.float32)
        self.h1 = np.full(grid.shape, INF, dtype=np.float32)
        self.hn1 = np.full(grid.shape, -1, dtype=np.int32)
        self.h2 = np.full(grid.shape, INF, dtype=np.float32)
        self.edge = np.full(grid.shape, INF, dtype=np.float32)
        self.keep_track: Dict[int, np.ndarray] = {}
        self.keep_via = np.full(grid.shape, INF, dtype=np.float32)
        self.smd = np.full(grid.shape, INF, dtype=np.float32)
        exact = self.exact
        smd = set(exact.smd_labels)
        vias: List[tuple] = []
        for geometry, radius, net, kind, label, lo, hi in exact.copper_rows():
            if kind == "Zone":
                continue                                  # a supply region: kept as an area of its own, below
            if kind == "Via":
                vias.append((float(geometry.x), float(geometry.y), float(radius), net, lo, hi))
            stamped = self._copper(geometry, radius, net, lo, hi)
            if stamped is not None and kind == "Pad" and label in smd:
                (iy0, iy1, ix0, ix1), distance = stamped        # the same exact distance serves "a via may not sit in a pad"
                view = self.smd[iy0:iy1, ix0:ix1]
                np.minimum(view, distance, out=view, where=distance < self.reach)
        for geometry, radius, net, _kind, _label, _lo, _hi in exact.hole_rows():
            self._hole(geometry, radius, net)
        for entry in self.extras:
            self._extra(entry)
        # supply regions, supply planes and ground planes (N-023): areas of their own, from the fill KiCad saved; the
        # vias the board has since that fill (laid by this router, kept through a rip-up) are cut out of them again
        self._build_areas()
        for x, y, radius, net, lo, hi in vias:
            self._pierce(x, y, radius, net, lo, hi)
        outline = exact.outline
        self.inside = rasterise(outline, grid) if outline is not None else np.ones(grid.shape, dtype=bool)
        for geometry, radius in exact.edge_rows():        # the outline's lines; a Margin graphic counts with half its stroke
            self._stamp2(self.edge, geometry, float(radius), self.reach + self.edge_clearance)
        for outline_, _bounds, numbers, tracks, vias, _name in exact.areas:
            if tracks:
                for number in numbers:
                    if number not in self.keep_track:
                        self.keep_track[number] = np.full(grid.shape, INF, dtype=np.float32)
                    self._stamp2(self.keep_track[number], outline_, 0.0, self.reach)
            if vias:
                self._stamp2(self.keep_via, outline_, 0.0, self.reach)

    def _window(self, geometry, grow: float):
        minx, miny, maxx, maxy = geometry.bounds
        return self.grid.window(minx - grow, miny - grow, maxx + grow, maxy + grow)

    def _stamp2(self, field: np.ndarray, geometry, radius: float, reach: float) -> None:
        """field = min(field, distance to the geometry less its radius), within `reach` of it. A line of many
        segments and the rings of a polygon are stamped segment by segment, each in its own small window."""
        kind = geometry.geom_type
        if kind in ("MultiLineString", "MultiPolygon", "GeometryCollection", "MultiPoint"):
            for part in geometry.geoms:
                self._stamp2(field, part, radius, reach)
            return
        if kind == "Polygon":
            for ring in (geometry.exterior, *geometry.interiors):
                self._stamp2(field, ring, radius, reach)
            window = self._window(geometry, 0.0)
            if window is not None:
                iy0, iy1, ix0, ix1 = window
                xs, ys = self.grid.centres(window)
                view = field[iy0:iy1, ix0:ix1]
                np.minimum(view, np.float32(-radius), out=view, where=shapely.contains_xy(geometry, xs, ys))
            return
        if kind in ("LineString", "LinearRing"):
            coords = np.asarray(geometry.coords)
            for index in range(len(coords) - 1):
                ax, ay, bx, by = coords[index][0], coords[index][1], coords[index + 1][0], coords[index + 1][1]
                grow = radius + reach
                window = self.grid.window(min(ax, bx) - grow, min(ay, by) - grow, max(ax, bx) + grow, max(ay, by) + grow)
                if window is None:
                    continue
                iy0, iy1, ix0, ix1 = window
                xs, ys = self.grid.centres(window)
                distance = (_to_segment(xs, ys, ax, ay, bx, by) - radius).astype(np.float32)
                view = field[iy0:iy1, ix0:ix1]
                np.minimum(view, distance, out=view, where=distance < reach)
            return
        window = self._window(geometry, radius + reach)
        if window is None:
            return
        iy0, iy1, ix0, ix1 = window
        xs, ys = self.grid.centres(window)
        distance = (distance_to(geometry, xs, ys) - radius).astype(np.float32)
        view = field[iy0:iy1, ix0:ix1]
        np.minimum(view, distance, out=view, where=distance < reach)

    @staticmethod
    def _nearest_two(first: np.ndarray, owner: np.ndarray, second: np.ndarray, distance: np.ndarray, net: int, reach: float) -> None:
        """Put a piece of net `net` into (nearest, its net, nearest of another net)."""
        near = distance < reach
        same = near & (owner == net)
        improve = same & (distance < first)
        first[improve] = distance[improve]
        other = near & ~same
        closer = other & (distance < first)
        second[closer] = first[closer]
        first[closer] = distance[closer]
        owner[closer] = net
        behind = other & ~closer & (distance < second)
        second[behind] = distance[behind]

    def _copper(self, geometry, radius: float, net: str, lo: int, hi: int):
        """Put a piece of copper into the fields of its layers. -> (window, distance in the window) or None."""
        reach = self.reach
        window = self._window(geometry, radius + reach)
        if window is None:
            return None
        iy0, iy1, ix0, ix1 = window
        xs, ys = self.grid.centres(window)
        distance = (distance_to(geometry, xs, ys) - radius).astype(np.float32)
        number = self.net_id(net)
        for layer in range(max(lo, 0), min(hi, len(self.layers) - 1) + 1):
            self._nearest_two(self.d1[layer, iy0:iy1, ix0:ix1], self.n1[layer, iy0:iy1, ix0:ix1],
                              self.d2[layer, iy0:iy1, ix0:ix1], distance, number, reach)
        return window, distance

    def _area_distance(self, zone, layer: str, radius: float):
        """(window, distance of the cells in it to the fill of `zone` on `layer`, less `radius`) or None. The rings of
        the fill are stamped segment by segment (a plane has thousands), the result is kept: a saved fill does not
        change while the router works."""
        key = (zone.uuid, layer, round(float(radius), 4))
        if key not in self._area_cache:
            fill = zone.fill(layer)
            window = None if fill is None or fill.is_empty else self._window(fill, radius + self.reach)
            if window is None:
                self._area_cache[key] = None
            else:
                field = np.full(self.grid.shape, INF, dtype=np.float32)
                self._stamp2(field, fill, radius, self.reach)
                iy0, iy1, ix0, ix1 = window
                self._area_cache[key] = (window, field[iy0:iy1, ix0:ix1].copy())
        return self._area_cache[key]

    # ------------------------------------------------------------------ supply regions and planes (N-023)
    def _build_areas(self) -> None:
        """The areas from the fills KiCad saved (see _Area). A zone that is a plane on one layer and a region on
        another is each where it is; an outer layer of a region zone stays closed for the vias of other nets (the
        rule and its widths are about inner layers)."""
        self.areas = []
        inner = set(self.layers[1:-1])
        kinds: Dict[tuple, tuple] = {}
        for zone in self.regions:
            for layer in zone.layers:
                kinds[(zone.uuid, layer)] = (zone, layer, "region")
        for zone, layer in self.planes:
            kinds[(zone.uuid, layer)] = (zone, layer, "plane")
        for zone, layer in self.grounds:
            kinds.setdefault((zone.uuid, layer), (zone, layer, "ground"))
        for zone, layer, kind in kinds.values():
            number = self.layer_index.get(layer)
            stamped = self._area_distance(zone, layer, 0.0) if number is not None and zone.net else None
            if stamped is None:
                continue
            window, outside = stamped
            area = _Area(zone, self.net_id(zone.net), number, kind, window, outside)
            depth = self._depth_of(zone, layer, outside)
            if kind == "region":
                area.depth = depth.copy()
                area.width = self._region_width(zone.net, layer) if layer in inner else None
            else:
                area.solid = depth >= area.thickness / 2.0 - TOL
            self.areas.append(area)
        self._areas_by_layer: Dict[int, List[_Area]] = {}
        for area in self.areas:
            self._areas_by_layer.setdefault(area.number, []).append(area)

    def _depth_of(self, zone, layer: str, outside: np.ndarray) -> np.ndarray:
        """float32: how deep (mm) each cell of the window lies in the fill KiCad saved - the distance to the nearest
        cell outside it, less one cell (the edge of the copper lies somewhere between the two: the careful side)."""
        key = (zone.uuid, layer)
        if key not in self._depth_cache:
            cells = ndimage.distance_transform_edt(outside <= 0.0)
            self._depth_cache[key] = (np.maximum(cells - 1.0, 0.0) * self.grid.step).astype(np.float32)
        return self._depth_cache[key]

    def _region_width(self, net: str, layer: str) -> Optional[float]:
        """The width (mm) the whole current of a region's net needs on the layer: rules.json `width_mm` (the trunk as
        laid), never below `width_min_mm`; for a net rules.json does not have, the track width of the project's own
        rules. None without rules.json: the width is not known."""
        if self.rules_json is None:
            return None
        entry = (self.rules_json.get("nets") or {}).get(net)
        if entry:
            value = max(float((entry.get("width_mm") or {}).get(layer) or 0.0), float((entry.get("width_min_mm") or {}).get(layer) or 0.0))
            if value > 0.0:
                return value
        return float(self.rules.for_net(net, layer).track_width)

    def _clearance_to(self, area: _Area, net: str) -> float:
        """What KiCad's fill keeps between the zone of an area and copper of `net`: the larger of the zone's clearance
        and the clearance of the rules between the two nets."""
        key = (net, area.net)
        if key not in self._pair_clearance:
            try:
                between = float(self.rules.clearance(net, area.net))
            except Exception:
                between = 0.0
            self._pair_clearance[key] = between
        return max(area.clearance, self._pair_clearance[key])

    def _pierce(self, x: float, y: float, land: float, net: str, lo: int, hi: int) -> None:
        """A via at (x, y) takes its antipad out of the areas of other nets on its layers: the copper round it is
        less deep from now on, and a plane has one more gap."""
        grid = self.grid
        for area in self.areas:
            if not lo <= area.number <= hi or area.net == net:
                continue
            antipad = land + self._clearance_to(area, net)
            iy0, iy1, ix0, ix1 = area.window
            if area.depth is None:
                self._pierce_plane(area, x, y, antipad + area.thickness / 2.0)
                continue
            reach = antipad + (area.width or 0.0) + area.thickness + 1.5
            window = grid.window(x - reach, y - reach, x + reach, y + reach)
            if window is None:
                continue
            jy0, jy1, jx0, jx1 = max(window[0], iy0), min(window[1], iy1), max(window[2], ix0), min(window[3], ix1)
            if jy0 >= jy1 or jx0 >= jx1:
                continue
            xs, ys = grid.centres((jy0, jy1, jx0, jx1))
            distance = np.hypot(xs - x, ys - y)
            part = (slice(jy0 - iy0, jy1 - iy0), slice(jx0 - ix0, jx1 - ix0))
            view = area.depth[part]
            np.minimum(view, (distance - antipad).astype(np.float32), out=view)

    def _ring_cells(self, radius: float) -> int:
        return ring_cells(radius, self.grid.step)

    def _pierce_plane(self, area: _Area, x: float, y: float, radius: float) -> None:
        """Cut the gap of a via out of the copper of a plane: every cell the via's ring encloses (the antipad grown by
        half the minimum thickness, and the cell or two between it and the ring - the careful side: what a later
        via finds is never more copper than there is)."""
        cells = self._ring_cells(radius)
        ix, iy = self.grid.cell(x, y)
        iy0, iy1, ix0, ix1 = area.window
        jy0, jy1, jx0, jx1 = max(iy - cells, iy0), min(iy + cells + 1, iy1), max(ix - cells, ix0), min(ix + cells + 1, ix1)
        if jy0 >= jy1 or jx0 >= jx1:
            return
        hit = _within(cells)[jy0 - (iy - cells):jy1 - (iy - cells), jx0 - (ix - cells):jx1 - (ix - cells)]
        view = area.solid[jy0 - iy0:jy1 - iy0, jx0 - ix0:jx1 - ix0]
        if not (view & hit).any():
            return                                        # the saved fill has this gap already (a via older than the fill)
        view[hit] = False
        for ring, counts in area.arcs.items():            # the counts round the new gap, for every ring in use
            grow = ring + 2
            box = (max(0, jy0 - iy0 - grow), min(iy1 - iy0, jy1 - iy0 + grow), max(0, jx0 - ix0 - grow), min(ix1 - ix0, jx1 - ix0 + grow))
            counts[box[0]:box[1], box[2]:box[3]] = _arc_counts(area.solid, ring, box)

    def _arcs(self, area: _Area, radius: float) -> np.ndarray:
        """The arc counts (see _arc_counts) of a plane for a disc of `radius` mm: the ring lies one cell outside it."""
        cells = self._ring_cells(radius)
        counts = area.arcs.get(cells)
        if counts is None:
            counts = area.arcs[cells] = _arc_counts(area.solid, cells)
        return counts

    def zone_verdict(self, net: str, at: Pt, size: float, clearance: float, earlier: Sequence[tuple] = ()) -> Optional[str]:
        """May a through via of `net` stand at `at` as far as the supply regions and the planes go? None: yes - the
        test of via_ok at one place, with the vias of `earlier` [(at, size, net)] (candidates of the same connection,
        not laid yet) taken as laid. Else a text that says what is in the way."""
        land = size / 2.0
        ix, iy = self.grid.cell(*at)
        net_id = self.nets.get(net or "", -2)
        for area in self.areas:
            iy0, iy1, ix0, ix1 = area.window
            if area.net_id == net_id or not (iy0 <= iy < iy1 and ix0 <= ix < ix1):
                continue
            jy, jx = iy - iy0, ix - ix0
            antipad = land + max(clearance, area.clearance)
            name = f"{area.kind} of {area.net} on {self.layers[area.number]}"
            others = [(math.hypot(at[0] - spot[0], at[1] - spot[1]), other_size / 2.0 + max(clearance, area.clearance))
                      for spot, other_size, other_net in earlier if other_net != area.net]
            if area.depth is not None:
                depth = min([float(area.depth[jy, jx])] + [gap - other for gap, other in others])
                if bool(via_passes_region(float(area.outside[jy, jx]), depth, antipad, area.width, area.thickness)):
                    continue                              # beside the fill, or deep enough in its copper
                if area.width is None:
                    return f"{name}: no via of another net passes it (the width its current needs is not known)"
                return (f"{name}: {max(depth - antipad, 0.0):.2f} mm of its copper round the antipad, "
                        f"{area.width + area.thickness:.2f} mm are needed for its current")
            radius = antipad + area.thickness / 2.0
            if int(self._arcs(area, radius)[jy, jx]) > 1:
                return f"{name}: the antipad would join two gaps of its copper - a cut"
            if any(gap < radius + other + area.thickness / 2.0 + self.grid.step for gap, other in others):
                return f"{name}: two vias of one connection closer than the copper between them has to be wide"
        return None

    def _hole(self, geometry, radius: float, net: str) -> None:
        reach = self.reach + max(self.hole_clearance, self.hole_to_hole)
        window = self._window(geometry, radius + reach)
        if window is None:
            return
        iy0, iy1, ix0, ix1 = window
        xs, ys = self.grid.centres(window)
        distance = (distance_to(geometry, xs, ys) - radius).astype(np.float32)
        self._nearest_two(self.h1[iy0:iy1, ix0:ix1], self.hn1[iy0:iy1, ix0:ix1], self.h2[iy0:iy1, ix0:ix1], distance,
                          self.net_id(net), reach)

    def add_extra(self, geometry, radius: float, net: str, lo: int, hi: int) -> None:
        """Copper of `net` that exists for the fields only (it stays through rebuild()): a guarded thermal spoke, the
        reference under a fast track, a supply region that is planned but not filled yet (a polygon)."""
        entry = [geometry, float(radius), net, int(lo), int(hi), None]
        self.extras.append(entry)
        self._extra(entry)

    def _extra(self, entry: list) -> None:
        geometry, radius, net, lo, hi, cached = entry
        if geometry.geom_type not in ("Polygon", "MultiPolygon"):
            self._copper(geometry, radius, net, lo, hi)
            return
        if cached is None:                                # an area: ring by ring, once (it does not change)
            window = self._window(geometry, radius + self.reach)
            if window is None:
                return
            field = np.full(self.grid.shape, INF, dtype=np.float32)
            self._stamp2(field, geometry, radius, self.reach)
            iy0, iy1, ix0, ix1 = window
            cached = entry[5] = (window, field[iy0:iy1, ix0:ix1].copy())
        (iy0, iy1, ix0, ix1), distance = cached
        number = self.net_id(net)
        for layer in range(max(lo, 0), min(hi, len(self.layers) - 1) + 1):
            self._nearest_two(self.d1[layer, iy0:iy1, ix0:ix1], self.n1[layer, iy0:iy1, ix0:ix1],
                              self.d2[layer, iy0:iy1, ix0:ix1], distance, number, self.reach)

    # ------------------------------------------------------------------ new copper of the router
    def add_track(self, start: Pt, end: Pt, width: float, layer: str, net: str) -> None:
        from .exact import track_geometry as _track_geometry
        number = self.layer_index[layer]
        self._copper(_track_geometry(tuple(start), tuple(end)), width / 2.0, net, number, number)

    def add_via(self, at: Pt, size: float, drill: float, net: str, layers: Optional[Sequence[str]] = None) -> None:
        first, last = layers or (self.layers[0], self.layers[-1])
        lo, hi = sorted((self.layer_index[first], self.layer_index[last]))
        point = shapely.Point(tuple(at))
        self._copper(point, size / 2.0, net, lo, hi)
        self._hole(point, drill / 2.0, net)
        self._pierce(float(at[0]), float(at[1]), size / 2.0, net, lo, hi)      # N-023: the next via sees this one's antipad

    # ------------------------------------------------------------------ questions
    def foreign(self, net: str, layer: Optional[int] = None) -> np.ndarray:
        """Distance to the nearest copper of another net: [layers, ny, nx], or [ny, nx] for one layer."""
        number = self.nets.get(net or "", -2)
        if layer is None:
            return np.where(self.n1 == number, self.d2, self.d1)
        return np.where(self.n1[layer] == number, self.d2[layer], self.d1[layer])

    def foreign_hole(self, net: str) -> np.ndarray:
        number = self.nets.get(net or "", -2)
        return np.where(self.hn1 == number, self.h2, self.h1)

    def passable(self, net: str, half_width, clearance: float, slack: float = 0.0, layers: Optional[Iterable[str]] = None) -> np.ndarray:
        """uint8 [layers, ny, nx]: 1 where the centre line of a track of the net may run.
        `half_width`: one value or one per layer; `slack` loosens every limit (the search may propose within half a
        cell of a limit; the exact check decides); `layers`: the layers the net may use (others are closed)."""
        count = len(self.layers)
        halves = [float(half_width)] * count if np.isscalar(half_width) else [float(value) for value in half_width]
        allowed = set(self.layers) if layers is None else set(layers)
        out = np.zeros(self.d1.shape, dtype=np.uint8)
        holes = self.foreign_hole(net)
        net_id = self.nets.get(net or "", -2)
        for number, name in enumerate(self.layers):
            if name not in allowed:
                continue
            half = halves[number]
            free = self.foreign(net, number) >= half + clearance - slack - TOL
            free &= holes >= half + self.hole_clearance - slack - TOL
            free &= self.edge >= half + self.edge_clearance - slack - TOL
            free &= self.inside
            if number in self.keep_track:
                free &= self.keep_track[number] >= half - slack - TOL
            for area in self._areas_by_layer.get(number, ()):
                # no track of another net in or beside the fill of a supply region or plane: the larger of the net's
                # clearance and the ZONE's (N-023i - what a track takes from beside a supply zone counts as lost)
                if area.kind == "ground" or area.net_id == net_id:
                    continue
                iy0, iy1, ix0, ix1 = area.window
                free[iy0:iy1, ix0:ix1] &= area.outside >= half + max(clearance, area.clearance) - slack - TOL
            out[number] = free
        return out

    def via_ok(self, net: str, size: float, drill: float, clearance: float, slack: float = 0.0, in_pad: bool = False) -> np.ndarray:
        """uint8 [ny, nx]: 1 where the centre of a through via of the net may be. Supply regions and planes of other
        nets: see the module text (N-023) - the limits there are not loosened by `slack`."""
        land, hole = size / 2.0, drill / 2.0
        foreign = self.foreign(net).min(axis=0)
        free = foreign >= max(land + clearance, hole + self.hole_clearance) - slack - TOL
        free &= self.foreign_hole(net) >= land + self.hole_clearance - slack - TOL
        free &= self.h1 >= hole + self.hole_to_hole - slack - TOL
        free &= self.edge >= land + self.edge_clearance - slack - TOL
        free &= self.inside
        free &= self.keep_via >= land - slack - TOL
        if not in_pad:
            free &= self.smd >= hole - slack + TOL
        net_id = self.nets.get(net or "", -2)
        for area in self.areas:
            if area.net_id == net_id:
                continue
            iy0, iy1, ix0, ix1 = area.window
            antipad = land + max(clearance, area.clearance)
            view = free[iy0:iy1, ix0:ix1]
            if area.depth is not None:                    # a region: beside the fill, or deep enough in its copper
                view &= via_passes_region(area.outside, area.depth, antipad, area.width, area.thickness)
            else:                                         # a plane: no antipad that joins two gaps (a fence, N-023f)
                view &= self._arcs(area, antipad + area.thickness / 2.0) <= 1
        return free.astype(np.uint8)


class ViaField:
    """Where a through via of one net may be placed, computed once and then only indexed (CASE-003)."""

    def __init__(self, fields: Fields, net: str, size: float, drill: float, clearance: float, slack: float = 0.0, in_pad: bool = False):
        self.fields, self.grid = fields, fields.grid
        self.net, self.size, self.drill = net, size, drill
        self.ok = fields.via_ok(net, size, drill, clearance, slack, in_pad)

    def free(self, xs, ys) -> np.ndarray:
        """bool array: may a via be at each of the points (mm)? Points outside the board are not free."""
        grid = self.grid
        ix = np.rint(np.asarray(xs, dtype=float) / grid.step).astype(np.int64) - grid.ix0
        iy = np.rint(np.asarray(ys, dtype=float) / grid.step).astype(np.int64) - grid.iy0
        inside = (ix >= 0) & (ix < grid.nx) & (iy >= 0) & (iy < grid.ny)
        out = np.zeros(ix.shape, dtype=bool)
        out[inside] = self.ok[iy[inside], ix[inside]] != 0
        return out

    def at(self, x: float, y: float) -> bool:
        ix, iy = self.grid.cell(x, y)
        return self.grid.inside(ix, iy) and bool(self.ok[iy, ix])
