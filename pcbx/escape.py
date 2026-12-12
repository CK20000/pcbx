"""
pcbx.escape - can every pad that still has to be joined get away from where it is?

    result = pcbx.escape.check(board, classes, rules, layer_plan)        # the escape.json of swarm/INTERFACES.md 5.7
    result = pcbx.escape.check(board, classes, rules, layer_plan, supply_regions='literal')     # see 'Supply zones'
    result["summary"]                       {"pads": 708, "need_escape": 310, "without": 31}
    [entry for entry in result["pads"] if not entry["ok"]]              the pads that are boxed in

The owner's method: "Before locking a block, check every pad has a via site and an escape lane" (HR-METHOD-06), and
what happened without it: 24 of the 61 connections the H743 could not finish had an end boxed in with no via site,
7 more had free copper but no via site in reach (sources/FC/H743_FC/validation/ROUTING_BLOCKERS.csv, CASE-026).

What is checked. The END PADS: for every net that is not joined yet, its copper falls into groups (pcbx.board
`connected_items`: pads, tracks, vias, zone fills that touch); the shortest tree over the groups names the pads the
missing connections start from - on a board without tracks that is every pad of every net with two or more pads.
For each end pad, on the layer it lies on:

    island            the area a track of its net can reach from the pad without leaving the layer: the cells where
                      the centre line of the narrowest legal track of the net may run (pcbx.route.grid.Fields.passable:
                      exact distances to every other net's copper, holes, rule areas, the edge - no hidden margin),
                      joined to the pad cell by cell (no squeezing through a corner). `free_copper_mm2` is its area.
    via_site          the nearest place in the island where a through via of the net is legal on EVERY layer
                      (Fields.via_ok: copper, holes, hole to hole, edge, rule areas, not in a pad; the supply
                      zones of other nets by the owner's rule, see 'Supply zones' below), or a via of the net
                      that already stands there; `via_site_distance_mm` from the pad's position.
    escape_lane       the island reaches copper of its own net that the pad is not joined to yet: the connection
                      can be made on this layer, without a via.
    needs_via         nothing of its own net can be reached on its layer: the pad has to change layer.
    hemmed_by         the nets whose copper closes the island (most cells first), "board edge" for the outline.
    ok                a via site within 1.6 mm (ACCEPTANCE.md E21, LAYOUT_NOTES.md:179), or an escape lane. A via
                      site farther away is named with its distance and does not make the pad ok.

A pad that goes through the board (a through-hole pad) is on every layer: it is ok when one layer lets it away.

Supply zones (ACCEPTANCE_NOTES.md N-021 / N-023; HR-SI-08 as the owner refined it on 2026-12-01). The check stands
on the router's own fields, so a via site here is a site the router may use. `supply_regions=` says how:

    True, 'refined'   the default, the fields as pcbx.route.core.Router builds them. A via of another net passes a
                      supply REGION beside its fill, or inside it where copper of the region at least as wide as
                      the width its net's whole current needs (rules.json) plus the zone's minimum thickness lies
                      all round the via's antipad - pcbx.route.grid.via_passes_region, the ONE function that
                      decides this for the router, for this check and for pcbx.congestion. It passes a board-wide
                      supply PLANE and a ground plane (the zones of the plan's `reference_layers`) unless its
                      antipad would join two gaps of the plane (N-023f: no cut). Without rules.json the width is
                      not known and no via of another net passes a region: `check(board, classes, None, plan)`,
                      the call without the engine's rules, gives the literal rule.
    'literal'         the rule as it stood before the owner's decision: a region is closed to the vias of every
                      other net, over its fill and beside it. Planes and ground planes as above. For comparison.
    False             the board as physics alone sees it: no zone is in the way of a via or a track. For
                      measuring what the rule costs, not for judging a board.

A track of another net stays out of the fill of a supply region and of a supply plane under both rules (N-023i).
Every zone counts with the fill KiCad SAVED (the engine's run fills the working copy first): on an input whose
fills were stripped the fields see no supply zone at all - pcbx.congestion takes the outlines then, this check
does not. `fills='copper'` takes every saved fill as hard copper, the pours on the track layers too: no via of
another net passes any of them, whatever `supply_regions` says (the ground planes stay planes).

Track width, clearance and via are the net's own: from rules.json (`stub_width_mm`, the narrowest conductor the net
may have; `clearance_mm`; the smallest via) when the engine has derived it, else from the project's rules (net
class, custom rules, board minima) - so the judge can call `check(board, classes, None, None)`.

While a board is being placed, block by block, the other ends of many nets have no place yet: `Escape(...,
nets=[]).leaving(pads)` answers for given pads whatever stands of their nets (HR-METHOD-06, pcbx.place.placer).

Also in the result, `bounds`: limits that no route can meet with the parts where they are (CASE-012) - for the
legs of every crystal the least copper the leg needs (the straight line between the copper of its two pads)
against the 5.0 mm it may have. Found before routing, such a bound is a reason to move the part, not to search.

Not checked here: whether the two ends of a connection can be joined once both can leave (30 of the 61 opens of
the H743 were of that kind: "ends free, no common path") - that is the router's question, and pcbx.congestion's.
"""
from __future__ import annotations

import math
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

import numpy as np
import shapely
from scipy import ndimage

SCHEMA = 1
VIA_REACH_MM = 1.6                 # ACCEPTANCE.md E21: "legal via site within 1.6 mm"
UNCONNECTED_PREFIX = "unconnected-("
HEMMED_MOST = 4                    # nets named in `hemmed_by`
LANE_REACH_MM = 3.0                # `Escape.leaving`: free copper that reaches this far from a pad is a lane (ASSUMED:
#                                    out of the ring of parts round its own IC; E21's own measure is the 1.6 mm above)
REGION_RULES = ("refined", "literal")      # how a supply region treats the vias of other nets (`supply_regions=`)


class EscapeError(ValueError):
    pass


def supply_zones(board, classes: Optional[dict], layer_plan: Optional[dict] = None, fills: str = "regions"):
    """(regions, planes) for pcbx.route.grid.Fields. `fills`:
    'regions'  ACCEPTANCE_NOTES.md N-021: the supply zones on inner layers whose net is no plane there are regions
               (their saved fill is closed to the tracks of other nets, and to their vias by the rule the fields
               are given - N-023, the module text); (zone, layer) of the board-wide ones are planes;
    'copper'   every saved fill is copper as it lies: besides the regions also the pours on the layers that carry
               tracks - what a board that is stuck looks like to the next track (the owner's ROUTING_BLOCKERS.csv
               was made so: "hemmed by pads/pours"). The ground planes stay open to vias."""
    classes = classes or {}
    supply = set(classes.get("supply_nets") or [])
    supply |= {net for net, entry in (classes.get("nets") or {}).items()
               if isinstance(entry, dict) and entry.get("class") in ("power_rail", "high_current")}
    planned = {layer.get("name"): layer for layer in (layer_plan or {}).get("layers") or []}
    regions, planes = [], []
    layers = list(board.copper_layers)
    for name in layers[1:-1]:
        known = (planned.get(name) or {}).get("supply_planes")
        plane_nets = set(known) if known is not None else set(board.supply_planes(name, supply))
        for zone in board.copper_zones:
            if zone.net not in supply or name not in zone.layers:
                continue
            if zone.net in plane_nets:
                planes.append((zone, name))
            elif zone not in regions:
                regions.append(zone)
    if fills == "copper":
        plane_layers = {name for name in layers if (planned.get(name) or {}).get("role") == "gnd_plane"}
        if not planned:                                   # no plan: a layer a ground zone covers is a plane
            ground = set(classes.get("ground_nets") or [])
            plane_layers = {name for name in layers[1:-1]
                            if board.outline_cover([zone for zone in board.copper_zones
                                                    if zone.net in ground and name in zone.layers]) >= 0.8}
        taken = {id(zone) for zone in regions} | {id(zone) for zone, _layer in planes}
        for zone in board.copper_zones:
            if id(zone) in taken or not zone.is_filled:
                continue
            if all(name in plane_layers for name in zone.layers):
                continue
            regions.append(zone)
    return regions, planes


class Escape:
    """The check with its fields; `entries` is the list of escape.json, `fields` the router's obstacle fields."""

    def __init__(self, board, classes: Optional[dict] = None, rules: Optional[dict] = None,
                 layer_plan: Optional[dict] = None, project_rules=None, step: Optional[float] = None,
                 nets: Optional[Iterable[str]] = None, fields=None, track: str = "laid", fills: str = "regions",
                 supply_regions=True):
        """`step`: the cell of the fields in mm; None = pcbx.route.grid.grid_step(board): 0.05 mm, coarser on a board
        so large that the fields would not fit the memory budget (video_4layer: 0.1 mm). `supply_regions`: True /
        'refined', 'literal' or False - the module text, 'Supply zones'. `fields`: fields that exist already (the
        router's); then `step`, `fills` and `supply_regions` say nothing."""
        if track not in ("laid", "least"):
            raise EscapeError("track= is 'laid' (the width the net is laid with) or 'least' (the narrowest it may have)")
        if fills not in ("regions", "copper"):
            raise EscapeError("fills= is 'regions' (only supply regions are closed, N-021) or 'copper' (every saved fill)")
        if not any(supply_regions is value for value in (True, False, None)) and supply_regions not in REGION_RULES:
            raise EscapeError("supply_regions= is True / 'refined' (the owner's rule N-023), 'literal' (the rule before it) "
                              "or False (no supply zone is in the way)")
        self.region_rule = "literal" if supply_regions == "literal" else ("refined" if supply_regions else "none")
        self.track, self.fills = track, fills
        self.board, self.classes, self.rules = board, classes or {}, rules or {}
        self.plan = layer_plan or {}
        if project_rules is None:
            if getattr(board, "path", None) is None:
                raise EscapeError("pcbx.escape needs the project's rules: a board read from a file, or project_rules=")
            from .project import Project
            project_rules = Project.open(board.path).rules()
        self.project_rules = project_rules
        if fields is None:
            fields = self._make_fields(step)
        self.fields = fields
        self.grid = fields.grid
        self.layers = list(fields.layers)
        self.index = dict(fields.layer_index)
        roles = {layer.get("name"): layer.get("role") for layer in self.plan.get("layers") or []}
        self.track_layers = {name for name in self.layers
                             if (roles.get(name) or "signal") in ("signal", "signal_no_fast", "mixed")}
        self.net_name = {number: name for name, number in fields.nets.items()}
        self._numbers: Dict[str, tuple] = {}
        self._islands: Dict[Tuple[str, str], tuple] = {}
        self._via: Dict[str, np.ndarray] = {}
        wanted = set(nets) if nets is not None else None
        self.entries: List[dict] = []
        self.ends = self._ends(wanted)
        for net, pad, others in self.ends:
            self.entries.append(self._entry(net, pad, others))
        self.entries.sort(key=lambda entry: _pad_key(entry["pad"]))

    # ------------------------------------------------------------------ the fields
    def _make_fields(self, step: Optional[float]):
        """The router's fields for this check (pcbx.route.grid.Fields) under the rule for supply zones that was asked
        for - the module text, 'Supply zones'."""
        from .route.grid import Fields
        board, own = self.board, self.project_rules
        reach = self._reach(step)
        if self.region_rule == "none" and self.fills == "regions":      # physics alone: no zone is in the way of anything
            return Fields(board, own, step=step, reach=reach)
        from .route.core import ground_planes               # the same ground planes as the router's (N-023f / g)
        regions, planes = supply_zones(board, self.classes, self.plan, self.fills)
        refined = self.region_rule == "refined" and self.fills == "regions"
        return Fields(board, own, step=step, reach=reach, regions=regions, planes=planes,
                      grounds=ground_planes(board, self.plan), rules_json=(self.rules or None) if refined else None)

    def _reach(self, step: Optional[float]) -> float:
        """How far the fields must know the distance to foreign copper: 1.0 mm, or - where a via needs more - the
        largest via land plus the clearance its net keeps (or the hole clearance) plus two cells, as the router
        takes it (pcbx.route.core.Router._via_need; found by BUILDER-A on pic_programmer: vias of 1.6 mm with 0.28 mm
        clearance need 1.08 mm, and a site between 1.0 mm and that looked free)."""
        from .route.grid import grid_step
        board, own = self.board, self.project_rules
        cell = float(step) if step else float(grid_step(board))
        hole_clearance = float(own.board.get("hole_clearance") or 0.0)
        ring = float(own.board.get("min_via_annular_width") or 0.0)
        nets = (self.rules or {}).get("nets") or {}
        one_of_each: Dict[str, str] = {}
        for name in board.net_pads():
            one_of_each.setdefault(own.net_class(name), name)
        others = list(one_of_each.values()) + ["(no net)"]
        need = 0.0
        for net, pads in board.net_pads().items():
            if not net or len(pads) < 2:
                continue
            limits = own.for_net(net)
            entry = nets.get(net) or {}
            if entry.get("via"):
                land = float(entry["via"]["diameter"])
            else:
                land = max(float(limits.via_diameter), round(float(limits.via_drill) + 2.0 * ring, 4))
            clearance = max([float(limits.clearance)] + [float(own.clearance(net, other)) for other in others if other != net])
            need = max(need, land / 2.0 + max(clearance, hole_clearance))
        return max(1.0, need + 2.0 * cell)

    # ------------------------------------------------------------------ the numbers of a net
    def numbers(self, net: str, layer: str) -> Tuple[float, float, float, float]:
        """(half the narrowest legal track, clearance, via diameter, via drill) of a net on a layer."""
        key = (net, layer)
        found = self._numbers.get(key)
        if found is None:
            own = self.project_rules.for_net(net, layer)
            least = self.track == "least"
            width = float((own.track_width_min or own.track_width) if least else own.track_width)
            clearance = float(own.clearance)
            via_diameter = float(own.via_diameter_min or own.via_diameter)
            via_drill = float(own.via_drill_min or own.via_drill)
            entry = (self.rules.get("nets") or {}).get(net)
            if entry:
                table = (entry.get("stub_width_mm") or entry.get("width_min_mm")) if least else entry.get("width_mm")
                stub = (table or entry.get("width_mm") or {}).get(layer)
                if stub:
                    width = float(stub)
                if entry.get("clearance_mm"):
                    clearance = float(entry["clearance_mm"])
                via = (entry.get("via") or {}).get("smallest") or entry.get("via") or {}
                if via.get("diameter") and via.get("drill"):
                    via_diameter, via_drill = float(via["diameter"]), float(via["drill"])
            found = self._numbers[key] = (width / 2.0, clearance, via_diameter, via_drill)
        return found

    # ------------------------------------------------------------------ which pads have to get away
    def _ends(self, wanted: Optional[set]) -> List[tuple]:
        """[(net, pad, copper of the other groups of the net)]: the pads the missing connections start from."""
        board = self.board
        with_copper = {track.net for track in board.tracks} | {via.net for via in board.vias} | \
            {zone.net for zone in board.copper_zones if zone.is_filled}
        out = []
        for net, pads in sorted(board.net_pads().items()):
            if net.startswith(UNCONNECTED_PREFIX) or (wanted is not None and net not in wanted):
                continue
            pads = [pad for pad in pads if pad.copper_layers and self._on_board(pad)]
            if len(pads) < 2:
                continue
            groups = self._groups(net, pads, net in with_copper)
            if len(groups) < 2:
                continue
            chosen: Dict[int, object] = {}
            other_of: Dict[int, int] = {}
            for (group_a, pad_a), (group_b, pad_b) in _tree(groups):
                chosen[id(pad_a)], chosen[id(pad_b)] = pad_a, pad_b
                other_of.setdefault(id(pad_a), group_a)
                other_of.setdefault(id(pad_b), group_b)
            for key in sorted(chosen, key=lambda item: _pad_key(chosen[item].name)):
                own = other_of[key]
                others = [item for number, (group, items) in enumerate(groups) if number != own for item in items]
                out.append((net, chosen[key], others))
        return out

    def _on_board(self, pad) -> bool:
        x, y = pad.pos
        ix, iy = self.grid.cell(x, y)
        return self.grid.inside(ix, iy) and bool(self.fields.inside[iy, ix])

    def _groups(self, net: str, pads: list, has_copper: bool) -> List[Tuple[list, list]]:
        """[(pads of the group, every copper item of the group)]; pads of one footprint with the same number are
        one pin and one group."""
        board = self.board
        left = {id(pad): pad for pad in pads}
        groups: List[Tuple[list, list]] = []
        for pad in pads:
            if id(pad) not in left:
                continue
            items = board.connected_items(pad) if has_copper else [pad]
            if not any(item is pad for item in items):
                items = list(items) + [pad]
            for other in pads:                        # the same pin of the same footprint
                if other is not pad and other.fp is pad.fp and other.number == pad.number and not any(item is other for item in items):
                    items.append(other)
            members = [item for item in items if id(item) in left]
            for item in members:
                left.pop(id(item), None)
            groups.append((members, items))
        return groups

    # ------------------------------------------------------------------ one pad
    def _cells_of(self, shape) -> Optional[Tuple[Tuple[int, int, int, int], np.ndarray]]:
        """(window, mask) of the grid cells whose centre lies in a shape; the nearest cell for a shape smaller
        than a cell."""
        if shape is None or shape.is_empty:
            return None
        window = self.grid.window(*shape.bounds)
        if window is not None:
            xs, ys = self.grid.centres(window)
            mask = shapely.contains_xy(shape, xs, ys)
            if mask.any():
                return window, mask
        centre = shape.centroid
        ix, iy = self.grid.cell(centre.x, centre.y)
        if not self.grid.inside(ix, iy):
            return None
        return (iy, iy + 1, ix, ix + 1), np.ones((1, 1), dtype=bool)

    def _island_labels(self, net: str, layer: str) -> Tuple[np.ndarray, np.ndarray]:
        """(labels, open): the areas of a layer a track of the net can run in, each with its own number. The
        net's own pads are open whatever lies beside them: a connection has to start somewhere."""
        key = (net, layer)
        found = self._islands.get(key)
        if found is None:
            half, clearance, _diameter, _drill = self.numbers(net, layer)
            number = self.index[layer]
            free = self.fields.passable(net, half, clearance, layers=[layer])[number].astype(bool)
            for pad in self.board.pads(net):
                if layer in pad.copper_layers:
                    cells = self._cells_of(pad.polygon(layer))
                    if cells is not None:
                        (iy0, iy1, ix0, ix1), mask = cells
                        free[iy0:iy1, ix0:ix1] |= mask
            labels, _count = ndimage.label(free)
            found = self._islands[key] = (labels, free)
        return found

    def _via_ok(self, net: str) -> np.ndarray:
        found = self._via.get(net)
        if found is None:
            _half, clearance, diameter, drill = self.numbers(net, self.layers[0])
            found = self._via[net] = self.fields.via_ok(net, diameter, drill, clearance).astype(bool)
        return found

    def _on_layer(self, pad, layer: str, others: Sequence[object], net: str) -> dict:
        """The island of a pad on one layer and what it reaches."""
        grid, step = self.grid, self.grid.step
        labels, _free = self._island_labels(net, layer)
        cells = self._cells_of(pad.polygon(layer))
        if cells is None:
            return {"layer": layer, "area": 0.0, "via": None, "distance": None, "target": False, "hemmed": [], "reach": 0.0}
        (iy0, iy1, ix0, ix1), mask = cells
        found = np.unique(labels[iy0:iy1, ix0:ix1][mask])
        found = found[found > 0]
        if not found.size:
            return {"layer": layer, "area": 0.0, "via": None, "distance": None, "target": False, "hemmed": [], "reach": 0.0}
        island = np.isin(labels, found)
        area = float(island.sum()) * step * step
        # copper of its own net that it is not joined to yet
        target = False
        for item in others:
            shape = _shape_on(item, layer)
            if shape is None:
                continue
            reached = self._cells_of(shape)
            if reached is None:
                continue
            (jy0, jy1, jx0, jx1), other_mask = reached
            if (island[jy0:jy1, jx0:jx1] & other_mask).any():
                target = True
                break
        # via sites in the island: legal places, and vias of the net that stand in it already
        px, py = pad.pos
        sites = self._via_ok(net) & island
        best: Optional[Tuple[float, float, float]] = None
        if sites.any():
            rows, columns = np.nonzero(sites)
            xs = (columns + grid.ix0) * step
            ys = (rows + grid.iy0) * step
            distance = np.hypot(xs - px, ys - py)
            pick = int(np.lexsort((xs, ys, np.round(distance, 6)))[0])
            best = (float(distance[pick]), round(float(xs[pick]), 4), round(float(ys[pick]), 4))
        for via in self.board.vias:
            if via.net != net or layer not in via.layers:
                continue
            ix, iy = grid.cell(via.x, via.y)
            if grid.inside(ix, iy) and island[iy, ix]:
                distance = math.hypot(via.x - px, via.y - py)
                if best is None or distance < best[0]:
                    best = (distance, round(via.x, 4), round(via.y, 4))
        # what closes the island
        rim = ndimage.binary_dilation(island, iterations=2) & ~island
        hemmed: Dict[str, int] = {}
        number = self.index[layer]
        own = self.fields.nets.get(net, -2)
        nearest = self.fields.n1[number][rim]
        for value, count in zip(*np.unique(nearest, return_counts=True)):
            if value == own or value < 0:
                continue
            hemmed[self.net_name.get(int(value), "") or "copper without a net"] = int(count)
        outside = int((rim & ~self.fields.inside).sum()) + int((rim & (self.fields.edge < 1.0) & (self.fields.n1[number] < 0)).sum())
        if outside:
            hemmed["board edge"] = outside
        names = [name for name, _count in sorted(hemmed.items(), key=lambda item: (-item[1], item[0]))[:HEMMED_MOST]]
        # how far from the pad its island reaches, looked at within LANE_REACH_MM of it (for `leaving`)
        reach = 0.0
        window = grid.window(px - LANE_REACH_MM - step, py - LANE_REACH_MM - step, px + LANE_REACH_MM + step, py + LANE_REACH_MM + step)
        if window is not None:
            wy0, wy1, wx0, wx1 = window
            part = island[wy0:wy1, wx0:wx1]
            if part.any():
                xs, ys = grid.centres(window)
                reach = float(min(LANE_REACH_MM, (np.hypot(xs - px, ys - py) * part).max()))
        return {"layer": layer, "area": area, "via": best, "distance": best[0] if best else None, "target": target,
                "hemmed": names, "reach": reach}

    def _view(self, net: str, pad, others: Sequence[object]) -> Tuple[dict, bool]:
        """(what the pad's best layer lets it do, the pad goes through the board)."""
        layers = [layer for layer in pad.copper_layers if layer in self.index]
        through = len(layers) > 1
        usable = [layer for layer in layers if layer in self.track_layers] or layers
        views = [self._on_layer(pad, layer, others, net) for layer in usable]

        def rank(view) -> tuple:               # the layer that lets the pad away best
            via_near = view["distance"] is not None and view["distance"] <= VIA_REACH_MM + 1e-9
            return (not (view["target"] or via_near), not view["target"], view["distance"] if view["distance"] is not None else 1e9,
                    -view["area"])
        return sorted(views, key=rank)[0], through

    def leaving(self, pads: Iterable[object]) -> List[dict]:
        """For pads that still have to get away while the other ends of their nets may have no place yet - what
        HR-METHOD-06 asks before a block is locked ("every pad of the block that still has to leave the block has a
        legal via site or a free escape lane"). One entry per pad that is on the board, with the keys of escape.json
        and `reach_mm`: how far from the pad the copper it can reach on its layer goes (looked at up to LANE_REACH_MM).
        `ok`: a via site within 1.6 mm, or a lane - copper of its own net that it is not joined to yet, or free copper
        that reaches LANE_REACH_MM away from the pad. The fields are those of the check (the router's own when they
        were handed in): what stands and what was laid until now."""
        board = self.board
        with_copper = {track.net for track in board.tracks} | {via.net for via in board.vias} | \
            {zone.net for zone in board.copper_zones if zone.is_filled}
        groups_of: Dict[str, list] = {}
        out = []
        for pad in pads:
            net = pad.net
            if not net or not pad.copper_layers or not self._on_board(pad):
                continue
            if net not in groups_of:
                members = [other for other in board.pads(net) if other.copper_layers and self._on_board(other)]
                groups_of[net] = self._groups(net, members, net in with_copper)
            others = [item for members, items in groups_of[net] if not any(member is pad for member in members) for item in items]
            view, through = self._view(net, pad, others)
            via_near = view["distance"] is not None and view["distance"] <= VIA_REACH_MM + 1e-9
            lane = bool(view["target"]) or view["reach"] >= LANE_REACH_MM - self.grid.step - 1e-9
            x, y = pad.pos
            out.append({"pad": pad.name, "net": net, "layer": view["layer"],
                        "needs_via": bool(not through and not view["target"]),
                        "via_site": [view["via"][1], view["via"][2]] if view["via"] is not None else None,
                        "via_site_distance_mm": round(view["distance"], 3) if view["distance"] is not None else None,
                        "escape_lane": lane, "free_copper_mm2": round(view["area"], 2), "hemmed_by": view["hemmed"],
                        "ok": bool(via_near or lane), "at": [round(x, 4), round(y, 4)],
                        "reach_mm": round(view["reach"], 3)})
        return out

    def _entry(self, net: str, pad, others: Sequence[object]) -> dict:
        view, through = self._view(net, pad, others)
        via_near = view["distance"] is not None and view["distance"] <= VIA_REACH_MM + 1e-9
        lane = bool(view["target"])
        x, y = pad.pos
        return {"pad": pad.name, "net": net, "layer": view["layer"],
                "needs_via": bool(not through and not view["target"]),
                "via_site": [view["via"][1], view["via"][2]] if view["via"] is not None else None,
                "via_site_distance_mm": round(view["distance"], 3) if view["distance"] is not None else None,
                "escape_lane": lane, "free_copper_mm2": round(view["area"], 2), "hemmed_by": view["hemmed"],
                "ok": bool(via_near or lane),
                "at": [round(x, 4), round(y, 4)]}

    def to_dict(self) -> dict:
        pads = sum(1 for fp in self.board.footprints for pad in fp.pads if pad.copper_layers)
        without = [entry for entry in self.entries if not entry["ok"]]
        bounds = lower_bounds(self.board, self.classes)
        return {"schema": SCHEMA, "board": self.board.path.stem if getattr(self.board, "path", None) else "",
                "pads": self.entries, "bounds": bounds,
                "summary": {"pads": pads, "need_escape": len(self.entries), "without": len(without),
                            "bounds": len(bounds), "bounds_over": sum(1 for entry in bounds if not entry["ok"])}}


def lower_bounds(board, classes: Optional[dict]) -> List[dict]:
    """Limits no route can meet with the parts where they are (CASE-012): for every connection that has a length
    limit, the least copper it needs - the straight line between the copper of its two pads - against the limit.
    Today that is the leg of a crystal (preferences.yaml placement.distances_mm.crystal_leg_max, check E5 a).
    [{"net", "from", "to", "bound_mm", "limit_mm", "rule", "ok"}]"""
    from . import knowledge
    from shapely.geometry import Point
    limit = float(knowledge.load().pref["placement"]["distances_mm"]["crystal_leg_max"])
    outline = board.outline

    def placed(pad) -> bool:                  # a part that has no place yet has no distance to anything
        return outline is None or outline.contains(Point(pad.pos))
    out = []
    for crystal in (classes or {}).get("crystals") or []:
        part, holder = crystal.get("ref"), crystal.get("ic")
        if not part or not holder:
            continue
        for net in crystal.get("nets") or []:
            own = [pad for pad in board.pads(net) if pad.fp.ref == part and pad.copper_layers and placed(pad)]
            there = [pad for pad in board.pads(net) if pad.fp.ref == holder and pad.copper_layers and placed(pad)]
            if not own or not there:
                continue
            bound, pad_a, pad_b = min(((a.polygon().distance(b.polygon()), a, b) for a in there for b in own),
                                      key=lambda item: (item[0], item[1].name, item[2].name))
            out.append({"net": net, "from": pad_a.name, "to": pad_b.name, "bound_mm": round(float(bound), 3),
                        "limit_mm": limit, "rule": "crystal leg (ACCEPTANCE.md E5 a)", "ok": bool(bound <= limit + 1e-9)})
    return sorted(out, key=lambda entry: (entry["net"], entry["from"]))


def _pad_key(name: str):
    ref, _dot, number = name.rpartition(".")
    digits = "".join(ch for ch in ref if ch.isdigit())
    return ("".join(ch for ch in ref if not ch.isdigit()), int(digits) if digits else 0, ref,
            int(number) if number.isdigit() else 10 ** 9, number)


def _shape_on(item, layer: str):
    """The copper of a pad, track or via on a layer (None when it has none there); zone pieces are left out."""
    if isinstance(item, tuple):
        return None
    if hasattr(item, "copper_layers"):                     # a pad
        return item.polygon(layer) if layer in item.copper_layers else None
    if hasattr(item, "drill") and hasattr(item, "size"):   # a via
        return item.shape if layer in item.layers else None
    return item.shape if getattr(item, "layer", None) == layer else None


def _tree(groups: Sequence[Tuple[list, list]]) -> List[Tuple[Tuple[int, object], Tuple[int, object]]]:
    """The shortest tree over the groups (|dx| + |dy| between their nearest pads): [((group, pad), (group, pad))]."""
    points = [np.array([pad.pos for pad in members], dtype=float) for members, _items in groups]
    left = list(range(1, len(groups)))
    best = {other: _nearest(points[0], points[other]) + (0,) for other in left}
    edges = []
    while left:
        other = min(left, key=lambda item: (best[item][0], item))
        _distance, index_a, index_b, source = best[other]
        edges.append(((source, groups[source][0][index_a]), (other, groups[other][0][index_b])))
        left.remove(other)
        for rest in left:
            found = _nearest(points[other], points[rest])
            if found[0] < best[rest][0]:
                best[rest] = found + (other,)
    return edges


def _nearest(points_a: np.ndarray, points_b: np.ndarray) -> Tuple[float, int, int]:
    distance = np.abs(points_a[:, None, 0] - points_b[None, :, 0]) + np.abs(points_a[:, None, 1] - points_b[None, :, 1])
    flat = int(np.argmin(distance))
    index_a, index_b = divmod(flat, distance.shape[1])
    return float(distance[index_a, index_b]), index_a, index_b


def e21_items(result: dict) -> List[dict]:
    """The items of check E21 (ACCEPTANCE.md section 6: "pad that needs a layer change or an escape - legal via
    site within 1.6 mm or free escape lane - yes / no") from an escape.json, in the item format of check.json."""
    items = []
    for entry in result.get("pads") or []:
        if entry["ok"]:
            how = "escape lane on " + entry["layer"] if entry["escape_lane"] else \
                f"via site {entry['via_site_distance_mm']} mm away at ({entry['via_site'][0]}, {entry['via_site'][1]})"
        else:
            far = f"; the nearest via site is {entry['via_site_distance_mm']} mm away" if entry["via_site"] else "; no via site"
            hemmed = ", ".join(entry["hemmed_by"]) or "nothing named"
            how = f"{entry['free_copper_mm2']} mm2 free on {entry['layer']}, hemmed by {hemmed}{far}"
        items.append({"item": entry["pad"], "value": "yes" if entry["ok"] else "no", "limit": "yes",
                      "unit": "via site within 1.6 mm or escape lane", "pass": bool(entry["ok"]),
                      "note": f"{entry['net']}: {how}", "net": entry["net"], "at": entry["at"]})
    return items


def check(board, classes: Optional[dict] = None, rules: Optional[dict] = None, layer_plan: Optional[dict] = None,
          project_rules=None, step: Optional[float] = None, nets: Optional[Iterable[str]] = None,
          supply_regions=True) -> dict:
    """escape.json (swarm/INTERFACES.md 5.7) of a board as it is now; see the module text.
    `rules`: rules.json of the engine, or None (the project's own rules are used - and no via of another net passes
    a supply region then); `project_rules`: the project's pcbx.designrules.Rules when the board was not read from a
    project folder; `step`: the cell of the fields, None = pcbx.route.grid.grid_step(board); `nets`: only these
    nets; `supply_regions`: True / 'refined' (the owner's rule N-023), 'literal' (the rule before it) or False (no
    supply zone is in the way) - the module text, 'Supply zones'."""
    return Escape(board, classes, rules, layer_plan, project_rules=project_rules, step=step, nets=nets,
                  supply_regions=supply_regions).to_dict()
