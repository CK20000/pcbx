"""
pcbx.rules.currents - what a conductor carries.

    estimate(project, classes, overrides=None) -> dict                     the content of currents.yaml (INTERFACES 5.2)
    write(currents, path) -> Path                                          currents.yaml
    sheet_conductance(t_cu_um, t_solder_mm=0.0) -> siemens per square      copper and solder as two sheets in parallel
    sheet_resistance(t_cu_um, t_solder_mm=0.0) -> ohm per square
    solder_gain(t_cu_um, t_solder_mm) -> fraction                          0.372 = 37.2 % more conductance

The current of a net (knowledge/preferences.yaml, `currents.basis_order`), every value with its basis and source:

    user          `currents:` of <project folder>/<stem>.pcbx.yaml, else knowledge/boards/<stem>.yaml, else the
                  `overrides` argument on top - the owner's word always wins
    datasheet     a field on a part of the net (Current, Imax, Rating, Isat ...)
    part          the smallest rating on the path: output rating of the regulator that drives the net (part entry
                  of parts.yaml or the symbol's description), hold current of a fuse, for the nets of a half
                  bridge the lower of the FET's continuous current and the shunt's sqrt(P / R)
    sum of loads  typical supply currents of the ICs on the net plus what the regulators fed from it draw
    connector     contact rating x contacts where the family's rating has a source (JST-SH, USB 2.0 VBUS)
    ASSUMED       0.5 A for a supply net nothing is known about

A regulator output is never above what its input can give (LDO, power switch: same current; the text says
"limited by"). Ground carries the largest supply current. A high-current net without any rating is NOT given the
0.5 A default - it is listed in `not_estimated` with the reason, so that nobody sizes a motor phase by a guess.
Signal nets are not listed (0.02 A ASSUMED when a width is asked for one: `signal_current_a`).

A PAD carries its net's current unless it can source or sink less (`pads`, ACCEPTANCE_NOTES N-011 / N-016:
`_Estimator.pad_current`). pcbx v2, behind V2-POUR-PAD-CURRENT (B-312, D-073): Kirchhoff at a closed part - the pad of
a capacitor, a diode, a regulator ... passes no more than the pads of its own part on its other nets can pass together
(`closed_part_bounds`; by class, only where every other net of the part has a current, never by a guess). THE RULE IS
THE JUDGE'S OWN FUNCTION (C-620: pcbx.checker.judge.closed_part_bounds, K-029): judge and engine write one figure.
The pour guard, the widths at a pad and the via counts read `pads` and need no reading of their own.

Solder on an open solder mask (HR-PWR-05, sources/simulation/PCB_REPORT.md:71): the extra solder is a SECOND sheet
in parallel with the copper,

    G_sheet = t_cu / rho_cu + t_solder / rho_solder          rho_cu = 1.72e-8 ohm m, rho_solder = 1.32e-7 ohm m (SAC305)

and never a thicker copper sheet: 0.1 mm of solder on 35 um copper adds 37.2 % to the conductance, not 286 %.
The two resistivities are the `params` of hard rule HR-PWR-05 in knowledge/hard_rules.yaml.
"""
from __future__ import annotations

import math
import re
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import yaml

SCHEMA = 1
BASES = ("user", "datasheet", "part", "connector", "sum of loads", "ASSUMED")
FALLBACK_SUPPLY_A = 0.5           # knowledge/preferences.yaml currents.basis_order: "fallback 0.5 A for a supply net"
FALLBACK_SIGNAL_A = 0.02          # the same line: "0.02 A for a signal" (basis ASSUMED)
SUPPLY_CLASSES = ("power_rail", "high_current")
LISTED_CLASSES = ("power_rail", "high_current", "switch_node", "gnd")
RATING_FIELDS = ("current", "imax", "i_max", "rating", "current rating", "isat", "irms", "irated", "i", "ihold")
# contact ratings that have a source; other connector families are not guessed
CONNECTOR_RATINGS = (
    (re.compile(r"JST[_ \-]?SH|SM\d\dB-SRSS|_SH_|SH1\.0"), 1.0,
     "JST-SH: 1 A per contact (sources/FC/H743_FC/LAYOUT_NOTES.md:13)"),
)
USB_VBUS_A = 0.5                  # USB 2.0 specification 7.2.1: a device draws at most 500 mA from VBUS (no PD assumed)
# pad currents (ACCEPTANCE_NOTES.md N-011): what a pad can source or sink when that is less than its net's current
PAD_CAPACITOR_MAX_F = 1e-6        # "a decoupling or load capacitor (1 uF or less)": 0 A
PAD_CAPACITOR_CARRIES = ("input_cap", "output_cap", "bridge_cap")           # converter input / output, DC link: the net's current
# N-019e, as the judge inputs read it: the roles of the part knowledge that make a pin a supply or load pin, and the pin
# names that say "supply" (+3.3V, 5V, 3V3, VCC, VDDA, VSS, GND, AGND, VIN, VOUT, VBAT, VBUS, VM, VS, V+ ...)
PAD_POWER_ROLES = ("in", "out", "gnd", "sw", "vdd", "drain", "source", "collector", "emitter", "anode", "cathode", "common")
PAD_SUPPLY_PIN_NAME = re.compile(r"^(?:[+-]?(?:\d+(?:\.\d+)?V|\d+V\d+)|[ADPE]?(?:VCC|VDD|VSS|VEE|GND)[A-Z0-9_+\-]*"
                                 r"|V(?:IN|I|OUT|O|BAT|BUS|M|S|PP|\+|-)|PWR|POWER|GROUND)$", re.IGNORECASE)
# (an LED is not in the list: it passes what it draws itself - the class value of the part knowledge, as the judge
#  inputs read it, N-016b; with "led" here every LED pad counted with its net's current, h743_fc D103.1: 3 A)
PAD_PASSES_NET_CURRENT = ("ldo", "buck", "boost", "driver", "mosfet", "connector", "inductor", "ferrite_bead", "fuse", "diode",
                          "switch", "jumper", "net_tie", "mechanical", "resistor_network", "bjt", "protection")
# B-312 / C-620 (switch V2-POUR-PAD-CURRENT; D-073, K-021's verdict, K-029): KIRCHHOFF AT A CLOSED PART - what flows
# into a part that has no way off the board flows out through the part's other pads. THE RULE AND ITS CLASSES ARE
# THE JUDGE'S: pcbx.checker.judge `closed_part_bounds` and `CLOSED_CLASSES` - ONE function for the judge's
# currents.json and for this file's `pads`; the engine keeps no list and no reading of its own (`closed_part_bounds`
# below calls it; the judge imports no engine module, the engine asks the judge).
POUR_PAD_SWITCH = "V2-POUR-PAD-CURRENT"
_AMPS = re.compile(r"(?<![\w.])(\d+(?:\.\d+)?)\s*(mA|A)(?![A-Za-z0-9])")
_FET_ID = re.compile(r"(-?\d+(?:\.\d+)?)\s*A\s*Id\b")

RHO_CU_OHM_M = 1.72e-8            # copper at 20 C        (knowledge/hard_rules.yaml HR-PWR-05)
RHO_SOLDER_OHM_M = 1.32e-7        # SAC305                (the same rule)
FORMULA_SHEET = "G_sheet = t_cu / rho_cu + t_solder / rho_solder   (two sheets in parallel; HR-PWR-05)"


def resistivities() -> Tuple[float, float]:
    """(rho_cu, rho_solder) in ohm m: the params of HR-PWR-05, the constants above when the rule cannot be read."""
    try:
        from .. import knowledge
        params = knowledge.load().hard["HR-PWR-05"]["params"]
        return float(params["rho_cu_ohm_m"]), float(params["rho_solder_ohm_m"])
    except Exception:
        return RHO_CU_OHM_M, RHO_SOLDER_OHM_M


def sheet_conductance(t_cu_um: float, t_solder_mm: float = 0.0) -> float:
    """Sheet conductance in siemens per square of copper `t_cu_um` thick with `t_solder_mm` of solder on it."""
    if t_cu_um < 0.0 or t_solder_mm < 0.0:
        raise ValueError("thicknesses cannot be negative")
    rho_cu, rho_solder = resistivities()
    return (t_cu_um * 1e-6) / rho_cu + (t_solder_mm * 1e-3) / rho_solder


def sheet_resistance(t_cu_um: float, t_solder_mm: float = 0.0) -> float:
    """Sheet resistance in ohm per square (the resistance of a track is this times length / width)."""
    return 1.0 / sheet_conductance(t_cu_um, t_solder_mm)


def solder_gain(t_cu_um: float, t_solder_mm: float) -> float:
    """How much the solder adds to the sheet conductance of the bare copper, as a fraction."""
    return sheet_conductance(t_cu_um, t_solder_mm) / sheet_conductance(t_cu_um) - 1.0


# --------------------------------------------------------------------------------------------- currents.yaml
def amps_in(text: str) -> List[float]:
    """Currents written in a text: '500mA PTC' -> [0.5], 'Buck DC/DC Converter, 2A, 5V Output' -> [2.0]."""
    found = []
    for number, unit in _AMPS.findall(text or ""):
        found.append(float(number) / 1000.0 if unit == "mA" else float(number))
    return found


def signal_current_a() -> float:
    """What a signal net is taken to carry when a width is asked for it (ASSUMED)."""
    return FALLBACK_SIGNAL_A


def _round(value: float) -> float:
    if value == 0:
        return 0.0
    digits = 3 - int(math.floor(math.log10(abs(value)))) - 1
    return round(value, max(digits, 0))


class _Estimator:
    def __init__(self, project, classes: dict, overrides: Optional[dict]):
        from .. import classify, netlist
        self.classify = classify
        self.project = project
        self.classes = classes
        self.nl = netlist.load(project)
        self.parts = self.nl.parts
        self.nets = self.nl.board_nets
        self.cls = {net: record["class"] for net, record in classes["nets"].items()}
        self.volts = {net: record.get("voltage_v") for net, record in classes["nets"].items()}
        self.user, self.user_source = classify.user_file(project)
        self.given: Dict[str, dict] = {}
        for net, entry in (self.user.get("currents") or {}).items():
            self.given[net] = self._user_entry(entry, self.user_source)
        extra = (overrides or {}).get("currents", overrides or {}) if isinstance(overrides, dict) else {}
        for net, entry in (extra or {}).items():
            self.given[net] = self._user_entry(entry, "overrides argument")
        self.value: Dict[str, dict] = {}
        self.skipped: List[dict] = []
        self.pad_net = {}
        for net, nodes in self.nets.items():
            for ref, number in nodes:
                self.pad_net[(ref, number)] = net

    @staticmethod
    def _user_entry(entry, where: str) -> dict:
        if isinstance(entry, dict):
            amps = float(entry["amps"])
            note = str(entry.get("source") or "")
            source = f"{where}: {note}" if note and where not in note else (note or where)
        else:
            amps, source = float(entry), where
        if not amps > 0:
            raise ValueError(f"a current must be above 0 A ({where}: {entry!r})")
        return {"amps": amps, "basis": "user", "source": source}

    # ------------------------------------------------------------------ what parts say
    def name(self, ref: str) -> str:
        value = (self.parts[ref].get("value") or "").strip()
        return f"{ref} {value[:24]}".strip()

    def regulator_rating(self, ref: str) -> Optional[Tuple[float, str, str]]:
        """(amps, basis, source) of what a regulator or power switch can deliver."""
        part = self.parts[ref]
        fields = self.field_rating(ref)
        if fields:
            return fields
        limit = (part.get("params") or {}).get("i_max_a")
        if limit and part.get("library_part"):
            return float(limit), "part", f"{self.name(ref)}: output rating {float(limit):g} A (parts.yaml: {part.get('library_source', '')[:80]})"
        found = amps_in(part.get("description", ""))
        if found:
            return found[0], "part", f"{self.name(ref)}: {found[0]:g} A (symbol description '{part['description'][:60]}')"
        return None

    def field_rating(self, ref: str) -> Optional[Tuple[float, str, str]]:
        for key, text in (self.parts[ref].get("fields") or {}).items():
            if key.strip().lower() in RATING_FIELDS:
                found = amps_in(text) or ([float(text)] if re.fullmatch(r"\d+(\.\d+)?", text.strip() or "x") else [])
                if found:
                    return found[0], "datasheet", f"{self.name(ref)}: field '{key}' = {text.strip()}"
        return None

    def fuse_rating(self, ref: str) -> Optional[Tuple[float, str, str]]:
        fields = self.field_rating(ref)
        if fields:
            return fields
        found = amps_in(self.parts[ref].get("value", ""))
        if found:
            return found[0], "part", f"fuse {self.name(ref)}: hold current {found[0]:g} A (its value)"
        return None

    def fet_rating(self, ref: str) -> Optional[Tuple[float, str, str]]:
        fields = self.field_rating(ref)
        if fields:
            return fields
        found = _FET_ID.search(self.parts[ref].get("description", ""))
        if found:
            amps = abs(float(found.group(1)))
            return amps, "part", f"FET {self.name(ref)}: {amps:g} A continuous drain current (symbol description)"
        return None

    def shunt_rating(self, ref: str) -> Optional[Tuple[float, str, str]]:
        part = self.parts[ref]
        ohms, watts = part.get("ohms"), part.get("rating_w")
        if ohms and watts:
            amps = math.sqrt(float(watts) / float(ohms))
            return amps, "part", (f"shunt {self.name(ref)}: sqrt(P / R) = sqrt({float(watts):g} W / {float(ohms):g} ohm) = "
                                  f"{amps:.3g} A (package rating of parts.yaml)")
        return None

    def supply_parts(self, net: str) -> List[Tuple[str, str]]:
        """(ref, pin) of the parts that take supply current from the net (one pin per part)."""
        seen, found = set(), []
        for ref, number in self.nets.get(net, []):
            part = self.parts.get(ref)
            if part is None or ref in seen:
                continue
            cls = part["class"]
            if cls in ("capacitor", "resistor", "test_point", "mechanical", "connector", "led", "switch", "diode",
                       "inductor", "ferrite_bead", "fuse", "jumper", "net_tie", "crystal", "resistor_network", "mosfet"):
                continue
            pin = part["pins"].get(number, {})
            label = self.classify.pin_label(pin.get("name", ""))
            if self.classify.GROUND_PIN.match(label):
                continue
            roles = {role for role, pins in (part.get("roles") or {}).items() if number in pins}
            if pin.get("type") in ("power_in",) or ({"vdd", "v+", "in"} & roles and self.classify.SUPPLY_PIN.match(label)):
                seen.add(ref)
                found.append((ref, number))
        return found

    # ------------------------------------------------------------------ the estimate
    def run(self) -> dict:
        listed = [net for net, cls in self.cls.items() if cls in LISTED_CLASSES and net in self.nets
                  and len(self.nets[net]) > 1]
        ratings: Dict[str, List[Tuple[float, str, str]]] = {net: [] for net in listed}
        feeders: Dict[str, List[Tuple[str, str]]] = {}        # output net -> [(regulator, input net)]
        drains: Dict[str, List[Tuple[str, str, str]]] = {}    # input net -> [(regulator, output net, kind)]
        # regulators and power switches: rating on the output, a load on the input
        converter_of = {c["ic"]: c for c in self.classes.get("converters", [])}
        for ref, part in self.parts.items():
            cls = part["class"]
            roles = part.get("roles") or {}
            if cls == "buck" and ref in converter_of:
                out_net, in_net = converter_of[ref]["vout_net"], converter_of[ref]["vin_net"]
                kind = converter_of[ref].get("topology", "buck")
            elif cls == "ldo":
                out_net = next((self.pad_net.get((ref, p), "") for p in roles.get("out", [])), "")
                in_net = next((self.pad_net.get((ref, p), "") for p in roles.get("in", [])), "")
                kind = "ldo"
            elif cls == "driver":                          # a power mux or load switch: VIN pins in, VOUT pins out
                outs = [n for n, pin in part["pins"].items() if pin["type"] == "power_out"]
                ins = [n for n, pin in part["pins"].items() if pin["type"] == "power_in"
                       and not self.classify.GROUND_PIN.match(self.classify.pin_label(pin["name"]))]
                if not outs or not ins:
                    continue
                out_net = self.pad_net.get((ref, outs[0]), "")
                kind = "switch"
                rating = self.regulator_rating(ref)
                if out_net in ratings and rating:
                    ratings[out_net].append(rating)
                for number in ins:
                    in_net = self.pad_net.get((ref, number), "")
                    if in_net and out_net and in_net != out_net:
                        feeders.setdefault(out_net, []).append((ref, in_net))
                        drains.setdefault(in_net, []).append((ref, out_net, kind))
                continue
            else:
                continue
            if not out_net:
                continue
            rating = self.regulator_rating(ref)
            if out_net in ratings and rating:
                ratings[out_net].append(rating)
            if in_net and in_net != out_net:
                feeders.setdefault(out_net, []).append((ref, in_net))
                drains.setdefault(in_net, []).append((ref, out_net, kind))
        # fuses limit the nets on both of their ends
        for ref, part in self.parts.items():
            if part["class"] != "fuse":
                continue
            rating = self.fuse_rating(ref)
            if rating:
                for number in part["pins"]:
                    net = self.pad_net.get((ref, number))
                    if net in ratings:
                        ratings[net].append(rating)
        # half bridges: the lower of FET current and shunt rating, on supply, phase and return
        bridge_nets: Dict[str, List[Tuple[float, str, str]]] = {}
        phase_shunts = {s["ref"]: s for s in self.classes.get("shunts", [])}
        for bridge in self.classes.get("half_bridges", []):
            limits = [r for r in (self.fet_rating(bridge["high"]), self.fet_rating(bridge["low"])) if r]
            if bridge.get("shunt"):
                shunt = self.shunt_rating(bridge["shunt"])
                if shunt:
                    limits.append(shunt)
            nets = [bridge["supply_net"], bridge["switch_net"], bridge["return_net"]]
            for shunt in phase_shunts.values():            # an in-line phase shunt and the net behind it
                if bridge["switch_net"] in shunt.get("nets", []):
                    rating = self.shunt_rating(shunt["ref"])
                    if rating:
                        limits.append(rating)
                    nets += shunt["nets"]
            for net in set(nets):
                if net in ratings and limits:
                    bridge_nets.setdefault(net, []).extend(limits)
        for net, limits in bridge_nets.items():
            ratings[net].extend(limits)
        # parts with a rating field directly on a supply net (inductors, connectors, ferrites)
        for net in listed:
            for ref, _number in self.nets[net]:
                if self.parts[ref]["class"] in ("inductor", "ferrite_bead", "connector"):
                    rating = self.field_rating(ref)
                    if rating and rating not in ratings[net]:
                        ratings[net].append(rating)

        def decide(net: str) -> Optional[dict]:
            if net in self.given:
                return dict(self.given[net])
            cls = self.cls[net]
            if cls == "gnd":
                return None
            found = sorted(ratings.get(net, []), key=lambda r: r[0])
            if found:
                amps, basis, source = found[0]
                others = [f"{r[2].split(':')[0]} {r[0]:g} A" for r in found[1:3] if r[2] != source]
                return {"amps": amps, "basis": basis, "source": source + (f"; also on the path: {', '.join(others)}" if others else "")}
            return None

        for net in listed:
            entry = decide(net)
            if entry:
                self.value[net] = entry
        # user values for nets of other classes (a phase node, a sense net) are kept as given
        for net, entry in self.given.items():
            if net in self.nets and net not in self.value:
                self.value[net] = dict(entry)
        # switch nodes of converters carry the output current
        for converter in self.classes.get("converters", []):
            node, out_net = converter["switch_net"], converter["vout_net"]
            if node in self.value or out_net not in self.value or node not in self.nets:
                continue
            base = self.value[out_net]
            self.value[node] = {"amps": base["amps"], "basis": base["basis"],
                                "source": f"inductor current of the converter {converter['ic']} = its output current on {out_net} ({base['source'][:70]})"}
        # sum of loads for the rails that have no rating: ICs on the net and the regulators fed from it
        for _pass in range(4):
            for net in listed:
                if net in self.value and self.value[net]["basis"] != "sum of loads":
                    continue
                if self.cls[net] != "power_rail":          # a bridge supply is not sized by the small loads on it
                    continue
                total, known, unknown = 0.0, [], 0
                for ref, _pin in self.supply_parts(net):
                    part = self.parts[ref]
                    if part["class"] in ("ldo", "buck", "driver") and any(ref == r for r, _o, _k in drains.get(net, [])):
                        continue
                    typical = (part.get("params") or {}).get("i_typ_a")
                    if typical:
                        total += float(typical)
                        known.append(f"{ref} {float(typical):g} A")
                    else:
                        unknown += 1
                for ref, out_net, kind in drains.get(net, []):
                    below = self.value.get(out_net)
                    if not below:
                        unknown += 1
                        continue
                    amps = below["amps"]
                    v_in, v_out = self.volts.get(net), self.volts.get(out_net)
                    if kind == "buck" and v_in and v_out and v_in > v_out > 0:
                        efficiency = float((self.parts[ref].get("params") or {}).get("efficiency") or 0.85)
                        amps = amps * v_out / (v_in * efficiency)
                    total += amps
                    known.append(f"{ref} {_round(amps):g} A")
                if total > 0:
                    note = f"sum of the loads: {', '.join(known[:6])}" + (" ..." if len(known) > 6 else "")
                    if unknown:
                        note += f"; {unknown} more parts without a known current"
                        if total < FALLBACK_SUPPLY_A:      # a sum with unknown terms is a lower bound, not the current
                            note += (f": the sum {_round(total):g} A is below the {FALLBACK_SUPPLY_A:g} A assumed for a supply "
                                     "nothing is known about, which is used instead")
                            total = FALLBACK_SUPPLY_A
                    self.value[net] = {"amps": total, "basis": "sum of loads", "source": note}
        # connectors with a sourced rating: the estimate for an input rail nothing else is known about, else a cap
        for net in listed:
            if self.cls[net] != "power_rail" or net in self.given:
                continue
            capacity = self.connector_capacity(net)
            if capacity is None:
                continue
            amps, source = capacity
            if net not in self.value:
                self.value[net] = {"amps": amps, "basis": "connector", "source": source}
            elif self.value[net]["amps"] > amps and self.value[net]["basis"] == "sum of loads":
                self.value[net] = {"amps": amps, "basis": "connector",
                                   "source": f"{source}; limits the {self.value[net]['source'][:60]}"}
        # the default for a supply nothing is known about; never for a high-current net
        for net in listed:
            if net in self.value or self.cls[net] == "gnd":
                continue
            if self.cls[net] == "power_rail":
                self.value[net] = {"amps": FALLBACK_SUPPLY_A, "basis": "ASSUMED",
                                   "source": "ASSUMED 0.5 A for a supply net without a rating, a known load or a user value "
                                             "(knowledge/preferences.yaml currents)"}
            else:
                self.skipped.append({"net": net, "class": self.cls[net],
                                     "reason": "no rating was found on its FETs, shunt, fuse or regulator and the owner gave "
                                               f"none: give `currents: {{{net}: ...}}` in {self.project.name}.pcbx.yaml"})
        # a regulator output is never above what its input can give (LDO, power switch)
        for _pass in range(4):
            for out_net, sources in feeders.items():
                entry = self.value.get(out_net)
                if not entry or out_net in self.given:
                    continue
                best = None
                for ref, in_net in sources:
                    kind = next((k for r, o, k in drains.get(in_net, []) if r == ref and o == out_net), "ldo")
                    above = self.value.get(in_net)
                    if kind == "buck" or not above:
                        best = None
                        break
                    if best is None or above["amps"] > best[0]:
                        best = (above["amps"], ref, in_net)
                if best and best[0] < entry["amps"] and "limited by" not in entry["source"]:
                    self.value[out_net] = {"amps": best[0], "basis": entry["basis"],
                                           "source": f"{entry['source'][:110]}, limited by its input {best[2]} {_round(best[0]):g} A"}
        # ground: the largest supply current returns here
        supplies = [(entry["amps"], net) for net, entry in self.value.items() if self.cls.get(net) != "gnd"]
        for net in listed:
            if self.cls[net] != "gnd" or net in self.value:
                continue
            if supplies:
                amps, biggest = max(supplies)
                self.value[net] = {"amps": amps, "basis": "sum of loads",
                                   "source": f"largest supply current returns here ({biggest} {_round(amps):g} A)"}
            else:
                self.skipped.append({"net": net, "class": "gnd", "reason": "no supply current is known on this board"})
        nets = {}
        for net in sorted(self.value, key=self.classify._natural):
            entry = self.value[net]
            nets[net] = {"amps": _round(entry["amps"]), "basis": entry["basis"], "source": entry["source"],
                         "voltage_v": self.volts.get(net)}
            pads = self.pad_currents(net, nets[net]["amps"])
            if pads:
                nets[net]["pads"] = pads
        self._closed_parts(nets)                              # B-312 (V2-POUR-PAD-CURRENT): Kirchhoff at a closed part
        from .. import __version__
        from ..run import now_iso
        return {"schema": SCHEMA, "board": self.project.name, "default_dt_k": default_dt_k(),
                "generated": now_iso(), "pcbx_version": __version__, "user_file": self.user_source or None,
                "nets": nets, "not_estimated": sorted(self.skipped, key=lambda e: self.classify._natural(e["net"]))}

    # ------------------------------------------------------------------ pad currents (ACCEPTANCE_NOTES N-011)
    def pad_current(self, ref: str, number: str, net: str = "") -> Optional[Tuple[float, str]]:
        """(amps, reason) when the pad can source or sink less than its net's current may be, else None
        (ACCEPTANCE_NOTES N-011 as N-016 fixed it):
          capacitor      0 A, unless it is above 1 uF, a converter input / output capacitor or a DC-link capacitor
                         (those carry ripple or the load: the net's current); a value that cannot be read: the net's;
          test point     0 A;
          resistor       V / R with V the higher voltage of its two nets (unknown: the highest supply voltage of the
                         board); a shunt: the net's current;
          a part that passes no load current (not a regulator, power switch, FET, connector ...): its typical supply
                         current on EVERY pad it has on the net - the part's own value from the part knowledge, else
                         the value of its class (ASSUMED);
          every other pad: the net's current."""
        part = self.parts.get(ref)
        if part is None:
            return None
        cls = part["class"]
        role = (self.classes.get("parts", {}).get(ref) or {}).get("role", "")
        if cls == "test_point":
            return 0.0, "test point"
        # N-019e: a signal pin on a rail (feedback, enable, sense, strap) carries no load current - a pin of KiCad type
        # input of any part, a pin of type output of a part that passes no load current. Not a pin that is a supply or
        # load pin of its part: the part knowledge names it so, or its own name says supply (old symbol libraries type
        # such pins as input). The same rule as the judge inputs (pcbx.checker.judge.pad_currents).
        pin = (part.get("pins") or {}).get(str(number)) or (part.get("pins") or {}).get(number) or {}
        kind = str(pin.get("type") or "").split("+")[0]
        if kind in ("input", "output"):
            label = str(pin.get("name") or "").strip()
            named = any(str(number) in [str(entry) for entry in numbers]
                        for name, numbers in (part.get("roles") or {}).items() if name in PAD_POWER_ROLES)
            params = part.get("params") or {}
            no_load = cls not in PAD_PASSES_NET_CURRENT and (params.get("i_typ_a") or params.get("i_typ_class_a") is not None)
            if not named and not PAD_SUPPLY_PIN_NAME.match(label) and (kind == "input" or no_load):
                return 0.0, f"signal pin {label or number} (KiCad pin type {kind}): no load current (N-019e)"
        if cls == "capacitor":
            farads = part.get("farads")
            if farads and float(farads) <= PAD_CAPACITOR_MAX_F * (1 + 1e-9) and role not in PAD_CAPACITOR_CARRIES and ref not in self._converter_caps:
                return 0.0, f"capacitor of 1 uF or less ({role or 'small capacitor'})"
            return None
        if cls == "resistor":
            ohms = part.get("ohms")
            if role == "shunt" or not ohms or float(ohms) <= 0:
                return None
            volts = [abs(float(value)) for value in (self.volts.get(self.pad_net.get((ref, other))) for other in part["pins"]) if value]
            volt = max(volts) if volts else self._highest_voltage
            if not volt:
                return None
            return volt / float(ohms), f"resistor: at most {volt:g} V / {float(ohms):g} ohm"
        if cls in PAD_PASSES_NET_CURRENT:
            return None
        params = part.get("params") or {}
        typical = params.get("i_typ_a")
        # the part's own value where the part knowledge has the part itself (N-016 point 3), else the value of its class
        if part.get("library_part") and typical and float(typical) > 0:
            return float(typical), f"typical supply current of {self.name(ref)} (part knowledge)"
        if params.get("i_typ_class_a") is not None:
            return float(params["i_typ_class_a"]), f"typical supply current of the class {cls} (ASSUMED: {str(params.get('i_typ_class_source', ''))[:80]})"
        if typical and float(typical) > 0:
            return float(typical), f"typical supply current of the class {cls} (part knowledge)"
        return None

    def pad_currents(self, net: str, amps: float) -> Dict[str, float]:
        """{'C101.2': 0.0, 'U101.11': 0.05}: the pads of the net that carry less than the net's current."""
        if not hasattr(self, "_converter_caps"):
            self._converter_caps = {ref for converter in self.classes.get("converters", [])
                                    for key in ("input_caps", "output_caps") for ref in converter.get(key, [])}
            known = [abs(float(value)) for value in self.volts.values() if value]
            self._highest_voltage = max(known) if known else None
        found = {}
        for ref, number in self.nets.get(net, []):
            if (self.parts.get(ref) or {}).get("dnp"):
                continue                                  # a part that is not fitted: the judge inputs list no pad current for it
            entry = self.pad_current(ref, number, net)
            if entry is not None and entry[0] < amps - 1e-12:
                found[f"{ref}.{number}"] = _round(entry[0]) if entry[0] else 0.0
        return dict(sorted(found.items(), key=lambda item: self.classify._natural(item[0])))

    def _closed_parts(self, nets: dict) -> None:
        """B-312 (switch V2-POUR-PAD-CURRENT): the pads of CLOSED parts get the bound of `closed_part_bounds` - the
        judge's function and the judge's figure (C-620) - in `pads`
        of their net, and `pads_bound` says for each whose it is. The switch is asked only where there is such a pad:
        a board without one has the same currents.yaml with it as without, and `improvements.used` names the switch
        exactly where it can change a figure."""
        bounds = closed_part_bounds(self.parts, self.nets, nets)
        if not bounds:
            return
        from .. import improve
        if not improve.on(POUR_PAD_SWITCH):
            return
        in_order = lambda item: self.classify._natural(item[0])               # noqa: E731
        for net, found in bounds.items():
            figures = dict(nets[net].get("pads") or {})
            said = {}
            for pad, (amps, why) in found.items():
                figures[pad] = amps                           # C-620: the judge's figure, as it is (6 digits)
                said[pad] = why
            nets[net]["pads"] = dict(sorted(figures.items(), key=in_order))
            nets[net]["pads_bound"] = dict(sorted(said.items(), key=in_order))

    def connector_capacity(self, net: str) -> Optional[Tuple[float, str]]:
        best = None
        for ref in sorted({ref for ref, _n in self.nets.get(net, [])}):
            part = self.parts.get(ref)
            if part is None or part["class"] != "connector":
                continue
            contacts = sum(1 for r, _n in self.nets[net] if r == ref)
            text = f"{part.get('value', '')} {part.get('footprint', '')} {part.get('lib_id', '')}".upper()
            pins = [self.classify.pin_label(part["pins"].get(n, {}).get("name", "")) for r, n in self.nets[net] if r == ref]
            if part.get("subclass") in ("usb", "usb_c") and any(name.startswith("VBUS") for name in pins):
                found = (USB_VBUS_A, f"USB connector {self.name(ref)}: VBUS 0.5 A (USB 2.0 7.2.1, no power delivery ASSUMED)")
            else:
                found = None
                for pattern, per_contact, source in CONNECTOR_RATINGS:
                    if pattern.search(text):
                        found = (per_contact * contacts, f"connector {self.name(ref)}: {contacts} contacts x {per_contact:g} A ({source})")
                        break
            if found and (best is None or found[0] > best[0]):
                best = found
        return best


def closed_part_bounds(parts: dict, board_nets: dict, nets: dict) -> Dict[str, Dict[str, Tuple[float, str]]]:
    """KIRCHHOFF AT A CLOSED PART (B-312, D-073) - since C-620 THE JUDGE'S OWN FUNCTION, called here under the name the
    engine always asked: pcbx.checker.judge.closed_part_bounds (K-029), one function for judge and engine, a pure
    function of plain data -> {net: {"C2.2": (amps, why)}} for every pad whose figure the bound LOWERS.

        parts        {ref: {"class", "dnp", ...}} - the netlist's parts with the class of the part knowledge
        board_nets   {net: [(ref, pad number), ...]} - who stands on which net
        nets         {net: {"amps", "pads": {"C2.2": amps}}} - the currents as estimated; a net that is not in it has
                     NO current, a pad that is not in `pads` counts with its net's current (N-011, N-016)

    The rule in one line (its whole text stands with the function): the pad of a closed part
    (pcbx.checker.judge.CLOSED_CLASSES - by class, never by reference) passes no more than the pads of its own part on
    its OTHER nets can pass together - per other net the SUM of the part's pads on it, never above that net's current;
    only where EVERY other net of the part has a current; it never raises a figure; the figure is rounded to 6 digits
    behind the point INSIDE the function, so that rules.json and the judge's currents.json write one number.

    Why (the nine `pour_squeezed` rows of the fifteen areas, 2026-12-07): N-016 read the ground pad of the 5 V
    converter's 10 uF capacitor C2 on esc_rev1 with the 24.7 A of the motor's return - 83.7 mm, a width no fill at a
    pad ever had; by the netlist C2 can pass the 2 A of its 5V pad and no more."""
    from ..checker.judge import closed_part_bounds as the_judges_own
    return the_judges_own(parts, board_nets, nets)


def default_dt_k() -> float:
    """The temperature rise the widths are sized for unless the user says otherwise (preferences ipc2152)."""
    try:
        from .. import knowledge
        return float(knowledge.load().pref["ipc2152"]["default_dT_k"])
    except Exception:
        return 10.0


def estimate(project, classes: dict, overrides: Optional[dict] = None) -> dict:
    """The current of every supply, ground, high-current and switch-node net: the content of currents.yaml.

    classes    the result of pcbx.classify.classify_nets(project)
    overrides  {"currents": {net: amps | {"amps": ..., "source": "..."}}} (or {net: amps}): wins over the files
    -> {"schema": 1, "board", "default_dt_k", "nets": {net: {"amps", "basis", "source", "voltage_v", "pads"}},
        "not_estimated": [{"net", "class", "reason"}]}
    `pads` (only where there are any): {"C101.2": 0.0, "U101.11": 0.05} - the pads that can source or sink less than
    the net's current (ACCEPTANCE_NOTES N-011); a pad that is not listed counts with the net's current.
    pcbx v2 (task B-312, switch V2-POUR-PAD-CURRENT; D-073): with the switch the pad of a CLOSED part is in `pads` with
    no more than its own part can pass (`closed_part_bounds`), and `pads_bound` {"C2.2": why} names those pads.
    pcbx v2 (task C-601, switch V2-PARAMS): the owner's temperature rise (`parameters:` rules.temperature_rise of
    the user file) becomes `default_dt_k` here - pcbx.params.values.owner_inputs; without one nothing is asked.
    """
    from ..params import values as owner_values
    return owner_values.owner_inputs(project, _Estimator(project, classes, overrides).run())


def write(currents: dict, path) -> Path:
    """currents.yaml (UTF-8, keys in the order of INTERFACES 5.2)."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    head = ("# currents.yaml - the current of each supply net with the basis of every value (pcbx rules).\n"
            "# basis: user | datasheet | part | connector | sum of loads | ASSUMED. Your own values go into\n"
            f"# {currents.get('board', '<stem>')}.pcbx.yaml beside the project (key `currents`); they always win.\n")
    body = yaml.safe_dump(currents, sort_keys=False, allow_unicode=True, width=1000, default_flow_style=False)
    path.write_text(head + body, encoding="utf-8")
    return path
