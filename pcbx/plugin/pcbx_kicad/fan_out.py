"""
pcbx_kicad.fan_out - the inward fan-out of a board's ICs as the plugin's dialog shows it (task C-741, F6 x F3).

AN INWARD FAN-OUT gives a pin its way UNDER THE BODY of its part: pin, a short stub, a via - so that the supply and
ground pins reach their planes and regions without a track leaving the package. Whether that fits is calculated
from the footprint's own pads, per package, with the reason in numbers; pcbx then lays it on a COPY and KiCad fills
and judges the result.

The dialog calculates nothing and writes nothing itself. It asks the engine - `python -m pcbx fanout ...`, a process
of the ES Python like every run of the plugin - and shows what its ONE document says:

    table = fan_out.start(board_path, "table")                          a row an IC: its package, the verdict, the reason
    made = fan_out.start(board_path, "run", *fan_out.run_words(folder, scope="supply", refs=["U3"]))
                                                                        the fan-out on a COPY; KiCad fills and judges

Each is an Asking (pcbx_kicad.board_values): `.done()`, `.answer()` - its Answer has `.ok`, `.said`, `.result`,
`.warnings`, `.exit_code`. The LINES of the dialog are made here from the documents, word for word where the engine
has a sentence of its own (a verdict's reason, why a pin found no site, a warning, an error):

    head_line(table)           ONE line: how many ICs, how many of each verdict, whether a via may stand in a pad
    part_rows(table)           a row an IC: its package, its pins and pitch, the verdict
    part_lines(row)            the chosen IC in full: the verdict's REASON in the engine's own numbers, the via and
                               the stub it was reckoned with, the rows of vias and the band they need
    run_words(out, scope, refs)    the words of `fanout run` behind the board
    fanned_lines(made)         what `fanout run` did, THE VERDICT FIRST: the pins that have their way and the vias -
                               or the engine's own sentences for what is not in order -, then, on KiCad's fill, which
                               served pins stand ON THEIR PLANE, a line a part, the pins without a site with the test
                               that failed, what was taken back, KiCad's count, the copy
    waiting_refs(proof)        for the areas dialog: the parts whose pads wait for a via in a proof (C-603's third state)

THE SCOPE is the owner's choice, said with what it means: `supply` - the pins on supply and ground nets (they reach
their planes; the signal pins are the router's) - or `all` - every connected pin escapes under the body (the supply
pins are settled first and no other via may take one of them off its plane).

Every figure of a line is a field of the document (`totals`, `judge.reaches`, a part's lists); none is reckoned here.

No wx and no pcbnew here: this module is tested without KiCad.
"""
import os

from . import launcher
from .board_values import Asking

TIMEOUT = 900                  # seconds the dialog waits for `fanout table` (the board is classified as in a run)
WORK_TIMEOUT = 7200            # seconds (two hours) `fanout run` may take: KiCad fills the board twice and judges
SLOW = ("run",)                # the command that writes a run folder
SHOWN = 8                      # lines of one kind a verdict shows before it says 'and n more'
SCOPES = ("supply", "all")
SCOPE_SAID = {"supply": "the supply and ground pins (they reach their planes and regions; the signal pins are the router's)",
              "all": "every connected pin (the supply pins are settled first; no other via may take one off its plane)"}
VERDICT_SAID = {"inward": "INWARD - its pins can have their vias under the body",
                "inward_via_in_pad": "INWARD WITH A VIA IN THE PAD - the first row of vias stands in the pads",
                "exposed_pad": "BY ITS EXPOSED PAD - the pad's own vias are the way to the plane",
                "dog_bone": "DOG-BONE - a via between four balls",
                "outward": "OUTWARD - nothing fits under the body: v1's escape"}
AS_IT_WAS = "Your board file and the open board are as they were: the result is a COPY."
NO_IC = "This board has no IC pcbx would fan out: the table is for parts v1's classification calls an IC."


def command(home, board_path, kind, *words):
    """The command line of `pcbx fanout <kind> <board> ...`."""
    return [launcher.engine_python(home), "-m", "pcbx", "fanout", kind, board_path] + [str(word) for word in words]


def start(board_path, kind, *words, **more):
    """Ask `pcbx fanout <kind> <board> ...` -> an Asking (see the module text). Nothing is raised."""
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


def _result(answer):
    return answer.result if answer is not None and answer.ok else {}


# ------------------------------------------------------------------------------------------------ the table
def rows_of(answer):
    """The rows a document of `fanout table` holds - one an IC -> a list of dicts."""
    return [row for row in _result(answer).get("rows") or [] if isinstance(row, dict)]


def head_line(answer):
    """The ONE line above the list: what the board has - or why pcbx could not say."""
    if answer is None:
        return ""
    if not answer.ok:
        return "pcbx could not read the board's ICs: " + (answer.said or "it gave no reason")
    result = answer.result
    rows = rows_of(answer)
    if not rows:
        return NO_IC
    counted = result.get("verdicts") if isinstance(result.get("verdicts"), dict) else {}
    said = ", ".join(str(count) + " " + str(verdict).replace("_", " ") for verdict, count in counted.items() if count)
    return (str(len(rows)) + (" IC" if len(rows) == 1 else " ICs") + " on the saved board" + (": " + said if said else "") + ". "
            + ("A via may stand in a pad" if result.get("in_pad") else "No via stands in a pad")
            + (" (the profile " + str(result["profile"]) + ")." if result.get("profile") else "."))


def part_rows(answer):
    """The rows of the dialog's list, an IC a row -> [{"ref", "said", "row"}]."""
    rows = []
    for row in rows_of(answer):
        ref = str(row.get("ref") or "")
        said = (ref + "   -   " + str(row.get("footprint") or "") + " (" + str(row.get("package")) + ", " + str(row.get("pins"))
                + " pins, pitch " + number(row.get("pitch_mm")) + " mm)   -   " + str(row.get("verdict") or "").replace("_", " ").upper())
        rows.append({"ref": ref, "said": said, "row": row})
    return rows


def part_lines(shown):
    """The chosen IC in full: the verdict and ITS REASON in the engine's own numbers, and what it was reckoned with."""
    if not shown:
        return []
    row = shown["row"]
    via = row.get("via") if isinstance(row.get("via"), dict) else {}
    lines = [shown["ref"] + " (" + str(row.get("part_class") or "an IC") + ", " + str(row.get("side") or "?") + " side): "
             + VERDICT_SAID.get(row.get("verdict"), str(row.get("verdict")))]
    if row.get("reason"):
        lines.append("WHY: " + str(row["reason"]))
    lines.append("reckoned with: a via of " + number(via.get("diameter_mm")) + " / " + number(via.get("drill_mm")) + " mm"
                 + (" (the manufacturer's smallest)" if via.get("smallest") else "") + ", " + number(via.get("clearance_mm"))
                 + " mm clearance, a stub of " + number(row.get("stub_mm")) + " mm"
                 + (" - " + str(row["inputs_from"]) if row.get("inputs_from") else ""))
    lines.append(str(row.get("rows")) + (" row" if row.get("rows") == 1 else " rows") + " of vias, a band of "
                 + number(row.get("band_mm")) + " mm; " + str(row.get("vias_fit")) + " vias fit for " + str(row.get("pins"))
                 + " pins; " + str(row.get("channels_left")) + (" track passes" if row.get("channels_left") == 1 else " tracks pass")
                 + " between two vias of a row")
    exposed = row.get("exposed_pad") if isinstance(row.get("exposed_pad"), dict) else {}
    if exposed:
        lines.append("its exposed pad: " + number(exposed.get("w")) + " x " + number(exposed.get("h")) + " mm, "
                     + str(exposed.get("vias")) + " vias of its own")
    return lines


def run_words(out, scope="supply", refs=()):
    """The words of `fanout run` behind the board: the run folder, the scope, and - where not every IC is meant - the
    parts."""
    words = ["--out", str(out), "--scope", scope if scope in SCOPES else "supply"]
    refs = [str(ref) for ref in refs if str(ref).strip()]
    if refs:
        words += ["--ref", ",".join(refs)]
    return words


# -------------------------------------------------------------------------------------------------- the run
def inside(answer):
    """Did the run end with everything in order - the engine's exit code 0?"""
    return bool(answer is not None and answer.ok and answer.exit_code == 0)


def said_apart(answer):
    """The engine's sentences of what is not in order: its ONE `open` error is several sentences joined by '; '."""
    errors = (answer.document or {}).get("errors") or [] if answer is not None else []
    return [part for error in errors for part in str(error.get("message") or "").split("; ") if part]


def reached_line(answer):
    """On KiCad's own fill: which served pins stand ON THEIR PLANE by their via (`judge.reaches`) - '' where the
    document does not say."""
    judge = _result(answer).get("judge") if isinstance(_result(answer).get("judge"), dict) else {}
    reaches = judge.get("reaches") if isinstance(judge.get("reaches"), dict) else {}
    if not reaches:
        return ""
    line = ("On KiCad's fill: " + str(reaches.get("reached")) + " of " + str(reaches.get("asked")) + " served pins stand on "
            "their plane by their via")
    for key, said in (("cut_off", "on copper that is cut off its plane"), ("outside_the_body", "with a via outside the body")):
        names = [str(name) for name in reaches.get(key) or []]
        if names:
            line += "; " + str(len(names)) + " " + said + " (" + ", ".join(names[:SHOWN]) + (" ..." if len(names) > SHOWN else "") + ")"
    return line + "."


def part_result_lines(answer):
    """A line a part of the run: its verdict, how many of its pins in scope are served and by how many vias, and the
    pins that found no site with the test that failed."""
    lines = []
    for part in _result(answer).get("parts") or []:
        if not isinstance(part, dict):
            continue
        unserved = [entry for entry in part.get("unserved") or [] if isinstance(entry, dict)]
        lines.append("  " + str(part.get("ref")) + " (" + str(part.get("verdict") or "").replace("_", " ") + "): "
                     + str(len(part.get("served") or [])) + " of " + str(part.get("pins")) + " pins served, "
                     + str(len(part.get("vias") or [])) + " vias, " + str(len(part.get("stubs") or [])) + " stubs"
                     + (", " + str(len(unserved)) + " WITHOUT A SITE" if unserved else ""))
        for entry in unserved[:SHOWN]:
            failed = entry.get("first_failed") if isinstance(entry.get("first_failed"), dict) else {}
            lines.append("      " + str(entry.get("pad")) + " (" + str(entry.get("net")) + "): " + str(entry.get("reason") or "no site")
                         + (" [" + str(failed.get("test")) + (" by " + str(failed["by"]) if failed.get("by") else "") + "]"
                            if failed.get("test") else ""))
        if len(unserved) > SHOWN:
            lines.append("      ... and " + str(len(unserved) - SHOWN) + " more")
    return lines


def fanned_lines(answer):
    """What `fanout run` said, as the lines the dialog shows: THE VERDICT FIRST (see the module text)."""
    if answer is None:
        return []
    if not answer.ok:
        return ["pcbx could not fan out: " + (answer.said or "it gave no reason")]
    result = answer.result
    totals = result.get("totals") if isinstance(result.get("totals"), dict) else {}
    judge = result.get("judge") if isinstance(result.get("judge"), dict) else {}
    counted = (str(totals.get("served")) + " of " + str(totals.get("pins")) + " pins of " + str(totals.get("parts"))
               + (" part" if totals.get("parts") == 1 else " parts") + " have their way under the body, " + str(totals.get("vias"))
               + " vias" + (", " + str(totals.get("unserved")) + " found no site and leave outward" if totals.get("unserved") else ""))
    lines = []
    if not result.get("parts"):
        lines.append("NOTHING WAS FANNED OUT: no IC of the board is in the run (" + SCOPE_SAID.get(result.get("scope"), "") + ").")
    elif inside(answer):
        lines.append("THE FAN-OUT STANDS: " + counted + ".")
    else:
        lines.append("NOT IN ORDER: " + counted + ". pcbx says:")
        lines += ["  " + sentence for sentence in said_apart(answer)]
    reached = reached_line(answer)
    if reached:
        lines.append(reached)
    lines.append("scope: " + SCOPE_SAID.get(result.get("scope"), str(result.get("scope")))
                 + ("; a supply pin takes only a site its rail's region reaches" if result.get("reach") else ""))
    parts = part_result_lines(answer)
    if parts:
        lines += ["", "A LINE A PART:"] + parts
    taken = [str(name) for name in result.get("taken_back") or []]
    if taken:
        lines += ["", "TAKEN BACK (KiCad's fill left the via on copper that is not its plane): " + ", ".join(taken)]
    if judge:
        new = judge.get("errors_new") if isinstance(judge.get("errors_new"), dict) else {}
        lines += ["", "KiCad's DRC on the copy: " + ("no error the project's own board does not have" if not new else
                                                    "errors the project's own board does not have - "
                                                    + ", ".join(str(name) + " (" + str(count) + ")" for name, count in sorted(new.items())))
                  + "; open connections " + str(judge.get("open_before")) + " before, " + str(judge.get("open")) + " after"]
    lines += _more(["Note: " + str(text) for text in answer.warnings], SHOWN)
    if judge.get("board"):
        lines += ["", "the copy KiCad filled and judged: " + str(judge["board"])]
    lines.append(AS_IT_WAS)
    return lines


# ------------------------------------------------------------------------------- for the areas dialog (C-603)
def waiting_refs(proof):
    """The parts whose pads WAIT FOR A VIA in a proof of an area (its third state: `result.waits` - [{net, pads}]):
    the reference of each pad's part ('U2.3' -> 'U2'), each once, as `fanout run --ref` takes them. A part that is no
    IC is named by the table itself as not one."""
    refs = []
    for row in _result(proof).get("waits") or []:
        for pad in (row.get("pads") or []) if isinstance(row, dict) else []:
            ref = str(pad).rsplit(".", 1)[0]
            if ref and ref not in refs:
                refs.append(ref)
    return refs
