"""
pcbx.power.regions - the power regions of a board: shaped from the terminals of its rails and re-shaped when they
move (F2-2, task B-202; swarm/INTERFACES.md B.2; decision D-017; switch V2-POWER-REGIONS).

    result = build(board, plan, rules, design, nets=None, reserved_sites=None, apply=True, project=None, work=None,
                   before=False)
    result = follow(board, plan, rules, design, moved=None, apply=True, project=None, work=None, before=False)
             ... the result of `build` for the rails drawn again, with `rebuilt`, `stood`, `followed`, `follow`: a
             follow gives up no copper - no terminal that stood under its rail's region before is bare after (B-204)
    reach = Reach(board, plan, rules, design);  reach.ok(net, x, y);  reach.nearest(net, x, y)
    found = terminals(board, net, layer, rules)
    left = left_to_the_board(board, rails_of(plan))      THE BOARD'S OWN ZONES STAND (task B-316): the rails that are
             not drawn because the board carries them itself, or because their plane would lie over another net's zone
             - ONE rule, read by `build` (they are `kept`, with the reason), `follow` (not weighed, never built), `Reach`
             (a carried rail's home is its designer's copper; a plane that is not drawn has no reach) and by the hook of
             the route stage (pcbx.fanout.first). A zone pcbx did not draw is never given up.

`board`   the pcbx.board.Board the zones are laid on (through the model: `board.mark()` / `board.undo(mark)` take them
          back; `apply=False` does that itself). `plan`: the result of pcbx.power.layers (F2-1) - which rail is a
          region or a plane on which layer. `rules`: the rules.json dict (currents, widths, clearances); `design`:
          the pcbx.designrules.Rules of the board (what v1's fields are built with).
`nets`    only these rails are built; the regions of the others stand as they are and are obstacles.
`reserved_sites`  [{"at": [x, y], "diameter_mm"}] - via sites an area keeps for itself on the region layer
          (swarm/INTERFACES.md A.1 `reservations`): they stay holes.
`project`, `work`  with both, KiCad fills the result (hidden) and judges it: the figures of `judge` are measured on
          KiCad's own fill of the board, saved under `work` beside a copy of the project's rules (the candidate too:
          KiCad fills under the rules of the project beside the board it loads). `before`: the project's own board
          is filled and judged as well, and `judge.errors_new` is what the regions added to KiCad's errors - without
          the counts no copper decides (NOT_OF_COPPER: `invalid_outline`, which KiCad counts differently from check to
          check on a board whose outline is not closed); those stand beside it as `judge.errors_not_theirs`.

WHAT IT DOES (knowledge/research/power_regions.md section 3):
  1. the terminals of a rail on its layer are its vias and through-hole pads, each with the current of the copper
     that hangs on it (pcbx.rules.pad_amps; pads of one part count once - the judge's reading, N-011);
  2. the room of the layer is asked of v1's exact fields (pcbx.power.room.capacity) - copper and holes of other
     nets, the edge, rule areas, zones of other nets, reserved sites;
  3. pcbx.power.planner lays a tree per rail: every branch as wide as the current through it (IPC-2152 through the
     registry: `region.width`), a neck only at an end, rails taking turns;
  4. the outline of a rail's zone is its tree at those widths; ONE zone per rail and layer, solid connections,
     named `pcbx region <net>`; a rail that is a PLANE (the only rail of its layer) gets the board's outline;
  5. what could not be joined is `uncovered`, with the CUT that stops it: where the widest way to its tree is
     narrowest, how much room is there, how much is needed, what stands on both sides (pcbx.power.room.throat).

    result = {"zones": [{"net", "layer", "priority", "outline": [[x, y], ...], "area_mm2", "clearance_mm", "min_thickness_mm"}],
              "rails": [{"net", "layer", "as": region | plane, "amps", "terminals", "covered", "groups", "branches",
                         "tree_mm", "widest_mm", "neck_mm", "neck_needed_mm", "neck_at", "necks", "necked": [terminal names],
                         "source": [x, y], "source_name", "ends": [{"name", "at", "amps", "assumed"}],
                         "widths": [[amps, mm], ...]}],
              "uncovered": [{"net", "layer", "name", "at", "amps", "reason", "cut": {...} | None}],
              "kept": [{"net", "layer", "why"}], "rips": n, "rescued": n,
              "judge": {"filled_by": "kicad" | None, "board", "errors", "errors_by_type", "warnings_by_type", "unconnected",
                        "unconnected_on_rails": {net: n}, "rails": {net: {"layer", "pieces", "terminals", "in_fill",
                        "filled_mm2", "outside": [{"name", "at"}]}}, "errors_before", "unconnected_before", "errors_new"
                        (with `before`; "errors_not_theirs" beside it where KiCad counted more of NOT_OF_COPPER),
                        "necks": the report of pcbx.power.necks.measure}, "seconds"}
`kept`: the rails of the plan that are NOT drawn, each with its reason - its layer is no copper layer of the board, or
the board's own zones stand (`left_to_the_board`). A rail the board carries itself is served by its designer's copper;
the terminals of a PLANE that is not drawn because its layer is another net's are in `uncovered` - named as not served.
`rips`: how often the plan took branches of other rails up; `rescued`: how many steps of the planner's rescue were kept
(a terminal that stayed open laid through the others' corridors, kept only where fewer were left open than before).
`source`, `ends` and `widths` are what a rail is MEASURED with on KiCad's fill (F2-3, D-025; pcbx.power.necks): where
its current comes from, what each terminal draws (a copper group's current once), and the width each current that
flows in its tree needs. `judge.necks` says per region: one piece? does every neck carry the current through it?
and, beside it, the narrowest neck against the rail's whole current.
`necked`: the terminals that found no way at the width their current asks for and were joined all the same by the
widest way there is (the planner's last resort): a region reaches every via its copper can reach; what is too thin
for its current is a neck that is said here, in `necks`, and - measured on KiCad's fill - in `judge.necks`.
`neck_mm` is the narrowest neck the PLAN laid for a rail (None: none), `neck_needed_mm` the width its current asks
for, `neck_at` its place: the pieces that are narrower than the plan draws them, each at an end and no longer than
`region.neck_mm` - they are the report of B-203 before KiCad's fill is measured.
B-203 (F2-3, D-025) - EVERY NECK AGAINST THE CURRENT THROUGH IT. A neck is judged against what the current THROUGH
it asks for by IPC-2152 ALONE (`region.neck_width`: the smaller of the two sums of sink currents on its sides, never
above the rail's whole current) - not against the least width of the net's conductors, which is a rule for tracks
and which `region.width`, the width a piece is DRAWN with, keeps. So `widths` (the table KiCad's fill is measured
against, pcbx.power.necks), a neck's `needed_mm` and `neck_needed_mm` are the current's own figures; a neck's
`planned_mm` is what the plan draws for that current and `below` says whether it was laid narrower than the current
asks - the neck the judge will name. An end is `assumed` where a pad of its piece has no current of its own in
currents.yaml and was read with the net's whole. Nothing of this changes what is drawn.
"""
from __future__ import annotations

import math
import time
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np
from shapely.geometry import LineString, Point, Polygon
from shapely.ops import nearest_points, unary_union
from shapely.prepared import prep
from shapely.strtree import STRtree

from .. import improve, params
from ..route.grid import Fields, rasterise
from . import grow as grow_module
from . import necks as necks_module
from . import values
from .planner import Plan, Rail, Terminal
from .room import capacity, throat

SWITCH = "V2-POWER-REGIONS"
ZONE_NAME = "pcbx region {net}"
RESERVED = "pcbx:reserved"          # the pseudo net of a reserved via site in the fields
REGION_PREFIX = ZONE_NAME.split("{")[0].strip()        # "pcbx region": what the name of every zone pcbx draws starts with
MARGIN_SWITCH = "V2-REGION-MARGIN"  # B-213: the margin of a region as a zone of its own
MARGIN_NAME = ZONE_NAME + " margin"  # "pcbx region {net} margin": the same net and layer, over the lean region
MARGIN_PRIORITY = -1                # MEASURED (scratch\b213\two_zones_scene.py, 2026-12-10, KiCad 9.0.6): the margin's priority
#                                     against its region's. BELOW it (-1): KiCad fills the two as ONE piece (18.42 of 18.44 mm2
#                                     drawn), its DRC says nothing it does not say without the margin, and the LEAN region keeps
#                                     its whole fill (8.947 of 8.96) - the margin fills what lies outside it. EQUAL: the error
#                                     `zones_intersect` (intersecting zones must have distinct priorities). ABOVE (+1): one piece
#                                     and silent too, but the lean region's own fill is cut to what sticks out of the margin.
#                                     So that no margin shares its number with ANY zone of the layer, `_build` numbers the
#                                     regions two apart while the switch is on (`stride`)
MARGIN_ROUNDS = 2                   # ASSUMED (B-213): how often `build` takes off the margins KiCad names in an error, rail by
#                                     rail, before every margin left goes too (each round is one more fill and check)
# a count of KiCad's check that no copper decides (2026-12-08, CHECKER-2's scene of buspirate5: SIX checks of ONE saved
# board count 8, 8, 9, 8, 8, 9 `invalid_outline` - the board's outline is not closed, and KiCad's count of what is wrong
# with it changes from check to check): where such a count is higher with the regions than on the board as it came it is
# not held against them - no region touches Edge.Cuts. Said as `errors_not_theirs` beside `errors_new` (`of_copper`)
NOT_OF_COPPER = ("invalid_outline",)


class RegionError(ValueError):
    """An input of pcbx.power.regions that is not well formed."""


class SwitchOff(RuntimeError):
    """The power regions were asked for while V2-POWER-REGIONS is off: with every v2 switch off pcbx is v1.0.0."""


# --------------------------------------------------------------------------------------------- what a rail has to reach
def _copper_groups(board, net: str) -> Tuple[List[object], List[int]]:
    """(the pads, tracks and vias of a net, the number of the piece of copper each belongs to): two of them are one
    piece where their copper touches on a common layer. Zones do not count - they are what is being built."""
    items = list(board.copper_items(net))
    shapes, layers = [], []
    for item in items:
        kind = type(item).__name__
        if kind == "Pad":
            shapes.append(item.polygon())
            layers.append(set(item.copper_layers))
        elif kind == "Via":
            shapes.append(item.shape)
            layers.append(set(item.layers))
        else:
            shapes.append(item.shape)
            layers.append({item.layer})
    parent = list(range(len(items)))

    def find(number: int) -> int:
        while parent[number] != number:
            parent[number] = parent[parent[number]]
            number = parent[number]
        return number
    if items:
        tree = STRtree(shapes)
        for first, shape in enumerate(shapes):
            if shape is None or shape.is_empty:
                continue
            for second in tree.query(shape.buffer(1e-6)):
                second = int(second)
                if second <= first or not (layers[first] & layers[second]) or find(first) == find(second):
                    continue
                if shape.distance(shapes[second]) <= 1e-6:
                    parent[find(second)] = find(first)
    return items, [find(number) for number in range(len(items))]


def terminals(board, net: str, layer: str, rules: dict) -> List[dict]:
    """The places a rail's region has to reach on a layer: its vias and through-hole pads that have copper there -
    [{"name", "kind": via | pad, "at": [x, y], "radius_mm", "group", "amps", "pads": [pad names of its piece],
    "assumed"}], sorted by name. `amps`: the current of the piece of copper the terminal belongs to - the pads of one
    part count once, with the largest of them, never above the net's own current (N-011, as pcbx.checker reads a
    side); None where the net has no current known. `assumed` (B-203): a pad of that piece has no current of its own
    (currents.yaml `pads:`) and was read with the net's whole current - the careful side, and often far above what
    the pin draws. Terminals with the same `group` are joined by copper elsewhere."""
    entry = ((rules or {}).get("nets") or {}).get(net) or {}
    net_amps = float(entry["amps"]) if entry.get("amps") else None
    of_pads = entry.get("pad_amps") or {}
    items, groups = _copper_groups(board, net)
    current: Dict[int, Optional[float]] = {}
    pads_of: Dict[int, List[str]] = {}
    for item, group in zip(items, groups):
        if type(item).__name__ == "Pad":
            pads_of.setdefault(group, []).append(item.name)
    assumed: Dict[int, bool] = {}                         # a piece with a pad that has no current of its own (read with the net's whole)
    for group, names in pads_of.items():
        if net_amps is None:
            current[group] = None
            continue
        parts: Dict[str, float] = {}
        for name in names:
            value = min(net_amps, max(0.0, float(of_pads[name]))) if name in of_pads else net_amps
            ref = name.rsplit(".", 1)[0]
            parts[ref] = max(parts.get(ref, 0.0), value)
            assumed[group] = assumed.get(group, False) or name not in of_pads
        current[group] = min(net_amps, float(sum(parts.values())))
    found = []
    for item, group in zip(items, groups):
        kind = type(item).__name__
        if kind == "Via" and layer in item.layers:
            found.append({"name": f"via@{item.x:g},{item.y:g}", "kind": "via", "at": [float(item.x), float(item.y)],
                          "radius_mm": float(item.size) / 2.0})
        elif kind == "Pad" and layer in item.copper_layers:
            found.append({"name": item.name, "kind": "pad", "at": [float(item.pos[0]), float(item.pos[1])],
                          "radius_mm": min(float(item.w), float(item.h)) / 2.0})
        else:
            continue
        found[-1].update(group=group, amps=current.get(group, 0.0 if net_amps is not None else None),
                         pads=sorted(pads_of.get(group, [])), assumed=bool(assumed.get(group, False)))
    found.sort(key=lambda terminal: terminal["name"])
    return found


def rails_of(plan: dict, nets: Optional[Sequence[str]] = None) -> List[dict]:
    """The rails of a plan (pcbx.power.layers) that get copper area on an inner layer: [{"net", "layer", "as"}] in the
    plan's own order (`region_order`: hardest first)."""
    wanted = None if nets is None else set(nets)
    listed = {rail["net"]: rail for rail in plan.get("rails") or [] if rail.get("as") in ("region", "plane") and rail.get("layer")}
    order = [net for net in plan.get("region_order") or [] if net in listed] + sorted(set(listed) - set(plan.get("region_order") or []))
    return [{"net": net, "layer": listed[net]["layer"], "as": listed[net]["as"]} for net in order if wanted is None or net in wanted]


# --------------------------------------------------------------------------------------------- the fields of a layer
def _own_zone(zone, net: str, layer: str) -> bool:
    return zone.net == net and layer in zone.layers and not zone.is_rule_area and (zone.name or "") == ZONE_NAME.format(net=net)


def _own_margin(zone, net: str, layer: str) -> bool:
    """A margin zone pcbx drew for the rail's region on the layer (B-213)."""
    return zone.net == net and layer in zone.layers and not zone.is_rule_area and (zone.name or "") == MARGIN_NAME.format(net=net)


def margins_on() -> bool:
    return bool(improve.on(MARGIN_SWITCH))


def _fill_of(board, net: str, layer: str):
    """The fill of a rail on a layer as KiCad made it: of its region and, where it has any, of its margin zones (B-213)
    -> (the region's zone | None, the fill, its pieces, its area in mm2). Without a margin: the region's own numbers,
    as they were."""
    zone = next((zone for zone in board.copper_zones if _own_zone(zone, net, layer)), None)
    if zone is None:
        return None, None, 0, 0.0
    margins = [other for other in board.copper_zones if _own_margin(other, net, layer)]
    if not margins:
        return zone, zone.fill(layer), zone.pieces(layer), zone.filled_area(layer)
    whole = necks_module.as_one_copper([zone.fill(layer)] + [other.fill(layer) for other in margins])
    if whole is None:
        return zone, None, 0, 0.0
    parts = necks_module.solid_parts(whole)               # (a sliver beside a larger piece is no piece of its own)
    return zone, whole, len(parts), float(whole.area)


def of_copper(new: Dict[str, int]) -> Tuple[Dict[str, int], Dict[str, int]]:
    """KiCad's errors the board did not have, `new` ({type: how many more}) -> (those that are held against the copper
    pcbx drew, those that are not its doing - NOT_OF_COPPER)."""
    theirs = {name: count for name, count in new.items() if name not in NOT_OF_COPPER}
    return theirs, {name: count for name, count in new.items() if name in NOT_OF_COPPER}


def left_to_the_board(board, rails: Sequence[dict]) -> List[dict]:
    """THE BOARD'S OWN ZONES STAND - ONE RULE for `build`, `follow`, `Reach` and the hook of the route stage
    (pcbx.fanout.first; task B-316, the coordinator's ruling of 2026-12-08). F2's plan is made `as for a board that has
    no zone yet` (pcbx.power.layer_choice), and boards bring zones: the plan may give a rail a layer the board's designer
    gave to another net, or a second copper area to a rail that has one (CHECKER-2 on royalblue54l_feather.route,
    2026-12-08: VDD planned as a plane on In3.Cu, where the board has its ground plane, while VDD has its own planes on
    In2.Cu and In4.Cu - `pcbx region VDD` took the ground's fill there from 1032.91 mm2 in one piece to 6.22 mm2 in 33).
    A ZONE PCBX DID NOT DRAW IS NEVER GIVEN UP. The rails of `rails` ([{"net", "layer", "as"}], `rails_of`) that are
    therefore NOT drawn, each with the reason - a zone here is one pcbx did not draw (its name does not start with
    `pcbx region`; a rule area is none):
      * the board brings a zone of the rail itself, on the plan's layer or on another INNER layer (`carried`: those
        layers): the rail has its copper area from its designer, on the layer he chose - it is kept as it is;
      * the rail is planned as a PLANE and its layer carries a zone of another net: a plane takes the board's outline
        with a priority above every zone of its layer - the other net would lose its copper there.
    A REGION beside another net's zone is not left to the board: it is shaped in the room that zone leaves (`_fields`
    reads the zone as copper of its net). A zone of the rail on an OUTER layer alone - a pour under a regulator - is
    no copper area of the rail: the plan's own reading (layer_choice `pour`). A rail whose layer is no copper layer of
    the board is not named here (`build` says so itself).
    -> [{"net", "layer", "as", "why", "carried": [layers], "on_its_layer": is one of them the plan's layer}]"""
    layers = list(board.copper_layers)
    inner = set(layers[1:-1])
    theirs = [zone for zone in board.copper_zones
              if zone.net and not zone.is_rule_area and not (zone.name or "").startswith(REGION_PREFIX)]
    out = []
    for rail in rails:
        net, layer = rail["net"], rail["layer"]
        if layer not in layers:
            continue
        carried = [name for name in layers
                   if (name in inner or name == layer) and any(zone.net == net and name in zone.layers for zone in theirs)]
        others = sorted({zone.net for zone in theirs if zone.net != net and layer in zone.layers})
        if carried:
            why = (f"the board brings a zone of {net} that pcbx did not draw (on {', '.join(carried)}): the rail has its "
                   f"copper area from its designer and is kept as it is")
        elif rail.get("as") == "plane" and others:
            why = (f"{layer} carries the board's own zone of {', '.join(others[:3])}: a plane of {net} would take its "
                   f"copper there, and a zone pcbx did not draw is never given up")
        else:
            continue
        out.append({"net": net, "layer": layer, "as": rail.get("as"), "why": why, "carried": carried,
                    "on_its_layer": layer in carried})
    return out


def _fields(board, design, rules: dict, building: Sequence[dict], reserved_sites, context) -> Fields:
    """v1's exact fields of the board as it stands, for the layers of the rails that are built: far enough to see
    the room of the widest corridor, the zones of every other net on those layers as copper of that net (their fill
    where KiCad made one, else their outline), reserved via sites as copper of nobody."""
    widest = 0.0
    for rail in building:
        entry = (rules.get("nets") or {}).get(rail["net"]) or {}
        widest = max(widest, float((entry.get("width_min_mm") or {}).get(rail["layer"]) or 0.0) / 2.0
                     + float(values.number("zone.clearance", context, net=rail["net"])))
    reach = min(float(values.number("region.reach_max_mm", context)), max(1.0, widest + 0.3))
    fields = Fields(board, design, None, step=None, reach=reach)
    index = fields.layer_index
    mine = {(rail["net"], rail["layer"]) for rail in building}
    for zone in board.copper_zones:
        if not zone.net:
            continue
        for layer in zone.layers:
            if layer not in index or layer not in {name for _net, name in mine} or (zone.net, layer) in mine:
                continue
            shape = zone.fill(layer) if zone.is_filled else None
            if shape is None or shape.is_empty:
                shape = zone.outline
            if shape is not None and not shape.is_empty:
                fields.add_extra(shape, 0.0, zone.net, index[layer], index[layer])
    for site in reserved_sites or ():
        try:
            at, radius = (float(site["at"][0]), float(site["at"][1])), float(site.get("diameter_mm") or 0.0) / 2.0
        except (KeyError, TypeError, ValueError, IndexError) as error:
            raise RegionError(f"a reserved site is not {{at: [x, y], diameter_mm}}: {error!r}") from None
        for layer in {name for _net, name in mine}:
            fields.add_extra(Point(at), radius, RESERVED, index[layer], index[layer])
    return fields


def _thinnest(net: str, layer: str, context) -> float:
    """The least width (mm) any piece of a region is drawn with: the zone's least thickness and a margin, so that
    KiCad's fill keeps it (`region.fill_margin_mm`)."""
    return float(values.number("zone.min_thickness", context, net=net, layer=layer)) + float(values.number("region.fill_margin_mm", context))


def _floor(entry: dict, net: str, layer: str, context) -> float:
    """The least width (mm) of copper of a rail on a layer: the least any conductor of the net may have (rules.json
    `stub_width_mm`), never thinner than what the fill keeps."""
    return max(float((entry.get("stub_width_mm") or {}).get(layer) or 0.0), _thinnest(net, layer, context))


def _planner_rail(board, fields: Fields, rules: dict, rail: dict, context) -> Tuple[Rail, List[dict]]:
    """One rail for the planner, and its terminals as `terminals` lists them (those inside the grid)."""
    net, layer = rail["net"], rail["layer"]
    number = fields.layer_index[layer]
    grid = fields.grid
    entry = (rules.get("nets") or {}).get(net) or {}
    clearance = float(values.number("zone.clearance", context, net=net))
    floor = _floor(entry, net, layer, context)
    room = capacity(fields, net, number, clearance)
    listed, made = [], []
    for terminal in terminals(board, net, layer, rules):
        ix, iy = grid.cell(*terminal["at"])
        if not grid.inside(ix, iy):
            continue
        listed.append(terminal)
        made.append(Terminal(terminal["name"], (iy, ix), terminal["at"], amps=terminal["amps"], group=terminal["group"],
                             radius=terminal["radius_mm"]))

    def width(amps: float) -> float:                      # what a piece is DRAWN with
        return float(values.number("region.width", context, net=net, layer=layer, amps=round(float(amps), 6)))

    def asked(amps: float) -> float:                      # what the CURRENT alone asks for: a neck is judged against it (D-025)
        return float(values.number("region.neck_width", context, net=net, layer=layer, amps=round(float(amps), 6)))
    return Rail(net, made, room, width, floor, clearance, amps=entry.get("amps"), thin=_thinnest(net, layer, context),
                asked=asked), listed


# --------------------------------------------------------------------------------------------- from a tree to a zone
def _shape_of(tree, grid, least_half: float):
    """The copper of a rail as the plan has it: every piece of its tree at its width, a neck cell by cell, the land of
    every terminal that is joined. -> a shapely geometry (empty: nothing joined)."""
    parts = []
    for chain in tree.chains():
        points = [grid.xy(ix, iy) for iy, ix in chain["cells"]]
        if chain["neck"]:
            for point, half in zip(points, chain["halves"]):
                parts.append(Point(point).buffer(max(float(half), least_half), 8))
        elif len(points) > 1:
            parts.append(LineString(points).buffer(max(float(chain["half_mm"]), least_half), 8))
    for index in tree.joined:
        terminal = tree.rail.terminals[index]
        parts.append(Point(terminal.at).buffer(max(terminal.radius, least_half), 8))
        ix_iy = grid.xy(terminal.cell[1], terminal.cell[0])
        if math.hypot(ix_iy[0] - terminal.at[0], ix_iy[1] - terminal.at[1]) > 1e-9:     # its cell's centre is where the branch ends
            parts.append(LineString([ix_iy, terminal.at]).buffer(max(min(terminal.radius, tree.half(terminal.cell)), least_half), 8))
    return unary_union(parts) if parts else Polygon()


def _ring(shape, tolerance: float) -> List[Tuple[float, float]]:
    simple = Polygon(shape.exterior).simplify(tolerance)
    if simple.is_empty or not simple.is_valid or simple.geom_type != "Polygon":
        simple = Polygon(shape.exterior)
    return [(round(x, 4), round(y, 4)) for x, y in list(simple.exterior.coords)[:-1]]


def _figures(tree, planned, listed: Sequence[dict]) -> dict:
    """What a rail's tree gives the measure of its necks (pcbx.power.necks.figures) with the table of what the CURRENT
    ALONE asks for (`region.neck_width`, D-025 - B-203), each end marked `assumed` where its current is the net's whole
    for want of its own."""
    figures = necks_module.figures(tree, planned.asked)
    assumed = {terminal["name"] for terminal in listed if terminal.get("assumed")}
    for end in figures["ends"]:
        end["assumed"] = bool(end["name"] in assumed and float(end.get("amps") or 0.0) > 0.0)
    return figures


def _necks(tree, grid) -> List[dict]:
    """The pieces of a tree the last resort laid narrower than the plan draws them: [{"at", "width_mm" as drawn,
    "needed_mm" what the current THROUGH it asks for (IPC-2152 alone, D-025 - B-203), "planned_mm" what the plan draws
    for that current (never below the rail's least width), "below": drawn narrower than the current asks - the neck
    the judge will name -, "amps", "length_mm"}]."""
    found = []
    for chain in tree.chains():
        if not chain["neck"]:
            continue
        needed = tree.rail.asked(chain["amps"])               # what the CURRENT through it asks for: no floor of a track's
        number = min(range(1, len(chain["cells"])), key=lambda index: chain["halves"][index])
        iy, ix = chain["cells"][number]
        x, y = grid.xy(ix, iy)
        width = 2.0 * float(chain["half_mm"])
        found.append({"at": [x, y], "width_mm": round(width, 4), "needed_mm": round(needed, 4),
                      "planned_mm": round(2.0 * tree.rail.half(chain["amps"]), 4), "below": bool(width + 1e-9 < needed),
                      "amps": round(float(chain["amps"]), 6), "length_mm": round((len(chain["cells"]) - 1) * grid.step, 3)})
    return found


# --------------------------------------------------------------------------------------------- build
def build(board, plan: dict, rules: dict, design, nets: Optional[Sequence[str]] = None, reserved_sites: Optional[Sequence[dict]] = None,
          apply: bool = True, project=None, work=None, context=None, before: bool = False) -> dict:
    """Shape the regions of the rails of `plan` on their layers (module text). Raises SwitchOff while V2-POWER-REGIONS
    is off. B-213: with `project` and `work` a margin that KiCad's DRC names in an error is taken off again and the
    board is judged anew (`_refused_margins_off`; the result's `margins` says which and why)."""
    if not improve.on(SWITCH):
        raise SwitchOff(f"pcbx.power.regions is behind the switch {SWITCH}: it is off (PCBX_TRY={SWITCH} turns it on for a run)")
    started = time.perf_counter()
    rules = rules or {"nets": {}}
    if context is None:
        context = params.Context(project=project, board=board, rules=rules, layer_plan=plan)
    copper_layers = list(board.copper_layers)
    kept: List[dict] = []
    building: List[dict] = []
    asked = rails_of(plan, nets)
    left = {row["net"]: row for row in left_to_the_board(board, asked)}          # the board's own zones stand (one rule)
    for rail in asked:
        if rail["layer"] not in copper_layers:
            kept.append({**rail, "why": f"{rail['layer']} is no copper layer of this board"})
        elif rail["net"] in left and left[rail["net"]]["on_its_layer"]:
            kept.append({**rail, "why": "the board has a zone of this rail on the layer that pcbx did not draw: it is kept as it is"})
        elif rail["net"] in left:                         # carried on another inner layer, or a plane over another net's zone
            kept.append({**rail, "why": left[rail["net"]]["why"]})
        else:
            building.append(rail)
    mark = board.mark()
    try:
        for rail in building:                             # what pcbx drew before is drawn again (B-213: its margin too)
            for zone in [zone for zone in board.copper_zones
                         if _own_zone(zone, rail["net"], rail["layer"]) or _own_margin(zone, rail["net"], rail["layer"])]:
                board.remove(zone)
        result = _build(board, plan, rules, design, building, reserved_sites, context)
        result["kept"] = [{"net": rail["net"], "layer": rail["layer"], "why": rail["why"]} for rail in kept]
        for rail in kept:                                 # a plane that is not drawn over another net's zone: its rail has no
            row = left.get(rail["net"])                   # copper area on this board - every terminal is NAMED as not served
            if row is not None and not row["carried"] and rail["layer"] in copper_layers:      # (a carried rail IS served)
                for terminal in terminals(board, rail["net"], rail["layer"], rules):
                    result["uncovered"].append(_uncovered(rail, terminal, f"no plane is laid for its rail: {row['why']}", None))
        result["judge"] = judge(project, board, work, result, before=before) if project is not None and work is not None else \
            {"filled_by": None, "said": "not filled: give `project` and `work` and KiCad fills and judges the result"}
        _refused_margins_off(project, board, work, result)    # B-213: a margin KiCad names in an error is taken off again
        _name_the_bare(result)
    except BaseException:
        board.undo(mark)
        raise
    if not apply:
        board.undo(mark)
    result["seconds"] = round(time.perf_counter() - started, 2)
    return result


def _build(board, plan: dict, rules: dict, design, building: Sequence[dict], reserved_sites, context) -> dict:
    out = {"zones": [], "rails": [], "uncovered": [], "kept": [], "rips": 0, "rescued": 0}
    if not building:
        return out
    fields = _fields(board, design, rules, building, reserved_sites, context)
    grid, index = fields.grid, fields.layer_index
    edge = float(fields.edge_clearance)
    for layer in [name for name in board.copper_layers if any(rail["layer"] == name for rail in building)]:
        number = index[layer]
        here = [rail for rail in building if rail["layer"] == layer]
        priority = max([int(zone.priority or 0) for zone in board.copper_zones if layer in zone.layers] or [0])
        # a PLANE: the only rail of its layer takes the board's outline; KiCad's fill does the rest
        for rail in [rail for rail in here if rail["as"] == "plane"]:
            listed = terminals(board, rail["net"], layer, rules)
            outline = board.outline
            shape = outline.buffer(-edge) if outline is not None and not outline.is_empty else None
            if shape is None or shape.is_empty:
                for terminal in listed:
                    out["uncovered"].append(_uncovered(rail, terminal, "the board has no outline to take as a plane", None))
                continue
            if shape.geom_type != "Polygon":
                shape = max(shape.geoms, key=lambda part: part.area)
            priority += 1
            out["zones"].append(_zone(board, rail, shape, priority, context, grid.step))
            entry = (rules.get("nets") or {}).get(rail["net"]) or {}

            def plane_width(amps: float, net: str = rail["net"]) -> float:        # a neck of a plane: the current alone (D-025)
                return float(values.number("region.neck_width", context, net=net, layer=layer, amps=round(float(amps), 6)))
            out["rails"].append({"net": rail["net"], "layer": layer, "as": "plane", "amps": entry.get("amps"),
                                 "terminals": len(listed), "covered": len(listed), "groups": len({t["group"] for t in listed}),
                                 "branches": 0, "tree_mm": 0.0, "widest_mm": None, "neck_mm": None, "neck_needed_mm": None,
                                 "neck_at": None, "necks": [], "necked": [],
                                 **necks_module.figures_of(listed, plane_width, entry.get("amps"))})
        regions = [rail for rail in here if rail["as"] != "plane"]
        if not regions:
            continue
        made = [_planner_rail(board, fields, rules, rail, context) for rail in regions]
        laid = Plan(grid.step, [rail for rail, _listed in made],
                    neck_mm=float(values.number("region.neck_mm", context)), rips=int(values.number("region.rips", context)),
                    rips_per_terminal=int(values.number("region.rips_per_terminal", context)),
                    rip_cost=float(values.number("region.rip_cost", context)), neck_cost=float(values.number("region.neck_cost", context)),
                    margin_cells=int(values.number("region.margin_cells", context)), spine=float(values.number("region.spine", context))).run()
        out["rips"] += laid.rips
        out["rescued"] += laid.rescued
        shapes = []
        for place, (rail, (planned, listed)) in enumerate(zip(regions, made)):
            tree = laid.trees[place]
            least = _thinnest(rail["net"], layer, context) / 2.0
            shape = _shape_of(tree, grid, least)
            if not shape.is_empty and shape.geom_type != "Polygon":       # one piece: the one the root stands in
                root = Point(planned.terminals[tree.root].at)
                shape = min(shape.geoms, key=lambda part: part.distance(root))
            shapes.append(shape)
        order = sorted(range(len(regions)), key=lambda place: (-shapes[place].area, regions[place]["net"]))
        drawn: Dict[str, object] = {}                     # B-213: the lean outline of every rail that got its zone,
        priority_of: Dict[str, int] = {}                  # its priority, and the rails with a neck below what its current asks
        below: List[str] = []
        # (B-213: with the switch the regions are numbered TWO apart - the number below a region is its margin's alone;
        #  KiCad wants distinct priorities of zones that cross, and a margin may cross a zone the board brought)
        with_margins = bool(regions) and margins_on()
        stride = 2 if with_margins else 1
        for place in order:                               # the smaller zone gets the higher priority
            rail, (planned, listed), tree, shape = regions[place], made[place], laid.trees[place], shapes[place]
            necks = _necks(tree, grid)
            narrowest = min(necks, key=lambda neck: neck["width_mm"]) if necks else None
            chains = tree.chains()
            covered = sorted(tree.joined)
            if not shape.is_empty and len(covered) > 1:
                others = [shapes[other] for other in range(len(regions)) if other != place and not shapes[other].is_empty]
                priority += stride
                out["zones"].append(_zone(board, rail, shape, priority, context, grid.step, others))
                fields.add_extra(shape, 0.0, rail["net"], number, number)       # for the cuts below: this copper is there now
                drawn[rail["net"]], priority_of[rail["net"]] = shape, priority
                if any(neck["below"] for neck in necks):
                    below.append(rail["net"])
            out["rails"].append({
                "net": rail["net"], "layer": layer, "as": "region", "amps": planned.amps, "terminals": len(listed),
                "covered": len(covered) if len(covered) > 1 else 0, "groups": len({terminal["group"] for terminal in listed}),
                "branches": len(chains), "tree_mm": round(sum((len(chain["cells"]) - 1) for chain in chains) * grid.step, 2),
                "widest_mm": round(max((2.0 * chain["half_mm"] for chain in chains if not chain["neck"]), default=0.0), 4) or None,
                "neck_mm": narrowest["width_mm"] if narrowest else None,
                "neck_needed_mm": narrowest["needed_mm"] if narrowest else None,
                "neck_at": narrowest["at"] if narrowest else None, "necks": necks,
                "necked": sorted(listed[index]["name"] for number, index in laid.necked if number == place),
                **_figures(tree, planned, listed)})
        if below and with_margins:
            # B-213 (V2-REGION-MARGIN): a rail with a neck below what the current through it asks gets a MARGIN - a zone
            # of its own, of the same net and layer, over its lean region - grown into the room no rail needs
            # (`_margins`). The lean regions are what they were: `follow` goes on working on them
            rows = _margins(board, grid, layer, [rail["net"] for rail in regions],
                            {rail["net"]: made[place][0] for place, rail in enumerate(regions)}, drawn, below,
                            laid.gap + 2.0 * grid.step, priority_of, context)
            out["zones"] += rows
            for row in out["rails"]:
                if row["layer"] == layer and row["as"] == "region" and row["net"] in below:
                    mine = [zone for zone in rows if zone["net"] == row["net"]]
                    row["margin_mm2"] = round(sum(zone["grown_mm2"] for zone in mine), 3)
                    row["grow_limit_mm"] = mine[0]["limit_mm"] if mine else None
        for place, index_, why in laid.open:              # what is not joined, with the cut that stops it
            rail, (planned, listed), tree = regions[place], made[place], laid.trees[place]
            terminal = listed[index_]
            cut = None
            try:
                added = float(terminal["amps"] or 0.0)
                cut = throat(fields, board, rail["net"], number, planned.clearance, planned.half(added),
                             [planned.terminals[index_].cell], list(tree.order))
            except Exception as error:                    # the explanation must not cost the result
                why += f" (and its cut could not be measured: {type(error).__name__}: {str(error)[:80]})"
            out["uncovered"].append(_uncovered(rail, terminal, why, cut))
    out["uncovered"].sort(key=lambda entry: (entry["net"], entry["name"]))
    return out


def _uncovered(rail: dict, terminal: dict, why: str, cut: Optional[dict]) -> dict:
    return {"net": rail["net"], "layer": rail["layer"], "name": terminal["name"], "at": list(terminal["at"]),
            "amps": terminal["amps"], "reason": why, "cut": cut}


def _margins(board, grid, layer: str, nets: Sequence[str], planned: Dict[str, Rail], shapes: Dict[str, object],
             wanted: Sequence[str], gap: float, priorities: Dict[str, int], context) -> List[dict]:
    """B-213 (F2-3, switch V2-REGION-MARGIN) - THE MARGIN OF A REGION, A ZONE OF ITS OWN. The rails of `wanted` (those
    with a neck below what the current through it asks, B-203's figures) grow from their lean outline (`shapes`:
    {net: polygon}, as the zones stand) into the room no rail needs (pcbx.power.grow): each by half of what its whole
    current asks for and `region.grow_margin_mm`, at least `region.grow_min_mm`; the rail with the larger current
    picks first; every rail of `nets`, grown or not, is kept clear of by `gap`. What a rail gained is laid as a zone
    `pcbx region <net> margin` of the same net and layer whose outline is the WHOLE grown body - the lean region lies
    in it, KiCad fills the two as one piece of copper (scratch\\b213\\two_zones_scene.py is the proof) - and the lean
    region is not touched: `follow` keeps working on it, takes the margins off first and calls this again last.
    `planned`: {net: the planner's rail} for its room, its current and what that asks; `priorities`: {net: the
    priority of its region's zone}. -> the rows of the margin zones, as `_zone` makes them, with "margin": True,
    "grown_mm2" (what the margin adds to the lean outline) and "limit_mm"."""
    least = float(values.number("region.grow_min_mm", context))
    margin = float(values.number("region.grow_margin_mm", context))
    nets = list(nets)
    limits, masks, keeps, rooms = [], [], [], []
    for net in nets:
        shape, rail = shapes.get(net), planned[net]
        there = shape is not None and not shape.is_empty
        limits.append(max(least, rail.asked(rail.amps or 0.0) / 2.0 + margin) if there and net in wanted else 0.0)
        masks.append(rasterise(shape, grid) if there else np.zeros(grid.shape, dtype=bool))
        keeps.append(_thinnest(net, layer, context) / 2.0)
        rooms.append(rail.room)
    if not any(limit > 0.0 for limit in limits):
        return []
    turns = sorted(range(len(nets)), key=lambda place: (-(planned[nets[place]].amps or 0.0), nets[place]))
    bodies = grow_module.grown(grid.step, masks, rooms, gap, limits, keeps, turns)
    rows: List[dict] = []
    for place, net in enumerate(nets):
        if limits[place] <= 0.0 or not (bodies[place] & ~masks[place]).any():
            continue
        lean = shapes[net]
        # the squares of the cells, drawn back to the cells' centres and smoothed by half a cell: the outline lies within
        # half a cell of where the raster said copper may lie (KiCad's fill takes its clearances from it anyway)
        body = grow_module.polygon_of(bodies[place], grid).buffer(-grid.step / 2.0, join_style="mitre").simplify(grid.step * 0.5)
        parts = [part for part in getattr(body, "geoms", [body])
                 if part.geom_type == "Polygon" and not part.is_empty and part.is_valid and part.intersects(lean)]
        others = [shapes[other] for other in nets if other != net and shapes.get(other) is not None and not shapes[other].is_empty]
        for part in sorted(parts, key=lambda part: (-part.area, part.bounds)):       # (one body: a second part is a rarity)
            gained = float(part.difference(lean).area)
            if gained <= 0.0:
                continue
            row = _zone(board, {"net": net, "layer": layer}, part, priorities.get(net, 0) + MARGIN_PRIORITY, context, grid.step,
                        others, name=MARGIN_NAME)
            row.update(margin=True, grown_mm2=round(gained, 3), limit_mm=round(limits[place], 3))
            rows.append(row)
    return rows


def _zone(board, rail: dict, shape, priority: int, context, step: float, others: Sequence[object] = (),
          name: str = ZONE_NAME) -> dict:
    """Lay the zone of a rail: the outer line of its copper. A hole of that copper is kept as a cut-out only where
    copper of another rail of the plan lies in it (KiCad reads every further polygon of a zone as a cut-out)."""
    from .. import sexpr
    net, layer = rail["net"], rail["layer"]
    clearance = float(values.number("zone.clearance", context, net=net))
    thickness = float(values.number("zone.min_thickness", context, net=net, layer=layer))
    points = _ring(shape, step / 5.0)
    zone = board.add_zone(net, [layer], points, name=name.format(net=net), priority=priority, clearance=clearance,
                          min_thickness=thickness, connect_pads="yes")
    holes = 0
    for interior in shape.interiors:
        hole = Polygon(interior)
        if any(hole.intersects(other) for other in others):
            ring = [(round(x, 4), round(y, 4)) for x, y in list(hole.exterior.coords)[:-1]]
            zone.node.append(sexpr.build(["polygon", ["pts"] + [["xy", x, y] for x, y in ring]], indent=2))
            zone.outline_pts.append(ring)                 # the model reads what the file says: the cut-out is part of the outline
            zone._outline = None
            holes += 1
    return {"net": net, "layer": layer, "priority": priority, "outline": [list(point) for point in points],
            "area_mm2": round(float(Polygon(points).area), 3), "clearance_mm": clearance, "min_thickness_mm": thickness,
            "holes": holes, "uuid": zone.uuid}


# --------------------------------------------------------------------------------------------- KiCad's fill, measured
def _margins_named(report: dict, judged) -> Dict[str, Dict[str, int]]:
    """B-213: KiCad's ERRORS that name a MARGIN zone among their items -> {net: {type: how many}}; {} where the board has
    no margin or no error names one. An item is the zone by its uuid, or by its name in the item's text (`Zone 'pcbx
    region <net> margin' [<net>] on ...`). Excluded findings and warnings do not count, as in `kicad.drc_summary`."""
    margins = [zone for zone in judged.copper_zones
               if zone.net and not zone.is_rule_area and (zone.name or "") == MARGIN_NAME.format(net=zone.net)]
    if not margins:
        return {}
    by_id = {str(zone.uuid): zone.net for zone in margins if zone.uuid}
    by_name = {f"'{zone.name}'": zone.net for zone in margins}
    named: Dict[str, Dict[str, int]] = {}
    for violation in report.get("violations", []):
        if violation.get("excluded") or violation.get("severity") != "error":
            continue
        nets = set()
        for item in violation.get("items") or []:
            net = by_id.get(str(item.get("uuid") or ""))
            if net is None:
                said = str(item.get("description") or "")
                net = next((owner for quoted, owner in by_name.items() if quoted in said), None)
            if net is not None:
                nets.add(net)
        kind = violation.get("type", "?")
        for net in sorted(nets):
            named.setdefault(net, {})[kind] = named.get(net, {}).get(kind, 0) + 1
    return {net: dict(sorted(counts.items())) for net, counts in sorted(named.items())}


def judge(project, board, work, result: dict, before: bool = False, also: Sequence[dict] = ()) -> dict:
    """Fill the board with KiCad (hidden) and measure the rails of `result` on that fill: per rail the pieces of its
    zone, the terminals that stand in the fill, KiCad's unconnected items on the net; KiCad's DRC of the whole board.
    `also`: rails ({"net", "layer"}) that `result` did not build and that are measured all the same (`follow`: the
    regions that stand as they were).
    The board is saved under `work` with the project's own stem, beside a copy of the project's rule files: KiCad
    reads <stem>.kicad_pro and <stem>.kicad_dru beside the board it judges. `before`: the project's own board is
    filled and judged the same way (under `work`/before) - `errors_before`, `unconnected_before` and `errors_new`,
    the errors by type that the result has more of than the project's board."""
    import json
    from .. import kicad
    from ..board import Board
    work = Path(work)
    candidate = work / "candidate" / f"{project.name}.kicad_pcb"
    folder = work / "judge"
    candidate.parent.mkdir(parents=True, exist_ok=True)
    folder.mkdir(parents=True, exist_ok=True)
    board.save(candidate)
    # KiCad FILLS under the rules of the project beside the board it loads, and judges under those beside the board
    # it checks: without the first copy the fill is made with KiCad's default clearance (0.2 mm) and every region
    # comes out 0.1 mm thinner on each side than it was planned (measured on h743_fc, 2026-12-07)
    kicad.copy_project_context(project.dir, candidate.parent, project.name, project.name, with_schematic=False)
    kicad.copy_project_context(project.dir, folder, project.name, project.name)
    filled = folder / f"{project.name}.kicad_pcb"
    kicad.refill_zones(candidate, filled)
    report = kicad.drc(filled, parity=False)
    summary = kicad.drc_summary(report)
    judged = Board.load(filled)
    rails = {}
    open_on: Dict[str, int] = {}
    texts = [json.dumps(item) for item in report.get("unconnected_items", [])]
    built = {rail["net"] for rail in result["rails"]}
    for rail in list(result["rails"]) + [rail for rail in also if rail["net"] not in built]:
        net, layer = rail["net"], rail["layer"]
        open_on[net] = sum(1 for text in texts if f"[{net}]" in text)
        zone, fill, pieces, area = _fill_of(judged, net, layer)       # (B-213: the region's fill and its margin's, one copper)
        listed = terminals(judged, net, layer, {})
        if zone is None:
            rails[net] = {"layer": layer, "pieces": 0, "terminals": len(listed), "in_fill": 0, "filled_mm2": 0.0,
                          "outside": [{"name": terminal["name"], "at": terminal["at"]} for terminal in listed]}
            continue
        outside = [{"name": terminal["name"], "at": terminal["at"]} for terminal in listed
                   if fill.is_empty or fill.distance(Point(terminal["at"])) > terminal["radius_mm"] + 1e-3]
        rails[net] = {"layer": layer, "pieces": pieces, "terminals": len(listed), "in_fill": len(listed) - len(outside),
                      "filled_mm2": round(area, 3), "outside": outside}
    out = {"filled_by": "kicad", "board": str(filled), "errors": summary["errors"], "errors_by_type": summary["errors_by_type"],
           "warnings_by_type": summary["warnings_by_type"], "unconnected": summary["unconnected"],
           "unconnected_on_rails": open_on, "rails": rails,
           "necks": necks_module.measure(judged, [rail for rail in result["rails"] if "source" in rail])}
    named = _margins_named(report, judged)                # B-213: the key only where an error of KiCad names a margin zone
    if named:
        out["margin_errors"] = named
    if before:
        first = work / "before"
        first.mkdir(parents=True, exist_ok=True)
        kicad.copy_project_context(project.dir, first, project.name, project.name)
        kicad.refill_zones(project.pcb_path, first / f"{project.name}.kicad_pcb")
        was = kicad.drc_summary(kicad.drc(first / f"{project.name}.kicad_pcb", parity=False))
        out["errors_before"] = was["errors_by_type"]
        out["unconnected_before"] = was["unconnected"]
        out["errors_new"], rest = of_copper({name: count - int(was["errors_by_type"].get(name, 0))
                                             for name, count in sorted(summary["errors_by_type"].items())
                                             if count > int(was["errors_by_type"].get(name, 0))})
        if rest:                                          # (NOT_OF_COPPER: a count of the board's outline that rose by itself)
            out["errors_not_theirs"] = rest
    return out


def _refused_margins_off(project, board, work, result: dict) -> None:
    """B-213 - A MARGIN THAT COSTS AN ERROR OF KiCad's IS TAKEN OFF AGAIN (CHECKER-2, 2026-12-10: thunderscope without its
    own rail zones - the margin of +VUSB was filled with six connections of 0.057 to 0.0995 mm where the board asks for
    0.127, KiCad's `connection_width` 0 -> 6; `follow` had this rule, `build` had not). A margin is spare copper: where
    KiCad's DRC of the judged board names a margin zone in an error (`judge`: `margin_errors`), every margin of that
    rail is taken off the board and KiCad fills and judges the board again; after MARGIN_ROUNDS such rounds every margin
    still standing goes too. The lean regions are not touched, and a margin no error names stands.
    Only where one was taken off: `result["margins"]` = {"taken_off": [nets], "refused": {net: {type: how many}},
    "with_them": {errors_by_type, unconnected}, "rounds", "said"}; the rows of those zones leave `zones`, the rail's row
    says `margin_mm2: 0.0` and `margin_refused`, and `judge` is KiCad's reading of the board as it stands now."""
    first = result.get("judge") or {}
    judged = first
    refused: Dict[str, Dict[str, int]] = {}
    rounds = 0
    while judged.get("margin_errors"):
        named = judged["margin_errors"]
        standing = [row for row in result["zones"] if row.get("margin")]
        nets = set(named) if rounds < MARGIN_ROUNDS else {row["net"] for row in standing}
        gone = {row["uuid"] for row in standing if row["net"] in nets}
        if not gone:                                      # a margin this build did not lay: not this build's to take off
            break
        for zone in [zone for zone in board.copper_zones if zone.uuid in gone]:
            board.remove(zone)
        result["zones"] = [row for row in result["zones"] if not (row.get("margin") and row["uuid"] in gone)]
        for net in sorted({row["net"] for row in standing if row["net"] in nets}):
            refused[net] = dict(named.get(net) or {})
        for row in result["rails"]:
            if row["net"] in refused and "margin_mm2" in row:
                row["margin_mm2"], row["margin_refused"] = 0.0, dict(refused[row["net"]])
        judged = judge(project, board, work, result, before=False)
        if "errors_before" in first:                      # the project's own board was judged once: its counts stand
            judged["errors_before"], judged["unconnected_before"] = first["errors_before"], first.get("unconnected_before")
            judged["errors_new"], rest = of_copper({name: count - int(first["errors_before"].get(name, 0))
                                                    for name, count in sorted(judged["errors_by_type"].items())
                                                    if count > int(first["errors_before"].get(name, 0))})
            if rest:
                judged["errors_not_theirs"] = rest
        rounds += 1
    if not refused:
        return
    result["judge"] = judged
    said = [f"the margin of {net} is not laid: with it KiCad's DRC finds "
            + ", ".join(f"{name} ({count})" for name, count in sorted(counts.items())) if counts
            else f"the margin of {net} is not laid: it went with the rest after {MARGIN_ROUNDS} rounds"
            for net, counts in sorted(refused.items())]
    result["margins"] = {"taken_off": sorted(refused), "refused": refused,
                         "with_them": {"errors_by_type": first.get("errors_by_type"), "unconnected": first.get("unconnected")},
                         "rounds": rounds, "said": "; ".join(said)}


def _name_the_bare(result: dict) -> None:
    """Every terminal KiCad's fill leaves bare is in `uncovered` (the CHECKER's scenes check that the list names each
    one, K-004): those the plan could not join are there with their cut; one that the plan joined and the fill does
    not reach is added, said as that."""
    judged = result.get("judge") or {}
    known = {(entry["net"], entry["name"]) for entry in result["uncovered"]}
    for net in sorted(judged.get("rails") or {}):
        measured = judged["rails"][net]
        for terminal in measured.get("outside") or []:
            if (net, terminal["name"]) not in known:
                # a rail whose tree is its root alone gets no zone: its root is bare because nothing else was joined
                reason = ("its rail has no region on this layer: no second terminal of it could be joined" if not measured.get("pieces")
                          else "the plan joined it, KiCad's fill of the region does not reach it")
                result["uncovered"].append({"net": net, "layer": measured["layer"], "name": terminal["name"], "at": list(terminal["at"]),
                                            "amps": None, "reason": reason, "cut": None})
    result["uncovered"].sort(key=lambda entry: (entry["net"], entry["name"]))


# --------------------------------------------------------------------------------------------- follow
def _outside(zone, layer: str, listed: Sequence[dict]) -> List[dict]:
    """The terminals of a rail that do not stand in its zone: outside its outline - and, where the board carries
    KiCad's fill of the zone, those that fill does not reach (the measure of `judge`: a via inside the outline in a
    pocket no copper comes to stands in no region)."""
    outline = zone.outline
    fill = zone.fill(layer) if zone.is_filled else None
    out = []
    for terminal in listed:
        spot = Point(terminal["at"])
        if outline is None or outline.is_empty or outline.distance(spot) > 1e-6:
            out.append(terminal)
        elif fill is not None and (fill.is_empty or fill.distance(spot) > float(terminal["radius_mm"]) + 1e-3):
            out.append(terminal)
    return out


def _held(board, rails: Sequence[dict], rules: dict) -> Tuple[Dict[str, List[dict]], Dict[str, List[dict]]]:
    """Per rail of `rails`, on `board`: (the terminals that stand in its own region, those that stand in none)."""
    held: Dict[str, List[dict]] = {}
    bare: Dict[str, List[dict]] = {}
    for rail in rails:
        net, layer = rail["net"], rail["layer"]
        zone = next((zone for zone in board.copper_zones if _own_zone(zone, net, layer)), None)
        listed = terminals(board, net, layer, rules)
        outside = list(listed) if zone is None else _outside(zone, layer, listed)
        names = {terminal["name"] for terminal in outside}
        held[net] = [terminal for terminal in listed if terminal["name"] not in names]
        bare[net] = outside
    return held, bare


def _as_it_came(project, board, work) -> Tuple[object, dict]:
    """The board as it came to `follow`, filled by KiCad (hidden) under the project's own rules, and KiCad's DRC of it:
    what 'stood under its rail's region before' is measured on, and what the errors after are held against.
    -> (the filled board, loaded; kicad.drc_summary of it)."""
    from .. import kicad
    from ..board import Board
    given = Path(work) / "came" / f"{project.name}.kicad_pcb"
    filled = Path(work) / "came" / "filled" / f"{project.name}.kicad_pcb"
    filled.parent.mkdir(parents=True, exist_ok=True)
    board.save(given)
    kicad.copy_project_context(project.dir, given.parent, project.name, project.name, with_schematic=False)
    kicad.copy_project_context(project.dir, filled.parent, project.name, project.name)
    kicad.refill_zones(given, filled)
    return Board.load(filled), kicad.drc_summary(kicad.drc(filled, parity=False))


def _given_up(result: dict, held: Dict[str, List[dict]], built: Sequence[str]) -> Dict[str, List[str]]:
    """{rail: the terminals it HELD before that its region no longer reaches} for the rails of `built` - by the plan
    (what `build` could not join, a rail left without a region) and, where KiCad judged the result, by its fill. A
    rail that is NOT of `built` and has lost one (a region drawn again beside it took its copper) is under "*"."""
    lost: Dict[str, List[str]] = {}
    open_names: Dict[str, set] = {}
    for entry in result.get("uncovered") or []:
        open_names.setdefault(entry["net"], set()).add(entry["name"])
    for rail in result.get("rails") or []:
        if rail.get("as") == "region" and not rail.get("covered"):       # its tree is its root alone: no region at all
            open_names.setdefault(rail["net"], set()).update(terminal["name"] for terminal in held.get(rail["net"], ()))
    for net, measured in ((result.get("judge") or {}).get("rails") or {}).items():
        open_names.setdefault(net, set()).update(terminal["name"] for terminal in measured.get("outside") or [])
    for net, names in sorted(open_names.items()):
        gone = sorted(terminal["name"] for terminal in held.get(net, ()) if terminal["name"] in names)
        if gone:
            lost.setdefault(net if net in built else "*", []).extend(gone if net in built else [f"{net} {name}" for name in gone])
    return lost


def _one_piece(shape):
    return list(shape.geoms) if shape.geom_type in ("MultiPolygon", "GeometryCollection") else [shape]


def _joined_at(shape, spots: Sequence[Tuple[Point, float]], widths: Sequence[float]) -> List[List[int]]:
    """Per width of `widths`: for every spot (point, radius) the number of the piece of `shape` it hangs on when the
    shape is shrunk by half that width (KiCad's fill keeps no copper thinner than a width; a current needs one) -
    -1 where it hangs on none."""
    out = []
    for width in widths:
        core = shape.buffer(-float(width) / 2.0)
        pieces = [piece.buffer(float(width) / 2.0) for piece in _one_piece(core) if piece.geom_type == "Polygon" and not piece.is_empty]
        row = []
        for spot, radius in spots:
            near = [(piece.distance(spot), number) for number, piece in enumerate(pieces)]
            near = [(distance, number) for distance, number in near if distance <= float(radius) + 1e-6]
            row.append(min(near)[1] if near else -1)
        out.append(row)
    return out


def _spares(before, after, spots: Sequence[Tuple[Point, float]], widths: Sequence[float]) -> bool:
    """Has the region lost nothing its terminals need: at EVERY width of `widths`, two spots that hang together in
    `before` hang together in `after` (and a spot that hung on copper still does)? Then no neck between any two of
    its terminals is narrower than it was."""
    was, now = _joined_at(before, spots, widths), _joined_at(after, spots, widths)
    for old, new in zip(was, now):
        seen: Dict[int, int] = {}
        for first, second in zip(old, new):
            if first < 0:
                continue
            if second < 0 or seen.setdefault(first, second) != second:
                return False
    return True


def _widths_of(thin: float, need: float) -> List[float]:
    """The widths a region is asked at (`_spares`): from the least the fill keeps up to what its whole current asks."""
    steps = (1.0, 1.25, 1.5, 2.0, 2.5, 3.0, 4.0, 5.0, 6.0, 8.0, 10.0, 12.0, 16.0, 20.0, 24.0, 30.0)
    top = max(float(thin), float(need))
    return sorted({round(float(thin) * step, 4) for step in steps if float(thin) * step < top - 1e-9} | {round(top, 4)})


def _relay(board, zone, shape, others: Sequence[object], layer: str) -> dict:
    """The zone of a rail laid again with the outline `shape`, everything else as it was (name, priority, clearance,
    least thickness, solid connections): the points of the shape as they are - nothing of what stood is redrawn or
    simplified. A hole is kept as a cut-out where copper of another rail lies in it (as `_zone`)."""
    from .. import sexpr
    points = [(round(x, 4), round(y, 4)) for x, y in list(shape.exterior.coords)[:-1]]
    laid = board.add_zone(zone.net, [layer], points, name=zone.name, priority=int(zone.priority or 0),
                          clearance=float(zone.clearance), min_thickness=float(zone.min_thickness), connect_pads="yes")
    holes = 0
    for interior in shape.interiors:
        hole = Polygon(interior)
        if any(hole.intersects(other) for other in others):
            ring = [(round(x, 4), round(y, 4)) for x, y in list(hole.exterior.coords)[:-1]]
            laid.node.append(sexpr.build(["polygon", ["pts"] + [["xy", x, y] for x, y in ring]], indent=2))
            laid.outline_pts.append(ring)
            laid._outline = None
            holes += 1
    board.remove(zone)
    return {"net": zone.net, "layer": layer, "priority": int(zone.priority or 0), "outline": [list(point) for point in points],
            "area_mm2": round(float(Polygon(points).area), 3), "clearance_mm": float(zone.clearance),
            "min_thickness_mm": float(zone.min_thickness), "holes": holes, "uuid": laid.uuid}


class _Extension:
    """KEEP AND EXTEND (task B-204): the regions of a layer stay as they are; a terminal that stands outside its
    rail's region gets a corridor to it - as wide as its current asks (where that does not pass: as wide as the fill
    keeps, a neck that is said), through the free room of the layer. Where the only way crosses another rail's region,
    that region is cut back by the clearance IF it has the copper to spare: the terminals that stay on it hang
    together at every width up to what its whole current asks as they did before (`_spares`: no neck of it gets
    narrower than its current needs), and a terminal of it that the cut takes off is joined to it again by a way of
    its own, at the full width its current asks (one such step deep). Else the way goes round that region - or the
    terminal stays bare. Nothing that stood is drawn again."""

    DEPTH = 1                         # a region that gives way may be re-joined; the region it crosses for that may only spare

    def __init__(self, board, rules: dict, design, rails: Sequence[dict], held: Dict[str, List[dict]], context):
        self.board, self.rules, self.context = board, rules, context
        self.layer = rails[0]["layer"]
        self.rails = {rail["net"]: rail for rail in rails}
        self.fields = _fields(board, design, rules, list(rails), None, context)     # no region of these rails is an obstacle
        self.grid, self.number = self.fields.grid, self.fields.layer_index[self.layer]
        self.zones = {net: next(zone for zone in board.copper_zones if _own_zone(zone, net, self.layer)) for net in self.rails}
        self.shapes = {net: zone.outline for net, zone in self.zones.items()}
        self.planned = {net: _planner_rail(board, self.fields, rules, rail, context)[0] for net, rail in self.rails.items()}
        self.spots = {net: [dict(terminal, point=Point(terminal["at"])) for terminal in held.get(net, ())] for net in self.rails}
        self.cross_cost = max(1.0, float(values.number("region.rip_cost", context)))
        self.changed: List[str] = []

    def state(self) -> tuple:
        return dict(self.shapes), {net: list(listed) for net, listed in self.spots.items()}, list(self.changed)

    def back_to(self, state: tuple) -> None:
        self.shapes, self.spots, self.changed = dict(state[0]), {net: list(listed) for net, listed in state[1].items()}, list(state[2])

    def gap(self, first: str, second: str) -> float:
        """What lies between the copper of two regions: the larger of their clearances, and a cell for the raster."""
        return max(float(self.zones[first].clearance), float(self.zones[second].clearance)) + self.grid.step

    def need(self, net: str) -> float:
        """The width (mm) the rail's whole current asks: no neck of it has to be wider."""
        planned = self.planned[net]
        return 2.0 * planned.half(planned.amps if planned.amps is not None else 0.0)

    def reach(self, net: str, terminal: dict, depth: int = 0) -> dict:
        """Join one terminal to its rail's region. -> {"ok", "why", "width_mm", "needed_mm", "length_mm", "through":
        [rails that gave room], "rejoined": [...]}; the shapes are changed only where ok."""
        planned = self.planned[net]
        land = Point(terminal["at"]).buffer(float(terminal["radius_mm"]), 8)
        if self.shapes[net].contains(land):                  # no corridor can help: the outline holds it already
            return {"ok": False, "why": "it lies inside the outline of its rail's region, where KiCad's fill does not reach it "
                                         "(copper of other nets stands round it)"}
        full = planned.half(float(terminal["amps"] or 0.0))
        halves = [full] + ([planned.thin / 2.0] if depth == 0 and planned.thin / 2.0 < full - 1e-9 else [])
        found = {"ok": False, "why": "no width to try"}
        for half in halves:
            found = self._way(net, terminal, half, depth)
            if found["ok"]:
                found["needed_mm"] = round(2.0 * full, 4)
                return found
        return found

    def _way(self, net: str, terminal: dict, half: float, depth: int) -> dict:
        from ..route.search import find_path
        planned, grid = self.planned[net], self.grid
        spot = Point(terminal["at"])
        radius = float(terminal["radius_mm"])
        ix, iy = grid.cell(*terminal["at"])
        if not grid.inside(ix, iy):
            return {"ok": False, "why": "it lies outside the board"}
        room = planned.room >= np.float32(half - 1e-6)
        barred = np.zeros(room.shape, dtype=bool)             # regions that cannot spare what the way would take
        refused: List[str] = []
        others = [other for other in self.shapes if other != net and not self.shapes[other].is_empty]
        for _attempt in range(len(others) + 1):
            own = self.shapes[net]
            inner = own.buffer(-half)
            goal = rasterise(inner if not inner.is_empty else own, grid)
            if not goal.any():
                return {"ok": False, "why": "its rail's region is too thin to be met"}
            beside = np.zeros(room.shape, dtype=bool)
            for other in others:
                beside |= rasterise(self.shapes[other].buffer(self.gap(net, other) + half), grid)
            free = np.stack([(room & ~beside & ~barred) | goal, (room & ~barred) | goal]).astype(np.uint8)
            targets = [(layer, int(y), int(x)) for layer in (0, 1) for y, x in zip(*np.nonzero(goal))]
            path = find_path(free, np.ones(room.shape, dtype=np.uint8), [(0, iy, ix), (1, iy, ix)], targets,
                             layer_cost=[1.0, self.cross_cost], via_cost=0.0, turn_cost=0.3)
            if path is None:
                why = f"no way to its rail's region at {2.0 * half:g} mm through the free room of the layer"
                if refused:
                    why += " (" + ", ".join(sorted(set(refused))) + " cannot spare the copper a way through it would take)"
                return {"ok": False, "why": why}
            cells: List[Tuple[int, int]] = []
            for _layer, y, x in path.tolist():
                if not cells or cells[-1] != (y, x):
                    cells.append((y, x))
            points = [grid.xy(x, y) for y, x in cells]
            parts = [spot.buffer(max(radius, half), 8)]
            if math.hypot(points[0][0] - spot.x, points[0][1] - spot.y) > 1e-9:
                parts.append(LineString([points[0], (spot.x, spot.y)]).buffer(half, 8))
            if len(points) > 1:
                parts.append(LineString(points).buffer(half, 8))
            corridor = unary_union(parts)
            grown = own.union(corridor)
            if grown.geom_type != "Polygon":                  # the way did not close onto the region: nothing is kept
                return {"ok": False, "why": "the way found does not close onto its rail's region"}
            before = self.state()
            self.shapes[net] = grown
            self.spots[net] = self.spots[net] + [dict(terminal, point=spot)]
            if net not in self.changed:
                self.changed.append(net)
            gave, rejoined, unable = [], [], None
            for other in others:
                keep_off = self.gap(net, other) - grid.step / 2.0
                was = self.shapes[other]
                if was.distance(corridor) >= keep_off:
                    continue
                left = was.difference(corridor.buffer(keep_off, 8))
                pieces = [piece for piece in _one_piece(left) if piece.geom_type == "Polygon" and not piece.is_empty]
                spots = self.spots[other]
                on = [next((number for number, piece in enumerate(pieces)
                            if piece.distance(entry["point"]) <= float(entry["radius_mm"]) + 1e-6), -1) for entry in spots]
                counts = {number: on.count(number) for number in set(on) if number >= 0}
                if not pieces or (spots and not counts):     # nothing of it is left, or none of its terminals has copper
                    unable = other
                    break
                main = max(range(len(pieces)), key=lambda number: (counts.get(number, 0), pieces[number].area))
                stay = [entry for entry, number in zip(spots, on) if number == main]
                cut_off = [entry for entry, number in zip(spots, on) if number != main]
                thin = float(self.zones[other].min_thickness)
                marks = [(entry["point"], float(entry["radius_mm"])) for entry in stay]
                if not _spares(was, pieces[main], marks, _widths_of(thin, self.need(other))) or (cut_off and depth >= self.DEPTH):
                    unable = other
                    break
                self.shapes[other] = pieces[main]
                self.spots[other] = list(stay)
                if other not in self.changed:
                    self.changed.append(other)
                gave.append(other)
                cut_off.sort(key=lambda entry: (pieces[main].distance(entry["point"]), entry["name"]))
                for entry in cut_off:                         # what the cut took off is joined again, at its full width
                    terminal_again = {key: value for key, value in entry.items() if key != "point"}
                    again = self._rejoin(other, terminal_again, depth + 1)
                    if not again["ok"]:
                        unable = other
                        break
                    rejoined.append({"net": other, "name": entry["name"], "width_mm": again["width_mm"],
                                     "length_mm": again["length_mm"], "through": again["through"]})
                if unable is not None:
                    break
            if unable is not None:                            # that region cannot give way here: round it, or nowhere
                self.back_to(before)
                refused.append(unable)
                barred |= rasterise(self.shapes[unable].buffer(self.gap(net, unable) + half), grid)
                continue
            return {"ok": True, "why": "", "width_mm": round(2.0 * half, 4), "length_mm": round((len(cells) - 1) * grid.step, 3),
                    "through": gave, "rejoined": rejoined}
        return {"ok": False, "why": f"no way to its rail's region at {2.0 * half:g} mm: " + ", ".join(sorted(set(refused)))
                + " cannot spare the copper a way through it would take"}

    def _rejoin(self, net: str, terminal: dict, depth: int) -> dict:
        """A terminal a cut took off its region, joined to it again at the FULL width its current asks."""
        planned = self.planned[net]
        return self._way(net, terminal, planned.half(float(terminal["amps"] or 0.0)), depth)

    def lay(self) -> List[dict]:
        """The zones of the rails whose shape changed, laid again (the others are not touched). -> their rows."""
        rows = []
        for net in self.changed:
            others = [shape for other, shape in self.shapes.items() if other != net and not shape.is_empty]
            rows.append(_relay(self.board, self.zones[net], self.shapes[net], others, self.layer))
            self.zones[net] = next(zone for zone in self.board.copper_zones if _own_zone(zone, net, self.layer))
        self.changed = []
        return rows

    def stand(self) -> None:
        """After the board was taken back: the zones as they stand on it again."""
        self.zones = {net: next(zone for zone in self.board.copper_zones if _own_zone(zone, net, self.layer)) for net in self.rails}


def follow(board, plan: dict, rules: dict, design, moved: Optional[Sequence[dict]] = None, apply: bool = True, project=None,
           work=None, context=None, before: bool = False) -> dict:
    """After vias moved, came or went: the regions follow - AND GIVE UP NO COPPER (`_follow_lean`: the rule, the way and
    the result).
    B-213 (V2-REGION-MARGIN; asked only where a rail of the plan HAS a margin zone on the board): THE MARGINS ARE TAKEN
    OFF FIRST AND GROWN AGAIN LAST. A margin is spare by definition - copper beyond what the plan drew - so the
    regions follow as LEAN regions, exactly as without the switch (their promise - nothing that stood is given up - is
    asked of them alone, at their own tolerance: they lie on the grid), and what `_margins` then grows from the regions
    as they stand is laid over them again for the rails that had one. With `project` and `work` KiCad judges the board
    WITH its new margins; a margin after which KiCad's DRC has an error the lean result did not have, or a terminal
    is bare that the lean result covered, is taken off again - the lean result stands, and `margins.said` says why.
    Where nothing was to do the board is byte for byte as it came - its margins too.
    -> `_follow_lean`'s result, and `margins`: {"taken_off": [nets], "again": [nets], "said"}; the rows of the new margin
    zones are in `zones` ("margin": True)."""
    if not improve.on(SWITCH):
        raise SwitchOff(f"pcbx.power.regions is behind the switch {SWITCH}: it is off (PCBX_TRY={SWITCH} turns it on for a run)")
    rails = [rail for rail in rails_of(plan) if rail["layer"] in board.copper_layers and rail["as"] != "plane"]
    had = [rail for rail in rails if any(_own_margin(zone, rail["net"], rail["layer"]) for zone in board.copper_zones)] \
        if margins_on() else []
    if not had:
        return _follow_lean(board, plan, rules, design, moved, apply, project, work, context, before)
    rules = rules or {"nets": {}}
    if context is None:
        context = params.Context(project=project, board=board, rules=rules, layer_plan=plan)
    mark = board.mark()
    try:
        for rail in had:
            for zone in [zone for zone in board.copper_zones if _own_margin(zone, rail["net"], rail["layer"])]:
                board.remove(zone)
        result = _follow_lean(board, plan, rules, design, moved, True, project, work, context, before)
        if result.get("followed") == "nothing to do":
            board.undo(mark)                                  # as it came: its margins stand where they stood
            return result
        result["margins"] = {"taken_off": sorted(rail["net"] for rail in had), "again": [], "said": ""}
        lean_mark = board.mark()
        rows: List[dict] = []
        for layer in sorted({rail["layer"] for rail in had}):
            here = [rail for rail in rails if rail["layer"] == layer
                    and any(_own_zone(zone, rail["net"], layer) for zone in board.copper_zones)]
            wanted = [rail["net"] for rail in had if rail["layer"] == layer and rail["net"] in {entry["net"] for entry in here}]
            if not wanted:
                continue
            fields = _fields(board, design, rules, here, None, context)        # no region of these rails is an obstacle
            planned = {rail["net"]: _planner_rail(board, fields, rules, rail, context)[0] for rail in here}
            zones = {rail["net"]: next(zone for zone in board.copper_zones if _own_zone(zone, rail["net"], layer)) for rail in here}
            gap = (max(float(rail.clearance) for rail in planned.values())
                   + (int(values.number("region.margin_cells", context)) + 2) * fields.grid.step)
            rows += _margins(board, fields.grid, layer, [rail["net"] for rail in here], planned,
                             {net: zone.outline for net, zone in zones.items()}, wanted, gap,
                             {net: int(zone.priority) for net, zone in zones.items()}, context)
        if rows and project is not None and work is not None:
            lean = result.get("judge") or {}
            also = [{"net": net, "layer": row["layer"]} for net, row in (lean.get("rails") or {}).items()]
            again = judge(project, board, work, result, before=False, also=also)
            if "errors_before" in lean:
                again["errors_before"], again["unconnected_before"] = lean["errors_before"], lean.get("unconnected_before")
                again["errors_new"], rest = of_copper({name: count - int(lean["errors_before"].get(name, 0))
                                                       for name, count in sorted(again["errors_by_type"].items())
                                                       if count > int(lean["errors_before"].get(name, 0))})
                if rest:
                    again["errors_not_theirs"] = rest
            more = {name: count for name, count in (again.get("errors_new") or {}).items()
                    if count > int((lean.get("errors_new") or {}).get(name, 0))}
            bare = sorted(f"{net}: {terminal['name']}" for net, measured in (again.get("rails") or {}).items()
                          for terminal in measured.get("outside") or []
                          if terminal["name"] not in {entry["name"] for entry in ((lean.get("rails") or {}).get(net) or {}).get("outside") or []})
            if more or bare:
                board.undo(lean_mark)                         # the lean result stands: KiCad judged it, and it cost nothing
                result["margins"]["said"] = ("the margins are not laid again: with them " + (
                    "KiCad's DRC finds " + ", ".join(f"{name} ({count})" for name, count in sorted(more.items())) if more
                    else f"KiCad's fill leaves bare {', '.join(bare[:3])}"))
                rows = []
            else:
                result["judge_lean"], result["judge"] = lean, again
        result["zones"] = list(result.get("zones") or []) + rows
        result["margins"]["again"] = sorted({row["net"] for row in rows})
    except BaseException:
        board.undo(mark)
        raise
    if not apply:
        board.undo(mark)
    return result


def _follow_lean(board, plan: dict, rules: dict, design, moved: Optional[Sequence[dict]] = None, apply: bool = True, project=None,
                 work=None, context=None, before: bool = False) -> dict:
    """After vias moved, came or went: the regions follow - AND GIVE UP NO COPPER (task B-204; the owner's sentence:
    the region moves with the vias).

    THE RULE: no terminal that stood under its rail's region before is bare after. What a rail held before is
    measured on KiCad's own fill of the board as it came (with `project` and `work`; else on the outlines, and the fill
    a board carries), and the result is measured the same way.
    HOW: a rail that has its region KEEPS it. A terminal of the rail that stands outside it (`moved` names the rail,
    it lies outside the outline, or KiCad's fill does not reach it) gets a corridor from the region as it stands - as
    wide as its current asks, through the free room of the layer; where the only way crosses another rail's region,
    that region is cut back by the clearance if it has the copper to spare (at every width the same terminals of it
    hang together as before: no neck of it gets narrower), else the way goes round it or the terminal stays bare.
    Nothing that stood is drawn again; the zones that changed are laid with their old points and the new ones.
    The result is filled and judged by KiCad; an extension after which a terminal that had copper is bare, or KiCad's
    DRC has an error the board as it came did not have, is taken back: then the extensions are made one by one, each
    judged, and only those stay that cost nothing. A rail that has NO region yet is built (`build`) among the others
    as they stand - and taken back if that takes copper from one of them.
    (Before B-204 every changed rail was built again from nothing, and all rails where one terminal stayed open: on
    the owner's H743 that rebuilt eight rails for two vias no region can reach and took the copper from four others.)
    -> the result of `build` for the rails that were BUILT, `uncovered` naming EVERY terminal of the plan's rails that
    stands in no region, and
      `extended`  [{"net", "layer", "name", "at", "width_mm", "length_mm", "through": [rails that gave room]}],
      `rebuilt`   the rails built from nothing (they had no region), `stood`: [{"net", "layer", "why"}] what was taken back,
      `followed`  "nothing to do" | "rails" | "kept" (kept: nothing could be done without giving up copper),
      `follow`    {"measured_on", "held": {net: n}, "bare_before": {net: [names]}, "said"}."""
    if not improve.on(SWITCH):
        raise SwitchOff(f"pcbx.power.regions is behind the switch {SWITCH}: it is off (PCBX_TRY={SWITCH} turns it on for a run)")
    started = time.perf_counter()
    rules = rules or {"nets": {}}
    if context is None:
        context = params.Context(project=project, board=board, rules=rules, layer_plan=plan)
    named = {entry.get("net") for entry in moved or ()}
    listed = [rail for rail in rails_of(plan) if rail["layer"] in board.copper_layers]
    # the board's own zones stand (`left_to_the_board`): a rail the board carries on another layer than the plan's, and a
    # plane over another net's zone, are no rails of this follow - named in `kept`, not weighed, never built. (A rail
    # kept on the plan's own layer is weighed as before: `build` keeps it when its turn comes.)
    stands = [row for row in left_to_the_board(board, listed) if not row["on_its_layer"]]
    every = [rail for rail in listed if rail["net"] not in {row["net"] for row in stands}]
    with_kicad = project is not None and work is not None
    came, came_drc = _as_it_came(project, board, work) if with_kicad and every else (board, None)
    held, bare = _held(came, every, rules)
    changed = [rail["net"] for rail in every
               if rail["net"] in named or (len(held[rail["net"]]) + len(bare[rail["net"]]) > 1 and bare[rail["net"]])]
    weighed = {"measured_on": "KiCad's fill of the board as it came" if with_kicad else "the outlines of the regions as they came",
               "held": {net: len(listed) for net, listed in held.items()},
               "bare_before": {net: sorted(terminal["name"] for terminal in listed) for net, listed in bare.items() if listed},
               "said": ""}
    empty = {"zones": [], "rails": [], "uncovered": [],
             "kept": [{"net": row["net"], "layer": row["layer"], "why": row["why"]} for row in stands], "rips": 0, "rescued": 0}
    if not changed:
        return {**empty, "rebuilt": [], "extended": [], "stood": [], "followed": "nothing to do", "follow": weighed,
                "judge": {"filled_by": None, "said": "nothing changed"}, "seconds": 0.0}
    has_region = {rail["net"] for rail in every
                  if rail["as"] != "plane" and any(_own_zone(zone, rail["net"], rail["layer"]) for zone in board.copper_zones)}
    to_extend = [(rail, terminal) for rail in every if rail["net"] in changed and rail["net"] in has_region
                 for terminal in bare[rail["net"]]]
    to_build = [rail["net"] for rail in every if rail["net"] in changed and rail["net"] not in has_region and rail["as"] != "plane"]
    if not to_extend and not to_build:                        # a rail was named, and nothing of it stands outside
        return {**empty, "rebuilt": [], "extended": [], "stood": [], "followed": "nothing to do", "follow": weighed,
                "judge": {"filled_by": None, "said": "nothing changed"}, "seconds": round(time.perf_counter() - started, 2)}
    stood: List[dict] = []

    def judged(made: dict) -> dict:
        """KiCad's fill and DRC of the board as it stands now, every rail of the plan measured."""
        found = judge(project, board, work, made, before=False, also=every)
        if came_drc is not None:
            found["errors_before"] = came_drc["errors_by_type"]
            found["unconnected_before"] = came_drc["unconnected"]
            found["errors_new"], rest = of_copper({name: count - int(came_drc["errors_by_type"].get(name, 0))
                                                   for name, count in sorted(found["errors_by_type"].items())
                                                   if count > int(came_drc["errors_by_type"].get(name, 0))})
            if rest:
                found["errors_not_theirs"] = rest
        return found

    def costs(found: dict, joined: Sequence[dict] = ()) -> str:
        """What the board as it stands has cost, by KiCad's judgement `found`: "" where nothing. `joined`: the
        extensions made - a terminal of them that the fill does not reach has gained nothing."""
        lost = _given_up({"judge": found}, held, [])
        if lost:
            names = [name for group in lost.values() for name in group]
            return f"KiCad's fill leaves {len(names)} terminal(s) bare that had copper ({', '.join(names[:3])})"
        if found.get("errors_new"):
            return "KiCad's DRC finds errors the board did not have: " + ", ".join(
                f"{name} ({count})" for name, count in sorted(found["errors_new"].items()))
        outside = {(net, terminal["name"]) for net, measured in (found.get("rails") or {}).items()
                   for terminal in measured.get("outside") or []}
        missed = [entry["name"] for entry in joined if (entry["net"], entry["name"]) in outside]
        missed += [again["name"] for entry in joined for again in entry.get("rejoined") or [] if (again["net"], again["name"]) in outside]
        if missed:
            return f"KiCad's fill does not reach {', '.join(missed[:3])} through the corridor"
        return ""

    def extend(pairs: Sequence[tuple], one_by_one: bool) -> Tuple[dict, List[dict], List[dict]]:
        """The extensions of `pairs` made on the board as it stands. -> (the result so far, what was extended, what
        stays bare with its reason). `one_by_one`: each is judged by KiCad and taken back where it costs something."""
        made = {key: list(value) if isinstance(value, list) else value for key, value in empty.items()}
        done: List[dict] = []
        open_ends: List[dict] = []
        by_layer: Dict[str, _Extension] = {}
        for layer in sorted({rail["layer"] for rail, _terminal in pairs}):
            here = [rail for rail in every if rail["layer"] == layer and rail["net"] in has_region]
            by_layer[layer] = _Extension(board, rules, design, here, held, context)
        ordered = sorted(pairs, key=lambda pair: (by_layer[pair[0]["layer"]].shapes[pair[0]["net"]].distance(Point(pair[1]["at"])),
                                                  pair[0]["net"], pair[1]["name"]))
        for rail, terminal in ordered:
            work_on = by_layer[rail["layer"]]
            state, step = work_on.state(), board.mark()
            found = work_on.reach(rail["net"], terminal)
            why = found["why"]
            if found["ok"]:
                entry = {"net": rail["net"], "layer": rail["layer"], "name": terminal["name"], "at": list(terminal["at"]),
                         "width_mm": found["width_mm"], "needed_mm": found["needed_mm"],
                         "necked": bool(found["width_mm"] < found["needed_mm"] - 1e-9), "length_mm": found["length_mm"],
                         "through": found["through"], "rejoined": found["rejoined"]}
                rows = work_on.lay()
                if one_by_one and with_kicad:
                    why = costs(judged(made), [entry])
                if not why:
                    made["zones"] = [row for row in made["zones"] if row["net"] not in {new["net"] for new in rows}] + rows
                    done.append(entry)
                    continue
                board.undo(step)                              # it costs copper or an error: taken back
                work_on.back_to(state)
                work_on.stand()
                stood.append({"net": rail["net"], "layer": rail["layer"],
                              "why": f"the corridor to {terminal['name']} was taken back: {why}"})
            open_ends.append(_uncovered(rail, terminal, why, None))
        return made, done, open_ends

    mark = board.mark()
    last = None                                               # KiCad's judgement of the board as it stands, where there is one
    result, extended, open_ends = extend(to_extend, one_by_one=False)
    if with_kicad and extended:
        last = judged(result)
        if costs(last, extended):                             # together they cost something: one by one, each judged
            board.undo(mark)
            mark = board.mark()
            stood.clear()
            result, extended, open_ends = extend(to_extend, one_by_one=True)
            last = None
    result["uncovered"] = list(open_ends)
    rebuilt: List[str] = []
    for net in to_build:                                      # a rail without a region: built among the others as they stand
        step = board.mark()
        made = build(board, plan, rules, design, nets=[net], apply=True, project=None, work=None, context=context)
        found = judged(made) if with_kicad and made["rails"] else None       # (nothing built: nothing to judge)
        why = costs(found) if found is not None else ""
        if why:
            board.undo(step)
            stood.append({"net": net, "layer": next(rail["layer"] for rail in every if rail["net"] == net),
                          "why": f"it has no region and none was built: {why}"})
            continue
        for key in ("zones", "rails", "uncovered", "kept"):
            result[key] = list(result[key]) + list(made[key])
        result["rips"] += made["rips"]
        result["rescued"] += made["rescued"]
        rebuilt += [rail["net"] for rail in made["rails"]]
        last = None
    if with_kicad:                                            # (`errors_before` / `errors_new`: against the board as it came)
        result["judge"] = last if last is not None else judged(result)
    else:
        result["judge"] = {"filled_by": None, "said": "not filled: give `project` and `work` and KiCad fills and judges the result"}
    built = set(rebuilt)
    known = {(entry["net"], entry["name"]) for entry in result["uncovered"]}
    joined = {(entry["net"], entry["name"]) for entry in extended}
    for rail in every:                                        # what a rail that was left alone does not reach is named too
        for terminal in bare[rail["net"]]:
            if rail["net"] not in built and (rail["net"], terminal["name"]) not in known | joined:
                result["uncovered"].append(_uncovered(rail, terminal, "it stood in no region before the follow, and its rail's "
                                                      "region stands as it was", None))
    result["uncovered"].sort(key=lambda entry: (entry["net"], entry["name"]))
    weighed["said"] = (f"{len(extended)} terminal(s) joined to their regions as they stand"
                       + (f", {len(rebuilt)} rail(s) without a region built" if rebuilt else "")
                       + (f"; taken back: {'; '.join(entry['net'] + ' - ' + entry['why'] for entry in stood)}" if stood else "")
                       + (f"; {len(result['uncovered'])} terminal(s) stand in no region" if result["uncovered"] else ""))
    result["rebuilt"] = sorted(built)
    result["extended"] = extended
    result["stood"] = stood
    result["followed"] = "rails" if extended or rebuilt else "kept"
    result["follow"] = weighed
    if with_kicad:
        _name_the_bare(result)
    if not apply:
        board.undo(mark)
    result["seconds"] = round(time.perf_counter() - started, 2)
    return result


# --------------------------------------------------------------------------------------------- where a via can still be joined
class Reach:
    """Where a via of a rail can still be joined to its region (swarm/INTERFACES.md B.2: asked by the fan-out before
    it takes a via site for a supply pin, and by the nudge): the cells from which a corridor of the rail's least
    width has a way to the rail's zone - or to its terminals, while it has no zone yet - on the board as it stands.
    `ok(net, x, y)`; `nearest(net, x, y) -> [x, y] | None`, the nearest such place. A rail the plan does not carry
    as a region or plane has no reach: `ok` is False."""

    def __init__(self, board, plan: dict, rules: dict, design, context=None):
        from scipy import ndimage
        self._ndimage = ndimage
        rules = rules or {"nets": {}}
        if context is None:
            context = params.Context(board=board, rules=rules, layer_plan=plan)
        listed = [rail for rail in rails_of(plan) if rail["layer"] in board.copper_layers]
        # THE BOARD'S OWN ZONES STAND (`left_to_the_board`): a rail the board carries on a layer of its designer's choice
        # has ITS zones as its home - KiCad's fill where the board is filled, else their outlines, on any layer (a via
        # goes through all of them); a plane that is not drawn because its layer is another net's has no copper area on
        # this board - the rail is not in `rails` and nobody asks, as for a rail the plan carries as tracks. A rail kept
        # on the plan's own layer is answered as before (its zone there is its home).
        left = {row["net"]: row for row in left_to_the_board(board, listed) if not row["on_its_layer"]}
        self.rails = {rail["net"]: rail for rail in listed if rail["net"] not in left}
        self._shape: Dict[str, object] = {}
        self._asked: Dict[str, object] = {}
        for net, row in left.items():
            if not row["carried"]:
                continue
            shapes = []
            for zone in board.copper_zones:
                if zone.net != net or zone.is_rule_area or (zone.name or "").startswith(REGION_PREFIX):
                    continue
                for layer in zone.layers:
                    shape = zone.fill(layer) if zone.is_filled else zone.outline
                    if shape is not None and not shape.is_empty:
                        shapes.append(shape)
            if shapes:
                self._shape[net] = unary_union(shapes)
                self._asked[net] = prep(self._shape[net])
                self.rails[net] = {"net": net, "layer": row["layer"], "as": row["as"], "carried": list(row["carried"])}
        self._ok: Dict[str, np.ndarray] = {}
        self._nearest: Dict[str, tuple] = {}
        self.grid = None
        building = [rail for rail in self.rails.values() if rail["net"] not in self._shape]
        if not building:
            return
        # every region that stands is an obstacle for the others and the home of its own rail
        fields = Fields(board, design, None, step=None, reach=min(float(values.number("region.reach_max_mm", context)), 1.5))
        index = fields.layer_index
        zones = {}
        for zone in board.copper_zones:
            for layer in zone.layers:
                if zone.net and layer in index and not zone.is_rule_area:
                    shape = zone.fill(layer) if zone.is_filled else None
                    if shape is None or shape.is_empty:
                        shape = zone.outline
                    if shape is not None and not shape.is_empty:
                        fields.add_extra(shape, 0.0, zone.net, index[layer], index[layer])
                        zones.setdefault((zone.net, layer), []).append(shape)
        self.grid = fields.grid
        for rail in building:
            net, layer = rail["net"], rail["layer"]
            number = index[layer]
            entry = (rules.get("nets") or {}).get(net) or {}
            clearance = float(values.number("zone.clearance", context, net=net))
            floor = _floor(entry, net, layer, context)
            room = capacity(fields, net, number, clearance)
            free = room >= floor / 2.0 - 1e-6
            home = np.zeros(self.grid.shape, dtype=bool)
            for shape in zones.get((net, layer), []):
                home |= rasterise(shape, self.grid)
            if rail["as"] == "plane":
                self._ok[net] = free
                continue
            if not home.any():
                for terminal in terminals(board, net, layer, rules):
                    ix, iy = self.grid.cell(*terminal["at"])
                    if self.grid.inside(ix, iy):
                        home[iy, ix] = True
            labels, _count = ndimage.label(free | home)
            good = np.unique(labels[home])
            self._ok[net] = np.isin(labels, good[good > 0]) & (free | home) if home.any() else free

    def ok(self, net: str, x: float, y: float) -> bool:
        asked = self._asked.get(net)
        if asked is not None:                             # a rail the board carries itself: inside its designer's copper
            return bool(asked.covers(Point(float(x), float(y))))
        mask = self._ok.get(net)
        if mask is None or self.grid is None:
            return False
        ix, iy = self.grid.cell(float(x), float(y))
        return self.grid.inside(ix, iy) and bool(mask[iy, ix])

    def nearest(self, net: str, x: float, y: float) -> Optional[List[float]]:
        shape = self._shape.get(net)
        if shape is not None:
            found = nearest_points(shape, Point(float(x), float(y)))[0]
            return [float(found.x), float(found.y)]
        mask = self._ok.get(net)
        if mask is None or self.grid is None or not mask.any():
            return None
        if net not in self._nearest:
            self._nearest[net] = self._ndimage.distance_transform_edt(~mask, return_distances=False, return_indices=True)
        ix, iy = self.grid.cell(float(x), float(y))
        ix, iy = min(max(ix, 0), self.grid.nx - 1), min(max(iy, 0), self.grid.ny - 1)
        found = self._nearest[net]
        return list(self.grid.xy(int(found[1][iy, ix]), int(found[0][iy, ix])))
