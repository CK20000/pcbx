"""
pcbx.netlist - the circuit of a project: parts, pins and nets, from the schematic, merged with the part classes
of the owner's digital twin, and compared with the board (swarm/INTERFACES.md section 3).

    netlist = pcbx.netlist.load(project)
    netlist.parts["U101"]       {"value", "footprint", "lib_id", "class", "fields", "sheet", "dnp",
                                 "pins": {"30": {"name": "PA5", "type": "bidirectional", "net": "/SPI1_SCK"}}, ...}
    netlist.nets["/SPI1_SCK"]   [("U101", "30"), ("U204", "13"), ...]
    netlist.parity              {"only_in_schematic": [...], "only_on_board": [...], "net_differences": [...]}
    netlist.board_nets          the same shape as .nets, read from the pads of the board file
    netlist.source              "schematic" | "board"
    netlist.to_json(path)       netlist.json

Where the data comes from:
  * nets, pins (name, electrical type), fields, sheet, DNP: KiCad's own netlist of the root schematic
    (`kicad-cli sch export netlist --format kicadsexpr`), all sheets of the hierarchy;
  * the part class ("capacitor", "mcu", "buck", "mosfet", ...) with its evidence, pin roles and parameters:
    pcbx.twin (the owner's twinlib, part knowledge in pcbx/twin/models/parts.yaml);
  * a project without a schematic, or whose schematic KiCad cannot export: the pad nets of the board
    (`source == "board"`, pin names and types as the board stores them); `warnings` says why.

Parity is what KiCad's own "schematic parity" compares: parts of the schematic that are not on the board, parts
of the board that are not in the schematic (footprints marked "not in schematic" / board_only are not counted),
and every pad whose net on the board is not the net of its pin in the schematic. pcbx never changes a netlist:
differences are reported, and everything that lays copper works on the nets of the BOARD (`board_nets`).
"""
from __future__ import annotations

import uuid
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from . import kicad, sexpr
from .run import now_iso, write_json

SCHEMA = 1
UNCONNECTED_PREFIX = "unconnected-("
MISMATCH_SHARE = 0.5          # ASSUMED: above this share of differing pads the schematic is not this board's circuit
_library = None               # the twin's part library (parts.yaml), parsed once per process


class Netlist:
    def __init__(self):
        self.board_name = ""
        self.source = "board"                               # where .nets and the pins come from
        self.parts: Dict[str, dict] = {}
        self.nets: Dict[str, List[Tuple[str, str]]] = {}
        self.board_nets: Dict[str, List[Tuple[str, str]]] = {}
        self.parity: Dict[str, list] = {"only_in_schematic": [], "only_on_board": [], "net_differences": []}
        self.warnings: List[str] = []
        self.schematic: Optional[str] = None
        self.pcb_sha256 = ""

    # ------------------------------------------------------------------ views
    def part_class(self, ref: str) -> str:
        part = self.parts.get(ref)
        return part["class"] if part else "unknown"

    def pin(self, ref: str, number: str) -> dict:
        """{"name", "type", "net"} of a pin; an empty record when the part or the pin is unknown."""
        part = self.parts.get(ref)
        if part is None:
            return {"name": "", "type": "", "net": ""}
        return part["pins"].get(str(number), {"name": "", "type": "", "net": ""})

    def nets_of(self, ref: str) -> List[str]:
        part = self.parts.get(ref)
        if part is None:
            return []
        return sorted({pin["net"] for pin in part["pins"].values() if pin["net"]})

    @property
    def parity_count(self) -> int:
        return sum(len(self.parity[key]) for key in ("only_in_schematic", "only_on_board", "net_differences"))

    def to_dict(self) -> dict:
        return {"schema": SCHEMA, "board": self.board_name, "pcb_sha256": self.pcb_sha256, "generated": now_iso(),
                "source": self.source, "schematic": self.schematic, "warnings": list(self.warnings),
                "counts": {"parts": len(self.parts), "nets": len(self.nets), "board_nets": len(self.board_nets),
                           "parity_differences": self.parity_count},
                "parity": self.parity,
                "parts": {ref: {key: value for key, value in self.parts[ref].items() if key != "pads"}
                          for ref in sorted(self.parts, key=_ref_key)},
                "nets": {net: [list(node) for node in self.nets[net]] for net in sorted(self.nets)}}

    def to_json(self, path) -> Path:
        return write_json(path, self.to_dict())


def _ref_key(ref: str):
    letters = ref.rstrip("0123456789")
    digits = ref[len(letters):]
    return (letters, int(digits) if digits else -1, ref)


# --------------------------------------------------------------------------------------------- the board's side
def _board_side(board) -> Tuple[Dict[str, dict], Dict[str, List[Tuple[str, str]]]]:
    """Parts and nets as the board file has them. A reference used by several footprints (REF**, logos) keeps
    all its pads under that reference; `footprints` counts them and `pads` lists every pad (number, net)."""
    parts: Dict[str, dict] = {}
    nets: Dict[str, List[Tuple[str, str]]] = {}
    for fp in board.footprints:
        part = parts.get(fp.ref)
        if part is None:
            part = parts[fp.ref] = {
                "value": fp.value, "footprint": fp.lib_id, "lib_id": "", "class": "unknown",
                "fields": dict(fp.properties), "sheet": fp.sheetname or "", "dnp": bool(fp.dnp), "pins": {},
                "board_only": "board_only" in fp.attrs, "on_board": True, "in_schematic": False,
                "footprints": 0, "pads": []}
        part["footprints"] += 1
        part["board_only"] = part["board_only"] and "board_only" in fp.attrs
        for pad in fp.pads:
            if not pad.number and not pad.net:
                continue                                     # an unnumbered pad without a net: mechanical copper
            part["pads"].append((pad.number, pad.net or ""))
            entry = part["pins"].get(pad.number)
            if entry is None:
                part["pins"][pad.number] = {"name": pad.pinfunction or "", "type": pad.pintype or "", "net": pad.net or ""}
            elif not entry["net"] and pad.net:
                entry["net"] = pad.net
            if pad.net:
                node = (fp.ref, pad.number)
                members = nets.setdefault(pad.net, [])
                if node not in members:
                    members.append(node)
    for members in nets.values():
        members.sort(key=lambda node: (_ref_key(node[0]), node[1]))
    return parts, nets


# --------------------------------------------------------------------------------------------- the schematic's side
def parse_export(path) -> Tuple[Dict[str, dict], Dict[str, List[Tuple[str, str]]]]:
    """Parts and nets of a netlist file written by `kicad-cli sch export netlist --format kicadsexpr`."""
    root = sexpr.load(path).root
    if root.head != "export":
        raise ValueError(f"{Path(path).name} is not a KiCad netlist (kicadsexpr)")
    parts: Dict[str, dict] = {}
    components = root.child("components")
    for comp in (components.children("comp") if components is not None else ()):
        ref = comp.value("ref") or ""
        if not ref:
            continue
        fields: Dict[str, str] = {}
        holder = comp.child("fields")
        for field in (holder.children("field") if holder is not None else ()):
            name = field.value("name")
            if name:
                fields[name] = field.value(default="") or ""
        dnp = False
        sheet_file = ""
        for prop in comp.children("property"):
            name = prop.value("name") or ""
            if name == "dnp":
                dnp = True
            elif name == "Sheetfile":
                sheet_file = prop.value("value", "") or ""
            elif name and name not in ("Sheetname",) and not name.startswith("ki_") and name not in fields:
                fields[name] = prop.value("value", "") or ""
        source = comp.child("libsource")
        lib_id = ""
        if source is not None:
            lib, part_name = source.value("lib", "") or "", source.value("part", "") or ""
            lib_id = f"{lib}:{part_name}" if lib else part_name
        description = comp.value("description") or (source.value("description", "") if source is not None else "") or ""
        sheet_path = comp.child("sheetpath")
        parts[ref] = {"value": comp.value("value", "") or "", "footprint": comp.value("footprint", "") or "",
                      "lib_id": lib_id, "class": "unknown", "fields": fields,
                      "sheet": (sheet_path.value("names", "/") if sheet_path is not None else "/") or "/",
                      "dnp": dnp, "pins": {}, "description": description, "sheet_file": sheet_file,
                      "datasheet": comp.value("datasheet", "") or ""}
    nets: Dict[str, List[Tuple[str, str]]] = {}
    holder = root.child("nets")
    for net in (holder.children("net") if holder is not None else ()):
        name = net.value("name") or ""
        members = nets.setdefault(name, [])
        for node in net.children("node"):
            ref, number = node.value("ref") or "", node.value("pin") or ""
            if (ref, number) not in members:
                members.append((ref, number))
            part = parts.get(ref)
            if part is not None:
                part["pins"][number] = {"name": node.value("pinfunction", "") or "", "type": node.value("pintype", "") or "",
                                        "net": name}
    for members in nets.values():
        members.sort(key=lambda node: (_ref_key(node[0]), node[1]))
    return parts, nets


def export(schematic, keep: Optional[Path] = None) -> Tuple[Dict[str, dict], Dict[str, List[Tuple[str, str]]]]:
    """KiCad's netlist of a root schematic, parsed. `keep`: also leave the netlist file there."""
    kicad.TMP.mkdir(parents=True, exist_ok=True)
    path = Path(keep) if keep else kicad.TMP / f"netlist_{uuid.uuid4().hex[:10]}.net"
    try:
        kicad.export_netlist(schematic, path)
        return parse_export(path)
    finally:
        if not keep:
            try:
                path.unlink()
            except OSError:
                pass


# --------------------------------------------------------------------------------------------- parity
def parity_of(schematic_parts: Dict[str, dict], board_parts: Dict[str, dict]) -> Dict[str, list]:
    """Board against schematic: what is electrically different.

    only_in_schematic  references of parts of the schematic that are not on the board
    only_on_board      references of footprints that are not in the schematic, one entry per footprint
                       (footprints marked "not in schematic" / board_only are left out)
    net_differences    [{"pad": "U1.3", "schematic": "/A", "board": "/B"}], one entry per pad: pad and pin carry
                       different nets, a connected pin has no pad, or a pad with a net has no pin

    A pin that is unconnected in the schematic matches a pad without a net whatever the two are called. KiCad's
    own parity list also names such differences and library mismatches: `pcbx check` reports that list.
    """
    only_schematic = sorted((ref for ref in schematic_parts if ref not in board_parts), key=_ref_key)
    only_board: List[str] = []
    for ref in sorted(board_parts, key=_ref_key):
        part = board_parts[ref]
        if ref not in schematic_parts and not part.get("board_only"):
            only_board.extend([ref] * max(1, int(part.get("footprints", 1))))
    differences = []
    for ref in sorted(set(schematic_parts) & set(board_parts), key=_ref_key):
        pins = schematic_parts[ref]["pins"]
        board_part = board_parts[ref]
        pads = board_part.get("pads")
        if pads is None:
            pads = [(number, pin["net"]) for number, pin in board_part["pins"].items()]
        seen = set()
        for number, found in sorted(pads):
            seen.add(number)
            if number not in pins:
                if found and not _is_unconnected(found):     # a pad with a net that no pin of the symbol has
                    differences.append({"pad": f"{ref}.{number}", "schematic": None, "board": found})
                continue
            wanted = pins[number]["net"]
            if wanted != found and not (_is_unconnected(wanted) and _is_unconnected(found)):
                differences.append({"pad": f"{ref}.{number}", "schematic": wanted, "board": found})
        for number in sorted(set(pins) - seen):
            if not _is_unconnected(pins[number]["net"]):     # a connected pin without a pad
                differences.append({"pad": f"{ref}.{number}", "schematic": pins[number]["net"], "board": None})
    return {"only_in_schematic": only_schematic, "only_on_board": only_board, "net_differences": differences}


def _is_unconnected(net: Optional[str]) -> bool:
    return not net or net.startswith(UNCONNECTED_PREFIX)


# --------------------------------------------------------------------------------------------- load
def load(project, with_classes: bool = True, refresh: bool = False) -> Netlist:
    """The netlist of a project (cached on the Project object)."""
    cached = getattr(project, "_pcbx_netlist", None)
    if cached is not None and not refresh and (cached._with_classes or not with_classes):
        return cached
    from .run import sha256_of
    board = project.board()
    netlist = Netlist()
    netlist._with_classes = with_classes
    netlist.board_name = project.name
    netlist.pcb_sha256 = sha256_of(project.pcb_path)
    board_parts, board_nets = _board_side(board)
    netlist.board_nets = board_nets
    schematic_parts = None
    if project.has_schematic:
        try:
            schematic_parts, schematic_nets = export(project.sch_path)
            if not schematic_parts:
                netlist.warnings.append(f"{project.sch_path.name} holds no part: the nets are read from the board")
                schematic_parts = None
        except (kicad.KiCadError, sexpr.SexprError, ValueError, OSError) as error:
            netlist.warnings.append(f"KiCad could not export the netlist of {project.sch_path.name} "
                                    f"({str(error).strip().splitlines()[-1][:200]}): the nets are read from the board")
    else:
        netlist.warnings.append("the project has no schematic: the nets are read from the board")
    if schematic_parts is not None:
        netlist.source = "schematic"
        netlist.schematic = project.sch_path.name
        netlist.parts, netlist.nets = schematic_parts, schematic_nets
        netlist.parity = parity_of(schematic_parts, board_parts)
        for ref, part in netlist.parts.items():
            on_board = board_parts.get(ref)
            part["on_board"], part["in_schematic"], part["board_only"] = on_board is not None, True, False
            if on_board is not None:
                part["dnp"] = bool(part["dnp"] or on_board["dnp"])
                if not part["footprint"]:
                    part["footprint"] = on_board["footprint"]
        pads_with_net = sum(1 for ref, part in board_parts.items() if ref in schematic_parts
                            for pin in part["pins"].values() if pin["net"])
        differing = len(netlist.parity["net_differences"])
        if pads_with_net and differing > MISMATCH_SHARE * pads_with_net:
            # the schematic is not the circuit of this board (symbols without wires, another revision): the board's
            # own pad nets are the netlist; pin names, types and fields of the schematic are still used
            netlist.source = "board"
            netlist.warnings.append(f"{project.sch_path.name} does not describe this board ({differing} of "
                                    f"{pads_with_net} connected pads carry another net): the nets are read from the board")
            for ref, part in netlist.parts.items():
                on_board = board_parts.get(ref)
                if on_board is None:
                    continue
                for number, pad in on_board["pins"].items():
                    pin = part["pins"].setdefault(number, {"name": pad["name"], "type": pad["type"], "net": ""})
                    pin["net"] = pad["net"]
            netlist.nets = {net: list(nodes) for net, nodes in board_nets.items()}
        for ref, part in board_parts.items():               # footprints the schematic does not know stay visible
            if ref not in netlist.parts:
                netlist.parts[ref] = part
    else:
        netlist.source = "board"
        netlist.parts, netlist.nets = board_parts, {net: list(nodes) for net, nodes in board_nets.items()}
    if with_classes:
        _merge_twin(netlist, project)
    try:
        project._pcbx_netlist = netlist
    except AttributeError:
        pass
    return netlist


def twin_board(board) -> dict:
    """The footprints of a pcbx Board in the form twin.classify.build_components reads (the keys of
    twin.kicad_pcb.load_board that the classifier uses), so that the board file is not parsed a second time."""
    footprints = []
    for fp in board.footprints:
        footprints.append({
            "ref": fp.ref, "value": fp.value, "footprint": fp.lib_id,
            "description": str(fp.node.value("descr", "") or ""), "tags": str(fp.node.value("tags", "") or ""),
            "properties": dict(fp.properties), "sheetname": fp.sheetname, "sheetfile": fp.sheetfile,
            "path": fp.path, "attrs": [str(a) for a in fp.attrs], "dnp": bool(fp.dnp),
            "x_mm": fp.x, "y_mm": fp.y, "side": "back" if fp.side == "B" else "front",
            "pads": [{"pad_name": pad.number, "net_name": pad.net or "", "pinfunction": pad.pinfunction or "",
                      "pintype": pad.pintype or ""} for pad in fp.pads]})
    return {"footprints": footprints}


def classify_parts(project, warnings: Optional[List[str]] = None) -> dict:
    """The twin's classification of every part of the project: {"component_count", "class_summary",
    "components": {ref: record}} - the same result as pcbx.twin.load_components(project.pcb_path)."""
    global _library
    from .twin import PARTS_YAML, classify, kicad_sch, partlib
    if _library is None:
        _library = partlib.PartLibrary(PARTS_YAML)
    schematic = None
    root = kicad_sch.find_root_schematic(project.pcb_path)
    if root is not None:
        try:
            schematic = kicad_sch.load_schematic(root)
        except Exception as error:                           # an unreadable schematic: classify from the board alone
            if warnings is not None:
                warnings.append(f"the twin could not read {Path(root).name} ({type(error).__name__}): the parts are "
                                f"classified from the board alone")
    components = classify.build_components(twin_board(project.board()), schematic)
    return classify.classify_board(components, _library)


def _merge_twin(netlist: Netlist, project) -> None:
    """The part classes of the owner's twin: class, evidence, pin roles, parameters, parsed values."""
    try:
        result = classify_parts(project, netlist.warnings)
    except Exception as error:                               # the twin is vendored code: never lose the netlist to it
        netlist.warnings.append(f"part classification failed ({type(error).__name__}: {error}): every part is 'unknown'")
        return
    for ref, record in result.get("components", {}).items():
        part = netlist.parts.get(ref)
        if part is None:
            continue
        part["class"] = record.get("class") or "unknown"
        part["subclass"] = record.get("subclass")
        part["confidence"] = record.get("confidence")
        part["evidence"] = list(record.get("evidence") or [])
        part["roles"] = {role: [str(pin) for pin in pins] for role, pins in (record.get("roles") or {}).items()}
        part["params"] = dict(record.get("params") or {})
        if not part["lib_id"]:
            part["lib_id"] = record.get("lib_id") or ""
        for key in ("farads", "henries", "ohms", "rating_w", "vout_fixed"):
            if record.get(key) is not None:
                part[key] = record[key]
        if record.get("part"):                               # a part-number entry of parts.yaml matched
            part["library_part"] = record["part"]
            part["library_source"] = record.get("library_source") or ""
