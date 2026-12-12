"""
pcbx.rules - the rules engine: currents, IPC-2152 widths and via counts, impedance, spacing, and the net classes
and custom rules written to a COPY of the project (swarm/INTERFACES.md 3, 5.3).

    derive(project, classes, currents, profile="jlcpcb", plan=None) -> dict    the content of rules.json
    emit(project_copy, rules) -> {"pro": Path, "dru": Path, ...}               net classes + custom rules on a COPY
    in_force(project_copy, rules) -> [problems]                                 the copy read back: nothing loosened
    width_for(rules, net, layer, amps=None) -> mm                               least width for a current on a net
    pad_amps(rules, net, "C12.1") -> A                                          what a pad can source or sink
    report_md(rules, currents, layer_plan, drc=None) -> str                     rules_report.md
    command(run)                                                                the stage behind `python -m pcbx rules`

    pcbx.rules.ipc2152 / impedance / spacing    the formulas (BUILDER-B)       pcbx.rules.currents    currents.yaml
    pcbx.rules.planes     which layers count as a plane beside a conductor     pcbx.rules.emit        the writer

What a net gets (rules.json -> nets):
    width_min_mm  per copper layer, the least width of the TRUNK - the copper that carries the net's current: the
                  larger of the project's own minimum for the net (the rules KiCad's DRC enforces: custom rules,
                  board minimum - HR-TOOL-02), the manufacturing profile and, for a net with a current, the
                  IPC-2152 width for that current at the temperature rise of currents.yaml, with the copper
                  thickness of the layer and the nearest ground plane of the stack (ACCEPTANCE_NOTES N-010);
                  rounded up to 0.01 mm (HR-PWR-01).
    width_mm      per copper layer, the trunk width pcbx lays: the larger of width_min_mm and the width the project
                  prefers for the net (net class, `opt` of a custom rule). It is the track width of the net class.
    pad_amps      the pads that can source or sink less than the net's current (currents.yaml `pads`, N-011).
    stub_width_mm per copper layer, the least width ANY conductor of the net may have: a bridge of the net's
                  copper carries the smaller of the two sums of pad currents on its sides, so the piece that serves
                  the pad with the smallest current may be this narrow. `width_for(rules, net, layer, amps)` gives
                  the least width for any other bridge current.
    neck          {pad: {"width_mm", "length_mm"}} for the pads that are narrower than the width their own current
                  needs: the piece that serves such a pad alone may be as narrow as the pad (never below the
                  project's minimum) over at most 2.0 mm from it (N-016 (5)).
    width_inputs  per layer every input and the formula result, so each number can be recomputed with
                  bench/reference_calc.py.
    via           the project's via for the net, never below the manufacturing profile (HR-MFG-01); `count` =
                  vias a layer change of the trunk needs for the current (IPC-2152 on the barrel).
    clearance_mm  the larger of the project's clearance, the IPC-2221B spacing for the net's voltage and the
                  profile's minimum.
    layers_allowed, via_budget    from the layer plan and the class table of preferences.yaml.

pcbx adds classes and rules; it never loosens a rule the project already has: a derived value below the
project's own is replaced by the project's, and `in_force` reads the copy back to prove it.
"""
from __future__ import annotations

import math
from pathlib import Path
from typing import Dict, List, Optional

from .. import __version__, classify as classify_module, designrules, knowledge, layerplan as layerplan_module
from ..run import now_iso, write_json
from . import currents as currents_module
from . import impedance, ipc2152, spacing, vias
from . import planes as planes_module

SCHEMA = 1
MM2_PER_IN2 = 645.16
EPS = 1e-9
NECK_LENGTH_MM = 2.0          # ACCEPTANCE_NOTES N-016 (5): a piece that serves one pad may be as narrow as the pad for this long
KICAD_ERROR_LIMIT = 199       # KiCad's DRC stops reporting one kind of violation after this many (drc_engine.h ERROR_LIMIT)
MAX_PAIR_GAP_H = 4.0          # ASSUMED: beyond a gap of 4 h the two tracks of a pair no longer couple; not offered as a pair geometry
UNWRITABLE = "*?'\""          # a net name with one of these cannot be quoted in a rule condition or a class pattern
PAIR_KIND = {"usb": "USB", "can": "CAN", "ethernet": "Ethernet", "rs485": "RS-485"}
PAIR_CLEARANCE_SWITCH = "V2-PAIR-CLEARANCE-IN-FORCE"   # C-618: a pair is solved with the clearance in force for its nets


class RulesError(ValueError):
    pass


def _ceil(value: float, step: float = 0.01) -> float:
    return round(math.ceil(value / step - 1e-9) * step, 4)


def _profile(name: str) -> dict:
    profiles = knowledge.load().pref["manufacturing"]["profiles"]
    if name not in profiles:
        raise RulesError(f"unknown manufacturing profile '{name}' (knowledge/preferences.yaml has: {', '.join(profiles)})")
    return profiles[name]["design_min"]


def _class_name(net_class: str, amps: Optional[float]) -> str:
    """Name of the KiCad net class pcbx writes for a group of nets: pcbx_power_3A0, pcbx_power_25mA, pcbx_gnd_24A7."""
    if amps:
        text = f"{amps * 1000:.0f}mA" if amps < 0.1 else (f"{amps:.1f}".replace(".", "A") if amps < 100 else f"{amps:.0f}A")
        prefix = {"power_rail": "power", "high_current": "current", "switch_node": "switch", "gnd": "gnd"}.get(net_class, net_class)
        return f"pcbx_{prefix}_{text}"
    return f"pcbx_{net_class}"


def _printed(width_mm: float) -> float:
    """An IPC-2152 width as rules.json and the report print it: four decimals - four SIGNIFICANT digits below
    0.001 mm (a current of 25 mA and less: 0.00038 mm printed as 0.0004 mm is 5.7 % off the calculation, and
    ACCEPTANCE 8 'Rules' 2 asks for 5 %; K-101, 2026-12-02). No laid width depends on the printed value."""
    if 0.0 < width_mm < 0.001:
        return float(f"{width_mm:.4g}")
    return round(width_mm, 4)


def _owner(project, classes: dict, currents: dict, profile: str, plan: Optional[dict]):
    """pcbx v2 (task C-601, switch V2-PARAMS): the owner's values for one call of `derive` - `parameters:` of the
    user file, and the four minima of its `manufacturing:` that derive reads - as pcbx.params.values.Honoured; None
    where the owner says nothing of that or the switch is off: then every line of `derive` is v1.0.0's."""
    from ..params import values
    return values.for_derive(project, classes, currents, profile, plan)


def derive(project, classes: dict, currents: dict, profile: str = "jlcpcb", plan: Optional[dict] = None) -> dict:
    """Width per layer, via, clearance, allowed layers for every net with two or more pads; the pairs; the KiCad
    net classes and custom rules that carry them; findings on the board as it is. -> rules.json content.
    `plan`: the layer plan when the caller already has it (else pcbx.layerplan.plan(project, classes)).
    pcbx v2 (task C-601): with the switch V2-PARAMS the owner's values stand for what is calculated here, each
    marked in its net's entry (`owner`) and listed under `owner_values` (pcbx.params.values)."""
    board = project.board()
    rules = project.rules()
    kb = knowledge.load()
    minimum = _profile(profile)
    if plan is None:
        plan = layerplan_module.plan(project, classes)
    owner = _owner(project, classes, currents, profile, plan)
    if owner is not None:
        minimum = owner.minima(minimum)
    layers = list(board.copper_layers)
    dt = float(currents.get("default_dt_k") or currents_module.default_dt_k())
    board_mm = float(board.thickness or 1.6)
    outline = board.outline
    area_in2 = round(outline.area / MM2_PER_IN2, 3) if outline is not None and not outline.is_empty else None
    thermal = planes_module.thermal(project, classes, plan)
    planes = thermal["layers"]
    plane_area = {name: planes_module.plane_area_in2(board, name) for name in planes}
    budget = {name: entry.get("via_budget") for name, entry in kb.pref["net_classes"].items()}
    findings: List[str] = []
    nets: Dict[str, dict] = {}

    def nearest_plane(layer: str):
        """(plane layer, distance in the stack) of the nearest plane other than the layer itself, or (None, None)."""
        found = [(board.stackup.distance(layer, other), other) for other in planes if other != layer]
        found = [(value, other) for value, other in found if value and value > 0]
        if not found:
            return None, None
        value, other = min(found)
        return other, round(value, 4)

    def ipc(amps: float, layer: str) -> dict:
        other, distance = nearest_plane(layer)
        t_cu_um = round(board.stackup.copper_thickness(layer) * 1000.0, 2)
        area = plane_area[other] if other else None
        result = ipc2152.width_mm(amps, dt, t_cu_um, board_mm, area, distance, "revised")
        return {"current_a": amps, "dt_k": dt, "t_cu_um": t_cu_um, "board_mm": board_mm, "plane_layer": other,
                "plane_dist_mm": distance, "plane_area_in2": area, "mode": "revised", "dt_eff_k": round(result["dt_eff_k"], 3),
                "area_mil2": round(result["area_mil2"], 2), "ipc_width_mm": _printed(result["width_mm"]),
                "extrapolated": bool(result["extrapolated"]), "exact_mm": result["width_mm"]}

    pads_of = board.net_pads()
    for net, record in classes["nets"].items():
        if record["pads"] < 2:
            continue
        net_class = record["class"]
        own = rules.for_net(net)
        entry = (currents.get("nets") or {}).get(net)
        amps = float(entry["amps"]) if entry else None
        pad_amps = {pad: float(value) for pad, value in ((entry or {}).get("pads") or {}).items()}
        floors: Dict[str, float] = {}
        smallest = min(pad_amps.values(), default=amps) if amps else None       # the least current a pad of the net carries
        widths, least, stub, project_least, inputs = {}, {}, {}, {}, {}
        for layer in layers:
            layer_rule = rules.for_net(net, layer)
            floor = max(float(layer_rule.track_width_min or 0.0), float(minimum["track_mm"]))
            preferred = max(float(layer_rule.track_width or 0.0), floor)
            required, narrowest = floor, floor
            if amps:
                item = ipc(amps, layer)
                required = max(floor, _ceil(item.pop("exact_mm")))
                narrowest = max(floor, _ceil(ipc(smallest, layer)["exact_mm"])) if smallest and smallest > 0 else floor
                inputs[layer] = {**item, "project_width_mm": round(preferred, 4), "project_min_mm": round(floor, 4)}
                ceiling = layer_rule.track_width_max
                if ceiling is not None and required > float(ceiling) + 1e-9:
                    findings.append(f"{net}: {amps:g} A needs {required:g} mm on {layer} but a rule of the project allows at most "
                                    f"{float(ceiling):g} mm there: the net cannot be laid on that layer without breaking one of the two")
            widths[layer] = round(max(preferred, required), 4)
            least[layer] = round(required, 4)
            stub[layer] = round(min(narrowest, required), 4)
            project_least[layer] = round(float(layer_rule.track_width_min or 0.0), 4)
            floors[layer] = floor
        neck: Dict[str, dict] = {}
        if amps:                                           # N-016 (5): a pad narrower than the width its own current needs
            for pad in pads_of.get(net, []):
                on = [layer for layer in pad.copper_layers if layer in floors]
                if not on:
                    continue
                own_amps = pad_amps.get(pad.name, amps)
                need = max(least[layer] if own_amps >= amps - 1e-12 else
                           (floors[layer] if own_amps <= 0 else min(least[layer], max(floors[layer], _ceil(ipc(own_amps, layer)["exact_mm"]))))
                           for layer in on)
                small = min(float(pad.w), float(pad.h))
                if small < need - EPS:
                    neck[pad.name] = {"width_mm": round(max(small, min(floors[layer] for layer in on)), 4), "length_mm": NECK_LENGTH_MM}
        via_diameter = max(float(own.via_diameter or 0.0), float(own.via_diameter_min or 0.0), float(minimum["via_diameter_mm"]))
        via_drill = max(float(own.via_drill or 0.0), float(own.via_drill_min or 0.0), float(minimum["via_drill_mm"]))
        smallest = (max(float(own.via_diameter_min or 0.0), float(rules.board.get("min_via_diameter") or 0.0), float(minimum["via_diameter_mm"])),
                    max(float(own.via_drill_min or 0.0), float(rules.board.get("min_via_drill") or 0.0), float(minimum["via_drill_mm"])))
        ring = float(rules.board.get("min_via_annular_width") or 0.0)
        via_diameter = max(via_diameter, _ceil(via_drill + 2.0 * ring))        # the project's own class may ask for less than its minimum
        smallest = (max(smallest[0], _ceil(smallest[1] + 2.0 * ring)), smallest[1])
        via = {"diameter": round(via_diameter, 4), "drill": round(via_drill, 4), "count": 1, "amps_per_via": None,
               "smallest": {"diameter": round(smallest[0], 4), "drill": round(smallest[1], 4)}}
        if amps:
            via["count"] = ipc2152.via_count(amps, via_drill, ipc2152.DEFAULT_PLATING_UM, dt)
            via["amps_per_via"] = round(ipc2152.via_current_a(via_drill, ipc2152.DEFAULT_PLATING_UM, dt), 3)
            via["count_smallest"] = ipc2152.via_count(amps, smallest[1], ipc2152.DEFAULT_PLATING_UM, dt)
            # C-804 (v1's B-326): the ONE via that carries the net's whole current, one drill step above the class via
            # (pcbx.rules.vias) - None unless such a via exists for the net and V2-L728 is on; the searches lay it
            single = vias.single_for(amps, via, widths, dt, ipc2152.DEFAULT_PLATING_UM, ring)
            if single:
                via["single"] = single
        project_clearance = float(own.clearance or 0.0)
        clearance, reason = max(project_clearance, float(minimum["clearance_mm"])), ""
        volts = record.get("voltage_v")
        if volts:
            need = max(spacing.spacing_mm(abs(volts), "outer_masked"), spacing.spacing_mm(abs(volts), "inner"))
            clearance = max(clearance, need)
            reason = (f"{abs(volts):g} V, IPC-2221B B4 / B1: {need:g} mm; project {project_clearance:g} mm; "
                      f"profile minimum {float(minimum['clearance_mm']):g} mm -> {clearance:g} mm")
        else:
            reason = (f"project {project_clearance:g} mm; profile minimum {float(minimum['clearance_mm']):g} mm "
                      f"-> {clearance:g} mm (no voltage known for the net)")
        nets[net] = {"class": net_class, "amps": amps, "width_mm": widths, "width_min_mm": least, "stub_width_mm": stub,
                     "pad_amps": pad_amps, "neck": neck, "width_inputs": inputs, "via": via,
                     "clearance_mm": round(clearance, 4), "clearance_reason": reason,
                     "project": {"netclass": own.netclass, "netclasses": list(rules.net_classes(net)), "track_width": own.track_width,
                                 "track_width_min": project_least, "clearance": own.clearance},
                     "layers_allowed": layerplan_module.layers_for(plan, net_class), "via_budget": budget.get(net_class)}
        if inputs and any(item["extrapolated"] for item in inputs.values()):
            findings.append(f"{net}: {amps:g} A is outside the range of the IPC-2152 fit (30 A, 2 .. 100 K): the width "
                            f"{max(least.values()):g} mm is extrapolated and ASSUMED")
    for skipped in currents.get("not_estimated", []):
        findings.append(f"{skipped['net']} ({skipped['class']}): no current, so no width from IPC-2152 - {skipped['reason']}")
    owner_values = owner.nets(nets, dt) if owner is not None else None      # v2 (C-601): BEFORE KiCad's rules are made of the nets

    pairs = _pairs(board, rules, classes, plan, nets, minimum, findings)
    netclasses, custom = _kicad_rules(nets, pairs, rules, layers, findings, float(minimum["track_mm"]))
    findings.extend(_narrow_tracks(board, nets))
    derived = {"schema": SCHEMA, "board": project.name, "profile": profile, "dt_k": dt, "generated": now_iso(),
               "pcbx_version": __version__, "board_mm": board_mm, "board_area_in2": area_in2, "planes": planes,
               "plane_area_in2": plane_area, "plane_evidence": thermal["evidence"], "notes": thermal["notes"],
               "nets": nets, "pairs": pairs, "netclasses": netclasses, "custom_rules": custom, "findings": findings}
    if owner_values is not None:
        derived["owner_values"] = owner_values
    return derived


def _pairs(board, rules, classes: dict, plan: dict, nets: dict, minimum: dict, findings: List[str]) -> List[dict]:
    """Width and gap of every differential pair from the stack-up (IPC-2141A): on an outer layer with a reference
    plane as a microstrip, on an inner layer between two planes as a stripline. A pair geometry the project
    itself gives is kept and its impedance is shown. With the switch V2-PAIR-CLEARANCE-IN-FORCE (C-618) the gap of a
    solved pair is at least the clearance in force for its two nets, and `basis` says so."""
    out = []
    by_name = {entry["name"]: entry for entry in plan["layers"]}
    layers = list(board.copper_layers)
    tolerance = float(knowledge.load().pref["impedance"]["tolerance"])
    w_min, s_min = float(minimum["track_mm"]), float(minimum["clearance_mm"])
    for pair in classes.get("pairs", []):
        p_net, n_net = pair["p"], pair["n"]
        if p_net not in nets or n_net not in nets:
            continue
        allowed = nets[p_net]["layers_allowed"]
        outer = [layer for layer in allowed if layer in (layers[0], layers[-1])]
        layer = (outer or allowed or [layers[0]])[0]
        reference = by_name[layer]["reference"]
        target = float(pair["z_diff_ohm"])
        kind = PAIR_KIND.get(pair["kind"], pair["kind"])
        entry = {"p": p_net, "n": n_net, "kind": pair["kind"], "layer": layer, "reference": reference,
                 "target_ohm": target, "width_mm": None, "gap_mm": None, "z_diff_ohm": None, "formula": None,
                 "h_mm": None, "er": None, "basis": "", "solved": False}
        given = _project_pair(rules, p_net)
        if reference is None or not board.stackup.defined_in_file:
            entry["width_mm"] = given[0] if given else nets[p_net]["width_mm"][layer]
            entry["gap_mm"] = given[1] if given else max(nets[p_net]["clearance_mm"], s_min)
            entry["basis"] = ("no reference layer next to " + layer if reference is None else "the board file has no stack-up") \
                + ": impedance cannot be computed; " + ("the project's pair geometry is kept" if given else "class width and clearance are used")
            findings.append(f"pair {p_net} / {n_net} ({kind}, {target:g} ohm): {entry['basis']}")
            out.append(entry)
            continue
        t = float(board.stackup.copper_thickness(layer))
        index = layers.index(layer)
        neighbours = [name for name in (layers[index - 1] if index > 0 else None, layers[index + 1] if index + 1 < len(layers) else None)
                      if name and by_name[name]["role"] in ("gnd_plane", "power_regions")]
        if 0 < index < len(layers) - 1 and len(neighbours) == 2:
            h = float(board.stackup.distance(neighbours[0], neighbours[1]))          # b: plane to plane
            er = float(board.stackup.epsilon_r(layer, reference))
            shape, zdiff = "stripline", lambda w, s: impedance.stripline_zdiff(w, s, h, t, er)
        else:
            h = float(board.stackup.distance(layer, reference))
            er = float(board.stackup.epsilon_r(layer, reference))
            shape, zdiff = "microstrip", lambda w, s: impedance.microstrip_zdiff(w, s, h, t, er)
        entry.update({"h_mm": round(h, 4), "er": round(er, 3), "t_mm": round(t, 4), "formula": impedance.FORMULAS[f"{shape}_zdiff"]})
        # C-618 (switch V2-PAIR-CLEARANCE-IN-FORCE): the gap of a solved pair is never below the clearance the router
        # keeps between its two halves (_clearance_in_force). v1 solved with the profile's least clearance alone: where
        # the project asks for more, the solved gap was a figure no router lays, and the class written for the pair
        # carried a diff_pair_gap below its clearance (tinytapeout_rp2040 with its whole stack-up: 0.11 mm solved,
        # 0.2 mm in force). The switch is asked only where the two differ
        s_pair, held = s_min, ""
        in_force = _clearance_in_force(rules, nets, p_net, n_net)
        if in_force > s_min + EPS:
            from .. import improve
            if improve.on(PAIR_CLEARANCE_SWITCH):
                s_pair = in_force
                held = (f" - {s_pair:g} mm is the clearance in force for the pair's two nets (the profile's least is "
                        f"{s_min:g} mm)")
        solved = impedance.solve_pair(target, h, t, er, kind=shape, w_min=w_min, s_min=s_pair)
        found = {"width_mm": solved["width_mm"], "gap_mm": solved["gap_mm"], "ohm": solved["ohm"],
                 "basis": f"solved for {target:g} ohm; gap: {solved['gap_basis']}{held}", "valid": bool(solved["valid"]),
                 "why_not": "; ".join(solved.get("notes", []))}
        if not found["valid"]:
            wider = impedance.solve_pair(target, h, t, er, kind=shape, w=w_min, w_min=w_min, s_min=s_pair)
            if wider["valid"] and wider["gap_mm"] <= MAX_PAIR_GAP_H * h:
                found = {"width_mm": wider["width_mm"], "gap_mm": wider["gap_mm"], "ohm": wider["ohm"], "valid": True, "why_not": "",
                         "basis": f"solved for {target:g} ohm at the least width {w_min:g} mm: the gap is widened until the pair "
                                  f"reaches the target (at s = 0.8 h it would need a narrower track than can be made){held}"}
        if given:
            width, gap = given
            entry.update({"width_mm": width, "gap_mm": gap, "z_diff_ohm": round(zdiff(width, gap), 2),
                          "basis": "pair geometry of the project (net class or custom rule): kept"})
            if abs(entry["z_diff_ohm"] - target) / target > tolerance:
                entry["alternative"] = {"width_mm": found["width_mm"], "gap_mm": found["gap_mm"], "z_diff_ohm": round(found["ohm"], 2)}
                findings.append(f"pair {p_net} / {n_net} ({kind}): the project's {width:g} / {gap:g} mm gives {entry['z_diff_ohm']:g} ohm on {layer} "
                                f"over {reference} (h {h:g} mm, er {er:g}), outside {target:g} ohm +- {tolerance * 100:g} %; kept because the project "
                                f"asks for it - {found['width_mm']:g} / {found['gap_mm']:g} mm would give {found['ohm']:.1f} ohm")
        else:
            entry.update({"width_mm": found["width_mm"], "gap_mm": found["gap_mm"], "z_diff_ohm": round(found["ohm"], 2),
                          "basis": found["basis"], "solved": True})
            if not found["valid"] or abs(entry["z_diff_ohm"] - target) / target > tolerance:
                findings.append(f"pair {p_net} / {n_net} ({kind}): {target:g} ohm is not reached on {layer} (h {h:g} mm, er {er:g}): "
                                f"{found['why_not'] or 'outside the tolerance'} - {found['ohm']:.1f} ohm with "
                                f"{found['width_mm']:g} / {found['gap_mm']:g} mm")
        out.append(entry)
    return out


def _clearance_in_force(rules, nets: dict, p_net: str, n_net: str) -> float:
    """C-618 - the clearance the router keeps between the two halves of a pair: the larger of what rules.json holds for
    each of the two nets (the project's class, the profile's least, the spacing of its voltage) and of the project's
    own rule between the two (pcbx.route.core.Router.parameters takes the largest of the same)."""
    return max(float(nets[p_net]["clearance_mm"]), float(nets[n_net]["clearance_mm"]), float(rules.clearance(p_net, n_net)))


def _project_pair(rules, net: str) -> Optional[tuple]:
    """(width, gap) the project itself gives for the pair of `net`: a custom rule with diff_pair_gap whose
    condition matches the net, or a net class other than Default. None when the project says nothing."""
    own = rules.for_net(net)
    width, gap = None, None
    context = {"A": {"NetName": net, "NetClass": own.netclass, "Type": "Track"}, "B": {"NetName": net, "NetClass": own.netclass, "Type": "Track"}}
    for rule in reversed(list(rules.custom)):
        try:
            matches = (not rule.condition) or designrules.evaluate(designrules.parse_condition(rule.condition), context) is True
        except Exception:
            matches = False
        if not matches or not rule.condition:
            continue
        for constraint in rule.constraints:
            value = constraint.get("opt", constraint.get("min"))
            if not isinstance(value, (int, float)):
                continue
            if constraint["type"] == "diff_pair_gap" and gap is None:
                gap = float(value)
            elif constraint["type"] == "track_width" and width is None:
                width = float(value)
    if gap is not None:
        return (width if width is not None else float(own.track_width), gap)
    if own.netclass and own.netclass != "Default" and own.diff_pair_width and own.diff_pair_gap:
        return float(own.diff_pair_width), float(own.diff_pair_gap)
    return None


def _mm(value: float) -> str:
    return f"{round(float(value), 4):g}mm"


def _layer_groups(layers: List[str], values: Dict[str, tuple]) -> List[tuple]:
    """[(layer clause or None, value)] with as few rules as KiCad's `(layer ...)` allows: one for all layers, or
    `outer` and `inner`, or one per layer."""
    if len(set(values[layer] for layer in layers)) == 1:
        return [(None, values[layers[0]])]
    outer, inner = [layers[0], layers[-1]], layers[1:-1]
    if inner and len(set(values[layer] for layer in outer)) == 1 and len(set(values[layer] for layer in inner)) == 1:
        return [("outer", values[outer[0]]), ("inner", values[inner[0]])]
    return [(layer, values[layer]) for layer in layers]


def _kicad_rules(nets: dict, pairs: List[dict], rules, layers: List[str], findings: List[str], profile_track_mm: float = 0.0):
    """The KiCad net classes and custom rules that carry the derived values - only where they ask for more than the
    project already does.

    Custom rules enforce (DRC): `pcbx width <net>` and `pcbx clearance <net>`. The `min` of a width rule is the
    least width ANY conductor of the net may have - the stub to the pad with the smallest current (N-011); KiCad's DRC
    must not fail a board for a correct stub. Its `opt` is the trunk width pcbx lays. The trunk itself is judged by
    the checker, which knows which copper is a bridge. No width rule is written where the stub may be as narrow as the
    project already allows (a rule with `opt` alone would switch the project's own minimum off for that net).
    A net class `pcbx_...` is added for the nets the project left in `Default`: it gives KiCad's own router the
    trunk width, the via and the pair geometry. A net that already has a class of the project keeps it (two classes
    on one net would change what the project's `A.NetClass == ...` conditions select).
    pcbx v2 (task C-601): a net with a value of the owner's (`owner` in its entry: only with the switch V2-PARAMS and
    an entry under `parameters:`) gets a class of its own, `..._owner_<n>`, also where nothing else asks for one: the
    owner's width and via are that net's alone."""
    classes: Dict[str, dict] = {}
    custom: List[dict] = []
    clearance_rules: List[tuple] = []
    owned_nets = 0                                        # v2 (C-601): nets with a value of the owner's, counted in the order below
    names_default = any("'Default'" in (rule.condition or "") for rule in rules.custom)
    project_classes = {name: float(entry.get("clearance") or 0.0) for name, entry in rules.classes.items()}
    unwritable: List[str] = []
    if names_default:
        findings.append("a custom rule of the project selects the net class 'Default': pcbx adds no net class (it would take nets "
                        "out of that rule); the derived values are written as custom rules only")
    for net in sorted(nets, key=classify_module._natural):
        entry = nets[net]
        project = entry["project"]
        # KiCad's DRC may ask only for the least width ANY conductor of the net may have: the stub width (N-011); a
        # rule is written where the CURRENT asks for more than the project and the manufacturing profile already do
        raised = [layer for layer in layers
                  if entry["stub_width_mm"][layer] > max(project["track_width_min"][layer], profile_track_mm) + EPS]
        asks_width = bool(entry["amps"]) and bool(raised)
        wider_trunk = bool(entry["amps"]) and any(entry["width_mm"][layer] > float(project["track_width"] or 0.0) + EPS for layer in layers)
        asks_clearance = entry["clearance_mm"] > float(project["clearance"] or 0.0) + EPS
        owned = bool(entry.get("owner"))                  # pcbx v2 (C-601): the owner set a value of this net (`parameters:`)
        if not (asks_width or wider_trunk or asks_clearance or owned):
            continue
        if any(character in net for character in UNWRITABLE):
            unwritable.append(net)
            continue
        if project["netclasses"] == ["Default"] and not names_default:
            name = _class_name(entry["class"], entry["amps"] if (asks_width or wider_trunk) else None)
            if asks_clearance:
                name += "_c" + f"{entry['clearance_mm']:.2f}".replace(".", "mm")
            if owned:                                     # v2 (C-601): a class of its own - its width and via are this net's,
                owned_nets += 1                           # not those of the nets that share its current and its kind
                name += f"_owner_{owned_nets}"
            outer_width = max(entry["width_mm"][layers[0]], entry["width_mm"][layers[-1]])
            group = classes.setdefault(name, {"name": name, "track_width": outer_width, "clearance": entry["clearance_mm"],
                                              "via_diameter": entry["via"]["diameter"], "via_drill": entry["via"]["drill"], "nets": []})
            group["track_width"] = max(group["track_width"], outer_width)
            group["clearance"] = max(group["clearance"], entry["clearance_mm"])
            group["nets"].append(net)
        if asks_width:
            values = {layer: (entry["stub_width_mm"][layer], entry["width_mm"][layer]) for layer in layers}
            for clause, (least, laid) in _layer_groups(layers, values):
                members = layers if clause is None else ([layers[0], layers[-1]] if clause == "outer" else
                                                         layers[1:-1] if clause == "inner" else [clause])
                if not any(layer in raised for layer in members):
                    continue                      # the project already asks for this much on these layers
                rule = {"name": f"pcbx width {net}" + (f" {clause}" if clause else ""), "condition": f"A.NetName == '{net}'",
                        "constraints": [["track_width", {"min": _mm(least), "opt": _mm(laid)}]]}
                if clause:
                    rule["layer"] = clause
                custom.append(rule)
        if asks_clearance:
            larger = sorted(name for name, value in project_classes.items() if value > entry["clearance_mm"] + EPS)
            condition = f"A.NetName == '{net}'" + "".join(f" && B.NetClass != '{name}'" for name in larger)
            clearance_rules.append((entry["clearance_mm"], {"name": f"pcbx clearance {net}", "condition": condition,
                                                            "constraints": [["clearance", {"min": _mm(entry["clearance_mm"])}]]}))
    # KiCad takes the LAST rule that matches a pair of items: the larger clearance has to come later
    custom += [rule for _value, rule in sorted(clearance_rules, key=lambda item: item[0])]
    for pair in pairs:
        if not pair.get("solved"):
            continue                              # the project's own geometry, or none: nothing to add
        members = [pair["p"], pair["n"]]
        if names_default or any(nets[net]["project"]["netclasses"] != ["Default"] for net in members) \
                or any(character in net for net in members for character in UNWRITABLE) \
                or any(net in group["nets"] for net in members for group in classes.values()):
            findings.append(f"pair {pair['p']} / {pair['n']}: width {pair['width_mm']:g} mm and gap {pair['gap_mm']:g} mm are in "
                            "rules.json only (the nets already have a net class, so no pair class was added)")
            continue
        name = f"pcbx_pair_{pair['kind']}_{pair['layer'].split('.')[0].lower()}"
        first = nets[pair["p"]]
        single = max(first["width_mm"][pair["layer"]], pair["width_mm"])      # a single track of the net: the project's width
        group = classes.setdefault(name, {"name": name, "track_width": single, "clearance": first["clearance_mm"],
                                          "via_diameter": first["via"]["diameter"], "via_drill": first["via"]["drill"],
                                          "diff_pair_width": pair["width_mm"], "diff_pair_gap": pair["gap_mm"], "nets": []})
        if (group["diff_pair_width"], group["diff_pair_gap"]) != (pair["width_mm"], pair["gap_mm"]):
            name = f"{name}_{len(classes)}"
            group = classes.setdefault(name, {**group, "name": name, "diff_pair_width": pair["width_mm"], "diff_pair_gap": pair["gap_mm"],
                                              "track_width": single, "nets": []})
        group["nets"] += members
    if unwritable:
        findings.append(f"{len(unwritable)} nets have a name KiCad's rule language cannot quote (* ? ' or \"): their values are in "
                        "rules.json only - " + ", ".join(unwritable[:6]) + (" ..." if len(unwritable) > 6 else ""))
    return list(classes.values()), custom


def _narrow_tracks(board, nets: dict) -> List[str]:
    """Findings on the board as designed: tracks narrower than the trunk width of a net with a current, per net and
    layer. Whether a piece is a bridge to a single pad (and may be as narrow as that pad's current allows, N-011) is
    for the checker to say; the pieces below even the stub width are counted apart."""
    found: Dict[tuple, dict] = {}
    for track in board.tracks:
        entry = nets.get(track.net)
        if not entry or not entry["amps"]:
            continue
        need = entry["width_min_mm"].get(track.layer)
        if need is None or track.width >= need - 1e-6:
            continue
        slot = found.setdefault((track.net, track.layer), {"count": 0, "length": 0.0, "narrowest": track.width, "at": track.start,
                                                           "need": need, "below_stub": 0})
        slot["count"] += 1
        slot["length"] += track.length
        if track.width < entry["stub_width_mm"][track.layer] - 1e-6:
            slot["below_stub"] += 1
        if track.width < slot["narrowest"]:
            slot["narrowest"], slot["at"] = track.width, track.start
    out = []
    for (net, layer), slot in sorted(found.items(), key=lambda item: (classify_module._natural(item[0][0]), item[0][1])):
        entry = nets[net]
        stub = entry["stub_width_mm"][layer]
        tail = (f"; a piece that serves one pad only may be as narrow as that pad's current allows, down to {stub:g} mm (N-011)"
                if stub < slot["need"] - 1e-9 else "; every pad of this net carries its current, so no piece may be narrower")
        if slot["below_stub"]:
            tail += f"; {slot['below_stub']} pieces are below even that"
        out.append(f"board as designed: track of {net} {slot['narrowest']:g} mm < {slot['need']:g} mm required at "
                   f"({slot['at'][0]:.3f}, {slot['at'][1]:.3f}) on {layer} ({slot['count']} pieces, {slot['length']:.1f} mm narrower; "
                   f"{entry['amps']:g} A, IPC-2152){tail}")
    return out


def width_for(rules: dict, net: str, layer: str, amps: Optional[float] = None) -> float:
    """The least width (mm) of a conductor of `net` on `layer` that carries `amps` - a bridge of the net's copper
    carries the smaller of the two sums of pad currents on its sides (N-011). Without `amps`: the net's own current
    (the trunk). Recomputed from the inputs rules.json holds for the net; never below the project's minimum."""
    entry = rules["nets"][net]
    if not entry["amps"] or amps is None or amps >= entry["amps"] - 1e-12:
        return entry["width_min_mm"][layer]
    item = entry["width_inputs"][layer]
    if amps <= 0:
        return item["project_min_mm"]
    result = ipc2152.width_mm(amps, item["dt_k"], item["t_cu_um"], item["board_mm"], item["plane_area_in2"], item["plane_dist_mm"], item["mode"])
    return min(entry["width_min_mm"][layer], max(item["project_min_mm"], _ceil(result["width_mm"])))


def pad_amps(rules: dict, net: str, pad: str) -> Optional[float]:
    """The current the pad `REF.NUMBER` can source or sink on `net`: its own where currents.yaml lists it, else the
    net's current; None for a net without a current."""
    entry = rules["nets"][net]
    if not entry["amps"]:
        return None
    return float(entry["pad_amps"].get(pad, entry["amps"]))


# pcbx.rules.emit(project_copy, rules) -> {"pro": Path | None, "dru": Path | None, "inserted": {...}, "notes": [...]}
# is the module pcbx/rules/emit.py, which can be called (see its last lines); None = no such file was needed.
from . import emit  # noqa: E402


def in_force(project_copy, rules: dict) -> List[str]:
    """After emit(): read the copy's files again and compare with the rules `project_copy` was opened with.
    -> problems; one that begins with 'LOOSENED' must never occur."""
    from ..project import Project
    return emit.in_force(project_copy.rules(), Project.open(project_copy.pcb_path).rules(), rules)


# --------------------------------------------------------------------------------------------- for people
def report_md(rules: dict, currents: dict, plan: dict, drc: Optional[dict] = None) -> str:
    """rules_report.md: for every net with a current the formula, every input, the width per layer and the via
    count; clearances; pairs; the layer plan; what was written for KiCad; the findings."""
    lines = [f"# Rules - {rules['board']}\n",
             f"Manufacturing profile `{rules['profile']}`, temperature rise {rules['dt_k']:g} K, board {rules['board_mm']:g} mm "
             f"thick, outline {rules.get('board_area_in2')} in2. Layers counted as a plane beside a conductor: "
             f"{', '.join(rules['planes']) or 'none (no plane factor: the widths are those of a conductor without a plane)'}"
             + ("" if not rules.get("plane_area_in2") else " (plane area for the area factor: " + ", ".join(
                 f"{layer} {area:g} in2" for layer, area in rules["plane_area_in2"].items()) + " = 80 % of the fillable area of the layer)")
             + f". Written by pcbx {rules.get('pcbx_version', '')}.\n",
             "Trunk = the copper that carries the net's current: at least the larger of the IPC-2152 width (rounded up to 0.01 mm), "
             "the project's own minimum and the manufacturing profile; laid = the larger of that and the width the project "
             "prefers. Stub = the least width any conductor of the net may have: a piece that serves one pad only carries that "
             "pad's current (ACCEPTANCE_NOTES N-011), the column shows the width for the smallest pad current of the net.\n"]
    for layer, item in (rules.get("plane_evidence") or {}).items():
        lines.append(f"- {layer}: {'counted as a plane' if item['accepted'] else 'NOT counted as a plane'} - {item['basis']}")
    lines += [f"- {note}" for note in rules.get("notes", []) if not any(note.startswith(layer + ":") for layer in rules.get("plane_evidence") or {})]
    lines += ["",
             "Formula (IPC-2152, knowledge/preferences.yaml `ipc2152`; hand calculation: bench/reference_calc.py):\n",
             "    A [mil2] = (117.555 dT^-0.913 + 1.15) x I^(0.84 dT^-0.108 + 1.159)        width = A / copper thickness",
             "    revised: the chart is read at dT_eff = dT / (m_cu x m_board x m_plane_area x m_plane_dist)",
             "    via: I_via = current whose chart area equals pi (d + t) t of the barrel (18 um plating); count = ceil(I / I_via)\n"]
    with_current = [(net, entry) for net, entry in rules["nets"].items() if entry["amps"]]
    lines.append(f"## Widths and vias of the {len(with_current)} nets with a current\n")
    if with_current:
        lines.append("| Net | Class | I (A) | Basis | Layer | Cu (um) | Plane, distance (mm) | dT_eff (K) | A (mil2) | IPC width (mm) | Project min / preferred (mm) | Trunk (mm) | Laid (mm) | Stub (mm) | Vias |")
        lines.append("|---|---|---:|---|---|---:|---|---:|---:|---:|---|---:|---:|---:|---|")
        for net, entry in with_current:
            basis = (currents.get("nets") or {}).get(net, {}).get("basis", "")
            via = entry["via"]
            vias = f"{via['count']} x {via['diameter']:g}/{via['drill']:g} ({via['amps_per_via']:g} A each)"
            seen = set()
            for layer, item in entry["width_inputs"].items():
                def key_of(name, other):
                    return (other["t_cu_um"], other["plane_layer"], other["plane_dist_mm"], entry["width_min_mm"][name],
                            entry["width_mm"][name], entry["stub_width_mm"][name])
                key = key_of(layer, item)
                if key in seen:
                    continue                          # layers with the same inputs give the same line
                same = [name for name, other in entry["width_inputs"].items() if key_of(name, other) == key]
                seen.add(key)
                plane = "none" if item["plane_dist_mm"] is None else f"{item['plane_layer']}, {item['plane_dist_mm']:g}"
                note = " (extrapolated, ASSUMED)" if item["extrapolated"] else ""
                lines.append(f"| `{net}` | {entry['class']} | {entry['amps']:g} | {basis} | {', '.join(same)} | {item['t_cu_um']:g} | {plane} | "
                             f"{item['dt_eff_k']:g} | {item['area_mil2']:g} | {item['ipc_width_mm']:g}{note} | "
                             f"{item['project_min_mm']:g} / {item['project_width_mm']:g} | **{entry['width_min_mm'][layer]:g}** | "
                             f"{entry['width_mm'][layer]:g} | {entry['stub_width_mm'][layer]:g} | {vias} |")
        lines.append("")
        lines.append("Sources of the currents (`currents.yaml`):\n")
        for net, entry in with_current:
            source = (currents.get("nets") or {}).get(net, {}).get("source", "")
            lines.append(f"- `{net}`: {entry['amps']:g} A - {source}")
        lines.append("")
    listed = [(net, entry) for net, entry in with_current if entry.get("pad_amps")]
    if listed:
        lines.append("Pads that can source or sink less than their net's current (`currents.yaml` -> `pads`, ACCEPTANCE_NOTES N-011 / "
                     "N-016): 0 A for a capacitor of 1 uF or less that is no converter input / output or DC-link capacitor and for a "
                     "test point; V / R for a resistor; the typical supply current of a part that passes no load current, on every "
                     "pad of it (the part's own value, else the ASSUMED value of its class). Every pad that is not named carries "
                     "the net's current:\n")
        for net, entry in listed:
            groups: Dict[float, List[str]] = {}
            for pad, amps in entry["pad_amps"].items():
                groups.setdefault(amps, []).append(pad)
            parts = []
            for amps in sorted(groups):
                pads = groups[amps]
                parts.append(f"{amps:g} A: {', '.join(pads[:8])}{' ...' if len(pads) > 8 else ''} ({len(pads)} pads)")
            lines.append(f"- `{net}` ({entry['amps']:g} A): " + "; ".join(parts))
        lines.append("")
    necks = [(net, entry["neck"]) for net, entry in with_current if entry.get("neck")]
    if necks:
        lines.append(f"Pads narrower than the width their own current needs - the piece that serves such a pad alone may be as narrow "
                     f"as the pad over at most {NECK_LENGTH_MM:g} mm from it (N-016):\n")
        for net, pads in necks:
            shown = ", ".join(f"{pad} {item['width_mm']:g} mm" for pad, item in list(pads.items())[:8])
            lines.append(f"- `{net}`: {shown}{' ...' if len(pads) > 8 else ''} ({len(pads)} pads)")
        lines.append("")
    if currents.get("not_estimated"):
        lines.append("Not estimated (no width from IPC-2152 until a current is given):\n")
        lines += [f"- `{entry['net']}` ({entry['class']}): {entry['reason']}" for entry in currents["not_estimated"]]
        lines.append("")
    raised = [(net, entry) for net, entry in rules["nets"].items() if entry["clearance_mm"] > float(entry["project"]["clearance"] or 0.0) + 1e-9]
    lines.append("## Clearances\n")
    if raised:
        lines.append("| Net | Clearance (mm) | Reason |\n|---|---:|---|")
        lines += [f"| `{net}` | {entry['clearance_mm']:g} | {entry['clearance_reason']} |" for net, entry in raised]
    else:
        lines.append("No net needs more clearance than the project already asks for (IPC-2221B Table 6-1 for the known voltages).")
    lines.append("")
    lines.append("## Differential pairs\n")
    if rules["pairs"]:
        lines.append("| Pair | Kind | Layer / reference | h (mm) | er | Width / gap (mm) | Zdiff (ohm) | Target | Basis |\n|---|---|---|---:|---:|---|---:|---:|---|")
        for pair in rules["pairs"]:
            h = "-" if pair["h_mm"] is None else f"{pair['h_mm']:g}"
            er = "-" if pair["er"] is None else f"{pair['er']:g}"
            z = "-" if pair["z_diff_ohm"] is None else f"{pair['z_diff_ohm']:g}"
            lines.append(f"| `{pair['p']}` / `{pair['n']}` | {pair['kind']} | {pair['layer']} / {pair['reference'] or '-'} | {h} | {er} | "
                         f"{pair['width_mm']:g} / {pair['gap_mm']:g} | {z} | {pair['target_ohm']:g} | {pair['basis']} |")
        lines.append("\nFormula: " + impedance.FORMULAS["microstrip_zdiff"] + " (IPC-2141A; an estimate - the manufacturer's calculator decides an order).")
    else:
        lines.append("None found.")
    lines.append("")
    lines.append("## Layer plan\n")
    lines.append(f"Source: {plan['source']}.\n")
    lines.append("| Layer | Role | Reference | Fast nets | Direction | Ground zone over the outline |\n|---|---|---|---|---|---:|")
    for entry in plan["layers"]:
        lines.append(f"| {entry['name']} | {entry['role']} | {entry['reference'] or '-'} | {'yes' if entry['fast_ok'] else 'no'} | "
                     f"{entry['direction']} | {entry['ground_coverage'] * 100:.0f} % |")
    lines += [""] + [f"- {note}" for note in plan["notes"]] + [""]
    lines.append("## Written for KiCad (on the COPY)\n")
    if rules["netclasses"]:
        lines.append("| Net class | Track (mm) | Clearance (mm) | Via (mm) | Nets |\n|---|---:|---:|---|---|")
        for group in rules["netclasses"]:
            shown = ", ".join(f"`{net}`" for net in group["nets"][:6]) + (" ..." if len(group["nets"]) > 6 else "")
            lines.append(f"| {group['name']} | {group['track_width']:g} | {group['clearance']:g} | {group['via_diameter']:g} / {group['via_drill']:g} | {shown} |")
        lines.append("")
    if rules["custom_rules"]:
        lines.append(f"{len(rules['custom_rules'])} custom rules in the `.kicad_dru`. KiCad takes the last rule of the file that matches, so "
                     "they stand after the project's own rules - except before a rule of the project that asks for more, which keeps "
                     "its precedence. None of them asks for less than the project did. The `min` of a width rule is the stub "
                     "width (KiCad's DRC must pass a correct stub), its `opt` the trunk width:\n")
        for rule in rules["custom_rules"][:60]:
            constraint = "; ".join(f"{kind} {' '.join(f'{k} {v}' for k, v in limits.items())}" for kind, limits in rule["constraints"])
            layer = f" on {rule['layer']}" if rule.get("layer") else ""
            lines.append(f"- `{rule['name']}`{layer}: {rule['condition']} -> {constraint}")
        if len(rules["custom_rules"]) > 60:
            lines.append(f"- ... and {len(rules['custom_rules']) - 60} more (rules.json)")
    if not rules["netclasses"] and not rules["custom_rules"]:
        lines.append("Nothing: the project's own rules already ask for at least what was derived.")
    lines.append("")
    if rules.get("owner_values"):                        # pcbx v2 (task C-601): what the owner's `parameters:` changed
        lines.append("## The owner's values\n")
        lines.append("Each stands for what pcbx calculated (`parameters:` of the user file; `pcbx params` shows both with their reasons):\n")
        lines += [f"- {text}" for text in rules["owner_values"]]
        lines.append("")
    lines.append("## Findings\n")
    if rules["findings"]:
        lines += [f"- {text}" for text in rules["findings"]]
    else:
        lines.append("None from the derivation.")
    lines.append("")
    if drc is not None:
        lines.append("## The board as it is, under these rules\n")
        lines.append(f"KiCad's DRC of the unchanged board, zones filled by KiCad: {drc['before']['errors']} errors and "
                     f"{drc['before']['unconnected']} unconnected items under the project's own rules; {drc['after']['errors']} errors and "
                     f"{drc['after']['unconnected']} unconnected items under the rules of the copy.\n")
        if drc["after"]["unconnected"] > drc["before"]["unconnected"]:
            lines.append(f"The wider clearances leave {drc['after']['unconnected'] - drc['before']['unconnected']} more items unconnected "
                         "after KiCad's fill (a zone no longer reaches them).\n")
        capped = sorted(kind for kind, count in drc["after"].get("errors_by_type", {}).items() if count >= KICAD_ERROR_LIMIT)
        if capped:
            lines.append(f"KiCad stops reporting a kind of violation at {KICAD_ERROR_LIMIT} ({', '.join(capped)}): the findings above "
                         "name every narrower track per net and layer, with the number of pieces and their length.\n")
        if drc.get("new"):
            lines.append(f"The {len(drc['new'])} violations the copy has in addition - each is copper of the board as designed that is "
                         "below a value derived above:\n")
            lines.append("| Violation | Net | Layer | Place (mm) | Measured (KiCad) | Item | Rule of pcbx |\n|---|---|---|---|---|---|---|")
            for row in drc["new"]:
                place = "-" if row["x"] is None else f"({row['x']:g}, {row['y']:g})"
                lines.append(f"| {row['type']} | `{row['net']}` | {row['layer']} | {place} | {row['measured']} | {row['item']} | "
                             f"{'`' + row['rule'] + '`' if row['rule'] else '-'} |")
        else:
            lines.append("No violation in addition to those the board has under its own rules.")
        lines.append("")
    return "\n".join(lines)


# --------------------------------------------------------------------------------------------- the stage
def command(run) -> None:
    """`python -m pcbx rules <project>`: netlist.json, classes.json, classify_report.md, currents.yaml, layer_plan.json,
    rules.json, rules_report.md in <out>, and the project COPY with the new net classes and custom rules."""
    from .. import netlist as netlist_module
    project = run.work
    with run.stage("netlist"):
        found = netlist_module.load(project)
        run.wrote(found.to_json(run.out / "netlist.json"))
    with run.stage("classify"):
        classes = classify_module.classify_nets(project)
        written = classify_module.write_outputs(classes, run.out)
        run.wrote(written["json"])
        run.wrote(written["md"])
    with run.stage("currents"):
        currents = currents_module.estimate(project, classes)
        if run.options.get("dt"):
            from ..params import values as owner_values          # pcbx v2 (C-601): an owner's rise is not overwritten by
            currents["default_dt_k"] = owner_values.given_rise(project, float(run.options["dt"]))      # the option's default
        run.wrote(currents_module.write(currents, run.out / "currents.yaml"))
    with run.stage("layer plan"):
        plan = layerplan_module.plan(project, classes)
        run.wrote(layerplan_module.write(plan, run.out / "layer_plan.json"))
    with run.stage("rules"):
        rules = derive(project, classes, currents, run.options.get("profile") or "jlcpcb", plan=plan)
        written = emit(project, rules)
        rules["emitted"] = {"pro": written["pro"].name if written["pro"] else None,
                            "dru": written["dru"].name if written["dru"] else None, "inserted": written["inserted"]}
        problems = in_force(project, rules)
        loosened = [text for text in problems if text.startswith("LOOSENED")]
        if loosened:
            raise RulesError("the rules of the copy are looser than the project's (a bug of pcbx.rules.emit): " + "; ".join(loosened[:5]))
        rules["findings"] += written["notes"] + [f"rules of the copy - {text}" for text in problems]
    drc = None
    if run.options.get("drc", True):
        with run.stage("DRC under the new rules"):
            drc = _drc_findings(run, project, rules)
            rules["drc"] = {"before": drc["before"], "after": drc["after"], "new": len(drc["new"])}
    run.wrote(write_json(run.out / "rules.json", rules))
    report = run.out / "rules_report.md"
    report.write_text(report_md(rules, currents, plan, drc), encoding="utf-8")
    run.wrote(report)
    counts = {}
    for record in classes["nets"].values():
        counts[record["class"]] = counts.get(record["class"], 0) + 1
    run.report.heading("Rules")
    run.report.table(("What", "Value"), [
        ("Nets classified", f"{len(classes['nets'])} ({', '.join(f'{name} {count}' for name, count in sorted(counts.items()))})"),
        ("Nets with a current", str(len(currents["nets"]))), ("Not estimated", str(len(currents["not_estimated"]))),
        ("Layer plan", plan["source"]), ("Net classes written", str(len(rules["netclasses"]))),
        ("Custom rules written", str(len(rules["custom_rules"]))), ("Findings", str(len(rules["findings"]) + (len(drc["new"]) if drc else 0)))])
    run.report.text("Details: `classify_report.md`, `currents.yaml`, `rules_report.md`, `layer_plan.json`.")
    run.log(f"rules: {len(classes['nets'])} nets, {len(currents['nets'])} with a current, {len(rules['netclasses'])} net classes, "
            f"{len(rules['custom_rules'])} custom rules, {len(rules['findings'])} findings")
    run.candidate(project.pcb_path, unchanged=True)


def _drc_findings(run, project, rules: dict) -> dict:
    """KiCad's DRC of the unchanged board under the input's rules and under the rules of the copy (zones filled by
    KiCad each time). Every violation the copy has in addition is a row with net, place, KiCad's measured value and
    the rule of pcbx that asks for more (ACCEPTANCE section 8, 'Rules' 4)."""
    import json
    import re
    from .. import gate
    before = gate.drc_filled(run.project.pcb_path, run.scratch("rules_drc") / "own_rules")
    after = gate.drc_filled(project.pcb_path, run.scratch("rules_drc") / "pcbx_rules")
    seen: Dict[tuple, int] = {}
    for violation in json.loads(Path(before["report"]).read_text(encoding="utf-8")).get("violations", []):
        if violation.get("severity") == "error" and not violation.get("excluded"):
            key = _violation_key(violation)
            seen[key] = seen.get(key, 0) + 1
    by_net: Dict[str, List[dict]] = {}
    for rule in rules.get("custom_rules", []):
        if "'" in rule["condition"]:
            by_net.setdefault(rule["condition"].split("'")[1], []).append(rule)
    rows = []
    for violation in json.loads(Path(after["report"]).read_text(encoding="utf-8")).get("violations", []):
        if violation.get("severity") != "error" or violation.get("excluded"):
            continue
        key = _violation_key(violation)
        if seen.get(key, 0) > 0:
            seen[key] -= 1
            continue
        items = violation.get("items", [])
        texts = [item.get("description", "") for item in items]
        nets = [found.group(1) for found in (re.search(r"\[([^\]]*)\]", text) for text in texts) if found]
        layer = next((found.group(1) for found in (re.search(r" on ([A-Za-z0-9]+\.Cu)", text) for text in texts) if found), "")
        where = items[0].get("pos", {}) if items else {}
        kind = {"track_width": "track_width", "clearance": "clearance"}.get(violation.get("type"), "")
        side = "outer" if layer in ("F.Cu", "B.Cu") else "inner"
        asked = [rule["name"] for net in nets for rule in by_net.get(net, [])
                 if rule["constraints"][0][0] == kind and rule.get("layer") in (None, layer, side)]
        rows.append({"type": violation.get("type", ""), "net": " / ".join(dict.fromkeys(nets)), "layer": layer,
                     "x": where.get("x"), "y": where.get("y"), "measured": violation.get("description", ""),
                     "item": texts[0] if texts else "", "rule": ", ".join(dict.fromkeys(asked))})
    rows.sort(key=lambda row: (row["type"], classify_module._natural(row["net"]), row["layer"], row["x"] or 0, row["y"] or 0))
    short = lambda result: {"errors": result["errors"], "errors_by_type": result["errors_by_type"], "unconnected": result["unconnected"]}  # noqa: E731
    return {"before": short(before), "after": short(after), "new": rows}


def _violation_key(violation: dict) -> tuple:
    """What makes two violations of two DRC runs the same one: type, items and places (not the uuids - KiCad makes
    new ones on every load for the items of a board file that has none)."""
    items = violation.get("items", [])
    return (violation.get("type"),
            tuple(sorted((item.get("description", ""), round(float((item.get("pos") or {}).get("x") or 0.0), 4),
                          round(float((item.get("pos") or {}).get("y") or 0.0), 4)) for item in items)))
