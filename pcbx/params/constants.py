"""
pcbx.params.constants - the named numbers of pcbx's own code as records (task C-601: "... and the rest").

pcbx keeps its numbers in three places: what the rules engine calculates for a board (pcbx.params.values), its
knowledge base (pcbx.params.known), and NAMED CONSTANTS at the top of its modules,

    BOARD_WIDE = 0.80            # ACCEPTANCE section 6: ground copper over at least 80 % of the outline
    POUR_SIDE = 0.50             # ASSUMED: a two-layer side with a ground zone over half the board is the pour side

each with the comment that says where it comes from, or ASSUMED - the rule of the knowledge base, kept in the code
too. This module READS THE SOURCE of pcbx's modules (it imports none of them, and changes none) and declares every
such constant as a parameter of the registry:

    params.resolve("code.layerplan.board_wide", context)
        -> 0.8, standard: "pcbx's code (pcbx/layerplan.py BOARD_WIDE): ACCEPTANCE section 6: ground copper over ..."

    key      code.<module>.<name>           pcbx/route/backends/_adopt.py NEAR_MM -> code.route.backends.adopt.near_mm
             code.<module>.<name>.<entry>   an entry of a constant that is a mapping (DEFAULTS = {"max_groups": 6, ...})
    what is a record: a name in CAPITALS assigned ONCE at the top level of a module to a number, a truth value, a
             tuple or list of numbers, arithmetic of numbers (60 * 5), or a mapping with text keys - of which the
             entries that are such values are records. Texts, names, calls and whatever is built from other
             constants are none. No parameters, and left out: the number of a file format (SCHEMA, *_FORMAT), an
             exit code (EXIT_*, *_EXIT), a constant of mathematics or of a unit (SQRT2, MM2_PER_IN2, NM, UNITS),
             tables of ids, colours and paper sizes (*_IDS, *_COLOURS, SHEETS_*)
    value    the number as it stands in the file - what the engine's own code reads under that name
    unit     by the name's ending, as for the knowledge base (_MM, _S, _K, _A, _OHM, _SHARE ...); else none
    origin   "standard" where the comment names where the number comes from (a note, a rule, a standard, a
             decision, a task, a measurement) and does not say ASSUMED; else "assumed": the comment says so, names
             no source, or there is none (HR-TOOL-05: a number without a source is ASSUMED - here it is said)
    reason   the comment of the constant's line and of the comment lines that continue it (v1 writes them as a `#`
             with its text set under the comment above), else the comment lines directly above the constant; the
             record's trail names the file and the line

The modules read: every pcbx/**/*.py but the tests and the third-party code under pcbx/ext. These values hold for
every board and are the engine itself: an entry for one of them under `parameters:` of a board's user file is
refused with that sentence. `scan(text)` is the reader (lines only; its test compares it with Python's own parser
on every module of the tree). What it found is kept in pcbx's scratch folder (tmp/code_constants_scan.json) with each
module's size and time, so that a module is opened again only when one of the two has changed: `pcbx params` asks
the file system for the modules' stamps instead of reading 4 MB of source. `NOT_DECLARED` lists what could not be
made a key, and the names a module assigns twice (which of the two the engine reads, the file's lines do not say).
pcbx.params.values loads this module where its records are asked for (`code_constants()`); a run of the engine
never does.
"""
from __future__ import annotations

import ast
import json
import os
import re
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from . import KEY_FORM, Value, declare
from .known import _comment, unit_of

PREFIX = "code."
PREFIXES = (PREFIX,)
GROUP = "Code"
OWNER_IN = ("a constant of pcbx's code ({file}, line {line}): it holds for every board, and changing it is a change of "
            "the engine")
LEFT_OUT = ("tests", "ext", "__pycache__")                             # folders whose modules are not read
TRIPLE = ('"' * 3, "'" * 3)                                            # the two marks of a text over several lines
ASSIGN = re.compile(r"^(?P<name>[A-Z][A-Z0-9_]*)[ \t]*(?::[^=#]*?)?=(?!=)[ \t]*(?P<rest>.*)$")
ENTRY = re.compile(r"""["'](?P<key>[A-Za-z_][A-Za-z0-9_]*)["']\s*:""")           # "name": in a line of a mapping
SEGMENT = re.compile(r"^[a-z][a-z0-9_]*$")
NO_PARAMETER = re.compile(r"^(?:SCHEMA|.*_SCHEMA|SCHEMA_.*|EXIT_.*|.*_EXIT|.*_FORMAT|SQRT\d*|MM2_PER_IN2|NM|UNITS|.*_IDS|"
                          r".*_COLOU?RS|SHEETS_.*)$")
CACHE_NAME, CACHE_SCHEMA = "code_constants_scan.json", 1
CITES = re.compile(r"ACCEPTANCE|\bN-\d{3}|\bHR-[A-Z]+-\d+|\bCASE-\d+|\bD-\d{2,}|\b[ABCKL]-\d{3}|\bIPC\b|JLCPCB|LAYOUT_NOTES|"
                   r"ROUTING_LESSONS|FINDINGS|FAILURE_LOG|REV_B_LOG|TASK_BRIEF|\.md\b|sources/|docs/|knowledge/|preferences|"
                   r"recovery\.yaml|hard_rules|datasheet|[Mm]easured|the owner")
HEADING = re.compile(r"^[-=*#]{3,}")
CONTINUES = re.compile(r"^\s*#\s{2,}\S|^[ \t]+#")                     # a comment line that goes on with the line before:
NOT_DECLARED: List[str] = []                                           # `#` and its text set under the comment above it
_declared_at: Dict[str, Tuple[str, int, str]] = {}                     # key -> (file, line, name)


class _NoValue(Exception):
    """What stands right of the = is no number, list or mapping of numbers."""


def _literal(node):
    """The value of an expression made of numbers alone: a number, a truth value, -number, arithmetic of such, a
    tuple or list of such. _NoValue for anything else."""
    if isinstance(node, ast.Constant):
        if isinstance(node.value, (bool, int, float)):
            return node.value
        raise _NoValue
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
        value = _literal(node.operand)
        if isinstance(value, (bool, list)):
            raise _NoValue
        return -value if isinstance(node.op, ast.USub) else value
    if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Sub, ast.Mult, ast.Div, ast.FloorDiv, ast.Pow)):
        left, right = _literal(node.left), _literal(node.right)
        if isinstance(left, (bool, list)) or isinstance(right, (bool, list)):
            raise _NoValue
        if isinstance(node.op, ast.Pow) and abs(right) > 64:
            raise _NoValue
        try:
            return {ast.Add: lambda: left + right, ast.Sub: lambda: left - right, ast.Mult: lambda: left * right,
                    ast.Div: lambda: left / right, ast.FloorDiv: lambda: left // right, ast.Pow: lambda: left ** right}[type(node.op)]()
        except (ArithmeticError, ValueError) as error:
            raise _NoValue from error
    if isinstance(node, (ast.Tuple, ast.List)) and node.elts:
        found = [_literal(element) for element in node.elts]
        if any(isinstance(entry, list) for entry in found):
            raise _NoValue
        return found
    raise _NoValue


def _value_of(expression: str):
    """(the value, None) of what stands right of a constant's =, or (None, {entry: value}) for a mapping with text
    keys (its entries that are values); _NoValue where it is neither."""
    try:
        node = ast.parse(expression.strip(), mode="eval").body
    except (SyntaxError, ValueError) as error:
        raise _NoValue from error
    if isinstance(node, ast.Dict):
        entries = {}
        for key, value in zip(node.keys, node.values):
            if not (isinstance(key, ast.Constant) and isinstance(key.value, str)):
                raise _NoValue                               # (a mapping by numbers or names is no list of settings)
            try:
                entries[key.value] = _literal(value)
            except _NoValue:
                continue
        if not entries:
            raise _NoValue
        return None, entries
    return _literal(node), None


def _walk(line: str, depth: int = 0, triple: str = "") -> Tuple[int, str]:
    """A line of Python read sign by sign -> (how deep in ( [ { it ends, the mark of the text over several lines it
    ends in - "" in none), from the depth and the mark it began with. Its texts and its comment open and close nothing."""
    quote, index, size = "", 0, len(line)
    while index < size:
        if triple:
            found = line.find(triple, index)
            if found < 0:
                return depth, triple
            index, triple = found + 3, ""
            continue
        char = line[index]
        if quote:
            if char == "\\":
                index += 1                                   # (the sign behind a backslash ends no text)
            elif char == quote:
                quote = ""
        elif char in "\"'":
            if line.startswith(char * 3, index):
                triple, index = char * 3, index + 3
                continue
            quote = char
        elif char == "#":
            break
        elif char in "([{":
            depth += 1
        elif char in ")]}":
            depth -= 1
        index += 1
    return depth, triple


def scan(text: str) -> List[dict]:
    """Every constant of a module's source (see the module text), in the file's order:
    [{"name", "line", "value" | None, "entries": {entry: {"value", "comment", "line"}} | None, "comment", "twice"}].
    `twice`: the name is assigned again at the top level of the module."""
    lines = text.replace("\r\n", "\n").split("\n")
    found: List[dict] = []
    by_name: Dict[str, dict] = {}
    triple = ""                                         # the mark of a text over several lines the line stands in
    index = 0
    while index < len(lines):
        line = lines[index]
        match = ASSIGN.match(line) if not triple and line[:1].isupper() else None
        first, last = index, index
        if match:                                       # the statement to its end: brackets closed, texts ended
            depth, triple = _walk(line)
            while (depth > 0 or triple) and last + 1 < len(lines):
                last += 1
                depth, triple = _walk(lines[last], depth, triple)
        elif triple or TRIPLE[0] in line or TRIPLE[1] in line:
            triple = _walk(line, 0, triple)[1]
        index = last + 1
        if not match:
            continue
        name = match.group("name")
        if name in by_name:
            by_name[name]["twice"] = True
            continue
        try:
            value, entries = _value_of("\n".join([match.group("rest")] + lines[first + 1:last + 1]))
        except _NoValue:
            by_name[name] = {"name": name, "twice": False}       # (met: a second assignment of it is seen as such)
            continue
        said = [_comment(lines[number]) for number in range(first, last + 1)] if entries is None else [_comment(line)]
        follow = last + 1
        while follow < len(lines) and CONTINUES.match(lines[follow]):
            said.append(lines[follow].lstrip().lstrip("#").strip())      # the comment lines that continue it
            follow += 1
        comment = " ".join(part for part in said if part)
        if not comment:
            above, number = [], first - 1
            while number >= 0 and lines[number].startswith("#") and not CONTINUES.match(lines[number]):
                part = lines[number].lstrip("#").strip()
                if HEADING.match(part) or not part:
                    break
                above.insert(0, part)
                number -= 1
            comment = " ".join(above)
        record = {"name": name, "line": first + 1, "value": value, "entries": None, "comment": comment, "twice": False}
        if entries is not None:
            record["entries"] = {}
            for number in range(first, last + 1):                # each entry with its own line and that line's comment
                for entry in ENTRY.finditer(lines[number]):
                    key = entry.group("key")
                    if key in entries and key not in record["entries"]:
                        record["entries"][key] = {"value": entries[key], "line": number + 1,
                                                  "comment": _comment(lines[number]) or comment}
            for key, entry_value in entries.items():             # (an entry whose line was not found: the mapping's)
                record["entries"].setdefault(key, {"value": entry_value, "line": first + 1, "comment": comment})
        by_name[name] = record
        found.append(record)
    return found


def modules(root: Optional[Path] = None) -> List[Tuple[str, Path]]:
    """[(the path as it is said, "pcbx/route/run.py"; the file)] of the modules that are read, sorted."""
    if root is None:
        root = Path(__file__).resolve().parents[1]
    return [(f"{root.name}/{path.relative_to(root).as_posix()}", path) for path in sorted(root.rglob("*.py"))
            if not (set(path.relative_to(root).parts) & set(LEFT_OUT))]


def cache_file() -> Optional[Path]:
    """Where the scans are kept: pcbx's scratch folder, tmp/ of this tree (None where that cannot be named)."""
    try:
        from .. import kicad
        return Path(kicad.TMP) / CACHE_NAME
    except Exception:
        return None


def _stamp(path: Path) -> Optional[List[int]]:
    try:
        status = path.stat()
    except OSError:
        return None
    return [status.st_size, status.st_mtime_ns]


def scanned(root: Optional[Path] = None, cache: Optional[Path] = None) -> Tuple[Dict[str, List[dict]], List[str]]:
    """({file: scan(its text)} for every module that is read, [one line for each that could not be read]).
    `cache`: the file that keeps the scans with each module's size and time (and those of this reader: another
    reader reads everything again). It is written again when a module was read; a cache that cannot be read or
    written changes nothing but the time this takes."""
    reader, kept = _stamp(Path(__file__)), {}
    if cache is not None:
        try:
            held = json.loads(Path(cache).read_text(encoding="utf-8"))
            if held.get("schema") == CACHE_SCHEMA and held.get("reader") == reader and isinstance(held.get("modules"), dict):
                kept = held["modules"]
        except (OSError, ValueError, AttributeError):
            kept = {}
    found: Dict[str, List[dict]] = {}
    failed: List[str] = []
    fresh = False
    for file, path in modules(root):
        stamp, before = _stamp(path), kept.get(file)
        if stamp is not None and isinstance(before, dict) and before.get("stamp") == stamp and isinstance(before.get("constants"), list):
            found[file] = before["constants"]
            continue
        try:
            found[file] = scan(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError) as error:
            failed.append(f"{file}: cannot be read ({type(error).__name__})")
            continue
        kept[file], fresh = {"stamp": stamp, "constants": found[file]}, True
    if cache is not None and (fresh or set(kept) - set(found)):
        scratch = Path(f"{cache}.{os.getpid()}.tmp")
        try:
            Path(cache).parent.mkdir(parents=True, exist_ok=True)
            scratch.write_text(json.dumps({"schema": CACHE_SCHEMA, "reader": reader,
                                           "modules": {file: kept[file] for file in found}}, ensure_ascii=False), encoding="utf-8")
            os.replace(scratch, cache)
        except OSError:
            try:
                scratch.unlink()
            except OSError:
                pass
    return found, failed


def key_of(file: str, name: str, entry: str = "") -> str:
    """code.<module>.<name>[.<entry>] for a constant of `file` ("pcbx/route/backends/_adopt.py")."""
    parts = [part for part in file[:-3].split("/")[1:] if part != "__init__"]
    words = [part.lstrip("_").lower() for part in parts] + [name.lower()] + ([entry.lower()] if entry else [])
    return PREFIX + ".".join(words)


def cites(comment: str) -> bool:
    """Does a comment name where its number comes from (a note, a rule, a standard, a decision, a task, a measurement)?"""
    return bool(CITES.search(comment))


def judged(file: str, name: str, comment: str) -> Tuple[str, str]:
    """(origin, reason) of a constant by its comment (see the module text)."""
    begins = f"pcbx's code ({file} {name})" + (f": {comment}" if comment else "")
    if not comment:
        return "assumed", begins + "; the code says nothing of it: ASSUMED"
    if "ASSUMED" in comment:
        return "assumed", begins
    if not cites(comment):
        return "assumed", begins + "; no source is named there: ASSUMED"
    return "standard", begins


def _reads(file: str, line: int, name: str, value, unit: str, comment: str):
    def calculation(context) -> Value:
        origin, reason = judged(file, name, comment)
        return Value(value, origin, reason, trail=[{"what": f"{file}:{line} {name}", "value": value, "unit": unit,
                                                    "source": f"{file}:{line}"}])
    return calculation


def _declare(file: str, line: int, name: str, entry: str, value, comment: str) -> Optional[str]:
    key, said = key_of(file, name, entry), f"{name}[{entry!r}]" if entry else name
    if key in _declared_at:
        NOT_DECLARED.append(f"{file}:{line} {said}: the key {key} stands for {_declared_at[key][0]} already")
        return None
    if not KEY_FORM.match(key) or not all(SEGMENT.match(word) for word in key.split(".")):
        NOT_DECLARED.append(f"{file}:{line} {said}: no key of the registry can be made of this name ({key})")
        return None
    path = (name.lower(), entry.lower()) if entry else (name.lower(),)
    unit = unit_of(path, value)
    module = ".".join(key.split(".")[1:-1 - (1 if entry else 0)]) or "pcbx"
    declare(key, unit=unit, group=f"{GROUP}: {module}", what=f"{said} of {file}" + (f" - {comment}" if comment else ""),
            calc=_reads(file, line, said, value, unit, comment), owner_in=OWNER_IN.format(file=file, line=line))
    _declared_at[key] = (file, line, said)
    return key


def declare_all(root: Optional[Path] = None, cache: Optional[Path] = None) -> List[str]:
    """Declare every named number of pcbx's code (once, at import). -> the keys, in the order of files and lines."""
    keys = []
    found, failed = scanned(root, cache)
    NOT_DECLARED.extend(failed)
    for file, records in found.items():
        for record in records:
            if NO_PARAMETER.match(record["name"]):
                continue
            if record["twice"]:
                NOT_DECLARED.append(f"{file}:{record['line']} {record['name']}: assigned twice at the top of the module - which "
                                    f"of the two the engine reads, the file's lines do not say")
                continue
            if record["entries"] is None:
                keys.append(_declare(file, record["line"], record["name"], "", record["value"], record["comment"]))
            else:
                for entry, held in record["entries"].items():
                    keys.append(_declare(file, held["line"], record["name"], entry, held["value"], held["comment"]))
    return [key for key in keys if key]


def place_of(key: str) -> Optional[Tuple[str, int, str]]:
    """(file, line, name) a key stands for - None: no key of this module."""
    return _declared_at.get(key)


KEYS = declare_all(cache=cache_file())
