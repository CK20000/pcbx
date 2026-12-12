"""
pcbx_kicad.power_regions - the supply rails of a board and their copper as the plugin's dialog shows them (task
C-741, F6 x F2).

A SUPPLY RAIL is carried by a PLANE (it has an inner layer to itself), by a REGION (it shares an inner layer with
other rails: a zone shaped from its vias, as wide everywhere as the current through it needs) or by TRACKS. pcbx
chooses that from the supply nets of the saved board, with the reason of each choice; it shapes the regions from
their vias and re-shapes them when vias moved - always on a COPY, filled and judged by KiCad.

The dialog calculates nothing and writes nothing itself. It asks the engine - `python -m pcbx power ...`, a process of
the ES Python like every run of the plugin - and shows what its ONE document says:

    plan = power_regions.start(board_path, "layers")                    the rails and the layers, each choice with its
                                                                        reason, the board's own zones beside it
    built = power_regions.start(board_path, "build", "--out", folder)   the regions shaped from their vias, on a COPY
    again = power_regions.start(board_path, "follow", "--out", folder)  ... re-shaped after vias moved, came or went

Each is an Asking (pcbx_kicad.board_values): `.done()`, `.answer()` - its Answer has `.ok`, `.said`, `.result`,
`.warnings`, `.exit_code`. The LINES of the dialog are made here from the documents, word for word where the engine
has a sentence of its own (a choice's reason, why a rail is not drawn, the cut that stops a terminal, an error):

    head_line(plan)            ONE line: how many rails, how many as a region or a plane, on which layers - or that
                               the board has no inner layer for one
    rail_rows(plan)            a row a rail: how it is carried, its current, how many parts hang on it
    rail_lines(row)            the chosen rail in full: the REASON of the choice, the current and its basis, the width
                               its track would need, what the board's own zones say of it
    layer_lines(plan)          a line a copper layer: its role and why
    built_lines(built)         what `build` / `follow` did, THE VERDICT FIRST: every rail's copper covers its
                               terminals, each region is one piece and no neck is too narrow - or the engine's own
                               sentences for what is not -, then a line a rail, the terminals that are not covered with
                               the cut that stops them, the rails that were not drawn and why, KiCad's count, the copy

A DOCUMENT OF `follow` IS NOT ONE OF `build` (read on the engine's own documents, 12-10): a rail that has its region
KEEPS it, so `rails` names only the rails that were built from nothing. What the follow did stands under its own
keys, and `built_lines(again, "follow")` reads those: `follow.said` (the engine's sentence), `extended` (a line a
terminal that was joined to its region by a corridor: its width and length, the rails that gave room, what of them
was joined again), `rebuilt`, `stood` (what was taken back and why), `follow.bare_before` and `follow.held` (what
stood outside and under each rail's copper as the board came), `followed` ("nothing to do" | "rails" | "kept") and,
for every rail of the plan, KiCad's fill of the copy (`judge.rails`).

Every figure of a line is a field of the document: `covered` of `terminals`, `pieces`, `neck_mm` against
`neck_needed_mm`, `in_fill`, `width_mm`, `length_mm`. Nothing is summed or compared here; where a region is too thin
for its current is the engine's word (`judge.necks.regions[].said`: empty for a region in order, else its sentence
- shown behind the region's rail and layer, which the sentence does not name).

No wx and no pcbnew here: this module is tested without KiCad.
"""
import os

from . import launcher
from .board_values import Asking

TIMEOUT = 900                  # seconds the dialog waits for `power layers` (the board is classified as in a run)
WORK_TIMEOUT = 7200            # seconds (two hours) `power build` / `follow` may take: KiCad fills and judges the copy
SLOW = ("build", "follow")     # the commands that write a run folder
SHOWN = 8                      # lines of one kind a verdict shows before it says 'and n more'
AS_SAID = {"plane": "a PLANE", "region": "a REGION", "track": "tracks"}
ROLE_SAID = {"gnd_plane": "ground plane", "power_regions": "power regions", "signal": "signal"}
AS_IT_WAS = "Your board file and the open board are as they were: the result is a COPY."
NO_RAIL = "This board has no supply rail pcbx would carry by a region or a plane: every rail stays a track."


def command(home, board_path, kind, *words):
    """The command line of `pcbx power <kind> <board> ...`."""
    return [launcher.engine_python(home), "-m", "pcbx", "power", kind, board_path] + [str(word) for word in words]


def start(board_path, kind, *words, **more):
    """Ask `pcbx power <kind> <board> ...` -> an Asking (see the module text). Nothing is raised."""
    if not board_path or not os.path.isfile(board_path):
        return Asking(said="the board has no file yet: save it first (pcbx works on the saved file)")
    try:
        home = more.get("home") or launcher.find_home()
    except launcher.LauncherError as error:
        return Asking(said=str(error))
    timeout = more.get("timeout") or (WORK_TIMEOUT if kind in SLOW else TIMEOUT)
    return Asking(command(home, board_path, kind, *words), home, timeout)


def number(value, digits=3):
    """A figure as the dialog shows it: at most `digits` decimals, no trailing zeros; '?' where the document has none."""
    if value is None or isinstance(value, bool):
        return "?"
    try:
        text = ("%." + str(digits) + "f") % float(value)
    except (TypeError, ValueError):
        return str(value)
    text = text.rstrip("0").rstrip(".") if "." in text else text
    return "0" if text in ("-0", "") else text


def _more(lines, most=SHOWN):
    lines = list(lines)
    return lines[:most] + (["  ... and " + str(len(lines) - most) + " more"] if len(lines) > most else [])


def _point(at):
    return number(at[0]) + "," + number(at[1]) if isinstance(at, (list, tuple)) and len(at) == 2 else "?"


def _result(answer):
    return answer.result if answer is not None and answer.ok else {}


# ------------------------------------------------------------------------------------------------- the plan
def rails_of(answer):
    """The rails a document of `power layers` names -> a list of dicts, [] where it names none."""
    return [rail for rail in _result(answer).get("rails") or [] if isinstance(rail, dict)]


def carried(answer):
    """The rails pcbx would carry by copper area - a region or a plane -> a list. The two buttons act on these."""
    return [rail for rail in rails_of(answer) if rail.get("as") in ("region", "plane")]


def head_line(answer):
    """The ONE line above the list: what the board has - or why pcbx could not say."""
    if answer is None:
        return ""
    if not answer.ok:
        return "pcbx could not read the board's supply rails: " + (answer.said or "it gave no reason")
    rails, with_copper = rails_of(answer), carried(answer)
    if not rails:
        return "This board has no supply rail: nothing for a power region."
    notes = " ".join(str(text) for text in answer.warnings[:2])
    if not with_copper:
        return NO_RAIL + (" " + notes if notes else "")
    layers = sorted(set(str(rail.get("layer")) for rail in with_copper if rail.get("layer")))
    return (str(len(rails)) + (" supply rail" if len(rails) == 1 else " supply rails") + " on the saved board: "
            + str(len(with_copper)) + " by a region or a plane (" + ", ".join(layers) + "), the others by tracks."
            + (" " + notes if notes else ""))


def rail_rows(answer):
    """The rows of the dialog's list, a rail a row -> [{"net", "said", "rail", "own"}]; `own`: how the board's own
    zones carry that rail today (the plan's `designer`), "" where they say nothing."""
    designer = _result(answer).get("designer") if isinstance(_result(answer).get("designer"), dict) else {}
    theirs = designer.get("rails") if isinstance(designer.get("rails"), dict) else {}
    rows = []
    for rail in rails_of(answer):
        net = str(rail.get("net") or "")
        said = (net + "   -   " + AS_SAID.get(rail.get("as"), str(rail.get("as")))
                + (" on " + str(rail["layer"]) if rail.get("layer") else "") + "   -   "
                + (number(rail.get("amps")) + " A" if rail.get("amps") is not None else "no current known") + ", "
                + str(rail.get("parts")) + (" part" if rail.get("parts") == 1 else " parts"))
        rows.append({"net": net, "said": said, "rail": rail, "own": str(theirs.get(net) or "")})
    return rows


def rail_lines(row):
    """The chosen rail in full: the reason of the choice in the engine's own words, the current with its basis, the
    width its track would need and how many routing channels that is, and what the board's own zones say of it."""
    if not row:
        return []
    rail = row["rail"]
    lines = [row["net"] + ": " + AS_SAID.get(rail.get("as"), str(rail.get("as")))
             + (" on " + str(rail["layer"]) if rail.get("layer") else "")]
    if rail.get("reason"):
        lines.append("WHY: " + str(rail["reason"]))
    lines.append("its current: " + (number(rail.get("amps")) + " A" if rail.get("amps") is not None else "not known")
                 + (" (" + str(rail["basis"]) + ")" if rail.get("basis") else ""))
    lines.append(str(rail.get("parts")) + " parts and " + str(rail.get("pads")) + " pads hang on it; as a track it would be "
                 + number(rail.get("width_mm")) + " mm wide - " + number(rail.get("channels"), 1) + " routing channels")
    if row.get("own"):
        lines.append("the board's own zones carry it as: " + row["own"])
    return lines


def layer_lines(answer):
    """A line a copper layer of the plan: its role, the rails on it and the reason of the choice."""
    lines = []
    for layer in _result(answer).get("layers") or []:
        if not isinstance(layer, dict):
            continue
        rails = [str(name) for name in layer.get("rails") or []]
        lines.append(str(layer.get("name")) + ": " + ROLE_SAID.get(layer.get("role"), str(layer.get("role")))
                     + (" (" + ", ".join(rails) + ")" if rails else "") + (" - " + str(layer["reason"]) if layer.get("reason") else ""))
    return lines


# ------------------------------------------------------------------------------------------- build and follow
def inside(answer):
    """Did the command end with everything in order - the engine's exit code 0?"""
    return bool(answer is not None and answer.ok and answer.exit_code == 0)


def said_apart(answer):
    """The engine's sentences of what is not in order: its ONE `open` error is several sentences joined by '; '."""
    errors = (answer.document or {}).get("errors") or [] if answer is not None else []
    return [part for error in errors for part in str(error.get("message") or "").split("; ") if part]


def follow_of(answer):
    """What a document of `power follow` says of the follow itself -> its `follow` ({"measured_on", "held": {rail: how
    many terminals stood under its region as the board came}, "bare_before": {rail: [terminals]}, "said"}); None for
    a document that has none (`power build`)."""
    told = _result(answer).get("follow")
    return told if isinstance(told, dict) else None


def _fill_said(filled):
    """KiCad's own fill of one rail (`judge.rails`) in words: in how many pieces, how many terminals in it, which not."""
    pieces = filled.get("pieces")
    said = (("one piece" if pieces == 1 else "NO COPPER of it" if pieces == 0 else str(pieces) + " PIECES") + ", "
            + str(filled.get("in_fill")) + " of " + str(filled.get("terminals")) + " terminals in it")
    outside = [str(entry.get("name")) for entry in filled.get("outside") or [] if isinstance(entry, dict)]
    if outside:
        said += " (outside: " + ", ".join(outside[:SHOWN]) + (" ..." if len(outside) > SHOWN else "") + ")"
    return said


def built_rail_lines(answer):
    """A line a rail that was BUILT: how many of its terminals stand under its copper, and - on KiCad's own fill - in
    how many pieces the copper is and where a terminal stands outside it; the narrowest neck the plan laid against
    the width its current asks for."""
    result = _result(answer)
    judged = (result.get("judge") or {}).get("rails") if isinstance((result.get("judge") or {}).get("rails"), dict) else {}
    lines = []
    for rail in result.get("rails") or []:
        if not isinstance(rail, dict):
            continue
        net = str(rail.get("net"))
        line = ("  " + net + " on " + str(rail.get("layer")) + " (" + str(rail.get("as")) + "): " + str(rail.get("covered")) + " of "
                + str(rail.get("terminals")) + " terminals under its copper")
        filled = judged.get(net) if isinstance(judged.get(net), dict) else {}
        if filled:
            line += "; KiCad's fill: " + _fill_said(filled)
        if rail.get("neck_mm") is not None:
            line += ("; its narrowest neck " + number(rail.get("neck_mm")) + " mm where its current asks "
                     + number(rail.get("neck_needed_mm")) + " mm")
        lines.append(line)
    return lines


def filled_lines(answer):
    """`follow` builds no rail that has its region: a line a rail of the plan as KiCad's fill of the COPY has it
    (`judge.rails`) and how many of its terminals stood under its region as the board came (`follow.held`) - the
    rails that were built from nothing have their line in `built_rail_lines`."""
    result = _result(answer)
    judged = (result.get("judge") or {}).get("rails") if isinstance((result.get("judge") or {}).get("rails"), dict) else {}
    told = follow_of(answer) or {}
    held = told.get("held") if isinstance(told.get("held"), dict) else {}
    built = set(str(rail.get("net")) for rail in result.get("rails") or [] if isinstance(rail, dict))
    lines = []
    for net, filled in judged.items():
        if str(net) in built or not isinstance(filled, dict):
            continue
        line = "  " + str(net) + " on " + str(filled.get("layer")) + ": " + _fill_said(filled)
        if net in held:
            line += "; " + str(held[net]) + " stood under its region as the board came"
        lines.append(line)
    return lines


def _corridor(entry):
    """One corridor of `follow` in words: its width and length, and the rails that gave room for it."""
    return (number(entry.get("width_mm")) + " mm wide, " + number(entry.get("length_mm")) + " mm long"
            + ("; " + ", ".join(str(name) for name in entry["through"]) + " gave room" if entry.get("through") else ""))


def followed_lines(answer):
    """What `follow` did, in the engine's own sentence and a line a terminal it joined to its rail's region as it
    stands: the corridor's width and length, the rails whose region was cut back for it (`through`) and what of them
    was joined again (`rejoined`); a corridor narrower than its current asks is said so (`necked`). Then the
    terminals that stood outside their rail's copper as the board came, and what was taken back and why."""
    result = _result(answer)
    told = follow_of(answer)
    if told is None:
        return []
    lines = ["  " + str(told["said"])] if told.get("said") else []
    for entry in result.get("extended") or []:
        if not isinstance(entry, dict):
            continue
        line = ("  " + str(entry.get("name")) + " of " + str(entry.get("net")) + " on " + str(entry.get("layer"))
                + ": joined by a corridor " + _corridor(entry))
        if entry.get("necked"):
            line += " - NARROWER than the " + number(entry.get("needed_mm")) + " mm its current asks"
        again = [str(more.get("name")) + " of " + str(more.get("net")) + " joined again: " + _corridor(more)
                 for more in entry.get("rejoined") or [] if isinstance(more, dict)]
        if again:
            line += " (" + "; ".join(again) + ")"
        lines.append(line)
    built = [str(net) for net in result.get("rebuilt") or []]
    if built:
        lines.append("  built from nothing (they had no region): " + ", ".join(built))
    bare = told.get("bare_before") if isinstance(told.get("bare_before"), dict) else {}
    names = [str(net) + " " + str(name) for net in bare for name in bare[net] or []]
    if names:
        lines.append("  outside their rail's copper as the board came: " + ", ".join(names[:SHOWN])
                     + (" ... and " + str(len(names) - SHOWN) + " more" if len(names) > SHOWN else ""))
    return lines


def neck_lines(answer):
    """F2-3 (B-203), on KiCad's fill: a line a measured region the engine has a sentence for (`judge.necks.regions[]
    .said` - it has none for a region that is one piece and carries its current): the region by its rail and layer
    (where the sentence does not name them itself), the sentence word for word, and how many groups of ends are cut
    off in all where the sentence names the worst."""
    judge = _result(answer).get("judge") if isinstance(_result(answer).get("judge"), dict) else {}
    measured = judge.get("necks") if isinstance(judge.get("necks"), dict) else {}
    lines = []
    for region in measured.get("regions") or []:
        if not isinstance(region, dict) or not region.get("said"):
            continue
        named = str(region.get("net")) + " on " + str(region.get("layer"))
        line = "  " + (str(region["said"]) if named in str(region["said"]) else named + ": " + str(region["said"]))
        carries = region.get("carries") if isinstance(region.get("carries"), dict) else {}
        failures = carries.get("failures") or []
        if len(failures) > 1:
            line += " (" + str(len(failures)) + " groups of ends are cut off in all)"
        lines.append(line)
    return lines


def _verdict(answer, rails, told):
    """THE VERDICT, the first lines: of a `build`, or of a `follow` (`told`: its own account, None for a build)."""
    if not inside(answer):
        counted = " (" + str(len(rails)) + (" rail" if len(rails) == 1 else " rails") + ")" if rails else ""
        return ["NOT EVERYTHING IS IN ORDER" + counted + ". pcbx says:"] + ["  " + sentence for sentence in said_apart(answer)]
    if told is not None:
        followed = str(_result(answer).get("followed") or "")
        if followed == "nothing to do":
            return ["NOTHING TO FOLLOW: pcbx found no terminal to join to its region and no region to build - nothing was changed."]
        if followed == "kept":
            return ["NOTHING WAS CHANGED: pcbx could do nothing without giving up copper that stood."]
        return ["THE REGIONS FOLLOWED THEIR VIAS: every terminal of the plan's rails stands in a region, no corridor is narrower "
                "than its current asks, and KiCad counts no open connection on a rail and no error the board did not have."]
    if not rails:
        return ["NO REGION WAS BUILT: no rail of the plan is drawn on this board."]
    return ["EVERY REGION STANDS: " + str(len(rails)) + (" rail" if len(rails) == 1 else " rails") + " - each terminal "
            "under its rail's copper, each region one piece on KiCad's fill, no neck too narrow for its current."]


def uncovered_lines(answer):
    """The terminals no region reaches, each with the engine's reason and the cut that stops it."""
    lines = []
    for entry in _result(answer).get("uncovered") or []:
        if not isinstance(entry, dict):
            continue
        line = ("  " + str(entry.get("name")) + " of " + str(entry.get("net")) + " at " + _point(entry.get("at")) + " on "
                + str(entry.get("layer")) + ": " + str(entry.get("reason") or "not covered"))
        cut = entry.get("cut") if isinstance(entry.get("cut"), dict) else {}
        if cut.get("room_mm") is not None and cut.get("needed_mm") is not None:
            line += (" - " + number(cut.get("room_mm")) + " mm of room where " + number(cut.get("needed_mm")) + " mm are needed"
                     + (" at " + _point(cut.get("at")) if cut.get("at") else "")
                     + (" between " + " and ".join(str(name) for name in cut.get("between") or []) if cut.get("between") else ""))
        lines.append(line)
    return lines


def built_lines(answer, action="build"):
    """What `power build` / `power follow` said, as the lines the dialog shows: THE VERDICT FIRST. A document of
    `follow` is read by its own keys (`follow`, `followed`, `extended`, `rebuilt`, `stood`): its `rails` are only
    the rails it built from nothing."""
    if answer is None:
        return []
    did = "shape the regions" if action == "build" else "follow the vias"
    if not answer.ok:
        return ["pcbx could not " + did + ": " + (answer.said or "it gave no reason")]
    result = answer.result
    rails = [rail for rail in result.get("rails") or [] if isinstance(rail, dict)]
    judge = result.get("judge") if isinstance(result.get("judge"), dict) else {}
    told = follow_of(answer)
    lines = _verdict(answer, rails, told)
    if told is not None:
        did_lines = followed_lines(answer)
        if did_lines:
            lines += ["", "THE FOLLOW, measured on " + str(told.get("measured_on") or "the board as it came") + ":"] + did_lines
    of_rails = built_rail_lines(answer)
    if of_rails and len(lines) > 1:                           # the verdict has sentences of its own: the rails stand apart
        lines += ["", "THE REGIONS THAT WERE BUILT, a line a rail:"]
    lines += of_rails
    if told is not None:
        filled = filled_lines(answer)
        if filled:
            lines += ["", "THE RAILS ON KiCad's FILL OF THE COPY:"] + _more(filled, 12)
    necks = neck_lines(answer)
    if necks:                                                  # F2-3 (B-203): one piece, every neck against the current through it
        lines += ["", "ON KiCad's FILL - one piece, and every neck against the current through it:"] + _more(necks)
    bare = uncovered_lines(answer)
    if bare:
        lines += ["", "TERMINALS NO REGION REACHES, AND WHAT STOPS IT:"] + _more(bare, 12)
    kept = [entry for entry in result.get("kept") or [] if isinstance(entry, dict)]
    if kept:
        lines += ["", "NOT DRAWN:"] + _more("  " + str(entry.get("net")) + " on " + str(entry.get("layer")) + ": "
                                            + str(entry.get("why") or "") for entry in kept)
    stood = [entry for entry in result.get("stood") or [] if isinstance(entry, dict)]
    if stood:
        lines += ["", "TAKEN BACK:"] + _more("  " + str(entry.get("net")) + " on " + str(entry.get("layer")) + ": "
                                             + str(entry.get("why") or "") for entry in stood)
    if judge and judge.get("filled_by") is None and "errors_new" not in judge:
        lines += ["", "KiCad filled and judged nothing: " + str(judge.get("said") or "the engine does not say why")]
    elif judge:
        new = judge.get("errors_new") if isinstance(judge.get("errors_new"), dict) else {}
        lines += ["", "KiCad's DRC on the copy: " + ("no error the project's own board does not have" if not new else
                                                    "errors the project's own board does not have - "
                                                    + ", ".join(str(name) + " (" + str(count) + ")" for name, count in sorted(new.items())))
                  + "; open connections on the rails: "
                  + (", ".join(str(net) + " (" + str(count) + ")" for net, count in sorted((judge.get("unconnected_on_rails") or {}).items())
                               if count) or "none")]
    said = set(str(entry.get("net")) + " on " + str(entry.get("layer")) + ": " + str(entry.get("why") or "") for entry in kept + stood)
    lines += ["Note: " + str(text) for text in answer.warnings if str(text) not in said][:SHOWN]
    if judge.get("board"):
        lines += ["", "the copy KiCad filled and judged: " + str(judge["board"])]
    lines.append(AS_IT_WAS)
    return lines
