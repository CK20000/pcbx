"""
pcbx.params - the parameter registry of pcbx v2: every value the engine needs is DECLARED once and READ through
`resolve`, and what is read is a record that carries its reason (F6-1; swarm/INTERFACES.md C.3; the method:
knowledge/research/parameters_and_interface.md, D-021). This is the CORE (task C-009): the two calls, the record,
the owner's value. The calculation of v1's own values behind it is task C-601.

    from pcbx import params

    # ONCE per key, at import, in the module that owns the value (by convention pcbx/<package>/values.py):
    params.declare("region.grid", unit="mm", group="Power regions", what="raster a region is grown on",
                   value=0.25, origin="assumed", reason="a quarter of the smallest via pitch that occurs",
                   source="knowledge/preferences.yaml routing.grid")                       # a constant with its reason
    params.declare("region.width", unit="mm", scope=("amps", "layer"), group="Power regions",
                   what="least width of a piece of a region that carries `amps`", calc=_region_width)

    def _region_width(context, amps, layer):                                            # the owner of the value calculates
        width = ipc2152.width(amps, ...)
        return params.Value(width, "calculated", f"IPC-2152: {amps} A, 20 K rise, 35 um copper",
                            trail=[{"what": "IPC-2152 width", "value": width, "unit": "mm", "formula": "...",
                                    "inputs": {"amps": {"value": amps, "unit": "A", "origin": "project"}}, "source": "..."}],
                            rule="the largest of the candidates", floor={"value": 0.127, "what": "the fab's least track"})

    # THE ONLY WAY A VALUE IS READ:
    context = params.Context(project=project, board=board, rules=rules)                  # once per run, handed down
    record = params.resolve("region.width", context, amps=2.4, layer="In2.Cu")
    record.value, record.unit, record.origin, record.reason, record.trail, record.rule, record.floor
    context.records()                                                                    # everything read in this run, sorted

WHAT THE REGISTRY HOLDS TO:
  * a key that was never declared cannot be read: `resolve` raises Undeclared (so "100 % of the values have a reason"
    is checked by machine: there is no other door); a scope word the declaration does not name raises too;
  * every record has an ORIGIN - calculated | standard | fab | stackup | project | owner | assumed - and a REASON in
    one line; `problems(records)` names every record that lacks one (`pcbx params --check`);
  * THE OWNER'S VALUE lies a layer ABOVE the calculation, never instead of it: `Context(owner={...})` - the section
    `parameters:` of <stem>.pcbx.yaml, `key: value` or `"key@net=+5V,layer=In2.Cu": value`. `resolve` returns the
    owner's value with origin "owner" and keeps what was calculated in `.calculated`; an owner's value below the
    record's hard FLOOR (the project's own rule, the fab, IPC) raises Refused with the reason - no rule is weakened;
    an owner's value that is not of the parameter's KIND - a word or '0.9mm' where a number stands, 2.5 for a count -
    raises ParamError with what is asked for: it never reaches a calculation that would take it for a number;
  * a value that had to give way in use is said, not hidden: `context.step(record, delivered, why)` -> a record with
    `.stepped = {requested, delivered, why}`; a value never steps below its floor (Refused);
  * the same context gives the same record for the same key and scope (it is calculated once), and `records()` is
    sorted: nothing here depends on a clock or on the order of calls.
"""
from __future__ import annotations

import itertools
import math
import re
import sys
from typing import Callable, Dict, List, Optional, Sequence, Tuple

ORIGINS = ("calculated", "standard", "fab", "stackup", "project", "owner", "assumed")
UNITS = ("mm", "A", "V", "K", "ps", "ps/mm", "ohm", "count", "ratio", "s", "")
KEY_FORM = re.compile(r"^[a-z][a-z0-9_]*(?:\.[a-z][a-z0-9_]*)+$")
SCOPE_FORM = re.compile(r"^[a-z][a-z0-9_]*$")
RECORD_KEYS = ("key", "scope", "value", "unit", "origin", "reason", "trail", "rule", "floor", "calculated", "owner",
               "stepped", "group", "what")


class ParamError(Exception):
    """A declaration or a calculation that is not well formed: a bug of the module that owns the value."""


class Undeclared(ParamError, KeyError):
    """A value was read that nobody declared."""

    def __str__(self) -> str:                            # (KeyError would put the text in quotes)
        return str(self.args[0]) if self.args else ""


class Refused(ParamError):
    """A value below its hard floor - the owner's, or a step down: nothing is weakened to make a value fit."""


class Value:
    """What a calculation returns: the value, its origin, its reason in one line, and how it came about.
    `trail`: the candidates, each {"what", "value", "unit", "formula", "inputs", "source"} as far as it has them;
    `rule`: how they were combined; `floor`: {"value", "what", "source"} - the bound the value may never go below.
    `calculated`: only with the origin "owner" (a parameter declared with `owner_in`: the owner's word stands in a
    section of its own of the user file) - what pcbx itself would have taken, None where it made no value of its own."""
    __slots__ = ("value", "origin", "reason", "trail", "rule", "floor", "calculated")

    def __init__(self, value, origin: str, reason: str, trail: Sequence[dict] = (), rule: str = "", floor: Optional[dict] = None,
                 calculated=None):
        self.value, self.origin, self.reason = value, origin, reason
        self.trail, self.rule, self.floor = [dict(entry) for entry in trail], rule, dict(floor) if floor else None
        self.calculated = calculated


class Declaration:
    """One declared parameter (see `declare`)."""
    __slots__ = ("key", "unit", "scope", "group", "what", "calc", "value", "origin", "reason", "source", "module", "owner_in")

    def as_dict(self) -> dict:
        return {"key": self.key, "unit": self.unit, "scope": list(self.scope), "group": self.group, "what": self.what,
                "kind": "calculated" if self.calc is not None else "constant", "declared_in": self.module,
                "owner_in": self.owner_in or "parameters:"}


_declared: Dict[str, Declaration] = {}


def declare(key: str, unit: str = "", scope: Sequence[str] = (), group: str = "", what: str = "",
            calc: Optional[Callable] = None, value=None, origin: Optional[str] = None, reason: Optional[str] = None,
            source: Optional[str] = None, owner_in: Optional[str] = None) -> Declaration:
    """Declare a parameter - once per key, at import, in the module that owns the value. Either a constant (`value`
    with its `origin`, `reason` and `source`) or a calculation `calc(context, **scope) -> params.Value`.
    `scope`: the words a value depends on (`net`, `net_class`, `layer`, `amps`, `pad` ...); `what`: one line that
    says what the value is, as the dialog shows it. `owner_in`: where the owner's word for this value stands when
    that is NOT `parameters:` - a section of v1's in the user file ("`currents:` of the user file"), the parts of a
    value made of others. The calculation may then hand the owner's word on with the origin "owner", and an entry
    for the key under `parameters:` is refused with that place named: one place per value.
    Raises ParamError where the declaration is not well formed, and where the key is declared a second time by
    another module."""
    if not isinstance(key, str) or not KEY_FORM.match(key):
        raise ParamError(f"a parameter is named <group>.<name> in lower case (region.width), not {key!r}")
    if unit not in UNITS:
        raise ParamError(f"{key}: the unit {unit!r} is not one of {', '.join(repr(u) for u in UNITS)}")
    scope = tuple(scope)
    for word in scope:
        if not isinstance(word, str) or not SCOPE_FORM.match(word) or word in ("key", "context"):
            raise ParamError(f"{key}: {word!r} is no scope word (lower case, e.g. net, layer, amps)")
    if len(set(scope)) != len(scope):
        raise ParamError(f"{key}: a scope word is named twice")
    if not str(what or "").strip():
        raise ParamError(f"{key}: `what` is missing - one line that says what the value is")
    if (calc is None) == (value is None):
        raise ParamError(f"{key}: a parameter is EITHER a constant (value=...) OR calculated (calc=...)")
    if calc is not None and not callable(calc):
        raise ParamError(f"{key}: calc must be a function calc(context, **scope) -> params.Value")
    if calc is None:
        if origin not in ORIGINS or origin == "owner":
            raise ParamError(f"{key}: a constant needs its origin - one of {', '.join(ORIGINS[:-2] + ORIGINS[-1:])}")
        if not str(reason or "").strip() or not str(source or "").strip():
            raise ParamError(f"{key}: a constant needs a reason and a source (where the number comes from)")
        _plain_value(key, value)
    declaration = Declaration()
    declaration.key, declaration.unit, declaration.scope, declaration.group, declaration.what = key, unit, scope, group, what.strip()
    declaration.calc, declaration.value, declaration.origin = calc, value, origin
    declaration.reason, declaration.source = (reason or "").strip(), (source or "").strip()
    if owner_in is not None and (calc is None or not str(owner_in).strip()):
        raise ParamError(f"{key}: `owner_in` names a section of the user file, and only a calculated value has one")
    declaration.owner_in = str(owner_in).strip() if owner_in else None
    declaration.module = _caller()
    before = _declared.get(key)
    if before is not None and before.module != declaration.module:
        raise ParamError(f"{key} is declared twice: in {before.module} and in {declaration.module}")
    _declared[key] = declaration
    return declaration


def _caller() -> str:
    frame = sys._getframe(2)
    return str(frame.f_globals.get("__name__", "?"))


def declared() -> List[Declaration]:
    """Every declared parameter, sorted by its key."""
    return [_declared[key] for key in sorted(_declared)]


def is_declared(key: str) -> bool:
    return key in _declared


def _plain_value(key: str, value):
    """A value is JSON-ready: a number (finite), a text, a truth value, or a list / dict of such."""
    if isinstance(value, bool) or isinstance(value, str):
        return value
    if isinstance(value, (int, float)):
        if isinstance(value, float) and not math.isfinite(value):
            raise ParamError(f"{key}: the value {value!r} is no finite number")
        return value
    if isinstance(value, (list, tuple)):
        return [_plain_value(key, entry) for entry in value]
    if isinstance(value, dict):
        return {str(name): _plain_value(key, entry) for name, entry in value.items()}
    raise ParamError(f"{key}: a value is a number, a text, a truth value or a list / dict of such, not {type(value).__name__}")


class Record:
    """One value as it was read: `.key .scope .value .unit .origin .reason .trail .rule .floor .calculated .owner
    .stepped .group .what`; `as_dict()` is JSON-ready with the keys in this order."""
    __slots__ = RECORD_KEYS

    def as_dict(self) -> dict:
        return {name: getattr(self, name) for name in RECORD_KEYS}

    def __repr__(self) -> str:
        scope = ", ".join(f"{name}={value!r}" for name, value in self.scope.items())
        return f"Record({self.key}({scope}) = {self.value!r} {self.unit}, {self.origin}: {self.reason})"


def scope_text(scope: dict) -> str:
    """A scope as the owner's file names it: 'layer=In2.Cu,net=+5V' (sorted; words without a value left out)."""
    return ",".join(f"{name}={scope[name]}" for name in sorted(scope) if scope[name] is not None)


_SCOPE_WORD = re.compile(r"(?:^|,)\s*([a-z][a-z0-9_]*)\s*=")


def owner_key(text) -> str:
    """An owner's key in its ONE form - `key`, or `key@word=value,word=value` with the words sorted - however the
    owner wrote it ('route.track_width @ net=+5V, layer=F.Cu'). A value may hold a comma: only `,word=` begins the
    next part. ParamError where what follows the @ is no list of word=value."""
    key, at, rest = str(text).strip().partition("@")
    if not at:
        return key.strip()
    rest = rest.strip()
    found = list(_SCOPE_WORD.finditer(rest))
    if not found or found[0].start() != 0:
        raise ParamError(f"`{text}`: after the @ come word=value pairs (net=+5V,layer=F.Cu)")
    parts = {}
    for index, match in enumerate(found):
        end = found[index + 1].start() if index + 1 < len(found) else len(rest)
        parts[match.group(1)] = rest[match.end():end].strip()
    return f"{key.strip()}@" + ",".join(f"{word}={parts[word]}" for word in sorted(parts))


class Context:
    """What a run hands down to every calculation - `project`, `board`, `rules` (v1's rules.json dict), `classes`,
    `layer_plan`, `profile`, `currents` (v1's currents.yaml dict), `user` (the user file as v1 reads it: `currents:`,
    `voltages:`, `manufacturing:` ...) - and what the run has read so far. `owner`: the owner's values, {"key": value}
    or {"key@net=+5V,layer=In2.Cu": value} (the section `parameters:` of <stem>.pcbx.yaml); `owner_source` names where
    they come from, for the reason of a record. `Context.open(project)` makes the context of a project with what
    v1's engine says of it (pcbx.params.values, task C-601)."""

    def __init__(self, project=None, board=None, rules=None, classes=None, layer_plan=None, profile: str = "jlcpcb",
                 owner: Optional[dict] = None, owner_source: str = "the owner's values", currents=None,
                 user: Optional[dict] = None, user_source: str = ""):
        self.project, self.board, self.rules, self.classes, self.layer_plan, self.profile = project, board, rules, classes, layer_plan, profile
        self.currents, self.user, self.user_source = currents, dict(user or {}), user_source
        self.owner = {owner_key(name): value for name, value in (owner or {}).items()}
        self.owner_source = owner_source
        self._owner_met: set = set()
        self._owner_gave: Dict[str, set] = {}                # entry of `parameters:` -> the values it gave, "key(scope)"
        self._records: Dict[Tuple[str, str], Record] = {}
        self._stepped: List[Record] = []

    @classmethod
    def open(cls, project, **given) -> "Context":
        """The context of a run on `project` (a pcbx.project.Project, or the path of one): what `given` names -
        classes, currents, plan, rules, profile - is taken, what is missing v1's engine makes; the owner's values
        are read from the user file. See pcbx.params.values.context_of."""
        from . import values
        return values.context_of(project, **given)

    def records(self) -> List[Record]:
        """Every record read through this context (and every step said), sorted by key and scope."""
        return [self._records[name] for name in sorted(self._records)] + sorted(
            self._stepped, key=lambda record: (record.key, scope_text(record.scope), str(record.stepped)))

    def owner_value(self, key: str, scope: dict):
        """(found?, value) of the owner's value for this key: the entry that names the MOST of this scope - all its
        words first (`key@layer=F.Cu,net=+5V`), then fewer (`key@net=+5V`: the net on every layer; of two entries
        with as many words the one with the earlier words of the declaration), then the key alone (every scope)."""
        words = [word for word in scope if scope[word] is not None]
        for count in range(len(words), 0, -1):
            for chosen in itertools.combinations(words, count):
                name = f"{key}@{scope_text({word: scope[word] for word in chosen})}"
                if name in self.owner:
                    return True, self._gave(name, key, scope)
        if key in self.owner:
            return True, self._gave(key, key, scope)
        return False, None

    def _gave(self, entry: str, key: str, scope: dict):
        self._owner_met.add(entry)
        self._owner_gave.setdefault(entry, set()).add(f"{key}({scope_text(scope)})")
        return self.owner[entry]

    def owner_entries(self) -> Dict[str, List[str]]:
        """{entry of `parameters:`: the values it gave so far, each as "key(scope)"} - WHICH line of the owner's file
        stands behind an owner's value. An entry that names no net holds for every net: the dialog's "Reset to
        calculated" takes THAT line out and says so where it holds for more than the row (task C-602)."""
        return {entry: sorted(found) for entry, found in sorted(self._owner_gave.items())}

    def owner_unmet(self) -> List[str]:
        """The owner's entries no value read so far has met, sorted: after every value of a board was read, these
        name no parameter, no net or no layer of it (a slip of the pen - `pcbx params --check` says so)."""
        return sorted(set(self.owner) - self._owner_met)

    def step(self, record: Record, delivered, why: str) -> Record:
        """Say that a value had to give way in use: -> a record like `record` with the delivered value and
        `.stepped = {requested, delivered, why}`. A value never steps below its floor (Refused)."""
        if not str(why or "").strip():
            raise ParamError(f"{record.key}: a step needs its reason")
        delivered = _plain_value(record.key, delivered)
        _hold_floor(record.key, delivered, record.floor, record.unit, "the step")
        stepped = Record()
        for name in RECORD_KEYS:
            setattr(stepped, name, getattr(record, name))
        stepped.value = delivered
        stepped.stepped = {"requested": record.value, "delivered": delivered, "why": why.strip()}
        self._stepped.append(stepped)
        return stepped


def _hold_floor(key: str, value, floor: Optional[dict], unit: str, whose: str) -> None:
    if floor is None or isinstance(value, bool) or not isinstance(value, (int, float)):
        return
    bound = floor.get("value")
    if isinstance(bound, (int, float)) and not isinstance(bound, bool) and value < bound - 1e-12:
        what = floor.get("what") or "its floor"
        source = f" ({floor['source']})" if floor.get("source") else ""
        raise Refused(f"{key}: {whose} {value} {unit} is below {what}: {bound} {unit}{source} - nothing is weakened to make a value fit")


def _number(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _hold_kind(key: str, own, calculated, unit: str, whose: str) -> None:
    """The owner's value is of the KIND the parameter has - a number where pcbx has a number (a whole one for a
    count), true / false, a text, a list: a word is no width, and '0.9mm' is a word (C-602's repair; before it the
    word went into the rules and ended a run as a bug). ParamError says what was given and what is asked for."""
    if _number(calculated):
        if unit == "count":
            if not _number(own) or not isinstance(own, int):
                raise ParamError(f"{key}: {whose} {own!r} is no whole number - a count is one")
        elif not _number(own):
            raise ParamError(f"{key}: {whose} {own!r} is no number - the value is a number" + (f" in {unit}" if unit else "")
                             + ", written without its unit")
    elif isinstance(calculated, bool):
        if not isinstance(own, bool):
            raise ParamError(f"{key}: {whose} {own!r} is neither true nor false")
    elif isinstance(calculated, str):
        if not isinstance(own, str):
            raise ParamError(f"{key}: {whose} {own!r} is no text - the value is a word such as {calculated!r}")
    elif type(own) is not type(calculated):
        raise ParamError(f"{key}: {whose} is a {type(own).__name__}, the value is a {type(calculated).__name__}")


def resolve(key: str, context: Context, **scope) -> Record:
    """Read a value: the record of `key` for this `scope` (see the module text). Undeclared where the key was never
    declared; ParamError for a scope word the declaration does not name, for a calculation that returns no
    params.Value, no origin or no reason, and for an owner's value that is not of the parameter's kind (a word where
    a number is asked for); Refused for an owner's value below the floor."""
    declaration = _declared.get(key)
    if declaration is None:
        raise Undeclared(f"the parameter '{key}' was never declared: a value is read only through params.declare + "
                         f"params.resolve (swarm/INTERFACES.md C.3)")
    if not isinstance(context, Context):
        raise ParamError(f"{key}: resolve(key, context, ...) needs the run's params.Context")
    unknown = sorted(set(scope) - set(declaration.scope))
    if unknown:
        raise ParamError(f"{key}: {', '.join(unknown)} is no scope word of this parameter (declared: "
                         f"{', '.join(declaration.scope) or 'none'})")
    full = {word: scope.get(word) for word in declaration.scope}
    name = (key, scope_text(full))
    cached = context._records.get(name)
    if cached is not None:
        return cached
    if declaration.calc is None:
        found = Value(declaration.value, declaration.origin, declaration.reason,
                      trail=[{"what": declaration.what, "value": declaration.value, "unit": declaration.unit,
                              "source": declaration.source}])
    else:
        found = declaration.calc(context, **full)
        if not isinstance(found, Value):
            raise ParamError(f"{key}: its calculation ({declaration.module}) must return a params.Value, not "
                             f"{type(found).__name__}")
        if found.origin not in ORIGINS or (found.origin == "owner" and not declaration.owner_in):
            raise ParamError(f"{key}: its calculation gave the origin {found.origin!r} - one of "
                             f"{', '.join(ORIGINS[:-2] + ORIGINS[-1:])} is asked")
        if not str(found.reason or "").strip():
            raise ParamError(f"{key}: its calculation gave no reason")
    record = Record()
    record.key, record.scope, record.unit = key, full, declaration.unit
    record.value = _plain_value(key, found.value)
    record.origin, record.reason, record.rule = found.origin, str(found.reason).strip(), str(found.rule or "")
    record.trail = [dict(entry) for entry in found.trail]
    record.floor = dict(found.floor) if found.floor else None
    record.calculated, record.owner, record.stepped = None, None, None
    record.group, record.what = declaration.group, declaration.what
    if found.origin == "owner":                          # the owner's word, from its own section of the user file
        record.owner = record.value
        record.calculated = None if found.calculated is None else _plain_value(key, found.calculated)
    _hold_floor(key, record.value, record.floor, record.unit,
                "the owner's value" if found.origin == "owner" else "the calculated value")
    has_own, own = context.owner_value(key, full)
    if has_own and declaration.owner_in:
        raise ParamError(f"{key}: the owner's value of this parameter is given as {declaration.owner_in}, not as "
                         f"`{key}` under `parameters:` ({context.owner_source})")
    if has_own:
        own = _plain_value(key, own)
        _hold_kind(key, own, record.value, record.unit, "the owner's value")
        _hold_floor(key, own, record.floor, record.unit, "the owner's value")
        record.calculated, record.owner = record.value, own
        record.reason = (f"{context.owner_source}: {own} {record.unit}".rstrip()
                         + f" (calculated: {record.calculated} {record.unit}".rstrip() + f" - {record.reason})")
        record.value, record.origin = own, "owner"
    context._records[name] = record
    return record


def problems(records: Sequence[Record]) -> List[str]:
    """What `pcbx params --check` says: every record without an origin of the seven or without a reason."""
    found = []
    for record in records:
        where = f"{record.key}({scope_text(record.scope)})"
        if record.origin not in ORIGINS:
            found.append(f"{where}: the origin {record.origin!r} is none of {', '.join(ORIGINS)}")
        if not str(record.reason or "").strip():
            found.append(f"{where}: no reason")
        if record.unit not in UNITS:
            found.append(f"{where}: the unit {record.unit!r} is not known")
    return found
