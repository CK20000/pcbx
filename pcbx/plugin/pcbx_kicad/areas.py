"""
pcbx_kicad.areas - the areas of a board as the plugin's dialog shows them (task C-603, F6-3).

An AREA is a part of the board the owner marks - a rule area named `pcbx:<id>` drawn in KiCad, or a box typed into
the dialog - with the parts that shall stand in it: the blocks and sheets he ticks, or the parts he picked on the
schematic. pcbx places exactly these parts inside the area and proves that they can be routed there.

The dialog calculates nothing and writes nothing itself. It asks the engine - `python -m pcbx area ...`, a process of
the ES Python like every run of the plugin - and shows what its ONE document says:

    blocks = areas.start(board_path, "blocks")                   every part in one block and one sheet: the tick lists
    listed = areas.start(board_path, "list")                     the areas the board has (drawn, or in the area file)
    picked = areas.start(board_path, "select", *areas.selection(blocks=["U3_mcu"]))     the parts a selection names
    made = areas.start(board_path, "define", "--id", "mcu", "--polygon", areas.polygon_text(corners),
                       "--layers", "F.Cu,B.Cu", *areas.selection(blocks=["U3_mcu"]))     writes <stem>.pcbx_areas.json
    placed = areas.start(board_path, "place", "--id", "mcu", "--out", run_folder)       the parts placed in the area
    proved = areas.start(areas.result_board(placed), "prove", *areas.prove_words("mcu", proof_folder))
                                                                 the PROOF: every net of the area laid inside it

Each is an Asking (pcbx_kicad.board_values): `.done()`, `.answer()` - its Answer has `.ok`, `.said`, `.result`,
`.warnings`, `.exit_code`. `Lists(blocks_answer, list_answer)` makes the rows of the dialog's lists from them;
`lists.took(made.result["area"])` puts an area that `area define` wrote into the list (its parts, its ticks).

THE PROOF is asked for the area AS IT IS DRAWN AND PLACED first (`prove_words`: --no-nudge --no-grow): pcbx lays every
net of the area inside its polygon and ends every net that leaves it on an exit on its edge - or it names each
connection it could not lay, with the reason and the place where room is missing (`failing_rows`). From an area that
is not proven there are THREE WAYS ON (`ways_on`), and the owner takes each himself, because the first moves his
parts and the second changes the area he drew:
    nudge     pcbx may move the parts that hem a path by the little that is missing     prove_words(..., nudge=True)
    grow      the area may become larger where a connection lacks room (after nudging)  prove_words(..., nudge=True, grow=True)
    report    the area stays not proven: the whole account, net by net                  report_lines(proved)
`proved_lines` are the lines the dialog shows for a proof, the verdict first.
A proof has a THIRD state besides proven and not proven (A-103): IT WAITS FOR VIAS - every connection the proof lays
is routed and every exit reached, but pads of nets that live on a plane or a supply region have no via yet
(`waits_for_vias`, `waits_rows`: the nets and their pads). No nudge and no larger area mends that - the fan-out and
the power regions do -, so the report is the only way on the dialog offers there.

THE SECOND WAY: parts picked on the schematic are selected on the board by KiCad itself (its cross-probing); the
button reads which footprints are selected and hands their symbol paths (`/sheet-uuid/.../symbol-uuid`) to the
dialog - `selection(symbols=[...])` names the same parts as the ticks do. `PICKED_HOW` (task C-747) says it to the
owner where he looks - the tooltip of the dialog's `Its parts:` and of its second choice: how the picking goes, that
the selection is read once, and what does not work (no cross-probing: the Schematic Editor closed or started on its
own, KiCad's option off; pcbx opens no schematic window of its own).

GUESTS (D-079, task C-621): a part that stands in the area's polygon without being one of its parts. pcbx never
moves it, and the area has to answer for every pad of it. `area define` names them for the area it wrote and `area list`
for the areas of the area file (`defined_guests`, `Lists.guests`); `guests_lines` are the lines the dialog shows BEFORE
it places or proves - their count, their references, and the two ways on (tick them too; redraw the box). After a
proof the verdict says whether the area is sound as a giant IC (`soundness`: no guest pad is shut in) or not.

THE AREA AS A GIANT IC (task C-739): a proven area is a part of the board with PINS - its exits on its boundary.
`pin_rows` names each from the engine's own fields (`result.pins`): the net, where on the edge, the layer, the
width of its track, its RATING in amps (D-076: the area's own load on that net - the board never routes more
through the pin than it says), the pad it starts from, where it goes, reached or not; `region_rows` names the
nets that leave by a region of their own (`result.exits_by_region`: no pin). `proved_lines` shows them under the
verdict of a proven area, `report_lines` for every proof - there a pin the proof did not reach reads NOT
REACHED. Nothing of it is reckoned here.

No wx and no pcbnew here: this module is tested without KiCad.
"""
import os

from . import launcher
from .board_values import Asking

TIMEOUT = 600                  # seconds the dialog waits for a command of `pcbx area` that reads the board (not: place, prove)
WORK_TIMEOUT = 10800          # seconds (three hours) a placement or a proof of an area may take before the dialog gives it up
LAYERS = ("F.Cu", "B.Cu")      # the layers of a new area where the owner says nothing: the two outer ones
DIGITS = 3                     # decimals of a millimetre the dialog shows and hands on for a corner (a micrometre)
SLOW = ("place", "prove")      # the commands that work on the board for minutes
WAYS = ("nudge", "grow", "report")          # the three ways on from an area that is not proven, in the order pcbx takes them
WAY_LABELS = {"nudge": "Nudge parts, prove again", "grow": "Let the area grow, prove again", "report": "The whole report"}
WAY_SAID = {"nudge": "pcbx may move the parts that hem a path by the little that is missing (never a fixed part, never out "
                     "of the area), then it proves the area again",
            "grow": "the area may become larger where a connection lacks room - over free ground only, after nudging - "
                    "and is proven again: the polygon of the proof is the area from then on",
            "report": "the area stays as it is, not proven: every open connection with its reason, the place where room "
                      "is missing and everything pcbx tried for it"}
# C-747 - THE SECOND WAY OF SAYING THE PARTS (the owner's F1: `as a second way it shows the schematic so the owner can pick parts
# there`), as the owner reads it where he looks: the tooltip of the dialog's `Its parts:` and of its second choice - the README's
# bullet says the same. KiCad shows the schematic and makes the selection (its cross-probing); the button reads it, once.
PICKED_HOW = ("THE SECOND WAY - pick the parts on the schematic, BEFORE this dialog is opened:\n"
              "1. select their symbols in KiCad's Schematic Editor - KiCad selects their footprints on the board (cross-probing);\n"
              "2. press the pcbx button and choose Area: the button reads which footprints are selected, ONCE,\n"
              "    and the dialog opens with them.\n"
              "For other parts: close this dialog, select them, open it again.\n"
              "Footprints selected on the board itself count the same.\n"
              "WHAT DOES NOT WORK: KiCad cross-probes only between editors opened from the project's KiCad window -\n"
              "with the Schematic Editor closed or started on its own (standalone) nothing is selected,\n"
              "and neither where Preferences > PCB Editor > Display Options >\n"
              "'Select/highlight items corresponding to schematic selection' is off: select the footprints on the board then.\n"
              "pcbx opens no schematic window of its own. A footprint without a symbol is left out.")
SHOWN_NETS = 6                 # nets a line of the dialog names before it says 'and n more'
REDRAW = ("Or REDRAW the area in KiCad - larger where a connection lacks room, or round other parts -, save the board "
          "and prove it again: the dialog reads the saved board.")
SHOWN_GUESTS = 12              # guests (and shut-in pads) a line of the dialog names before it says 'and n more'
# D-079 (C-621): the two ways on where other parts stand on the area's ground, and what the same button does then
GUESTS_WAYS = ("tick them too - their blocks or sheets in the lists, or select them in KiCad: they are placed and proven with "
               "the area",
               "redraw the box (or the rule area) so that it holds the parts of the area alone")
GUESTS_GO_ON = {"place": "Or press 'Place in the area' once more: pcbx places the area's parts with these parts where they stand.",
                "prove": "Or press 'Prove the area' once more: pcbx proves the area with these parts where they stand."}
# after a placement that does not stand no proof follows - and 'Prove the area' is live: what it would prove is said
NO_PROOF_FOLLOWS = ("No proof follows: this placement does not stand. 'Prove the area' proves the area on the SAVED board "
                    "as it stands - there these parts are NOT placed.")


def command(home, board_path, kind, *words):
    """The command line of `pcbx area <kind> <board> ...`."""
    return [launcher.engine_python(home), "-m", "pcbx", "area", kind, board_path] + [str(word) for word in words]


def start(board_path, kind, *words, **more):
    """Ask `pcbx area <kind> <board> ...` -> an Asking (see the module text). Nothing is raised."""
    if not board_path or not os.path.isfile(board_path):
        return Asking(said="the board has no file yet: save it first (pcbx works on the saved file)")
    try:
        home = more.get("home") or launcher.find_home()
    except launcher.LauncherError as error:
        return Asking(said=str(error))
    timeout = more.get("timeout") or (WORK_TIMEOUT if kind in SLOW else TIMEOUT)
    return Asking(command(home, board_path, kind, *words), home, timeout)


def selection(blocks=(), sheets=(), symbols=(), refs=()):
    """The words of a selection for `area select` / `area define`: what is ticked, or what was picked."""
    words = []
    for flag, names in (("--blocks", blocks), ("--sheets", sheets), ("--symbols", symbols), ("--refs", refs)):
        names = [str(name) for name in names if str(name).strip()]
        if names:
            words += [flag, ",".join(names)]
    return words


def number(value):
    """A coordinate as the dialog shows it and hands it on: at most DIGITS decimals, no trailing zeros."""
    text = ("%." + str(DIGITS) + "f") % float(value)
    text = text.rstrip("0").rstrip(".") if "." in text else text
    return "0" if text in ("-0", "") else text


def polygon_text(corners):
    """Corners [[x, y], ...] as `area define --polygon` reads them: 'x,y x,y x,y'."""
    return " ".join(number(x) + "," + number(y) for x, y in corners)


def box(x1, y1, x2, y2):
    """The four corners of a box given by two opposite corners, in mm (board coordinates)."""
    left, right = sorted((float(x1), float(x2)))
    top, bottom = sorted((float(y1), float(y2)))
    return [[left, top], [right, top], [right, bottom], [left, bottom]]


def typed_box(text):
    """A box as the owner types it - four numbers 'x1 y1 x2 y2' (blanks, commas or semicolons between them; a decimal
    comma is read where a number has one and blanks part the numbers) -> (corners, "") or (None, why not)."""
    cleaned = str(text or "").strip().replace(";", " ")
    words = cleaned.split()
    if len(words) != 4:
        words = cleaned.replace(",", " ").split()
    else:
        words = [word.replace(",", ".") for word in words]
    if len(words) != 4:
        return None, "four numbers are asked: x1 y1 x2 y2 in mm - two opposite corners of the box"
    try:
        x1, y1, x2, y2 = [float(word) for word in words]
    except ValueError:
        return None, "four numbers are asked: x1 y1 x2 y2 in mm - '" + " ".join(words) + "' holds something else"
    if x1 == x2 or y1 == y2:
        return None, "the box has no width or no height"
    return box(x1, y1, x2, y2), ""


def extent(corners):
    """'132,104 - 156,126 (24 x 22 mm)' for the corners of an area: its bounding box and size."""
    xs, ys = [float(x) for x, _y in corners], [float(y) for _x, y in corners]
    if not xs:
        return ""
    return (number(min(xs)) + "," + number(min(ys)) + " - " + number(max(xs)) + "," + number(max(ys))
            + " (" + number(max(xs) - min(xs)) + " x " + number(max(ys) - min(ys)) + " mm)")


class Lists(object):
    """What the dialog's three lists show, from the answers of `area blocks` and `area list`."""

    def __init__(self, blocks=None, listed=None):
        self.blocks = (blocks.result if blocks is not None and blocks.ok else None) or {}
        self.listed = (listed.result if listed is not None and listed.ok else None) or {}
        self.said = [answer.said for answer in (blocks, listed) if answer is not None and not answer.ok and answer.said]
        self.notes = list(self.blocks.get("notes") or []) + list(self.listed.get("problems") or [])

    def took(self, area, guests=None):
        """An area as `area define` wrote it (its document's `area`) stands in the list from now on: in the place of
        its entry of the area file, or as one more. An area named without its polygon is not taken. `guests`: what
        that document says of the parts on its ground (C-621) - it stands for the area from now on. -> was it taken?"""
        if not isinstance(area, dict) or not area.get("id") or not area.get("polygon"):
            return False
        others = [one for one in self.listed.get("areas") or [] if one.get("id") != area["id"]]
        self.listed = dict(self.listed, areas=others + [area])
        if guests is not None:
            named = dict(self.listed.get("guests") or {})
            named.pop(area["id"], None)
            if guests:
                named[area["id"]] = list(guests)
            self.listed["guests"] = named
        return True

    def guests(self, area_id):
        """The parts that stand on the ground of an area of the area file without being its own (`area list`, or the
        `area define` that wrote it): [{"ref", "pads", "nets", "leaving"}]; [] where pcbx names none."""
        named = self.listed.get("guests")
        return list((named or {}).get(area_id) or []) if isinstance(named, dict) else []

    def block_rows(self):
        """One row a block of the board: {"id", "kind", "sheet", "parts", "movable", "fixed", "said"}."""
        rows = []
        for block in self.blocks.get("blocks") or []:
            parts, fixed = list(block.get("parts") or []), list(block.get("fixed_parts") or [])
            said = str(block["id"]) + "  -  " + str(len(parts)) + (" part" if len(parts) == 1 else " parts")
            if fixed:
                said += ", " + str(len(fixed)) + " of them fixed"
            if block.get("sheet"):
                said += "  (sheet " + str(block["sheet"]) + ")"
            rows.append({"id": block["id"], "kind": block.get("kind") or "", "sheet": block.get("sheet") or "",
                         "parts": parts, "movable": block.get("movable"), "fixed": fixed, "said": said})
        return rows

    def sheet_rows(self):
        """One row a sheet of the schematic: {"name", "parts", "blocks", "said"}."""
        rows = []
        for sheet in self.blocks.get("sheets") or []:
            parts = list(sheet.get("parts") or [])
            rows.append({"name": sheet["name"], "parts": parts, "blocks": list(sheet.get("blocks") or []),
                         "said": str(sheet["name"]) + "  -  " + str(len(parts)) + (" part" if len(parts) == 1 else " parts")})
        return rows

    def area_rows(self):
        """One row an area of the board: those drawn on it (rule areas named pcbx:<id>) first, then those of the area
        file that are not drawn. {"id", "name", "where", "drawn", "extent", "layers", "sides", "parts", "polygon",
        "selection", "said"}."""
        rows, seen = [], set()
        for drawn, areas in ((True, self.listed.get("rule_areas") or []), (False, self.listed.get("areas") or [])):
            for area in areas:
                if area["id"] in seen:
                    continue
                seen.add(area["id"])
                kept = next((one for one in self.listed.get("areas") or [] if one["id"] == area["id"]), None) if drawn else area
                parts = list((kept or area).get("parts") or [])
                where = "drawn on the board (rule area pcbx:" + str(area["id"]) + ")" if drawn else "the area file"
                rows.append({"id": area["id"], "name": area.get("name") or "", "where": where, "drawn": drawn,
                             "extent": extent(area.get("polygon") or []), "layers": list(area.get("layers") or []),
                             "sides": list(area.get("sides") or []), "parts": parts, "polygon": area.get("polygon") or [],
                             "selection": (kept or area).get("selection") or {},
                             "said": str(area["id"]) + "  -  " + extent(area.get("polygon") or []) + ", "
                                     + ", ".join(area.get("layers") or []) + "; " + where
                                     + ("; " + str(len(parts)) + " parts" if parts else "; no parts yet")})
        return rows


def added_said(added):
    """'starved_thermal 0 -> 2, track_dangling 0 -> 25' - the kinds of DRC error a result has and its input had not.
    The engine names each kind with its count before and after ([0, 2]); a plain count is shown as it is."""
    said = []
    for kind, count in sorted((added or {}).items()):
        if isinstance(count, (list, tuple)) and len(count) == 2:
            said.append(str(kind) + " " + str(count[0]) + " -> " + str(count[1]))
        else:
            said.append(str(kind) + " " + str(count))
    return ", ".join(said)


def said_beside(answer, refused=False):
    """What the engine said beside the verdict - the sentences of its errors. `refused`: the placement is refused for
    errors KiCad's check names anew; the verdict line says that, with their kinds, so the engine's own sentence that
    says it once more (its error `refused`) is left out: a refusal stands in the text once."""
    errors = (getattr(answer, "document", None) or {}).get("errors") or []
    if not refused or not errors:
        return answer.said or ""
    return "; ".join(str(error.get("message")) for error in errors if error.get("code") != "refused")


def defined_guests(answer):
    """The guests `area define` names for the area it wrote; [] where it names none or did not answer."""
    result = (answer.result if answer is not None and answer.ok else None) or {}
    return [row for row in result.get("guests") or [] if isinstance(row, dict) and row.get("ref")]


def guests_lines(area_id, guests):
    """The lines the dialog shows BEFORE pcbx places or proves an area on whose ground other parts stand (D-079): how
    many, which, what pcbx does with them, and the two ways on. [] where there is no guest."""
    rows = [row for row in guests or [] if isinstance(row, dict) and row.get("ref")]
    if not rows:
        return []
    pads = sum(len(row.get("pads") or []) for row in rows)
    leaving = [row for row in rows if row.get("leaving")]
    lines = [str(len(rows)) + (" OTHER PART STANDS" if len(rows) == 1 else " OTHER PARTS STAND") + " IN THE AREA " + str(area_id)
             + " (" + str(pads) + (" pad" if pads == 1 else " pads") + " on its ground) - not among the parts you named: "
             + _names([row["ref"] for row in rows], SHOWN_GUESTS)]
    if leaving:
        lines.append("pcbx never moves such a part, and the area has to answer for every pad of it. " + str(len(leaving))
                     + (" of them has a net that leaves" if len(leaving) == 1 else " of them have nets that leave") + " the area ("
                     + _names([row["ref"] for row in leaving], SHOWN_GUESTS) + "): a pad on such a net that no pin of the area "
                     "serves makes the proof 'not sound as a giant IC'.")
    else:
        lines.append("pcbx never moves such a part, and the area has to answer for every pad of it. None of them has a net "
                     "that leaves the area.")
    lines.append("THE TWO WAYS ON:")
    lines += ["  " + way for way in GUESTS_WAYS]
    return lines


def soundness(result):
    """What a proof says of the area as a giant IC (D-079): "" where the engine does not say it (a document of before
    A-118), "sound" where every pad on its ground is answered for, else "NOT SOUND as a giant IC: n guest pads shut in
    (...)" - a part that is not the area's has a pad there that no pin of the area serves; such an area is not locked."""
    if not isinstance(result, dict) or "sound" not in result:
        return ""
    if result.get("sound"):
        return "sound"
    shut = [row for row in result.get("shut_in") or [] if isinstance(row, dict)]
    return ("NOT SOUND as a giant IC: " + str(len(shut)) + (" guest pad" if len(shut) == 1 else " guest pads") + " shut in"
            + (" (" + _names([row.get("pad") for row in shut], SHOWN_GUESTS) + ")" if shut else ""))


def stands(answer):
    """Does the placement stand - every part placed, no error KiCad's check names anew, exit code 0?"""
    return bool(answer.ok and answer.exit_code == 0 and answer.result.get("state") == "placed")


def placed_lines(answer):
    """What `area place` said, as the lines the dialog shows: the verdict first."""
    if not answer.ok:
        return ["pcbx could not place the area: " + (answer.said or "it gave no reason")]
    result = answer.result
    area = result.get("area") if isinstance(result.get("area"), dict) else {}
    name = str(area.get("id") or result.get("area") or "")
    placed, unplaced = result.get("placed"), result.get("unplaced") or []
    drc = result.get("drc") or {}
    added = drc.get("added") or {} if drc.get("asked") else {}
    lines = []
    parts = str(placed) + (" part" if placed == 1 else " parts")       # C-750: the real flow first showed `1 parts placed`
    if result.get("state") == "placed" and not added:
        lines.append("area " + name + ": " + parts + " placed inside it - "
                     + ("KiCad's check finds no new error" if drc.get("asked") else "KiCad's check was not asked"))
    elif result.get("state") == "placed":                    # ONE line says it, with the kinds (the CHECKER, 2026-12-07)
        lines.append("area " + name + ": " + parts + " placed inside it - BUT THE RESULT IS REFUSED: KiCad's check "
                     "names errors the board did not have (" + added_said(added) + ")")
    else:
        lines.append("area " + name + ": NOT all parts are placed - " + str(placed) + " placed, " + str(len(unplaced)) + " not")
    for part in unplaced:
        lines.append("  " + str(part.get("part")) + ": " + str(part.get("why") or "no place inside the area"))
    for part in result.get("kept_outside") or []:
        lines.append("  " + str(part.get("part") if isinstance(part, dict) else part) + " keeps its place outside the area")
    said = said_beside(answer, refused=result.get("state") == "placed" and bool(added))
    if said and said not in " ".join(lines):
        lines.append(said)
    lines += ["Note: " + str(text) for text in answer.warnings[:5]]
    if result.get("board"):                                   # with its run folder: the engine names the file alone
        lines.append("result board (a COPY): " + (result_board(answer) or str(result["board"])))
    return lines


# --------------------------------------------------------------------------------------------- the proof of an area
def result_board(answer):
    """The board file a command of `pcbx area` wrote into its run folder - a COPY, what the next command works on -,
    "" where its result names none."""
    result = answer.result if answer is not None else {}
    board, out = str(result.get("board") or ""), str(result.get("out") or "")
    if not board:
        return ""
    return board if os.path.isabs(board) or not out else os.path.join(out, board)


def prove_words(area_id, out, nudge=False, grow=False):
    """The words of `area prove` behind the board: the area as it is drawn and placed - no part moved, no side of
    the area moved - unless the owner allowed the one (`nudge`) or the other (`grow`)."""
    words = ["--id", str(area_id), "--out", str(out)]
    if not nudge:
        words.append("--no-nudge")
    if not grow:
        words.append("--no-grow")
    return words


def _names(names, most=SHOWN_NETS):
    names = [str(name) for name in names]
    return ", ".join(names[:most]) + (" and " + str(len(names) - most) + " more" if len(names) > most else "")


def _point(at):
    return number(at[0]) + "," + number(at[1]) if isinstance(at, (list, tuple)) and len(at) == 2 else ""


def _end(name):
    """An end of a connection as the dialog names it: a pad as it is ('U1.6'), an exit by its place on the edge."""
    name = str(name)
    if name.startswith("exit:"):
        layer, _at, point = name[len("exit:"):].partition("@")
        return "its exit on the edge at " + point + " (" + layer + ")"
    return name


def cut_said(cut):
    """'0.22 mm are missing at 124.4,119.5 on F.Cu between part:C7 and the area's edge (room 0.38 mm, a track needs
    0.6 mm)' - the place where a connection lacks room; "" where pcbx named none."""
    if not isinstance(cut, dict) or cut.get("needed_mm") is None or cut.get("room_mm") is None:
        return ""
    lack = float(cut["needed_mm"]) - float(cut["room_mm"])
    sides = ["the area's edge" if str(name) == "area" else str(name) for name in cut.get("between") or []]
    said = number(lack) + " mm are missing" if lack > 0 else "the room would do"
    if _point(cut.get("at")):
        said += " at " + _point(cut.get("at"))
    if cut.get("layer"):
        said += " on " + str(cut["layer"])
    if len(sides) == 1:
        said += " next to " + sides[0]
    elif sides:
        said += " between " + " and ".join(sides[:2])
    return said + " (room " + number(cut["room_mm"]) + " mm, a track needs " + number(cut["needed_mm"]) + " mm)"


def failing_rows(answer):
    """One row for each connection or exit an area is not proven for: {"net", "ends", "reason", "said", "cut",
    "where", "tried", "line"} - `where` is the cut in words, `line` the row as the dialog shows it."""
    rows = []
    for failing in (answer.result.get("failing") or []) if answer is not None and answer.ok else []:
        ends = [_end(name) for name in failing.get("ends") or []]
        said = str(failing.get("said") or failing.get("reason") or "pcbx gave no reason")
        where = cut_said(failing.get("cut"))
        line = str(failing.get("net")) + ("  (" + " - ".join(ends) + ")" if ends else "") + ": " + said
        if where:
            line += "; " + where
        rows.append({"net": failing.get("net"), "ends": ends, "reason": failing.get("reason") or "", "said": said,
                     "cut": failing.get("cut") or {}, "where": where, "tried": list(failing.get("tried") or []),
                     "line": line})
    return rows


def waits_rows(answer):
    """One row for each net of an area whose pads still WAIT FOR A VIA (the proof's third state, `waits_for_vias`):
    {"net", "pads", "of", "why", "line"}. Such a net lives on a plane or a supply region: the proof lays no track
    for it, each of its pads needs a via (the fan-out's), a plated hole or a fill of its net - and has none yet."""
    rows = []
    for waits in (answer.result.get("waits") or []) if answer is not None and answer.ok else []:
        pads = [str(name) for name in waits.get("pads") or []]
        of, why = int(waits.get("of") or len(pads)), str(waits.get("why") or "")
        line = (str(waits.get("net")) + ": " + str(len(pads)) + " of its " + str(of) + (" pad" if of == 1 else " pads")
                + " in the area " + ("has" if len(pads) == 1 else "have") + " no via yet (" + _names(pads) + ")"
                + (" - " + why if why else ""))
        rows.append({"net": waits.get("net"), "pads": pads, "of": of, "why": why, "line": line})
    return rows


def waits_for_vias(answer):
    """Is this the answer of a proof whose own copper is all laid - nothing is open, every exit is reached - while
    pads of plane or region nets have no via yet? What the proof lays is proven; the area is not, until they have."""
    return bool(answer is not None and answer.ok and answer.result.get("state") == "waits_for_vias")


def proven(answer):
    """Is this the answer of a proof that stands: every connection laid, and KiCad's check adds no error?"""
    return bool(answer is not None and answer.ok and answer.result.get("state") == "proven" and answer.exit_code == 0)


def _moved(result):
    """One line for each part a proof moved: pcbx's own sentence of the move."""
    lines = []
    for nudge in result.get("nudges") or []:
        for move in nudge.get("moves") or []:
            lines.append("MOVED for " + str(nudge.get("net") or "a path") + ": "
                         + str(move.get("why") or (str(move.get("id")) + " by " + number(move.get("mm") or 0) + " mm")))
    return lines


def _area_nets(result):
    """'its 4 nets: 2 stay inside (/5V, /SW), 2 leave it by an exit on its edge (GND, VIN; 2 of 2 exits reached)'."""
    nets, exits = result.get("nets") or {}, result.get("exits") or []
    internal, outgoing = list(nets.get("internal") or []), list(nets.get("outgoing") or [])
    count = len(internal) + len(outgoing)
    parts = []
    if internal:
        parts.append(str(len(internal)) + (" stays" if len(internal) == 1 else " stay") + " inside (" + _names(internal) + ")")
    if outgoing:
        reached = len([one for one in exits if one.get("ok")])
        parts.append(str(len(outgoing)) + (" leaves" if len(outgoing) == 1 else " leave") + " it by an exit on its edge ("
                     + _names(outgoing) + "; " + str(reached) + " of " + str(len(exits)) + " exits reached)")
    return ("its " + str(count) + (" net" if count == 1 else " nets")) + (": " + ", ".join(parts) if parts else "")


# ------------------------------------------------------------------------------------- the area as a giant IC
def _mm(value):
    return number(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else "?"


def pin_rows(answer):
    """THE AREA AS A GIANT IC (task C-739): its exits as PINS on its boundary, a row a pin, each figure the engine's
    own field of `result.pins` (pcbx.area.pins): the net, where on the edge it stands (`at`), the layer, the width of
    its track and - D-076 - the pin's RATING in amps (`current_a`: the area's own load on that net; none for a net
    without a current), the pad it starts from, where it goes, and whether the proof reached it.
    -> [{"net", "ok", "amps", "line"}]; [] where the document holds no pins (a proof of before they were told)."""
    result = answer.result if answer is not None and answer.ok else {}
    rows = []
    for pin in result.get("pins") or []:
        if not isinstance(pin, dict):
            continue
        amps = pin.get("current_a")
        line = (str(pin.get("net")) + "   at " + (_point(pin.get("at")) or "?") + " on " + str(pin.get("layer")) + ", "
                + _mm(pin.get("width_mm")) + " mm wide, "
                + ("rated " + _mm(amps) + " A" if amps is not None else "no rating (a net without a current)")
                + ("   from " + str(pin["from"]) if pin.get("from") else "") + (" to " + str(pin["to"]) if pin.get("to") else "")
                + ("" if pin.get("ok") else "   - NOT REACHED"))
        rows.append({"net": pin.get("net"), "ok": bool(pin.get("ok")), "amps": amps, "line": line})
    return rows


def region_rows(answer):
    """The nets that leave the area BY A REGION OF THEIR OWN - a conductor wider than the area's side has no pin
    (A-114) -, a row a net from `result.exits_by_region`: how wide each region is at the edge and on which layer,
    what that carries, what crosses, and the engine's own word where it is not enough. -> [{"net", "enough", "line"}]"""
    result = answer.result if answer is not None and answer.ok else {}
    rows = []
    for entry in result.get("exits_by_region") or []:
        if not isinstance(entry, dict):
            continue
        widths = "; ".join(_mm(region.get("width_mm")) + " mm of " + str(region.get("layer")) + " at the edge"
                           for region in entry.get("regions") or [] if isinstance(region, dict))
        enough = entry.get("enough") is not False
        line = (str(entry.get("net")) + "   by its own region, no pin" + (": " + widths if widths else "")
                + (", carries " + _mm(entry.get("carries_a")) + " A" if entry.get("carries_a") is not None else "")
                + (" where " + _mm(entry.get("current_a")) + " A cross" if entry.get("current_a") is not None else "")
                + ("" if enough else "   - NOT ENOUGH" + (": " + str(entry["why"]) if entry.get("why") else "")))
        rows.append({"net": entry.get("net"), "enough": enough, "line": line})
    return rows


def giant_lines(answer):
    """The area as a giant IC, as the lines the dialog shows: its pins on the boundary, then the nets that leave by
    a region of their own. [] where the engine's document names neither."""
    pins, regions = pin_rows(answer), region_rows(answer)
    lines = []
    if pins:
        reached = len([row for row in pins if row["ok"]])
        rated = len([row for row in pins if row["amps"] is not None])
        lines.append("ITS PINS - the area as a giant IC: " + str(len(pins)) + (" exit" if len(pins) == 1 else " exits")
                     + " on its boundary, " + str(reached) + " reached, " + str(rated) + " with a rating in amps:")
        lines += ["  " + row["line"] for row in pins]
    if regions:
        lines.append(str(len(regions)) + (" net leaves" if len(regions) == 1 else " nets leave") + " by a region of "
                     + ("its" if len(regions) == 1 else "their") + " own, without a pin:")
        lines += ["  " + row["line"] for row in regions]
    return lines


GROUND_KEY = "copper_on_the_ground"     # A-135: `result` has it where the board CAME with copper on the area's ground


def ground_said(answer):
    """The engine's note of copper on the area's ground (A-135; task C-758) -> ITS sentence, word for word: the part
    of an error's message from `NOTE:` on that names `copper_on_the_ground` - "" where the result has no such key or
    no error carries the note. `area place` prints the whole message already (placed_lines); the lines of a proof
    are the dialog's own, so the note is read out for them here. Nothing is counted or worded by the plugin."""
    result = (answer.result or {}) if answer is not None and answer.ok else {}
    if not result.get(GROUND_KEY):
        return ""
    for error in (getattr(answer, "document", None) or {}).get("errors") or []:
        message = str(error.get("message") or "")
        at = message.find("NOTE: ")
        if at >= 0 and GROUND_KEY in message[at:]:
            return message[at:]
    return ""


def proved_lines(answer):
    """What `area prove` said, as the lines the dialog shows: the verdict first; then - proven - what was moved and
    grown for it, or - it waits for vias - the pads of plane and region nets that have none yet, or - not proven -
    every open connection with its reason and the place where room is missing."""
    if answer is None or not answer.ok:
        return ["pcbx could not prove the area: " + ((answer.said if answer is not None else "") or "it gave no reason")]
    result = answer.result
    name = str(result.get("area") or "")
    drc, growth = result.get("drc") or {}, result.get("growth") or {}
    added = drc.get("added") or {} if drc.get("asked") else {}
    lines = []
    sound = soundness(result)                                     # D-079 (C-621): "" where the engine does not say it
    if result.get("state") == "proven" and not added and answer.exit_code == 0:
        lines.append("area " + name + ": " + ("PROVEN" if sound in ("", "sound") else "PROVEN FOR ITS OWN PARTS, " + sound)
                     + " - " + _area_nets(result) + " - every one is laid inside the area; "
                     + ("KiCad's check finds no new error" if drc.get("asked") else "KiCad's check was not asked")
                     + ("; sound as a giant IC: every pad on its ground is answered for" if sound == "sound" else ""))
        lines += giant_lines(answer)                              # C-739: its exits as pins, each with its rating
    elif result.get("state") == "proven":
        lines.append("area " + name + ": every connection is laid inside it - BUT KiCad's check names errors the board did "
                     "not have: the proof is refused")
        if added:
            lines.append("  " + added_said(added))
    elif result.get("state") == "waits_for_vias":
        rows = waits_rows(answer)
        pads = sum(len(row["pads"]) for row in rows)
        lines.append("area " + name + ": ROUTED, NOT YET PROVEN - IT WAITS FOR VIAS. " + _area_nets(result) + " - every "
                     "connection the proof lays is laid inside the area, but " + str(pads) + (" pad" if pads == 1 else " pads")
                     + " of " + str(len(rows)) + (" net" if len(rows) == 1 else " nets") + " that live on a plane or a supply "
                     "region have no via yet:")
        lines += ["  " + row["line"] for row in rows]
        lines.append("These pads get their vias from the fan-out and the power regions (`pcbx fanout`, `pcbx power`), not "
                     "from a nudge and not from a larger area: prove the area again when they are on the board.")
        if added:
            lines.append("KiCad's check names errors the board did not have: " + added_said(added))
    else:
        rows = failing_rows(answer)
        open_nets = sorted(set(str(row["net"]) for row in rows))
        lines.append("area " + name + ": NOT PROVEN - " + str(len(rows)) + (" connection or exit" if len(rows) == 1 else
                     " connections or exits") + " of " + str(len(open_nets)) + (" net is" if len(open_nets) == 1 else " nets are")
                     + " open (" + _area_nets(result) + "):")
        lines += ["  " + row["line"] for row in rows]
        if added:                                                 # the copper of a proof that did not close: named, not hidden
            lines.append("KiCad's check names errors on this copy that the board did not have: " + added_said(added))
    ground = ground_said(answer)                              # C-758: what to do where the board came routed there
    if ground:
        lines.append(ground)
    if sound not in ("", "sound") and not lines[0].startswith("area " + name + ": PROVEN FOR ITS OWN PARTS"):
        lines.append(sound + " - the area is not locked")
    lines += _moved(result)
    said = str(growth.get("said") or "")
    if growth.get("stands"):
        lines.append("THE AREA GREW: " + said)
    elif growth.get("steps"):
        lines.append("Growing: " + (said or "it was tried and is taken back"))
    skipped = result.get("skipped") or []
    if skipped:
        lines.append(str(len(skipped)) + (" net lives" if len(skipped) == 1 else " nets live") + " on a plane or a supply region "
                     "and leave by a via, not by a track: " + _names([one.get("net") for one in skipped]))
    lines += ["Note: " + str(text) for text in answer.warnings[:5] if not (said and said in str(text))]
    if result_board(answer):
        lines.append("result board (a COPY): " + result_board(answer))
    return lines


def ways_on(answer, taken=()):
    """The three ways on from a proof - [{"way", "label", "said", "live"}] in the order pcbx takes them (WAYS).
    `nudge` and `grow` are live for an area that is NOT proven and for which they were not tried yet - `taken`: the
    ways the owner has taken for this area; and what the proof itself says it tried (a nudge in one of its rounds, a
    growth step). Grow holds the nudge: after it the nudge is no way on any more. `report` is live wherever a proof
    has a result. An area that WAITS FOR VIAS has nothing open a nudge or a larger area could mend: only the
    report is live for it."""
    has_result = answer is not None and answer.ok
    result = answer.result if has_result else {}
    is_open = has_result and result.get("state") not in ("proven", "waits_for_vias")
    nudged = "nudge" in taken or "grow" in taken or any(one.get("nudges_tried") for one in result.get("rounds") or [])
    grown = "grow" in taken or bool((result.get("growth") or {}).get("steps"))
    live = {"nudge": is_open and not nudged and not grown, "grow": is_open and not grown, "report": has_result}
    return [{"way": way, "label": WAY_LABELS[way], "said": WAY_SAID[way], "live": bool(live[way])} for way in WAYS]


def report_lines(answer):
    """THE WHOLE REPORT of a proof - the third way on: the verdict, every open connection with its ends, its reason,
    the place where room is missing, what hems it and every step pcbx tried for it; the rounds, the nudges and the
    growth steps; and the files of the run folder that hold all of it."""
    lines = proved_lines(answer)
    if answer is None or not answer.ok:
        return lines
    result = answer.result
    giant = giant_lines(answer)                               # C-739: under a proven area's verdict they stand already
    if giant and giant[0] not in lines:
        lines += [""] + giant
    rows = failing_rows(answer)
    if rows:
        lines += ["", "EVERY OPEN CONNECTION:"]
    for row, failing in zip(rows, result.get("failing") or []):
        lines.append(str(row["net"]) + ("  (" + " - ".join(row["ends"]) + ")" if row["ends"] else ""))
        lines.append("    why: " + row["said"] + ("  [" + str(row["reason"]) + "]" if row["reason"] else ""))
        if row["where"]:
            lines.append("    where: " + row["where"])
        if failing.get("hemmed_by"):
            lines.append("    hemmed by: " + ", ".join(str(name) for name in failing["hemmed_by"]))
        lines += ["    tried: " + str(text) for text in row["tried"]] or ["    tried: nothing - the area was proven as it is "
                                                                         "drawn and placed"]
    if rows:                                                  # beside the nudge and the growth: the owner's own way on
        lines += ["", REDRAW]
    waiting = waits_rows(answer)
    if waiting:
        lines += ["", "EVERY NET THAT WAITS FOR A VIA:"]
    for row in waiting:
        lines.append(str(row["net"]) + "  (" + str(len(row["pads"])) + " of " + str(row["of"]) + " pads in the area)")
        lines.append("    pads without a via: " + ", ".join(row["pads"]))
        if row["why"]:
            lines.append("    why: " + row["why"])
    rounds = result.get("rounds") or []
    if rounds:
        lines += ["", "THE ROUNDS:"]
    for one in rounds:
        lines.append("  round " + str(one.get("round")) + (" on grown ground (step " + str(one.get("grow")) + ")" if one.get("grow") else "")
                     + ": " + str(one.get("open")) + " open, " + str(one.get("exits_missed")) + " exits missed, "
                     + str(one.get("nudges_made")) + " of " + str(one.get("nudges_tried")) + " nudges made"
                     + ("" if one.get("stands") else " - not kept"))
    growth = result.get("growth") or {}
    if growth.get("steps"):
        lines += ["", "THE GROWTH STEPS:"] + ["  " + str(step.get("said") or step.get("why") or "") for step in growth["steps"]]
    elif growth.get("said"):
        lines += ["", "GROWING: " + str(growth["said"])]
    if result.get("out"):
        lines += ["", "The files of this proof: " + str(result["out"])]
        lines += ["  " + str(name) for name in result.get("files") or [] if str(name).endswith(".prove.json")]
    return lines
