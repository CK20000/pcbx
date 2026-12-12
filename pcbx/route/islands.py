"""
pcbx.route.islands - a zone fill that hangs on nothing is tied to its net by a via (BUILDER-B, task B-358; behind the
switch L-756 of pcbx.improve, asked by pcbx.route.run only on a board whose input brings such zones).

KiCad's check names a zone under `isolated_copper` when a piece of its fill reaches no pad of its net - one finding
a piece and layer - and the frozen score counts each. The run's INPUT brings such zones where the designer stacked
pours of a net on the inner layers and joined them by vias: the vias went with his tracks, the pours stayed
(esc_rev1.route: ten zones on four inner layers, 40 of the row's 42 errors). Nobody ties them: the router keeps
other nets off them (`Router.keep_islands`) and that is all.

    told = islands.tie(router, log=None)

    router   pcbx.route.core.Router after `keep_islands(...)` - `router.island_zones` holds the uuids of the zones the
             input's check names - AND BEHIND THE CRITICAL NETS (pcbx.route.run calls it there): what the power stage
             ties itself is tied, what it laid and took back is gone, and the judge reads each net with the copper it
             will keep (esc_rev1.route, 2026-12-06: tied before that stage, +BATT's five vias went with the one via the
             power stage hung a pad on the same pours with - 'all vias between one piece of copper and the rest')
    -> {"zones": zones named, "hanging": those of them that still hung on nothing, "pieces": their pieces of fill,
        "tied": [{"zone", "net", "vias": n, "size", "drill", "at": [[x, y], ...], "in_pads": [pad names]}],
        "left": [{"zone", "net", "why"}], "vias": vias laid and kept, "between": those of them that stand between
        two pieces of the net's copper, "taken_back": vias laid and taken back again}

WHAT A VIA NEEDS - each point is asked of the code that owns it, none is assumed here:
  * its land lies MARGIN_MM deep on the piece of fill that hangs on nothing, on every layer where the zone has such a
    piece at that place, AND on copper of the net on another layer that is held by a pad (the pad itself, a piece of
    fill a pad or other copper of the net touches) - the fills as KiCad's NEXT fill will leave them
    (pcbx.route.power.fills_of_today: the judge's own view of the net);
  * A PLACE WHERE THE LAND MEETS ONE PIECE OF THE NET'S HELD COPPER AND NO SECOND ONE COMES FIRST: such a via joins the
    zone to copper that holds pads and is no way between two of them - the judge reads no current through it and one
    via is enough. A via between two pieces (two tabs side by side, a pour above and one below) is a way for the
    net's current: the judge asks its count there (esc_rev1.route: 18 vias in a tab for each phase, 93 for GND);
  * the router's exact check takes it (`Router._problems`: clearance, holes, the board's edge, rule areas, regions) -
    and a via with its hole on an SMD pad only where the owner's word for the board allows it, never this module's:
    `router.in_pad` (his `via_in_pad: true`) or, for a via of the pad's own net, a pad the checker calls a TAB
    (`router.exact.tabs`, his `via_in_pad: tabs` - ACCEPTANCE_NOTES N-029; pcbx.route.tabs);
  * THE JUDGE'S OWN READING OF THE NET asks no more vias than stand there (`pcbx.route.power.small_for_the_judge`, the
    judge's graph of the net's copper: HR-PWR-01 reads E11 on new copper - where the vias are the only way between
    two pieces that hold pads it wants the count of the net's current). Where it asks more, vias are added ON THE
    COPPER THE GROUP'S OWN VIAS MEET (a via on a third piece would be a new way, with a count of its own); where the
    count is not reached, that group's vias are taken back and the zones stay as the input brought them - a refusal
    would cost the run more than the errors do;
  * NO TRACK OF THE NET PAYS FOR IT: a via between two pieces gives the judge a second way round the tracks that join
    them, and a track with a second way round it is read with the net's whole current (N-011). The tracks the judge
    would refuse are read before the net's vias and behind them; where one more is named, the net's vias go again.
The vias that stay are LOCKED in the file as the critical stage's copper is: no later step and no backend rips them.
NO TRACK IS LAID: a stub into such a zone is read with the net's whole current (measured by hand on esc_rev1,
2026-12-06: '0.400 mm for 24.7 A (mesh), needs 83.725 mm'). The via is the net's own (rules.json); where that finds no
place, a size the designer's project names with the same drill and a larger land (board.design_settings.via_dimensions).

A SECOND DOOR (BUILDER-C, task C-609 = v1's B-355; behind the switch V2-ISLAND-VIA, asked by pcbx.route.run's last
stage): `join_pad(router, filled, pad, layer)` - a piece of a pad's pour that hangs on THAT PAD ALONE gets a via of
its net. KiCad calls such a pad starved ('N spokes connected to isolated island'); it is the same question as above
with one pad left out of what holds copper, asked on the board KiCad has just filled. `tie` is as it was.
"""
from __future__ import annotations

from typing import Callable, Dict, List, Optional, Sequence, Tuple

import shapely
from shapely.ops import unary_union

from .core import Transaction

Pt = Tuple[float, float]
MARGIN_MM = 0.1            # how deep a land reaches into the copper it joins. MEASURED on esc_rev1 (2026-12-06, vias by
#                            hand, KiCad 9.0.6): at 0.1 mm KiCad's fill joins the land and the piece
RASTER_MM = 0.1            # the places asked: a raster of this step over the room, the deepest first
MOST_PLACES = 3000         # ... and no more than this many a zone and via size
ROUNDS = 3                 # how often the judge's reading of a net is asked and its count laid
TOUCH_MM = 1e-3            # copper nearer than this is one piece (pcbx.route.core.Router.keep_islands' measure)
APART_MM = 0.05            # ASSUMED: a land this far from a piece of copper of its net does not meet it - no fill of
#                            KiCad's and no reading of the judge's joins the two (fifty times TOUCH_MM)


def _pieces(geometry) -> List[object]:
    if geometry is None or geometry.is_empty:
        return []
    return [piece for piece in getattr(geometry, "geoms", [geometry]) if not piece.is_empty and piece.area > 0.0]


def _via_sizes(router, net: str) -> List[Tuple[float, float]]:
    """The net's own via first; then the sizes the designer's project names with the same drill and a larger land."""
    own = router.parameters(net)["via"]
    sizes = [(float(own[0]), float(own[1]))]
    data = getattr(getattr(router.rules, "project", None), "data", None) or {}
    listed = ((data.get("board") or {}).get("design_settings") or {}).get("via_dimensions") or []
    more = set()
    for entry in listed:
        try:
            more.add((float(entry.get("diameter") or 0.0), float(entry.get("drill") or 0.0)))
        except (AttributeError, TypeError, ValueError):
            continue
    sizes += sorted(size for size in more if abs(size[1] - sizes[0][1]) < 1e-9 and size[0] > sizes[0][0] + 1e-9)
    return sizes


class _Net:
    """The copper of one net as the board has it now, layer by layer: what a pad holds and what hangs on nothing. The
    fills are read as KiCad's next fill will leave them (pcbx.route.power.fills_of_today: the saved fill less the
    copper of other nets this router laid since) - behind the critical nets a pour may be parted."""

    def __init__(self, router, net: str):
        from . import power as power_module

        self.router, self.net = router, net
        board = router.board
        self.layers = [layer for layer in router.layers]
        self._today = power_module.fills_of_today(router, net) if getattr(router, "laid", None) else {}
        pads = board.net_pads().get(net, [])
        self.fill: Dict[str, object] = {}
        self.held: Dict[str, object] = {}
        self.loose: Dict[str, object] = {}
        for layer in self.layers:
            fills = []
            for zone in board.copper_zones:
                if zone.net == net and layer in zone.layers:
                    fills += _pieces(self.fill_of(zone, layer))
            own = [pad.polygon(layer) for pad in pads if layer in pad.copper_layers]
            own += [track.shape for track in board.tracks if track.net == net and track.layer == layer]
            own += [via.shape for via in board.vias if via.net == net and layer in via.layers]
            own = [shape for shape in own if shape is not None and not shape.is_empty]
            copper = _pieces(unary_union(fills)) if fills else []       # fills of the net that touch are one piece
            held, loose = list(own), []
            for piece in copper:
                (held if any(shape.distance(piece) < TOUCH_MM for shape in own) else loose).append(piece)
            self.fill[layer] = unary_union(copper) if copper else shapely.Polygon()
            self.held[layer] = unary_union(held) if held else shapely.Polygon()
            self.loose[layer] = unary_union(loose) if loose else shapely.Polygon()

    def fill_of(self, zone, layer: str):
        """The fill of a zone of the net on a layer, as the next fill will leave it."""
        fill = self._today.get((zone.uuid, layer))
        return fill if fill is not None else zone.fill(layer)

    def loose_of(self, zone) -> Dict[str, object]:
        """{layer: the copper of this zone's outline that hangs on nothing there} - only layers that have some."""
        out = {}
        for layer in zone.layers:
            if layer not in self.loose or self.loose[layer].is_empty:
                continue
            fill = self.fill_of(zone, layer)
            if fill is None or fill.is_empty:
                continue
            pieces = [piece for piece in _pieces(self.loose[layer]) if piece.intersection(fill).area > 1e-6]
            if pieces:
                out[layer] = unary_union(pieces)
        return out

    def room(self, loose: Dict[str, object], radius: float, deep: bool):
        """Where the centre of a via of `radius` may lie to join `loose` (on every layer it names) to held copper of
        the net on another layer: MARGIN_MM deep in both, or - `deep` - the whole land inside both."""
        if not loose:
            return shapely.Polygon()
        reach = -radius if deep else radius - MARGIN_MM
        room = None
        for layer, copper in loose.items():
            grown = copper.buffer(reach)
            room = grown if room is None else room.intersection(grown)
            if room.is_empty:
                return room
        anchors = [self.held[layer].buffer(reach) for layer in self.layers
                   if layer not in loose and not self.held[layer].is_empty]
        if not anchors:
            return shapely.Polygon()
        return room.intersection(unary_union(anchors))

    def held_near(self, window, reach: float) -> List[Tuple[str, object, object]]:
        """(layer, a piece of the net's held copper, the same cut to what lies near `window`) for every piece a land
        of half width `reach` with its centre in `window` can meet. (A ground pour is large; the question is local.)"""
        if window is None or window.is_empty:
            return []
        x0, y0, x1, y1 = window.bounds
        found = []
        for layer in self.layers:
            for piece in _pieces(self.held[layer]):
                px0, py0, px1, py1 = piece.bounds
                if px1 + reach < x0 or px0 - reach > x1 or py1 + reach < y0 or py0 - reach > y1:
                    continue
                near = shapely.clip_by_rect(piece, x0 - 2.0 * reach, y0 - 2.0 * reach, x1 + 2.0 * reach, y1 + 2.0 * reach)
                if not near.is_empty:
                    found.append((layer, piece, near))
        return found

    def between(self, window, radius: float):
        """Where in `window` the centre of a land of `radius` lies when the land meets MORE THAN ONE piece of the
        net's held copper (on any layers): a via there is a way between two pieces that may each hold pads - the
        judge reads a current through it and asks the current's count (E11). Two pieces that a through-hole pad joins
        count as two here: such a place is only asked later, never refused."""
        reach = radius + APART_MM
        once, twice = None, []
        for _layer, _piece, near in self.held_near(window, reach):
            grown = near.buffer(reach).intersection(window)
            if grown.is_empty:
                continue
            if once is None:
                once = grown
                continue
            both = once.intersection(grown)
            if not both.is_empty and both.area > 0.0:
                twice.append(both)
            once = once.union(grown)
        return unary_union(twice) if twice else shapely.Polygon()

    def strangers(self, window, radius: float, vias: Sequence[object]):
        """Where in `window` the centre of a land of `radius` lies when the land meets held copper of the net that
        NONE of `vias` meets: a via there would be a way to a piece of copper the group is no way to."""
        reach = radius + APART_MM
        lands = [(set(via.layers), shapely.Point(via.x, via.y).buffer(float(via.size) / 2.0 + TOUCH_MM)) for via in vias]
        out = []
        for layer, piece, near in self.held_near(window, reach):
            if any(layer in layers and land.intersects(piece) for layers, land in lands):
                continue
            grown = near.buffer(reach).intersection(window)
            if not grown.is_empty:
                out.append(grown)
        return unary_union(out) if out else shapely.Polygon()


def _deepest(piece):
    """The point of a polygon that lies farthest from its edge (within 0.005 mm)."""
    try:
        return shapely.Point(shapely.maximum_inscribed_circle(piece, tolerance=0.005).coords[0])
    except Exception:                                        # an older shapely, a degenerate piece: a point inside it
        return piece.representative_point()


def _places(areas: Sequence[object], closed=None) -> List[Pt]:
    """Centres on a raster over `areas` - the first area's first, and the deepest of each first: one order in every
    process. `closed`: an area no centre is taken from (where the profile lets no via stand: asked again of the exact
    check for every place that is taken - this only spares the asking)."""
    found: List[Tuple[float, float, float]] = []
    seen = set()
    for number, area in enumerate(areas):
        rank = float(number)
        if area is None or area.is_empty:
            continue
        if closed is not None and not closed.is_empty:
            area = area.difference(closed)
            if area.is_empty:
                continue
        for piece in _pieces(area):                         # the deepest place of every piece: a room may be smaller
            centre = _deepest(piece)                         # than the raster's step (a tab's edge: 0.01 mm2 of room)
            key = (round(centre.x, 4), round(centre.y, 4))
            if key not in seen and piece.contains(shapely.Point(key)):
                seen.add(key)
                found.append((rank - min(piece.boundary.distance(shapely.Point(key)), 5.0) / 10.0 - 1e-6, key[1], key[0]))
        shapely.prepare(area)
        min_x, min_y, max_x, max_y = area.bounds
        columns = int((max_x - min_x) / RASTER_MM) + 2
        rows = int((max_y - min_y) / RASTER_MM) + 2
        if columns * rows > 40 * MOST_PLACES:                # a very long zone: a coarser raster serves
            step = max(RASTER_MM, ((max_x - min_x) * (max_y - min_y) / (20.0 * MOST_PLACES)) ** 0.5)
        else:
            step = RASTER_MM
        edge = area.boundary
        y = round(min_y, 4)
        while y <= max_y + 1e-9:
            x = round(min_x, 4)
            while x <= max_x + 1e-9:
                key = (round(x, 4), round(y, 4))
                if key not in seen:
                    point = shapely.Point(key)
                    if area.contains(point):
                        seen.add(key)
                        found.append((rank - min(edge.distance(point), 5.0) / 10.0, key[1], key[0]))
                x = round(x + step, 4)
            y = round(y + step, 4)
    found.sort()
    return [(x, y) for _rank, y, x in found[:MOST_PLACES]]


def _lay(router, net: str, places: Sequence[Pt], size: Tuple[float, float], most: int) -> List[object]:
    """Lay up to `most` vias of `size` at the first of `places` the router's own check takes. -> the vias"""
    laid: List[object] = []
    for at in places:
        if len(laid) >= most:
            break
        candidate = {"kind": "via", "net": net, "at": (float(at[0]), float(at[1])), "size": size[0], "drill": size[1]}
        if router._problems([candidate]):
            continue
        transaction = Transaction(router)
        transaction.lay([candidate])
        laid += transaction.commit()
    return laid


def _smd_copper(router, leave=()):
    """The copper of every SMD pad of the board, as one shape - less the pads named in `leave`."""
    shapes = []
    for footprint in router.board.footprints:
        for pad in footprint.pads:
            if not pad.smd or pad.name in leave:
                continue
            for layer in pad.copper_layers:
                shape = pad.polygon(layer)
                if shape is not None and not shape.is_empty:
                    shapes.append(shape)
    return unary_union(shapes) if shapes else shapely.Polygon()


def _in_pads(router, via) -> List[str]:
    """The SMD pads the hole of a via stands on (names), for the record."""
    hole = shapely.Point(via.x, via.y).buffer(float(via.drill) / 2.0)
    names = []
    for footprint in router.board.footprints:
        for pad in footprint.pads:
            if not pad.smd:
                continue
            for layer in pad.copper_layers:
                shape = pad.polygon(layer)
                if shape is not None and not shape.is_empty and shape.intersects(hole):
                    names.append(pad.name)
                    break
    return sorted(set(names))


def _short_tracks(power_module, router, net: str) -> set:
    """The uuids of the tracks this router laid on `net` that the judge would refuse for their width (HR-PWR-01, the
    judge's own graph) - an empty set for a net without a current."""
    return {str(finding["item"].uuid) for finding in power_module.small_for_the_judge(router, net)
            if finding.get("kind") == "track"}


def tie(router, log: Optional[Callable[[str], None]] = None) -> dict:
    """Tie the zones of `router.island_zones` to their nets by vias (see the module's text). -> what was done"""
    from . import power as power_module

    say = log or (lambda text: None)
    named = {str(uuid) for uuid in getattr(router, "island_zones", ()) or ()}
    told = {"zones": 0, "hanging": 0, "pieces": 0, "tied": [], "left": [], "vias": 0, "between": 0, "taken_back": 0}
    zones = sorted((zone for zone in router.board.copper_zones if str(zone.uuid) in named and zone.net),
                   key=lambda zone: (zone.net, -int(zone.priority or 0), str(zone.uuid)))
    if not zones:
        return told
    told["zones"] = len(zones)
    tabs = dict(getattr(router.exact, "tabs", None) or {})     # {pad name: net}: a via of that net may stand in it
    currents = (getattr(router, "rules_json", None) or {}).get("nets") or {}
    smd = None

    def closed_for(size: Tuple[float, float]):
        return None if smd is None else smd.buffer(size[1] / 2.0)

    by_net: Dict[str, List[object]] = {}
    for zone in zones:
        by_net.setdefault(zone.net, []).append(zone)
    for net in sorted(by_net):
        view = _Net(router, net)
        hanging = [zone for zone in by_net[net] if view.loose_of(zone)]
        if not hanging:
            continue                                             # the run has tied them itself
        told["hanging"] += len(hanging)
        for zone in hanging:
            told["pieces"] += sum(len(_pieces(copper)) for copper in view.loose_of(zone).values())
        own_tabs = {name for name, tab_net in tabs.items() if tab_net == net}
        smd = None if router.in_pad else _smd_copper(router, leave=own_tabs)
        off_pads = "" if router.in_pad else (", its hole off every SMD pad that is no tab of the net" if tabs else
                                             ", its hole off every SMD pad")
        sizes = _via_sizes(router, net)
        mine: List[object] = []
        ways: List[object] = []                                  # those of `mine` laid between two pieces of the net
        of_zone: Dict[str, List[object]] = {}
        why_left: Dict[str, str] = {}
        with_current = bool((currents.get(net) or {}).get("amps"))
        short_before = _short_tracks(power_module, router, net) if with_current else set()

        # 1. one via a zone, as long as a piece of it hangs on nothing and a place is there - a place on ONE piece of
        #    the net's held copper before a place between two
        for zone in hanging:
            key = str(zone.uuid)
            for _again in range(len(zone.layers) + 2):           # a zone whose pieces do not lie over each other
                loose = view.loose_of(zone)
                if not loose:
                    break
                laid: List[object] = []
                for subset in ([loose] + ([{layer: copper} for layer, copper in sorted(loose.items())] if len(loose) > 1 else [])):
                    for size in sizes:
                        radius = size[0] / 2.0
                        room, deep = view.room(subset, radius, False), view.room(subset, radius, True)
                        between = view.between(room, radius)
                        areas = [deep, room] if between.is_empty else [deep.difference(between), room.difference(between), deep, room]
                        places = _places(areas, closed_for(size))
                        laid = _lay(router, net, places, size, 1) if places else []
                        if laid:
                            if not between.is_empty and between.distance(shapely.Point(laid[0].x, laid[0].y)) < 1e-6:
                                ways += laid
                            break
                    if laid:
                        break
                if not laid:
                    why_left[key] = ("no place for a via of its net with its land on the fill and on copper of the net that a "
                                     "pad holds" + off_pads)
                    break
                mine += laid
                of_zone.setdefault(key, []).extend(laid)
                view = _Net(router, net)                         # the via is copper of the net now

        # 2. the judge's own reading of the net: where it asks a count, the count is laid on the copper the group's
        #    own vias meet - or the group goes. The reading behind the last round lays nothing more: what is still
        #    short then goes
        taken: List[object] = []
        for round_number in range(ROUNDS + 1):
            if not mine:
                break
            short = [finding for finding in power_module.small_for_the_judge(router, net, mine) if finding.get("kind") == "vias"]
            if not short:
                break
            for finding in short:
                group = [via for via in finding["items"] if any(via is item for item in mine)]
                if not group:
                    continue
                missing = int(finding["needs"]) - int(finding.get("all", len(finding["items"])))
                size = (float(group[0].size), float(group[0].drill))
                added: List[object] = []
                if missing > 0 and round_number < ROUNDS:
                    radius = size[0] / 2.0
                    everything = {}                              # the net's pieces that hung on nothing when the run began:
                    for zone in by_net[net]:                     # a via of the group may stand in any of them - where
                        for layer in zone.layers:                # its land meets no copper the group's vias do not meet
                            fill = view.fill_of(zone, layer)
                            if fill is not None and not fill.is_empty:
                                everything.setdefault(str(zone.uuid), {})[layer] = fill
                    theirs = {key for key, vias in of_zone.items() if any(via is item for via in vias for item in group)}
                    places: List[Pt] = []
                    for key in sorted(everything, key=lambda name: (name not in theirs, name)):     # the group's own zones first
                        room, deep = view.room(everything[key], radius, False), view.room(everything[key], radius, True)
                        if room.is_empty:
                            continue
                        strange = view.strangers(room, radius, group)
                        places += _places([deep.difference(strange), room.difference(strange)], closed_for(size))
                    added = _lay(router, net, places, size, missing)
                if len(added) < missing:
                    gone = group + added
                    reason = (f"the judge reads {float(finding['amps']):g} A through the vias that tie it ({finding['why']}): "
                              f"{int(finding['needs'])} are needed, {int(finding.get('all', len(group))) + len(added)} fit"
                              " on the copper they join"
                              + ("" if router.in_pad else (" with their holes off every SMD pad that is no tab of the net"
                                                          if tabs else " with their holes off every SMD pad")))
                    power_module.take_back(router, None, gone)
                    taken += gone
                    for key, vias in list(of_zone.items()):
                        if any(any(via is item for item in gone) for via in vias):
                            why_left[key] = reason
                            of_zone[key] = [via for via in vias if not any(via is item for item in gone)]
                    mine = [via for via in mine if not any(via is item for item in gone)]
                    view = _Net(router, net)
                else:
                    mine += added
                    if added:
                        if any(any(via is way for way in ways) for via in group):
                            ways += added
                        first = next((key for key, vias in of_zone.items()
                                      if any(via is item for via in vias for item in group)), None)
                        of_zone.setdefault(first or str(by_net[net][0].uuid), []).extend(added)
                        view = _Net(router, net)

        # 2b. no track of the net pays for a via: where the judge would now refuse a track it took before (a second
        #     way round it - the net's whole current, N-011), the net's vias go again
        if mine and with_current:
            more = sorted(_short_tracks(power_module, router, net) - short_before)
            if more:
                reason = (f"with the via(s) the judge would refuse {len(more)} track piece(s) of the net it takes without them "
                          "(a second way round a track: the net's whole current, N-011)")
                power_module.take_back(router, None, mine)
                taken += mine
                for key, vias in list(of_zone.items()):
                    if vias:
                        why_left[key] = reason
                        of_zone[key] = []
                mine = []
                view = _Net(router, net)
        told["taken_back"] += len(taken)

        # 3. what stays is locked as the critical stage's copper is, and the record: what each zone got, and what
        #    still hangs on nothing
        for via in mine:
            router.board.set_locked(via, True)
        ways = [via for via in ways if any(via is item for item in mine)]
        told["between"] += len(ways)
        if mine or taken:
            _told_to_the_run(power_module, router, net, bool(mine))
        view = _Net(router, net)
        for zone in hanging:
            key = str(zone.uuid)
            vias = of_zone.get(key) or []
            still = view.loose_of(zone)
            if vias:
                told["tied"].append({"zone": key, "net": net, "vias": len(vias), "size": float(vias[0].size),
                                     "drill": float(vias[0].drill), "at": [[round(via.x, 4), round(via.y, 4)] for via in vias],
                                     "in_pads": sorted({name for via in vias for name in _in_pads(router, via)})})
                told["vias"] += len(vias)
            if still:
                told["left"].append({"zone": key, "net": net,
                                     "why": why_left.get(key) or "a piece of its fill does not lie under the via(s) of its net"})
        kept = sum(len(vias) for vias in of_zone.values())
        left = [entry for entry in told["left"] if entry["net"] == net]
        if kept or left:
            say(f"islands {net}: {len(hanging)} zone(s) of the input hang on nothing - {kept} via(s) laid"
                + (f" ({len(ways)} of them between two pieces of the net's copper, with the judge's count)" if ways else "")
                + (f", {len(taken)} laid and taken back" if taken else "")
                + (f"; {len(left)} zone(s) stay as they came: {left[0]['why']}" if left else "") + " (L-756)")
    return told


# --------------------------------------------------------------------------------------------- one pad's piece of pour
class _PadAlone(_Net):
    """The copper of one net on a board KiCad has just filled, with ONE pad left out of what holds copper: a piece of
    fill that only this pad touches is `loose` here, what any other pad, track or via of the net touches is `held`."""

    def __init__(self, filled, layers: Sequence[str], net: str, pad):
        self.router, self.net = None, net
        self.layers = [layer for layer in layers]
        self._today: Dict[Tuple[str, str], object] = {}                  # KiCad's own fill: nothing was laid since
        here = (pad.name, tuple(pad.pos))
        pads = [other for other in filled.net_pads().get(net, [])
                if other is not pad and (other.name, tuple(other.pos)) != here]
        self.fill: Dict[str, object] = {}
        self.held: Dict[str, object] = {}
        self.loose: Dict[str, object] = {}
        for layer in self.layers:
            fills = []
            for zone in filled.copper_zones:
                if zone.net == net and layer in zone.layers:
                    fills += _pieces(zone.fill(layer))
            own = [other.polygon(layer) for other in pads if layer in other.copper_layers]
            own += [track.shape for track in filled.tracks if track.net == net and track.layer == layer]
            own += [via.shape for via in filled.vias if via.net == net and layer in via.layers]
            own = [shape for shape in own if shape is not None and not shape.is_empty]
            copper = _pieces(unary_union(fills)) if fills else []       # fills of the net that touch are one piece
            held, loose = list(own), []
            for piece in copper:
                (held if any(shape.distance(piece) < TOUCH_MM for shape in own) else loose).append(piece)
            self.fill[layer] = unary_union(copper) if copper else shapely.Polygon()
            self.held[layer] = unary_union(held) if held else shapely.Polygon()
            self.loose[layer] = unary_union(loose) if loose else shapely.Polygon()


def join_pad(router, filled, pad, layer: str) -> dict:
    """A PIECE OF POUR THAT HANGS ON ONE PAD GETS A VIA OF ITS NET (task C-609 = v1's B-355; behind the switch
    V2-ISLAND-VIA of pcbx.improve, asked by pcbx.route.run._spoke_the_rest).

    KiCad calls a pad starved when its spokes end on a piece of its pour that nothing else holds ('Thermal relief
    connection to zone incomplete (...; N spokes connected to isolated island)'). A track onto that piece joins it
    to nothing more, so the manual spoke is no cure and the last stage left such a pad with a line in the log. What
    a designer does is ONE via of the net inside the piece, onto the net's copper on another layer. MEASURED BY HAND
    on the floor's published boards before this was written (2026-12-07, work/BUILDER-C/research/c609_measurement.md):
    public_devobordo.route J5.8 (four slivers of about 1 mm2 between the pins of a header; a via 0.6 / 0.3 at 1.5 mm
    from the pad) and aioc.place J2.5 - KiCad names the pad no more, nothing new, no finding names the via, every
    hard rule of the judge passes: the row's one DRC error is gone. A via at each of the four slivers scored less
    than one: ONE via is laid.

    router   the run's router: the via is laid through its exact check and its transaction, as copper of this run
    filled   the board as KiCad has just filled it (the judge's fill of the board the run stands on): its fills say
             which piece hangs on what; it is only read
    pad      the starved pad, a pad of `filled`; `layer`: the layer KiCad names
    WHAT THE VIA NEEDS is what `tie` asks, each point of the code that owns it: the land MARGIN_MM deep on a piece
    of the pour at the pad that only this pad holds AND on copper of the net on another layer that something else
    holds; a place on one piece of held copper before a place between two; the router's exact check; its hole off
    every SMD pad that is no tab of the net unless the owner allows vias in pads; the net's own via, then the
    designer's larger lands with the same drill. THE JUDGE'S OWN READING decides whether it stays
    (pcbx.route.power.small_for_the_judge): where it asks a count for the current it reads through the via, the
    count is laid in the pieces the pad holds - or the via goes again; and no track of the net pays for it (a
    second way round a track: the net's whole current, N-011).
    -> {"vias": [the vias laid and kept], "at": [[x, y], ...], "size", "drill", "pieces": the pieces of the pad's
        pour on `layer` that hang on it alone, "why": why no via stands ("" where one does)}"""
    from . import power as power_module
    from .backends import _thermals

    net = pad.net
    told = {"vias": [], "at": [], "size": None, "drill": None, "pieces": 0, "why": ""}
    zones = [zone for zone in filled.copper_zones if zone.net == net and layer in zone.layers] if net else []
    copper = pad.polygon(layer) if layer in pad.copper_layers else None
    if not zones or copper is None or copper.is_empty:
        told["why"] = f"the pad has no copper on {layer}, or its net no pour there"
        return told
    view = _PadAlone(filled, router.layers, net, pad)
    ring = copper.buffer(max(_thermals.thermal_gap(zone) for zone in zones) + 0.05)      # where its spokes end
    alone = sorted((piece for piece in _pieces(view.loose.get(layer)) if piece.intersects(ring)),
                   key=lambda piece: (-round(piece.area, 6), round(piece.centroid.x, 4), round(piece.centroid.y, 4)))
    told["pieces"] = len(alone)
    if not alone:
        told["why"] = "no piece of its pour at the pad hangs on this pad alone: other copper of the net holds them"
        return told
    tabs = dict(getattr(router.exact, "tabs", None) or {})
    smd = None if router.in_pad else _smd_copper(router, leave={name for name, tab_net in tabs.items() if tab_net == net})
    off_pads = "" if router.in_pad else (", its hole off every SMD pad that is no tab of the net" if tabs else
                                         ", its hole off every SMD pad")

    def closed_for(size: Tuple[float, float]):
        return None if smd is None else smd.buffer(size[1] / 2.0)

    currents = (getattr(router, "rules_json", None) or {}).get("nets") or {}
    with_current = bool((currents.get(net) or {}).get("amps"))
    short_before = _short_tracks(power_module, router, net) if with_current else set()

    # 1. ONE via: the largest piece first, the net's own via first - a place on one piece of the net's held copper
    #    before a place between two
    mine: List[object] = []
    for piece in alone:
        for size in _via_sizes(router, net):
            radius = size[0] / 2.0
            room, deep = view.room({layer: piece}, radius, False), view.room({layer: piece}, radius, True)
            if room.is_empty:
                continue
            between = view.between(room, radius)
            areas = [deep, room] if between.is_empty else [deep.difference(between), room.difference(between), deep, room]
            places = _places(areas, closed_for(size))
            mine = _lay(router, net, places, size, 1) if places else []
            if mine:
                break
        if mine:
            break
    if not mine:
        told["why"] = ("no place for a via of its net with its land on a piece of the pour that hangs on the pad alone and on "
                       "copper of the net on another layer that something else holds" + off_pads)
        return told

    # 2. the judge's own reading of the net: where it asks a count, the count is laid in the pieces this pad holds -
    #    or the via goes again (a refusal would cost the run more than the one error does)
    size = (float(mine[0].size), float(mine[0].drill))
    for round_number in range(ROUNDS + 1):
        short = [finding for finding in power_module.small_for_the_judge(router, net, mine)
                 if finding.get("kind") == "vias" and any(via is item for via in mine for item in finding["items"])]
        if not short:
            break
        finding = short[0]
        missing = int(finding["needs"]) - int(finding.get("all", len(finding["items"])))
        added: List[object] = []
        if missing > 0 and round_number < ROUNDS:
            radius = size[0] / 2.0
            places: List[Pt] = []
            for piece in alone:
                room, deep = view.room({layer: piece}, radius, False), view.room({layer: piece}, radius, True)
                if room.is_empty:
                    continue
                strange = view.strangers(room, radius, mine)
                places += _places([deep.difference(strange), room.difference(strange)], closed_for(size))
            added = _lay(router, net, places, size, missing)
        if len(added) < missing or (missing > 0 and round_number >= ROUNDS):
            told["why"] = (f"the judge reads {float(finding['amps']):g} A through the via ({finding['why']}): "
                           f"{int(finding['needs'])} are needed, {int(finding.get('all', len(mine))) + len(added)} fit in the "
                           f"piece(s) the pad holds" + off_pads)
            power_module.take_back(router, None, mine + added)
            return told
        mine += added
        if missing <= 0:
            break

    # 2b. no track of the net pays for the via: where the judge would now refuse a track it took before, it goes again
    if with_current:
        more = sorted(_short_tracks(power_module, router, net) - short_before)
        if more:
            told["why"] = (f"with the via the judge would refuse {len(more)} track piece(s) of the net it takes without it "
                           "(a second way round a track: the net's whole current, N-011)")
            power_module.take_back(router, None, mine)
            return told
    told.update(vias=list(mine), at=[[round(via.x, 4), round(via.y, 4)] for via in mine], size=size[0], drill=size[1])
    return told


def _told_to_the_run(power_module, router, net: str, kept: bool) -> None:
    """Behind the vias of a net: the power stage's view of the pours is read again, and the net's own result - as
    pcbx.route.power.fit_again leaves it - knows its copper and what is still open."""
    pours = None
    for guard in list(getattr(router, "guards", None) or ()):
        if isinstance(guard, power_module.Pours):
            guard.invalidate()
            pours = guard
    result = (getattr(router, "results", None) or {}).get(net)
    if result is None or not kept:
        return
    result["items"] = [item for item in router.laid if item.net == net]
    groups = router.groups(net) if pours is None else pours.merge(net, router.groups(net))
    left = max(0, len(groups) - 1)
    if left < int(result.get("open") or 0):                     # a via between two pieces closed a connection
        result["open"], result["routed"] = left, max(0, int(result.get("connections") or 0) - left)
