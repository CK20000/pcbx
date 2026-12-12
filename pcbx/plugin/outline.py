"""
pcbx.plugin.outline - the board outline from a size, where the board has none (task B-373; the owner's order of
2026-12-06 11:16: "The plugin then offers a dialog to draw the outline from a size the owner enters (width x height)
or a template, and runs again on it").

    .venv\\Scripts\\python.exe -m pcbx.plugin.outline <board> --ask
    .venv\\Scripts\\python.exe -m pcbx.plugin.outline <board> --width=80 --height=50 [--out=<folder>]

    asked = ask(board_path)                 what a dialog says before a size is entered: may an outline be drawn,
                                            the least size and where it comes from, where the rectangle will lie
    drawn = draw(board_path, 80, 50)        -> {"board": the board file of the COPY, "folder", "rectangle_mm", ...}

It runs in the Python of ES, as a process of its own that the plugin's window starts (pcbx_kicad.launcher) - or by
hand. It needs no window and no KiCad.

WHAT IS DRAWN: ONE rectangle (gr_rect) on Edge.Cuts with square corners, `width` x `height` in mm, each read and
drawn to 0.001 mm; centred on the parts as they lie (the box round their courtyards; on a board without a part: the
middle of its sheet), one corner on the 0.01 mm lattice - the corner pcbx's own reading of an outline snaps to that
lattice (pcbx.geom.chain_loops), so that pcbx reads the rectangle at exactly the size that was asked. The item is
written the way the file's own KiCad writes one, with the line width of the project's own
"board_outline_line_width" (0.05 mm where the project names none - ASSUMED; the width of the line does not move the
board's edge: pcbx and KiCad read its centre line).

WHERE IT GOES: into a COPY of the project (HR-OUT-01) - <project folder>/pcbx_out/outline_<time>/ with the board
under its own name and the project file, the rules, the schematic sheets and the libraries beside it
(pcbx.project.Project.copy_to). THE BOARD FILE THAT WAS GIVEN IS NEVER WRITTEN. The copy's board is the given file
byte for byte plus the one new item: this module checks that before it answers, and that pcbx's own reading of the
outline (pcbx.board.Board.outline_found, task B-372) says "one" closed outline of the size that was asked.

IT IS DRAWN ONLY WHERE THE BOARD ITSELF HAS NO ITEM ON Edge.Cuts (outline_found: "no_item" - also where footprints
draw loose lines there: a part's slot moves with its part and is no outline). An outline that is open, several
loops, a line without area: those are drawings of the user's - to mend in KiCad, not to draw over.

THE LEAST SIZE - a size is refused when no placement can exist on it, whatever the placer does:
  * THE AREA: width x height is at least the largest of (a) the courtyards of the through-hole parts on the front,
    (b) those on the back - a through-hole part keeps its side (pcbx.place.candidates.sides_of) - and (c) HALF of
    all courtyards: the placer uses the back as well when the front is full (pcbx.place.loop: one_side_fill).
  * THE SIDES: every part fits by its own box - the two sides of its courtyard - at a quarter turn; the placer
    turns parts by quarter turns (pcbx.place.candidates.ROTATIONS). So the board's shorter side is at least the
    largest of the parts' shorter sides and its longer side at least the largest of their longer sides. A part that
    lies at another angle may keep that angle as well: it counts with the smaller of its own box and the box it has
    as it lies.
  A courtyard is what pcbx.board.Footprint.courtyard() reads: the one the footprint draws, else the box of its pads
  and drawings grown by 0.25 mm (ASSUMED there). A board AT the bound holds the courtyards and no track, and nothing
  here measures whether a board can be routed: above the bound the size is the user's to choose.

Exit codes: 0 drawn (with --ask: answered), 2 refused - the sentence says why -, 4 a bug. The LAST line printed is
one JSON object: the answer for the plugin's window.

Not here (listed for later): a template instead of a size; rounded corners; the outline put into the board that is
open in KiCad - the result of the run that follows is opened as a file, as after every `place` and `all`.
"""
from __future__ import annotations

import datetime
import hashlib
import json
import math
import re
import sys
import uuid as uuid_module
from pathlib import Path
from typing import List, Optional, Sequence, Tuple

EDGE_LAYER = "Edge.Cuts"
REFUSED_EXIT = 2
BUG_EXIT = 4
OLDEST_FORMAT = 20221018        # KiCad 7.0: a drawing carries its line as (stroke ...), the way the item is written here
YES_NO_FORMAT = 20241229        # KiCad 9.0: 'not filled' is written (fill no); the formats before it write (fill none)
UUID_FORMAT = 20240108          # KiCad 8.0: an item's id is (uuid ...); the formats before it write (tstamp ...)
LATTICE_MM = 0.01               # the rectangle's first corner lies on this lattice
LIMIT_MM = 2147.0               # KiCad keeps a coordinate as 32-bit nanometres: +-2147.483647 mm
STROKE_MM = 0.05                # the line's width where the project names none (ASSUMED, see the module text)
OUT_FOLDER_NAME = "pcbx_out"    # the same default as the command line: <project folder>/pcbx_out/<what>_<time>/
# sheet sizes in mm, landscape (ISO 216 and the ANSI sizes KiCad offers): a board that holds no part gets its
# rectangle in the middle of its sheet
SHEETS_MM = {
    "A5": (210.0, 148.0), "A4": (297.0, 210.0), "A3": (420.0, 297.0), "A2": (594.0, 420.0), "A1": (841.0, 594.0),
    "A0": (1189.0, 841.0), "A": (279.4, 215.9), "B": (431.8, 279.4), "C": (558.8, 431.8), "D": (863.6, 558.8),
    "E": (1117.6, 863.6), "USLetter": (279.4, 215.9), "USLegal": (355.6, 215.9), "USLedger": (431.8, 279.4),
}
_SIDE = re.compile(r"^\s*(\d+(?:[.,]\d*)?|[.,]\d+)\s*(?:mm)?\s*$", re.IGNORECASE)


class OutlineRefused(Exception):
    """The outline is not drawn; the text says why and what to do."""


class OutlineFault(Exception):
    """What was written is not what was asked for (a bug of pcbx): the copy must not be used."""


def _mm(value: float) -> str:
    """A length as it is said: at most three decimals, no trailing zeros."""
    text = f"{value:.3f}".rstrip("0").rstrip(".")
    return "0" if text in ("-0", "") else text


def _up(value: float, digits: int) -> float:
    """`value` rounded UP to `digits` decimals: a bound is said so that the number said always meets it."""
    scale = 10 ** digits
    return math.ceil(value * scale - 1e-7) / scale


def read_side(value, what: str) -> float:
    """One side of the outline in mm - from a number, or from what was typed: digits with a decimal point or a
    decimal comma, 'mm' behind them or not ('80', '62.5', '62,5', '80 mm'). Refused: no number, nothing, a number
    that is not more than 0, more than three decimals (the outline is drawn to 0.001 mm)."""
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        number = float(value)
        if not math.isfinite(number):
            raise OutlineRefused(f"the {what} is no positive number of millimetres")
    else:
        typed = str(value).strip()
        if not typed:
            raise OutlineRefused(f"the {what} is missing: write it in mm, e.g. 80 or 62.5")
        match = _SIDE.match(typed)
        if match is None:
            raise OutlineRefused(f"the {what} '{typed}' is no positive number of millimetres: write digits, e.g. 80 or "
                                 f"62.5 (a decimal comma is read as a point)")
        number = float(match.group(1).replace(",", "."))
    if number <= 0.0:
        raise OutlineRefused(f"the {what} must be more than 0 mm")
    stepped = round(number, 3)
    if abs(number - stepped) > 1e-9:
        raise OutlineRefused(f"the {what} {number!r} mm has more than three decimals: the outline is drawn to "
                             f"0.001 mm")
    return stepped


def _load(board_path: Path):
    """The board as pcbx reads it; what cannot be read is a refusal with the reader's own words."""
    from ..board import Board
    if not board_path.is_file():
        raise OutlineRefused(f"there is no board file {board_path}")
    try:
        return Board.load(board_path)
    except (ValueError, OSError) as error:
        raise OutlineRefused(f"the board file cannot be read: {error}") from error


def why_not(found: dict) -> Optional[str]:
    """Why no outline is drawn on a board whose Edge.Cuts reads as `found` (Board.outline_found, B-372) - None
    where it may be drawn: the board has no item on Edge.Cuts at all."""
    kind = found.get("found")
    if kind == "no_item":
        return None
    if kind == "one":
        return "the board has a closed outline on Edge.Cuts already: nothing is drawn"
    detail = str(found.get("detail") or "").strip()
    return (f"the board has {found.get('items', 'some')} item(s) on Edge.Cuts that are not one closed outline"
            + (f" ({detail})" if detail else "")
            + ": mend them in KiCad - an outline is drawn here only where the board has none at all")


def parts_of(board) -> List[dict]:
    """Every part with what the least size and the rectangle's place need of it: the area of its courtyard, the
    shorter and the longer side it needs of a board - the two sides of its courtyard with the part unturned; for a
    part that lies at no quarter turn see the module text - and the box of its courtyard as it lies."""
    from shapely import affinity
    from .. import geom
    rows = []
    for fp in board.footprints:
        yard = fp.courtyard()
        if yard is None or yard.is_empty:
            continue
        x1, y1, x2, y2 = yard.bounds
        lies = (x2 - x1, y2 - y1)
        quarter = abs(fp.rot / 90.0 - round(fp.rot / 90.0)) < 1e-9
        if quarter:                                             # at a quarter turn the box as it lies is its own
            own = lies
        else:                                                   # turned back about its anchor: its own box
            home = geom.place(affinity.translate(yard, -fp.x, -fp.y), 0.0, 0.0, -fp.rot)
            hx1, hy1, hx2, hy2 = home.bounds
            own = (hx2 - hx1, hy2 - hy1)
        narrow, long = min(own), max(own)
        if not quarter:                                         # it may keep its angle: then it needs the box it lies in
            narrow, long = min(narrow, min(lies)), min(long, max(lies))
        rows.append({"ref": fp.ref, "side": fp.side, "through_hole": bool(fp.through_hole), "area": float(yard.area),
                     "narrow": narrow, "long": long, "bounds": (x1, y1, x2, y2)})
    return rows


def least_of(rows: Sequence[dict]) -> dict:
    """The least size the parts can stand on (the module text says where each number comes from). The lengths and
    the area are said rounded UP (0.001 mm, 0.01 mm2); a size is held against the numbers as they are."""
    front = sum(row["area"] for row in rows if row["through_hole"] and row["side"] != "B")
    back = sum(row["area"] for row in rows if row["through_hole"] and row["side"] == "B")
    total = sum(row["area"] for row in rows)
    area = max(front, back, total / 2.0)
    if not rows:
        area_from = "the board holds no part"
    elif area == total / 2.0:
        area_from = f"half of the {len(rows)} courtyards' {_up(total, 2):.2f} mm2 - both sides full"
    elif area == front:
        area_from = "the courtyards of the through-hole parts on the front - a through-hole part keeps its side"
    else:
        area_from = "the courtyards of the through-hole parts on the back - a through-hole part keeps its side"
    narrow_row = max(rows, key=lambda row: row["narrow"], default=None)
    long_row = max(rows, key=lambda row: row["long"], default=None)

    def named(row: Optional[dict]) -> Optional[dict]:
        if row is None:
            return None
        return {"ref": row["ref"], "needs_mm": [_up(row["long"], 3), _up(row["narrow"], 3)]}

    return {
        "parts": len(rows),
        "area_mm2": area, "area_said": _up(area, 2), "area_from": area_from,
        "courtyards_mm2": total, "through_hole_front_mm2": front, "through_hole_back_mm2": back,
        "narrow_mm": narrow_row["narrow"] if narrow_row else 0.0,
        "narrow_said": _up(narrow_row["narrow"], 3) if narrow_row else 0.0, "narrow_part": named(narrow_row),
        "long_mm": long_row["long"] if long_row else 0.0,
        "long_said": _up(long_row["long"], 3) if long_row else 0.0, "long_part": named(long_row),
    }


def _box(part: dict) -> str:
    return f"{part['ref']}'s courtyard needs {_mm(part['needs_mm'][0])} x {_mm(part['needs_mm'][1])} mm"


def bound_sentence(bound: dict) -> str:
    """The least size in words, for the dialog: the bound and where it comes from."""
    if not bound["parts"]:
        return "The board holds no part: no size is too small for it."
    return (f"The {bound['parts']} parts cannot stand on a board smaller than this: an area of "
            f"{bound['area_said']:.2f} mm2 ({bound['area_from']}), the shorter side {_mm(bound['narrow_said'])} mm "
            f"({_box(bound['narrow_part'])}), the longer side {_mm(bound['long_said'])} mm "
            f"({_box(bound['long_part'])}). At that size the courtyards touch and no track has room: a board to "
            f"route needs more.")


def check_size(bound: dict, width: float, height: float) -> None:
    """Refuse a size the parts cannot stand on - with the bound and where it comes from."""
    if not bound["parts"]:
        return
    low, high = min(width, height), max(width, height)
    lead = f"{_mm(width)} x {_mm(height)} mm is smaller than the parts can stand on: "
    if low < bound["narrow_mm"] - 1e-9:
        raise OutlineRefused(lead + f"its shorter side is {_mm(low)} mm, and {_box(bound['narrow_part'])} - no side "
                             f"of the board can be shorter than {_mm(bound['narrow_said'])} mm")
    if high < bound["long_mm"] - 1e-9:
        raise OutlineRefused(lead + f"its longer side is {_mm(high)} mm, and {_box(bound['long_part'])} - the longer "
                             f"side must be at least {_mm(bound['long_said'])} mm")
    if width * height < bound["area_mm2"] - 1e-9:
        raise OutlineRefused(lead + f"it has {width * height:.2f} mm2, and the {bound['parts']} parts need at least "
                             f"{bound['area_said']:.2f} mm2 ({bound['area_from']})")


def _sheet_middle(board) -> Tuple[float, float, str]:
    """The middle of the board's sheet (its paper; A4 where the file names none or one this module does not know)."""
    node = board.root.child("paper")
    words = node.values() if node is not None else []
    name = words[0] if words else "A4"
    size = SHEETS_MM.get(name)
    if name == "User" and len(words) >= 3:
        try:
            size = (float(words[1]), float(words[2]))
        except ValueError:
            size = None
    if size is None:
        name, size = "A4", SHEETS_MM["A4"]
    if "portrait" in words[1:]:
        size = (size[1], size[0])
    return size[0] / 2.0, size[1] / 2.0, f"the middle of the sheet ({name})"


def _as_pcbx_reads(left: float, top: float, right: float, bottom: float) -> Optional[Tuple[float, ...]]:
    """The box pcbx's own reading of an outline gives this rectangle (None: it reads no outline in it). The reading
    (pcbx.geom.chain_loops) snaps the two ends of every drawing on Edge.Cuts to its 0.01 mm lattice - of a rectangle
    that is ONE corner, the one its ring begins and ends at."""
    from shapely.geometry import box
    from .. import geom
    shape = geom.outline_from(geom.chain_loops([list(box(left, top, right, bottom).exterior.coords)]))
    return tuple(shape.bounds) if shape is not None else None


def rectangle_for(board, rows: Sequence[dict], width: float, height: float) -> dict:
    """Where the rectangle lies: centred on the box round the parts' courtyards as they lie (no part: the middle of
    the sheet), ONE corner on the 0.01 mm lattice, its size exactly `width` x `height`. The corner on the lattice
    is the one that lets pcbx read the rectangle at exactly that size (see _as_pcbx_reads): the first of the four
    for a size in hundredths of a millimetre, where every corner lies on the lattice."""
    if rows:
        centre_x = (min(row["bounds"][0] for row in rows) + max(row["bounds"][2] for row in rows)) / 2.0
        centre_y = (min(row["bounds"][1] for row in rows) + max(row["bounds"][3] for row in rows)) / 2.0
        centred_on = "the parts as they lie"
    else:
        centre_x, centre_y, centred_on = _sheet_middle(board)
    chosen, readable = None, False
    for at_right in (False, True):
        for at_bottom in (False, True):
            x = round(round((centre_x + (width if at_right else -width) / 2.0) / LATTICE_MM) * LATTICE_MM, 6)
            y = round(round((centre_y + (height if at_bottom else -height) / 2.0) / LATTICE_MM) * LATTICE_MM, 6)
            box = (round(x - width, 6) if at_right else x, round(y - height, 6) if at_bottom else y,
                   x if at_right else round(x + width, 6), y if at_bottom else round(y + height, 6))
            read = _as_pcbx_reads(*box)
            readable = readable or read is not None
            exact = read is not None and max(abs(read[index] - box[index]) for index in range(4)) < 1e-9
            if chosen is None or exact:
                chosen = box
            if exact:
                break
        else:
            continue
        break
    if not readable:
        raise OutlineRefused(f"{_mm(width)} x {_mm(height)} mm is too small to be read as an outline")
    left, top, right, bottom = chosen
    reach = max(abs(left), abs(top), abs(right), abs(bottom))
    if reach > LIMIT_MM:
        raise OutlineRefused(f"a rectangle of {_mm(width)} x {_mm(height)} mm round ({_mm(centre_x)}, "
                             f"{_mm(centre_y)}) mm would reach {_mm(reach)} mm from the origin: KiCad's coordinates "
                             f"end at {LIMIT_MM:.0f} mm")
    return {"start": [left, top], "end": [right, bottom], "centre": [round(centre_x, 4), round(centre_y, 4)],
            "centred_on": centred_on}


def _stroke_of(board_path: Path) -> float:
    """The line width the project gives a board outline (board.design_settings.defaults), else STROKE_MM."""
    try:
        data = json.loads(board_path.with_suffix(".kicad_pro").read_text(encoding="utf-8"))
        value = float(data["board"]["design_settings"]["defaults"]["board_outline_line_width"])
    except (OSError, ValueError, KeyError, TypeError):
        return STROKE_MM
    return round(value, 6) if math.isfinite(value) and 0.0 < value <= 5.0 else STROKE_MM


def _words_of(board, text: str) -> Tuple[str, str]:
    """(the key of an item's id, the word for 'not filled') as the file's own KiCad writes them."""
    if "(tstamp " in text:
        key = "tstamp"
    elif "(uuid " in text:
        key = "uuid"
    else:
        key = "uuid" if board.version >= UUID_FORMAT else "tstamp"
    return key, "no" if board.version >= YES_NO_FORMAT else "none"


def _insert_index(root) -> int:
    """Where KiCad itself writes a board's drawing: behind the last drawing, else behind the last footprint, else in
    front of the copper, else at the end."""
    from ..sexpr import Node
    last_drawing = last_footprint = -1
    first_copper = None
    for index, item in enumerate(root.items):
        if item.__class__ is not Node:
            continue
        head = item.head
        if head.startswith("gr_") or head in ("dimension", "target"):
            last_drawing = index
        elif head in ("footprint", "module"):
            last_footprint = index
        elif first_copper is None and head in ("segment", "arc", "via", "zone", "group", "generated",
                                               "embedded_fonts", "embedded_files"):
            first_copper = index
    if last_drawing >= 0:
        return last_drawing + 1
    if last_footprint >= 0:
        return last_footprint + 1
    return first_copper if first_copper is not None else len(root.items)


def default_folder(board_path: Path, now: Optional[datetime.datetime] = None) -> Path:
    """<project folder>/pcbx_out/outline_<yyyymmdd_hhmmss>/ - beside the project, where the runs of pcbx lie."""
    now = now or datetime.datetime.now()
    base = board_path.resolve().parent / OUT_FOLDER_NAME / ("outline_" + now.strftime("%Y%m%d_%H%M%S"))
    path, count = base, 1
    while path.exists():
        count += 1
        path = base.with_name(base.name + "_" + str(count))
    return path


def ask(board_path) -> dict:
    """What a dialog says before a size is entered. Nothing is written."""
    board_path = Path(board_path)
    board = _load(board_path)
    found = board.outline_found()
    refusal = why_not(found)
    rows = parts_of(board)
    bound = least_of(rows)
    answer = {"board": str(board_path), "found": found.get("found"), "can_draw": refusal is None, "why_not": refusal,
              "parts": len(rows), "least": bound, "bound": bound_sentence(bound)}
    if refusal is None:
        place = rectangle_for(board, rows, 1.0, 1.0)
        answer["centre_mm"] = place["centre"]
        answer["where"] = (f"The rectangle is centred on {place['centred_on']}: round ({_mm(place['centre'][0])}, "
                           f"{_mm(place['centre'][1])}) mm.")
    answer["message"] = refusal or answer["bound"]
    return answer


def draw(board_path, width, height, out=None, now: Optional[datetime.datetime] = None) -> dict:
    """Draw the outline `width` x `height` mm into a COPY of the project of `board_path` -> what was done (the keys
    are in the module text; "board" is the copy's board file). The given board file is never written. Raises
    OutlineRefused with the reason: a size that is no positive number or smaller than the parts can stand on, a
    board that has something on Edge.Cuts already, a file this module cannot write an item into."""
    from .. import geom, kfile, sexpr
    from ..board import Board
    from ..project import Project
    from ..sexpr import Q
    board_path = Path(board_path)
    width, height = read_side(width, "width"), read_side(height, "height")
    board = _load(board_path)
    refusal = why_not(board.outline_found())
    if refusal is not None:
        raise OutlineRefused(refusal)
    if board.version < OLDEST_FORMAT:
        raise OutlineRefused(f"the board file is of KiCad's format {board.version}, older than KiCad 7's "
                             f"{OLDEST_FORMAT}: open and save it in KiCad 7 or newer first")
    rows = parts_of(board)
    bound = least_of(rows)
    check_size(bound, width, height)
    place = rectangle_for(board, rows, width, height)
    before = board.doc.dumps()
    if before.encode("utf-8") != board_path.read_bytes():
        raise OutlineRefused("pcbx does not read this board file back byte for byte, so it cannot add one item and "
                             "leave the rest as it is: draw the outline in KiCad")
    key, not_filled = _words_of(board, before)
    stroke = _stroke_of(board_path)
    (left, top), (right, bottom) = place["start"], place["end"]
    seed = f"{board.source_sha256}:outline:{left}:{top}:{right}:{bottom}"
    item_id = str(uuid_module.UUID(bytes=hashlib.sha256(seed.encode("utf-8")).digest()[:16], version=4))
    node = sexpr.build(["gr_rect", ["start", left, top], ["end", right, bottom],
                        ["stroke", ["width", stroke], ["type", "default"]], ["fill", not_filled],
                        ["layer", Q(EDGE_LAYER)], [key, Q(item_id)]],
                       indent=1, style=board.doc.style, newline=board.doc.newline)
    lead = board.doc.newline + board.doc.style
    board.root.insert(_insert_index(board.root), node, lead)
    after = board.doc.dumps()
    piece = lead + node.dumps()
    if after.count(piece) != 1 or after.replace(piece, "", 1) != before:
        raise OutlineFault("the board with the new item is not the given file plus that one item")

    folder = Path(out) if out else default_folder(board_path, now)
    if folder.exists() and any(folder.iterdir()):
        raise OutlineRefused(f"the folder {folder} is not empty: name another one for the copy")
    try:
        copy = Project.open(board_path).copy_to(folder)
    except (ValueError, OSError) as error:
        raise OutlineRefused(f"the project cannot be copied: {error}") from error
    copy.pcb_path.write_bytes(after.encode("utf-8"))

    # what was written is read again, the way every command of pcbx reads a board: B-372's own question, and the
    # shape of the board's own drawings (what footprints draw on Edge.Cuts moves with their parts and is not asked)
    again = Board.load(copy.pcb_path)
    found = again.outline_found()
    of_parts = {id(line) for line in again.part_edge_lines}
    shape = geom.outline_from(geom.chain_loops([line for line in again.edge_lines if id(line) not in of_parts]))
    if found.get("found") != "one" or shape is None:
        raise OutlineFault(f"the copy's outline does not read as one closed outline ({found.get('detail')}): do not "
                           f"use {copy.pcb_path}")
    x1, y1, x2, y2 = shape.bounds
    if max(abs((x2 - x1) - width), abs((y2 - y1) - height), abs(x1 - left), abs(y1 - top)) > 0.0005:
        raise OutlineFault(f"the copy's outline reads {_mm(x2 - x1)} x {_mm(y2 - y1)} mm at ({_mm(x1)}, {_mm(y1)}), "
                           f"not the {_mm(width)} x {_mm(height)} mm that were asked: do not use {copy.pcb_path}")
    if kfile.sha256_of(board_path) != board.source_sha256:
        raise OutlineFault(f"the board file {board_path} changed while the outline was drawn: do not use "
                           f"{copy.pcb_path}")
    message = (f"the outline {_mm(width)} x {_mm(height)} mm - one rectangle on Edge.Cuts from ({_mm(left)}, "
               f"{_mm(top)}) to ({_mm(right)}, {_mm(bottom)}) mm, centred on {place['centred_on']} - is drawn into a "
               f"COPY of the project: {copy.pcb_path}; your board file {board_path} is not written")
    return {
        "drawn": True, "board": str(copy.pcb_path), "folder": str(folder),
        "source": str(board_path), "source_sha256": board.source_sha256,
        "width_mm": width, "height_mm": height, "rectangle_mm": [left, top, right, bottom],
        "centre_mm": place["centre"], "centred_on": place["centred_on"],
        "item": "gr_rect", "layer": EDGE_LAYER, "id": item_id, "line_width_mm": stroke,
        "parts": len(rows), "least": bound, "outline": found.get("detail"), "message": message,
    }


USAGE = ("usage: python -m pcbx.plugin.outline <board.kicad_pcb> --ask\n"
         "       python -m pcbx.plugin.outline <board.kicad_pcb> --width=<mm> --height=<mm> [--out=<folder>]")


def main(argv: Optional[List[str]] = None) -> int:
    arguments = list(sys.argv[1:] if argv is None else argv)
    options, boards = {}, []
    for word in arguments:
        if word == "--ask":
            options["ask"] = True
        elif word.startswith("--") and "=" in word:
            name, value = word[2:].split("=", 1)
            options[name] = value
        elif word.startswith("--"):
            options[word] = None
        else:
            boards.append(word)
    wanted = {"ask"} if options.get("ask") else {"width", "height", "out"}
    complete = bool(options.get("ask")) or ("width" in options and "height" in options)
    if len(boards) != 1 or not complete or set(options) - wanted:
        print(USAGE)
        print(json.dumps({"drawn": False, "refused": "the command line is not understood"}))
        return REFUSED_EXIT
    try:
        if options.get("ask"):
            answer = ask(boards[0])
        else:
            answer = draw(boards[0], options["width"], options["height"], out=options.get("out"))
    except OutlineRefused as error:
        print(f"not drawn: {error}")
        print(json.dumps({"drawn": False, "refused": str(error)}))
        return REFUSED_EXIT
    except Exception as error:                                # a bug of pcbx, or a copy that is not what was asked
        import traceback
        traceback.print_exc()
        sentence = (f"not drawn: {type(error).__name__}: {error} (a bug of pcbx: the copy, if one was made, is not "
                    f"to be used)")
        print(sentence)
        print(json.dumps({"drawn": False, "refused": sentence, "bug": True}))
        return BUG_EXIT
    print(answer["message"])
    print(json.dumps(answer))
    return 0


if __name__ == "__main__":
    sys.exit(main())
