"""
pcbx_kicad.area_join - the board-level job between the proven areas as the areas dialog shows it (task C-744, F6 x
F1-4; the engine's side: pcbx.area.join, task A-104, and D-099's taken-off stubs, task B-326).

A PROVEN AREA IS A GIANT IC: its polygon is closed for the rest of the board, its exits are its pins. THE BOARD-LEVEL
JOB routes what is left between those pins and the parts that stand outside every area - v1's whole route stage under
a closure - and NOTHING INSIDE A GIANT IC CHANGES. An area that is not proven (or not sound, or waits for vias) hands
on nothing: it is open ground for the job, and pcbx says why.

The dialog calculates nothing and writes nothing itself. It asks the engine - `python -m pcbx area join ...`, a
process of the ES Python like every run of the plugin - and shows what its ONE document says:

    joining = area_join.start(project_path, out_folder)        an Asking (pcbx_kicad.board_values): `.done()`,
                                                               `.answer()` - `.ok`, `.said`, `.result`, `.warnings`,
                                                               `.exit_code`, `.document`

`project_path`: the project the last `Prove the area` wrote (its board carries the areas' copper; the area file lies
beside it); `before=`: the board as it came - the saved board the areas were drawn on -, the stage's input and the
judge's question; `out_folder`: the run folder of the job, the stage's own.

What the dialog shows are LINES made here from the document, word for word where the engine has a sentence of its
own (why an area is no giant IC, why an exit is not met, what the judge refuses):

    verdict_lines(answer)     THE VERDICT FIRST: joined | OPEN | REFUSED | CHANGED, with the engine's own sentences -
                              and, where the job fell back to v1's own stage (`stage.given_up`), that it did
    area_lines(answer)        a line an area: a GIANT IC with its pins met, what it holds and that it is unchanged -
                              or open ground, and why; D-099: the stubs taken off for exits nobody met
    exit_lines(answer)        a line an exit (a pin of a giant IC): net, layer, place, its rating - met, or why not
    between_lines(answer)     the nets with pins on two giant ICs or more: routed or open
    stage_lines(answer)       KiCad's count of the connections on the published board, whose copper is locked and
                              whose is a way out, what the board was held against, the stage's judge - its
                              findings (a kind of DRC error that got more is one), or that it names none
    join_lines(answer)        all of it, the verdict first, the result board last (a COPY)

THE STATES (pcbx area join's exit codes): 0 joined - the board is routed and every giant IC is as it was; 1 open - a
connection or a pin is left; 3 refused - the stage's judge refuses the board, nothing is published; 4 CHANGED - a
giant IC holds something else than before, or a locked item is gone or altered: the board is set aside and is no
result. 2: the input cannot be used (no area is a giant IC, a switch is off) - the engine's sentence says which.

No figure is reckoned here: `n of m connections are open` are the engine's two counts side by side (KiCad's own, on
the board the stage published), a pin's rating is the area file's `current_a`.

No wx and no pcbnew here: this module is tested without KiCad.
"""
import os

from . import launcher
from .board_values import Asking

TIMEOUT = 4 * 3600             # seconds the dialog waits for `area join`: it is v1's whole route stage on the board
SHOWN = 12                     # lines of one kind the result shows before it says 'and n more'
STATE_SAID = {"joined": "JOINED: every connection between the giant ICs is routed, and every giant IC is as it was.",
              "open": "OPEN: the board-level job left connections or pins open.",
              "refused": "REFUSED: the judge of the route stage refuses the board - no board is published.",
              "changed": "CHANGED - THIS IS NO RESULT: the job changed what a proven area holds. The board is set aside."}
FELL_BACK = ("THE JOB FELL BACK TO v1's OWN ROUTE STAGE: the judge refused the board under the areas' closure, so the areas' "
             "copper was given up and the published board is v1's own - no area is joined on it.")
AS_IT_WAS = "Your board file and the open board are as they were: the result is a COPY."
NO_ANSWER = "pcbx could not join the areas: "
NO_FINDING = "the stage's judge names no finding: it holds pcbx's hard rules, and what KiCad's DRC counts, against "


def command(home, project_path, out, areas=None, before=None, time_limit=None):
    """The command line of `pcbx area join <project> --out <folder> [--areas FILE] [--before BOARD] [--time-limit S]`."""
    words = [launcher.engine_python(home), "-m", "pcbx", "area", "join", project_path, "--out", out]
    if areas:
        words += ["--areas", areas]
    if before:
        words += ["--before", before]
    if time_limit:
        words += ["--time-limit", str(time_limit)]
    return words


def start(project_path, out, **more):
    """Ask `pcbx area join` -> an Asking (see the module text). Nothing is raised."""
    if not project_path or not os.path.isfile(project_path):
        return Asking(said="there is no proven board to join yet: prove an area first (the job runs on the board the last "
                           "proof wrote)")
    try:
        home = more.get("home") or launcher.find_home()
    except launcher.LauncherError as error:
        return Asking(said=str(error))
    words = command(home, project_path, out, more.get("areas"), more.get("before"), more.get("time_limit"))
    return Asking(words, home, more.get("timeout") or TIMEOUT)


def number(value, digits=4):
    """A figure as the dialog shows it: at most `digits` decimals, no trailing zeros; '' for none."""
    if value is None or isinstance(value, bool):
        return ""
    try:
        text = ("%." + str(digits) + "f") % float(value)
    except (TypeError, ValueError):
        return str(value)
    text = text.rstrip("0").rstrip(".") if "." in text else text
    return "0" if text in ("-0", "") else text


def _more(lines, most=SHOWN):
    lines = list(lines)
    return lines[:most] + (["  ... and " + str(len(lines) - most) + " more"] if len(lines) > most else [])


def _result(answer):
    return answer.result if answer is not None and isinstance(answer.result, dict) else {}


def _errors(answer):
    document = getattr(answer, "document", None) or {}
    return [error for error in document.get("errors") or [] if isinstance(error, dict)]


def state_of(answer):
    """The job's state as its document says it - '' where there is no document of a job (the input was refused)."""
    return str(_result(answer).get("state") or "")


def given_up(answer):
    """What the stage UNDER THE CLOSURE ended with where the job fell back to v1's own stage (`stage.given_up`: its
    exit code, its judge's word) -> the dict, {} where the job did not fall back."""
    stage = _result(answer).get("stage")
    found = stage.get("given_up") if isinstance(stage, dict) else None
    return found if isinstance(found, dict) else {}


def result_board(answer):
    """The board the stage published - a COPY in the run folder -, '' where it published none."""
    result = _result(answer)
    if not result.get("board") or not result.get("out"):
        return ""
    return os.path.join(str(result["out"]), str(result["board"]))


def verdict_lines(answer):
    """THE VERDICT FIRST: the state in the dialog's words, then the engine's own sentences for it."""
    if answer is None:
        return []
    state = state_of(answer)
    if not state:                                            # no job ran: the engine's reason, as it gave it
        return [NO_ANSWER + (answer.said or "it gave no reason")]
    lines = [STATE_SAID.get(state, "the job ended in the state `" + state + "`")]
    if given_up(answer):                                     # the published board is v1's own: no area is joined on it
        lines.append(FELL_BACK)
    lines += ["  pcbx says: " + str(error.get("message")) for error in _errors(answer) if error.get("message")]
    return lines


def taken_off_said(area):
    """D-099 (B-326): the stub of an exit that nobody met is TAKEN OFF the published board, back to the first pad, via
    or junction - no copper hangs on nothing. `areas[].exits_taken_off` names the tracks and vias that went (uuids)
    -> one sentence with how many the document names, '' where the area names none."""
    taken = area.get("exits_taken_off")
    if not isinstance(taken, (list, tuple)) or not taken:
        return ""
    return ("  " + str(len(taken)) + (" track or via" if len(taken) == 1 else " tracks and vias") + " of its exits that nobody met "
            + ("was" if len(taken) == 1 else "were") + " TAKEN OFF (D-099): the published board holds no copper that hangs on "
            "nothing; the area is held against what it held before less them, and its proof stands")


def area_lines(answer):
    """A line an area: a GIANT IC - its pins met, what it holds, unchanged or what changed - or open ground for the
    job with the engine's own reason. Under it D-099's sentence where a stub was taken off."""
    lines = []
    for area in _result(answer).get("areas") or []:
        if not isinstance(area, dict):
            continue
        name = str(area.get("id"))
        if not area.get("giant"):
            lines.append(name + " - no giant IC, open ground for the job: " + str(area.get("why_not") or "pcbx gives no reason"))
            continue
        holds = area.get("holds") if isinstance(area.get("holds"), dict) else {}
        said = (name + " - a GIANT IC: " + str(area.get("pins_reached")) + " of " + str(area.get("pins")) + " pins met; it holds "
                + str(holds.get("parts")) + " parts, " + str(holds.get("tracks")) + " tracks, " + str(holds.get("vias")) + " vias")
        if area.get("unchanged") is True:
            said += " - UNCHANGED"
        elif area.get("unchanged") is False:
            said += " - CHANGED:"
        else:
            said += " - not compared: the stage published no board"
        lines.append(said)
        if area.get("unchanged") is False:
            lines += _more("    " + str(sentence) for sentence in area.get("changed") or [])
        taken = taken_off_said(area)
        if taken:
            lines.append(taken)
    return lines


def exit_lines(answer):
    """A line an exit - a pin of a giant IC: its area, net, layer and place, the rating the proof sized its copper
    for (D-076), and whether the board-level job met it; where not, the engine's own reason."""
    lines = []
    for entry in _result(answer).get("exits") or []:
        if not isinstance(entry, dict):
            continue
        place = entry.get("pin") if isinstance(entry.get("pin"), (list, tuple)) and len(entry.get("pin")) == 2 else None
        said = ("  " + str(entry.get("area")) + ": " + str(entry.get("net")) + " on " + str(entry.get("layer"))
                + (" at (" + number(place[0]) + ", " + number(place[1]) + ")" if place else ""))
        if entry.get("current_a") is not None:
            said += ", rated " + number(entry.get("current_a")) + " A"
        reason = str(entry.get("said") or "")
        if entry.get("ok"):
            said += " - met" + (": " + reason if reason else "")
        else:
            if reason.lower().startswith("not met"):         # (B-326's sentences begin with these two words themselves)
                reason = reason[len("not met"):].lstrip(" :-")
            said += " - NOT MET: " + (reason or "pcbx gives no reason")
        lines.append(said)
    return lines


def between_lines(answer):
    """The nets with pins on two giant ICs or more: routed between their pins, or open."""
    return ["  " + str(row.get("net")) + ": between " + ", ".join(str(name) for name in row.get("areas") or [])
            + (" - routed" if row.get("routed") else " - OPEN")
            for row in _result(answer).get("between_areas") or [] if isinstance(row, dict)]


def stage_lines(answer):
    """What the stage did, in the engine's own counts: KiCad's count of the connections on the published board, whose
    copper was locked and whose was a way out, what the board was held against, what the stage's judge said."""
    result = _result(answer)
    lines = []
    connections = result.get("connections") if isinstance(result.get("connections"), dict) else {}
    if connections.get("total") is not None:
        lines.append("KiCad counts " + str(connections.get("open")) + " of " + str(connections.get("total")) + " connections open on "
                     + ("the board the stage published." if result.get("board") else "the board the stage ended with - it is NOT published."))
    open_nets = [str(net) for net in result.get("nets_open") or []]
    if open_nets:
        lines.append("open nets: " + ", ".join(open_nets[:SHOWN]) + (" ... and " + str(len(open_nets) - SHOWN) + " more"
                                                                      if len(open_nets) > SHOWN else ""))
    copper = result.get("copper") if isinstance(result.get("copper"), dict) else {}
    if copper:
        lines.append("copper of this run on the board before the job: " + str(copper.get("locked")) + " tracks and vias LOCKED (what "
                     "a giant IC holds), " + str(copper.get("ways_out")) + " as ways out (what an area that is no giant IC holds: "
                     "the stage goes on from it and may take it off)"
                     + ("; " + str(copper["taken_off"]) + " taken off before the stage" if copper.get("taken_off") else "") + ".")
        if copper.get("gone") or copper.get("changed"):
            lines.append("LOCKED COPPER THAT IS NOT AS IT WAS: " + str(len(copper.get("gone") or [])) + " gone, "
                         + str(len(copper.get("changed") or [])) + " altered.")
    stage = result.get("stage") if isinstance(result.get("stage"), dict) else {}
    if stage:
        moved = stage.get("moved_parts") or []
        lines.append("the stage: v1's route stage, exit code " + str(stage.get("exit_code")) + ", held against "
                     + str(stage.get("against")) + (" (" + str(len(moved)) + " parts stand elsewhere than on it: they went to the judge)"
                                                    if moved else "") + ".")
        gate = stage.get("gate") if isinstance(stage.get("gate"), dict) else {}
        breaks = [entry for entry in gate.get("breaks") or [] if isinstance(entry, dict)]
        if breaks:
            lines.append("the stage's judge names " + str(len(breaks)) + (" finding:" if len(breaks) == 1 else " findings:"))
            lines += _more("  " + str(entry.get("rule")) + ": " + str(entry.get("detail")) for entry in breaks)
        elif gate.get("ok") is True:                         # said also where there is nothing to name: the DRC of the result
            lines.append(NO_FINDING + str(stage.get("against") or "the board the stage was given") + ".")
        elif gate.get("ok") is False:
            lines.append("the stage's judge REFUSES the board and names no finding.")
        gave = given_up(answer)
        if gave:
            refused = gave.get("gate") if isinstance(gave.get("gate"), dict) else {}
            lines.append("UNDER THE CLOSURE the stage had ended with exit code " + str(gave.get("exit_code")) + "; its judge named:")
            lines += _more("  " + str(entry.get("rule")) + ": " + str(entry.get("detail"))
                           for entry in refused.get("breaks") or [] if isinstance(entry, dict))
    return lines


def join_lines(answer):
    """What `pcbx area join` said, as the lines the dialog shows: THE VERDICT FIRST (see the module text)."""
    if answer is None:
        return []
    lines = verdict_lines(answer)
    if not state_of(answer):
        return lines + [AS_IT_WAS]
    areas = area_lines(answer)
    if areas:
        lines += ["", "THE AREAS:"] + areas
    exits = exit_lines(answer)
    if exits:
        lines += ["", "THE EXITS (the pins of the giant ICs):"] + _more(exits, 4 * SHOWN)
    between = between_lines(answer)
    if between:
        lines += ["", "BETWEEN THE GIANT ICs:"] + _more(between, 2 * SHOWN)
    stage = stage_lines(answer)
    if stage:
        lines += [""] + stage
    lines += ["Note: " + str(text) for text in list(answer.warnings)[:SHOWN]]
    board = result_board(answer)
    lines += ["", ("result board (a COPY): " + board) if board else "the job published no board", AS_IT_WAS]
    return lines
