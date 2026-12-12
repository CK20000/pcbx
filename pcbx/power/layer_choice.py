"""
pcbx.power.layer_choice - F2-1: the plane and power-region layers of a multilayer board, chosen from its supply nets.

    plan = layers(project, classes, currents)       classes = pcbx.classify.classify_nets(project),
                                                    currents = pcbx.rules.currents.estimate(project, classes)
    plan["layers"]      [{name, role, reason, rails}]            role as in pcbx.layerplan: gnd_plane, power_regions, signal
    plan["rails"]       [{net, amps, basis, parts, pads, width_mm, channels, as, layer, reason}]
                                                    as: plane (the only rail of its layer), region, track
    plan["designer"]    what the board's own zones say: {source, layers: {name: role}, rails: {net: as}}
    plan["agreement"]   chosen against designer, layer by layer and rail by rail, with the differences

What is decided, and from what (knowledge/research/power_regions.md, section 3 point 7):

  rails    A supply net is given a REGION when many parts hang on it (`region.min_parts`: each part then reaches the
           rail through one via instead of a tree of tracks) or when its track would be several routing channels
           wide (`region.min_channels`; the width is the IPC-2152 width of the net's current on the thinnest
           copper of the stack without a plane's help - the careful side: a track of the rail may have to run
           there - and a channel is one default track plus one clearance), provided at least three parts share
           it (`region.min_parts_shared`: two parts are a connection, not a rail). Every other supply net stays a
           TRACK.
           A board with fewer than four copper layers has no inner layer for a region: every rail is a track.
           A rail whose width is more than the board's narrow side cannot be carried by one layer at all: the
           plan says so (`wider_than_the_board`) - it needs copper on several layers, as the designers of motor
           drives give it.
  layers   The ground planes lie next to the outer layers, where the parts and their fast nets are: every outer
           layer gets its return path directly under it. The rails with a region share the inner layer in the
           middle of the stack (v1's usual stack, pcbx.layerplan._from_stack). Where NO rail needs a region that
           layer is not left empty: on four layers it becomes a second ground plane (the far outer layer gets its
           return path), on more layers a signal layer.
  plane    One rail alone on its layer takes the whole layer: a supply plane (pcbx.layerplan `supply_planes`).

This is the choice from the supply nets ALONE, as for a board that has no zone yet. What the designer drew is read
beside it (pcbx.layerplan.plan on the board as it is) and the agreement is reported - it is a report, not a
target: designers differ (an ESC gives its inner layers to the battery and the phases and routes 3.3 V as tracks).
Which of two rails goes to which layer when their trees cross is decided on the placed board (pcbx.power, F2-2).
Nothing here changes a board, and no engine stage calls it yet: it is inert until the regions' switch is on.
"""
from __future__ import annotations

import math
from pathlib import Path
from typing import Dict, List, Optional

from .. import layerplan
from ..rules import currents as currents_module
from ..rules import ipc2152
from . import values

SCHEMA = 1
COPPER_AREA = ("plane", "region", "pour")       # a designer's rail that is copper area, not a track


def rail_facts(project, classes: dict, currents: dict) -> List[dict]:
    """What is known of every supply net, sorted by name: its current with its basis, the parts and pads on it, the
    IPC-2152 width of its current on an outer layer (no plane counted) and how many routing channels that is."""
    board = project.board()
    plain = project.rules().for_net("")                     # the Default class under the board's own custom rules
    channel = float(plain.track_width) + float(plain.clearance)
    dt = float(currents.get("default_dt_k") or currents_module.default_dt_k())
    board_mm = float(board.thickness or 1.6)
    # the thinnest copper of the stack: a track of the rail may have to run there - the careful side
    thin = min(board.copper_layers, key=lambda layer: (board.stackup.copper_thickness(layer), board.copper_layers.index(layer)))
    t_cu_um = round(board.stackup.copper_thickness(thin) * 1000.0, 2)
    outline = board.outline
    if outline is not None and not outline.is_empty:
        minx, miny, maxx, maxy = outline.bounds
    else:
        minx, miny, maxx, maxy = board.bounds()
    narrow_side = round(min(maxx - minx, maxy - miny), 3)
    pads_of = board.net_pads()
    known = currents.get("nets") or {}
    facts = []
    for net in layerplan.supply_nets(classes):
        entry = known.get(net) or {}
        amps = float(entry["amps"]) if entry.get("amps") else None
        pads = pads_of.get(net, [])
        parts = sorted({pad.fp.ref for pad in pads})
        width = None
        extrapolated = False
        if amps:
            result = ipc2152.width_mm(amps, dt, t_cu_um, board_mm, None, None, "revised")
            width = max(float(plain.track_width_min or 0.0), float(result["width_mm"]))
            extrapolated = bool(result["extrapolated"])
        channels = max(1, math.ceil((width + float(plain.clearance)) / channel - 1e-9)) if width and channel > 0 else 1
        facts.append({"net": net, "amps": amps, "basis": entry.get("basis"), "parts": len(parts), "pads": len(pads),
                      "width_mm": None if width is None else round(width, 3), "channels": channels,
                      "wider_than_the_board": bool(width and width > narrow_side),
                      "width_inputs": {"dt_k": dt, "t_cu_um": t_cu_um, "board_mm": board_mm, "layer": thin,
                                       "plane": None, "extrapolated": extrapolated,
                                       "track_mm": round(float(plain.track_width), 4),
                                       "clearance_mm": round(float(plain.clearance), 4),
                                       "board_narrow_side_mm": narrow_side}})
    return facts


def _decide_rail(fact: dict, multilayer: bool, min_parts: int, min_channels: int, min_shared: int = 3) -> dict:
    """`as` (region or track) and the reason, for one rail."""
    amps = "no current known" if fact["amps"] is None else f"{fact['amps']:g} A"
    width = "" if fact["width_mm"] is None else f" in a {fact['width_mm']:g} mm track ({fact['channels']} channel(s))"
    if not multilayer:
        return {"as": "track", "reason": f"fewer than four copper layers: there is no inner layer for a region "
                                         f"({amps}{width}, {fact['parts']} parts)"}
    if fact["parts"] >= min_parts:
        return {"as": "region", "reason": f"{fact['parts']} parts hang on it ({min_parts} or more): each reaches the rail "
                                          f"through one via into a region instead of a tree of tracks ({amps})"}
    if fact["amps"] is not None and fact["channels"] >= min_channels and fact["parts"] < min_shared:
        return {"as": "track", "reason": f"{amps}{width}, but only {fact['parts']} parts: a connection between them, not a "
                                         f"rail to distribute - a wide track or a pour on their own layer, no region"}
    if fact["amps"] is not None and fact["channels"] >= min_channels:
        inputs = fact["width_inputs"]
        return {"as": "region", "reason": f"{amps} needs a {fact['width_mm']:g} mm track on {inputs['t_cu_um']:g} um copper "
                                          f"(IPC-2152, {inputs['dt_k']:g} K, no plane counted): {fact['channels']} routing "
                                          f"channels wide ({min_channels} or more) - a region, not a track through the "
                                          f"signal field ({fact['parts']} parts)"}
    return {"as": "track", "reason": f"{amps}{width}, {fact['parts']} parts: under {min_parts} parts and under "
                                     f"{min_channels} channels - a track"}


def _choose_layers(copper: List[str], any_region: bool) -> Dict[str, dict]:
    """{layer: {role, reason}} for the stack, from the supply nets alone."""
    count = len(copper)
    chosen = {layer: {"role": "signal", "reason": ""} for layer in copper}
    if count <= 2:
        for layer in copper:
            chosen[layer]["reason"] = "two copper layers: both carry signals; a ground pour is the designer's or v1's choice"
        return chosen
    chosen[copper[1]] = {"role": "gnd_plane", "reason": f"return path: the ground plane directly under {copper[0]}, where "
                                                        f"the parts and their fast nets are"}
    if count >= 6:
        chosen[copper[-2]] = {"role": "gnd_plane", "reason": f"return path: the ground plane directly above {copper[-1]}"}
    # the layer of the regions: the inner layer in the middle of the stack (v1's usual stack); three layers have none
    power = None if count == 3 else copper[count // 2 - 1] if count >= 6 else copper[2]
    said = {}
    if power is not None and any_region:
        chosen[power] = {"role": "power_regions", "reason": "the rails that need a region share the inner layer in the "
                                                            "middle of the stack; a neighbour of it is closed for fast "
                                                            "nets unless a ground plane is its other neighbour (HR-SI-01)"}
    elif power is not None and count == 4:
        chosen[power] = {"role": "gnd_plane", "reason": f"no rail needs a region: the second inner layer is a ground plane "
                                                        f"and {copper[-1]} gets its return path"}
    elif power is not None:
        said[power] = "no rail needs a region: the layer of the regions carries signals; "
    for index, layer in enumerate(copper):
        if chosen[layer]["role"] != "signal":
            continue
        beside = [copper[other] for other in (index - 1, index + 1)
                  if 0 <= other < count and chosen[copper[other]]["role"] == "gnd_plane"]
        chosen[layer]["reason"] = said.get(layer, "") + (
            f"signals, with {beside[0]} as their return path" if beside else
            "signals; no ground plane next to it: closed for fast nets (HR-SI-01)")
    return chosen


def _designer(project, classes: dict, share_min: float, layer_share_min: float) -> dict:
    """What the board's own copper says. The role of an inner layer is v1's reading of it (pcbx.layerplan: tracks,
    ground pours) - EXCEPT where supply nets fill more of the layer than ground does and at least `layer_share_min`
    of the board: that is a layer of supply regions or of a supply plane, whatever tracks it carries (measured on
    the designers' boards of the benchmark, 2026-12-07: cynthion In2.Cu +3V3 52 % of the board, royalblue54l_feather
    In4.Cu VDD 61 %, public_motormonster In1.Cu Vdrive 38 % + +12V 23 % against 21 % ground - v1's plan calls all
    three `signal`). The copper is KiCad's FILL where the board comes filled (`measured: fill`), else the zones'
    outlines (`measured: outline`).
    Per supply net how the designer carries it - plane (a board-wide zone on an inner layer), region (a zone on an
    inner layer), pour (zones on outer layers only), track (no zone of weight)."""
    board = project.board()
    copper = list(board.copper_layers)
    plan = layerplan.plan(project, classes)
    roles = {entry["name"]: entry["role"] for entry in plan["layers"]}
    supply = layerplan.supply_nets(classes)
    ground = set(classes.get("ground_nets") or ())
    outline = board.outline
    area = outline.area if outline is not None and not outline.is_empty else 0.0
    inner = set(copper[1:-1])
    filled = any(zone.is_filled for zone in board.copper_zones)
    per_net: Dict[str, Dict[str, float]] = {}                # net -> layer -> mm2 of its zones there
    for zone in board.copper_zones:
        if not zone.net or zone.outline is None or zone.outline.is_empty:
            continue
        for layer in zone.layers:
            if layer in copper:
                value = zone.filled_area(layer) if filled else zone.outline.area
                slot = per_net.setdefault(zone.net, {})
                slot[layer] = slot.get(layer, 0.0) + float(value)
    shares = {}
    for layer in copper[1:-1]:
        of_ground = sum(per_net.get(net, {}).get(layer, 0.0) for net in ground) / area if area else 0.0
        rails_here = {net: per_net[net][layer] / area for net in supply if area and per_net.get(net, {}).get(layer)}
        of_supply = sum(rails_here.values())
        shares[layer] = {"ground": round(of_ground, 4), "supply": round(of_supply, 4),
                         "rails": {net: round(value, 4) for net, value in sorted(rails_here.items(), key=lambda item: (-item[1], item[0]))}}
        if of_supply > of_ground and of_supply >= layer_share_min:
            roles[layer] = "power_regions"
    rails = {}
    for net in supply:
        on_inner = max((value for layer, value in per_net.get(net, {}).items() if layer in inner), default=0.0)
        on_outer = max((value for layer, value in per_net.get(net, {}).items() if layer not in inner), default=0.0)
        planes = [layer for layer in copper[1:-1] if net in board.supply_planes(layer, [net])]
        least = share_min * area
        if planes:
            rails[net] = "plane"
        elif on_inner > 0 and on_inner >= least:
            rails[net] = "region"
        elif on_outer > 0 and on_outer >= least:
            rails[net] = "pour"
        else:
            rails[net] = "track"
    return {"source": plan["source"], "layers": roles, "rails": rails, "copper": shares, "measured": "fill" if filled else "outline"}


def _simple(role: str) -> str:
    """The role as the choice knows it: `signal_no_fast` and `mixed` are signal layers."""
    return role if role in ("gnd_plane", "power_regions") else "signal"


def layers(project, classes: dict, currents: dict) -> dict:
    """The plan of F2-1 for the board of `project` (module text). Deterministic; nothing is written."""
    board = project.board()
    copper = list(board.copper_layers)
    multilayer = len(copper) >= 4           # a region needs an inner layer beside the ground plane
    min_parts = values.get("region.min_parts")
    min_channels = values.get("region.min_channels")
    min_shared = values.get("region.min_parts_shared")
    share = values.get("region.area_share_min")
    rails = []
    for fact in rail_facts(project, classes, currents):
        decided = _decide_rail(fact, multilayer, int(min_parts["value"]), int(min_channels["value"]), int(min_shared["value"]))
        rails.append({**fact, **decided, "layer": None})
    regions = [rail for rail in rails if rail["as"] == "region"]
    chosen = _choose_layers(copper, bool(regions))
    power = [layer for layer in copper if chosen[layer]["role"] == "power_regions"]
    # hardest first: the order in which the regions are grown (current x parts, then the name)
    regions.sort(key=lambda rail: (-(rail["amps"] or 0.0) * rail["parts"], rail["net"]))
    for rail in regions:
        rail["layer"] = power[0] if power else None
    if len(regions) == 1 and power:
        regions[0]["as"] = "plane"
        regions[0]["reason"] += f"; the only rail of {power[0]}: it takes the whole layer as a supply plane"
    for rail in regions:
        if rail["wider_than_the_board"]:
            rail["reason"] += (f"; its {rail['width_mm']:g} mm are more than the board's narrow side of "
                               f"{rail['width_inputs']['board_narrow_side_mm']:g} mm: one layer cannot carry it - it "
                               f"needs copper on several layers (pours on the outer layers beside its region)")
    entries = []
    for layer in copper:
        entries.append({"name": layer, "role": chosen[layer]["role"], "reason": chosen[layer]["reason"],
                        "rails": [rail["net"] for rail in regions if rail["layer"] == layer]})
    layer_share = values.get("region.layer_share_min")
    designer = _designer(project, classes, float(share["value"]), float(layer_share["value"]))
    inner = copper[1:-1]
    layer_differences = [{"layer": layer, "chosen": chosen[layer]["role"], "designer": designer["layers"].get(layer)}
                         for layer in inner if _simple(designer["layers"].get(layer, "signal")) != chosen[layer]["role"]]
    rail_differences = [{"net": rail["net"], "chosen": rail["as"], "designer": designer["rails"].get(rail["net"])}
                        for rail in rails
                        if (rail["as"] in COPPER_AREA) != (designer["rails"].get(rail["net"]) in COPPER_AREA)]
    agreement = {"layers": {"same": len(inner) - len(layer_differences), "of": len(inner), "differences": layer_differences},
                 "rails": {"same": len(rails) - len(rail_differences), "of": len(rails), "differences": rail_differences},
                 "note": "the designer's side: an inner layer is v1's reading of its tracks and ground pours, but a layer "
                         "of supply regions or a supply plane where supply nets fill more of it than ground and at least "
                         f"{float(layer_share['value']) * 100:g} % of the board (designer.copper, measured on "
                         f"{designer['measured']}); a rail agrees when both sides carry it as copper area (plane, region, "
                         "pour) or both as a track"}
    return {"schema": SCHEMA, "board": Path(board.path).stem if board.path else project.name, "copper_layers": copper,
            "layers": entries, "rails": rails, "region_order": [rail["net"] for rail in regions],
            "power_layers": power, "designer": designer, "agreement": agreement,
            "parameters": [min_parts, min_channels, min_shared, share, layer_share],
            "source": "chosen from the supply nets alone (pcbx.power.layers, F2-1)"}
