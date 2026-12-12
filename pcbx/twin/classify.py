# Vendored unchanged from C:\\Users\\user\\Desktop\\kicad_plugin\\twinlib\\classify.py (the owner's KiCad digital twin).
# Copy recorded in boards/SOURCES.md as sources/kicad_plugin/twinlib/classify.py. Only this header was added.
# Reused by pcbx for part classification (docs/TASK_BRIEF.md: "REUSE working code from here").
"""
Component classification by data.

Input : the board dictionary (kicad_pcb.load_board), optionally the schematic
        dictionary (kicad_sch.load_schematic), the part library, and the
        `overrides:` section of the board profile.
Output: one record per component with its class, the evidence that led to
        it, pin roles, SPICE model, thermal data and how completely it is
        simulated.

Reference designators are never used to decide what a part *is*, except as
the weakest hint (score <= 3) which is reported as low confidence.
"""
from __future__ import annotations

import re
from collections import OrderedDict
from typing import Dict, List, Optional

from . import units
from .partlib import Features, PartLibrary, norm_pin_name, pin_name_set

LIBRARY_VETO_SCORE = 10      # a symbol-library level match of another class


def build_components(board: dict, sch: Optional[dict]) -> "OrderedDict[str, dict]":
    """Merge PCB footprints and schematic symbols into component views.

    Order = footprint order of the board file (this is also the order the
    old pcbnew based extraction produced).
    """
    comps: "OrderedDict[str, dict]" = OrderedDict()
    sch_comps = (sch or {}).get("components", {})
    seen: Dict[str, int] = {}
    for fp in board["footprints"]:
        ref = fp["ref"] or "?"
        key = ref
        if key in comps or not fp["ref"] or ref.endswith("**"):
            seen[ref] = seen.get(ref, 1) + 1
            key = f"{ref}#{seen[ref]}"
        s = sch_comps.get(ref)
        pins: "OrderedDict[str, dict]" = OrderedDict()
        for pad in fp["pads"]:
            name = pad["pad_name"]
            if name == "":
                continue
            entry = pins.get(name)
            if entry is None:
                entry = pins[name] = {"name": pad["pinfunction"], "type": pad["pintype"],
                                      "net": pad["net_name"], "unit": 0, "pads": 0}
            entry["pads"] += 1
            if not entry["net"] and pad["net_name"]:
                entry["net"] = pad["net_name"]
        if s:
            for num, info in s["pins"].items():
                if num in pins:
                    if not pins[num]["name"] and info["name"] not in ("", "~"):
                        pins[num]["name"] = info["name"]
                    if not pins[num]["type"]:
                        pins[num]["type"] = info["type"]
                    pins[num]["unit"] = info.get("unit", 0)
        props = dict(fp["properties"])
        sim = {k[4:]: v for k, v in props.items() if k.startswith("Sim.")}
        if s:
            for k, v in s["properties"].items():
                props.setdefault(k, v)
            for k, v in s["sim"].items():
                sim[k] = v
        nets: List[str] = []
        for p in pins.values():
            if p["net"] and p["net"] not in nets:
                nets.append(p["net"])
        comps[key] = {
            "ref": key,
            "value": fp["value"],
            "footprint": fp["footprint"],
            "lib_id": s["lib_id"] if s else "",
            "description": (s["description"] if s else "") or props.get("Description", ""),
            "keywords": s["keywords"] if s else "",
            "fp_description": fp["description"],
            "fp_tags": fp["tags"],
            "datasheet": props.get("Datasheet", ""),
            "properties": props,
            "sim": sim,
            "pins": pins,
            "nets": nets,
            "sheet": (s["sheet"] if s else "") or fp.get("sheetname", ""),
            "unit_count": s["unit_count"] if s else 1,
            "has_schematic": bool(s),
            "sch_loaded": bool(sch),
            "dnp": bool(fp.get("dnp")) or bool(s and s.get("dnp")),
            "exclude_from_sim": bool(s and s.get("exclude_from_sim")),
            "x_mm": fp["x_mm"], "y_mm": fp["y_mm"], "side": fp["side"],
            "pad_count": len(fp["pads"]),
        }
    return comps


# ---------------------------------------------------------------------------
# pin roles
# ---------------------------------------------------------------------------
def _as_list(v) -> List[str]:
    if v is None:
        return []
    if isinstance(v, (list, tuple)):
        return [str(x) for x in v]
    return [str(v)]


def resolve_roles(comp: dict, cdef: dict, pdef: Optional[dict], override: Optional[dict] = None):
    """Return ({role: [pad names]}, {role: how it was found})."""
    pins = comp["pins"]
    n = len(pins)
    roles: Dict[str, List[str]] = {}
    how: Dict[str, str] = {}

    def put(role, pads, source):
        pads = [p for p in _as_list(pads) if p in pins]
        if pads and role not in roles:
            roles[role] = pads
            how[role] = source

    if override and override.get("pinout"):
        for role, pads in override["pinout"].items():
            put(role, pads, "board profile")
    if pdef:
        by_pins = (pdef.get("pinout_by_pins") or {}).get(str(n))
        for role, pads in (by_pins or {}).items():
            put(role, pads, "part library pinout")
        for role, pads in (pdef.get("pinout") or {}).items():
            put(role, pads, "part library pinout")
    # KiCad's own Sim.Pins field, e.g. "1=K 2=A"
    sim_pins = str((comp.get("sim") or {}).get("Pins", "") or "")
    if sim_pins:
        alias = {"K": "cathode", "A": "anode", "C": "cathode"}
        for tok in sim_pins.split():
            if "=" in tok:
                pad, name = tok.split("=", 1)
                role = alias.get(name.upper())
                if role and role in (cdef.get("roles") or {}):
                    put(role, pad, "Sim.Pins field")
    for role, spec in (cdef.get("roles") or {}).items():
        if role in roles:
            continue
        names = {norm_pin_name(x) for x in _as_list(spec.get("names"))}
        rx = re.compile(spec["names_re"], re.IGNORECASE) if spec.get("names_re") else None
        types = set(_as_list(spec.get("types")))
        hits = []
        for pad, p in pins.items():
            pnames = pin_name_set(p.get("name", ""))
            ok = any(x in names for x in pnames) or (rx is not None and any(rx.search(x) for x in pnames))
            if ok and types and not (set(str(p.get("type", "")).split("+")) & types):
                # name matches but the electrical type does not: still accept when
                # the board has no type information at all for this pin
                ok = not p.get("type")
            if ok:
                hits.append(pad)
        if hits:
            put(role, hits, "pin name")
    for po in cdef.get("pinouts") or []:
        if int(po.get("pins", -1)) == n:
            for role, pads in (po.get("map") or {}).items():
                put(role, pads, f"standard {n}-pin pinout (assumed)")
    for role, spec in (cdef.get("roles") or {}).items():
        if role not in roles and spec.get("pad") is not None:
            put(role, spec["pad"], "KiCad pad numbering convention")
    return roles, how


def opamp_units(comp: dict, cdef: dict, roles: Dict[str, List[str]]):
    """[{in+: pad, in-: pad, out: pad}] for every amplifier in the package."""
    pins = comp["pins"]
    up = cdef.get("unit_pins") or {}
    want = {k: {norm_pin_name(x) for x in v} for k, v in up.items()}
    power = set(roles.get("v+", [])) | set(roles.get("v-", []))
    by_unit: Dict[int, Dict[str, str]] = {}
    if any(p.get("unit") for p in pins.values()):
        for pad, p in pins.items():
            if pad in power or not p.get("unit"):
                continue
            name = norm_pin_name(p.get("name", ""))
            ptype = str(p.get("type", ""))
            slot = None
            if name in want.get("in+", ()):
                slot = "in+"
            elif name in want.get("in-", ()):
                slot = "in-"
            elif ptype in ("output", "open_collector", "open_emitter") or name in want.get("out", ()):
                slot = "out"
            if slot:
                by_unit.setdefault(p["unit"], {})[slot] = pad
        found = [u for _k, u in sorted(by_unit.items()) if len(u) == 3]
        if found:
            return found, "schematic unit data"
    for po in cdef.get("pinouts") or []:
        if int(po.get("pins", -1)) == len(pins) and po.get("units"):
            ok = [u for u in po["units"] if all(str(v) in pins for v in u.values())]
            return [{k: str(v) for k, v in u.items()} for u in ok], \
                f"standard {len(pins)}-pin pinout (assumed)"
    return [], "not resolved"


# ---------------------------------------------------------------------------
# classification
# ---------------------------------------------------------------------------
def _vout_from_value(pdef: dict, part_names: List[str]) -> Optional[float]:
    spec = pdef.get("vout_from_value")
    if not spec:
        return None
    rx = re.compile(spec[3:] if spec.startswith("re:") else spec, re.IGNORECASE)
    vmax = float(pdef.get("vout_max", 37.0))
    pats = pdef["match"] if isinstance(pdef["match"], list) else [pdef["match"]]
    bases = [re.compile(str(x)[3:], re.IGNORECASE) for x in pats if str(x).startswith("re:")]
    for name in part_names:
        name = str(name)
        # the voltage code follows the base part number ("AP2112K-1.8"): look there first so
        # digits of the part number itself are never read as a voltage
        m = None
        for b in bases:
            bm = b.search(name)
            if bm:
                m = rx.search(name[bm.end():])
                if m:
                    break
        if m is None:
            m = rx.search(name)
        if not m:
            continue
        txt = m.group(1)
        try:
            v = float(txt)
        except ValueError:
            continue
        if "." not in txt:
            if v > 24 or v == 0:
                v = v / 10.0 if v else 0.0
            while v > vmax:
                v /= 10.0
        if v > 0:
            return v
    return None


def classify_component(comp: dict, lib: PartLibrary, override: Optional[dict] = None,
                       bare_cap_unit: str = "uF") -> dict:
    f = Features(comp)
    override = override or {}
    notes: List[str] = []
    evidence: List[str] = []

    pdef = lib.match_part(f)
    scores = lib.class_scores(f)
    cname, score = "unknown", 0
    if override.get("class"):
        cname, score = str(override["class"]), 99
        evidence.append("board profile override")
        if pdef and pdef.get("class") != cname:
            pdef = None
    else:
        best_generic = max(scores.items(), key=lambda kv: kv[1][0]) if scores else None
        if pdef:
            pclass = pdef["class"]
            veto = (best_generic is not None and best_generic[0] != pclass
                    and best_generic[1][0] >= LIBRARY_VETO_SCORE and pclass not in scores)
            if veto:
                notes.append(f"value looks like a '{pclass}' part number but the symbol "
                             f"library says '{best_generic[0]}' - library wins")
                pdef = None
            else:
                cname, score = pclass, 20
                evidence.append(f"part number matches library entry ({pdef['match']})")
                if pclass in scores:
                    evidence.append(f"{scores[pclass][1]}")
        if not pdef and best_generic is not None:
            cname, (score, why) = best_generic[0], best_generic[1]
            evidence.append(why)
    if cname not in lib.classes:
        notes.append(f"class '{cname}' is not defined in parts.yaml - treated as unknown")
        cname, score = "unknown", 0
    cdef = lib.classes[cname]

    sub, sub_spec = lib.subclass_of(cname, f)
    if pdef and pdef.get("subclass"):
        sub = pdef["subclass"]
    if override.get("subclass"):
        sub = override["subclass"]

    params = dict(cdef.get("params") or {})
    if pdef:
        params.update(pdef.get("params") or {})
    params.update(override.get("params") or {})

    model = (cdef.get("spice") or {}).get("model")
    if sub_spec.get("model"):
        model = sub_spec["model"]
    if pdef and pdef.get("spice_model"):
        model = pdef["spice_model"]
    if override.get("spice_model"):
        model = override["spice_model"]

    roles, how = resolve_roles(comp, cdef, pdef, override)

    pkg = lib.package_theta(comp["footprint"])
    theta_ja = (override.get("theta_ja") or (pdef or {}).get("theta_ja") or pkg.get("theta_ja")
                or cdef.get("theta_ja") or lib.classes["unknown"].get("theta_ja", 200))
    theta_jb = (override.get("theta_jb") or (pdef or {}).get("theta_jb") or pkg.get("theta_jb")
                or cdef.get("theta_jb") or lib.classes["unknown"].get("theta_jb", 150))

    rec = {
        "ref": comp["ref"],
        "class": cname,
        "subclass": sub,
        "value": comp["value"],
        "footprint": comp["footprint"],
        "lib_id": comp["lib_id"],
        "score": score,
        "confidence": "high" if score >= 10 else "medium" if score >= 6 else "low" if score > 0 else "none",
        "evidence": evidence,
        "part": (pdef or {}).get("match"),
        "library_source": (pdef or {}).get("source") or cdef.get("note", ""),
        "params": params,
        "roles": roles,
        "roles_from": how,
        "spice_element": (cdef.get("spice") or {}).get("element", "none"),
        "spice_topology": (cdef.get("spice") or {}).get("topology"),
        "spice_model": model,
        "alt_spice_model": (pdef or {}).get("alt_spice_model"),
        "simulated": override.get("simulated") or cdef.get("simulated", "none"),
        "fallback": override.get("fallback") or cdef.get("fallback", "open"),
        "theta_ja": float(theta_ja),
        "theta_jb": float(theta_jb),
        "nets": list(comp["nets"]),
        "pin_count": len(comp["pins"]),
        "dnp": comp["dnp"],
        "exclude_from_sim": comp["exclude_from_sim"],
        "notes": notes,
    }
    if pdef:
        for k in ("in_cap_min_f", "out_cap_min_f"):
            if k in pdef:
                rec[k] = pdef[k]

    # ---- values --------------------------------------------------------
    if cname in ("resistor", "thermistor", "potentiometer"):
        v, note = units.component_value("resistance", comp)
        if override.get("ohms") is not None:
            v, note = float(override["ohms"]), ""
        rec["ohms"] = v
        if note:
            notes.append(note)
        if v is None:
            notes.append(f"resistance cannot be read from value '{comp['value']}'")
        rating = lib.resistor_rating_w(comp["footprint"])
        if rating:
            rec["rating_w"] = rating
    elif cname == "resistor_network":
        m = re.match(r"^\s*\d+\s*[xX*]\s*(.+)$", str(comp["value"]))
        v = units.parse_resistance(m.group(1))[0] if m else None
        if v is None:
            v, note = units.component_value("resistance", comp)
            if note:
                notes.append(note)
        if override.get("ohms") is not None:
            v = float(override["ohms"])
        rec["ohms"] = v
        if v is None:
            notes.append(f"resistance cannot be read from value '{comp['value']}'")
        pins = comp["pins"]
        common = [pad for pad, p in pins.items()
                  if re.fullmatch(r"(COM|COMMON|C|COMMUN)", str(p.get("name", "")).strip(), re.IGNORECASE)]
        if common:
            rec["network"] = {"topology": "bussed", "common": common[0]}
        elif len(pins) % 2 == 1:
            first = sorted(pins, key=lambda x: (len(x), x))[0]
            rec["network"] = {"topology": "bussed", "common": first}
            notes.append(f"odd pin count: read as a bussed network with pin {first} common")
        else:
            rec["network"] = {"topology": "isolated"}
    elif cname == "capacitor":
        v, note = units.component_value("capacitance", comp, bare_cap_unit)
        if override.get("farads") is not None:
            v, note = float(override["farads"]), ""
        rec["farads"] = v
        if note:
            notes.append(note)
        if v is None:
            notes.append(f"capacitance cannot be read from value '{comp['value']}'")
    elif cname == "inductor":
        v, note = units.component_value("inductance", comp)
        if override.get("henries") is not None:
            v, note = float(override["henries"]), ""
        rec["henries"] = v
        if note:
            notes.append(note)
        if v is None:
            notes.append(f"inductance cannot be read from value '{comp['value']}'")
    elif cname in ("ldo", "buck"):
        vout = override.get("vout")
        if vout is None and pdef:
            vout = _vout_from_value(pdef, f.part_names)
        if vout is None:
            # generic: a voltage written in the value, e.g. "LDO 3.3V"
            vout = units.voltage_from_name(comp["value"])
        rec["vout_fixed"] = float(vout) if vout else None
    elif cname in ("opamp", "comparator"):
        u, src = opamp_units(comp, cdef, roles)
        rec["units"] = u
        rec["units_from"] = src
        if not u:
            notes.append("amplifier pins could not be resolved - not simulated")
            rec["simulated"] = "none"
    elif cname == "diode" and sub == "zener":
        spec = (pdef or {}).get("zener_v_from_value")
        bv = None
        if spec:
            m = re.search(spec[3:], comp["value"], re.IGNORECASE)
            if m:
                bv = float(f"{m.group(1)}.{m.group(2)}")
        if bv is None:
            bv = units.voltage_from_name(comp["value"])
        rec["params"]["BV"] = bv
        if bv is None:
            notes.append("zener voltage not found in value - simulated as an ordinary diode")
            rec["spice_model"] = "DIODEMOD"
    elif cname == "battery":
        rec["voltage"] = override.get("voltage") or units.voltage_from_name(comp["value"])

    if score and score <= 3:
        notes.append("classified from the reference prefix only (low confidence)")
    if comp["dnp"]:
        notes.append("marked DNP - not placed, not simulated")
    return rec


def classify_board(comps: "OrderedDict[str, dict]", lib: PartLibrary,
                   overrides: Optional[dict] = None, bare_cap_unit: str = "uF") -> dict:
    overrides = overrides or {}
    out: "OrderedDict[str, dict]" = OrderedDict()
    for ref, comp in comps.items():
        out[ref] = classify_component(comp, lib, overrides.get(ref), bare_cap_unit)
    summary: Dict[str, int] = {}
    for rec in out.values():
        summary[rec["class"]] = summary.get(rec["class"], 0) + 1
    return {"component_count": len(out), "class_summary": summary, "components": out}
