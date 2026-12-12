"""
pcbx.place.blocks - the blocks of a board: which parts are placed, routed and locked together.

    data = blocks(project, classes)              # blocks.json of swarm/INTERFACES.md 5.5
    data["blocks"]      [{"id": "U301_buck", "anchor": "U301", "kind": "converter", "parts": [...], "sheet": "/Power/",
                          "internal_nets": [...], "external_nets": [...], "order": 4, "fixed": false,
                          "why": {"C303": "supply /VBAT_PAD of U301, 12.7 mm from it in the schematic"}}]
    data["fixed"]       parts that keep their place (pcbx.place.model: locked, connectors, holes, switches, edge / test pads)
    data["order"]       block ids in the order of work: the main controller first
    data["corridors"]   [{"bus": "SPI1", "from": "U101", "to": "U204", "layer": "In2.Cu", "width_mm": 1.05, "nets": [...]}]

The owner's method (docs/TASK_BRIEF.md "Method"; hard rules HR-METHOD-01, -03, -04, -05): per IC its decoupling and
support parts are placed, routed to completion and locked, block after block, the MCU first; corridors for the
buses are reserved before the blocks along them are placed. This module only says WHAT belongs together and in
which order - from the netlist, the schematic sheets and where the symbols are drawn. It never looks at where the
parts lie on the board, so an unplaced board and its placed original give the same blocks.

How a part finds its block:

  1. An anchor starts a block: every IC (part classes of the digital twin: mcu, buck, ldo, sensor, memory, opamp,
     gate_driver, ... and unknown parts with four or more connected pins), every half bridge (anchor: its
     high-side FET), every connector, and every transistor that switches a supply rail.
  2. A supply net that lives on one schematic sheet and joins one linear regulator with one or two ICs it feeds
     is their private rail: regulator and loads are ONE block (H743: each IMU with its LDO).
  3. Structure the classifier found (netlist facts): a crystal and its load capacitors go to the IC they clock, an
     inductor to its converter, gate resistors, pull-downs, snubbers and the shunt to their half bridge, a shunt
     without a bridge to its amplifier. A converter keeps ONE capacitor between its input net and ground - the
     one drawn nearest to it - for its hot loop (checks E7 b, E4), before the capacitors of that supply are
     dealt to anybody else. Capacitors across several half bridges are dealt out evenly, value by value, so that
     every bridge has its own.
  4. A capacitor between a supply net and ground goes to an IC of its own sheet that has a pin on that net.
     Where several blocks of the sheet hold the rail, the capacitors are dealt to them in the order of the
     references, each IC its share by its pins on the rail (annotation follows the drawing: a designer draws
     and numbers the capacitors of an IC with it). H743: all 68 capacitors of fc_check.py CAPS reach the block
     of their IC this way.
  5. Every other part goes where its nets go: for each of its nets that is no ground or supply net, the share of
     that net's other pads that lie in a block; a block with a part of the same sheet on the net comes first,
     then the largest sum, then the nearest drawing. Parts joined only through other small parts follow them
     (the search repeats); parts with no signal net at all follow their supply nets the same way.
  6. What is still left goes to the nearest anchor of its sheet, or forms a block of its own with the largest
     of them as the anchor.

Order of work (the block order of the owner's own run, sources/FC/H743_FC/LAYOUT_NOTES.md:105 "BLOCK STATUS":
MCU and fan-out, bucks, power parts, crystal + USB, sensors, OSD, the remaining signals): main controller; half
bridges; converters; regulators; blocks with a clock or a differential pair; sensors; the other ICs; connector
blocks; the rest. Inside a tier the block tied most strongly to what is already there comes first.

A corridor is one bus between two ends (HR-METHOD-04): from the controller's block to each other block or fixed
part the bus reaches ("from" and "to" name the anchors). Its layer is the first signal layer of the layer plan
that may carry the bus (a fast bus needs `fast_ok`); its width is the tracks of its nets side by side with the
clearance between them. A bus that lies inside one block needs no corridor.
"""
from __future__ import annotations

import math
import re
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence, Set, Tuple

from .. import sexpr
from .model import Model, PlaceError, prefix_of

SCHEMA = 1
# part classes of the digital twin (pcbx/twin/models/parts.yaml) that start a block of their own
ANCHOR_CLASSES = {"mcu", "buck", "ldo", "sensor", "memory", "driver", "gate_driver", "transceiver", "logic", "opamp",
                  "comparator", "current_sense_amp", "optocoupler", "oscillator", "relay", "rf_module", "transformer",
                  "vref", "resistor_network"}
UNKNOWN_ANCHOR_PINS = 4          # an unclassified part with this many connected pins is taken for an IC
KIND_OF_CLASS = {"mcu": "mcu", "buck": "converter", "sensor": "sensor", "connector": "connector"}
SUFFIX_OF_CLASS = {"mcu": "mcu", "buck": "buck", "ldo": "ldo", "sensor": "sensor", "connector": "conn"}
FAST_CLASSES = ("clock_crystal", "high_speed", "diff_pair")
CAPACITOR_RULE = "order"         # 'order' | 'drawn' | 'hybrid' - which capacitor rule is in use (see _Builder.deal)
DECISIVE = 0.5                   # hybrid: "clearly nearest" = at most this share of the distance to the next block
# order of work: tier of a block (smaller = earlier); see the module text for the source
TIER_MCU, TIER_BRIDGE, TIER_CONVERTER, TIER_REGULATOR, TIER_CRITICAL, TIER_SENSOR, TIER_IC, TIER_CONNECTOR, TIER_REST = range(9)


class BlockError(PlaceError):
    pass


# ============================================================================================= schematic drawing
def read_schematic(project) -> Tuple[Dict[str, List[Tuple[str, float, float]]], Dict[str, str]]:
    """(places, sheet names) of a project's schematic.

    places       {reference: [(sheet instance path, x, y), ...]} - where each symbol (each unit of it) is drawn;
                 power symbols ('#...') are left out
    sheet names  {sheet instance path: '/Power/'} - the sheet as people read it

    A sheet instance path is the one KiCad writes on the board's footprints: the sheet uuids below the root
    ('' = the root sheet). Both are empty when the project has no schematic or it cannot be read."""
    places: Dict[str, List[Tuple[str, float, float]]] = {}
    names: Dict[str, str] = {}
    root_file = getattr(project, "sch_path", None)
    if root_file is None or not Path(root_file).is_file():
        return places, names
    roots: Dict[Path, object] = {}

    def load(path: Path):
        key = path.resolve()
        if key not in roots:
            try:
                roots[key] = sexpr.load(path).root if path.is_file() else None
            except (OSError, ValueError):
                roots[key] = None
        return roots[key]

    # the sheet hierarchy: every instance of every sheet file, with its readable name
    names[""] = "/"
    queue = [(Path(root_file), "", "/")]
    visited = set()
    while queue:
        path, sheet_path, name = queue.pop()
        if (path.resolve(), sheet_path) in visited or len(visited) > 2000:
            continue
        visited.add((path.resolve(), sheet_path))
        root = load(path)
        if root is None:
            continue
        for sheet in root.children("sheet"):
            properties = {}
            for prop in sheet.children("property"):
                values = prop.values()
                if len(values) >= 2:
                    properties[values[0]] = values[1]
            file_name = properties.get("Sheetfile") or properties.get("Sheet file")
            uuid = sheet.value("uuid")
            if not file_name or not uuid:
                continue
            child_path = f"{sheet_path}/{uuid}"
            child_name = f"{name}{properties.get('Sheetname') or properties.get('Sheet name') or uuid}/"
            names[child_path] = child_name
            queue.append((path.parent / file_name, child_path, child_name))
    # the symbols: each file once, every instance of it through the symbol's own instance list
    for key, root in list(roots.items()):
        if root is None:
            continue
        for symbol in root.children("symbol"):
            at = symbol.floats("at")
            if len(at) < 2:
                continue
            found = []
            for instances in symbol.children("instances"):
                projects = list(instances.children("project"))
                own = [entry for entry in projects if (entry.values() or [""])[0] == project.name] or projects
                for entry in own:
                    for instance in entry.children("path"):
                        reference = instance.value("reference")
                        if reference:
                            found.append((reference, _below_root((instance.values() or [""])[0])))
            if not found:                         # KiCad 6: the reference is the property, the sheet is unknown
                for prop in symbol.children("property"):
                    values = prop.values()
                    if len(values) >= 2 and values[0] == "Reference":
                        found.append((values[1], ""))
            for reference, sheet_path in found:
                if not reference.startswith("#"):
                    places.setdefault(reference, []).append((sheet_path, at[0], at[1]))
    return places, names


def schematic_places(project) -> Dict[str, List[Tuple[str, float, float]]]:
    """{reference: [(sheet instance path, x, y), ...]} - see read_schematic."""
    return read_schematic(project)[0]


def _below_root(sheet_path: str) -> str:
    """'/<root uuid>/<sheet uuid>/...' -> '/<sheet uuid>/...' ; the root sheet itself -> ''."""
    parts = [part for part in sheet_path.split("/") if part]
    return "/" + "/".join(parts[1:]) if len(parts) > 1 else ""


def _sheet_of_footprint(fp) -> str:
    """Sheet instance of a footprint from its path '/<sheet uuid>/.../<symbol uuid>' ('' = root sheet)."""
    parts = [part for part in (fp.path or "").split("/") if part]
    return "/" + "/".join(parts[:-1]) if len(parts) > 1 else ""


def _number(ref: str) -> int:
    match = re.search(r"(\d+)", ref)
    return int(match.group(1)) if match else 0


# ============================================================================================= the builder
class _Builder:
    def __init__(self, project, classes: dict, layer_plan: Optional[dict], model: Optional[Model]):
        self.project = project
        self.classes = classes or {}
        self.board = project.board()
        self.model = model if model is not None else Model.open(project, classes=self.classes)
        self.layer_plan = layer_plan
        self.rules = project.rules()
        self.ground = set(self.classes.get("ground_nets") or [])
        self.supply = set(self.classes.get("supply_nets") or [])
        self.net_class = {net: entry.get("class", "") for net, entry in (self.classes.get("nets") or {}).items()}
        self.part_info = self.classes.get("parts") or {}
        self.places, sheet_names = read_schematic(project)
        self.pads: Dict[str, List[Tuple[str, str]]] = {}        # ref -> [(pad number, net)] (pads with a net)
        self.net_parts: Dict[str, Dict[str, int]] = {}          # net -> {ref: pads of the part on it}
        self.sheet: Dict[str, str] = {}                         # ref -> sheet instance path
        self.sheet_name: Dict[str, str] = {}                    # ref -> '/Power/' as people read it
        for ref, part in self.model.parts.items():
            if part.duplicate:
                continue
            fp = part.fp
            self.pads[ref] = [(pad.number, pad.net) for pad in fp.pads if pad.net]
            for _number_, net in self.pads[ref]:
                self.net_parts.setdefault(net, {})
                self.net_parts[net][ref] = self.net_parts[net].get(ref, 0) + 1
            # the sheet of a part: where its symbol is drawn (by reference); a footprint's own path is the
            # fallback - on the H743 the ICs were placed by a script and carry no path at all
            drawn = self.places.get(ref)
            self.sheet[ref] = drawn[0][0] if drawn else _sheet_of_footprint(fp)
            self.sheet_name[ref] = sheet_names.get(self.sheet[ref]) or fp.sheetname or ""
        self.fixed = {ref for ref, part in self.model.parts.items() if part.fixed}
        self.block_of: Dict[str, str] = {}                      # ref -> block id
        self.members: Dict[str, List[str]] = {}                 # block id -> refs, the anchor first
        self.anchor: Dict[str, str] = {}                        # block id -> anchor ref
        self.kind: Dict[str, str] = {}
        self.why: Dict[str, str] = {}                           # ref -> one line: why it is in its block
        self.ics: Set[str] = set()                              # parts that started a block (also after a merge)
        self.serves: Dict[str, dict] = {}                       # capacitor -> {"at": IC, "net": rail}
        self.notes: List[str] = []

    # ------------------------------------------------------------------ facts about parts
    def part_class(self, ref: str) -> str:
        known = self.part_info.get(ref, {}).get("class")
        if known:
            return known
        return self.model.parts[ref].kind if self.model.parts[ref].kind != "part" else "unknown"

    def role(self, ref: str) -> str:
        return self.part_info.get(ref, {}).get("role") or ""

    def nets_of(self, ref: str) -> List[str]:
        return sorted({net for _number_, net in self.pads.get(ref, [])})

    def is_global(self, net: str) -> bool:
        """Ground and supply nets join everything: they do not say where a part belongs."""
        return net in self.ground or net in self.supply or self.net_class.get(net) in ("gnd", "power_rail")

    def is_anchor(self, ref: str) -> bool:
        kind = self.part_class(ref)
        if kind in ANCHOR_CLASSES or kind == "connector":
            return len(self.pads.get(ref, [])) >= 1
        return kind == "unknown" and len(self.pads.get(ref, [])) >= UNKNOWN_ANCHOR_PINS

    def drawn_apart(self, ref_a: str, ref_b: str) -> Optional[float]:
        """Distance of two symbols in the schematic drawing (mm of the sheet), None when they are not on one
        sheet or the schematic is not there."""
        best = None
        for sheet_a, xa, ya in self.places.get(ref_a, []):
            for sheet_b, xb, yb in self.places.get(ref_b, []):
                if sheet_a != sheet_b:
                    continue
                distance = math.hypot(xa - xb, ya - yb)
                if best is None or distance < best:
                    best = distance
        return best

    def same_sheet(self, ref_a: str, ref_b: str) -> bool:
        return self.sheet.get(ref_a, "") == self.sheet.get(ref_b, "")

    def nearness(self, ref: str, other: str) -> Tuple[int, float, int, str]:
        """Sort key (smaller = nearer in the drawing): same sheet first, then the distance of the symbols, then the
        difference of the reference numbers (annotation follows the drawing), then the reference."""
        apart = self.drawn_apart(ref, other)
        return (0 if self.same_sheet(ref, other) else 1, apart if apart is not None else 1e9,
                abs(_number(ref) - _number(other)), other)

    def said(self, ref: str, other: str) -> str:
        apart = self.drawn_apart(ref, other)
        if apart is not None:
            return f"{apart:.1f} mm from {other} in the schematic"
        return f"same sheet as {other}" if self.same_sheet(ref, other) else f"nearest reference to {other}"

    # ------------------------------------------------------------------ blocks
    def start(self, anchor: str, kind: str, suffix: str) -> str:
        block_id = f"{anchor}_{suffix}"
        self.ics.add(anchor)
        self.members[block_id] = [anchor]
        self.anchor[block_id] = anchor
        self.kind[block_id] = kind
        self.block_of[anchor] = block_id
        self.why[anchor] = "anchor"
        return block_id

    def add(self, ref: str, block_id: str, why: str) -> bool:
        """Put a part into a block. Fixed parts that anchor nothing stay out of the blocks (they are not placed)."""
        if ref in self.block_of or ref not in self.pads:
            return False
        if ref in self.fixed:
            return False
        self.block_of[ref] = block_id
        self.members[block_id].append(ref)
        self.why[ref] = why
        return True

    def anchors(self) -> None:
        bridges = self.classes.get("half_bridges") or []
        bridge_high = {entry.get("high") for entry in bridges}
        converters = {entry.get("ic"): entry for entry in (self.classes.get("converters") or [])}
        main = self.classes.get("main_controller")
        for ref in self.pads:
            if ref in bridge_high or not self.is_anchor(ref):
                continue
            part_class = self.part_class(ref)
            if ref == main or part_class == "mcu":
                self.start(ref, "mcu", "mcu")
            elif ref in converters:
                self.start(ref, "converter", (converters[ref].get("topology") or SUFFIX_OF_CLASS.get(part_class, "converter")))
            else:
                self.start(ref, KIND_OF_CLASS.get(part_class, "other"), SUFFIX_OF_CLASS.get(part_class, part_class))
        for entry in bridges:
            high = entry.get("high")
            if high in self.pads and high not in self.block_of:
                self.start(high, "bridge", "bridge")
        in_bridge = {entry.get(key) for entry in bridges for key in ("high", "low")}
        for ref in self.pads:
            # a transistor between two supply nets switches a rail: it anchors its gate parts and its capacitor
            if ref not in self.block_of and ref not in in_bridge and self.part_class(ref) in ("mosfet", "bjt"):
                rails = {net for net in self.nets_of(ref) if self.is_global(net) and not self.is_ground(net)}
                if len(rails) >= 2:
                    self.start(ref, "other", "switch")

    def is_ground(self, net: str) -> bool:
        return net in self.ground or self.net_class.get(net) == "gnd"

    def local_rails(self) -> None:
        """A supply net that lives on one schematic sheet and joins one linear regulator with one or two ICs it
        feeds is their private rail: regulator and loads are one block (H743: the 3.3 V of each IMU with its LDO,
        the 3.3 V of the two barometers with theirs)."""
        for rail in sorted(self.net_parts):
            if not self.is_global(rail) or self.is_ground(rail):
                continue
            on_rail = self.net_parts[rail]
            if len({self.sheet.get(ref, "") for ref in on_rail}) != 1:
                continue
            holders = sorted((ref for ref in on_rail if ref in self.ics), key=lambda r: (_number(r), r))
            if not 2 <= len(holders) <= 3:
                continue
            if any(self.kind[self.block_of[ref]] in ("converter", "bridge", "connector", "mcu") for ref in holders):
                continue
            regulators = [ref for ref in holders if self.part_class(ref) in ("ldo", "vref")]
            loads = [ref for ref in holders if ref not in regulators]
            if len(regulators) != 1 or not loads:
                continue
            target = min(loads, key=lambda r: (-len(self.pads[r]), _number(r), r))
            target_block = self.block_of[target]
            for ref in holders:
                source_block = self.block_of[ref]
                if source_block == target_block:
                    continue
                for member in self.members.pop(source_block):
                    self.block_of[member] = target_block
                    self.members[target_block].append(member)
                self.anchor.pop(source_block)
                self.kind.pop(source_block)
                self.why[ref] = (f"regulator of the local rail {rail} of {target}" if ref in regulators
                                 else f"shares the local rail {rail} with {target}")

    def structure(self) -> None:
        """What the classifier found as circuit structure (netlist facts)."""
        for entry in self.classes.get("crystals") or []:
            block_id = self.block_of.get(entry.get("ic") or "")
            if block_id is None:
                continue
            crystal = entry.get("ref")
            self.add(crystal, block_id, f"crystal of {entry['ic']}")
            for cap in entry.get("load_caps") or []:
                self.add(cap, block_id, f"load capacitor of crystal {crystal}")
        for entry in self.classes.get("converters") or []:
            block_id = self.block_of.get(entry.get("ic") or "")
            if block_id is not None and entry.get("inductor"):
                self.add(entry["inductor"], block_id, f"inductor of converter {entry['ic']} (switch net {entry.get('switch_net')})")
        # a converter keeps ONE capacitor between its input net and ground for itself: its hot loop (check E7 b)
        # and the capacitor at its VIN pin (E4). Without this rule the capacitors of a supply that also feeds
        # half bridges all go to the bridges (foc_g431, esc_rev1: hot loops of 30 mm2 against the designers' 0.3
        # and 7 mm2). The one drawn nearest to the converter in the schematic is taken.
        for entry in self.classes.get("converters") or []:
            ic, rail = entry.get("ic") or "", entry.get("vin_net") or ""
            block_id = self.block_of.get(ic)
            if block_id is None or not rail or self.is_ground(rail):
                continue
            listed = list(entry.get("input_cap_candidates") or []) + list(entry.get("input_caps") or [])
            free = [cap for cap in dict.fromkeys(listed)
                    if cap in self.pads and cap not in self.block_of and cap not in self.fixed
                    and self.part_class(cap) == "capacitor" and rail in self.nets_of(cap)
                    and any(self.is_ground(net) for net in self.nets_of(cap))]
            if not free:
                continue
            cap = min(free, key=lambda ref: (self.nearness(ref, ic), _number(ref), ref))
            if self.add(cap, block_id, f"input capacitor of converter {ic} (hot loop {rail} - ground), {self.said(cap, ic)}"):
                self.serves[cap] = {"at": ic, "net": rail}
        for entry in self.classes.get("half_bridges") or []:
            block_id = self.block_of.get(entry.get("high") or "")
            if block_id is None:
                continue
            high = entry["high"]
            self.add(entry.get("low"), block_id, f"low-side FET of the half bridge of {high}")
            for key, what in (("gate_resistors", "gate resistor"), ("pulldowns", "gate pull-down"), ("snubbers", "snubber")):
                for ref in entry.get(key) or []:
                    self.add(ref, block_id, f"{what} of the half bridge of {high}")
            if entry.get("shunt"):
                self.add(entry["shunt"], block_id, f"shunt of the half bridge of {high}")
        for entry in self.classes.get("shunts") or []:
            block_id = self.block_of.get(entry.get("amplifier") or "")
            if block_id is not None:
                self.add(entry.get("ref"), block_id, f"shunt read by {entry['amplifier']}")

    def bridge_capacitors(self) -> None:
        """Capacitors across several half bridges (one supply, one return) are dealt out evenly, value by value,
        so that every bridge has its own local capacitors (docs/TASK_BRIEF.md: smallest commutation loop -
        FETs, DC-link and bulk capacitors together); among equals the bridge drawn nearest gets the capacitor."""
        candidates: Dict[str, List[str]] = {}
        for entry in self.classes.get("half_bridges") or []:
            if entry.get("high") in self.block_of:
                for cap in entry.get("caps") or []:
                    if cap in self.pads and cap not in self.block_of and cap not in self.fixed:
                        candidates.setdefault(cap, []).append(entry["high"])
        load: Dict[Tuple[str, str], int] = {}
        for cap in sorted(candidates, key=lambda ref: (self.model.parts[ref].fp.value, _number(ref), ref)):
            value = self.model.parts[cap].fp.value
            highs = candidates[cap]
            best = min(highs, key=lambda high: (load.get((high, value), 0), self.nearness(cap, high)))
            if self.add(cap, self.block_of[best], f"capacitor ({value}) across the half bridge of {best}, "
                                                    f"{self.said(cap, best)}"):
                load[(best, value)] = load.get((best, value), 0) + 1

    def supply_capacitors(self) -> None:
        """Rule 3 of the module text: a capacitor between a supply net and ground goes to an IC of its own sheet
        that has a pin on that net. Where several ICs of the sheet share the rail, the capacitors are dealt to
        them (see `deal`)."""
        groups: Dict[Tuple[str, str], List[str]] = {}
        for ref in self.pads:
            if ref in self.block_of or ref in self.fixed or self.part_class(ref) != "capacitor":
                continue
            nets = self.nets_of(ref)
            if len(nets) != 2:
                continue
            grounds = [net for net in nets if self.is_ground(net)]
            if len(grounds) != 1:
                continue
            rail = nets[0] if nets[1] == grounds[0] else nets[1]
            groups.setdefault((rail, self.sheet.get(ref, "")), []).append(ref)
        for (rail, sheet_path), caps in sorted(groups.items()):
            holders = [other for other in self.net_parts.get(rail, {})
                       if self.sheet.get(other, "") == sheet_path and other in self.block_of
                       and (other in self.ics or self.part_class(other) == "inductor")
                       and self.kind[self.block_of[other]] != "connector"]
            # a transistor that switches the rail takes capacitors only where no IC or converter holds the rail
            ics = [other for other in holders if self.part_class(other) not in ("mosfet", "bjt")]
            holders = ics or holders
            if not holders:
                continue
            for cap, holder in self.deal(rail, caps, holders).items():
                if self.add(cap, self.block_of[holder], f"capacitor on {rail} at {holder}, {self.said(cap, holder)}"):
                    self.serves[cap] = {"at": holder, "net": rail}

    def deal(self, rail: str, caps: List[str], holders: List[str]) -> Dict[str, str]:
        """Which IC each capacitor of a rail is for, when several blocks of the sheet hold the rail.

        1. A capacitor drawn clearly nearest to one block - at most DECISIVE of the distance to the next one,
           measured to the nearest IC of each block - is for that block.
        2. The others are dealt in the order of the references: the ICs in order, each its share of the
           capacitors by the number of its pins on the rail that have none yet.
           (Annotation follows the drawing: the capacitors of an IC are drawn and numbered with it.)

        Both together reproduce the owner's table for the H743 (fc_check.py CAPS: 68 of 68), whose sheets are
        drawn in rows where 'nearest symbol' alone fails, and agree best with the human layouts of the other
        boards (measured: tmp/builder-c/compare_cap_rules.py, numbers in STATE_BUILDER-C.md)."""
        caps = sorted(caps, key=lambda r: (_number(r), r))
        # ICs in the order of their references; a part that belongs to an IC (the inductor of a converter)
        # stands where its IC stands
        holders = sorted(holders, key=lambda r: (_number(self.anchor[self.block_of[r]]), self.anchor[self.block_of[r]],
                                                 _number(r), r))
        if len({self.block_of[holder] for holder in holders}) == 1:
            return {cap: holders[0] for cap in caps}
        if CAPACITOR_RULE == "drawn":
            return {cap: min(holders, key=lambda other: self.nearness(cap, other)) for cap in caps}
        dealt: Dict[str, str] = {}
        need = {holder: self.net_parts[rail].get(holder, 1) for holder in holders}
        if CAPACITOR_RULE == "hybrid":
            first_holder = {}
            for holder in holders:
                first_holder.setdefault(self.block_of[holder], holder)
            for cap in caps:
                ranked = []
                for block_id, holder in first_holder.items():
                    distances = [self.drawn_apart(cap, ic) for ic in self.members[block_id] if ic in self.ics]
                    distances = [value for value in distances if value is not None]
                    if distances:
                        ranked.append((min(distances), holder))
                ranked.sort()
                if len(ranked) >= 2 and ranked[0][0] <= DECISIVE * ranked[1][0]:
                    dealt[cap] = ranked[0][1]
                    need[ranked[0][1]] -= 1
        left = [cap for cap in caps if cap not in dealt]
        # the rest in the order of the references, each IC its share by the pins that are still without one
        open_pins = [max(need[holder], 0) for holder in holders]
        if not any(open_pins):
            open_pins = [1] * len(holders)
        total = float(sum(open_pins))
        running, start = 0.0, 0
        wanting = [index for index, pins in enumerate(open_pins) if pins > 0]
        for position, index in enumerate(wanting):
            running += open_pins[index]
            stop = len(left) if position == len(wanting) - 1 else int(round(running / total * len(left)))
            stop = min(max(stop, start + 1), len(left))               # every IC one while there are any
            for cap in left[start:stop]:
                dealt[cap] = holders[index]
            start = max(start, stop)
        return dealt

    def strength(self, ref: str, with_global: bool = False) -> Dict[str, float]:
        """How strongly a part is tied to each block: over its nets, the share of the net's other pads that belong
        to parts of the block."""
        found: Dict[str, float] = {}
        for net in self.nets_of(ref):
            if self.is_global(net) and not with_global:
                continue
            on_net = self.net_parts.get(net, {})
            others = sum(count for other, count in on_net.items() if other != ref)
            if others <= 0:
                continue
            for other, count in on_net.items():
                block_id = self.block_of.get(other)
                if other != ref and block_id is not None:
                    found[block_id] = found.get(block_id, 0.0) + count / others
        return found

    def follow_the_nets(self) -> None:
        """Rule 4: every other part goes where its nets go - first where a part of its own sheet is on the net,
        then the largest tie, then the nearest drawing; chains follow (repeat until nothing changes). Signal nets
        first; ground and supply nets only for parts that have no other tie.

        (Tried and measured against the human layouts of the 18 place rows: letting every other block draw its
        parts before the controller's block - 759 of 1040 parts at their block instead of 763 - no gain, left out.)"""
        for with_global in (False, True):
            while True:
                best_choice = None
                for ref in self.pads:
                    if ref in self.block_of or ref in self.fixed:
                        continue
                    found = self.strength(ref, with_global)
                    if not found:
                        continue
                    on_sheet = {block_id for block_id in found if self.shares_sheet(ref, block_id, with_global)}
                    block_id = min(found, key=lambda b: (0 if b in on_sheet else 1, -round(found[b], 6),
                                                         self.nearness(ref, self.anchor[b])))
                    key = (0 if block_id in on_sheet else 1, -round(found[block_id], 6), _number(ref), ref)
                    if best_choice is None or key < best_choice[0]:
                        best_choice = (key, ref, block_id, found[block_id])
                if best_choice is None:
                    break
                _key, ref, block_id, value = best_choice
                shared = [net for net in self.nets_of(ref) if (with_global or not self.is_global(net))
                          and any(self.block_of.get(other) == block_id for other in self.net_parts.get(net, {}) if other != ref)]
                what = "supply net" if with_global and all(self.is_global(net) for net in shared) else "net"
                self.add(ref, block_id, f"{what} {', '.join(shared[:3])} to {self.anchor[block_id]}'s block "
                                         f"(tie {value:.2f}), {self.said(ref, self.anchor[block_id])}")

    def shares_sheet(self, ref: str, block_id: str, with_global: bool) -> bool:
        """A part of the block that is on one of the part's nets is drawn on the part's own sheet."""
        for net in self.nets_of(ref):
            if self.is_global(net) and not with_global:
                continue
            for other in self.net_parts.get(net, {}):
                if other != ref and self.block_of.get(other) == block_id and self.same_sheet(ref, other):
                    return True
        return False

    def leftovers(self) -> None:
        """Rule 5: parts with no tie at all go to the nearest anchor of their sheet, or make their own block."""
        left = [ref for ref in self.pads if ref not in self.block_of and ref not in self.fixed]
        for ref in sorted(left, key=lambda r: (_number(r), r)):
            same = [block_id for block_id in self.members if self.same_sheet(ref, self.anchor[block_id])]
            if same:
                block_id = min(same, key=lambda b: self.nearness(ref, self.anchor[b]))
                self.add(ref, block_id, f"no net of its own to a block; {self.said(ref, self.anchor[block_id])}")
        left = [ref for ref in self.pads if ref not in self.block_of and ref not in self.fixed]
        by_sheet: Dict[str, List[str]] = {}
        for ref in left:
            by_sheet.setdefault(self.sheet.get(ref, ""), []).append(ref)
        for sheet_path in sorted(by_sheet):
            refs = sorted(by_sheet[sheet_path], key=lambda r: (-len(self.pads[r]), _number(r), r))
            block_id = self.start(refs[0], "other", "group")
            for ref in refs[1:]:
                self.add(ref, block_id, f"left over on the sheet of {refs[0]}")

    # ------------------------------------------------------------------ nets, order, corridors
    def nets_of_block(self, block_id: str) -> Tuple[List[str], List[str]]:
        inside = set(self.members[block_id])
        internal, external = [], []
        for net in sorted({net for ref in inside for net in self.nets_of(ref)}):
            holders = set(self.net_parts.get(net, {}))
            (internal if holders <= inside else external).append(net)
        return internal, external

    def tier(self, block_id: str) -> int:
        anchor = self.anchor[block_id]
        kind = self.kind[block_id]
        part_class = self.part_class(anchor)
        if kind == "mcu" and anchor == (self.classes.get("main_controller") or anchor):
            return TIER_MCU
        if kind == "bridge":
            return TIER_BRIDGE
        if kind == "converter":
            return TIER_CONVERTER
        if part_class in ("ldo", "vref") or self.role(anchor) == "regulator" or block_id.endswith("_switch"):
            return TIER_REGULATOR                     # "power parts": regulators and the switches of supply rails
        if kind == "connector":
            return TIER_CONNECTOR
        if kind == "other" and part_class not in ANCHOR_CLASSES and part_class != "unknown":
            return TIER_REST
        nets = {net for ref in self.members[block_id] for net in self.nets_of(ref)}
        if any(self.net_class.get(net) in ("clock_crystal", "diff_pair") for net in nets) and kind != "mcu":
            return TIER_CRITICAL
        if kind == "sensor":
            return TIER_SENSOR
        return TIER_IC

    def tie(self, block_id: str, placed: Set[str]) -> float:
        """How strongly a block is tied to the parts that already have a place (blocks before it, fixed parts)."""
        total = 0.0
        inside = set(self.members[block_id])
        for net in {net for ref in inside for net in self.nets_of(ref)}:
            if self.is_global(net):
                continue
            on_net = self.net_parts.get(net, {})
            pads = sum(on_net.values())
            there = sum(count for ref, count in on_net.items() if ref in placed and ref not in inside)
            if there and pads > 1:
                total += there / (pads - 1)
        return total

    def order(self) -> List[str]:
        placed = set(self.fixed)
        left = set(self.members)
        ordered: List[str] = []
        while left:
            tier = min(self.tier(block_id) for block_id in left)
            pool = [block_id for block_id in left if self.tier(block_id) == tier]
            best = min(pool, key=lambda b: (-round(self.tie(b, placed), 6), -sum(len(self.pads[r]) for r in self.members[b]),
                                            _number(self.anchor[b]), b))
            ordered.append(best)
            left.discard(best)
            placed |= set(self.members[best])
        return ordered

    def corridor_layer(self, fast: bool) -> Optional[str]:
        plan = self.layer_plan
        if not plan:
            return None
        layers = plan.get("layers") or []
        usable = [entry for entry in layers if entry.get("role") in ("signal", "mixed", "signal_no_fast")
                  and (entry.get("fast_ok", True) or not fast) and (not fast or entry.get("role") != "signal_no_fast")]
        if not usable:
            return None
        inner = [entry for entry in usable if entry["name"] not in ("F.Cu", "B.Cu")]
        # a long bus belongs on an inner signal layer next to its reference; a board without one uses the top
        return (inner or usable)[0]["name"]

    def corridors(self) -> List[dict]:
        """One corridor per bus and pair of ends. An end is a block (named by its anchor) or a fixed part that is
        in no block (an edge pad, a connector without parts of its own); the bus runs from the controller's block
        - or, when the controller is not on it, from the end with the most pads on the bus - to every other end
        it shares a net with. A bus that lies inside one block needs no corridor."""
        found: List[dict] = []
        main_block = self.block_of.get(self.classes.get("main_controller") or "")
        for bus in sorted(self.classes.get("buses") or {}):
            nets = [net for net in self.classes["buses"][bus] if net in self.net_parts]
            pads: Dict[str, int] = {}
            nets_of: Dict[str, Set[str]] = {}
            for net in nets:
                for ref, count in self.net_parts[net].items():
                    end = self.block_of.get(ref) or (ref if ref in self.fixed else None)
                    if end is None:
                        continue
                    pads[end] = pads.get(end, 0) + count
                    nets_of.setdefault(end, set()).add(net)
            if len(pads) < 2:
                continue
            source = main_block if main_block in pads else max(pads, key=lambda end: (pads[end], end in self.members, end))
            fast = any(self.net_class.get(net) in FAST_CLASSES for net in nets)
            name = lambda end: self.anchor.get(end, end)
            for target in sorted(pads, key=lambda end: (_number(name(end)), name(end))):
                shared = sorted(nets_of[source] & nets_of[target]) if target != source else []
                if not shared:
                    continue
                found.append({"bus": bus, "from": name(source), "to": name(target), "layer": self.corridor_layer(fast),
                              "width_mm": self.corridor_width(shared), "nets": shared, "fast": fast})
        return found

    def corridor_width(self, nets: Sequence[str]) -> float:
        """Tracks of the nets side by side: the widths plus a clearance between them and on both sides."""
        width, gap = 0.0, 0.0
        for net in nets:
            rule = self.rules.for_net(net)
            width += rule.track_width
            gap = max(gap, rule.clearance)
        return round(width + gap * (len(nets) + 1), 3)

    # ------------------------------------------------------------------ result
    def build(self) -> dict:
        self.anchors()
        self.local_rails()
        self.structure()
        self.bridge_capacitors()
        self.supply_capacitors()
        self.follow_the_nets()
        self.leftovers()
        # a block that holds nothing to place is no block (a connector alone, a fixed IC without movable parts)
        for block_id in [b for b, refs in self.members.items() if all(ref in self.fixed for ref in refs)]:
            for ref in self.members.pop(block_id):
                self.block_of.pop(ref, None)
            self.anchor.pop(block_id)
            self.kind.pop(block_id)
        ordered = self.order()
        blocks = []
        for position, block_id in enumerate(ordered, start=1):
            anchor = self.anchor[block_id]
            internal, external = self.nets_of_block(block_id)
            refs = self.members[block_id]
            blocks.append({"id": block_id, "anchor": anchor, "kind": self.kind[block_id],
                           "parts": [anchor] + sorted(refs[1:], key=lambda r: (prefix_of(r), _number(r), r)),
                           "sheet": self.sheet_name.get(anchor, ""), "internal_nets": internal,
                           "external_nets": external, "order": position, "fixed": anchor in self.fixed,
                           "why": {ref: self.why[ref] for ref in refs},
                           "serves": {ref: self.serves[ref] for ref in refs if ref in self.serves}})
        movable = [ref for ref, part in self.model.parts.items() if not part.fixed and ref in self.pads]
        missing = [ref for ref in movable if ref not in self.block_of]
        if missing:
            raise BlockError(f"parts without a block: {missing[:10]}")
        without_pads = sorted(ref for ref, part in self.model.parts.items()
                              if not part.fixed and not part.duplicate and ref not in self.pads)
        return {"schema": SCHEMA, "board": self.project.name, "blocks": blocks,
                "fixed": sorted(ref for ref in self.fixed if "#" not in ref),
                "order": ordered, "corridors": self.corridors(),
                "movable": len(movable), "schematic": bool(self.places),
                "layer_plan": (self.layer_plan or {}).get("source"),
                "notes": self.notes + ([f"parts without a net are in no block: {', '.join(without_pads)}"]
                                       if without_pads else [])}


def blocks(project, classes: dict, layer_plan: Optional[dict] = None, model: Optional[Model] = None) -> dict:
    """The blocks.json dict of swarm/INTERFACES.md 5.5 for a pcbx.project.Project and its classes.json dict.
    `layer_plan` (layer_plan.json) gives the corridors their layer; without one pcbx.layerplan.plan is asked."""
    if layer_plan is None:
        try:
            from .. import layerplan
            layer_plan = layerplan.plan(project, classes)
        except Exception:                          # no layer plan yet: the corridors carry no layer
            layer_plan = None
    return _Builder(project, classes, layer_plan, model).build()


def block_of(data: dict) -> Dict[str, str]:
    """{reference: block id} of a blocks.json dict."""
    return {ref: block["id"] for block in data["blocks"] for ref in block["parts"]}


def report(data: dict) -> str:
    """blocks.json for people: one paragraph per block, in the order of work."""
    lines = [f"# Blocks of {data.get('board', '')}", "",
             f"{len(data['blocks'])} blocks, {data.get('movable', 0)} parts to place, {len(data['fixed'])} fixed, "
             f"{len(data['corridors'])} corridors.", ""]
    for block in data["blocks"]:
        lines.append(f"## {block['order']}. {block['id']} ({block['kind']}{', fixed anchor' if block['fixed'] else ''}) "
                     f"{block['sheet']}")
        lines.append("")
        for ref in block["parts"]:
            lines.append(f"- {ref}: {block['why'].get(ref, '')}")
        lines.append("")
    if data["corridors"]:
        lines += ["## Corridors", "", "| bus | from | to | layer | width mm | nets |", "|---|---|---|---|---:|---|"]
        for corridor in data["corridors"]:
            lines.append(f"| {corridor['bus']} | {corridor['from']} | {corridor['to']} | {corridor['layer'] or '-'} | "
                         f"{corridor['width_mm']} | {', '.join(corridor['nets'])} |")
    return "\n".join(lines) + "\n"
