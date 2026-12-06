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
"""
from __future__ import annotations

import argparse
import importlib
import sys
import traceback
from typing import Callable, List, Optional

from . import __version__
from .run import EXIT_BUG, EXIT_INPUT, EXIT_NO_OUTLINE, NO_OUTLINE_SENTENCE, InputError, NoOutline, Run, RunResult

# command -> "module:function"; the function takes the Run, works on run.work and reports through the Run
STAGES = {
    "rules": "pcbx.rules:command",
    "route": "pcbx.route.run:command",
    "place": "pcbx.place.run:command_place",
    "all": "pcbx.place.run:command_all",
}
NO_IMAGES = ("rules",)          # commands that lay no copper: before and after would be the same picture


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="pcbx", description="pcbx - offline expert-system placer + router for KiCad. Every result is a COPY "
                                 "in the run folder; the input project is never written.")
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
    parts.append(f"{run['seconds']} s; exit {result.exit_code} -> {result.out}")
    return " ".join(parts)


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


if __name__ == "__main__":
    sys.exit(main())
