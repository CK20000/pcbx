# Vendored unchanged from C:\\Users\\user\\Desktop\\kicad_plugin\\twinlib\\partlib.py (the owner's KiCad digital twin).
# Copy recorded in boards/SOURCES.md as sources/kicad_plugin/twinlib/partlib.py. Only this header was added.
# Reused by pcbx for part classification (docs/TASK_BRIEF.md: "REUSE working code from here").
"""
Part library: loads ``models/parts.yaml`` and answers "what is this
component?" from the data KiCad stores about it.

Nothing here knows a reference designator or a part number - the rules are
data in the YAML file.
"""
from __future__ import annotations

import fnmatch
import re
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import yaml

from . import units

MPN_FIELDS = ("MPN", "Mpn", "mpn", "Part", "PartNumber", "Part Number", "Part_Number",
              "Manufacturer_Part_Number", "Manufacturer Part Number", "Mfr. No.", "MFR_PN",
              "MPN1", "Mfg Part", "Mfr Part", "manf#", "Manufacturer Part")

_WORD_RE = re.compile(r"[A-Za-z0-9+\-.#/]+")
FOOTPRINT_ONLY_PENALTY = 4      # keyword found only in the footprint description / tags
DESCRIPTIVE_FIELD = re.compile(r"^(library ref|part description|category|family|device|component class|"
                               r"class|type|function|part type|description)$", re.IGNORECASE)


def _pattern(pat: str):
    """Compile a glob (default) or 're:' pattern, case-insensitive."""
    pat = str(pat)
    if pat.startswith("re:"):
        return re.compile(pat[3:], re.IGNORECASE)
    return re.compile(fnmatch.translate(pat), re.IGNORECASE)


def _search(rx, text: str, is_regex: bool) -> bool:
    return bool(rx.search(text)) if is_regex else bool(rx.match(text))


# KiCad text markup in pin names: _{x} subscript, ^{x} superscript, ~{x} overbar
_MARKUP_RE = re.compile(r"[_^~]\{([^{}]*)\}")
_SUBSCRIPT_RE = re.compile(r"_\{([^{}]*)\}")


def strip_markup(name: str, keep_subscript_mark: bool = False) -> str:
    """Pin name as KiCad shows it, without the markup characters.

    'V_{IN}' -> 'VIN', 'V^{+}' -> 'V+', '~{RESET}' -> 'RESET', 'IO_{3}' -> 'IO3'.
    keep_subscript_mark=True keeps an underscore where a subscript started
    ('IO_{3}' -> 'IO_3'): the spelling many libraries use for the same pin."""
    s = str(name or "")
    if keep_subscript_mark:
        s = _SUBSCRIPT_RE.sub(r"_\1", s)
    previous = None
    while previous != s:                       # markup can be nested: '~{V_{IN}}'
        previous = s
        s = _MARKUP_RE.sub(r"\1", s)
    return s.replace("{", "").replace("}", "").replace("~", "")


def norm_pin_name(name: str) -> str:
    """Markup removed, upper-cased, no blanks: '~{RE}' -> 'RE', 'V_{IN}' -> 'VIN'."""
    return strip_markup(name).strip().upper()


def pin_name_set(name: str) -> List[str]:
    """All names a pin answers to: the full name and each '/' alternative, and for a name
    with a subscript also the spelling with an underscore ('IO_{3}': 'IO3' and 'IO_3')."""
    full = norm_pin_name(name)
    out = [full] if full else []
    marked = strip_markup(name, keep_subscript_mark=True).strip().upper()
    spellings = [full] + ([marked] if marked and marked != full else [])
    for spelling in spellings:
        if spelling and spelling not in out:
            out.append(spelling)
        for part in re.split(r"[/]", spelling):
            part = part.strip()
            if part and part not in out:
                out.append(part)
    # 'PG10-NRST', 'PB8-BOOT0', 'PF0-OSC_IN': port name and alternate function joined by a dash
    # (a trailing dash as in 'D-' or 'IN-' is part of the name and is left alone)
    for part in re.split(r"(?<=[A-Z0-9])-(?=[A-Z])", full):
        part = part.strip()
        if part and part not in out:
            out.append(part)
    # STM32 style 'PA13(JTMS-SWDIO)' -> also 'PA13'
    m = re.match(r"^([A-Z]+\d+)\(", full)
    if m and m.group(1) not in out:
        out.append(m.group(1))
    return out


class Features:
    """Everything the rules may look at for one component."""

    def __init__(self, comp: dict):
        self.comp = comp
        self.ref = comp.get("ref", "")
        self.value = str(comp.get("value", "") or "")
        self.lib_id = str(comp.get("lib_id", "") or "")
        self.footprint = str(comp.get("footprint", "") or "")
        self.description = " ".join(str(comp.get(k, "") or "") for k in
                                    ("description", "fp_description"))
        # symbol-side text says what the PART is; footprint text only says what the LAND
        # PATTERN is (a capacitor may sit on a resistor footprint) - kept apart, see Condition
        sym_text = " ".join(str(comp.get(k, "") or "") for k in ("keywords", "description"))
        for key, val in (comp.get("properties") or {}).items():
            # descriptive fields other tools leave behind (Altium import: "Library Ref",
            # "Part Description" ...) count like symbol keywords
            if DESCRIPTIVE_FIELD.match(str(key)) and val:
                sym_text += " " + str(val)
        fp_text = " ".join(str(comp.get(k, "") or "") for k in ("fp_description", "fp_tags"))
        self.sym_words = {w.lower() for w in _WORD_RE.findall(sym_text)}
        self.fp_words = {w.lower() for w in _WORD_RE.findall(fp_text)}
        self.sym_text = sym_text.lower()
        self.fp_text = fp_text.lower()
        self.words = self.sym_words | self.fp_words
        self.text = (sym_text + " " + fp_text).lower()
        self.symbol = self.lib_id.split(":", 1)[1] if ":" in self.lib_id else self.lib_id
        self.pcb_only = bool(comp.get("sch_loaded")) and not comp.get("has_schematic", True)
        self.sim_device = str((comp.get("sim") or {}).get("Device", "") or "").upper()
        pins = comp.get("pins") or {}
        self.pin_count = len(pins)
        self.pin_names = set()
        self.pin_types = set()
        for p in pins.values():
            for n in pin_name_set(p.get("name", "")):
                self.pin_names.add(n)
            for t in str(p.get("type", "") or "").split("+"):
                if t:
                    self.pin_types.add(t)
        self.io_pins = sum(1 for p in pins.values()
                           if {"bidirectional", "tri_state"} & set(str(p.get("type", "") or "").split("+")))
        self.part_names = [self.value]
        if ":" in self.lib_id:
            self.part_names.append(self.lib_id.split(":", 1)[1])
        props = comp.get("properties") or {}
        for f in MPN_FIELDS:
            if props.get(f):
                self.part_names.append(str(props[f]))
        self._parsed: Dict[str, Optional[float]] = {}

    def value_is(self, kind: str) -> bool:
        if kind not in self._parsed:
            self._parsed[kind] = units.component_value(kind, self.comp)[0]
        return self._parsed[kind] is not None

    def has_word(self, w: str) -> bool:
        w = str(w).lower()
        return w in self.words or (" " in w and w in self.text)

    def word_level(self, w: str) -> int:
        """2 = said by the symbol, 1 = only by the footprint, 0 = absent."""
        w = str(w).lower()
        if w in self.sym_words or (" " in w and w in self.sym_text):
            return 2
        if w in self.fp_words or (" " in w and w in self.fp_text):
            return 1
        return 0


class Condition:
    """A compiled `when:` block."""

    def __init__(self, spec: Optional[dict]):
        self.spec = dict(spec or {})
        self.tests = []
        self.word_tests = []
        for key, val in self.spec.items():
            self.tests.append(self._compile(key, val))

    def _compile(self, key: str, val):
        if key in ("lib_id", "footprint", "value", "description", "ref", "symbol"):
            rx = _pattern(val)
            is_re = str(val).startswith("re:")
            attr = key
            return lambda f, rx=rx, is_re=is_re, attr=attr: _search(rx, getattr(f, attr), is_re)
        if key == "pcb_only":
            return lambda f, want=bool(val): f.pcb_only == want
        if key == "fp_keywords_any":
            words = [val] if isinstance(val, str) else list(val)
            return lambda f, words=words: any(str(w).lower() in f.fp_words for w in words)
        if key == "sim_device":
            want = str(val).upper()
            return lambda f, want=want: f.sim_device == want
        if key == "keywords":
            words = [val] if isinstance(val, str) else list(val)
            self.word_tests.append(("all", words))
            return lambda f, words=words: all(f.has_word(w) for w in words)
        if key == "keywords_any":
            words = [val] if isinstance(val, str) else list(val)
            self.word_tests.append(("any", words))
            return lambda f, words=words: any(f.has_word(w) for w in words)
        if key == "pin_names":
            names = [norm_pin_name(n) for n in val]
            return lambda f, names=names: all(n in f.pin_names for n in names)
        if key == "pin_names_any":
            names = [norm_pin_name(n) for n in val]
            return lambda f, names=names: any(n in f.pin_names for n in names)
        if key == "pin_name_count":
            rx = re.compile(val["regex"], re.IGNORECASE)
            n_min = int(val.get("min", 1))
            return lambda f, rx=rx, n_min=n_min: sum(1 for n in f.pin_names if rx.search(n)) >= n_min
        if key == "pin_types_any":
            types = set(val)
            return lambda f, types=types: bool(types & f.pin_types)
        if key == "pin_io_min":
            return lambda f, n=int(val): f.io_pins >= n
        if key == "pins":
            return lambda f, n=int(val): f.pin_count == n
        if key == "pins_min":
            return lambda f, n=int(val): f.pin_count >= n
        if key == "pins_max":
            return lambda f, n=int(val): f.pin_count <= n
        if key == "value_is":
            return lambda f, kind=str(val): f.value_is(kind)
        raise ValueError(f"parts.yaml: unknown test '{key}'")

    def matches(self, f: Features) -> bool:
        return all(t(f) for t in self.tests)

    def footprint_only(self, f: Features) -> bool:
        """True when a keyword test of this (matching) rule is satisfied by footprint text
        alone - weak evidence: the footprint describes the land pattern, not the part."""
        for mode, words in self.word_tests:
            levels = [f.word_level(w) for w in words]
            if mode == "all" and levels and min(levels) < 2:
                return True
            if mode == "any" and levels and max(levels) < 2:
                return True
        return False

    def describe(self) -> str:
        return ", ".join(f"{k}={v}" for k, v in self.spec.items()) or "always"


class PartLibrary:
    def __init__(self, path):
        self.path = Path(path)
        with open(self.path, "r", encoding="utf-8") as f:
            data = yaml.safe_load(f) or {}
        self.data = data
        self.spice_models: Dict[str, dict] = data.get("spice_models") or {}
        self.packages = [(_pattern(p["footprint"]), p) for p in (data.get("packages") or [])]
        self.resistor_ratings = {str(k): float(v)
                                 for k, v in (data.get("resistor_ratings_w") or {}).items()}
        self.classes: Dict[str, dict] = data.get("classes") or {}
        if "unknown" not in self.classes:
            self.classes["unknown"] = {"spice": {"element": "none"}, "simulated": "none",
                                       "fallback": "open"}
        self._detect: List[Tuple[str, int, Condition]] = []
        self._subclass: Dict[str, List[Tuple[str, Condition, dict]]] = {}
        for cname, cdef in self.classes.items():
            for rule in cdef.get("detect") or []:
                self._detect.append((cname, int(rule.get("score", 5)), Condition(rule.get("when"))))
            self._subclass[cname] = [(s["name"], Condition(s.get("when")), s)
                                     for s in (cdef.get("subclass") or [])]
        self.parts = []
        for p in data.get("parts") or []:
            pats = p["match"] if isinstance(p["match"], list) else [p["match"]]
            self.parts.append(([(_pattern(x), str(x).startswith("re:")) for x in pats],
                               Condition(p.get("require")), p))

    # ------------------------------------------------------------------
    def match_part(self, f: Features) -> Optional[dict]:
        for pats, cond, pdef in self.parts:
            for name in f.part_names:
                name = str(name).strip()
                if not name:
                    continue
                if any(_search(rx, name, is_re) for rx, is_re in pats) and cond.matches(f):
                    return pdef
        return None

    def class_scores(self, f: Features) -> Dict[str, Tuple[int, str]]:
        """Best (score, evidence) per class from the generic rules."""
        best: Dict[str, Tuple[int, str]] = {}
        for cname, score, cond in self._detect:
            if cname in best and best[cname][0] >= score:
                continue
            if cond.matches(f):
                why = cond.describe()
                if cond.footprint_only(f):
                    score = max(1, score - FOOTPRINT_ONLY_PENALTY)
                    why += " (footprint text only)"
                    if cname in best and best[cname][0] >= score:
                        continue
                best[cname] = (score, why)
        return best

    def subclass_of(self, cname: str, f: Features) -> Tuple[Optional[str], dict]:
        for name, cond, spec in self._subclass.get(cname, []):
            if cond.matches(f):
                return name, spec
        return None, {}

    def package_theta(self, footprint: str) -> dict:
        for rx, p in self.packages:
            if rx.match(footprint or ""):
                return p
        return {}

    def model(self, name: Optional[str]) -> Optional[dict]:
        if not name or name == "none":
            return None
        return self.spice_models.get(name)

    def resistor_rating_w(self, footprint: str) -> Optional[float]:
        m = re.search(r"_(\d{4})_", footprint or "")
        if m and m.group(1) in self.resistor_ratings:
            return self.resistor_ratings[m.group(1)]
        return None
