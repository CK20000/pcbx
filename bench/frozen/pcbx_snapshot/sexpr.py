"""
pcbx.sexpr - lossless S-expression tree for KiCad files (.kicad_pcb, .kicad_sch, .kicad_sym, .kicad_mod,
.kicad_wks, and .kicad_dru with its '#' comments).

Lossless means: `loads(text).dumps() == text` for every input, byte for byte. Each list node keeps the white
space in front of every element and in front of its closing bracket; each atom keeps its raw text (quotes and
escapes included). An edit changes only the atoms and nodes it touches, so an untouched part of a file is
written back exactly as it was read.

    doc = load(path)                      # Document
    board = doc.root                      # Node, head 'kicad_pcb'
    for seg in board.children("segment"):
        width = seg.fvalue("width")
    seg.child("width").set_atoms(0.2)     # change a value in place
    board.append(build(["via", ["at", 10, 20], ["size", 0.4], ["drill", 0.2],
                        ["layers", Q("F.Cu"), Q("B.Cu")], ["net", 3]], indent=1, style=doc.style))
    dump(doc, new_path)

Idea of the reader taken from kicad_plugin/twinlib/sexpr.py (copy in sources/kicad_plugin/twinlib/, recorded in
boards/SOURCES.md), which parses to plain lists and drops the white space; this module keeps it.
Standard library only.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Iterator, List, Optional, Sequence, Union

__all__ = ["Atom", "Node", "Document", "Q", "loads", "load", "dump", "build", "fmt_number", "SexprError"]

_TOKEN = re.compile(r'(\s+)|(\()|(\))|("(?:[^"\\]|\\.)*")|([^\s()"]+)')
_TOKEN_COMMENTS = re.compile(r'((?:\s+|#[^\n]*)+)|(\()|(\))|("(?:[^"\\]|\\.)*")|([^\s()"]+)')
_ESCAPES = {"n": "\n", "r": "\r", "t": "\t", "\\": "\\", '"': '"'}
_NEEDS_QUOTES = re.compile(r'[\s()"\\]|^$')
# Defects known to exist in files KiCad itself wrote; KiCad's own reader tolerates them, so this one does too
# and writes them back unchanged.  KiCad 9.0.0 wrote teardrop settings as "(curved_edges no)filter_ratio 0.9)":
# the opening bracket of filter_ratio is missing (found by kicad_plugin/twinlib/sexpr.py, _KNOWN_DEFECTS).
KNOWN_DEFECT_HEADS = frozenset({"filter_ratio"})


class SexprError(ValueError):
    """The text is not a well-formed S-expression (position in the message)."""


def fmt_number(value) -> str:
    """A number as KiCad writes it: at most 6 decimals, no trailing zeros, no '-0'."""
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, int):
        return str(value)
    text = f"{float(value):.6f}".rstrip("0").rstrip(".")
    return "0" if text in ("-0", "") else text


class Q(str):
    """A string that must be written in quotes: build(["layer", Q("F.Cu")])."""
    __slots__ = ()


class Atom:
    """One token. `raw` is the text exactly as in the file."""
    __slots__ = ("raw",)

    def __init__(self, raw: str):
        self.raw = raw

    @staticmethod
    def of(value, quoted: Optional[bool] = None) -> "Atom":
        """An atom for a Python value. Numbers are formatted like KiCad's; a `Q` string, or a string with
        blanks, brackets or quotes, is quoted; `quoted=True` forces quotes."""
        if isinstance(value, Atom):
            return Atom(value.raw)
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            return Atom(fmt_number(value))
        if isinstance(value, bool):
            return Atom("yes" if value else "no")
        text = str(value)
        if quoted or isinstance(value, Q) or (quoted is None and _NEEDS_QUOTES.search(text)):
            return Atom('"' + text.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n") + '"')
        return Atom(text)

    @property
    def quoted(self) -> bool:
        return self.raw.startswith('"')

    @property
    def value(self) -> str:
        raw = self.raw
        if raw.startswith('"'):
            body = raw[1:-1]
            if "\\" in body:
                return re.sub(r"\\(.)", lambda m: _ESCAPES.get(m.group(1), m.group(1)), body)
            return body
        return raw

    def as_float(self) -> float:
        return float(self.raw)

    def as_int(self) -> int:
        return int(self.raw)

    def __str__(self) -> str:
        return self.value

    def __repr__(self) -> str:
        return f"Atom({self.raw})"

    def __eq__(self, other) -> bool:
        if isinstance(other, Atom):
            return self.raw == other.raw
        if isinstance(other, str):
            return self.value == other
        return NotImplemented

    def __hash__(self) -> int:
        return hash(self.raw)


Item = Union[Atom, "Node"]


class Node:
    """A list `(head item item ...)`. `items[i]` is preceded by the white space `ws[i]`; `tail` is the white
    space in front of the closing bracket. `open` is the opening bracket as written: "(" - or "" for a list
    that a known KiCad file defect wrote without one (see KNOWN_DEFECT_HEADS)."""
    __slots__ = ("items", "ws", "tail", "open")

    def __init__(self, items: Optional[List[Item]] = None, ws: Optional[List[str]] = None, tail: str = ""):
        self.items = items if items is not None else []
        self.ws = ws if ws is not None else []
        self.tail = tail
        self.open = "("

    # ------------------------------------------------------------------ reading
    @property
    def head(self) -> str:
        if self.items and isinstance(self.items[0], Atom):
            return self.items[0].value
        return ""

    def children(self, key: Optional[str] = None) -> Iterator["Node"]:
        """Direct child lists, optionally only those whose head is `key`."""
        for item in self.items:
            if item.__class__ is Node and (key is None or item.head == key):
                yield item

    def child(self, key: str) -> Optional["Node"]:
        for item in self.items:
            if item.__class__ is Node and item.head == key:
                return item
        return None

    def atoms(self) -> List[Atom]:
        """Direct atoms after the head."""
        return [item for item in self.items[1:] if item.__class__ is Atom]

    def values(self) -> List[str]:
        return [item.value for item in self.items[1:] if item.__class__ is Atom]

    def value(self, key: Optional[str] = None, default=None, index: int = 0):
        """`node.value("layer")` -> first atom of the child (layer X); `node.value()` -> own first atom."""
        node = self if key is None else self.child(key)
        if node is None:
            return default
        atoms = node.atoms()
        return atoms[index].value if len(atoms) > index else default

    def fvalue(self, key: Optional[str] = None, default: float = 0.0, index: int = 0) -> float:
        text = self.value(key, None, index)
        if text is None:
            return default
        try:
            return float(text)
        except ValueError:
            return default

    def floats(self, key: Optional[str] = None) -> List[float]:
        node = self if key is None else self.child(key)
        if node is None:
            return []
        out = []
        for atom in node.atoms():
            try:
                out.append(float(atom.raw))
            except ValueError:
                pass
        return out

    def has_flag(self, flag: str) -> bool:
        """True for a bare atom `flag`, or a child `(flag)` / `(flag yes)`."""
        for item in self.items[1:]:
            if item.__class__ is Atom:
                if item.raw == flag:
                    return True
            elif item.head == flag:
                values = item.values()
                return not values or values[0] in ("yes", "true")
        return False

    def walk(self, key: str) -> Iterator["Node"]:
        """Depth-first search for every list whose head is `key` (this node included)."""
        stack = [self]
        while stack:
            node = stack.pop()
            if node.head == key:
                yield node
            for item in reversed(node.items):
                if item.__class__ is Node:
                    stack.append(item)

    # ------------------------------------------------------------------ editing
    def set_atoms(self, *values) -> None:
        """Replace the atoms after the head, keeping child lists and, where the count allows, white space."""
        old_positions = [i for i, item in enumerate(self.items) if i > 0 and item.__class__ is Atom]
        new_atoms = [Atom.of(v) for v in values]
        for position, atom in zip(old_positions, new_atoms):
            self.items[position] = atom
        if len(new_atoms) < len(old_positions):
            for position in reversed(old_positions[len(new_atoms):]):
                del self.items[position]
                del self.ws[position]
        elif len(new_atoms) > len(old_positions):
            at = (old_positions[-1] + 1) if old_positions else 1
            for offset, atom in enumerate(new_atoms[len(old_positions):]):
                self.items.insert(at + offset, atom)
                self.ws.insert(at + offset, " ")

    def append(self, item: Item, ws: Optional[str] = None) -> Item:
        return self.insert(len(self.items), item, ws)

    def insert(self, index: int, item: Item, ws: Optional[str] = None) -> Item:
        """Insert `item` at position `index` of `items`. Without `ws` it gets the white space of its
        neighbour (the item now at `index`, else the last one), which keeps the file's indentation."""
        if ws is None:
            if index < len(self.items) and index > 0:
                ws = self.ws[index]
            elif self.items and len(self.items) > 1:
                ws = self.ws[-1]
            else:
                ws = " "
        self.items.insert(index, item)
        self.ws.insert(index, ws)
        return item

    def remove(self, item: Item) -> bool:
        """Remove a direct child (by identity) together with the white space in front of it."""
        for i, existing in enumerate(self.items):
            if existing is item:
                del self.items[i]
                del self.ws[i]
                return True
        return False

    def remove_children(self, key: str) -> int:
        keep_items, keep_ws, removed = [], [], 0
        for item, ws in zip(self.items, self.ws):
            if item.__class__ is Node and item.head == key:
                removed += 1
            else:
                keep_items.append(item)
                keep_ws.append(ws)
        self.items, self.ws = keep_items, keep_ws
        return removed

    def set(self, key: str, *values) -> "Node":
        """Set the child `(key v1 v2 ...)`, creating it at the end when it does not exist."""
        node = self.child(key)
        if node is None:
            node = Node([Atom(key)], [""], "")
            self.append(node)
        node.set_atoms(*values)
        return node

    def index_of(self, item: Item) -> int:
        for i, existing in enumerate(self.items):
            if existing is item:
                return i
        return -1

    # ------------------------------------------------------------------ writing
    def dumps(self) -> str:
        out: List[str] = []
        _write_iterative(self, out)
        return "".join(out)

    def __repr__(self) -> str:
        return f"Node({self.head}, {len(self.items) - 1} items)"


def _write_iterative(root: Node, out: List[str]) -> None:
    """Depth can reach a few dozen levels only, but an explicit stack keeps big files fast and safe."""
    stack: List = [root]
    append = out.append
    while stack:
        entry = stack.pop()
        if entry.__class__ is str:
            append(entry)
            continue
        node: Node = entry
        append(node.open)
        todo = [node.tail + ")"]
        ws = node.ws
        items = node.items
        # emit atoms directly until the first child list, then defer the rest through the stack
        i, n = 0, len(items)
        while i < n and items[i].__class__ is Atom:
            append(ws[i])
            append(items[i].raw)
            i += 1
        if i < n:
            rest = []
            while i < n:
                item = items[i]
                rest.append(ws[i])
                rest.append(item.raw if item.__class__ is Atom else item)
                i += 1
            todo = rest + todo
            stack.extend(reversed(todo))
        else:
            append(todo[0])


class Document:
    """A whole file: top-level forms with the white space (and, for .kicad_dru, comments) in front of each,
    and the text after the last one. `prefix` holds a UTF-8 byte-order mark when the file had one."""
    __slots__ = ("items", "ws", "tail", "prefix", "path", "defects")

    def __init__(self):
        self.items: List[Item] = []
        self.ws: List[str] = []
        self.tail = ""
        self.prefix = ""
        self.path: Optional[Path] = None
        self.defects = 0                  # lists read without their opening bracket (known KiCad file defect)

    @property
    def root(self) -> Node:
        for item in self.items:
            if item.__class__ is Node:
                return item
        raise SexprError("the document has no list")

    def nodes(self, key: Optional[str] = None) -> Iterator[Node]:
        for item in self.items:
            if item.__class__ is Node and (key is None or item.head == key):
                yield item

    @property
    def style(self) -> str:
        """Indentation unit of the file: a tab (KiCad 8 and later) or two blanks (KiCad 6 / 7)."""
        root = self.root
        for ws in root.ws[1:8]:
            if "\n" in ws:
                indent = ws.rsplit("\n", 1)[1]
                if indent:
                    return "\t" if indent[0] == "\t" else "  "
        return "\t"

    @property
    def newline(self) -> str:
        root = self.root
        for ws in root.ws[1:8]:
            if "\r\n" in ws:
                return "\r\n"
            if "\n" in ws:
                return "\n"
        return "\n"

    def dumps(self) -> str:
        out: List[str] = [self.prefix]
        for ws, item in zip(self.ws, self.items):
            out.append(ws)
            if item.__class__ is Atom:
                out.append(item.raw)
            else:
                _write_iterative(item, out)
        out.append(self.tail)
        return "".join(out)


def loads(text: str, comments: bool = False) -> Document:
    """Parse a text. `comments=True` treats '#' to the end of the line as white space (.kicad_dru)."""
    doc = Document()
    if text.startswith("\ufeff"):
        doc.prefix, text = "\ufeff", text[1:]
    pattern = _TOKEN_COMMENTS if comments else _TOKEN
    stack: List = []                      # open nodes
    cur_items, cur_ws = doc.items, doc.ws
    pending = ""
    position = 0
    length = len(text)
    previous = 0
    for match in pattern.finditer(text):
        if match.start() != position:
            raise SexprError(f"unexpected character {text[position]!r} at offset {position}")
        position = match.end()
        kind = match.lastindex
        if kind == 1:
            pending = match.group(1)
            continue
        if kind == 5 and previous == 3 and not pending and match.group(5) in KNOWN_DEFECT_HEADS:
            node = Node()                 # a list written without its opening bracket
            node.open = ""
            cur_items.append(node)
            cur_ws.append("")
            stack.append((cur_items, cur_ws, node))
            cur_items, cur_ws = node.items, node.ws
            doc.defects += 1
        previous = kind
        if kind == 2:
            node = Node()
            cur_items.append(node)
            cur_ws.append(pending)
            pending = ""
            stack.append((cur_items, cur_ws, node))
            cur_items, cur_ws = node.items, node.ws
        elif kind == 3:
            if not stack:
                raise SexprError(f"closing bracket without an opening one at offset {match.start()}")
            parent_items, parent_ws, node = stack.pop()
            node.tail = pending
            pending = ""
            cur_items, cur_ws = parent_items, parent_ws
        else:
            cur_items.append(Atom(match.group(kind)))
            cur_ws.append(pending)
            pending = ""
    if position != length:
        raise SexprError(f"unexpected character {text[position]!r} at offset {position}")
    if stack:
        raise SexprError(f"{len(stack)} bracket(s) not closed at the end of the text")
    doc.tail = pending
    return doc


def load(path, comments: Optional[bool] = None) -> Document:
    """Read a file as UTF-8 without touching its line ends."""
    path = Path(path)
    raw = path.read_bytes()
    text = raw.decode("utf-8")
    if comments is None:
        comments = path.suffix.lower() == ".kicad_dru"
    doc = loads(text, comments=comments)
    doc.path = path
    return doc


def dump(doc: Document, path) -> None:
    """Write a document as UTF-8, bytes exactly as `dumps()` gives them."""
    Path(path).write_bytes(doc.dumps().encode("utf-8"))


def build(expr: Sequence, indent: int = 1, style: str = "\t", newline: str = "\n") -> Node:
    """A Node from nested Python lists, laid out the way KiCad 8/9 writes: one child list per line, atoms on
    the line of their head. `indent` is the nesting level of the new node itself; the caller passes the white
    space in front of it to `Node.insert` (or lets insert copy the neighbour's).

    A list whose items are all atoms is written on one line.  Lists nested deeper than that go on their own
    lines, one indentation level further in; the points of a (pts ...) list go four to a line.
    """
    def is_flat(e) -> bool:
        return not any(isinstance(x, (list, tuple)) for x in e)

    def make(e, level: int) -> Node:
        node = Node()
        only_flat_pairs = all(isinstance(x, (list, tuple)) and is_flat(x) and x and x[0] == "xy" for x in e[1:]) \
            and len(e) > 1
        for i, x in enumerate(e):
            if isinstance(x, (list, tuple)):
                child = make(x, level + 1)
                if only_flat_pairs:
                    # (pts (xy ..) (xy ..)): KiCad wraps these; four per line is close enough and re-read the same
                    ws = (newline + style * (level + 1)) if (i - 1) % 4 == 0 else " "
                else:
                    ws = newline + style * (level + 1)
                node.items.append(child)
                node.ws.append(ws)
            else:
                node.items.append(Atom.of(x))
                node.ws.append("" if i == 0 else " ")
        node.tail = "" if is_flat(e) else newline + style * level
        return node

    return make(list(expr), indent)
