"""
pcbx.cli - the command line (swarm/INTERFACES.md section 3).

    python -m pcbx rules  <project.kicad_pro> [--out DIR] [--profile jlcpcb] [--dt 10]
    python -m pcbx route  <project.kicad_pro> [--out DIR] [--backend NAME] [--time-limit S] [--nets a,b] [--seed N]
    python -m pcbx place  <project.kicad_pro> [--out DIR] [--time-limit S] [--seed N]
    python -m pcbx all    <project.kicad_pro> [--out DIR] [--time-limit S]
    python -m pcbx check  <project.kicad_pro | board.kicad_pcb> [--out DIR] [--classes classes.json]
                          [--currents currents.yaml] [--reference check.json] [--before board] [--escape]

Every engine command runs the same way: the input is checked, the project is COPIED into <out>/work (pcbx.run.Run),
the stage works on the copy and reports through the Run, and Run.finish() has the result judged before it is
published. `--out` defaults to <project folder>/pcbx_out/<command>_<yyyymmdd_hhmmss>/.

Exit codes: 0 done, nothing open, gate passed; 1 done with open connections or failed checks; 2 the input cannot
be used (one line, no traceback); 3 refused by the hard-rule gate; 4 internal error (traceback); 5 `place` / `all`
on a board without ONE closed outline on Edge.Cuts: nothing is placed, the first line printed (stderr) is
`draw a closed board outline on Edge.Cuts first`, the second says what was found (task B-372).

v2 - COMMAND GROUPS (task C-007; swarm/INTERFACES.md section C). The commands of v2's features come in groups, each
from a module of its own that this file only names (`GROUPS`); no builder but this file's owner edits pcbx/cli.py:

    python -m pcbx area   blocks | select | define | list ...      pcbx.area.cli     (BUILDER-A, F1)
    python -m pcbx power  layers | build | follow ...              pcbx.power.cli    (BUILDER-B, F2)
    python -m pcbx fanout table | run ...                          pcbx.fanout.cli   (BUILDER-B, F3)
    python -m pcbx tune   groups | rules | run | length ...        pcbx.tune.cli     (BUILDER-B, F4)
    python -m pcbx nudge  <project> --net NET --out DIR            pcbx.nudge.cli    (BUILDER-A, F5)
    python -m pcbx params <project> [--check] [--set KEY VALUE]    pcbx.params.cli   (BUILDER-C, F6)

A group's module gives two functions: `add_parser(commands)` - it adds ITS parser, named as the group, with its own
sub-commands, to the sub-parsers `commands` - and `run(args) -> int`, which runs one command and prints its result
with `pcbx.envelope.emit(...)`. Every such command leaves EXACTLY ONE JSON document on stdout, whatever it does
(pcbx.envelope.one_document: a stray print goes to stderr; no document, two documents, an exception and a usage
error each become one error document), and its exit code is the document's. A group whose module is not in this
build is no command at all: v1's parser answers, as v1.0.0 did. v1's five commands take v1's path, untouched,
while the switch of the next paragraph is off. `python -m pcbx --help` names the groups under v1's five commands, a
line each (`groups_said`, task C-752: every group of GROUPS), and says how a group's own help is asked:
`python -m pcbx area --help`.

v2 - THE ONE DOCUMENT FOR v1's FIVE COMMANDS TOO (task C-604, switch V2-JSON-STDOUT; F6-4: "every command's output
clean JSON"). With the switch on, `rules`, `route`, `place`, `all` and `check` leave exactly ONE JSON document on
stdout as the groups do (pcbx.envelope), on failure too, and its `exit_code` is the process's - the codes above:

    exit   errors[0].code   result
    0      (none)           {"out", "run_json", "board", "run"}: the run folder, its run.json, the result board, and the
    1      "open"           run's record - run.json as it is written, with the uuid lists of `new_items` as counts
    3      "refused"        (the lists stay in run.json); `board` is null where no result board was written
    4      "bug"            the same four: the record of a run that failed (the traceback: stderr and error.txt)
    5      "no_outline"     the same four: the record's `no_outline` says what was found on Edge.Cuts
    2      "input"          null - or the same four, where a stage found that the input cannot be used
    2      "usage"          null (the command line cannot be read; `--help` and `--version` print their text as ever)

    check: 0 / 1 ("open": items that did not pass, hard rules that are broken) -> {"out", "check_json", "board", "kicad",
           "checks": [{"id", "name", "items", "passed"}], "hard_rules": {"judged", "of", "broken"}, "findings", "totals"}
           - what `pcbx check` prints, as numbers; the items themselves are in check.json. 2 ("input") -> null.

Everything v1 printed - the one line of a result, the sentence and the reason of a stop, a traceback, the checker's
counts - goes to stderr, word for word as before. The run folder and what run.json says of the run are the same with
the switch on or off (`improvements.used` never names it: the engine does not ask for it).
"""
from __future__ import annotations

import argparse
import contextlib
import importlib
import json
import sys
import traceback
from datetime import datetime
from pathlib import Path
from typing import Callable, List, Optional

from . import __version__, envelope, improve
from .run import (EXIT_BUG, EXIT_INPUT, EXIT_MEANING, EXIT_NO_OUTLINE, EXIT_OPEN, EXIT_REFUSED, NO_OUTLINE_SENTENCE,
                  OUT_FOLDER_NAME, InputError, NoOutline, Run, RunResult)

# command -> "module:function"; the function takes the Run, works on run.work and reports through the Run
STAGES = {
    "rules": "pcbx.rules:command",
    "route": "pcbx.route.run:command",
    "place": "pcbx.place.run:command_place",
    "all": "pcbx.place.run:command_all",
}
NO_IMAGES = ("rules",)          # commands that lay no copper: before and after would be the same picture
# v2's command groups (task C-007): group -> the module that gives `add_parser(commands)` and `run(args) -> int`
GROUPS = {
    "area": "pcbx.area.cli",
    "power": "pcbx.power.cli",
    "fanout": "pcbx.fanout.cli",
    "tune": "pcbx.tune.cli",
    "nudge": "pcbx.nudge.cli",
    "params": "pcbx.params.cli",
}
COMMANDS = ("rules", "route", "place", "all", "check")     # v1's five
# C-752: THE TOP HELP NAMES v2's GROUPS, a line each - `build_parser` walks GROUPS, so a group that is added there
# stands in `pcbx --help` whether or not it has its line here (the test holds that every group has one)
GROUPS_HEAD = "command groups of v2"
GROUP_SAID = {
    "area": "areas of the board: parts placed inside, proven routable, joined",
    "power": "supply rails: plane and region layers, regions from their vias",
    "fanout": "inward fan-out: where it fits; pin, stub, via under the IC's body",
    "tune": "length tuning: the groups, their rules for KiCad, the meanders",
    "nudge": "named nets routed, a part nudged where a cut is too narrow",
    "params": "every value pcbx calculates, with its reason; set or reset yours",
}
JSON_SWITCH = "V2-JSON-STDOUT"  # task C-604: on = v1's five commands print the one document of pcbx.envelope too


def groups_said() -> str:
    """The last paragraph of `pcbx --help` (task C-752): v2's command groups, a line each - every group of GROUPS, in
    its order - and how a group's own help is asked. Lines of at most 78 characters, printed as they are written."""
    wide = max(len(name) for name in GROUPS)
    lines = [GROUPS_HEAD + " - every command of a group prints ONE JSON document;",
             "`pcbx <group> --help` lists the commands of a group (`pcbx area --help`):"]
    lines += [f"  {name.ljust(wide)}  {GROUP_SAID.get(name, 'a command group of pcbx v2')}" for name in GROUPS]
    return "\n".join(lines)


class _HelpWithGroups(argparse.HelpFormatter):
    """The top help's formatter: the paragraph of the groups keeps its lines; everything else is laid as ever."""

    def _fill_text(self, text, width, indent):
        if text.startswith(GROUPS_HEAD):
            return "\n".join(indent + line for line in text.splitlines())
        return super()._fill_text(text, width, indent)


def build_parser(parser_class=argparse.ArgumentParser) -> argparse.ArgumentParser:
    parser = parser_class(
        prog="pcbx", description="pcbx - offline expert-system placer + router for KiCad. Every result is a COPY "
                                 "in the run folder; the input project is never written.",
        epilog=groups_said(), formatter_class=_HelpWithGroups)
    parser.add_argument("--version", action="version", version=f"pcbx {__version__}")
    commands = parser.add_subparsers(dest="command", required=True, metavar="rules|route|place|all|check")

    def common(sub, what: str = "<project.kicad_pro>"):
        sub.add_argument("project", metavar=what,
                         help="the .kicad_pro (or the .kicad_pcb, the root .kicad_sch, or the project folder)")
        sub.add_argument("--out", metavar="DIR", default=None,
                         help="run folder (default: <project folder>/pcbx_out/<command>_<yyyymmdd_hhmmss>/)")
        sub.add_argument("-v", "--verbose", action="store_true", help="print the log lines while running")
        sub.add_argument("--no-images", dest="images", action="store_false", help="do not draw before.png / after.png")

    rules = commands.add_parser("rules", help="classify the nets, estimate currents, derive rules; write them on a COPY")
    common(rules)
    rules.add_argument("--profile", default="jlcpcb", help="manufacturing profile of knowledge/preferences.yaml")
    rules.add_argument("--dt", type=float, default=10.0, metavar="K", help="temperature rise for IPC-2152 (default 10 K)")

    route = commands.add_parser("route", help="route the board on the placement it has")
    common(route)
    route.add_argument("--backend", default=None, metavar="NAME", help="router for the general nets (default: the chosen one)")
    route.add_argument("--time-limit", dest="time_limit", type=float, default=None, metavar="S",
                       help="stop cleanly after S seconds and write the best state reached")
    route.add_argument("--nets", default=None, metavar="a,b", help="route only these nets (comma separated)")
    route.add_argument("--seed", type=int, default=0)
    route.add_argument("--profile", default="jlcpcb")

    place = commands.add_parser("place", help="place block by block (place, route, lock)")
    common(place)
    place.add_argument("--time-limit", dest="time_limit", type=float, default=None, metavar="S")
    place.add_argument("--seed", type=int, default=0)
    place.add_argument("--backend", default=None, metavar="NAME")
    place.add_argument("--profile", default="jlcpcb")

    everything = commands.add_parser("all", help="rules, placement and routing in one run")
    common(everything)
    everything.add_argument("--time-limit", dest="time_limit", type=float, default=None, metavar="S")
    everything.add_argument("--seed", type=int, default=0)
    everything.add_argument("--backend", default=None, metavar="NAME")
    everything.add_argument("--profile", default="jlcpcb")
    everything.add_argument("--dt", type=float, default=10.0, metavar="K")

    check = commands.add_parser("check", help="KiCad DRC, parity and the engineering checks (the judge)")
    common(check, "<project.kicad_pro | board.kicad_pcb>")
    check.add_argument("--classes", default=None, metavar="classes.json")
    check.add_argument("--currents", default=None, metavar="currents.yaml")
    check.add_argument("--reference", default=None, metavar="check.json", help="check.json of the human reference")
    check.add_argument("--before", default=None, metavar="board", help="the input board the result came from (hard rules)")
    check.add_argument("--layer-plan", dest="layer_plan", default=None, metavar="layer_plan.json")
    check.add_argument("--escape", action="store_true", help="also write escape.json (per-pad via site and escape lane)")
    return parser


def stage_of(command: str) -> Callable[[Run], None]:
    """The engine entry of a command. InputError when this build does not have the stage."""
    module_name, _, function_name = STAGES[command].partition(":")
    try:
        module = importlib.import_module(module_name)
    except ModuleNotFoundError as error:
        if error.name and (module_name == error.name or module_name.startswith(error.name + ".")):
            raise InputError(f"this build of pcbx has no '{command}' stage yet ({module_name} is missing)") from error
        raise
    function = getattr(module, function_name, None)
    if not callable(function):
        raise InputError(f"this build of pcbx has no '{command}' stage yet ({STAGES[command]} is missing)")
    return function


def options_of(args: argparse.Namespace) -> dict:
    options = {key: value for key, value in vars(args).items() if key not in ("project", "out", "command")}
    nets = options.get("nets")
    if isinstance(nets, str):
        options["nets"] = [name.strip() for name in nets.split(",") if name.strip()]
    limit = options.get("time_limit")
    if limit is not None and limit <= 0:
        raise InputError("--time-limit must be above 0 seconds")
    return options


def run_command(command: str, project, out=None, options: Optional[dict] = None) -> RunResult:
    """One engine command from Python: the same path the command line takes. Raises InputError for exit code 2."""
    options = dict(options or {})
    stage = stage_of(command)
    run = Run.start(command, project, out=out, options=options,
                    images=bool(options.get("images", True)) and command not in NO_IMAGES)
    try:
        try:
            stage(run)
        except NoOutline as stop:                   # task B-372: nothing is placed without ONE closed outline
            return run.stop_for_no_outline(stop.found)      # (what fails in there is a bug like any other: exit 4)
        return run.finish()
    except InputError as error:
        result = run.abort(error, EXIT_INPUT)
        result.run["message"] = str(error)
        return result
    except Exception as error:
        result = run.abort(error, EXIT_BUG)
        result.run["traceback"] = "".join(traceback.format_exception(type(error), error, error.__traceback__))
        return result


def main(argv: Optional[List[str]] = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] in GROUPS:                      # v2: a command group (task C-007)
        code = _group(argv)
        if code is not None:
            return code                                 # (None: the group is not in this build - v1's parser answers)
    if json_on():                                       # v2: the one document for v1's five commands too (task C-604)
        return _one_document(argv)
    args = build_parser().parse_args(argv)              # a usage error leaves with exit code 2 (argparse)
    if args.command == "check":
        return _check(args)
    try:
        result = run_command(args.command, args.project, args.out, options_of(args))
    except InputError as error:
        print(f"pcbx {args.command}: {error}", file=sys.stderr)
        return EXIT_INPUT
    run = result.run
    if result.exit_code == EXIT_BUG:
        print(run.get("traceback") or run.get("error", "internal error"), file=sys.stderr)
        print(f"pcbx {args.command}: internal error (exit 4); what was written is in {result.out}", file=sys.stderr)
        return EXIT_BUG
    if result.exit_code == EXIT_INPUT:
        print(f"pcbx {args.command}: {run.get('message', 'the input cannot be used')}", file=sys.stderr)
        return EXIT_INPUT
    if result.exit_code == EXIT_NO_OUTLINE:         # task B-372: the owner's sentence is the first line printed
        print(NO_OUTLINE_SENTENCE, file=sys.stderr)
        print(f"pcbx {args.command}: {(run.get('no_outline') or {}).get('detail', '')}; nothing was placed "
              f"(exit {EXIT_NO_OUTLINE}), the record of the run is in {result.out}", file=sys.stderr)
        return EXIT_NO_OUTLINE
    print(summary_line(args.command, result))
    return result.exit_code


class _Usage(Exception):
    """A command line of a v2 group that cannot be used: it becomes a document, not a bare exit."""


class _GroupParser(argparse.ArgumentParser):
    """argparse for a v2 command group: a usage error is raised (and becomes the one document) instead of leaving."""

    def error(self, message):
        raise _Usage(f"{self.prog}: {message}\n{self.format_usage().strip()}")


def _group(argv: List[str]) -> Optional[int]:
    """Run a command of a v2 group (task C-007): `argv[0]` names the group. -> the exit code, or None where the
    group's module is not in this build. Whatever the command does, exactly ONE JSON document stands on stdout."""
    name = command = argv[0]
    try:
        module = importlib.import_module(GROUPS[name])
    except ModuleNotFoundError as error:
        if error.name and (GROUPS[name] == error.name or GROUPS[name].startswith(error.name + ".")):
            return None
        traceback.print_exc()
        return envelope.emit(command, errors=[envelope.error("bug", f"the commands of '{name}' cannot be loaded: {error}")])
    except Exception as error:
        traceback.print_exc()
        return envelope.emit(command, errors=[envelope.error(
            "bug", f"the commands of '{name}' cannot be loaded: {type(error).__name__}: {error}")])
    parser = _GroupParser(prog="pcbx", description=f"pcbx {name} - a command group of pcbx v2. Every command prints "
                                                   f"exactly one JSON document on stdout.")
    commands = parser.add_subparsers(dest="command", required=True, metavar=name)
    try:
        module.add_parser(commands)
        command = _command_of(commands, argv)           # "area blocks"; "params" for a group that is one command
        args = parser.parse_args(argv)                  # `--help` prints its text and leaves, as ever
    except _Usage as usage:
        print(usage, file=sys.stderr)
        return envelope.emit(command, errors=[envelope.error("usage", str(usage).splitlines()[0])])
    with envelope.one_document(command, input_errors=(InputError,)) as slot:
        module.run(args)
    return slot.exit_code


def _command_of(commands, argv: List[str]) -> str:
    """The name a document carries: `<group> <sub-command>` where the group has sub-commands and the command line
    names one of them ("area blocks"), else the group alone ("params": what follows it is a project, not a command)."""
    group = commands.choices.get(argv[0])
    below = [action for action in getattr(group, "_actions", ()) if isinstance(action, argparse._SubParsersAction)]
    if below and len(argv) > 1 and argv[1] in below[0].choices:
        return f"{argv[0]} {argv[1]}"
    return argv[0]


def summary_line(command: str, result: RunResult) -> str:
    run = result.run
    parts = [f"pcbx {command}:"]
    if run.get("connections_total") is not None:
        parts.append(f"{run['connections_total']} connections, {run['connections_open']} open;")
    gate = run.get("gate")
    if isinstance(gate, dict):
        parts.append(f"gate {'ok' if gate.get('ok') else 'REFUSED'};")
    elif gate == "drc only":
        detail = run.get("gate_detail") or {}
        parts.append(f"gate (drc only) {'ok' if detail.get('ok') else 'REFUSED'};")
    failed = run.get("backend_failed")                 # B-335: a backend that crashed is said in the run's one line
    if failed:
        parts.append("BACKEND FAILED: " + ", ".join(f"{row.get('name')} (exit {row.get('exit')})" for row in failed) + ";")
    returned = returned_said(command, run)             # B-508 (BUILDER-B): so is a board that came back as it went in
    if returned:
        parts.append(returned + ";")
    parts.append(f"{run['seconds']} s; exit {result.exit_code} -> {result.out}")
    return " ".join(parts)


def returned_said(command: str, run: dict) -> str:
    """B-508 (BUILDER-B; the owner's first hour, B-506: `pcbx route --time-limit 600` on his esc_rev1 printed `244
    connections, 160 open; exit 1` - his own board had come back with nothing laid, and only report.md said so): the
    sentence of a run whose last stage GAVE BACK THE BOARD IT WAS GIVEN (run.json `returned_unchanged`), with the stage's
    own reason - `returned_as_it_came.why` (place / all: the input itself), `returned_why` (the route stage),
    `deadline.said` (the route stage's deadline); '' for every other run, whose line is the bytes it was. After `pcbx
    all` the board the ROUTE stage gives back is the placed board the judge accepted - that is what is said then."""
    if not run.get("returned_unchanged"):
        return ""
    came = run.get("returned_as_it_came") or {}
    why = came.get("why") or run.get("returned_why") or (run.get("deadline") or {}).get("said") or ""
    what = ("the placed board is returned without the copper of this run" if command == "all" and not came
            else "the input is returned unchanged")
    return what + (f": {str(why)[:400]}" if why else "")


def _check(args: argparse.Namespace) -> int:
    """`pcbx check` is the CHECKER's: pcbx.checker.cli_check(args). `args.board` is the same path as `args.project`."""
    args.board = args.project
    try:
        checker = importlib.import_module("pcbx.checker")
    except ModuleNotFoundError as error:
        if error.name == "pcbx.checker":
            print("pcbx check: this build of pcbx has no checker yet (pcbx.checker is missing)", file=sys.stderr)
            return EXIT_INPUT
        raise
    cli_check = getattr(checker, "cli_check", None)
    if not callable(cli_check):
        print("pcbx check: this build of pcbx has no checker yet (pcbx.checker.cli_check is missing)", file=sys.stderr)
        return EXIT_INPUT
    try:
        return int(cli_check(args))
    except InputError as error:
        print(f"pcbx check: {error}", file=sys.stderr)
        return EXIT_INPUT
    except Exception:
        traceback.print_exc()
        return EXIT_BUG


# --------------------------------------------------------------------------------------------- v2: the one document (C-604)
def json_on() -> bool:
    """Is the switch V2-JSON-STDOUT on (task C-604): kept in knowledge/improvements.yaml, or tried in PCBX_TRY? It is
    read, not asked with `improve.on`: `used` of run.json names the switches the ENGINE met, and how the command line
    prints is none of them. A knowledge file that cannot be read turns nothing on here: v1's path runs, and the engine
    says what is wrong with the file where it meets it."""
    try:
        state = improve.active()
        return JSON_SWITCH in state["kept"] or JSON_SWITCH in state["trying"]
    except Exception:
        return False


def _one_document(argv: List[str]) -> int:
    """One of v1's five commands with exactly ONE JSON document on stdout (task C-604; the module text says what the
    document holds). What v1 printed goes to stderr; the run is the same run. -> the exit code, the document's."""
    command = argv[0] if argv and argv[0] in COMMANDS else "pcbx"
    try:
        args = build_parser(_GroupParser).parse_args(argv)      # `--help` and `--version` print their text and leave
    except _Usage as usage:
        print(usage, file=sys.stderr)
        return envelope.emit(command, errors=[envelope.error("usage", str(usage).splitlines()[0])])
    with envelope.one_document(args.command, input_errors=(InputError,)) as slot:
        if args.command == "check":
            _check_document(args)
        else:
            _run_document(args)
    return slot.exit_code


def _run_document(args: argparse.Namespace) -> int:
    """`rules`, `route`, `place`, `all`: the run as ever, v1's lines on stderr, then the document."""
    command = args.command
    try:
        result = run_command(command, args.project, args.out, options_of(args))
    except InputError as error:                         # before there was a run folder
        print(f"pcbx {command}: {error}", file=sys.stderr)
        return envelope.emit(command, errors=[envelope.error("input", str(error))])
    run, code = result.run, result.exit_code
    errors = []
    if code == EXIT_BUG:
        print(run.get("traceback") or run.get("error", "internal error"), file=sys.stderr)
        print(f"pcbx {command}: internal error (exit 4); what was written is in {result.out}", file=sys.stderr)
        errors.append(envelope.error("bug", str(run.get("error") or "internal error")))
    elif code == EXIT_INPUT:
        message = str(run.get("message", "the input cannot be used"))
        print(f"pcbx {command}: {message}", file=sys.stderr)
        errors.append(envelope.error("input", message))
    elif code == EXIT_NO_OUTLINE:                       # task B-372: the owner's sentence is the first line printed
        detail = str((run.get("no_outline") or {}).get("detail", ""))
        print(NO_OUTLINE_SENTENCE, file=sys.stderr)
        print(f"pcbx {command}: {detail}; nothing was placed (exit {EXIT_NO_OUTLINE}), the record of the run is in "
              f"{result.out}", file=sys.stderr)
        errors.append(envelope.error("no_outline", NO_OUTLINE_SENTENCE, detail=detail))
    else:
        print(summary_line(command, result), file=sys.stderr)
        if code == EXIT_REFUSED:
            breaks = (run.get("gate_detail") or {}).get("breaks") or []
            errors.append(envelope.error("refused", EXIT_MEANING[EXIT_REFUSED], rules=sorted(
                {str(entry["rule"]) for entry in breaks if isinstance(entry, dict) and entry.get("rule")})))
        elif code == EXIT_OPEN:
            errors.append(_open_error(run, returned_said(command, run)))
    return envelope.emit(command, result=_record(result), errors=errors, exit_code=code)


def _record(result: RunResult) -> dict:
    """What the document says of a run: its folder, its run.json, its result board, and its record - run.json AS IT
    IS WRITTEN (read back from the file), with the uuid lists of `new_items` as counts. Where the file could not be
    written: what the run knows, without the traceback (stderr holds it)."""
    record_file = result.out / "run.json"
    try:
        run, written = json.loads(record_file.read_text(encoding="utf-8")), str(record_file)
    except (OSError, ValueError):
        run, written = {key: value for key, value in result.run.items() if key != "traceback"}, None
    items = run.get("new_items")
    if isinstance(items, dict):
        run["new_items"] = {kind: len(uuids) if isinstance(uuids, (list, tuple, set)) else uuids
                            for kind, uuids in items.items()}
    board = run.get("result")
    return {"out": str(result.out), "run_json": written, "board": str(result.out / board) if board else None, "run": run}


def _open_error(run: dict, returned: str = "") -> dict:
    """Exit code 1 of a run, as the document's error: how much is open - and FIRST, where the run gave back the board it
    was given (B-508: `returned`, the sentence of `returned_said`), that nothing of the run is in the result."""
    count, nets = run.get("connections_open") or 0, list(run.get("nets_open") or [])
    if count or nets:
        message = (f"{count} of {run.get('connections_total')} connections are open, on {len(nets)} nets "
                   f"(open_nets.csv says the blocker and two fixes for each)")
    else:
        message = "done with failed checks (report.md says which)"
    if returned:
        return envelope.error("open", f"{returned}; {message}", connections_open=count, nets=len(nets), returned_unchanged=True)
    return envelope.error("open", message, connections_open=count, nets=len(nets))


class _Heard:
    """stderr as it is, with what is written to it kept: the checker says why it cannot run in one line there."""

    def __init__(self, stream):
        self._stream, self._parts = stream, []

    def write(self, text):
        self._parts.append(str(text))
        return self._stream.write(text)

    def __getattr__(self, name):                        # flush, encoding, isatty ...: the stream's own
        return getattr(self._stream, name)

    def reason(self, lead: str) -> str:
        """The last line that began with `lead`, without it ("" where there is none)."""
        for line in reversed("".join(self._parts).splitlines()):
            if line.startswith(lead):
                return line[len(lead):].strip()
        return ""


def _check_document(args: argparse.Namespace) -> int:
    """`pcbx check`: the checker as ever (pcbx.checker.cli_check; its counts go to stderr), then the document, from the
    check.json it wrote. Without --out the checker names its own folder; here that folder is named first, by the
    checker's rule (<the board's folder>/pcbx_out/check_<yyyymmdd_hhmmss>), so that the document can say where it is."""
    args.board = args.project
    if args.out is None:
        target = Path(args.project)
        args.out = str((target if target.is_dir() else target.parent) / OUT_FOLDER_NAME
                       / f"check_{datetime.now().strftime('%Y%m%d_%H%M%S')}")
    missing = ""
    try:
        cli_check = getattr(importlib.import_module("pcbx.checker"), "cli_check", None)
        if not callable(cli_check):
            missing = "pcbx.checker.cli_check"
    except ModuleNotFoundError as error:
        if error.name != "pcbx.checker":
            raise
        missing = "pcbx.checker"
    if missing:
        message = f"this build of pcbx has no checker yet ({missing} is missing)"
        print(f"pcbx check: {message}", file=sys.stderr)
        return envelope.emit("check", errors=[envelope.error("input", message)])
    heard = _Heard(sys.stderr)
    try:
        with contextlib.redirect_stderr(heard):
            code = int(cli_check(args))
    except InputError as error:
        print(f"pcbx check: {error}", file=sys.stderr)
        return envelope.emit("check", errors=[envelope.error("input", str(error))])
    if code == EXIT_INPUT:                              # the checker could not run: it said why in one line on stderr
        return envelope.emit("check", errors=[envelope.error(
            "input", heard.reason("pcbx check: ") or "the checker could not run on this input")])
    out = Path(args.out).resolve()
    if code not in (0, EXIT_OPEN):
        return envelope.emit("check", errors=[envelope.error("bug", f"the checker ended with exit code {code}")])
    try:
        check = json.loads((out / "check.json").read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        return envelope.emit("check", errors=[envelope.error(
            "bug", f"the checker ended with exit code {code} and left no check.json that can be read in {out} "
                   f"({type(error).__name__})")])
    errors = []
    if code == EXIT_OPEN:
        totals = check.get("totals") or {}
        broken = [str(rule.get("id")) for rule in check.get("hard_rules") or [] if rule.get("status") == "fail"]
        errors.append(envelope.error(
            "open", f"{totals.get('passed')} of {totals.get('items')} check items passed"
                    + (f"; hard rules broken: {', '.join(broken)}" if broken else "") + " (every item is in check.json)",
            hard_rules_broken=broken))
    return envelope.emit("check", result=_check_summary(out, check), errors=errors, exit_code=code)


def _check_summary(out: Path, check: dict) -> dict:
    """`pcbx check` in the document: what the checker prints, as numbers - the board, KiCad's counts, passed of items
    for every check, the hard rules that are broken, the findings - and where check.json lies (the items are in it)."""
    kicad_part = check.get("kicad") or {}
    checks = []
    for entry in check.get("checks") or []:
        items = entry.get("items") or []
        checks.append({"id": entry.get("id"), "name": entry.get("name"), "items": len(items),
                       "passed": sum(1 for item in items if isinstance(item, dict) and item.get("pass") is True)})
    rules = check.get("hard_rules") or []
    return {"out": str(out), "check_json": str(out / "check.json"), "board": check.get("board"),
            "kicad": {key: kicad_part.get(key) for key in ("version", "errors", "unconnected", "parity")},
            "checks": checks,
            "hard_rules": {"judged": sum(1 for rule in rules if rule.get("status") != "not_applicable"), "of": len(rules),
                           "broken": [{"id": rule.get("id"), "detail": str(rule.get("detail", ""))}
                                      for rule in rules if rule.get("status") == "fail"]},
            "findings": [str(finding) for finding in (check.get("planes") or {}).get("findings") or []],
            "totals": check.get("totals")}


if __name__ == "__main__":
    sys.exit(main())
