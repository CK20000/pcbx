"""
pcbx.route.backends._specctra - Specctra DSN and SES for the external routers that speak them (BUILDER-B).

A helper, not a backend (its name starts with "_"). Used by `freerouting.py` and `fastroute.py`.

    tree = parse(text)                                  the parenthesised file as nested Nodes with text offsets
    session = read_session(ses_path)                    wires, vias and via padstacks of a session file, in mm,
                                                        in KiCad board coordinates (Y down)
    report = apply_session(board, session, ...)         lay them on a pcbx Board model: -> the uuids of what is new
    text, classes = split_classes(dsn_text, skip_nets)  move nets into copies of their net classes, so that a
                                                        router can be told to leave exactly these nets alone
    text = restrict_layers(dsn_text, {net: [layers]})   (use_layer ...) per net, through per-net classes
    text, classes = set_sizes(dsn_text, {net: sizes})   track width, clearance and via of the rules in force, through
                                                        per-size classes (KiCad exports only the net-class values)
    layer_names(dsn_text, copper_layers) -> {name in the file: layer of the board}   a board may NAME its layers
    describe(dsn_text) -> counts                        what KiCad exported (layers, nets, classes, wires by type)

Why pcbx reads the session itself instead of calling KiCad's importer (pcbnew.ImportSpecctraSES):
  * KiCad's importer deletes every unlocked track and via and rewrites the whole file in its own formatting;
    pcbx adds the new copper through its lossless board writer, so that everything that was on the board -
    protected copper above all - stays byte for byte what it was (CASE-011, HR-METHOD-08);
  * the uuids of the new items are known (the adoption gate and the engine's `new_items` need them) and are
    repeatable with `Board.seed_uuids`;
  * footprints are never touched (KiCad's importer re-places every footprint from the session).
`pcbx/tests/test_backend_specctra.py` compares the two importers on the same session (same copper).

Facts measured with KiCad 9.0.6 (tmp/builder-b/exp_lock_dsn.py, 2026-12-01):
  * KiCad exports a LOCKED track or via as `(type fix)` and an unlocked one as `(type route)`.
  * Coordinates are written with `(resolution um 10)`: 0.1 um steps, Y negated.
  * A via is named `Via[<first layer index>-<last layer index>]_<diameter>:<drill>_um`; KiCad's own importer
    takes diameter and drill from that name, and so does this module.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

Pt = Tuple[float, float]

_UNIT_MM = {"um": 0.001, "mm": 1.0, "mil": 0.0254, "inch": 25.4}
_VIA_NAME = re.compile(r"Via\[(\d+)-(\d+)\]_([0-9.]+):([0-9.]+)_(um|mm|mil)")
_NEEDS_QUOTES = set("\t ()%{}\"")


class SpecctraError(ValueError):
    """A DSN or SES file that cannot be read the way this module needs it."""


class Atom(str):
    """A token; `raw` is the text as it stood in the file (with its quotes)."""
    __slots__ = ("raw",)

    def __new__(cls, value: str, raw: Optional[str] = None):
        atom = super().__new__(cls, value)
        atom.raw = value if raw is None else raw
        return atom


class Node(list):
    """One parenthesised expression: atoms and Nodes in file order. `start` / `end` are offsets into the text
    it was parsed from (end is one past the closing parenthesis)."""
    __slots__ = ("start", "end")

    @property
    def head(self) -> str:
        return str(self[0]) if self and not isinstance(self[0], Node) else ""

    def children(self, key: Optional[str] = None) -> List["Node"]:
        return [item for item in self if isinstance(item, Node) and (key is None or item.head == key)]

    def child(self, key: str) -> Optional["Node"]:
        for item in self:
            if isinstance(item, Node) and item.head == key:
                return item
        return None

    def atoms(self) -> List[Atom]:
        """The atoms after the keyword."""
        return [item for item in self[1:] if not isinstance(item, Node)]

    def find(self, key: str) -> List["Node"]:
        """Every descendant with this keyword, in file order."""
        found: List[Node] = []
        stack = [self]
        while stack:
            node = stack.pop()
            for item in reversed(node):
                if isinstance(item, Node):
                    stack.append(item)
            if node.head == key and node is not self:
                found.append(node)
        found.sort(key=lambda n: n.start)
        return found


def parse(text: str) -> Node:
    """The whole file as one Node (its first expression). Specctra quoting: a string runs from one quote
    character to the next; `(string_quote ")` names the quote character itself and is read literally."""
    root: Optional[Node] = None
    stack: List[Node] = []
    i, n = 0, len(text)
    previous = ""
    while i < n:
        c = text[i]
        if c in " \t\r\n":
            i += 1
            continue
        if c == "(":
            node = Node()
            node.start = i
            node.end = -1
            if stack:
                stack[-1].append(node)
            elif root is None:
                root = node
            else:
                raise SpecctraError("more than one top-level expression")
            stack.append(node)
            previous = "("
            i += 1
            continue
        if c == ")":
            if not stack:
                raise SpecctraError(f"unbalanced ')' at offset {i}")
            stack.pop().end = i + 1
            previous = ")"
            i += 1
            continue
        if previous == "string_quote":                      # (string_quote ")  - the next character IS the token
            atom = Atom(c, c)
            i += 1
        elif c == '"':
            j = text.find('"', i + 1)
            if j < 0:
                raise SpecctraError(f"unterminated string at offset {i}")
            atom = Atom(text[i + 1:j], text[i:j + 1])
            i = j + 1
        else:
            j = i
            while j < n and text[j] not in " \t\r\n()":
                j += 1
            atom = Atom(text[i:j], text[i:j])
            i = j
        if not stack:
            raise SpecctraError(f"text outside the expression at offset {i}")
        stack[-1].append(atom)
        previous = str(atom)
    if stack or root is None:
        raise SpecctraError("unbalanced '(' - the file is cut off")
    return root


def quote(name: str) -> str:
    """A name as KiCad writes it into a DSN: quoted when it is empty, starts with '#', holds a delimiter or a
    '-' after the first character (KiCad's OUTPUTFORMATTER::GetQuoteChar)."""
    if name == "" or name.startswith("#") or any(ch in _NEEDS_QUOTES for ch in name) or "-" in name[1:]:
        return '"' + name + '"'
    return name


# --------------------------------------------------------------------------------------------- session (SES)
class Session:
    """The routing of a session file: plain data in mm, KiCad board coordinates (Y down)."""

    def __init__(self):
        self.wires: List[dict] = []         # {"net", "layer", "width", "points": [(x, y), ...]}
        self.vias: List[dict] = []          # {"net", "padstack", "x", "y", "size", "drill", "first", "last"}
        self.padstacks: Dict[str, dict] = {}
        self.unknown_shapes: Dict[str, int] = {}
        self.base_design = ""

    def nets(self) -> List[str]:
        return sorted({w["net"] for w in self.wires} | {v["net"] for v in self.vias})

    def summary(self) -> dict:
        segments = sum(max(0, len(w["points"]) - 1) for w in self.wires)
        return {"nets": len(self.nets()), "wires": len(self.wires), "segments": segments, "vias": len(self.vias),
                "padstacks": sorted(self.padstacks), "unknown_shapes": dict(self.unknown_shapes)}


def _scale(node: Optional[Node], default: float) -> float:
    """mm per file unit from a (resolution <unit> <n>) or (unit <unit>) expression."""
    if node is None:
        return default
    atoms = node.atoms()
    if not atoms or atoms[0] not in _UNIT_MM:
        return default
    per_unit = float(atoms[1]) if len(atoms) > 1 else 1.0
    return _UNIT_MM[atoms[0]] / (per_unit or 1.0)


def via_from_name(name: str) -> Optional[dict]:
    """{"first": 0, "last": 1, "size": 0.6, "drill": 0.3} out of KiCad's via name, or None."""
    match = _VIA_NAME.search(name)
    if not match:
        return None
    unit = _UNIT_MM[match.group(5)]
    return {"first": int(match.group(1)), "last": int(match.group(2)),
            "size": float(match.group(3)) * unit, "drill": float(match.group(4)) * unit}


def read_session(path) -> Session:
    """Read a Specctra session file (what Freerouting, fastroute and the other DSN routers write)."""
    text = Path(path).read_text(encoding="utf-8", errors="replace")
    root = parse(text)
    if root.head != "session":
        raise SpecctraError(f"{Path(path).name} is not a session file (it starts with '({root.head}')")
    session = Session()
    base = root.child("base_design")
    session.base_design = str(base.atoms()[0]) if base is not None and base.atoms() else ""
    routes = root.child("routes")
    if routes is None:
        return session
    scale = _scale(routes.child("resolution"), 0.0001)
    library = routes.child("library_out")
    for padstack in (library.children("padstack") if library is not None else []):
        atoms = padstack.atoms()
        if not atoms:
            continue
        name = str(atoms[0])
        layers, diameter = [], 0.0
        for shape in padstack.children("shape"):
            for circle in shape.children("circle"):
                values = circle.atoms()
                if len(values) >= 2:
                    layers.append(str(values[0]))
                    diameter = max(diameter, float(values[1]) * scale)
        entry = {"layers": layers, "diameter": diameter}
        entry.update(via_from_name(name) or {})
        session.padstacks[name] = entry
    network = routes.child("network_out")
    for net in (network.children("net") if network is not None else []):
        atoms = net.atoms()
        if not atoms:
            continue
        name = str(atoms[0])
        for wire in net.children("wire"):
            shapes = wire.children()
            path_node = wire.child("path")
            if path_node is None:
                for shape in shapes:
                    if shape.head not in ("net", "type", "clearance_class", "attr"):
                        session.unknown_shapes[shape.head] = session.unknown_shapes.get(shape.head, 0) + 1
                continue
            values = path_node.atoms()
            if len(values) < 6:
                continue
            layer, width = str(values[0]), float(values[1]) * scale
            numbers = [float(v) for v in values[2:]]
            points = [(round(numbers[k] * scale, 6), round(-numbers[k + 1] * scale, 6))
                      for k in range(0, len(numbers) - 1, 2)]
            session.wires.append({"net": name, "layer": layer, "width": round(width, 6), "points": points})
        for via in net.children("via"):
            values = via.atoms()
            if len(values) < 3:
                continue
            padstack = str(values[0])
            entry = {"net": name, "padstack": padstack,
                     "x": round(float(values[1]) * scale, 6), "y": round(-float(values[2]) * scale, 6)}
            known = session.padstacks.get(padstack) or via_from_name(padstack) or {}
            entry["size"] = known.get("size") or known.get("diameter") or 0.0
            entry["drill"] = known.get("drill") or 0.0
            entry["first"] = known.get("first")
            entry["last"] = known.get("last")
            entry["layer_names"] = list(known.get("layers") or [])
            session.vias.append(entry)
    return session


def _key(point: Pt) -> Tuple[int, int]:
    return int(round(point[0] * 10000)), int(round(point[1] * 10000))


def apply_session(board, session: Session, only_nets: Optional[Iterable[str]] = None,
                  replace_unlocked: bool = False, default_via: Tuple[float, float] = (0.6, 0.3),
                  layer_names: Optional[Dict[str, str]] = None) -> dict:
    """Lay the wires and vias of `session` on `board` (a pcbx.board.Board) through its editing calls.

    only_nets          nets whose copper is taken (None: every net of the session)
    layer_names        {layer name of the session: copper layer of the board} from `layer_names(dsn_text, ...)`:
                       KiCad writes a board's own layer names into the DSN ("top_cu" for F.Cu on
                       ecc83_tube_amp), and the session answers with them
    replace_unlocked   True: the router was free to rip the unlocked copper of the board (KiCad exported it as
                       `route`), so EVERY unlocked track and via is removed first and the session is the truth
                       for all of it - the session holds the unlocked copper of every net, also of the nets the
                       router left alone (this is what KiCad's own importer does). False: the board's copper was
                       all fixed; the session only adds, and a piece that is already there is not laid twice.
    -> {"tracks": [uuid], "vias": [uuid], "removed": n, "duplicates": n, "zero_length": n,
        "unknown_nets": [...], "unknown_layers": [...], "nets": [...], "length_mm": x}
    Nothing is geometry-checked here: KiCad's DRC judges the result (the adoption gate).
    """
    wanted = None if only_nets is None else set(only_nets)
    known_nets = set(board.nets())
    copper = list(board.copper_layers)
    renamed = dict(layer_names or {})
    report = {"tracks": [], "vias": [], "removed": 0, "duplicates": 0, "zero_length": 0, "unknown_nets": [],
              "unknown_layers": [], "nets": [], "length_mm": 0.0, "via_without_size": 0}
    unknown_nets, unknown_layers, used_nets = set(), set(), set()

    def take(net: str) -> bool:
        if wanted is not None and net not in wanted:
            return False
        if net not in known_nets:
            unknown_nets.add(net)
            return False
        return True

    if replace_unlocked:
        if wanted is not None:
            raise SpecctraError("replace_unlocked takes the whole session: only_nets must be None")
        for item in [t for t in board.tracks if not t.locked] + [v for v in board.vias if not v.locked]:
            board.remove(item)
            report["removed"] += 1

    have_tracks = set()
    for track in board.tracks:
        a, b = _key(track.start), _key(track.end)
        have_tracks.add((track.net, track.layer, min(a, b), max(a, b)))
    have_vias = {(via.net, _key(via.pos)) for via in board.vias}

    for wire in session.wires:
        net = wire["net"]
        if not take(net):
            continue
        layer = renamed.get(wire["layer"], wire["layer"])
        if layer not in copper:
            unknown_layers.add(wire["layer"])
            continue
        points = wire["points"]
        for start, end in zip(points, points[1:]):
            a, b = _key(start), _key(end)
            if a == b:
                report["zero_length"] += 1
                continue
            key = (net, layer, min(a, b), max(a, b))
            if key in have_tracks:
                report["duplicates"] += 1
                continue
            have_tracks.add(key)
            track = board.add_track(net, layer, (a[0] / 10000.0, a[1] / 10000.0),
                                    (b[0] / 10000.0, b[1] / 10000.0), round(wire["width"], 4))
            report["tracks"].append(track.uuid)
            report["length_mm"] += track.length
            used_nets.add(net)

    for via in session.vias:
        net = via["net"]
        if not take(net):
            continue
        position = _key((via["x"], via["y"]))
        if (net, position) in have_vias:
            report["duplicates"] += 1
            continue
        size, drill = via["size"], via["drill"]
        if not size or not drill:
            report["via_without_size"] += 1
            size, drill = size or default_via[0], drill or default_via[1]
        first, last = via.get("first"), via.get("last")
        if first is None or last is None or not (0 <= first < len(copper)) or not (0 <= last < len(copper)):
            names = [renamed.get(name, name) for name in via.get("layer_names", [])]
            names = [name for name in names if name in copper]
            indices = sorted(copper.index(name) for name in names) or [0, len(copper) - 1]
            first, last = indices[0], indices[-1]
        have_vias.add((net, position))
        item = board.add_via(net, (position[0] / 10000.0, position[1] / 10000.0), round(size, 4), round(drill, 4),
                             layers=(copper[min(first, last)], copper[max(first, last)]))
        report["vias"].append(item.uuid)
        used_nets.add(net)

    report["unknown_nets"] = sorted(unknown_nets)
    report["unknown_layers"] = sorted(unknown_layers)
    report["nets"] = sorted(used_nets)
    report["length_mm"] = round(report["length_mm"], 3)
    return report


# --------------------------------------------------------------------------------------------- design (DSN)
def _network(root: Node) -> Node:
    if root.head not in ("pcb", "PCB"):
        raise SpecctraError(f"not a Specctra design file (it starts with '({root.head}')")
    network = root.child("network")
    if network is None:
        raise SpecctraError("the design file has no (network ...) section")
    return network


def describe(dsn_text: str) -> dict:
    """Counts of a design file: enough to log what a router was given."""
    root = parse(dsn_text)
    structure = root.child("structure")
    network = _network(root)
    wiring = root.child("wiring")
    types: Dict[str, int] = {}
    for item in (wiring.children() if wiring is not None else []):
        kind = item.child("type")
        key = f"{item.head}:{kind.atoms()[0] if kind is not None and kind.atoms() else '-'}"
        types[key] = types.get(key, 0) + 1
    classes = {}
    for cls in network.children("class"):
        atoms = cls.atoms()
        if atoms:
            classes[str(atoms[0])] = len(atoms) - 1
    return {"layers": [str(layer.atoms()[0]) for layer in structure.children("layer")] if structure is not None else [],
            "planes": len(structure.children("plane")) if structure is not None else 0,
            "keepouts": sum(len(structure.children(k)) for k in ("keepout", "via_keepout", "wire_keepout"))
            if structure is not None else 0,
            "nets": len(network.children("net")), "classes": classes, "wiring": types}


def layer_names(dsn_text: str, copper_layers: Sequence[str]) -> Dict[str, str]:
    """{layer name in the design file: copper layer of the board}. KiCad writes the layers in stack order with
    `(property (index n))` and under the names the board gives them, which need not be F.Cu / In1.Cu / B.Cu
    (boards/ecc83_tube_amp calls them top_cu and bottom_cu); the n-th signal layer of the file is the n-th copper
    layer of the board."""
    structure = parse(dsn_text).child("structure")
    result: Dict[str, str] = {}
    layers = structure.children("layer") if structure is not None else []
    for position, layer in enumerate(layers):
        atoms = layer.atoms()
        if not atoms:
            continue
        index = position
        for holder in layer.children("property"):
            given = holder.child("index")
            if given is not None and given.atoms():
                try:
                    index = int(float(given.atoms()[0]))
                except ValueError:
                    pass
        if 0 <= index < len(copper_layers):
            result[str(atoms[0])] = copper_layers[index]
    return result


def class_of_nets(dsn_text: str) -> Dict[str, str]:
    """{net: class name} as the design file has it."""
    result: Dict[str, str] = {}
    for cls in _network(parse(dsn_text)).children("class"):
        atoms = cls.atoms()
        for net in atoms[1:]:
            result[str(net)] = str(atoms[0])
    return result


def _class_text(text: str, cls: Node, name: str, nets: Sequence[Atom], extra: str = "") -> str:
    """A (class ...) expression: `name`, the given member atoms, then the sub-expressions of `cls` as they
    stood in the file (circuit, rule, layer_rule ...), then `extra`."""
    parts = ["(class " + quote(name)]
    line = ""
    for net in nets:
        raw = net.raw if isinstance(net, Atom) else quote(str(net))
        if len(line) + len(raw) > 100:
            parts.append("\n      " + line.rstrip())
            line = ""
        line += raw + " "
    if line:
        parts.append("\n      " + line.rstrip())
    for sub in cls.children():
        parts.append("\n      " + text[sub.start:sub.end])
    if extra:
        parts.append("\n      " + extra)
    parts.append("\n    )")
    return "".join(parts)


def split_classes(dsn_text: str, skip_nets: Iterable[str], prefix: str = "pcbx_skip") -> Tuple[str, List[str]]:
    """Move `skip_nets` out of their net classes into copies of those classes (same rules, same vias).

    -> (the new design text, the names of the copies). A router that is told to ignore the copies
    (`--router.autorouter.ignore_net_classes=...`) leaves exactly these nets alone, while their pads and copper
    keep their clearances as obstacles. Nets that are in no class of the file are not touched (and reported
    by `class_of_nets`). The text outside the changed (class ...) expressions stays byte for byte.
    """
    skip = set(skip_nets)
    if not skip:
        return dsn_text, []
    root = parse(dsn_text)
    network = _network(root)
    existing = {str(cls.atoms()[0]) for cls in network.children("class") if cls.atoms()}
    pieces: List[Tuple[int, int, str]] = []
    made: List[str] = []
    for cls in network.children("class"):
        atoms = cls.atoms()
        if not atoms:
            continue
        name = str(atoms[0])
        members = atoms[1:]
        moved = [net for net in members if str(net) in skip]
        if not moved:
            continue
        kept = [net for net in members if str(net) not in skip]
        index = len(made) + 1
        copy_name = f"{prefix}_{index}"
        while copy_name in existing:
            index += 1
            copy_name = f"{prefix}_{index}"
        existing.add(copy_name)
        made.append(copy_name)
        replacement = _class_text(dsn_text, cls, name, kept) + "\n    " + _class_text(dsn_text, cls, copy_name, moved)
        pieces.append((cls.start, cls.end, replacement))
    out = dsn_text
    for start, end, replacement in sorted(pieces, reverse=True):
        out = out[:start] + replacement + out[end:]
    return out, made


def restrict_layers(dsn_text: str, layers_of_net: Dict[str, Sequence[str]], prefix: str = "pcbx_layers"
                    ) -> Tuple[str, List[str]]:
    """Give nets a (use_layer ...) list: each group of nets of one class with the same allowed layers moves
    into a copy of its class whose circuit names the layers. -> (text, names of the new classes).
    A net whose list holds every layer of the board is left where it is."""
    root = parse(dsn_text)
    structure = root.child("structure")
    all_layers = [str(layer.atoms()[0]) for layer in structure.children("layer")] if structure is not None else []
    network = _network(root)
    existing = {str(cls.atoms()[0]) for cls in network.children("class") if cls.atoms()}
    pieces: List[Tuple[int, int, str]] = []
    made: List[str] = []
    for cls in network.children("class"):
        atoms = cls.atoms()
        if not atoms:
            continue
        name = str(atoms[0])
        members = atoms[1:]
        groups: Dict[Tuple[str, ...], List[Atom]] = {}
        kept: List[Atom] = []
        for net in members:
            allowed = layers_of_net.get(str(net))
            allowed = tuple(layer for layer in all_layers if allowed is not None and layer in allowed)
            if not allowed or len(allowed) == len(all_layers):
                kept.append(net)
            else:
                groups.setdefault(allowed, []).append(net)
        if not groups:
            continue
        text_parts = [_restricted(dsn_text, cls, name, kept, None)]
        for allowed, nets in sorted(groups.items()):
            index = len(made) + 1
            copy_name = f"{prefix}_{index}"
            while copy_name in existing:
                index += 1
                copy_name = f"{prefix}_{index}"
            existing.add(copy_name)
            made.append(copy_name)
            text_parts.append(_restricted(dsn_text, cls, copy_name, nets, allowed))
        pieces.append((cls.start, cls.end, "\n    ".join(text_parts)))
    out = dsn_text
    for start, end, replacement in sorted(pieces, reverse=True):
        out = out[:start] + replacement + out[end:]
    return out, made


def _restricted(text: str, cls: Node, name: str, nets: Sequence[Atom], allowed: Optional[Sequence[str]]) -> str:
    """Like _class_text, with (use_layer ...) added to the circuit of the class when `allowed` is given."""
    if allowed is None:
        return _class_text(text, cls, name, nets)
    use_layer = "(use_layer " + " ".join(quote(layer) for layer in allowed) + ")"
    parts = ["(class " + quote(name)]
    line = ""
    for net in nets:
        raw = net.raw if isinstance(net, Atom) else quote(str(net))
        if len(line) + len(raw) > 100:
            parts.append("\n      " + line.rstrip())
            line = ""
        line += raw + " "
    if line:
        parts.append("\n      " + line.rstrip())
    had_circuit = False
    for sub in cls.children():
        body = text[sub.start:sub.end]
        if sub.head == "circuit":
            had_circuit = True
            body = body[:body.rstrip().rfind(")")].rstrip() + "\n        " + use_layer + "\n      )"
        parts.append("\n      " + body)
    if not had_circuit:
        parts.append("\n      (circuit\n        " + use_layer + "\n      )")
    parts.append("\n    )")
    return "".join(parts)


# --------------------------------------------------------------------------------------------- sizes per net
def _number(value: float) -> str:
    text = f"{value:.4f}".rstrip("0").rstrip(".")
    return text or "0"


def _plain_number(node: Optional[Node], key: str) -> Optional[float]:
    """The value of the first (key n) of `node` that has no sub-expression ((clearance 50 (type smd_smd)) has)."""
    for child in (node.children(key) if node is not None else []):
        if not child.children() and child.atoms():
            try:
                return float(child.atoms()[0])
            except ValueError:
                return None
    return None


def _member_lines(nets: Sequence[Atom]) -> List[str]:
    parts, line = [], ""
    for net in nets:
        raw = net.raw if isinstance(net, Atom) else quote(str(net))
        if len(line) + len(raw) > 100:
            parts.append("\n      " + line.rstrip())
            line = ""
        line += raw + " "
    if line:
        parts.append("\n      " + line.rstrip())
    return parts


def set_sizes(dsn_text: str, sizes: Dict[str, dict], prefix: str = "pcbx_size") -> Tuple[str, List[str]]:
    """Give nets the track width, the clearance and the via that the rules in force ask for.

    sizes   {net: {"width": mm, "clearance": mm, "via": mm, "drill": mm}} - a missing or zero value leaves what
            the net's class has. KiCad writes only the net-class numbers into a DSN; the custom rules of a
            .kicad_dru (a wider minimum for a supply net, a smaller via for the whole board) and the widths of
            pcbx's rules.json are unknown to a router that reads the DSN alone (h743_fc, 2026-12-01: 199 and more
            track_width errors and 0.6 mm vias where the board's rules ask for 0.8 mm tracks and 0.4 mm vias).
    Nets of one class with the same numbers move into a copy of the class with `(rule (width) (clearance))` and
    `(use_via)` changed; a via size the file does not have gets a padstack of its own (the circles of the class's
    via, resized) and a place in `(structure (via ...))`. -> (text, names of the new classes).
    A net whose numbers are those of its class stays where it is; text outside the changed expressions stays
    byte for byte."""
    if not sizes:
        return dsn_text, []
    root = parse(dsn_text)
    network = _network(root)
    structure, library = root.child("structure"), root.child("library")
    unit = _scale(root.child("unit"), 0.001)                          # mm per unit of the file
    existing = {str(cls.atoms()[0]) for cls in network.children("class") if cls.atoms()}
    padstacks: Dict[str, Node] = {}
    for padstack in (library.children("padstack") if library is not None else []):
        if padstack.atoms():
            padstacks[str(padstack.atoms()[0])] = padstack
    pieces: List[Tuple[int, int, str]] = []
    made: List[str] = []
    new_vias: Dict[str, Tuple[int, str]] = {}                         # name -> (offset after its template, text)
    for cls in network.children("class"):
        atoms = cls.atoms()
        if not atoms:
            continue
        name, members = str(atoms[0]), atoms[1:]
        rule, circuit = cls.child("rule"), cls.child("circuit")
        width_now, clearance_now = _plain_number(rule, "width"), _plain_number(rule, "clearance")
        use_via = circuit.child("use_via") if circuit is not None else None
        via_atom = use_via.atoms()[0] if use_via is not None and use_via.atoms() else None
        via_now = str(via_atom) if via_atom is not None else None
        known = via_from_name(via_now) if via_now else None
        groups: Dict[tuple, List[Atom]] = {}
        kept: List[Atom] = []
        for net in members:
            want = sizes.get(str(net))
            if not want:
                kept.append(net)
                continue
            width = round(float(want["width"]) / unit, 4) if want.get("width") else width_now
            clearance = round(float(want["clearance"]) / unit, 4) if want.get("clearance") else clearance_now
            via = via_now
            if known and want.get("via") and want.get("drill") and via_now in padstacks and abs(unit - 0.001) < 1e-12 \
                    and (abs(known["size"] - float(want["via"])) > 1e-6 or abs(known["drill"] - float(want["drill"])) > 1e-6):
                via = (f"Via[{known['first']}-{known['last']}]_{_number(float(want['via']) / unit)}:"
                       f"{_number(float(want['drill']) / unit)}_um")
            key = (width, clearance, via)
            if key == (width_now, clearance_now, via_now):
                kept.append(net)
            else:
                groups.setdefault(key, []).append(net)
        if not groups:
            continue
        texts = [_class_text(dsn_text, cls, name, kept)]
        for key, nets in sorted(groups.items(), key=lambda entry: tuple(str(value) for value in entry[0])):
            width, clearance, via = key
            index = len(made) + 1
            copy_name = f"{prefix}_{index}"
            while copy_name in existing:
                index += 1
                copy_name = f"{prefix}_{index}"
            existing.add(copy_name)
            made.append(copy_name)
            parts = ["(class " + quote(copy_name)] + _member_lines(nets)
            for sub in cls.children():
                body = dsn_text[sub.start:sub.end]
                if sub.head == "rule":
                    if width is not None:
                        body = re.sub(r"\(width\s+[-0-9.]+\s*\)", f"(width {_number(width)})", body, count=1)
                    if clearance is not None:
                        body = re.sub(r"\(clearance\s+[-0-9.]+\s*\)", f"(clearance {_number(clearance)})", body, count=1)
                elif sub.head == "circuit" and via and via != via_now and via_atom is not None:
                    body = body.replace(via_atom.raw, f'"{via}"')
                parts.append("\n      " + body)
            parts.append("\n    )")
            texts.append("".join(parts))
            if via and via != via_now and via not in padstacks and via not in new_vias:
                template = padstacks[via_now]
                diameter = _number(via_from_name(via)["size"] / unit)
                body = dsn_text[template.start:template.end].replace(template.atoms()[0].raw, f'"{via}"', 1)
                body = re.sub(r"\(circle\s+(\S+)\s+[-0-9.]+", lambda match: f"(circle {match.group(1)} {diameter}", body)
                new_vias[via] = (template.end, body)
        pieces.append((cls.start, cls.end, "\n    ".join(texts)))
    if new_vias:
        by_offset: Dict[int, List[str]] = {}
        for via, (offset, body) in new_vias.items():
            by_offset.setdefault(offset, []).append(body)
        for offset, bodies in by_offset.items():
            pieces.append((offset, offset, "".join("\n    " + body for body in bodies)))
        listed = structure.child("via") if structure is not None else None
        if listed is not None:
            text = dsn_text[listed.start:listed.end]
            pieces.append((listed.start, listed.end,
                           text[:text.rstrip().rfind(")")].rstrip() + "".join(f' "{via}"' for via in new_vias) + ")"))
    out = dsn_text
    for start, end, replacement in sorted(pieces, reverse=True):
        out = out[:start] + replacement + out[end:]
    return out, made
