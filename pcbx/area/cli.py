"""
pcbx.area.cli - the commands `pcbx area ...` (v2, behind the switch V2-AREA). Each prints ONE JSON document on
stdout - the envelope of swarm/INTERFACES.md section 0 - and nothing else there; what goes wrong is in `errors`.

    pcbx area blocks <project>                       every footprint in one functional block and one sheet: the
                                                     lists the owner ticks (blocks, sheets, parts)
    pcbx area select <project> [--blocks a,b] [--sheets "/Power/,/f4/*"] [--refs C1,C2] [--symbols /s/u,..]
                               [--classes name]      the parts a selection names, whichever way it names them
    pcbx area define <project> --id ID --polygon "x,y x,y x,y" --layers F.Cu,B.Cu [the selection as above]
                               [--name TEXT] [--sides F,B] [--areas FILE]
                                                     make or replace one area in <stem>.pcbx_areas.json;
                                                     `result.guests` names the parts that stand in its polygon
                                                     without being its own (D-079, C-621: said BEFORE anything is
                                                     placed - [{"ref", "pads", "nets", "leaving"}], [] where none)
    pcbx area list <project> [--areas FILE]          the areas of the board: those of the JSON file and the rule
                                                     areas `pcbx:<id>` the board itself carries, with their faults;
                                                     `result.guests` {id: [...]} for the areas of the file that have any
    pcbx area place <project> --id ID [--out DIR] [--areas FILE] [--time-limit S] [--no-ways] [--no-drc]
                                                     place the parts of one area inside its polygon (task A-102,
                                                     switch V2-AREA-PLACE): a NEW board in the run folder
    pcbx area reserve <project> --id ID [--channel NAME --layer L --path "x,y x,y" (--for net,net | --tracks N
                                --class C | --width MM)] [--via-site "x,y" [--via-for NET | --via "d,drill[,clearance]"]]
                                [--why TEXT] [--drop NAME,..] [--clear] [--rules FILE] [--out DIR] [--areas FILE]
                                                     WHAT AN AREA KEEPS FREE FOR THE BOARD (task A-105, switch
                                                     V2-AREA-RESERVE; pcbx.area.reserve), written into the area file
                                                     BEFORE the area is placed and proven: a CHANNEL - a corridor on one
                                                     layer along --path, from edge to edge of the area, as wide as its
                                                     tracks need (the nets of --for, or --tracks of the class --class:
                                                     their widths and clearances from rules.json, each pitch on the
                                                     router's grid and one step more; or --width as it is given) - and a
                                                     VIA SITE, free on every layer (the via of --via-for's net, of the
                                                     class, or the largest of the board; or --via as it is given). The
                                                     placement keeps pads off them, the proof lays no copper there, the
                                                     board-level job may pass: `area join` names what went through
                                                     (`result.reserved`). rules.json: --rules FILE (one a run wrote), else
                                                     it is derived here in a working copy under --out (default
                                                     pcbx_out/area_reserve_<id>/; KiCad is needed for that alone).
                                                     --drop takes channels out by name, --clear everything
    pcbx area prove <project> --id ID [--out DIR] [--areas FILE] [--time-limit S] [--no-nudge] [--no-grow] [--no-drc]
                                                     prove one PLACED area (task A-103, switch V2-AREA-PROVE; it
                                                     needs pcbx.route.confined, V2-ROUTE-CONFINED): its connections
                                                     routed inside it, its exits on its edge - a NEW board in the
                                                     run folder (default pcbx_out/area_prove_<id>/), the area's
                                                     pins and proof in <stem>.pcbx_areas.json there,
                                                     area_<id>.prove.json; `result.pins` are the exits on the edge,
                                                     `result.exits_by_region` the nets that leave by a region of
                                                     their own (a conductor wider than the area's side: A-114).
                                                     Not all routed: parts are nudged (pcbx.nudge), then the area
                                                     GROWS by what is lacking, over free ground (`result.growth`;
                                                     `result.polygon` is the ground the proof holds for, and the
                                                     area file in the run folder carries it).
                                                     <project> is the project `area place` wrote
    pcbx area join <project> [--out DIR] [--areas FILE] [--before BOARD] [--time-limit S]
                                                     THE BOARD-LEVEL JOB between the proven areas (task A-104, switch
                                                     V2-AREA-JOIN; it needs pcbx.route.closure: V2-ROUTE-CLOSURE and
                                                     V2-ROUTE-CONFINED): v1's whole route stage under a closure. Every
                                                     area that is locked, sound and proven is a GIANT IC - its polygon
                                                     closed on its layers, its pins the exits, its copper locked; every
                                                     other area is open ground (`result.areas[].why_not`). The run
                                                     folder (default pcbx_out/area_join/) IS the stage's own - run.json,
                                                     log.txt, report.md, the board it published with its project - with
                                                     the area file and area_join.json beside them. <project> is the
                                                     project the last `area prove` wrote; --before: the board as it
                                                     came, before any area was placed or proven - the stage's judge
                                                     holds the result against it, and what was laid since is copper of
                                                     this run (default: the board itself)

<project> is the .kicad_pro (or the .kicad_pcb, the root .kicad_sch, or the project folder). Nothing here writes
the project: `define` writes the area file beside it (or the file named with --areas), nothing else; `place` writes
into its run folder alone (--out, default <project folder>/pcbx_out/area_place_<id>/ - never the project folder):

    <stem>.kicad_pcb                 the board with the parts of the area placed (KiCad's own code moved them), the
                                     project, the rules and the schematic beside it - a project KiCad opens
    <stem>.pcbx_areas.json           the areas, as they were read (the next step - the proof - reads them here)
    area_<id>.place.json             the result: what the document on stdout holds, and beside it the log lines and
                                     the seconds (a document on stdout carries no clock)
    area_<id>.drc_before.json, area_<id>.drc_after.json      KiCad's own DRC reports of the input and of the result
                                     (a silkscreen text that KiCad finds on a pad or on another part once its part is
                                     placed is HIDDEN in the board where the project counts that as an error - as
                                     `pcbx place` does, pcbx.place.silk; `result.silkscreen.hidden` names each. A
                                     thermal relief that KiCad finds STARVED on the placed board and not on the input
                                     is MENDED with copper as the full run mends it - a track KiCad counts as one more
                                     spoke, or one via into a piece of pour that hangs on the pad alone - and KiCad is
                                     asked once more: pcbx.area.reliefs, task A-113; `result.thermal_reliefs` names
                                     each, and the reports are those of the board that stands)
    classes.json, currents.yaml, layer_plan.json, rules.json   what the placement worked with (as `pcbx place` writes)
    work/                            the working copy of the project (the rules of pcbx in its project files)

`place` takes the area ID from the area file; where the file has none of that id, from the rule area `pcbx:<ID>` the
board carries, with the sheet or the component class of its placement source as the selection.

The command line of pcbx (pcbx.cli, BUILDER-C) finds this module by its two functions: add_parser(commands) and
run(args) -> exit code. `python -m pcbx.area ...` runs the same commands on their own.

Exit codes (pcbx.envelope's table, task C-007): 0 done; 2 the input cannot be used - error code `input`, the
message says why (also when the switch is off); 4 internal error - error code `bug`; 5 `place`: the board has no
closed outline - `no_outline`. `place` besides: 1 - error code `open`, the result is there - a part found no place
inside the area, a selected part keeps its place outside it, or a part stands where a hard rule of the placement is
broken; 3 - `refused` - KiCad's DRC names an error on the placed board that the input does not have (a starved
thermal relief only where it could not be mended: the error names the pad and why, `errors[].pads`). Parts over a
rule distance (the capacitor farther from its pin than the limit) are `warnings`, and `result.over_a_limit` names
each with its measure.
`prove`: 0 the area is proven and KiCad's DRC names no error the input does not have (proven on GROWN ground: a
warning says so, `result.growth` names the steps); 1 - `open` - not proven: `result.failing` names every open
connection and exit with its reason, its cut and what was tried for it (the nudges, the growth) - or, state
`waits_for_vias` (D-035), everything the proof lays is routed and pads of nets that live on a plane or a supply
region have no via yet: `result.waits` names the nets and the pads; 3 - `refused` - KiCad's DRC names an error on
the routed board that the input does not have, or THE GATE refuses copper the proof laid (A-116, D-063: the proof
asks pcbx.gate.judge once, about the board that passed the route and KiCad's DRC - `result.gate`; a break of a hard
rule on the proof's own copper is a failing row `refused_by_the_gate` that names its rule, the state is `not_proven`
and the area is not locked; the counts that need the whole board are named under `gate.put_off`, never silently).
`join`: 0 - joined: nothing is open, every pin of a giant IC is met, no giant IC changed and the stage's judge passed
the board; 1 - `open`: connections or pins are left (`result.nets_open`, `result.exits`; open_nets.csv in the run
folder has a row for every open connection); 3 - `refused`: the stage's judge refused the board and nothing is
published (`result.stage.gate`, REFUSED.md); 4 - `bug`: a giant IC holds something else than before the job, or
locked copper is gone or altered (`result.areas[].changed`, `result.copper`) - the board the stage published is set
aside in changed/ and is never a result.
"""
from __future__ import annotations

import argparse
import json
import sys
import traceback
from pathlib import Path
from typing import List, Optional

from .. import __version__, improve
from .model import (OWN_FLAGS, Area, AreaError, AreaSet, allow_in_own_rule_area, copper_on_the_ground, dumps,
                    from_rule_areas, natural_key, own_rule_area)
from . import judged, reliefs
from . import reserve as reserve_module
from .runfolder import run_folder

SWITCH = "V2-AREA"
PLACE_SWITCH = "V2-AREA-PLACE"                   # `area place` needs this one too (task A-102)
PROVE_SWITCH = "V2-AREA-PROVE"                   # `area prove` (task A-103)
JOIN_SWITCH = "V2-AREA-JOIN"                     # `area join` (task A-104)
RESERVE_SWITCH = reserve_module.SWITCH           # `area reserve` (task A-105): V2-AREA-RESERVE
SWITCHES_OF = {"place": (SWITCH, PLACE_SWITCH),  # command -> the switches it stands behind (default: SWITCH alone)
               "prove": (SWITCH, PROVE_SWITCH),
               "join": (SWITCH, JOIN_SWITCH),
               "reserve": (SWITCH, RESERVE_SWITCH)}
EXIT_OK, EXIT_INPUT, EXIT_BUG = 0, 2, 4          # the numbers of pcbx.run (v1): done, unusable input, internal error
EXIT_OF = {"open": 1, "input": 2, "usage": 2, "refused": 3, "bug": 4, "no_outline": 5}     # pcbx.envelope's table


class _Stop(Exception):
    """A command ends with an error of a code of its own (`no_outline`, `input`): the message is for the user."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def _emit(command: str, result=None, warnings=(), errors=()) -> int:
    """Print the one JSON document of a command and return its exit code: pcbx.envelope.emit (BUILDER-C, task
    C-007). In a build that has no pcbx.envelope yet the same document is printed here - the same keys in the same
    order, one line, the exit code of the first error."""
    try:
        from .. import envelope
    except ImportError:
        envelope = None
    if envelope is not None and hasattr(envelope, "emit"):
        return envelope.emit(command, result=result, warnings=warnings, errors=errors)
    errors = list(errors)
    exit_code = EXIT_OF.get(errors[0]["code"], EXIT_BUG) if errors else EXIT_OK
    document = {"ok": exit_code == EXIT_OK, "command": command, "version": __version__, "exit_code": exit_code,
                "result": result, "warnings": [str(text) for text in warnings], "errors": errors}
    sys.stdout.write(json.dumps(document, ensure_ascii=False, separators=(", ", ": ")) + "\n")
    sys.stdout.flush()
    return exit_code


def _names(text: Optional[str]) -> List[str]:
    return [name.strip() for name in (text or "").split(",") if name.strip()]


def _polygon(text: str) -> List[List[float]]:
    """'10,10 40,10 40,30' (blanks or ';' between the corners) or a JSON list [[x, y], ...]."""
    text = (text or "").strip()
    if text.startswith("["):
        try:
            return [[float(x), float(y)] for x, y in json.loads(text)]
        except (ValueError, TypeError) as error:
            raise AreaError(f"--polygon: not a JSON list of [x, y] pairs ({error})") from error
    corners = []
    for word in text.replace(";", " ").split():
        pieces = word.split(",")
        if len(pieces) != 2:
            raise AreaError(f"--polygon: '{word}' is not a corner 'x,y' in mm")
        try:
            corners.append([float(pieces[0]), float(pieces[1])])
        except ValueError as error:
            raise AreaError(f"--polygon: '{word}' is not a corner 'x,y' in mm") from error
    return corners


def add_parser(commands) -> None:
    """Hang the group `area` into the parser of `pcbx` (called by pcbx.cli)."""
    area = commands.add_parser("area", help="areas: the blocks and sheets to tick, selections, the areas of a board (v2)")
    kinds = area.add_subparsers(dest="area_command", required=True,
                                metavar="blocks|select|define|reserve|list|place|prove|join")

    def project(sub):
        sub.add_argument("project", metavar="<project.kicad_pro>",
                         help="the .kicad_pro (or the .kicad_pcb, the root .kicad_sch, or the project folder)")

    def selection(sub):
        sub.add_argument("--blocks", default="", metavar="a,b", help="block ids of `pcbx area blocks`")
        sub.add_argument("--sheets", default="", metavar="a,b", help="sheet names ('/Power/'; '/f4/*' with the sheets below)")
        sub.add_argument("--refs", default="", metavar="a,b", help="references, part keys ('R1#2') or uuid:<footprint uuid>")
        sub.add_argument("--symbols", default="", metavar="a,b", help="symbol instance paths /sheet-uuid/symbol-uuid, or symbol uuids")
        sub.add_argument("--classes", default="", metavar="a,b", help="component classes of KiCad 9")

    blocks = kinds.add_parser("blocks", help="every footprint in one functional block and one sheet (JSON)")
    project(blocks)
    select = kinds.add_parser("select", help="the parts a selection by blocks, sheets or picked parts names (JSON)")
    project(select)
    selection(select)
    define = kinds.add_parser("define", help="make or replace one area in the area file of the project")
    project(define)
    define.add_argument("--id", required=True, help="the area's id (letters, digits, '_', '.', '-')")
    define.add_argument("--polygon", required=True, metavar='"x,y x,y x,y"', help="the corners in mm, board coordinates")
    define.add_argument("--layers", required=True, metavar="F.Cu,B.Cu", help="the copper layers the area may use")
    define.add_argument("--sides", default="", metavar="F,B", help="where its parts may stand (default: the outer layers among --layers)")
    define.add_argument("--name", default="", help="a name for people")
    define.add_argument("--areas", default=None, metavar="FILE", help="the area file (default: <stem>.pcbx_areas.json beside the project)")
    selection(define)
    keep = kinds.add_parser("reserve", help="what an area keeps free for the board: a channel on one layer, a via site")
    project(keep)
    keep.add_argument("--id", required=True, help="the area's id in the area file")
    keep.add_argument("--channel", default=None, metavar="NAME", help="make or replace the channel of this name")
    keep.add_argument("--layer", default=None, metavar="L", help="the copper layer of the channel (a layer of the area)")
    keep.add_argument("--path", default=None, metavar='"x,y x,y"',
                      help="the channel's middle line in mm, from edge to edge of the area (it may go on beyond the edge)")
    keep.add_argument("--for", default="", dest="for_nets", metavar="net,net",
                      help="the nets the channel is kept for: it is sized for a track of each")
    keep.add_argument("--tracks", type=int, default=None, metavar="N", help="how many tracks the channel is sized for")
    keep.add_argument("--class", default=None, dest="net_class", metavar="C",
                      help="the class of those tracks, as rules.json names it (`nets[].class`)")
    keep.add_argument("--width", type=float, default=None, metavar="MM", help="the channel's width as it is given (nothing is derived)")
    keep.add_argument("--via-site", default=None, dest="via_site", metavar='"x,y"', help="keep a via site free at this place")
    keep.add_argument("--via-for", default=None, dest="via_for", metavar="NET", help="the net the via site is kept for: its via")
    keep.add_argument("--via", default=None, metavar='"d,drill[,clearance]"', help="the via of the site as it is given, in mm")
    keep.add_argument("--why", default="", help="a word for people: what the reservation is for")
    keep.add_argument("--drop", default="", metavar="NAME,..", help="take these channels out again")
    keep.add_argument("--clear", action="store_true", help="take every reservation of the area out first")
    keep.add_argument("--rules", default=None, metavar="FILE", help="the rules.json to size from (one a run of pcbx wrote)")
    keep.add_argument("--out", default=None, metavar="DIR",
                      help="where rules.json is derived when none is named (default: <project folder>/pcbx_out/area_reserve_<id>/)")
    keep.add_argument("--areas", default=None, metavar="FILE", help="the area file (default: <stem>.pcbx_areas.json beside the project)")
    listing = kinds.add_parser("list", help="the areas of the board: the area file and the rule areas `pcbx:<id>`")
    project(listing)
    listing.add_argument("--areas", default=None, metavar="FILE", help="the area file (default: <stem>.pcbx_areas.json beside the project)")
    place = kinds.add_parser("place", help="place the parts of one area inside its polygon: a new board in the run folder")
    project(place)
    place.add_argument("--id", required=True, help="the area's id: in the area file, or the rule area pcbx:<id> of the board")
    place.add_argument("--out", default=None, metavar="DIR",
                       help="the run folder (default: <project folder>/pcbx_out/area_place_<id>/; never the project folder)")
    place.add_argument("--areas", default=None, metavar="FILE", help="the area file (default: <stem>.pcbx_areas.json beside the project)")
    place.add_argument("--time-limit", type=float, default=None, metavar="S", dest="time_limit",
                       help="seconds the placing may take (near it the parts left are placed one by one)")
    place.add_argument("--no-ways", action="store_true", dest="no_ways",
                       help="do not keep the ways out of a controller's pins free before its own parts are placed")
    place.add_argument("--no-drc", action="store_true", dest="no_drc",
                       help="do not ask KiCad's DRC about the placed board (and about the input, to compare)")

    prove = kinds.add_parser("prove", help="prove one placed area: its connections routed inside it, its exits on its edge")
    project(prove)
    prove.add_argument("--id", required=True, help="the area's id: in the area file, or the rule area pcbx:<id> of the board")
    prove.add_argument("--out", default=None, metavar="DIR",
                       help="the run folder (default: <project folder>/pcbx_out/area_prove_<id>/; never the project folder)")
    prove.add_argument("--areas", default=None, metavar="FILE", help="the area file (default: <stem>.pcbx_areas.json beside the project)")
    prove.add_argument("--time-limit", type=float, default=None, metavar="S", dest="time_limit",
                       help="seconds the routing may take")
    prove.add_argument("--no-nudge", action="store_true", dest="no_nudge",
                       help="route once and move no part (the nudge: pcbx.nudge)")
    prove.add_argument("--no-grow", action="store_true", dest="no_grow",
                       help="keep the area's polygon as it is given (an area that is not proven is else grown by "
                            "what its failing connections lack, over free ground: pcbx.area.grow)")
    prove.add_argument("--no-drc", action="store_true", dest="no_drc",
                       help="do not ask KiCad's DRC about the routed board (and about the input, to compare)")
    join = kinds.add_parser("join", help="the board-level job: v1's route stage under a closure - the proven areas are giant "
                                         "ICs, nothing inside one changes")
    project(join)
    join.add_argument("--out", default=None, metavar="DIR",
                      help="the run folder (default: <project folder>/pcbx_out/area_join/; never the project folder)")
    join.add_argument("--areas", default=None, metavar="FILE", help="the area file (default: <stem>.pcbx_areas.json beside the project)")
    join.add_argument("--before", default=None, metavar="BOARD",
                      help="the board as it came, before any area was placed or proven (its project beside it): the judge "
                           "holds the result against it (default: the board itself)")
    join.add_argument("--time-limit", type=float, default=None, metavar="S", dest="time_limit",
                      help="seconds the route stage may take")


def _index(args):
    from ..project import Project
    from .select import Index
    opened = Project.open(args.project)
    return opened, Index(opened)


def _selection_of(args, index):
    return index.resolve(blocks=_names(args.blocks), sheets=_names(args.sheets), refs=_names(args.refs),
                         symbols=_names(args.symbols), component_classes=_names(args.classes))


def _blocks(args) -> dict:
    _project, index = _index(args)
    return index.as_dict()


def _select(args) -> dict:
    _project, index = _index(args)
    return _selection_of(args, index).as_dict()


def _define(args):
    project, index = _index(args)
    picked = _selection_of(args, index)
    one = Area(args.id, _polygon(args.polygon), _names(args.layers), picked.parts, name=args.name,
               sides=_names(args.sides) or None, selection=picked.asked)
    elsewhere = _fixed_elsewhere(index, one)       # A-138: fixed parts a tick brought that stand elsewhere on the board
    if elsewhere:
        one.parts = [key for key in one.parts if key not in elsewhere]
    path = Path(args.areas) if args.areas else AreaSet.path_for(project)
    areas = AreaSet.load(path) if path.is_file() else AreaSet(project.name)
    areas.areas = [other for other in areas.areas if other.id != one.id] + [one]
    board = project.board()
    areas.check(board=board, known=index.parts)
    areas.save(path)
    result = {"area": one.to_dict(), "file": str(path), "areas": areas.ids(), "fixed": picked.fixed,
              "guests": _guests(board, one)}
    if not elsewhere:
        return result
    result["fixed"] = [key for key in picked.fixed if key not in elsewhere]
    result["fixed_elsewhere"] = elsewhere
    return result, [_elsewhere_said(one.id, elsewhere)], []


def _guests(board, one: Area) -> List[dict]:
    """The parts that stand on the area's ground without being its own (pcbx.area.pins.guests_of; A-118, D-079), as
    `define` and `list` name them BEFORE anything is placed or proven (C-621): [{"ref", "pads": the pads in the
    polygon, "nets": their nets, "leaving": those of them that have a pad outside the polygon}], by reference. [] for an
    area that names no part. Nothing is judged here - the proof says whether the area is sound with them."""
    from . import pins as pins_module
    return [{key: row[key] for key in ("ref", "pads", "nets", "leaving")} for row in pins_module.guests_of(board, one)]


def _points(text: str, option: str) -> List[List[float]]:
    """The points of --path or --via-site, written as --polygon writes its corners."""
    try:
        return _polygon(text)
    except AreaError as error:
        raise AreaError(str(error).replace("--polygon", option).replace("a corner", "a point")) from None


def _rules_to_size_from(args, project) -> dict:
    """rules.json for `area reserve`: the file --rules names (one a run of pcbx wrote), else derived here as `pcbx
    place` begins - classes, currents, layer plan, rules - in a working copy under --out, where the four files are
    written; the project itself is never written."""
    if args.rules:
        path = Path(args.rules)
        try:
            rules = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as error:
            raise AreaError(f"--rules {path}: no rules.json can be read there ({error})") from None
        if not isinstance(rules, dict) or not isinstance(rules.get("nets"), dict):
            raise AreaError(f"--rules {path}: it names no nets - a rules.json of pcbx has `nets`")
        return rules
    from .. import kicad
    from . import place as place_module
    try:
        kicad.find()
    except kicad.KiCadError as error:
        raise _Stop("input", f"{error} - rules.json is derived with KiCad's fill: name one a run wrote (--rules), or "
                             f"say the width yourself (--width, --via)") from error
    from ..run import write_json
    record = f"area_{args.id}.reserve.json"
    out = run_folder(project, args.out, f"area_reserve_{args.id}", record)
    ready = _engine(place_module.prepare, project.copy_to(out / "work"))
    files = ready.write(out)                       # classes.json, currents.yaml, layer_plan.json, rules.json
    write_json(out / record, {"area": args.id, "files": sorted(files), "what": "the rules `pcbx area reserve` sized from"})
    return ready.rules


def _sized(rules: dict, nets: List[str], layer: str) -> List[tuple]:
    """[(net, the width of its track on `layer`, its clearance, its class)] from rules.json; AreaError where a net has
    no track there."""
    found = []
    for net in nets:
        entry = (rules.get("nets") or {}).get(net)
        if not isinstance(entry, dict):
            raise AreaError(f"rules.json names no net {net!r}: a net with two pads or more has an entry there")
        width, clearance = (entry.get("width_mm") or {}).get(layer), entry.get("clearance_mm")
        if width is None or clearance is None:
            raise AreaError(f"rules.json names no track of {net} on {layer}")
        allowed = entry.get("layers_allowed")
        if allowed and layer not in allowed:
            raise AreaError(f"{net} may not run on {layer} (rules.json allows it {', '.join(allowed)}): a channel for it "
                            f"lies on one of those")
        found.append((net, float(width), float(clearance), entry.get("class")))
    return found


def _reserve(args) -> dict:
    """`pcbx area reserve`: one channel and / or one via site of one area, made or replaced in the area file."""
    from ..project import Project
    from ..route.grid import grid_step

    project = Project.open(args.project)
    path = Path(args.areas) if args.areas else AreaSet.path_for(project)
    if not path.is_file():
        raise AreaError(f"there is no area file {path.name}: an area is defined first (`pcbx area define`)")
    areas = AreaSet.load(path)
    if args.id not in areas.ids():
        raise AreaError(f"there is no area {args.id!r} in {path.name}: it names {', '.join(areas.ids()) or 'no area'}")
    one = areas.area(args.id)
    if one.proof or one.locked or one.pins:
        raise AreaError(f"area {one.id} is proven already ({(one.proof or {}).get('state') or 'it has pins'}): what an area "
                        f"keeps free is said BEFORE it is placed and proven - reserve in the area file the flow starts from")
    board = project.board()
    kept = one.reservations or {}
    channels = [] if args.clear else [dict(entry) for entry in kept.get("channels") or []]
    sites = [] if args.clear else [dict(site) for site in kept.get("via_sites") or []]
    for name in _names(args.drop):
        if name not in [entry["id"] for entry in channels]:
            raise AreaError(f"--drop {name}: area {one.id} has no channel of that name "
                            f"({', '.join(entry['id'] for entry in channels) or 'it has none'})")
        channels = [entry for entry in channels if entry["id"] != name]
    rules: List[dict] = []                         # read or derived once, and only where a size is asked of it

    def rules_now() -> dict:
        if not rules:
            rules.append(_rules_to_size_from(args, project))
        return rules[0]

    grid = float(grid_step(board))
    made, site, sized = None, None, None
    if args.channel is not None:
        if not args.layer or not args.path:
            raise AreaError("--channel: a channel has a --layer and a --path")
        nets = _names(args.for_nets)
        tracks, net_class = args.tracks, args.net_class
        if args.width is not None:
            width = float(args.width)
            tracks = tracks if tracks is not None else (len(nets) or None)
            sized = {"from": "--width"}
        elif nets:
            rows = sorted(_sized(rules_now(), nets, args.layer), key=lambda row: (-row[1], natural_key(row[0])))
            clearance = max(row[2] for row in rows)
            width = reserve_module.width_of([row[1] for row in rows], clearance, grid)
            tracks = len(rows)
            classes = sorted({str(row[3]) for row in rows if row[3]})
            net_class = net_class or (classes[0] if len(classes) == 1 else None)
            sized = {"from": "rules.json", "tracks_mm": [row[1] for row in rows], "clearance_mm": clearance, "grid_mm": grid}
        elif tracks is not None:
            if not net_class:
                raise AreaError("--tracks N: of which class? (--class C, as rules.json names it - or name the nets: --for)")
            of_class = [(net, entry) for net, entry in sorted((rules_now().get("nets") or {}).items())
                        if isinstance(entry, dict) and entry.get("class") == net_class
                        and (entry.get("width_mm") or {}).get(args.layer) is not None and entry.get("clearance_mm") is not None]
            if not of_class:
                known = sorted({str(entry.get("class")) for entry in (rules_now().get("nets") or {}).values() if isinstance(entry, dict)})
                raise AreaError(f"--class {net_class}: rules.json has no net of that class with a track on {args.layer} "
                                f"(its classes: {', '.join(known) or 'none'})")
            track = max(float(entry["width_mm"][args.layer]) for _net, entry in of_class)
            clearance = max(float(entry["clearance_mm"]) for _net, entry in of_class)
            width = reserve_module.width_for(tracks, track, clearance, grid)
            sized = {"from": "rules.json", "tracks_mm": [track] * int(tracks), "clearance_mm": clearance, "grid_mm": grid}
        else:
            raise AreaError("--channel: how wide? name its nets (--for), its tracks and their class (--tracks N --class C), "
                            "or its width (--width MM)")
        made = reserve_module.channel(one, args.channel, args.layer, _points(args.path, "--path"), width, tracks=tracks,
                                      net_class=net_class, nets=nets or None, why=args.why)
        channels = [entry for entry in channels if entry["id"] != made["id"]] + [made]
    elif args.layer or args.path or args.for_nets or args.tracks is not None or args.width is not None:
        raise AreaError("--layer, --path, --for, --tracks and --width say what a channel is: name it (--channel NAME)")
    if args.via_site is not None:
        spots = _points(args.via_site, "--via-site")
        if len(spots) != 1:
            raise AreaError(f"--via-site: one place 'x,y', not {len(spots)}")
        if args.via:
            try:
                numbers = [float(word) for word in args.via.replace(";", ",").split(",") if word.strip()]
            except ValueError:
                numbers = []
            if len(numbers) not in (2, 3):
                raise AreaError(f"--via {args.via!r}: 'diameter,drill' or 'diameter,drill,clearance' in mm")
            diameter, drill, clearance = numbers[0], numbers[1], (numbers[2] if len(numbers) == 3 else 0.0)
        else:
            entries = rules_now().get("nets") or {}
            if args.via_for:
                if not isinstance(entries.get(args.via_for), dict):
                    raise AreaError(f"--via-for {args.via_for}: rules.json names no such net")
                asked = [entries[args.via_for]]
            else:
                asked = [entry for entry in entries.values() if isinstance(entry, dict)
                         and (not args.net_class or entry.get("class") == args.net_class)]
            vias = [(float(entry["via"]["diameter"]), float(entry["via"]["drill"]), float(entry.get("clearance_mm") or 0.0))
                    for entry in asked if isinstance(entry.get("via"), dict) and entry["via"].get("diameter") and entry["via"].get("drill")]
            if not vias:
                raise AreaError("--via-site: rules.json names no via to size it from - say it yourself (--via \"d,drill,clearance\")")
            diameter, drill = max(vias)[0], max(vias)[1]
            clearance = max(entry[2] for entry in vias)
        site = reserve_module.via_site(one, spots[0], diameter, drill, clearance_mm=clearance, net=args.via_for, why=args.why)
        sites = [entry for entry in sites if entry["at"] != site["at"]] + [site]
    elif args.via or args.via_for:
        raise AreaError("--via and --via-for say what a via site is: name its place (--via-site \"x,y\")")
    one.reservations = reserve_module.reserve(one, channels, sites)
    areas.save(path)
    return {"area": one.id, "file": str(path), "reservations": reserve_module.told(one),
            "channel": None if made is None else {key: made[key] for key in ("id", "layer", "path", "width_mm", "tracks", "class", "for")},
            "via_site": None if site is None else {key: site[key] for key in ("at", "diameter_mm", "drill_mm", "clearance_mm", "for")},
            "sized": sized}


def _list(args) -> dict:
    from ..project import Project
    project = Project.open(args.project)
    board = project.board()
    path = Path(args.areas) if args.areas else AreaSet.path_for(project)
    kept = AreaSet.load(path) if path.is_file() else AreaSet(project.name)
    drawn = from_rule_areas(board)
    guests = {}
    for one in kept.areas:
        try:
            rows = _guests(board, one)
        except (AreaError, ValueError):                      # an area with a fault: `problems` names it, no guest is named
            rows = []
        if rows:
            guests[one.id] = rows
    return {"board": project.name, "file": str(path) if path.is_file() else None,
            "areas": [one.to_dict() for one in kept.areas],
            # D-079 (C-621): the parts on an area's ground that are not its own - only the areas that have any
            "guests": guests,
            # `keepout`: what the rule area forbids as it is drawn (D-040: tracks, vias and pads of the area's OWN
            # rule area are no obstacle - `area place` / `area prove` allow them in the board they write)
            "rule_areas": [dict(one.to_dict(), keepout=(own_rule_area(board, one.id, one.source.get("uuid")) or {}).get("flags"))
                           for one in drawn],
            "problems": kept.problems(board=board) + [fault for one in drawn for fault in one.problems(board=board)]}


# ============================================================================================= area place
def _fixed_elsewhere(index, one: Area) -> List[str]:
    """A-138 (the owner's first hour, rehearsed on his h743_fc): a block, a sheet or a component class that is TICKED
    brings its FIXED parts with it - test points, connectors, what is locked - and they stand where they stand:
    elsewhere on the board. `area place` ended `not_all_placed` on them (`22 selected parts keep their place and do
    not stand inside it`), `area prove` refused the area, and the way on was every other part typed as --refs. Such
    a part is NOT THE AREA'S PART: it keeps its place, its nets leave the area by exits like every net with a pad
    outside, and the area goes on with the others. -> the keys of the parts that (1) a tick brought - a part picked
    one by one (--refs, --symbols) stays the area's, whatever it is -, (2) keep their place and (3) do not stand
    inside the polygon with everything `pcbx.area.place.body_of` names. [] for an area without such a tick."""
    from . import place as place_module
    ticks = {key: list(one.selection.get(key) or []) for key in ("blocks", "sheets", "component_classes")}
    if not any(ticks.values()):
        return []
    try:
        brought = index.resolve(**ticks).parts
        picked = set(index.resolve(refs=one.selection.get("refs") or [], symbols=one.selection.get("symbols") or []).parts)
        shape = one.shape()
    except AreaError:                              # a tick this board does not know: the area is taken as it is written
        return []
    model = index.model
    return [key for key in brought if key not in picked and index.parts[key]["fixed"]
            and not (model.parts[key].on_board and place_module.stands_inside(model, key, shape))]


def _elsewhere_said(area_id: str, elsewhere: List[str]) -> str:
    one = len(elsewhere) == 1
    return (f"area {area_id}: {len(elsewhere)} fixed part{'' if one else 's'} of what was ticked stand{'s' if one else ''} "
            f"elsewhere on the board and {'is' if one else 'are'} not the area's ({_named(elsewhere)}): "
            f"{'it keeps its' if one else 'they keep their'} place, and {'its' if one else 'their'} nets leave the area by its "
            f"exits like every net with a pad outside (`fixed_elsewhere`; a part picked by --refs stays the area's)")


def _area_named(area_id: str, kept: AreaSet, drawn: dict, index, where: str) -> Area:
    """The area `area_id`: the one of the area file; else the rule area `pcbx:<id>` the board carries, with the
    parts its placement source names (one sheet or one component class) - it joins the set. AreaError otherwise.
    With an `index` (a command that uses the area): the fixed parts a tick brought that stand elsewhere on the board
    are not its parts (A-138) - `one.fixed_elsewhere` names them for the command's document, never the area file."""
    if area_id in kept.ids():
        one = kept.area(area_id)
    else:
        one = drawn.get(area_id)
        if one is None:
            raise AreaError(f"there is no area {area_id!r}: {where} names {', '.join(kept.ids()) or 'no area'}, the board "
                            f"carries {', '.join('pcbx:' + name for name in sorted(drawn)) or 'no rule area pcbx:<id>'}")
        sheets, classes = one.selection["sheets"], one.selection["component_classes"]
        if not sheets and not classes:
            raise AreaError(f"the rule area pcbx:{area_id} names no sheet and no component class (its placement source "
                            f"is off), and {where} has no area {area_id}: nothing is selected for it")
        picked = index.resolve(sheets=sheets, component_classes=classes)
        one.parts = list(picked.parts)
        kept.areas.append(one)
    if index is not None:
        elsewhere = _fixed_elsewhere(index, one)
        if elsewhere:
            one.parts = [key for key in one.parts if key not in elsewhere]
        one.fixed_elsewhere = elsewhere
    return one


def _named(keys, limit: int = 8) -> str:
    keys = list(keys)
    return ", ".join(keys[:limit]) + (" ..." if len(keys) > limit else "")


def _copper_counted(came: dict) -> str:
    tracks, vias = came["tracks"], came["vias"]
    return f"{tracks} track{'s' if tracks != 1 else ''} and {vias} via{'s' if vias != 1 else ''}"


def _ground_said_place(came: Optional[dict]) -> str:
    """A-135: what `area place` adds to its verdict where parts found no place and the board CAME with copper on the
    area's ground ('' where it came with none): on the owner's own board, routed, the box round a block's parts
    holds his tracks - a pad may not stand on another net's copper, and growing the area does not help."""
    if not came:
        return ""
    return (f"; NOTE: {_copper_counted(came)} lie on the area's ground as the board came (`copper_on_the_ground`) - a pad "
            f"may not stand on the copper of another net, and `area place` moves no copper with a part: where the board is "
            f"routed there growing the area does not help - take the area's copper off the board first, or place on the "
            f"board before it is routed")


def _ground_said_prove(came: Optional[dict], asked: dict) -> str:
    """A-135: what `area prove` adds where it is not proven and the board CAME with copper on the area's ground (''
    where it came with none): the proof reads only the copper it lays itself - a net the designer's copper joins is
    `open` here while KiCad counts it joined; said with KiCad's own two counts where it was asked."""
    if not came:
        return ""
    counts = asked.get("unconnected") if asked.get("asked") else None
    kicad = (f"; KiCad counts {counts[0]} unconnected items on the board as it came and {counts[1]} on the board that was "
             f"written" if isinstance(counts, (list, tuple)) and len(counts) == 2 else "")
    return (f"; NOTE: {_copper_counted(came)} lay on the area's ground when the board came (`copper_on_the_ground`), and "
            f"`area prove` reads only the copper it lays itself: `open` means NOT REACHED BY THIS PROOF{kicad}. Where the "
            f"board is routed there, take the area's copper off first or prove on the board before it is routed")


def _known_uuid(area_id: str, kept: AreaSet, drawn: dict) -> Optional[str]:
    """The uuid of the rule area the area `area_id` was made from, where its `source` names one."""
    found = ([kept.area(area_id)] if area_id in kept.ids() else []) + ([drawn[area_id]] if area_id in drawn else [])
    for one in found:
        if one.source.get("kind") == "kicad_rule_area" and one.source.get("uuid"):
            return one.source["uuid"]
    return None


def _open_own_rule_area(work, area_id: str, kept: AreaSet, drawn: dict, lines: List[str]) -> None:
    """D-040: the rule area that IS the area is no keep-out for its own run. In the WORKING COPY's board - before
    the placement model, the router or KiCad read it - its words for tracks, vias and pads are set to `allowed`
    (pcbx.area.model.allow_in_own_rule_area); the board the command writes is made from that copy and carries them."""
    changed = allow_in_own_rule_area(work.pcb_path, area_id, _known_uuid(area_id, kept, drawn))
    if changed:
        lines.append(f"area {area_id}: its rule area forbade {', '.join(changed)} (KiCad's settings for a new rule area) "
                     f"- allowed in the working copy: the area's own rule area is no keep-out for its run (D-040)")


def _own_rule_area_said(project, board_path: Path, one: Area, warnings: List[str]) -> Optional[dict]:
    """The result's `rule_area` (D-040): what the area's own rule area forbade as the board CAME and what it says
    in the board that was WRITTEN - both read from the files, never from what the run meant to do. None where the
    board carries no rule area of this area. A word that was set to `allowed` is a warning: the owner's board
    differs from the written one in it."""
    from ..board import Board
    known = one.source.get("uuid") if one.source.get("kind") == "kicad_rule_area" else None
    came = own_rule_area(project.board(), one.id, known)
    if came is None:
        return None
    wrote = own_rule_area(Board.load(board_path), one.id, known) or came
    changed = [flag for flag in OWN_FLAGS
               if came["flags"].get(flag) == "not_allowed" and wrote["flags"].get(flag) == "allowed"]
    if changed:
        warnings.append(f"area {one.id}: its rule area {came['name']} forbade {', '.join(changed)} (KiCad's settings for a "
                        f"new rule area); in the board that was written they are ALLOWED - an area holds its parts and "
                        f"their copper, and KiCad's DRC would refuse them in a rule area that forbids them (`rule_area`)")
    return {"name": came["name"], "uuid": came["uuid"], "as_it_came": came["flags"], "as_written": wrote["flags"],
            "set_allowed": changed}


def _opened(args, what: str):
    """How a command that writes a board begins: the project is opened and looked at - KiCad is there, the board has
    its outline, the area exists (in the area file or as a rule area) - BEFORE anything is written; then the run
    folder. -> (project, the areas of the file, the rule areas by id, where the areas came from, the run folder,
    the hash of the input board)."""
    from .. import kicad
    from ..project import Project
    from ..run import NoOutline, need_outline, sha256_of
    from .model import ID_FORM

    area_id = getattr(args, "id", None)            # (None: `join` names no area - it takes them all)
    if area_id is not None and not ID_FORM.match(area_id or ""):
        raise AreaError(f"--id {args.id!r}: an id is 1 to 40 letters, digits, '_', '.', '-' and starts with a letter or digit")
    project = Project.open(args.project)
    try:
        kicad.find()
    except kicad.KiCadError as error:
        raise _Stop("input", str(error)) from error
    try:
        need_outline(project.board())
    except NoOutline as error:
        raise _Stop("no_outline", str(error)) from error
    areas_path = Path(args.areas) if args.areas else AreaSet.path_for(project)
    where = areas_path.name if areas_path.is_file() else f"no area file ({areas_path.name})"
    kept = AreaSet.load(areas_path) if areas_path.is_file() else AreaSet(project.name)
    drawn = {one.id: one for one in from_rule_areas(project.board())}
    if area_id is None:
        out = run_folder(project, args.out, f"area_{what}", f"area_{what}.json")
        return project, kept, drawn, where, out, sha256_of(project.pcb_path)
    if args.id not in kept.ids() and args.id not in drawn:
        _area_named(args.id, kept, drawn, None, where)                 # says what there is, before anything is written
    out = run_folder(project, args.out, f"area_{what}_{args.id}", f"area_{args.id}.{what}.json")
    return project, kept, drawn, where, out, sha256_of(project.pcb_path)


def _engine(work, *arguments):
    """Call the engine's part of a command and sort what it raises: an area that cannot be used and a stop of the
    command go on as they are; what speaks of the project's own content is `input`; every other ValueError of the
    engine (BoardError, PlaceError, RulesError) is NOT the user's input - it goes on as a bug."""
    from .. import classify, layerplan
    try:
        return work(*arguments)
    except (AreaError, _Stop):
        raise
    except (classify.ClassifyError, layerplan.LayerPlanError) as error:
        raise _Stop("input", f"{type(error).__name__}: {error}") from error
    except ValueError as error:
        raise RuntimeError(f"{type(error).__name__}: {error}") from error


def _place(args):
    """`pcbx area place`: -> (result, warnings, errors). The order of the work is the one of `pcbx place` (pcbx.
    place.run): the working copy, classes, currents, LAYER PLAN and rules - the rules of pcbx into the copy's
    project files -, then the parts; the board is written with KiCad's own moves, then KiCad's DRC is asked."""
    from ..run import sha256_of, write_json

    project, kept, drawn, where, out, input_sha256 = _opened(args, "place")
    lines: List[str] = []
    result, one, board_path, files, silk, ready = _engine(_place_in, args, project, out, kept, drawn, where, lines)
    data = result.as_dict()
    came = copper_on_the_ground(project.board(), one)          # A-135: the INPUT board's copper on the area's ground
    areas_name = f"{project.name}{AreaSet.FILE_SUFFIX}"
    kept.save(out / areas_name)
    files.append(areas_name)
    thermal = None                                 # task A-113: what was done about newly starved thermal reliefs
    if args.no_drc:
        asked = {"asked": False, "why": "--no-drc"}
    elif result.state != "placed":
        asked = {"asked": False, "why": "the area is not placed: the board that was written is to look at"}
        # (a part without a place, or a selected part that keeps its place outside the area)
    else:
        try:
            # task A-113 (the CHECKER's finding of 2026-12-07 19:38): a thermal relief the placement starves is no
            # refusal before it was answered as the full run answers it - a track KiCad counts as one more spoke,
            # or one via into the piece of pour that hangs on the pad alone. KiCad is asked once more and decides;
            # `asked` is the comparison of the board that STANDS (pcbx.area.reliefs.kicads_word: the one question of
            # `area place` and `area prove`, task A-117)
            asked, thermal = reliefs.kicads_word(out, f"area_{one.id}", project.pcb_path, board_path, ready,
                                                 log=lines.append)
            files.extend(asked["reports"])
        except Exception as error:                 # KiCad's DRC could not be run: said - the placement stands as written
            traceback.print_exc(file=sys.stderr)
            asked = {"asked": True, "ok": None, "error": f"{type(error).__name__}: {str(error)[:300]}"}
    warnings: List[str] = []
    errors: List[dict] = []
    elsewhere = list(getattr(one, "fixed_elsewhere", None) or [])      # A-138: named, and no part of the area
    if elsewhere:
        warnings.append(_elsewhere_said(one.id, elsewhere))
        data["fixed_elsewhere"] = elsewhere
    if sha256_of(project.pcb_path) != input_sha256:
        errors.append({"code": "bug", "message": f"the input board {project.pcb_path.name} changed during the run (HR-OUT-01)"})
    if result.outside:
        errors.append({"code": "bug", "parts": list(result.outside),
                       "message": f"area {one.id}: {len(result.outside)} parts were placed OUTSIDE it ({_named(result.outside)})"})
    if result.unplaced and result.refused and not result.movable:
        # D-040 (2): no part can stand in the area - said before the placer looked at a place (`unplaced[].why`)
        reasons = sorted(set(result.refused.values()))
        errors.append({"code": "open", "parts": list(result.unplaced),
                       "message": f"area {one.id}: NO PART CAN STAND IN IT - all {len(result.unplaced)} parts to place are "
                                  f"refused before the placement ({_named(result.unplaced)}): {reasons[0]}"
                                  + (f" (and {len(reasons) - 1} other reasons: `unplaced` names each)" if len(reasons) > 1 else "")
                                  + " - grow the area, take parts out of it, or change what closes it; the board that was "
                                    "written is the input's, it is no result"})
    elif result.unplaced:
        errors.append({"code": "open", "parts": list(result.unplaced),
                       "message": f"area {one.id}: {len(result.unplaced)} of {len(result.movable) + len(result.refused)} "
                                  f"parts found no place inside it ({_named(result.unplaced)}) - grow the area or take "
                                  f"parts out of it; the board that was written is to look at, it is no result"
                                  + _ground_said_place(came)})
    if result.kept_outside:
        errors.append({"code": "open", "parts": list(result.kept_outside),
                       "message": f"area {one.id}: {len(result.kept_outside)} selected parts keep their place and do not "
                                  f"stand inside it ({_named(result.kept_outside)}) - draw the area round them or take "
                                  f"them out of the selection"})
    if asked["asked"] and asked["ok"] is None:
        errors.append({"code": "bug", "message": f"area {one.id}: KiCad's DRC could not be asked about the placed board "
                                                 f"- {asked['error']}"})
    elif asked["asked"] and not asked["ok"]:
        added = ", ".join(f"{kind} {before} -> {after}" for kind, (before, after) in sorted(asked["added"].items()))
        refused = {"code": "refused", "added": asked["added"],
                   "message": f"area {one.id}: KiCad's DRC names errors on the placed board that the input does "
                              f"not have: {added}"}
        _reliefs_left(refused, thermal)                        # A-113: the pads that are left, each with its reason
        errors.append(refused)
    if result.rejects:
        errors.append({"code": "open", "parts": list(result.rejects),
                       "message": f"area {one.id}: {len(result.rejects)} parts stand where a hard rule of the placement "
                                  f"is broken ({_named(result.rejects)}): noisy copper at a sensitive part, a switching "
                                  f"part under the controller, or a pad on a pad"})
    _reliefs_mended(one.id, thermal, warnings, "placed", "they are copper of the placement, not locked")
    if result.over:
        warnings.append(f"area {one.id}: {len(result.over)} parts stand over a rule distance ({_named(result.over)}): "
                        f"`over_a_limit` names each with its measure")
    if silk and silk["hidden"]:
        warnings.append(f"area {one.id}: {len(silk['hidden'])} silkscreen texts of the placed parts are hidden "
                        f"({_named(sorted({entry['part'] for entry in silk['hidden']}))}): KiCad's DRC named them on a pad or "
                        f"on another part, and this project counts that as an error - `silkscreen.hidden` names each; move "
                        f"the text by hand and show it again")
    warnings.extend(data["notes"])
    data["silkscreen"] = silk
    data["thermal_reliefs"] = thermal              # None: KiCad named no starved relief the input does not have
    data["rule_area"] = _own_rule_area_said(project, board_path, one, warnings)
    if came:                                       # A-135: only where the board came with copper there
        data["copper_on_the_ground"] = came
    if reserve_module.in_force(one):
        # A-105: what the area keeps free for the board, and every pad that stands in it on the placed board - of a
        # part that keeps its place, of a part that is not the area's (the placer puts none of its own there)
        from ..board import Board
        standing = reserve_module.standing_in(Board.load(board_path), one, laid=())
        data["reservations"] = dict(reserve_module.told(one), standing_in=standing)
        if standing:
            where = _named(f"{row['name']} in the {row['reservation']}" for row in standing)
            errors.append({"code": "open", "parts": sorted({row["name"].rsplit(".", 1)[0] for row in standing}, key=natural_key),
                           "message": f"area {one.id}: {len(standing)} pad{'s' if len(standing) != 1 else ''} stand"
                                      f"{'' if len(standing) != 1 else 's'} in what it keeps free for the board ({where}) - "
                                      f"move the part, or lay the channel elsewhere (`reservations.standing_in`)"})
    record = f"area_{one.id}.place.json"
    files.append(record)
    data.update({"board": board_path.name, "out": str(out), "files": sorted(files), "input_sha256": input_sha256,
                 "board_sha256": sha256_of(board_path), "drc": asked})
    write_json(out / record, dict(data, warnings=warnings, errors=errors, timing=result.timing(), log=lines))
    return data, warnings, errors


def _place_in(args, project, out: Path, kept: AreaSet, drawn: dict, where: str, lines: List[str]):
    """The engine's part of `area place`: -> (the Placement, the area, the board that was written, the files
    written into `out` so far - names below `out` -, what was done about the silkscreen, and what the placement
    worked with: pcbx.area.place.Prepared - the copy in force, classes, rules, layer plan)."""
    from .. import kicad
    from . import place as place_module
    from .select import Index

    work = project.copy_to(out / "work")
    _open_own_rule_area(work, args.id, kept, drawn, lines)
    ready = place_module.prepare(work)             # classes, currents, layer plan, rules - the rules of pcbx in the copy
    files = ready.write(out)
    index = Index(ready.project, classes=ready.classes)
    one = _area_named(args.id, kept, drawn, index, where)
    result = place_module.place(ready.project, one, index=index, classes=ready.classes, rules=ready.rules,
                                layer_plan=ready.layer_plan, time_limit_s=args.time_limit, ways=not args.no_ways,
                                log=lines.append)
    copied = kicad.copy_project_context(work.dir, out, work.name)      # KiCad moves the parts with the project beside the board
    files.extend(path.resolve().relative_to(out.resolve()).as_posix() for path in copied)
    board_path = result.save(out / f"{project.name}.kicad_pcb", partial=True)
    files.append(board_path.name)
    silk = _silkscreen(project, ready.project, board_path, out, [index.parts[key]["ref"] for key in result.placed], lines)
    return result, one, board_path, files, silk, ready


def _silkscreen(project, in_force, board_path: Path, out: Path, moved: List[str], lines: List[str]) -> Optional[dict]:
    """HR-OUT-03 on the silkscreen, as `pcbx place` holds it (pcbx.place.run, pcbx.place.silk): a part that is placed
    takes its silkscreen texts with it, and where the project counts silkscreen findings as ERRORS, the texts KiCad's
    DRC names on the placed board - and did not name on the input - are hidden in the board that was written (the
    placement model keeps the DRAWN outlines apart; only KiCad measures letters). -> what was done; None where the
    project counts no such finding or nothing was placed."""
    import shutil
    from .. import gate as gate_module
    from .. import kicad
    from ..place import silk as silk_module

    types = silk_module.judged(in_force)
    if not types or not moved:
        return None
    scratch = out / "work" / kicad.RUN_FOLDER_NAME                   # a folder of that name is no context of a project
    inherent = set()
    try:
        before = gate_module.before_state(project.pcb_path, scratch / "gate")
        report = json.loads(Path(before["report"]).read_text(encoding="utf-8")) if before.get("report") else {}
        inherent = {silk_module.key_of(entry) for entry in silk_module.findings(report, types)}
    except (OSError, ValueError, KeyError) as error:
        lines.append(f"silkscreen: the input's own findings could not be read ({type(error).__name__}): every finding "
                     f"counts as new")
    done = silk_module.tidy(board_path, scratch / "silk", moved, inherent, types, log=lines.append)
    if Path(done["path"]).resolve() != board_path.resolve():
        shutil.copyfile(done["path"], board_path)                   # the board of the run folder is the tidy one
    lines.append(f"silkscreen: the project counts {', '.join(types)} as errors; {len(done['hidden'])} texts of the placed "
                 f"board hidden ({done['rounds']} DRC runs)"
                 + (f"; {sum(done['left'].values())} findings name no text and stay" if done["left"] else ""))
    return {"judged": list(types), "inherent": len(inherent),
            "hidden": [{"part": entry["ref"], "what": entry["what"], "text": entry["text"], "type": entry["type"],
                        "against": entry["against"]} for entry in done["hidden"]],
            "left_without_a_text": dict(done["left"]), "drc_runs": int(done["rounds"])}


def _reliefs_left(refused: dict, thermal: Optional[dict]) -> None:
    """The refusal of a board for KiCad's added errors names the starved thermal reliefs that are left, each with the
    reason that is true of it (`pads`, and the message's end) - tasks A-113 (`area place`), A-117 (`area prove`)."""
    if thermal is not None and thermal["still"]:
        refused["pads"] = [row["pad"] for row in thermal["still"]]
        refused["message"] += " - " + reliefs.refusal(thermal["still"])


def _reliefs_mended(area_id: str, thermal: Optional[dict], warnings: List[str], board: str, whose: str) -> None:
    """The warnings of a command whose board had starved thermal reliefs mended (pcbx.area.reliefs): how many, which
    pads, and - where a manual spoke lies along the pour's own - what to do about it. `board`: "placed" | "routed";
    `whose`: what the copper is."""
    if thermal is None or not thermal["kept"]:
        return
    mended = thermal["mended"]
    warnings.append(f"area {area_id}: {len(mended)} starved thermal reliefs of the {board} board are mended with copper "
                    f"({_named(row['pad'] for row in mended)}): KiCad counted fewer spokes at them than the project asks "
                    f"for, and the input has no such finding - `thermal_reliefs.mended` names each track and via; {whose}")
    along = [row["pad"] for row in mended if row["how"] == reliefs.ALONG]
    if along:
        warnings.append(f"area {area_id}: the manual spoke of {_named(along)} lies along the pour's own spoke: KiCad counts "
                        f"it as the second, the copper is hardly more than one - join the pad to its capacitor by a "
                        f"track, or give it a solid zone connection")


# ============================================================================================= area prove
def _prove(args):
    """`pcbx area prove`: -> (result, warnings, errors). The area is PLACED on the board it is given (the board
    `area place` wrote); its connections are routed inside it and its exits laid to the edge (pcbx.area.prove); the
    board with that copper is written, and KiCad's DRC is asked about it."""
    from ..run import sha256_of, write_json

    project, kept, drawn, where, out, input_sha256 = _opened(args, "prove")
    lines: List[str] = []
    proof, one, board_path, files, silk, ready, moved = _engine(_prove_in, args, project, out, kept, drawn, where, lines)
    # KiCad's DRC and the gate are asked BEFORE the proof is written into the area: what the gate refuses of the
    # proof's own copper is a failing row of the proof (A-116), and the area's JSON says the state that follows
    thermal = None                                 # task A-117: what was done about newly starved thermal reliefs
    if args.no_drc:
        asked = {"asked": False, "why": "--no-drc"}
    else:
        try:
            # D-039 (1): an exit is an open track end until the board-level job joins it - where the project counts
            # `track_dangling` as an error, the ends that stand on this area's own exits are named, not counted.
            # A-117: a thermal relief that the proof's own copper starves is answered as `area place` answers one
            # (pcbx.area.reliefs.kicads_word, the one question of both commands) - KiCad is asked again and decides;
            # one that cannot be mended is refused as before, the pad named
            asked, thermal = reliefs.kicads_word(out, f"area_{one.id}.prove", project.pcb_path, board_path, ready,
                                                 log=lines.append, exits=proof.pins)
            files.extend(asked["reports"])
        except Exception as error:                 # KiCad's DRC could not be run: said - the copper stands as written
            traceback.print_exc(file=sys.stderr)
            asked = {"asked": True, "ok": None, "error": f"{type(error).__name__}: {str(error)[:300]}"}
    gate_said = _ask_the_gate(project, out, board_path, proof, asked, ready, moved, lines)
    data = proof.as_dict()
    grew = bool(data["growth"]["stands"])
    if grew:                                       # the proof holds for the GROWN polygon: that is the area from here on
        one.polygon = list(proof.area.polygon)
        one.holes = [list(hole) for hole in proof.area.holes]
    came = copper_on_the_ground(project.board(), one)          # A-135: the INPUT board's copper on the area's ground
    # the area's own JSON carries its pins and its proof (swarm/INTERFACES.md A.1); the copper is in the board
    # (the pins as the board-level job reads them, task A-104: where, how wide, with which clearance, reached or not)
    one.pins = [{key: pin[key] for key in ("net", "layer", "at", "slot", "width_mm", "clearance_mm", "need_mm", "current_a",
                                           "kind", "from", "to", "ok")} for pin in proof.pins]
    from ..board import Board
    from . import lock
    one.proof = {"state": data["state"], "open": data["open"],
                 "exits": data["exits"], "failing": data["failing"], "waits": data["waits"], "nudges": data["nudges"],
                 # the nets that leave by their own region (A-114): no pin - nothing is joined to them at the edge
                 "exits_by_region": data["exits_by_region"],
                 # the pads a hard rule closes where they stand (A-115: HR-SI-06, a foreign pad under a crystal)
                 "closed_by_rule": data["closed_by_rule"],
                 # the parts that stand on the area's ground without being its own (A-118, D-076): [{ref, pads, nets}] -
                 # with V2-AREA-GUESTS their nets have pins among `pins` (a pin's `from` names the pad it starts from)
                 "guests": data["guests"],
                 # D-079: an area answers for every pad on its ground - `sound` false where a guest's pad is on a net
                 # that leaves the area and no pin serves it (`shut_in`: [{pad, net, part}]); such an area is not locked
                 "sound": data["sound"], "shut_in": data["shut_in"],
                 # on which ground the proof holds: `growth.stands` false - the polygon as it was given (growing was
                 # not needed, not tried, or taken back: `said`, `steps`); true - `polygon` of the area is the GROWN
                 # one and `growth.given` the one that was handed in
                 "growth": data["growth"],
                 "board_sha256": sha256_of(board_path),
                 # A-104: KiCad's word on the board that was written - true: no error the input does not have; false:
                 # refused (exit 3) - such an area is no giant IC of the board-level job, its copper would be locked and
                 # nothing of it could be cured; null: not asked (--no-drc), or KiCad could not be asked
                 "kicad_ok": asked.get("ok") if asked.get("asked") else None,
                 # what the area holds on the board that was written: compared before / after the board-level job
                 "fingerprint": lock.fingerprint(Board.load(board_path), one)}
    # locked: a giant IC from here on - nothing the proof laid changes, the board-level job enters it nowhere. Also
    # an area that WAITS FOR VIAS (`proof.state` says so): its tracks and exits stand; the vias come with the fan-out,
    # which changes what the area holds - it is proven again then, or the board-level job refuses it
    # D-079: and never an area that is not SOUND as a giant IC - a guest's pad that no pin of the area serves would be
    # shut in by the board-level job's closure
    one.locked = not proof.failing and proof.sound
    areas_name = f"{project.name}{AreaSet.FILE_SUFFIX}"
    kept.save(out / areas_name)
    files.append(areas_name)
    warnings: List[str] = list(data["notes"])       # among them: the area GREW to be proven (the polygon is the grown one)
    errors: List[dict] = []
    elsewhere = list(getattr(one, "fixed_elsewhere", None) or [])      # A-138: named, and no part of the area
    if elsewhere:
        warnings.append(_elsewhere_said(one.id, elsewhere))
        data["fixed_elsewhere"] = elsewhere
    if sha256_of(project.pcb_path) != input_sha256:
        errors.append({"code": "bug", "message": f"the input board {project.pcb_path.name} changed during the run (HR-OUT-01)"})
    refused_rows = [entry for entry in proof.failing if entry["reason"] == judged.REASON]     # A-116: the gate's rows
    taken_rows = [entry for entry in proof.failing if entry["reason"] == reserve_module.NOT_FREE]     # A-105: not free
    open_rows = [entry for entry in proof.failing if entry["reason"] not in (judged.REASON, reserve_module.NOT_FREE)]
    if taken_rows:
        errors.append({"code": "open", "reservations": sorted({entry["cut"]["between"][0].split(":", 1)[1] for entry in taken_rows}),
                       "message": f"area {one.id} is NOT PROVEN: what it keeps free for the board is not free - "
                                  f"{'; '.join(entry['said'] for entry in taken_rows[:3])}"
                                  + (f" (and {len(taken_rows) - 3} more)" if len(taken_rows) > 3 else "")})
    if open_rows:
        nets = sorted({entry["net"] for entry in open_rows})
        errors.append({"code": "open", "nets": nets,
                       "message": f"area {one.id} is NOT PROVEN: {len(open_rows)} connections or exits of "
                                  f"{len(nets)} nets are open ({_named(nets)}) - `failing` names each with its reason "
                                  f"and its cut" + _ground_said_prove(came, asked)})
    elif proof.waits and not refused_rows and not taken_rows:      # D-035: what is laid is routed - not proven yet
        nets = [entry["net"] for entry in proof.waits]
        left = sum(len(entry.get("open") or []) for entry in proof.waits)      # D-039 (2): their open connections
        errors.append({"code": "open", "nets": nets,
                       "message": f"area {one.id} WAITS FOR VIAS: everything the proof lays is routed, but "
                                  f"{sum(len(entry['pads']) for entry in proof.waits)} pads of {len(nets)} nets that live on "
                                  f"a plane or a supply region have no via yet ({_named(nets)}) - `waits` names each pad"
                                  + (f" and the {left} connections of these nets that are open" if left else "")
                                  + "; the area is proven once the fan-out has set them"})
    if refused_rows:                               # A-116 (D-063): a hard rule broken by copper the proof laid
        rules = sorted({entry["cut"]["between"][0].split(":", 1)[1] for entry in refused_rows})
        nets = sorted({entry["net"] for entry in refused_rows})
        errors.append({"code": "refused", "rules": rules, "nets": nets,
                       "message": f"area {one.id} is NOT PROVEN: the gate refuses copper the proof laid - "
                                  f"{'; '.join(entry['said'] for entry in refused_rows[:3])}"
                                  + (f" (and {len(refused_rows) - 3} more)" if len(refused_rows) > 3 else "")
                                  + " - `gate.breaks` names each finding"})
    if gate_said.get("asked") and gate_said.get("ok") is None:
        errors.append({"code": "bug", "message": f"area {one.id}: the gate could not be asked about the routed board - "
                                                 f"{gate_said['error']}"})
    for row in gate_said.get("put_off") or []:     # D-064: named, never silent - and what the whole board still owes
        warnings.append(f"area {one.id}: {row['net']} at ({row['at'][0]:g}, {row['at'][1]:g}) has {row['vias']} via(s) where "
                        f"the gate counts {row['needs']} for {row['amps']:g} A - a count of the whole board: put off to the "
                        f"board-level job, which owes that piece of copper {row['owes']} more (`gate.put_off`)")
    if asked["asked"] and asked["ok"] is None:
        errors.append({"code": "bug", "message": f"area {one.id}: KiCad's DRC could not be asked about the routed board "
                                                 f"- {asked['error']}"})
    elif asked["asked"] and not asked["ok"]:
        added = ", ".join(f"{kind} {before} -> {after}" for kind, (before, after) in sorted(asked["added"].items()))
        refused = {"code": "refused", "added": asked["added"],
                   "message": f"area {one.id}: KiCad's DRC names errors on the routed board that the input does "
                              f"not have: {added}"}
        _reliefs_left(refused, thermal)                        # A-117: the pads that are left, each with its reason
        errors.append(refused)
    _reliefs_mended(one.id, thermal, warnings, "routed", "they are copper of the proof, held with the area")
    if asked.get("exits_dangling"):
        warnings.append(f"area {one.id}: KiCad names {len(asked['exits_dangling'])} of its exits as dangling track ends, and "
                        f"this project counts that as an error - an exit is open by design until the board-level job "
                        f"joins it: `drc.exits_dangling` names each, none counts as an error of the proof (D-039)")
    if silk and silk["hidden"]:
        warnings.append(f"area {one.id}: {len(silk['hidden'])} silkscreen texts of the nudged parts are hidden "
                        f"({_named(sorted({entry['part'] for entry in silk['hidden']}))}): `silkscreen.hidden` names each")
    data["silkscreen"] = silk
    # A-117: None - KiCad named no starved relief the input does not have (or the proof itself answered it while it
    # chose between two attempts: then the proof's own word stands, A-112)
    data["thermal_reliefs"] = thermal if thermal is not None else data.get("thermal_reliefs")
    data["rule_area"] = _own_rule_area_said(project, board_path, one, warnings)
    if came:                                       # A-135: only where the board came with copper there
        data["copper_on_the_ground"] = came
    if reserve_module.in_force(one):                # A-105: what the area keeps free for the board, and whether it is free
        data["reservations"] = dict(reserve_module.told(one), free=not taken_rows)
    if not data["sound"]:                           # D-079
        shut = data["shut_in"]
        warnings.append(
            f"area {one.id}: " + ("proven for its own parts - " if not proof.failing else "")
            + f"NOT SOUND as a giant IC: {len(shut)} guest pad{'s' if len(shut) != 1 else ''} shut in "
              f"({_named(row['pad'] for row in shut)}) - a part that is not the area's stands on its ground, and no pin "
              f"of the area serves the net of that pad; the area is not locked: select the part into the area, give the "
              f"polygon a hole, or try V2-AREA-GUESTS (the guests' nets get pins)")
    if data["moved_parts"]:
        warnings.append(f"area {one.id}: {len(data['moved_parts'])} parts were nudged to open a path "
                        f"({_named(data['moved_parts'])}): `nudges` names each move")
    if data["skipped"]:
        warnings.append(f"area {one.id}: {len(data['skipped'])} nets were not laid - they live on a plane or region the "
                        f"board does not have yet, their pads leave by a via ({_named(str(entry.get('net')) for entry in data['skipped'])})")
    record = f"area_{one.id}.prove.json"
    files.append(record)
    data.update({"board": board_path.name, "out": str(out), "files": sorted(files), "input_sha256": input_sha256,
                 "board_sha256": sha256_of(board_path), "drc": asked, "gate": gate_said})
    write_json(out / record, dict(data, warnings=warnings, errors=errors, timing=proof.timing(), log=lines))
    return data, warnings, errors


def _ask_the_gate(project, out: Path, board_path: Path, proof, asked: dict, ready, moved: List[str], lines: List[str]) -> dict:
    """A-116 (D-063): THE PROOF ASKS THE GATE - pcbx.gate.judge, once, about the board `area prove` wrote: the input
    against that board, with the copper the proof laid as the run's new items, the parts it nudged as the moved ones
    and the ground planes the plan relies on as the promise (pcbx.rules.planes.commitment on the judge's own fill of
    the input - as a full run promises them). Only a board that is routed and passed KiCad's DRC is judged.
    pcbx.area.judged reads the verdict: a break of a hard rule on the proof's own copper -> failing rows of the proof
    (`Proof.refuse`: NOT PROVEN, each row names its rule); the counts that need the whole board are PUT OFF to the
    board-level job and named with what the board still owes (D-064); HR-OUT-03 is the proof's own comparison, with
    the exits set apart (D-039); what the input brought is `inherited` and blamed on nobody.
    -> `result.gate`: {"asked": False, "why"} | {"asked": True, "ok": None, "error"} | pcbx.area.judged.read's dict
    with "new_items" {tracks, vias} and "planes" (what was promised, what the plan relies on)."""
    import time

    from .. import classify, kicad
    from .. import gate as gate_module
    from ..board import Board
    from ..rules import planes as planes_module
    if not asked.get("asked"):
        return {"asked": False, "why": "KiCad's DRC was not asked (--no-drc): the gate judges a board KiCad has checked"}
    if not asked.get("ok"):
        return {"asked": False, "why": "KiCad's DRC refuses the routed board, or could not be asked: the gate is asked "
                                       "about a board that passed it"}
    if proof.failing:
        return {"asked": False, "why": "the area is not proven: nothing is judged that is not routed"}
    began = time.perf_counter()
    try:
        before_board = Board.load(project.pcb_path)
        known = {str(item.uuid) for item in [*before_board.tracks, *before_board.vias]}
        written = Board.load(board_path)
        new_items = {"tracks": [str(item.uuid) for item in written.tracks if str(item.uuid) not in known],
                     "vias": [str(item.uuid) for item in written.vias if str(item.uuid) not in known], "zones": []}
        work_dir = out / "work" / kicad.RUN_FOLDER_NAME / "gate"
        # the promise of the planes, as a full run makes it (pcbx.route.run): measured on the judge's own fill of the input
        filled_input = Board.load(gate_module.before_state(project.pcb_path, work_dir)["filled_board"])
        shares = planes_module.ground_shares(filled_input, planes_module.ground_nets_of(ready.classes))
        promise = planes_module.commitment(ready.layer_plan, shares)
        planes = {"plane_layers": list(promise["layers"]), "frees": False,
                  "width_planes": list((ready.rules or {}).get("planes") or [])}
        owner = classify.user_file(ready.project)[0].get("manufacturing")
        verdict = gate_module.judge(project.pcb_path, board_path, classes=ready.classes, currents=ready.currents,
                                    new_items=new_items, moved_parts=list(moved),
                                    profile=dict(owner) if isinstance(owner, dict) else None,
                                    work_dir=work_dir, planes=planes)
    except Exception as error:                     # the judge failed: said - never read as a pass
        traceback.print_exc(file=sys.stderr)
        return {"asked": True, "ok": None, "error": f"{type(error).__name__}: {str(error)[:300]}"}
    with_a_current = {net for net, entry in ((ready.rules or {}).get("nets") or {}).items()
                      if isinstance(entry, dict) and entry.get("amps")}
    leaving = [net for net, entry in proof.found["nets"].items() if entry["kind"] == "outgoing" and net in with_a_current]
    told = judged.read(verdict, leaving=leaving)
    told["new_items"] = {"tracks": len(new_items["tracks"]), "vias": len(new_items["vias"])}
    told["planes"] = {"plane_layers": planes["plane_layers"], "relied": list(promise.get("relied") or [])}
    rows = judged.failing(told)
    if rows:
        proof.refuse(rows)
    # (the judgement's seconds stand in the log alone: the result of a command carries no clock)
    lines.append(f"area {proof.given.id}: the gate ({told['by']}, {time.perf_counter() - began:.0f} s) " + (
        "names no break on the proof's copper" if told["ok"] else
        f"REFUSES the proof's copper - {', '.join(sorted({entry['rule'] for entry in told['breaks']}))}")
        + (f"; {len(told['put_off'])} via count(s) put off to the board-level job" if told["put_off"] else "")
        + (f"; set apart: {', '.join(told['set_apart'])}" if told["set_apart"] else "")
        + (f"; {told['inherited']} finding(s) the input brought" if told["inherited"] else ""))
    return told


def _prove_in(args, project, out: Path, kept: AreaSet, drawn: dict, where: str, lines: List[str]):
    """The engine's part of `area prove`: -> (the Proof, the area, the board that was written, the files written
    into `out` so far - names below `out` -, what the silkscreen step said, what was prepared - classes, currents,
    rules, layer plan: the gate is asked with them (A-116) -, the references of the parts a nudge moved)."""
    from .. import kicad
    from . import place as place_module
    from . import prove as prove_module
    from .select import Index

    work = project.copy_to(out / "work")
    _open_own_rule_area(work, args.id, kept, drawn, lines)
    ready = place_module.prepare(work)             # classes, currents, layer plan, rules - the rules of pcbx in the copy
    files = ready.write(out)
    index = Index(ready.project, classes=ready.classes)
    one = _area_named(args.id, kept, drawn, index, where)
    scratch = out / "work" / kicad.RUN_FOLDER_NAME / "prove"      # a folder named pcbx_out is no context of a project
    # the ground the area may not grow onto: every other area that shares a layer with it (the file's, and the rule
    # areas the board carries)
    others = {other.id: other for other in [*drawn.values(), *kept.areas] if other.id != one.id}
    off = [other.shape() for _id, other in sorted(others.items())
           if len(other.polygon) >= 3 and set(other.layers) & set(one.layers)]
    proof = prove_module.prove(ready.project, one, work_dir=scratch, index=index, classes=ready.classes,
                               rules=ready.rules, layer_plan=ready.layer_plan, time_limit_s=args.time_limit,
                               nudge=not args.no_nudge, grow=not args.no_grow, keep_off=off, log=lines.append,
                               ask_kicad=not args.no_drc)      # (D-077: one more try of a round stands by KiCad's word too)
    copied = kicad.copy_project_context(work.dir, out, work.name)
    files.extend(path.resolve().relative_to(out.resolve()).as_posix() for path in copied)
    board_path = proof.save(out / f"{project.name}.kicad_pcb")
    files.append(board_path.name)
    # a part that a nudge moved took its silkscreen texts with it: the same step as after a placement (HR-OUT-03)
    moved = [index.parts[key]["ref"] for key in proof.as_dict()["moved_parts"] if key in index.parts]
    silk = _silkscreen(project, ready.project, board_path, out, moved, lines)
    return proof, one, board_path, files, silk, ready, moved


def _join(args):
    """`pcbx area join`: -> (result, warnings, errors). THE BOARD-LEVEL JOB between the proven areas of the area file
    (pcbx.area.join, task A-104): v1's whole route stage under a closure, on the board `area prove` wrote last. The
    run folder IS the stage's own (run.json, log.txt, report.md, the board it published with its project); the area
    file and area_join.json are written beside them. What every giant IC holds is compared before and after."""
    import shutil

    from ..run import sha256_of, write_json
    from . import join as join_module

    project, kept, _drawn, where, out, input_sha256 = _opened(args, "join")
    if not kept.areas:
        raise AreaError(f"the board-level job needs the areas `pcbx area prove` wrote: {where}")
    shutil.rmtree(out / "changed", ignore_errors=True)     # (what an earlier run into this folder set aside)
    came = Path(args.before) if args.before else None
    lines: List[str] = []
    joined = _engine(lambda: join_module.join(project.pcb_path, kept.areas, out=out, came=came,
                                              time_limit_s=args.time_limit, log=lines.append))
    data = joined.as_dict()
    warnings: List[str] = list(data["notes"])
    errors: List[dict] = []
    files: List[str] = []
    board_name = None
    if sha256_of(project.pcb_path) != input_sha256:
        errors.append({"code": "bug", "message": f"the input board {project.pcb_path.name} changed during the run (HR-OUT-01)"})
    if joined.state == "refused":
        gate = data["stage"]["gate"] if isinstance(data["stage"]["gate"], dict) else {}
        breaks = list(gate.get("breaks") or [])
        errors.append({"code": "refused", "breaks": breaks,
                       "message": "the judge of the route stage refuses the board"
                                  + (": " + "; ".join(f"{entry.get('rule')}: {entry.get('detail')}" for entry in breaks[:3]) if breaks else "")
                                  + (f" (and {len(breaks) - 3} more)" if len(breaks) > 3 else "")
                                  + " - no board is published (REFUSED.md in the run folder names each finding)"})
    elif joined.state == "changed":                # never a result: the board the stage published is set aside
        aside = out / "changed"
        aside.mkdir(exist_ok=True)
        shutil.move(str(joined.board_path), str(aside / joined.board_path.name))
        names = [entry["id"] for entry in data["areas"] if entry["unchanged"] is False]
        errors.append({"code": "bug", "areas": names, "copper": data["copper"],
                       "message": f"the board-level job CHANGED what the proven areas hold: {len(names)} giant ICs hold "
                                  f"something else than before ({_named(names) or 'none'}), {len(data['copper']['gone'])} "
                                  f"locked tracks and vias are gone and {len(data['copper']['changed'])} altered - "
                                  f"`areas[].changed` and `copper` name each; the board is set aside in changed/ and is no "
                                  f"result"})
    else:
        board_name = joined.board_path.name
        areas_name = f"{joined.board_path.stem}{AreaSet.FILE_SUFFIX}"
        kept.save(out / areas_name)                # the areas go on as they are, beside the board they hold on
        files.append(areas_name)
    if joined.state == "open":
        missed = [entry for entry in data["exits"] if not entry["ok"]]
        nets = sorted(set(data["nets_open"]) | {entry["net"] for entry in missed})
        errors.append({"code": "open", "nets": nets,
                       "message": f"{data['connections']['open']} of {data['connections']['total']} connections are open "
                                  f"and {len(missed)} pin{'s' if len(missed) != 1 else ''} of the giant ICs "
                                  f"{'are' if len(missed) != 1 else 'is'} not met ({_named(nets)}) - open_nets.csv in "
                                  f"the run folder has a row for every open connection, `exits` says why a pin is not met"})
    said = data["closure"]
    if said.get("unserved"):
        warnings.append(f"{len(said['unserved'])} pads stand in a closed polygon and no exit of their net serves them "
                        f"({_named(row['pad'] for row in said['unserved'])}): nothing of the board is laid into a proven "
                        f"area - `closure.unserved` names each")
    if said.get("through"):
        warnings.append(f"copper of the board meets the copper of an area at more than one place on {len(said['through'])} "
                        f"nets ({_named(row['net'] for row in said['through'])}): a current of the board has a way through "
                        f"the area (D-076) - `closure.through` names each place")
    if said.get("blamed"):
        warnings.append(f"the stage's judge named {len(said['blamed'])} locked tracks and vias of the areas "
                        f"({_named(sorted({str(row['rule']) for row in said['blamed']}))}): they stay where they are - "
                        f"`closure.blamed` names each")
    if said.get("inside"):
        warnings.append(f"the stage's own measure names {len(said['inside'])} items of its copper in a closed polygon - "
                        f"`closure.inside`")
    record = "area_join.json"
    files.append(record)
    data.update({"board": board_name, "out": str(out), "files": sorted(files), "input_sha256": input_sha256,
                 "board_sha256": sha256_of(out / board_name) if board_name else None})
    write_json(out / record, dict(data, warnings=warnings, errors=errors, timing=joined.timing(), log=lines))
    return data, warnings, errors


_COMMANDS = {"blocks": _blocks, "select": _select, "define": _define, "reserve": _reserve, "list": _list, "place": _place,
             "prove": _prove, "join": _join}


def run(args) -> int:
    """Run one `pcbx area ...` command from its parsed arguments; prints the envelope, returns the exit code."""
    command = f"area {args.area_command}"
    for switch in SWITCHES_OF.get(args.area_command, (SWITCH,)):
        if not improve.on(switch):
            what = "the area commands are" if switch == SWITCH else f"`{command}` is"
            return _emit(command, errors=[{"code": "input", "switch": switch,
                                           "message": f"{what} a change of v2 behind the switch {switch}: "
                                                      f"it is neither kept nor tried (PCBX_TRY={switch})"}])
    try:
        answer = _COMMANDS[args.area_command](args)
    except _Stop as stop:
        return _emit(command, errors=[{"code": stop.code, "message": str(stop)}])
    except (AreaError, OSError) as error:
        return _emit(command, errors=[{"code": "input", "message": str(error)}])
    except ValueError as error:                    # ProjectError, BoardError, PlaceError: the input cannot be used
        return _emit(command, errors=[{"code": "input", "message": f"{type(error).__name__}: {error}"}])
    except Exception as error:                     # a bug: the traceback goes to stderr, its last line into the document
        traceback.print_exc(file=sys.stderr)
        return _emit(command, errors=[{"code": "bug", "message": f"{type(error).__name__}: {error}"}])
    if isinstance(answer, tuple):                  # (result, warnings, errors): a command that has more to say
        result, warnings, errors = answer
        return _emit(command, result=result, warnings=warnings, errors=errors)
    return _emit(command, result=answer)


def main(argv: Optional[List[str]] = None) -> int:
    """`python -m pcbx.area blocks <project>`: the group on its own."""
    parser = argparse.ArgumentParser(prog="pcbx", description="pcbx area - the areas of a board (v2).")
    add_parser(parser.add_subparsers(dest="command", required=True, metavar="area"))
    return run(parser.parse_args(["area"] + list(sys.argv[1:] if argv is None else argv)))


__all__ = ["add_parser", "run", "main", "dumps"]
