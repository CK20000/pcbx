"""
pcbx.kfile - the four file kinds of a KiCad project, read and written without loss.

    .kicad_pcb / .kicad_sch (also .kicad_sym, .kicad_mod, .kicad_wks)   S-expressions  -> pcbx.sexpr.Document
    .kicad_dru   custom design rules: S-expressions with '#' comments  -> DruFile (text + parsed rules)
    .kicad_pro   JSON                                                    -> ProjectFile (text + data)

Round trip: a file that is loaded and saved without a change is written back byte for byte. For the JSON project
file this is done by keeping the original text and writing it back as long as the data is equal to what was read;
only a changed project file is re-serialised (2-blank indentation, keys in their order, as KiCad writes).

Nothing here ever writes to the path a file was loaded from unless the caller passes that path explicitly; the
callers of pcbx always write copies (hard rule HR-OUT-01).
"""
from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path
from typing import Dict, List, Optional

from . import sexpr

SEXPR_SUFFIXES = (".kicad_pcb", ".kicad_sch", ".kicad_sym", ".kicad_mod", ".kicad_wks")


def sha256_of(path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


# --------------------------------------------------------------------------------------------- S-expression files
def load_sexpr(path) -> sexpr.Document:
    return sexpr.load(path)


def save_sexpr(doc: sexpr.Document, path) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    sexpr.dump(doc, path)


# --------------------------------------------------------------------------------------------- project (JSON)
class ProjectFile:
    """A .kicad_pro file. `data` is the JSON object (key order kept); edit it freely."""

    def __init__(self, text: str, path: Optional[Path] = None):
        self.path = path
        self._text = text
        self.data = json.loads(text) if text.strip() else {}
        self._pristine = copy.deepcopy(self.data)

    @classmethod
    def load(cls, path) -> "ProjectFile":
        path = Path(path)
        return cls(path.read_bytes().decode("utf-8"), path)

    @property
    def changed(self) -> bool:
        return self.data != self._pristine

    def dumps(self) -> str:
        if not self.changed:
            return self._text
        newline = "\r\n" if "\r\n" in self._text else "\n"
        text = json.dumps(self.data, indent=2, ensure_ascii=False)
        if newline != "\n":
            text = text.replace("\n", newline)
        return text + newline

    def save(self, path) -> None:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(self.dumps().encode("utf-8"))

    # ---- the parts pcbx needs -------------------------------------------------------------------
    @property
    def design_rules(self) -> dict:
        """board.design_settings.rules: min_clearance, min_track_width, min_via_diameter, ... (mm)."""
        return self.data.get("board", {}).get("design_settings", {}).get("rules", {})

    @property
    def net_classes(self) -> List[dict]:
        return self.data.get("net_settings", {}).get("classes", [])

    @property
    def netclass_patterns(self) -> List[dict]:
        """[{'netclass': name, 'pattern': text}] - how nets are assigned to classes (KiCad 7 and later)."""
        return self.data.get("net_settings", {}).get("netclass_patterns", []) or []

    @property
    def netclass_assignments(self) -> Dict[str, object]:
        """{net name: class name or list of names} - explicit assignments (older projects, KiCad 9 again)."""
        return self.data.get("net_settings", {}).get("netclass_assignments", {}) or {}

    @property
    def severities(self) -> Dict[str, str]:
        return self.data.get("board", {}).get("design_settings", {}).get("rule_severities", {})


# --------------------------------------------------------------------------------------------- custom rules
class DruRule:
    """One (rule ...) of a .kicad_dru file."""

    def __init__(self, node: sexpr.Node):
        self.node = node
        atoms = node.atoms()
        self.name = atoms[0].value if atoms else ""
        self.layer = node.value("layer")
        self.condition = node.value("condition") or ""
        self.severity = node.value("severity")
        self.constraints: List[dict] = []
        for constraint in node.children("constraint"):
            atoms = constraint.atoms()
            entry = {"type": atoms[0].value if atoms else "", "flags": [a.value for a in atoms[1:]]}
            for key in ("min", "opt", "max"):
                child = constraint.child(key)
                if child is not None:
                    entry[key] = _length_mm(child.value())
            self.constraints.append(entry)

    def __repr__(self) -> str:
        return f"DruRule({self.name!r}, {self.condition!r}, {self.constraints})"


def _length_mm(text: Optional[str]):
    """'0.8mm' -> 0.8 ; '10mil' -> 0.254 ; '1in' -> 25.4 ; a bare number is taken as mm; other text is kept."""
    if text is None:
        return None
    raw = text.strip()
    for unit, factor in (("mm", 1.0), ("mil", 0.0254), ("in", 25.4), ("um", 0.001)):
        if raw.endswith(unit):
            try:
                return float(raw[: -len(unit)]) * factor
            except ValueError:
                return raw
    try:
        return float(raw)
    except ValueError:
        return raw


class DruFile:
    """A .kicad_dru file: `doc` is the lossless tree (comments kept as white space), `rules` the parsed view."""

    def __init__(self, doc: sexpr.Document):
        self.doc = doc
        self.path = doc.path

    @classmethod
    def load(cls, path) -> "DruFile":
        return cls(sexpr.load(path, comments=True))

    @classmethod
    def new(cls) -> "DruFile":
        return cls(sexpr.loads("(version 1)\n", comments=True))

    @property
    def rules(self) -> List[DruRule]:
        return [DruRule(node) for node in self.doc.nodes("rule")]

    def add_rule(self, name: str, condition: str, constraints: List[tuple], layer: Optional[str] = None,
                 comment: Optional[str] = None) -> None:
        """constraints: [("track_width", {"min": "0.8mm"}), ("clearance", {"min": "0.2mm"})]."""
        expr: List = ["rule", sexpr.Q(name)]
        if layer:
            expr.append(["layer", sexpr.Q(layer)])
        if condition:
            expr.append(["condition", sexpr.Q(condition)])
        for kind, limits in constraints:
            expr.append(["constraint", kind] + [[key, value] for key, value in limits.items()])
        node = sexpr.build(expr, indent=0, style="\t")
        lead = self.doc.tail if self.doc.tail.endswith("\n") or not self.doc.items else self.doc.tail + "\n"
        self.doc.tail = "\n"
        prefix = lead + (f"# {comment}\n" if comment else "")
        self.doc.items.append(node)
        self.doc.ws.append(prefix)

    def dumps(self) -> str:
        return self.doc.dumps()

    def save(self, path) -> None:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(self.dumps().encode("utf-8"))


# --------------------------------------------------------------------------------------------- one call for any file
def roundtrip_bytes(path) -> bytes:
    """What pcbx would write for `path` when nothing was changed. Used by the round-trip test."""
    path = Path(path)
    suffix = path.suffix.lower()
    if suffix == ".kicad_pro":
        return ProjectFile.load(path).dumps().encode("utf-8")
    if suffix == ".kicad_dru":
        return DruFile.load(path).dumps().encode("utf-8")
    if suffix in SEXPR_SUFFIXES:
        return sexpr.load(path).dumps().encode("utf-8")
    raise ValueError(f"not a KiCad file pcbx handles: {path.name}")
