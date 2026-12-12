"""
pcbx.checker.checks_power - the power-stage checks E8, E9, E17, E18 (ACCEPTANCE.md section 6).

    E8   commutation loop                    docs/TASK_BRIEF.md, sources/simulation/PCB_REPORT.md:129
         one half bridge = two FETs sharing a switch node, with the nearest capacitor between its supply and its
         return. (a) area of the polygon through the pad centres capacitor+ -> high-side drain -> high-side source
         -> low-side drain -> low-side source -> (shunt) -> capacitor-, <= the human reference;
         (b) length of the shortest copper path round that loop, <= 1.10 x the human reference
    E9   Kelvin sense                        HR-PWR-02
         per shunt: (a) both sense tracks end inside the shunt's own pads; (b) share of the shorter sense track
         that runs within 0.5 mm of the other one, >= 0.8; (c) smallest distance from a sense track to copper of a
         high_current or switch_node net other than its own shunt, >= 1.0 mm
    E17  gate-drive parts at the FET         HR-PWR-03
         per gate-source resistor: gap to the gate pad, <= 3.0 mm; per snubber part: gap to the FET, <= 5.0 mm
    E18  signals across a ground split       HR-PWR-04
         per signal net whose track crosses a gap between two ground islands of the reference layer: half the way
         the return current has to go round through the ground copper, <= 10 mm

How the words are read (each reading is also in the check's `definition`):

  * E8 "the nearest capacitor": of the capacitors between the bridge's supply and its return the one with the
    smallest sum of the distances capacitor+ -> high-side drain and low-side source -> capacitor- (pad centres,
    through the shunt where the classifier puts one inside the loop). The choice depends on the placement only.
  * E8 "pad centre" of a FET terminal: the centre of area of all its pads of that terminal (a tab and its pins).
  * E8 (b): the sum of the copper lengths of the legs of the loop - supply net from the capacitor to the drain,
    switch node from source to drain, return net from the source (through the shunt) to the capacitor - each
    the shortest way through all copper of the net (pads, tracks, vias, zone fills on every layer, barrels of the
    vias by the stack-up), measured from pad copper to pad copper. The way through the parts is not counted.
  * E9 "sense track": from the shunt's pad to the part that picks the voltage up (the series resistor in front of
    the amplifier input, or the amplifier pin itself), and on from that resistor to the amplifier pin. "Ends inside
    the shunt's own pad": tracks alone lead from the tap to the pad of the shunt (the last one ends in the pad, or
    in a via standing in it). A tap that reaches the shunt only through poured copper is not one.
  * E9 (b): the gap is copper to copper, the two tracks projected onto the board plane.
  * E9 (c): copper on the layers the sense track itself is on.
  * E17 "the gate pad": of the FETs the resistor pulls down (directly or behind the gate resistor) the nearest.
  * E18 "reference layer": the neighbouring ground plane layer of the judge input; on a board without one the
    neighbouring layer with the most ground fill. "A gap between two ground islands": a split the board makes on
    purpose (HR-PWR-04) - the gap between the fills of two different ground nets, or a moat (a rule area that
    forbids the copper pour) with ground fill on both sides, whether the two sides are separate pieces or one
    piece joined somewhere else (the star ground of the ESC). Gaps that only the routing tore into a pour are
    not splits. "Distance to the tie point": half the shortest way through the ground copper of the whole board
    (all ground nets, all layers, a part that joins two ground nets included) from the point where the track
    leaves the ground to the point where it is over ground again. A net is an item only when one of its tracks
    crosses: the item list of this check follows the routing, as its definition in ACCEPTANCE says.

An item that needs copper which is not there (a leg of the loop without a copper path, a sense track of a net
that is not routed) has the value None and fails.
"""
from __future__ import annotations

import math
from typing import Dict, List, Optional, Tuple

import numpy as np
import shapely
from shapely.geometry import LineString, Point
from shapely.ops import linemerge, substring, unary_union

from . import copper, limits
from .checks_place import HUMAN_TOLERANCE, gap, human_limit, loop_area
from .context import Context

LOOP_PATH_FACTOR = 1.10                                                                       # ACCEPTANCE E8 (b)
PAIR_GAP_MAX = float(limits.hard_param("HR-PWR-02", "pair_gap_max_mm"))                       # 0.5 mm
PAIR_SHARE_MIN = float(limits.hard_param("HR-PWR-02", "pair_together_fraction_min"))          # 0.8
POWER_DISTANCE_MIN = float(limits.hard_param("HR-PWR-02", "distance_to_high_current_min_mm"))  # 1.0 mm
PULLDOWN_MAX = float(limits.hard_param("HR-PWR-03", "pulldown_to_gate_pad_max_mm"))           # 3.0 mm
SNUBBER_MAX = float(limits.hard_param("HR-PWR-03", "snubber_to_fet_max_mm"))                  # 5.0 mm
TIE_MAX = float(limits.hard_param("HR-PWR-04", "crossing_to_tie_max_mm"))                     # 10.0 mm
POWER_CLASSES = ("high_current", "switch_node")
SAMPLE = 0.05                    # mm between the samples along a sense track
ISLAND_MIN_MM2 = 1.0             # a piece of ground fill smaller than this is no island
TIE_SEARCH = 6.0 * TIE_MAX       # mm of way round a split after which the search stops ("more than 30 mm")


# --------------------------------------------------------------------------------------------- small helpers
def pads_on(fp, net: Optional[str]) -> list:
    return [pad for pad in fp.pads if net and pad.net == net]


def centre(pads) -> Tuple[float, float]:
    """Centre of area of a group of pads (one pad: its own centre of area)."""
    point = unary_union([pad.polygon() for pad in pads]).centroid
    return (float(point.x), float(point.y))


def capacitors_between(context: Context, net_a: str, net_b: str) -> list:
    """Populated capacitors with pads on both nets: [(footprint, pads on net_a, pads on net_b)]."""
    found = []
    for fp in context.board.footprints:
        if fp.dnp or context.part_class(fp.ref) != "capacitor":
            continue
        on_a, on_b = pads_on(fp, net_a), pads_on(fp, net_b)
        if on_a and on_b:
            found.append((fp, on_a, on_b))
    return found


# --------------------------------------------------------------------------------------------- E8
def bridge_loop(context: Context, bridge: dict) -> Optional[dict]:
    """The loop of one half bridge on the judged board: its capacitor, the corners of the polygon and the legs of
    the copper path. None when a part or a pad of the loop is not on the board."""
    high = context.footprint(bridge.get("high")) if bridge.get("high") else None
    low = context.footprint(bridge.get("low")) if bridge.get("low") else None
    if high is None or low is None or high.dnp or low.dnp:
        return None
    supply, switch, source_net = bridge.get("supply_net"), bridge.get("switch_net"), bridge.get("return_net")
    high_drain, high_source = pads_on(high, supply), pads_on(high, switch)
    low_drain, low_source = pads_on(low, switch), pads_on(low, source_net)
    if not (high_drain and high_source and low_drain and low_source):
        return None
    # a shunt inside the loop: between the low-side source and the net the capacitor returns to
    far_net, shunt_near, shunt_far, shunt_ref = source_net, None, None, None
    shunt = context.footprint(bridge.get("shunt")) if bridge.get("shunt") else None
    if shunt is not None and not shunt.dnp:
        near = pads_on(shunt, source_net)
        others = [pad for pad in shunt.pads if pad.net and pad.net != source_net]
        if near and others:
            far_net, shunt_ref = others[0].net, shunt.ref
            shunt_near, shunt_far = near, [pad for pad in others if pad.net == far_net]
    capacitors = capacitors_between(context, supply, far_net)
    if not capacitors:
        return None
    drain, source = centre(high_drain), centre(low_source)

    def closing(entry) -> float:
        _fp, plus, minus = entry
        if shunt_near:
            return (math.dist(centre(plus), drain) + math.dist(source, centre(shunt_near))
                    + math.dist(centre(shunt_far), centre(minus)))
        return math.dist(centre(plus), drain) + math.dist(source, centre(minus))

    capacitor, plus, minus = min(capacitors, key=lambda entry: (closing(entry), entry[0].ref))
    corners = [centre(plus), drain, centre(high_source), centre(low_drain), source]
    legs = [("supply", supply, plus, high_drain), ("switch node", switch, high_source, low_drain)]
    if shunt_near:
        corners += [centre(shunt_near), centre(shunt_far)]
        legs += [("return", source_net, low_source, shunt_near), ("behind the shunt", far_net, shunt_far, minus)]
    else:
        legs += [("return", source_net, low_source, minus)]
    corners.append(centre(minus))
    return {"high": high.ref, "low": low.ref, "capacitor": capacitor.ref, "shunt": shunt_ref,
            "closing_mm": closing((capacitor, plus, minus)), "corners": corners, "legs": legs}


def check_e8(context: Context) -> dict:
    name = "commutation loop"
    items, seen = [], set()
    for bridge in context.classes.get("half_bridges") or []:
        loop = bridge_loop(context, bridge)
        if loop is None or (loop["high"], loop["low"]) in seen:
            continue
        seen.add((loop["high"], loop["low"]))
        label = f"{loop['high']}/{loop['low']}"
        via = f"capacitor {loop['capacitor']}" + (f", shunt {loop['shunt']}" if loop["shunt"] else "")
        # (a) the polygon
        area = loop_area(loop["corners"])
        item = f"{label} loop area"
        limit, note, leave_out = human_limit(context, "E8", item, area)
        if not leave_out:
            items.append({"item": item, "value": round(area, 2), "limit": round(limit, 2), "unit": "mm2",
                          "pass": bool(area <= limit + 1e-9), "note": f"{via}; {note}", "kind": "area",
                          "capacitor": loop["capacitor"]})
        # (b) the copper path
        lengths: Dict[str, Optional[float]] = {}
        for leg, net, start, goal in loop["legs"]:
            lengths[leg] = copper.net_copper(context, net).distance(start, goal)
        missing = [leg for leg, value in lengths.items() if value is None]
        path = None if missing else float(sum(lengths.values()))
        item = f"{label} loop path"
        limit, note, leave_out = human_limit(context, "E8", item, path, factor=LOOP_PATH_FACTOR * HUMAN_TOLERANCE)
        if not leave_out:
            shown = ", ".join(f"{leg} {'no copper path' if value is None else format(value, '.2f')}"
                              for leg, value in lengths.items())
            items.append({"item": item, "value": None if path is None else round(path, 2), "limit": round(limit, 2),
                          "unit": "mm", "pass": bool(path is not None and path <= limit + 1e-9),
                          "note": f"{via}; {shown}; {note}", "kind": "path", "capacitor": loop["capacitor"],
                          "legs_mm": {leg: None if value is None else round(value, 2) for leg, value in lengths.items()}})
    return {"name": name, "items": items,
            "definition": "nearest capacitor: smallest sum of the centre distances capacitor+ to high-side drain and "
                          "low-side source to capacitor-; path: copper of the three nets from pad to pad, zone fills "
                          "and via barrels included, the way through the parts not counted"}


# --------------------------------------------------------------------------------------------- E9
def piece_shape(piece):
    layer, start, end, width = piece
    return LineString([start, end]).buffer(width / 2.0)


def sense_side(context: Context, shunt_fp, pad, sense_nets: List[str], amplifier, graphs: dict) -> Optional[dict]:
    """The sense track that leaves one pad of a shunt, or None when nothing picks the voltage up on that net.

    {"net", "tap": "R14.1", "stub": (mm, pieces, vias) | None, "onward": (mm, pieces, vias) | None | False,
     "routed": bool} - onward is False when the tap is the amplifier pin itself (there is no second part)."""
    net = pad.net
    ground = context.ground_nets
    candidates = []                                   # (tap pad, pads of the same part on a sense net)
    for other in context.board.footprints:
        if other.ref == shunt_fp.ref or other.dnp:
            continue
        own = pads_on(other, net)
        if not own:
            continue
        if amplifier is not None and other.ref == amplifier.ref:
            if net in sense_nets or net not in ground:                    # the amplifier pin sits on the shunt's net
                candidates += [(tap, None) for tap in own]
            continue
        # a series part: two pads, one on the shunt's net and one on a sense net (the resistor of the input filter)
        connected = [p for p in other.pads if p.net]
        onward = [p for p in connected if p.net != net and p.net in sense_nets]
        if onward and len(connected) == 2 and context.part_class(other.ref) != "capacitor":
            candidates += [(tap, onward) for tap in own]
    if not candidates:
        return None

    def graph(of_net: str) -> copper.TrackGraph:
        if of_net not in graphs:
            graphs[of_net] = copper.TrackGraph(context, of_net)
        return graphs[of_net]

    best = None
    for tap, onward in candidates:
        stub = copper.track_path(context, net, tap, pad, graph(net))
        further = False
        if onward is not None:
            further = None
            if amplifier is not None:
                for start in onward:
                    for goal in pads_on(amplifier, start.net):
                        found = copper.track_path(context, start.net, start, goal, graph(start.net))
                        if found is not None and (further is None or found[0] < further[0]):
                            further = found
        rank = (stub is None, further is None, stub[0] if stub else 0.0, tap.name)
        if best is None or rank < best[0]:
            best = (rank, {"net": net, "tap": tap.name, "stub": stub, "onward": further,
                           "onward_net": onward[0].net if onward else None,
                           "routed": context.is_routed(net) and (not onward or context.is_routed(onward[0].net))})
    return best[1]


def sense_pieces(side: dict) -> Tuple[list, list]:
    """(track pieces, vias) of a sense track: the stub at the shunt and the way on to the amplifier."""
    pieces, vias = [], []
    for part in (side["stub"], side["onward"]):
        if part:
            pieces += part[1]
            vias += part[2]
    return pieces, vias


def pair_share(first: Tuple[list, list], second: Tuple[list, list]) -> Optional[float]:
    """Share of the shorter of two sense tracks that runs within PAIR_GAP_MAX (copper to copper) of the other."""
    def length(track) -> float:
        return sum(math.dist(start, end) for _layer, start, end, _width in track[0])

    if not first[0] or not second[0]:
        return None
    shorter, other = (first, second) if length(first) <= length(second) else (second, first)
    other_copper = unary_union([piece_shape(piece) for piece in other[0]] + [via.shape for via in other[1]])
    shapely.prepare(other_copper)
    total, close = 0, 0
    for _layer, start, end, width in shorter[0]:
        span = math.dist(start, end)
        count = max(1, int(round(span / SAMPLE)))
        steps = (np.arange(count) + 0.5) / count
        xs = start[0] + (end[0] - start[0]) * steps
        ys = start[1] + (end[1] - start[1]) * steps
        distances = shapely.distance(other_copper, shapely.points(xs, ys)) - width / 2.0
        total += count
        close += int(np.count_nonzero(distances <= PAIR_GAP_MAX + 1e-9))
    return close / total if total else None


def power_distance(context: Context, tracks: List[Tuple[list, list]], own_nets: set) -> Tuple[Optional[float], str]:
    """Smallest distance (mm) from the sense tracks to copper of another high_current / switch_node net on the
    layers the tracks are on, and the name of that net."""
    aggressors = sorted(net for net, entry in (context.classes.get("nets") or {}).items()
                        if isinstance(entry, dict) and entry.get("class") in POWER_CLASSES and net not in own_nets)
    by_layer: Dict[str, list] = {}
    for pieces, vias in tracks:
        for piece in pieces:
            by_layer.setdefault(piece[0], []).append(piece_shape(piece))
        for via in vias:
            for layer in via.layers:
                by_layer.setdefault(layer, []).append(via.shape)
    if not by_layer:
        return None, ""
    best, worst_net = None, ""
    for layer, shapes in by_layer.items():
        own = unary_union(shapes)
        for net in aggressors:
            other = copper.net_copper(context, net).shapes.get(layer)
            if other is None or other.is_empty:
                continue
            distance = float(own.distance(other))
            if best is None or distance < best:
                best, worst_net = distance, f"{net} on {layer}"
    if best is None:
        return math.inf, ""                           # no such copper on these layers
    return best, worst_net


def check_e9(context: Context) -> dict:
    name = "Kelvin sense"
    items = []
    graphs: dict = {}
    for shunt in context.classes.get("shunts") or []:
        ref = shunt.get("ref")
        fp = context.footprint(ref) if ref else None
        if fp is None or fp.dnp:
            continue
        sense_nets = [net for net in shunt.get("sense_nets") or [] if net]
        amplifier = context.footprint(shunt["amplifier"]) if shunt.get("amplifier") else None
        sides, seen_nets = [], set()
        for pad in fp.pads:
            if not pad.net or pad.net in seen_nets:
                continue
            seen_nets.add(pad.net)
            side = sense_side(context, fp, pad, sense_nets, amplifier, graphs)
            if side is not None:
                sides.append(side)
        if not sides:
            continue                                  # nothing measures this shunt
        # (a) the taps
        missing = [side for side in sides if side["stub"] is None]
        unrouted = [side for side in missing if not side["routed"]]
        value = None if unrouted else (0 if missing else 1)
        shown = ", ".join(f"{side['tap']} on {side['net']}: " + ("no track into the pad" if side["stub"] is None
                                                                else f"{side['stub'][0]:.2f} mm") for side in sides)
        items.append({"item": f"{ref} taps in the pads", "value": value, "limit": 1, "unit": "yes",
                      "pass": value == 1, "note": shown + ("; not completely routed" if unrouted else ""),
                      "kind": "taps", "shunt": ref})
        tracks = [sense_pieces(side) for side in sides]
        open_side = any(not side["routed"] and (side["stub"] is None or side["onward"] is None) for side in sides)
        lengths = {side["tap"]: {"at the shunt": None if side["stub"] is None else round(side["stub"][0], 2),
                                 "to the amplifier": (None if not side["onward"] else round(side["onward"][0], 2))}
                   for side in sides}
        items[-1]["tracks_mm"] = lengths
        # (b) the pair - only a shunt that is measured on both pads has one
        if len(sides) == 2:
            if open_side:
                share = None
            elif not tracks[0][0] or not tracks[1][0]:
                share = 0.0                           # one of the two reaches its pad through poured copper only
            else:
                share = pair_share(tracks[0], tracks[1])
            items.append({"item": f"{ref} sense pair", "value": None if share is None else round(share, 3),
                          "limit": PAIR_SHARE_MIN, "unit": "share",
                          "pass": bool(share is not None and share >= PAIR_SHARE_MIN - 1e-9),
                          "note": f"share of the shorter sense track within {PAIR_GAP_MAX} mm of the other"
                                  + ("; not completely routed" if share is None else ""),
                          "kind": "pair", "shunt": ref})
        # (c) away from the power copper
        distance, where = (None, "") if open_side else power_distance(context, tracks, set(seen_nets))
        if distance is None:
            value, passed = None, False
            note = "not completely routed" if open_side else "no sense track: the taps are made of poured copper"
        elif math.isinf(distance):
            value, passed, note = None, True, "no other high-current copper on the layers of the sense tracks"
        else:
            value, passed, note = round(distance, 3), bool(distance >= POWER_DISTANCE_MIN - 1e-9), where
        items.append({"item": f"{ref} sense to power copper", "value": value, "limit": POWER_DISTANCE_MIN,
                      "unit": "mm", "pass": passed, "note": note, "kind": "distance", "shunt": ref})
    return {"name": name, "items": items,
            "definition": "sense track: tracks from the shunt's pad to the part that picks the voltage up and on to "
                          "the amplifier pin; gap of the pair copper to copper, projected; distance to power copper "
                          "on the track's own layers"}


# --------------------------------------------------------------------------------------------- E17
def check_e17(context: Context) -> dict:
    name = "gate-drive parts at the FET"
    bridges = context.classes.get("half_bridges") or []
    serves: Dict[str, list] = {}                      # resistor -> [(FET footprint, gate pads)]
    snubbers: Dict[str, list] = {}                    # snubber part -> [FET footprints]
    for bridge in bridges:
        fets = []
        for side in ("high", "low"):
            fet = context.footprint(bridge.get(side)) if bridge.get(side) else None
            gate_net = (bridge.get("gate_nets") or {}).get(side)
            if fet is None or fet.dnp:
                continue
            fets.append((fet, pads_on(fet, gate_net), gate_net))
        gate_resistors = [context.footprint(ref) for ref in bridge.get("gate_resistors") or []]
        gate_resistors = [fp for fp in gate_resistors if fp is not None and not fp.dnp]
        for ref in bridge.get("pulldowns") or []:
            resistor = context.footprint(ref)
            if resistor is None or resistor.dnp:
                continue
            nets = {pad.net for pad in resistor.pads if pad.net}
            linked = []
            for fet, gate_pads, gate_net in fets:
                if not gate_pads:
                    continue
                behind = any(gate_net in {p.net for p in series.pads} and nets & {p.net for p in series.pads}
                             for series in gate_resistors)
                if gate_net in nets or behind:
                    linked.append((fet, gate_pads))
            if not linked:                            # the classifier names it for this bridge: both gates
                linked = [(fet, gate_pads) for fet, gate_pads, _net in fets if gate_pads]
            serves.setdefault(ref, [])
            serves[ref] += [entry for entry in linked if entry[0].ref not in {known[0].ref for known in serves[ref]}]
        for ref in bridge.get("snubbers") or []:
            part = context.footprint(ref)
            if part is None or part.dnp:
                continue
            snubbers.setdefault(ref, [])
            snubbers[ref] += [fet for fet, _pads, _net in fets if fet.ref not in {known.ref for known in snubbers[ref]}]
    items = []
    for ref in sorted(serves):
        resistor = context.footprint(ref)
        choices = [(gap(own, gate), fet.ref, gate.name) for fet, gate_pads in serves[ref] for gate in gate_pads
                   for own in resistor.pads if own.net]
        if not choices:
            continue
        value, fet_ref, gate_name = min(choices)
        items.append({"item": ref, "value": round(value, 3), "limit": PULLDOWN_MAX, "unit": "mm",
                      "pass": bool(value <= PULLDOWN_MAX + 1e-9), "note": f"gate-source resistor, to the gate pad {gate_name}",
                      "kind": "pulldown", "fet": fet_ref})
    for ref in sorted(snubbers):
        part = context.footprint(ref)
        choices = [(gap(own, other), fet.ref) for fet in snubbers[ref] for other in fet.pads if other.net
                   for own in part.pads if own.net]
        if not choices:
            continue
        value, fet_ref = min(choices)
        items.append({"item": ref, "value": round(value, 3), "limit": SNUBBER_MAX, "unit": "mm",
                      "pass": bool(value <= SNUBBER_MAX + 1e-9), "note": f"snubber part, to {fet_ref}",
                      "kind": "snubber", "fet": fet_ref})
    return {"name": name, "items": items}


# --------------------------------------------------------------------------------------------- E18
def ground_islands(context: Context, layer: str) -> list:
    """The pieces of KiCad's ground fill on a layer that are large enough to be islands: [(polygon, net)]."""
    cache = context.__dict__.setdefault("_ground_islands", {})
    if layer not in cache:
        pieces = []
        for net in sorted(context.ground_nets):
            fills = []
            for zone in context.board.copper_zones:
                if zone.net == net and layer in zone.layers:
                    fill = zone.fill(layer)
                    if not fill.is_empty:
                        fills.append(fill)
            if not fills:
                continue
            for piece in copper._polygons(unary_union(fills)):
                if piece.area >= ISLAND_MIN_MM2:
                    shapely.prepare(piece)
                    pieces.append((piece, net))
        cache[layer] = pieces
    return cache[layer]


def reference_layer(context: Context, layer: str) -> Optional[str]:
    """The reference layer of a track layer: the neighbouring ground plane layer of the judge input (the nearer one
    in the stack when both are); on a board without one, the neighbouring layer with the most ground fill."""
    stackup = context.board.stackup
    planes, pours = [], []
    for other in context.neighbours(layer):
        islands = ground_islands(context, other)
        if not islands:
            continue
        area = sum(piece.area for piece, _net in islands)
        if other in context.plane_layers:
            planes.append((round(float(stackup.distance(layer, other)), 4), -area, other))
        pours.append((-area, other))
    if planes:
        return min(planes)[2]
    return min(pours)[1] if pours else None


def moats(context: Context, layer: str) -> list:
    """Rule areas that forbid a copper pour on the layer: the cuts a board separates its grounds with."""
    cache = context.__dict__.setdefault("_moats", {})
    if layer not in cache:
        cache[layer] = [zone.outline for zone in context.board.keepouts
                        if layer in zone.layers and (zone.keepout or {}).get("copperpour") == "not_allowed"]
    return cache[layer]


def ground_conductor(context: Context) -> copper.NetCopper:
    """All ground nets of the board as one conductor: a two-pad part between two ground nets joins them."""
    cache = context.__dict__.setdefault("_ground_conductor", [])
    if not cache:
        ground = context.ground_nets
        ties: Dict[str, list] = {}
        for fp in context.board.footprints:
            if fp.dnp:
                continue
            pads = [pad for pad in fp.pads if pad.net in ground]
            if len({pad.net for pad in pads}) < 2 or len([pad for pad in fp.pads if pad.net]) != len(pads):
                continue
            for first, second in zip(pads, pads[1:]):
                bridge = LineString([first.pos, second.pos]).buffer(0.15)
                for layer in set(first.copper_layers) & set(second.copper_layers):
                    ties.setdefault(layer, []).append(bridge)
        cache.append(copper.NetCopper(context, ground, extra_shapes=ties))
    return cache[0]


def crossings(context: Context, net: str) -> list:
    """Where the tracks of a net cross a split of the ground under them: from over one ground island to over
    another, or over a moat (a rule area that forbids the pour) inside one island.
    [{layer, reference, leave, arrive, at, gap_mm, kind}]"""
    by_layer: Dict[str, list] = {}
    for track in context.tracks_of(net):
        by_layer.setdefault(track.layer, []).append(LineString([track.start, track.end]))
    found = []
    for layer, lines in by_layer.items():
        reference = reference_layer(context, layer)
        if reference is None:
            continue
        islands = ground_islands(context, reference)
        cuts = moats(context, reference)
        if not cuts and len({island_net for _piece, island_net in islands}) < 2:
            continue                                  # one ground net and no moat: this layer has no split
        merged = linemerge(lines) if len(lines) > 1 else lines[0]
        for line in ([merged] if merged.geom_type == "LineString" else list(merged.geoms)):
            if line.length <= 0:
                continue
            spans = []                                # (from, to, net of the island) along the line
            for island, island_net in islands:
                if not island.intersects(line):
                    continue
                over = line.intersection(island)
                for part in ([over] if over.geom_type == "LineString" else list(getattr(over, "geoms", []))):
                    if part.geom_type != "LineString" or part.length <= 1e-6:
                        continue
                    ends = sorted((line.project(Point(part.coords[0])), line.project(Point(part.coords[-1]))))
                    spans.append((ends[0], ends[1], island_net))
            spans.sort()
            for (_a0, a1, first), (b0, _b1, second) in zip(spans, spans[1:]):
                if b0 < a1 + 1e-6:
                    continue
                kind = f"from {first} to {second}" if first != second else None
                if kind is None and any(cut.intersects(substring(line, a1, b0)) for cut in cuts):
                    kind = "over a moat"
                if kind is None:
                    continue                          # a hole in the pour that nobody cut on purpose
                leave, arrive = line.interpolate(a1), line.interpolate(b0)
                middle = line.interpolate((a1 + b0) / 2.0)
                found.append({"layer": layer, "reference": reference, "leave": (leave.x, leave.y),
                              "arrive": (arrive.x, arrive.y), "at": (middle.x, middle.y),
                              "gap_mm": b0 - a1, "kind": kind})
    return found


def check_e18(context: Context) -> dict:
    name = "signals across a ground split"
    if not context.has_ground_zone:
        return {"name": name, "items": [], "note": "not applicable: the board has no ground zone"}
    items = []
    conductor = None
    for net in sorted(set(context.signal_nets) | set(context.fast_nets)):
        found = crossings(context, net)
        if not found:
            continue
        if conductor is None:
            conductor = ground_conductor(context)
        worst, shown = None, []
        for crossing in found:
            start = (Point(crossing["leave"]).buffer(0.2), [crossing["reference"]])
            goal = (Point(crossing["arrive"]).buffer(0.2), [crossing["reference"]])
            way = conductor.distance([start], [goal], give_up=TIE_SEARCH)
            if way is None or math.isinf(way):
                distance = math.inf
            else:
                distance = way / 2.0
            crossing["tie_mm"] = distance
            if worst is None or distance > worst["tie_mm"]:
                worst = crossing
            shown.append(f"({crossing['at'][0]:.1f}, {crossing['at'][1]:.1f}) on {crossing['layer']} over "
                         f"{crossing['reference']}, {crossing['kind']}: "
                         + (f"no way round within {TIE_SEARCH / 2:.0f} mm" if math.isinf(distance) else f"{distance:.1f} mm"))
        far = math.isinf(worst["tie_mm"])
        items.append({"item": net, "value": round(TIE_SEARCH / 2.0, 1) if far else round(worst["tie_mm"], 2),
                      "limit": TIE_MAX, "unit": "mm", "pass": bool(not far and worst["tie_mm"] <= TIE_MAX + 1e-9),
                      "note": "; ".join(shown[:4]) + (f"; {len(shown) - 4} more" if len(shown) > 4 else "")
                              + ("; value: at least" if far else ""),
                      "crossings": len(found)})
    return {"name": name, "items": items,
            "definition": "reference layer: the neighbouring ground plane layer, else the neighbouring layer with "
                          "the most ground fill; split: the gap between the fills of two ground nets, or a rule "
                          "area that forbids the pour with ground on both sides; value: half the shortest way "
                          "through the ground copper of the board from where the track leaves the ground to where "
                          "it is over ground again"}


CHECKS = {"E8": check_e8, "E9": check_e9, "E17": check_e17, "E18": check_e18}
