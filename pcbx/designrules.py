"""
pcbx.designrules - the rules KiCad's DRC will enforce on a board ("rules in force", hard rule HR-TOOL-02).

KiCad decides a constraint for an item (or a pair of items) in this order:
    1. custom rules of the .kicad_dru file, LATER rules first; the first rule that has the constraint and whose
       condition is true wins (a rule without a condition is always true);
    2. the net class of the net (for a pair: the larger of the two clearances);
    3. the board minima of Board Setup (.kicad_pro -> board.design_settings.rules).
The net class alone is therefore NOT the rule set (sources/FC/H743_FC/ROUTING_LESSONS.md:11: the net class said
0.2 mm clearance and 0.6 mm vias while the .kicad_dru allowed 0.1 mm and 0.4 mm).

    rules = Rules(board, project_file, dru_file)
    r = rules.for_net("/VBAT_PAD")           # NetRules: track_width, track_width_min, clearance, via_diameter ...
    rules.clearance("/USB_DP", "GND")        # mm between copper of two nets
    rules.board["hole_clearance"]            # board-wide minima as DRC applies them to an ordinary net: hole_clearance,
                                             # hole_to_hole, edge_clearance, clearance_min, min_track_width, min_via_diameter,
                                             # min_via_drill, min_via_annular_width (custom rules included)

Conditions are evaluated by a small parser for KiCad's rule expression language: A.NetName, A.NetClass, A.Type,
A.Pad_Type, A.Layer, A.Hole_Size, A.Width ..., comparisons with wildcards ('/Sensors/3V3_*'), &&, ||, !, brackets,
numbers with units. Functions that need geometry (intersectsArea, insideCourtyard, ...) are evaluated through a
callback; without one they count as "unknown" and the rule is listed in `Rules.not_evaluated`.
"""
from __future__ import annotations

import fnmatch
import re
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional

from .kfile import DruFile, DruRule, ProjectFile

# KiCad's defaults for a board without a project file (new-project values of KiCad 9)
KICAD_DEFAULT_MINIMA = {"min_clearance": 0.0, "min_track_width": 0.0, "min_via_diameter": 0.5,
                        "min_via_annular_width": 0.1, "min_through_hole_diameter": 0.3, "min_hole_to_hole": 0.25,
                        "min_hole_clearance": 0.25, "min_copper_edge_clearance": 0.5, "min_connection": 0.0}
KICAD_DEFAULT_CLASS = {"name": "Default", "clearance": 0.2, "track_width": 0.2, "via_diameter": 0.6,
                       "via_drill": 0.3, "diff_pair_width": 0.2, "diff_pair_gap": 0.25, "priority": 2147483647}


# ============================================================================================= expression parser
_TOKEN = re.compile(r"\s*(?:(\|\||&&|==|!=|<=|>=|[()<>!,])|'((?:[^'\\]|\\.)*)'|\"((?:[^\"\\]|\\.)*)\"|"
                    r"([-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?)\s*(mm|mil|mils|in|um|deg|\"|')?|([A-Za-z_][\w.]*))")
_UNITS = {None: 1.0, "mm": 1.0, "mil": 0.0254, "mils": 0.0254, "in": 25.4, '"': 25.4, "um": 0.001, "deg": 1.0, "'": 1.0}


class RuleSyntaxError(ValueError):
    pass


def _tokens(text: str) -> List[tuple]:
    out, position = [], 0
    text = text.strip()
    while position < len(text):
        match = _TOKEN.match(text, position)
        if not match or match.end() == position:
            raise RuleSyntaxError(f"cannot read the rule condition at: {text[position:position + 20]!r}")
        position = match.end()
        if match.group(1):
            out.append(("op", match.group(1)))
        elif match.group(2) is not None:
            out.append(("str", match.group(2)))
        elif match.group(3) is not None:
            out.append(("str", match.group(3)))
        elif match.group(4) is not None:
            out.append(("num", float(match.group(4)) * _UNITS.get(match.group(5), 1.0)))
        else:
            out.append(("id", match.group(6)))
    return out


class _Parser:
    def __init__(self, tokens: List[tuple]):
        self.tokens, self.i = tokens, 0

    def peek(self):
        return self.tokens[self.i] if self.i < len(self.tokens) else ("end", None)

    def take(self, kind=None, value=None):
        token = self.peek()
        if (kind and token[0] != kind) or (value is not None and token[1] != value):
            raise RuleSyntaxError(f"unexpected {token[1]!r} in a rule condition")
        self.i += 1
        return token

    def parse(self):
        node = self.or_expr()
        if self.peek()[0] != "end":
            raise RuleSyntaxError(f"unexpected {self.peek()[1]!r} at the end of a rule condition")
        return node

    def or_expr(self):
        node = self.and_expr()
        while self.peek() == ("op", "||"):
            self.take()
            node = ("or", node, self.and_expr())
        return node

    def and_expr(self):
        node = self.not_expr()
        while self.peek() == ("op", "&&"):
            self.take()
            node = ("and", node, self.not_expr())
        return node

    def not_expr(self):
        if self.peek() == ("op", "!"):
            self.take()
            return ("not", self.not_expr())
        return self.comparison()

    def comparison(self):
        left = self.primary()
        token = self.peek()
        if token[0] == "op" and token[1] in ("==", "!=", "<", ">", "<=", ">="):
            self.take()
            return ("cmp", token[1], left, self.primary())
        return left

    def primary(self):
        kind, value = self.peek()
        if (kind, value) == ("op", "("):
            self.take()
            node = self.or_expr()
            self.take("op", ")")
            return node
        if kind == "str":
            self.take()
            return ("lit", value)
        if kind == "num":
            self.take()
            return ("lit", value)
        if kind == "id":
            self.take()
            if self.peek() == ("op", "("):
                self.take()
                args = []
                while self.peek() != ("op", ")"):
                    args.append(self.or_expr())
                    if self.peek() == ("op", ","):
                        self.take()
                self.take("op", ")")
                return ("call", value, args)
            return ("ref", value)
        raise RuleSyntaxError(f"unexpected {value!r} in a rule condition")


def parse_condition(text: str):
    """The condition of a custom rule as a tree; None for an empty condition (always true)."""
    if not text or not text.strip():
        return None
    return _Parser(_tokens(text)).parse()


UNKNOWN = object()          # the value of something that could not be evaluated


def _compare(op: str, left, right):
    if left is UNKNOWN or right is UNKNOWN:
        return UNKNOWN
    if left is None or right is None:
        return op == "!="
    if isinstance(left, str) or isinstance(right, str):
        a, b = str(left), str(right)
        if op in ("==", "!="):
            equal = fnmatch.fnmatchcase(a.lower(), b.lower()) if any(ch in b for ch in "*?") else a.lower() == b.lower()
            return equal if op == "==" else not equal
        return False
    a, b = float(left), float(right)
    if op == "==":
        return abs(a - b) < 1e-6
    if op == "!=":
        return abs(a - b) >= 1e-6
    return {"<": a < b, ">": a > b, "<=": a <= b + 1e-9, ">=": a >= b - 1e-9}[op]


def evaluate(tree, context: Dict[str, dict], functions: Optional[Callable] = None):
    """True, False or UNKNOWN. `context` maps 'A' / 'B' to property dicts ({'NetName': ..., 'Type': ...}) and
    'L' to the layer name. `functions(obj_name, function_name, args, context)` answers geometry functions."""
    if tree is None:
        return True
    kind = tree[0]
    if kind == "lit":
        return tree[1]
    if kind == "ref":
        name = tree[1]
        if "." in name:
            obj, prop = name.split(".", 1)
            item = context.get(obj)
            if item is None:
                return None
            for key, value in item.items():
                if key.lower() == prop.lower():
                    return value
            return None
        if name == "L":
            return context.get("L")
        return name                           # a bare word is read as text (KiCad allows unquoted values)
    if kind == "call":
        name, args = tree[1], [evaluate(a, context, functions) for a in tree[2]]
        obj, _, function = name.partition(".")
        item = context.get(obj)
        if item is None:
            return False
        lowered = function.lower()
        if lowered == "hasnetclass":
            return any(_compare("==", c, args[0]) is True for c in item.get("NetClasses", [item.get("NetClass")]))
        if lowered == "isplated":
            return bool(item.get("Plated", False))
        if lowered == "existsonlayer":
            return args[0] in item.get("Layers", [])
        if lowered in ("ismicrovia", "isblindburiedvia"):
            return item.get("Via_Type", "") == {"ismicrovia": "micro", "isblindburiedvia": "blind"}[lowered]
        if lowered == "indiffpair":
            return _compare("==", item.get("DiffPair", ""), args[0]) is True if item.get("DiffPair") else False
        if lowered == "memberoffootprint":
            return _compare("==", item.get("Reference", ""), args[0]) is True
        if lowered == "getfield":
            return item.get("Fields", {}).get(args[0])
        if functions is not None:
            return functions(obj, function, args, context)
        return UNKNOWN
    if kind == "not":
        value = evaluate(tree[1], context, functions)
        return UNKNOWN if value is UNKNOWN else not value
    if kind == "and":
        left = evaluate(tree[1], context, functions)
        if left is False:
            return False
        right = evaluate(tree[2], context, functions)
        if right is False:
            return False
        return UNKNOWN if (left is UNKNOWN or right is UNKNOWN) else bool(left) and bool(right)
    if kind == "or":
        left = evaluate(tree[1], context, functions)
        if left is True:
            return True
        right = evaluate(tree[2], context, functions)
        if right is True:
            return True
        return UNKNOWN if (left is UNKNOWN or right is UNKNOWN) else bool(left) or bool(right)
    if kind == "cmp":
        return _compare(tree[1], evaluate(tree[2], context, functions), evaluate(tree[3], context, functions))
    raise RuleSyntaxError(f"unknown node {kind}")


# ============================================================================================= rules in force
@dataclass
class NetRules:
    """What applies to the tracks and vias of one net."""
    net: str
    netclass: str
    track_width: float            # the width to lay (custom rule 'opt', else the net class width)
    track_width_min: float        # never narrower than this
    track_width_max: Optional[float]
    clearance: float              # to copper of another net when no pair rule says otherwise
    via_diameter: float
    via_diameter_min: float
    via_drill: float
    via_drill_min: float
    diff_pair_width: Optional[float]
    diff_pair_gap: Optional[float]
    basis: Dict[str, str] = field(default_factory=dict)     # which rule gave each value


class Rules:
    def __init__(self, board=None, project: Optional[ProjectFile] = None, dru: Optional[DruFile] = None):
        self.project, self.dru = project, dru
        minima = dict(KICAD_DEFAULT_MINIMA)
        if project is not None:
            minima.update({k: v for k, v in project.design_rules.items() if isinstance(v, (int, float))})
        self.minima = minima
        self.classes: Dict[str, dict] = {}
        for entry in (project.net_classes if project is not None else []):
            self.classes[entry.get("name", "Default")] = entry
        self.classes.setdefault("Default", dict(KICAD_DEFAULT_CLASS))
        self.patterns = list(project.netclass_patterns) if project is not None else []
        self.assignments = dict(project.netclass_assignments) if project is not None else {}
        self.custom: List[DruRule] = list(dru.rules) if dru is not None else []
        self._trees = []
        self.syntax_errors: List[str] = []
        for rule in self.custom:
            try:
                self._trees.append(parse_condition(rule.condition))
            except RuleSyntaxError as error:
                self._trees.append(("lit", False))
                self.syntax_errors.append(f"{rule.name}: {error}")
        self.not_evaluated: List[str] = []
        self.functions: Optional[Callable] = None
        self._class_cache: Dict[str, List[str]] = {}
        self.board = self._board_values()

    # ------------------------------------------------------------------ net classes
    def net_classes(self, net: str) -> List[str]:
        """Classes of a net, the one with the highest priority first; always ends with 'Default'."""
        cached = self._class_cache.get(net)
        if cached is not None:
            return cached
        names: List[str] = []
        assigned = self.assignments.get(net)
        if isinstance(assigned, str):
            names.append(assigned)
        elif isinstance(assigned, list):
            names.extend(assigned)
        for entry in self.patterns:
            pattern, name = entry.get("pattern", ""), entry.get("netclass", "")
            if not pattern or name in names:
                continue
            if pattern == net or fnmatch.fnmatchcase(net, pattern):
                names.append(name)
                continue
            try:
                if re.fullmatch(pattern, net):
                    names.append(name)
            except re.error:
                pass
        names = [n for n in names if n in self.classes and n != "Default"]
        names.sort(key=lambda n: self.classes[n].get("priority", 0))
        names.append("Default")
        self._class_cache[net] = names
        return names

    def net_class(self, net: str) -> str:
        return self.net_classes(net)[0]

    def _class_value(self, net: str, key: str):
        for name in self.net_classes(net):
            value = self.classes[name].get(key)
            if isinstance(value, (int, float)) and value > 0:
                return value, f"net class {name}"
        value = KICAD_DEFAULT_CLASS.get(key)
        return value, "KiCad default"

    # ------------------------------------------------------------------ custom rules
    def _context(self, net: str, kind: str = "Track", **extra) -> dict:
        classes = self.net_classes(net)
        context = {"NetName": net, "NetClass": classes[0], "NetClasses": classes, "Type": kind}
        context.update(extra)
        return context

    def _custom(self, constraint: str, a: dict, b: Optional[dict] = None, layer: Optional[str] = None):
        """The winning custom-rule entry {min, opt, max, rule} for a constraint, or None."""
        for index in range(len(self.custom) - 1, -1, -1):
            rule = self.custom[index]
            entry = next((c for c in rule.constraints if c["type"] == constraint), None)
            if entry is None:
                continue
            if rule.layer and layer and rule.layer not in (layer, "outer" if layer in ("F.Cu", "B.Cu") else "inner"):
                continue
            tree = self._trees[index]
            contexts = [{"A": a, "B": b, "L": layer}] if b is None else \
                [{"A": a, "B": b, "L": layer}, {"A": b, "B": a, "L": layer}]
            result = False
            for context in contexts:
                value = evaluate(tree, context, self.functions)
                if value is True:
                    result = True
                    break
                if value is UNKNOWN:
                    result = UNKNOWN
            if result is UNKNOWN:
                if rule.name not in self.not_evaluated:
                    self.not_evaluated.append(rule.name)
                continue
            if result:
                return {**entry, "rule": rule.name}
        return None

    # ------------------------------------------------------------------ what applies
    def _board_values(self) -> dict:
        probe = {"NetName": "", "NetClass": "Default", "NetClasses": ["Default"], "Type": "Track"}
        values = {"clearance_min": self.minima["min_clearance"], "min_track_width": self.minima["min_track_width"],
                  "min_via_diameter": self.minima["min_via_diameter"],
                  "min_via_annular_width": self.minima["min_via_annular_width"],
                  "min_via_drill": self.minima["min_through_hole_diameter"],
                  "hole_to_hole": self.minima["min_hole_to_hole"], "hole_clearance": self.minima["min_hole_clearance"],
                  "edge_clearance": self.minima["min_copper_edge_clearance"]}
        via = dict(probe, Type="Via")
        for key, constraint, a, b in (("hole_to_hole", "hole_to_hole", probe, dict(probe)),
                                      ("hole_clearance", "hole_clearance", probe, dict(probe)),
                                      ("edge_clearance", "edge_clearance", probe, None),
                                      ("clearance_min", "clearance", probe, dict(probe)),
                                      ("min_track_width", "track_width", probe, None),
                                      ("min_via_diameter", "via_diameter", via, None),
                                      ("min_via_drill", "hole_size", via, None),
                                      ("min_via_annular_width", "annular_width", via, None)):
            entry = self._custom(constraint, a, b)
            if entry and isinstance(entry.get("min"), (int, float)):
                values[key] = entry["min"]
                values[key + "_rule"] = entry["rule"]
        return values

    def for_net(self, net: str, layer: Optional[str] = None) -> NetRules:
        basis: Dict[str, str] = {}
        a = self._context(net, "Track", Layer=layer)
        width, basis["track_width"] = self._class_value(net, "track_width")
        width_min, basis["track_width_min"] = self.minima["min_track_width"], "board setup"
        width_max = None
        entry = self._custom("track_width", a, None, layer)
        if entry:
            if isinstance(entry.get("min"), (int, float)):
                width_min, basis["track_width_min"] = entry["min"], f"custom rule {entry['rule']}"
            if isinstance(entry.get("opt"), (int, float)):
                width, basis["track_width"] = entry["opt"], f"custom rule {entry['rule']}"
            if isinstance(entry.get("max"), (int, float)):
                width_max = entry["max"]
        width = max(width, width_min)
        if width_max is not None:
            width = min(width, width_max)

        clearance, basis["clearance"] = self._class_value(net, "clearance")
        other = self._context("", "Track", Layer=layer)
        entry = self._custom("clearance", a, other, layer)
        if entry and isinstance(entry.get("min"), (int, float)):
            clearance, basis["clearance"] = entry["min"], f"custom rule {entry['rule']}"
        clearance = max(clearance, self.minima["min_clearance"])

        via_ctx = self._context(net, "Via")
        via_diameter, basis["via_diameter"] = self._class_value(net, "via_diameter")
        via_drill, basis["via_drill"] = self._class_value(net, "via_drill")
        via_diameter_min, via_drill_min = self.minima["min_via_diameter"], self.minima["min_through_hole_diameter"]
        entry = self._custom("via_diameter", via_ctx)
        if entry:
            if isinstance(entry.get("min"), (int, float)):
                via_diameter_min = entry["min"]
            via_diameter = entry.get("opt") if isinstance(entry.get("opt"), (int, float)) else max(via_diameter_min, 0.0) or via_diameter
            basis["via_diameter"] = f"custom rule {entry['rule']}"
        entry = self._custom("hole_size", via_ctx)
        if entry:
            if isinstance(entry.get("min"), (int, float)):
                via_drill_min = entry["min"]
            via_drill = entry.get("opt") if isinstance(entry.get("opt"), (int, float)) else max(via_drill_min, 0.0) or via_drill
            basis["via_drill"] = f"custom rule {entry['rule']}"
        via_diameter = max(via_diameter, via_diameter_min)
        via_drill = max(via_drill, via_drill_min)

        dp_width, _ = self._class_value(net, "diff_pair_width")
        dp_gap, _ = self._class_value(net, "diff_pair_gap")
        entry = self._custom("diff_pair_gap", a, None, layer)
        if entry and isinstance(entry.get("opt", entry.get("min")), (int, float)):
            dp_gap = entry.get("opt", entry.get("min"))
            basis["diff_pair_gap"] = f"custom rule {entry['rule']}"
        return NetRules(net=net, netclass=self.net_class(net), track_width=width, track_width_min=width_min,
                        track_width_max=width_max, clearance=clearance, via_diameter=via_diameter,
                        via_diameter_min=via_diameter_min, via_drill=via_drill, via_drill_min=via_drill_min,
                        diff_pair_width=dp_width, diff_pair_gap=dp_gap, basis=basis)

    def clearance(self, net_a: str, net_b: str, layer: Optional[str] = None, type_a: str = "Track",
                  type_b: str = "Track", extra_a: Optional[dict] = None, extra_b: Optional[dict] = None,
                  override_a: Optional[float] = None, override_b: Optional[float] = None) -> float:
        """Smallest allowed copper-to-copper distance between items of two different nets.
        `override_a` / `override_b`: the LOCAL clearance of an item (`Pad.clearance_override`). KiCad lets it replace
        the net class AND the custom rules: with one override that value, with two the larger, never below the
        board minimum (KiCad 9.0.6; boards/pic_programmer JP1: 0.2 mm where the class POWER says 0.28)."""
        local = [value for value in (override_a, override_b) if value]
        if local:
            return max(max(local), self.minima["min_clearance"])
        a = self._context(net_a, type_a, Layer=layer, **(extra_a or {}))
        b = self._context(net_b, type_b, Layer=layer, **(extra_b or {}))
        entry = self._custom("clearance", a, b, layer)
        if entry and isinstance(entry.get("min"), (int, float)):
            return max(entry["min"], self.minima["min_clearance"])
        value = max(self._class_value(net_a, "clearance")[0], self._class_value(net_b, "clearance")[0])
        return max(value, self.minima["min_clearance"])

    def hole_clearance(self, override_a: Optional[float] = None, override_b: Optional[float] = None) -> float:
        """Smallest allowed distance between a hole and copper of another net: the board's value, or the larger
        local clearance of the two items when that is more (KiCad: max(board value, override))."""
        local = [value for value in (override_a, override_b) if value]
        return max([self.board["hole_clearance"]] + local)

    def describe(self) -> dict:
        """A short, printable view: board minima, classes, custom rules."""
        return {"board": self.board,
                "classes": {name: {k: entry.get(k) for k in ("clearance", "track_width", "via_diameter", "via_drill")}
                            for name, entry in self.classes.items()},
                "custom_rules": [{"name": r.name, "condition": r.condition, "constraints": r.constraints}
                                 for r in self.custom],
                "syntax_errors": self.syntax_errors, "not_evaluated": self.not_evaluated}
