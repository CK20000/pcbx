"""
pcbx.power.values - the numbers of the power region manager, declared in the parameter registry (pcbx.params, F6-1;
swarm/INTERFACES.md C.3 and B.5): each with its unit, its origin and its reason, each read through the registry.

    record = values.get("region.min_parts")                         {"key", "value", "unit", "origin", "reason"}
    values.number("region.neck_mm", context)                        the value alone
    values.number("region.width", context, net="+5V", layer="In2.Cu", amps=1.2)      a calculated one, by its scope

No number of pcbx.power is written into its code. A constant has its reason here; a calculated value (`region.width`,
`zone.clearance`, `zone.min_thickness`) is computed from the run's own data - the rules.json dict the context carries
(`params.Context(rules=...)`) - and its record says how. The owner's value lies a layer above either one (the section
`parameters:` of <stem>.pcbx.yaml): `get` and `number` take the run's context for that, and where none is handed in
the declared value is the answer.
"""
from __future__ import annotations

from typing import Optional

from .. import params

GROUP = "Power regions"
LAYERS = "pcbx.power.layers (F2-1)"
PLANNER = "pcbx/power/planner.py"


class UnknownValue(KeyError):
    """pcbx.power asked for a value nobody declared."""

    def __str__(self) -> str:
        return str(self.args[0]) if self.args else ""


def _region_width(context, net=None, layer=None, amps=None):
    """The least width of copper of a rail that carries `amps` on a layer: IPC-2152 through pcbx's rules engine
    (pcbx.rules.width_for: the temperature rise, copper thickness and nearest plane of rules.json), never below the
    project's own least width for the net."""
    from .. import rules as rules_module
    rules = getattr(context, "rules", None) or {}
    entry = (rules.get("nets") or {}).get(net)
    if not entry:
        raise params.ParamError(f"region.width: the rules of this run have no net {net!r}")
    floor = float((entry.get("project") or {}).get("track_width_min", {}).get(layer) or 0.0)
    if not entry.get("amps"):
        width = float(entry["width_min_mm"][layer])
        return params.Value(width, "project", f"{net} has no current known: the project's own least width on {layer}",
                            trail=[{"what": "least width of the net's class", "value": width, "unit": "mm",
                                    "source": "rules.json width_min_mm (pcbx.rules.derive)"}],
                            floor={"value": floor, "what": "the project's least track width", "source": "the project's rules"})
    width = float(rules_module.width_for(rules, net, layer, amps))
    inputs = (entry.get("width_inputs") or {}).get(layer) or {}
    said = "the net's whole current" if amps is None else f"{float(amps):g} A"
    return params.Value(width, "calculated",
                        f"IPC-2152 for {said} on {layer}: {inputs.get('dt_k', '?')} K rise, {inputs.get('t_cu_um', '?')} um copper",
                        trail=[{"what": "IPC-2152 conductor width", "value": width, "unit": "mm",
                                "formula": "pcbx.rules.ipc2152.width_mm, rounded up to 0.01 mm",
                                "inputs": {"amps": {"value": amps if amps is not None else entry.get("amps"), "unit": "A",
                                                    "origin": "project"},
                                           "dt_k": {"value": inputs.get("dt_k"), "unit": "K"},
                                           "t_cu_um": {"value": inputs.get("t_cu_um"), "unit": "um"},
                                           "plane_dist_mm": {"value": inputs.get("plane_dist_mm"), "unit": "mm"}},
                                "source": "IPC-2152 (pcbx/rules/ipc2152.py)"}],
                        rule="the larger of the IPC-2152 width and the project's least width; never above the width of "
                             "the net's whole current",
                        floor={"value": floor, "what": "the project's least track width", "source": "the project's rules"})


def _neck_width(context, net=None, layer=None, amps=None):
    """The width a NECK of a rail's fill needs for the current THROUGH it (D-025): IPC-2152 ALONE for that current,
    with the net's own inputs of rules.json (temperature rise, copper thickness, the nearest plane), rounded up to
    0.01 mm - without the project's least width for the net's conductors, which is a rule for tracks (`region.width`
    is what a piece is drawn with and keeps that floor). No current known for the net: 0 - nothing can be asked.
    Never above what the net's whole current asks."""
    import math
    from ..rules import ipc2152
    rules = getattr(context, "rules", None) or {}
    entry = (rules.get("nets") or {}).get(net)
    if not entry:
        raise params.ParamError(f"region.neck_width: the rules of this run have no net {net!r}")
    if not entry.get("amps"):
        return params.Value(0.0, "project", f"{net} has no current known: no width can be asked of a neck (give the current "
                                             f"in currents.yaml)",
                            trail=[{"what": "current of the net", "value": None, "unit": "A", "source": "rules.json amps"}])
    whole = float(entry["amps"])
    through = whole if amps is None else max(0.0, min(float(amps), whole))
    inputs = (entry.get("width_inputs") or {}).get(layer) or {}
    if through <= 0.0 or not inputs:
        return params.Value(0.0, "calculated", f"no current through it on {layer}: no width is asked",
                            trail=[{"what": "current through the neck", "value": through, "unit": "A"}])
    found = ipc2152.width_mm(through, inputs["dt_k"], inputs["t_cu_um"], inputs["board_mm"], inputs["plane_area_in2"],
                             inputs["plane_dist_mm"], inputs["mode"])
    width = round(math.ceil(float(found["width_mm"]) / 0.01 - 1e-9) * 0.01, 4)
    return params.Value(width, "calculated",
                        f"IPC-2152 alone for {through:g} A on {layer}: {inputs.get('dt_k', '?')} K rise, {inputs.get('t_cu_um', '?')} um "
                        f"copper - what a neck is judged against (D-025)",
                        trail=[{"what": "IPC-2152 conductor width", "value": width, "unit": "mm",
                                "formula": "pcbx.rules.ipc2152.width_mm, rounded up to 0.01 mm",
                                "inputs": {"amps": {"value": through, "unit": "A", "origin": "project"},
                                           "dt_k": {"value": inputs.get("dt_k"), "unit": "K"},
                                           "t_cu_um": {"value": inputs.get("t_cu_um"), "unit": "um"},
                                           "plane_dist_mm": {"value": inputs.get("plane_dist_mm"), "unit": "mm"}},
                                "source": "IPC-2152 (pcbx/rules/ipc2152.py)"}],
                        rule="IPC-2152 for the current through the neck - the smaller of the two sums of sink currents on "
                             "its sides, never above the net's whole current")


def _zone_clearance(context, net=None):
    """The clearance a region keeps from copper of other nets: the net's own clearance of rules.json (the larger of the
    project's, the IPC-2221B spacing for its voltage and the fab's)."""
    rules = getattr(context, "rules", None) or {}
    entry = (rules.get("nets") or {}).get(net) or {}
    if entry.get("clearance_mm"):
        return params.Value(float(entry["clearance_mm"]), "calculated", str(entry.get("clearance_reason") or "the net's clearance of rules.json"),
                            trail=[{"what": "clearance of the net", "value": float(entry["clearance_mm"]), "unit": "mm",
                                    "source": "rules.json clearance_mm (pcbx.rules.derive)"}])
    return params.Value(0.2, "assumed", f"{net} is not in the rules of this run: KiCad's default clearance",
                        trail=[{"what": "KiCad's default clearance", "value": 0.2, "unit": "mm", "source": "KiCad 9 board setup"}])


def _zone_min_thickness(context, net=None, layer=None):
    """The least thickness of a region's fill: no wider than the thinnest piece the plan lays (the least width of the
    rail's copper), and no wider than v1's 0.2 mm."""
    rules = getattr(context, "rules", None) or {}
    entry = (rules.get("nets") or {}).get(net) or {}
    least = float((entry.get("stub_width_mm") or {}).get(layer) or 0.0)
    value = round(min(0.2, least), 4) if least > 0.0 else 0.2
    return params.Value(value, "calculated" if least > 0.0 else "assumed",
                        f"the smaller of 0.2 mm and the least width of {net} on {layer} ({least:g} mm): the fill keeps every "
                        f"piece the plan lays" if least > 0.0 else "0.2 mm, as v1's regions (pcbx.route.power.plan_region)",
                        trail=[{"what": "least width of the rail's copper", "value": least, "unit": "mm", "source": "rules.json stub_width_mm"},
                               {"what": "v1's least thickness of a region", "value": 0.2, "unit": "mm",
                                "source": "pcbx/route/power.py plan_region"}],
                        rule="the smaller of the two")


def _constant(key: str, unit: str, value, what: str, reason: str, source: str, origin: str = "assumed") -> None:
    params.declare(key, unit=unit, group=GROUP, what=what, value=value, origin=origin, reason=reason, source=source)


_constant("region.min_parts", "count", 12, "parts on a supply net from which it is given a region",
          "each part reaches the rail through one via instead of a tree of tracks through the signal field; on the designers' "
          "multilayer boards of the benchmark that have a region or plane layer every supply net with 12 or more parts is a "
          "plane or a region (probe of 2026-12-07; the agreement is reported by pcbx.power.layers)", LAYERS)
_constant("region.min_channels", "count", 3, "routing channels a supply net's track would take from which it is given a region",
          "power runs as planned pours, never as wide tracks straight through the signal field; a channel is one default track "
          "plus one clearance, the track's width the IPC-2152 width of the net's current on an outer layer",
          "sources/FC/H743_FC/ROUTING_LESSONS.md section 7 no. 2")
_constant("region.min_parts_shared", "count", 3, "parts that have to share a wide supply net for it to be given a region",
          "a net of two parts is one connection between them (a regulator and its capacitor, a driver and its load): a wide "
          "track or a pour on their own layer carries it, a region would only add two vias", LAYERS)
_constant("region.area_share_min", "ratio", 0.01, "share of the board outline from which a designer's zone counts as a copper area of its net",
          "the measure v1's layer plan uses for `supply_zones`", "pcbx/layerplan.py (measure)")
_constant("region.layer_share_min", "ratio", 0.2, "share of the board that supply nets have to fill on an inner layer - and more than ground does - for the "
          "layer to count as the designer's layer of supply regions",
          "read from KiCad's fill of the designers' boards of the benchmark (2026-12-07, the CHECKER's measurement for B-201): "
          "the layers a designer gave to supply copper hold 36 % (h743_fc In3.Cu) to 92 % of the board in supply fill, a "
          "ground layer with supply islands at most 35 % against 47 % ground (libresolar_bms_c1 In1.Cu), a signal layer "
          "under 6 %", "work/CHECKER/verify/b201_measure_work/<board>_zones.json")
_constant("region.neck_mm", "mm", 0.5, "how far beyond half its own width from its terminal's centre a branch of a region may be as narrow as "
          "the terminal's copper",
          "foreign copper stands close to many vias (under an IC every second via is another net's), so the last piece to a "
          "terminal cannot always have the full width; the CHECKER's measure carries_its_current counts an end as held when "
          "copper of the full width comes within half that width + 0.6 mm of it (a via's pad and its thermal spokes lie "
          "between): 0.5 mm stays inside that by two cells. (v1's rule for a pad, N-016 (5), grants 2.0 mm.)",
          "work/CHECKER/feat/bench/features/measures.py neck_width (K-004); ACCEPTANCE_NOTES N-016 (5)")
_constant("region.rips", "count", 64, "how often the plan of one layer may take branches of other rails up",
          "rails that want the same room take turns; the bound makes the search end and the plan repeatable (the adopted "
          "autorouter run of the H743 took at most 6 nets up for one connection, a region layer has about a hundred terminals)",
          "knowledge/recovery.yaml limits.rip_up_depth_max; " + PLANNER)
_constant("region.rips_per_terminal", "count", 2, "how often one terminal may ask for branches of other rails to be taken up",
          "a place two rails fight over is settled by the price of the place (`history`), not by asking again and again",
          "knowledge/recovery.yaml limits.rip_ups_per_net_max (3 for a net); " + PLANNER)
_constant("region.rip_cost", "", 6.0, "what a cell of another rail's corridor costs the search, in cells",
          "a way round another rail is taken while it is less than six times as long as the way through it", PLANNER)
_constant("region.neck_cost", "", 2.0, "what a cell of a neck costs the search, in cells",
          "a neck is as short as it can be: full width is taken wherever it fits", PLANNER)
_constant("region.margin_cells", "count", 1, "cells added to the clearance between two rails of a layer",
          "the corridors of two rails are measured between cell centres: one cell covers the rounding", PLANNER)
_constant("region.spine", "ratio", 1.0, "how much dearer a cell is that has no room for the rail's whole current",
          "a branch laid today may be a trunk tomorrow: among the ways that fit, the middle of a wide corridor is taken "
          "before the squeeze past a via", "knowledge/research/power_regions.md section 3 (the spine)")
_constant("region.fill_margin_mm", "mm", 0.05, "how much wider than the zone's least thickness the thinnest piece of a region is drawn",
          "KiCad's fill drops what is not wider than the zone's minimum thickness (it shrinks by half of it less 0.001 mm and "
          "grows again) and the outline is simplified to 0.01 mm: a piece drawn exactly as wide as the minimum has nothing "
          "to spare for either. (The two islands of /Power/5V_AUX on the owner's H743 of 2026-12-07 were NOT this: that fill "
          "was made without the project's rules, with KiCad's default clearance of 0.2 mm - regions.judge now copies them.)",
          "KiCad 9 zone_filler.cpp (the minimum width of a fill); pcbx/power/regions.py _ring")
_constant("region.grow_min_mm", "mm", 0.5, "how far a region's margin grows at least from its lean outline into the room no rail needs",
          "B-213 (V2-REGION-MARGIN): a branch laid as thin as the fill keeps it (0.25 mm) becomes at least as wide as two vias "
          "stand apart; a rail whose whole current asks for more grows by half of that and region.grow_margin_mm "
          "(pcbx.power.grow)",
          "knowledge/research/power_regions.md section 3; the owner's H743: his regions take the room between the vias")
_constant("region.grow_margin_mm", "mm", 0.1, "what a region's margin grows beyond half the width its rail's whole current asks for",
          "two cells of the raster: the squares of the grown cells are simplified to a smooth outline and KiCad's fill "
          "takes its clearance from it - the full width is still there afterwards",
          "pcbx/power/grow.py polygon_of; pcbx/power/regions.py _margins")
_constant("region.reach_max_mm", "mm", 4.0, "the largest distance to foreign copper the fields of a region layer are asked for",
          "a corridor is laid no wider than twice this less the clearance; wider copper is a plane, not a corridor",
          "pcbx/route/core.py Router (reach of the fields)")
params.declare("region.width", unit="mm", scope=("net", "layer", "amps"), group=GROUP,
               what="least width of a piece of a region that carries `amps`", calc=_region_width)
params.declare("region.neck_width", unit="mm", scope=("net", "layer", "amps"), group=GROUP,
               what="least width of a neck of a region's fill for the current `amps` through it", calc=_neck_width)
params.declare("zone.clearance", unit="mm", scope=("net",), group=GROUP,
               what="clearance a region keeps from copper of other nets", calc=_zone_clearance)
params.declare("zone.min_thickness", unit="mm", scope=("net", "layer"), group=GROUP,
               what="least thickness of a region's fill", calc=_zone_min_thickness)

DECLARED = ("region.min_parts", "region.min_channels", "region.min_parts_shared", "region.area_share_min",
            "region.layer_share_min", "region.neck_mm",
            "region.rips", "region.rips_per_terminal", "region.rip_cost", "region.neck_cost", "region.margin_cells",
            "region.spine", "region.fill_margin_mm", "region.grow_min_mm", "region.grow_margin_mm",
            "region.reach_max_mm")                                               # the constants; the calculated ones need their scope
_plain = params.Context()


def record(key: str, context: Optional[params.Context] = None, **scope) -> params.Record:
    """The registry's record of a value of pcbx.power (the run's context carries the owner's values and the rules)."""
    try:
        return params.resolve(key, context if context is not None else _plain, **scope)
    except params.Undeclared:
        raise UnknownValue(f"pcbx.power asks for {key!r}, which is not declared in pcbx/power/values.py") from None


def get(key: str, context: Optional[params.Context] = None, **scope) -> dict:
    """{"key", "value", "unit", "origin", "reason"} of a value."""
    found = record(key, context, **scope)
    return {"key": key, "value": found.value, "unit": found.unit, "origin": found.origin, "reason": found.reason}


def number(key: str, context: Optional[params.Context] = None, **scope):
    return record(key, context, **scope).value


def scopes(context) -> dict:
    """For `pcbx params` (C-601): the scopes of the values of pcbx.power whose scope words are not net / layer alone -
    `region.width` for every net with a current, on every copper layer, at the net's whole current."""
    rules = getattr(context, "rules", None) or {}
    listed = []
    for net in sorted(rules.get("nets") or {}):
        entry = rules["nets"][net] or {}
        if not entry.get("amps"):
            continue
        for layer in sorted(entry.get("width_min_mm") or {}):
            listed.append({"net": net, "layer": layer, "amps": float(entry["amps"])})
    return {"region.width": listed}
