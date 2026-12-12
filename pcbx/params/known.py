"""
pcbx.params.known - pcbx's knowledge base as records (task C-601: "... and the rest").

Beside what the rules engine calculates for a board (pcbx.params.values), pcbx decides by the numbers of its
knowledge base: the costs its router weighs, its grids, the distances and weights of its placer, the constants of
its models, the limits and the steps of its recovery, the limits of its hard rules. Every one of them is a declared
parameter here, read through the registry like every other value:

    params.resolve("pref.routing.cost_per_net.via", context)
        -> 2.0, standard: "pcbx's knowledge base (routing.cost_per_net.via): the owner's route-optimisation cost
           (...); source: sources/FC/H743_FC/LAYOUT_NOTES.md:287"
    params.resolve("hard.hr_si_03.max_parallel_mm", context)       -> 3.0 mm, standard: "hard rule HR-SI-03 (...)"
    params.resolve("recovery.recipes.end_boxed_in.move_passive.cost", context)                       -> 5

    key      pref.<path>       knowledge/preferences.yaml  (the path in the file, lower case)
             recovery.<path>   knowledge/recovery.yaml     (a step of a recipe by its `do`: recipes.<blocker>.<do>.cost)
             hard.<rule>.<param>   knowledge/hard_rules.yaml, the `params` of a rule (HR-SI-03 -> hr_si_03)
    what is a record: a number, a truth value, a choice written as ONE word (ipc2152.mode_default: revised), and a
             list or a table that holds nothing but numbers (a row, a pair, spacing.table_mm). Sentences, formulas,
             names, patterns, sources, notes and examples are no parameters; an empty value (null) is none either.
             A list of mappings that each carry a name (`do`, `name` or `id`: the steps of a recipe, the tiers of
             the objective) is followed entry by entry
    value    what pcbx.knowledge.load() holds NOW - the object the engine reads, with the values a change of the
             improvement loop in force has replaced (the record then names the change and the file's own value)
    unit     by the name's ending, or that of the mapping that holds the value (distances_mm, grid_mm, targets_ohm):
             _mm, _k, _a, _s, _ohm, _ratio, _fraction, _share, _count - also before _min / _max / _default; a rate
             (`_per_`) and a cost have none, and neither has what the registry has no unit for (_um, _mm2, _deg):
             the name says it
    origin   "assumed" where the value's comment says ASSUMED, where nothing near the value names a source, where
             every source named is itself marked ASSUMED, and where a change of the improvement loop replaced the
             file's value; else "standard": a recorded practice, or a rule, with its source
    reason   what the file says of the value - the comment of its own line, else the `what` of the mapping that
             holds it, else the comment of the mappings above it - and the first source named nearest to it; the
             record's trail carries all of them

The minima of a manufacturing profile are not listed twice: they are `fab.*` (pcbx.params.values).

These values hold for every board. They are not a value of one board, so an entry for one of them under
`parameters:` of a board's user file is refused with that sentence (`owner_in`); the owner changes them in the
knowledge base itself, and a hard rule is never weakened. Nothing here is asked by v1's engine: it reads the same
numbers from the same object. `NOT_DECLARED` lists what could not be made a key (`pcbx params --check` says it).
"""
from __future__ import annotations

import re
from typing import Dict, List, Optional, Tuple

from . import KEY_FORM, ParamError, Value, declare

# prefix of the keys, the file in knowledge/, its section in the overrides of knowledge/improvements.yaml, the
# attribute of pcbx.knowledge.Knowledge that holds the tree as the engine reads it, the group the dialog shows
TREES = (("pref.", "preferences.yaml", "preferences", "pref", "Knowledge base"),
         ("recovery.", "recovery.yaml", "recovery", "recovery", "Recovery"))
HARD, HARD_FILE, HARD_GROUP = "hard.", "hard_rules.yaml", "Hard rules"
PREFIXES = tuple(entry[0] for entry in TREES) + (HARD,)
OWNER_IN = "a line of pcbx's knowledge base, knowledge/{file} (it holds for every board)"
HARD_OWNER_IN = "a hard rule of pcbx, knowledge/hard_rules.yaml (it holds for every board and is never weakened)"
NAME = re.compile(r"^[A-Za-z][A-Za-z0-9_]*$")
CHOICE = re.compile(r"^[A-Za-z][A-Za-z0-9_]*$")                       # a text of one word: a choice, no sentence
LABELS = ("do", "name", "id")                                         # what names an entry of a list of mappings
NO_PARAMETER = ("schema", "source", "sources", "note", "what", "why", "check_value", "title") + LABELS   # texts ABOUT values
UNIT_WORDS = {"mm": "mm", "k": "K", "a": "A", "s": "s", "ohm": "ohm", "ratio": "ratio", "fraction": "ratio",
              "share": "ratio", "count": "count"}
AFTER_A_UNIT = ("min", "max", "default", "typ")
KEY_LINE = re.compile(r"""^(?P<indent>[ ]*)(?P<key>"[^"]*"|'[^']*'|[^\s:#'"-][^:#]*?)[ ]*:(?:[ ]|$)""")
HEADING = re.compile(r"^[-=*#]{3,}")                                   # "# ------ placement": a heading, no comment
RULE_LINE = re.compile(r"^\s*-\s+id:\s*[\"']?(?P<id>[A-Za-z0-9_-]+)")
PARAMS_LINE = re.compile(r"^(?P<indent>\s*)params:(?P<rest>.*)$")
NOT_DECLARED: List[str] = []
_declared_paths: Dict[str, Tuple[str, Tuple[str, ...]]] = {}          # key -> (file, path)
_file_trees: Dict[str, dict] = {}                                      # file -> its own content, nothing replaced


# ------------------------------------------------------------------------------------------------- what is a value
def _numbers(value) -> bool:
    """A number or a truth value, or a list / mapping that holds nothing else."""
    if isinstance(value, (bool, int, float)):
        return True
    if isinstance(value, (list, tuple)):
        return bool(value) and all(_numbers(entry) for entry in value)
    if isinstance(value, dict):
        return bool(value) and all(_numbers(entry) for entry in value.values())
    return False


def _is_value(value) -> bool:
    return _numbers(value) or (isinstance(value, str) and bool(CHOICE.match(value)))


def _is_name(name) -> bool:
    return isinstance(name, str) and bool(NAME.match(name))


def _is_text_about(name: str) -> bool:
    lower = name.lower()
    return lower in NO_PARAMETER or lower.startswith("example") or lower.endswith(("_source", "_sources", "_note"))


def _labels(entries) -> Optional[List[str]]:
    """The names of the entries of a list of mappings - each by its `do`, `name` or `id`, one word - or None where
    the list is no such list. Of two entries with one name the later is name_2."""
    if not isinstance(entries, (list, tuple)) or not entries:
        return None
    found, seen = [], {}
    for entry in entries:
        if not isinstance(entry, dict):
            return None
        label = next((entry[key] for key in LABELS if _is_name(entry.get(key))), None)
        if label is None:
            return None
        seen[label] = seen.get(label, 0) + 1
        found.append(label if seen[label] == 1 else f"{label}_{seen[label]}")
    return found


def _children(node) -> List[Tuple[str, object, str]]:
    """[(name, value, what the file's dotted path calls it)] of a mapping (its keys that are names) or of a list of
    named mappings (an entry by its name; the file's path has its index)."""
    if isinstance(node, dict):
        return [(name, value, name) for name, value in node.items() if _is_name(name)]
    labels = _labels(node)
    if labels is None:
        return []
    return [(label, entry, str(index)) for index, (label, entry) in enumerate(zip(labels, node))]


def leaves(tree, path: Tuple[str, ...] = ()) -> List[Tuple[Tuple[str, ...], object]]:
    """[(path, value)] of every parameter in a tree of the knowledge base, in the file's order (see the module
    text). A mapping whose keys are names is a branch; one without a single name among its keys (spacing.table_mm:
    its keys are voltages) is ONE value, a table. In a mapping that mixes both, the names are followed where it
    holds texts too (YAML reads the keys `on:` and `off:` as truth values - manufacturing.teardrops), and it is one
    value where it holds numbers alone: nothing is lost."""
    found = []
    for name, value, _in_file in _children(tree):
        if _is_text_about(name):
            continue
        here = path + (name,)
        if isinstance(value, dict):
            named = [key for key in value if _is_name(key)]
            if named and (len(named) == len(value) or not _numbers(value)):
                found += leaves(value, here)
            elif _numbers(value):
                found.append((here, value))
        elif _labels(value) is not None:
            found += leaves(value, here)
        elif _is_value(value):
            found.append((here, value))
    return found


def _along(tree, path: Tuple[str, ...]) -> Optional[List[Tuple[object, str]]]:
    """[(the mapping or list that holds the next name, what the file's path calls that name)] along `path`, and
    last (the value, ""); None where the tree has no such path."""
    found, node = [], tree
    for name in path:
        for child, value, in_file in _children(node):
            if child == name:
                found.append((node, in_file))
                node = value
                break
        else:
            return None
    return found + [(node, "")]


def _at(tree, path: Tuple[str, ...]):
    """(found?, the value at `path`)."""
    along = _along(tree, path)
    return (False, None) if along is None else (True, along[-1][0])


def dotted_of(tree, path: Tuple[str, ...]) -> str:
    """The path as the FILE has it, dotted, an entry of a list by its index: what an override of
    knowledge/improvements.yaml names ("recipes.end_boxed_in.5.cost")."""
    along = _along(tree, path)
    return ".".join(path) if along is None else ".".join(in_file for _node, in_file in along[:-1])


# ------------------------------------------------------------------------------------------------- what the file says
def _comment(line: str) -> str:
    """What stands behind the # of a line of YAML (a # inside quotes is no comment)."""
    quote = ""
    for index, char in enumerate(line):
        if quote:
            if char == quote:
                quote = ""
        elif char in "\"'":
            quote = char
        elif char == "#" and (index == 0 or line[index - 1] in " \t"):
            return line[index + 1:].strip()
    return ""


def _opened(line: str) -> int:
    """How many { and [ a line opens more than it closes (quotes and its comment left out)."""
    depth, quote = 0, ""
    for index, char in enumerate(line):
        if quote:
            if char == quote:
                quote = ""
        elif char in "\"'":
            quote = char
        elif char == "#" and (index == 0 or line[index - 1] in " \t"):
            break
        elif char in "{[":
            depth += 1
        elif char in "}]":
            depth -= 1
    return depth


def comments(text: str) -> Dict[Tuple[str, ...], str]:
    """{path: what the file says of it} for a YAML text in block style: the comment behind a key's line - a value
    written in braces over several lines keeps the comments of all its lines -, else the comment lines that stand
    directly above the key (a heading of dashes ends them). What stands inside braces, and what stands in an entry
    of a list, has no path of its own."""
    found: Dict[Tuple[str, ...], str] = {}
    stack: List[Tuple[int, str]] = []
    last: Optional[Tuple[str, ...]] = None
    above: List[str] = []                               # the comment lines directly above the next key
    inside = 0                                          # > 0: the line continues a value in braces
    for line in text.replace("\r\n", "\n").split("\n"):
        stripped = line.strip()
        if not stripped:
            above = []
            continue
        if stripped.startswith("#"):
            said = stripped.lstrip("#").strip()
            if HEADING.match(said) or not said:
                above = []
            elif inside == 0:
                above.append(said)
            continue
        said = _comment(line)
        match = KEY_LINE.match(line) if inside == 0 and not stripped.startswith("- ") else None
        if match:
            indent = len(match.group("indent"))
            while stack and stack[-1][0] >= indent:
                stack.pop()
            stack.append((indent, match.group("key").strip().strip("\"'")))
            last = tuple(name for _indent, name in stack)
            if said or above:
                found[last] = said or " ".join(above)
        elif said and last is not None:
            found[last] = (found.get(last, "") + " " + said).strip()
        above = []
        inside = max(0, inside + _opened(line))
    return found


def rule_comments(text: str) -> Dict[Tuple[str, str], str]:
    """{(rule id, param): its comment} of knowledge/hard_rules.yaml. The comment behind `params: {...}` holds for
    every param of that line: it stands under (rule id, ""); written one param a line, each has its own."""
    found: Dict[Tuple[str, str], str] = {}
    rule, inside = None, None                           # inside: the indent of a `params:` whose lines follow
    for line in text.replace("\r\n", "\n").split("\n"):
        started = RULE_LINE.match(line)
        if started:
            rule, inside = started.group("id"), None
            continue
        if rule is None or not line.strip() or line.lstrip().startswith("#"):
            continue
        params = PARAMS_LINE.match(line)
        if params:
            said = _comment(line)
            if said:
                found[(rule, "")] = said
            inside = len(params.group("indent")) if _opened(line) == 0 and not params.group("rest").split("#")[0].strip() else None
            continue
        if inside is not None:
            match = KEY_LINE.match(line)
            if match and len(match.group("indent")) > inside:
                said = _comment(line)
                if said:
                    found[(rule, match.group("key").strip().strip("\"'"))] = said
            else:
                inside = None
    return found


def said_of(said: Dict[Tuple[str, ...], str], path: Tuple[str, ...]) -> str:
    """The comment nearest to a value: its own line's, else that of the mapping that holds it, and so on up."""
    for depth in range(len(path), 0, -1):
        text = said.get(path[:depth])
        if text:
            return text
    return ""


def what_of(tree, path: Tuple[str, ...]) -> str:
    """The `what` of the mapping that holds a value (a step of a recipe says so what it does); "" without one."""
    along = _along(tree, path)
    holder = along[-2][0] if along is not None and len(along) > 1 else None
    text = holder.get("what") if isinstance(holder, dict) else None
    return text.strip() if isinstance(text, str) else ""


def _listed(value) -> List[str]:
    if isinstance(value, (list, tuple)):
        return [str(entry) for entry in value]
    return [str(value)] if value not in (None, "") else []


def sources_of(tree, path: Tuple[str, ...]) -> List[str]:
    """The sources the file names nearest to a value: of a sibling `<beginning of its name>_source`, else of a
    sibling `source`, then the same for the mappings above it. [] where there is none."""
    along = _along(tree, path)
    if along is None:
        return []
    for depth in range(len(path) - 1, -1, -1):
        node, name = along[depth][0], path[depth]
        if not isinstance(node, dict):
            continue                                     # (a list of named entries names no source of its own)
        named = []
        for key in node:
            stem = re.sub(r"_sources?$", "", key) if isinstance(key, str) else ""
            if stem and stem != key and name.startswith(stem):
                named.append((len(stem), key))
        chosen = max(named)[1] if named else ("source" if "source" in node else "sources" if "sources" in node else None)
        if chosen is not None:
            return _listed(node[chosen])
    return []


def _unit_in(name: str) -> Optional[str]:
    """The unit a name ends with; "" where it names a rate (`_per_`); None where it names no unit."""
    words = name.lower().split("_")
    if "per" in words:
        return ""
    last = words[-2] if len(words) > 1 and words[-1] in AFTER_A_UNIT else words[-1]
    return UNIT_WORDS.get(last)


def unit_of(path: Tuple[str, ...], value) -> str:
    """The unit of a value by its name, else by the name of the mapping that holds it (see the module text)."""
    if isinstance(value, (bool, str)):
        return ""
    if any("cost" in name.lower().split("_") for name in path):          # a cost per mm is no length
        return ""
    for name in reversed(path[-2:]):
        unit = _unit_in(name)
        if unit is not None:
            return unit
    return ""


# ------------------------------------------------------------------------------------------------- the records
def replaced_by(section: str, dotted: str) -> List[str]:
    """The changes of the improvement loop in force (pcbx.improve: kept, then tried) that replace this value, a
    part of it, or the mapping that holds it - in the order they are applied. `dotted`: the file's path."""
    from .. import improve
    state = improve.active()
    overrides = improve._loaded().get("overrides") or {}
    found = []
    for change in list(state["kept"]) + [name for name in state["trying"] if name not in state["kept"]]:
        named = [str(path) for path in ((overrides.get(change) or {}).get(section) or {})]
        if any(path == dotted or path.startswith(dotted + ".") or dotted.startswith(path + ".") for path in named):
            found.append(change)
    return found


def _judged(begins: str, said: str, sources: List[str]) -> Tuple[str, str]:
    """(origin, reason) of a value of the knowledge base, by the files' own rule: a value has a source or is ASSUMED."""
    doubted = [source for source in sources if "ASSUMED" in source]
    assumed = "ASSUMED" in said or not sources or len(doubted) == len(sources)
    reason = begins + (f": {said}" if said else "")
    if sources:
        reason += f"; source: {sources[0]}" + (f" (and {len(sources) - 1} more)" if len(sources) > 1 else "")
        if doubted and not assumed:
            reason += "; one of its sources is marked ASSUMED there"
    else:
        reason += "; no source is named: ASSUMED"
    return ("assumed" if assumed else "standard"), reason


def _reads(file: str, section: str, attribute: str, path: Tuple[str, ...], said: str):
    dotted = ".".join(path)

    def calculation(context) -> Value:
        from .. import knowledge
        tree = getattr(knowledge.load(), attribute)
        there, value = _at(tree, path)
        if not there or not _is_value(value):
            raise ParamError(f"knowledge/{file} has no value `{dotted}` any more")
        unit = unit_of(path, value)
        sources = sources_of(tree, path)
        named = "; ".join(sources) or f"knowledge/{file} (no source is named: ASSUMED)"
        begins = f"pcbx's knowledge base ({dotted})"
        changes = replaced_by(section, dotted_of(tree, path))
        if changes:
            in_file, own = _at(_file_trees.get(file) or {}, path)
            reason = (f"{begins}: replaced by {', '.join(changes)} - a change of the improvement loop that is in force "
                      f"(knowledge/improvements.yaml overrides)" + (f"; the file has {own!r}" if in_file else ""))
            trail = [{"what": f"knowledge/improvements.yaml overrides, {', '.join(changes)}", "value": value, "unit": unit,
                      "source": "the change's verdict on the benchmark (IMPROVEMENTS.md)"}]
            if in_file:
                trail.append({"what": f"knowledge/{file} {dotted} (replaced)", "value": own, "unit": unit, "source": named})
            return Value(value, "assumed", reason, trail=trail, rule="the change in force stands for the file's value")
        origin, reason = _judged(begins, said, sources)
        return Value(value, origin, reason,
                     trail=[{"what": f"knowledge/{file} {dotted}", "value": value, "unit": unit, "source": named}])
    return calculation


def _reads_rule(rule_id: str, name: str, said: str):
    def calculation(context) -> Value:
        from .. import knowledge
        rule = knowledge.load().hard.get(rule_id)
        params = rule.get("params") if isinstance(rule, dict) else None
        if not isinstance(params, dict) or name not in params or not _is_value(params[name]):
            raise ParamError(f"knowledge/{HARD_FILE} has no value `{rule_id} params.{name}` any more")
        value, unit = params[name], unit_of((name,), params[name])
        sources = _listed(rule.get("source"))
        title = str(rule.get("title") or "").strip()
        origin, reason = _judged(f"hard rule {rule_id}" + (f" ({title})" if title else ""), said, sources)
        return Value(value, origin, reason, rule="a hard rule: pcbx writes no board that breaks it, and nothing weakens it",
                     trail=[{"what": f"knowledge/{HARD_FILE} {rule_id} params.{name}", "value": value, "unit": unit,
                             "source": "; ".join(sources) or f"knowledge/{HARD_FILE} (no source is named: ASSUMED)"}])
    return calculation


def _declare(key: str, where: str, **declaration) -> bool:
    """Declare one value of the knowledge base - or note why no key can be made of it."""
    if key in _declared_paths:
        return False                                     # (two paths that differ in case only: the first stands)
    if not KEY_FORM.match(key):
        NOT_DECLARED.append(f"{where}: no key of the registry can be made of this name ({key})")
        return False
    declare(key, **declaration)
    return True


def declare_all() -> List[str]:
    """Declare every parameter of the knowledge base (once, at import). -> the keys, in the files' order."""
    import yaml

    from .. import knowledge
    kb = knowledge.load()
    keys = []
    for prefix, file, section, attribute, group in TREES:
        tree = getattr(kb, attribute)
        try:
            text = (knowledge.FOLDER / file).read_text(encoding="utf-8")
            said, _file_trees[file] = comments(text), yaml.safe_load(text) or {}
        except (OSError, yaml.YAMLError):
            said, _file_trees[file] = {}, {}
        for path, value in leaves(tree):
            if file == "preferences.yaml" and path[0] == "manufacturing" and "design_min" in path:
                continue                                 # the minima of a profile are `fab.*`
            key = prefix + ".".join(name.lower() for name in path)
            comment = said.get(path) or what_of(tree, path) or said_of(said, path[:-1])
            if _declare(key, f"knowledge/{file} {'.'.join(path)}", unit=unit_of(path, value), group=f"{group}: {path[0]}",
                        what=(".".join(path[1:]) or path[0]) + (f" - {comment}" if comment else ""),
                        calc=_reads(file, section, attribute, path, comment), owner_in=OWNER_IN.format(file=file)):
                _declared_paths[key] = (file, path)
                keys.append(key)
    try:
        said = rule_comments((knowledge.FOLDER / HARD_FILE).read_text(encoding="utf-8"))
    except OSError:
        said = {}
    for rule_id, rule in kb.hard.items():
        params = rule.get("params") if isinstance(rule, dict) else None
        for name, value in (params.items() if isinstance(params, dict) else ()):
            if not _is_name(name) or _is_text_about(name) or not _is_value(value):
                continue
            key = HARD + re.sub(r"[^a-z0-9]+", "_", str(rule_id).lower()).strip("_") + "." + name.lower()
            comment = said.get((str(rule_id), name)) or said.get((str(rule_id), ""), "")
            title = str(rule.get("title") or "").strip()
            if _declare(key, f"knowledge/{HARD_FILE} {rule_id} params.{name}", unit=unit_of((name,), value), group=HARD_GROUP,
                        what=f"{rule_id} {name}" + (f" - {title}" if title else ""),
                        calc=_reads_rule(str(rule_id), name, comment), owner_in=HARD_OWNER_IN):
                _declared_paths[key] = (HARD_FILE, (str(rule_id), "params", name))
                keys.append(key)
    return keys


def path_of(key: str) -> Optional[Tuple[str, Tuple[str, ...]]]:
    """(the file in knowledge/, the path in it) a key stands for - None: no key of this module."""
    return _declared_paths.get(key)


KEYS = declare_all()
