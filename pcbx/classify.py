"""
pcbx.classify - what every net is, and the circuit structures the layout rules need (swarm/INTERFACES.md 5.1).

    classes = classify_nets(project, overrides=None)        the content of classes.json
    write_outputs(classes, folder)                            classes.json + classify_report.md
    report_md(classes) -> str                                 one line per net: net, class, reason - by class

Every net of the board gets exactly one of the eleven classes of knowledge/preferences.yaml (gnd, power_rail,
high_current, switch_node, gate_drive, current_sense, analog, clock_crystal, high_speed, diff_pair, slow_digital)
and a reason that names the evidence: the class of the parts on the net (the owner's twin), pin names and
electrical types from the schematic, values, and - as the weakest hint - the net name. The reference designator
is never evidence (CASE-034).

The order of work:
  1. single pads           a net with one pad feeds nothing: slow_digital, "single pad"
  2. structures            converters (IC, inductor, switch node, input / output capacitors), half bridges
                           (high / low FET, phase node, supply, return, gate nets, pull-downs, snubbers), shunts
                           with their amplifiers, crystals with load capacitors, gate drivers
  3. ground                by name and by the ground pins of the ICs
  4. supplies              regulator outputs, nets that feed supply pins; high_current where a bridge draws from it
  5. signals               switch nodes, gate drive, crystal legs, differential pairs (USB, CAN, RS-485, Ethernet),
                           current sense, fast serial buses and video, analog; the rest is slow digital
  6. along the wire        a class follows its signal through a series part (damping resistor, coupling capacitor)
  7. overrides             `classes:` of <project folder>/<stem>.pcbx.yaml or knowledge/boards/<stem>.yaml win

Capacitors are tied to the pin they serve (decoupling, bulk, bootstrap, load, filter): on a placed board the
nearest candidate pin decides, weighted by how strong the electrical reason is; on an unplaced board the
capacitors are dealt out over the supply pins of the same net (same sheet first).
"""
from __future__ import annotations

import math
import re
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

import yaml

from . import ROOT, __version__, knowledge, netlist as netlist_module
from .run import now_iso, write_json

SCHEMA = 1
CLASSES = knowledge.NET_CLASSES
FAST = ("clock_crystal", "high_speed", "diff_pair")

# ---- part classes of the twin, grouped by how they count as evidence
SERIES_PARTS = ("resistor", "capacitor", "inductor", "ferrite_bead", "fuse", "jumper", "net_tie", "thermistor",
                "varistor")
DIGITAL_PARTS = ("mcu", "logic", "memory", "transceiver", "rf_module", "gate_driver", "driver", "optocoupler")
ANALOG_PARTS = ("opamp", "comparator", "current_sense_amp", "vref", "potentiometer", "thermistor", "bjt",
                "transformer")
REGULATORS = ("ldo", "buck")
IC_PARTS = DIGITAL_PARTS + ("sensor", "opamp", "comparator", "current_sense_amp", "vref", "oscillator", "ldo", "buck",
                            "protection")
NO_ANCHOR = ("resistor", "capacitor", "test_point", "mechanical", "led", "switch", "jumper", "net_tie", "antenna",
             "buzzer", "ferrite_bead", "resistor_network", "thermistor", "varistor", "potentiometer", "battery")
SHUNT_MAX_OHM = 1.0          # ASSUMED upper bound for a resistor that can be a current shunt
SERIES_R_MAX_OHM = 1000.0    # ASSUMED: a signal keeps its class through a series resistor up to 1 kohm
BULK_ABOVE_F = 1.0e-6        # ACCEPTANCE E4: small capacitor = 1 uF or less, bulk = above 1 uF

# ---- names (the weakest evidence). All patterns are matched on the upper-cased last part of the net name.
GROUND_NAME = re.compile(r"^(GND|GNDA|GNDD|GNDS|GNDPWR|GNDREF|AGND|DGND|PGND|SGND|VSS|VSSA|VSSD|0V|EARTH|CHASSIS|"
                         r"GND[_.\-]\w+|\w+[_.\-]GND)$")
GROUND_PIN = re.compile(r"^(GND|VSS|PGND|AGND|DGND|SGND|GNDA|GNDD|VSSA|VSSD|GNDPWR|EP|EPAD|PAD|THERMAL|TAB)\d*$")
VOLT_TOKEN = re.compile(r"(?<![A-Z0-9])[+\-]?(\d+)V(\d*)(?![A-Z0-9])|(?<![A-Z0-9])[+\-]?(\d+)\.(\d+)V(?![A-Z0-9])")
SUPPLY_NAME = re.compile(r"^[+\-]?(VCC|VDD|VEE|VAA|VBAT|VBATT|BATT|VBUS|VIN|VSYS|VMOT|VM|VPP|VDRIVE|VDRV|VH|HT|"
                         r"AVDD|DVDD|PVDD|VDDA|VDDIO|IOVDD|VIO|VCCIO|VSUP|VSUPPLY|VPWR|PWR|VMAIN|VRAW)\w*$")
SUPPLY_PIN = re.compile(r"^(VDD|VCC|VIN|VBAT|VBUS|AVDD|DVDD|PVDD|PVIN|VDDA|VDDIO|IOVDD|VIO|VCCIO|VS|VM|VMOT|VPP|"
                        r"VSUP|VDRV|V\+|VB|VREG|VCAP|VOUT|OUT|IN|VI|VO|USB_VDD|ADC_AVDD|VREF\+?|VSYS|VSET)\w*$")
ANALOG_SUPPLY_PIN = re.compile(r"^(VDDA|AVDD|VREF\+?|VAA|ADC_AVDD|AVCC|VREFP|VREFH)\w*$")
ANALOG_TOKENS = {"ADC", "AIN", "ANALOG", "VREF", "REF", "ISENSE", "VSENSE", "SENSE", "CURR", "CURRENT", "NTC",
                 "TEMP", "THERM", "RSSI", "AUDIO", "AUD", "MIC", "POT", "BIAS", "VBIAS", "DAC", "FB", "PIEZO", "IMON",
                 "VMON", "ISNS", "VSNS", "ILIM", "READING"}
ANALOG_NAME = re.compile(r"(?<![A-Z])(A_?IN|AN_?IN|ANA_?IN|ANALOG_?IN)\d*$")
CONTROL_TOKENS = {"ON", "OFF", "EN", "ENABLE", "CTL", "CTRL", "SEL", "OK", "PG", "PGOOD", "GOOD", "FAULT", "FLT", "DET",
                  "DETECT", "STAT", "STATUS", "GATE", "PULL", "LED"}       # VPP_ON, VBUS_DET: about a supply, not one
SPI_DATA = {"MOSI", "MISO", "SDO", "SDI", "COPI", "CIPO", "SDIN", "SDOUT"}
SPI_CLOCK = {"SCK", "SCLK", "SPICLK"}
CLOCK_NAME = re.compile(r"(?<![A-Z])(M|B|P|X|LR|REF|EXT|SYS|PIX)?(CLK|CLOCK)(?![A-Z]*(EN|SEL|OE))|(?<![A-Z])MCO\d*$|CLK$")
SLOW_CLOCK = re.compile(r"SWD?_?CLK|SWCLK|JTCK|(?<![A-Z])TCK(?![A-Z])|I2C|SCL")
VIDEO_NAME = re.compile(r"VIDEO|CVBS|COMPOSITE|(?<![A-Z])VID(?![A-Z])|(?<![A-Z])(RED|GREEN|BLUE)_?(IN|OUT)$|"
                        r"(?<![A-Z])(LUMA|CHROMA)(?![A-Z])")
DIGITAL_PIN = re.compile(r"^(P[A-K]?\d+(\.\d+)?|GPIO\w*|IO\d+|D\d+|DQ\d+|AD?\d+|CLK\w*|SCK|SCLK|SCL|SDA|SDI|SDO|MOSI|MISO|"
                         r"CS\d*|NSS|RXD?\d*|TXD?\d*|RST|NRST|RESET|EN|INT\d*|IRQ\d*|WR|RD|OE|WE|CE|TCK|TMS|TDI|TDO|"
                         r"SWCLK|SWDIO|STEP|DIR|DIAG\d*)$")
USB_NAME = re.compile(r"^(?P<stem>.*?)(?P<usb>USB|DBUS|U\d+)?[_.]?D[_.]?(?P<sign>[+\-PMN])$")
CAN_NAME = re.compile(r"^(?P<stem>.*?)CAN[_.]?(?P<sign>[HL+\-])$")
ETH_NAME = re.compile(r"^(?P<stem>.*?(ETH|PHY|MDI|LAN).*?)(?P<dir>TX|RX|TD|RD)\d?[_.]?(?P<sign>[+\-PN])$")
RS485_PIN = re.compile(r"^(A|B|Y|Z|RS485[_.]?[AB])$")
USB_PIN = re.compile(r"^(USB)?[_.]?(D|DP|DM|DN)(?P<sign>[+\-PMN])?\d?$|^USB[_.]?D(?P<sign2>[PM])$")
BOOT_PIN = re.compile(r"^(BOOT|BST|BS|CB|VB\d*|HB|VBST|BOOST|BTST|CBOOT)\d*$")
OSC_PIN = re.compile(r"^(OSC|XTAL|XIN|XOUT|XI|XO|XFB|CLKIN|HSE|LSE|OSC32|XC\d|X\d|XTAL_?(IN|OUT)|OSC_?(IN|OUT))\w*$")
SPI_PIN = re.compile(r"^(SCK|SCLK|SCL?K|CLK|MOSI|MISO|SDI|SDO|SDIN|SDOUT|SI|SO|DI|DO|IO[0-3]|SIO[0-3]|DQ[0-3]|"
                     r"(DI|DO)\(IO[0-3]\)|(AP_)?(SDO|SDI|SCLK|SCK))$")
BUS_GENERIC = re.compile(r"^(?P<stem>.*?[A-Z_.\-])(?P<index>\d+)$")
TARGET_OHM = {"usb": "usb_diff", "can": "can_diff", "ethernet": "ethernet_diff", "rs485": "can_diff"}


class ClassifyError(ValueError):
    pass


# --------------------------------------------------------------------------------------------- names
def leaf_name(net: str) -> str:
    """The last part of a net name, without sheet path and without KiCad's text markup."""
    text = net.replace("{slash}", "\x00").rsplit("/", 1)[-1].replace("\x00", "/")
    text = re.sub(r"~\{([^}]*)\}", r"\1", text)
    text = re.sub(r"[_^]\{([^}]*)\}", r"\1", text)
    return text.strip()


def pin_label(name: str) -> str:
    """A pin name without markup, upper case ('~{EN}' -> 'EN', 'V_{IN}' -> 'VIN')."""
    text = re.sub(r"~\{([^}]*)\}", r"\1", name or "")
    text = re.sub(r"[_^]\{([^}]*)\}", r"\1", text)
    return text.replace("~", "").strip().upper()


def tokens_of(text: str) -> List[str]:
    """Words of a name: 'SPI1_SCK' -> ['SPI1', 'SCK'], 'GPIO26/ADC0' -> ['GPIO26', 'ADC0']."""
    return [token for token in re.split(r"[^A-Z0-9+\-]+|(?<=[A-Z0-9])[+\-](?=[A-Z0-9])", text.upper()) if token]


def stems_of(tokens: Iterable[str]) -> set:
    """Tokens with and without their trailing index: {'SPI1', 'SPI', 'SCK'}."""
    out = set()
    for token in tokens:
        out.add(token)
        stripped = token.rstrip("0123456789")
        if stripped:
            out.add(stripped)
    return out


def voltage_of_name(net: str) -> Optional[float]:
    """Volts written in a net name: '+3V3' 3.3, '5V' 5.0, '+1V1' 1.1, '+3.3V' 3.3, '10V_VTX' 10.0; else None."""
    found = VOLT_TOKEN.search(leaf_name(net).upper())
    if not found:
        return None
    if found.group(1) is not None:
        whole, fraction = found.group(1), found.group(2)
        value = float(f"{whole}.{fraction}") if fraction else float(whole)
    else:
        value = float(f"{found.group(3)}.{found.group(4)}")
    text = found.group(0)
    return -value if text.startswith("-") else value


# --------------------------------------------------------------------------------------------- user knowledge
def user_file(project) -> Tuple[dict, str]:
    """What the owner fixed for this board: knowledge/boards/<stem>.yaml, with <project folder>/<stem>.pcbx.yaml laid
    over it key by key (a section such as `currents` is merged per net: a file beside the project that names one
    net does not drop the others the knowledge file gives).
    -> (content, the file(s) it came from, relative to ES or the project) ; ({}, '') when there is none."""
    beside = project.dir / f"{project.name}.pcbx.yaml"
    known = ROOT / "knowledge" / "boards" / f"{project.name}.yaml"
    merged: dict = {}
    shown: List[str] = []
    for path in (known, beside):                      # the later file wins
        if not path.is_file():
            continue
        try:
            data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        except yaml.YAMLError as error:
            raise ClassifyError(f"{path.name} is not valid YAML: {error}") from error
        if not isinstance(data, dict):
            raise ClassifyError(f"{path.name}: the top level must be a mapping (currents:, voltages:, layer_plan: ...)")
        for key, value in data.items():
            if isinstance(value, dict) and isinstance(merged.get(key), dict):
                merged[key] = {**merged[key], **value}
            else:
                merged[key] = value
        try:
            shown.append(path.resolve().relative_to(ROOT.resolve()).as_posix())
        except ValueError:
            shown.append(path.name)
    return merged, " + ".join(reversed(shown))


# --------------------------------------------------------------------------------------------- the classifier
class _Classifier:
    def __init__(self, project, overrides: Optional[dict]):
        self.project = project
        self.board = project.board()
        self.nl = netlist_module.load(project)
        self.parts = self.nl.parts
        self.nets: Dict[str, List[Tuple[str, str]]] = self.nl.board_nets
        self.kb = knowledge.load()
        self.user, self.user_source = user_file(project)
        self.overrides = dict((self.user.get("classes") or {}))
        if overrides:
            self.overrides.update(overrides.get("classes", overrides) if isinstance(overrides, dict) else {})
        self.cls: Dict[str, str] = {}
        self.reason: Dict[str, str] = {}
        self.evidence: Dict[str, List[str]] = {net: [] for net in self.nets}
        self.confidence: Dict[str, str] = {}
        self.bus: Dict[str, Optional[str]] = {}
        self.pair: Dict[str, Optional[str]] = {}
        self.volts: Dict[str, Optional[float]] = {}
        self.findings: List[str] = []
        self.pairs: List[dict] = []
        self.buses: Dict[str, List[str]] = {}
        self.converters: List[dict] = []
        self.bridges: List[dict] = []
        self.shunts: List[dict] = []
        self.crystals: List[dict] = []
        self.decoupling: List[dict] = []
        self.support: List[dict] = []
        self.roles: Dict[str, str] = {}
        self.ground: List[str] = []
        self.supply: List[str] = []
        self._digital: Dict[str, bool] = {}
        self.leaf = {net: leaf_name(net).upper() for net in self.nets}
        self.tokens = {net: tokens_of(self.leaf[net]) for net in self.nets}
        self.stems = {net: stems_of(self.tokens[net]) for net in self.nets}
        self._positions()
        self._series_graph()

    # ------------------------------------------------------------------ access helpers
    def part_class(self, ref: str) -> str:
        part = self.parts.get(ref)
        return part["class"] if part else "unknown"

    def pin(self, ref: str, number: str) -> dict:
        return self.nl.pin(ref, number)

    def pin_name(self, ref: str, number: str) -> str:
        return pin_label(self.pin(ref, number)["name"])

    def pin_type(self, ref: str, number: str) -> str:
        return self.pin(ref, number)["type"] or ""

    def role_pins(self, ref: str, role: str) -> List[str]:
        part = self.parts.get(ref) or {}
        return list((part.get("roles") or {}).get(role, []))

    def role_of(self, ref: str, number: str) -> List[str]:
        part = self.parts.get(ref) or {}
        return [role for role, pins in (part.get("roles") or {}).items() if number in pins]

    def net_of(self, ref: str, number: str) -> str:
        """The net of a pad on the BOARD (the netlist of the schematic may differ: parity)."""
        return self._pad_net.get((ref, number), "")

    def nets_of_part(self, ref: str) -> List[str]:
        return self._part_nets.get(ref, [])

    def nodes(self, net: str) -> List[Tuple[str, str]]:
        return self.nets.get(net, [])

    def is_digital(self, ref: str) -> bool:
        """A part with logic levels on its pins: the digital classes of the twin, and an IC of unknown class (or a
        sensor) that has bidirectional / tri-state pins or pins with the names of digital signals."""
        cached = self._digital.get(ref)
        if cached is not None:
            return cached
        cls = self.part_class(ref)
        result = cls in DIGITAL_PARTS
        if not result and cls in ("unknown", "sensor") and self.is_ic(ref):
            pins = (self.parts.get(ref) or {}).get("pins", {})
            kinds = [pin["type"] for pin in pins.values()]
            named = sum(1 for pin in pins.values() if DIGITAL_PIN.match(pin_label(pin["name"])))
            result = any(kind in ("bidirectional", "tri_state", "open_collector", "open_emitter") for kind in kinds) or named >= 2
        self._digital[ref] = result
        return result

    def is_ic(self, ref: str) -> bool:
        cls = self.part_class(ref)
        if cls in IC_PARTS:
            return True
        return cls == "unknown" and len((self.parts.get(ref) or {}).get("pins", {})) >= 5

    def describe(self, ref: str) -> str:
        part = self.parts.get(ref) or {}
        cls = part.get("class", "unknown")
        value = (part.get("value") or "").strip()
        label = cls.replace("_", " ") if cls != "unknown" else "part"
        return f"{label} {ref}" + (f" ({value[:24]})" if value and cls not in ("resistor", "capacitor") else "")

    def mark(self, net: str, cls: str, reason: str, confidence: str = "high", evidence: Sequence[str] = ()) -> bool:
        """Give a net its class unless it has one already. -> True when this call decided."""
        for text in evidence:
            if text not in self.evidence[net]:
                self.evidence[net].append(text)
        if net in self.cls:
            return False
        self.cls[net], self.reason[net], self.confidence[net] = cls, reason, confidence
        return True

    def note(self, net: str, text: str) -> None:
        if net in self.evidence and text not in self.evidence[net]:
            self.evidence[net].append(text)

    # ------------------------------------------------------------------ preparation
    def _positions(self) -> None:
        self._pad_net: Dict[Tuple[str, str], str] = {}
        self._part_nets: Dict[str, List[str]] = {}
        self._pad_pos: Dict[Tuple[str, str], List[Tuple[float, float]]] = {}
        self._placed: Dict[str, bool] = {}
        outline = self.board.outline
        zone = outline.buffer(1.0) if outline is not None and not outline.is_empty else None
        if zone is not None:
            from shapely.geometry import Point
            from shapely.prepared import prep
            inside = prep(zone)
        for fp in self.board.footprints:
            nets: List[str] = self._part_nets.setdefault(fp.ref, [])
            for pad in fp.pads:
                if pad.net:
                    self._pad_net.setdefault((fp.ref, pad.number), pad.net)
                    if pad.net not in nets:
                        nets.append(pad.net)
                self._pad_pos.setdefault((fp.ref, pad.number), []).append(pad.pos)
            self._placed[fp.ref] = True if zone is None else bool(inside.contains(Point(fp.x, fp.y)))

    def distance(self, a: Tuple[str, str], b: Tuple[str, str]) -> Optional[float]:
        """Smallest centre distance between two pads (by reference and number); None when either part is not
        placed on the board (the unplaced rows of a `place` input say nothing about the circuit)."""
        if not self._placed.get(a[0]) or not self._placed.get(b[0]):
            return None
        pa, pb = self._pad_pos.get(a), self._pad_pos.get(b)
        if not pa or not pb:
            return None
        return min(math.hypot(x1 - x2, y1 - y2) for x1, y1 in pa for x2, y2 in pb)

    def _series_graph(self) -> None:
        """Two-terminal parts as edges between their two nets."""
        self.series: Dict[str, List[Tuple[str, str]]] = {}        # net -> [(part, other net)]
        self.two_nets: Dict[str, Tuple[str, str]] = {}
        for ref, part in self.parts.items():
            if part["class"] not in SERIES_PARTS and part["class"] != "diode":
                continue
            nets = self.nets_of_part(ref)
            if len(nets) != 2:
                continue
            self.two_nets[ref] = (nets[0], nets[1])
            self.series.setdefault(nets[0], []).append((ref, nets[1]))
            self.series.setdefault(nets[1], []).append((ref, nets[0]))

    def ohms(self, ref: str) -> Optional[float]:
        value = (self.parts.get(ref) or {}).get("ohms")
        return float(value) if value is not None else None

    def farads(self, ref: str) -> Optional[float]:
        value = (self.parts.get(ref) or {}).get("farads")
        return float(value) if value is not None else None

    def other_net(self, ref: str, net: str) -> Optional[str]:
        pair = self.two_nets.get(ref)
        if not pair or net not in pair:
            return None
        return pair[1] if pair[0] == net else pair[0]

    def parts_between(self, net_a: str, net_b: str, classes: Sequence[str]) -> List[str]:
        return sorted(ref for ref, other in self.series.get(net_a, []) if other == net_b
                      and self.part_class(ref) in classes)

    # ------------------------------------------------------------------ 1. single pads
    def single_pads(self) -> None:
        for net, nodes in self.nets.items():
            pads = sum(len(self._pad_pos.get(node, [0])) for node in nodes)
            if len(nodes) <= 1 and pads <= 1:
                self.mark(net, "slow_digital", "single pad: the net connects nothing", "high", ["single pad"])
            elif net.startswith(netlist_module.UNCONNECTED_PREFIX):
                self.mark(net, "slow_digital", "single pad: an unconnected pin", "high", ["unconnected pin"])

    # ------------------------------------------------------------------ 3. ground
    def find_ground(self) -> None:
        scored = []
        for net, nodes in self.nets.items():
            if net in self.cls:
                continue
            by_name = bool(GROUND_NAME.match(self.leaf[net]))
            ground_pins = [f"{ref}.{number}" for ref, number in nodes
                           if self.is_ic(ref) and GROUND_PIN.match(self.pin_name(ref, number))
                           and self.pin_name(ref, number) not in ("EP", "EPAD", "PAD", "TAB", "THERMAL")]
            supply_pins = [1 for ref, number in nodes if self.is_ic(ref)
                           and SUPPLY_PIN.match(self.pin_name(ref, number))
                           and not GROUND_PIN.match(self.pin_name(ref, number))]
            if by_name or (len(ground_pins) >= 2 and not supply_pins and voltage_of_name(net) is None):
                scored.append((net, by_name, ground_pins))
        for net, by_name, ground_pins in scored:
            evidence = []
            if by_name:
                evidence.append(f"net name {leaf_name(net)}")
            if ground_pins:
                evidence.append(f"{len(ground_pins)} ground pins of ICs ({', '.join(ground_pins[:3])}"
                                f"{', ...' if len(ground_pins) > 3 else ''})")
            caps = sum(1 for ref, _other in self.series.get(net, []) if self.part_class(ref) == "capacitor")
            if caps:
                evidence.append(f"{caps} capacitors return here")
            reason = "ground: " + "; ".join(evidence)
            if self.mark(net, "gnd", reason, "high" if ground_pins or by_name else "medium", evidence):
                self.ground.append(net)
                self.volts[net] = 0.0
        self.ground.sort(key=lambda net: -len(self.nets[net]))

    def is_ground(self, net: Optional[str]) -> bool:
        return bool(net) and self.cls.get(net) == "gnd"

    # ------------------------------------------------------------------ 2. structures
    def fet_nets(self, ref: str) -> Optional[dict]:
        """{"g", "d", "s"} nets of a MOSFET with one pin of each (None when the pins cannot be told apart).
        Pin names decide; where a symbol has none, or its names put gate, drain and source on one net, the pin
        order of the package is used and said so in `assumed`."""
        part = self.parts.get(ref) or {}
        pins = part.get("pins", {})
        found = {}
        for key, role, names in (("g", "gate", ("G", "GATE")), ("d", "drain", ("D", "DRAIN")),
                                 ("s", "source", ("S", "SOURCE"))):
            numbers = self.role_pins(ref, role) or [number for number in pins
                                                    if self.pin_name(ref, number).rstrip("0123456789") in names]
            nets = {self.net_of(ref, number) for number in numbers} - {""}
            if len(nets) == 1:
                found[key] = nets.pop()
                found[key + "_pin"] = sorted(numbers, key=_natural)[0]
        if len(found) == 6 and len({found["g"], found["d"], found["s"]}) == 3:
            return found
        footprint = (part.get("footprint") or "").upper()
        numbers = set(pins)
        order = None
        if {"1", "2", "3", "4", "5", "6", "7", "8"} <= numbers:
            order = {"s": ("1", "2", "3"), "g": ("4",), "d": ("5", "6", "7", "8")}
            basis = "8-pin power package: source 1-3, gate 4, drain 5-8"
        elif {"1", "2", "3"} <= numbers and len(numbers) <= 4:
            if re.search(r"SOT-?23|SOT-?323|SC-?70|SOT-?523|SOT-?723", footprint):
                order = {"g": ("1",), "s": ("2",), "d": ("3",)}
                basis = "SOT-23 order: gate 1, source 2, drain 3"
            else:
                order = {"g": ("1",), "d": ("2",), "s": ("3",)}
                basis = "TO-220 / DPAK order: gate 1, drain 2, source 3"
        if order is None:
            return None
        guess = {}
        for key, group in order.items():
            nets = {self.net_of(ref, number) for number in group} - {""}
            if len(nets) != 1:
                return None
            guess[key], guess[key + "_pin"] = nets.pop(), group[0]
        if len({guess["g"], guess["d"], guess["s"]}) != 3:
            return None
        guess["assumed"] = basis
        return guess

    def find_converters(self) -> None:
        for ref in sorted(self.parts, key=netlist_module._ref_key):
            part = self.parts[ref]
            if part["class"] != "buck" or not part.get("on_board", True):
                continue
            sw_pins = [p for p in self.role_pins(ref, "sw") if self.net_of(ref, p)]
            bst_pins = [p for p in self.role_pins(ref, "bst") if self.net_of(ref, p) and p not in sw_pins]
            switch_net, sw_pin, inductor = "", "", ""
            for number in sw_pins + bst_pins:            # the pin that really carries the inductor is the switch pin
                net = self.net_of(ref, number)
                coils = [r for r, _other in self.series.get(net, []) if self.part_class(r) == "inductor"]
                if coils:
                    switch_net, sw_pin, inductor = net, number, sorted(coils, key=netlist_module._ref_key)[0]
                    break
            if not inductor:
                continue
            if sw_pin in bst_pins:
                self.findings.append(f"schematic: the inductor {inductor} of the converter {ref} hangs on pin {ref}.{sw_pin} "
                                     f"'{self.pin_name(ref, sw_pin)}', not on the pin named as the switch pin: the symbol or "
                                     f"the wiring has the two swapped; the net with the inductor is taken as the switch node")
            vin_pins = [p for p in self.role_pins(ref, "in") if self.net_of(ref, p) and self.net_of(ref, p) != switch_net]
            gnd_pins = [p for p in self.role_pins(ref, "gnd") if self.net_of(ref, p)]
            fb_pins = [p for p in self.role_pins(ref, "fb") if self.net_of(ref, p)]
            vin_net = self.net_of(ref, vin_pins[0]) if vin_pins else ""
            gnd_net = self.net_of(ref, gnd_pins[0]) if gnd_pins else ""
            other = self.other_net(inductor, switch_net) or ""
            boost = other == vin_net and bool(vin_net)
            vout_net = other
            if boost:                                    # boost: the coil sits between VIN and SW, the diode feeds VOUT
                diodes = [(r, o) for r, o in self.series.get(switch_net, []) if self.part_class(r) == "diode"]
                vout_net = diodes[0][1] if diodes else ""
            self.converters.append({
                "ic": ref, "inductor": inductor, "switch_net": switch_net, "vin_net": vin_net, "vout_net": vout_net,
                "gnd_net": gnd_net, "vin_pin": vin_pins[0] if vin_pins else "", "gnd_pin": gnd_pins[0] if gnd_pins else "",
                "sw_pin": sw_pin, "input_caps": [], "output_caps": [],
                "feedback_net": self.net_of(ref, fb_pins[0]) if fb_pins else "", "topology": "boost" if boost else "buck"})
            self.roles[ref] = "converter"
            self.roles[inductor] = "converter_inductor"

    def find_bridges(self) -> None:
        fets = {}
        for ref, part in self.parts.items():
            if part["class"] == "mosfet" and part.get("on_board", True):
                nets = self.fet_nets(ref)
                if nets:
                    fets[ref] = nets
        by_source: Dict[str, List[str]] = {}
        by_drain: Dict[str, List[str]] = {}
        for ref, nets in fets.items():
            by_source.setdefault(nets["s"], []).append(ref)
            by_drain.setdefault(nets["d"], []).append(ref)
        used = set()
        for node in sorted(set(by_source) & set(by_drain)):
            highs = sorted((r for r in by_source[node] if fets[r]["d"] != node), key=netlist_module._ref_key)
            lows = sorted((r for r in by_drain[node] if fets[r]["s"] != node), key=netlist_module._ref_key)
            # a totem pole: the high FET's drain is the supply, the low FET's source is the return, and they differ
            highs = [h for h in highs if any(fets[h]["d"] != fets[l]["s"] for l in lows)]
            if not highs or not lows:
                continue
            pairs = self._pair_up(highs, lows, fets)
            for high, low in pairs:
                supply, back = fets[high]["d"], fets[low]["s"]
                shunt = None
                if not self.is_ground_name(back):
                    for candidate, other in self.series.get(back, []):
                        value = self.ohms(candidate)
                        if self.part_class(candidate) == "resistor" and value is not None and 0 < value <= SHUNT_MAX_OHM \
                                and self.is_ground_name(other):
                            shunt = candidate
                            break
                bridge = {"high": high, "low": low, "switch_net": node, "supply_net": supply, "return_net": back,
                          "shunt": shunt, "caps": [],
                          "gate_nets": {"high": fets[high]["g"], "low": fets[low]["g"]},
                          "gate_resistors": [], "pulldowns": [], "snubbers": [],
                          "pins": {"high": {"g": fets[high]["g_pin"], "d": fets[high]["d_pin"], "s": fets[high]["s_pin"]},
                                   "low": {"g": fets[low]["g_pin"], "d": fets[low]["d_pin"], "s": fets[low]["s_pin"]}}}
                for side, fet in (("high", high), ("low", low)):
                    gate, source = fets[fet]["g"], fets[fet]["s"]
                    drive_side = []                          # the nets in front of the gate resistors
                    for resistor, other in self.series.get(gate, []):
                        if self.part_class(resistor) != "resistor":
                            continue
                        if other == source or self.is_ground_name(other):
                            self._pulldown(bridge, resistor, other, fet, side, node)
                        elif other != supply:
                            bridge["gate_resistors"].append(resistor)
                            drive_side.append(other)
                    for net in drive_side:
                        for resistor, other in self.series.get(net, []):
                            if self.part_class(resistor) == "resistor" and (other == source or self.is_ground_name(other)) \
                                    and resistor not in bridge["pulldowns"]:
                                self._pulldown(bridge, resistor, other, fet, side, node)
                    used.add(fet)
                    self.roles[fet] = f"{side}_side_fet"
                    if fets[fet].get("assumed") and not any(fet in text for text in self.findings):
                        self.findings.append(f"pin order of the FET {fet} ({self.parts[fet]['value'][:20]}) ASSUMED from "
                                             f"its package ({fets[fet]['assumed']}): its symbol does not name gate, "
                                             f"drain and source consistently")
                bridge["snubbers"] = self._snubbers(node, {supply, back})
                self.bridges.append(bridge)
        for bridge in self.bridges:                     # the capacitors between supply and return of each bridge
            back = bridge["return_net"]
            targets = {back} | ({o for _r, o in self.series.get(back, [])} if bridge["shunt"] else set())
            caps = sorted((ref for ref, other in self.series.get(bridge["supply_net"], [])
                           if self.part_class(ref) == "capacitor" and (other in targets or self.is_ground_name(other))),
                          key=netlist_module._ref_key)
            bridge["caps"] = caps
            for ref in bridge["gate_resistors"]:
                self.roles.setdefault(ref, "gate_resistor")
            for ref in bridge["pulldowns"]:
                self.roles.setdefault(ref, "gate_pulldown")
            for ref in bridge["snubbers"]:
                self.roles.setdefault(ref, "snubber")
            for ref in caps:
                self.roles.setdefault(ref, "bridge_cap")
            if bridge["shunt"]:
                self.roles.setdefault(bridge["shunt"], "shunt")

    def _pulldown(self, bridge: dict, resistor: str, other: str, fet: str, side: str, node: str) -> None:
        bridge["pulldowns"].append(resistor)
        if side == "high" and other != node and self.is_ground_name(other):
            start = f"schematic: gate pull-down {resistor} of the high-side FET "
            if not any(text.startswith(start) for text in self.findings):       # once per resistor (parallel FETs)
                self.findings.append(f"{start}{fet} returns to {leaf_name(other)}, not to the phase node "
                                     f"{leaf_name(node)} (HR-PWR-03)")

    def _pair_up(self, highs: List[str], lows: List[str], fets: dict) -> List[Tuple[str, str]]:
        """Parallel FETs: one half bridge per FET pair - nearest pairs on a placed board, reference order else."""
        if len(highs) == 1 or len(lows) == 1:
            count = max(len(highs), len(lows))
            return [(highs[i % len(highs)], lows[i % len(lows)]) for i in range(count)]
        pairs, free = [], list(lows)
        for high in highs:
            if not free:
                free = list(lows)
            def gap(low):
                d = self.distance((high, fets[high]["s_pin"]), (low, fets[low]["d_pin"]))
                return (0, d) if d is not None else (1, 0.0)
            best = min(free, key=lambda low: (gap(low), netlist_module._ref_key(low)))
            free.remove(best)
            pairs.append((high, best))
        return pairs

    def _snubbers(self, node: str, rails: set) -> List[str]:
        """RC snubbers and bare capacitors from the phase node to a rail of the bridge."""
        found = []
        for ref, other in self.series.get(node, []):
            cls = self.part_class(ref)
            if cls == "capacitor" and other in rails:
                found.append(ref)
            elif cls in ("resistor", "capacitor") and other not in rails and len(self.nets.get(other, [])) == 2:
                for second, far in self.series.get(other, []):
                    if second != ref and far in rails and {cls, self.part_class(second)} == {"resistor", "capacitor"}:
                        found += [ref, second]
        return sorted(set(found), key=netlist_module._ref_key)

    def is_ground_name(self, net: Optional[str]) -> bool:
        """Ground by name alone (used before the nets are classified)."""
        return bool(net) and (self.cls.get(net) == "gnd" or bool(GROUND_NAME.match(self.leaf.get(net, ""))))

    def find_shunts(self) -> None:
        for ref in sorted(self.parts, key=netlist_module._ref_key):
            part = self.parts[ref]
            value = self.ohms(ref)
            if part["class"] != "resistor" or ref not in self.two_nets or not part.get("on_board", True):
                continue
            if value is not None and not 0 < value <= SHUNT_MAX_OHM:
                continue
            net_a, net_b = self.two_nets[ref]
            amplifier, sense = None, []
            for net in (net_a, net_b):
                found = self._sense_input(net, ref)
                if found:
                    amplifier = amplifier or found[0]
                    sense.append(found[1])
            in_bridge = any(ref == bridge["shunt"] for bridge in self.bridges) or any(
                bridge["switch_net"] in (net_a, net_b) for bridge in self.bridges)
            if value is None:
                # no value on the part: only an amplifier across BOTH ends in a power path makes it a shunt
                if not (amplifier and len(sense) == 2 and len(set(sense)) == 2 and in_bridge):
                    continue
            elif amplifier is None and not in_bridge:
                continue
            pads = sorted((self.parts[ref].get("pins") or {}).keys())
            if any(ref == bridge["shunt"] for bridge in self.bridges):
                position = "low_side"                     # between the low FET's source and the return: in the loop
            elif any(bridge["switch_net"] in (net_a, net_b) for bridge in self.bridges):
                position = "phase"                        # in the phase line: not in the commutation loop
            elif any(bridge["supply_net"] in (net_a, net_b) for bridge in self.bridges):
                position = "supply"
            else:
                position = "other"
            self.shunts.append({"ref": ref, "pads": pads[:2], "sense_nets": sense, "amplifier": amplifier,
                                "nets": [net_a, net_b], "ohms": value, "position": position})
            self.roles[ref] = "shunt"
            if amplifier:
                self.roles.setdefault(amplifier, "sense_amplifier")

    def _sense_input(self, net: str, shunt: str) -> Optional[Tuple[str, str]]:
        """(amplifier, net at its input) when an amplifier input hangs on `net`, directly or through one resistor."""
        def amp_on(candidate: str) -> Optional[str]:
            for ref, number in self.nodes(candidate):
                cls = self.part_class(ref)
                roles = self.role_of(ref, number)
                name = self.pin_name(ref, number)
                if cls in ("current_sense_amp", "opamp", "comparator") and (
                        {"in+", "in-"} & set(roles) or name in ("+", "-", "IN+", "IN-", "INP", "INN", "VIN+", "VIN-", "RS+", "RS-")):
                    return ref
                if cls in ("gate_driver", "driver", "unknown") and re.match(r"^(SR[AB]?[HL]?|SENSE?[AB12PN+\-]?|CS[PN+\-]|ISEN\w*|SN|SP|CSP|CSN)$", name):
                    return ref
            return None
        direct = amp_on(net)
        if direct:
            return direct, net
        for resistor, other in self.series.get(net, []):
            if resistor == shunt or self.part_class(resistor) != "resistor" or self.is_ground_name(other):
                continue
            value = self.ohms(resistor)
            if value is not None and value > 100e3:
                continue
            behind = amp_on(other)
            if behind:
                return behind, other
        return None

    def find_crystals(self) -> None:
        for ref in sorted(self.parts, key=netlist_module._ref_key):
            part = self.parts[ref]
            if part["class"] != "crystal" or not part.get("on_board", True):
                continue
            legs = [net for net in self.nets_of_part(ref) if not self.is_ground_name(net)]
            if not legs:
                continue
            load = sorted({cap for net in legs for cap, other in self.series.get(net, [])
                           if self.part_class(cap) == "capacitor" and self.is_ground_name(other)},
                          key=netlist_module._ref_key)
            users: Dict[str, int] = {}
            reach = set(legs)
            for net in legs:                              # a damping resistor between crystal and oscillator pin
                for resistor, other in self.series.get(net, []):
                    value = self.ohms(resistor)
                    if self.part_class(resistor) == "resistor" and (value is None or value <= SERIES_R_MAX_OHM) \
                            and not self.is_ground_name(other) and other not in legs:
                        reach.add(other)
            for net in reach:
                for other_ref, _number in self.nodes(net):
                    if other_ref != ref and self.is_ic(other_ref):
                        users[other_ref] = users.get(other_ref, 0) + 1
            ic = max(users, key=lambda r: (users[r], len(self.parts[r]["pins"]))) if users else None
            self.crystals.append({"ref": ref, "nets": sorted(legs), "load_caps": load, "ic": ic,
                                  "reach": sorted(reach - set(legs))})
            self.roles[ref] = "crystal"
            for cap in load:
                self.roles[cap] = "load_cap"

    # ------------------------------------------------------------------ 4. supplies
    def supply_pins_on(self, net: str) -> List[Tuple[str, str, str]]:
        """IC pins on the net that take or give supply current: [(ref, pin, why)]."""
        found = []
        for ref, number in self.nodes(net):
            cls = self.part_class(ref)
            if cls in ("capacitor", "resistor", "test_point", "mechanical", "connector", "led", "switch", "diode",
                       "inductor", "ferrite_bead", "fuse", "jumper", "net_tie", "crystal", "resistor_network"):
                continue
            name, kind, roles = self.pin_name(ref, number), self.pin_type(ref, number), self.role_of(ref, number)
            if GROUND_PIN.match(name):
                continue
            if kind in ("power_in", "power_out"):
                found.append((ref, number, f"pin {ref}.{number} '{name}' ({kind.replace('_', ' ')})"))
            elif cls in REGULATORS and {"in", "out"} & set(roles):
                found.append((ref, number, f"pin {ref}.{number} '{name}' of the {cls}"))
            elif {"vdd", "v+", "vcap"} & set(roles) and SUPPLY_PIN.match(name):
                found.append((ref, number, f"supply pin {ref}.{number} '{name}'"))
            elif self.is_ic(ref) and SUPPLY_PIN.match(name) and kind in ("", "passive") and name not in ("IN", "OUT", "VI", "VO", "VS", "VB"):
                found.append((ref, number, f"supply pin {ref}.{number} '{name}'"))
        return found

    def find_supplies(self) -> None:
        bridge_supply = {bridge["supply_net"] for bridge in self.bridges}
        bridge_return = {bridge["return_net"] for bridge in self.bridges if not self.is_ground(bridge["return_net"])}
        regulator_out: Dict[str, str] = {}
        for converter in self.converters:
            if converter["vout_net"]:
                regulator_out[converter["vout_net"]] = f"output of the converter {converter['ic']} (through {converter['inductor']})"
        for ref, part in self.parts.items():
            if part["class"] == "ldo":
                for number in self.role_pins(ref, "out"):
                    net = self.net_of(ref, number)
                    if net:
                        regulator_out.setdefault(net, f"output of the regulator {ref} ({part['value'][:20]})")
        for net, nodes in self.nets.items():
            if net in self.cls:
                continue
            leaf = self.leaf[net]
            pins = self.supply_pins_on(net)
            named = bool(SUPPLY_NAME.match(leaf)) or voltage_of_name(net) is not None
            analog_hint = bool(ANALOG_TOKENS & self.stems[net]) or bool(ANALOG_NAME.search(leaf))
            control_hint = bool(CONTROL_TOKENS & self.stems[net])
            opamp_out = any(self.part_class(ref) in ("opamp", "vref") and (
                "out" in self.role_of(ref, number) or self.pin_type(ref, number) == "output") for ref, number in nodes)
            caps = [ref for ref, other in self.series.get(net, []) if self.part_class(ref) == "capacitor" and self.is_ground(other)]
            connectors = [ref for ref, _number in nodes if self.part_class(ref) == "connector"]
            evidence = []
            if net in regulator_out:
                evidence.append(regulator_out[net])
            if pins:
                evidence.append(f"feeds {len(pins)} supply pins ({'; '.join(p[2] for p in pins[:2])}{' ...' if len(pins) > 2 else ''})")
            if named:
                evidence.append(f"net name {leaf_name(net)}")
            if net in bridge_supply:
                evidence.append("supply of a half bridge (drain of the high-side FET)")
            if net in bridge_return:
                evidence.append("return of a half bridge (source of the low-side FET, through the shunt)")
            is_supply = False
            if net in bridge_supply or net in bridge_return or net in regulator_out:
                is_supply = True
            elif (analog_hint or control_hint) and not pins:
                is_supply = False                         # VBAT_ADC, 5V_SENSE, VPP_ON: about a voltage, not a rail
            elif opamp_out and not pins:
                is_supply = False                         # a reference made by an amplifier
            elif pins and (named or caps or len(pins) >= 2 or connectors):
                is_supply = True
            elif named and (connectors or (caps and len(nodes) >= 3)):
                is_supply = True                          # a name alone is not enough: something must hang on it
                evidence.append(f"{len(caps)} capacitors to ground" if caps else "fed from a connector")
            if not is_supply:
                continue
            filtered = self._filtered_analog_supply(net, pins)
            if filtered:
                self.mark(net, "analog", filtered, "high", evidence + ["analog supply pins only"])
                self.volts.setdefault(net, voltage_of_name(net))
                continue
            if net in bridge_supply or net in bridge_return:
                cls = "high_current"
                reason = "high-current: " + "; ".join(evidence)
            else:
                cls = "power_rail"
                reason = "supply rail: " + "; ".join(evidence)
            confidence = "high" if (pins or net in regulator_out or net in bridge_supply) else "medium"
            if self.mark(net, cls, reason, confidence, evidence):
                self.supply.append(net)
                self.volts.setdefault(net, voltage_of_name(net))
        self._supply_through_series()

    def _filtered_analog_supply(self, net: str, pins: List[Tuple[str, str, str]]) -> Optional[str]:
        """'filtered analog supply ...' when the net feeds only analog supply pins and hangs on a rail through a
        ferrite bead, an inductor or a small resistor (VDDA / VREF+ behind a filter)."""
        if not pins or not all(ANALOG_SUPPLY_PIN.match(self.pin_name(ref, number)) for ref, number, _why in pins):
            return None
        for ref, other in self.series.get(net, []):
            cls = self.part_class(ref)
            value = self.ohms(ref)
            if cls in ("ferrite_bead", "inductor") or (cls == "resistor" and value is not None and value <= 100.0):
                if other in self.nets and not self.is_ground_name(other):
                    names = ", ".join(f"{r}.{n} '{self.pin_name(r, n)}'" for r, n, _w in pins[:3])
                    return (f"filtered analog supply: feeds only analog supply pins ({names}) and hangs on "
                            f"{leaf_name(other)} through {self.describe(ref)}")
        return None

    def _supply_through_series(self) -> None:
        """A supply continues through a fuse, a ferrite bead, a net tie or a 0-ohm link: the net behind it is a
        supply too when it has no other class (VBUS_RAW -> fuse -> VBUS)."""
        changed = True
        while changed:
            changed = False
            for net in list(self.supply):
                for ref, other in self.series.get(net, []):
                    if other in self.cls or other not in self.nets:
                        continue
                    cls = self.part_class(ref)
                    value = self.ohms(ref)
                    link = cls in ("fuse", "ferrite_bead", "net_tie", "jumper") or (cls == "resistor" and value is not None and value <= 0.5)
                    if not link or len(self.nets[other]) < 2:
                        continue
                    filtered = self._filtered_analog_supply(other, self.supply_pins_on(other))
                    if filtered:
                        self.mark(other, "analog", filtered, "high", ["analog supply pins only"])
                        self.volts.setdefault(other, self.volts.get(net))
                        continue
                    reason = (f"{'high-current' if self.cls[net] == 'high_current' else 'supply rail'}: continues "
                              f"{leaf_name(net)} through {self.describe(ref)}")
                    if self.mark(other, self.cls[net], reason, "medium", [f"in series with {leaf_name(net)} ({ref})"]):
                        self.supply.append(other)
                        self.volts.setdefault(other, self.volts.get(net))
                        changed = True

    # ------------------------------------------------------------------ 5. signals
    def find_switch_nodes(self) -> None:
        for converter in self.converters:
            net = converter["switch_net"]
            self._force(net, "switch_node", f"switch node of the converter {converter['ic']}: pin {converter['ic']}."
                        f"{converter['sw_pin']} '{self.pin_name(converter['ic'], converter['sw_pin'])}' drives the "
                        f"inductor {converter['inductor']}", ["converter switch pin", f"inductor {converter['inductor']}"])
        for bridge in self.bridges:
            net = bridge["switch_net"]
            self._force(net, "switch_node", f"phase node of a half bridge: source of {bridge['high']} and drain of "
                        f"{bridge['low']}", ["half-bridge phase node"])
        for shunt in self.shunts:                         # the motor side of an in-line phase shunt swings with the phase
            net_a, net_b = shunt["nets"]
            for near, far in ((net_a, net_b), (net_b, net_a)):
                if self.cls.get(near) == "switch_node" and far in self.nets and self.cls.get(far) != "gnd" \
                        and far not in self.supply:
                    self._force(far, "switch_node", f"phase node behind the shunt {shunt['ref']} "
                                f"({_mohm(shunt['ohms'])}) of {leaf_name(near)}", [f"in series with a phase node ({shunt['ref']})"])

    def _force(self, net: str, cls: str, reason: str, evidence: Sequence[str]) -> None:
        """A structural class that wins over a class given by weaker evidence before."""
        if not net or net not in self.nets or self.cls.get(net) == "gnd":
            return
        if len(self.nets[net]) <= 1:
            return
        for text in evidence:
            self.note(net, text)
        if net in self.supply and cls != self.cls.get(net):
            self.supply.remove(net)
        self.cls[net], self.reason[net], self.confidence[net] = cls, reason, "high"

    def find_gate_drive(self) -> None:
        gate_nets = {}
        for bridge in self.bridges:
            for side in ("high", "low"):
                gate_nets[bridge["gate_nets"][side]] = (bridge[side], side)
        for net, (fet, side) in gate_nets.items():
            self._force(net, "gate_drive", f"gate of the {side}-side FET {fet} of a half bridge", [f"gate pin of {fet}"])
            for resistor, other in self.series.get(net, []):          # the driver side of the gate resistor
                if self.part_class(resistor) == "resistor" and other in self.nets and not self.is_ground(other) \
                        and other not in self.supply and self.cls.get(other) != "switch_node":
                    self._force(other, "gate_drive", f"gate drive of {fet} in front of the gate resistor {resistor}",
                                [f"gate resistor {resistor}"])
        for ref, part in self.parts.items():
            if part["class"] != "gate_driver":
                continue
            self.roles.setdefault(ref, "gate_driver")
            for role, label in (("ho", "high-side output"), ("lo", "low-side output"), ("vb", "bootstrap supply")):
                for number in self.role_pins(ref, role):
                    net = self.net_of(ref, number)
                    if net and not self.is_ground(net) and self.cls.get(net) not in ("switch_node",) and net not in self.supply:
                        self._force(net, "gate_drive", f"{label} of the gate driver {ref}: pin {ref}.{number} "
                                    f"'{self.pin_name(ref, number)}'", [f"gate driver pin {self.pin_name(ref, number)}"])
        for converter in self.converters:                 # the bootstrap node of a converter rides on its switch node
            boot_pins = self.role_pins(converter["ic"], "bst") + self.role_pins(converter["ic"], "sw")
            for number in boot_pins:
                net = self.net_of(converter["ic"], number)
                if number == converter["sw_pin"] or net == converter["switch_net"]:
                    continue
                if net and net not in self.cls and len(self.nets.get(net, [])) <= 3:
                    self.mark(net, "gate_drive", f"bootstrap node of the converter {converter['ic']}: pin "
                              f"{converter['ic']}.{number} '{self.pin_name(converter['ic'], number)}', capacitor to the "
                              f"switch node", "high", ["bootstrap pin"])

    def find_crystal_nets(self) -> None:
        for crystal in self.crystals:
            ic = f" of {self.describe(crystal['ic'])}" if crystal["ic"] else ""
            for net in crystal["nets"]:
                self._force(net, "clock_crystal", f"crystal leg: pin of the crystal {crystal['ref']} "
                            f"({self.parts[crystal['ref']]['value'][:20]}){ic}", [f"crystal {crystal['ref']}"])
            for net in crystal["reach"]:
                if self.cls.get(net) in (None, "slow_digital") and net not in self.supply:
                    self._force(net, "clock_crystal", f"oscillator pin{ic} behind the damping resistor of the crystal "
                                f"{crystal['ref']}", [f"crystal {crystal['ref']} through a series resistor"])
        for ref, part in self.parts.items():
            if part["class"] != "oscillator":
                continue
            for number, pin in part["pins"].items():
                net = self.net_of(ref, number)
                if net and net not in self.cls and pin["type"] in ("output", "tri_state") and len(self.nets[net]) > 1:
                    self.mark(net, "clock_crystal", f"clock output of the oscillator {ref}: pin {ref}.{number} "
                              f"'{pin_label(pin['name'])}'", "high", [f"oscillator {ref}"])

    def find_pairs(self) -> None:
        found: Dict[Tuple[str, str], Dict[str, str]] = {}          # (kind, stem) -> {"p": net, "n": net}
        why: Dict[str, str] = {}

        def add(kind: str, stem: str, sign: str, net: str, evidence: str) -> None:
            if net in self.cls and self.cls[net] not in ("slow_digital",) or len(self.nets[net]) < 2:
                return
            side = "p" if sign in ("+", "P", "H") else "n"
            slot = found.setdefault((kind, stem), {})
            if side not in slot:
                slot[side] = net
                why[net] = evidence

        for net in self.nets:
            leaf = self.leaf[net]
            match = USB_NAME.match(leaf)
            if match and (match.group("usb") or "USB" in net.upper() or leaf in ("D+", "D-", "DP", "DM")):
                add("usb", match.group("stem") + (match.group("usb") or ""), match.group("sign"), net, f"net name {leaf_name(net)}")
                continue
            match = CAN_NAME.match(leaf)
            if match:
                add("can", match.group("stem"), match.group("sign"), net, f"net name {leaf_name(net)}")
                continue
            match = ETH_NAME.match(leaf)
            if match:
                add("ethernet", match.group("stem") + match.group("dir"), match.group("sign"), net, f"net name {leaf_name(net)}")
        for ref, part in self.parts.items():              # pins named D+ / D- of USB parts, CANH / CANL, A / B
            cls = part["class"]
            text = f"{part.get('value', '')} {part.get('lib_id', '')} {part.get('description', '')}".upper()
            for number, pin in part["pins"].items():
                net = self.net_of(ref, number)
                if not net or net not in self.nets:
                    continue
                name = pin_label(pin["name"])
                if re.match(r"^(USB[_.]?)?D[+\-]$|^USB[_.]?D[PM]$|^D[PM]\d?$", name) and (
                        "USB" in text or "USB" in name or cls in ("mcu", "connector")):
                    sign = "+" if name.rstrip("0123456789")[-1] in "+P" else "-"
                    add("usb", f"@{ref}", sign, net, f"pin {ref}.{number} '{name}' of the {self.describe(ref)}")
                elif name in ("CANH", "CANL", "CAN_H", "CAN_L"):
                    add("can", f"@{ref}", "H" if name.endswith("H") else "L", net, f"pin {ref}.{number} '{name}' of the {self.describe(ref)}")
                elif cls == "transceiver" and part.get("subclass") == "rs485" and name in ("A", "B"):
                    add("rs485", f"@{ref}", "+" if name == "A" else "-", net, f"pin {ref}.{number} '{name}' of the {self.describe(ref)}")
        seen = set()
        for (kind, stem), slot in sorted(found.items(), key=lambda item: (item[0][0], item[0][1].startswith("@"), item[0][1])):
            if "p" not in slot or "n" not in slot or slot["p"] == slot["n"]:
                continue
            p_net, n_net = slot["p"], slot["n"]
            if p_net in seen or n_net in seen:
                continue
            seen.update((p_net, n_net))
            target = float(self.kb.pref["impedance"]["targets_ohm"][TARGET_OHM[kind]])
            self.pairs.append({"p": p_net, "n": n_net, "kind": kind, "z_diff_ohm": target})
            title = {"usb": "USB data pair", "can": "CAN bus pair", "ethernet": "Ethernet pair", "rs485": "RS-485 pair"}[kind]
            for net, other in ((p_net, n_net), (n_net, p_net)):
                self._force(net, "diff_pair", f"{title} with {leaf_name(other)}: {why[net]}", [why[net]])
                self.pair[net] = other

    def find_current_sense(self) -> None:
        for shunt in self.shunts:
            for net in shunt["sense_nets"]:
                if net in self.nets and self.cls.get(net) in (None, "slow_digital", "analog"):
                    self._force(net, "current_sense", f"current sense: input of the amplifier {shunt['amplifier']} from "
                                f"the shunt {shunt['ref']} ({_mohm(shunt['ohms'])})",
                                [f"shunt {shunt['ref']}", f"amplifier {shunt['amplifier']}"])
                else:
                    self.note(net, f"Kelvin tap of the shunt {shunt['ref']} for the amplifier {shunt['amplifier']}")

    def find_fast(self) -> None:
        # nets that are siblings of an SPI net: W_CLK beside W_MISO / W_MOSI
        prefixes = {}
        for net in self.nets:
            data = SPI_DATA & self.stems[net]
            if data:
                leaf = self.leaf[net]
                for word in data:
                    position = leaf.find(word)
                    if position >= 0:
                        prefixes[leaf[:position]] = net
        for net, nodes in self.nets.items():
            if net in self.cls or len(nodes) < 2:
                continue
            leaf, stems = self.leaf[net], self.stems[net]
            context = bool({"SPI", "QSPI", "SDIO", "SDMMC", "FLASH", "OSPI"} & stems)
            spi_pins = [(ref, number) for ref, number in nodes
                        if self.part_class(ref) in ("memory", "sensor", "unknown", "mcu", "logic", "rf_module")
                        and SPI_PIN.match(self.pin_name(ref, number))]
            flash_pins = [(ref, number) for ref, number in spi_pins if self.part_class(ref) == "memory"
                          and not re.search(r"24C|24LC|24AA|M24C|CAT24|FM24|EEPROM", self.parts[ref]["value"].upper())]
            if SPI_DATA & stems:
                word = sorted(SPI_DATA & stems)[0]
                self.mark(net, "high_speed", f"SPI data: net name {leaf_name(net)} ({word})"
                          + self._pin_note(spi_pins), "high" if spi_pins else "medium", [f"net name {word}"])
            elif SPI_CLOCK & stems:
                self.mark(net, "high_speed", f"SPI clock: net name {leaf_name(net)}" + self._pin_note(spi_pins),
                          "high" if spi_pins else "medium", ["net name SCK"])
            elif context and re.search(r"(CLK|SCLK|SCK|(?<![A-Z])(SD|IO|D|DQ|DAT|DATA)\d|CMD)$", leaf) \
                    and not re.search(r"(CS|SS|NSS|CE)\d*$", leaf):
                kind = "clock" if re.search(r"(CLK|SCK)$", leaf) else "data"
                self.mark(net, "high_speed", f"fast serial bus {kind}: net name {leaf_name(net)}" + self._pin_note(spi_pins),
                          "high" if spi_pins else "medium", [f"net name {leaf_name(net)}"])
            elif flash_pins and not re.search(r"(CS|SS|NSS|CE|HOLD|WP|RESET)\d*$", leaf):
                ref, number = flash_pins[0]
                self.mark(net, "high_speed", f"SPI flash line: pin {ref}.{number} '{self.pin_name(ref, number)}' of the "
                          f"{self.describe(ref)}", "high", [f"memory pin {self.pin_name(ref, number)}"])
            elif VIDEO_NAME.search(leaf) and "LED" not in stems:
                self.mark(net, "high_speed", f"video signal: net name {leaf_name(net)}", "medium", [f"net name {leaf_name(net)}"])
            elif re.search(r"(CLK|CK)$", leaf) and any(leaf[:leaf.rfind(word)] in prefixes for word in ("SCLK", "CLK", "CK")
                                                       if leaf.endswith(word)):
                self.mark(net, "high_speed", f"SPI clock: net name {leaf_name(net)} beside the data nets of the same bus",
                          "medium", [f"net name {leaf_name(net)}"])
            elif CLOCK_NAME.search(leaf) and not SLOW_CLOCK.search(leaf):
                drivers = [f"{ref}.{number}" for ref, number in nodes if self.pin_type(ref, number) in ("output", "tri_state")]
                self.mark(net, "high_speed", f"clock: net name {leaf_name(net)}" + (f", driven by {drivers[0]}" if drivers else ""),
                          "medium", [f"net name {leaf_name(net)}"])

    def _pin_note(self, pins: List[Tuple[str, str]]) -> str:
        if not pins:
            return ""
        ref, number = pins[0]
        return f"; pin {ref}.{number} '{self.pin_name(ref, number)}' of the {self.describe(ref)}"

    def find_analog(self) -> None:
        for net, nodes in self.nets.items():
            if net in self.cls or len(nodes) < 2:
                continue
            stems = self.stems[net]
            words = sorted(ANALOG_TOKENS & stems)
            if not words and ANALOG_NAME.search(self.leaf[net]):
                words = ["A_IN"]
            evidence, reason = [], ""
            for ref, number in nodes:
                cls = self.part_class(ref)
                name, kind, roles = self.pin_name(ref, number), self.pin_type(ref, number), self.role_of(ref, number)
                if cls in ("opamp", "comparator") and not GROUND_PIN.match(name) and not {"v+", "v-"} & set(roles) \
                        and kind not in ("power_in",):
                    which = "output" if ("out" in roles or kind == "output") else "input"
                    reason = reason or f"analog: {which} of the {self.describe(ref)}, pin {ref}.{number} '{name}'"
                    evidence.append(f"{cls} pin {name or number}")
                elif cls == "current_sense_amp" and ({"out", "ref"} & set(roles) or kind == "output"):
                    reason = reason or f"analog: {'output' if 'out' in roles else 'reference'} of the current-sense amplifier {ref}, pin {ref}.{number} '{name}'"
                    evidence.append(f"current-sense amplifier pin {name}")
                elif cls == "vref" and kind in ("output", "power_out", "passive"):
                    reason = reason or f"analog: reference voltage from {self.describe(ref)}"
                    evidence.append("voltage reference")
                elif cls in ("potentiometer", "thermistor"):
                    reason = reason or f"analog: on the {self.describe(ref)}"
                    evidence.append(cls)
                elif cls in REGULATORS and "fb" in roles:
                    reason = reason or f"analog: feedback pin {ref}.{number} '{name}' of the {self.describe(ref)}"
                    evidence.append("regulator feedback pin")
                elif self.is_ic(ref) and re.match(r"^(ADC\w*|AIN\w*|AN\d+|VREF\w*|REF\w*|RT|COMP|SS|ISET|ILIM|RSET|CLAMP|SAG|AGC|BIAS\w*|VSENSE|ISENSE|CS[PN+\-])$", name):
                    reason = reason or f"analog: pin {ref}.{number} '{name}' of the {self.describe(ref)}"
                    evidence.append(f"analog pin {name}")
            if not reason and words:
                reason = f"analog: net name {leaf_name(net)} ({', '.join(words)})"
                evidence.append(f"net name {words[0]}")
                confidence = "medium"
            else:
                confidence = "high"
            if reason:
                if words and f"net name {words[0]}" not in evidence:
                    evidence.append(f"net name {words[0]}")
                self.mark(net, "analog", reason, confidence, evidence)

    def follow_series(self) -> None:
        """A fast, sensed or analog signal keeps its class through a series part: a damping resistor, a coupling
        capacitor, a ferrite bead. Followed for two steps at most, never into a supply or ground."""
        carry = ("high_speed", "diff_pair", "clock_crystal", "current_sense", "gate_drive")
        for _step in range(2):
            new = []
            for net in list(self.nets):
                cls = self.cls.get(net)
                if cls not in carry or len(self.nets[net]) < 2:
                    continue
                for ref, other in self.series.get(net, []):
                    if other not in self.nets or other in self.cls or len(self.nets[other]) < 2:
                        continue
                    part_cls = self.part_class(ref)
                    value = self.ohms(ref)
                    if part_cls == "resistor":
                        if value is None or value > SERIES_R_MAX_OHM:
                            continue
                    elif part_cls == "capacitor":
                        if cls in ("current_sense", "gate_drive", "clock_crystal"):
                            continue
                    elif part_cls not in ("ferrite_bead", "jumper", "net_tie"):
                        continue
                    new.append((other, cls, net, ref))
            if not new:
                break
            for other, cls, net, ref in new:
                title = cls.replace("_", " ")
                if self.mark(other, cls, f"{title}: continues {leaf_name(net)} through {self.describe(ref)}", "medium",
                             [f"in series with {leaf_name(net)} ({ref})"]):
                    if cls == "diff_pair":
                        self.pair[other] = None

    def the_rest(self) -> None:
        on_board = [ref for ref, part in self.parts.items() if part.get("on_board", True)]
        has_digital = any(self.is_digital(ref) for ref in on_board)
        analog_board = not has_digital and any(
            self.part_class(ref) in ANALOG_PARTS or (self.part_class(ref) == "unknown" and len(self.parts[ref]["pins"]) >= 3)
            for ref in on_board)
        for net, nodes in self.nets.items():
            if net in self.cls:
                continue
            classes = [self.part_class(ref) for ref, _number in nodes]
            digital = [(ref, number) for ref, number in nodes if self.is_digital(ref)]
            analog = [(ref, number) for ref, number in nodes if self.part_class(ref) in ANALOG_PARTS]
            kinds = sorted(set(classes))
            listed = ", ".join(kind.replace("_", " ") for kind in kinds[:4])
            if digital:
                ref, number = digital[0]
                name = self.pin_name(ref, number)
                kind = self.pin_type(ref, number).replace("_", " ") or "pin"
                self.mark(net, "slow_digital", f"slow digital: pin {ref}.{number} '{name}' ({kind}) of the {self.describe(ref)}; "
                          f"no evidence of a fast, analog or power function", "medium",
                          [f"part class {self.part_class(ref)}", f"pin type {kind}"])
            elif analog:
                ref, number = analog[0]
                self.mark(net, "analog", f"analog: on the {self.describe(ref)} and on no digital part", "medium",
                          [f"part class {self.part_class(ref)}"])
            elif analog_board:
                self.mark(net, "analog", f"analog: the board has no digital part; on the net: {listed}", "low",
                          [f"part classes {listed}", "no digital part on the board"])
            else:
                self.mark(net, "slow_digital", f"slow digital: only {listed} on the net; no evidence of another class",
                          "low", [f"part classes {listed}"])

    # ------------------------------------------------------------------ 7. overrides
    def apply_overrides(self) -> None:
        for net, cls in self.overrides.items():
            if net not in self.nets:
                self.findings.append(f"override: net {net} is not on the board (ignored)")
                continue
            if cls not in CLASSES:
                raise ClassifyError(f"override of {net}: '{cls}' is not one of the eleven classes")
            was = self.cls.get(net)
            self.cls[net] = cls
            self.reason[net] = f"user override ({self.user_source or 'argument'}): {cls}" + (f"; pcbx itself had {was}" if was and was != cls else "")
            self.confidence[net] = "high"
            self.note(net, "user override")
            if cls in ("power_rail", "high_current") and net not in self.supply:
                self.supply.append(net)
            if cls == "gnd" and net not in self.ground:
                self.ground.append(net)

    # ------------------------------------------------------------------ buses
    def find_buses(self) -> None:
        patterns = [re.compile(text) for text in self.kb.pref["bus_groups"]["patterns"]]
        groups: Dict[str, List[str]] = {}
        for net in self.nets:
            if len(self.nets[net]) < 2:
                continue
            leaf = self.leaf[net]
            name = None
            for pattern in patterns:
                found = pattern.search(leaf if not pattern.pattern.startswith("^/?") else "/" + leaf)
                if not found:
                    continue
                text = found.group(0).lstrip("/")
                if re.fullmatch(r"M\d+", text):
                    name = "MOTOR"
                elif re.fullmatch(r"(HO|LO)[123UVW]", text):
                    name = "GATE"
                else:
                    name = re.split(r"[_.]", text)[0]
                    name = re.sub(r"D[PM+\-]$", "", name) or "USB"
                break
            if name is None:
                data = (SPI_DATA | SPI_CLOCK) & self.stems[net]
                if data and self.cls.get(net) == "high_speed":
                    word = sorted(data)[0]
                    prefix = leaf[:leaf.find(word)].strip("_.-")
                    name = prefix if "SPI" in prefix else (f"{prefix}_SPI" if prefix else "SPI")
                elif self.cls.get(net) == "diff_pair":
                    kind = next((pair["kind"] for pair in self.pairs if net in (pair["p"], pair["n"])), None)
                    if kind:
                        stem = re.sub(r"[_.]?(D|CAN)?[_.]?[+\-PMNHL]$", "", leaf).strip("_.-")
                        name = kind.upper() + (f"_{stem}" if stem and stem != kind.upper() else "")
                elif {"SCL", "SDA"} & self.stems[net]:
                    word = "SCL" if "SCL" in self.stems[net] else "SDA"
                    prefix = leaf[:leaf.find(word)].strip("_.-")
                    name = prefix if "I2C" in prefix else (f"{prefix}_I2C" if prefix else "I2C")
            if name:
                groups.setdefault(name.upper(), []).append(net)
        # indexed groups between the same two parts: DQ0..DQ31 from the controller to the memory
        indexed: Dict[Tuple[str, Tuple[str, ...]], List[str]] = {}
        for net, nodes in self.nets.items():
            if any(net in members for members in groups.values()) or len(nodes) < 2 or self.cls.get(net) in ("gnd", "power_rail", "high_current"):
                continue
            found = BUS_GENERIC.match(self.leaf[net])
            if not found:
                continue
            ends = tuple(sorted({ref for ref, _n in nodes if self.is_ic(ref) or self.part_class(ref) == "connector"}))
            if len(ends) >= 2:
                indexed.setdefault((found.group("stem").strip("_.-"), ends[:2]), []).append(net)
        for (stem, _ends), members in indexed.items():
            if len(members) >= 4 and stem:
                groups.setdefault(stem, []).extend(members)
        for name, members in sorted(groups.items()):
            if len(members) < 2 and name not in ("DSHOT",):
                continue
            members = sorted(set(members), key=_natural)
            self.buses[name] = members
            for net in members:
                self.bus[net] = name

    # ------------------------------------------------------------------ capacitors and the pins they serve
    def associate_capacitors(self) -> None:
        load_caps = {cap: crystal["ref"] for crystal in self.crystals for cap in crystal["load_caps"]}
        taken: Dict[Tuple[str, str], int] = {}
        caps = [ref for ref, part in self.parts.items() if part["class"] == "capacitor" and ref in self.two_nets
                and part.get("on_board", True)]
        caps.sort(key=lambda ref: (self.farads(ref) or 0.0, netlist_module._ref_key(ref)))
        converter_out = {c["vout_net"]: c for c in self.converters if c["vout_net"]}
        for cap in caps:
            net_a, net_b = self.two_nets[cap]
            grounds = [net for net in (net_a, net_b) if self.is_ground(net)]
            hot = [net for net in (net_a, net_b) if not self.is_ground(net)]
            if not hot:
                continue
            value = self.farads(cap)
            sheet = self.parts[cap].get("sheet", "")
            candidates = []
            for net in hot:
                other_side = net_b if net == net_a else net_a
                for ref, number in self.nodes(net):
                    if ref == cap:
                        continue
                    score, role = self._anchor(ref, number, net, bool(grounds), value, converter_out, other_side)
                    if score <= 0:
                        continue
                    if cap in load_caps and ref == load_caps[cap]:
                        score, role = 120.0, "load_cap"
                    candidates.append((score, role, ref, number, net))
            if not candidates:
                continue
            placed = [(self.distance((cap, pad), (ref, number)), score, role, ref, number, net)
                      for score, role, ref, number, net in candidates
                      for pad in ((self._pad_for(cap, net),))]
            if all(entry[0] is not None for entry in placed):
                best = min(placed, key=lambda e: (e[0] / (e[1] / 100.0), -e[1], netlist_module._ref_key(e[3]), e[4]))
                distance, score, role, ref, number, net = best
            else:
                def rank(entry):
                    score, role, ref, number, net = entry
                    same_sheet = 15.0 if self.parts[ref].get("sheet", "") == sheet else 0.0
                    return (-(score + same_sheet - 40.0 * taken.get((ref, number), 0)), netlist_module._ref_key(ref),
                            _natural(number))
                score, role, ref, number, net = min(candidates, key=rank)
                distance = None
            taken[(ref, number)] = taken.get((ref, number), 0) + 1
            gnd_net = grounds[0] if grounds else ""
            entry = {"part": cap, "ic": ref, "pin": number, "net": net, "role": role,
                     "distance_mm": round(distance, 3) if distance is not None else None}
            self.support.append(entry)
            if grounds and role in ("decoupling", "bulk", "output_cap", "input_cap"):
                kind = "bulk" if (value or 0.0) > BULK_ABOVE_F else "small"
                self.decoupling.append({"cap": cap, "ic": ref, "pin": number, "net": net, "gnd_net": gnd_net,
                                        "kind": kind, "value_f": value})
                self.roles.setdefault(cap, "bulk" if kind == "bulk" else "decoupling")
            else:
                self.roles.setdefault(cap, role)
        for converter in self.converters:
            for key, net in (("input_cap_candidates", converter["vin_net"]), ("output_cap_candidates", converter["vout_net"])):
                converter[key] = sorted((ref for ref, other in self.series.get(net, [])
                                         if self.part_class(ref) == "capacitor" and self.is_ground(other)),
                                        key=netlist_module._ref_key)
        for converter in self.converters:
            ic, coil = converter["ic"], converter["inductor"]
            converter["input_caps"] = sorted((e["cap"] for e in self.decoupling if e["ic"] == ic and e["net"] == converter["vin_net"]),
                                             key=netlist_module._ref_key)
            converter["output_caps"] = sorted((e["cap"] for e in self.decoupling
                                               if e["net"] == converter["vout_net"] and e["ic"] in (coil, ic)),
                                              key=netlist_module._ref_key)
            for cap in converter["input_caps"]:
                self.roles[cap] = "input_cap"
            for cap in converter["output_caps"]:
                self.roles[cap] = "output_cap"

    def _pad_for(self, ref: str, net: str) -> str:
        for number in (self.parts.get(ref) or {}).get("pins", {}):
            if self.net_of(ref, number) == net:
                return number
        return ""

    def _anchor(self, ref: str, number: str, net: str, to_ground: bool, farads: Optional[float], converter_out: dict,
                other_side: str) -> Tuple[float, str]:
        """How strongly a capacitor on `net` belongs to this pin: (score, role). 0 = not an anchor."""
        cls = self.part_class(ref)
        if cls in NO_ANCHOR or cls == "connector" or cls == "diode":
            return 0.0, ""
        name, kind, roles = self.pin_name(ref, number), self.pin_type(ref, number), set(self.role_of(ref, number))
        bulk = (farads or 0.0) > BULK_ABOVE_F
        if GROUND_PIN.match(name) and kind == "power_in":
            return 0.0, ""
        if cls == "crystal":
            return (95.0, "load_cap") if to_ground else (0.0, "")
        if cls == "inductor":
            converter = converter_out.get(net)
            if converter and converter["inductor"] == ref and to_ground:
                return (300.0 if bulk else 70.0), "output_cap"
            return 0.0, ""
        if cls == "mosfet":
            return (50.0, "bulk" if bulk else "decoupling") if to_ground and ({"drain", "source"} & roles or name in ("D", "S")) else (0.0, "")
        if cls == "fuse":
            return (45.0, "bulk" if bulk else "decoupling") if to_ground else (0.0, "")
        if cls == "bjt":
            return 30.0, "filter"
        if cls == "protection":                           # a TVS or ESD array is on the rail, the capacitor is not its
            return (20.0, "bulk" if bulk else "decoupling") if to_ground else (0.0, "")
        if not self.is_ic(ref):
            return 0.0, ""
        power = kind in ("power_in", "power_out") or bool(SUPPLY_PIN.match(name) and (
            {"vdd", "in", "out", "v+", "vcap"} & roles or net in self.supply or ANALOG_SUPPLY_PIN.match(name)))
        if to_ground:
            if power:
                if cls in REGULATORS:
                    if bulk:                              # ACCEPTANCE E4: a bulk capacitor goes with its regulator
                        strong = "out" in roles or cls == "buck"
                        return (300.0 if strong else 150.0), "bulk"
                    # a regulator wants about 1 uF at its pins; a 100 nF capacitor is more likely an IC's own
                    return (110.0 if (farads or 0.0) >= 0.5e-6 else 80.0), "decoupling"
                return (90.0 if bulk else 100.0), "bulk" if bulk else "decoupling"
            if net in self.supply:
                return 55.0, "bulk" if bulk else "decoupling"
            return 60.0, "filter"
        if BOOT_PIN.match(name) or "bst" in roles or "vb" in roles:
            return 110.0, "bootstrap_cap"
        if self.cls.get(other_side) == "switch_node" and not (BOOT_PIN.match(name) or "bst" in roles):
            return 20.0, "coupling"
        return 70.0, "coupling"

    # ------------------------------------------------------------------ parts
    def part_table(self) -> Tuple[Dict[str, dict], Optional[str]]:
        mcus = [(len(part["pins"]), ref) for ref, part in self.parts.items() if part["class"] == "mcu" and part.get("on_board", True)]
        main = None
        if mcus:
            main = max(mcus, key=lambda item: (item[0], item[1]))[1]
        else:
            big = [(len(part["pins"]), ref) for ref, part in self.parts.items()
                   if part.get("on_board", True) and part["class"] in ("unknown", "logic", "rf_module")
                   and len(part["pins"]) >= 32
                   and sum(1 for pin in part["pins"].values() if pin["type"] == "bidirectional") >= 8]
            if big:
                main = max(big)[1]
                self.findings.append(f"no part of class mcu: the largest digital IC {main} "
                                     f"({self.parts[main]['value'][:24]}, {len(self.parts[main]['pins'])} pins) is taken as the main controller")
        if main:
            self.roles[main] = "main_controller"
        switch_nets = {net for net, cls in self.cls.items() if cls == "switch_node"}
        sensitive_nets = {net for net, cls in self.cls.items() if cls == "analog"
                          and re.search(r"ADC|AIN|VREF|REF", self.leaf[net] + " " + self.reason.get(net, "").upper())}
        table = {}
        for ref in sorted(self.parts, key=netlist_module._ref_key):
            part = self.parts[ref]
            if not part.get("on_board", True):
                continue
            cls = part["class"]
            nets = set(self.nets_of_part(ref))
            role = self.roles.get(ref, "")
            if not role:
                role = {"connector": "connector", "test_point": "test_point", "mechanical": "mounting", "ldo": "regulator",
                        "sensor": "sensor", "gate_driver": "gate_driver"}.get(cls, "")
            sensitive = cls in ("crystal", "oscillator", "vref") or (cls == "sensor" and part.get("subclass") in ("imu", "baro", "mag", None))
            if not sensitive and cls in ("resistor", "capacitor") and nets & sensitive_nets:
                sensitive = True
            noisy = role in ("converter", "converter_inductor", "high_side_fet", "low_side_fet") or (
                cls == "diode" and bool(nets & switch_nets))
            table[ref] = {"class": cls, "role": role, "sensitive": bool(sensitive), "noisy": bool(noisy)}
        return table, main

    # ------------------------------------------------------------------ voltages
    def voltages(self) -> None:
        """Volts of the supply nets: the owner's file, then the name, then the regulator that drives the net
        (fixed output voltage of the part), USB VBUS; a fuse or ferrite bead passes the voltage on."""
        for net in self.nets:
            if self.volts.get(net) is None and self.cls.get(net) in ("power_rail", "high_current"):
                self.volts[net] = voltage_of_name(net)
        outputs: Dict[str, str] = {}
        for converter in self.converters:
            if converter["vout_net"]:
                outputs[converter["ic"]] = converter["vout_net"]
        for ref, part in self.parts.items():
            if part["class"] == "ldo":
                for number in self.role_pins(ref, "out"):
                    if self.net_of(ref, number):
                        outputs[ref] = self.net_of(ref, number)
        for ref, net in outputs.items():
            fixed = self.parts[ref].get("vout_fixed")
            if fixed and self.volts.get(net) is None and net in self.nets:
                self.volts[net] = float(fixed)
                self.note(net, f"{float(fixed):g} V: fixed output of {self.describe(ref)}")
        for ref, part in self.parts.items():
            if part["class"] == "connector" and part.get("subclass") in ("usb", "usb_c"):
                for number, pin in part["pins"].items():
                    net = self.net_of(ref, number)
                    if net in self.nets and pin_label(pin["name"]).startswith("VBUS") and self.volts.get(net) is None \
                            and self.cls.get(net) in ("power_rail", "high_current"):
                        self.volts[net] = 5.0
                        self.note(net, f"5 V: VBUS of the USB connector {ref}")
        for _step in range(3):
            for net in list(self.nets):
                if self.volts.get(net) is None or self.cls.get(net) not in ("power_rail", "high_current"):
                    continue
                for ref, other in self.series.get(net, []):
                    if self.part_class(ref) in ("fuse", "ferrite_bead", "net_tie", "jumper") and other in self.nets \
                            and self.volts.get(other) is None and self.cls.get(other) in ("power_rail", "high_current", "analog"):
                        self.volts[other] = self.volts[net]
                        self.note(other, f"{self.volts[net]:g} V: same as {leaf_name(net)} through {ref}")
        for net, value in (self.user.get("voltages") or {}).items():       # the owner's word wins
            if net in self.nets:
                self.volts[net] = float(value)
                self.note(net, f"voltage {float(value):g} V from {self.user_source}")

    # ------------------------------------------------------------------ result
    def result(self) -> dict:
        from .run import sha256_of
        table, main = self.part_table()
        missing = [net for net in self.nets if net not in self.cls]
        if missing:
            raise ClassifyError(f"{len(missing)} nets were left without a class: {missing[:5]}")
        nets = {}
        for net in sorted(self.nets, key=_natural):
            pads = sum(len(self._pad_pos.get(node, [0])) for node in self.nets[net])
            nets[net] = {"class": self.cls[net], "reason": self.reason[net],
                         "evidence": list(self.evidence[net]) or [self.reason[net]],
                         "confidence": self.confidence.get(net, "low"), "bus": self.bus.get(net),
                         "pair": self.pair.get(net), "voltage_v": self.volts.get(net), "pads": pads}
        if self.nl.parity_count:
            parity = self.nl.parity
            self.findings.append(f"board and schematic differ: {len(parity['only_in_schematic'])} parts only in the "
                                 f"schematic, {len(parity['only_on_board'])} only on the board, "
                                 f"{len(parity['net_differences'])} pads with another net (netlist.json lists them)")
        self.findings.extend(self.nl.warnings)
        return {"schema": SCHEMA, "board": self.project.name, "pcb_sha256": sha256_of(self.project.pcb_path),
                "generated": now_iso(), "pcbx_version": __version__,
                "netlist_source": self.nl.source, "user_file": self.user_source or None,
                "nets": nets, "pairs": self.pairs, "buses": self.buses, "parts": table, "main_controller": main,
                "converters": self.converters, "half_bridges": self.bridges, "shunts": self.shunts,
                "crystals": [{key: value for key, value in crystal.items() if key != "reach"} for crystal in self.crystals],
                "decoupling": sorted(self.decoupling, key=lambda e: netlist_module._ref_key(e["cap"])),
                "support": sorted(self.support, key=lambda e: netlist_module._ref_key(e["part"])),
                "ground_nets": list(self.ground), "supply_nets": sorted(set(self.supply), key=_natural),
                "findings": self.findings}


def _mohm(ohms: Optional[float]) -> str:
    return "value not given" if ohms is None else f"{ohms * 1000:g} mohm"


def _natural(text: str):
    return [int(piece) if piece.isdigit() else piece.lower() for piece in re.split(r"(\d+)", text)]


def classify_nets(project, overrides: Optional[dict] = None) -> dict:
    """Classify every net of the board of `project` and find the circuit structures: the content of classes.json.

    overrides: {"classes": {net: class}} (or {net: class}) - they win over everything, like the `classes:` key of
    <project folder>/<stem>.pcbx.yaml or knowledge/boards/<stem>.yaml.
    """
    work = _Classifier(project, overrides)
    work.single_pads()
    work.find_converters()
    work.find_bridges()
    work.find_ground()
    work.find_shunts()
    work.find_crystals()
    work.find_supplies()
    work.find_switch_nodes()
    work.find_gate_drive()
    work.find_crystal_nets()
    work.find_pairs()
    work.find_current_sense()
    work.find_fast()
    work.find_analog()
    work.follow_series()
    work.the_rest()
    work.apply_overrides()
    work.find_buses()
    work.voltages()
    work.associate_capacitors()
    return work.result()


# --------------------------------------------------------------------------------------------- for people
def report_md(classes: dict) -> str:
    """classify_report.md: one line per net (net, class, reason), grouped by class, and the structures found."""
    titles = knowledge.load().pref["net_classes"]
    nets = classes["nets"]
    lines = [f"# Net classification - {classes['board']}\n",
             f"{len(nets)} nets, each with exactly one class and the evidence for it. Written by pcbx "
             f"{classes.get('pcbx_version', '')}; nets from the {classes.get('netlist_source', 'board')}"
             + (f"; the owner's file `{classes['user_file']}` was applied" if classes.get("user_file") else "") + ".\n"]
    counts = {name: sum(1 for entry in nets.values() if entry["class"] == name) for name in CLASSES}
    lines.append("| Class | Nets |\n|---|---:|")
    for name in CLASSES:
        lines.append(f"| {titles[name]['title']} (`{name}`) | {counts[name]} |")
    lines.append("")
    if classes.get("findings"):
        lines.append("## Findings\n")
        lines += [f"- {text}" for text in classes["findings"]]
        lines.append("")
    lines.append("## Structures\n")
    lines.append(f"- Main controller: {classes.get('main_controller') or 'none found'}")
    for converter in classes.get("converters", []):
        lines.append(f"- Converter {converter['ic']} ({converter.get('topology', 'buck')}): inductor {converter['inductor']}, switch node "
                     f"`{converter['switch_net']}`, in `{converter['vin_net']}`, out `{converter['vout_net']}`; input capacitors "
                     f"{', '.join(converter['input_caps']) or '-'}; output capacitors {', '.join(converter['output_caps']) or '-'}")
    for bridge in classes.get("half_bridges", []):
        lines.append(f"- Half bridge {bridge['high']} / {bridge['low']}: phase node `{bridge['switch_net']}`, supply "
                     f"`{bridge['supply_net']}`, return `{bridge['return_net']}`, shunt {bridge['shunt'] or '-'}, "
                     f"{len(bridge['caps'])} capacitors across it, pull-downs {', '.join(bridge['pulldowns']) or '-'}")
    for shunt in classes.get("shunts", []):
        lines.append(f"- Shunt {shunt['ref']}: amplifier {shunt['amplifier'] or '-'}, sense nets "
                     f"{', '.join('`' + net + '`' for net in shunt['sense_nets']) or '-'}")
    for crystal in classes.get("crystals", []):
        lines.append(f"- Crystal {crystal['ref']} of {crystal['ic'] or '-'}: {', '.join('`' + net + '`' for net in crystal['nets'])}; "
                     f"load capacitors {', '.join(crystal['load_caps']) or '-'}")
    for pair in classes.get("pairs", []):
        lines.append(f"- Pair ({pair['kind']}, {pair['z_diff_ohm']:g} ohm): `{pair['p']}` / `{pair['n']}`")
    for name, members in classes.get("buses", {}).items():
        lines.append(f"- Bus {name}: {len(members)} nets ({', '.join(members[:4])}{', ...' if len(members) > 4 else ''})")
    lines.append(f"- Capacitors tied to the pin they serve: {len(classes.get('support', []))}, of them "
                 f"{len(classes.get('decoupling', []))} supply decoupling / bulk")
    lines.append("")
    for name in CLASSES:
        members = [(net, entry) for net, entry in nets.items() if entry["class"] == name]
        if not members:
            continue
        lines.append(f"## {titles[name]['title']} (`{name}`) - {len(members)} nets\n")
        lines.append("| Net | Pads | Confidence | Reason |\n|---|---:|---|---|")
        for net, entry in members:
            reason = entry["reason"].replace("|", "\\|")
            lines.append(f"| `{net}` | {entry['pads']} | {entry['confidence']} | {reason} |")
        lines.append("")
    return "\n".join(lines)


def write_outputs(classes: dict, folder) -> Dict[str, Path]:
    """classes.json and classify_report.md in `folder`."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    json_path = write_json(folder / "classes.json", classes)
    md_path = folder / "classify_report.md"
    md_path.write_text(report_md(classes), encoding="utf-8")
    return {"json": json_path, "md": md_path}
