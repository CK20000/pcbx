"""
pcbx.params.owner - the owner's values in the user file: one is set, one is taken back (F6-2: what the dialog's edit
and its `reset to calculated` do; tasks C-602, C-605).

    owner.entries(path)                              {"route.track_width@net=+5V": 0.8, ...}: what stands under
                                                     `parameters:` of the file (keys in their one form)
    owner.set_value(path, "route.track_width@net=+5V", 0.8)      -> what stood there before (None: nothing)
    owner.reset_value(path, "route.track_width@net=+5V")         -> what stood there (None: there was no such entry)
    owner.file_of(project)                           <project folder>/<stem>.pcbx.yaml - the file the dialog writes

    THE TWO SECTIONS OF v1 (C-605) - a net's current and the manufacturing minima of the board, where v1 reads them:
    owner.currents(path)                             {"+5V": 2.5, "/VBAT": {"amps": 3.0, "source": "..."}} - `currents:`
    owner.set_current(path, "+5V", 2.5)              -> what stood there before; reset_current(path, "+5V") takes it out
    owner.minima(path)                               {"track_mm": 0.15, "profile": "jlcpcb"} - `manufacturing:`
    owner.set_minimum(path, "track_mm", 0.15)        -> what stood there before; reset_minimum(path, "track_mm")

THE FILE IS THE OWNER'S. It holds his comments and sources and v1's sections (`currents:`, `voltages:`,
`layer_plan:`, `manufacturing:`). Nothing of that is written again: ONLY ONE LINE of ONE block is touched - a value
of `parameters:` (`  "route.track_width@net=+5V": 0.8`), a net's current (`  "+5V": 2.5`), a minimum
(`  track_mm: 0.15`) - and every other byte of the file stays what it was, line ends included (a YAML library would
write the whole file anew and drop every comment). A file without the block gets it at its end; a file that is not
there is made with the block alone. A line keeps its own comment when its value changes.

AN ENTRY IS ONE LINE at the block's own indentation. A current the owner wrote with its source on that line
(`/VBAT: {amps: 3.0, source: "notes:156"}`) is replaced by the new number - the source was the old value's; one
written over several lines is not touched (OwnerFileError: change it by hand). When the LAST line of `currents:` or
`manufacturing:` is taken out, the head becomes `currents: {}`: v1 lays this file over knowledge/boards/<stem>.yaml
section by section, and a section that reads as nothing would take the knowledge file's whole section away.

What is written is read back before it replaces the file: the new text must be YAML whose block is exactly what was
there with the one change - else nothing is written (OwnerFileError). Whether pcbx can TAKE the value - a key that
is declared, a net of the board, a value not below its floor - is the registry's to say (params.resolve with the
value laid over): a caller asks that first and writes only what was accepted.

Only <stem>.pcbx.yaml beside the project is written, never knowledge/boards/<stem>.yaml.
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import yaml

from . import ParamError, owner_key

SECTION = "parameters"
CURRENTS, MANUFACTURING = "currents", "manufacturing"
# what a block says of itself where pcbx has to begin it: the comment behind its head line
SAID = {SECTION: "values the owner set in place of pcbx's own (`pcbx params` shows both)",
        CURRENTS: "the current a net carries, in A: the owner's word, it stands before every estimate of pcbx",
        MANUFACTURING: "the manufacturing minima of this board: the owner's word in place of the profile's"}
HEAD = re.compile(r"^parameters[ \t]*:[ \t]*(?P<rest>[^#\r\n]*?)[ \t]*(?:#.*)?$")
ENTRY = re.compile(r"""^(?P<indent>[ \t]+)(?P<key>"(?:[^"\\]|\\.)*"|'(?:[^']|'')*'|[^\s#'"][^#]*?)(?P<colon>[ \t]*:)(?P<gap>[ \t]+)"""
                   r"""(?P<value>"(?:[^"\\]|\\.)*"|'(?:[^']|'')*'|[^#]*?)(?P<tail>[ \t]*(?:#.*)?)$""")
INDENT = "  "
PLAIN = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")       # a key that needs no quotes: track_mm, profile


class OwnerFileError(ParamError):
    """The user file cannot be changed safely: it is left as it is."""


def file_of(project) -> Path:
    """<project folder>/<stem>.pcbx.yaml: the one file an owner's value is written to."""
    return Path(project.dir) / f"{project.name}.pcbx.yaml"


def _head(section: str):
    return HEAD if section == SECTION else re.compile(r"^" + re.escape(section) + r"[ \t]*:[ \t]*(?P<rest>[^#\r\n]*?)[ \t]*(?:#.*)?$")


def _one_form(section: str, key) -> str:
    """A key of a block in its ONE form: an owner's key of `parameters:` (params.owner_key); the net's name or the
    minimum's name as it is."""
    return owner_key(key) if section == SECTION else str(key).strip()


def _split(text: str) -> Tuple[List[str], str]:
    """(the lines without their ends, the line end of the file)."""
    end = "\r\n" if "\r\n" in text else "\n"
    return text.replace("\r\n", "\n").split("\n"), end


def _block(lines: List[str], section: str = SECTION) -> Tuple[Optional[int], int]:
    """(the line of the block's head, the line behind the last line of the block) - (None, 0) where the file has none."""
    head = _head(section)
    for index, line in enumerate(lines):
        found = head.match(line)
        if not found:
            continue
        if found.group("rest") not in ("", "{}", "~", "null"):
            raise OwnerFileError(f"`{section}:` is written on one line ({line.strip()}): write it as a block, one "
                                 f"`key: value` a line, and pcbx can change a single value of it")
        end = index + 1
        while end < len(lines) and (not lines[end].strip() or lines[end][:1] in (" ", "\t") or lines[end].lstrip().startswith("#")):
            end += 1
        while end > index + 1 and (not lines[end - 1].strip() or lines[end - 1][:1] not in (" ", "\t")):
            end -= 1                                     # blank lines and comments at column 0 belong to what follows
        return index, end
    return None, 0


def _key_of(written: str, section: str = SECTION) -> str:
    """The key of an entry line in its one form, however the owner quoted and spaced it."""
    try:
        return _one_form(section, yaml.safe_load(written) if written[:1] in "\"'" else written.strip())
    except (yaml.YAMLError, ParamError):
        return written.strip()


def _read(path: Path) -> str:
    try:
        return path.read_bytes().decode("utf-8")
    except FileNotFoundError:
        return ""
    except (OSError, UnicodeDecodeError) as error:
        raise OwnerFileError(f"{path.name} cannot be read: {error}") from error


def _mapping(text: str, name: str, section: str) -> Dict[str, object]:
    """What YAML reads under the block `section:` of `text`, the keys in their one form."""
    try:
        data = yaml.safe_load(text) if text.strip() else {}
    except yaml.YAMLError as error:
        raise OwnerFileError(f"{name} is not valid YAML: {str(error).splitlines()[0]}") from error
    if data is None:
        data = {}
    if not isinstance(data, dict):
        raise OwnerFileError(f"{name}: the top level must be a mapping (currents:, voltages:, parameters: ...)")
    found = data.get(section)
    if found is None:
        return {}
    if not isinstance(found, dict):
        form = "`key: value`, `\"key@net=+5V\": value`" if section == SECTION else "`name: value`, one a line"
        raise OwnerFileError(f"{name}: `{section}:` must be a mapping ({form})")
    return {_one_form(section, key): value for key, value in found.items()}


def _parameters(text: str, name: str) -> Dict[str, object]:
    """What YAML reads under `parameters:` of `text`, the keys in their one form."""
    return _mapping(text, name, SECTION)


def entries(path) -> Dict[str, object]:
    """The owner's values of this file, {key in its one form: value}; {} where there is no file or no block."""
    path = Path(path)
    return _parameters(_read(path), path.name)


def currents(path) -> Dict[str, object]:
    """`currents:` of this file as it is written, {net: amps | {"amps", "source"}}; {} without the file or the block."""
    path = Path(path)
    return _mapping(_read(path), path.name, CURRENTS)


def minima(path) -> Dict[str, object]:
    """`manufacturing:` of this file, {name: value} (`profile`, `via_in_pad` and the minima in mm); {} without it."""
    path = Path(path)
    return _mapping(_read(path), path.name, MANUFACTURING)


def _written(value) -> str:
    """A value as it is written: a number, true / false or a quoted text - JSON's form, which YAML reads as it is."""
    if isinstance(value, bool) or isinstance(value, (int, float, str)):
        if isinstance(value, float) and value != value:
            raise OwnerFileError("a value must be a number that is one")
        return json.dumps(value, ensure_ascii=False)
    raise OwnerFileError(f"a value is a number, true / false or a text, not {type(value).__name__}")


def _own_indent(block: List[str]) -> Optional[str]:
    """The indentation of a block's own entries: the least one of its lines that are neither blank nor a comment
    (None: the block is empty). What stands deeper belongs to an entry written over several lines."""
    found = None
    for line in block:
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        indent = line[:len(line) - len(line.lstrip())]
        if found is None or len(indent) < len(found):
            found = indent
    return found


def _key_written(section: str, key: str) -> str:
    """A key as pcbx writes it on a new line: quoted (JSON's form) - but a plain name of `manufacturing:` as v1's
    files have it (track_mm)."""
    return key if section == MANUFACTURING and PLAIN.match(key) else json.dumps(key, ensure_ascii=False)


def _change(path: Path, key: str, value, remove: bool, section: str = SECTION):
    key = _one_form(section, key)
    text = _read(path)
    before = _mapping(text, path.name, section)
    was = before.get(key)
    if remove and key not in before:
        return None
    lines, end = _split(text)
    head, behind = _block(lines, section)
    by_hand = (f"{path.name}: the block `{section}:` could not be changed line by line (is an entry written over several "
               f"lines?) - the file is left as it is; change `{key}` in it by hand")
    if head is None:
        if lines and lines[-1] == "":
            lines.pop()                                  # (the file ended with a line end: keep one, not two)
        if lines and lines[-1].strip():
            lines.append("")
        lines += [f"{section}:        # {SAID[section]}", f"{INDENT}{_key_written(section, key)}: {_written(value)}", ""]
    else:
        if _head(section).match(lines[head]).group("rest"):      # `parameters: {}` - an empty mapping on the line: a block from now on
            lines[head] = re.sub(r":[ \t]*(\{\}|~|null)", ":", lines[head], count=1)
        at, indent = None, INDENT
        own = None if section == SECTION else _own_indent(lines[head + 1:behind])
        for index in range(head + 1, behind):
            found = ENTRY.match(lines[index])
            if not found:
                continue
            if own is not None and found.group("indent") != own:
                continue                                 # (a line of an entry written over several lines is no entry)
            indent = found.group("indent")
            if _key_of(found.group("key"), section) == key:
                at = (index, found)
        if own is not None:
            indent = own                                 # a new line stands at the block's own indentation
        if at is None and key in before:                 # YAML reads the entry, but its line was not found
            raise OwnerFileError(by_hand)
        if at is not None and remove:
            del lines[at[0]]
            if section != SECTION and len(before) == 1:  # the block's last line went: an EMPTY block of v1's is never left -
                lines[head] = re.sub(r"^(" + re.escape(section) + r"[ \t]*:)", r"\1 {}", lines[head], count=1)
                # v1 lays the file beside the project over knowledge/boards/<stem>.yaml section by section, and a section
                # that reads as nothing (`currents:` alone) would take the knowledge file's whole section away; `{}` adds nothing
        elif at is not None:
            index, found = at
            lines[index] = (f"{found.group('indent')}{found.group('key')}{found.group('colon')}{found.group('gap')}"
                            f"{_written(value)}{found.group('tail')}")
        else:
            lines.insert(behind, f"{indent}{_key_written(section, key)}: {_written(value)}")
    new_text = end.join(lines)
    wanted = dict(before)
    if remove:
        wanted.pop(key, None)
    else:
        wanted[key] = value
    if _mapping(new_text, path.name, section) != wanted:         # never a file that says something else than was asked
        raise OwnerFileError(by_hand)
    path.parent.mkdir(parents=True, exist_ok=True)
    scratch = path.with_name(path.name + ".tmp")
    try:
        scratch.write_bytes(new_text.encode("utf-8"))
        os.replace(scratch, path)
    except OSError as error:
        raise OwnerFileError(f"{path.name} cannot be written: {error}") from error
    return was


def set_value(path, key: str, value):
    """Write `key: value` into the block `parameters:` of the file (made where it is not there). -> the value that
    stood there before, None where there was none. OwnerFileError where the file cannot be changed safely."""
    _written(value)
    return _change(Path(path), key, value, remove=False)


def reset_value(path, key: str):
    """Take the entry `key` out of the block `parameters:`: pcbx's own value stands again. -> the value that stood
    there, None where the file had no such entry (then nothing is written)."""
    return _change(Path(path), key, None, remove=True)


def set_current(path, net: str, amps):
    """Write `"<net>": amps` into the block `currents:` of the file - the owner's current of the net, which v1 reads
    there and takes before every estimate. -> what stood there before (a number, or the mapping {amps, source} the
    owner wrote; None: nothing). `amps`: a number above 0 (OwnerFileError otherwise: v1 takes no other current)."""
    if isinstance(amps, bool) or not isinstance(amps, (int, float)) or amps != amps or not amps > 0:
        raise OwnerFileError(f"a current is a number above 0 A, not {amps!r}")
    if not str(net).strip():
        raise OwnerFileError("a current is the current of a net: its name is missing")
    return _change(Path(path), str(net), amps, remove=False, section=CURRENTS)


def reset_current(path, net: str):
    """Take the net's line out of `currents:`: what pcbx estimates - or what knowledge/boards/<stem>.yaml says -
    stands again. -> what stood there, None where the file had no such line (then nothing is written)."""
    return _change(Path(path), str(net), None, remove=True, section=CURRENTS)


def set_minimum(path, name: str, value):
    """Write `<name>: value` into the block `manufacturing:` of the file - a minimum of the board in the profile's
    own name (track_mm, clearance_mm, via_drill_mm ...; `via_in_pad`: true, false or "tabs"). -> what stood there."""
    _written(value)
    if not str(name).strip():
        raise OwnerFileError("a manufacturing minimum has a name (track_mm, clearance_mm ...)")
    return _change(Path(path), str(name), value, remove=False, section=MANUFACTURING)


def reset_minimum(path, name: str):
    """Take the line `<name>:` out of `manufacturing:`: the profile's own value stands again. -> what stood there,
    None where the file had no such line (then nothing is written)."""
    return _change(Path(path), str(name), None, remove=True, section=MANUFACTURING)
