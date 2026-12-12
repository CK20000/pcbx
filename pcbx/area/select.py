"""
pcbx.area.select - what the owner ticks: every footprint in ONE functional block and ONE sheet, and the three
ways to name the parts of an area - blocks, sheets, picked parts (task A-101, F1-1).

    index = Index(project)                      # or Index(project, classes=..., blocks=..., model=...)
    index.parts["C304"]                         # {"key", "ref", "uuid", "block", "sheet", "fixed", "reasons", ...}
    index.blocks["U301_buck"]["parts"]          # the block's part keys, the anchor first
    index.sheets["/Power/"]["parts"]            # the sheet's part keys
    index.as_dict()                             # the result of `pcbx area blocks <project>`

    picked = index.resolve(blocks=["U301_buck"], sheets=["/Sensors/"], refs=["C12"], symbols=["/9cb5../4f1a.."])
    picked.parts                                # part keys in natural order - the same set whichever way it was named
    picked.by["C304"]                           # "block U301_buck" - which tick brought the part
    picked.fixed                                # selected parts the placer never moves (they stay where they are)

THE BLOCKS are v1's (pcbx.place.blocks: anchors, their capacitors and support parts, from the netlist, the sheets
and the drawing), kept as they are. v1 leaves out what its placer never places - fixed parts that anchor nothing,
parts without a net, a second footprint with a used reference. A list to tick needs every footprint, so the
index completes them, in this order, each part with its reason (`why`):

  1. an anchor that v1 dropped because nothing movable hangs on it (a connector alone, a fixed IC) is a block of
     its own again - v1's own rule 1: every IC and every connector starts a block;
  2. a part with a net follows its nets, as v1's rule 5 does: the block that holds the largest share of the other
     pads of its signal nets; a part with supply and ground nets only follows those. Among equals: a block with
     a part of its own sheet, then the block that is earlier in the order of work. Parts joined only through
     other parts that were left follow them (the search repeats);
  3. a part without any net - mounting holes, fiducials, logos - goes to the block `mechanical`;
  4. what is still left (a net that reaches no block) goes to the block `loose`.

THE SHEET of a part is the one KiCad itself names for its footprint: the sheet instance of the footprint's own
path (for a part of several units on several sheets that is the sheet of the unit the footprint was made from -
what KiCad's netlist, the footprint's `sheetname` and a rule area's placement source go by). A footprint without
a path (on the H743 104 of 216 carry none) is on the sheet its symbol is drawn on, by reference - its lowest unit;
so is a footprint whose path names a sheet the schematic does not have any more. A footprint that the schematic
does not know and that has no path is on the sheet `(board)`: it exists on the board only.

A PART KEY is the reference - and `R1#2` for a second footprint with the same reference (pcbx.place.model's
keys), so that every footprint has exactly one entry. Names a selection understands:

    blocks              block ids
    sheets              the name as people read it ('/Power/'), or the sheet instance path of KiCad; a trailing
                        '*' takes the sheets below it too ('/f4/*')
    refs                a reference (every footprint that has it), a part key ('R1#2'), or 'uuid:<footprint uuid>'
    symbols             a symbol as the schematic knows it: its instance path '/<sheet uuid>/../<symbol uuid>' as
                        KiCad writes it on the footprint, or the symbol's uuid alone (every instance of it)
    component_classes   a component class of KiCad 9 that footprints carry (the second placement source of a rule area)

A name that matches nothing is an error (AreaError) - nothing is skipped silently.
"""
from __future__ import annotations

from pathlib import Path
from typing import Dict, Iterable, List, Optional, Tuple

from .. import classify, sexpr
from ..place.blocks import (ANCHOR_CLASSES, KIND_OF_CLASS, SUFFIX_OF_CLASS, UNKNOWN_ANCHOR_PINS, BlockError,
                            _below_root, _sheet_of_footprint, read_schematic)
from ..place.blocks import blocks as v1_blocks
from ..place.model import Model
from .model import SCHEMA, AreaError, natural_key

BOARD_SHEET = "(board)"            # the sheet of a footprint the schematic does not know
MECHANICAL_BLOCK = "mechanical"    # parts without a net
LOOSE_BLOCK = "loose"              # parts whose nets reach no block


class Selection:
    """What a selection resolved to."""

    def __init__(self, parts: List[str], by: Dict[str, str], asked: Dict[str, List[str]], fixed: List[str]):
        self.parts = parts            # part keys, natural order
        self.by = by                  # part key -> the tick that brought it (the first one, in the order asked)
        self.asked = asked            # {"blocks": [...], "sheets": [...], "refs": [...], "symbols": [...], ...}
        self.fixed = fixed            # selected parts that keep their place

    def as_dict(self) -> dict:
        return {"parts": list(self.parts), "count": len(self.parts), "fixed": list(self.fixed),
                "by": {key: self.by[key] for key in self.parts}, "asked": {k: list(v) for k, v in self.asked.items()}}

    def __repr__(self) -> str:
        return f"Selection({len(self.parts)} parts, {len(self.fixed)} fixed)"


def _symbols_of(project) -> Tuple[Dict[Tuple[str, str], str], Dict[str, str], Dict[str, List[Tuple[int, str]]]]:
    """({(sheet instance path, symbol uuid): reference}, {sheet instance path: sheet file}, {reference: [(unit,
    sheet instance path), ...]}) of a project's schematic - the sheet paths as KiCad writes them on footprints
    (below the root; '' = the root sheet). All empty when there is no schematic. The walk is the one of
    pcbx.place.blocks.read_schematic."""
    symbols: Dict[Tuple[str, str], str] = {}
    files: Dict[str, str] = {}
    units: Dict[str, List[Tuple[int, str]]] = {}
    root_file = getattr(project, "sch_path", None)
    if root_file is None or not Path(root_file).is_file():
        return symbols, files, units
    roots: Dict[Path, object] = {}

    def load(path: Path):
        key = path.resolve()
        if key not in roots:
            try:
                roots[key] = sexpr.load(path).root if path.is_file() else None
            except (OSError, ValueError):
                roots[key] = None
        return roots[key]

    base = Path(root_file).parent
    files[""] = Path(root_file).name
    queue = [(Path(root_file), "")]
    visited = set()
    while queue:
        path, sheet_path = queue.pop()
        if (path.resolve(), sheet_path) in visited:
            continue
        visited.add((path.resolve(), sheet_path))
        root = load(path)
        if root is None:
            continue
        for sheet in root.children("sheet"):
            properties = {}
            for prop in sheet.children("property"):
                values = prop.values()
                if len(values) >= 2:
                    properties[values[0]] = values[1]
            file_name = properties.get("Sheetfile") or properties.get("Sheet file")
            sheet_uuid = sheet.value("uuid")
            if not file_name or not sheet_uuid:
                continue
            child_path = f"{sheet_path}/{sheet_uuid}"
            child_file = path.parent / file_name
            try:
                files[child_path] = child_file.resolve().relative_to(base.resolve()).as_posix()
            except ValueError:
                files[child_path] = file_name
            queue.append((child_file, child_path))
    for root in roots.values():
        if root is None:
            continue
        for symbol in root.children("symbol"):
            symbol_uuid = symbol.value("uuid")
            if not symbol_uuid:
                continue
            for instances in symbol.children("instances"):
                entries = list(instances.children("project"))
                own = [entry for entry in entries if (entry.values() or [""])[0] == project.name] or entries
                for entry in own:
                    for instance in entry.children("path"):
                        reference = instance.value("reference")
                        if reference and not reference.startswith("#"):
                            sheet_path = _below_root((instance.values() or [""])[0])
                            symbols.setdefault((sheet_path, symbol_uuid), reference)
                            try:
                                unit = int(instance.value("unit", 1) or 1)
                            except (TypeError, ValueError):
                                unit = 1
                            units.setdefault(reference, []).append((unit, sheet_path))
    for found in units.values():
        found.sort()
    return symbols, files, units


class Index:
    """Every footprint of a board in exactly one functional block and exactly one sheet."""

    def __init__(self, project, classes: Optional[dict] = None, blocks: Optional[dict] = None,
                 model: Optional[Model] = None):
        self.project = project
        self.board = project.board()
        self.classes = classes if classes is not None else classify.classify_nets(project)
        self.model = model if model is not None else Model.open(project, classes=self.classes)
        self.notes: List[str] = []
        if blocks is None:
            try:
                blocks = v1_blocks(project, self.classes, model=self.model)
            except BlockError as error:            # e.g. movable parts and no anchor at all
                self.notes.append(f"v1's blocks could not be made ({error}): every part is placed by the completion")
                blocks = {"blocks": [], "order": [], "schematic": False}
        self.v1 = blocks
        self.places, self.sheet_names = read_schematic(project)
        self.symbols, self.sheet_files, self.units = _symbols_of(project)
        self.parts: Dict[str, dict] = {}
        self.blocks: Dict[str, dict] = {}
        self.sheets: Dict[str, dict] = {}
        self._net_parts: Dict[str, Dict[str, int]] = {}
        self._build()

    # ------------------------------------------------------------------ facts
    def _is_global(self, net: str) -> bool:
        """Ground and supply nets join everything: they do not say where a part belongs (v1's rule)."""
        if net in self._ground or net in self._supply:
            return True
        return (self._net_class.get(net) or "") in ("gnd", "power_rail")

    def _class_of(self, key: str) -> str:
        part = self.model.parts[key]
        known = (self._part_info.get(part.fp.ref) or {}).get("class")
        if known:
            return known
        return part.kind if part.kind != "part" else "unknown"

    def _is_anchor(self, key: str) -> bool:
        """v1's rule 1 (pcbx.place.blocks._Builder.is_anchor): an IC, a connector, an unknown part with pins."""
        kind = self._class_of(key)
        pins = self.model.parts[key].pins
        if kind in ANCHOR_CLASSES or kind == "connector":
            return pins >= 1
        return kind == "unknown" and pins >= UNKNOWN_ANCHOR_PINS

    def _sheet_path_of(self, key: str) -> Optional[str]:
        """The sheet instance path of a part ('' = the root sheet), None when neither the footprint nor the
        schematic says one. KiCad's own answer first: the path of the footprint - where the schematic knows that
        sheet instance; else the sheet the part's symbol is drawn on, its lowest unit (see the module text)."""
        part = self.model.parts[key]
        own = _sheet_of_footprint(part.fp) if part.fp.path else None
        if own is not None and (not self.sheet_names or own in self.sheet_names):
            return own
        units = self.units.get(part.fp.ref)
        if units:
            return units[0][1]                             # sorted: the lowest unit, then the sheet path
        drawn = self.places.get(part.fp.ref)
        if drawn:
            return drawn[0][0]
        return own

    # ------------------------------------------------------------------ building
    def _build(self) -> None:
        classes = self.classes or {}
        self._ground = set(classes.get("ground_nets") or [])
        self._supply = set(classes.get("supply_nets") or [])
        self._net_class = {net: (entry or {}).get("class", "") for net, entry in (classes.get("nets") or {}).items()}
        self._part_info = classes.get("parts") or {}
        keys = list(self.model.parts)                                   # file order
        for key in keys:
            for pad in self.model.parts[key].fp.pads:
                if pad.net:
                    holders = self._net_parts.setdefault(pad.net, {})
                    holders[key] = holders.get(key, 0) + 1
        # 0. v1's blocks as they are
        block_of: Dict[str, str] = {}
        why: Dict[str, str] = {}
        order: List[str] = []
        for block in self.v1.get("blocks", []):
            entry = {"id": block["id"], "kind": block["kind"], "anchor": block["anchor"],
                     "sheet": block.get("sheet", ""), "source": "v1", "parts": list(block["parts"]), "added": []}
            self.blocks[block["id"]] = entry
            order.append(block["id"])
            for ref in block["parts"]:
                block_of[ref] = block["id"]
                why[ref] = (block.get("why") or {}).get(ref, "")
        position = {block_id: number for number, block_id in enumerate(order)}
        left = sorted((key for key in keys if key not in block_of), key=natural_key)

        def start(block_id: str, kind: str, anchor: Optional[str]) -> dict:
            if block_id not in self.blocks:
                self.blocks[block_id] = {"id": block_id, "kind": kind, "anchor": anchor, "sheet": "",
                                         "source": "completion", "parts": [], "added": []}
                position[block_id] = len(position)
            return self.blocks[block_id]

        def put(key: str, block_id: str, reason: str) -> None:
            block_of[key] = block_id
            why[key] = reason
            self.blocks[block_id]["parts"].append(key)
            self.blocks[block_id]["added"].append(key)

        def kept(key: str) -> str:
            reasons = self.model.parts[key].reasons
            return f"keeps its place ({', '.join(reasons)}); " if reasons else ""

        # 1. an anchor v1 dropped is a block of its own again
        for key in left:
            if self._is_anchor(key):
                part_class = self._class_of(key)
                block_id = f"{key}_{SUFFIX_OF_CLASS.get(part_class, part_class)}"
                start(block_id, KIND_OF_CLASS.get(part_class, "other"), key)
                put(key, block_id, kept(key) + "anchor of a block of its own: nothing movable belongs to it")
        # 2. a part with a net follows its nets: the signal nets first, until nothing moves any more (parts joined
        #    only through other left parts follow them); then supply and ground for the parts that have no other tie
        waiting = [key for key in left if key not in block_of and self.model.parts[key].pins]
        for with_global in (False, True):
            moved = True
            while waiting and moved:
                moved = False
                for key in list(waiting):
                    found = self._strongest(key, block_of, position, with_global)
                    if found is None:
                        continue
                    block_id, net = found
                    put(key, block_id, kept(key) + f"net {net} leads to {block_id}")
                    waiting.remove(key)
                    moved = True
        # 3. no net at all: mechanical
        for key in left:
            if key not in block_of and not self.model.parts[key].pins:
                start(MECHANICAL_BLOCK, "mechanical", None)
                put(key, MECHANICAL_BLOCK, kept(key) + "no pad with a net")
        # 4. a net that reaches no block
        for key in waiting:
            start(LOOSE_BLOCK, "other", None)
            put(key, LOOSE_BLOCK, kept(key) + "its nets reach no block")
        # the parts, the sheets
        elsewhere: List[Tuple[str, str, str]] = []        # (part, its sheet on the board, the sheet the schematic draws it on)
        for key in keys:
            part = self.model.parts[key]
            sheet_path = self._sheet_path_of(key)
            if sheet_path is None:
                sheet_name = BOARD_SHEET
            else:
                sheet_name = self.sheet_names.get(sheet_path) or (f"/{part.fp.sheetname.strip('/')}/"
                                                                  if part.fp.sheetname.strip("/") else "/")
            drawn = self.places.get(part.fp.ref) or []
            if part.fp.path and sheet_path is not None and sheet_path == _sheet_of_footprint(part.fp) and drawn \
                    and all(place[0] != sheet_path for place in drawn):
                elsewhere.append((key, sheet_name, self.sheet_names.get(drawn[0][0]) or drawn[0][0]))
            if sheet_name not in self.sheets:
                self.sheets[sheet_name] = {"name": sheet_name, "path": sheet_path, "parts": [], "blocks": [],
                                           "file": self.sheet_files.get(sheet_path or "", "") if sheet_path is not None
                                           else ""}
                if not self.sheets[sheet_name]["file"] and part.fp.sheetfile:
                    self.sheets[sheet_name]["file"] = part.fp.sheetfile
            self.sheets[sheet_name]["parts"].append(key)
            self.parts[key] = {"key": key, "ref": part.fp.ref, "uuid": part.fp.uuid, "block": block_of[key],
                               "sheet": sheet_name, "fixed": bool(part.fixed), "reasons": list(part.reasons),
                               "class": self._class_of(key), "on_board": bool(part.on_board), "why": why.get(key, "")}
        if elsewhere:                                     # said once: the board's word counts, and the owner may want to know
            elsewhere.sort(key=lambda entry: natural_key(entry[0]))
            shown = "; ".join(f"{key}: {on_board} on the board, {in_schematic} in the schematic"
                              for key, on_board, in_schematic in elsewhere[:8])
            self.notes.append(f"{len(elsewhere)} parts stand on another sheet on the board than in the schematic ({shown}"
                              f"{' ...' if len(elsewhere) > 8 else ''}): the board's word counts - KiCad reads the sheet "
                              f"of a footprint from the board. `Update PCB from Schematic` in KiCad brings the two together")
        # sheets the schematic has and no part stands on are listed too: the tick list shows the whole design
        for sheet_path, sheet_name in self.sheet_names.items():
            if sheet_name not in self.sheets:
                self.sheets[sheet_name] = {"name": sheet_name, "path": sheet_path, "parts": [], "blocks": [],
                                           "file": self.sheet_files.get(sheet_path, "")}
        for sheet in self.sheets.values():
            sheet["parts"].sort(key=natural_key)
            sheet["blocks"] = sorted({self.parts[key]["block"] for key in sheet["parts"]},
                                     key=lambda block_id: position[block_id])
        self.sheets = dict(sorted(self.sheets.items(), key=lambda item: (item[0] == BOARD_SHEET, item[0])))
        # the blocks: order of work first (v1's), the completion's behind; nets by the final membership
        for number, block_id in enumerate(sorted(self.blocks, key=lambda b: position[b]), start=1):
            block = self.blocks[block_id]
            inside = set(block["parts"])
            head = [block["anchor"]] if block["anchor"] in inside else []
            block["parts"] = head + sorted(inside - set(head), key=natural_key)
            block["added"].sort(key=natural_key)
            block["order"] = number
            block["fixed_parts"] = [key for key in block["parts"] if self.parts[key]["fixed"]]
            block["movable"] = len(block["parts"]) - len(block["fixed_parts"])
            block["sheets"] = sorted({self.parts[key]["sheet"] for key in block["parts"]})
            if not block["sheet"]:
                block["sheet"] = self.parts[block["parts"][0]]["sheet"] if block["parts"] else ""
            internal, external = [], []
            for net in sorted({net for key in inside for net in self.model.parts[key].nets}):
                (internal if set(self._net_parts.get(net, {})) <= inside else external).append(net)
            block["internal_nets"], block["external_nets"] = internal, external
        self.blocks = {block_id: self.blocks[block_id] for block_id in sorted(self.blocks, key=lambda b: position[b])}

    def _strongest(self, key: str, block_of: Dict[str, str], position: Dict[str, int],
                   with_global: bool) -> Optional[Tuple[str, str]]:
        """(block id, the net that speaks loudest for it) for a part that follows its nets - its signal nets, or
        (`with_global`) its supply and ground nets; None when none of those nets reaches a block yet. A block's
        weight is the sum, over the part's nets, of the share of the net's other pads that lie in the block."""
        own_sheet = self._sheet_path_of(key)
        score: Dict[str, float] = {}
        loudest: Dict[str, Tuple[float, str]] = {}
        for net in self.model.parts[key].nets:
            if self._is_global(net) != with_global:
                continue
            others = {other: count for other, count in self._net_parts.get(net, {}).items() if other != key}
            total = sum(others.values())
            if not total:
                continue
            for other, count in others.items():
                block_id = block_of.get(other)
                if block_id is None:
                    continue
                share = count / total
                score[block_id] = score.get(block_id, 0.0) + share
                if block_id not in loudest or (share, net) > loudest[block_id]:
                    loudest[block_id] = (share, net)
        if not score:
            return None

        def rank(block_id: str):
            same_sheet = any(self._sheet_path_of(other) == own_sheet for other in self.blocks[block_id]["parts"])
            return (-round(score[block_id], 9), 0 if same_sheet else 1, position[block_id], block_id)

        best = min(score, key=rank)
        return best, loudest[best][1]

    # ------------------------------------------------------------------ the JSON of `pcbx area blocks`
    def as_dict(self) -> dict:
        blocks = []
        for block in self.blocks.values():
            blocks.append({"id": block["id"], "kind": block["kind"], "anchor": block["anchor"], "sheet": block["sheet"],
                           "sheets": list(block["sheets"]), "order": block["order"], "source": block["source"],
                           "parts": list(block["parts"]), "movable": block["movable"],
                           "fixed_parts": list(block["fixed_parts"]), "added": list(block["added"]),
                           "internal_nets": list(block["internal_nets"]), "external_nets": list(block["external_nets"])})
        sheets = [{"name": sheet["name"], "path": sheet["path"], "file": sheet["file"], "parts": list(sheet["parts"]),
                   "blocks": list(sheet["blocks"])} for sheet in self.sheets.values()]
        parts = [dict(self.parts[key]) for key in sorted(self.parts, key=natural_key)]
        return {"schema": SCHEMA, "board": self.project.name, "footprints": len(self.parts),
                "schematic": bool(self.places), "blocks": blocks, "sheets": sheets, "parts": parts,
                "notes": list(self.notes)}

    # ------------------------------------------------------------------ selection
    def _sheets_named(self, name: str) -> List[str]:
        below = name.endswith("*")
        stem = name[:-1] if below else name
        found = []
        for sheet_name, sheet in self.sheets.items():
            path = sheet["path"]
            if sheet_name == stem or (path is not None and path == stem and stem != ""):
                found.append(sheet_name)
            elif below and sheet_name != BOARD_SHEET and (
                    sheet_name.startswith(stem) or (path is not None and stem and path.startswith(stem))):
                found.append(sheet_name)
        return found

    def _keys_of_reference(self, reference: str) -> List[str]:
        return [key for key, part in self.parts.items() if part["ref"] == reference]

    def _keys_of_symbol(self, name: str) -> List[str]:
        references: List[str] = []
        if name.startswith("/"):
            pieces = [piece for piece in name.split("/") if piece]
            if pieces:
                sheet_path = "/" + "/".join(pieces[:-1]) if len(pieces) > 1 else ""
                reference = self.symbols.get((sheet_path, pieces[-1]))
                if reference:
                    references.append(reference)
            keys = [key for key in self.parts if self.model.parts[key].fp.path == name]
        else:
            references = [reference for (_sheet, symbol_uuid), reference in sorted(self.symbols.items())
                          if symbol_uuid == name]
            keys = [key for key in self.parts
                    if self.model.parts[key].fp.path and self.model.parts[key].fp.path.split("/")[-1] == name]
        for reference in references:
            keys.extend(self._keys_of_reference(reference))
        return keys

    def _keys_of_component_class(self, name: str) -> List[str]:
        keys = []
        for key in self.parts:
            node = self.model.parts[key].fp.node.child("component_classes")
            if node is not None and name in [child.value() for child in node.children("class")]:
                keys.append(key)
        return keys

    def resolve(self, blocks: Iterable[str] = (), sheets: Iterable[str] = (), refs: Iterable[str] = (),
                symbols: Iterable[str] = (), component_classes: Iterable[str] = ()) -> Selection:
        """The parts a selection names, whichever way it names them. AreaError names every word that matched
        nothing."""
        asked = {"blocks": [str(name) for name in blocks], "sheets": [str(name) for name in sheets],
                 "refs": [str(name) for name in refs], "symbols": [str(name) for name in symbols],
                 "component_classes": [str(name) for name in component_classes]}
        by: Dict[str, str] = {}
        unknown: List[str] = []

        def take(keys: Iterable[str], tick: str) -> None:
            for key in keys:
                by.setdefault(key, tick)

        for name in asked["blocks"]:
            if name in self.blocks:
                take(self.blocks[name]["parts"], f"block {name}")
            else:
                unknown.append(f"block {name}")
        for name in asked["sheets"]:
            found = self._sheets_named(name)
            if not found:
                unknown.append(f"sheet {name}")
            for sheet_name in found:
                take(self.sheets[sheet_name]["parts"], f"sheet {sheet_name}")
        for name in asked["refs"]:
            if name.startswith("uuid:"):
                keys = [key for key, part in self.parts.items() if part["uuid"] == name[5:]]
            elif name in self.parts:
                keys = [name] if "#" in name else self._keys_of_reference(self.parts[name]["ref"])
            else:
                keys = self._keys_of_reference(name)
            if not keys:
                unknown.append(f"part {name}")
            take(keys, "picked")
        for name in asked["symbols"]:
            keys = self._keys_of_symbol(name)
            if not keys:
                unknown.append(f"symbol {name}")
            take(keys, f"symbol {name}")
        for name in asked["component_classes"]:
            keys = self._keys_of_component_class(name)
            if not keys:
                unknown.append(f"component class {name}")
            take(keys, f"component class {name}")
        if unknown:
            raise AreaError(f"the board {self.project.name} has no {', no '.join(unknown)}")
        parts = sorted(by, key=natural_key)
        return Selection(parts, by, asked, [key for key in parts if self.parts[key]["fixed"]])
