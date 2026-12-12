"""
pcbx.checker.checks_place - the placement checks E4, E5, E6, E7, E19, E20 (ACCEPTANCE.md section 6): the owner's
fc_check.py (sources/FC/H743_FC/fc_check.py), derived from the netlist and the part classes for any board.

    E4   decoupling distance                HR: preferences placement.distances_mm
         one item per supply input pin of an IC: gap to its nearest capacitor of 1 uF or less between that net
         and ground, <= 1.0 mm;  one item per bulk capacitor above 1 uF: gap to its power pin, <= 3.0 mm
    E5   crystal                            HR-SI-06
         (a) per leg net: routed length crystal pad -> IC pin, <= 5.0 mm or the human reference when longer;
         (b) per crystal: foreign track (mm) and foreign vias (count) inside the courtyard grown by 0.2 mm, on the
             part's layer and every layer down to the first ground plane: 0;  (c) per load capacitor: gap <= 1.0 mm
    E6   sensitive parts away from noisy copper   HR-SI-05
         one item per sensitive part - noisy item pair within 12 mm: smallest copper distance, >= 3.0 mm
    E7   converter switch node and hot loop
         (a) per converter: switch pin to inductor pad, Manhattan distance of the pad centres, <= 3.0 mm;
         (b) area of the polygon input-capacitor supply pad -> VIN pin -> PGND pin -> input-capacitor ground pad,
             <= the human reference
    E19  switching parts under the controller
         one item per converter IC, converter inductor, output capacitor (above 1 uF between the converter's
         output net and ground) and capacitor on a switch net: 1 when it sits on the other side inside the outline
         of the main controller, else 0;  passes when 0
    E20  bus length targets
         one item per bus net that starts at the main controller: Manhattan distance from the controller pin to the
         farthest pad of the net; USB <= 12, SPI <= 12, UART <= 15, motor outputs <= 15 mm on a board smaller than
         50 x 50 mm, otherwise <= 0.5 x (board width + height)

Gaps are copper to copper, projected onto the board plane (the side of the board is ignored: a capacitor under
its pin on the other side has gap 0). What the checks take from the judge inputs is only what the netlist
decides: part classes, which nets are ground / supply, the converters' pins and nets, the crystals with their load
capacitors, the buses, the main controller, sensitive parts, and KiCad's pin types (pins.json). WHICH capacitor is
the nearest one is measured on the judged board - the classifier's own pairing follows the placement it saw.

How the owner's hand-written table is met on his own board: pcbx/checker/tests/test_checks_place.py (CASE-030).
"""
from __future__ import annotations

import math
from typing import Dict, Iterable, List, Optional, Tuple

import shapely
from shapely.geometry import LineString, Point, Polygon
from shapely.ops import unary_union

from . import copper, limits
from .context import IC_CLASSES, POWER_PIN_TYPES, REGULATOR_CLASSES, Context

SMALL_CAP_MAX_F = 1.0e-6                                             # "capacitor of 1 uF or less" (ACCEPTANCE E4)
DECAP_MAX = float(limits.pref("placement", "distances_mm", "decoupling_to_pin_max"))        # 1.0 mm
BULK_MAX = float(limits.pref("placement", "distances_mm", "bulk_cap_to_pin_max"))           # 3.0 mm
SWITCH_NODE_MAX = float(limits.pref("placement", "distances_mm", "buck_switch_node_max"))   # 3.0 mm
CRYSTAL_LEG_MAX = float(limits.pref("placement", "distances_mm", "crystal_leg_max"))        # 5.0 mm
LOAD_CAP_MAX = float(limits.pref("placement", "distances_mm", "crystal_load_cap_to_crystal_max"))   # 1.0 mm
SENSITIVE_MIN = float(limits.hard_param("HR-SI-05", "sensitive_to_noisy_min_mm"))           # 3.0 mm
COURTYARD_GROWTH = float(limits.hard_param("HR-SI-06", "courtyard_growth_mm"))              # 0.2 mm
PAIR_WINDOW = 12.0                                                   # mm: "pair within 12 mm" (ACCEPTANCE E6)
SMALL_BOARD = 50.0                                                   # mm: "smaller than 50 x 50 mm" (ACCEPTANCE E20)
BUS_LIMITS = (("USB", 12.0), ("SPI", 12.0), ("UART", 15.0), ("USART", 15.0), ("MOTOR", 15.0))   # ACCEPTANCE E20
HUMAN_TOLERANCE = 1.02                                               # "the human reference ... with 2 % tolerance"
# parts a capacitor can "belong to" in the pairing table that is written beside the items (not scored)
PAIRING_CLASSES = IC_CLASSES | {"unknown", "crystal", "inductor", "mosfet", "bjt", "fuse", "ferrite_bead"}


# --------------------------------------------------------------------------------------------- geometry
def gap(pad_a, pad_b) -> float:
    """Copper-to-copper distance of two pads, projected onto the board plane (0 when they overlap in the view)."""
    return float(pad_a.polygon().distance(pad_b.polygon()))


def fc_check_gap(pad_a, pad_b) -> float:
    """The owner's quick measure (fc_check.py pad_gap): centre distance minus half the smaller side of each pad."""
    (ax, ay), (bx, by) = pad_a.pos, pad_b.pos
    return max(0.0, math.hypot(ax - bx, ay - by) - min(pad_a.w, pad_a.h) / 2.0 - min(pad_b.w, pad_b.h) / 2.0)


def manhattan(pad_a, pad_b) -> float:
    (ax, ay), (bx, by) = pad_a.pos, pad_b.pos
    return abs(ax - bx) + abs(ay - by)


def loop_area(points: Iterable[Tuple[float, float]]) -> float:
    """Area enclosed by the closed path through the points in their order (both lobes when it crosses itself)."""
    points = list(points)
    if len(points) < 3:
        return 0.0
    polygon = Polygon(points)
    if polygon.is_valid:
        return float(polygon.area)
    return float(shapely.make_valid(polygon).area)


def human_limit(context: Context, check_id: str, item: str, own_value: Optional[float], factor: float = HUMAN_TOLERANCE,
                key: str = "value"):
    """(limit, note, leave_out) for a limit that is "the human reference".

    Judging the human original itself (no reference given): the limit is the board's own value.
    Judging a result: the value of the same item in the human check.json, with 2 % tolerance; when the human
    check has no such item or no value there, the item is left out for everybody."""
    if not context.has_reference:
        if own_value is None:
            return None, "", True
        return own_value, "this is the reference", False
    reference = context.human(check_id, item, key)
    if reference is None:
        return None, "", True
    return float(reference) * factor, f"human reference {float(reference):.2f}", False


# --------------------------------------------------------------------------------------------- E4
def is_supply_input(context: Context, fp, pad, listed: set) -> bool:
    """A supply input pin: KiCad pin type power_in. Where no pin type is known (no pins.json and none in the board
    file) the pins the frozen classes.json lists under `decoupling` are taken."""
    kind = context.pin_type(fp.ref, pad.number)
    if kind:
        return kind == "power_in"
    return (fp.ref, pad.number) in listed


def is_power_pin(context: Context, fp, pad, listed: set) -> bool:
    kind = context.pin_type(fp.ref, pad.number)
    if kind:
        return kind in POWER_PIN_TYPES
    return (fp.ref, pad.number) in listed


def decoupled_nets(context: Context) -> set:
    """Nets that count as supply nets for decoupling: the supply nets of the judge inputs and every net the
    classifier lists a decoupling capacitor on (filtered analog supplies, regulator capacitor pins)."""
    nets = set(context.supply_nets)
    nets.update(entry.get("net") for entry in context.classes.get("decoupling") or [] if entry.get("net"))
    return nets - context.ground_nets


def capacitor_pairs(context: Context) -> List[dict]:
    """Every populated capacitor that has a pad on a ground net, with the pin it sits nearest to on its other net
    (copper to copper): pins of ICs, crystals, inductors, FETs, fuses. Not scored - this is the table people
    compare with a hand-made list such as the CAPS dict of the owner's fc_check.py (60 of its 68 pairs come out
    the same on the H743; KiCad's pin types do not help further: VREF+ and EN are both 'input' there)."""
    pairs = []
    ground = context.ground_nets
    targets: Dict[str, list] = {}
    for fp in context.board.footprints:
        if fp.dnp or context.part_class(fp.ref) not in PAIRING_CLASSES:
            continue
        for pad in fp.pads:
            if pad.net and pad.net not in ground:
                targets.setdefault(pad.net, []).append(pad)
    seen = set()
    for net, entries in sorted(_all_caps(context).items()):
        for fp, pad in entries:
            if (fp.ref, net) in seen:
                continue
            seen.add((fp.ref, net))
            candidates = [other for other in targets.get(net, []) if other.fp is not fp]
            if not candidates:
                continue
            nearest = min(candidates, key=lambda other: (gap(pad, other), other.name))
            pairs.append({"cap": fp.ref, "pin": nearest.name, "net": net, "gap_mm": round(gap(pad, nearest), 3),
                          "fc_check_mm": round(fc_check_gap(pad, nearest), 3),
                          "value_f": context.capacitor_value(fp.ref), "opposite_side": fp.side != nearest.fp.side})
    return sorted(pairs, key=lambda entry: entry["cap"])


def _all_caps(context: Context) -> dict:
    context.capacitors_to_ground("")                    # fills the cache
    return context.__dict__.get("_caps_to_ground") or {}


def check_e4(context: Context) -> dict:
    name = "decoupling distance"
    listed = {(entry.get("ic"), str(entry.get("pin"))) for entry in context.classes.get("decoupling") or []}
    supply = decoupled_nets(context)
    items = []
    # (1) each supply input pin of each IC with its nearest capacitor of 1 uF or less on the same net and ground
    for fp in sorted(context.board.footprints, key=lambda f: f.ref):
        if fp.dnp or not context.is_ic(fp.ref):
            continue
        by_number: Dict[str, list] = {}
        for pad in fp.pads:
            if pad.net and pad.net in supply and is_supply_input(context, fp, pad, listed):
                by_number.setdefault(pad.number, []).append(pad)
        for number in sorted(by_number, key=lambda text: (len(text), text)):
            pads = by_number[number]
            net = pads[0].net
            small = [(cap_fp, cap_pad) for cap_fp, cap_pad in context.capacitors_to_ground(net)
                     if (context.capacitor_value(cap_fp.ref) or 0.0) <= SMALL_CAP_MAX_F
                     and context.capacitor_value(cap_fp.ref) is not None]
            if not small:
                continue                                 # the net has no small capacitor at all: see the bulk items
            value, cap_fp, cap_pad, pin_pad = min(((gap(cap_pad, pad), cap_fp, cap_pad, pad) for cap_fp, cap_pad in small
                                                   for pad in pads), key=lambda entry: (entry[0], entry[1].ref))
            items.append({"item": f"{fp.ref}.{number}", "value": round(value, 3), "limit": DECAP_MAX, "unit": "mm",
                          "pass": bool(value <= DECAP_MAX + 1e-9),
                          "note": f"nearest capacitor {cap_fp.ref} ({cap_fp.value}) on {net}"
                                  + (", other side" if cap_fp.side != fp.side else ""),
                          "kind": "small", "capacitor": cap_fp.ref, "net": net,
                          "pin_name": context.pin_name(fp.ref, number),
                          "fc_check_mm": round(fc_check_gap(cap_pad, pin_pad), 3)})
    # (2) each bulk capacitor above 1 uF with its power pin: a regulator pin, a converter inductor or - when that is
    #     nearer - the supply pin of an IC on its net
    inductors = {entry.get("inductor") for entry in context.classes.get("converters") or [] if entry.get("inductor")}
    power_pads: Dict[str, list] = {}
    for fp in context.board.footprints:
        if fp.dnp:
            continue
        part_class = context.part_class(fp.ref)
        for pad in fp.pads:
            if not pad.net or pad.net not in supply:
                continue
            if fp.ref in inductors or part_class == "inductor":
                power_pads.setdefault(pad.net, []).append(pad)
            elif (part_class in REGULATOR_CLASSES or context.is_ic(fp.ref)) and is_power_pin(context, fp, pad, listed):
                power_pads.setdefault(pad.net, []).append(pad)
    done = set()
    bulk_items = []
    for net in sorted(supply):
        for cap_fp, cap_pad in context.capacitors_to_ground(net):
            value_f = context.capacitor_value(cap_fp.ref)
            if value_f is None or value_f <= SMALL_CAP_MAX_F or (cap_fp.ref, net) in done:
                continue
            done.add((cap_fp.ref, net))
            targets = power_pads.get(net, [])
            if not targets:
                continue                                 # no regulator, inductor or IC supply pin on its net
            value, target = min(((gap(cap_pad, pad), pad) for pad in targets), key=lambda entry: (entry[0], entry[1].name))
            bulk_items.append({"item": cap_fp.ref, "value": round(value, 3), "limit": BULK_MAX, "unit": "mm",
                               "pass": bool(value <= BULK_MAX + 1e-9),
                               "note": f"bulk {cap_fp.value} on {net}, nearest power pin {target.name}"
                                       + (", other side" if cap_fp.side != target.fp.side else ""),
                               "kind": "bulk", "pin": target.name, "net": net,
                               "fc_check_mm": round(fc_check_gap(cap_pad, target), 3)})
    items += sorted(bulk_items, key=lambda entry: (len(entry["item"]), entry["item"]))
    return {"name": name, "items": items, "pairs": capacitor_pairs(context),
            "pin_types_from": ("pins.json" if context.pins.get("pins") else "the board file, else the decoupling list")}


# --------------------------------------------------------------------------------------------- E5
def crystal_layers(context: Context, fp) -> List[str]:
    """The copper layers under a crystal that must stay free of foreign copper: its own layer and every layer
    down to the first ground plane (not the plane itself); every layer when the board has no ground plane - or
    when the plane set is the one an engine handed in for its own call (`"frees": False`, N-028)."""
    layers = list(context.layers) if fp.side == "F" else list(reversed(context.layers))
    # N-028: the plane that frees a layer is the judge's own; the layers an engine's plan committed to free none
    planes = set(context.plane_layers) if getattr(context, "planes_free", True) else set()
    if not planes:
        return layers
    out = []
    for index, layer in enumerate(layers):
        if layer in planes and index > 0:
            break
        out.append(layer)
    return out


def crystal_foreign(context: Context, fp, nets) -> Tuple[List[str], list, list]:
    """Copper of other nets under a crystal (E5 (b), hard rule HR-SI-06): (layers that must stay free,
    [(track, mm inside the courtyard grown by 0.2 mm)], [vias]). The crystal's own nets and ground are allowed."""
    area = fp.courtyard().buffer(COURTYARD_GROWTH)
    layers = crystal_layers(context, fp)
    allowed = set(nets) | context.ground_nets | {""}
    under = []
    for track in context.board.tracks:
        if track.layer in layers and track.net not in allowed:
            inside = LineString(track.points).intersection(area).length
            if inside > 1e-6:
                under.append((track, inside))
    vias = [via for via in context.board.vias
            if via.net not in allowed and set(via.layers) & set(layers) and via.shape.intersects(area)]
    return layers, under, vias


def check_e5(context: Context) -> dict:
    name = "crystal"
    items = []
    ground = context.ground_nets
    for crystal in context.classes.get("crystals") or []:
        ref = crystal.get("ref")
        fp = context.footprint(ref)
        if fp is None or fp.dnp:
            continue
        nets = [net for net in crystal.get("nets") or [] if net]
        ic_fp = context.footprint(crystal.get("ic")) if crystal.get("ic") else None
        # (a) the routed length of each leg: crystal pad -> IC pin
        for net in nets:
            if not context.is_routed(net):
                items.append(context.unrouted_item(net, limit=CRYSTAL_LEG_MAX))
                continue
            crystal_pads = [pad for pad in fp.pads if pad.net == net]
            ic_pads = [pad for pad in ic_fp.pads if pad.net == net] if ic_fp is not None else []
            total = sum(track.length for track in context.tracks_of(net))
            length, traced = None, False
            if crystal_pads and ic_pads:
                graph = copper.TrackGraph(context, net)
                found = [copper.path_length(context, net, a, b, graph) for a in crystal_pads for b in ic_pads]
                found = [value for value in found if value is not None]
                if found:
                    length, traced = min(found), True
            if length is None:
                length = total                           # joined some other way (a pour): the net's track length
            reference = context.human("E5", net) if context.has_reference else length
            limit = max(CRYSTAL_LEG_MAX, float(reference)) if reference is not None else CRYSTAL_LEG_MAX
            items.append({"item": net, "value": round(length, 2), "limit": round(limit, 2), "unit": "mm",
                          "pass": bool(length <= limit + 1e-9),
                          "note": f"leg of {ref}" + ("" if traced else ", path not traced: track length of the net")
                                  + (f", limit is the human reference" if limit > CRYSTAL_LEG_MAX else ""),
                          "kind": "leg", "crystal": ref, "net_track_mm": round(total, 2)})
        # (b) foreign copper under the crystal
        layers, under, vias = crystal_foreign(context, fp, nets)
        track_mm = sum(inside for _track, inside in under)
        foreign_nets = {track.net for track, _inside in under}
        shown = ", ".join(sorted(foreign_nets)[:4])
        items.append({"item": f"{ref} foreign track", "value": round(track_mm, 2), "limit": 0.0, "unit": "mm",
                      "pass": bool(round(track_mm, 2) <= 0.0), "note": (f"on {', '.join(layers)}: {shown}" if shown else
                                                                       f"layers {', '.join(layers)}"),
                      "kind": "under", "crystal": ref})
        items.append({"item": f"{ref} foreign vias", "value": len(vias), "limit": 0, "unit": "vias",
                      "pass": not vias, "note": ", ".join(sorted({via.net for via in vias})[:4]),
                      "kind": "under", "crystal": ref})
        # (c) load capacitor to crystal pad
        for cap_ref in crystal.get("load_caps") or []:
            cap_fp = context.footprint(cap_ref)
            if cap_fp is None or cap_fp.dnp:
                continue
            gaps = [gap(cap_pad, pad) for cap_pad in cap_fp.pads for pad in fp.pads
                    if cap_pad.net and cap_pad.net == pad.net and cap_pad.net in nets]
            if not gaps:
                continue
            value = min(gaps)
            items.append({"item": f"{cap_ref} - {ref}", "value": round(value, 3), "limit": LOAD_CAP_MAX, "unit": "mm",
                          "pass": bool(value <= LOAD_CAP_MAX + 1e-9), "note": "load capacitor",
                          "kind": "load_cap", "crystal": ref})
    return {"name": name, "items": items}


# --------------------------------------------------------------------------------------------- E6
def net_copper(context: Context, nets: Iterable[str]) -> list:
    """Every piece of copper of the given nets as shapely geometry (pads, tracks, vias, zone fills), projected."""
    nets = set(nets)
    shapes = [pad.polygon() for fp in context.board.footprints if not fp.dnp for pad in fp.pads if pad.net in nets]
    shapes += [track.shape for track in context.board.tracks if track.net in nets]
    shapes += [via.shape for via in context.board.vias if via.net in nets]
    for zone in context.board.copper_zones:
        if zone.net in nets:
            for layer in zone.layers:
                fill = zone.fill(layer)
                if not fill.is_empty:
                    shapes.append(fill)
    return [shape for shape in shapes if not shape.is_empty]


def noisy_items(context: Context) -> List[dict]:
    """The noisy items of ACCEPTANCE E6: switch nodes (converters and half-bridge phase nodes), inductors of
    converters, USB and video copper. Each {"label", "nets", "refs", "shapes"}."""
    classes = context.classes
    out: List[dict] = []
    switch_nets = sorted(net for net, entry in (classes.get("nets") or {}).items()
                         if isinstance(entry, dict) and entry.get("class") == "switch_node")
    for net in switch_nets:
        out.append({"label": f"switch node {net}", "nets": {net}, "refs": set(), "shapes": net_copper(context, [net])})
    for converter in classes.get("converters") or []:
        ref = converter.get("inductor")
        fp = context.footprint(ref) if ref else None
        if fp is not None and not fp.dnp:
            out.append({"label": f"inductor {ref}", "nets": set(), "refs": {ref},
                        "shapes": [pad.polygon() for pad in fp.pads]})
    usb = set()
    for pair in classes.get("pairs") or []:
        if str(pair.get("kind", "")).lower() == "usb":
            usb.update(net for net in (pair.get("p"), pair.get("n")) if net)
    video = set()
    for bus, nets in (classes.get("buses") or {}).items():
        if bus.upper().startswith("USB"):
            usb.update(nets)
        if bus.upper().startswith("VIDEO"):
            video.update(nets)
    if usb:
        out.append({"label": "USB copper", "nets": usb, "refs": set(), "shapes": net_copper(context, usb)})
    if video:
        out.append({"label": "video copper", "nets": video, "refs": set(), "shapes": net_copper(context, video)})
    return [entry for entry in out if entry["shapes"]]


def check_e6(context: Context) -> dict:
    name = "sensitive parts away from noisy copper"
    sensitive = sorted(ref for ref, part in (context.classes.get("parts") or {}).items() if part.get("sensitive"))
    noisy = noisy_items(context)
    merged = [(entry, unary_union(entry["shapes"])) for entry in noisy]
    items = []
    for ref in sensitive:
        fp = context.footprint(ref)
        if fp is None or fp.dnp or not fp.pads:
            continue
        own_nets = {pad.net for pad in fp.pads if pad.net}
        body = unary_union([pad.polygon() for pad in fp.pads])
        for entry, shape in merged:
            if ref in entry["refs"] or (own_nets & entry["nets"]):
                continue                                 # the part belongs to that net itself
            distance = float(body.distance(shape))
            if distance >= PAIR_WINDOW:
                continue
            items.append({"item": f"{ref} - {entry['label']}", "value": round(distance, 2), "limit": SENSITIVE_MIN,
                          "unit": "mm", "pass": bool(distance >= SENSITIVE_MIN - 1e-9), "note": "",
                          "sensitive": ref, "noisy": entry["label"]})
    return {"name": name, "items": items, "sensitive_parts": sensitive, "noisy_items": [entry["label"] for entry in noisy]}


# --------------------------------------------------------------------------------------------- E7
def check_e7(context: Context) -> dict:
    name = "converter switch node and hot loop"
    items = []
    ground = context.ground_nets
    for converter in context.classes.get("converters") or []:
        ic_ref = converter.get("ic")
        ic = context.footprint(ic_ref)
        if ic is None or ic.dnp:
            continue
        switch_net, vin_net = converter.get("switch_net"), converter.get("vin_net")
        gnd_net = converter.get("gnd_net")
        # (a) switch pin to inductor pad
        inductor = context.footprint(converter.get("inductor")) if converter.get("inductor") else None
        switch_pads = [pad for pad in ic.pads if switch_net and pad.net == switch_net]
        if inductor is not None and not inductor.dnp and switch_pads:
            inductor_pads = [pad for pad in inductor.pads if pad.net == switch_net]
            if inductor_pads:
                value = min(manhattan(a, b) for a in switch_pads for b in inductor_pads)
                items.append({"item": f"{ic_ref} switch node", "value": round(value, 2), "limit": SWITCH_NODE_MAX,
                              "unit": "mm", "pass": bool(value <= SWITCH_NODE_MAX + 1e-9),
                              "note": f"{ic_ref} to {inductor.ref} on {switch_net}"
                                      + (", other side" if ic.side != inductor.side else ""), "kind": "switch_node"})
        # (b) the hot loop: input capacitor supply pad -> VIN pin -> PGND pin -> input capacitor ground pad
        vin_pads = [pad for pad in ic.pads if vin_net and pad.net == vin_net
                    and (pad.number == str(converter.get("vin_pin")) or not converter.get("vin_pin"))]
        vin_pads = vin_pads or [pad for pad in ic.pads if vin_net and pad.net == vin_net]
        gnd_pads = [pad for pad in ic.pads if pad.net and (pad.net == gnd_net or pad.net in ground)
                    and (pad.number == str(converter.get("gnd_pin")) or not converter.get("gnd_pin"))]
        gnd_pads = gnd_pads or [pad for pad in ic.pads if pad.net and (pad.net == gnd_net or pad.net in ground)]
        # the input capacitor: of the capacitors between the input net and ground the one nearest to the VIN pin
        # (the smallest polygon would prefer a far capacitor that happens to lie in line with the two pins)
        candidates = [(min(gap(cap_pad, vin) for vin in vin_pads), cap_fp.ref, cap_fp, cap_pad)
                      for cap_fp, cap_pad in (context.capacitors_to_ground(vin_net) if vin_net else []) if vin_pads]
        best = None
        if candidates and gnd_pads:
            distance, _ref, cap_fp, cap_pad = min(candidates, key=lambda entry: (entry[0], entry[1]))
            cap_ground = [pad for pad in cap_fp.pads if pad.net in ground]
            for vin in vin_pads:
                for pgnd in gnd_pads:
                    for back in cap_ground:
                        area = loop_area([cap_pad.pos, vin.pos, pgnd.pos, back.pos])
                        if best is None or area < best[0] - 1e-9:
                            best = (area, cap_fp.ref, vin.name, pgnd.name, distance)
        if best is not None:
            item = f"{ic_ref} hot loop"
            limit, note, leave_out = human_limit(context, "E7", item, best[0])
            if not leave_out:
                items.append({"item": item, "value": round(best[0], 3), "limit": round(limit, 3), "unit": "mm2",
                              "pass": bool(best[0] <= limit + 1e-9),
                              "note": f"{best[1]} - {best[2]} - {best[3]}; {note}", "kind": "hot_loop",
                              "capacitor": best[1], "capacitor_gap_mm": round(best[4], 3)})
    return {"name": name, "items": items}


# --------------------------------------------------------------------------------------------- E19
def output_capacitors(context: Context, converter: dict) -> List[str]:
    """The output capacitors of a converter: the capacitors of more than 1 uF between its output net and ground.

    This is an electrical set, the same on every board of a row. The classifier's `output_caps` is not (it deals
    the capacitors out by distance), and the plain set of all capacitors on the output net would also hold the
    100 nF capacitors at the loads of the rail, which are no switching parts. On the H743 the rule gives exactly
    the nine capacitors of the owner's fc_check.py. A capacitor whose value cannot be read counts when the
    classifier lists it under `output_caps`."""
    listed = [str(ref) for ref in converter.get("output_caps") or []]
    candidates = converter.get("output_cap_candidates")
    if candidates is None and converter.get("vout_net"):
        candidates = [fp.ref for fp, _pad in context.capacitors_to_ground(converter["vout_net"])]
    if candidates is None:
        return listed
    chosen = []
    for ref in candidates:
        value = context.capacitor_value(ref)
        if (value is not None and value > SMALL_CAP_MAX_F) or (value is None and ref in listed):
            chosen.append(str(ref))
    return chosen


def check_e19(context: Context) -> dict:
    name = "switching parts under the controller"
    controller = context.footprint(context.main_controller) if context.main_controller else None
    if controller is None or not controller.pads:
        return {"name": name, "items": [], "note": "not applicable: the board has no main controller"}
    xs = [pad.pos[0] for pad in controller.pads]
    ys = [pad.pos[1] for pad in controller.pads]
    candidates: Dict[str, str] = {}
    switch_nets = set()
    for converter in context.classes.get("converters") or []:
        if converter.get("ic"):
            candidates.setdefault(converter["ic"], "converter IC")
        if converter.get("inductor"):
            candidates.setdefault(converter["inductor"], "converter inductor")
        for ref in output_capacitors(context, converter):
            candidates.setdefault(ref, "output capacitor")
        if converter.get("switch_net"):
            switch_nets.add(converter["switch_net"])
    for fp in context.board.footprints:
        if context.part_class(fp.ref) == "capacitor" and any(pad.net in switch_nets for pad in fp.pads):
            candidates.setdefault(fp.ref, "switch-node capacitor")
    items = []
    for ref in sorted(candidates):
        fp = context.footprint(ref)
        if fp is None or fp.dnp or ref == controller.ref:
            continue
        under = fp.side != controller.side and min(xs) <= fp.x <= max(xs) and min(ys) <= fp.y <= max(ys)
        items.append({"item": ref, "value": 1 if under else 0, "limit": 0, "unit": "under the controller",
                      "pass": not under, "note": candidates[ref] + (f" under {controller.ref}" if under else "")})
    return {"name": name, "items": items, "controller": controller.ref}


# --------------------------------------------------------------------------------------------- E20
def bus_limit(bus: str, width: float, height: float) -> Optional[float]:
    """The length target of a bus (mm), or None when ACCEPTANCE names none for this kind on a small board."""
    if width >= SMALL_BOARD or height >= SMALL_BOARD:
        return 0.5 * (width + height)
    name = bus.upper()
    for prefix, limit in BUS_LIMITS:
        if name.startswith(prefix):
            return limit
    return None


def check_e20(context: Context) -> dict:
    name = "bus length targets"
    controller = context.footprint(context.main_controller) if context.main_controller else None
    if controller is None:
        return {"name": name, "items": [], "note": "not applicable: the board has no main controller"}
    x0, y0, x1, y1 = context.board.bounds()
    width, height = x1 - x0, y1 - y0
    ends: Dict[str, list] = {}
    for fp in context.board.footprints:
        if fp.dnp or fp is controller:
            continue
        for pad in fp.pads:
            if pad.net:
                ends.setdefault(pad.net, []).append(pad)
    items, seen = [], set()
    for bus in sorted(context.classes.get("buses") or {}):
        limit = bus_limit(bus, width, height)
        if limit is None:
            continue
        for net in sorted((context.classes.get("buses") or {})[bus]):
            if net in seen:
                continue
            pins = [pad for pad in controller.pads if pad.net == net]
            others = ends.get(net, [])
            if not pins or not others:
                continue
            seen.add(net)
            value = max(manhattan(pin, other) for pin in pins for other in others)
            items.append({"item": net, "value": round(value, 2), "limit": round(limit, 2), "unit": "mm",
                          "pass": bool(value <= limit + 1e-9), "note": f"bus {bus} from {pins[0].name}", "bus": bus})
    return {"name": name, "items": items, "board_mm": [round(width, 2), round(height, 2)], "controller": controller.ref}


CHECKS = {"E4": check_e4, "E5": check_e5, "E6": check_e6, "E7": check_e7, "E19": check_e19, "E20": check_e20}
