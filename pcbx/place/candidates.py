"""
pcbx.place.candidates - where a part of a block could go: legal places, scored, best first.

    plan = Plan(project, classes)                    # model + blocks + limits; nothing is moved
    plan.order("U301_buck")                          # the parts of a block in the order the placer places them
    plan.targets("C303"), plan.loops("C302")         # the rule distances and loops of a part (pcbx.place.score)
    found = around(plan, "C303")                     # Candidates: legal places round its targets, scored, best first
    found.best(5)                                    # [(x, y, rot, side), ...] five different places
    found.rank_of_present()                          # where the place the part has NOW stands among them

    survey(plan)                                     # every movable part of a board: its present place among the candidates

This is machinery for the place-route-lock loop (pcbx.place.placer, task B-502): a block is placed part by part
from these lists, routed, checked and locked before the next block is touched. Nothing here writes a board, and
no function places a whole board (hard rule HR-METHOD-01: never place everything first).

How the candidates of a part are made:

  * WHERE (`windows_of`): a part with rule distances (a capacitor at its supply pin, a crystal at the oscillator
    pins, an inductor at the switch pin, gate parts at the gate, ...) is searched round the pads it has to be
    near - a box round each of them, grown by the limit plus the size of the part. A part without such a rule is
    searched round every pad its signal nets lead to. An anchor is searched over the whole board
    (`anchor_places`): a 1 mm grid - on a board where that grid times the pads of the anchor is more work than
    `ANCHOR_WORK_MAX`, a wider grid first and the asked grid round the places it leads to (`anchor_closer`).
  * A grid of `step` mm (0.25 by default; multiples of the step from the board origin, so that runs repeat), the
    rotations 0 / 90 / 180 / 270 degrees and the sides the plan allows. Every place is tested with
    pcbx.place.legal (`margin` 0.05 mm) - more than ten thousand places per second (CASE-014) -, the legal ones
    are scored (pcbx.place.score) and sorted: rejects last, then rules, closeness, wire length, room, nearness,
    density. More than 6 000 grid points for one part: the first pass takes a wider step. The places are
    tested and scored in pieces of `CHUNK_PAD_PLACES` places x pads (every place costs a moved copy of the
    part): the size of one operation - no place is left out for it, and no search is cut short for memory.
  * `fine` searches again on a 0.05 mm grid round the three best different places; `seeds` adds places of the
    caller's (where the part stands now, for a nudge); when no place in the windows is legal they are widened
    (`grow`): a place over the limit is better than none, and its score says so.

Which pin a decoupling capacitor goes to is decided here, not in blocks.json: of the supply pins of the ICs of its
block on its rail the ones that have no capacitor within the limit yet (`Plan.holders`, `Plan.unserved`), so the
capacitors spread over the pins - the judge (check E4) asks every supply input pin for a capacitor of 1 uF or
less within 1.0 mm. Supply input pins are KiCad's power_in pins: from the netlist when the plan has it, else
from the pads of the board file, else the pins the classifier lists.
"""
from __future__ import annotations

import math
import re
from typing import Dict, Iterable, List, Optional, Sequence, Set, Tuple

import numpy as np
from shapely.ops import unary_union

from . import score as score_module
from . import planes
from .blocks import blocks as make_blocks
from .model import Model
from .score import Job, Limits, Loop, Scores, Target

STEP_MM = 0.25
FINE_STEP_MM = 0.05
MARGIN_MM = 0.05                       # room added to every clearance for a place pcbx chooses
ROTATIONS = (0.0, 90.0, 180.0, -90.0)
LOOSE_REACH_MM = 2.0                   # how far round a pad a part without a rule distance is searched
POINTS_MAX = 6000                      # grid points of the first pass per part; more: the step is doubled (CASE-014)
# Bounds of one search, measured on video_4layer (312 x 107 mm, U11: 160 pads) on 2026-12-01: legality and scoring
# cost about 12 us per pad and place - every place is a moved copy of the part's copper, courtyards and holes. The
# 1 mm grid of that board for U11 is 133 000 places: 250 s for the whole-board pass of ONE anchor, in a row that has
# 7 200 s for all its blocks and their routing. The bound is one of WORK - places x pads, a count (D-034) - and stands
# for that TIME. MEMORY IS NO ARGUMENT FOR IT (D-004, task A-010): the places are tested in pieces, so a search holds
# one piece at a time however many places it has (the first run of that row, before the pieces, held them all and
# was stopped at 8 GB). Both numbers are ASSUMED, none is tuned to a board.
CHUNK_PAD_PLACES = 40000               # places x pads that ONE numpy operation tests and scores: every place is tested
#                                        whatever this number is - it bounds no work and changes no result
CHUNK_MIN = 64                         # ... and at least this many places in a piece
ANCHOR_WORK_MAX = 300000               # grid points x pads of the whole-board pass for an anchor: a bound of its work
#                                        (about 15 s for the four rotations), never of memory; more: the step is
#                                        doubled, `anchor_closer` refines
GROW_MM = (2.0, 4.0, 8.0)              # how far the windows are widened when they hold no legal place
SMALL_CAP_MAX_F = 1e-6                 # a capacitor of 1 uF or less decouples a pin; above it is a bulk capacitor (ACCEPTANCE E4)
APART_MM = 0.5                         # two candidates nearer than this (same side) are one place, the better one counts
NEAR_MM = 0.5                          # a candidate this near to a given place "is" that place (survey)
POWER_PIN_TYPES = ("power_in", "power_out")
# the classes of parts that have supply pins a capacitor is judged at (pcbx/checker/context.py IC_CLASSES)
IC_CLASSES = frozenset({"mcu", "ldo", "buck", "vref", "opamp", "comparator", "rf_module", "transceiver", "memory",
                        "logic", "sensor", "driver", "gate_driver", "current_sense_amp", "oscillator", "optocoupler"})
REGULATOR_CLASSES = frozenset({"ldo", "buck", "vref"})
UNITS = {"p": 1e-12, "n": 1e-9, "u": 1e-6, "\u00b5": 1e-6, "\u03bc": 1e-6, "m": 1e-3, "": 1.0}


def farads(text: str) -> Optional[float]:
    """'100n', '4.7uF', '4u7', '0.1 uF / 16V', '10µ' -> farads; None when the text gives no capacitance."""
    text = (text or "").strip()
    match = re.match(r"^\s*(\d+)([pnu\u00b5\u03bcm])(\d+)", text)                    # 4u7
    if match:
        return float(f"{match.group(1)}.{match.group(3)}") * UNITS[match.group(2)]
    match = re.match(r"^\s*(\d*\.?\d+)\s*([pnu\u00b5\u03bcm])[fF]?\b", text)
    if match:
        return float(match.group(1)) * UNITS[match.group(2)]
    match = re.match(r"^\s*(\d*\.?\d+)\s*[fF]\b", text)
    if match:
        return float(match.group(1))
    return None


class Plan:
    """What the placer knows before it moves a part: the placement model, the classes, the blocks, the limits."""

    def __init__(self, project, classes: dict, blocks: Optional[dict] = None, model: Optional[Model] = None,
                 layer_plan: Optional[dict] = None, limits: Optional[Limits] = None, sides: Optional[Sequence[str]] = None,
                 netlist=None):
        """`netlist`: pcbx.netlist.load(project) - its pin types (power_in ...) say which pins of an IC are supply
        inputs; without it the pin types of the board file are used, and where there are none every pin on a rail."""
        self.project, self.classes = project, classes or {}
        self.netlist = netlist
        self.model = model if model is not None else Model.open(project, classes=self.classes)
        self.board = self.model.board
        self.blocks = blocks if blocks is not None else make_blocks(project, self.classes, layer_plan=layer_plan,
                                                                    model=self.model)
        self.block = {block["id"]: block for block in self.blocks["blocks"]}
        self.block_of = {ref: block["id"] for block in self.blocks["blocks"] for ref in block["parts"]}
        if limits is None:
            from .. import classify
            limits = Limits.load(classify.user_file(project)[0])
        self.limits = limits
        self.net_class = {net: entry.get("class", "") for net, entry in (self.classes.get("nets") or {}).items()
                          if isinstance(entry, dict)}
        self.net_weight = {net: self.limits.wire.get(kind, 1.0) for net, kind in self.net_class.items()}
        self.ground = set(self.classes.get("ground_nets") or []) | {n for n, k in self.net_class.items() if k == "gnd"}
        # the sides parts may take: both when the board as given has parts on both, else the front
        self.sides = tuple(sides) if sides else (("F", "B") if any(fp.side == "B" for fp in self.board.footprints)
                                                 else ("F",))
        self._targets: Dict[str, List[Target]] = {}
        self._loops: Dict[str, List[Loop]] = {}
        self._net_parts: Optional[Dict[str, Dict[str, int]]] = None
        self._placed_key = None
        self._placed: Set[str] = set()
        self._structure()
        # where a starved thermal relief is an error (pcbx.place.thermal): the pads a rule distance ties to a pad of
        # their own net are joined by a track of their own and are not judged - told here, once, for every user of a plan
        thermal = getattr(self.model, "thermal", None)
        if thermal is not None:
            thermal.tie(self.tied_pads(thermal.nets))

    def tied_pads(self, nets: Iterable[str]) -> Set[Tuple[str, str]]:
        """{(ref, pad number)}: the pads on `nets` that a rule distance of the placement ties to a pad of their own net
        on another part - BOTH ends: the supply pad of a capacitor and the supply pins it may stand at, the legs of a
        crystal and its pins, a switch node ... (pcbx.place.thermal.Thermal.tie says why those are not judged)."""
        nets, parts = set(nets), self.model.parts
        tied: Set[Tuple[str, str]] = set()
        for ref, part in parts.items():
            if part.fixed or part.duplicate:
                continue
            pairs = []                                     # (pad numbers of the part, the other part, its pad numbers)
            for target in self.targets(ref):
                pairs += [(target.pads, other, numbers) for other, numbers in target.everything()]
            block = self.block.get(self.block_of.get(ref, ""))
            serves = (block or {}).get("serves", {}).get(ref)
            if serves is not None:
                rail = serves["net"]
                pairs += [(self.pads_on(ref, rail), holder, self.pads_on(holder, rail)) for holder in self.holders(ref)]
            net_of = {str(pad.number): pad.net for pad in part.fp.pads}
            for numbers, other, there in pairs:
                if other not in parts:
                    continue
                their = {str(pad.number): pad.net for pad in parts[other].fp.pads}
                for number in numbers:
                    net = net_of.get(str(number))
                    if not net or net not in nets:
                        continue
                    same = {(other, str(pin)) for pin in there if their.get(str(pin)) == net}
                    if same:
                        tied.add((ref, str(number)))
                        tied |= same
        return tied

    # ------------------------------------------------------------------ what the classifier found, by part
    def _structure(self) -> None:
        classes = self.classes
        self.crystal_of = {entry.get("ref"): entry for entry in classes.get("crystals") or []}
        self.load_cap_of = {cap: entry for entry in classes.get("crystals") or [] for cap in entry.get("load_caps") or []}
        self.converter_of_ic = {entry.get("ic"): entry for entry in classes.get("converters") or []}
        self.converter_of_inductor = {entry.get("inductor"): entry for entry in classes.get("converters") or []
                                      if entry.get("inductor")}
        self.bridge_role: Dict[str, Tuple[dict, str]] = {}
        for entry in classes.get("half_bridges") or []:
            for key in ("high", "low", "shunt"):
                if entry.get(key):
                    self.bridge_role[entry[key]] = (entry, key)
            for key, role in (("pulldowns", "pulldown"), ("gate_resistors", "gate"), ("snubbers", "snubber")):
                for ref in entry.get(key) or []:
                    self.bridge_role.setdefault(ref, (entry, role))
        self.bridge_caps = {cap: entry.get("high") for entry in classes.get("half_bridges") or []
                            for cap in entry.get("caps") or []}
        self.listed_pins = {(entry.get("ic"), str(entry.get("pin"))) for entry in classes.get("decoupling") or []}
        self.listed_cap = {entry.get("cap"): entry for entry in classes.get("decoupling") or []}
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
        # the noisy items of check E6 (HR-SI-05): switch nodes, inductors of converters, USB and video copper
        self.noisy_nets: List[Tuple[str, Set[str]]] = [(f"switch node {net}", {net}) for net, kind in
                                                       sorted(self.net_class.items()) if kind == "switch_node"]
        if usb:
            self.noisy_nets.append(("USB copper", usb))
        if video:
            self.noisy_nets.append(("video copper", video))
        self.noisy_inductors = {ref for ref in self.converter_of_inductor if ref in self.model.parts}
        self.sensitive = {ref for ref, entry in (classes.get("parts") or {}).items()
                          if entry.get("sensitive") and ref in self.model.parts}
        # the switching parts of check E19: converter ICs, their inductors, output capacitors above 1 uF and
        # capacitors on a switch node
        self.switching: Set[str] = set()
        switch_nets = set()
        for entry in classes.get("converters") or []:
            self.switching.update(ref for ref in (entry.get("ic"), entry.get("inductor")) if ref in self.model.parts)
            if entry.get("switch_net"):
                switch_nets.add(entry["switch_net"])
            listed = {str(ref) for ref in entry.get("output_caps") or []}
            for ref in entry.get("output_cap_candidates") or sorted(listed):
                if ref not in self.model.parts:
                    continue
                value = farads(self.model.parts[ref].fp.value)
                if (value is not None and value > SMALL_CAP_MAX_F) or (value is None and ref in listed):
                    self.switching.add(ref)
        for ref, part in self.model.parts.items():
            if self.part_class(ref) == "capacitor" and any(pad.net in switch_nets for pad in part.fp.pads):
                self.switching.add(ref)
        controller = classes.get("main_controller")
        self.controller = controller if controller in self.model.parts else None
        # the parts the owner keeps free space round (score "room"): the main controller and the connectors
        self.keep_free: Set[str] = {ref for ref, part in self.model.parts.items()
                                    if part.kind == "connector" or self.part_class(ref) == "connector"}
        if self.controller:
            self.keep_free.add(self.controller)

    def part_class(self, ref: str) -> str:
        return (self.classes.get("parts") or {}).get(ref, {}).get("class") or "unknown"

    def role(self, ref: str) -> str:
        return (self.classes.get("parts") or {}).get(ref, {}).get("role") or ""

    def kind(self, ref: str) -> str:
        """The kind of a part for the order of work and for reports."""
        block = self.block.get(self.block_of.get(ref, ""))
        if block is not None and block["anchor"] == ref:
            return "anchor"
        part_class, role = self.part_class(ref), self.role(ref)
        if ref in self.crystal_of:
            return "crystal"
        if ref in self.load_cap_of:
            return "load_cap"
        if ref in self.converter_of_inductor:
            return "inductor"
        if ref in self.bridge_role:
            return {"high": "fet", "low": "fet", "shunt": "shunt", "gate": "gate_part", "pulldown": "gate_part",
                    "snubber": "snubber"}[self.bridge_role[ref][1]]
        if part_class == "capacitor":
            value = farads(self.model.parts[ref].fp.value)
            serves = (block or {}).get("serves", {}).get(ref)
            if ref in self.bridge_caps and block is not None and self.bridge_caps[ref] in block["parts"]:
                return "bridge_cap"                          # across a half bridge of its block: the commutation loop
            if serves is None:
                return "capacitor"
            if value is not None:
                return "decoupling" if value <= SMALL_CAP_MAX_F else "bulk"
            return "bulk" if role in ("bulk", "input_cap", "output_cap") else "decoupling"
        if part_class in ("mosfet", "bjt"):
            return "transistor"
        if len(self.model.parts[ref].fp.pads) > 3 and part_class not in ("resistor", "capacitor", "led", "diode"):
            return "ic"
        return part_class if part_class in ("resistor", "diode", "led", "inductor", "ferrite_bead", "fuse") else "other"

    def order(self, block_id: str) -> List[str]:
        """The parts of a block in the order the placer places them: the anchor; the other large parts (ICs of
        the block, FETs, inductor: they need the room at their pins first); the crystal; capacitors with a
        1.0 mm rule and the capacitor across a half bridge; bulk capacitors; gate parts, snubbers, shunts; then
        the rest, parts with more pins first."""
        block = self.block[block_id]
        rank = {"anchor": 0, "ic": 1, "fet": 1, "inductor": 1, "transistor": 1, "crystal": 2, "decoupling": 3,
                "load_cap": 3, "bridge_cap": 3, "bulk": 4, "gate_part": 5, "snubber": 5, "shunt": 5}

        def key(ref):
            fp = self.model.parts[ref].fp
            number = re.search(r"(\d+)", ref)
            return (rank.get(self.kind(ref), 6), -len(fp.pads), int(number.group(1)) if number else 0, ref)
        return sorted(block["parts"], key=key)

    # ------------------------------------------------------------------ placed parts
    def is_placed(self, ref: str) -> bool:
        return ref in self.placed()

    def placed(self) -> Set[str]:
        """Parts that have a place on the board now: placed movable parts and fixed parts on the board."""
        key = self.model._parts_key()
        if key != self._placed_key:
            self._placed = {ref for ref, part in self.model.parts.items()
                            if self.model.is_placed(ref) or (part.fixed and part.on_board)}
            self._placed_key = key
        return self._placed

    def pads_on(self, ref: str, net: str) -> List[str]:
        part = self.model.parts.get(ref)
        if part is None or not net:
            return []
        return sorted({pad.number for pad in part.fp.pads if pad.net == net})

    def signal_pads(self, ref: str) -> Dict[str, List[str]]:
        """{net: pad numbers} of the nets of a part that are neither ground nor a supply rail."""
        out: Dict[str, List[str]] = {}
        for pad in self.model.parts[ref].fp.pads:
            if pad.net and pad.net not in self.ground and self.net_class.get(pad.net) not in ("gnd", "power_rail"):
                out.setdefault(pad.net, []).append(pad.number)
        return out

    def links(self, ref: str) -> Dict[str, Tuple[List[str], List[str]]]:
        """{signal net: (pad numbers of the part, the placed parts on that net it is to be near)}: the parts of
        its own block when one of them is placed (a block stays together), else every placed part on the net."""
        block = self.block.get(self.block_of.get(ref, ""))
        own = set(block["parts"]) if block is not None else set()
        out: Dict[str, Tuple[List[str], List[str]]] = {}
        for net, numbers in self.signal_pads(ref).items():
            others = [other for other in self.on_net(net) if other != ref and self.is_placed(other)]
            local = [other for other in others if other in own]
            if local or others:
                out[net] = (numbers, sorted(local or others))
        if any(set(others) & own for _numbers, others in out.values()):
            # once the block has a pad to go to, nets that only lead elsewhere do not pull the part away
            out = {net: (numbers, others) for net, (numbers, others) in out.items() if set(others) & own}
        return out

    def on_net(self, net: str) -> Dict[str, int]:
        """{part: number of pads} on a net."""
        if self._net_parts is None:
            cache: Dict[str, Dict[str, int]] = {}
            for ref, part in self.model.parts.items():
                if part.duplicate:
                    continue
                for pad in part.fp.pads:
                    if pad.net:
                        cache.setdefault(pad.net, {})
                        cache[pad.net][ref] = cache[pad.net].get(ref, 0) + 1
            self._net_parts = cache
        return self._net_parts.get(net, {})

    # ------------------------------------------------------------------ rule distances of a part
    def pin_type(self, ref: str, number: str) -> str:
        """KiCad's electrical type of a pin ('power_in', 'input', 'passive', ...): the schematic's when the plan
        has the netlist, else what the pad of the board file says; '' when nobody knows."""
        if self.netlist is not None:
            found = str(self.netlist.pin(ref, number).get("type") or "")
            if found:
                return found.split("+")[0]
        part = self.model.parts.get(ref)
        for pad in (part.fp.pads if part is not None else []):
            if pad.number == str(number) and pad.pintype:
                return pad.pintype.split("+")[0]
        return ""

    def supply_pins(self, holder: str, rail: str, kinds: Sequence[str] = ("power_in",), strict: bool = False) -> List[str]:
        """The pins of a part on a rail a capacitor is judged at: KiCad's pin type power_in where pin types are
        known, else the pins the classifier lists under `decoupling`, else every pin on the rail.
        `strict`: none when the part has pin types and no pin of these kinds on the rail (a feedback input)."""
        part = self.model.parts.get(holder)
        if part is None:
            return []
        pads = [pad for pad in part.fp.pads if pad.net == rail and pad.copper_layers]
        typed = [pad for pad in pads if self.pin_type(holder, pad.number) in kinds]
        if typed:
            return sorted({pad.number for pad in typed})
        if strict and any(self.pin_type(holder, pad.number) for pad in pads):
            return []
        listed = [pad for pad in pads if (holder, pad.number) in self.listed_pins]
        return sorted({pad.number for pad in (listed or pads)})

    def is_holder(self, ref: str, rail: str) -> bool:
        """An IC with a supply pin on the rail: a part a decoupling capacitor of the rail can belong to."""
        part = self.model.parts.get(ref)
        if part is None:
            return False
        part_class = self.part_class(ref)
        if part_class not in IC_CLASSES and not (part_class == "unknown" and len(part.fp.pads) > 3):
            return False
        pads = [pad for pad in part.fp.pads if pad.net == rail and pad.copper_layers]
        if not pads:
            return False
        types = {self.pin_type(ref, pad.number) for pad in part.fp.pads} - {""}
        return not types or any(self.pin_type(ref, pad.number) in POWER_PIN_TYPES for pad in pads)

    def holders(self, ref: str) -> List[str]:
        """The parts a supply capacitor may stand at, the named one first: the part the classifier pairs it with
        (classes.json `decoupling`) when that is in its block, the part its block names (`serves`), then the other
        ICs of its block with a supply pin on the rail. A capacitor of a regulator (input, output) stays at the
        regulator. Measured on the 18 human layouts: the named part alone is where the designer put the capacitor
        for 247 of 321 capacitors (classifier: 199 of 266); the part is in the capacitor's block for 265 of 321."""
        block = self.block.get(self.block_of.get(ref, ""))
        serves = (block or {}).get("serves", {}).get(ref)
        if serves is None:
            return []
        rail = serves["net"]
        named = []
        listed = self.listed_cap.get(ref)
        if listed and listed.get("net") == rail and self.block_of.get(listed.get("ic")) == block["id"] \
                and self.pads_on(listed["ic"], rail):
            named.append(listed["ic"])
        if serves["at"] not in named:
            named.append(serves["at"])
        if self.part_class(named[0]) in REGULATOR_CLASSES or self.role(ref) in ("input_cap", "output_cap"):
            return named[:1]
        return named + [other for other in block["parts"] if other not in named and other != ref
                        and self.is_holder(other, rail)]

    def unserved(self, holders: Sequence[str], rail: str, without: str, limit: float,
                 value: Optional[float] = None, fallbacks: bool = True) -> List[Tuple[str, List[str]]]:
        """[(holder, pins)]: the supply pins on `rail` that have no capacitor of 1 uF or less (other than
        `without`) within `limit` yet. When every supply input has one: the other power pins of the holders on the
        rail that have none (the output of a regulator inside an IC: where a spare capacitor belongs before it
        doubles up); then the pins without a capacitor of this `value`; when they all have that too: every pin.
        A holder that has no place yet counts with all its pins. `fallbacks=False`: the supply inputs without a
        capacitor only - none means every one of them is served."""
        pins = [(holder, self.supply_pins(holder, rail)) for holder in dict.fromkeys(holders)]
        pins = [(holder, numbers) for holder, numbers in pins if numbers]
        small, same = [], []
        for other in self.on_net(rail):
            if other == without or self.part_class(other) != "capacitor" or not self.is_placed(other):
                continue
            farad = farads(self.model.parts[other].fp.value)
            if farad is not None and farad > SMALL_CAP_MAX_F:
                continue
            copper = [pad.polygon() for pad in self.model.parts[other].fp.pads if pad.net == rail and pad.copper_layers]
            small.extend(copper)
            if value is not None and farad is not None and abs(farad - value) <= 1e-3 * value:
                same.extend(copper)

        def open_pins(asked, caps) -> List[Tuple[str, List[str]]]:
            if not caps:
                return asked
            there = unary_union(caps)
            out = []
            for holder, numbers in asked:
                part = self.model.parts[holder]
                if not self.is_placed(holder):
                    out.append((holder, numbers))
                    continue
                wanted = set(numbers)
                free = sorted({pad.number for pad in part.fp.pads if pad.number in wanted and pad.net == rail
                               and pad.copper_layers and pad.polygon().distance(there) > limit + 1e-9})
                if free:
                    out.append((holder, free))
            return out

        found = open_pins(pins, small)
        if found or not fallbacks:
            return found
        others = [(holder, [number for number in self.supply_pins(holder, rail, POWER_PIN_TYPES, strict=True)
                            if number not in numbers]) for holder, numbers in pins]
        others = [(holder, numbers) for holder, numbers in others if numbers]
        found = open_pins(others, small) if others else []
        if found:
            return found
        return (open_pins(pins, same) if value is not None else []) or pins

    def is_spare(self, ref: str) -> bool:
        """A decoupling capacitor that no supply input needs: every supply input pin of the ICs it may stand at
        has another capacitor within the limit (more capacitors than pins). Check E4 asks nothing of it."""
        block = self.block.get(self.block_of.get(ref, ""))
        serves = (block or {}).get("serves", {}).get(ref)
        if serves is None or self.kind(ref) != "decoupling":
            return False
        holders = self.holders(ref)
        return bool(holders) and not self.unserved(holders, serves["net"], ref, self.limits.decoupling_mm, fallbacks=False)

    def targets(self, ref: str) -> List[Target]:
        """The rule distances of a part (see pcbx.place.score). The pins a decoupling capacitor may take depend on
        what is already placed, so capacitor targets are made anew each time."""
        if ref in self._targets:
            return self._targets[ref] + self._capacitor_targets(ref)
        limits, weights = self.limits, self.limits.weights
        out: List[Target] = []
        if ref in self.crystal_of:
            entry = self.crystal_of[ref]
            for net in entry.get("nets") or []:
                own, there = self.pads_on(ref, net), self.pads_on(entry.get("ic") or "", net)
                if own and there:
                    out.append(Target("crystal_leg", own, entry["ic"], there, limits.crystal_leg_mm,
                                      weights.get("crystal_leg_over_limit_per_mm", 15.0), metric="manhattan", net=net,
                                      source="preferences.yaml placement.distances_mm.crystal_leg_max (check E5 a)"))
        if ref in self.load_cap_of:
            entry = self.load_cap_of[ref]
            for net in entry.get("nets") or []:
                own, there = self.pads_on(ref, net), self.pads_on(entry.get("ref") or "", net)
                if own and there:
                    out.append(Target("load_cap", own, entry["ref"], there, limits.load_cap_mm,
                                      weights.get("crystal_leg_over_limit_per_mm", 15.0), net=net,
                                      source="preferences.yaml placement.distances_mm.crystal_load_cap_to_crystal_max (E5 c)"))
        if ref in self.converter_of_inductor:
            entry = self.converter_of_inductor[ref]
            net = entry.get("switch_net") or ""
            own, there = self.pads_on(ref, net), self.pads_on(entry.get("ic") or "", net)
            if own and there:
                out.append(Target("switch_node", own, entry["ic"], there, limits.switch_node_mm,
                                  weights.get("switch_node_over_limit_per_mm", 15.0), metric="manhattan", net=net,
                                  source="preferences.yaml placement.distances_mm.buck_switch_node_max (E7 a)"))
        if ref in self.bridge_role:
            out.extend(self._bridge_targets(ref))
        self._targets[ref] = out
        return out + self._capacitor_targets(ref)

    def _bridge_targets(self, ref: str) -> List[Target]:
        limits, weights = self.limits, self.limits.weights
        entry, role = self.bridge_role[ref]
        gate_weight = weights.get(score_module.ASSUMED_GATE_WEIGHT, 15.0)
        connected = [pad.number for pad in self.model.parts[ref].fp.pads if pad.net]
        nets = {pad.net for pad in self.model.parts[ref].fp.pads if pad.net}
        gates = []                                         # (FET, its gate pads, the gate net)
        for side_name in ("high", "low"):
            fet, gate_net = entry.get(side_name), (entry.get("gate_nets") or {}).get(side_name)
            if fet and gate_net and self.pads_on(fet, gate_net):
                gates.append((fet, self.pads_on(fet, gate_net), gate_net))
        out: List[Target] = []
        if role == "low" and entry.get("high"):
            net = entry.get("switch_net") or ""
            own, there = self.pads_on(ref, net), self.pads_on(entry["high"], net)
            if own and there:               # the two FETs of a bridge share the phase node: as near as a switch node
                out.append(Target("bridge_node", own, entry["high"], there, limits.switch_node_mm, gate_weight, net=net,
                                  source="ASSUMED: the limit of a converter switch node (3.0 mm) for the phase node"))
        elif role == "pulldown" and gates:
            # as check E17 links them: the FET whose gate net the resistor is on, or reaches through a gate
            # resistor; else both FETs of the bridge
            series = [{pad.net for pad in self.model.parts[other].fp.pads if pad.net}
                      for other in entry.get("gate_resistors") or [] if other in self.model.parts]
            linked = [(fet, pads) for fet, pads, gate_net in gates
                      if gate_net in nets or any(gate_net in found and nets & found for found in series)]
            linked = linked or [(fet, pads) for fet, pads, _net in gates]
            out.append(Target("pulldown", connected, linked[0][0], linked[0][1], limits.gate_mm, gate_weight,
                              also=linked[1:],
                              source="hard_rules.yaml HR-PWR-03 pulldown_to_gate_pad_max_mm (check E17); weight ASSUMED"))
        elif role == "gate":
            for fet, pads, gate_net in gates:
                own = self.pads_on(ref, gate_net)
                if own:
                    out.append(Target("gate", own, fet, pads, limits.gate_mm, gate_weight, net=gate_net,
                                      source="ASSUMED: a gate resistor as near to the gate as a gate-source resistor "
                                             "(HR-PWR-03 pulldown_to_gate_pad_max_mm); not judged"))
        elif role == "snubber":
            fets = [(fet, [pad.number for pad in self.model.parts[fet].fp.pads if pad.net])
                    for fet in (entry.get("high"), entry.get("low")) if fet in self.model.parts]
            if fets and connected:
                out.append(Target("snubber", connected, fets[0][0], fets[0][1], limits.snubber_mm, gate_weight,
                                  also=fets[1:],
                                  source="hard_rules.yaml HR-PWR-03 snubber_to_fet_max_mm (check E17); weight ASSUMED"))
        return out

    def _capacitor_targets(self, ref: str) -> List[Target]:
        block = self.block.get(self.block_of.get(ref, ""))
        serves = (block or {}).get("serves", {}).get(ref)
        if serves is None or ref in self.load_cap_of:
            return []
        limits, weights = self.limits, self.limits.weights
        rail = serves["net"]
        own = self.pads_on(ref, rail)
        holders = self.holders(ref)
        if not own or not holders:
            return []
        if self.kind(ref) == "bulk":
            # check E4: a capacitor above 1 uF is judged at the nearest power pin on its net - of an IC or a
            # regulator, or a pad of an inductor (the output capacitor of a converter)
            there = [(holder, self.supply_pins(holder, rail, POWER_PIN_TYPES, strict=True)) for holder in holders]
            there += [(other, self.pads_on(other, rail)) for other in (block or {}).get("parts", [])
                      if other != ref and other not in holders
                      and (other in self.converter_of_inductor or self.part_class(other) == "inductor")]
            there = [(holder, numbers) for holder, numbers in there if numbers]
            if not there:                 # no power pin and no inductor on the rail: the pins the block names
                there = [(holder, self.supply_pins(holder, rail, POWER_PIN_TYPES)) for holder in holders[:1]]
                there = [(holder, numbers) for holder, numbers in there if numbers]
            if not there:
                return []
            return [Target("bulk", own, there[0][0], there[0][1], limits.bulk_mm, weights.get("bulk_over_limit_per_mm", 8.0),
                           net=rail, also=there[1:],
                           source="preferences.yaml placement.distances_mm.bulk_cap_to_pin_max (check E4)")]
        there = self.unserved(holders, rail, ref, limits.decoupling_mm, farads(self.model.parts[ref].fp.value))
        if not there:
            return []
        return [Target("decoupling", own, there[0][0], there[0][1], limits.decoupling_mm,
                       weights.get("decoupling_over_limit_per_mm", 20.0), net=rail, also=there[1:],
                       source="preferences.yaml placement.distances_mm.decoupling_to_pin_max (check E4)")]

    def loops(self, ref: str) -> List[Loop]:
        """The loops whose area a part decides: the hot loop of a converter for its input capacitor, the
        commutation loop of a half bridge for a capacitor across it. The corners are the judges' (checks E7 b,
        E8 a)."""
        if ref in self._loops:
            return self._loops[ref]
        out: List[Loop] = []
        weights = self.limits.weights
        block = self.block.get(self.block_of.get(ref, ""))
        serves = (block or {}).get("serves", {}).get(ref)
        ground = [pad.number for pad in self.model.parts[ref].fp.pads if pad.net in self.ground]
        if serves is not None and serves["at"] in self.converter_of_ic and ground:
            entry = self.converter_of_ic[serves["at"]]
            if entry.get("vin_net") == serves["net"]:
                ic = entry["ic"]
                vin = [str(entry["vin_pin"])] if entry.get("vin_pin") else self.pads_on(ic, entry["vin_net"])
                gnd = [str(entry["gnd_pin"])] if entry.get("gnd_pin") else self.pads_on(ic, entry.get("gnd_net") or "")
                if vin and gnd:
                    out.append(Loop("hot_loop", [(ref, self.pads_on(ref, serves["net"])), (ic, vin), (ic, gnd), (ref, ground)],
                                    weights.get("hot_loop_area_per_mm2", 4.0), each_pad=True,
                                    source="preferences.yaml placement.weights.hot_loop_area_per_mm2 (check E7 b)"))
        for entry in self.classes.get("half_bridges") or []:
            if ref not in (entry.get("caps") or []) or self.block_of.get(ref) != self.block_of.get(entry.get("high")):
                continue
            high, low = entry.get("high"), entry.get("low")
            supply, switch, back = entry.get("supply_net"), entry.get("switch_net"), entry.get("return_net")
            if not (high in self.model.parts and low in self.model.parts):
                continue
            corners = [(ref, self.pads_on(ref, supply)), (high, self.pads_on(high, supply)), (high, self.pads_on(high, switch)),
                       (low, self.pads_on(low, switch)), (low, self.pads_on(low, back))]
            far = back
            shunt = entry.get("shunt")
            if shunt in self.model.parts:
                near = self.pads_on(shunt, back)
                others = [pad for pad in self.model.parts[shunt].fp.pads if pad.net and pad.net != back]
                if near and others:
                    far = others[0].net
                    corners += [(shunt, near), (shunt, self.pads_on(shunt, far))]
            corners.append((ref, self.pads_on(ref, far)))
            if all(numbers for _ref, numbers in corners):
                out.append(Loop("commutation_loop", corners, weights.get("commutation_loop_area_per_mm2", 2.0),
                                source="preferences.yaml placement.weights.commutation_loop_area_per_mm2 (check E8 a)"))
        self._loops[ref] = out
        return out

    # ------------------------------------------------------------------ what a part has to stay away from
    def _noisy_copper(self, nets: Set[str], without: str) -> list:
        """Copper of the given nets that is on the board now: pads of placed parts, tracks, vias, zone fills."""
        shapes = []
        for other, other_part in self.model.parts.items():
            if other != without and self.is_placed(other):
                shapes.extend(pad.polygon() for pad in other_part.fp.pads if pad.net in nets and pad.copper_layers)
        shapes.extend(track.shape for track in self.board.tracks if track.net in nets)
        shapes.extend(via.shape for via in self.board.vias if via.net in nets)
        for zone in self.board.copper_zones:
            if zone.net in nets:
                for layer in zone.layers:
                    shapes.append(zone.fill(layer))
        return [shape for shape in shapes if not shape.is_empty]

    def keep_apart(self, ref: str) -> List[Tuple[Optional[List[str]], object, str]]:
        """What a part has to keep its distance from (HR-SI-05, check E6): [(pads of the part - None: all of
        them -, copper to stay away from, what it is)].
        A sensitive part: each noisy item on the board now - a switch node, USB copper, video copper (pads, tracks,
        vias, fills), the pads of an inductor of a converter - unless the part is on that net itself.
        A part with pads on a noisy net and an inductor of a converter: the pads of the sensitive parts that are
        placed, unless such a part is on that net itself."""
        part = self.model.parts[ref]
        own_nets = {pad.net for pad in part.fp.pads if pad.net}
        out = []
        if ref in self.sensitive:
            for label, nets in self.noisy_nets:
                if nets & own_nets:
                    continue
                shapes = self._noisy_copper(nets, ref)
                if shapes:
                    out.append((None, unary_union(shapes), label))
            for inductor in sorted(self.noisy_inductors):
                if inductor != ref and self.is_placed(inductor):
                    shapes = [pad.polygon() for pad in self.model.parts[inductor].fp.pads if pad.copper_layers]
                    out.append((None, unary_union(shapes), f"inductor {inductor}"))
            return out
        items = [(label, nets, sorted({pad.number for pad in part.fp.pads if pad.net in nets}))
                 for label, nets in self.noisy_nets if nets & own_nets]
        if ref in self.noisy_inductors:
            items.append((f"inductor {ref}", set(), sorted({pad.number for pad in part.fp.pads})))
        for label, nets, numbers in items:
            shapes = []
            for other in sorted(self.sensitive):
                other_part = self.model.parts[other]
                if other == ref or not self.is_placed(other):
                    continue
                if {pad.net for pad in other_part.fp.pads if pad.net} & nets:
                    continue                                   # the sensitive part is on that net itself
                shapes.extend(pad.polygon() for pad in other_part.fp.pads if pad.copper_layers)
            shapes = [shape for shape in shapes if not shape.is_empty]
            if shapes and numbers:
                out.append((numbers, unary_union(shapes), label))
        return out

    def under_controller(self, ref: str) -> Optional[dict]:
        """What check E19 needs for a part: a switching part of a converter must not lie under the main controller
        on the other side. None when the check does not touch the part."""
        controller = self.controller
        if controller is None:
            return None
        if ref == controller:
            parts = [(self.model.parts[other].fp.x, self.model.parts[other].fp.y, self.model.parts[other].fp.side)
                     for other in sorted(self.switching) if other != ref and self.is_placed(other)]
            return {"mode": "controller", "parts": parts} if parts else None
        if ref not in self.switching or not self.is_placed(controller):
            return None
        fp = self.model.parts[controller].fp
        xs, ys = [pad.pos[0] for pad in fp.pads], [pad.pos[1] for pad in fp.pads]
        if not xs:
            return None
        return {"mode": "part", "box": (min(xs), min(ys), max(xs), max(ys)), "side": fp.side}


# ============================================================================================= candidates
class Candidates:
    """Legal places of one part, scored; `order` lists them best first."""

    def __init__(self, plan: Plan, ref: str, xs, ys, rots, sides, scores: Scores, tested: int, window):
        self.plan, self.ref = plan, ref
        self.xs, self.ys, self.rots, self.sides, self.scores = xs, ys, rots, sides, scores
        self.tested = tested                      # places tried, legal or not
        self.window = window
        self.step_mm: Optional[float] = None      # the grid of a whole-board search (anchor_places, anchor_closer)
        self.order = score_module.order(scores, plan.limits.tier_tolerance) if len(xs) else np.zeros(0, dtype=np.int64)

    def __len__(self) -> int:
        return len(self.xs)

    def place(self, index: int) -> Tuple[float, float, float, str]:
        return (float(self.xs[index]), float(self.ys[index]), float(self.rots[index]), str(self.sides[index]))

    def distinct(self, count: int = 1, apart: float = APART_MM, allow_reject: bool = False) -> List[int]:
        """Indexes of the best `count` different places, best first: a candidate nearer than `apart` to a better
        one on the same side is the same place. Places that break a hard rule only with `allow_reject`."""
        alive = np.ones(len(self), dtype=bool) if allow_reject else ~self.scores.reject
        position = np.empty(len(self), dtype=np.int64)
        position[self.order] = np.arange(len(self))
        out: List[int] = []
        while len(out) < count and alive.any():
            living = np.flatnonzero(alive)
            index = int(living[np.argmin(position[living])])
            out.append(index)
            near = (np.hypot(self.xs - self.xs[index], self.ys - self.ys[index]) < apart) & (self.sides == self.sides[index])
            alive &= ~near
        return out

    def best(self, count: int = 1, apart: float = APART_MM, allow_reject: bool = False) -> List[Tuple[float, float, float, str]]:
        """The best `count` different places that break no hard rule, best first: (x, y, rot, side)."""
        return [self.place(index) for index in self.distinct(count, apart, allow_reject)]

    def rank_of_present(self, top: int = 20, near: float = NEAR_MM, apart: float = APART_MM) -> dict:
        """Where the place the part has now stands among the candidates:
            "of"            candidates (legal places found)
            "better"        how many of them score better than the present place (in a tier, bins as in the sort)
            "match"         the present place is the n-th best different place (1 = the best one): the first of the
                            best `top` different places that lies within `near` mm of it on its side; None: none does
            "distance_mm"   from the best candidate to the present place
            "decided_by"    the first tier in which the best candidate is better than the present place ('' = none)
            "present" / "best"   the tiers of the two; "legal_here": the present place passes pcbx.place.legal
        """
        plan, ref = self.plan, self.ref
        fp = plan.model.part(ref).fp
        present = score_module.here(plan, ref)
        out = {"of": len(self), "better": 0, "match": None, "legal_here": bool(plan.model.legal(ref).ok),
               "present": present.tiers(0), "measured": present.measured(0), "decided_by": ""}
        if not len(self):
            return out
        usable = ~self.scores.reject
        least_wire = float(self.scores.wire[usable].min()) if usable.any() else 0.0
        tolerance = plan.limits.tier_tolerance
        mine = score_module.bins(present, tolerance, least_wire)[0]
        others = score_module.bins(self.scores, tolerance, least_wire)
        less = np.zeros(len(others), dtype=bool)
        equal = np.ones(len(others), dtype=bool)
        for column in range(others.shape[1]):                      # lexicographic "less than", vectorised
            less |= equal & (others[:, column] < mine[column])
            equal &= others[:, column] == mine[column]
        out["better"] = int(less.sum())
        first = int(self.order[0])
        out["best"] = self.scores.tiers(first)
        out["best_place"] = self.place(first)
        out["distance_mm"] = round(math.hypot(self.xs[first] - fp.x, self.ys[first] - fp.y), 3)
        for column, name in enumerate(score_module.TIERS):
            if others[first, column] != mine[column]:
                out["decided_by"] = name if others[first, column] < mine[column] else ""
                break
        for position, index in enumerate(self.distinct(top, apart, allow_reject=True), 1):
            if self.sides[index] == fp.side and math.hypot(self.xs[index] - fp.x, self.ys[index] - fp.y) <= near:
                out["match"] = position
                break
        return out


def search_box(model, ref: str) -> Tuple[float, float, float, float]:
    """The box a search 'over the whole board' covers for a part: the box of the outline - or, for a part that is
    kept in an AREA (v2, task A-102: `model.keep_in`, set by pcbx.area.place and by nobody else), the box of that
    area: outside it the part has no legal place (pcbx.place.legal, kind `area`), and a grid that is spread over
    the whole board would leave a small area only a few of its points."""
    keep_in = getattr(model, "keep_in", None)
    area = keep_in.get(ref) if keep_in else None
    if area is None:
        return tuple(model.outline.bounds)
    if area.is_empty:                                     # kept in nothing: a box without a place (never the whole board)
        x0, y0 = model.outline.bounds[:2]
        return (x0, y0, x0, y0)
    return tuple(area.bounds)


def windows_of(plan: Plan, ref: str) -> List[Tuple[float, float, float, float]]:
    """Where to look for a part: boxes round the pads its rules name; a part without rules: a box round every
    pad its signal nets lead to on the parts of its block (`Plan.links`). Empty when nothing it belongs to has
    a place yet."""
    model = plan.model
    court = model.shape(ref).courts_full
    extent = max((max(poly.bounds[2] - poly.bounds[0], poly.bounds[3] - poly.bounds[1]) for poly in court.values()),
                 default=2.0)
    boxes: List[Tuple[Tuple[float, float, float, float], float]] = []         # (bounds, reach)
    for target in plan.targets(ref):
        there, _points = score_module.pads_there(plan, target.everything())
        if there is not None:
            boxes.extend((piece.bounds, target.limit_mm) for piece in there)
    for loop in plan.loops(ref):
        for corner_ref, numbers in loop.corners:
            if corner_ref != ref:
                there, _points = score_module.pads_there(plan, [(corner_ref, numbers)])
                if there is not None:
                    boxes.extend((piece.bounds, LOOSE_REACH_MM) for piece in there)
    if not boxes:
        for net, (_numbers, others) in plan.links(ref).items():
            for other in others:
                boxes.extend((pad.polygon().bounds, LOOSE_REACH_MM) for pad in model.parts[other].fp.pads
                             if pad.net == net and pad.copper_layers)
    out = []
    outline = search_box(model, ref) if model.outline is not None else None
    for (x0, y0, x1, y1), reach in boxes:
        grow = reach + extent + 0.5
        x0, y0, x1, y1 = x0 - grow, y0 - grow, x1 + grow, y1 + grow
        if outline is not None:
            x0, y0, x1, y1 = max(x0, outline[0]), max(y0, outline[1]), min(x1, outline[2]), min(y1, outline[3])
        if x1 > x0 and y1 > y0:
            out.append((x0, y0, x1, y1))
    return out


def _grid(windows: Sequence[Tuple[float, float, float, float]], step: float) -> Tuple[np.ndarray, np.ndarray]:
    """The grid points (multiples of `step` from the board origin) that lie in one of the boxes, each once."""
    seen = set()
    for x0, y0, x1, y1 in windows:
        columns = range(math.ceil(x0 / step - 1e-9), math.floor(x1 / step + 1e-9) + 1)
        rows = range(math.ceil(y0 / step - 1e-9), math.floor(y1 / step + 1e-9) + 1)
        seen.update((column, row) for row in rows for column in columns)
    if not seen:
        return np.zeros(0), np.zeros(0)
    cells = np.array(sorted(seen, key=lambda cell: (cell[1], cell[0])), dtype=float)
    return np.round(cells[:, 0] * step, 4), np.round(cells[:, 1] * step, 4)


def _grid_size(bounds: Tuple[float, float, float, float], step: float) -> int:
    """How many points `_grid` gives for one box (counted, not built)."""
    x0, y0, x1, y1 = bounds
    columns = math.floor(x1 / step + 1e-9) - math.ceil(x0 / step - 1e-9) + 1
    rows = math.floor(y1 / step + 1e-9) - math.ceil(y0 / step - 1e-9) + 1
    return max(columns, 0) * max(rows, 0)


def _pieces(count: int, pads: int) -> List[slice]:
    """`count` places of a part with `pads` pads in pieces of at most CHUNK_PAD_PLACES places x pads - one piece
    when they are fewer, the usual case. A piece is tested and scored on its own, so the result is the same."""
    size = max(CHUNK_PAD_PLACES // max(pads, 1), CHUNK_MIN)
    return [slice(first, min(first + size, count)) for first in range(0, count, size)]


def sides_of(plan: Plan, ref: str) -> Tuple[str, ...]:
    """The sides a part may take: a through-hole part stays on its side, the others may use every allowed side.
    A part an AREA holds on one side (v2, task A-130: `model.keep_side` = {part key: side}, set by pcbx.area.place for
    the time of its passes and by nobody else) takes that side alone, where the plan allows it."""
    fp = plan.model.part(ref).fp
    if fp.through_hole:
        return (fp.side,)
    keep_side = getattr(plan.model, "keep_side", None)
    held = keep_side.get(ref) if keep_side else None
    if held is not None and held in plan.sides:
        return (held,)
    return tuple(dict.fromkeys((fp.side,) + tuple(plan.sides))) if fp.side in plan.sides else tuple(plan.sides)


def _none(plan: Plan, ref: str, tested: int, window) -> "Candidates":
    empty = np.zeros(0)
    return Candidates(plan, ref, empty, empty, empty, np.zeros(0, dtype="<U1"), Scores(0), tested, window)


def at(plan: Plan, ref: str, xs, ys, rotations: Sequence[float], sides: Sequence[str], margin: float = MARGIN_MM,
       window=None, job: Optional[Job] = None, with_room: bool = True) -> Candidates:
    """Test and score the given places for every rotation and side: the legal ones come back as Candidates.
    `with_room=False` leaves the two last tiers (room, crowd) at zero: a caller that chooses by other means."""
    model = plan.model
    xs = np.asarray(xs, dtype=float).reshape(-1)
    ys = np.asarray(ys, dtype=float).reshape(-1)
    keep_x, keep_y, keep_rot, keep_side, parts = [], [], [], [], []
    tested = 0
    seen_shapes = set()
    for side in sides:
        for rot in rotations:
            shape = model.shape(ref, rot, side)
            if (shape.rot, shape.side) in seen_shapes:
                continue
            seen_shapes.add((shape.rot, shape.side))
            tested += xs.size
            for piece in _pieces(xs.size, len(shape.pads)):
                piece_x, piece_y = xs[piece], ys[piece]
                ok = model.legal_many(ref, piece_x, piece_y, rot=shape.rot, side=shape.side, margin=margin).ok
                if not ok.any():
                    continue
                if job is None:
                    job = Job(plan, ref)
                parts.append(score_module.places(plan, ref, piece_x[ok], piece_y[ok], shape.rot, shape.side,
                                                 with_room=with_room, job=job))
                keep_x.append(piece_x[ok])
                keep_y.append(piece_y[ok])
                keep_rot.append(np.full(int(ok.sum()), shape.rot))
                keep_side.append(np.full(int(ok.sum()), shape.side))
    if not parts:
        return _none(plan, ref, tested, window)
    return Candidates(plan, ref, np.concatenate(keep_x), np.concatenate(keep_y), np.concatenate(keep_rot),
                      np.concatenate(keep_side), Scores.joined(parts), tested, window)


def around(plan: Plan, ref: str, step: float = STEP_MM, rotations: Optional[Sequence[float]] = None,
           sides: Optional[Sequence[str]] = None, margin: float = MARGIN_MM, windows=None, fine: bool = True,
           seeds: Sequence[Tuple[float, float, Optional[float], Optional[str]]] = (),
           grow: Sequence[float] = GROW_MM, with_room: bool = True) -> Candidates:
    """The legal places of a part round what it belongs to, scored, best first. `fine`: search again on a
    0.05 mm grid round the three best different places. `seeds`: places (x, y, rot, side - None: every rotation /
    allowed side) that are searched on the fine grid as well, the place itself included: where the part stands,
    for a nudge; a place a person proposes. `grow`: when no place in the windows is legal they are widened by
    these amounts, one after the other - a place over the limit is better than none, and its score says so.
    An empty result means: no legal place there (no windows and no seeds: nothing the part belongs to has a
    place yet)."""
    windows = list(windows) if windows is not None else windows_of(plan, ref)
    rotations = tuple(rotations) if rotations is not None else ROTATIONS
    sides = tuple(sides) if sides is not None else sides_of(plan, ref)
    if not windows and not seeds:
        return _none(plan, ref, 0, windows)
    job = Job(plan, ref)
    span = np.arange(-STEP_MM + FINE_STEP_MM, STEP_MM - FINE_STEP_MM / 2.0, FINE_STEP_MM)
    offsets_x, offsets_y = np.meshgrid(span, span)
    offsets_x, offsets_y = offsets_x.ravel(), offsets_y.ravel()

    def coarse(boxes) -> Candidates:
        width = step
        xs, ys = _grid(boxes, width)
        while xs.size > POINTS_MAX:                  # a part that may go to many places: a coarser first pass
            width *= 2.0
            xs, ys = _grid(boxes, width)
        return at(plan, ref, xs, ys, rotations, sides, margin, boxes, job, with_room)

    def closer(x, y, some_rotations, some_sides) -> Candidates:
        return at(plan, ref, np.round(x + offsets_x, 4), np.round(y + offsets_y, 4), some_rotations, some_sides,
                  margin, windows, job, with_room)

    found = [coarse(windows)] if windows else []
    for x, y, rot, side in seeds:
        found.append(closer(x, y, rotations if rot is None else (rot,), sides if side is None else (side,)))
    outline = search_box(plan.model, ref) if plan.model.outline is not None else None
    for extra in (grow if windows else ()):
        if any(len(entry) for entry in found):
            break
        wider = [(x0 - extra, y0 - extra, x1 + extra, y1 + extra) for x0, y0, x1, y1 in windows]
        if outline is not None:
            wider = [(max(x0, outline[0]), max(y0, outline[1]), min(x1, outline[2]), min(y1, outline[3]))
                     for x0, y0, x1, y1 in wider]
        found.insert(0, coarse(wider))
    if fine and windows and len(found[0]):
        for x, y, rot, side in found[0].best(3, allow_reject=True):
            found.append(closer(x, y, (rot,), (side,)))
    return _merged(plan, ref, found, windows)


def _merged(plan: Plan, ref: str, found: Sequence[Candidates], window) -> Candidates:
    """One list from several searches; a place that was found twice counts once."""
    tested = sum(entry.tested for entry in found)
    found = [entry for entry in found if len(entry)]
    if not found:
        return _none(plan, ref, tested, window)
    xs, ys = np.concatenate([entry.xs for entry in found]), np.concatenate([entry.ys for entry in found])
    rots, sides = np.concatenate([entry.rots for entry in found]), np.concatenate([entry.sides for entry in found])
    scores = Scores.joined([entry.scores for entry in found])
    keys = np.column_stack([np.round(xs * 1e4), np.round(ys * 1e4), np.round(rots * 10), sides == "B"]).astype(np.int64)
    _unique, first = np.unique(keys, axis=0, return_index=True)
    if len(first) < len(xs):
        keep = np.sort(first)
        xs, ys, rots, sides = xs[keep], ys[keep], rots[keep], sides[keep]
        for name in score_module.ARRAYS:
            setattr(scores, name, getattr(scores, name)[keep])
        scores.detail = {key: values[keep] for key, values in scores.detail.items()}
    return Candidates(plan, ref, xs, ys, rots, sides, scores, tested, window)


def _flush(plan: Plan, ref: str, xs, ys, rotations: Sequence[float], sides: Sequence[str], margin: float, window,
           job: Optional[Job] = None) -> List[Candidates]:
    """B-509 (pcbx.place.planes; nothing while the switch L-725 is off): for a part that carries a rule area of its
    own which allows no copper pour, the places at which that area lies flush in the gap the planes of the board
    leave - the grid places at which it lies partly on a plane, pushed off it. They are off the grid, and tested
    and scored like the grid's places."""
    model = plan.model
    if not planes.protected(model):
        return []
    out, seen = [], set()
    for side in sides:
        for rot in rotations:
            shape = model.shape(ref, rot, side)
            if (shape.rot, shape.side) in seen:
                continue
            seen.add((shape.rot, shape.side))
            more_x, more_y = planes.flush(model, shape, xs, ys)
            if more_x.size:
                out.append(at(plan, ref, more_x, more_y, (shape.rot,), (shape.side,), margin, window, job))
    return [entry for entry in out if len(entry)]


def anchor_step(plan: Plan, block_id: str, step: float = 1.0, work_max: Optional[float] = None) -> float:
    """The grid `anchor_places` searches for the anchor of a block: `step`, doubled until the grid points of the
    board's box times the pads of the anchor are no more than `work_max` (ANCHOR_WORK_MAX)."""
    outline = plan.model.outline
    if outline is None:
        return step
    work_max = ANCHOR_WORK_MAX if work_max is None else work_max
    anchor = plan.block[block_id]["anchor"]
    pads = max(len(plan.model.part(anchor).fp.pads), 1)
    bounds = search_box(plan.model, anchor)
    width = step
    while _grid_size(bounds, width) * pads > work_max and _grid_size(bounds, width) > 1:
        width *= 2.0
    return width


def anchor_places(plan: Plan, block_id: str, step: float = 1.0, rotations: Optional[Sequence[float]] = None,
                  sides: Optional[Sequence[str]] = None, margin: float = MARGIN_MM,
                  work_max: Optional[float] = None) -> Candidates:
    """The legal places of the anchor of a block over the whole board (a 1 mm grid by default), scored.
    The search is bounded: where the grid points times the pads of the anchor are more than `work_max`
    (ANCHOR_WORK_MAX) the step is doubled until they are not (`anchor_step`). `step_mm` of the result is the
    step that was searched; `anchor_closer` gives the asked grid round the places a caller chooses from it."""
    anchor = plan.block[block_id]["anchor"]
    outline = plan.model.outline
    if outline is None:
        return around(plan, anchor, step=step, rotations=rotations, sides=sides, margin=margin, fine=False)
    fp = plan.model.part(anchor).fp
    sides = tuple(sides) if sides is not None else ((fp.side,) if fp.through_hole else tuple(plan.sides[:1]))
    width = anchor_step(plan, block_id, step, work_max)
    bounds = search_box(plan.model, anchor)              # the outline's box - or the box of the anchor's area (v2)
    xs, ys = _grid([bounds], width)
    rotations = tuple(rotations) if rotations is not None else ROTATIONS
    found = at(plan, anchor, xs, ys, rotations, sides, margin, [bounds])
    flush = _flush(plan, anchor, xs, ys, rotations, sides, margin, [bounds])               # B-509: [] while L-725 is off
    if flush:
        found = _merged(plan, anchor, [found] + flush, [bounds])
    found.step_mm = width
    return found


def anchor_closer(plan: Plan, block_id: str, places: Sequence[Tuple[float, float, float, str]], step: float,
                  reach: float, margin: float = MARGIN_MM, coarse: Optional[Candidates] = None) -> Candidates:
    """The second pass for an anchor whose whole-board search took a wider step: the grid `step` within `reach`
    of each of the given places, at the rotation and side of that place - joined with `coarse` when it is
    given (a place found twice counts once)."""
    anchor = plan.block[block_id]["anchor"]
    outline = plan.model.outline
    window = [search_box(plan.model, anchor)] if outline is not None else None
    job = Job(plan, anchor)
    span = np.arange(-reach + step, reach - step / 2.0, step)
    offsets_x, offsets_y = np.meshgrid(span, span)
    offsets_x, offsets_y = offsets_x.ravel(), offsets_y.ravel()
    found = [coarse] if coarse is not None else []
    for x, y, rot, side in places:
        near_x, near_y = np.round(x + offsets_x, 4), np.round(y + offsets_y, 4)
        found.append(at(plan, anchor, near_x, near_y, (rot,), (side,), margin, window, job))
        found += _flush(plan, anchor, near_x, near_y, (rot,), (side,), margin, window, job)    # B-509: [] while L-725 is off
    merged = _merged(plan, anchor, found, window)
    merged.step_mm = step
    return merged


# ============================================================================================= measuring
def survey(plan: Plan, refs: Optional[Iterable[str]] = None, step: float = STEP_MM, top: Sequence[int] = (1, 5, 20),
           fine: bool = True, margin: float = 0.0) -> dict:
    """For every movable part of the blocks that is placed (or the named ones): make its candidates with
    everything else where it is, and see where its present place stands among them. On a human layout this
    measures the scoring against the designer:

        {"parts": [one row per part], "by_kind": {kind: {"parts", "top_1", "top_5", "top_20", ...}}}   (see `summary`)

    The rotation the part has is added to the four standard ones, and the present place is a seed of the search
    (a dense board leaves a part no other hole than its own, and that is rarely on the grid). `margin` is 0: the
    designer's places are measured with the designer's clearances, not with the extra room pcbx gives its own.
    Anchors are left out (they are placed against the whole board). Nothing is moved."""
    rows = []
    wanted = set(refs) if refs is not None else None
    most = max(top)
    for block in plan.blocks["blocks"]:
        for ref in plan.order(block["id"]):
            part = plan.model.parts[ref]
            if ref not in survey_parts(plan) or (wanted is not None and ref not in wanted):
                continue
            kind = plan.kind(ref)
            fp = part.fp
            rotations = tuple(dict.fromkeys(ROTATIONS + (fp.rot,)))
            found = around(plan, ref, step=step, rotations=rotations, fine=fine, margin=margin,
                           seeds=[(fp.x, fp.y, None, fp.side)])
            row = {"ref": ref, "kind": kind, "block": block["id"], "tested": found.tested,
                   "targets": [target.kind for target in plan.targets(ref)] + [loop.kind for loop in plan.loops(ref)]}
            row.update(found.rank_of_present(top=most))
            rows.append(row)
    return {"board": plan.project.name, "parts": rows, "by_kind": summary(rows, top)}


def survey_parts(plan: Plan) -> List[str]:
    """The parts `survey` looks at, in its order: movable, placed, not the anchor of a block."""
    found = getattr(plan, "_survey_parts", None)
    if found is None:
        found = [ref for block in plan.blocks["blocks"] for ref in plan.order(block["id"])
                 if not plan.model.parts[ref].fixed and plan.is_placed(ref) and plan.kind(ref) != "anchor"]
        plan._survey_parts = found
    return found


def summary(rows: Sequence[dict], top: Sequence[int] = (1, 5, 20)) -> Dict[str, dict]:
    """The rows of `survey` (of one board or of many) counted per kind of part:

        parts            parts looked at
        top_N            the present place is one of the best N different places of the part
        within           parts whose present place keeps every rule distance pcbx scores (nothing over a limit,
                         no hard rule broken) - the designer followed the same rules there; a part without a
                         rule distance counts here
        within_top_N     the same count among those parts only
        over_limit       the present place is over a rule distance (pcbx finds a place that keeps it: decided by "rules")
        breaks_hard_rule the present place breaks HR-SI-05 or E19 (pcbx never offers it)
        no_candidate     no legal place found at all
        median_distance_mm   from the best candidate to the present place
    """
    by_kind: Dict[str, dict] = {}
    distances: Dict[str, list] = {}
    for row in rows:
        entry = by_kind.setdefault(row["kind"], {"parts": 0, **{f"top_{count}": 0 for count in top}, "within": 0,
                                                 **{f"within_top_{count}": 0 for count in top}, "over_limit": 0,
                                                 "breaks_hard_rule": 0, "no_candidate": 0})
        entry["parts"] += 1
        present = row["present"]
        within = not present["reject"] and present["over"] < 0.025
        entry["within"] += within
        entry["breaks_hard_rule"] += bool(present["reject"])
        entry["over_limit"] += (not present["reject"]) and not within
        if not row["of"]:
            entry["no_candidate"] += 1
            continue
        for count in top:
            hit = row["match"] is not None and row["match"] <= count
            entry[f"top_{count}"] += hit
            entry[f"within_top_{count}"] += hit and within
        distances.setdefault(row["kind"], []).append(row.get("distance_mm", 0.0))
    for kind, entry in by_kind.items():
        found = distances.get(kind) or []
        entry["median_distance_mm"] = round(float(np.median(found)), 3) if found else None
    return dict(sorted(by_kind.items()))
