"""
pcbx.checker.judge - the judge inputs the CHECKER makes itself (ACCEPTANCE.md section 5, ACCEPTANCE_NOTES.md N-001).

    results/judge/<board>/classes.json    the classifier's net classes and circuit structure, verified (K-203)
    results/judge/<board>/currents.json   the currents per net, verified (K-203)
    results/judge/<board>/planes.json     the ground plane layers of the board            -> planes_document()
    results/judge/<board>/pins.json       pin names and KiCad pin types of the schematic  -> pins_document()
    results/judge/<board>/profile.json    the manufacturing profile the board is ordered with -> profile_document()

planes.json and pins.json are measured here, with KiCad and the foundation only (no engine code):

  * pins.json - KiCad's own netlist of the root schematic (`kicad-cli sch export netlist`), pin by pin: name and
    electrical type. The checks need the type to tell a supply input pin (power_in) from an enable or feedback pin
    that merely sits on a supply net. Board files do not always carry it (H743: 223 of 716 pads). A board without
    a schematic gets the names and types its pads carry.
  * planes.json - N-001: measured once on the human original after KiCad's fill (a board without human routing: on
    its benchmark input after the fill).

classes.json and currents.json are the classifier's and the rules engine's (phase 1), taken from a run of
`python -m pcbx rules` in a process of its own - the checker imports no engine module - and then:

  * classes.json is kept as the engine wrote it (without its time stamp) and checked: every net of the board with
    two or more pads has one of the eleven classes and a reason; every part and net the structure lists exists.
  * currents.json keeps the engine's current of each net with its basis and source. The current of each PAD is
    NOT taken from the engine: the judge computes it by the rules of ACCEPTANCE_NOTES N-016, N-019e and N-022 from the
    frozen classes.json, pins.json and the part knowledge (pcbx.twin), writes the rule beside every value, and
    lists where the engine's own `pads` differ. pad_currents() below is those rules.

ONE COMMAND makes the five files of a board nobody looks at (the holdout boards get theirs from the same code,
called by the benchmark runner inside the final evaluation):

    python -m pcbx.checker.judge make <board.kicad_pcb> [--name NAME] [--out DIR]     one board
    python -m pcbx.checker.judge all [--jobs N] [--only NAME ...]                     every board of the registry
    python -m pcbx.checker.judge status                                               what results/judge/ holds

Exit codes: 0 made, 1 made with findings the coordinator has to see (they are in judge.json), 2 could not be made.
The files are written to a folder beside the target and moved over it only when all of them exist.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
import uuid
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from .. import ROOT, kicad, sexpr
from ..board import Board
from . import CheckerError, __version__, drc
from .context import Context, capacitance_f, relative, sha256_of


def provenance(path) -> Optional[str]:
    """How a judge input names a file it was made from (planes.json `measured_on`, pins.json `source`, judge.json
    `made_from` / `schematic`): the path inside the pcbx tree the file lies in - relative to pcbx.ROOT, or, for a
    file outside pcbx.ROOT, relative to its first parent folder that holds `boards/` and `knowledge/`. The final
    evaluation calls `judge make` from the SNAPSHOT of a run (pcbx.ROOT = the snapshot) for a board of
    <ES>/boards: the text must be `boards/<board>/<file>` there as well, so that the same board gives the same
    BYTES wherever the command runs (CHECKER-B, 2026-12-01 11:03: with `relative` it was the absolute path).
    A file that lies in no such tree keeps the text it was given."""
    if path is None:
        return None
    resolved = Path(path).resolve()
    try:
        return resolved.relative_to(Path(ROOT).resolve()).as_posix()
    except ValueError:
        pass
    for parent in resolved.parents:
        if (parent / "boards").is_dir() and (parent / "knowledge").is_dir():
            return resolved.relative_to(parent).as_posix()
    return str(path)


def pins_of_netlist(netlist_path) -> dict:
    """{ref: {pin: {"name", "type"}}} out of a netlist KiCad exported (format kicadsexpr)."""
    root = sexpr.load(netlist_path).root
    pins: dict = {}
    nets = root.child("nets")
    for net in nets.children("net") if nets is not None else []:
        for node in net.children("node"):
            ref, pin = node.value("ref"), node.value("pin")
            if ref is None or pin is None:
                continue
            pins.setdefault(ref, {})[str(pin)] = {"name": node.value("pinfunction") or "",
                                                  "type": node.value("pintype") or ""}
    return pins


def pins_of_board(board: Board) -> dict:
    pins: dict = {}
    for fp in board.footprints:
        for pad in fp.pads:
            if pad.pintype or pad.pinfunction:
                pins.setdefault(fp.ref, {}).setdefault(pad.number, {"name": pad.pinfunction, "type": pad.pintype})
    return pins


def pins_document(board_name: str, board_path, schematic_path=None, work_dir=None) -> dict:
    """The content of pins.json for a board: from the schematic when there is one, else from the board file."""
    board_path = Path(board_path)
    source, pins = None, {}
    if schematic_path is not None and Path(schematic_path).is_file():
        scratch = Path(work_dir) if work_dir is not None else ROOT / "tmp" / "checker" / f"pins_{uuid.uuid4().hex[:8]}"
        scratch.mkdir(parents=True, exist_ok=True)
        try:
            target = scratch / f"{board_name}.net"
            kicad.export_netlist(schematic_path, target)
            pins = pins_of_netlist(target)
            source = f"kicad-cli sch export netlist of {provenance(schematic_path)}"
        except (kicad.KiCadError, sexpr.SexprError, OSError, ValueError) as error:
            source = None
            pins = {}
            note = f"KiCad could not export the netlist ({str(error).strip().splitlines()[-1][:160]})"
        else:
            note = ""
        finally:
            if work_dir is None:
                shutil.rmtree(scratch, ignore_errors=True)
    else:
        note = "the board has no schematic"
    if not pins:
        pins = pins_of_board(Board.load(board_path))
        source = f"pads of {provenance(board_path)}" + (f" ({note})" if note else "")
    counts: dict = {}
    for entries in pins.values():
        for entry in entries.values():
            counts[entry["type"] or "?"] = counts.get(entry["type"] or "?", 0) + 1
    return {"schema": 1, "board": board_name, "source": source, "checker_version": __version__,
            "pin_types": dict(sorted(counts.items())), "pins": {ref: pins[ref] for ref in sorted(pins)}}


def planes_document(board_name: str, board_path, classes, kind: str, work_dir=None) -> dict:
    """The content of planes.json: the board is filled by KiCad (on a copy) and measured (N-001).
    kind: "human original" | "benchmark input after KiCad's fill"."""
    board_path = Path(board_path)
    result = drc.run(board_path, parity=False, refill=True, work_dir=work_dir)
    try:
        context = Context(board_path, filled_board=result["filled_board"], drc=result, classes=classes)
        document = context.planes_document(board_name, provenance(board_path), kind)
        document["measured_on_sha256"] = sha256_of(board_path)
        document["checker_version"] = __version__
        document["zones_filled"] = result.get("zones_filled")
        return document
    finally:
        if work_dir is None:
            drc.cleanup(result)


# ============================================================================================= classes and currents
ELEVEN = ("gnd", "power_rail", "high_current", "switch_node", "gate_drive", "current_sense", "analog",
          "clock_crystal", "high_speed", "diff_pair", "slow_digital")
ENGINE_TIMEOUT = 1800.0          # s: the rules stage of the largest benchmark board takes about 180 s
# pin roles of the part knowledge (pcbx.twin) that are supply or load pins of a part
POWER_ROLES = ("in", "out", "gnd", "sw", "vdd", "drain", "source", "collector", "emitter", "anode", "cathode",
               "common")
# pin names that say "supply": +3.3V, 5V, 3V3, VCC, VDDA, VSS, GND, AGND, GND_S, VIN, VOUT, VBAT, VBUS, VM, VS, V+ ...
# (old symbol libraries give such pins the type input; a signal pin is never called so)
SUPPLY_PIN_NAME = re.compile(r"^(?:[+-]?(?:\d+(?:\.\d+)?V|\d+V\d+)|[ADPE]?(?:VCC|VDD|VSS|VEE|GND)[A-Z0-9_+\-]*"
                             r"|V(?:IN|I|OUT|O|BAT|BUS|M|S|PP|\+|-)|PWR|POWER|GROUND)$", re.IGNORECASE)
VOLATILE = ("generated",)        # keys of the engine's files that change with every run: not in a frozen file
# task K-029 (D-073; K-021's verdict, CHECKER-2 2026-12-08) - the classes of CLOSED parts: no current enters or leaves the
# board through such a part and it sources none, so Kirchhoff holds at it (`closed_part_bounds`, rule 7 of pad_currents).
# The set that was measured on the floor's 46 rows. NOT closed: a connector, a test point, an antenna, a battery, a
# mechanical part, a module with its own way off the board, a part of unknown kind - and every class not named here.
# A resistor keeps V / R; a part with a typical current keeps it (it is the smaller figure wherever both apply).
CLOSED_CLASSES = frozenset({
    "capacitor", "diode", "diode_dual", "led", "inductor", "ferrite_bead", "fuse", "jumper", "net_tie", "switch",
    "mosfet", "bjt", "ldo", "buck", "boost", "converter", "regulator", "protection", "optocoupler", "gate_driver",
    "driver", "potentiometer", "resistor_network", "crystal", "transceiver"})
_knowledge: Optional[dict] = None


def now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def part_knowledge() -> dict:
    """What the part knowledge (pcbx/twin/models/parts.yaml) says about supply currents:
    {"class_amps": {class: amps} - classes with `i_typ_class_a`: the parts that pass no load current, each with
                   the ASSUMED typical current of the class (N-016 point 3),
     "class_source": {class: text}, "part_amps": {match pattern of a part entry: amps} - typical current of a
                   specific part (`i_typ_a` of its own entry)}."""
    global _knowledge
    if _knowledge is None:
        import yaml
        from .. import twin
        with open(twin.PARTS_YAML, "r", encoding="utf-8") as handle:
            data = yaml.safe_load(handle)
        class_amps, class_source = {}, {}
        for name, entry in (data.get("classes") or {}).items():
            params = (entry or {}).get("params") or {}
            if "i_typ_class_a" in params:
                class_amps[name] = float(params["i_typ_class_a"])
                class_source[name] = str(params.get("i_typ_class_source") or "")
        part_amps = {}
        for entry in data.get("parts") or []:
            params = entry.get("params") or {}
            if entry.get("match") and isinstance(params.get("i_typ_a"), (int, float)) and params["i_typ_a"] > 0:
                part_amps[str(entry["match"])] = float(params["i_typ_a"])
        _knowledge = {"class_amps": class_amps, "class_source": class_source, "part_amps": part_amps,
                      "sha256": sha256_of(twin.PARTS_YAML), "file": relative(twin.PARTS_YAML)}
    return _knowledge


def twin_records(board_path) -> dict:
    """{ref: the record of pcbx.twin for the part}: class, value, ohms / farads, the part entry it matched."""
    from .. import twin
    try:
        _components, result = twin.load_components(board_path)
    except Exception as error:                       # noqa: BLE001 - a board the twin cannot read has no records
        raise CheckerError(f"the part knowledge could not read {Path(board_path).name}: "
                           f"{type(error).__name__}: {str(error)[:200]}") from error
    return result.get("components") or {}


def _three_digits(value: float) -> float:
    if value == 0:
        return 0.0
    import math
    return round(value, max(3 - int(math.floor(math.log10(abs(value)))) - 1, 0))


def closed_part_bounds(parts: dict, board_nets: dict, nets: dict) -> Dict[str, Dict[str, Tuple[float, str]]]:
    """KIRCHHOFF AT A CLOSED PART (task K-029, D-073; K-021's verdict) - THE ONE FUNCTION for the judge (`pad_currents`,
    rule 7) and for the engine (pcbx.rules.currents calls it: C-620), a pure function of plain data:

        parts        {ref: {"class", "dnp"}} - the parts with the class of the part knowledge
        board_nets   {net: [(ref, pad number), ...]} - who stands on which net (every pad once: two pads of one
                     number on a net are two entries)
        nets         {net: {"amps", "pads": {"C2.2": amps}}} - the currents; a net that is not in it has NO current, a
                     pad that is not in `pads` counts with its net's current (N-011, N-016)

    What goes into a part that has no way off the board comes out of it: a pad of a closed part (CLOSED_CLASSES - by
    its class, never by its reference letter) passes no more than the pads of its own part on its OTHER nets can pass
    together:

        bound(a pad on net N) = the sum over the part's other nets M of
                                min(the current of M, the SUM of the figures of the part's pads on M)

    The part's pads on one other net count TOGETHER (two pads of 0.3 A pass 0.6 A: their sum, not the larger) and
    never with more than that net carries. Formed only where EVERY other net of the part has a current - a net
    nobody gave a current gives no bound, never a guess. It never raises a figure and is never above the net's own
    current (the figure is not). Every bound is formed from the figures as they came, not from one another: the
    result does not depend on an order. Left out: a part that is not fitted (`dnp`), a part on one net only.

    -> {net: {"C2.2": (amps, why)}} for every pad whose figure the bound LOWERS; amps rounded to 6 digits behind
       the point - the figure both the judge's currents.json and the engine's rules.json write."""
    by_part: Dict[str, Dict[str, List[str]]] = {}
    for net, nodes in board_nets.items():
        if not net:
            continue
        for ref, number in nodes:
            by_part.setdefault(ref, {}).setdefault(net, []).append(str(number))
    found: Dict[str, Dict[str, Tuple[float, str]]] = {}
    for ref in sorted(by_part):
        part = parts.get(ref) or {}
        kind = part.get("class")
        if part.get("dnp") or kind not in CLOSED_CLASSES:
            continue
        by_net = by_part[ref]
        if len(by_net) < 2:
            continue

        def figure(net: str, number: str) -> float:
            entry = nets[net]
            return float((entry.get("pads") or {}).get(f"{ref}.{number}", entry["amps"]))

        for net in sorted(by_net):
            if net not in nets:
                continue
            others = sorted(other for other in by_net if other != net)
            if any(other not in nets for other in others):
                continue                              # a net without a current among them: no bound, never a guess
            passes = {other: min(float(nets[other]["amps"]), sum(figure(other, number) for number in by_net[other]))
                      for other in others}
            bound = round(sum(passes.values()), 6)
            why = (f"{kind} {ref} passes no more than its pads on its other nets ("
                   + ", ".join(f"{other} {round(passes[other], 6):g} A" for other in others) + ")")
            for number in by_net[net]:
                if bound < figure(net, number) - 1e-12:
                    found.setdefault(net, {})[f"{ref}.{number}"] = (bound, why)
    return found


def pad_currents(board: Board, classes: dict, currents: dict, pins: dict, records: dict) -> Tuple[dict, dict, dict]:
    """The current each pad of a net with a current can source or sink, by rule (ACCEPTANCE_NOTES N-011, N-016,
    N-019e) - nobody chooses these values:

      1. a test point                                                      0 A
      2. a pin of KiCad type input (feedback, enable, sense, strap)        0 A   (N-019e, any part)
         a pin of type output of a part that passes no load current        0 A   (N-019e)
         - unless the pin is a supply or load pin of its part: the part knowledge names it so (IN, OUT, GND, SW,
         VDD, drain ...) or its own name says supply (VCC, GND, +3.3V ...). Old symbol libraries give such pins
         the type input; N-019e is about signal pins (feedback, enable, sense, strap)
      3. a capacitor                                                       0 A, unless it is above 1 uF, an input or
         output capacitor of a converter, a DC-link capacitor of a half bridge, or of a value nobody can read
         (N-022d: what is not known counts with the net's current): the net's current
      4. a resistor                                                        the smaller of the net's current and V / R
         (V: the higher known voltage of its two nets; where neither has a known voltage above 0 V: the highest
         supply voltage of the board; none known at all: the net's current); a shunt and a 0 ohm link: the net's
         current
      5. a part that passes no load current (its class has a typical current in the part knowledge: mcu, logic,
         memory, sensor, opamp ...): the typical current of the part where the part knowledge has the part itself,
         else the ASSUMED value of its class - on every pad
      6. every other pad (connector, regulator, converter, switch, driver, FET, inductor, fuse, diode, a part of
         unknown kind): the net's current
      7. (task K-029, D-073) a pad of a CLOSED part - a capacitor, a diode, an inductor, a fuse, a FET, a regulator
         ... (CLOSED_CLASSES): no more than its part's pads on its OTHER nets pass together (`closed_part_bounds`), where
         every other net of the part has a current. Applied to the figures of rules 1 to 6, all at once: the
         ground pad of a 22 uF capacitor on a 2 A rail passes 2 A, not the 24.7 A of the ground net
    An output pin of a part that PASSES load current (the switch pin of a converter is of type output in many
    symbols) keeps the net's current: it is a load pin.

    Returns ({net: {pad: amps}} for the pads whose current is not the net's, {net: {pad: rule text}},
             {"pads", "at_net_current", "by_rule": {rule: count}, "assumed_parts": [ref]})."""
    knowledge = part_knowledge()
    class_amps, part_amps = knowledge["class_amps"], knowledge["part_amps"]
    parts = classes.get("parts") or {}
    nets = classes.get("nets") or {}
    voltage = {net: entry.get("voltage_v") for net, entry in nets.items() if isinstance(entry, dict)}
    supply = set(classes.get("supply_nets") or [])
    known = [float(voltage[net]) for net in supply if isinstance(voltage.get(net), (int, float))]
    highest = max(known) if known else None
    converter_caps, link_caps = set(), set()
    for converter in classes.get("converters") or []:
        converter_caps.update(converter.get("input_caps") or [])
        converter_caps.update(converter.get("output_caps") or [])
    for bridge in classes.get("half_bridges") or []:
        link_caps.update(bridge.get("caps") or [])
    shunts = {entry.get("ref") for entry in classes.get("shunts") or []}
    pin_table = (pins or {}).get("pins") or {}
    values: Dict[str, Dict[str, float]] = {}
    rules: Dict[str, Dict[str, str]] = {}
    by_rule: Dict[str, int] = {}
    assumed: set = set()
    total = at_net = 0

    def count(rule: str) -> None:
        by_rule[rule] = by_rule.get(rule, 0) + 1

    for net, entry in sorted((currents.get("nets") or {}).items()):
        amps = entry.get("amps") if isinstance(entry, dict) else entry
        if not isinstance(amps, (int, float)) or isinstance(amps, bool) or amps <= 0:
            continue
        amps = float(amps)
        for fp in board.footprints:
            if fp.dnp:
                continue
            for pad in fp.pads:
                if pad.net != net:
                    continue
                total += 1
                record = records.get(fp.ref) or {}
                kind = (parts.get(fp.ref) or {}).get("class") or record.get("class") or "unknown"
                role = (parts.get(fp.ref) or {}).get("role") or ""
                listed = (pin_table.get(fp.ref) or {}).get(str(pad.number)) or {}
                pin = (listed.get("type") or pad.pintype or "").split("+")[0]
                pin_name = str(listed.get("name") or pad.pinfunction or "").strip()
                no_load = kind in class_amps
                # A pin is a supply or load pin of its part whatever type its symbol gives it when the part
                # knowledge names it so (IN, OUT, GND, SW, VDD, drain ...) or when its own name says supply (VCC,
                # GND, +3.3V ...): old symbol libraries have such pins as "input"
                power_pin = (any(str(pad.number) in [str(number) for number in numbers]
                                 for role, numbers in (record.get("roles") or {}).items() if role in POWER_ROLES)
                             or bool(SUPPLY_PIN_NAME.match(pin_name)))
                if kind == "test_point":
                    value, why, rule = 0.0, "test point", "test point"
                elif pin == "input" and not power_pin:
                    value, why, rule = 0.0, "pin of type input (N-019e)", "input pin"
                elif pin == "output" and no_load and not power_pin:
                    value, why, rule = 0.0, f"pin of type output of a {kind} (N-019e)", "output pin"
                elif kind == "capacitor":
                    farads = record.get("farads")
                    if not isinstance(farads, (int, float)):
                        farads = capacitance_f(fp.value)
                    if isinstance(farads, (int, float)) and farads <= 0:
                        farads = None                 # a value of "0" names no capacitance
                    if fp.ref in converter_caps or role in ("input_cap", "output_cap"):
                        value, why, rule = amps, "input or output capacitor of a converter", "capacitor with load"
                    elif fp.ref in link_caps:
                        value, why, rule = amps, "DC-link capacitor of a half bridge", "capacitor with load"
                    elif isinstance(farads, (int, float)) and farads > 1.0e-6 * (1 + 1e-9):
                        value, why, rule = amps, f"capacitor above 1 uF ({farads * 1e6:g} uF)", "capacitor with load"
                    elif farads is None:
                        # N-022d: what is not known counts with the net's current
                        value, why, rule = amps, "capacitor, value not readable", "capacitor with load"
                    else:
                        value, why, rule = 0.0, f"capacitor of 1 uF or less ({farads * 1e6:g} uF)", "capacitor"
                elif kind == "resistor":
                    ohms = record.get("ohms")
                    if not isinstance(ohms, (int, float)):
                        from ..twin import units
                        ohms = units.parse_resistance(fp.value)[0]
                    # V: the higher voltage of its two nets. Where neither net has a voltage above 0 V that is
                    # known (a resistor from ground to a signal), the net of unknown voltage may stand at the
                    # highest supply voltage of the board
                    own = [float(voltage[p.net]) for p in fp.pads
                           if isinstance(voltage.get(p.net), (int, float)) and voltage[p.net] > 0]
                    known_all = bool(own)
                    volts = max(own) if own else highest
                    if fp.ref in shunts or role == "shunt":
                        value, why, rule = amps, "shunt", "shunt"
                    elif not isinstance(ohms, (int, float)) or volts is None:
                        value, why, rule = amps, "resistor, value or voltage not known", "resistor"
                    elif ohms <= 0:
                        value, why, rule = amps, "0 ohm link", "resistor"
                    else:
                        through = _three_digits(volts / ohms)
                        value = min(amps, through)
                        why = f"resistor: {volts:g} V / {ohms:g} ohm" + (
                            "" if known_all else " (no known voltage above 0 V: the highest supply voltage)")
                        rule = "resistor"
                elif no_load:
                    own_value = part_amps.get(str(record.get("part"))) if record.get("part") else None
                    if own_value is not None and record.get("class") == kind:
                        value, why = min(amps, own_value), f"{kind} {fp.value}: typical current of the part"
                        rule = "part without load current, own value"
                    else:
                        value = min(amps, class_amps[kind])
                        why = f"{kind} {fp.value}: ASSUMED typical current of the class"
                        rule = "part without load current, class value ASSUMED"
                        if class_amps[kind] > 0:
                            assumed.add(fp.ref)
                else:
                    value, why, rule = amps, f"{kind}: the net's current", "net current"
                count(rule)
                if abs(value - amps) <= 1e-12:
                    at_net += 1
                    continue
                values.setdefault(net, {})[pad.name] = value
                rules.setdefault(net, {})[pad.name] = why
    # 7. Kirchhoff at a closed part (K-029): from the figures of rules 1 to 6, every bound formed before one is applied
    plain_nets, plain_parts, board_nets, pads_named = {}, {}, {}, {}
    for net, entry in (currents.get("nets") or {}).items():
        amps = entry.get("amps") if isinstance(entry, dict) else entry
        if isinstance(amps, (int, float)) and not isinstance(amps, bool) and amps > 0:
            plain_nets[net] = {"amps": float(amps), "pads": dict(values.get(net, {}))}
    for fp in board.footprints:
        plain_parts[fp.ref] = {"class": (parts.get(fp.ref) or {}).get("class") or (records.get(fp.ref) or {}).get("class")
                               or "unknown", "dnp": bool(fp.dnp)}
        for pad in fp.pads:
            if pad.net:
                board_nets.setdefault(pad.net, []).append((fp.ref, pad.number))
                if not fp.dnp:
                    pads_named[(pad.net, pad.name)] = pads_named.get((pad.net, pad.name), 0) + 1
    bounded = 0
    for net, entries in sorted(closed_part_bounds(plain_parts, board_nets, plain_nets).items()):
        for pad_name, (bound, said) in sorted(entries.items()):
            was = values.get(net, {}).get(pad_name, plain_nets[net]["amps"])
            own_rule = rules.get(net, {}).get(pad_name)
            if own_rule is None:
                at_net -= pads_named.get((net, pad_name), 1)      # it stood at the net's current and had no entry
            values.setdefault(net, {})[pad_name] = bound
            rules.setdefault(net, {})[pad_name] = (
                f"{said} - Kirchhoff at a closed part (K-029); "
                f"by {'the rule `' + own_rule + '`' if own_rule else 'the net'} {was:g} A")
            bounded += pads_named.get((net, pad_name), 1)
    summary = {"pads": total, "at_net_current": at_net, "by_rule": dict(sorted(by_rule.items())),
               "assumed_parts": sorted(assumed)}
    if bounded:
        summary["bounded_at_closed_parts"] = bounded   # only where there is one: a board without keeps its bytes
    return values, rules, summary


def compare_pads(engine: dict, values: dict, board: Board) -> List[dict]:
    """Where the engine's own `pads` (currents.yaml) differ from the judge's: [{net, pad, engine, judge}]. A pad
    the engine does not list counts with the net's current there, as it does for the judge. Only pads of
    populated parts are compared: a part that is not fitted carries nothing and has no pad current in the judge
    inputs (the engine lists such pads too - that is no difference of a rule)."""
    out = []
    for net, entry in sorted((engine.get("nets") or {}).items()):
        amps = entry.get("amps") if isinstance(entry, dict) else entry
        if not isinstance(amps, (int, float)) or isinstance(amps, bool) or amps <= 0:
            continue
        theirs = (entry.get("pads") or {}) if isinstance(entry, dict) else {}
        mine = values.get(net, {})
        names = {pad.name for fp in board.footprints if not fp.dnp for pad in fp.pads if pad.net == net}
        for name in sorted(names):
            a = float(theirs[name]) if isinstance(theirs.get(name), (int, float)) else float(amps)
            b = float(mine.get(name, amps))
            a, b = min(a, float(amps)), min(b, float(amps))
            if abs(a - b) > max(1e-5, 0.011 * max(a, b)):
                out.append({"net": net, "pad": name, "engine": a, "judge": b})
    return out


def classes_checks(board: Board, classes: dict) -> dict:
    """What can be said about a classes.json without looking at the board with human eyes: every net with two or
    more pads has one of the eleven classes and a reason; what the structure names exists on the board."""
    nets = classes.get("nets") or {}
    parts = classes.get("parts") or {}
    pads = {net: len(found) for net, found in board.net_pads().items() if net}
    wanted = sorted(net for net, number in pads.items() if number >= 2)
    refs = {fp.ref for fp in board.footprints}
    missing = [net for net in wanted if net not in nets]
    bad = sorted(net for net, entry in nets.items() if not isinstance(entry, dict) or entry.get("class") not in ELEVEN)
    no_reason = sorted(net for net, entry in nets.items() if isinstance(entry, dict) and not str(entry.get("reason") or "").strip())
    named_parts, named_nets = set(), set()
    for converter in classes.get("converters") or []:
        named_parts.update(filter(None, [converter.get("ic"), converter.get("inductor")]))
        named_parts.update(converter.get("input_caps") or [])
        named_parts.update(converter.get("output_caps") or [])
        named_nets.update(filter(None, [converter.get("switch_net"), converter.get("vin_net"), converter.get("vout_net")]))
    for bridge in classes.get("half_bridges") or []:
        named_parts.update(filter(None, [bridge.get("high"), bridge.get("low")]))
        named_parts.update(bridge.get("caps") or [])
        named_nets.update(filter(None, [bridge.get("switch_net"), bridge.get("supply_net"), bridge.get("return_net")]))
    for shunt in classes.get("shunts") or []:
        named_parts.update(filter(None, [shunt.get("ref"), shunt.get("amplifier")]))
        named_nets.update(shunt.get("sense_nets") or [])
    for crystal in classes.get("crystals") or []:
        named_parts.update(filter(None, [crystal.get("ref"), crystal.get("ic")]))
        named_parts.update(crystal.get("load_caps") or [])
        named_nets.update(crystal.get("nets") or [])
    for entry in classes.get("decoupling") or []:
        named_parts.update(filter(None, [entry.get("cap"), entry.get("ic")]))
    for pair in classes.get("pairs") or []:
        named_nets.update(filter(None, [pair.get("p"), pair.get("n")]))
    for members in (classes.get("buses") or {}).values():
        named_nets.update(members or [])
    by_class: Dict[str, int] = {}
    for net in wanted:
        name = (nets.get(net) or {}).get("class")
        by_class[name or "none"] = by_class.get(name or "none", 0) + 1
    problems = []
    if missing:
        problems.append(f"{len(missing)} net(s) of the board without a class: {', '.join(missing[:5])}")
    if bad:
        problems.append(f"{len(bad)} net(s) with a class that is none of the eleven: {', '.join(bad[:5])}")
    if no_reason:
        problems.append(f"{len(no_reason)} net(s) without a reason: {', '.join(no_reason[:5])}")
    unknown_parts = sorted(ref for ref in named_parts if ref not in refs)
    unknown_nets = sorted(net for net in named_nets if net not in pads)
    if unknown_parts:
        problems.append(f"{len(unknown_parts)} part(s) named in the structure are not on the board: "
                        f"{', '.join(unknown_parts[:5])}")
    if unknown_nets:
        problems.append(f"{len(unknown_nets)} net(s) named in the structure are not on the board: "
                        f"{', '.join(unknown_nets[:5])}")
    no_part = sorted(ref for ref in refs if ref and ref not in parts)
    return {"nets_with_two_pads": len(wanted), "by_class": dict(sorted(by_class.items())),
            "parts": len(parts), "parts_of_the_board_without_an_entry": len(no_part),
            "converters": len(classes.get("converters") or []), "half_bridges": len(classes.get("half_bridges") or []),
            "shunts": len(classes.get("shunts") or []), "crystals": len(classes.get("crystals") or []),
            "decoupling": len(classes.get("decoupling") or []), "pairs": len(classes.get("pairs") or []),
            "buses": len(classes.get("buses") or {}), "ground_nets": list(classes.get("ground_nets") or []),
            "supply_nets": len(classes.get("supply_nets") or []), "problems": problems}


def engine_outputs(board_path, work_dir, timeout: float = ENGINE_TIMEOUT) -> dict:
    """classes.json and currents.yaml of the board from `python -m pcbx rules`, run as a process of its own in a
    scratch folder (the checker imports no engine module; the input project is not written to).
    -> {"classes", "currents", "seconds", "command", "classes_sha256", "currents_sha256"}"""
    import yaml
    board_path = Path(board_path)
    out = Path(work_dir) / "rules"
    if out.exists():
        shutil.rmtree(out)
    command = [sys.executable, "-m", "pcbx", "rules", str(board_path), "--out", str(out), "--no-images"]
    started = time.time()
    try:
        done = subprocess.run(command, cwd=str(ROOT), capture_output=True, text=True, timeout=timeout,
                              encoding="utf-8", errors="replace")
    except subprocess.TimeoutExpired as error:
        raise CheckerError(f"`pcbx rules` did not finish within {timeout:.0f} s on {board_path.name}") from error
    classes_path, currents_path = out / "classes.json", out / "currents.yaml"
    if done.returncode != 0 or not classes_path.is_file() or not currents_path.is_file():
        said = (done.stderr or done.stdout or "").strip().splitlines()
        raise CheckerError(f"`pcbx rules` gave no classes.json / currents.yaml for {board_path.name} "
                           f"(exit code {done.returncode}): {said[-1][:240] if said else ''}")
    classes = json.loads(classes_path.read_text(encoding="utf-8"))
    currents = yaml.safe_load(currents_path.read_text(encoding="utf-8")) or {}
    return {"classes": classes, "currents": currents, "seconds": round(time.time() - started, 1),
            "command": "python -m pcbx rules <board> --out <scratch> --no-images",
            "classes_sha256": sha256_of(classes_path), "currents_sha256": sha256_of(currents_path)}


def currents_document(board_name: str, engine: dict, values: dict, rules: dict, summary: dict) -> dict:
    """The content of currents.json: the engine's net currents (amps, basis, source, voltage) with the judge's pad
    currents and the rule behind each of them."""
    nets = {}
    for net, entry in sorted((engine.get("nets") or {}).items()):
        if not isinstance(entry, dict):
            entry = {"amps": entry}
        kept = {key: entry[key] for key in ("amps", "basis", "source", "voltage_v") if key in entry}
        if values.get(net):
            kept["pads"] = {pad: values[net][pad] for pad in sorted(values[net])}
            kept["pads_rule"] = {pad: rules[net][pad] for pad in sorted(rules[net])}
        nets[net] = kept
    document = {"schema": 1, "board": board_name,
                "what": "net currents: the rules engine's (basis and source per net). `pads`: the current a pad "
                        "can source or sink, by the judge's rules (ACCEPTANCE_NOTES N-011, N-016, N-019e); a pad "
                        "without an entry counts with the net's current",
                "default_dt_k": engine.get("default_dt_k"), "pcbx_version": engine.get("pcbx_version"),
                "user_file": engine.get("user_file"), "checker_version": __version__,
                "part_knowledge": {"file": part_knowledge()["file"], "sha256": part_knowledge()["sha256"]},
                "pads_summary": summary, "nets": nets,
                "not_estimated": engine.get("not_estimated") or []}
    return document


def profile_document(board_name: str, board_path) -> dict:
    """The content of profile.json: the manufacturing profile the board is judged under (hard rules HR-MFG-01 to
    -03: "unless the manufacturing profile in use says otherwise"). It is the owner's choice for the board, not
    the engine's: `manufacturing:` of knowledge/boards/<stem of the board file>.yaml where the owner wrote one
    (H743: jlcpcb with via_in_pad true - the board is ordered with filled and capped vias), else the default
    profile. The design minima are those of the frozen knowledge snapshot, with the owner's values laid over."""
    import yaml
    from . import limits
    profiles = limits.pref("manufacturing", "profiles")
    default = limits.pref("manufacturing", "default_profile")
    owner_file = ROOT / "knowledge" / "boards" / f"{Path(board_path).stem}.yaml"
    wanted: dict = {}
    if owner_file.is_file():
        try:
            data = yaml.safe_load(owner_file.read_text(encoding="utf-8")) or {}
        except yaml.YAMLError as error:
            raise CheckerError(f"{relative(owner_file)} is not valid YAML: {str(error)[:160]}") from error
        if isinstance(data, dict) and isinstance(data.get("manufacturing"), dict):
            wanted = dict(data["manufacturing"])
    base = str(wanted.get("profile") or default)
    if base not in profiles:
        raise CheckerError(f"{relative(owner_file)} names the manufacturing profile '{base}'; the frozen "
                           f"preferences.yaml has: {', '.join(profiles)}")
    design_min = dict(profiles[base]["design_min"])
    overrides = {key: value for key, value in wanted.items() if key != "profile" and key in design_min
                 and value != design_min[key]}
    ignored = sorted(key for key in wanted if key != "profile" and key not in design_min)
    design_min.update(overrides)
    if wanted:
        source = f"{relative(owner_file)}: manufacturing"
    else:
        source = (f"the default profile of {limits.source()}/preferences.yaml ("
                  + ("no `manufacturing:` in " + relative(owner_file) if owner_file.is_file()
                     else f"the owner wrote no knowledge/boards/{Path(board_path).stem}.yaml") + ")")
    return {"schema": 1, "board": board_name, "profile": base, "design_min": design_min, "overrides": overrides,
            "keys_not_in_the_profile": ignored, "source": source, "checker_version": __version__}


def currents_checks(engine: dict) -> List[str]:
    problems = []
    for net, entry in sorted((engine.get("nets") or {}).items()):
        if not isinstance(entry, dict):
            problems.append(f"{net}: no basis and no source")
            continue
        amps = entry.get("amps")
        if not isinstance(amps, (int, float)) or isinstance(amps, bool) or amps < 0:
            problems.append(f"{net}: amps {amps!r} is not a number")
        if not str(entry.get("basis") or "").strip() or not str(entry.get("source") or "").strip():
            problems.append(f"{net}: no basis or no source for {amps} A")
    return problems


def _write(path: Path, document: dict) -> None:
    path.write_text(json.dumps(document, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")


def make(board_path, name: Optional[str] = None, out_dir=None, keep_work: bool = False) -> dict:
    """Make the judge inputs of one board and write them to `out_dir` (default results/judge/<name>/):
    classes.json, currents.json, planes.json, pins.json, profile.json, and judge.json (how they were made, their
    sha256, what was checked, where the engine's pad currents differ). Nothing is asked of anybody: this is what runs for a
    board nobody looks at.

    board_path  the human original of the board (a board without human routing: its file as it is) - the board
                the judge inputs describe; classes and currents come from its schematic and parts, planes.json
                from its copper after KiCad's fill
    Returns the content of judge.json. Raises CheckerError when a file cannot be made; `out_dir` then keeps what
    it had."""
    from .. import holdout
    board_path = Path(board_path).resolve()
    if not board_path.is_file() or board_path.suffix.lower() != ".kicad_pcb":
        raise CheckerError(f"no board file {board_path}")
    try:
        holdout.guard(board_path)
    except PermissionError as error:
        raise CheckerError(str(error)) from error
    name = name or board_path.parent.name
    out_dir = Path(out_dir) if out_dir is not None else ROOT / "results" / "judge" / name
    work = ROOT / "tmp" / "checker" / f"judge_{uuid.uuid4().hex[:10]}"
    work.mkdir(parents=True)
    started = time.time()
    try:
        engine = engine_outputs(board_path, work)
        classes = {key: value for key, value in engine["classes"].items() if key not in VOLATILE}
        board = Board.load(board_path)
        schematic = board_path.with_suffix(".kicad_sch")
        pins = pins_document(name, board_path, schematic if schematic.is_file() else None, work_dir=work / "pins")
        records = twin_records(board_path)
        values, rules, summary = pad_currents(board, classes, engine["currents"], pins, records)
        currents = currents_document(name, engine["currents"], values, rules, summary)
        kind = "human original" if board.tracks else "benchmark input after KiCad's fill"
        planes = planes_document(name, board_path, classes, kind, work_dir=work / "planes")
        differences = compare_pads(engine["currents"], values, board)
        checks = classes_checks(board, classes)
        problems = list(checks["problems"]) + currents_checks(engine["currents"])
        profile = profile_document(name, board_path)
        staged = out_dir.parent / f"_{out_dir.name}_making_{uuid.uuid4().hex[:6]}"
        staged.mkdir(parents=True)
        try:
            documents = {"classes.json": classes, "currents.json": currents, "planes.json": planes, "pins.json": pins,
                         "profile.json": profile}
            for file_name, document in documents.items():
                _write(staged / file_name, document)
            with_current = [net for net, entry in currents["nets"].items()
                            if isinstance(entry.get("amps"), (int, float)) and entry["amps"] > 0]
            record = {
                "schema": 1, "board": name, "made": now(), "checker_version": __version__,
                "made_from": provenance(board_path), "board_sha256": sha256_of(board_path),
                "schematic": provenance(schematic) if schematic.is_file() else None,
                "files": {file_name: sha256_of(staged / file_name) for file_name in documents},
                "engine": {"command": engine["command"], "seconds": engine["seconds"],
                           "pcbx_version": engine["classes"].get("pcbx_version"),
                           "classes_json_sha256_as_written": engine["classes_sha256"],
                           "currents_yaml_sha256_as_written": engine["currents_sha256"],
                           "netlist_source": engine["classes"].get("netlist_source"),
                           "user_file": engine["classes"].get("user_file")},
                "classes": checks,
                "currents": {"nets_with_a_current": len(with_current),
                             "by_basis": _count(entry.get("basis") for entry in currents["nets"].values()),
                             "pads": summary},
                "pad_currents_where_the_engine_differs": differences[:400],
                "pad_differences": len(differences),
                "planes": {"plane_layers": planes.get("plane_layers"), "measured_on": planes.get("measured_on"),
                           "kind": planes.get("kind")},
                "pins": {"source": pins.get("source"), "parts": len(pins.get("pins") or {})},
                "profile": {"profile": profile["profile"], "overrides": profile["overrides"],
                            "source": profile["source"]},
                "problems": problems, "seconds": round(time.time() - started, 1)}
            _write(staged / "judge.json", record)
            if out_dir.exists():
                old = out_dir.parent / f"_{out_dir.name}_old_{uuid.uuid4().hex[:6]}"
                os.replace(out_dir, old)
                os.replace(staged, out_dir)
                shutil.rmtree(old, ignore_errors=True)
            else:
                out_dir.parent.mkdir(parents=True, exist_ok=True)
                os.replace(staged, out_dir)
        finally:
            shutil.rmtree(staged, ignore_errors=True)
        return record
    except (kicad.KiCadError, drc.DrcError, OSError, ValueError, KeyError) as error:
        if isinstance(error, CheckerError):
            raise
        raise CheckerError(f"the judge inputs of {name} could not be made: {type(error).__name__}: "
                           f"{str(error).strip().splitlines()[0][:300] if str(error).strip() else ''}") from error
    finally:
        if not keep_work:
            shutil.rmtree(work, ignore_errors=True)


def _count(values) -> dict:
    out: Dict[str, int] = {}
    for value in values:
        key = str(value or "none")
        out[key] = out.get(key, 0) + 1
    return dict(sorted(out.items()))


# --------------------------------------------------------------------------------------------- command line
def registry() -> List[dict]:
    data = json.loads((ROOT / "boards" / "registry.json").read_text(encoding="utf-8"))
    return data["boards"] if isinstance(data, dict) else data


def line_of(record: dict) -> str:
    """One line about a made board: counts and hashes only (never a file's content)."""
    files = record["files"]
    profile = record.get("profile") or {}
    shown = profile.get("profile", "?") + ("".join(f" {key}={value}" for key, value in (profile.get("overrides") or {}).items()))
    return (f"{record['board']:<24} classes {files['classes.json'][:12]}  currents {files['currents.json'][:12]}  "
            f"planes {files['planes.json'][:12]} {record['planes']['plane_layers']}  pins {files['pins.json'][:12]}  "
            f"profile {files.get('profile.json', '')[:12]} ({shown})  "
            f"nets with a current {record['currents']['nets_with_a_current']}  pads by rule "
            f"{record['currents']['pads']['pads'] - record['currents']['pads']['at_net_current']}/"
            f"{record['currents']['pads']['pads']}  engine differs on {record['pad_differences']}  "
            f"problems {len(record['problems'])}  {record['seconds']} s")


def cli(args=None) -> int:
    parser = argparse.ArgumentParser(prog="python -m pcbx.checker.judge",
                                     description="Make the judge inputs of a board: classes.json, currents.json, "
                                                 "planes.json, pins.json, profile.json (+ judge.json).")
    commands = parser.add_subparsers(dest="command")
    one = commands.add_parser("make", help="the files of one board")
    one.add_argument("board", help="the .kicad_pcb the inputs describe (the human original of a benchmark board)")
    one.add_argument("--name", help="name of the board = folder under results/judge/ (default: the board's folder)")
    one.add_argument("--out", help="output folder (default: results/judge/<name>/)")
    every = commands.add_parser("all", help="every board of boards/registry.json")
    every.add_argument("--jobs", type=int, default=1, help="boards made at the same time (default 1)")
    every.add_argument("--only", nargs="*", default=None, help="only these boards")
    every.add_argument("--out", help="folder that takes one folder per board (default: results/judge/)")
    commands.add_parser("status", help="what results/judge/ holds")
    try:
        options = parser.parse_args(sys.argv[1:] if args is None else list(args))
    except SystemExit as stop:
        return 0 if stop.code == 0 else 2
    try:
        if options.command == "make":
            record = make(options.board, name=options.name, out_dir=options.out)
            print(line_of(record))
            for problem in record["problems"][:10]:
                print("  " + problem)
            return 1 if record["problems"] else 0
        if options.command == "all":
            return _all(options)
        if options.command == "status":
            folder = ROOT / "results" / "judge"
            found = sorted(path for path in folder.glob("*/judge.json")) if folder.is_dir() else []
            for path in found:
                print(line_of(json.loads(path.read_text(encoding="utf-8"))))
            print(f"{len(found)} board(s) with judge inputs in {relative(folder)}")
            return 0
        parser.print_help()
        return 2
    except CheckerError as error:
        print(f"pcbx.checker.judge: {str(error).splitlines()[0][:400]}", file=sys.stderr)
        return 2


def _all(options) -> int:
    from concurrent.futures import ThreadPoolExecutor
    boards = [entry for entry in registry() if not options.only or entry["name"] in options.only]
    if not boards:
        raise CheckerError("no board of boards/registry.json was named")
    base = Path(options.out) if options.out else ROOT / "results" / "judge"
    failed, with_problems = [], []

    def one(entry: dict):
        command = [sys.executable, "-m", "pcbx.checker.judge", "make", str(ROOT / entry["pcb"]), "--name",
                   entry["name"], "--out", str(base / entry["name"])]
        done = subprocess.run(command, cwd=str(ROOT), capture_output=True, text=True, encoding="utf-8",
                              errors="replace")
        return entry["name"], done.returncode, (done.stdout or "").strip(), (done.stderr or "").strip()

    with ThreadPoolExecutor(max_workers=max(1, int(options.jobs))) as pool:
        for name, code, out, err in pool.map(one, boards):
            print(out if out else f"{name:<24} NOT MADE: {err.splitlines()[-1][:300] if err else 'no output'}", flush=True)
            if code == 2:
                failed.append(name)
            elif code == 1:
                with_problems.append(name)
    print(f"{len(boards) - len(failed)} of {len(boards)} boards made; with findings: {with_problems or 'none'}; "
          f"not made: {failed or 'none'}")
    return 2 if failed else (1 if with_problems else 0)


if __name__ == "__main__":
    sys.exit(cli())
