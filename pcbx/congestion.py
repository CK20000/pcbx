"""
pcbx.congestion - will the nets of this placement find room? An estimate without the router.

    result = pcbx.congestion.estimate(board, classes, rules, layer_plan, cell_mm=1.0)     # a dict, see below
    fields = pcbx.congestion.Congestion(board, classes, rules, layer_plan)                 # the same with the arrays
    fields.utilisation, fields.via_utilisation          # [ny, nx]: demand / capacity of every cell (1.0 = full)

The owner's first objective for a placement is routability: "global-routing congestion with real layer capacity;
unroutable = rejected" (knowledge/preferences.yaml placement.objective_tiers), and the H743 taught which capacity
counts: "the board is via-starved, not track-starved" (sources/FC/H743_FC/ROUTING_LESSONS.md:12). So two resources
are counted per cell of `cell_mm`:

  TRACKS  capacity: how many millimetres of channel a layer leaves on the BORDER between two cells for tracks
          that cross it. What already lies there is drawn on a 0.05 mm raster - pads, tracks, vias, holes, rule
          areas that forbid tracks, the board edge - and grown by clearance + half a track; the free length of the
          border line is its channel, plus half a pitch for every end of a free stretch at an obstacle (a stretch
          L between two obstacles holds floor(L / pitch) + 1 tracks). Only layers the layer plan gives to signals
          count (role signal, signal_no_fast, mixed): planes and power layers carry none. Width and clearance are
          those of rules.json (the commonest signal net's).
          Checked against copper really laid (H743, same placement: channel from `pre_routing`, tracks of
          `routed_61_open`): on the inner layers no border carries more thin tracks than this capacity (0 of 467
          used borders), on the outer layers 18 of 272 do - tracks that run into a pad lying on the border. A
          first model (the narrowest scan line through the whole cell) was exceeded on 110 of 739.
          demand: every net with two or more pads that has no plane of its own is joined by its shortest tree
          (pads that existing copper already joins count as one); each connection is laid on the grid on the
          least loaded way with at most two bends (every such way in the box of its two ends and up to three cells
          outside it); when every such way overfills a border, a way with any number of bends is searched (up to
          ten cells outside the box). All connections are laid twice (the second time each one is taken out and
          laid again, now knowing the others). A connection costs the borders it crosses its track width +
          clearance; a net may only use
          the layers rules.json allows it (`layers_allowed`), a net in a corridor of blocks.json only the
          corridor's layer.
  VIAS    capacity: the places a through via of rules.json fits - clear of copper on EVERY layer, of holes, rule
          areas and the edge -, counted as free area / (via diameter + clearance) squared, at least one where
          anything is free. Supply zones on inner layers (ACCEPTANCE_NOTES.md N-021, `Board.supply_planes`): a
          PLANE (its outlines cover 80 % of the board) lets a through via of another net pass, as a ground plane
          does, and gives its layer no room for tracks; a REGION (every other supply zone) is where the vias of
          its own pads have to land - each region is a pool of sites of its own - and lets a via of ANOTHER net
          pass by the owner's refined rule (HR-SI-08 as of 2026-12-01, ACCEPTANCE_NOTES.md N-023): beside its
          copper, or inside it where copper of the region at least as wide as the width its net's whole current
          needs (rules.json) plus the zone's minimum thickness lies all round the via's antipad - then no neck
          is made and nothing is cut (`pcbx.route.grid.via_passes_region`: the ONE function that decides this -
          for the router, for pcbx.escape through the router's fields, and for this estimate on its raster; it
          can be imported from here too). The copper of a region is the fill KiCad saved; on an input whose
          fills were stripped, its outline less the copper of other nets on that layer grown by the zone's
          clearance and less the rule areas that forbid a pour - what the fill will leave. Without rules.json,
          or for a net it does not name, the width is not known and no via of another net passes that region.
          `supply_regions='literal'` is the rule as it stood before (a region is closed to the vias of every
          other net over its copper plus its clearance: for comparison), `supply_regions=False` the board as
          physics alone sees it (no region at all: what the rule costs, not a judgement of a placement).
          demand: a pad on an outer layer needs a via when its connection does not stay on its own layer: with n
          layers to choose from that is 1 - (1/n) for each connection (ASSUMED: every allowed layer is as likely).
          A pad of a net that lives on a plane (ground, a supply region of the power layer) needs one unless a
          zone of its net touches it on its own layer (its fill; its outline while it is not filled). A pad that is not on the board (its part has no
          place yet) asks for nothing, tracks or vias. Each pad asks the cells within 1.6 mm (ACCEPTANCE
          E21) in proportion to the sites they have; a pad with no site in reach is counted on its own.
          Every expected via also takes channel from every layer: it keeps track centres out of a disc of
          radius r = via radius + clearance + half a track, which covers pi r^2 / 2 / cell of each border of
          its cell on average.

The share of a border in use, with nets of different layer rights: for every set of layers S that some net is
confined to, the load of the nets that must stay inside S against the capacity of S; the largest counts.
The utilisation of a CELL is the fuller of its two left / right borders plus the fuller of its two upper / lower
borders (a layer cannot give its whole width to tracks in both directions). A cell is OVERFULL above 1.0 - or
when its pads ask for more vias than it has sites -, TIGHT above the owner's target
(placement.congestion.usage_target, 0.70). The borders of the two cells a connection ends in are not charged:
how a pad gets out of its own cell is the business of pcbx.escape.

The estimate dict (JSON, `congestion.json` when a stage writes it):

    {"schema": 1, "board": "...", "cell_mm": 1.0, "origin": [x, y], "shape": [ny, nx],
     "track": {"width_mm", "clearance_mm"}, "via": {"diameter", "drill", "pitch_mm"},
     "supply_regions": "refined" | "literal" | "none",          the rule for supply regions the estimate was made under
     "region_widths_mm": {"/5V_BEC on In3.Cu": 2.326 | null},   refined: the width each region has to keep (null: not known)
     "layers": [{"name", "role", "signal": bool, "free_share": 0..1, "supply_planes": [net], "supply_regions": [net]}],
     "nets": {"routed": n, "on_planes": n, "connections": n, "wire_mm": .., "vias": ..},
     "summary": {"cells": n, "overfull": n, "overfull_track": n, "overfull_via": n, "tight": n,
                 "max_utilisation": .., "max_via_utilisation": .., "overflow": .., "via_overflow": ..,
                 "via_sites": n,                             for a via of a net that has no region of its own
                 "via_sites_in_regions": {net: n},           the pool of each region net: sites over its own copper
                 "via_sites_through_regions": {net: n},      refined: of `via_sites`, those inside the copper of a region
                 "pads_without_via_site": n, "cost": ..},
     "overfull": [{"cell": [ix, iy], "x": .., "y": .., "track": u, "via": u}, ...],          worst first
     "pads_without_via_site": ["U502.11", ...],
     "plane_pads_without_via_site": [...]}       of them the pads of a net that lives on a plane or a supply region:
                                                 these need a via for certain, the others only may

`cost` = overflow_weight x (track overflow + via overflow) + via_site_weight x pads without a via site (weights of
preferences.yaml placement.congestion): what a placer compares two placements by.

This is an ESTIMATE: it lays no copper and proves nothing. Whether a pad really has a via site and a way out is
pcbx.escape (the router's exact fields); whether a net can be routed is the router. What it does not see, measured
on the designer's own 8-layer H743 (470 vias) against the same placement without copper: 95 of his vias sit beside
or on a pad of their own net - sites the estimate does not count, it treats every pad as foreign -, and 209 lie
inside the outline of a supply region of another net, where the sufficient condition of N-023 finds 2 sites: his
regions are narrower than the ring their 3 A rails ask for (2.33 mm wide, plus antipad and minimum thickness). The
judge decides such a via on KiCad's fill (the neck against its current); the engine relies on the ring.
"""
from __future__ import annotations

import heapq
import math
from collections import Counter
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np
import shapely
from scipy import ndimage

from . import knowledge
from .route.grid import via_passes_region      # THE rule for a via of another net at a supply region (N-023): one
#                                                function for the router, pcbx.escape and this estimate (B-403)

SCHEMA = 1
FINE_MM = 0.05                 # the raster what lies on the board is drawn on
RASTER_POINTS_MAX = 6.0e6      # per layer; a larger board gets a coarser raster
VIA_REACH_MM = 1.6             # a pad's via site must lie within this (ACCEPTANCE.md E21, LAYOUT_NOTES.md:179)
SIGNAL_ROLES = ("signal", "signal_no_fast", "mixed")
DETOUR_CELLS = 3               # a connection may leave the box of its two ends by this many cells (ASSUMED)
SEARCH_CELLS = 10              # ... and by this many when it has to be searched round an obstacle (ASSUMED)
STEP_COST = 1e-3               # in the search every border costs a little: of equal ways the shorter one
OVERFULL_COST = 1000.0         # a way through an overfull cell is taken only when every other way is overfull too
PASSES = 2
UNCONNECTED_PREFIX = "unconnected-("
FULL = 1.0
BLOCKED = 1e-6                 # mm of channel below which a cell lets nothing through
REGION_RULES = ("refined", "literal")      # how a supply region treats the vias of other nets (see the module text)


class Congestion:
    """The estimate with its arrays. Cells are [iy, ix]; x = origin_x + (ix + 0.5) * cell."""

    def __init__(self, board, classes: Optional[dict], rules: Optional[dict], layer_plan: Optional[dict],
                 cell_mm: float = 1.0, blocks: Optional[dict] = None, limits: Optional[dict] = None,
                 supply_regions=True):
        """`supply_regions`: True (or 'refined') - the owner's rule for supply regions as he refined it on
        2026-12-01 (HR-SI-08, N-023: a via of another net passes a region where a ring of its copper holds);
        'literal' - the rule as it stood before (N-021: a region is closed to every via of another net), for
        comparison; False - no rule for regions at all: the board as physics alone sees it, for measuring what
        the rule costs, not for judging a placement."""
        self.board, self.classes, self.rules = board, classes or {}, rules or {}
        self.plan, self.blocks = layer_plan or {}, blocks or {}
        self.cell = float(cell_mm)
        if supply_regions not in (True, False, None) + REGION_RULES:
            raise ValueError("supply_regions is True / 'refined', 'literal' or False")
        self.with_regions = bool(supply_regions)
        self.region_rule = "literal" if supply_regions == "literal" else ("refined" if supply_regions else "none")
        self._limits(limits or {})
        self._grid()
        self._what_lies_there()
        self._capacity()
        self._demand()
        self._route()
        self._judge()

    # ------------------------------------------------------------------ numbers
    def _limits(self, own: dict) -> None:
        kb = knowledge.load()
        manufacturing = kb.pref["manufacturing"]
        profile = manufacturing["profiles"].get(self.rules.get("profile") or manufacturing["default_profile"]) or \
            manufacturing["profiles"][manufacturing["default_profile"]]
        design = profile["design_min"]
        nets = self.rules.get("nets") or {}
        signal = [entry for entry in nets.values() if entry.get("class") not in ("gnd", "power_rail", "high_current",
                                                                                "switch_node")] or list(nets.values())
        widths = Counter(round(min((entry.get("width_mm") or {"": design["track_nominal_mm"]}).values()), 4) for entry in signal)
        clearances = Counter(round(float(entry.get("clearance_mm") or design["clearance_mm"]), 4) for entry in signal)
        vias = Counter((round(float((entry.get("via") or {}).get("diameter") or design["via_diameter_mm"]), 4),
                        round(float((entry.get("via") or {}).get("drill") or design["via_drill_mm"]), 4)) for entry in signal)

        def commonest(counter: Counter, default):
            return sorted(counter.items(), key=lambda item: (-item[1], item[0]))[0][0] if counter else default
        self.width = float(own.get("track_mm") or commonest(widths, design["track_nominal_mm"]))
        self.clearance = float(own.get("clearance_mm") or commonest(clearances, design["clearance_mm"]))
        self.via_diameter, self.via_drill = commonest(vias, (design["via_diameter_mm"], design["via_drill_mm"]))
        self.hole_to_copper = float(own.get("hole_to_copper_mm") or design["hole_to_copper_mm"])
        self.hole_to_hole = float(own.get("hole_to_hole_mm") or design["hole_to_hole_mm"])
        self.edge = float(own.get("copper_to_edge_mm") or design["copper_to_edge_mm"])
        self.pitch = self.width + self.clearance
        self.via_pitch = self.via_diameter + self.clearance
        congestion = kb.pref["placement"]["congestion"]
        self.usage_target = float(congestion["usage_target"])
        self.overflow_weight = float(congestion["overflow_weight"])
        self.via_site_weight = float(congestion["via_site_weight"])

    def _grid(self) -> None:
        x0, y0, x1, y1 = self.board.bounds()
        cell = self.cell
        self.x0, self.y0 = math.floor(x0 / cell + 1e-9) * cell, math.floor(y0 / cell + 1e-9) * cell
        self.nx = max(1, math.ceil((x1 - self.x0) / cell - 1e-9))
        self.ny = max(1, math.ceil((y1 - self.y0) / cell - 1e-9))
        # the raster: 0.05 mm, coarser on a very large board (never more than about six million points a layer)
        wanted = max(FINE_MM, math.sqrt(self.nx * self.ny * cell * cell / RASTER_POINTS_MAX))
        self.fine = max(4, int(math.floor(cell / wanted + 1e-9)))
        self.step = cell / self.fine
        self.xs = self.x0 + (np.arange(self.nx * self.fine) + 0.5) * self.step
        self.ys = self.y0 + (np.arange(self.ny * self.fine) + 0.5) * self.step
        self.layers = list(self.board.copper_layers)
        planned = {layer.get("name"): layer for layer in self.plan.get("layers") or []}
        self.role = {name: (planned.get(name) or {}).get("role") or "signal" for name in self.layers}
        self.signal = [self.role[name] in SIGNAL_ROLES for name in self.layers]
        # supply zones on inner layers (ACCEPTANCE_NOTES.md N-021): a PLANE (outlines over 80 % of the board) takes
        # the layer's tracks but lets a through via of another net pass; a REGION (every other supply zone) takes
        # the via sites of every other net over its copper
        supply = set(self.classes.get("supply_nets") or [])
        supply |= {net for net, entry in (self.classes.get("nets") or {}).items()
                   if isinstance(entry, dict) and entry.get("class") in ("power_rail", "high_current")}
        self.supply_planes: Dict[str, List[str]] = {}
        self.regions: List[Tuple[int, str, object]] = []          # (layer number, net, zone)
        for number, name in enumerate(self.layers[1:-1], 1):
            known = (planned.get(name) or {}).get("supply_planes")
            planes = list(known) if known is not None else self.board.supply_planes(name, supply)
            self.supply_planes[name] = planes
            if planes:
                self.signal[number] = False
            for zone in self.board.copper_zones:
                if self.with_regions and zone.net in supply and zone.net not in planes and name in zone.layers:
                    self.regions.append((number, zone.net, zone))
        self.region_nets = sorted({net for _number, net, _zone in self.regions})

    def _placed(self, pad) -> bool:
        x, y = pad.pos
        if not (self.x0 <= x < self.x0 + self.nx * self.cell and self.y0 <= y < self.y0 + self.ny * self.cell):
            return False
        ix, iy = self.cell_of(x, y)
        return bool(self.on_board[iy, ix])

    def cell_of(self, x: float, y: float) -> Tuple[int, int]:
        """(ix, iy) of the cell a point lies in (clipped to the grid)."""
        return (min(max(int((x - self.x0) // self.cell), 0), self.nx - 1),
                min(max(int((y - self.y0) // self.cell), 0), self.ny - 1))

    # ------------------------------------------------------------------ what lies there
    def _paint(self, mask: np.ndarray, shape) -> None:
        """Set the raster points that lie in a shape."""
        if shape is None or shape.is_empty:
            return
        x0, y0, x1, y1 = shape.bounds
        ix0 = max(int(math.floor((x0 - self.x0) / self.step)), 0)
        ix1 = min(int(math.ceil((x1 - self.x0) / self.step)), mask.shape[1])
        iy0 = max(int(math.floor((y0 - self.y0) / self.step)), 0)
        iy1 = min(int(math.ceil((y1 - self.y0) / self.step)), mask.shape[0])
        if ix1 <= ix0 or iy1 <= iy0:
            return
        gx, gy = np.meshgrid(self.xs[ix0:ix1], self.ys[iy0:iy1])
        mask[iy0:iy1, ix0:ix1] |= shapely.contains_xy(shape, gx, gy)

    def _what_lies_there(self) -> None:
        board = self.board
        size = (self.ny * self.fine, self.nx * self.fine)
        index = {name: number for number, name in enumerate(self.layers)}
        copper = np.zeros((len(self.layers),) + size, dtype=bool)
        holes = np.zeros(size, dtype=bool)
        keep_track = np.zeros((len(self.layers),) + size, dtype=bool)
        keep_via = np.zeros(size, dtype=bool)
        for fp in board.footprints:
            for pad in fp.pads:
                for layer in pad.copper_layers:
                    if layer in index:
                        self._paint(copper[index[layer]], pad.polygon(layer))
                if pad.drill:
                    self._paint(holes, pad.hole())
        for track in board.tracks:
            if track.layer in index:
                self._paint(copper[index[track.layer]], track.shape)
        for via in board.vias:
            for layer in via.layers:
                if layer in index:
                    self._paint(copper[index[layer]], via.shape)
            self._paint(holes, via.hole())
        # copper drawings and text on copper layers are copper too (a board's name written in copper); a drawing
        # of a footprint that was moved in the model is left out: pcbx.board keeps it where the file has it
        from .place.model import copper_texts
        moved = {fp.ref for fp in board.footprints if fp.moved}
        for drawing in list(board.copper_graphics) + copper_texts(board):
            if drawing.get("layer") in index and drawing.get("shape") is not None and drawing.get("owner") not in moved:
                self._paint(copper[index[drawing["layer"]]], drawing["shape"])
        for zone in board.keepouts:
            flags = zone.keepout or {}
            outline = zone.outline
            if flags.get("tracks") == "not_allowed":
                for layer in zone.active_layers:
                    if layer in index:
                        self._paint(keep_track[index[layer]], outline)
            if flags.get("vias") == "not_allowed":
                self._paint(keep_via, outline)
        inside = np.zeros(size, dtype=bool)
        outline = board.outline
        if outline is not None:
            shapely.prepare(outline)
            self._paint(inside, outline)
        else:
            inside[:] = True
        self.inside = inside
        half = self.step / 2.0
        # distances from every raster point: to copper per layer, to a hole, to the outside of the board
        to_hole = ndimage.distance_transform_edt(~holes) * self.step if holes.any() else np.full(size, np.inf)
        # the edge: the raster ends where the board ends, so a rim of "outside" is put round it first
        to_edge = ndimage.distance_transform_edt(np.pad(inside, 1, constant_values=False))[1:-1, 1:-1] * self.step
        reach_track = self.clearance + self.width / 2.0 + half
        reach_via = self.clearance + self.via_diameter / 2.0 + half
        self.free_track = np.zeros((len(self.layers),) + size, dtype=bool)
        via_free = inside & ~keep_via & (to_edge >= self.edge + self.via_diameter / 2.0 + half)
        via_free &= to_hole >= max(self.hole_to_hole + self.via_drill / 2.0, self.hole_to_copper + self.via_diameter / 2.0) + half
        for number in range(len(self.layers)):
            to_copper = ndimage.distance_transform_edt(~copper[number]) * self.step if copper[number].any() \
                else np.full(size, np.inf)
            via_free &= to_copper >= reach_via
            if self.signal[number]:
                self.free_track[number] = (inside & ~keep_track[number] & (to_copper >= reach_track) &
                                           (to_hole >= self.hole_to_copper + self.width / 2.0 + half) &
                                           (to_edge >= self.edge + self.width / 2.0 + half))
        # supply regions: their copper (the fill; the outline while there is no fill) is the only place for the vias
        # of their own net. For the vias of every other net - 'literal': closed with the zone's clearance and the
        # land of a via round it; 'refined' (N-023): open beside the copper and inside it where the ring holds
        self.via_free_of: Dict[str, np.ndarray] = {}
        self.via_free_through: Dict[str, np.ndarray] = {}     # refined rule: the sites of OTHER nets inside a region
        self.region_widths: Dict[Tuple[str, str], Optional[float]] = {}     # (net, layer) -> the width its current needs
        if self.regions:
            copper_of = {net: np.zeros(size, dtype=bool) for net in self.region_nets}
            closed_by = {net: np.zeros(size, dtype=bool) for net in self.region_nets}
            through = {net: np.zeros(size, dtype=bool) for net in self.region_nets}
            for number, net, zone in self.regions:
                name = self.layers[number]
                shape = zone.fill(name)
                filled = shape is not None and not shape.is_empty
                if not filled:
                    shape = zone.outline
                if shape is None or shape.is_empty:
                    continue
                shapely.prepare(shape)
                drawn = np.zeros(size, dtype=bool)
                self._paint(drawn, shape)
                if not drawn.any():
                    continue
                copper_of[net] |= drawn
                outside = ndimage.distance_transform_edt(~drawn) * self.step
                if self.region_rule == "literal":
                    reach = float(zone.clearance or self.clearance) + self.via_diameter / 2.0 + half
                    closed_by[net] |= outside < reach
                    continue
                # the copper the ring is measured in: the saved fill, or what the fill will leave of the outline;
                # its depth is taken one raster step short (the edge lies between two points: the careful side)
                solid = drawn if filled else drawn & ~self._holes_of_the_fill(number, net, zone, copper[number], size)
                depth = np.maximum(ndimage.distance_transform_edt(solid) - 1.0, 0.0) * self.step
                antipad = self.via_diameter / 2.0 + max(float(zone.clearance or 0.0), self.clearance) + half
                width = self._region_width(net, name)
                self.region_widths[(net, name)] = width
                passes = via_passes_region(outside, depth, antipad, width, float(zone.min_thickness or 0.0))
                closed_by[net] |= ~passes
                through[net] |= passes & drawn
            everywhere = via_free.copy()
            for net in self.region_nets:
                others = np.zeros(size, dtype=bool)
                for other in self.region_nets:
                    if other != net:
                        others |= closed_by[other]
                self.via_free_of[net] = everywhere & copper_of[net] & ~others
                if self.region_rule == "refined":
                    # a site inside this region that every zone of its net lets pass and no other region closes
                    self.via_free_through[net] = everywhere & through[net] & ~closed_by[net] & ~others
                via_free = via_free & ~closed_by[net]
        self.via_free = via_free
        self.on_board = inside.reshape(self.ny, self.fine, self.nx, self.fine).any(axis=(1, 3))

    def _region_width(self, net: str, layer: str) -> Optional[float]:
        """The width (mm) the whole current of a region's net needs on a layer: rules.json `width_mm` (the trunk as
        laid), never below `width_min_mm` - the same reading as pcbx.route.grid.Fields._region_width. None when
        rules.json does not have it: the width is not known, and no via of another net passes the region. (For
        a net that rules.json does not name the router's fields take the track width of the project's own rules;
        the estimate has no project rules and stays on the careful side.)"""
        entry = (self.rules.get("nets") or {}).get(net) or {}
        value = max(float((entry.get("width_mm") or {}).get(layer) or 0.0),
                    float((entry.get("width_min_mm") or {}).get(layer) or 0.0))
        return value if value > 0.0 else None

    def _holes_of_the_fill(self, number: int, net: str, zone, copper_there: np.ndarray, size) -> np.ndarray:
        """Where KiCad's fill will leave NO copper of a region that has no saved fill yet (the benchmark inputs come
        without fills): round the copper of other nets on its layer, by the larger of the zone's clearance and the
        clearance of the rules, and in the rule areas that forbid a pour there. Copper of the region's own net
        (its through-hole pads, its vias) is part of the region."""
        name = self.layers[number]
        own = np.zeros(size, dtype=bool)
        for fp in self.board.footprints:
            for pad in fp.pads:
                if pad.net == net and name in pad.copper_layers:
                    self._paint(own, pad.polygon(name))
        for via in self.board.vias:
            if via.net == net and name in via.layers:
                self._paint(own, via.shape)
        for track in self.board.tracks:
            if track.net == net and track.layer == name:
                self._paint(own, track.shape)
        foreign = copper_there & ~own
        holes = np.zeros(size, dtype=bool)
        if foreign.any():
            clear = max(float(zone.clearance or 0.0), self.clearance) + self.step / 2.0
            holes |= ndimage.distance_transform_edt(~foreign) * self.step < clear
        for area in self.board.keepouts:
            if (area.keepout or {}).get("copperpour") == "not_allowed" and name in area.active_layers:
                self._paint(holes, area.outline)
        return holes

    # ------------------------------------------------------------------ capacity
    def _capacity(self) -> None:
        """What the borders between the cells let through, per layer, in mm of channel:
        border_x[layer, iy, ix] - the border between cell (ix, iy) and (ix + 1, iy), crossed by a track that runs
        left - right; border_y[layer, iy, ix] - between (ix, iy) and (ix, iy + 1). The last column / row is 0."""
        ny, nx, fine = self.ny, self.nx, self.fine
        layers = len(self.layers)
        self.border_x = np.zeros((layers, ny, nx))
        self.border_y = np.zeros((layers, ny, nx))
        closed = 0.5 * self.pitch                          # a free stretch of length L between two obstacles holds
        #                                                    floor(L / pitch) + 1 tracks: half a pitch per closed end
        for number in range(layers):
            free = self.free_track[number]
            if not free.any():
                continue
            if nx > 1:                                     # the raster columns on both sides of a border x = const
                left, right = free[:, fine - 1::fine][:, :nx - 1], free[:, fine::fine][:, :nx - 1]
                line = left & right
                ends = np.zeros(line.shape)
                ends[1:, :] += line[1:, :] & ~line[:-1, :]
                ends[:-1, :] += line[:-1, :] & ~line[1:, :]
                self.border_x[number][:, :nx - 1] = (line * self.step + ends * closed).reshape(ny, fine, nx - 1).sum(axis=1)
            if ny > 1:
                upper, lower = free[fine - 1::fine, :][:ny - 1, :], free[fine::fine, :][:ny - 1, :]
                line = upper & lower
                ends = np.zeros(line.shape)
                ends[:, 1:] += line[:, 1:] & ~line[:, :-1]
                ends[:, :-1] += line[:, :-1] & ~line[:, 1:]
                self.border_y[number][:ny - 1, :] = (line * self.step + ends * closed).reshape(ny - 1, nx, fine).sum(axis=2)
        self.via_capacity = self._sites(self.via_free)
        self.via_capacity_of = {net: self._sites(free) for net, free in self.via_free_of.items()}
        self.via_capacity_through = {net: self._sites(free) for net, free in self.via_free_through.items()}

    def _sites(self, free: np.ndarray) -> np.ndarray:
        """Via sites per cell: free area / via pitch squared, at least one where anything is free."""
        ny, nx, fine = self.ny, self.nx, self.fine
        area = free.reshape(ny, fine, nx, fine).sum(axis=(1, 3)) * self.step * self.step
        return np.where(area > 0, np.maximum(area / (self.via_pitch ** 2), 1.0), 0.0)

    # ------------------------------------------------------------------ demand
    def _plane_nets(self) -> set:
        """Nets that live on a plane or a supply region: their pads go there by a via, no track joins them."""
        nets = set()
        ground = set(self.classes.get("ground_nets") or [])
        ground |= {net for net, entry in (self.classes.get("nets") or {}).items()
                   if isinstance(entry, dict) and entry.get("class") == "gnd"}
        for layer in self.plan.get("layers") or []:
            if layer.get("role") == "gnd_plane":
                nets |= ground
            if layer.get("role") in ("power_regions", "mixed"):
                nets |= set(layer.get("supply_zones") or [])
        if not (self.plan.get("layers") or []):
            signal = {name for name, yes in zip(self.layers, self.signal) if yes}
            nets |= {zone.net for zone in self.board.copper_zones if zone.net and not (set(zone.layers) & signal)}
        return nets

    def _components(self, net: str, pads: list) -> List[list]:
        """The pads of a net in groups that are joined already: by copper on the board, or inside a footprint
        (pads of one footprint with the same number are one pin)."""
        board = self.board
        if net not in self._with_copper:
            groups = [[pad] for pad in pads]
        else:
            left = {id(pad): pad for pad in pads}
            groups = []
            for pad in pads:
                if id(pad) not in left:
                    continue
                joined = [item for item in board.connected_items(pad) if id(item) in left]
                for item in joined:
                    left.pop(id(item), None)
                left.pop(id(pad), None)
                groups.append(joined if any(item is pad for item in joined) else joined + [pad])
        pins: Dict[tuple, int] = {}
        merged: List[list] = []
        for group in groups:                         # one pin of a footprint with several pads
            target = None
            for pad in group:
                key = (id(pad.fp), pad.number)
                if key in pins:
                    target = pins[key]
                    break
            if target is None:
                target = len(merged)
                merged.append([])
            merged[target].extend(group)
            for pad in group:
                pins.setdefault((id(pad.fp), pad.number), target)
        return [group for group in merged if group]

    def _demand(self) -> None:
        board, rules = self.board, self.rules.get("nets") or {}
        index = {name: number for number, name in enumerate(self.layers)}
        signal_layers = [name for name, yes in zip(self.layers, self.signal) if yes]
        outer = {self.layers[0], self.layers[-1]} if self.layers else set()
        plane_nets = self._plane_nets()
        corridor_layer = {}
        for corridor in self.blocks.get("corridors") or []:
            for net in corridor.get("nets") or []:
                if corridor.get("layer") in index:
                    corridor_layer.setdefault(net, corridor["layer"])
        # KiCad names the net of a pin that goes nowhere 'unconnected-(...)': nothing to join there. A pad that is
        # not on the board (a part that has no place yet) asks for nothing: nobody knows where it will be
        net_pads = {net: [pad for pad in pads if pad.copper_layers and self._placed(pad)]
                    for net, pads in board.net_pads().items() if not net.startswith(UNCONNECTED_PREFIX)}
        self._with_copper = {track.net for track in board.tracks} | {via.net for via in board.vias} | \
            {zone.net for zone in board.copper_zones}
        self.connections = []            # (length, net, ax, ay, bx, by, cost mm, layer set, pad a, pad b)
        self.sets: List[frozenset] = []
        pad_via: Dict[int, List[float]] = {}        # id(pad) -> the chances that a connection leaves its layer
        pad_of: Dict[int, object] = {}
        pad_pool: Dict[int, str] = {}               # id(pad) -> the supply region its via has to land in
        self.plane_pads = 0
        self.nets_routed = self.nets_on_planes = 0
        fills = {}
        for net in sorted(net_pads):
            pads = net_pads[net]
            if len(pads) < 2:
                continue
            if net in plane_nets:
                self.nets_on_planes += 1
                for pad in pads:
                    layers = set(pad.copper_layers)
                    if len(layers & set(self.layers)) != 1 or not (layers & outer):
                        continue                      # a through-hole pad reaches its plane
                    layer = next(iter(layers & outer))
                    key = (net, layer)
                    if key not in fills:
                        found = []
                        for zone in board.copper_zones:
                            if zone.net == net and layer in zone.layers:
                                fill = zone.fill(layer)       # a zone that is not filled yet: what its outline promises
                                found.append(fill if fill is not None and not fill.is_empty else zone.outline)
                        found = [fill for fill in found if fill is not None and not fill.is_empty]
                        fills[key] = shapely.union_all(found) if found else None
                        if fills[key] is not None:
                            shapely.prepare(fills[key])
                    fill = fills[key]
                    if fill is not None and fill.intersects(pad.polygon(layer)):
                        continue                      # the pour of its own net reaches the pad
                    pad_via[id(pad)] = [1.0]
                    pad_of[id(pad)] = pad
                    if net in self.via_capacity_of:
                        pad_pool[id(pad)] = net
                    self.plane_pads += 1
                continue
            entry = rules.get(net) or {}
            allowed = [name for name in (entry.get("layers_allowed") or signal_layers) if name in signal_layers]
            if net in corridor_layer and corridor_layer[net] in signal_layers:
                allowed = [corridor_layer[net]]
            allowed = allowed or signal_layers
            if not allowed:
                continue
            layer_set = frozenset(index[name] for name in allowed)
            if layer_set not in self.sets:
                self.sets.append(layer_set)
            widths = entry.get("width_mm") or {}
            width = max([float(widths[name]) for name in allowed if name in widths] or [self.width])
            cost = width + float(entry.get("clearance_mm") or self.clearance)
            groups = self._components(net, pads)
            if len(groups) < 2:
                continue
            self.nets_routed += 1
            for pad_a, pad_b in _tree(groups):
                (ax, ay), (bx, by) = pad_a.pos, pad_b.pos
                self.connections.append((abs(ax - bx) + abs(ay - by), net, ax, ay, bx, by, cost, layer_set, pad_a.name, pad_b.name))
                for pad in (pad_a, pad_b):
                    layers = set(pad.copper_layers) & set(self.layers)
                    if len(layers) != 1:
                        continue                      # a through-hole pad is on every layer
                    own = next(iter(layers))
                    stay = (1.0 / len(allowed)) if own in allowed else 0.0
                    pad_via.setdefault(id(pad), []).append(1.0 - stay)
                    pad_of[id(pad)] = pad
        self.connections.sort(key=lambda item: (item[0], item[1], item[8], item[9]))
        self.sets.sort(key=lambda item: (len(item), sorted(item)))
        # the vias: each pad asks the cells within reach in proportion to the sites they have - a pad of a supply
        # region the sites in its region, every other pad the sites outside all regions
        self.via_demand = np.zeros((self.ny, self.nx))
        self.via_demand_of = {net: np.zeros((self.ny, self.nx)) for net in self.via_capacity_of}
        self.no_via_site: List[str] = []
        self.no_via_site_sure: List[str] = []          # of them: pads of a net on a plane - they need their via for certain
        self.vias_wanted = 0.0
        reach = int(math.ceil(VIA_REACH_MM / self.cell))
        for key in sorted(pad_via, key=lambda item: pad_of[item].name):
            pad = pad_of[key]
            stay = 1.0
            for chance in pad_via[key]:
                stay *= 1.0 - chance
            wanted = 1.0 - stay
            if wanted <= 0:
                continue
            self.vias_wanted += wanted
            x, y = pad.pos
            ix, iy = self.cell_of(x, y)
            x_low, x_high = max(ix - reach, 0), min(ix + reach + 1, self.nx)
            y_low, y_high = max(iy - reach, 0), min(iy + reach + 1, self.ny)
            cx = self.x0 + (np.arange(x_low, x_high) + 0.5) * self.cell
            cy = self.y0 + (np.arange(y_low, y_high) + 0.5) * self.cell
            near = np.hypot(cx[None, :] - x, cy[:, None] - y) <= VIA_REACH_MM + self.cell / 2.0
            pool = pad_pool.get(key)
            capacity = self.via_capacity_of[pool] if pool else self.via_capacity
            demand = self.via_demand_of[pool] if pool else self.via_demand
            sites = capacity[y_low:y_high, x_low:x_high] * near
            total = float(sites.sum())
            if total <= 0:
                self.no_via_site.append(pad.name)
                if wanted >= 1.0 - 1e-9:
                    self.no_via_site_sure.append(pad.name)
                demand[iy, ix] += wanted
            else:
                demand[y_low:y_high, x_low:x_high] += wanted * sites / total
        self.via_demand_all = self.via_demand + sum(self.via_demand_of.values(), np.zeros((self.ny, self.nx)))

    # ------------------------------------------------------------------ the connections on the grid
    def _route(self) -> None:
        ny, nx = self.ny, self.nx
        sets = self.sets
        # what a set of layers lets through, less what the expected vias take from every layer: a via keeps track
        # centres out of a disc of radius r = via radius + clearance + half a track; a via somewhere in a cell
        # covers pi r^2 / 2 / cell of each border of that cell on average
        radius = self.via_diameter / 2.0 + self.clearance + self.width / 2.0
        covered = math.pi * radius * radius / 2.0 / self.cell
        vias = self.via_demand_all
        taken_x = np.zeros((ny, nx))
        taken_x[:, :nx - 1] = covered * (vias[:, :nx - 1] + vias[:, 1:])
        taken_y = np.zeros((ny, nx))
        taken_y[:ny - 1, :] = covered * (vias[:ny - 1, :] + vias[1:, :])
        self.set_cap_x = np.zeros((len(sets), ny, nx))
        self.set_cap_y = np.zeros((len(sets), ny, nx))
        for number, layer_set in enumerate(sets):
            for layer in layer_set:
                self.set_cap_x[number] += np.maximum(self.border_x[layer] - taken_x, 0.0)
                self.set_cap_y[number] += np.maximum(self.border_y[layer] - taken_y, 0.0)
        self.use_x = np.zeros((len(sets), ny, nx))         # mm of channel the connections take on each border
        self.use_y = np.zeros((len(sets), ny, nx))
        self.inside_of = [[other for other, candidate in enumerate(sets) if candidate <= layer_set]
                          for layer_set in sets]                     # the sets whose nets must stay inside this one
        number_of = {layer_set: number for number, layer_set in enumerate(sets)}
        chosen: List[Optional[list]] = [None] * len(self.connections)
        self.searched = 0                                  # connections that needed the search round obstacles
        for _round in range(PASSES):
            for position, (_length, _net, ax, ay, bx, by, cost, layer_set, _a, _b) in enumerate(self.connections):
                own = number_of[layer_set]
                if chosen[position] is not None:
                    self._lay(chosen[position], own, -cost)
                a, b = self.cell_of(ax, ay), self.cell_of(bx, by)
                path, price = self._best_way(a, b, own, cost)
                borders = sum(abs(x1 - x0) + abs(y1 - y0) for (x0, y0), (x1, y1) in zip(path[:-1], path[1:]))
                if price > borders:                        # more than a full border each: every simple way overfills
                    found = self._search(a, b, own, cost)  # one - look for a way round
                    if found is not None and found[1] < price - 1e-9:
                        path = found[0]
                        self.searched += _round == PASSES - 1
                chosen[position] = path
                self._lay(path, own, cost)
        self.paths = chosen
        self.wire_mm = float(sum(item[0] for item in self.connections))

    def _share(self, number: int, rows, columns) -> Tuple[np.ndarray, np.ndarray]:
        """(share of the x borders, share of the y borders) in use at [rows, columns], as the nets confined to
        layer set `number` see them: the fullest of the layer sets they are part of."""
        worst_x = worst_y = None
        for outer in range(len(self.sets)):
            if number not in self.inside_of[outer]:
                continue
            load_x = sum(self.use_x[inner][rows, columns] for inner in self.inside_of[outer])
            load_y = sum(self.use_y[inner][rows, columns] for inner in self.inside_of[outer])
            share_x = load_x / np.maximum(self.set_cap_x[outer][rows, columns], BLOCKED)
            share_y = load_y / np.maximum(self.set_cap_y[outer][rows, columns], BLOCKED)
            worst_x = share_x if worst_x is None else np.maximum(worst_x, share_x)
            worst_y = share_y if worst_y is None else np.maximum(worst_y, share_y)
        return worst_x, worst_y

    def _prices(self, a: Tuple[int, int], b: Tuple[int, int], own: int, cost: float, margin: int):
        """(price of the x borders, price of the y borders, x_low, y_low) in the box of the two cells grown by
        `margin` cells. The price of a border is its share in use with this connection on it, OVERFULL_COST times
        more for what goes over the capacity; the borders of the two end cells cost nothing (how a pad leaves its
        own cell is the business of pcbx.escape)."""
        (ax, ay), (bx, by) = a, b
        x_low, x_high = max(min(ax, bx) - margin, 0), min(max(ax, bx) + margin, self.nx - 1)
        y_low, y_high = max(min(ay, by) - margin, 0), min(max(ay, by) + margin, self.ny - 1)
        rows, columns = slice(y_low, y_high + 1), slice(x_low, x_high + 1)
        share_x, share_y = self._share(own, rows, columns)
        price = []
        for share, capacity in ((share_x, self.set_cap_x[own][rows, columns]), (share_y, self.set_cap_y[own][rows, columns])):
            after = share + cost / np.maximum(capacity, BLOCKED)
            price.append(np.minimum(after + OVERFULL_COST * np.maximum(after - FULL, 0.0), 1e9))
        price_x, price_y = price
        for x, y in ((ax - x_low, ay - y_low), (bx - x_low, by - y_low)):         # the four borders of an end cell
            price_x[y, x] = 0.0
            price_y[y, x] = 0.0
            if x > 0:
                price_x[y, x - 1] = 0.0
            if y > 0:
                price_y[y - 1, x] = 0.0
        return price_x, price_y, x_low, y_low

    def _search(self, a: Tuple[int, int], b: Tuple[int, int], own: int, cost: float) -> Optional[Tuple[list, float]]:
        """The cheapest way from cell a to cell b with any number of bends, up to SEARCH_CELLS outside the box of
        the two: (path cell by cell, price). For the connections no simple way serves."""
        price_x, price_y, x_low, y_low = self._prices(a, b, own, cost, SEARCH_CELLS)
        height, width = price_x.shape
        start = (a[0] - x_low, a[1] - y_low)
        goal = (b[0] - x_low, b[1] - y_low)
        best = {start: 0.0}
        come = {}
        heap = [(0.0, 0, start)]
        while heap:
            spent, steps, cell = heapq.heappop(heap)
            if cell == goal:
                break
            if spent > best.get(cell, math.inf) + 1e-12:
                continue
            x, y = cell
            for other, step in (((x + 1, y), price_x[y, x] if x + 1 < width else None),
                                ((x - 1, y), price_x[y, x - 1] if x > 0 else None),
                                ((x, y + 1), price_y[y, x] if y + 1 < height else None),
                                ((x, y - 1), price_y[y - 1, x] if y > 0 else None)):
                if step is None:
                    continue
                total = spent + float(step) + STEP_COST
                if total < best.get(other, math.inf) - 1e-12:
                    best[other] = total
                    come[other] = cell
                    heapq.heappush(heap, (total, steps + 1, other))
        if goal not in come and goal != start:
            return None
        path = [goal]
        while path[-1] != start:
            path.append(come[path[-1]])
        path.reverse()
        price = best[goal] - STEP_COST * (len(path) - 1)
        return [(x + x_low, y + y_low) for x, y in path], price

    def _best_way(self, a: Tuple[int, int], b: Tuple[int, int], own: int, cost: float) -> Tuple[list, float]:
        """(path, price): the least loaded way from cell a to cell b among every path with at most two bends whose
        middle run lies in the box of the two cells or up to DETOUR_CELLS outside it."""
        if a == b:
            return [a, b], 0.0
        price_x, price_y, x_low, y_low = self._prices(a, b, own, cost, DETOUR_CELLS)
        ax, ay, bx, by = a[0] - x_low, a[1] - y_low, b[0] - x_low, b[1] - y_low
        height, width = price_x.shape
        # along_x[y, k]: the borders left of column k in row y; a run from column c to column d costs their difference
        along_x = np.concatenate([np.zeros((height, 1)), np.cumsum(price_x[:, :width - 1], axis=1)], axis=1)
        along_y = np.concatenate([np.zeros((1, width)), np.cumsum(price_y[:height - 1, :], axis=0)], axis=0)
        middle_x, middle_y = np.arange(width), np.arange(height)
        # along the row of a to column m, down column m to the row of b, along it to b
        first = np.abs(along_x[ay, middle_x] - along_x[ay, ax]) + np.abs(along_y[by, middle_x] - along_y[ay, middle_x]) + \
            np.abs(along_x[by, bx] - along_x[by, middle_x])
        # down the column of a to row r, along row r to the column of b, down it to b
        second = np.abs(along_y[middle_y, ax] - along_y[ay, ax]) + np.abs(along_x[middle_y, bx] - along_x[middle_y, ax]) + \
            np.abs(along_y[by, bx] - along_y[middle_y, bx])
        length = np.concatenate([np.abs(middle_x - ax) + np.abs(middle_x - bx) + abs(ay - by),
                                 np.abs(middle_y - ay) + np.abs(middle_y - by) + abs(ax - bx)])
        bends = np.concatenate([(middle_x != ax).astype(int) + (middle_x != bx).astype(int) + int(ay != by),
                                (middle_y != ay).astype(int) + (middle_y != by).astype(int) + int(ax != bx)])
        totals = np.concatenate([first, second])
        order = np.lexsort((np.arange(totals.size), bends, length, np.round(totals, 6)))
        pick = int(order[0])
        if pick < width:
            middle = int(middle_x[pick])
            path = [(ax, ay), (middle, ay), (middle, by), (bx, by)]
        else:
            middle = int(middle_y[pick - width])
            path = [(ax, ay), (ax, middle), (bx, middle), (bx, by)]
        out = []
        for x, y in path:                     # drop the points that repeat (an L has one bend, a straight run none)
            point = (x + x_low, y + y_low)
            if not out or out[-1] != point:
                out.append(point)
        return (out if len(out) > 1 else [out[0], out[0]]), float(totals[pick])

    def _borders(self, path) -> List[Tuple[str, int, int]]:
        """The borders a path crosses, in its order: ('x', iy, ix) between (ix, iy) and (ix + 1, iy); ('y', iy, ix)."""
        out = []
        for (x0, y0), (x1, y1) in zip(path[:-1], path[1:]):
            if y0 == y1:
                step = 1 if x1 > x0 else -1
                out.extend(("x", y0, min(x, x + step)) for x in range(x0, x1, step))
            else:
                step = 1 if y1 > y0 else -1
                out.extend(("y", min(y, y + step), x0) for y in range(y0, y1, step))
        return out

    def _lay(self, path, own: int, cost: float) -> None:
        borders = self._borders(path)
        for kind, iy, ix in borders[1:-1]:                 # the first and the last border are those of the end cells
            if kind == "x":
                self.use_x[own, iy, ix] += cost
            else:
                self.use_y[own, iy, ix] += cost

    # ------------------------------------------------------------------ the verdict
    def _judge(self) -> None:
        ny, nx = self.ny, self.nx
        share_x, share_y = np.zeros((ny, nx)), np.zeros((ny, nx))
        over_x, over_y = np.zeros((ny, nx)), np.zeros((ny, nx))
        for outer in range(len(self.sets)):
            load_x = sum(self.use_x[inner] for inner in self.inside_of[outer])
            load_y = sum(self.use_y[inner] for inner in self.inside_of[outer])
            share_x = np.maximum(share_x, np.where(load_x > 1e-9, load_x / np.maximum(self.set_cap_x[outer], BLOCKED), 0.0))
            share_y = np.maximum(share_y, np.where(load_y > 1e-9, load_y / np.maximum(self.set_cap_y[outer], BLOCKED), 0.0))
            over_x = np.maximum(over_x, np.where(load_x > 1e-9, load_x - self.set_cap_x[outer], 0.0))
            over_y = np.maximum(over_y, np.where(load_y > 1e-9, load_y - self.set_cap_y[outer], 0.0))
        self.share_x, self.share_y = np.minimum(share_x, 99.0), np.minimum(share_y, 99.0)
        # a cell: the fuller of its two x borders plus the fuller of its two y borders - a layer cannot give its
        # whole width to tracks in both directions
        across = self.share_x.copy()
        across[:, 1:] = np.maximum(across[:, 1:], self.share_x[:, :-1])
        along = self.share_y.copy()
        along[1:, :] = np.maximum(along[1:, :], self.share_y[:-1, :])
        self.utilisation = across + along
        via = np.where(self.via_demand > 1e-9, self.via_demand / np.maximum(self.via_capacity, BLOCKED), 0.0)
        missing = np.maximum(self.via_demand - self.via_capacity, 0.0)
        for net, demand in self.via_demand_of.items():          # the pool of each supply region counts by itself
            capacity = self.via_capacity_of[net]
            via = np.maximum(via, np.where(demand > 1e-9, demand / np.maximum(capacity, BLOCKED), 0.0))
            missing = missing + np.maximum(demand - capacity, 0.0)
        self.via_utilisation = np.minimum(via, 99.0)
        self.overfull_track = (self.utilisation > FULL + 1e-9) & self.on_board
        self.overfull_via = (self.via_utilisation > FULL + 1e-9) & self.on_board
        self.overfull = self.overfull_track | self.overfull_via
        self.tight = ((self.utilisation > self.usage_target) | (self.via_utilisation > self.usage_target)) & self.on_board
        # overflow: the tracks that do not fit through their border, and the vias that have no site
        self.overflow = float((np.maximum(over_x, 0.0).sum() + np.maximum(over_y, 0.0).sum()) / self.pitch)
        self.via_overflow = float(missing[self.on_board].sum())
        self.cost = self.overflow_weight * (self.overflow + self.via_overflow) + self.via_site_weight * len(self.no_via_site)

    def near_overfull(self, x: float, y: float, cells: int = 0) -> bool:
        """Is the cell of (x, y) - or one within `cells` cells of it - overfull?"""
        ix, iy = self.cell_of(x, y)
        return bool(self.overfull[max(iy - cells, 0):iy + cells + 1, max(ix - cells, 0):ix + cells + 1].any())

    def to_dict(self) -> dict:
        cells = []
        for iy, ix in zip(*np.nonzero(self.overfull)):
            cells.append({"cell": [int(ix), int(iy)], "x": round(self.x0 + (ix + 0.5) * self.cell, 3),
                          "y": round(self.y0 + (iy + 0.5) * self.cell, 3),
                          "track": round(float(self.utilisation[iy, ix]), 3),
                          "via": round(float(self.via_utilisation[iy, ix]), 3)})
        cells.sort(key=lambda entry: (-max(entry["track"], entry["via"]), entry["cell"][1], entry["cell"][0]))
        board_cells = int(self.on_board.sum())
        layers = []
        for number, name in enumerate(self.layers):
            free = self.free_track[number]
            layers.append({"name": name, "role": self.role[name], "signal": bool(self.signal[number]),
                           "free_share": round(float(free.sum()) / max(int(self.inside.sum()), 1), 4),
                           "supply_planes": list(self.supply_planes.get(name) or []),
                           "supply_regions": sorted({net for layer, net, _zone in self.regions if layer == number})})
        return {
            "schema": SCHEMA, "board": self.board.path.stem if getattr(self.board, "path", None) else "",
            "cell_mm": self.cell, "origin": [round(self.x0, 4), round(self.y0, 4)], "shape": [self.ny, self.nx],
            "track": {"width_mm": self.width, "clearance_mm": self.clearance},
            "via": {"diameter": self.via_diameter, "drill": self.via_drill, "pitch_mm": round(self.via_pitch, 4)},
            "supply_regions": self.region_rule,           # 'refined' (N-023) | 'literal' (as before) | 'none'
            "region_widths_mm": {f"{net} on {layer}": width for (net, layer), width in sorted(self.region_widths.items())},
            "layers": layers,
            "nets": {"routed": self.nets_routed, "on_planes": self.nets_on_planes, "connections": len(self.connections),
                     "wire_mm": round(self.wire_mm, 2), "vias": round(self.vias_wanted, 2)},
            "summary": {"cells": board_cells, "overfull": int(self.overfull.sum()),
                        "overfull_track": int(self.overfull_track.sum()), "overfull_via": int(self.overfull_via.sum()),
                        "tight": int(self.tight.sum()),
                        "max_utilisation": round(float(self.utilisation[self.on_board].max()) if board_cells else 0.0, 3),
                        "max_via_utilisation": round(float(self.via_utilisation[self.on_board].max()) if board_cells else 0.0, 3),
                        "overflow": round(self.overflow, 3), "via_overflow": round(self.via_overflow, 3),
                        "via_sites": round(float(self.via_capacity[self.on_board].sum()), 1),
                        "via_sites_in_regions": {net: round(float(capacity[self.on_board].sum()), 1)
                                                 for net, capacity in sorted(self.via_capacity_of.items())},
                        "via_sites_through_regions": {net: round(float(capacity[self.on_board].sum()), 1)
                                                      for net, capacity in sorted(self.via_capacity_through.items())},
                        "pads_without_via_site": len(self.no_via_site), "cost": round(self.cost, 2)},
            "overfull": cells, "pads_without_via_site": sorted(self.no_via_site),
            "plane_pads_without_via_site": sorted(self.no_via_site_sure),
        }


def _tree(groups: Sequence[list]) -> List[Tuple[object, object]]:
    """The shortest tree over groups of pads (|dx| + |dy| between the nearest pads of two groups): [(pad, pad)]."""
    points = [np.array([pad.pos for pad in group], dtype=float) for group in groups]
    joined = [0]
    left = list(range(1, len(groups)))
    best = {}
    for other in left:
        best[other] = _nearest(points[0], points[other]) + (0,)
    edges = []
    while left:
        other = min(left, key=lambda item: (best[item][0], item))
        distance, index_a, index_b, source = best[other]
        edges.append((groups[source][index_a], groups[other][index_b]))
        left.remove(other)
        joined.append(other)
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


def estimate(board, classes: Optional[dict], rules: Optional[dict], layer_plan: Optional[dict], cell_mm: float = 1.0,
             blocks: Optional[dict] = None, limits: Optional[dict] = None, supply_regions=True) -> dict:
    """The congestion estimate of a board as it is placed now (swarm/INTERFACES.md section 3); see the module text.
    `blocks`: blocks.json - the nets of a corridor are held to the corridor's layer. `limits`: other values for
    hole_to_copper_mm, hole_to_hole_mm, copper_to_edge_mm, track_mm, clearance_mm than the profile's.
    `supply_regions`: True / 'refined' (the owner's rule N-023), 'literal' (the rule before it), False (none)."""
    return Congestion(board, classes, rules, layer_plan, cell_mm=cell_mm, blocks=blocks, limits=limits,
                      supply_regions=supply_regions).to_dict()
