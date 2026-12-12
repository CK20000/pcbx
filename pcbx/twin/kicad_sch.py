# Vendored unchanged from C:\\Users\\user\\Desktop\\kicad_plugin\\twinlib\\kicad_sch.py (the owner's KiCad digital twin).
# Copy recorded in boards/SOURCES.md as sources/kicad_plugin/twinlib/kicad_sch.py. Only this header was added.
# Reused by pcbx for part classification (docs/TASK_BRIEF.md: "REUSE working code from here").
"""
Schematic reader (``.kicad_sch``, KiCad 6 / 7 / 8 / 9) by S-expression parsing.

The PCB is the source of truth for connectivity (net names live on the pads).
The schematic is an optional enrichment that the classifier uses:

  * symbol library id of every component      (``Device:R``, ``Isolator:PC817``)
  * every symbol field, including ``Sim.*``     (``Sim.Device``, ``Sim.Pins`` ...)
  * library keywords and description
  * pin names, pin electrical types and the unit each pin belongs to
  * flags: DNP, exclude from simulation, not on board
  * power symbols (``power:+3V3``) with the rail name they create

Hierarchical designs are followed sheet by sheet; a sheet file that is
instantiated several times yields one component per instance with the
reference designator of that instance.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Dict, List, Optional

from . import sexpr as sx


def _props(node: list) -> Dict[str, str]:
    out = {}
    for p in sx.children(node, "property"):
        if len(p) >= 3 and isinstance(p[1], str) and isinstance(p[2], str):
            out[str(p[1])] = str(p[2])
    return out


def _flag(node: list, key: str, default: bool) -> bool:
    c = sx.child(node, key)
    if c is None:
        return default
    if len(c) < 2:
        return True
    return str(c[1]) in ("yes", "true")


def _lib_symbol(sym: list) -> dict:
    """One entry of (lib_symbols ...) -> pins, keywords, description."""
    name = str(sym[1])
    props = _props(sym)
    pins: Dict[str, dict] = {}
    units = set()
    for sub in sx.children(sym, "symbol"):
        m = re.match(r".*_(\d+)_(\d+)$", str(sub[1]))
        unit = int(m.group(1)) if m else 0
        style = int(m.group(2)) if m else 1
        if style > 1:                      # De Morgan alternate body: same pins
            continue
        if unit:
            units.add(unit)
        for pin in sx.children(sub, "pin"):
            num_node, name_node = sx.child(pin, "number"), sx.child(pin, "name")
            if num_node is None or len(num_node) < 2:
                continue
            number = str(num_node[1])
            pins[number] = {
                "name": str(name_node[1]) if name_node is not None and len(name_node) > 1 else "",
                "type": str(pin[1]) if len(pin) > 1 and isinstance(pin[1], str) else "",
                "unit": unit,
            }
    for pin in sx.children(sym, "pin"):     # pins directly under the symbol (rare)
        num_node, name_node = sx.child(pin, "number"), sx.child(pin, "name")
        if num_node is not None and len(num_node) > 1:
            pins[str(num_node[1])] = {
                "name": str(name_node[1]) if name_node is not None and len(name_node) > 1 else "",
                "type": str(pin[1]) if len(pin) > 1 and isinstance(pin[1], str) else "",
                "unit": 0,
            }
    return {
        "lib_id": name,
        "description": props.get("Description", props.get("ki_description", "")),
        "keywords": props.get("ki_keywords", ""),
        "fp_filters": props.get("ki_fp_filters", ""),
        "is_power": sx.child(sym, "power") is not None,
        "extends": str(sx.value(sym, "extends", "") or ""),
        "unit_count": max(units) if units else 1,
        "pins": pins,
        "properties": {k: v for k, v in props.items() if k.startswith("Sim.")},
    }


def _instance_ref(sym: list, path: str, v6_instances: Dict[str, dict], uuid: str):
    """Reference / unit of a symbol for one hierarchical instance path."""
    inst = sx.child(sym, "instances")
    if inst is not None:
        candidates = []
        for proj in sx.children(inst, "project"):
            for p in sx.children(proj, "path"):
                candidates.append(p)
        for p in candidates:
            if len(p) > 1 and str(p[1]) == path:
                return (sx.value(p, "reference"), sx.value(p, "unit"))
        if len(candidates) == 1:
            p = candidates[0]
            return (sx.value(p, "reference"), sx.value(p, "unit"))
    # KiCad 6: (symbol_instances (path "/sheet-uuid/symbol-uuid" (reference ..)))
    tail = path.split("/", 2)[2] if path.count("/") >= 2 else ""
    key = ("/" + tail + "/" + uuid).replace("//", "/")
    hit = v6_instances.get(key) or v6_instances.get("/" + uuid)
    if hit:
        return hit.get("reference"), hit.get("unit")
    return None, None


def load_schematic(root_path) -> dict:
    """Read a schematic hierarchy starting at *root_path*."""
    root_path = Path(root_path)
    warnings: List[str] = []
    components: Dict[str, dict] = {}
    lib_symbols: Dict[str, dict] = {}
    power_symbols: Dict[str, dict] = {}
    sheets: List[dict] = []
    parsed: Dict[Path, list] = {}

    def parse(path: Path) -> Optional[list]:
        path = path.resolve()
        if path not in parsed:
            try:
                parsed[path] = sx.load(path)
            except FileNotFoundError:
                warnings.append(f"sheet file not found: {path.name}")
                parsed[path] = None
            except sx.SexprError as e:
                warnings.append(f"cannot parse {path.name}: {e}")
                parsed[path] = None
        return parsed[path]

    root = parse(root_path)
    if root is None or root[0] != "kicad_sch":
        raise ValueError(f"{root_path.name}: not a KiCad schematic")
    version = int(sx.value(root, "version", "0") or 0)
    root_uuid = str(sx.value(root, "uuid", "") or "")

    v6_instances: Dict[str, dict] = {}
    si = sx.child(root, "symbol_instances")
    if si is not None:
        for p in sx.children(si, "path"):
            v6_instances[str(p[1])] = {
                "reference": sx.value(p, "reference"),
                "unit": sx.value(p, "unit"),
                "value": sx.value(p, "value"),
                "footprint": sx.value(p, "footprint"),
            }

    def visit(doc: list, file: Path, inst_path: str, name_path: str, depth: int):
        if depth > 32:
            warnings.append(f"sheet nesting deeper than 32 levels at {name_path}; stopped")
            return
        sheets.append({"name_path": name_path, "file": file.name, "instance_path": inst_path})
        libs = sx.child(doc, "lib_symbols")
        local_libs: Dict[str, dict] = {}
        if libs is not None:
            for s in sx.children(libs, "symbol"):
                info = _lib_symbol(s)
                local_libs[info["lib_id"]] = info
            for info in local_libs.values():          # derived symbols
                if info["extends"]:
                    base = local_libs.get(info["extends"]) or \
                        local_libs.get(info["lib_id"].split(":")[0] + ":" + info["extends"])
                    if base:
                        merged = dict(base["pins"])
                        merged.update(info["pins"])
                        info["pins"] = merged
                        info["unit_count"] = max(info["unit_count"], base["unit_count"])
                        info["keywords"] = info["keywords"] or base["keywords"]
                        info["description"] = info["description"] or base["description"]
                lib_symbols.setdefault(info["lib_id"], info)

        for sym in sx.children(doc, "symbol"):
            lib_id = str(sx.value(sym, "lib_id", "") or "")
            lib_name = str(sx.value(sym, "lib_name", "") or "")
            props = _props(sym)
            uuid = str(sx.value(sym, "uuid", "") or "")
            ref, unit = _instance_ref(sym, inst_path, v6_instances, uuid)
            ref = str(ref) if ref else props.get("Reference", "")
            try:
                unit = int(unit) if unit is not None else int(sx.value(sym, "unit", "1") or 1)
            except ValueError:
                unit = 1
            lib = local_libs.get(lib_name) or local_libs.get(lib_id) or lib_symbols.get(lib_id)
            is_power = bool(lib and lib["is_power"]) or lib_id.startswith("power:")
            if is_power or ref.startswith("#"):
                if props.get("Value"):
                    power_symbols.setdefault(props["Value"], {
                        "lib_id": lib_id, "count": 0, "sheets": []})
                    power_symbols[props["Value"]]["count"] += 1
                    if name_path not in power_symbols[props["Value"]]["sheets"]:
                        power_symbols[props["Value"]]["sheets"].append(name_path)
                continue
            if not ref:
                continue
            comp = components.get(ref)
            if comp is None:
                comp = components[ref] = {
                    "ref": ref,
                    "lib_id": lib_id,
                    "value": props.get("Value", ""),
                    "footprint": props.get("Footprint", ""),
                    "datasheet": props.get("Datasheet", ""),
                    "description": props.get("Description", "") or (lib["description"] if lib else ""),
                    "keywords": lib["keywords"] if lib else "",
                    "properties": {},
                    "sim": {},
                    "sheet": name_path,
                    "sheetfile": file.name,
                    "units": [],
                    "unit_count": lib["unit_count"] if lib else 1,
                    "pins": {k: dict(v) for k, v in lib["pins"].items()} if lib else {},
                    "dnp": _flag(sym, "dnp", False),
                    "on_board": _flag(sym, "on_board", True),
                    "in_bom": _flag(sym, "in_bom", True),
                    "exclude_from_sim": _flag(sym, "exclude_from_sim", False),
                }
            if unit not in comp["units"]:
                comp["units"].append(unit)
            for k, v in props.items():
                if k in ("Reference", "Value", "Footprint", "Datasheet", "Description"):
                    continue
                if k.startswith("Sim."):
                    comp["sim"].setdefault(k[4:], v)
                else:
                    comp["properties"].setdefault(k, v)
            if lib:
                for k, v in lib["properties"].items():      # Sim.* defaults from the library
                    comp["sim"].setdefault(k[4:], v)
            # an alternate pin function chosen on this instance
            for pin in sx.children(sym, "pin"):
                alt = sx.child(pin, "alternate")
                if alt is not None and len(pin) > 1 and str(pin[1]) in comp["pins"]:
                    comp["pins"][str(pin[1])]["alternate"] = str(alt[1])

        for sheet in sx.children(doc, "sheet"):
            sprops = _props(sheet)
            sname = sprops.get("Sheetname") or sprops.get("Sheet name") or "sheet"
            sfile = sprops.get("Sheetfile") or sprops.get("Sheet file")
            suuid = str(sx.value(sheet, "uuid", "") or "")
            if not sfile:
                warnings.append(f"sheet '{sname}' in {file.name} has no file")
                continue
            child_path = (file.parent / sfile)
            child_doc = parse(child_path)
            if child_doc is None:
                continue
            visit(child_doc, child_path, f"{inst_path}/{suuid}", f"{name_path}{sname}/", depth + 1)

    visit(root, root_path, f"/{root_uuid}", "/", 0)
    for comp in components.values():
        comp["units"].sort()
    return {
        "source": {"sch": root_path.name, "format_version": version,
                   "files": sorted({s["file"] for s in sheets})},
        "sheets": sheets,
        "components": components,
        "lib_symbols": lib_symbols,
        "power_symbols": power_symbols,
        "warnings": warnings,
    }


def find_root_schematic(pcb_path) -> Optional[Path]:
    """The schematic that belongs to a board: same stem, same directory."""
    pcb_path = Path(pcb_path)
    cand = pcb_path.with_suffix(".kicad_sch")
    return cand if cand.is_file() else None
