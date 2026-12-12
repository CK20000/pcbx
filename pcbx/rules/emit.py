"""
pcbx.rules.emit - the net classes and custom rules of rules.json, written into a project COPY.

    emit(project_copy, rules) -> {"pro": Path | None, "dru": Path | None, "inserted": {rule: project rule}, "notes": [...]}
    in_force(before, after, rules) -> [problems]        the copy read back: nothing loosened, every rule in force

What is written (swarm/INTERFACES.md 5.3):

  <stem>.kicad_pro   net classes `pcbx_...` (a copy of the project's `Default` class with the derived track width,
                     clearance, via and pair geometry) and one assignment pattern per net. A class written by an
                     earlier run is replaced. A board without a project file gets a new one with KiCad's own
                     defaults, which is what KiCad uses when the file is missing.
  <stem>.kicad_dru   custom rules `pcbx width <net>` and `pcbx clearance <net>`.

pcbx never loosens a rule of the project. KiCad takes, for each constraint, the LAST rule of the file whose
condition is true (pcbx.designrules). A rule of pcbx is therefore appended after the project's rules - unless a
rule of the project asks for MORE than it for the same constraint (a larger minimum or preferred value, or a
maximum below it): then it is inserted just before the first such rule, so that every rule of the project that
asks for more keeps its precedence wherever its condition is true. This needs no reading of the conditions; the
price is that such a rule of the project can also win where it asks for less - `in_force` reports that.

Writing happens only inside a run folder (marker `.pcbx_run`) or below the repository's `tmp/`: the input project
is never a target (HR-OUT-01).
"""
from __future__ import annotations

import sys
import types
from pathlib import Path
from typing import Dict, List, Optional

from .. import ROOT, __version__, sexpr
from ..kfile import DruFile, DruRule, ProjectFile

RUN_MARKER = ".pcbx_run"
RULE_PREFIX = "pcbx "
HEADER_BEGINS = "added by pcbx"
CLASS_PREFIX = "pcbx_"
EPS = 1e-9
CLASS_KEYS = ("clearance", "track_width", "via_diameter", "via_drill", "diff_pair_width", "diff_pair_gap")
# the `Default` class and the net settings KiCad 9 writes for a new project
DEFAULT_CLASS = {"bus_width": 12, "clearance": 0.2, "diff_pair_gap": 0.25, "diff_pair_via_gap": 0.25, "diff_pair_width": 0.2,
                 "line_style": 0, "microvia_diameter": 0.3, "microvia_drill": 0.1, "name": "Default",
                 "pcb_color": "rgba(0, 0, 0, 0.000)", "priority": 2147483647, "schematic_color": "rgba(0, 0, 0, 0.000)",
                 "track_width": 0.2, "via_diameter": 0.6, "via_drill": 0.3, "wire_width": 6}


class EmitError(ValueError):
    pass


def emit(project_copy, rules: dict, allow_any_folder: bool = False) -> dict:
    """Write `rules["netclasses"]` and `rules["custom_rules"]` into the project COPY. Open the project again
    afterwards (`Project.open(result["pro"] or project_copy.pcb_path)`): a Project object reads its rules once."""
    if not allow_any_folder and not _is_copy(project_copy.dir):
        raise EmitError(f"{project_copy.dir} is not a working copy (no {RUN_MARKER} above it): pcbx writes rules only into a COPY "
                        "of the project - Project.copy_to(<run folder>/work) first (HR-OUT-01)")
    notes: List[str] = []
    pro = _write_classes(project_copy, rules.get("netclasses") or [])
    dru, inserted = _write_rules(project_copy, rules.get("custom_rules") or [])
    by_rule: Dict[str, List[str]] = {}
    for name, before in inserted.items():
        by_rule.setdefault(before, []).append(name)
    for before, names in by_rule.items():
        notes.append(f"{len(names)} rules of pcbx stand before the project's rule `{before}` in the rules file: that rule asks for "
                     f"more where it applies and keeps its precedence ({', '.join('`' + name + '`' for name in names[:3])}"
                     f"{' ...' if len(names) > 3 else ''})")
    return {"pro": pro, "dru": dru, "inserted": inserted, "notes": notes}


def _is_copy(folder: Path) -> bool:
    folder = Path(folder).resolve()
    if any((parent / RUN_MARKER).exists() for parent in (folder, *folder.parents)):
        return True
    try:
        folder.relative_to((ROOT / "tmp").resolve())
        return True
    except ValueError:
        return False


# --------------------------------------------------------------------------------------------- net classes
def _new_project(stem: str) -> dict:
    return {"board": {}, "meta": {"filename": f"{stem}.kicad_pro", "version": 3},
            "net_settings": {"classes": [dict(DEFAULT_CLASS)], "meta": {"version": 4}, "net_colors": None,
                             "netclass_assignments": None, "netclass_patterns": []}}


def _write_classes(project_copy, wanted: List[dict]) -> Optional[Path]:
    path = Path(project_copy.pro_path)
    if not path.is_file():
        if not wanted:
            return None
        pro = ProjectFile("", path)
        pro.data = _new_project(project_copy.name)
    else:
        pro = ProjectFile.load(path)
        if not wanted:
            return path
    settings = pro.data.setdefault("net_settings", {})
    classes = settings.get("classes")
    if not isinstance(classes, list):
        classes = settings["classes"] = []
    default = next((entry for entry in classes if entry.get("name") == "Default"), None)
    if default is None:
        default = dict(DEFAULT_CLASS)
        classes.insert(0, default)
    patterns = settings.get("netclass_patterns")
    if not isinstance(patterns, list):
        patterns = settings["netclass_patterns"] = []
    names = {group["name"] for group in wanted}
    classes[:] = [entry for entry in classes if entry.get("name") not in names]       # an earlier run: replaced, not doubled
    patterns[:] = [entry for entry in patterns if entry.get("netclass") not in names]
    taken = [entry["priority"] for entry in classes
             if entry.get("name") != "Default" and isinstance(entry.get("priority"), int)]
    priority = max(taken, default=-1) + 1              # after every class of the project (0 is KiCad's highest)
    for group in wanted:
        if not str(group["name"]).startswith(CLASS_PREFIX):
            raise EmitError(f"net class {group['name']!r}: pcbx writes only classes named {CLASS_PREFIX}...")
        entry = dict(default)
        entry["name"] = group["name"]
        for key in CLASS_KEYS:
            if group.get(key) is not None:
                entry[key] = round(float(group[key]), 4)
        if "priority" in default:
            entry["priority"] = priority
            priority += 1
        classes.append(entry)
        patterns.extend({"netclass": group["name"], "pattern": net} for net in group["nets"])
    pro.save(path)
    return path


# --------------------------------------------------------------------------------------------- custom rules
def _number(text) -> Optional[float]:
    """'0.95mm' -> 0.95; a number stays; anything else None."""
    if isinstance(text, (int, float)):
        return float(text)
    if isinstance(text, str):
        try:
            return float(text.strip().lower().replace("mm", ""))
        except ValueError:
            return None
    return None


def _layers_meet(first: Optional[str], second: Optional[str]) -> bool:
    """Can a rule limited to `first` and one limited to `second` (a layer name, 'outer', 'inner' or None) apply to
    the same item?"""
    if not first or not second or first == second:
        return True

    def side(clause: str) -> str:
        return "outer" if clause in ("outer", "F.Cu", "B.Cu") else "inner"
    if first in ("outer", "inner") or second in ("outer", "inner"):
        return side(first) == side(second)
    return False


def _rule_indices(dru: DruFile) -> List[int]:
    """Indices in dru.doc.items of the (rule ...) nodes, in file order."""
    wanted = [id(node) for node in dru.doc.nodes("rule")]
    return [index for index, item in enumerate(dru.doc.items) if id(item) in wanted]


def _asks_more(existing: DruRule, kind: str, least: float, preferred: float, layer: Optional[str]) -> bool:
    """Does a rule of the project ask, for the constraint `kind`, for more than (least, preferred)?"""
    if not _layers_meet(existing.layer, layer):
        return False
    for constraint in existing.constraints:
        if constraint["type"] != kind:
            continue
        low, opt, high = (constraint.get(key) for key in ("min", "opt", "max"))
        if isinstance(low, (int, float)) and low > least + EPS:
            return True
        if isinstance(opt, (int, float)) and opt > preferred + EPS:
            return True
        if isinstance(high, (int, float)) and high < least - EPS:
            return True
    return False


def _write_rules(project_copy, wanted: List[dict]):
    path = Path(project_copy.dru_path)
    if not path.is_file() and not wanted:
        return None, {}
    dru = DruFile.load(path) if path.is_file() else DruFile.new()
    if not wanted:
        return path, {}
    doc = dru.doc
    names = [rule["name"] for rule in wanted]
    if len(set(names)) != len(names) or not all(name.startswith(RULE_PREFIX) for name in names):
        raise EmitError("custom rules of pcbx need distinct names that begin with 'pcbx '")
    newline = "\r\n" if "\r\n" in dru.dumps() else "\n"
    for index in reversed(_rule_indices(dru)):                    # an earlier run: replaced, not doubled
        if DruRule(doc.items[index]).name in names:
            before = doc.ws[index].split("# " + HEADER_BEGINS)[0]  # what stood at the end of the project's file
            last = index == len(doc.items) - 1
            del doc.items[index]
            del doc.ws[index]
            if last and before:
                doc.tail = before
    header = (f"{HEADER_BEGINS} {__version__} (`pcbx rules`; rules_report.md beside this file says how each value was derived). "
              "Nothing of the project was changed.")
    inserted: Dict[str, str] = {}
    headed = False
    for rule in wanted:
        if len(rule["constraints"]) != 1:
            raise EmitError(f"{rule['name']}: one constraint per rule of pcbx")
        kind, limits = rule["constraints"][0]
        least = _number(limits.get("min")) or 0.0
        preferred = _number(limits.get("opt")) or least
        target = None
        for index in _rule_indices(dru):
            existing = DruRule(doc.items[index])
            if not existing.name.startswith(RULE_PREFIX) and _asks_more(existing, kind, least, preferred, rule.get("layer")):
                target = index
                inserted[rule["name"]] = existing.name
                break
        comment = header if target is None and not headed else None
        dru.add_rule(rule["name"], rule["condition"], [(kind, dict(limits))], layer=rule.get("layer"), comment=comment)
        if target is None:
            headed = True
        else:                                                     # move the new last node in front of that rule
            node = doc.items.pop()
            doc.ws.pop()
            doc.items.insert(target, node)
            doc.ws.insert(target, newline)
    text = dru.dumps()
    read_back = [rule.name for rule in DruFile(sexpr.loads(text, comments=True)).rules]
    if sorted(name for name in read_back if name in names) != sorted(names):
        raise EmitError("the rules file does not read back with the rules that were added")
    dru.save(path)
    return path, inserted


# --------------------------------------------------------------------------------------------- reading it back
def in_force(before, after, rules: dict) -> List[str]:
    """Compare the rules of the input (`before`: pcbx.designrules.Rules) with those of the copy (`after`) for every
    net of rules.json: a width minimum, a preferred width or a clearance that got SMALLER is a loosened rule (must
    never happen); a value of pcbx that the copy does not enforce is listed with the rule that stands in its way."""
    problems: List[str] = []
    classed = {net: group["name"] for group in rules.get("netclasses", []) for net in group["nets"]}
    asked = {}
    for rule in rules.get("custom_rules", []):
        net = rule["condition"].split("'")[1] if "'" in rule["condition"] else None
        asked.setdefault(net, []).append(rule)
    one_per_class: Dict[str, str] = {}                # a net of every net class of the project, to test pairs with
    for net in rules["nets"]:
        one_per_class.setdefault(before.net_class(net), net)
    for net, entry in rules["nets"].items():
        layers = list(entry["width_mm"])
        old_any, new_any = before.for_net(net), after.for_net(net)
        if new_any.clearance < old_any.clearance - EPS:
            problems.append(f"LOOSENED: clearance of {net} {old_any.clearance:g} -> {new_any.clearance:g} mm")
        wants_clearance = any(kind == "clearance" for rule in asked.get(net, []) for kind, _limits in rule["constraints"])
        if wants_clearance:
            for other in one_per_class.values():
                if other != net and after.clearance(net, other) < before.clearance(net, other) - EPS:
                    problems.append(f"LOOSENED: clearance between {net} and {other} {before.clearance(net, other):g} -> "
                                    f"{after.clearance(net, other):g} mm")
        if wants_clearance and new_any.clearance < entry["clearance_mm"] - EPS:
            problems.append(f"not in force: clearance {entry['clearance_mm']:g} mm of {net} - the copy enforces {new_any.clearance:g} mm "
                            f"({new_any.basis.get('clearance', '')})")
        wants_width = any(kind == "track_width" for rule in asked.get(net, []) for kind, _limits in rule["constraints"])
        for layer in layers:
            old, new = before.for_net(net, layer), after.for_net(net, layer)
            if new.track_width_min < old.track_width_min - EPS:
                problems.append(f"LOOSENED: least width of {net} on {layer} {old.track_width_min:g} -> {new.track_width_min:g} mm")
            if new.track_width < old.track_width - EPS:
                problems.append(f"LOOSENED: preferred width of {net} on {layer} {old.track_width:g} -> {new.track_width:g} mm")
            asked_width = entry.get("stub_width_mm", entry["width_min_mm"])[layer]
            if wants_width and asked_width > old.track_width_min + EPS and new.track_width_min < asked_width - EPS:
                problems.append(f"not in force: least width {asked_width:g} mm of {net} on {layer} - the copy enforces "
                                f"{new.track_width_min:g} mm ({new.basis.get('track_width_min', '')})")
        expected = classed.get(net)
        new_classes = [name for name in after.net_classes(net) if name != "Default"]
        old_classes = [name for name in before.net_classes(net) if name != "Default"]
        if expected and new_classes != [expected]:
            problems.append(f"net class of {net}: {new_classes or ['Default']} instead of {expected}")
        if not expected and new_classes != old_classes:
            problems.append(f"net class of {net} changed: {old_classes or ['Default']} -> {new_classes or ['Default']} "
                            "(a pattern of a pcbx class also selects this net)")
    return problems


# --------------------------------------------------------------------------------------------- module and call
class _CallableModule(types.ModuleType):
    """`pcbx.rules.emit` is this module and, as swarm/INTERFACES.md 3 writes it, a call:
    pcbx.rules.emit(project_copy, rules). (A function `emit` in the package would be replaced by this module the
    moment it is imported - Python binds a submodule to its package under its name.)"""

    def __call__(self, project_copy, rules: dict, **options) -> dict:
        return emit(project_copy, rules, **options)


sys.modules[__name__].__class__ = _CallableModule
