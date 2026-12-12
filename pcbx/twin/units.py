# Vendored unchanged from C:\\Users\\user\\Desktop\\kicad_plugin\\twinlib\\units.py (the owner's KiCad digital twin).
# Copy recorded in boards/SOURCES.md as sources/kicad_plugin/twinlib/units.py. Only this header was added.
# Reused by pcbx for part classification (docs/TASK_BRIEF.md: "REUSE working code from here").
"""
Component value parsing (resistance / capacitance / inductance / voltage).

Each parser returns ``(value_in_SI_units, note)``.  ``value`` is ``None`` when
the text is not a value of that kind.  ``note`` is a human readable remark
when an interpretation had to be made (it ends up in the build report so no
assumption is silent), otherwise ``""``.
"""
from __future__ import annotations

import re
from typing import Optional, Tuple

_NUM = r"(\d+(?:[.,]\d+)?|[.,]\d+)"

# multiplier letters; for resistors 'M' is mega and 'm' is milli
_R_MULT = {"": 1.0, "r": 1.0, "R": 1.0, "k": 1e3, "K": 1e3, "M": 1e6, "m": 1e-3, "G": 1e9, "g": 1e9,
           "u": 1e-6, "µ": 1e-6}
_SI = {"f": 1e-15, "p": 1e-12, "n": 1e-9, "u": 1e-6, "µ": 1e-6, "μ": 1e-6, "m": 1e-3,
       "": 1.0, "k": 1e3, "K": 1e3, "M": 1e6}


def _clean(text) -> str:
    s = str(text or "").strip()
    for junk in ("\u03a9", "\u2126", "ohms", "ohm", "Ohms", "Ohm"):
        s = s.replace(junk, "")
    # decimal comma: "4,7uF", "4,7K"
    s = re.sub(r"(?<=\d),(?=\d)", ".", s.strip())
    # "2.2 k", "100 nF", "4.7 uH": a unit written with a space still belongs to the number
    s = re.sub(r"^(\d+(?:[.,]\d+)?)\s+([RrkKMmGgunpfµμ][FfHh]?)(?=$|[\s/,;])", r"\1\2", s.strip())
    # drop tolerance / voltage rating / dielectric suffixes: "10k 1%", "100n/50V", "10u X7R"
    s = re.split(r"[\s/,;]+", s)[0] if s else s
    return s


def _f(num: str) -> float:
    return float(num.replace(",", "."))


def parse_resistance(text) -> Tuple[Optional[float], str]:
    s = _clean(text)
    if not s:
        return None, ""
    # RKM code: 4k7, 4R7, R47, 1M5
    m = re.fullmatch(r"(\d*)([RrkKMmG])(\d+)", s)
    if m and (m.group(1) or m.group(3)):
        whole, letter, frac = m.group(1) or "0", m.group(2), m.group(3)
        return float(f"{whole}.{frac}") * _R_MULT[letter], ""
    m = re.fullmatch(_NUM + r"\s*([RrkKMmGgEe]?)", s)
    if m:
        letter = m.group(2)
        if letter in ("E", "e"):                     # 330E = 330 ohm
            letter = ""
        return _f(m.group(1)) * _R_MULT[letter], ""
    m = re.fullmatch(_NUM + r"\s*([kKMG])[Rr]", s)   # 10kR, 1MR: multiplier followed by R for ohm
    if m:
        return _f(m.group(1)) * _R_MULT[m.group(2)], ""
    return None, ""


def parse_capacitance(text, bare_unit: str = "uF") -> Tuple[Optional[float], str]:
    """``bare_unit`` decides what a number without any unit means.

    "uF" - the usual schematic shorthand (0.1 -> 0.1 µF); a note is returned
           because this is an interpretation.
    "F"  - SPICE convention (0.1 -> 0.1 F), what the original twin did.
    """
    s = _clean(text)
    if not s:
        return None, ""
    s = re.sub(r"[Ff]$", "", s) if not re.fullmatch(r"\d+(?:\.\d+)?f", s) else s
    m = re.fullmatch(r"(\d+)([pnuµμm])(\d+)", s)                 # 4u7, 2n2
    if m:
        return float(f"{m.group(1)}.{m.group(3)}") * _SI[m.group(2)], ""
    m = re.fullmatch(_NUM + r"\s*([fpnuµμm]?)", s)
    if m:
        num, unit = _f(m.group(1)), m.group(2)
        if unit:
            return num * _SI[unit], ""
        if bare_unit == "F":
            return num, ""
        return num * 1e-6, f"value '{text}' has no unit - read as {num:g} µF"
    return None, ""


def parse_inductance(text) -> Tuple[Optional[float], str]:
    s = _clean(text)
    if not s:
        return None, ""
    s = re.sub(r"[Hh]$", "", s)
    m = re.fullmatch(r"(\d+)[Rr](\d+)", s)                          # 2R2 = 2.2 µH
    if m:
        return float(f"{m.group(1)}.{m.group(2)}") * 1e-6, f"value '{text}' read as µH (RKM code)"
    m = re.fullmatch(r"(\d+)([pnuµμm])(\d+)", s)
    if m:
        return float(f"{m.group(1)}.{m.group(3)}") * _SI[m.group(2)], ""
    m = re.fullmatch(_NUM + r"\s*([pnuµμm]?)", s)
    if m:
        num, unit = _f(m.group(1)), m.group(2)
        if unit:
            return num * _SI[unit], ""
        return num, ""
    return None, ""


_V_PATTERNS = [
    # +3V3, 3V3, 1V8, +12V0
    (re.compile(r"(?<![A-Za-z0-9.])\+?(\d{1,2})[Vv](\d{1,2})(?![0-9A-Za-z])"),
     lambda m: float(f"{m.group(1)}.{m.group(2)}")),
    # +3.3V, 3.3v, +5V, 12V, 24VDC, -12V, +5VA (analog), +5VD (digital)
    (re.compile(r"(?<![A-Za-z0-9.])([+-]?\d{1,3}(?:\.\d+)?)\s*[Vv](?:DC|dc|A|D|P|SB)?(?![0-9A-Za-z])"),
     lambda m: float(m.group(1))),
    # V3P3, 1P8V
    (re.compile(r"(?<![A-Za-z0-9])[Vv](\d)[Pp](\d)(?![0-9])"),
     lambda m: float(f"{m.group(1)}.{m.group(2)}")),
    (re.compile(r"(?<![A-Za-z0-9])(\d)[Pp](\d)[Vv](?![0-9A-Za-z])"),
     lambda m: float(f"{m.group(1)}.{m.group(2)}")),
]


def voltage_from_name(name) -> Optional[float]:
    """Nominal voltage encoded in a net / power symbol name, if any.

    "+3V3" -> 3.3, "3v3-LDO1" -> 3.3, "12v" -> 12.0, "+5V_USB" -> 5.0,
    "VBUS" -> 5.0 (USB specification), "GND" -> 0.0, "VCC" -> None.
    """
    if not name:
        return None
    s = str(name).rsplit("/", 1)[-1]
    up = s.upper()
    if re.fullmatch(r"(A|D|P)?GND\w*|VSS\w*|0V|EARTH|GNDA|GNDD|GNDPWR", up):
        return 0.0
    tokens = re.split(r"[_\-\s]+", s)
    for tok in [s] + tokens:
        for rx, conv in _V_PATTERNS:
            m = rx.search(tok)
            if m:
                try:
                    return conv(m)
                except ValueError:
                    continue
    if re.fullmatch(r"V?USB|VBUS\w*|USB_?VBUS|USB_?5V|VUSB\w*", up):
        return 5.0
    return None


def fmt_eng(value: float, unit: str = "") -> str:
    """Engineering notation for reports: 0.0047 -> '4.7 m'."""
    if value == 0:
        return f"0 {unit}".strip()
    for mult, prefix in ((1e9, "G"), (1e6, "M"), (1e3, "k"), (1.0, ""), (1e-3, "m"),
                         (1e-6, "µ"), (1e-9, "n"), (1e-12, "p")):
        if abs(value) >= mult:
            return f"{value / mult:.4g} {prefix}{unit}".strip()
    return f"{value:.3g} {unit}".strip()


def parse_number(text) -> Optional[float]:
    """Plain or SI-suffixed number: 5m -> 0.005, 10u -> 1e-5, 2.5k -> 2500, 1e-3, "20 ms" -> 0.02.
    A trailing unit (s, V, A, Hz, F, H) is ignored.  None when it is not a number."""
    s = str(text if text is not None else "").strip().replace(" ", "")
    if not s:
        return None
    try:
        return float(s)
    except ValueError:
        pass
    m = re.fullmatch(_NUM + r"(?:[eE]([+-]?\d+))?(meg|Meg|MEG|[fpnuµμmkKMG]?)(?:s|S|V|A|Hz|F|H)?", s)
    if not m:
        return None
    val = _f(m.group(1))
    if m.group(2):
        val *= 10.0 ** int(m.group(2))
    mult = m.group(3)
    if mult.lower() == "meg":
        return val * 1e6
    table = dict(_SI)
    table["G"] = 1e9
    return val * table.get(mult, 1.0)


# ---------------------------------------------------------------------------
# value of a component, wherever the designer wrote it
# ---------------------------------------------------------------------------
_VALUE_FIELDS = {
    "resistance": ("Resistance", "Val", "Value", "Comment", "Ohms", "Resistor"),
    "capacitance": ("Capacitance", "Val", "Value", "Comment", "Capacitor"),
    "inductance": ("Inductance", "Val", "Value", "Comment", "Inductor"),
}
_PACKAGE_TOKEN = re.compile(r"^[A-Za-z]{0,4}(01005|0201|0402|0603|0805|1008|1206|1210|1806|1812|2010|2512)$")
_STRICT = {
    # tokens inside a part number: a number with an explicit multiplier / unit, nothing else
    "resistance": re.compile(r"^\d+(?:[.,]\d+)?(?:[RKkMG]\d*|[Oo]hm|[RKkM]?\u03a9)$"),
    "capacitance": re.compile(r"^\d+(?:[.,]\d+)?[pnuPNU\u00b5\u03bc](?:\d+)?[Ff]?$"),
    "inductance": re.compile(r"^\d+(?:[.,]\d+)?[nuNUm\u00b5\u03bc](?:\d+)?[Hh]$"),
}


def _parse_kind(kind: str, text, bare_cap_unit: str):
    if kind == "resistance":
        return parse_resistance(text)
    if kind == "capacitance":
        return parse_capacitance(text, bare_cap_unit)
    return parse_inductance(text)


def _strict_token(kind: str, tok: str) -> Optional[float]:
    if not tok or _PACKAGE_TOKEN.match(tok) or not _STRICT[kind].match(tok):
        return None
    t = tok
    if kind in ("capacitance", "inductance"):
        # part numbers write units in capitals: 100NF, 2.2UF, 10UH
        t = re.sub(r"[PNU]", lambda m: m.group(0).lower(), tok)
        t = re.sub(r"[FH]$", lambda m: m.group(0).lower(), t)
    v, _ = _parse_kind(kind, t, "uF")
    return v


def component_value(kind: str, comp: dict, bare_cap_unit: str = "uF") -> Tuple[Optional[float], str]:
    """Resistance / capacitance / inductance of a component.

    Looked for, in this order: the Value itself; fields like Resistance /
    Capacitance / Val / Comment; the description; a token with an explicit
    unit inside a part-number style value ("CC1206_100NF_50V_10%_X7R").
    Returns (SI value or None, note saying where it was found when that was
    not the plain Value).
    """
    value = str(comp.get("value", "") or "")
    v, note = _parse_kind(kind, value, bare_cap_unit)
    if v is not None:
        return v, note
    props = comp.get("properties") or {}
    lower = {str(k).lower(): (k, val) for k, val in props.items()}
    for key in _VALUE_FIELDS[kind]:
        hit = lower.get(key.lower())
        if hit and str(hit[1]).strip():
            pv = str(hit[1]).strip()
            v, _n = _parse_kind(kind, pv, bare_cap_unit)
            if v is not None and (kind != "capacitance" or re.search(r"[pnuµμmfF]", pv)):
                return v, f"{kind} read from field '{hit[0]}' = '{pv}' (value '{value}' is not a plain value)"
    desc = str(comp.get("description", "") or "").strip()
    if desc:
        for tok in re.split(r"[\s,;()]+", desc):
            v = _strict_token(kind, tok)
            if v is not None:
                return v, f"{kind} read from the description ('{tok}'); value '{value}' is not a plain value"
    for tok in re.split(r"[_\s/,;()]+", value):
        v = _strict_token(kind, tok)
        if v is not None:
            return v, f"{kind} read from '{tok}' inside value '{value}'"
    return None, ""
