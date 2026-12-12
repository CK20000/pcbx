"""
pcbx.nudge.cli - the command `pcbx nudge ...` (v2, F5; behind the switch V2-NUDGE). It prints ONE JSON document on
stdout - the envelope of swarm/INTERFACES.md section 0 - and nothing else there.

    pcbx nudge open <project> --net NET [--net NET ...] [--out DIR] [--time-limit S] [--no-drc]

        PATH FIRST, SPACE SECOND for the named nets: they are routed on the board as it stands; where a connection
        stays open at a cut that is too narrow, the smallest legal move of a two-pad part that bounds the cut opens
        it (pcbx.nudge.widen) and the nets are routed again (pcbx.nudge.path). The command nudges AND routes: its
        result is a board on which KiCad counts fewer open connections of those nets - or the list of what was
        tried and why nothing could give way.

<project> is the .kicad_pro (or the .kicad_pcb, the root .kicad_sch, or the project folder). The project is never
written: the command writes its run folder alone (--out, default <project folder>/pcbx_out/nudge_open/):

    <stem>.kicad_pcb       the board with the copper of the named nets and the parts where the nudges left them, the
                           project beside it
    nudge_open.json        the result (what the document on stdout holds) with the log lines and the seconds
    nudge_open.drc_before.json, nudge_open.drc_after.json     KiCad's own DRC reports of the input and of the result
    classes.json, currents.yaml, layer_plan.json, rules.json; work/

`result`: {nets, state: routed | open, connections, routed, open_before, open_after, gained, moves: [{what, id, how,
from, to, mm, why}], nudges, open: [the connections still open, each with its cut], tried, rounds, notes, board, out,
files, input_sha256, board_sha256, drc}.

Exit codes (pcbx.envelope's table): 0 every connection of the named nets is routed and KiCad's DRC adds no error;
1 - `open` - a connection is still open (the result is there, `open` and `tried` say why); 2 the input cannot be
used (also when the switch is off); 3 - `refused` - KiCad's DRC names an error on the result that the input does not
have; 4 internal error; 5 the board has no closed outline.

pcbx.cli finds this module by add_parser(commands) and run(args) -> exit code (the group `nudge`).
"""
from __future__ import annotations

import argparse
import sys
import traceback
from pathlib import Path
from typing import List, Optional

from .. import envelope, improve
from ..area.model import AreaError
from ..area.runfolder import drc_compare, run_folder
from . import SWITCH, NudgeError

NAME = "nudge_open"               # the name of the command's record and reports in its run folder


def add_parser(commands) -> None:
    """Hang the group `nudge` into the parser of `pcbx` (called by pcbx.cli)."""
    group = commands.add_parser("nudge", help="the smallest move that opens a path (v2)")
    kinds = group.add_subparsers(dest="nudge_command", required=True, metavar="open")
    one = kinds.add_parser("open", help="route the named nets and nudge where a cut is too narrow: a new board in the run folder")
    one.add_argument("project", metavar="<project.kicad_pro>",
                     help="the .kicad_pro (or the .kicad_pcb, the root .kicad_sch, or the project folder)")
    one.add_argument("--net", action="append", required=True, dest="nets", metavar="NET",
                     help="a net whose open connections are to be routed (may be given more than once)")
    one.add_argument("--out", default=None, metavar="DIR",
                     help="the run folder (default: <project folder>/pcbx_out/nudge_open/; never the project folder)")
    one.add_argument("--time-limit", type=float, default=None, metavar="S", dest="time_limit",
                     help="seconds the routing and the nudges may take")
    one.add_argument("--no-drc", action="store_true", dest="no_drc",
                     help="do not ask KiCad's DRC about the result (and about the input, to compare)")


def _open(args):
    """-> (result, warnings, errors) of `pcbx nudge open`."""
    from .. import classify, kicad, layerplan
    from ..area import place as place_module
    from ..project import Project
    from ..run import NoOutline, need_outline, sha256_of, write_json
    from . import path as path_module

    project = Project.open(args.project)
    try:
        kicad.find()
    except kicad.KiCadError as error:
        return None, [], [envelope.error("input", str(error))]
    try:
        need_outline(project.board())
    except NoOutline as error:
        return None, [], [envelope.error("no_outline", str(error))]
    known = set(project.board().net_pads())
    missing = [net for net in args.nets if net not in known]
    if missing:
        raise NudgeError(f"the board {project.name} has no net {', '.join(missing)}")
    out = run_folder(project, args.out, NAME, f"{NAME}.json")
    input_sha256 = sha256_of(project.pcb_path)
    lines: List[str] = []
    try:
        work = project.copy_to(out / "work")
        ready = place_module.prepare(work)             # classes, currents, layer plan, rules - pcbx's rules in the copy
        files = ready.write(out)
        opened = path_module.open_path(ready.project, args.nets, work_dir=out / "work" / kicad.RUN_FOLDER_NAME / "nudge",
                                       classes=ready.classes, rules=ready.rules, layer_plan=ready.layer_plan,
                                       time_limit_s=args.time_limit, log=lines.append)
        copied = kicad.copy_project_context(work.dir, out, work.name)
        files.extend(path.resolve().relative_to(out.resolve()).as_posix() for path in copied)
        board_path = opened.save(out / f"{project.name}.kicad_pcb")
        files.append(board_path.name)
    except (AreaError, NudgeError):
        raise
    except (classify.ClassifyError, layerplan.LayerPlanError) as error:      # they speak of the project's own content
        return None, [], [envelope.error("input", f"{type(error).__name__}: {error}")]
    except ValueError as error:                    # BoardError, PlaceError, RulesError of the engine: not the input
        raise RuntimeError(f"{type(error).__name__}: {error}") from error
    data = opened.as_dict()
    if args.no_drc:
        asked = {"asked": False, "why": "--no-drc"}
    else:
        try:
            asked = drc_compare(out, NAME, project.pcb_path, board_path)
            files.extend(asked["reports"])
        except Exception as error:                 # KiCad's DRC could not be run: said - the board stands as written
            traceback.print_exc(file=sys.stderr)
            asked = {"asked": True, "ok": None, "error": f"{type(error).__name__}: {str(error)[:300]}"}
    warnings: List[str] = list(data["notes"])
    errors: List[dict] = []
    if sha256_of(project.pcb_path) != input_sha256:
        errors.append(envelope.error("bug", f"the input board {project.pcb_path.name} changed during the run (HR-OUT-01)"))
    if opened.open_after:
        errors.append(envelope.error("open", f"{opened.open_after} connections of {', '.join(args.nets)} are still open "
                                             f"({opened.open_before} before the nudges): `open` names each with its cut, "
                                             f"`tried` what was tried", nets=sorted({row["net"] for row in data["open"]})))
    if asked["asked"] and asked["ok"] is None:
        errors.append(envelope.error("bug", f"KiCad's DRC could not be asked about the result - {asked['error']}"))
    elif asked["asked"] and not asked["ok"]:
        added = ", ".join(f"{kind} {before} -> {after}" for kind, (before, after) in sorted(asked["added"].items()))
        errors.append(envelope.error("refused", f"KiCad's DRC names errors on the result that the input does not have: "
                                                f"{added}", added=asked["added"]))
    if opened.moves:
        warnings.append(f"{len(opened.moves)} parts were moved to open a path "
                        f"({', '.join(move['id'] for move in opened.moves[:8])}): `moves` names each with its reason")
    record = f"{NAME}.json"
    files.append(record)
    data.update({"board": board_path.name, "out": str(out), "files": sorted(files), "input_sha256": input_sha256,
                 "board_sha256": sha256_of(board_path), "drc": asked})
    write_json(Path(out) / record, dict(data, warnings=warnings, errors=errors, timing=opened.timing(), log=lines))
    return data, warnings, errors


def run(args) -> int:
    """Run `pcbx nudge ...` from its parsed arguments; prints the envelope, returns the exit code."""
    command = f"nudge {args.nudge_command}"
    if not improve.on(SWITCH):
        return envelope.emit(command, errors=[envelope.error(
            "input", f"the nudge is a change of v2 behind the switch {SWITCH}: it is neither kept nor tried "
                     f"(PCBX_TRY={SWITCH})", switch=SWITCH)])
    try:
        result, warnings, errors = _open(args)
    except (AreaError, NudgeError, OSError) as error:
        return envelope.emit(command, errors=[envelope.error("input", str(error))])
    except ValueError as error:                    # ProjectError, BoardError: the input cannot be used
        return envelope.emit(command, errors=[envelope.error("input", f"{type(error).__name__}: {error}")])
    except Exception as error:                     # a bug: the traceback goes to stderr, its last line into the document
        traceback.print_exc(file=sys.stderr)
        return envelope.emit(command, errors=[envelope.error("bug", f"{type(error).__name__}: {error}")])
    return envelope.emit(command, result=result, warnings=warnings, errors=errors)


def main(argv: Optional[List[str]] = None) -> int:
    """`python -m pcbx.nudge open <project> --net NET --out DIR`: the group on its own."""
    parser = argparse.ArgumentParser(prog="pcbx", description="pcbx nudge - the smallest move that opens a path (v2).")
    add_parser(parser.add_subparsers(dest="command", required=True, metavar="nudge"))
    return run(parser.parse_args(["nudge"] + list(sys.argv[1:] if argv is None else argv)))


__all__ = ["add_parser", "run", "main"]
