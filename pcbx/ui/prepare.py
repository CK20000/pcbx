"""
pcbx.ui.prepare - a COPY of the project made ready for a run, from the ticks of the page (the owner's order no. 49).

    prepare.place_again(board, out_dir, mode="parts"|"all") -> Path     the copy's board: its parts lie OFF the board
    prepare.outline(board, out_dir, width, height) -> Path              the copy's board with an outline drawn
    prepare.add_missing(board, out_dir, ref, lib_id) -> Path            the copy's board with a part of the schematic
                                                                        that the board lacks added beside the outline

Why (the owner's test of 2026-12-12): `pcbx place` gives a place only to parts that lie OUTSIDE the outline, and a
board fresh from "Update PCB from Schematic" has them all inside. 'Place all parts again' lifts them off the board
in a copy - in rows beside the outline, as tools/make_benchmark.py build_place lays the benchmark's inputs - and
takes the tracks and vias of their nets with them, so the run places them where they belong electrically.

Which parts are lifted is ONE rule, pcbx.ui.facts.can_lift (the health check says the same before the run):
    parts   every part the placer counts movable
    all     connectors, switches, test points, antennas and edge parts too
    never   a locked part, a part the profile fixes, a carrier of the outline, a hole or a drawing on the board

A lifted part keeps its side (a through-hole part on the back stays there) and lies at 0 degrees; the placer turns
it. Locked tracks and vias stay (pcbx never rips locked copper). The zones stay, their fills are dropped (KiCad
fills them again). What was done is written beside the board as place_again.json.

Nothing here writes the given project (HR-OUT-01): out_dir must be a new or empty folder.
"""
from __future__ import annotations

import json
import math
import re
from pathlib import Path
from typing import Dict, List, Tuple

MODES = ("parts", "all")
PILE_OFFSET_MM = 10.0          # the pile begins this far right of the outline (tools/make_benchmark.py build_place)
PILE_GAP_MM = 2.0              # between two parts of the pile, and between two of its columns
PILE_HEIGHT_MIN_MM = 60.0      # a column of the pile is as high as the board, at least this
REPORT_NAME = "place_again.json"
OUTLINE_REPORT_NAME = "outline.json"
ADD_REPORT_NAME = "add_missing.json"
ADD_GAP_MM = 2.0               # between two added parts, one above the other


class PrepareError(ValueError):
    """What was asked cannot be prepared; the message says why and what to do."""


def _natural(ref: str):
    return [(0, int(piece), "") if piece.isdigit() else (1, 0, piece) for piece in re.findall(r"\d+|\D+", ref or "")]


def _new_folder(out_dir: Path, project_dir: Path) -> None:
    if out_dir.resolve() == project_dir.resolve():
        raise PrepareError("the prepared copy must be in another folder than the project (HR-OUT-01)")
    if out_dir.exists() and any(out_dir.iterdir()):
        raise PrepareError(f"the folder {out_dir} is not empty: name another one for the copy")


def choose(model, mode: str) -> Tuple[List[str], Dict[str, List[str]]]:
    """(the parts lifted off the board, {part kept: why}) for a mode - by pcbx.ui.facts.can_lift."""
    from .facts import can_lift
    lifted: List[str] = []
    kept: Dict[str, List[str]] = {}
    for ref, part in model.parts.items():
        if can_lift(part, mode):
            lifted.append(ref)
        else:
            kept[ref] = list(part.reasons) or ["kept"]
    return sorted(lifted, key=_natural), dict(sorted(kept.items(), key=lambda entry: _natural(entry[0])))


def _bounds(fp) -> Tuple[float, float, float, float]:
    try:
        bounds = tuple(float(value) for value in fp.courtyard().bounds)
    except Exception:
        bounds = ()
    if len(bounds) != 4 or not all(math.isfinite(value) for value in bounds):
        return fp.x, fp.y, fp.x, fp.y
    return bounds


def place_again(board_path, out_dir, mode: str = "parts") -> Path:
    """A COPY of the project of `board_path` in `out_dir` whose liftable parts lie off the board beside the outline,
    the copper of their nets taken off. Returns the copy's board file. Raises PrepareError when the board has no
    outline (draw one first: outline()) or no part can be lifted."""
    from .. import kicad
    from ..place.model import Model
    from ..project import Project
    if mode not in MODES:
        raise PrepareError(f"'place again' is one of {', '.join(MODES)}, not {mode!r}")
    board_path, out_dir = Path(board_path), Path(out_dir)
    project = Project.open(board_path)
    _new_folder(out_dir, project.dir)
    board = project.board()
    if board.outline is None:
        raise PrepareError("the board has no outline (one closed shape on Edge.Cuts): parts cannot be laid beside "
                           "it - draw the outline first")
    model = Model.open(project)
    lifted, kept = choose(model, mode)
    if not lifted:
        raise PrepareError(f"no part can be placed again: all {len(model.parts)} parts are locked or fixed "
                           f"({', '.join(sorted({why for reasons in kept.values() for why in reasons}))})")
    lifted_set = set(lifted)

    # the copper of their nets: tracks and vias (not the locked ones), teardrops; every zone's saved fill
    nets = {net for ref in lifted for net in board.fp(ref).nets()}
    removed = {"tracks": 0, "vias": 0, "teardrops": 0, "fills": 0, "locked_kept": 0}
    for track in list(board.tracks):
        if track.net in nets:
            if track.locked:
                removed["locked_kept"] += 1
            else:
                board.remove(track)
                removed["tracks"] += 1
    for via in list(board.vias):
        if via.net in nets:
            if via.locked:
                removed["locked_kept"] += 1
            else:
                board.remove(via)
                removed["vias"] += 1
    for zone in list(board.zones):
        if zone.teardrop and zone.footprint is None and zone.net in nets:
            board.remove(zone)
            removed["teardrops"] += 1
    removed["fills"] = board.clear_fills()

    # the pile: columns of parts right of the outline (and of every part that stays), natural order, 0 degrees
    x0, y0, x1, y1 = board.outline.bounds
    right = x1
    for fp in board.footprints:
        if fp.ref not in lifted_set:
            right = max(right, _bounds(fp)[2])
    column_height = max(PILE_HEIGHT_MIN_MM, y1 - y0)
    column_x = right + PILE_OFFSET_MM
    cursor_y, column_width = y0, 0.0
    before = {fp.ref: fp.pose for fp in board.footprints if fp.ref not in lifted_set}
    for ref in lifted:
        fp = board.move_footprint(ref, rot=0.0)
        bx0, by0, bx1, by1 = _bounds(fp)
        width, height = bx1 - bx0, by1 - by0
        if cursor_y + height > y0 + column_height and cursor_y > y0:
            column_x += column_width + PILE_GAP_MM
            cursor_y, column_width = y0, 0.0
        board.move_footprint(ref, x=round(fp.x + (column_x - bx0), 4), y=round(fp.y + (cursor_y - by0), 4))
        cursor_y += height + PILE_GAP_MM
        column_width = max(column_width, width)

    kicad.copy_project_context(project.dir, out_dir, project.name)
    out = board.save(out_dir / board_path.name)

    # read again the way the run will: every lifted part is off the board, every other part where it was
    copy = Project.open(out)
    again = Model.open(copy)
    still_on = [ref for ref in lifted if ref in again.parts and again.parts[ref].on_board]
    moved = [ref for ref, pose in before.items()
             if ref in again.parts and max(abs(again.parts[ref].fp.x - pose[0]), abs(again.parts[ref].fp.y - pose[1])) > 0.001]
    if still_on or moved:
        raise PrepareError(f"the prepared copy is not as intended (still on the board: {still_on or 'none'}; moved "
                           f"though kept: {moved or 'none'}): do not use {out}")
    report = {"mode": mode, "source": str(board_path), "board": str(out), "lifted": lifted, "kept": kept,
              "nets": sorted(nets), "copper_removed": removed,
              "pile_mm": [round(right + PILE_OFFSET_MM, 3), round(y0, 3)], "to_place": sorted(again.unplaced, key=_natural)}
    (out_dir / REPORT_NAME).write_text(json.dumps(report, indent=1), encoding="utf-8")
    return out


def outline(board_path, out_dir, width, height) -> Path:
    """A COPY of the project with the outline `width` x `height` mm drawn round the parts (pcbx.plugin.outline.draw).
    Returns the copy's board file; raises PrepareError with the reason when it cannot be drawn."""
    from ..plugin import outline as outline_module
    board_path, out_dir = Path(board_path), Path(out_dir)
    _new_folder(out_dir, board_path.parent)
    try:
        done = outline_module.draw(board_path, width, height, out=out_dir)
    except outline_module.OutlineRefused as error:
        raise PrepareError(str(error)) from error
    (out_dir / OUTLINE_REPORT_NAME).write_text(json.dumps(done, indent=1), encoding="utf-8")
    return Path(done["board"])


# ------------------------------------------------------------------------------------------- add a missing part
# KiCad's own code loads the footprint from its library, names it, links it to its symbol (the path), gives every pad
# the net of its pin in the schematic and lays it beside the board - as "Update PCB from Schematic" would, in a COPY.
_ADD = r'''
import sys, json, pcbnew
src, dst, job = sys.argv[1], sys.argv[2], json.load(open(sys.argv[3], encoding="utf-8"))
board = pcbnew.LoadBoard(src)
if board is None:
    print(json.dumps({"error": "KiCad could not load the board"})); sys.exit(3)

def box_of(fp):
    for args in ((False, False), (False,), ()):
        try:
            return fp.GetBoundingBox(*args)
        except TypeError:
            continue
    return fp.GetBoundingBox()

added = []
cursor_y = pcbnew.FromMM(job["y"])
for part in job["parts"]:
    fp = pcbnew.FootprintLoad(part["lib_dir"], part["name"])
    if fp is None:
        print(json.dumps({"error": "KiCad could not load the footprint %s:%s" % (part["nickname"], part["name"])})); sys.exit(4)
    fp.SetFPID(pcbnew.LIB_ID(part["nickname"], part["name"]))
    fp.SetReference(part["ref"])
    fp.SetValue(part["value"])
    if part.get("path"):
        try:
            fp.SetPath(pcbnew.KIID_PATH(part["path"]))
        except Exception:
            pass
    for setter, value in (("SetSheetname", part.get("sheetname")), ("SetSheetfile", part.get("sheetfile"))):
        if value and hasattr(fp, setter):
            try:
                getattr(fp, setter)(value)
            except Exception:
                pass
    board.Add(fp)
    fp.SetPosition(pcbnew.VECTOR2I(0, 0))
    box = box_of(fp)
    fp.SetPosition(pcbnew.VECTOR2I(pcbnew.FromMM(job["x"]) - box.GetLeft(), cursor_y - box.GetTop()))
    cursor_y += box.GetHeight() + pcbnew.FromMM(job["gap"])
    nets = {}
    for pad in fp.Pads():
        name = part["nets"].get(pad.GetNumber())
        if not name:
            continue
        net = board.FindNet(name)
        if net is None:
            net = pcbnew.NETINFO_ITEM(board, name)
            board.Add(net)
        pad.SetNet(net)
        nets[pad.GetNumber()] = name
    position = fp.GetPosition()
    added.append({"ref": part["ref"], "x": pcbnew.ToMM(position.x), "y": pcbnew.ToMM(position.y), "nets": nets,
                  "pads": [pad.GetNumber() for pad in fp.Pads()]})
pcbnew.SaveBoard(dst, board, True)
print(json.dumps({"added": added}))
'''


def _schematic_parts(schematic: Path) -> Dict[str, dict]:
    """The schematic's parts as KiCad's netlist has them: value, footprint, pins with their nets - and what links a
    footprint to its symbol (the sheet path and the symbol's uuid, the first unit's for a part of several units)."""
    import uuid
    from .. import kicad, sexpr
    from .. import netlist as netlist_module
    kicad.TMP.mkdir(parents=True, exist_ok=True)
    path = kicad.TMP / f"add_missing_{uuid.uuid4().hex[:10]}.net"
    try:
        parts, _nets = netlist_module.export(schematic, keep=path)
        root = sexpr.load(path).root
        components = root.child("components")
        for comp in (components.children("comp") if components is not None else ()):
            ref = comp.value("ref") or ""
            if ref not in parts:
                continue
            sheet = comp.child("sheetpath")
            stamps = (sheet.value("tstamps", "/") if sheet is not None else "/") or "/"
            own = comp.value("tstamps") or ""
            parts[ref]["link"] = (stamps if stamps.endswith("/") else stamps + "/") + own if own else ""
            sheet_name = ""
            sheet_file = ""
            for prop in comp.children("property"):
                if prop.value("name") == "Sheetname":
                    sheet_name = prop.value("value", "") or ""
                elif prop.value("name") == "Sheetfile":
                    sheet_file = prop.value("value", "") or ""
            parts[ref]["sheet_names"] = sheet.value("names", "/") if sheet is not None else "/"
            parts[ref]["sheet_file"] = sheet_file
            parts[ref]["sheet_name"] = sheet_name
        return parts
    finally:
        try:
            path.unlink()
        except OSError:
            pass


def footprint_to_use(missing: dict) -> str:
    """The footprint pcbx offers to add for a missing part of the health check (pcbx.ui.facts.explain_missing): the
    footprint of the schematic when its library has it, else the first library that has a footprint of that name;
    '' when no library of this KiCad has it (the user has to choose one)."""
    footprint = (missing.get("footprint") or "").strip()
    nickname, _, name = footprint.partition(":")
    if not name:
        nickname, name = "", footprint
    found_in = list(missing.get("found_in") or [])
    if not name or not found_in:
        return ""
    return f"{nickname}:{name}" if nickname in found_in else f"{found_in[0]}:{name}"


def add_missing(board_path, out_dir, ref, lib_id=None) -> Path:
    """A COPY of the project of `board_path` in `out_dir` with the part `ref` of the schematic added, which the board
    lacks: the footprint `lib_id` ("Library:Footprint"; None: the schematic's own), every pad on the net of its pin in
    the schematic, linked to its symbol, laid beside the outline so that Place gives it a place. `ref` may be a list
    and `lib_id` then a {ref: lib_id} dict. The given board is never written. Returns the copy's board file; raises
    PrepareError with the reason and what to do."""
    from .. import kicad
    from ..board import Board
    from ..project import Project
    from .facts import footprint_libraries
    board_path, out_dir = Path(board_path), Path(out_dir)
    refs = [ref] if isinstance(ref, str) else list(ref or [])
    wanted = lib_id if isinstance(lib_id, dict) else {refs[0]: lib_id} if len(refs) == 1 and lib_id else {}
    if not refs:
        raise PrepareError("name the part to add (its reference, e.g. U1)")
    project = Project.open(board_path)
    _new_folder(out_dir, project.dir)
    if not project.has_schematic:
        raise PrepareError("there is no schematic beside the board, so pcbx does not know the part's connections")
    board = project.board()
    on_board = {fp.ref for fp in board.footprints}
    already = [name for name in refs if name in on_board]
    if already:
        raise PrepareError(f"{', '.join(already)} {'is' if len(already) == 1 else 'are'} on the board already")
    schematic = _schematic_parts(project.sch_path)
    unknown = [name for name in refs if name not in schematic]
    if unknown:
        raise PrepareError(f"the schematic has no part {', '.join(unknown)}")
    libraries = footprint_libraries(project.dir)
    parts = []
    for name in sorted(refs, key=_natural):
        part = schematic[name]
        footprint = (wanted.get(name) or part.get("footprint") or "").strip()
        nickname, _, fp_name = footprint.partition(":")
        if not nickname or not fp_name:
            raise PrepareError(f"{name} needs a footprint as Library:Footprint (it has {footprint or 'none'}): "
                               f"choose one in the schematic (Tools > Assign Footprints)")
        folder = libraries.get(nickname)
        if folder is None or not (folder / f"{fp_name}.kicad_mod").is_file():
            raise PrepareError(f"this KiCad has no footprint {footprint} (Preferences > Manage Footprint Libraries)")
        nets = {number: pin["net"] for number, pin in (part.get("pins") or {}).items()
                if pin.get("net") and not pin["net"].startswith("unconnected-")}
        sheet_name = part.get("sheet_names") or "/"
        parts.append({"ref": name, "value": part.get("value") or "", "lib_dir": str(folder), "nickname": nickname,
                      "name": fp_name, "path": part.get("link") or "", "sheetname": sheet_name,
                      "sheetfile": part.get("sheet_file") or "", "nets": nets})

    # beside the board: right of the outline and of every part, as place_again lays its pile
    try:
        x0, y0, x1, y1 = board.outline.bounds if board.outline is not None else board.bounds()
    except Exception:
        x0, y0, x1, y1 = board.bounds()
    right = x1
    for fp in board.footprints:
        right = max(right, _bounds(fp)[2])
    kicad.copy_project_context(project.dir, out_dir, project.name)
    out = out_dir / board_path.name
    job_path = kicad.TMP / f"add_missing_{out_dir.name}_{len(parts)}.json"
    kicad.TMP.mkdir(parents=True, exist_ok=True)
    job_path.write_text(json.dumps({"parts": parts, "x": round(right + PILE_OFFSET_MM, 4), "y": round(y0, 4),
                                    "gap": ADD_GAP_MM}), encoding="utf-8")
    try:
        said = kicad.run_python(_ADD, [board_path, out, job_path], timeout=300.0)
    except Exception as error:
        raise PrepareError(f"KiCad could not add {', '.join(refs)} to the copy: {error}") from error
    finally:
        try:
            job_path.unlink()
        except OSError:
            pass
    try:
        done = json.loads(said.strip().splitlines()[-1])
    except (ValueError, IndexError) as error:
        raise PrepareError(f"KiCad said nothing readable while adding {', '.join(refs)}") from error
    if "error" in done:
        raise PrepareError(done["error"])

    # read again the way the run will: every part there, every pad on its schematic net, nothing else moved
    again = Board.load(out)
    problems = []
    for part in parts:
        try:
            fp = again.fp(part["ref"])
        except Exception:
            problems.append(f"{part['ref']} is not in the copy")
            continue
        for number, net in part["nets"].items():
            pad = fp.pad(number)
            if pad is not None and pad.net != net:
                problems.append(f"{part['ref']}.{number} is on {pad.net or 'no net'}, not {net}")
    before = {fp.ref: (fp.x, fp.y) for fp in board.footprints}
    for fp in again.footprints:
        if fp.ref in before and max(abs(fp.x - before[fp.ref][0]), abs(fp.y - before[fp.ref][1])) > 0.001:
            problems.append(f"{fp.ref} moved")
    if problems:
        raise PrepareError(f"the prepared copy is not as intended ({'; '.join(problems[:5])}): do not use {out}")
    report = {"source": str(board_path), "board": str(out),
              "added": [{"ref": part["ref"], "footprint": f"{part['nickname']}:{part['name']}", "value": part["value"],
                         "nets": part["nets"], **{key: entry.get(key) for key in ("x", "y", "pads")}}
                        for part, entry in zip(parts, done.get("added") or [{}] * len(parts))]}
    (out_dir / ADD_REPORT_NAME).write_text(json.dumps(report, indent=1), encoding="utf-8")
    return out
