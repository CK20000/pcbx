"""
pcbx.fanout.cli - the commands of the inward fan-out (swarm/INTERFACES.md B.4).

    pcbx fanout table <project>                      F3-1: where an inward fan-out fits - one row per IC footprint of
                      [--in-pad | --no-in-pad]       the board, calculated from the footprint's own pads, each verdict
                      [--ref U1,U7]                  with its reason in numbers
    pcbx fanout run <project> --out <folder>         F3-2: pin, stub under the body, via - for the supply and ground
                    [--scope supply|all]             pins (or all pins) of every IC; KiCad fills and judges the result
                    [--ref U1,U7]                    in <folder> (the project itself is never written: HR-OUT-01).
                    [--in-pad | --no-in-pad]         A package with an exposed pad: the pad's own vias, its pins into it
    python -m pcbx.fanout ...                        the same commands without pcbx's command line

--out IS A RUN FOLDER: a folder outside the project or - B-332, as C-740 for `tune` - one UNDER <project folder>/pcbx_out/,
where v1's five commands, `area` and `nudge` put a run by default and the plugin puts every run. The folder pcbx_out
itself and anything else inside the project are refused (exit 2) and not made: pcbx never writes into a project (HR-OUT-01).

    add_parser(commands)     adds `fanout` to the sub-commands of pcbx's command line (the hook of pcbx/cli.py, C-007)
    run(args) -> int         runs the command; exactly ONE JSON document on stdout (pcbx.envelope)

`table` reads the project and writes nothing. A row for every part v1's classification calls an IC (no connector,
no transistor, no passive network). The via, the clearance and the stub width of a row are what most of the part's
nets have in pcbx's rules for the board (pcbx.rules.derive); a via in a pad is allowed where the manufacturing
profile of those rules says so, unless the command line says it (`--in-pad`, `--no-in-pad`).

    result = {"board", "profile", "in_pad", "footprints", "verdicts": {verdict: count}, "rows": [the rows of
              pcbx.fanout.decide, with ref, side, part_class, inputs_from], "parameters": [the registry's records]}

`run` (behind the switch V2-FANOUT-INWARD) lays the fan-out on the project's board in memory and saves the result
under <folder>; with V2-POWER-REGIONS on, a supply pin takes only a site that F2's region of its rail reaches.
THE SITES ARE CHOSEN ON KICAD'S FILL of the board (<folder>/before, made first): the planes and regions a via must not
cut, the pours a pad hangs on and the copper a supply via has to land in are known only where they are filled. The
copper is then laid on the board as it came, under uuids of its own sequence: the same input gives the same bytes.
`--scope all` settles the supply and ground pins first - they get the sites of the default scope - and no via of
another pin may take one of them off its plane; a pin that finds no site so leaves outward and is said.

    result = {"board", "profile", "in_pad", "scope", "reach", "parts": [the result of pcbx.fanout.inward.fan_out per
              IC], "order", "totals": {"parts", "pins", "served", "vias", "unserved", "kept", "short"},
              "taken_back": [pins whose via KiCad's own fill left on a cut-off island - and pins TRIED ALONE (a
              ball of an array, a supply pin of a package the table sends outward) whose via touches no copper of a
              net that has its plane on this board (B-310): their copper is off again, they are `unserved` with that
              reason, and `judge` is of the board without it],
              "judge": {"filled_by": "kicad", "board", "errors", "errors_by_type", "unconnected" (the length of KiCad's
              list: at most 499), "errors_before", "errors_new", "open", "open_before": the open connections of the
              board by pcbx.route.connectivity on KiCad's fill (not capped), "unconnected_on": {net: its open
              connections, counted the same way}, "unconnected_on_before", "more_open": {net: [before, after]} where a
              net of the fan-out has MORE open connections than on the project's board, "reaches": {"asked",
              "reached", "missing", "cut_off", "outside_the_body", "parts": {ref: the same}} - the feature test `inward
              fan-out reaching a plane` on KiCad's fill: which served pin stands ON ITS PLANE by its via (the piece of
              copper with the net's largest filled island; `cut_off`: its via touches fill that nothing joins to that
              piece), which via stands under the body},
              "parameters", "seconds"}

Exit codes (pcbx.envelope): 0 done (pins that found no site are in `unserved` and in the warnings: they fall to v1's
escape outward); 1 `open` - KiCad's DRC finds errors on the result that the project's own board does not have, a
served pin stands on copper that is cut off its plane (`reaches.cut_off`), or KiCad counts more open connections on
a net of the fan-out than before (`more_open`); 2 the input or the command line cannot be used (also: the switch
is off for `run`); 4 an internal error.
"""
from __future__ import annotations

import argparse
import sys
import traceback
from pathlib import Path
from typing import List, Optional

from .. import envelope

COMMAND = "fanout"
CUT_OFF = "on KiCad's fill its via stands on copper that nothing joins to its plane (a cut-off island)"
ELSEWHERE = ("on KiCad's fill its via touches no copper of its net, whose plane lies elsewhere on this board: a pin tried "
             "alone keeps a via only where it reaches")
ACTIONS = ("table", "run")
USAGE = ("pcbx fanout table <project> [--in-pad | --no-in-pad] [--ref U1,U7] | "
         "run <project> --out <folder> [--scope supply|all] [--ref U1,U7] [--in-pad | --no-in-pad]")


def _arguments(actions) -> None:
    for name, text in (("table", "where an inward fan-out fits: the decision per IC footprint, with reasons"),
                       ("run", "pin, stub under the body, via - for the supply and ground pins of every IC; KiCad judges")):
        action = actions.add_parser(name, help=text)
        action.add_argument("project", help="a .kicad_pro or .kicad_pcb file, or the folder of one project")
        in_pad = action.add_mutually_exclusive_group()
        in_pad.add_argument("--in-pad", dest="in_pad", action="store_true", default=None,
                            help="a via may stand in a pad (default: what the manufacturing profile says)")
        in_pad.add_argument("--no-in-pad", dest="in_pad", action="store_false", default=None,
                            help="no via stands in a pad")
        action.add_argument("--ref", default="", help="only these footprints, comma separated (default: every IC of the board)")
        if name == "run":
            action.add_argument("--out", required=True,
                                help="the run folder (under <project folder>/pcbx_out/, or outside the project): the result and "
                                     "KiCad's fill go there")
            action.add_argument("--scope", default="supply", choices=("supply", "all"),
                                help="supply: the pins on supply and ground nets (default); all: every connected pin")


def add_parser(commands) -> argparse.ArgumentParser:
    """`commands`: the object `add_subparsers()` returned for pcbx's command line."""
    parser = commands.add_parser(COMMAND, help="inward fan-out (F3): the decision per package; pin, stub, via under the body")
    _arguments(parser.add_subparsers(dest="fanout_command", metavar="|".join(ACTIONS)))
    parser.set_defaults(run=run)
    return parser


def _input_errors() -> tuple:
    """What means 'the input cannot be used' (exit 2): no such project, a board that cannot be read, a bad folder."""
    from ..board import BoardError
    from ..project import ProjectError
    from .inward import FanoutError, SwitchOff
    return (ProjectError, BoardError, FanoutError, SwitchOff, FileNotFoundError, NotADirectoryError, PermissionError)


def _refs(args) -> List[str]:
    return [name.strip() for name in (getattr(args, "ref", "") or "").split(",") if name.strip()]


def _table(args) -> tuple:
    """`table` on the project's board -> (result, warnings, errors)."""
    from .. import classify, params
    from .. import rules as rules_module
    from ..project import Project
    from ..rules import currents
    from .decide import VERDICTS, allows_in_pad, table   # (from the module itself: the package's `decide` is the function)
    project = Project.open(args.project)
    classes = classify.classify_nets(project)
    rules = rules_module.derive(project, classes, currents.estimate(project, classes))
    board = project.board()
    context = params.Context(project=project, board=board, rules=rules, classes=classes)
    in_pad = allows_in_pad(rules, project=project) if getattr(args, "in_pad", None) is None else bool(args.in_pad)
    rows = table(board, rules, in_pad=in_pad, context=context, classes=classes, design=project.rules())
    warnings = []
    wanted = _refs(args)
    if wanted:
        known = {row["ref"] for row in rows}
        for name in wanted:
            if name not in known:
                warnings.append(f"{name}: not an IC of this board (the table has: {', '.join(sorted(known)) or 'none'})")
        rows = [row for row in rows if row["ref"] in wanted]
    counted = {verdict: sum(1 for row in rows if row["verdict"] == verdict) for verdict in VERDICTS}
    result = {"board": project.name, "profile": rules.get("profile"), "in_pad": in_pad, "footprints": len(rows),
              "verdicts": counted, "rows": rows,
              "parameters": [record.as_dict() for record in context.records() if record.key.startswith("fanout.")]}
    return result, warnings, []


def _out(project, text: str) -> Path:
    """The run folder of `run`, checked and NOT made here (the switch is asked first: off = exit 2, no folder): outside the
    project, or - B-332, as C-740 for `tune` - a folder UNDER <project folder>/pcbx_out/. That is where v1's five commands,
    `area` and `nudge` put a run by default and where the plugin puts every run; pcbx.kicad never takes a folder of that
    name for the context of the project it lies in (`_context_files`), so the board made there is no part of the
    project. The folder pcbx_out itself and anything else inside the project stay refused: pcbx never writes into a
    project (HR-OUT-01)."""
    from .. import kicad
    from .inward import FanoutError
    if not text:
        raise FanoutError("--out is missing: a run folder under <project folder>/pcbx_out/ or a folder outside the project")
    out = Path(text).resolve()
    home = Path(project.dir).resolve()
    runs = home / kicad.RUN_FOLDER_NAME
    if out == home or (home in out.parents and runs not in out.parents):
        raise FanoutError(f"--out {out} lies in the project's own folder: pcbx never writes into a project (HR-OUT-01) - give a "
                          f"run folder under {runs} or a folder outside the project")
    return out


def _run(args) -> tuple:
    """`run` on the project's board -> (result, warnings, errors)."""
    from .. import classify, improve, layerplan, params
    from .. import rules as rules_module
    from ..board import Board
    from ..designrules import Rules
    from ..project import Project
    from ..rules import currents
    from . import inward
    from .decide import allows_in_pad
    project = Project.open(args.project)
    out = _out(project, args.out)
    if not improve.on(inward.SWITCH):                     # asked BEFORE anything is written or filled: off = exit 2, no folder
        raise inward.SwitchOff(f"pcbx.fanout.inward is behind the switch {inward.SWITCH}: it is off "
                               f"(PCBX_TRY={inward.SWITCH} turns it on for a run)")
    out.mkdir(parents=True, exist_ok=True)
    classes = classify.classify_nets(project)
    amps = currents.estimate(project, classes)
    layer_plan = layerplan.plan(project, classes)
    rules = rules_module.derive(project, classes, amps, plan=layer_plan)
    board = project.board()                               # the board as it came: the copper is laid on it
    board.seed_uuids("pcbx fanout run")                   # (the same input gives the same bytes)
    # THE SITES ARE CHOSEN ON KICAD'S FILL OF THE BOARD (B-302's repair): what a via must not cut and has to land in - the
    # planes, the regions, the pours a pad hangs on - v1's router knows only where they are filled, and an input may come
    # without its fills. KiCad fills a copy (hidden), the fan-out is made there, and its copper is laid again on `board`
    came = Board.load(inward.filled_copy(project, out))
    design = Rules(came, project.pro, project.dru)
    context = params.Context(project=project, board=came, rules=rules, classes=classes, layer_plan=layer_plan)
    in_pad = allows_in_pad(rules, project=project) if getattr(args, "in_pad", None) is None else bool(args.in_pad)
    reach = None
    if improve.on("V2-POWER-REGIONS"):                    # F2 is on: a supply pin's via stands where its region can come (D-017)
        from .. import power
        reach = power.Reach(came, power.layers(project, classes, amps), rules, design, context=context)
    nudge = None
    if inward.nudge_on():                                 # B-501 (V2-NUDGE-FANOUT): a pin a two-pad part stopped asks for room.
        nudge = inward.nudge_with(came, design, classes=classes, in_pad=in_pad, project=project, layer_plan=layer_plan,
                                  context=context)        # The model stands on the filled copy, where the fan-out is made
    result = inward.fan_out_board(came, rules, design, classes=classes, layer_plan=layer_plan, scope=args.scope,
                                  refs=_refs(args) or None, reach=reach, in_pad=in_pad, context=context, nudge=nudge)
    inward.lay_again(board, result)                       # (the parts a nudge moved are moved on `board` too, then the copper)
    if nudge is not None and nudge.get("said"):
        result["nudge_said"] = nudge["said"]
    result = {"board": project.name, "profile": rules.get("profile"), "in_pad": in_pad, "scope": args.scope,
              "reach": "pcbx.power.Reach" if reach is not None else None, **result}
    result["judge"] = inward.judge(project, board, out, result)
    # KICAD DECIDES: a served pin whose via stands, on KiCad's own fill, on copper that nothing joins to its plane loses
    # its copper again (the sites are chosen on v1's estimate of the fill; where the two differ the fill is right), and
    # the board is judged once more - the pin is `unserved` with that reason and named in `taken_back`
    reached = result["judge"].get("reaches") or {}
    cut = list(reached.get("cut_off") or [])
    # B-310 (a), the CHECKER's 13-board measure of B-308: A PIN THAT WAS TRIED ALONE (`pin_by_pin`: a ball of an array, a
    # supply pin of a package the table sends outward) keeps its via only where it REACHES. Its plane is on this board
    # and the via touches no copper of it: no region comes to such a via by itself, the pin leaves outward as it would
    # have without the try. (The vias of a table pattern stay: F2 shapes the regions from them, `pcbx power follow`.)
    alone = {part["ref"] for part in result["parts"] if part.get("pin_by_pin")}
    beside = [name for ref, row in sorted((reached.get("parts") or {}).items()) if ref in alone
              for name in row.get("plane_elsewhere") or []]
    result["taken_back"] = []
    taken_why = {}
    for names, why in ((cut, CUT_OFF), (beside, ELSEWHERE)):
        names = [name for name in names if name not in taken_why]
        if names:
            lost = inward.take_back(board, result, names, why)
            taken_why.update({name: why for name in lost})
            result["taken_back"] += lost
    if result["taken_back"]:
        result["judge"] = inward.judge(project, board, out, result)
    result["parameters"] = [record.as_dict() for record in context.records() if record.key.startswith("fanout.")]
    warnings = []
    for part in result["parts"]:
        if part["unserved"]:
            warnings.append(f"{part['ref']}: {len(part['unserved'])} of {part['pins']} pins found no site under the body "
                            f"({part['verdict']}): they fall to v1's escape outward")
        for entry in part["short"]:
            warnings.append(f"{entry['pad']} ({entry['net']}): {entry['amps']:g} A ask for {entry['vias_needed']} vias, "
                            f"{entry['vias_laid']} fit on the pin's axis")
        for entry in part.get("exposed") or []:           # an exposed pad: its own vias are its pins' way to the plane
            failed = entry.get("first_failed") or {}
            if not entry["vias"] and not entry.get("own_holes"):      # (plated holes of the footprint's own carry it: B-308)
                warnings.append(f"{entry['pad']} ({entry['net']}): the exposed pad got no via "
                                f"({failed.get('test', 'no site')} by {failed.get('by', 'nothing named')}): the pins of its net "
                                f"are not run into it and leave outward")
            elif entry["vias"] < entry["vias_needed"]:
                warnings.append(f"{entry['pad']} ({entry['net']}): its current asks for {entry['vias_needed']} vias, "
                                f"{entry['vias']} fit in the pad")
    for name in result["taken_back"]:
        warnings.append(f"{name}: its via was taken back - {taken_why[name]}; the pin leaves outward")
    for row in result.get("nudged") or []:                # B-501: what moved for which pin - and what did not, with its reason
        if row["served"]:
            warnings.append(f"{row['pad']} ({row['net']}): {row['part']} was moved for it - {row['why']}")
        else:
            warnings.append(f"{row['pad']} ({row['net']}): pad {row['by']} stands in its way and "
                            f"{row['part'] or 'its part'} was not moved - {row['why']}")
    measured = result["judge"].get("reaches") or {}       # on KiCad's fill: which served pin stands on copper of its net
    for ref, row in sorted((measured.get("parts") or {}).items()):
        away = set(row.get("plane_elsewhere") or [])
        bare = [name for name in row["missing"] if name not in set(row.get("cut_off") or []) and name not in away]
        if bare:
            warnings.append(f"{ref}: {len(bare)} of {row['asked']} served pins have a via that touches no copper of "
                            f"their net yet ({', '.join(bare[:6])}{' ...' if len(bare) > 6 else ''}): a rail "
                            f"that is a region comes to its vias when F2 shapes it from them (`pcbx power follow`)")
        if away:
            said = sorted(away, key=inward._pad_key)
            warnings.append(f"{ref}: {len(said)} of {row['asked']} served pins have a via that touches no copper of their "
                            f"net, whose plane lies elsewhere on this board ({', '.join(said[:6])}{' ...' if len(said) > 6 else ''}): "
                            f"the router has to join them, or F2 where the region is its own (`pcbx power follow`)")
        if row["outside_the_body"]:
            warnings.append(f"{ref}: a via of {', '.join(row['outside_the_body'][:6])} does not stand under the body")
    errors = []
    said = []
    new = result["judge"].get("errors_new") or {}
    if new:
        said.append("KiCad's DRC finds errors on the result that the project's own board does not have: "
                    + ", ".join(f"{name} ({count})" for name, count in sorted(new.items())))
    cut = list(measured.get("cut_off") or [])             # B-302's repair: a served pin on fill that is not its plane is no result
    if cut:
        said.append(f"{len(cut)} served pin(s) stand on copper that nothing joins to their plane - cut off by the clearance "
                    f"holes round their via ({', '.join(cut[:8])}{' ...' if len(cut) > 8 else ''})")
    more = result["judge"].get("more_open") or {}
    if more:
        said.append("KiCad counts more open connections than on the project's own board on "
                    + ", ".join(f"{net} ({was} -> {now})" for net, (was, now) in sorted(more.items())))
    if said:
        errors.append(envelope.error("open", "; ".join(said)))
    return result, warnings, errors


def run(args) -> int:
    action = getattr(args, "fanout_command", None)
    command = f"{COMMAND} {action}" if action else COMMAND
    if action not in ACTIONS:
        return envelope.emit(command, errors=[envelope.error("usage", USAGE)])
    try:
        result, warnings, errors = _table(args) if action == "table" else _run(args)
        return envelope.emit(command, result=result, warnings=warnings, errors=errors)
    except _input_errors() as error:                      # the input cannot be used: said in one line, exit 2
        return envelope.emit(command, errors=[envelope.error("input", str(error))])
    except Exception as error:                            # a bug: the traceback to stderr, ONE document on stdout, exit 4
        traceback.print_exc(file=sys.stderr)
        return envelope.emit(command, errors=[envelope.error("bug", f"{type(error).__name__}: {error}")])


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m pcbx.fanout", description="pcbx inward fan-out (F3)")
    _arguments(parser.add_subparsers(dest="fanout_command", metavar="|".join(ACTIONS)))
    return run(parser.parse_args(argv))
