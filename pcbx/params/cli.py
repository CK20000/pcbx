"""
pcbx.params.cli - `pcbx params <project>`: every value pcbx calculates for a board, each with its reason (task
C-601, F6-1; swarm/INTERFACES.md C.3).

    python -m pcbx params <project.kicad_pro> [--check] [--key PREFIX] [--net NAME] [--short] [--profile NAME] [--krt]
    python -m pcbx params <project.kicad_pro> --set KEY VALUE [--set ...] [--reset KEY ...]      the owner's value

ONE JSON document on stdout (pcbx.envelope). Its `result`:

    {"project", "board", "profile",
     "switch": {"name": "V2-PARAMS", "on": bool},        do v1's stages take the owner's `parameters:` in this build
     "owner": {"file", "parameters": n,                  the user file(s) and how many values stand under `parameters:`
               "entries": {entry: ["key(scope)", ...]}},  which of these lines gave which value (an entry that names
                                                         no net holds for every net; task C-602)
     "counts": {"declared", "parameters", "by_origin": {origin: n}},
     "declared": [{"key", "unit", "scope", "group", "what", "kind", "declared_in", "owner_in"}],       the registry
     "parameters": [{"key", "scope", "value", "unit", "origin", "reason", "trail", "rule", "floor", "calculated",
                     "owner", "stepped", "group", "what"}],      EVERY value of the board, sorted by key and scope
     "not_listed": [{"key", "scope", "why"}],            keys whose scope has no list for a board (a pad, an amount)
     "problems": [text],                                 what `--check` fails on
     "krt": [{"tab", "option", "flag", "default", "kind", "counterpart", "says"}]}      only with --krt (task C-602):
                                                         for each option of KiCadRoutingTools' dialog what stands
                                                         for it in pcbx, or why nothing does (pcbx.params.krt)

A value is listed for every scope it has on the board: `route.track_width` for every net on every copper layer,
`rules.current` for every net that carries one. The modules that declare values - pcbx/<package>/values.py - are all
imported here; one of them may say which scopes its keys have (`scopes(context) -> {key: [scope, ...]}`), else the
words net, layer and net_class are listed from the board. The numbers of pcbx's knowledge base (`pref.*`,
`recovery.*`, `hard.*`: pcbx.params.known) and the named numbers of its code (`code.*`: pcbx.params.constants) are listed
with them: they hold for every board. `--key` and `--net` narrow the list, `--short` leaves the trails out.

`--check` (exit code 1, error code "open"): a record without an origin or a reason; a value that cannot be read
(the registry says why); an owner's entry under `parameters:` that names no parameter, net or layer of the board;
a values module that cannot be loaded; a number of the knowledge base no key can be made of. (A name of pcbx's code
that is no record - assigned twice, or of a form no key can be made of - is a warning: `no record: <file>:<line> ...`.)

THE OWNER'S VALUE - `--set KEY VALUE` (KEY as under `parameters:`: `route.track_width@net=+5V` is the net on every
layer) and `--reset KEY` (pcbx's own value stands again) are what the dialog's edit and its `reset to calculated`
call. The change is first made on the COPY and every value is read with it: where the registry does not take it - a
key nobody declared, a net the board does not have, a value below its floor, a word where a number is asked for -
the command ends with exit code 2 and the reason, and the owner's file is not touched. Only then is the ONE line
written into <stem>.pcbx.yaml beside the project (pcbx.params.owner: every other byte of the file stays), and
`result` carries `changed: [{"key", "value", "was", "file"}]` beside the list as it is now.
TWO KEYS HAVE THEIR LINE IN v1's OWN SECTIONS (C-605), because v1's engine reads the owner's word there:
`--set rules.current@net=+5V 2.5` writes the line "+5V" of `currents:` - a number above 0 A for a net of the board
that has rules; the net's width, its via count, its stubs and necks then follow the owner's current and say so -,
`--set fab.track 0.15` (fab.clearance, fab.via_diameter ...) the line track_mm of `manufacturing:` - never below the
factory's own limit of the profile. `--reset` takes that line out: pcbx's estimate, or the profile's value, stands
again - or what knowledge/boards/<stem>.yaml says for the board (a warning names it: pcbx never writes that file).

The project is read on a COPY in pcbx's scratch folder (HR-OUT-01: the input project is never written; KiCad
exports the netlist of the copy), which is taken away again. Nothing is written but the owner's line on --set / --reset
(and, in the scratch folder, what pcbx.params.constants read of pcbx's own source: tmp/code_constants_scan.json).
"""
from __future__ import annotations

import importlib
import itertools
import shutil
import sys
import tempfile
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from .. import envelope
from . import Context, ParamError, declared, problems, resolve, scope_text

COMMAND = "params"
WORDS = ("net", "layer", "net_class")       # the scope words that have a list on every board


def add_parser(commands) -> None:
    """Hang `params` into the parser of `pcbx` (called by pcbx.cli)."""
    parser = commands.add_parser(COMMAND, help="every value pcbx calculates for a board, each with its reason (v2)")
    parser.add_argument("project", metavar="<project.kicad_pro>",
                        help="the .kicad_pro (or the .kicad_pcb, the root .kicad_sch, or the project folder)")
    parser.add_argument("--check", action="store_true",
                        help="exit code 1 where a value has no reason, cannot be read, or an owner's entry names nothing")
    parser.add_argument("--key", default="", metavar="PREFIX", help="only the keys that begin so (route. | route.track_width)")
    parser.add_argument("--net", default="", metavar="NAME", help="only the values of this net, and those of no net")
    parser.add_argument("--short", action="store_true", help="without the trails: value, unit, origin and reason alone")
    parser.add_argument("--krt", action="store_true",
                        help="add the table of KiCadRoutingTools' options: what stands for each in pcbx, or why nothing does")
    parser.add_argument("--profile", default=None, metavar="NAME",
                        help="manufacturing profile of knowledge/preferences.yaml (default: the owner's for the board)")
    parser.add_argument("--set", nargs=2, action="append", default=[], metavar=("KEY", "VALUE"), dest="set_values",
                        help="the owner's value for KEY, written to <stem>.pcbx.yaml once the registry has taken it "
                             "(--set route.track_width@net=+5V 0.8)")
    parser.add_argument("--reset", action="append", default=[], metavar="KEY", dest="reset_keys",
                        help="take the owner's value for KEY out again: pcbx's own value stands")


def values_modules(key: str = "") -> Tuple[List[str], List[str]]:
    """Import every pcbx/<package>/values.py of this build - a value is declared when its module is imported -, and
    the two modules of pcbx.params that declare what holds for every board: the knowledge base's numbers and the
    named numbers of pcbx's code (only where `key`, the prefix asked for, can name one of theirs).
    -> (the modules; one line for each that cannot be loaded and for each value of the knowledge base no key could be
    made of; one line for each name of the code that is no record - a warning: it is the engine's own writing)."""
    import pcbx
    found, failed = [], []
    for path in sorted(Path(pcbx.__file__).resolve().parent.glob("*/values.py")):
        name = f"pcbx.{path.parent.name}.values"
        try:
            importlib.import_module(name)
            found.append(name)
        except Exception as error:                      # one broken module does not hide the values of the others
            failed.append(f"{name} cannot be loaded: {type(error).__name__}: {error}")
    noted: List[str] = []
    own = sys.modules.get("pcbx.params.values")
    if own is not None:
        for prefixes, load, why, said in ((own.KNOWN_PREFIXES, own.knowledge_base, "known_failure", failed),
                                          (own.CODE_PREFIXES, own.code_constants, "constants_failure", noted)):
            if not key or any(prefix.startswith(key) or key.startswith(prefix) for prefix in prefixes):
                module = load()
                if module is None:
                    failed.append(getattr(own, why))
                else:
                    said += list(module.NOT_DECLARED)
    return found, failed, noted


def _by_words(scope: Tuple[str, ...], context: Context) -> Optional[List[dict]]:
    """Every scope of these words on the board, in a fixed order - None where a word has no list for a board."""
    if any(word not in WORDS for word in scope):
        return None
    nets = (context.rules or {}).get("nets") or {} if isinstance(context.rules, dict) else {}
    lists = {"net": sorted(nets),
             "layer": list(getattr(context.board, "copper_layers", None) or ()),
             "net_class": sorted({str(entry.get("class")) for entry in nets.values() if entry.get("class")})}
    return [dict(zip(scope, chosen)) for chosen in itertools.product(*(lists[word] for word in scope))]


def everything(context: Context, modules: List[str], key: str = "", net: str = ""):
    """Read every declared value for every scope it has on the board of `context`.
    -> (records sorted by key and scope, keys that have no list, one line for every value that could not be read)."""
    offered: Dict[str, List[dict]] = {}
    for name in modules:
        offer = getattr(sys.modules.get(name), "scopes", None)
        if callable(offer):
            offered.update(offer(context))
    records, not_listed, unread = [], [], []
    for declaration in declared():
        if key and not declaration.key.startswith(key):
            continue
        scopes = offered.get(declaration.key)
        if scopes is None:
            scopes = _by_words(declaration.scope, context)
        if scopes is None:
            not_listed.append({"key": declaration.key, "scope": list(declaration.scope),
                               "why": "a word of its scope has no list for a board: the value is calculated where it is read, "
                                      "and the command that reads it carries its record"})
            continue
        for scope in scopes:
            if net and scope.get("net", net) != net:
                continue
            try:
                records.append(resolve(declaration.key, context, **scope))
            except ParamError as error:
                unread.append(f"{declaration.key}({scope_text(scope)}): {error}")
    records.sort(key=lambda record: (record.key, scope_text(record.scope)))
    return records, not_listed, unread


def _asked(args) -> List[Tuple[str, object, bool]]:
    """[(key in its one form, value, is it a reset)] of --set and --reset, in the order of the command line's two
    lists. A VALUE is read as YAML reads it: a number, true / false, else a text."""
    import yaml
    from . import owner_key
    asked = []
    for key, text in args.set_values:
        try:
            value = yaml.safe_load(text)
        except yaml.YAMLError:
            value = text
        if value is None or isinstance(value, (list, dict)):
            raise ParamError(f"--set {key} {text}: a value is a number, true / false or a text")
        asked.append((owner_key(key), value, False))
    asked += [(owner_key(key), None, True) for key in args.reset_keys]
    return asked


def _place(key: str) -> Tuple[str, str]:
    """WHERE an owner's value of `key` stands in his file (C-605) -> (the block, the name of its line there):
    `rules.current@net=+5V` is the line "+5V" of `currents:`, `fab.track` the line track_mm of `manufacturing:` - v1's
    two sections, where v1's engine reads them -, every other key its own line of `parameters:`."""
    from . import owner, values
    name, _at, scope = key.partition("@")
    if name == "rules.current":
        net = scope[len("net="):] if scope.startswith("net=") else ""
        if not net:
            raise ParamError(f"`{key}`: a current is the current of ONE net - rules.current@net=<its name>")
        return owner.CURRENTS, net
    if name.startswith("fab."):
        names = {fab_key: line for fab_key, line, _unit, _what, _factory in values.FAB}
        if scope or name not in names:
            raise ParamError(f"`{key}`: the manufacturing minima of a board are " + ", ".join(sorted(names)) + " - one value each")
        return owner.MANUFACTURING, names[name]
    return owner.SECTION, key


def _write(path, key: str, value, reset: bool):
    """ONE change of a user file - the copy's first, the owner's own once the registry has taken it. -> what stood
    there before (None: nothing)."""
    from . import owner
    block, name = _place(key)
    if block == owner.CURRENTS:
        return owner.reset_current(path, name) if reset else owner.set_current(path, name, value)
    if block == owner.MANUFACTURING:
        return owner.reset_minimum(path, name) if reset else owner.set_minimum(path, name, value)
    return owner.reset_value(path, key) if reset else owner.set_value(path, key, value)


def _taken(context: Context, asked) -> Tuple[List[str], List[str]]:
    """What the registry says of the changes of v1's two sections, read on the copy that holds them -> (why one is
    NOT taken, what the owner has to know of one that is). A current is taken where the net has rules (a width and a
    via follow from it) and its record is the owner's with that value: v1's engine passes a net the board does not
    have over in silence. After a reset the word of knowledge/boards/<stem>.yaml may stand: pcbx never writes it."""
    from . import owner, values
    refused, notes = [], []
    nets = (context.rules or {}).get("nets") or {} if isinstance(context.rules, dict) else {}
    for key, value, reset in asked:
        block, name = _place(key)
        if block == owner.SECTION:
            continue
        scope = {"net": name} if block == owner.CURRENTS else {}
        if block == owner.CURRENTS and not reset and name not in nets:
            refused.append(f"{key}: the board has no net {name!r} with two or more pads - no width and no via would follow "
                           f"from its current")
            continue
        try:
            record = resolve(key.partition("@")[0], context, **scope)
        except ParamError as error:
            if not reset:
                refused.append(f"{key}: {error}")
            continue
        if reset and record.origin == "owner":
            notes.append(f"--reset {key}: {context.user_source or 'another file'} still says {record.value} {record.unit} for it "
                         f"- that word stands (pcbx writes <stem>.pcbx.yaml beside the project and no other file)".replace("  ", " "))
        elif not reset and block == owner.CURRENTS and not (record.origin == "owner" and values._same(record.value, value)):
            refused.append(f"{key}: pcbx's engine did not take {value} A for the net (it reads {record.value} A, {record.origin})")
    return refused, notes


def _switch_on(name: str) -> bool:
    """Is the switch kept or tried? (Read, not asked: this command meets no switch of the engine.)"""
    try:
        from .. import improve
        state = improve.active()
        return name in state["kept"] or name in state["trying"]
    except Exception:
        return False


def _without(value, text: str):
    """`value` with `text` taken out of every string in it (the scratch folder of the copy is nobody's business)."""
    if isinstance(value, str):
        return value.replace(text, "")
    if isinstance(value, list):
        return [_without(entry, text) for entry in value]
    if isinstance(value, dict):
        return {name: _without(entry, text) for name, entry in value.items()}
    return value


def _inside(scratch) -> str:
    """'tmp/params_x1/work/': how pcbx's sentences name the copy of the project in the scratch folder - "" where
    there is none, or where it lies outside ES."""
    from .. import kicad
    if scratch is None:
        return ""
    try:
        return (Path(scratch) / "work").resolve().relative_to(kicad.ROOT.resolve()).as_posix() + "/"
    except ValueError:
        return ""


def _own_file(sentence: str, scratch) -> str:
    """A sentence of a refusal with the OWNER's file in it: the values were read on a copy, and what is said of
    `tmp/params_x1/work/<stem>.pcbx.yaml` is said of <stem>.pcbx.yaml beside his project."""
    inside = _inside(scratch)
    if not inside:
        return sentence
    whole = str((Path(scratch) / "work").resolve())
    for prefix in (inside, whole + "\\", whole + "/", whole.replace("\\", "/") + "/"):
        sentence = sentence.replace(prefix, "")
    return sentence


def run(args) -> int:
    """`pcbx params <project>`: one document with every value (see the module text). -> the exit code."""
    from .. import classify, designrules, holdout, kicad, layerplan, rules as rules_module
    from ..board import BoardError
    from ..project import Project, ProjectError
    from ..run import InputError, user_file_of
    from ..sexpr import SexprError
    from . import owner, values
    cannot_be_used = (ProjectError, BoardError, SexprError, classify.ClassifyError, layerplan.LayerPlanError,
                      rules_module.RulesError, designrules.RuleSyntaxError, kicad.KiCadError, holdout.HoldoutError,
                      ParamError, UnicodeDecodeError, OSError)
    scratch = None
    try:
        project = Project.open(args.project)
        kicad.TMP.mkdir(parents=True, exist_ok=True)
        scratch = Path(tempfile.mkdtemp(prefix="params_", dir=str(kicad.TMP)))
        copy = project.copy_to(scratch / "work")
        if user_file_of(project).is_file():
            shutil.copyfile(user_file_of(project), user_file_of(copy))
        asked = _asked(args)
        for key, value, reset in asked:                 # the owner's change, on the COPY first
            _write(user_file_of(copy), key, value, reset)
        modules, failed, noted = values_modules("" if asked or args.krt else args.key)       # the table names keys of every kind
        context = Context.open(copy, profile=args.profile)
        whole = bool(asked) or not (args.key or args.net)
        records, not_listed, unread = everything(context, modules, key="" if asked else args.key, net="" if asked else args.net)
        said = failed + unread + problems(records)
        if whole:
            listed = {entry["key"] for entry in not_listed}
            unmet = [name for name in context.owner_unmet() if name.partition("@")[0] not in listed]
            said += [f"`parameters:` names no parameter, net or layer of this board: {values._where(name)}" for name in unmet]
        changed, notes = [], []
        if asked:
            not_taken = [text for text in unread + said[len(failed) + len(unread):]
                         if any(key in text or key.partition("@")[0] + "(" in text for key, _value, _reset in asked)]
            refused, notes = _taken(context, asked)     # v1's two sections: a net's current, a manufacturing minimum
            not_taken += [text for text in refused if text not in not_taken]
            if not_taken:
                raise InputError("the owner's value is not taken, and the file is left as it is: " + "; ".join(not_taken[:3]))
            for key, value, reset in asked:             # taken: now the owner's own file, one line
                was = _write(user_file_of(project), key, value, reset)
                changed.append({"key": key, "value": None if reset else value, "was": was, "file": str(user_file_of(project))})
        warnings = [f"--reset {entry['key']}: the file had no such entry" for entry in changed
                    if entry["value"] is None and entry["was"] is None] + notes
        on = _switch_on(values.SWITCH)
        if context.owner and not on:
            warnings.append(f"the switch {values.SWITCH} is off in this build: `pcbx route`, `place` and `all` do not take the "
                            f"{len(context.owner)} values under `parameters:` yet")
        skipped = (context.currents or {}).get("not_estimated") or [] if isinstance(context.currents, dict) else []
        if skipped:
            warnings.append(f"{len(skipped)} nets have no current, so no width from IPC-2152 (say it in `currents:` of the user "
                            f"file): " + ", ".join(str(entry.get("net")) for entry in skipped))
        if said and not args.check:
            warnings.append(f"{len(said)} problems (`problems`; --check makes them an error)")
        warnings += [f"no record: {line}" for line in noted]
        origins: Dict[str, int] = {}
        for record in records:
            origins[record.origin] = origins.get(record.origin, 0) + 1
        result = {
            "project": str(args.project), "board": project.name, "profile": context.profile,
            "switch": {"name": values.SWITCH, "on": on},
            "owner": {"file": context.user_source or None, "parameters": len(context.owner),
                      "entries": context.owner_entries()},
            "counts": {"declared": len(declared()), "parameters": len(records),
                       "by_origin": {name: origins[name] for name in sorted(origins)}},
            "declared": [declaration.as_dict() for declaration in declared()],
            "parameters": [{name: value for name, value in record.as_dict().items() if not (args.short and name == "trail")}
                           for record in records],
            "not_listed": not_listed, "problems": said}
        if asked:
            result["changed"] = changed
        if args.krt:
            from . import krt
            result["krt"] = krt.table(context)
        inside = _inside(scratch)
        if inside:
            result, warnings = _without(result, inside), _without(warnings, inside)
        errors = [envelope.error("open", f"{len(said)} problems: {said[0]}" + (" ..." if len(said) > 1 else ""))] \
            if said and args.check else []
        return envelope.emit(COMMAND, result=result, warnings=warnings, errors=errors)
    except InputError as error:                         # (the owner's file is named, never the copy it was read in)
        raise InputError(_own_file(str(error), scratch)) from error
    except cannot_be_used as error:
        raise InputError(_own_file(f"{type(error).__name__}: {error}" if isinstance(error, OSError)
                                   and not isinstance(error, holdout.HoldoutError) else str(error), scratch)) from error
    finally:
        if scratch is not None:
            shutil.rmtree(scratch, ignore_errors=True)
