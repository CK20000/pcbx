"""
pcbx.route.power - supply and ground copper of the own router (task B-303; HR-PWR-01, HR-SI-08, CASE-005, CASE-036,
ACCEPTANCE_NOTES N-011 / N-016).

    pours = Pours(router)                       the zones of the board as the router sees them before KiCad fills them
    pours.fill(net, layer)                      bool [ny, nx]: where the zone's copper will be (estimate)
    pours.problems(net, candidates)             a guard for Router.guards: candidates that would cut a pad off its pour
    region = ensure_region(router, pours, net)  a supply region on the power layer of the plan (created when missing)
    result = route_power_net(router, pours, net)        planes first, then the trunk, then the stubs

How a net with a current is laid (N-011: a conductor carries ITS current):
  1. a pad that lies over a pour or plane of its net on another layer is joined to it by a via: the search runs from
     the pad to "any cell of the plane", so it finds the cheapest via site itself. The stub is sized for the pad's
     own current (rules.json pad_amps / width_for), the trunk is the plane;
  2. the pads that carry the net's current and are not on a plane are joined by a TRUNK of the trunk width
     (rules.json width_mm). A pad narrower than the trunk leaves through a neck as wide as the pad, at most 2 mm
     long (N-016 (5));
  3. the other pads are joined one by one by a stub sized for the pad's own current. A stub that carries current
     ends on trunk copper; a 0 A stub may end anywhere on the net.
Nothing is laid narrower than rules.json allows: a connection that finds no room stays open with its reason.

The fill estimate: a cell belongs to a zone's copper when it lies in the zone's outline and is at least the zone
clearance plus half the minimum width away from every other net. KiCad's own fill is the judge (the caller refills
and counts); the estimate decides where a via may reach a plane and whether a route would cut a pad off its pour.
"""
from __future__ import annotations

import contextlib
import math
import time
import types
from typing import Callable, Dict, List, Optional, Sequence, Tuple

import numpy as np
import shapely
from scipy import ndimage
from shapely.ops import unary_union

from .. import improve
from .. import rules as rules_module
from .grid import distance_to, rasterise

Pt = Tuple[float, float]
PLANE_WINDOW_MM = 4.0           # a pad looks for its plane within this distance
NECK_SEARCH_MM = 2.0            # N-016 (5): the neck of a pad is at most this long
NECK_RUN_MAX_MM = 1.9           # HR-MFG-02: a run narrower than the class width stays below 2.0 mm (what is laid: 1.9)
NECK_ROOM_MM2 = 6.0             # a neck ends where at least this much room is free for the trunk (not in a pocket beside the pad)
REGION_WIDTH_MIN_MM = 1.6       # a new supply region is a trunk at least this wide (twice power_regions.neck_min_mm of the preferences)
REGION_WIDTH_MAX_MM = 4.0       # ... and at most this wide
REGION_DROP_MM = 1.5            # the trunk passes within this distance of a pad it serves (the pad's via lands in it)
PIN_FIELD_PADS = 16             # a footprint with this many pads is an IC whose pin field has to stay free for its fan-out
HANGING_BUDGET_S = 180.0        # ASSUMED: the time one net may take to give the pads that hang on a pour their own via
ASK_FIRST_SWITCH = "V2-HANGING-VIA-ASK"   # C-615: a via that needs no stub is searched for only where the fields let one stand
NO_VIA_STANDS = ("no via may stand in the own copper of {pad} - an SMD pad takes none, or a hole or copper of another net is "
                 "too near (the via field was asked: no search was started)")
#                                 (h743_fc, /GND: 168 pads in 97 to 114 s beside a judged run, 2026-12-02)
SQUEEZE_WINDOW_MM = 1.5         # (e): a pour's way to a pad is measured this far round the pad (the judge's rings end at 0.6 mm)
SQUEEZE_REACH_MM = 0.6          # ... and copper of another net counts when it comes this near that window (its clearance)
SQUEEZE_TOLERANCE_MM = 0.005    # narrower than on the saved fill by more than this is narrower (the judge compares with 0.01 mm)
FIT_ROUNDS_BY_BRANCH = 5        # ASSUMED (B-303R): so many more rounds has fit_to_the_judge once it takes copper back by branch
SQUEEZE_SLACK_MM = 3.0          # ASSUMED: a side of several terminals is guarded while the fill that reaches it is no more than
#                                 its current needs plus this (one track or via beside it takes about 1 mm of a ring)
SQUEEZE_MARGIN_MM = 0.01        # ASSUMED (B-303R): copper of another net is grown by this much more where a side is read as
#                                 KiCad will fill it (KiCad draws a clearance outside its arcs; a ring is cut askew)
SQUEEZE_BESIDE_MM = 0.3         # ASSUMED (B-303R): ... and looked at when it comes this much nearer than its clearance (the
#                                 fill beside a cut loses what is thinner than the zone's minimum width - 0.25 mm as a rule)
SQUEEZE_CRUMB_MM2 = 2e-4        # ASSUMED (B-303R): what an opening takes of a fill and is smaller than this is arithmetic
NECK_KEPT_MM = 0.005            # ASSUMED (B-303R): a neck of an input fill counts as narrower when the fill KiCad made has
#                                 this much less at the same place (the judge compares to 0.01 mm: half of it is kept as room)
NECK_RULER_MM = 0.005           # ... and the widest way through the input's fill is searched this exactly (the judge: 0.001 mm)
VIA_GROUP_SWITCH = "V2-VIA-GROUPS"          # B-313: a layer change of a current that needs several vias gets them together
GROUP_SEARCHES = 2              # B-313: a connection whose group found no room is searched once more, off the places where
#                                 ONE via fits and a group does not (alone_sites)
COMPASS = ((1.0, 0.0), (-1.0, 0.0), (0.0, 1.0), (0.0, -1.0), (1.0, 1.0), (1.0, -1.0), (-1.0, 1.0), (-1.0, -1.0))
GROUP_WIDER_MM = (0.6, 1.0)     # B-313: the wider distances a group's vias are tried at, on top of land + hole to hole, where
#                                 the copper of another net's plane or region has to stay between their antipads (give_groups)
GROUP_PAD_GAP_MM = 0.001        # B-313: the hole of a group's via stays this far from every SMD pad that is no tab of its net -
#                                 a gap the board file can hold. The judge counts a hole that TOUCHES a pad as a via in it
#                                 (HR-MFG-03, checks_misc.vias_in_pads; the CHECKER's word of 2026-12-08: a touch is on the pad)
_GROUPS_TRIED = [0]             # B-313: above 0 while an area's round is routed as the ONE MORE TRY with groups (trying())
CROSS = np.array([[0, 1, 0], [1, 1, 1], [0, 1, 0]], dtype=bool)


class Pours:
    def __init__(self, router):
        self.router = router
        self.released: set = set()                        # pads that have a connection of their own: a cut pour does not open them
        self.refused: set = set()                         # (net, pad): a connection of its own was laid, read as the judge reads it, and taken back
        self.zones: Dict[Tuple[str, int], List[object]] = {}
        self._outline: Dict[Tuple[str, int], np.ndarray] = {}
        self._fill: Dict[Tuple[str, int], np.ndarray] = {}
        self._labels: Dict[Tuple[str, int], np.ndarray] = {}
        self.squeeze = Squeeze(router)                    # (e): the pads whose pour may not be made narrower
        self.refresh()

    def refresh(self) -> None:
        """Read the zones of the board again (after a zone was added)."""
        self.zones.clear()
        self._outline.clear()
        index = self.router.fields.layer_index
        for zone in self.router.board.copper_zones:
            if not zone.net or zone.outline is None or zone.outline.is_empty:
                continue
            for layer in zone.layers:
                if layer in index:
                    self.zones.setdefault((zone.net, index[layer]), []).append(zone)
        self.invalidate()
        self.squeeze.invalidate()

    def invalidate(self, own: Optional[str] = None) -> None:
        """The copper changed: the estimates are computed again when asked. `own`: only copper of this net was laid -
        the estimate of its own pours stands (a net's copper takes nothing from the fill of its own zones)."""
        if own is None:
            self._fill.clear()
            self._labels.clear()
        else:
            for cache in (self._fill, self._labels):
                for key in [key for key in cache if key[0] != own]:
                    del cache[key]
        self.squeeze.touch()

    def unrelease(self, net: Optional[str] = None) -> None:
        """Copper was taken back: a pad whose own connection went with it hangs on its pour again, and that pour may
        not be cut round it (esc_rev1, 2026-12-02: 65 pads of GND got a via of their own, the judge's reading took
        113 items back, the pads stayed released - and the gate tracks laid afterwards parted their pour, GND 11 ->
        20 open connections)."""
        if not self.released:
            return
        connectivity = self.router.connectivity
        for name in ([net] if net else self.nets()):
            graph = connectivity.graph(name) if connectivity is not None else None
            for pad in self.router.board.net_pads().get(name, []):
                if pad.name not in self.released:
                    continue
                if graph is not None:
                    key = connectivity.item_id(pad)
                    own = key is not None and any(type(connectivity.item(other)).__name__ in ("Track", "Via")
                                                  for other in graph.get(key, ()))
                else:
                    own = len(self.router.board.connected_items(pad, with_zones=False)) > 1
                if not own:
                    self.released.discard(pad.name)

    def nets(self) -> List[str]:
        return sorted({net for net, _layer in self.zones})

    def layers_of(self, net: str) -> List[int]:
        return sorted(layer for name, layer in self.zones if name == net)

    def need(self, net: str, layer: int) -> float:
        zones = self.zones[(net, layer)]
        return max(float(zone.clearance or 0.0) for zone in zones) + max(float(zone.min_thickness or 0.0) for zone in zones) / 2.0

    def outline(self, net: str, layer: int) -> np.ndarray:
        key = (net, layer)
        if key not in self._outline:
            shapes = [zone.outline for zone in self.zones[key]]
            self._outline[key] = rasterise(unary_union(shapes) if len(shapes) > 1 else shapes[0], self.router.grid)
        return self._outline[key]

    def fill(self, net: str, layer: int, extra: Sequence[dict] = ()) -> np.ndarray:
        """bool [ny, nx]: the estimate of the zone copper of `net` on the layer; `extra`: candidates of other nets
        that are not on the board yet."""
        key = (net, layer)
        if key not in self.zones:
            return np.zeros(self.router.grid.shape, dtype=bool)
        if not extra and key in self._fill:
            return self._fill[key]
        fields, grid = self.router.fields, self.router.grid
        foreign = fields.foreign(net, layer)
        name = fields.layers[layer]
        if extra:
            foreign = foreign.copy()
            for candidate in extra:
                if candidate["net"] == net:
                    continue
                if candidate["kind"] == "track":
                    if candidate["layer"] != name:
                        continue
                    (ax, ay), (bx, by) = candidate["start"], candidate["end"]
                    geometry = shapely.LineString([(ax, ay), (bx, by)]) if (ax, ay) != (bx, by) else shapely.Point(ax, ay)
                    radius = candidate["width"] / 2.0
                else:
                    geometry, radius = shapely.Point(tuple(candidate["at"])), candidate["size"] / 2.0
                minx, miny, maxx, maxy = geometry.bounds
                grow = radius + fields.reach
                window = grid.window(minx - grow, miny - grow, maxx + grow, maxy + grow)
                if window is None:
                    continue
                iy0, iy1, ix0, ix1 = window
                xs, ys = grid.centres(window)
                view = foreign[iy0:iy1, ix0:ix1]
                np.minimum(view, (distance_to(geometry, xs, ys) - radius).astype(np.float32), out=view)
        mask = self.outline(net, layer) & (foreign >= self.need(net, layer) - 1e-6) & fields.inside
        if not extra:
            self._fill[key] = mask
        return mask

    def labels(self, net: str, layer: int, extra: Sequence[dict] = ()) -> np.ndarray:
        key = (net, layer)
        if not extra and key in self._labels:
            return self._labels[key]
        labels, _count = ndimage.label(self.fill(net, layer, extra), structure=CROSS)
        if not extra:
            self._labels[key] = labels
        return labels

    def holders(self, net: str, layer: int) -> List[Tuple[str, Tuple[int, int], Pt]]:
        """(name, (iy, ix), position) of the pads and vias of the net that have copper on the layer."""
        grid, name = self.router.grid, self.router.fields.layers[layer]
        out = []
        for pad in self.router.board.net_pads().get(net, []):
            if name in pad.copper_layers:
                ix, iy = grid.cell(*pad.pos)
                if grid.inside(ix, iy):
                    out.append((pad.name, (iy, ix), (float(pad.pos[0]), float(pad.pos[1]))))
        for via in self.router.board.vias:
            if via.net == net:
                ix, iy = grid.cell(via.x, via.y)
                if grid.inside(ix, iy):
                    out.append((f"via at ({via.x:g}, {via.y:g})", (iy, ix), (float(via.x), float(via.y))))
        return out

    # ------------------------------------------------------------------ the guard (CASE-005)
    def partition(self, net: str, extra: Sequence[dict] = ()) -> Dict[str, int]:
        """{pad name: piece} for the pads of `net` that sit in a pour of the net: two pads have the same piece when the
        pours of the net join them - on one layer, or over several layers through a via or a through-hole pad."""
        grid, fields = self.router.grid, self.router.fields
        layers = self.layers_of(net)
        labels = {layer: self.labels(net, layer, extra) for layer in layers}
        parent: Dict[tuple, tuple] = {}

        def find(node: tuple) -> tuple:
            parent.setdefault(node, node)
            while parent[node] != node:
                parent[node] = parent[parent[node]]
                node = parent[node]
            return node
        where: Dict[str, tuple] = {}
        holders = [(pad.name, pad.pos, set(pad.copper_layers)) for pad in self.router.board.net_pads().get(net, [])]
        holders += [(None, (via.x, via.y), set(fields.layers)) for via in self.router.board.vias if via.net == net]
        holders += [(None, tuple(c["at"]), set(fields.layers)) for c in extra if c["kind"] == "via" and c["net"] == net]
        for name, position, on in holders:
            ix, iy = grid.cell(*position)
            if not grid.inside(ix, iy):
                continue
            nodes = [(layer, int(labels[layer][iy, ix])) for layer in layers if fields.layers[layer] in on and labels[layer][iy, ix]]
            for node in nodes[1:]:
                parent[find(node)] = find(nodes[0])
            if name and nodes:
                where[name] = nodes[0]
        roots: Dict[tuple, int] = {}
        return {name: roots.setdefault(find(node), len(roots)) for name, node in where.items()}

    def problems(self, net: str, candidates: Sequence[dict]) -> List[dict]:
        """Would these candidates of `net` cut a pad of another net off the pour that joins it to other pads of its
        net? -> problems for Router.connect (type "pour_cut"). Pads that have a connection of their own (`released`)
        are not counted."""
        found: List[dict] = []
        fields = self.router.fields
        touched = {fields.layer_index[c["layer"]] for c in candidates if c["kind"] == "track"}
        if any(c["kind"] == "via" for c in candidates):
            touched |= set(range(len(fields.layers)))
        positions = None
        for pour_net in self.nets():
            if pour_net == net or not (set(self.layers_of(pour_net)) & touched):
                continue
            if not self._within(pour_net, candidates):
                continue                                  # no zone of this net where the candidates lie: nothing of it is cut
            own = self.own_copper(pour_net)
            before = {name: piece for name, piece in self.partition(pour_net).items() if name not in self.released and name not in own}
            groups: Dict[int, List[str]] = {}
            for name, piece in before.items():
                groups.setdefault(piece, []).append(name)
            if not any(len(members) > 1 for members in groups.values()):
                continue
            after = self.partition(pour_net, candidates)
            for members in groups.values():
                if len(members) < 2:
                    continue
                now: Dict[object, List[str]] = {}
                for name in members:
                    now.setdefault(after.get(name, ("lost", name)), []).append(name)
                if len(now) < 2:
                    continue
                largest = max(now.values(), key=len)
                if positions is None:
                    positions = {pad.name: (pad, (float(pad.pos[0]), float(pad.pos[1]))) for pads in self.router.board.net_pads().values() for pad in pads}
                for cut in now.values():
                    if cut is largest:
                        continue
                    for name in cut:
                        pad, position = positions[name]
                        layer = next((layer for layer in pad.copper_layers if layer in fields.layer_index
                                      and fields.layer_index[layer] in touched), fields.layers[0])
                        index, at = _nearest(candidates, position, layer)
                        found.append({"type": "pour_cut", "index": index, "at": at, "layer": layer, "value": 0.0, "limit": 0.0,
                                      "other": f"the pour of {pour_net}: {name} would lose it", "other_net": pour_net, "close": 0.8,
                                      "pad": name})
        if not found:                                     # (e): and none that leaves a pad less of its pour than its current needs
            found = self.squeeze.problems(self, net, candidates)
        return found

    def _within(self, pour_net: str, candidates: Sequence[dict]) -> bool:
        """Do the candidates, with the distance a fill of `pour_net` keeps from them, reach into the outline of one of
        its zones on their layer? (Asked before the estimates of that net's fills are made again: on esc_rev1 the
        guard took 0.7 s a question - eight nets with zones on six layers - and most lie nowhere near.)"""
        grid, index = self.router.grid, self.router.fields.layer_index
        layers = self.layers_of(pour_net)
        for candidate in candidates:
            if candidate["kind"] == "track":
                (ax, ay), (bx, by) = candidate["start"], candidate["end"]
                half, on = candidate["width"] / 2.0, [index[candidate["layer"]]]
            else:
                (ax, ay), (bx, by) = candidate["at"], candidate["at"]
                half, on = candidate["size"] / 2.0, layers
            for layer in on:
                if layer not in layers:
                    continue
                grow = half + self.need(pour_net, layer) + grid.step
                window = grid.window(min(ax, bx) - grow, min(ay, by) - grow, max(ax, bx) + grow, max(ay, by) + grow)
                if window is not None and self.outline(pour_net, layer)[window[0]:window[1], window[2]:window[3]].any():
                    return True
        return False

    # ------------------------------------------------------------------ joined by a pour
    def solid_layers(self, net: str) -> List[int]:
        """The layers of the net's pours that the router counts on (not the fragile ones: Router.fragile)."""
        fragile = getattr(self.router, "fragile", set())
        return [layer for layer in self.layers_of(net) if self.router.fields.layers[layer] not in fragile]

    def own_copper(self, net: str) -> set:
        """Names of the pads of `net` that are joined to most of their net by copper of their own (the largest group of
        Router.groups on a board with fragile pours): a pour that is cut does not open them."""
        if not getattr(self.router, "fragile", None):
            return set()
        groups = self.router.groups(net)
        if not groups:
            return set()
        largest = max(groups, key=lambda group: len(group["pads"]))
        return {pad.name for pad in largest["pads"]} if len(largest["pads"]) > 1 else set()

    def merge(self, net: str, groups: List[dict]) -> List[dict]:
        """Groups of pads (Router.groups) whose copper sits in the same piece of a pour of the net are one group."""
        layers = self.solid_layers(net)
        if not layers or len(groups) < 2:
            return groups
        grid, index = self.router.grid, self.router.fields.layer_index
        parent = list(range(len(groups)))

        def find(number: int) -> int:
            while parent[number] != number:
                parent[number] = parent[parent[number]]
                number = parent[number]
            return number
        for layer in layers:
            labels = self.labels(net, layer)
            name = self.router.fields.layers[layer]
            seen: Dict[int, int] = {}
            for number, group in enumerate(groups):
                for item in group["items"]:
                    kind = type(item).__name__
                    if kind == "Pad" and name in item.copper_layers:
                        point = item.pos
                    elif kind == "Via":
                        point = (item.x, item.y)
                    else:
                        continue
                    ix, iy = grid.cell(*point)
                    if not grid.inside(ix, iy):
                        continue
                    label = int(labels[iy, ix])
                    if label:
                        if label in seen:
                            parent[find(number)] = find(seen[label])
                        else:
                            seen[label] = number
        merged: Dict[int, dict] = {}
        for number, group in enumerate(groups):
            root = find(number)
            if root not in merged:
                merged[root] = {"pads": [], "items": [], "fills": [], "zone": False}
            merged[root]["pads"] += group["pads"]
            merged[root]["items"] += group["items"]
            merged[root]["fills"] += group.get("fills") or []
            merged[root]["zone"] = merged[root]["zone"] or bool(group.get("zone"))
        return list(merged.values())

    def plane_layers(self, net: str) -> List[int]:
        """The layers of the net's pours that carry no tracks: the planes and power layers of the layer plan (roles
        gnd_plane, power_regions); without a plan, the inner layers. A pour on a layer with tracks is cut by them."""
        fields = self.router.fields
        roles = {entry["name"]: entry.get("role") for entry in (self.router.plan or {}).get("layers", [])}
        out = []
        for layer in self.solid_layers(net):
            name = fields.layers[layer]
            if (roles.get(name) in ("gnd_plane", "power_regions")) if name in roles else (0 < layer < len(fields.layers) - 1):
                out.append(layer)
        return out

    def targets(self, net: str, pad, radius: float = PLANE_WINDOW_MM, only: Optional[Sequence[int]] = None
                ) -> Dict[Tuple[int, int, int], Optional[Pt]]:
        """The cells of the net's pours on layers the pad is NOT on, within `radius` of the pad: places a via can
        arrive at. `only`: just these layers (indices)."""
        grid, fields = self.router.grid, self.router.fields
        window = grid.window(pad.pos[0] - radius, pad.pos[1] - radius, pad.pos[0] + radius, pad.pos[1] + radius)
        out: Dict[Tuple[int, int, int], Optional[Pt]] = {}
        if window is None:
            return out
        iy0, iy1, ix0, ix1 = window
        for layer in self.solid_layers(net):               # a pour that tracks will cut is nothing to hang a pad on
            if fields.layers[layer] in pad.copper_layers or (only is not None and layer not in only):
                continue
            ys, xs = np.nonzero(self.fill(net, layer)[iy0:iy1, ix0:ix1])
            for iy, ix in zip(ys.tolist(), xs.tolist()):
                out[(layer, iy + iy0, ix + ix0)] = None
        return out


class Squeeze:
    """B-313 (e) - would copper of another net squeeze a pour's way to a pad below the width its pad current needs?

    The judge (HR-PWR-01 (b), N-025) measures every pad that only a piece of zone fill joins to its net: (a) the
    copper of the fill that reaches the pad - what crosses rings of 0.03 to 0.6 mm round it, so that the spokes of a
    thermal relief add up - and (b) the widest way through the fill from the pad to the rest of the net. Below the
    width for the pad's current AND narrower than on the input is a finding, with the copper that squeezed it
    (h743_fc, 2026-12-02: six of them from 340 vias and stubs that gave the pads of six supply nets a way of their
    own - "/VBAT_PAD fill at pad D301.5 on B.Cu: 0.828 mm for 3 A, needs 0.930 mm (zone of the input, 0.897 mm at
    this place on the input: narrower now; squeezed by via of /GND at ...)").

    The same two measures are taken here, in a window round the pad, on the fill KiCad saved less the copper of
    other nets that lies on the board now and the candidates - each grown by the clearance the zone keeps, and what
    is thinner than the zone's minimum width beside such a cut dropped. (a) is the judge's formula
    (pcbx.checker.checks_current.ring_neck) with the rings of a pad kept; (b) its `joined` / `widest_way` on the
    thinned fill, from the pad to the copper near it that carries current and to the fill beyond the window (which
    stands for the copper further away). An estimate of KiCad's next fill at one place, not a fill: the judge has
    the last word, and the copper it names is taken off (pcbx.route.run._cutters)."""

    def __init__(self, router):
        self.router = router
        self._watched: Dict[str, List[dict]] = {}         # net -> its pads with a current that only a piece of fill joins
        self._all: Optional[tuple] = None                 # ([n, 4] windows, [n] layer, [(net, spot)]) of all of them
        self._now: Dict[Tuple[str, int], dict] = {}       # (net, id of the pad) -> the fill there with the copper of today
        self._copper: Optional[tuple] = None              # ([n, 4] bounds, [n] layer or -1, items): the board's tracks and vias
        self._seen: Tuple[int, int] = (0, 0)              # (len(router.laid), id of the last one) at the last look
        self._touched = False                             # Pours.invalidate() was called since
        self._sides: Dict[str, List[dict]] = {}           # net -> the sides of several terminals that are guarded (sides())
        self._side_windows: Dict[str, tuple] = {}         # net -> ([n, 4] their bounds, [n] their layer)
        self._now_sides: Dict[tuple, dict] = {}           # key of a side -> what is taken of its fill today
        self._turn: Dict[str, bool] = {}                  # net -> had it had its turn when its pads were read?
        self._near = False                                # B-303R: has a candidate come near a guarded side yet? (_side_problems)

    def invalidate(self) -> None:
        self._watched.clear()
        self._all = None
        self._now.clear()
        self._copper = None
        self._sides.clear()
        self._now_sides.clear()

    def touch(self) -> None:
        """Copper may have changed (Pours.invalidate): looked at when the next question comes."""
        self._touched = True

    def _in_step(self) -> None:
        """Has the copper changed since the last look? The pads of the nets that got copper are read again (a pad with
        a via of its own is no longer one that only the fill joins); when copper was taken back: everything again."""
        laid = self.router.laid
        seen = (len(laid), id(laid[-1]) if laid else 0)
        if seen == self._seen and not self._touched:
            return
        self._touched = False
        count, last = self._seen
        if seen[0] > count and (count == 0 or id(laid[count - 1]) == last):
            for item in laid[count:]:
                self._watched.pop(item.net, None)
                self._sides.pop(item.net, None)
            self._all = None
            self._now.clear()
            self._now_sides.clear()
            self._copper = None
        else:
            self.invalidate()
        self._seen = seen

    def watched(self, net: str) -> List[dict]:
        """The pads of `net` that carry a current and that ONE piece of zone fill - nothing else - joins to the net:
        [{"pad", "piece", "layer", "zone", "amps", "needs": mm, "shape", "window", "fill": the saved fill in the
          window, "rings": {mm: the ring at that distance}}]"""
        self._in_step()
        if self._turn.get(net) != (net in self.router.results):          # the net had its turn since: read again
            self._watched.pop(net, None)
            self._sides.pop(net, None)
            self._all = None
            self._turn[net] = net in self.router.results
        if net not in self._watched:
            from ..checker import checks_current
            router = self.router
            connectivity, entry = router.connectivity, router.rules_json["nets"].get(net) or {}
            found: List[dict] = []
            # On a layer whose pours join nothing for the router (a board without a plane: Router.fragile) the pads of a
            # net get copper of their own when the net has its turn, and a pad with copper of its own is no pad that
            # only the fill joins. Guarding its pour BEFORE that turn only turns the earlier nets away
            # (public_devobordo, 2026-12-02: one refusal for USB_D- at a pad of GND - 38 of 136 open instead of 37)
            early = net not in router.results
            if connectivity is not None and entry.get("amps"):
                graph = connectivity.graph(net)
                zones = {zone.uuid: zone for zone in router.board.copper_zones if zone.net == net}
                reach = SQUEEZE_WINDOW_MM + 0.5
                for pad in router.board.net_pads().get(net, []):
                    key = connectivity.item_id(pad)
                    if key is None or len(graph.get(key, ())) != 1:
                        continue
                    piece = graph[key][0]
                    if not isinstance(piece, tuple) or piece[2] not in router.fields.layer_index or piece[1] not in zones:
                        continue
                    if len(graph.get(piece, ())) < 2:
                        continue                              # the fill joins this pad to nothing: no way to squeeze
                    if early and piece[2] in router.fragile:
                        continue                              # a pour the router does not count on, before the net's own turn
                    amps = _pad_current(router, net, pad)
                    shape = pad.polygon(piece[2])
                    if not amps or amps <= 0 or shape is None or shape.is_empty:
                        continue
                    x0, y0, x1, y1 = shape.bounds
                    window = (x0 - reach, y0 - reach, x1 + reach, y1 + reach)
                    found.append({"pad": pad, "piece": piece, "layer": piece[2], "zone": zones[piece[1]], "amps": float(amps),
                                  "needs": float(rules_module.width_for(router.rules_json, net, piece[2], amps)),
                                  "shape": shape, "window": window, "near": shape.buffer(SQUEEZE_WINDOW_MM),
                                  "touch": shape.buffer(0.005),
                                  "fill": shapely.clip_by_rect(connectivity.shape(piece), *window),
                                  "rings": {distance: shape.buffer(distance).boundary for distance in checks_current.RINGS},
                                  "saved": {}})
            self._watched[net] = found
            self._all = None
        return self._watched[net]

    def _spots(self, pours: "Pours") -> tuple:
        if self._all is None:
            index = self.router.fields.layer_index
            entries = [(net, spot) for net in pours.nets() for spot in self.watched(net)]
            self._all = (np.array([spot["window"] for _net, spot in entries], dtype=float).reshape(-1, 4),
                         np.array([index[spot["layer"]] for _net, spot in entries], dtype=np.int64), entries)
        return self._all

    def _others(self, net: str, spot: dict) -> tuple:
        """The copper of the other pads, vias and track ends of the net that hang on the same piece of fill near the
        pad: (all of them - the judge's rings stay inside the gap to them -, those that carry current - where a way
        through the fill from the pad may end: a pad that only this fill joins counts with its own current, 0 A is
        no end; copper that goes on from the fill is one)."""
        connectivity = self.router.connectivity
        graph = connectivity.graph(net)
        x0, y0, x1, y1 = spot["window"]
        shapes, carrying = [], []
        for other in graph.get(spot["piece"], ()):
            item = connectivity.item(other)
            if item is spot["pad"] or isinstance(item, tuple):
                continue
            kind = type(item).__name__
            carries = True
            if kind == "Pad":
                shape = item.polygon(spot["layer"]) if spot["layer"] in item.copper_layers else None
                if len(graph.get(other, ())) == 1:
                    carries = bool((_pad_current(self.router, net, item) or 0.0) > 0)
            elif kind == "Via":
                shape = shapely.Point(item.x, item.y).buffer(item.size / 2.0)
            else:
                ends = [point for point in (item.start, item.end) if x0 <= point[0] <= x1 and y0 <= point[1] <= y1]
                shape = unary_union([shapely.Point(point).buffer(max(item.width / 2.0, 0.05)) for point in ends]) if ends else None
            if shape is not None and not shape.is_empty:
                bx0, by0, bx1, by1 = shape.bounds
                if bx0 <= x1 and bx1 >= x0 and by0 <= y1 and by1 >= y0:
                    shapes.append(shape)
                    if carries:
                        carrying.append(shape)
        return (unary_union(shapes) if shapes else None), (unary_union(carrying) if carrying else None)

    @staticmethod
    def _ring(spot: dict, fill, distances: Tuple[float, ...]) -> Optional[float]:
        """mm of the fill that reach the pad: the copper crossing each ring round it, the least of them (the judge's
        ring_neck; `distances`: the rings that fit into the gap to the other copper on the fill)."""
        if not distances:
            return None
        if fill is None or fill.is_empty:
            return 0.0
        parts = [part for part in getattr(fill, "geoms", [fill]) if part.intersects(spot["touch"])]
        if not parts:                                     # (what a cut parted from the pad reaches it no more: the judge
            return 0.0                                    #  measures the ONE piece of fill the pad hangs on)
        fill = parts[0] if len(parts) == 1 else unary_union(parts)
        return float(min(spot["rings"][distance].intersection(fill).length for distance in distances))

    @staticmethod
    def _rest(spot: dict, fill, carrying):
        """Where a way through the fill from the pad ends: the copper near it that carries current, and the fill
        beyond its window (it stands for the copper further away). None: there is neither."""
        parts = [part for part in (fill.difference(spot["near"]), carrying) if part is not None and not part.is_empty]
        return unary_union(parts) if parts else None

    def _joined(self, spot: dict, fill, width: float, carrying) -> bool:
        """Is the pad joined to the rest by fill at least `width` wide? (the judge's `joined` on the thinned fill)"""
        from ..checker import checks_current
        rest = self._rest(spot, fill, carrying)
        if rest is None:
            return False
        return bool(checks_current.joined(checks_current.copper._polygons(fill.buffer(-width / 2.0)), spot["shape"], rest, width))

    def _way(self, spot: dict, fill, below: float, carrying) -> Optional[float]:
        """mm of the widest way through the fill from the pad to the rest, searched up to `below` (the judge's
        widest_way). None: no fill, or nothing it could lead to."""
        from ..checker import checks_current
        if fill is None or fill.is_empty:
            return None
        rest = self._rest(spot, fill, carrying)
        if rest is None:
            return None
        return float(checks_current.widest_way(fill, spot["shape"], rest, below))

    def _clearance(self, spot: dict, net: str, other: str) -> float:
        zone = spot["zone"]
        own = float(zone.clearance) if zone.clearance is not None else 0.0
        return max(own, float(self.router.parameters(net)["clearance"]), float(self.router.parameters(other)["clearance"]))

    @staticmethod
    def _without(fill, grown, thin: float):
        """A fill less the copper of other nets (grown by the clearance already). Beside the cut, what is thinner than
        the zone's minimum width goes as well - KiCad fills nothing narrower; the rest keeps its shape."""
        cut = fill.difference(grown)
        if cut.is_empty or thin <= 0.004:
            return cut
        radius = thin / 2.0 - 0.002
        near = grown.buffer(thin)
        return unary_union([cut.difference(near), cut.buffer(-radius).buffer(radius).intersection(near)])

    @staticmethod
    def _too_thin(fill, grown, thin: float, beside=None, removed=None):
        """B-303R: what KiCad's fill loses BESIDE a cut. KiCad fills nothing narrower than the zone's minimum width: its
        fill is the zone less the clearances, shrunk by half that width and grown again - and only after that a zone
        of the same net with a higher priority takes its own area out. So: `fill` (the saved fill of the piece) near
        the cut, less `removed` (what copper on the board took already) and less `grown`; joined with `beside` - the
        fill of the higher-priority zones of the net that meet the piece, which is copper for this purpose -; opened
        with half of `thin`. What lay within `thin` of the cut and does not survive is gone as well (a strip between
        two clearances, the tip of a corner). K-501, esc_rev1: 23 junctions of GND's pour with its small zones are
        below the width of 24.7 A on the input, the judge compares them to 0.01 mm, and six were named at the first
        judgement although every candidate had been asked (pour_squeezed). -> geometry or None"""
        if thin <= 0.004 or fill is None or fill.is_empty:
            return None
        radius = thin / 2.0 - 0.002
        near = grown.buffer(thin)
        around = near.buffer(thin)
        today = fill.intersection(around)
        if removed is not None and not today.is_empty:
            today = today.difference(removed)
        left = today.difference(grown)
        inside = left.intersection(near)
        if inside.is_empty:
            return None
        before, after = today, left
        if beside is not None and not beside.is_empty:
            more = beside.intersection(around)
            if not more.is_empty:
                before, after = unary_union([today, more]), unary_union([left, more.difference(grown)])
        # read the same way with and without the cut: what stood before it (a saved fill may hold a shape this reading
        # would not have made - that is KiCad's and stays) and does not stand after it
        gone = inside.intersection(before.buffer(-radius).buffer(radius)).difference(after.buffer(-radius).buffer(radius))
        parts = [part for part in getattr(gone, "geoms", [gone]) if part.geom_type == "Polygon" and part.area >= SQUEEZE_CRUMB_MM2]
        return unary_union(parts) if parts else None

    def _board_copper(self) -> tuple:
        if self._copper is None:
            board, index = self.router.board, self.router.fields.layer_index
            items = [track for track in board.tracks if track.layer in index] + list(board.vias)
            bounds = np.zeros((len(items), 4), dtype=float)
            layers = np.full(len(items), -1, dtype=np.int64)
            for number, item in enumerate(items):
                if hasattr(item, "start"):
                    half = item.width / 2.0
                    xs, ys = (item.start[0], item.end[0]), (item.start[1], item.end[1])
                    bounds[number] = (min(xs) - half, min(ys) - half, max(xs) + half, max(ys) + half)
                    layers[number] = index[item.layer]
                else:
                    half = item.size / 2.0
                    bounds[number] = (item.x - half, item.y - half, item.x + half, item.y + half)
            self._copper = (bounds, layers, items)
        return self._copper

    def _today(self, net: str, spot: dict) -> dict:
        """The fill at a pad with the copper of other nets that lies on the board now (the saved fill knows nothing of
        what was laid after it), and its measures beside those of the saved fill:
        {"fill", "distances", "ring_saved", "ring", "way_saved", "way", "carrying"}"""
        key = (net, id(spot["pad"]))
        if key not in self._now:
            from ..checker import checks_current
            bounds, layers, items = self._board_copper()
            x0, y0, x1, y1 = spot["window"]
            layer = self.router.fields.layer_index[spot["layer"]]
            reach = SQUEEZE_REACH_MM
            near = np.flatnonzero((bounds[:, 0] <= x1 + reach) & (bounds[:, 2] >= x0 - reach) & (bounds[:, 1] <= y1 + reach)
                                  & (bounds[:, 3] >= y0 - reach) & ((layers == layer) | (layers < 0)))
            grown = []
            for number in near.tolist():
                item = items[number]
                if item.net == net:
                    continue
                clearance = self._clearance(spot, net, item.net)
                if hasattr(item, "start"):
                    line = shapely.LineString(item.points) if getattr(item, "kind", "") == "arc" else shapely.LineString([item.start, item.end])
                    grown.append(line.buffer(item.width / 2.0 + clearance))
                else:
                    grown.append(shapely.Point(item.x, item.y).buffer(item.size / 2.0 + clearance))
            others, carrying = self._others(net, spot)
            limit = checks_current.RINGS[-1]
            if others is not None and not others.is_empty:
                limit = min(limit, 0.8 * float(spot["shape"].distance(others)))
            distances = tuple(distance for distance in checks_current.RINGS if distance <= limit)
            if distances not in spot["saved"]:                # the saved fill does not change: measured once per set of rings
                spot["saved"][distances] = self._ring(spot, spot["fill"], distances)
            ends = None if carrying is None else (round(carrying.area, 6), tuple(round(value, 4) for value in carrying.bounds))
            if ("way", ends) not in spot["saved"]:          # ... and once per set of ends near the pad (as the judge: the
                spot["saved"][("way", ends)] = self._way(spot, spot["fill"], spot["needs"], carrying)    # result's ends on the input's fill)
            way_saved = spot["saved"][("way", ends)]
            fill = spot["fill"]
            cut = unary_union(grown) if grown else None
            if cut is not None and cut.intersects(fill):
                fill = self._without(fill, cut, float(spot["zone"].min_thickness or 0.0))
                ring, way = self._ring(spot, fill, distances), self._way(spot, fill, spot["needs"], carrying)
            else:
                ring, way = spot["saved"][distances], way_saved
            self._now[key] = {"fill": fill, "distances": distances, "ring_saved": spot["saved"][distances], "ring": ring,
                              "way_saved": way_saved, "way": way, "carrying": carrying,
                              "rings_at": spot["shape"].buffer(checks_current.RINGS[-1] + 0.01)}
        return self._now[key]

    def problems(self, pours: "Pours", net: str, candidates: Sequence[dict]) -> List[dict]:
        """Candidates of `net` that would leave a pad of another net less of its pour than its current needs - where
        the pad has that much on the saved fill, or more than it would have then: problems for Router.connect (type
        "pour_squeezed")."""
        router = self.router
        if router.connectivity is None or not candidates:
            return []
        self._in_step()
        windows, layers, entries = self._spots(pours)
        if not entries:
            return self._side_problems(pours, net, candidates)
        index = router.fields.layer_index
        hit: Dict[int, List[int]] = {}
        for number, candidate in enumerate(candidates):
            if candidate["kind"] == "track":
                (ax, ay), (bx, by) = candidate["start"], candidate["end"]
                reach, layer = candidate["width"] / 2.0 + SQUEEZE_REACH_MM, index[candidate["layer"]]
                x0, y0, x1, y1 = min(ax, bx) - reach, min(ay, by) - reach, max(ax, bx) + reach, max(ay, by) + reach
                on_layer = layers == layer
            else:
                reach = candidate["size"] / 2.0 + SQUEEZE_REACH_MM
                x0, y0, x1, y1 = candidate["at"][0] - reach, candidate["at"][1] - reach, candidate["at"][0] + reach, candidate["at"][1] + reach
                on_layer = True
            for which in np.flatnonzero((windows[:, 0] <= x1) & (windows[:, 2] >= x0) & (windows[:, 1] <= y1) & (windows[:, 3] >= y0)
                                        & on_layer).tolist():
                if entries[which][0] != net:
                    hit.setdefault(which, []).append(number)
        found: List[dict] = []
        for which, numbers in hit.items():
            pour_net, spot = entries[which]
            clearance = self._clearance(spot, pour_net, net)
            grown = []
            for number in numbers:
                candidate = candidates[number]
                if candidate["kind"] == "track":
                    start, end = tuple(candidate["start"]), tuple(candidate["end"])
                    line = shapely.Point(start) if start == end else shapely.LineString([start, end])
                    grown.append(line.buffer(candidate["width"] / 2.0 + clearance))
                else:
                    grown.append(shapely.Point(tuple(candidate["at"])).buffer(candidate["size"] / 2.0 + clearance))
            grown = unary_union(grown)
            today = self._today(pour_net, spot)
            if today["fill"].is_empty or not grown.intersects(today["fill"]):
                continue                                      # it takes no copper of this fill away
            after = self._without(today["fill"], grown, float(spot["zone"].min_thickness or 0.0))
            said = None
            # (a) the copper that reaches the pad
            if today["ring"] is not None and today["ring_saved"] is not None and grown.intersects(today["rings_at"]):
                value = self._ring(spot, after, today["distances"])
                if value < spot["needs"] - 1e-6 and value < today["ring_saved"] - SQUEEZE_TOLERANCE_MM and value < today["ring"] - 1e-6:
                    said = (value, "the fill that reaches")
            # (b) the way through the fill from the pad: is it still as wide as it is now (or as its tolerance allows)?
            if said is None and today["way"] is not None and today["way_saved"] is not None:
                keep = min(today["way"], today["way_saved"] - SQUEEZE_TOLERANCE_MM) - 1e-4
                if keep > 0.02 and not self._joined(spot, after, keep, today["carrying"]):
                    said = (self._way(spot, after, keep, today["carrying"]) or 0.0, "the way through the fill to")
            if said is not None:
                pad = spot["pad"]
                number, at = _nearest([candidates[item] for item in numbers], (float(pad.pos[0]), float(pad.pos[1])), spot["layer"])
                found.append({"type": "pour_squeezed", "index": numbers[number], "at": at, "layer": spot["layer"],
                              "value": round(said[0], 3), "limit": round(spot["needs"], 3),
                              "other": f"the pour of {pour_net}: {said[1]} pad {pad.name} would be narrower than now, below "
                                       f"the width for its {spot['amps']:g} A", "other_net": pour_net, "close": 0.8,
                              "pad": pad.name})           # (as for a pad that would be cut off: it may get its own way first)
        return found or self._side_problems(pours, net, candidates)

    def sides(self, net: str) -> List[dict]:
        """The sides of the fill pieces of `net` that are more than one pad (those are `watched`): what hangs together
        when a piece of fill is taken out of the net's copper - several pads, vias, track ends, another zone - and
        carries current through that piece, where the copper of the piece that reaches it is not more than its
        current needs plus SQUEEZE_SLACK_MM. The judge measures such a side as it measures a pad: the fill crossing
        rings round ALL its terminals together (esc_rev1, 2026-12-02: "GND fill at another zone on F.Cu: 6.834 mm for
        24.7 A, needs 83.725 mm (6.929 mm on the input: narrower now; squeezed by via of ..." - every pour of a 24.7 A
        net there is below its width on the input, and any copper beside one of its hundred terminals narrows it).
        -> [{"net", "piece", "layer", "zone", "amps", "needs", "name", "distances", "rings", "saved": {mm: total},
             "reach": the terminals grown by the widest ring, "bounds", "fill"}]"""
        self._in_step()
        if self._turn.get(net) != (net in self.router.results):
            self._watched.pop(net, None)
            self._sides.pop(net, None)
            self._all = None
            self._turn[net] = net in self.router.results
        if net not in self._sides:
            from ..checker import checks_current
            router = self.router
            connectivity, entry = router.connectivity, router.rules_json["nets"].get(net) or {}
            found: List[dict] = []
            if connectivity is not None and entry.get("amps"):
                graph = connectivity.graph(net)
                zones = {zone.uuid: zone for zone in router.board.copper_zones if zone.net == net}
                item_of = connectivity.item
                for piece, terminals in graph.items():
                    if not isinstance(piece, tuple) or piece[1] not in zones or piece[2] not in router.fields.layer_index or len(terminals) < 2:
                        continue
                    if piece[2] in router.fragile and net not in router.results:
                        continue                              # (as in watched(): not before the net's own turn)
                    layer, polygon = piece[2], connectivity.shape(piece)
                    # (B-303R, _too_thin) the zones of the net with a higher priority that meet this piece: KiCad takes their
                    # area out of this fill LAST, so beside a cut their copper counts as copper of this fill
                    rank = int(getattr(zones[piece[1]], "priority", 0) or 0)
                    higher = [connectivity.shape(other) for other in (item_of(member) for member in terminals)
                              if isinstance(other, tuple) and other[2] == layer and other[1] in zones
                              and int(getattr(zones[other[1]], "priority", 0) or 0) > rank]
                    seen, groups = {piece}, []
                    for start in terminals:                   # what still hangs together without the piece
                        if start in seen:
                            continue
                        seen.add(start)
                        members, stack = [start], [start]
                        while stack:
                            for other in graph[stack.pop()]:
                                if other not in seen:
                                    seen.add(other)
                                    members.append(other)
                                    stack.append(other)
                        groups.append(members)
                    if len(groups) < 2:
                        continue
                    sums = [sum((_pad_current(router, net, item_of(member)) or 0.0) for member in members
                                if type(item_of(member)).__name__ == "Pad") for members in groups]
                    at_the_piece = set(terminals)
                    shapes = []
                    for members in groups:                    # the copper of each side's terminals on the piece's layer
                        parts, names = [], []
                        for member in members:
                            if member not in at_the_piece:
                                continue
                            item = item_of(member)
                            kind = "zone" if isinstance(item, tuple) else type(item).__name__
                            shape = None
                            if kind == "Pad" and layer in item.copper_layers:
                                shape, name = item.polygon(layer), f"pad {item.name}"
                            elif kind == "Via":
                                shape, name = shapely.Point(item.x, item.y).buffer(item.size / 2.0), "a via"
                            elif kind == "Track":
                                ends = [point for point in (item.start, item.end)
                                        if polygon.distance(shapely.Point(point)) <= item.width / 2.0 + 1e-3]
                                if ends:
                                    shape = unary_union([shapely.Point(point).buffer(max(item.width / 2.0, 0.05)) for point in ends])
                                    name = "a track end"
                            elif kind == "zone" and item[2] == layer:
                                shape, name = connectivity.shape(item), "another zone"
                            if shape is not None and not shape.is_empty:
                                parts.append(shape)
                                names.append(name)
                        shapes.append((unary_union(parts) if parts else None, names))
                    total = sum(sums)
                    for number, members in enumerate(groups):
                        amps = min(float(entry["amps"]), sums[number], total - sums[number])
                        shape, names = shapes[number]
                        if amps <= 0 or shape is None or (len(members) == 1 and type(item_of(members[0])).__name__ == "Pad"):
                            continue                          # carries nothing; or one pad alone: watched() measures it
                        others = [other for position, (other, _names) in enumerate(shapes) if position != number and other is not None]
                        limit = checks_current.RINGS[-1]
                        if others:
                            limit = min(limit, 0.8 * float(shape.distance(unary_union(others))))
                        distances = tuple(distance for distance in checks_current.RINGS if distance <= limit)
                        if not distances:
                            continue
                        needs = float(rules_module.width_for(router.rules_json, net, layer, amps))
                        x0, y0, x1, y1 = shape.bounds
                        reach = distances[-1] + 0.5
                        fill = shapely.clip_by_rect(polygon, x0 - reach, y0 - reach, x1 + reach, y1 + reach)
                        rings = {distance: shape.buffer(distance).boundary for distance in distances}
                        saved = {distance: float(rings[distance].intersection(fill).length) for distance in distances}
                        if min(saved.values()) >= needs + SQUEEZE_SLACK_MM:
                            continue                          # more copper than its current needs: nothing to guard
                        around = shape.buffer(distances[-1] + 0.01)
                        shapely.prepare(around)
                        beside = shapely.clip_by_rect(unary_union(higher), x0 - reach, y0 - reach, x1 + reach, y1 + reach) if higher else None
                        found.append({"net": net, "piece": piece, "layer": layer, "zone": zones[piece[1]], "amps": amps, "needs": needs,
                                      "name": names[0] + (f" and {len(names) - 1} more" if len(names) > 1 else ""),
                                      "distances": distances, "rings": rings, "saved": saved, "reach": around,
                                      "bounds": around.bounds, "fill": fill, "key": (net, piece, number),
                                      "beside": None if beside is None or beside.is_empty else beside})
            self._sides[net] = found
            index = router.fields.layer_index
            self._side_windows[net] = (np.array([side["bounds"] for side in found], dtype=float).reshape(-1, 4),
                                       np.array([index[side["layer"]] for side in found], dtype=np.int64))
        return self._sides[net]

    def _side_today(self, side: dict) -> dict:
        """What the copper of other nets on the board has taken of the fill at a side already, and the fill that crosses
        each ring now: {"removed": geometry or None, "now": {mm: total}}. Read as KiCad will fill it (B-303R): the
        copper grown by SQUEEZE_MARGIN_MM more, from SQUEEZE_BESIDE_MM farther away, and what is too thin beside it."""
        key = side["key"]
        if key not in self._now_sides:
            thin = float(side["zone"].min_thickness or 0.0)
            bounds, layers, items = self._board_copper()
            x0, y0, x1, y1 = side["bounds"]
            layer = self.router.fields.layer_index[side["layer"]]
            reach = SQUEEZE_REACH_MM + SQUEEZE_BESIDE_MM
            near = np.flatnonzero((bounds[:, 0] <= x1 + reach) & (bounds[:, 2] >= x0 - reach) & (bounds[:, 1] <= y1 + reach)
                                  & (bounds[:, 3] >= y0 - reach) & ((layers == layer) | (layers < 0)))
            grown = []
            for number in near.tolist():
                item = items[number]
                if item.net == side["net"]:
                    continue
                clearance = self._clearance(side, side["net"], item.net) + SQUEEZE_MARGIN_MM
                if hasattr(item, "start"):
                    line = shapely.LineString(item.points) if getattr(item, "kind", "") == "arc" else shapely.LineString([item.start, item.end])
                    shape = line.buffer(item.width / 2.0 + clearance)
                else:
                    shape = shapely.Point(item.x, item.y).buffer(item.size / 2.0 + clearance)
                if side["reach"].distance(shape) <= thin:
                    grown.append(shape)
            removed = unary_union(grown).intersection(side["fill"]) if grown else None
            if grown:                                         # ... and what is too thin to be filled beside those cuts
                thinned = self._too_thin(side["fill"], unary_union(grown), thin, side.get("beside"))
                if thinned is not None:
                    removed = thinned if removed is None or removed.is_empty else unary_union([removed, thinned])
            now = dict(side["saved"])
            if removed is not None and not removed.is_empty:
                for distance in side["distances"]:
                    now[distance] -= float(side["rings"][distance].intersection(removed).length)
            self._now_sides[key] = {"removed": removed if removed is not None and not removed.is_empty else None, "now": now}
        return self._now_sides[key]

    def _side_problems(self, pours: "Pours", net: str, candidates: Sequence[dict]) -> List[dict]:
        """As problems(), for the sides of sides(): candidates that take fill from the rings of a side that has no
        more than its current needs. The fill is read as KiCad will fill it (B-303R): beside the cut, what is thinner
        than the zone's minimum width goes too (_too_thin), the copper is grown by SQUEEZE_MARGIN_MM more, and a
        candidate counts from SQUEEZE_BESIDE_MM farther away. Nothing is read before the first candidate of a run
        comes that near a guarded side (`_near`); from then on every candidate is read."""
        index = self.router.fields.layer_index
        guarded = []
        for name in pours.nets():
            if name == net:
                continue                                      # (its own sides are not read again for every piece it lays)
            entries = self.sides(name)
            if not entries:
                continue
            guarded.append((entries,) + tuple(self._side_windows[name]))
        if not guarded:
            return []

        def hits_within(more: float) -> List[Tuple[dict, List[int]]]:
            boxes = []
            for candidate in candidates:
                if candidate["kind"] == "track":
                    (ax, ay), (bx, by) = candidate["start"], candidate["end"]
                    reach = candidate["width"] / 2.0 + SQUEEZE_REACH_MM + more
                    boxes.append((min(ax, bx) - reach, min(ay, by) - reach, max(ax, bx) + reach, max(ay, by) + reach, index[candidate["layer"]]))
                else:
                    reach = candidate["size"] / 2.0 + SQUEEZE_REACH_MM + more
                    boxes.append((candidate["at"][0] - reach, candidate["at"][1] - reach, candidate["at"][0] + reach, candidate["at"][1] + reach, -1))
            out: List[Tuple[dict, List[int]]] = []
            for entries, windows, layers in guarded:
                hit: Dict[int, List[int]] = {}
                for number, (x0, y0, x1, y1, layer) in enumerate(boxes):
                    near = (windows[:, 0] <= x1) & (windows[:, 2] >= x0) & (windows[:, 1] <= y1) & (windows[:, 3] >= y0)
                    if layer >= 0:
                        near &= layers == layer
                    for which in np.flatnonzero(near).tolist():
                        hit.setdefault(which, []).append(number)
                out += [(entries[which], numbers) for which, numbers in hit.items()]
            return out

        def grown_at(side: dict, numbers: List[int], more: float):
            clearance = self._clearance(side, side["net"], net) + more
            grown = []
            for number in numbers:
                candidate = candidates[number]
                if candidate["kind"] == "track":
                    start, end = tuple(candidate["start"]), tuple(candidate["end"])
                    line = shapely.Point(start) if start == end else shapely.LineString([start, end])
                    grown.append(line.buffer(candidate["width"] / 2.0 + clearance))
                else:
                    grown.append(shapely.Point(tuple(candidate["at"])).buffer(candidate["size"] / 2.0 + clearance))
            return unary_union(grown)

        if not self._near:
            # no candidate of this run has come near the fill at a guarded side yet: does one now? (Without one
            # nothing is read: its copper would have to reach into the rings.)
            for side, numbers in hits_within(SQUEEZE_BESIDE_MM):
                grown = grown_at(side, numbers, SQUEEZE_MARGIN_MM)
                if side["reach"].distance(grown) <= SQUEEZE_BESIDE_MM and side["fill"].distance(grown) <= SQUEEZE_BESIDE_MM:
                    self._near = True
                    break
            if not self._near:
                return []
        hits = hits_within(SQUEEZE_BESIDE_MM)
        found: List[dict] = []
        for side, numbers in hits:
            thin = float(side["zone"].min_thickness or 0.0)
            grown = grown_at(side, numbers, SQUEEZE_MARGIN_MM)
            if side["reach"].distance(grown) > thin:
                continue
            today = self._side_today(side)
            taken = grown.intersection(side["fill"])
            if today["removed"] is not None:
                taken = taken.difference(today["removed"])
            thinned = self._too_thin(side["fill"], grown, thin, side.get("beside"), today["removed"])
            if thinned is not None:                           # ... and what KiCad will not fill beside the cut
                taken = thinned if taken.is_empty else unary_union([taken, thinned])
            if taken.is_empty or taken.area < 1e-6:
                continue                                      # nothing of the fill at this side goes
            after = {distance: today["now"][distance] - float(side["rings"][distance].intersection(taken).length)
                     for distance in side["distances"]}
            value = min(after.values())
            if value < side["needs"] - 1e-6 and value < min(side["saved"].values()) - SQUEEZE_TOLERANCE_MM \
                    and value < min(today["now"].values()) - 1e-6:
                centre = taken.centroid
                number, at = _nearest([candidates[item] for item in numbers], (float(centre.x), float(centre.y)), side["layer"])
                found.append({"type": "pour_squeezed", "index": numbers[number], "at": at, "layer": side["layer"],
                              "value": round(value, 3), "limit": round(side["needs"], 3),
                              "other": f"the pour of {side['net']}: the fill that reaches {side['name']} would be narrower than now, "
                                       f"below the width for its {side['amps']:g} A", "other_net": side["net"], "close": 0.8})
        return found


def release(router, pours: Pours, net: str, pad_name: str) -> bool:
    """Give a pad that hangs on a pour its own connection (CASE-005: "plan the escape of the pad in between first"):
    a via to a pour of its net on another layer, else a track to the nearest copper of its net. -> joined?
    The connection is read as the judge will read it before it stays (B-303, 2026-12-02): a track from a pad to other
    copper of its net that the pour joins as well is a second way beside the pour - the net's whole current (N-011) -
    and on esc_rev1 71 such pieces of 1.2 mm stood where 24.7 A ask for 83.7 mm; they were laid here, after their
    net's own turn, and nobody had read them. What the judge would refuse is not laid (N-017): the pad stays on its
    pour, and the route that asked for the release goes another way or stays open."""
    pad = next((item for item in router.board.net_pads().get(net, []) if item.name == pad_name), None)
    if pad is None or (net, pad_name) in pours.refused:   # (asked again by every search that would cut this pad off)
        return False
    pours.released.add(pad_name)                          # from here on its pour may be cut (its own stub may cut it too)
    laid: List[object] = []
    joined = False
    read = True                                           # the judge's reading is asked for what was laid
    if pours.targets(net, pad):
        done = join_to_plane(router, pours, net, pad)
        laid += done["items"]
        joined = bool(done["ok"])
    if not joined:
        others = [group for group in router.groups(net) if not any(member is pad for member in group["pads"])]
        carried = _pad_current(router, net, pad)
        attempts = [(others, carried)]
        if carried is not None:
            whole = float(router.rules_json["nets"][net]["amps"])
            mine, beside = list(router.group_of(net, pad)["pads"]), []
            if router.connectivity is not None:
                here = next((part for part in router.connectivity.components(net) if any(item is pad for item in part)), [])
                inside = set(map(id, here))
                beside = [group for group in others if any(id(member) in inside for member in group["pads"])]
                mine = [item for item in here if type(item).__name__ == "Pad"] or mine
            apart = [group for group in others if not any(group is other for other in beside)]
            # a track to copper that KiCad's fill does NOT join to the pad will be the only way between two pieces of
            # copper: it carries the smaller of the two sums of pad currents (N-011), not the pad's own current alone
            flows = max(float(carried), min(whole, sum(_pad_current(router, net, member) or 0.0 for member in mine),
                                            sum(_pad_current(router, net, member) or 0.0 for group in apart for member in group["pads"])))
            # a track to copper that the fill joins to the pad already (a pour that counts for nothing with the router: a
            # board without a plane) is a second way beside that pour: the net's whole current. Where that is a track,
            # any copper of the net is an end at that width (public_devobordo: 21 pads of GND got such a track in the tree's
            # stage; without them the pour under the USB pair became an island - 25.8 mm without reference, HR-SI-02);
            # else only the copper the fill does not reach, at the width of what flows there
            attempts = ([(others, whole)] if beside else []) + ([(apart, flows)] if apart and (not beside or flows < whole) else [])
        for ends, amps in attempts:
            targets = {key: point for group in ends for key, point in router.cells(group).items()}
            if not targets:
                continue
            parameters = dict(router.parameters(net))
            parameters["widths"] = _widths(router, net, amps)
            if carried is not None and amps >= whole - 1e-12 and amps > float(carried) + 1e-12:
                # beside the pour: as wide as the pad's own connection is laid, and no narrower than the judge asks
                # for the net's whole current - not the width of a trunk (public_devobordo: the wider tracks of
                # GND's pads closed the way of a +3V3 pad)
                parameters["widths"] = [max(own, float(rules_module.width_for(router.rules_json, net, layer, whole)))
                                        for own, layer in zip(_widths(router, net, carried), router.layers)]
            done = router.connect(net, router.cells({"items": [pad]}), targets, parameters, _released=True)
            if done["ok"]:
                # tracks alone, at the width of the net's whole current: nothing the reading could find too small
                read = bool(laid) or carried is None or amps < whole - 1e-12 or any(type(item).__name__ == "Via" for item in done["items"])
                laid += done["items"]
                _note(router, done["items"], amps)
                pours.invalidate(net)
                joined = True
                break
    refused = small_for_the_judge(router, net, laid) if joined and laid and read else []
    if net not in router.results:
        # the net's own turn is still to come: the vias its other pads get then share the current with this one (a
        # pour that nothing ties to its plane yet: its FIRST via is 'the only way' for all its pads - h743_fc, 2026-12-02:
        # '1 via for 3 A, 3 needed' for the via of a capacitor's pad, twelve routes refused for it). How many vias a
        # piece of copper has is read when the net was laid, and once more at the end of the stage (fit_again)
        refused = [entry for entry in refused if entry["kind"] != "vias"]
    if joined and not refused:
        return True
    if laid:
        kept = set(router.forced)                         # a search is going on around this call: its ends stay ends
        take_back(router, pours, laid)
        router.forced |= kept
        if refused:
            pours.refused.add((net, pad_name))
            router.log(f"release of {pad_name} ({net}): its own connection is not laid - the judge would read {refused[0]['amps']:g} A "
                       f"for it ({refused[0]['why']}) and want {refused[0]['needs']:g} "
                       f"{'mm' if refused[0]['kind'] == 'track' else 'vias'}; the pad stays on its pour")
    pours.released.discard(pad_name)
    return False


def _nearest(candidates: Sequence[dict], position: Pt, layer: str) -> Tuple[int, Pt]:
    """(index, point) of the candidate copper on the layer that is nearest to a position."""
    best = (float("inf"), 0, position)
    for index, candidate in enumerate(candidates):
        if candidate["kind"] == "track":
            if candidate["layer"] != layer:
                continue
            (ax, ay), (bx, by) = candidate["start"], candidate["end"]
            dx, dy = bx - ax, by - ay
            length2 = dx * dx + dy * dy
            t = 0.0 if length2 < 1e-18 else max(0.0, min(1.0, ((position[0] - ax) * dx + (position[1] - ay) * dy) / length2))
            point = (ax + t * dx, ay + t * dy)
        else:
            point = tuple(candidate["at"])
        distance = math.hypot(point[0] - position[0], point[1] - position[1])
        if distance < best[0]:
            best = (distance, index, (round(point[0], 4), round(point[1], 4)))
    return best[1], best[2]


# --------------------------------------------------------------------------------------------- regions (CASE-036)
def ensure_region(router, pours: Pours, net: str) -> Optional[object]:
    """The supply region of `net` on the power layer of the layer plan: the zone the board already has there, else a
    new one (`plan_region`). -> the zone, or None (no power layer, a plane of another net fills it, fewer than two
    pads, no room)."""
    plan = router.plan or {}
    name = plan.get("power_layer")
    index = router.fields.layer_index
    if not name or name not in index:
        return None
    if (net, index[name]) in pours.zones:
        return pours.zones[(net, index[name])][0]
    return plan_region(router, pours, net)


def plan_region(router, pours: Pours, net: str) -> Optional[object]:
    """A new supply region on the power layer, drawn as a TRUNK: the search lays a corridor of the region's width from
    the pad with the largest current to the places under the other pads of the net - on the power layer only, clear
    of every other net's copper there by the zone clearance, clear of the regions of other nets and of the pin fields
    of ICs that have no pin on this net (they still have to fan out) - and the corridors, widened to that width, are
    the outline of the zone. Width: twice the width the net's current needs, at least 1.6 mm (twice the neck of
    knowledge/preferences.yaml power_regions), at most 4 mm.

    Not the hull of the pads: measured on the H743 without its designer's regions (2026-12-01, tmp/builder/
    measure_regions.py) the hull of /5V_BEC alone covers 75 % of the board and would close 98 % of the via sites of
    every other net - a region is hard copper for other nets from the moment it is drawn (HR-SI-08, D-127):
    the fields get its outline as copper of its net, so no later via or track cuts into it.
    -> the zone, or None"""
    from shapely.geometry import LineString, Point, Polygon
    from .grid import rasterise
    from .search import find_path
    board, fields, grid = router.board, router.fields, router.grid
    plan = router.plan or {}
    name = plan.get("power_layer")
    layer = fields.layer_index[name]
    entry_of_layer = next((item for item in plan.get("layers", []) if item["name"] == name), {})
    if [other for other in entry_of_layer.get("supply_planes") or [] if other != net]:
        return None                                       # a board-wide plane of another net: nothing is carved out of it
    entry = router.rules_json["nets"].get(net) or {}
    pads = sorted(board.net_pads().get(net, []), key=lambda pad: (-(_pad_current(router, net, pad) or 0.0), pad.name))
    if len(pads) < 2:
        return None
    clearance = max(0.2, float(router.rules.for_net(net).clearance or 0.0))
    need = float((entry.get("width_min_mm") or {}).get(name) or 0.0)
    width = min(REGION_WIDTH_MAX_MM, max(REGION_WIDTH_MIN_MM, 2.0 * need))
    width = min(width, 2.0 * (fields.reach - clearance - grid.step))      # the fields know distances up to their reach
    if width < max(need, 0.4):
        return None
    half = width / 2.0
    free = fields.passable(net, [half] * len(router.layers), clearance, 0.0, [name])
    for footprint in board.footprints:                    # the pin fields of ICs without a pin on this net stay free
        if len(footprint.pads) < PIN_FIELD_PADS or any(pad.net == net for pad in footprint.pads):
            continue
        try:
            area = footprint.courtyard()
        except Exception:
            area = None
        if area is None or area.is_empty:
            area = shapely.MultiPoint([tuple(pad.pos) for pad in footprint.pads]).envelope
        free[layer][rasterise(area.buffer(half), grid)] = 0
    open_cells = free[layer].astype(bool)
    reach = int(round(REGION_DROP_MM / grid.step))
    drops: Dict[str, Tuple[int, int]] = {}
    for pad in pads:                                      # where the trunk can be nearest to each pad
        ix, iy = grid.cell(*pad.pos)
        y0, x0 = max(0, iy - reach), max(0, ix - reach)
        window = open_cells[y0:iy + reach + 1, x0:ix + reach + 1]
        ys, xs = np.nonzero(window)
        if not len(ys):
            continue
        nearest = int(np.argmin((ys + y0 - iy) ** 2 + (xs + x0 - ix) ** 2))
        drops[pad.name] = (int(ys[nearest] + y0), int(xs[nearest] + x0))
    if len(set(drops.values())) < 2:
        return None
    first = next(pad.name for pad in pads if pad.name in drops)
    tree = {(layer, *drops[first])}
    waiting = {name_: cell for name_, cell in drops.items() if cell != drops[first]}
    no_vias = np.zeros(grid.shape, dtype=np.uint8)
    lines = []
    while waiting:
        targets = sorted({(layer, *cell) for cell in waiting.values()})
        found = find_path(free, no_vias, sorted(tree), targets, [1.0] * len(router.layers), via_cost=1.0e9, turn_cost=0.4,
                          max_nodes=2_000_000)
        if found is None:
            break                                         # the other pads are joined to the region by tracks and vias
        cells = [(int(iy), int(ix)) for _layer, iy, ix in found]
        points = [grid.xy(ix, iy) for iy, ix in cells]
        lines.append(LineString(points).simplify(0.01) if len(points) > 1 else Point(points[0]))
        tree.update((layer, iy, ix) for iy, ix in cells)
        waiting = {name_: cell for name_, cell in waiting.items() if cell != cells[-1]}
    if not lines:
        return None
    shape = unary_union([line.buffer(half, 8) for line in lines])
    if shape.geom_type != "Polygon":                      # one piece only (HR-SI-08): the largest
        shape = max(shape.geoms, key=lambda part: part.area)
    shape = Polygon(shape.exterior).simplify(0.02)
    points = [(round(x, 4), round(y, 4)) for x, y in list(shape.exterior.coords)[:-1]]
    priority = 1 + max([int(zone.priority or 0) for zone in board.copper_zones if name in zone.layers] or [0])
    zone = board.add_zone(net, [name], points, name=f"pcbx region {net}", priority=priority, clearance=clearance, min_thickness=0.2,
                          connect_pads="yes")               # KiCad's default: islands are always removed - one piece
    fields.add_extra(shape, 0.0, net, layer, layer)       # from now on no via or track of another net cuts into it
    pours.refresh()
    router.log(f"region {net} on {name}: a trunk {width:g} mm wide through {len(drops) - len(waiting)} of {len(pads)} pads, "
               f"{shape.area:.0f} mm2")
    return zone


# --------------------------------------------------------------------------------------------- a net with a current
def _widths(router, net: str, amps: Optional[float]) -> List[float]:
    """Width per layer for a conductor of the net that carries `amps` (None: the net's own current, the trunk as laid)."""
    entry = router.rules_json["nets"].get(net)
    if not entry:
        return router.parameters(net)["widths"]
    if amps is None or not entry["amps"] or amps >= entry["amps"] - 1e-12:
        return [float(entry["width_mm"][layer]) for layer in router.layers]
    laid = []
    for layer in router.layers:
        # the current decides the least width; what is LAID is never narrower than the width the project's rules lay
        # for the net (net class, `opt` of a custom rule): narrower copper is a neck of less than 2 mm (HR-MFG-02)
        least = float(rules_module.width_for(router.rules_json, net, layer, amps))
        preferred = float((entry.get("width_inputs") or {}).get(layer, {}).get("project_width_mm") or least)
        laid.append(min(float(entry["width_mm"][layer]), max(least, preferred)))
    return laid


# --------------------------------------------------------------------------------------------- the judge's own reading
class _ZoneToday:
    """A zone of the board with another fill on some layers; everything else is the zone's own."""

    def __init__(self, zone, fills: Dict[str, object]):
        self._zone, self._fills = zone, fills

    def fill(self, layer: str):
        return self._fills[layer] if layer in self._fills else self._zone.fill(layer)

    def __getattr__(self, name: str):
        return getattr(self._zone, name)


class _BoardToday:
    """The board with the fills of fills_of_today() in place of the saved ones; everything else is the board's own."""

    def __init__(self, board, fills: Dict[Tuple[str, str], object]):
        self._board = board
        by_zone: Dict[str, Dict[str, object]] = {}
        for (uuid, layer), fill in fills.items():
            by_zone.setdefault(uuid, {})[layer] = fill
        self.copper_zones = [_ZoneToday(zone, by_zone[zone.uuid]) if zone.uuid in by_zone else zone for zone in board.copper_zones]

    def __getattr__(self, name: str):
        return getattr(self._board, name)


def fills_of_today(router, net: str) -> Dict[Tuple[str, str], object]:
    """{(uuid of a zone of `net`, layer): its fill as KiCad's next fill will leave it - an estimate}: the fill KiCad
    saved, less the copper of OTHER nets this router laid since, grown by the clearance the zone keeps; beside such a
    cut what is thinner than the zone's minimum width goes as well (Squeeze._without). Only the zones and layers that
    such copper reaches are in the answer. The saved fill knows nothing of the copper laid after it: a pour that a
    gate track parted still reads as one piece there, and its pads seem to share their vias (esc_rev1, 2026-12-02: the
    judge found "5 via(s) ... (all vias between one piece of copper and the rest), 16 needed" on five pieces of the
    GND pour that the fit had read as one); a stub that lay in fill may lie bare."""
    laid = router.laid
    seen = (len(laid), id(laid[-1]) if laid else 0)
    cache = router.__dict__.setdefault("_fills_today", {})
    entry = cache.get(net)                                 # {"seen", "applied": uuids of the copper cut out so far, "fills"}
    if entry is not None and entry["seen"] == seen:
        return entry["fills"]
    foreign = [item for item in laid if item.net != net]
    there = {item.uuid for item in foreign}
    if entry is None or not entry["applied"] <= there:     # copper was taken back since: from the saved fills again
        entry = {"applied": set(), "fills": {}}
    fresh = [item for item in foreign if item.uuid not in entry["applied"]]
    if fresh:                                              # only what was laid since the last look is cut out
        clearances: Dict[str, float] = {}
        own = float(router.parameters(net)["clearance"])
        for zone in router.board.copper_zones:
            if zone.net != net:
                continue
            kept = float(zone.clearance) if zone.clearance is not None else 0.0
            for layer in zone.layers:
                fill = entry["fills"].get((zone.uuid, layer))
                if fill is None:
                    fill = zone.fill(layer)
                if fill is None or fill.is_empty:
                    continue
                x0, y0, x1, y1 = fill.bounds
                grown = []
                for item in fresh:
                    track = hasattr(item, "start")
                    if track and item.layer != layer:
                        continue
                    if item.net not in clearances:
                        clearances[item.net] = float(router.parameters(item.net)["clearance"])
                    reach = (item.width if track else item.size) / 2.0 + max(kept, own, clearances[item.net])
                    if track:
                        (ax, ay), (bx, by) = item.start, item.end
                        if max(ax, bx) + reach < x0 or min(ax, bx) - reach > x1 or max(ay, by) + reach < y0 or min(ay, by) - reach > y1:
                            continue
                        line = shapely.LineString(item.points) if getattr(item, "kind", "") == "arc" else shapely.LineString([item.start, item.end])
                        grown.append(line.buffer(reach))
                    else:
                        if item.x + reach < x0 or item.x - reach > x1 or item.y + reach < y0 or item.y - reach > y1:
                            continue
                        grown.append(shapely.Point(item.x, item.y).buffer(reach))
                if not grown:
                    continue
                cut = unary_union(grown)
                if cut.intersects(fill):
                    entry["fills"][(zone.uuid, layer)] = Squeeze._without(fill, cut, float(zone.min_thickness or 0.0))
    entry["applied"], entry["seen"] = there, seen
    cache[net] = entry
    return entry["fills"]


class JudgeView:
    """What pcbx.checker.checks_current.CopperGraph asks of a context, answered by the router: the board as it stands,
    the net's current and the pad currents of rules.json. The graph is the judge's own (N-011: a track piece that
    is no bridge of the net's copper carries the net's whole current) - the router reads its copper with the same
    class instead of a twin of it. `net`: the zones of this net are read with the fill KiCad's NEXT fill will
    leave them (fills_of_today: the saved fill less the copper of other nets laid since), not with the saved one."""

    def __init__(self, router, net: Optional[str] = None):
        self.router, self.board = router, router.board
        fills = fills_of_today(router, net) if net is not None else {}
        if fills:
            self.board = _BoardToday(router.board, fills)
        self._tracks: Optional[Dict[str, list]] = None
        self._vias: Optional[Dict[str, list]] = None

    def net_current(self, net: str) -> Optional[float]:
        amps = (self.router.rules_json["nets"].get(net) or {}).get("amps")
        return float(amps) if amps else None

    def pad_current(self, net: str, pad_name: str) -> float:
        entry = self.router.rules_json["nets"].get(net) or {}
        amps = float(entry.get("amps") or 0.0)
        pads = entry.get("pad_amps") or {}
        if pad_name in pads:
            return min(amps, max(0.0, float(pads[pad_name])))
        return amps

    def tracks_of(self, net: str) -> list:
        if self._tracks is None:
            self._tracks = {}
            for track in self.board.tracks:
                self._tracks.setdefault(track.net, []).append(track)
        return self._tracks.get(net, [])

    def vias_of(self, net: str) -> list:
        if self._vias is None:
            self._vias = {}
            for via in self.board.vias:
                self._vias.setdefault(via.net, []).append(via)
        return self._vias.get(net, [])


def small_for_the_judge(router, net: str, items: Optional[Sequence[object]] = None) -> List[dict]:
    """The copper of `net` among `items` (default: everything this router laid on the net) that HR-PWR-01 would refuse,
    read from the judge's own graph of the net (pcbx.checker.checks_current.CopperGraph):
      * a track piece narrower than the width rules.json gives for the current the judge reads for it - the smaller sum
        of the pad currents on its two sides when it is a bridge, the NET's current when it is not (a "mesh": a second
        way round it - a pour of the net that joins the same ends, or the round end of a neighbour that reaches past a
        piece shorter than the tracks are wide); a bridge to one pad may be as narrow as that pad for 2 mm (N-016 (5));
        a piece that lies in fill of its own net is no conductor of its own;
      * a layer change with fewer vias than its current needs (E11, with N-019c: the vias between one piece of copper
        and the rest count together).
    -> [{"kind": "track", "item": Track, "amps", "why", "needs": mm} | {"kind": "vias", "items": [Via], "amps", "why",
         "needs": n}]. [] for a net without a current."""
    entry = router.rules_json["nets"].get(net) or {}
    if not entry.get("amps"):
        return []
    from ..checker import checks_current
    wanted = {item.uuid: item for item in (router.laid if items is None else items) if item.net == net}
    if not wanted:
        return []
    graph = checks_current.CopperGraph(JudgeView(router, net), net)
    found: List[dict] = []
    worst: Dict[str, dict] = {}
    for number, edge in enumerate(graph.edges):
        if edge["track"] is None or str(edge["uuid"]) not in wanted:
            continue
        layer, _start, _end, width, _length = edge["track"]
        if graph.in_fill(number):
            continue
        amps, why = graph.edge_current(number)
        needs = float(rules_module.width_for(router.rules_json, net, layer, amps))
        if width < needs - 1e-9 and amps > 0:
            neck = graph.neck_at_a_pad(number)
            if neck is not None:
                pad = neck[0]
                floor = float(rules_module.width_for(router.rules_json, net, layer, 0.0))
                allowed = max(min(float(pad.w), float(pad.h)), floor)
                if allowed < needs:
                    needs, why = allowed, f"neck at pad {pad.name}"
        if width < needs - 1e-6:
            uuid = str(edge["uuid"])
            if uuid not in worst or needs > worst[uuid]["needs"]:
                worst[uuid] = {"kind": "track", "item": wanted[uuid], "amps": float(amps), "why": why, "needs": needs}
    found += [worst[uuid] for uuid in sorted(worst)]
    if graph.vias:
        groups, _idle = graph.judged_via_groups()
        for group in groups:
            vias = [graph.vias[number] for number in group["vias"]]
            fresh = [via for via in vias if via.uuid in wanted]
            # (C-804: counted as the judge counts, by the smallest drill of the group - where each via is the single via
            #  rules.json names (V2-L728) and one of them carries the current, one is enough)
            needs = router.vias_needed(net, group["amps"], drill=min(float(via.drill) for via in vias))
            if fresh and len(vias) < needs:
                found.append({"kind": "vias", "items": fresh, "all": len(vias), "amps": float(group["amps"]), "why": group["why"],
                              "needs": needs})
    return found


def _pad_current(router, net: str, pad) -> Optional[float]:
    entry = router.rules_json["nets"].get(net)
    if not entry or not entry["amps"]:
        return None
    return float(entry["pad_amps"].get(pad.name, entry["amps"]))


def _note(router, items: Sequence[object], amps: Optional[float]) -> None:
    for item in items:
        router.capacity[item.uuid] = float("inf") if amps is None else float(amps)


def narrow_length(router, net: str, items: Sequence[object]) -> float:
    """mm of the tracks in `items` that are narrower than the width the project's rules lay for the net - what
    HR-MFG-02 calls a neck: one run of it stays below 2.0 mm."""
    entry = router.rules_json["nets"].get(net) or {}
    total = 0.0
    for item in items:
        if type(item).__name__ != "Track":
            continue
        preferred = (entry.get("width_inputs") or {}).get(item.layer, {}).get("project_width_mm")
        if preferred is None:
            preferred = router.rules.for_net(net, item.layer).track_width
        if item.width < float(preferred or 0.0) - 1e-9:
            total += item.length
    return total


def take_back(router, pours: Optional[Pours], items: Sequence[object]) -> None:
    """Remove copper this router just laid (by identity) and build the indexes again."""
    gone = {id(item) for item in items}
    for item in items:
        router.board.remove(item)
    router.laid[:] = [item for item in router.laid if id(item) not in gone]
    router.exact.rebuild()
    router.fields.rebuild()
    if router.connectivity is not None:
        router.connectivity.rebuild()
    router._groups.clear()
    router.forced.clear()
    if pours is not None:
        pours.invalidate()
        for net in {item.net for item in items}:
            pours.unrelease(net)


def _same_place(first: Pt, second: Pt) -> bool:
    return abs(first[0] - second[0]) < 1e-6 and abs(first[1] - second[1]) < 1e-6


def _lies_on(piece: Optional[dict], start: Pt, end: Pt) -> bool:
    """Does the track candidate `piece` already cover the stretch from `start` to `end` - both on its centre line,
    between its two ends?"""
    if piece is None:
        return False
    (ax, ay), (bx, by) = piece["start"], piece["end"]
    length = math.hypot(bx - ax, by - ay)
    if length < 1e-9:
        return False
    for x, y in (start, end):
        along = ((x - ax) * (bx - ax) + (y - ay) * (by - ay)) / length
        off = abs((x - ax) * (by - ay) - (y - ay) * (bx - ax)) / length
        if off > 1e-6 or along < -1e-6 or along > length + 1e-6:
            return False
    return True


def hole_at_a_pad(router, net: str, at: Pt, drill: float) -> Optional[str]:
    """B-313 - the SMD pad that the hole of a through via at `at` would stand ON OR AT: its name, or None. The judge
    counts a hole that touches a pad as a via in it (HR-MFG-03), the exact check only one that overlaps it
    (Exact._in_pad: gap < -EPS), and the search's own via stands where its field kept the hole off every pad - a via
    of a GROUP stands where its row puts it. So each of them is asked here: no hole nearer to an SMD pad than
    GROUP_PAD_GAP_MM (CHECKER-2's finding of 2026-12-08 on esc_gate_driver: 12V's second via at (134.85, 64.45), its
    hole's edge on the edge of D3.2). A TAB of the via's own net is no such pad (Exact.tabs: the owner's `via_in_pad:
    tabs`), and nothing is asked where the owner allows a via in a pad (`router.in_pad`)."""
    if router.in_pad:
        return None
    exact = router.exact
    tree = getattr(exact, "_smd_tree", None)
    if tree is None:
        return None
    hole = float(drill) / 2.0
    point = shapely.Point(float(at[0]), float(at[1]))
    for row in sorted(int(found) for found in tree.query(point, predicate="dwithin", distance=hole + GROUP_PAD_GAP_MM)):
        name, pad_net, _lowest, _highest = exact._smd[row]
        if exact.tabs and pad_net and pad_net == net and exact.tabs.get(name) == net:
            continue
        if float(shapely.distance(point, exact._smd_shapes[row])) - hole < GROUP_PAD_GAP_MM:
            return str(name)
    return None


def group_sites(at: Pt, towards: Sequence[Optional[Pt]], pitch: float, more: int) -> List[List[Pt]]:
    """B-313 - where the `more` further vias of a group may stand beside the via the search laid at `at`. Every choice
    is a row of `more` places on ONE straight line from that via, `pitch` apart: first along the connection's own
    track pieces at the via (`towards`: the far end of the piece on each of the two layers it joins - there the copper
    of that layer lies already), then across them to either side, then beyond the via on the pieces' own lines. A
    direction is given once. [] where the via has no piece to go by."""
    directions: List[Pt] = []

    def add(dx: float, dy: float) -> None:
        length = math.hypot(dx, dy)
        if length < 1e-9:
            return
        unit = (dx / length, dy / length)
        if all(abs(unit[0] - other[0]) > 1e-6 or abs(unit[1] - other[1]) > 1e-6 for other in directions):
            directions.append(unit)

    along = [(far[0] - at[0], far[1] - at[1]) for far in towards if far is not None]
    for dx, dy in along:
        add(dx, dy)
    for dx, dy in along:
        add(-dy, dx)
        add(dy, -dx)
    for dx, dy in along:
        add(-dx, -dy)
    return [[(at[0] + unit[0] * pitch * number, at[1] + unit[1] * pitch * number) for number in range(1, more + 1)]
            for unit in directions]


def compass_sites(at: Pt, pitch: float, more: int) -> List[List[Pt]]:
    """B-313 - the rows of group_sites in the eight directions of the grid, whatever way the connection's own pieces go.
    They are tried after group_sites' rows: a group may stand in any direction from its first via - its vias are joined
    to each other on both layers of the change."""
    rows = []
    for dx, dy in COMPASS:
        length = math.hypot(dx, dy)
        rows.append([(at[0] + dx / length * pitch * number, at[1] + dy / length * pitch * number) for number in range(1, more + 1)])
    return rows


def _shifted(field: np.ndarray, dy: int, dx: int) -> np.ndarray:
    """`field` [ny, nx] moved by (dy, dx) cells: out[y, x] = field[y + dy, x + dx]; False beyond the edge."""
    out = np.zeros_like(field)
    ny, nx = field.shape
    y0, y1 = max(0, -dy), min(ny, ny - dy)
    x0, x1 = max(0, -dx), min(nx, nx - dx)
    if y0 < y1 and x0 < x1:
        out[y0:y1, x0:x1] = field[y0 + dy:y1 + dy, x0 + dx:x1 + dx]
    return out


def alone_sites(router, net: str, parameters: dict, count: int) -> np.ndarray:
    """B-313 - bool [ny, nx]: the cells where ONE via of the net may stand and no row of `count` vias at a group's
    distance can - read from the fields (Fields.via_ok at the slack of the search's second round) in the eight
    directions of the grid, the diagonal ones at the cells give_groups' places fall on. A search that keeps its vias
    off these cells lays the first via of a group where the fields have room for all of it; the exact check with the
    guards still decides (give_groups)."""
    size, drill = float(parameters["via"][0]), float(parameters["via"][1])
    step = float(router.grid.step)
    one = np.asarray(router.fields.via_ok(net, size, drill, float(parameters["clearance"]), step / 2.0, router.in_pad), dtype=bool)
    # where every via of a group may stand: the search's own field less the cells whose hole would stand at an SMD pad
    # (the field is asked at the search's slack and lets such a cell through; hole_at_a_pad refuses it for a group)
    clear = one if router.in_pad else one & (np.asarray(router.fields.smd) >= drill / 2.0 + GROUP_PAD_GAP_MM)
    cells = int(math.ceil((size + float(router.fields.hole_to_hole)) / step - 1e-9))      # give_groups' pitch, in cells
    askew = int(math.floor(cells / math.sqrt(2.0) + 0.5))                                 # ... and where a diagonal place lands
    group = np.zeros_like(one)
    for dx, dy in COMPASS:
        reach = cells if dx == 0.0 or dy == 0.0 else askew
        row = clear.copy()
        for number in range(1, max(2, int(count))):
            row &= _shifted(clear, int(dy) * reach * number, int(dx) * reach * number)
        group |= row
    return one & ~group


def _off_the_alone_sites(router, net: str, sources, targets, parameters: dict, count: int) -> Optional[np.ndarray]:
    """B-313 - what the second search of connect_with_groups is closed for: bool [layers, ny, nx], the cells of
    alone_sites on every layer that is NOT a layer of an end of the connection. A via is a step between two layers at
    one cell, and the search takes it only where the cell is open on the layer it arrives at - so no via stands on
    such a cell, while the tracks on the ends' own layers pass as before (the way out of a pad is not closed).
    None where that closes nothing: no such cell, or the ends lie on every layer of the board."""
    alone = alone_sites(router, net, parameters, count)
    if not alone.any():
        return None
    of_the_ends = {int(key[0]) for key in list(sources) + list(targets)}
    others = [index for index in range(len(router.layers)) if index not in of_the_ends]
    if not others:
        return None
    closed = np.zeros((len(router.layers),) + alone.shape, dtype=bool)
    for index in others:
        closed[index] = alone
    return closed


def give_groups(router, pours: Optional["Pours"], net: str, candidates: Sequence[dict], count: int,
                amps: Optional[float]) -> Tuple[List[object], str]:
    """B-313 - every via of a connection the search has just laid gets its GROUP: `count` vias in all for one layer
    change (HR-PWR-01 / E11: as many as the current asks, rules.json). `candidates`: the connection's pieces in the
    order of its way (Router.connect's "candidates").
    The further vias are through vias of the same size, in a row from the first at the distance a group keeps (land
    plus the hole-to-hole distance, on the router's grid), and each is joined to its neighbour ON BOTH LAYERS THE
    CHANGE JOINS by a track piece of the connection's own width there - so that KiCad's connectivity and the judge
    (N-019c: all the vias that join one piece of copper to the rest) read them as ONE layer change. Where the
    connection's own piece covers that stretch already, no second piece is laid on it. Every row goes through the
    exact check with the guards (clearances, holes, pours, an area's edge and its via sites) before it is written;
    the first row that passes is taken (group_sites: along the way first; then the eight directions of the grid,
    compass_sites). Through the plane or region of ANOTHER net a row is first asked to leave that copper between its
    antipads - at the group's own distance, then at the wider ones (GROUP_WIDER_MM) - and only where none has room is
    a row at the group's own distance taken as it is (see the comment at the rows).
    -> (the vias and pieces laid, "") - or ([], why): then nothing of the groups stands (the caller takes the
    connection itself back)."""
    from .core import Transaction
    step = float(router.grid.step)
    laid: List[object] = []
    for index, candidate in enumerate(candidates):
        if candidate["kind"] != "via":
            continue
        at = (float(candidate["at"][0]), float(candidate["at"][1]))
        size, drill = float(candidate["size"]), float(candidate["drill"])
        before = next((piece for piece in reversed(candidates[:index]) if piece["kind"] == "track"), None)
        after = next((piece for piece in candidates[index + 1:] if piece["kind"] == "track"), None)
        own_pad = hole_at_a_pad(router, net, at, drill)
        if before is None or after is None or not _same_place(before["end"], at) or not _same_place(after["start"], at) \
                or before["layer"] == after["layer"]:
            why = (f"the via at ({at[0]:g}, {at[1]:g}) stands on an end of the connection: no piece on both its layers "
                   f"to build a group on")
        elif own_pad is not None:                             # (the search's field lets a hole touch a pad at its slack)
            why = (f"the via at ({at[0]:g}, {at[1]:g}) stands with its hole at pad {own_pad}: no group is built on a via "
                   f"in a pad (HR-MFG-03)")
        else:
            pitch = math.ceil((size + float(router.fields.hole_to_hole)) / step - 1e-9) * step
            why = ""
            # WHERE THE FURTHER VIAS STAND. Through the plane or region of ANOTHER net the antipads of two vias at the
            # group's own distance run into one gap, and a gap that long can pinch islands and slivers off that copper
            # (esc_gate_driver, 2026-12-08: isolated_copper 4 -> 9 in the ground plane on In3.Cu). So a row is first
            # asked to leave that copper between its antipads - the fields' own word, Fields.zone_verdict with the
            # group's other vias taken as laid, the question Router._zone_problems asks for the vias of ONE connection:
            # at the group's own distance (it passes where no such copper lies under it), then at the wider ones. Only
            # where no such row has room is a row at the group's own distance taken as it is - KiCad's check of the
            # board says what the fill then does (the judge of a route refuses copper that adds an error)
            clearance = float(router.parameters(net)["clearance"]) if router.fields.areas else 0.0
            refused = set()                                   # the rows the exact check with the guards has refused
            laid_here = False
            for distance, apart in [(pitch, True)] + [(pitch + wider, True) for wider in GROUP_WIDER_MM] + [(pitch, False)]:
                for sites in (group_sites(at, [before["start"], after["end"]], distance, count - 1)
                              + compass_sites(at, distance, count - 1)):
                    row = tuple(router.grid.cell(*site) for site in sites)
                    if row in refused:                        # (a direction the pieces gave already, or an earlier round)
                        continue
                    pieces: List[dict] = []
                    last = at
                    stand = [(at, size, net)]                 # the vias of this layer change so far, the search's own first
                    through = None
                    at_a_pad = None
                    for site in sites:
                        here = router.grid.xy(*router.grid.cell(*site))
                        here = (float(here[0]), float(here[1]))
                        at_a_pad = at_a_pad or hole_at_a_pad(router, net, here, drill)
                        if apart and router.fields.areas and through is None:
                            through = router.fields.zone_verdict(net, here, size, clearance, stand)
                        stand.append((here, size, net))
                        pieces.append({"kind": "via", "net": net, "at": here, "size": size, "drill": drill,
                                       "layers": candidate.get("layers")})
                        for piece in (before, after):
                            if not _lies_on(piece, last, here):
                                pieces.append({"kind": "track", "net": net, "layer": piece["layer"], "start": last, "end": here,
                                               "width": float(piece["width"])})
                        last = here
                    if at_a_pad is not None:                  # a hole on or at a pad: this row is none (the judge's measure)
                        refused.add(row)
                        why = why or (f"no room for {count} vias at ({at[0]:g}, {at[1]:g}): the hole of one would stand at "
                                      f"pad {at_a_pad} (HR-MFG-03: a hole that touches a pad is in it)")
                        continue
                    if through:                               # (asked again without it in the last round)
                        continue
                    problems = router._problems(pieces)
                    if not problems:
                        transaction = Transaction(router)
                        transaction.lay(pieces)
                        items = transaction.commit()
                        _note(router, items, amps)
                        laid += items
                        laid_here = True
                        break
                    refused.add(row)
                    first = problems[0]
                    why = why or (f"no room for {count} vias at ({at[0]:g}, {at[1]:g}): {first['type']} against "
                                  f"{first['other']} ({first['value']:g} mm, needs {first['limit']:g} mm)")
                if laid_here:
                    break
            why = "" if laid_here else (why or f"no place for {count} vias at ({at[0]:g}, {at[1]:g})")
        if why:
            if laid:
                take_back(router, pours, laid)
            return [], why
    if laid and pours is not None:
        pours.invalidate()
    return laid, ""


def connect_with_groups(router, pours: Optional["Pours"], net: str, sources, targets, parameters: dict, count: int,
                        amps: Optional[float], first_reason: str) -> dict:
    """B-313 (switch V2-VIA-GROUPS, asked by the caller) - one connection of a conductor whose current needs `count`
    vias at a layer change and which found no way on its own layers (`first_reason`: what that search said). The
    search may now change layers - it lays ONE via at each change, at the price of a via as everywhere in this
    module - and every via it laid then gets its group (give_groups). Where one group finds no room, everything this
    connection laid is taken back and it is searched ONCE more with its vias kept off the cells where a single via
    fits and a group does not (_off_the_alone_sites); where that finds no way or no room either, it stays open with
    the first reason and what was missing at the first place. Where the search finds no way with layer changes at all,
    that is what it says (not v1's 'the router lays single vias': here it would have laid a group).
    -> as Router.connect; "groups": the layer changes that got their group."""
    tries, missing, closed = 0, "", None
    for _search in range(GROUP_SEARCHES):
        done = router.connect(net, sources, targets, parameters, closed=closed, via_cost=24.0)
        tries += done["tries"]
        if not done["ok"]:
            break
        changes = sum(1 for candidate in done.get("candidates") or () if candidate["kind"] == "via")
        if not changes:
            return dict(done, tries=tries, groups=0)
        items, why = give_groups(router, pours, net, done["candidates"], count, amps)
        if not why:
            return dict(done, tries=tries, items=list(done["items"]) + items, groups=changes)
        take_back(router, pours, list(done["items"]))
        missing = missing or why
        if closed is not None:
            break
        # once more, with the vias kept off the cells where one fits and a group does not (the search lays its via at
        # the cheapest place, and that is often the pocket beside the pad)
        closed = _off_the_alone_sites(router, net, sources, targets, parameters, count)
        if closed is None:
            break
    if not missing:                                       # the search found no way WITH layer changes either: said - v1's
        own = str(done.get("reason") or "")               # sentence 'the router lays single vias' is not true of this run
        missing = ("the search finds no way with layer changes either" if own in ("", first_reason)
                   else f"with layer changes the search says: {own}")
    return {"ok": False, "tries": tries,
            "reason": f"{first_reason} - a layer change of its current needs {count} vias at one, and {missing}"}


@contextlib.contextmanager
def trying():
    """B-313 - inside it the router of an AREA may try its connections with groups of vias: the round that is routed
    once more, as the try beside the plain one. It is the `routing` of the try "via_groups" in pcbx.area.tries (D-077:
    ONE comparison for every 'one more try' of an area's round lives there, not here)."""
    _GROUPS_TRIED[0] += 1
    try:
        yield
    finally:
        _GROUPS_TRIED[0] -= 1


def groups_on(router=None) -> bool:
    """B-313 - are groups of vias tried now, for this router? The switch V2-VIA-GROUPS is on - and for the router of an
    AREA (pcbx.route.confined: `router.area`) only inside the one more try of its round (trying()): no judge stands
    behind an area's round, so there the groups are never laid INSTEAD of the plain round, whoever calls
    pcbx.route.confined and whether or not the rounds have their try (pcbx.area.tries.round_with: the plain round,
    the round once more inside trying(), and the one comparison of the two - fewer failing rows and no type of DRC
    error more, or the plain round stands). The board's own router (`pcbx route`: every checkpoint of its copper goes
    before the judge) asks the switch alone."""
    if not improve.on(VIA_GROUP_SWITCH):
        return False
    return getattr(router, "area", None) is None or _GROUPS_TRIED[0] > 0


def asks_for_groups(result: dict) -> List[str]:
    """B-313 - the failing rows of a round's result (pcbx.route.confined's `open`) that a group of vias could close:
    those v1 ends with 'its current needs N vias at one and the router lays single vias' - '<net> | <ends>' each. The
    `asks` of the try "via_groups" (pcbx.area.tries): no such row, no second round."""
    return [f"{row.get('net')} | {' - '.join(str(end) for end in row.get('ends') or [])}" for row in result.get("open") or []
            if "vias at one and the router lays single vias" in str(row.get("said") or row.get("reason") or "")]


def _a_via_may_stand(router, net: str, parameters: dict, targets, asked: dict) -> bool:
    """C-615 - may a via of the net stand on ANY of these target cells? The very field Router.connect searches with
    (Fields.via_ok), at the looser of its two slacks: a via lands on a target cell or nowhere (no other layer is open to
    the connection), so where the field says no for every one of them that search can only end 'no path' - after it
    has flooded the pad's whole layer four times - and the caller need not start it. A target on a layer the
    connection may use itself needs no via: True.
    `asked` is the caller's memory of that field, {} at first: the field is read for the whole board (0.1 s on a large
    one), so it is kept from one pad to the next for as long as the router's copper is what it was - not one item laid,
    not one taken back (`router.laid`: its length and its last item) - and read anew after that.
    Behind the switch V2-HANGING-VIA-ASK; off: True (the search decides, as before)."""
    from .. import improve
    if not improve.on(ASK_FIRST_SWITCH):
        return True
    names = router.fields.layers
    if any(names[key[0]] in parameters["allowed"] for key in targets):
        return True
    size, drill, clearance = float(parameters["via"][0]), float(parameters["via"][1]), float(parameters["clearance"])
    last = router.laid[-1] if router.laid else None
    stamp = (net, size, drill, clearance, len(router.laid))
    if asked.get("stamp") != stamp or asked.get("last") is not last:
        asked["field"] = router.fields.via_ok(net, size, drill, clearance, float(router.grid.step) / 2.0, router.in_pad)
        asked["stamp"], asked["last"] = stamp, last
    vias = asked["field"]
    return any(bool(vias[key[1], key[2]]) for key in targets)


def join_to_plane(router, pours: Pours, net: str, pad, count: Optional[int] = None, only: Optional[Sequence[int]] = None,
                  stub: bool = True, asked: Optional[dict] = None) -> dict:
    """Join one pad to a pour or plane of its net on another layer: a stub sized for the pad's own current and as many
    vias as that current needs (`count`: another number of vias - one for a pad that a pour holds as well: the vias
    of one piece of copper share its current, N-019c; `only`: the layers whose copper counts as the plane; `stub`
    False: only a via that needs no track - in the copper of the pad itself or of the small fill that holds it;
    `asked`: C-615 - the caller's memory of the via field, {} at first: with it, and the switch V2-HANGING-VIA-ASK on,
    a via in the pad's own copper is searched for only where that field lets one stand).
    -> {"ok", "items", "vias", "wanted", "own": vias the pad's own current needs, "reason"} - and "passed_at_once": True
    where the field said that no via may stand and no search was started for this pad"""
    entry = router.rules_json["nets"].get(net) or {}
    own = _pad_current(router, net, pad)
    parameters = dict(router.parameters(net))
    parameters["widths"] = _widths(router, net, own)
    neck = (entry.get("neck") or {}).get(pad.name)
    if neck:                                              # the stub is short: it may be as narrow as the pad (N-016 (5))
        parameters["widths"] = [min(width, max(float(neck["width_mm"]), 0.0)) if router.layers[number] in pad.copper_layers else width
                                for number, width in enumerate(parameters["widths"])]
    parameters["allowed"] = [layer for layer in pad.copper_layers if layer in router.layers]
    needed = 1
    if own and entry.get("via"):
        per_via = float(entry["via"].get("amps_per_via") or 0.0)
        needed = max(1, int(math.ceil(own / per_via - 1e-9))) if per_via > 0 else int(entry["via"].get("count") or 1)
    count = needed if count is None else max(1, int(count))
    # (a) the pad and the small fill of its own net that holds it are one piece of copper: the via may stand in either
    sources = router.cells({"items": [pad], "fills": router.own_fills(net, pad)})
    in_copper = not stub
    if count > 1 and stub:
        # B-303: several vias from ONE pad - their stubs are ways beside each other, and each is read with the net's
        # whole current (N-011: a mesh; no neck of N-016 (5) there). So the stubs are laid at the width for that
        # current; and where no track can be that wide, only vias that need no stub are laid - in the pad's own
        # copper (esc_rev1, 2026-12-02: 18 vias with 18 stubs of 1.65 mm for a pad of 24.7 A, all taken back)
        from .core import MAX_TRACK_MM
        full = _widths(router, net, None)
        if min((width for name, width in zip(router.layers, full) if name in parameters["allowed"]), default=0.0) > MAX_TRACK_MM:
            in_copper = True
        else:
            parameters["widths"], neck = full, None
    under = {(key[1], key[2]) for key in sources}
    items: List[object] = []
    closed = np.zeros(router.fields.d1.shape, dtype=bool)
    reason = ""
    passed = False                                        # C-615: the via field said no - no search was started for this pad
    for _number in range(count):
        targets = pours.targets(net, pad, only=only)
        targets = {key: value for key, value in targets.items() if not closed[key]}
        if in_copper:
            targets = {key: value for key, value in targets.items() if (key[1], key[2]) in under}
            if not targets:
                reason = reason or (f"a stub from {pad.name} to a via would be read with the net's whole current (N-011: a way beside "
                                    f"its pour, or beside the stub of the next via) and no track can be that wide; no room for "
                                    f"{'the via' if count == 1 else f'{count} vias'} in the copper of {pad.name} itself")
                break
            if asked is not None and not _a_via_may_stand(router, net, parameters, targets, asked):
                # C-615: the search of Router.connect could only end 'no path' - after it has flooded the pad's whole layer (the
                # row lumenpnp_mobo.route, 2026-12-08: 338 GND pads, 180.9 s - the net's whole HANGING_BUDGET_S - for no via)
                reason = reason or NO_VIA_STANDS.format(pad=pad.name)
                passed = not items
                break
        if not targets:
            reason = reason or f"no copper of {net} on another layer within {PLANE_WINDOW_MM:g} mm of {pad.name}"
            break
        done = router.connect(net, sources, targets, parameters, closed=closed, via_cost=6.0)
        if done["ok"] and neck and narrow_length(router, net, done["items"]) > NECK_RUN_MAX_MM:
            # the stub came out longer than a neck may be (HR-MFG-02): taken back and laid at the stub's own width
            take_back(router, pours, done["items"])
            done = router.connect(net, sources, targets, {**parameters, "widths": _widths(router, net, own)}, closed=closed, via_cost=6.0)
        if not done["ok"]:
            reason = done["reason"]
            break
        items += done["items"]
        _note(router, done["items"], own)
        pours.invalidate(net)                             # the net's own pours and planes stand as they are
        for item in done["items"]:                        # the next via of the group keeps its distance from this one
            if type(item).__name__ == "Via":
                reach = int(math.ceil((item.size + float(router.fields.hole_to_hole)) / router.grid.step))
                ix, iy = router.grid.cell(item.x, item.y)
                closed[:, max(0, iy - reach):iy + reach + 1, max(0, ix - reach):ix + reach + 1] = True
    vias = sum(1 for item in items if type(item).__name__ == "Via")
    out = {"ok": vias >= count, "items": items, "vias": vias, "wanted": count, "own": needed, "reason": reason}
    if passed:
        out["passed_at_once"] = True                      # (the key is there only then: without the switch nothing differs)
    return out


def neck_escape(router, net: str, pad, neck: dict, trunk: List[float]) -> Optional[Dict[Tuple[int, int, int], Pt]]:
    """A pad narrower than the trunk leaves through a neck as wide as the pad (N-016 (5)): a short piece from the pad
    to the nearest place where the trunk fits. -> the cells of its far end (where the trunk has to arrive), or None."""
    grid, fields = router.grid, router.fields
    parameters = dict(router.parameters(net))
    layers = [layer for layer in pad.copper_layers if layer in router.layers]
    parameters["widths"] = [float(neck["width_mm"]) if name in layers else width for name, width in zip(router.layers, trunk)]
    parameters["allowed"] = layers
    free = fields.passable(net, [width / 2.0 for width in trunk], parameters["clearance"], 0.0, layers)
    reach = 0.9 * float(neck.get("length_mm") or NECK_SEARCH_MM)
    window = grid.window(pad.pos[0] - reach, pad.pos[1] - reach, pad.pos[0] + reach, pad.pos[1] + reach)
    if window is None:
        return None
    iy0, iy1, ix0, ix1 = window
    xs, ys = grid.centres(window)
    away = np.hypot(xs - pad.pos[0], ys - pad.pos[1])
    targets: Dict[Tuple[int, int, int], Optional[Pt]] = {}
    for name in layers:
        layer = fields.layer_index[name]
        # only where the trunk can go on from: a pocket beside the pad that the trunk fits into but cannot leave is no way out
        labels, count = ndimage.label(free[layer] != 0)
        sizes = np.bincount(labels.ravel(), minlength=count + 1)
        open_room = np.isin(labels[iy0:iy1, ix0:ix1], np.nonzero(sizes * grid.step ** 2 >= NECK_ROOM_MM2)[0][1:] if count else [])
        ring = (away >= max(float(pad.w), float(pad.h)) / 2.0 + trunk[layer] / 2.0) & (away <= reach) & open_room
        for iy, ix in zip(*np.nonzero(ring)):
            targets[(layer, int(iy) + iy0, int(ix) + ix0)] = None
    if not targets:
        return None
    done = router.connect(net, router.cells({"items": [pad]}), targets, parameters, via_cost=1e6)
    if not done["ok"] or not done["items"]:               # no way out, or the pad already lies in open room (nothing to lay)
        return None
    if narrow_length(router, net, done["items"]) > NECK_RUN_MAX_MM:
        take_back(router, None, done["items"])            # the way out winds: longer than a neck may be (HR-MFG-02)
        return None
    _note(router, done["items"], None)
    last = done["items"][-1]
    ix, iy = grid.cell(*last.end)
    return {(fields.layer_index[last.layer], iy, ix): (float(last.end[0]), float(last.end[1]))}


def _widen(router, track, width: float):
    """Lay a track of this router again with another width (same ends, same layer): the old one leaves the board and
    the indexes, the new one comes in through a transaction. -> the new track"""
    from .core import Transaction
    locked = bool(getattr(track, "locked", False))
    capacity = router.capacity.pop(track.uuid, None)
    candidate = {"kind": "track", "net": track.net, "layer": track.layer, "start": tuple(track.start), "end": tuple(track.end),
                 "width": float(width)}
    router.exact.remove(track)
    if router.connectivity is not None:
        router.connectivity.remove(track)
    router.board.remove(track)
    router.laid[:] = [item for item in router.laid if item is not track]
    transaction = Transaction(router)
    transaction.lay([candidate])
    laid = transaction.commit()
    if not laid:                                          # a track of that width lies there already: that one is it
        return None
    new = laid[0]
    if locked:
        router.board.set_locked(new, True)
    if capacity is not None:
        router.capacity[new.uuid] = capacity
    return new


def fit_to_the_judge(router, pours: Optional["Pours"], net: str, rounds: int = 3) -> dict:
    """The copper this router laid on a net with a current, made to pass the judge's reading of it before the judge is
    asked (small_for_the_judge; HR-PWR-01, N-011): a track piece that is too narrow for the current the judge reads -
    a stub that is no bridge counts with the net's whole current - is laid again at the width it needs where the exact
    check allows that width there; what cannot be made wide enough, and a layer change with fewer vias than its
    current needs, goes with its piece of copper from pad to pad (pcbx.route.ripup.pieces_of): an open connection with
    its reason instead of a refused board (h743_fc, 2026-12-01: /5V_BEC laid and refused three times in one run).
    -> {"widened": n, "taken_back": n items, "reasons": [text]}"""
    from .core import MAX_TRACK_MM
    from .ripup import branches_of, pieces_of, refresh
    out = {"widened": 0, "taken_back": 0, "reasons": []}
    # B-303R: what cannot be made wide enough goes by BRANCH - the piece that is too narrow and what then
    # dangles - and the net is read again; only the last round takes the whole piece from pad to pad, so that the
    # function ends as it always did: with nothing on the net it knows to be too small. (K-501: 1420 items laid and
    # taken back here, by whole pieces - automation.route 308 of GND at once for '0.2 mm where the judge reads 2 A'.)
    # The FIT_ROUNDS_BY_BRANCH more rounds are there from the first piece that has to go
    by_branch, _round = False, 0
    while _round < rounds + (FIT_ROUNDS_BY_BRANCH if by_branch else 0):
        found = small_for_the_judge(router, net)
        if not found:
            break
        doomed: set = set()
        widened = 0
        for entry in found:
            if entry["kind"] == "vias":
                doomed |= {via.uuid for via in entry["items"]}
                at = entry["items"][0]
                out["reasons"].append(f"taken back at ({at.x:.2f}, {at.y:.2f}): {entry['all']} via(s) where the judge reads "
                                      f"{entry['amps']:g} A ({entry['why']}) - {entry['needs']} are needed (E11)")
                continue
            track = entry["item"]
            needs = float(entry["needs"])
            candidate = {"kind": "track", "net": net, "layer": track.layer, "start": tuple(track.start), "end": tuple(track.end),
                         "width": needs}
            if needs <= MAX_TRACK_MM and not router._problems([candidate]):
                _widen(router, track, needs)
                widened += 1
            else:
                doomed.add(track.uuid)
                out["reasons"].append(f"taken back on {track.layer} at ({(track.start[0] + track.end[0]) / 2:.2f}, "
                                      f"{(track.start[1] + track.end[1]) / 2:.2f}): {track.width:g} mm where the judge reads "
                                      f"{entry['amps']:g} A ({entry['why']}) and {needs:g} mm have no room")
        out["widened"] += widened
        if doomed:
            by_branch = True
            last = _round + 1 >= rounds + FIT_ROUNDS_BY_BRANCH
            uuids = pieces_of(router, router.board, doomed) if last else branches_of(router, router.board, doomed)
            items = [item for item in router.laid if item.uuid in uuids]
            for item in items:
                router.board.remove(item)
            refresh(router)
            out["taken_back"] += len(items)
            if pours is not None:
                pours.unrelease(net)                      # a pad that lost its own way hangs on its pour again
        if pours is not None:
            pours.invalidate()
        if not widened and not doomed:
            break
        _round += 1
    if out["widened"] or out["taken_back"]:
        router.log(f"judge-fit {net}: {out['widened']} track piece(s) laid again at the width the judge reads for them, "
                   f"{out['taken_back']} item(s) taken back" + (f" - {out['reasons'][0]}" if out["reasons"] else ""))
    return out


def fit_again(router, pours: Optional["Pours"], nets: Sequence[str]) -> Dict[str, dict]:
    """The nets with a current once more, at the end of a stage. Copper laid AFTER a net's own turn changes what the
    judge reads for it: a pour that later tracks parted leaves each of its pieces its own few vias, a stub that lay in
    fill lies bare (fills_of_today). -> {net: what fit_to_the_judge did} for the nets where it did something."""
    out: Dict[str, dict] = {}
    for net in nets:
        if not (router.rules_json["nets"].get(net) or {}).get("amps") or not any(item.net == net for item in router.laid):
            continue
        fitted = fit_to_the_judge(router, pours, net)
        if fitted["widened"] or fitted["taken_back"]:
            out[net] = fitted
            result = router.results.get(net)
            if result is not None:
                result["items"] = [item for item in router.laid if item.net == net]
                if fitted["taken_back"]:
                    groups = router.groups(net) if pours is None else pours.merge(net, router.groups(net))
                    left = max(0, len(groups) - 1)
                    result["open"], result["routed"] = left, max(0, int(result.get("connections") or 0) - left)
                    result["reasons"] = list(result.get("reasons") or []) + fitted["reasons"][:4]
    return out


def _way_on(neck: dict, fill, width: float) -> bool:
    """Is the way of a neck inside a fill (an entry of checks_current.measured_necks(..., locate=True)) at least `width`
    wide on `fill` - the parts of it that lie at the neck's piece? (the judge's own `joined` on the thinned fill)"""
    from ..checker import checks_current
    parts = [part for part in checks_current.copper._polygons(fill) if part.intersects(neck["_piece"])] if fill is not None else []
    if not parts:
        return False
    polygon = unary_union(parts) if len(parts) > 1 else parts[0]
    return bool(checks_current.joined(checks_current.copper._polygons(polygon.buffer(-width / 2.0)), neck["_side"], neck["_rest"], width))


def _ways_on_their_piece(asked: Sequence[Tuple[dict, float]]) -> List[bool]:
    """_way_on(neck, neck["_piece"], width) for MANY necks (C-619): [(neck, width)] -> [is the way that wide on the
    neck's own piece of today's fill?]. The necks of one piece that ask the same width share ONE thinning of the piece -
    the judge's shared walk (checks_current.widest_ways, K-022) with no halving: its first step IS `joined` on the piece
    thinned by the width, the question _way_on asks. The answers are _way_on's, neck by neck."""
    from ..checker import checks_current
    found = [False] * len(asked)
    polygons: Dict[int, object] = {}
    together: Dict[Tuple[int, float], List[int]] = {}
    for position, (neck, width) in enumerate(asked):
        piece = neck["_piece"]
        if id(piece) not in polygons:
            parts = [part for part in checks_current.copper._polygons(piece) if part.intersects(piece)] if piece is not None else []
            polygons[id(piece)] = (unary_union(parts) if len(parts) > 1 else parts[0]) if parts else None
        if polygons[id(piece)] is not None:
            together.setdefault((id(piece), float(width)), []).append(position)
    for (piece, width), positions in together.items():
        sides = [(asked[position][0]["_side"], asked[position][0]["_rest"]) for position in positions]
        for position, widest in zip(positions, checks_current.widest_ways(polygons[piece], sides, width, 0)):
            found[position] = bool(widest >= width)       # (widest_ways answers `width` where the way is there, else 0)
    return found


def _lost_room(neck: dict, before, now, width: float):
    """Where the centre line of a way `width` wide between the two sides of a neck ran on `before` (the fill of the
    input) and can run on NO part of `now` (the zone's whole fill on the result): the room that copper took, or None.
    (As the judge's _across_the_way looks for the copper to name: what took this room squeezed the way. Room that
    lies in another part of today's fill is not gone - the copper that parts the two is found in what lies between.)"""
    from ..checker import checks_current
    half = width / 2.0
    there = [part for part in checks_current.copper._polygons(before) if part.intersects(neck["_piece"])]
    if not there:
        return None
    at_mine, at_rest = neck["_side"].buffer(half + 0.05), neck["_rest"].buffer(half + 0.05)
    room = [part for part in checks_current.copper._polygons(unary_union(there).buffer(-half))
            if part.intersects(at_mine) and part.intersects(at_rest)]
    if not room:
        return None
    lost = unary_union(room).difference((now if now is not None else neck["_piece"]).buffer(-half))
    return None if lost.is_empty else lost


def _lost_at_the_rings(neck: dict, before, now, reach: float):
    """The copper of the input's fill that is on NO part of today's fill of the zone and took something from the rings
    round a neck's side: of `before` less `now`, the connected pieces that reach into the rings (a thermal spoke that
    KiCad dropped is gone whole - the via stands at its far end, not in the rings). None: nothing is gone there - the
    neck is narrower because its piece of fill was parted and the rest of the copper hangs on another part."""
    from ..checker import checks_current
    side = neck["_side"]
    x0, y0, x1, y1 = side.bounds
    there = [part for part in checks_current.copper._polygons(before) if part.intersects(neck["_piece"])]
    if not there:
        return None
    window = shapely.clip_by_rect(unary_union(there), x0 - reach - 2.0, y0 - reach - 2.0, x1 + reach + 2.0, y1 + reach + 2.0)
    gone = window.difference(now) if now is not None else window.difference(neck["_piece"])
    band = side.buffer(reach)
    parts = [part for part in checks_current.copper._polygons(gone) if part.area >= SQUEEZE_CRUMB_MM2 and part.intersects(band)]
    return unary_union(parts) if parts else None


def _between(neck: dict, now, reach: float):
    """Where the copper stands that parted a neck's piece of fill from the other parts of today's fill that lie in the
    rings round its side: what is within `reach` of the piece AND of such a part (the channel between them), or None."""
    from ..checker import checks_current
    if now is None:
        return None
    piece, band = neck["_piece"], neck["_side"].buffer(checks_current.RINGS[-1] + 0.1)
    others = [part for part in checks_current.copper._polygons(now)
              if part.intersects(band) and part.area >= SQUEEZE_CRUMB_MM2 and part.distance(piece) > 1e-6]
    if not others:
        return None
    x0, y0, x1, y1 = band.bounds
    near = shapely.clip_by_rect(piece.buffer(reach), x0 - reach, y0 - reach, x1 + reach, y1 + reach)
    channel = near.intersection(unary_union(others).buffer(reach))
    return None if channel.is_empty else channel


def _narrower(router, net: str, context, graph, reference: Dict[Tuple[str, str], object], only: Optional[set],
              remembered: Optional[dict] = None, today: Optional[Callable] = None) -> List[dict]:
    """The reading behind narrower_on_the_fill: the necks of `graph` (the judge's graph of `net` on `context`) that are
    below the width of their current and narrower than at the same place on `reference` ({(uuid of a zone, layer):
    its fill on the input}); `only`: the zones and layers to look at (None: all); `remembered`: the widest ways on
    the reference, kept from one reading to the next (default: with the router); `today(key)`: the zone's whole
    fill on the board that is read, on that layer (all its parts).
    WHAT IS BLAMED - `items`, the copper of other nets this router laid, with `how`:
      "took the copper"           what reaches a side on rings: ALL the copper that took the fill that is gone at the
                                  rings (_lost_at_the_rings) - a spoke KiCad dropped is gone whole;
      "lies across the way"       a way through the fill: what the judge's own search names (_across_the_way) - the
                                  fewest pieces that have to go for the way to be there again; ALL of them;
      "took the room of the way"  that search named nothing: the pieces that took most of the way's room (_lost_room);
      "parts the fill"            nothing is gone and the piece was parted: the copper between the parts (_between).
    For the last two the first pieces are the ones to go. The judge names more for a side that is a piece of a pour:
    every piece of new copper within 1.2 mm of that whole piece (the kept run of 2026-12-02: 31 items named for 12
    findings, 14 of them for a neck that lost 0.13 mm at one place)."""
    from ..checker import checks_current
    zones = {str(zone.uuid): zone for zone in router.board.copper_zones if zone.net == net}
    others = [item for item in router.laid if item.net != net]
    own = float(router.parameters(net)["clearance"])
    if remembered is None:
        remembered = router.__dict__.setdefault("_necks_were", {})
    found: List[dict] = []
    # C-619: every question to the judge's functions is COLLECTED first and then asked for all necks together - the
    # necks of one piece share each thinning of the piece (checks_current.necks_on / widest_ways, K-022), where each
    # neck had a search of its own on the whole piece. The numbers are the same, neck by neck.
    rows: List[dict] = []
    for neck in checks_current.measured_necks(context, graph, locate=True):
        key = (str(neck.get("zone")), neck["layer"])
        if neck.get("at_least") or not neck["ratio"] < 1.0 - 1e-6 or neck.get("_side") is None or (only is not None and key not in only):
            continue
        zone, before = zones.get(key[0]), reference.get(key)
        if zone is None or before is None or before.is_empty:
            continue                                      # a zone this run created, or one without fill on the input
        row = {"neck": neck, "key": key, "zone": zone, "before": before, "ring": neck["kind"].startswith("fill at"), "mark": None}
        if not row["ring"]:
            side, rest = neck["_side"], neck["_rest"]
            row["mark"] = (net, key, neck["kind"], tuple(neck["where"]), round(side.area, 3),
                           tuple(round(value, 2) for value in side.bounds), round(rest.area, 3),
                           tuple(round(value, 2) for value in rest.bounds))
        rows.append(row)
    rings = [row for row in rows if row["ring"]]              # what reaches a side on rings: today's piece, the input's fill
    for row, now, was in zip(rings, checks_current.necks_on([(row["neck"], row["neck"]["_piece"]) for row in rings]),
                             checks_current.necks_on([(row["neck"], row["before"]) for row in rings])):
        row["now"], row["was"] = now, was
    first: Dict[tuple, dict] = {}                         # the widest way on the input's fill: searched once per neck
    for row in rows:
        if not row["ring"] and row["mark"] not in remembered:
            first.setdefault(row["mark"], row)
    if first:
        widths = checks_current.necks_on([(row["neck"], row["before"]) for row in first.values()], ruler=NECK_RULER_MM)
        for mark, width in zip(first, widths):
            remembered[mark] = width
    ways = [row for row in rows if not row["ring"] and remembered[row["mark"]] is not None
            and remembered[row["mark"]] - NECK_KEPT_MM > 0.02]
    for row, there in zip(ways, _ways_on_their_piece([(row["neck"], remembered[row["mark"]] - NECK_KEPT_MM) for row in ways])):
        row["way_today"] = there                          # is the way of the input still there on today's piece?
    for row in rows:
        neck, key, zone, before, ring = row["neck"], row["key"], row["zone"], row["before"], row["ring"]
        if ring:
            now, was = row["now"], row["was"]
            if now is None or was is None or not now < was - NECK_KEPT_MM:
                continue
        else:
            was = remembered[row["mark"]]
            if was is None or was - NECK_KEPT_MM <= 0.02 or row["way_today"]:
                continue
            now = float(neck["width_mm"])                 # (what measured_necks found: exact to its seven halvings)
        kept = float(zone.clearance) if zone.clearance is not None else 0.0
        whole = today(key) if today is not None else None
        near, how = [], "took the copper"
        if not ring:
            # a way through the fill: the judge's own search for the copper that lies across the way it had on the
            # input - the fewest pieces that have to go for the way to be there again (pcbx.checker.gate._across_the_way)
            try:
                from ..checker import gate as judge_gate
                run_copper = types.SimpleNamespace(tracks=[item for item in others if hasattr(item, "start")],
                                                   vias=[item for item in others if not hasattr(item, "start")], zones=[],
                                                   after=types.SimpleNamespace(rules=None))
                across = judge_gate._across_the_way(run_copper, net, {"neck": neck, "reference": before, "was": float(was),
                                                                      "now": float(now)}, max(kept, own))
                near = [(float(number), str(item.uuid), item) for number, (_distance, _text, item) in enumerate(across)]
                how = "lies across the way"
            except Exception:                             # noqa: BLE001 - the judge's helper changed: the room it took, below
                near = []
        if not near:
            half = 0.0 if ring else (float(was) - NECK_KEPT_MM) / 2.0
            lost = (_lost_at_the_rings(neck, before, whole, checks_current.RINGS[-1] + 0.1) if ring
                    else _lost_room(neck, before, whole, float(was) - NECK_KEPT_MM))
            how = "took the copper"
            if lost is None and whole is not None:        # nothing is gone: the piece was parted
                lost, how = _between(neck, whole, kept + float(zone.min_thickness or 0.0) + 1.0), "parts the fill"
                half = 0.0
            for item in others if lost is not None else []:
                if neck["layer"] in item.layers:
                    grown = item.shape.buffer(max(kept, own, float(router.parameters(item.net)["clearance"])) + half + 0.05)
                    if grown.intersects(lost):
                        near.append((-float(grown.intersection(lost).area), str(item.uuid), item))
            if not ring and how == "took the copper":
                how = "took the room of the way"          # (not the judge's search: the pieces that took most, first)
        near.sort(key=lambda entry: entry[:2])
        at = neck.get("at") or neck["where"]
        found.append({"neck": neck, "zone": zone, "layer": neck["layer"], "ring": ring, "now": float(now), "was": float(was), "how": how,
                      "said": f"it squeezes the pour of {net}: {neck['kind']} on {neck['layer']} at ({at[0]:.2f}, {at[1]:.2f}) would have "
                              f"{now:.3f} mm where the input has {was:.3f} mm, and {neck['amps']:g} A need {neck['required_mm']:.2f} mm "
                              f"(HR-PWR-01)",
                      "items": [item for _area, _uuid, item in near]})
    return found


def judge_context(filled, classes, currents, planes):
    """The judge's own context (pcbx.checker.context.Context) of a board KiCad has filled, with the classes, currents
    and planes the run hands to the judge - what narrower_on_the_fill and small_on_the_fill read."""
    from ..checker.context import Context
    return Context(board_path=filled.path, board=filled, classes=classes, currents=currents, planes=planes)


def small_on_the_fill(router, context) -> Dict[str, List[dict]]:
    """HR-PWR-01 (a) and (c) read BEFORE the judge is asked, on the board KiCad filled (`context`: judge_context): the
    track pieces of this run that are too narrow for the current the judge reads for them, and the layer changes made
    of this run's vias alone that have fewer vias than their current needs - with the judge's own functions
    (checks_current.piece_verdict, CopperGraph.judged_via_groups, the frozen calculator), as rule_pwr_01 uses them.
    small_for_the_judge reads the same on an ESTIMATE of the fill while copper is laid; after a take-off or a mend
    nobody read the board again, and the next judgement found it (the kept run of 2026-12-02, judgement 2: 'GND at
    (160.50, 64.88): 14 via(s) ... 16 needed' - 71 items went, all the run had left).
    -> {net: [{"items": [copper of this run], "said"}]}"""
    from ..checker import checks_current
    ours: Dict[str, Dict[str, object]] = {}
    for item in router.laid:
        ours.setdefault(item.net, {})[str(item.uuid)] = item
    out: Dict[str, List[dict]] = {}
    for net in sorted(context.nets_with_current()):
        mine = ours.get(net)
        if not mine:
            continue
        graph = checks_current.copper_graph(context, net)
        found: List[dict] = []
        for number, edge in enumerate(graph.edges):
            if edge["track"] is None or str(edge["uuid"]) not in mine:
                continue
            verdict = checks_current.piece_verdict(context, graph, number)
            if verdict is not None and verdict["ratio"] < 1.0 - 1e-6:
                found.append({"items": [mine[str(edge["uuid"])]],
                              "said": f"{net} on {verdict['layer']} at ({verdict['where'][0]:.2f}, {verdict['where'][1]:.2f}): "
                                      f"{verdict['width_mm']:.3f} mm for {verdict['amps']:g} A ({verdict['why']}), needs "
                                      f"{verdict['required_mm']:.3f} mm (HR-PWR-01)"})
        if graph.vias and any(not hasattr(item, "start") for item in mine.values()):
            calc = checks_current.reference_calc()
            judged, _idle = graph.judged_via_groups()
            for group in judged:
                vias = [graph.vias[number] for number in group["vias"]]
                fresh = [mine[str(via.uuid)] for via in vias if str(via.uuid) in mine]
                if not fresh or len(fresh) != len(vias):
                    continue                              # a layer change of the input (with vias of the run added): inherited
                drill = min(via.drill for via in vias)
                needed = int(calc.via_count(group["amps"], drill, checks_current.PLATING_UM, checks_current.DT_K))
                if len(vias) < needed:
                    x, y = sum(via.x for via in vias) / len(vias), sum(via.y for via in vias) / len(vias)
                    found.append({"items": fresh, "said": f"{net} at ({x:.2f}, {y:.2f}): {len(vias)} via(s) of {drill:g} mm drill for "
                                                          f"{group['amps']:g} A ({group['why']}), {needed} needed (HR-PWR-01)"})
        if found:
            out[net] = found
    return out


def narrower_on_the_fill(router, filled, reference: Dict[Tuple[str, str], object], classes, currents, planes,
                         nets: Optional[Sequence[str]] = None, remembered: Optional[dict] = None, context=None) -> Dict[str, List[dict]]:
    """B-303R - HR-PWR-01 (b) read BEFORE the judge is asked, on a board KiCad has FILLED with this run's copper
    (`filled`, a Board): the necks of the zone fills the input brought that are below the width of their current and
    narrower than at the same place on the fill of the input (`reference`: {(uuid of a zone, layer): fill}) - what the
    judge is about to measure, with its own functions (pcbx.checker.checks_current.measured_necks and neck_on, as
    pcbx.checker.gate.rule_pwr_01 uses them) and its own context (judge_context), for the nets with a current that
    have zone fill on the input (`nets`: only these). The guard of the pours (Squeeze) asks every candidate while
    copper is laid, but it measures less than the judge: the rings round a side as it is SAVED, where the judge's go
    round the side as it is filled NOW (a pour that later copper parted bridges what it did not bridge before), and
    for a side of several terminals not the widest way through the fill at all. Measured with trial tracks and
    KiCad's own fill on esc_rev1 (tmp/builder/b303r_model_check.py): of nine tracks the guard let pass six, the
    judge three.
    -> {net: [{"neck": the judge's entry, "zone", "layer", "ring": a length on rings | a way, "now", "was", "how",
               "said", "items": the copper of other nets of this run that is to blame (_narrower)}]}"""
    from ..checker import checks_current
    context = judge_context(filled, classes, currents, planes) if context is None else context
    there = {key[0] for key in reference}
    now = {(str(zone.uuid), layer): zone.fill(layer) for zone in filled.copper_zones if zone.net for layer in zone.layers}
    out: Dict[str, List[dict]] = {}
    for net in sorted(context.nets_with_current()):
        if (nets is not None and net not in nets) or not any(str(zone.uuid) in there for zone in filled.copper_zones if zone.net == net):
            continue
        graph = checks_current.copper_graph(context, net)
        if not graph.pieces:
            continue
        found = _narrower(router, net, context, graph, reference, None, remembered, today=now.get)
        if found:
            out[net] = found
    return out


def _hanging_pads(router, net: str, pads: Sequence[object], plane_names: set) -> set:
    """Names of the pads of `net` that hang on a pour and nothing else: KiCad's fill joins them (a board that came
    filled), they have no copper on a layer of `plane_names` (the planes of the net: layers without tracks), and no
    track or via of the net touches them."""
    connectivity = router.connectivity
    if connectivity is None:
        return set()
    graph = connectivity.graph(net)
    out = set()
    for pad in pads:
        if set(pad.copper_layers) & plane_names:
            continue
        key = connectivity.item_id(pad)
        if key is None or key not in graph:
            continue
        kinds = [connectivity.item(other) for other in graph[key]]
        if any(isinstance(item, tuple) for item in kinds) and not any(type(item).__name__ in ("Track", "Via") for item in kinds):
            out.add(pad.name)
    return out


def _named(group: dict) -> str:
    """What a piece of a net's copper is called in a reason: its first pad - or, for copper that joins no pad (a track
    the board or a stage before this one left dangling: pcbx.route.core.Router.groups lists it on a board that came
    filled), the place of that copper."""
    if group.get("pads"):
        return group["pads"][0].name
    points = [point for point in (group.get("cells") or {}).values() if point is not None]
    for item in group.get("items") or ():
        points.append(tuple(item.start) if type(item).__name__ == "Track" else (item.x, item.y))
    if points:
        return f"copper without a pad at ({points[0][0]:.2f}, {points[0][1]:.2f})"
    return "copper without a pad"


SENSE_HELD = ("sense line of shunt {shunt}: not laid - HR-PWR-02 wants the two sense tracks of a shunt as a pair (the shorter "
              "within 0.5 mm of the other over 80 % of its length, 1 mm from power copper) and the router builds no such pair "
              "yet; placing the series resistors side by side at the shunt makes the pair short")


def route_power_net(router, pours: Pours, net: str, kelvin: Optional[dict] = None, hold_sense: bool = True) -> dict:
    """Lay a net with a current (see the module text). `kelvin`: {"shunt": [pad names], "sense": [pad names]} - a
    sense pad takes its signal from the shunt's own pad (HR-PWR-02). With `hold_sense` the sense pads are not
    connected at all (router.held): their lines wait for the pair; without it each leaves from the shunt's pad.
    -> {"net", "connections", "routed", "open", "reasons", "items", "plane_pads", "held"}"""
    entry = router.rules_json["nets"].get(net) or {}
    amps = entry.get("amps")
    result = {"net": net, "connections": 0, "routed": 0, "open": 0, "tries": 0, "reasons": [], "items": [], "plane_pads": 0}
    before_laid = {item.uuid for item in router.laid}
    plane_layers = pours.solid_layers(net)                # a pour on a layer that carries tracks is no plane to rely on
    pads = list(router.board.net_pads().get(net, []))
    held = router.held.setdefault(net, {}) if kelvin and hold_sense else router.held.get(net, {})
    if kelvin and hold_sense:
        # HR-PWR-02 is judged as written: the two sense tracks of a shunt run as a PAIR (the shorter within 0.5 mm of
        # the other on 80 % of its length). Until a pair is built the sense lines are not laid at all: open and logged,
        # never laid against the rule (the coordinator's ruling of 2026-12-01 09:17, as N-017 for HR-PWR-01).
        shunt = sorted({name.rsplit(".", 1)[0] for name in kelvin["shunt"]})
        for name in kelvin["sense"]:
            held[name] = SENSE_HELD.format(shunt=", ".join(shunt))
    # 1. pads over a plane or pour of the net on another layer: a via
    if plane_layers:
        planes_only = pours.plane_layers(net)                  # the layers that carry no tracks: what a pad can count on
        plane_names = {router.fields.layers[layer] for layer in planes_only}
        hanging = _hanging_pads(router, net, pads, plane_names) if planes_only else set()
        from .core import MAX_TRACK_MM
        full_is_a_track = max(_widths(router, net, None), default=0.0) <= MAX_TRACK_MM     # the net's whole current fits a track
        started = time.time()
        asked: dict = {}                                  # C-615: the via field, kept while the router's copper stays as it is
        for pad in sorted(pads, key=lambda item: (item.name in hanging, item.name)):
            if pad.name in held:
                continue
            group = router.group_of(net, pad)
            hangs = pad.name in hanging
            if (len(group["items"]) > 1 or group.get("zone")) and not hangs:
                continue                                  # already joined to something: by copper or by KiCad's fill
            names = set(pad.copper_layers)
            if router.connectivity is None and any(router.fields.layers[layer] in names for layer in plane_layers):
                continue                                  # no fill to ask: a pad on a layer of the pour counts as joined
            if not pours.targets(net, pad, only=planes_only if hangs else None):
                continue                                  # no plane near this pad: it is joined by tracks below
            if hangs:
                # B-313: a pad that only a pour of a layer with tracks holds - no track, no via of its own - gets its own
                # way to the plane, one via (the pour shares the current among the vias of its pads, N-019c). The copper
                # laid afterwards cuts such a pour: h743_fc, 2026-12-01 - the F.Cu pour of /GND in four pieces after the
                # critical nets, "/GND 1 -> 6" (HR-OUT-02), 290 items of 30 nets taken off for it; and a pad with a way
                # of its own is not one the pour is the only way to (the judge's "neck in the fill towards pad").
                # Where the pad's piece of copper is NOT joined to a plane yet - a small zone of the net that nothing
                # ties to it - the via is the only way from that piece to the plane, and the pad gets as many as its
                # own current needs (h743_fc, 2026-12-02: three single vias of /5V_BEC and /VBAT_PAD read with 3 A,
                # "the only way", and taken back)
                if time.time() - started > HANGING_BUDGET_S:
                    break
                on_plane = any(piece[2] in plane_names for piece in group.get("fills") or ())
                # (a stub of such a pad lies beside its pour: the net's whole current for the judge unless it lies IN
                #  the fill - where no track can be wide enough for that current, only a via without a stub is tried)
                done = join_to_plane(router, pours, net, pad, count=1 if on_plane else None, only=planes_only,
                                     stub=not on_plane or full_is_a_track, asked=asked)
                result["items"] += done["items"]
                if done.get("passed_at_once"):                # C-615: said in the result, and once for the net in the log
                    result.setdefault("passed_at_once", {"reason": NO_VIA_STANDS.format(pad="each of these pads"), "pads": []})
                    result["passed_at_once"]["pads"].append(pad.name)
                if done["ok"]:
                    result["stitched"] = result.get("stitched", 0) + 1
                    if done["vias"] >= done["own"]:
                        pours.released.add(pad.name)      # its own current has its vias: its pour may be cut
                continue
            done = join_to_plane(router, pours, net, pad)
            result["items"] += done["items"]
            if done["ok"]:
                result["plane_pads"] += 1
            elif done["reason"]:
                result["reasons"].append(f"{pad.name} to its plane: {done['reason']}")
        if result.get("passed_at_once"):
            passed_pads = result["passed_at_once"]["pads"]
            router.log(f"power {net}: {len(passed_pads)} pad(s) that hang on a pour are passed at once - "
                       + NO_VIA_STANDS.format(pad=", ".join(passed_pads[:8])
                                              + (f" and {len(passed_pads) - 8} more" if len(passed_pads) > 8 else "")))
    # 2. what the pours do not join: the pads with the net's current first (the trunk), then the others (stubs)
    groups = pours.merge(net, router.groups(net))
    result["connections"] = max(0, len(groups) - 1) + result["plane_pads"]
    result["routed"] = result["plane_pads"]
    if len(groups) > 1:
        def weight(group: dict) -> float:
            values = [_pad_current(router, net, pad) for pad in group["pads"]]
            return sum(value for value in values if value) if amps else 0.0
        # (a group may be copper that joins no pad: a track the board, or a stage before this one, left dangling)
        groups.sort(key=lambda group: (-weight(group), -len(group["items"]), min((pad.name for pad in group["pads"]), default="")))
        full = float(amps) if amps else None
        # CASE-036: a net that has its region on the power layer is not laid as a trunk through the signal layers inside
        power_layer = (router.plan or {}).get("power_layer")
        outer_only = None
        if power_layer and power_layer in router.fields.layer_index and router.fields.layer_index[power_layer] in plane_layers:
            outer_only = [router.layers[0], router.layers[-1], power_layer]
        heavy = [group for group in groups if full is None or weight(group) >= full - 1e-12] or groups[:1]
        light = [group for group in groups if group not in heavy]
        necks = entry.get("neck") or {}
        escaped: Dict[int, dict] = {}
        if full is not None and len(heavy) > 1:           # a single pad narrower than the trunk: its neck first
            for group in heavy:
                if len(group["items"]) == 1 and group["pads"] and group["pads"][0].name in necks:
                    cells = neck_escape(router, net, group["pads"][0], necks[group["pads"][0].name], _widths(router, net, None))
                    if cells:
                        escaped[id(group)] = cells

        def carries(item) -> bool:
            """Is this copper sized for the net's whole current? A pad is; copper of the input is taken to be; what this
            router laid says what it was laid for (`capacity`): a stub or the single via of a pad that needs little is not."""
            if full is None or type(item).__name__ == "Pad":
                return True
            return float(router.capacity.get(item.uuid, float("inf"))) >= full - 1e-9

        def cells_of(group: dict, trunk_only: bool = True) -> Dict[Tuple[int, int, int], Pt]:
            if id(group) in escaped:
                return escaped[id(group)]                      # the far end of a neck stands for its pad
            if not trunk_only:
                return router.cells(group)
            # (c) a trunk ends on copper for the whole current: on trunk copper, on a pad, on a via group built for that
            #     current - never on the single via of a pad that needs less (the judge: "1 via for 3 A (the only way)")
            return router.cells({"items": [item for item in group["items"] if carries(item)]})

        def base_parameters(current: Optional[float]) -> dict:
            parameters = dict(router.parameters(net))
            parameters["widths"] = _widths(router, net, current)
            one_via = router.single_via(net, current)        # C-804 (v1's B-326; only where rules.json names one, V2-L728):
            if one_via is not None:                          # a layer change of THIS conductor needs a group, and ONE via
                parameters["via"] = one_via                  # of that size carries its current - the search lays that one
            if outer_only:
                parameters["allowed"] = [layer for layer in parameters["allowed"] if layer in outer_only] or parameters["allowed"]
            return parameters

        # a. the trunk: the pads that carry the net's current, joined piece by piece. Every piece tries to reach any
        #    other; one that cannot get out (a pin boxed in by copper laid before) stays behind with its reason - it
        #    does not keep the others from being joined (a ground net of forty separate pads is one such trunk).
        pieces = [{"cells": dict(cells_of(group)), "all": dict(cells_of(group, False)), "pads": list(group["pads"]), "stuck": ""}
                  for group in heavy]
        trunk_parameters = base_parameters(None)
        least = [float(entry["width_min_mm"][layer]) for layer in router.layers] if entry.get("width_min_mm") else None
        # HR-PWR-01 / E11: a layer change of a conductor needs as many vias as its current asks for (rules.json). The
        # search lays ONE via, so a conductor whose current needs a group stays on its layer (the pads over a plane
        # got their group above, join_to_plane); a single via there is refused by the judge - public_motormonster,
        # 2026-12-01: 11 to 15 of them, with their whole nets taken off again
        from .core import NO_VIA_COST

        def via_cost_for(current: Optional[float]) -> float:
            if router.single_via(net, current) is not None:  # (C-804: ... and so this conductor may change layers)
                return 24.0
            return 24.0 if router.vias_needed(net, current) <= 1 else NO_VIA_COST

        def said(reason: str, current: Optional[float]) -> str:
            if via_cost_for(current) < NO_VIA_COST or not reason.startswith("no path") or " vias at one, and " in reason:
                return reason                             # (the last: B-313 tried a group and says itself what was missing)
            return (f"{reason} - without a layer change: its current needs {router.vias_needed(net, current)} vias at one "
                    f"and the router lays single vias")

        def with_a_group(done: dict, sources, ends, parameters: dict, current: Optional[float]) -> dict:
            """B-313 (switch V2-VIA-GROUPS): a connection that found NO PATH on its own layers because a layer change
            of its current needs a group of vias is tried once more with layer changes, each of which then gets its
            group (connect_with_groups). Asked only for such a connection: every other one is laid as before."""
            if done["ok"] or via_cost_for(current) < NO_VIA_COST or not done["reason"].startswith("no path") \
                    or not groups_on(router):
                return done
            again = connect_with_groups(router, pours, net, sources, ends, parameters, router.vias_needed(net, current),
                                        current, done["reason"])
            result["tries"] += again["tries"]
            if again["ok"]:
                result["via_groups"] = int(result.get("via_groups") or 0) + int(again.get("groups") or 0)
            return again
        while len(pieces) > 1:
            free_pieces = [piece for piece in pieces if not piece["stuck"]]
            if not free_pieces:
                break
            piece = min(free_pieces, key=lambda item: (len(item["pads"]), min((pad.name for pad in item["pads"]), default="")))
            owner: Dict[Tuple[int, int, int], int] = {}
            targets: Dict[Tuple[int, int, int], Pt] = {}
            for number, other in enumerate(pieces):
                if other is not piece:
                    for key, point in other["cells"].items():
                        targets[key] = point
                        owner[key] = number
            done = router.connect(net, piece["cells"], targets, trunk_parameters, via_cost=via_cost_for(None))
            result["tries"] += done["tries"]
            done = with_a_group(done, piece["cells"], targets, trunk_parameters, None)
            if not done["ok"] and least and any(width < laid - 1e-9 for width, laid in zip(least, trunk_parameters["widths"])):
                # no room at the width the project prefers: the least width the current allows (never below it) -
                # but only as a neck: a run of 2 mm or more below the class width is not laid (HR-MFG-02)
                first_try = done
                done = router.connect(net, piece["cells"], targets, {**trunk_parameters, "widths": least}, via_cost=via_cost_for(None))
                result["tries"] += done["tries"]
                if done["ok"] and narrow_length(router, net, done["items"]) > NECK_RUN_MAX_MM:
                    take_back(router, pours, done["items"])
                    done = first_try
                if not done["ok"] and " vias at one, and " in str(first_try.get("reason")):
                    done = first_try                          # (B-313: the group that was tried says more than 'no path')
            if not done["ok"]:
                piece["stuck"] = said(done["reason"], None)
                continue
            result["routed"] += 1
            result["items"] += done["items"]
            _note(router, done["items"], None)
            pours.invalidate()
            new_cells = router.cells({"items": done["items"]})
            reached = None
            for candidate in done.get("candidates") or ():  # the piece the new copper ends on (every piece of the way: one
                ends = [candidate["start"], candidate["end"]] if candidate["kind"] == "track" else [candidate["at"]]     # that lay there already is not laid twice)
                for point in ends:
                    ix, iy = router.grid.cell(*point)
                    for layer_number in range(len(router.layers)):
                        reached = owner.get((layer_number, iy, ix), reached)
            if reached is None:
                reached = next(number for number, other in enumerate(pieces) if other is not piece)
            other = pieces[reached]
            other["cells"].update(piece["cells"])
            other["cells"].update(new_cells)
            other["all"].update(piece["all"])
            other["all"].update(new_cells)
            other["pads"] += piece["pads"]
            other["stuck"] = ""                           # it has grown: what could not get out before may now
            pieces.remove(piece)
        main = max(pieces, key=lambda item: len(item["pads"]))
        for piece in pieces:
            if piece is not main:
                result["open"] += 1
                result["reasons"].append(f"{_named(piece)}: {piece['stuck'] or 'not joined to the trunk'}")
        trunk = dict(main["cells"])                       # cells of copper sized for the net's current
        tree = dict(main["all"])                          # every cell of the copper the trunk joins: where a 0 A stub may end
        # b. the other pads: one stub each, from the pad to the tree (to trunk copper when the stub carries current)
        waiting = [(group, cells_of(group, False)) for group in light]
        while waiting:
            current = weight(waiting[0][0])
            parameters = base_parameters(current)
            targets = trunk if (current and trunk) else tree
            if kelvin and waiting[0][0]["pads"] and waiting[0][0]["pads"][0].name in kelvin["sense"]:
                own = router.cells({"items": [pad for pad in pads if pad.name in kelvin["shunt"]]})
                targets = own or targets                  # a sense line starts inside the shunt's own pad
            done = router.connect(net, waiting[0][1], targets, parameters, via_cost=via_cost_for(current))
            result["tries"] += done["tries"]
            done = with_a_group(done, waiting[0][1], targets, parameters, current)
            if not done["ok"]:
                result["open"] += 1
                result["reasons"].append(f"{_named(waiting[0][0])}: {said(done['reason'], current)}")
                waiting.pop(0)
                continue
            result["routed"] += 1
            result["items"] += done["items"]
            _note(router, done["items"], current)
            pours.invalidate()
            tree.update(router.cells({"items": done["items"]}))
            tree.update(waiting.pop(0)[1])
        # a neck whose trunk never arrived is a dangling track: it is taken back (nothing half-laid stays, CASE-016)
        stranded = [group for group in heavy if id(group) in escaped and not any(key in tree for key in escaped[id(group)])]
        if stranded:
            from .core import rip
            for group in stranded:
                gone = rip(router.board, group["pads"][0])
                result["items"] = [item for item in result["items"] if item not in gone]
                router.laid[:] = [item for item in router.laid if item not in gone]
            router.exact.rebuild()
            router.fields.rebuild()
            if router.connectivity is not None:
                router.connectivity.rebuild()
            router._groups.clear()
            pours.invalidate()
    # what the judge would read as too small (HR-PWR-01) is made right or taken back before it is asked
    fitted = fit_to_the_judge(router, pours, net)
    if fitted["widened"] or fitted["taken_back"]:
        mine = {item.uuid for item in result["items"]}
        result["items"] = [item for item in router.laid if item.net == net and (item.uuid in mine or item.uuid not in before_laid)]
        if fitted["taken_back"]:
            left = max(0, len(pours.merge(net, router.groups(net))) - 1)
            result["open"], result["routed"] = left, max(0, result["connections"] - left)
            result["reasons"] += fitted["reasons"][:6]
    result["held"] = sorted(held)
    router.results[net] = result
    router.log(f"power {net}: {result['plane_pads']} pads to planes, {result['routed']} of {result['connections']} connections"
               + (f"; {len(held)} sense pads held back for their pair" if held else "")
               + (f"; open: {result['reasons'][0]}" if result["reasons"] else ""))
    return result
