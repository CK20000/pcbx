"""
pcbx.route.core - the own router's core: one connection at a time, proposed by the search, judged by the exact
check, written as a transaction (task B-301; HR-TOOL-01, HR-TOOL-04, CASE-010, CASE-016, CASE-017).

    router = Router(board, rules, rules_json=None, plan=None, step=None)     step: grid_step(board) - 0.05 mm, coarser on a very large board
    result = router.route_net("/SPI1_SCK")      {"net", "connections", "routed", "open", "tries", "reasons": [...]}
    summary = router.route_all(nets=None, time_left=None)
    removed = rip(board, start_item)            the tracks and vias joined to `start_item` by copper, nothing else

`board` is a pcbx.board.Board of a working COPY, `rules` the pcbx.designrules.Rules of that copy (what KiCad's DRC
will enforce), `rules_json` the result of pcbx.rules.derive (widths per layer, via, allowed layers) and `plan` the
layer plan. Without them every net runs at the project's own width on every layer.

    regions, planes = supply_zones(board, plan)         ACCEPTANCE_NOTES N-021 / N-023 (HR-SI-08), from the layer plan
    grounds = ground_planes(board, plan)                the ground zones on the reference layers of the plan
    rows = plane_losses(planes, result_board)           the area each plane lost to antipads, for report.md
A supply zone on an inner layer is a REGION unless the plan lists its net in `supply_planes` of that layer (a PLANE).
HR-SI-08 as the owner refined it on 2026-12-01 (N-023), as the search knows it (pcbx.route.grid, the module text):
no TRACK of another net in or beside the fill of either, by the zone's own clearance; a VIA of another net passes a
region only where copper of the region as wide as its net's current needs (rules.json) plus the zone's minimum
thickness lies all round its antipad - so no neck is made - and passes a plane, supply or ground, unless its antipad
would join two gaps of the plane (a row of vias that cuts it, N-023f). Every via laid counts for the next one. The
exact check still names every land in or beside a region ("region"): for a via the fields decide (`_zone_problems`),
for a track it stands. The board must come filled for any of this to be seen; KiCad's fill and the judge decide in
the end, and what the judge refuses is taken off (pcbx.route.run).

How a connection is made:
  1. the pads of the net fall into groups that are already joined by copper (Board.connected_items);
  2. the search (pcbx.route.search) finds the cheapest path from the cells of one group to the cells of any other,
     on the fields of pcbx.route.grid, with margin 0;
  3. the path becomes tracks and vias - CANDIDATES, not copper;
  4. pcbx.route.exact checks them. A problem smaller than a grid cell is answered by moving the piece away from
     what it is too close to by exactly the missing distance (a lane exactly one track wide whose centre is not on
     the grid); any other problem closes the cells around it for this net and the search runs again;
  5. only clean candidates are written: Transaction.lay() puts them on the board, commit() into the exact index
     and the fields; rollback() takes the board back to its mark (all or nothing).
A connection that finds no clean path stays open, with the reason.
"""
from __future__ import annotations

import math
import time
from typing import Callable, Dict, List, Optional, Sequence, Tuple

import numpy as np
import shapely

from .exact import Exact
from .grid import CELL_LAYER_BUDGET, GRID_STEP_MM, Fields, grid_step      # grid_step: the cell of the fields (v1: D-148; v2: B-010)
from .ends import mended as mended_ends             # B-325 (switch V2-ROUTE-NO-DANGLING-END): the end piece as KiCad counts it
from .search import find_path, polyline

Pt = Tuple[float, float]
LAYER_COST = {"signal": 1.0, "signal_no_fast": 1.0, "mixed": 2.5, "power_regions": 3.0, "gnd_plane": 6.0}
MAX_TRACK_MM = 3.0            # wider copper is a pour, not a track: the router does not search for it
NO_VIA_COST = 1.0e5           # a via cost from here on means: no via at all (pcbx.route.critical.NO_VIA)
FILL_AS_COPPER_MM2 = 30.0     # ASSUMED: a piece of a net's own zone fill up to this size is an end of a search cell by cell
MAX_NODES = 1_500_000         # cells one search may open before it gives up
NODE_BUDGET = 3_000_000       # cells all searches of one connection may open together
PUSHABLE = ("clearance", "hole_clearance", "copper_edge_clearance")
NO_PATH = "no path: the pads cannot be reached on the allowed layers"      # every search came to the end of what it can reach
GAVE_UP = ("no path: the search gave up after {cells:,} cells - whether the pads can be reached on the allowed layers "
           "is not known")                                                # a search ended at MAX_NODES, or the connection at NODE_BUDGET


def rip(board, start) -> List[object]:
    """Remove the tracks and vias that copper joins to `start` (a pad, track or via) - and nothing else of the net
    (CASE-017: rip-up follows connectivity, never a rectangle). -> the removed items."""
    removed = []
    for item in board.connected_items(start, with_zones=False):
        if type(item).__name__ in ("Track", "Via"):
            board.remove(item)
            removed.append(item)
    return removed


def supply_zones(board, plan: Optional[dict]) -> Tuple[List[object], List[Tuple[object, str]]]:
    """(regions, planes) of a board by its layer plan (ACCEPTANCE_NOTES N-021b, swarm/INTERFACES.md 5.4).
    regions: the zones of supply nets (`supply_nets` of the plan) on an inner layer that are no plane there - their
             fill is hard copper for every other net;
    planes:  (zone, layer) where the plan names the zone's net in `supply_planes` of that inner layer - through vias
             of other nets may pass, tracks of other nets stay out of the fill.
    Without `supply_nets` in the plan (no plan, or one made before N-021) nothing is a region."""
    plan = plan or {}
    supply = set(plan.get("supply_nets") or [])
    layers = list(board.copper_layers)
    inner = set(layers[1:-1])
    plane_nets = {entry["name"]: set(entry.get("supply_planes") or []) for entry in plan.get("layers", [])}
    regions: List[object] = []
    planes: List[Tuple[object, str]] = []
    for zone in board.copper_zones:
        if zone.net not in supply:
            continue
        on_inner = [layer for layer in zone.layers if layer in inner]
        as_plane = [layer for layer in on_inner if zone.net in plane_nets.get(layer, ())]
        planes += [(zone, layer) for layer in as_plane]
        if len(as_plane) < len(on_inner):
            regions.append(zone)
    return regions, planes


def ground_planes(board, plan: Optional[dict]) -> List[Tuple[object, str]]:
    """(zone, layer) of the ground zones on the reference layers of the layer plan (`reference_layers`: the ground
    plane layers) - every zone there whose net is no supply net. A via of another net takes its antipad out of such
    a plane; a row of them may not cut it (ACCEPTANCE_NOTES N-023f / N-023g: a ground plane has to stay a plane)."""
    plan = plan or {}
    reference = set(plan.get("reference_layers") or [])
    supply = set(plan.get("supply_nets") or [])
    if not reference:
        return []
    return [(zone, layer) for zone in board.copper_zones if zone.net and zone.net not in supply
            for layer in zone.layers if layer in reference]


def plane_losses(planes: Sequence[Tuple[object, str]], after_board) -> List[dict]:
    """What the board-wide supply planes lost to the antipads of new vias, for report.md (N-021b): the filled area and
    the pieces of every plane as the router found it (`planes` of supply_zones, from the board KiCad filled before
    routing) and on `after_board` (the result as KiCad filled it).
    -> [{"plane": "+5V @ In2.Cu", "before_mm2", "after_mm2", "lost_mm2", "pieces_before", "pieces_after"}]"""
    after = {zone.uuid: zone for zone in after_board.copper_zones}
    rows = []
    for zone, layer in planes:
        first = zone.fill(layer)
        other = after.get(zone.uuid)
        second = other.fill(layer) if other is not None else None
        areas = [0.0 if fill is None or fill.is_empty else float(fill.area) for fill in (first, second)]
        pieces = [0 if fill is None or fill.is_empty else len(getattr(fill, "geoms", [fill])) for fill in (first, second)]
        rows.append({"plane": f"{zone.net} @ {layer}", "before_mm2": round(areas[0], 2), "after_mm2": round(areas[1], 2),
                     "lost_mm2": round(areas[0] - areas[1], 2), "pieces_before": pieces[0], "pieces_after": pieces[1]})
    return rows


class Transaction:
    """Candidates become copper all together or not at all (CASE-016)."""

    def __init__(self, router: "Router"):
        self.router = router
        self.mark = router.board.mark()
        self.items: List[object] = []
        self.done = False

    def lay(self, candidates: Sequence[dict]) -> List[object]:
        """A track piece is laid ONCE: a candidate that lies exactly on a track of its net that is there already (same
        layer, same two ends, and that track no narrower) is that track - no second object is written on top of
        it. (CHECKER-V, 2026-12-02: a stub that runs to the trunk along an earlier stub of its net repeated its
        pieces - esc_rev1 108 of 560 new tracks, one piece of +BATT eight times; h743_fc 36 of 689; a track of
        15.05 mm of +3V3 four times on public_devobordo. KiCad says nothing about a track on a track; but who takes
        ONE of them off leaves the copper standing, and every count of pieces counts it again.)"""
        board = self.router.board
        there: Optional[dict] = None
        for candidate in candidates:
            if candidate["kind"] == "track":
                if there is None:                             # the tracks of the nets of these candidates, by layer and ends
                    nets = {entry["net"] for entry in candidates if entry["kind"] == "track"}
                    there = {}
                    for track in board.tracks:
                        if track.net in nets and getattr(track, "kind", "") != "arc":
                            key = (track.net, track.layer, _ends(track.start, track.end))
                            there[key] = max(there.get(key, 0.0), float(track.width))
                key = (candidate["net"], candidate["layer"], _ends(candidate["start"], candidate["end"]))
                if there.get(key, 0.0) >= float(candidate["width"]) - 1e-9:
                    continue
                there[key] = float(candidate["width"])
                self.items.append(board.add_track(candidate["net"], candidate["layer"], tuple(candidate["start"]),
                                                  tuple(candidate["end"]), candidate["width"]))
            else:
                self.items.append(board.add_via(candidate["net"], tuple(candidate["at"]), candidate["size"], candidate["drill"],
                                                tuple(candidate["layers"]) if candidate.get("layers") else None))
        return self.items

    def commit(self) -> List[object]:
        router = self.router
        for item in self.items:
            router.exact.add(item)
            if router.connectivity is not None:
                router.connectivity.add(item)
            if type(item).__name__ == "Track":
                router.fields.add_track(item.start, item.end, item.width, item.layer, item.net)
            else:
                router.fields.add_via((item.x, item.y), item.size, item.drill, item.net, item.layer_pair)
        router.laid.extend(self.items)
        for item in self.items:
            router._groups.pop(item.net, None)
        self.done = True
        return self.items

    def rollback(self) -> int:
        """Take the board back to the mark. Only what was not committed is undone."""
        if self.done:
            raise RuntimeError("a committed transaction cannot be rolled back: rip the copper instead")
        undone = self.router.board.undo(self.mark)
        self.items = []
        return undone


class Router:
    def __init__(self, board, rules, rules_json: Optional[dict] = None, plan: Optional[dict] = None, step: Optional[float] = None,
                 in_pad: bool = False, log: Optional[Callable[[str], None]] = None, max_tries: int = 8):
        self.board, self.rules = board, rules
        self.rules_json = rules_json or {"nets": {}}
        self.plan = plan
        self.in_pad = in_pad
        self.log = log or (lambda text: None)
        self.max_tries = max_tries
        self.layers = list(board.copper_layers)
        # v1: bounded by the board's size (CELL_LAYER_BUDGET, memory). v2 (B-010, NO_MEMORY_BOUND): by TIME alone - the cell
        # of the time limit of the run this process works on (pcbx.route.grid.run_limit), 0.05 mm where none stands; the
        # route stage hands the same cell in (pcbx.route.run._cell)
        step = grid_step(board) if step is None else float(step)
        # N-021 / N-023 (HR-SI-08): a supply zone on an inner layer is a region unless the layer plan calls it a plane;
        # what a track and a via of another net may do in either, and in a ground plane: pcbx.route.grid
        self.regions, self.planes = supply_zones(board, plan)
        self.grounds = ground_planes(board, plan)
        self.exact = Exact(board, rules, regions=[zone.uuid for zone in self.regions])
        widest = 0.0
        for entry in self.rules_json["nets"].values():
            widest = max(widest, max(entry["width_mm"].values()) / 2.0 + float(entry.get("clearance_mm") or 0.0))
        # The fields know the distance to the copper of other nets only within their reach. A via is the largest piece
        # the router places: its whole need - land plus clearance - has to lie inside that reach, or every site
        # between the reach and the need looks free, the exact check refuses it, and the next search proposes the site
        # beside it (pic_programmer, 2026-12-01: vias of 1.6 mm with 0.28 mm clearance need 1.08 mm where the reach was
        # 1.0 mm - 27 of its 32 open connections ended on that refusal, eight searches each)
        self._class_nets: Optional[List[str]] = None
        reach = max(min(MAX_TRACK_MM / 2.0 + 0.5, max(1.0, widest + 4 * step)), self._via_need() + 2 * step)
        self.fields = Fields(board, rules, self.exact, step=step, reach=reach,
                             regions=self.regions, planes=self.planes, grounds=self.grounds, rules_json=rules_json)
        self.grid = self.fields.grid
        roles = {entry["name"]: entry for entry in (plan or {}).get("layers", [])}
        self.layer_cost = [LAYER_COST.get(roles.get(name, {}).get("role", "signal"), 1.0) for name in self.layers]
        self.prefer = [{"h": 1, "v": 2}.get(roles.get(name, {}).get("direction", "any"), 0) for name in self.layers]
        self.results: Dict[str, dict] = {}
        self.connectivity = None                          # what KiCad's own fill joins, when the board comes filled
        self.spokes = 0
        self.island_zones: set = set()                    # zones whose isolated fill is kept whole (keep_islands)
        self.islands = 0
        if any(zone.is_filled for zone in board.copper_zones):
            from .connectivity import Connectivity
            self.connectivity = Connectivity(board)
            self._guard_spokes()
        self.guards: List[object] = []                    # objects with problems(net, candidates) -> [problem, ...] (pours)
        self.release: Optional[Callable[[str, str], bool]] = None    # release(pour net, pad name): give the pad its own connection
        self.capacity: Dict[str, float] = {}              # uuid of a laid item -> the current (A) it was sized for
        self.laid: List[object] = []                      # every track and via this router wrote, in order
        self.forced: set = set()                          # cells that are open as an end whatever the fields say (pad centres, own copper)
        self.held: Dict[str, Dict[str, str]] = {}         # net -> {pad name: why this pad is not connected by the router}
        # layers whose pours join nothing for the router (see _components): the layers that carry tracks, when the
        # plan has no ground plane - a two-layer board, a multilayer board with pours only
        self.fragile: set = set()
        if plan is not None and not plan.get("reference_layers"):
            self.fragile = {entry["name"] for entry in plan.get("layers", []) if entry.get("role") in ("signal", "signal_no_fast", "mixed")}
        self.crystals: List[Tuple[object, set]] = []      # (courtyard grown, nets allowed inside) - HR-SI-06, keep_out_crystals()
        self._crystal_masks: Dict[tuple, tuple] = {}
        self.fast_nets: set = set()                       # HR-SI-02, need_reference(): these run over reference copper only
        self._reference_fill: Dict[int, tuple] = {}       # layer -> (cells without ground fill on its reference layer, ring, that layer, its net)
        self._guard_wider: Dict[int, float] = {}          # B-411 (v1's B-369): layer -> how much wider than a fast track its guard is
        self._bare_cache: Dict[tuple, np.ndarray] = {}
        self._groups: Dict[str, List[dict]] = {}          # groups(net) as last computed from the connectivity
        self._fill_cache: Dict[tuple, Dict[Tuple[int, int, int], Pt]] = {}     # the cells of a piece of saved fill (it does not change)

    def _guard_spokes(self) -> None:
        """Two thermal spokes of every pad in a pour of its own net become copper of that net in the fields (not on the
        board): a track of another net keeps its distance and KiCad's next fill still finds them (CASE-041,
        `starved_thermal`). The spokes are read from KiCad's own fill (pcbx.route.backends._thermals)."""
        import shapely
        try:
            from .backends import _thermals
            regions = _thermals.spoke_regions(self.board)
            classes = [float(entry.get("clearance") or 0.0) for entry in getattr(self.rules, "classes", {}).values()]
            guards = _thermals.guards(regions, keep=2, class_clearance=min([value for value in classes if value > 0] or [0.2]))
        except Exception as error:                        # a helper of another module: the router works without it
            self.log(f"thermal spokes are not guarded: {type(error).__name__}: {error}")
            return
        index = self.fields.layer_index
        for guard in guards:
            if guard.get("layer") not in index:
                continue
            start, end = tuple(guard["start"]), tuple(guard["end"])
            geometry = shapely.Point(start) if start == end else shapely.LineString([start, end])
            self.fields.add_extra(geometry, float(guard["width"]) / 2.0, guard["net"], index[guard["layer"]], index[guard["layer"]])
            self.spokes += 1

    # ------------------------------------------------------------------ HR-OUT-03: a fill KiCad calls isolated stays whole
    def keep_islands(self, zone_uuids) -> int:
        """A zone fill that hangs on nothing - KiCad's check of the input calls it `isolated_copper` - is not crossed by
        copper of another net: every such piece of the zones named, up to FILL_AS_COPPER_MM2, becomes copper of its
        net in the fields (not on the board), and tracks and vias of other nets go round it.
        Copper across such a piece parts it, KiCad's check counts every part, and a board with more errors of a type
        than its input is refused (HR-OUT-03). public_rp2040_minimal, 2026-12-02: the pour of +1V1 under U3 touches
        none of its pads on the unrouted board (isolated_copper 1); tracks of +3V3 through it made four pieces, the
        gate took 18 and 9 items off for it and then - nobody left to blame, no accepted board yet - everything the
        critical nets had laid: 40 of 148 connections open instead of 19.
        `zone_uuids`: the zones KiCad's DRC report of the input names under isolated_copper (pcbx.route.run). A piece
        that copper of its own net touches is no island; a larger piece is left to the judge (the inner pours of
        esc_rev1 are isolated 60 times on the input and vias pass them without parting one). -> pieces kept"""
        self.island_zones = {str(uuid) for uuid in zone_uuids or ()}
        if not self.island_zones:
            return 0
        index = self.fields.layer_index
        classes = [float(entry.get("clearance") or 0.0) for entry in getattr(self.rules, "classes", {}).values()]
        least = min([value for value in classes if value > 0] or [0.2])
        pads = self.board.net_pads()
        kept = 0
        for zone in self.board.copper_zones:
            if str(zone.uuid) not in self.island_zones or not zone.net:
                continue
            for layer in zone.layers:
                if layer not in index:
                    continue
                fill = zone.fill(layer)
                if fill is None or fill.is_empty:
                    continue
                own = [pad.polygon(layer) for pad in pads.get(zone.net, []) if layer in pad.copper_layers]
                own += [track.shape for track in self.board.tracks if track.net == zone.net and track.layer == layer]
                own += [via.shape for via in self.board.vias if via.net == zone.net and layer in via.layers]
                own = [shape for shape in own if shape is not None and not shape.is_empty]
                for piece in getattr(fill, "geoms", [fill]):
                    if piece.is_empty or piece.area > FILL_AS_COPPER_MM2:
                        continue
                    if any(shape.distance(piece) < 1e-3 for shape in own):
                        continue                              # copper of its net holds it: no island
                    # the fill keeps the zone's clearance from other copper; the fields give copper the clearance of its
                    # class: the difference is added, so that what goes round the piece does not make it smaller either
                    grow = max(0.0, float(zone.clearance or 0.0) - least)
                    self.fields.add_extra(piece, grow, zone.net, index[layer], index[layer])
                    kept += 1
        self.islands = kept
        return kept

    # ------------------------------------------------------------------ HR-SI-06: no routing under a crystal
    def keep_out_crystals(self, classes: dict) -> int:
        """No track or via of another net inside the courtyard of a crystal or oscillator, grown by 0.2 mm
        (knowledge/hard_rules.yaml HR-SI-06; the judge: pcbx.checker.checks_place.crystal_foreign). The crystal's own
        nets and ground are allowed. The rule names the layers from the part's side down to the first solid ground
        plane; the router keeps every layer free - which plane counts is the judge's measurement, and a through via
        reaches the part's own layer anyway. -> the number of crystals"""
        from .. import knowledge
        try:
            growth = float(knowledge.load().hard_param("HR-SI-06", "courtyard_growth_mm"))
        except Exception:
            growth = 0.2
        ground = set(classes.get("ground_nets") or [])
        self.crystals = []
        for entry in classes.get("crystals") or []:
            try:
                footprint = self.board.fp(entry.get("ref"))
                area = footprint.courtyard() if footprint is not None else None
            except Exception:
                area = None
            if area is None or area.is_empty:
                continue
            self.crystals.append((area.buffer(growth), set(entry.get("nets") or []) | ground | {""}))
        self._crystal_masks.clear()
        return len(self.crystals)

    def _crystal_closed(self, net: str, via_size: float):
        """(cells closed for the centre line of a track, cells closed for the centre of a via) of `net` under the
        crystals it is foreign to - bool [ny, nx] each - or (None, None). The judge measures the centre line of a
        track and the land of a via; one grid step is added (a diagonal step cuts a corner by less than a cell)."""
        foreign = tuple(index for index, (_area, allowed) in enumerate(self.crystals) if net not in allowed)
        if not foreign:
            return None, None
        key = (foreign, round(float(via_size), 3))
        if key not in self._crystal_masks:
            from .grid import rasterise
            step = self.grid.step
            tracks = np.zeros(self.grid.shape, dtype=bool)
            vias = np.zeros(self.grid.shape, dtype=bool)
            for index in foreign:
                area = self.crystals[index][0]
                tracks |= rasterise(area.buffer(step), self.grid)
                vias |= rasterise(area.buffer(via_size / 2.0 + step), self.grid)
            self._crystal_masks[key] = (tracks, vias)
        return self._crystal_masks[key]

    # ------------------------------------------------------------------ HR-SI-02: reference copper under fast nets
    def need_reference(self, classes: dict) -> int:
        """Fast nets (clock_crystal, high_speed, diff_pair) run only where their layer's reference layer of the plan
        has ground copper under them - KiCad's fill of the board as it came - and what is laid stays referenced:
        `guard_reference` closes the reference layer under a fast track for the tracks and vias of other nets.
        The rule allows 0.4 mm per via end plus 1.0 mm (or 10 % of the length) without reference: the pads of the
        net itself are always reachable (a ring of the zone clearance round a through-hole pad has no pour).
        -> the number of fast nets"""
        from .. import classify
        nets = (classes or {}).get("nets", {})
        self.fast_nets = {net for net, record in nets.items() if record.get("class") in classify.FAST}
        ground = set((classes or {}).get("ground_nets") or [])
        self._reference_fill = {}
        self._guard_wider = {}
        roles = {entry["name"]: entry for entry in (self.plan or {}).get("layers", [])}
        index = self.fields.layer_index
        for name in self.layers:
            reference = (roles.get(name) or {}).get("reference")
            if not reference or reference not in index:
                continue
            distance = np.full(self.grid.shape, 1.0e6, dtype=np.float32)       # to the ground fill of the reference layer
            ring, found, area = 0.0, None, 0.0
            for zone in self.board.copper_zones:
                if zone.net in ground and reference in zone.layers:
                    fill = zone.fill(reference)
                    if fill is not None and not fill.is_empty:
                        self.fields._stamp2(distance, fill, 0.0, self.fields.reach)
                        ring = max(ring, float(zone.clearance or 0.0) + float(zone.min_thickness or 0.0) / 2.0)
                        if fill.area > area:
                            found, area = zone.net, fill.area
            if found is not None:                         # a reference layer without any ground fill gives nothing to keep to
                self._reference_fill[index[name]] = (distance > 0.0, ring, index[reference], found)
        self._bare_cache = {}
        return len(self.fast_nets)

    def _unreferenced(self, net: str, halves: Sequence[float], ends: Sequence[Tuple[int, int, int]]):
        """bool [layers, ny, nx]: cells a fast net may not use because no reference copper lies under the full track
        width there - or None for other nets. The surroundings of the net's own ends stay open."""
        if net not in self.fast_nets or not self._reference_fill:
            return None
        closed = np.zeros((len(self.layers),) + self.grid.shape, dtype=bool)
        for layer, (outside, ring, reference, ground) in self._reference_fill.items():
            # the full width over the fill: the cells within half a width of a place without fill are closed as well
            band = int(math.ceil(halves[layer] / self.grid.step))
            key = (layer, band)
            if key not in self._bare_cache:
                from scipy import ndimage
                self._bare_cache[key] = ndimage.binary_dilation(outside, iterations=band) if band > 0 else outside
            # ... as the board is NOW: copper of another net that was laid on the reference layer since KiCad filled it
            # has cut the pour by its clearance (a supply track of this run, a via) - no reference there either
            cut = self.fields.foreign(ground, reference) < ring + halves[layer]
            closed[layer] = self._bare_cache[key] | cut
            reach = int(math.ceil((ring + halves[layer] + 0.15) / self.grid.step))
            for end_layer, iy, ix in ends:
                if end_layer == layer:
                    closed[layer, max(0, iy - reach):iy + reach + 1, max(0, ix - reach):ix + reach + 1] = False
        return closed

    def guard_reference(self, items: Sequence[object]) -> int:
        """What a fast net was laid over stays whole: on the reference layer of each new track the track's own shape
        becomes copper of its net in the fields (not on the board) - a track or a via of another net keeps its
        clearance from it and cannot cut the pour or punch the plane under the track (HR-SI-02). -> pieces guarded
        B-411 (v1's B-369 / L-765), behind the switch V2-GUARD-WIDTH (asked in `_guard_extra`): the guard is as wide as THE
        PLANE's OWN CUT. Copper of another net keeps the clearance of its NET from the guard, but KiCad's fill pulls back
        from that copper by the ZONE's clearance and drops what is narrower than its minimum thickness: a track or via
        that stands at its own clearance beside the guard takes the reference from under the fast track all the same.
        video_4layer (BUILDER-B, 2026-12-06): land 0.445 + 0.2 + 0.1 = 0.745 mm beside the track is allowed, the hole in
        the plane reaches 0.845 mm; automation.route (K-504): a supply track along the guard's rim, 'PH1: 8.39 mm without
        reference where 2.91 mm are allowed', 68 items of 6 fast nets taken off at the first judgement and 87 of 7 nets
        at the last. With the switch the guard's radius is half the track's width + (`ring` - the least clearance a
        class has) - `ring`: the zone's clearance + half its minimum thickness, the number `_unreferenced` holds the
        fast net itself to when it is laid (need_reference)."""
        from .exact import track_geometry
        roles = {entry["name"]: entry for entry in (self.plan or {}).get("layers", [])}
        index = self.fields.layer_index
        count = 0
        for item in items:
            if type(item).__name__ != "Track" or item.net not in self.fast_nets:
                continue
            reference = (roles.get(item.layer) or {}).get("reference")
            if not reference or reference not in index:
                continue
            wider = self._guard_extra(index[item.layer]) if item.layer in index else 0.0
            self.fields.add_extra(track_geometry(tuple(item.start), tuple(item.end)), item.width / 2.0 + wider, item.net,
                                  index[reference], index[reference])
            count += 1
        return count

    def _guard_extra(self, layer: int) -> float:
        """B-411 (v1's B-369; switch V2-GUARD-WIDTH): how much wider than a fast track of `layer` its guard on the
        reference layer is - the plane's own cut (`ring`) less the least clearance a class has (the fields give copper
        the clearance of its class: the difference is added, as `keep_islands` adds it), 0.0 where the ring is no wider
        or the switch is off. The switch is asked once a layer, and only where there is such a difference."""
        found = self._guard_wider.get(layer)
        if found is None:
            record = self._reference_fill.get(layer)
            ring = float(record[1]) if record else 0.0
            classes = [float(entry.get("clearance") or 0.0) for entry in getattr(self.rules, "classes", {}).values()]
            found = max(0.0, ring - min([value for value in classes if value > 0] or [0.2]))
            if found > 0.0:
                from .. import improve
                if not improve.on("V2-GUARD-WIDTH"):
                    found = 0.0
            self._guard_wider[layer] = found
        return found

    # ------------------------------------------------------------------ what a net is routed with
    def parameters(self, net: str) -> dict:
        entry = self.rules_json["nets"].get(net)
        own = self.rules.for_net(net)
        if entry:
            widths = [float(entry["width_mm"][layer]) for layer in self.layers]
            via = (float(entry["via"]["diameter"]), float(entry["via"]["drill"]))
            allowed = [layer for layer in entry.get("layers_allowed") or self.layers if layer in self.layers]
        else:
            widths = [float(self.rules.for_net(net, layer).track_width) for layer in self.layers]
            ring = float(self.rules.board.get("min_via_annular_width") or 0.0)
            via = (max(float(own.via_diameter), round(float(own.via_drill) + 2.0 * ring, 4)), float(own.via_drill))
            allowed = list(self.layers)
        if self._class_nets is None:                      # one net of every net class, and a net of no class
            seen: Dict[str, str] = {}
            for name in self.board.net_pads():
                seen.setdefault(self.rules.net_class(name), name)
            self._class_nets = list(seen.values()) + ["(no net)"]
        clearance = max([float(own.clearance)] + [float(self.rules.clearance(net, other)) for other in self._class_nets if other != net])
        return {"widths": widths, "via": via, "allowed": allowed, "clearance": clearance}

    def _via_need(self) -> float:
        """The largest distance the centre of a via of any net of the board has to keep from the copper of another net:
        its land plus the clearance the net keeps (the largest against any net class), or plus the hole clearance
        where that is more. What the fields must be able to tell (their `reach`)."""
        hole_clearance = float(self.rules.board.get("hole_clearance") or 0.0)
        need = 0.0
        for net, pads in self.board.net_pads().items():
            if net and len(pads) > 1:
                parameters = self.parameters(net)
                need = max(need, float(parameters["via"][0]) / 2.0 + max(float(parameters["clearance"]), hole_clearance))
                one_via = ((self.rules_json["nets"].get(net) or {}).get("via") or {}).get("single")
                if one_via:                                   # C-804 (V2-L728): the search's single via is the larger one
                    need = max(need, float(one_via["diameter"]) / 2.0 + max(float(parameters["clearance"]), hole_clearance))
        return need

    def vias_needed(self, net: str, amps: Optional[float] = None, drill: Optional[float] = None) -> int:
        """How many vias ONE layer change of a conductor of `net` needs for `amps` (None: the net's whole current) by
        rules.json - IPC-2152 on the via barrel (HR-PWR-01; the judge: E11). 1 for a net without a current. The search
        lays single vias: a conductor that needs a group changes layers only where the group is built (a pad joined
        to its plane, pcbx.route.power.join_to_plane); elsewhere it stays on its layer (see route_net).
        `drill` (C-804, v1's B-326; rules.json has `via.single` only with V2-L728): the smallest drill of the vias that
        ARE THERE - where each is at least the single via rules.json names and one such via carries the current, the
        answer is 1 (the judge counts by the smallest drill of a group, E11). Without `drill` the count is the class
        via's, whatever rules.json names beside it: whoever builds a group or lays a via of another size is never told
        1 for a via that is not the single one."""
        entry = self.rules_json["nets"].get(net) or {}
        via = entry.get("via") or {}
        current = entry.get("amps") if amps is None else amps
        if not current or not via:
            return 1
        single = via.get("single") if drill is not None else None
        if single and float(drill) >= float(single["drill"]) - 1e-9 and float(current) <= float(single["amps_per_via"]) + 1e-9:
            return 1
        per_via = float(via.get("amps_per_via") or 0.0)
        if per_via > 0.0:
            return max(1, int(math.ceil(float(current) / per_via - 1e-9)))
        return max(1, int(via.get("count") or 1))

    def single_via(self, net: str, amps: Optional[float] = None) -> Optional[Tuple[float, float]]:
        """C-804 (v1's B-326; rules.json has the key only with V2-L728): the ONE via - (diameter, drill) - that the SEARCH
        lays at a layer change of a conductor of `net` for `amps` (None: the net's whole current), or None. It is there
        where the class via's count for that current is above 1 and the single via rules.json names carries it; not
        for a conductor one class via carries (a stub of a pad that needs little keeps the class via), not for a
        current beyond the single via, not for a net without the key. Asked by the searches alone - `route_net`, the
        trunk and the stubs of pcbx.route.power.route_power_net; `parameters` stays the class via for everybody else
        (a group that is built, the fan-out before the router, the confined route)."""
        entry = self.rules_json["nets"].get(net) or {}
        single = (entry.get("via") or {}).get("single")
        current = entry.get("amps") if amps is None else amps
        if not single or not current or float(current) > float(single["amps_per_via"]) + 1e-9 or self.vias_needed(net, amps) <= 1:
            return None
        return float(single["diameter"]), float(single["drill"])

    def current_behind(self, net: str, here: Sequence[object], there: Sequence[object]) -> Optional[float]:
        """B-327 (switch L-736): the current the judge will read at a layer change that is the ONLY way between two
        pieces of a net - the pads `here` on one side, the pads `there` on the other - by its own rule
        (pcbx.checker.checks_current, N-011): the smaller of the two sums of pad currents on its sides, never above
        the net's current; a pad without an entry in rules.json `pad_amps` counts with the net's current; the pads of
        one part count once, with the largest of them. It is the reading of the net AS IT STANDS: more copper on one
        of the pieces moves it, and `route_net` reads the net again when its connections are laid.
        -> A, or None for a net without a current."""
        entry = self.rules_json["nets"].get(net) or {}
        if not entry.get("amps"):
            return None
        amps = float(entry["amps"])
        of_pads = entry.get("pad_amps") or {}

        def side(pads) -> float:
            parts: Dict[str, float] = {}
            for pad in pads:
                value = min(amps, max(0.0, float(of_pads[pad.name]))) if pad.name in of_pads else amps
                parts[pad.fp.ref] = max(parts.get(pad.fp.ref, 0.0), value)
            return float(sum(parts.values()))
        return min(amps, side(here), side(there))

    # ------------------------------------------------------------------ the copper of a net as groups and cells
    def groups(self, net: str) -> List[dict]:
        """The pads of the net grouped by the copper that already joins them: [{"pads", "items", "zone"}]. On a board
        that came filled, KiCad's fill counts (pcbx.route.connectivity): `zone` says a piece of a pour is in the group."""
        if self.connectivity is not None:
            if net not in self._groups:                    # kept until copper of the net is written
                groups = []
                for component in self._components(net):
                    items = [item for item in component if type(item).__name__ in ("Pad", "Track", "Via")]
                    if items:
                        fills = [item for item in component if isinstance(item, tuple)]
                        groups.append({"pads": [item for item in items if type(item).__name__ == "Pad"], "items": items,
                                       "zone": bool(fills), "fills": fills})
                self._groups[net] = groups
            return self._without_held(net, [dict(group) for group in self._groups[net]])
        pads = [pad for pad in self.board.net_pads().get(net, [])]
        seen, groups = set(), []
        for pad in pads:
            if id(pad) in seen:
                continue
            items = self.board.connected_items(pad, with_zones=False)
            members = [item for item in items if type(item).__name__ == "Pad"]
            for member in members:
                seen.add(id(member))
            seen.add(id(pad))
            groups.append({"pads": members or [pad], "items": items or [pad]})
        return self._without_held(net, groups)

    def _components(self, net: str) -> List[List[object]]:
        """The pieces of copper of a net as the router counts on them: KiCad's (pcbx.route.connectivity) - but the
        fill of a pour on a FRAGILE layer joins nothing (`fragile`: the layers that carry tracks, on a board without a
        ground plane). Such a pour is cut by the tracks laid after it; pads it joined today are open tomorrow
        (HR-OUT-02, CASE-005). What the router joins there, it joins by copper of the net itself."""
        if not self.fragile:
            return self.connectivity.components(net)
        graph = self.connectivity.graph(net)
        item_of = self.connectivity.item
        weak = {key for key in graph if isinstance(item_of(key), tuple) and item_of(key)[2] in self.fragile}
        left = set(graph) - weak
        pieces: List[List[object]] = []
        # B-323: the pieces in the graph's own order - that of the board file (connectivity.graph). `left` is a SET of
        # keys, and the keys of pads, tracks and vias are id(item): `left.pop()` handed the pieces out by memory
        # address, which moves with everything a module holds, run or not. power.py sorts the groups, but what is
        # equal there kept that order, and the search got its ends in it (public_rp2040_minimal.route ended with 18
        # or with 21 open connections by which files lay in the folder; BUILDER-B's trace of 2026-12-02)
        for start in graph:
            if start not in left:
                continue
            left.discard(start)
            members, stack = [start], [start]
            while stack:
                for other in graph[stack.pop()]:
                    if other in left:
                        left.discard(other)
                        members.append(other)
                        stack.append(other)
            items = [item_of(key) for key in members]
            if any(not isinstance(item, tuple) for item in items):       # fill that holds nothing is no piece
                pieces.append(items)
        return pieces

    def _without_held(self, net: str, groups: List[dict]) -> List[dict]:
        """Pads that are held back (`held`: a Kelvin sense line that may only be laid as a pair) are no ends of a
        connection while they stand alone: no search starts from them or arrives at them."""
        held = self.held.get(net)
        if not held:
            return groups
        return [group for group in groups
                if not (group["pads"] and len(group["items"]) == len(group["pads"]) and all(pad.name in held for pad in group["pads"]))]

    def group_of(self, net: str, pad) -> dict:
        """The group (see groups) a pad is in."""
        for group in self.groups(net):
            if any(member is pad for member in group["pads"]):
                return group
        return {"pads": [pad], "items": [pad], "zone": False}

    def cells(self, group: dict) -> Dict[Tuple[int, int, int], Pt]:
        """{(layer, iy, ix): the exact point a track has to end on} for the copper of a group."""
        grid, index = self.grid, self.fields.layer_index
        out: Dict[Tuple[int, int, int], Pt] = {}
        for item in group["items"]:
            kind = type(item).__name__
            if kind == "Pad":
                for layer in item.copper_layers:
                    if layer not in index:
                        continue
                    shape = item.polygon(layer)                # a track that ends anywhere in the pad's copper is joined to it
                    window = None if shape is None or shape.is_empty else grid.window(*shape.bounds)
                    if window is not None:
                        iy0, iy1, ix0, ix1 = window
                        xs, ys = grid.centres(window)
                        inside = shapely.contains_xy(shape, xs, ys)
                        for jy, jx in zip(*np.nonzero(inside)):
                            out.setdefault((index[layer], int(jy) + iy0, int(jx) + ix0), grid.xy(int(jx) + ix0, int(jy) + iy0))
                    ix, iy = grid.cell(*item.pos)
                    if grid.inside(ix, iy):
                        out[(index[layer], iy, ix)] = (float(item.pos[0]), float(item.pos[1]))
                        self.forced.add((index[layer], iy, ix))     # the centre of a pad is always a place to start or end
            elif kind == "Via":
                ix, iy = grid.cell(item.x, item.y)
                if grid.inside(ix, iy):
                    first, last = item.layer_pair or (self.layers[0], self.layers[-1])
                    lo, hi = sorted((index[first], index[last]))
                    for layer in range(lo, hi + 1):
                        out[(layer, iy, ix)] = (float(item.x), float(item.y))
                        self.forced.add((layer, iy, ix))
            elif kind == "Track" and item.layer in index:
                (ax, ay), (bx, by) = item.start, item.end
                count = max(1, int(math.hypot(bx - ax, by - ay) / (grid.step / 2.0)))
                for number in range(count + 1):
                    x, y = ax + (bx - ax) * number / count, ay + (by - ay) * number / count
                    ix, iy = grid.cell(x, y)
                    if grid.inside(ix, iy):
                        out.setdefault((index[item.layer], iy, ix), grid.xy(ix, iy))
                        self.forced.add((index[item.layer], iy, ix))
        for fill in group.get("fills") or ():
            # (a) a small piece of fill of the net's own zones is copper of the group like a pad: a track may start or
            #     end anywhere in it, so none is laid through fill that joins its two ends already (B-313; h743_fc keeps
            #     the designer's local zones: a stub from a pad to a via that the pad's own fill reaches is a second way
            #     beside the fill, and the judge reads a second way at the net's whole current, N-011)
            for key, point in self._fill_cells(fill).items():
                out.setdefault(key, point)
        return out

    def _fill_cells(self, fill: tuple) -> Dict[Tuple[int, int, int], Pt]:
        """The cells of one piece of zone fill ("zone", uuid, layer, piece of pcbx.route.connectivity) - {} for a piece
        above FILL_AS_COPPER_MM2 (a pour or plane is reached through its pads and vias, pcbx.route.power) or on a layer
        whose pours join nothing for the router (`fragile`)."""
        if fill not in self._fill_cache:
            cells: Dict[Tuple[int, int, int], Pt] = {}
            layer = fill[2]
            shape = self.connectivity.shape(fill) if self.connectivity is not None else None
            if shape is not None and not shape.is_empty and layer in self.fields.layer_index and layer not in self.fragile \
                    and shape.area <= FILL_AS_COPPER_MM2:
                window = self.grid.window(*shape.bounds)
                if window is not None:
                    iy0, _iy1, ix0, _ix1 = window
                    xs, ys = self.grid.centres(window)
                    inside = shapely.contains_xy(shape, xs, ys)
                    number = self.fields.layer_index[layer]
                    for jy, jx in zip(*np.nonzero(inside)):
                        cells[(number, int(jy) + iy0, int(jx) + ix0)] = self.grid.xy(int(jx) + ix0, int(jy) + iy0)
            self._fill_cache[fill] = cells
        return self._fill_cache[fill]

    def own_fills(self, net: str, pad) -> List[tuple]:
        """The pieces of zone fill of the net that touch this pad (KiCad's fill, a board that came filled)."""
        if self.connectivity is None:
            return []
        key = self.connectivity.item_id(pad)
        if key is None:
            return []
        graph = self.connectivity.graph(net)
        return [self.connectivity.item(other) for other in graph.get(key, []) if isinstance(self.connectivity.item(other), tuple)]

    # ------------------------------------------------------------------ one connection
    def candidates(self, net: str, path: np.ndarray, anchors: Dict[Tuple[int, int, int], Pt], parameters: dict) -> List[dict]:
        grid = self.grid
        out: List[dict] = []
        first = (int(path[0][0]), int(path[0][1]), int(path[0][2]))
        last = (int(path[-1][0]), int(path[-1][1]), int(path[-1][2]))
        pieces = polyline(path)
        for number, piece in enumerate(pieces):
            if piece[0] == "via":
                _kind, (iy, ix), _from, _to = piece
                out.append({"kind": "via", "net": net, "at": grid.xy(ix, iy), "size": parameters["via"][0], "drill": parameters["via"][1],
                            "layers": (self.layers[0], self.layers[-1])})
                continue
            _kind, layer, corners = piece
            points = [grid.xy(ix, iy) for iy, ix in corners]
            if number == 0 and anchors.get(first) is not None and _apart(anchors[first], points[0]):
                points = _through(points, anchors[first])              # the first run goes through the pad's own centre
            if number == len(pieces) - 1 and anchors.get(last) is not None and _apart(anchors[last], points[-1]):
                points = _through(points[::-1], anchors[last])[::-1]
            for start, end in zip(points, points[1:]):
                if _apart(start, end):
                    out.append({"kind": "track", "net": net, "layer": self.layers[layer], "start": start, "end": end,
                                "width": parameters["widths"][layer]})
        return out

    def _push(self, net: str, candidates: List[dict], problems: List[dict], fixed: Sequence[Pt]) -> Optional[List[dict]]:
        """Move each track that is too close to something away from it by exactly the missing distance; the pieces
        joined to it follow at the shared end. None when a piece cannot move (it ends on a pad, the problem is no
        distance, or it is larger than a cell)."""
        grid, step = self.grid, self.grid.step
        moved = [dict(candidate) for candidate in candidates]
        shifts: Dict[int, Tuple[float, float]] = {}
        waiting: List[dict] = []                               # problems of pieces that cannot move themselves
        for problem in problems:
            index = problem["index"]
            candidate = candidates[index]
            lack = float(problem["limit"]) - float(problem["value"])
            if problem["type"] not in PUSHABLE or candidate["kind"] != "track" or lack > step or problem.get("at") is None:
                return None
            if any(not _apart(point, end) for point in fixed for end in (candidate["start"], candidate["end"])):
                waiting.append(problem)                        # it ends on a pad: it can only follow a neighbour
                continue
            layer = self.fields.layer_index[candidate["layer"]]
            field = {"clearance": self.fields.foreign(net, layer), "hole_clearance": self.fields.foreign_hole(net),
                     "copper_edge_clearance": self.fields.edge}[problem["type"]]
            ix, iy = grid.cell(*problem["at"])
            if not (1 <= ix < grid.nx - 1 and 1 <= iy < grid.ny - 1):
                return None
            gx = float(field[iy, ix + 1]) - float(field[iy, ix - 1])
            gy = float(field[iy + 1, ix]) - float(field[iy - 1, ix])
            (ax, ay), (bx, by) = candidate["start"], candidate["end"]
            length = math.hypot(bx - ax, by - ay)
            if length < 1e-9:
                return None
            nx_, ny_ = -(by - ay) / length, (bx - ax) / length          # the normal of the track; away = the side the field grows on
            side = 1.0 if gx * nx_ + gy * ny_ >= 0 else -1.0
            previous = shifts.get(index, (0.0, 0.0))
            wanted = (side * lack * nx_, side * lack * ny_)
            if abs(previous[0]) + abs(previous[1]) > 0 and previous[0] * wanted[0] + previous[1] * wanted[1] > 0:
                continue                                       # already moving that way: the larger miss decides
            shifts[index] = (previous[0] + wanted[0], previous[1] + wanted[1])
        if not shifts:
            return None
        for problem in waiting:                                # its problem must sit at an end that a moving piece takes along
            candidate = candidates[problem["index"]]
            follows = False
            for key in ("start", "end"):
                if math.hypot(candidate[key][0] - problem["at"][0], candidate[key][1] - problem["at"][1]) > step:
                    continue
                for index in shifts:
                    other = candidates[index]
                    if other["layer"] == candidate["layer"] and (not _apart(other["start"], candidate[key]) or not _apart(other["end"], candidate[key])):
                        follows = True
            if not follows:
                return None
        for index, (dx, dy) in shifts.items():
            old_start, old_end = candidates[index]["start"], candidates[index]["end"]
            new_start = (round(old_start[0] + dx, 6), round(old_start[1] + dy, 6))
            new_end = (round(old_end[0] + dx, 6), round(old_end[1] + dy, 6))
            moved[index]["start"], moved[index]["end"] = new_start, new_end
            for other, candidate in enumerate(candidates):
                if other == index or other in shifts:
                    continue
                if candidate["kind"] == "via":
                    if not _apart(candidate["at"], old_start) or not _apart(candidate["at"], old_end):
                        return None                                # a via does not follow a push
                    continue
                if candidate["layer"] != candidates[index]["layer"]:
                    continue
                for key in ("start", "end"):
                    if not _apart(candidate[key], old_start):
                        moved[other][key] = new_start
                    elif not _apart(candidate[key], old_end):
                        moved[other][key] = new_end
        return moved

    def connect(self, net: str, sources: Dict[Tuple[int, int, int], Pt], targets: Dict[Tuple[int, int, int], Pt], parameters: dict,
                closed: Optional[np.ndarray] = None, via_cost: float = 24.0, _released: bool = False) -> dict:
        """One connection from the cells of `sources` to the cells of `targets`. -> {"ok", "items" | "reason", "tries"}
        `closed`: bool [layers, ny, nx] of cells this connection may not use (besides what the fields say).
        A target cell on a layer the net may not use is still a place to arrive at - by a via: that is how a pad is
        joined to a plane."""
        fields, step = self.fields, self.grid.step
        halves = [width / 2.0 for width in parameters["widths"]]
        usable = [width for name, width in zip(self.layers, parameters["widths"]) if name in parameters["allowed"]]
        if usable and min(usable) > MAX_TRACK_MM:
            return {"ok": False, "tries": 0, "reason": f"needs {min(usable):g} mm of copper: wider than a track can be (more than "
                                                       f"{MAX_TRACK_MM:g} mm) - a pour of that width, or more layers in parallel"}
        anchors = {**targets, **sources}
        # only the centre of a pad, a via and a place on a laid track are fixed ends; another cell of a pad may move a little
        fixed = [point for key, point in anchors.items() if point is not None and key in self.forced]
        closed = None if closed is None else closed.copy()
        budget = {"expanded": 0}
        reason = NO_PATH
        gave_up = False                                   # a search of this connection ended at its cells, not at the board's
        tries = 0
        no_track, no_via = self._crystal_closed(net, parameters["via"][0]) if self.crystals else (None, None)
        bare = self._unreferenced(net, halves, list(sources) + list(targets)) if self.fast_nets else None
        if bare is not None:                              # HR-SI-02: a fast net runs over reference copper only
            closed = bare if closed is None else (closed | bare)
        for slack in (0.0, step / 2.0):
            passable = fields.passable(net, halves, parameters["clearance"], slack, parameters["allowed"])
            vias = fields.via_ok(net, parameters["via"][0], parameters["via"][1], parameters["clearance"], slack, self.in_pad)
            if via_cost >= NO_VIA_COST:
                vias = np.zeros_like(vias)                # "no via" is a ban, not a price
            if no_track is not None:                      # HR-SI-06: nothing of another net under a crystal
                passable[:, no_track] = 0
                vias[no_via] = 0
            while tries < self.max_tries:
                tries += 1
                if closed is not None:
                    passable = passable & ~closed
                # the other cells of a pad are ends only where the track fits there (a fine-pitch pad: its centre line)
                starts = [key for key, point in sources.items() if point is None or key in self.forced or passable[key]]
                ends = [key for key, point in targets.items() if point is None or key in self.forced or passable[key]]
                if budget["expanded"] > NODE_BUDGET:
                    gave_up = True
                    break
                path = find_path(passable, vias, starts, ends, self.layer_cost, via_cost=via_cost, prefer=self.prefer,
                                 across_cost=0.3, turn_cost=0.4, max_nodes=MAX_NODES, stats=budget)
                if path is None:
                    gave_up = gave_up or bool(budget.get("gave_up"))
                    break
                candidates = self.candidates(net, path, anchors, parameters)
                problems = self._problems(candidates)
                for _round in range(3):                       # a miss smaller than a cell: move by exactly what is missing
                    if not problems:
                        break
                    pushed = self._push(net, candidates, problems, fixed)
                    if pushed is None:
                        break
                    again = self._problems(pushed)
                    if len(again) >= len(problems) and again:
                        break
                    candidates, problems = pushed, again
                if not problems:
                    # B-325 (switch V2-ROUTE-NO-DANGLING-END - asked in pcbx.route.ends, and only where there is something
                    # to mend): an end piece that KiCad would COUNT as dangling although it is joined at both ends is not
                    # laid, or is drawn into the piece before it - where the exact check has nothing against what then
                    # stands. An end that is one cell is a point the run has to end ON (the exit of an area).
                    mended = mended_ends(self, net, candidates, (len(sources) == 1, len(targets) == 1))
                    if mended is not None and not self._problems(mended):
                        candidates = mended
                    transaction = Transaction(self)
                    transaction.lay(candidates)
                    items = transaction.commit()
                    return {"ok": True, "items": items, "tries": tries, "candidates": candidates}
                first = problems[0]
                reason = (f"exact check: {first['type']} against {first['other']} ({first['value']:g} mm, needs {first['limit']:g} mm) "
                          f"at {first['at']}")
                if closed is None:
                    closed = np.zeros(passable.shape, dtype=bool)
                for problem in problems:                      # close the cells around each problem for this net and search again
                    if problem.get("at") is None:
                        continue
                    ix, iy = self.grid.cell(*problem["at"])
                    reach = int(math.ceil((problem.get("close") or (max(halves) + step)) / step))
                    y0, y1 = max(0, iy - reach), min(self.grid.ny, iy + reach + 1)
                    x0, x1 = max(0, ix - reach), min(self.grid.nx, ix + reach + 1)
                    layer = self.fields.layer_index.get(problem.get("layer"))
                    candidate = candidates[problem["index"]]
                    if candidate["kind"] == "via" or layer is None:
                        closed[:, y0:y1, x0:x1] = True
                    else:
                        closed[layer, y0:y1, x0:x1] = True
                for key in list(sources) + list(targets):     # the ends themselves stay open
                    closed[key] = False
                cut = [problem for problem in problems if problem["type"] in ("pour_cut", "pour_squeezed") and problem.get("pad")]
                if cut and self.release is not None and not _released:
                    # CASE-005: the pad in the way gets its own connection first, then this one is tried again (a pad
                    # whose pour would be cut - or left narrower than its current needs, B-313 (e))
                    if all(self.release(problem["other_net"], problem["pad"]) for problem in {p["pad"]: p for p in cut}.values()):
                        again = self.connect(net, sources, targets, parameters, closed=None, via_cost=via_cost, _released=True)
                        again["tries"] += tries
                        return again
        if gave_up and reason == NO_PATH:                 # (the words only: whoever reads the beginning 'no path' reads it as before)
            reason = GAVE_UP.format(cells=budget["expanded"])
        return {"ok": False, "reason": reason, "tries": tries}

    def _problems(self, candidates: List[dict]) -> List[dict]:
        problems = self.exact.check(candidates)
        if self.in_pad:
            problems = [problem for problem in problems if problem["type"] != "via_in_pad"]
        problems = self._zone_problems(candidates, problems)
        if not problems and candidates:                   # clean copper may still cut a pad off its pour (CASE-005)
            for guard in self.guards:
                problems += guard.problems(candidates[0]["net"], candidates)
        return problems

    def _zone_problems(self, candidates: List[dict], problems: List[dict]) -> List[dict]:
        """HR-SI-08 as refined (N-023) for the VIAS of a connection: the exact check names every land in or beside a
        region's fill ("region") - for a via that verdict is replaced by the fields' (pcbx.route.grid.Fields
        .zone_verdict: the ring of copper round the antipad in a region, no joined gaps in a plane), asked for each
        via in the order of the connection with the earlier ones taken as laid. For a track "region" stands."""
        if not self.fields.areas:
            return problems
        vias = [(index, candidate) for index, candidate in enumerate(candidates) if candidate["kind"] == "via"]
        if not vias:
            return problems
        kept = [problem for problem in problems
                if not (problem["type"] == "region" and candidates[problem["index"]]["kind"] == "via")]
        earlier: List[tuple] = []
        clearances: Dict[str, float] = {}
        for index, candidate in vias:
            net = candidate["net"]
            if net not in clearances:
                clearances[net] = float(self.parameters(net)["clearance"])
            said = self.fields.zone_verdict(net, tuple(candidate["at"]), float(candidate["size"]), clearances[net], earlier)
            if said:
                kept.append({"type": "region", "index": index, "other": said, "other_net": None, "other_uuid": None, "layer": None,
                             "value": 0.0, "limit": 0.0, "at": tuple(candidate["at"]),
                             "close": float(candidate["size"]) / 2.0 + self.grid.step})
            earlier.append((tuple(candidate["at"]), float(candidate["size"]), net))
        return kept

    # ------------------------------------------------------------------ a net, all nets
    def route_net(self, net: str, via_cost: float = 24.0, widths: Optional[List[float]] = None) -> dict:
        """Join the groups of a net, the cheapest connection first. `via_cost` in cells (a very large value: no via);
        `widths`: one width per layer instead of the net's own."""
        parameters = self.parameters(net)
        if widths is not None:
            parameters = {**parameters, "widths": list(widths)}
        one_via = self.single_via(net)                       # C-804 (v1's B-326): only where rules.json names one (V2-L728) -
        if one_via is not None:                              # ONE via of that size carries the net's whole current, so a
            parameters = {**parameters, "via": one_via}      # layer change of this search needs no group
        group_of_vias = via_cost < NO_VIA_COST and one_via is None and self.vias_needed(net) > 1
        behind: Optional[float] = None                       # L-736: the via cost for a connection whose current needs ONE via
        if group_of_vias:
            # HR-PWR-01 / E11: a layer change of this net's current needs more than one via and the search lays one -
            # measured on public_motormonster (2026-12-01): 11 to 15 such single vias were refused by the judge and
            # their copper taken off again. The net stays on its layers; what cannot be joined so stays open, logged
            from .. import improve
            if improve.on("L-736"):                          # B-327: asked only where the net's WHOLE current needs a group
                behind = via_cost
            via_cost = NO_VIA_COST
        groups = self.groups(net)
        laid_before = {item.uuid for item in self.laid}
        result = {"net": net, "connections": max(0, len(groups) - 1), "routed": 0, "open": 0, "tries": 0, "reasons": [], "items": []}
        if len(groups) < 2:
            self.results[net] = result
            return result
        groups.sort(key=lambda group: -len(group["items"]))
        tree = self.cells(groups[0])
        rest = [self.cells(group) for group in groups[1:]]
        pads_of_tree = list(groups[0]["pads"])                # (L-736: who stands on which side of a connection)
        pads_of_rest = [list(group["pads"]) for group in groups[1:]]
        while rest:
            targets: Dict[Tuple[int, int, int], Pt] = {}
            owner: Dict[Tuple[int, int, int], int] = {}
            for number, cells in enumerate(rest):
                for key, point in cells.items():
                    targets[key] = point
                    owner[key] = number
            done = self.connect(net, tree, targets, parameters, via_cost=via_cost)
            result["tries"] += done["tries"]
            if behind is not None and not done["ok"] and done["reason"].startswith("no path"):
                # B-327 (L-736): no way on the net's layers. A via on the way to a group is the only way between that
                # group and the rest of the net, and the judge reads it with the smaller of the two sums of pad
                # currents (`current_behind`) - not with the net's whole current. Where ONE via carries that, the
                # search may change layers on the way to THAT group; the others keep their group of vias, as before
                single = set()
                for number in range(len(rest)):
                    others = pads_of_tree + [pad for other, pads in enumerate(pads_of_rest) if other != number for pad in pads]
                    if self.vias_needed(net, self.current_behind(net, pads_of_rest[number], others)) == 1:
                        single.add(number)
                if single:
                    again = self.connect(net, tree, {key: point for key, point in targets.items() if owner[key] in single},
                                         parameters, via_cost=behind)
                    result["tries"] += again["tries"]
                    if again["ok"]:
                        done = again
                        result["for_the_current_behind"] = int(result.get("for_the_current_behind") or 0) + 1
            if not done["ok"]:
                result["open"] += len(rest)
                result["reasons"].append(done["reason"] + (
                    f" - without a layer change: its current needs {self.vias_needed(net)} vias at one and the router lays single vias"
                    if group_of_vias and done["reason"].startswith("no path") else ""))
                break
            result["routed"] += 1
            result["items"] += done["items"]
            reached = None
            for candidate in done.get("candidates") or ():       # the group the new copper ends on (every piece of the way)
                points = [candidate["start"], candidate["end"]] if candidate["kind"] == "track" else [candidate["at"]]
                for point in points:
                    ix, iy = self.grid.cell(*point)
                    for layer in range(len(self.layers)):
                        if (layer, iy, ix) in owner:
                            reached = owner[(layer, iy, ix)]
            new_cells = self.cells({"items": done["items"]})
            tree.update(new_cells)
            if reached is None:
                reached = 0
            tree.update(rest.pop(reached))
            pads_of_tree += pads_of_rest.pop(reached)
        if result["items"] and (self.rules_json["nets"].get(net) or {}).get("amps"):
            # a net with a current: what the judge would read as too small is made right or taken back (HR-PWR-01).
            # (L-736: the reading of a via laid for the current behind it MOVES when more copper comes to hang on its
            # piece - here the net is read again as it stands, with the judge's own graph, and a layer change that has
            # fewer vias than its current needs now goes with its piece; `fit_again` reads it once more at the end)
            from . import power as power_module
            pours = next((guard for guard in self.guards if isinstance(guard, power_module.Pours)), None)
            fitted = power_module.fit_to_the_judge(self, pours, net)
            if fitted["widened"] or fitted["taken_back"]:
                mine = {item.uuid for item in result["items"]}
                result["items"] = [item for item in self.laid if item.net == net and (item.uuid in mine or item.uuid not in laid_before)]
                if fitted["taken_back"]:
                    left = max(0, len(self.groups(net)) - 1)
                    result["open"], result["routed"] = left, max(0, result["connections"] - left)
                    result["reasons"] += fitted["reasons"][:4]
        self.results[net] = result
        self.log(f"route {net}: {result['routed']} of {result['connections']} connections, {result['tries']} searches"
                 + (f"; {result['for_the_current_behind']} with a layer change for the current behind it (L-736)"
                    if result.get("for_the_current_behind") else "")
                 + (f"; open: {result['reasons'][0]}" if result["reasons"] else ""))
        return result

    def route_all(self, nets: Optional[Sequence[str]] = None, time_left: Optional[Callable[[], float]] = None) -> dict:
        """Route the nets (default: every net with two or more pads), short ones first. -> {"nets": {...}, totals}"""
        pads = self.board.net_pads()
        if nets is None:
            nets = [net for net, members in pads.items() if net and len(members) > 1]

        def span(net: str) -> float:
            xs = [pad.pos[0] for pad in pads.get(net, [])]
            ys = [pad.pos[1] for pad in pads.get(net, [])]
            return (max(xs) - min(xs)) + (max(ys) - min(ys)) if xs else 0.0
        started = time.time()
        total = {"connections": 0, "routed": 0, "open": 0}
        for net in sorted(nets, key=lambda name: (span(name), name)):
            if time_left is not None and time_left() <= 0:
                break
            result = self.route_net(net)
            for key in total:
                total[key] += result[key]
        return {"nets": self.results, **total, "seconds": round(time.time() - started, 2)}


def _through(points: List[Pt], anchor: Pt) -> List[Pt]:
    """The polyline with its first run moved sideways so that it starts exactly on `anchor` (the centre of a pad that
    is not on the grid) and keeps its direction: a track leaves a fine-pitch pad along the pad's own centre line. The
    sideways step (less than a cell) is made at the first corner, away from the pad's neighbours."""
    (x0, y0), (x1, y1) = points[0], points[1]
    length = math.hypot(x1 - x0, y1 - y0)
    ox, oy = anchor[0] - x0, anchor[1] - y0
    if length < 1e-9:
        return [anchor] + points
    dx, dy = (x1 - x0) / length, (y1 - y0) / length
    along = ox * dx + oy * dy
    if along >= length - 1e-6:
        return [anchor] + points                           # the pad's centre lies beyond the corner: the short piece
    px, py = ox - along * dx, oy - along * dy
    if math.hypot(px, py) < 1e-6:
        return [anchor] + points[1:]
    corner = (round(x1 + px, 6), round(y1 + py, 6))
    return [anchor, corner] + points[1:]


def _ends(first: Pt, second: Pt) -> tuple:
    """The two ends of a track piece as one key, whichever way round it was drawn (0.1 um)."""
    a = (round(float(first[0]), 4), round(float(first[1]), 4))
    b = (round(float(second[0]), 4), round(float(second[1]), 4))
    return (a, b) if a <= b else (b, a)


def _apart(first: Pt, second: Pt) -> bool:
    return abs(first[0] - second[0]) > 1e-6 or abs(first[1] - second[1]) > 1e-6
