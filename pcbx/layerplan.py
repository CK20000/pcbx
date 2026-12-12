"""
pcbx.layerplan - the role of every copper layer, decided before anything is placed or routed (HR-METHOD-02).

    plan = pcbx.layerplan.plan(project, classes)          the content of layer_plan.json (swarm/INTERFACES.md 5.4)
    pcbx.layerplan.write(plan, path)
    pcbx.layerplan.carrying(plan)                         the layers the plan relies on as ground planes (D-194)

Roles: `gnd_plane` (a ground reference, no signal routing), `power_regions` (planned supply regions, one piece
each), `signal`, `signal_no_fast` (a signal layer without a ground plane next to it: closed for fast nets,
HR-SI-01), `mixed` (a ground pour that also carries tracks: the pour side of a two-layer board).
Every layer entry has `supply_planes`: the supply nets whose zones on the layer are a PLANE - their outlines cover
80 % of the board outline (pcbx.board.Board.supply_planes, ACCEPTANCE_NOTES N-021). Every other supply zone on an
inner layer is a REGION. `supply_nets` of the plan lists the nets that were asked about.

Where the plan comes from, in this order:
  1. the owner: `layer_plan:` of <project folder>/<stem>.pcbx.yaml or knowledge/boards/<stem>.yaml - the knowledge
     file only when its layers are exactly the copper layers of the board (`owner_plan`);
  2. the board as routed: an inner layer with a board-wide ground zone that carries at most 5 % of the signal
     track length is a plane (how the designer used it);
  3. the zones of an unrouted board: which board-wide ground zones become planes is chosen so that as many signal
     layers as possible have a plane as a direct neighbour, then so that as many signal layers as possible
     remain, then planes next to the outer layers, then planes without other zones on them (the owner's own
     H743 plan comes out of this rule: In1 and In6 planes, In3 regions, In4 without a reference);
  4. no zone at all: the usual stack for the layer count, said as such (pcbx would have to create the zones).

A layer counts as "board-wide ground" when the OUTLINES of its ground zones cover at least 80 % of the board
outline (what the designer drew, the same on a routed and on a stripped board). The judge measures KiCad's fill
(ACCEPTANCE_NOTES.md N-001); this plan is the engine's own decision and says how it was reached.
"""
from __future__ import annotations

from itertools import combinations
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import yaml
from shapely.ops import unary_union

from . import classify
from .run import write_json

SCHEMA = 1
ROLES = ("signal", "gnd_plane", "power_regions", "signal_no_fast", "mixed")
BOARD_WIDE = 0.80            # ACCEPTANCE section 6: ground copper over at least 80 % of the outline
PLANE_SIGNAL_SHARE = 0.05    # ... and at most 5 % of the board's signal track length
POUR_SIDE = 0.50             # ASSUMED: a two-layer side with a ground zone over half the board is the pour side
POWER_COVERAGE = 0.30        # ASSUMED: supply zones over 30 % of the board make an inner layer a power layer
POWER_SIGNAL_SHARE = 0.15    # ASSUMED: a power layer of a routed board carries at most 15 % of the signal tracks
ROUTABLE = ("signal", "signal_no_fast", "mixed")


class LayerPlanError(ValueError):
    pass


def measure(board, classes: dict) -> Dict[str, dict]:
    """Per copper layer: ground_coverage (zone outlines over the board outline), supply_zones (nets of the other
    copper zones), other_zones (their count), signal_share (share of the non-ground track length)."""
    ground = set(classes.get("ground_nets", []))
    outline = board.outline
    area = outline.area if outline is not None and not outline.is_empty else 0.0
    lengths = {layer: 0.0 for layer in board.copper_layers}
    for track in board.tracks:
        if track.net not in ground and track.layer in lengths:
            lengths[track.layer] += track.length
    total = sum(lengths.values())
    out = {}
    for layer in board.copper_layers:
        shapes, others = [], {}
        for zone in board.copper_zones:
            if layer not in zone.layers or zone.outline is None or zone.outline.is_empty:
                continue
            if zone.net in ground:
                shapes.append(zone.outline)
            elif zone.net:
                others[zone.net] = others.get(zone.net, 0.0) + zone.outline.area
        coverage = 0.0
        if shapes and area > 0:
            coverage = unary_union(shapes).intersection(outline).area / area
        significant = sorted(net for net, zone_area in others.items() if area == 0 or zone_area >= 0.01 * area)
        out[layer] = {"ground_coverage": round(coverage, 3), "supply_zones": significant, "other_zones": len(others),
                      "signal_share": round(lengths[layer] / total, 3) if total > 0 else None,
                      "supply_coverage": round(sum(others.values()) / area, 3) if area > 0 else 0.0}
    return out


def _from_usage(layers: List[str], facts: Dict[str, dict]) -> Tuple[Dict[str, str], List[str]]:
    """A routed board: the designer's own use of the layers."""
    roles, notes = {}, []
    for index, layer in enumerate(layers):
        fact = facts[layer]
        inner = 0 < index < len(layers) - 1
        if inner and fact["ground_coverage"] >= BOARD_WIDE and (fact["signal_share"] or 0.0) <= PLANE_SIGNAL_SHARE:
            roles[layer] = "gnd_plane"
        elif inner and _is_power(fact) and (fact["signal_share"] or 0.0) <= POWER_SIGNAL_SHARE:
            roles[layer] = "power_regions"
        else:
            roles[layer] = "signal"
    return roles, notes


def _is_power(fact: dict) -> bool:
    """Supply regions and no board-wide ground: supply zones that together cover a good part of the board."""
    if fact["ground_coverage"] >= BOARD_WIDE:
        return False
    return bool(fact["supply_zones"]) and fact["supply_coverage"] >= POWER_COVERAGE


def _from_zones(layers: List[str], facts: Dict[str, dict]) -> Tuple[Dict[str, str], List[str]]:
    """An unrouted board: choose the planes among the board-wide ground zones of the inner layers."""
    inner = layers[1:-1]
    power = [layer for layer in inner if _is_power(facts[layer])]
    candidates = [layer for layer in inner if layer not in power and facts[layer]["ground_coverage"] >= BOARD_WIDE]
    best_key, best = None, ()
    for count in range(len(candidates) + 1):
        for planes in combinations(candidates, count):
            chosen = set(planes)
            signals = [layer for layer in layers if layer not in chosen and layer not in power]
            referenced = sum(1 for layer in signals if _neighbour_plane(layers, layer, chosen))
            beside_outer = sum(1 for layer in planes if layers.index(layer) in (1, len(layers) - 2))
            clean = -sum(facts[layer]["other_zones"] for layer in planes)
            key = (referenced, len(signals), beside_outer, clean, tuple(-layers.index(layer) for layer in planes))
            if best_key is None or key > best_key:
                best_key, best = key, planes
    roles = {}
    for layer in layers:
        roles[layer] = "gnd_plane" if layer in best else "power_regions" if layer in power else "signal"
    notes = []
    if candidates:
        left = [layer for layer in candidates if layer not in best]
        notes.append(f"board-wide ground zones on {', '.join(candidates)}: {', '.join(best) or 'none'} taken as planes"
                     + (f", {', '.join(left)} kept for signals (a pour, not a plane)" if left else ""))
    return roles, notes


def _neighbour_plane(layers: List[str], layer: str, planes) -> Optional[str]:
    index = layers.index(layer)
    for other in (index - 1, index + 1):
        if 0 <= other < len(layers) and layers[other] in planes:
            return layers[other]
    return None


def _from_stack(layers: List[str]) -> Tuple[Dict[str, str], List[str]]:
    """No zone in the file: the usual stack for the layer count (ASSUMED convention)."""
    count = len(layers)
    roles = {layer: "signal" for layer in layers}
    notes = []
    if count >= 4:
        roles[layers[1]] = "gnd_plane"
        if count >= 6:
            roles[layers[-2]] = "gnd_plane"
            roles[layers[count // 2 - 1 if count == 6 else count // 2 - 1]] = "power_regions"
        else:
            roles[layers[2]] = "power_regions"
        notes.append("the board file has no ground or supply zone on its inner layers: the usual stack for "
                     f"{count} layers is ASSUMED (ground plane next to each outer layer); the zones still have to be drawn")
    return roles, notes


def plan(project, classes: dict) -> dict:
    """The layer plan of the board of `project`. `classes` = pcbx.classify.classify_nets(project)."""
    board = project.board()
    layers = list(board.copper_layers)
    if not layers:
        raise LayerPlanError("the board has no copper layer")
    facts = measure(board, classes)
    given, user_source, notes = owner_plan(project, layers)
    if given:
        bad = [f"{name}: {role}" for name, role in given.items() if role not in ROLES]
        if bad:
            raise LayerPlanError(f"{user_source}: unknown role in layer_plan ({'; '.join(bad)}); roles are {', '.join(ROLES)}")
        roles = {layer: given.get(layer, "signal") for layer in layers}
        source = user_source
    elif len(layers) <= 2:
        roles = {layer: ("mixed" if facts[layer]["ground_coverage"] >= POUR_SIDE else "signal") for layer in layers}
        source = "derived: zones of the input" if any(role == "mixed" for role in roles.values()) else "derived: stack-up"
    elif any(fact["signal_share"] for fact in facts.values()):
        roles, more = _from_usage(layers, facts)
        notes += more
        source = "derived: zones of the input and the layers the tracks of the input use"
    elif any(fact["ground_coverage"] >= BOARD_WIDE or fact["supply_zones"] for fact in facts.values()):
        roles, more = _from_zones(layers, facts)
        notes += more
        source = "derived: zones of the input"
    else:
        roles, more = _from_stack(layers)
        notes += more
        source = "derived: stack-up"
    return _finish(board, layers, roles, facts, source, notes, supply_nets(classes))


def owner_plan(project, layers: List[str]) -> Tuple[Dict[str, str], str, List[str]]:
    """The `layer_plan` the owner wrote for this board: ({layer: role}, the file(s) it came from, notes).

    knowledge/boards/<stem>.yaml applies only when its layers are exactly the copper layers of the board: a file
    written for another revision with the same name (the 8-layer H743 against its 6-layer checkpoints) is not the
    plan of this board - the plan is then derived from the board and a note says why (knowledge/boards/README.md).
    <stem>.pcbx.yaml beside the project is the owner's own file for THIS board: a layer it names that the board
    does not have is an error; its layers are laid over the knowledge file's, as pcbx.classify.user_file does."""
    notes: List[str] = []
    found: Dict[str, str] = {}
    shown: List[str] = []
    known = classify.ROOT / "knowledge" / "boards" / f"{project.name}.yaml"
    beside = project.dir / f"{project.name}.pcbx.yaml"
    for path, own in ((known, False), (beside, True)):
        if not path.is_file():
            continue
        try:
            data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        except yaml.YAMLError as error:
            raise LayerPlanError(f"{path.name} is not valid YAML: {error}") from error
        given = data.get("layer_plan") if isinstance(data, dict) else None
        if not given:
            continue
        try:
            name = path.resolve().relative_to(classify.ROOT.resolve()).as_posix()
        except ValueError:
            name = path.name
        unknown = [layer for layer in given if layer not in layers]
        if own:
            if unknown:
                raise LayerPlanError(f"{name}: layer_plan names layers the board does not have: {', '.join(unknown)}")
        elif set(given) != set(layers):
            missing = [layer for layer in layers if layer not in given]
            said = (f"names {', '.join(unknown)}, which this board does not have" if unknown
                    else f"does not name {', '.join(missing)} of this board")
            notes.append(f"the plan of {name} {said}: it was written for another board of this name and is not used - "
                         f"the plan is derived from the board")
            continue
        found.update(given)
        shown.append(name)
    return found, " + ".join(reversed(shown)), notes


def supply_nets(classes: dict) -> List[str]:
    """The supply nets of a classification: `supply_nets` of classes.json, else the nets of class power_rail and
    high_current."""
    listed = classes.get("supply_nets")
    if listed is None:
        listed = [net for net, record in (classes.get("nets") or {}).items() if record.get("class") in ("power_rail", "high_current")]
    return sorted(listed)


def _finish(board, layers: List[str], roles: Dict[str, str], facts: Dict[str, dict], source: str,
            notes: List[str], supply: Optional[List[str]] = None) -> dict:
    planes = [layer for layer in layers if roles[layer] == "gnd_plane"]
    supply = list(supply or [])
    two_layer = len(layers) <= 2
    entries = []
    for layer in layers:
        role = roles[layer]
        reference = None
        if role in ROUTABLE:
            reference = _neighbour_plane(layers, layer, planes)
            if reference is None and two_layer and len(layers) == 2:
                other = layers[1] if layer == layers[0] else layers[0]
                if facts[other]["ground_coverage"] >= POUR_SIDE:
                    reference = other                       # the pour on the other side is the reference
            if reference is None and not two_layer and source.startswith("derived"):
                index = layers.index(layer)                 # an inner layer under a board-wide pour of an outer layer
                for other in (index - 1, index + 1):
                    if other in (0, len(layers) - 1) and 0 < index < len(layers) - 1 \
                            and facts[layers[other]]["ground_coverage"] >= BOARD_WIDE:
                        reference = layers[other]
        if role == "signal" and reference is None and not two_layer and planes:
            role = "signal_no_fast"
        if role == "signal_no_fast" and reference is not None and source.startswith("derived"):
            role = "signal"
        entries.append({"name": layer, "role": role, "reference": reference, "fast_ok": False, "direction": "any",
                        "ground_coverage": facts[layer]["ground_coverage"], "signal_share": facts[layer]["signal_share"],
                        "supply_zones": facts[layer]["supply_zones"],
                        # N-021b: a supply zone whose outline covers 80 % of the board is a PLANE (through vias of other
                        # nets may pass); every other supply zone on an inner layer is a REGION (hard copper for others)
                        "supply_planes": board.supply_planes(layer, supply)})
    any_reference = any(entry["reference"] for entry in entries)
    for entry in entries:
        routable = entry["role"] in ROUTABLE
        if not any_reference:
            entry["fast_ok"] = routable                     # nothing to choose between: said in the notes
        else:
            entry["fast_ok"] = routable and entry["role"] != "signal_no_fast" and entry["reference"] is not None
        if entry["role"] == "signal_no_fast":
            notes.append(f"{entry['name']} has no ground plane next to it: closed for fast nets (HR-SI-01)")
    if not any_reference:
        notes.append("no layer of this board has a ground reference next to it: fast nets cannot be given one "
                     "(HR-SI-01 has nothing to choose between; ACCEPTANCE E1 / E2 do not apply without ground copper)")
    if two_layer and len(layers) == 2:
        pour = [entry["name"] for entry in entries if entry["role"] == "mixed"]
        if len(pour) == 1:
            notes.append(f"two layers: {pour[0]} carries the ground pour and is the reference; fast nets stay on the other side")
        elif len(pour) == 2:
            notes.append("two layers, a ground pour on both: each side is the other's reference where the pour survives")
    # two signal layers with no plane between them route at right angles
    previous = None
    for index, entry in enumerate(entries):
        if entry["role"] not in ROUTABLE:
            previous = None
            continue
        if previous is not None:
            if entries[previous]["direction"] == "any":
                entries[previous]["direction"] = "h"
            entry["direction"] = "v" if entries[previous]["direction"] == "h" else "h"
        previous = index
    power = [entry["name"] for entry in entries if entry["role"] == "power_regions"]
    if len(power) > 1:
        notes.append(f"{len(power)} layers hold supply regions ({', '.join(power)}); power_layer names the first")
    for index, entry in enumerate(entries):
        if entry["supply_planes"] and 0 < index < len(entries) - 1:
            notes.append(f"{entry['name']}: {', '.join(entry['supply_planes'])} is a board-wide supply plane - through vias of other "
                         f"nets may pass, no track of another net is laid in it (HR-SI-08, ACCEPTANCE_NOTES N-021)")
    return {"schema": SCHEMA, "board": Path(board.path).stem if board.path else "", "layers": entries,
            "reference_layers": planes, "power_layer": power[0] if power else None, "power_layers": power,
            "supply_nets": supply, "source": source, "notes": notes}


def layers_for(plan_dict: dict, net_class: str) -> List[str]:
    """Copper layers a net of this class may be laid on, in stack order."""
    fast = net_class in classify.FAST
    out = []
    for entry in plan_dict["layers"]:
        role = entry["role"]
        if net_class == "gnd":
            out.append(entry["name"])
        elif net_class in ("power_rail", "high_current"):
            if role in ROUTABLE or role == "power_regions":
                out.append(entry["name"])
        elif fast:
            if entry["fast_ok"]:
                out.append(entry["name"])
        elif role in ROUTABLE:
            out.append(entry["name"])
    return out


def carrying(plan_dict: dict) -> List[str]:
    """The layers the plan RELIES on as ground planes, in stack order (owner's ruling D-194 of 2026-12-02): every
    layer of role `gnd_plane`, and the `reference` of every layer of role `signal` - a pure signal layer that names
    its reference promises a plane under its tracks (the pour side of a two-layer board, an outer pour beside an
    inner signal layer). NOT the reference of a `mixed` layer: two pour sides that name each other carry tracks
    themselves and promise nothing; a `signal_no_fast` layer is closed for fast nets and needs none.
    Which of them the engine promises the judge is decided on KiCad's fill of the input - a plane there, and an inner
    plane of a derived plan only from 86 % of ground on (ASSUMED, D-198): pcbx.rules.planes.commitment (`commitment`
    of layer_plan.json, written by `pcbx route`)."""
    entries = (plan_dict or {}).get("layers") or []
    wanted = {entry["name"] for entry in entries if entry.get("role") == "gnd_plane"}
    wanted |= {entry["reference"] for entry in entries if entry.get("role") == "signal" and entry.get("reference")}
    return [entry["name"] for entry in entries if entry["name"] in wanted]


def write(plan_dict: dict, path) -> Path:
    return write_json(path, plan_dict)
