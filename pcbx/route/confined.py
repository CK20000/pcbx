"""
pcbx.route.confined - v1's own router with an AREA as its world (task B-304, item F3-3; swarm/INTERFACES.md B.6, the
answer to A.5; switch V2-ROUTE-CONFINED).

    result = confined(board, design, rules, classes, layer_plan,
                      keep_in=polygon, layers=["F.Cu", "B.Cu"], nets=None,
                      exits=[{"net": "/SCK", "at": [x, y], "layer": "F.Cu", "width_mm": 0.15}],
                      closed=[{"layer": "F.Cu" | None, "polygon": polygon}],
                      via_sites=None | [[x, y], ...], time_limit_s=None, apply=True)

`board`      the pcbx.board.Board the copper is laid on, through the model: `board.mark()` before the call and
             `board.undo(mark)` after it take everything back; `apply=False` does that itself and returns the same
             result. Pass the board AS KICAD FILLED IT where the area has pours or planes (v1's placer does:
             pcbx.place.placer.filled_copy) - a pour that is not filled joins nothing for the router.
`design`     the pcbx.designrules.Rules of that board (what v1's Router takes first: the rules KiCad will enforce);
`rules`      the rules.json dict of pcbx.rules.derive (widths, vias, allowed layers, currents); `classes` of
             pcbx.classify.classify_nets; `layer_plan` of pcbx.layerplan.plan (or None).
`keep_in`    a shapely polygon (holes allowed) or a list of [x, y]: the area. `layers`: its copper layers (None: all).
`nets`       the nets to lay. None: every net with two or more ends in the area (pads on a layer of the area whose
             centre lies in it, and exits) - except the nets that live on a plane or a supply region the board does
             not have yet (they leave by a via: the fan-out, B.1; listed under `skipped`). Nets that are not laid are
             obstacles as they stand, and nothing of them is touched.
`exits`      one more END of a net: a point on (or in) the area that a track of the net has to end ON, on `layer`,
             `width_mm` wide (None: the net's own width there). The landing of an exit is kept free for its net.
`closed`     polygons no copper of the laid nets may enter, on one layer or (None) on all. An exit may lie ON the
             edge of a closed polygon of its layer (the board job between proven areas: `keep_in` the outline, every
             proven area closed on ITS layers, its pins the exits): the run to that exit is let off there as at the
             edge of the area - its centre line stays out of the polygon, its copper stands over the edge by half
             a width; the other layers under the polygon are free.
`via_sites`  None: a via wherever the rules allow one inside the area. A list: a via only on the CELL of one of these
             points - the router's vias stand on its grid (cell centres are multiples of the grid step, 0.05 mm on
             all but very large boards: a site given on that grid is met exactly, another within half a cell).
`placed`     (B-413, HR-SI-05) the references of the parts the run has placed or moved - the judge's `moved_parts`.
             The nets the judge counts as noisy (switch nodes, USB, video) then keep 3.0 mm from the pads of the
             SENSITIVE ones among them in what this route lays (pcbx.route.noise - behind its own switch
             V2-NOISE-KEPT-OFF, which is asked only where such a part and such a net are on the board); the result
             says so under `noise_kept_off`: {parts, limit_mm, copper, said, error}. None: nothing is kept off.

WHAT IS HELD (and tested, pcbx/tests/test_route_confined.py):
  * no copper of the laid nets outside `keep_in`, in a `closed` polygon or on a layer that is not the area's - the
    COPPER, not its centre line: a centre line keeps half its width from the edge (the CHECKER's measure
    copper_inside_area asks exactly that of the nets that live in the area). ONE place is let off: the run to an
    exit - an exit lies ON the edge, a net that has one leaves the area anyway; there the centre line stays in the
    area and the copper stands over the edge by half a width. A pad that lies nearer to the edge than half a track
    is left from its own copper further in (every cell of a pad is a place to start); a pad that lies wholly in
    that band stays open, and its row names the `area` as what hems it;
  * a via of the laid nets only on a site, where sites are given (through vias, v1's);
  * an exit is reached by a track that ends on its exact point at its width, or it is `ok: false` with the reason;
  * nets the caller does not name get no copper; pads of a laid net that lie outside the area are no ends
    (`Router.held`), copper of it outside is neither an end nor a start;
  * the same input gives the same copper: the nets in a fixed order (v1's critical order - crystals, pairs, fast
    nets, nets with a current, gate drives - then the others, short first, then by name). Only `time_limit_s` and
    `seconds` depend on the clock.

HOW: it IS pcbx.route.core.Router - the search on the exact fields, the exact check, the transaction - with the area
laid over it in four places, none of them a copy of v1's code:
  1. the two questions the search asks of the fields (`Fields.passable`, `Fields.via_ok`) are answered with the
     area's masks for the laid nets: closed outside the area less half the width and one cell (`confined.edge_cells`),
     closed in and beside a closed polygon, closed on other layers; a via only on a site;
  2. `Router.groups` / `Router.cells` give only what stands in the area as an end;
  3. a guard in `Router.guards` is the EXACT check of the same limits on the pieces before they are written - a
     piece that leaves the area is a problem at that place, the cells round it are closed and the search runs again;
  4. an exit is a target cell with its exact point (`Router.forced`).
Every net is then laid by v1's own functions for its class: `route_net`, `critical.route_pair`,
`critical.without_via_first`, `power.route_power_net` (pads over a plane get their via, the trunk carries the net's
current, a stub a pad's own), `power.fit_again` at the end. `Router.release` is NOT set: a track that would cut a
pad off its pour is refused and goes round (nothing is laid for a net the caller did not name).
B-303, behind V2-FANOUT-FIRST: a pad that HAS A VIA OF ITS OWN to a plane of its net when the call begins - the
fan-out the proof laid before this round (pcbx.fanout.first.for_the_proof), or what the board brought - is read as
v1 reads a pad it released: the pour round it may be cut (`released` in the result names them, sorted; the key is
there only with the switch). Without the switch the call is what it was, byte for byte.
A SECOND CHANCE (`_second_chance`; `second_chance` in the result: [{"net", "took_up", "kept", "open_before",
"open_after"}]): a connection that stays open because a net laid in THIS call lies across its way - an exit whose
landing a neighbour took that had its turn first - is tried once more the other way round: the copper this call laid
for that net's step is taken up, the open net is laid (its exits first), then the other again; kept only where fewer
connections of the two steps are open afterwards, else the board is as it was (v1's rule for a rip-up).
A RIP-UP INSIDE THE AREA (B-318, switch V2-AREA-RIPUP; `_rip_round`; `ripup` in the result): ONE MORE TRY of the
proof (pcbx.area.tries, D-077 - `asks_for_ripup(result)` names the rows that ask for it, inside `ripping()` the round
is laid with it; outside, whatever the switch says, the round is the plain one). The second chance takes a hemming
net up for ONE open net and lays it again at once - where the supply was laid first and boxes the pins of an IC in,
the supply laid again closes the next pin as it closed the first (rp2040_mcu, 2026-12-09: 17 of 18 failing rows
name copper of the round itself - +3V3 seven, GND four, /GPIO26_ADC0 four). The rip-up takes the copper THIS round
laid for the hemming step up ONCE for all the connections it hems, lays those nets first - their exits first - and
the hemming step again after them; where that alone does not help, once more with the two steps that hem those nets
next. KEPT only where fewer connections of all the steps it touched are open afterwards, else the board is as it
was (v1's rule). Never copper of the input, never copper another call laid; a pair is one step; the bound is WORK -
RIP_TRIES attempts a round, each search under the router's own bound of nodes - and no clock: the same board, the
same copper on any machine.
    result["ripup"] = [{"for": [the open nets], "took_up": [[the nets of a step], ...], "kept", "open_before",
                        "open_after"}]          (only inside `ripping()`; [] where nothing asked for it)
AT THE END a pour that hangs on ONE pad of a laid net, where that pad got a track, is tied to the net a second time
by a via on one of the net's tracks (`_tie_pours`; `pours_tied` in the result): KiCad does not count the thermal
spokes of a pad into a piece of fill that joins nothing else, and once the pad has a track that is an error
(`starved_thermal`) the unrouted board did not have - measured on synth_led_2layer.

    result = {"routed": [{"net", "ends": [pad name | "exit:<layer>@<x>,<y>"], "connections", "joined", "complete",
                          "tracks": [{"layer", "start", "end", "width_mm"}], "vias": [[x, y]], "items": [uuid],
                          "laid_mm", "length_mm"}],
              "open":   [{"net", "ends": [a, b], "reason": <blocker class of knowledge/recovery.yaml> | "not_tried",
                          "said": the router's own sentence, "hemmed_by": ["net:<name>" | "part:<ref>" | "edge" |
                          "hole" | "keepout" | "region:<net>" | "area" | "check:<what>"], "at": [x, y] | None,
                          "layer": name | None, "needed_mm": width + 2 clearances | None, "room_mm": mm | None}],
              "exits":  [{"net", "at", "layer", "width_mm", "ok", "said"}],
              "skipped": [{"net", "why"}], "nets": {net: {"connections", "joined", "open"}},
              "totals": {"nets", "connections", "joined", "open"}, "grid_mm", "seconds"}
`routed` has a row for every net that got copper or is complete; `open` one row per connection that is missing.
THE CUT of an open row - where a nudge has to make room (swarm/INTERFACES.md A.6: widen(model, between=
hemmed_by[:2], needed_mm, layer)): where the two pieces have copper on a common layer of the area, the WIDEST way
between them on that layer is searched (pcbx.power.room.throat: a max-bottleneck search on the same exact fields,
the area's edge as a bound). Its narrowest place is `at`, the free width there `room_mm` (0 when even the widest way
runs through copper), `needed_mm` the track with its clearance on both sides, `hemmed_by` what stands on both sides
of that throat, nearest first. Where the two share no layer, or room is not what is missing (a crystal's keep-out, a
pour that would be cut, a layer change without a site), `room_mm` is None and `hemmed_by` / `at` are what the way
through the EMPTY area runs against first (the search once more with nothing but the area's own limits - v1's way of
finding a blocker: pcbx.route.ripup.blockers). `length_mm` is the net's length as KiCad's DRC counts it
(pcbx.tune.length once B-403 is in the tree; until then the sum of the net's track lengths, without its vias),
`laid_mm` the tracks this call laid.
`pours_tied` (one more key of the result): [{"pad", "net", "layer", "tied", "via": [x, y] | None, "said"}] - the pads
that hung alone on a piece of their net's pour and got a track: the via that ties the piece a second time, or why
none could be laid (then KiCad's DRC of the result names the pad).

B-311, behind V2-ROUTE-PAIR-LEGS and ONE MORE TRY OF THE PROOF, NEVER INSTEAD (D-077): only a round that is routed
inside `pcbx.route.pairs.routing()` is laid so - outside it the round is the plain one, and while the switch is on
its result says `pair_lines: [[p, n], ...]` (the pairs it laid by v1's routine: what `pairs.asks(result)` reads).
Inside it (pcbx.route.pairs): a differential pair is laid with THE GEOMETRY ITS PADS TAKE - the
width of its net class and the clearance of its nets where the solution of its impedance is wider than a pad it ends
on (stickhub_hub: 2.195 mm for 90 ohm over 1.51 mm, pads of 0.3 mm), said with the impedance that results - and, where
a part sits in each line (an ESD diode, three ends a net), LEG BY LEG AS A PAIR: the ends of the two nets are matched
in twos, the stations joined by the shortest tree, each leg laid P first and N beside it; what is then open is laid
net by net. `pairs` in the result says it for each pair ({width_mm, gap_mm, laid_as, said, solution, z_diff_ohm,
stations, legs, as_nets}) - a key that is there only in the try. In it an end pad that stands under a crystal
is also HELD BACK (no search is spent on it), and `closed_by_rule` is always in the result.
B-317, WITHOUT A SWITCH (D-059; no copper changes by it): an end pad that stands under a crystal - its anchor inside
the courtyard grown as HR-SI-06 grows it, its net foreign to the crystal - is FOUND (pcbx.route.pairs.closed_pads), and
an `open` row that ends on it says the rule's own sentence, `closed by HR-SI-06: pad D2.2 inside the keep-out of Y1`,
class placement_infeasible, in place of the search's `no path`; `closed_by_rule` lists such pads ([{net, pad, crystal,
said}]) wherever there is one, and is absent where there is none.
NOT YET (said, not hidden): a differential pair that LEAVES through exits is laid net by net (the pair corridor of
v1 joins two pads); a blind or buried via is not laid (v1 lays through vias); the sense pads of a shunt are held
back as v1 holds them (an `open` row, class placement_infeasible).
"""
from __future__ import annotations

import contextlib
import math
import time
from typing import Callable, Dict, List, Optional, Sequence, Tuple

import numpy as np
import shapely
from shapely.geometry import LineString, Point, Polygon
from shapely.ops import nearest_points, unary_union
from shapely.prepared import prep

from .. import improve, params
from ..power import room as room_module
from . import critical as critical_module
from . import values as _values    # noqa: F401 - the parameters of this module are declared there
from . import pairs as pairs_module
from . import power as power_module
from . import recovery as recovery_module
from . import ripup as ripup_module
from .core import MAX_NODES, NO_VIA_COST, Router, Transaction
from .grid import TOL, rasterise
from .search import find_path

Pt = Tuple[float, float]
Cell = Tuple[int, int, int]

SWITCH = "V2-ROUTE-CONFINED"
FANOUT_FIRST = "V2-FANOUT-FIRST"     # B-303: with it a pad that has a via of its own to a plane is read as v1's `released`
RIPUP = "V2-AREA-RIPUP"              # B-318: the rip-up inside an area - one more try of the proof (`ripping`)
RIP_TRIES = 6                        # ASSUMED: attempts of the rip-up in one round - the bound is work, never seconds
RIP_TOGETHER = 3                     # ASSUMED: hemming steps taken up together at most (the first alone is tried before)
RIPPED_FOR = ("end_boxed_in", "short_of_room", "ends_free_no_path")     # the classes of an open row a rip-up can answer -
#                                      the third MEASURED (2026-12-10, the rip-up's own scene of three nets): a connection
#                                      whose exit a net of the round walls is read `ends_free_no_path` with that net as
#                                      its hemmer; a row the time limit left (`not_tried`) asks for nothing
NOT_TRIED = "not_tried"
OUTSIDE = "outside the area: no end of this routing"
OTHER_LAYER = "inside the area, but its copper is on {layers}: no layer of the area"
ON_EDGE_MM = 0.001              # a centre line nearer than this to the edge of a closed polygon lies ON the edge, not in the
#                                 polygon (B-307: the run that leaves an exit ALONG the edge - the exit's point is not on the grid)

class ConfinedError(ValueError):
    """An input of `confined` that is not well formed - said with the name of what is wrong."""


class SwitchOff(RuntimeError):
    """`confined` was called while its switch is off: with every v2 switch off pcbx is v1.0.0."""


class _Exit:
    """One exit: an end of a net that is a point. (Its type name is none v1's Router knows - Router.cells skips it.)"""
    __slots__ = ("net", "at", "layer", "width", "said", "first")

    def __init__(self, net: str, at: Pt, layer: str, width: float):
        self.net, self.at, self.layer, self.width = net, at, layer, width
        self.said = ""                                    # why it was not reached
        self.first = False                                # the first end of a net that only passes through the area

    @property
    def name(self) -> str:
        return f"exit:{self.layer}@{self.at[0]:g},{self.at[1]:g}"


def _polygon(value, what: str):
    """A shapely polygon from a shapely geometry or a list of [x, y]."""
    if value is None:
        raise ConfinedError(f"{what} is missing: a shapely polygon or a list of [x, y]")
    if hasattr(value, "geom_type"):
        shape = value
    else:
        try:
            shape = Polygon([(float(point[0]), float(point[1])) for point in value])
        except (TypeError, ValueError, IndexError) as error:
            raise ConfinedError(f"{what} is no list of [x, y] points: {error}") from None
    if not shape.is_valid:
        shape = shape.buffer(0)
    if shape.is_empty or shape.geom_type not in ("Polygon", "MultiPolygon") or shape.area <= 0.0:
        raise ConfinedError(f"{what} is no polygon with an area")
    return shape


def _box(item) -> Optional[Tuple[float, float, float, float]]:
    """The box of a pad, track or via (None for anything else)."""
    kind = type(item).__name__
    if kind == "Track":
        (ax, ay), (bx, by) = item.start, item.end
        return min(ax, bx), min(ay, by), max(ax, bx), max(ay, by)
    if kind == "Via":
        return item.x, item.y, item.x, item.y
    if kind == "Pad":
        for layer in item.copper_layers:
            shape = item.polygon(layer)
            if shape is not None and not shape.is_empty:
                return shape.bounds
        x, y = item.pos
        return x, y, x, y
    return None


def _net_of(group: dict) -> Optional[str]:
    for item in group.get("items") or ():
        net = getattr(item, "net", None)
        if net is not None:
            return net
    return None


class _Area:
    """The area as the router's world: its polygon, layers, closed polygons, via sites and exits, as masks on the
    router's grid (for the search) and as shapes (for the exact check). Everything is computed once and kept."""

    def __init__(self, router, shape, layers: Optional[Sequence[str]], closed: Sequence[Tuple[Optional[int], object]],
                 via_sites: Optional[Sequence[Pt]], exits: Dict[str, List[_Exit]], edge_cells: int, end_cells: int):
        self.router = router
        self.grid = router.grid
        self.step = float(router.grid.step)
        self.shape = shape
        self.bounds = shape.bounds
        self.prepared = prep(shape)
        index = router.fields.layer_index
        wanted = set(router.layers if layers is None else layers)
        self.layer_names = [name for name in router.layers if name in wanted]
        self.layer_numbers = frozenset(index[name] for name in self.layer_names)
        self.nets: set = set()                            # the nets this routing lays (set by `confined`)
        self.margin = int(edge_cells) * self.step
        self.end_room = int(end_cells) * self.step
        self.closed = list(closed)
        self.exits = exits
        self.inside = rasterise(shape.buffer(TOL), self.grid)                  # the cells whose centre lies in the area
        self.loose = rasterise(shape.buffer(self.step), self.grid)             # ... or within a cell of it (an exit lies ON the edge)
        self.sites: Optional[np.ndarray] = None
        if via_sites is not None:
            self.sites = np.zeros(self.grid.shape, dtype=bool)
            for x, y in via_sites:
                ix, iy = self.grid.cell(float(x), float(y))
                if self.grid.inside(ix, iy):
                    self.sites[iy, ix] = True
        self._ends: Dict[str, List[Tuple[float, float, frozenset]]] = {}
        self._room: Dict[float, object] = {}
        self._shrunk: Dict[float, np.ndarray] = {}
        self._shut: Dict[Tuple[int, float], Optional[np.ndarray]] = {}
        self._base: Dict[Tuple[int, float], np.ndarray] = {}
        self._via: Dict[float, np.ndarray] = {}
        self._end_ok: Dict[int, np.ndarray] = {}
        self._pardon: Dict[Tuple[str, int, float], object] = {}
        self._touched: Dict[Tuple[str, int], List[Tuple[object, List[Pt]]]] = {}
        self._open: Dict[Tuple[str, int, float], list] = {}      # (net, layer, half) -> [(window, cells opened round an exit)]
        self._depth: Dict[int, np.ndarray] = {}
        self._inner: Dict[int, object] = {}

    # ------------------------------------------------------------------ what stands in the area
    def has(self, x: float, y: float) -> bool:
        ix, iy = self.grid.cell(float(x), float(y))
        return self.grid.inside(ix, iy) and bool(self.inside[iy, ix])

    def on_layer(self, pad) -> bool:
        index = self.router.fields.layer_index
        return any(index.get(name) in self.layer_numbers for name in pad.copper_layers)

    def is_end(self, pad) -> bool:
        """A pad that is an end of this routing: its centre in the area, copper on a layer of the area."""
        return bool(pad.copper_layers) and self.has(*pad.pos) and self.on_layer(pad)

    def near(self, item) -> bool:
        """May this pad, track or via have copper in the area at all? (its box against the area's box)"""
        box = _box(item)
        if box is None:
            return True
        minx, miny, maxx, maxy = self.bounds
        grow = self.step
        return not (box[2] < minx - grow or box[0] > maxx + grow or box[3] < miny - grow or box[1] > maxy + grow)

    def holds(self, group: dict) -> bool:
        """Is a group of a net's copper (Router.groups) an end here: a pad, a via or a piece of a track of it in the area?"""
        index = self.router.fields.layer_index
        for item in group.get("items") or ():
            kind = type(item).__name__
            if kind == "Pad":
                if self.is_end(item):
                    return True
            elif kind == "Via":
                if self.has(item.x, item.y):
                    return True
            elif kind == "Track":
                if index.get(item.layer) not in self.layer_numbers or not self.near(item):
                    continue
                if self.has(*item.start) or self.has(*item.end) or self.prepared.intersects(LineString([item.start, item.end])):
                    return True
        return False

    def ends(self, net: str) -> List[Tuple[float, float, frozenset]]:
        """(x, y, layer numbers) of the places where copper of the net starts or ends in the area: its pads, its exits."""
        if net not in self._ends:
            index = self.router.fields.layer_index
            found = []
            for pad in self.router.board.net_pads().get(net, []):
                if not self.is_end(pad):
                    continue
                numbers = frozenset(index[name] for name in pad.copper_layers if name in index) & self.layer_numbers
                found.append((float(pad.pos[0]), float(pad.pos[1]), numbers))
            for exit_ in self.exits.get(net) or ():
                found.append((exit_.at[0], exit_.at[1], frozenset([index[exit_.layer]])))
            self._ends[net] = found
        return self._ends[net]

    def leaving(self, net: str) -> List[Tuple[float, float, frozenset]]:
        """(x, y, layer numbers) of the exits of a net: the only places where its centre line may come nearer to the
        edge than half its width (an exit lies ON the edge; a net that has one leaves the area anyway)."""
        index = self.router.fields.layer_index
        return [(exit_.at[0], exit_.at[1], frozenset([index[exit_.layer]])) for exit_ in self.exits.get(net) or ()]

    def exit_cell(self, exit_: _Exit) -> Optional[Cell]:
        ix, iy = self.grid.cell(*exit_.at)
        if not self.grid.inside(ix, iy):
            return None
        return self.router.fields.layer_index[exit_.layer], iy, ix

    # ------------------------------------------------------------------ the masks of the search
    def _shrunk_by(self, distance: float) -> np.ndarray:
        """bool [ny, nx]: the cells at least `distance` inside the area (a cell exactly at the distance counts: the
        fields of v1 call a cell exactly at a limit free, margin 0)."""
        key = round(float(distance), 4)
        if key not in self._shrunk:
            self._shrunk[key] = rasterise(self.shape.buffer(-max(0.0, key - TOL)), self.grid)
        return self._shrunk[key]

    def shut(self, layer: int, grow: float) -> Optional[np.ndarray]:
        """bool [ny, nx]: the cells in a closed polygon of this layer (-1: of any layer) or nearer to one than `grow`
        (a cell exactly at `grow` is free); None where the area has no closed polygon there."""
        key = (int(layer), round(float(grow), 4))
        if key not in self._shut:
            mask = None
            for number, polygon in self.closed:
                if layer < 0 or number is None or number == layer:
                    part = rasterise(polygon.buffer(key[1] - TOL) if key[1] > TOL else polygon, self.grid)
                    mask = part if mask is None else (mask | part)
            self._shut[key] = mask
        return self._shut[key]

    def inner(self, polygon):
        """A closed polygon less a hair (ON_EDGE_MM): what the centre line of a run to an exit ON its edge may not enter.
        (B-307, pw_foc_drive 2026-12-07: an exit at 116.4815 / 40.922, off the grid - the run left it ALONG the edge, on
        the polygon's own boundary, and was refused as lying IN the polygon.)"""
        key = id(polygon)
        if key not in self._inner:
            self._inner[key] = polygon.buffer(-ON_EDGE_MM)
        return self._inner[key]

    def touched(self, net: str, layer: int) -> List[Tuple[object, List[Pt]]]:
        """(closed polygon of this layer, the exits of the net that lie ON its edge), for the polygons that have such
        an exit. There the run to the exit may come nearer to the polygon than half its width - it ends on its edge,
        as a run to an exit on the edge of the area does; it never runs into the polygon. (BUILDER-A's board job
        between proven areas, A-104: an area closed on ITS layers only, its pins as exits on its edge.)"""
        key = (net, int(layer))
        if key not in self._touched:
            found = []
            for number, polygon in self.closed:
                if number is not None and number != layer:
                    continue
                on = [(x, y) for x, y, numbers in self.leaving(net)
                      if layer in numbers and float(polygon.boundary.distance(Point(x, y))) <= self.step + TOL]
                if on:
                    found.append((polygon, on))
            self._touched[key] = found
        return self._touched[key]

    def track_open(self, net: str, layer: int, half: float) -> np.ndarray:
        """bool [ny, nx]: where the centre line of a track of `net`, `half` wide to each side, may run on `layer` -
        the area less half the width and the margin, less the closed polygons grown by the same; and round an exit of
        the net the cells of the area itself (the run to an exit ends ON the edge) - also beside a closed polygon the
        exit lies ON, never in it. Not to be written to."""
        if layer not in self.layer_numbers:
            return np.zeros(self.grid.shape, dtype=bool)
        key = (int(layer), round(float(half), 4))
        if key not in self._base:
            mask = self._shrunk_by(key[1] + self.margin)
            shut = self.shut(layer, key[1] + self.margin)
            self._base[key] = mask if shut is None else (mask & ~shut)
        base = self._base[key]
        kept = (net, key[0], key[1])
        if kept not in self._open:                            # the patches round the exits of the net: computed once
            grow = key[1] + self.margin
            reach = grow + self.end_room
            shut = self.shut(layer, grow)
            touched = self.touched(net, layer)
            patches = []
            for x, y, numbers in self.leaving(net):
                if layer not in numbers:
                    continue
                ix, iy = self.grid.cell(x, y)
                if self.grid.inside(ix, iy) and base[iy, ix]:
                    continue                                  # deep in the area: nothing to open
                window = self.grid.window(x - reach, y - reach, x + reach, y + reach)
                if window is None:
                    continue
                iy0, iy1, ix0, ix1 = window
                xs, ys = self.grid.centres(window)
                near = (np.hypot(xs - x, ys - y) <= reach + TOL) & self.loose[iy0:iy1, ix0:ix1]
                if shut is not None:
                    mine = [polygon for polygon, on in touched if (x, y) in on]
                    if not mine:
                        near &= ~shut[iy0:iy1, ix0:ix1]
                    else:                                     # the polygons this exit lies ON are closed inside only
                        for number, polygon in self.closed:
                            if number is not None and number != layer:
                                continue
                            if any(polygon is other for other in mine):
                                near &= ~shapely.contains_xy(polygon.buffer(TOL), xs, ys)
                            else:
                                near &= ~shapely.contains_xy(polygon.buffer(grow - TOL) if grow > TOL else polygon, xs, ys)
                patches.append((window, near))
            self._open[kept] = patches
        patches = self._open[kept]
        if not patches:
            return base
        mask = base.copy()
        for (iy0, iy1, ix0, ix1), near in patches:
            mask[iy0:iy1, ix0:ix1] |= near
        return mask

    def via_open(self, size: float) -> np.ndarray:
        """bool [ny, nx]: where the centre of a via of this size may be - its land in the area, off every closed
        polygon (a through via stands on every layer), on a site where sites are given. Not to be written to."""
        key = round(float(size), 4)
        if key not in self._via:
            half = key / 2.0
            mask = rasterise(self.shape.buffer(-max(0.0, half - TOL)), self.grid)
            shut = self.shut(-1, half)
            if shut is not None:
                mask = mask & ~shut
            if self.sites is not None:
                mask = mask & self.sites
            self._via[key] = mask
        return self._via[key]

    def end_ok(self, layer: int) -> np.ndarray:
        """bool [ny, nx]: the cells of this layer where copper of a group is an end of this routing."""
        if layer not in self._end_ok:
            if layer not in self.layer_numbers:
                mask = np.zeros(self.grid.shape, dtype=bool)
            else:
                shut = self.shut(layer, 0.0)
                mask = self.inside if shut is None else (self.inside & ~shut)
            self._end_ok[layer] = mask
        return self._end_ok[layer]

    def depth(self, layer: int) -> np.ndarray:
        """float32 [ny, nx], mm: how far a cell of this layer lies inside the area and off its closed polygons, one
        cell held back (the distance is measured between cell centres); -inf: no cell of the area. A centre line
        may run through a cell with half a width of `depth - margin`."""
        if layer not in self._depth:
            from scipy import ndimage
            deep = ndimage.distance_transform_edt(self.inside).astype(np.float32) * np.float32(self.step) - np.float32(self.step)
            shut = self.shut(layer, 0.0)
            if shut is not None:
                off = ndimage.distance_transform_edt(~shut).astype(np.float32) * np.float32(self.step) - np.float32(self.step)
                deep = np.minimum(deep, off)
                deep[shut] = -np.inf
            deep[~self.loose] = -np.inf
            self._depth[layer] = deep
        return self._depth[layer]

    # ------------------------------------------------------------------ the shapes of the exact check
    def room(self, half: float):
        """The area less `half`: where a centre line may lie so that its copper stays in the area."""
        key = round(float(half), 4)
        if key not in self._room:
            self._room[key] = self.shape.buffer(-max(0.0, key - TOL)) if key > TOL else self.shape.buffer(TOL)
        return self._room[key]

    def pardon(self, net: str, layer: int, half: float):
        """Round the exits of the net on this layer: where its centre line may come nearer to the edge than `half`
        (the discs `track_open` opens, one cell more for a push). None: the net has no exit on the layer."""
        key = (net, int(layer), round(float(half), 4))
        if key not in self._pardon:
            reach = key[2] + self.margin + self.end_room + self.step
            discs = [Point(x, y).buffer(reach) for x, y, numbers in self.leaving(net) if layer in numbers]
            self._pardon[key] = unary_union(discs) if discs else None
        return self._pardon[key]


class _Edge:
    """A guard for Router.guards (problems(net, candidates) -> [problem, ...]): the EXACT check of the area. A track
    whose copper leaves the area, enters a closed polygon or lies on a layer that is not the area's, and a via whose
    land does or that stands on no site, is a problem at that place - Router.connect closes the cells round it for
    the net and searches again. The masks of the search keep one cell more than this check asks: what the search
    proposes passes, and a piece that a push moved is judged as it will be written."""

    def __init__(self, area: _Area):
        self.area = area

    def _problem(self, kind: str, index: int, at: Pt, layer: Optional[str], value: float, limit: float, close: float,
                 other: str) -> dict:
        return {"type": kind, "index": index, "at": (round(float(at[0]), 6), round(float(at[1]), 6)), "layer": layer,
                "value": round(float(value), 4), "limit": round(float(limit), 4), "close": float(close), "other": other,
                "other_net": None, "other_uuid": None}

    def _from_edge(self, spot) -> float:
        """How far a point lies inside the area (negative: outside)."""
        gap = float(self.area.shape.boundary.distance(spot))
        return gap if self.area.shape.covers(spot) else -gap

    def problems(self, net: str, candidates: Sequence[dict]) -> List[dict]:
        area = self.area
        if net not in area.nets:
            return []
        index = area.router.fields.layer_index
        found: List[dict] = []
        for number, candidate in enumerate(candidates):
            if candidate["kind"] == "track":
                layer = index.get(candidate["layer"])
                half = float(candidate["width"]) / 2.0
                close = half + area.margin
                line = LineString([tuple(candidate["start"]), tuple(candidate["end"])])
                if layer not in area.layer_numbers:
                    middle = line.interpolate(0.5, normalized=True)
                    found.append(self._problem("area_layer", number, (middle.x, middle.y), candidate["layer"], 0.0, 0.0, close,
                                               f"the layers of the area ({candidate['layer']} is none of them)"))
                    continue
                beyond = line.difference(area.room(half))
                if not beyond.is_empty:
                    pardon = area.pardon(net, layer, half)
                    if pardon is not None:
                        beyond = beyond.difference(pardon)
                if not beyond.is_empty and beyond.length > TOL:
                    spot = beyond.representative_point()
                    found.append(self._problem("area_edge", number, (spot.x, spot.y), candidate["layer"], self._from_edge(spot),
                                               half, close, "the edge of the area"))
                    continue
                touched = area.touched(net, layer)
                for closed_layer, polygon in area.closed:
                    if closed_layer is not None and closed_layer != layer:
                        continue
                    gap = float(line.distance(polygon))
                    if gap >= half - TOL:
                        continue
                    spot = None
                    on = next((exits for other, exits in touched if other is polygon), None)
                    if on:
                        # the run to an exit ON this polygon's edge: round the exit its copper may stand over the edge
                        # by half its width, as at the edge of the area - the centre line never runs INTO the polygon
                        reach = half + area.margin + area.end_room + area.step
                        rest = line.difference(unary_union([Point(x, y).buffer(reach) for x, y in on]))
                        within = line.intersection(area.inner(polygon))
                        if not rest.is_empty and float(rest.distance(polygon)) < half - TOL:
                            spot = nearest_points(rest, polygon)[0]
                        elif not within.is_empty and within.length > TOL:
                            spot = within.representative_point()
                    else:
                        spot = nearest_points(line, polygon)[0]
                    if spot is not None:
                        found.append(self._problem("area_closed", number, (spot.x, spot.y), candidate["layer"], gap, half, close,
                                                   "a closed part of the area"))
                        break
            else:
                half = float(candidate["size"]) / 2.0
                close = half + area.step
                at = (float(candidate["at"][0]), float(candidate["at"][1]))
                spot = Point(at)
                if not area.room(half).covers(spot):
                    found.append(self._problem("area_edge", number, at, None, self._from_edge(spot), half, close,
                                               "the edge of the area"))
                    continue
                gaps = [float(spot.distance(polygon)) for _layer, polygon in area.closed]
                if gaps and min(gaps) < half - TOL:
                    found.append(self._problem("area_closed", number, at, None, min(gaps), half, close, "a closed part of the area"))
                    continue
                if area.sites is not None:
                    ix, iy = area.grid.cell(*at)
                    if not (area.grid.inside(ix, iy) and area.sites[iy, ix]):
                        found.append(self._problem("area_via_site", number, at, None, 0.0, 0.0, close, "the via sites of the area"))
        return found


class _Router(Router):
    """v1's Router for the nets of one area: of a laid net only what stands in the area is an end (`area` is set
    after the fields are built; without it this is Router)."""
    area: Optional[_Area] = None
    held_pads: Optional[Dict[str, Dict[str, set]]] = None      # B-322: net -> {pad name: the pads (by id) held for the area's sake}

    def groups(self, net: str) -> List[dict]:
        groups = super().groups(net)
        area = self.area
        if area is None or net not in area.nets:
            return groups
        return [group for group in groups if area.holds(group)]

    def _without_held(self, net: str, groups: List[dict]) -> List[dict]:
        """B-322: v1 holds a pad BY ITS NAME (Router.held), and a part may have two pads of one number - a regulator's
        pin and its tab (pw_foc U5: pin 2 outside an area, its tab in it; BUILDER-A's A-118, 2026-12-08: the tab went
        with the pin, `0 of 0 connections`). A pad that `_hold_outside` holds for the area's sake is remembered BY
        IDENTITY (`held_pads`): a group stays an end where its pad only bears the NAME of such a pad. A name v1
        itself holds (the sense pad of a shunt, a pad a rule closed) is held by name as before."""
        held = self.held.get(net)
        if not held:
            return groups
        mine = (self.held_pads or {}).get(net) or {}

        def is_held(pad) -> bool:
            if pad.name not in held:
                return False
            those = mine.get(pad.name)
            return those is None or id(pad) in those

        return [group for group in groups
                if not (group["pads"] and len(group["items"]) == len(group["pads"]) and all(is_held(pad) for pad in group["pads"]))]

    def cells(self, group: dict) -> Dict[Cell, Pt]:
        area = self.area
        if area is None or _net_of(group) not in area.nets:
            return super().cells(group)
        near = dict(group)
        near["items"] = [item for item in group.get("items") or () if area.near(item)]
        out = super().cells(near)
        return {key: point for key, point in out.items() if area.end_ok(key[0])[key[1], key[2]]}


def _confine_fields(router: _Router, area: _Area) -> None:
    """The two questions the search asks of the fields, answered with the area for the nets that are laid here. Every
    caller gets the same answer - Router.connect, the rip-up's look at the board without later copper
    (ripup.Base.passable), the test for a boxed-in end (recovery._boxed_in)."""
    fields = router.fields
    passable_of_v1, via_ok_of_v1 = fields.passable, fields.via_ok

    def passable(net, half_width, clearance, slack=0.0, layers=None):
        out = passable_of_v1(net, half_width, clearance, slack, layers)
        if net not in area.nets:
            return out
        count = out.shape[0]
        halves = [float(half_width)] * count if np.isscalar(half_width) else [float(value) for value in half_width]
        for number in range(count):
            if number not in area.layer_numbers:
                out[number] = 0
            elif out[number].any():
                out[number] &= area.track_open(net, number, halves[number])
        return out

    def via_ok(net, size, drill, clearance, slack=0.0, in_pad=False):
        out = via_ok_of_v1(net, size, drill, clearance, slack, in_pad)
        if net in area.nets:
            out &= area.via_open(size)
        return out

    fields.passable, fields.via_ok = passable, via_ok


def _hold_outside(router: _Router, area: _Area) -> Tuple[Dict[str, set], Dict[str, List[str]]]:
    """The pads of the laid nets that are no ends here are held back as v1 holds a pad (Router.held): nothing starts
    from them, nothing arrives at them.
    -> ({net: names of its pads outside the area}, {net: [names of its pads IN the area without copper on its layers]})"""
    outside: Dict[str, set] = {}
    unreachable: Dict[str, List[str]] = {}
    pads = router.board.net_pads()
    if router.held_pads is None:
        router.held_pads = {}
    for net in sorted(area.nets):
        held = router.held.setdefault(net, {})
        mine = router.held_pads.setdefault(net, {})
        for pad in pads.get(net, []):
            if not pad.copper_layers or area.is_end(pad):
                continue
            if pad.name not in held or pad.name in mine:      # B-322: held for the area's sake - this pad, not its name
                mine.setdefault(pad.name, set()).add(id(pad))
            if area.has(*pad.pos):
                held[pad.name] = OTHER_LAYER.format(layers=", ".join(pad.copper_layers))
                unreachable.setdefault(net, []).append(pad.name)
            else:
                held[pad.name] = OUTSIDE
                outside.setdefault(net, set()).add(pad.name)
    return outside, unreachable


def _with_a_via_of_their_own(router: "_Router", pours) -> List[str]:
    """B-303 (behind V2-FANOUT-FIRST): the pads that HAVE THEIR OWN WAY TO A PLANE when the area's router begins - a via
    on copper of the pad itself (in the pad, or at the end of its stub: what pcbx.fanout.first.for_the_proof laid
    before this round, or what the board brought), standing where a pour of the pad's net has fill on a layer the pad
    is NOT on. v1 calls such a pad `released` (pcbx.route.power.Pours.released; its own route_power_net releases a pad
    the moment it gives it that via): a route that cuts the pour round it does not open it, and the guard of CASE-005
    does not turn that route away. Here nobody released them: the Pours of this call are new, and the fan-out laid the
    via before the call (the CHECKER's area esc_gate_driver, 2026-12-07: six exits refused for 'pour_cut ... C4.2 would
    lose it'). The copper of a pad is what touches it WITHOUT any fill: KiCad's own picture of the board where it
    came filled (pcbx.route.connectivity), else pcbx.board's tracing. -> the names, sorted."""
    board, grid, fields = router.board, router.grid, router.fields
    connectivity = router.connectivity
    found: set = set()
    for net in pours.nets():
        layers = pours.solid_layers(net)
        vias = [via for via in board.vias if via.net == net]
        if not layers or not vias:
            continue
        graph = connectivity.graph(net) if connectivity is not None else None
        seen: set = set()
        for via in vias:
            if id(via) in seen:
                continue
            start = connectivity.item_id(via) if graph is not None else None
            if start is not None and start in graph:          # the piece of copper the via is in, without any fill
                keys, stack = {start}, [start]
                while stack:
                    for other in graph[stack.pop()]:
                        if other not in keys and not isinstance(connectivity.item(other), tuple):
                            keys.add(other)
                            stack.append(other)
                joined = [connectivity.item(key) for key in keys]
            else:
                joined = board.connected_items(via, with_zones=False)
            reached: set = set()
            for item in joined:
                if type(item).__name__ != "Via":
                    continue
                seen.add(id(item))
                ix, iy = grid.cell(item.x, item.y)
                if not grid.inside(ix, iy):
                    continue
                spans = set(item.layers)
                reached |= {fields.layers[layer] for layer in layers
                            if fields.layers[layer] in spans and bool(pours.fill(net, layer)[iy, ix])}
            if not reached:
                continue
            for item in joined:
                if type(item).__name__ == "Pad" and reached - set(item.copper_layers):
                    found.add(item.name)
    return sorted(found)


def waits_for_copper(board, layers: Sequence[str], plan: Optional[dict], rules: dict, classes: dict) -> Dict[str, str]:
    """The nets that live on a plane or a supply region the board does not have yet - {net: why}. Asked only where the
    caller names no nets: such a net is not joined by tracks inside an area, its pads leave by a via (B.1). PUBLIC:
    the area proof asks it too, so that it gives no exit to a net this router does not lay (swarm/INTERFACES.md B.6)."""
    plan = plan or {}
    there = {(zone.net, layer) for zone in board.copper_zones for layer in zone.layers}
    out: Dict[str, str] = {}
    ground = sorted(set((classes or {}).get("ground_nets") or []))
    for layer in plan.get("reference_layers") or []:
        for net in ground:
            if (net, layer) not in there:
                out.setdefault(net, f"it lives on the ground plane of {layer}, which is not on the board yet: its pads leave by a via")
    for entry in plan.get("layers") or []:
        for net in entry.get("supply_planes") or []:
            if (net, entry.get("name")) not in there:
                out.setdefault(net, f"it lives on a plane of {entry.get('name')}, which is not on the board yet: its pads leave by a via")
    power_layer = plan.get("power_layer")
    if power_layer and len(layers) >= 4:
        kinds = (classes or {}).get("nets") or {}
        for net in sorted((rules.get("nets") or {})):
            entry = rules["nets"][net] or {}
            if not entry.get("amps") or float(entry["amps"]) <= critical_module.REGION_MIN_A:
                continue
            if (kinds.get(net) or {}).get("class") in ("power_rail", "high_current") and (net, power_layer) not in there:
                out.setdefault(net, f"it gets its region on {power_layer} (above {critical_module.REGION_MIN_A:g} A), which is not on "
                                    f"the board yet: its pads leave by a via")
    return out


_waits_for_copper = waits_for_copper                       # the name it had before it was public


def _order(area: _Area, rules: dict, classes: dict, names: Sequence[str]) -> List[Tuple[str, object]]:
    """[(kind, net | pair)] - v1's critical order (pcbx.route.critical), then the other nets, short first, then by name."""
    kinds = (classes or {}).get("nets") or {}
    entries = rules.get("nets") or {}

    def kind_of(net: str) -> str:
        return (kinds.get(net) or {}).get("class") or ""

    def span(net: str) -> float:
        ends = area.ends(net)
        if not ends:
            return 0.0
        xs, ys = [end[0] for end in ends], [end[1] for end in ends]
        return round((max(xs) - min(xs)) + (max(ys) - min(ys)), 6)

    wanted, done = set(names), set()
    out: List[Tuple[str, object]] = []
    for net in sorted(net for net in names if kind_of(net) == "clock_crystal"):
        out.append(("crystal", net))
        done.add(net)
    for pair in rules.get("pairs") or []:
        first, second = pair.get("p"), pair.get("n")
        if first in wanted and second in wanted and first not in done and second not in done and pair.get("width_mm"):
            out.append(("pair", pair))
            done |= {first, second}
    for net in sorted(net for net in names if kind_of(net) == "high_speed" and net not in done):
        out.append(("fast", net))
        done.add(net)
    with_current = [net for net in names if (entries.get(net) or {}).get("amps") and net not in done]
    for net in sorted(with_current, key=lambda name: (kind_of(name) == "gnd", -float(entries[name]["amps"]), name)):
        out.append(("power", net))
        done.add(net)
    for net in sorted(net for net in names if kind_of(net) == "gate_drive" and net not in done):
        out.append(("gate", net))
        done.add(net)
    for net in sorted((net for net in names if net not in done), key=lambda name: (span(name), name)):
        out.append(("plain", net))
    return out


def _touching(board, net: str, exit_: _Exit):
    """The copper of the net that lies on the point of an exit on its layer - a track that ends there, a via, a pad -
    or None."""
    x, y = exit_.at
    for track in board.tracks:
        if track.net != net or track.layer != exit_.layer or getattr(track, "kind", "") == "arc":
            continue
        for end in (track.start, track.end):
            if abs(end[0] - x) < 1e-4 and abs(end[1] - y) < 1e-4:
                return track
    for via in board.vias:
        if via.net == net and abs(via.x - x) < 1e-4 and abs(via.y - y) < 1e-4 and exit_.layer in via.layers:
            return via
    spot = Point(x, y)
    for pad in board.net_pads().get(net, []):
        if exit_.layer not in pad.copper_layers:
            continue
        shape = pad.polygon(exit_.layer)
        if shape is not None and not shape.is_empty and shape.distance(spot) < 1e-4:
            return pad
    return None


def _pieces(router: _Router, area: _Area, net: str) -> List[dict]:
    """The ends of a net in the area as copper joins them NOW: [{"pads", "exits", "groups", "copper"}], the piece
    with the most ends first. A group of Router.groups is a piece; an exit belongs to the piece whose copper lies on
    its point, and is a piece of its own while nothing does."""
    groups = router.groups(net)
    pieces = [{"pads": [pad for pad in group.get("pads") or () if area.is_end(pad)], "exits": [], "groups": [group],
               "copper": {id(item) for item in group.get("items") or ()}} for group in groups]
    for exit_ in area.exits.get(net) or ():
        item = _touching(router.board, net, exit_)
        home = None
        if item is not None:
            linked = {id(other) for other in router.board.connected_items(item, with_zones=False)} | {id(item)}
            home = next((number for number, piece in enumerate(pieces) if piece["copper"] & linked), None)
            if home is None:                              # copper that joins no end of the area yet (a net that passes through)
                pieces.append({"pads": [], "exits": [], "groups": [], "copper": linked})
                home = len(pieces) - 1
        if home is None:
            pieces.append({"pads": [], "exits": [exit_], "groups": [], "copper": set()})
        else:
            pieces[home]["exits"].append(exit_)

    def first_name(piece: dict) -> str:
        names = [pad.name for pad in piece["pads"]] + [exit_.name for exit_ in piece["exits"]]
        return min(names) if names else ""
    pieces.sort(key=lambda piece: (-(len(piece["pads"]) + len(piece["exits"])), first_name(piece)))
    return pieces


def _cells_of(router: _Router, area: _Area, piece: dict) -> Dict[Cell, Pt]:
    cells: Dict[Cell, Pt] = {}
    for group in piece["groups"]:
        cells.update(router.cells(group))
    for exit_ in piece["exits"]:
        key = area.exit_cell(exit_)
        if key is not None:
            cells[key] = exit_.at
    return cells


def _join_exits(router: _Router, area: _Area, net: str, via_cost: float) -> None:
    """The exits of a net, after its own turn: each is joined to the copper the net has in the area by ONE connection
    that ends on the exit's point, `width` wide on the exit's layer. A net without an end in the area starts at its
    first exit (it passes through)."""
    exits = area.exits.get(net) or []
    if not exits:
        return
    tree: Dict[Cell, Pt] = {}
    for group in router.groups(net):
        tree.update(router.cells(group))
    if router.vias_needed(net) > 1:
        via_cost = NO_VIA_COST                            # v1: the search lays single vias - no layer change where a group is needed
    for exit_ in exits:
        key = area.exit_cell(exit_)
        if key is None:
            exit_.said = "the exit lies outside the board"
            continue
        router.forced.add(key)
        if _touching(router.board, net, exit_) is not None:
            tree[key] = exit_.at                              # copper lies on it already
            continue
        if not tree:
            tree[key] = exit_.at
            exit_.first = True
            continue
        parameters = dict(router.parameters(net))
        widths = list(parameters["widths"])
        if exit_.width > 0.0:
            widths[key[0]] = exit_.width
        parameters["widths"] = widths
        done = router.connect(net, tree, {key: exit_.at}, parameters, via_cost=via_cost)
        if done["ok"]:
            if done.get("items"):
                tree.update(router.cells({"items": done["items"]}))
            tree[key] = exit_.at
            exit_.said = ""
        else:
            exit_.said = str(done.get("reason") or "no path")


def _who(router: _Router, other: Optional[str], layer: int, at: Pt, reach: float) -> str:
    """The name of what closes a cell: the PART whose pad of that net lies there, else the net."""
    if other is None:
        return "copper"
    name = router.layers[layer]
    spot = Point(at)
    for pad in router.board.net_pads().get(other, []):
        if name not in pad.copper_layers or abs(pad.pos[0] - at[0]) > 10.0 or abs(pad.pos[1] - at[1]) > 10.0:
            continue
        shape = pad.polygon(name)
        if shape is not None and not shape.is_empty and shape.distance(spot) <= reach:
            return f"part:{pad.fp.ref}"
    return f"net:{other}" if other else "copper"


def _what_closes(router: _Router, net: str, key: Cell, half: float, clearance: float) -> List[str]:
    """What the fields hold against a centre line of the net in this cell (the tests of Fields.passable, one by one)."""
    fields, grid = router.fields, router.grid
    layer, iy, ix = key
    at = grid.xy(ix, iy)
    own = fields.nets.get(net or "", -2)
    names = {number: name for name, number in fields.nets.items()}
    found: List[str] = []
    first = int(fields.n1[layer, iy, ix])
    distance = float(fields.d2[layer, iy, ix]) if first == own else float(fields.d1[layer, iy, ix])
    if distance < half + clearance - TOL:
        other = names.get(first) if first != own else None
        if other is None:                                 # the nearest copper is the net's own: who else is round the cell
            window = fields.n1[layer, max(0, iy - 3):iy + 4, max(0, ix - 3):ix + 4]
            others = sorted(names[int(number)] for number in np.unique(window) if int(number) in names and int(number) != own)
            other = others[0] if others else None
        found.append(_who(router, other, layer, at, half + clearance + grid.step))
    holes = float(fields.h2[iy, ix]) if int(fields.hn1[iy, ix]) == own else float(fields.h1[iy, ix])
    if holes < half + fields.hole_clearance - TOL:
        found.append("hole")
    if not bool(fields.inside[iy, ix]) or float(fields.edge[iy, ix]) < half + fields.edge_clearance - TOL:
        found.append("edge")
    if layer in fields.keep_track and float(fields.keep_track[layer][iy, ix]) < half - TOL:
        found.append("keepout")
    for zone_area in getattr(fields, "_areas_by_layer", {}).get(layer, ()):
        if zone_area.kind == "ground" or zone_area.net_id == own:
            continue
        iy0, iy1, ix0, ix1 = zone_area.window
        if iy0 <= iy < iy1 and ix0 <= ix < ix1 and \
                float(zone_area.outside[iy - iy0, ix - ix0]) < half + max(clearance, zone_area.clearance) - TOL:
            found.append(f"region:{names.get(zone_area.net_id, '?')}")
    return found


def _hemmed(router: _Router, area: _Area, net: str, sources: Dict[Cell, Pt], targets: Dict[Cell, Pt], said: str,
            most: int) -> Tuple[List[str], Optional[List[float]], Optional[str]]:
    """What stands between two pieces of a net: the search once more through the EMPTY area - only its own limits and
    the board's outline close a cell - and, along the way it finds, what closes each cell today.
    -> (names, the first closed place [x, y], its layer). ["area"]: the area itself has no way between the two."""
    if not sources or not targets:
        return [], None, None
    fields, grid = router.fields, router.grid
    parameters = router.parameters(net)
    halves = [width / 2.0 for width in parameters["widths"]]
    ghost = np.zeros((len(router.layers),) + grid.shape, dtype=np.uint8)
    for number, name in enumerate(router.layers):
        if number in area.layer_numbers and name in parameters["allowed"]:
            ghost[number] = area.track_open(net, number, halves[number]) & fields.inside
    vias = (area.via_open(parameters["via"][0]) & fields.inside).astype(np.uint8)
    if router.vias_needed(net) > 1:
        vias[:] = 0
    path = find_path(ghost, vias, list(sources), list(targets), router.layer_cost, via_cost=24.0, prefer=router.prefer,
                     across_cost=0.3, turn_cost=0.4, max_nodes=MAX_NODES)
    if path is None:
        return ["area"], None, None
    now = fields.passable(net, halves, parameters["clearance"], 0.0, parameters["allowed"])
    ends = set(sources) | set(targets)
    found: List[str] = []
    at: Optional[List[float]] = None
    where: Optional[str] = None
    for layer, iy, ix in path:
        key = (int(layer), int(iy), int(ix))
        if now[key] or key in ends:
            continue
        for name in _what_closes(router, net, key, halves[key[0]], float(parameters["clearance"])) or ["copper"]:
            if name not in found:
                found.append(name)
        if at is None:
            at, where = list(grid.xy(key[2], key[1])), router.layers[key[0]]
    if not found and "exact check: " in said:                # the fields are open: the exact check named what is in the way
        found.append("check:" + said.split("exact check: ", 1)[1].split(" (", 1)[0])
    return found[:most], at, where


def _cut(router: _Router, area: _Area, net: str, sources: Dict[Cell, Pt], targets: Dict[Cell, Pt], most: int) -> Optional[dict]:
    """Where room is missing between two pieces of a net: on every layer of the area that both have copper on, the
    WIDEST way between them (pcbx.power.room.throat - the fields' own distances and the area's edge as bounds); the
    layer on which that way is widest is the answer. None: the two share no layer of the area (a via is needed),
    or the area has no way between them on any."""
    parameters = router.parameters(net)
    clearance = float(parameters["clearance"])
    best = None
    for number, name in enumerate(router.layers):
        if number not in area.layer_numbers or name not in parameters["allowed"]:
            continue
        starts = sorted({(key[1], key[2]) for key in sources if key[0] == number})
        goals = sorted({(key[1], key[2]) for key in targets if key[0] == number})
        if not starts or not goals:
            continue
        half = float(parameters["widths"][number]) / 2.0
        deep = area.depth(number)
        limit = np.where(area.track_open(net, number, half), np.float32(np.inf), deep - np.float32(area.margin)).astype(np.float32)
        limit[np.isneginf(deep)] = -np.inf
        found = room_module.throat(router.fields, router.board, net, number, clearance, half, starts, goals, limit=limit,
                                   limit_name="area", most=most)
        if found is None:
            continue
        if best is None or (found["room_half_mm"] if found["room_half_mm"] is not None else float("inf")) > \
                (best["room_half_mm"] if best["room_half_mm"] is not None else float("inf")):
            best = found
    return best


def _said(router: _Router, net: str, piece: dict, stopped: Dict[str, str]) -> str:
    """The router's own sentence for a piece that was not joined."""
    if net in stopped:
        return f"the router stopped on this net: {stopped[net]}"
    for exit_ in piece["exits"]:
        if exit_.said:
            return exit_.said
    reasons = [str(reason) for reason in (router.results.get(net) or {}).get("reasons") or []]
    names = [pad.name for pad in piece["pads"]]
    for reason in reasons:
        if any(reason.startswith(name + ":") or reason.startswith(name + " ") for name in names):
            return reason
    return reasons[0] if reasons else "no path: not joined inside the area"


def _by_its_ends(piece: dict):
    """The order of `_pieces`: the piece with the most ends first, then by the first of its names."""
    names = [pad.name for pad in piece["pads"]] + [exit_.name for exit_ in piece["exits"]]
    return (-(len(piece["pads"]) + len(piece["exits"])), min(names) if names else "")


def _nearest(first: dict, second: dict) -> List[str]:
    """The names of the two ends of two pieces that lie nearest to each other."""
    def ends(piece: dict) -> List[Tuple[str, Pt]]:
        return [(pad.name, (float(pad.pos[0]), float(pad.pos[1]))) for pad in piece["pads"]] + \
               [(exit_.name, exit_.at) for exit_ in piece["exits"]]
    ours, theirs = ends(first), ends(second)
    if not ours or not theirs:
        return [(ours[0][0] if ours else "copper without an end in the area"),
                (theirs[0][0] if theirs else "copper without an end in the area")]
    best = min(((math.hypot(a[1][0] - b[1][0], a[1][1] - b[1][1]), a[0], b[0]) for a in ours for b in theirs))
    return [best[1], best[2]]


def _length(board, net: str) -> float:
    """The length of a net as pcbx reports it: pcbx.tune.length (KiCad's DRC arithmetic, B-403) once it is in the
    tree; until then the sum of the net's track lengths."""
    try:
        from .. import tune                               # noqa: WPS433 (not in the tree before B-403)
        return round(float(tune.length(board, net)["total_mm"]), 4)
    except Exception:
        return round(float(board.track_length(net)), 4)


def _lay(router: _Router, pours, kind: str, what, rules: dict, kelvin: dict, first: Optional[str] = None) -> List[str]:
    """One step of the order, by v1's own function for its class. -> the nets it laid. `first` (a second chance, B-311):
    the line of a pair that leads - the one that stayed open when the other led."""
    entries = rules.get("nets") or {}
    if kind == "pair":
        if pairs_module.in_a_try():                       # B-311: with the geometry its pads take; where a part sits in
            leading = dict(what, p=what["n"], n=what["p"]) if first == what["n"] else what
            results = pairs_module.route_in_legs(router, leading)  # each line, leg by leg as a pair
        else:
            results = critical_module.route_pair(router, what)
        items = [item for result in results for item in result.get("items") or []]
        nets = [what["p"], what["n"]]
    else:
        budget = (entries.get(what) or {}).get("via_budget")
        if kind == "crystal":
            result = router.route_net(what, via_cost=critical_module.NO_VIA)
        elif kind == "fast":
            result = critical_module.without_via_first(router, what, budget != 0)
        elif kind == "power":
            result = power_module.route_power_net(router, pours, what, kelvin.get(what))
        elif kind == "gate":
            result = router.route_net(what, via_cost=critical_module.NO_VIA if budget == 0 else 24.0)
        else:
            result = router.route_net(what)
        items = list(result.get("items") or [])
        nets = [what]
    if kind in ("crystal", "pair", "fast") and router.fast_nets:
        router.guard_reference(items)                     # HR-SI-02: what a fast net runs over stays whole
    pours.invalidate()
    return nets


def _nets_of(step: Tuple[str, object]) -> List[str]:
    kind, what = step
    return [what["p"], what["n"]] if kind == "pair" else [what]


def _step(router: _Router, pours, area: _Area, step: Tuple[str, object], rules: dict, kelvin: dict, via_cost: float,
          first: Optional[str] = None) -> None:
    """One step of the order once more: its nets by v1's function for their class, then their exits - the exits of
    `first` before those of the step's other net."""
    kind, what = step
    nets = _lay(router, pours, kind, what, rules, kelvin, first)
    for net in sorted(nets, key=lambda name: (name != first, nets.index(name))):
        _join_exits(router, area, net, critical_module.NO_VIA if kind == "crystal" else via_cost)


def _open_of(router: _Router, area: _Area, nets: Sequence[str]) -> int:
    """How many connections of these nets are missing in the area as the board stands (exits count as ends)."""
    return sum(max(0, len(_pieces(router, area, net)) - 1) for net in nets)


def _across(router: _Router, area: _Area, net: str, laid_now: Sequence[str], most: int) -> List[str]:
    """The nets laid in this call whose copper stands between two pieces of `net`, nearest first: what the cut names
    on both sides of its throat, then what the plain way through the empty area runs against."""
    now = _pieces(router, area, net)
    found: List[str] = []
    if len(now) < 2:
        return found
    theirs = _cells_of(router, area, now[0])
    for piece in now[1:]:
        ours = _cells_of(router, area, piece)
        names: List[str] = []
        try:
            cut = _cut(router, area, net, ours, theirs, most)
            if cut is not None and not cut["open"]:
                names = list(cut["between"])
            names += [name for name in _hemmed(router, area, net, ours, theirs, "", most)[0] if name not in names]
        except Exception:                                 # what cannot be named gets no second chance - and costs nothing
            continue
        for name in names:
            other = name[4:] if name.startswith("net:") else ""
            if other and other != net and other in laid_now and other not in found:
                found.append(other)
    return found


def _second_chance(router: _Router, pours, area: _Area, tried: Sequence[str], stopped: Dict[str, str],
                   steps: Dict[str, Tuple[str, object]], rules: dict, kelvin: dict, via_cost: float, most: int,
                   deadline: Optional[float]) -> List[dict]:
    """A connection that stayed open because a net laid in THIS call lies across its way - an exit whose landing a
    neighbour took that had its turn first (BUILDER-A's scene of 2026-12-07: /DP runs along the edge past /DM's exit)
    - gets a second chance: the copper this call laid for that net's step is taken up, the open net is laid (its
    exits first), then the other again. KEPT only where fewer connections of the two steps are open afterwards;
    otherwise the board is as it was (v1's rule for a rip-up: pcbx.route.ripup.rip_and_reroute).
    -> [{"net", "took_up": net, "kept", "open_before", "open_after"}]"""
    done: List[dict] = []
    laid_now = [name for name in tried if name not in stopped and name in steps]
    for net in laid_now:
        if _open_of(router, area, [net]) == 0:
            continue
        if deadline is not None and time.perf_counter() >= deadline:
            break
        for other in _across(router, area, net, laid_now, most)[:2]:
            mine, theirs = steps[net], steps[other]
            both = sorted(set(_nets_of(mine)) | set(_nets_of(theirs)))
            before = _open_of(router, area, both)
            mark = router.board.mark()
            laid_before = list(router.laid)
            results_before = {name: router.results.get(name) for name in both}
            exits_before = [(exit_, exit_.said, getattr(exit_, "first", False)) for name in both for exit_ in area.exits.get(name) or ()]
            taken = set(_nets_of(theirs))
            for item in [item for item in router.laid if item.net in taken]:
                router.board.remove(item)
                router.laid.remove(item)
            ripup_module.refresh(router)
            try:
                _step(router, pours, area, mine, rules, kelvin, via_cost, first=net)
                if theirs != mine:
                    _step(router, pours, area, theirs, rules, kelvin, via_cost, first=other)
                after = _open_of(router, area, both)
            except Exception:                             # v1's router could not take it: the board goes back
                after = before
            if after < before:
                done.append({"net": net, "took_up": other, "kept": True, "open_before": before, "open_after": after})
                break
            router.board.undo(mark)                       # all or nothing
            router.laid[:] = laid_before
            for name, result in results_before.items():
                if result is None:
                    router.results.pop(name, None)
                else:
                    router.results[name] = result
            for exit_, said, was_first in exits_before:
                exit_.said, exit_.first = said, was_first
            ripup_module.refresh(router)
            done.append({"net": net, "took_up": other, "kept": False, "open_before": before, "open_after": after})
    return done


# ------------------------------------------------------------------------- the rip-up inside an area (B-318, D-077)
_ripping = 0                    # how many `ripping()` are open: inside one an area's round is laid with the rip-up


@contextlib.contextmanager
def ripping():
    """D-077: the round of an area that is routed inside this gets the rip-up (`_rip_round`) behind its second
    chance; outside it the round is the plain one, whatever V2-AREA-RIPUP says - ONE MORE TRY of the proof
    (pcbx.area.tries: `Try("ripup", asks_for_ripup, ripping)`), never instead of its plain round."""
    global _ripping
    _ripping += 1
    try:
        yield
    finally:
        _ripping -= 1


def rip_in_a_try() -> bool:
    """Is an area's round laid with the rip-up: the switch is on AND the caller opened `ripping()`."""
    return _ripping > 0 and bool(improve.on(RIPUP))


def asks_for_ripup(result: Optional[dict]) -> List[str]:
    """The failing rows of a round's result that a rip-up could close (pcbx.area.tries.Try.asks): a connection that
    ended boxed in, short of room or without a path while its ends were free (`RIPPED_FOR`) and that copper of a net
    THIS round laid hems - the row says so itself (`hemmed_by`: "net:<name>"). [] - the try is not made, nothing is paid.
    The round reads more than the rows do: it takes every open net with a step of this call across its way (`_across`),
    also one whose row names a part at its narrowest place."""
    laid = {row.get("net") for row in (result or {}).get("routed") or [] if row.get("items")}
    asked: List[str] = []
    for row in (result or {}).get("open") or []:
        if row.get("reason") not in RIPPED_FOR:
            continue
        hemmers = sorted({str(name)[4:] for name in row.get("hemmed_by") or () if str(name).startswith("net:")} & laid
                         - {row.get("net")})
        if hemmers:
            asked.append(f"{row.get('net')}: {row.get('reason')} behind {', '.join(hemmers)}")
    return asked


def _rip_try(router: _Router, pours, area: _Area, nets: Sequence[str], hemmers: Sequence[Tuple[str, ...]],
             steps: Dict[str, Tuple[str, object]], order: Dict[str, int], rules: dict, kelvin: dict, via_cost: float) -> dict:
    """ONE attempt of the rip-up: the copper this call laid for the `hemmers` (each the nets of one step) is taken
    up, the steps of `nets` - the open ones - are laid again, their exits first, in the round's order, then the
    hemmers' steps in theirs. KEPT only where fewer connections of all these steps are open afterwards; else the board,
    the router's books and the exits are as they were (all or nothing - `_second_chance`'s rule).
    -> {"for": [nets], "took_up": [[nets of a step], ...], "kept", "open_before", "open_after"}"""
    mine: List[Tuple[str, Tuple[str, object]]] = []         # (the open net that leads, its step) - a step once
    for net in sorted(nets, key=lambda name: order[name]):
        if not any(step is steps[net] for _first, step in mine):
            mine.append((net, steps[net]))
    theirs = [steps[names[0]] for names in sorted(hemmers, key=lambda names: order[names[0]])]
    theirs = [step for step in theirs if not any(step is own for _first, own in mine)]
    everybody = sorted({name for _first, step in mine for name in _nets_of(step)} | {name for step in theirs for name in _nets_of(step)})
    row = {"for": sorted(nets, key=lambda name: order[name]), "took_up": [list(_nets_of(step)) for step in theirs]}
    before = _open_of(router, area, everybody)
    mark = router.board.mark()
    laid_before = list(router.laid)
    results_before = {name: router.results.get(name) for name in everybody}
    exits_before = [(exit_, exit_.said, getattr(exit_, "first", False)) for name in everybody for exit_ in area.exits.get(name) or ()]
    taken = {name for step in theirs for name in _nets_of(step)}
    for item in [item for item in router.laid if item.net in taken and not getattr(item, "locked", False)]:
        router.board.remove(item)                           # (only what THIS call laid is in `laid`: never the input's copper)
        router.laid.remove(item)
    ripup_module.refresh(router)
    try:
        for first, step in mine:
            _step(router, pours, area, step, rules, kelvin, via_cost, first=first)
        for step in theirs:
            _step(router, pours, area, step, rules, kelvin, via_cost)
        after = _open_of(router, area, everybody)
    except Exception:                                       # v1's router could not take it: the board goes back
        after = before
    if after < before:
        return dict(row, kept=True, open_before=before, open_after=after)
    router.board.undo(mark)                                 # all or nothing
    router.laid[:] = laid_before
    for name, result in results_before.items():
        if result is None:
            router.results.pop(name, None)
        else:
            router.results[name] = result
    for exit_, said, was_first in exits_before:
        exit_.said, exit_.first = said, was_first
    ripup_module.refresh(router)
    return dict(row, kept=False, open_before=before, open_after=after)


def _rip_round(router: _Router, pours, area: _Area, tried: Sequence[str], stopped: Dict[str, str],
               steps: Dict[str, Tuple[str, object]], rules: dict, kelvin: dict, via_cost: float, most: int) -> List[dict]:
    """B-318 - THE RIP-UP INSIDE AN AREA (the module text). The connections that are still open behind the second
    chance are grouped by the step THIS call laid that lies nearest across their way (`_across`); the group with the
    most open nets has its turn first (among equals the step laid first): its hemming step is taken up once for the
    whole group (`_rip_try`), and where that is not kept, once more together with the steps that hem those nets
    next - RIP_TOGETHER at most. After an attempt that was kept the open nets are read again. At most RIP_TRIES
    attempts; no group is tried twice the same way; no clock is read.
    -> the attempts, in their order."""
    laid_now = [name for name in tried if name not in stopped and name in steps]
    order = {name: number for number, name in enumerate(laid_now)}
    done: List[dict] = []
    seen: set = set()
    while len(done) < RIP_TRIES:
        open_now = [net for net in laid_now if _open_of(router, area, [net]) > 0]
        if not open_now:
            break
        across = {net: [other for other in _across(router, area, net, laid_now, most) if steps[other] is not steps[net]]
                  for net in open_now}                      # (the other line of its own pair is the second chance's)
        groups: Dict[Tuple[str, ...], List[str]] = {}
        for net in open_now:
            if across[net]:
                groups.setdefault(tuple(_nets_of(steps[across[net][0]])), []).append(net)
        fresh = [(names, nets) for names, nets in groups.items() if (names, tuple(nets)) not in seen]
        if not fresh:
            break
        names, nets = min(fresh, key=lambda entry: (-len(entry[1]), order[entry[0][0]]))
        seen.add((names, tuple(nets)))
        row = _rip_try(router, pours, area, nets, [names], steps, order, rules, kelvin, via_cost)
        done.append(row)
        if row["kept"] or len(done) >= RIP_TRIES:
            continue
        counted: Dict[Tuple[str, ...], int] = {}
        for net in nets:                                    # what hems these nets next, by how many of them it hems
            for other in across[net][1:]:
                key = tuple(_nets_of(steps[other]))
                if key != names:
                    counted[key] = counted.get(key, 0) + 1
        more = sorted(counted, key=lambda key: (-counted[key], order[key[0]]))[:RIP_TOGETHER - 1]
        if more:
            done.append(_rip_try(router, pours, area, nets, [names] + more, steps, order, rules, kelvin, via_cost))
    return done


def confined(board, design, rules: Optional[dict], classes: Optional[dict], layer_plan: Optional[dict], keep_in=None,
             layers: Optional[Sequence[str]] = None, nets: Optional[Sequence[str]] = None,
             exits: Optional[Sequence[dict]] = None, closed: Optional[Sequence[dict]] = None,
             via_sites: Optional[Sequence[Sequence[float]]] = None, time_limit_s: Optional[float] = None, apply: bool = True,
             in_pad: bool = False, log: Optional[Callable[[str], None]] = None, context=None,
             placed: Optional[Sequence[str]] = None) -> dict:
    """Lay the nets of an area inside it (see the module text for every argument and for the result).
    `in_pad`: the owner allows a via in a pad (v1's `Router(in_pad=)`); `log`: gets the router's lines;
    `context`: the run's pcbx.params.Context (one is made where none is handed in); `placed` (B-413): the parts
    the run has placed or moved - the noisy nets keep HR-SI-05's distance from the sensitive ones among them.
    Raises SwitchOff while V2-ROUTE-CONFINED is off, ConfinedError for an input that is not well formed."""
    if not improve.on(SWITCH):
        raise SwitchOff(f"pcbx.route.confined is behind the switch {SWITCH}: it is off (PCBX_TRY={SWITCH} turns it on for a run)")
    started = time.perf_counter()
    rules = rules if rules is not None else {"nets": {}}
    rules.setdefault("nets", {})
    classes = classes or {}
    shape = _polygon(keep_in, "keep_in")
    known_layers = list(board.copper_layers)
    if layers is not None:
        unknown = [name for name in layers if name not in known_layers]
        if unknown or not list(layers):
            raise ConfinedError("layers names " + (f"no copper layer of the board: {', '.join(map(str, unknown))}" if unknown
                                                   else "nothing: an area has at least one copper layer"))
    area_layers = set(known_layers if layers is None else layers)
    pads = board.net_pads()
    if nets is not None:
        missing = [net for net in nets if net not in pads]
        if missing:
            raise ConfinedError("nets names nets the board does not have: " + ", ".join(map(str, missing[:8])))
    by_net: Dict[str, List[_Exit]] = {}
    for number, entry in enumerate(exits or ()):
        try:
            net, layer = entry["net"], entry["layer"]
            at = (round(float(entry["at"][0]), 6), round(float(entry["at"][1]), 6))
            width = float(entry.get("width_mm") or 0.0)
        except (KeyError, TypeError, ValueError, IndexError) as error:
            raise ConfinedError(f"exit {number} is not {{net, at: [x, y], layer, width_mm}}: {error!r}") from None
        if net not in pads:
            raise ConfinedError(f"exit {number} names the net {net!r}, which the board does not have")
        if layer not in area_layers:
            raise ConfinedError(f"exit {number} of {net} lies on {layer}, which is no layer of the area")
        by_net.setdefault(net, []).append(_Exit(net, at, layer, width))
    for net in by_net:
        by_net[net].sort(key=lambda exit_: (exit_.layer, exit_.at))
    shut: List[Tuple[Optional[str], object]] = []
    for number, entry in enumerate(closed or ()):
        try:
            layer = entry.get("layer")
            polygon = _polygon(entry["polygon"], f"closed {number}")
        except (KeyError, AttributeError) as error:
            raise ConfinedError(f"closed {number} is not {{layer | None, polygon}}: {error!r}") from None
        if layer is not None and layer not in known_layers:
            raise ConfinedError(f"closed {number} names {layer}, which is no copper layer of the board")
        shut.append((layer, polygon))
    sites: Optional[List[Pt]] = None
    if via_sites is not None:
        try:
            sites = [(float(site[0]), float(site[1])) for site in via_sites]
        except (TypeError, ValueError, IndexError) as error:
            raise ConfinedError(f"via_sites is no list of [x, y]: {error!r}") from None
    if context is None:
        context = params.Context(board=board, rules=rules, classes=classes, layer_plan=layer_plan)
    edge_cells = int(params.resolve("confined.edge_cells", context).value)
    end_cells = int(params.resolve("confined.end_cells", context).value)
    via_cost = float(params.resolve("confined.via_cost", context).value)
    most = int(params.resolve("confined.hemmed_max", context).value)

    mark = board.mark()
    try:
        router = _Router(board, design, rules, layer_plan, in_pad=in_pad, log=log)
        router.keep_out_crystals(classes)                 # HR-SI-06: nothing of another net under a crystal
        router.need_reference(classes)                    # HR-SI-02: fast nets over reference copper
        index = router.fields.layer_index
        area = _Area(router, shape, layers, [(None if layer is None else index[layer], polygon) for layer, polygon in shut],
                     sites, by_net, edge_cells, end_cells)
        for net, members in by_net.items():
            for exit_ in members:
                if shape.distance(Point(exit_.at)) > area.step:
                    raise ConfinedError(f"the exit of {net} at {list(exit_.at)} lies {shape.distance(Point(exit_.at)):.3f} mm off the "
                                        f"area: an exit is a point on its edge or in it")
        skipped: Dict[str, str] = {}
        if nets is None:
            waits = _waits_for_copper(board, router.layers, layer_plan, rules, classes)
            names = []
            for net in sorted(net for net in pads if net):
                ends = sum(1 for pad in pads[net] if area.is_end(pad)) + len(by_net.get(net) or ())
                if ends < 2:
                    continue
                if net in waits:
                    skipped[net] = waits[net]
                else:
                    names.append(net)
        else:
            names = sorted(set(nets) | set(by_net))
        area.nets = set(names)
        router.area = area
        _confine_fields(router, area)
        outside, unreachable = _hold_outside(router, area)
        for net in sorted(by_net):                        # the landing of an exit is kept free for its net, like a pad
            if net not in area.nets:
                continue
            for exit_ in by_net[net]:
                width = exit_.width if exit_.width > 0.0 else float(router.parameters(net)["widths"][index[exit_.layer]])
                router.fields.add_extra(Point(exit_.at), width / 2.0, net, index[exit_.layer], index[exit_.layer])
        pours = power_module.Pours(router)
        released = None
        if improve.on(FANOUT_FIRST):                      # B-303: the pads the fan-out gave a via before this round
            released = _with_a_via_of_their_own(router, pours)
            pours.released |= set(released)
        router.guards = [pours, _Edge(area)]
        kept_off = 0
        if placed:                                        # B-413 (HR-SI-05): the noisy nets keep 3.0 mm off the pads of
            from . import noise as noise_module           # the sensitive parts the run placed - its switch is asked there
            kept_off = noise_module.keep_noise_off(router, classes, list(placed))
            if kept_off:
                router.log(f"confined: {router.noise_off.said}")
        try:
            kelvin = critical_module.kelvin_pads(board, classes, rules)
        except (KeyError, TypeError):
            kelvin = {}
        before = {net: _pieces(router, area, net) for net in names}
        # D-059: an end under a crystal is closed by HR-SI-06, not by the search. B-317 (no switch, no copper changes):
        # such a pad is FOUND and a connection that stays open on it says the rule; B-311 (its switch): it is held
        # back as well - nothing is laid to it
        legs_on = pairs_module.in_a_try()                 # (D-077: ONE MORE TRY - only inside `pairs.routing()`)
        if legs_on:
            closed_by_rule = pairs_module.hold_under_crystals(router, classes, sorted(area.nets), area.is_end)
        else:
            closed_by_rule = pairs_module.closed_pads(router, classes, sorted(area.nets), area.is_end)
            pairs_module.say_closed(router, closed_by_rule)
        deadline = None if time_limit_s is None else started + float(time_limit_s)
        tried: List[str] = []
        stopped: Dict[str, str] = {}
        steps: Dict[str, Tuple[str, object]] = {}
        for kind, what in _order(area, rules, classes, names):
            if deadline is not None and time.perf_counter() >= deadline:
                break
            step_nets = [what["p"], what["n"]] if kind == "pair" else [what]
            for net in step_nets:
                steps[net] = (kind, what)
            try:
                _lay(router, pours, kind, what, rules, kelvin)
                for net in step_nets:
                    _join_exits(router, area, net, critical_module.NO_VIA if kind == "crystal" else via_cost)
            except Exception as error:                    # v1's router is another module: one net it cannot take is
                for net in step_nets:                     # an open net with its reason, not the end of the area
                    stopped[net] = f"{type(error).__name__}: {str(error)[:160]}"
                ripup_module.refresh(router)
            tried += step_nets
        try:                                              # an exit's landing taken by a neighbour: the two once more, the other way round
            second = _second_chance(router, pours, area, tried, stopped, steps, rules, kelvin, via_cost, most, deadline)
        except Exception as error:                        # v1's router is another module: said, not the end of the area
            second = [{"net": None, "took_up": None, "kept": False, "open_before": None, "open_after": None,
                       "said": f"the second chance could not be given: {type(error).__name__}: {str(error)[:160]}"}]
            ripup_module.refresh(router)
        ripped = None
        if rip_in_a_try():                                # B-318 (V2-AREA-RIPUP): the rip-up, only inside `ripping()`
            try:
                # (a round the time limit ended has nets that never had their turn: nothing is taken up for it - and
                #  inside the rip-up no clock is read: its bound is work)
                late = deadline is not None and time.perf_counter() >= deadline
                ripped = [] if late else _rip_round(router, pours, area, tried, stopped, steps, rules, kelvin, via_cost, most)
            except Exception as error:                    # v1's router is another module: said, not the end of the area
                ripped = [{"for": [], "took_up": [], "kept": False, "open_before": None, "open_after": None,
                           "said": f"the rip-up could not be made: {type(error).__name__}: {str(error)[:160]}"}]
                ripup_module.refresh(router)
            for row in ripped:                                # said among the router's lines too: a proof keeps those
                router.log("rip-up: " + (row.get("said") or (
                    f"{' + '.join('/'.join(step) for step in row['took_up'])} taken up for {', '.join(row['for'])} - "
                    f"{'kept' if row['kept'] else 'taken back'}: {row['open_before']} -> {row['open_after']} open")))
        with_current = [net for net in tried if (rules["nets"].get(net) or {}).get("amps") and net not in stopped]
        try:
            power_module.fit_again(router, pours, with_current)       # v1's last look at the nets with a current
        except Exception as error:
            for net in with_current:
                stopped.setdefault(net, f"{type(error).__name__}: {str(error)[:160]}")
            ripup_module.refresh(router)
        try:
            tied = _tie_pours(router, pours, area, context)           # a pour that hangs on one pad: tied a second time
        except Exception as error:                        # v1's router is another module: said, not the end of the area
            tied = [{"pad": None, "net": None, "layer": None, "tied": False, "via": None,
                     "said": f"the pours could not be looked at: {type(error).__name__}: {str(error)[:160]}"}]
            ripup_module.refresh(router)
        result = _result(router, area, names, before, tried, stopped, skipped, outside, unreachable, most)
        result["pours_tied"] = tied
        if kept_off:                                      # B-413: what was kept off (and the guard's error, if it had one)
            result["noise_kept_off"] = router.noise_off.told()
        if legs_on or closed_by_rule:                     # (B-317: named wherever a pad is closed; B-311: always with its
            result["closed_by_rule"] = closed_by_rule     #  switch, and `pairs` only with it)
        if legs_on:
            result["pairs"] = pairs_module.report(router)
        elif improve.on(pairs_module.SWITCH):             # the plain round of a proof that has the try (D-077): the
            result["pair_lines"] = [list(pair) for pair in sorted({(what["p"], what["n"])            # pairs it laid
                                                                   for kind, what in steps.values() if kind == "pair"})]
        result["second_chance"] = second
        if ripped is not None:                            # B-318: only inside `ripping()` - the plain round has no such key
            result["ripup"] = ripped
        if released is not None:
            result["released"] = released
    except BaseException:
        board.undo(mark)                                  # nothing half-laid stays on the caller's board
        raise
    if not apply:
        board.undo(mark)
    result["seconds"] = round(time.perf_counter() - started, 2)
    return result


def _tie_pours(router: _Router, pours, area: _Area, context) -> List[dict]:
    """After the nets are laid: a piece of a pour that hangs on ONE pad of its net gets a second tie to the net - a
    via on a track the net has on another layer - where that pad has a track of its own now.

    WHY (KiCad 9's check of the thermal reliefs, `starved_thermal`; read in its source and MEASURED 2026-12-07 on
    synth_led_2layer, whose ground pour on B.Cu touches the one through-hole pad J1.2): the spokes of a pad into a
    piece of fill that joins nothing else of the net do not count ("N spokes connected to isolated island"). KiCad
    lets that pass while the pad has no track at all - but a track from the pad counts as ONE manual spoke, the
    pass is gone, and one spoke is fewer than the two it asks for: an error the board did not have before its net
    was routed. v1 answers this after KiCad's own judgement (pcbx.route.run: a second manual spoke); after
    `confined` nobody judges, so the cause is taken away - with a second tie the piece is no island and the pad's
    own spokes count.

    -> [{"pad", "net", "layer", "tied": bool, "via": [x, y] | None, "said"}] for every such pad of a net this call
    laid; `tied: false` says why no via stands (KiCad's DRC of the result will then name the pad)."""
    board, fields, grid = router.board, router.fields, router.grid
    stride = max(1, int(params.resolve("confined.tie_step_cells", context).value)) * float(grid.step)
    most = max(1, int(params.resolve("confined.tie_tries", context).value))
    pads = {pad.name: pad for members in board.net_pads().values() for pad in members}
    rows: List[dict] = []
    for net in sorted(pours.nets()):
        if net not in area.nets:
            continue
        own = [track for track in board.tracks if track.net == net and getattr(track, "kind", "") != "arc"]
        for layer in pours.layers_of(net):
            layer_name = fields.layers[layer]
            modes = {str(getattr(zone, "connect_pads", "") or "thermal") for zone in pours.zones.get((net, layer), [])}
            if not modes & {"thermal", "thru_hole_only"}:
                continue                                  # joined solid, or not at all: no spokes to count
            labels = pours.labels(net, layer)

            def piece_at(point) -> int:
                ix, iy = grid.cell(float(point[0]), float(point[1]))
                return int(labels[iy, ix]) if grid.inside(ix, iy) else 0
            held: Dict[int, List[str]] = {}
            for name, (iy, ix), _position in pours.holders(net, layer):
                if int(labels[iy, ix]):
                    held.setdefault(int(labels[iy, ix]), []).append(name)
            for label, names in sorted(held.items()):
                pad = pads.get(names[0]) if len(names) == 1 else None
                if pad is None or not area.has(*pad.pos):
                    continue                              # two ties or more, a via alone, or a pad that is not this area's
                if "thermal" not in modes and getattr(pad, "kind", "") != "thru_hole":
                    continue                              # a surface pad of a zone that spokes its through-hole pads alone
                if any(track.layer == layer_name and label in (piece_at(track.start), piece_at(track.end)) for track in own):
                    continue                              # a track of the net lies in this piece: that is a second tie
                touching = [track for track in own if track.layer in pad.copper_layers
                            and min(pad.polygon(track.layer).distance(Point(track.start)),
                                    pad.polygon(track.layer).distance(Point(track.end))) <= TOL]
                if not touching:
                    continue                              # no track of its own: KiCad counts its spokes as they are
                size, drill = router.parameters(net)["via"]
                home = Point(float(pad.pos[0]), float(pad.pos[1]))
                sites: List[Tuple[float, Pt]] = []
                for track in own:
                    if track.layer == layer_name:
                        continue
                    (ax, ay), (bx, by) = track.start, track.end
                    steps = int(max(abs(bx - ax), abs(by - ay)) / stride + 1e-9)
                    for number in range(steps + 1):
                        share = number / steps if steps else 0.0
                        at = (round(ax + (bx - ax) * share, 6), round(ay + (by - ay) * share, 6))
                        sites.append((home.distance(Point(at)), at))
                    sites.append((home.distance(Point(bx, by)), (round(bx, 6), round(by, 6))))
                tied: Optional[Pt] = None
                refused = "the net has no track on another layer to stand a via on"
                for _distance, at in sorted(set(sites))[:most]:
                    if piece_at(at) != label:
                        refused = "no place on the net's tracks lies over this piece of the pour"
                        continue
                    candidate = {"kind": "via", "net": net, "at": at, "size": float(size), "drill": float(drill)}
                    problems = router._problems([dict(candidate)])
                    if problems:
                        refused = f"{problems[0].get('type')} by {problems[0].get('other')}"
                        continue
                    transaction = Transaction(router)
                    transaction.lay([candidate])
                    transaction.commit()
                    pours.invalidate(own=net)
                    tied = at
                    break
                rows.append({"pad": pad.name, "net": net, "layer": layer_name, "tied": tied is not None,
                             "via": [tied[0], tied[1]] if tied is not None else None,
                             "said": (f"the pour of {net} on {layer_name} hangs on {pad.name} alone and the pad has a track of its own "
                                      f"now: KiCad would not count its thermal spokes (starved_thermal). "
                                      + (f"A via of {net} at ({tied[0]:g}, {tied[1]:g}) ties the pour to the net a second time."
                                         if tied is not None else f"No via could be laid for a second tie: {refused}."))})
    return rows


def _result(router: _Router, area: _Area, names: Sequence[str], before: Dict[str, List[dict]], tried: Sequence[str],
            stopped: Dict[str, str], skipped: Dict[str, str], outside: Dict[str, set], unreachable: Dict[str, List[str]],
            most: int) -> dict:
    """The result of `confined`, read from the board as it stands now (what v1 took back again is not counted).
    A connection is counted between the PIECES of a net in the area (`_pieces`): what was apart before and is one
    now is joined. Two kinds of end are never offered to the search and count as missing with their own sentence: a
    pad in the area without copper on its layers, and a pad v1 holds back (the sense pad of a shunt). A pad a RULE
    closed (HR-SI-06) counts in the try exactly as in the plain round: as the piece of its net it is - ONE ROW A
    CONNECTION."""
    board = router.board
    live = {item.uuid for item in list(board.tracks) + list(board.vias)}
    laid: Dict[str, List[object]] = {}
    for item in router.laid:
        if item.uuid in live:
            laid.setdefault(item.net, []).append(item)
    was_tried = set(tried)
    late = "the time limit ended before this net's turn"
    routed_rows: List[dict] = []
    open_rows: List[dict] = []
    exit_rows: List[dict] = []
    per_net: Dict[str, dict] = {}
    for net in sorted(names):
        now = _pieces(router, area, net)
        in_pieces = {pad.name for piece in now for pad in piece["pads"]}
        no_layer = sorted(unreachable.get(net) or ())
        held = router.held.get(net) or {}
        ends_here = {pad.name for pad in board.net_pads().get(net, []) if area.is_end(pad)}
        held_back = sorted(name for name in held if name in ends_here and name not in in_pieces
                           and name not in (outside.get(net) or ()))
        # (a pad v1 holds back was a piece of its own BEFORE - it is in `before` - and is none now)
        # B-311, ONE COUNT (CHECKER-2 on its first record, area h743_memory: the SAME bytes of copper, 16 failing rows in
        # the plain round and 19 in the try): a pad a RULE closed and the try holds back is A PIECE OF ITS NET AGAIN, as it
        # is in the plain round - a row is a CONNECTION, never a pad: both ends of one connection closed are ONE row, and
        # pads with nothing to be joined to (two pads of a part that lie on each other) have none
        ruled_out = set((getattr(router, "closed_by_rule", None) or {}).get(net) or ()) & set(held_back)
        if ruled_out:
            now = sorted(now + [piece for piece in before[net]
                                if piece["pads"] and all(pad.name in ruled_out for pad in piece["pads"])], key=_by_its_ends)
            in_pieces = {pad.name for piece in now for pad in piece["pads"]}
            held_back = [name for name in held_back if name not in in_pieces]
        connections = max(0, len(before[net]) - 1) + len(no_layer)
        missing = min(connections, max(0, len(now) - 1) + len(no_layer) + len(held_back))
        joined = connections - missing
        per_net[net] = {"connections": connections, "joined": joined, "open": missing}
        items = laid.get(net, [])
        tracks = [item for item in items if type(item).__name__ == "Track"]
        vias = [item for item in items if type(item).__name__ == "Via"]
        ends = sorted(in_pieces) + sorted(exit_.name for piece in now for exit_ in piece["exits"])
        if items or (connections and not missing):
            routed_rows.append({
                "net": net, "ends": ends, "connections": connections, "joined": joined, "complete": missing == 0,
                "tracks": [{"layer": track.layer, "start": [round(track.start[0], 6), round(track.start[1], 6)],
                            "end": [round(track.end[0], 6), round(track.end[1], 6)], "width_mm": round(float(track.width), 6)}
                           for track in tracks],
                "vias": [[round(via.x, 6), round(via.y, 6)] for via in vias],
                "items": [item.uuid for item in items],
                "laid_mm": round(sum(float(track.length) for track in tracks), 4),
                "length_mm": _length(board, net)})
        main = now[0] if now else None
        main_name = main["pads"][0].name if main and main["pads"] else (main["exits"][0].name if main and main["exits"] else "")
        for piece in now[1:]:
            needed = room = None
            if net in was_tried:
                said = _said(router, net, piece, stopped)
                try:
                    blocker = recovery_module.blocker_class(router, net, said)
                    ours, theirs = _cells_of(router, area, piece), _cells_of(router, area, main)
                    hemmed, at, where = _hemmed(router, area, net, ours, theirs, said, most)
                    cut = _cut(router, area, net, ours, theirs, most)
                    if cut is not None and not cut["open"]:
                        # room is missing on the layer the two share: the throat of the widest way is the place
                        hemmed, at, where = cut["between"], cut["at"], cut["layer"]
                        needed, room = cut["needed_mm"], cut["room_mm"]
                except Exception as error:                # the explanation must not cost the result
                    blocker, hemmed, at, where = "tool_fault", [], None, None
                    said += f" (and what hems it could not be named: {type(error).__name__}: {str(error)[:80]})"
            else:
                said, blocker, hemmed, at, where = late, NOT_TRIED, [], None, None
            if needed is None and where is not None:      # the first closed place of the plain way: what a track needs there
                parameters = router.parameters(net)
                needed = round(float(parameters["widths"][router.fields.layer_index[where]]) + 2.0 * float(parameters["clearance"]), 4)
            ends = _nearest(main, piece)
            by_rule = pairs_module.ruled(router, net, ends)   # B-317: an end that HR-SI-06 closes - the rule's sentence, not the search's
            if by_rule:
                said, blocker = by_rule, recovery_module.blocker_class(router, net, by_rule)
                hemmed, at, where, needed, room = [], None, None, None, None
            open_rows.append({"net": net, "ends": ends, "reason": blocker, "said": said,
                              "hemmed_by": hemmed, "at": at, "layer": where, "needed_mm": needed, "room_mm": room})
        for name in no_layer:
            open_rows.append({"net": net, "ends": [name, main_name], "reason": "ends_free_no_path",
                              "said": f"{name}: {held.get(name) or 'no copper on a layer of the area'}",
                              "hemmed_by": ["area"], "at": None, "layer": None, "needed_mm": None, "room_mm": None})
        for name in held_back:
            why = str(held.get(name) or "held back")
            open_rows.append({"net": net, "ends": [name, main_name],
                              "reason": recovery_module.blocker_class(router, net, why) if net in was_tried else NOT_TRIED,
                              "said": why if why.startswith("closed ") else f"{name}: {why}",     # (B-311: the rule's own sentence names its pad)
                              "hemmed_by": [], "at": None, "layer": None, "needed_mm": None,
                              "room_mm": None})
        for exit_ in area.exits.get(net) or ():
            home = next((piece for piece in now if exit_ in piece["exits"]), None)
            joined_to_something = home is not None and (bool(home["groups"]) or len(home["exits"]) > 1)
            ok = joined_to_something and _touching(board, net, exit_) is not None
            if ok:
                said = ""
            elif net not in was_tried:
                said = late
            elif net in stopped:
                said = f"the router stopped on this net: {stopped[net]}"
            else:
                said = exit_.said or ("nothing of this net in the area to join it to" if len(now) < 2 else "not reached")
            exit_rows.append({"net": net, "at": [exit_.at[0], exit_.at[1]], "layer": exit_.layer,
                              "width_mm": exit_.width if exit_.width > 0.0 else None, "ok": bool(ok), "said": said})
    for net in sorted(set(area.exits) - set(names)):       # an exit of a net that is not laid here is said, not dropped
        for exit_ in area.exits[net]:
            exit_rows.append({"net": net, "at": [exit_.at[0], exit_.at[1]], "layer": exit_.layer,
                              "width_mm": exit_.width if exit_.width > 0.0 else None, "ok": False,
                              "said": "its net is not laid here: " + skipped.get(net, "it has fewer than two ends in the area")})
    totals = {"nets": len(names), "connections": sum(row["connections"] for row in per_net.values()),
              "joined": sum(row["joined"] for row in per_net.values()), "open": sum(row["open"] for row in per_net.values())}
    return {"routed": routed_rows, "open": open_rows, "exits": exit_rows,
            "skipped": [{"net": net, "why": skipped[net]} for net in sorted(skipped)],
            "nets": per_net, "totals": totals, "grid_mm": float(router.grid.step), "seconds": 0.0}
