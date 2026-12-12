# Vendored unchanged from C:\\Users\\user\\Desktop\\kicad_plugin\\twinlib\\circuit.py (the owner's KiCad digital twin).
# Copy recorded in boards/SOURCES.md as sources/kicad_plugin/twinlib/circuit.py. Only this header was added.
# Reused by pcbx for part classification (docs/TASK_BRIEF.md: "REUSE working code from here").
"""
In-memory circuit: components, classification and nets with a few graph
queries that discovery, the SPICE compiler and the health checks share.
"""
from __future__ import annotations

import re
from collections import OrderedDict
from typing import Dict, Iterable, List, Optional, Tuple

from . import units
from .partlib import norm_pin_name, pin_name_set

GROUND_NAME_RE = re.compile(r"^(GND|GNDA|GNDD|GNDPWR|AGND|DGND|PGND|SGND|VSS|VSSA|0V|EARTH|GROUND)$",
                            re.IGNORECASE)

# two-terminal classes current can pass through at DC along a power path
SERIES_PASS = ("ferrite_bead", "fuse", "inductor", "jumper")


def short_name(net: str) -> str:
    """'/f4/IO/IE8' -> 'IE8'."""
    return str(net).rsplit("/", 1)[-1] if net else ""


class Circuit:
    def __init__(self, comps: "OrderedDict[str, dict]", classification: dict):
        self.comps = comps
        self.cls: Dict[str, dict] = classification["components"]
        self.nets: "OrderedDict[str, List[Tuple[str, str]]]" = OrderedDict()
        for ref, comp in comps.items():
            for pad, pin in comp["pins"].items():
                net = pin.get("net")
                if net:
                    self.nets.setdefault(net, []).append((ref, pad))
        self.ground = self._find_ground()

    # -- basic queries -----------------------------------------------------
    def klass(self, ref: str) -> str:
        return self.cls[ref]["class"] if ref in self.cls else "unknown"

    def rec(self, ref: str) -> dict:
        return self.cls[ref]

    def net_of(self, ref: str, pad: str) -> str:
        return self.comps[ref]["pins"].get(str(pad), {}).get("net", "")

    def pin(self, ref: str, pad: str) -> dict:
        return self.comps[ref]["pins"].get(str(pad), {})

    def pin_name(self, ref: str, pad: str) -> str:
        return norm_pin_name(self.pin(ref, pad).get("name", ""))

    def pin_type(self, ref: str, pad: str) -> str:
        return str(self.pin(ref, pad).get("type", "") or "")

    def nodes(self, net: str) -> List[Tuple[str, str]]:
        return self.nets.get(net, [])

    def refs_on(self, net: str) -> List[str]:
        out = []
        for ref, _pad in self.nodes(net):
            if ref not in out:
                out.append(ref)
        return out

    def is_unconnected(self, net: str) -> bool:
        return (not net) or net.startswith("unconnected-") or len(self.nodes(net)) <= 1

    def role_net(self, ref: str, role: str) -> str:
        """Net of a pin role (the most common net when the role has several pads)."""
        pads = self.cls[ref]["roles"].get(role) or []
        counts: Dict[str, int] = {}
        for p in pads:
            n = self.net_of(ref, p)
            if n:
                counts[n] = counts.get(n, 0) + 1
        if not counts:
            return ""
        return max(counts.items(), key=lambda kv: kv[1])[0]

    def role_pads(self, ref: str, role: str) -> List[str]:
        return list(self.cls[ref]["roles"].get(role) or [])

    def two_pin_nets(self, ref: str) -> Tuple[str, str]:
        """Nets of a two-terminal part in pad order ('' when a pad has no net)."""
        pads = list(self.comps[ref]["pins"].keys())
        a = self.net_of(ref, pads[0]) if len(pads) > 0 else ""
        b = self.net_of(ref, pads[1]) if len(pads) > 1 else ""
        return a, b

    def other_side(self, ref: str, net: str) -> Optional[str]:
        """For a two-terminal part with one pad on *net*: the other net."""
        a, b = self.two_pin_nets(ref)
        if len(self.comps[ref]["pins"]) != 2:
            return None
        if a == net and b != net:
            return b
        if b == net and a != net:
            return a
        return None

    # -- ground ------------------------------------------------------------
    def is_ground_name(self, net: str) -> bool:
        return bool(GROUND_NAME_RE.match(short_name(net)))

    def _find_ground(self) -> str:
        cands = [n for n in self.nets if self.is_ground_name(n)]
        if cands:
            # the reference ground is the biggest ground-named net
            return max(cands, key=lambda n: len(self.nets[n]))
        # no net is named like a ground: use the net most ground *pins* sit on
        counts: Dict[str, int] = {}
        for net, nodes in self.nets.items():
            for ref, pad in nodes:
                if self.pin_type(ref, pad).startswith("power_in") and \
                        re.match(r"^(GND|VSS|AGND|DGND|PGND|EP|VEE|V-)", self.pin_name(ref, pad)):
                    counts[net] = counts.get(net, 0) + 1
        if counts:
            return max(counts.items(), key=lambda kv: kv[1])[0]
        return ""

    def is_ground(self, net: str) -> bool:
        return bool(net) and net == self.ground

    # -- typed neighbours ----------------------------------------------------
    def parts_on(self, net: str, klass: str, exclude: Iterable[str] = ()) -> List[str]:
        ex = set(exclude)
        return [r for r in self.refs_on(net) if self.klass(r) == klass and r not in ex]

    def resistors_between(self, net_a: str, net_b: str) -> List[str]:
        out = []
        for r in self.parts_on(net_a, "resistor"):
            if self.other_side(r, net_a) == net_b:
                out.append(r)
        return out

    def ohms(self, ref: str) -> Optional[float]:
        return self.cls[ref].get("ohms")

    def parallel_ohms(self, refs: List[str]) -> Optional[float]:
        g = 0.0
        for r in refs:
            o = self.ohms(r)
            if o is None:
                return None
            if o == 0:
                return 0.0
            g += 1.0 / o
        return 1.0 / g if g > 0 else None

    def caps_to_ground(self, net: str) -> List[str]:
        return [c for c in self.parts_on(net, "capacitor")
                if self.other_side(c, net) == self.ground]

    def net_voltage_hint(self, net: str) -> Optional[float]:
        return units.voltage_from_name(net)

    def through_series_resistor(self, net: str, exclude: Iterable[str] = ()):
        """[(resistor, far net)] for resistors hanging on *net*."""
        ex = set(exclude)
        out = []
        for r in self.parts_on(net, "resistor"):
            if r in ex:
                continue
            far = self.other_side(r, net)
            if far:
                out.append((r, far))
        return out

    def mcu_pins_on(self, net: str) -> List[Tuple[str, str]]:
        return [(r, p) for r, p in self.nodes(net) if self.klass(r) == "mcu"]

    def connector_pins_on(self, net: str) -> List[Tuple[str, str]]:
        return [(r, p) for r, p in self.nodes(net) if self.klass(r) in ("connector", "test_point")]

    def pin_names(self, ref: str, pad: str) -> List[str]:
        return pin_name_set(self.pin(ref, pad).get("name", ""))
