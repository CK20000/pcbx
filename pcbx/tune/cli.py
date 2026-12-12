"""
pcbx.tune.cli - the commands of the length tuning (swarm/INTERFACES.md B.4).

    pcbx tune groups <project>                       F4-1: the high-speed groups of the board, each tolerance by
                                                     calculation with its reason; and `account` (C-742) - where
                                                     every net of the groups stands on the board AS ROUTED: its
                                                     length, inside or outside its tolerance and by how many mm
                                                     (pcbx.tune.standing; nothing is changed, no rule is written)
    pcbx tune rules <project> --out <folder>         ... and the length and skew rules, written into a COPY of the
                                                     project under <folder> (the project itself is never written).
                                                     A clocked bus is held against its clock: where the clock is
                                                     routed, its rules stand round the clock's length on THIS board
                                                     (`clocks`) - write them again when the clock is moved (B-414)
    pcbx tune run <project> --out <folder>           F4-2: the shorter nets of every group are lengthened by meanders
                  [--keep-partial] [--locked]        on the project's board as it is routed; the result goes under
                                                     <folder> and KiCad's DRC judges it with the groups' rules. THE
                                                     TUNED BOARD is <folder>/candidate/<stem>.kicad_pcb (`tuned`):
                                                     the same project gives the same file, byte for byte (the ids
                                                     of the new pieces come from the board's seeded sequence).
                                                     KiCad judges a copy it fills itself (<folder>/judge,
                                                     `judge.board`) - that copy has KiCad's own random ids.
                                                     --locked: locked tracks of the groups' nets may be bent too (a
                                                     board pcbx routed has its critical nets locked). A group with
                                                     a net that is not routed through is not tuned, and said
    pcbx tune length <project> [--nets a,b]          F4-3: the length of the nets as KiCad 9's DRC counts it;
                     [--kicad --out <folder>]        with --kicad KiCad itself is asked on a copy and both are shown
    python -m pcbx.tune ...                          the same commands without pcbx's command line

--out IS A RUN FOLDER: a folder outside the project or - C-740 - one UNDER <project folder>/pcbx_out/, where v1's five
commands, `area` and `nudge` put a run by default and the plugin puts every run. The folder pcbx_out itself and
anything else inside the project are refused (exit 2): pcbx never writes into a project (HR-OUT-01).

    add_parser(commands)     adds `tune` to the sub-commands of pcbx's command line (the hook of pcbx/cli.py, C-007)
    run(args) -> int         runs the command; exactly ONE JSON document on stdout (pcbx.envelope)

`length` says: `lengths` {net: the net's whole account (pcbx.tune.length)}, `total_mm` {net: mm}; with --kicad also
`kicad` {net: mm as KiCad's DRC counts it}, `asked`, `answered`, `not_answered` [{net, why}] and `differs`.
`groups`, `rules` and `run` name in a warning every group that has no rule because a pad of its nets carries a
pad-to-die length no package has (the group's `not_measurable`, B-414): it is neither written nor tuned nor judged.

Exit codes (pcbx.envelope): 0 done; 1 `open` - `length --kicad`: a length of pcbx differs from KiCad's by more than
0.001 mm; `run`: a net is still missing length, a net stands more than its tolerance above the base of its group (a
meander only adds length), KiCad finds a length or skew violation of the groups' rules, an
error or an open connection the untuned board does not have (B-417: MORE of a type whose count KiCad does not repeat
on one saved file - `invalid_outline` on an outline that came not closed - is a warning and
`judge.errors_not_theirs`, no error of the tuning); 2 the input or the command line cannot be used (also:
the switch V2-LENGTH-TUNE is off for `rules` and `run`); 4 an internal error.
"""
from __future__ import annotations

import argparse
import sys
import traceback
from pathlib import Path
from typing import List, Optional

from .. import envelope

COMMAND = "tune"
ACTIONS = ("groups", "rules", "run", "length")
USAGE = ("pcbx tune groups <project> | rules <project> --out <folder> | run <project> --out <folder> [--keep-partial] [--locked] | "
         "length <project> [--nets a,b] [--kicad --out <folder>]")
EQUAL_MM = 0.001


def _arguments(actions) -> None:
    found = actions.add_parser("groups", help="the high-speed groups of the board, each tolerance by calculation")
    found.add_argument("project", help="a .kicad_pro or .kicad_pcb file, or the folder of one project")
    written = actions.add_parser("rules", help="the length and skew rules of the groups, written into a copy of the project")
    written.add_argument("project", help="a .kicad_pro or .kicad_pcb file, or the folder of one project")
    written.add_argument("--out", required=True,
                         help="the run folder (under <project folder>/pcbx_out/, or outside the project): the copy with the rules")
    tuned = actions.add_parser("run", help="lengthen the shorter nets of every group by meanders; KiCad judges the result")
    tuned.add_argument("project", help="a .kicad_pro or .kicad_pcb file, or the folder of one project (its board as routed)")
    tuned.add_argument("--out", required=True,
                       help="the run folder (under <project folder>/pcbx_out/, or outside the project): the tuned board, KiCad's verdict")
    tuned.add_argument("--keep-partial", action="store_true", help="a net that does not get there keeps the bumps it got")
    tuned.add_argument("--locked", action="store_true",
                       help="locked tracks of the groups' nets may be bent too (a board pcbx routed has its critical nets locked)")
    measured = actions.add_parser("length", help="the length of the nets as KiCad 9's DRC counts it")
    measured.add_argument("project", help="a .kicad_pro or .kicad_pcb file, or the folder of one project")
    measured.add_argument("--nets", default="", help="only these nets, comma separated (default: every net with a track)")
    measured.add_argument("--kicad", action="store_true", help="ask KiCad itself on a copy (needs --out) and show both")
    measured.add_argument("--out", default="",
                          help="the run folder (under <project folder>/pcbx_out/, or outside the project) for the copy KiCad judges")


def add_parser(commands) -> argparse.ArgumentParser:
    """`commands`: the object `add_subparsers()` returned for pcbx's command line."""
    parser = commands.add_parser(COMMAND, help="length tuning (F4): groups, tolerances, rules, lengths")
    _arguments(parser.add_subparsers(dest="tune_command", metavar="|".join(ACTIONS)))
    parser.set_defaults(run=run)
    return parser


def _input_errors() -> tuple:
    from ..board import BoardError
    from ..project import ProjectError
    from .groups import SwitchOff, TuneError
    return (ProjectError, BoardError, TuneError, SwitchOff, FileNotFoundError, NotADirectoryError, PermissionError)


def _out(project, text: str) -> Path:
    """The run folder of a command that writes (`rules`, `run`, `length --kicad`): outside the project, or - C-740 - a
    folder UNDER <project folder>/pcbx_out/. That is where v1's five commands, `area` and `nudge` put a run by default
    and where the plugin puts every run; pcbx.kicad never takes a folder of that name for the context of the project
    it lies in (`_context_files`), so a copy made there is no part of the project. The folder pcbx_out itself and
    anything else inside the project stay refused: pcbx never writes into a project (HR-OUT-01)."""
    from .. import kicad
    from .groups import TuneError
    if not text:
        raise TuneError("--out is missing: a run folder under <project folder>/pcbx_out/ or a folder outside the project")
    out = Path(text).resolve()
    home = Path(project.dir).resolve()
    runs = home / kicad.RUN_FOLDER_NAME
    if out == home or (home in out.parents and runs not in out.parents):
        raise TuneError(f"--out {out} lies in the project's own folder: pcbx never writes into a project (HR-OUT-01) - give a "
                        f"run folder under {runs} or a folder outside the project")
    out.mkdir(parents=True, exist_ok=True)
    return out


def _setup(project) -> dict:
    """What every command needs of a project: its board, v1's rules.json and layer plan, the groups."""
    from .. import classify, layerplan, params
    from .. import rules as rules_module
    from ..rules import currents
    from .groups import groups as find_groups            # (the module's own name: the package's `groups` is this function)
    classes = classify.classify_nets(project)
    amps = currents.estimate(project, classes)
    layer_plan = layerplan.plan(project, classes)
    rules = rules_module.derive(project, classes, amps, plan=layer_plan)
    board = project.board()
    context = params.Context(project=project, board=board, rules=rules, classes=classes, layer_plan=layer_plan)
    unnamed: list = []                                    # what looks like a pair and has no interface: no group, but said
    found = find_groups(project, classes, rules, board=board, context=context, unnamed=unnamed)
    return {"board": board, "rules": rules, "classes": classes, "layer_plan": layer_plan, "context": context, "found": found,
            "unnamed": unnamed}


def _parameters(context) -> list:
    return [record.as_dict() for record in context.records() if record.key.startswith("tune.")]


def _unnamed_said(unnamed) -> list:
    """A warning for every pair that is no group; a leg of a lane cut by series parts names the lane's other legs
    (B-404: pcbx.tune.groups `_lane`)."""
    said = []
    for entry in unnamed:
        lane = entry.get("lane")
        leg = "" if not lane else (" (one leg of a lane: it goes on behind " + ", ".join(lane["cut_by"]) + " as "
                                   + "; ".join(f"{first} / {second}" for first, second in lane["other_legs"]) + ")")
        said.append(f"{' / '.join(entry['nets'])}: two nets that differ by their polarity alone{leg}, but nothing names their "
                    f"interface - no group, no rule (name it in the board's knowledge file to make it one)")
    return said


def _not_measurable_said(found) -> list:
    """A warning for every group that has no rule because a pad of its nets carries a pad-to-die length no package has
    (B-414; pcbx.tune.groups: A PAD-TO-DIE LENGTH NO PACKAGE HAS). Such a group is found and is neither written as a
    rule nor tuned nor judged: `groups`, `rules` and `run` each say so - never a silent pass."""
    return [f"{group['id']}: no rule and not tuned - {group['not_measurable']} is a pad-to-die length no package has; KiCad adds "
            f"it into the net's length, so no length of this group is a length (mend the figure in the board file and the group "
            f"is matched again)" for group in found if group.get("not_measurable")]


def _groups(project) -> tuple:
    setup = _setup(project)
    return setup["found"], _parameters(setup["context"]), setup["unnamed"]


def _standing(project, found) -> dict:
    """C-742 - where every net of the groups stands on the project's board AS IT IS ROUTED: each net's length as `pcbx
    tune length` counts it (KiCad's own count, F4-3) and, group by group, what is inside, short or long and by how
    many mm - a clocked bus against its clock (B-414), a leg of a lane by the sum over its lane (B-418). The ONE
    arithmetic the route's step reads its published board by (pcbx.tune.standing). The board is read; nothing is
    changed and no rule is written."""
    from .length import height_counts
    from .standing import of_board
    return of_board(project.board(), found, height_counts(project))


def _tune(project, args) -> tuple:
    """`run`: meanders on the project's board as it is routed, judged by KiCad -> (result, warnings, errors)."""
    from . import judge, meander
    out = _out(project, args.out)
    setup = _setup(project)
    board = setup["board"]
    board.seed_uuids("pcbx tune run")                     # the same input gives the same file (INTERFACES 0, B.7 R4)
    # B-402: a net with an open connection has no length to match - its groups are not tuned, and said; with --locked
    # every straight track of the groups' nets may be bent, locked or not (the pieces are laid locked again)
    from ..route.connectivity import Connectivity
    skip = {net: f"{count} of its connections are open - a net that is not routed through has no length to match"
            for net, count in Connectivity(board).by_net().items() if count}
    in_groups = {net for group in setup["found"] for net in group["nets"]}
    may_bend = ({track.uuid for track in board.tracks if track.net in in_groups} if getattr(args, "locked", False) else None)
    from .length import height_counts                       # the project's own word: do its vias count in a length?
    result = meander.tune(board, setup["found"], setup["rules"], project.rules(), keep_partial=bool(args.keep_partial),
                          context=setup["context"], may_bend=may_bend, skip=skip, use_height=height_counts(project))
    judged = judge.judge(project, board, out, setup["found"])
    warnings = _unnamed_said(setup["unnamed"]) + _not_measurable_said(setup["found"])
    warnings += [f"{group['id']}: not tuned - {group['not_tuned']}" for group in result["groups"] if group.get("not_tuned")]
    warnings += [f"{group['id']}: keeps what it had - {group['kept']}" for group in result["groups"] if group.get("kept")]
    over = [row for group in result["groups"] if group.get("compared") != "base" for row in group["nets"] if row["state"] == "over"]
    if over:
        warnings.append(f"{len(over)} net(s) are longer than their window allows, the first: {over[0]['net']} by "
                        f"{over[0]['over_mm']:g} mm - a meander only adds length")
    # B-414: what was laid on the base of a group that is held against it (a net stood more than the tolerance above it)
    warnings += [f"{group['id']}: {group['base_added_mm']:g} mm were laid on its base {group['target_net']} - a net of the group "
                 f"stood more than the tolerance above it" for group in result["groups"] if group.get("base_added_mm")]
    errors = []
    missing = [(group["id"], row) for group in result["groups"] for row in group["nets"] if row["state"] == "missing"]
    if missing:
        name, row = missing[0]
        errors.append(envelope.error("open", f"{len(missing)} net(s) still miss length, the first: {row['net']} of {name} lacks "
                                             f"{row['missing_mm']:g} mm - {row['reason']}"))
    above = [(group["id"], row) for group in result["groups"] if group.get("compared") == "base"
             for row in group["nets"] if row["state"] == "over"]
    if above:                                             # B-414: a net above its base is outside its group - never a silent pass
        name, row = above[0]
        errors.append(envelope.error("open", f"{len(above)} net(s) stand more than the tolerance above the base of their group, the "
                                             f"first: {row['net']} of {name} by {row['over_mm']:g} mm - {row['reason']}"))
    if judged["length_violations"] or judged["skew_violations"]:
        errors.append(envelope.error("open", f"KiCad's DRC finds {judged['length_violations']} length and {judged['skew_violations']} "
                                             f"skew violation(s) of the groups' rules on the tuned board, the first: {judged['said'][0]['text']}"))
    new = judged.get("errors_new") or {}
    theirs = {name: count for name, count in new.items() if name not in (judge.LENGTH, judge.SKEW)}
    if theirs:
        errors.append(envelope.error("open", "KiCad's DRC finds errors on the tuned board that the untuned board does not have: "
                                     + ", ".join(f"{name} ({count})" for name, count in sorted(theirs.items()))))
    not_theirs = judged.get("errors_not_theirs") or {}
    if not_theirs:                                        # B-417: said, and not held against the tuning (pcbx.tune.judge)
        warnings.append("KiCad's DRC counts more on the tuned board of a type that no copper decides and whose count it does "
                        "not repeat on one saved file - the board came with such errors, not held against the tuning: "
                        + ", ".join(f"{name} ({count})" for name, count in sorted(not_theirs.items())))
    if judged.get("unconnected_before") is not None and judged["unconnected"] > judged["unconnected_before"]:
        errors.append(envelope.error("open", f"{judged['unconnected']} open connection(s) on the tuned board, "
                                             f"{judged['unconnected_before']} before the tuning"))
    # `tuned`: THE BOARD THAT IS PUBLISHED - pcbx's own bytes, saved by the judge before KiCad fills a copy of its own
    # for the DRC (`judge.board`: KiCad gives a footprint's properties random ids when it writes that copy)
    published = out / "candidate" / f"{project.name}.kicad_pcb"
    result = {"board": project.name, "tuned": str(published) if published.is_file() else judged["board"], **result,
              "judge": judged, "found": setup["found"], "unnamed": setup["unnamed"],
              "parameters": _parameters(setup["context"])}
    return result, warnings, errors


def _work(action: str, args) -> tuple:
    """-> (result, warnings, errors)"""
    from ..project import Project
    project = Project.open(args.project)
    if action == "run":
        return _tune(project, args)
    if action == "groups":
        found, parameters, unnamed = _groups(project)
        # C-742: `account` is an ADDED part of the document - every key that stood stands as it was
        return {"board": project.name, "groups": found, "with_rule": sum(1 for group in found if group["rule"]),
                "unnamed": unnamed, "parameters": parameters,
                "account": _standing(project, found)}, _unnamed_said(unnamed) + _not_measurable_said(found), []
    if action == "rules":
        from .groups import clocks_of, write_rules
        from .length import height_counts
        out = _out(project, args.out)
        setup = _setup(project)
        found, parameters, unnamed = setup["found"], _parameters(setup["context"]), setup["unnamed"]
        copy = project.copy_to(out / "work")
        # B-414: a group that is held against its base is written round the base's ROUTED length on this board - the
        # window of the others and the base's own rule; a base that is not routed through gets the skew of twice the
        # tolerance (pcbx.tune.groups: THE FORM OF ITS RULE)
        clocks = clocks_of(setup["board"], found, height_counts(project))
        done = write_rules(copy, found, allow_any_folder=True, **({"clocks": clocks} if clocks else {}))      # the copy this command just made
        warnings = ([f"{entry['id']}: {entry['why']}" for entry in done["skipped"]] + _unnamed_said(unnamed)
                    + _not_measurable_said(found))
        return {"board": project.name, "project": str(copy.dir), **done,
                "clocks": {net: round(length, 4) for net, length in sorted(clocks.items())}, "groups": found, "unnamed": unnamed,
                "parameters": parameters}, warnings, []
    from . import judge
    from .length import height_counts, lengths as lengths_of
    board = project.board()
    use_height = height_counts(project)
    wanted = [name.strip() for name in (args.nets or "").split(",") if name.strip()] or None
    found = lengths_of(board, wanted, use_height)
    # `total_mm`: every net's length as ONE number - what a measure or a script compares with KiCad's (the harness of
    # the feature tests reads it: bench/features `lengths_key`); `lengths` has each net's whole account
    result = {"board": project.name, "use_height": use_height, "nets": len(found), "lengths": found,
              "total_mm": {net: row["total_mm"] for net, row in found.items()}}
    errors = []
    warnings: List[str] = []
    if args.kicad:
        silent: List[dict] = []                              # (B-403: never silently fewer answers than nets)
        said = judge.kicad_lengths(project, sorted(found), _out(project, args.out), silent=silent)
        differs = [{"net": net, "pcbx_mm": found[net]["total_mm"], "kicad_mm": said[net]}
                   for net in sorted(said) if abs(found[net]["total_mm"] - said[net]) > EQUAL_MM]
        result.update(kicad=said, asked=len(found), answered=len(said), not_answered=silent, differs=differs)
        if silent:
            warnings.append(f"KiCad printed no length for {len(silent)} of {len(found)} nets, the first: {silent[0]['net']} - "
                            f"{silent[0]['why']}")
        if differs:
            errors.append(envelope.error("open", f"{len(differs)} of {len(said)} lengths differ from KiCad's by more than {EQUAL_MM:g} mm, "
                                                 f"the first: {differs[0]['net']} {differs[0]['pcbx_mm']:g} against {differs[0]['kicad_mm']:g} mm"))
    return result, warnings, errors


def run(args) -> int:
    action = getattr(args, "tune_command", None)
    command = f"{COMMAND} {action}" if action else COMMAND
    if action not in ACTIONS:
        return envelope.emit(command, errors=[envelope.error("usage", USAGE)])
    try:
        result, warnings, errors = _work(action, args)
        return envelope.emit(command, result=result, warnings=warnings, errors=errors)
    except _input_errors() as error:                      # the input cannot be used: said in one line, exit 2
        return envelope.emit(command, errors=[envelope.error("input", str(error))])
    except Exception as error:                            # a bug: the traceback to stderr, ONE document on stdout, exit 4
        traceback.print_exc(file=sys.stderr)
        return envelope.emit(command, errors=[envelope.error("bug", f"{type(error).__name__}: {error}")])


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m pcbx.tune", description="pcbx length tuning (F4)")
    _arguments(parser.add_subparsers(dest="tune_command", metavar="|".join(ACTIONS)))
    return run(parser.parse_args(argv))
