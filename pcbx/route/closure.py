"""
B-307 (F1-4, the board-level job) - v1's whole route stage UNDER A CLOSURE (swarm/INTERFACES.md A.5 / B.6; switch
V2-ROUTE-CLOSURE - it uses B-304's code, so V2-ROUTE-CONFINED has to be on too).

    pcbx.route.run.lay(run, laid=<uuids of the areas' copper>,
                       closure={"keep_in": polygon | None,
                                "closed": [{"layer": name | None, "polygon": polygon}],
                                "exits": [{"net", "at": [x, y], "layer", "width_mm", "current_a"}]})

the same dict as options["closure"] of the route stage (a polygon: a shapely polygon or a list of [x, y]; the
argument wins over the option). The proven areas come routed in themselves: their copper is on the board and named
by `laid`, their polygons are `closed` on their layers, and every connection that leaves an area ends on a boundary
pin - an `exit`: the end of the area's own track ON the polygon's edge, or a pad that lies on it.

What a closure changes in the stage - without one the stage is what it was, byte for byte:
  (a) EVERY Router of the stage is `Router` below - pcbx.route.confined._Router with the closure laid over its
      fields. The two questions every pass asks of the fields (may the centre line of a track lie here, may a via
      stand here) are answered with the closed polygons shut, and the exact check (`_problems`) names a piece that
      would enter one. So no pass - order, rip-up, recovery, mend, spokes - lays a track in a closed polygon of its
      layer or a via in a closed polygon of any layer.
  (b) OWN ROUTER ONLY: a second router knows no closure and is not asked.
  (c) the copper of the areas is LOCKED: copper of the board for the router - in no `laid`, in no net's result, so
      never ripped up, fitted to the judge, swept or taken off - and copper of this run for the judge (declared
      with the rest). A refusal that names it leaves it where it is: `closure.blamed` says which, and the stage
      goes on as for a refusal that names no copper of its own.
  (d) an exit is REAL copper: the cell of its point is an end of the piece of copper that lies on it - the only end
      that piece has inside its polygon. `closure.exits[].ok`: the piece that ends there is joined to an end of its
      net outside the polygon (or the net has none outside); `said` says why not.
      AN EXIT IS A PIN WITH A RATING (D-076): `current_a` (A; None: no rating) is what the area's proof sized the
      copper behind it for - the area's own load on that net. The area is entered AT ITS PINS ONLY (its locked copper
      is an end nowhere else) and is a LEAF: the exits of a piece of locked copper are ends only while nothing of the
      board hangs on that piece - of two pins on one piece the board takes one - so nothing but the area's own load
      passes a pin, rated or not. (A channel an area declares for a current of the board, F1-5, is not built: until
      it is, every exit is a leaf and `closure.exits[].leaf` says so.)
  (e) v1's supply regions are drawn by a search on the same fields: their corridor stays out of a polygon that
      closes the power layer.
  (f) back, in the summary and in run.json: `closure: {exits, inside, through, unserved, blamed, locked, open,
      second_router}` - `inside`: copper of the run that lies in a closed polygon; `through`: pieces of locked copper
      that copper of the board meets at more than one place (both always [] - they are measured, not assumed);
      `unserved`: the pads in a closed polygon that no exit serves (`hold_unserved`: held back, their open row says so).
  (g) B-323 - A PAD OVER THE EDGE: `served_from_outside(pad, closed, half_width_mm, margin_mm, layers)` says whether a
      track can END on a pad from outside the closed ground - ONE function for this job and for the area's proof
      (pcbx.area.prove `_shut_in` calls it by name: `proof.shut_in` and `closure.unserved` agree on every pad).
  (h) B-326 (D-099) - AN EXIT NOBODY MET IS NO PIN OF THE RESULT. The area's own copper brings its net to the exit and
      ends there; while no copper of the board arrives, that end hangs in the air: `track_dangling` for KiCad (and
      `via_dangling` for the via behind it), an error more than the input has for the judge (HR-OUT-03) - and a refusal
      for which copper of the STAGE was taken off (BUILDER-A, public_rp2040_minimal.route with J2_conn, 2026-12-09:
      seven judgements, refused). A pin of an IC that nothing is joined to is no fault of a board; the stub of an exit
      that nothing is joined to is no copper of the result. `unmet_stubs` names it on a board KiCad filled, and THE
      BOARD THE JUDGE IS SHOWN - at every settle, at the look, and where the board goes back as it came - IS THE
      STAGE'S BOARD LESS THESE STUBS (pcbx.route.run `_less_the_unmet`). The stage's own board keeps them: a net laid
      later may still meet the exit. What is published is a board the judge was shown, so the stub of an exit that
      stayed unmet is off it and named: `closure.exits[].taken_off: [uuid, ...]` beside `ok: false`, and
      `closure.taken_off`, the count of the areas' copper that is not on the board - measured, not assumed.
"""
from __future__ import annotations

import math
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

from shapely.geometry import LineString, Point, box
from shapely.ops import unary_union

from .. import improve, params
from ..run import InputError
from . import confined
from .core import Router as _V1Router
from .grid import TOL

Pt = Tuple[float, float]

SWITCH = "V2-ROUTE-CLOSURE"
KEYS = ("keep_in", "closed", "exits")
FAR_MM = 50.0                   # a closure without `keep_in` has no edge of its own: its world ends this far beyond the grid
INSIDE_MM = 0.01                # a centre line that runs further than this into a closed polygon lies IN it (an exit lies ON
#                                 its edge: the run to it touches the edge and no more)
WAY_DIRECTIONS = 32             # the directions tried for the way out of an exit (every 11.25 degrees: an edge of an area
#                                 runs along an axis or at 45 degrees)
NO_SECOND = "not asked: the stage ran under a closure"
UNSERVED = ("pad {pad} stands in a closed polygon ({layers}) and no exit of its net serves it: nothing of the board is laid into "
            "a proven area - the area's proof gives the pad an exit, or its polygon a hole")
SLIVER = (" (what of its copper lies outside the polygon is no place for the end of a track {width:g} mm wide: less than "
          "{need:g} mm deep)")
NOT_MET = ("not met: no copper of the board arrived at this exit - the area's own stub that ended on it ({pieces} piece(s)) "
           "is not on the board (an end in the air is no pin of the result, D-099)")
HAIR_OFF = ("met where the area's stub ends, {beyond:g} mm beyond the exit's point; the piece laid back onto the exit's own "
            "point ({pieces} piece(s)) is not on the board: KiCad counts no neighbour at its end (D-099)")
MARGIN_MM = 0.10                # `served_from_outside`, beyond half the track's width: the cell a centre line keeps from closed
#                                 ground (`confined.edge_cells`, one cell of v1's 0.05 mm grid) and ONE MORE, so that a cell of
#                                 the grid lies in the place that is left (a place narrower than a cell is no end for the search)


class ClosureError(InputError):
    """A closure that is not well formed - said with the name of what is wrong."""


class SwitchOff(RuntimeError):
    """A closure was handed to the route stage while its switch is off: with every v2 switch off pcbx is v1.0.0."""


def asked(options: Optional[dict], closure) -> Optional[dict]:
    """The closure the stage was given - the argument, else options["closure"] - or None: no closure, and no switch
    is asked. Raises SwitchOff where one was given and V2-ROUTE-CLOSURE (or V2-ROUTE-CONFINED, whose code it is) is off."""
    given = closure if closure is not None else (options or {}).get("closure")
    if given is None:
        return None
    for name in (SWITCH, confined.SWITCH):
        if not improve.on(name):
            raise SwitchOff(f"the route stage was given a closure, and the switch {name} is off "
                            f"(PCBX_TRY={SWITCH} turns the closure on for a run)")
    return given


def read(board, given) -> dict:
    """The closure, checked against the board -> {"keep_in": polygon | None, "closed": [(layer name | None, polygon)],
    "exits": [{"net", "at": (x, y), "layer", "width", "current_a"}], "locked": {}, "blamed": [], "unserved": [],
    "stubs": {}} - ONE dict for all the routers of the stage (`locked`: uuid -> kind of the areas' copper, `blamed`:
    what the judge named of it, `unserved`: the pads `hold_unserved` holds back, `stubs`: uuid -> [numbers of the
    exits] of the areas' copper that `unmet_stubs` ever named - B-326)."""
    if not isinstance(given, dict):
        raise ClosureError("closure is no dict {keep_in, closed, exits}")
    unknown = sorted(str(key) for key in set(given) - set(KEYS))
    if unknown:
        raise ClosureError(f"closure has keys it does not know: {', '.join(unknown)} (it has keep_in, closed, exits)")
    layers = list(board.copper_layers)
    pads = board.net_pads()
    closed: List[Tuple[Optional[str], object]] = []
    try:
        keep_in = None if given.get("keep_in") is None else confined._polygon(given["keep_in"], "closure.keep_in")
        for number, entry in enumerate(given.get("closed") or ()):
            if not isinstance(entry, dict) or "polygon" not in entry:
                raise ClosureError(f"closure.closed[{number}] is not {{layer | None, polygon}}")
            layer = entry.get("layer")
            if layer is not None and layer not in layers:
                raise ClosureError(f"closure.closed[{number}] names {layer}, which is no copper layer of the board")
            closed.append((layer, confined._polygon(entry["polygon"], f"closure.closed[{number}].polygon")))
    except confined.ConfinedError as error:
        raise ClosureError(str(error)) from None
    exits: List[dict] = []
    for number, entry in enumerate(given.get("exits") or ()):
        try:
            net, layer = entry["net"], entry["layer"]
            at = (round(float(entry["at"][0]), 6), round(float(entry["at"][1]), 6))
            width = float(entry.get("width_mm") or 0.0)
            amps = None if entry.get("current_a") is None else float(entry["current_a"])
        except (KeyError, TypeError, ValueError, IndexError, AttributeError) as error:
            raise ClosureError(f"closure.exits[{number}] is not {{net, at: [x, y], layer, width_mm, current_a}}: "
                               f"{error!r}") from None
        if amps is not None and not amps >= 0.0:            # (the rating of the pin, D-076: amperes, or None for none)
            raise ClosureError(f"closure.exits[{number}] of {net} has current_a {amps}: a rating is 0 A or more, or null")
        if net not in pads:
            raise ClosureError(f"closure.exits[{number}] names the net {net!r}, which the board does not have")
        if layer not in layers:
            raise ClosureError(f"closure.exits[{number}] of {net} lies on {layer}, which is no copper layer of the board")
        exits.append({"net": net, "at": at, "layer": layer, "width": width, "current_a": amps})
    exits.sort(key=lambda entry: (entry["net"], entry["layer"], entry["at"]))
    return {"keep_in": keep_in, "closed": closed, "exits": exits, "locked": {}, "blamed": [], "unserved": [], "stubs": {}}


class Router(confined._Router):
    """v1's Router under a closure (the module text, (a), (c), (d)). Built like v1's; `lay_over` lays the closure
    over it (without it this is v1's Router)."""
    closure: Optional[dict] = None                        # what `read` returned: one dict for every router of the stage
    edge = None                                           # confined._Edge: the exact check of the closure
    exit_items: Dict[int, object] = {}                    # id(exit) -> the copper of this board that lies on its point

    @property
    def locked(self) -> Dict[str, str]:
        """uuid -> "Track" | "Via": the copper of the proven areas (never in `laid`; declared to the judge)."""
        return {} if self.closure is None else self.closure["locked"]

    def groups(self, net: str) -> List[dict]:
        return _V1Router.groups(self, net)                # the board-level job joins every piece of a net: all count

    def cells(self, group: dict) -> Dict[Tuple[int, int, int], Pt]:
        """v1's cells less what lies in a polygon that closes its layer (confined._Router) - and AN AREA IS ENTERED AT
        ITS PINS ONLY (D-076: an exit is a pin, as on an IC): the copper of a proven area, locked, is no end anywhere
        but at the cell of its exit - a piece of it that lies on the area's edge is not one (pw_foc_drive, 2026-12-08:
        0.1 mm of stray 0.2 mm track beside a 0.29 mm exit; the board's track ended on its far end and the judge read
        the net's 1 A on the thin piece) - and AN AREA IS A LEAF: its exits are ends only while nothing of the board
        hangs on that copper yet. Once the board's own copper is joined to it, a further connection of the net ends
        on THAT copper (the board's trunk) and no current of another part passes through the area's."""
        area = self.area
        if area is None:
            return super().cells(group)
        locked = self.locked
        items = list(group.get("items") or ())
        own = dict(group)
        own["items"] = [item for item in items if getattr(item, "uuid", None) not in locked]
        out = super().cells(own) if len(own["items"]) < len(items) else super().cells(group)
        net = confined._net_of(group)
        exits = area.exits.get(net) if net is not None else None
        if exits and not out:                             # (nothing of the board on this piece yet: its pins are its ends)
            mine = {id(item) for item in items}
            for exit_ in exits:
                item = self.exit_items.get(id(exit_))
                if item is None or id(item) not in mine:
                    continue
                key = area.exit_cell(exit_)
                if key is not None:
                    out[key] = exit_.at
                    self.forced.add(key)                      # at every asking, as v1 forces a pad's centre: the power
        return out                                            # stage and a rip-up clear the set (see `lay_over`)

    def edge_problems(self, candidates: Sequence[dict]) -> List[dict]:
        """What of these pieces would enter a closed polygon (or leave `keep_in`): the closure's own exact check."""
        if self.edge is None or not candidates:
            return []
        return list(self.edge.problems(candidates[0]["net"], candidates))

    def _problems(self, candidates: List[dict]) -> List[dict]:
        problems = super()._problems(candidates)
        if not problems:                                  # v1's check, its guards - and then the closure, whoever asks
            problems = self.edge_problems(candidates)
        return problems


def lay_over(router: Router, shut: dict) -> None:
    """Lay the closure over a router that was just built on its board (before anything asks its fields): the area
    of pcbx.route.confined for EVERY net - `keep_in` (None: no edge but the board's own), the closed polygons, the
    exits - its two questions in the fields, its exact check in `_problems`, the cells of the exits as ends.
    A router the stage built as v1's (pcbx.route.run keeps its own line for that - other tasks change it) BECOMES the
    closure's here: the class has no state of its own, only what it asks of an area."""
    if not isinstance(router, Router):
        router.__class__ = Router
    grid, index = router.grid, router.fields.layer_index
    shape = shut["keep_in"]
    if shape is None:
        (x0, y0), (x1, y1) = grid.xy(0, 0), grid.xy(grid.nx - 1, grid.ny - 1)
        shape = box(min(x0, x1) - FAR_MM, min(y0, y1) - FAR_MM, max(x0, x1) + FAR_MM, max(y0, y1) + FAR_MM)
    by_net: Dict[str, List[confined._Exit]] = {}
    for entry in shut["exits"]:
        if entry["layer"] not in index:
            raise ClosureError(f"the exit of {entry['net']} at {list(entry['at'])} lies on {entry['layer']}, a layer the router "
                               f"does not lay on")
        by_net.setdefault(entry["net"], []).append(confined._Exit(entry["net"], entry["at"], entry["layer"], entry["width"]))
    context = params.Context(board=router.board, rules=router.rules_json, classes={}, layer_plan=router.plan)
    edge_cells = int(params.resolve("confined.edge_cells", context).value)
    end_cells = int(params.resolve("confined.end_cells", context).value)
    closed = [(None if layer is None else index[layer], polygon) for layer, polygon in shut["closed"]
              if layer is None or layer in index]
    area = confined._Area(router, shape, None, closed, None, by_net, edge_cells, end_cells)
    area.nets = {net for net in router.board.net_pads() if net}
    router.area = area
    router.closure = shut
    router.edge = confined._Edge(area)
    confined._confine_fields(router, area)
    confined._hold_outside(router, area)                  # (only with a `keep_in`: the pads outside it are no ends)
    router.exit_items = {}
    for net in sorted(by_net):
        for exit_ in by_net[net]:
            key = area.exit_cell(exit_)
            if key is None:
                exit_.said = "the exit lies outside the board"
                continue
            router.forced.add(key)                        # an end whatever the fields say there, like the centre of a pad
            width = exit_.width if exit_.width > 0.0 else float(router.parameters(net)["widths"][key[0]])
            router.fields.add_extra(Point(exit_.at), width / 2.0, net, key[0], key[0])     # its landing stays its net's
            way = _way_out(router, area, exit_, width)
            if way is not None:                           # ... and so does its first step away from the edge
                router.fields.add_extra(way, width / 2.0, net, key[0], key[0])
            item = confined._touching(router.board, net, exit_)
            if item is not None:
                router.exit_items[id(exit_)] = item
    shut["unserved"] = hold_unserved(router)


def served_from_outside(pad, closed, half_width_mm: float, margin_mm: float = MARGIN_MM, layers=None) -> bool:
    """B-323 - ONE ANSWER FOR THE BOARD JOB AND THE AREA'S PROOF (swarm/INTERFACES.md B.6): can a track whose half width
    is `half_width_mm` END on this pad from outside the closed ground? True where on ONE copper layer of the pad (of
    `layers`, where given) its copper holds a place at least `half_width_mm + margin_mm` outside EVERY polygon that
    closes that layer - the track's whole end then lies off the closed ground, and the search has a cell to end on
    (`margin_mm`: MARGIN_MM, two cells of v1's grid - see there; a caller with another grid passes its own). `closed`: [(layer name | None for every
    layer, polygon)], the closure's own form (`read`). Pure geometry - no router, no grid: a pad no polygon of its
    layer covers is served, a pad wholly inside one is not, and between the two the DEPTH of its copper outside
    decides (pw_foc_drive, 2026-12-08: the tab of U5 lies 0.28 mm over the edge of U8_gate_driver's polygon)."""
    need = max(0.0, float(half_width_mm)) + max(0.0, float(margin_mm))
    for layer in pad.copper_layers:
        if layers is not None and layer not in layers:
            continue
        shape = pad.polygon(layer)
        if shape is None or shape.is_empty:
            continue
        over = [polygon for name, polygon in closed if name is None or name == layer]
        if not over:
            return True
        ground = unary_union(over)
        left = shape.difference(ground.buffer(need) if need > 0.0 else ground)
        if not left.is_empty and float(left.area) > TOL * TOL:
            return True
    return False


def _half_widths(router: Router, net: str, pad) -> Dict[str, float]:
    """{layer: half the width of the net's track there} for the copper layers of a pad the router lays on."""
    index = router.fields.layer_index
    widths = router.parameters(net)["widths"]
    return {layer: float(widths[index[layer]]) / 2.0 for layer in pad.copper_layers if layer in index}


def _margin(router: Router) -> float:
    """`margin_mm` of `served_from_outside` as THIS router keeps it: its edge margin (`confined.edge_cells` cells) and one
    cell more (MARGIN_MM where the grid is v1's 0.05 mm and the margin one cell)."""
    area = router.area
    return (float(area.margin) if area is not None else 0.0) + float(router.grid.step)


def _exit_on(router: Router, net: str, group: dict) -> bool:
    """Does an exit of the net lie on copper of this piece (then it is served by its exit, whatever its depth)?"""
    area = router.area
    exits = (area.exits.get(net) if area is not None else None) or ()
    mine = {id(item) for item in group.get("items") or ()}
    return any(id(router.exit_items.get(id(exit_))) in mine for exit_ in exits if router.exit_items.get(id(exit_)) is not None)


def hold_unserved(router: Router) -> List[dict]:
    """A PAD IN A CLOSED POLYGON THAT NO EXIT SERVES - all its copper lies in polygons that close its layers, no
    copper and no exit lies on it, and its net has an end elsewhere (pw_foc_drive, 2026-12-08: R9.1, a pad of a part that is
    NOT the area's, stands in J4_conn's polygon; its connection said `no path` after six searches) - is HELD BACK as
    v1 holds the sense pad of a shunt (Router.held: no search starts from it or arrives at it), and its open row says
    why in place of `no path`.  -> the rows of `closure.unserved`: [{"net", "pad", "at", "said"}]."""
    index = router.fields.layer_index
    mine = UNSERVED.split("{pad}")[1].split("{layers}")[0]  # (asked again on a router that carries what was held before:
    for net in list(router.held):                           #  the pads are found anew, not lost with their own hold)
        router.held[net] = {name: why for name, why in router.held[net].items() if mine not in str(why)}
        if not router.held[net]:
            del router.held[net]
    rows: List[dict] = []
    pads = router.board.net_pads()
    closed = [polygon for _layer, polygon in (router.closure or {}).get("closed") or ()]
    for net in sorted(name for name in pads if name):
        if len(pads[net]) < 2:
            continue
        # (only a net with a pad whose CENTRE stands in a closed polygon is asked for its pieces: a pad that is shut in, or
        #  has only a sliver outside, has its centre there - on a board of 800 nets the grouping of every net at every
        #  router of the stage cost seconds)
        if not any(polygon.covers(Point(float(pad.pos[0]), float(pad.pos[1]))) for pad in pads[net] for polygon in closed):
            continue
        groups = _V1Router.groups(router, net)
        if len(groups) < 2:
            continue
        for group in groups:
            members = group["pads"]
            if not members or len(group["items"]) != len(members):
                continue                                  # (copper hangs on it: its exit, or the lack of one, is said under `exits`)
            # THE ROUTER'S OWN QUESTION: has the piece a cell that is an end? A pad whose copper reaches over the
            # polygon's edge has (pw_foc_drive: the tab of U5 - its centre 0.7 mm inside an area, most of it outside -
            # is met from outside), and so has a pad an exit lies on. B-323: a cell alone is not enough - the END of a
            # track needs half its width of the pad's copper outside the closed ground (`served_from_outside`, the
            # one function the area's proof asks too); a pad with only a sliver outside is held and says so
            ends = router.cells(group)
            over_the_edge = {pad.name: _half_widths(router, net, pad) for pad in members}
            if ends and (_exit_on(router, net, group) or any(
                    served_from_outside(pad, router.closure["closed"], half, _margin(router), [layer])
                    for pad in members for layer, half in over_the_edge[pad.name].items())):
                continue
            for pad in members:
                layers = [name for name in pad.copper_layers if name in index]
                said = UNSERVED.format(pad=pad.name, layers=", ".join(layers))
                if ends and over_the_edge[pad.name]:
                    half = min(over_the_edge[pad.name].values())
                    said += SLIVER.format(width=round(2.0 * half, 4), need=round(half + _margin(router), 4))
                router.held.setdefault(net, {})[pad.name] = said
                rows.append({"net": net, "pad": pad.name, "at": [round(float(pad.pos[0]), 4), round(float(pad.pos[1]), 4)],
                             "said": said})
    return rows


def _way_out(router: Router, area, exit_, width: float):
    """THE WAY OUT OF AN EXIT, KEPT FOR ITS NET: a line from the exit's point straight away from the closed polygon it
    lies on, as long as a via of the net needs room beside a track (half the via, the clearance, half the track).
    The fields take it as copper of the net - like the landing - so no via and no track of another net is laid right
    in front of the exit before the exit's own net has its turn (pw_foc_drive, 2026-12-07: the power stage stood a
    ground via 0.6 mm in front of the exit of Net-(U8-LO); the run to the exit was refused for its clearance and the
    connection stayed open). None for an exit that lies on no closed polygon of its layer."""
    spot = Point(exit_.at)
    layer = router.fields.layer_index[exit_.layer]
    mine = [polygon for number, polygon in area.closed
            if (number is None or number == layer) and float(polygon.boundary.distance(spot)) <= area.step + TOL]
    if not mine:
        return None
    parameters = router.parameters(exit_.net)
    length = float(parameters["via"][0]) / 2.0 + float(parameters["clearance"]) + width / 2.0
    best = None
    for number in range(WAY_DIRECTIONS):                  # the direction that leads furthest from the polygon(s)
        angle = 2.0 * math.pi * number / WAY_DIRECTIONS
        end = (exit_.at[0] + length * math.cos(angle), exit_.at[1] + length * math.sin(angle))
        off = min(float(polygon.distance(Point(end))) for polygon in mine)
        if best is None or off > best[0] + 1e-9:
            best = (off, end)
    if best is None or best[0] <= TOL:
        return None
    return LineString([exit_.at, best[1]])


def begun(router: Router) -> str:
    """The line of the log that says under what the stage runs."""
    shut = router.closure
    exits = [exit_ for members in router.area.exits.values() for exit_ in members]
    on_copper = sum(1 for exit_ in exits if id(exit_) in router.exit_items)
    layers = sorted({layer or "every layer" for layer, _polygon in shut["closed"]})
    return (f"route: under a closure - {len(shut['closed'])} closed polygon(s) ({', '.join(layers) or 'none'})"
            + ("" if shut["keep_in"] is None else ", a keep-in polygon")
            + f", {len(exits)} exit(s) of {len(router.area.exits)} net(s), {on_copper} with copper of an area on them; "
              f"a second router is {NO_SECOND}")


def lock(router: Router, brought: Sequence[object], ways_out: Optional[Iterable[str]] = None) -> List[str]:
    """The copper another stage laid, under a closure: what is no way out (B-309) is the copper of the proven areas -
    LOCKED (module text (c)); its reference stays whole under it like under copper the router laid.
    -> the uuids of what is NOT locked (the ways out): the stage takes them as `laid`, as it always did."""
    ways = {str(uuid) for uuid in ways_out or ()}
    locked = [item for item in brought if item.uuid not in ways]
    router.closure["locked"].update({item.uuid: type(item).__name__ for item in locked})
    if locked:
        router.guard_reference(locked)
    return [item.uuid for item in brought if item.uuid in ways]


def carry(router: Router, earlier: Router) -> None:
    """The closure of `earlier` on a router built on the board as it was written and read again (`_router_on`)."""
    lay_over(router, earlier.closure)
    locked = router.locked
    there = [item for item in list(router.board.tracks) + list(router.board.vias) if item.uuid in locked]
    if there:
        router.guard_reference(there)


def blamed(router, breaks: Sequence[dict]) -> int:
    """The copper of a proven area that a refusal of the judge names: it stays (module text (c)) and is said -
    rows {"uuid", "kind", "rule", "detail"} in the closure's `blamed`. -> how many rows are new."""
    shut = getattr(router, "closure", None)
    if not shut or not shut["locked"]:
        return 0
    rows = shut["blamed"]
    seen = {(row["uuid"], row["rule"]) for row in rows}
    new = 0
    for entry in breaks:
        for uuid in entry.get("uuids") or ():
            key = (str(uuid), entry.get("rule"))
            if key[0] in shut["locked"] and key not in seen:
                seen.add(key)
                rows.append({"uuid": key[0], "kind": shut["locked"][key[0]].lower(), "rule": key[1],
                             "detail": str(entry.get("detail", ""))[:200]})
                new += 1
    return new


def unmet_stubs(router, board, connectivity=None) -> List[str]:
    """B-326 (D-099; the module text, (h)) - THE STUBS OF THE EXITS NOBODY HAS MET on `board`, a board of the stage as
    KiCad filled it: the walk of pcbx.route.ends.loose_pieces among the WHOLE locked copper, BEGUN AT THE EXITS ONLY.
    It begins with the piece of an area's copper that ends on an exit's point where no copper stands or KiCad's own
    count finds no neighbour (within a cell beyond the point too, where the point lies on the piece: the edge of an
    area need not lie on the grid its stub was laid on - BUILDER-A, 2026-12-10), and takes what hung on it alone -
    piece after piece back to the first pad, via or junction that something still holds. So of a trunk with two
    exits only the branch nobody met goes, and an exit that copper of the board ends on keeps all of its copper.
    Locked copper that hangs somewhere else - an end in the air that is no exit - is no exit's stub: it is not named,
    it stays on every board, and it is the judge's to count. Fill that holds an end holds it (KiCad calls no end
    dangling that lies in fill of its net).
    `board` is not changed. -> the uuids, in the order they go; which exits each belongs to is kept in the closure
    (`stubs`: uuid -> [numbers of its exits in `exits`]) for `said`."""
    shut = getattr(router, "closure", None)
    if not shut or not shut["locked"] or not shut["exits"]:
        return []
    from . import ends as ends_module
    reach = float(getattr(getattr(router, "grid", None), "step", 0.0) or 0.0)
    points = [{"net": entry["net"], "layer": entry["layer"], "at": entry["at"], "reach": reach} for entry in shut["exits"]]
    pieces = ends_module.loose_pieces(board, shut["locked"], connectivity, at=points)
    kept = shut.setdefault("stubs", {})
    for piece in pieces:
        kept[piece["uuid"]] = sorted(set(kept.get(piece["uuid"], ())) | set(piece["points"]))
    return [piece["uuid"] for piece in pieces]


def _passing(final, shut: dict, entry: dict, reach: float):
    """The copper of an area that PASSES an exit's point and ends within `reach` beyond it (B-326: the stub of an edge
    that lies on no grid line runs on to the next grid point) -> (the track, how far beyond its end lies), or
    (None, None)."""
    spot = Point(entry["at"])
    for track in final.tracks:
        if track.uuid not in shut["locked"] or track.net != entry["net"] or track.layer != entry["layer"] \
                or getattr(track, "kind", "") == "arc":
            continue
        apart = min(math.hypot(end[0] - entry["at"][0], end[1] - entry["at"][1]) for end in (track.start, track.end))
        if apart <= reach + 1e-9 and float(LineString([tuple(track.start), tuple(track.end)]).distance(spot)) < 1e-4:
            return track, round(apart, 4)
    return None, None


def _inside(shut: dict, items: Sequence[object]) -> List[dict]:
    """The tracks among `items` whose centre line runs into a polygon that closes their layer, and the vias whose
    land reaches into a closed polygon of any layer."""
    found: List[dict] = []
    inner = [(layer, polygon.buffer(-confined.ON_EDGE_MM)) for layer, polygon in shut["closed"]]     # (ON the edge is not IN it)
    for item in items:
        if type(item).__name__ == "Track":
            line = LineString([tuple(item.start), tuple(item.end)])
            for layer, polygon in inner:
                if layer is not None and layer != item.layer:
                    continue
                within = line.intersection(polygon)
                if not within.is_empty and within.length > INSIDE_MM:
                    spot = within.representative_point()
                    found.append({"uuid": item.uuid, "kind": "track", "net": item.net, "layer": item.layer,
                                  "at": [round(spot.x, 4), round(spot.y, 4)], "mm": round(float(within.length), 4)})
                    break
        elif type(item).__name__ == "Via":
            spot = Point(float(item.x), float(item.y))
            if any(float(spot.distance(polygon)) < float(item.size) / 2.0 - TOL for _layer, polygon in shut["closed"]):
                found.append({"uuid": item.uuid, "kind": "via", "net": item.net, "layer": None,
                              "at": [round(float(item.x), 4), round(float(item.y), 4)], "mm": None})
    return found


def _copper(item) -> List[Tuple[Optional[str], object]]:
    """(layer | None for every layer, the shape of its copper) of a track, a via or a pad."""
    kind = type(item).__name__
    if kind == "Track":
        points = [tuple(item.start), tuple(item.end)]
        middle = getattr(item, "mid", None)
        if middle is not None:                              # an arc of the board: its chord through the middle point
            points.insert(1, tuple(middle))
        return [(item.layer, LineString(points).buffer(float(item.width) / 2.0))]
    if kind == "Via":
        return [(None, Point(float(item.x), float(item.y)).buffer(float(item.size) / 2.0))]
    shapes = []
    for layer in getattr(item, "copper_layers", None) or ():
        shape = item.polygon(layer)
        if shape is not None and not shape.is_empty:
            shapes.append((layer, shape))
    return shapes


def _meet(first, second):
    """A point where the copper of two items touches on a layer they share, or None."""
    for layer_a, shape_a in first:
        for layer_b, shape_b in second:
            if (layer_a is None or layer_b is None or layer_a == layer_b) and shape_a.intersects(shape_b):
                return shape_a.intersection(shape_b).representative_point()
    return None


def _groups(items: Sequence[object], shapes: Dict[int, list]) -> List[List[object]]:
    """The items in groups of copper that touches (each item in one group)."""
    parent = list(range(len(items)))

    def root(number: int) -> int:
        while parent[number] != number:
            parent[number] = parent[parent[number]]
            number = parent[number]
        return number
    for one in range(len(items)):
        for other in range(one + 1, len(items)):
            if root(one) != root(other) and _meet(shapes[id(items[one])], shapes[id(items[other])]) is not None:
                parent[root(other)] = root(one)
    groups: Dict[int, List[object]] = {}
    for number, item in enumerate(items):
        groups.setdefault(root(number), []).append(item)
    return list(groups.values())


def _through(shut: dict, final) -> List[dict]:
    """D-076, measured on the board the stage names: THE PIECES OF LOCKED COPPER THAT COPPER OF THE BOARD MEETS AT MORE
    THAN ONE PLACE. A piece met once is a leaf - nothing but its own load passes its pin; met twice, a current of the
    board has a way through the area's copper (and the judge reads a second way at the whole current, N-011).
    A piece: the locked tracks and vias of a net, and its pads in a closed polygon, as far as their copper touches;
    a place: copper of the board (tracks, vias) that touches the piece - what touches one another there is one place
    (two tracks that end on one pin).  -> [{"net", "places", "at": [[x, y], ...]}], [] where every area is a leaf."""
    locked = shut["locked"]
    theirs: Dict[str, List[object]] = {}
    ours: Dict[str, List[object]] = {}
    for item in list(final.tracks) + list(final.vias):
        if item.net:
            (theirs if item.uuid in locked else ours).setdefault(item.net, []).append(item)
    found: List[dict] = []
    for net in sorted(theirs):
        if net not in ours:
            continue
        mine = list(theirs[net])
        for pad in final.net_pads().get(net, []):
            if any(polygon.covers(Point(*pad.pos)) for _layer, polygon in shut["closed"]):
                mine.append(pad)
        shapes = {id(item): _copper(item) for item in mine + ours[net]}
        for piece in _groups(mine, shapes):
            if not any(getattr(member, "uuid", None) in locked for member in piece):
                continue                                    # (a pad of an area without copper of the area on it)
            meeting = [item for item in ours[net]
                       if any(_meet(shapes[id(item)], shapes[id(member)]) is not None for member in piece)]
            places = _groups(meeting, shapes)
            if len(places) < 2:
                continue
            at = []
            for place in places:
                spot = next(point for item in place for member in piece
                            for point in [_meet(shapes[id(item)], shapes[id(member)])] if point is not None)
                at.append([round(float(spot.x), 4), round(float(spot.y), 4)])
            found.append({"net": net, "places": len(places), "at": sorted(at)})
    return found


def said(router, final, connectivity=None, open_rows: Sequence[dict] = ()) -> dict:
    """What the closure has to say of the board the stage names (`final`, as it was read from its file):
    {"exits": [{net, at, layer, width_mm, current_a, leaf, ok, said, taken_off}], "inside": [...], "through": [...],
     "unserved": [{net, pad, at, said}], "blamed": [...], "locked": n, "taken_off": n,
     "open": [{net, ends, reason, said, hemmed_by, at, layer, needed_mm, room_mm}], "second_router"}.
    `open_rows`: the stage's own rows of what stays open (pcbx.route.recovery.open_rows).
    B-326: an exit's `taken_off` - the uuids of its stub (`unmet_stubs`) that are NOT on `final`: the exit stayed unmet
    and the board the judge was shown, and accepted, is without them; `taken_off` of the closure - how much of the
    areas' copper is not on `final` at all (the sum of the exits' lists, where a piece is no stub of two exits)."""
    shut = router.closure
    if connectivity is None:
        from .connectivity import Connectivity
        connectivity = Connectivity(final)
    step = float(router.grid.step)
    pads = final.net_pads()
    touching: List[Tuple[dict, List[object], Optional[object]]] = []
    for entry in shut["exits"]:
        spot = Point(entry["at"])
        mine = [polygon for layer, polygon in shut["closed"]
                if (layer is None or layer == entry["layer"]) and float(polygon.boundary.distance(spot)) <= step + TOL]
        item = confined._touching(final, entry["net"], confined._Exit(entry["net"], entry["at"], entry["layer"], entry["width"]))
        touching.append((entry, mine, item))
    components: Dict[str, List[List[object]]] = {}
    exits: List[dict] = []
    live = {item.uuid: item for item in list(final.tracks) + list(final.vias)}
    stubs = shut.get("stubs") or {}
    for number, (entry, mine, item) in enumerate(touching):
        net = entry["net"]
        row = {"net": net, "at": [entry["at"][0], entry["at"][1]], "layer": entry["layer"],
               "width_mm": entry["width"] if entry["width"] > 0.0 else None, "current_a": entry.get("current_a"),
               "leaf": True, "ok": False, "said": "",
               "taken_off": [uuid for uuid, numbers in stubs.items() if number in numbers and uuid not in live]}
        exits.append(row)
        beyond_mm = None
        if item is None and row["taken_off"]:               # B-326: what went may be a hair alone - the stub it was laid
            item, beyond_mm = _passing(final, shut, entry, step)       # back onto still passes the exit's point
        if item is None:
            row["said"] = (NOT_MET.format(pieces=len(row["taken_off"])) if row["taken_off"]
                           else "no copper of the area ends on this exit")
            continue

        def in_its_area(x: float, y: float) -> bool:
            return any(polygon.covers(Point(x, y)) for polygon in mine)
        if net not in components:
            components[net] = connectivity.components(net)
        piece = next((group for group in components[net] if any(member is item for member in group)), [item])
        members = {id(member) for member in piece}
        beyond = any(type(member).__name__ == "Pad" and not in_its_area(*member.pos) for member in piece)
        beyond = beyond or any(other is not None and id(other) in members and other_entry is not entry
                               and not in_its_area(*other_entry["at"]) for other_entry, _mine, other in touching
                               if other_entry["net"] == net)
        if beyond:
            row["ok"] = True
            if beyond_mm is not None:
                row["said"] = HAIR_OFF.format(beyond=beyond_mm, pieces=len(row["taken_off"]))
        elif not any(not in_its_area(*pad.pos) for pad in pads.get(net, [])) \
                and not any(other_entry["net"] == net and other_entry is not entry and not in_its_area(*other_entry["at"])
                            for other_entry, _mine, _other in touching):
            row["ok"], row["said"] = True, "the net has nothing outside this area"
        else:
            reasons = (router.results.get(net) or {}).get("reasons") or []
            row["said"] = ("the copper that ends on this exit is not joined to the rest of its net outside"
                           + (f": {str(reasons[0])[:200]}" if reasons else ""))
    own = [live[item.uuid] for item in router.laid if item.uuid in live]
    still_open = []
    for row in open_rows:                                  # B-336: with its CUT where the stage read one (recovery.cuts) -
        cut = row.get("cut") or {}                         # the keys pcbx.nudge takes; without one the row is what it was
        still_open.append({"net": row.get("net"), "ends": [row.get("end_a"), row.get("end_b")], "reason": row.get("blocker_class"),
                           "said": row.get("blocker"), "hemmed_by": list(cut.get("hemmed_by") or []), "at": cut.get("at"),
                           "layer": cut.get("layer") or row.get("layer_a"), "needed_mm": cut.get("needed_mm"),
                           "room_mm": cut.get("room_mm")})
    return {"exits": exits, "inside": _inside(shut, own), "through": _through(shut, final),
            "unserved": [dict(row) for row in shut.get("unserved") or ()],
            "blamed": [dict(row) for row in shut["blamed"]],
            "locked": len(shut["locked"]), "taken_off": sum(1 for uuid in shut["locked"] if uuid not in live),
            "open": still_open, "second_router": NO_SECOND}
