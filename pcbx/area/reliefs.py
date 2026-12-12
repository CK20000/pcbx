"""
pcbx.area.reliefs - a thermal relief that the PLACED area starves is mended with copper, as the full run mends it
(task A-113; a step of `pcbx area place`, behind that command's switches) - and one that the PROOF's own copper
starves, by the same code (task A-117; a step of `pcbx area prove`: the exits' dangling ends set apart).

    asked, told = reliefs.kicads_word(out, name, input_board, board_path, ready, log=lines.append)     # place, prove

WHY. A pad inside a pour of its own net is joined to it by spokes, and the board's rule wants a minimum number of
them (KiCad's default: 2). A placement can leave a pad with one - the pads of its neighbours close the other ways -
and KiCad names it `starved_thermal`. Where the project counts that as an error, `area place` REFUSED the board for
it: the CHECKER's finding of 2026-12-07 19:38 (C-603's measure) - public_rp2040_minimal, the regulator and the
memory in a pentagon, U2.8 of +3V3 on F.Cu with one spoke where the project asks for two. The same placement inside
`pcbx all` is no refusal: there the placement stage and the last stage answer such a pad with copper
(pcbx.place.run._prejudge, pcbx.route.run._spoke_the_rest), and KiCad counts it. What they do is done here, BY
THEIR OWN CODE:

  * A TRACK KiCad COUNTS AS ONE MORE SPOKE (a "manual spoke", pcbx.place.mend.Spokes: to a pad of the net beside
    it, out of the pad where the pour has no spoke, or - the last thing tried - along the pour's own spoke), at the
    width rules.json gives the connection it is (pcbx.route.run._spoke_by_pad: the pad's own current for a short
    track onto its pour, the net's current for a conductor to another pad, never narrower than the pour's own spoke
    where the pad allows it), checked by the router's exact check;
  * where the pad's spokes end on a piece of its pour that hangs on THAT PAD ALONE (KiCad: '... spokes connected to
    isolated island'): ONE via of the net inside that piece, onto the net's copper on another layer
    (pcbx.route.islands.join_pad, C-609, behind its switch V2-ISLAND-VIA as in the last stage) - a track onto such
    a piece joins it to nothing more.

Both are looked for on the board AS KiCad FILLED IT for the comparison that named the pad (what KiCad counts, it
counts on that fill), with a router of the last stage built on that fill (`find`), and laid - the same pieces - on
the board the command wrote (`lay`). MEASURED on the CHECKER's refused board before this was written (2026-12-07,
scratch job a113_look): U2.8 gets one track of 0.3 mm to U1.2, the regulator's output pad 1.84 mm beside it; KiCad
names the pad no more, no type of error more, 99 connections open as before.

THEN KiCad IS ASKED ONCE MORE, AND KiCad DECIDES (`settle`): the mended board stands when its DRC names fewer
starved reliefs than the board as it was written, no type of error more than that board and not one connection more
open; else every piece is taken back and the board stands as it was written. The command's verdict is, as before,
the comparison of the board that stands with the input: a pad that could not be mended is refused as before, and
the refusal names the pad with the reason that is true of it (`still`).

Nothing here changes a pad, a zone or a rule, and nothing is excluded from the DRC. The copper is not locked: it is
copper of the placement, as the manual spokes of `pcbx place` are. Whatever goes wrong while the answer is looked
for or laid costs the run nothing: the board stands as it was written, and `why` says what went wrong.
"""
from __future__ import annotations

import json
import re
import shutil
import sys
import traceback
from collections import Counter
from pathlib import Path
from typing import Callable, List, Optional, Tuple

TYPE = "starved_thermal"
ISLAND = "isolated island"          # KiCad's words for spokes that end on a piece of pour nothing else holds
ISLAND_SWITCH = "V2-ISLAND-VIA"     # pcbx.route.islands.join_pad (C-609) stands behind it, here as in the last stage
ALONG = "along the pour's spoke"    # pcbx.place.mend's word for the last kind of manual spoke
SEED = "area-reliefs"               # the uuids of the pieces depend on the board that was written and on this word
_PAD = re.compile(r"[Pp]ad (\S+) \[(.*?)\] of (\S+)")
_LAYER = re.compile(r"layer ([A-Za-z0-9_.]+)")
_ON = re.compile(r" on ([A-Za-z0-9_.]+)")


def scratch_of(out) -> Path:
    """The scratch of this step below a run folder: inside the working copy, in a folder of the name pcbx never
    takes for the context of a project - removed with `work` before the next run (pcbx.area.runfolder)."""
    from .. import kicad
    return Path(out) / "work" / kicad.RUN_FOLDER_NAME / "reliefs"


def filled_copy(out, board_name: str) -> Path:
    """Where the board KiCad filled for the comparison is kept for a mend: `drc_compare(again={"filled": ...})`."""
    return scratch_of(out) / "filled" / board_name


def named(entry: dict) -> dict:
    """{"pad", "net", "layer"} of a `starved_thermal` finding, read from KiCad's own words ('Pad 8 [+3V3] of U2 on
    F.Cu', 'PTH pad 8 [GND] of J5'; the layer from '(layer F.Cu; ...)' or from the pad's words). A finding that
    names no pad: pad "" - it is counted all the same."""
    layer = None
    found = _LAYER.search(str(entry.get("description", "")))
    if found:
        layer = found.group(1)
    for item in entry.get("items") or []:
        described = str(item.get("description", "")) if isinstance(item, dict) else ""
        pad = _PAD.search(described)
        if pad:
            on = _ON.search(described[pad.end():])
            return {"pad": f"{pad.group(3)}.{pad.group(1)}", "net": pad.group(2), "layer": layer or (on.group(1) if on else None)}
    return {"pad": "", "net": None, "layer": layer}


def newly(before_report: dict, after_report: dict) -> List[dict]:
    """KiCad's `starved_thermal` errors of a board that the input does not have (pcbx.place.mend.new_findings: only
    where the board has MORE of them than the input, told apart by the items they name), in pcbx's own order - by
    the pad, never as KiCad's report lists them (pcbx.route.run._in_fixed_order, B-342)."""
    from ..place import mend as mend_module
    from ..route import run as route_run
    fresh = [entry for entry in mend_module.new_findings(before_report, after_report) if entry.get("type") == TYPE]
    return route_run._in_fixed_order(fresh)


def counts(report: dict) -> Counter:
    """KiCad's errors of a report by type (excluded findings and warnings are no errors)."""
    from ..place import mend as mend_module
    return Counter(str(entry.get("type")) for entry in mend_module.errors_of(report))


def find(filled_path, before_report: dict, after_report: dict, in_force, classes: dict, rules: dict,
         layer_plan: Optional[dict], log: Optional[Callable[[str], None]] = None) -> dict:
    """What answers the pads KiCad names starved on the placed board and not on the input, looked for on the board
    as KiCad filled it (`filled_path`: the judge's own fill of the board the command wrote).
    in_force     the working copy with the rules of pcbx in its project files (pcbx.area.place.prepare): what the
                 exact check obeys
    classes, rules, layer_plan     classes.json, rules.json and layer_plan.json of the run
    -> {"starved": pads asked, "mended": [{"pad", "net", "layer", "how", "to", "tracks", "vias", ...}], "left":
        [{"pad", "net", "layer", "why", "said"}], "pieces": [the tracks and vias to lay, in the order they were found:
        {"kind": "track", "net", "layer", "start", "end", "width"} | {"kind": "via", "net", "at", "size", "drill",
        "layers"}]} - nothing is written; the board that was read is a copy in the run's scratch."""
    from .. import classify, improve
    from ..board import Board
    from ..designrules import Rules
    from ..place import mend as mend_module
    from ..route import run as route_run
    from ..route import tabs as tabs_module
    from ..route.core import Router, Transaction

    log = log or (lambda text: None)
    fresh = newly(before_report, after_report)
    told = {"starved": len(fresh), "mended": [], "left": [], "pieces": []}
    if not fresh:
        return told
    filled = Board.load(filled_path)
    design = Rules(filled, in_force.pro, in_force.dru)
    owner = classify.user_file(in_force)[0].get("manufacturing")
    in_pad, in_tabs = tabs_module.read(dict(owner) if isinstance(owner, dict) else None)
    router = Router(filled, design, rules, layer_plan, in_pad=in_pad, log=log)      # as the last stage builds its own
    if in_tabs:
        router.exact.tabs = tabs_module.pads(filled)
    router.keep_out_crystals(classes or {})                 # HR-SI-06: nothing of another net under a crystal
    router.need_reference(classes or {})                    # HR-SI-02: the reference copper of the fast nets stays whole
    spokes = mend_module.Spokes(filled, design, classes)
    nets = (rules or {}).get("nets") or {}
    by_neck = bool(improve.on("L-734"))                      # the switches of the last stage, asked as it asks them
    served: set = set()
    for entry in fresh:
        said = str(entry.get("description", ""))
        row = named(entry)
        row["pad"] = row["pad"] or "a pad pcbx cannot find"
        try:
            pad, layer, zone = mend_module.starved_pad(entry, spokes.pads, filled)
            if pad is None or layer is None:
                told["left"].append(dict(row, why="pcbx finds no pad of the board for KiCad's finding", said=said[:160]))
                continue
            row = {"pad": str(pad.name), "net": pad.net, "layer": layer}
            if pad.name in served:                           # its answer (or the track of its neighbour that ends on it)
                continue                                     # stands already: KiCad's next check says whether it counts
            if ISLAND in said:
                island = None
                if improve.on(ISLAND_SWITCH):
                    from ..route import islands as islands_module
                    island = islands_module.join_pad(router, filled, pad, layer)
                if island is not None and island["vias"]:
                    vias = list(island["vias"])
                    told["pieces"] += [{"kind": "via", "net": via.net, "at": [float(via.x), float(via.y)], "size": float(via.size),
                                        "drill": float(via.drill), "layers": [str(name) for name in via.layer_pair]} for via in vias]
                    told["mended"].append(dict(row, how="a via of the net in the piece of its pour that hangs on this pad alone",
                                               to="", tracks=0, vias=len(vias),
                                               at=[[round(float(via.x), 4), round(float(via.y), 4)] for via in vias],
                                               size_mm=float(vias[0].size), drill_mm=float(vias[0].drill)))
                    served.add(pad.name)
                    log(f"starved thermal relief of {pad.name} ({pad.net}, {layer}): its spokes end on a piece of its pour that "
                        f"hangs on this pad alone - {len(vias)} via(s) of {pad.net} ({float(vias[0].size):g} / "
                        f"{float(vias[0].drill):g} mm) join that piece to the net's copper on another layer ({ISLAND_SWITCH})")
                    continue
                why = ("its spokes end on a piece of its pour that hangs on this pad alone - a track onto that piece joins "
                       "it to nothing more; ")
                why += (f"no via joins it to the net either: {island['why']}" if island is not None else
                        f"the via that would join it stands behind the switch {ISLAND_SWITCH}, which is off")
                told["left"].append(dict(row, why=why, said=said[:160]))
                log(f"starved thermal relief of {pad.name} ({pad.net}, {layer}): not mended - {why}")
                continue
            of_net = nets.get(pad.net) or {}
            amps = of_net.get("amps")
            done, pieces, asked, current, manual, tried, why_not, asked_for = route_run._spoke_by_pad(
                router, spokes, filled, pad, layer, zone, by_neck=by_neck)
            ended = ""
            if not pieces and amps and pad.name in (of_net.get("pad_amps") or {}) and improve.on("L-747"):
                second = route_run._spoke_by_pad(router, spokes, filled, pad, layer, zone, by_neck=by_neck, nearer=True)
                if second[1]:                                # L-747: the same track, ended nearer to the pad
                    done, pieces, asked, current, manual, tried, why_not, asked_for = second
                    ended = "; ended nearer to the pad than pcbx.place.mend drew it (L-747)"
            if not pieces:
                why = "; ".join(f"{how}: {text}" for how, text in sorted(why_not.items())) or \
                    ("no track from the pad to its pour passes the exact check"
                     + (f" (tried: {', '.join(sorted(tried))})" if tried else ""))
                told["left"].append(dict(row, why=why, said=said[:160]))
                log(f"starved thermal relief of {pad.name} ({pad.net}, {layer}): not mended - {why}")
                continue
            transaction = Transaction(router)
            try:
                transaction.lay(pieces)
            except Exception:
                transaction.rollback()                       # nothing of a spoke that could not be laid whole stays
                raise
            laid = transaction.commit()                      # on the copy: the next pad is checked against it
            if not laid:                                     # Transaction.lay lays a piece once: this track is there already
                told["left"].append(dict(row, why="the track from the pad to its pour is there already, and KiCad does "
                                                  "not count it as a spoke", said=said[:160]))
                continue
        except Exception as error:                           # a helper of another module: this pad stays as it is
            traceback.print_exc(file=sys.stderr)
            told["left"].append(dict(row, why=f"its answer could not be looked for ({type(error).__name__}: {str(error)[:120]})",
                                     said=said[:160]))
            log(f"starved thermal relief of {row['pad']}: not mended ({type(error).__name__}: {str(error)[:200]})")
            continue
        served.add(pad.name)
        if done.get("to"):
            served.add(str(done["to"]))
        told["pieces"] += [{"kind": "track", "net": item.net, "layer": item.layer,
                            "start": [float(item.start[0]), float(item.start[1])],
                            "end": [float(item.end[0]), float(item.end[1])], "width": float(item.width)} for item in laid]
        width = max(float(item.width) for item in laid)
        told["mended"].append(dict(row, how=str(done["how"]), to=str(done.get("to") or ""), tracks=len(laid), vias=0,
                                   width_mm=round(width, 4), rules_mm=round(float(asked), 4), asked_for=asked_for,
                                   amps=current if amps else None,
                                   read_as="the pad's connection" if manual else "a conductor of the net"))
        where = f"to {done['to']}" if done.get("to") else str(done["how"])
        log(f"starved thermal relief of {pad.name} ({pad.net}, {layer}): a manual spoke {where}, {len(laid)} track(s) of "
            f"{width:g} mm (rules.json asks {float(asked):g} mm for {asked_for}){ended}")
    return told


def lay(board_path, pieces: List[dict], target) -> Path:
    """The pieces on the board the command wrote, written as the NEW file `target` (the board that is loaded is never
    written: HR-OUT-01). Everything else of the file stays byte for byte; the uuids of the pieces depend on that
    board's bytes and on nothing else. Not locked: copper of the placement."""
    from ..board import Board
    board = Board.load(board_path)
    board.seed_uuids(SEED)
    for piece in pieces:
        if piece["kind"] == "track":
            board.add_track(piece["net"], piece["layer"], tuple(piece["start"]), tuple(piece["end"]), float(piece["width"]))
        else:
            board.add_via(piece["net"], tuple(piece["at"]), float(piece["size"]), float(piece["drill"]),
                          tuple(piece["layers"]) if piece.get("layers") else None)
    target = Path(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    return board.save(target, apply_moves=False)


def worse(first: dict, second: dict, first_report: dict, second_report: dict) -> str:
    """Why the mended board does not stand, in words - "" where it does: KiCad names FEWER starved reliefs on it than
    on the board as it was written, no type of error more than on that board and not one connection more open.
    `first`, `second`: the two comparisons with the input (pcbx.area.runfolder.drc_compare); the reports: KiCad's own
    of the board as written and of the mended board."""
    had, have = counts(first_report), counts(second_report)
    if have.get(TYPE, 0) >= had.get(TYPE, 0):
        return (f"KiCad names {have.get(TYPE, 0)} starved thermal relief(s) on the mended board, {had.get(TYPE, 0)} on the "
                f"board as it was written: the copper mended none")
    more = {kind: (had.get(kind, 0), count) for kind, count in sorted(have.items()) if count > had.get(kind, 0)}
    if more:
        return ("KiCad's DRC names errors on the mended board that the board as it was written does not have: "
                + ", ".join(f"{kind} {before} -> {after}" for kind, (before, after) in more.items()))
    open_before, open_after = int(first["unconnected"][1]), int(second["unconnected"][1])
    if open_after > open_before:
        return f"{open_after} connections are open on the mended board, {open_before} on the board as it was written"
    return ""


def still_starved(before_report: dict, after_report: dict, left: List[dict], default: str) -> List[dict]:
    """The pads KiCad names starved on the board that STANDS and not on the input: [{"pad", "net", "layer", "why"}] -
    `why` is the reason `find` gave for the pad (`left`), else `default`."""
    reasons = {(row.get("pad"), row.get("layer")): row.get("why") for row in left}
    by_pad = {row.get("pad"): row.get("why") for row in left}
    out, seen = [], set()
    for entry in newly(before_report, after_report):
        row = named(entry)
        row["pad"] = row["pad"] or "a pad pcbx cannot find"
        key = (row["pad"], row["layer"])
        if key in seen:
            continue
        seen.add(key)
        out.append(dict(row, why=reasons.get(key) or by_pad.get(row["pad"]) or default))
    return out


def settle(out, name: str, input_board, board_path, asked: dict, again: dict, ready, log: Optional[Callable[[str], None]] = None,
           compare: Optional[Callable[..., dict]] = None, finder: Optional[Callable[..., dict]] = None) -> Tuple[dict, dict]:
    """KiCad named starved thermal reliefs on the board `area place` wrote that the input does not have (`asked`: that
    first comparison, pcbx.area.runfolder.drc_compare with `again`). They are answered with copper (`find`, `lay`),
    KiCad is asked ONCE more (`compare` with the same `again`: the input is not asked again), and the mended board
    stands only where KiCad says it is the better board (`worse`); else `board_path` and KiCad's report of it are
    again what they were.
    out, name      the run folder and the name of the comparison's reports in it (<name>.drc_before.json, ...)
    again          {"before": KiCad's reading of the input, "filled": the board KiCad filled for the first comparison}
    ready          pcbx.area.place.Prepared of the run: the copy in force, classes, rules, layer plan
    compare, finder    for the tests: stand-ins for drc_compare and `find` (KiCad and the router are not asked)
    -> (the comparison of the board that STANDS with the input,
        {"starved": pads KiCad named newly, "kept": the mended board stands, "mended": [what each pad got],
         "left": [the pads no answer was found for, each with its reason], "still": [the pads KiCad names starved on
         the board that stands and not on the input - each with its reason], "kicad_asked_again": bool, "why": why
         the mended board does not stand ("" where it does, or where nothing was laid)}).
    Never raises: what goes wrong is `why`, and the board stands as it was written."""
    from .runfolder import drc_compare
    log = log or (lambda text: None)
    compare = compare or drc_compare
    finder = finder or find
    out, board_path = Path(out), Path(board_path)
    scratch = scratch_of(out)
    told = {"starved": 0, "kept": False, "mended": [], "left": [], "still": [], "kicad_asked_again": False, "why": ""}
    reports = [out / report for report in asked["reports"]]
    before_report: dict = {}
    first_report: dict = {}
    not_found = "no answer was found for it"
    try:
        before_report = json.loads(reports[0].read_text(encoding="utf-8"))
        first_report = json.loads(reports[1].read_text(encoding="utf-8"))
        told["starved"] = len(newly(before_report, first_report))
        found = finder(again["filled"], before_report, first_report, ready.project, ready.classes, ready.rules,
                       ready.layer_plan, log=log)
        told["left"] = list(found["left"])
    except Exception as error:                               # the answer could not be looked for: the board stands
        traceback.print_exc(file=sys.stderr)
        told["why"] = f"the answer could not be looked for ({type(error).__name__}: {str(error)[:200]})"
        told["still"] = _still(before_report, first_report, told["left"], told["why"])
        log(f"starved thermal reliefs: {told['why']} - the board stands as it was written")
        return asked, told
    if not found["pieces"]:
        told["still"] = _still(before_report, first_report, told["left"], not_found)
        log(f"starved thermal reliefs: {told['starved']} pad(s) KiCad names newly, no copper answers any of them - the "
            f"board stands as it was written")
        return asked, told
    kept_board = scratch / "as_written" / board_path.name
    kept_report = scratch / "as_written" / reports[1].name
    taken_back = "its answer was taken back with the mended board"

    def back(why: str) -> Tuple[dict, dict]:
        """The board and KiCad's report of it are again what they were before the pieces were laid."""
        shutil.copyfile(kept_board, board_path)
        shutil.copyfile(kept_report, reports[1])
        told["why"] = why
        told["left"] = told["left"] + [dict({key: row[key] for key in ("pad", "net", "layer")}, why=f"{taken_back}: {why}")
                                       for row in found["mended"]]
        told["still"] = _still(before_report, first_report, told["left"], f"{taken_back}: {why}")
        log(f"starved thermal reliefs: the mended board does not stand - {why}; every piece is taken back, the board "
            f"stands as it was written")
        return asked, told

    try:
        kept_board.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(board_path, kept_board)
        shutil.copyfile(reports[1], kept_report)
        mended = lay(board_path, found["pieces"], scratch / "mended" / board_path.name)
        shutil.copyfile(mended, board_path)
    except Exception as error:
        traceback.print_exc(file=sys.stderr)
        if kept_board.is_file() and kept_report.is_file():
            return back(f"the pieces could not be laid on the board ({type(error).__name__}: {str(error)[:200]})")
        told["why"] = f"the pieces could not be laid on the board ({type(error).__name__}: {str(error)[:200]})"
        told["still"] = _still(before_report, first_report, told["left"], told["why"])
        return asked, told
    try:
        second = compare(out, name, input_board, board_path, again=again)
        told["kicad_asked_again"] = True
        second_report = json.loads(reports[1].read_text(encoding="utf-8"))
        why = worse(asked, second, first_report, second_report)
    except Exception as error:                               # KiCad could not be asked about the mended board
        traceback.print_exc(file=sys.stderr)
        return back(f"KiCad's DRC could not be asked about the mended board ({type(error).__name__}: {str(error)[:200]})")
    if why:
        return back(why)
    told["kept"] = True
    told["mended"] = list(found["mended"])
    told["still"] = _still(before_report, second_report, told["left"],
                           "it got its answer, or the track of a neighbour ends on it, and KiCad still counts it starved")
    log(f"starved thermal reliefs: {len(told['mended'])} of the {told['starved']} pad(s) KiCad named newly are mended "
        f"({', '.join(row['pad'] for row in told['mended'])}); KiCad was asked once more and names "
        f"{len(told['still'])} of them still")
    return second, told


def kicads_word(out, name: str, input_board, board_path, ready, log: Optional[Callable[[str], None]] = None,
                exits=None) -> Tuple[dict, Optional[dict]]:
    """KiCad's DRC OF THE BOARD A COMMAND WROTE, AGAINST ITS INPUT - with a thermal relief that the command's own
    work starved ANSWERED BEFORE THE VERDICT (`settle`; tasks A-113, A-117). The ONE question of `pcbx area place`, of
    `pcbx area prove` and of the proof's own choice between two attempts (pcbx.area.prove):
    exits          an area's PROOF alone (D-039): the proof's pins - a dangling track end that is one of its exits
                   is set apart, in the first question and in the one the mend asks
    ready          what `settle` reads: `.project` (the copy in force), `.classes`, `.rules`, `.layer_plan`
    -> (pcbx.area.runfolder.drc_compare's answer for the board that STANDS, what `settle` told - None where KiCad
        named no starved relief that the input does not have).
    Raises what the first question raises (KiCad could not be asked - the caller says so); `settle` never raises."""
    from .runfolder import drc_compare

    def compare(folder, label, before, after, again=None):
        return drc_compare(folder, label, before, after, exits=exits, again=again)

    again = {"filled": filled_copy(out, Path(board_path).name)}      # KiCad's fill of the result, for a mend
    asked = compare(out, name, input_board, board_path, again=again)
    if TYPE not in asked["added"]:
        return asked, None
    return settle(out, name, input_board, board_path, asked, again, ready, log=log, compare=compare)


def _still(before_report: dict, after_report: dict, left: List[dict], default: str) -> List[dict]:
    """`still_starved`, and never an error of its own: reports that cannot be read name no pad."""
    try:
        return still_starved(before_report, after_report, left, default)
    except Exception:
        traceback.print_exc(file=sys.stderr)
        return []


def refusal(still: List[dict]) -> str:
    """What the refusal of `area place` says of the starved reliefs that are left: every pad by its name, with the
    reason that is true of it."""
    if not still:
        return ""
    return "starved thermal reliefs that are not mended: " + "; ".join(
        f"{row['pad']} ({row.get('net')}, {row.get('layer')}): {row.get('why')}" for row in still)


__all__ = ["ALONG", "TYPE", "counts", "filled_copy", "find", "kicads_word", "lay", "named", "newly", "refusal",
           "scratch_of", "settle", "still_starved", "worse"]
