"""
pcbx.power.cli - the commands of the power region manager (swarm/INTERFACES.md B.4).

    pcbx power layers <project>                      F2-1: the plane and power-region layers chosen from the supply nets,
                                                     each choice with its reason, the designer's own choice beside it
    pcbx power build <project> --out <folder>        F2-2: the regions of the plan's rails, shaped from their vias;
                     [--nets a,b]                    KiCad fills and judges the result in <folder> (the project itself
                                                     is never written: HR-OUT-01)
    pcbx power follow <project> --out <folder>       the regions of a board that has them, re-shaped after its vias moved
    python -m pcbx.power ...                         the same commands without pcbx's command line

--out IS A RUN FOLDER: a folder outside the project or - B-332, as C-740 for `tune` - one UNDER <project folder>/pcbx_out/,
where v1's five commands, `area` and `nudge` put a run by default and the plugin puts every run. The folder pcbx_out
itself and anything else inside the project are refused (exit 2) and not made: pcbx never writes into a project (HR-OUT-01).

    add_parser(commands)     adds `power` to the sub-commands of pcbx's command line (the hook of pcbx/cli.py, C-007)
    run(args) -> int         runs the command; exactly ONE JSON document on stdout (pcbx.envelope)

Exit codes (pcbx.envelope): 0 done; 1 `open` - regions were built but a terminal is not covered, KiCad still counts
an open connection on a rail, a region's fill is not one piece, a neck is narrower than the current through it needs
or KiCad's DRC finds errors on the result that the project's own board does not have (`result` is there, the
project's board is judged beside it: `judge.errors_before`, `judge.errors_new`); 2 the input or the command line
cannot be used (also: the switch V2-POWER-REGIONS is off for `build` and `follow`); 4 an internal error.
"""
from __future__ import annotations

import argparse
import sys
import traceback
from pathlib import Path
from typing import List, Optional

from .. import envelope

COMMAND = "power"
ACTIONS = ("layers", "build", "follow")
USAGE = "pcbx power layers <project> | build <project> --out <folder> [--nets a,b] | follow <project> --out <folder>"


def _arguments(actions) -> None:
    chosen = actions.add_parser("layers", help="plane and power-region layers chosen from the supply nets, with reasons")
    chosen.add_argument("project", help="a .kicad_pro or .kicad_pcb file, or the folder of one project")
    for name, text in (("build", "shape the regions of the plan's rails from their vias; KiCad fills and judges"),
                       ("follow", "re-shape the regions after vias moved, came or went")):
        action = actions.add_parser(name, help=text)
        action.add_argument("project", help="a .kicad_pro or .kicad_pcb file, or the folder of one project")
        action.add_argument("--out", required=True,
                            help="the run folder (under <project folder>/pcbx_out/, or outside the project): the candidate and "
                                 "KiCad's fill go there")
        if name == "build":
            action.add_argument("--nets", default="", help="only these rails, comma separated (default: all of the plan)")


def add_parser(commands) -> argparse.ArgumentParser:
    """`commands`: the object `add_subparsers()` returned for pcbx's command line."""
    parser = commands.add_parser(COMMAND, help="power region manager (F2): planes, regions, rails")
    _arguments(parser.add_subparsers(dest="power_command", metavar="|".join(ACTIONS)))
    parser.set_defaults(run=run)
    return parser


def _input_errors() -> tuple:
    """What means 'the input cannot be used' (exit 2): no such project, a board that cannot be read, a bad folder."""
    from ..board import BoardError
    from ..project import ProjectError
    from .regions import RegionError, SwitchOff
    return (ProjectError, BoardError, RegionError, SwitchOff, FileNotFoundError, NotADirectoryError, PermissionError)


def _plan(project):
    from .. import classify
    from ..rules import currents
    from .layer_choice import layers
    classes = classify.classify_nets(project)
    amps = currents.estimate(project, classes)
    return classes, amps, layers(project, classes, amps)


def _out(project, text: str) -> Path:
    """The run folder of `build` and `follow`, checked and NOT made here: outside the project, or - B-332, as C-740 for
    `tune` - a folder UNDER <project folder>/pcbx_out/. That is where v1's five commands, `area` and `nudge` put a run by
    default and where the plugin puts every run; pcbx.kicad never takes a folder of that name for the context of the
    project it lies in (`_context_files`), so the candidate made there is no part of the project. The folder pcbx_out
    itself and anything else inside the project stay refused: pcbx never writes into a project (HR-OUT-01)."""
    from .. import kicad
    from .regions import RegionError
    if not text:
        raise RegionError("--out is missing: a run folder under <project folder>/pcbx_out/ or a folder outside the project")
    out = Path(text).resolve()
    home = Path(project.dir).resolve()
    runs = home / kicad.RUN_FOLDER_NAME
    if out == home or (home in out.parents and runs not in out.parents):
        raise RegionError(f"--out {out} lies in the project's own folder: pcbx never writes into a project (HR-OUT-01) - give a "
                          f"run folder under {runs} or a folder outside the project")
    return out


def _regions(action: str, args) -> tuple:
    """`build` / `follow` on the project's board -> (result, warnings, errors)."""
    from .. import rules as rules_module
    from ..project import Project
    from . import regions
    project = Project.open(args.project)
    out = _out(project, args.out)
    out.mkdir(parents=True, exist_ok=True)
    classes, amps, plan = _plan(project)
    rules = rules_module.derive(project, classes, amps)
    board = project.board()
    if action == "build":
        nets = [name.strip() for name in (args.nets or "").split(",") if name.strip()] or None
        result = regions.build(board, plan, rules, project.rules(), nets=nets, project=project, work=out, before=True)
    else:
        result = regions.follow(board, plan, rules, project.rules(), project=project, work=out, before=True)
    result["plan"] = {"power_layers": plan["power_layers"], "region_order": plan["region_order"]}
    warnings, errors = said_of(result)
    return result, warnings, errors


NO_VIA_YET = "no via or through-hole pad of this rail stands on the layer yet: no region is drawn (fan out or route first)"


def said_of(result: dict) -> tuple:
    """(warnings, errors) of a result of `build` / `follow`: what the command says beside its document.
    B-507 (the owner's first hour, B-506: his esc_rev1 and h743_fc as UNROUTED boards - `pcbx power build` said `KiCad's
    fill is not one piece: 12V@In2.Cu, 3V3@In2.Cu, 5V@In2.Cu`, exit 1, of rails that had no fill at all): a rail of the
    plan WITHOUT A TERMINAL on its layer gets no region - that is said as a warning in its own words (NO_VIA_YET: a
    region is shaped from its rail's vias; `pcbx fanout run` lays the ICs' own, the router the rest), and neither its
    missing fill nor the open connections of its net are held against the command: no region closes a connection that
    has no via. A rail that HAS a fill in pieces is said as before. The document's own figures (`judge`) are what they were."""
    warnings = [f"{entry['net']} on {entry['layer']}: {entry['why']}" for entry in result.get("kept") or []]
    warnings += [f"{entry['net']} on {entry['layer']}: {entry['why']}" for entry in result.get("stood") or []]      # B-204
    for rail in result.get("rails") or []:                # no current is ever guessed: the rail is laid at its class's least width
        if rail.get("amps") is None and rail.get("terminals"):
            warnings.append(f"{rail['net']} on {rail['layer']}: no current is known for this rail - its copper is laid at the least "
                            f"width of its class and no neck is judged; give its current in the board's <stem>.pcbx.yaml")
    drawn = {(zone["net"], zone["layer"]) for zone in result.get("zones") or []}
    no_via = sorted({(rail["net"], rail["layer"]) for rail in result.get("rails") or []
                     if not rail.get("terminals") and (rail["net"], rail["layer"]) not in drawn})
    warnings += [f"{net} on {layer}: {NO_VIA_YET}" for net, layer in no_via]
    without_names = {f"{net}@{layer}" for net, layer in no_via}
    # the open connections of a NET are let off only where no copper of it is this command's matter: a net that has a
    # region, a kept zone or a zone that stood on ANOTHER layer is held to its open connections as before
    elsewhere = {rail["net"] for rail in result.get("rails") or [] if (rail["net"], rail["layer"]) not in no_via}
    elsewhere |= {entry["net"] for entry in (result.get("kept") or []) + (result.get("stood") or [])}
    without = {net for net, _layer in no_via} - elsewhere
    if (result.get("margins") or {}).get("said"):        # B-213: a margin KiCad refused is said aloud, with KiCad's reason
        warnings.append(result["margins"]["said"])
    errors = []
    judged = result.get("judge") or {}
    still_open = {net: count for net, count in (judged.get("unconnected_on_rails") or {}).items() if count and net not in without}
    measured = judged.get("necks") or {}                  # F2-3: one piece, every neck against the current through it
    not_one_piece = [name for name in measured.get("not_one_piece") or [] if name not in without_names]
    new = judged.get("errors_new") or {}
    necked = [f"{entry['net']} {entry['name']} ({entry['width_mm']:g} of {entry['needed_mm']:g} mm)"
              for entry in result.get("extended") or [] if entry.get("necked")]            # B-204: a corridor of `follow`
    if result.get("uncovered") or still_open or not_one_piece or measured.get("below") or new or necked:
        said = []
        if result.get("uncovered"):
            said.append(f"{len(result['uncovered'])} terminal(s) are not covered by their region")
        if still_open:
            said.append("KiCad counts open connections on " + ", ".join(f"{net} ({count})" for net, count in sorted(still_open.items())))
        if not_one_piece:
            said.append("KiCad's fill is not one piece: " + ", ".join(not_one_piece))
        if measured.get("below"):
            said.append("a neck is narrower than the current through it needs: " + ", ".join(measured["below"]))
        if necked:
            said.append("a corridor that joins a via to its region is narrower than its current asks: " + ", ".join(necked))
        if new:
            said.append("KiCad's DRC finds errors the project's own board does not have: "
                        + ", ".join(f"{name} ({count})" for name, count in sorted(new.items())))
        errors.append(envelope.error("open", "; ".join(said)))
    return warnings, errors


def run(args) -> int:
    action = getattr(args, "power_command", None)
    command = f"{COMMAND} {action}" if action else COMMAND
    if action not in ACTIONS:
        return envelope.emit(command, errors=[envelope.error("usage", USAGE)])
    try:
        if action == "layers":
            from ..project import Project
            _classes, _amps, plan = _plan(Project.open(args.project))
            warnings = []
            if len(plan["copper_layers"]) < 4:
                warnings.append("fewer than four copper layers: no inner layer for a power region; every rail stays a track")
            return envelope.emit(command, result=plan, warnings=warnings)
        result, warnings, errors = _regions(action, args)
        return envelope.emit(command, result=result, warnings=warnings, errors=errors)
    except _input_errors() as error:                      # the input cannot be used: said in one line, exit 2
        return envelope.emit(command, errors=[envelope.error("input", str(error))])
    except Exception as error:                            # a bug: the traceback to stderr, ONE document on stdout, exit 4
        traceback.print_exc(file=sys.stderr)
        return envelope.emit(command, errors=[envelope.error("bug", f"{type(error).__name__}: {error}")])


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m pcbx.power", description="pcbx power region manager (F2)")
    _arguments(parser.add_subparsers(dest="power_command", metavar="|".join(ACTIONS)))
    return run(parser.parse_args(argv))
