# Vendored unchanged from C:\\Users\\user\\Desktop\\kicad_plugin\\twinlib\\sexpr.py (the owner's KiCad digital twin).
# Copy recorded in boards/SOURCES.md as sources/kicad_plugin/twinlib/sexpr.py. Only this header was added.
# Reused by pcbx for part classification (docs/TASK_BRIEF.md: "REUSE working code from here").
"""
Minimal, fast S-expression reader for KiCad files (.kicad_pcb, .kicad_sch,
.kicad_sym, .kicad_mod, .kicad_pro is JSON and not handled here).

The parsed tree is made of plain Python lists.  The head of every list is the
keyword (a ``str``).  Atoms are kept as ``str``; quoted strings are returned
as :class:`QStr` (a ``str`` subclass) so callers can tell ``"1"`` from ``1``
when it matters (pad numbers, net names that look like numbers, ...).

No KiCad installation and no third-party module is needed.
"""
from __future__ import annotations

import re
from typing import Iterator, List, Optional, Union


class QStr(str):
    """A string that was quoted in the source file."""
    __slots__ = ()


Node = Union[str, List["Node"]]

_TOKEN_RE = re.compile(
    r'''\s*(?:
        (?P<open>\()
      | (?P<close>\))
      | "(?P<qstr>(?:[^"\\]|\\.)*)"
      | (?P<atom>[^\s()"]+)
    )''',
    re.VERBOSE | re.DOTALL,
)

_ESCAPES = {"n": "\n", "t": "\t", "r": "\r", '"': '"', "\\": "\\"}
_UNESC_RE = re.compile(r"\\(.)", re.DOTALL)


def _unescape(s: str) -> str:
    if "\\" not in s:
        return s
    return _UNESC_RE.sub(lambda m: _ESCAPES.get(m.group(1), m.group(1)), s)


class SexprError(ValueError):
    pass


def loads(text: str) -> list:
    """Parse one S-expression document and return its root list."""
    stack: List[list] = []
    current: Optional[list] = None
    root: Optional[list] = None
    pos = 0
    n = len(text)
    match = _TOKEN_RE.match
    while pos < n:
        m = match(text, pos)
        if m is None:
            if text[pos:].strip() == "":
                break
            raise SexprError(f"unexpected character at offset {pos}: {text[pos:pos + 20]!r}")
        pos = m.end()
        kind = m.lastgroup
        if kind == "open":
            new: list = []
            if current is not None:
                current.append(new)
                stack.append(current)
            current = new
        elif kind == "close":
            if current is None:
                raise SexprError(f"unbalanced ')' at offset {pos}")
            if stack:
                current = stack.pop()
            else:
                root = current
                current = None
        elif kind == "qstr":
            if current is None:
                raise SexprError("string outside of a list")
            current.append(QStr(_unescape(m.group("qstr"))))
        elif kind == "atom":
            if current is None:
                raise SexprError("atom outside of a list")
            current.append(m.group("atom"))
        else:  # trailing whitespace
            break
    if current is not None or stack:
        raise SexprError("unbalanced '(' - file is truncated")
    if root is None:
        raise SexprError("no S-expression found")
    return root


def decode(raw: bytes) -> str:
    """Text of a KiCad file.  KiCad writes UTF-8 without a byte-order mark; a file that went
    through another tool may carry one, which would otherwise read as an atom before the '('."""
    return raw.decode("utf-8-sig", errors="replace")


def load(path) -> list:
    with open(path, "rb") as f:
        return loads(decode(f.read()))


# Defects known to exist in files KiCad itself wrote.  KiCad's own reader
# tolerates them, so this reader has to as well.
_KNOWN_DEFECTS = [
    # KiCad 9.0.0 wrote pad / via teardrop settings as
    #     (curved_edges no)filter_ratio 0.9)
    # - the opening parenthesis of filter_ratio is missing
    (re.compile(r"\)(filter_ratio\s+[-0-9.eE]+\))"), r")(\1",
     "teardrop entr{y} written without '(' before filter_ratio (KiCad 9.0 file defect)"),
]


def repair_known_defects(text: str):
    """(text, [notes]) - fixes the defects listed above; untouched when there are none."""
    notes = []
    for rx, repl, what in _KNOWN_DEFECTS:
        text, n = rx.subn(repl, text)
        if n:
            notes.append(f"repaired {n} " + what.format(y="y" if n == 1 else "ies"))
    return text, notes


def loads_tolerant(text: str):
    """Parse; on a structure error repair the known KiCad file defects and try once more.

    Returns (root, [notes])."""
    try:
        return loads(text), []
    except SexprError:
        fixed, notes = repair_known_defects(text)
        if not notes:
            raise
        return loads(fixed), notes


# --------------------------------------------------------------------------
# Tree helpers
# --------------------------------------------------------------------------
def head(node: Node) -> Optional[str]:
    if isinstance(node, list) and node and isinstance(node[0], str):
        return node[0]
    return None


def children(node: list, key: Optional[str] = None) -> Iterator[list]:
    """Direct child lists, optionally only those whose keyword is *key*."""
    for c in node:
        if isinstance(c, list) and c and (key is None or c[0] == key):
            yield c


def child(node: list, key: str) -> Optional[list]:
    for c in node:
        if isinstance(c, list) and c and c[0] == key:
            return c
    return None


def value(node: list, key: str, default=None, index: int = 1):
    """First atom of the child *key*: (key VALUE ...) -> VALUE."""
    c = child(node, key)
    if c is None or len(c) <= index:
        return default
    v = c[index]
    return v if isinstance(v, str) else default


def fvalue(node: list, key: str, default: float = 0.0, index: int = 1) -> float:
    v = value(node, key, None, index)
    if v is None:
        return default
    try:
        return float(v)
    except ValueError:
        return default


def atoms(node: list) -> List[str]:
    """All direct string atoms after the keyword."""
    return [a for a in node[1:] if isinstance(a, str)]


def has_flag(node: list, flag: str) -> bool:
    """True for a bare atom ``flag`` or a child ``(flag yes)``."""
    for c in node[1:]:
        if isinstance(c, str):
            if c == flag and not isinstance(c, QStr):
                return True
        elif c and c[0] == flag:
            return len(c) < 2 or c[1] not in ("no", "false")
    return False


def xy(node: Optional[list], default=(0.0, 0.0)):
    """(key X Y ...) -> (float, float)."""
    if node is None or len(node) < 3:
        return default
    try:
        return float(node[1]), float(node[2])
    except (TypeError, ValueError):
        return default


def walk(node: list, key: str) -> Iterator[list]:
    """Depth-first search for every list whose keyword is *key*."""
    todo = [node]
    while todo:
        cur = todo.pop()
        for c in cur:
            if isinstance(c, list) and c:
                if c[0] == key:
                    yield c
                todo.append(c)
